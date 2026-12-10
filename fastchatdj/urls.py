"""
   Django 4.1
"""
from django.contrib import admin
from django.urls import path

from area_geografica.urls import area_geografica_urls
from core.funciones import db_table_exists
from django.contrib import admin
from django.urls import path, include, re_path
from django.views.generic import RedirectView
from django.views.static import serve

from autenticacion.urls import autenticacion_urls
from autenticacion.view_perfil import perfilView
from core.ajax import ConsultasAjax
from crm.urls import crm_urls
from objetos.urls import objetos_urls
from automatizacion.urls import automatizacion_urls
from fastchatdj.view_clearsitedata import clearSiteDataView
from fastchatdj.view_health import health_view
from fastchatdj import settings
from fastchatdj.view_redirect import redirectView, redirectToUrlView
from seguridad.api_mensajeria import enviar_mensaje_view
from crm.api_ia import consultar_ia_view
from crm.chat_widget import embed_js_view, widget_mensaje_view, pagina_chat_view
from seguridad.models import Configuracion, Modulo
from seguridad.urls import seguridad_urls
from seguridad.view_bienvenida import aceptar_invitacion_view, bienvenida_view, saltar_view
from seguridad.view_index import index
from public.view_landing import home_view
from django.conf.urls.static import static
from core.consultas import consultas
from seguridad.view_notificaciones import notificacionesView
from seguridad.idioma import cambiar_idioma_view
from whatsapp.urls import whatsapp_urls
from whatsapp.view_enlaces_rastreados import enlaceRastreadoRedirectView
from whatsapp.bandeja import REDES_REGLAS
from whatsapp.view_bandeja import bandejaConversacionesView, bandejaComentariosView
from whatsapp.view_publicaciones_unificadas import cifrasPublicacionView, publicacionesUnificadasView
from whatsapp.view_acciones_publicacion import accionesPublicacionView
from whatsapp.view_respuestas_automaticas import respuestasAutomaticasRedView, respuestasAutomaticasView
from whatsapp.view_planificador import planificadorView
from whatsapp.view_crear_con_ia import crearConIAView
from whatsapp.view_crear_con_ia_anterior import crearConIAAnteriorView
from whatsapp.view_costos_clientes import costosClientesView
from whatsapp.view_calendario_publicaciones import calendarioPublicacionesView
from whatsapp.view_resultados import resultadosPautaView, resultadosRedView
from whatsapp.view_pauta_ia import pautaIaView
from whatsapp.view_cuentas_publicitarias import cuentasPublicitariasView
from whatsapp.view_contactos_unificados import contactosUnificadosView
from youtube.views import nuevaPublicacionView as nuevaPublicacionYouTubeView
from linkedin.views import nuevaPublicacionView as nuevaPublicacionLinkedInView
from instagram.urls import instagram_urls
from facebook.urls import facebook_urls
from tiktok.urls import tiktok_urls
from youtube.urls import youtube_urls
from linkedin.urls import linkedin_urls
from agenda.urls import agenda_urls

confi = Configuracion.get_instancia()
icon_url = confi.ico.url if confi.ico else ""
favicon_view = RedirectView.as_view(url=icon_url, permanent=True)
urls_sistema = (
    {
        "nombre": "Áreas Geográficas",
        "url": "area-geografica/",
        "sub_urls": area_geografica_urls,
        "include": include('area_geografica.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Autenticación",
        "url": 'autenticacion/',
        "sub_urls": autenticacion_urls,
        "include": include('autenticacion.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Seguridad",
        "url": 'seguridad/',
        "sub_urls": seguridad_urls,
        "include": include('seguridad.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Whatsapp",
        "url": 'whatsapp/',
        "sub_urls": whatsapp_urls,
        "include": include('whatsapp.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Instagram",
        "url": 'instagram/',
        "sub_urls": instagram_urls,
        "include": include('instagram.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Facebook",
        "url": 'facebook/',
        "sub_urls": facebook_urls,
        "include": include('facebook.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "TikTok",
        "url": 'tiktok/',
        "sub_urls": tiktok_urls,
        "include": include('tiktok.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "YouTube",
        "url": 'youtube/',
        "sub_urls": youtube_urls,
        "include": include('youtube.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "LinkedIn",
        "url": 'linkedin/',
        "sub_urls": linkedin_urls,
        "include": include('linkedin.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Crm",
        "url": 'crm/',
        "sub_urls": crm_urls,
        "include": include('crm.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Automatizaciones",
        "url": 'automatizacion/',
        "sub_urls": automatizacion_urls,
        "include": include('automatizacion.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Objetos personalizados",
        "url": 'objetos/',
        "sub_urls": objetos_urls,
        "include": include('objetos.urls'),
        "name": None,
        "vista": None
    },
    {
        "nombre": "Agenda",
        "url": 'agenda/',
        "sub_urls": agenda_urls,
        "include": include('agenda.urls'),
        "name": None,
        "vista": None
    },
)


def _redes(*listas):
    """`todas|<red>|...` para las rutas únicas: las redes salen de la lista de cada pantalla, nunca escritas aquí."""
    from whatsapp import bandeja, contactos_unificados, publicaciones_unificadas
    redes = {'conversaciones': bandeja.REDES, 'comentarios': bandeja.REDES_COMENTARIO + bandeja.REDES_COMENTARIO_EN_VIVO,
             'publicaciones': publicaciones_unificadas.REDES, 'contactos': contactos_unificados.REDES}
    return '|'.join((bandeja.TODAS,) + tuple(red for lista in listas for red in redes[lista]))


urlpatterns = [
    path('admin/', admin.site.urls),
    path('health/', health_view, name='health_check'),
    path('', home_view),
    path('panel/', index),
    path('bienvenida/', bienvenida_view),
    path('bienvenida/saltar/', saltar_view),
    path('bienvenida/invitacion/<str:uidb64>/<str:token>/', aceptar_invitacion_view),
    path('bienvenida/<slug:paso>/', bienvenida_view),
    path('notificaciones/', notificacionesView),
    path('idioma/<str:codigo>/', cambiar_idioma_view),
    re_path(r'^conversaciones/(?:(?P<red>' + _redes('conversaciones') + r')/(?:(?P<estado>abiertas|caducadas|por-reconectar|cerradas)/)?)?$', bandejaConversacionesView),
    re_path(r'^comentarios/(?:(?P<red>' + _redes('comentarios') + r')/)?$', bandejaComentariosView),
    path('publicaciones/planificador/', planificadorView),
    path('publicaciones/planificador/crear/', crearConIAAnteriorView),
    path('publicaciones/generar-con-ia/', crearConIAView),
    path('publicaciones/resultados/', resultadosRedView),
    path('publicaciones/cifras/', cifrasPublicacionView),
    path('publicaciones/acciones/', accionesPublicacionView),
    path('publicaciones/calendario/', calendarioPublicacionesView),
    path('whatsapp/campanas/resultados-pauta/', resultadosPautaView),
    path('seguridad/resultados-redes/', resultadosRedView),
    path('seguridad/resultados-pauta/', resultadosPautaView),
    path('whatsapp/campanas/pauta-ia/', pautaIaView),
    path('whatsapp/campanas/cuentas-publicitarias/', cuentasPublicitariasView),
    path('seguridad/pauta-ia/', pautaIaView),
    path('seguridad/costos-clientes/', costosClientesView),
    path('respuestas-automaticas/', respuestasAutomaticasView),
    re_path(r'^respuestas-automaticas/(?P<red>' + '|'.join(REDES_REGLAS) + r')/$', respuestasAutomaticasRedView),
    path('publicaciones/youtube/nueva/', nuevaPublicacionYouTubeView),
    path('publicaciones/linkedin/nueva/', nuevaPublicacionLinkedInView),
    re_path(r'^publicaciones/(?:(?P<red>' + _redes('publicaciones') + r')/(?:(?P<segmento>publicaciones|reels|videos|historias)/)?)?$', publicacionesUnificadasView),
    re_path(r'^contactos/(?:(?P<red>' + _redes('contactos') + r')/)?$', contactosUnificadosView),
    path('perfilpanel/', perfilView),
    path('consultas/', consultas, name='Consultas API'),
    path('ajaxrequest/', ConsultasAjax.as_view(), name='Ajax Consultas v1'),
    path('ajaxrequest/<slug:accion>', ConsultasAjax.as_view(), name='Ajax Consultas v1'),
    path('ajaxrequest/<slug:accion>/<str:pk>', ConsultasAjax.as_view(), name='Ajax Consultas v1'),
    path('redirect-to-url/<int:pk>/', redirectToUrlView),
    # urls apache
    re_path(r'^favicon\.ico', favicon_view),
    path('clear-site-data/', clearSiteDataView),
    # select2
    path("select2/", include("django_select2.urls")),
    path('', include('public.urls')),
    #webpush
    path('webpush/', include('webpush.urls')),
    # pwa
    path('', include('pwa.urls')),
    path('api/enviar-mensaje/', enviar_mensaje_view, name='api_enviar_mensaje'),
    path('api/ia/consultar/', consultar_ia_view, name='api_ia_consultar'),
    path('chat-widget/embed.js', embed_js_view, name='chat_widget_js'),
    path('chat-widget/api/mensaje/', widget_mensaje_view, name='chat_widget_mensaje'),
    path('chat/<str:embed_key>/', pagina_chat_view, name='chat_widget_pagina'),
    path('r/<slug:codigo>/', enlaceRastreadoRedirectView, name='enlace_rastreado'),
    path('voz/', include('voz.urls')),
    path('cotizador/', include('cotizador.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    urlpatterns += [re_path(r'^static/(?P<path>.*)$', serve, {'document_root': settings.STATIC_ROOT}),
                    re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}), ]

for u in urls_sistema:
    if u["vista"] and not u["include"]:
        if u["name"]:
            urlpatterns.append(path('{}'.format(u["url"]), u["vista"], name=u["name"]))
        else:
            urlpatterns.append(path('{}'.format(u["url"]), u["vista"]))
    elif not u["vista"] and u["include"]:
        if u["name"]:
            urlpatterns.append(path('{}'.format(u["url"]), u["include"], name=u["name"]))
        else:
            urlpatterns.append(path('{}'.format(u["url"]), u["include"]))

if db_table_exists(Modulo._meta.db_table):
    qs_modulos = Modulo.objects.filter(status=True)
    for u in urls_sistema:
        url = "/{}".format(u["url"])
        modulos = qs_modulos.filter(url__startswith=url)
        if u["sub_urls"]:
            for su in u["sub_urls"]:
                mod_url = "/{}{}".format(u["url"], su["url"])
                # if modulos.filter(url=mod_url).exists():
                #     mod = modulos.filter(url=mod_url).first()
                #     if mod.nombre != su["nombre"]:
                #         mod.nombre = su["nombre"]
                #         mod.save()

admin.site.site_header = "{} {}".format("Administración", "fastchatdj")
admin.site.site_title = "{} {}".format("Administración", "fastchatdj")
# Los clientes del panel son staff: el admin de Django queda solo para superusuarios (auditoría 2026-12-05, M4).
admin.site.has_permission = lambda request: request.user.is_active and request.user.is_superuser
