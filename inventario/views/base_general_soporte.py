from django.contrib.auth.models import User

from ..models import LogAuditoria
from ..utils import get_client_ip


def _es_administrador(request):
    return (
        request.user.is_authenticated
        and request.user.is_staff
    )


def _obtener_administrador_actual(request):
    """
    Obtiene y bloquea al administrador que ejecuta la operación.

    Debe llamarse dentro de transaction.atomic().
    Revalida los permisos directamente en la base de datos.
    """
    return (
        User.objects.select_for_update()
        .filter(
            pk=request.user.pk,
            is_active=True,
            is_staff=True,
        )
        .first()
    )


def _registrar_auditoria_maestro(
    request,
    actor,
    accion,
    producto,
    descripcion,
):
    LogAuditoria.objects.create(
        usuario=actor,
        accion=accion,
        modelo='Producto',
        objeto_id=str(producto.pk),
        descripcion=descripcion,
        ip_direccion=get_client_ip(request),
    )


def _es_conflicto_codigo_barras_activo(error):
    """
    Identifica exclusivamente la violación del ?ndice ?nico
    codigo_barras_activo de MariaDB/MySQL.

    El código 1062 por sí solo no es suficiente: tambi?n se verifica
    el nombre del ?ndice afectado.
    """
    actual = error

    while actual is not None:
        argumentos = getattr(actual, 'args', ())

        if argumentos:
            codigo = argumentos[0]
            mensaje = ' '.join(str(valor) for valor in argumentos).lower()

            if (
                codigo == 1062
                and 'codigo_barras_activo' in mensaje
            ):
                return True

        actual = actual.__cause__

    return False
