import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connections
from django.test import Client, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from inventario.models import (
    BaseInventario,
    SubBaseInventario,
    Producto,
    BaseProducto,
    SesionInventario,
    ConteoDetalle,
    Novedad,
    LogAuditoria,
    HistorialProducto,
)
from inventario.services.reportes.conciliacion import (
    aplicar_conciliacion_subbase,
    ConciliacionError,
)

User = get_user_model()


class EscaneoConcurrenteTests(TransactionTestCase):

    reset_sequences = True

    def setUp(self):
        self.usuario = User.objects.create_user(
            username='usuario_concurrencia',
            password='clave_temporal_concurrencia',
        )

        self.base = BaseInventario.objects.create(
            nombre='Base prueba concurrencia',
            creado_por=self.usuario,
        )

        self.subbase = SubBaseInventario.objects.create(
            base_principal=self.base,
            nombre='Subbase prueba concurrencia',
            creado_por=self.usuario,
            excel_importado=True,
        )

        self.sesion = SesionInventario.objects.create(
            nombre='Sesion prueba concurrencia',
            subbase=self.subbase,
            creado_por=self.usuario,
        )

        self.producto = Producto.objects.create(
            codigo_barras='770000000099',
            descripcion='Producto prueba concurrencia',
            stock_teorico=10,
        )

        self.base_producto = BaseProducto.objects.create(
            subbase=self.subbase,
            producto=self.producto,
            codigo_barras=self.producto.codigo_barras,
            descripcion=self.producto.descripcion,
            stock_teorico=10,
        )

        self.url = reverse('inventario:procesar_escaneo')

    def test_administrador_no_puede_cerrar_base_de_otro_operario(self):
        administrador = User.objects.create_user(
            username='administrador_prueba_cierre',
            password='clave_temporal_administrador',
            is_staff=True,
        )

        # Dejar la subbase en condiciones para permitir el cierre.
        self.subbase.estado = 'CERRADA'
        self.subbase.fecha_cierre = timezone.now()
        self.subbase.conciliacion_aplicada = True
        self.subbase.save(
            update_fields=[
                'estado',
                'fecha_cierre',
                'conciliacion_aplicada',
            ]
        )

        cliente = Client()
        cliente.force_login(administrador)

        respuesta = cliente.post(
            reverse(
                'inventario:cerrar_base_inventario',
                args=[self.base.pk],
            )
        )

        # El administrador no debe tener permiso para cerrar
        # una base que pertenece a otro operario.
        self.assertEqual(respuesta.status_code, 404)

        self.base.refresh_from_db()
        self.assertEqual(self.base.estado, 'ACTIVA')
        self.assertIsNone(self.base.fecha_cierre)
        self.assertIsNone(self.base.cerrado_por_id)

    def test_administrador_no_puede_crear_subbase_en_base_ajena(self):
        administrador = User.objects.create_user(
            username='administrador_prueba_subbase',
            password='clave_temporal_administrador',
            is_staff=True,
        )

        cliente = Client()
        cliente.force_login(administrador)

        # El administrador puede seleccionar la base para supervisarla.
        respuesta_seleccion = cliente.post(
            reverse('inventario:seleccionar_base'),
            data={'base_id': self.base.pk},
        )

        self.assertEqual(respuesta_seleccion.status_code, 302)

        cantidad_inicial = SubBaseInventario.objects.filter(
            base_principal=self.base,
        ).count()

        # Pero no puede crear una subbase dentro de una base ajena.
        respuesta_creacion = cliente.post(
            reverse('inventario:crear_subbase'),
            data={'nombre_subbase': 'Subbase creada por administrador'},
        )

        self.assertEqual(respuesta_creacion.status_code, 302)

        cantidad_final = SubBaseInventario.objects.filter(
            base_principal=self.base,
        ).count()

        self.assertEqual(cantidad_final, cantidad_inicial)

        self.assertFalse(
            SubBaseInventario.objects.filter(
                base_principal=self.base,
                nombre='Subbase creada por administrador',
            ).exists()
        )

    def test_no_cerrar_base_con_subbase_activa(self):
        cliente = Client()
        cliente.force_login(self.usuario)

        respuesta = cliente.post(
            reverse(
                'inventario:cerrar_base_inventario',
                args=[self.base.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)

        self.base.refresh_from_db()
        self.assertEqual(self.base.estado, 'ACTIVA')
        self.assertIsNone(self.base.fecha_cierre)

    def test_no_cerrar_base_con_subbase_sin_conciliacion(self):
        self.subbase.estado = 'CERRADA'
        self.subbase.fecha_cierre = timezone.now()
        self.subbase.cerrado_por = self.usuario
        self.subbase.conciliacion_aplicada = False
        self.subbase.save(
            update_fields=[
                'estado',
                'fecha_cierre',
                'cerrado_por',
                'conciliacion_aplicada',
            ]
        )

        cliente = Client()
        cliente.force_login(self.usuario)

        respuesta = cliente.post(
            reverse(
                'inventario:cerrar_base_inventario',
                args=[self.base.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)

        self.base.refresh_from_db()
        self.assertEqual(self.base.estado, 'ACTIVA')
        self.assertIsNone(self.base.fecha_cierre)

    def test_no_cerrar_base_sin_subbases(self):
        base_sin_subbases = BaseInventario.objects.create(
            nombre='Base sin subbases',
            creado_por=self.usuario,
        )

        cliente = Client()
        cliente.force_login(self.usuario)

        respuesta = cliente.post(
            reverse(
                'inventario:cerrar_base_inventario',
                args=[base_sin_subbases.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)

        base_sin_subbases.refresh_from_db()
        self.assertEqual(base_sin_subbases.estado, 'ACTIVA')
        self.assertIsNone(base_sin_subbases.fecha_cierre)

    def test_cerrar_base_con_todas_las_subbases_conciliadas(self):
        self.subbase.estado = 'CERRADA'
        self.subbase.fecha_cierre = timezone.now()
        self.subbase.cerrado_por = self.usuario
        self.subbase.conciliacion_aplicada = True
        self.subbase.save(
            update_fields=[
                'estado',
                'fecha_cierre',
                'cerrado_por',
                'conciliacion_aplicada',
            ]
        )

        cliente = Client()
        cliente.force_login(self.usuario)

        respuesta = cliente.post(
            reverse(
                'inventario:cerrar_base_inventario',
                args=[self.base.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)

        self.base.refresh_from_db()
        self.assertEqual(self.base.estado, 'CERRADA')
        self.assertIsNotNone(self.base.fecha_cierre)
        self.assertEqual(self.base.cerrado_por, self.usuario)

    def enviar_escaneo_simultaneo(self, barrera):
        close_old_connections()

        try:
            cliente = Client()
            cliente.force_login(self.usuario)

            barrera.wait(timeout=20)

            return cliente.post(
                self.url,
                data=json.dumps({
                    'codigo_barras': self.producto.codigo_barras,
                    'sesion_id': self.sesion.pk,
                    'cantidad': 5,
                }),
                content_type='application/json',
            )

        finally:
            connections.close_all()

    def test_dos_escaneos_simultaneos_del_mismo_producto(self):
        barrera = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuro_1 = executor.submit(
                self.enviar_escaneo_simultaneo,
                barrera,
            )
            futuro_2 = executor.submit(
                self.enviar_escaneo_simultaneo,
                barrera,
            )

            respuesta_1 = futuro_1.result(timeout=60)
            respuesta_2 = futuro_2.result(timeout=60)

        self.assertEqual(respuesta_1.status_code, 200)
        self.assertEqual(respuesta_2.status_code, 200)

        datos_1 = respuesta_1.json()
        datos_2 = respuesta_2.json()

        self.assertEqual(datos_1['status'], 'ok')
        self.assertEqual(datos_2['status'], 'ok')

        conteos = ConteoDetalle.objects.filter(
            sesion=self.sesion,
            base_producto=self.base_producto,
        )

        self.assertEqual(conteos.count(), 1)

        conteo = conteos.get()

        self.assertEqual(conteo.cantidad, 10)

        auditorias = LogAuditoria.objects.filter(
            modelo='ConteoDetalle',
            objeto_id=str(conteo.pk),
        )

        self.assertEqual(auditorias.count(), 2)

    def test_dos_escaneos_simultaneos_acumulan_sobre_conteo_existente(self):
        ConteoDetalle.objects.create(
            sesion=self.sesion,
            base_producto=self.base_producto,
            cantidad=10,
            usuario=self.usuario,
        )

        barrera = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuro_1 = executor.submit(
                self.enviar_escaneo_simultaneo,
                barrera,
            )
            futuro_2 = executor.submit(
                self.enviar_escaneo_simultaneo,
                barrera,
            )

            respuesta_1 = futuro_1.result(timeout=60)
            respuesta_2 = futuro_2.result(timeout=60)

        self.assertEqual(respuesta_1.status_code, 200)
        self.assertEqual(respuesta_2.status_code, 200)

        datos_1 = respuesta_1.json()
        datos_2 = respuesta_2.json()

        self.assertEqual(datos_1['status'], 'ok')
        self.assertEqual(datos_2['status'], 'ok')

        conteos = ConteoDetalle.objects.filter(
            sesion=self.sesion,
            base_producto=self.base_producto,
        )

        self.assertEqual(conteos.count(), 1)

        conteo = conteos.get()

        self.assertEqual(conteo.cantidad, 20)

        auditorias = LogAuditoria.objects.filter(
            modelo='ConteoDetalle',
            objeto_id=str(conteo.pk),
        )

        self.assertEqual(auditorias.count(), 2)

    def enviar_escaneo_en_base_independiente(
        self,
        barrera,
        usuario,
        codigo_barras,
        sesion_id,
    ):
        close_old_connections()

        try:
            cliente = Client()
            cliente.force_login(usuario)

            barrera.wait(timeout=20)

            return cliente.post(
                self.url,
                data=json.dumps({
                    'codigo_barras': codigo_barras,
                    'sesion_id': sesion_id,
                    'cantidad': 5,
                }),
                content_type='application/json',
            )

        finally:
            connections.close_all()

    def test_escaneos_simultaneos_en_bases_independientes(self):
        otro_usuario = User.objects.create_user(
            username='usuario_concurrencia_dos',
            password='clave_temporal_concurrencia_dos',
        )

        otra_base = BaseInventario.objects.create(
            nombre='Segunda base prueba concurrencia',
            creado_por=otro_usuario,
        )

        otra_subbase = SubBaseInventario.objects.create(
            base_principal=otra_base,
            nombre='Segunda subbase prueba concurrencia',
            creado_por=otro_usuario,
            excel_importado=True,
        )

        otra_sesion = SesionInventario.objects.create(
            nombre='Segunda sesión prueba concurrencia',
            subbase=otra_subbase,
            creado_por=otro_usuario,
        )

        otro_producto = Producto.objects.create(
            codigo_barras='770000000100',
            descripcion='Segundo producto prueba concurrencia',
            stock_teorico=10,
        )

        otro_base_producto = BaseProducto.objects.create(
            subbase=otra_subbase,
            producto=otro_producto,
            codigo_barras=otro_producto.codigo_barras,
            descripcion=otro_producto.descripcion,
            stock_teorico=10,
        )

        self.assertNotEqual(self.base.pk, otra_base.pk)

        barrera = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuro_1 = executor.submit(
                self.enviar_escaneo_en_base_independiente,
                barrera,
                self.usuario,
                self.producto.codigo_barras,
                self.sesion.pk,
            )

            futuro_2 = executor.submit(
                self.enviar_escaneo_en_base_independiente,
                barrera,
                otro_usuario,
                otro_producto.codigo_barras,
                otra_sesion.pk,
            )

            respuesta_1 = futuro_1.result(timeout=60)
            respuesta_2 = futuro_2.result(timeout=60)

        self.assertEqual(respuesta_1.status_code, 200)
        self.assertEqual(respuesta_2.status_code, 200)

        self.assertEqual(respuesta_1.json()['status'], 'ok')
        self.assertEqual(respuesta_2.json()['status'], 'ok')

        conteo_1 = ConteoDetalle.objects.get(
            sesion=self.sesion,
            base_producto=self.base_producto,
        )

        conteo_2 = ConteoDetalle.objects.get(
            sesion=otra_sesion,
            base_producto=otro_base_producto,
        )

        self.assertEqual(conteo_1.cantidad, 5)
        self.assertEqual(conteo_2.cantidad, 5)

        auditorias_1 = LogAuditoria.objects.filter(
            modelo='ConteoDetalle',
            objeto_id=str(conteo_1.pk),
        )

        auditorias_2 = LogAuditoria.objects.filter(
            modelo='ConteoDetalle',
            objeto_id=str(conteo_2.pk),
        )

        self.assertEqual(auditorias_1.count(), 1)
        self.assertEqual(auditorias_2.count(), 1)

    def enviar_rechazo_simultaneo(
        self,
        barrera,
        usuario,
        novedad_id,
    ):
        close_old_connections()

        try:
            cliente = Client()
            cliente.force_login(usuario)

            barrera.wait(timeout=20)

            return cliente.post(
                reverse(
                    'inventario:rechazar_novedad',
                    args=[novedad_id],
                )
            )

        finally:
            connections.close_all()

    def enviar_asociacion_simultanea(
        self,
        barrera,
        usuario,
        novedad_id,
        producto_id,
    ):
        close_old_connections()

        try:
            cliente = Client()
            cliente.force_login(usuario)

            barrera.wait(timeout=20)

            return cliente.post(
                reverse(
                    'inventario:asociar_novedad',
                    args=[novedad_id],
                ),
                data={
                    'producto_id': producto_id,
                    'sesion_resolucion_id': self.sesion.pk,
                    'stock_inicial': '5',
                    'precio_articulo': '0',
                },
            )

        finally:
            connections.close_all()

    def test_dos_solicitudes_no_pueden_rechazar_la_misma_novedad(self):
        novedad = Novedad.objects.create(
            sesion=self.sesion,
            usuario=self.usuario,
            codigo_barras_detectado='770000000200',
            descripcion_manual='Novedad para prueba concurrente',
            motivo='NO_EXISTE',
            cantidad=5,
        )

        barrera = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuro_1 = executor.submit(
                self.enviar_rechazo_simultaneo,
                barrera,
                self.usuario,
                novedad.pk,
            )

            futuro_2 = executor.submit(
                self.enviar_rechazo_simultaneo,
                barrera,
                self.usuario,
                novedad.pk,
            )

            respuesta_1 = futuro_1.result(timeout=60)
            respuesta_2 = futuro_2.result(timeout=60)

        self.assertCountEqual(
            [
                respuesta_1.status_code,
                respuesta_2.status_code,
            ],
            [302, 404],
        )

        novedad.refresh_from_db()

        self.assertEqual(novedad.estado, 'RECHAZADA')

        auditorias = LogAuditoria.objects.filter(
            accion='RECHAZAR',
            modelo='Novedad',
            objeto_id=str(novedad.pk),
        )

        self.assertEqual(auditorias.count(), 1)

        self.assertFalse(
            ConteoDetalle.objects.filter(
                sesion=self.sesion,
            ).exists()
        )

    def test_asociar_y_rechazar_simultaneamente_la_misma_novedad(self):
        producto_nuevo = Producto.objects.create(
            codigo_barras='770000000201',
            descripcion='Producto para asociación concurrente',
            stock_teorico=10,
        )

        novedad = Novedad.objects.create(
            sesion=self.sesion,
            usuario=self.usuario,
            codigo_barras_detectado='770000000201',
            descripcion_manual='Novedad para asociación concurrente',
            motivo='NO_EXISTE',
            cantidad=5,
            producto_catalogo=producto_nuevo,
        )

        barrera = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuro_asociar = executor.submit(
                self.enviar_asociacion_simultanea,
                barrera,
                self.usuario,
                novedad.pk,
                producto_nuevo.pk,
            )
            futuro_rechazar = executor.submit(
                self.enviar_rechazo_simultaneo,
                barrera,
                self.usuario,
                novedad.pk,
            )

            respuesta_asociar = futuro_asociar.result(timeout=60)
            respuesta_rechazar = futuro_rechazar.result(timeout=60)

        self.assertCountEqual(
            [
                respuesta_asociar.status_code,
                respuesta_rechazar.status_code,
            ],
            [302, 404],
        )

        novedad.refresh_from_db()
        self.assertIn(novedad.estado, ['ASOCIADA', 'RECHAZADA'])

        if novedad.estado == 'ASOCIADA':
            base_producto = BaseProducto.objects.get(
                subbase=self.subbase,
                producto=producto_nuevo,
                codigo_barras='770000000201',
            )
            conteo = ConteoDetalle.objects.get(
                sesion=self.sesion,
                base_producto=base_producto,
            )
            self.assertEqual(conteo.cantidad, 5)
            self.assertEqual(
                LogAuditoria.objects.filter(
                    accion='AJUSTE',
                    modelo='Producto',
                    objeto_id=str(producto_nuevo.pk),
                ).count(),
                1,
            )
            self.assertFalse(
                LogAuditoria.objects.filter(
                    accion='RECHAZAR',
                    modelo='Novedad',
                    objeto_id=str(novedad.pk),
                ).exists()
            )
        else:
            self.assertFalse(
                BaseProducto.objects.filter(
                    subbase=self.subbase,
                    producto=producto_nuevo,
                ).exists()
            )
            self.assertFalse(
                ConteoDetalle.objects.filter(
                    sesion=self.sesion,
                ).exists()
            )
            self.assertEqual(
                LogAuditoria.objects.filter(
                    accion='RECHAZAR',
                    modelo='Novedad',
                    objeto_id=str(novedad.pk),
                ).count(),
                1,
            )

    def enviar_conciliacion_simultanea(self, barrera):
        close_old_connections()

        try:
            barrera.wait(timeout=20)
            try:
                subbase, total = aplicar_conciliacion_subbase(
                    subbase_id=self.subbase.pk,
                    base_id=self.base.pk,
                    usuario=self.usuario,
                    ip_direccion='127.0.0.1',
                )
                return 'OK', total
            except ConciliacionError as error:
                return 'ERROR', str(error)
        finally:
            connections.close_all()

    def test_dos_conciliaciones_simultaneas_no_duplican_historial(self):
        # Una sola sesión cerrada es suficiente para conciliar.
        ConteoDetalle.objects.create(
            sesion=self.sesion,
            base_producto=self.base_producto,
            cantidad=12,
            usuario=self.usuario,
        )

        self.sesion.estado = 'CERRADA'
        self.sesion.fecha_fin = timezone.now()
        self.sesion.save(
            update_fields=['estado', 'fecha_fin']
        )

        barrera = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuro_1 = executor.submit(
                self.enviar_conciliacion_simultanea,
                barrera,
            )
            futuro_2 = executor.submit(
                self.enviar_conciliacion_simultanea,
                barrera,
            )

            resultado_1 = futuro_1.result(timeout=60)
            resultado_2 = futuro_2.result(timeout=60)

        estados = [resultado_1[0], resultado_2[0]]
        self.assertCountEqual(estados, ['OK', 'ERROR'])

        resultado_correcto = (
            resultado_1
            if resultado_1[0] == 'OK'
            else resultado_2
        )

        self.assertEqual(resultado_correcto[1], 1)

        self.subbase.refresh_from_db()
        self.assertTrue(self.subbase.conciliacion_aplicada)
        self.assertEqual(self.subbase.estado, 'CERRADA')

        historial = HistorialProducto.objects.filter(
            subbase=self.subbase,
        )

        self.assertEqual(historial.count(), 1)

        registro = historial.get()

        self.assertEqual(registro.cantidad_contada, 12)
        self.assertEqual(registro.stock_teorico, 10)
        self.assertEqual(registro.diferencia, 2)

        self.assertEqual(
            LogAuditoria.objects.filter(
                accion='CONCILIAR',
                modelo='SubBaseInventario',
                objeto_id=str(self.subbase.pk),
            ).count(),
            1,
        )

    def enviar_cierre_simultaneo(self, barrera, sesion_id):
        close_old_connections()

        try:
            cliente = Client()
            cliente.force_login(self.usuario)

            barrera.wait(timeout=20)

            return cliente.post(
                reverse(
                    'inventario:cerrar_sesion',
                    args=[sesion_id],
                )
            )

        finally:
            connections.close_all()

    def test_cerrar_sesion_y_escanear_simultaneamente(self):
        barrera = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuro_escaneo = executor.submit(
                self.enviar_escaneo_simultaneo,
                barrera,
            )
            futuro_cierre = executor.submit(
                self.enviar_cierre_simultaneo,
                barrera,
                self.sesion.pk,
            )

            respuesta_escaneo = futuro_escaneo.result(timeout=60)
            respuesta_cierre = futuro_cierre.result(timeout=60)

        self.assertEqual(respuesta_cierre.status_code, 302)
        self.assertEqual(respuesta_escaneo.status_code, 200)

        datos_escaneo = respuesta_escaneo.json()
        self.assertEqual(datos_escaneo['status'], 'ok')

        # El conteo debe existir independientemente de cuál operación
        # haya obtenido primero el bloqueo.
        conteo = ConteoDetalle.objects.get(
            sesion=self.sesion,
            base_producto=self.base_producto,
        )

        self.assertEqual(conteo.cantidad, 5)

        self.sesion.refresh_from_db()

        if self.sesion.estado == 'CERRADA':
            # El escaneo se registró antes de que se cerrara la sesión.
            self.assertIsNotNone(self.sesion.fecha_fin)
        else:
            # El cierre se intentó antes del escaneo y encontró
            # el producto pendiente. La sesión debe seguir abierta.
            self.assertEqual(self.sesion.estado, 'ABIERTA')
            self.assertIsNone(self.sesion.fecha_fin)

    def enviar_cierre_base_simultaneo(self, barrera, base_id):
        close_old_connections()

        try:
            cliente = Client()
            cliente.force_login(self.usuario)

            barrera.wait(timeout=20)

            return cliente.post(
                reverse(
                    'inventario:cerrar_base_inventario',
                    args=[base_id],
                )
            )

        finally:
            connections.close_all()

    def enviar_creacion_subbase_simultanea(self, barrera, base_id):
        close_old_connections()

        try:
            cliente = Client()
            cliente.force_login(self.usuario)

            # Seleccionar la base antes de iniciar la competencia.
            respuesta_seleccion = cliente.post(
                reverse('inventario:seleccionar_base'),
                data={'base_id': base_id},
            )

            if respuesta_seleccion.status_code != 302:
                return respuesta_seleccion

            barrera.wait(timeout=20)

            return cliente.post(
                reverse('inventario:crear_subbase'),
                data={'nombre_subbase': 'Subbase concurrente'},
            )

        finally:
            connections.close_all()

    def test_cerrar_base_y_crear_subbase_simultaneamente(self):
        # Preparar la subbase inicial como cerrada y conciliada
        # para que la base principal sea candidata a cierre.
        self.subbase.estado = 'CERRADA'
        self.subbase.conciliacion_aplicada = True
        self.subbase.fecha_cierre = timezone.now()
        self.subbase.cerrado_por = self.usuario
        self.subbase.save(
            update_fields=[
                'estado',
                'conciliacion_aplicada',
                'fecha_cierre',
                'cerrado_por',
            ]
        )

        barrera = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuro_cierre = executor.submit(
                self.enviar_cierre_base_simultaneo,
                barrera,
                self.base.pk,
            )
            futuro_creacion = executor.submit(
                self.enviar_creacion_subbase_simultanea,
                barrera,
                self.base.pk,
            )

            respuesta_cierre = futuro_cierre.result(timeout=60)
            respuesta_creacion = futuro_creacion.result(timeout=60)

        self.assertEqual(respuesta_cierre.status_code, 302)
        self.assertEqual(respuesta_creacion.status_code, 302)

        self.base.refresh_from_db()

        subbase_creada = SubBaseInventario.objects.filter(
            base_principal=self.base,
            nombre='Subbase concurrente',
        ).exists()

        if self.base.estado == 'CERRADA':
            # Si ganó el cierre, no debe existir la nueva subbase.
            self.assertIsNotNone(self.base.fecha_cierre)
            self.assertFalse(subbase_creada)
        else:
            # Si ganó la creación, la base debe permanecer activa.
            self.assertEqual(self.base.estado, 'ACTIVA')
            self.assertIsNone(self.base.fecha_cierre)
            self.assertTrue(subbase_creada)


class AdministradoresConcurrentesTests(TransactionTestCase):

    reset_sequences = True

    def setUp(self):
        self.admin_1 = User.objects.create_user(
            username="admin_concurrente_1",
            password="ClaveAdmin123!",
            is_staff=True,
            is_active=True,
        )

        self.admin_2 = User.objects.create_user(
            username="admin_concurrente_2",
            password="ClaveAdmin456!",
            is_staff=True,
            is_active=True,
        )

    def ejecutar_operacion_simultanea(
        self,
        barrera,
        actor_id,
        objetivo_id,
        nombre_url,
        datos=None,
    ):
        close_old_connections()

        try:
            cliente = Client()
            actor = User.objects.get(pk=actor_id)
            cliente.force_login(actor)

            barrera.wait(timeout=20)

            return cliente.post(
                reverse(nombre_url, args=[objetivo_id]),
                data=datos or {},
            )

        finally:
            connections.close_all()

    def ejecutar_dos_operaciones(self, nombre_url, datos=None):
        barrera = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuro_1 = executor.submit(
                self.ejecutar_operacion_simultanea,
                barrera,
                self.admin_1.pk,
                self.admin_2.pk,
                nombre_url,
                datos,
            )

            futuro_2 = executor.submit(
                self.ejecutar_operacion_simultanea,
                barrera,
                self.admin_2.pk,
                self.admin_1.pk,
                nombre_url,
                datos,
            )

            respuesta_1 = futuro_1.result(timeout=60)
            respuesta_2 = futuro_2.result(timeout=60)

        return respuesta_1, respuesta_2

    def test_dos_administradores_no_pueden_quitarse_el_rol_simultaneamente(self):
        respuestas = self.ejecutar_dos_operaciones(
            "inventario:cambiar_rol_usuario",
            {"rol": "operario"},
        )

        estados_http = sorted([
            respuestas[0].status_code,
            respuestas[1].status_code,
        ])

        self.assertEqual(estados_http[0], 200)
        self.assertIn(estados_http[1], [400, 403, 302])

        administradores_activos = User.objects.filter(
            is_staff=True,
            is_active=True,
        ).count()

        self.assertGreaterEqual(administradores_activos, 1)

    def test_dos_administradores_no_pueden_desactivarse_simultaneamente(self):
        respuestas = self.ejecutar_dos_operaciones(
            "inventario:toggle_usuario",
        )

        estados_http = sorted([
            respuestas[0].status_code,
            respuestas[1].status_code,
        ])

        self.assertEqual(estados_http[0], 200)
        self.assertIn(estados_http[1], [400, 403, 302])

        administradores_activos = User.objects.filter(
            is_staff=True,
            is_active=True,
        ).count()

        self.assertGreaterEqual(administradores_activos, 1)