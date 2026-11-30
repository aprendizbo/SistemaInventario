from django.shortcuts import redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.db import transaction

from ..models import BaseInventario, SubBaseInventario, SesionInventario
from ..utils import get_subbase_seleccionada
from .soporte_productos import subbase_pertenece_al_usuario
from .sesiones_soporte import (
    subbase_permite_escritura,
    registrar_auditoria,
)


@login_required
@require_POST
def crear_sesion(request):
    nombre = request.POST.get('nombre_sesion', '').strip()

    if not nombre:
        messages.error(
            request,
            'Debes ingresar un nombre para la sesión de inventario.',
        )
        return redirect('inventario:panel_sesiones')

    if len(nombre) > 150:
        messages.error(
            request,
            'El nombre de la sesión no puede superar los 150 caracteres.',
        )
        return redirect('inventario:panel_sesiones')

    subbase_seleccionada = get_subbase_seleccionada(request)

    if not subbase_seleccionada:
        messages.error(
            request,
            'Primero debes seleccionar una sub-base de inventario.',
        )
        return redirect('inventario:panel_sesiones')

    if not subbase_pertenece_al_usuario(
        subbase_seleccionada,
        request.user,
    ):
        messages.error(
            request,
            'No tienes permiso para crear sesiones en esta sub-base.',
        )
        return redirect('inventario:panel_sesiones')

    try:
        with transaction.atomic():

            # Orden obligatorio de bloqueos:
            # Base principal -> Subbase.
            base = (
                BaseInventario.objects
                .select_for_update()
                .get(id=subbase_seleccionada.base_principal_id)
            )

            subbase = (
                SubBaseInventario.objects
                .select_for_update()
                .select_related('base_principal')
                .get(id=subbase_seleccionada.id)
            )

            if not subbase_pertenece_al_usuario(
                subbase,
                request.user,
            ):
                messages.error(
                    request,
                    'No tienes permiso para modificar esta sub-base.',
                )
                return redirect('inventario:panel_sesiones')

            if not subbase_permite_escritura(subbase):
                messages.error(
                    request,
                    'La sub-base o su base principal no está activa, '
                    'está cerrada o ya fue conciliada.',
                )
                return redirect('inventario:panel_sesiones')

            if not subbase.excel_importado:
                messages.error(
                    request,
                    'Debes importar el Excel de esta sub-base '
                    'antes de crear sesiones.',
                )
                return redirect('inventario:panel_sesiones')

            # No existe límite de sesiones.
            sesion = SesionInventario.objects.create(
                nombre=nombre,
                estado='ABIERTA',
                creado_por=request.user,
                subbase=subbase,
            )

            registrar_auditoria(
                request,
                sesion,
                'CREAR',
                f'Apertura de sesión "{sesion.nombre}". '
                f'Base principal: {base.nombre}. '
                f'Sub-base: {subbase.nombre}.',
            )

        messages.success(
            request,
            f'Sesión "{sesion.nombre}" creada correctamente '
            f'en la sub-base "{subbase.nombre}".',
        )

    except Exception:
        messages.error(
            request,
            'No fue posible crear la sesión. '
            'Verifica el estado de la base y de la sub-base.',
        )

    return redirect('inventario:panel_sesiones')