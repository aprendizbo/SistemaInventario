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
from ..services.reportes.exportaciones import generar_excel_base, generar_excel_diario

logger = logging.getLogger(__name__)


# ============================================================
# EXPORTAR CONTEO DE UNA SESIÓN (CSV)
# ============================================================
# ============================================================
# EXPORTAR EXCEL DIARIO DE UNA SESI?N
# ============================================================
@login_required
def exportar_excel_diario(request, sesion_id):
    if not request.user.is_staff:
        messages.error(
            request,
            "No tiene permisos para exportar conteos. "
            "Esta funci?n est? disponible ?nicamente para Administrador / TI."
        )
        return redirect('inventario:bases_productos')

    sesion = get_object_or_404(
        SesionInventario.objects.select_related(
            'subbase__base_principal__bodega',
            'creado_por',
        ),
        id=sesion_id,
    )

    subbase = sesion.subbase
    base_principal = subbase.base_principal

    contenido_excel = generar_excel_diario(sesion)

    response = HttpResponse(
        contenido_excel,
        content_type=(
            'application/vnd.openxmlformats-officedocument.'
            'spreadsheetml.sheet'
        ),
    )
    response['Content-Disposition'] = (
        f'attachment; filename="excel_diario_sesion_{sesion.id}.xlsx"'
    )

    LogAuditoria.objects.create(
        usuario=request.user,
        base_principal=base_principal,
        subbase=subbase,
        accion='EXPORTAR',
        modelo='ConteoDetalle',
        objeto_id=str(sesion.id),
        descripcion=(
            f'Exportaci?n Excel diario de la sesi?n "{sesion.nombre}".'
        ),
        ip_direccion=get_client_ip(request),
    )

    return response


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
        fecha_cierre__isnull=False,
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