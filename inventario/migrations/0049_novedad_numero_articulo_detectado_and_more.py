# Reparaci?n controlada de la migraci?n 0049.
# Las operaciones estructurales de Novedad y BaseProducto
# ya fueron ejecutadas parcialmente en MariaDB.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventario", "0048_alter_producto_descripcion_and_more"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.AddField(
                    model_name="novedad",
                    name="numero_articulo_detectado",
                    field=models.CharField(
                        blank=True,
                        max_length=100,
                        null=True,
                    ),
                ),
                migrations.AlterField(
                    model_name="baseproducto",
                    name="codigo_barras",
                    field=models.CharField(
                        blank=True,
                        max_length=100,
                        null=True,
                    ),
                ),
                migrations.AlterField(
                    model_name="producto",
                    name="codigo_barras",
                    field=models.CharField(
                        blank=True,
                        default="",
                        help_text="Código de barras del producto",
                        max_length=100,
                    ),
                ),
                migrations.RemoveField(
                    model_name="producto",
                    name="codigo_barras_activo",
                ),
                migrations.AddField(
                    model_name="producto",
                    name="codigo_barras_activo",
                    field=models.GeneratedField(
                        db_persist=False,
                        expression=models.Case(
                            models.When(
                                codigo_barras__gt="",
                                estado="ACTIVO",
                                then=models.F("codigo_barras"),
                            ),
                            default=models.Value(None),
                            output_field=models.CharField(max_length=100),
                        ),
                        output_field=models.CharField(max_length=100),
                        unique=True,
                    ),
                ),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="novedad",
                    name="numero_articulo_detectado",
                    field=models.CharField(
                        blank=True,
                        max_length=100,
                        null=True,
                    ),
                ),
                migrations.AlterField(
                    model_name="baseproducto",
                    name="codigo_barras",
                    field=models.CharField(
                        blank=True,
                        max_length=100,
                        null=True,
                    ),
                ),
                migrations.AlterField(
                    model_name="producto",
                    name="codigo_barras",
                    field=models.CharField(
                        blank=True,
                        default="",
                        help_text="C\u00f3digo de barras del producto",
                        max_length=100,
                    ),
                ),
                migrations.RemoveField(
                    model_name="producto",
                    name="codigo_barras_activo",
                ),
                migrations.AddField(
                    model_name="producto",
                    name="codigo_barras_activo",
                    field=models.GeneratedField(
                        db_persist=False,
                        expression=models.Case(
                            models.When(
                                codigo_barras__gt="",
                                estado="ACTIVO",
                                then=models.F("codigo_barras"),
                            ),
                            default=models.Value(None),
                            output_field=models.CharField(max_length=100),
                        ),
                        output_field=models.CharField(max_length=100),
                        unique=True,
                    ),
                ),
            ],
        ),
    ]
