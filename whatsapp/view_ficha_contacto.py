"""Ficha e historial del contacto junto al chat (`/whatsapp/ficha-contacto/<id>/` y `/whatsapp/historial-contacto/<id>/`).

Solo GET. Mismo alcance que `ver_mensajes`: la conversación debe ser visible para el usuario
(`permisos_sesion.puede_ver_conversacion`); una ajena o inexistente da la misma respuesta.
"""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_GET

from . import historial_contacto as hc
from .models import ConversacionWhatsApp
from .permisos_sesion import puede_ver_conversacion

SIN_ACCESO = 'No encontramos esa conversación en tu equipo.'


def _conversacion(request, conversacion_id):
    usuario = request.user
    if not (usuario.is_superuser or usuario.is_staff):
        return None
    conversacion = ConversacionWhatsApp.objects.select_related('contacto__sesion').filter(pk=conversacion_id, status=True).first()
    if conversacion is None or not puede_ver_conversacion(usuario, conversacion):
        return None
    return conversacion


@login_required
@require_GET
def ficha_contacto_view(request, conversacion_id):
    conversacion = _conversacion(request, conversacion_id)
    if conversacion is None:
        return JsonResponse({'error': True, 'message': SIN_ACCESO}, status=404)
    datos = hc.ficha(conversacion.contacto, request.user)
    html = render_to_string('whatsapp/conversaciones/_ficha_contacto.html',
                            {'ficha': datos, 'conversacion': conversacion}, request=request)
    return JsonResponse({'error': False, 'html': html})


@login_required
@require_GET
def historial_contacto_view(request, conversacion_id):
    conversacion = _conversacion(request, conversacion_id)
    if conversacion is None:
        return JsonResponse({'error': True, 'message': SIN_ACCESO}, status=404)
    antes = parse_datetime(request.GET.get('antes') or '')
    if antes is not None and timezone.is_naive(antes) and timezone.is_aware(timezone.now()):
        antes = timezone.make_aware(antes)
    resultado = hc.historial(conversacion.contacto, request.user, antes)
    html = render_to_string('whatsapp/conversaciones/_historial_contacto.html', {'eventos': resultado['eventos']}, request=request)
    siguiente = resultado['siguiente']
    return JsonResponse({'error': False, 'html': html, 'siguiente': siguiente.isoformat() if siguiente else None})
