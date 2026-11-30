
import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventario.models import (
    BaseInventario,
    SubBaseInventario,
    Producto,
    BaseProducto,
    SesionInventario,
    ConteoDetalle,
    Novedad,
    LogAuditoria,
)
from inventario.services.conteos import MAX_CANTIDAD


User = get_user_model()


class AcumulacionEscaneoUINT32Tests(TestCase):

    def setUp(self):
        self.usuario = User.objects.create_user(
            username='usuario_acumulacion_uint32',
            password='clave_temporal_uint32',
        )

        self.client.force_login(self.usuario)

        self.base = BaseInventario.objects.create(
            nombre='Base acumulación UINT32',
            creado_por=self.usuario,
        )

        self.subbase = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre='Subbase acumulación UINT32',
            creado_por=self.usuario,
            excel_importado=True,
        )

        self.sesion = SesionInventario.objects.create(
            nombre='Sesión acumulación UINT32',
            subbase=self.subbase,
            creado_por=self.usuario,
        )

        self.producto = Producto.objects.create(
            codigo_barras='770000000002',
            descripcion='Producto acumulación UINT32',
            stock_teorico=10,
        )

        self.base_producto = BaseProducto.objects.create(
            subbase=self.subbase,
            producto=self.producto,
            codigo_barras=self.producto.codigo_barras,
            descripcion=self.producto.descripcion,
            stock_teorico=10,
        )

        self.url = reverse('inventario:procesar_escaneo')

    def escanear(self, cantidad, codigo=None):
        return self.client.post(
            self.url,
            data=json.dumps({
                'codigo_barras': codigo or self.producto.codigo_barras,
                'sesion_id': self.sesion.id,
                'cantidad': cantidad,
            }),
            content_type='application/json',
        )

    def test_crea_conteo_con_cantidad_valida(self):
        respuesta = self.escanear(5)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['status'], 'ok')
        self.assertEqual(respuesta.json()['cantidad'], 5)

        conteo = ConteoDetalle.objects.get(
            sesion=self.sesion,
            base_producto=self.base_producto,
        )

        self.assertEqual(conteo.cantidad, 5)

        self.assertEqual(
            LogAuditoria.objects.filter(
                modelo='ConteoDetalle',
                objeto_id=str(conteo.id),
            ).count(),
            1,
        )

    def test_acumula_cantidad_en_conteo_existente(self):
        conteo = ConteoDetalle.objects.create(
            sesion=self.sesion,
            base_producto=self.base_producto,
            cantidad=5,
            usuario=self.usuario,
        )

        respuesta = self.escanear(3)

        conteo.refresh_from_db()

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['cantidad'], 8)
        self.assertEqual(conteo.cantidad, 8)

        self.assertEqual(
            LogAuditoria.objects.filter(
                modelo='ConteoDetalle',
                objeto_id=str(conteo.id),
            ).count(),
            1,
        )

    def test_registra_cero_creando_conteo_explicito(self):
        respuesta = self.escanear(0)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['status'], 'ok')
        self.assertEqual(respuesta.json()['cantidad'], 0)
        self.assertEqual(respuesta.json()['cantidad_agregada'], 0)
        self.assertEqual(respuesta.json()['diferencia'], -10)

        conteo = ConteoDetalle.objects.get(
            sesion=self.sesion,
            base_producto=self.base_producto,
        )

        self.assertEqual(conteo.cantidad, 0)

        self.assertEqual(
            LogAuditoria.objects.filter(
                modelo='ConteoDetalle',
                objeto_id=str(conteo.id),
            ).count(),
            1,
        )

    def test_agregar_cero_no_modifica_conteo_existente(self):
        conteo = ConteoDetalle.objects.create(
            sesion=self.sesion,
            base_producto=self.base_producto,
            cantidad=5,
            usuario=self.usuario,
        )

        respuesta = self.escanear(0)

        conteo.refresh_from_db()

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['status'], 'ok')
        self.assertEqual(respuesta.json()['cantidad'], 5)
        self.assertEqual(respuesta.json()['cantidad_agregada'], 0)
        self.assertEqual(conteo.cantidad, 5)

    def test_rechaza_cero_para_codigo_desconocido(self):
        auditorias_antes = LogAuditoria.objects.count()

        respuesta = self.escanear(
            0,
            codigo='999999999999',
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()['status'], 'error')

        self.assertFalse(
            Novedad.objects.filter(
                sesion=self.sesion,
                codigo_barras_detectado='999999999999',
            ).exists()
        )

        self.assertEqual(
            LogAuditoria.objects.count(),
            auditorias_antes,
        )

    def test_permite_alcanzar_exactamente_el_maximo(self):
        ConteoDetalle.objects.create(
            sesion=self.sesion,
            base_producto=self.base_producto,
            cantidad=MAX_CANTIDAD - 5,
            usuario=self.usuario,
        )

        respuesta = self.escanear(5)

        conteo = ConteoDetalle.objects.get(
            sesion=self.sesion,
            base_producto=self.base_producto,
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['cantidad'], MAX_CANTIDAD)
        self.assertEqual(conteo.cantidad, MAX_CANTIDAD)

    def test_rechaza_incremento_posterior_al_maximo(self):
        conteo = ConteoDetalle.objects.create(
            sesion=self.sesion,
            base_producto=self.base_producto,
            cantidad=MAX_CANTIDAD,
            usuario=self.usuario,
        )

        auditorias_antes = LogAuditoria.objects.count()

        respuesta = self.escanear(1)

        conteo.refresh_from_db()

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(conteo.cantidad, MAX_CANTIDAD)

        self.assertEqual(
            LogAuditoria.objects.count(),
            auditorias_antes,
        )

    def test_rechaza_cantidades_invalidas_sin_crear_conteo(self):
        auditorias_antes = LogAuditoria.objects.count()

        for cantidad in [-1, True, 1.5, MAX_CANTIDAD + 1]:
            with self.subTest(cantidad=cantidad):
                respuesta = self.escanear(cantidad)

                self.assertEqual(respuesta.status_code, 400)

        self.assertFalse(
            ConteoDetalle.objects.filter(
                sesion=self.sesion,
                base_producto=self.base_producto,
            ).exists()
        )

        self.assertEqual(
            LogAuditoria.objects.count(),
            auditorias_antes,
        )
