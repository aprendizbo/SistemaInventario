from django.db import models
from django.db.models import Sum, F, Q, Case, When, Value
from import_export import resources, fields
from import_export.widgets import ForeignKeyWidget

from .ubicacion import Ubicacion


class Producto(models.Model):
    ESTADOS = [
        ('ACTIVO', 'Activo'),
        ('ARCHIVADO', 'Archivado'),
    ]

    estado = models.CharField(
        max_length=10,
        choices=ESTADOS,
        default='ACTIVO',
        db_index=True,
        help_text="Estado del producto en el inventario"
    )

    codigo_barras = models.CharField(
        max_length=100,
        unique=False,
        help_text="Código de barras del producto"
    )

    codigo_barras_activo = models.GeneratedField(
        expression=Case(
            When(
                estado='ACTIVO',
                then=F('codigo_barras')
            ),
            default=Value(None),
            output_field=models.CharField(max_length=100),
        ),
        output_field=models.CharField(max_length=100),
        db_persist=False,
        unique=True,
    )

    numero_articulo = models.CharField(
        max_length=100,
        blank=True,
        default='',
        help_text="Número de artículo del catálogo"
    )

    precio_articulo = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        help_text="Precio del artículo"
    )

    descripcion = models.CharField(
        max_length=255,
        help_text="Nombre o descripción del producto"
    )

    stock_teorico = models.PositiveIntegerField(
        default=0,
        help_text="Cantidad esperada en sistema"
    )

    ubicacion = models.ForeignKey(
        Ubicacion,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='productos',
        help_text="Ubicación física del producto"
    )

    def __str__(self):
        ubicacion_str = (
            str(self.ubicacion)
            if self.ubicacion
            else "Sin ubicación"
        )

        return (
            f"{self.codigo_barras} | "
            f"{self.descripcion} | "
            f"{ubicacion_str}"
        )

    def get_variacion(self, sesion_id):
        total_contado = (
            self.conteos
            .filter(sesion_id=sesion_id)
            .aggregate(
                Sum('cantidad')
            )['cantidad__sum']
            or 0
        )

        return total_contado - self.stock_teorico


class ProductoResource(resources.ModelResource):

    ubicacion = fields.Field(
        column_name='ubicacion',
        attribute='ubicacion',
        widget=ForeignKeyWidget(
            Ubicacion,
            field='codigo_barras'
        )
    )

    def get_instance(self, instance_loader, row):
        """
        Siempre crea un producto nuevo durante la importación.
        No reutiliza ni modifica productos de bases anteriores.
        """
        return None

    class Meta:
        model = Producto
        fields = (
            'codigo_barras',
            'numero_articulo',
            'precio_articulo',
            'descripcion',
            'stock_teorico',
            'ubicacion'
        )
        import_id_fields = ('codigo_barras',)