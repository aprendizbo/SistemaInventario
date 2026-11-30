import csv
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from ..models import (
    BaseInventario,
    SubBaseInventario,
    SesionInventario,
    ConteoDetalle,
    LogAuditoria,
)
from ..utils import bases_accesibles
from .bases import get_client_ip
from ..services.reportes.exportaciones import generar_excel_base

logger = logging.getLogger(__name__)


# ============================================================
# EXPORTAR CONTEO DE UNA SESIÓN (CSV)
# ============================================================
@login_required
def exportar_conteo_csv(request, sesion_id):
    if not request.user.is_staff:
        messages.error(
            request,
            "No tiene permisos para exportar conteos. "
            "Esta función está disponible únicamente para Administrador / TI."
        )
        return redirect('inventario:bases_productos')

    sesion = get_object_or_404(
        SesionInventario.objects.select_related(
            'subbase__base_principal',
            'creado_por',
        ),
        id=sesion_id,
    )

    subbase = sesion.subbase
    base_principal = subbase.base_principal

    response = HttpResponse(
        content_type='text/csv; charset=utf-8-sig'
    )
    response['Content-Disposition'] = (
        f'attachment; filename="sesion_{sesion.id}_conteo.csv"'
    )

    writer = csv.writer(response, delimiter=';')

    writer.writerow([
        'ID Sesion',
        'Nombre Sesion',
        'Base Principal',
        'Subbase',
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
        .select_related('base_producto', 'usuario')
        .order_by('base_producto__descripcion')
    )

    for item in conteos:
        base_producto = item.base_producto

        if base_producto:
            stock_sistema = base_producto.stock_teorico
            codigo_barras = base_producto.codigo_barras
            descripcion = base_producto.descripcion
            diferencia = item.cantidad - base_producto.stock_teorico
        else:
            stock_sistema = ''
            codigo_barras = ''
            descripcion = 'Producto no encontrado'
            diferencia = ''

        writer.writerow([
            sesion.id,
            sesion.nombre,
            base_principal.nombre if base_principal else '',
            subbase.nombre if subbase else '',
            sesion.get_estado_display(),
            item.usuario.username if item.usuario else '—',
            codigo_barras,
            descripcion,
            stock_sistema,
            item.cantidad,
            diferencia,
            item.fecha_conteo.strftime('%Y-%m-%d %H:%M:%S') if item.fecha_conteo else ''
        ])

    LogAuditoria.objects.create(
        usuario=request.user,
        base_principal=base_principal,
        subbase=subbase,
        accion='EXPORTAR',
        modelo='ConteoDetalle',
        objeto_id=str(sesion.id),
        descripcion=f'Exportación CSV del conteo de la sesión "{sesion.nombre}".',
        ip_direccion=get_client_ip(request)
    )

    return response


# ============================================================
# EXPORTACIÓN EXCEL COMPLETA DE UNA BASE PRINCIPAL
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

    bases = BaseInventario.objects.select_related(
        'creado_por',
        'cerrado_por',
    ).order_by('-fecha_creacion', '-id')
    return render(
        request,
        'inventario/seleccionar_base_exportar.html',
        {'bases': bases},
    )


@login_required
def exportar_base_excel(request, base_id):
    if not request.user.is_staff:
        messages.error(
            request,
            "No tiene permisos para descargar inventarios. "
            "Esta función está disponible únicamente para Administrador / TI."
        )
        return redirect('inventario:bases_productos')

    base = get_object_or_404(
        BaseInventario.objects.select_related('creado_por', 'cerrado_por'),
        id=base_id,
    )

    try:
        contenido = generar_excel_base(base)

        response = HttpResponse(
            contenido,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        nombre_archivo = (
            f'Inventario_Completo_Base_{base.id}_'
            f'{timezone.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
        )
        response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'

        LogAuditoria.objects.create(
            usuario=request.user,
            base_principal=base,
            accion='EXPORTAR',
            modelo='BaseInventario',
            objeto_id=str(base.id),
            descripcion=f'Exportación Excel completa de la base "{base.nombre}" y sus subbases.',
            ip_direccion=get_client_ip(request)
        )
        return response

    except Exception as e:
        logger.error(
            f"Error exportando la base {base.id}: {str(e)}",
            exc_info=True
        )
        messages.error(
            request,
            "Ocurrió un error inesperado al generar el archivo Excel. "
            "Consulte los registros del servidor."
        )
        return redirect('inventario:seleccionar_base_exportar')


# ============================================================
# EXPORTAR EXCEL DESDE EL HISTORIAL DE INVENTARIOS
# ============================================================
@login_required
def exportar_base_excel_historial(request, base_id):
    """
    Permite al propietario de la base o al administrador descargar
    el Excel consolidado de una base completamente cerrada.
    """
    base = get_object_or_404(
        bases_accesibles(request.user).select_related(
            'creado_por',
            'cerrado_por',
        ),
        pk=base_id,
    )

    subbases = SubBaseInventario.objects.filter(
        base_principal=base,
    )

    if base.estado != 'CERRADA' or base.fecha_cierre is None:
        messages.error(
            request,
            'La base principal todavía no está cerrada. '
            'No es posible descargar el informe definitivo.',
        )
        return redirect('inventario:historial_inventarios')

    if not subbases.exists():
        messages.error(
            request,
            'La base no tiene subbases registradas. '
            'No es posible generar el informe.',
        )
        return redirect('inventario:historial_inventarios')

    subbases_pendientes = subbases.exclude(
        estado='CERRADA',
        conciliacion_aplicada=True,
    ).exists()

    if subbases_pendientes:
        messages.error(
            request,
            'Aún existen subbases sin cerrar o sin conciliar. '
            'No es posible descargar el informe definitivo.',
        )
        return redirect('inventario:historial_inventarios')

    try:
        contenido = generar_excel_base(base)

        response = HttpResponse(
            contenido,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        nombre_archivo = (
            f'Inventario_Historial_Base_{base.id}_'
            f'{timezone.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
        )
        response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'

        LogAuditoria.objects.create(
            usuario=request.user,
            base_principal=base,
            accion='EXPORTAR',
            modelo='BaseInventario',
            objeto_id=str(base.id),
            descripcion=(
                f'Exportación Excel desde el historial de la base '
                f'"{base.nombre}" y sus subbases.'
            ),
            ip_direccion=get_client_ip(request),
        )
        return response

    except Exception as e:
        logger.error(
            f"Error exportando desde el historial la base {base.id}: {str(e)}",
            exc_info=True,
        )
        messages.error(
            request,
            'Ocurrió un error inesperado al generar el archivo Excel. '
            'Consulte los registros del servidor.',
        )
        return redirect('inventario:historial_inventarios')