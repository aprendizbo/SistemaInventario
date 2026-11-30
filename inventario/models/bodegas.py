from django.db import models


class Bodega(models.Model):
    """
    Bodega ?nica del sistema.

    Su administraci?n corresponde exclusivamente
    a los usuarios administradores.
    """

    sigla = models.CharField(
        max_length=20,
        unique=True,
    )

    nombre = models.CharField(
        max_length=150,
    )

    activa = models.BooleanField(
        default=True,
        db_index=True,
    )

    class Meta:
        ordering = ["nombre", "sigla"]
        verbose_name = "Bodega"
        verbose_name_plural = "Bodegas"

    def __str__(self):
        return f"{self.nombre} ({self.sigla})"
