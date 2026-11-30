from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages

from ..models import LogAuditoria
from .bases import get_client_ip


@login_required
def cambiar_password_usuario(request, user_id):
    if not request.user.is_staff:
        messages.error(request, "Acceso denegado.")
        return redirect('inventario:panel_sesiones')

    usuario_afectado = get_object_or_404(User, id=user_id)

    if request.method == 'POST':
        nueva_pass = request.POST.get('password')
        if not nueva_pass:
            messages.error(request, "La contraseña no puede estar vac?a.")
        else:
            usuario_afectado.set_password(nueva_pass)
            usuario_afectado.save()

            LogAuditoria.objects.create(
                usuario=request.user,
                accion='MODIFICAR',
                modelo='User',
                objeto_id=str(usuario_afectado.id),
                descripcion=f"Restablecimiento de contraseña para el usuario: {usuario_afectado.username}",
                ip_direccion=get_client_ip(request)
            )

            messages.success(
                request,
                f"Contraseña restablecida con éxito para '{usuario_afectado.username}'."
            )
            return redirect('inventario:lista_usuarios')

    return render(
        request,
        'inventario/cambiar_password_usuario.html',
        {'usuario_afectado': usuario_afectado}
    )
