"""Vista HTTP para el procesamiento de escaneos."""

import json

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from ..models import SesionInventario, SubBaseInventario
from ..services.conteos import validar_cantidad_no_negativa
from ..services.escaneo import procesar_escaneo as ejecutar_escaneo
from ..utils import get_client_ip


@login_required
@require_POST
def procesar_escaneo(request):
    try:
        data = json.loads(request.body)

        if not isinstance(data, dict):
            raise ValueError('El cuerpo debe ser un objeto JSON.')

        codigo = str(data.get('codigo_barras', '')).strip()
        sesion_id = data.get('sesion_id')
        cantidad_recibida = data.get('cantidad', 1)

        if (
            isinstance(cantidad_recibida, bool)
            or not isinstance(cantidad_recibida, int)
        ):
            raise ValueError('La cantidad debe ser un número entero.')

        cantidad_ingresada = cantidad_recibida

    except (json.JSONDecodeError, AttributeError, ValueError, TypeError):
        return JsonResponse(
            {'status': 'error', 'message': 'Datos inválidos.'},
            status=400,
        )

    if not codigo:
        return JsonResponse(
            {
                'status': 'error',
                'message': 'Debe proporcionar un código de barras.',
            },
            status=400,
        )

    if len(codigo) > 100:
        return JsonResponse(
            {
                'status': 'error',
                'message': (
                    'El código de barras supera los 100 caracteres.'
                ),
            },
            status=400,
        )

    if not sesion_id:
        return JsonResponse(
            {
                'status': 'error',
                'message': 'No se recibió la sesión de inventario.',
            },
            status=400,
        )

    try:
        validar_cantidad_no_negativa(cantidad_ingresada)

    except ValidationError as exc:
        return JsonResponse(
            {'status': 'error', 'message': exc.messages[0]},
            status=400,
        )

    try:
        datos, codigo_http = ejecutar_escaneo(
            usuario=request.user,
            sesion_id=sesion_id,
            codigo=codigo,
            cantidad_ingresada=cantidad_ingresada,
            ip_direccion=get_client_ip(request),
        )

        return JsonResponse(datos, status=codigo_http)

    except SesionInventario.DoesNotExist:
        return JsonResponse(
            {
                'status': 'error',
                'message': 'La sesión de inventario no existe.',
            },
            status=404,
        )

    except SubBaseInventario.DoesNotExist:
        return JsonResponse(
            {
                'status': 'error',
                'message': 'La sub-base de inventario no existe.',
            },
            status=404,
        )

    except ValidationError as exc:
        return JsonResponse(
            {'status': 'error', 'message': exc.messages[0]},
            status=400,
        )

    except Exception:
        return JsonResponse(
            {
                'status': 'error',
                'message': (
                    'No fue posible procesar el escaneo. '
                    'Revisa los registros del servidor.'
                ),
            },
            status=500,
        )