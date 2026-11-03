import csv
import logging
from io import BytesIO
from decimal import Decimal
from collections import defaultdict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.timezone import localtime
from django.views.decorators.http import require_POST

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.utils import get_column_letter

from ..models import (
    BaseInventario,
    BaseProducto,
    SesionInventario,
    Producto,
    ConteoDetalle,
    HistorialProducto,
    HistorialProductoUbicacion,
    StockUbicacion,
    LogAuditoria,
    MovimientoInventario,
)
from .bases import get_client_ip

logger = logging.getLogger(__name__)


# ============================================================
# EXPORTAR CONTEO DE UNA SESIÓN
# ============================================================

@login_required
def exportar_conteo_csv(request, sesion_id):

    # Solo Administrador / TI puede exportar conteos CSV.
    if not request.user.is_staff:
        messages.error(
            request,
            "No tiene permisos para exportar conteos. "
            "Esta función está disponible únicamente para Administrador / TI."
        )
        return redirect('inventario:bases_productos')

    sesion = get_object_or_404(
        SesionInventario.objects.select_related('base', 'creado_por'),
        id=sesion_id
    )

    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = (
        f'attachment; filename="sesion_{sesion.id}_conteo.csv"'
    )

    writer = csv.writer(response, delimiter=';')

    writer.writerow([
        'ID Sesion',
        'Nombre Sesion',
        'Base',
        'Estado Sesion',
        'Usuario',
        'Codigo de Barras',
        'Descripcion',
        'Stock Sistema',
        'Cantidad Contada',
        'Diferencia',
        'Fecha Conteo'
    ])

    conteos = (
        ConteoDetalle.objects
        .filter(sesion=sesion)
        .select_related('producto', 'usuario')
        .order_by('producto__descripcion')
    )

    productos_base = {}

    if sesion.base_id:
        productos_base = {
            bp.producto_id: bp
            for bp in BaseProducto.objects.filter(
                base_id=sesion.base_id
            )
        }

    for item in conteos:
        base_producto = productos_base.get(item.producto_id)

        if base_producto is None:
            stock_sistema = ''
            codigo_barras = item.producto.codigo_barras
            descripcion = item.producto.descripcion
            diferencia = ''
        else:
            stock_sistema = base_producto.stock_teorico
            codigo_barras = base_producto.codigo_barras
            descripcion = base_producto.descripcion
            diferencia = (
                item.cantidad - base_producto.stock_teorico
            )

        writer.writerow([
            sesion.id,
            sesion.nombre,
            sesion.base.nombre if sesion.base else '',
            sesion.get_estado_display(),
            item.usuario.username,
            codigo_barras,
            descripcion,
            stock_sistema,
            item.cantidad,
            diferencia,
            item.fecha_conteo.strftime('%Y-%m-%d %H:%M:%S')
        ])

    LogAuditoria.objects.create(
        usuario=request.user,
        accion='EXPORTAR',
        modelo='ConteoDetalle',
        objeto_id=str(sesion.id),
        descripcion=(
            f'Exportacion CSV del conteo de la sesion '
            f'"{sesion.nombre}".'
        ),
        ip_direccion=get_client_ip(request)
    )

    return response


# ============================================================
# EXPORTACIÓN EXCEL COMPLETA DE UNA BASE
# ============================================================

def aplicar_estilo_hoja(hoja):
    """Aplica formato profesional, filtros y encabezados."""
    color_encabezado = "1F4E78"
    color_texto = "FFFFFF"
    color_borde = "D9E2F3"

    borde = Border(
        bottom=Side(style="thin", color=color_borde)
    )

    for celda in hoja[1]:
        celda.fill = PatternFill(
            fill_type="solid",
            fgColor=color_encabezado
        )
        celda.font = Font(
            bold=True,
            color=color_texto,
            size=10
        )
        celda.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True
        )
        celda.border = borde

    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = hoja.dimensions
    hoja.row_dimensions[1].height = 32

# ============================================================
# SELECCIONAR BASE PARA EXPORTAR
# ============================================================
@login_required
def seleccionar_base_exportar(request):

    if not request.user.is_staff:
        messages.error(
            request,
            "No tiene permisos para exportar inventarios. "
            "Esta función está disponible únicamente para Administrador / TI."
        )
        return redirect('inventario:bases_productos')

    bases = (
        BaseInventario.objects
        .select_related('creado_por', 'cerrado_por')
        .order_by('-fecha_creacion', '-id')
    )
    return render(
        request,
        'inventario/seleccionar_base_exportar.html',
        {
            'bases': bases,
        }
    )


@login_required
def exportar_base_excel(request, base_id):
    """Genera el Excel completo de una base: resumen y movimientos."""

    if not request.user.is_staff:
        messages.error(
            request,
            "No tiene permisos para descargar inventarios. "
            "Esta función está disponible únicamente para Administrador / TI."
        )
        return redirect('inventario:bases_productos')

    base = get_object_or_404(
        BaseInventario.objects.select_related('creado_por', 'conciliado_por'),
        id=base_id
    )

    try:
        wb = Workbook()

        # =====================================================
        # HOJA 1: RESUMEN DE INVENTARIO
        # =====================================================
        hoja = wb.active
        hoja.title = "Resumen de Inventario"

        # CAMBIO 1: Las 20 columnas solicitadas
        encabezados = [
            "Base",
            "fecha_inicio",
            "codigo_barras",
            "numero_articulo",
            "descripcion",
            "stock_teorico",
            "precio_articulo",
            "ubicacion",
            "s1_conteo",
            "s1_diferencia",
            "s2_conteo",
            "s2_diferencia",
            "s3_conteo",
            "s3_diferencia",
            "consensuado",
            "diferencia del sistema",
            "estado",
            "usuario",
            "usuario_conciliacion",
            "fecha_fin",
        ]
        hoja.append(encabezados)

        # 1. Recuperar productos de la base
        if base.estado == 'CERRADA':
            productos = HistorialProducto.objects.filter(base=base).order_by('descripcion')
        else:
            productos = BaseProducto.objects.filter(base=base).select_related('producto').order_by('descripcion')

        ids_productos = [p.producto_id for p in productos if hasattr(p, 'producto_id')]

        # 2. Recuperar sesiones de conteo
        sesiones = list(SesionInventario.objects.filter(base=base).order_by('fecha_inicio', 'id'))

        # 3. Recuperar conteos por producto y sesión
        conteos_db = (
            ConteoDetalle.objects
            .filter(sesion__in=sesiones, producto_id__in=ids_productos)
            .values('producto_id', 'sesion_id')
            .annotate(total=Sum('cantidad'))
        )

        matriz = defaultdict(dict)
        for c in conteos_db:
            matriz[c['producto_id']][c['sesion_id']] = c['total']

        # 4. Llenar filas de resumen
        for p in productos:
            fila = [
                base.nombre,
                localtime(base.fecha_creacion).strftime("%Y-%m-%d %H:%M") if base.fecha_creacion else "",
                p.codigo_barras,
                getattr(p, 'numero_articulo', '') or (p.producto.numero_articulo if hasattr(p, 'producto') and p.producto else ''),
                p.descripcion,
                p.stock_teorico,
                getattr(p, 'precio_articulo', 0) or (p.producto.precio_articulo if hasattr(p, 'producto') and p.producto else 0),
                f"{p.rack}-{p.espacio}-{p.nivel}" if p.rack else "",
            ]

            # Cantidades de las 3 sesiones
            cantidades_validas = []
            for s in sesiones:
                cant = matriz[p.producto_id if hasattr(p, 'producto_id') else p.producto.id].get(s.id)
                dif = cant - p.stock_teorico if cant is not None else None

                fila.extend([cant if cant is not None else "", dif if dif is not None else ""])
                if cant is not None:
                    cantidades_validas.append(cant)

            # Rellenar sesiones faltantes si hay menos de 3
            for _ in range(3 - len(sesiones)):
                fila.extend(["", ""])

            # Calcular consenso
            frecuencias = defaultdict(int)
            for c in cantidades_validas:
                frecuencias[c] += 1

            consenso = None
            max_frec = 0
            for cant, frec in frecuencias.items():
                if frec >= 2 and frec > max_frec:
                    max_frec = frec
                    consenso = cant

            dif_sistema = consenso - p.stock_teorico if consenso is not None else None

            # Estado de conciliación para la hoja (CONSENSO, SIN_CONTEO, etc.)
            if consenso is not None:
                estado_conciliacion = 'CONSENSO'
            elif not cantidades_validas:
                estado_conciliacion = 'SIN_CONTEO'
            elif len(cantidades_validas) == 1:
                estado_conciliacion = 'UN_SOLO_CONTEO'
            else:
                estado_conciliacion = 'DIFERENCIA'

            fila.extend([consenso if consenso is not None else "", dif_sistema if dif_sistema is not None else ""])

            # CAMBIO 2: Añadir los datos de cierre y usuarios en el formato correcto
            fila.extend([
                estado_conciliacion,
                base.creado_por.get_username() if base.creado_por else '',
                base.conciliado_por.get_username() if base.conciliado_por else '',
                localtime(base.fecha_cierre).strftime("%d/%m/%Y %I:%M %p") if base.fecha_cierre else ''
            ])

            hoja.append(fila)

        aplicar_estilo_hoja(hoja)

        # Ajustar anchos (hasta 20 columnas)
        anchos_resumen = {
            'A': 25, 'B': 18, 'C': 15, 'D': 15, 'E': 45, 'F': 12, 'G': 15, 'H': 15,
            'I': 10, 'J': 12, 'K': 10, 'L': 12, 'M': 10, 'N': 12, 'O': 12, 'P': 20,
            'Q': 15, 'R': 20, 'S': 20, 'T': 20
        }
        for col_letra, ancho in anchos_resumen.items():
            hoja.column_dimensions[col_letra].width = ancho

        # =====================================================
        # HOJA 2: MOVIMIENTOS
        # =====================================================
        if ids_productos:
            hoja2 = wb.create_sheet(title="Movimientos")

            encabezados2 = [
                "Código de Barras",
                "Descripción",
                "Tipo",
                "Cantidad",
                "Fecha",
                "Usuario",
                "Origen",
                "Destino"
            ]
            hoja2.append(encabezados2)

            # Ajuste de variables y orden por campos correctos en MovimientoInventario
            registros_movimiento = (
                MovimientoInventario.objects
                .filter(base=base)
                .select_related(
                    'producto',
                    'usuario',
                    'ubicacion',
                    'ubicacion_origen',
                    'ubicacion_destino'
                )
                .order_by('-fecha', '-id')
            )

            for m in registros_movimiento:

                # CAMBIO 3: Manejar el caso usando el campo "nombre" para las ubicaciones
                origen = (
                    m.ubicacion_origen.nombre
                    if m.ubicacion_origen else "N/A"
                )
                destino = (
                    m.ubicacion_destino.nombre
                    if m.ubicacion_destino else "N/A"
                )

                # Si el movimiento es de tipo TRANSFERENCIA pero las ubicaciones son nulas
                if m.tipo == 'TRANSFERENCIA' and origen == "N/A" and destino == "N/A":
                   destino = m.producto.codigo_barras

                fecha = m.fecha
                if fecha and timezone.is_aware(fecha):
                    fecha = localtime(fecha)

                hoja2.append([
                    m.producto.codigo_barras if m.producto else "",
                    m.producto.descripcion if m.producto else "",
                    m.get_tipo_display() if hasattr(m, 'get_tipo_display') else m.tipo,
                    m.cantidad,
                    fecha.strftime("%Y-%m-%d %H:%M") if fecha else "",
                    m.usuario.username if m.usuario else "",
                    origen,
                    destino
                ])

            aplicar_estilo_hoja(hoja2)

            anchos_mov = {
                'A': 20, 'B': 45, 'C': 15, 'D': 10, 'E': 18, 'F': 15, 'G': 15, 'H': 15
            }
            for col_letra, ancho in anchos_mov.items():
                hoja2.column_dimensions[col_letra].width = ancho

        # Preparar respuesta HTTP
        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        nombre_archivo = f'Base_Inventario_{base.id}_{timezone.now().strftime("%Y%m%d")}.xlsx'
        response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'

        LogAuditoria.objects.create(
            usuario=request.user,
            accion='EXPORTAR',
            modelo='BaseInventario',
            objeto_id=str(base.id),
            descripcion=f'Exportación completa (resumen y movimientos) de la base "{base.nombre}".',
            ip_direccion=get_client_ip(request)
        )
        logger.info(f"Usuario {request.user.username} exportó la base {base.id}.")
        return response

    except Exception as e:
        logger.error(f"Error exportando la base {base.id}: {str(e)}", exc_info=True)
        messages.error(request, f"Ocurrió un error al generar el archivo Excel: {str(e)}")
        return redirect('inventario:seleccionar_base_exportar')

# ============================================================
# CONSTRUIR DATOS DE CONCILIACIÓN
# ============================================================

def construir_conciliacion_base(base):

    sesiones = list(
        SesionInventario.objects
        .filter(base=base)
        .select_related('creado_por')
        .order_by('fecha_inicio', 'id')
    )

    # Agrupar cantidades por producto y sesión.
    conteos_db = (
        ConteoDetalle.objects
        .filter(sesion__base=base)
        .values('producto_id', 'sesion_id')
        .annotate(total=Sum('cantidad'))
    )

    matriz = defaultdict(dict)

    for conteo in conteos_db:
        matriz[conteo['producto_id']][conteo['sesion_id']] = (
            conteo['total'] or 0
        )

    # La fotografía de BaseProducto es la fuente
    # del stock teórico de esta base.
    productos_base = (
        BaseProducto.objects
        .filter(base=base)
        .select_related('producto')
        .order_by('descripcion', 'codigo_barras')
    )

    resultados = []

    for base_producto in productos_base:

        conteos_producto = matriz.get(
            base_producto.producto_id,
            {}
        )

        sesiones_info = []
        cantidades_validas = []

        for sesion in sesiones:

            cantidad = conteos_producto.get(sesion.id)

            diferencia = (
                cantidad - base_producto.stock_teorico
                if cantidad is not None
                else None
            )

            sesiones_info.append({
                'sesion': sesion,
                'cantidad': cantidad,
                'diferencia': diferencia,
            })

            if cantidad is not None:
                cantidades_validas.append(cantidad)

        # Buscar consenso: al menos dos sesiones
        # deben coincidir en la cantidad contada.
        frecuencias = defaultdict(int)

        for cantidad in cantidades_validas:
            frecuencias[cantidad] += 1

        conteo_consensuado = None
        max_frecuencia = 0

        for cantidad, frecuencia in frecuencias.items():

            if frecuencia >= 2 and frecuencia > max_frecuencia:
                max_frecuencia = frecuencia
                conteo_consensuado = cantidad

        if conteo_consensuado is not None:
            estado = 'CONSENSO'

        elif not cantidades_validas:
            estado = 'SIN_CONTEO'

        elif len(cantidades_validas) == 1:
            estado = 'UN_SOLO_CONTEO'

        else:
            estado = 'DIFERENCIA'

        diferencia_sistema = (
            conteo_consensuado - base_producto.stock_teorico
            if conteo_consensuado is not None
            else None
        )

        resultados.append({
            'producto': base_producto,
            'stock_sistema': base_producto.stock_teorico,
            'sesiones': sesiones_info,
            'conteo_consensuado': conteo_consensuado,
            'diferencia_sistema': diferencia_sistema,
            'estado': estado,
        })

    return sesiones, resultados


# ============================================================
# VER TABLA DE CONCILIACIÓN DE UNA BASE
# ============================================================

@login_required
def conciliacion_base(request, base_id):

    base = get_object_or_404(
        BaseInventario,
        id=base_id
    )

    sesiones, resultados = construir_conciliacion_base(base)

    if not sesiones:
        messages.warning(
            request,
            f'La base "{base.nombre}" aún no tiene sesiones de inventario.'
        )

    return render(
        request,
        'inventario/conciliacion_base.html',
        {
            'base': base,
            'sesiones': sesiones,
            'resultados': resultados,
        }
    )


# ============================================================
# APLICAR CONCILIACIÓN FINAL
# ============================================================

@login_required
@require_POST
def aplicar_conciliacion_base(request, base_id):

    # Comprobar que la base exista.
    get_object_or_404(
        BaseInventario,
        id=base_id
    )

    try:

        with transaction.atomic():

            # ----------------------------------------------------
            # 1. BLOQUEAR LA BASE
            # ----------------------------------------------------
            # Evita que dos solicitudes concilien simultáneamente
            # la misma base.
            # ----------------------------------------------------

            base = (
                BaseInventario.objects
                .select_for_update()
                .get(id=base_id)
            )

            # CAMBIO 1: Impedir conciliar una base que ya tiene fecha de cierre
            if (
                base.estado != 'ACTIVA'
                or base.conciliacion_aplicada
                or base.fecha_cierre is not None
            ):
                messages.error(
                    request,
                    'La base no está activa, ya fue conciliada o ya tiene fecha de cierre.'
                )

                return redirect(
                    'inventario:conciliacion_base',
                    base_id=base.id
                )

            # ----------------------------------------------------
            # 2. BLOQUEAR Y VALIDAR LAS SESIONES
            # ----------------------------------------------------

            sesiones_bloqueadas = list(
                SesionInventario.objects
                .select_for_update()
                .filter(base=base)
                .order_by('id')
            )

            if (
                len(sesiones_bloqueadas) != 3
                or any(
                    sesion.estado != 'CERRADA'
                    for sesion in sesiones_bloqueadas
                )
            ):
                messages.error(
                    request,
                    'No se puede conciliar: deben existir exactamente '
                    '3 sesiones y todas deben estar cerradas.'
                )

                return redirect(
                    'inventario:conciliacion_base',
                    base_id=base.id
                )

            # ----------------------------------------------------
            # 3. EVITAR DUPLICAR EL HISTORIAL
            # ----------------------------------------------------

            if (
                HistorialProducto.objects.filter(base=base).exists()
                or HistorialProductoUbicacion.objects.filter(base=base).exists()
            ):

                messages.error(
                    request,
                    'No se puede conciliar: esta base ya tiene '
                    'registros históricos. Revise el historial '
                    'antes de continuar.'
                )

                return redirect(
                    'inventario:conciliacion_base',
                    base_id=base.id
                )

            # ----------------------------------------------------
            # 4. CONSTRUIR NUEVAMENTE LA CONCILIACIÓN
            # ----------------------------------------------------
            # Se calcula dentro de la transacción para trabajar
            # con la base bloqueada y sus sesiones validadas.
            # ----------------------------------------------------

            sesiones, resultados = construir_conciliacion_base(base)

            if not resultados:

                messages.error(
                    request,
                    'No se puede conciliar una base sin productos '
                    'importados.'
                )

                return redirect(
                    'inventario:conciliacion_base',
                    base_id=base.id
                )

            if any(
                item['conteo_consensuado'] is None
                for item in resultados
            ):

                messages.error(
                    request,
                    'Todos los productos de la base deben alcanzar '
                    'consenso para poder aplicar la conciliación.'
                )

                return redirect(
                    'inventario:conciliacion_base',
                    base_id=base.id
                )

            # ----------------------------------------------------
            # 5. GUARDAR EL HISTORIAL DE CADA PRODUCTO
            # ----------------------------------------------------
            # La identidad se establece mediante el producto
            # original, no solamente mediante el código de barras.
            # ----------------------------------------------------

            for item in resultados:

                base_producto = item['producto']
                producto_original = base_producto.producto

                cantidad = item['conteo_consensuado']
                diferencia = item['diferencia_sistema']

                HistorialProducto.objects.create(
                    base=base,
                    producto=producto_original,
                    codigo_barras=base_producto.codigo_barras,
                    descripcion=base_producto.descripcion,
                    stock_teorico=base_producto.stock_teorico,
                    rack=base_producto.rack or '',
                    espacio=base_producto.espacio or '',
                    nivel=base_producto.nivel or '',
                    cantidad_contada=cantidad,
                    diferencia=diferencia,
                )

            # ----------------------------------------------------
            # 6. GUARDAR HISTORIAL DE UBICACIONES
            # ----------------------------------------------------
            # Se conserva la distribución existente al momento
            # de conciliar la base.
            # No se modifica el stock operativo global.
            # ----------------------------------------------------
            ids_productos_base = list(
                BaseProducto.objects
                .filter(base=base)
                .values_list('producto_id', flat=True)
            )

            stocks_ubicaciones = (
                StockUbicacion.objects
                .filter(
                    producto_id__in=ids_productos_base
                )
                .select_related('producto', 'ubicacion')
                .order_by('producto_id', 'ubicacion_id')
            )

            historial_ubicaciones = [
                HistorialProductoUbicacion(
                    base=base,
                    producto=stock.producto,
                    ubicacion=stock.ubicacion,
                    cantidad=stock.cantidad
                )
                for stock in stocks_ubicaciones
            ]

            if historial_ubicaciones:
                HistorialProductoUbicacion.objects.bulk_create(historial_ubicaciones, batch_size=500)

            # ----------------------------------------------------
            # 6. IDENTIFICAR PRODUCTOS DE ESTA BASE
            # ----------------------------------------------------

            ids_productos_base = (
                BaseProducto.objects
                .filter(base=base)
                .values_list('producto_id', flat=True)
            )

            # ----------------------------------------------------
            # 7. IDENTIFICAR PRODUCTOS QUE SIGUEN EN OTRAS
            #    BASES ACTIVAS
            # ----------------------------------------------------

            # CAMBIO 2: Proteger la identificación de productos asociados a otras bases verdaderamente activas
            ids_productos_en_otras_bases_activas = (
                BaseProducto.objects
                .filter(
                    producto_id__in=ids_productos_base,
                    base__estado='ACTIVA',
                    base__conciliacion_aplicada=False,
                    base__fecha_cierre__isnull=True
                )
                .exclude(
                    base_id=base.id
                )
                .values_list('producto_id', flat=True)
            )

            # ----------------------------------------------------
            # 8. ARCHIVAR SOLO LOS PRODUCTOS QUE CORRESPONDEN
            # ----------------------------------------------------
            # No se archivan productos que todavía estén asociados
            # a otra base activa.
            # ----------------------------------------------------

            productos_archivados = (
                Producto.objects
                .filter(
                    id__in=ids_productos_base,
                    estado='ACTIVO'
                )
                .exclude(
                    id__in=ids_productos_en_otras_bases_activas
                )
                .update(
                    estado='ARCHIVADO'
                )
            )

            # ----------------------------------------------------
            # 9. CERRAR Y MARCAR LA BASE COMO CONCILIADA
            # ----------------------------------------------------

            ahora = timezone.now()

            base.conciliacion_aplicada = True
            base.fecha_conciliacion = ahora
            base.conciliado_por = request.user

            base.estado = 'CERRADA'
            base.fecha_cierre = ahora
            base.cerrado_por = request.user

            base.save(
                update_fields=[
                    'conciliacion_aplicada',
                    'fecha_conciliacion',
                    'conciliado_por',
                    'estado',
                    'fecha_cierre',
                    'cerrado_por',
                ]
            )

            # ----------------------------------------------------
            # 10. REGISTRAR AUDITORÍA
            # ----------------------------------------------------

            LogAuditoria.objects.create(
                usuario=request.user,
                accion='AJUSTE',
                modelo='BaseInventario',
                objeto_id=str(base.id),

                descripcion=(
                    f'Conciliación registrada para la base '
                    f'"{base.nombre}". '
                    f'Productos conciliados: {len(resultados)}. '
                    f'Productos archivados: {productos_archivados}. '
                    'No se modificó el stock global del catálogo.'
                ),

                ip_direccion=get_client_ip(request)
            )

        # --------------------------------------------------------
        # 11. MENSAJE DE CONFIRMACIÓN
        # --------------------------------------------------------

        messages.success(
            request,
            (
                f'Conciliación de "{base.nombre}" registrada '
                f'correctamente. {len(resultados)} productos '
                f'procesados y {productos_archivados} archivados. '
                'El historial se conservó y no se modificó '
                'el stock global.'
            )
        )

    except Exception as e:

        messages.error(
            request,
            f'Error al aplicar la conciliación: {str(e)}'
        )

    return redirect('inventario:bases_productos')