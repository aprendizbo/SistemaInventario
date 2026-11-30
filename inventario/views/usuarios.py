"""Fachada de compatibilidad para las vistas de usuarios."""

from .usuarios_lista import lista_usuarios
from .usuarios_creacion import crear_usuario
from .usuarios_password import cambiar_password_usuario
from .usuarios_roles import cambiar_rol_usuario
from .usuarios_estado import toggle_usuario
