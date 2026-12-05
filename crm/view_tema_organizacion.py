import logging

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.views.decorators.http import require_GET

from core import tema_organizacion as colores
from core import tema_plantilla as plantilla
from crm.tema_resolucion import tema_de_usuario

logger = logging.getLogger(__name__)

CACHE_LARGA = 'private, max-age=31536000, immutable'
SIN_CACHE = 'private, no-store'
URL_HOJA_MUESTRA = '/crm/tema/muestra/hoja.css?p={}&s={}&v={}'


def _hoja(contenido, cache_control):
    respuesta = HttpResponse(contenido, content_type='text/css; charset=utf-8')
    respuesta['Cache-Control'] = cache_control
    respuesta['X-Content-Type-Options'] = 'nosniff'
    return respuesta


@require_GET
def tema_css_view(request, huella):
    """Hoja con los colores con que ve la app quien la pide (`core/tema_plantilla.css`).

    El tema sale siempre de `request.user` (su organización o, si no eligió, la plataforma; un
    anónimo, la plataforma), nunca de la URL: la huella solo sirve para la caché larga. Si no
    coincide con el tema vigente (página vieja) se responde el vigente sin guardar en caché; con los
    colores de la plantilla, una hoja vacía.
    """
    try:
        tema = tema_de_usuario(getattr(request, 'user', None))
    except Exception:
        logger.exception('No se pudo armar la hoja de colores')
        tema = None
    if tema is None:
        return _hoja('', SIN_CACHE)
    cache_control = CACHE_LARGA if huella == tema['huella'] else SIN_CACHE
    return _hoja(plantilla.hoja(tema['primario'], tema['secundario']), cache_control)


def _colores_de_la_url(request):
    """(primario, secundario) de `?p=rrggbb&s=rrggbb`, validados; None si alguno no vale."""
    primario = colores.normalizar_hex('#' + str(request.GET.get('p', '')))
    secundario = colores.normalizar_hex('#' + str(request.GET.get('s', '')))
    if primario is None or secundario is None:
        return None
    return primario, secundario


@login_required
@require_GET
def tema_muestra_view(request):
    """Página de muestra con los componentes de la plantilla original para la vista previa de
    Configuración del sitio y de Perfil de empresa (se abre en un iframe del mismo sitio). Los
    colores salen de la URL validados y no se guarda nada; con los de la plantilla no carga hoja. Se
    pinta sin `request`: no necesita los procesadores de contexto y se pide en cada cambio de color."""
    par = _colores_de_la_url(request)
    if par is None:
        return HttpResponse('Colores no válidos.', status=400, content_type='text/plain; charset=utf-8')
    hoja = None if plantilla.es_defecto(*par) else URL_HOJA_MUESTRA.format(par[0][1:], par[1][1:], plantilla.VERSION)
    respuesta = HttpResponse(render_to_string('crm/tema/muestra.html', {'hoja_url': hoja}))
    respuesta['X-Frame-Options'] = 'SAMEORIGIN'
    respuesta['Cache-Control'] = SIN_CACHE
    return respuesta


@login_required
@require_GET
def tema_muestra_css_view(request):
    """La hoja de unos colores cualquiera para la muestra. Solo pasan colores #RRGGBB; la URL lleva
    la versión del algoritmo, así que se puede guardar en caché."""
    par = _colores_de_la_url(request)
    if par is None:
        return _hoja('', SIN_CACHE)
    return _hoja(plantilla.hoja(*par), CACHE_LARGA)
