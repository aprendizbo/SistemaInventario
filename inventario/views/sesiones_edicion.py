from django.shortcuts import get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.db import transaction

from ..models import SesionInventario, BaseInventario, SubBaseInventario
from .soporte_productos import subbase_pertenece_al_usuario
from .sesiones_soporte import subbase_permite_escritura, registrar_auditoria

@login_required
@require_POST
def modificar_nombre_sesion(request, sesion_id):
    sesion_inicial = get_object_or_404(SesionInventario.objects.select_related('subbase', 'subbase__base_principal'), id=sesion_id)
    if not subbase_pertenece_al_usuario(sesion_inicial.subbase, request.user):
        messages.error(request, 'No tienes permiso para modificar esta sesión.')
        return redirect('inventario:panel_sesiones')
    nuevo_nombre = request.POST.get('nombre_sesion', '').strip()
    if not nuevo_nombre:
        messages.error(request, 'El nombre de la sesión no puede estar vacío.')
        return redirect('inventario:panel_sesiones')
    if len(nuevo_nombre) > 150:
        messages.error(request, 'El nombre no puede superar los 150 caracteres.')
        return redirect('inventario:panel_sesiones')
    try:
        with transaction.atomic():
            BaseInventario.objects.select_for_update().get(id=sesion_inicial.subbase.base_principal_id)
            subbase = SubBaseInventario.objects.select_for_update().select_related('base_principal').get(id=sesion_inicial.subbase_id)
            sesion = SesionInventario.objects.select_for_update().get(id=sesion_id, subbase=subbase)
            if not subbase_pertenece_al_usuario(subbase, request.user):
                messages.error(request, 'No tienes permiso para modificar esta sesión.')
                return redirect('inventario:panel_sesiones')
            if sesion.estado != 'ABIERTA':
                messages.error(request, 'No se puede modificar el nombre de una sesión cerrada.')
                return redirect('inventario:panel_sesiones')
            if not subbase_permite_escritura(subbase):
                messages.error(request, 'No se puede modificar la sesión porque su sub-base no está disponible.')
                return redirect('inventario:panel_sesiones')
            nombre_anterior = sesion.nombre
            sesion.nombre = nuevo_nombre
            sesion.save(update_fields=['nombre'])
            registrar_auditoria(request, sesion, 'MODIFICAR', f'Cambio de nombre de sesión de "{nombre_anterior}" a "{nuevo_nombre}".')
        messages.success(request, f'Nombre de la sesión actualizado a "{nuevo_nombre}".')
    except Exception:
        messages.error(request, 'No fue posible modificar el nombre de la sesión.')
    return redirect('inventario:panel_sesiones')
