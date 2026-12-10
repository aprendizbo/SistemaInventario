from io import BytesIO

from django.db.models import F, Q
from django.utils.timezone import is_aware, localtime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from ...models import (
    BaseProducto,
    ConteoDetalle,
    HistorialProducto,
    LogAuditoria,
    SesionInventario,
    SubBaseInventario,
)
from ...models.novedades import Novedad


def fecha_excel(fecha):
    if not fecha:
        return ""
    if hasattr(fecha, "tzinfo") and is_aware(fecha):
        fecha = localtime(fecha)
    return fecha.strftime("%Y-%m-%d %H:%M:%S")


def aplicar_estilo_hoja(hoja):
    color_encabezado = "1F4E78"
    color_texto = "FFFFFF"
    color_borde = "D9E2F3"
    borde = Border(bottom=Side(style="thin", color=color_borde))

    for celda in hoja[1]:
        celda.fill = PatternFill(
            fill_type="solid",
            fgColor=color_encabezado,
        )
        celda.font = Font(bold=True, color=color_texto, size=10)
        celda.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True,
        )
        celda.border = borde

    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = hoja.dimensions
    hoja.row_dimensions[1].height = 36

    # Ajustar anchos sin permitir columnas excesivamente grandes.
    for columna in hoja.columns:
        valores = [
            len(str(celda.value))
            for celda in columna
            if celda.value is not None
        ]

        if valores:
            ancho = min(max(max(valores) + 2, 12), 45)
            hoja.column_dimensions[columna[0].column_letter].width = ancho


def obtener_estadisticas_diferencias(conteos):
    """
    Calcula diferencias individuales contra el stock inicial registrado.

    Cada registro de ConteoDetalle representa un conteo realizado.
    Una cantidad igual a cero es válida y no se considera pendiente.
    """
    positivas = 0
    negativas = 0
    iguales = 0
    diferencia_neta = 0

    for cantidad, stock_teorico in conteos.values_list(
        "cantidad",
        "base_producto__stock_teorico",
    ):
        diferencia = (cantidad or 0) - (stock_teorico or 0)
        diferencia_neta += diferencia

        if diferencia > 0:
            positivas += 1
        elif diferencia < 0:
            negativas += 1
        else:
            iguales += 1

    return {
        "positivas": positivas,
        "negativas": negativas,
        "iguales": iguales,
        "neta": diferencia_neta,
    }


def obtener_estadisticas_finales(subbase):
    """
    Calcula las diferencias definitivas usando exclusivamente
    el historial generado por la conciliación.
    """
    historial = HistorialProducto.objects.filter(
        subbase=subbase,
    )

    positivas = 0
    negativas = 0
    iguales = 0
    diferencia_neta = 0

    for diferencia in historial.values_list("diferencia", flat=True):
        valor = diferencia or 0
        diferencia_neta += valor

        if valor > 0:
            positivas += 1
        elif valor < 0:
            negativas += 1
        else:
            iguales += 1

    return {
        "positivas": positivas,
        "negativas": negativas,
        "iguales": iguales,
        "neta": diferencia_neta,
    }


def construir_hoja_resumen(wb, base, subbases):
    hoja = wb.active
    hoja.title = "Resumen"

    hoja.append([
        "Base principal",
        "Estado base principal",
        "Propietario base",
        "Fecha creación base",
        "Subbase",
        "Estado subbase",
        "Propietario subbase",
        "Fecha creación subbase",
        "Excel importado",
        "Conciliación aplicada",
        "Sesiones",
        "Productos",
        "Fecha conciliación",
        "Conciliado por",
        "Fecha cierre subbase",
        "Cerrado por",
    ])

    for subbase in subbases:
        total_sesiones = SesionInventario.objects.filter(
            subbase=subbase,
        ).count()

        if subbase.conciliacion_aplicada:
            total_productos = HistorialProducto.objects.filter(
                subbase=subbase,
            ).count()
        else:
            total_productos = BaseProducto.objects.filter(
                subbase=subbase,
            ).count()

        hoja.append([
            base.nombre,
            base.get_estado_display(),
            base.creado_por.username if base.creado_por else "",
            fecha_excel(base.fecha_creacion),
            subbase.nombre,
            subbase.get_estado_display(),
            subbase.creado_por.username if subbase.creado_por else "",
            fecha_excel(subbase.fecha_creacion),
            "Sí" if subbase.excel_importado else "No",
            "Sí" if subbase.conciliacion_aplicada else "No",
            total_sesiones,
            total_productos,
            fecha_excel(subbase.fecha_conciliacion),
            subbase.conciliado_por.username if subbase.conciliado_por else "",
            fecha_excel(subbase.fecha_cierre),
            subbase.cerrado_por.username if subbase.cerrado_por else "",
        ])

    aplicar_estilo_hoja(hoja)


def construir_hoja_estadisticas(wb, base, subbases):
    hoja = wb.create_sheet("Estadisticas")

    hoja.append([
        "Tipo de registro",
        "Base principal",
        "Subbase",
        "ID sesión",
        "Nombre sesión",
        "Estado sesión",
        "Productos esperados",
        "Conteos registrados",
        "Pendientes",
        "Cobertura (%)",
        "Diferencias positivas",
        "Diferencias negativas",
        "Sin diferencia",
        "Diferencia neta",
        "Productos con diferencia final positiva",
        "Productos con diferencia final negativa",
        "Productos sin diferencia final",
        "Diferencia final neta",
    ])

    for subbase in subbases:
        sesiones = list(
            SesionInventario.objects.filter(
                subbase=subbase,
            ).order_by("fecha_inicio", "id")
        )

        total_productos = BaseProducto.objects.filter(
            subbase=subbase,
        ).count()

        # Solo se consideran conteos cuya sesión y producto
        # pertenecen realmente a esta misma subbase.
        conteos_subbase = ConteoDetalle.objects.filter(
            sesion__subbase=subbase,
            base_producto__subbase=subbase,
        )

        total_conteos = conteos_subbase.count()

        if subbase.excel_importado:
            esperados = total_productos * len(sesiones)
            pendientes = max(esperados - total_conteos, 0)
            cobertura = (
                round((total_conteos / esperados) * 100, 2)
                if esperados
                else 0.0
            )
        else:
            esperados = ""
            pendientes = ""
            cobertura = ""

        diferencias = obtener_estadisticas_diferencias(
            conteos_subbase,
        )

        if subbase.conciliacion_aplicada:
            finales = obtener_estadisticas_finales(subbase)
        else:
            finales = None

        hoja.append([
            "SUBBASE",
            base.nombre,
            subbase.nombre,
            "",
            "",
            "",
            esperados,
            total_conteos,
            pendientes,
            cobertura,
            diferencias["positivas"],
            diferencias["negativas"],
            diferencias["iguales"],
            diferencias["neta"],
            finales["positivas"] if finales else "",
            finales["negativas"] if finales else "",
            finales["iguales"] if finales else "",
            finales["neta"] if finales else "",
        ])

        for sesion in sesiones:
            conteos_sesion = ConteoDetalle.objects.filter(
                sesion=sesion,
                base_producto__subbase=subbase,
            )

            registrados = conteos_sesion.count()

            if subbase.excel_importado:
                esperados_sesion = total_productos
                pendientes_sesion = max(
                    esperados_sesion - registrados,
                    0,
                )
                cobertura_sesion = (
                    round((registrados / esperados_sesion) * 100, 2)
                    if esperados_sesion
                    else 0.0
                )
            else:
                esperados_sesion = ""
                pendientes_sesion = ""
                cobertura_sesion = ""

            diferencias_sesion = obtener_estadisticas_diferencias(
                conteos_sesion,
            )

            hoja.append([
                "SESIÓN",
                base.nombre,
                subbase.nombre,
                sesion.id,
                sesion.nombre,
                sesion.get_estado_display(),
                esperados_sesion,
                registrados,
                pendientes_sesion,
                cobertura_sesion,
                diferencias_sesion["positivas"],
                diferencias_sesion["negativas"],
                diferencias_sesion["iguales"],
                diferencias_sesion["neta"],
                "",
                "",
                "",
                "",
            ])

    aplicar_estilo_hoja(hoja)


def construir_hoja_productos(wb, base, subbases):
    hoja = wb.create_sheet("Productos")

    hoja.append([
        "Base principal",
        "Subbase",
        "Estado subbase",
        "Origen de información",
        "Código de barras",
        "Referencia",
        "Descripción",
        "Stock",
        "Costo",
        "Cantidad contada",
        "Diferencia",
    ])

    for subbase in subbases:
        if subbase.conciliacion_aplicada:
            productos = HistorialProducto.objects.filter(
                subbase=subbase,
            ).order_by("descripcion", "codigo_barras")

            origen = "Historial (Conciliado)"

            for producto in productos:
                hoja.append([
                    base.nombre,
                    subbase.nombre,
                    subbase.get_estado_display(),
                    origen,
                    producto.codigo_barras,
                    producto.numero_articulo,
                    producto.descripcion,
                    producto.stock_teorico,
                    producto.precio_articulo,
                    producto.cantidad_contada,
                    producto.diferencia,
                ])
        else:
            productos = BaseProducto.objects.filter(
                subbase=subbase,
            ).order_by("descripcion", "codigo_barras")

            origen = "BaseProducto (Activo)"

            for producto in productos:
                hoja.append([
                    base.nombre,
                    subbase.nombre,
                    subbase.get_estado_display(),
                    origen,
                    producto.codigo_barras,
                    producto.numero_articulo,
                    producto.descripcion,
                    producto.stock_teorico,
                    producto.precio_articulo,
                    "",
                    "",
                ])

    aplicar_estilo_hoja(hoja)


def construir_hoja_sesiones(wb, base):
    hoja = wb.create_sheet("Sesiones")

    hoja.append([
        "Base principal",
        "Subbase",
        "ID Sesión",
        "Nombre Sesión",
        "Estado",
        "Creado por",
        "Fecha inicio",
        "Fecha fin",
    ])

    sesiones = (
        SesionInventario.objects
        .filter(subbase__base_principal=base)
        .select_related("subbase", "creado_por")
        .order_by("subbase__id", "fecha_inicio", "id")
    )

    for sesion in sesiones:
        hoja.append([
            base.nombre,
            sesion.subbase.nombre,
            sesion.id,
            sesion.nombre,
            sesion.get_estado_display(),
            sesion.creado_por.username if sesion.creado_por else "",
            fecha_excel(sesion.fecha_inicio),
            fecha_excel(sesion.fecha_fin),
        ])

    aplicar_estilo_hoja(hoja)


def construir_hoja_conteos(wb, base):
    hoja = wb.create_sheet("Conteos")

    hoja.append([
        "Base principal",
        "Subbase",
        "ID Sesión",
        "Nombre Sesión",
        "Estado sesión",
        "Usuario",
        "Código de barras",
        "Referencia",
        "Descripción",
        "Stock",
        "Cantidad contada",
        "Diferencia",
        "Fecha conteo",
    ])

    conteos = (
        ConteoDetalle.objects
        .filter(
            sesion__subbase__base_principal=base,
            base_producto__subbase=F("sesion__subbase"),
        )
        .select_related(
            "sesion__subbase",
            "usuario",
            "base_producto",
        )
        .order_by(
            "sesion__subbase__id",
            "sesion__fecha_inicio",
            "sesion__id",
            "fecha_conteo",
        )
    )

    for conteo in conteos:
        producto = conteo.base_producto
        diferencia = (conteo.cantidad or 0) - (producto.stock_teorico or 0)

        hoja.append([
            base.nombre,
            conteo.sesion.subbase.nombre,
            conteo.sesion.id,
            conteo.sesion.nombre,
            conteo.sesion.get_estado_display(),
            conteo.usuario.username if conteo.usuario else "",
            producto.codigo_barras,
            producto.numero_articulo,
            producto.descripcion,
            producto.stock_teorico,
            conteo.cantidad,
            diferencia,
            fecha_excel(conteo.fecha_conteo),
        ])

    aplicar_estilo_hoja(hoja)


def construir_hoja_novedades(wb, base):
    hoja = wb.create_sheet("Novedades")

    hoja.append([
        "Base principal",
        "Subbase",
        "ID Sesión",
        "Sesión",
        "Código detectado",
        "Descripción manual",
        "Cantidad",
        "Motivo",
        "Estado",
        "Usuario",
        "Fecha",
    ])

    novedades = (
        Novedad.objects
        .filter(sesion__subbase__base_principal=base)
        .select_related("sesion", "sesion__subbase", "usuario")
        .order_by("sesion__subbase__id", "fecha", "id")
    )

    for novedad in novedades:
        hoja.append([
            base.nombre,
            novedad.sesion.subbase.nombre,
            novedad.sesion.id,
            novedad.sesion.nombre,
            novedad.codigo_barras_detectado or "",
            novedad.descripcion_manual or "",
            novedad.cantidad,
            novedad.get_motivo_display(),
            novedad.get_estado_display(),
            novedad.usuario.username if novedad.usuario else "",
            fecha_excel(novedad.fecha),
        ])

    aplicar_estilo_hoja(hoja)


def construir_hoja_historial(wb, base):
    hoja = wb.create_sheet("Historial")

    hoja.append([
        "Base principal",
        "Subbase",
        "Sesión definitiva",
        "Código de barras",
        "Referencia",
        "Descripción",
        "Stock",
        "Costo",
        "Cantidad contada",
        "Diferencia",
        "Fecha registro",
        "Fecha actualización",
    ])

    historiales = (
        HistorialProducto.objects
        .filter(subbase__base_principal=base)
        .select_related(
            "subbase",
            "sesion_final",
        )
        .order_by(
            "subbase__id",
            "descripcion",
        )
    )

    for historial in historiales:
        hoja.append([
            base.nombre,
            historial.subbase.nombre,
            (
                historial.sesion_final.nombre
                if historial.sesion_final
                else "No identificada (historial anterior)"
            ),
            historial.codigo_barras,
            historial.numero_articulo,
            historial.descripcion,
            historial.stock_teorico,
            historial.precio_articulo,
            historial.cantidad_contada,
            historial.diferencia,
            fecha_excel(historial.fecha_registro),
            fecha_excel(historial.fecha_actualizacion),
        ])

    aplicar_estilo_hoja(hoja)


def construir_hoja_auditoria(wb, base):
    hoja = wb.create_sheet("Auditoria")

    hoja.append([
        "Base principal",
        "Subbase",
        "Usuario",
        "Acción",
        "Modelo",
        "Descripción",
        "Dirección IP",
        "Fecha y hora",
    ])

    logs = (
        LogAuditoria.objects
        .filter(
            Q(base_principal=base)
            | Q(subbase__base_principal=base)
        )
        .select_related("usuario", "subbase")
        .order_by("fecha_hora")
    )

    for log in logs:
        hoja.append([
            base.nombre,
            log.subbase.nombre if log.subbase else "",
            log.usuario.username if log.usuario else "Sistema",
            log.get_accion_display(),
            log.modelo,
            log.descripcion,
            log.ip_direccion,
            fecha_excel(log.fecha_hora),
        ])

    aplicar_estilo_hoja(hoja)


def generar_excel_base(base):
    """
    Genera un único Excel consolidado de la base principal
    y todas sus subbases independientes.
    """
    wb = Workbook()

    subbases = list(
        SubBaseInventario.objects
        .filter(base_principal=base)
        .select_related(
            "creado_por",
            "conciliado_por",
            "cerrado_por",
        )
        .order_by("id")
    )

    construir_hoja_resumen(wb, base, subbases)
    construir_hoja_estadisticas(wb, base, subbases)
    construir_hoja_productos(wb, base, subbases)
    construir_hoja_sesiones(wb, base)
    construir_hoja_conteos(wb, base)
    construir_hoja_novedades(wb, base)
    construir_hoja_historial(wb, base)
    construir_hoja_auditoria(wb, base)

    buffer = BytesIO()
    wb.save(buffer)

    return buffer.getvalue()


def generar_excel_diario(sesion):
    """
    Genera el reporte individual de una sesion usando la plantilla
    corporativa original PLANTILLA_CONTEO_EJEMPLO.xlsx.
    """

    from copy import copy
    from pathlib import Path

    from django.utils import timezone
    from openpyxl import load_workbook
    from openpyxl.drawing.image import Image as ExcelImage
    from openpyxl.utils.cell import range_boundaries

    ruta_plantilla = (
        Path(__file__).resolve().parents[2]
        / "plantillas"
        / "PLANTILLA_CONTEO_EJEMPLO.xlsx"
    )

    if not ruta_plantilla.is_file():
        raise FileNotFoundError(
            f"No se encontro la plantilla oficial: {ruta_plantilla}"
        )

    subbase = sesion.subbase
    base = subbase.base_principal
    bodega = base.bodega

    # Solo se incluyen los registros de la sesion solicitada.
    conteos = list(
        ConteoDetalle.objects
        .filter(
            sesion=sesion,
            base_producto__subbase=subbase,
        )
        .select_related("base_producto", "usuario")
        .order_by(
            "base_producto__descripcion",
            "base_producto__numero_articulo",
            "id",
        )
    )

    wb = load_workbook(ruta_plantilla)
    hoja = wb.active

    # Sustituir la imagen de la plantilla por el logo azul oficial.
    ruta_logo = (
        Path(__file__).resolve().parents[2]
        / "plantillas"
        / "logo_boccherini.png"
    )

    if not ruta_logo.is_file():
        wb.close()
        raise FileNotFoundError(
            f"No se encontro el logo oficial: {ruta_logo}"
        )

    if hoja._images:
        imagen_original = hoja._images[0]
        ancla_logo = copy(imagen_original.anchor)
        ancho_logo = imagen_original.width
        alto_logo = imagen_original.height
    else:
        ancla_logo = "A2"
        ancho_logo = 218
        alto_logo = 69

    hoja._images.clear()
    logo = ExcelImage(str(ruta_logo))
    logo.width = ancho_logo
    logo.height = alto_logo
    logo.anchor = ancla_logo
    hoja.add_image(logo)

    # Convertir fechas a la zona horaria local del proyecto.
    def fecha_local(fecha):
        if not fecha:
            return None

        if timezone.is_aware(fecha):
            return timezone.localtime(fecha)

        return fecha

    inicio = fecha_local(sesion.fecha_inicio)
    fin = fecha_local(sesion.fecha_fin)

    # Identificacion de la sesion.
    nombre_area = bodega.nombre if bodega else base.nombre

    nombre_bodega = (
        f"{bodega.nombre} ({bodega.sigla})"
        if bodega
        else base.nombre
    )

    hoja["B6"] = inicio.strftime("%d/%m/%Y") if inicio else ""
    hoja["D6"] = inicio.strftime("%H:%M") if inicio else ""
    hoja["G6"] = nombre_area
    hoja["B7"] = nombre_bodega
    hoja["D7"] = fin.strftime("%H:%M") if fin else ""
    hoja["G7"] = sesion.nombre

    # Responsables reales de los conteos de esta sesion.
    conteos_responsables = (
        ConteoDetalle.objects
        .filter(
            sesion=sesion,
            base_producto__subbase=subbase,
        )
        .select_related("usuario")
        .order_by("-fecha_conteo", "-id")
    )

    responsables = []
    usuarios_incluidos = set()

    for conteo in conteos_responsables:
        if conteo.usuario_id in usuarios_incluidos:
            continue

        usuarios_incluidos.add(conteo.usuario_id)
        usuario = conteo.usuario

        obtener_nombre = getattr(usuario, "get_full_name", None)
        nombre_usuario = (
            obtener_nombre().strip()
            if callable(obtener_nombre)
            else ""
        )

        if not nombre_usuario:
            nombre_usuario = (
                getattr(usuario, "username", "")
                or str(usuario)
            )

        responsables.append(nombre_usuario)

    hoja["B8"] = (
        " / ".join(responsables)
        if responsables
        else "No registrado"
    )

    # La plantilla dispone originalmente de 12 filas de productos:
    # 11 a 22. Las filas adicionales se insertan antes de los totales.
    capacidad_original = 12
    filas_extra = max(0, len(conteos) - capacidad_original)

    if filas_extra:
        # Guardar las combinaciones que deben desplazarse.
        combinaciones = []

        for rango in list(hoja.merged_cells.ranges):
            min_col, min_row, max_col, max_row = (
                range_boundaries(str(rango))
            )

            if min_row >= 23:
                combinaciones.append(
                    (min_col, min_row, max_col, max_row)
                )
                hoja.unmerge_cells(str(rango))

        # Guardar dimensiones de filas desde los totales en adelante.
        dimensiones = {
            indice: copy(dimension)
            for indice, dimension in hoja.row_dimensions.items()
            if indice >= 23
        }

        hoja.insert_rows(23, filas_extra)

        # Reubicar alturas y dimensiones originales.
        for indice in list(hoja.row_dimensions):
            if indice >= 23:
                del hoja.row_dimensions[indice]

        for indice, dimension in dimensiones.items():
            nuevo_indice = indice + filas_extra
            dimension.index = nuevo_indice
            hoja.row_dimensions[nuevo_indice] = dimension

        # Dar a las filas nuevas el formato de una fila de detalle.
        for fila in range(23, 23 + filas_extra):
            for columna in range(1, 10):
                origen = hoja.cell(22, columna)
                destino = hoja.cell(fila, columna)

                if origen.has_style:
                    destino._style = copy(origen._style)

                if origen.number_format:
                    destino.number_format = origen.number_format

            altura = hoja.row_dimensions[22].height
            if altura is not None:
                hoja.row_dimensions[fila].height = altura

        # Restaurar las combinaciones desplazadas.
        for min_col, min_row, max_col, max_row in combinaciones:
            hoja.merge_cells(
                start_row=min_row + filas_extra,
                start_column=min_col,
                end_row=max_row + filas_extra,
                end_column=max_col,
            )

    fila_inicio = 11
    fila_totales = 23 + filas_extra

    # Eliminar las formulas defectuosas de la plantilla en el area
    # de detalle y dejar vacias las filas que no se utilicen.
    ultima_fila_detalle = max(22, 10 + len(conteos))

    for fila in range(fila_inicio, ultima_fila_detalle + 1):
        for columna in range(1, 10):
            hoja.cell(fila, columna).value = None

    # Calcular diferencias y valores directamente.
    # Los faltantes tienen valor negativo y los sobrantes positivo.
    total_faltantes_unidades = 0
    total_faltantes_valor = 0
    total_sobrantes_unidades = 0
    total_sobrantes_valor = 0

    for fila, conteo in enumerate(conteos, start=fila_inicio):
        producto = conteo.base_producto

        existencias = producto.stock_teorico or 0
        fisico = conteo.cantidad or 0
        costo = producto.precio_articulo or 0

        faltantes = max(existencias - fisico, 0)
        valor_faltantes = -(faltantes * costo)

        sobrantes = max(fisico - existencias, 0)
        valor_sobrantes = sobrantes * costo

        valores = [
            producto.numero_articulo or "",
            producto.descripcion or "",
            existencias,
            fisico,
            costo,
            faltantes,
            valor_faltantes,
            sobrantes,
            valor_sobrantes,
        ]

        for columna, valor in enumerate(valores, start=1):
            hoja.cell(
                row=fila,
                column=columna,
                value=valor,
            )

        total_faltantes_unidades += faltantes
        total_faltantes_valor += valor_faltantes
        total_sobrantes_unidades += sobrantes
        total_sobrantes_valor += valor_sobrantes

    # Guardar totales como valores num?ricos, no como f?rmulas.
    hoja.cell(fila_totales, 6, total_faltantes_unidades)
    hoja.cell(fila_totales, 7, total_faltantes_valor)
    hoja.cell(fila_totales, 8, total_sobrantes_unidades)
    hoja.cell(fila_totales, 9, total_sobrantes_valor)

    # Mantener la identificacion de la fila de totales.
    hoja.cell(fila_totales, 2, "TOTAL DIFERENCIAS")

    # Area de impresion: incluye observaciones y firmas.
    hoja.print_area = f"A1:I{36 + filas_extra}"

    buffer = BytesIO()
    wb.save(buffer)
    wb.close()

    return buffer.getvalue()
