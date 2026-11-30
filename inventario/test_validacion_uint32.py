from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from inventario.services.conteos import (
    MAX_CANTIDAD,
    validar_cantidad_positiva,
    calcular_acumulado_seguro,
)


class ValidacionCantidadUINT32Tests(SimpleTestCase):

    def test_acepta_unidad(self):
        self.assertEqual(validar_cantidad_positiva(1), 1)

    def test_acepta_maximo_uint32(self):
        self.assertEqual(
            validar_cantidad_positiva(MAX_CANTIDAD),
            MAX_CANTIDAD,
        )

    def test_rechaza_cero(self):
        with self.assertRaises(ValidationError):
            validar_cantidad_positiva(0)

    def test_rechaza_negativos(self):
        with self.assertRaises(ValidationError):
            validar_cantidad_positiva(-1)

    def test_rechaza_booleanos(self):
        with self.assertRaises(ValidationError):
            validar_cantidad_positiva(True)

    def test_rechaza_decimales(self):
        with self.assertRaises(ValidationError):
            validar_cantidad_positiva(1.5)

    def test_rechaza_valores_superiores_al_maximo(self):
        with self.assertRaises(ValidationError):
            validar_cantidad_positiva(MAX_CANTIDAD + 1)

    def test_acumulacion_alcanza_exactamente_el_maximo(self):
        resultado = calcular_acumulado_seguro(
            MAX_CANTIDAD - 1,
            1,
        )
        self.assertEqual(resultado, MAX_CANTIDAD)

    def test_rechaza_acumulacion_superior_al_maximo(self):
        with self.assertRaises(ValidationError):
            calcular_acumulado_seguro(
                MAX_CANTIDAD,
                1,
            )

    def test_rechaza_acumulacion_que_excede_el_maximo_por_dos(self):
        with self.assertRaises(ValidationError):
            calcular_acumulado_seguro(
                MAX_CANTIDAD - 1,
                2,
            )