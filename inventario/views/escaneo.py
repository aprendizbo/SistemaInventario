"""Fachada de compatibilidad para las vistas de escaneo."""

from ..utils import get_client_ip
from .escaneo_soporte import es_propietario, validar_subbase_activa
from .escaneo_pantalla import pantalla_escaner
from .escaneo_procesamiento import procesar_escaneo
