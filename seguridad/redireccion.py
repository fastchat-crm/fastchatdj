"""Destinos de redirección que llegan de fuera (GET, POST o una URL guardada): solo rutas de este sitio.

`url_interna` acepta una ruta local ("/algo", nunca "//otro.sitio" ni "/\\otro.sitio") o una URL absoluta de este
mismo sitio (el host de la petición o el de `URL_GENERAL`, con https si la petición es https). Cualquier otra cosa
devuelve `por_defecto`: así un enlace armado no manda al usuario a otro dominio (redirección abierta).
"""
from urllib.parse import urlsplit

from django.conf import settings
from django.utils.http import url_has_allowed_host_and_scheme

POR_DEFECTO = '/panel/'


def _hosts_propios(request):
    hosts = {request.get_host()}
    general = urlsplit(getattr(settings, 'URL_GENERAL', '') or '').netloc
    if general:
        hosts.add(general)
    return hosts


def url_interna(request, url, por_defecto=POR_DEFECTO):
    destino = str(url or '').strip()
    if not destino or destino.startswith(('//', '/\\', '\\')):
        return por_defecto
    if url_has_allowed_host_and_scheme(destino, allowed_hosts=_hosts_propios(request),
                                       require_https=request.is_secure()):
        return destino
    return por_defecto
