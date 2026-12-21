"""Helpers de URL para Graph API y Facebook OAuth.

Centraliza la version de la API para que un upgrade de version sea un solo cambio.
Todo el que hable con Graph API toma la version de `GRAPH_API_VERSION` o de `build_graph_url`: no se escribe
una version a mano en ningun otro archivo (hay una prueba que lo vigila).
"""
from __future__ import annotations

from django.conf import settings


VERSION_POR_DEFECTO = 'v26.0'


def _version() -> str:
    """Lee la versión configurada (`settings.META_API_VERSION`) o cae a `VERSION_POR_DEFECTO`."""
    return getattr(settings, 'META_API_VERSION', VERSION_POR_DEFECTO) or VERSION_POR_DEFECTO


# Constante exportada para los pocos call sites que la quieran inline.
# Se evalua en import-time pero es seguro: settings ya está cargado cuando
# se importa este módulo desde una vista o servicio.
GRAPH_API_VERSION = _version()


def build_graph_url(path: str) -> str:
    """Devuelve URL absoluta a Graph API.

    `path` debe empezar con '/' (ej: '/me', '/{app_id}/businesses').
    """
    if not path.startswith('/'):
        path = '/' + path
    return f'https://graph.facebook.com/{_version()}{path}'


def build_instagram_url(path: str) -> str:
    """Devuelve URL absoluta a la API de Instagram con Instagram Login (graph.instagram.com), con la misma versión que
    Graph. Es la de las cuentas con `ConfigInstagram.via='instagram'`.

    `path` debe empezar con '/'.
    """
    if not path.startswith('/'):
        path = '/' + path
    return f'https://graph.instagram.com/{_version()}{path}'


def build_fb_url(path: str) -> str:
    """Devuelve URL absoluta a www.facebook.com (OAuth dialog, etc).

    `path` debe empezar con '/'.
    """
    if not path.startswith('/'):
        path = '/' + path
    return f'https://www.facebook.com/{_version()}{path}'
