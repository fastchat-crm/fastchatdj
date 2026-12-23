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
| `login_instagram.py` | «Conectar con Instagram» (Instagram Login, lote 2): URL de autorización, canje del `code` por el token corto y el de 60 días, perfil (`user_id`), guardado con las reglas de `facebook.login_meta.guardar_cuenta` y suscripción a los webhooks. Ver § Instagram Login directo (lote 2). |
| `view_login_inicio.py`, `view_login_callback.py`, `view_login_resultado.py` | `/instagram/oauth/inicio/`, `/instagram/oauth/callback/` (URL de retorno fija registrada en Meta) y `/instagram/oauth/resultado/`. En `urlpatterns`, fuera de `instagram_urls`, como las de `facebook/oauth/`. |
| `funciones_unificado.py`, `view_unificado_inicio.py`, `view_unificado_callback.py`, `view_unificado_elegir.py`, `view_unificado_resultado.py` | «Conectar con Instagram» con el inicio de sesión unificado (Facebook Login for Business, `config_id`): `/instagram/unificado/oauth/inicio/`, `callback/` (URL de retorno registrada en Meta), `elegir/` y `resultado/`. Ver § Instagram con inicio de sesión unificado. |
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

## Instagram Login directo (lote 2, 2026-12-21)

Conectar una cuenta profesional de Instagram **sin página de Facebook**, con la API de Instagram con Instagram Login de
la misma app de Meta. Credenciales en Conexiones de la plataforma › Instagram (lote 1: `credenciales_de('instagram')` da
`client_id` y `client_secret`). Lógica en `login_instagram.py`; vistas de una función cada una.

1. `/instagram/oauth/inicio/` (botón «Conectar con Instagram» del panel de Instagram en Redes conectadas, también en la
   ventana emergente con `?ventana=<id>`, `whatsapp/ventana_conectar.py`): `GET https://www.instagram.com/oauth/authorize`
   con `client_id`, `redirect_uri` = `<base pública>/instagram/oauth/callback/`, `response_type=code`, los cinco permisos
   `instagram_business_*` (`seguridad.conexiones.PERMISOS_INSTAGRAM_LOGIN`) y un `state` de un solo uso ligado a la
   sesión de Django y al usuario (`cuentas_oauth.iniciar`, clave de sesión `oauth_red_instagram`).
2. `/instagram/oauth/callback/`: `error=access_denied` (u otro) vuelve al tablero con el aviso y consume el `state`;
   si no, valida el `state` (`cuentas_oauth.validar_vuelta`), quita el `#_` final del `code` y lo marca de un solo uso
   (`cuentas_oauth.marcar_code`, solo su huella).
3. Canje: `POST https://api.instagram.com/oauth/access_token` (client_id, client_secret, grant_type=authorization_code,
   redirect_uri, code) → token corto y `permissions` (también acepta la forma vieja `{"data": [...]}`); luego
   `GET https://graph.instagram.com/access_token?grant_type=ig_exchange_token` → token de 60 días (`expires_in`). Si no
   llega el de 60 días no se guarda nada (el corto vence en una hora).
4. Perfil: `GET https://graph.instagram.com/<GRAPH_API_VERSION>/me?fields=user_id,username,account_type,profile_picture_url`.
   El id que se guarda es **`user_id`** (el de la cuenta profesional, igual a `entry.id` de los webhooks), no `id`. Una
   cuenta `PERSONAL` se rechaza con el aviso de cambiarla a profesional.
5. Guardado con `facebook.login_meta.guardar_cuenta(..., con='Instagram')`: mismas reglas que «Conectar
   con Facebook» (session_id `instagram-<ig_user_id>`, cuenta nueva a nombre de quien conecta, una activa solo la
   actualiza su responsable o un supervisor; si no, «Conectada en otro equipo» y no se toca; una dada de baja de otro
   responsable se archiva). `ConfigInstagram`: `via='instagram'`, `page_id=''`, `access_token` (cifrado),
   `token_expira_en`, `permisos` (lista con comas), `ultimo_error=''`, `username`. La misma cuenta conectada antes por
   Facebook y reconectada por su equipo con Instagram Login queda en la misma sesión y pasa a `via='instagram'` sin página
   (y al revés: «Conectar con Facebook» la deja en `via='facebook'` con su página). Desde el lote 3 se encola la
   importación del historial (lee por graph.instagram.com).
6. Suscripción: `POST https://graph.instagram.com/<versión>/me/subscribed_apps?subscribed_fields=messages,
   messaging_postbacks,message_reactions,messaging_seen,comments` (token en el cuerpo). Si falla, la cuenta queda guardada,
   `ultimo_error` guarda el aviso y el resultado lo muestra.
7. Termina en `/instagram/oauth/resultado/` (la pantalla de resultado de `facebook/login_meta.html`, una sola vez).

Visibilidad: por decisión del dueño el botón solo lo ve el **superusuario** y solo con las dos credenciales cargadas
(`login_instagram.disponible_para`, `instagram_login` en el contexto de `/whatsapp/sesiones/`); el inicio lo comprueba
también en el servidor. Permiso: `bandeja.con_guardia` con `/whatsapp/sesiones/instagram/`, como «Conectar con
Facebook». Errores: textos propios en español (`login_instagram.py`) y los de red de `cuentas_oauth.pedir` (hosts fijos
`api.instagram.com` y `graph.instagram.com`, https, tiempo máximo, sin redirecciones); ningún token ni secreto sale a
plantillas, avisos ni registros. Conexiones › Instagram › Estado: «Primera cuenta conectada con Instagram Login» queda
Comprobado cuando hay una `ConfigInstagram` activa con `via='instagram'` (`seguridad/comprobar_pasos._instagram_cuenta`).
Pruebas: `instagram/test_login_instagram.py`.

## Instagram Login directo (lote 3, 2026-12-21): la cuenta funciona

Una cuenta con `ConfigInstagram.via='instagram'` manda y lee mensajes, comentarios y publicaciones, y sus avisos se
aceptan. La vía de Facebook no cambia (`via='facebook'` y Messenger, que no tiene `via`). Pruebas:
`meta/test_instagram_login_servicio.py`.

- **Servicio** (`meta/instagram.py`): `es_login_instagram(config)` elige la vía. `_graph_request` va a
  `https://graph.instagram.com/<versión>` con `Authorization: Bearer <token>` (sin `access_token` en la consulta); por
  Facebook, a graph.facebook.com con `access_token`, como siempre. Los mensajes (texto, multimedia por URL, botones,
  tarjetas y la respuesta privada a un comentario con `recipient.comment_id`) salen de `POST /{ig_user_id}/messages`
  (`_cuenta_mensajes`; por Facebook, `/{page_id}/messages`). Las preguntas de arranque y el menú fijo usan
  `/me/messenger_profile`; si Instagram los rechaza, `menu_bienvenida` muestra su texto propio. Comentarios
  (`/{media}/comments`, `/{comment}/replies`, `hide`), publicar (`/{ig_user_id}/media`, `media_publish`, estado del
  contenedor, `content_publishing_limit`, carrusel, reel e historia por URL pública), perfil, publicaciones, historias,
  `sigue_a_la_cuenta` y `enlace_media` usan las mismas rutas con el otro host. Nada necesita `page_id`.
- **`GET /?ids=...`** es de graph.facebook.com: con Instagram Login `_graph_request` lo resuelve con un pedido por id
  (`_por_id`) y devuelve la misma forma `{id: objeto}`. `fields=insights.metric(...){name,values}` pasa a
  `GET /{id}/insights?metric=...` (las filas con `total_value` se leen como `values`). Un id rechazado con código 100 se
  salta; un fallo de permiso, límite, token o red corta. Así el historial (`whatsapp/historial_publicaciones.py`) y el
  colector de métricas (`whatsapp/colector_metricas.py`) funcionan sin cambios; cuesta una llamada por publicación.
- **Perfiles** (`meta/perfiles.py`): `validar_instagram_desde_graph`, el perfil del cliente
  (`obtener_perfil_usuario_instagram`) y `diagnosticar_token(..., via=)` van a graph.instagram.com con Bearer.
- **Webhook** (`/instagram/webhook/`, `whatsapp/meta_social_webhook_view.py`): la firma `X-Hub-Signature-256` se acepta
  también con el Instagram app secret (`meta.credenciales.get_instagram_app_secret`), solo en esta ruta (Messenger
  sigue con los secretos de la Meta App). Un comentario puede llegar como `entry.field` + `entry.value` o en
  `changes[]`: los dos van a `guardar_comentario_instagram`. La cuenta se resuelve por `entry.id` = `ig_user_id`; los
  ecos se descartan por `ig_user_id` (no depende de la página). El token de verificación del handshake sigue siendo el
  `webhook_verify_token` de cualquier `ConfigInstagram`.
- **Permisos sin `debug_token`**: el token es de la app de Instagram. El diagnóstico (`diagnostico_social`) y «Conexión
  verificada» (`permisos_cuenta`) leen `ConfigInstagram.permisos` (`instagram_business_*`) sin llamar a la red; el
  diagnóstico suma la vigencia del token y `ultimo_error`, y la comprobación real es `obtener_perfil` en
  graph.instagram.com. La pestaña Permisos de Meta (`seguridad/permisos_meta.cuentas_a_probar`) y «Validar uno por uno»
  (`seguridad/validar_permisos_meta._datos_cuenta`) no usan estas cuentas: miden la Meta App.
- **Renovación** (`login_instagram.renovar_tokens`, cron `cron_jobs/renovar_tokens_instagram.py`, una vez al día): las
  cuentas `via='instagram'` activas cuyo token vence en 15 días o menos (y tiene al menos 24 horas) piden
  `GET https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token`; se guarda el token nuevo y su
  vencimiento. Sin respuesta: `ultimo_error` y se reintenta al día siguiente. Rechazado: `ultimo_error` y, con código
  190, la cuenta pasa a «desconectado» (`meta.errores_token.marcar_reconexion`).
- **«Volver a conectar»**: `meta.errores_token.url_reconectar(sesion, usuario)` lleva a `/instagram/oauth/inicio/` a una
  cuenta `via='instagram'` solo si `usuario` puede usar el flujo (`disponible_para`, hoy el superusuario); a los demás,
  al de Facebook. Lo usa la grilla de Publicaciones (`publicaciones_unificadas.al_fallar_meta`). El botón de la tarjeta
  del tablero (`whatsapp/sesiones/_card.html`) queda como plantilla pendiente fuera del árbol.
- **Historial**: «Conectar con Instagram» vuelve a encolar la importación al conectar.
- **No disponible con Instagram Login**: subida resumible (solo URL pública), `/ordered_comments`, el lote `?ids=`
  (se emula), `debug_token`, y las métricas total_*, viewers, link_clicks y reposts (no se piden).

## Instagram con inicio de sesión unificado (2026-12-23)

Conectar una cuenta profesional de Instagram sin página de Facebook con **Facebook Login for Business** y la
configuración «Instagram Login Compatible» de la misma app de Meta (`config_id` 1643169974164325, creada el 23-dic).
Plan: `staging_diseno/propuestas/instagram_inicio_unificado_2026-12-23.md`. Lógica en `funciones_unificado.py`; vistas de
una función cada una (`view_unificado_inicio.py`, `view_unificado_callback.py`, `view_unificado_elegir.py` con el patrón
`if action`, `view_unificado_resultado.py`); plantilla `templates/instagram/unificado.html` (reusa
`/static/css/facebook/login_meta.css` y `facebook/_login_meta_situacion.html`). Las rutas van en `urlpatterns`, fuera de
`instagram_urls`, como las de Instagram Login y `facebook/oauth/`: no son pantallas del menú y el permiso es el de
`/whatsapp/sesiones/instagram/` (`bandeja.con_guardia`).

1. **Inicio** `/instagram/unificado/oauth/inicio/` (botón «Conectar con Instagram» del panel de Instagram en Redes
   conectadas, también en ventana emergente con `?ventana=<id>`): `https://www.facebook.com/<versión>/dialog/oauth` con
   `client_id` (App ID de Meta › Credenciales), `config_id` (Conexiones › Instagram), `redirect_uri` =
   `<base pública>/instagram/unificado/oauth/callback/` (siempre explícita: la «URL de inicio de sesión» de Meta elige
   otra), `response_type=code`, `display=popup`, `prompt=login` y un `state` de un solo uso en la sesión de Django,
   ligado al usuario y con 10 minutos de vigencia (`cuentas_oauth.iniciar`, clave `oauth_red_instagram_unificado`).
   Visibilidad (`disponible_para`): con el Config ID y el App ID y el App Secret de Meta cargados, el superusuario
   siempre; los demás cuando ya hay una cuenta lista conectada así. Sin eso el inicio responde con el aviso.
2. **Vuelta** `/instagram/unificado/oauth/callback/`: `error=...` (cancelar) consume el `state` y vuelve al tablero sin
   guardar nada. Si no, `recibir`: valida el `state` (`cuentas_oauth.validar_vuelta`), rechaza un `code` ya usado
   (`marcar_code`, solo su huella), canjea en el servidor (`GET graph.facebook.com/<versión>/oauth/access_token` con
   App ID, App Secret, la misma `redirect_uri` y el `code`), lee `GET /me?fields=client_business_id` (si falta, sigue) y
   `GET /me/assigned_instagram_accounts?fields=id,username` con todas sus páginas (`facebook.login_meta._listar`). Sin
   cuentas: aviso «Meta no nos mostró ninguna cuenta…». Con una, la conecta; con varias, las deja 10 minutos en
   `estado_compartido` con el token cifrado (`guardar_pendiente`) y va a «Elige qué cuentas conectar».
3. **Elegir** `/instagram/unificado/oauth/elegir/`: GET lista las cuentas con su situación (nueva, tuya, de otro equipo,
   que no se puede marcar) y «Esto es lo que pasará». POST `action=conectar` conecta las marcadas que están en la lista
   (ninguna: el aviso y siguen esperando); `action=cancelar` borra lo que esperaba sin guardar nada. Ambas con `log()`.
4. **Cada cuenta** (`conectar_cuenta`): una de otro equipo no se toca ni se suscribe. Si no, se suscribe con
   `POST graph.facebook.com/<versión>/{ig_user_id}/subscribed_apps` (`subscribed_fields` = messages,
   messaging_postbacks, message_reactions, messaging_seen, comments, mentions; token en el cuerpo) y se guarda con
   `facebook.login_meta.guardar_cuenta` (session_id `instagram-<ig_user_id>`, mismas reglas de equipo):
   `ConfigInstagram.via='unificado'`, `client_business_id`, `access_token` cifrado, `token_expira_en` si Meta da
   `expires_in`, `permisos=''`, `ultimo_error`. `page_id` no se toca (una cuenta que estuvo por página lo conserva).
   **Solo queda lista** (`SesionWhatsApp.estado='conectado'`) si Meta confirmó la suscripción; si no, queda
   `pendiente`, sin encolar el historial, con el aviso en `ultimo_error` y «Reintentar» en el resultado (vuelve al
   inicio). Con alguna cuenta lista corre los «Comprobar» de Conexiones › Instagram (`confirmar_pestana`): la pestaña
   queda «Lista» sola.
5. **Resultado** `/instagram/unificado/oauth/resultado/`: una sola vez, «Listo», «Falta un paso» (alguna sin avisos) o
   «No se conectó nada».
6. **Uso de la cuenta** (`meta/instagram.py`, `es_unificado`): host graph.facebook.com con `access_token`, como la vía
   de Facebook, pero los mensajes, la respuesta privada y la bienvenida van al `ig_user_id`
   (`/{ig_user_id}/messages`, `/{ig_user_id}/messenger_profile`); publicar y comentarios ya usaban el `ig_user_id` o el
   id del objeto. Nunca `/me` para estas cuentas.
7. **Baja**: «Eliminar cuenta» (`view_cuentas.py`, acción `delete`) pide `DELETE /{ig_user_id}/subscribed_apps`
   (`desuscribir`); si Meta no confirma, se registra con `log()` y la baja sigue.
8. **Avisos**: el webhook de Instagram de siempre (`/instagram/webhook/`, `whatsapp/meta_social_webhook_view.py`).
   Valida `X-Hub-Signature-256` con los App Secret de Meta (y el Instagram app secret de Instagram Login) y resuelve la
   cuenta por `entry.id` = `ig_user_id` (o `page_id`). Un mensaje o postback con el mismo `mid` que ya llegó para la
   misma cuenta se descarta (`_evento_repetido`, huella de una hora en `estado_compartido`): cubre la cuenta que
   recibe el mismo evento por su suscripción y por la de su página. `process_incoming_message` sigue deduplicando por
   `mensaje_id_externo` aguas abajo.
9. **Errores al cliente** (`explicar_error`, textos propios, nunca el mensaje de Meta): cancelación, cuenta que no
   aparece, (#10) cuenta no profesional, (#10)/(#200) falta un permiso, (#200) mensajes desactivados en la app de
   Instagram, token inválido (190: «Reconectar»; `meta.errores_token.url_reconectar` lleva a
   `/instagram/unificado/oauth/inicio/` si el usuario puede usarlo, y la tarjeta del tablero también), suscripción
   fallida («Reintentar»).

Ningún token ni secreto sale a plantillas, respuestas, avisos ni registros. Instagram Login (lotes 1-3) y «Con página
de Facebook» siguen igual; las cuentas ya conectadas no se migran. Modelo: `ConfigInstagram.client_business_id` y la vía
`unificado` en `VIAS_INSTAGRAM` (migración de `whatsapp` que genera el dueño). Pruebas: `instagram/test_login_unificado.py`
y `seguridad/test_conexiones_instagram.py`.

Por confirmar con la primera cuenta real: qué token acepta `subscribed_apps` (se usa el del cliente) y qué secreto firma
los avisos (se espera el App Secret de Meta; el de Instagram Login se sigue aceptando).
