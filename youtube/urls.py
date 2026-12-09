from django.urls import re_path

from whatsapp.bandeja import a_la_bandeja_unica

from .views import cuentasView, oauthCallbackView, oauthInicioView, publicacionesView

youtube_urls = (
    {
        "nombre": "Sesiones YouTube",
        "url": 'sesiones/',
        "vista": cuentasView,
    },
    {
        "nombre": "Publicaciones YouTube",
        "url": 'publicaciones/',
        "vista": publicacionesView,
    },
    {
        "nombre": "Comentarios YouTube",
        "url": 'comentarios/',
        "vista": a_la_bandeja_unica,
    },
)

urlpatterns = [
    re_path(r'^oauth/inicio/$', oauthInicioView, name='youtube_oauth_inicio'),
    re_path(r'^oauth/callback/$', oauthCallbackView, name='youtube_oauth_callback'),
]
for u in youtube_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))
