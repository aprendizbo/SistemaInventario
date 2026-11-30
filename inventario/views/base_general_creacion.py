from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render

from ..forms import ProductoForm
from .base_general_soporte import (
    _es_administrador,
    _es_conflicto_codigo_barras_activo,
    _obtener_administrador_actual,
    _registrar_auditoria_maestro,
)


@login_required
def crear_producto_maestro(request):
    if not _es_administrador(request):
        messages.error(
            request,
            'No tiene permisos para crear productos maestros.',
        )
        return redirect('inventario:lista_productos')

    if request.method == 'POST':
        form = ProductoForm(request.POST)

        if form.is_valid():
            conflicto_codigo = False

            with transaction.atomic():
                actor_actual = _obtener_administrador_actual(request)

                if actor_actual is None:
                    messages.error(request, 'No autorizado.')
                    return redirect('inventario:lista_productos')

                producto = form.save(commit=False)
                producto.estado = 'ACTIVO'

                try:
                    with transaction.atomic():
                        producto.save()
                except IntegrityError as error:
                    if _es_conflicto_codigo_barras_activo(error):
                        conflicto_codigo = True
                    else:
                        raise
                else:
                    _registrar_auditoria_maestro(
                        request,
                        actor_actual,
                        'CREAR',
                        producto,
                        (
                            'Creación de producto en la Base General. '
                            f'Código: {producto.codigo_barras}.'
                        ),
                    )

            if conflicto_codigo:
                form.add_error(
                    'codigo_barras',
                    'Ya existe un producto activo con este código de barras.',
                )
            else:
                messages.success(
                    request,
                    'Producto registrado en la Base General.',
                )
                return redirect('inventario:lista_base_general')

    else:
        form = ProductoForm()

    return render(
        request,
        'inventario/crear_producto_maestro.html',
        {'form': form},
    )
