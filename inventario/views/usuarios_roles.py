from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from ..models import LogAuditoria
from .bases import get_client_ip


@login_required
@require_POST
def cambiar_rol_usuario(request, user_id):
    nuevo_rol = request.POST.get('rol')

    if nuevo_rol not in ('admin', 'operario'):
        return JsonResponse({
            'status': 'error',
            'message': 'El rol seleccionado no es v\u00e1lido.'
        }, status=400)

    if user_id == request.user.id:
        return JsonResponse({
            'status': 'error',
            'message': 'No puedes cambiar tu propio rol.'
        }, status=400)

    convertir_admin = nuevo_rol == 'admin'

    with transaction.atomic():
        # Bloquea todos los administradores activos en un orden estable.
        administradores_activos = list(
            User.objects.select_for_update()
            .filter(is_staff=True, is_active=True)
            .order_by('pk')
        )

        # Revalida y bloquea al administrador que ejecuta la operaci?n.
        actor_actual = (
            User.objects.select_for_update()
            .filter(pk=request.user.pk)
            .first()
        )

        if (
            actor_actual is None
            or not actor_actual.is_active
            or not actor_actual.is_staff
        ):
            return JsonResponse(
                {'status': 'error', 'message': 'No autorizado.'},
                status=403
            )

        usuario = get_object_or_404(
            User.objects.select_for_update(),
            id=user_id
        )

        if usuario.is_superuser:
            return JsonResponse({
                'status': 'error',
                'message': (
                    'No se puede modificar un superusuario '
                    'desde esta operaci\u00f3n.'
                )
            }, status=400)

        if usuario.is_staff and usuario.is_active and not convertir_admin:
            if len(administradores_activos) <= 1:
                return JsonResponse({
                    'status': 'error',
                    'message': (
                        'No puedes retirar el rol al \u00faltimo '
                        'administrador activo.'
                    )
                }, status=400)

        usuario.is_staff = convertir_admin
        usuario.save(update_fields=['is_staff'])

        rol_texto = (
            'Administrador / TI'
            if convertir_admin
            else 'Operario'
        )

        LogAuditoria.objects.create(
            usuario=actor_actual,
            accion='MODIFICAR',
            modelo='User',
            objeto_id=str(usuario.id),
            descripcion=(
                f"Cambio de rol del usuario '{usuario.username}' "
                f"a {rol_texto}."
            ),
            ip_direccion=get_client_ip(request)
        )

    return JsonResponse({
        'status': 'ok',
        'is_staff': usuario.is_staff,
        'message': f"El usuario ahora tiene el rol {rol_texto}."
    })
