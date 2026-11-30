from decimal import Decimal, InvalidOperation

import pandas as pd

from django.test import SimpleTestCase

from inventario.services.conteos import MAX_CANTIDAD
from inventario.services.importacion_productos import (
    convertir_stock,
    preparar_filas_importacion,
)


class ConversionStockImportacionUINT32Tests(SimpleTestCase):

    def test_acepta_cero(self):
        self.assertEqual(convertir_stock("0"), 0)

    def test_acepta_unidad(self):
        self.assertEqual(convertir_stock("1"), 1)

    def test_acepta_maximo_uint32(self):
        self.assertEqual(
            convertir_stock(str(MAX_CANTIDAD)),
            MAX_CANTIDAD,
        )

    def test_acepta_entero_decimal_representado_como_decimal(self):
        self.assertEqual(convertir_stock("10.0"), 10)

    def test_acepta_coma_decimal_sin_fraccion(self):
        self.assertEqual(convertir_stock("10,0"), 10)

    def test_rechaza_maximo_mas_uno(self):
        with self.assertRaises(InvalidOperation):
            convertir_stock(str(MAX_CANTIDAD + 1))

    def test_rechaza_negativos(self):
        with self.assertRaises(InvalidOperation):
            convertir_stock("-1")

    def test_rechaza_decimales(self):
        with self.assertRaises(InvalidOperation):
            convertir_stock("1.5")

    def test_rechaza_texto(self):
        with self.assertRaises(InvalidOperation):
            convertir_stock("texto")

    def test_rechaza_vacio(self):
        with self.assertRaises(InvalidOperation):
            convertir_stock("")

    def test_rechaza_none(self):
        with self.assertRaises(InvalidOperation):
            convertir_stock(None)

    def test_rechaza_infinito(self):
        with self.assertRaises(InvalidOperation):
            convertir_stock("Infinity")

    def test_rechaza_nan(self):
        with self.assertRaises(InvalidOperation):
            convertir_stock("NaN")

    def test_rechaza_decimal_nan(self):
        with self.assertRaises(InvalidOperation):
            convertir_stock(Decimal("NaN"))


class PreparacionFilasImportacionUINT32Tests(SimpleTestCase):

    COLUMNAS = [
        "Código de barras",
        "N° Articulo",
        "Descripción",
        "StockTeorico",
        "Precio de Articulo",
    ]

    def crear_dataframe(self, stock):
        return pd.DataFrame(
            [[
                "770000000001",
                "ART-001",
                "Producto de prueba",
                stock,
                "100",
            ]],
            columns=self.COLUMNAS,
        )

    def test_prepara_fila_con_stock_cero(self):
        df = self.crear_dataframe("0")

        filas, ignoradas, duplicadas = preparar_filas_importacion(df)

        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0]["stock_teorico"], 0)
        self.assertEqual(ignoradas, 0)
        self.assertEqual(duplicadas, 0)

    def test_prepara_fila_con_stock_maximo(self):
        df = self.crear_dataframe(str(MAX_CANTIDAD))

        filas, ignoradas, duplicadas = preparar_filas_importacion(df)

        self.assertEqual(len(filas), 1)
        self.assertEqual(
            filas[0]["stock_teorico"],
            MAX_CANTIDAD,
        )

    def test_rechaza_stock_superior_al_maximo_en_fila(self):
        df = self.crear_dataframe(str(MAX_CANTIDAD + 1))

        with self.assertRaisesRegex(ValueError, "fila 2"):
            preparar_filas_importacion(df)

    def test_rechaza_stock_negativo_en_fila(self):
        df = self.crear_dataframe("-1")

        with self.assertRaisesRegex(ValueError, "fila 2"):
            preparar_filas_importacion(df)

    def test_rechaza_stock_decimal_en_fila(self):
        df = self.crear_dataframe("1.5")

        with self.assertRaisesRegex(ValueError, "fila 2"):
            preparar_filas_importacion(df)

    def test_rechaza_stock_vacio_en_fila(self):
        df = self.crear_dataframe(None)

        with self.assertRaisesRegex(ValueError, "fila 2"):
            preparar_filas_importacion(df)

    def test_rechaza_stock_infinito_en_fila(self):
        df = self.crear_dataframe("Infinity")

        with self.assertRaisesRegex(ValueError, "fila 2"):
            preparar_filas_importacion(df)
