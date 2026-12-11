"""Vistas app voz: webhook Twilio + demo WebRTC browser."""
import base64
import hashlib
import hmac
import logging

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods


logger = logging.getLogger(__name__)
_AVISO_SIN_TOKEN_TWILIO = []


def firma_twilio_valida(url, params, firma):
    """Valida `X-Twilio-Signature` (HMAC-SHA1 de la URL + parámetros POST ordenados).

    True/False si hay `TWILIO_AUTH_TOKEN` configurado; None si no lo hay (se
    mantiene el comportamiento anterior y se avisa una sola vez en el log).
    `params`: dict nombre → lista de valores. docs/SEGURIDAD.md §2.15.
    """
    token = getattr(settings, 'TWILIO_AUTH_TOKEN', '') or ''
    if not token:
        if not _AVISO_SIN_TOKEN_TWILIO:
            _AVISO_SIN_TOKEN_TWILIO.append(True)
            logger.warning('voz: TWILIO_AUTH_TOKEN no configurado; el webhook y el socket de Twilio '
                           'no validan X-Twilio-Signature.')
        return None
    datos = url + ''.join(k + v for k in sorted(params) for v in params[k])
    esperada = base64.b64encode(hmac.new(token.encode('utf-8'), datos.encode('utf-8'), hashlib.sha1).digest())
    return hmac.compare_digest(esperada.decode('ascii'), firma or '')


def _public_ws_host(request) -> str:
    """Host para la URL wss:// del Stream. Configurable via settings.VOZ_PUBLIC_HOST."""
    host = getattr(settings, 'VOZ_PUBLIC_HOST', '') or request.get_host()
    return host.replace('https://', '').replace('http://', '').rstrip('/')


@csrf_exempt
@require_http_methods(['POST', 'GET'])
def voice_webhook(request):
    params = {k: request.POST.getlist(k) for k in request.POST} if request.method == 'POST' else {}
    if firma_twilio_valida(request.build_absolute_uri(), params,
                           request.headers.get('X-Twilio-Signature', '')) is False:
        logger.warning('voz: webhook Twilio rechazado por firma inválida (ip=%s)', request.META.get('REMOTE_ADDR', '?'))
        return HttpResponse(status=403)
    host = _public_ws_host(request)
    ws_url = f'wss://{host}/ws/voz/twilio/'

    saludo = 'Hola, soy tu asistente de inteligencia artificial. En que te puedo ayudar?'
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say language="es-MX" voice="Polly.Lupe">{saludo}</Say>
    <Connect>
        <Stream url="{ws_url}">
            <Parameter name="from" value="{{{{From}}}}" />
            <Parameter name="to" value="{{{{To}}}}" />
        </Stream>
    </Connect>
</Response>"""
    return HttpResponse(twiml, content_type='application/xml')


@login_required
def demo_web(request):
    """Pagina demo: habla con IA desde el browser (sin telefono).

    Expone un selector de AgentesIA — el demo usa el agente elegido via query
    param `agente_id` pasado al WebSocket.
    """
    from crm.models import AgentesIA
    from whatsapp.permisos_sesion import ve_todo
    # Evitamos cualquier instanciacion de modelo: usamos values_list con los
    # campos planos que necesitamos y precomputamos el label en Python. En el
    # template solo iteramos tuplas primitivas (id, label) — cero chance de que
    # el resolver de Django dispare descriptores/ABC checks que recursionen.
    agentes = []
    try:
        filas = list(
            AgentesIA.objects
            .filter(status=True, **({} if ve_todo(request.user) else {'perfil__usuario': request.user}))
            .values_list('id', 'nombre', 'perfil__nombre_empresa')
            .order_by('nombre')
        )
        for _id, nombre, empresa in filas:
            label = (nombre or '').strip()
            if empresa:
                label = f"{label} · {empresa}"
            agentes.append({'id': _id, 'label': label})
    except Exception:
        agentes = []
    return render(request, 'voz/demo.html', {'agentes': agentes})
