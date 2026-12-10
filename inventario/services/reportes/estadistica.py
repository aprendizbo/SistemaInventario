from decimal import Decimal

from ...models.sesiones import ConteoDetalle

from ...models import (
    BaseInventario,
    BaseProducto,
    HistorialProducto,
    SesionInventario,
)


class ReporteEstadisticoError(Exception):
    """Error controlado durante la construcción del reporte estadístico."""


def _subbase_es_elegible(subbase):
    """
    Una subbase es elegible cuando está cerrada, conciliada,
    tiene todas sus sesiones cerradas y cada producto tiene
    un historial asociado a su última sesión aplicable.
    """

    if (
        subbase.estado != 'CERRADA'
        or subbase.fecha_cierre is None
        or not subbase.conciliacion_aplicada
        or not subbase.excel_importado
    ):
        return False

    sesiones = list(
        SesionInventario.objects
        .filter(subbase=subbase)
        .order_by('fecha_inicio', 'id')
    )

    if not sesiones:
        return False

    if any(sesion.estado != 'CERRADA' for sesion in sesiones):
        return False

    indices_sesiones = {
        sesion.pk: indice
        for indice, sesion in enumerate(sesiones)
    }

    productos = list(
        BaseProducto.objects
        .filter(subbase=subbase)
        .select_related('sesion_incorporacion')
    )

    if not productos:
        return False

    historiales = list(
        HistorialProducto.objects
        .filter(subbase=subbase)
        .select_related('sesion_final')
    )

    if len(historiales) != len(productos):
        return False

    productos_por_id = {}

    for producto in productos:
        producto_id = producto.producto_id

        if producto_id is None or producto_id in productos_por_id:
            return False

        productos_por_id[producto_id] = producto

    historiales_por_id = {}

    for historial in historiales:
        producto_id = historial.producto_id

        # No asociar historiales antiguos sin FK mediante identificadores
        # alternativos que podr?an no ser ?nicos.
        if producto_id is None or producto_id in historiales_por_id:
            return False

        historiales_por_id[producto_id] = historial

    if productos_por_id.keys() != historiales_por_id.keys():
        return False

    for producto_id, producto in productos_por_id.items():
        sesion_incorporacion_id = producto.sesion_incorporacion_id

        if sesion_incorporacion_id is None:
            sesion_esperada = sesiones[-1]
        else:
            indice_incorporacion = indices_sesiones.get(
                sesion_incorporacion_id
            )

            if indice_incorporacion is None:
                return False

            sesiones_posteriores = sesiones[indice_incorporacion + 1:]

            if sesiones_posteriores:
                sesion_esperada = sesiones_posteriores[-1]
            else:
                sesion_esperada = sesiones[indice_incorporacion]

        historial = historiales_por_id[producto_id]

        if historial.sesion_final_id is None:
            return False

        if historial.sesion_final_id != sesion_esperada.pk:
            return False

    return True

def obtener_bases_elegibles():
    """
    Devuelve bases principales cerradas, con fecha de cierre,
    al menos una subbase y todas sus subbases elegibles.
    """

    bases = (
        BaseInventario.objects

        .select_related('bodega')
        .prefetch_related('subbases')
        .order_by('nombre', 'id')
    )

    elegibles = []

    for base in bases:
        if base.estado != 'CERRADA' or base.fecha_cierre is None:
            continue

        subbases = list(base.subbases.all())

        if not subbases:
            continue

        if not all(
            _subbase_es_elegible(subbase)
            for subbase in subbases
        ):
            continue

        elegibles.append(base)

    return elegibles


def construir_datos_base(base):
    """
    Construye el reporte de una base principal.

    Todos los productos conciliados aparecen en productos.
    novedades contiene exclusivamente productos con diferencias.
    HistorialProducto es la fuente de cantidades y costos finales.
    """


    subbases = list(base.subbases.all().order_by('id'))

    if not subbases:
        raise ReporteEstadisticoError(
            f'La base "{base.nombre}" no tiene subbases.'
        )

    for subbase in subbases:
        if not _subbase_es_elegible(subbase):
            raise ReporteEstadisticoError(
                f'La subbase "{subbase.nombre}" de la base '
                f'"{base.nombre}" no tiene una conciliaci?n '
                'completa y v?lida.'
            )

    historial = list(
        HistorialProducto.objects
        .filter(subbase__base_principal=base)
        .select_related('subbase', 'sesion_final')
        .order_by('descripcion', 'codigo_barras', 'id')
    )

    base_productos = list(
        BaseProducto.objects
        .filter(subbase__base_principal=base)
        .select_related('sesion_incorporacion')
        .order_by('id')
    )

    base_productos_por_clave = {}
    for bp in base_productos:
        clave_producto = (bp.subbase_id, bp.producto_id)

        if bp.producto_id is None or clave_producto in base_productos_por_clave:
            raise ReporteEstadisticoError(
                f'Existe una asociaci?n de producto inv?lida o duplicada '
                f'en la subbase "{bp.subbase.nombre}".'
            )

        base_productos_por_clave[clave_producto] = bp

    base_productos_clasificados = set()
    productos = []
    novedades = []
    codigos_encontrados = {}

    total_existencias = 0
    total_fisico = 0
    total_faltantes_unidades = 0
    total_faltantes_valor = Decimal('0')
    total_sobrantes_unidades = 0
    total_sobrantes_valor = Decimal('0')
    total_productos_con_diferencia = 0
    total_cantidad_novedades = 0

    for registro in historial:
        codigo = (registro.codigo_barras or '').strip()

        # Validar duplicidad ?nicamente cuando existe c?digo de barras.
        if codigo:
            clave_codigo = (registro.subbase_id, codigo)

            if clave_codigo in codigos_encontrados:
                raise ReporteEstadisticoError(
                    f'C?digo de barras duplicado "{codigo}" en la subbase '
                    f'"{registro.subbase.nombre}". Corrija el cat?logo antes de generar el reporte.'
                )

            codigos_encontrados[clave_codigo] = registro.id

        if registro.producto_id is None:
            raise ReporteEstadisticoError(
                f'El historial del producto '
                f'"{registro.numero_articulo or codigo or registro.descripcion}" '
                f'en la subbase "{registro.subbase.nombre}" no tiene '
                f'una relaci?n v?lida con el cat?logo de productos.'
            )

        clave_producto = (registro.subbase_id, registro.producto_id)
        bp = base_productos_por_clave.get(clave_producto)

        if bp is None:
            identificador = (
                registro.numero_articulo or codigo or registro.descripcion
            )
            raise ReporteEstadisticoError(
                f'No se encontr? el producto "{identificador}" en la subbase '
                f'"{registro.subbase.nombre}" para clasificarlo en el reporte.'
            )

        if bp.id in base_productos_clasificados:
            raise ReporteEstadisticoError(
                f'El producto "{registro.numero_articulo or codigo or registro.descripcion}" '
                f'tiene m?s de un historial en la subbase '
                f'"{registro.subbase.nombre}".'
            )

        base_productos_clasificados.add(bp.id)

        existencias = registro.stock_teorico or 0
        fisico = registro.cantidad_contada or 0
        costo = registro.precio_articulo or Decimal('0')
        diferencia = fisico - existencias

        faltantes_unidades = abs(diferencia) if diferencia < 0 else 0
        sobrantes_unidades = diferencia if diferencia > 0 else 0

        faltantes_valor = Decimal(faltantes_unidades) * costo
        sobrantes_valor = Decimal(sobrantes_unidades) * costo

        total_existencias += existencias
        total_fisico += fisico
        total_faltantes_unidades += faltantes_unidades
        total_faltantes_valor += faltantes_valor
        total_sobrantes_unidades += sobrantes_unidades
        total_sobrantes_valor += sobrantes_valor

        producto = {
            'codigo_barras': codigo,
            'numero_articulo': registro.numero_articulo,
            'descripcion': registro.descripcion,
            'existencias': existencias,
            'fisico': fisico,
            'costo_unitario': costo,
            'diferencia': diferencia,
            'faltantes_unidades': faltantes_unidades,
            'faltantes_valor': faltantes_valor,
            'sobrantes_unidades': sobrantes_unidades,
            'sobrantes_valor': sobrantes_valor,
        }

        # Todos los productos conciliados aparecen en la tabla principal.
        productos.append(producto)

        # Solo los productos con faltantes o sobrantes son novedades.
        if diferencia != 0:
            total_productos_con_diferencia += 1
            total_cantidad_novedades += abs(diferencia)

            novedades.append({
                **producto,
                'diferencia_valor': Decimal(diferencia) * costo,
            })

    if len(base_productos_clasificados) != len(base_productos):
        raise ReporteEstadisticoError(
            f'No todos los productos de la base "{base.nombre}" '
            'pudieron relacionarse con su historial de conciliaci?n.'
        )

    productos.sort(
        key=lambda producto: (
            (producto['descripcion'] or '').casefold(),
            producto['codigo_barras'],
        )
    )

    novedades.sort(
        key=lambda novedad: (
            (novedad['descripcion'] or '').casefold(),
            novedad['codigo_barras'],
        )
    )

    total_referencias = len(productos)
    total_novedades = len(novedades)

    porcentaje_diferencia = (
        Decimal(total_productos_con_diferencia) / Decimal(total_referencias)
        if total_referencias
        else Decimal('0')
    )

    porcentaje_exactitud = Decimal('1') - porcentaje_diferencia

    bodega = base.bodega if base.bodega_id else None

    nombre = bodega.nombre if bodega else base.nombre
    sigla = (bodega.sigla or '').strip() if bodega else ''
    sigla = sigla or nombre
    area = nombre

    # Usuarios que realmente registraron conteos en esta base.
    # Se ordenan por el conteo m?s reciente y no se repiten.
    conteos = (
        ConteoDetalle.objects
        .filter(sesion__subbase__base_principal=base)
        .select_related('usuario')
        .order_by('-fecha_conteo', '-id')
    )

    responsables = []
    usuarios_incluidos = set()

    for conteo in conteos:
        if conteo.usuario_id in usuarios_incluidos:
            continue

        usuarios_incluidos.add(conteo.usuario_id)
        usuario = conteo.usuario

        if usuario is None:
            continue

        obtener_nombre = getattr(usuario, 'get_full_name', None)
        nombre_usuario = (
            obtener_nombre().strip()
            if callable(obtener_nombre)
            else ''
        )

        if not nombre_usuario:
            nombre_usuario = (
                getattr(usuario, 'username', '')
                or str(usuario)
            )

        responsables.append(nombre_usuario)

    responsable = (
        ' / '.join(responsables)
        if responsables
        else 'No registrado'
    )

    return {
        'base': base,
        'nombre': nombre,
        'sigla': sigla,
        'area': area,
        'responsable': responsable,
        'productos': productos,
        'novedades': novedades,
        'total_referencias': total_referencias,
        'total_novedades': total_novedades,
        'total_cantidad_novedades': total_cantidad_novedades,
        'total_productos_con_diferencia': total_productos_con_diferencia,
        'total_existencias': total_existencias,
        'total_fisico': total_fisico,
        'total_faltantes_unidades': total_faltantes_unidades,
        'total_faltantes_valor': total_faltantes_valor,
        'total_sobrantes_unidades': total_sobrantes_unidades,
        'total_sobrantes_valor': total_sobrantes_valor,
        'porcentaje_diferencia': porcentaje_diferencia,
        'porcentaje_exactitud': porcentaje_exactitud,
    }

def construir_datos_reporte(base_ids):
    """
    Valida la selección y construye los datos de todas las bases.
    Acepta identificadores enteros o cadenas numéricas provenientes
    de formularios POST.
    """

    try:
        ids = list(dict.fromkeys(
            int(base_id)
            for base_id in base_ids
        ))
    except (TypeError, ValueError):
        raise ReporteEstadisticoError(
            'La selección contiene identificadores inválidos.'
        )

    if not ids:
        raise ReporteEstadisticoError(
            'Seleccione al menos una base para generar el reporte.'
        )

    bases_elegibles = {
        base.pk: base
        for base in obtener_bases_elegibles()
    }

    no_validas = [
        base_id
        for base_id in ids
        if base_id not in bases_elegibles
    ]

    if no_validas:
        raise ReporteEstadisticoError(
            'Una o varias bases seleccionadas ya no están disponibles '
            'para generar el reporte estadístico. Actualice la página '
            'y vuelva a seleccionar las bases.'
        )

    return [
        construir_datos_base(bases_elegibles[base_id])
        for base_id in ids
    ]