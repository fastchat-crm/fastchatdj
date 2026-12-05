"""Clasificación por IA de comentarios de redes sociales.

Fallback del motor comentario→DM (`whatsapp/funciones_comentarios.py`): cuando
ninguna palabra clave coincide, el LLM elige entre las reglas que tienen
`intencion` descrita, o ninguna.

- `clasificar_comentario(texto, reglas, sesion, canal)` → `(regla | None, confianza)`.

Barato por diseño: temperatura 0, salida de pocos tokens y caché de 1h por
(sesión, conjunto de reglas, texto normalizado) — en un post viral se repite
"info" cientos de veces y solo se paga la primera. Sin API key disponible
devuelve `(None, 0)` sin error: la IA es opcional, el motor sigue igual.
"""
import hashlib
import logging

from django.core.cache import cache

from .base import IAActionError, IAProveedorError, invocar_json
from .prompts import get_prompt

logger = logging.getLogger(__name__)

CONFIANZA_MINIMA = 0.6
TTL_CACHE = 3600
MAX_CHARS_COMENTARIO = 500


def _apikey_de_sesion(sesion):
    """Key del agente IA de la sesión; si no tiene, la default del perfil o la global."""
    from agents_ai.providers.capacidades import solo_chat
    from crm.ia_config import resolver_key_default

    agente = getattr(sesion, 'agente_ia', None)
    if agente:
        key = solo_chat(agente.apikey.filter(estado=True, status=True)).order_by('-es_default', '-id').first()
        if key:
            return key, agente
        return resolver_key_default(agente.perfil_id), agente
    return resolver_key_default(None), None


def _clave_cache(sesion, reglas, texto_normalizado):
    firma = '|'.join(f'{r.id}:{r.intencion}' for r in reglas)
    crudo = f'{sesion.id}|{firma}|{texto_normalizado}'
    return 'clasif_comentario_' + hashlib.sha1(crudo.encode('utf-8')).hexdigest()


def clasificar_comentario(texto, reglas, sesion, canal, texto_normalizado=None):
    """Elige la regla cuya intención coincide con el comentario.

    `reglas` son las candidatas (ya filtradas por publicación y con `intencion`).
    Devuelve `(regla, confianza)`; `(None, 0)` si ninguna coincide con
    confianza ≥ `CONFIANZA_MINIMA`, si no hay key o si el LLM falla.
    """
    reglas = [r for r in reglas if (r.intencion or '').strip()]
    texto = (texto or '').strip()[:MAX_CHARS_COMENTARIO]
    if not reglas or not texto:
        return None, 0

    por_id = {r.id: r for r in reglas}
    clave = _clave_cache(sesion, reglas, texto_normalizado or texto.lower())
    cacheado = cache.get(clave)
    if cacheado is not None:
        regla_id, confianza = cacheado
        return por_id.get(regla_id), confianza

    apikey, agente = _apikey_de_sesion(sesion)
    if not apikey:
        return None, 0

    prompt = get_prompt(
        'comentarios_social',
        canal=canal.capitalize(),
        reglas='\n'.join(f'{r.id}: {r.intencion.strip()}' for r in reglas),
        comentario=texto.replace('"""', '"'),
    )
    try:
        data, _tokens, _modelo = invocar_json(
            prompt, apikey_obj=apikey, origen='comentario', agente=agente,
            max_tokens=60, temperature=0, prompt_preview=texto[:300],
        )
    except IAProveedorError as ex:
        from crm.topes_ia import registrar_error_de_clave
        error_ia = registrar_error_de_clave(apikey, ex, origen='comentarios')
        logger.warning('Clasificación IA de comentario falló (sesión %s): error del proveedor de clase %s (%s)',
                       sesion.id, error_ia.clase, error_ia.efecto)
        return None, 0
    except IAActionError as ex:
        logger.warning('Clasificación IA de comentario falló (sesión %s): %s', sesion.id, ex)
        return None, 0
    except Exception:
        logger.exception('Clasificación IA de comentario falló (sesión %s)', sesion.id)
        return None, 0

    try:
        regla_id = int(data.get('regla_id')) if data.get('regla_id') is not None else None
    except (TypeError, ValueError):
        regla_id = None
    try:
        confianza = float(data.get('confianza') or 0)
    except (TypeError, ValueError):
        confianza = 0.0
    if regla_id not in por_id or confianza < CONFIANZA_MINIMA:
        regla_id = None
    cache.set(clave, (regla_id, confianza), TTL_CACHE)
    return por_id.get(regla_id), confianza
