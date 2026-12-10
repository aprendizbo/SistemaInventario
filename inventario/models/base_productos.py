from django.core.validators import MaxValueValidator
from django.db import models

from .bases import SubBaseInventario
from .producto import Producto
from ..services.conteos import MAX_CANTIDAD


class BaseProducto(models.Model):
    """
    Asociación de un producto del catálogo maestro con una sub-base.

    Los datos importados pertenecen exclusivamente a esta asociación.
    El producto maestro no se modifica al importar inventarios.
    """

    subbase = models.ForeignKey(
        SubBaseInventario,
        on_delete=models.PROTECT,
        related_name='productos_subbase',
    )

    sesion_incorporacion = models.ForeignKey(
        'inventario.SesionInventario',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='productos_incorporados',
        help_text=(
            'Primera sesión en la que el producto quedó incorporado '
            'a esta subbase. Vacío para productos importados inicialmente.'
        ),
    )

    producto = models.ForeignKey(
        Producto,
        on_delete=models.PROTECT,
        related_name='asociaciones_subbase',
    )

    codigo_barras = models.CharField(
        max_length=100,
        null=True,
        blank=True,
    )

    numero_articulo = models.CharField(
        max_length=100,
        blank=True,
        default='',
    )

    descripcion = models.CharField(
        max_length=255,
    )

    stock_teorico = models.PositiveIntegerField(
        default=0,
        validators=[MaxValueValidator(MAX_CANTIDAD)],
    )

    precio_articulo = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
    )

    fecha_carga = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ['descripcion', 'id']

        constraints = [
            models.UniqueConstraint(
                fields=['subbase', 'producto'],
                name='unique_producto_subbase',
            ),
            models.UniqueConstraint(
                fields=['subbase', 'codigo_barras'],
                name='unique_codigo_subbase',
            ),
        ]

        indexes = [
            models.Index(
                fields=['subbase', 'codigo_barras'],
                name='bp_sub_codigo_idx',
            ),
            models.Index(
                fields=['subbase', 'descripcion'],
                name='bp_sub_desc_idx',
            ),
        ]

        verbose_name = 'Producto de sub-base'
        verbose_name_plural = 'Productos de sub-base'

    def __str__(self):
        return f'{self.codigo_barras} | {self.descripcion}'