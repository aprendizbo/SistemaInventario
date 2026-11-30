"""Validaciones auxiliares para el proceso de escaneo."""

from ..services.permisos import (
    subbase_pertenece_al_usuario as es_propietario,
)
from ..services.subbases import validar_subbase_activa
