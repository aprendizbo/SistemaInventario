from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

import logging

from ..models import (
    BaseInventario,
    SubBaseInventario,
    LogAuditoria,
)

from ..utils import (
    bases_accesibles,
    get_client_ip,
)


logger = logging.getLogger(__name__)


@login_required
@require_POST
def cerrar_base_inventario(request, base_id):
    """
    Cierra una base principal únicamente cuando todas sus subbases
    están cerradas y tienen la conciliación aplicada.

    Bloquea primero la base principal y después sus subbases para
    coordinar correctamente el cierre con la creación de subbases.
    """

    try:
        with transaction.atomic():

            # 1. Bloquear la base principal.
            # El queryset también verifica los permisos del usuario.
            base = get_object_or_404(
                bases_accesibles(request.user).select_for_update(),
                pk=base_id,
            )

            # Solo el propietario o un superusuario puede cerrar la base.
            if (
                base.creado_por_id != request.user.pk
                and not request.user.is_superuser
            ):
                raise Http404

            # 2. Comprobar que la base todavía está activa.
            if (
                base.estado != 'ACTIVA'
                or base.fecha_cierre is not None
            ):
                messages.error(
                    request,
                    'La base principal ya está cerrada o no se encuentra activa.',
                )
                return redirect('inventario:bases_productos')

            # 3. Bloquear todas las subbases de esta base principal.
            subbases = list(
                SubBaseInventario.objects
                .select_for_update()
                .filter(base_principal=base)
                .order_by('pk')
            )

            # 4. No permitir cerrar una base sin subbases.
            if not subbases:
                messages.error(
                    request,
                    'No puedes cerrar una base principal que todavía no tiene subbases.',
                )
                return redirect('inventario:bases_productos')

            # 5. Comprobar que todas las subbases están cerradas
            #    y tengan aplicada su conciliación.
            subbases_pendientes = [
                subbase.nombre
                for subbase in subbases
                if (
                    subbase.estado != 'CERRADA'
                    or subbase.fecha_cierre is None
                    or not subbase.conciliacion_aplicada
                )
            ]

            if subbases_pendientes:
                nombres = ', '.join(subbases_pendientes[:5])

                if len(subbases_pendientes) > 5:
                    nombres += ', ...'

                messages.error(
                    request,
                    (
                        'No puedes cerrar la base principal porque '
                        'todavía hay subbases pendientes de cierre '
                        'o conciliación: '
                        f'{nombres}.'
                    ),
                )
                return redirect('inventario:bases_productos')

            # 6. Cerrar exclusivamente la base principal.
            # No modificar subbases, productos ni registros históricos.
            base.estado = 'CERRADA'
            base.fecha_cierre = timezone.now()
            base.cerrado_por = request.user

            base.save(
                update_fields=[
                    'estado',
                    'fecha_cierre',
                    'cerrado_por',
                ]
            )

            # 7. Registrar la operación en auditoría.
            LogAuditoria.objects.create(
                usuario=request.user,
                base_principal=base,
                accion='MODIFICAR',
                modelo='BaseInventario',
                objeto_id=str(base.pk),
                descripcion=(
                    f'Se cerró la base principal "{base.nombre}". '
                    f'Todas sus {len(subbases)} subbases '
                    'estaban cerradas y conciliadas.'
                ),
                ip_direccion=get_client_ip(request),
            )

    except Http404:
        raise

    except Exception:
        logger.exception(
            'Error al cerrar la base principal %s.',
            base_id,
        )

        messages.error(
            request,
            'Ocurrió un error al cerrar la base principal. '
            'No se confirmó ningún cambio.',
        )

        return redirect('inventario:bases_productos')

    messages.success(
        request,
        (
            f'La base principal "{base.nombre}" se cerró correctamente. '
            'Sus subbases y registros históricos se conservaron.'
        ),
    )

    return redirect('inventario:bases_productos')