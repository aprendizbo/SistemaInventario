from django.shortcuts import render
from django.contrib.auth.decorators import login_required

from ..models import Novedad
from ..utils import subbases_accesibles


@login_required
def lista_novedades(request):
    """
    Muestra las novedades pendientes de subbases accesibles.
    La sesión de origen puede estar cerrada; la novedad seguirá
    disponible mientras la subbase permanezca activa y sin conciliar.
    """

    subbases = subbases_accesibles(request.user)

    novedades = (
        Novedad.objects
        .select_related(
            'sesion',
            'sesion__subbase',
            'sesion__subbase__base_principal',
            'usuario',
            'producto_catalogo',
        )
        .filter(
            estado='PENDIENTE',
            sesion__subbase__in=subbases,
            sesion__subbase__estado='ACTIVA',
            sesion__subbase__fecha_cierre__isnull=True,
            sesion__subbase__conciliacion_aplicada=False,
            sesion__subbase__excel_importado=True,
            sesion__subbase__base_principal__estado='ACTIVA',
            sesion__subbase__base_principal__fecha_cierre__isnull=True,
        )
        .order_by('-id')
    )

    return render(
        request,
        'inventario/novedades.html',
        {'novedades': novedades},
    )