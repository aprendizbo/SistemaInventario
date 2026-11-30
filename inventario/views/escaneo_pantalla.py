"""Vista que presenta la pantalla de escaneo."""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render

from ..models import SesionInventario, ConteoDetalle
from .escaneo_soporte import (
    es_propietario,
    validar_subbase_activa,
)

@login_required
def pantalla_escaner(request, sesion_id):
    sesion = get_object_or_404(
        SesionInventario.objects.select_related(
            'subbase',
            'subbase__base_principal',
            'creado_por',
        ),
        id=sesion_id,
    )

    if not es_propietario(sesion.subbase, request.user):
        return JsonResponse(
            {'status': 'error', 'message': 'No tienes permiso para acceder a esta sesión.'},
            status=403,
        )

    if (
        sesion.estado != 'ABIERTA'
        or not validar_subbase_activa(sesion.subbase)
        or not sesion.subbase.excel_importado
    ):
        return JsonResponse(
            {'status': 'error', 'message': 'La sesión o su sub-base no está disponible para escanear.'},
            status=400,
        )

    recientes = (
        ConteoDetalle.objects
        .filter(sesion=sesion)
        .select_related('base_producto')
        .order_by('-id')[:5]
    )

    return render(
        request,
        'inventario/escaner.html',
        {
            'sesion': sesion,
            'recientes': recientes,
        },
    )
