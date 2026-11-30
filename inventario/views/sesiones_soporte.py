from ..models import LogAuditoria
from ..utils import get_client_ip

def subbase_permite_escritura(subbase):
    base = subbase.base_principal
    return subbase.estado == 'ACTIVA' and subbase.fecha_cierre is None and (not subbase.conciliacion_aplicada) and (base.estado == 'ACTIVA') and (base.fecha_cierre is None)

def registrar_auditoria(request, sesion, accion, descripcion):
    LogAuditoria.objects.create(usuario=request.user, base_principal=sesion.subbase.base_principal, subbase=sesion.subbase, accion=accion, modelo='SesionInventario', objeto_id=str(sesion.id), descripcion=descripcion, ip_direccion=get_client_ip(request))
