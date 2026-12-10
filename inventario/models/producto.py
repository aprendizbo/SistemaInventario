from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Case, F, Sum, Value, When
from import_export import resources
from import_export.fields import Field

from ..services.conteos import MAX_CANTIDAD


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
        help_text='Estado del producto en el catálogo maestro',
    )

    codigo_barras = models.CharField(
        max_length=100,
        unique=False,
        blank=True,
        default='',
        help_text='Código de barras del producto',
    )

    codigo_barras_activo = models.GeneratedField(
        expression=Case(
            When(
                estado='ACTIVO',
                codigo_barras__gt='',
                then=F('codigo_barras'),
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
        help_text='Referencia del producto en el catálogo maestro',
    )

    precio_articulo = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        help_text='Costo de referencia del producto',
    )

    descripcion = models.CharField(
        max_length=255,
        help_text='Descripción del producto',
    )

    stock_teorico = models.PositiveIntegerField(
        default=0,
        validators=[MaxValueValidator(MAX_CANTIDAD)],
        help_text='Stock de referencia del producto',
    )

    class Meta:
        ordering = ['descripcion', 'id']
        verbose_name = 'Producto maestro'
        verbose_name_plural = 'Productos maestros'

    def __str__(self):
        return f'{self.codigo_barras} | {self.descripcion}'

    def get_variacion(self, sesion_id):
        """
        Calcula la variación usando las asociaciones de productos
        pertenecientes a la sesión indicada.
        """

        total_contado = (
            self.asociaciones_subbase
            .filter(conteos__sesion_id=sesion_id)
            .aggregate(
                total=Sum('conteos__cantidad')
            )['total']
            or 0
        )

        base_producto = self.asociaciones_subbase.filter(
            conteos__sesion_id=sesion_id
        ).first()

        if base_producto is None:
            return 0

        return total_contado - base_producto.stock_teorico


class ProductoResource(resources.ModelResource):
    numero_articulo = Field(
        attribute='numero_articulo',
        column_name='Referencia',
    )
    descripcion = Field(
        attribute='descripcion',
        column_name='Descripción',
    )
    codigo_barras = Field(
        attribute='codigo_barras',
        column_name='Código de barras',
    )

    class Meta:
        model = Producto
        fields = (
            'numero_articulo',
            'descripcion',
            'codigo_barras',
        )
        export_order = (
            'numero_articulo',
            'descripcion',
            'codigo_barras',
        )
        import_id_fields = ('codigo_barras',)