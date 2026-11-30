from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse

from inventario.models import LogAuditoria, Producto
from inventario.views.base_general_soporte import _es_conflicto_codigo_barras_activo


User = get_user_model()


class BaseGeneralTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_base_general",
            password="ClaveAdmin123!",
            is_staff=True,
        )
        self.operario = User.objects.create_user(
            username="operario_base_general",
            password="ClaveOperario123!",
            is_staff=False,
        )

    def iniciar_sesion_admin(self):
        self.client.force_login(self.admin)

    def crear_producto(self, codigo="770123456789", estado="ACTIVO"):
        return Producto.objects.create(
            codigo_barras=codigo,
            numero_articulo=f"ART-{codigo}",
            descripcion=f"Producto {codigo}",
            stock_teorico=10,
            precio_articulo=Decimal("15000.0000"),
            estado=estado,
        )

    def datos_producto(self, codigo="770987654321", descripcion="Producto nuevo"):
        return {
            "codigo_barras": codigo,
            "numero_articulo": f"ART-{codigo}",
            "descripcion": descripcion,
            "stock_teorico": "25",
            "precio_articulo": "18500.0000",
        }

    def assert_auditoria(self, producto, accion):
        registro = LogAuditoria.objects.get(
            modelo="Producto",
            objeto_id=str(producto.pk),
            accion=accion,
        )
        self.assertEqual(registro.usuario, self.admin)
        return registro

    def test_administrador_puede_listar_base_general(self):
        self.iniciar_sesion_admin()
        respuesta = self.client.get(reverse("inventario:lista_base_general"))
        self.assertEqual(respuesta.status_code, 200)

    def test_operario_no_puede_listar_base_general(self):
        self.client.force_login(self.operario)
        respuesta = self.client.get(reverse("inventario:lista_base_general"))
        self.assertEqual(respuesta.status_code, 302)

    def test_listado_filtra_por_estado_y_texto(self):
        activo = self.crear_producto("770100", "ACTIVO")
        archivado = self.crear_producto("770200", "ARCHIVADO")
        self.iniciar_sesion_admin()

        respuesta = self.client.get(
            reverse("inventario:lista_base_general"),
            {"estado": "ARCHIVADO", "q": "770200"},
        )

        self.assertEqual(respuesta.status_code, 200)
        productos = list(respuesta.context["page_obj"].object_list)
        self.assertEqual(productos, [archivado])
        self.assertNotIn(activo, productos)
        self.assertEqual(respuesta.context["total_activos"], 1)
        self.assertEqual(respuesta.context["total_archivados"], 1)

    def test_administrador_puede_crear_producto_y_registra_auditoria(self):
        self.iniciar_sesion_admin()
        respuesta = self.client.post(
            reverse("inventario:crear_producto_maestro"),
            self.datos_producto(),
        )

        self.assertEqual(respuesta.status_code, 302)
        producto = Producto.objects.get(codigo_barras="770987654321")
        self.assertEqual(producto.estado, "ACTIVO")
        self.assert_auditoria(producto, "CREAR")

    def test_operario_no_puede_crear_producto(self):
        self.client.force_login(self.operario)
        respuesta = self.client.post(
            reverse("inventario:crear_producto_maestro"),
            self.datos_producto(),
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(
            Producto.objects.filter(codigo_barras="770987654321").exists()
        )
        self.assertFalse(LogAuditoria.objects.filter(modelo="Producto").exists())

    def test_no_permite_crear_codigo_activo_duplicado(self):
        self.crear_producto("770987654321")
        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse("inventario:crear_producto_maestro"),
            self.datos_producto(),
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            Producto.objects.filter(codigo_barras="770987654321").count(),
            1,
        )
        self.assertFalse(LogAuditoria.objects.filter(modelo="Producto").exists())

    def test_administrador_puede_editar_producto_y_registra_auditoria(self):
        producto = self.crear_producto()
        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse("inventario:editar_producto_maestro", args=[producto.pk]),
            self.datos_producto("770987654320", "Descripción actualizada"),
        )

        self.assertEqual(respuesta.status_code, 302)
        producto.refresh_from_db()
        self.assertEqual(producto.codigo_barras, "770987654320")
        self.assertEqual(producto.descripcion, "Descripción actualizada")
        self.assert_auditoria(producto, "MODIFICAR")

    def test_no_permite_editar_con_codigo_activo_duplicado(self):
        producto = self.crear_producto("770100")
        self.crear_producto("770200")
        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse("inventario:editar_producto_maestro", args=[producto.pk]),
            self.datos_producto("770200", "Cambio no permitido"),
        )

        self.assertEqual(respuesta.status_code, 200)
        producto.refresh_from_db()
        self.assertEqual(producto.codigo_barras, "770100")
        self.assertFalse(LogAuditoria.objects.filter(modelo="Producto").exists())

    def test_administrador_puede_archivar_y_reactivar_producto(self):
        producto = self.crear_producto()
        self.iniciar_sesion_admin()
        url = reverse(
            "inventario:cambiar_estado_producto_maestro",
            args=[producto.pk],
        )

        respuesta_archivo = self.client.post(url)
        self.assertEqual(respuesta_archivo.status_code, 302)
        producto.refresh_from_db()
        self.assertEqual(producto.estado, "ARCHIVADO")
        self.assert_auditoria(producto, "MODIFICAR")

        respuesta_reactivacion = self.client.post(url)
        self.assertEqual(respuesta_reactivacion.status_code, 302)
        producto.refresh_from_db()
        self.assertEqual(producto.estado, "ACTIVO")
        self.assertEqual(
            LogAuditoria.objects.filter(
                modelo="Producto",
                objeto_id=str(producto.pk),
                accion="MODIFICAR",
            ).count(),
            2,
        )

    def test_no_permite_reactivar_si_otro_producto_usa_el_codigo(self):
        archivado = self.crear_producto("770300", "ARCHIVADO")
        self.crear_producto("770300", "ACTIVO")
        self.iniciar_sesion_admin()

        respuesta = self.client.post(
            reverse(
                "inventario:cambiar_estado_producto_maestro",
                args=[archivado.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)
        archivado.refresh_from_db()
        self.assertEqual(archivado.estado, "ARCHIVADO")
        self.assertFalse(
            LogAuditoria.objects.filter(
                modelo="Producto",
                objeto_id=str(archivado.pk),
            ).exists()
        )

    def test_operario_no_puede_cambiar_estado_producto(self):
        producto = self.crear_producto()
        self.client.force_login(self.operario)

        respuesta = self.client.post(
            reverse(
                "inventario:cambiar_estado_producto_maestro",
                args=[producto.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)
        producto.refresh_from_db()
        self.assertEqual(producto.estado, "ACTIVO")

    def test_fallo_de_auditoria_revierte_creacion(self):
        self.iniciar_sesion_admin()

        with patch(
            "inventario.views.base_general_soporte.LogAuditoria.objects.create",
            side_effect=IntegrityError("Fallo simulado de auditor?a"),
        ):
            with self.assertRaises(IntegrityError):
                self.client.post(
                    reverse("inventario:crear_producto_maestro"),
                    self.datos_producto(),
                )

        self.assertFalse(
            Producto.objects.filter(codigo_barras="770987654321").exists()
        )

    def test_fallo_de_auditoria_revierte_edicion(self):
        producto = self.crear_producto()
        self.iniciar_sesion_admin()

        with patch(
            "inventario.views.base_general_soporte.LogAuditoria.objects.create",
            side_effect=IntegrityError("Fallo simulado de auditor?a"),
        ):
            with self.assertRaises(IntegrityError):
                self.client.post(
                    reverse(
                        "inventario:editar_producto_maestro",
                        args=[producto.pk],
                    ),
                    self.datos_producto(
                        "770987654320",
                        "Cambio que debe revertirse",
                    ),
                )

        producto.refresh_from_db()
        self.assertEqual(producto.codigo_barras, "770123456789")
        self.assertEqual(producto.descripcion, "Producto 770123456789")

    def test_fallo_de_auditoria_revierte_cambio_de_estado(self):
        producto = self.crear_producto()
        self.iniciar_sesion_admin()

        with patch(
            "inventario.views.base_general_soporte.LogAuditoria.objects.create",
            side_effect=IntegrityError("Fallo simulado de auditor?a"),
        ):
            with self.assertRaises(IntegrityError):
                self.client.post(
                    reverse(
                        "inventario:cambiar_estado_producto_maestro",
                        args=[producto.pk],
                    )
                )

        producto.refresh_from_db()
        self.assertEqual(producto.estado, "ACTIVO")


    def test_detecta_duplicado_del_indice_codigo_barras_activo(self):
        error = IntegrityError(
            1062,
            "Duplicate entry '770100' for key 'codigo_barras_activo'",
        )

        self.assertTrue(
            _es_conflicto_codigo_barras_activo(error)
        )

    def test_no_confunde_duplicado_de_otro_indice(self):
        error = IntegrityError(
            1062,
            "Duplicate entry 'X' for key 'otro_indice'",
        )

        self.assertFalse(
            _es_conflicto_codigo_barras_activo(error)
        )

    def test_no_confunde_otros_errores_de_integridad(self):
        error = IntegrityError(
            1048,
            "Column cannot be null",
        )

        self.assertFalse(
            _es_conflicto_codigo_barras_activo(error)
        )

    def test_no_confunde_error_de_auditoria(self):
        error = IntegrityError("Fallo simulado de auditor?a")

        self.assertFalse(
            _es_conflicto_codigo_barras_activo(error)
        )

    def test_detecta_duplicado_en_excepcion_encadenada(self):
        error_externo = IntegrityError("Error externo")
        error_interno = IntegrityError(
            1062,
            "Duplicate entry '770100' for key 'codigo_barras_activo'",
        )
        error_externo.__cause__ = error_interno

        self.assertTrue(
            _es_conflicto_codigo_barras_activo(error_externo)
        )

    def test_creacion_propaga_errores_de_integridad_ajenos_al_codigo(self):
        self.iniciar_sesion_admin()

        with patch(
            "inventario.models.Producto.save",
            side_effect=IntegrityError(
                1452,
                "Cannot add or update a child row",
            ),
        ):
            with self.assertRaises(IntegrityError):
                self.client.post(
                    reverse("inventario:crear_producto_maestro"),
                    self.datos_producto(),
                )

        self.assertFalse(
            Producto.objects.filter(
                codigo_barras="770987654321"
            ).exists()
        )

    def test_edicion_propaga_errores_de_integridad_ajenos_al_codigo(self):
        producto = self.crear_producto()
        descripcion_original = producto.descripcion
        self.iniciar_sesion_admin()

        with patch(
            "inventario.models.Producto.save",
            side_effect=IntegrityError(
                1452,
                "Cannot add or update a child row",
            ),
        ):
            with self.assertRaises(IntegrityError):
                self.client.post(
                    reverse(
                        "inventario:editar_producto_maestro",
                        args=[producto.pk],
                    ),
                    self.datos_producto(
                        producto.codigo_barras,
                        "Descripción que no debe guardarse",
                    ),
                )

        producto.refresh_from_db()
        self.assertEqual(producto.descripcion, descripcion_original)

    def test_cambio_estado_propaga_errores_de_integridad_ajenos_al_codigo(self):
        producto = self.crear_producto()
        self.iniciar_sesion_admin()

        with patch(
            "inventario.models.Producto.save",
            side_effect=IntegrityError(
                1452,
                "Cannot add or update a child row",
            ),
        ):
            with self.assertRaises(IntegrityError):
                self.client.post(
                    reverse(
                        "inventario:cambiar_estado_producto_maestro",
                        args=[producto.pk],
                    )
                )

        producto.refresh_from_db()
        self.assertEqual(producto.estado, "ACTIVO")
