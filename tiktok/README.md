# App `tiktok/` — capa de control del canal TikTok

> App Django **sin modelos propios**, espejo de `instagram/`. Datos en `whatsapp/`
> (`SesionWhatsApp` con `proveedor='tiktok'`, `ConfigTikTok`, `ConversacionWhatsApp`,
> `ComentarioSocial` con `canal='tiktok'`).
>
> **Estado del canal:** la Business Messaging API de TikTok está en beta y requiere
> aprobación (ver `.ai/docs/tiktok_integracion.md`). Las cuentas se conectan con clics por OAuth (Login Kit,
> `.ai/docs/tiktok_oauth.md`); el pre-registro manual de cuentas Business se quitó el 2026-12-06 (un solo
> "Conectar"). El webhook `/tiktok/webhook/` y el `TikTokService` de envío se implementan al llegar la aprobación.

## Archivos

| Archivo | Para qué es |
|---|---|
| `apps.py` | Registro de la app (`TiktokConfig`). |
| `urls.py` | Tupla `tiktok_urls` + `urlpatterns` (incluye la ruta pública `webhook/`). Montada en `/tiktok/` desde `fastchatdj/urls.py`. |
| `webhook_view.py` | Receiver del webhook TikTok Business Messaging → `/tiktok/webhook/` (`csrf_exempt`). GET responde `challenge` validando el verify token de `ConfigTikTok`; POST valida HMAC-SHA256 contra `client_secret` (fail-closed sólo si hay secreto configurado), resuelve la config por `business_id`/`open_id`, traduce el evento y llama `whatsapp.procesar_mensaje.process_incoming_message`. Registra cada evento en `EventoMetaRecibido` (prefijo `tiktok:`) vía los helpers compartidos `crear_evento_log`/`guardar_evento_log` de `whatsapp/meta_social_webhook_view.py`. La vista se excluye del `ATOMIC_REQUESTS` global (`transaction.non_atomic_requests`) y procesa cada evento en su propio `transaction.atomic()`: un error de BD revierte solo ese evento sin dejar la transacción de PostgreSQL abortada ("current transaction is aborted") ni romper la respuesta 200. |
| `view_monitoreo.py` | `/tiktok/monitoreo/` → `whatsapp.view_monitoreo_social.monitoreo_webhook_canal(request, 'tiktok')`: auditoría de eventos webhook (`EventoMetaRecibido` prefijo `tiktok:`), stats, filtros y detalle de payload — clave para verificar el sandbox durante la beta. |
| `view_cuentas.py` | `/tiktok/sesiones/` (renombrada desde `cuentas/` 2026-07) — cuentas Business antiguas pre-registradas a mano (sin `config_oauth`): diagnóstico, activar/suspender y eliminar (soft). Un solo botón, "Conectar TikTok", hacia `/tiktok/oauth/inicio/` (`cuentas_oauth.estado_conexion`: "Falta configurar" al administrador sin credenciales; nada a quien no tiene el permiso). Desde el 2026-12-06 no tiene la ventana "Enlazar una cuenta nueva" ni el formulario de pre-registro (tokens, Business ID, client secret): las acciones `add` y `change` y `funciones_cuentas.py` se quitaron. UI en cards estilo tablero de sesiones WhatsApp (reusa `conex-*` de `/static/stylenew/sesiones.css`). **Desde el 2026-12-09 («Conexión y guía únicas»)** esta vista vive en `/whatsapp/sesiones/tiktok/` (ruta en `whatsapp/urls.py`, fuera del diccionario) y el permiso lo da el módulo único `/whatsapp/sesiones/` («Conexión de redes sociales») por prefijo; `/tiktok/sesiones/` solo redirige (`whatsapp/rutas_viejas.py`) y su módulo se desactiva con `scripts/quitar_modulos_por_red.py`. |
| (borrado) `view_conversaciones.py`, `view_comentarios.py` | Desde el 2026-12-08 (lote integrar_permisos_red) `/tiktok/conversaciones*/` y `/tiktok/comentarios/` son `whatsapp.bandeja.a_la_bandeja_unica`: solo redirigen (302) a `/conversaciones/tiktok/<estado>/` y `/comentarios/tiktok/`. Desde el 2026-12-09 esas URLs y `publicaciones/` van en `redirecciones_viejas` de `urls.py`, fuera de `tiktok_urls`, para que el detector de Módulos del sistema no las ofrezca como nuevas. |
| `view_contactos.py` | `/tiktok/contactos/` — wrapper de `whatsapp.view_contacto.contactoView(canal_fijo='tiktok')`: módulo de contactos acotado a sesiones TikTok (sin alta manual/importación; los contactos nacen del webhook). |
| `servicio.py` | `TikTokService(ServicioCanalBase)` — sender de DMs (Business Messaging v1.3, header `Access-Token`). Enchufado en `get_whatsapp_service()` para `proveedor='tiktok'`. Parte textos > 1000 chars en envíos secuenciales. Endpoints por validar contra sandbox al aprobar la app. |
| `oauth.py`, `api_contenido.py`, `views_oauth.py` | Conexión por OAuth (Login Kit v2) y cliente de Display y Content Posting API: `/tiktok/conectar/`, `/tiktok/oauth/inicio/` y `/tiktok/oauth/callback/`. `api_contenido.ClienteTikTok`: `creator_info` completo, Direct Post con la privacidad y las opciones que elige la persona (sin valor por defecto), subida por trozos desde un archivo y estado con el id público. Lo usa el Planificador (tipo Video) y `ServicioTikTokOAuth.listar_publicaciones` (Publicaciones › TikTok › Videos). Ver `.ai/docs/tiktok_oauth.md`. |
| `view_publicaciones.py` | `/tiktok/publicaciones/`: URL de antes, solo redirige (302) a `/publicaciones/tiktok/`. Desde el 2026-12-08 el permiso de TikTok en Publicaciones (regla B1) es la llave `/publicaciones/tiktok/` (`scripts/integrar_permisos_red.py`; `scripts/agregar_permiso_publicaciones_tiktok.py` la da a los roles que ven Instagram o Facebook). |
| `templates/tiktok/...` | `cuentas/listado.html`, `conversaciones/listado.html`. CSS en `static/css/tiktok/`. |

El webhook entrante vive ahora en esta app: `tiktok/webhook_view.py` →
**`/tiktok/webhook/`** (canónica). `whatsapp/tiktok_webhook_view.py` quedó como shim
que re-exporta la vista y mantiene el alias legacy `/whatsapp/tiktok_webhook/` para no
romper dashboards ya configurados. `CANALES_ORIGEN` y `atendida_por_tiktok` ya soportan
el canal.

> **Al configurar el webhook en el panel de TikTok usa la URL canónica
> `/tiktok/webhook/`.** La antigua `/whatsapp/tiktok_webhook/` sigue respondiendo pero
> está deprecada.

## Comprobar conectividad

Acción POST `diagnostico` en `view_cuentas` → `whatsapp.diagnostico_social.diagnosticar_conexion(sesion)` (módulo compartido). Como la API está en beta y no hay prueba de perfil en vivo, valida credenciales, vigencia del token (`token_expira_en`), identificador, el último `error_mensaje` registrado y el webhook (verificado + `client_secret`). El menú de acciones es un **offcanvas lateral** (propio de la app) que clona el `[data-kebab-menu]` de la card, con acciones por delegación. Secciones al estilo del tablero WhatsApp: "Comprobar conectividad" (modal con pasos, escapados anti-XSS), "Ver trazabilidad (errores)" → `/tiktok/monitoreo/`, "Analytics de esta sesión" → `/whatsapp/analytics/?sesion=<id>`.

## Pendiente al aprobar la API

1. Validar shape real del payload del webhook y del endpoint de envío contra el sandbox.
2. Flujo OAuth de conexión (reemplaza la carga manual de tokens en sesiones) + refresh de tokens (cron).
3. Comentarios: cron `comment/list` → `ComentarioSocial(canal='tiktok')` + responder vía API.
4. `/tiktok/publicaciones/` espejo de `instagram/view_posts.py` (grilla de videos + modal de comentarios tipo post) — requiere la Display/Comments API aprobada; el patrón ya está construido en Instagram.

## Hardening 2026-07-16 (ultrareview)

- **Webhook fail-closed:** `webhook_view._procesar_post` rechaza (401) cuando la firma es verificable e inválida **o** cuando no hay `client_secret` y `META_WEBHOOK_FAIL_CLOSED` (default `True`) — antes procesaba sin firma. El handshake GET ahora exige `verify_token`. El `client_secret` lo capturaba el formulario de pre-registro, quitado el 2026-12-06: al aprobarse Business Messaging, su alta irá en la ventana única "Conectar una red" del tablero.
- **Resolución con status:** `_resolver_config` filtra `sesion__status=True`; sesiones eliminadas ya no procesan mensajes. `delete` apaga `activo`.
- **Robustez:** `tipo_evento` truncado a 50, parseo seguro de `timestamp`, y `try` por-evento (un evento malo no aborta el lote).
- **Reconexión / re-registro:** el alta reactiva la sesión soft-borrada en vez de bloquear por `session_id` único.
- **Monitoreo con scoping:** `/tiktok/monitoreo/` acota los eventos por pertenencia (business_id/open_id del payload vs. sesiones visibles).

## Pre-registro manual (quitado el 2026-12-06)

Pedido del dueño ("tenemos diferentes conectar, cuando debíamos tener una sola"): `/tiktok/sesiones/` ya no registra
cuentas a mano. Se conecta con "Conectar TikTok" (OAuth, también con las credenciales de sandbox: solo las cuentas
"Target users" de la app pueden autorizar). Las cuentas pre-registradas antes siguen listadas con su diagnóstico
(`whatsapp/diagnostico_social.py` → `_diag_tiktok`), pausa y baja. Business Messaging (beta) sigue apagado: su alta
manual (Business ID, tokens, `client_secret` para la firma del webhook) no funciona sin la aprobación de TikTok y no
se ofrece en ninguna pantalla.

## Seguridad: reconexión de cuentas de otro usuario (2026-11-26)

(Histórico: `funciones_cuentas.py` se quitó con el pre-registro el 2026-12-06; la regla sigue en `cuentas_oauth.guardar_cuenta`.) `funciones_cuentas.guardar_cuenta` solo reactivaba una sesión borrada (soft-delete) con el mismo id externo si era del mismo usuario o quien reconecta es superusuario; si no, responde "Esta cuenta estuvo conectada antes por otro usuario. Pide al administrador de la plataforma que la libere." y lo registra con `log()`. Evita que los contactos y conversaciones del dueño anterior pasen a otro tenant (`docs/SEGURIDAD.md` §2.14).
