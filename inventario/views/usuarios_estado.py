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
def toggle_usuario(request, user_id):
    if user_id == request.user.id:
        return JsonResponse({
            'status': 'error',
            'message': 'No puedes desactivar tu propia cuenta.'
        }, status=400)

    with transaction.atomic():
        # Serializa las operaciones que pueden reducir el n\u00famero
        # de administradores activos.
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

        usuario_afectado = get_object_or_404(
            User.objects.select_for_update(),
            id=user_id
        )

        if usuario_afectado.is_superuser:
            return JsonResponse({
                'status': 'error',
                'message': (
                    'No se puede modificar el estado de un '
                    'superusuario desde esta operaci\u00f3n.'
                )
            }, status=400)

        if usuario_afectado.is_staff and usuario_afectado.is_active:
            if len(administradores_activos) <= 1:
                return JsonResponse({
                    'status': 'error',
                    'message': (
                        'No puedes desactivar al \u00faltimo '
                        'administrador activo.'
                    )
                }, status=400)

        usuario_afectado.is_active = not usuario_afectado.is_active
        usuario_afectado.save(update_fields=['is_active'])

        estado_str = (
            'Activo'
            if usuario_afectado.is_active
            else 'Inactivo'
        )

        LogAuditoria.objects.create(
            usuario=actor_actual,
            accion='MODIFICAR',
            modelo='User',
            objeto_id=str(usuario_afectado.id),
            descripcion=(
                f"Cambi\u00f3 el estado del usuario "
                f"'{usuario_afectado.username}' a {estado_str}"
            ),
            ip_direccion=get_client_ip(request)
        )

    return JsonResponse({
        'status': 'ok',
        'is_active': usuario_afectado.is_active,
        'message': (
            f"El usuario '{usuario_afectado.username}' "
            f"ahora est\u00e1 {estado_str}."
        )
    })
