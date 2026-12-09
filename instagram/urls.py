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
        "nombre": "Conversaciones Instagram",
        "url": 'conversaciones/',
        "vista": a_la_bandeja_unica,
    },
    {
        "nombre": "Conversaciones finalizadas Instagram",
        "url": 'conversaciones-finalizadas/',
        "vista": a_la_bandeja_unica,
    },
    {
        "nombre": "Conversaciones pendiente reconexión Instagram",
        "url": 'conversaciones-pendiente-reconexion/',
        "vista": a_la_bandeja_unica,
    },
    {
        "nombre": "Contactos Instagram",
        "url": 'contactos/',
        "vista": contactosInstagramView,
    },
    {
        "nombre": "Comentarios Instagram",
        "url": 'comentarios/',
        "vista": a_la_bandeja_unica,
    },
    {
        "nombre": "Reglas de comentarios Instagram",
        "url": 'reglas-comentarios/',
        "vista": reglasComentariosInstagramView,
    },
    {
        "nombre": "Publicaciones Instagram",
        "url": 'publicaciones/',
        "vista": publicacionesView,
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
