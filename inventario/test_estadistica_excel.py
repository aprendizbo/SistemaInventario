from io import BytesIO

from django.test import SimpleTestCase
from openpyxl import load_workbook

from inventario.services.reportes import estadistica_excel as servicio


class GeneradorExcelEstadisticoTests(SimpleTestCase):

    def crear_datos(self, nombre="BODEGA PRUEBA", cantidad=3, sigla=None):
        productos = []

        for indice in range(1, cantidad + 1):
            productos.append({
                "numero_articulo": f"ART-{indice:04d}",
                "codigo_barras": f"770000000{indice:04d}",
                "descripcion": f"PRODUCTO DE PRUEBA {indice}",
                "existencias": 10,
                "fisico": 10,
                "costo_unitario": 1000,
            })

        return {
            "nombre": nombre,
            "sigla": sigla or nombre,
            "responsable": "PRUEBA AUTOMATIZADA",
            "area": "PRUEBAS",
            "productos": productos,
        }

    def abrir_resultado(self, reportes):
        resultado = servicio.generar_excel_estadistico(reportes)

        self.assertIsInstance(resultado, BytesIO)

        resultado.seek(0)
        return load_workbook(resultado, data_only=False)

    def test_valores_monetarios_conservan_el_signo(self):
        datos = self.crear_datos(cantidad=2)

        # Primer producto: faltan 5 unidades.
        datos["productos"][0]["fisico"] = 5

        # Segundo producto: sobran 5 unidades.
        datos["productos"][1]["fisico"] = 15

        wb = self.abrir_resultado([datos])
        ws = wb["BODEGA PRUEBA"]

        fila_total = servicio._buscar_fila(
            ws,
            "TOTAL DIFERENCIAS",
        )

        self.assertEqual(
            ws["G10"].value,
            '=IF(E10<D10,E10-D10,"")',
        )
        self.assertEqual(
            ws["H10"].value,
            '=IF(E10<D10,(E10-D10)*F10,"")',
        )

        self.assertEqual(
            ws["I11"].value,
            '=IF(E11>D11,E11-D11,"")',
        )
        self.assertEqual(
            ws["J11"].value,
            '=IF(E11>D11,(E11-D11)*F11,"")',
        )

        self.assertEqual(
            ws[f"H{fila_total}"].value,
            "=SUM(H10:H11)",
        )
        self.assertEqual(
            ws[f"J{fila_total}"].value,
            "=SUM(J10:J11)",
        )

    def test_una_bodega_genera_un_libro_consolidado(self):
        wb = self.abrir_resultado([
            self.crear_datos("PUNTO DE VENTA", 5, "PV")
        ])

        self.assertEqual(
            wb.sheetnames,
            ["PV", "CONSOLIDADO"],
        )

        self.assertEqual(wb["PV"]["B10"].value, "ART-0001")
        self.assertEqual(wb["PV"]["A14"].value, 5)

        self.assertEqual(
            wb["PV"]["G10"].value,
            '=IF(E10<D10,E10-D10,"")',
        )

        self.assertEqual(
            wb["CONSOLIDADO"]["B3"].value,
            "='PV'!O10",
        )

    def test_varias_bodegas_generan_un_solo_libro(self):
        reportes = [
            self.crear_datos("PUNTO DE VENTA", 3, "PV"),
            self.crear_datos("BODEGA PRINCIPAL", 4, "BP"),
            self.crear_datos("BODEGA SECUNDARIA", 2, "BS"),
        ]

        wb = self.abrir_resultado(reportes)

        self.assertEqual(
            wb.sheetnames,
            ["PV", "BP", "BS", "CONSOLIDADO"],
        )

        self.assertEqual(wb["PV"]["A10"].value, 1)
        self.assertEqual(wb["BP"]["A10"].value, 1)
        self.assertEqual(wb["BS"]["A10"].value, 1)

        self.assertEqual(
            wb["CONSOLIDADO"]["B3"].value,
            "='PV'!O10",
        )
        self.assertEqual(
            wb["CONSOLIDADO"]["B4"].value,
            "='BP'!O10",
        )
        self.assertEqual(
            wb["CONSOLIDADO"]["B5"].value,
            "='BS'!O10",
        )

    def test_nombres_repetidos_y_largos_generan_hojas_unicas(self):
        nombre_largo = "BODEGA CON UN NOMBRE DEMASIADO LARGO PARA EXCEL"

        reportes = [
            self.crear_datos(nombre_largo, 1, nombre_largo),
            self.crear_datos(nombre_largo, 1, nombre_largo),
            self.crear_datos("CONSOLIDADO", 1, "CONSOLIDADO"),
        ]

        wb = self.abrir_resultado(reportes)

        nombres = wb.sheetnames[:-1]

        self.assertEqual(len(nombres), 3)
        self.assertEqual(len(set(nombre.casefold() for nombre in nombres)), 3)

        for nombre in nombres:
            self.assertLessEqual(len(nombre), 31)
            self.assertNotIn(":", nombre)
            self.assertNotIn("/", nombre)
            self.assertNotIn("\\", nombre)
            self.assertNotIn("[", nombre)
            self.assertNotIn("]", nombre)
            self.assertNotIn("*", nombre)
            self.assertNotIn("?", nombre)

        self.assertEqual(wb.sheetnames[-1], "CONSOLIDADO")

        for indice, nombre in enumerate(nombres, start=3):
            formula = wb["CONSOLIDADO"].cell(indice, 2).value
            self.assertEqual(formula, f"='{nombre}'!O10")

    def test_muchos_productos_amplian_la_tabla(self):
        cantidad = 60

        wb = self.abrir_resultado([
            self.crear_datos("BODEGA GRANDE", cantidad, "BG")
        ])

        ws = wb["BG"]
        fila_total = servicio._buscar_fila(ws, "TOTAL DIFERENCIAS")

        self.assertIsNotNone(fila_total)
        self.assertEqual(ws["A10"].value, 1)
        self.assertEqual(ws[f"A{9 + cantidad}"].value, cantidad)
        self.assertEqual(
            ws[f"B{9 + cantidad}"].value,
            f"ART-{cantidad:04d}",
        )

        self.assertEqual(
            ws["G10"].value,
            '=IF(E10<D10,E10-D10,"")',
        )

        self.assertEqual(
            ws["G" + str(fila_total)].value,
            f"=SUM(G10:G{9 + cantidad})",
        )

    def test_bodega_sin_productos_no_rompe_el_archivo(self):
        wb = self.abrir_resultado([
            self.crear_datos("BODEGA VACIA", 0, "BV")
        ])

        ws = wb["BV"]
        fila_total = servicio._buscar_fila(ws, "TOTAL DIFERENCIAS")

        self.assertIsNotNone(fila_total)
        self.assertEqual(ws["O10"].value, "=0")
        self.assertEqual(ws["P10"].value, "=0")
        self.assertEqual(ws["Q10"].value, "=0")
        self.assertEqual(ws["R10"].value, "=IFERROR(P10/O10,0)")
        self.assertEqual(ws["S10"].value, "=1-R10")

    def test_muchas_bodegas_amplian_el_consolidado(self):
        plantilla = load_workbook(
            servicio.RUTA_PLANTILLA,
            keep_links=False,
        )

        fila_total_original = servicio._buscar_fila(
            plantilla["CONSOLIDADO"],
            "TOTAL",
        )

        capacidad_original = (
            fila_total_original - servicio.FILA_INICIO_CONSOLIDADO
        )

        cantidad_bodegas = capacidad_original + 3

        reportes = [
            self.crear_datos(
                f"BODEGA {indice}",
                1,
                f"B{indice}",
            )
            for indice in range(1, cantidad_bodegas + 1)
        ]

        wb = self.abrir_resultado(reportes)

        ws = wb["CONSOLIDADO"]
        fila_total = servicio._buscar_fila(ws, "TOTAL")

        self.assertIsNotNone(fila_total)

        self.assertEqual(
            ws.cell(
                servicio.FILA_INICIO_CONSOLIDADO + cantidad_bodegas - 1,
                1,
            ).value,
            f"B{cantidad_bodegas}",
        )

        self.assertEqual(
            ws.cell(
                servicio.FILA_INICIO_CONSOLIDADO + cantidad_bodegas - 1,
                2,
            ).value,
            f"='B{cantidad_bodegas}'!O10",
        )

        self.assertEqual(
            ws.cell(fila_total, 1).value,
            "TOTAL",
        )

        self.assertEqual(
            ws.cell(fila_total, 2).value,
            f"=SUM(B3:B{cantidad_bodegas + 2})",
        )

    def test_no_permite_generar_sin_bodegas(self):
        with self.assertRaises(
            servicio.GeneracionExcelEstadisticoError
        ):
            servicio.generar_excel_estadistico([])