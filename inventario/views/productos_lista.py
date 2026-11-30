from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

from ..models import BaseProducto
from ..utils import get_base_seleccionada, get_subbase_seleccionada


@login_required
def lista_productos(request):
    query = request.GET.get('q', '').strip()

    base_seleccionada = get_base_seleccionada(request)
    subbase = get_subbase_seleccionada(request)

    if subbase is not None:
        productos_list = (
            BaseProducto.objects
            .filter(subbase=subbase)
            .select_related('producto', 'subbase')
            .order_by('-id')
        )
    else:
        productos_list = BaseProducto.objects.none()

    if query:
        productos_list = productos_list.filter(
            Q(codigo_barras__icontains=query)
            | Q(numero_articulo__icontains=query)
            | Q(descripcion__icontains=query)
        )

    paginator = Paginator(productos_list, 50)

    page_obj = paginator.get_page(
        request.GET.get('page')
    )

    return render(
        request,
        'inventario/lista_productos.html',
        {
            'page_obj': page_obj,
            'query': query,
            'base_activa': base_seleccionada,
            'subbase_activa': subbase,
        }
    )
