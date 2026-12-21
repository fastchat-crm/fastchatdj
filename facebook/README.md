# App `facebook/` — capa de control del canal Facebook (Messenger + página)

> Creada 2026-07-14 como espejo de `instagram/` (ver plan en
> `.ai/docs/propuestas/megaestudio_omnicanal.md`, fases F1-F3). **No tiene
> modelos propios**: una página de Facebook se materializa como
> `SesionWhatsApp(proveedor='messenger', session_id='messenger-<page_id>')` +
> `ConfigMessenger` (OneToOne, `whatsapp/models.py`), reusando todo el motor
> compartido (conversaciones, IA, asignación, webhooks, secuencias, campañas).

## Mapa de archivos

| Archivo | Rol |
|---|---|
| `apps.py` | Registro `FacebookConfig` (en `INSTALLED_APPS` de `fastchatdj/settings.py`). |
| `urls.py` | Tupla `facebook_urls` (4 pantallas: centro, sesiones, contactos y monitoreo) + `redirecciones_viejas` + `urlpatterns` (incluye la ruta pública `webhook/`). Montada en `/facebook/` desde `fastchatdj/urls.py`. |
| `webhook_view.py` | Receiver del webhook Messenger → `/facebook/webhook/` (`csrf_exempt`). Módulo delgado: re-exporta `messenger_webhook` de `whatsapp/meta_social_webhook_view.py` (impl compartida con Instagram; también procesa comentarios del feed). |
| `view_centro.py` | `/facebook/centro/` → `whatsapp.view_centro._render_centro(request, 'facebook')` (guía en `GUIAS_CANAL`). **Desde el 2026-12-09** vive en `/whatsapp/centro/facebook/` (pestaña de la «Guía de redes», permiso del módulo único `/whatsapp/centro/`); `/facebook/centro/` solo redirige. |
| `view_monitoreo.py` | `/facebook/monitoreo/` → `whatsapp.view_monitoreo_social.monitoreo_webhook_canal(request, 'messenger')`: auditoría de eventos webhook (`EventoMetaRecibido` prefijo `messenger:`), stats, filtros error/firma/pendiente y detalle de payload. |
| `view_cuentas.py` | `/facebook/sesiones/` — conectar páginas: autodetección desde token (`/me/accounts`), probar conexión, activar/suspender, eliminar (soft). Desde el 2026-12-06 (un solo "Conectar") el cliente ve un único botón, "Conectar con Facebook" (login de Meta); la ventana con token (sin la lista de redes que tenía), "Modificar" y las acciones `autodetectar`, `add` y `change` son solo del administrador de la plataforma. **Desde el 2026-12-09 («Conexión y guía únicas»)** esta vista vive en `/whatsapp/sesiones/facebook/` (ruta en `whatsapp/urls.py`, fuera del diccionario) y el permiso lo da el módulo único `/whatsapp/sesiones/` («Conexión de redes sociales») por prefijo; `/facebook/sesiones/` solo redirige (`whatsapp/rutas_viejas.py`) y su módulo se desactiva con `scripts/quitar_modulos_por_red.py`. |
| `funciones_cuentas.py` | Helpers: `autodetectar_desde_token`, `guardar_cuenta` (crea sesión + `ConfigMessenger`), `probar_conexion` (via `MessengerService.obtener_perfil`), `generar_verify_token`. |
| (borrado) `view_conversaciones.py`, `view_comentarios.py` | Desde el 2026-12-08 (lote integrar_permisos_red) `/facebook/conversaciones/`, `/facebook/conversaciones-finalizadas/` y `/facebook/comentarios/` son `whatsapp.bandeja.a_la_bandeja_unica`: solo redirigen (302) a `/conversaciones/facebook/<estado>/` y `/comentarios/facebook/`. El inbox es `conversacionesSinGuardia(canal_fijo='messenger')` dentro de la bandeja única; el aislamiento por canal (`canal_conversacion_permitido`) sigue igual. Desde el 2026-12-09 esas URLs, `reglas-comentarios/` y `publicaciones/` van en `redirecciones_viejas` de `urls.py`, fuera de `facebook_urls`, para que el detector de Módulos del sistema no las ofrezca como nuevas. |
| `view_contactos.py` | `/facebook/contactos/` — wrapper `contactoView(canal_fijo='messenger')`: módulo de contactos acotado a sesiones Messenger (sin alta manual/importación; los contactos nacen del webhook). |
| `view_reglas.py` | `/facebook/reglas-comentarios/` — desde el 2026-12-08 solo redirige (302) a `/respuestas-automaticas/?red=facebook`; el permiso es la llave `/respuestas-automaticas/facebook/` (`.ai/docs/conversaciones.md` § Llaves de red integradas). |
| `view_posts.py` | `/facebook/publicaciones/` — desde el 2026-12-08 solo redirige (302) a `/publicaciones/facebook/` con `?cuenta=` si es un número; el permiso es la llave `/publicaciones/facebook/`. Antes era un wrapper de la vista genérica `whatsapp/view_publicaciones_social.py::publicacionesSocialView(canal='facebook')` (grilla live GET `/{page_id}/posts` normalizado al shape IG + modal de moderación). 2026-07-16: al abrir el modal se sincronizan los comentarios en vivo del post a `ComentarioSocial`; botón "Nueva publicación" (texto/link/foto vía `MessengerService.publicar_post`); la grilla muestra shares + insights (vistas/alcance/clics — requiere `read_insights`, degrada sin romper; desde 2026-12-01 con `post_media_view` y `post_total_media_view_unique`, cada métrica solo si llegó, parcial `templates/facebook/publicaciones/_metricas_insights.html`; ver `meta/README.md` § métricas de Facebook). |
| `login_meta.py`, `view_login_meta.py` | "Conectar con Facebook" (`/facebook/oauth/*`): `desde=facebook|instagram` conecta páginas y cuentas de Instagram; `desde=anuncios|pauta` (con `cuenta`, una cuenta de WhatsApp API propia) conecta una cuenta publicitaria con el Config ID de anuncios (`ads_read`) y la guarda en su `ConfigMeta`. `pauta` vuelve a Campañas › Cuentas publicitarias (`whatsapp/cuentas_publicitarias.py`); `anuncios`, a `/whatsapp/sesiones/`. Pruebas: `test_login_meta.py` y `whatsapp/test_cuentas_publicitarias.py`. |
| `templates/facebook/` | `cuentas/listado.html`. La grilla `publicaciones/listado.html`, `_comentarios_post.html` y `_metricas_insights.html` (con `static/css/facebook/publicaciones_listado.css` y `whatsapp/view_publicaciones_social.py`) se borraron el 2026-12-08: las publicaciones, sus métricas (vistas o alcance, clics) y el «Volver a conectar» están en `/publicaciones/facebook/`; publicar, en el Planificador. El inbox de conversaciones usa el template compartido de whatsapp. |
| CSS | `static/css/facebook/cuentas_listado.css`, `static/css/facebook/publicaciones_listado.css`. |

## Mapeo canal ↔ proveedor

El **proveedor** de la sesión es `messenger` (ya existía en `PROVEEDORES_SESION`);
el **canal de comentarios** es `facebook` (`CANALES_COMENTARIO`). El mapeo vive en
`whatsapp/models.py::PROVEEDOR_POR_CANAL` (junto a `CANALES_CON_ACCIONES`). No
crear un proveedor `facebook` nuevo.

## Flujo de datos

- **DMs Messenger**: webhook **`/facebook/webhook/`** (`facebook/webhook_view.py`,
  re-exporta la impl compartida de `whatsapp/meta_social_webhook_view.py`) →
  `process_incoming_message` → pipeline completo. Alias legacy deprecado:
  `/whatsapp/messenger_webhook/`. **Al configurar el panel de Meta usa la URL
  canónica `/facebook/webhook/`.**
- **Comentarios del feed**: mismo webhook, `field == 'feed'` con
  `item == 'comment'` → `funciones_comentarios.guardar_comentario_facebook`
  (usa `created_time` real del payload) → motor de reglas
  `procesar_reglas_comentario` (respuesta pública / DM privado / etiqueta).
- **Acciones de moderación**: `MessengerService` (`meta/instagram.py`) —
  responder (`POST /{comment_id}/comments`), ocultar (`is_hidden`), private
  reply (`POST /{page_id}/messages` con `recipient.comment_id`, ventana 7 días).
- **Envío saliente**: dispatcher `get_whatsapp_service` → `MessengerService`
  (ya estaba registrado).

## Comprobar conectividad

Acción POST `diagnostico` en `view_cuentas` → `whatsapp.diagnostico_social.diagnosticar_conexion(sesion)` (módulo compartido con IG/TikTok). Devuelve pasos con causa+solución (token, Page ID, respuesta de Graph mapeada a causa legible vía `_causa_graph`, webhook verificado) y sincroniza `SesionWhatsApp.estado`. El menú de acciones es un **offcanvas lateral** (propio de la app) que clona el `[data-kebab-menu]` de la card, con acciones por delegación. Secciones al estilo del tablero WhatsApp: "Comprobar conectividad" (modal con pasos, escapados anti-XSS), "Ver trazabilidad (errores)" → `/facebook/monitoreo/`, "Analytics de esta sesión" → `/whatsapp/analytics/?sesion=<id>`. Las opciones exclusivas de WhatsApp Cloud (plantillas, campañas) no aplican.

## Checklist del administrador (pendientes del developer)

1. `makemigrations whatsapp` + `migrate` — el choice `facebook` en
   `CANALES_COMENTARIO` (ComentarioSocial/ReglaComentario) genera migración.
2. En la Meta App: suscribir el campo **`feed`** del producto Webhooks de la
   página (además de `messages` para Messenger) y `message_deliveries` y `message_reads` para los acuses
   del chat. `login_meta.CAMPOS_SUSCRIPCION` ya los pide a la página al conectar o reconectar.
3. `python manage.py seed_modulos` para registrar la sección Facebook del
   sidebar (resetea el catálogo y re-vincula roles).
4. Activar el switch del canal Messenger en la configuración global
   (`canales_activos.messenger`) si no lo está.

## Hardening 2026-07-16 (ultrareview)

- **Webhook por-entry (cross-tenant):** `whatsapp/meta_social_webhook_view.py` resuelve la config **por cada `entry`** (`_resolver_config_por_entry`, filtra `sesion__status=True`), no una vez para todo el payload. Un batch multi-página de Meta ya no procesa los mensajes de otra empresa bajo la sesión del primer entry. `tipo_evento` se trunca a 50, el `except` es por-entry (un entry malo no aborta el lote) y los eventos `messaging` sin `message` (delivery/read/postback) se descartan. `_social_a_eventos_internos` emite un evento por adjunto (antes solo el primero).
- **Unicidad de `page_id`:** `funciones_cuentas.guardar_cuenta` rechaza un `page_id` ya usado por otra sesión activa (alta y edición) y mantiene `session_id` en sync — cierra el desvío de webhooks por config duplicada y el reclamo de páginas ajenas.
- **Reconexión tras eliminar:** el alta reactiva la sesión soft-borrada (mismo `session_id`) en vez de bloquear para siempre; `delete` también apaga `activo`.
- **Editar sin re-pegar token:** el Access Token es obligatorio solo al conectar; en edición se conserva el actual si se deja vacío.
- **Monitoreo con scoping:** `/facebook/monitoreo/` (`view_monitoreo_social`) acota los eventos por pertenencia (id destino del payload vs. sesiones visibles); no-superusuarios ya no ven DMs de otros tenants.

## Conectar una página — escollos conocidos

Guía completa para el usuario final: **Documentación → Instagram, Facebook y TikTok**
(`/seguridad/documentacion/?pagina=conectar-instagram-tiktok`,
template `templates/docs/conexion_instagram_tiktok.html`). Lo que hay que saber al tocar este código:

- **`pages_read_engagement` NO alcanza para los comentarios.** Solo cubre el contenido propio de la
  página. Para leer lo que escribe la gente hace falta `pages_read_user_content`, y para responder u
  ocultar `pages_manage_engagement`. Sin ellos el perfil de la página se lee bien y todo *parece*
  conectado, pero Graph responde `(#200) Missing Permissions` recién al pedir el edge `/comments` —
  así estuvieron rotos los comentarios durante semanas sin que el tablero lo notara.
  El set completo del token es: `pages_messaging`, `pages_show_list`, `pages_manage_metadata`,
  `pages_read_engagement`, `pages_read_user_content`, `pages_manage_engagement`.
- **Un permiso activado no aplica al token ya emitido.** El Page Access Token congela los scopes del
  momento de autorizar; hay que regenerarlo y reconectar la página
  (ver `COMO_ACTIVAR_PERMISOS` en `whatsapp/diagnostico_social.py`). Alcanza **Acceso estándar** para
  páginas propias; el **Acceso avanzado** solo hace falta para páginas de terceros y exige App Review.
- **Antes de culpar al webhook**, confirmar con `GET /{app_id}/subscriptions` (¿`object=page` con
  `active=true` y el callback correcto?) y `GET /{page_id}/subscribed_apps`. Verificado el 2026-07-28:
  la suscripción llevaba meses activa y el silencio era **falta de actividad** en una página de prueba
  con 1 seguidor — no una baja de Meta, como se había concluido en una revisión anterior.
- **401 «Firma HMAC inválida» en masa** = eventos firmados por una Meta App distinta de la registrada.
  Se resuelve con `app_secrets_extra` (ver `meta/README.md`), no reconectando la página.
- El botón **Diagnóstico** (`whatsapp/diagnostico_social.py` → `_diag_meta`) inspecciona los scopes
  reales con `debug_token` y da una línea por capacidad, con enlace a la pantalla de Meta donde se activa.

## Tour guiado (2026-10-21)

`cuentas/listado.html` tiene el botón "Ver tour" (tour `cuentas_facebook`) y, dentro del modal de
conexión, "Guíame paso a paso" (tour `conectar_facebook`): token → detectar → guardar → Diagnóstico.
Ambos se abren solos la primera vez. Motor y definiciones en `static/js/whatsapp/tour_guiado.js`;
detalle en `.ai/docs/instagram_comentarios.md` § "Tour guiado".

## Seguridad: reconexión de cuentas de otro usuario (2026-11-26)

`funciones_cuentas.guardar_cuenta` solo reactiva una sesión borrada (soft-delete) con el mismo id externo si era del mismo usuario o quien reconecta es superusuario; si no, responde "Esta cuenta estuvo conectada antes por otro usuario. Pide al administrador de la plataforma que la libere." y lo registra con `log()`. Evita que los contactos y conversaciones del dueño anterior pasen a otro tenant (`docs/SEGURIDAD.md` §2.14).

## Credenciales de Meta en una sola pantalla (2026-12-02)

El `config_id` de páginas e Instagram y el de anuncios que usa `login_meta.credenciales_app` se cargan en Conexiones
de la plataforma › Meta › Credenciales (`/seguridad/conexiones/?red=meta&sub=credenciales`); `/seguridad/credencial-meta/`
solo redirige allí. Detalle en `.ai/docs/conexiones_plataforma.md` §5b.

## Token vencido: aviso claro y "Volver a conectar" (2026-12-02)

`templates/facebook/publicaciones/listado.html` ya no pinta el error crudo de Graph: muestra la frase de
`meta/errores_token.py` con "(código 190/464)" y, si Meta respondió 190, el botón azul "Volver a conectar"; la cuenta
queda en `desconectado` y el selector lo dice. `templates/facebook/cuentas/listado.html` muestra "Volver a conectar" en el
estado y el botón en la tarjeta de las páginas de Facebook en `desconectado`. Detalle y decisión sobre el estado en
`.ai/docs/instagram_comentarios.md` § Errores de token de Meta.
Desde v2, cuando Graph vuelve a aceptar el mismo token (459 o 464 resueltos en facebook.com), la grilla o el modal de
comentarios devuelven la cuenta a `conectado` (`errores_token.reactivar_si_responde`), y con la cuenta activa y en
`desconectado` el interruptor de la tarjeta dice "Activa, sin conexión".

## Estado de Meta: conexión correcta de un cliente (2026-12-02)

Después de guardar al menos una página, cuenta de Instagram o cuenta publicitaria (`view_login_meta._aceptar`, filas en
estado `conectada` o `actualizada`), `seguridad.estado_meta.marcar_conexion('login', request.user)` guarda la fecha en
`conexion_meta_ultimo_login` si quien conecta no administra la plataforma. Canjear el código no basta. La pestaña
Estado de Meta lo usa como prueba de que la app está publicada y de que la URL de retorno está registrada
(`.ai/docs/conexiones_plataforma.md` §10 sexies). Nunca lanza ni cambia la respuesta.

**2026-12-06 (historial de publicaciones):** `login_meta.guardar_cuenta` llama al final a
`whatsapp.historial_publicaciones.cuenta_conectada(sesion)`: al conectar o reconectar Instagram o una página de Facebook se
encola la importación del último año. Ver `.ai/docs/historial_publicaciones.md`.

**2026-12-21 (Instagram Login directo, lote 2):** `login_meta.guardar_cuenta` recibe `con` ('Facebook' por defecto; la
vía que se nombra en los registros) e `historial` (True por defecto; `instagram/login_instagram.py` pasa False porque la
importación de Instagram todavía lee con el token de página). «Conectar con Facebook» deja cada cuenta de Instagram en
`via='facebook'` con su página, sin vencimiento y sin último error, también si antes se conectó con Instagram Login. Ver
`instagram/README.md` § Instagram Login directo (lote 2).
