from django.core.exceptions import ValidationError


MAX_CANTIDAD = 4_294_967_295


def validar_cantidad_positiva(cantidad, nombre='La cantidad'):
    """
    Valida una cantidad entera positiva dentro del rango UINT32.

    Se utiliza, entre otros casos, para las novedades:
    una novedad no puede registrarse con cantidad cero.
    """

    if isinstance(cantidad, bool) or not isinstance(cantidad, int):
        raise ValidationError(
            f'{nombre} debe ser un número entero.'
        )

    if cantidad <= 0:
        raise ValidationError(
            f'{nombre} debe ser mayor que cero.'
        )

    if cantidad > MAX_CANTIDAD:
        raise ValidationError(
            f'{nombre} supera el máximo permitido '
            f'({MAX_CANTIDAD:,}).'
        )

    return cantidad


def validar_cantidad_no_negativa(cantidad, nombre='La cantidad'):
    """
    Valida una cantidad entera entre cero y el máximo UINT32.

    Se utiliza para los conteos de productos conocidos.
    El cero representa que el producto fue verificado y no
    tiene unidades físicas.
    """

    if isinstance(cantidad, bool) or not isinstance(cantidad, int):
        raise ValidationError(
            f'{nombre} debe ser un número entero.'
        )

    if cantidad < 0:
        raise ValidationError(
            f'{nombre} no puede ser negativa.'
        )

    if cantidad > MAX_CANTIDAD:
        raise ValidationError(
            f'{nombre} supera el máximo permitido '
            f'({MAX_CANTIDAD:,}).'
        )

    return cantidad


def calcular_acumulado_seguro(
    cantidad_actual,
    cantidad_agregada,
    nombre='La cantidad',
    permitir_cero=False,
):
    """
    Calcula el nuevo acumulado sin permitir desbordamientos UINT32.

    Por defecto, la cantidad agregada debe ser positiva.
    permitir_cero=True se reserva para conteos de productos
    conocidos, donde registrar cero también confirma el conteo.

    Debe ejecutarse dentro de una transacción y después de obtener
    los bloqueos necesarios sobre la sesión y el registro afectado.
    """

    if (
        isinstance(cantidad_actual, bool)
        or not isinstance(cantidad_actual, int)
        or cantidad_actual < 0
        or cantidad_actual > MAX_CANTIDAD
    ):
        raise ValidationError(
            f'El valor actual de {nombre.lower()} no es válido.'
        )

    if permitir_cero:
        validar_cantidad_no_negativa(
            cantidad_agregada,
            'La cantidad que se desea agregar',
        )
    else:
        validar_cantidad_positiva(
            cantidad_agregada,
            'La cantidad que se desea agregar',
        )

    if cantidad_agregada > MAX_CANTIDAD - cantidad_actual:
        raise ValidationError(
            f'La operación supera el máximo permitido de '
            f'{MAX_CANTIDAD:,}. '
            f'Cantidad actual: {cantidad_actual:,}. '
            f'Cantidad que se desea agregar: {cantidad_agregada:,}.'
        )

    return cantidad_actual + cantidad_agregada