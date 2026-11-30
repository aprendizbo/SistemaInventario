from django.db.models import QuerySet

from .models import BaseInventario, SubBaseInventario


CLAVE_BASE_SELECCIONADA = 'base_principal_id'
CLAVE_SUBBASE_SELECCIONADA = 'subbase_inventario_id'


def es_administrador_inventario(user):
    """
    Determina si el usuario tiene permisos de administración global.
    """
    return (
        user.is_authenticated
        and user.is_staff
    )


def bases_accesibles(user) -> QuerySet:
    """
    El administrador puede consultar todas las bases.
    Los demás usuarios solamente pueden consultar las propias.
    """
    queryset = BaseInventario.objects.select_related(
        'creado_por',
        'cerrado_por',
    )

    if es_administrador_inventario(user):
        return queryset

    return queryset.filter(creado_por=user)


def subbases_accesibles(user) -> QuerySet:
    """
    Devuelve las sub-bases pertenecientes a bases accesibles
    por el usuario autenticado.
    """
    queryset = SubBaseInventario.objects.select_related(
        'base_principal',
        'base_principal__creado_por',
        'creado_por',
        'cerrado_por',
    )

    if es_administrador_inventario(user):
        return queryset

    return queryset.filter(
        base_principal__creado_por=user,
    )


def get_base_seleccionada(request):
    """
    Recupera exclusivamente la base principal seleccionada.

    No selecciona automáticamente otra base si la selección
    no existe o dejó de ser accesible.
    """
    base_id = request.session.get(CLAVE_BASE_SELECCIONADA)

    if not base_id:
        return None

    base = bases_accesibles(request.user).filter(
        pk=base_id,
    ).first()

    if base is None:
        request.session.pop(CLAVE_BASE_SELECCIONADA, None)
        request.session.pop(CLAVE_SUBBASE_SELECCIONADA, None)
        request.session.modified = True

    return base


def get_subbase_seleccionada(request):
    """
    Recupera la sub-base seleccionada y comprueba que pertenezca
    a la base principal seleccionada y sea accesible al usuario.
    """
    base = get_base_seleccionada(request)

    if base is None:
        request.session.pop(CLAVE_SUBBASE_SELECCIONADA, None)
        request.session.modified = True
        return None

    subbase_id = request.session.get(CLAVE_SUBBASE_SELECCIONADA)

    if not subbase_id:
        return None

    subbase = subbases_accesibles(request.user).filter(
        pk=subbase_id,
        base_principal_id=base.pk,
    ).first()

    if subbase is None:
        request.session.pop(CLAVE_SUBBASE_SELECCIONADA, None)
        request.session.modified = True

    return subbase


def seleccionar_base_usuario(request, base):
    """
    Guarda una base principal después de validar sus permisos.

    Al cambiar de base principal se elimina la sub-base anterior,
    porque podría pertenecer a otra base.
    """
    if not bases_accesibles(request.user).filter(
        pk=base.pk,
    ).exists():
        return False

    request.session[CLAVE_BASE_SELECCIONADA] = base.pk

    request.session.pop(CLAVE_SUBBASE_SELECCIONADA, None)

    request.session.modified = True

    return True


def seleccionar_subbase_usuario(request, subbase):
    """
    Guarda una sub-base después de verificar que pertenece
    a la base principal seleccionada y es accesible al usuario.
    """
    base = get_base_seleccionada(request)

    if base is None:
        return False

    subbase_valida = subbases_accesibles(request.user).filter(
        pk=subbase.pk,
        base_principal_id=base.pk,
    ).exists()

    if not subbase_valida:
        return False

    request.session[CLAVE_SUBBASE_SELECCIONADA] = subbase.pk
    request.session.modified = True

    return True


def get_base_activa(request):
    """
    Devuelve la base principal seleccionada si permanece activa.
    No cambia automáticamente a otra base.
    """
    base = get_base_seleccionada(request)

    if base is None:
        return None

    if base.estado != 'ACTIVA' or base.fecha_cierre is not None:
        return None

    return base


def get_subbase_activa(request):
    """
    Devuelve la sub-base seleccionada únicamente cuando:

    - Pertenece a la base principal seleccionada.
    - Es accesible al usuario.
    - Está activa, sin cierre registrado y sin conciliación final aplicada.
    - Su base principal también está activa y sin cierre registrado.
    """
    subbase = get_subbase_seleccionada(request)

    if subbase is None:
        return None

    base = subbase.base_principal

    if (
        subbase.estado != 'ACTIVA'
        or subbase.fecha_cierre is not None
        or subbase.conciliacion_aplicada
        or base.estado != 'ACTIVA'
        or base.fecha_cierre is not None
    ):
        return None

    return subbase


def get_client_ip(request):
    """
    Obtiene la dirección IP del cliente.
    """
    if not request:
        return None

    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')

    if x_forwarded_for:
        return x_forwarded_for.split(',')[0].strip()

    return request.META.get('REMOTE_ADDR')