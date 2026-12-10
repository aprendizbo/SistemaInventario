from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from inventario.models import (
    Producto,
    BaseInventario,
    SubBaseInventario,
    BaseProducto,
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
            Producto.objects.filter(
                codigo_barras='770123'
            ).count(),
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

        self.subbase = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre='Subbase de prueba',
            creado_por=self.usuario,
        )

        self.producto = Producto.objects.create(
            codigo_barras='770456',
            descripcion='Producto de prueba',
            stock_teorico=20,
        )

    def test_crear_base_activa(self):
        self.assertEqual(self.base.estado, 'ACTIVA')
        self.assertEqual(self.base.creado_por, self.usuario)

    def test_crear_fotografia_historica_producto(self):
        fotografia = BaseProducto.objects.create(
            subbase=self.subbase,
            producto=self.producto,
            codigo_barras=self.producto.codigo_barras,
            descripcion=self.producto.descripcion,
            stock_teorico=self.producto.stock_teorico,
        )

        self.assertEqual(fotografia.subbase, self.subbase)
        self.assertEqual(fotografia.codigo_barras, '770456')
        self.assertEqual(fotografia.stock_teorico, 20)

    def test_no_permite_producto_duplicado_en_una_subbase(self):
        datos = {
            'subbase': self.subbase,
            'producto': self.producto,
            'codigo_barras': '770456',
            'descripcion': 'Producto de prueba',
            'stock_teorico': 20,
        }

        BaseProducto.objects.create(**datos)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                BaseProducto.objects.create(**datos)

    def test_permite_mismo_codigo_en_bodegas_diferentes(self):
        segunda_base = BaseInventario.objects.create(
            nombre='Segunda bodega de prueba',
            creado_por=self.usuario,
        )

        segunda_subbase = SubBaseInventario.objects.create(
            base_principal=segunda_base,
            nombre='Subbase de segunda bodega',
            creado_por=self.usuario,
        )

        BaseProducto.objects.create(
            subbase=self.subbase,
            producto=self.producto,
            codigo_barras='770456',
            descripcion='Producto de prueba',
            stock_teorico=20,
        )

        BaseProducto.objects.create(
            subbase=segunda_subbase,
            producto=self.producto,
            codigo_barras='770456',
            descripcion='Producto de prueba',
            stock_teorico=20,
        )

        self.assertEqual(
            BaseProducto.objects.filter(
                codigo_barras='770456'
            ).count(),
            2,
        )

        self.assertNotEqual(
            self.subbase.base_principal_id,
            segunda_subbase.base_principal_id,
        )
    def test_no_permite_mismo_codigo_en_una_subbase_con_productos_distintos(self):
        segundo_producto = Producto.objects.create(
            codigo_barras='770999',
            descripcion='Segundo producto',
            stock_teorico=5,
        )
        BaseProducto.objects.create(
            subbase=self.subbase,
            producto=self.producto,
            codigo_barras='770456',
            descripcion='Producto de prueba',
            stock_teorico=20,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                BaseProducto.objects.create(
                    subbase=self.subbase,
                    producto=segundo_producto,
                    codigo_barras='770456',
                    descripcion='Segundo producto',
                    stock_teorico=5,
                )