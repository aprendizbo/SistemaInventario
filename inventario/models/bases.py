
from django.conf import settings
from django.db import models
from .bodegas import Bodega


class BaseInventario(models.Model):
    """
    Base principal creada por un usuario.
    Agrupa múltiples sub-bases independientes.
    """

    ESTADOS = [
        ('ACTIVA', 'Activa'),
        ('CERRADA', 'Cerrada'),
    ]

    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.PROTECT,
        related_name='inventarios',
        blank=True,
        null=True,
    )

    nombre = models.CharField(
        max_length=150,
        default='Base de Inventario',
    )

    fecha_creacion = models.DateTimeField(
        auto_now_add=True,
    )

    fecha_cierre = models.DateTimeField(
        blank=True,
        null=True,
    )

    estado = models.CharField(
        max_length=10,
        choices=ESTADOS,
        default='ACTIVA',
        db_index=True,
    )

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='bases_inventario_creadas',
    )

    cerrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='bases_inventario_cerradas',
        blank=True,
        null=True,
    )

    class Meta:
        ordering = ['-fecha_creacion', '-id']
        verbose_name = 'Base principal'
        verbose_name_plural = 'Bases principales'
        indexes = [
            models.Index(
                fields=['creado_por', 'estado'],
                name='base_prop_estado_idx',
            ),
        ]

    def __str__(self):
        return self.nombre


class SubBaseInventario(models.Model):
    """
    Inventario independiente perteneciente a una base principal.

    Cada sub-base admite una sola importación de Excel.
    Sus sesiones, conteos, novedades, conciliación e historial
    deben permanecer aislados de las demás sub-bases.
    """

    ESTADOS = [
        ('ACTIVA', 'Activa'),
        ('CERRADA', 'Cerrada'),
    ]

    base_principal = models.ForeignKey(
        BaseInventario,
        on_delete=models.PROTECT,
        related_name='subbases',
    )

    nombre = models.CharField(
        max_length=150,
    )

    fecha_creacion = models.DateTimeField(
        auto_now_add=True,
    )

    fecha_cierre = models.DateTimeField(
        blank=True,
        null=True,
    )

    estado = models.CharField(
        max_length=10,
        choices=ESTADOS,
        default='ACTIVA',
        db_index=True,
    )

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='subbases_inventario_creadas',
    )

    cerrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='subbases_inventario_cerradas',
        blank=True,
        null=True,
    )

    # Control de la única importación permitida por sub-base.
    excel_importado = models.BooleanField(
        default=False,
    )

    # La conciliación se realiza individualmente por sub-base.
    conciliacion_aplicada = models.BooleanField(
        default=False,
    )

    conciliado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='subbases_inventario_conciliadas',
        blank=True,
        null=True,
    )

    fecha_conciliacion = models.DateTimeField(
        blank=True,
        null=True,
    )

    class Meta:
        ordering = ['-fecha_creacion', '-id']
        verbose_name = 'Sub-base de inventario'
        verbose_name_plural = 'Sub-bases de inventario'

        constraints = [
            models.UniqueConstraint(
                fields=['base_principal', 'nombre'],
                name='unique_nombre_subbase_principal',
            ),
        ]

        indexes = [
            models.Index(
                fields=['base_principal', 'estado'],
                name='subbase_padre_estado_idx',
            ),
            models.Index(
                fields=['creado_por', 'estado'],
                name='subbase_prop_estado_idx',
            ),
        ]

    def __str__(self):
        return f'{self.base_principal.nombre} / {self.nombre}'
