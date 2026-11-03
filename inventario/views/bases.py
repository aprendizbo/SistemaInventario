from django.db import transaction
from django.shortcuts import get_object_or_404, render, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.utils import timezone
from django.db.models import Sum

from ..models import (
    BaseInventario,
    BaseProducto,
    BaseProductoUbicacion,
    HistorialProductoUbicacion,
    Producto,
    StockUbicacion,
    ConteoDetalle,
    HistorialProducto,
    SesionInventario,
    LogAuditoria,
)


# ============================================================
# FUNCIONES AUXILIARES (Exportadas a otros módulos)
# ============================================================

def get_client_ip(request):
    """Obtiene la IP del cliente."""
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0]
    return request.META.get('REMOTE_ADDR')


def get_base_activa():
    """Obtiene la base de inventario actualmente activa."""
    return (
        BaseInventario.objects
        .filter(
            estado='ACTIVA',
            conciliacion_aplicada=False,
            fecha_cierre__isnull=True
        )
        .order_by('-id')
        .first()
    )


# ============================================================
# LISTAR BASES DE INVENTARIO
# ============================================================

@login_required
def bases_productos(request):
    bases = BaseInventario.objects.select_related(
        'creado_por',
        'cerrado_por'
    ).order_by('-fecha_creacion')

    return render(
        request,
        'inventario/bases_productos.html',
        {
            'bases': bases,
        }
    )


# ============================================================
# CREAR BASE DE INVENTARIO
# ============================================================

@login_required
@require_POST
def crear_base_inventario(request):
    nombre = request.POST.get('nombre_base', '').strip()
    if not nombre:
        nombre = f"Inventario {timezone.now().strftime('%Y-%m-%d %H:%M')}"

    try:
        with transaction.atomic():
            # Bloquear el último registro para evitar
            # creaciones simultáneas de bases activas.
            BaseInventario.objects.select_for_update().order_by('-id').first()

            # Comprobar dentro de la transacción si ya existe
            # una base activa.
            base_existente = BaseInventario.objects.filter(
                estado='ACTIVA',
                conciliacion_aplicada=False,
                fecha_cierre__isnull=True
            ).first()

            if base_existente:
                messages.error(
                    request,
                    'Ya existe una base de inventario activa. '
                    'Debe finalizarse su proceso antes de crear otra.'
                )
                return redirect('inventario:bases_productos')

            base = BaseInventario.objects.create(
                nombre=nombre,
                estado='ACTIVA',
                creado_por=request.user
            )

            # ====================================================
            # 6. AUDITORÍA
            # ====================================================

            LogAuditoria.objects.create(
                usuario=request.user,
                accion='CREAR',
                modelo='BaseInventario',
                objeto_id=str(base.id),
                descripcion=(
                    f'Se creó la base de inventario '
                    f'"{base.nombre}". '
                    'La base se creó vacía. '
                    'Los productos se cargarán desde el Excel.'
                ),
                ip_direccion=get_client_ip(request)
            )

        # ========================================================
        # 7. MENSAJE
        # ========================================================

        messages.success(
            request,
            (
                f'Base "{base.nombre}" creada correctamente. '
                'La base comienza vacía. Importa el Excel para cargar los productos.'
            )
        )

    except Exception as e:

        messages.error(
            request,
            f'No fue posible crear la base: {str(e)}'
        )

    return redirect(
        'inventario:bases_productos'
    )


# ============================================================
# CERRAR BASE DE INVENTARIO
# ============================================================

@login_required
@require_POST
def cerrar_base_inventario(request, base_id):

    # CIERRE EXCLUSIVO MEDIANTE CONCILIACION
    messages.error(
        request,
        'Esta base debe cerrarse mediante la conciliación validada. '
        'El cierre directo está deshabilitado para proteger el historial.'
    )
    return redirect('inventario:panel_sesiones')

    base = get_object_or_404(
        BaseInventario,
        id=base_id,
        estado='ACTIVA'
    )

    try:
        with transaction.atomic():

            # =====================================================
            # 1. TODAS LAS SESIONES DE ESTA BASE
            # =====================================================

            sesiones = SesionInventario.objects.filter(
                base=base
            ).order_by('id')

            # No permitir cerrar la base mientras exista
            # una sesión abierta.
            sesiones_abiertas = sesiones.filter(
                estado='ABIERTA'
            ).count()

            if sesiones_abiertas > 0:
                messages.error(
                    request,
                    (
                        f'No se puede cerrar la base "{base.nombre}". '
                        f'Existen {sesiones_abiertas} sesión(es) '
                        f'abierta(s). Debe cerrarlas primero.'
                    )
                )
                return redirect('inventario:panel_sesiones')

            # =====================================================
            # 2. PRODUCTOS ACTUALES
            # =====================================================

            productos = Producto.objects.select_related(
                'ubicacion'
            ).all()

            cantidad_productos = productos.count()

            # =====================================================
            # 3. CREAR SNAPSHOT HISTÓRICO
            # =====================================================
            #
            # IMPORTANTE:
            # NO se elimina Producto.
            # NO se elimina ConteoDetalle.
            #
            # El historial guarda una fotografía del inventario
            # en el momento en que se cierra la base.
            #

            for producto in productos:

                # ========================================================
                # FOTOGRAFÍA FINAL DEL MAESTRO
                # ========================================================
                # El histórico representa el estado final del inventario
                # al momento de cerrar la base.
                #
                # NO se suman los conteos de las diferentes sesiones,
                # porque cada sesión es un conteo independiente.
                # ========================================================

                cantidad_contada = producto.stock_teorico

                diferencia = 0

                HistorialProducto.objects.create(
                    base=base,
                    codigo_barras=producto.codigo_barras,
                    descripcion=producto.descripcion,
                    stock_teorico=producto.stock_teorico,

                    rack=(
                        producto.ubicacion.rack
                        if producto.ubicacion
                        else ''
                    ),

                    espacio=(
                        producto.ubicacion.espacio
                        if producto.ubicacion
                        else ''
                    ),

                    nivel=(
                        producto.ubicacion.nivel
                        if producto.ubicacion
                        else ''
                    ),

                    cantidad_contada=cantidad_contada,
                    diferencia=diferencia
                )

                # ========================================================
                # FOTOGRAFÍA HISTÓRICA POR UBICACIÓN
                # ========================================================
                stocks_historicos = (
                    StockUbicacion.objects
                    .select_related(
                        'producto',
                        'ubicacion'
                    )
                    .filter(
                        producto=producto,
                        cantidad__gt=0
                    )
                )

                for stock_historico in stocks_historicos:
                    HistorialProductoUbicacion.objects.create(
                        base=base,
                        producto=producto,
                        ubicacion=stock_historico.ubicacion,
                        cantidad=stock_historico.cantidad,
                    )

            # =====================================================
            # 4. CERRAR LA BASE
            # =====================================================

            base.estado = 'CERRADA'
            base.fecha_cierre = timezone.now()
            base.cerrado_por = request.user

            base.save(
                update_fields=[
                    'estado',
                    'fecha_cierre',
                    'cerrado_por'
                ]
            )

            # =====================================================
            # 5. CONSERVAR LOS CONTEOS
            # =====================================================
            #
            # Los ConteoDetalle forman parte de la trazabilidad
            # histórica y NO se eliminan.
            #

            # =====================================================
            # 6. CONSERVAR EL MAESTRO DE PRODUCTOS
            # =====================================================
            #
            # Los productos NO se eliminan.
            #
            # El Maestro de Productos representa los artículos
            # actuales de la empresa.
            #
            # La fotografía de esta base queda almacenada en
            # HistorialProducto.
            #

            # =====================================================
            # 7. AUDITORÍA
            # =====================================================

            LogAuditoria.objects.create(
                usuario=request.user,
                accion='MODIFICAR',
                modelo='BaseInventario',
                objeto_id=str(base.id),
                descripcion=(
                    f'Se cerró la base "{base.nombre}". '
                    f'Se archivaron {cantidad_productos} productos '
                    f'en el historial. '
                    f'El Maestro de Productos y los conteos históricos '
                    f'fueron conservados para mantener la trazabilidad.'
                ),
                ip_direccion=get_client_ip(request)
            )

        messages.success(
            request,
            (
                f'La base "{base.nombre}" fue cerrada correctamente. '
                f'{cantidad_productos} productos fueron archivados '
                f'en el historial. '
                f'El Maestro de Productos se conserva para el siguiente '
                f'inventario.'
            )
        )

    except Exception as e:

        messages.error(
            request,
            f'No fue posible cerrar la base: {str(e)}'
        )

    return redirect('inventario:panel_sesiones')