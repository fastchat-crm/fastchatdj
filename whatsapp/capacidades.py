"""Qué soporta cada proveedor de mensajería: la única fuente para la UI y las vistas.

Baileys lo informa el gateway Node (`GET /api/capacidades`, en caché 5 min en
estado_compartido) con respaldo estático si Node no responde. El resto es
estático y refleja lo que el código implementa hoy:

- meta (WhatsApp Cloud, meta/whatsapp.py): plantillas, botones, listas, ventana
  de 24 h y acuses (statuses del webhook); `send_presence_update` es no-op y
  editar/eliminar caen en el "no soportado" de ServicioCanalBase.
- instagram / messenger (meta/instagram.py): texto y multimedia, ventana de
  24 h, comentarios y acuses (read/delivery del webhook, `funciones_acuses_sociales`);
  escribiendo es no-op.
- tiktok (tiktok/servicio.py): texto y multimedia, comentarios.
- youtube y linkedin (youtube/servicio.py, linkedin/servicio.py): solo comentarios públicos;
  ninguna de las dos tiene mensajes privados por API.

`capacidades_de(sesion)` devuelve un dict con todas las claves de CAPACIDADES.
"""
import logging
import time

from . import estado_compartido

logger = logging.getLogger(__name__)

CAPACIDADES = (
    'editar', 'eliminar', 'acuses', 'escribiendo', 'botones', 'listas', 'plantillas', 'ventana_24h',
    'multimedia_saliente', 'multimedia_entrante', 'grupos', 'reacciones', 'comentarios',
)

_NADA = {c: False for c in CAPACIDADES}

ESTATICAS = {
    'baileys': {**_NADA, 'editar': True, 'eliminar': True, 'acuses': True, 'escribiendo': True,
                'multimedia_saliente': True, 'multimedia_entrante': True, 'grupos': True},
    'meta': {**_NADA, 'acuses': True, 'botones': True, 'listas': True, 'plantillas': True,
             'ventana_24h': True, 'multimedia_saliente': True, 'multimedia_entrante': True},
    'instagram': {**_NADA, 'acuses': True, 'ventana_24h': True, 'multimedia_saliente': True, 'multimedia_entrante': True,
                  'comentarios': True},
    'messenger': {**_NADA, 'acuses': True, 'ventana_24h': True, 'multimedia_saliente': True, 'multimedia_entrante': True,
                  'comentarios': True},
    'tiktok': {**_NADA, 'multimedia_saliente': True, 'multimedia_entrante': True, 'comentarios': True},
    'youtube': {**_NADA, 'comentarios': True},
    'linkedin': {**_NADA, 'comentarios': True},
}

CLAVE_CACHE_BAILEYS = 'capacidades_baileys'
TTL_CACHE_SEG = 5 * 60
TTL_FALLO_SEG = 60
TTL_MEMO_SEG = 30
_memo = {'hasta': 0.0, 'datos': None}


def _baileys():
    # Memo en el proceso: el filtro |capacidades corre una vez por mensaje y
    # no debe ir a Redis ni a Node en cada uno.
    ahora = time.time()
    if _memo['datos'] is not None and _memo['hasta'] > ahora:
        return _memo['datos']
    datos = estado_compartido.get(CLAVE_CACHE_BAILEYS) or _consultar_node()
    _memo.update(datos=datos, hasta=ahora + TTL_MEMO_SEG)
    return datos


def _consultar_node():
    """Lee GET /capacidades (timeout 3 s). Ante cualquier fallo guarda el respaldo estático 60 s."""
    datos = dict(ESTATICAS['baileys'])
    try:
        import requests
        from django.conf import settings
        respuesta = requests.get(
            f'{settings.WHATSAPP_API_URL}/capacidades',
            headers={'X-API-Key': settings.NODE_SECRET_KEY}, timeout=3,
        )
        if respuesta.status_code == 200:
            node = (respuesta.json() or {}).get('capacidades') or {}
            for clave in ('editar', 'eliminar', 'acuses', 'escribiendo', 'botones', 'listas', 'plantillas',
                          'reacciones'):
                if clave in node:
                    datos[clave] = bool(node[clave])
            if 'grupos_entrantes' in node or 'grupos_salientes' in node:
                datos['grupos'] = bool(node.get('grupos_entrantes') or node.get('grupos_salientes'))
            if 'multimedia_saliente' in node:
                datos['multimedia_saliente'] = bool(node['multimedia_saliente'])
            if 'multimedia_entrante' in node:
                datos['multimedia_entrante'] = bool(node['multimedia_entrante'])
            estado_compartido.set(CLAVE_CACHE_BAILEYS, datos, TTL_CACHE_SEG)
            return datos
        logger.warning('Node respondió %s a /capacidades; se usa el respaldo estático', respuesta.status_code)
    except Exception as ex:
        logger.warning('No se pudieron leer las capacidades de Node: %s', ex)
    estado_compartido.set(CLAVE_CACHE_BAILEYS, datos, TTL_FALLO_SEG)
    return datos


def capacidades_de(sesion):
    """Capacidades del proveedor de la sesión (dict con todas las claves de CAPACIDADES)."""
    proveedor = (getattr(sesion, 'proveedor', None) or 'baileys').lower()
    if proveedor == 'baileys':
        return _baileys()
    return dict(ESTATICAS.get(proveedor, _NADA))
