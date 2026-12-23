# Comentarios de redes sociales (Instagram y Facebook) — módulo implementado

> Fecha: 2026-07-08. Fase 1 de moderación de comentarios: Instagram vía webhook `comments`.
>
> Update 2026-12-10 — respuestas automáticas por publicación: desde el menú de una publicación, «Respuestas automáticas» y «Crear respuesta automática» llevan la publicación firmada (`?red=&pub=`) y la pantalla muestra su cabecera con «Solo para esta publicación» y «Generales de la cuenta que también aplican»; cada regla es una tarjeta que dice qué responde en público y qué escribe por privado; el formulario va por pasos con «Esto es lo que pasará» en vivo; las palabras clave coinciden como palabras completas; la ventana de comentarios dice qué regla actuó y un comentario atendido solo por privado ya no sale «Sin responder». Detalle en § Respuestas automáticas por publicación.
>
> Update 2026-11-28 — ventana "Publicación y comentarios" y bandeja dentro de Publicaciones: cada tarjeta de Publicaciones (publicación, reel o video) y cada fila de la lista de comentarios abren, sin salir de la pantalla, una ventana con la publicación a un lado y sus comentarios como hilo de mensajes al otro, con Responder, Mensaje directo y Ocultar o Mostrar. La lista general pasa de tabla a bandeja y queda en el grupo de Publicaciones (segmento "Comentarios" y sección Contenido del menú). Detalle en § Ventana "Publicación y comentarios".
>
> Update 2026-11-26 — bandeja única: el menú tiene una sola entrada "Comentarios" (`/comentarios/<red>/`, con "Todas" si hay dos o más redes) que delega en `comentariosSinGuardia`; las rutas por red siguen vivas y muestran la misma barra. Detalle en `.ai/docs/conversaciones.md` § Bandeja única.
>
> Update 2026-11-26 — publicaciones en un solo lugar: `/publicaciones/<todas|instagram|facebook>/<segmento>/` junta las publicaciones de todas las cuentas y redes, ordenadas por fecha, en segmentos Publicaciones, Reels, Videos e Historias (próximamente), con filtros por red, cuenta y comentarios nuevos; cada tarjeta lleva a sus comentarios, a sus reglas y a su pantalla por red. La entrada del menú "Publicaciones" reemplaza a las dos por red (`scripts/unificar_menu_publicaciones.py`). Detalle en § Publicaciones en un solo lugar.
>
> Update 2026-07-16 — grilla de publicaciones (`view_publicaciones_social.py`):
> (1) `action=comentarios_post` ahora SINCRONIZA en vivo antes de listar
> (`funciones_comentarios.sincronizar_comentarios_publicacion` →
> `listar_comentarios_publicacion` del service por canal): importa a
> `ComentarioSocial` los comentarios hechos antes de suscribir el webhook o
> cuyos eventos se rechazaron (sin correr reglas comentario→DM — son
> históricos). Antes el post decía "1 comentario" (métrica Meta) y el modal
> salía vacío. (2) `action=publicar_post` (POST): botón "Nueva publicación" en
> la grilla — FB `POST /{page_id}/feed` o `/photos` (texto + link + foto URL);
> IG flujo container→`media_publish` (imagen URL pública obligatoria).
> (3) FB `listar_publicaciones` pide `shares` + insights en el mismo request y la
> grilla los muestra (vistas, alcance y clics, cada uno solo si llegó). Desde
> 2026-12-01 las métricas son `post_media_view`, `post_total_media_view_unique` y
> `post_clicks` (Meta retiró `post_impressions*`); si Graph rechaza el pedido,
> reintenta sin insights (la grilla no se rompe) y solo con métrica inválida
> (código 100) pide cada una aparte. Ver `meta/README.md` § métricas de Facebook.
> 2026-07-14: se sumó **Facebook** (canal `facebook`, proveedor `messenger`): comentarios del
> feed de página vía webhook `feed` (`guardar_comentario_facebook`), acciones vía
> `MessengerService` (responder = `POST /{comment_id}/comments`, ocultar = `is_hidden`,
> private reply igual que IG) y app de control `facebook/` (ver `facebook/README.md`).
> El resolver de sender por canal vive en `funciones_comentarios.service_por_canal`
> (dict explícito; canal sin soporte → dict de error, no excepción); el mapeo
> canal↔proveedor en `whatsapp/models.py::PROVEEDOR_POR_CANAL`. La grilla de
> publicaciones es una vista genérica compartida:
> `whatsapp/view_publicaciones_social.py` + `funciones_publicaciones.py`
> (2026-07-15; `instagram/view_posts.py` y `facebook/view_posts.py` son wrappers).
> TikTok reutilizará este mismo módulo (campo `canal`) cuando su API esté aprobada — ver `.ai/docs/tiktok_integracion.md`.

## Qué hace

Inbox de moderación de comentarios de publicaciones: los comentarios llegan por el webhook
de Instagram ya existente, se listan en `/instagram/comentarios/` y `/tiktok/comentarios/`
(la ruta genérica `/whatsapp/comentarios/` se eliminó el 2026-07-09; la vista compartida
`whatsapp/view_comentarios.py::comentariosView` se accede solo vía los wrappers per-canal)
y el asesor puede:

- **Responder públicamente** (Graph API `POST /{comment_id}/replies`).
- **Ocultar / volver a mostrar** (`POST /{comment_id}` con `hide`).
- **Enviar DM privado** al autor (private reply: `POST /{page_id}/messages` con
  `recipient.comment_id`; ventana Meta de 7 días desde el comentario). Cuando el autor
  responde el DM, el webhook normal de IG crea Contacto/Conversación y el lead entra al
  pipeline estándar (IA, asignación, etiquetas).

## Archivos

| Archivo | Rol |
|---|---|
| `whatsapp/models.py` → `ComentarioSocial` (final del archivo) | Modelo. `canal` (`instagram`/`tiktok`), `comment_id` unique, `estado` (`nuevo`/`respondido`/`oculto`), `dm_enviado`, FK opcional a `ConversacionWhatsApp`, `payload_json` crudo. |
| `whatsapp/funciones_comentarios.py` | Helpers: `guardar_comentario_instagram` (webhook), `responder_comentario`, `ocultar_comentario`, `enviar_dm_comentario`, `_vincular_conversacion`. Desde 2026-07-14 incluye el motor de reglas: `procesar_reglas_comentario(comentario)` se dispara al final de `guardar_comentario_instagram` — evalúa las `ReglaComentario` activas de la sesión (primero las de la publicación y después las generales, cada grupo por orden asc; primera que matchea gana; keywords como palabras completas sin tildes/mayúsculas, vacías = todo; `media_id` opcional acota a una publicación) y ejecuta respuesta pública, DM automático y/o etiqueta (si el autor ya es Contacto por `external_id`). |
| `whatsapp/models.py` → `ReglaComentario` | Regla comentario→DM: sesión, canal, keywords, media_id, respuesta_publica, mensaje_dm, etiqueta FK, activa, orden, usos/ultimo_uso. |
| `whatsapp/view_reglas_comentarios.py` | Acciones de reglas (crear, editar, pausar, borrar, cargar base, publicaciones del asistente) que le pasa Respuestas automáticas (`/respuestas-automaticas/`, `view_respuestas_automaticas.responder`). La lista por red que pintaba antes (`reglas_comentarios/listado.html`) era inalcanzable y se borró el 2026-12-08 (lote integrar_permisos_red); `instagram/view_reglas.py` y `facebook/view_reglas.py` solo redirigen. Una acción desconocida responde 400 «Acción no válida.». |
| `whatsapp/reglas_comentarios_base.py` | **Juego base de 9 reglas listas para editar** (precio, agendar, comprar, información, disponibilidad, envíos, ubicación/horarios, reclamo, cortesía) + las etiquetas que usan (`Interesado`, `Agenda`, `Soporte`). `crear_reglas_base(sesion, canal, request)` es **idempotente**: saltea por nombre, así se puede repulsar el botón sin duplicar ni pisar textos ya editados. **El orden del catálogo es lógica, no cosmética** — ver abajo. |
| `whatsapp/view_comentarios.py` | Vista función `comentariosView`: GET listado con filtros (criterio/estado/sesión) + POST acciones (`responder`, `ocultar`, `mostrar`, `enviar_dm`). Visibilidad por `sesiones_vista_completa`. |
| `meta/instagram.py` | Métodos nuevos de `InstagramService`: `responder_comentario`, `ocultar_comentario`, `enviar_dm_desde_comentario`. |
| `whatsapp/meta_social_webhook_view.py` | `_procesar_post_social` ahora recorre `entry[].changes[]` y con `field == 'comments'` llama `guardar_comentario_instagram(sesion, config, value)`. Ignora ecos (autor = `ig_user_id`) y duplicados. Desde 2026-07-19 las vistas `instagram_webhook`/`messenger_webhook` se excluyen del `ATOMIC_REQUESTS` global (`transaction.non_atomic_requests`), cada entry se procesa en su propio `transaction.atomic()` y la auditoría `EventoMetaRecibido` usa `crear_evento_log`/`guardar_evento_log` (transacción propia, tolerante a fallos): un query fallido ya no envenena la transacción de PostgreSQL ("current transaction is aborted") ni tumba la respuesta 200 a Meta. Los modelos `ConfigInstagram`/`ConfigMessenger`/`ConfigTikTok`/`EventoMetaRecibido`/`ComentarioSocial` requieren migraciones pendientes de generar/aplicar en producción. |
| `whatsapp/urls.py` | Ya NO expone `comentarios/` (eliminada 2026-07-09); las rutas de UI son `/instagram/comentarios/` y `/tiktok/comentarios/`. Los webhooks se movieron a su propia app: **`/instagram/webhook/`**, **`/tiktok/webhook/`** (`/facebook/webhook/` para Messenger). whatsapp conserva sólo los alias legacy deprecados `/whatsapp/instagram_webhook/` y `/whatsapp/tiktok_webhook/`. |
| `whatsapp/templates/whatsapp/comentarios/listado.html` + `static/css/whatsapp/comentarios_listado.css` | UI listado + modal responder/DM. |
| `templates/docs/conexion_instagram_tiktok.html` + `seguridad/docs/documentacion.py` | Hoja de documentación in-app: arquitectura, cómo sacar tokens IG (Page Access Token long-lived, ig_user_id, webhook `comments`), proceso TikTok. Slug `conectar-instagram-tiktok`. |

## Pendientes del developer

1. `makemigrations whatsapp` + `migrate` (modelo `ComentarioSocial`; 2026-07-14 agrega `ReglaComentario`).
2. En Meta App: suscribir el campo **`comments`** del producto Instagram (además de `messages`).
3. Registrar los módulos en el sidebar: correr `python manage.py seed_modulos` (desde 2026-07-09
   resetea todo el catálogo, recrea las secciones — incluidas Instagram y TikTok con sus
   `comentarios/` — y re-vincula los roles por URL).

## Diagnóstico de producción (2026-07-28)

Revisión del estado real en el servidor. Guardado acá porque el código estaba
correcto pero la extracción llevaba semanas sin capturar nada:

- **`ComentarioSocial` estaba vacío** (0 filas) pese a tener sesiones conectadas
  (`messenger` id 42 y `instagram` id 43).
- **Webhook de Facebook: la suscripción SIEMPRE estuvo activa.** Recibió 223
  eventos el 16/Jul (11:10–14:18) y nada más: **216 rechazados con 401 "Firma
  HMAC inválida"** (el caso de dos Meta Apps que documenta `meta/README.md` →
  `app_secrets_extra`) y 7 procesados; el 17/Jul nginx registró 62 × 500.
  Auditoría en `EventoMetaRecibido` (`tipo_evento='messenger:page'`).
  **Corrección (verificado por API el 2026-07-28):** en una primera lectura se
  concluyó que "Meta deshabilitó la suscripción tras los fallos". **Es falso.**
  `GET /{app_id}/subscriptions` devuelve `object=page, active=True`, callback
  `…/facebook/webhook/` y campos `feed,messages,messaging_postbacks`; y
  `GET /{page_id}/subscribed_apps` confirma la página suscrita. El silencio desde
  el 17/Jul se explica simplemente por **falta de actividad** en una página de
  prueba (`fan_count: 1`). Antes de culpar al webhook, confirmar con estos dos
  endpoints — el 401/500 en los logs no implica que Meta haya dado de baja nada.
- **Webhook de Instagram: faltaba la suscripción del objeto en la app (resuelto
  2026-07-28).** Cero eventos históricos, y la causa era concreta:
  `GET /{app_id}/subscriptions` **no listaba ningún objeto `instagram`** (solo
  `whatsapp_business_account`, `page` y `user`). Se creó por API con
  `POST /{app_id}/subscriptions` (`object=instagram`,
  `fields=comments,messages,messaging_postbacks`, callback
  `…/instagram/webhook/`, `verify_token` = `ConfigInstagram.webhook_verify_token`).
  Meta hizo el handshake al instante (GET desde `facebookplatform/1.0` → 200) y
  `webhook_verificado_en` quedó sellado. **La suscripción del webhook se puede
  crear por API, no hace falta el panel.** Instagram no necesita
  `POST /{ig_user_id}/subscribed_apps`: ese campo no existe en la versión actual,
  los eventos de IG viajan por la suscripción de la página vinculada.
- **Faltan scopes para leer comentarios de Facebook.** `debug_token` sobre el
  Page Access Token de la sesión 42 devuelve `pages_read_engagement`,
  `pages_show_list`, `pages_messaging`, `instagram_manage_comments`… pero **no**
  `pages_read_user_content` ni `pages_manage_engagement`. Por eso
  `GET /{post_id}/comments` responde `(#200) Missing Permissions` aunque el post
  reporte `comments_count: 3`. `pages_read_engagement` habilita leer el
  contenido **propio** de la página, NO los comentarios de terceros. Se corrige
  en el panel de Meta (agregar los scopes + reautorizar la página para emitir un
  token nuevo), no desde el código.
- Instagram sí tiene `instagram_manage_comments`: su lectura de comentarios
  responde OK. Su bloqueo era la suscripción faltante del objeto `instagram`
  (ver arriba), ya resuelta — el diagnóstico de la sesión 43 da **todo verde**.
  El único pendiente real quedó del lado de Facebook: los dos permisos.

**Chequeo de permisos en el diagnóstico (2026-07-28).** `diagnostico_social.py`
solo probaba `obtener_perfil()`, así que daba **"Conexión correcta"** con un
token que lee el perfil pero no los comentarios — así fue como Facebook pasó
semanas roto sin que el tablero lo notara. Ahora `_pasos_permisos(canal, token)`
agrega **un paso por capacidad** (`CAPACIDADES_SCOPES`): ver publicaciones, leer
comentarios, responder/ocultar, DMs. Los scopes se leen con
`scopes_del_token()` → `debug_token` de Graph, que necesita el **App Token**
(`app_id|app_secret`): `/me/permissions` solo sirve para tokens de USUARIO y
sobre un Page Token devuelve `(#100) nonexisting field (permissions)`.
Si `debug_token` no responde, `scopes_del_token()` devuelve un texto fijo y registra solo el tipo de la excepción:
el texto de `requests` trae la URL con el token de la página y el App Secret (2026-11-29, `meta/README.md`).
El `resumen` distingue ahora el caso intermedio ("Conecta, pero hay N función(es)
bloqueada(s): …"); `ok` sigue significando solo "la sesión conecta", para no
degradar el estado de una sesión sana por un permiso faltante.

Mapa de scope → capacidad (Facebook):
`pages_read_engagement` = ver las publicaciones **propias** de la página ·
`pages_read_user_content` = leer los comentarios **de terceros** ·
`pages_manage_engagement` = responder/ocultar · `pages_messaging` = DMs.
El error clásico es asumir que `pages_read_engagement` alcanza para comentarios:
no alcanza, y Graph solo lo dice al pedir el edge `/comments`.

**Dónde activar los permisos, dentro del producto (2026-07-28).** Un alert que
dice "falta X" sin decir dónde activarlo no le sirve al administrador. Ahora:
- `url_permisos_meta()` arma el deep-link a
  `developers.facebook.com/apps/<app_id>/app-review/permissions/` usando el App ID
  real de `get_meta_app_credentials()` (cae al listado de apps si no hay App ID).
- `COMO_ACTIVAR_PERMISOS` es el texto único con el camino (Revisión de la app →
  Permisos y funciones), la aclaración Acceso estándar vs avanzado (estándar
  alcanza para páginas propias) y el recordatorio de **reautorizar**: el Page
  Access Token conserva los permisos que tenía al emitirse.
- `_paso()` lleva `enlace` + `enlace_texto` como **campos aparte**: el JS de las
  pantallas de cuentas escapa todo con `escHtml`, así que un `<a>` embebido en
  `solucion` saldría como texto plano. Se renderiza en `.diag-enlace`
  (`static/stylenew/sesiones.css`, bump a `?v2.3` en ambos listados).
- El modal de comentarios muestra los mismos dos botones ("Permisos y funciones"
  y "Reconectar la página/cuenta") vía `data['url_permisos_meta']`.

**La guía de conexión de Facebook pedía permisos incompletos** — causa raíz de
todo esto. `facebook/cuentas/listado.html` listaba `pages_messaging`,
`pages_show_list`, `pages_manage_metadata` y `pages_manage_engagement`, **sin**
`pages_read_engagement` ni `pages_read_user_content`. Quien siguiera la guía
generaba un token que nunca podía leer comentarios. Ahora enumera los 6 con para
qué sirve cada uno, avisa del `(#200)` y agrega el paso de reautorizar al cambiar
permisos. La guía de Instagram ya estaba completa.

## Mejoras inspiradas en OpenReply (2026-10-21)

Se tomaron cuatro ideas de [OpenReply](https://github.com/diwenne/openreply) (MIT,
"ManyChat open source" para Instagram). Todo vive en `whatsapp/funciones_comentarios.py`
y aplica igual a Instagram y Facebook.

| Mejora | Cómo funciona | Dónde |
|---|---|---|
| **Respaldo cuando el webhook no avisa** | Meta no manda webhook de una parte de los comentarios (colapsados, cuentas nuevas o sin seguidores, filtrados). `reconciliar_comentarios_sesion(sesion, canal)` revisa las últimas 10 publicaciones (o la `media_id` fija de cada regla) y pasa por el motor los comentarios de las últimas 24h que no están en BD, no son de la propia cuenta y que la cuenta no respondió en el hilo. Tope de 30 acciones por sesión y corrida (rate limit de Graph, error 368). Lo que ya llegó por webhook se saltea por `comment_id` único. `payload_json.origen = 'reconciliador'`. | `cron_jobs/reconciliar_comentarios.py`, cada 10 min |
| **DM de apertura con botón** | Si la regla tiene `mensaje_apertura` + `boton_apertura` (+ `mensaje_dm`), la private reply es un *button template* con postback `regla:<regla_id>:<comentario_id>`. Al tocarlo, Meta manda `messaging[].postback` al webhook → `procesar_postback_regla` envía el `mensaje_dm` como DM normal (la ventana de 24h ya está abierta). Claim atómico sobre `ComentarioSocial.dm_entregado_en` contra reentregas y doble toque; si el envío falla se libera el claim. Si Meta rechaza el button template, cae al DM directo (Meta permite **una sola** private reply por comentario). | `meta/instagram.py::enviar_dm_boton_desde_comentario`, `meta_social_webhook_view._procesar_post_social` |
| **Disparo por DM y respuestas a historias** | Con `disparar_por_dm`, la misma keyword escrita por DM o como respuesta a una historia (Instagram las entrega como DM con `reply_to.story`) recibe el `mensaje_dm`. Hook en `procesar_mensaje.py` justo después de growth links: `procesar_reglas_dm(contacto, texto)` corta el pipeline con modo `regla_comentario_dm`. Solo reglas **con** keywords (una sin keywords se comería todos los DMs). Una vez cada 24h por contacto y regla (`estado_compartido.add`, en Redis: la ventana vale para todos los workers); si repite la palabra, contesta el agente. En DM se ignora `media_id`. | `funciones_comentarios.procesar_reglas_dm` |
| **Respuestas públicas que rotan** | `respuestas_publicas_extra` (una por línea) + `respuesta_publica`: `elegir_respuesta_publica` elige una al azar. Repetir siempre el mismo texto hace que Meta marque la cuenta como spam. | `ReglaComentario.lista_respuestas_publicas()` |

Las reglas base de precio, agendar, comprar e información traen 2 variantes cada una (`'variantes'` en `reglas_comentarios_base.py`). Como la carga saltea por nombre, las reglas base ya creadas no las reciben: se agregan a mano desde el formulario. No se activa `disparar_por_dm` en las reglas base: keywords sueltas como `vale` o `hay` atraparían DMs comunes ("vale, gracias").

**Personalización:** `{usuario}` en respuesta pública, apertura y DM se reemplaza por el
@username / nombre del autor (`personalizar()`); sin nombre se quita limpio (`¡Hola {usuario}!` → `¡Hola!`).

**Validaciones** (`view_reglas_comentarios._validar`): apertura y botón van juntos; con apertura
el `mensaje_dm` es obligatorio; apertura ≤ 640 chars y botón ≤ 20 (límites de Meta);
`disparar_por_dm` exige keywords.

**Campos nuevos — requieren `makemigrations whatsapp` + `migrate`:**
`ReglaComentario.respuestas_publicas_extra`, `mensaje_apertura`, `boton_apertura`,
`disparar_por_dm`; `ComentarioSocial.dm_entregado_en`.

**Requisito Meta para el botón:** el campo `messaging_postbacks` debe estar suscrito
(Instagram ya lo tiene: `comments,messages,messaging_postbacks`; la página de Facebook también).

### Segunda tanda: IA, exigir seguir, seguimiento y links (2026-10-21)

**Orden del motor** (`procesar_reglas_comentario`):
1. Reglas **con palabras clave**, en orden: gana la primera que coincide (`via_regla='palabra'`).
2. Si ninguna coincidió → **IA** entre las reglas con `intencion`
   (`agents_ai/ai_actions/comentarios_social.clasificar_comentario`, `via_regla='ia'`).
   Corre justo antes de la primera regla «para todos», así esa sigue siendo el último recurso.
3. Regla **sin keywords ni intención** = para todos (`via_regla='todos'`, ej. «Cortesía»).
   Ojo: una regla con intención y sin keywords ahora es **solo-IA**, ya no «para todos».

`ComentarioSocial.regla` + `via_regla` guardan qué regla se aplicó y cómo; la tabla de reglas
muestra usos, DMs, clics, % de clics y cuántas eligió la IA.

| Mejora | Cómo funciona |
|---|---|
| **Clasificación por IA** | Un LLM recibe el comentario y la lista `id: intención` y devuelve `{"regla_id", "confianza"}`; por debajo de 0.6 = ninguna. Temperatura 0, 60 tokens de salida, caché de 1h por (sesión, reglas, texto) — en un post viral "info" se paga una sola vez. Key: la del agente IA de la sesión (`es_default` primero) → `resolver_key_default(perfil)` → global. Sin key = sin IA, el motor sigue igual. Consumo en `ConsumoTokenIA` con `origen='comentario'`. Corre dentro del webhook (1–3 s). Las 8 reglas base traen `intencion` (Cortesía no: es el «para todos»). |
| **Exigir seguir** (solo Instagram) | `exigir_seguir` fuerza el DM con botón (si faltan los textos usa `TEXTO_APERTURA_SEGUIR`/`BOTON_SEGUIR`). Al tocar el botón, `procesar_postback_regla` llama `InstagramService.sigue_a_la_cuenta` (`GET /{igsid}?fields=is_user_follow_business`): `False` → reenvía el pedido con el mismo botón (`mensaje_no_sigue` o `TEXTO_NO_SIGUE`, dedupe 20 s contra reentregas con `estado_compartido.add` en Redis); `True` o `None` → entrega (falla abierto, como OpenReply). Facebook no expone el dato: `MessengerService.sigue_a_la_cuenta` devuelve `None` y la UI no muestra la opción. |
| **Seguimiento** | `mensaje_seguimiento` + `minutos_seguimiento` (1 a 1380). Se programa en `ComentarioSocial.seguimiento_en` al entregar el DM tras el botón y guarda `destinatario_dm` (el IGSID/PSID del postback; en Facebook difiere del ID del comentario). `cron_jobs/enviar_seguimientos_comentarios.py` (cada 5 min) → `enviar_seguimientos_pendientes()`: claim vaciando `seguimiento_en`, cancela si la persona escribió desde la entrega (`MensajeWhatsApp` con `remitente=<id>@s.whatsapp.net`) o si pasaron más de 23h. **Solo con DM con botón:** sin interacción Meta no permite un segundo mensaje (solo una private reply por comentario). |
| **Links rastreados** | Hasta 2 `EnlaceRastreado` por regla (texto ≤ 20, URL http/https). El Mensaje DM sale como button template con botones `web_url` a `/r/<codigo>/?c=<comentario>` (o `?k=<contacto>` en el disparo por DM). `view_enlaces_rastreados.enlaceRastreadoRedirectView` (pública, sin login) crea `ClicEnlaceRastreado`, suma `clics` y redirige. No cuenta robots de vista previa (`facebookexternalhit`, `facebot`, etc.). Con links, el Mensaje DM admite hasta 640 chars. Si Meta rechaza la plantilla, los links van en el texto. Editar la URL conserva código y clics. |

**Orden de la private reply** (`_enviar_dm_regla`, una sola por comentario): DM con botón
(apertura / exigir seguir) → DM con botones de link → DM de texto con links. Cada rechazo de Meta cae
al siguiente.

**Migraciones (ambas tandas):** `ReglaComentario.intencion`,
`exigir_seguir`, `mensaje_no_sigue`, `mensaje_seguimiento`, `minutos_seguimiento`;
`ComentarioSocial.regla`, `via_regla`, `destinatario_dm`, `seguimiento_en`, `seguimiento_enviado_en`;
modelos nuevos `EnlaceRastreado` y `ClicEnlaceRastreado` (`makemigrations whatsapp`); choice
`comentario` en `ConsumoTokenIA.origen` (`makemigrations crm`).
Generadas y aplicadas en el servidor el 2026-10-21 (`whatsapp.0071`, `crm.0067`). Como
`migrations/` está en `.gitignore`, en otro entorno hay que generarlas de nuevo.

### Tour guiado (2026-10-21)

Motor genérico `static/js/whatsapp/tour_guiado.js` sobre intro.js 2.9.3 (ya vendorizado en
`static/assets/plugins/intro.js/`) + estilos `static/css/whatsapp/tour_guiado.css`. Las
definiciones viven en el objeto `TOURS` del mismo archivo; cada paso apunta a un selector
y los pasos cuyo elemento no está visible se saltean solos (ej. canales desactivados).

- Un botón con `data-tour-iniciar="<tour>"` lo abre a mano.
- Con `data-tour-auto="<tour>"` se abre solo la primera vez que el botón está visible
  (al cargar la página o tras cualquier clic → sirve también para modales). Se recuerda en
  `localStorage` (`tour_visto_<tour>`); sin storage, no se auto-abre.

| Tour | Pantalla |
|---|---|
| `tablero_canales` / `tablero_redes` | Tablero de canales y sidebar "¿Cuál elijo?" del modal Nueva conexión (qué necesita cada red) |
| `cuentas_instagram` / `conectar_instagram` | `/instagram/sesiones/` y su modal de conexión, campo por campo |
| `cuentas_facebook` / `conectar_facebook` | `/facebook/sesiones/` y su modal |
| `reglas_comentarios` / `regla_form` | Listado de reglas y modal de la regla (botón "Guíame"): intención IA, exigir seguir, links y seguimiento incluidos |

Para sumar un tour: agregar la entrada en `TOURS`, marcar los elementos con `data-tour="…"`
(o usar ids existentes), poner el botón e incluir `introjs.min.css`, `tour_guiado.css`,
`intro.min.js` y `tour_guiado.js` en el template. El modal Bootstrap de reglas usa
`data-bs-focus="false"` para que el focus trap no le robe el foco a los botones del tour.

En celular (hasta 767 px) el recorrido es una hoja fija abajo (ancho completo menos 16 px, máximo
50vh con scroll, márgenes de zona segura) y pasa arriba si taparía el elemento. El propio motor
lleva el elemento justo debajo de la barra superior (dentro del modal mueve solo su contenedor),
salta los pasos cuyo elemento no se ve, usa botones de 44 px, una X para cerrar y cierra al tocar
el fondo. En todas las pantallas: Esc cierra solo el recorrido (no el modal de abajo), no se
muestran "Anterior" en el primer paso ni "Siguiente" en el último, y el resalte es un hueco con
sombra para que un elemento dentro de un modal fijo no quede tapado.

## El orden de las reglas base es lógica, no cosmética

`procesar_reglas_comentario` aplica **la primera regla que matchea**, así que el
campo `orden` decide qué intención gana. Dos trampas que ya se cayeron al armar
el catálogo de `reglas_comentarios_base.py`:

- **La regla sin keywords matchea TODO.** «Cortesía» va en orden 90, la última.
  Si subiera de posición taparía a las ocho anteriores y ningún comentario
  llegaría nunca a la regla de precio.

- **Lo específico va antes que lo genérico.** «Quiere agendar» (20) corre antes
  que «Quiere comprar» (30) porque *"quiero sacar turno"* es intención de agenda,
  no de compra. En la primera versión comprar tenía la keyword suelta `quiero` y
  se comía *"quiero sacar turno"*, *"quiero info"* y *"quiero saber el precio"*;
  se quitó y quedaron solo las formas explícitas (`lo quiero`, `quiero comprar`,
  `comprar`, `me interesa`…). Verificado con 15 comentarios reales.

- **El reclamo no responde en público a propósito** (`respuesta_publica` vacía).
  Contestar un reclamo en el hilo lo deja expuesto y suele escalar; se atiende
  solo por DM.

Al agregar una regla nueva al catálogo, ubicarla por especificidad y comprobar
que sus keywords no sean frases de intenciones más precisas que vengan
después. Desde el 2026-12-10 las palabras coinciden enteras (`palabra_en_texto`):
«vale» ya no se activa con «Valeria» ni «hay» con «playa»; los plurales van
como palabra aparte (el catálogo ya trae «precio, precios»).

## Limitaciones conocidas

- **Reacciones: no se extraen.** Lo único que existe es el contador agregado que
  se lee al pintar la grilla (`reactions.summary(true).limit(0)` en Facebook,
  `like_count` en Instagram). No hay ingesta de eventos de reacción, no se
  guarda quién reaccionó ni con qué emoji, y el webhook de Messenger descarta
  explícitamente los eventos `reaction` (`meta_social_webhook_view.py`). Un
  inbox de reacciones equivalente al de comentarios está sin construir.
- `fecha_comentario` se estampa con `timezone.now()` al recibir el webhook de
  **Instagram** (el value de Meta no trae timestamp del comentario). El webhook
  de Facebook y el sync desde la grilla sí traen fecha real — ver nota de
  timezone abajo.
- **Fechas y `USE_TZ=False` (fix 2026-07-28).** El proyecto guarda datetimes
  naive en hora local, pero Graph entrega siempre UTC (epoch en el webhook de
  Facebook, `...+0000` en el sync). Guardar ese aware tal cual dejaba
  `fecha_comentario` **5 horas adelantada**. Ahora ambos caminos pasan por
  `funciones_comentarios._fecha_convencion_proyecto()`, que convierte a naive
  local con `timezone.make_naive()` cuando `USE_TZ=False` y deja el aware intacto
  cuando es `True`. Al tocar ingesta de fechas de Meta, usar ese helper.
- **Respuestas anidadas de Instagram (fix 2026-07-28).** El edge
  `/{media_id}/comments` de IG solo devuelve comentarios de primer nivel, pero el
  `comments_count` del media SÍ cuenta las respuestas — la grilla decía "8
  comentarios" y el modal mostraba 5. `InstagramService.listar_comentarios_publicacion`
  ahora pide la arista `replies{...}` y aplana padre + respuestas en una sola
  lista, poniendo `parent_id` del padre en cada respuesta. Es el equivalente al
  `filter=stream` que `MessengerService` ya usaba para páginas de Facebook.
- **El fallo de sync ya no es mudo (fix 2026-07-28).**
  `sincronizar_comentarios_publicacion` devuelve `(creados, error)` en vez de
  solo el conteo; el error sale traducido por `diagnostico_social._causa_graph()`
  y `view_publicaciones_social` lo pasa al partial `_comentarios_post.html`
  (rama `{% elif error_sync %}`) de ambos canales. Antes, un token sin permisos
  dejaba el modal vacío con el mismo copy que "no hay comentarios".
- El DM privado saliente no se persiste como `MensajeWhatsApp` (no existe conversación aún); la conversación nace cuando el autor responde. Lo mismo para el DM que sale al tocar el botón de apertura.
- El respaldo (`reconciliar_comentarios.py`) solo ve lo que devuelve Graph: los comentarios que Instagram oculta con "Palabras ocultas" / filtro de spam pueden no aparecer nunca.
- `ConfigInstagram` se crea manualmente (admin) — no hay UI de conexión IG todavía.

## Apps por canal (construido 2026-07-08)

El usuario pidió control por canal estilo "app whatsapp". Se crearon **apps Django de
capa de control** (`instagram/`, `tiktok/`) que NO duplican modelos: reusan
`SesionWhatsApp`/`ConversacionWhatsApp`/`ComentarioSocial` de `whatsapp/` filtrando por
`proveedor`/`canal`. Registradas en `INSTALLED_APPS` y en `urls_sistema` de `fastchatdj/urls.py`.

| URL | Vista | Qué hace |
|---|---|---|
| `/instagram/sesiones/` (antes `cuentas/`) | `instagram/view_cuentas.py` | Conectar sesión IG: cards estilo tablero WhatsApp y un solo botón, "Conectar con Facebook" (login de Meta). La ventana con token, sin lista de redes desde el 2026-12-06, es solo del administrador de la plataforma; acción `autodetectar` (con el token extrae page_id/ig_user_id/username vía `/me/accounts`), probar conexión, activar/suspender, eliminar (soft). Crea `SesionWhatsApp(proveedor='instagram', session_id='instagram-<ig_user_id>')` + `ConfigInstagram`. |
| `/instagram/conversaciones/` | `instagram/view_conversaciones.py` | Inbox en vivo acotado a IG con template propio `instagram/conversaciones/listado.html` (2026-07-09; ver `.ai/docs/conversaciones.md` § "Tema y template por canal"). |
| `/instagram/comentarios/` | wrapper de `whatsapp.view_comentarios.comentariosView(canal_fijo='instagram')` | Inbox comentarios solo IG. |
| `/instagram/publicaciones/` | `instagram/view_posts.py` | Grilla en vivo (`InstagramService.listar_publicaciones`) con likes/comentarios + conteo de comentarios nuevos en CRM por `media_id`. Modal de moderación tipo post por publicación (`action=comentarios_post`, partial `_comentarios_post.html`): responder/ocultar/mostrar/DM sin salir de la grilla (POST delega en `_procesar_accion` del inbox de comentarios). |
| `/publicaciones/<todas\|instagram\|facebook>/<segmento>/` | `whatsapp/view_publicaciones_unificadas.py` | Las publicaciones de todas las redes y cuentas en una lista compacta, por segmento (§ Publicaciones en un solo lugar). Solo lectura: publicar y moderar siguen en la pantalla por red. |
| `/tiktok/sesiones/` (antes `cuentas/`) | `tiktok/view_cuentas.py` | Cuentas Business antiguas pre-registradas a mano: diagnóstico, pausa y baja, con un solo botón "Conectar TikTok" hacia el OAuth (`/tiktok/oauth/inicio/`). El pre-registro manual y el banner beta se quitaron el 2026-12-06. |
| `/tiktok/conversaciones/` | `tiktok/view_conversaciones.py` | Inbox en vivo acotado a TikTok con template propio `tiktok/conversaciones/listado.html` (vacío hasta aprobar API). |
| `/tiktok/comentarios/` | wrapper `canal_fijo='tiktok'` | Inbox comentarios TikTok (fase 2). |

Cambios de soporte: `PROVEEDORES_SESION` += `tiktok`, property `es_tiktok`, modelo
`ConfigTikTok` (OneToOne, tokens OAuth + refresh). URLs renombradas de `cuentas/` a
`sesiones/` el 2026-07-08; el seed de módulos usa las nuevas.

### Tablero "Canales conectados" multicanal (2026-07-09)

- Las cards de sesiones IG/TikTok en `whatsapp/templates/whatsapp/sesiones/_card.html` son de
  primera clase: avatar/badge por canal, `@username` desde `config_instagram`/`config_tiktok`
  (agregados al `select_related` del tablero en `view_sesiones.py`), kebab con links al canal
  (gestionar/conversaciones/comentarios/publicaciones) + "Usuarios asignables", footer con
  Conversaciones y Gestionar per-canal. El toggle activo/pausada funciona (handler genérico).
- El modal "Nueva conexión" ya no redirige ni muestra "próximamente" para IG/TikTok: los botones
  del sidebar usan `data-canal` y abren panes con guía paso a paso
  (`_pane_instagram.html`, `_pane_tiktok.html`) + botón a `/instagram/sesiones/` y
  `/tiktok/sesiones/`. CSS nuevo: `static/css/whatsapp/tablero_canales.css`.
- **2026-11-27, paso "Conectar una red"**: el modal ya no tiene barra lateral. Primero se elige la red
  en 7 tarjetas (`_elegir_red.html`, datos de `seguridad/redes.py` vía `opciones_conectar`, mismo orden
  y nombres que todas las ventanas de conexión: WhatsApp API oficial, WhatsApp QR (Baileys), Facebook,
  Instagram, TikTok, LinkedIn y YouTube) y después se abre el panel de esa red, con "Elegir otra red"
  para volver. Detalle en `.ai/docs/funcionalidades.md` (Sesiones) y la matriz en
  `.ai/docs/redes_capacidades.md`.
- Los forms de cuentas IG/TikTok (`instagram/.../cuentas/listado.html`,
  `tiktok/.../cuentas/listado.html`) tienen un `<details class="guia-inline">` con los pasos
  detallados para obtener credenciales, condensados de la hoja `conectar-instagram-tiktok`.

Doc de servicios Meta: `meta/README.md` (para qué es cada archivo del paquete).

## Completado en segunda pasada (2026-07-08)

- **Modo híbrido implementado**: `MODOS_BOT` += `hibrido`; en `procesar_mensaje.py` la rama
  tradicional ahora acepta `('tradicional', 'hibrido')` — si el motor no maneja el mensaje y el
  modo es híbrido, se traza `hibrido_fallback_ia` y la ejecución cae al pipeline IA normal.
  Tradicional puro sigue cortando sin IA.
- **Agentes IA — uso por sesión/canal**: el listado de agentes (`crm/view_mientrenamiento.py`,
  GET final) anota `num_sesiones` y `sesiones_uso` (nombre + canal) por agente; la tarjeta en
  `crm/templates/crm/entrenamiento/form.html` muestra "En N sesiones" + badges de canal.
- **TikTok pre-construido**: webhook `tiktok/webhook_view.py` en
  **`/tiktok/webhook/`** (GET challenge + verify token de ConfigTikTok; POST →
  `process_incoming_message`), sender `tiktok/servicio.py::TikTokService` enchufado en
  `get_whatsapp_service`, `tiktok` agregado a `CANALES_ORIGEN` y property `atendida_por_tiktok`.
  Falta solo: aprobación beta, OAuth y validar shapes contra sandbox.
- **Docs cliente/admin**: la hoja in-app `conectar-instagram-tiktok` ahora incluye "Cómo usar el
  canal día a día" (pantallas por app + modos de bot) y "Checklist del administrador" (switches
  de canal, credenciales Meta, extraer URLs/roles, webhook, trámite TikTok).

## Publicaciones en un solo lugar (2026-11-26)

Pedido del dueño al aprobar la bandeja única: «así mismo para post», con la misma prioridad de «ver todo
en un solo lugar y de ahí segmentar», y después «para reels, videos e historias … sus propios segmentos
agrupados». Es la fila "Publicaciones" de la tabla de unificación de `.ai/docs/conversaciones.md`.

**Rutas** (`fastchatdj/urls.py` → `whatsapp/view_publicaciones_unificadas.py::publicacionesUnificadasView`;
catálogo, datos y permisos en `whatsapp/publicaciones_unificadas.py`):
- `/publicaciones/`: lleva a `/publicaciones/todas/` si el rol abre dos o más redes con cuentas y, si abre
  una, a esa red. Sin ninguna, pantalla vacía: "Aún no hay publicaciones para mostrar" (con "Conectar
  redes" si el rol abre `/whatsapp/sesiones/`) o "Tu rol no tiene acceso a estas publicaciones" si tiene
  cuentas en redes cuya pantalla su rol no abre.
- `/publicaciones/<todas|instagram|facebook>/<segmento>/`, con segmento `publicaciones` (por defecto, sin
  ponerlo en la ruta), `reels`, `videos` o `historias`. TikTok no tiene pantalla de publicaciones ni API para
  leerlas: no aparece. YouTube todavía no está integrado: no tiene ruta y solo se ve como chip
  "Próximamente" (ver "YouTube" más abajo). "Todas" con una sola red vuelve a la raíz.
- Filtros GET: `cuenta=<id>`, `comentarios=nuevos` (con comentarios en estado `nuevo` en el CRM), `periodo`
  (`7`, `30` o `90` días), `orden` (§ Lista compacta, más abajo) y `page` (24 por página); `actualizar=1` vuelve a
  pedir las publicaciones a Meta. Las redirecciones de corrección conservan solo `cuenta`, `comentarios`,
  `periodo` y `orden`, y las que pasan por la raíz llevan el segmento como
  `?segmento=` (por ejemplo, `/publicaciones/todas/reels/` con una sola red termina en
  `/publicaciones/instagram/reels/`). No hay estados de publicación: el modelo no los tiene.
- **Entrada estable por cuenta**: `/publicaciones/?cuenta=<id de SesionWhatsApp>` redirige a
  `/publicaciones/<red>/?cuenta=<id>`. Una cuenta ajena, inexistente, de una red que el rol no abre o que no
  es un número (`?cuenta=²`, `0`, negativo o fuera de rango) muestra la misma pantalla vacía, "Esa cuenta no
  está entre las tuyas", sin revelar si existe. Lo mismo si `?cuenta=` no es de las redes de la vista.
- Solo GET (otro método responde 405). Publicar y moderar siguen en las pantallas por red, que no cambian.

**Segmentos por tipo de contenido** (pestañas Publicaciones, Reels, Videos, Historias; `clasificar`). Cada
segmento junta todas las redes de la vista, con los mismos chips de red y el mismo selector de cuenta. El
tipo sale solo de lo que entrega Graph:
- Instagram (`GET /{ig_user_id}/media` con `media_product_type` además de `media_type`): FEED con IMAGE o
  CAROUSEL_ALBUM → Publicaciones; REELS → Reels; VIDEO del feed (o sin superficie) → Videos; STORY →
  Historias (hoy no llega: `/media` no entrega historias); AD → no se muestra. La vista pide el campo con
  `InstagramService.listar_publicaciones(..., campos_extra=('media_product_type',))`; la pantalla por red y
  el reconciliador de comentarios siguen pidiendo los campos de siempre. Si Graph rechazara el campo
  (código 100), la vista reintenta con los de siempre y, sin superficie, un video va a Videos aunque sea un
  reel. `MessengerService.listar_publicaciones` acepta `campos_extra` por compatibilidad y no lo usa.
- Facebook (`GET /{page_id}/posts`, normalizado por `MessengerService`): solo dice si la publicación tiene
  imagen o es solo texto, sin distinguir fotos, videos ni reels. Todo va a Publicaciones y el formato de una
  publicación con imagen queda sin nombre ("Publicación"), para no llamar imagen a un video.
- Las pestañas se ven siempre, con el total de lo cargado con los filtros puestos, para que la navegación
  no salte al cambiar de cuenta. Una pestaña vacía dice "No hay reels entre las 25 publicaciones más
  recientes de tus cuentas". Si ninguna red de la vista entrega ese tipo hoy, la pestaña dice
  "Próximamente" y su página (`_proximamente.html`) lo explica y muestra, con la misma insignia de las
  tarjetas, qué redes de la vista lo tendrán ("Llegarán desde:", según `SEGMENTOS_PREVISTOS`): Historias
  siempre, con Instagram y Facebook (o solo la red de la vista); Reels y Videos en la vista de Facebook, con
  Facebook. En "Todas", Reels y Videos avisan "Facebook todavía no entrega reels: aquí solo aparecen los de
  Instagram." Un chip de red conserva el segmento si esa red lo entrega; si no, lleva a Publicaciones.
- Lo que haría falta para lo que hoy dice "Próximamente":
  - Historias de Instagram y Facebook: Graph las entrega solo mientras están activas (24 h) por
    `GET /{ig_user_id}/stories` y `GET /{page_id}/stories`. Hay que guardarlas: un modelo nuevo (con
    migración) para publicaciones o historias, un cron cada hora que las copie mientras viven y, para
    métricas, el webhook `story_insights` de Instagram (y `instagram_manage_insights`).
    Las respuestas por mensaje a cada historia se cuentan en su tarjeta, con enlace al chat (2026-12-04,
    `anotar_respuestas_historia`; detalle en `conversaciones.md`, «Respuestas y menciones de historias en el chat»).
  - Reels y videos de páginas de Facebook: pedir y probar con un token real `attachments{media_type,type}`
    en `/{page_id}/posts`, o los edges `/{page_id}/video_reels` y `/{page_id}/videos`, como `campos_extra`
    para no tocar lo que pide la pantalla por red.
  - TikTok: su API de mensajería no lista videos; hace falta la Display API (`video.list`), que es otra
    aprobación y otro token.

**YouTube (integrado el 2026-11-27)**. Pedido del dueño: «Y los videos de YouTube cuentan como post». Ya no es
"próximamente": `youtube` está en `REDES`, `PROVEEDOR_DE_RED` y `CONFIG_DE_RED` (`config_oauth`) y en la ruta, y lo
concede su llave `/publicaciones/youtube/` (regla B1). `youtube/servicio.py` responde con el contrato de
`listar_publicaciones` (`id`, `caption` = título, `media_type` VIDEO, `media_product_type`, `thumbnail_url`,
`permalink`, `timestamp` sin fracciones, `like_count`, `comments_count`) por 3 unidades de cuota por carga
(`playlistItems.list`, `videos.list` y, si falta la lista de subidas guardada, `channels.list`).
- Shorts: la Data API no los marca. Se aplica la regla publicada por YouTube (Ayuda 15424877): video cuadrado o
  vertical de hasta 3 minutos subido desde el 15-oct-2024 (antes, hasta 60 s), con la duración de `contentDetails`
  y la orientación de `fileDetails` (solo el dueño) o del reproductor (`player.embedWidth/embedHeight`). SHORTS va
  a Reels con el formato "Short"; el resto, a Videos. Sin orientación conocida va a Videos.
- Insignia `pub-insignia-youtube` con texto blanco sobre `#cc0000` (5,9:1); el rojo `#ff0000` (4,0:1 con blanco)
  solo en el ícono del chip. LinkedIn: `#0a66c2` en ícono e insignia (5,7:1).
- Una vista solo de YouTube entra por Videos; `/publicaciones/youtube/publicaciones/` (segmento que YouTube no
  tiene ni tendrá) redirige a Videos. Detalle de la integración: `.ai/docs/linkedin_youtube.md`.

**Permisos** (regla B1 de la bandeja): cada red la concede su llave integrada `/publicaciones/<red>/`
(`url_publicaciones_red`; desde el 2026-12-08, ver `.ai/docs/conversaciones.md` § Llaves de red integradas):
`redes_abiertas` usa `bandeja.puede_abrir` sobre `bandeja.rutas_del_usuario`, la misma regla de prefijo de
`secure_module` salvo que la entrada `/publicaciones/` no concede ninguna red, y la vista corre detrás de
`bandeja.con_guardia` con la llave de la primera red que muestra. Las URLs por red de antes (`/<red>/publicaciones/`)
solo redirigen con 302 (`redirigir_desde_red`, con `?cuenta=` solo si es un número); la grilla por red de Instagram y
Facebook (`view_publicaciones_social.publicacionesSocialView`) se borró: sus publicaciones, métricas y comentarios
están aquí, y publicar se hace con «Nueva publicación» (Planificador); su formulario rápido (`publicar_post`) no se portó.
Lo que hacía al cargar sí: por cada cuenta de Instagram o Facebook (nunca por publicación), con un error de Meta
`al_fallar_meta` registra el fallo de permisos (solo si el resultado es nuevo, no de la caché), deja la cuenta en
«desconectado» si el token cayó (código 190, `marcar_reconexion`) y pinta «Volver a conectar» si el rol abre las
cuentas de la red; con respuesta, `reactivar_si_responde`. El error se guarda en la caché solo como código, subcódigo,
tipo y mensaje (`error_meta`) y la frase se arma en el idioma de quien mira. Facebook muestra las vistas (o el alcance)
y los clics que ya trae el mismo pedido (`_vistas`, `clics` en la tarjeta). YouTube y LinkedIn conservan su
formulario en `/publicaciones/<red>/nueva/` (`FORMULARIOS`, botón en la barra junto a «Nueva publicación»). La entrada `/publicaciones/`
solo abre el menú y la pantalla vacía. Los segmentos no cambian permisos: en cualquier segmento, una red que
el rol no abre no se pide a Meta ni aparece en chips, filtros, totales ni "Nueva publicación". Los enlaces
de cada tarjeta también respetan la regla: Comentarios solo si el rol abre `/<red>/comentarios/` y Reglas
solo si abre `/<red>/reglas-comentarios/` y la cuenta es suya (la pantalla de reglas solo lista las del
dueño, `sesion__usuario=request.user`).

**Alcance de datos**: el de la pantalla por red, `permisos_sesion.sesiones_vista_completa` (dueño o
supervisor de la cuenta; el superusuario ve todas las organizaciones, igual que antes) filtrado a
proveedores `instagram` y `messenger`. Un asesor no ve publicaciones, igual que antes.

**Cómo se arman los datos** (las publicaciones no se guardan en la base):
- Una consulta trae las cuentas de las redes de la vista (solo id, nombre, proveedor, `session_id` y dueño),
  ordenadas por nombre. Tope de `MAX_CUENTAS` = 12 por carga; con más, un aviso pide elegir una cuenta.
- Por cada cuenta, `listar_publicaciones` del servicio de su red (las `LIMITE_POR_CUENTA` = 25 más
  recientes, lo mismo que la pantalla por red). Lo guardado está en Redis
  (`whatsapp.estado_compartido`, clave `publicaciones_unificadas:<red>:<id>:<session_id>`) durante
  `TTL_CACHE` = 300 s, o 60 s si fue un error, y lo ven todos los procesos: paginar, filtrar o cambiar de
  segmento no vuelve a llamar a Meta. Solo para lo que falta se carga la configuración de Graph de esas
  cuentas (una consulta) y se pide en paralelo, hasta `HILOS` = 6 a la vez, con el servicio atado a esa
  configuración (`_servicio`): los hilos no tocan la base. Aun así, cada hilo cierra al terminar su
  conexión a la base (`connection.close()` fuera de transacción), por si algún camino llegara a abrirla.
- La página espera como mucho `PLAZO_SEG` = 12 s. Lo que no llegó sale como "Meta no respondió a tiempo" y
  su hilo lo guarda en Redis al terminar, para la próxima carga; la cola no se cancela, así que todas las
  cuentas pedidas terminan guardadas. Mientras una cuenta se está pidiendo queda una marca
  `<clave>:en_curso` en Redis (`estado_compartido.add`, `EN_CURSO_SEG` = 90 s): otra carga, de cualquier
  proceso, no la vuelve a pedir y la muestra como "no respondió a tiempo" hasta que llegue. Así recargar
  durante una caída de Meta no suma hilos ni llamadas.
- `actualizar=1` ignora lo guardado solo si tiene más de `MINIMO_ACTUALIZAR_SEG` = 30 s, así un enlace no
  puede disparar llamadas a Meta sin freno.
- Una cuenta que falla no tumba las demás: aparece en un aviso con la causa de
  `diagnostico_social._causa_graph` (solo la causa, en español; un código desconocido dice "Meta no entregó
  las publicaciones de esta cuenta") y "Revisar la cuenta" si el rol abre `/<red>/sesiones/`. En Redis solo
  se guarda esa causa, nunca el error crudo (un error de red puede traer la URL con el token).
- Comentarios del CRM (total y nuevos por publicación) y reglas propias de cada publicación
  (`ReglaComentario.media_id`): una consulta agrupada cada una sobre lo cargado.
- Se clasifican, se mezclan y se ordenan por fecha en memoria (`timestamp` de Graph con la convención del
  proyecto, naive en hora local) y se paginan con `Paginator`.
- Consultas por carga, aparte de `addData`: permisos del rol (1, se guarda en el usuario), redes con
  cuentas (1), cuentas (1), configuración de las que faltan en Redis (0 o 1), comentarios (1) y reglas (0 o
  1). Ninguna por cuenta ni por publicación.

**Pantalla** (`whatsapp/templates/whatsapp/publicaciones/`: `listado.html`, `vacio.html`, `_barra.html`,
`_segmentos.html`, `_tarjeta.html`, `_proximamente.html`):
- Va en el layout del panel (`base.html`, Bootstrap 5 de `static/assets_riz`), como Comentarios y como las
  pantallas por red, porque es una pantalla de la sección Contenido con menú lateral, no del espacio de
  chat. Componentes del panel: `card`, `form-select`, `btn-primary`, `nav nav-pills`, `dropdown`,
  `pagination`. Las acciones secundarias (Actualizar, Filtrar, Reglas, Más opciones) usan `pub-boton-sec`
  (variables de Bootstrap con el color del texto), porque `btn-outline-secondary` (`#95a0c5`) no llega a
  4,5:1 y `btn-outline-primary` (`#0d6efd` fijo) baja a 3,6:1 en el tema oscuro.
- Barra: chips "Todas" (con dos o más redes) y uno por red que el rol abre con cuentas, con su ícono en su
  color, y al final "YouTube · Próximamente" sin enlace; con una sola red, su nombre. Sin contadores: el
  número de comentarios nuevos de toda la red no coincidía con lo cargado. Al lado, "Actualizar" y "Nueva publicación" (lleva a la pantalla por red, con la
  cuenta filtrada si es de esa red; con varias redes es un menú). Debajo, los filtros Cuenta y Comentarios
  ("Con comentarios nuevos (N)", N contado sobre lo cargado del segmento), que se envían solos al cambiar
  (`static/js/whatsapp/bandeja.js`, el mismo de la bandeja) y con "Filtrar". Al pulsar, la barra y las
  pestañas se atenúan (`.is-cargando`, reglas propias en `publicaciones.css`).
- Pestañas de segmento (`nav-pills`) entre la barra y la grilla; en el celular, dos por fila.
- Tarjeta (la misma en Publicaciones, Reels y Videos): miniatura (en video y reel, `thumbnail_url`; en
  Facebook sin imagen, el texto en su lugar); sobre ella, arriba a la izquierda, la insignia de la red
  (`pub-insignia`: ícono y nombre, fondo del color de la red y texto blanco; también en las tarjetas de solo
  texto y en la página de "Próximamente"), abajo a la izquierda el formato (Imagen, Carrusel, Reel, Short,
  Video, Texto o Publicación) y arriba a la derecha "N nuevos" si hay comentarios nuevos;
  debajo, cuenta, fecha, texto (tres líneas), contadores que Graph devuelva (me gusta o reacciones, comentarios,
  veces compartida) y acciones, en el mismo orden en que se ven: Comentarios (N en el CRM) →
  `/comentarios/<red>/?criterio=<media_id>&sesion=<id>`; "Más opciones" con "Abrir en la pantalla de <red>"
  (`/<red>/publicaciones/?cuenta=<id>`) y "Ver en <red>" (enlace público); y debajo Reglas (N propias) →
  `/<red>/reglas-comentarios/?criterio=<media_id>` o, sin reglas propias, la pantalla de reglas. Sin permiso
  de comentarios, Reglas pasa al primer lugar; sin ninguno de los dos, "Pantalla de <red>". Solo se pintan
  URL `https://` de Graph.
- `static/css/whatsapp/publicaciones.css`: colores solo por variable (`--bs-primary`, `--bs-primary-rgb`,
  `--bs-body-color-rgb`, `--bs-border-color`, `--bs-secondary-bg`, `--bs-tertiary-bg`,
  `--bs-emphasis-color`), así siguen el primario y el secundario que configure cada organización. Los
  colores de Instagram, Facebook y YouTube van solo en la identificación de la red: íconos
  (`--pub-instagram`, `--pub-facebook`, `--pub-youtube`) e insignia (`--pub-instagram-fondo` `#c13584`,
  5,1:1 con blanco; `--pub-facebook-fondo` `#0866ff`, 4,8:1; `--pub-youtube-fondo` `#cc0000`, 5,9:1). Son colores sólidos: el degradado de Instagram no da 4,5:1 con
  texto blanco en sus tonos claros (amarillo 1,4:1, naranja 2,6:1) y el azul clásico de Facebook `#1877f2`
  da 4,2:1. Botones y acentos siguen con `--bs-primary`; no hay verde. Texto secundario con `rgba(var(--bs-body-color-rgb), .78)` (el `--bs-secondary-color` de la
  plantilla no llega a 4,5:1), objetivos de 44 px, campos de 16 px y tarjetas sin borde, como las de la
  plantilla.

**Pantalla de reglas**: `whatsapp/view_reglas_comentarios.py` busca con `?criterio=` también el
`media_id` exacto, así "Reglas (N)" abre solo las reglas de esa publicación.

**Menú** (`scripts/unificar_menu_publicaciones.py`; por defecto solo muestra el plan): crea o reactiva
`/publicaciones/` "Publicaciones" (orden 0) y se lo da a cada rol con alguna pantalla de publicaciones por
red activa. Solo abre el menú y la raíz, así que nadie gana permisos. Saca las dos pantallas por red de toda
sección activa, sin desactivarlas ni quitarlas de los roles (siguen en uso desde cada tarjeta y "Nueva
publicación"), y pone la entrada en la sección que ya la tenga o en la que más pantallas por red tenía (en
producción, "Publicación"; si no hay, usa o crea "Publicación"). Correrlo dos veces no cambia nada.
`--aplicar` exige reiniciar antes (comprueba que `/publicaciones/` resuelva a la vista), recalcula el plan
dentro de la transacción y escribe el respaldo de una vez (archivo temporal y `os.replace`) antes de
confirmarla, en `/home/fastchat/respaldos/menu/menu_publicaciones_respaldo_<fecha>.json`, marcado `aplicado`
con el id de la entrada y de la sección creada, si hubo. `--revertir <respaldo>` deshace solo lo suyo:
busca la entrada por id, la quita de los roles y secciones donde la puso, devuelve las pantallas por red a
sus secciones, deja la entrada con el estado de antes (no toca nombres ni órdenes cambiados después) y avisa
en vez de desactivar si la sección que creó tiene entradas nuevas o si una sección quedó inactiva. Es
independiente del script de la bandeja; para deshacer varios, en orden inverso al de aplicación, y siempre
**antes** de volver atrás el código (sin la vista, la entrada daría 404). `seed_modulos` lleva
`/publicaciones/` en Contenido y las dos por red en `FUERA_DEL_MENU`; `seguridad/tests.py` exige que
coincidan con `ANTERIORES` del script. `/publicaciones/` es genérica para el menú por redes
(`etapas.red_de_url` da None) y va en Contenido. El inicio del cliente no cambia: sigue enlazando las
pantallas de publicaciones por red.

Menú por tipo (2026-11-27, `.ai/docs/perfiles.md` §8): la sección Contenido lleva Publicaciones y los accesos
Reels, Videos e Historias (`/publicaciones/todas/reels|videos|historias/`, `etapas.ENTRADAS_CONTENIDO`), que
`scripts/reagrupar_menu_por_tipo.py` crea y da solo a los roles con `/publicaciones/`: no abren nada nuevo, porque la
vista sigue pidiendo la pantalla por red de cada red. En el perfil Normal cada acceso se ve solo si el equipo tiene
una red que entregue ese tipo (`SEGMENTOS_DE_RED`) y en una pantalla de un tipo se marca su acceso, no
"Publicaciones".

**Pruebas** (sin base de datos ni red): `whatsapp/test_publicaciones_unificadas.py` (clasificación por
tipo, YouTube preparado sin ruta ni permisos, redes de "Próximamente" con su insignia, B1 y alcance por
equipo en cada segmento, cuenta ajena o rara, redirecciones, consultas acotadas con 2
y 8 cuentas de 25 publicaciones, Redis compartido, freno de `actualizar`, plazo total, error sin texto
crudo, servicio atado a la configuración, cierre de la conexión de cada hilo, token enmascarado en errores de
red, y los `fields` que piden la pantalla por red y el reconciliador de comentarios comparados con los de antes
del parche, plantillas y reglas de CSS)
y `scripts/test_unificar_menu_publicaciones.py` (plan, aplicar, dos veces, revertir, respaldo dentro de la
transacción, pantallas inactivas, entrada por id), más `seguridad/tests.py`. Mismo comando que la bandeja:
`correr_pruebas.py whatsapp.test_publicaciones_unificadas scripts.test_unificar_menu_publicaciones seguridad.tests`.

### YouTube y LinkedIn en la vista unificada (2026-11-27)

`REDES` de `whatsapp/publicaciones_unificadas.py` suma `youtube` y `linkedin` (cuentas por OAuth,
`ConfigOAuthRed`); `REDES_PROXIMAS` queda vacío. Sus servicios (`youtube/servicio.py`, `linkedin/servicio.py`)
cumplen el mismo contrato de `listar_publicaciones` y devuelven errores ya en español (`causa_error(error, red)`
los deja pasar). El token se renueva en el hilo de la petición (`_con_token`) antes de los hilos de consulta.
Clasificación: YouTube SHORTS → Reels y el resto → Videos; LinkedIn VIDEO → Videos y el resto → Publicaciones.
Una vista solo de YouTube entra por Videos (`segmento_inicial`) y no se muestran las pestañas que ninguna red de la
vista tiene ni tendrá (`segmento_existe`). Cada tarjeta lleva a `/comentarios/<red>/?cuenta=&publicacion=`
(comentarios en vivo, no `ComentarioSocial`). Colores: YouTube `#ff0000`/`#cc0000`, LinkedIn `#0a66c2`. Detalle:
`.ai/docs/linkedin_youtube.md`.

## Asistente de 3 pasos "Crear respuesta automática" (2026-11-27)

Botón principal de `/instagram/reglas-comentarios/` y `/facebook/reglas-comentarios/` (también en la fila vacía) y opción "Crear respuesta automática" en el menú de cada tarjeta de Publicaciones (`url_asistente`, solo cuentas propias y sin historias; abre el asistente con la cuenta y la publicación ya elegidas por `?asistente=1&cuenta=<id>&publicacion=<id>`). No agrega campos ni migraciones: crea una `ReglaComentario` y, si hay botón, un `EnlaceRastreado` con la acción `add` de siempre (`asistente=1`).

| Pieza | Dónde |
|---|---|
| Plantillas listas (Envío de enlace, Lista de precios, Sorteo, Agendar una cita) y límites de Meta en texto | `whatsapp/asistente_reglas.py` (precios y cita parten de `reglas_comentarios_base.py`) |
| Publicaciones del paso 1 | `GET ?action=publicaciones&sesion_id=<id>` en `view_reglas_comentarios.py`: solo cuentas del usuario y de esa red; usa el caché de `publicaciones_unificadas.publicaciones_en_vivo`; sin historias |
| Validación propia | `asistente_reglas.validar`: palabra clave de 2 letras o más (sin ella la regla respondería a todo), respuesta pública, mensaje (hasta 640) y publicación con formato válido |
| Orden de la regla | con publicación `1`, para todas `5` (las 9 reglas base empiezan en 10) |
| Pantalla | `whatsapp/templates/whatsapp/reglas_comentarios/_asistente.html`, `static/js/whatsapp/asistente_reglas.js`, `static/css/whatsapp/asistente_reglas.css` |
| Pruebas | `whatsapp/test_asistente_reglas.py` |

Pasos: 1 plantilla, cuenta y publicación (o "Todas"); 2 palabras clave y respuesta pública con variantes que rotan; 3 mensaje privado con botón de enlace rastreado, "entregar solo a quien siga" (solo Instagram, usa `exigir_seguir`), resumen de lo que pasará y los límites de Meta (un mensaje privado por comentario, hasta 7 días, 24 horas tras la respuesta). Nunca usa la etiqueta `human_agent`.

Cambios de apoyo: la acción `add` y `cargar_base` ahora exigen que la cuenta sea de la red de la pantalla (antes una cuenta de Facebook se podía usar en la pantalla de Instagram). Las reglas base pasaron a tuteo; para las filas ya sembradas en la base está `scripts/corregir_voseo_reglas_base.py` (vista previa por defecto, `--aplicar` con respaldo JSON, `--revertir RESPALDO`; solo toca textos iguales a los sembrados).

## Tarjeta con imagen, historias y menciones (IG-2 e IG-3, 2026-11-28)

Migración `whatsapp 0078_tarjeta_menciones_regla` (a mano; SQL en `lote_ig23_migracion.sql`): cuatro columnas en `ReglaComentario`, ninguna tabla. Depende de `0077_actividadpipeline`.

| Columna | Qué hace |
|---|---|
| `tarjeta_imagen` | JPG o PNG de hasta 3 MB (`reglas_tarjetas/`). La dirección pública se arma al enviar (`url_imagen_tarjeta`, con `settings.URL_GENERAL`); no se guarda absoluta |
| `tarjeta_titulo` | Obligatorio si hay tarjeta (hasta 80). `tiene_tarjeta()` es verdadero solo si hay título |
| `tarjeta_subtitulo` | Opcional (hasta 80) |
| `disparar_por_mencion` | Solo Instagram: responde a quien menciona la cuenta en su historia |

**Tarjeta (IG-2).** `meta/instagram.py::enviar_tarjeta_desde_comentario` y `enviar_tarjeta` (plantilla genérica). Los botones son los enlaces rastreados de la regla (hasta 2). El `mensaje_dm` queda como respaldo y es obligatorio con tarjeta. Orden de intentos del private reply (`funciones_comentarios._enviar_dm_regla`): 1) tarjeta directa; 2) si Meta la rechaza con un error de Graph, mensaje de apertura con botón (`TEXTO_APERTURA_TARJETA`, `BOTON_TARJETA` o los de la regla) y, al tocarlo, la tarjeta con `recipient.id` (`_entregar_regla`); 3) botones con link; 4) texto con links. El rechazo se recuerda en Redis 6 horas por cuenta (`tarjeta_directa_<id>`), así los siguientes comentarios van directo al paso 2; un fallo de red no cuenta. Con «exigir seguir» o con mensaje de apertura propio no se prueba la tarjeta directa. No confirmado con Meta: que la plantilla genérica sirva como private reply (por eso el respaldo).

**Historias (IG-3).** `meta_social_webhook_view._social_a_eventos_internos` pasa `_story_id` (de `reply_to.story.id`) y `_mencion_historia` (adjunto `story_mention`; el archivo se guarda como imagen o video en la conversación). `procesar_reglas_dm(contacto, texto, story_id)`: una regla es de historia si su `media_id` es una `HistoriaSocial` de la cuenta. Esa regla solo responde a esa historia, nunca a mensajes sueltos y nunca a comentarios. Con palabras clave funciona como las demás; sin palabras responde a cualquier respuesta que pida algo, salvo `es_texto_trivial` (solo emojis o signos, menos de 3 letras, risas, saludos y muletillas) o si ya la atiende un asesor (`_conversacion_atendida`). Una vez cada 24 horas por persona y regla. Las reglas de publicación con `disparar_por_dm` siguen respondiendo a respuestas de cualquier historia, como antes.

**Menciones (IG-3).** `procesar_reglas_mencion(contacto)`: la primera regla activa con `disparar_por_mencion` y mensaje responde una vez al día por persona; ignora a la propia cuenta. Una regla solo de menciones usa `media_id = 'solo_menciones'` (`asistente_reglas.MEDIA_SOLO_MENCION`): nunca coincide con un comentario ni con una historia. No confirmado con Meta: que una mención abra la ventana de 24 horas; si Graph rechaza el envío, queda en el log y la conversación sigue su camino.

**Asistente y formulario.** El paso 1 suma «Historias vigentes» (de la base, sin llamar a Meta; `asistente_reglas.historias_vigentes`) y «Cuando me mencionen en una historia»; el paso 2 se adapta (sin respuesta pública; palabra opcional en historias); el paso 3 suma «Enviarlo como tarjeta con imagen» con vista previa. El formulario clásico suma la sección Tarjeta con imagen y el interruptor de menciones. La imagen se valida en `view_reglas_comentarios._leer_imagen` (extensión, tamaño y que Pillow la abra); al cambiarla o quitarla se borra la anterior. `_validar` recibe los ids de historia de la cuenta para permitir `disparar_por_dm` sin palabras solo en esas reglas.

## Ventana "Publicación y comentarios" y bandeja dentro de Publicaciones (2026-11-28)

Pedido del dueño sobre la tabla de comentarios: «los diseños podrían simularse mejor como ventana de mensajes … mostrar
la publicación a un lado, que parezca la interfaz de Instagram, y que sea en un modal dentro de la misma pantalla»,
«lo mismo reel y videos», y que la lista general siga existiendo «pero esa URL debería estar en el grupo de
Publicaciones». De Instagram se toma solo la disposición (publicación a un lado, hilo al otro): la marca, la
tipografía y los iconos son los de la plantilla.

**Archivos**: `whatsapp/comentarios_publicacion.py` (lectura del hilo, vista previa, motivos claros, filas de la
bandeja), `whatsapp/view_comentarios.py` (lista y acciones), `whatsapp/templates/whatsapp/comentarios/_ventana.html`
y `listado.html`, `static/js/whatsapp/comentarios_ventana.js`, `static/css/whatsapp/comentarios_ventana.css` y
`comentarios_bandeja.css` (la lista los enlaza al empezar su contenido: el bloque `head` de la plantilla queda como
estaba para no chocar con el lote que sube ahí la versión de `bandeja.css`; `comentarios_listado.css` ya no tiene
reglas en uso y se puede retirar cuando ese lote esté publicado). En Publicaciones: `publicaciones/_tarjeta.html`, `_segmentos.html`, `listado.html` y
`whatsapp/publicaciones_unificadas.py` (`url_ventana`, `video`, `id_comentarios`, `segmento_comentarios`).

**Punto de lectura** (uno solo): `GET <ruta de comentarios>?action=hilo&cuenta=<id de SesionWhatsApp>&publicacion=<id>`
con `comentario=<id>` (devuelve la página del hilo donde está ese comentario y lo marca como `elegido`), `page=<n>` y
`solo_hilo=1` (no vuelve a buscar la publicación). Vale en cualquier ruta que atienda `comentariosSinGuardia`
(`/comentarios/<red>/`, `/instagram/comentarios/`, `/facebook/comentarios/`, `/tiktok/comentarios/`): pasa por la
misma guardia (`secure_module` o `bandeja.con_guardia`) y usa las mismas cuentas (`sesiones_vista_completa`: dueño,
supervisor o superusuario) que la lista. La ruta de una red no entrega cuentas de otra; "Todas", cualquiera. Cuenta
ajena, inexistente, de otra red o parámetros inválidos responden lo mismo: 404 `{"error": true, "message":
"Publicación no encontrada."}`. Devuelve JSON `{publicacion, comentarios, pagina, elegido, acciones}`:
- `comentarios`: los `ComentarioSocial` de esa cuenta y publicación, del más reciente hacia atrás de 30 en 30
  (`POR_PAGINA`), cada página ordenada del más antiguo al más reciente, con autor, texto, hora relativa (`hace`),
  estado, nuestra respuesta (`respuesta`, `respuesta_de`, `respuesta_hace`), si se envió mensaje directo y el enlace
  a la conversación. Consultas fijas, sin importar cuántos comentarios haya.
- `publicacion`: red, cuenta y, si la publicación está entre las que entrega la vista unificada (caché de 5 minutos
  de `publicaciones_en_vivo`; si no está en caché se pide a la red y la ventana espera como mucho `PLAZO_VENTANA`
  segundos), imagen, `video`, texto, fecha y enlace. Si no, `aviso` explica por qué sin jerga y el hilo se lee igual.
- No escribe nada ni sincroniza comentarios desde la red: los que llegaron antes de conectar la cuenta se siguen
  importando desde la pantalla por red (`action=comentarios_post`).

**Reels y videos**: `normalizar` agrega `video` (el archivo que entrega Instagram en `media_url`; Facebook, YouTube y
LinkedIn no entregan archivo: la ventana muestra la miniatura y "Ver en la red") e `id_comentarios`. En Facebook un reel
o video se lista por su id de video y sus comentarios llegan con el id de la entrada del feed (`<página>_<video>`):
`_pedir_y_guardar` guarda el id de la página junto a las publicaciones (`pagina`) y `anotar_comentarios` cuenta los dos
ids en la misma consulta agrupada; el hilo los junta con `filtro_publicacion`.

**Acciones**: son los POST de siempre (`action` = `responder`, `ocultar`, `mostrar`, `enviar_dm` con `pk`, `texto` y
CSRF) contra la misma ruta; sin lógica nueva de envío. La ventana dice antes qué va a pasar (respuesta pública,
mensaje privado con su plazo de 7 días, ocultar o mostrar con confirmación) y muestra el resultado dentro. Si la red
rechaza la acción, `motivo_claro` devuelve la causa y la salida en palabras del usuario (permiso que falta, conexión
vencida, límite, plazo del mensaje directo); el error crudo de Graph nunca se muestra y su código queda en el log.

**Ventana** (`#cv-ventana`): modal `modal-xl` centrado; en celular, pantalla completa con la publicación plegada
arriba ("Ver publicación") y el hilo debajo. Se abre con cualquier elemento `data-cv-abrir` dentro de uno con
`data-cv-url` (ruta de comentarios de su red), `data-cv-cuenta`, `data-cv-publicacion` y, opcional,
`data-cv-comentario`; sin JavaScript el enlace lleva a la lista filtrada por esa publicación. Todo el texto de
comentarios se pinta con `textContent`. Al cerrar, si hubo acciones, la página se recarga para actualizar insignias y
filas. YouTube y LinkedIn no la usan: sus comentarios se leen en vivo en `/comentarios/<red>/`.

**En Publicaciones**: la insignia "N nuevos" (comentarios en estado `nuevo`: nadie los respondió ni ocultó) y el
filtro "Con comentarios nuevos" ya existían; ahora la insignia es azul rellena, cuenta también los reels y videos de
Facebook, la imagen y el botón "Comentarios" abren la ventana, y la fila de segmentos termina en "Comentarios" con
el total de nuevos de la red (`segmento_comentarios`, una consulta agrupada). No hay campo "leído": un comentario
deja de ser nuevo cuando se responde o se oculta.

**Lista de comentarios** (`/comentarios/<red>/` y las rutas por red, que siguen igual): bandeja en orden de llegada,
30 por página, con la fila de segmentos de Publicaciones ("Comentarios" activo), los chips de red, búsqueda, cuenta y
estado (Todos, Nuevos, Respondidos, Ocultos con su total) y filas tipo conversación (miniatura de la publicación,
autor, extracto, hora relativa, estado). Las miniaturas salen de la misma caché de publicaciones, por cuenta y sin
consultas por fila; la lista espera como mucho `PLAZO_MINIATURAS` segundos y sin miniatura muestra el icono de la red.

**Lista como tabla, con último mensaje y publicación (2026-12-09)**, pedido del dueño («el mismo diseño que en
publicaciones con la columna de fecha y hora, identificar mejor el último mensaje, ver la trazabilidad e historial de la
conversación, y la publicación y fecha de la publicación»). Columnas en escritorio: **Fecha y hora** (del último
mensaje del hilo, con el formato de Publicaciones: «Hoy», «Ayer», «4 dic» y la hora), **Comentario y último mensaje**,
**Publicación** (miniatura, texto, «Publicada <fecha>» y «Ver en <red>»), **Estado** («Sin responder», «Respondido»,
«Oculto») y el botón «Responder» (azul, si está sin responder) o «Ver historial», que abren la ventana con el hilo
completo (quién respondió y cuándo, respuesta automática, mensaje directo). En celular, la fila se apila.
- `comentarios_publicacion.datos_de_pagina(comentarios)`: dos consultas por página, las respuestas en el hilo
  (`parent_id`) y `PublicacionImportada` del historial guardado, que da la fecha, el texto y la miniatura cuando la
  publicación no está en la vista en vivo.
- `ultimo_mensaje(...)`: el más reciente entre el comentario, la respuesta de la marca y la última respuesta en el hilo.
  Sin nada después del comentario, la fila dice «Esperando tu respuesta desde hace…»; si el cliente escribió después
  de la respuesta de la marca, «El cliente volvió a escribir». Una respuesta sin autor conocido sale como «Tu marca».
- Una fila por hilo (`solo_hilos`): las respuestas dentro de un hilo cuyo comentario raíz está guardado no son filas
  propias; se ven en el último mensaje y el historial del original. Una respuesta huérfana (sin su raíz guardada)
  sigue en la lista. Contadores y filtros cuentan por hilo.
- Orden y estado en la consulta (`con_ultima_actividad`): anota `ultima_actividad` (Greatest del comentario, las
  respuestas de la marca, también las dadas dentro del hilo, y la última respuesta del cliente, con Coalesce) y `volvio`
  (respondido, pero el cliente escribió en el hilo después de la última respuesta de la marca). La lista se ordena por `ultima_actividad` (`orden_por_actividad`) y la paginación sigue en la
  base. «Nuevos» cuenta y filtra `PENDIENTES` (nuevos o `volvio`) y «Respondidos» `RESPONDIDOS` (sin `volvio`); un
  respondido al que el cliente volvió a escribir sale «Sin responder» con el botón «Responder». La columna Fecha y hora
  muestra la del último mensaje y, si es otra, «Comentó <fecha>» en pequeño.
- Estilos en `static/css/whatsapp/comentarios_tabla.css`; la fila reutiliza `pub-lista`, `pub-fila`, `pub-fila-fecha`
  de Publicaciones. Pruebas: `UltimoMensajeTest` y `BandejaDeComentariosTest` en `whatsapp/test_comentarios_ventana.py`.

**Menú**: `/comentarios/` pasa de Mensajes a Contenido, después de Publicaciones (`seguridad.etapas.SECCIONES_MENU`,
`seed_modulos`). En producción lo mueve `scripts/mover_menu_comentarios.py` (vista previa por defecto, `--aplicar`
con respaldo en `/home/fastchat/respaldos/menu/` y transacción, `--revertir`, idempotente); no toca permisos. Las
reglas de comentarios siguen en Mensajes y la fila "Mensajes" de la bandeja de conversaciones sigue enlazando
Comentarios.

**Pruebas**: `whatsapp/test_comentarios_ventana.py` (alcance por usuario y por red del punto de lectura, permisos por
rol, paginado, conteo de nuevos y filtro, acciones con CSRF, mensaje claro si falta el permiso, rutas de antes, menú y
script, reglas del repositorio, `run_checks`).

## Respuestas automáticas unificadas (U1, 2026-11-28)

Pantalla única `/respuestas-automaticas/` (`whatsapp/view_respuestas_automaticas.py`, plantilla `whatsapp/respuestas_automaticas/listado.html`), sin migración. Botones de red (Todas, Instagram, Facebook, WhatsApp) y pestañas Comentarios, Mensajes, Historias y menciones, y Bienvenida, cada una con su contador.

| Pestaña | Qué lista | Origen |
|---|---|---|
| Comentarios | Reglas que actúan sobre comentarios | `ReglaComentario` de Instagram y Facebook del usuario (`sesion__usuario`) |
| Mensajes | Reglas con `disparar_por_dm`; en WhatsApp, los flujos con sus palabras clave, solo lectura con «Abrir el flujo» | `ReglaComentario` y `crm.permisos_departamento.departamentos_visibles` (solo si el rol abre `/crm/departamentos_chatbots/`) |
| Historias y menciones | Reglas ligadas a una historia, de menciones o con `disparar_por_dm` | `clasificar()` con las historias de las cuentas |
| Bienvenida | Saludo, fuera de horario y despedida de las cuentas de WhatsApp, solo lectura con «Editar en la cuenta»; Instagram y Facebook dicen «próximamente» | `SesionWhatsApp` |

Una regla aparece en cada pestaña donde actúa. Crear, editar, pausar, borrar y «Cargar reglas base» reutilizan `reglasComentariosView`: `responder()` deduce la red de la regla cuando llega `pk` o `id` (si además llega `sesion_id`, la cuenta debe ser de la misma red; si no, «Cuenta no encontrada.») y, sin regla, de la cuenta; solo cuentas y reglas del usuario (`canal_de_la_peticion`). `reglasComentariosView` busca la regla de editar, pausar y borrar siempre con la red de la vista (`canal=canal`): `/facebook/reglas-comentarios/` con una regla de Instagram responde «Regla no encontrada.», y al revés. Las filas y el formulario clásico son parciales compartidos (`reglas_comentarios/_fila_regla.html`, `_modal_regla.html`); el asistente sirve a las dos redes (`datos_asistente.mixto`, bloques `.solo-instagram` según la cuenta elegida).

**Aceptación obligatoria.** Antes de activar una regla se muestra «Esto es lo que pasará» y una casilla; el texto sigue al disparador (comentario, mensaje directo, respuesta a una historia o mención). El servidor la exige (`acepto=1`, `_sin_aceptacion`) al crear una regla activa, reactivar una pausada (botón o edición) y cargar las reglas base; pausar y editar una regla ya activa no la piden. En pantalla: ventana `#modalAceptar` (reglas_comentarios.js) y casilla en el paso 3 del asistente.

**URLs antiguas.** `/instagram/reglas-comentarios/` y `/facebook/reglas-comentarios/` solo redirigen (302, cualquier método, 2026-12-08) a `/respuestas-automaticas/?red=…` conservando la consulta (`?asistente=1&cuenta=…&publicacion=…` de las tarjetas de Publicaciones). Las acciones van a `/respuestas-automaticas/`. El permiso de cada red es la llave `/respuestas-automaticas/<red>/` (`RUTA_REGLAS_POR_RED`, `bandeja.url_reglas_red`), que abierta en el navegador también lleva a `?red=<red>` (`respuestasAutomaticasRedView`).

**Menú.** `scripts/unificar_menu_respuestas_automaticas.py` (plan por defecto, `--aplicar` con respaldo JSON, `--revertir`): crea el módulo, lo da a los roles que tenían alguna pantalla de reglas por red (dentro, `redes_permitidas` solo muestra y deja editar las redes cuya pantalla por red tiene el rol; una acción sobre otra red responde 403), saca esas pantallas del menú sin desactivarlas y lo pone en Mensajes. `seguridad/etapas.py` lista `/respuestas-automaticas/` en Mensajes. Pruebas: `whatsapp/test_respuestas_automaticas.py` y `scripts/test_unificar_menu_respuestas_automaticas.py`. Fuera de U1: palabras clave nuevas en WhatsApp, menú de bienvenida de Instagram y Facebook (IG-4).

## Menú de bienvenida de Instagram (IG-4a, 2026-11-28)

Migración `whatsapp 0079_menu_bienvenida_en_vivo` (a mano; SQL en `lote_ig4a_migracion.sql`, con bloque para revertir): la tabla `MenuBienvenidaSocial` y la columna `ReglaComentario.tambien_en_vivo` (para los comentarios en vivo, IG-4b; aún sin pantalla ni lógica). Pantalla: pestaña Bienvenida de `/respuestas-automaticas/`, una tarjeta por cuenta de Instagram (`_bienvenida_instagram.html`, `bienvenida_instagram.js`); lógica en `whatsapp/menu_bienvenida.py`.

| Pieza | Detalle |
|---|---|
| Preguntas de arranque | Hasta 4 (Meta: [ice breakers](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/messaging-api/ice-breakers.md), máximo de 4 por idioma). Cada una con su respuesta y un botón de enlace opcional (`https`). El límite de caracteres de la pregunta no está confirmado: se valida a 80 |
| Menú fijo | Hasta 5 opciones (Meta recomienda 5 o menos, [menú persistente](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/features/persistent-menu)); título de hasta 30 caracteres (límite de la [referencia de Messenger](https://developers.facebook.com/documentation/business-messaging/messenger-platform/send-messages/persistent-menu), no confirmado para Instagram); tipo enlace (`web_url`) o texto (`postback`) |
| Publicar | `InstagramService.publicar_bienvenida`: `POST /{page_id}/messenger_profile` con `platform: instagram`; lo que queda vacío se quita con `DELETE` de ese campo. No envía `composer_input_disabled` (no disponible en Instagram). No verificado contra una cuenta real |
| Freno | No repite lo ya publicado (`huella_publicada`) ni publica más de una vez cada 2 minutos. Meta limita el perfil de mensajería a 10 llamadas cada 10 minutos por página (referencia de Messenger) |
| Aceptación | «Esto es lo que pasará» con casilla (`pedirAceptacionRA`) y `acepto=1` exigido en el servidor al publicar; vaciar no la pide |
| Toque en un botón | `procesar_postback_bienvenida` (payload `bienv:<id>:<8 primeros de la huella>:p<n>` o `m<n>`), después de `procesar_postback_regla` en `meta_social_webhook_view`. Responde solo desde `publicado`, la copia de lo que Meta aceptó (se llena al publicar con éxito y se vacía al vaciar); guardar un borrador o una publicación rechazada no cambia lo que reciben las personas. Si la huella del payload es la de la publicación anterior (chats que siguen con el menú viejo), responde con esa; si no coincide con ninguna, no responde. Ventana de 24 h ya abierta; un toque repetido no responde dos veces en un minuto. Sin la etiqueta de agente humano |
| Estados | sin publicar, borrador (hay cambios sin publicar), publicado y con error (causa en español, sin texto crudo ni tokens) |

Alcance: acciones `bienvenida_guardar`, `bienvenida_publicar` y `bienvenida_vaciar` de `view_respuestas_automaticas.accion_bienvenida`, solo cuentas de Instagram del usuario y solo si el rol tiene la red. Facebook: Messenger tiene piezas equivalentes, sin verificar; la pestaña dice «próximamente».

## Errores de token de Meta y "Volver a conectar" (2026-12-02)

Caso real: la grilla de `/facebook/publicaciones/` pintaba el dict de Graph (`OAuthException`, código 190, subcódigo
464, `fbtrace_id`) y la cuenta seguía "Conectado". Ahora todo error de acceso pasa por un traductor único,
`meta/errores_token.py`:

- `texto_error_token(error)`: frase fija en español (traducible, msgid en `whatsapp/locale/en/LC_MESSAGES/django.po`)
  por subcódigo del 190 (458 app desautorizada, 459 control de seguridad, 460 cambio de contraseña, 463 vencido,
  464 perfil sin confirmar o en revisión, 467 acceso inválido; sin subcódigo o con otro, una frase general) y para el
  102 (sesión inválida), con "(código 190/464)" al final para soporte. Nunca el `message`, el `type` ni el
  `fbtrace_id` de Meta. Acepta el dict del error, `{'error': {...}}` o el texto JSON de la respuesta.
- `texto_error_graph(error, generico)`: para cualquier otro error, `generico` con el código (sin texto de Meta).
- Dónde se usa: grilla de publicaciones de Facebook e Instagram (`whatsapp/view_publicaciones_social.py`: carga y
  "Nueva publicación"), sincronización de comentarios del modal (`funciones_comentarios.sincronizar_comentarios_publicacion`),
  acciones sobre comentarios (`comentarios_publicacion.motivo_claro`), diagnóstico (`diagnostico_social._causa_graph`,
  la solución del 190/102), vista unificada (`publicaciones_unificadas.causa_error`), colector de métricas de Resultados
  (`colector_metricas._fallo_graph`, motivo de `sin_conexion`) y Planificador (`planificador_publicar`: el motivo de
  `token_vencido` suma la frase del subcódigo).

**Estado de la cuenta (decisión).** Con código 190 (solo 190: el 102 y el resto no) la cuenta de Facebook
(`messenger`) o Instagram pasa de `conectado` a `desconectado` con un UPDATE condicionado
(`errores_token.marcar_reconexion`; sin migración, el mismo estado que ya usan LinkedIn, YouTube y TikTok cuando la red
pide reconectar). Solo se marca desde las pantallas donde alguien está mirando: la carga de publicaciones de Facebook o
Instagram y la sincronización de comentarios del modal. Los crons (colector, Planificador) y la vista unificada (hilos
de consulta con caché) solo muestran el texto y no cambian el estado. Efectos revisados de `desconectado` en esas
cuentas:
- `cron_jobs/reconectar_sesiones.py` y las alertas de caída (`alertas_sesion.revisar_alertas_pendientes`) solo miran
  Baileys: no reaccionan.
- Webhooks de Messenger e Instagram no miran el estado: mensajes y comentarios siguen entrando a la bandeja.
- Planificador: `planificador.cuenta_lista` da `cuenta_desconectada` y pospone hasta el límite, igual que ya hacía con
  `token_vencido` (no se gasta un intento contra Meta con un token muerto).
- Campañas y secuencias: si una cuenta así tuviera una campaña, `sesion_sin_conexion` la pausa y vuelve sola al
  reconectar (`al_reconectar`).
- Tableros de inicio y la prueba de permisos de Meta (`seguridad/permisos_meta.cuentas_a_probar`) la cuentan como con
  problema o la saltan.
- Vuelve a `conectado` al conectar de nuevo con "Conectar con Facebook" (`facebook/login_meta.py`), con "Probar
  conexión" o con el diagnóstico cuando Graph responde bien.
Un estado distinto de `conectado` (por ejemplo `error`) no se pisa.

**Vuelta a `conectado` (v2).** Con 459 o 464 la persona lo resuelve en facebook.com y el mismo token vuelve a servir.
`marcar_reconexion` deja en `whatsapp.estado_compartido` la marca `meta:desconectada_por_token:<id de la sesión>`
(30 días) con la huella del token rechazado (sha256 corto, nunca el token) y el subcódigo. Cuando la grilla de
publicaciones o el modal de comentarios reciben una respuesta correcta de Graph con el token de esa cuenta,
`errores_token.reactivar_si_responde` la devuelve a `conectado` (UPDATE condicionado a `desconectado`, con
`ultima_conexion`) y borra la marca, solo si: es Facebook o Instagram, está en `desconectado`, la marca existe y la
huella es la del token guardado. Por qué así: no hay campo ni JSON en `SesionWhatsApp`, `ConfigMessenger` o
`ConfigInstagram` para guardar el motivo sin migración, y hoy solo esta regla deja en `desconectado` una cuenta de
Facebook o Instagram (las otras rutas son de Baileys, WhatsApp API o de las redes OAuth); la marca protege si mañana
aparece otra. Si Redis pierde la marca, la cuenta no vuelve sola y espera "Volver a conectar" (falla hacia lo seguro).
Con otro token la cuenta ya pasó por "Conectar con Facebook", que la deja en `conectado`. Los crons y la vista
unificada tampoco la devuelven.

**Códigos sin traducción propia (v3).** `diagnostico_social._causa_graph` ya no devuelve el `message` de Meta cuando
el código no tiene texto propio: devuelve `CAUSA_DESCONOCIDA` ("Meta rechazó la consulta") con el código, vía
`errores_token.texto_error_graph` (por ejemplo "Meta rechazó la consulta (código 2108006/7)"). Así no llega crudo al
modal de comentarios (`error_sync`), al diagnóstico ni al menú de bienvenida. `publicaciones_unificadas.causa_error`
reconoce ese caso por el prefijo `CAUSA_DESCONOCIDA` y sigue mostrando `ERROR_DESCONOCIDO`.

**Tarjeta.** Con la cuenta activa y en `desconectado`, el interruptor dice "Activa, sin conexión" en vez de "Activa"
(`/facebook/sesiones/`, `/instagram/sesiones/` y Conectar redes, solo Facebook e Instagram). La tarjeta lleva la
clase `conex-card-sin-conexion` y la hoja `static/css/whatsapp/tarjeta_sin_conexion.css` parte el texto en dos líneas
y corta el subtítulo con puntos suspensivos para que no se encime con el interruptor.

**Pantallas.** Junto al aviso de la grilla aparece "Volver a conectar" (botón azul relleno) hacia
`/facebook/oauth/inicio/?desde=facebook` o `?desde=instagram` (`errores_token.url_reconectar`), solo si el rol abre la
pantalla de cuentas de esa red (el flujo usa esa guardia). El selector de la grilla agrega " · Volver a conectar" a la
cuenta en `desconectado`, y las tarjetas de `/facebook/sesiones/`, `/instagram/sesiones/` y Conectar redes
(`whatsapp/templates/whatsapp/sesiones/_card.html`) muestran "Volver a conectar" en el estado y el mismo botón.
Pruebas: `meta/test_errores_token.py` (Meta simulada).

## Roadmap pendiente (acordado con el usuario)

1. ~~Selector global de sesión multicanal~~ **HECHO 2026-07-08**: el dropdown de sesión activa del
   navbar (`templates/base.html` + `static/stylenew/selector_sesion_global.{css,js}`) lista sesiones
   de todos los proveedores con chips de filtro por canal (WhatsApp/Instagram/TikTok, los 3 activos
   por defecto) e ícono TikTok propio. `whatsapp/context_processors.py::selector_sesion` ya era
   multicanal (no filtra por proveedor). Desde 2026-11-26 también devuelve `tema_css_url`
   (colores por organización, `crm.tema_resolucion.contexto_tema`; ver `.ai/docs/tema_organizacion.md`).
2. ~~App `facebook/` (Messenger) espejo de `instagram/`~~ **HECHO 2026-07-14**: app completa
   (`/facebook/sesiones|conversaciones|comentarios|reglas-comentarios|publicaciones|centro/`),
   comentarios del feed por webhook, reglas comentario→DM, publicaciones en vivo, card de
   primera clase en el tablero, pane propio en "Nueva conexión", chip Facebook en el selector
   global y sección en `seed_modulos`. Pendientes del developer en `facebook/README.md`
   (migración por choice `facebook`, suscribir campo `feed`, re-correr seed).
3. **TikTok**: aprobación beta + OAuth + refresh de tokens (cron) + comentarios por polling.
- Reels y Videos de Facebook (2026-11-27): ya no son "Próximamente". `MessengerService.listar_reels` (`GET /{page_id}/video_reels`) y `listar_videos` (`GET /{page_id}/videos`) piden `id,title,description,created_time,permalink_url,picture,length` más los totales de comentarios y reacciones, un solo lote de `LIMITE_POR_CUENTA` por cuenta y borde (sin recorrer páginas), y los normalizan al shape de las publicaciones (`media_type` VIDEO, `media_product_type` REELS o VIDEO; el permalink relativo se completa con `https://www.facebook.com`). `publicaciones_unificadas._pedir_facebook` junta el feed, los reels y los videos (un video que ya salió como reel no se repite) y guarda en la misma caché por cuenta. Si el feed falla, falla todo como antes; si solo fallan Reels o Videos, el feed se muestra y `avisos` (en la caché) dice qué segmento no llegó: la pestaña de ese segmento muestra un aviso amarillo, con el permiso que falta si Graph responde 10 o 200-299 (`pages_read_engagement`, junto con `pages_show_list`; página conectada con token de página), y las demás pestañas no. Sin migraciones. Sin verificar contra un token real: confirmar campos y permisos en la primera página conectada. Reels y Videos pasaron de `SEGMENTOS_PREVISTOS` a `SEGMENTOS_DE_RED`; Historias sigue prevista.
- Historias de Instagram y Facebook (2026-11-27): el modelo `HistoriaSocial` (migración `whatsapp/migrations/0074_historiasocial.py`, SQL en `lote_historias_migracion.sql`: una tabla nueva, única por red e id externo) guarda las historias que Graph entrega solo 24 horas. `InstagramService.listar_historias` (`GET /{ig_user_id}/stories`: `id,media_type,media_url,thumbnail_url,permalink,timestamp`; permisos `instagram_basic`, `pages_show_list`, `pages_read_engagement`) y `MessengerService.listar_historias` (`GET /{page_id}/stories`: `post_id,status,creation_time,media_type,media_id,url`, solo PUBLISHED; miniatura por `GET /{media_id}?fields=picture`, best effort; `pages_read_engagement`, `pages_show_list`) usan timeout de 10 s. `whatsapp/historias_sociales.py` guarda o actualiza (idempotente; la vencida a las 24 h de publicada) y `cron_jobs/capturar_historias.py` lo corre cada hora con `flock`; un fallo de una cuenta no corta a las demás y los logs no llevan tokens ni texto de Graph. La pestaña Historias de Publicaciones lee de la tabla (nunca llama a Graph al pintar), marca Vigente o Vencida y usa el mismo alcance que el resto de la vista; `SEGMENTOS_PREVISTOS` queda vacío. Las métricas de historia (alcance, respuestas) no se piden: `metricas` queda vacío. Sin verificar contra un token real. Reels y videos de Facebook: timeout de 8 s y un video que ya está en `/posts` se muestra solo en Videos.
- Historias, limpieza y tiempos (2026-11-27): una historia queda ligada a la primera cuenta (sesión) que la captura, porque es única por red e id externo; si otra sesión ve el mismo id, solo actualiza `visto_en`. Al terminar cada corrida el cron borra de verdad (es una copia, no un registro de negocio) las vencidas hace más de 90 días, en lotes de 500 en autocommit (`limpiar_vencidas`). La vista toma de cada cuenta como mucho 100 historias de los últimos 30 días (una consulta con función de ventana), así una cuenta con muchas no desplaza a las demás. Presupuesto: 120 s y 20 miniaturas de Facebook por cuenta, 45 minutos por corrida; lo que no alcanza queda como "pendientes" en el log (sin tokens) y se retoma en la hora siguiente.

### Nueva publicación desde Publicaciones (2026-12-04)

Pedido del dueño: "nueva publicación ahí mostrar modal cargar y ahí decir dónde quiero enviarla". Si el rol abre el
Planificador, la barra muestra un solo botón «Nueva publicación» (`barra['url_nueva']`,
`publicaciones_unificadas.url_nueva_pieza`) que abre el Planificador con el modal de nueva pieza, donde se eligen las
cuentas; en Reels o Historias llega con ese tipo elegido. Sin Planificador queda el menú por red de antes.

### Ventana «Publicación y comentarios» clara y compacta (2026-12-05)

Pedido del dueño: "no me gustan los modales" (eligió «modal claro y compacto»). `comentarios/_ventana.html` deja de
ser `modal-xl` a dos columnas: es una columna de hasta 640 px (`modal-fullscreen-sm-down`), con cabecera blanca solo
en esta ventana (`.cv-modal .cv-cabecera`; el resto de modales sigue con la cabecera oscura de la plantilla), la
publicación plegada arriba (miniatura, cuenta y extracto; «Ver publicación» la despliega, el mismo `cv-plegar` que
antes era solo de celular), los comentarios debajo y la respuesta al pie. La altura se ajusta al contenido hasta
760 px y la lista se desplaza. En celular ocupa la pantalla y mantiene los 44 px táctiles.
`comentarios_ventana.css?v1.2`.

### El mensaje directo desde un comentario queda en Conversaciones (2026-12-05)

Pedido del dueño: "mandé un mensaje directo… voy a conversaciones y no está"; "así sabremos si se envió o al menos se
hizo seguimiento". Antes `enviar_dm_comentario` solo marcaba `dm_enviado` y vinculaba la conversación si el contacto
ya existía. Ahora, si Meta acepta el envío y devuelve `recipient_id`, `_vincular_conversacion`:

- crea o reutiliza el contacto con los mismos datos que el webhook (`from_number` `<id>@s.whatsapp.net`,
  `external_id`, canal `instagram` o `messenger`, nombre = usuario del comentario), así cuando la persona responde
  cae en la misma conversación;
- abre (o reutiliza) su conversación activa (`obtener_o_crear_activa`) y guarda el mensaje enviado (remitente = la
  cuenta, `agente` = quien lo mandó o `es_automatico` si salió de una regla, `estado_envio` `enviado`) y sube el
  contacto arriba en la bandeja (`fecha_ultimo_mensaje`);
- todo en su propio `atomic()`: si falla, el envío ya hecho no se pierde y solo queda en el log.

Lo que se escribe directo desde la app de Instagram o Facebook llega como eco y se descarta: eso no se ve en el CRM.
Pruebas: `whatsapp/test_dm_conversacion.py`.

### Panel: enlaces de cada publicación (2026-12-05)

En «Publicaciones de la última semana» del panel cada publicación trae «Comentarios» (la bandeja filtrada por esa
publicación y cuenta) y «Ver en Publicaciones» (la pantalla de su red con la cuenta elegida), además del enlace a la red.

### Lista compacta, periodo, orden y «Destacando» (2026-12-05)

Pedido del dueño: cambiar la rejilla de tarjetas grandes por una lista compacta. Cada publicación es una fila
(`publicaciones/_tarjeta.html`, `article.pub-fila`): miniatura de 56 px con el ícono de la red en la esquina (abre la
ventana «Publicación y comentarios» como antes), el texto en dos líneas y una línea con cuenta · fecha · tipo
(Vigente/Vencida en historias, «🔥 Destacando» y «N nuevos»). Las cifras van en cuatro columnas alineadas:
reacciones (o me gusta en Instagram), comentarios (respuestas por mensaje en historias), vistas y compartidas, con
«—» si la red no da el dato. Acciones: un botón principal (Ver la respuesta, Comentarios, Respuestas automáticas o «Ver en la
red») y el menú ⋯ con lo demás. Se quitó «Abrir en la pantalla de …» y «Pantalla de …»: la fila ya no ofrece las
pantallas por red (`url_pantalla` sigue en los datos, sin enlace en la fila). `listado.html` pone una cabecera con
los nombres de las columnas (oculta en menos de 992 px): Reacciones, Comentarios, Vistas y Compartidas son enlaces
que ordenan por esa cifra (`barra['columnas']`, la activa con `aria-sort`). En escritorio la lista es una rejilla
`56px minmax(0,1fr) repeat(4, 84px) auto` y cada fila usa `subgrid`, así las columnas quedan alineadas; en celular las
cifras van en una línea bajo el texto y las acciones debajo. `publicaciones.css?v1.10`.

- Barra: los chips de red y Actualizar / Nueva publicación en una fila; debajo, un formulario de una fila con
  selectores pequeños sin etiqueta visible (`aria-label`): Cuenta, Periodo, Ordenar y Comentarios. Se aplican al
  cambiar (`bandeja.js`); el botón «Filtrar» solo queda dentro de `<noscript>`.
- Periodo (`pub.PERIODOS`: 7, 30 o 90 días; vacío = cualquier fecha): deja fuera lo publicado antes y lo que no
  trae fecha, antes de contar los totales de los segmentos.
- Orden (`pub.ORDENES`): Más recientes (por defecto), Destacando, Más reacciones, Más comentarios, Más vistas y
  Más compartidas; de mayor a menor, sin dato al final y la fecha como desempate. Un valor desconocido vale «Más
  recientes». `orden` y `periodo` solo van en la URL si no son los de por defecto y los conservan los chips de
  red, los segmentos, Actualizar y la paginación (que dice «Anterior / Siguiente» fuera de «Más recientes»).
- Vistas y «Destacando» (`pub.anotar_metricas`, una consulta a `MetricaPublicacionDia` de los últimos 14 días de
  esas cuentas y publicaciones): `vistas` es la de la foto diaria más reciente o, si la red no las da, su alcance.
  `crecimiento` = interacciones de ahora (reacciones + comentarios + compartidas que entrega la red) menos las de la
  foto más antigua de los últimos `DIAS_DESTACANDO` (3) días; sin esa foto, una publicación de esos 3 días cuenta todo
  lo que tiene y una más antigua, 0. «Destacando» marca como mucho `MAX_DESTACANDO` (3) publicaciones con el mayor
  crecimiento, si llega a `MINIMO_DESTACANDO` (3). Las historias no se miden (sus cifras quedan en «—»).
- Pruebas: `whatsapp/test_publicaciones_unificadas.py` (periodo, cada orden, métricas, Destacando, barra, vista y la
  fila sin «pantalla de») y `whatsapp/test_comentarios_ventana.py` (métricas en una consulta con base en memoria).

### Cifras clicables, «Cifras de la publicación» y avisos con el botón a la derecha (2026-12-05)

Pedido del dueño: «poderle dar click en los iconos y mostrar la info». En cada fila (menos las historias) las cuatro
cifras son botones (`.pub-cifra-boton`: cursor de mano, subrayado al pasar, anillo de foco, 38 px en escritorio y 44 en
celular; `aria-label` «Ver detalle de …» y la cifra como descripción con `aria-describedby`):

- Comentarios abre la ventana «Publicación y comentarios» (`data-cv-abrir`, igual que el botón Comentarios); sin
  ventana (YouTube, LinkedIn) es un enlace a su lista y, sin permiso de comentarios, queda como dato.
- Reacciones, Vistas y Compartidas abren la ventana clara «Cifras de la publicación»
  (`publicaciones/_cifras_ventana.html`, `static/js/whatsapp/cifras_publicacion.js?v1.0`) en la pestaña pulsada. El
  cuerpo llega dibujado de `GET /publicaciones/cifras/?cuenta=<id>&publicacion=<id>&pestana=<…>`
  (`view_publicaciones_unificadas.cifrasPublicacionView`, `whatsapp/cifras_publicacion.py`): la cuenta debe estar en
  `cuentas_visibles` y su red abierta para el rol (`redes_abiertas`), y la petición pasa por
  `bandeja.con_guardia` con la pantalla por red, igual que la pantalla. Cuenta ajena, inexistente, rara o de una red
  que el rol no abre, o una publicación que no está entre las de la cuenta (caché de la vista) ni en sus fotos
  diarias: 404 «Publicación no encontrada.», el mismo en todos los casos.
- Reacciones: total; en Facebook, cuántas de cada tipo (Me gusta, Me encanta, Me importa, Me divierte, Me asombra,
  Me entristece, Me enoja) y quiénes reaccionaron (las primeras 25) con una sola llamada
  `GET /{id}?fields=reactions.limit(25).summary(total_count){name,type},reactions.type(X).limit(0).summary(total_count).as(reaccion_x)…`,
  guardada 5 minutos en Redis (1 minuto si falló). Instagram, YouTube y LinkedIn solo dan el total y la ventana lo
  dice. Un error de Meta sale en palabras del usuario (acceso vencido con su código, falta `pages_read_engagement`,
  esperar unos minutos); nunca el texto crudo ni un 500.
- Vistas y Compartidas: la evolución de las fotos diarias (`MetricaPublicacionDia`, últimos 14 días) en barras hechas
  con clases `cif-nivel-0` a `cif-nivel-10` (sin librería) y una tabla Día / cifra / Sumó (+ Alcance y Guardados si
  hay). Sin fotos: «Todavía no hay fotos diarias de esta publicación; se toman una vez al día». Si las fotos no traen
  vistas, dice por qué (falta `instagram_manage_insights` o `read_insights` cuando la foto lo anotó en `faltan`).
  Compartidas aclara que las redes no dicen quién compartió.
- «Reglas (N)» pasa a «Respuestas automáticas (N)» y lleva a la pantalla única `/respuestas-automaticas/?red=<red>`;
  «Crear respuesta automática» abre su asistente (`?red=<red>&asistente=1&cuenta=<id>&publicacion=<id>`). Se muestran
  con el mismo permiso de antes (la ruta `/<red>/reglas-comentarios/` del rol y cuenta propia).
- Avisos de la lista: «Tienes N piezas planificadas…» con el texto a la izquierda y «Ir al planificador» a la derecha
  en una línea (debajo en celular); en «No pudimos traer…» cada error va en su fila con «Revisar la cuenta» a la
  derecha, centrado. Botones de 36 px (44 en celular). `publicaciones.css?v1.10`.
- Vistas «—» en Instagram (diagnóstico del 2026-12-05): no es un cruce mal hecho; `anotar_metricas` cruza por
  (cuenta, id del medio) y el colector guarda el mismo id. La corrida del 2026-12-05 dejó la cuenta de Instagram en
  `parcial` con 3 fotos y 2 llamadas: la llamada de métricas (`insights.metric(views,reach,saved,shares)` por lote)
  falló con un código distinto de 10/200, así que esas fotos no tienen vistas ni alcance. El colector ahora anota el
  código y el subcódigo en el log para saber la causa en la próxima corrida.
- Pruebas: `whatsapp/test_cifras_publicacion.py`.

### Fecha y hora primero, línea de tiempo y rango de fechas (2026-12-06)

Pedido del dueño («fecha y hora de publicación, lo que más priorizar», «poder filtrar por fechas», «ver más
recientes»). En `whatsapp/publicaciones_unificadas.py` y `whatsapp/templates/whatsapp/publicaciones/`:

- **Columna Fecha** al inicio de cada fila (`_tarjeta.html`, `<time class="pub-fila-fecha">`): el día en grande
  («Hoy», «Ayer», «4 dic», con el año si no es el actual) y la hora debajo en números tabulares; si la red no entregó la
  hora (`con_hora` falso), solo el día, nunca «00:00». La calcula `anotar_fechas` (hora local del sitio, como el resto).
  La fecha ya no va en la línea de datos. Cabecera «Fecha» (`pub-lista-fecha`); la rejilla de escritorio pasa a
  `64px 72px minmax(0, 1fr) repeat(4, 100px) auto`. En celular la fecha y la hora van arriba de la fila.
- **Línea de tiempo**: el orden por defecto sigue siendo «Más recientes» (`ORDEN_POR_DEFECTO`); con él
  (`barra.por_fecha`), la lista lleva un separador por día (`<h3 class="pub-grupo-dia">`: «Hoy», «Ayer», «Viernes 4 de
  diciembre»). Con otro orden, sin separadores.
- **Rango de fechas**: el selector de periodo suma «Elegir fechas…» (`periodo=rango`); aparecen «Desde» y «Hasta»
  (`<input type="date">`, 38 px en escritorio y 44 en celular) con «Ver». `desde` y `hasta` (AAAA-MM-DD) viajan en la
  URL con los demás filtros (`CONSULTA_PERMITIDA`, chips de red, segmentos, columnas, Actualizar). `leer_rango` los lee;
  un rango invertido avisa «La fecha «Desde» es posterior a «Hasta»…» (`role="alert"`) y no filtra.
- `publicaciones.css?v1.11` (también en Comentarios y Contactos, que la cargan). Pruebas:
  `whatsapp/test_publicaciones_unificadas.py` (`FechaYRangoTest`).

### Todas las redes en la barra y TikTok (2026-12-06)

Pedido del dueño («ya conecté TikTok y no me aparece; debería salirme todas las redes aunque no tenga conectada»). La
fila de píldoras muestra siempre, en este orden, Instagram, Facebook, TikTok, YouTube y LinkedIn (`pub.REDES`; WhatsApp
no publica contenido) con su ícono (`barra(..., fijas=...)`, que arma la vista con `redes_permitidas` y
`redes_con_cuentas`): una red sin cuentas lleva «Sin conectar» (atenuada) y abre `/publicaciones/<red>/` con
`sin_conectar.html` («Aún no conectas <red>» y «Conectar <red>» hacia `/whatsapp/sesiones/?conectar=<flujo>`, o el
inicio de sesión en YouTube y LinkedIn; «Falta configurar» al administrador sin credenciales; sin botón y con «Pide al
responsable…» si no puede conectar, `estado_conectar`); una red que el rol no abre, «Sin acceso» y sin enlace. El
selector de cuentas sigue listando solo las de la red elegida. TikTok no salía porque no tenía pantalla por red: ahora
la concede la llave `/publicaciones/tiktok/` (antes `/tiktok/publicaciones/`, que ahora solo redirige; ver `.ai/docs/conversaciones.md` § Llaves de red integradas). Pruebas en
`whatsapp/test_planificador_tiktok.py` (`PublicacionesTest`).

## Un solo "Conectar" y las cuentas en "Redes conectadas" (2026-12-06)

> **2026-12-09 («Conexión y guía únicas»):** las pantallas `/<red>/sesiones/` viven ahora en `/whatsapp/sesiones/<red>/` (rutas en `whatsapp/urls.py`, fuera del diccionario) y las acciones de cada tarjeta (`url_acciones` de `_card.html`) apuntan ahí; el permiso es el módulo único `/whatsapp/sesiones/` («Conexión de redes sociales») por prefijo. `/<red>/sesiones/` redirige con 302 (GET) o 307 (otros métodos) desde `whatsapp/rutas_viejas.py`. Los módulos por red se desactivan con `scripts/quitar_modulos_por_red.py`, que antes da el módulo único a los roles que no lo tenían. Donde abajo dice `/<red>/sesiones/`, léase la ruta nueva.

Pedido del dueño: "tenemos diferentes conectar, cuando debíamos tener una sola" y "esas URLs que te dije que ya no".

- **Entrada única**: la ventana "Conectar una red" del tablero (`/whatsapp/sesiones/`). Instagram y Facebook llevan
  directo al login de Meta (`/facebook/oauth/inicio/?desde=instagram|facebook`), TikTok a `/tiktok/oauth/inicio/` y
  LinkedIn/YouTube a su OAuth (paneles `_pane_instagram.html`, `_pane_facebook.html`, `_pane_tiktok.html` y
  `_elegir_red.html`, con `data-conectar-red`: `static/js/whatsapp/cuentas_red.js` desactiva el enlace al primer clic
  para que un doble clic no gaste el `state`). Desde el 2026-12-07 ese clic (y "Reconectar" / "Volver a conectar" /
  "Vuelve a conectar la cuenta" de las tarjetas) abre el inicio de sesión en una **ventana emergente centrada**
  (`?ventana=<id>`); la vuelta la cierra y la pestaña de origen va al resultado o al paso que falta (elegir página de
  Facebook o LinkedIn). Si el navegador bloquea la ventana, sigue en la misma pestaña como antes. Ver
  `whatsapp/ventana_conectar.py`. La conexión con token de Instagram y Facebook queda solo para el
  administrador de la plataforma, plegada en "Otra forma de conectar (solo administración)".
- **Pantallas por red**: `/instagram/sesiones/`, `/facebook/sesiones/`, `/tiktok/sesiones/`, `/tiktok/conectar/`,
  `/youtube/sesiones/` y `/linkedin/sesiones/` redirigen (302) al tablero con `?red=<red>` (y `criterio`):
  `whatsapp/view_cuentas_oauth.al_tablero`. Solo la navegación (GET sin `action` ni AJAX) y solo si el usuario puede
  abrir el tablero; el administrador abre la pantalla de la red con `?avanzado=1`. Siguen vivas como destino del POST
  de las acciones y como permiso (`secure_module`, `con_guardia` de los OAuth).
- **Tablero**: `?red=<clave>` deja elegida la pestaña de esa red (`red_filtro`, `sesiones.js` v20). Cada tarjeta de
  red trae en su menú (`_acciones_red.html`) lo que hacía la pantalla de la red: Instagram/Facebook "Probar conexión",
  "Comprobar conectividad" y "Eliminar cuenta" (JSON a `/<red>/sesiones/`) y, al administrador, "Con token
  (avanzado)"; TikTok pre-registrada, "Comprobar conectividad" y "Eliminar"; YouTube, LinkedIn y TikTok por OAuth,
  "Comprobar conexión", "Reconectar" y "Desconectar" (formulario a su pantalla, que vuelve al tablero). La tarjeta
  muestra el vencimiento del acceso sin renovación, el último error de la red y la cuota diaria de YouTube.
- Pruebas: `tiktok/test_conectar_unico.py`.

**2026-12-06 (historial en Publicaciones):** `publicaciones_unificadas.listado` junta lo de hoy con el historial guardado
(`PublicacionImportada`, sin duplicar; manda lo de hoy), la fecha y hora se muestran en la zona de cada cuenta y el
periodo suma «Este año» (`periodo=anio`). Detalle en `.ai/docs/historial_publicaciones.md` § Publicaciones lee del historial.

## Ventana «Publicación y comentarios» a dos columnas (2026-12-10)

En escritorio (≥ 992 px) la ventana mide hasta 1200 × 900 px (90vh) y va a dos columnas: la publicación a la izquierda
(44 %, imagen completa y texto, con su propio scroll) y los comentarios a la derecha (lista con su scroll y el campo de
respuesta fijo abajo). Por debajo de 992 px queda en una columna con la publicación plegable. Solo CSS
(`comentarios_ventana.css?v1.3`); el JS no cambió. Las vistas de Instagram que aún no tienen foto diaria muestran «—» con
el aviso «Instagram entrega las vistas en la foto diaria de cada madrugada».

## Respuestas automáticas por publicación (2026-12-10)

Pedido del dueño: «si voy a Respuestas automáticas desde una publicación, ¿cómo sé qué reglas están configuradas para esa
publicación o si usa la base general? El id cifrado de la publicación no viaja… ¿y cómo sé que una regla responde el
comentario y además escribe por privado?». Sin migración.

**La publicación en la URL.** `whatsapp/reglas_publicacion.py` (`token_publicacion`, `leer_token`, `url_de_publicacion`):
`/respuestas-automaticas/?red=<red>&pub=<valor firmado>` con `core.funciones.get_encrypt` (cuenta, id de la publicación y red,
nunca en claro). `crear=1` abre el formulario listo para esa publicación. `publicaciones_unificadas.enlazar` arma así
`url_reglas` («Respuestas automáticas») y `url_asistente` («Crear respuesta automática», sin historias). Al leerlo, la cuenta
tiene que estar entre las del usuario en una red que su rol abre; si no, la pantalla dice «No encontramos esa publicación
entre tus cuentas», sin revelar si existe. Las URLs de antes (`?asistente=1&cuenta=&publicacion=`) siguen abriendo el asistente.

**Pantalla con la publicación** (`respuestas_automaticas/_publicacion.html`, `contexto_publicacion`): cabecera con
miniatura, texto, red, cuenta, tipo y fecha (la misma lectura de `comentarios_publicacion.publicacion_de`, caché de
Publicaciones), «Crear para esta publicación», «Ver en la red» y una línea «¿Cuál gana?»: primero las de esta publicación;
si ninguna coincide, las generales de la cuenta; gana la primera que coincide. Debajo, «Solo para esta publicación»
(reglas con ese `media_id`; en Facebook también el id de video contra `<página>_<video>`) y «Generales de la cuenta que
también aplican» (sin `media_id`, misma cuenta y red), cada grupo en el orden del motor. Sin propias: «Esta publicación no
tiene respuestas propias. Sus comentarios usan las N reglas generales activas…» (o que nadie responde si no hay
generales activas) con «Crear una para esta publicación».

**Precedencia en el motor** (`funciones_comentarios.orden_del_motor`, usado por `procesar_reglas_comentario`): las reglas
de la publicación van antes que las generales; dentro de cada grupo, `orden` e id. Antes solo mandaba `orden`, y una general
con orden menor tapaba a la de la publicación. `regla_es_de_la_publicacion` acepta el id de video de Facebook.

**Palabras completas** (`funciones_comentarios.palabra_en_texto`): sin tildes ni mayúsculas y entre separadores; una
palabra clave de varias palabras admite varios espacios; una palabra clave vacía o de solo emojis o signos no coincide con
nada (antes coincidía con todo). Vale para comentarios y para el disparo por mensaje directo.

**Tarjeta de cada regla** (`reglas_comentarios/_fila_regla.html`, datos de `reglas_publicacion.describir`): nombre, cuenta,
orden, Activa o Pausada, Editar / Pausar o Activar / Eliminar; fichas de cuándo actúa («Contiene «precio», «info» y 3 más»,
«Cualquier comentario», «La IA reconoce: …», historia o menciones) y dónde («Solo esta publicación», «Solo una publicación»
con enlace a su pantalla, «Toda la cuenta»); los bloques «Responde el comentario» y «Escribe por privado (DM)» con el
texto (y botón, tarjeta, links, seguimiento si los tiene); «Se usó N veces · última hace X» con mensajes privados, clics y
elegidas por IA. Reemplaza la tabla en todas las pestañas. Eliminar ahora pide confirmación con la ventana de la pantalla.

**Formulario por pasos** (`reglas_comentarios/_modal_regla.html`, `reglas_comentarios.js?v2.0`), pestañas de la plantilla:
1 ¿Dónde aplica? (cuenta; «Solo en una publicación», con la lista de publicaciones de la cuenta de `action=publicaciones`,
o «En todas las publicaciones de la cuenta»; historia y menciones solo al editar esas reglas), 2 ¿Cuándo? («Cualquier
comentario» o «Contiene alguna palabra», con la intención para la IA y los disparos extra), 3 ¿Qué hace? (interruptores
«Responder en público» y «Enviar mensaje privado (DM)», cada uno con su texto, botón «+ {usuario}» y, en el privado, links
y «Más opciones»: mensaje con botón, exigir seguir, tarjeta y seguimiento), 4 Nombre y ajustes (el nombre se completa solo
si queda vacío). A la derecha, «Esto es lo que pasará» en vivo (`lineasDe`), la línea de precedencia y la casilla
«Entiendo que esto se enviará solo…», que reemplaza la segunda ventana al guardar (el servidor sigue exigiendo `acepto`).
Un interruptor apagado no envía su texto, así la regla deja de hacerlo. El servidor valida el paso 2
(`reglas_publicacion.validar_pasos`: con «Contiene alguna palabra» hace falta una palabra o una intención). Editar,
pausar y eliminar quedan en el log.

**Qué hizo cada regla con cada comentario**: `comentarios_publicacion.automatica` (regla, cómo coincidió, lo que respondió
en público y lo que escribió por privado con su nombre; con botón, el mensaje de apertura y «El mensaje completo sale
cuando toque el botón» si aún no lo tocó). La ventana lo pinta como «Respuesta automática «Precio» · por palabra clave ·
Ver la regla» (`comentarios_ventana.js?v1.4`, `.cv-auto` en `comentarios_ventana.css?v1.4`); la lista de comentarios dice
«Respuesta automática «X» · en público y por privado».

**Atendido por privado**: un comentario en estado `nuevo` con `dm_enviado` cuenta como atendido: «Respondido por
privado» en la ventana y la lista (`estado_visible`), fuera de `PENDIENTES` y dentro de `RESPONDIDOS`, y fuera de los
contadores de nuevos (Publicaciones, segmento Comentarios, panel social y actividad de redes). No se escribe nada en la
base: vale también para los comentarios de antes.

**Publicaciones**: la fila muestra «Auto: N reglas» (reglas activas solo de esa publicación, `anotar_reglas` →
`reglas_activas`) que lleva a su pantalla (`publicaciones_auto.css`).

Pruebas: `whatsapp/test_reglas_publicacion.py` (palabras completas, precedencia, token, descripción, motor con Meta
simulado, atendido por privado, pantalla y resumen en vivo con node).

## Paginación de Comentarios y de Respuestas automáticas (2026-12-10)

- `/comentarios/<red>/`: ya paginaba en la base (COUNT + LIMIT de a 30, `orden_por_actividad` ordena en SQL); ahora el
  paginador del sistema (`core.funciones.paginador` + `paginacion.html`) va arriba y abajo de la lista.
- `/respuestas-automaticas/`: cada pestaña (Comentarios, Mensajes, Historias y menciones) se pagina por su lado de a
  `POR_PAGINA_REGLAS` (20) con `pagina_<pestaña>`, y sus enlaces dejan la pestaña elegida (`pestana`). El reparto en
  pestañas usa una consulta liviana (`reglas_publicacion.reglas_ligeras`, sin resultados) y los resultados de cada regla
  (clics, mensajes, elegidas por la IA) se piden en una sola consulta para las reglas de las páginas que se ven
  (`reglas_publicacion.paginar_pestanas`, que llama a `core.funciones.paginador` por pestaña con su `parametro`; la
  plantilla incluye `paginacion.html` con `page`, `paging`, `url_vars` y `parametro_pagina` de la pestaña). Las fichas de red pasan a enlaces (`?red=`), filtradas en el servidor, y el
  número de cada pestaña es el total, no lo visible. Con `?pub=` (Solo para esta publicación / Generales) se leen solo
  las reglas de esa cuenta y red. Prueba: `whatsapp.test_paginacion_listados.RespuestasAutomaticas`.

## Instagram Login directo (lote 2, 2026-12-21)

Conectar una cuenta profesional de Instagram sin página de Facebook (API de Instagram con Instagram Login). Detalle del
flujo, llamadas y reglas en `instagram/README.md` § Instagram Login directo (lote 2); aquí lo que cambia en este módulo:

- **Entrada**: en el panel de Instagram de «Conectar una red» (`whatsapp/templates/whatsapp/sesiones/_pane_instagram.html`)
  el superusuario con el Instagram App ID y su secreto cargados ve «Conectar con Instagram» (primario,
  `/instagram/oauth/inicio/`) y «Con página de Facebook» (secundario gris, `/facebook/oauth/inicio/?desde=instagram`);
  los demás siguen viendo solo «Conectar Instagram» por Facebook. Bandera `instagram_login` del contexto de
  `/whatsapp/sesiones/` (`instagram.login_instagram.disponible_para`). Ambos llevan `data-conectar-red`: se abren en la
  ventana emergente y la vuelta la cierra (`whatsapp/ventana_conectar.py`).
- **Rutas**: `/instagram/oauth/inicio/`, `/instagram/oauth/callback/` (la URL de retorno que se registra en Meta,
  `seguridad.conexiones.RUTA_RETORNO_INSTAGRAM`) y `/instagram/oauth/resultado/`; permiso de
  `/whatsapp/sesiones/instagram/` con `bandeja.con_guardia`.
- **Datos**: la cuenta queda en `SesionWhatsApp` `instagram-<ig_user_id>` + `ConfigInstagram` con `via='instagram'`,
  `page_id=''`, token de 60 días cifrado, `token_expira_en`, `permisos` y `ultimo_error` (aviso si Instagram no activó
  los webhooks). `ig_user_id` es el `user_id` de `/me`, el mismo `entry.id` de los webhooks, así una cuenta conectada
  por las dos vías es una sola sesión; reconectarla por una vía la deja en esa vía (`via`, `page_id`).
- **Conexiones › Instagram › Estado**: «Primera cuenta conectada con Instagram Login» queda Comprobado con una cuenta
  activa `via='instagram'` (`seguridad/comprobar_pasos._instagram_cuenta`).
- **Lote 3** (mismo día): la cuenta ya funciona. Ver `instagram/README.md` § Instagram Login directo (lote 3).

## Instagram Login directo (lote 3, 2026-12-21)

- `meta/instagram.py` habla con graph.instagram.com (Bearer) cuando `ConfigInstagram.via='instagram'`: mensajes y
  respuesta privada desde `/{ig_user_id}/messages`, comentarios (`replies`, `hide`), publicar, perfil y listados. El
  lote `GET /?ids=...` se resuelve por id. Facebook y Messenger siguen igual.
- **Webhook**: firma aceptada también con el Instagram app secret (solo `/instagram/webhook/`); comentario como
  `entry.field`/`entry.value` o `changes[]` → `guardar_comentario_instagram`; ecos por `ig_user_id`.
- **Diagnóstico y Conexión verificada**: permisos de `ConfigInstagram.permisos` (`instagram_business_*`), sin
  `debug_token`; vigencia del token y último aviso en el diagnóstico.
- **Renovación** diaria del token de 60 días (`cron_jobs/renovar_tokens_instagram.py`) y «Volver a conectar» por
  Instagram Login para el superusuario (`meta/errores_token.url_reconectar`).
- Botón «Conectar con Instagram»: sigue solo para el superusuario.

## Instagram con inicio de sesión unificado (2026-12-23)

Tercera forma de conectar una cuenta profesional de Instagram, sin página de Facebook: Facebook Login for Business con la
configuración «Instagram Login Compatible» (`config_id` en Conexiones › Instagram). Flujo, llamadas y errores en
`instagram/README.md` § Instagram con inicio de sesión unificado; aquí lo que cambia en este módulo:

- **Modelo**: `ConfigInstagram.via='unificado'` y `client_business_id` (negocio del cliente en Meta). El token es de
  Meta (graph.facebook.com con `access_token`); mensajes, respuesta privada y bienvenida van al `ig_user_id`
  (`meta/instagram.es_unificado`). Comentarios, publicaciones y métricas funcionan como en la vía de Facebook.
- **Lista solo con avisos**: la cuenta queda `conectado` únicamente si Meta confirmó `POST /{ig_user_id}/subscribed_apps`;
  si no, `pendiente` con `ultimo_error` y «Reintentar». Al eliminarla se pide `DELETE /{ig_user_id}/subscribed_apps`.
- **Webhook**: el mismo `/instagram/webhook/`. Un mensaje o postback con el mismo `mid` ya recibido para la cuenta se
  descarta (`whatsapp/meta_social_webhook_view._evento_repetido`), así no se duplica si la cuenta también tiene su página
  suscrita.
- **Redes conectadas › Instagram**: botón principal «Conectar con Instagram» (inicio unificado) cuando
  `funciones_unificado.disponible_para` lo permite; «Con página de Facebook» queda como segunda opción y el botón de
  Instagram Login, para el superusuario, pasa a «Con Instagram Login». La tarjeta «Volver a conectar» de una cuenta
  `unificado` lleva al inicio unificado.

