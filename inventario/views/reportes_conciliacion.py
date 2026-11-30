
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import localtime
from django.views.decorators.http import require_POST

from ..utils import subbases_accesibles
from .bases import get_client_ip
from ..services.reportes.conciliacion import (
    construir_conciliacion_base,
    ConciliacionError,
    aplicar_conciliacion_subbase,
)

logger = logging.getLogger(__name__)


# ============================================================
# VER TABLA DE CONCILIACIÓN DE UNA SUBBASE
# ============================================================
@login_required
def conciliacion_base(request, subbase_id):
    subbase = get_object_or_404(
        subbases_accesibles(request.user),
        pk=subbase_id,
    )

    sesiones, resultados = construir_conciliacion_base(subbase)

    if not sesiones:
        messages.warning(
            request,
            f'La subbase "{subbase.nombre}" aún no tiene sesiones.',
        )

    # Todas las sesiones deben estar cerradas.
    todas_sesiones_cerradas = (
        bool(sesiones)
        and all(
            sesion.estado == "CERRADA"
            for sesion in sesiones
        )
    )

    # Cada producto debe tener un conteo registrado
    # en absolutamente todas las sesiones.
    todos_productos_completos = (
        bool(resultados)
        and all(
            resultado.get("estado") == "COMPLETO"
            for resultado in resultados
        )
    )

    # Validaciones de propiedad y estado de la subbase.
    usuario_autorizado = (
        subbase.creado_por_id == request.user.pk
        and subbase.base_principal.creado_por_id == request.user.pk
    )

    base_activa = (
        subbase.base_principal.estado == "ACTIVA"
        and subbase.base_principal.fecha_cierre is None
    )

    subbase_activa = (
        subbase.estado == "ACTIVA"
        and subbase.fecha_cierre is None
        and not subbase.conciliacion_aplicada
    )

    # El botón solo aparece cuando se cumplen todas las condiciones.
    puede_aplicar = (
        usuario_autorizado
        and base_activa
        and subbase_activa
        and todas_sesiones_cerradas
        and todos_productos_completos
    )

    return render(
        request,
        "inventario/conciliacion_base.html",
        {
            "subbase": subbase,
            "base": subbase.base_principal,
            "sesiones": sesiones,
            "resultados": resultados,
            "puede_aplicar": puede_aplicar,
        },
    )


# ============================================================
# APLICAR CONCILIACIÓN FINAL DE UNA SUBBASE
# ============================================================
@login_required
@require_POST
def aplicar_conciliacion_base(request, subbase_id):
    subbase_acceso = get_object_or_404(
        subbases_accesibles(request.user),
        pk=subbase_id,
    )

    try:
        subbase, total = aplicar_conciliacion_subbase(
            subbase_id=subbase_acceso.pk,
            base_id=subbase_acceso.base_principal_id,
            usuario=request.user,
            ip_direccion=get_client_ip(request),
        )

    except ConciliacionError as e:
        messages.error(request, str(e))
        return redirect(
            "inventario:conciliacion_base",
            subbase_id=subbase_id,
        )

    except Exception as e:
        logger.error(
            "Error al aplicar conciliacion en la subbase %s: %s",
            subbase_id,
            str(e),
            exc_info=True,
        )
        messages.error(
            request,
            "Ocurrio un error inesperado al aplicar la conciliacion. "
            "Consulte los registros del servidor.",
        )
        return redirect(
            "inventario:conciliacion_base",
            subbase_id=subbase_id,
        )

    messages.success(
        request,
        f'Conciliacion de "{subbase.nombre}" registrada correctamente. '
        f"{total} productos procesados hacia el historial.",
    )

    return redirect(
        "inventario:conciliacion_base",
        subbase_id=subbase.pk,
    )
