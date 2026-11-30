
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, get_object_or_404

from ..models import Novedad
from ..utils import subbases_accesibles


@login_required
def crear_desde_novedad(request, novedad_id):
    """
    Bloquea la creación de productos maestros desde novedades.

    Un código que no existe en el Catálogo General no puede
    convertirse en producto ni incorporarse a un conteo.
    """

    novedad = get_object_or_404(
        Novedad.objects.select_related(
            'sesion',
            'sesion__subbase',
            'sesion__subbase__base_principal',
        ).filter(
            sesion__subbase__in=subbases_accesibles(request.user)
        ),
        id=novedad_id,
        estado='PENDIENTE',
    )

    messages.error(
        request,
        (
            'ALERTA: no está permitido crear productos '
            'desde novedades. El código '
            f'{novedad.codigo_barras_detectado or "SIN CÓDIGO"} '
            'debe existir previamente en el Catálogo General. '
            'La novedad permanece pendiente de revisión.'
        )
    )

    return redirect('inventario:lista_novedades')
