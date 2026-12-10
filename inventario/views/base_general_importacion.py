import logging
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import redirect

from ..services.importacion_base_general import (
    leer_archivo_catalogo,
    preparar_filas_catalogo,
    importar_filas_catalogo_general,
)

from .base_general_soporte import (
    _es_administrador,
    _obtener_administrador_actual,
    _registrar_auditoria_maestro,
    _es_conflicto_codigo_barras_activo,
)

logger = logging.getLogger(__name__)


@login_required
def importar_base_general(request):
    if request.method != 'POST':
        return redirect('inventario:lista_base_general')

    if not _es_administrador(request):
        messages.error(
            request,
            'No tiene permisos para importar la Base General.'
        )
        return redirect('inventario:lista_productos')

    archivo = request.FILES.get('archivo_excel')

    if not archivo:
        messages.error(
            request,
            'Debe seleccionar un archivo para importar.'
        )
        return redirect('inventario:lista_base_general')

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
            'Formato no permitido. Use XLSX, XLS, CSV u ODS.'
        )
        return redirect('inventario:lista_base_general')

    try:
        df = leer_archivo_catalogo(
            archivo,
            nombre_archivo,
        )

        filas = preparar_filas_catalogo(df)

        with transaction.atomic():
            actor = _obtener_administrador_actual(request)

            if actor is None:
                raise PermissionError(
                    'El administrador no está activo o no tiene '
                    'permisos para realizar esta operación.'
                )

            creados, actualizados = (
                importar_filas_catalogo_general(
                    request=request,
                    actor=actor,
                    filas=filas,
                    nombre_archivo=archivo.name,
                    registrar_auditoria=_registrar_auditoria_maestro,
                )
            )

        messages.success(
            request,
            (
                'Archivo subido con éxito. Importación del Catálogo General completada. '
                f'Productos nuevos: {creados}. '
                f'Productos actualizados: {actualizados}.'
            )
        )

    except PermissionError as error:
        messages.error(
            request,
            str(error)
        )

    except ValueError as error:
        messages.error(
            request,
            f'No se pudo importar el Catálogo General: {error}'
        )

    except IntegrityError as error:
        if _es_conflicto_codigo_barras_activo(error):
            messages.error(
                request,
                'No se pudo completar la importación porque otro '
                'proceso registró simultáneamente un producto activo '
                'con uno de los códigos del archivo. '
                'Vuelva a intentarlo.'
            )
        else:
            messages.error(
                request,
                'Ocurrió un conflicto en la base de datos. '
                'No se importaron los cambios.'
            )

    except Exception:
        logger.exception(
            'Error durante la importación del Catálogo General.'
        )
        messages.error(
            request,
            'No se pudo importar el Catálogo General. '
            'Revise el archivo e inténtelo nuevamente.'
        )

    return redirect('inventario:lista_base_general')