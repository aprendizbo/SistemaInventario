from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventario.models import LogAuditoria


User = get_user_model()


class AdministracionUsuariosTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_pruebas",
            password="ClaveAdmin123!",
            is_staff=True,
        )

        self.operario = User.objects.create_user(
            username="operario_pruebas",
            password="ClaveOperario123!",
            is_staff=False,
        )

    def iniciar_sesion_admin(self):
        self.client.force_login(self.admin)

    def test_admin_puede_listar_usuarios(self):
        self.iniciar_sesion_admin()

        respuesta = self.client.get(
            reverse("inventario:lista_usuarios")
        )

        self.assertEqual(respuesta.status_code, 200)

    def test_operario_no_puede_listar_usuarios(self):
        self.client.force_login(self.operario)

        respuesta = self.client.get(
            reverse("inventario:lista_usuarios")
        )

        self.assertEqual(respuesta.status_code, 302)

    def test_operario_no_puede_crear_usuarios(self):
        self.client.force_login(self.operario)

        respuesta = self.client.post(
            reverse("inventario:crear_usuario"),
            {
                "username": "nuevo_usuario",
                "password": "ClaveNueva123!",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(
            User.objects.filter(username="nuevo_usuario").exists()
        )

    def test_admin_puede_crear_usuario_y_registra_auditoria(self):
        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse("inventario:crear_usuario"),
            {
                "username": "usuario_nuevo",
                "first_name": "Usuario",
                "last_name": "Nuevo",
                "password": "ClaveNueva123!",
            },
        )

        self.assertEqual(respuesta.status_code, 302)

        nuevo = User.objects.get(username="usuario_nuevo")

        self.assertTrue(nuevo.check_password("ClaveNueva123!"))
        self.assertFalse(nuevo.is_staff)
        self.assertFalse(nuevo.is_superuser)
        self.assertTrue(nuevo.is_active)

        registro = LogAuditoria.objects.get(
            modelo="User",
            objeto_id=str(nuevo.id),
            accion="CREAR",
        )

        self.assertEqual(registro.usuario, self.admin)

    def test_admin_puede_cambiar_password_y_registra_auditoria(self):
        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse(
                "inventario:cambiar_password_usuario",
                args=[self.operario.id],
            ),
            {"password": "NuevaClave456!"},
        )

        self.assertEqual(respuesta.status_code, 302)

        self.operario.refresh_from_db()
        self.assertTrue(self.operario.check_password("NuevaClave456!"))

        self.assertTrue(
            LogAuditoria.objects.filter(
                modelo="User",
                objeto_id=str(self.operario.id),
                accion="MODIFICAR",
                descripcion__contains="Restablecimiento de contraseña",
            ).exists()
        )

    def test_no_permite_cambiar_el_propio_rol(self):
        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse(
                "inventario:cambiar_rol_usuario",
                args=[self.admin.id],
            ),
            {"rol": "operario"},
        )

        self.assertEqual(respuesta.status_code, 400)

        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_staff)

    def test_no_permite_desactivar_la_propia_cuenta(self):
        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse(
                "inventario:toggle_usuario",
                args=[self.admin.id],
            )
        )

        self.assertEqual(respuesta.status_code, 400)

        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_operario_no_puede_cambiar_roles(self):
        self.client.force_login(self.operario)

        respuesta = self.client.post(
            reverse(
                "inventario:cambiar_rol_usuario",
                args=[self.admin.id],
            ),
            {"rol": "operario"},
        )

        self.assertEqual(respuesta.status_code, 403)

    def test_operario_no_puede_cambiar_estado(self):
        self.client.force_login(self.operario)

        respuesta = self.client.post(
            reverse(
                "inventario:toggle_usuario",
                args=[self.admin.id],
            )
        )

        self.assertEqual(respuesta.status_code, 403)

    def test_admin_puede_cambiar_rol_de_otro_usuario(self):
        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse(
                "inventario:cambiar_rol_usuario",
                args=[self.operario.id],
            ),
            {"rol": "admin"},
        )

        self.assertEqual(respuesta.status_code, 200)

        self.operario.refresh_from_db()
        self.assertTrue(self.operario.is_staff)

        self.assertTrue(
            LogAuditoria.objects.filter(
                modelo="User",
                objeto_id=str(self.operario.id),
                accion="MODIFICAR",
                descripcion__contains="Cambio de rol",
            ).exists()
        )

    def test_admin_puede_cambiar_estado_de_otro_usuario(self):
        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse(
                "inventario:toggle_usuario",
                args=[self.operario.id],
            )
        )

        self.assertEqual(respuesta.status_code, 200)

        self.operario.refresh_from_db()
        self.assertFalse(self.operario.is_active)

        self.assertTrue(
            LogAuditoria.objects.filter(
                modelo="User",
                objeto_id=str(self.operario.id),
                accion="MODIFICAR",
                descripcion__contains="estado del usuario",
            ).exists()
        )

    def test_no_permite_cambiar_rol_de_superusuario(self):
        superusuario = User.objects.create_user(
            username="superusuario_protegido",
            password="ClaveSuper123!",
            is_staff=True,
            is_superuser=True,
        )

        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse(
                "inventario:cambiar_rol_usuario",
                args=[superusuario.id],
            ),
            {"rol": "operario"},
        )

        self.assertEqual(respuesta.status_code, 400)

        superusuario.refresh_from_db()
        self.assertTrue(superusuario.is_staff)
        self.assertTrue(superusuario.is_superuser)
        self.assertTrue(superusuario.is_active)

    def test_no_permite_desactivar_superusuario(self):
        superusuario = User.objects.create_user(
            username="superusuario_estado",
            password="ClaveSuper123!",
            is_staff=True,
            is_superuser=True,
        )

        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse(
                "inventario:toggle_usuario",
                args=[superusuario.id],
            )
        )

        self.assertEqual(respuesta.status_code, 400)

        superusuario.refresh_from_db()
        self.assertTrue(superusuario.is_active)
        self.assertTrue(superusuario.is_staff)
        self.assertTrue(superusuario.is_superuser)

    def test_cambiar_rol_no_altera_is_superuser(self):
        self.assertFalse(self.operario.is_superuser)

        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse(
                "inventario:cambiar_rol_usuario",
                args=[self.operario.id],
            ),
            {"rol": "admin"},
        )

        self.assertEqual(respuesta.status_code, 200)

        self.operario.refresh_from_db()
        self.assertTrue(self.operario.is_staff)
        self.assertFalse(self.operario.is_superuser)
