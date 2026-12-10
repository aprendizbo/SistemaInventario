from decimal import Decimal
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventario.models import (
    BaseInventario,
    SubBaseInventario,
    SesionInventario,
    Producto,
    BaseProducto,
    ConteoDetalle,
    LogAuditoria,
)


User = get_user_model()


class PermisosExportacionesTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_exportaciones",
            password="ClaveAdmin123!",
            is_staff=True,
        )

        self.operario_uno = User.objects.create_user(
            username="operario_export_uno",
            password="ClaveOperario123!",
            is_staff=False,
        )

        self.operario_dos = User.objects.create_user(
            username="operario_export_dos",
            password="ClaveOperario123!",
            is_staff=False,
        )

        self.base_uno, self.subbase_uno, self.sesion_uno = (
            self.crear_inventario(self.operario_uno, "770000000101")
        )

        self.base_dos, self.subbase_dos, self.sesion_dos = (
            self.crear_inventario(self.operario_dos, "770000000102")
        )

    def crear_inventario(self, usuario, codigo):

        fecha = timezone.now()

        base = BaseInventario.objects.create(
            nombre="Inventario compartido",
            creado_por=usuario,
            estado="CERRADA",
            fecha_cierre=fecha,
        )

        subbase = SubBaseInventario.objects.create(
            base_principal=base,
            nombre="Bodega principal",
            creado_por=usuario,
            estado="CERRADA",
            fecha_cierre=fecha,
            excel_importado=True,
            conciliacion_aplicada=True,
        )

        sesion = SesionInventario.objects.create(
            nombre="Conteo general",
            subbase=subbase,
            creado_por=usuario,
        )

        producto = Producto.objects.create(
            codigo_barras=codigo,
            numero_articulo=f"REF-{codigo}",
            descripcion=f"Producto {codigo}",
            stock_teorico=10,
        )

        base_producto = BaseProducto.objects.create(
            subbase=subbase,
            producto=producto,
            codigo_barras=codigo,
            numero_articulo=f"REF-{codigo}",
            descripcion=producto.descripcion,
            stock_teorico=10,
            precio_articulo=Decimal("125.5000"),
        )

        ConteoDetalle.objects.create(
            sesion=sesion,
            base_producto=base_producto,
            cantidad=12,
            usuario=usuario,
        )

        return base, subbase, sesion

    def iniciar_sesion(self, usuario):
        self.client.force_login(usuario)

    # -----------------------------------------------------
    # SELECCIÓN ADMINISTRATIVA DE BASES
    # -----------------------------------------------------

    def test_administrador_puede_ver_bases_de_todos(self):
        self.iniciar_sesion(self.admin)

        respuesta = self.client.get(
            reverse("inventario:seleccionar_base_exportar")
        )

        self.assertEqual(respuesta.status_code, 200)

        bases = list(respuesta.context["bases"])

        self.assertEqual(len(bases), 2)
        self.assertIn(self.base_uno, bases)
        self.assertIn(self.base_dos, bases)

    def test_operario_no_puede_seleccionar_bases_para_exportar(self):
        self.iniciar_sesion(self.operario_uno)

        respuesta = self.client.get(
            reverse("inventario:seleccionar_base_exportar")
        )

        self.assertEqual(respuesta.status_code, 302)

    # -----------------------------------------------------
    # EXPORTACIÓN EXCEL ADMINISTRATIVA
    # -----------------------------------------------------

    @patch(
        "inventario.views.reportes_exportaciones.generar_excel_base",
        return_value=b"excel-de-prueba",
    )
    def test_administrador_puede_exportar_base_de_otro_operario(
        self,
        generar_excel,
    ):
        self.iniciar_sesion(self.admin)

        respuesta = self.client.get(
            reverse(
                "inventario:exportar_base_excel",
                args=[self.base_dos.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        generar_excel.assert_called_once_with(self.base_dos)

        self.assertTrue(
            LogAuditoria.objects.filter(
                usuario=self.admin,
                modelo="BaseInventario",
                objeto_id=str(self.base_dos.pk),
                accion="EXPORTAR",
            ).exists()
        )

    def test_operario_no_puede_exportar_base_ajena_por_id(self):
        self.iniciar_sesion(self.operario_uno)

        respuesta = self.client.get(
            reverse(
                "inventario:exportar_base_excel",
                args=[self.base_dos.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)

    # -----------------------------------------------------
    # EXPORTACI?N EXCEL DIARIO DE SESIONES
    # -----------------------------------------------------

    def test_operario_no_puede_exportar_excel_diario(self):
        self.iniciar_sesion(self.operario_uno)

        respuesta = self.client.get(
            reverse(
                "inventario:exportar_excel_diario",
                args=[self.sesion_dos.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)

    def test_administrador_exporta_excel_diario_con_datos_aislados_y_totales(self):
        # Segundo producto de la subbase de la sesi?n que se exportar?.
        producto = Producto.objects.create(
            codigo_barras="770000000103",
            numero_articulo="REF-770000000103",
            descripcion="Producto de prueba faltante",
            stock_teorico=10,
        )

        base_producto = BaseProducto.objects.create(
            subbase=self.subbase_dos,
            producto=producto,
            codigo_barras="770000000103",
            numero_articulo="REF-770000000103",
            descripcion=producto.descripcion,
            stock_teorico=10,
            precio_articulo=Decimal("100.0000"),
        )

        ConteoDetalle.objects.create(
            sesion=self.sesion_dos,
            base_producto=base_producto,
            cantidad=7,
            usuario=self.operario_dos,
        )

        self.iniciar_sesion(self.admin)

        respuesta = self.client.get(
            reverse(
                "inventario:exportar_excel_diario",
                args=[self.sesion_dos.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            respuesta["Content-Type"],
        )
        self.assertIn(
            f"excel_diario_sesion_{self.sesion_dos.pk}.xlsx",
            respuesta["Content-Disposition"],
        )

        libro = load_workbook(
            BytesIO(respuesta.content),
            data_only=False,
        )
        hoja = libro.active

        # Verificar que se incluya una sola copia del logo azul oficial.
        ruta_logo = (
            Path(__file__).resolve().parent
            / "plantillas"
            / "logo_boccherini.png"
        )
        self.assertEqual(len(hoja._images), 1)
        self.assertEqual(
            hoja._images[0]._data(),
            ruta_logo.read_bytes(),
            "El Excel diario no contiene el logo azul oficial.",
        )

        # Metadatos de la sesi?n exportada.
        self.assertEqual(hoja["G7"].value, self.sesion_dos.nombre)
        self.assertEqual(hoja["B7"].value, self.base_dos.nombre)
        self.assertEqual(hoja["B8"].value, self.operario_dos.username)

        # Encabezados de la plantilla corporativa original.
        self.assertEqual(hoja["A10"].value, "Referencia")
        self.assertEqual(hoja["B10"].value, "Descripci\u00f3n")
        self.assertEqual(hoja["C10"].value, "Existencias")
        self.assertEqual(hoja["D10"].value, "F\u00edsico")
        self.assertEqual(hoja["E10"].value, "Costo (U)")
        self.assertEqual(hoja["F10"].value, "Unidades")
        self.assertEqual(hoja["G10"].value, "Valor")
        self.assertEqual(hoja["H10"].value, "Unidades")
        self.assertEqual(hoja["I10"].value, "Valor")

        # Solo aparecen productos contados en la sesi?n dos.
        filas = {
            hoja.cell(row=fila, column=1).value: fila
            for fila in (11, 12)
        }

        self.assertEqual(
            set(filas),
            {"REF-770000000102", "REF-770000000103"},
        )

        # No debe aparecer el producto de la otra sesi?n.
        referencias = {
            hoja.cell(row=fila, column=1).value
            for fila in range(11, 23)
        }
        self.assertNotIn("REF-770000000101", referencias)

        # Registro con sobrantes: existencias 10, fisico 12.
        fila_sobrante = filas["REF-770000000102"]

        self.assertEqual(hoja.cell(fila_sobrante, 3).value, 10)
        self.assertEqual(hoja.cell(fila_sobrante, 4).value, 12)
        self.assertEqual(hoja.cell(fila_sobrante, 5).value, 125.5)

        self.assertEqual(
            hoja.cell(fila_sobrante, 6).value,
            f"=MAX(C{fila_sobrante}-D{fila_sobrante},0)",
        )
        self.assertEqual(
            hoja.cell(fila_sobrante, 7).value,
            f"=-F{fila_sobrante}*E{fila_sobrante}",
        )
        self.assertEqual(
            hoja.cell(fila_sobrante, 8).value,
            f"=MAX(D{fila_sobrante}-C{fila_sobrante},0)",
        )
        self.assertEqual(
            hoja.cell(fila_sobrante, 9).value,
            f"=H{fila_sobrante}*E{fila_sobrante}",
        )

        # Registro con faltantes: existencias 10, fisico 7.
        fila_faltante = filas["REF-770000000103"]

        self.assertEqual(hoja.cell(fila_faltante, 3).value, 10)
        self.assertEqual(hoja.cell(fila_faltante, 4).value, 7)
        self.assertEqual(hoja.cell(fila_faltante, 5).value, 100)

        self.assertEqual(
            hoja.cell(fila_faltante, 6).value,
            f"=MAX(C{fila_faltante}-D{fila_faltante},0)",
        )
        self.assertEqual(
            hoja.cell(fila_faltante, 7).value,
            f"=-F{fila_faltante}*E{fila_faltante}",
        )
        self.assertEqual(
            hoja.cell(fila_faltante, 8).value,
            f"=MAX(D{fila_faltante}-C{fila_faltante},0)",
        )
        self.assertEqual(
            hoja.cell(fila_faltante, 9).value,
            f"=H{fila_faltante}*E{fila_faltante}",
        )

        # Totales mediante formulas sobre las doce filas originales.
        self.assertEqual(hoja["B23"].value, "TOTAL DIFERENCIAS")
        self.assertEqual(hoja["F23"].value, "=SUM(F11:F22)")
        self.assertEqual(hoja["G23"].value, "=SUM(G11:G22)")
        self.assertEqual(hoja["H23"].value, "=SUM(H11:H22)")
        self.assertEqual(hoja["I23"].value, "=SUM(I11:I22)")

        # Excel debe recalcular las formulas al abrir el archivo.
        self.assertEqual(libro.calculation.calcMode, "auto")
        self.assertTrue(libro.calculation.fullCalcOnLoad)
        self.assertTrue(libro.calculation.forceFullCalc)

        # Se conservan observaciones, firmas y combinaciones originales.
        self.assertEqual(hoja["A26"].value, "OBSERVACIONES Y RECOMENDACIONES")
        self.assertIn("A27:I30", {
            str(rango) for rango in hoja.merged_cells.ranges
        })
        self.assertEqual(hoja["B35"].value, "Firma \u00c1rea Encargada")
        self.assertEqual(
            hoja["E35"].value,
            "Firma Auditor\u00eda de Inventarios",
        )

        libro.close()

        # Auditor?a de la exportaci?n.
        self.assertTrue(
            LogAuditoria.objects.filter(
                usuario=self.admin,
                modelo="ConteoDetalle",
                objeto_id=str(self.sesion_dos.pk),
                accion="EXPORTAR",
            ).exists()
        )


    # -----------------------------------------------------

    def test_excel_diario_con_mas_de_doce_productos(self):
        # Agregar doce productos: junto al inicial, seran trece.
        for indice in range(1, 13):
            codigo = f"770000000{200 + indice}"

            producto = Producto.objects.create(
                codigo_barras=codigo,
                numero_articulo=f"REF-{codigo}",
                descripcion=f"ZZ Producto extra {indice:02d}",
                stock_teorico=10,
            )

            base_producto = BaseProducto.objects.create(
                subbase=self.subbase_dos,
                producto=producto,
                codigo_barras=codigo,
                numero_articulo=f"REF-{codigo}",
                descripcion=producto.descripcion,
                stock_teorico=10,
                precio_articulo=Decimal("10.0000"),
            )

            ConteoDetalle.objects.create(
                sesion=self.sesion_dos,
                base_producto=base_producto,
                cantidad=9,
                usuario=self.operario_dos,
            )

        self.iniciar_sesion(self.admin)

        respuesta = self.client.get(
            reverse(
                "inventario:exportar_excel_diario",
                args=[self.sesion_dos.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 200)

        libro = load_workbook(
            BytesIO(respuesta.content),
            data_only=False,
        )
        hoja = libro.active

        referencias = [
            hoja.cell(row=fila, column=1).value
            for fila in range(11, 24)
        ]

        self.assertEqual(len(referencias), 13)
        self.assertEqual(len(set(referencias)), 13)
        self.assertIn("REF-770000000212", referencias)

        self.assertEqual(
            hoja["A23"].value,
            "REF-770000000212",
        )

        # Las trece filas deben contener formulas de diferencias.
        for fila in range(11, 24):
            self.assertEqual(
                hoja.cell(fila, 6).value,
                f"=MAX(C{fila}-D{fila},0)",
            )
            self.assertEqual(
                hoja.cell(fila, 7).value,
                f"=-F{fila}*E{fila}",
            )
            self.assertEqual(
                hoja.cell(fila, 8).value,
                f"=MAX(D{fila}-C{fila},0)",
            )
            self.assertEqual(
                hoja.cell(fila, 9).value,
                f"=H{fila}*E{fila}",
            )

        # Los totales deben incluir las trece filas de productos.
        self.assertEqual(hoja["B24"].value, "TOTAL DIFERENCIAS")
        self.assertEqual(hoja["F24"].value, "=SUM(F11:F23)")
        self.assertEqual(hoja["G24"].value, "=SUM(G11:G23)")
        self.assertEqual(hoja["H24"].value, "=SUM(H11:H23)")
        self.assertEqual(hoja["I24"].value, "=SUM(I11:I23)")

        self.assertEqual(libro.calculation.calcMode, "auto")
        self.assertTrue(libro.calculation.fullCalcOnLoad)
        self.assertTrue(libro.calculation.forceFullCalc)

        self.assertEqual(
            hoja["A27"].value,
            "OBSERVACIONES Y RECOMENDACIONES",
        )
        self.assertIn(
            "A28:I31",
            {str(rango) for rango in hoja.merged_cells.ranges},
        )
        self.assertEqual(
            hoja["B36"].value,
            "Firma \u00c1rea Encargada",
        )
        self.assertEqual(
            hoja["E36"].value,
            "Firma Auditor\u00eda de Inventarios",
        )

        self.assertTrue(
            str(hoja.print_area).endswith("$A$1:$I$37"),
            msg=f"Area de impresion inesperada: {hoja.print_area}",
        )

        libro.close()

    # EXPORTACIÓN DESDE EL HISTORIAL
    # -----------------------------------------------------

    @patch(
        "inventario.views.reportes_exportaciones.generar_excel_base",
        return_value=b"excel-de-prueba",
    )
    def test_operario_puede_exportar_su_propio_historial(
        self,
        generar_excel,
    ):
        self.iniciar_sesion(self.operario_uno)

        respuesta = self.client.get(
            reverse(
                "inventario:exportar_base_excel_historial",
                args=[self.base_uno.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 200)
        generar_excel.assert_called_once_with(self.base_uno)

    def test_operario_no_puede_exportar_historial_ajeno_por_id(self):
        self.iniciar_sesion(self.operario_uno)

        respuesta = self.client.get(
            reverse(
                "inventario:exportar_base_excel_historial",
                args=[self.base_dos.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 404)

    @patch(
        "inventario.views.reportes_exportaciones.generar_excel_base",
        return_value=b"excel-de-prueba",
    )
    def test_administrador_puede_exportar_historial_ajeno(
        self,
        generar_excel,
    ):
        self.iniciar_sesion(self.admin)

        respuesta = self.client.get(
            reverse(
                "inventario:exportar_base_excel_historial",
                args=[self.base_dos.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 200)
        generar_excel.assert_called_once_with(self.base_dos)

    @patch(
        "inventario.views.reportes_exportaciones.generar_excel_base",
        return_value=b"excel-de-prueba",
    )
    def test_no_exportar_historial_si_subbase_no_tiene_fecha_cierre(
        self,
        generar_excel,
    ):
        self.subbase_uno.fecha_cierre = None
        self.subbase_uno.save(update_fields=["fecha_cierre"])

        self.iniciar_sesion(self.operario_uno)

        respuesta = self.client.get(
            reverse(
                "inventario:exportar_base_excel_historial",
                args=[self.base_uno.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)
        generar_excel.assert_not_called()

        self.assertFalse(
            LogAuditoria.objects.filter(
                usuario=self.operario_uno,
                modelo="BaseInventario",
                objeto_id=str(self.base_uno.pk),
                accion="EXPORTAR",
            ).exists()
        )