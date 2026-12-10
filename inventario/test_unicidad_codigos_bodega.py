from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventario.models import (
    BaseInventario,
    SubBaseInventario,
    Producto,
    BaseProducto,
)
from inventario.services.importacion_productos import (
    importar_filas_a_subbase,
)


User = get_user_model()


class UnicidadCodigosPorBodegaTests(TestCase):

    def setUp(self):
        self.usuario = User.objects.create_user(
            username="usuario_unicidad_bodega",
            password="clave_temporal",
        )

        self.base = BaseInventario.objects.create(
            nombre="Bodega principal de pruebas",
            creado_por=self.usuario,
        )

        self.subbase_destino = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre="Subbase destino",
            creado_por=self.usuario,
        )

        self.subbase_hermana = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre="Subbase hermana",
            creado_por=self.usuario,
            excel_importado=True,
        )

        self.producto_anterior = Producto.objects.create(
            codigo_barras="770000000001",
            numero_articulo="REF-001",
            descripcion="Producto anterior",
            estado="ACTIVO",
        )

        self.producto_nuevo = Producto.objects.create(
            codigo_barras="770000000002",
            numero_articulo="REF-002",
            descripcion="Producto nuevo",
            estado="ACTIVO",
        )


        self.fila_importacion = {
            "codigo_barras": self.producto_nuevo.codigo_barras,
            "numero_articulo": "REF-002",
            "descripcion": "Producto nuevo",
            "stock_teorico": 5,
            "precio_articulo": 200,
        }

    def crear_asociacion(
        self,
        subbase,
        producto,
        referencia,
    ):
        return BaseProducto.objects.create(
            subbase=subbase,
            producto=producto,
            codigo_barras=producto.codigo_barras,
            numero_articulo=referencia,
            descripcion=producto.descripcion,
            stock_teorico=5,
            precio_articulo=100,
        )

    def importar_en_subbase(self, subbase):
        request = SimpleNamespace(user=self.usuario)

        return importar_filas_a_subbase(
            request=request,
            subbase=subbase,
            filas=[self.fila_importacion],
            filas_duplicadas=0,
            nombre_archivo="prueba.xlsx",
            registrar_auditoria=lambda **kwargs: None,
        )

    def seleccionar_subbase(self, base, subbase):
        self.client.force_login(self.usuario)

        session = self.client.session
        session["base_principal_id"] = base.pk
        session["subbase_inventario_id"] = subbase.pk
        session.save()

    def datos_edicion(self):
        return {
            "codigo_barras": self.producto_nuevo.codigo_barras,
            "numero_articulo": "REF-002",
            "descripcion": "Producto actualizado",
            "stock_teorico": "5",
            "precio_articulo": "200",
        }

    def test_importacion_bloquea_codigo_de_otra_subbase_misma_bodega(self):
        self.crear_asociacion(
            self.subbase_hermana,
            self.producto_nuevo,
            "REF-002",
        )

        with self.assertRaisesMessage(
            ValueError,
            "ya están asociados a otra subbase",
        ):
            self.importar_en_subbase(self.subbase_destino)

        self.assertFalse(
            BaseProducto.objects.filter(
                subbase=self.subbase_destino,
                codigo_barras=self.producto_nuevo.codigo_barras,
            ).exists()
        )

        self.subbase_destino.refresh_from_db()
        self.assertFalse(self.subbase_destino.excel_importado)

    def test_importacion_permite_codigo_de_otra_bodega(self):
        otra_base = BaseInventario.objects.create(
            nombre="Otra bodega de pruebas",
            creado_por=self.usuario,
        )

        otra_subbase = SubBaseInventario.objects.create(
            base_principal=otra_base,
            nombre="Subbase de otra bodega",
            creado_por=self.usuario,
            excel_importado=True,
        )

        self.crear_asociacion(
            otra_subbase,
            self.producto_nuevo,
            "REF-002",
        )

        total = self.importar_en_subbase(self.subbase_destino)

        self.assertEqual(total, 1)

        self.assertTrue(
            BaseProducto.objects.filter(
                subbase=self.subbase_destino,
                codigo_barras=self.producto_nuevo.codigo_barras,
            ).exists()
        )

        self.subbase_destino.refresh_from_db()
        self.assertTrue(self.subbase_destino.excel_importado)

    def test_edicion_bloquea_codigo_de_otra_subbase_misma_bodega(self):
        self.asociacion_anterior = self.crear_asociacion(
            self.subbase_destino,
            self.producto_anterior,
            "REF-001",
        )

        self.crear_asociacion(
            self.subbase_hermana,
            self.producto_nuevo,
            "REF-002",
        )

        self.seleccionar_subbase(
            self.base,
            self.subbase_destino,
        )

        respuesta = self.client.post(
            reverse(
                "inventario:editar_producto",
                args=[self.asociacion_anterior.pk],
            ),
            data=self.datos_edicion(),
        )

        self.assertEqual(respuesta.status_code, 200)

        self.asociacion_anterior.refresh_from_db()

        self.assertEqual(
            self.asociacion_anterior.codigo_barras,
            self.producto_anterior.codigo_barras,
        )

    def test_edicion_permite_codigo_de_otra_bodega(self):
        self.asociacion_anterior = self.crear_asociacion(
            self.subbase_destino,
            self.producto_anterior,
            "REF-001",
        )

        otra_base = BaseInventario.objects.create(
            nombre="Otra bodega de edición",
            creado_por=self.usuario,
        )

        otra_subbase = SubBaseInventario.objects.create(
            base_principal=otra_base,
            nombre="Subbase externa",
            creado_por=self.usuario,
            excel_importado=True,
        )

        self.crear_asociacion(
            otra_subbase,
            self.producto_nuevo,
            "REF-002",
        )

        self.seleccionar_subbase(
            self.base,
            self.subbase_destino,
        )

        respuesta = self.client.post(
            reverse(
                "inventario:editar_producto",
                args=[self.asociacion_anterior.pk],
            ),
            data=self.datos_edicion(),
        )

        self.assertEqual(respuesta.status_code, 302)

        self.asociacion_anterior.refresh_from_db()

        self.assertEqual(
            self.asociacion_anterior.codigo_barras,
            self.producto_nuevo.codigo_barras,
        )


    def importar_filas_personalizadas(self, filas, subbase=None):
        request = SimpleNamespace(user=self.usuario)

        return importar_filas_a_subbase(
            request=request,
            subbase=subbase or self.subbase_destino,
            filas=filas,
            filas_duplicadas=0,
            nombre_archivo="prueba_personalizada.xlsx",
            registrar_auditoria=lambda **kwargs: None,
        )

    def crear_fila_personalizada(
        self,
        codigo="",
        referencia="",
        descripcion="Producto de prueba",
    ):
        return {
            "codigo_barras": codigo,
            "numero_articulo": referencia,
            "descripcion": descripcion,
            "stock_teorico": 5,
            "precio_articulo": 200,
        }

    def test_importacion_solo_referencia_completa_codigo(self):
        fila = self.crear_fila_personalizada(
            referencia="REF-001",
        )

        total = self.importar_filas_personalizadas([fila])

        self.assertEqual(total, 1)

        asociacion = BaseProducto.objects.get(
            subbase=self.subbase_destino,
        )

        self.assertEqual(
            asociacion.producto_id,
            self.producto_anterior.pk,
        )
        self.assertEqual(
            asociacion.codigo_barras,
            self.producto_anterior.codigo_barras,
        )
        self.assertEqual(asociacion.numero_articulo, "REF-001")

    def test_importacion_solo_codigo_completa_referencia(self):
        fila = self.crear_fila_personalizada(
            codigo=self.producto_nuevo.codigo_barras,
        )

        total = self.importar_filas_personalizadas([fila])

        self.assertEqual(total, 1)

        asociacion = BaseProducto.objects.get(
            subbase=self.subbase_destino,
        )

        self.assertEqual(
            asociacion.producto_id,
            self.producto_nuevo.pk,
        )
        self.assertEqual(
            asociacion.numero_articulo,
            self.producto_nuevo.numero_articulo,
        )
        self.assertEqual(
            asociacion.codigo_barras,
            self.producto_nuevo.codigo_barras,
        )

    def test_importacion_permite_varios_productos_sin_codigo(self):
        producto_sin_codigo_1 = Producto.objects.create(
            codigo_barras="",
            numero_articulo="REF-SIN-001",
            descripcion="Producto sin codigo uno",
            estado="ACTIVO",
        )
        producto_sin_codigo_2 = Producto.objects.create(
            codigo_barras="",
            numero_articulo="REF-SIN-002",
            descripcion="Producto sin codigo dos",
            estado="ACTIVO",
        )

        filas = [
            self.crear_fila_personalizada(
                referencia="REF-SIN-001",
                descripcion="Producto sin codigo uno",
            ),
            self.crear_fila_personalizada(
                referencia="REF-SIN-002",
                descripcion="Producto sin codigo dos",
            ),
        ]

        total = self.importar_filas_personalizadas(filas)

        self.assertEqual(total, 2)

        asociaciones = list(
            BaseProducto.objects.filter(
                subbase=self.subbase_destino,
            ).order_by("numero_articulo")
        )

        self.assertEqual(len(asociaciones), 2)
        self.assertIsNone(asociaciones[0].codigo_barras)
        self.assertIsNone(asociaciones[1].codigo_barras)

        self.assertEqual(
            {asociacion.producto_id for asociacion in asociaciones},
            {
                producto_sin_codigo_1.pk,
                producto_sin_codigo_2.pk,
            },
        )

    def test_importacion_rechaza_codigo_y_referencia_de_productos_diferentes(self):
        fila = self.crear_fila_personalizada(
            codigo=self.producto_nuevo.codigo_barras,
            referencia="REF-001",
        )

        with self.assertRaisesMessage(
            ValueError,
            "identifican productos diferentes",
        ):
            self.importar_filas_personalizadas([fila])

        self.assertFalse(
            BaseProducto.objects.filter(
                subbase=self.subbase_destino,
            ).exists()
        )

        self.subbase_destino.refresh_from_db()
        self.assertFalse(self.subbase_destino.excel_importado)

    def test_importacion_rechaza_referencia_ambigua(self):
        Producto.objects.create(
            codigo_barras="770000000003",
            numero_articulo="REF-AMBIGUA",
            descripcion="Segundo producto con referencia ambigua",
            estado="ACTIVO",
        )
        Producto.objects.create(
            codigo_barras="770000000004",
            numero_articulo="REF-AMBIGUA",
            descripcion="Tercer producto con referencia ambigua",
            estado="ACTIVO",
        )

        fila = self.crear_fila_personalizada(
            referencia="REF-AMBIGUA",
        )

        with self.assertRaisesMessage(
            ValueError,
            "es ambigua en la Base General",
        ):
            self.importar_filas_personalizadas([fila])

        self.assertFalse(
            BaseProducto.objects.filter(
                subbase=self.subbase_destino,
            ).exists()
        )

    def test_importacion_rechaza_referencia_inexistente(self):
        fila = self.crear_fila_personalizada(
            referencia="REF-NO-EXISTE",
        )

        with self.assertRaisesMessage(
            ValueError,
            "no existe en la Base General",
        ):
            self.importar_filas_personalizadas([fila])

        self.assertFalse(
            BaseProducto.objects.filter(
                subbase=self.subbase_destino,
            ).exists()
        )

    def test_importacion_rechaza_codigo_de_producto_archivado(self):
        producto_archivado = Producto.objects.create(
            codigo_barras="770000000099",
            numero_articulo="REF-ARCHIVADO",
            descripcion="Producto archivado",
            estado="ARCHIVADO",
        )

        fila = self.crear_fila_personalizada(
            codigo=producto_archivado.codigo_barras,
        )

        with self.assertRaisesMessage(
            ValueError,
            "no existe en la Base General",
        ):
            self.importar_filas_personalizadas([fila])

        self.assertFalse(
            BaseProducto.objects.filter(
                subbase=self.subbase_destino,
            ).exists()
        )

    def test_edicion_permite_quitar_codigo_y_conserva_producto_maestro(self):
        asociacion = self.crear_asociacion(
            self.subbase_destino,
            self.producto_anterior,
            "REF-001",
        )

        self.seleccionar_subbase(
            self.base,
            self.subbase_destino,
        )

        datos = self.datos_edicion()
        datos["codigo_barras"] = ""
        datos["numero_articulo"] = "REF-001"

        respuesta = self.client.post(
            reverse(
                "inventario:editar_producto",
                args=[asociacion.pk],
            ),
            data=datos,
        )

        self.assertEqual(respuesta.status_code, 302)

        asociacion.refresh_from_db()

        self.assertIsNone(asociacion.codigo_barras)
        self.assertEqual(
            asociacion.producto_id,
            self.producto_anterior.pk,
        )
        self.assertEqual(asociacion.numero_articulo, "REF-001")

    def test_varios_productos_sin_codigo_pueden_coexistir_en_subbase(self):
        producto_1 = Producto.objects.create(
            codigo_barras="",
            numero_articulo="REF-NULL-001",
            descripcion="Producto sin codigo A",
            estado="ACTIVO",
        )
        producto_2 = Producto.objects.create(
            codigo_barras="",
            numero_articulo="REF-NULL-002",
            descripcion="Producto sin codigo B",
            estado="ACTIVO",
        )

        asociacion_1 = BaseProducto.objects.create(
            subbase=self.subbase_destino,
            producto=producto_1,
            codigo_barras=None,
            numero_articulo="REF-NULL-001",
            descripcion="Producto sin codigo A",
            stock_teorico=5,
            precio_articulo=100,
        )
        asociacion_2 = BaseProducto.objects.create(
            subbase=self.subbase_destino,
            producto=producto_2,
            codigo_barras=None,
            numero_articulo="REF-NULL-002",
            descripcion="Producto sin codigo B",
            stock_teorico=5,
            precio_articulo=100,
        )

        self.assertIsNone(asociacion_1.codigo_barras)
        self.assertIsNone(asociacion_2.codigo_barras)

        self.assertEqual(
            BaseProducto.objects.filter(
                subbase=self.subbase_destino,
                codigo_barras__isnull=True,
            ).count(),
            2,
        )
