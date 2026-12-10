from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventario.models import (
    BaseInventario,
    SubBaseInventario,
    Producto,
    BaseProducto,
    SesionInventario,
    ConteoDetalle,
    Novedad,
)

from inventario.services.reportes.conciliacion import (
    construir_conciliacion_base,
)


User = get_user_model()


class AsociacionNovedadEntreSesionesTests(TestCase):

    def setUp(self):
        self.usuario = User.objects.create_user(
            username='usuario_novedad',
            password='clave_temporal',
        )

        self.client.force_login(self.usuario)

        self.base = BaseInventario.objects.create(
            nombre='Base de pruebas',
            creado_por=self.usuario,
        )

        self.subbase = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre='Subbase de pruebas',
            creado_por=self.usuario,
            excel_importado=True,
        )

        self.producto = Producto.objects.create(
            codigo_barras='770100000099',
            numero_articulo='ART-099',
            descripcion='Producto detectado en catálogo',
            precio_articulo=Decimal('8000.0000'),
            stock_teorico=0,
            estado='ACTIVO',
        )

        self.fecha_base = timezone.now()

    def crear_sesion(self, nombre, minutos, estado):
        fecha = self.fecha_base + timedelta(minutes=minutos)

        sesion = SesionInventario.objects.create(
            nombre=nombre,
            subbase=self.subbase,
            creado_por=self.usuario,
        )

        SesionInventario.objects.filter(
            pk=sesion.pk,
        ).update(
            fecha_inicio=fecha,
            estado=estado,
            fecha_fin=(
                fecha + timedelta(minutes=30)
                if estado == 'CERRADA'
                else None
            ),
        )

        sesion.refresh_from_db()
        return sesion

    def crear_novedad(self, sesion):
        return Novedad.objects.create(
            sesion=sesion,
            producto_catalogo=self.producto,
            codigo_barras_detectado='770100000099',
            descripcion_manual=self.producto.descripcion,
            cantidad=10,
            motivo='NO_EXISTE',
            estado='PENDIENTE',
            usuario=self.usuario,
        )

    def test_asociar_novedad_en_sesion_origen_y_conciliar_posteriores(self):
        """
        La novedad se incorpora con stock teorico cero.
        La asociacion no crea un conteo ficticio.
        La sesion de origen conserva el stock inicial sin conteo fisico.

        Conteo 1: NOVEDAD con stock inicial 10, diferencia 0.
        Conteo 2: 10, diferencia 0.
        Conteo 3: 5, diferencia -5.
        Diferencia final: -5.
        """

        sesion_1 = self.crear_sesion(
            'Conteo 1',
            minutos=0,
            estado='CERRADA',
        )

        sesion_2 = self.crear_sesion(
            'Conteo 2',
            minutos=10,
            estado='CERRADA',
        )

        novedad = self.crear_novedad(sesion_1)

        respuesta = self.client.post(
            reverse(
                'inventario:asociar_novedad',
                args=[novedad.pk],
            ),
            {
                'stock_inicial': '10',
                'precio_articulo': '1250.0000',
            },
        )

        self.assertEqual(respuesta.status_code, 302)

        novedad.refresh_from_db()
        self.assertEqual(novedad.sesion_id, sesion_1.pk)
        self.assertEqual(novedad.estado, 'ASOCIADA')

        base_producto = BaseProducto.objects.get(
            subbase=self.subbase,
            producto=self.producto,
        )

        self.assertEqual(
            base_producto.sesion_incorporacion_id,
            sesion_1.pk,
        )
        self.assertEqual(base_producto.stock_teorico, 10)
        self.assertEqual(
            base_producto.precio_articulo,
            Decimal('1250.0000'),
        )

        # La sesion de origen no recibe un conteo ficticio.
        self.assertFalse(
            ConteoDetalle.objects.filter(
                sesion=sesion_1,
                base_producto=base_producto,
            ).exists()
        )

        # Los conteos fisicos posteriores son independientes.
        ConteoDetalle.objects.create(
            sesion=sesion_2,
            base_producto=base_producto,
            cantidad=10,
            usuario=self.usuario,
        )

        sesion_3 = self.crear_sesion(
            'Conteo 3',
            minutos=50,
            estado='CERRADA',
        )

        ConteoDetalle.objects.create(
            sesion=sesion_3,
            base_producto=base_producto,
            cantidad=5,
            usuario=self.usuario,
        )

        sesiones, resultados = construir_conciliacion_base(
            self.subbase,
        )

        self.assertEqual(len(sesiones), 3)
        self.assertEqual(len(resultados), 1)

        resultado = resultados[0]

        self.assertEqual(resultado['estado'], 'COMPLETO')
        self.assertEqual(resultado['stock_sistema'], 10)
        self.assertEqual(resultado['cantidad_final'], 5)
        self.assertEqual(resultado['diferencia_sistema'], -5)

        # Sesion de incorporacion: NOVEDAD con stock inicial.
        self.assertEqual(
            resultado['sesiones'][0]['estado'],
            'NOVEDAD',
        )
        self.assertFalse(
            resultado['sesiones'][0]['tiene_registro']
        )
        self.assertEqual(
            resultado['sesiones'][0]['cantidad'],
            10,
        )
        self.assertEqual(
            resultado['sesiones'][0]['diferencia'],
            0,
        )

        # Conteo 2: 10 unidades frente a stock inicial 10.
        self.assertEqual(
            resultado['sesiones'][1]['cantidad'],
            10,
        )
        self.assertEqual(
            resultado['sesiones'][1]['diferencia'],
            0,
        )

        # Conteo 3: 5 unidades frente a stock inicial 10.
        self.assertEqual(
            resultado['sesiones'][2]['cantidad'],
            5,
        )
        self.assertEqual(
            resultado['sesiones'][2]['diferencia'],
            -5,
        )

        # El catalogo general no se modifica.
        self.producto.refresh_from_db()

        self.assertEqual(self.producto.stock_teorico, 0)
        self.assertEqual(
            self.producto.precio_articulo,
            Decimal('8000.0000'),
        )
        self.assertEqual(self.producto.estado, 'ACTIVO')


    def test_asociar_novedad_en_ultima_sesion_sin_sesiones_posteriores(self):
        """
        Si la novedad ocurre en la ultima sesion, se requiere
        un conteo fisico real para completar el producto.
        """

        sesion_1 = self.crear_sesion(
            'Conteo 1',
            minutos=0,
            estado='CERRADA',
        )

        sesion_2 = self.crear_sesion(
            'Conteo 2',
            minutos=10,
            estado='CERRADA',
        )

        novedad = self.crear_novedad(sesion_2)

        respuesta = self.client.post(
            reverse(
                'inventario:asociar_novedad',
                args=[novedad.pk],
            ),
            {
                'stock_inicial': '10',
                'precio_articulo': '0',
            },
        )

        self.assertEqual(respuesta.status_code, 302)

        base_producto = BaseProducto.objects.get(
            subbase=self.subbase,
            producto=self.producto,
        )

        self.assertEqual(base_producto.stock_teorico, 10)
        self.assertEqual(
            base_producto.precio_articulo,
            Decimal('0.0000'),
        )
        self.assertEqual(
            base_producto.sesion_incorporacion_id,
            sesion_2.pk,
        )

        self.assertFalse(
            ConteoDetalle.objects.filter(
                base_producto=base_producto,
            ).exists()
        )

        sesiones, resultados = construir_conciliacion_base(
            self.subbase,
        )

        self.assertEqual(len(sesiones), 2)
        self.assertEqual(len(resultados), 1)

        resultado = resultados[0]

        self.assertEqual(resultado['estado'], 'COMPLETO')
        self.assertEqual(resultado['stock_sistema'], 10)
        self.assertEqual(resultado['cantidad_final'], 10)
        self.assertEqual(resultado['diferencia_sistema'], 0)
        self.assertEqual(resultado['sesion_final'].id, sesion_2.pk)

        # Sesion anterior: NOVEDAD sin cantidad.
        self.assertEqual(
            resultado['sesiones'][0]['estado'],
            'NOVEDAD',
        )
        self.assertIsNone(
            resultado['sesiones'][0]['cantidad']
        )

        # Sesion de incorporacion: NOVEDAD con stock inicial.
        self.assertEqual(
            resultado['sesiones'][1]['estado'],
            'NOVEDAD',
        )
        self.assertFalse(
            resultado['sesiones'][1]['tiene_registro']
        )
        self.assertEqual(
            resultado['sesiones'][1]['cantidad'],
            10,
        )
        self.assertEqual(
            resultado['sesiones'][1]['diferencia'],
            0,
        )

        self.producto.refresh_from_db()
        self.assertEqual(
            self.producto.precio_articulo,
            Decimal('8000.0000'),
        )


    def test_rechazar_asociacion_si_subbase_esta_cerrada(self):
        """
        No se permite asociar una novedad cuando la subbase esta cerrada.
        La novedad debe permanecer pendiente.
        """

        sesion_origen = self.crear_sesion(
            'Conteo origen',
            minutos=0,
            estado='CERRADA',
        )

        novedad = self.crear_novedad(sesion_origen)

        self.subbase.estado = 'CERRADA'
        self.subbase.fecha_cierre = timezone.now()
        self.subbase.save(update_fields=['estado', 'fecha_cierre'])

        respuesta = self.client.post(
            reverse(
                'inventario:asociar_novedad',
                args=[novedad.pk],
            ),
            {
                'stock_inicial': '10',
                'precio_articulo': '1250.0000',
            },
        )

        self.assertEqual(respuesta.status_code, 200)

        novedad.refresh_from_db()
        self.assertEqual(novedad.estado, 'PENDIENTE')

        self.assertFalse(
            BaseProducto.objects.filter(
                subbase=self.subbase,
                producto=self.producto,
            ).exists()
        )

    def test_rechazar_novedad_si_codigo_esta_en_otra_subbase_misma_bodega(self):
        # El c?digo ya est? asociado a una subbase hermana de la misma bodega.
        subbase_hermana = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre="Subbase hermana con c?digo existente",
            creado_por=self.usuario,
            excel_importado=True,
        )

        BaseProducto.objects.create(
            subbase=subbase_hermana,
            producto=self.producto,
            codigo_barras=self.producto.codigo_barras,
            numero_articulo=self.producto.numero_articulo,
            descripcion=self.producto.descripcion,
            stock_teorico=5,
            precio_articulo=100,
        )

        sesion_origen = self.crear_sesion(
            "Sesi?n de novedad con conflicto",
            minutos=0,
            estado="CERRADA",
        )
        novedad = self.crear_novedad(sesion_origen)

        respuesta = self.client.post(
            reverse("inventario:asociar_novedad", args=[novedad.pk]),
            {"stock_inicial": "10", "precio_articulo": "1250.0000"},
        )

        self.assertEqual(respuesta.status_code, 200)

        novedad.refresh_from_db()
        self.assertEqual(novedad.estado, "PENDIENTE")

        self.assertFalse(
            BaseProducto.objects.filter(
                subbase=self.subbase,
                producto=self.producto,
            ).exists()
        )

        self.assertTrue(
            BaseProducto.objects.filter(
                subbase=subbase_hermana,
                producto=self.producto,
            ).exists()
        )

    def test_permitir_novedad_si_codigo_esta_en_otra_bodega(self):
        # Una asociaci?n en otra bodega no debe bloquear la incorporaci?n.
        otra_base = BaseInventario.objects.create(
            nombre="Otra bodega para prueba de novedad",
            creado_por=self.usuario,
        )

        otra_subbase = SubBaseInventario.objects.create(
            base_principal=otra_base,
            nombre="Subbase de otra bodega",
            creado_por=self.usuario,
            excel_importado=True,
        )

        BaseProducto.objects.create(
            subbase=otra_subbase,
            producto=self.producto,
            codigo_barras=self.producto.codigo_barras,
            numero_articulo=self.producto.numero_articulo,
            descripcion=self.producto.descripcion,
            stock_teorico=5,
            precio_articulo=100,
        )

        sesion_origen = self.crear_sesion(
            "Sesi?n de novedad en bodega destino",
            minutos=0,
            estado="CERRADA",
        )
        novedad = self.crear_novedad(sesion_origen)

        respuesta = self.client.post(
            reverse("inventario:asociar_novedad", args=[novedad.pk]),
            {"stock_inicial": "10", "precio_articulo": "0"},
        )

        self.assertEqual(respuesta.status_code, 302)

        novedad.refresh_from_db()
        self.assertEqual(novedad.estado, "ASOCIADA")

        asociacion = BaseProducto.objects.get(
            subbase=self.subbase,
            producto=self.producto,
        )

        self.assertEqual(asociacion.codigo_barras, "770100000099")
        self.assertEqual(asociacion.stock_teorico, 10)
        self.assertEqual(asociacion.precio_articulo, Decimal("0"))

        self.assertTrue(
            BaseProducto.objects.filter(
                subbase=otra_subbase,
                producto=self.producto,
            ).exists()
        )
