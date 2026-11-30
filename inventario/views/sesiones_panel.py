from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from ..models import SesionInventario
from ..utils import (
    get_subbase_seleccionada,
    subbases_accesibles,
)
from .sesiones_soporte import subbase_permite_escritura
from .soporte_productos import subbase_pertenece_al_usuario


@login_required
def panel_sesiones(request):
    subbases = subbases_accesibles(request.user)
    seleccionada = get_subbase_seleccionada(request)

    subbase = None

    if seleccionada is not None:
        subbase = subbases.filter(pk=seleccionada.pk).select_related(
            'base_principal'
        ).first()

    base_cerrada = bool(
        subbase
        and (
            subbase.base_principal.estado == 'CERRADA'
            or subbase.base_principal.fecha_cierre is not None
        )
    )

    sesiones = SesionInventario.objects.none()

    if subbase is not None:
        sesiones = (
            SesionInventario.objects
            .filter(subbase_id=subbase.pk)
            .select_related(
                'subbase',
                'subbase__base_principal',
                'creado_por',
            )
            .order_by('-fecha_inicio', '-id')
        )

    puede_crear_sesion = bool(
        subbase
        and not base_cerrada
        and subbase_pertenece_al_usuario(subbase, request.user)
        and subbase_permite_escritura(subbase)
        and subbase.excel_importado
    )

    return render(
        request,
        'inventario/panel_sesiones.html',
        {
            'sesiones': sesiones,
            'subbase_activa': subbase,
            'base_cerrada': base_cerrada,
            'puede_crear_sesion': puede_crear_sesion,
        },
    )