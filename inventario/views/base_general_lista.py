
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import redirect, render

from ..models import Producto
from .base_general_soporte import _es_administrador


@login_required
def lista_base_general(request):
    if not _es_administrador(request):
        messages.error(request, 'No tiene permisos para administrar la Base General.')
        return redirect('inventario:lista_productos')

    query = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', 'ACTIVO')

    productos = Producto.objects.all()

    if estado in ('ACTIVO', 'ARCHIVADO'):
        productos = productos.filter(estado=estado)

    if query:
        productos = productos.filter(
            Q(codigo_barras__icontains=query)
            | Q(numero_articulo__icontains=query)
            | Q(descripcion__icontains=query)
        )

    paginator = Paginator(productos.order_by('descripcion', 'id'), 50)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'inventario/base_general.html',
        {
            'page_obj': page_obj,
            'query': query,
            'estado_seleccionado': estado,
            'total_activos': Producto.objects.filter(estado='ACTIVO').count(),
            'total_archivados': Producto.objects.filter(estado='ARCHIVADO').count(),
        },
    )
