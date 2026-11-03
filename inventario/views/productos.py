import re
import unicodedata
import pandas as pd
from django.db import transaction

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from ..models import (
    BaseInventario,
    Producto,
    Ubicacion,
    LogAuditoria,
    BaseProducto,
)
from ..forms import ProductoForm
from ..admin import ProductoResource

# Importamos las funciones auxiliares desde bases.py
from .bases import get_client_ip, get_base_activa


@login_required
def lista_productos(request):
    query = request.GET.get('q', '').strip()

    # Obtener la base de inventario actualmente activa
    base_activa = get_base_activa()

    if base_activa:
        productos_list = (
            Producto.objects
            .filter(
                estado='ACTIVO',
                bases_historicas__base=base_activa
            )
            .prefetch_related(
                'stocks_por_ubicacion__ubicacion'
            )
            .distinct()
            .order_by('-id')
        )
    else:
        productos_list = Producto.objects.none()

    if query:
        productos_list = productos_list.filter(
            Q(codigo_barras__icontains=query) |
            Q(descripcion__icontains=query)
        )

    paginator = Paginator(productos_list, 50)

    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        'inventario/lista_productos.html',
        {
            'page_obj': page_obj,
            'query': query,
            'base_activa': base_activa,
        }
    )


@login_required
def importar_productos(request):
    if request.method == 'POST' and request.FILES.get('archivo_excel'):
        base_activa = get_base_activa()
        if base_activa and (
            base_activa.excel_importado
            or BaseProducto.objects.filter(base=base_activa).exists()
        ):
            messages.error(
                request,
                'No se puede importar el Excel en esta base porque ya fue '
                'importada o contiene productos asociados. Cree una base '
                'nueva y vacía para realizar otra importación.'
            )
            return redirect('inventario:lista_productos')

    if request.method != 'POST' or not request.FILES.get('archivo_excel'):
        return render(
            request,
            'inventario/importar_productos.html'
        )

    excel_file = request.FILES['archivo_excel']

    try:
        # ============================================================
        # 1. BASE ACTIVA OBLIGATORIA
        # ============================================================
        base_activa = get_base_activa()

        if not base_activa:
            messages.error(
                request,
                'No existe una base de inventario activa. '
                'Debe crear una base antes de importar productos.'
            )
            return redirect('inventario:lista_productos')

        # ============================================================
        # 2. VALIDAR EXTENSIÓN
        # ============================================================
        nombre_archivo = excel_file.name.lower()

        extensiones_permitidas = (
            '.xlsx',
            '.xls',
            '.csv',
            '.ods',
        )

        if not nombre_archivo.endswith(extensiones_permitidas):
            messages.error(
                request,
                'Formato no permitido. Use archivos XLSX, XLS, CSV u ODS.'
            )
            return redirect('inventario:lista_productos')

        # ============================================================
        # 3. LEER ARCHIVO
        # ============================================================
        if nombre_archivo.endswith('.csv'):
            try:
                df = pd.read_csv(
                    excel_file,
                    dtype=str,
                    sep=None,
                    engine='python'
                )
            except Exception:
                excel_file.seek(0)
                df = pd.read_csv(
                    excel_file,
                    dtype=str,
                    encoding='latin1',
                    sep=None,
                    engine='python'
                )

        elif nombre_archivo.endswith('.ods'):
            df = pd.read_excel(
                excel_file,
                engine='odf',
                dtype=str
            )

        else:
            df = pd.read_excel(
                excel_file,
                dtype=str
            )

        # ============================================================
        # 4. VALIDAR QUE TENGA DATOS
        # ============================================================
        if df.empty:
            messages.error(
                request,
                'El archivo está vacío.'
            )
            return redirect('inventario:lista_productos')

        # ============================================================
        # 5. VALIDAR LAS CINCO COLUMNAS EXACTAS Y EN ORDEN
        # ============================================================
        def normalizar_encabezado(valor):
            texto = unicodedata.normalize("NFKD", str(valor))
            texto = "".join(c for c in texto if not unicodedata.combining(c))
            texto = texto.casefold().replace("?", " ")
            return " ".join(re.sub(r"[^a-z0-9]+", " ", texto).split())

        alias_columnas = {
            "numero de articulo": "numero",
            "n de articulo": "numero",
            "n articulo": "numero",
            "descripcion del articulo": "descripcion",
            "descripcion": "descripcion",
            "en stock": "stock",
            "stock teorico": "stock",
            "stockteorico": "stock",
            "precio de articulo": "precio",
            "cod barras": "codigo",
            "codigo de barras": "codigo",
        }

        columnas_mapeadas = {}
        for columna in df.columns:
            canonica = alias_columnas.get(normalizar_encabezado(columna))
            if canonica is None or canonica in columnas_mapeadas.values():
                messages.error(
                    request,
                    f"Encabezado desconocido o repetido: {columna}. "
                    "Revise las cinco columnas del archivo."
                )
                return redirect("inventario:lista_productos")
            columnas_mapeadas[str(columna)] = canonica

        requeridas = {"codigo", "numero", "descripcion", "stock", "precio"}
        if len(df.columns) != 5 or set(columnas_mapeadas.values()) != requeridas:
            messages.error(
                request,
                "El archivo debe contener estas cinco columnas: "
                "Número de artículo, Descripción del artículo, En stock, "
                "Precio de artículo y Cod barras."
            )
            return redirect("inventario:lista_productos")

        df = df.rename(columns=columnas_mapeadas)

        columna_codigo = "codigo"
        columna_numero_articulo = "numero"
        columna_descripcion = "descripcion"
        columna_stock = "stock"
        columna_precio = "precio"

        # ============================================================
        # 9. PREPARAR DATOS
        # ============================================================
        productos_crear = []

        codigos_archivo = set()
        stock_por_codigo = {}
        descripcion_por_codigo = {}

        filas_ignoradas = 0
        filas_duplicadas = 0

        # ============================================================
        # 10. PROCESAR CADA FILA
        # ============================================================
        for index, row in df.iterrows():

            # --------------------------------------------------------
            # CÓDIGO
            # --------------------------------------------------------
            codigo_valor = row.get(columna_codigo, '')

            if pd.isna(codigo_valor):
                filas_ignoradas += 1
                continue

            codigo = str(codigo_valor).strip()

            if codigo.endswith('.0'):
                codigo = codigo[:-2]

            codigo = codigo.replace(' ', '')

            if not codigo:
                filas_ignoradas += 1
                continue

            # --------------------------------------------------------
            # DUPLICADOS DENTRO DEL MISMO ARCHIVO
            # --------------------------------------------------------
            if codigo in codigos_archivo:
                filas_duplicadas += 1
                continue

            codigos_archivo.add(codigo)
            stock_por_codigo[codigo] = 0

            # --------------------------------------------------------
            # NÚMERO DE ARTÍCULO
            # --------------------------------------------------------
            numero_articulo_valor = row.get(columna_numero_articulo, '')
            if pd.isna(numero_articulo_valor):
                numero_articulo = ''
            else:
                numero_articulo = str(numero_articulo_valor).strip()
                if numero_articulo.endswith('.0'):
                    numero_articulo = numero_articulo[:-2]

            # --------------------------------------------------------
            # DESCRIPCIÓN
            # --------------------------------------------------------
            descripcion_valor = row.get(columna_descripcion, '')

            if pd.isna(descripcion_valor):
                descripcion = 'Sin descripción'
            else:
                descripcion = str(descripcion_valor).strip()

            if not descripcion:
                descripcion = 'Sin descripción'

            # --------------------------------------------------------
            # STOCK
            # --------------------------------------------------------
            stock = 0

            if columna_stock:
                stock_valor = row.get(columna_stock, 0)
                try:
                    if pd.isna(stock_valor):
                        stock = 0
                    else:
                        stock = int(float(str(stock_valor).replace(',', '.')))
                        if stock < 0:
                            stock = 0
                except (ValueError, TypeError, OverflowError):
                    stock = 0

            # --------------------------------------------------------
            # PRECIO: convertir al valor entero en pesos colombianos
            # Ejemplo: 9,078.6038 -> 9078603
            # --------------------------------------------------------
            precio_valor = row.get(columna_precio, '')
            texto_precio = '' if pd.isna(precio_valor) else str(precio_valor).strip()

            try:
                if not texto_precio:
                    raise InvalidOperation

                # Conservar únicamente los dígitos.
                digitos_precio = re.sub(r'\D', '', texto_precio)

                # Eliminar el último dígito del formato original.
                if len(digitos_precio) < 2:
                    raise InvalidOperation

                precio = Decimal(digitos_precio[:-1])

                if not precio.is_finite() or precio < 0:
                    raise InvalidOperation

            except (InvalidOperation, ValueError, TypeError):
                messages.error(
                    request,
                    f'Precio vacío o inválido en la fila {index + 2}: '
                    f'{precio_valor!r}. Corrija el archivo; no se importó.'
                )
                return redirect('inventario:lista_productos')

            stock_por_codigo[codigo] = stock
            descripcion_por_codigo[codigo] = descripcion

            # ========================================================
            # 11. CREAR SIEMPRE UN NUEVO REGISTRO DE PRODUCTO
            # ========================================================
            productos_crear.append(
                Producto(
                    codigo_barras=codigo,
                    numero_articulo=numero_articulo,
                    descripcion=descripcion,
                    stock_teorico=stock,
                    precio_articulo=precio,
                    estado='ACTIVO',
                    # No le pasamos ubicación por defecto.
                )
            )

        # ============================================================
        # 12. GUARDAR IMPORTACIÓN DE FORMA SEGURA
        # ============================================================
        with transaction.atomic():
            # Bloquear la base mientras se realiza la importación.
            # CAMBIO 1: Importación de Excel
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
                raise ValueError(
                    'No existe una base de inventario activa '
                    'disponible para importar.'
                )

            # Verificar nuevamente que la base esté vacía.
            if (
                base_activa.excel_importado
                or BaseProducto.objects.filter(base=base_activa).exists()
            ):
                raise ValueError(
                    'Esta base ya tiene una importación o productos asociados. '
                    'Debe crear una base nueva y vacía.'
                )

            # No continuar si el archivo no produjo productos válidos.
            if not productos_crear:
                raise ValueError(
                    'El archivo no contiene productos válidos para importar.'
                )

            # ============================================================
            # 13. GUARDAR LOS NUEVOS PRODUCTOS
            # ============================================================
            Producto.objects.bulk_create(
                productos_crear,
                batch_size=500
            )

            # ============================================================
            # 14. RECUPERAR EXCLUSIVAMENTE LOS PRODUCTOS RECIÉN CREADOS
            # ============================================================
            ids_productos_creados = [
                producto.id
                for producto in productos_crear
            ]

            productos_excel = Producto.objects.filter(
                id__in=ids_productos_creados,
                estado='ACTIVO'
            )

            productos_por_codigo = {
                producto.codigo_barras: producto
                for producto in productos_excel
            }

            if len(productos_por_codigo) != len(codigos_archivo):
                raise ValueError(
                    'No fue posible recuperar exclusivamente los productos '
                    'recién creados para asociarlos a la base.'
                )

            # ============================================================
            # 15. ASOCIAR LOS PRODUCTOS A LA BASE
            # ============================================================
            asociaciones = []
            for codigo in codigos_archivo:
                producto = productos_por_codigo[codigo]
                asociaciones.append(
                    BaseProducto(
                        base=base_activa,
                        producto=producto,
                        codigo_barras=producto.codigo_barras,
                        descripcion=descripcion_por_codigo[codigo],
                        stock_teorico=stock_por_codigo[codigo],
                        rack='',
                        espacio='',
                        nivel=''
                    )
                )

            if asociaciones:
                BaseProducto.objects.bulk_create(asociaciones, batch_size=500)

            # ============================================================
            # 15. AUDITORÍA Y ACTUALIZACIÓN DE ESTADO
            # ============================================================

            # Marcar la base para que no permita más importaciones de Excel
            base_activa.excel_importado = True
            base_activa.save(update_fields=['excel_importado'])

            LogAuditoria.objects.create(
                usuario=request.user,
                accion='IMPORTAR',
                modelo='Producto',
                descripcion=(
                    'Importación de productos. '
                    f'Archivo: {excel_file.name}. '
                    f'Base: {base_activa.nombre}. '
                    f'Creados: {len(productos_crear)}. '
                    f'Actualizados: 0. '
                    f'Filas ignoradas: {filas_ignoradas}. '
                    f'Duplicados: {filas_duplicadas}.'
                ),
                ip_direccion=get_client_ip(request)
            )

            # ============================================================
            # 16. MENSAJE FINAL
            # ============================================================
            messages.success(
                request,
                (
                    f'Importación correcta. '
                    f'{len(productos_crear)} productos nuevos creados. '
                    'No se modificaron registros anteriores.'
                )
            )

        if filas_ignoradas:
            messages.warning(
                request,
                f'Se ignoraron {filas_ignoradas} filas sin código.'
            )

        if filas_duplicadas:
            messages.warning(
                request,
                f'Se ignoraron {filas_duplicadas} códigos duplicados '
                f'dentro del archivo.'
            )

    except Exception as e:
        messages.error(
            request,
            f'Error al procesar el archivo: {str(e)}'
        )

    return redirect('inventario:lista_productos')


@login_required
def exportar_excel(request):
    # CAMBIO 2: Exportación de Excel
    base_activa = (
        BaseInventario.objects
        .filter(
            estado='ACTIVA',
            conciliacion_aplicada=False,
            fecha_cierre__isnull=True
        )
        .order_by('-id')
        .first()
    )

    if not base_activa or not base_activa.excel_importado:
        messages.error(
            request,
            'No existe una base activa con productos importados para exportar.'
        )
        return redirect('inventario:lista_productos')

    productos_base = (
        Producto.objects
        .filter(
            estado='ACTIVO',
            bases_historicas__base=base_activa
        )
        .distinct()
        .order_by('id')
    )

    producto_resource = ProductoResource()
    dataset = producto_resource.export(queryset=productos_base)

    LogAuditoria.objects.create(
        usuario=request.user,
        accion='EXPORTAR',
        modelo='Producto',
        descripcion=(
            f'Exportación de productos de la base activa: '
            f'{base_activa.nombre}. Total: {productos_base.count()} productos.'
        ),
        ip_direccion=get_client_ip(request)
    )

    response = HttpResponse(
        dataset.xlsx,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = (
        f'attachment; filename="productos_base_{base_activa.id}.xlsx"'
    )

    return response


@login_required
def crear_producto(request):
    if request.method == 'POST':
        form = ProductoForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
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
                        raise ValueError(
                            'No existe una base de inventario activa.'
                        )

                    if not base_activa.excel_importado:
                        raise ValueError(
                            'Primero debes importar el Excel de la base activa.'
                        )

                    producto = form.save(commit=False)
                    producto.estado = 'ACTIVO'
                    producto.save()

                    ubicacion = producto.ubicacion

                    # Asociarlo a la base activa
                    BaseProducto.objects.create(
                        base=base_activa,
                        producto=producto,
                        codigo_barras=producto.codigo_barras,
                        descripcion=producto.descripcion,
                        stock_teorico=producto.stock_teorico,
                        rack=ubicacion.rack if ubicacion else '',
                        espacio=ubicacion.espacio if ubicacion else '',
                        nivel=ubicacion.nivel if ubicacion else ''
                    )

                    LogAuditoria.objects.create(
                        usuario=request.user,
                        accion='CREAR',
                        modelo='Producto',
                        objeto_id=str(producto.id),
                        descripcion=f'Creación manual de producto: {producto.codigo_barras} y asociación a base {base_activa.nombre}',
                        ip_direccion=get_client_ip(request)
                    )

                messages.success(request, f'Producto "{producto.descripcion}" creado y asociado a la base activa exitosamente.')
                return redirect('inventario:lista_productos')

            except Exception as e:
                messages.error(request, f'Error al crear producto: {str(e)}')
    else:
        form = ProductoForm()

    return render(
        request,
        'inventario/crear_producto.html',
        {
            'form': form
        }
    )


@login_required
def editar_producto(request, producto_id):
    producto = get_object_or_404(Producto, id=producto_id)

    if producto.estado != 'ACTIVO':
        messages.error(
            request,
            'No se puede modificar un producto archivado. '
            'Su información histórica debe conservarse sin cambios.'
        )
        return redirect('inventario:lista_productos')

    if request.method == 'POST':
        form = ProductoForm(request.POST, instance=producto)

        if form.is_valid():
            try:
                with transaction.atomic():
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

                    if not base_activa or not base_activa.excel_importado:
                        raise ValueError(
                            'No existe una base activa disponible para editar.'
                        )

                    # Bloquear el producto que se va a modificar.
                    producto_bloqueado = (
                        Producto.objects
                        .select_for_update()
                        .get(id=producto.id)
                    )

                    if producto_bloqueado.estado != 'ACTIVO':
                        raise ValueError(
                            'El producto ya no está activo.'
                        )

                    # Guardar cambios en el producto maestro
                    producto_guardado = form.save()

                    # Actualizar BaseProducto asociado si existe
                    ubicacion = producto_guardado.ubicacion
                    BaseProducto.objects.filter(
                        base=base_activa,
                        producto=producto_guardado
                    ).update(
                        codigo_barras=producto_guardado.codigo_barras,
                        descripcion=producto_guardado.descripcion,
                        stock_teorico=producto_guardado.stock_teorico,
                        rack=ubicacion.rack if ubicacion else '',
                        espacio=ubicacion.espacio if ubicacion else '',
                        nivel=ubicacion.nivel if ubicacion else ''
                    )

                    # Registrar en auditoría
                    LogAuditoria.objects.create(
                        usuario=request.user,
                        accion='MODIFICAR',
                        modelo='Producto',
                        objeto_id=str(producto_guardado.id),
                        descripcion=f'Modificación manual de producto: {producto_guardado.codigo_barras} y sincronización con base {base_activa.nombre}',
                        ip_direccion=get_client_ip(request)
                    )

                messages.success(
                    request,
                    f'Producto "{producto_guardado.descripcion}" actualizado correctamente.'
                )
                return redirect('inventario:lista_productos')

            except Exception as e:
                messages.error(request, f'Error al editar producto: {str(e)}')
    else:
        form = ProductoForm(instance=producto)

    return render(
        request,
        'inventario/editar_producto.html',
        {
            'form': form,
            'producto': producto,
        }
    )