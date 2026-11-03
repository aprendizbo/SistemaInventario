from django.shortcuts import get_object_or_404, render, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.contrib import messages
from django.db import transaction

from ..models import (
    SesionInventario,
    LogAuditoria,
    BaseInventario,
)

from .bases import get_client_ip


# ============================================================
# PANEL DE SESIONES
# ============================================================

@login_required
def panel_sesiones(request):

    sesiones = (
        SesionInventario.objects
        .select_related(
            'base',
            'creado_por'
        )
        .order_by('-id')
    )

    return render(
        request,
        'inventario/panel_sesiones.html',
        {
            'sesiones': sesiones
        }
    )


# ============================================================
# CREAR SESIÓN
# ============================================================

@login_required
@require_POST
def crear_sesion(request):
    nombre = request.POST.get(
        'nombre_sesion',
        ''
    ).strip()

    if not nombre:
        messages.error(
            request,
            'Debes ingresar un nombre para la sesión de inventario.'
        )
        return redirect('inventario:panel_sesiones')

    if len(nombre) > 150:
        messages.error(
            request,
            'El nombre de la sesión no puede superar los 150 caracteres.'
        )
        return redirect('inventario:panel_sesiones')

    try:
        with transaction.atomic():
            # Bloquear la base activa para evitar creaciones simultáneas
            base_activa = (
                BaseInventario.objects
                .select_for_update()
                .filter(
                    estado='ACTIVA',
                    conciliacion_aplicada=False,
                    fecha_cierre__isnull=True
                )
                .order_by('-id')
                .first()
            )

            if not base_activa:
                messages.error(
                    request,
                    (
                        'No existe una Base de Inventario activa y sin conciliar. '
                        'Debe crear una base antes de abrir una sesión.'
                    )
                )
                return redirect('inventario:panel_sesiones')

            # No permitir sesiones sin una importación de Excel.
            if not base_activa.excel_importado:
                messages.error(
                    request,
                    (
                        f'La base "{base_activa.nombre}" todavía no tiene '
                        'una importación de Excel. Debe importar los '
                        'productos antes de crear sesiones.'
                    )
                )
                return redirect('inventario:panel_sesiones')

            # ========================================================
            # LÍMITE DE TRES SESIONES POR BASE
            total_sesiones = SesionInventario.objects.filter(base=base_activa).count()
            if total_sesiones >= 3:
                messages.error(
                    request,
                    f'La base "{base_activa.nombre}" ya tiene sus tres sesiones de inventario.'
                )
                return redirect('inventario:panel_sesiones')

            # ========================================================
            # CREAR SESIÓN
            # ========================================================

            sesion = SesionInventario.objects.create(
                nombre=nombre,
                estado='ABIERTA',
                creado_por=request.user,
                base=base_activa
            )

            # =================================================
            # AUDITORÍA
            # =================================================

            LogAuditoria.objects.create(
                usuario=request.user,
                accion='CREAR',
                modelo='SesionInventario',
                objeto_id=str(sesion.id),
                descripcion=(
                    f"Apertura de nueva sesión de inventario: "
                    f"{sesion.nombre}. "
                    f"Base asociada: "
                    f"{base_activa.nombre}."
                ),
                ip_direccion=get_client_ip(request)
            )

        # Mensaje de éxito fuera de la transacción para enviarlo al usuario
        messages.success(
            request,
            (
                f'Sesión "{sesion.nombre}" creada '
                f'correctamente en la base '
                f'"{base_activa.nombre}".'
            )
        )

    except Exception as e:
        messages.error(
            request,
            (
                'No fue posible crear la sesión. '
                f'Detalle: {str(e)}'
            )
        )

    return redirect('inventario:panel_sesiones')


# ============================================================
# MODIFICAR NOMBRE DE SESIÓN
# ============================================================

@login_required
@require_POST
def modificar_nombre_sesion(request, sesion_id):
    sesion = get_object_or_404(
        SesionInventario.objects.select_related('base'),
        id=sesion_id
    )

    if sesion.estado != 'ABIERTA':
        messages.error(
            request,
            'No se puede modificar el nombre de una sesión que ya está cerrada.'
        )
        return redirect('inventario:panel_sesiones')

    if (
        sesion.base is None
        or sesion.base.estado != 'ACTIVA'
        or sesion.base.conciliacion_aplicada
        or sesion.base.fecha_cierre is not None
    ):
        messages.error(
            request,
            'No se puede modificar la sesión porque su base '
            'no está activa o ya fue conciliada.'
        )
        return redirect('inventario:panel_sesiones')

    nuevo_nombre = request.POST.get(
        'nombre_sesion',
        ''
    ).strip()

    if not nuevo_nombre:
        messages.error(
            request,
            'El nombre de la sesión no puede estar vacío.'
        )
        return redirect('inventario:panel_sesiones')

    if len(nuevo_nombre) > 150:
        messages.error(
            request,
            'El nombre no puede superar los 150 caracteres.'
        )
        return redirect('inventario:panel_sesiones')

    nombre_anterior = sesion.nombre
    sesion.nombre = nuevo_nombre
    sesion.save(update_fields=['nombre'])

    LogAuditoria.objects.create(
        usuario=request.user,
        accion='MODIFICAR',
        modelo='SesionInventario',
        objeto_id=str(sesion.id),
        descripcion=f'Cambio de nombre de sesión de "{nombre_anterior}" a "{nuevo_nombre}".',
        ip_direccion=get_client_ip(request)
    )

    messages.success(
        request,
        f'Nombre de la sesión actualizado a "{nuevo_nombre}".'
    )

    return redirect('inventario:panel_sesiones')


# ============================================================
# CERRAR SESIÓN
# ============================================================

@login_required
@require_POST
def cerrar_sesion(request, sesion_id):
    try:
        # Obtener primero el ID de la base asociada.
        base_id = (
            SesionInventario.objects
            .filter(id=sesion_id)
            .values_list('base_id', flat=True)
            .get()
        )

        if base_id is None:
            messages.error(
                request,
                'No se puede cerrar la sesión porque no tiene una base asociada.'
            )
            return redirect('inventario:panel_sesiones')

        with transaction.atomic():
            # 1. BLOQUEAR PRIMERO LA BASE.
            base = (
                BaseInventario.objects
                .select_for_update()
                .get(id=base_id)
            )

            if (
                base.estado != 'ACTIVA'
                or base.conciliacion_aplicada
                or base.fecha_cierre is not None
            ):
                messages.error(
                    request,
                    'No se puede cerrar la sesión porque su base '
                    'no está activa o ya fue conciliada.'
                )
                return redirect('inventario:panel_sesiones')

            # 2. BLOQUEAR LA SESIÓN LUEGO DE LA BASE.
            sesion = (
                SesionInventario.objects
                .select_for_update()
                .get(id=sesion_id)
            )

            if sesion.estado == 'CERRADA':
                messages.error(
                    request,
                    f'La sesión "{sesion.nombre}" ya se encuentra cerrada.'
                )
                return redirect('inventario:panel_sesiones')

            sesion.estado = 'CERRADA'
            sesion.fecha_fin = timezone.now()

            sesion.save(
                update_fields=[
                    'estado',
                    'fecha_fin'
                ]
            )

            # =================================================
            # AUDITORÍA
            # =================================================

            LogAuditoria.objects.create(
                usuario=request.user,
                accion='MODIFICAR',
                modelo='SesionInventario',
                objeto_id=str(sesion.id),
                descripcion=(
                    f"Cierre de sesión de inventario: "
                    f"{sesion.nombre}."
                ),
                ip_direccion=get_client_ip(request)
            )

        messages.success(
            request,
            (
                f'Sesión "{sesion.nombre}" '
                f'cerrada correctamente.'
            )
        )

    except SesionInventario.DoesNotExist:
        messages.error(
            request,
            'La sesión que intentas cerrar no existe.'
        )
    except Exception as e:
        messages.error(
            request,
            (
                'No fue posible cerrar la sesión. '
                f'Detalle: {str(e)}'
            )
        )

    return redirect(
        'inventario:panel_sesiones'
    )


# ============================================================
# ELIMINAR SESIÓN - DESHABILITADO
# ============================================================

@login_required
@require_POST
def eliminar_sesion(request, sesion_id):
    messages.error(
        request,
        (
            'La eliminación de sesiones está deshabilitada. '
            'Los registros históricos de inventario deben conservarse.'
        )
    )
    return redirect(
        'inventario:panel_sesiones'
    )