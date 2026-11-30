
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect

from ..services.importacion_productos import (
    leer_archivo_inventario,
    preparar_filas_importacion,
    importar_filas_a_subbase,
)
from ..utils import get_subbase_seleccionada

from .soporte_productos import (
    obtener_subbase_para_escritura,
    registrar_auditoria,
)


logger = logging.getLogger(__name__)


@login_required
def importar_productos(request):

    if request.method != 'POST':
        return render(
            request,
            'inventario/importar_productos.html',
            {
                'subbase_activa': get_subbase_seleccionada(request),
            }
        )

    archivo = request.FILES.get('archivo_excel')

    if not archivo:
        messages.error(
            request,
            'Debe seleccionar un archivo para importar.'
        )
        return redirect('inventario:lista_productos')

    subbase = obtener_subbase_para_escritura(request)

    if subbase is None:
        messages.error(
            request,
            'No existe una subbase propia y activa seleccionada. '
            'Seleccione una subbase disponible para importar.'
        )
        return redirect('inventario:lista_productos')

    nombre_archivo = archivo.name.lower()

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

    try:
        logger.info(
            "Iniciando importación. Usuario=%s, subbase=%s, archivo=%s",
            request.user.username,
            subbase.pk,
            archivo.name,
        )

        df = leer_archivo_inventario(
            archivo,
            nombre_archivo,
        )

        logger.info(
            "Archivo leído correctamente. Filas=%s, columnas=%s",
            len(df),
            list(df.columns),
        )

        if df.empty:
            raise ValueError('El archivo está vacío.')

        filas, filas_ignoradas, filas_duplicadas = (
            preparar_filas_importacion(df)
        )

        logger.info(
            "Archivo preparado. Válidas=%s, ignoradas=%s, duplicadas=%s",
            len(filas),
            filas_ignoradas,
            filas_duplicadas,
        )

        if not filas:
            raise ValueError(
                'El archivo no contiene productos válidos para importar.'
            )

        total = importar_filas_a_subbase(
            request=request,
            subbase=subbase,
            filas=filas,
            filas_ignoradas=filas_ignoradas,
            filas_duplicadas=filas_duplicadas,
            nombre_archivo=archivo.name,
            registrar_auditoria=registrar_auditoria,
        )

        logger.info(
            "Importación finalizada correctamente. Subbase=%s, productos=%s",
            subbase.pk,
            total,
        )

        messages.success(
            request,
            (
                f'Importación correcta. '
                f'{total} productos asociados a la subbase. '
                'Todos los códigos fueron validados contra la Base General.'
            )
        )

        if filas_ignoradas:
            messages.warning(
                request,
                f'Se ignoraron {filas_ignoradas} filas sin código de barras.'
            )

        if filas_duplicadas:
            messages.warning(
                request,
                f'Se ignoraron {filas_duplicadas} códigos duplicados '
                'dentro del archivo.'
            )

    except Exception as error:
        logger.exception(
            "ERROR REAL AL IMPORTAR. Usuario=%s, subbase=%s, archivo=%s",
            request.user.username,
            subbase.pk,
            archivo.name,
        )

        messages.error(
            request,
            f'No se pudo importar el archivo: {error}'
        )

    return redirect('inventario:lista_productos')
