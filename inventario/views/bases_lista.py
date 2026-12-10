"""Vistas de bases de inventario, separadas por responsabilidad."""

from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from ..models import SubBaseInventario, Bodega
from ..utils import (
    bases_accesibles,
    subbases_accesibles,
    get_base_seleccionada,
    get_subbase_seleccionada,
)


@login_required
def bases_productos(request):
    """
    Muestra las bases principales accesibles y sus subbases.
    También proporciona las bodegas activas que no tienen
    ningún inventario abierto.
    """
    bases = bases_accesibles(request.user).prefetch_related(
        Prefetch(
            'subbases',
            queryset=subbases_accesibles(request.user).order_by(
                '-fecha_creacion',
                '-id',
            ),
            to_attr='subbases_visibles',
        )
    )
    base_seleccionada = get_base_seleccionada(request)
    subbase_seleccionada = get_subbase_seleccionada(request)

    subbases = SubBaseInventario.objects.none()
    if base_seleccionada:
        subbases = subbases_accesibles(
            request.user
        ).filter(
            base_principal=base_seleccionada
        ).order_by(
            '-fecha_creacion',
            '-id',
        )

    # Bodegas que pueden utilizarse para abrir otro inventario.
    bodegas_disponibles = (
        Bodega.objects
        .filter(activa=True)
        .exclude(
            inventarios__estado='ACTIVA',
            inventarios__fecha_cierre__isnull=True,
        )
        .order_by('nombre', 'sigla')
        .distinct()
    )

    contexto = {
        'bases': bases,
        'base_seleccionada': base_seleccionada,
        'subbases': subbases,
        'subbase_seleccionada': subbase_seleccionada,
        'bodegas_disponibles': bodegas_disponibles,
        'total_bases_activas': bases.filter(
            estado='ACTIVA',
            fecha_cierre__isnull=True,
        ).count(),
        'total_subbases': subbases.count(),
        'total_subbases_activas': subbases.filter(
            estado='ACTIVA',
            conciliacion_aplicada=False,
            fecha_cierre__isnull=True,
        ).count(),
    }

    return render(
        request,
        'inventario/bases_productos.html',
        contexto,
    )