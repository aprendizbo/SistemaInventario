
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('inventario', '0038_alter_movimientoinventario_tipo'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(

            # Cambios reales en MariaDB.
            database_operations=[
                # Retirar la relación de Producto con Ubicacion.
                migrations.RemoveField(
                    model_name='producto',
                    name='ubicacion',
                ),

                # Retirar los campos físicos de BaseProducto.
                migrations.RemoveField(
                    model_name='baseproducto',
                    name='rack',
                ),
                migrations.RemoveField(
                    model_name='baseproducto',
                    name='espacio',
                ),
                migrations.RemoveField(
                    model_name='baseproducto',
                    name='nivel',
                ),

                # Retirar los campos físicos de HistorialProducto.
                migrations.RemoveField(
                    model_name='historialproducto',
                    name='rack',
                ),
                migrations.RemoveField(
                    model_name='historialproducto',
                    name='espacio',
                ),
                migrations.RemoveField(
                    model_name='historialproducto',
                    name='nivel',
                ),

                # Eliminar directamente las tablas heredadas.
                # No intentar retirar columnas que ya no existen.
                migrations.RunSQL(
                    sql=[
                        'DROP TABLE IF EXISTS inventario_baseproductoubicacion;',
                        'DROP TABLE IF EXISTS inventario_historialproductoubicacion;',
                        'DROP TABLE IF EXISTS inventario_entradainventario;',
                        'DROP TABLE IF EXISTS inventario_salidainventario;',
                        'DROP TABLE IF EXISTS inventario_movimientoinventario;',
                        'DROP TABLE IF EXISTS inventario_transferenciainventario;',
                        'DROP TABLE IF EXISTS inventario_stockubicacion;',
                        'DROP TABLE IF EXISTS inventario_ubicacion;',
                    ],
                    reverse_sql=None,
                ),
            ],

            # Cambios en el estado de los modelos de Django.
            state_operations=[
                migrations.RemoveField(
                    model_name='producto',
                    name='ubicacion',
                ),
                migrations.RemoveField(
                    model_name='baseproducto',
                    name='rack',
                ),
                migrations.RemoveField(
                    model_name='baseproducto',
                    name='espacio',
                ),
                migrations.RemoveField(
                    model_name='baseproducto',
                    name='nivel',
                ),
                migrations.RemoveField(
                    model_name='historialproducto',
                    name='rack',
                ),
                migrations.RemoveField(
                    model_name='historialproducto',
                    name='espacio',
                ),
                migrations.RemoveField(
                    model_name='historialproducto',
                    name='nivel',
                ),

                migrations.DeleteModel(
                    name='BaseProductoUbicacion',
                ),
                migrations.DeleteModel(
                    name='EntradaInventario',
                ),
                migrations.DeleteModel(
                    name='HistorialProductoUbicacion',
                ),
                migrations.DeleteModel(
                    name='MovimientoInventario',
                ),
                migrations.DeleteModel(
                    name='SalidaInventario',
                ),
                migrations.DeleteModel(
                    name='StockUbicacion',
                ),
                migrations.DeleteModel(
                    name='TransferenciaInventario',
                ),
                migrations.DeleteModel(
                    name='Ubicacion',
                ),
            ],
        ),
    ]