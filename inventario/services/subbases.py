"""Validaciones de estado de las subbases."""

def validar_subbase_activa(subbase):
    base = subbase.base_principal

    return (
        subbase.estado == 'ACTIVA'
        and subbase.fecha_cierre is None
        and not subbase.conciliacion_aplicada
        and base.estado == 'ACTIVA'
        and base.fecha_cierre is None
    )
