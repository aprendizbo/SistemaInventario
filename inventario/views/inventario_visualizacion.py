from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from ..models import (
    BaseProducto,
    ConteoDetalle,
    SesionInventario,
)
from ..utils import bases_accesibles, subbases_accesibles


def _construir_datos_subbase(subbase):
    """
    Construye los datos de consulta de una subbase.

    Cada sesión conserva su propio conteo. Los productos incorporados
    mediante novedades se identifican desde su sesión de incorporación.
    Esta función no modifica ningún registro.
    """

    sesiones = list(
        SesionInventario.objects
        .filter(subbase=subbase)
        .order_by('fecha_inicio', 'id')
    )

    productos = list(
        BaseProducto.objects
        .filter(subbase=subbase)
        .select_related('producto', 'sesion_incorporacion')
        .order_by('descripcion', 'id')
    )

    posiciones_sesiones = {
        sesion.id: posicion
        for posicion, sesion in enumerate(sesiones)
    }

    registros_conteo = (
        ConteoDetalle.objects
        .filter(sesion__subbase=subbase)
        .values_list(
            'base_producto_id',
            'sesion_id',
            'cantidad',
        )
    )

    mapa_conteos = {
        (producto_id, sesion_id): cantidad
        for producto_id, sesion_id, cantidad in registros_conteo
    }

    filas = []
    total_stock = 0
    total_valorizado = Decimal('0.0000')

    for producto in productos:
        stock = producto.stock_teorico
        costo = producto.precio_articulo
        valorizado = Decimal(stock) * costo

        total_stock += stock
        total_valorizado += valorizado

        sesion_incorporacion_id = producto.sesion_incorporacion_id

        posicion_incorporacion = posiciones_sesiones.get(
            sesion_incorporacion_id
        )

        conteos_producto = []

        for posicion, sesion in enumerate(sesiones):
            clave = (producto.id, sesion.id)
            cantidad = mapa_conteos.get(clave)

            if sesion_incorporacion_id == sesion.id:
                if cantidad is not None:
                    celda = {
                        'tipo': 'INCORPORADO_CONTEO',
                        'cantidad': cantidad,
                        'diferencia': cantidad - stock,
                    }
                else:
                    celda = {
                        'tipo': 'INCORPORADO',
                        'cantidad': None,
                        'diferencia': None,
                    }

            elif (
                sesion_incorporacion_id is not None
                and posicion_incorporacion is not None
                and posicion < posicion_incorporacion
            ):
                celda = {
                    'tipo': 'NO_EXISTIA',
                    'cantidad': None,
                    'diferencia': None,
                }

            elif cantidad is not None:
                celda = {
                    'tipo': 'CONTEO',
                    'cantidad': cantidad,
                    'diferencia': cantidad - stock,
                }

            else:
                celda = {
                    'tipo': 'SIN_CONTAR',
                    'cantidad': None,
                    'diferencia': None,
                }

            conteos_producto.append(celda)

        filas.append({
            'producto': producto,
            'stock': stock,
            'costo': costo,
            'valorizado': valorizado,
            'conteos': conteos_producto,
        })

    return {
        'subbase': subbase,
        'sesiones': sesiones,
        'filas': filas,
        'total_productos': len(productos),
        'total_sesiones': len(sesiones),
        'total_stock': total_stock,
        'total_valorizado': total_valorizado,
        'total_columnas': 6 + (len(sesiones) * 2),
    }


@login_required
@require_GET
def visualizar_inventario(request, subbase_id):
    """
    Visor individual de solo lectura de una subbase.
    """

    subbase = get_object_or_404(
        subbases_accesibles(request.user),
        pk=subbase_id,
    )

    datos = _construir_datos_subbase(subbase)

    contexto = {
        **datos,
        'base': subbase.base_principal,
    }

    return render(
        request,
        'inventario/visualizar_inventario.html',
        contexto,
    )


@login_required
@require_GET
def visualizar_base_inventario(request, base_id):
    """
    Visor de solo lectura de una base principal y todas sus subbases.

    Cada subbase conserva sus propios productos, stock y sesiones.
    No se mezclan conteos ni se modifican registros.
    """

    base = get_object_or_404(
        bases_accesibles(request.user),
        pk=base_id,
    )

    subbases = (
        subbases_accesibles(request.user)
        .filter(base_principal=base)
        .order_by('fecha_creacion', 'id')
    )

    datos_subbases = [
        _construir_datos_subbase(subbase)
        for subbase in subbases
    ]

    contexto = {
        'base': base,
        'datos_subbases': datos_subbases,
        'total_subbases': len(datos_subbases),
        'total_productos': sum(
            datos['total_productos']
            for datos in datos_subbases
        ),
        'total_sesiones': sum(
            datos['total_sesiones']
            for datos in datos_subbases
        ),
        'total_stock': sum(
            datos['total_stock']
            for datos in datos_subbases
        ),
        'total_valorizado': sum(
            (
                datos['total_valorizado']
                for datos in datos_subbases
            ),
            Decimal('0.0000'),
        ),
    }

    return render(
        request,
        'inventario/visualizar_base_inventario.html',
        contexto,
    )
