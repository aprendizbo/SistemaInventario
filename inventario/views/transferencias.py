from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render

from inventario.forms import TransferenciaInventarioForm
from inventario.models import (
    BaseInventario,
    MovimientoInventario,
    Producto,
    TransferenciaInventario,
    StockUbicacion,
    Ubicacion,
)


@login_required
def registrar_transferencia(request):

    if request.method == 'POST':

        form = TransferenciaInventarioForm(request.POST)

        if form.is_valid():

            try:
                with transaction.atomic():

                    # 1. BLOQUEAR Y OBTENER LA BASE ACTIVA (Orden correcto: primero la base)
                    base_activa = (
                        BaseInventario.objects
                        .select_for_update()
                        .filter(
                            estado='ACTIVA',
                            conciliacion_aplicada=False,
                            fecha_cierre__isnull=True
                        )
                        .order_by('-id')
                        .first()
                    )

                    if not base_activa:
                        form.add_error(
                            None,
                            'No hay una base de inventario activa y sin conciliar disponible.'
                        )
                        return render(
                            request,
                            'inventario/transferencias.html',
                            {'form': form}
                        )

                    transferencia = form.save(commit=False)
                    transferencia.usuario = request.user
                    transferencia.base = base_activa  # VINCULAR A LA BASE ACTIVA

                    producto_id = transferencia.producto_id
                    cantidad = transferencia.cantidad
                    origen_id = transferencia.ubicacion_origen_id
                    destino_id = transferencia.ubicacion_destino_id

                    # 2. Bloquear primero el producto.
                    producto = (
                        Producto.objects
                        .select_for_update()
                        .get(pk=producto_id)
                    )

                    if producto.estado != 'ACTIVO':
                        form.add_error(
                            'producto',
                            'No se pueden transferir productos archivados.'
                        )
                        return render(
                            request,
                            'inventario/transferencias.html',
                            {'form': form}
                        )

                    # 3. Validar cantidad.
                    if cantidad <= 0:
                        form.add_error(
                            'cantidad',
                            'La cantidad a transferir debe ser mayor que cero.'
                        )
                        return render(
                            request,
                            'inventario/transferencias.html',
                            {'form': form}
                        )

                    # 4. Validar que las ubicaciones sean diferentes.
                    if origen_id == destino_id:
                        form.add_error(
                            'ubicacion_destino',
                            'La ubicación de origen y destino deben ser diferentes.'
                        )
                        return render(
                            request,
                            'inventario/transferencias.html',
                            {'form': form}
                        )

                    # 5. Bloquear ambas ubicaciones en orden de ID.
                    ubicaciones = list(
                        Ubicacion.objects
                        .select_for_update()
                        .filter(
                            pk__in=[origen_id, destino_id],
                            activa=True
                        )
                        .order_by('pk')
                    )

                    ubicaciones_por_id = {
                        ubicacion.pk: ubicacion
                        for ubicacion in ubicaciones
                    }

                    if len(ubicaciones_por_id) != 2:
                        form.add_error(
                            None,
                            'Una de las ubicaciones seleccionadas no existe '
                            'o se encuentra inactiva.'
                        )
                        return render(
                            request,
                            'inventario/transferencias.html',
                            {'form': form}
                        )

                    origen = ubicaciones_por_id[origen_id]
                    destino = ubicaciones_por_id[destino_id]

                    # 6. Bloquear los stocks existentes en orden de ubicación.
                    stocks = list(
                        StockUbicacion.objects
                        .select_for_update()
                        .filter(
                            producto=producto,
                            ubicacion_id__in=[origen_id, destino_id]
                        )
                        .order_by('ubicacion_id')
                    )

                    stocks_por_ubicacion = {
                        stock.ubicacion_id: stock
                        for stock in stocks
                    }

                    stock_origen = stocks_por_ubicacion.get(origen_id)

                    if not stock_origen:
                        form.add_error(
                            'ubicacion_origen',
                            'El producto no tiene stock registrado '
                            'en la ubicación de origen.'
                        )
                        return render(
                            request,
                            'inventario/transferencias.html',
                            {'form': form}
                        )

                    # 7. Validar disponibilidad en origen.
                    if cantidad > stock_origen.cantidad:
                        form.add_error(
                            'cantidad',
                            f'No hay stock suficiente en la ubicación de origen. '
                            f'Stock disponible: {stock_origen.cantidad}.'
                        )
                        return render(
                            request,
                            'inventario/transferencias.html',
                            {'form': form}
                        )

                    # 8. Guardar el stock general anterior.
                    stock_anterior = producto.stock_teorico

                    # 9. Descontar unidades del origen.
                    stock_origen.cantidad -= cantidad
                    stock_origen.save(
                        update_fields=[
                            'cantidad',
                            'fecha_actualizacion'
                        ]
                    )

                    # 10. Obtener o crear el stock del destino.
                    stock_destino = stocks_por_ubicacion.get(destino_id)

                    if not stock_destino:
                        stock_destino = StockUbicacion.objects.create(
                            producto=producto,
                            ubicacion=destino,
                            cantidad=0
                        )

                    # 11. Sumar unidades al destino.
                    stock_destino.cantidad += cantidad
                    stock_destino.save(
                        update_fields=[
                            'cantidad',
                            'fecha_actualizacion'
                        ]
                    )

                    # 12. Guardar la transferencia.
                    transferencia.save()

                    # 13. Registrar el movimiento en el Kardex vinculado a la base.
                    MovimientoInventario.objects.create(
                        base=base_activa, # VINCULAR A LA BASE ACTIVA
                        producto=producto,
                        tipo='TRANSFERENCIA',
                        cantidad=cantidad,
                        stock_anterior=stock_anterior,
                        stock_posterior=producto.stock_teorico,
                        ubicacion=destino,
                        ubicacion_origen=origen,
                        ubicacion_destino=destino,
                        motivo=transferencia.motivo,
                        observacion=transferencia.observacion,
                        usuario=request.user,
                    )

                messages.success(
                    request,
                    f'Transferencia registrada correctamente. '
                    f'{cantidad} unidades trasladadas de '
                    f'{origen} a {destino}.'
                )

                return redirect('inventario:lista_transferencias')

            except Producto.DoesNotExist:
                messages.error(
                    request,
                    'El producto seleccionado ya no está disponible.'
                )

            except Ubicacion.DoesNotExist:
                messages.error(
                    request,
                    'Una de las ubicaciones seleccionadas ya no está disponible.'
                )

            except Exception as e:
                messages.error(
                    request,
                    f'No se pudo realizar la transferencia: {str(e)}. '
                    'No se guardaron cambios. Verifica los datos e inténtalo nuevamente.'
                )

    else:
        form = TransferenciaInventarioForm()

    return render(
        request,
        'inventario/transferencias.html',
        {'form': form}
    )


@login_required
def lista_transferencias(request):

    transferencias_lista = (
        TransferenciaInventario.objects
        .select_related(
            'producto',
            'ubicacion_origen',
            'ubicacion_destino',
            'usuario',
        )
        .order_by('-id')
    )

    return render(
        request,
        'inventario/lista_transferencias.html',
        {
            'transferencias': transferencias_lista,
        }
    )