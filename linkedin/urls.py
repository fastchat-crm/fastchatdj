from django.urls import re_path

from whatsapp.bandeja import a_la_bandeja_unica

from .views import cuentasView, oauthCallbackView, oauthInicioView, oauthPaginaView, publicacionesView

linkedin_urls = (
    {
        "nombre": "Sesiones LinkedIn",
        "url": 'sesiones/',
        "vista": cuentasView,
    },
    {
        "nombre": "Publicaciones LinkedIn",
        "url": 'publicaciones/',
        "vista": publicacionesView,
    },
    {
        "nombre": "Comentarios LinkedIn",
        "url": 'comentarios/',
        "vista": a_la_bandeja_unica,
    },
)

urlpatterns = [
    re_path(r'^oauth/inicio/$', oauthInicioView, name='linkedin_oauth_inicio'),
    re_path(r'^oauth/callback/$', oauthCallbackView, name='linkedin_oauth_callback'),
    re_path(r'^oauth/pagina/$', oauthPaginaView, name='linkedin_oauth_pagina'),
]
for u in linkedin_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))
