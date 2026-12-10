from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

app_name = 'inventario'

urlpatterns = [
    # ==========================================
    # AUTENTICACIÓN
    # ==========================================
    path(
        'login/',
        auth_views.LoginView.as_view(template_name='inventario/login.html'),
        name='login'
    ),
    path(
        'logout/',
        auth_views.LogoutView.as_view(next_page='inventario:login'),
        name='logout'
    ),

    # ==========================================
    # PRODUCTOS - CATÁLOGO MAESTRO GLOBAL
    # ==========================================
    path('', views.lista_productos, name='lista_productos'),
    path(
        'productos/<int:producto_id>/editar/',
        views.editar_producto,
        name='editar_producto'
    ),
    path('importar/', views.importar_productos, name='importar_productos'),
    path('exportar-excel/', views.exportar_excel, name='exportar_excel'),

    # ==========================================
    # INVENTARIO OPERATIVO
    # ==========================================
    path('operativo/', views.inventario_operativo, name='inventario_operativo'),

    # ==========================================
    # SESIONES DE INVENTARIO
    # ==========================================
    path('sesiones/', views.panel_sesiones, name='panel_sesiones'),
    path('sesiones/crear/', views.crear_sesion, name='crear_sesion'),
    path(
        'sesiones/modificar-nombre/<int:sesion_id>/',
        views.modificar_nombre_sesion,
        name='modificar_nombre_sesion'
    ),
    path(
        'sesiones/cerrar/<int:sesion_id>/',
        views.cerrar_sesion,
        name='cerrar_sesion'
    ),
    path(
        'sesiones/eliminar/<int:sesion_id>/',
        views.eliminar_sesion,
        name='eliminar_sesion'
    ),
    path(
        'sesiones/<int:sesion_id>/exportar-excel-diario/',
        views.exportar_excel_diario,
        name='exportar_excel_diario'
    ),

    # ==========================================
    # BASES PRINCIPALES Y SUBBASES
    # ==========================================
    path(
        'bases/',
        views.bases_productos,
        name='bases_productos'
    ),
    path(
        'subbases/<int:subbase_id>/visualizar/',
        views.visualizar_inventario,
        name='visualizar_inventario'
    ),
    path(
        'bases/<int:base_id>/visualizar/',
        views.visualizar_base_inventario,
        name='visualizar_base_inventario'
    ),
    path(
        'bases/seleccionar/',
        views.seleccionar_base,
        name='seleccionar_base'
    ),
    path(
        'bases/crear/',
        views.crear_base_inventario,
        name='crear_base_inventario'
    ),
    path(
        'bases/cerrar/<int:base_id>/',
        views.cerrar_base_inventario,
        name='cerrar_base_inventario'
    ),
    path(
        'bases/subbases/crear/',
        views.crear_subbase,
        name='crear_subbase'
    ),
    path(
        'bases/subbases/seleccionar/',
        views.seleccionar_subbase,
        name='seleccionar_subbase'
    ),
    path(
        'historial-inventarios/',
        views.historial_inventarios,
        name='historial_inventarios'
    ),
    path(
        'historial/estadistica/',
        views.seleccionar_bases_estadistica,
        name='seleccionar_bases_estadistica'
    ),

    # ==========================================
    # ESCANEO Y API
    # ==========================================
    path(
        'escaner/<int:sesion_id>/',
        views.pantalla_escaner,
        name='pantalla_escaner'
    ),
    path(
        'procesar-escaneo/',
        views.procesar_escaneo,
        name='procesar_escaneo'
    ),

    # ==========================================
    # REPORTES Y CONCILIACIÓN
    # ==========================================
    path(
        'bases/exportar/seleccionar/',
        views.seleccionar_base_exportar,
        name='seleccionar_base_exportar'
    ),
    path(
        'bases/<int:base_id>/exportar-excel/',
        views.exportar_base_excel,
        name='exportar_base_excel'
    ),
    path(
        'historial-inventarios/<int:base_id>/exportar-excel/',
        views.exportar_base_excel_historial,
        name='exportar_base_excel_historial'
    ),
    path(
        'subbases/<int:subbase_id>/conciliacion/',
        views.conciliacion_base,
        name='conciliacion_base'
    ),
    path(
        'subbases/<int:subbase_id>/aplicar-conciliacion/',
        views.aplicar_conciliacion_base,
        name='aplicar_conciliacion_base'
    ),

    # ==========================================
    # GESTIÓN Y RESOLUCIÓN DE NOVEDADES
    # ==========================================
    path('novedades/', views.lista_novedades, name='lista_novedades'),
    path(
        'novedades/<int:novedad_id>/asociar/',
        views.asociar_novedad,
        name='asociar_novedad'
    ),
    path(
        'novedades/<int:novedad_id>/crear/',
        views.crear_desde_novedad,
        name='crear_desde_novedad'
    ),
    path(
        'novedades/<int:novedad_id>/rechazar/',
        views.rechazar_novedad,
        name='rechazar_novedad'
    ),

    # ==========================================
    # GESTIÓN DE USUARIOS Y AUDITORÍA
    # ==========================================
    path('usuarios/', views.lista_usuarios, name='lista_usuarios'),
    path('usuarios/crear/', views.crear_usuario, name='crear_usuario'),
    path(
        'usuarios/<int:user_id>/password/',
        views.cambiar_password_usuario,
        name='cambiar_password_usuario'
    ),
    path(
        'usuarios/<int:user_id>/rol/',
        views.cambiar_rol_usuario,
        name='cambiar_rol_usuario'
    ),
    path(
        'usuarios/<int:user_id>/toggle/',
        views.toggle_usuario,
        name='toggle_usuario'
    ),
    path(
        'auditoria/',
        views.historial_auditoria,
        name='historial_auditoria'
    ),

    # ==========================================
    # ADMINISTRACIÓN DE BODEGAS
    # ==========================================
    path(
        'bodegas/',
        views.lista_bodegas,
        name='lista_bodegas'
    ),
    path(
        'bodegas/crear/',
        views.crear_bodega,
        name='crear_bodega'
    ),
    path(
        'bodegas/<int:bodega_id>/editar/',
        views.editar_bodega,
        name='editar_bodega'
    ),
    path(
        'bodegas/<int:bodega_id>/estado/',
        views.cambiar_estado_bodega,
        name='cambiar_estado_bodega'
    ),

    # ==========================================
    # BASE GENERAL DE PRODUCTOS (ADMINISTRADOR)
    # ==========================================
    path(
        'base-general/',
        views.lista_base_general,
        name='lista_base_general'
    ),
    path(
        'base-general/exportar/',
        views.exportar_base_general,
        name='exportar_base_general'
    ),
    path(
        'base-general/importar/',
        views.importar_base_general,
        name='importar_base_general'
    ),
    path(
        'base-general/crear/',
        views.crear_producto_maestro,
        name='crear_producto_maestro'
    ),
    path(
        'base-general/<int:producto_id>/editar/',
        views.editar_producto_maestro,
        name='editar_producto_maestro'
    ),
    path(
        'base-general/<int:producto_id>/estado/',
        views.cambiar_estado_producto_maestro,
        name='cambiar_estado_producto_maestro'
    ),
]