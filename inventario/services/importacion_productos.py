import re
import unicodedata
from decimal import Decimal, InvalidOperation

import pandas as pd

from .conteos import MAX_CANTIDAD
from .permisos import subbase_pertenece_al_usuario


def normalizar_encabezado(valor):
    texto = unicodedata.normalize('NFKD', str(valor))
    texto = ''.join(
        caracter
        for caracter in texto
        if not unicodedata.combining(caracter)
    )
    texto = texto.casefold()

    return ' '.join(
        re.sub(r'[^a-z0-9]+', ' ', texto).split()
    )


def leer_archivo_inventario(archivo, nombre_archivo):
    """
    Lee los formatos admitidos por el importador anterior.
    """
    if nombre_archivo.endswith('.csv'):
        try:
            return pd.read_csv(
                archivo,
                dtype=str,
                sep=None,
                engine='python',
            )
        except Exception:
            archivo.seek(0)

            return pd.read_csv(
                archivo,
                dtype=str,
                encoding='latin1',
                sep=None,
                engine='python',
            )

    if nombre_archivo.endswith('.ods'):
        return pd.read_excel(
            archivo,
            engine='odf',
            dtype=str,
        )

    return pd.read_excel(
        archivo,
        dtype=str,
    )


def convertir_stock(valor):
    if pd.isna(valor):
        raise InvalidOperation

    texto = str(valor).strip()

    if not texto:
        raise InvalidOperation

    try:
        stock = Decimal(texto.replace(',', '.'))
    except (InvalidOperation, ValueError, TypeError):
        raise InvalidOperation

    if (
        not stock.is_finite()
        or stock < 0
        or stock != stock.to_integral_value()
        or stock > MAX_CANTIDAD
    ):
        raise InvalidOperation

    return int(stock)


def convertir_precio(valor):
    """
    Convierte costos con formato colombiano:
    10.000 -> 10000
    10.000,50 -> 10000.50
    10000 -> 10000
    """
    texto = '' if pd.isna(valor) else str(valor).strip()

    if not texto:
        raise InvalidOperation

    texto = re.sub(r'(?i)\bCOP\b', '', texto)
    texto = texto.replace('$', '').replace(' ', '')
    texto = re.sub(r'[^0-9,.\-]', '', texto)

    if not texto:
        raise InvalidOperation

    if ',' in texto:
        texto = texto.replace('.', '').replace(',', '.')
    elif re.fullmatch(r'\d{1,3}(?:\.\d{3})+', texto):
        texto = texto.replace('.', '')

    try:
        precio = Decimal(texto)
    except (InvalidOperation, ValueError, TypeError):
        raise InvalidOperation

    if not precio.is_finite() or precio < 0:
        raise InvalidOperation

    return precio


def preparar_filas_importacion(df):
    """
    Valida las cinco columnas y prepara filas para importar.
    Referencia y codigo de barras son identificadores alternativos.
    """
    alias_columnas = {
        'referencia': 'numero',
        'n articulo': 'numero',
        'numero articulo': 'numero',
        'descripcion del articulo': 'descripcion',
        'descripcion': 'descripcion',
        'en stock': 'stock',
        'stock': 'stock',
        'stock teorico': 'stock',
        'stockteorico': 'stock',
        'costo': 'precio',
        'coste': 'precio',
        'precio de articulo': 'precio',
        'cod barras': 'codigo',
        'codigo de barras': 'codigo',
    }

    columnas_mapeadas = {}

    for columna in df.columns:
        canonica = alias_columnas.get(
            normalizar_encabezado(columna)
        )

        if (
            canonica is None
            or canonica in columnas_mapeadas.values()
        ):
            raise ValueError(
                f'Encabezado desconocido o repetido: {columna}. '
                'Revise las cinco columnas del archivo.'
            )

        columnas_mapeadas[str(columna)] = canonica

    requeridas = {
        'codigo',
        'numero',
        'descripcion',
        'stock',
        'precio',
    }

    if (
        len(df.columns) != 5
        or set(columnas_mapeadas.values()) != requeridas
    ):
        raise ValueError(
            'El archivo debe contener estas cinco columnas: '
            'C\u00f3digo de barras, Referencia, Descripci\u00f3n, '
            'Stock y Costo.'
        )

    df = df.rename(columns=columnas_mapeadas)

    filas = []
    identificadores_archivo = set()
    filas_duplicadas = 0

    def limpiar_valor(valor):
        if pd.isna(valor):
            return ''

        texto = str(valor).strip()

        if texto.endswith('.0'):
            texto = texto[:-2]

        return texto

    def normalizar_codigo(valor):
        codigo = limpiar_valor(valor).replace(' ', '')

        texto = unicodedata.normalize('NFKD', codigo)
        texto = ''.join(
            caracter
            for caracter in texto
            if not unicodedata.combining(caracter)
        ).casefold()

        # N/A, NA y las variantes de SIN CODIGO se consideran vacios.
        clave = re.sub(r'[^a-z0-9]+', '', texto)

        if clave in {
            '',
            'na',
            'sincodigo',
            'sincodigodebarras',
        }:
            return ''

        return codigo

    for index, row in df.iterrows():
        numero = limpiar_valor(row.get('numero', ''))
        codigo = normalizar_codigo(row.get('codigo', ''))

        if not numero and not codigo:
            raise ValueError(
                f'La fila {index + 2} debe contener una referencia '
                'o un c\u00f3digo de barras.'
            )

        if len(numero) > 100:
            raise ValueError(
                f'Referencia demasiado larga en la fila {index + 2}.'
            )

        if len(codigo) > 100:
            raise ValueError(
                f'C\u00f3digo de barras demasiado largo en la fila {index + 2}.'
            )

        # Comprobar todos los identificadores antes de registrar alguno.
        claves_fila = []

        if codigo:
            claves_fila.append(('codigo', codigo))

        if numero:
            claves_fila.append(('referencia', numero))

        if any(
            clave in identificadores_archivo
            for clave in claves_fila
        ):
            filas_duplicadas += 1
            continue

        identificadores_archivo.update(claves_fila)

        descripcion = limpiar_valor(row.get('descripcion', ''))

        if not descripcion:
            raise ValueError(
                f'Descripci\u00f3n vac\u00eda en la fila {index + 2}.'
            )

        if len(descripcion) > 255:
            raise ValueError(
                f'Descripci\u00f3n demasiado larga en la fila {index + 2}.'
            )

        try:
            stock = convertir_stock(row.get('stock'))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(
                f'Stock vac\u00edo o inv\u00e1lido en la fila {index + 2}. '
                f'Debe ser un n\u00famero entero entre 0 y {MAX_CANTIDAD}.'
            )

        try:
            precio = convertir_precio(row.get('precio', ''))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(
                f'Costo vac\u00edo o inv\u00e1lido en la fila {index + 2}. '
                'Corrija el archivo.'
            )

        filas.append({
            'codigo_barras': codigo,
            'numero_articulo': numero,
            'descripcion': descripcion,
            'stock_teorico': stock,
            'precio_articulo': precio,
        })

    return filas, filas_duplicadas


def importar_filas_a_subbase(
    request,
    subbase,
    filas,
    filas_duplicadas,
    nombre_archivo,
    registrar_auditoria,
):
    """
    Asocia las filas con productos activos de Base General.

    La referencia y el c\u00f3digo son identificadores alternativos.
    Si ambos se suministran, deben identificar el mismo producto.
    Toda la operaci?n se ejecuta dentro de una ?nica transacci?n.
    """
    from django.db import transaction
    from django.db.models import Q

    from ..models import (
        Producto,
        BaseInventario,
        BaseProducto,
    )

    codigos_suministrados = {
        fila['codigo_barras']
        for fila in filas
        if fila['codigo_barras']
    }
    referencias_suministradas = {
        fila['numero_articulo']
        for fila in filas
        if fila['numero_articulo']
    }

    with transaction.atomic():

        # Mantener el orden de bloqueo: Base -> SubBase -> Productos.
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
                'La subbase o su base principal no est\u00e1 disponible '
                'para importar.'
            )

        if (
            subbase_bloqueada.excel_importado
            or BaseProducto.objects.filter(
                subbase=subbase_bloqueada
            ).exists()
        ):
            raise ValueError(
                'Esta subbase ya recibi\u00f3 una importaci\u00f3n. '
                'No se permite importar otro archivo.'
            )

        # Consultar los maestros por cualquiera de los identificadores.
        consulta = Q()

        if codigos_suministrados:
            consulta |= Q(codigo_barras__in=codigos_suministrados)

        if referencias_suministradas:
            consulta |= Q(numero_articulo__in=referencias_suministradas)

        productos = list(
            Producto.objects
            .select_for_update()
            .filter(estado='ACTIVO')
            .filter(consulta)
        )

        productos_por_codigo = {
            producto.codigo_barras: producto
            for producto in productos
            if producto.codigo_barras
        }

        productos_por_referencia = {}

        for producto in productos:
            referencia = (producto.numero_articulo or '').strip()
            if referencia:
                productos_por_referencia.setdefault(
                    referencia,
                    [],
                ).append(producto)

        asociaciones = []
        productos_resueltos = set()

        for numero_fila, fila in enumerate(filas, start=2):
            codigo_excel = fila['codigo_barras']
            referencia_excel = fila['numero_articulo']

            producto_por_codigo = (
                productos_por_codigo.get(codigo_excel)
                if codigo_excel else None
            )

            coincidencias_referencia = (
                productos_por_referencia.get(referencia_excel, [])
                if referencia_excel else []
            )

            if len(coincidencias_referencia) > 1:
                raise ValueError(
                    f'La referencia "{referencia_excel}" de la fila '
                    f'{numero_fila} es ambigua en la Base General: '
                    'est\u00e1 asociada a varios productos activos.'
                )

            producto_por_referencia = (
                coincidencias_referencia[0]
                if coincidencias_referencia else None
            )

            if codigo_excel and producto_por_codigo is None:
                raise ValueError(
                    f'El c\u00f3digo "{codigo_excel}" de la fila '
                    f'{numero_fila} no existe en la Base General '
                    'o pertenece a un producto archivado.'
                )

            if referencia_excel and producto_por_referencia is None:
                raise ValueError(
                    f'La referencia "{referencia_excel}" de la fila '
                    f'{numero_fila} no existe en la Base General '
                    'o pertenece a un producto archivado.'
                )

            if (
                producto_por_codigo is not None
                and producto_por_referencia is not None
                and producto_por_codigo.pk != producto_por_referencia.pk
            ):
                raise ValueError(
                    f'El c\u00f3digo y la referencia de la fila '
                    f'{numero_fila} identifican productos diferentes '
                    'en la Base General.'
                )

            producto_maestro = (
                producto_por_codigo
                or producto_por_referencia
            )

            if producto_maestro is None:
                raise ValueError(
                    f'No fue posible identificar el producto de la fila '
                    f'{numero_fila}.'
                )

            if producto_maestro.pk in productos_resueltos:
                raise ValueError(
                    f'El producto identificado en la fila {numero_fila} '
                    'est\u00e1 repetido en el archivo.'
                )

            productos_resueltos.add(producto_maestro.pk)

            codigo_maestro = (
                (producto_maestro.codigo_barras or '').strip()
            )

            # El c\u00f3digo final procede del maestro. Si no existe,
            # se almacena NULL en la asociaci\u00f3n.
            codigo_final = codigo_maestro or None

            # Si el Excel solo tra?a c\u00f3digo, completar referencia
            # desde el maestro.
            if not referencia_excel:
                referencia_final = (
                    producto_maestro.numero_articulo or ''
                ).strip()
            else:
                referencia_final = referencia_excel

            asociaciones.append(
                BaseProducto(
                    subbase=subbase_bloqueada,
                    producto=producto_maestro,
                    codigo_barras=codigo_final,
                    numero_articulo=referencia_final,
                    descripcion=fila['descripcion'],
                    stock_teorico=fila['stock_teorico'],
                    precio_articulo=fila['precio_articulo'],
                )
            )

        # Validar unicidad de c\u00f3digos reales dentro de la misma bodega.
        codigos_finales = {
            asociacion.codigo_barras
            for asociacion in asociaciones
            if asociacion.codigo_barras
        }

        codigos_en_otra_subbase = list(
            BaseProducto.objects
            .filter(
                subbase__base_principal=base_bloqueada,
                codigo_barras__in=codigos_finales,
            )
            .exclude(subbase_id=subbase_bloqueada.pk)
            .values_list('codigo_barras', flat=True)
            .distinct()
        )

        if codigos_en_otra_subbase:
            muestra = ', '.join(codigos_en_otra_subbase[:10])
            adicionales = (
                f' y {len(codigos_en_otra_subbase) - 10} m\u00e1s'
                if len(codigos_en_otra_subbase) > 10
                else ''
            )

            raise ValueError(
                'No se puede importar el inventario porque estos '
                'c\u00f3digos ya est\u00e1n asociados a otra subbase de esta '
                'misma bodega: '
                f'{muestra}{adicionales}. '
                'Cada c\u00f3digo debe pertenecer a una sola subbase '
                'dentro de la misma bodega.'
            )

        BaseProducto.objects.bulk_create(
            asociaciones,
            batch_size=500,
        )

        subbase_bloqueada.excel_importado = True
        subbase_bloqueada.save(
            update_fields=['excel_importado']
        )

        registrar_auditoria(
            request=request,
            accion='IMPORTAR',
            subbase=subbase_bloqueada,
            modelo='BaseProducto',
            descripcion=(
                f'Importaci\u00f3n de inventario. '
                f'Archivo: {nombre_archivo}. '
                f'Base principal: '
                f'{subbase_bloqueada.base_principal.nombre}. '
                f'Subbase: {subbase_bloqueada.nombre}. '
                f'Productos asociados: {len(asociaciones)}. '
                f'Duplicados: {filas_duplicadas}.'
            ),
        )

    return len(asociaciones)
