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


User = get_user_model()


class ResolucionNovedadesUINT32Tests(TestCase):

    def setUp(self):
        self.usuario = User.objects.create_user(
            username='usuario_resolucion_uint32',
            password='clave_temporal_uint32',
        )

        self.client.force_login(self.usuario)

        self.base = BaseInventario.objects.create(
            nombre='Base resolución UINT32',
            creado_por=self.usuario,
        )

        self.subbase = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre='Subbase resolución UINT32',
            creado_por=self.usuario,
            excel_importado=True,
        )

        self.sesion = SesionInventario.objects.create(
            nombre='Sesión resolución UINT32',
            subbase=self.subbase,
            creado_por=self.usuario,
        )

        self.producto_existente = Producto.objects.create(
            codigo_barras='CODIGO-NOVEDAD-UINT32',
            descripcion='Producto maestro existente',
            stock_teorico=20,
        )

        self.novedad = Novedad.objects.create(
            sesion=self.sesion,
            usuario=self.usuario,
            producto_catalogo=self.producto_existente,
            codigo_barras_detectado='CODIGO-NOVEDAD-UINT32',
            descripcion_manual='Producto detectado en inventario',
            motivo='NO_EXISTE',
            cantidad=5,
        )

        self.url_asociar = reverse(
            'inventario:asociar_novedad',
            args=[self.novedad.id],
        )

        self.url_crear = reverse(
            'inventario:crear_desde_novedad',
            args=[self.novedad.id],
        )

    def test_asociar_novedad_invalida_revierte_toda_la_operacion(self):
        self.novedad.cantidad = 0
        self.novedad.save(update_fields=['cantidad'])

        productos_antes = Producto.objects.count()
        asociaciones_antes = BaseProducto.objects.count()
        conteos_antes = ConteoDetalle.objects.count()
        auditorias_antes = LogAuditoria.objects.count()

        respuesta = self.client.post(
            self.url_asociar,
            {
                'producto_id': self.producto_existente.id,
                'sesion_resolucion_id': self.sesion.id,
            },
        )

        self.novedad.refresh_from_db()

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(self.novedad.estado, 'PENDIENTE')

        self.assertEqual(Producto.objects.count(), productos_antes)
        self.assertEqual(BaseProducto.objects.count(), asociaciones_antes)
        self.assertEqual(ConteoDetalle.objects.count(), conteos_antes)
        self.assertEqual(LogAuditoria.objects.count(), auditorias_antes)

        self.assertFalse(
            BaseProducto.objects.filter(
                subbase=self.subbase,
                producto=self.producto_existente,
            ).exists()
        )

    def test_asociar_novedad_valida_registra_conteo_y_auditoria(self):
        respuesta = self.client.post(
            self.url_asociar,
            {
                'producto_id': self.producto_existente.id,
                'sesion_resolucion_id': self.sesion.id,
            },
        )

        self.novedad.refresh_from_db()

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.novedad.estado, 'ASOCIADA')

        asociacion = BaseProducto.objects.get(
            subbase=self.subbase,
            producto=self.producto_existente,
        )

        self.assertEqual(asociacion.stock_teorico, 5)

        self.assertFalse(
            ConteoDetalle.objects.filter(
                sesion=self.sesion,
                base_producto=asociacion,
            ).exists()
        )

        self.assertTrue(
            LogAuditoria.objects.filter(
                accion='AJUSTE',
                subbase=self.subbase,
                modelo='Producto',
            ).exists()
        )

    def test_bloquear_creacion_de_producto_desde_novedad(self):
        productos_antes = Producto.objects.count()
        asociaciones_antes = BaseProducto.objects.count()
        conteos_antes = ConteoDetalle.objects.count()
        auditorias_antes = LogAuditoria.objects.count()

        respuesta = self.client.post(
            self.url_crear,
            {
                'descripcion': 'Producto que no debe crearse',
                'stock_teorico': '10',
            },
        )

        self.novedad.refresh_from_db()

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.novedad.estado, 'PENDIENTE')

        self.assertEqual(Producto.objects.count(), productos_antes)
        self.assertEqual(BaseProducto.objects.count(), asociaciones_antes)
        self.assertEqual(ConteoDetalle.objects.count(), conteos_antes)
        self.assertEqual(LogAuditoria.objects.count(), auditorias_antes)

        self.assertFalse(
            BaseProducto.objects.filter(
                subbase=self.subbase,
                codigo_barras='CODIGO-NOVEDAD-UINT32',
            ).exists()
        )