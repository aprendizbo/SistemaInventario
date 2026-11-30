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
        La novedad nace en Conteo 1 y el producto se incorpora allí
        con 10 unidades como stock inicial (sin ConteoDetalle).

        Conteo 1: NOVEDAD (10, stock inicial).
        Conteo 2: 10 (diferencia 0).
        Conteo 3: 5 (diferencia -5).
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

        # Ejecutar la asociación mediante la ruta real.
        respuesta = self.client.post(
            reverse(
                'inventario:asociar_novedad',
                args=[novedad.pk],
            ),
        )

        self.assertEqual(respuesta.status_code, 302)

        # La novedad conserva su sesión original y queda asociada.
        novedad.refresh_from_db()

        self.assertEqual(novedad.sesion_id, sesion_1.pk)
        self.assertEqual(novedad.estado, 'ASOCIADA')

        # El producto queda incorporado en Conteo 1 con stock inicial 10.
        base_producto = BaseProducto.objects.get(
            subbase=self.subbase,
            producto=self.producto,
        )

        self.assertEqual(
            base_producto.sesion_incorporacion_id,
            sesion_1.pk,
        )
        self.assertEqual(base_producto.stock_teorico, 10)

        # No debe crearse ningún ConteoDetalle en la sesión de origen.
        self.assertFalse(
            ConteoDetalle.objects.filter(
                sesion=sesion_1,
                base_producto=base_producto,
            ).exists()
        )

        # Se registran conteos físicos en las sesiones posteriores.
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

        # Verificar la conciliación antes de aplicarla.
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

        # Conteo 1: NOVEDAD con stock inicial 10.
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

        # Conteo 2: 10 (diferencia 0).
        self.assertEqual(
            resultado['sesiones'][1]['cantidad'],
            10,
        )
        self.assertEqual(
            resultado['sesiones'][1]['diferencia'],
            0,
        )

        # Conteo 3: 5 (diferencia -5).
        self.assertEqual(
            resultado['sesiones'][2]['cantidad'],
            5,
        )
        self.assertEqual(
            resultado['sesiones'][2]['diferencia'],
            -5,
        )

        # El catálogo general permanece intacto.
        self.producto.refresh_from_db()

        self.assertEqual(self.producto.stock_teorico, 0)
        self.assertEqual(self.producto.estado, 'ACTIVO')

    def test_asociar_novedad_en_ultima_sesion_sin_sesiones_posteriores(self):
        """
        Si la novedad ocurre en la última sesión y no hay sesiones
        posteriores, el producto queda completo con las unidades de la
        novedad como cantidad final.
        """

        self.crear_sesion(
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
        )

        self.assertEqual(respuesta.status_code, 302)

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

        # Conteo 1: NOVEDAD sin cantidad.
        self.assertEqual(resultado['sesiones'][0]['estado'], 'NOVEDAD')
        self.assertIsNone(resultado['sesiones'][0]['cantidad'])

        # Conteo 2: NOVEDAD con stock inicial 10.
        self.assertEqual(resultado['sesiones'][1]['estado'], 'NOVEDAD')
        self.assertEqual(resultado['sesiones'][1]['cantidad'], 10)
        self.assertEqual(resultado['sesiones'][1]['diferencia'], 0)

    def test_rechazar_asociacion_si_subbase_esta_cerrada(self):
        """
        No se permite asociar una novedad cuando la subbase ya está cerrada.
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