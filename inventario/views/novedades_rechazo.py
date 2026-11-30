from django.shortcuts import redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction, IntegrityError
from django.core.exceptions import ValidationError

from ..models import LogAuditoria
from .novedades_soporte import (
    _obtener_novedad_validada,
    _obtener_error,
)
from .bases import get_client_ip


@login_required
def rechazar_novedad(request, novedad_id):
    """
    Rechaza una novedad sin eliminarla ni modificar productos
    o conteos.
    """

    if request.method != 'POST':
        return redirect('inventario:lista_novedades')

    try:
        with transaction.atomic():

            (
                base,
                subbase,
                _,
                _,
                novedad,
            ) = _obtener_novedad_validada(
                request,
                novedad_id,
            )

            codigo = novedad.codigo_barras_detectado or ''
            cantidad = novedad.cantidad

            LogAuditoria.objects.create(
                usuario=request.user,
                base_principal=base,
                subbase=subbase,
                accion='RECHAZAR',
                modelo='Novedad',
                objeto_id=str(novedad.id),
                descripcion=(
                    f"Novedad rechazada en la base '{base.nombre}', "
                    f"subbase '{subbase.nombre}'. "
                    f"Código detectado: '{codigo}'. "
                    f"Cantidad registrada: {cantidad}. "
                    f"No se modificaron productos ni conteos. "
                    f"La novedad se conservó en el historial."
                ),
                ip_direccion=get_client_ip(request),
            )

            novedad.estado = 'RECHAZADA'
            novedad.save(
                update_fields=['estado']
            )

        messages.success(
            request,
            'La novedad fue rechazada y conservada en el historial. '
            'No se eliminaron registros ni se modificaron conteos.'
        )

    except (
        ValidationError,
        ValueError,
        IntegrityError,
    ) as error:
        messages.error(
            request,
            _obtener_error(error),
        )

    return redirect('inventario:lista_novedades')