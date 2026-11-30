from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404

from ..models import Producto, BaseInventario, BaseProducto
from ..forms import BaseProductoForm
from .soporte_productos import (
    subbase_pertenece_al_usuario,
    obtener_subbase_para_escritura,
    registrar_auditoria,
)


@login_required
def editar_producto(request, producto_id):

    subbase = obtener_subbase_para_escritura(request)

    if subbase is None:
        messages.error(
            request,
            'Debe seleccionar una subbase propia y activa.'
        )
        return redirect('inventario:lista_productos')

    asociacion = get_object_or_404(
        BaseProducto.objects.select_related(
            'producto',
            'subbase',
            'subbase__base_principal',
        ),
        pk=producto_id,
        subbase=subbase,
    )

    if request.method == 'POST':

        form = BaseProductoForm(
            request.POST,
            instance=asociacion,
            subbase=subbase,
        )

        if form.is_valid():
            try:
                with transaction.atomic():

                    base_bloqueada = (
                        BaseInventario.objects
                        .select_for_update()
                        .get(pk=subbase.base_principal_id)
                    )

                    subbase_bloqueada = (
                        type(subbase).objects
                        .select_for_update()
                        .select_related('base_principal')
                        .get(
                            pk=subbase.pk,
                            base_principal_id=base_bloqueada.pk,
                        )
                    )

                    if not subbase_pertenece_al_usuario(
                        subbase_bloqueada,
                        request.user,
                    ):
                        raise ValueError(
                            'No tiene permisos para modificar esta subbase.'
                        )

                    if (
                        subbase_bloqueada.estado != 'ACTIVA'
                        or subbase_bloqueada.fecha_cierre is not None
                        or subbase_bloqueada.conciliacion_aplicada
                        or subbase_bloqueada.base_principal.estado != 'ACTIVA'
                        or subbase_bloqueada.base_principal.fecha_cierre is not None
                    ):
                        raise ValueError(
                            'La subbase ya no está disponible para modificaciones.'
                        )

                    asociacion_bloqueada = (
                        BaseProducto.objects
                        .select_for_update()
                        .get(
                            pk=asociacion.pk,
                            subbase=subbase_bloqueada,
                        )
                    )

                    datos = form.cleaned_data

                    # Solo se permite asociar un producto maestro activo.
                    producto_maestro = (
                        Producto.objects
                        .select_for_update()
                        .filter(
                            codigo_barras=datos['codigo_barras'],
                            estado='ACTIVO',
                        )
                        .first()
                    )

                    if producto_maestro is None:
                        raise ValueError(
                            'El código indicado no existe en la Base General '
                            'o está archivado. No se puede modificar la asociación.'
                        )

                    asociacion_bloqueada.producto = producto_maestro
                    asociacion_bloqueada.codigo_barras = datos['codigo_barras']
                    asociacion_bloqueada.numero_articulo = datos['numero_articulo']
                    asociacion_bloqueada.descripcion = datos['descripcion']
                    asociacion_bloqueada.stock_teorico = datos['stock_teorico']
                    asociacion_bloqueada.precio_articulo = datos['precio_articulo']

                    asociacion_bloqueada.save(
                        update_fields=[
                            'producto',
                            'codigo_barras',
                            'numero_articulo',
                            'descripcion',
                            'stock_teorico',
                            'precio_articulo',
                        ]
                    )

                    registrar_auditoria(
                        request=request,
                        accion='MODIFICAR',
                        subbase=subbase_bloqueada,
                        modelo='BaseProducto',
                        objeto_id=asociacion_bloqueada.pk,
                        descripcion=(
                            f'Modificación de producto dentro de la subbase '
                            f'{subbase_bloqueada.nombre}. '
                            f'Código: {asociacion_bloqueada.codigo_barras}. '
                            f'El catálogo maestro no fue modificado.'
                        ),
                    )

                messages.success(
                    request,
                    'Producto actualizado correctamente en esta subbase.'
                )

                return redirect('inventario:lista_productos')

            except Exception as error:
                messages.error(
                    request,
                    f'Error al editar el producto: {str(error)}'
                )

    else:
        form = BaseProductoForm(
            instance=asociacion,
            subbase=subbase,
        )

    return render(
        request,
        'inventario/editar_producto.html',
        {
            'form': form,
            'producto': asociacion,
            'subbase_activa': subbase,
        }
    )
