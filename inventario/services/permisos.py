def subbase_pertenece_al_usuario(subbase, user):
    """
    Comprueba que la subbase y su base principal pertenezcan
    al usuario autenticado.

    Tambi?n impide que el administrador modifique inventarios
    pertenecientes a otros operarios.
    """
    return (
        subbase is not None
        and subbase.creado_por_id == user.pk
        and subbase.base_principal.creado_por_id == user.pk
    )
