"""Notas internas, próximo paso y alta en el pipeline desde la ficha del chat.

Las notas se leen con GET y se crean con POST (`/whatsapp/notas/<conversación>/`); las actividades se crean y se
marcan hechas con POST (`/whatsapp/actividades/...`); el alta en el pipeline es POST
(`/whatsapp/pipeline/alta/<conversación>/`). Todo POST pasa por CSRF y por el alcance de `notas_actividades`.
"""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import notas_actividades as na
from .templatetags.chat_ficha import _pintar as pintar_nota
from .view_ficha_contacto import SIN_ACCESO, _conversacion


def _error(mensaje, estado=400):
    return JsonResponse({'error': True, 'message': mensaje}, status=estado)


def _personal(request):
    return request.user.is_superuser or request.user.is_staff


@login_required
@require_http_methods(['GET', 'POST'])
def notas_view(request, conversacion_id):
    conversacion = _conversacion(request, conversacion_id)
    if conversacion is None:
        return _error(SIN_ACCESO, 404)
    nota = None
    if request.method == 'POST':
        try:
            nota = na.crear_nota(request.user, conversacion, request.POST.get('texto'), request.POST.get('menciones', '').split(','))
        except na.ErrorDeDatos as ex:
            return _error(str(ex))
    companeros = [(u.pk, na.nombre_de(u), u.username) for u in na.companeros(request.user)]
    html = render_to_string('whatsapp/conversaciones/_notas_conversacion.html', {
        'notas': na.notas_de(conversacion), 'companeros': companeros, 'conversacion': conversacion}, request=request)
    respuesta = {'error': False, 'html': html,
                 'companeros': [{'id': i, 'nombre': n, 'usuario': u} for i, n, u in companeros]}
    if nota is not None:
        respuesta['nota_html'] = str(pintar_nota(nota))
    return JsonResponse(respuesta)


@login_required
@require_POST
def actividad_crear_view(request, card_id):
    if not _personal(request):
        return _error(SIN_ACCESO, 404)
    try:
        na.crear_actividad(request.user, card_id, request.POST.get('tipo'), request.POST.get('vence_en'), request.POST.get('titulo'),
                           request.POST.get('responsable'), request.POST.get('turno'))
    except na.ErrorDeDatos as ex:
        return _error(str(ex))
    return JsonResponse({'error': False})


@login_required
@require_POST
def actividad_hecha_view(request, actividad_id):
    if not _personal(request):
        return _error(SIN_ACCESO, 404)
    try:
        na.marcar_hecha(request.user, actividad_id)
    except na.ErrorDeDatos as ex:
        return _error(str(ex), 404)
    return JsonResponse({'error': False})


@login_required
@require_POST
def alta_pipeline_view(request, conversacion_id):
    conversacion = _conversacion(request, conversacion_id)
    if conversacion is None:
        return _error(SIN_ACCESO, 404)
    try:
        na.alta_en_pipeline(request.user, conversacion)
    except na.ErrorDeDatos as ex:
        return _error(str(ex))
    return JsonResponse({'error': False})


@login_required
@require_GET
def conversaciones_para_oportunidad_view(request):
    """Conversaciones del equipo que todavía no están en un pipeline, de cualquier red, para "Añadir oportunidad"."""
    if not _personal(request):
        return _error(SIN_ACCESO, 404)
    from django.db.models import Q
    from .permisos_sesion import conversaciones_del_equipo
    texto = (request.GET.get('q') or '').strip()[:80]
    consulta = conversaciones_del_equipo(request.user).filter(status=True, pipelines__isnull=True).select_related('contacto')
    if texto:
        consulta = consulta.filter(Q(contacto__contacto_nombre__icontains=texto) | Q(contacto__contacto_numero__icontains=texto))
    nombres_red = {'whatsapp': 'WhatsApp', 'instagram': 'Instagram', 'messenger': 'Facebook', 'tiktok': 'TikTok'}
    filas = [{'id': c.pk, 'nombre': c.contacto.contacto_nombre or c.contacto.contacto_numero,
              'red': nombres_red.get(c.contacto.canal or 'whatsapp', 'Otra red')}
             for c in consulta.order_by('-fecha_registro')[:10]]
    return JsonResponse({'error': False, 'conversaciones': filas})
