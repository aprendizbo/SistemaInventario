"""Vistas de bases de inventario, separadas por responsabilidad."""

from django.db import transaction
from django.shortcuts import redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.utils import timezone
from ..models import (
    BaseInventario,
    SubBaseInventario,
    Bodega,
    LogAuditoria,
)
from ..utils import (
    get_base_seleccionada,
    seleccionar_base_usuario,
    seleccionar_subbase_usuario,
    get_client_ip,
)


@login_required
@require_POST
def crear_base_inventario(request):
    """
    Crea un inventario asociado a una bodega disponible.
    Una bodega solo puede tener un inventario abierto
    simultáneamente, independientemente del usuario.
    """
    bodega_id = request.POST.get('bodega_id', '').strip()
    if not bodega_id.isdigit():
        messages.error(request, 'Debes seleccionar una bodega válida.')
        return redirect('inventario:bases_productos')

    try:
        with transaction.atomic():
            # Bloquear la bodega para serializar aperturas simultáneas.
            bodega = (
                Bodega.objects
                .select_for_update()
                .filter(
                    pk=int(bodega_id),
                    activa=True,
                )
                .first()
            )
            if bodega is None:
                messages.error(
                    request,
                    'La bodega seleccionada no existe o está inactiva.',
                )
                return redirect('inventario:bases_productos')

            # Verificar que la bodega no tenga ya un inventario abierto.
            if BaseInventario.objects.filter(
                bodega=bodega,
                estado='ACTIVA',
                fecha_cierre__isnull=True,
            ).exists():
                messages.error(
                    request,
                    f'La bodega "{bodega}" ya tiene un inventario abierto.',
                )
                return redirect('inventario:bases_productos')

            nombre = (
                f"{bodega.nombre}_"
                f"{timezone.localdate().strftime('%d-%m-%Y')}"
            )

            base = BaseInventario.objects.create(
                bodega=bodega,
                nombre=nombre,
                estado='ACTIVA',
                creado_por=request.user,
            )

            LogAuditoria.objects.create(
                usuario=request.user,
                base_principal=base,
                accion='CREAR',
                modelo='BaseInventario',
                objeto_id=str(base.pk),
                descripcion=(
                    f'Se creó la base principal "{base.nombre}" '
                    f'para la bodega "{bodega}". '
                    'Todavía no contiene sub-bases.'
                ),
                ip_direccion=get_client_ip(request),
            )

    except Exception:
        messages.error(
            request,
            'No fue posible crear la base principal. '
            'Consulta el registro del servidor para identificar el error.',
        )
        return redirect('inventario:bases_productos')

    seleccionar_base_usuario(request, base)

    messages.success(
        request,
        f'Base principal "{base.nombre}" creada correctamente. '
        'Ahora puedes agregar una sub-base.',
    )

    return redirect('inventario:bases_productos')


@login_required
@require_POST
def crear_subbase(request):
    """
    Crea una sub-base independiente dentro de la base principal
    seleccionada por el usuario.
    """

    base = get_base_seleccionada(request)

    if base is None:
        messages.error(
            request,
            'Primero debes seleccionar una base principal.',
        )
        return redirect('inventario:bases_productos')

    if base.creado_por_id != request.user.pk:
        messages.error(
            request,
            'No tienes permiso para crear sub-bases en esta base principal.',
        )
        return redirect('inventario:bases_productos')

    if base.estado != 'ACTIVA' or base.fecha_cierre is not None:
        messages.error(
            request,
            'No puedes agregar sub-bases a una base principal cerrada.',
        )
        return redirect('inventario:bases_productos')

    nombre = request.POST.get('nombre_subbase', '').strip()

    if not nombre:
        messages.error(
            request,
            'Debes indicar el nombre de la sub-base.',
        )
        return redirect('inventario:bases_productos')

    if len(nombre) > 150:
        messages.error(
            request,
            'El nombre de la sub-base no puede superar 150 caracteres.',
        )
        return redirect('inventario:bases_productos')

    if SubBaseInventario.objects.filter(
        base_principal=base,
        nombre__iexact=nombre,
    ).exists():
        messages.error(
            request,
            'Ya existe una sub-base con ese nombre dentro de esta base.',
        )
        return redirect('inventario:bases_productos')

    try:
        with transaction.atomic():
            # 1. Bloquear primero la base principal.
            # Esto coordina la creación con el cierre de la base.
            base = (
                BaseInventario.objects
                .select_for_update()
                .get(pk=base.pk)
            )

            if base.creado_por_id != request.user.pk:
                messages.error(
                    request,
                    'No tienes permiso para crear sub-bases en esta base principal.',
                )
                return redirect('inventario:bases_productos')

            # 2. Revalidar el estado después de adquirir el bloqueo.
            if base.estado != 'ACTIVA' or base.fecha_cierre is not None:
                messages.error(
                    request,
                    'No puedes agregar sub-bases a una base principal cerrada.',
                )
                return redirect('inventario:bases_productos')

            # 3. Comprobar duplicados dentro de la transacción.
            if SubBaseInventario.objects.filter(
                base_principal=base,
                nombre__iexact=nombre,
            ).exists():
                messages.error(
                    request,
                    'Ya existe una sub-base con ese nombre dentro de esta base.',
                )
                return redirect('inventario:bases_productos')

            # 4. Crear la sub-base.
            subbase = SubBaseInventario.objects.create(
                base_principal=base,
                nombre=nombre,
                estado='ACTIVA',
                creado_por=base.creado_por,
            )

            # 5. Registrar auditoría en la misma transacción.
            LogAuditoria.objects.create(
                usuario=request.user,
                base_principal=base,
                subbase=subbase,
                accion='CREAR',
                modelo='SubBaseInventario',
                objeto_id=str(subbase.pk),
                descripcion=(
                    f'Se creó la sub-base "{subbase.nombre}" '
                    f'dentro de la base principal "{base.nombre}". '
                    'La sub-base está vacía y pendiente de importar Excel.'
                ),
                ip_direccion=get_client_ip(request),
            )

    except Exception:
        messages.error(
            request,
            'No fue posible crear la sub-base. '
            'Consulta el registro del servidor para identificar el error.',
        )
        return redirect('inventario:bases_productos')

    if not seleccionar_subbase_usuario(request, subbase):
        messages.error(
            request,
            'La sub-base se creó, pero no fue posible seleccionarla.',
        )
        return redirect('inventario:bases_productos')

    messages.success(
        request,
        f'Sub-base "{subbase.nombre}" creada y seleccionada correctamente. '
        'Ya puedes importar su Excel.',
    )

    return redirect('inventario:bases_productos')