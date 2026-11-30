from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render

from ..forms import ProductoForm
from ..models import Producto
from .base_general_soporte import (
    _es_administrador,
    _es_conflicto_codigo_barras_activo,
    _obtener_administrador_actual,
    _registrar_auditoria_maestro,
)


@login_required
def editar_producto_maestro(request, producto_id):
    if not _es_administrador(request):
        messages.error(
            request,
            'No tiene permisos para editar productos maestros.',
        )
        return redirect('inventario:lista_productos')

    if request.method == 'POST':
        form = None
        producto = None
        actualizado = False

        with transaction.atomic():
            actor_actual = _obtener_administrador_actual(request)

            if actor_actual is None:
                messages.error(request, 'No autorizado.')
                return redirect('inventario:lista_productos')

            producto = get_object_or_404(
                Producto.objects.select_for_update(),
                pk=producto_id,
            )

            form = ProductoForm(
                request.POST,
                instance=producto,
            )

            if form.is_valid():
                try:
                    with transaction.atomic():
                        producto_actualizado = form.save()
                except IntegrityError as error:
                    if _es_conflicto_codigo_barras_activo(error):
                        form.add_error(
                            'codigo_barras',
                            (
                                'Ya existe otro producto activo con este '
                                'código de barras.'
                            ),
                        )
                    else:
                        raise
                else:
                    _registrar_auditoria_maestro(
                        request,
                        actor_actual,
                        'MODIFICAR',
                        producto_actualizado,
                        (
                            'Modificación de producto en la Base General. '
                            f'Código: {producto_actualizado.codigo_barras}.'
                        ),
                    )
                    actualizado = True

        if actualizado:
            messages.success(
                request,
                'Producto maestro actualizado correctamente.',
            )
            return redirect('inventario:lista_base_general')

    else:
        producto = get_object_or_404(Producto, pk=producto_id)
        form = ProductoForm(instance=producto)

    return render(
        request,
        'inventario/editar_producto_maestro.html',
        {
            'form': form,
            'producto': producto,
        },
    )
