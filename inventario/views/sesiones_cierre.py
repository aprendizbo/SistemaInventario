from django.shortcuts import get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.contrib import messages
from django.db import transaction

from ..models import (
    SesionInventario,
    BaseInventario,
    SubBaseInventario,
    BaseProducto,
    ConteoDetalle,
)
from .soporte_productos import subbase_pertenece_al_usuario
from .sesiones_soporte import (
    subbase_permite_escritura,
    registrar_auditoria,
)


@login_required
@require_POST
def cerrar_sesion(request, sesion_id):
    sesion_inicial = get_object_or_404(
        SesionInventario.objects.select_related(
            'subbase',
            'subbase__base_principal',
        ),
        id=sesion_id,
    )

    if not subbase_pertenece_al_usuario(
        sesion_inicial.subbase,
        request.user,
    ):
        messages.error(
            request,
            'No tienes permiso para cerrar esta sesión.',
        )
        return redirect('inventario:panel_sesiones')

    try:
        with transaction.atomic():

            # Orden obligatorio de bloqueos:
            # Base principal -> Subbase -> Sesión.
            BaseInventario.objects.select_for_update().get(
                id=sesion_inicial.subbase.base_principal_id
            )

            subbase = (
                SubBaseInventario.objects
                .select_for_update()
                .select_related('base_principal')
                .get(id=sesion_inicial.subbase_id)
            )

            sesion = (
                SesionInventario.objects
                .select_for_update()
                .get(id=sesion_id, subbase=subbase)
            )

            if not subbase_pertenece_al_usuario(
                subbase,
                request.user,
            ):
                messages.error(
                    request,
                    'No tienes permiso para cerrar esta sesión.',
                )
                return redirect('inventario:panel_sesiones')

            if sesion.estado == 'CERRADA':
                messages.error(
                    request,
                    f'La sesión "{sesion.nombre}" ya está cerrada.',
                )
                return redirect('inventario:panel_sesiones')

            if not subbase_permite_escritura(subbase):
                messages.error(
                    request,
                    'No se puede cerrar la sesión porque su sub-base '
                    'no está disponible.',
                )
                return redirect('inventario:panel_sesiones')

            # Los productos importados inicialmente deben contarse
            # en todas las sesiones.
            #
            # Los productos incorporados posteriormente solo deben
            # contarse desde su sesión de incorporación en adelante.
            productos_subbase = list(
                BaseProducto.objects
                .filter(subbase=subbase)
                .select_related('sesion_incorporacion')
            )

            clave_sesion_actual = (
                sesion.fecha_inicio,
                sesion.id,
            )

            productos_exigibles = []

            for producto in productos_subbase:
                incorporacion = producto.sesion_incorporacion

                # Producto importado inicialmente:
                # debe aparecer en todas las sesiones.
                if incorporacion is None:
                    productos_exigibles.append(producto.id)
                    continue

                # Protección ante una asociación incorrecta.
                if incorporacion.subbase_id != subbase.id:
                    raise ValueError(
                        'La sesión de incorporación del producto '
                        'no pertenece a esta subbase.'
                    )

                clave_incorporacion = (
                    incorporacion.fecha_inicio,
                    incorporacion.id,
                )

                if clave_incorporacion <= clave_sesion_actual:
                    productos_exigibles.append(producto.id)

            productos_sin_conteo = (
                BaseProducto.objects
                .filter(
                    subbase=subbase,
                    id__in=productos_exigibles,
                )
                .exclude(
                    id__in=ConteoDetalle.objects.filter(
                        sesion=sesion
                    ).values('base_producto_id')
                )
            )

            cantidad_pendiente = productos_sin_conteo.count()

            if cantidad_pendiente:
                ejemplos = list(
                    productos_sin_conteo
                    .values_list('codigo_barras', flat=True)[:5]
                )

                detalle = ', '.join(ejemplos)

                mensaje = (
                    f'No se puede cerrar la sesión. '
                    f'Hay {cantidad_pendiente} producto(s) '
                    f'sin registrar en este conteo.'
                )

                if detalle:
                    mensaje += f' Algunos códigos pendientes: {detalle}.'

                messages.error(request, mensaje)

                return redirect('inventario:panel_sesiones')

            sesion.estado = 'CERRADA'
            sesion.fecha_fin = timezone.now()

            sesion.save(
                update_fields=['estado', 'fecha_fin']
            )

            registrar_auditoria(
                request,
                sesion,
                'MODIFICAR',
                f'Cierre de sesión de inventario: {sesion.nombre}.',
            )

        messages.success(
            request,
            f'Sesión "{sesion.nombre}" cerrada correctamente.',
        )

    except Exception:
        messages.error(
            request,
            'No fue posible cerrar la sesión.',
        )

    return redirect('inventario:panel_sesiones')