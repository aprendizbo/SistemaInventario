from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError


class LogAuditoriaQuerySet(models.QuerySet):

    def update(self, **kwargs):
        raise ValidationError(
            "Los registros de auditoría no se pueden modificar."
        )

    def delete(self):
        raise ValidationError(
            "Los registros de auditoría no se pueden eliminar."
        )


class LogAuditoriaManager(
    models.Manager.from_queryset(LogAuditoriaQuerySet)
):
    pass


class LogAuditoria(models.Model):

    objects = LogAuditoriaManager()


    ACCIONES = [
        ('CREAR', 'Crear'),
        ('MODIFICAR', 'Modificar'),
        ('ELIMINAR', 'Eliminar'),
        ('IMPORTAR', 'Importar'),
        ('EXPORTAR', 'Exportar'),
        ('CONCILIAR', 'Conciliar'),
        ('RECHAZAR', 'Rechazar novedad'),
        ('AJUSTE', 'Aplicar Ajuste'),
        ('LOGIN', 'Inicio de Sesión'),
        ('LOGOUT', 'Cierre de Sesión'),
    ]

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='registros_auditoria_inventario',
        verbose_name='Usuario',
    )

    base_principal = models.ForeignKey(
        'inventario.BaseInventario',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='registros_auditoria',
        verbose_name='Base principal',
    )

    subbase = models.ForeignKey(
        'inventario.SubBaseInventario',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='registros_auditoria',
        verbose_name='Sub-base',
    )

    accion = models.CharField(
        max_length=20,
        choices=ACCIONES,
        db_index=True,
        verbose_name='Acción',
    )

    modelo = models.CharField(
        max_length=50,
        verbose_name='Modelo / Tabla',
        blank=True,
        null=True,
    )

    objeto_id = models.CharField(
        max_length=50,
        verbose_name='ID Objeto',
        blank=True,
        null=True,
    )

    descripcion = models.TextField(
        verbose_name='Descripción',
    )

    fecha_hora = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
        verbose_name='Fecha y Hora',
    )

    ip_direccion = models.GenericIPAddressField(
        null=True,
        blank=True,
        verbose_name='Dirección IP',
    )

    class Meta:
        ordering = ['-fecha_hora']
        indexes = [
            models.Index(
                fields=['base_principal', 'fecha_hora'],
                name='audit_base_fecha_idx',
            ),
            models.Index(
                fields=['subbase', 'fecha_hora'],
                name='audit_sub_fecha_idx',
            ),
            models.Index(
                fields=['usuario', 'fecha_hora'],
                name='audit_user_fecha_idx',
            ),
        ]
        verbose_name = 'Log de Auditoría'
        verbose_name_plural = 'Logs de Auditoría'

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError(
                "Los registros de auditoría son inmutables."
            )

        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError(
            "Los registros de auditoría no se pueden eliminar."
        )

    def __str__(self):
        user_str = (
            self.usuario.username
            if self.usuario
            else 'Sistema'
        )

        return (
            f'{user_str} - '
            f'{self.get_accion_display()} - '
            f'{self.fecha_hora.strftime("%d/%m/%Y %I:%M %p")}'
        )