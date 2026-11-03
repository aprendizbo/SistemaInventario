
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from inventario.models import (
    Producto,
    Ubicacion,
    BaseInventario,
    BaseProducto,
    BaseProductoUbicacion,
    StockUbicacion,
)


User = get_user_model()


class ProductoTests(TestCase):

    def crear_producto(self, codigo, estado='ACTIVO'):
        return Producto.objects.create(
            codigo_barras=codigo,
            descripcion=f'Producto {codigo}',
            numero_articulo=f'ART-{codigo}',
            precio_articulo=Decimal('15000.0000'),
            stock_teorico=10,
            estado=estado,
        )

    def test_crear_producto_activo(self):
        producto = self.crear_producto('770123')

        self.assertEqual(producto.estado, 'ACTIVO')
        self.assertEqual(producto.codigo_barras, '770123')

    def test_no_permite_dos_productos_activos_con_mismo_codigo(self):
        self.crear_producto('770123')

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.crear_producto('770123')

    def test_permite_reutilizar_codigo_de_producto_archivado(self):
        anterior = self.crear_producto('770123')
        anterior.estado = 'ARCHIVADO'
        anterior.save(update_fields=['estado'])

        nuevo = self.crear_producto('770123')

        self.assertEqual(anterior.estado, 'ARCHIVADO')
        self.assertEqual(nuevo.estado, 'ACTIVO')
        self.assertEqual(
            Producto.objects.filter(codigo_barras='770123').count(),
            2,
        )

    def test_permite_varios_productos_archivados_con_mismo_codigo(self):
        self.crear_producto('770123', estado='ARCHIVADO')
        self.crear_producto('770123', estado='ARCHIVADO')

        self.assertEqual(
            Producto.objects.filter(
                codigo_barras='770123',
                estado='ARCHIVADO',
            ).count(),
            2,
        )


class UbicacionTests(TestCase):

    def test_crear_ubicacion(self):
        ubicacion = Ubicacion.objects.create(
            codigo_barras='UBI001',
            rack='RACK 1',
            espacio='ESPACIO 1',
            nivel='NIVEL 1',
        )

        self.assertTrue(ubicacion.activa)
        self.assertEqual(ubicacion.codigo_barras, 'UBI001')


class BaseInventarioTests(TestCase):

    def setUp(self):
        self.usuario = User.objects.create_user(
            username='usuario_pruebas',
            password='clave_temporal_pruebas',
        )

        self.base = BaseInventario.objects.create(
            nombre='Base de prueba',
            creado_por=self.usuario,
        )

        self.producto = Producto.objects.create(
            codigo_barras='770456',
            descripcion='Producto de prueba',
            stock_teorico=20,
        )

        self.ubicacion = Ubicacion.objects.create(
            codigo_barras='UBI002',
            rack='RACK 2',
            espacio='ESPACIO 2',
            nivel='NIVEL 2',
        )

    def test_crear_base_activa(self):
        self.assertEqual(self.base.estado, 'ACTIVA')
        self.assertEqual(self.base.creado_por, self.usuario)

    def test_crear_fotografia_historica_producto(self):
        fotografia = BaseProducto.objects.create(
            base=self.base,
            producto=self.producto,
            codigo_barras=self.producto.codigo_barras,
            descripcion=self.producto.descripcion,
            stock_teorico=self.producto.stock_teorico,
        )

        self.assertEqual(fotografia.codigo_barras, '770456')
        self.assertEqual(fotografia.stock_teorico, 20)

    def test_no_permite_producto_duplicado_en_una_base(self):
        datos = {
            'base': self.base,
            'producto': self.producto,
            'codigo_barras': '770456',
            'descripcion': 'Producto de prueba',
            'stock_teorico': 20,
        }

        BaseProducto.objects.create(**datos)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                BaseProducto.objects.create(**datos)

    def test_crear_fotografia_de_producto_por_ubicacion(self):
        fotografia = BaseProductoUbicacion.objects.create(
            base=self.base,
            producto=self.producto,
            ubicacion=self.ubicacion,
            cantidad=15,
        )

        self.assertEqual(fotografia.cantidad, 15)

    def test_crear_stock_por_ubicacion(self):
        stock = StockUbicacion.objects.create(
            producto=self.producto,
            ubicacion=self.ubicacion,
            cantidad=15,
        )

        self.assertEqual(stock.cantidad, 15)

    def test_no_permite_stock_duplicado_por_producto_y_ubicacion(self):
        datos = {
            'producto': self.producto,
            'ubicacion': self.ubicacion,
            'cantidad': 15,
        }

        StockUbicacion.objects.create(**datos)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                StockUbicacion.objects.create(**datos)
