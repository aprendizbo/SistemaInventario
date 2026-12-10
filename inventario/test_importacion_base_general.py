from decimal import Decimal
from io import BytesIO
from unittest.mock import Mock

import pandas as pd

from django.contrib.auth.models import User
from django.db import transaction
from django.test import TestCase

from inventario.models import Producto
from inventario.services.importacion_base_general import (
    COLUMNAS_CATALOGO,
    leer_archivo_catalogo,
    preparar_filas_catalogo,
    importar_filas_catalogo_general,
)


COLUMNAS = [
    "referenc\u00eda",
    "descripci\u00f3n",
    "c\u00f3digo de barras",
]


def crear_dataframe(filas=None, columnas=None):
    if columnas is None:
        columnas = COLUMNAS

    if filas is None:
        filas = [
            ["REF-001", "Producto de prueba", "770000000001"],
        ]

    return pd.DataFrame(filas, columns=columnas)


class PreparacionCatalogoTests(TestCase):

    def test_acepta_encabezados_exactos_y_orden_correcto(self):
        df = crear_dataframe()

        resultado = preparar_filas_catalogo(df)

        self.assertEqual(len(resultado), 1)
        self.assertEqual(
            resultado[0],
            {
                "numero_articulo": "REF-001",
                "descripcion": "Producto de prueba",
                "codigo_barras": "770000000001",
            },
        )

    def test_rechaza_encabezados_con_orden_incorrecto(self):
        df = crear_dataframe(
            columnas=[
                COLUMNAS[1],
                COLUMNAS[0],
                COLUMNAS[2],
            ]
        )

        with self.assertRaisesRegex(ValueError, "encabezados"):
            preparar_filas_catalogo(df)

    def test_rechaza_encabezados_sin_tilde(self):
        df = crear_dataframe(
            columnas=[
                "referencia",
                COLUMNAS[1],
                COLUMNAS[2],
            ]
        )

        with self.assertRaises(ValueError):
            preparar_filas_catalogo(df)

    def test_rechaza_encabezados_con_mayusculas(self):
        df = crear_dataframe(
            columnas=[
                COLUMNAS[0].upper(),
                COLUMNAS[1],
                COLUMNAS[2],
            ]
        )

        with self.assertRaises(ValueError):
            preparar_filas_catalogo(df)

    def test_rechaza_archivo_sin_columnas(self):
        df = pd.DataFrame()

        with self.assertRaisesRegex(ValueError, "vacío"):
            preparar_filas_catalogo(df)

    def test_acepta_referencia_vacia_si_hay_codigo(self):
        df = crear_dataframe([["", "Producto", "770000000001"]])

        resultado = preparar_filas_catalogo(df)

        self.assertEqual(resultado[0]["numero_articulo"], "")
        self.assertEqual(resultado[0]["codigo_barras"], "770000000001")
    def test_rechaza_descripcion_vacia(self):
        df = crear_dataframe([["REF-001", "", "770000000001"]])

        with self.assertRaisesRegex(ValueError, "descripción"):
            preparar_filas_catalogo(df)

    def test_acepta_codigo_vacio_si_hay_referencia(self):
        df = crear_dataframe([["REF-001", "Producto", ""]])

        resultado = preparar_filas_catalogo(df)

        self.assertEqual(resultado[0]["numero_articulo"], "REF-001")
        self.assertEqual(resultado[0]["codigo_barras"], "")
    def test_rechaza_fila_sin_referencia_ni_codigo(self):
        df = crear_dataframe([["", "Producto", ""]])

        with self.assertRaisesRegex(ValueError, "referencia o c"):
            preparar_filas_catalogo(df)
    def test_rechaza_codigos_duplicados_en_el_archivo(self):
        df = crear_dataframe([
            ["REF-001", "Producto uno", "770000000001"],
            ["REF-002", "Producto dos", "770000000001"],
        ])

        with self.assertRaisesRegex(ValueError, "repetido"):
            preparar_filas_catalogo(df)

    def test_rechaza_codigo_con_espacios(self):
        df = crear_dataframe([
            ["REF-001", "Producto", "7700 00000001"],
        ])

        with self.assertRaisesRegex(ValueError, "espacios"):
            preparar_filas_catalogo(df)

    def test_rechaza_referencia_demasiado_larga(self):
        df = crear_dataframe([
            ["R" * 101, "Producto", "770000000001"],
        ])

        with self.assertRaisesRegex(ValueError, "Referencia demasiado larga"):
            preparar_filas_catalogo(df)

    def test_rechaza_descripcion_demasiado_larga(self):
        df = crear_dataframe([
            ["REF-001", "D" * 256, "770000000001"],
        ])

        with self.assertRaisesRegex(ValueError, "Descripción demasiado larga"):
            preparar_filas_catalogo(df)

    def test_rechaza_codigo_demasiado_largo(self):
        df = crear_dataframe([
            ["REF-001", "Producto", "7" * 101],
        ])

        with self.assertRaisesRegex(ValueError, "Código de barras demasiado largo"):
            preparar_filas_catalogo(df)

    def test_limpia_espacios_exteriores_de_los_campos(self):
        df = crear_dataframe([
            [" REF-001 ", " Producto de prueba ", " 770000000001 "],
        ])

        resultado = preparar_filas_catalogo(df)

        self.assertEqual(resultado[0]["numero_articulo"], "REF-001")
        self.assertEqual(resultado[0]["descripcion"], "Producto de prueba")
        self.assertEqual(resultado[0]["codigo_barras"], "770000000001")


    def test_normaliza_na_como_codigo_vacio(self):
        for valor in ("N/A", "n/a", "NA", "SIN C\u00d3DIGO DE BARRAS"):
            with self.subTest(valor=valor):
                df = crear_dataframe([["REF-001", "Producto", valor]])
                resultado = preparar_filas_catalogo(df)
                self.assertEqual(resultado[0]["codigo_barras"], "")

    def test_rechaza_fila_sin_referencia_ni_codigo_aunque_tenga_placeholder(self):
        df = crear_dataframe([["", "Producto", "N/A"]])

        with self.assertRaisesRegex(ValueError, "referencia o c"):
            preparar_filas_catalogo(df)


class LecturaArchivosCatalogoTests(TestCase):

    def test_lee_csv_y_conserva_ceros_iniciales(self):
        contenido = (
            ",".join(COLUMNAS)
            + "\nREF-001,Producto,000123456789\n"
        ).encode("utf-8-sig")

        archivo = BytesIO(contenido)

        df = leer_archivo_catalogo(archivo, "catalogo.csv")
        resultado = preparar_filas_catalogo(df)

        self.assertEqual(
            resultado[0]["codigo_barras"],
            "000123456789",
        )

    def test_lee_xlsx_y_conserva_codigo_guardado_como_texto(self):
        buffer = BytesIO()

        df_original = crear_dataframe([
            ["REF-001", "Producto", "000123456789"],
        ])

        df_original.to_excel(buffer, index=False)
        buffer.seek(0)

        df = leer_archivo_catalogo(buffer, "catalogo.xlsx")
        resultado = preparar_filas_catalogo(df)

        self.assertEqual(
            resultado[0]["codigo_barras"],
            "000123456789",
        )

    def test_lee_ods_y_conserva_codigo_guardado_como_texto(self):
        buffer = BytesIO()

        df_original = crear_dataframe([
            ["REF-001", "Producto", "000123456789"],
        ])

        df_original.to_excel(
            buffer,
            index=False,
            engine="odf",
        )
        buffer.seek(0)

        df = leer_archivo_catalogo(buffer, "catalogo.ods")
        resultado = preparar_filas_catalogo(df)

        self.assertEqual(
            resultado[0]["codigo_barras"],
            "000123456789",
        )


class ImportacionCatalogoGeneralTests(TestCase):

    def setUp(self):
        self.actor = User.objects.create_user(
            username="admin_catalogo",
            password="Prueba123456",
            is_staff=True,
            is_active=True,
        )

        self.request = Mock()
        self.registrar_auditoria = Mock()

    def importar(self, filas, nombre="catalogo.xlsx"):
        return importar_filas_catalogo_general(
            request=self.request,
            actor=self.actor,
            filas=filas,
            nombre_archivo=nombre,
            registrar_auditoria=self.registrar_auditoria,
        )

    def test_crea_producto_nuevo(self):
        filas = [
            {
                "numero_articulo": "REF-001",
                "descripcion": "Producto nuevo",
                "codigo_barras": "770000000001",
            },
        ]

        creados, actualizados = self.importar(filas)

        self.assertEqual(creados, 1)
        self.assertEqual(actualizados, 0)

        producto = Producto.objects.get(
            codigo_barras="770000000001",
            estado="ACTIVO",
        )

        self.assertEqual(producto.numero_articulo, "REF-001")
        self.assertEqual(producto.descripcion, "Producto nuevo")
        self.registrar_auditoria.assert_called_once()

        argumentos = self.registrar_auditoria.call_args.kwargs
        self.assertEqual(argumentos["accion"], "CREAR")
        self.assertEqual(argumentos["producto"].pk, producto.pk)

    def test_actualiza_producto_existente_sin_cambiar_su_identidad(self):
        producto = Producto.objects.create(
            codigo_barras="770000000002",
            numero_articulo="REF-ANTERIOR",
            descripcion="Descripción anterior",
            precio_articulo=Decimal("12500.0000"),
            stock_teorico=17,
            estado="ACTIVO",
        )

        identificador = producto.pk

        filas = [
            {
                "numero_articulo": "REF-NUEVA",
                "descripcion": "Descripción actualizada",
                "codigo_barras": "770000000002",
            },
        ]

        creados, actualizados = self.importar(filas)

        producto.refresh_from_db()

        self.assertEqual(creados, 0)
        self.assertEqual(actualizados, 1)
        self.assertEqual(producto.pk, identificador)
        self.assertEqual(producto.codigo_barras, "770000000002")
        self.assertEqual(producto.numero_articulo, "REF-NUEVA")
        self.assertEqual(producto.descripcion, "Descripción actualizada")
        self.assertEqual(producto.precio_articulo, Decimal("12500.0000"))
        self.assertEqual(producto.stock_teorico, 17)

        argumentos = self.registrar_auditoria.call_args.kwargs
        self.assertEqual(argumentos["accion"], "MODIFICAR")

    def test_producto_archivado_no_se_actualiza_y_se_crea_activo(self):
        archivado = Producto.objects.create(
            codigo_barras="770000000003",
            numero_articulo="REF-ARCHIVADA",
            descripcion="Producto archivado",
            estado="ARCHIVADO",
        )

        filas = [
            {
                "numero_articulo": "REF-ACTIVA",
                "descripcion": "Producto activo nuevo",
                "codigo_barras": "770000000003",
            },
        ]

        creados, actualizados = self.importar(filas)

        archivado.refresh_from_db()

        activo = Producto.objects.get(
            codigo_barras="770000000003",
            estado="ACTIVO",
        )

        self.assertEqual(creados, 1)
        self.assertEqual(actualizados, 0)
        self.assertEqual(archivado.numero_articulo, "REF-ARCHIVADA")
        self.assertEqual(archivado.descripcion, "Producto archivado")
        self.assertNotEqual(archivado.pk, activo.pk)
        self.assertEqual(activo.numero_articulo, "REF-ACTIVA")

    def test_importacion_mixta_crea_y_actualiza(self):
        existente = Producto.objects.create(
            codigo_barras="770000000004",
            numero_articulo="REF-ANT",
            descripcion="Anterior",
            estado="ACTIVO",
        )

        filas = [
            {
                "numero_articulo": "REF-ACT",
                "descripcion": "Actualizado",
                "codigo_barras": "770000000004",
            },
            {
                "numero_articulo": "REF-NUEVA",
                "descripcion": "Creado",
                "codigo_barras": "770000000005",
            },
        ]

        creados, actualizados = self.importar(filas)

        existente.refresh_from_db()

        self.assertEqual(creados, 1)
        self.assertEqual(actualizados, 1)
        self.assertEqual(existente.descripcion, "Actualizado")
        self.assertEqual(
            Producto.objects.filter(
                codigo_barras="770000000005",
                estado="ACTIVO",
            ).count(),
            1,
        )
        self.assertEqual(self.registrar_auditoria.call_count, 2)

    def test_crea_producto_sin_codigo_de_barras(self):
        filas = [{
            "numero_articulo": "REF-SIN-CODIGO",
            "descripcion": "Producto sin c?digo",
            "codigo_barras": "",
        }]

        creados, actualizados = self.importar(filas)

        producto = Producto.objects.get(numero_articulo="REF-SIN-CODIGO")

        self.assertEqual((creados, actualizados), (1, 0))
        self.assertEqual(producto.codigo_barras, "")
        self.assertEqual(producto.descripcion, "Producto sin c?digo")

    def test_actualiza_producto_sin_codigo_buscando_por_referencia(self):
        producto = Producto.objects.create(
            codigo_barras="",
            numero_articulo="REF-100",
            descripcion="Descripci?n anterior",
            estado="ACTIVO",
        )

        filas = [{
            "numero_articulo": "REF-100",
            "descripcion": "Descripci?n actualizada",
            "codigo_barras": "",
        }]

        creados, actualizados = self.importar(filas)

        producto.refresh_from_db()

        self.assertEqual((creados, actualizados), (0, 1))
        self.assertEqual(producto.codigo_barras, "")
        self.assertEqual(producto.descripcion, "Descripci?n actualizada")

    def test_codigo_solo_conserva_referencia_existente(self):
        producto = Producto.objects.create(
            codigo_barras="770000000020",
            numero_articulo="REF-CONSERVAR",
            descripcion="Anterior",
            estado="ACTIVO",
        )

        filas = [{
            "numero_articulo": "",
            "descripcion": "Actualizado por c?digo",
            "codigo_barras": "770000000020",
        }]

        creados, actualizados = self.importar(filas)
        producto.refresh_from_db()

        self.assertEqual((creados, actualizados), (0, 1))
        self.assertEqual(producto.numero_articulo, "REF-CONSERVAR")
        self.assertEqual(producto.descripcion, "Actualizado por c?digo")

    def test_completa_codigo_desde_producto_encontrado_por_referencia(self):
        producto = Producto.objects.create(
            codigo_barras="770000000021",
            numero_articulo="REF-100",
            descripcion="Descripci?n anterior",
            estado="ACTIVO",
        )

        filas = [{
            "numero_articulo": "REF-100",
            "descripcion": "Camisa blanca",
            "codigo_barras": "",
        }]

        creados, actualizados = self.importar(filas)
        producto.refresh_from_db()

        self.assertEqual((creados, actualizados), (0, 1))
        self.assertEqual(producto.codigo_barras, "770000000021")
        self.assertEqual(producto.descripcion, "Camisa blanca")

    def test_rechaza_referencia_y_codigo_que_identifican_productos_distintos(self):
        Producto.objects.create(
            codigo_barras="770000000022",
            numero_articulo="REF-UNO",
            descripcion="Producto uno",
            estado="ACTIVO",
        )
        Producto.objects.create(
            codigo_barras="770000000023",
            numero_articulo="REF-DOS",
            descripcion="Producto dos",
            estado="ACTIVO",
        )

        filas = [{
            "numero_articulo": "REF-DOS",
            "descripcion": "No debe importar",
            "codigo_barras": "770000000022",
        }]

        with self.assertRaisesRegex(ValueError, "productos diferentes"):
            self.importar(filas)

    def test_rechaza_referencia_ambigua_sin_codigo(self):
        Producto.objects.create(
            codigo_barras="770000000024",
            numero_articulo="REF-AMBIGUA",
            descripcion="Producto uno",
            estado="ACTIVO",
        )
        Producto.objects.create(
            codigo_barras="770000000025",
            numero_articulo="REF-AMBIGUA",
            descripcion="Producto dos",
            estado="ACTIVO",
        )

        filas = [{
            "numero_articulo": "REF-AMBIGUA",
            "descripcion": "No debe importar",
            "codigo_barras": "",
        }]

        with self.assertRaisesRegex(ValueError, "varios productos"):
            self.importar(filas)

    def test_revierte_toda_la_importacion_si_falla_auditoria(self):
        filas = [
            {
                "numero_articulo": "REF-001",
                "descripcion": "Producto uno",
                "codigo_barras": "770000000006",
            },
            {
                "numero_articulo": "REF-002",
                "descripcion": "Producto dos",
                "codigo_barras": "770000000007",
            },
        ]

        llamadas = {"total": 0}

        def auditoria_con_fallo(**kwargs):
            llamadas["total"] += 1

            if llamadas["total"] == 2:
                raise RuntimeError("Fallo simulado de auditoría")

        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                importar_filas_catalogo_general(
                    request=self.request,
                    actor=self.actor,
                    filas=filas,
                    nombre_archivo="catalogo.xlsx",
                    registrar_auditoria=auditoria_con_fallo,
                )

        self.assertEqual(
            Producto.objects.filter(
                codigo_barras__in=[
                    "770000000006",
                    "770000000007",
                ],
            ).count(),
            0,
        )
