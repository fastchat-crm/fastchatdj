from django.urls import re_path

from whatsapp.bandeja import a_la_bandeja_unica

from .views import oauthCallbackView, oauthInicioView, publicacionesView
from whatsapp.rutas_viejas import a_la_ruta_nueva

youtube_urls = (
)

urlpatterns = [
    re_path(r'^oauth/inicio/$', oauthInicioView, name='youtube_oauth_inicio'),
    re_path(r'^oauth/callback/$', oauthCallbackView, name='youtube_oauth_callback'),
]
for u in youtube_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))

# URLs por red de antes: solo redirigen a la pantalla unificada. Van fuera de `youtube_urls` para que el
# detector de Módulos del sistema no las ofrezca como nuevas; los enlaces viejos siguen funcionando.
redirecciones_viejas = (
    ('sesiones/', a_la_ruta_nueva),
    ('publicaciones/', publicacionesView),
    ('comentarios/', a_la_bandeja_unica),
)
for url_vieja, vista in redirecciones_viejas:
    urlpatterns.append(re_path(r'^{}$'.format(url_vieja), vista))
