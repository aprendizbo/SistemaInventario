from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction, IntegrityError
from django.core.exceptions import ValidationError

from ..models import (
    Novedad,
    Producto,
    BaseProducto,
)
from ..utils import subbases_accesibles
from .novedades_soporte import (
    _obtener_novedad_validada,
    _registrar_auditoria,
    _obtener_error,
)
from .soporte_productos import subbase_pertenece_al_usuario
from ..services.conteos import validar_cantidad_positiva


@login_required
def asociar_novedad(request, novedad_id):
    """
    Asocia una novedad al producto activo del Catálogo General.

    El producto se incorpora cronológicamente en la sesión original
    de la novedad. Su cantidad constituye el stock inicial local.
    No se crea un ConteoDetalle ni se modifica el producto maestro.
    """

    referencia = get_object_or_404(
        Novedad.objects.select_related(
            'sesion',
            'sesion__subbase',
            'sesion__subbase__base_principal',
            'producto_catalogo',
        ).filter(
            sesion__subbase__in=subbases_accesibles(request.user)
        ),
        id=novedad_id,
        estado='PENDIENTE',
    )

    if not subbase_pertenece_al_usuario(
        referencia.sesion.subbase,
        request.user,
    ):
        messages.error(
            request,
            'No tienes permiso para resolver novedades '
            'de inventarios pertenecientes a otros operarios.',
        )
        return redirect('inventario:lista_novedades')

    codigo_referencia = (
        referencia.codigo_barras_detectado or ''
    ).strip()

    producto_referencia = referencia.producto_catalogo

    if (
        not codigo_referencia
        or producto_referencia is None
        or producto_referencia.estado != 'ACTIVO'
        or producto_referencia.codigo_barras_activo
        != codigo_referencia
    ):
        messages.error(
            request,
            (
                'ALERTA: este código de barras no tiene '
                'un producto activo coincidente en el Catálogo General. '
                'No está permitido enlazarlo ni incorporarlo al inventario. '
                'La novedad permanece pendiente de revisión.'
            )
        )
        return redirect('inventario:lista_novedades')

    if request.method == 'POST':
        try:
            with transaction.atomic():
                (
                    base,
                    subbase,
                    sesion_origen,
                    _sesion_resolucion,
                    novedad,
                ) = _obtener_novedad_validada(
                    request,
                    novedad_id,
                )

                codigo_detectado = (
                    novedad.codigo_barras_detectado or ''
                ).strip()

                if not codigo_detectado:
                    raise ValidationError(
                        'La novedad no tiene un código de barras válido.'
                    )

                validar_cantidad_positiva(
                    novedad.cantidad,
                    'La cantidad de la novedad',
                )

                producto = (
                    Producto.objects
                    .select_for_update()
                    .filter(
                        id=novedad.producto_catalogo_id,
                        estado='ACTIVO',
                        codigo_barras_activo=codigo_detectado,
                    )
                    .first()
                )

                if producto is None:
                    raise ValidationError(
                        'ALERTA: el producto del Catálogo General '
                        'no coincide con el código detectado o ya no '
                        'está activo. No se permite asociarlo.'
                    )

                if BaseProducto.objects.filter(
                    subbase=subbase,
                    codigo_barras=codigo_detectado,
                ).exists():
                    raise ValidationError(
                        'Ese código ya está registrado en esta subbase.'
                    )

                if BaseProducto.objects.filter(
                    subbase=subbase,
                    producto=producto,
                ).exists():
                    raise ValidationError(
                        'El producto seleccionado ya está asociado '
                        'a esta subbase.'
                    )

                # La incorporación corresponde a la sesión en la que
                # se detectó la novedad, no a una sesión posterior.
                # La cantidad es el stock inicial local de la subbase.
                base_producto = BaseProducto.objects.create(
                    subbase=subbase,
                    producto=producto,
                    codigo_barras=codigo_detectado,
                    numero_articulo=producto.numero_articulo,
                    descripcion=producto.descripcion,
                    stock_teorico=novedad.cantidad,
                    precio_articulo=producto.precio_articulo,
                    sesion_incorporacion=sesion_origen,
                )

                # IMPORTANTE:
                # No crear ConteoDetalle aquí.
                # La novedad representa el stock inicial, no un conteo físico.

                codigo_original = producto.codigo_barras

                _registrar_auditoria(
                    request=request,
                    base=base,
                    subbase=subbase,
                    producto=producto,
                    accion='AJUSTE',
                    descripcion=(
                        f"Novedad asociada en la base '{base.nombre}', "
                        f"subbase '{subbase.nombre}'. "
                        f"Código detectado: '{codigo_detectado}'. "
                        f"Código original del producto conservado: "
                        f"'{codigo_original}'. "
                        f"Sesión de origen e incorporación: "
                        f"'{sesion_origen.nombre}'. "
                        f"Stock inicial local proveniente de la novedad: "
                        f"{novedad.cantidad}. "
                        "No se creó un registro de conteo físico "
                        "ni se modificó el Catálogo General."
                    ),
                )

                novedad.estado = 'ASOCIADA'
                novedad.save(update_fields=['estado'])

            messages.success(
                request,
                (
                    'Novedad asociada correctamente. El producto quedó '
                    f'incorporado desde la sesión original '
                    f'"{sesion_origen.nombre}", con '
                    f'{novedad.cantidad} unidades como stock inicial. '
                    'Los conteos físicos comenzarán en las sesiones '
                    'posteriores. El Catálogo General no fue modificado.'
                )
            )

            return redirect('inventario:lista_novedades')

        except (
            ValidationError,
            ValueError,
            IntegrityError,
        ) as error:
            messages.error(
                request,
                _obtener_error(error),
            )

    return render(
        request,
        'inventario/asociar_novedad.html',
        {
            'novedad': referencia,
            'producto': producto_referencia,
        },
    )