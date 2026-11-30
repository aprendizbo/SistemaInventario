"""Vistas de bases de inventario, separadas por responsabilidad."""

from django.shortcuts import get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from ..utils import (
    bases_accesibles,
    subbases_accesibles,
    seleccionar_base_usuario,
    seleccionar_subbase_usuario,
    get_base_seleccionada,
)



@login_required
@require_POST
def seleccionar_base(request):
    """
    Selecciona una base principal y limpia la sub-base anterior.
    """

    base_id = request.POST.get('base_id')

    if not base_id or not str(base_id).isdigit():
        messages.error(
            request,
            'La base principal seleccionada no es válida.',
        )
        return redirect('inventario:bases_productos')

    base = get_object_or_404(
        bases_accesibles(request.user),
        pk=int(base_id),
    )

    if not seleccionar_base_usuario(request, base):
        messages.error(
            request,
            'No tienes permiso para seleccionar esta base.',
        )
        return redirect('inventario:bases_productos')

    if base.estado == 'CERRADA' or base.fecha_cierre is not None:
        messages.warning(
            request,
            f'La base "{base.nombre}" está cerrada. '
            'Puedes consultar su información, pero no realizar operaciones.',
        )
    else:
        messages.success(
            request,
            f'Base principal "{base.nombre}" seleccionada. '
            'Ahora selecciona una de sus sub-bases.',
        )

    return redirect('inventario:bases_productos')


@login_required
@require_POST
def seleccionar_subbase(request):
    """
    Selecciona una sub-base perteneciente a la base principal activa
    en la sesión del usuario.
    """

    subbase_id = request.POST.get('subbase_id')

    if not subbase_id or not str(subbase_id).isdigit():
        messages.error(
            request,
            'La sub-base seleccionada no es válida.',
        )
        return redirect('inventario:bases_productos')

    base = get_base_seleccionada(request)

    if base is None:
        messages.error(
            request,
            'Primero debes seleccionar una base principal.',
        )
        return redirect('inventario:bases_productos')

    subbase = get_object_or_404(
        subbases_accesibles(request.user),
        pk=int(subbase_id),
        base_principal=base,
    )

    if not seleccionar_subbase_usuario(request, subbase):
        messages.error(
            request,
            'No tienes permiso para seleccionar esta sub-base.',
        )
        return redirect('inventario:bases_productos')

    if (
        subbase.estado == 'CERRADA'
        or subbase.fecha_cierre is not None
        or subbase.conciliacion_aplicada
    ):
        messages.warning(
            request,
            f'La sub-base "{subbase.nombre}" está cerrada o conciliada. '
            'Puedes consultar su información histórica, '
            'pero no realizar nuevas operaciones.',
        )
    else:
        messages.success(
            request,
            f'Sub-base "{subbase.nombre}" seleccionada correctamente.',
        )

    return redirect('inventario:bases_productos')
