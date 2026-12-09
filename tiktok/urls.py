from django.urls import re_path

from whatsapp.bandeja import a_la_bandeja_unica

from .view_contactos import contactosTikTokView
from .view_monitoreo import monitoreoTikTokView
from .view_publicaciones import publicacionesTikTokView
from .views_oauth import conectarView, oauthCallbackView, oauthInicioView
from .webhook_view import tiktok_webhook
from whatsapp.rutas_viejas import a_la_ruta_nueva

tiktok_urls = (
    {
        "nombre": "Contactos TikTok",
        "url": 'contactos/',
        "vista": contactosTikTokView,
    },
    {
        "nombre": "Monitoreo TikTok",
        "url": 'monitoreo/',
        "vista": monitoreoTikTokView,
    },
)

urlpatterns = [
    re_path(r'^webhook/$', tiktok_webhook, name='tiktok_webhook'),
    re_path(r'^conectar/$', conectarView, name='tiktok_conectar'),
    re_path(r'^oauth/inicio/$', oauthInicioView, name='tiktok_oauth_inicio'),
    re_path(r'^oauth/callback/$', oauthCallbackView, name='tiktok_oauth_callback'),
]
for u in tiktok_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))

# URLs por red de antes: solo redirigen a la pantalla unificada. Van fuera de `tiktok_urls` para que el
# detector de Módulos del sistema no las ofrezca como nuevas; los enlaces viejos siguen funcionando.
redirecciones_viejas = (
    ('sesiones/', a_la_ruta_nueva),
    ('centro/', a_la_ruta_nueva),
    ('conversaciones/', a_la_bandeja_unica),
    ('conversaciones-finalizadas/', a_la_bandeja_unica),
    ('comentarios/', a_la_bandeja_unica),
    ('publicaciones/', publicacionesTikTokView),
)
for url_vieja, vista in redirecciones_viejas:
    urlpatterns.append(re_path(r'^{}$'.format(url_vieja), vista))
