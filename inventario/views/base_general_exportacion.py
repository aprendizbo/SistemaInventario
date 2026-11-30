from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect

from ..models import Producto, LogAuditoria
from ..models.producto import ProductoResource
from ..utils import get_client_ip

from .base_general_soporte import _es_administrador


@login_required
def exportar_base_general(request):
    if not _es_administrador(request):
        messages.error(
            request,
            'No tiene permisos para exportar la Base General.'
        )
        return redirect('inventario:lista_productos')

    productos = Producto.objects.all().order_by('descripcion', 'id')

    dataset = ProductoResource().export(productos)
    contenido = dataset.xlsx

    LogAuditoria.objects.create(
        usuario=request.user,
        accion='EXPORTAR',
        modelo='Producto',
        descripcion=(
            'Exportación completa de la Base General de Productos. '
            f'Total de productos: {productos.count()}.'
        ),
        ip_direccion=get_client_ip(request),
    )

    response = HttpResponse(
        contenido,
        content_type=(
            'application/vnd.openxmlformats-officedocument.'
            'spreadsheetml.sheet'
        ),
    )

    response['Content-Disposition'] = (
        'attachment; filename="base_general_productos.xlsx"'
    )

    return response
