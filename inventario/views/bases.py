"""Fachada de compatibilidad para las vistas de bases."""

from ..utils import get_client_ip

from .bases_lista import bases_productos
from .bases_seleccion import seleccionar_base, seleccionar_subbase
from .bases_creacion import crear_base_inventario, crear_subbase
from .bases_cierre import cerrar_base_inventario
