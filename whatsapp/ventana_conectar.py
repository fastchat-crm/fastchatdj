"""Conectar una red en una ventana emergente (pedido del dueño, 2026-12-07: "el conectar cuenta tiktok me gustó pero no
me abrió en un popup").

En Redes conectadas (`/whatsapp/sesiones/`) los botones "Conectar" y "Reconectar" de las redes con inicio de sesión
(Facebook e Instagram por Meta, TikTok, LinkedIn y YouTube) llevan `data-conectar-red`: `static/js/whatsapp/cuentas_red.js`
abre su ruta de inicio con `?ventana=<id>` (un id al azar por ventana) en una ventana centrada. Si el navegador la
bloquea, el enlace sigue como siempre en la misma pestaña (sin `ventana`).

1. La ruta de inicio (`marcar`) recuerda en la sesión de Django que esta conexión va en ventana, con su id
   (`VIGENCIA_SEG`). Sin `ventana` borra la marca, así una conexión en la misma pestaña nunca se confunde con una vieja.
2. Cuando la ruta de inicio o la de vuelta (callback, URL registrada en cada red: no cambia) responde con una redirección
   a una pantalla de MensajerIA (`entregar`), en vez de seguirla dentro de la ventana pinta
   `whatsapp/sesiones/ventana_conectar.html`: avisa a la página de origen por BroadcastChannel (`CANAL`) y por
   `window.opener.postMessage`, y se cierra. La página de origen va a ese destino, que muestra el resultado (los avisos de
   Django no se leen en la ventana: los pinta la página de origen) o el paso que falta (elegir la página de Facebook o
   de LinkedIn). Solo responde la pestaña que abrió esa ventana (el id). Las redirecciones hacia la red (URL absoluta)
   siguen en la ventana.
3. Si la ventana no se puede cerrar o nadie la escucha, ella misma va al destino: nunca se pierde el resultado.
"""
import re
import time

from django.http import HttpResponse, HttpResponseRedirect
from django.template.loader import get_template

CLAVE = 'conectar_en_ventana'
PARAMETRO = 'ventana'
VIGENCIA_SEG = 15 * 60
CANAL = 'fc-conectar-red'
ID_VALIDO = re.compile(r'^[a-z0-9]{6,32}$')
PLANTILLA = 'whatsapp/sesiones/ventana_conectar.html'


def _sesion(request):
    return getattr(request, 'session', None)


def marcar(request):
    """En la ruta de inicio: con `?ventana=<id>`, esta conexión va en ventana; sin él (o con un id inválido), no."""
    sesion = _sesion(request)
    if sesion is None:
        return
    ventana = str(request.GET.get(PARAMETRO) or '')
    if ID_VALIDO.match(ventana):
        sesion[CLAVE] = {'id': ventana, 'creada': int(time.time())}
    else:
        sesion.pop(CLAVE, None)


def activa(request):
    """El id de la ventana de esta conexión, o '' si no va en ventana o la marca venció."""
    sesion = _sesion(request)
    marca = sesion.get(CLAVE) if sesion is not None else None
    if not isinstance(marca, dict) or not isinstance(marca.get('creada'), int):
        return ''
    if not 0 <= time.time() - marca['creada'] <= VIGENCIA_SEG:
        return ''
    ventana = str(marca.get('id') or '')
    return ventana if ID_VALIDO.match(ventana) else ''


def destino_propio(respuesta):
    """La ruta de MensajerIA a la que redirige `respuesta`, o '' si no es una redirección a una ruta propia."""
    if not isinstance(respuesta, HttpResponseRedirect):
        return ''
    destino = str(respuesta.get('Location') or '')
    return destino if destino.startswith('/') and not destino.startswith('//') and '\\' not in destino else ''


def entregar(request, respuesta):
    """Si la conexión va en ventana y `respuesta` vuelve a MensajerIA, la página que cierra la ventana y lleva a la de
    origen a ese destino; si no, `respuesta` tal cual."""
    destino = destino_propio(respuesta)
    ventana = activa(request) if destino else ''
    if not ventana:
        return respuesta
    _sesion(request).pop(CLAVE, None)
    pagina = HttpResponse(get_template(PLANTILLA).render({'destino': destino, 'canal': CANAL, 'ventana': ventana}))
    pagina['Cache-Control'] = 'no-store'
    return pagina
