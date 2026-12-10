from copy import copy
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import re

from openpyxl import load_workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.styles import Font
from openpyxl.utils.cell import range_boundaries


RUTA_PLANTILLA = (
    Path(__file__).resolve().parents[2]
    / "plantillas"
    / "ESTADISTICA_EJEMPLO.xlsx"
)

RUTA_LOGO = (
    Path(__file__).resolve().parents[2]
    / "plantillas"
    / "logo_boccherini.png"
)

FILA_INICIO_PRODUCTOS = 10
FILA_INICIO_CONSOLIDADO = 3


class GeneracionExcelEstadisticoError(Exception):
    """Error controlado al generar el Excel estadístico."""


def _nombre_hoja(nombre, usados):
    """Genera un nombre válido y único para una hoja de Excel."""

    nombre = re.sub(r'[\[\]:*?/\\]', '-', str(nombre or 'BASE'))
    nombre = nombre.strip().strip("'") or 'BASE'
    nombre = nombre[:31]

    candidato = nombre
    consecutivo = 2

    while candidato.casefold() in usados:
        sufijo = f'_{consecutivo}'
        candidato = f'{nombre[:31 - len(sufijo)]}{sufijo}'
        consecutivo += 1

    usados.add(candidato.casefold())
    return candidato


def _buscar_fila(ws, texto):
    """Busca una etiqueta en toda la hoja y devuelve su fila."""

    objetivo = texto.strip().casefold()

    for fila in ws.iter_rows():
        for celda in fila:
            valor = celda.value

            if isinstance(valor, str) and valor.strip().casefold() == objetivo:
                return celda.row

    return None


def _copiar_imagenes(origen, destino):
    """Inserta una sola copia del logo oficial de Boccherini."""

    if not RUTA_LOGO.is_file():
        raise GeneracionExcelEstadisticoError(
            f'No se encontr? el logo oficial: {RUTA_LOGO}'
        )

    # Evitar im?genes duplicadas o superpuestas.
    destino._images.clear()

    logo = ExcelImage(str(RUTA_LOGO))
    logo.width = 218
    logo.height = 69
    logo.anchor = 'B2'

    destino.add_image(logo)

def _copiar_estilo_fila(ws, fila_origen, fila_destino):
    """Replica estilos, formatos y dimensiones de una fila."""

    for columna in range(1, ws.max_column + 1):
        origen = ws.cell(fila_origen, columna)
        destino = ws.cell(fila_destino, columna)

        if origen.has_style:
            destino._style = copy(origen._style)

        if origen.number_format:
            destino.number_format = origen.number_format

        if origen.alignment:
            destino.alignment = copy(origen.alignment)

        if origen.protection:
            destino.protection = copy(origen.protection)

    dimension = ws.row_dimensions[fila_origen]
    ws.row_dimensions[fila_destino].height = dimension.height
    ws.row_dimensions[fila_destino].hidden = dimension.hidden


def _insertar_filas_antes(ws, fila, cantidad):
    """
    Inserta filas y desplaza manualmente las celdas combinadas
    que estén ubicadas después de la posición de inserción.
    """

    if cantidad <= 0:
        return

    combinaciones = list(ws.merged_cells.ranges)

    for rango in combinaciones:
        ws.unmerge_cells(str(rango))

    ws.insert_rows(fila, cantidad)

    for rango in combinaciones:
        min_col, min_row, max_col, max_row = rango.bounds

        if min_row >= fila:
            min_row += cantidad
            max_row += cantidad
        elif max_row >= fila:
            max_row += cantidad

        ws.merge_cells(
            start_row=min_row,
            start_column=min_col,
            end_row=max_row,
            end_column=max_col,
        )


def _preparar_espacio_productos(ws, cantidad_productos, fila_total):
    """Amplía la zona de productos si supera la capacidad de la plantilla."""

    capacidad = fila_total - FILA_INICIO_PRODUCTOS

    if cantidad_productos > capacidad:
        adicionales = cantidad_productos - capacidad

        _insertar_filas_antes(ws, fila_total, adicionales)

        for fila in range(
            fila_total,
            fila_total + adicionales,
        ):
            _copiar_estilo_fila(
                ws,
                FILA_INICIO_PRODUCTOS,
                fila,
            )



def _eliminar_filas_ajustando_combinadas(ws, fila_inicio, cantidad):
    """Elimina filas vac?as y desplaza las celdas combinadas posteriores."""

    if cantidad <= 0:
        return

    fila_fin = fila_inicio + cantidad - 1
    combinadas = list(ws.merged_cells.ranges)

    for rango in combinadas:
        ws.unmerge_cells(str(rango))

    ws.delete_rows(fila_inicio, cantidad)

    for rango in combinadas:
        min_col, min_row, max_col, max_row = range_boundaries(str(rango))

        if max_row < fila_inicio:
            nueva_fila_min = min_row
            nueva_fila_max = max_row
        elif min_row > fila_fin:
            nueva_fila_min = min_row - cantidad
            nueva_fila_max = max_row - cantidad
        else:
            # Una combinaci?n dentro del bloque eliminado no se conserva.
            continue

        ws.merge_cells(
            start_row=nueva_fila_min,
            start_column=min_col,
            end_row=nueva_fila_max,
            end_column=max_col,
        )


def _escribir_productos(ws, datos, fila_total):
    """Escribe los productos y ajusta la tabla a su cantidad real."""

    productos = datos['productos']

    _preparar_espacio_productos(
        ws,
        len(productos),
        fila_total,
    )

    fila_total = _buscar_fila(ws, 'TOTAL DIFERENCIAS')

    if fila_total is None:
        raise GeneracionExcelEstadisticoError(
            f'No se encontr? TOTAL DIFERENCIAS en "{ws.title}".'
        )

    ultima_fila_producto = (
        FILA_INICIO_PRODUCTOS + len(productos) - 1
    )

    # Quitar ?nicamente las filas vac?as entre productos y totales.
    primera_fila_sobrante = ultima_fila_producto + 1
    cantidad_sobrante = fila_total - primera_fila_sobrante

    if cantidad_sobrante > 0:
        _eliminar_filas_ajustando_combinadas(
            ws,
            primera_fila_sobrante,
            cantidad_sobrante,
        )

    fila_total = _buscar_fila(ws, 'TOTAL DIFERENCIAS')

    for fila in range(FILA_INICIO_PRODUCTOS, fila_total):
        for columna in list(range(1, 14)) + list(range(15, 20)):
            ws.cell(fila, columna).value = None

    for indice, producto in enumerate(productos, start=1):
        fila = FILA_INICIO_PRODUCTOS + indice - 1

        ws.cell(fila, 1).value = indice
        ws.cell(fila, 2).value = (
            producto.get('numero_articulo')
            or producto.get('codigo_barras')
        )
        ws.cell(fila, 3).value = producto.get('descripcion')
        ws.cell(fila, 4).value = producto.get('existencias')
        ws.cell(fila, 5).value = producto.get('fisico')
        ws.cell(fila, 6).value = producto.get('costo_unitario')

        # Faltantes.
        ws.cell(fila, 7).value = (
            f'=IF(E{fila}<D{fila},E{fila}-D{fila},"")'
        )
        ws.cell(fila, 8).value = (
            f'=IF(E{fila}<D{fila},(E{fila}-D{fila})*F{fila},"")'
        )

        # Sobrantes: no multiplicar una celda que devuelve texto vac?o.
        ws.cell(fila, 9).value = (
            f'=IF(E{fila}>D{fila},E{fila}-D{fila},"")'
        )
        ws.cell(fila, 10).value = (
            f'=IF(E{fila}>D{fila},(E{fila}-D{fila})*F{fila},"")'
        )

        for columna in (11, 12, 13):
            ws.cell(fila, columna).value = None

    if productos:
        ultima = FILA_INICIO_PRODUCTOS + len(productos) - 1

        ws.cell(10, 15).value = f'=COUNT(A10:A{ultima})'
        ws.cell(10, 16).value = (
            f'=COUNTIF(G10:G{ultima},"<0")+'
            f'COUNTIF(I10:I{ultima},">0")'
        )
        ws.cell(10, 17).value = f'=SUM(D10:D{ultima})'
    else:
        ws.cell(10, 15).value = '=0'
        ws.cell(10, 16).value = '=0'
        ws.cell(10, 17).value = '=0'

    ws.cell(10, 18).value = '=IFERROR(P10/O10,0)'
    ws.cell(10, 19).value = '=1-R10'

    # Totales.
    for columna in (7, 8, 9, 10):
        letra = ws.cell(1, columna).column_letter
        formula = (
            f'=SUM({letra}10:{letra}{ultima_fila_producto})'
            if productos else '=0'
        )
        ws.cell(fila_total, columna).value = formula

    ws.cell(fila_total, 13).value = None

    return fila_total

def _escribir_novedades(ws, datos):
    """Inserta novedades y aplica formato correcto a sus diferencias."""

    novedades = datos.get('novedades', [])

    fila_observaciones = _buscar_fila(
        ws,
        'OBSERVACIONES Y RECOMENDACIONES',
    )

    if fila_observaciones is None:
        raise GeneracionExcelEstadisticoError(
            f'No se encontr? OBSERVACIONES Y RECOMENDACIONES '
            f'en la hoja "{ws.title}".'
        )

    cantidad_filas = 2 + len(novedades)
    fila_estilo_datos = FILA_INICIO_PRODUCTOS

    _insertar_filas_antes(
        ws,
        fila_observaciones,
        cantidad_filas,
    )

    fila_titulo = fila_observaciones
    fila_encabezados = fila_titulo + 1
    fila_inicio = fila_encabezados + 1

    fuente_negrita = Font(bold=True)

    _copiar_estilo_fila(
        ws,
        fila_observaciones + cantidad_filas,
        fila_titulo,
    )

    for col in range(1, 20):
        ws.cell(fila_titulo, col).value = None

    ws.merge_cells(
        start_row=fila_titulo,
        start_column=2,
        end_row=fila_titulo,
        end_column=13,
    )

    celda_titulo = ws.cell(fila_titulo, 2)
    celda_titulo.value = (
        'NOVEDADES (PRODUCTOS CON FALTANTES O SOBRANTES)'
    )
    celda_titulo.font = fuente_negrita

    encabezados = [
        '?TEM',
        'REFERENCIA',
        'DESCRIPCI?N',
        'EXISTENCIAS',
        'F?SICO',
        'COSTO UNIT.',
        'DIFERENCIA $',
        'DIFERENCIA UNID.',
    ]

    _copiar_estilo_fila(
        ws,
        FILA_INICIO_PRODUCTOS - 1,
        fila_encabezados,
    )

    for col in range(1, 20):
        ws.cell(fila_encabezados, col).value = None

    for columna, valor in enumerate(encabezados, start=1):
        celda = ws.cell(fila_encabezados, columna)
        celda.value = valor
        celda.font = fuente_negrita

    for indice, novedad in enumerate(novedades, start=1):
        fila = fila_inicio + indice - 1

        _copiar_estilo_fila(
            ws,
            fila_estilo_datos,
            fila,
        )

        ws.cell(fila, 1).value = indice
        ws.cell(fila, 2).value = (
            novedad.get('numero_articulo')
            or novedad.get('codigo_barras')
        )
        ws.cell(fila, 3).value = novedad.get('descripcion')
        ws.cell(fila, 4).value = novedad.get('existencias') or 0
        ws.cell(fila, 5).value = novedad.get('fisico') or 0
        ws.cell(fila, 6).value = (
            novedad.get('costo_unitario') or Decimal('0')
        )

        ws.cell(fila, 8).value = f'=E{fila}-D{fila}'
        ws.cell(fila, 7).value = (
            f'=H{fila}*F{fila}'
        )

        # G = dinero firmado. H = unidades enteras firmadas.
        ws.cell(fila, 7).number_format = '"$"#,##0;-"$"#,##0;0'
        ws.cell(fila, 8).number_format = '#,##0;-#,##0;0'

        for col in range(9, 20):
            ws.cell(fila, col).value = None

    return fila_inicio, fila_inicio + len(novedades) - 1

def _preparar_hoja_base(wb, plantilla, datos, nombre_hoja, usados):
    """Duplica la plantilla PVB y la llena con una base."""

    if plantilla is None:
        raise GeneracionExcelEstadisticoError(
            'No se encontr? la hoja modelo PVB en la plantilla.'
        )

    nombre = _nombre_hoja(nombre_hoja, usados)

    ws = wb.copy_worksheet(plantilla)
    ws.title = nombre

    _copiar_imagenes(plantilla, ws)

    fila_total = _buscar_fila(ws, 'TOTAL DIFERENCIAS')
    fila_observaciones = _buscar_fila(
        ws,
        'OBSERVACIONES Y RECOMENDACIONES',
    )

    if fila_total is None or fila_observaciones is None:
        raise GeneracionExcelEstadisticoError(
            f'La plantilla no contiene las secciones esperadas '
            f'en la hoja "{plantilla.title}".'
        )

    # ?nica tabla de productos: incluye todos los productos conciliados.
    _escribir_productos(ws, datos, fila_total)

    # No insertar un segundo cuadro de novedades.
    # Las diferencias ya quedan reflejadas en la tabla principal.

    from django.utils import timezone

    fecha = timezone.localdate()
    meses = (
        'ENERO', 'FEBRERO', 'MARZO', 'ABRIL',
        'MAYO', 'JUNIO', 'JULIO', 'AGOSTO',
        'SEPTIEMBRE', 'OCTUBRE', 'NOVIEMBRE', 'DICIEMBRE',
    )
    fecha_texto = f'{fecha.day:02d}/{meses[fecha.month - 1]}/{fecha.year}'

    ws['D2'] = (
        f'ESTADISTICA DE EXACTITUD DE INVENTARIOS {fecha_texto}'
    )
    ws['C5'] = (
        f'Responsable: {datos.get("responsable") or "No registrado"}'
    )
    ws['C6'] = (
        f'\u00c1rea: {datos.get("area") or datos["nombre"]}'
    )

    return ws

def _escribir_consolidado(ws, reportes):
    """
    Vincula los indicadores del consolidado con las hojas
    individuales de cada bodega mediante f?rmulas.
    reportes contiene tuplas (nombre_hoja, datos).
    """

    fila_total = _buscar_fila(ws, 'TOTAL')

    if fila_total is None:
        raise GeneracionExcelEstadisticoError(
            'No se encontr? la fila TOTAL del consolidado.'
        )

    capacidad = fila_total - FILA_INICIO_CONSOLIDADO
    adicionales = max(0, len(reportes) - capacidad)

    if adicionales:
        _insertar_filas_antes(ws, fila_total, adicionales)

        for fila in range(fila_total, fila_total + adicionales):
            _copiar_estilo_fila(
                ws,
                FILA_INICIO_CONSOLIDADO,
                fila,
            )

        fila_total += adicionales

    for fila in range(FILA_INICIO_CONSOLIDADO, fila_total):
        for columna in range(1, 7):
            ws.cell(fila, columna).value = None

    for indice, (nombre_hoja, datos) in enumerate(reportes):
        fila = FILA_INICIO_CONSOLIDADO + indice
        nombre_formula = nombre_hoja.replace("'", "''")

        ws.cell(fila, 1).value = datos.get('sigla') or datos['nombre']
        ws.cell(fila, 2).value = f"='{nombre_formula}'!O10"
        ws.cell(fila, 3).value = f"='{nombre_formula}'!P10"
        ws.cell(fila, 4).value = f"='{nombre_formula}'!Q10"
        ws.cell(fila, 5).value = f"='{nombre_formula}'!R10"
        ws.cell(fila, 6).value = f"='{nombre_formula}'!S10"

    ultima_fila = FILA_INICIO_CONSOLIDADO + len(reportes) - 1

    # Eliminar las filas sobrantes entre las bodegas y TOTAL.
    if reportes:
        primera_fila_vacia = ultima_fila + 1
        cantidad_sobrante = fila_total - primera_fila_vacia

        if cantidad_sobrante > 0:
            _eliminar_filas_ajustando_combinadas(
                ws,
                primera_fila_vacia,
                cantidad_sobrante,
            )
            fila_total -= cantidad_sobrante

    ws.cell(fila_total, 1).value = 'TOTAL'
    ws.cell(fila_total, 2).value = (
        f'=SUM(B{FILA_INICIO_CONSOLIDADO}:B{ultima_fila})'
    )
    ws.cell(fila_total, 3).value = (
        f'=SUM(C{FILA_INICIO_CONSOLIDADO}:C{ultima_fila})'
    )
    ws.cell(fila_total, 4).value = (
        f'=SUM(D{FILA_INICIO_CONSOLIDADO}:D{ultima_fila})'
    )
    ws.cell(fila_total, 5).value = (
        f'=IFERROR(SUMPRODUCT('
        f'B{FILA_INICIO_CONSOLIDADO}:B{ultima_fila},'
        f'E{FILA_INICIO_CONSOLIDADO}:E{ultima_fila}'
        f')/SUM(B{FILA_INICIO_CONSOLIDADO}:B{ultima_fila}),0)'
    )
    ws.cell(fila_total, 6).value = f'=1-E{fila_total}'

def generar_excel_estadistico(reportes):
    """
    Genera un ?nico libro Excel con una hoja por base
    y una hoja final CONSOLIDADO.
    """

    if not reportes:
        raise GeneracionExcelEstadisticoError(
            'No hay bases para generar el reporte estad?stico.'
        )

    if not RUTA_PLANTILLA.is_file():
        raise GeneracionExcelEstadisticoError(
            f'No se encontr? la plantilla: {RUTA_PLANTILLA}'
        )

    if not RUTA_LOGO.is_file():
        raise GeneracionExcelEstadisticoError(
            f'No se encontr? el logo oficial: {RUTA_LOGO}'
        )

    try:
        wb = load_workbook(RUTA_PLANTILLA, keep_links=False)

        if 'PVB' not in wb.sheetnames:
            raise GeneracionExcelEstadisticoError(
                'La plantilla no contiene la hoja PVB.'
            )

        if 'CONSOLIDADO' not in wb.sheetnames:
            raise GeneracionExcelEstadisticoError(
                'La plantilla no contiene la hoja CONSOLIDADO.'
            )

        plantilla = wb['PVB']
        consolidado = wb['CONSOLIDADO']

        for nombre in list(wb.sheetnames):
            if nombre not in ('PVB', 'CONSOLIDADO'):
                del wb[nombre]

        usados = {'consolidado'}
        hojas_reportes = []

        for indice, datos in enumerate(reportes):
            nombre = (
                datos.get('sigla')
                or datos.get('nombre')
                or f'BASE {indice + 1}'
            )

            hoja = _preparar_hoja_base(
                wb,
                plantilla,
                datos,
                nombre,
                usados,
            )

            hojas_reportes.append((hoja.title, datos))

        _escribir_consolidado(consolidado, hojas_reportes)

        wb.remove(plantilla)

        wb._sheets.remove(consolidado)
        wb._sheets.append(consolidado)

        # Solicitar a Excel que recalcule todas las f?rmulas al abrir.
        wb.calculation.fullCalcOnLoad = True
        wb.calculation.forceFullCalc = True
        wb.calculation.calcMode = 'auto'

        salida = BytesIO()
        wb.save(salida)
        salida.seek(0)

        return salida

    except GeneracionExcelEstadisticoError:
        raise
    except Exception as error:
        raise GeneracionExcelEstadisticoError(
            f'No fue posible generar el archivo Excel: {error}'
        ) from error
