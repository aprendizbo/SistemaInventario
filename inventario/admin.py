
from django.contrib import admin
from import_export.admin import ExportMixin

from .models import (
    Producto,
    SesionInventario,
    ConteoDetalle,
    Novedad,
)

from .models.producto import ProductoResource


@admin.register(Producto)
class ProductoAdmin(ExportMixin, admin.ModelAdmin):

    resource_class = ProductoResource

    list_display = (
        'codigo_barras',
        'numero_articulo',
        'descripcion',
        'estado',
    )

    search_fields = (
        'codigo_barras',
        'descripcion',
        'numero_articulo',
    )

    list_filter = ('estado',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SesionInventario)
class SesionInventarioAdmin(admin.ModelAdmin):

    list_display = (
        'nombre',
        'subbase',
        'estado',
        'fecha_inicio',
        'fecha_fin',
        'creado_por',
    )

    list_filter = (
        'estado',
        'fecha_inicio',
        'subbase',
    )

    search_fields = (
        'nombre',
        'subbase__nombre',
        'subbase__base_principal__nombre',
        'creado_por__username',
    )


@admin.register(ConteoDetalle)
class ConteoDetalleAdmin(admin.ModelAdmin):

    list_display = (
        'sesion',
        'base_producto',
        'cantidad',
        'fecha_conteo',
        'usuario',
    )

    list_filter = (
        'sesion',
        'fecha_conteo',
        'usuario',
    )

    search_fields = (
        'base_producto__descripcion',
        'base_producto__codigo_barras',
        'base_producto__numero_articulo',
        'sesion__nombre',
        'usuario__username',
    )


@admin.register(Novedad)
class NovedadAdmin(admin.ModelAdmin):

    list_display = (
        'sesion',
        'motivo',
        'codigo_barras_detectado',
        'cantidad',
        'estado',
        'fecha',
        'usuario',
    )

    list_filter = (
        'motivo',
        'estado',
        'sesion',
        'fecha',
    )

    search_fields = (
        'codigo_barras_detectado',
        'descripcion_manual',
        'sesion__nombre',
        'sesion__subbase__nombre',
        'usuario__username',
    )
