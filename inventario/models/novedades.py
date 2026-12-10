
from django.db import models
from django.conf import settings

from .sesiones import SesionInventario


class Novedad(models.Model):

    MOTIVOS = (
        ('NO_EXISTE', 'Artículo NO registrado / No existe'),
        ('ILEGIBLE', 'Código ilegible'),
        ('DUPLICADO', 'Artículo duplicado'),
        ('SIN_ETIQUETA', 'Producto sin etiqueta'),
    )

    ESTADOS = (
        ('PENDIENTE', 'Pendiente'),
        ('ASOCIADA', 'Asociada a producto existente'),
        ('CREADA', 'Producto creado'),
        ('RECHAZADA', 'Rechazada'),
    )

    sesion = models.ForeignKey(
        SesionInventario,
        on_delete=models.PROTECT,
        related_name='novedades',
    )

    producto_catalogo = models.ForeignKey(
        'inventario.Producto',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='novedades_detectadas',
        verbose_name='Producto encontrado en Cat?logo General',
    )

    codigo_barras_detectado = models.CharField(
        max_length=100,
        blank=True,
        null=True,
    )

    numero_articulo_detectado = models.CharField(
        max_length=100,
        blank=True,
        null=True,
    )

    descripcion_manual = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        default='No especificado',
    )

    cantidad = models.PositiveIntegerField(
        default=1,
    )

    motivo = models.CharField(
        max_length=20,
        choices=MOTIVOS,
        default='NO_EXISTE',
        db_index=True,
    )

    estado = models.CharField(
        max_length=12,
        choices=ESTADOS,
        default='PENDIENTE',
        db_index=True,
    )

    fecha = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
    )

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='novedades_inventario_creadas',
    )

    class Meta:
        ordering = ['-fecha', '-id']

        indexes = [
            models.Index(
                fields=['sesion', 'estado'],
                name='novedad_ses_estado_idx',
            ),
            models.Index(
                fields=['sesion', 'fecha'],
                name='novedad_ses_fecha_idx',
            ),
        ]

        verbose_name = 'Novedad de inventario'
        verbose_name_plural = 'Novedades de inventario'

    def __str__(self):
        return (
            f"Novedad: {self.get_motivo_display()} "
            f"- Identificador: {self.codigo_barras_detectado or self.numero_articulo_detectado or chr(45)} "
            f"- Estado: {self.get_estado_display()}"
        )
