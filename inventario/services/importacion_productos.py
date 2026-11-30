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
    texto = texto.casefold().replace('?', ' ')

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
    Conserva la conversión utilizada por el importador anterior.

    Ejemplo:
    9,078.6038 -> 9078603
    """
    texto = '' if pd.isna(valor) else str(valor).strip()

    if not texto:
        raise InvalidOperation

    digitos = re.sub(r'\D', '', texto)

    if len(digitos) < 2:
        raise InvalidOperation

    precio = Decimal(digitos[:-1])

    if not precio.is_finite() or precio < 0:
        raise InvalidOperation

    return precio


def preparar_filas_importacion(df):
    """
    Valida encabezados y prepara los datos del archivo.

    Devuelve:
- Filas válidas.
- Cantidad de filas ignoradas.
- Cantidad de duplicados.
    """
    alias_columnas = {
        'referencia': 'numero',
        'n articulo': 'numero',
        'descripcion del articulo': 'descripcion',
        'descripcion': 'descripcion',
        'en stock': 'stock',
        'stock': 'stock',
        'stock teorico': 'stock',
        'stockteorico': 'stock',
        'costo': 'precio',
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
    codigos_archivo = set()

    filas_ignoradas = 0
    filas_duplicadas = 0

    for index, row in df.iterrows():

        # Código de barras
        codigo_valor = row.get('codigo', '')

        if pd.isna(codigo_valor):
            filas_ignoradas += 1
            continue

        codigo = str(codigo_valor).strip()

        if codigo.endswith('.0'):
            codigo = codigo[:-2]

        codigo = codigo.replace(' ', '')

        if not codigo:
            filas_ignoradas += 1
            continue

        if len(codigo) > 100:
            raise ValueError(
                f'Código de barras demasiado largo en la fila '
                f'{index + 2}.'
            )

        if codigo in codigos_archivo:
            filas_duplicadas += 1
            continue

        codigos_archivo.add(codigo)

        # Referencia
        numero_valor = row.get('numero', '')

        if pd.isna(numero_valor):
            numero = ''
        else:
            numero = str(numero_valor).strip()

            if numero.endswith('.0'):
                numero = numero[:-2]

        # Descripción
        descripcion_valor = row.get('descripcion', '')

        if pd.isna(descripcion_valor):
            descripcion = 'Sin descripción'
        else:
            descripcion = str(descripcion_valor).strip()

        if not descripcion:
            descripcion = 'Sin descripción'

        if len(descripcion) > 255:
            raise ValueError(
                f'Descripción demasiado larga en la fila '
                f'{index + 2}.'
            )

        # Stock
        try:
            stock = convertir_stock(row.get('stock'))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(
                f'Stock vacío o inválido en la fila {index + 2}. '
                f'Debe ser un número entero entre 0 y {MAX_CANTIDAD}.'
            )

        # Precio
        try:
            precio = convertir_precio(
                row.get('precio', '')
            )
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(
                f'Precio vacío o inválido en la fila '
                f'{index + 2}. Corrija el archivo.'
            )

        filas.append({
            'codigo_barras': codigo,
            'numero_articulo': numero,
            'descripcion': descripcion,
            'stock_teorico': stock,
            'precio_articulo': precio,
        })

    return filas, filas_ignoradas, filas_duplicadas


def importar_filas_a_subbase(
    request,
    subbase,
    filas,
    filas_ignoradas,
    filas_duplicadas,
    nombre_archivo,
    registrar_auditoria,
):
    """
    Asocia las filas preparadas con productos activos de Base General.

    Toda la operación, incluidos los bloqueos y la auditoría,
    se ejecuta dentro de una única transacción.
    """
    from django.db import transaction

    from ..models import (
        Producto,
        BaseInventario,
        BaseProducto,
    )

    codigos = [
        fila['codigo_barras']
        for fila in filas
    ]

    with transaction.atomic():

        # Bloquear primero la base principal.
        base_bloqueada = (
            BaseInventario.objects
            .select_for_update()
            .get(pk=subbase.base_principal_id)
        )

        # Después bloquear la subbase.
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
                'La subbase o su base principal no está disponible '
                'para importar.'
            )

        if (
            subbase_bloqueada.excel_importado
            or BaseProducto.objects.filter(
                subbase=subbase_bloqueada
            ).exists()
        ):
            raise ValueError(
                'Esta subbase ya recibió una importación. '
                'No se permite importar otro archivo.'
            )

        # Bloquear y validar los productos maestros activos.
        productos_existentes = {
            producto.codigo_barras: producto
            for producto in Producto.objects.select_for_update().filter(
                estado='ACTIVO',
                codigo_barras__in=codigos,
            )
        }

        codigos_faltantes = [
            codigo
            for codigo in codigos
            if codigo not in productos_existentes
        ]

        if codigos_faltantes:
            muestra = ', '.join(codigos_faltantes[:10])
            adicionales = (
                f' y {len(codigos_faltantes) - 10} más'
                if len(codigos_faltantes) > 10
                else ''
            )

            raise ValueError(
                'No se puede importar el inventario porque estos '
                'códigos no existen en la Base General de Productos: '
                f'{muestra}{adicionales}. '
                'Solicite al administrador que los registre.'
            )

        asociaciones = []

        for fila in filas:
            producto_maestro = productos_existentes[
                fila['codigo_barras']
            ]

            asociaciones.append(
                BaseProducto(
                    subbase=subbase_bloqueada,
                    producto=producto_maestro,
                    codigo_barras=fila['codigo_barras'],
                    numero_articulo=fila['numero_articulo'],
                    descripcion=fila['descripcion'],
                    stock_teorico=fila['stock_teorico'],
                    precio_articulo=fila['precio_articulo'],
                )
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
                f'Importación de inventario. '
                f'Archivo: {nombre_archivo}. '
                f'Base principal: '
                f'{subbase_bloqueada.base_principal.nombre}. '
                f'Subbase: {subbase_bloqueada.nombre}. '
                f'Productos asociados: {len(asociaciones)}. '
                f'Filas ignoradas: {filas_ignoradas}. '
                f'Duplicados: {filas_duplicadas}.'
            ),
        )

    return len(asociaciones)