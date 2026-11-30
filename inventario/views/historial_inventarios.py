from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render

from ..models import (
    BaseInventario,
    SubBaseInventario,
    SesionInventario,
    ConteoDetalle,
    HistorialProducto,
)
from ..utils import bases_accesibles


@login_required
def historial_inventarios(request):
    """
    Consulta de solo lectura de las bases principales cerradas,
    sus subbases, sesiones, conteos e historial de conciliación.
    """

    bases = (
        bases_accesibles(request.user)
        .filter(
            Q(estado='CERRADA')
            | Q(fecha_cierre__isnull=False)
            | Q(subbases__conciliacion_aplicada=True)
        )
        .distinct()
        .select_related('creado_por', 'cerrado_por')
        .order_by('-fecha_cierre', '-id')
    )

    # Determinar cuáles bases pueden descargar su informe definitivo.
    for base in bases:
        estados_subbases = list(
            SubBaseInventario.objects
            .filter(base_principal=base)
            .values_list('estado', 'conciliacion_aplicada')
        )
        base.puede_descargar_excel = (
            base.estado == 'CERRADA'
            and base.fecha_cierre is not None
            and bool(estados_subbases)
            and all(
                estado == 'CERRADA' and conciliada
                for estado, conciliada in estados_subbases
            )
        )

    base_seleccionada = None
    subbase_seleccionada = None
    sesion_seleccionada = None

    subbases = SubBaseInventario.objects.none()
    sesiones = SesionInventario.objects.none()
    conteos = ConteoDetalle.objects.none()
    historial_productos = HistorialProducto.objects.none()

    base_id = request.GET.get('base_id')
    subbase_id = request.GET.get('subbase_id')
    sesion_id = request.GET.get('sesion_id')

    if base_id:
        base_seleccionada = bases.filter(pk=base_id).first()

    if base_seleccionada:
        subbases = (
            SubBaseInventario.objects
            .filter(base_principal=base_seleccionada)
            .select_related('creado_por', 'cerrado_por', 'conciliado_por')
            .order_by('nombre', 'id')
        )

    if subbase_id and base_seleccionada:
        subbase_seleccionada = subbases.filter(pk=subbase_id).first()

    if subbase_seleccionada:
        sesiones = (
            SesionInventario.objects
            .filter(subbase=subbase_seleccionada)
            .select_related('creado_por')
            .order_by('fecha_inicio', 'id')
        )

        historial_productos = (
            HistorialProducto.objects
            .filter(subbase=subbase_seleccionada)
            .select_related('producto', 'sesion_final')
            .order_by('descripcion', 'id')
        )

    if sesion_id and subbase_seleccionada:
        sesion_seleccionada = sesiones.filter(pk=sesion_id).first()

    if sesion_seleccionada:
        conteos = (
            ConteoDetalle.objects
            .filter(sesion=sesion_seleccionada)
            .select_related(
                'base_producto',
                'base_producto__producto',
                'usuario',
            )
            .order_by('base_producto__descripcion', 'id')
        )

    contexto = {
        'bases': bases,
        'base_seleccionada': base_seleccionada,
        'subbases': subbases,
        'subbase_seleccionada': subbase_seleccionada,
        'sesiones': sesiones,
        'sesion_seleccionada': sesion_seleccionada,
        'conteos': conteos,
        'historial_productos': historial_productos,
    }

    return render(
        request,
        'inventario/historial_inventarios.html',
        contexto,
    )