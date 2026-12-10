from decimal import Decimal, InvalidOperation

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
from ..services.conteos import validar_cantidad_no_negativa
from ..utils import subbases_accesibles
from .novedades_soporte import (
    _obtener_novedad_validada,
    _registrar_auditoria,
    _obtener_error,
)
from .soporte_productos import subbase_pertenece_al_usuario


def _validar_precio_articulo(valor):
    """
    Valida un precio obligatorio, no negativo y con máximo
    cuatro decimales. El valor cero es válido.
    """

    if valor is None or not str(valor).strip():
        raise ValidationError(
            'Debes ingresar el precio unitario del producto.'
        )

    try:
        precio = Decimal(str(valor).strip())
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError(
            'El precio unitario debe ser un número decimal válido.'
        )

    if not precio.is_finite():
        raise ValidationError(
            'El precio unitario debe ser un número decimal válido.'
        )

    if precio < 0:
        raise ValidationError(
            'El precio unitario no puede ser negativo.'
        )

    try:
        precio_validado = precio.quantize(Decimal('0.0001'))
    except InvalidOperation:
        raise ValidationError(
            'El precio unitario supera el rango permitido.'
        )

    if precio != precio_validado:
        raise ValidationError(
            'El precio unitario admite máximo cuatro decimales.'
        )

    # DecimalField(max_digits=12, decimal_places=4):
    # máximo ocho dígitos enteros y cuatro decimales.
    if precio_validado >= Decimal('100000000'):
        raise ValidationError(
            'El precio unitario supera el máximo permitido.'
        )

    return precio_validado


@login_required
def asociar_novedad(request, novedad_id):
    """
    Asocia una novedad al producto activo del Catálogo General.

    La asociación se incorpora en la sesión original de la novedad,
    con stock inicial y precio ingresados por el operario.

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

    precio_ingresado = ''
    stock_inicial_ingresado = str(referencia.cantidad)

    if request.method == 'POST':
        precio_ingresado = request.POST.get(
            'precio_articulo',
            '',
        )
        stock_inicial_ingresado = request.POST.get(
            'stock_inicial',
            '',
        )

        try:
            precio_articulo = _validar_precio_articulo(
                precio_ingresado
            )
            try:
                stock_inicial = int(stock_inicial_ingresado)
            except (TypeError, ValueError):
                raise ValidationError(
                    'El stock inicial debe ser un numero entero.'
                )
            validar_cantidad_no_negativa(
                stock_inicial,
                'El stock inicial',
            )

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

                # La unicidad del código se controla en toda la bodega:
                # no puede estar asociado a otra subbase de esta misma
                # BaseInventario, pero sí puede existir en otra bodega.
                if BaseProducto.objects.filter(
                    subbase__base_principal=base,
                    codigo_barras=codigo_detectado,
                ).exists():
                    raise ValidationError(
                        'Ese código de barras ya está registrado '
                        'en otra asociación de esta misma bodega. '
                        'No se puede cruzar entre sus subbases.'
                    )

                if BaseProducto.objects.filter(
                    subbase=subbase,
                    producto=producto,
                ).exists():
                    raise ValidationError(
                        'El producto seleccionado ya está asociado '
                        'a esta subbase.'
                    )

                BaseProducto.objects.create(
                    subbase=subbase,
                    producto=producto,
                    codigo_barras=codigo_detectado,
                    numero_articulo=producto.numero_articulo,
                    descripcion=producto.descripcion,
                    stock_teorico=stock_inicial,
                    precio_articulo=precio_articulo,
                    sesion_incorporacion=sesion_origen,
                )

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
                        f"Cantidad detectada en la novedad: "
                        f"{novedad.cantidad}. "
                        f"Stock teorico inicial ingresado: "
                        f"{stock_inicial}. "
                        f"Precio unitario ingresado por el operario: "
                        f"{precio_articulo:.4f}. "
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
                    f'"{sesion_origen.nombre}", con stock inicial '
                    f'{stock_inicial} y precio unitario '
                    f'{precio_articulo:.4f}. '
                    'La cantidad detectada se uso como valor sugerido. '
                    'El Catalogo General no fue modificado.'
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
            'precio_articulo': precio_ingresado,
            'stock_inicial': stock_inicial_ingresado,
        },
    )
