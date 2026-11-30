from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render, redirect
from django.contrib import messages

from ..models import LogAuditoria


@login_required
def historial_auditoria(request):
    if not request.user.is_staff:
        messages.error(request, "Acceso denegado.")
        return redirect('inventario:panel_sesiones')

    query = request.GET.get('q', '').strip()
    accion_filter = request.GET.get('accion', '').strip()

    logs = (
        LogAuditoria.objects
        .select_related('usuario')
        .all()
        .order_by('-fecha_hora')
    )

    if query:
        logs = logs.filter(
            Q(usuario__username__icontains=query)
            | Q(descripcion__icontains=query)
            | Q(modelo__icontains=query)
            | Q(objeto_id__icontains=query)
            | Q(ip_direccion__icontains=query)
        )

    if accion_filter:
        logs = logs.filter(accion=accion_filter)

    total_logs = LogAuditoria.objects.count()
    total_crear = LogAuditoria.objects.filter(accion='CREAR').count()
    total_modificar = LogAuditoria.objects.filter(accion='MODIFICAR').count()
    total_exportar = LogAuditoria.objects.filter(accion='EXPORTAR').count()

    paginator = Paginator(logs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'inventario/historial_auditoria.html',
        {
            'page_obj': page_obj,
            'query': query,
            'accion_filter': accion_filter,
            'acciones_disponibles': LogAuditoria.ACCIONES,
            'logs': page_obj,
            'total_logs': total_logs,
            'total_crear': total_crear,
            'total_modificar': total_modificar,
            'total_exportar': total_exportar,
        }
    )
