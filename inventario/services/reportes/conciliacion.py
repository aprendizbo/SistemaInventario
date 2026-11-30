from collections import defaultdict

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from ...models import (
    BaseProducto,
    ConteoDetalle,
    SesionInventario,
    BaseInventario,
    SubBaseInventario,
    HistorialProducto,
    LogAuditoria,
)


class ConciliacionError(Exception):
    """Error controlado durante la aplicación de una conciliación."""


def construir_conciliacion_base(subbase):
    """
    Construye la conciliación cronológica de una subbase.

    Productos importados:
        Su stock inicial corresponde al valor registrado en el Excel.
        Todas las sesiones requieren conteo físico.

    Productos incorporados por novedad:
        Antes de la sesión de origen: NOVEDAD, sin cantidad.
        En la sesión de origen: NOVEDAD con su cantidad inicial.
        En las sesiones posteriores: requieren conteo físico.
        La diferencia siempre es conteo físico - stock inicial.
    """

    sesiones = list(
        SesionInventario.objects
        .filter(subbase=subbase)
        .select_related('creado_por')
        .order_by('fecha_inicio', 'id')
    )

    posiciones_sesiones = {
        sesion.id: indice
        for indice, sesion in enumerate(sesiones)
    }

    conteos_db = (
        ConteoDetalle.objects
        .filter(sesion__subbase=subbase)
        .values('base_producto_id', 'sesion_id')
        .annotate(total=Sum('cantidad'))
    )

    matriz = defaultdict(dict)

    for conteo in conteos_db:
        matriz[conteo['base_producto_id']][conteo['sesion_id']] = (
            conteo['total']
        )

    productos_subbase = (
        BaseProducto.objects
        .filter(subbase=subbase)
        .select_related('producto', 'sesion_incorporacion')
        .order_by('descripcion', 'codigo_barras')
    )

    resultados = []

    for base_producto in productos_subbase:
        conteos_producto = matriz.get(base_producto.id, {})

        es_incorporado_por_novedad = (
            base_producto.sesion_incorporacion_id is not None
        )
        indice_incorporacion = 0

        if es_incorporado_por_novedad:
            indice = posiciones_sesiones.get(
                base_producto.sesion_incorporacion_id
            )
            if indice is None:
                raise ValueError(
                    f'El producto {base_producto.codigo_barras} tiene '
                    'una sesión de incorporación que no pertenece '
                    'a las sesiones de esta subbase.'
                )
            indice_incorporacion = indice

        sesiones_info = []
        sesiones_aplicables = []
        sesiones_pendientes = []

        for indice, sesion in enumerate(sesiones):
            if es_incorporado_por_novedad and indice < indice_incorporacion:
                sesiones_info.append({
                    'sesion': sesion,
                    'cantidad': None,
                    'diferencia': None,
                    'tiene_registro': False,
                    'estado': 'NOVEDAD',
                })
                continue

            if es_incorporado_por_novedad and indice == indice_incorporacion:
                sesiones_info.append({
                    'sesion': sesion,
                    'cantidad': base_producto.stock_teorico,
                    'diferencia': 0,
                    'tiene_registro': False,
                    'estado': 'NOVEDAD',
                })
                continue

            sesiones_aplicables.append(sesion)

            # No usar "if cantidad": cero es un conteo válido.
            tiene_registro = sesion.id in conteos_producto

            cantidad = (
                conteos_producto[sesion.id]
                if tiene_registro
                else None
            )

            diferencia = (
                cantidad - base_producto.stock_teorico
                if tiene_registro
                else None
            )

            sesiones_info.append({
                'sesion': sesion,
                'cantidad': cantidad,
                'diferencia': diferencia,
                'tiene_registro': tiene_registro,
                'estado': 'CONTADO' if tiene_registro else 'PENDIENTE',
            })

            if not tiene_registro:
                sesiones_pendientes.append(sesion)

        # La última sesión aplicable determina el resultado definitivo.
        # Si un producto fue incorporado por novedad en la última sesión
        # y no hay sesiones posteriores, su cantidad final es el stock
        # inicial proveniente de la novedad.
        cantidad_final = None
        sesion_final = None

        if sesiones_aplicables:
            ultima_sesion = sesiones_aplicables[-1]

            if ultima_sesion.id in conteos_producto:
                cantidad_final = conteos_producto[ultima_sesion.id]
                sesion_final = ultima_sesion
        elif es_incorporado_por_novedad:
            cantidad_final = base_producto.stock_teorico
            sesion_final = sesiones[indice_incorporacion]

        diferencia_sistema = (
            cantidad_final - base_producto.stock_teorico
            if cantidad_final is not None
            else None
        )

        if not sesiones_aplicables and not es_incorporado_por_novedad:
            estado = 'SIN_SESIONES'
        elif sesiones_pendientes:
            estado = 'PENDIENTE'
        else:
            estado = 'COMPLETO'

        resultados.append({
            'producto': base_producto,
            'stock_sistema': base_producto.stock_teorico,
            'sesiones': sesiones_info,
            'cantidad_final': cantidad_final,
            'sesion_final': sesion_final,
            'diferencia_sistema': diferencia_sistema,
            'sesiones_pendientes': sesiones_pendientes,
            'estado': estado,
        })

    return sesiones, resultados


def aplicar_conciliacion_subbase(
    *,
    subbase_id,
    base_id,
    usuario,
    ip_direccion,
):
    """
    Aplica la conciliación, crea el historial y cierra la subbase
    dentro de una única transacción. Si todas las subbases de la
    base principal quedan cerradas y conciliadas, cierra también
    la base principal automáticamente.

    La cantidad histórica corresponde al conteo de la última sesión
    cronológica. No se modifica el catálogo maestro.
    """

    with transaction.atomic():

        # Orden obligatorio:
        # Base principal -> Subbase -> Sesiones.
        base_principal = (
            BaseInventario.objects
            .select_for_update()
            .get(pk=base_id)
        )

        subbase = (
            SubBaseInventario.objects
            .select_for_update()
            .get(
                pk=subbase_id,
                base_principal_id=base_principal.pk,
            )
        )

        if (
            subbase.creado_por_id != usuario.pk
            or base_principal.creado_por_id != usuario.pk
        ):
            raise ConciliacionError(
                'Solo el creador de la base y la subbase '
                'puede aplicar la conciliación.'
            )

        if not subbase.excel_importado:
            raise ConciliacionError(
                'No se puede conciliar una subbase sin un Excel importado.'
            )

        if (
            base_principal.estado != 'ACTIVA'
            or base_principal.fecha_cierre is not None
        ):
            raise ConciliacionError(
                'No se puede conciliar: la base principal ya no está activa.'
            )

        if (
            subbase.estado != 'ACTIVA'
            or subbase.conciliacion_aplicada
            or subbase.fecha_cierre is not None
        ):
            raise ConciliacionError(
                'La subbase no está activa, ya fue conciliada '
                'o ya tiene fecha de cierre.'
            )

        sesiones_bloqueadas = list(
            SesionInventario.objects
            .select_for_update()
            .filter(subbase=subbase)
            .order_by('fecha_inicio', 'id')
        )

        if not sesiones_bloqueadas:
            raise ConciliacionError(
                'No se puede conciliar: la subbase debe tener '
                'al menos una sesión de inventario.'
            )

        sesiones_abiertas = [
            sesion.nombre
            for sesion in sesiones_bloqueadas
            if sesion.estado != 'CERRADA'
        ]

        if sesiones_abiertas:
            nombres = ', '.join(sesiones_abiertas[:5])

            raise ConciliacionError(
                'No se puede conciliar: todas las sesiones deben '
                f'estar cerradas. Sesiones pendientes: {nombres}.'
            )

        if HistorialProducto.objects.filter(subbase=subbase).exists():
            raise ConciliacionError(
                'No se puede conciliar: esta subbase ya tiene '
                'registros históricos.'
            )

        sesiones, resultados = construir_conciliacion_base(subbase)

        if not resultados:
            raise ConciliacionError(
                'No se puede conciliar una subbase sin productos.'
            )

        productos_pendientes = [
            item['producto'].codigo_barras
            for item in resultados
            if item['estado'] != 'COMPLETO'
        ]

        if productos_pendientes:
            ejemplos = ', '.join(productos_pendientes[:10])

            raise ConciliacionError(
                'No se puede conciliar: cada producto debe tener '
                'un conteo físico en todas las sesiones que le '
                'corresponden. La sesión de origen de un producto '
                'incorporado por novedad utiliza la cantidad de esa '
                'novedad como stock inicial, sin exigir un conteo físico. '
                f'Códigos pendientes: {ejemplos}.'
            )

        historial_a_crear = []

        for item in resultados:
            base_producto = item['producto']
            cantidad_final = item['cantidad_final']

            # La validación anterior garantiza que cada producto
            # tenga un conteo en todas las sesiones aplicables.
            if cantidad_final is None:
                raise ConciliacionError(
                    f'El producto {base_producto.codigo_barras} '
                    'no tiene conteo en la última sesión.'
                )

            historial_a_crear.append(
                HistorialProducto(
                    subbase=subbase,
                    sesion_final=item['sesion_final'],
                    producto=base_producto.producto,
                    codigo_barras=base_producto.codigo_barras,
                    numero_articulo=base_producto.numero_articulo,
                    descripcion=base_producto.descripcion,
                    stock_teorico=base_producto.stock_teorico,
                    precio_articulo=base_producto.precio_articulo,
                    cantidad_contada=cantidad_final,
                    diferencia=item['diferencia_sistema'],
                )
            )

        HistorialProducto.objects.bulk_create(
            historial_a_crear,
            batch_size=500,
        )

        ahora = timezone.now()

        subbase.conciliacion_aplicada = True
        subbase.fecha_conciliacion = ahora
        subbase.conciliado_por = usuario
        subbase.estado = 'CERRADA'
        subbase.fecha_cierre = ahora
        subbase.cerrado_por = usuario

        subbase.save(
            update_fields=[
                'conciliacion_aplicada',
                'fecha_conciliacion',
                'conciliado_por',
                'estado',
                'fecha_cierre',
                'cerrado_por',
            ]
        )

        # Cerrar la base principal solamente cuando todas
        # sus subbases estén cerradas y conciliadas.
        subbases_pendientes = SubBaseInventario.objects.filter(
            base_principal=base_principal,
        ).exclude(
            estado='CERRADA',
            conciliacion_aplicada=True,
        ).exists()

        if not subbases_pendientes:
            base_principal.estado = 'CERRADA'
            base_principal.fecha_cierre = ahora
            base_principal.cerrado_por = usuario

            base_principal.save(
                update_fields=[
                    'estado',
                    'fecha_cierre',
                    'cerrado_por',
                ]
            )

            LogAuditoria.objects.create(
                usuario=usuario,
                base_principal=base_principal,
                accion='MODIFICAR',
                modelo='BaseInventario',
                objeto_id=str(base_principal.pk),
                descripcion=(
                    f'Se cerró automáticamente la base principal '
                    f'"{base_principal.nombre}" porque todas sus '
                    'subbases quedaron cerradas y conciliadas.'
                ),
                ip_direccion=ip_direccion,
            )

        LogAuditoria.objects.create(
            usuario=usuario,
            base_principal=base_principal,
            subbase=subbase,
            accion='CONCILIAR',
            modelo='SubBaseInventario',
            objeto_id=str(subbase.id),
            descripcion=(
                f'Conciliación final aplicada para la subbase '
                f'"{subbase.nombre}". '
                f'Total de productos guardados en el historial: '
                f'{len(resultados)}. '
                f'Total de sesiones: {len(sesiones)}. '
                'La cantidad definitiva corresponde a la última '
                'sesión cronológica. '
                'El catálogo maestro no fue modificado.'
            ),
            ip_direccion=ip_direccion,
        )

    return subbase, len(resultados)