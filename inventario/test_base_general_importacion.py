from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from inventario.models import (
    BaseInventario,
    SubBaseInventario,
    Producto,
    BaseProducto,
    LogAuditoria,
)

User = get_user_model()


class BaseGeneralImportacionExportacionTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_importacion_catalogo",
            password="ClaveAdmin123!",
            is_staff=True,
        )

        self.operario = User.objects.create_user(
            username="operario_importacion_catalogo",
            password="ClaveOperario123!",
            is_staff=False,
        )

    def iniciar_sesion_admin(self):
        self.client.force_login(self.admin)

    def archivo_csv(self, contenido):
        return SimpleUploadedFile(
            "catalogo.csv",
            contenido.encode("utf-8-sig"),
            content_type="text/csv",
        )

    def crear_producto(self, codigo, estado="ACTIVO"):
        return Producto.objects.create(
            codigo_barras=codigo,
            numero_articulo="REF-ORIGINAL",
            descripcion="Descripcion original",
            stock_teorico=10,
            precio_articulo=Decimal("15000.0000"),
            estado=estado,
        )

    def test_importacion_crea_producto_maestro_y_auditoria(self):
        self.iniciar_sesion_admin()

        archivo = self.archivo_csv(
            "referenc\u00eda,descripci\u00f3n,c\u00f3digo de barras\n"
            "REF-001,Producto importado,770888000001\n"
        )

        respuesta = self.client.post(
            reverse("inventario:importar_base_general"),
            {"archivo_excel": archivo},
        )

        self.assertEqual(respuesta.status_code, 302)

        producto = Producto.objects.get(
            codigo_barras="770888000001"
        )

        self.assertEqual(producto.numero_articulo, "REF-001")
        self.assertEqual(producto.descripcion, "Producto importado")
        self.assertEqual(producto.estado, "ACTIVO")

        self.assertTrue(
            LogAuditoria.objects.filter(
                modelo="Producto",
                objeto_id=str(producto.pk),
                accion="CREAR",
                usuario=self.admin,
            ).exists()
        )

    def test_importacion_actualiza_sin_modificar_stock_ni_costo(self):
        producto = self.crear_producto("770888000002")

        base = BaseInventario.objects.create(
            nombre="Base prueba importacion",
            creado_por=self.admin,
        )

        subbase = SubBaseInventario.objects.create(
            base_principal=base,
            nombre="Subbase prueba importacion",
            creado_por=self.admin,
            excel_importado=True,
        )

        asociacion = BaseProducto.objects.create(
            subbase=subbase,
            producto=producto,
            codigo_barras=producto.codigo_barras,
            numero_articulo="REF-SUBBASE",
            descripcion="Producto en subbase",
            stock_teorico=35,
            precio_articulo=Decimal("12500.0000"),
        )

        self.iniciar_sesion_admin()

        archivo = self.archivo_csv(
            "referenc\u00eda,descripci\u00f3n,c\u00f3digo de barras\n"
            "REF-ACTUALIZADA,Descripcion actualizada,770888000002\n"
        )

        respuesta = self.client.post(
            reverse("inventario:importar_base_general"),
            {"archivo_excel": archivo},
        )

        self.assertEqual(respuesta.status_code, 302)

        producto.refresh_from_db()
        asociacion.refresh_from_db()

        self.assertEqual(
            producto.numero_articulo,
            "REF-ACTUALIZADA",
        )
        self.assertEqual(
            producto.descripcion,
            "Descripcion actualizada",
        )

        self.assertEqual(producto.stock_teorico, 10)
        self.assertEqual(
            producto.precio_articulo,
            Decimal("15000.0000"),
        )

        self.assertEqual(asociacion.stock_teorico, 35)
        self.assertEqual(
            asociacion.precio_articulo,
            Decimal("12500.0000"),
        )
        self.assertEqual(
            asociacion.numero_articulo,
            "REF-SUBBASE",
        )
        self.assertEqual(
            asociacion.descripcion,
            "Producto en subbase",
        )

        self.assertTrue(
            LogAuditoria.objects.filter(
                modelo="Producto",
                objeto_id=str(producto.pk),
                accion="MODIFICAR",
                usuario=self.admin,
            ).exists()
        )

    def test_importacion_rechaza_codigos_repetidos(self):
        self.iniciar_sesion_admin()

        archivo = self.archivo_csv(
            "referenc\u00eda,descripci\u00f3n,c\u00f3digo de barras\n"
            "REF-001,Producto uno,770888000003\n"
            "REF-002,Producto dos,770888000003\n"
        )

        respuesta = self.client.post(
            reverse("inventario:importar_base_general"),
            {"archivo_excel": archivo},
        )

        self.assertEqual(respuesta.status_code, 302)

        self.assertFalse(
            Producto.objects.filter(
                codigo_barras="770888000003"
            ).exists()
        )

    def test_fallo_de_auditoria_revierte_importacion(self):
        self.iniciar_sesion_admin()

        archivo = self.archivo_csv(
            "referenc\u00eda,descripci\u00f3n,c\u00f3digo de barras\n"
            "REF-004,Producto con fallo,770888000004\n"
        )

        with patch(
            "inventario.views.base_general_importacion."
            "_registrar_auditoria_maestro",
            side_effect=IntegrityError("Fallo simulado"),
        ):
            respuesta = self.client.post(
                reverse("inventario:importar_base_general"),
                {"archivo_excel": archivo},
            )

        self.assertEqual(respuesta.status_code, 302)

        self.assertFalse(
            Producto.objects.filter(
                codigo_barras="770888000004"
            ).exists()
        )

    def test_operario_no_puede_importar_ni_exportar(self):
        self.client.force_login(self.operario)

        archivo = self.archivo_csv(
            "referenc\u00eda,descripci\u00f3n,c\u00f3digo de barras\n"
            "REF-005,Producto no autorizado,770888000005\n"
        )

        respuesta_importacion = self.client.post(
            reverse("inventario:importar_base_general"),
            {"archivo_excel": archivo},
        )

        respuesta_exportacion = self.client.get(
            reverse("inventario:exportar_base_general")
        )

        self.assertEqual(respuesta_importacion.status_code, 302)
        self.assertEqual(respuesta_exportacion.status_code, 302)

        self.assertFalse(
            Producto.objects.filter(
                codigo_barras="770888000005"
            ).exists()
        )

    def test_exportacion_tiene_tres_columnas_e_incluye_archivados(self):
        activo = self.crear_producto(
            "770888000006",
            estado="ACTIVO",
        )

        archivado = self.crear_producto(
            "770888000007",
            estado="ARCHIVADO",
        )

        self.iniciar_sesion_admin()

        respuesta = self.client.get(
            reverse("inventario:exportar_base_general")
        )

        self.assertEqual(respuesta.status_code, 200)

        libro = load_workbook(
            BytesIO(respuesta.content),
            read_only=True,
            data_only=True,
        )

        hoja = libro.active

        encabezados = tuple(
            next(
                hoja.iter_rows(
                    min_row=1,
                    max_row=1,
                    values_only=True,
                )
            )
        )

        self.assertEqual(
            encabezados,
            (
                "Referencia",
                "Descripci\u00f3n",
                "C\u00f3digo de barras",
            ),
        )

        filas = list(
            hoja.iter_rows(
                min_row=2,
                values_only=True,
            )
        )

        codigos_exportados = {
            str(fila[2])
            for fila in filas
        }

        self.assertIn(activo.codigo_barras, codigos_exportados)
        self.assertIn(archivado.codigo_barras, codigos_exportados)

        self.assertTrue(
            LogAuditoria.objects.filter(
                modelo="Producto",
                accion="EXPORTAR",
                usuario=self.admin,
            ).exists()
        )

        libro.close()