"""Saneado del HTML que se publica en páginas públicas (términos y condiciones, privacidad).

Lista blanca con `nh3` (instalado en el venv de producción): etiquetas de texto, listas, tablas, `code`,
`pre` y enlaces http(s), mailto o tel; `class` solo con nombres de clase válidos; fuera scripts, estilos,
iframes, formularios, imágenes, atributos `on*`, `style` y esquemas como `javascript:`. Si `nh3` faltara, se escapa todo: el texto se ve como código, nunca se ejecuta.
Se aplica al guardar (ConfiguracionTerminosForm) y al mostrar (public/view_terminoscondiciones.py).
"""
import re

from django.utils.html import escape

ETIQUETAS = {
    'a', 'b', 'blockquote', 'br', 'div', 'em', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'hr', 'i', 'li', 'ol', 'p',
    'small', 'span', 'strong', 'sub', 'sup', 'table', 'tbody', 'td', 'tfoot', 'th', 'thead', 'tr', 'u', 'ul',
    'code', 'pre',
}
ATRIBUTOS = {'*': {'class'}, 'a': {'href', 'title'}, 'td': {'colspan', 'rowspan'}, 'th': {'colspan', 'rowspan', 'scope'}}
_CLASE = re.compile(r'^[A-Za-z0-9_-]{1,64}$')


def _filtrar_atributo(etiqueta, atributo, valor):
    if atributo != 'class':
        return valor
    clases = [c for c in str(valor).split() if _CLASE.match(c)][:20]
    return ' '.join(clases) or None
ESQUEMAS = {'http', 'https', 'mailto', 'tel'}


def sanear_html(valor):
    """HTML seguro para publicar con `|safe`. Vacío si no hay nada."""
    if not valor:
        return ''
    try:
        import nh3
    except ImportError:
        return escape(valor)
    return nh3.clean(str(valor), tags=ETIQUETAS, attributes=ATRIBUTOS, url_schemes=ESQUEMAS,
                     attribute_filter=_filtrar_atributo, link_rel='noopener noreferrer nofollow', strip_comments=True)


ETIQUETAS_NOTIFICACION = {'a', 'b', 'br', 'code', 'em', 'i', 'small', 'strong'}
ATRIBUTOS_NOTIFICACION = {'a': {'href', 'title'}}
_HREF_NOTIFICACION = re.compile(r'^(?:https?://[^/\\\s]|/[^/\\\s])', re.IGNORECASE)


def _href_notificacion(etiqueta, atributo, valor):
    """Un enlace de notificación solo va a http(s) o a una ruta local "/x": nunca "//otro.sitio" ni "/\\otro"."""
    if etiqueta == 'a' and atributo == 'href':
        return valor if _HREF_NOTIFICACION.match(str(valor).strip()) else None
    return valor


def sanear_notificacion(valor):
    """Cuerpo de una Notificacion listo para `|safe`: solo negritas, cursivas, saltos, `code`, `small` y enlaces
    http(s) o relativos. Cubre también los avisos viejos guardados antes de escapar en el origen."""
    if not valor:
        return ''
    try:
        import nh3
    except ImportError:
        return escape(valor)
    return nh3.clean(str(valor), tags=ETIQUETAS_NOTIFICACION, attributes=ATRIBUTOS_NOTIFICACION,
                     url_schemes={'http', 'https'}, attribute_filter=_href_notificacion,
                     link_rel='noopener noreferrer nofollow', strip_comments=True)
