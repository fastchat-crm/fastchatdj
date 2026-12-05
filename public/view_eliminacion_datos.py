import logging
import time

from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST, require_safe

from core.funciones import addData
from seguridad import eliminacion_datos as ed
from seguridad.idioma import con_idioma
from seguridad.landing_config import contexto_landing

logger = logging.getLogger(__name__)
RUTA_ESTADO = '/eliminacion-de-datos/estado/{}/'
LIMITE_ESTADO = 30
LIMITE_META = 60
TTL_LIMITE = 70
MAX_IP = 64


def ip_real(request):
    """IP del visitante: el último valor de X-Forwarded-For (lo agrega el proxy) o, si no viene, REMOTE_ADDR."""
    reenviada = [parte.strip() for parte in request.META.get('HTTP_X_FORWARDED_FOR', '').split(',') if parte.strip()]
    return ((reenviada[-1] if reenviada else request.META.get('REMOTE_ADDR', '')) or 'sin-ip')[:MAX_IP]


def _minuto():
    return int(time.time() // 60)


def excede_limite(nombre, request, limite):
    """True si esta IP pasó `limite` peticiones a `nombre` en el minuto actual (contador en estado_compartido)."""
    from whatsapp import estado_compartido
    clave = 'eliminacion_{}:{}:{}'.format(nombre, ip_real(request), _minuto())
    return estado_compartido.incr(clave, ttl=TTL_LIMITE) > limite


def _datos(request, titulo):
    data = {'titulo': titulo, 'ruta': request.path}
    addData(request, data)
    data.update(contexto_landing(data.get('confi')))
    return data


@con_idioma
@require_safe
def eliminacion_datos(request):
    return render(request, 'public/eliminacion_datos.html', _datos(request, 'Eliminación de datos'))


@csrf_exempt
@require_POST
def eliminacion_meta(request):
    from meta.credenciales import get_meta_app_secrets
    if excede_limite('meta', request, LIMITE_META):
        return JsonResponse({'error': 'Demasiadas solicitudes.'}, status=429)
    try:
        usuario = ed.leer_signed_request(request.POST.get('signed_request', ''), get_meta_app_secrets())
    except ed.SolicitudInvalida as ex:
        logger.warning('Callback de eliminación de Meta rechazado: %s', ex)
        return JsonResponse({'error': 'Solicitud no válida.'}, status=400)
    codigo = ed.registrar_solicitud(usuario, request)
    return JsonResponse({'url': request.build_absolute_uri(RUTA_ESTADO.format(codigo)), 'confirmation_code': codigo})


@con_idioma
@require_safe
def eliminacion_estado(request, codigo):
    if excede_limite('estado', request, LIMITE_ESTADO):
        return HttpResponse('Demasiadas consultas. Espera un minuto y vuelve a intentarlo.', status=429,
                            content_type='text/plain; charset=utf-8')
    data = _datos(request, 'Estado de tu solicitud')
    data['recibida'] = ed.fecha_de_solicitud(codigo)
    respuesta = render(request, 'public/eliminacion_estado.html', data)
    respuesta['X-Robots-Tag'] = 'noindex'
    respuesta['Referrer-Policy'] = 'no-referrer'
    return respuesta
