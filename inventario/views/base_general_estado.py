from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from ..models import Producto
from .base_general_soporte import (
    _es_administrador,
    _es_conflicto_codigo_barras_activo,
    _obtener_administrador_actual,
    _registrar_auditoria_maestro,
)


@login_required
@require_POST
def cambiar_estado_producto_maestro(request, producto_id):
    if not _es_administrador(request):
        messages.error(
            request,
            'No tiene permisos para modificar la Base General.',
        )
        return redirect('inventario:lista_productos')

    conflicto_codigo = False
    producto_no_existe = False
    descripcion_estado = None

    with transaction.atomic():
        actor_actual = _obtener_administrador_actual(request)

        if actor_actual is None:
            messages.error(request, 'No autorizado.')
            return redirect('inventario:lista_productos')

        producto = (
            Producto.objects.select_for_update()
            .filter(pk=producto_id)
            .first()
        )

        if producto is None:
            producto_no_existe = True
        else:
            nuevo_estado = (
                'ARCHIVADO'
                if producto.estado == 'ACTIVO'
                else 'ACTIVO'
            )

            if nuevo_estado == 'ACTIVO':
                conflicto_codigo = (
                    Producto.objects
                    .filter(
                        codigo_barras=producto.codigo_barras,
                        estado='ACTIVO',
                    )
                    .exclude(pk=producto.pk)
                    .exists()
                )

            if not conflicto_codigo:
                try:
                    with transaction.atomic():
                        producto.estado = nuevo_estado
                        producto.save(update_fields=['estado'])
                except IntegrityError as error:
                    if _es_conflicto_codigo_barras_activo(error):
                        conflicto_codigo = True

                    else:
                        raise
            if not conflicto_codigo:
                descripcion_estado = (
                    'Archivado'
                    if nuevo_estado == 'ARCHIVADO'
                    else 'Reactivado'
                )

                _registrar_auditoria_maestro(
                    request,
                    actor_actual,
                    'MODIFICAR',
                    producto,
                    (
                        f'{descripcion_estado} de producto en la '
                        'Base General. '
                        f'Código: {producto.codigo_barras}.'
                    ),
                )

    if producto_no_existe:
        messages.error(
            request,
            'El producto solicitado no existe.',
        )
    elif conflicto_codigo:
        messages.error(
            request,
            (
                'No se puede reactivar: ya existe otro producto activo '
                'con ese código de barras.'
            ),
        )
    else:
        messages.success(
            request,
            f'Producto {descripcion_estado.lower()} correctamente.',
        )

    return redirect('inventario:lista_base_general')
