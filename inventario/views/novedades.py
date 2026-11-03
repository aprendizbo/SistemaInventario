
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import F
from django.core.exceptions import ValidationError

from ..models import (
    Novedad,
    Producto,
    BaseInventario,
    BaseProducto,
    SesionInventario,
    ConteoDetalle,
    LogAuditoria,
)

from .bases import get_client_ip


def _obtener_novedad_validada(novedad_id):
    """
    Bloquea y valida la base, la sesión y la novedad.
    Mantiene el orden de bloqueo: Base -> Sesión -> Novedad.
    Solo permite gestionar novedades pendientes.
    """
    referencia = get_object_or_404(
        Novedad.objects.select_related('sesion'),
        id=novedad_id
    )

    sesion_id = referencia.sesion_id
    base_id = referencia.sesion.base_id

    if not base_id:
        raise ValidationError('La sesión no está asociada a una base.')

    base = BaseInventario.objects.select_for_update().get(id=base_id)

    if (
        base.estado != 'ACTIVA'
        or base.fecha_cierre is not None
    ):
        raise ValidationError('La base ya no está activa o se encuentra cerrada.')

    if base.conciliacion_aplicada:
        raise ValidationError('La base ya fue conciliada.')

    if not base.excel_importado:
        raise ValidationError('La base todavía no tiene un Excel importado.')

    sesion = SesionInventario.objects.select_for_update().get(
        id=sesion_id
    )

    if sesion.estado != 'ABIERTA':
        raise ValidationError('La sesión ya está cerrada.')

    novedad = get_object_or_404(
        Novedad.objects.select_for_update(),
        id=novedad_id,
        sesion=sesion,
        estado='PENDIENTE'
    )

    return base, sesion, novedad


def _registrar_conteo(novedad, producto):
    """
    Consolida la cantidad de la novedad en el conteo de su sesión.
    """
    conteo, creado = ConteoDetalle.objects.get_or_create(
        sesion=novedad.sesion,
        producto=producto,
        defaults={
            'cantidad': novedad.cantidad,
            'usuario': novedad.usuario,
        }
    )

    if not creado:
        ConteoDetalle.objects.filter(id=conteo.id).update(
            cantidad=F('cantidad') + novedad.cantidad
        )


def _registrar_auditoria(request, producto, descripcion):
    LogAuditoria.objects.create(
        usuario=request.user,
        accion='CONCILIAR',
        modelo='Producto',
        objeto_id=str(producto.id),
        descripcion=descripcion,
        ip_direccion=get_client_ip(request)
    )


@login_required
def lista_novedades(request):
    novedades = Novedad.objects.select_related(
        'sesion',
        'sesion__base',
        'usuario'
    ).filter(
        estado='PENDIENTE',
        sesion__base__estado='ACTIVA',
        sesion__base__conciliacion_aplicada=False,
        sesion__base__fecha_cierre__isnull=True,
        sesion__base__excel_importado=True,
        sesion__estado='ABIERTA'
    ).order_by('-id')

    return render(
        request,
        'inventario/novedades.html',
        {'novedades': novedades}
    )


@login_required
def asociar_novedad(request, novedad_id):
    referencia = get_object_or_404(
        Novedad.objects.select_related('sesion'),
        id=novedad_id,
        estado='PENDIENTE'
    )

    if request.method == 'POST':
        try:
            with transaction.atomic():
                base, sesion, novedad = _obtener_novedad_validada(
                    novedad_id
                )

                producto_id = request.POST.get('producto_id')

                if not producto_id:
                    raise ValidationError(
                        'Debe seleccionar un producto.'
                    )

                producto = get_object_or_404(
                    Producto.objects.select_for_update(),
                    id=producto_id,
                    estado='ACTIVO'
                )

                codigo_detectado = (
                    novedad.codigo_barras_detectado or ''
                ).strip()

                if not codigo_detectado:
                    raise ValidationError(
                        'La novedad no tiene un código de barras válido.'
                    )

                if BaseProducto.objects.filter(
                    base=base,
                    codigo_barras=codigo_detectado
                ).exists():
                    raise ValidationError(
                        'Ese código ya está registrado en esta base.'
                    )

                if BaseProducto.objects.filter(
                    base=base,
                    producto=producto
                ).exists():
                    raise ValidationError(
                        'El producto seleccionado ya está asociado a esta base.'
                    )

                BaseProducto.objects.create(
                    base=base,
                    producto=producto,
                    codigo_barras=codigo_detectado,
                    descripcion=producto.descripcion,
                    stock_teorico=producto.stock_teorico,
                    rack=(
                        producto.ubicacion.rack
                        if producto.ubicacion_id else ''
                    ),
                    espacio=(
                        producto.ubicacion.espacio
                        if producto.ubicacion_id else ''
                    ),
                    nivel=(
                        producto.ubicacion.nivel
                        if producto.ubicacion_id else ''
                    )
                )

                _registrar_conteo(novedad, producto)

                codigo_original = producto.codigo_barras
                cantidad = novedad.cantidad

                _registrar_auditoria(
                    request,
                    producto,
                    (
                        f"Novedad conciliada en la base {base.nombre}. "
                        f"Código detectado: '{codigo_detectado}'. "
                        f"Código original del producto conservado: "
                        f"'{codigo_original}'. "
                        f"Cantidad incorporada: {cantidad}."
                    )
                )

                novedad.estado = 'ASOCIADA'
                novedad.save(update_fields=['estado'])

            messages.success(
                request,
                'Novedad conciliada. El producto fue asociado a la base '
                'y la novedad quedó conservada en el historial.'
            )
            return redirect('inventario:lista_novedades')

        except (ValidationError, ValueError) as error:
            messages.error(request, str(error))

    productos = Producto.objects.filter(
        estado='ACTIVO'
    ).order_by('descripcion')

    return render(
        request,
        'inventario/asociar_novedad.html',
        {
            'novedad': referencia,
            'productos': productos,
        }
    )


@login_required
def crear_desde_novedad(request, novedad_id):
    referencia = get_object_or_404(
        Novedad.objects.select_related('sesion'),
        id=novedad_id,
        estado='PENDIENTE'
    )

    if request.method == 'POST':
        try:
            with transaction.atomic():
                base, sesion, novedad = _obtener_novedad_validada(
                    novedad_id
                )

                codigo = (
                    novedad.codigo_barras_detectado or ''
                ).strip()

                descripcion = request.POST.get(
                    'descripcion', ''
                ).strip()

                if not codigo:
                    raise ValidationError(
                        'La novedad no tiene un código de barras válido.'
                    )

                if not descripcion:
                    raise ValidationError(
                        'Debe ingresar la descripción del producto.'
                    )

                if len(descripcion) > 255:
                    raise ValidationError(
                        'La descripción no puede superar 255 caracteres.'
                    )

                if Producto.objects.filter(
                    codigo_barras_activo=codigo
                ).exists():
                    raise ValidationError(
                        'Ya existe un producto activo con ese código. '
                        'Utilice la opción Enlazar para asociarlo.'
                    )

                try:
                    stock_inicial = int(
                        request.POST.get('stock_teorico') or 0
                    )
                except (TypeError, ValueError):
                    raise ValidationError(
                        'El stock teórico debe ser un número entero.'
                    )

                if stock_inicial < 0:
                    raise ValidationError(
                        'El stock teórico no puede ser negativo.'
                    )

                producto = Producto.objects.create(
                    estado='ACTIVO',
                    codigo_barras=codigo,
                    numero_articulo='',
                    precio_articulo=0,
                    descripcion=descripcion,
                    stock_teorico=stock_inicial,
                    ubicacion=None
                )

                BaseProducto.objects.create(
                    base=base,
                    producto=producto,
                    codigo_barras=codigo,
                    descripcion=descripcion,
                    stock_teorico=stock_inicial,
                    rack='',
                    espacio='',
                    nivel=''
                )

                _registrar_conteo(novedad, producto)

                cantidad = novedad.cantidad

                _registrar_auditoria(
                    request,
                    producto,
                    (
                        f"Producto creado desde novedad y asociado a "
                        f"la base {base.nombre}. "
                        f"Código: '{codigo}'. "
                        f"Cantidad contabilizada: {cantidad}."
                    )
                )

                novedad.estado = 'CREADA'
                novedad.save(update_fields=['estado'])

            messages.success(
                request,
                'Producto creado y asociado correctamente. '
                'La novedad quedó conservada en el historial.'
            )
            return redirect('inventario:lista_novedades')

        except (ValidationError, ValueError) as error:
            messages.error(request, str(error))

    return render(
        request,
        'inventario/crear_desde_novedad.html',
        {'novedad': referencia}
    )


@login_required
def rechazar_novedad(request, novedad_id):
    if request.method != 'POST':
        return redirect('inventario:lista_novedades')

    try:
        with transaction.atomic():
            base, sesion, novedad = _obtener_novedad_validada(
                novedad_id
            )

            codigo = novedad.codigo_barras_detectado or ''
            cantidad = novedad.cantidad
            novedad_id_registro = novedad.id

            LogAuditoria.objects.create(
                usuario=request.user,
                accion='RECHAZAR',
                modelo='Novedad',
                objeto_id=str(novedad_id_registro),
                descripcion=(
                    f"Novedad rechazada en la base {base.nombre}. "
                    f"Código detectado: '{codigo}'. "
                    f"Cantidad registrada: {cantidad}. "
                    f"No se modificaron productos ni conteos. "
                    f"La novedad se conservó en el historial."
                ),
                ip_direccion=get_client_ip(request)
            )

            novedad.estado = 'RECHAZADA'
            novedad.save(update_fields=['estado'])

        messages.success(
            request,
            'La novedad fue rechazada y conservada en el historial. '
            'No se eliminaron registros.'
        )

    except (ValidationError, ValueError) as error:
        messages.error(request, str(error))

    return redirect('inventario:lista_novedades')
