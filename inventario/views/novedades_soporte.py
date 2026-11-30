from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ..models import (
    Novedad,
    BaseInventario,
    SubBaseInventario,
    SesionInventario,
    ConteoDetalle,
    LogAuditoria,
)
from ..utils import subbases_accesibles
from ..services.conteos import (
    validar_cantidad_positiva,
    calcular_acumulado_seguro,
)
from .bases import get_client_ip
from .soporte_productos import subbase_pertenece_al_usuario


def _obtener_novedad_validada(
    request,
    novedad_id,
    sesion_resolucion_id=None,
):
    """
    Valida la novedad y la sesión donde se incorporará el producto.

    Orden de bloqueo:
    Base principal -> Subbase -> Sesiones -> Novedad.

    La sesión de origen puede estar cerrada.
    La sesión de resolución debe estar abierta.
    """

    referencia = get_object_or_404(
        Novedad.objects.select_related(
            'sesion',
            'sesion__subbase',
        ).filter(
            sesion__subbase__in=subbases_accesibles(request.user)
        ),
        id=novedad_id,
        estado='PENDIENTE',
    )

    sesion_origen_id = referencia.sesion_id
    subbase_id = referencia.sesion.subbase_id
    base_id = referencia.sesion.subbase.base_principal_id

    # 1. Bloquear base principal.
    base = BaseInventario.objects.select_for_update().get(
        id=base_id
    )

    if base.estado != 'ACTIVA' or base.fecha_cierre is not None:
        raise ValidationError(
            'La base principal ya no está activa o se encuentra cerrada.'
        )

    # 2. Bloquear subbase.
    subbase = (
        SubBaseInventario.objects
        .select_for_update()
        .select_related('base_principal')
        .get(
            id=subbase_id,
            base_principal=base,
        )
    )

    if not subbase_pertenece_al_usuario(subbase, request.user):
        raise ValidationError(
            'No tienes permiso para modificar novedades '
            'de inventarios pertenecientes a otro operario.'
        )

    if subbase.estado != 'ACTIVA' or subbase.fecha_cierre is not None:
        raise ValidationError('La subbase ya está cerrada.')

    if subbase.conciliacion_aplicada:
        raise ValidationError(
            'La subbase ya fue conciliada. No se permiten modificaciones.'
        )

    if not subbase.excel_importado:
        raise ValidationError(
            'La subbase todavía no tiene un Excel importado.'
        )

    # La sesión de resolución es obligatoria para asociar
    # una novedad, pero no para rechazarla.
    if sesion_resolucion_id is not None:
        try:
            sesion_resolucion_id = int(sesion_resolucion_id)
        except (TypeError, ValueError):
            raise ValidationError(
                'Debes seleccionar una sesión de incorporación válida.'
            )

    # 3. Bloquear las sesiones en orden estable.
    # Para un rechazo solo se bloquea la sesión de origen.
    ids_sesiones = {sesion_origen_id}
    if sesion_resolucion_id is not None:
        ids_sesiones.add(sesion_resolucion_id)

    sesiones_bloqueadas = {
        sesion.id: sesion
        for sesion in (
            SesionInventario.objects
            .select_for_update()
            .filter(
                id__in=sorted(ids_sesiones),
                subbase=subbase,
            )
            .order_by('id')
        )
    }

    sesion_origen = sesiones_bloqueadas.get(sesion_origen_id)
    sesion_resolucion = None

    if sesion_origen is None:
        raise ValidationError(
            'No fue posible validar la sesión original de la novedad.'
        )

    if sesion_resolucion_id is not None:
        sesion_resolucion = sesiones_bloqueadas.get(
            sesion_resolucion_id
        )

        if sesion_resolucion is None:
            raise ValidationError(
                'La sesión seleccionada no pertenece a esta subbase.'
            )

        if sesion_resolucion.estado != 'ABIERTA':
            raise ValidationError(
                'La sesión seleccionada ya está cerrada. '
                'Selecciona una sesión abierta.'
            )

    # 4. Bloquear la novedad, conservando su sesión de origen.
    novedad = get_object_or_404(
        Novedad.objects.select_for_update(),
        id=novedad_id,
        sesion=sesion_origen,
        estado='PENDIENTE',
    )

    return (
        base,
        subbase,
        sesion_origen,
        sesion_resolucion,
        novedad,
    )


def _registrar_conteo(
    sesion_resolucion,
    novedad,
    base_producto,
):
    """
    Registra la cantidad de la novedad en la sesión seleccionada,
    no necesariamente en la sesión donde se originó la novedad.
    """

    if (
        sesion_resolucion.subbase_id
        != base_producto.subbase_id
    ):
        raise ValidationError(
            'El producto no pertenece a la subbase de la sesión.'
        )

    validar_cantidad_positiva(
        novedad.cantidad,
        'La cantidad de la novedad',
    )

    conteo = (
        ConteoDetalle.objects
        .select_for_update()
        .filter(
            sesion=sesion_resolucion,
            base_producto=base_producto,
        )
        .first()
    )

    if conteo is None:
        return ConteoDetalle.objects.create(
            sesion=sesion_resolucion,
            base_producto=base_producto,
            cantidad=novedad.cantidad,
            usuario=novedad.usuario,
        )

    conteo.cantidad = calcular_acumulado_seguro(
        conteo.cantidad,
        novedad.cantidad,
        nombre='la cantidad del conteo',
    )
    conteo.usuario = novedad.usuario
    conteo.save(update_fields=['cantidad', 'usuario'])

    return conteo


def _registrar_auditoria(
    request,
    base,
    subbase,
    producto,
    accion,
    descripcion,
):
    LogAuditoria.objects.create(
        usuario=request.user,
        base_principal=base,
        subbase=subbase,
        accion=accion,
        modelo='Producto',
        objeto_id=str(producto.id),
        descripcion=descripcion,
        ip_direccion=get_client_ip(request),
    )


def _obtener_error(error):
    if isinstance(error, ValidationError):
        return ' '.join(error.messages)

    if isinstance(error, IntegrityError):
        return (
            'No fue posible completar la operación porque el registro '
            'entra en conflicto con otro existente. Verifique el código '
            'de barras y las asociaciones de esta subbase.'
        )

    return str(error)