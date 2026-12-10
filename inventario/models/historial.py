from django.db import models

from .bases import SubBaseInventario
from .producto import Producto


class HistorialProducto(models.Model):
    """
    Fotografía histórica de un producto al finalizar
    la conciliación de una sub-base de inventario.
    """

    subbase = models.ForeignKey(
        SubBaseInventario,
        on_delete=models.PROTECT,
        related_name='historial_productos',
    )

    sesion_final = models.ForeignKey(
        'inventario.SesionInventario',
        on_delete=models.PROTECT,
        related_name='historial_resultados',
        null=True,
        blank=True,
    )

    producto = models.ForeignKey(
        Producto,
        on_delete=models.PROTECT,
        related_name='registros_historial',
        null=True,
        blank=True,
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
    )

    precio_articulo = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
    )

    cantidad_contada = models.PositiveIntegerField(
        default=0,
    )

    # BigIntegerField permite almacenar la diferencia entre
    # dos cantidades UINT32 sin desbordar un entero con signo.
    diferencia = models.BigIntegerField(
        default=0,
    )

    fecha_registro = models.DateTimeField(
        auto_now_add=True,
    )

    fecha_actualizacion = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ['descripcion', 'id']

        constraints = [
            models.UniqueConstraint(
                fields=['subbase', 'producto'],
                name='unique_historial_producto_subbase',
            ),
        ]

        indexes = [
            models.Index(
                fields=['subbase', 'codigo_barras'],
                name='hist_sub_codigo_idx',
            ),
            models.Index(
                fields=['subbase', 'descripcion'],
                name='hist_sub_desc_idx',
            ),
        ]

        verbose_name = 'Historial de producto'
        verbose_name_plural = 'Historial de productos'

    def __str__(self):
        return f"{self.codigo_barras} | {self.descripcion}"