from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventario.models import (
    Bodega,
    BaseInventario,
    LogAuditoria,
)

User = get_user_model()


class BodegaCatalogoTests(TestCase):

    def setUp(self):
        self.administrador = User.objects.create_user(
            username="admin_bodegas_prueba",
            password="clave_temporal",
            is_staff=True,
            is_active=True,
        )

        self.operario = User.objects.create_user(
            username="operario_bodegas_prueba",
            password="clave_temporal",
            is_staff=False,
            is_active=True,
        )

        self.bodega = Bodega.objects.create(
            nombre="Bodega Principal",
            sigla="BP",
            activa=True,
        )

    def iniciar_sesion(self, usuario):
        self.client.force_login(usuario)

    def test_administrador_puede_ver_catalogo(self):
        self.iniciar_sesion(self.administrador)

        respuesta = self.client.get(
            reverse("inventario:lista_bodegas")
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Bodega Principal")

    def test_administrador_puede_crear_bodega_y_registrar_auditoria(self):
        self.iniciar_sesion(self.administrador)

        respuesta = self.client.post(
            reverse("inventario:crear_bodega"),
            {
                "nombre": "Bodega Secundaria",
                "sigla": "BS",
            },
        )

        self.assertEqual(respuesta.status_code, 302)

        bodega = Bodega.objects.get(sigla="BS")

        self.assertEqual(bodega.nombre, "Bodega Secundaria")
        self.assertTrue(bodega.activa)

        self.assertTrue(
            LogAuditoria.objects.filter(
                usuario=self.administrador,
                accion="CREAR",
                modelo="Bodega",
                objeto_id=str(bodega.pk),
            ).exists()
        )

    def test_no_permitir_sigla_duplicada_sin_distinguir_mayusculas(self):
        self.iniciar_sesion(self.administrador)

        respuesta = self.client.post(
            reverse("inventario:crear_bodega"),
            {
                "nombre": "Otra bodega",
                "sigla": "bp",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Bodega.objects.count(), 1)

    def test_administrador_puede_editar_bodega_y_auditar(self):
        self.iniciar_sesion(self.administrador)

        respuesta = self.client.post(
            reverse(
                "inventario:editar_bodega",
                args=[self.bodega.pk],
            ),
            {
                "nombre": "Bodega Actualizada",
                "sigla": "BA",
            },
        )

        self.assertEqual(respuesta.status_code, 302)

        self.bodega.refresh_from_db()

        self.assertEqual(self.bodega.nombre, "Bodega Actualizada")
        self.assertEqual(self.bodega.sigla, "BA")

        self.assertTrue(
            LogAuditoria.objects.filter(
                usuario=self.administrador,
                accion="MODIFICAR",
                modelo="Bodega",
                objeto_id=str(self.bodega.pk),
            ).exists()
        )

    def test_desactivar_bodega_no_elimina_inventarios_historicos(self):
        base = BaseInventario.objects.create(
            nombre="Inventario historico",
            bodega=self.bodega,
            creado_por=self.operario,
        )

        self.iniciar_sesion(self.administrador)

        respuesta = self.client.post(
            reverse(
                "inventario:cambiar_estado_bodega",
                args=[self.bodega.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)

        self.bodega.refresh_from_db()
        base.refresh_from_db()

        self.assertFalse(self.bodega.activa)
        self.assertEqual(base.bodega_id, self.bodega.pk)
        self.assertTrue(
            BaseInventario.objects.filter(pk=base.pk).exists()
        )

        self.assertTrue(
            LogAuditoria.objects.filter(
                usuario=self.administrador,
                accion="MODIFICAR",
                modelo="Bodega",
                objeto_id=str(self.bodega.pk),
            ).exists()
        )

    def test_operario_no_puede_administrar_catalogo(self):
        self.iniciar_sesion(self.operario)

        respuesta_lista = self.client.get(
            reverse("inventario:lista_bodegas")
        )

        respuesta_crear = self.client.post(
            reverse("inventario:crear_bodega"),
            {
                "nombre": "Bodega No Autorizada",
                "sigla": "BNA",
            },
        )

        respuesta_editar = self.client.post(
            reverse(
                "inventario:editar_bodega",
                args=[self.bodega.pk],
            ),
            {
                "nombre": "Nombre Modificado",
                "sigla": "NM",
            },
        )

        respuesta_estado = self.client.post(
            reverse(
                "inventario:cambiar_estado_bodega",
                args=[self.bodega.pk],
            )
        )

        self.assertEqual(respuesta_lista.status_code, 302)
        self.assertEqual(respuesta_crear.status_code, 302)
        self.assertEqual(respuesta_editar.status_code, 302)
        self.assertEqual(respuesta_estado.status_code, 302)

        self.assertEqual(Bodega.objects.count(), 1)

        self.bodega.refresh_from_db()

        self.assertEqual(self.bodega.nombre, "Bodega Principal")
        self.assertEqual(self.bodega.sigla, "BP")
        self.assertTrue(self.bodega.activa)

    def test_no_permitir_dos_inventarios_abiertos_en_una_bodega(self):
        self.iniciar_sesion(self.operario)

        primera_respuesta = self.client.post(
            reverse("inventario:crear_base_inventario"),
            {"bodega_id": self.bodega.pk},
        )

        self.assertEqual(primera_respuesta.status_code, 302)

        primera_base = BaseInventario.objects.get(
            bodega=self.bodega
        )

        self.assertEqual(primera_base.estado, "ACTIVA")
        self.assertIsNone(primera_base.fecha_cierre)

        segunda_respuesta = self.client.post(
            reverse("inventario:crear_base_inventario"),
            {"bodega_id": self.bodega.pk},
        )

        self.assertEqual(segunda_respuesta.status_code, 302)

        self.assertEqual(
            BaseInventario.objects.filter(
                bodega=self.bodega
            ).count(),
            1,
        )

    def test_permitir_reutilizar_bodega_despues_del_cierre(self):
        primera_base = BaseInventario.objects.create(
            nombre="Inventario anterior",
            bodega=self.bodega,
            creado_por=self.operario,
            estado="CERRADA",
            fecha_cierre=timezone.now(),
        )

        self.iniciar_sesion(self.operario)

        respuesta = self.client.post(
            reverse("inventario:crear_base_inventario"),
            {"bodega_id": self.bodega.pk},
        )

        self.assertEqual(respuesta.status_code, 302)

        bases = BaseInventario.objects.filter(
            bodega=self.bodega
        ).order_by("pk")

        self.assertEqual(bases.count(), 2)

        primera_base.refresh_from_db()

        self.assertEqual(primera_base.estado, "CERRADA")
        self.assertIsNotNone(primera_base.fecha_cierre)

        nueva_base = bases.order_by("-pk").first()

        self.assertNotEqual(nueva_base.pk, primera_base.pk)
        self.assertEqual(nueva_base.estado, "ACTIVA")
        self.assertIsNone(nueva_base.fecha_cierre)
        self.assertEqual(nueva_base.bodega_id, self.bodega.pk)

    def test_no_permitir_abrir_inventario_con_bodega_inactiva(self):
        self.bodega.activa = False
        self.bodega.save(update_fields=["activa"])

        self.iniciar_sesion(self.operario)

        respuesta = self.client.post(
            reverse("inventario:crear_base_inventario"),
            {"bodega_id": self.bodega.pk},
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(
            BaseInventario.objects.filter(
                bodega=self.bodega
            ).exists()
        )
