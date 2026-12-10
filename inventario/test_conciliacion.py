from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventario.models import (
    BaseInventario,
    Bodega,
    SubBaseInventario,
    Producto,
    BaseProducto,
    SesionInventario,
    ConteoDetalle,
    HistorialProducto,
    LogAuditoria,
)

from inventario.services.reportes.conciliacion import (
    aplicar_conciliacion_subbase,
    construir_conciliacion_base,
    ConciliacionError,
)


User = get_user_model()


class ConciliacionSubbaseTests(TestCase):

    def setUp(self):
        self.usuario = User.objects.create_user(
            username='usuario_conciliacion',
            password='clave_temporal_conciliacion',
        )

        self.base = BaseInventario.objects.create(
            nombre='Base principal de conciliacion',
            creado_por=self.usuario,
        )

        self.subbase = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre='Subbase de conciliacion',
            creado_por=self.usuario,
            excel_importado=True,
        )

        self.producto = Producto.objects.create(
            codigo_barras='770100000001',
            numero_articulo='ART-001',
            descripcion='Producto de conciliacion',
            precio_articulo=Decimal('15000.0000'),
            stock_teorico=20,
            estado='ACTIVO',
        )

        self.base_producto = BaseProducto.objects.create(
            subbase=self.subbase,
            producto=self.producto,
            codigo_barras=self.producto.codigo_barras,
            numero_articulo=self.producto.numero_articulo,
            descripcion=self.producto.descripcion,
            precio_articulo=self.producto.precio_articulo,
            stock_teorico=self.producto.stock_teorico,
        )

    def crear_sesion(
        self,
        nombre,
        fecha_inicio=None,
        estado='CERRADA',
    ):
        """
        Crea una sesión y permite establecer explícitamente
        su fecha cronológica para probar el orden real.
        """

        fecha_inicio = fecha_inicio or timezone.now()

        sesion = SesionInventario.objects.create(
            nombre=nombre,
            subbase=self.subbase,
            creado_por=self.usuario,
        )

        SesionInventario.objects.filter(
            pk=sesion.pk,
        ).update(
            fecha_inicio=fecha_inicio,
            estado=estado,
            fecha_fin=(
                fecha_inicio + timedelta(minutes=30)
                if estado == 'CERRADA'
                else None
            ),
        )

        sesion.refresh_from_db()

        return sesion

    def registrar_conteo(
        self,
        sesion,
        base_producto=None,
        cantidad=1,
    ):
        """
        Registra un conteo, incluyendo cantidades iguales a cero.
        """

        return ConteoDetalle.objects.create(
            sesion=sesion,
            base_producto=base_producto or self.base_producto,
            cantidad=cantidad,
            usuario=self.usuario,
        )

    def aplicar_conciliacion(self, subbase=None):
        subbase = subbase or self.subbase

        return aplicar_conciliacion_subbase(
            subbase_id=subbase.pk,
            base_id=subbase.base_principal_id,
            usuario=self.usuario,
            ip_direccion='127.0.0.1',
        )

    def test_conciliar_producto_con_cantidad_cero_explicita(self):
        """
        El cero debe ser aceptado cuando existe ConteoDetalle.
        El historial debe conservar cantidad cero y diferencia negativa.
        """

        sesion = self.crear_sesion('Conteo con cero')

        self.registrar_conteo(
            sesion=sesion,
            cantidad=0,
        )

        sesiones, resultados = construir_conciliacion_base(
            self.subbase,
        )

        self.assertEqual(len(sesiones), 1)
        self.assertEqual(len(resultados), 1)

        resultado = resultados[0]

        self.assertEqual(resultado['estado'], 'COMPLETO')
        self.assertEqual(resultado['cantidad_final'], 0)
        self.assertEqual(resultado['diferencia_sistema'], -20)

        self.assertTrue(
            resultado['sesiones'][0]['tiene_registro']
        )

        self.assertEqual(
            resultado['sesiones'][0]['cantidad'],
            0,
        )

        subbase, total = self.aplicar_conciliacion()

        self.assertEqual(total, 1)

        historial = HistorialProducto.objects.get(
            subbase=self.subbase,
            producto=self.producto,
        )

        self.assertEqual(historial.cantidad_contada, 0)
        self.assertEqual(historial.stock_teorico, 20)
        self.assertEqual(historial.diferencia, -20)

        self.subbase.refresh_from_db()

        self.assertTrue(self.subbase.conciliacion_aplicada)
        self.assertEqual(self.subbase.estado, 'CERRADA')

        # La conciliación cierra únicamente la subbase.
        self.base.refresh_from_db()
        self.assertEqual(self.base.estado, 'ACTIVA')
        self.assertIsNone(self.base.fecha_cierre)
        self.assertIsNone(self.base.cerrado_por)

        # El catálogo maestro no debe modificarse.
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_teorico, 20)
        self.assertEqual(self.producto.estado, 'ACTIVO')

        self.assertEqual(
            LogAuditoria.objects.filter(
                accion='CONCILIAR',
                modelo='SubBaseInventario',
                objeto_id=str(self.subbase.pk),
            ).count(),
            1,
        )

    def test_conciliar_producto_sin_codigo_barras_conservando_referencia(self):
        """
        Un producto identificado por referencia y sin codigo de barras
        debe generar historial sin perder su numero_articulo.
        """

        self.base_producto.codigo_barras = None
        self.base_producto.save(update_fields=["codigo_barras"])

        sesion = self.crear_sesion("Conteo por referencia")

        self.registrar_conteo(
            sesion=sesion,
            base_producto=self.base_producto,
            cantidad=7,
        )

        subbase, total = self.aplicar_conciliacion()

        self.assertEqual(total, 1)

        historial = HistorialProducto.objects.get(
            subbase=self.subbase,
            producto=self.producto,
        )

        self.assertIsNone(historial.codigo_barras)
        self.assertEqual(historial.numero_articulo, "ART-001")
        self.assertEqual(historial.cantidad_contada, 7)
        self.assertEqual(historial.stock_teorico, 20)
        self.assertEqual(historial.diferencia, -13)

        self.subbase.refresh_from_db()
        self.assertTrue(self.subbase.conciliacion_aplicada)
        self.assertEqual(self.subbase.estado, "CERRADA")

        # El catalogo maestro no debe modificarse.
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.codigo_barras, "770100000001")
        self.assertEqual(self.producto.numero_articulo, "ART-001")

    def test_liberar_bodega_despues_de_cerrar_manualmente_la_base(self):
        """
        Conciliar la última subbase no cierra la base principal.
        La bodega solo se libera después del cierre manual.
        """

        bodega = Bodega.objects.create(
            nombre='Bodega de prueba de conciliacion',
            sigla='BCL',
            activa=True,
        )

        self.base.bodega = bodega
        self.base.save(update_fields=['bodega'])

        sesion = self.crear_sesion(
            'Conteo para liberar bodega',
        )

        self.registrar_conteo(
            sesion=sesion,
            cantidad=20,
        )

        subbase, total = self.aplicar_conciliacion()

        self.assertEqual(total, 1)

        self.subbase.refresh_from_db()
        self.base.refresh_from_db()

        self.assertTrue(self.subbase.conciliacion_aplicada)
        self.assertEqual(self.subbase.estado, 'CERRADA')

        # La base principal continúa activa.
        self.assertEqual(self.base.estado, 'ACTIVA')
        self.assertIsNone(self.base.fecha_cierre)
        self.assertIsNone(self.base.cerrado_por)
        self.assertEqual(self.base.bodega_id, bodega.pk)

        self.client.force_login(self.usuario)

        # La bodega continúa ocupada: no se crea otro inventario.
        respuesta = self.client.post(
            reverse('inventario:crear_base_inventario'),
            {'bodega_id': bodega.pk},
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(
            BaseInventario.objects.filter(bodega=bodega).count(),
            1,
        )

        # El propietario finaliza expresamente la base principal.
        respuesta_cierre = self.client.post(
            reverse(
                'inventario:cerrar_base_inventario',
                args=[self.base.pk],
            )
        )

        self.assertEqual(respuesta_cierre.status_code, 302)

        self.base.refresh_from_db()

        self.assertEqual(self.base.estado, 'CERRADA')
        self.assertIsNotNone(self.base.fecha_cierre)
        self.assertEqual(self.base.cerrado_por, self.usuario)

        self.assertTrue(
            LogAuditoria.objects.filter(
                usuario=self.usuario,
                accion='MODIFICAR',
                modelo='BaseInventario',
                objeto_id=str(self.base.pk),
            ).exists()
        )

        # Ahora sí se puede abrir otro inventario en la bodega.
        respuesta_nueva = self.client.post(
            reverse('inventario:crear_base_inventario'),
            {'bodega_id': bodega.pk},
        )

        self.assertEqual(respuesta_nueva.status_code, 302)

        bases = BaseInventario.objects.filter(
            bodega=bodega,
        ).order_by('pk')

        self.assertEqual(bases.count(), 2)

        nueva_base = bases.exclude(
            pk=self.base.pk,
        ).get()

        self.assertEqual(nueva_base.estado, 'ACTIVA')
        self.assertIsNone(nueva_base.fecha_cierre)
        self.assertEqual(nueva_base.bodega_id, bodega.pk)

        # El inventario y su historial anteriores se conservan.
        self.assertTrue(
            HistorialProducto.objects.filter(
                subbase=self.subbase,
                producto=self.producto,
            ).exists()
        )
    def test_permitir_crear_subbase_despues_de_conciliar_otra(self):
        """
        Conciliar una subbase no debe impedir crear otra
        mientras la base principal continúe activa.
        """

        sesion = self.crear_sesion(
            'Conteo de primera subbase',
        )

        self.registrar_conteo(
            sesion=sesion,
            cantidad=20,
        )

        self.aplicar_conciliacion()

        self.base.refresh_from_db()
        self.subbase.refresh_from_db()

        self.assertEqual(self.base.estado, 'ACTIVA')
        self.assertEqual(self.subbase.estado, 'CERRADA')
        self.assertTrue(self.subbase.conciliacion_aplicada)

        self.client.force_login(self.usuario)

        # Seleccionar la base principal para crear otra subbase.
        respuesta_seleccion = self.client.post(
            reverse('inventario:seleccionar_base'),
            {'base_id': self.base.pk},
        )

        self.assertEqual(respuesta_seleccion.status_code, 302)

        respuesta_creacion = self.client.post(
            reverse('inventario:crear_subbase'),
            {'nombre_subbase': 'Subbase adicional después de conciliación'},
        )

        self.assertEqual(respuesta_creacion.status_code, 302)

        nueva_subbase = SubBaseInventario.objects.get(
            base_principal=self.base,
            nombre='Subbase adicional después de conciliación',
        )

        self.assertEqual(nueva_subbase.estado, 'ACTIVA')
        self.assertFalse(nueva_subbase.conciliacion_aplicada)
        self.assertFalse(nueva_subbase.excel_importado)

        self.base.refresh_from_db()
        self.assertEqual(self.base.estado, 'ACTIVA')
        self.assertIsNone(self.base.fecha_cierre)
    def test_bloquear_conciliacion_si_falta_conteo_en_una_sesion(self):
        """
        La ausencia de ConteoDetalle debe bloquear la conciliación,
        aunque los demás conteos estén completos.
        """

        fecha_base = timezone.now()

        sesion_1 = self.crear_sesion(
            'Conteo uno',
            fecha_inicio=fecha_base,
        )

        sesion_2 = self.crear_sesion(
            'Conteo dos',
            fecha_inicio=fecha_base + timedelta(minutes=10),
        )

        self.registrar_conteo(
            sesion=sesion_1,
            cantidad=10,
        )

        # Se registra otro producto para comprobar que la
        # validación se realiza individualmente por producto.
        producto_2 = Producto.objects.create(
            codigo_barras='770100000002',
            numero_articulo='ART-002',
            descripcion='Segundo producto',
            stock_teorico=5,
        )

        base_producto_2 = BaseProducto.objects.create(
            subbase=self.subbase,
            producto=producto_2,
            codigo_barras=producto_2.codigo_barras,
            numero_articulo=producto_2.numero_articulo,
            descripcion=producto_2.descripcion,
            stock_teorico=5,
        )

        self.registrar_conteo(
            sesion=sesion_1,
            base_producto=base_producto_2,
            cantidad=5,
        )

        self.registrar_conteo(
            sesion=sesion_2,
            base_producto=self.base_producto,
            cantidad=12,
        )

        # El segundo producto no tiene conteo en la segunda sesión.

        with self.assertRaises(ConciliacionError):
            self.aplicar_conciliacion()

        self.assertFalse(
            HistorialProducto.objects.filter(
                subbase=self.subbase,
            ).exists()
        )

        self.subbase.refresh_from_db()

        self.assertFalse(self.subbase.conciliacion_aplicada)
        self.assertEqual(self.subbase.estado, 'ACTIVA')

        self.base.refresh_from_db()
        self.assertEqual(self.base.estado, 'ACTIVA')

    def test_bloquear_conciliacion_si_existe_sesion_abierta(self):
        """
        Una sesión abierta bloquea la conciliación incluso
        cuando todos sus productos ya tienen conteo.
        """

        sesion = self.crear_sesion(
            'Sesion abierta',
            estado='ABIERTA',
        )

        self.registrar_conteo(
            sesion=sesion,
            cantidad=15,
        )

        with self.assertRaises(ConciliacionError):
            self.aplicar_conciliacion()

        self.assertFalse(
            HistorialProducto.objects.filter(
                subbase=self.subbase,
            ).exists()
        )

        self.subbase.refresh_from_db()

        self.assertFalse(self.subbase.conciliacion_aplicada)
        self.assertEqual(self.subbase.estado, 'ACTIVA')

    def test_permitir_diez_o_mas_sesiones_y_usar_la_ultima_cronologica(self):
        """
        Comprueba que no exista límite de tres sesiones.

        Las sesiones se crean en orden inverso al cronológico.
        La última cronológicamente debe determinar el resultado,
        independientemente del orden de creación o del ID.
        """

        fecha_base = timezone.now()

        sesiones_creadas = []

        for indice in range(10):
            fecha = fecha_base + timedelta(
                days=9 - indice,
            )

            sesion = self.crear_sesion(
                nombre=f'Conteo {indice + 1}',
                fecha_inicio=fecha,
            )

            sesiones_creadas.append(sesion)

            self.registrar_conteo(
                sesion=sesion,
                cantidad=indice + 1,
            )

        sesiones, resultados = construir_conciliacion_base(
            self.subbase,
        )

        self.assertEqual(len(sesiones), 10)

        self.assertEqual(
            [s.id for s in sesiones],
            [
                s.id
                for s in sorted(
                    sesiones_creadas,
                    key=lambda s: (s.fecha_inicio, s.id),
                )
            ],
        )

        resultado = resultados[0]

        self.assertEqual(resultado['estado'], 'COMPLETO')

        # La sesión creada primero tiene la fecha más reciente.
        self.assertEqual(
            sesiones[-1].id,
            sesiones_creadas[0].id,
        )

        self.assertEqual(resultado['cantidad_final'], 1)
        self.assertEqual(resultado['diferencia_sistema'], -19)

        subbase, total = self.aplicar_conciliacion()

        self.assertEqual(total, 1)

        historial = HistorialProducto.objects.get(
            subbase=self.subbase,
            producto=self.producto,
        )

        self.assertEqual(historial.cantidad_contada, 1)
        self.assertEqual(historial.diferencia, -19)

        # Los diez conteos individuales deben conservarse.
        self.assertEqual(
            ConteoDetalle.objects.filter(
                sesion__subbase=self.subbase,
                base_producto=self.base_producto,
            ).count(),
            10,
        )

    def test_conciliar_una_subbase_sin_alterar_otra(self):
        """
        Conciliar una subbase no debe cerrar ni modificar
        las sesiones, conteos o productos de otra subbase.
        """

        otra_subbase = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre='Segunda subbase independiente',
            creado_por=self.usuario,
            excel_importado=True,
        )

        otro_base_producto = BaseProducto.objects.create(
            subbase=otra_subbase,
            producto=self.producto,
            codigo_barras=self.producto.codigo_barras,
            numero_articulo=self.producto.numero_articulo,
            descripcion=self.producto.descripcion,
            precio_articulo=self.producto.precio_articulo,
            stock_teorico=self.producto.stock_teorico,
        )

        sesion_1 = self.crear_sesion(
            'Conteo primera subbase',
        )

        sesion_2 = SesionInventario.objects.create(
            nombre='Conteo segunda subbase',
            subbase=otra_subbase,
            creado_por=self.usuario,
        )

        self.registrar_conteo(
            sesion=sesion_1,
            cantidad=25,
        )

        ConteoDetalle.objects.create(
            sesion=sesion_2,
            base_producto=otro_base_producto,
            cantidad=30,
            usuario=self.usuario,
        )

        subbase_conciliada, total = self.aplicar_conciliacion(
            self.subbase,
        )

        self.assertEqual(total, 1)

        self.subbase.refresh_from_db()
        otra_subbase.refresh_from_db()
        sesion_2.refresh_from_db()
        self.base.refresh_from_db()
        self.producto.refresh_from_db()

        self.assertTrue(self.subbase.conciliacion_aplicada)
        self.assertEqual(self.subbase.estado, 'CERRADA')

        self.assertFalse(otra_subbase.conciliacion_aplicada)
        self.assertEqual(otra_subbase.estado, 'ACTIVA')
        self.assertIsNone(otra_subbase.fecha_cierre)

        # La sesión de la otra subbase permanece abierta.
        self.assertEqual(sesion_2.estado, 'ABIERTA')

        # Su conteo permanece intacto.
        conteo_otra_subbase = ConteoDetalle.objects.get(
            sesion=sesion_2,
            base_producto=otro_base_producto,
        )

        self.assertEqual(conteo_otra_subbase.cantidad, 30)

        # No debe crearse historial en la otra subbase.
        self.assertFalse(
            HistorialProducto.objects.filter(
                subbase=otra_subbase,
            ).exists()
        )

        # El historial solo pertenece a la subbase conciliada.
        self.assertEqual(
            HistorialProducto.objects.filter(
                subbase=self.subbase,
                producto=self.producto,
            ).count(),
            1,
        )

        # La base principal y el producto maestro permanecen activos.
        self.assertEqual(self.base.estado, 'ACTIVA')
        self.assertEqual(self.producto.estado, 'ACTIVO')
        self.assertEqual(self.producto.stock_teorico, 20)

    def test_producto_incorporado_en_sesion_posterior(self):
        """
        El producto no genera pendientes antes de incorporarse.
        Conteo 1: NOVEDAD (sin cantidad).
        Conteo 2: NOVEDAD con stock inicial 10 y diferencia cero,
        sin conteo fisico.
        Conteo 3: conteo fisico 5, diferencia -5.
        """

        fecha_base = timezone.now()

        sesion_1 = self.crear_sesion(
            'Conteo 1',
            fecha_inicio=fecha_base,
        )

        sesion_2 = self.crear_sesion(
            'Conteo 2',
            fecha_inicio=fecha_base + timedelta(minutes=10),
        )

        sesion_3 = self.crear_sesion(
            'Conteo 3',
            fecha_inicio=fecha_base + timedelta(minutes=20),
        )

        # El producto que existía desde el inicio debe tener
        # registro en las tres sesiones.
        self.registrar_conteo(sesion_1, cantidad=20)
        self.registrar_conteo(sesion_2, cantidad=20)
        self.registrar_conteo(sesion_3, cantidad=20)

        producto_nuevo = Producto.objects.create(
            codigo_barras='770100000099',
            numero_articulo='ART-099',
            descripcion='Producto incorporado posteriormente',
            precio_articulo=Decimal('8000.0000'),
            stock_teorico=0,
            estado='ACTIVO',
        )

        base_producto_nuevo = BaseProducto.objects.create(
            subbase=self.subbase,
            sesion_incorporacion=sesion_2,
            producto=producto_nuevo,
            codigo_barras=producto_nuevo.codigo_barras,
            numero_articulo=producto_nuevo.numero_articulo,
            descripcion=producto_nuevo.descripcion,
            precio_articulo=producto_nuevo.precio_articulo,
            stock_teorico=10,
        )

        self.registrar_conteo(
            sesion=sesion_3,
            base_producto=base_producto_nuevo,
            cantidad=5,
        )

        sesiones, resultados = construir_conciliacion_base(
            self.subbase,
        )

        self.assertEqual(len(sesiones), 3)
        self.assertEqual(len(resultados), 2)

        resultado_nuevo = next(
            item
            for item in resultados
            if item['producto'].id == base_producto_nuevo.id
        )

        self.assertEqual(resultado_nuevo['estado'], 'COMPLETO')
        self.assertEqual(resultado_nuevo['sesiones_pendientes'], [])
        self.assertEqual(resultado_nuevo['stock_sistema'], 10)
        self.assertEqual(resultado_nuevo['cantidad_final'], 5)
        self.assertEqual(
            resultado_nuevo['sesion_final'].id,
            sesion_3.id,
        )
        self.assertEqual(resultado_nuevo['diferencia_sistema'], -5)

        # Conteo 1: NOVEDAD (anterior a la incorporación).
        self.assertEqual(resultado_nuevo['sesiones'][0]['estado'], 'NOVEDAD')
        self.assertFalse(resultado_nuevo['sesiones'][0]['tiene_registro'])
        self.assertIsNone(resultado_nuevo['sesiones'][0]['cantidad'])

        # Conteo 2: NOVEDAD con stock inicial, sin conteo fisico.
        self.assertEqual(resultado_nuevo['sesiones'][1]['estado'], 'NOVEDAD')
        self.assertFalse(resultado_nuevo['sesiones'][1]['tiene_registro'])
        self.assertTrue(resultado_nuevo['sesiones'][1]['es_sesion_incorporacion'])
        self.assertEqual(resultado_nuevo['sesiones'][1]['cantidad'], 10)
        self.assertEqual(resultado_nuevo['sesiones'][1]['diferencia'], 0)

        # Conteo 3: 5 unidades frente al stock inicial de 10.
        self.assertTrue(resultado_nuevo['sesiones'][2]['tiene_registro'])
        self.assertEqual(resultado_nuevo['sesiones'][2]['cantidad'], 5)
        self.assertEqual(resultado_nuevo['sesiones'][2]['diferencia'], -5)

        subbase, total = self.aplicar_conciliacion()

        self.assertEqual(total, 2)

        historial_nuevo = HistorialProducto.objects.get(
            subbase=self.subbase,
            producto=producto_nuevo,
        )

        self.assertEqual(historial_nuevo.stock_teorico, 10)
        self.assertEqual(historial_nuevo.cantidad_contada, 5)
        self.assertEqual(historial_nuevo.diferencia, -5)
        self.assertEqual(
            historial_nuevo.sesion_final_id,
            sesion_3.id,
        )
        self.assertEqual(
            historial_nuevo.sesion_final.nombre,
            'Conteo 3',
        )

        # El catálogo maestro no debe modificarse.
        producto_nuevo.refresh_from_db()
        self.assertEqual(producto_nuevo.stock_teorico, 0)