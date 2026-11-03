import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render

from ..models import (
    BaseInventario,
    BaseProducto,
    EntradaInventario,
    MovimientoInventario,
    Producto,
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
def registrar_entrada(request):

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
            return redirect('inventario:registrar_entrada')

        if not cantidad_raw:
            messages.error(request, 'Debe indicar una cantidad.')
            return redirect('inventario:registrar_entrada')

        if not ubicacion_id:
            messages.error(
                request,
                'Debe seleccionar la ubicación donde ingresará el producto.'
            )
            return redirect('inventario:registrar_entrada')

        try:
            cantidad = int(cantidad_raw)
        except (TypeError, ValueError):
            messages.error(
                request,
                'La cantidad debe ser un número entero válido.'
            )
            return redirect('inventario:registrar_entrada')

        if cantidad <= 0:
            messages.error(
                request,
                'La cantidad debe ser mayor que cero.'
            )
            return redirect('inventario:registrar_entrada')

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
                    return redirect('inventario:registrar_entrada')

                # 2. Bloquear el producto.
                try:
                    producto = (
                        Producto.objects
                        .select_for_update()
                        .get(pk=producto_id)
                    )
                except Producto.DoesNotExist:
                    messages.error(request, 'El producto no existe.')
                    return redirect('inventario:registrar_entrada')

                if producto.estado != 'ACTIVO':
                    messages.error(
                        request,
                        'No se pueden registrar entradas para productos archivados.'
                    )
                    return redirect('inventario:registrar_entrada')

                # 3. Verificar que el producto pertenezca a esta base.
                pertenece_a_base = BaseProducto.objects.filter(
                    base=base_activa,
                    producto=producto,
                ).exists()

                if not pertenece_a_base:
                    messages.error(
                        request,
                        'El producto no pertenece a la base de inventario activa.'
                    )
                    return redirect('inventario:registrar_entrada')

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
                    return redirect('inventario:registrar_entrada')

                # 5. Obtener o crear el stock de esa ubicación.
                # El bloqueo previo del producto serializa las operaciones
                # que modifican sus existencias.
                stock_ubicacion, creado = (
                    StockUbicacion.objects
                    .select_for_update()
                    .get_or_create(
                        producto=producto,
                        ubicacion=ubicacion,
                        defaults={'cantidad': 0},
                    )
                )

                stock_anterior = producto.stock_teorico

                # 6. Actualizar stock por ubicación.
                stock_ubicacion.cantidad += cantidad
                stock_ubicacion.save(
                    update_fields=[
                        'cantidad',
                        'fecha_actualizacion',
                    ]
                )

                # 7. Actualizar stock general.
                producto.stock_teorico += cantidad
                producto.save(update_fields=['stock_teorico'])

                stock_posterior = producto.stock_teorico

                # 8. Registrar la entrada.
                EntradaInventario.objects.create(
                    base=base_activa,
                    producto=producto,
                    cantidad=cantidad,
                    ubicacion=ubicacion,
                    motivo=motivo,
                    observacion=observacion,
                    usuario=request.user,
                )

                # 9. Registrar el movimiento en Kardex.
                MovimientoInventario.objects.create(
                    base=base_activa,
                    producto=producto,
                    tipo='ENTRADA',
                    cantidad=cantidad,
                    stock_anterior=stock_anterior,
                    stock_posterior=stock_posterior,
                    ubicacion=ubicacion,
                    ubicacion_origen=None,
                    ubicacion_destino=ubicacion,
                    motivo=motivo,
                    observacion=observacion,
                    usuario=request.user,
                )

            messages.success(
                request,
                (
                    f'Entrada registrada correctamente. '
                    f'Se agregaron {cantidad} unidades de '
                    f'{producto.descripcion} en {ubicacion}.'
                )
            )

            return redirect('inventario:registrar_entrada')

        except Exception:
            logger.exception(
                'Error al registrar entrada. Producto ID: %s',
                producto_id,
            )
            messages.error(
                request,
                'No se pudo registrar la entrada. '
                'Revise los datos e intente nuevamente.'
            )
            return redirect('inventario:registrar_entrada')

    return render(
        request,
        'inventario/registrar_entrada.html',
        {
            'productos': productos,
            'ubicaciones': ubicaciones,
            'base_activa': base_formulario,
        }
    )