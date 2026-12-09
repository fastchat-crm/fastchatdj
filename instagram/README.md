# App `instagram/` — capa de control del canal Instagram

> App Django **sin modelos propios**: es la capa de control/UI del canal. Los datos viven en
> `whatsapp/` (`SesionWhatsApp` con `proveedor='instagram'`, `ConfigInstagram`,
> `ConversacionWhatsApp`, `ComentarioSocial`) y las llamadas a Graph API en `meta/instagram.py`.
> Así se reusa el motor completo: webhook → `process_incoming_message` → IA → asignación →
> WebSockets → pipeline.

## Archivos

| Archivo | Para qué es |
|---|---|
| `apps.py` | Registro de la app (`InstagramConfig`). |
| `urls.py` | Tupla `instagram_urls` (formato del sistema para `urls_sistema`/módulos) + `urlpatterns` (incluye la ruta pública `webhook/`). Montada en `/instagram/` desde `fastchatdj/urls.py`. |
| `webhook_view.py` | Receiver del webhook Instagram DM → `/instagram/webhook/` (`csrf_exempt`). Módulo delgado: re-exporta `instagram_webhook` de `whatsapp/meta_social_webhook_view.py` (impl compartida con Messenger, pegada al pipeline de mensajería). |
| `view_cuentas.py` | `/instagram/sesiones/` (renombrada desde `cuentas/` 2026-07) — conectar/editar/probar/suspender/eliminar sesiones. Acción `autodetectar`: con solo el Access Token extrae page_id / ig_user_id / @username. Al guardar prueba conexión y genera el webhook verify token. UI en cards estilo tablero de sesiones WhatsApp (reusa `conex-*` de `/static/stylenew/sesiones.css`). Desde el 2026-12-06 (un solo "Conectar") el cliente ve un único botón, "Conectar con Facebook" (login de Meta); la ventana con token (sin la lista de redes que tenía), "Modificar" y las acciones `autodetectar`, `add` y `change` son solo del administrador de la plataforma (`es_administrador_plataforma`). **Desde el 2026-12-09 («Conexión y guía únicas»)** esta vista vive en `/whatsapp/sesiones/instagram/` (ruta en `whatsapp/urls.py`, fuera del diccionario) y el permiso lo da el módulo único `/whatsapp/sesiones/` («Conexión de redes sociales») por prefijo; `/instagram/sesiones/` solo redirige (`whatsapp/rutas_viejas.py`) y su módulo se desactiva con `scripts/quitar_modulos_por_red.py`. |
| `funciones_cuentas.py` | Helpers de `view_cuentas`: `autodetectar_desde_token` (Graph `/me/accounts` y `/me`), `guardar_cuenta` (crea `SesionWhatsApp` + `ConfigInstagram`, `session_id='instagram-<ig_user_id>'`), `probar_conexion` (actualiza `estado`). |
| (borrado) `view_conversaciones.py`, `view_comentarios.py` | Desde el 2026-12-08 (lote integrar_permisos_red) `/instagram/conversaciones*/` y `/instagram/comentarios/` son `whatsapp.bandeja.a_la_bandeja_unica`: solo redirigen (302) a `/conversaciones/instagram/<estado>/` y `/comentarios/instagram/`. Desde el 2026-12-09 esas URLs, `reglas-comentarios/` y `publicaciones/` van en `redirecciones_viejas` de `urls.py`, fuera de `instagram_urls`, para que el detector de Módulos del sistema no las ofrezca como nuevas. |
| `view_contactos.py` | `/instagram/contactos/` — wrapper de `whatsapp.view_contacto.contactoView(canal_fijo='instagram')`: módulo de contactos acotado a sesiones Instagram (sin alta manual/importación; los contactos nacen del webhook). |
| `view_posts.py` | `/instagram/publicaciones/` — desde el 2026-12-08 solo redirige (302) a `/publicaciones/instagram/` con `?cuenta=` si es un número; el permiso es la llave `/publicaciones/instagram/` y `view_reglas.py` (`/instagram/reglas-comentarios/`) solo redirige a `/respuestas-automaticas/?red=instagram` (`.ai/docs/conversaciones.md` § Llaves de red integradas). Antes era la grilla en vivo de posts (`InstagramService.listar_publicaciones`) con likes/comentarios de IG + conteo de comentarios del CRM por `media_id`. Administración tipo post (2026-07): botón "Comentarios" abre modal con los `ComentarioSocial` del post (GET `action=comentarios_post&media_id=`, partial `_comentarios_post.html`) y permite responder/ocultar/mostrar/DM inline — el POST delega en `whatsapp.view_comentarios._procesar_accion`. 2026-07-16: el modal sincroniza en vivo los comentarios del post a `ComentarioSocial` antes de listar; botón "Nueva publicación" (imagen URL pública obligatoria + caption, flujo container→media_publish vía `InstagramService.publicar_post`). |
| `view_centro.py` | `/instagram/centro/` — wrapper de `whatsapp.view_centro._render_centro(canal='instagram')`: guía instructiva de los módulos del canal. **Desde el 2026-12-09** vive en `/whatsapp/centro/instagram/` (pestaña de la «Guía de redes», permiso del módulo único `/whatsapp/centro/`); `/instagram/centro/` solo redirige. |
| `view_monitoreo.py` | `/instagram/monitoreo/` — wrapper de `whatsapp.view_monitoreo_social.monitoreo_webhook_canal(canal='instagram')`: auditoría de eventos webhook (`EventoMetaRecibido` con prefijo `instagram:`), stats, filtros por error/firma/pendiente y detalle de payload. |
| `templates/instagram/...` | `cuentas/listado.html`, `conversaciones/listado.html`. La grilla `publicaciones/listado.html` y `_comentarios_post.html` (con `static/css/instagram/publicaciones_listado.css` y `whatsapp/view_publicaciones_social.py`) se borraron el 2026-12-08: todo está en `/publicaciones/instagram/`; publicar, en el Planificador. |

## Convenciones

- Vistas basadas en funciones; helpers en `funciones_<tema>.py`.
- Visibilidad: dueño de la sesión o superuser (cuentas); `sesiones_vista_completa` (conversaciones/posts).
- El webhook del canal vive en `instagram/webhook_view.py` → **`/instagram/webhook/`** (canónica; usa esta al configurar el panel de Meta). La implementación es compartida con Messenger en `whatsapp/meta_social_webhook_view.py`. Alias legacy deprecado: `/whatsapp/instagram_webhook/`.
- Guía de tokens para clientes: Documentación in-app, slug `conectar-instagram-tiktok`.
- **Comprobar conectividad**: acción POST `diagnostico` en `view_cuentas` → `whatsapp.diagnostico_social.diagnosticar_conexion(sesion)` (módulo compartido). Devuelve pasos con causa+solución (token, IG User ID, respuesta de Graph mapeada a causa legible, webhook verificado) y sincroniza `SesionWhatsApp.estado`. El menú de acciones es un **offcanvas lateral** (propio de la app, no comparte `_card.html`) que clona el `[data-kebab-menu]` de la card; las acciones usan delegación de eventos para funcionar dentro del offcanvas. Incluye, en secciones al estilo del tablero WhatsApp: "Comprobar conectividad" (modal con pasos, valores escapados anti-XSS), "Ver trazabilidad (errores)" → `/instagram/monitoreo/`, y "Analytics de esta sesión" → `/whatsapp/analytics/?sesion=<id>` (analytics es multicanal). Las opciones exclusivas de WhatsApp Cloud (plantillas, campañas, revalidar número) NO aplican a este canal.

## Hardening 2026-07-16 (ultrareview)

- **Webhook por-entry (cross-tenant):** el receiver compartido (`whatsapp/meta_social_webhook_view.py`) resuelve la config **por `entry`** con `sesion__status=True`; los DMs de una cuenta ya no caen en la sesión de otra empresa en un batch multi-cuenta.
- **Unicidad de `ig_user_id`:** `funciones_cuentas.guardar_cuenta` rechaza un `ig_user_id` ya usado por otra sesión activa (alta y edición) y sincroniza `session_id` — cierra el desvío de webhooks por config duplicada.
- **Reconexión tras eliminar:** el alta reactiva la sesión soft-borrada; `delete` apaga `activo`; el webhook ya no atiende sesiones eliminadas.
- **Editar sin re-pegar token:** Access Token obligatorio solo al conectar; en edición se conserva el actual si se deja vacío.
- **Monitoreo con scoping:** `/instagram/monitoreo/` acota por pertenencia (id del payload vs. sesiones visibles).
- **XSS en comentarios de posts:** el caption del modal usa `textContent` en vez de `innerHTML` (`publicaciones/listado.html`).
- **Reglas comentario→DM:** `view_reglas_comentarios` valida `sesion__usuario` en change/delete/toggle (antes IDOR).
- **Race de comentarios:** `funciones_comentarios._persistir_comentario` usa `get_or_create` atómico sobre `comment_id`.

## Conectar una cuenta — escollos conocidos

Guía completa para el usuario final: **Documentación → Instagram, Facebook y TikTok**
(`/seguridad/documentacion/?pagina=conectar-instagram-tiktok`,
template `templates/docs/conexion_instagram_tiktok.html`). Lo que hay que saber al tocar este código:

- **La suscripción del objeto `instagram` es aparte y es obligatoria.** Hasta el 2026-07-28 el canal
  recibió **cero** eventos porque `GET /{app_id}/subscriptions` no listaba el objeto `instagram` (solo
  `page`, `user`, `whatsapp_business_account`). Se crea por API con `POST /{app_id}/subscriptions`
  (`object=instagram`, `fields=comments,messages,messaging_postbacks`, callback `…/instagram/webhook/`,
  `verify_token` = `ConfigInstagram.webhook_verify_token`) — **no hace falta el panel**. Meta hace el
  handshake al instante y sella `webhook_verificado_en`.
- **`POST /{ig_user_id}/subscribed_apps` no existe** en la versión actual de Graph. Los eventos de IG
  viajan por la suscripción de la página vinculada.
- **Un permiso activado no aplica al token ya emitido.** El Page Access Token congela los scopes del
  momento de autorizar; hay que regenerarlo y reconectar la cuenta. Es la causa más común de
  "activé el permiso y sigue sin andar" (ver `COMO_ACTIVAR_PERMISOS` en `whatsapp/diagnostico_social.py`).
- **Antes de culpar al webhook**, confirmar con `GET /{app_id}/subscriptions` y
  `GET /{page_id}/subscribed_apps`. Un 401/500 en los logs no implica que Meta haya dado de baja nada;
  el silencio suele ser falta de actividad real en la cuenta.
- El botón **Diagnóstico** de cada sesión (`whatsapp/diagnostico_social.py` → `_diag_meta`) inspecciona
  los scopes reales del token con `debug_token` y devuelve una línea por capacidad. Distingue
  "Conexión correcta" de "Conecta, pero hay N función(es) bloqueada(s)" — este último es el estado que
  antes pasaba desapercibido.

## Tour guiado (2026-10-21)

`cuentas/listado.html` tiene el botón "Ver tour" (tour `cuentas_instagram`) y, dentro del modal de
conexión, "Guíame paso a paso" (tour `conectar_instagram`): token → detectar → guardar → Diagnóstico.
Ambos se abren solos la primera vez. Motor y definiciones en `static/js/whatsapp/tour_guiado.js`;
detalle en `.ai/docs/instagram_comentarios.md` § "Tour guiado".

## Seguridad: reconexión de cuentas de otro usuario (2026-11-26)

`funciones_cuentas.guardar_cuenta` solo reactiva una sesión borrada (soft-delete) con el mismo id externo si era del mismo usuario o quien reconecta es superusuario; si no, responde "Esta cuenta estuvo conectada antes por otro usuario. Pide al administrador de la plataforma que la libere." y lo registra con `log()`. Evita que los contactos y conversaciones del dueño anterior pasen a otro tenant (`docs/SEGURIDAD.md` §2.14).

## Token vencido: aviso claro y "Volver a conectar" (2026-12-02)

`templates/instagram/publicaciones/listado.html` ya no pinta el error crudo de Graph: muestra la frase de
`meta/errores_token.py` con "(código 190/464)" y, si Meta respondió 190, el botón azul "Volver a conectar"; la cuenta
queda en `desconectado` y el selector lo dice. `templates/instagram/cuentas/listado.html` muestra "Volver a conectar" en el
estado y el botón en la tarjeta de las cuentas de Instagram en `desconectado`. Detalle y decisión sobre el estado en
`.ai/docs/instagram_comentarios.md` § Errores de token de Meta.
Desde v2, cuando Graph vuelve a aceptar el mismo token (459 o 464 resueltos en facebook.com), la grilla o el modal de
comentarios devuelven la cuenta a `conectado` (`errores_token.reactivar_si_responde`), y con la cuenta activa y en
`desconectado` el interruptor de la tarjeta dice "Activa, sin conexión".
