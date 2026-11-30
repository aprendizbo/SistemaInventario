from django.shortcuts import redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages

@login_required
@require_POST
def eliminar_sesion(request, sesion_id):
    messages.error(request, 'La eliminación de sesiones está deshabilitada. Los registros históricos de inventario deben conservarse.')
    return redirect('inventario:panel_sesiones')
