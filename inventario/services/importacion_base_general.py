import re
import unicodedata
from io import StringIO

import pandas as pd
from django.db import transaction
from django.db.models import Q


COLUMNAS_CATALOGO = [
    'referenc\u00eda',
    'descripci\u00f3n',
    'c\u00f3digo de barras',
]


def leer_archivo_catalogo(archivo, nombre_archivo):
    extension = nombre_archivo.lower()

    if extension.endswith('.csv'):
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

    if extension.endswith('.ods'):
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


def _normalizar_codigo_barras_catalogo(valor):
    codigo = _limpiar_valor(valor)

    sin_acentos = unicodedata.normalize("NFKD", codigo)
    sin_acentos = "".join(
        caracter
        for caracter in sin_acentos
        if not unicodedata.combining(caracter)
    ).strip().upper()

    valores_sin_codigo = {
        "",
        "N/A",
        "NA",
        "SIN CODIGO",
        "SIN CODIGO DE BARRAS",
    }

    return "" if sin_acentos in valores_sin_codigo else codigo


def preparar_filas_catalogo(df):
    if df.empty:
        raise ValueError('El archivo est\u00e1 vac\u00edo.')

    columnas_recibidas = [
        str(columna)
        for columna in df.columns
    ]

    if columnas_recibidas != COLUMNAS_CATALOGO:
        errores = []

        total_columnas = max(
            len(columnas_recibidas),
            len(COLUMNAS_CATALOGO),
        )

        for posicion in range(total_columnas):
            esperado = (
                COLUMNAS_CATALOGO[posicion]
                if posicion < len(COLUMNAS_CATALOGO)
                else None
            )

            recibido = (
                columnas_recibidas[posicion]
                if posicion < len(columnas_recibidas)
                else None
            )

            if esperado != recibido:
                errores.append(
                    f"Columna {posicion + 1}: "
                    f"se esperaba {esperado!r}, "
                    f"se recibi\u00f3 {recibido!r}."
                )

        raise ValueError(
            "Los encabezados no coinciden exactamente con el formato "
            "oficial del Cat\u00e1logo General. Deben ser, en este orden: "
            + ", ".join(COLUMNAS_CATALOGO)
            + ". "
            + " ".join(errores)
        )

    filas = []
    codigos_vistos = set()
    referencias_sin_codigo_vistas = set()

    for indice, row in df.iterrows():
        numero = _limpiar_valor(row.iloc[0])
        descripcion = _limpiar_valor(row.iloc[1])
        codigo = _normalizar_codigo_barras_catalogo(row.iloc[2])
        numero_fila = indice + 2

        if not descripcion:
            raise ValueError(
                'Su archivo Excel est\u00e1 incompleto, verifique antes de subir. '
                f'Falta la descripci\u00f3n en la fila {numero_fila}.'
            )

        if not numero and not codigo:
            raise ValueError(
                'Su archivo Excel est\u00e1 incompleto, verifique antes de subir. '
                f'La fila {numero_fila} debe tener referencia o c\u00f3digo '
                'de barras.'
            )

        if len(numero) > 100:
            raise ValueError(
                f'Referencia demasiado larga en la fila {numero_fila}.'
            )

        if len(descripcion) > 255:
            raise ValueError(
                f'Descripci\u00f3n demasiado larga en la fila {numero_fila}.'
            )

        if len(codigo) > 100:
            raise ValueError(
                f'C\u00f3digo de barras demasiado largo en la fila {numero_fila}.'
            )

        if any(caracter.isspace() for caracter in codigo):
            raise ValueError(
                f'El c\u00f3digo de barras contiene espacios en la fila '
                f'{numero_fila}.'
            )

        if any(
            ord(caracter) < 32 or ord(caracter) == 127
            for caracter in codigo
        ):
            raise ValueError(
                f'El c\u00f3digo de barras contiene caracteres no permitidos '
                f'en la fila {numero_fila}.'
            )

        if codigo:
            if codigo in codigos_vistos:
                raise ValueError(
                    f'El c\u00f3digo de barras {codigo} est\u00e1 repetido '
                    f'en el archivo. Fila {numero_fila}.'
                )

            codigos_vistos.add(codigo)
        else:
            if numero in referencias_sin_codigo_vistas:
                raise ValueError(
                    f'La referencia {numero} est\u00e1 repetida en el archivo '
                    'en productos sin c\u00f3digo de barras. '
                    f'Fila {numero_fila}.'
                )

            referencias_sin_codigo_vistas.add(numero)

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


@transaction.atomic
def importar_filas_catalogo_general(
    request,
    actor,
    filas,
    nombre_archivo,
    registrar_auditoria,
):
    from ..models import Producto

    codigos = {
        fila.get('codigo_barras') or ''
        for fila in filas
        if fila.get('codigo_barras')
    }

    referencias = {
        fila.get('numero_articulo') or ''
        for fila in filas
        if fila.get('numero_articulo')
    }

    consulta = Q(pk__in=[])

    if codigos:
        consulta |= Q(codigo_barras__in=codigos)

    if referencias:
        consulta |= Q(numero_articulo__in=referencias)

    productos_existentes = (
        Producto.objects
        .select_for_update()
        .filter(consulta)
        .order_by('id')
    )

    productos_activos_por_codigo = {}
    productos_activos_por_referencia = {}

    for producto in productos_existentes:
        if producto.estado != 'ACTIVO':
            continue

        if producto.codigo_barras:
            productos_activos_por_codigo.setdefault(
                producto.codigo_barras,
                [],
            ).append(producto)

        if producto.numero_articulo:
            productos_activos_por_referencia.setdefault(
                producto.numero_articulo,
                [],
            ).append(producto)

    creados = 0
    actualizados = 0

    for fila in filas:
        codigo = fila.get('codigo_barras') or ''
        referencia = fila.get('numero_articulo') or ''

        coincidencias_codigo = (
            productos_activos_por_codigo.get(codigo, [])
            if codigo else []
        )

        coincidencias_referencia = (
            productos_activos_por_referencia.get(referencia, [])
            if referencia else []
        )

        if len(coincidencias_codigo) > 1:
            raise ValueError(
                f'Existe m\u00e1s de un producto activo con el c\u00f3digo '
                f'{codigo}. Debe corregirse antes de continuar.'
            )

        if not codigo and len(coincidencias_referencia) > 1:
            raise ValueError(
                f'La referencia {referencia} identifica varios '
                'productos activos en el Cat\u00e1logo General. '
                'Debe corregirse antes de continuar.'
            )

        producto_por_codigo = (
            coincidencias_codigo[0]
            if coincidencias_codigo else None
        )

        producto_por_referencia = (
            coincidencias_referencia[0]
            if len(coincidencias_referencia) == 1 else None
        )

        if (
            producto_por_codigo is not None
            and producto_por_referencia is not None
            and producto_por_codigo.pk != producto_por_referencia.pk
        ):
            raise ValueError(
                f'La referencia {referencia} y el c\u00f3digo {codigo} '
                'identifican productos diferentes en el Cat\u00e1logo General.'
            )

        if codigo:
            producto = producto_por_codigo

            if producto is None and producto_por_referencia is not None:
                raise ValueError(
                    f'La referencia {referencia} ya pertenece a otro '
                    f'producto con c\u00f3digo '
                    f'{producto_por_referencia.codigo_barras or "N/A"}. '
                    'No se puede asociar un c\u00f3digo diferente.'
                )
        else:
            producto = producto_por_referencia

        if producto is not None:
            campos_actualizados = []

            # Una referencia vac\u00eda no debe borrar la existente.
            if referencia and producto.numero_articulo != referencia:
                producto.numero_articulo = referencia
                campos_actualizados.append('numero_articulo')

            if producto.descripcion != fila['descripcion']:
                producto.descripcion = fila['descripcion']
                campos_actualizados.append('descripcion')

            if campos_actualizados:
                producto.save(update_fields=campos_actualizados)

            accion = 'MODIFICAR'
            estado_operacion = 'actualizado'
            actualizados += 1

        else:
            producto = Producto.objects.create(
                codigo_barras=codigo,
                numero_articulo=referencia,
                descripcion=fila['descripcion'],
                estado='ACTIVO',
            )

            accion = 'CREAR'
            estado_operacion = 'creado'
            creados += 1

            if codigo:
                productos_activos_por_codigo.setdefault(codigo, []).append(
                    producto
                )

            if referencia:
                productos_activos_por_referencia.setdefault(
                    referencia,
                    [],
                ).append(producto)

        registrar_auditoria(
            request=request,
            actor=actor,
            accion=accion,
            producto=producto,
            descripcion=(
                f'Importaci\u00f3n de Base General desde '
                f'{nombre_archivo}. '
                f'Producto {estado_operacion}. '
                f'C\u00f3digo: {codigo or "N/A"}. '
                f'Referencia: {referencia or "N/A"}. '
                f'Descripci\u00f3n: {fila["descripcion"]}.'
            ),
        )

    return creados, actualizados
