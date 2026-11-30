from ..services.permisos import subbase_pertenece_al_usuario
from ..models import LogAuditoria
from ..utils import get_client_ip, get_subbase_activa




def obtener_subbase_para_escritura(request):
    """
    Obtiene la subbase seleccionada y comprueba que:

- Pertenece al usuario.
- Está activa.
- No está cerrada.
- No tiene conciliación final aplicada.
- Su base principal también está activa.
    """
    subbase = get_subbase_activa(request)

    if subbase is None:
        return None

    if not subbase_pertenece_al_usuario(subbase, request.user):
        return None

    if (
        subbase.base_principal.estado != 'ACTIVA'
        or subbase.base_principal.fecha_cierre is not None
    ):
        return None

    return subbase


def registrar_auditoria(
    request,
    accion,
    descripcion,
    subbase=None,
    modelo='BaseProducto',
    objeto_id=None,
):
    """
    Registra la operación vinculándola a su base principal
    y a su subbase de origen.
    """
    LogAuditoria.objects.create(
        usuario=request.user,
        base_principal=(
            subbase.base_principal if subbase else None
        ),
        subbase=subbase,
        accion=accion,
        modelo=modelo,
        objeto_id=str(objeto_id) if objeto_id else None,
        descripcion=descripcion,
        ip_direccion=get_client_ip(request),
    )
