from django.urls import re_path

from whatsapp.bandeja import a_la_bandeja_unica

from .view_centro import centroInstagramView
from .view_reglas import reglasComentariosInstagramView
from .view_contactos import contactosInstagramView
from .view_cuentas import cuentasView
from .view_monitoreo import monitoreoInstagramView
from .view_posts import publicacionesView
from .webhook_view import instagram_webhook

instagram_urls = (
    {
        "nombre": "Centro Instagram",
        "url": 'centro/',
        "vista": centroInstagramView,
    },
    {
        "nombre": "Sesiones Instagram",
        "url": 'sesiones/',
        "vista": cuentasView,
    },
    {
        "nombre": "Contactos Instagram",
        "url": 'contactos/',
        "vista": contactosInstagramView,
    },
    {
        "nombre": "Monitoreo Instagram",
        "url": 'monitoreo/',
        "vista": monitoreoInstagramView,
    },
)

urlpatterns = [
    re_path(r'^webhook/$', instagram_webhook, name='instagram_webhook'),
]
for u in instagram_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))

# URLs por red de antes: solo redirigen a la pantalla unificada. Van fuera de `instagram_urls` para que el
# detector de Módulos del sistema no las ofrezca como nuevas; los enlaces viejos siguen funcionando.
redirecciones_viejas = (
    ('conversaciones/', a_la_bandeja_unica),
    ('conversaciones-finalizadas/', a_la_bandeja_unica),
    ('conversaciones-pendiente-reconexion/', a_la_bandeja_unica),
    ('comentarios/', a_la_bandeja_unica),
    ('reglas-comentarios/', reglasComentariosInstagramView),
    ('publicaciones/', publicacionesView),
)
for url_vieja, vista in redirecciones_viejas:
    urlpatterns.append(re_path(r'^{}$'.format(url_vieja), vista))
