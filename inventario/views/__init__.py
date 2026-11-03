from .sesiones import (
    panel_sesiones,
    crear_sesion,
    modificar_nombre_sesion,
    cerrar_sesion,
    eliminar_sesion,
)

from .escaneo import (
    pantalla_escaner,
    procesar_escaneo,
)

from .productos import (
    lista_productos,
    importar_productos,
    exportar_excel,
    crear_producto,
    editar_producto,
)

from .novedades import (
    lista_novedades,
    asociar_novedad,
    crear_desde_novedad,
    rechazar_novedad,
)

from .reportes import (
    exportar_conteo_csv,
    seleccionar_base_exportar,
    exportar_base_excel,
    conciliacion_base,
    aplicar_conciliacion_base,
)

from .usuarios import (
    lista_usuarios,
    crear_usuario,
    cambiar_password_usuario,
    toggle_usuario,
    cambiar_rol_usuario,  # <-- Función agregada
)

from .auditoria import (
    historial_auditoria,
)

from .bases import (
    bases_productos,
    crear_base_inventario,
    cerrar_base_inventario,
)

from .entradas import registrar_entrada
from .salidas import registrar_salida
from .kardex import kardex
from .transferencias import registrar_transferencia, lista_transferencias

from .ubicaciones import (
    lista_ubicaciones,
    crear_ubicacion,
    editar_ubicacion,
    toggle_ubicacion,
)
from .operativo import inventario_operativo
from .distribucion import distribuir_stock