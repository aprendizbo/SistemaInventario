import re
import unicodedata
from io import StringIO

import pandas as pd


COLUMNAS_CATALOGO = [
    'Referencia',
    'Descripción',
    'Código de barras',
]


def normalizar_encabezado(valor):
    texto = unicodedata.normalize('NFKD', str(valor))
    texto = ''.join(
        caracter
        for caracter in texto
        if not unicodedata.combining(caracter)
    )
    return ' '.join(
        re.sub(r'[^a-z0-9]+', ' ', texto.casefold()).split()
    )


def leer_archivo_catalogo(archivo, nombre_archivo):
    if nombre_archivo.endswith('.csv'):
        try:
            contenido = archivo.read().decode('utf-8-sig')
        except UnicodeDecodeError:
            archivo.seek(0)
            contenido = archivo.read().decode('latin1')

        return pd.read_csv(
            StringIO(contenido),
            dtype=str,
            sep=None,
            engine='python',
            keep_default_na=False,
        )

    if nombre_archivo.endswith('.ods'):
        return pd.read_excel(
            archivo,
            engine='odf',
            dtype=str,
            keep_default_na=False,
        )

    return pd.read_excel(
        archivo,
        dtype=str,
        keep_default_na=False,
    )


def _limpiar_valor(valor):
    if pd.isna(valor):
        return ''

    texto = str(valor).strip()

    if re.fullmatch(r'\d+\.0', texto):
        texto = texto[:-2]

    return texto


def preparar_filas_catalogo(df):
    if df.empty:
        raise ValueError('El archivo está vacío.')

    columnas_recibidas = [
        normalizar_encabezado(columna)
        for columna in df.columns
    ]

    alias_catalogo = {
        'referencia': 'referencia',
        'numero de articulo': 'referencia',
        'descripcion': 'descripcion',
        'descripcion del articulo': 'descripcion',
        'codigo de barras': 'codigo',
    }

    columnas_mapeadas = [
        alias_catalogo.get(columna)
        for columna in columnas_recibidas
    ]

    if (
        len(columnas_recibidas) != 3
        or columnas_mapeadas != [
            'referencia',
            'descripcion',
            'codigo',
        ]
    ):
        raise ValueError(
            'El Catálogo General debe tener exactamente estas tres '
            'columnas y en este orden: Referencia, Descripción y '
            'Código de barras. También se aceptan los encabezados '
            'También se aceptan algunos encabezados anteriores compatibles.'
        )

    filas = []
    codigos_vistos = set()

    for indice, row in df.iterrows():
        numero = _limpiar_valor(
            row.iloc[0]
        )

        descripcion = _limpiar_valor(
            row.iloc[1]
        )

        codigo = _limpiar_valor(
            row.iloc[2]
        )

        codigo = re.sub(r'\s+', '', codigo)

        numero_fila = indice + 2

        if not codigo:
            raise ValueError(
                f'Falta el código de barras en la fila {numero_fila}.'
            )

        if not descripcion:
            raise ValueError(
                f'Falta la descripción en la fila {numero_fila}.'
            )

        if len(codigo) > 100:
            raise ValueError(
                f'Código de barras demasiado largo en la fila '
                f'{numero_fila}.'
            )

        if len(numero) > 100:
            raise ValueError(
                f'Referencia demasiado larga en la fila '
                f'{numero_fila}.'
            )

        if len(descripcion) > 255:
            raise ValueError(
                f'Descripción demasiado larga en la fila '
                f'{numero_fila}.'
            )

        if codigo in codigos_vistos:
            raise ValueError(
                f'El código de barras {codigo} está repetido '
                f'en el archivo. Fila {numero_fila}.'
            )

        codigos_vistos.add(codigo)

        filas.append({
            'numero_articulo': numero,
            'descripcion': descripcion,
            'codigo_barras': codigo,
        })

    if not filas:
        raise ValueError(
            'El archivo no contiene productos para importar.'
        )

    return filas


def importar_filas_catalogo_general(
    request,
    actor,
    filas,
    nombre_archivo,
    registrar_auditoria,
):
    from ..models import Producto

    codigos = [
        fila['codigo_barras']
        for fila in filas
    ]

    productos_existentes = (
        Producto.objects
        .select_for_update()
        .filter(codigo_barras__in=codigos)
        .order_by('id')
    )

    productos_activos = {}

    for producto in productos_existentes:
        if producto.estado != 'ACTIVO':
            continue

        if producto.codigo_barras in productos_activos:
            raise ValueError(
                f'Existe más de un producto activo con el código '
                f'{producto.codigo_barras}. Debe corregirse antes '
                'de continuar.'
            )

        productos_activos[producto.codigo_barras] = producto

    creados = 0
    actualizados = 0

    for fila in filas:
        codigo = fila['codigo_barras']

        producto = productos_activos.get(codigo)

        if producto is not None:
            producto.numero_articulo = fila['numero_articulo']
            producto.descripcion = fila['descripcion']

            producto.save(
                update_fields=[
                    'numero_articulo',
                    'descripcion',
                ]
            )

            accion = 'MODIFICAR'
            estado_operacion = 'actualizado'
            actualizados += 1

        else:
            producto = Producto.objects.create(
                codigo_barras=codigo,
                numero_articulo=fila['numero_articulo'],
                descripcion=fila['descripcion'],
                estado='ACTIVO',
            )

            productos_activos[codigo] = producto

            accion = 'CREAR'
            estado_operacion = 'creado'
            creados += 1

        registrar_auditoria(
            request=request,
            actor=actor,
            accion=accion,
            producto=producto,
            descripcion=(
                f'Importación de Base General desde '
                f'{nombre_archivo}. '
                f'Producto {estado_operacion}. '
                f'Código: {codigo}. '
                f'Referencia: {fila["numero_articulo"]}. '
                f'Descripción: {fila["descripcion"]}.'
            ),
        )

    return creados, actualizados