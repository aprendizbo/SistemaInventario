from django.db import models
from django.conf import settings

from .bases import SubBaseInventario
from .base_productos import BaseProducto


class SesionInventario(models.Model):

    ESTADOS = (
        ('ABIERTA', 'Abierta / En Conteo'),
        ('CERRADA', 'Cerrada / Finalizada'),
    )

    nombre = models.CharField(
        max_length=150,
        help_text="Ej: Inventario General Julio 2026",
    )

    fecha_inicio = models.DateTimeField(
        auto_now_add=True,
    )

    fecha_fin = models.DateTimeField(
        null=True,
        blank=True,
    )

    estado = models.CharField(
        max_length=10,
        choices=ESTADOS,
        default='ABIERTA',
        db_index=True,
    )

    subbase = models.ForeignKey(
        SubBaseInventario,
        on_delete=models.PROTECT,
        related_name='sesiones',
    )

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='sesiones_inventario_creadas',
    )

    class Meta:
        ordering = ['-fecha_inicio', '-id']
        indexes = [
            models.Index(
                fields=['subbase', 'estado'],
                name='sesion_sub_estado_idx',
            ),
        ]
        verbose_name = 'Sesión de inventario'
        verbose_name_plural = 'Sesiones de inventario'

    def __str__(self):
        return f"{self.nombre} ({self.get_estado_display()})"


class ConteoDetalle(models.Model):

    sesion = models.ForeignKey(
        SesionInventario,
        on_delete=models.PROTECT,
        related_name='conteos',
    )

    base_producto = models.ForeignKey(
        BaseProducto,
        on_delete=models.PROTECT,
        related_name='conteos',
    )

    cantidad = models.PositiveIntegerField(
        default=1,
    )

    fecha_conteo = models.DateTimeField(
        auto_now_add=True,
    )

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='conteos_inventario_realizados',
    )

    class Meta:
        ordering = ['-fecha_conteo', '-id']

        constraints = [
            models.UniqueConstraint(
                fields=['sesion', 'base_producto'],
                name='unique_conteo_sesion_producto',
            ),
        ]

        indexes = [
            models.Index(
                fields=['sesion', 'base_producto'],
                name='conteo_sesion_prod_idx',
            ),
        ]

        verbose_name = 'Detalle de conteo'
        verbose_name_plural = 'Detalles de conteo'

    def __str__(self):
        return (
            f"{self.base_producto.descripcion} "
            f"- Cantidad: {self.cantidad}"
        )