import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render

from ..models import (
    BaseInventario,
    BaseProducto,
    MovimientoInventario,
    Producto,
    SalidaInventario,
    StockUbicacion,
    Ubicacion,
)

logger = logging.getLogger(__name__)


def obtener_base_operativa():
    """
    Devuelve la base activa únicamente si ya tiene el Excel importado.
    """
    return (
        BaseInventario.objects
        .filter(
            estado='ACTIVA',
            conciliacion_aplicada=False,
            fecha_cierre__isnull=True,
            excel_importado=True,
        )
        .order_by('-id')
        .first()
    )


@login_required
def registrar_salida(request):

    base_formulario = obtener_base_operativa()

    if base_formulario:
        productos = (
            Producto.objects
            .filter(
                estado='ACTIVO',
                bases_historicas__base=base_formulario,
            )
            .distinct()
            .order_by('descripcion')
        )
    else:
        productos = Producto.objects.none()

    ubicaciones = (
        Ubicacion.objects
        .filter(activa=True)
        .order_by('rack', 'espacio', 'nivel')
    )

    if request.method == 'POST':

        producto_id = request.POST.get('producto')
        cantidad_raw = request.POST.get('cantidad', '').strip()
        ubicacion_id = request.POST.get('ubicacion')
        motivo = request.POST.get('motivo', '').strip()
        observacion = request.POST.get('observacion', '').strip()

        if not producto_id:
            messages.error(request, 'Debe seleccionar un producto.')
            return redirect('inventario:registrar_salida')

        if not cantidad_raw:
            messages.error(request, 'Debe indicar una cantidad.')
            return redirect('inventario:registrar_salida')

        if not ubicacion_id:
            messages.error(
                request,
                'Debe seleccionar la ubicación de donde saldrá el producto.'
            )
            return redirect('inventario:registrar_salida')

        try:
            cantidad = int(cantidad_raw)
        except (TypeError, ValueError):
            messages.error(
                request,
                'La cantidad debe ser un número entero válido.'
            )
            return redirect('inventario:registrar_salida')

        if cantidad <= 0:
            messages.error(
                request,
                'La cantidad debe ser mayor que cero.'
            )
            return redirect('inventario:registrar_salida')

        try:
            with transaction.atomic():

                # 1. Bloquear y obtener la base activa.
                base_activa = (
                    BaseInventario.objects
                    .select_for_update()
                    .filter(
                        estado='ACTIVA',
                        conciliacion_aplicada=False,
                        fecha_cierre__isnull=True,
                        excel_importado=True,
                    )
                    .order_by('-id')
                    .first()
                )

                if not base_activa:
                    messages.error(
                        request,
                        'No existe una base activa con el Excel importado.'
                    )
                    return redirect('inventario:registrar_salida')

                # 2. Bloquear el producto dentro de la transacción.
                try:
                    producto = (
                        Producto.objects
                        .select_for_update()
                        .get(pk=producto_id)
                    )
                except Producto.DoesNotExist:
                    messages.error(request, 'El producto no existe.')
                    return redirect('inventario:registrar_salida')

                if producto.estado != 'ACTIVO':
                    messages.error(
                        request,
                        'No se pueden registrar salidas para productos archivados.'
                    )
                    return redirect('inventario:registrar_salida')

                # 3. Verificar que pertenezca a la base activa.
                pertenece_a_base = BaseProducto.objects.filter(
                    base=base_activa,
                    producto=producto,
                ).exists()

                if not pertenece_a_base:
                    messages.error(
                        request,
                        'El producto no pertenece a la base de inventario activa.'
                    )
                    return redirect('inventario:registrar_salida')

                # 4. Bloquear y validar la ubicación.
                ubicacion = (
                    Ubicacion.objects
                    .select_for_update()
                    .filter(
                        pk=ubicacion_id,
                        activa=True,
                    )
                    .first()
                )

                if not ubicacion:
                    messages.error(
                        request,
                        'La ubicación seleccionada no existe o está inactiva.'
                    )
                    return redirect('inventario:registrar_salida')

                # 5. Bloquear el stock de esa ubicación.
                stock_ubicacion = (
                    StockUbicacion.objects
                    .select_for_update()
                    .filter(
                        producto=producto,
                        ubicacion=ubicacion,
                    )
                    .first()
                )

                if not stock_ubicacion:
                    messages.error(
                        request,
                        f'El producto no tiene stock registrado en {ubicacion}.'
                    )
                    return redirect('inventario:registrar_salida')

                if stock_ubicacion.cantidad < cantidad:
                    messages.error(
                        request,
                        f'No hay suficiente stock en {ubicacion}. '
                        f'Stock disponible en esta ubicación: '
                        f'{stock_ubicacion.cantidad}.'
                    )
                    return redirect('inventario:registrar_salida')

                if producto.stock_teorico < cantidad:
                    messages.error(
                        request,
                        'El stock total del producto es insuficiente. '
                        f'Stock disponible: {producto.stock_teorico}.'
                    )
                    return redirect('inventario:registrar_salida')

                # 6. Guardar stock anterior.
                stock_anterior = producto.stock_teorico

                # 7. Descontar stock de la ubicación.
                stock_ubicacion.cantidad -= cantidad
                stock_ubicacion.save(
                    update_fields=[
                        'cantidad',
                        'fecha_actualizacion',
                    ]
                )

                # 8. Descontar stock general.
                producto.stock_teorico -= cantidad
                producto.save(update_fields=['stock_teorico'])

                stock_posterior = producto.stock_teorico

                # 9. Registrar la salida.
                SalidaInventario.objects.create(
                    base=base_activa,
                    producto=producto,
                    cantidad=cantidad,
                    ubicacion=ubicacion,
                    motivo=motivo,
                    observacion=observacion,
                    usuario=request.user,
                )

                # 10. Registrar el movimiento en Kardex.
                MovimientoInventario.objects.create(
                    base=base_activa,
                    producto=producto,
                    tipo='SALIDA',
                    cantidad=cantidad,
                    stock_anterior=stock_anterior,
                    stock_posterior=stock_posterior,
                    ubicacion=ubicacion,
                    ubicacion_origen=ubicacion,
                    ubicacion_destino=None,
                    motivo=motivo,
                    observacion=observacion,
                    usuario=request.user,
                )

            messages.success(
                request,
                (
                    f'Salida registrada correctamente. '
                    f'Se retiraron {cantidad} unidades de '
                    f'{producto.descripcion} desde {ubicacion}.'
                )
            )

            return redirect('inventario:registrar_salida')

        except Exception:
            logger.exception(
                'Error al registrar salida. Producto ID: %s',
                producto_id,
            )
            messages.error(
                request,
                'No se pudo registrar la salida. '
                'Revise los datos e intente nuevamente.'
            )
            return redirect('inventario:registrar_salida')

    stock_ubicaciones = (
        StockUbicacion.objects
        .select_related('producto', 'ubicacion')
        .filter(
            ubicacion__activa=True,
            producto__estado='ACTIVO',
            producto__bases_historicas__base=base_formulario,
        )
        if base_formulario
        else StockUbicacion.objects.none()
    )

    return render(
        request,
        'inventario/registrar_salida.html',
        {
            'productos': productos,
            'ubicaciones': ubicaciones,
            'stock_ubicaciones': stock_ubicaciones,
            'base_activa': base_formulario,
        }
    )