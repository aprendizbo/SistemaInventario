
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render

from inventario.models import Producto, StockUbicacion, Ubicacion


@login_required
def distribuir_stock(request, producto_id):

    producto = get_object_or_404(
        Producto,
        id=producto_id
    )

    if producto.estado != 'ACTIVO':
        messages.error(
            request,
            'No se puede distribuir stock de un producto archivado.'
        )
        return redirect('inventario:inventario_operativo')

    # ==========================================================
    # FUNCIÓN PARA CARGAR LA INFORMACIÓN DE LA VISTA
    # ==========================================================

    def obtener_contexto():
        ubicaciones = (
            Ubicacion.objects
            .filter(activa=True)
            .order_by('rack', 'espacio', 'nivel')
        )

        stocks = (
            StockUbicacion.objects
            .filter(producto=producto)
            .select_related('ubicacion')
            .order_by(
                'ubicacion__rack',
                'ubicacion__espacio',
                'ubicacion__nivel'
            )
        )

        stock_distribuido = sum(
            stock.cantidad for stock in stocks
        )

        diferencia = (
            producto.stock_teorico - stock_distribuido
        )

        return {
            'producto': producto,
            'ubicaciones': ubicaciones,
            'stocks': stocks,
            'stock_distribuido': stock_distribuido,
            'diferencia': diferencia,
        }

    # ==========================================================
    # PROCESAR DISTRIBUCIÓN
    # ==========================================================

    if request.method == 'POST':

        ubicacion_id = request.POST.get('ubicacion')
        cantidad_raw = request.POST.get(
            'cantidad',
            ''
        ).strip()

        errores = []

        # ------------------------------------------------------
        # VALIDACIÓN 1: UBICACIÓN
        # ------------------------------------------------------

        if not ubicacion_id:
            errores.append(
                'Debe seleccionar una ubicación.'
            )

        # ------------------------------------------------------
        # VALIDACIÓN 2: CANTIDAD
        # ------------------------------------------------------

        try:
            cantidad = int(cantidad_raw)

        except (TypeError, ValueError):
            cantidad = 0
            errores.append(
                'La cantidad debe ser un número entero.'
            )

        if cantidad <= 0:
            errores.append(
                'La cantidad debe ser mayor que cero.'
            )

        # ------------------------------------------------------
        # MOSTRAR ERRORES DE VALIDACIÓN
        # ------------------------------------------------------

        if errores:
            for error in errores:
                messages.error(request, error)

            return render(
                request,
                'inventario/distribuir_stock.html',
                obtener_contexto()
            )

        # ======================================================
        # GUARDAR DISTRIBUCIÓN CON BLOQUEO TRANSACCIONAL
        # ======================================================

        try:
            with transaction.atomic():

                # 1. BLOQUEAR EL PRODUCTO.
                producto_bloqueado = (
                    Producto.objects
                    .select_for_update()
                    .get(id=producto_id)
                )

                if producto_bloqueado.estado != 'ACTIVO':
                    messages.error(
                        request,
                        'El producto fue archivado. '
                        'No se puede distribuir su stock.'
                    )
                    return redirect(
                        'inventario:inventario_operativo'
                    )

                # 2. BLOQUEAR Y VALIDAR LA UBICACIÓN.
                ubicacion = (
                    Ubicacion.objects
                    .select_for_update()
                    .filter(
                        id=ubicacion_id,
                        activa=True
                    )
                    .first()
                )

                if not ubicacion:
                    messages.error(
                        request,
                        'La ubicación seleccionada no está disponible.'
                    )
                    return redirect(
                        'inventario:distribuir_stock',
                        producto_id=producto.id
                    )

                # 3. RECALCULAR EL STOCK DENTRO DE LA TRANSACCIÓN.
                stock_distribuido = (
                    StockUbicacion.objects
                    .filter(producto=producto_bloqueado)
                    .aggregate(
                        total=Sum('cantidad')
                    )['total'] or 0
                )

                stock_teorico = (
                    producto_bloqueado.stock_teorico or 0
                )

                nuevo_total = stock_distribuido + cantidad

                # 4. IMPEDIR QUE SE SUPERE EL STOCK TEÓRICO.
                if nuevo_total > stock_teorico:
                    exceso = nuevo_total - stock_teorico

                    max_permitido = max(
                        stock_teorico - stock_distribuido,
                        0
                    )

                    messages.error(
                        request,
                        (
                            f'La distribución supera el stock teórico '
                            f'en {exceso} unidades. '
                            f'Solo puede distribuir '
                            f'{max_permitido} unidades adicionales.'
                        )
                    )

                    return redirect(
                        'inventario:distribuir_stock',
                        producto_id=producto.id
                    )

                # 5. CREAR O ACTUALIZAR EL STOCK DE LA UBICACIÓN.
                stock, creado = (
                    StockUbicacion.objects
                    .get_or_create(
                        producto=producto_bloqueado,
                        ubicacion=ubicacion,
                        defaults={'cantidad': 0}
                    )
                )

                stock.cantidad += cantidad

                stock.save(
                    update_fields=[
                        'cantidad',
                        'fecha_actualizacion'
                    ]
                )

            messages.success(
                request,
                (
                    f'Se asignaron {cantidad} unidades '
                    f'a {ubicacion}.'
                )
            )

            return redirect(
                'inventario:distribuir_stock',
                producto_id=producto.id
            )

        except Producto.DoesNotExist:
            messages.error(
                request,
                'El producto ya no existe.'
            )

        except Exception as e:
            messages.error(
                request,
                f'No se pudo actualizar la distribución: {e}'
            )

    # ==========================================================
    # MOSTRAR VISTA
    # ==========================================================

    return render(
        request,
        'inventario/distribuir_stock.html',
        obtener_contexto()
    )
