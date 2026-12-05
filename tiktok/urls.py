from django.urls import re_path

from .view_centro import centroTikTokView
from .view_comentarios import comentariosTikTokView
from .view_conversaciones import (
    conversacionesTikTokView,
    conversacionesFinalizadasTikTokView,
)
from .view_contactos import contactosTikTokView
from .view_cuentas import cuentasView
from .view_monitoreo import monitoreoTikTokView
from .views_oauth import conectarView, oauthCallbackView, oauthInicioView
from .webhook_view import tiktok_webhook

tiktok_urls = (
    {
        "nombre": "Centro TikTok",
        "url": 'centro/',
        "vista": centroTikTokView,
    },
    {
        "nombre": "Sesiones TikTok",
        "url": 'sesiones/',
        "vista": cuentasView,
    },
    {
        "nombre": "Conversaciones TikTok",
        "url": 'conversaciones/',
        "vista": conversacionesTikTokView,
    },
    {
        "nombre": "Conversaciones finalizadas TikTok",
        "url": 'conversaciones-finalizadas/',
        "vista": conversacionesFinalizadasTikTokView,
    },
    {
        "nombre": "Contactos TikTok",
        "url": 'contactos/',
        "vista": contactosTikTokView,
    },
    {
        "nombre": "Comentarios TikTok",
        "url": 'comentarios/',
        "vista": comentariosTikTokView,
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
