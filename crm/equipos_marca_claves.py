"""Qué clave de IA usa un especialista de un equipo de marca. El cliente nunca la elige.

Una sola función, `clave_para`, para que otros lotes cambien su cuerpo sin tocar el motor. Orden: para una marca, la clave de uso
general que eligió el administrador (`crm.claves_defecto.clave_general_para_contenido`, que ya aplica el tope mensual de la
marca, el de la clave con su respaldo y los topes globales; None si la marca no tiene tope mensual o algo corta); si el
especialista tiene su propia clave de la plataforma y sirve, se usa esa. Sin marca (la prueba del administrador) sirve la propia o la
primera global de texto. Nunca una clave de imágenes o de video para texto ni una clave de la marca. Ver .ai/docs/equipos_marca.md § Motor.
"""
from django.db.models import Q

from agents_ai.providers.capacidades import no_responde_chat

from . import claves_defecto, topes_ia

FUNCION_TEXTO = 'contenido_texto'


def _sirve(clave):
    return (clave is not None and clave.status and clave.estado and (clave.es_global or clave.perfil_id is None)
            and not no_responde_chat(clave.modelo))


def clave_para(experto, perfil=None, funcion=FUNCION_TEXTO):
    """La `ApiKeyIA` de texto con la que responde `experto`, o None (sin IA para la marca o sin clave que sirva)."""
    from .models import ApiKeyIA
    general = None
    if perfil is not None:
        general = claves_defecto.clave_general_para_contenido(perfil.pk)
        if general is None or not _sirve(general):
            return None
    candidatas = [c for c in (experto.apikey, experto.apikey_refina) if _sirve(c)]
    if general is not None:
        candidatas.append(general)
    else:
        globales = ApiKeyIA.objects.filter(status=True, estado=True).filter(Q(es_global=True) | Q(perfil__isnull=True))
        candidatas += [c for c in globales.order_by('-es_default', '-id') if _sirve(c)]
    vistas = set()
    for clave in candidatas:
        if clave.pk in vistas:
            continue
        vistas.add(clave.pk)
        disponible = topes_ia.clave_disponible(clave)
        if disponible is not None and _sirve(disponible):
            return disponible
    return None
