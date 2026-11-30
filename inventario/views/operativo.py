from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum
from django.shortcuts import render, redirect

from inventario.models import BaseProducto
from inventario.utils import get_subbase_seleccionada


@login_required
def inventario_operativo(request):
    subbase = get_subbase_seleccionada(request)

    if subbase is None:
        messages.warning(
            request,
            'Primero debes seleccionar una base y una sub-base '
            'para consultar el inventario operativo.',
        )
        return redirect('inventario:bases_productos')

    query = request.GET.get('q', '').strip()

    productos = BaseProducto.objects.filter(
        subbase=subbase
    ).order_by('descripcion', 'codigo_barras')

    if query:
        productos = productos.filter(
            Q(codigo_barras__icontains=query) |
            Q(numero_articulo__icontains=query) |
            Q(descripcion__icontains=query)
        )

    total_productos = productos.count()

    total_unidades = (
        productos.aggregate(
            total=Sum('stock_teorico')
        )['total'] or 0
    )

    context = {
        'productos': productos,
        'query': query,
        'total_productos': total_productos,
        'total_unidades': total_unidades,
        'subbase': subbase,
    }

    return render(
        request,
        'inventario/inventario_operativo.html',
        context
    )
