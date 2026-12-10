from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventario.models import (
    BaseInventario,
    BaseProducto,
    Bodega,
    ConteoDetalle,
    HistorialProducto,
    Producto,
    SesionInventario,
    SubBaseInventario,
)

from inventario.services.reportes.conciliacion import (
    aplicar_conciliacion_subbase,
)

from inventario.services.reportes.estadistica import (
    ReporteEstadisticoError,
    _subbase_es_elegible,
    construir_datos_base,
    obtener_bases_elegibles,
)


User = get_user_model()


class ReporteEstadisticoIntegracionTests(TestCase):

    def setUp(self):
        self.usuario = User.objects.create_user(
            username='usuario_estadistica',
            password='clave_temporal_estadistica',
        )

        self.bodega = Bodega.objects.create(
            sigla='BET',
            nombre='Bodega de pruebas estadisticas',
            activa=True,
        )

        self.base = BaseInventario.objects.create(
            nombre='Base estadistica de pruebas',
            bodega=self.bodega,
            creado_por=self.usuario,
        )

    def crear_sesion(self, subbase, numero, fecha_base):
        fecha_inicio = fecha_base + timedelta(days=numero)

        sesion = SesionInventario.objects.create(
            nombre=f'Conteo {numero + 1}',
            subbase=subbase,
            creado_por=self.usuario,
        )

        SesionInventario.objects.filter(
            pk=sesion.pk,
        ).update(
            fecha_inicio=fecha_inicio,
            estado='CERRADA',
            fecha_fin=fecha_inicio + timedelta(minutes=30),
        )

        sesion.refresh_from_db()
        return sesion

    def crear_producto(self, codigo, descripcion):
        return Producto.objects.create(
            codigo_barras=codigo,
            numero_articulo=f'ART-{codigo[-6:]}',
            descripcion=descripcion,
            precio_articulo=Decimal('15000.0000'),
            stock_teorico=20,
            estado='ACTIVO',
        )

    def crear_subbase_con_conteos(
        self,
        nombre,
        cantidad_productos,
        cantidad_sesiones,
        indice_subbase,
        fecha_base,
        producto_compartido=None,
        siguiente_codigo=1,
    ):
        subbase = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre=nombre,
            creado_por=self.usuario,
            excel_importado=True,
        )

        productos = []

        for indice_producto in range(cantidad_productos):
            descripcion = (
                f'{nombre} - Producto {indice_producto + 1:02d}'
            )

            if indice_producto == 0 and producto_compartido is not None:
                producto = producto_compartido
                codigo = producto.codigo_barras
            else:
                codigo = f'770100{siguiente_codigo:06d}'
                producto = self.crear_producto(codigo, descripcion)
                siguiente_codigo += 1

            base_producto = BaseProducto.objects.create(
                subbase=subbase,
                producto=producto,
                codigo_barras=codigo,
                numero_articulo=f'{nombre[:3]}-{indice_producto + 1:03d}',
                descripcion=descripcion,
                precio_articulo=Decimal('15000.0000'),
                stock_teorico=20,
            )

            productos.append(base_producto)

        sesiones = []

        for numero_sesion in range(cantidad_sesiones):
            sesion = self.crear_sesion(
                subbase,
                numero_sesion,
                fecha_base + timedelta(days=indice_subbase * 20),
            )

            sesiones.append(sesion)

            for indice_producto, base_producto in enumerate(productos):
                cantidad = (
                    30
                    + indice_subbase * 100
                    + indice_producto * 10
                    + numero_sesion
                )

                ConteoDetalle.objects.create(
                    sesion=sesion,
                    base_producto=base_producto,
                    cantidad=cantidad,
                    usuario=self.usuario,
                )

        aplicar_conciliacion_subbase(
            subbase_id=subbase.pk,
            base_id=self.base.pk,
            usuario=self.usuario,
            ip_direccion='127.0.0.1',
        )

        return subbase, productos, sesiones, siguiente_codigo

    def cerrar_base_manualmente(self):
        self.client.force_login(self.usuario)

        respuesta = self.client.post(
            reverse(
                'inventario:cerrar_base_inventario',
                args=[self.base.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)

        self.base.refresh_from_db()
        self.assertEqual(self.base.estado, 'CERRADA')
        self.assertIsNotNone(self.base.fecha_cierre)

    def test_reporte_consolida_25_productos_usando_ultima_sesion(self):
        """
        Consolida 5, 10 y 10 productos.
        Cada subbase tiene distinta cantidad de sesiones.
        El reporte debe tomar exclusivamente la ultima cantidad.
        """

        fecha_base = timezone.now() - timedelta(days=100)

        subbase_1, productos_1, sesiones_1, siguiente_codigo = (
            self.crear_subbase_con_conteos(
                nombre='Subbase duchas',
                cantidad_productos=5,
                cantidad_sesiones=2,
                indice_subbase=0,
                fecha_base=fecha_base,
            )
        )

        producto_compartido = productos_1[0].producto

        subbase_2, productos_2, sesiones_2, siguiente_codigo = (
            self.crear_subbase_con_conteos(
                nombre='Subbase griferias',
                cantidad_productos=10,
                cantidad_sesiones=5,
                indice_subbase=1,
                fecha_base=fecha_base,
                producto_compartido=producto_compartido,
                siguiente_codigo=siguiente_codigo,
            )
        )

        subbase_3, productos_3, sesiones_3, siguiente_codigo = (
            self.crear_subbase_con_conteos(
                nombre='Subbase accesorios',
                cantidad_productos=10,
                cantidad_sesiones=3,
                indice_subbase=2,
                fecha_base=fecha_base,
                siguiente_codigo=siguiente_codigo,
            )
        )

        subbases = [
            (subbase_1, productos_1, sesiones_1),
            (subbase_2, productos_2, sesiones_2),
            (subbase_3, productos_3, sesiones_3),
        ]

        # La conciliacion de subbases no debe cerrar la base principal.
        self.base.refresh_from_db()
        self.assertEqual(self.base.estado, 'ACTIVA')
        self.assertIsNone(self.base.fecha_cierre)

        # Una bodega activa no puede generar la estadistica.
        bases_elegibles = obtener_bases_elegibles()
        self.assertNotIn(self.base, bases_elegibles)

        # La bodega debe cerrarse mediante la accion manual.
        self.cerrar_base_manualmente()

        # Despues del cierre manual, la bodega ya es elegible.
        bases_elegibles = obtener_bases_elegibles()
        self.assertIn(self.base, bases_elegibles)

        # Cada producto debe conservar la sesion final de su subbase.
        for subbase, productos, sesiones in subbases:
            self.assertEqual(
                HistorialProducto.objects.filter(
                    subbase=subbase,
                ).count(),
                len(productos),
            )

            ultima_sesion = sesiones[-1]

            historiales = HistorialProducto.objects.filter(
                subbase=subbase,
            )

            for historial in historiales:
                self.assertEqual(
                    historial.sesion_final_id,
                    ultima_sesion.pk,
                )


        datos = construir_datos_base(self.base)

        self.assertEqual(datos['total_referencias'], 25)
        self.assertEqual(len(datos['productos']), 25)

        # Se permite repetir el codigo en subbases distintas.
        codigos = [
            producto['codigo_barras']
            for producto in datos['productos']
        ]

        self.assertEqual(len(codigos), 25)
        self.assertEqual(codigos.count(producto_compartido.codigo_barras), 2)

        # Verificar que cada cantidad fisica sea la de la ultima sesion.
        cantidades_esperadas = {}

        for indice_subbase, (subbase, productos, sesiones) in enumerate(subbases):
            ultima_sesion = len(sesiones) - 1

            for indice_producto, base_producto in enumerate(productos):
                cantidad_final = (
                    30
                    + indice_subbase * 100
                    + indice_producto * 10
                    + ultima_sesion
                )

                cantidades_esperadas[base_producto.descripcion] = cantidad_final

        cantidades_reporte = {
            producto['descripcion']: producto['fisico']
            for producto in datos['productos']
        }

        self.assertEqual(
            cantidades_reporte,
            cantidades_esperadas,
        )

        self.assertEqual(
            datos['total_existencias'],
            25 * 20,
        )

        self.assertEqual(
            datos['total_fisico'],
            sum(cantidades_esperadas.values()),
        )

        self.assertEqual(
            datos['nombre'],
            self.bodega.nombre,
        )

        self.assertEqual(
            datos['sigla'],
            self.bodega.sigla,
        )

        self.assertNotEqual(
            datos['responsable'],
            'No registrado',
        )

        # No hay productos con cantidades iguales a las existencias:
        # todos los conteos finales son mayores que 20.
        self.assertEqual(datos['total_novedades'], 25)

    def test_reporte_acepta_producto_sin_codigo_de_barras(self):
        fecha_base = timezone.now() - timedelta(days=10)

        subbase, productos, sesiones, _ = (
            self.crear_subbase_con_conteos(
                nombre='Subbase producto sin codigo',
                cantidad_productos=1,
                cantidad_sesiones=1,
                indice_subbase=0,
                fecha_base=fecha_base,
            )
        )

        base_producto = productos[0]
        referencia = 'ART-SIN-CODIGO'

        BaseProducto.objects.filter(
            pk=base_producto.pk,
        ).update(
            codigo_barras=None,
            numero_articulo=referencia,
        )

        historial = HistorialProducto.objects.get(
            subbase=subbase,
            producto=base_producto.producto,
        )

        HistorialProducto.objects.filter(
            pk=historial.pk,
        ).update(
            codigo_barras=None,
            numero_articulo=referencia,
        )

        subbase.refresh_from_db()

        self.assertTrue(_subbase_es_elegible(subbase))

        self.cerrar_base_manualmente()

        datos = construir_datos_base(self.base)

        self.assertEqual(datos['total_referencias'], 1)
        self.assertEqual(len(datos['productos']), 1)
        self.assertEqual(datos['productos'][0]['codigo_barras'], '')
        self.assertEqual(
            datos['productos'][0]['numero_articulo'],
            referencia,
        )
        self.assertEqual(
            datos['productos'][0]['descripcion'],
            base_producto.descripcion,
        )

    def test_calcula_valor_de_faltantes_y_sobrantes_con_costo_unitario(self):
        """
        Verifica que el reporte multiplique las unidades de diferencia
        por el costo unitario de cada producto.
        """
        fecha_base = timezone.now() - timedelta(days=10)

        subbase, productos, sesiones, _ = (
            self.crear_subbase_con_conteos(
                nombre='Subbase prueba valores unitarios',
                cantidad_productos=2,
                cantidad_sesiones=1,
                indice_subbase=0,
                fecha_base=fecha_base,
            )
        )

        historiales = list(
            HistorialProducto.objects.filter(
                subbase=subbase,
            ).order_by('id')
        )

        self.assertEqual(len(historiales), 2)

        # Producto 1: faltante de una unidad.
        HistorialProducto.objects.filter(
            pk=historiales[0].pk,
        ).update(
            stock_teorico=10,
            cantidad_contada=9,
            precio_articulo=Decimal('1000.0000'),
        )

        # Producto 2: sobrante de diez unidades.
        HistorialProducto.objects.filter(
            pk=historiales[1].pk,
        ).update(
            stock_teorico=10,
            cantidad_contada=20,
            precio_articulo=Decimal('1000.0000'),
        )

        self.cerrar_base_manualmente()

        datos = construir_datos_base(self.base)

        producto_faltante = next(
            producto
            for producto in datos['productos']
            if producto['codigo_barras'] == historiales[0].codigo_barras
        )

        producto_sobrante = next(
            producto
            for producto in datos['productos']
            if producto['codigo_barras'] == historiales[1].codigo_barras
        )

        self.assertEqual(producto_faltante['diferencia'], -1)
        self.assertEqual(producto_faltante['costo_unitario'], Decimal('1000.0000'))
        self.assertEqual(producto_faltante['faltantes_unidades'], 1)
        self.assertEqual(producto_faltante['faltantes_valor'], Decimal('1000.0000'))

        self.assertEqual(producto_sobrante['diferencia'], 10)
        self.assertEqual(producto_sobrante['costo_unitario'], Decimal('1000.0000'))
        self.assertEqual(producto_sobrante['sobrantes_unidades'], 10)
        self.assertEqual(producto_sobrante['sobrantes_valor'], Decimal('10000.0000'))

        self.assertEqual(datos['total_faltantes_unidades'], 1)
        self.assertEqual(datos['total_faltantes_valor'], Decimal('1000.0000'))

        self.assertEqual(datos['total_sobrantes_unidades'], 10)
        self.assertEqual(datos['total_sobrantes_valor'], Decimal('10000.0000'))

        # El sobrante supera al faltante en nueve mil pesos.
        self.assertEqual(
            datos['total_sobrantes_valor'] - datos['total_faltantes_valor'],
            Decimal('9000.0000'),
        )
    def test_elegibilidad_rechaza_sesion_final_que_no_es_la_ultima_aplicable(self):
        fecha_base = timezone.now() - timedelta(days=10)

        subbase, productos, sesiones, siguiente_codigo = (
            self.crear_subbase_con_conteos(
                nombre="Subbase sesión final incorrecta",
                cantidad_productos=1,
                cantidad_sesiones=2,
                indice_subbase=0,
                fecha_base=fecha_base,
            )
        )

        historial = HistorialProducto.objects.get(subbase=subbase)

        historial.sesion_final = sesiones[0]
        historial.save(update_fields=['sesion_final'])

        self.assertFalse(_subbase_es_elegible(subbase))
    def test_elegibilidad_rechaza_sesion_final_ausente(self):
        """
        Comprueba que un historial sin sesion_final
        no sea elegible para generar la estadistica.
        """

        fecha_base = timezone.now() - timedelta(days=10)

        subbase, productos, sesiones, _ = (
            self.crear_subbase_con_conteos(
                nombre='Subbase para validar historial',
                cantidad_productos=1,
                cantidad_sesiones=1,
                indice_subbase=0,
                fecha_base=fecha_base,
            )
        )

        historial = HistorialProducto.objects.get(
            subbase=subbase,
        )

        self.assertIsNotNone(historial.sesion_final_id)

        HistorialProducto.objects.filter(
            pk=historial.pk,
        ).update(
            sesion_final=None,
        )

        subbase.refresh_from_db()

        # Un historial sin sesion final debe rechazarse.
        self.assertFalse(_subbase_es_elegible(subbase))