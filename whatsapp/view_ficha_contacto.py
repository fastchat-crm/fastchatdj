"""Ficha e historial del contacto junto al chat (`/whatsapp/ficha-contacto/<id>/` y `/whatsapp/historial-contacto/<id>/`),
la edición en línea de la ficha (`POST /whatsapp/ficha-contacto/<id>/campo/`) y el cierre sugerido cuando el cliente
solo agradece (`GET /whatsapp/cierre-sugerido/<id>/`, `POST /whatsapp/cierre-sugerido/<id>/mantener/`).

Mismo alcance que `ver_mensajes`: la conversación debe ser visible para el usuario
(`permisos_sesion.puede_ver_conversacion`); una ajena o inexistente da la misma respuesta. La ficha se cachea
`ficha_edicion.TTL_FICHA` segundos por conversación y usuario; guardar un campo la invalida y `?fresca=1` la salta.
"""
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_GET, require_POST

from . import cierre_agradecimiento as ca
from . import ficha_edicion as fe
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
    clave = fe.clave_cache(conversacion, request.user)
    html = None if request.GET.get('fresca') else cache.get(clave)
    if html is None:
        datos = hc.ficha(conversacion.contacto, request.user, conversacion)
        html = render_to_string('whatsapp/conversaciones/_ficha_contacto.html',
                                {'ficha': datos, 'conversacion': conversacion}, request=request)
        cache.set(clave, html, fe.TTL_FICHA)
    return JsonResponse({'error': False, 'html': html})


@login_required
@require_POST
def ficha_campo_view(request, conversacion_id):
    conversacion = _conversacion(request, conversacion_id)
    if conversacion is None:
        return JsonResponse({'error': True, 'message': SIN_ACCESO}, status=404)
    try:
        resultado = fe.guardar(request, conversacion, request.POST.get('campo', ''), request.POST.get('valor', ''))
    except fe.ErrorDeDatos as ex:
        return JsonResponse({'error': True, 'message': str(ex)}, status=400)
    return JsonResponse({'error': False, **resultado})


@login_required
@require_GET
def cierre_sugerido_view(request, conversacion_id):
    conversacion = _conversacion(request, conversacion_id)
    if conversacion is None:
        return JsonResponse({'error': True, 'message': SIN_ACCESO}, status=404)
    return JsonResponse({'error': False, **ca.evaluar(conversacion)})


@login_required
@require_POST
def mantener_abierta_view(request, conversacion_id):
    from core.funciones import log
    conversacion = _conversacion(request, conversacion_id)
    if conversacion is None:
        return JsonResponse({'error': True, 'message': SIN_ACCESO}, status=404)
    mensaje_id = request.POST.get('mensaje_id', '')
    if not mensaje_id.isdigit() or not conversacion.mensajes.filter(pk=int(mensaje_id)).exists():
        return JsonResponse({'error': True, 'message': 'No encontramos ese mensaje en la conversación.'}, status=400)
    ca.mantener_abierta(conversacion, int(mensaje_id))
    log(f'Conversación {conversacion.pk}: se mantiene abierta pese a la sugerencia de cierre', request, 'change',
        obj=conversacion.pk)
    return JsonResponse({'error': False})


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
