"""Redirección pública de los enlaces rastreados de las reglas de comentarios.

`/r/<codigo>/?c=<comentario>` o `?k=<contacto>` → cuenta el clic y redirige a
`EnlaceRastreado.url_destino`. Pública (la abre el cliente desde el DM), sin
login. Los robots de vista previa (Meta pide la URL al mandar el botón) no
cuentan como clic.
"""
import logging
import re

from django.db.models import F
from django.http import Http404, HttpResponseRedirect
from django.utils import timezone
from django.views.decorators.http import require_GET

from .models import ClicEnlaceRastreado, ComentarioSocial, Contacto, EnlaceRastreado

logger = logging.getLogger(__name__)

_ROBOTS = re.compile(
    r'facebookexternalhit|facebot|meta-externalagent|instagram.*bot|bot\b|crawler|spider|preview',
    re.IGNORECASE,
)


def _id_entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


@require_GET
def enlaceRastreadoRedirectView(request, codigo):
    enlace = (EnlaceRastreado.objects
              .filter(codigo=codigo, status=True)
              .select_related('regla')
              .first())
    if not enlace:
        raise Http404('Enlace no encontrado')

    agente = request.META.get('HTTP_USER_AGENT') or ''
    if not _ROBOTS.search(agente):
        try:
            sesion_id = enlace.regla.sesion_id
            comentario_id = _id_entero(request.GET.get('c'))
            contacto_id = _id_entero(request.GET.get('k'))
            comentario = (ComentarioSocial.objects.filter(pk=comentario_id, sesion_id=sesion_id).first()
                          if comentario_id else None)
            contacto = (Contacto.objects.filter(pk=contacto_id, sesion_id=sesion_id).first()
                        if contacto_id else None)
            ClicEnlaceRastreado.objects.create(enlace=enlace, comentario=comentario, contacto=contacto)
            EnlaceRastreado.objects.filter(pk=enlace.pk).update(
                clics=F('clics') + 1, ultimo_clic=timezone.now(),
            )
        except Exception:
            logger.exception('No se pudo registrar el clic del enlace %s', codigo)

    return HttpResponseRedirect(enlace.url_destino)
