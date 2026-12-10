"""Servicio transaccional para el procesamiento de escaneos."""

from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError

from ..models import (
    BaseInventario,
    SubBaseInventario,
    BaseProducto,
    SesionInventario,
    ConteoDetalle,
    Novedad,
    Producto,
    LogAuditoria,
)
from .conteos import (
    calcular_acumulado_seguro,
    validar_cantidad_no_negativa,
)
from .permisos import subbase_pertenece_al_usuario as es_propietario
from .subbases import validar_subbase_activa


def procesar_escaneo(
    usuario,
    sesion_id,
    codigo,
    cantidad_ingresada,
    ip_direccion,
):
    """
    Registra un escaneo dentro de una transacción.

    Devuelve una tupla (datos, código_http).

    Los productos conocidos aceptan cantidad cero.
    Los códigos desconocidos continúan requiriendo cantidad positiva.
    """

    # Validación inicial: acepta cero, pero no negativos,
    # booleanos, decimales ni valores superiores a UINT32.
    validar_cantidad_no_negativa(
        cantidad_ingresada,
        'La cantidad ingresada',
    )

    with transaction.atomic():

        sesion_inicial = (
            SesionInventario.objects
            .select_related('subbase', 'subbase__base_principal')
            .get(id=sesion_id)
        )

        subbase_id = sesion_inicial.subbase_id
        base_id = sesion_inicial.subbase.base_principal_id

        base = (
            BaseInventario.objects
            .select_for_update()
            .get(id=base_id)
        )

        subbase = (
            SubBaseInventario.objects
            .select_for_update()
            .select_related('base_principal')
            .get(id=subbase_id, base_principal_id=base.id)
        )

        if not es_propietario(subbase, usuario):
            return {
                'status': 'error',
                'message': 'No tienes permiso para modificar esta sub-base.',
            }, 403

        if not validar_subbase_activa(subbase):
            return {
                'status': 'error',
                'message': (
                    'La sub-base o su base principal no está activa '
                    'o ya fue conciliada.'
                ),
            }, 400

        if not subbase.excel_importado:
            return {
                'status': 'error',
                'message': (
                    'La sub-base todavía no tiene una importación de Excel.'
                ),
            }, 400

        sesion = (
            SesionInventario.objects
            .select_for_update()
            .get(id=sesion_id, subbase_id=subbase.id)
        )

        if sesion.estado != 'ABIERTA':
            return {
                'status': 'error',
                'message': (
                    'La sesión está cerrada. '
                    'No se pueden registrar más conteos.'
                ),
            }, 400

        try:
            base_producto = (
                BaseProducto.objects
                .select_related('producto')
                .get(subbase=subbase, codigo_barras=codigo)
            )

        except BaseProducto.DoesNotExist:

            # Si no coincide el codigo de barras, buscar por referencia.
            try:
                base_producto = (
                    BaseProducto.objects
                    .select_related('producto')
                    .get(subbase=subbase, numero_articulo=codigo)
                )

            except BaseProducto.DoesNotExist:
                # Solo si tampoco existe la referencia, crear novedad.

                # Un código desconocido no puede registrar cero.
                # No se crea ni se modifica ninguna novedad.
                if cantidad_ingresada == 0:
                    return {
                        'status': 'error',
                        'message': (
                            'No se puede registrar cantidad cero para un '
                            'código que no pertenece a esta sub-base.'
                        ),
                    }, 400

                # Buscar el c?digo en el Cat?logo General.
                # Solo se consideran productos activos.
                producto_catalogo = (
                    Producto.objects
                    .filter(codigo_barras_activo=codigo)
                    .first()
                )

                novedad = (
                    Novedad.objects
                    .select_for_update()
                    .filter(
                        sesion=sesion,
                        codigo_barras_detectado=codigo,
                        motivo='NO_EXISTE',
                    )
                    .first()
                )

                if novedad:
                    novedad.cantidad = calcular_acumulado_seguro(
                        novedad.cantidad,
                        cantidad_ingresada,
                        nombre='la cantidad de la novedad',
                    )
                    novedad.usuario = usuario
                    novedad.producto_catalogo = producto_catalogo
                    novedad.save(
                        update_fields=[
                            'cantidad',
                            'usuario',
                            'producto_catalogo',
                        ]
                    )

                else:
                    novedad = Novedad.objects.create(
                        sesion=sesion,
                        codigo_barras_detectado=codigo,
                        motivo='NO_EXISTE',
                        usuario=usuario,
                        cantidad=cantidad_ingresada,
                        producto_catalogo=producto_catalogo,
                    )

                LogAuditoria.objects.create(
                    usuario=usuario,
                    base_principal_id=base_id,
                    subbase=subbase,
                    accion='CREAR',
                    modelo='Novedad',
                    objeto_id=str(novedad.id),
                    descripcion=(
                        f'Código no registrado [{codigo}] '
                        f'en sesión "{sesion.nombre}". '
                        f'Sub-base: {subbase.nombre}. '
                        f'Cantidad acumulada: {novedad.cantidad}.'
                    ),
                    ip_direccion=ip_direccion,
                )

                return {
                    'status': 'novedad',
                    'tipo': (
                        'encontrado_catalogo'
                        if producto_catalogo
                        else 'no_encontrado_catalogo'
                    ),
                    'message': (
                        f'Codigo [{codigo}] no pertenece a esta subbase. '
                        + (
                            f'Encontrado en Catalogo General: '
                            f'{producto_catalogo.descripcion}. '
                            if producto_catalogo
                            else 'Tampoco existe en Catalogo General. '
                        )
                        + 'Guardado en Novedades.'
                    ),
                    'codigo': codigo,
                    'cantidad': novedad.cantidad,
                    'producto_catalogo': (
                        {
                            'id': producto_catalogo.id,
                            'descripcion': producto_catalogo.descripcion,
                            'numero_articulo': producto_catalogo.numero_articulo,
                            'codigo_barras': producto_catalogo.codigo_barras,
                        }
                        if producto_catalogo
                        else None
                    ),
                }, 200

            except BaseProducto.MultipleObjectsReturned:
                return {
                    'status': 'error',
                    'message': (
                        f'La referencia [{codigo}] esta duplicada '
                        'en esta sub-base. No se registro el conteo.'
                    ),
                }, 400

        except BaseProducto.MultipleObjectsReturned:
            return {
                'status': 'error',
                'message': (
                    f'Existen códigos duplicados [{codigo}] '
                    'en esta sub-base.'
                ),
            }, 400

        producto = base_producto.producto

        if producto.estado != 'ACTIVO':
            return {
                'status': 'error',
                'message': (
                    'El producto maestro asociado no está activo.'
                ),
            }, 400

        conteo = (
            ConteoDetalle.objects
            .select_for_update()
            .filter(sesion=sesion, base_producto=base_producto)
            .first()
        )

        if conteo:
            conteo.cantidad = calcular_acumulado_seguro(
                conteo.cantidad,
                cantidad_ingresada,
                nombre='la cantidad del conteo',
                permitir_cero=True,
            )
            conteo.usuario = usuario
            conteo.save(update_fields=['cantidad', 'usuario'])

        else:
            try:
                with transaction.atomic():
                    conteo = ConteoDetalle.objects.create(
                        sesion=sesion,
                        base_producto=base_producto,
                        cantidad=cantidad_ingresada,
                        usuario=usuario,
                    )

            except IntegrityError:
                conteo = (
                    ConteoDetalle.objects
                    .select_for_update()
                    .get(sesion=sesion, base_producto=base_producto)
                )

                conteo.cantidad = calcular_acumulado_seguro(
                    conteo.cantidad,
                    cantidad_ingresada,
                    nombre='la cantidad del conteo',
                    permitir_cero=True,
                )
                conteo.usuario = usuario
                conteo.save(update_fields=['cantidad', 'usuario'])

        diferencia = conteo.cantidad - base_producto.stock_teorico

        LogAuditoria.objects.create(
            usuario=usuario,
            base_principal_id=base_id,
            subbase=subbase,
            accion='MODIFICAR',
            modelo='ConteoDetalle',
            objeto_id=str(conteo.id),
            descripcion=(
                f'Escaneo de [{base_producto.codigo_barras}] '
                f'({base_producto.descripcion}) '
                f'en sesión "{sesion.nombre}". '
                f'Sub-base: {subbase.nombre}. '
                f'Cantidad agregada: {cantidad_ingresada}. '
                f'Total contado: {conteo.cantidad}. '
                f'Stock: {base_producto.stock_teorico}. '
                f'Diferencia: {diferencia}.'
            ),
            ip_direccion=ip_direccion,
        )

        return {
            'status': 'ok',
            'tipo': 'conteo',
            'message': f'Producto: {base_producto.descripcion}',
            'producto': base_producto.descripcion,
            'cantidad': conteo.cantidad,
            'cantidad_agregada': cantidad_ingresada,
            'codigo': base_producto.codigo_barras,
            'stock_teorico': base_producto.stock_teorico,
            'diferencia': diferencia,
        }, 200