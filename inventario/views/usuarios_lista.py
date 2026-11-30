from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages


@login_required
def lista_usuarios(request):
    if not request.user.is_staff:
        messages.error(
            request,
            "No tiene privilegios de administrador para acceder a este módulo."
        )
        return redirect('inventario:panel_sesiones')

    usuarios = User.objects.all().order_by('-is_staff', 'username')
    return render(request, 'inventario/lista_usuarios.html', {'usuarios': usuarios})
