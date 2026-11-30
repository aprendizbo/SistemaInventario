from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from ..models import Bodega, BaseInventario, LogAuditoria
from ..utils import get_client_ip


User = get_user_model()


def _es_administrador(request):
    return (
        request.user.is_authenticated
        and request.user.is_active
        and request.user.is_staff
    )


def _obtener_administrador_actual(request):
    """
    Revalida y bloquea al administrador dentro de la transacción.
    """
    return (
        User.objects.select_for_update()
        .filter(
            pk=request.user.pk,
            is_active=True,
            is_staff=True,
        )
        .first()
    )


def _registrar_auditoria_bodega(request, actor, accion, bodega, descripcion):
    LogAuditoria.objects.create(
        usuario=actor,
        accion=accion,
        modelo='Bodega',
        objeto_id=str(bodega.pk),
        descripcion=descripcion,
        ip_direccion=get_client_ip(request),
    )


@login_required
def lista_bodegas(request):
    if not _es_administrador(request):
        messages.error(
            request,
            'No tiene permisos para administrar las bodegas.',
        )
        return redirect('inventario:bases_productos')

    bodegas = (
        Bodega.objects
        .annotate(
            total_inventarios=Count('inventarios', distinct=True),
            inventarios_abiertos=Count(
                'inventarios',
                filter=Q(
                    inventarios__estado='ACTIVA',
                    inventarios__fecha_cierre__isnull=True,
                ),
                distinct=True,
            ),
        )
        .order_by('nombre', 'sigla')
    )

    return render(
        request,
        'inventario/bodegas.html',
        {'bodegas': bodegas},
    )


@login_required
@require_POST
def crear_bodega(request):
    if not _es_administrador(request):
        messages.error(request, 'No tienes permisos para crear bodegas.')
        return redirect('inventario:bases_productos')

    nombre = request.POST.get('nombre', '').strip()
    sigla = request.POST.get('sigla', '').strip().upper()

    if not nombre or not sigla:
        messages.error(request, 'Debes indicar el nombre y la sigla.')
        return redirect('inventario:lista_bodegas')

    if len(nombre) > 150 or len(sigla) > 20:
        messages.error(
            request,
            'El nombre admite máximo 150 caracteres y la sigla 20.',
        )
        return redirect('inventario:lista_bodegas')

    try:
        with transaction.atomic():
            actor = _obtener_administrador_actual(request)

            if actor is None:
                messages.error(
                    request,
                    'Tu cuenta ya no tiene permisos de administrador.',
                )
                return redirect('inventario:bases_productos')

            if Bodega.objects.filter(sigla__iexact=sigla).exists():
                messages.error(
                    request,
                    f'Ya existe una bodega registrada con la sigla {sigla}.',
                )
                return redirect('inventario:lista_bodegas')

            bodega = Bodega.objects.create(
                nombre=nombre,
                sigla=sigla,
                activa=True,
            )

            _registrar_auditoria_bodega(
                request,
                actor,
                'CREAR',
                bodega,
                f'Se creó la bodega "{bodega.nombre}" '
                f'con la sigla "{bodega.sigla}".',
            )

    except IntegrityError:
        messages.error(
            request,
            'No se pudo crear la bodega porque su sigla ya está registrada.',
        )
        return redirect('inventario:lista_bodegas')

    messages.success(
        request,
        f'Bodega "{bodega.nombre}" creada correctamente.',
    )
    return redirect('inventario:lista_bodegas')


@login_required
@require_POST
def editar_bodega(request, bodega_id):
    if not _es_administrador(request):
        messages.error(request, 'No tienes permisos para editar bodegas.')
        return redirect('inventario:bases_productos')

    nombre = request.POST.get('nombre', '').strip()
    sigla = request.POST.get('sigla', '').strip().upper()

    if not nombre or not sigla:
        messages.error(request, 'El nombre y la sigla son obligatorios.')
        return redirect('inventario:lista_bodegas')

    if len(nombre) > 150 or len(sigla) > 20:
        messages.error(
            request,
            'El nombre admite máximo 150 caracteres y la sigla 20.',
        )
        return redirect('inventario:lista_bodegas')

    try:
        with transaction.atomic():
            actor = _obtener_administrador_actual(request)

            if actor is None:
                messages.error(
                    request,
                    'Tu cuenta ya no tiene permisos de administrador.',
                )
                return redirect('inventario:bases_productos')

            bodega = (
                Bodega.objects
                .select_for_update()
                .filter(pk=bodega_id)
                .first()
            )

            if bodega is None:
                messages.error(request, 'La bodega no existe.')
                return redirect('inventario:lista_bodegas')

            duplicada = Bodega.objects.filter(
                sigla__iexact=sigla,
            ).exclude(
                pk=bodega.pk,
            ).exists()

            if duplicada:
                messages.error(
                    request,
                    f'La sigla "{sigla}" ya pertenece a otra bodega.',
                )
                return redirect('inventario:lista_bodegas')

            nombre_anterior = bodega.nombre
            sigla_anterior = bodega.sigla

            bodega.nombre = nombre
            bodega.sigla = sigla
            bodega.save(update_fields=['nombre', 'sigla'])

            _registrar_auditoria_bodega(
                request,
                actor,
                'MODIFICAR',
                bodega,
                (
                    f'Se modificó la bodega ID {bodega.pk}. '
                    f'Nombre: "{nombre_anterior}" → "{nombre}". '
                    f'Sigla: "{sigla_anterior}" → "{sigla}".'
                ),
            )

    except IntegrityError:
        messages.error(
            request,
            'No se pudo guardar el cambio porque la sigla ya está registrada.',
        )
        return redirect('inventario:lista_bodegas')

    messages.success(
        request,
        f'Bodega "{bodega.nombre}" actualizada correctamente.',
    )
    return redirect('inventario:lista_bodegas')


@login_required
@require_POST
def cambiar_estado_bodega(request, bodega_id):
    if not _es_administrador(request):
        messages.error(
            request,
            'No tienes permisos para cambiar el estado de las bodegas.',
        )
        return redirect('inventario:bases_productos')

    with transaction.atomic():
        actor = _obtener_administrador_actual(request)

        if actor is None:
            messages.error(
                request,
                'Tu cuenta ya no tiene permisos de administrador.',
            )
            return redirect('inventario:bases_productos')

        bodega = (
            Bodega.objects
            .select_for_update()
            .filter(pk=bodega_id)
            .first()
        )

        if bodega is None:
            messages.error(request, 'La bodega no existe.')
            return redirect('inventario:lista_bodegas')

        bodega.activa = not bodega.activa
        bodega.save(update_fields=['activa'])

        if bodega.activa:
            accion = 'MODIFICAR'
            descripcion = (
                f'Se reactivó la bodega "{bodega.nombre}" '
                f'({bodega.sigla}).'
            )
            mensaje = f'Bodega "{bodega.nombre}" reactivada.'
        else:
            accion = 'MODIFICAR'
            descripcion = (
                f'Se desactivó la bodega "{bodega.nombre}" '
                f'({bodega.sigla}). Los inventarios históricos '
                'y los inventarios abiertos no fueron modificados.'
            )
            mensaje = (
                f'Bodega "{bodega.nombre}" desactivada. '
                'Sus inventarios existentes se conservaron.'
            )

        _registrar_auditoria_bodega(
            request,
            actor,
            accion,
            bodega,
            descripcion,
        )

    messages.success(request, mensaje)
    return redirect('inventario:lista_bodegas')
