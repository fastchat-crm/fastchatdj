# Paquete `meta/` — integraciones con Meta Graph API

> Todas las llamadas directas a la Graph API de Meta (WhatsApp Cloud, Instagram, Messenger,
> CAPI) viven en este paquete. Ningún otro módulo debería hacer `requests` a
> `graph.facebook.com` directamente. No es una app Django (no está en `INSTALLED_APPS`,
> no tiene modelos): es una librería de servicios que usan `whatsapp/`, `instagram/`,
> `seguridad/` y los webhooks.

## Mapa de archivos

| Archivo | Para qué es |
|---|---|
| `__init__.py` | Índice del paquete: documenta la organización por dominio. |
| `urls.py` | Helpers de URL de Graph API (`build_graph_url`, `build_fb_url`). Centraliza la versión de la API (`settings.META_API_VERSION`, default v22.0) — un upgrade de versión es un solo cambio aquí. |
| `credenciales.py` | Lee las credenciales de la Meta App de la organización: singleton `seguridad.CredencialMetaApp` (BD) con fallback a settings/`credenciales.json`. Expone `get_meta_app_credentials()` → `(app_id, app_secret)`. |
| `webhook.py` | Utilidades comunes a los 3 webhooks Meta (WhatsApp Cloud, Instagram, Messenger): validación de firma HMAC-SHA256 (`X-Hub-Signature-256`), handshake del `hub.verify_token` y extractores de payload. **Fail-closed:** con `app_secret` valida y rechaza firmas inválidas; sin `app_secret` acepta con warning salvo que `settings.META_WEBHOOK_FAIL_CLOSED=True` (default True) — entonces rechaza. Los guards de los webhooks usan `if not firma_valida:` (permisivo sin secret devuelve True). |
| `autodetect.py` | Auto-detección de campos Meta a partir de App ID + Secret (+ System User Token opcional): nombre de App, Business, System User ID, scopes, expiración del token y `config_id` del Embedded Signup. Usado por la pantalla de credenciales Meta en `seguridad/`. |
| `validacion.py` | Checklist completo de credenciales: App ID + Secret válidos, token, scopes requeridos (`whatsapp_business_management`, …), Business Manager y WABAs accesibles. Alimenta el diagnóstico de conexión. |
| `webhook.py` (nota 2026-07-16) | `validar_firma_hmac` acepta str o LISTA de secrets (`credenciales.py::get_meta_app_secrets` = `CredencialMetaApp.app_secret` + `CredencialMetaApp.app_secrets_extra` (uno por línea, UI /seguridad/credencial-meta/) + fallback `META_APP_SECRETS_EXTRA` de credenciales.json). Necesario cuando hay dos Meta Apps (una WhatsApp Cloud, otra Messenger/IG) suscritas: cada una firma con su propio app_secret y con uno solo los webhooks de la otra se rechazaban como "Firma HMAC inválida". El campo `app_secrets_extra` requiere migración (la genera/corre el developer). |
| `perfiles.py` | Verificadores de perfil por canal: pingean Graph con las credenciales de cada `Config*` y persisten los datos visibles (username / page_name / display_phone) + `ultima_sincronizacion`. Devuelven `(ok, info)` listos para JSON. También User Profile API de usuarios finales: `obtener_perfil_usuario_messenger(config_fb, psid)` (first_name/last_name/profile_pic — Messenger no expone username/email/teléfono) y `obtener_perfil_usuario_instagram(config_ig, igsid)` (name/username/profile_pic + follower_count y flags follow si la app tiene permiso; sin email/teléfono). Ambas devuelven `{'ok','error','nombre','username','foto','raw'}` con el error crudo de Graph cuando falla; Messenger tiene fallback `GET /{page_id}/conversations?user_id=<psid>` → `participants.name` (para apps sin Advanced Access donde el GET directo al PSID da 100.33). `diagnosticar_token(access_token)` hace GET /me y dice si el token vive y a qué página pertenece. Las consumen `whatsapp/meta_social_webhook_view.py::_enriquecer_perfil_social` y `whatsapp/funcionesWhatsappConversacion.py::consultar_datos_red`. |
| `capi.py` | Sender de Meta Conversions API (CAPI): dispara eventos Lead / Purchase / CompleteRegistration al Pixel/Dataset con `ctwa_clid` cuando existe (cierra el loop ad → conversión). Cada envío queda auditado en `whatsapp.EventoCAPI`. |
| `whatsapp.py` | `MetaWhatsAppService` — sender de WhatsApp Cloud API (texto, media, plantillas). Misma interfaz pública que `whatsapp.services.WhatsAppService` (Baileys) para que el resto del código sea agnóstico al transporte. `sincronizar_plantillas` pide `fields=...,rejected_reason,quality_score` explícito — Graph API no devuelve el motivo de rechazo por defecto (fix 2026-07-13). `titulo_boton_interactivo()` ajusta títulos de botones/filas al límite de Meta (20/24 chars) quitando emojis antes de truncar — el corte ciego dejaba botones incompletos ("Hablar con aseso"). |
| `instagram.py` | `InstagramService` y `MessengerService` — DMs vía Graph (`POST /{page_id}/messages`), y desde 2026-07: perfil (`obtener_perfil`), publicaciones (`listar_publicaciones`), comentarios (`responder_comentario`, `ocultar_comentario`) y private reply (`enviar_dm_desde_comentario`; desde 2026-10-21 también `enviar_dm_boton_desde_comentario`: button template con un botón postback, texto ≤ 640 y título ≤ 20 — lo usa el mensaje de apertura de las reglas de comentarios, ver `.ai/docs/instagram_comentarios.md`). La plantilla de botones es genérica: `_enviar_plantilla_botones` (postback y `web_url`, máx. 3) con `enviar_botones_desde_comentario` (private reply) y `enviar_botones` (DM con ventana abierta). `sigue_a_la_cuenta(session_id, igsid)` lee `is_user_follow_business` (`sigue` True/False/None); Messenger lo overridea a `None` porque las páginas no exponen seguidores. Messenger hereda de Instagram cambiando el resolver de config y, desde 2026-07-14, overridea los endpoints que difieren para páginas FB: `obtener_perfil` (GET `/{page_id}`), `listar_publicaciones` (GET `/{page_id}/posts` normalizado al shape IG), `responder_comentario` (POST `/{comment_id}/comments`) y `ocultar_comentario` (`is_hidden`). `send_text_message` parte textos > 1000 chars en envíos secuenciales (límite de la Graph API para IG/Messenger). Desde 2026-07-15 todo el boilerplate HTTP (try/parse/shape del dict) vive en el helper `InstagramService._graph_request` — los métodos solo mapean campos; `send_media_message` ahora devuelve el shape estándar (`error` en vez del antiguo `body`) y `_ERROR_CONFIG` es atributo de clase (Messenger reporta `config_messenger_no_encontrada` también en envíos, antes heredaba el string de IG). La versión de Graph ya no está hardcodeada: `instagram.py` y `capi.py` importan `GRAPH_API_VERSION` de `meta/urls.py` (`settings.META_API_VERSION`). Comentarios IG con respuestas (fix 2026-07-28): `InstagramService.listar_comentarios_publicacion` pide `replies{...}` además de los campos base y aplana padre + respuestas en una sola lista (`parent_id` heredado del padre) — el edge `/{media_id}/comments` de IG solo trae primer nivel pero el `comments_count` del media cuenta las respuestas, así que el modal mostraba menos de lo que anunciaba la grilla. Equivale al `filter=stream` que Messenger ya usaba. La normalización vive en `_normalizar_comentario_ig()` y los campos en `_CAMPOS_COMENTARIO_IG`. Ojo con los scopes: leer comentarios de una **página de Facebook** exige `pages_read_user_content` (y `pages_manage_engagement` para responder/ocultar); `pages_read_engagement` solo cubre el contenido propio de la página y Graph responde `(#200) Missing Permissions`. Métricas de posts FB (fix 2026-07-20): `_CAMPOS_POSTS_BASE` pide `comments.filter(stream)` (el summary default solo cuenta comentarios de primer nivel, las respuestas no) y `reactions` en vez de `likes` (`likes.summary` solo cuenta el "Me gusta" clásico; ama/encanta/etc. no) — la grilla mostraba 0·1 cuando FB decía 2 likes·3 comentarios. |

## Cómo se enruta un envío

`whatsapp/services.py::get_whatsapp_service(sesion)` decide el sender según
`sesion.proveedor`:

```
baileys   → whatsapp.services.WhatsAppService   (proceso Node local)
meta      → meta.whatsapp.MetaWhatsAppService
instagram → meta.instagram.InstagramService
messenger → meta.instagram.MessengerService
tiktok    → tiktok.servicio.TikTokService  (Business Messaging API — no es Meta;
             vive en la app tiktok/)
```

## Contrato común de canal (2026-07)

Todos los senders heredan de `whatsapp/servicio_canal_base.py::ServicioCanalBase`,
que ES el contrato del dispatcher: `send_text_message` (obligatorio),
`send_media_message` (firma completa con `file_path`/`file_content`/`media_url`/
`conversacion_id`), `send_presence_update`/`quit_presence_update` (no-op default),
y capacidades opcionales con default degradado (`edit_message`, `delete_message`,
`send_template`, `sync_transcribe_audio`, `get_user_image`, `check_session_status`,
`close_session`, `format_phone_number`). Un canal que no soporta una capacidad
devuelve `{'success': False, 'error': <mensaje en español>}` en vez de romper con
AttributeError en el pipeline compartido. Al crear un canal nuevo (ej. `facebook/`):
heredar de `ServicioCanalBase`, implementar `send_text_message` y registrar el
proveedor en `get_whatsapp_service`.

## Convenciones

- Los senders devuelven dicts `{'success': bool, 'error': ..., ...}` — nunca lanzan al caller.
- Config por sesión (`ConfigMeta`, `ConfigInstagram`, `ConfigMessenger`) guarda los tokens
  por cuenta; las credenciales App-level (app_id/app_secret) salen de `meta.credenciales`.
- Módulos legacy (`whatsapp/common_meta.py`, `whatsapp/sesiones_common.py`,
  `whatsapp/services_instagram.py`) re-exportan de aquí — para código nuevo importa
  siempre de `meta.*`.
