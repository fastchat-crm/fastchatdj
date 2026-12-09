# Redes y lo que permite cada una

Fecha: 2026-11-27. Pedido del dueño: en todas las ventanas de conexión aparecen las mismas redes, en el
mismo orden y con los mismos nombres: **WhatsApp API oficial, WhatsApp QR (Baileys), Facebook,
Instagram, TikTok, LinkedIn y YouTube**. WhatsApp solo es conversaciones; Facebook, Instagram, TikTok
y LinkedIn tienen las conversaciones, publicaciones, reels e historias que cada una permita; YouTube
son videos.

- **Fuente única en el código**: `seguridad/redes.py` (`REDES`, `CAPACIDADES`). Si esta matriz cambia, se cambia ahí y aquí, en el mismo parche (§4).
- **Fuentes**: lo verificado en `.ai/docs/publicacion_redes.md`, `instagram_comentarios.md`, `tiktok_integracion.md`, `estudio_youtube_automatizacion.md`,
  `conexiones_plataforma.md`, `meta/README.md` y las guías de `templates/seguridad/conexiones/`, más la documentación oficial de cada red (enlaces en §5). Lo
  que no se pudo comprobar en la documentación oficial dice **por confirmar**.
- **Leyenda**: **Sí** = la API oficial lo permite y MensajerIA ya lo hace. **API** = la API lo permite, MensajerIA todavía no. **No** = la API oficial no lo ofrece. En
  pantalla: Sí lleva visto y API lleva reloj ("Próximamente").

## 1. Resumen

| Red | Conversaciones | Publicaciones | Reels | Historias | Videos | Estado en MensajerIA |
|---|---|---|---|---|---|---|
| WhatsApp API oficial | Sí | No | No | No | No | Disponible |
| WhatsApp QR (Baileys) | Sí (no oficial) | No | No | No | No | Disponible, con riesgo de bloqueo |
| Facebook (Página + Messenger) | Sí | Sí (texto, enlace, foto) | API | API | API (no se muestra aparte) | Disponible |
| Instagram (profesional) | Sí | Sí (una imagen) | API | API | Dentro de Reels | Disponible |
| TikTok (empresa) | API (beta) | Sí (foto y carrusel desde el Planificador) | No | No | Sí (video desde el Planificador; lista sus videos en Publicaciones) | Disponible |
| LinkedIn (página) | No | API | No | No | API | Según credenciales (§3) |
| YouTube (canal) | No | Piloto cerrado | No | No | API (incluye Shorts) | Según credenciales (§3) |

"Comentarios" no es una columna: va con las conversaciones (bandeja de comentarios) y con las publicaciones. Hoy MensajerIA atiende comentarios de Facebook e Instagram, y
TikTok queda preparado.

## 2. Red por red

### 2.1 WhatsApp API oficial (Cloud API de Meta)
- **API hoy**: conversaciones uno a uno, plantillas aprobadas (marketing, utilidad, autenticación),
  multimedia y botones; desde el 6-oct-2025 también grupos (Groups API). No hay API para publicar
  Estados ni Canales: no figuran en la referencia ni en el registro de cambios.
- **Exige**: app de Meta con acceso avanzado y verificación del negocio; para el alta de un clic,
  ser Tech Provider con Embedded Signup v4; plantillas aprobadas; límites por portafolio (250 al inicio,
  luego 2.000, 10.000, 100.000 e ilimitado). Desde el **13-abr-2027** las cuentas nuevas ya no envían
  marketing por Cloud API y desde el **13-oct-2027** ninguna: pasa a Marketing Messages API.
- **MensajerIA hace**: alta por Embedded Signup o manual, bandeja, campañas, plantillas, secuencias,
  diagnóstico y registro de webhooks.
- **Falta**: token de usuario de sistema con renovación, alinear los topes al modelo por portafolio
  y migrar las campañas de marketing a Marketing Messages API antes de abril de 2027.

### 2.2 WhatsApp QR (Baileys)
- **API hoy**: ninguna oficial. Baileys usa el protocolo de WhatsApp Web con una librería no oficial.
- **Exige**: nada de Meta. Corre en el servicio Node `fastchatnj` del servidor (puerto 3000; salud en
  `GET /health`). WhatsApp puede suspender el número: no sirve para envíos masivos.
- **MensajerIA hace**: vincular por QR, conversaciones (también grupos), límites anti-bloqueo y
  capacidades leídas del propio servicio (`whatsapp/capacidades.py`). La pestaña "WhatsApp QR (Baileys)"
  de `/seguridad/conexiones/` muestra si el servicio responde.
- **Falta**: nada nuevo. Publicar estados con esta vía no se ofrece: no es oficial y sube el riesgo.

### 2.3 Facebook (Páginas y Messenger)
- **API hoy**: Messenger Platform (mensajes y respuesta privada a un comentario, 1 mensaje en 7 días),
  comentarios del feed, publicar texto, enlace, foto, varias fotos y video, **Reels** por
  `/{page-id}/video_reels` (9:16, de 3 a 90 s, tope de 30 por 24 h) e **historias** por
  `photo_stories` y `video_stories` (video de hasta 60 s).
  Programación nativa con `scheduled_publish_time`.
- **Exige**: permisos `pages_messaging`, `pages_manage_posts`, `pages_read_engagement`,
  `pages_show_list` y `pages_manage_metadata`; App Review con acceso avanzado y verificación del
  negocio (la revisión tarda cerca de una semana; la verificación no tiene plazo oficial).
- **MensajerIA hace**: Messenger, comentarios con reglas comentario → mensaje, publicaciones de
  texto, enlace y foto, métricas de la grilla.
- **Falta**: Reels, historias, video, varias fotos, programación y el inicio de sesión de Meta para
  clientes (hoy se pega un token de página).

### 2.4 Instagram (cuentas profesionales)
- **API hoy**: mensajes directos (Instagram Messaging: la persona escribe primero; ventana de 24 h,
  7 días con agente humano; respuesta privada a comentarios en 7 días),
  comentarios, publicar imagen, carrusel de hasta 10, **Reels** (`media_type=REELS`) e **historias**
  (`media_type=STORIES`, sin stickers). Tope de 100 publicaciones por API en 24 h (la referencia aún
  dice 50: consultar `content_publishing_limit`). Sin programación nativa: el programador es propio.
- **Exige**: cuenta profesional; inicio de sesión de Instagram (`instagram_business_*`) o de Facebook
  (`instagram_*` y una página vinculada); App Review, acceso avanzado, verificación del negocio y
  verificación de acceso de Tech Provider (cerca de 5 días).
- **MensajerIA hace**: mensajes, comentarios con reglas, publicar una imagen, grilla de publicaciones.
- **Falta**: carrusel, Reels, historias, programador con control del tope y el inicio de sesión
  (hoy se pega un token).

### 2.5 TikTok (cuentas de empresa)
- **API hoy**: Business Messaging API para mensajes directos (beta abierta desde el 16-may-2025 en
  APAC, LATAM, METAP y Norteamérica, con la revisión "Data security & privacy"; no admite cuentas
  registradas en el EEE, Suiza ni Reino Unido, y EE. UU. pide una revisión extra; por confirmar: se leyó
  en extractos del buscador porque la página carga con JavaScript); comentarios de los videos propios
  (listar, responder, ocultar) en TikTok API for Business; Content Posting API para **videos y fotos**,
  directo o a borradores. Historias por API: **no** (no hay ningún endpoint).
- **Exige**: dos portales y dos apps: TikTok for Developers (Login Kit y Content Posting, revisión de
  la app y **auditoría**: sin ella todo queda privado y solo publican 5 usuarios cada 24 h) y TikTok
  API for Business (beta de mensajería). La pantalla de publicar debe seguir sus reglas (privacidad
  elegida por la persona, sin valor por defecto).
- **MensajerIA hace**: pre-registro de cuentas, webhook y envío listos para la beta, bandeja de
  comentarios preparada y credenciales de la plataforma en `/seguridad/conexiones/`.
- **Falta**: aprobación de la beta, OAuth con renovación de tokens y todo Content Posting.

### 2.6 LinkedIn (páginas de empresa)
- **API hoy**: Community Management API: publicar en la página texto, imagen, 2 a 20 imágenes,
  video (Videos API, MP4 de 3 s a 30 min), documento y encuesta; leer y responder comentarios de la
  página. Mensajes de la página: **no hay API** (la Messages API es solo entre miembros y para socios
  aprobados). Reels e historias: no; un video vertical sale como video normal (si entra al feed vertical
  de LinkedIn: por confirmar).
- **Exige**: una app con Community Management como único producto, verificada por un superadministrador
  de la página; nivel Development y después Standard (video de demostración; hasta 30 días hábiles);
  organización legal y correo corporativo. La versión 202601 de la API se retira el 15-ene-2027.
- **MensajerIA hace**: credenciales, trámites y guía en `/seguridad/conexiones/`.
- **Falta**: la aprobación, el inicio de sesión de la página, la publicación y los comentarios.

### 2.7 YouTube (canales)
- **API hoy**: YouTube Data API v3: subir videos (`videos.insert`; un Short es un video vertical o
  cuadrado de hasta 3 minutos, sin endpoint aparte), leer y responder comentarios. Mensajes privados:
  no. Publicaciones de texto o imagen: la referencia trae `posts.insert` desde el 16-nov-2026, pero en
  un piloto limitado a socios elegidos; la apertura general está prevista para 2027.
- **Exige**: proyecto de Google Cloud con YouTube Data API v3, cliente OAuth web, permiso
  `youtube.upload`, verificación de la app (sin ella, aviso de app no verificada y tope de 100 usuarios
  nuevos) y cuota: 100 subidas diarias por defecto; para más, auditoría de cumplimiento.
- **MensajerIA hace**: credenciales, trámites y guía en `/seguridad/conexiones/`.
- **Falta**: la verificación, el inicio de sesión del canal, la subida y los comentarios.

## 3. Lo que cada pantalla toma de esta matriz

| Pantalla | Qué usa de `seguridad/redes.py` |
|---|---|
| `/whatsapp/sesiones/`, botón **Conectar una red** | Las 7 tarjetas en orden, con nombre, ícono, resumen, capacidades (visto o reloj), nota y, para las redes próximas (hoy ninguna), "Próximamente" con lo que falta (`opciones_conectar`). |
| `/seguridad/conexiones/`, pestaña **WhatsApp QR (Baileys)** | Nombre, ícono, resumen, nota y capacidades de `whatsapp_qr`. |
| Inicio (`funciones_inicio_v2.REDES_PROXIMAS`) | Redes próximas (hoy ninguna; LinkedIn y YouTube ya están habilitadas desde 2026-11-27): clave, nombre, ícono y resumen. |
| Menú (`etapas.REDES_MENU`) e inicio (`funciones_inicio.CANALES`) | Todavía tienen su propia tupla; `seguridad/test_redes.py` comprueba que nombres y proveedores coincidan. |
| Configuración del sitio › Canales (`canal_*_activo`, `whatsapp/view_sesiones.canales_activos`) | Un interruptor por `canal`; LinkedIn y YouTube también (2026-12-07): apagado, su tarjeta sale "No disponible" y el cliente no la ve. |
| Rutas únicas de `fastchatdj/urls.py` (`/conversaciones/`, `/comentarios/`, `/publicaciones/`, `/contactos/`) | Las redes de cada expresión salen de la lista de su pantalla (`bandeja.REDES`, `REDES_COMENTARIO(_EN_VIVO)`, `publicaciones_unificadas.REDES`, `contactos_unificados.REDES`). LinkedIn y YouTube no entran en conversaciones ni contactos: no tienen mensajes privados. |
| Constructor con IA (`crm/constructor/puntaje.URLS_CONECTAR`) | "Conecta una red" lleva a la primera pantalla de cuentas de las seis redes que el rol abre. |

**LinkedIn y YouTube** se conectan por OAuth y su tarjeta sale de datos, no fija. `oauth` en
`seguridad/redes.py` es la ruta que inicia el inicio de sesión (`/linkedin/oauth/inicio/`,
`/youtube/oauth/inicio/`, el enganche de la integración) y `url` la pantalla de cuentas
(`/<red>/sesiones/`). `conexiones.listas_para_conectar` dice por cada una si la ruta existe (`vista`)
y si la plataforma tiene sus credenciales (`lista`, `red_disponible`):

| Ruta de OAuth | Credenciales | Usuario que puede abrir `/<red>/sesiones/` | Superusuario sin ese permiso | Resto |
|---|---|---|---|---|
| No existe | Da igual | Próximamente (lo que falta) | Próximamente | Próximamente |
| Existe | Faltan | **Conectar** (el error de credenciales se muestra al pulsar y vuelve) | Falta configurar, con botón a `/seguridad/conexiones/?red=<red>&sub=credenciales` | Conectar (si tiene permiso) |
| Existe | Listas | **Conectar**: enlace a la ruta de OAuth, sin panel en el modal | Conectar | Sin botón: "Pide al responsable" |

Con su interruptor de Configuración del sitio › Canales apagado (`canal_linkedin_activo` o `canal_youtube_activo`), una
red con ruta sale "No disponible" ("No está activa en la plataforma.") para todos, también para el superusuario, y
`conexiones.red_habilitada` la da por cerrada.

Mientras la ruta no exista, sus capacidades `SI` se muestran con reloj. El superusuario abre todas las
pantallas, así que con todo listo siempre ve "Conectar".

Permisos del botón de cada tarjeta (`opciones_conectar`): la red debe estar disponible, su interruptor de Configuración del sitio encendido (`canales_activos`) y el
usuario debe poder abrir la pantalla donde se conecta (`/instagram/sesiones/`, `/facebook/sesiones/`, `/tiktok/sesiones/`; WhatsApp se conecta en la misma pantalla). Si
no, la tarjeta sale sin botón y con el motivo.

## 3b. Origen de pauta: ¿llega la campaña de origen?

Pregunta del dueño: "si se pauta, ¿obtenemos la campaña de origen?". Lo que trae cada red cuando una conversación, un comentario o un lead viene de un anuncio, lo que
guarda MensajerIA y lo que falta.

| Red | Qué llega del anuncio (fuente oficial) | Qué guarda MensajerIA hoy | Qué falta |
|---|---|---|---|
| WhatsApp API oficial | Primer mensaje desde un anuncio Click-to-WhatsApp: objeto `referral` con `source_url`, `source_id` (id del anuncio), `source_type`, `headline`, `body`, tipo de medio y `ctwa_clid`. No trae conjunto ni campaña: se piden a Marketing API con el id. | `Contacto.referral_meta` (primer referral). En la conversación: `ad_id`, `ctwa_clid`, `referral_source_url`, `referral_headline`, `referral_body`, `referral_medium` y `referral_payload_json`; `adset_id` y `campaign_id` con el modal "Anuncios de Meta" (`services_ads.MetaAdsService.info_anuncio`). Envía Lead y Purchase a la API de conversiones con `ctwa_clid` (`meta/capi.py`). | Mostrarlo como "Origen de campaña" del contacto. |
| WhatsApp QR (Baileys) | Nada oficial: WhatsApp Web no informa el anuncio (por confirmar). | Nada. | Solo enlaces propios con UTM o texto prellenado. |
| Facebook (Messenger) | `referral` en el mensaje o evento `messaging_referrals` con `source: ADS`, `ad_id` y `ref`. Formularios instantáneos: webhook `leadgen` con anuncio, conjunto y formulario (por confirmar los campos). | `meta_social_webhook_view` pasa el `referral` y queda en los mismos campos de la conversación. Formularios: nada. | Suscribir `leadgen` y crear el contacto con su anuncio. |
| Instagram | `referral` en el primer mensaje de un anuncio Click-to-Instagram Direct (`ad_id`, `ref`; por confirmar el detalle). Comentarios en anuncios: por confirmar si traen el anuncio. | Igual que Messenger. | Igual que Messenger. |
| TikTok | Formularios instantáneos (Lead Generation de TikTok API for Business) con campaña, grupo y anuncio: por confirmar. Mensajes desde anuncios de mensaje directo: por confirmar si traen el anuncio. | Nada (la mensajería espera la beta). | Validarlo en la beta y en Lead Generation. |
| LinkedIn | Lead Gen Forms por la Lead Sync API, con formulario, campaña y creatividad (por confirmar los campos y si convive con Community Management en la misma app). | Nada. | Integrar Lead Sync. |
| YouTube y Google Ads | No hay referral. El clic lleva a la web con `gclid` (etiquetado automático) y UTM; los formularios de Google Ads envían un webhook con `gcl_id`, campaña y grupo (por confirmar). | Nada. | Guardar UTM y `gclid` al entrar por un enlace de MensajerIA y recibir ese webhook. |

**Para unificarlo** como "Origen de campaña" del contacto: un bloque por contacto con red, tipo (anuncio, formulario o enlace), ids y nombre de anuncio, conjunto y
campaña, URL, titular, id de clic (`ctwa_clid`, `gclid`) y fecha, con el primer y el último toque. Se llenaría con el referral de Meta (ya llega), `leadgen`, Lead
Generation de TikTok, Lead Sync de LinkedIn, el webhook de Google Ads y los UTM de los enlaces propios. Necesita un modelo o campo nuevo (migración): hoy `referral_meta`
es solo de Meta y el detalle vive en cada conversación. Fuentes: [referral de
WhatsApp](https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/payload-examples),
[messaging_referrals](https://developers.facebook.com/docs/messenger-platform/reference/webhook-events/messaging_referrals), [Lead
Ads](https://developers.facebook.com/docs/marketing-api/guides/lead-ads/), [Lead Sync de
LinkedIn](https://learn.microsoft.com/en-us/linkedin/marketing/lead-sync/leadsync), [webhook de Google
Ads](https://developers.google.com/google-ads/webhook/docs/overview).

## 3c. Conexión verificada: funciones de cada cuenta de Facebook e Instagram

La tarjeta de cada cuenta de Facebook o Instagram en Conectar redes (`/whatsapp/sesiones/`) tiene el bloque
**Funciones de la cuenta** (`whatsapp/templates/whatsapp/sesiones/_permisos_cuenta.html`): Responder mensajes,
Comentarios, Publicar e Historias, cada una "Listo", "Falta activar: <permiso>" o "No se pudo verificar". Si falta
alguno, todos ven la nota de generar un token nuevo y pegarlo en Gestionar; el botón "Abrir en Meta"
(`seguridad/conexiones_consola.enlace_consola('meta', 'acceso_avanzado', <App ID>)`) solo sale para el administrador de
la plataforma o el superusuario (`seguridad.perfiles.es_administrador_plataforma`, variable `ver_meta` del tablero, de
la tarjeta suelta y de "Verificar ahora"). Cada tarjeta tiene el ancla `id="cuenta-<id>"`.

| Función | Facebook | Instagram |
|---|---|---|
| Responder mensajes | `pages_messaging` | `instagram_manage_messages` |
| Comentarios | `pages_read_user_content`, `pages_manage_engagement` | `instagram_manage_comments` |
| Publicar | `pages_manage_posts`, `pages_read_engagement` | `instagram_basic`, `instagram_content_publish` |
| Historias | `pages_manage_posts`, `pages_read_engagement`, `pages_show_list` | `instagram_basic`, `instagram_content_publish` |

- `whatsapp/permisos_cuenta.py`: `permisos_de_cuenta(sesion, forzar=False)` lee los permisos con
  `diagnostico_social.scopes_del_token` (`debug_token`) y los guarda 10 min en la caché (un fallo, 1 min), con llave
  por cuenta y huella del token. `permisos_en_cache(sesion)` solo lee la caché.
- La página no llama a Meta al cargar: el filtro `permisos_en_cache` (`whatsapp/templatetags/permisos_cuenta.py`) pinta
  lo que haya en caché. **Verificar ahora** (acción POST `verificar_permisos`, solo cuentas propias del usuario)
  fuerza la consulta y reemplaza el bloque (`static/js/whatsapp/permisos_cuenta.js`). El freno de 15 s es un cerrojo
  propio por cuenta, `cache.add('permisos_cuenta:freno:<id>')`, que no depende de la entrada de permisos: con el freno
  puesto se devuelve lo guardado y solo se consulta si no hay nada. Si la respuesta no es correcta o no es JSON, la
  pantalla dice "No se pudo verificar la cuenta.".
- Fallo seguro: si Meta no responde, falta la app de Meta de la plataforma o no devuelve permisos, todas las
  funciones dicen "No se pudo verificar", nunca "Listo". El texto del fallo es fijo; el error crudo (que puede traer
  la URL con el token) no se muestra, no se guarda ni se registra. En la caché solo van nombres de permisos.
- Las guías de conexión (`_pane_facebook.html`, `_pane_instagram.html` y las de `/facebook/sesiones/` e
  `/instagram/sesiones/`) piden también `pages_manage_posts` e `instagram_content_publish` para publicar.
- El Planificador usa `permisos_para` para nombrar el permiso que falta (`.ai/docs/planificador_contenido.md` § 5).
- Arriba de las funciones, la línea "Funciona: Sí / No / No se pudo comprobar" con la hora
  (`_funciona_cuenta.html`, compartida con § 3d): Sí si Meta respondió y no falta ningún permiso; No si falta alguno.

## 3d. Verificar ahora en WhatsApp API, WhatsApp QR, TikTok, LinkedIn y YouTube

Las tarjetas de esas cuentas en Conectar redes tienen el mismo bloque **Funciones de la cuenta**
(`whatsapp/templates/whatsapp/sesiones/_verificar_cuenta.html`) con "Verificar ahora" y, arriba, "Funciona: Sí / No /
No se pudo comprobar" con la hora. Cada función dice "Listo", "Falta activar: <permiso>", un aviso (calidad media,
envío con límites, cuenta en revisión, `status` del número distinto de los conocidos: "Estado desconocido en Meta";
no cambia el Sí) o "No se pudo comprobar". Funciona es No si alguna función falta o si hay que volver a conectar, y
"No se pudo comprobar" si la red respondió pero la función principal (Enviar mensajes en WhatsApp; Publicar en TikTok,
LinkedIn y YouTube, por ejemplo sin permisos guardados) quedó sin comprobar; con un token vencido de TikTok, LinkedIn o YouTube sale el botón "Vuelve a
conectar la cuenta" (`/<red>/oauth/inicio/`).

| Red | Consulta de solo lectura | Funciones |
|---|---|---|
| WhatsApp API | `GET /{phone-number-id}?fields=verified_name,display_phone_number,quality_rating,code_verification_status,status,health_status`; `GET /{waba-id}?fields=account_review_status`; `GET /{waba-id}/message_templates?status=APPROVED&fields=id&limit=100` | Enviar mensajes (`health_status.can_send_message`; `status` DISCONNECTED, FLAGGED, RESTRICTED o BANNED da No, otro distinto de CONNECTED da aviso; revisión de la cuenta), Plantillas (cuántas aprobadas; "100 o más" si hay otra página), Calidad del número (`quality_rating`) |
| WhatsApp QR | `WhatsAppService.check_session_status` (servicio Node, `GET /session/<id>`); no cambia el estado de la cuenta | Servicio de WhatsApp QR, Número enlazado (`connected`), Enviar mensajes (`connected` e `isActive`) |
| TikTok | `ClienteTikTok.perfil()` (`GET /v2/user/info/`) | Ver el perfil `user.info.basic`, Ver los videos `video.list`, Publicar videos `video.publish` |
| LinkedIn | `ServicioLinkedIn.comprobar()` (`GET /rest/organizationAcls?q=roleAssignee`) | Administrar la página `rw_organization_admin` o `r_organization_admin`, Publicar `w_organization_social`, Comentarios `r_organization_social_feed` y `w_organization_social_feed` (o las de siempre, `r/w_organization_social`, que ya no bastan para `socialActions` desde junio de 2023) |
| YouTube | `ServicioYouTube.comprobar()` (`channels.list` con `mine=true`, 1 unidad de cuota) | Ver el canal, Publicar videos (`youtube.upload`, `youtube`, `youtubepartner` o `youtube.force-ssl`), Comentarios `youtube.force-ssl` |

- `whatsapp/verificar_cuenta.py`: `verificacion_de_cuenta(sesion, forzar=False)` y `verificacion_en_cache(sesion)`, con
  el mismo patrón que § 3c: caché 10 min (fallo 1 min) con llave por cuenta y huella del token (en WhatsApp QR, del
  `session_id`), freno propio de 15 s `cache.add('verificar_cuenta:freno:<id>')` y fallo seguro. En TikTok, LinkedIn y
  YouTube el token pasa por `cuentas_oauth.token_vigente` (lo renueva si hace falta) y los permisos concedidos son los
  que la red devolvió al conectar (`ConfigOAuthRed.scopes`); si no hay, esas funciones dicen "La red no informó los
  permisos concedidos". Una cuenta de TikTok conectada solo por Business Messaging (`ConfigTikTok`, beta) dice "No se
  pudo comprobar".
- Acción POST `verificar_cuenta` de `/whatsapp/sesiones/` (solo cuentas propias, `usuario=request.user`, y
  `status=True`); botón `data-verificar-cuenta` en el mismo `static/js/whatsapp/permisos_cuenta.js`, que arma el bloque
  nuevo con `DOMParser` (sin `innerHTML`) y antes de insertarlo quita `script`, `iframe`, `object`, `embed`, los
  atributos `on*` y los enlaces `javascript:`. La página no llama a ninguna red al cargar.
- Una cuenta en pausa no consulta ninguna red: el bloque dice que está en pausa y no muestra el botón.
- Textos de fallo propios (`ErrorRed.mensaje` o frases fijas); nunca la respuesta cruda. Graph va por
  `cuentas_oauth.pedir` con host fijo `graph.facebook.com` y el token en la cabecera, no en la URL.
- No se usa: `messaging_limit_tier` del número (no figura en la referencia actual del número de WhatsApp) ni
  `summary=total_count` de las plantillas (la documentación lo define como el total de la cuenta, no el filtrado).
- Documentación consultada el 29-nov-2026: [número de
  WhatsApp](https://developers.facebook.com/documentation/business-messaging/whatsapp/reference/whatsapp-business-phone-number/whatsapp-business-account-phone-number-api),
  [estado del número](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/phone-numbers),
  [health_status](https://developers.facebook.com/documentation/business-messaging/whatsapp/support/health-status),
  [cuenta de WhatsApp Business](https://developers.facebook.com/documentation/business-messaging/whatsapp/reference/whatsapp-business-account/whatsapp-business-account-api),
  [plantillas](https://developers.facebook.com/docs/graph-api/reference/whats-app-business-account/message_templates/),
  [TikTok user info](https://developers.tiktok.com/doc/tiktok-api-v2-get-user-info), [TikTok
  scopes](https://developers.tiktok.com/doc/tiktok-api-scopes), [LinkedIn
  organizationAcls](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/organizations/organization-access-control-by-role),
  [LinkedIn Posts](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api),
  [LinkedIn Comments](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/comments-api),
  [YouTube channels.list](https://developers.google.com/youtube/v3/docs/channels/list), [videos.insert](https://developers.google.com/youtube/v3/docs/videos/insert),
  [comments.insert](https://developers.google.com/youtube/v3/docs/comments/insert).

## 3e. Acciones sobre publicaciones ya publicadas

Lote `publicaciones_acciones` (2026-12-07). En `/publicaciones/` el menú "Más opciones" de cada fila abre **Gestionar
publicación** (`/publicaciones/acciones/`): editar el texto, ocultar o mostrar, eliminar y ver qué campañas pagadas la
usan. Código: `whatsapp/acciones_publicacion.py` (`REGLAS`, colgada de la lista única de `seguridad/redes.py` con
`capacidades()`), `whatsapp/campanas_publicacion.py`, `whatsapp/view_acciones_publicacion.py`; detalle de pantalla y
registro en `.ai/docs/publicacion_redes.md` § 8. Fuentes consultadas el 7-dic-2026.

| Red | Editar texto | Ocultar / mostrar | Eliminar | Fuente oficial |
|---|---|---|---|---|
| Facebook (Página) | Sí, solo publicaciones hechas con la app de la plataforma ("An app can only update a Page post if the post was made using that app"): `POST /{post-id}` con `message`. Permiso `pages_manage_posts` | Sí, publicaciones del feed: `POST /{post-id}` con `is_hidden` (sale de la página; puede seguir viéndose por enlace). Permiso `pages_manage_posts` | Sí: `DELETE /{post-id}` → `{"success": true}`. Permiso `pages_manage_posts` | [Page Post](https://developers.facebook.com/docs/graph-api/reference/page-post/), [Pages API · Posts](https://developers.facebook.com/docs/pages-api/posts), [pages_manage_posts](https://developers.facebook.com/docs/permissions/reference/pages_manage_posts/) |
| Facebook (videos y reels) | No: `/{video-id}` solo documenta lectura (sección marcada como retirada después de v3.2) | No | No (mismo motivo) | [Video](https://developers.facebook.com/docs/graph-api/reference/video/), [Page Videos](https://developers.facebook.com/docs/graph-api/reference/page/videos/) |
| Instagram | No: `POST /{ig-media-id}` solo cambia `comment_enabled` | No (no hay ocultar ni archivar) | La API lo permite desde el 3-dic-2025 (`DELETE /{ig-media-id}`, solo con inicio de sesión de Facebook; publicaciones, reels, historias y carruseles enteros; subcódigo 2207073 = tipo no admitido) con **`instagram_manage_contents`** + `instagram_basic`. **Deshabilitado** mientras `seguridad/conexiones.PERMISOS_LOGIN_PAGINAS` no lo pida (se habilita solo al agregarlo) | [IG Media](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-media), [changelog](https://developers.facebook.com/documentation/instagram-platform/changelog/), [anuncio](https://developers.facebook.com/blog/post/2025/12/03/instragram-api-updates/) |
| YouTube | Sí: `videos.update` (`part=snippet`, 50 unidades); exige `title` y `categoryId`, borra `description` y `tags` si no se mandan y `defaultAudioLanguage` vuelve a en-US: se lee el video y se reenvía todo | Sí, como privado o público: `videos.update` (`part=status`, 50 unidades); `embeddable`, `publicStatsViewable` y `license` vuelven a su valor por defecto si se omiten: se reenvía el estado leído (y `publishAt` solo si queda privado) | Sí: `videos.delete` (50 unidades, 204). Permisos válidos: `youtube`, `youtubepartner` o `youtube.force-ssl` (el que ya se pide) | [videos.update](https://developers.google.com/youtube/v3/docs/videos/update), [videos.delete](https://developers.google.com/youtube/v3/docs/videos/delete), [cuota](https://developers.google.com/youtube/v3/determine_quota_cost) |
| LinkedIn (página) | Sí: `POST /rest/posts/{urn}` con `X-RestLi-Method: PARTIAL_UPDATE` y `{"patch": {"$set": {"commentary": …}}}` (204). Permiso `w_organization_social` (rol ADMINISTRATOR, CONTENT_ADMIN o DIRECT_SPONSORED_CONTENT_POSTER) | No (no hay ocultar; `lifecycleState` no se usa para eso) | Sí: `DELETE /rest/posts/{urn}` con `X-RestLi-Method: DELETE` (204, idempotente) | [Posts API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api) |
| TikTok | No: el permiso `video.manage` existe pero no hay endpoint documentado; la Content Posting API solo crea y la Display API solo lee | No | No | [Scopes](https://developers.tiktok.com/docs/en/tiktok-api-scopes), [Direct Post](https://developers.tiktok.com/docs/en/content-posting-api-reference-direct-post), [changelog](https://developers.tiktok.com/docs/en/changelog) |

- Lo que la red no permite sale deshabilitado con la razón exacta en una línea (por ejemplo "Instagram no permite editar el
  pie por API; edítalo en la app de Instagram.") y la fila conserva "Ver en <red>".
- Si falta el permiso, la red responde 10 o 200-299 y la ventana nombra el permiso (`pages_manage_posts`,
  `instagram_manage_contents`); en YouTube y LinkedIn un 403 nombra `youtube.force-ssl` o `w_organization_social`.
- Historias: sin acciones (vencen solas). Las publicaciones de LinkedIn con menciones o hashtags con formato no se editan aquí
  (se perderían). En LinkedIn el texto se muestra sin los escapes del formato y se vuelve a escapar al guardar.
- Campañas que la usan (solo Meta): `GET /act_<id>/ads` con `creative{effective_object_story_id, object_story_id,
  effective_instagram_media_id, source_instagram_media_id}` y permiso `ads_read`
  ([Ad Creative](https://developers.facebook.com/docs/marketing-api/reference/adcreative)). Desde v22.0 los campos viejos
  `effective_instagram_story_id` e `instagram_story_id` están en desuso.
- **Por confirmar**: la frase "Only select developers can perform this operation" sobre borrar en Facebook (una página la
  trae y la guía no): se trata como permitido y el rechazo de la red se traduce; los endpoints de `video.manage` de
  TikTok; TikTok for Business no se pudo leer completo. Facebook rechaza editar una publicación no hecha con la app: la
  ventana lo avisa y el error se traduce a `SOLO_DE_LA_APP`.

## 4. Cómo se actualiza

1. Cambiar la entrada en `seguridad/redes.py`: `capacidades` con `SI` o `PRONTO`, `resumen`, `nota`,
   `falta` y, cuando la red se pueda conectar, `estado=DISPONIBLE`, `canal`, `flujo` y `url`.
2. Actualizar la tabla de §1 y la sección de la red, y correr `seguridad.test_redes`.

## 5. Por confirmar y enlaces oficiales

- **LinkedIn**: nombre exacto de los permisos de comentarios; si los videos verticales entran al feed
  vertical.
- **YouTube**: cuándo se abre `posts.insert` a todos; si `youtube.upload` es sensible o restringido;
  programar con `status.publishAt`.
- **TikTok**: regiones y revisiones de la beta de mensajes (leídas en extractos); plazos de la
  auditoría.
- **Instagram**: tope real de publicaciones (100 o 50) por cuenta.
- Enlaces: [WhatsApp Cloud API](https://developers.facebook.com/docs/whatsapp/cloud-api/overview), [Marketing Messages
  API](https://developers.facebook.com/documentation/business-messaging/whatsapp/marketing-messages/overview), [Messenger Platform](https://developers.facebook.com/docs/messenger-platform/), [Page
  Stories](https://developers.facebook.com/documentation/video-api/page-stories-api), [Reels de página](https://developers.facebook.com/documentation/video-api/guides/reels-publishing.md), [Instagram
  Content Publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing), [Instagram
  Messaging](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/messaging-api), [TikTok Content
  Posting](https://developers.tiktok.com/doc/content-posting-api-get-started), [TikTok API for Business](https://business-api.tiktok.com/portal/docs), [LinkedIn Community
  Management](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/community-management-overview), [YouTube Data API](https://developers.google.com/youtube/v3/docs/videos/insert),
  [YouTube Posts (piloto)](https://developers.google.com/youtube/data/reference/rest/v3/posts), [LinkedIn Messages
  API](https://learn.microsoft.com/en-us/linkedin/shared/integrations/communications/messages), [LinkedIn Videos
  API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/videos-api), [TikTok Business
  Messaging](https://business-api.tiktok.com/portal/docs/access-to-business-messaging-api/v1.3), [WhatsApp
  changelog](https://developers.facebook.com/documentation/business-messaging/whatsapp/changelog). Consultas del 27-nov-2026.

## Plazo de los datos de YouTube y permisos de comentarios de LinkedIn (2026-12-07)

- YouTube: títulos, descripciones y miniaturas guardados se refrescan cada semana y se borran si no se refrescaron en 30
  días; las cifras se conservan mientras el canal siga autorizado (comprobado al menos cada 7 días; sin comprobación en
  30 días se borra todo el canal); al desconectar en la app se borra al momento; un acceso revocado en Google solo
  pide reconectar y entra en el plazo de 30 días (`youtube/retencion.py`).
- LinkedIn: comentarios, reacciones y cifras exigen `r_organization_social_feed` / `w_organization_social_feed`; se
  piden solo con el interruptor de Conexiones › LinkedIn encendido y entonces las páginas conectadas sin ellos piden
  reconectar. Ver `.ai/docs/linkedin_youtube.md` § Cumplimiento para la revisión.
