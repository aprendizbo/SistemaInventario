from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connections
from django.test import Client, TransactionTestCase
from django.urls import reverse

from inventario.models import Bodega, BaseInventario


User = get_user_model()


class BodegaAperturaConcurrenteTests(TransactionTestCase):

    reset_sequences = True

    def setUp(self):
        self.usuario = User.objects.create_user(
            username="operario_bodega_concurrente",
            password="clave_temporal",
            is_active=True,
            is_staff=False,
        )

        self.bodega = Bodega.objects.create(
            nombre="Bodega Concurrencia",
            sigla="BC",
            activa=True,
        )

    def abrir_inventario_simultaneamente(self, barrera):
        close_old_connections()

        try:
            cliente = Client()
            cliente.force_login(self.usuario)

            barrera.wait(timeout=20)

            return cliente.post(
                reverse("inventario:crear_base_inventario"),
                data={"bodega_id": self.bodega.pk},
            )

        finally:
            connections.close_all()

    def test_dos_aperturas_simultaneas_crean_un_solo_inventario(self):
        barrera = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuro_1 = executor.submit(
                self.abrir_inventario_simultaneamente,
                barrera,
            )

            futuro_2 = executor.submit(
                self.abrir_inventario_simultaneamente,
                barrera,
            )

            respuesta_1 = futuro_1.result(timeout=60)
            respuesta_2 = futuro_2.result(timeout=60)

        self.assertEqual(respuesta_1.status_code, 302)
        self.assertEqual(respuesta_2.status_code, 302)

        inventarios = BaseInventario.objects.filter(
            bodega=self.bodega,
        )

        inventarios_abiertos = inventarios.filter(
            estado="ACTIVA",
            fecha_cierre__isnull=True,
        )

        self.assertEqual(inventarios.count(), 1)
        self.assertEqual(inventarios_abiertos.count(), 1)

        inventario = inventarios.get()

        self.assertEqual(inventario.creado_por, self.usuario)
        self.assertEqual(inventario.bodega_id, self.bodega.pk)
        self.assertEqual(inventario.estado, "ACTIVA")
        self.assertIsNone(inventario.fecha_cierre)

        self.bodega.refresh_from_db()
        self.assertTrue(self.bodega.activa)
