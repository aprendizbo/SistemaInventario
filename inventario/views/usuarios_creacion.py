from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages

from ..models import LogAuditoria
from .bases import get_client_ip


@login_required
def crear_usuario(request):
    if not request.user.is_staff:
        messages.error(request, "No tiene privilegios para realizar esta acción.")
        return redirect('inventario:panel_sesiones')

    if request.method == 'POST':
        username = request.POST.get('username')
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        password = request.POST.get('password')
        is_admin = request.POST.get('is_staff') == 'on'

        if not username or not password:
            messages.error(request, "El nombre de usuario y la contraseña son obligatorios.")
            return render(request, 'inventario/crear_usuario.html')

        if User.objects.filter(username=username).exists():
            messages.error(request, f"El nombre de usuario '{username}' ya está registrado.")
            return render(request, 'inventario/crear_usuario.html')

        nuevo_usuario = User.objects.create(
            username=username,
            first_name=first_name,
            last_name=last_name,
            is_staff=is_admin,
            is_superuser=False,
            is_active=True,
        )
        nuevo_usuario.set_password(password)
        nuevo_usuario.save()

        LogAuditoria.objects.create(
            usuario=request.user,
            accion='CREAR',
            modelo='User',
            objeto_id=str(nuevo_usuario.id),
            descripcion=f"Registro de nuevo usuario de sistema: {nuevo_usuario.username} (Admin: {is_admin})",
            ip_direccion=get_client_ip(request)
        )

        messages.success(request, f"Éxito! El usuario '{username}' ha sido registrado en el sistema.")
        return redirect('inventario:lista_usuarios')

    return render(request, 'inventario/crear_usuario.html')
