from django.urls import re_path

from whatsapp.bandeja import a_la_bandeja_unica

from .view_centro import centroFacebookView
from .view_reglas import reglasComentariosFacebookView
from .view_contactos import contactosFacebookView
from .view_cuentas import cuentasView
from .view_login_meta import oauthCallbackView, oauthElegirView, oauthInicioView, oauthResultadoView
from .view_monitoreo import monitoreoFacebookView
from .view_posts import publicacionesView
from .webhook_view import messenger_webhook

facebook_urls = (
    {
        "nombre": "Centro Facebook",
        "url": 'centro/',
        "vista": centroFacebookView,
    },
    {
        "nombre": "Sesiones Facebook",
        "url": 'sesiones/',
        "vista": cuentasView,
    },
    {
        "nombre": "Contactos Facebook",
        "url": 'contactos/',
        "vista": contactosFacebookView,
    },
    {
        "nombre": "Monitoreo Facebook",
        "url": 'monitoreo/',
        "vista": monitoreoFacebookView,
    },
)

urlpatterns = [
    re_path(r'^webhook/$', messenger_webhook, name='messenger_webhook'),
    re_path(r'^oauth/inicio/$', oauthInicioView, name='facebook_oauth_inicio'),
    re_path(r'^oauth/callback/$', oauthCallbackView, name='facebook_oauth_callback'),
    re_path(r'^oauth/elegir/$', oauthElegirView, name='facebook_oauth_elegir'),
    re_path(r'^oauth/resultado/$', oauthResultadoView, name='facebook_oauth_resultado'),
]
for u in facebook_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))

# URLs por red de antes: solo redirigen a la pantalla unificada. Van fuera de `facebook_urls` para que el
# detector de Módulos del sistema no las ofrezca como nuevas; los enlaces viejos siguen funcionando.
redirecciones_viejas = (
    ('conversaciones/', a_la_bandeja_unica),
    ('conversaciones-finalizadas/', a_la_bandeja_unica),
    ('comentarios/', a_la_bandeja_unica),
    ('reglas-comentarios/', reglasComentariosFacebookView),
    ('publicaciones/', publicacionesView),
)
for url_vieja, vista in redirecciones_viejas:
    urlpatterns.append(re_path(r'^{}$'.format(url_vieja), vista))
