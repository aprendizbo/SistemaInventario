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


class DesbordamientoEscaneoTests(TestCase):

    def setUp(self):
        self.usuario = User.objects.create_user(
            username='usuario_uint32',
            password='clave_temporal_uint32',
        )

        self.client.force_login(self.usuario)

        self.base = BaseInventario.objects.create(
            nombre='Base de pruebas UINT32',
            creado_por=self.usuario,
        )

        self.subbase = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre='Subbase de pruebas UINT32',
            creado_por=self.usuario,
            excel_importado=True,
        )

        self.sesion = SesionInventario.objects.create(
            nombre='Sesión de pruebas UINT32',
            subbase=self.subbase,
            creado_por=self.usuario,
        )

        self.producto = Producto.objects.create(
            codigo_barras='770000000001',
            descripcion='Producto de prueba UINT32',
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

    def enviar_escaneo(self, codigo):
        return self.client.post(
            self.url,
            data=json.dumps({
                'codigo_barras': codigo,
                'sesion_id': self.sesion.id,
                'cantidad': 1,
            }),
            content_type='application/json',
        )

    def test_desbordamiento_conteo_no_modifica_cantidad_ni_auditoria(self):
        conteo = ConteoDetalle.objects.create(
            sesion=self.sesion,
            base_producto=self.base_producto,
            cantidad=MAX_CANTIDAD,
            usuario=self.usuario,
        )

        auditorias_antes = LogAuditoria.objects.count()

        respuesta = self.enviar_escaneo(
            self.producto.codigo_barras
        )

        conteo.refresh_from_db()

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(conteo.cantidad, MAX_CANTIDAD)
        self.assertEqual(
            LogAuditoria.objects.count(),
            auditorias_antes,
        )

        datos = respuesta.json()
        self.assertIn('máximo permitido', datos['message'])

    def test_desbordamiento_novedad_no_modifica_cantidad_ni_auditoria(self):
        novedad = Novedad.objects.create(
            sesion=self.sesion,
            usuario=self.usuario,
            codigo_barras_detectado='CODIGO-NO-REGISTRADO',
            motivo='NO_EXISTE',
            cantidad=MAX_CANTIDAD,
        )

        auditorias_antes = LogAuditoria.objects.count()

        respuesta = self.enviar_escaneo(
            'CODIGO-NO-REGISTRADO'
        )

        novedad.refresh_from_db()

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(novedad.cantidad, MAX_CANTIDAD)
        self.assertEqual(
            LogAuditoria.objects.count(),
            auditorias_antes,
        )

        datos = respuesta.json()
        self.assertIn('máximo permitido', datos['message'])