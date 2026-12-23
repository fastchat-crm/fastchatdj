from django.urls import re_path

from whatsapp.bandeja import a_la_bandeja_unica

from .view_reglas import reglasComentariosInstagramView
from .view_contactos import contactosInstagramView
from .view_login_callback import oauthInstagramCallbackView
from .view_login_inicio import oauthInstagramInicioView
from .view_login_resultado import oauthInstagramResultadoView
from .view_monitoreo import monitoreoInstagramView
from .view_posts import publicacionesView
from .view_unificado_callback import oauthUnificadoCallbackView
from .view_unificado_elegir import oauthUnificadoElegirView
from .view_unificado_inicio import oauthUnificadoInicioView
from .view_unificado_resultado import oauthUnificadoResultadoView
from .webhook_view import instagram_webhook
from whatsapp.rutas_viejas import a_la_ruta_nueva

instagram_urls = (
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
    re_path(r'^oauth/inicio/$', oauthInstagramInicioView, name='instagram_oauth_inicio'),
    re_path(r'^oauth/callback/$', oauthInstagramCallbackView, name='instagram_oauth_callback'),
    re_path(r'^oauth/resultado/$', oauthInstagramResultadoView, name='instagram_oauth_resultado'),
    re_path(r'^unificado/oauth/inicio/$', oauthUnificadoInicioView, name='instagram_unificado_inicio'),
    re_path(r'^unificado/oauth/callback/$', oauthUnificadoCallbackView, name='instagram_unificado_callback'),
    re_path(r'^unificado/oauth/elegir/$', oauthUnificadoElegirView, name='instagram_unificado_elegir'),
    re_path(r'^unificado/oauth/resultado/$', oauthUnificadoResultadoView, name='instagram_unificado_resultado'),
]
for u in instagram_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))

# URLs por red de antes: solo redirigen a la pantalla unificada. Van fuera de `instagram_urls` para que el
# detector de Módulos del sistema no las ofrezca como nuevas; los enlaces viejos siguen funcionando.
redirecciones_viejas = (
    ('sesiones/', a_la_ruta_nueva),
    ('centro/', a_la_ruta_nueva),
    ('conversaciones/', a_la_bandeja_unica),
    ('conversaciones-finalizadas/', a_la_bandeja_unica),
    ('conversaciones-pendiente-reconexion/', a_la_bandeja_unica),
    ('comentarios/', a_la_bandeja_unica),
    ('reglas-comentarios/', reglasComentariosInstagramView),
    ('publicaciones/', publicacionesView),
)
for url_vieja, vista in redirecciones_viejas:
    urlpatterns.append(re_path(r'^{}$'.format(url_vieja), vista))
