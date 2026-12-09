from django.urls import re_path

from whatsapp.bandeja import a_la_bandeja_unica

from .views import cuentasView, oauthCallbackView, oauthInicioView, publicacionesView

youtube_urls = (
    {
        "nombre": "Sesiones YouTube",
        "url": 'sesiones/',
        "vista": cuentasView,
    },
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
    ('publicaciones/', publicacionesView),
    ('comentarios/', a_la_bandeja_unica),
)
for url_vieja, vista in redirecciones_viejas:
    urlpatterns.append(re_path(r'^{}$'.format(url_vieja), vista))
