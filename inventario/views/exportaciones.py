from io import BytesIO

import pandas as pd

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect

from ..models import BaseProducto
from ..utils import get_subbase_seleccionada

from .soporte_productos import registrar_auditoria




@login_required
def exportar_excel(request):

    subbase = get_subbase_seleccionada(request)

    if subbase is None:
        messages.error(
            request,
            'Debe seleccionar una subbase para exportar.'
        )
        return redirect('inventario:lista_productos')

    if not subbase.excel_importado:
        messages.error(
            request,
            'La subbase seleccionada no tiene productos importados.'
        )
        return redirect('inventario:lista_productos')

    productos = (
        BaseProducto.objects
        .filter(subbase=subbase)
        .order_by('id')
    )

    if not productos.exists():
        messages.error(
            request,
            'No existen productos para exportar.'
        )
        return redirect('inventario:lista_productos')

    datos = []

    for producto in productos:
        datos.append({
            'Referencia': producto.numero_articulo,
            'Descripción': producto.descripcion,
            'Código de barras': producto.codigo_barras,
            'Stock': producto.stock_teorico,
            'Costo': str(producto.precio_articulo),
        })

    df = pd.DataFrame(datos)

    archivo_memoria = BytesIO()

    with pd.ExcelWriter(
        archivo_memoria,
        engine='openpyxl',
    ) as writer:
        df.to_excel(
            writer,
            index=False,
            sheet_name='Inventario',
        )

    archivo_memoria.seek(0)

    registrar_auditoria(
        request=request,
        accion='EXPORTAR',
        subbase=subbase,
        modelo='BaseProducto',
        descripcion=(
            f'Exportación del inventario de la subbase '
            f'{subbase.nombre}. '
            f'Base principal: {subbase.base_principal.nombre}. '
            f'Total de productos: {len(datos)}.'
        ),
    )

    response = HttpResponse(
        archivo_memoria.getvalue(),
        content_type=(
            'application/vnd.openxmlformats-officedocument.'
            'spreadsheetml.sheet'
        ),
    )

    response['Content-Disposition'] = (
        f'attachment; filename="inventario_subbase_{subbase.pk}.xlsx"'
    )

    return response
