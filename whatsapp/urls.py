from django.urls import re_path, path

from .bandeja import a_la_bandeja_unica
from .view_sesiones import sesionesView, mensajes_rapidos_view
from .view_ficha_contacto import (ficha_contacto_view, historial_contacto_view, ficha_campo_view, cierre_sugerido_view,
                                  mantener_abierta_view)
from .view_notas_actividades import (notas_view, actividad_crear_view, actividad_hecha_view, alta_pipeline_view,
                                     conversaciones_para_oportunidad_view)
from .view_sesion_activa import set_sesion_activa
from .meta_oauth_view import meta_oauth_start, meta_oauth_callback
from .meta_manual_view import (
    meta_manual_validar, meta_manual_conectar, meta_test_message, meta_registrar_numero,
    meta_request_code, meta_verify_code,
)
from .meta_diagnostico_view import (
    meta_diagnostico, meta_suscribir_waba_action, meta_configurar_webhook_action,
    meta_corregir_waba_action, meta_validar_conexion_action, meta_cambiar_nombre_action,
)
from .meta_webhook_log_view import meta_webhook_log, meta_webhook_log_poll, meta_webhook_log_detalle
from .meta_webhook_hits_view import meta_webhook_hits, meta_webhook_hits_poll, meta_webhook_hit_detalle
from .meta_foto_perfil_view import meta_actualizar_foto_perfil
from .sync_contacts import sync_contacts_view
from .update_profile_view import update_profile_view
from .view_contacto import contactoView
from .view_trazas import trazasView
from .view_monitoreo import monitoreoWhatsAppView
from .webhook_baileys_view import webhook_handler
from .webhook_batch_view import webhook_handler_batch
from .heartbeat_view import heartbeat_receiver
from .trace_receiver_view import trace_receiver
from .meta_webhook_view import meta_webhook
from .meta_social_webhook_view import instagram_webhook, messenger_webhook
from .tiktok_webhook_view import tiktok_webhook
from .view_plantillas import plantillasView
from .view_tarifas import tarifasView
from .view_etiquetas import etiquetasView
from .view_secuencias import secuenciasView
from .view_segmentos import segmentosView
from .view_centro import centroWhatsappView
from .view_growth import growthView
from .view_pipeline import pipelineView
from .view_campanas import campanasView
from .view_horarios import horariosView
from .view_analytics import analyticsView
from .view_supervision import supervisionView
from . import api_rest
from . import view_historial_publicaciones

whatsapp_urls = (
    {
        "nombre": "Centro WhatsApp",
        "url": 'centro/',
        "vista": centroWhatsappView,
    },
    {
        "nombre": "Sesiones",
        "url": 'sesiones/',
        "vista": sesionesView,
    },
    {
        "nombre": "Contactos",
        "url": 'contacto/',
        "vista": contactoView,
    },
    {
        "nombre": "Trazas / Logs (IA y conversaciones)",
        "url": 'trazas/',
        "vista": trazasView,
    },
    {
        "nombre": "Monitoreo webhook WhatsApp",
        "url": 'monitoreo/',
        "vista": monitoreoWhatsAppView,
    },
    {
        "nombre": "Plantillas WhatsApp",
        "url": 'plantillas/',
        "vista": plantillasView,
    },
    {
        "nombre": "Tarifas Meta",
        "url": 'tarifas/',
        "vista": tarifasView,
    },
    {
        "nombre": "Etiquetas",
        "url": 'etiquetas/',
        "vista": etiquetasView,
    },
    {
        "nombre": "Secuencias",
        "url": 'secuencias/',
        "vista": secuenciasView,
    },
    {
        "nombre": "Segmentos",
        "url": 'segmentos/',
        "vista": segmentosView,
    },
    {
        "nombre": "Enlaces de captación",
        "url": 'enlaces/',
        "vista": growthView,
    },
    {
        "nombre": "Pipeline de ventas",
        "url": 'pipeline/',
        "vista": pipelineView,
    },
    {
        "nombre": "Campañas",
        "url": 'campanas/',
        "vista": campanasView,
    },
    {
        "nombre": "Horarios de atención",
        "url": 'horarios/',
        "vista": horariosView,
    },
    {
        "nombre": "Analytics",
        "url": 'analytics/',
        "vista": analyticsView,
    },
    {
        "nombre": "Supervision",
        "url": 'supervision/',
        "vista": supervisionView,
    },
)

urlpatterns = [
    path('webhook_handler/', webhook_handler, name='whatsapp_webhook_handler'),
    path('webhook_handler/batch/', webhook_handler_batch, name='whatsapp_webhook_handler_batch'),
    path('heartbeat/', heartbeat_receiver, name='whatsapp_heartbeat'),
    path('trace/', trace_receiver, name='whatsapp_trace_receiver'),
    path('meta_webhook/', meta_webhook, name='whatsapp_meta_webhook'),
    path('meta/oauth/start/', meta_oauth_start, name='whatsapp_meta_oauth_start'),
    path('meta/oauth/callback/', meta_oauth_callback, name='whatsapp_meta_oauth_callback'),
    path('meta/manual/validar/', meta_manual_validar, name='whatsapp_meta_manual_validar'),
    path('meta/manual/conectar/', meta_manual_conectar, name='whatsapp_meta_manual_conectar'),
    path('meta/test-message/<int:sesion_id>/', meta_test_message, name='whatsapp_meta_test_message'),
    path('sesiones/<int:sesion_id>/mensajes-rapidos/', mensajes_rapidos_view, name='whatsapp_mensajes_rapidos'),
    path('historial-publicaciones/', view_historial_publicaciones.resumen, name='whatsapp_historial_publicaciones_resumen'),
    path('historial-publicaciones/<int:sesion_id>/', view_historial_publicaciones.estado,
         name='whatsapp_historial_publicaciones'),
    path('historial-publicaciones/<int:sesion_id>/traer/', view_historial_publicaciones.traer,
         name='whatsapp_historial_publicaciones_traer'),
    path('sesiones/<int:sesion_id>/registrar-numero/', meta_registrar_numero, name='whatsapp_meta_registrar_numero'),
    path('sesiones/<int:sesion_id>/request-code/', meta_request_code, name='whatsapp_meta_request_code'),
    path('sesiones/<int:sesion_id>/verify-code/', meta_verify_code, name='whatsapp_meta_verify_code'),
    path('ficha-contacto/<int:conversacion_id>/', ficha_contacto_view, name='whatsapp_ficha_contacto'),
    path('historial-contacto/<int:conversacion_id>/', historial_contacto_view, name='whatsapp_historial_contacto'),
    path('ficha-contacto/<int:conversacion_id>/campo/', ficha_campo_view, name='whatsapp_ficha_campo'),
    path('cierre-sugerido/<int:conversacion_id>/', cierre_sugerido_view, name='whatsapp_cierre_sugerido'),
    path('cierre-sugerido/<int:conversacion_id>/mantener/', mantener_abierta_view, name='whatsapp_cierre_mantener'),
    path('notas/<int:conversacion_id>/', notas_view, name='whatsapp_notas'),
    path('actividades/<int:card_id>/crear/', actividad_crear_view, name='whatsapp_actividad_crear'),
    path('actividades/<int:actividad_id>/hecha/', actividad_hecha_view, name='whatsapp_actividad_hecha'),
    path('pipeline/alta/<int:conversacion_id>/', alta_pipeline_view, name='whatsapp_pipeline_alta'),
    path('pipeline/conversaciones/', conversaciones_para_oportunidad_view, name='whatsapp_pipeline_conversaciones'),
    path('sesiones/<int:sesion_id>/diagnostico/', meta_diagnostico, name='whatsapp_meta_diagnostico'),
    path('sesiones/<int:sesion_id>/suscribir-waba/', meta_suscribir_waba_action, name='whatsapp_meta_suscribir_waba'),
    path('sesiones/<int:sesion_id>/corregir-waba/', meta_corregir_waba_action, name='whatsapp_meta_corregir_waba'),
    path('sesiones/<int:sesion_id>/validar-conexion/', meta_validar_conexion_action, name='whatsapp_meta_validar_conexion'),
    path('sesiones/<int:sesion_id>/cambiar-nombre/', meta_cambiar_nombre_action, name='whatsapp_meta_cambiar_nombre'),
    path('sesiones/<int:sesion_id>/configurar-webhook/', meta_configurar_webhook_action, name='whatsapp_meta_configurar_webhook'),
    path('sesiones/<int:sesion_id>/webhook-log/', meta_webhook_log, name='whatsapp_meta_webhook_log'),
    path('sesiones/<int:sesion_id>/webhook-log/poll/', meta_webhook_log_poll, name='whatsapp_meta_webhook_log_poll'),
    path('sesiones/<int:sesion_id>/webhook-log/<int:evento_id>/', meta_webhook_log_detalle, name='whatsapp_meta_webhook_log_detalle'),
    path('meta/webhook-hits/', meta_webhook_hits, name='whatsapp_meta_webhook_hits'),
    path('meta/webhook-hits/poll/', meta_webhook_hits_poll, name='whatsapp_meta_webhook_hits_poll'),
    path('meta/webhook-hits/<int:hit_id>/', meta_webhook_hit_detalle, name='whatsapp_meta_webhook_hit_detalle'),
    path('sesiones/<int:sesion_id>/profile-picture/', meta_actualizar_foto_perfil, name='whatsapp_meta_foto_perfil'),
    # Alias legacy (deprecados): cada webhook social vive ahora bajo su propia
    # app/URL — Instagram /instagram/webhook/, Messenger /facebook/webhook/,
    # TikTok /tiktok/webhook/. Se conservan para no romper dashboards ya
    # configurados con la URL antigua.
    path('instagram_webhook/', instagram_webhook, name='whatsapp_instagram_webhook'),
    path('messenger_webhook/', messenger_webhook, name='whatsapp_messenger_webhook'),
    path('tiktok_webhook/', tiktok_webhook, name='whatsapp_tiktok_webhook'),
    path('sesion-activa/', set_sesion_activa, name='whatsapp_set_sesion_activa'),
    path('sync-contacts/', sync_contacts_view, name='sync_contacts'),
    path('whatsapp/update-profile/', update_profile_view, name='update_profile'),

    # -------------------------------------------------------------------------
    # REST API v1 (X-API-Key header required)
    # -------------------------------------------------------------------------
    path('api/v1/contactos/',                      api_rest.contactos,              name='api_v1_contactos'),
    path('api/v1/contactos/<int:pk>/',             api_rest.contacto_detalle,       name='api_v1_contacto_detalle'),
    path('api/v1/conversaciones/',                 api_rest.conversaciones,         name='api_v1_conversaciones'),
    path('api/v1/conversaciones/<int:pk>/mensajes/', api_rest.conversacion_mensajes, name='api_v1_conv_mensajes'),
    path('api/v1/conversaciones/<int:pk>/asignar/',  api_rest.conversacion_asignar,  name='api_v1_conv_asignar'),
    path('api/v1/conversaciones/<int:pk>/etapa/',    api_rest.conversacion_etapa,    name='api_v1_conv_etapa'),
    path('api/v1/conversaciones/<int:pk>/enviar/',   api_rest.conversacion_enviar,   name='api_v1_conv_enviar'),
    path('api/v1/mensajes/enviar/',                api_rest.enviar_mensaje,         name='api_v1_enviar_mensaje'),
    path('api/v1/etiquetas/aplicar/',              api_rest.etiquetas_aplicar,      name='api_v1_etiquetas_aplicar'),
    path('api/v1/capi/evento/',                    api_rest.capi_evento,            name='api_v1_capi_evento'),
    path('api/v1/campanas/<int:pk>/stats/',        api_rest.campana_stats,          name='api_v1_campana_stats'),
]

for u in whatsapp_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))

# URLs por red de antes: solo redirigen a la pantalla unificada. Van fuera de `whatsapp_urls` para que el
# detector de Módulos del sistema no las ofrezca como nuevas; los enlaces viejos siguen funcionando.
redirecciones_viejas = (
    ('conversaciones/', a_la_bandeja_unica),
    ('conversaciones-finalizadas/', a_la_bandeja_unica),
    ('conversaciones-pendiente-reconexion/', a_la_bandeja_unica),
    ('conversaciones-caducadas/', a_la_bandeja_unica),
)
for url_vieja, vista in redirecciones_viejas:
    urlpatterns.append(re_path(r'^{}$'.format(url_vieja), vista))

# Cuentas y guías por red bajo el conector único (2026-12-09, «Conexión y guía únicas», whatsapp/rutas_viejas.py): el
# módulo /whatsapp/sesiones/ o /whatsapp/centro/ da el permiso por prefijo. No son pantallas del menú, por eso van fuera
# de `whatsapp_urls`.
from instagram.view_cuentas import cuentasView as cuentas_instagram  # noqa: E402
from facebook.view_cuentas import cuentasView as cuentas_facebook  # noqa: E402
from tiktok.view_cuentas import cuentasView as cuentas_tiktok  # noqa: E402
from youtube.views import cuentasView as cuentas_youtube  # noqa: E402
from linkedin.views import cuentasView as cuentas_linkedin  # noqa: E402
from instagram.view_centro import centroInstagramView  # noqa: E402
from facebook.view_centro import centroFacebookView  # noqa: E402
from tiktok.view_centro import centroTikTokView  # noqa: E402
from crm.view_centro import centroCrmView  # noqa: E402
from youtube.view_centro import centroYouTubeView  # noqa: E402
from linkedin.view_centro import centroLinkedInView  # noqa: E402

rutas_por_red = (
    ('sesiones/instagram/', cuentas_instagram),
    ('sesiones/facebook/', cuentas_facebook),
    ('sesiones/tiktok/', cuentas_tiktok),
    ('sesiones/youtube/', cuentas_youtube),
    ('sesiones/linkedin/', cuentas_linkedin),
    ('centro/instagram/', centroInstagramView),
    ('centro/facebook/', centroFacebookView),
    ('centro/tiktok/', centroTikTokView),
    ('centro/crm/', centroCrmView),
    ('centro/youtube/', centroYouTubeView),
    ('centro/linkedin/', centroLinkedInView),
)
for url_red, vista in rutas_por_red:
    urlpatterns.append(re_path(r'^{}$'.format(url_red), vista))
