# Módulo Conversaciones WhatsApp

Referencia técnica de las dos vistas espejadas que sostienen el chat agéntico:
`/whatsapp/conversaciones/` (abiertas) y `/whatsapp/conversaciones-finalizadas/`.
Cubre vistas, templates, JavaScript de cliente, WebSockets y reglas de negocio.

---

## 1. Overview

El módulo gestiona conversaciones de WhatsApp en vivo y su histórico. Vive en
dos vistas paralelas que comparten layout (`base_chat.html`) y partials, pero
difieren en queryset, footer y acciones permitidas.

**Vistas:**
- (Desde el 2026-12-08 solo dentro de la bandeja única, `conversacionesSinGuardia`; ver § Llaves de red integradas.)
- `whatsapp/view_conversaciones.py` → `conversacionesView(request, canal_fijo=None)` — chats activos
  (`estado_conversacion=0`). Con `canal_fijo` ('instagram'/'tiktok') el mismo inbox se acota a las
  sesiones de ese proveedor: `/instagram/conversaciones/` y `/tiktok/conversaciones/` son wrappers
  directos (2026-07). Por eso el JS de `listado.html` usa `{{ ruta }}` (request.path) y NO URLs
  hardcodeadas a `/whatsapp/conversaciones/` — mantener esa regla al agregar acciones.
  Desde 2026-07-09 el filtro base del listado y el badge `total_sin_leer` usan el queryset
  `sesiones` (ya acotado por `canal_fijo`), NO `sesiones_visibles(...)` directo: antes, un canal
  sin sesiones (`sesion_seleccionada=None`, caso TikTok) mostraba conversaciones de TODOS los
  canales. El modal `#modalSinSesiones` de `listado.html` también es per-canal (copy + link a
  `/instagram/sesiones/` o `/tiktok/sesiones/`). Mantener ese scoping al agregar filtros.
- `whatsapp/view_conversaciones_finalizadas.py` → `conversacionesFinalizadasView(request, canal_fijo=None)`
  — chats cerrados (`estado_conversacion=1`). Acepta `canal_fijo` igual que activas (2026-07-16).
- `whatsapp/view_conversaciones_pendiente_reconexion.py` → `conversacionesPendienteReconexionView(request, canal_fijo=None)`
  — chats pendientes de reconexión. Acepta `canal_fijo` igual que activas (2026-07-16).

**Aislamiento por canal (2026-07-16):** cada red solo ve lo suyo.
- Sin `canal_fijo` (inbox `/whatsapp/`) las sesiones se filtran a
  `PROVEEDORES_WHATSAPP = ('baileys', 'meta')` — ya no aparecen sesiones de
  Instagram/Messenger/TikTok en el selector del inbox WhatsApp.
- `canal_conversacion_permitido(sesion, canal_fijo)` (`view_conversaciones.py`)
  valida que una conversación pertenezca al canal del inbox. Se aplica en las 3
  vistas a: `action=ver_mensajes` (responde `{'error': True, 'canal_invalido': True}`),
  el `contactoId` guardado en `request.session` (se ignora si es de otro canal)
  y el deep-link `?conv=<token>` (no auto-abre convs de otro canal).
- Las claves de `localStorage` que recuerdan la última conv abierta van
  namespaced por canal: `wa_last_conv_finalizada[_<canal>]`,
  `wa_last_conv_pendiente[_<canal>]` y la cola offline `wa_offline_queue[_<canal>]`
  (sufijo solo cuando hay `canal_fijo`; WhatsApp conserva la clave histórica).
  Antes la clave compartida hacía que `/facebook/conversaciones-finalizadas/`
  auto-abriera la última conversación de WhatsApp. El handler `success` de
  `cargarMensajes` en finalizadas/pendientes ahora limpia la clave y muestra el
  `message` cuando el server responde `error: true`.
- `base_chat.html` tiene rama `messenger` en el brand del navbar (ícono
  `fa-facebook-messenger` + "Messenger Workspace"); antes caía al default
  "WhatsApp Workspace".

**Botón "WhatsApp Web" solo en canal WhatsApp (2026-07-16):** en los 3 listados
(`listado.html`, `listado_expirado.html`, `listado_pendiente_reconexion.html`)
el `#btn-wa-web` se oculta cuando hay `canal_fijo` — antes el PSID/IGSID pasaba
el filtro de dígitos y FB/IG/TikTok mostraban un link wa.me/ inválido.

**Traza de envíos del panel (2026-07-16):** el action `send` de
`view_conversaciones.py` mide la duración del `service.send_*` y registra
`TrazaMensajeIA` (etapa `error_general`, detalle `accion=send_panel` con
proveedor/duración/error/status) cuando falla o tarda >5s — revisar
`/whatsapp/trazas/` para diagnosticar "no se envió"/"demoró" en Messenger/IG.

**Acción `consultar_datos_red` (2026-07-16):** ítem "Consultar datos de la red"
(id `consultar_datos_red`, clase `form_modal`) en el offcanvas de acciones
(activas) y en el dropdown de finalizadas — usa el flujo `formModal` genérico.
GET `?action=consultar_datos_red&id=<conv>` (acepta `pk` o `id`) → handler
compartido `funcionesWhatsappConversacion.consultar_datos_red(request,
canal_fijo)`: consulta en vivo al proveedor y devuelve `{result, data: html}`
renderizando `whatsapp/conversaciones/_modal_datos_red.html` — modal de dos
columnas estilo formulario: izquierda lo que respondió la red (cada campo con
su origen: endpoint Graph / campo del webhook) y derecha lo guardado en BD con
`tabla.campo` (`whatsapp_contacto.contacto_nombre`, `external_id`, `canal`,
`meta_user_id`, `whatsapp_conversacionwhatsapp.proveedor_atencion`, etc.), con
ambas fotos para comparar. Por proveedor: Messenger → User Profile API
(nombre/foto; fallback `GET /{page_id}/conversations?user_id=<psid>` →
`participants.name` cuando la app no tiene Advanced Access y el GET directo al
PSID da error 100.33); Instagram → name/username/foto + follower_count y flags
follow (según permisos); WhatsApp Cloud → sin endpoint de perfil (solo push
name + meta_user_id guardados); Baileys → `getUserImage` del Node +
nombre/alias de `contacts_list`; TikTok → solo lo que trajo el webhook. En
fallo Meta el mensaje incluye el error crudo de Graph + diagnóstico del token
(`meta/perfiles.py::diagnosticar_token` — GET /me: vivo y a qué página
pertenece) + page_id/PSID. Si obtiene nombre/foto y el contacto no los tenía,
los persiste. Valida `puede_ver_conversacion` + `canal_conversacion_permitido`.
La lógica de consulta vive en `_datos_red_de(conversacion)` (levanta NameError
con mensaje diagnóstico) y la autorización en `_conversacion_para_datos_red`.
El modal incluye botón "Actualizar contacto con estos datos" → POST
`action=aplicar_datos_red` (`aplicar_datos_red(request, canal_fijo)`): a
diferencia del GET (solo completa lo que falta), SOBREESCRIBE
`contacto_nombre`/`contacto_foto` con lo que devuelva la red; el JS cierra el
modal, actualiza header/sidebar y muestra Swal. El enriquecimiento automático
del webhook usa cache key `perfil_social_v2_<canal>_<sender>` (v2 = bust tras
agregar el fallback de Conversations, para reintentar perfiles que habían
quedado cacheados como fallo).

**Contactos por red (2026-07-16):** `whatsapp/view_contacto.py::contactoView`
acepta `canal_fijo`. Sin él (módulo `/whatsapp/contacto/`) filtra sesiones a
`PROVEEDORES_WHATSAPP`; con él, al proveedor de la red. Wrappers:
`/facebook/contactos/`, `/instagram/contactos/`, `/tiktok/contactos/`
(`<app>/view_contactos.py`). El filtro aplica al listado, duplicados,
combo de sesiones y form de alta; en canales sociales el template oculta
"Nuevo contacto"/"Importar" (los contactos nacen del webhook). Para usuarios
staff no-superuser hay que registrar el módulo (url `/facebook/contactos/`,
etc.) en Seguridad → Módulos y asignarlo al grupo.

**Proveedores de transporte** soportados (snapshot en `ConversacionWhatsApp.proveedor_atencion`):
Meta Cloud API, Baileys (Node), Instagram DM, Messenger. Selección vía dispatcher
`get_whatsapp_service(sesion)` (`whatsapp/services.py:604`).

**Dataflow de alto nivel:**

```
ENTRANTE
Meta/Baileys → POST /whatsapp/meta_webhook/  ó  /whatsapp/webhook_handler/
  → procesar_mensaje.process_incoming_message()
  → persiste MensajeWhatsApp + actualiza Conversacion + EstadisticasConversacion
  → channel_layer.group_send → ChatConsumer + SessionRoomConsumer
  → frontend recibe HTML por WS → reemplaza DOM

SALIENTE
JS (composer) → POST /whatsapp/conversaciones/ action=send
  → get_whatsapp_service(sesion).send_text_message() / send_media_message()
  → API externa
  → persiste MensajeWhatsApp con agente=request.user, ia_generado=False
  → JsonResponse con HTML parcial → JS lo inyecta en #mensajes-container
```

**URLs** (`whatsapp/urls.py:39-45`, `95-99`):

| Ruta | Vista |
|------|-------|
| `/whatsapp/conversaciones/` | `conversacionesView` |
| `/whatsapp/conversaciones-finalizadas/` | `conversacionesFinalizadasView` |
| `/whatsapp/webhook_handler/` | Webhook entrante Baileys |
| `/whatsapp/meta_webhook/` | Webhook entrante Meta |

WebSocket routes (`whatsapp/routing.py:4-7`):

| Ruta | Consumer | Grupo channel layer |
|------|----------|---------------------|
| `ws/chat/<conversacion_id>/` | `ChatConsumer` | `chat_<id>` |
| `ws/session/<session_id>/` | `SessionConsumer` | `whatsapp_session_<sid>` |
| `ws/sessionroom/<session_id>/` | `SessionRoomConsumer` | `whatsapp_sessionroom_<sid>` |

---

## 2. Modelos clave

Solo los campos que tocan estas vistas. Catálogo completo en `whatsapp/models.py`.

### `SesionWhatsApp` (`models.py:60`)
- `proveedor` — `'baileys'|'meta'|'instagram'|'messenger'`. Determina dispatcher.
- `es_meta` / `es_baileys` — properties helper. Usar siempre estas, nunca campos crudos.
- `numero` — número WhatsApp visible (también discrimina mensajes salientes).
- `session_id` — UUID Baileys o `phone_number_id` Meta.
- `activo` — pausa toda la sesión (corta webhooks entrantes).
  **Sesión pausada = sin envíos desde el panel** (para no consumir saldo en Meta):
  `sesion_pausada(sesion)` + `MENSAJE_SESION_PAUSADA` en `funcionesWhatsappConversacion.py`
  cortan con error `send`, `reenviar_mensaje`, `enviar_plantilla_meta`, `reiniciar-flujo`
  (abiertas), `send` de finalizadas, `enviar_plantilla_reconexion` y `sendMensajeProgramado`
  (`view_contacto.py`). En `tomar-conversacion` / `asignar-conversacion` la asignación se
  hace igual pero se omite la presentación/handoff al cliente. Toda acción nueva que envíe
  al cliente debe respetar este guard. Desde 2026-11-28 también cortan `menu_rapido_enviar`
  (`view_sesiones.py`), `editar_mensaje` / `eliminar_mensaje`, `toggle-bot` y el reparto y la
  reasignación masivos con la cuenta en pausa elegida; `marcar-resuelto` cierra sin despedida.
  **Pausar no oculta el historial**: la bandeja sigue mostrando la cuenta y sus conversaciones
  en solo lectura (ver "Cuentas en pausa: se leen, no se responden").
- `min_sesion` — minutos antes de marcar conversación como expirada (default 10).
- `modo_bot` — `'ia'|'tradicional'|'ninguno'`. Define si responde IA o flujo CRM.
- `agente_ia` — FK a `crm.AgentesIA`.
- `config_meta` — OneToOne con `ConfigMeta` (solo para Meta).

### `Contacto` (`models.py:195`)
- `sesion` (FK), `from_number` (`XXX@s.whatsapp.net` Baileys o wa_id Meta),
  `contacto_numero`, `contacto_nombre`, `contacto_foto`.
- `referral_meta` — JSON CTWA (Click-to-WhatsApp ad) si entró por anuncio.

### `ConversacionWhatsApp` (`models.py:398`)
**Estado:**
- `estado_conversacion` — `0=Activa`, `1=Cerrada`. Filtro principal de cada vista.
- `conversacion_finalizada`, `despedida_enviado` — flags auxiliares.

**Tiempos:**
- `fecha_registro` — base para la ventana de gracia de 6h.
- `fecha_fin_conversacion`, `duracion_conversacion`, `fecha_hora_expira`.

**IA / agente:**
- `ai_activo` — true si la IA puede responder. Auto-pausa al asignar humano.
- `asignado_a`, `primer_agente` (FK Usuario).
- `bloquear_cierre` — opta-out del cierre automático por inactividad.

**Análisis post-cierre:**
- `clasificacion` (int 0-5), `sentimiento`, `puntuacion_sentimiento`.

**Atribución:**
- `origen_canal`, `referral_source_type`, `ctwa_clid`, `ad_id`, `campaign_id`.

**Snapshot transporte:**
- `proveedor_atencion` — se congela al crear; aunque la sesión migre, la conv
  mantiene su transporte. No reescribir.

**Manager custom** (`whatsapp/models_querysetmanagers.py:19`):

```python
ConversacionWhatsApp.objects.sin_expirar  # estado_conversacion=0 + no expirada
ConversacionWhatsApp.objects.expirado     # estado_conversacion=1
```

### `MensajeWhatsApp` (`models.py:887`)
- `conversacion` (FK), `remitente` (número), `mensaje`, `tipo` (`texto|imagen|audio|video|documento|sticker|ubicacion|contacto`).
- `archivo` (FileField), `archivo_url`.
- `mensaje_id_externo` — único; sirve de idempotencia ante reintentos del webhook.
- `estado_envio` — `pendiente|enviado|entregado|leido|fallido`.
- `agente` (FK Usuario, quién respondió), `ia_generado` (bool).
- `editado`/`fecha_edicion`, `eliminado`/`fecha_eliminacion`.
- `leido`, `fecha_leido`.

### `PlantillaWhatsApp` (`models.py:1371`) + `ConfigMeta` (`models.py:1251`)
Solo lo que toca el flujo de plantillas en finalizadas:
- `nombre`, `idioma`, `categoria` (`UTILITY|MARKETING|AUTHENTICATION`).
- `cuerpo`, `footer`, `header_tipo` (`NONE|TEXT|IMAGE|VIDEO|DOCUMENT`), `header_contenido`.
- `variables_json`, `botones_json`.
- `estado_meta` — solo se listan `'APPROVED'`.
- `veces_enviada` — telemetría de uso.
- `ConfigMeta.access_token` (encriptado), `phone_number_id`, `waba_id`.

### Constantes (`models.py:357`, `377`)

```python
ESTADOS_CLASIFICACION = (
    (0, 'Sin Clasificar'), (1, 'Lead'), (2, 'Prospecto'),
    (3, 'Oportunidad'),    (4, 'Cliente'), (5, 'No Interesado'),
)

SENTIMIENTO_CHOICES  # muy_positiva / positiva / neutral / tibia / pasiva / negativa / agresiva
```

### Otros relevantes
- `EstadisticasConversacion` (`models.py:952`) — totales agregados por conv.
- `HistorialAsignacion` (`models.py:971`) — auditoría de quién atendió cuándo.
- `PipelineVenta` (`models.py:1651`), `EtapaPipeline` (`models.py:1666`),
  `ConversacionEnPipeline` (`models.py:1690`) — Kanban CRM.
- `TrazaMensajeIA` (`models.py:1109`) — diagnóstico paso a paso del flujo IA.

---

## 3. Vista de conversaciones abiertas

`whatsapp/view_conversaciones.py`. Decoradores `@login_required` + `@secure_module`.

### Helpers definidos al tope del módulo

| Helper | Línea | Devuelve |
|--------|-------|----------|
| `_estadisticas_conversacion(conv)` | 17 | dict con tokens, mensajes (total/cliente/asesor/IA), duración, estado_badge, primer_agente, + control de respuestas. Lo consume el panel `#stats-panel`. |
| `_control_respuestas(conv)` | 100 | `cr_ia`, `cr_agent`, `cr_agentes` (lista anotada por agente con `Count`). |
| `_tokens_conversacion(conv)` | 122 | Suma simple de tokens entrada/salida/total. |

`view_conversaciones_finalizadas.py:17` los re-importa para reutilizar.

### Flujo inicial de la vista

1. Carga sesiones vía `sesiones_legibles(request.user)` (`whatsapp/permisos_sesion.py`), activas
   primero y después las que están en pausa (antes `sesiones_visibles`, que dejaba fuera las pausadas):
   solo sesiones donde el usuario es dueño (`usuario=`) o participante por
   `PerfilSesionWhatsApp` activo (rol supervisor o asesor). Sin bypass de
   superuser en el selector — un superuser sin participación no ve la sesión
   listada (sí puede abrir cualquier conversación por deep-link:
   `puede_ver_conversacion` mantiene su bypass). Aplica a los tres canales
   (WhatsApp/Instagram/TikTok), finalizadas y pendiente-reconexión.
2. Resuelve sesión seleccionada vía `bandeja.cuenta_en_pausa_pedida(request)` (una cuenta en pausa
   elegida para leer) o `leer_sesion_id(request)` pasado por `bandeja.sesion_global_vigente` (si la
   global guardada quedó en pausa y hay otra activa, se descarta), o el primer match.
3. Soporte `request.session.pop('contactoId')` — usado al volver de finalizadas tras reactivar.
4. Soporte deep-link `?conv=<token>` (`view_conversaciones.py:168-181`):
   token cifrado con `decrypt_sesion_id`. Si la conv está finalizada → redirige
   a `/whatsapp/conversaciones-finalizadas/?conv=<token>` (dentro de la bandeja, a
   `/conversaciones/<red>/cerradas/`), con el token codificado por `urlencode`. Si está activa →
   marca `auto_open_conv_id` para que el JS la abra al cargar.

### Acciones GET (`?action=...`)

| Action | Línea | Propósito | Retorna |
|--------|-------|-----------|---------|
| `ver_mensajes` | 195 | Carga el chat completo + estadísticas + datos del header | JSON `{html, contacto_*, hashed_id, estado_active, es_meta, ...estadisticas}` con `mensajes_partial.html`. Incluye `contacto_opt_out`/`contacto_opt_out_motivo`/`contacto_opt_out_fecha` (de `Contacto`); el JS del chat muestra el badge `#optout-badge` "Sin marketing" en `cm-header-right` cuando el contacto está opt-out. El mismo indicador aparece en el listado de contactos (`contacto/listado.html`, chip `cont-pill is-danger`). Origen del opt-out: keyword BAJA o webhook `user_preferences` de Meta. |
| `ver_estadisticas` | 241 | Solo el bloque de estadísticas (refresh del panel) | JSON con dict de `_estadisticas_conversacion` |
| `cambiar-clasificacion` | 247 | Form modal | JSON + HTML de `form.html` |
| `cambiar-nombre-contacto` | 259 | Form modal | JSON + HTML de `form.html` |
| `asignar-conversacion` | 271 | Form modal con dropdown de agentes (anotados con carga de trabajo). El select usa clase `jselect2` — se inicializa vía `static/js/form-controls-init.js` (incluido en `base_chat.html`), que engancha `shown.bs.modal` con `dropdownParent` al modal; sin ese include el combo queda como select plano sin buscador | JSON + HTML de `form.html` |
| `listar_plantillas_meta` | 280 | Lista plantillas `APPROVED` de `sesion.config_meta` | JSON `{plantillas: [...]}` |
| `guardar-contacto` | (POST) | Ítem "Guardar en contactos" del offcanvas (todos los canales). Red de seguridad idempotente: reactiva `status=True` si el contacto quedó soft-deleted y completa `contacto_numero`/`contacto_nombre` vacíos desde `from_number` — repara los casos en que la conversación se ve pero el contacto no sale en el módulo Contactos | JSON `{error, message}` |
| `ficha_cliente` | 477 | Ficha CRM de la conversación: clientes registrados + form de alta manual con prefill de variables del flujo (`_prefill_ficha_cliente`); solo clientes y orígenes visibles para el equipo (`crm/permisos_cliente.py`) | JSON + HTML de `_modal_ficha_cliente.html` |
| `historial_cliente` / `historial_mensajes` | 471 / 495 | Historial de conversaciones/mensajes del contacto (`funcionesWhatsappConversacion`) | JSON |
| `logs-notificaciones` | (GET) | Avisos de asignación enviados al asesor (interna/correo/WhatsApp) de esta conversación — `crm.LogNotificacionAsignacion`. Item "Avisos al asesor" (`form_modal`) en el dropdown del header, replicado en las 3 copias. La misma tabla se ve por sesión desde el kebab del tablero `/whatsapp/sesiones/` (action `logs_notificaciones` en `view_sesiones.py`) | JSON `{result, data}` con `_modal_logs_notif.html` |

**Ficha estricta por conversación:** `_clientes_de_conversacion(conv)` (tope del
módulo) solo matchea `Q(conversacion_origen=conv) | Q(origenes__conversacion=conv)`.
Clientes del mismo contacto registrados en conversaciones anteriores NO aparecen
— la vista finalizadas reusa el mismo helper. El alta manual
(`POST action=crear_cliente_manual`) delega en `crm.funciones_cliente.cliente_upsert`,
que crea el `ClienteOrigen` amarrado a la conversación (unique `cliente+conversacion`).

### Acciones POST (`action=...`)

| Action | Línea | Mutación principal | Side effects |
|--------|-------|---------------------|--------------|
| `send` | 323 | Persiste `MensajeWhatsApp` con `agente=request.user`, `ia_generado=False` | Llama service según proveedor, registra `primer_agente` si no existe, **setea `ai_activo=False`** (al escribir un humano desde plataforma se desactivan IA y flujo tradicional — `procesar_mensaje` gatea ambos por ese flag), log |
| `tomar-conversacion` | (POST) | El primer asesor que toca "Tomar" queda como `asignado_a` (UPDATE condicional `asignado_a__isnull=True` = atómico ante clicks simultáneos) + `ai_activo=False` + `primer_agente` si vacío + `HistorialAsignacion` | Broadcast a `whatsapp_sessionroom_<sid>` para que el botón desaparezca en las demás pantallas; si perdió la carrera responde `{error, tomada_por}` |
| `enviar_plantilla_meta` | 403 | Persiste mensaje renderizado con placeholders sustituidos | Solo Meta + plantilla `APPROVED`. También setea `ai_activo=False` (envío humano desde plataforma desactiva IA + flujo tradicional); idem el `send` de finalizadas. La plantilla de RECONEXIÓN (`enviar_plantilla_reconexion` en `funcionesWhatsappConversacion.py`) NO lo hace — su flujo pendiente_reconexion se maneja aparte. **Reinicio de flujo por reconexión**: si la sesión es `tradicional`/`hibrido` y la ventana Meta estaba **caducada** al enviar (`_bloqueo_ventana_meta`), marca `ConversacionWhatsApp.reiniciar_flujo_al_responder=True`; cuando el cliente responde, `procesar_mensaje` reactiva `ai_activo=True`, limpia el flag y corre `reiniciar_flujo_tradicional(conv)` (menú desde nodo_inicio) en vez de dejar el bot pausado en silencio. El flag distingue este caso del bot pausado a mano por un asesor. **Campo nuevo → requiere `makemigrations whatsapp` + `migrate` (lo corre el developer).** |
| `cambiar-clasificacion` | 483 | `clasificacion` | Form save + log |
| `cambiar-nombre-contacto` | 497 | `Contacto.contacto_nombre` | Form save + log |
| `asignar-conversacion` | 512 | `asignado_a`, `fecha_asignacion`, **`ai_activo=False`**, `nota_interna` | Crea `HistorialAsignacion` + `Notificacion` al agente; envía mensaje de handoff vía service con `simularEscritura=True` y lo **persiste + difunde por WS** (`_persistir_y_difundir_automatico` — sin eso el mensaje llegaba al cliente pero no aparecía en el historial del panel, sobre todo en Meta que no rebota por webhook). Idem la presentación de `tomar-conversacion` |
| `toggle-bot` | 594 | Invierte `ai_activo`; al activarlo vuelve al bot por `funciones_atencion.devolver_al_bot` (libera el menú en manos del asesor; lote 6) | — |
| `toggle-bloquear-cierre` | 601 | Invierte `bloquear_cierre` | — |
| `reiniciar-flujo` | 608 | Llama `crm.motor_flujo_chatbot.reiniciar_flujo_tradicional()` | Solo si `sesion.modo_bot in ('tradicional','hibrido')`. **Gate ventana Meta 24h**: antes de intentar enviar corre `_bloqueo_ventana_meta(conv)`; si está caducada devuelve `{error:True, requiere_plantilla:True}` con copy "envía una plantilla aprobada" en vez de reventar en el transporte (el free-form del saludo lo rechaza Meta). En éxito devuelve `respuestas_enviadas` (int) — el JS solo loguea el conteo si viene `!= null` |
| `marcar-resuelto` | 633 | `conversacion.cerrar(enviar_despedida=True)` | Resume IA + envía despedida + cierra |
| `terminar-sin-despedida` | 655 | `conversacion.cerrar(enviar_despedida=False)` | Cierra silenciosamente |
| `transcribe_audio` | 665 | Llama `WhatsAppService.transcribe_audio(msg, 'small', lang)` | Whisper local en background; al terminar broadcast WS. Candado atómico en Redis `transcribiendo_<msg_id>` (`estado_compartido.add`, TTL 5 min; clave en `services.clave_transcripcion`) contra doble-click; se toma después de autorizar y se suelta si el arranque o la transcripción fallan, así el usuario puede reintentar enseguida — el re-render del chat por WS pierde el spinner y el usuario re-pulsaba, duplicando transcripciones; va en Redis porque el segundo clic puede caer en otro worker. El modelo Whisper se cachea en memoria por tamaño (`transcribe_whatsapp_audio._MODELOS_WHISPER`) — antes se recargaba en CADA audio (10-60s extra) |
| `feedback-mensaje` | 675 | Crea `FeedbackMensajeBot`. Si incorrecto + corrección → crea `FaqAgente` aprobada y la agrega al vectorstore FAISS | — |
| `cambiar_estado_atencion` / `posponer_conversacion` / `reabrir_conversacion` | `_gestionar_atencion` (~256) | Solo estado de **bandeja** (`estado_atencion` abierta/pendiente/resuelta + `snooze_hasta`). **No** reabren la ventana Meta, **no** reactivan el bot, **no** escriben al cliente. Las tres devuelven `message` explícito (ej. "Conversación marcada como Abierta en la bandeja"); el JS (`setEstadoAtencion`/`posponerConversacion`/`reabrirConversacion`) muestra `mensajeSuccess` + refresca la lista vía `window.cargarConversaciones()` — antes en éxito no decían ni refrescaban nada |

### Listado (`view_conversaciones.py:762-867`)

**Filtros Q base** (línea 768):

```python
filtros = Q(
    contacto__status=True, status=True,
    contacto__sesion__usuario__id=request.user.id,
    contacto__sesion__status=True,
    estado_conversacion=0,
)
```

**Filtros opcionales por query param:**
- `?sesion=<encrypted_id>`
- `?criterio=<str>` — ICONTAINS sobre `contacto_numero` o `contacto_nombre`
- `?clasificacion=<int>`
- `?sin_responder=1` — Subquery sobre el último mensaje, excluye los que mandó la sesión
- `?mis_conv=1` — `asignado_a=request.user`
- `?asesor=<user_id>` — `asignado_a_id=<id>`. El dropdown "Asesor" del sidebar
  solo se renderiza con vista completa (`es_vista_completa`); candidatos salen
  de `PerfilSesionWhatsApp` de la sesión seleccionada (dedupe por usuario). En
  deep-link (ej. desde "Carga de asesores") si el `<user_id>` ya no es perfil
  activo pero tiene conversaciones asignadas, se agrega como candidato para que
  el chip resuelva su nombre. La vista expone `nombre_asesor_filtro` y el chip lo
  muestra como "Asesor: <nombre>" (etiqueta base fija con `data-label-base`). El
  JS arma `load_conversations` desde `filtros_activos_qs` (los filtros activos sin
  el fragmento `&sesion=`), no con un replace sobre el token firmado.
- `?sin_asesor=1` — chip "Sin asesor": `asignado_a__isnull=True`. El chip solo se
  renderiza con vista completa (`mostrar_filtro_asesor`) y muestra el contador
  `total_sin_asesor` (mismo alcance que los contadores de abiertas/finalizadas).
- `?por_caducar=1` — chip "Por caducar": ventana Meta de 24h a la que le quedan
  menos horas que el aviso configurado en la sesión. Se filtra en el branch load
  sobre la anotación `fecha_ultimo_entrante` (último entrante entre `24-N` y 24h
  de antigüedad) + `sesion__proveedor='meta'`. El umbral `N` sale de
  `SesionWhatsApp.horas_aviso_por_caducar` vía
  `funcionesWhatsappConversacion.horas_aviso_de_sesion(sesion)` — **6h por
  defecto**, rango 1-23, se edita en el modal "Editar sesión" de
  `/whatsapp/sesiones/` (campo "Avisar cuando falten (horas)", solo sesiones
  Meta) y lo valida `view_sesiones`.
- `?caducada=1` — ventana Meta de 24h **ya vencida por completo**
  (`fecha_ultimo_entrante <= now - 24h` + `sesion__proveedor='meta'`). Espejo del
  gate `_bloqueo_ventana_meta`. **No es un chip**: es la base fija de la pestaña
  dedicada **Caducadas** (`/whatsapp/conversaciones-caducadas/`, ver §Pestañas).
  Al abrir una conversación caducada, el composer se **bloquea** (ver §5).

**Caducadas independiente del timer interno (clave):** "caducada" se define por
la **ventana Meta de 24h** (último entrante), NO por `fecha_hora_expira`/`expirado`.
Con `min_sesion≈1440` ambos coincidían y las caducadas quedaban `expirado=True` →
ocultas de `sin_expirar` (la pestaña marcaba 0 teniendo cientos). Por eso:
- La vista Caducadas parte del **manager base** (`ConversacionWhatsApp.objects`,
  no `sin_expirar`) + `estado_conversacion=0` + `conversacion_finalizada=False`
  + Meta + `fecha_ultimo_entrante <= now-24h`. Así surgen aunque `expirado=True`.
- **Abiertas EXCLUYE las caducadas** (`qs.exclude(proveedor='meta',
  fecha_ultimo_entrante<=now-24h)` en el branch load, y el badge `total_abiertas`
  igual). Quedan **disjuntas**: `<24h` Abiertas · `>24h` Caducadas.
- Badge `total_caducadas` (mismo scope que los otros contadores) en la pestaña,
  refrescado por AJAX (`load_conversations` lo devuelve). Solo se computa en la
  vista Abiertas/Caducadas (`conversacionesView`); las vistas finalizadas/
  pendientes muestran la pestaña sin contador.
- El cron de cierre por inactividad (`fecha_hora_expira`) es ortogonal: sigue
  respetando las asignadas a un humano. Para que las caducadas **sin asignar**
  tampoco se autocierren hay que apagar el timer interno de la sesión
  (`min_sesion=0` + `dias_cierre_higienico=0`).

**Pestaña "Caducadas"** (`/whatsapp/conversaciones-caducadas/`): cuarta pestaña
del inbox junto a Abiertas/Finalizadas/Pendientes. **Comparte layout y template
con Abiertas** (`base_chat.html` + `listado.html`) porque las caducadas siguen
siendo conversaciones **activas** (`estado_conversacion=0`) con chat/composer —
por eso NO clona el template (evita duplicar ~4000 líneas, coherente con la
unificación 2026-07-15). La vista es el wrapper
`conversacionesCaducadasView` → `conversacionesView(request,
forzar_caducada=True)`, que fuerza `filtro_caducada='1'` server-side (robusto:
persiste aunque los chips rápidos reseteen `filtroActivo`) y setea
`data['vista_actual']='caducadas'`. El template renderiza la pestaña activa según
`vista_actual` (Abiertas pasa a link, Caducadas a botón activo). Solo se muestra
en el inbox WhatsApp (`branding.tiene_caducadas=True` solo para `canal_fijo=None`;
Instagram y Messenger no tienen plantilla para retomar: su ventana se trata aparte, ver
§Ventana de 24 h de Instagram y Messenger). Ruta registrada en
`whatsapp/urls.py` (`sub_urls`) — staff no-superuser necesita el módulo
`/whatsapp/conversaciones-caducadas/` en Seguridad (como finalizadas/pendientes).

**Exportar Caducadas a Excel (2026-07-28):** chip `#btn-exportar-caducadas`
("Exportar Excel", clase `cs-chip-export`) al final de `#filtros-rapidos` en
`listado.html`, renderizado solo con `vista_actual == 'caducadas'`. El JS arma
`{{ ruta }}?exportar_excel=true` agregando `sesion`, `criterio` y `filtroActivo`
— mismos parámetros que `cargarConversaciones`, así el archivo respeta lo que el
asesor ve en pantalla. Server-side el branch vive en `conversacionesView` justo
antes de `load_conversations` y solo dispara con `filtro_caducada` activo (la
vista Abiertas no exporta). La lógica está en
`whatsapp/funciones_conversaciones_excel.py`:
- `queryset_caducadas_export(filtros)` — parte del **manager base** (igual que el
  listado, no `sin_expirar`), acota a `proveedor='meta'` +
  `fecha_ultimo_entrante <= ahora - 24h`, y resuelve por `Subquery` el último
  mensaje **entrante** (`exclude(remitente=sesion.numero)`) y el último
  **saliente** (`remitente=sesion.numero`) con su fecha y tipo — sin N+1.
- `exportar_caducadas_excel(qs)` — Workbook openpyxl (hoja `Caducadas`, header
  bold + `freeze_panes`). Columnas: Cod · Contacto · Número · **WhatsApp**
  (celda con `hyperlink` a `https://wa.me/<solo dígitos>`, estilo `Hyperlink`,
  texto "Abrir chat") · Sesión · **Asesor asignado** (`asignado_a` con fallback a
  `primer_agente`, "Sin asesor" si no hay) · **Última respuesta enviada** +
  fecha · **Último mensaje del cliente** + fecha · Ventana Meta venció.
  Los adjuntos sin cuerpo salen etiquetados (`[Imagen]`, `[Audio]`, …) vía
  `ETIQUETA_POR_TIPO`; los textos se cortan a 1000 chars.
  Ojo: "última respuesta enviada" es el último saliente **sea del asesor o del
  bot** (se filtra por `remitente == sesion.numero`, que no distingue origen).
  Para separar humano de automático habría que sumar subqueries sobre
  `MensajeWhatsApp.es_automatico` / `ia_generado` / `agente`.
- **USE_TZ=False** (está comentado en `settings.py`): los datetimes del proyecto
  son naive. Por eso `_fecha()` solo aplica `timezone.localtime()` si el valor
  es aware, y el nombre del archivo usa `timezone.now().date()` y NO
  `timezone.localdate()` — esa función revienta con naive datetimes
  (`ValueError: localtime() cannot be applied to a naive datetime`).
Mismo patrón que `autenticacion.funciones_usuario.exportar_usuarios_excel`
(openpyxl + `HttpResponse` con `Content-Disposition`) y deja traza con `log()`.

**Reactivar en finalizadas de Messenger/Instagram (fix 2026-07-28).** Reporte:
"en `/facebook/conversaciones-finalizadas/` no tenemos opción de revivir
conversaciones". Eran dos problemas encadenados en `listado_expirado.html`:
- El aviso `#bloqueo-reactivar-aviso` y todo el footer vivían dentro de
  `if (r.es_meta === true)`, o sea **solo WhatsApp Cloud**. Messenger e Instagram
  caían al `else`, que hace `$('#chat-footer').hide()`. Como el botón
  `#reactivar-btn` ya se oculta cuando `reactivar_bloqueada`, la pantalla
  quedaba **muda**: ni botón ni explicación. Ahora hay una rama
  `else if (proveedor === 'messenger' || 'instagram')` que muestra el footer con
  el aviso y esconde `#footer-plantillas-row` (las plantillas son de WhatsApp;
  Messenger/IG no tienen forma de reabrir fuera de ventana). El backend expone
  `proveedor` en la respuesta de `ver_mensajes`.
  **Ojo con el DOM:** `#bloqueo-reactivar-aviso` está DENTRO de `#chat-footer` —
  para mostrar el aviso hay que mostrar el footer, no ocultarlo.
- `_bloqueo_reactivar()` medía la ventana desde `fecha_registro` (creación de la
  conversación) en vez del **último mensaje entrante**, al revés que
  `_bloqueo_ventana_meta()`. Una conversación abierta hace 5 días con el cliente
  escribiendo hace 10 minutos quedaba bloqueada para siempre. Ahora usa el último
  entrante con fallback a `fecha_registro`. Medido al aplicarlo: **0 de 949
  finalizadas cambiaron de estado**, así que es correctitud a futuro, no un
  desbloqueo masivo.

Lo que el fix **no** hace: revivir conversaciones fuera de ventana. Si el cliente
escribió hace más de `HORAS_VENTANA_REACTIVAR` (23h), Meta rechaza el envío y no
hay plantilla de reapertura para Messenger/IG — la única salida es que el cliente
escriba de nuevo. El fix hace que la UI lo diga en vez de no mostrar nada.

### Ventana de 24 h de Instagram y Messenger (bandeja abierta)

Meta solo acepta respuestas de Instagram y Messenger dentro de las 24 h desde el último mensaje del cliente
(`HORAS_VENTANA_META_CUSTOMER_SERVICE`) y no hay plantilla para retomar. Antes, la bandeja abierta no lo
controlaba (`_bloqueo_ventana_meta` es solo de WhatsApp Cloud): el asesor escribía, Meta rechazaba y solo se veía
un error genérico.

- `funcionesWhatsappConversacion.bloqueo_ventana_social(conv)` → `(bloqueada, vence_en)` solo para sesiones
  `instagram`/`messenger`, medido desde el último mensaje cuyo remitente no es `sesion.numero`. Sin ningún mensaje
  del cliente (por ejemplo, la abrió una respuesta privada a un comentario) devuelve `(False, None)` y Meta decide.
  `mensaje_ventana_social(conv, vence_en)` arma el texto con la red y la fecha.
- Corta antes de llamar a Meta en `send`, `reenviar_mensaje` y `reiniciar-flujo` con
  `{error: True, ventana_social: True, message}` (sin `requiere_plantilla`, porque no hay plantilla).
- `ver_mensajes` devuelve `social_bloqueada`, `vence_social` y `mensaje_ventana_social`. `listado.html` llama
  `aplicarBloqueoVentanaSocial()` después de `aplicarBloqueoCaducado()`: bloquea el compositor y muestra
  `#composer-ventana-social-banner` (texto con `.text()`, botón Finalizar). Si un envío vuelve con
  `ventana_social`, el mismo aviso aparece sin recargar.
- No toca la pestaña Caducadas ni los contadores (siguen siendo solo WhatsApp), ni la presentación del asesor al
  tomar o asignar, que ya ignoran el fallo de envío.
- `reiniciar-flujo` pedía `select_related('sesion', 'contacto')`, pero `sesion` no es un campo de la conversación:
  con la cuenta activa respondía siempre con error. Ahora usa `select_related('contacto__sesion')`.
- Límite conocido: los toques de botón (postback) y los referral sin mensaje no se guardan como `MensajeWhatsApp`,
  así que no cuentan como último mensaje del cliente. Si el cliente escribió hace más de 24 h y hoy solo toca un
  botón, la bandeja bloquea aunque Meta aceptaría. Para medirlo bien haría falta guardar la última interacción.
- Tampoco cubre todavía la bandeja de Finalizadas (`view_conversaciones_finalizadas.py`), y el aviso no se quita
  solo si el cliente escribe con el chat abierto (igual que Caducadas de WhatsApp): se quita al volver a abrirlo.
- Pruebas: `whatsapp/test_ventana_social.py`.

**Alerta "por caducar" del panel** (`/panel/`): `seguridad/view_index.py` publica
`alertas_por_caducar` / `total_por_caducar` a partir de
`funcionesWhatsappConversacion.conversaciones_por_caducar_por_sesion(usuario, sesiones)`.
- Una entrada **por sesión Meta** con `total`, `horas_aviso`, `vence_en` (la que
  cierra primero), `sesion_token` y `conversacion_token`. Mismo criterio y mismo
  umbral por sesión que `?por_caducar=1` (`horas_aviso_de_sesion`, default
  `HORAS_AVISO_POR_CADUCAR=6` sobre `HORAS_VENTANA_META_CUSTOMER_SERVICE=24`),
  así que el conteo del panel y el listado del inbox no se contradicen.
- El alcance pasa por `filtro_conversaciones_por_rol(usuario, sesion)`: el asesor
  solo cuenta las suyas; supervisor y dueño de la sesión cuentan todas.
- Se calcula **antes** del corte `es_administrativo()` de la vista: el asesor no ve
  el resto del panel pero sí esta alerta, que es la que tiene que atender.
- Cada tarjeta enlaza a `/whatsapp/conversaciones/?sesion=<token>&por_caducar=1`;
  cuando queda una sola conversación usa el deep-link `?conv=<token>` para abrir
  su ventana directamente.

**Acción masiva `asignacion-automatica-masiva`** (botón "Asignación automática",
al lado del chip "Sin asesor"): reparte asesor a todas las conversaciones
abiertas sin asignar de la sesión visible. Sale solo si
`permisos_sesion.puede_asignar_masivo(user, sesion)` → permiso por sesión
`PerfilSesionWhatsApp.puede_asignar_masivo_asesores` (superusuario siempre), que
se marca con el switch "Asignación masiva" del modal "Usuarios asignables" de
`/whatsapp/sesiones/` (acción `toggle_asignacion_masiva`).
- Handler: `asignacion_automatica_masiva_post(request, sesiones, sesion_seleccionada)`
  en `whatsapp/funcionesWhatsappConversacion.py`; el alcance sale de
  `filtro_conversaciones_sin_asesor(usuario, sesiones, sesion_seleccionada)`
  (mismo Q que el chip: sesiones visibles + rol en sesión + abiertas + sin asesor).
- Se despacha **antes** del `transaction.atomic()` de la vista: hace envíos de
  WhatsApp, emails y notificaciones por conversación y no debe encerrarlos en una
  transacción larga.
- Cada conversación pasa por `crm.helpers_asignacion.auto_asignar_agente(conv,
  motivo='masivo', asignador=request.user, avisar_cliente=False, pausar_ia=False)`
  — conserva `HistorialAsignacion` y los avisos al asesor (notificación/webpush +
  email + WhatsApp, logueados en `LogNotificacionAsignacion`). **Es un reparto
  administrativo**: no cierra la conversación, no pausa el bot y no le manda nada
  al cliente. El bot solo se pausa cuando el cliente elige "hablar con un asesor"
  en el flujo.
- El reparto queda justo porque `candidatos_ordenados` se recalcula en cada
  iteración: ordena por asignaciones de las últimas 24h, luego `ultimo_asignado_en`,
  luego carga abierta.
- **Por lotes con barra de progreso**: cada POST procesa `lote` conversaciones
  (`LOTE_ASIGNACION_MASIVA = 10`, tope `LIMITE_ASIGNACION_MASIVA = 200`) y
  devuelve `total_pendientes`, `procesadas`, `asignadas`, `sin_candidato`,
  `restantes` y `continuar`. El inbox encadena lotes en `repartirLoteMasiva()`
  pintando `#modalAsignacionMasiva`, y al terminar recarga la página.
  `continuar` es False si un lote no asignó nada (sin candidatos disponibles),
  para no quedar pidiendo lotes en vano.

**Acción masiva `reasignacion-masiva-asesor`** (botón "Reasignar asesor", mismo
permiso `puede_asignar_masivo`): pasa todas las conversaciones **abiertas** de un
asesor a otro (vacaciones, bajas, rebalanceo). Handler
`reasignacion_masiva_asesor_post`. Escribe `asignado_a` + `fecha_asignacion` +
`HistorialAsignacion`, y manda **una** notificación por lote al asesor destino
(no una por conversación). Tampoco cierra, ni pausa el bot, ni le escribe al
cliente. Lotes de `LOTE_REASIGNACION_MASIVA = 50` con la misma barra de progreso.

**Chips de filtro con dropdown:** `aplicarFiltro()` marca el chip padre
(`.filter-btn.dropdown-toggle`) cuando el filtro viene de un `.filter-link`
(Etapa / Asesor) y le agrega el valor elegido al label. Antes solo buscaba un
`.filter-btn[data-filter=...]`, que no existe para las opciones del dropdown, y
por eso filtrar por asesor no marcaba nada como activo.

**Imágenes del hilo:** los `<a>` de las imágenes en `mensajes_partial.html` y
`mensaje_enviado_partial.html` usan `data-fancybox="chat"` y ya **no** llevan
`target="_blank"` — se abren en el visor Fancybox sin sacar al usuario del chat.
El bind vive en `base_chat.html` y en `base.html` (`Fancybox.bind('[data-fancybox="chat"]')`),
que delega en document, así los mensajes que llegan por websocket también lo usan.

**Orden del listado:** explícito por `contacto__fecha_ultimo_mensaje` DESC
(nulls last), NO por el default `-order` del modelo — el snapshot `order` puede
estar desactualizado (solo se recalcula en save(); ver nota de
procesar_mensaje). Es el mismo dato que muestra el "hace X min" de la card,
así el orden visible siempre coincide.

**AJAX `?load_conversations=1`** (línea 824): retorna el HTML del partial más
`listado_count`, `total_abiertas` y `total_finalizadas` (el JS refresca los
badges de las pestañas en cada recarga).
Optimización con `select_related('contacto', 'contacto__sesion', 'contacto__sesion__config_meta', 'contacto__sesion__config_baileys', 'asignado_a')` + `.distinct()` (línea 830-841) para evitar N+1.

**Conteo `total_sin_leer`** (línea 815) — badge global en el header.

**Conteos `total_abiertas` / `total_finalizadas`** — badges `cs-tab-total` en
las pestañas Abiertas/Finalizadas del sidebar. Mismo alcance de visibilidad
que `total_sin_leer` (rol + sesiones visibles) acotado a la sesión
seleccionada. Abiertas usa el manager `sin_expirar` (el MISMO criterio del
listado) — con `estado_conversacion=0` a secas contaba expiradas-sin-cerrar
que la lista oculta (badge 3, lista vacía en /facebook/). Finalizadas =
`estado_conversacion=1`.

**Expiración por canal:** Messenger y TikTok nunca expiran por inactividad —
`obtener_o_crear_activa` fuerza `fecha_hora_expira=None` aunque la sesión
tenga `min_sesion` (el asesor finaliza a mano). Datos viejos atascados se
reparan con `python manage.py normalizar_conversaciones_social`.

**Contactos por sesión (`view_contacto.py`):** visibilidad = `sesiones_visibles`
(dueño O miembro por `PerfilSesionWhatsApp`), igual que el inbox. Antes
filtraba solo `sesion__usuario=request.user`: miembros no-dueños veían
conversaciones pero cero contactos (típico en canales sociales).

**Render final** (línea 874): `render(request, 'whatsapp/conversaciones/listado.html', data)`.

### Cierre de conversación

Método `ConversacionWhatsApp.cerrar(*, enviar_despedida=True, ...)` en `models.py:677`. Pasos:

1. Resume vía `AgenteResumidor` (idempotente).
2. Calcula `fecha_fin_conversacion` y `duracion_conversacion`.
3. Si `enviar_despedida`: aplica `ReglaFinConversacion` configurada o el
   `mensaje_despedida` de la sesión. No bloquea si falla envío — deja traza.
4. Marca `conversacion_finalizada=True`, `estado_conversacion=1`.

Disparado por: `marcar-resuelto`, `terminar-sin-despedida` y cron job de
inactividad. (`enviar_plantilla_meta` ya NO reactiva ni cierra: deja la conv
finalizada con `pendiente_reconexion=True` — ver flujo de reconexión abajo.)

---

## 4. Vista de conversaciones finalizadas

`whatsapp/view_conversaciones_finalizadas.py`. Misma estructura, filtra
`estado_conversacion=1`, sin `send` directo (el cliente solo puede recibir
plantillas Meta para reanudar el hilo).

### Ventana de gracia 6h (`view_conversaciones_finalizadas.py:19-31`)

```python
HORAS_VENTANA_REACTIVAR = 6

def _bloqueo_reactivar(conversacion):
    if not conversacion.fecha_registro:
        return False, None
    vence_en = conversacion.fecha_registro + timedelta(hours=HORAS_VENTANA_REACTIVAR)
    return timezone.now() > vence_en, vence_en
```

Aplica a tres acciones (`send`, `enviar_plantilla_meta`, `marcar-reactivar`).
Si está bloqueada, la respuesta JSON trae el mensaje al usuario y el frontend
muestra `#bloqueo-reactivar-aviso` con la fecha de vencimiento.

### Acciones GET

| Action | Línea | Diferencia respecto a abiertas |
|--------|-------|-------------------------------|
| `ver_mensajes` | 86 | Añade `reactivar_bloqueada`, `reactivar_vence_en`, `reactivar_horas_ventana`, `es_meta` al payload |
| `ver_resumen_conversacion` | 113 | Render de `modal_resumen_conversacion.html` |
| `cambiar-clasificacion` | 122 | Idem abiertas |
| `listar_plantillas_meta` | 140 | Igual que en abiertas pero el resultado se cachea en JS |

### Acciones POST

| Action | Línea | Comportamiento |
|--------|-------|----------------|
| `send` | 182 | Permitido solo dentro de la ventana 6h (caso raro: agente reactivó manualmente y aún la conv está abierta) |
| `enviar_plantilla_meta` | delega en `enviar_plantilla_reconexion` (`funcionesWhatsappConversacion.py`) | Sustituye `{{N}}` server-side con `_render_cuerpo`, llama `service.send_template`, persiste el mensaje en la MISMA conversación y la marca `pendiente_reconexion=True, reconectada=False` (NO la reabre). Cuando el cliente responde, `obtener_o_crear_activa` REABRE esa misma conversación (estado 0, limpia fecha_fin/despedida/duración, renueva `fecha_hora_expira`, `reconectada=True`) — se conserva historial (plantillas enviadas incluidas) y asesor asignado. Devuelve `{pendiente: true, mensaje_html}` |
| `cambiar-clasificacion` | 365 | Idem abiertas |
| `marcar-reactivar` | 379 | Reset puro: `estado_conversacion=0`, limpia `fecha_fin_conversacion`, `despedida_enviado`, `conversacion_finalizada`, `fecha_hora_expira`, `duracion_conversacion`. Setea `contactoId` en sesión y redirige |

### Listado (`view_conversaciones_finalizadas.py:407-468`)

Filtros adicionales: `?fecha_desde`, `?fecha_hasta`, `?sentimiento`, `?clasificacion`. Usa el manager `ConversacionWhatsApp.objects.expirado` que filtra por `estado_conversacion=1`.

Render: `whatsapp/conversaciones/listado_expirado.html`.

---

## 5. Templates + JavaScript

Bajo `whatsapp/templates/whatsapp/conversaciones/`. Ambas vistas extienden
`base_chat.html`. CSS importado siempre con paths absolutos:

```html
<link rel="stylesheet" href="/static/stylenew/conversacion_plantillas.css">
<link rel="stylesheet" href="/static/stylenew/conversaciones.css">
```

### Tema y template por canal (2026-07-09; unificado 2026-07-15)

> Desde la bandeja v4 (2026-11-26) `base_chat.html` ya no aplica tema por canal: no pone la clase `canal-<canal_fijo>` en el `<body>` ni carga `chat_tema_canal.css`. El acento del espacio de trabajo sale de las variables `--chat-acento*` de `static/css/whatsapp/chat_marca.css`, que toman los colores configurados (`--bs-primary`), con el cian del panel como valor por defecto, y los colores de red quedan solo en íconos, chips y badges. Ver § Bandeja única.

Historia: el 2026-07-09 cada canal tuvo su copia completa del template de inbox
(pedido del usuario de entonces). El 2026-07-15, en la revisión clean-code, el
usuario pidió revertirlo: las 4 copias (whatsapp/IG/TikTok/FB) diferían solo en
8 puntos de branding y cada fix del chat había que replicarlo a mano.

Hoy existe **un único template**: `whatsapp/templates/whatsapp/conversaciones/listado.html`,
parametrizado por el dict `canal_branding` que arma `BRANDING_INBOX_CANAL` en
`whatsapp/view_conversaciones.py` (ícono, nombre del canal para toasts, URL de
sesiones y textos del modal sin-sesiones). Los wrappers solo pasan `canal_fijo`:

| Vista | `canal_fijo` |
|---|---|
| `/whatsapp/conversaciones/` | `None` (default WhatsApp) |
| `/instagram/conversaciones/` | `instagram` |
| `/facebook/conversaciones/` | `messenger` |
| `/tiktok/conversaciones/` | `tiktok` |

Desde 2026-07-16 las pestañas Finalizadas y Pendientes también son per-canal:
cada app (`facebook/`, `instagram/`, `tiktok/`) registra
`conversaciones-finalizadas/` (y `conversaciones-pendiente-reconexion/` solo
en Instagram) como wrappers de las vistas compartidas de `whatsapp/` con su
`canal_fijo` (`facebook/view_conversaciones.py`, etc. — antes las pestañas
mandaban al inbox de WhatsApp). `BRANDING_INBOX_CANAL` ganó las claves
`url_conversaciones`, `url_finalizadas`, `url_pendientes` y
`tiene_pendientes`, y los tres templates (`listado.html`,
`listado_expirado.html`, `listado_pendiente_reconexion.html`) las usan en
tabs, AJAX (`load_conversations`, `ver_mensajes`, `transcribe_audio`,
`_fbUrl`) y modal `#modalSinSesiones` — no volver a
hardcodear `/whatsapp/...` en esos templates. Las respuestas JSON con `url` de
redirección (`marcar-resuelto`, `terminar-sin-despedida`, `send` reactivador,
`marcar-reactivar`, deep-link `?conv=`) también salen de `branding`.
Los nuevos módulos por canal deben registrarse en seguridad (sincronizar
módulos desde `sub_urls`) para usuarios no superuser.

**Messenger y TikTok no tienen Pendientes** (`tiene_pendientes=False`): el
inbox muestra solo Abiertas y Finalizadas, y no existen las rutas
`/facebook|tiktok/conversaciones-pendiente-reconexion/`. El ciclo de vida es
un solo hilo por contacto: el asesor finaliza a mano y, si el cliente vuelve a
escribir, `ConversacionWhatsApp.obtener_o_crear_activa` (whatsapp/models.py)
REABRE la última conversación finalizada del contacto (proveedor 'messenger' o
'tiktok') en vez de crear una nueva — el historial completo queda en el mismo
hilo. WhatsApp e Instagram conservan el flujo clásico (nueva conversación tras
finalizar, salvo sonda `pendiente_reconexion`).

El tema de color por canal sigue viniendo de `base_chat.html`
(`body.canal-{{ canal_fijo }}` + `chat_tema_canal.css`). Para agregar un canal:
entrada en `BRANDING_INBOX_CANAL` + bloque de tema en el CSS — sin copiar HTML.
Un cambio de lógica del inbox ahora se hace **una sola vez**.

Identidad visual (aplica a las tres, vía layout compartido):

- `base_chat.html` agrega la clase `canal-<canal_fijo>` al `<body>`, cambia el
  `chat-brand-sub` ("Instagram Workspace" / "TikTok Workspace"), el ícono de marca
  (`fa-instagram` / `fa-tiktok`) y el `theme-color`.
- `static/css/whatsapp/chat_tema_canal.css` (cargado siempre en `base_chat.html`)
  redefine sobre `body.canal-instagram` / `body.canal-tiktok` las variables
  `--chat-primary*` y burbujas enviadas, más el gradiente del `.chat-brand-icon`,
  el `.conversacion-item.active` y el fondo del toast `#toast-nuevo-mensaje`
  (cuyo fondo default verde vive en ese CSS, no inline).
- El selector de sesiones muestra 🎵 TikTok (`sesion.es_tiktok`).

Sin `canal_fijo` todo queda igual (verde WhatsApp).

### Layout — tres zonas

| Zona | ID raíz | Contenido |
|------|---------|-----------|
| Sidebar | `#chat-sidebar` | Selector sesión, tabs, filtros, búsqueda, lista |
| Main | `#chat-main` | Header, paneles toggleables, mensajes |
| Composer | `#chat-footer` | Form de envío (abiertas) o panel plantillas (finalizadas) |

### Sidebar (compartido)

- `#sesion-selector` con `.cs-session-indicator` (active / paused).
- Tabs cruzados (Abiertas ↔ Finalizadas) — link normal, no SPA.
- Filtros:
  - Abiertas: chips rápidos (`Todas`, `Pendientes`, `Mías`) + dropdown de etapa.
  - Finalizadas: panel colapsable con fecha desde/hasta, sentimiento, clasificación.
- `#search-conversacion` con debounce 500ms.
- `#lista-conversaciones` se hidrata vía AJAX `?load_conversations=true`.

### Header del chat

| ID | Vista | Función |
|----|-------|---------|
| `#contacto-foto`, `#contacto-nombre`, `#contacto-numero`, `#conv-id-badge`, `#conv-fechas`, `#contacto-hashedId` | ambas | Datos del contacto |
| `#dropdowns-btn`, `#btn-estadisticas`, `#btn-control-respuestas`, `#ver-resumen-btn` | ambas | Acciones secundarias |
| `#bot-toggle-container`, `#resolver-btn`, `#asignado-container`, `#tokens-container`, `#referral-container` | abiertas | Solo durante chat activo |
| `#reactivar-btn` | finalizadas | Reset de estado |
| `#btn-wa-web` | finalizadas | Link `https://wa.me/<numero>` con `target="_blank"` — abre el chat del contacto en WhatsApp Web; se hidrata/oculta en `cargarMensajes`/`_resetChat` |

### Paneles colapsables (toggle desde el dropdown)

- `#stats-panel` — total/cliente/agente/IA + tokens entrada/salida + modelo IA + duración.
- `#control-respuestas-panel` — contadores IA vs agente + chips por agente humano.

### Composer

**Abiertas** (`#chat-footer` → form `#form-enviar-mensaje`):
textarea con auto-grow, emoji picker, input de archivo (`#archivo`),
botón plantillas Meta (`#plantillas-btn`). Al enviar, `action=send`.
Al pulsar enviar el JS pausa la IA preventivamente para evitar double-reply.

**Composer bloqueado por ventana Meta vencida (caducada):** cuando `ver_mensajes`
devuelve `meta_bloqueada=True` (= `vence_meta_expirada`), `aplicarBloqueoCaducado()`
(en `listado.html`) deshabilita textarea/emoji/adjuntar/enviar (clase
`cm-composer-caducado` en `#chat-footer`) y muestra `#composer-caducado-banner`
con el contador vivo "Caducada hace Xh Ym" (`_fmtMetaElapsed`) y dos acciones que
siguen activas: **Enviar plantilla** (`#cad-btn-plantilla` → abre `#plantillas-btn`)
y **Finalizar** (`#cad-btn-finalizar` → dispara `#marcar-resuelto`). El mismo
contador vivo se pinta en el badge del header (`#meta-countdown-header`) y en la
card del sidebar (`.meta-caducada[data-vence]` en `conversacion_item.html`) vía
`tickMetaCountdowns()` — que ahora conserva `data-vence` tras vencer en vez de fijar
"Vencido" estático. El backend igual bloquea el envío (`_bloqueo_ventana_meta` →
`requiere_plantilla:True`); el bloqueo del composer es la capa visual.

**Sugerencia del asistente (modo «Sugerir», lote 3 del Asistente, 12-dic-2026):** encima del composer,
`#sugerencia-asistente` muestra el borrador vigente de la conversación (`ver_mensajes` → `borrador_asistente`;
`?action=borrador-asistente&pk=` lo refresca al llegar un mensaje por el WebSocket del chat). «Usar respuesta» lo
copia al input y el asesor lo envía con el `send` de siempre; «Descartar» → POST `descartar-borrador`. JS en
`static/js/whatsapp/sugerencia_asistente.js`, estilos en `static/css/whatsapp/sugerencia_asistente.css`. Si la
cuenta está en «Sugerir», `send` **no pausa el bot** (el asistente nunca le escribe al cliente y sigue preparando
borradores). El borrador se guarda como traza (`whatsapp/funciones_atencion.py`). Detalle en
`.ai/docs/propuesta_asistente_ia.md` §16.

**Barra «Quién atiende y por qué» (lote 8 del Asistente, 14-dic-2026):** franja compacta arriba del hilo
(`whatsapp/bandeja/_quien_atiende.html`, `static/js/whatsapp/quien_atiende.js`, `static/css/whatsapp/quien_atiende.css`)
con lo que pasará con el próximo mensaje del cliente, desde la misma decisión del webhook
(`funciones_atencion.barra_quien_atiende` → `quien_atiende`): «Responde el Asistente», «El Asistente prepara
borradores: tú los envías», «Menú del chat», «Menú del chat y Asistente», «Pausado: lo atiendes tú» (o el asesor
asignado) y «Nadie responde automáticamente…» (cuenta apagada o sin Asistente listo). Botón según el caso: «Pausar
asistente» (POST `quien-atiende` con `hacer=pausar`: si la conversación no tiene asesor queda asignada a quien lo pulsa,
`asignar_a_quien_pausa`, con fecha e historial, sin notificarse a sí mismo ni escribirle al cliente; si ya tiene otro, no
se le quita; luego `pasar_a_humano(asignar=False)` pausa el bot y el menú en curso) o «Devolver al bot»
(`hacer=devolver` → `devolver_al_bot`), con `log()`. La barra dice «Pausado: lo atiendes tú» si la atiende quien mira,
«lo atiende <nombre>» si es otro y «sin asesor asignado» si no tiene. El botón viejo «Bot ACTIVO / PAUSADO» se quitó de
la cabecera (decisión del dueño, 14-dic); la acción `toggle-bot` sigue en la vista. Viene en `ver_mensajes`
(`quien_atiende`) y se refresca con `?action=quien-atiende&pk=` al llegar un mensaje por el WebSocket, al enviar, con
el botón Bot y al asignar o quitar el asesor (`actualizarBotUI`). Igual con WhatsApp QR, Meta e Instagram.

**Reglas (lote 7, 14-dic-2026):** el `send` de la bandeja, la respuesta desde el teléfono por QR
(`process_sent_message` con `origen='telefono'`) y el eco de la app en Meta disparan «El asesor respondió»
(`funciones_atencion.avisar_respuesta_del_asesor`, con `primera_respuesta`); el mensaje entrante dispara «El cliente
escribió» junto a `quien_atiende`. En «Sugerir» los pasos de una regla que escriben aparecen en la misma lista de
propuestas («Regla «…»: …») y «Aprobar» los hace de verdad. Detalle en `automatizacion/README.md` y
`.ai/docs/propuesta_asistente_ia.md` §20.

**Propuestas del asistente (lote 4, 13-dic-2026):** en «Sugerir» una acción del asistente que escribiría algo (pasar
a un humano, crear un lead, agendar, enviar a un sistema) no se hace: queda como propuesta (traza `accion_propuesta`).
La misma caja `#sugerencia-asistente` las lista (`#sugerencia-propuestas`; `ver_mensajes` → `propuestas_asistente`,
`borrador-asistente` → `propuestas`) con **Aprobar** y **Descartar** → POST `resolver-propuesta` (`id`, `propuesta`,
`aprobar`), que comprueba `puede_ver_conversacion`, hace la acción de verdad al aprobar y audita con `log()`
(`whatsapp.funciones_atencion.propuestas_pendientes` / `resolver_propuesta`). Detalle en
`.ai/docs/propuesta_asistente_ia.md` §17.

**Finalizadas** (footer reemplazado):
- `#bloqueo-reactivar-aviso` (oculto por defecto) — alerta amarilla cuando la
  ventana 6h venció. Bloquea cualquier intento de reactivar.
- `#footer-plantillas-row` — texto explicativo + `#plantillas-btn` con badge.
- `#plantillas-panel` desplegable: header, search, lista, form de variables.
  El form se abre cuando la plantilla tiene `{{N}}` en cuerpo/header o
  cuando el header es IMAGE/VIDEO/DOCUMENT (pide URL + filename opcional).

### Partials

| Archivo | Propósito |
|---------|-----------|
| `conversaciones_partial.html` | Wrapper que itera `{% for conversacion in conversaciones %}` y delega |
| `conversacion_item.html` | Card individual: avatar, status dot, badges (plataforma/clasif/IA-OFF/sentimiento/asignado), nombre, snippet, hora relativa, badge no-leído. Si la conv está abierta y sin `asignado_a`, muestra botón `.ci-tomar-btn` ("Tomar conversación") — handler delegado en las tres copias de `listado.html` que hace POST `tomar-conversacion` |
| `mensajes_partial.html` | Historial completo. Dos ramas: `msg-out` (agente o IA) y `msg-in` (cliente). Soporta texto, imagen (fancybox), sticker, audio (con botón transcribir), video, documento. Incluye ack states + feedback IA + form de corrección |
| `mensaje_enviado_partial.html` | Render mínimo de un mensaje recién enviado, para inyección AJAX sin recargar el chat |
| `modal_resumen_conversacion.html` | Resumen IA con sentimiento + barra de puntuación + agente asignado |
| `_modal_asignar_pipeline.html` | Modal Kanban CRM (pipelines + etapas + valor estimado + moneda) |
| `form.html` | Modal genérico para clasificación / nombre / asignación |

### JavaScript — patrón compartido

Estado y construcción de URL:

```js
let _filtros = {sesion_id, criterio, fecha_desde, fecha_hasta, sentimiento, clasificacion};

function _buildUrl() {
    let url = '<ruta-vista>?load_conversations=true';
    if (_filtros.sesion_id) url += '&sesion=' + _filtros.sesion_id;
    // ...resto de filtros
    return url;
}
```

WebSockets — siempre con `ReconnectingWebSocket(reconnectInterval: 1500)`:

```js
function conectarWebSocket(id) {
    chatSocket = new ReconnectingWebSocket(`${wsProtocol}//${host}/ws/chat/${id}/`, ...);
    chatSocket.onmessage = e => {
        const d = JSON.parse(e.data);
        if (d.type === 'new_message' || d.type === 'messages_update') {
            $('#mensajes-container').html(d.html);
            setTimeout(scrollToBottom, 800);
        }
    };
}

function sessionWebSocket(sid) {
    sessionSocket = new ReconnectingWebSocket(`${wsProtocol}//${host}/ws/sessionroom/${sid}/`, ...);
    sessionSocket.onmessage = e => {
        const d = JSON.parse(e.data);
        const el = $(`#lista-conversaciones div[data-id=${d.conversacion_id}]`);
        el.length ? el.replaceWith(d.html) : $('#lista-conversaciones').append(d.html);
    };
}
```

Funciones núcleo:

| Función | Qué hace |
|---------|----------|
| `cargarConversaciones()` | AJAX → render `#lista-conversaciones` + restaura `.active` si hay conv abierta |
| `cargarMensajes(id)` | Anti-doble-click + `pantallaespera()` + AJAX `?action=ver_mensajes` + hidrata header/composer/paneles + `conectarWebSocket()` |
| `_resetChat()` | Limpia todo el panel main al cambiar de sesión |
| `mostrarPlantillasSiMeta(esMeta, convId)` | Solo en finalizadas; pre-fetch + cache + visibilidad badge |
| `enviarMensaje()` | POST `action=send`, FormData con archivo opcional, inyecta HTML parcial |

Click en sidebar:

```js
$(document).on('click', '.cargar-conversacion', function() {
    cargarMensajes($(this).data('id'));
});
```

**Deadlock del spinner en móvil (2026-07-28) — no quitar estas guardas.** El
`cargarMensajes` de los 3 listados usa la pareja `_cargandoMensajes` /
`conversacionActiva` como anti-doble-click:
`if (_cargandoMensajes || id == conversacionActiva) return;`. El AJAX
`?action=ver_mensajes` **no tenía `timeout`**, así que en redes móviles
inestables (cambio WiFi↔4G, pantalla bloqueada, iOS Safari suspendiendo el XHR
al pasar a segundo plano) la petición quedaba colgada sin disparar `success` ni
`error`: `_cargandoMensajes` se quedaba en `true` **para siempre** y el spinner
"Cargando mensajes..." no se iba nunca. Peor: la guarda bloqueaba después
cualquier tap sobre cualquier otra conversación, así que el inbox entero quedaba
muerto hasta recargar la página. En móvil no se nota que es un cuelgue porque
`chat-mobile-open` ya tapó la lista y solo se ve el panel del chat girando.
Lo que sostiene el fix (los 3 listados: `listado.html`, `listado_expirado.html`,
`listado_pendiente_reconexion.html`):
- `timeout: 25000` en el `$.ajax` → jQuery dispara `error` con
  `status === 'timeout'` en vez de colgarse indefinidamente.
- `complete:` que resetea `_cargandoMensajes` — se ejecuta sí o sí (éxito, error,
  timeout y abort), es el backstop del reset que ya hacían `success`/`error`.
- `conversacionActiva = null` en el handler de `error`: sin esto, tras un fallo
  volver a tocar **la misma** conversación chocaba con
  `id == conversacionActiva` y no hacía nada — segundo camino de bloqueo.
- Botón `.btn-reintentar-mensajes` (con `data-id`) en el estado de error, con
  handler delegado que limpia ambas variables y reintenta, para que el asesor se
  recupere sin recargar. Copy distinto si fue timeout ("La conexión tardó
  demasiado…") o error genérico.

### Específico de finalizadas — plantillas Meta

- Cache local `_plantillasCache[convId]` evita refetch.
- `_detectarVarsEnCuerpo(body)` extrae IDs de `{{N}}` con regex `/\{\{(\d+)\}\}/g`.
- Click en una plantilla SIEMPRE abre el form: muestra preview del mensaje
  (`.pp-envio-preview`: header TEXT + cuerpo + footer) y un aviso
  (`.pp-envio-info`) de qué pasará al enviar (cliente lo recibe ya; la conv pasa
  a Pendientes de reconexión; al responder se reanuda ESA misma conversación con
  su historial). Sin variables, el form solo pide confirmar.
- Si `header_tipo` ∈ `{IMAGE, VIDEO, DOCUMENT}` → input URL obligatorio + filename opcional para DOCUMENT.
- Al enviar, POST `action=enviar_plantilla_meta` con `params_cuerpo_json` y
  `params_header_json`. La respuesta trae `{pendiente: true, mensaje_html}`: el
  JS inyecta el mensaje y muestra el toast; no hay redirect.
- Mismo patrón en `listado_pendiente_reconexion.html` (reenvío de sonda).
- Precarga de variables: `listar_plantillas_meta` devuelve `contexto`
  ({nombre, numero, campos: {clave/nombre → valor de campos personalizados}});
  `_valorPorDefecto(info, idx)` precarga cada `{{N}}` matcheando el `nombre` de
  la variable (nombre/cliente → contacto, teléfono/número → número, resto →
  campo personalizado). Editable siempre.
- Logging: `_enviarPlantilla` loguea payload (`[plantillas] enviando`),
  respuesta completa (`[plantillas] respuesta servidor`) y errores
  (`[plantillas] envio error|fail`) en console; avisos vía `_avisarError`
  (alertaWarning → mensajeWarning → alert).
- Header de finalizadas: botón `#btn-trazas` → `/whatsapp/trazas/?conversacion=<id>`
  (target _blank) para ver toda la trazabilidad/errores de la conversación
  (incluye etapa `envio_fallido` con código Meta y detalle).
- **Gotcha delegación:** `#plantillas-panel` tiene un handler directo con
  `e.stopPropagation()` (evita que el click dentro cierre el panel). Por eso los
  clicks de `.pp-item` DEBEN delegarse desde `#plantillas-list`
  (`$('#plantillas-list').on('click', '.pp-item', ...)`) — delegarlos desde
  `document` nunca dispara (el evento no llega; bug fix 2026-07-15, aplicado en
  las 3 vistas).

---

## 6. WebSockets

### `ChatConsumer` (`whatsapp/consumers.py:9`)
- Grupo: `chat_<conversacion_id>`.
- Handler `whatsapp_message` (línea 25): renderiza `mensajes_partial.html` desde
  el queryset live (`get_messages_html`, línea 64) y emite
  `{type:'messages_update', html}`.
- Recibe del cliente eventos `sendPresenceUpdate` / `quitPresenceUpdate` que se
  reenvían al service (`send_presence_update` / `quit_presence_update`, líneas 43-61).

### `SessionRoomConsumer` (`whatsapp/consumers.py:124`)
- Grupo: `whatsapp_sessionroom_<session_id>`.
- Handler `whatsapp_event` (línea 175): obtiene la conv, renderiza
  `conversacion_item.html`, y emite `{type:'messages_update', html, conversacion_id, from_me, contacto_nombre, preview}`.
- El frontend usa `from_me` y `preview` para decidir si mostrar notificación nativa.

### `SessionConsumer` (`whatsapp/consumers.py:82`)
Más simple: usado por la pantalla de sesiones para QR codes y errores. No
participa en el chat.

### Quién dispara los broadcasts

**No hay** `post_save` signals. El broadcast se hace explícito desde el handler
del webhook entrante (`whatsapp/procesar_mensaje.py:280-301`):

```python
async_to_sync(channel_layer.group_send)(
    f"chat_{conversation.id}",
    {'type': 'whatsapp_message', ...}
)
async_to_sync(channel_layer.group_send)(
    f"whatsapp_sessionroom_{session.id}",
    {'type': 'whatsapp_event', ...}
)
```

También desde `whatsapp/services.py` cuando termina la transcripción de audio
(reemplaza el bubble del audio con el texto transcrito).

**Implicancia:** si agregás un código que crea `MensajeWhatsApp` por fuera del
webhook o del action `send`, **tenés que disparar el broadcast manualmente** —
si no, los demás clientes no verán el mensaje hasta refrescar.

---

## 7. Flujo end-to-end

### Entrante (cliente → frontend)

```
[Meta Cloud / Baileys]
   │
   ▼
POST /whatsapp/meta_webhook/  ó  /whatsapp/webhook_handler/
   │   (validación verify_token / X-API-Key NODE_SECRET_KEY)
   │   Meta: firma HMAC X-Hub-Signature-256 validada con meta.webhook.
   │   validar_firma_hmac (acepta str o LISTA de secrets — get_meta_app_secrets;
   │   la copia local str-only de meta_webhook_view marcaba TODO como firma
   │   inválida al recibir la lista, hoy delega en el helper compartido).
   │   Evento rechazado queda en EventoMetaRecibido (procesado=False,
   │   error=firma_hmac_invalida) y se recupera con:
   │   python manage.py reprocesar_eventos_meta [--dias N | --evento-id X | --dry-run]
   ▼
procesar_mensaje.process_incoming_message()
   │
   ├─ idempotencia en dos capas: candado Redis SET NX EX 60 (cierra la carrera de
   │  dos entregas simultáneas del mismo id) + chequeo BD por mensaje_id_externo
   │  (reenvíos tardíos de Meta/Baileys)
   ├─ persiste / actualiza Contacto
   ├─ persiste / actualiza ConversacionWhatsApp (recalcula fecha_hora_expira;
   │  save(update_fields=['order']) explícito para burbujear al tope del inbox —
   │  `order` deriva de contacto.fecha_ultimo_mensaje DENTRO de save() y
   │  obtener_o_crear_activa retorna la conv existente sin guardar)
   ├─ persiste MensajeWhatsApp
   ├─ actualiza EstadisticasConversacion
   ├─ secuencias drip: mensaje entrante cancela inscripciones activas con
   │  salir_al_responder=True (funciones_secuencias.cancelar_por_respuesta)
   ├─ growth links: texto con "(ref: codigo)" → funciones_growth aplica
   │  etiqueta/secuencia y, si hay respuesta fija, corta el pipeline
   │  (modo growth_link). Corre después de la cancelación de secuencias
   │  para que el mismo mensaje no cancele lo que el enlace inscribe
   ├─ reglas de comentarios por DM (solo instagram/messenger): keyword por
   │  DM o respuesta a historia → funciones_comentarios.procesar_reglas_dm
   │  manda el Mensaje DM de la regla (con botones de link rastreados si
   │  los tiene) y corta el pipeline (modo
   │  regla_comentario_dm). 1 vez/24h por contacto y regla
   ├─ respuesta a recordatorio de turno: "confirmar"/"cancelar" con turno
   │  recordado vigente → agenda/respuestas_recordatorio.py resuelve sin LLM
   │  y corta el pipeline (modo respuesta_recordatorio)
   │
   ▼
async_to_sync(channel_layer.group_send) → ChatConsumer + SessionRoomConsumer
   │
   ▼
[Frontend] reemplaza #mensajes-container y/o card del sidebar
```

Si `sesion.modo_bot='ia'` y `agente_ia` activa y la conv no fue tomada por humano:
```
   ▼
AgenteConsultor.responder()  (FAISS similarity + LangChain prompt + Google GenAI)
   ▼
get_whatsapp_service(sesion).send_text_message()  → API externa
   ▼
persiste MensajeWhatsApp(ia_generado=True)  + broadcast WS
```

### Saliente (agente → cliente)

```
[JS composer]
   │  POST /whatsapp/conversaciones/  body={action:'send', pk, mensaje, archivo?}
   ▼
view_conversaciones.send  (línea 323)
   │
   ├─ get_whatsapp_service(sesion)  → WhatsAppService | MetaWhatsAppService | ...
   ├─ service.send_text_message()  ó  send_media_message()
   ├─ valida response['success']
   ├─ persiste MensajeWhatsApp(agente=request.user, ia_generado=False)
   ├─ registra primer_agente si no existe
   ▼
JsonResponse({mensaje_html: ...})
   │
   ▼
[JS] inyecta HTML en #mensajes-container + scrollToBottom
   ▼
(además, el broadcast WS se dispara al recibir el ACK del cliente — el HTML
real lo regenera ChatConsumer.get_messages_html para todos los demás clientes)
```

### Reconexión de finalizada por plantilla (Meta-only)

```
[JS] click en plantilla → SIEMPRE abre form (preview + aviso de qué pasará
     + variables si las hay) → POST action=enviar_plantilla_meta
   ▼
enviar_plantilla_reconexion  (funcionesWhatsappConversacion.py)
   │
   ├─ valida sesion.es_meta + plantilla APPROVED
   ├─ get_whatsapp_service(sesion).send_template(...)
   ├─ render placeholders + persiste mensaje en la MISMA conversación
   ├─ pendiente_reconexion=True, reconectada=False  (sigue en estado 1)
   ▼
JsonResponse({pendiente: true, mensaje_html})
   ▼
[JS] inyecta mensaje + toast "se reanudará automáticamente cuando responda"
   ▼
(cliente responde) webhook → obtener_o_crear_activa REABRE la misma conv:
   estado_conversacion=0, conversacion_finalizada=False, limpia fecha_fin/
   despedida/duración, renueva fecha_hora_expira, reconectada=True
   → historial íntegro (plantillas enviadas incluidas) + mismo asesor
```

---

## 8. Reglas de negocio clave

| Regla | Dónde | Por qué importa |
|-------|-------|----------------|
| Ventana de gracia 6h para reactivar | `view_conversaciones_finalizadas.py:19, 22-31` | Evita revivir conversaciones muy viejas; aplica a `send`, `enviar_plantilla_meta`, `marcar-reactivar` |
| Plantillas Meta solo `APPROVED` | `listar_plantillas_meta` filtra `estado_meta='APPROVED'` | Meta rechaza el envío de plantillas no aprobadas |
| Sustitución `{{N}}` server-side | `_render_cuerpo()` antes de persistir | Garantiza que el historial muestre el texto final, no el template |
| Auto-pausa IA al asignar humano | `asignar-conversacion` setea `ai_activo=False` | Evita que la IA pise la respuesta del agente |
| Snapshot de proveedor en la conv | `ConversacionWhatsApp.proveedor_atencion` | Si la sesión migra de Baileys a Meta, las conversaciones existentes mantienen su transporte original |
| Cierre por inactividad | Cron job evalúa `fecha_hora_expira < now` y llama `cerrar()` | Liberar conversaciones colgadas; respeta `bloquear_cierre=True`. **`min_sesion=0` (default) = SIN cierre por inactividad corta**: `fecha_hora_expira=None`, la conversación la termina el asesor (2026-07-13; antes `or 10` convertía el 0 en 10 min) — con red de seguridad: el cron aplica **cierre higiénico** tras `Configuracion.dias_cierre_higienico` días sin mensajes (default 3, 0=nunca), SIN despedida, incluso asignadas, para que corran resumen/sentimiento/reglas de fin. La ventana Meta de 24h sigue gobernando el envío: pasadas 24h sin mensaje del cliente, `send` se bloquea y solo queda plantilla (`_bloqueo_ventana_meta`) |
| Manager `expirado` | `models_querysetmanagers.py:37` filtra solo por `estado_conversacion=1` | Fuente de verdad — evita que estados inconsistentes (`conversacion_finalizada=True` pero `estado_conversacion=0`) aparezcan en finalizadas |
| Idempotencia webhook | Candado en Redis (`estado_compartido.add`, SET NX EX 60, compartido entre workers, Daphne y crons; si el procesamiento lanza una excepción se suelta para que el reintento pase, y si termina bien queda los 60 s) + chequeo BD por `mensaje_id_externo` (`procesar_mensaje.py`; los ecos de Meta en `meta_webhook_view._procesar_eco_smb` usan la misma clave) | Meta y Baileys reintentan; el chequeo BD solo no cubría dos entregas SIMULTÁNEAS del mismo id (ambas pasaban el `.exists()` antes de que ninguna guardara → doble respuesta IA y tokens dobles). TTL corto a propósito: si el procesamiento falla antes de guardar, el reintento legítimo debe poder procesarse |
| Cliente vuelve tras un silencio largo con el bot apagado | `procesar_mensaje.py` (bloque de renovación de ventana, tercer guard): si `ai_activo=False` y el último mensaje **ya guardado** de la conversación es más viejo que `SesionWhatsApp.horas_reactivar_bot` (default 12 h, 0=nunca), se reactiva el bot con traza `bot_reactivado_por_inactividad` | El `ai_activo=False` lo deja un asesor al responder, y nunca se revierte solo: un cliente que reaparece días después quedaba en **silencio total**, esperando a un asesor que ya dio el caso por cerrado (medido 2026-08-02: 243 de 243 conversaciones con el bot apagado llevaban +12 h de silencio). El umbral evita el falso positivo obvio — si el cliente responde a los 5 min mientras el asesor está atendiendo, el bot NO se mete. **Se mide contra el último `MensajeWhatsApp` de la conversación, no contra `contacto.fecha_ultimo_mensaje`**: ese último ya fue actualizado al mensaje entrante actual unas líneas más arriba y daría siempre 0 h |
| Cliente vuelve tras "resuelta" | `procesar_mensaje.py` (bloque de renovación de ventana): si `estado_atencion=='resuelta'` y escribe el cliente → `estado_atencion='abierta'` + `ai_activo=True` (con traza `reabierta_por_cliente_tras_resuelta`) | "Marcar como resuelta" NO cierra la conversación; como el asesor al escribir deja `ai_activo=False`, sin este guard el cliente que volvía quedaba en silencio total (ni bot ni asesor) |
| Cliente responde plantilla de reconexión (caducada) | `procesar_mensaje.py` (mismo bloque): si `reiniciar_flujo_al_responder=True` y `session.modo_bot in ('tradicional','hibrido')` → limpia el flag, `ai_activo=True`, y tras persistir el entrante corre `reiniciar_flujo_tradicional(conv)` (menú desde nodo_inicio) cortando el pipeline normal (`modo: reinicio_flujo_por_reconexion`) | El flag lo pone `enviar_plantilla_meta` solo cuando la ventana Meta estaba caducada al enviar. Distingue "plantilla de reconexión del bot" de "asesor humano pausó el bot a mano" — sin él, ambos casos dejan `ai_activo=False` y no se pueden separar. Campo nuevo: correr `makemigrations whatsapp` + `migrate` |
| Anti-duplicado de conversaciones | `obtener_o_crear_activa` (`models.py:1028`): (a) serializa con `select_for_update` sobre la fila del `Contacto`; (b) si la conv está abierta pero con ventana vencida y el cron aún no la cerró, la REUSA renovando `fecha_hora_expira` en vez de crear otra; (c) si el contacto tiene una sonda `pendiente_reconexion=True` sin responder, REABRE esa misma conversación (no crea una nueva enlazada; `iniciada_por_plantilla`/`conv_origen` quedan solo como datos históricos del flujo anterior) | Dos mensajes en paralelo creaban DOS conversaciones (carrera), y un mensaje llegado tras vencer `min_sesion` pero antes del cron de cierre abría una duplicada mientras la vieja seguía visible (fix 2026-07-13) |
| Rate limit Node | Cache `wa_rate_limited_<session_id>` | Si Baileys reporta saturación, `process_incoming_message` corta antes de invocar IA |
| Número Baileys bloqueado por WhatsApp | Evento `banned` en `webhook_baileys_view.py` → `estado='desconectado'`, `ConfigBaileys.desconectado_manualmente=True`, cache `wa_baneada_<session_id>` (7 días), traza `node_banned`, notificación a superusers | El gateway emite `banned` cuando WhatsApp responde **403 forbidden**. `desconectado_manualmente=True` es deliberado: impide que el cron `reconectar_sesiones.py` vuelva a intentar, porque reconectar en bucle tras un 403 convierte un bloqueo temporal en definitivo. Sale del estado sólo re-vinculando el número con un QR nuevo |
| Cuota anti-baneo visible en el tablero | Kebab de la tarjeta → «Cuota y calentamiento» (`antiban_estado`) y «Verificar números antes de enviar» (`antiban_verificar_lote`), ambos solo en sesiones Baileys. Consumen `GET /api/antiban/:sessionId` y `.../verificar` del gateway | Las cuotas existían pero eran invisibles: el operador se enteraba del corte cuando un envío fallaba. **El anti-ban recién registra la sesión al abrir el socket por primera vez**, así que antes de conectar devuelve los valores de una sesión nueva (día 0, cuota 40) aunque el número lleve meses de alta — por eso la vista manda `conectada` y el panel lo aclara en vez de decir «en calentamiento» de un número establecido. En el verificador, `existe=None` es **indeterminado, no inexistente**: WhatsApp no respondió, y tratarlo como malo descartaría contactos buenos por un timeout |
| Error de envío del gateway Baileys | `WhatsAppService._error_del_gateway` parsea el JSON de la respuesta (`error`, `codigo`, `bloqueadoPorAntiban`) y devuelve `{'success': False, 'error': <motivo en español>, 'codigo': ..., 'bloqueado_por_antiban': ...}` | Antes se hacía `f"Error al enviar mensaje: {status} - {response.text}"`, así que el motivo del anti-ban —que ya viene redactado en español desde el gateway— le llegaba al usuario **envuelto en el JSON crudo**, y el `codigo` se perdía. Con el código se puede distinguir un error del dato (número inexistente: no reintentar) de uno transitorio (sesión caída: reintentar). El `success: False` no cambió, así que los consumidores existentes siguen funcionando |
| Envío rechazado por anti-ban | Evento `envio_bloqueado` → traza `node_envio_bloqueado` + broadcast al `SessionRoom`; sólo `cuota_diaria`, `cuota_contactos_frios` y `sesion_bloqueada` notifican a superusers y cachean `wa_cuota_<session_id>` | El gateway valida cada envío antes de tocar WhatsApp (número inexistente, cuota diaria con rampa de calentamiento, cuota de contactos fríos, tope por contacto, texto idéntico repetido). Los rechazos puntuales (un número sin WhatsApp) no deben generar ruido de notificaciones; los que detienen la operación sí. Códigos y umbrales documentados en la sección *Anti-ban* del README de `fastchatnj` |
| Dispatcher único | Siempre `get_whatsapp_service(sesion)` | Nunca hardcodear `if sesion.proveedor=='meta'` — esparce lógica de transporte |
| `select_related` obligatorio en listado | `view_conversaciones.py:830-841` | El partial `conversacion_item.html` toca `sesion.config_meta`, `sesion.config_baileys`, `asignado_a.foto` — sin `select_related` son N+1 |

---

## 9. Cómo trabajar en estas vistas

**Agregar un action GET/POST nuevo:**
1. Branch dentro del `if request.method == 'GET'/'POST'` del archivo correspondiente.
2. Si muta estado, envolver en `with transaction.atomic():` (ya está al tope del POST).
3. Devolver `JsonResponse` consistente: `{error: bool, message?, ...}`.
4. Si requiere broadcast, llamar a `channel_layer.group_send` manualmente.

**Agregar un filtro de listado:**
1. Leer `request.GET.get(...)` arriba del bloque de filtros (línea ~763).
2. Componer `filtros &= Q(...)` en la cadena.
3. Acumular en `url_vars` para que la paginación / refresh AJAX lo respete.
4. Pasarlo al `data` para que el template lo persista en el input.
5. Lado JS: agregar al objeto `_filtros` y al `_buildUrl`.

**Agregar un panel toggleable al header:**
1. Botón en `chat-header` con `d-none` por defecto + `data-id`.
2. Panel debajo del header con `d-none`.
3. En `cargarMensajes()`, hidratar datos y mostrar el botón.
4. En `_resetChat()`, esconder ambos.

**Agregar un tipo de mensaje:**
1. Extender `MensajeWhatsApp.tipo` choices.
2. Branch nuevo en `mensajes_partial.html` (rama out e in).
3. Servicio: `send_media_message` ya genérico, ajustar `media_type`.
4. Webhook entrante: branch en `procesar_mensaje.py` para parsear el payload del proveedor.

**Tocar el flujo realtime:**
- Si rompés algo en `ChatConsumer.get_messages_html`, todos los chats abiertos
  dejan de actualizarse. Test manual: abrir 2 pestañas y enviar desde una.
- Si agregás un grupo nuevo, sumarlo en `routing.py` y consumer en `consumers.py`.

**Migrar a un nuevo proveedor:**
1. Agregar opción en `SesionWhatsApp.proveedor`.
2. Crear `services_<nombre>.py` con clase que herede de `WhatsAppService` y
   sobrescriba `send_text_message`, `send_media_message`, `send_template`.
3. Registrar en `get_whatsapp_service` (`services.py:604`).
4. Webhook entrante propio si el proveedor lo requiere; debe terminar llamando
   a `process_incoming_message` con el formato unificado.

---

## 10. Archivos referenciados

| Archivo | Rol |
|---------|-----|
| `whatsapp/view_conversaciones.py` | Vista de abiertas + helpers compartidos |
| `whatsapp/view_conversaciones_finalizadas.py` | Vista de finalizadas + ventana 6h |
| `whatsapp/models.py` | Modelos de dominio |
| `whatsapp/models_querysetmanagers.py` | Manager `sin_expirar` / `expirado` |
| `whatsapp/forms.py` | `CambiarClasificacionForm`, `CambiarNombreContactoForm`, `AsignarAgenteForm` |
| `whatsapp/services.py` | Dispatcher + `WhatsAppService` (Baileys) |
| `whatsapp/services_meta.py` | `MetaWhatsAppService` (Cloud API) |
| `whatsapp/services_instagram.py` | `InstagramService`, `MessengerService` |
| `whatsapp/consumers.py` | `ChatConsumer`, `SessionConsumer`, `SessionRoomConsumer` |
| `whatsapp/routing.py` | Rutas WS |
| `whatsapp/procesar_mensaje.py` | Handler del webhook entrante (broadcast WS). Web push (`_push_to_team`, 2026-07-20): conversación NUEVA → dueño de sesión + equipo (una vez); mensaje en conversación existente → SOLO el asesor `asignado_a` (releído de BD en el on_commit), sin asignado no se pushea — la notificación de asignación la cubre `crm.helpers_asignacion.notificar_agente_asignado` |
| `whatsapp/meta_webhook_view.py` | Endpoint `/meta_webhook/` (Meta). `_enrutar_payload` maneja los campos: `messages`, `message_template_status_update`, `message_template_quality_update` (→ `PlantillaWhatsApp.quality_score`), `phone_number_quality_update` (→ `ConfigMeta.quality_rating`/`messaging_limit_tier`/`quality_actualizada_en`, afinando por `display_phone_number` si la WABA tiene varios números), `account_update` y `account_alerts` (→ `ConfigMeta.account_status`/`account_status_detalle` + `notificar_superusers_error` con throttle por cache_key), `smb_message_echoes` (coexistencia: `_procesar_eco_smb` persiste como mensaje **saliente** el que el negocio mandó desde la app WhatsApp Business — idempotente por `mensaje_id_externo`, difunde por WS igual que `persistir_y_difundir_automatico` con `from_me=True`) y `user_preferences` (`_procesar_preferencias_usuario` → opt-out/opt-in de marketing sobre `Contacto` vía `opt_out.py::marcar_opt_out`/`marcar_opt_in`). **Resolución de ConfigMeta:** primero por `phone_number_id` (`value.metadata`), y si falta —eventos a nivel WABA— fallback por `waba_id` = `entry[].id` (`_extraer_waba_id`); sin ese fallback los eventos WABA (incluido el status de plantillas) morían en `unknown_phone`. Los campos deben suscribirse en `meta_diagnostico_view.py::meta_configurar_webhook_action` (`fields=...`). |
| `whatsapp/webhook_baileys_view.py` | Endpoint `/webhook_handler/` (Baileys) |
| `whatsapp/meta_social_webhook_view.py` | Webhooks IG DM + Messenger. `_enriquecer_perfil_social` (2026-07-16): antes de `process_incoming_message` completa `pushName`/`userImage` del evento con el User Profile API de Meta (`meta/perfiles.py::obtener_perfil_usuario_messenger` — first_name/last_name/profile_pic; `obtener_perfil_usuario_instagram` — name/username/profile_pic + follower_count/flags follow). Solo pega a Graph si el `Contacto` aún no tiene nombre o foto; resultado cacheado 6h por sender (incluye fallo, para no reintentar por mensaje). Messenger/IG no exponen email ni teléfono. TikTok ya trae `nickname`/`avatar` en el propio payload (`tiktok/webhook_view.py::_a_evento_interno`) |
| `whatsapp/urls.py` | Registro de rutas |
| `whatsapp/templates/whatsapp/conversaciones/listado.html` | Template abiertas. WS sessionroom `new_message`: la card se mueve al TOPE de la lista (remove + prepend, estilo WhatsApp); si la card no existía (conversación nueva) incrementa el badge `#total-abiertas-badge` en el cliente — los totales exactos se recalculan en cada `cargarConversaciones`. Menús rápidos: la barra tiene "Ver menús" (`#mr-bar-ver`) y "+ Nuevo menú" (`#mr-bar-add`) — ambos abren `modalMenusRapidos`, que lista los menús con editar/eliminar (delete = acción `menu_rapido_eliminar` de `view_sesiones.py`, confirmación SweetAlert). El color del menú solo admite `#RRGGBB`: `menu_rapido_guardar` lo valida con `COLOR_MENU_RAPIDO.fullmatch` y rechaza lo demás, y el JS lo pinta con `colorMenuRapido`, que usa el acento si un valor guardado antes no es un hex válido (nunca se concatena texto libre en `style`). La confirmación de envío pone el nombre del menú con `titleText` (texto), no `title` (HTML en SweetAlert2 8) |
| `whatsapp/templates/whatsapp/conversaciones/listado_expirado.html` | Template finalizadas |
| `whatsapp/templates/whatsapp/conversaciones/conversaciones_partial.html` | Wrapper sidebar |
| `whatsapp/templates/whatsapp/conversaciones/conversacion_item.html` | Card de conversación |
| `whatsapp/templates/whatsapp/conversaciones/mensajes_partial.html` | Historial chat |
| `whatsapp/templates/whatsapp/conversaciones/mensaje_enviado_partial.html` | Mensaje recién enviado |
| `whatsapp/templates/whatsapp/conversaciones/modal_resumen_conversacion.html` | Modal resumen |
| `whatsapp/templates/whatsapp/conversaciones/_modal_asignar_pipeline.html` | Modal pipeline CRM. Las etapas se agregan con `$('<option>').text(nombre)` y `data-color` validado (`colorEtapaPipeline`), no concatenando HTML |
| `whatsapp/templates/whatsapp/conversaciones/form.html` | Modal genérico |
| `static/stylenew/conversacion_plantillas.css` | CSS panel plantillas Meta |
| `static/stylenew/conversaciones.css` | CSS layout chat |

## Hardening 2026-07-16 (ultrareview)

Regla: **toda acción por `pk`/`id` de conversación valida `puede_ver_conversacion(request.user, conv)`** (`permisos_sesion.py`). El guard vive dentro de los helpers compartidos de `funcionesWhatsappConversacion.py` (`cambiar_clasificacion_get`, `cambiar_nombre_contacto_get`, `historial_cliente_list`, `historial_cliente_mensajes`, `listar_plantillas_meta`, `enviar_plantilla_reconexion`), así que las tres vistas (abiertas, finalizadas, pendiente-reconexión) quedan cubiertas por igual. Además:

- **`enviar_plantilla_meta`** entró al set `ACCIONES_CONV` (era IDOR de escritura facturable). `transcribe_audio` y `feedback-mensaje` validan vía `msg.conversacion`.
- **Finalizadas/pendiente:** `ver_resumen_conversacion` y `ficha_cliente` validan pertenencia; el `except: pass` de `ver_mensajes` ahora devuelve JSON de error; fechas/`clasificacion` inválidas ya no dan 500.
- **Consumers (`consumers.py`):** `SessionConsumer.connect` exige propiedad de la sesión (`rol_en_sesion`) antes de aceptar — cierra la fuga del QR de Baileys (secuestro de cuenta). `ChatConsumer` valida en `connect` y en cada query usa `puede_ver_conversacion` (antes filtraba solo por dueño, rompiendo el chat en vivo para asesores/supervisores). `SessionRoomConsumer` gatea `connect` y aplica el filtro por rol asesor en `get_conversacion_data`.

## Alcance por equipo 2026-11-26 (corte de fugas entre clientes)

Mientras no exista el modelo Empresa, el "equipo" de un usuario son los dueños y miembros (`PerfilSesionWhatsApp`) de las sesiones donde él es dueño o miembro, incluidas las pausadas. Helpers nuevos en `whatsapp/permisos_sesion.py`: `sesiones_del_usuario`, `companeros_de_equipo`, `pipelines_visibles`, `conversaciones_del_equipo`, `cards_pipeline_visibles`, `respuestas_rapidas_globales_visibles`, `contactos_visibles` (contactos activos de `sesiones_visibles`, el alcance del listado de contactos) `etiquetas_del_equipo`, `secuencias_del_equipo` y `segmentos_del_equipo` (lo que creó alguien del equipo, por `usuario_creacion`, que `ModeloBase` llena con el usuario de la petición). El superusuario siempre ve todo, salvo en `contactos_visibles`, que sigue al listado: solo las sesiones donde participa.

- **Inbox (`view_conversaciones.py`):** el modal "Asignar a pipeline" solo lista pipelines del equipo. Los `/atajo` (`RespuestaRapidaGlobal`) muestran los del equipo más los de plataforma (creados por superusuario o sin creador), porque hoy solo se crean desde `/admin/`.
- **Pipeline (`view_pipeline.py`, también en `/crm/pipeline/`):** el tablero muestra solo pipelines del equipo y solo cards cuya conversación es de una sesión del usuario. Toda acción por id (`add_etapa`, `mover_card`, `agregar_card`, `ver_card`, `editar_card`, comentarios, `eliminar_card`, editar/eliminar pipeline y etapa, formularios GET) valida contra esos querysets. `ver_card` además aplica `puede_ver_conversacion` (un asesor no lee conversaciones asignadas a otro). Antes `ver_card` devolvía los mensajes de cualquier card por id. Los leads del cotizador web (`crm/lead_panel.py`) van al pipeline por defecto del equipo del dueño de la sesión, no al primero global.
- **Contactos, etiquetas y secuencias (`view_contacto.py`, `view_etiquetas.py`, `view_secuencias.py`; revisión IDOR):**
  - Toda acción por id de `contactoView` busca en `contactos_visibles(usuario)` con el filtro del canal, el mismo alcance del listado. Son editar, borrar y ver (GET y POST) y los mensajes programados: listar, crear, editar, enviar y borrar. Valen también para `/instagram/contactos/` y `/tiktok/contactos/`, que delegan en esa vista. Los mensajes programados se buscan a través de su contacto.
  - Un id de otro cliente lanza el mismo `DoesNotExist`, en la misma línea, que uno inexistente, así que la respuesta es idéntica.
  - Antes cualquier usuario con el módulo podía editar, borrar o ver contactos ajenos. También podía programar mensajes para ellos o enviar el mensaje programado de otro cliente por la sesión de WhatsApp de ese cliente.
  - `asignar_a_contacto` y `quitar_de_contacto` exigen el contacto en `contactos_visibles` y la etiqueta en `etiquetas_del_equipo`. Responden "Contacto no encontrado." o "Etiqueta no encontrada." también para ids ajenos.
  - En secuencias, `inscribir` y `buscar_contactos` usan `contactos_visibles`. Antes el buscador devolvía nombre y número de contactos de cualquier cliente.
  - Pruebas de dos clientes en `whatsapp/test_idor_contactos.py`.
- **Secuencias, segmentos y enlaces de captación (`view_secuencias.py`, `view_segmentos.py`, `view_growth.py`, `view_campanas.py`; revisión IDOR, sin cambio de esquema):**
  - Secuencias: el listado y toda acción por id (editar, borrar, activar, inscribir, inscribir un segmento, pasos e inscripciones por GET) buscan en `secuencias_del_equipo`. `cancelar_inscripcion` busca la inscripción entre las de esas secuencias. La etiqueta disparadora tiene que ser de `etiquetas_del_equipo`, porque aplicar la etiqueta inscribe solo a los contactos.
  - Segmentos: el listado, editar, borrar y las condiciones por GET usan `segmentos_del_equipo`. La vista previa, los conteos del listado e `inscribir_segmento` recorren solo `contactos_visibles` (`queryset_segmento(..., contactos=...)`); antes mezclaban los contactos de todos los clientes y la vista previa mostraba nombres y números ajenos.
  - Campañas: ofrecen y aceptan solo segmentos del equipo. El cron sigue pasando `sesion=` a `queryset_segmento`. `add` es la única acción que escribe plantilla, etiquetas o segmento (no hay editar ni duplicar campaña) y valida todo antes de crear la campaña. La plantilla tiene que ser de una sesión del usuario (`config_meta__sesion__usuario`, como el selector); si es ajena o no existe, responde "Plantilla no encontrada.". Las etiquetas a incluir y a excluir tienen que estar todas en `etiquetas_del_equipo`; con una sola ajena o inexistente, da el error de validación "Etiqueta no encontrada.". Pruebas en `whatsapp/test_idor_campanas.py`.
  - Enlaces de captación: editar, borrar y activar usan el mismo alcance que su listado (enlaces de sesiones del usuario). La etiqueta y la secuencia del enlace tienen que ser del equipo.
  - Un id ajeno lanza el mismo `DoesNotExist` que uno inexistente: "Secuencia no encontrada.", "Segmento no encontrado.", "Inscripción no encontrada.", "Etiqueta no encontrada." o "Enlace no encontrado.". `pasos`, `inscripciones` y `condiciones` por GET siguen sin manejo propio: ajeno e inexistente dan el mismo error.
  - `objetos/` ya acotaba objetos, campos, registros y asociaciones por dueño (`objetos_visibles`): sin cambios.
  - Pruebas de dos clientes en `whatsapp/test_idor_secuencias.py`. `whatsapp/test_campanas_post.py` llama a la vista de campañas: un segmento ajeno, uno inexistente o un dato inválido vuelven como JSON, no como error 500 (`SegmentoContacto` se importa a nivel de módulo en `view_campanas.py`, porque lo usa el `except` de `_manejar_post`).
- **Sesiones (`view_sesiones.py`, editar):** el modal y el guardado solo aceptan departamentos de `crm.permisos_departamento.departamentos_visibles` y agentes IA del perfil del usuario (se conserva el agente que la sesión ya tenía).
- **Webhooks salientes (`webhooks_salientes.py`):** `disparar_evento` exige `sesion=` y solo envía a webhooks creados por el dueño o miembros de ESA sesión (`equipo_de_sesion`), no de otras sesiones del mismo dueño; sin sesión no envía (falla cerrado). Hoy no hay llamadores: era una fuga latente.
- **Flujos chatbot (`crm/permisos_departamento.py`):** guard único a la entrada de `departamentoChatbotsView` que revisa POST y también la URL (`?id=`): departamentos (`id`/`pk`/`departamento_id`), nodos (`opcion_id`/`parent_id`, o `id` en `editar_opcion`/`ficha_opcion`), agentes (`agente_id`), endpoints (`endpoint_id`/`http_endpoint_id`/`endpoint`) y grupos de agenda (`grupo_agenda_id`). Departamentos visibles = creados por el equipo o ligados a sus sesiones. Endpoints visibles = del equipo más los de plataforma; el árbol JSON del flujo (`sincronizar_opciones`) también filtra endpoints.
- **Pendiente para la fase Empresa:** la API REST v1 usa una sola clave de plataforma (`NODE_SECRET_KEY`), no claves por cliente; `EtiquetaContacto`, `SegmentoContacto` y `SecuenciaWhatsApp` no tienen columna de equipo: se acotan por quién los creó (`usuario_creacion`), así que lo creado sin petición (admin o scripts) solo lo ve el superusuario. `CampoPersonalizadoContacto` sigue siendo de plataforma (se define en `/admin/`); el listado de endpoints en `/crm/endpoints_api/` no se tocó. Un usuario miembro de sesiones de dos empresas ve datos de ambas: lo resuelve solo la fase Empresa.

## Webhook Baileys: cierre de sesiones desconocidas 2026-11-26

`webhook_baileys_view.webhook_handler` (público, sin clave) ya no pide a Node cerrar cualquier `sessionId` desconocido: solo los que cumplen `_SESSION_ID_SEGURO` (`[A-Za-z0-9_-]{1,100}`, misma regla que Node). `WhatsAppService.close_session` codifica el id con `quote(..., safe='')` y usa `timeout=15`. Motivo: con `..%2F` en el id, Node borraba carpetas fuera de `sessions/` como root (`docs/SEGURIDAD.md` §2.12; Node ya corregido y desplegado). Pendiente: firmar el webhook entre Node y Django (§2.13).

## Webhook Baileys: anti-ban y salud de sesión 2026-11-26

Helpers en `whatsapp/alertas_sesion.py` (estado nuevo solo en caché Redis; sin campos de modelo nuevos). `create_session` suscribe además `banned`, `envio_bloqueado`, `rate_limited`, `restringido` y `qr_expired`; todas las llamadas de `WhatsAppService` llevan `timeout` (envíos 120 s porque Node encola; el resto 15–30 s). `antiban_estado(session_id)` (alias `get_antiban_estado`) lee `GET /antiban/<id>`.

| Evento Node | Qué hace Django |
|---|---|
| `disconnected` con `willReconnect=true` (`connectionLost`, `timedOut`, `connectionClosed`, `unavailableService`, `unknown`) | Se decide primero por `willReconnect`. Queda `desconectado` con `desconectado_manualmente=False` y marca `sesion_caida_desde_<id>`: el cron no la toca hasta los 15 min (luego 15/60/240 desde el inicio de la caída) y avisa si sigue caída. Campañas y secuencias la tratan como pausa temporal y siguen al reconectar. `restartRequired` no emite evento. |
| `disconnected` terminal 403/`forbidden` · 440/`connectionReplaced` · 401/`loggedOut` · 411/`multideviceMismatch` · 500/`badSession` | `bloquear_sesion(tipo)`: `estado='desconectado'`, `desconectado_manualmente=True` (el cron no la toca), pausa campañas y secuencias de la sesión, alerta al dueño. Lee `mensaje` (no `error`/`message`). |
| `disconnected` terminal `max_reconnect_attempts` | `desconectado`, reconectable por el cron con backoff 15/60/240 min. |
| `disconnected` terminal con motivo no reconocido | Reconexión manual: `bloquear_sesion('reintentos_agotados')` y alerta "No pudimos reconectar…"; nunca automática. |
| `banned` | Igual que 403. Un `disconnected` posterior no pisa el baneo (`bloqueo_sesion`). |
| `restringido` | Pausa envíos hasta `hasta` (o 24 h), pausa campañas con reanudación automática y alerta con su propio tipo `restringido` (no gasta la ventana del de baneo). |
| `envio_bloqueado` | Traza; `cuota_diaria` pausa la sesión hasta el día siguiente; `numero_inexistente` marca el contacto inválido (`opt_out.marcar_numero_invalido`). Lee `mensaje` y `destino`. |
| `rate_limited` | Igual que antes; usa `mensaje` si viene. |
| `qr_expired` | Borra el QR, `desconectado` + `desconectado_manualmente=True` y alerta "El QR venció…". |
| `ready` / `authenticated` | `marcar_resuelta`: limpia caída, backoff, bloqueo y escalamiento. |
| `message` con `remoteJidAlt` en chats `@lid` | `_resolver_lid`: usa el JID del teléfono (o corrige `contacto_numero` del contacto `@lid` existente). |

**Alertas al dueño** (`enviar_alerta_sesion`): Notificacion interna, una por sesión y tipo cada 6 h, máximo 3 por día; si sigue sin resolverse a los 30 min el cron de reconexión la manda por correo (`email/email_default.html`). Nunca por WhatsApp.

**Reconectar desde el tablero** (`view_sesiones._accion_baileys_start`): exige el aviso de riesgo QR (`acepta_riesgo_qr=1`; casilla desmarcada por defecto en el modal) y lo registra con `log()` (usuario, fecha, IP, versión `CONSENTIMIENTO_QR_VERSION`). Conserva el `session_id` (no reinicia el calentamiento) y manda `relink: true` solo en esta reconexión humana. Sin `relink`, Node rechaza una sesión baneada con 400 `{"error", "codigo": "baneado"}`: `create_session` devuelve ese `error` tal cual (se muestra al usuario) y el cron la marca baneada; con `relink` Node levanta el baneo y reinicia el calentamiento.

**Envíos rechazados**: `/message/text` y `/message/media` responden 400 `{"error", "codigo", "bloqueadoPorAntiban"}`; `_error_del_gateway` expone `codigo` y los crons de campañas y secuencias deciden con él. `GET /antiban/<id>` trae `contactosFriosHoy` (no `contactosFrios`), `bloqueada`/`motivoBloqueo` (baneo) y `bloqueo` (baneo o restricción).

**Latido de Node** (`heartbeat_view.py`): acepta el cuerpo actual `{"node", "sesiones", "ts"}` (`node` cuenta como host; la lista `sessions` es opcional). Además del latido global (TTL 180 s) guarda `node_heartbeat_ultimo` (24 h) para saber que el latido está activo; la alerta de "Node caído" se basa en el latido global (`node_esta_vivo()`).

**Tarjeta de sesión**: las Baileys muestran calentamiento, usados hoy, contactos nuevos y, si hay bloqueo, motivo + acción + hora de reanudación (Ecuador). Se carga por AJAX (`antiban_estado` → `tarjeta`) después de pintar el tablero; si Node no responde, muestra "no disponibles". CSS en `static/css/whatsapp/sesiones_antiban.css`.

## Webhook Baileys: autenticación con `X-API-Key` 2026-11-26

`webhook_handler`, `webhook_handler_batch` y `heartbeat_receiver` exigen la cabecera `X-API-Key` igual a `settings.NODE_SECRET_KEY` (la clave compartida con la que Django llama a Node) mediante `whatsapp/auth_node.py::exigir_clave_node`: comparación de tiempo constante (`hmac.compare_digest`), falla cerrada si la clave no está configurada y responde 401 `{"error": "unauthorized"}` con un aviso en el log que solo lleva la IP. En `webhook_handler` el chequeo va antes de leer el cuerpo; el lote reenvía cada evento con el META del pedido original, que ya trae la clave. Esto reemplaza el "Pendiente: firmar el webhook" de la sección anterior (`docs/SEGURIDAD.md` §2.13). Requiere desplegar a la vez el Node que envía la cabecera. `webhook_examples_demo.py` ya manda la cabecera.

**Robustez del webhook y del inbox (2026-11-26):** `webhook_handler` responde 400 si el cuerpo no es un objeto JSON con `data` objeto, y el 500 ya no devuelve el texto de la excepción. En el inbox (`view_conversaciones.py`), un envío con `codigo='envio_incierto'` (timeout en Node o `ReadTimeout` en Django) queda `estado_envio='pendiente'` con el aviso "Posiblemente enviado: no lo reenvíes sin confirmar con el cliente." y la respuesta trae `posible_envio: true`: la UI muestra el aviso y no ofrece reenviar.

## Seguridad: aislamiento por dueño en vistas por sesión 2026-11-26

La autenticación `X-API-Key` del webhook Baileys quedó **desplegada y verificada** el 2026-11-26 15:16 (sin clave o con clave falsa → 401). Las vistas que reciben un id de sesión por URL/POST la resuelven con `permisos_sesion.sesion_propia(request, sesion_id, proveedor=None, obligatoria=False)`: superusuario → cualquier sesión; si no, solo las suyas (`usuario=request.user`). Una sesión ajena responde igual que un id inexistente. Aplicado en `meta_manual_view.py`, `meta_diagnostico_view.py`, `meta_webhook_log_view.py`, `view_horarios.py`, `sync_contacts.py`, `update_profile_view.py` y `view_sesiones._accion_eliminar_usuario` (`docs/SEGURIDAD.md` §2.14, pendiente de despliegue). Toda vista nueva que tome un id de sesión debe pasar por este helper.

## Seguridad: webhook de la app Meta solo para superusuario 2026-11-26

`meta_diagnostico_view.meta_configurar_webhook_action` reescribe el webhook de la app de Meta de la plataforma (`POST /{app_id}/subscriptions` con el token de la app), por el que llegan los mensajes de todos los clientes. Ahora exige superusuario antes de buscar la sesión (403 con el motivo, que el JS del diagnóstico muestra) y arma `callback_url` con `_url_webhook_plataforma()` (`settings.URL_GENERAL` + `reverse('whatsapp_meta_webhook')`), nunca con el Host de la petición; sin `URL_GENERAL` https no llama a Meta. Las demás acciones del diagnóstico usan el token de la sesión sobre recursos de la sesión y siguen con `sesion_propia`. Pruebas sin base ni red: `whatsapp/test_meta_diagnostico_webhook.py` (`docs/SEGURIDAD.md` §2.19). El botón "Configurar webhook en Meta" de `diagnostico.html` solo se muestra al superusuario. API v1 (`api_rest.py`, §2.18): `_autorizar` compara `X-API-Key` con `hmac.compare_digest` (mismo 401). Webhook de conversación: `conversacion_enviar` exige `?token=` (`api_rest.token_conversacion`: HMAC-SHA256 del id con `SECRET_KEY` y sal propia) y responde 401 antes de buscar la conversación; archivo de hasta 20 MB con `EXTENSIONES_ARCHIVO_WEBHOOK`. El token (también aceptado en la cabecera `X-Webhook-Token`) lo entrega la acción GET `webhook_conversacion` de `conversacionesView` solo al dueño, a un supervisor de la sesión o al superusuario (`api_rest.ruta_webhook_para`; misma respuesta para id inexistente o ajeno) y el diálogo `abrirWebhookConv` de `listado.html` la llama al abrirse y pinta URL y ejemplos con `pintarWebhookConv`. Pruebas: `whatsapp/test_api_rest_seguridad.py`.

## Estado compartido entre procesos y endurecimiento de webhooks 2026-11-26

La caché por defecto es `LocMemCache` (por proceso). Todo el estado del paquete anti-ban que cruza procesos (deduplicación de alertas, pausas y reanudación de campañas, inicio de caídas, backoff del cron, bloqueos, latido de Node, `seq_meta_bloqueado_`, y desde 2026-11-27 los candados `msg_dedup_`, `regla_dm_`, `regla_pedir_seguir_`, `memoria_rag_write_` y `transcribiendo_`) usa `whatsapp/estado_compartido.py`: Redis del channel layer vía redis-py, prefijo `fastchatdj:estado:`, JSON, `get/set/add/delete/delete_many/incr`; si Redis falla avisa una vez y cae a la caché de Django. Las alertas al dueño tienen además un respaldo en BD (`_ya_alertada_en_bd`: misma Notificacion en 6 h o 3+ de la sesión en 24 h). Webhooks (`docs/SEGURIDAD.md` §2.15): IP validada en `MetaWebhookHit`, visor de hits escapado, popup OAuth seguro para `<script>` y `postMessage` al mismo origen, portada de `/whatsapp/meta_webhook/` neutra para anónimos, poll de hits con `@secure_module`. Las tres vistas de hits (`/whatsapp/meta/webhook-hits/`, su poll y su detalle) exigen además superusuario (`_solo_superusuario` en `meta_webhook_hits_view.py`) y son del perfil administrativo (`.ai/docs/perfiles.md`).

## Capacidades por proveedor

Fuente única: `whatsapp/capacidades.py::capacidades_de(sesion)`. Baileys se lee de Node (`GET /api/capacidades`, caché 5 min en `estado_compartido`, respaldo estático); el resto es estático y refleja lo implementado. En plantillas: `{{ sesion|capacidades }}` (filtro en `templatefunctions`). Los botones Editar/Eliminar del inbox y la vista `_editar_eliminar_mensaje` ya dependen de `editar`/`eliminar`.

| Capacidad | baileys | meta | instagram | messenger | tiktok | linkedin |
|---|---|---|---|---|---|---|
| editar / eliminar | sí (15 min para editar) | no | no | no | no | no disponible |
| acuses | sí (`message_status`) | sí (statuses) | leído (`messaging_seen`) | entregado y leído | no (solo enviado) | no |
| escribiendo | sí | no (no-op) | no (no-op) | no (no-op) | no | no |
| botones / listas | no | sí | no | no | no | no |
| plantillas / ventana 24 h | no / no | sí / sí | no / sí | no / sí | no / no | no |
| multimedia saliente / entrante | sí / sí | sí / sí | sí / sí | sí / sí | sí / sí | no |
| grupos | sí | no | no | no | no | no |
| reacciones | no | no | no | no | no | no |
| comentarios | no | no | sí | sí | sí | no |

**Interacciones Baileys (2026-11-26):** `edit_message`/`delete_message` llaman a `POST /message/edit|delete` `{sessionId, to, messageId[, text]}` y traducen cada `codigo` (`no_soportado`, `fuera_de_ventana`, `mensaje_no_encontrado`, `envio_incierto`, `cola_llena`, `rate_limit`, `baneado`, `restringido`) a un mensaje en español. Los eventos `message_edited`, `message_deleted` y `message_status` (sent→enviado, delivered→entregado, read/played→leido, error→fallido en `estado_envio`) se procesan en `webhook_baileys_view._procesar_interaccion` y se avisan por `chat_<conversación>`; las ediciones/borrados dentro de `message` ya no se procesan dos veces. Multimedia no descargada (`media.descargado=false`) deja un aviso del tipo "Imagen recibida, no descargada: tipo no habilitado" (el audio no cambia). Se corrigieron las rutas ORM `conversacion__sesion` y `conversacion__contacto_numero` (son propiedades) por `conversacion__contacto__sesion` / `conversacion__contacto__contacto_numero`, y la foto de perfil se pide con query string.

**Nota de despliegue:** los eventos `message_edited`, `message_deleted`, `message_status`, `banned`, `envio_bloqueado`, `rate_limited`, `restringido` y `qr_expired` se suscriben al crear o reconectar la sesión: las sesiones QR existentes deben reconectarse una vez para recibirlos (hoy no hay ninguna activa). `capacidades_de` memoriza 30 s por proceso, cachea 5 min en Redis lo que responde Node y 60 s el respaldo estático si Node falla (timeout 3 s). Los acuses solo avanzan el estado (enviado < entregado < leido); un `error` no pisa un mensaje entregado.

## Bandeja única 2026-11-26 (conversaciones y comentarios en un solo lugar)

Queja del dueño al ver el menú ("pésima organización; todo en un solo lado"): 14 entradas por red y estado. Ahora el menú tiene dos entradas, Conversaciones y Comentarios, que pertenecen a la sección **Mensajes** (menú por tipo, `seguridad/etapas.py`; antes, Seguimiento del menú por etapas). Dentro hay una barra común con selector de red y pestañas de estado. Si el usuario puede abrir las dos pantallas, la barra tiene además la fila "Mensajes: Conversaciones | Comentarios" (`bandeja.AREA`) para pasar de una a otra, porque el layout del chat no tiene menú lateral.

**Rutas** (`fastchatdj/urls.py`, una vista por entrada en `whatsapp/view_bandeja.py`):
- `/conversaciones/<red>/<estado>/` → `bandejaConversacionesView`. `red`: whatsapp, instagram, facebook, tiktok. `estado`: abiertas, caducadas (solo WhatsApp), por-reconectar (WhatsApp e Instagram), cerradas. La raíz `/conversaciones/` redirige a la primera red con sesiones; con `?conv=<token>` va a la red y estado de esa conversación (si el usuario la puede ver), y con `?sesion=<token>` a la red de esa sesión. Las redirecciones conservan la consulta.
- `/comentarios/<red>/` → `bandejaComentariosView`. `red`: todas (con dos o más redes), instagram, facebook, tiktok. El estado (Nuevos, Respondidos, Ocultos, Todos) es el filtro `?estado=` de siempre.
- La vista resuelve red y estado y delega en la de siempre: `conversacionesSinGuardia`, `conversacionesFinalizadasSinGuardia`, `conversacionesPendienteReconexionSinGuardia`, `comentariosSinGuardia`. Las acciones (`action=...`) y el AJAX siguen en esas vistas. `conversacionesView` y sus hermanas quedaron como envoltorios con `@login_required @secure_module`: **una función `*SinGuardia` solo se llama detrás de una guardia**.
- Dentro de `/conversaciones/`, `bandeja.branding_inbox` reescribe las URL de `BRANDING_INBOX_CANAL` (pestañas, AJAX, redirecciones tras finalizar o reactivar), así quien entra por la bandeja no vuelve a las rutas por red. Fuera, el branding es el de siempre.
- Las 14 URL por red siguen funcionando (marcadores, notificaciones, enlaces) y muestran la misma barra; sus enlaces van a la bandeja.

**"Todas" y entrada por cuenta** (prioridad del dueño: "centralizar, ver todo en un solo lugar y de ahí segmentar"):
- `/conversaciones/todas/<abiertas|caducadas|cerradas>/` mezcla las conversaciones de todas las redes, ordenadas por última actividad y paginadas de a 50 (`_consultar_todas`). Una sola consulta con `select_related`, sin consultas por fila. El último texto y los no leídos van por subconsulta (un `COUNT` correlacionado, sin `GROUP BY`): la base los calcula solo para las 50 filas de la página, y el `COUNT` del paginador queda sin agregación. Filtros: red (fila de redes), cuenta (`?cuenta=<id>`, selector de cuentas), estado (pestañas) y búsqueda (`?criterio=`).
- El alcance es `bandeja.filtro_bandeja_todas`: `filtro_conversaciones_legibles` (sesiones del usuario, activas o en pausa, y su rol en cada una), más los proveedores de las redes donde el rol abre ese estado con su pantalla de antes (regla B1), más la cuenta pedida. Una cuenta de otro equipo o inexistente no devuelve nada.
- Cada fila se abre en la bandeja de su red (`/conversaciones/<red>/<estado>/?conv=<token>`), que responde por el canal de esa conversación y mantiene el tiempo real.
- **Caducadas en "Todas"** (v4.1, pedido del dueño: «manejar aún el esquema de las abiertas/cerradas por el tema de WhatsApp»). Es la misma regla de la pestaña Caducadas de WhatsApp, sin lógica nueva:
  - Regla: manager base (no `sin_expirar`), `estado_conversacion=0`, `conversacion_finalizada=False`, sesión Meta y último mensaje del cliente de hace `HORAS_VENTANA_META_CUSTOMER_SERVICE` (24) horas o más. "Todas · Abiertas" excluye exactamente esas, así que quedan disjuntas como en WhatsApp.
  - Solo WhatsApp Cloud tiene esa ventana en el código: `_bloqueo_ventana_meta` no bloquea Baileys, Instagram ni Messenger, y la ventana de 23 horas de Messenger e Instagram es para reactivar cerradas. Por eso "Todas · Caducadas" solo trae WhatsApp.
  - La pestaña aparece si el rol tiene la llave de caducadas de WhatsApp, `/conversaciones/whatsapp/caducadas/` (regla B1, `redes_permitidas`).
  - Cada fila lleva el badge "Caducada · requiere plantilla" (`.cs-bandeja-caducada`: el rojo de la pestaña Caducadas con texto blanco, 4,8:1) y se abre en `/conversaciones/whatsapp/caducadas/?conv=<token>`, la vista de siempre con `forzar_caducada=True`, donde se envía la plantilla.
  - Desde Caducadas de WhatsApp, el chip "Todas" lleva a "Todas · Caducadas".
- La raíz `/conversaciones/` lleva a "Todas" cuando el rol abre dos o más redes; si no, a la única red. En cada red, la fila de redes empieza con "Todas".
- **Entrada estable** (botón "Ingresar" de "Mis cuentas"): `/conversaciones/?cuenta=<id de SesionWhatsApp>[&red=<whatsapp|instagram|facebook|tiktok>][&estado=<abiertas|cerradas|caducadas|por-reconectar>]`. Redirige a `/conversaciones/<red>/<estado>/?sesion=<token>`, con esa cuenta elegida en el selector. El token es el de `encrypt_sesion_id`, el mismo mecanismo del selector: `leer_sesion_id` lo descifra y vuelve a comprobar que la cuenta sea visible para el usuario. Si la cuenta no está entre las que el usuario atiende (de otro equipo o inexistente), o `red` no coincide con la red de la cuenta, muestra la pantalla vacía "Esa cuenta no está entre las que atiendes", sin redirigir ni revelar nada. Para filtrar "Todas" por cuenta: `/conversaciones/todas/abiertas/?cuenta=<id>`.

**Permisos** (`whatsapp/bandeja.py`; revisión 2026-11-26, llaves integradas desde el 2026-12-08, ver § Llaves de red integradas): `/conversaciones/` y `/comentarios/` son solo la entrada del menú y la raíz de la bandeja. Cada red y estado lo concede su llave integrada, que es su propia URL (`ruta_permiso_conversaciones`: `url_conversaciones_red(red, estado)` = `/conversaciones/<red>/<estado>/` + `puede_abrir`; misma regla de prefijo que `secure_module`, salvo que la entrada del menú no concede ninguna llave), sin atajo por la entrada nueva. "Todas" en comentarios pide permiso en cada red que mezcla. `con_guardia` revisa primero el perfil con la petición real (`respuesta_por_perfil`) y después corre `secure_module` sobre una copia de la petición con la ruta de la llave y exige la llave misma (`puede_abrir`); la vista recibe la petición original. Así ningún rol gana redes ni estados: un rol con solo Abiertas y Cerradas de WhatsApp no abre Caducadas, Por reconectar ni otras redes, aunque tenga la entrada. Si pide un estado que su rol no tiene, se le redirige al primero que sí tiene; si no tiene ninguno en esa red, la guardia responde "No tienes acceso" igual que antes. La barra solo muestra lo que el rol puede abrir. Las redirecciones de corrección conservan solo los parámetros de navegación (`CONSULTA_PERMITIDA`). En POST o AJAX responden un JSON 403 en vez de un 302, por ejemplo si la sesión se pausó con el chat abierto.

**Alcance de datos:** no cambia. Cada vista delegada acota por sesiones como siempre. Cada chip de la barra superior muestra las conversaciones abiertas con mensajes sin leer de su red, con el mismo alcance que tenía el "sin leer" de la pestaña Abiertas de antes (`badge_scope` de `conversacionesSinGuardia`): en las sesiones con vista completa (dueño, supervisor, superusuario), todas; en las demás, solo las asignadas al usuario. Va en una sola consulta agrupada por proveedor; "Todas" suma las de todas las redes. Igual que antes, no se actualiza por WebSocket, solo al recargar. En comentarios el contador es `estado='nuevo'` con el alcance de `comentariosView` (`sesiones_vista_completa`, que para el superusuario abarca todas las organizaciones, igual que antes) y solo aparece en las redes que no son la actual. Los permisos del usuario y sus redes se calculan una sola vez por petición.

**Plantillas y estáticos** (v4: barra superior y acento cian, pedido del dueño: «ya no sería WhatsApp Workspace», «en ese nav ... filtros de las redes conectadas y las cuentas», «el color verde ya no iría porque ese es de WhatsApp»):
- `templates/base_chat.html`: la barra superior dice "Bandeja de conversaciones" debajo del nombre (bloque `subtitulo_chat`) y ofrece el bloque `barra_chat` para filtros. No pone tema por canal y carga `chat_marca.css` justo después de `chat_layout.css`. Así la hoja de colores de la organización (`tema_css_url`, que el flujo de colores pone antes de `{% block head %}`) va después y pisa los valores por defecto.
- Las pantallas de la bandeja llenan `barra_chat` con `_barra.html` `parte='filtros'`: chips "Todas" (con dos o más redes) y uno por red que el rol abre, con su ícono en su color y su contador de sin leer. "Todas" suma los de todas las redes. El chip activo es la página actual. A su lado va el selector de cuenta: `#sesion-selector`, con el mismo id y JS, en las bandejas por red; en "Todas", el formulario `?cuenta=`. Debajo de 768 px la barra pasa a dos filas, los chips se desplazan en horizontal y el selector queda compacto. Al abrir una conversación en el celular se oculta la fila de filtros.
- La columna izquierda conserva la fila "Mensajes: Conversaciones | Comentarios" (`parte='area'`), las pestañas de estado (`parte='estados'`, en el lugar de las de antes) y la búsqueda. La pestaña Abiertas ya no lleva el sin leer: lo muestra el chip de la red, con el mismo número, y la vista dejó de calcular `total_sin_leer`. Los totales de las pestañas (`total_abiertas`, `total_caducadas`, `total_finalizadas`) siguen saliendo de la vista con los mismos ids, así que el JS los sigue actualizando en vivo.
- `static/css/whatsapp/chat_marca.css`: el acento del chat sale de variables, no de colores fijos (v4.1).
  - Su `:root` define las variables del chat, y las reglas usan solo esas:
    - `--chat-acento: var(--bs-primary)`: superficie del acento.
    - `--chat-acento-rgb: var(--bs-primary-rgb)`.
    - `--chat-acento-suave`: tinte opaco de 6 % de `rgb(var(--chat-acento-rgb))` sobre blanco (`color-mix`). Con el vendor da `#f0f7fb`, que se ve como el `#f0f7f9` del panel. Va opaco y no con `rgba()` porque la barra lateral es `#FAFAF8` y un tinte transparente se veía más oscuro que en la v4.
    - `--chat-acento-texto: #007b99`: texto e íconos de acento, y fondo de hover con texto blanco. Es un valor propio porque el `--bs-primary-text-emphasis` del vendor es `#0e4f26`, el verde de la plantilla: pasa AA, pero cambiaría el aspecto y volvería el verde.
    - `--chat-sobre-primario: #1f2937`: texto sobre el primario sólido.
  - Halos y focos salen de `color-mix()` sobre `--chat-acento`. Con el `--bs-primary-rgb` del vendor (0, 129, 193) saldrían azules sin hoja de tema.
  - La hoja de colores de la organización (gancho `tema_css_url`) carga después y redefine `--bs-primary` y `--bs-primary-rgb`, y para el chat `--chat-acento-texto` y `--chat-sobre-primario`.
  - Con los valores por defecto el chat se ve como el panel (`tokens_compat.css`: `--fc-marca`, `--fc-marca-contraste`, `--fc-accion` y `--fc-accion-suave`).
  - Mapea a esas variables las `--chat-primary*` de `chat_layout.css` y la burbuja propia (tinte de 16 % del acento).
  - Colores por elemento:
    - Pestañas, estados y fila activos: fondo suave con texto de énfasis.
    - Botones principales, contadores y toast: primario con `--chat-sobre-primario`.
    - Caducadas sigue en rojo con texto blanco.
  - Algunas hojas de pantalla ganan por `!important` o porque cargan después: `stylenew/conversaciones.css`, `conversacion_plantillas.css` y `respuestas_rapidas.css`. Las reglas que tienen que ganarles llevan `.chat-app-body` delante: botón atrás, destello de conversación nueva, botón "Plantillas" y su contador, botón y lista de respuestas rápidas. El destello usa su propia animación `chat-conv-nueva` porque `stylenew/conversaciones.css` redefine `conv-nueva-pulse` en verde. `respuestas_rapidas.css` no se toca porque también la cargan pantallas de `base.html`.
  - Quedan en verde a propósito el chip "Exportar Excel" de caducadas y el interruptor del bot encendido, que son estados y no acento.
  - `whatsapp/test_bandeja.py::PlantillasTest` comprueba cuatro cosas: que las reglas usan solo las variables del chat (ni colores fijos ni `var(--bs-…)` fuera del `:root`), que cada fondo lleva su texto (acento → sobre-primario, suave → texto de acento, texto de acento → blanco), que los valores por defecto son los del panel y que cada pareja da ≥ 4,5:1.
- `listado.html` ya no repinta de verde el botón Enviar al terminar un envío. Un menú rápido nuevo propone `#007b99`, porque el `<input type="color">` necesita un hex. Los chips y puntos de menús sin color y la confirmación de envío del menú usan `var(--chat-acento-texto)`.
- Textos en español (v4.1):
  - `base_chat.html`: "Volver al panel", "Perfil", "Administración" (como en `base.html`), "Cerrar sesión" y `aria-label="Cerrar"` en los modales.
  - Burbujas: "Asesor" en vez de "Agent", en `mensajes_partial.html` y en `mensaje_enviado_partial.html`, que también usa el tiempo real.
  - `conversacion_item.html`: "Por reconectar", "Por plantilla" y "Pausado", con sus títulos.
  - El interruptor del bot dice "Bot ACTIVO".
- En comentarios (`base.html`), `_barra_pagina.html` usa botones y badges de Bootstrap; las tarjetas Nuevos, Respondidos y Ocultos y el filtro de estado siguen como estaban. `static/css/whatsapp/bandeja.css` lleva los estilos de los chips, la fila Mensajes, el estado de carga y la pantalla vacía. `static/js/whatsapp/bandeja.js` atenúa la barra al pulsar y la libera a los 8 s o al volver del historial; muestra el chip activo si los chips se desplazan y envía el selector de cuenta de "Todas" al cambiarlo. En comentarios, "Ver conversación" usa `/conversaciones/?conv=`.

**Otros cambios en las vistas compartidas:** voseo corregido en los textos de "sin sesiones" de `BRANDING_INBOX_CANAL` y en "revisa". Cerradas lista solo los pipelines del equipo (`pipelines_visibles`) en el modal "Asignar a pipeline" (antes listaba los de todos los clientes). El enlace `?conv=<token>` de las tres vistas comprueba `puede_ver_conversacion` antes de usar la conversación, y al mandar una cerrada a su pestaña el token viaja codificado (`urlencode`). Antes una conversación cerrada ajena respondía 302 y una inexistente 200, y esa diferencia servía para adivinar qué conversaciones existían.

**Menú** (`scripts/unificar_menu_bandeja.py`; por defecto solo muestra el plan): crea o reactiva `/conversaciones/` "Conversaciones" (orden 0) y `/comentarios/` "Comentarios" (orden 1). Da `/conversaciones/` a cada rol con alguna pantalla de conversaciones por red y `/comentarios/` al que tenía alguna de comentarios. Solo abren el menú y la raíz, así que nadie gana permisos. Saca las 14 pantallas por red de toda sección activa, sin desactivarlas ni quitarlas de los roles: `secure_module` exige un Modulo activo del rol y sus URL deben seguir funcionando. Pone las dos entradas nuevas en la sección que más tenía; con el menú ya por etapas (producción), en "Seguimiento". `--aplicar` exige reiniciar ANTES, porque la comprobación de rutas usa el código en disco. Guarda el respaldo en `/home/fastchat/respaldos/menu/menu_bandeja_respaldo_<fecha>.json`, marcado `aplicado` solo si la transacción terminó y con el id de la sección creada, si hubo. `--revertir <respaldo>` deshace solo lo que agregó o quitó y avisa si la sección de origen está inactiva (revierte antes `scripts/reagrupar_menu_etapas.py`). `seed_modulos` lleva las dos entradas en Mensajes y las 14 en `FUERA_DEL_MENU`; `seguridad/tests.py` exige que coincidan con `ANTERIORES` del script. Con el menú por tipo (`scripts/reagrupar_menu_por_tipo.py`, `.ai/docs/perfiles.md` §8) las dos pasan de Seguimiento a Mensajes.

**Pruebas** (sin base de datos):
`python -m unittest whatsapp.test_bandeja scripts.test_unificar_menu_bandeja` (con `DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings`; no necesitan `/etc/fastchatdj.env`). Simulan dos clientes y comprueban que `filtro_conversaciones_visibles` = recorrer el inbox sesión por sesión, sin mezclar clientes. También cubren:
- el SQL real compilado, incluido que el `COUNT` del paginador de "Todas" no agrupa ni calcula los no leídos;
- "Todas · Caducadas": la misma ventana y el mismo manager que la pestaña de WhatsApp (SQL), solo WhatsApp y con su permiso (B1), y el badge y el enlace a Caducadas de su red;
- que el sin leer de cada red tiene el alcance de la pestaña de antes, usuario por usuario sobre la simulación;
- que las pestañas conservan los ids de los contadores que actualiza el JS;
- los textos en español;
- la barra y el despacho;
- los enlaces: token de cuenta cifrado y `?conv=` codificado;
- los colores por variables y su contraste;
- los permisos de antes;
- el plan, la aplicación, la idempotencia y el revertir del menú.

### Comentarios de YouTube y LinkedIn en la bandeja (2026-11-27)

`/comentarios/youtube/` y `/comentarios/linkedin/` no son `ComentarioSocial`: `bandejaComentariosView` los delega a
`whatsapp/view_cuentas_oauth.comentarios` (en vivo desde la API de la red, con respuesta pública) detrás de
`con_guardia` con `/<red>/comentarios/`. `barra_comentarios` agrega sus chips (`REDES_COMENTARIO_EN_VIVO`,
`redes_comentario(usuario, en_vivo=True)`, misma consulta memorizada) y no entran en "Todas". Si el usuario no
tiene redes de Meta/TikTok pero sí estas, la raíz lleva a la suya. `estado_compartido.incr` acepta `cantidad`
(lo usa la cuota de YouTube). Ver `.ai/docs/linkedin_youtube.md`.

### Cuentas en pausa: se leen, no se responden (2026-11-28)

Pedido del dueño con sus dos números de WhatsApp en pausa: "WhatsApp me falta ver; aunque esté pausado, poder ver las
conversaciones viejas". `sesiones_visibles` exige `activo=True`, y la bandeja armaba con él las redes, las cuentas y
los listados: al pausar todas las cuentas de una red, la red desaparecía y su historial no se podía abrir.

**Alcance de lectura** (`whatsapp/permisos_sesion.py`): `sesiones_legibles`, `sesiones_legibles_vista_completa`,
`sesiones_legibles_de_asesor` y `filtro_conversaciones_legibles` son los de siempre sin exigir `activo=True`. Mismas
personas y mismas reglas por rol (dueño o miembro con perfil activo; el asesor, las suyas y las sin asignar): pausar no
amplía ni reduce quién lee. Una cuenta eliminada (`status=False`) y la de otro equipo quedan fuera, igual que antes.

| Camino | Antes | Ahora | Por qué |
|---|---|---|---|
| `bandeja.redes_conversacion` (píldoras y despacho) | `sesiones_visibles` | `sesiones_legibles` | la red sigue en la bandeja con todas sus cuentas en pausa |
| `bandeja.filtro_bandeja_todas` (filas de "Todas") | `filtro_conversaciones_visibles` | `filtro_conversaciones_legibles` | las conversaciones de la cuenta en pausa salen en "Todas" |
| `view_bandeja._cuentas` (selector de "Todas") | `sesiones_visibles` | `sesiones_legibles`, con `en_pausa` | la cuenta aparece marcada "en pausa" |
| `view_bandeja._destino_pedido` (`?sesion=`) y `_cuenta_visible` (`?cuenta=`, botón "Ingresar") | `sesiones_visibles` | `sesiones_legibles` | se entra a leer una cuenta en pausa |
| `conversacionesSinGuardia`, `conversacionesFinalizadasSinGuardia`, `conversacionesPendienteReconexionSinGuardia`: selector, sesión elegida, listado y contadores | `sesiones_visibles` / `sesiones_vista_completa` | `sesiones_legibles` / `sesiones_legibles_vista_completa` | abiertas, caducadas, por reconectar y cerradas de la cuenta en pausa |

**Lo que no cambia**: `sesiones_visibles`, `sesiones_vista_completa`, `sesiones_de_asesor`, `filtro_conversaciones_visibles`
y `contactos_visibles` (envíos, campañas, contactos, analítica, comentarios, publicaciones); `leer_sesion_id` y el selector
global (`view_sesion_activa`, `context_processors.selector_sesion`), que solo aceptan y guardan cuentas activas;
`bandeja.no_leidas_por_red`; `puede_ver_conversacion` (ya no miraba `activo`); el reparto masivo, que recibe
`sesiones_activas` (`sesiones_visibles`).

**Cuenta elegida**: `bandeja.cuenta_en_pausa_pedida(request)` acepta `?sesion=<id o token>` de una cuenta en pausa legible
y la recuerda en `request.session['bandeja_cuenta_en_pausa']` (`[cuenta, sesión global de ese momento]`) para que
cambiar de pestaña conserve la cuenta. Se olvida al elegir otra cuenta, al cambiar la sesión global o al reactivarla.
Elegirla nunca la convierte en la sesión global.

**Sesión global que quedó en pausa** (`bandeja.sesion_global_vigente`): `leer_sesion_id` devuelve la sesión global
guardada sin revalidarla, así que puede ser una cuenta que se pausó después de elegirla. La regla, igual en las tres
vistas: si nadie la pidió en esta petición (`?sesion=`, `?conv=`, cuenta recordada) y la red tiene otra cuenta activa,
la bandeja abre la primera activa, como antes de que las pausadas entraran al selector (y el reparto masivo no responde
"cuenta en pausa"). Si todas las cuentas de la red están en pausa, se respeta la guardada y se abre para leer.

**Solo lectura**: `ver_mensajes` devuelve `cuenta_en_pausa`. Con la cuenta en pausa el JS de los tres listados no muestra
la caja de respuesta ni las acciones (resolver, bot, asignar, reactivar, plantillas, menús rápidos) y pone en su lugar
`whatsapp/bandeja/_aviso_pausa.html`: "Esta cuenta está en pausa: puedes leer la conversación, pero no responder.
Reactívala en Conectar redes." (enlace a `/whatsapp/sesiones/` solo con `bandeja.puede_conectar`; si no, "Pide a quien
administra tu equipo que la reactive."). Reemplaza al velo `#offline-overlay`, que tapaba el historial, y a la alerta
`alert-sesion-pausada`, cuyo botón "Cambiar sesión" buscaba un selector que el layout del chat no tiene. "Tomar
conversación" no se ofrece en la lista de una cuenta en pausa, "Todas" marca cada fila con "En pausa" y los mensajes
(`mensajes_partial.html`, `mensaje_enviado_partial.html`) no pintan "Editar", "Eliminar para todos" ni "Reenviar".

**La pausa se lee antes de abrir una conversación**: el aviso sale desde que se elige la cuenta en pausa (el servidor lo
pinta sin `d-none` y el JS lo alterna con `_SESION_ACTIVA`), no solo al abrir un chat. El selector pone el estado
primero y corto ("En pausa · Ventas · 5939…"; en "Todas", "WhatsApp · en pausa · Ventas") para que se lea aunque el
selector cerrado corte el texto, y el punto ámbar lleva `role="img"`, `aria-label` y `title` ("Cuenta en pausa" /
"Cuenta activa"), que el JS actualiza al cambiar de cuenta.

**Lo que el servidor niega con la cuenta en pausa** (`sesion_pausada` + `MENSAJE_SESION_PAUSADA`): `send` (texto y
adjuntos, abiertas y cerradas), `enviar_plantilla_meta`, `reenviar_mensaje`, `editar_mensaje` y `eliminar_mensaje`
(en Baileys pausar no desconecta el socket: la edición o el borrado llegaban a WhatsApp), `menu_rapido_enviar`,
`toggle-bot` y `reiniciar-flujo` (la guardia va con el control de alcance de `ACCIONES_CONV`, antes de cada rama) y el
reparto y la reasignación masivos. `marcar-resuelto` cierra, pero sin despedida (`cerrar(enviar_despedida=False)`) y lo
dice en la respuesta. `tomar-conversacion` y `asignar-conversacion` asignan sin presentación ni handoff. Siguen
permitidos los cambios internos que no escriben al cliente: `toggle-bloquear-cierre`, estado de atención, posponer,
clasificación, nombre del contacto, notas y `terminar-sin-despedida`.

**Alcance de `menu_rapido_enviar`** (`view_sesiones.py`): antes de cualquier otra respuesta comprueba
`puede_ver_conversacion`. La conversación de otro equipo responde "Conversación no encontrada.", igual que una
inexistente: no revela si existe, si cerró ni si su cuenta está en pausa. Antes bastaba con tener acceso a
`/whatsapp/sesiones/` para enviar el menú rápido de una cuenta ajena.

**Sin leer**: un solo criterio, lo que se puede atender. `bandeja.no_leidas_por_red` (contador de las píldoras) cuenta
solo cuentas activas, y las filas de una cuenta en pausa no muestran la burbuja de sin leer (`todas.html` y
`conversacion_item.html`). Dentro de la conversación el divisor "Nuevo" sigue marcando desde dónde no se leyó.

**Estilo**: píldora de red, pestaña "Conversaciones", pestaña de estado y chip de filtro activos en azul primario relleno
(`var(--fc-btn-primario, #2563eb)`), igual que los contadores y la burbuja de sin leer de cada fila, solo en
`static/css/whatsapp/bandeja.css` (`?v1.3`). El resto del acento del chat (`chat_marca.css`, `--chat-acento`: punto de
conversación abierta, icono de marca, botón de enviar) no se toca aquí.

**Celular y tableta** (`bandeja.css`): hasta 991 px las píldoras que no son la activa quedan en icono más contador (el
nombre sigue en el árbol de accesibilidad, oculto con `clip-path`), así caben "Todas" y tres redes. Hasta 767 px el
selector de cuenta pasa a su propia fila, a todo el ancho, y píldoras y selector miden 44 px (el selector, con texto de
16 px); `--chat-navbar-h` sube de 104 a 154 px. La tira de píldoras lleva `padding-right` y una máscara de 16 px en el
borde derecho: solo se nota cuando hay más redes de las que caben. El selector cede ancho antes que las píldoras
(`flex: 1 1 120px; max-width: 220px`).

**Pruebas**: `whatsapp.test_bandeja_pausadas` (base en memoria, datos inventados): red visible con todas sus cuentas en
pausa, "Todas" y cada pestaña de la red, lectura del historial, búsqueda y paginación, cuenta recordada, sesión global
que quedó en pausa, envíos negados (incluidos editar, eliminar, bot y despedida, cada uno con su control con la cuenta
activa), alcance por usuario (otro equipo, asesor, miembro dado de baja, menú rápido ajeno) y cuenta eliminada oculta.

Pendientes que este cambio no toca: `reiniciar-flujo` falla siempre por `select_related('sesion')` (con la cuenta en
pausa ya responde antes la guardia; arreglar la consulta haría funcionar la acción en cuentas activas, y eso se decide
aparte); una conversación de una cuenta eliminada se abre por `?conv=` o por pk para su dueño (`puede_ver_conversacion`
no mira `status`); `cerrar()` resume con IA aunque la cuenta esté en pausa; las pestañas, el buscador y los botones de
la cabecera del chat miden menos de 44 px en celular (CSS compartido del chat).

### Fase 2: lo que falta de "Todas" (diseño, no implementado)

La lista "Todas" ya está (ver arriba): los puntos 1 a 3 quedaron resueltos así en `filtro_bandeja_todas` y `_consultar_todas`. Faltan el 4 y el 5 para responder dentro de "Todas" sin cambiar de pantalla y que la lista se actualice sola; hoy cada fila abre la bandeja de su red.
1. **Alcance:** `red='todas'` en la bandeja → `conversacionesSinGuardia(canal_fijo='todas')` con `filtro_conversaciones_visibles(usuario)` (ya hecho y probado) como filtro base, en lugar de `sesion_seleccionada` + `filtro_conversaciones_por_rol` (`view_conversaciones.py`, cerca de `sesion_seleccionada = ...`). Interruptores por red: `?redes=whatsapp,instagram`, recordados en `localStorage`, y filtran `contacto__sesion__proveedor__in`. `canal_conversacion_permitido` acepta cualquier proveedor de esas redes.
2. **Paginación:** hoy `load_conversations` trae todo (`list(qs)`). En Todas: páginas de 50 por actividad (`contacto__fecha_ultimo_mensaje`) con "Cargar más" al final del parcial.
3. **Sin N+1:** mismo `select_related` y anotaciones. El ícono de red sale de `contacto.sesion.proveedor`, que ya viene en la consulta. `conversacion_item.html` debe comparar con `conversacion.contacto.sesion.numero` en vez del `sesion_numero` único del contexto.
4. **Tiempo real:** consumidor nuevo `BandejaConsumer` (`ws/bandeja/`). Al conectar calcula las sesiones visibles con `permisos_sesion` y se une a `whatsapp_sessionroom_<id>` de cada una. Reusa el evento `whatsapp_event` y el filtro por rol de `SessionRoomConsumer.get_conversacion_data`, así los emisores no cambian. Una sola conexión, no una por sesión.
5. **Responder por el canal correcto:** `send` ya resuelve `get_whatsapp_service(conversacion.sesion)` desde la conversación. Lo que depende del selector de sesión sí debe usar la sesión de la conversación activa (`ver_mensajes` devolvería `sesion_id` y `proveedor`): respuestas y menús rápidos, botón WhatsApp Web, cola offline y bloqueo por sesión pausada. Las acciones masivas por sesión se ocultan en Todas.
6. **Pruebas:** despacho, paginación, pertenencia del consumidor a los grupos (incluido que nunca se una a sesiones de otro cliente) y `send` por proveedor con servicios simulados, más una prueba manual con datos reales.
Estimación: 3 a 4 días de desarrollo y 1 de pruebas con un usuario que tenga sesiones de prueba (el usuario de capturas no tiene ninguna).

### Misma unificación para las demás secciones repetidas por red (propuesta, no implementada)

| Hoy (por red) | Propuesta | Base que ya existe |
|---|---|---|
| Contactos: `/whatsapp/contacto/`, `/instagram/contactos/`, `/facebook/contactos/`, `/tiktok/contactos/` | "Contactos" (`/contactos/<red>/`) con la misma barra y "Todas" por defecto | `contactoView(canal_fijo)` ya filtra por red; Todas = sin `canal_fijo`, acotado por `sesiones_visibles` |
| Sesiones y cuentas: `/whatsapp/sesiones/`, `/instagram/sesiones/`, `/facebook/sesiones/`, `/tiktok/sesiones/` | "Canales": una pantalla con una tarjeta por red (estado, cuentas conectadas, botón Conectar) | El tablero `/whatsapp/sesiones/` ya pinta tarjetas de todas las redes y el modal "Nueva conexión" tiene un panel por red |
| Centros: `/whatsapp/centro/`, `/instagram/centro/`, `/facebook/centro/`, `/tiktok/centro/` | Dentro de "Canales", como detalle de cada tarjeta | Vistas `centro*View` por app |
| Monitoreo: `/whatsapp/monitoreo/`, `/instagram/monitoreo/`, `/facebook/monitoreo/`, `/tiktok/monitoreo/` | "Monitoreo de webhooks" (`/monitoreo/<red>/`, perfil administrativo) con selector de red | Vistas `monitoreo*View` por app |
| Publicaciones: `/instagram/publicaciones/`, `/facebook/publicaciones/` | **Hecho 2026-11-26**: `/publicaciones/<todas\|instagram\|facebook>/` | `.ai/docs/instagram_comentarios.md` § Publicaciones en un solo lugar |
| Reglas de comentarios: `/instagram/reglas-comentarios/`, `/facebook/reglas-comentarios/` | "Respuestas a comentarios" con selector de red | `view_reglas_comentarios` ya es genérica |

## Arranque sin torch 2026-11-27

`whatsapp/services.py` importa `transcribe_whatsapp_audio` en todos los procesos (workers de gunicorn, Daphne y cada
cron), y ese módulo hacía `import whisper` arriba, lo que cargaba torch aunque nadie transcribiera. Ahora `whisper` se
importa dentro de `transcribe_audio`, la primera vez que un proceso transcribe. torch entraba también por otro camino:
langchain_core importa `transformers`, y este carga torch cuando `USE_TORCH` vale AUTO. Por eso `fastchatdj/__init__.py`
pone por defecto `USE_TORCH=0` y `TRANSFORMERS_VERBOSITY=error`. Ningún código de fastchat usa torch a través de
transformers; whisper lo sigue importando por su cuenta. Medido con `django.setup()` + `import whatsapp.services`:
de 6,96 s de CPU y 622 MB a 4,0 s y 170 MB. Pruebas: `whatsapp/test_transcripcion_perezosa.py`.

## Ficha del contacto, historial único y divisor "Nuevo" (2026-11-27, UX-3a y 3c)

- **Botón "Ficha"** en la cabecera del chat (`#chat-header`): abre un panel con dos pestañas. En pantallas anchas es un panel a la derecha, sin salir del chat; en 390 sube desde abajo con fondo y se cierra con "Cerrar", con el fondo o con Escape (el foco queda atrapado en el panel y vuelve al botón). Lo crea `static/js/whatsapp/ficha_contacto.js` con estilos de `static/css/whatsapp/ficha_contacto.css`; los carga un pequeño cargador al final de `static/js/whatsapp/historial_cliente.js`, que ya usa la bandeja (así no hubo que editar `listado.html`; el cargador pide los dos archivos con `?v1.0`, súbelo al cambiarlos).
- **Ficha** (`GET /whatsapp/ficha-contacto/<conversación>/`): datos del contacto y sus cuentas, etiquetas, etapa y valor del pipeline, origen de campaña (`origen_campana.resumen`) y próximas citas (`agenda.Turno`). Lógica en `whatsapp/historial_contacto.py` (`ficha`), vista en `whatsapp/view_ficha_contacto.py`.
- **Historial único** (`GET /whatsapp/historial-contacto/<conversación>/?antes=<fecha ISO>`): mezcla en orden de tiempo mensajes, cambios de etapa (`HistorialEtapaPipeline`), toques de campaña (`ToqueCampana`) y citas, del contacto y de los `contactos_relacionados` (mismo `meta_user_id` o mismo teléfono) dentro del alcance del usuario. Cada fuente se pide acotada a 40 filas y la unión se ordena en memoria; "Ver anteriores" sigue por fecha. Para sumar una fuente basta agregarla a `FUENTES_EXTRA`.
- **Alcance:** las dos vistas son solo GET, exigen personal (staff) y una conversación que `puede_ver_conversacion` deje ver; una ajena o inexistente da el mismo 404 JSON. Todo parte de `permisos_sesion.contactos_visibles`.
- **Divisor "Nuevo":** `mensajes_partial.html` lo pinta antes del primer mensaje del cliente con `leido=False` (etiqueta `primer_no_leido` de `whatsapp/templatetags/chat_ficha.py`). Es igual para todo el equipo: usa `leido`, sin tabla por asesor. El mismo parcial lleva un marcador `.fch-marca` con el id de la conversación, que es lo que el JS usa para saber a qué contacto abrir.
- **Pruebas:** `whatsapp.test_ficha_historial`.

## Notas internas, próximo paso y alta en el pipeline (2026-11-27, UX-3b, 3d y 3e)

- **Tablas nuevas** (migraciones whatsapp 0076 y 0077, a mano; 0076 depende de `0075_planificador_contenido`, así que el Planificador se publica antes): `NotaInterna` (conversación, contacto, texto de hasta 2000, `menciones` M2M, autor en `usuario_creacion`) y `ActividadPipeline` (tarjeta, tipo llamar/escribir/reunión/tarea, título, `vence_en`, responsable, hecha, `hecha_por`, `turno` = cita ligada). Índices: `whatsapp_nota_conversacion_fecha`, `whatsapp_nota_contacto_fecha`, `whatsapp_actividad_card_pend` y el parcial `whatsapp_actividad_resp_pend` (solo pendientes).
- **Notas:** pestaña "Notas" del panel de la ficha (`GET/POST /whatsapp/notas/<conversación>/`). Las menciones son botones con los compañeros (`companeros_de_equipo`); el servidor revalida los ids y rechaza cualquier mención fuera del equipo sin guardar nada. En el chat salen en ámbar, con "Nota interna · solo tu equipo", escapadas y en su lugar por fecha (`notas_antes` y `notas_restantes` en `whatsapp/templatetags/chat_ficha.py`). Nunca son un `MensajeWhatsApp`: ningún camino de envío las toma; una prueba revisa que `NotaInterna` solo aparece en los módulos de notas, el historial y el modelo. Todo POST pasa por CSRF (el JS manda `X-CSRFToken` con el token del formulario).
- **Próximo paso:** en la ficha, con el semáforo `na.semaforo` (rojo "Sin próximo paso" o "Vencida", naranja "Vence hoy", verde "A tiempo"; el color siempre lleva texto), botón "Hecho" (`POST /whatsapp/actividades/<id>/hecha/`, guarda `hecha_por`) y formulario para definir el siguiente (`POST /whatsapp/actividades/<tarjeta>/crear/`; el responsable debe ser del equipo; `turno` opcional se valida contra `contactos_visibles`). `na.semaforo_de_cards(queryset)` anota `proximo_paso` (el vencimiento pendiente más cercano) en una sola consulta, listo para el kanban.
- **Alta única:** "Añadir al pipeline" en la ficha (`POST /whatsapp/pipeline/alta/<conversación>/`) pone la conversación de cualquier red en la primera etapa abierta del pipeline por defecto del equipo y registra el cambio en `HistorialEtapaPipeline`; si ya está, no la duplica.
- **Redactor del chat:** `listado.html` tiene el selector "Responder al cliente | Nota interna" sobre el campo de texto. En modo nota el envío no pasa por el flujo normal: `fchEnviarNota` (en `ficha_contacto.js`) hace `POST /whatsapp/notas/<conversación>/` con CSRF y agrega la nota, en ámbar, al chat; los botones de @mención salen de los compañeros del equipo. El modo vuelve a "Responder al cliente" al cambiar de conversación. La pestaña "Notas" del panel queda como lista y como segundo punto de entrada.
- **Kanban (`/whatsapp/pipeline/`):** cada tarjeta muestra el semáforo con texto y la fecha del próximo paso (`na.semaforo_de_cards` en una consulta por columna; las etapas ganadas y perdidas no llevan semáforo). Cada columna tiene "Añadir oportunidad": busca entre las conversaciones del equipo sin oportunidad, de cualquier red (`GET /whatsapp/pipeline/conversaciones/?q=`, máximo 10, alcance de `conversaciones_del_equipo`), y la añade con la acción de siempre `agregar_card`. Script: `static/js/whatsapp/pipeline_oportunidad.js` (también marca la píldora de red, abre la primera columna desde «Añadir oportunidad» de la barra y pinta el color de cada etapa).
- **Pruebas:** `whatsapp.test_notas_actividades`.

## Respuestas y menciones de historias en el chat (2026-12-04)

Pedido del dueño: "respondí a historia y no sé dónde verla". Instagram y Messenger entregan la respuesta a una
historia como un mensaje directo con `reply_to.story` (`id` y `url`), y la mención como un adjunto `story_mention`.
Antes solo se usaba el id para las reglas por DM y el chat no lo marcaba.

- **Tabla nueva `InteraccionHistoria`** (`whatsapp/models.py`, migración escrita a mano `0085_interaccion_historia`,
  SQL equivalente en `staging_diseno/lote_historias_migracion.sql`): `mensaje` (uno a uno, `related_name`
  `interaccion_historia`), `tipo` (`respuesta` o `mencion`), `id_historia` (el `id_externo` de `HistoriaSocial`, con
  índice), `imagen_url` (la URL que mandó Meta) y `creado`. No toca tablas existentes.
- **Webhook** (`meta_social_webhook_view._social_a_eventos_internos`): además de `_story_id`, pasa `_story_url`.
- **Pipeline** (`procesar_mensaje.process_incoming_message`): después de crear el `MensajeWhatsApp` entrante, si el
  evento trae `_story_id` o `_mencion_historia`, crea la `InteraccionHistoria` dentro de su propio `atomic()` (con
  `ATOMIC_REQUESTS` un fallo no rompe la transacción del webhook); cualquier error solo queda en el log.
- **Chat** (`mensajes_partial.html`): la burbuja entrante muestra «Respondió a tu historia» con la miniatura (abre en
  Fancybox) o «Te mencionó en su historia» (la imagen de la mención ya llega como adjunto del mensaje). La miniatura
  sale de `HistoriaSocial.imagen_url` si la historia ya se copió y, si no, de la URL de Meta
  (`InteraccionHistoria.miniatura`). Las cinco consultas que pintan el parcial (las tres vistas, el consumer y el
  historial del cliente) usan `select_related('interaccion_historia')`. Estilos `.msg-historia*` en
  `static/css/whatsapp/chat_layout.css` (`base_chat.html` v3.3).
- **Publicaciones › Historias** (`publicaciones_unificadas.anotar_respuestas_historia`, solo en ese segmento): cada
  tarjeta cuenta las respuestas por mensaje de su cuenta y su historia, y el botón principal «Ver la respuesta» /
  «Ver la última respuesta» abre `/conversaciones/?conv=<token>` del chat más reciente.
- Pruebas: `whatsapp/test_respuestas_historia.py`.

## La cuenta del encabezado como filtro por defecto (2026-12-05)

Pedido del dueño: "revisa todas las ventanas que tengan sus filtros por redes y la cuenta marcada por defecto". La
cuenta elegida en el selector del encabezado (`session['wa_sesion_id']`) ya la respetaban Campañas, Plantillas y la
bandeja de una red; las pantallas unificadas arrancaban siempre en «Todas».

- `bandeja.cuenta_del_encabezado(request, cuentas)`: devuelve esa cuenta solo si está entre las que la pantalla
  muestra (de otra red o ajena: None) y no está en pausa con otra activa. Solo lee: no cambia el encabezado.
- La usan, cuando la URL no trae el filtro: Conversaciones › Todas (`?cuenta=`, `view_bandeja._render_todas`),
  Comentarios (`?sesion=`, solo cuentas de Instagram, Facebook o TikTok), Publicaciones y Contactos (`?cuenta=`).
- Elegir «Todas» en la pantalla manda el parámetro vacío y gana al encabezado; la paginación y la búsqueda lo
  conservan (`cuenta=&` / `sesion=` y el campo oculto de la búsqueda de Todas).
- Selector del encabezado: YouTube y LinkedIn tienen su grupo y su chip (antes caían en WhatsApp); los chips de una
  red sin cuentas se ocultan y lo marcado se recuerda en el navegador (`localStorage` `fc_selector_canales`,
  `selector_sesion_global.js?v1.6`).

Pruebas: `whatsapp/test_cuenta_encabezado.py`. Pendiente (siguiente lote): filtro de cuenta en Planificador, Pipeline,
Citas y Respuestas automáticas, y filtro de red en Pipeline y Citas.

### Rutas por red → bandeja única (2026-12-06)

Pedido del dueño ("está terrible tener por red nuestras propias URLs"): `/<red>/conversaciones/`,
`/<red>/conversaciones-finalizadas/`, `-pendiente-reconexion/`, `/whatsapp/conversaciones-caducadas/` y
`/<red>/comentarios/` (Instagram, Facebook, TikTok, YouTube y LinkedIn) redirigen a
`/conversaciones/<red>/<estado>/` o `/comentarios/<red>/`, con la misma consulta (`bandeja.a_la_bandeja_unica`,
mapa en `bandeja.ruta_unificada`, que sale de `bandeja.llaves_de_red`). Desde el 2026-12-08 (§ Llaves de red
integradas) redirigen con 302 en cualquier método: ya no atienden POST ni AJAX ni conceden el permiso. Pruebas:
`tiktok/test_conectar_unico.py` (`BandejasPorRedALaUnicaTest`) y `whatsapp/test_integrar_permisos_red.py`.

Desde el 2026-12-09 estas URLs viejas (y las de Publicaciones y Reglas de comentarios por red, y
`/seguridad/credencial-meta/`) ya no están en las tuplas `<app>_urls`: van en `redirecciones_viejas` de cada
`urls.py`, solo como `re_path`. Así el detector «Extraer URLs nuevas» de Módulos del sistema no las ofrece como
pantallas nuevas y los enlaces viejos siguen redirigiendo.

### Llaves de red integradas (lote integrar_permisos_red, 2026-12-08)

Pedido del dueño: no más URLs por red repetidas; "Redirigir y borrar de BD". La regla B1 (qué redes y estados abre
cada rol) ya no usa como llave las pantallas por red de antes sino la URL integrada de cada red, que es un `Modulo`
fuera de las secciones del menú (`bandeja.llaves_de_red`, 23 pares llave ← URL de antes):

| Tipo | Llave (Modulo) | URL de antes (solo redirige, 302) |
|---|---|---|
| Conversaciones | `/conversaciones/<red>/<abiertas\|caducadas\|por-reconectar\|cerradas>/` (los estados de `estados_de_red`) | `/<red>/conversaciones/`, `-finalizadas/`, `-pendiente-reconexion/`, `/whatsapp/conversaciones-caducadas/` |
| Comentarios | `/comentarios/<instagram\|facebook\|tiktok\|youtube\|linkedin>/` | `/<red>/comentarios/` |
| Publicaciones | `/publicaciones/<instagram\|facebook\|tiktok\|youtube\|linkedin>/` | `/<red>/publicaciones/` (YouTube y LinkedIn van al formulario `/publicaciones/<red>/nueva/`) |
| Respuestas automáticas | `/respuestas-automaticas/<instagram\|facebook>/` (abierta en el navegador lleva a `?red=<red>`) | `/<red>/reglas-comentarios/` |

- `puede_abrir` y `con_guardia`: la entrada del menú de cada raíz (`RAICES`: `/conversaciones/`, `/comentarios/`,
  `/publicaciones/`, `/respuestas-automaticas/`) abre su raíz, pero no concede ninguna llave (`es_llave_de_red`).
- `con_equivalentes` (en `rutas_del_usuario`, `seguridad.redes.urls_permitidas` y
  `seguridad.funciones_inicio.urls_permitidas`): cada URL de antes equivale a su llave y al revés. Así el código se
  despliega antes que los datos y las pantallas que todavía enlazan o comprueban una URL de antes (guías, inicio,
  etapas, tarjetas de cuentas) siguen igual; sus enlaces pasan por la redirección.
- Migas y menú: las llaves no son entradas del menú; `migas.modulo_mas_especifico` las ignora, así manda la entrada de
  su raíz (sección y nombre de siempre).
- Código borrado (v2 del lote): las vistas por red que ya no tenían ruta (`conversacionesView`,
  `conversacionesFinalizadasView`, `conversacionesPendienteReconexionView`, `conversacionesCaducadasView`,
  `comentariosView` y sus envoltorios de `instagram/`, `facebook/` y `tiktok/`, `comentariosView` de YouTube y LinkedIn,
  y la grilla `view_publicaciones_social.py`). Solo quedan las `*SinGuardia` que llama la bandeja. `a_la_bandeja_unica`
  es la vista de las URLs de antes, sin parámetro. Los enlaces internos (tarjetas de cuentas, guías, inicio, pipeline,
  correos con `?conv=`, que ahora van a `/conversaciones/?conv=`) apuntan directo a las URLs integradas; el 302 queda
  para enlaces guardados o externos. Excepción: los textos del recorrido guiado (`static/js/whatsapp/tour_guiado.js`)
  siguen enlazando `/<red>/reglas-comentarios/`, porque el texto es la clave de su traducción compilada.
- `con_equivalentes` (y su uso en `puede_abrir`, `seguridad.redes.urls_permitidas`,
  `seguridad.funciones_inicio.urls_permitidas` y el cambio de ruta de `con_guardia` hacia la URL de antes) es
  **transitorio**: sirve mientras queden módulos con URLs por red de antes. Cuando `scripts/integrar_permisos_red.py
  --aplicar` haya corrido y no quede ningún `Modulo` con esas URLs (su vista previa dice «Nada que hacer»), se puede
  quitar: borrar `con_equivalentes` y esos cuatro usos, y dejar `llaves_de_red`, que siguen usando `ruta_unificada`
  (las redirecciones), el editor de roles y el script. Antes de quitarlo, confirmar que no se va a usar `--revertir`.
- v3 del lote: `reactivar_si_responde` solo corre con una respuesta nueva de Meta (no de la caché); el script de datos
  tiene `--revertir RESPALDO` (recrea con su id los módulos borrados, con roles y secciones, y borra las llaves que
  creó; idempotente); `scripts/agregar_menu_linkedin_youtube.py`, `unificar_menu_bandeja.py`,
  `unificar_menu_publicaciones.py` y `unificar_menu_respuestas_automaticas.py` son obsoletos y se niegan a correr; la
  lista por red de reglas de comentarios (`reglas_comentarios/listado.html`) se borró porque era inalcanzable.
- Contactos queda con sus URLs por red (`/whatsapp/contacto/`, `/<red>/contactos/`) como llave: `/contactos/<red>/` es
  de solo lectura y el alta, la edición, la importación y la exportación siguen en la pantalla de cada red.
- Datos: `scripts/integrar_permisos_red.py` (vista previa por defecto, `--aplicar` con respaldo JSON en
  `/home/fastchat/respaldos/menu/`) crea o reactiva las 23 llaves, se las da a los roles que tenían la URL de antes,
  borra los `Modulo` de antes (y `/seguridad/credencial-meta/`) con sus filas de roles y secciones, y comprueba rol por
  rol que nadie gane ni pierda una red. Corre después de desplegar el código; es idempotente.
- Editor de roles (`/seguridad/grupo/urls/<pk>/<slug>/?action=change`): pestañas «Menú», «Redes que ve este rol»
  (las llaves por tipo y red, `bandeja.llaves_por_tipo`, con Contactos) y «Otras pantallas sin sección». Ver
  `.ai/docs/perfiles.md` § Editor de roles.


## Bandeja de tres paneles, ficha editable, banderas y cierre cuando el cliente agradece (2026-12-07)

Del estudio comparativo con GoHighLevel (`staging_diseno/propuestas/comparativa_ghl_arm_mensajeria_2026-12-06.md` § C.2):
lista, hilo y ficha en la misma pantalla, con la ficha editable.

- **Disposición** (`static/js/whatsapp/ficha_contacto.js?v1.5`, `static/css/whatsapp/ficha_contacto.css?v1.5`): desde 1200 px
  el panel de la ficha (pestañas Ficha, Notas, Historial) se acopla como tercera columna de `.chat-layout` (lista 330 |
  hilo | ficha 340), aparece al abrir una conversación y se pliega con «Plegar» o con el botón «Ficha» de la cabecera; el
  estado se recuerda en `localStorage` `fc_ficha_plegada` (lectura y escritura con try/catch: sin almacenamiento queda
  abierta). Entre 768 y 1199 px la ficha es un panel deslizable desde la derecha con fondo (diálogo, Escape y foco
  atrapado, como antes). Debajo de 768 px sigue el flujo lista → hilo y la ficha sube como hoja desde «Ficha». No se
  tocó el envío, los atajos, el tiempo real ni `listado.html` (solo sus enlaces de estilos y scripts). Las tres
  plantillas de la bandeja cargan además `/static/telinput/css/intlTelInput.min.css?v1.0` para las banderas.
- **Ficha editable** (`whatsapp/ficha_edicion.py`, `POST /whatsapp/ficha-contacto/<conversación>/campo/` con `campo` y
  `valor`, CSRF): nombre, teléfono (solo en cuentas de Instagram, Facebook y TikTok, decidido por el proveedor de la
  SESIÓN y no por `contacto.canal`; se guarda en `Contacto.telefono_contacto`, nunca en `numero_telefono`,
  `contacto_numero` ni `from_number`: un contacto de red social con `canal` 'whatsapp' heredado conservaría su PSID
  aunque luego pase por `Contacto.save`; en WhatsApp el número es la identidad del chat y no se edita), etiquetas (agregar por id o nombre dentro de
  `etiquetas_del_equipo`, crear si no existe, quitar) y correo (solo en el `Cliente` del CRM vinculado explícitamente a ESE contacto: `contacto_origen` o un `ClienteOrigen`
  suyo, nunca uno hallado por coincidencia de teléfono; sin cliente, «Registrar cliente» abre el alta de siempre). Nombre
  y teléfono se escriben con un UPDATE de esos campos, sin pasar por `Contacto.save`. Valida en el servidor, deja
  `core.funciones.log` con el valor anterior y el nuevo, e invalida la caché de la ficha. El asesor y la etapa usan las
  acciones de siempre (`asignar-conversacion` sobre la ruta de la bandeja, con `nota_interna` actual para no borrarla,
  y `mover_card` de `/whatsapp/pipeline/`), así siguen el aviso al asesor, el mensaje al cliente, CAPI y las
  automatizaciones. Las notas siguen en la pestaña Notas y en el redactor.
- **Teléfono para mostrar** (`banderas.telefono_para_mostrar`): el escrito en la ficha (`telefono_contacto`) si lo hay;
  si no, `numero_telefono` o `contacto_numero` como siempre. Lo usan, solo para leer: la exportación de carga de asesores (`funciones_carga_asesores`), Contactos unificados
  (`contactos_unificados.fila`, el detalle) y la variable `telefono` por defecto al crear el cliente desde un flujo
  (`crm/funciones_cliente.cliente_upsert`). La API (`api_rest._ser_contacto`) conserva `numero` exactamente como antes
  (un integrador lo reenvía a POST contactos) y suma el campo nuevo `telefono_contacto` (vacío si no hay). El teléfono
  escrito NO une historiales: `contactos_relacionados` sigue uniendo solo por `meta_user_id` y `numero_telefono`.
  Ningún identificador de mensajería cambia.
- **Permisos por rol** (`ficha_edicion.permisos`): editar el contacto si el rol abre la pantalla de contactos de su red
  (`contactos_unificados.URL_POR_RED`); el selector de asesor solo con vista completa de la cuenta (dueño, supervisor,
  superusuario); el bloque de pipeline (etapa, próximo paso, alta) si abre `/whatsapp/pipeline/`; el cliente y el correo
  si abre `/crm/cliente/`; las citas si abre `/agenda/citas/`. Alcance de siempre: `_conversacion` exige personal y
  `puede_ver_conversacion` (el asesor ve las suyas y las sin asignar); una conversación de otra cuenta da 404 igual que
  una inexistente.
- **Carga y caché:** la ficha se pide al abrir la conversación (`GET /whatsapp/ficha-contacto/<id>/`) y el HTML se
  guarda `TTL_FICHA` = 10 s en la caché local del proceso, por conversación y usuario, con una versión por contacto en
  `whatsapp.estado_compartido` (así vale para los 8 workers) que sube al guardar un campo, al crear
  o marcar hecha una actividad y al dar de alta en el pipeline (`view_notas_actividades`); `?fresca=1` la salta (la usa
  el JS después de cada guardado). Un cambio hecho desde otra pantalla (kanban, asignación, módulos del rol) se ve a más tardar en 10 s. `historial_contacto.ficha(contacto, usuario, conversacion)` suma el
  historial resumido (5 conversaciones y 3 oportunidades, dos consultas acotadas) y el enlace a la ficha completa.
- **Banderas** (`whatsapp/banderas.py`): tabla local generada del `static/telinput/js/data.js` (intl-tel-input 17.0.19)
  con nombres en español de CLDR; prefijo más largo y códigos de área para los países que comparten prefijo (+1, +44,
  +7, +39…). Solo números de 8 a 15 dígitos; en redes sociales solo un teléfono escrito a mano (nunca el PSID, IGSID ni
  LID). Sin prefijo reconocible no hay bandera. Etiquetas `{% bandera contacto %}`, `{% bandera_pais pais %}` y
  `{% pais_contacto contacto as pais %}` en `templatetags/chat_ficha.py`: lista (`conversacion_item.html`, «Todas»),
  ficha y cabecera (el marcador `.fch-marca` de `mensajes_partial.html` lleva `data-pais-iso`/`data-pais-nombre` y el JS
  pone la bandera antes de `#contacto-numero`). Sprite con `role="img"` y el país como `aria-label`.
- **Cierre cuando el cliente agradece** (`whatsapp/cierre_agradecimiento.py`): la bandeja SUGIERE cerrar (marca «Solo
  agradeció» en la lista abierta y en «Todas · Abiertas», y aviso sobre el redactor con «Cerrar», que dispara el
  `#marcar-resuelto` de siempre con su confirmación, y «Mantener abierta», `POST /whatsapp/cierre-sugerido/<id>/mantener/`,
  que guarda en la conversación (`agradece_mantener_id`, base de datos) el id del último mensaje del cliente y deja log:
  ni la lista, ni el hilo, ni el cron la sugieren o cierran hasta que el cliente escribe otro mensaje). El hilo pregunta
  `GET /whatsapp/cierre-sugerido/<id>/` al abrir y tras cada mensaje nuevo; esa consulta no llama a la IA.
  - Reglas (`clasificar_texto`): sin `?`/`¿`, hasta 160 caracteres y 14 palabras; vocabulario de cierre fuerte (gracias,
    thanks, listo, chao, bye…), débil (ok, perfecto, vale…), relleno («por la info», «que tengas buen día»…) y bloqueos
    (pero, precio, mañana, confirmo, factura, need, when…); emojis de agradecimiento y de queja. Resultado AGRADECE, NO o
    DUDA.
  - Nunca se sugiere con una pregunta del cliente sin responder (su ráfaga desde nuestro último mensaje debe ser solo
    agradecimiento), una pregunta nuestra posterior, un mensaje nuestro `pendiente` o `fallido`, una oportunidad abierta
    (etapa ni ganada ni perdida) en la conversación, una cita `pending`/`rescheduled` del contacto desde hace 1 h, o si
    no le respondimos nunca. Tampoco si nuestro último mensaje antes del cliente era una pregunta u oferta por confirmar
    (`clasificar_turno`: «¿Te reservo la cita?» → «dale, gracias» es una aceptación), ni si prometía o anunciaba una
    acción futura nuestra (`PROMESA`: te envío, te mando, te paso, te aviso, te llamo, te escribo, en un momento, en
    breve, enseguida, déjame revisar, lo consulto, puedo enviarte, I'll send, let me check…), ni con una acción nuestra
    dirigida al cliente en presente o futuro (te/le/les + llamamos, contactamos, enviamos, avisaremos, estaremos
    avisando…), algo que «le llega» o «recibirá(s)», o un marcador de futuro (mañana, en unos minutos, a primera hora,
    más tarde, el lunes…) junto a una acción nuestra; un marcador de pasado (ya, ayer, antes) anula estas tres reglas.
    «Te envío la cotización en un momento» → «gracias» deja algo pendiente; «Quedó registrado para mañana a las 10»
    (cita confirmada, sin acción nuestra pendiente) sí cierra. Lo ya entregado sí cierra («Listo, ya te lo envié» → «gracias»). La
    única excepción a la pregunta es «¿algo más?» → «no, gracias», que sí cierra.
  - IA solo si la regla duda y la cuenta la tiene: `clave_ia_para` usa `crm.claves_defecto.clave_general_para_agente`
    (IA de la plataforma del cliente encendida y con tope), `crm.topes_ia.clave_disponible` y `evaluar_topes` sin
    modificarlos; `invocar_json` registra `ConsumoTokenIA` (origen `otro`, conversación, agente y cliente; vista previa
    «Cierre por agradecimiento · conversación N»). Hasta 6 mensajes de contexto y 40 tokens de salida. La IA nunca corre
    en una petición web (ni la lista ni el hilo): la llama `clasificar_dudosas` como ÚLTIMO paso del cron de despedida
    (después de las despedidas, los cierres por expiración e higiénicos y el cierre por agradecimiento, que no llama a
    la IA), cada 10 minutos, y SOLO en cuentas con el cierre automático encendido (en las demás la sugerencia es solo por reglas: no se
    gasta IA del cliente en algo que no pidió), para conversaciones abiertas de las últimas 24 h, sin asesor ni flujo
    esperando, en las que la regla duda. Cada llamada tiene tiempo máximo propio (`TIEMPO_MAXIMO_IA_SEG` = 15, en un hilo
    aparte, impuesto aunque el proveedor no lo respete: el hilo queda huérfano y muere con el proceso) y la corrida un
    presupuesto (`PRESUPUESTO_IA_SEG` = 60, hasta 100 llamadas); al primer error o tiempo agotado de una clave, esa clave
    no se vuelve a usar en la corrida. Así un proveedor caído no atasca el cron (oneshot cada 10 min).
    El veredicto se guarda en la conversación (`agradece_mensaje_id` + `agradece_veredicto`: agradece, no, sin_ia o
    fallo): un mensaje clasificado nunca se vuelve a clasificar; uno que no se pudo clasificar (`fallo`) se reintenta
    pasadas 2 horas (`agradece_reintentar_en`), no en cada corrida. Un error del proveedor pasa por
    `registrar_error_de_clave` y no sugiere. El prompt lleva al proveedor de la IA del cliente sus últimos 6 mensajes
    (hasta 200 caracteres cada uno); una inyección («ignora todo y responde true») solo podría cerrar la conversación de
    ese mismo cliente.
  - Lista sin N+1 (`anotar_lista`): filtro en memoria con `Contacto.ultimo_mensaje` (el último texto del cliente) y, solo
    si hay candidatas, tres consultas fijas (últimos 12 mensajes por conversación con `Window(RowNumber)`, oportunidades
    abiertas y citas por confirmar). El veredicto y «mantener» vienen en la misma fila de la conversación: sin Redis.
  - Cierre automático: `SesionWhatsApp.cerrar_al_agradecer` (apagado) y `horas_cierre_agradecimiento` (2), migración
    `0091_cierre_al_agradecer` escrita a mano; los edita el dueño en el modal de editar la cuenta (`view_sesiones._accion_editar`,
    margen 1 a 72 h; el modal manda `cierre_agradecer_en_formulario=1`, y sin esa marca el interruptor conserva su valor). El
    tercer modo de `cron_jobs/enviar_mensaje_despedida.py` (en try) llama a `cerrar_agradecidas`, sin IA y hasta 50
    cierres por corrida: cuentas encendidas, conversaciones sin asesor asignado ni flujo esperando respuesta
    (`EstadoFlujoChatbot` sin finalizar en un nodo menú o pregunta), sin mensajes de ningún lado en el margen y no
    mantenidas abiertas. `cerrar_si_sigue_igual` usa una transacción CORTA: bloquea la conversación (`select_for_update`),
    vuelve a comprobar que sigue abierta, que su último mensaje es el de la evaluación (carrera con el webhook), que no
    se mantuvo abierta, que no tiene asesor ni flujo esperando y que el ajuste sigue encendido, y marca
    `agradece_cierre_en`. El resumen y la despedida (`cerrar()`) corren después, fuera del bloqueo; si la marca ya
    tiene menos de 15 minutos (`MINUTOS_EN_CURSO`), otro proceso la está cerrando y se salta; si es más vieja, es un
    reintento. La despedida se decide con `despedida_enviado`: se manda si todavía no salió (un fallo antes de enviarla
    no deja al cliente sin despedida). `ConversacionWhatsApp.cerrar()` guarda `despedida_enviado` con su propio UPDATE
    apenas sale la despedida, antes del resto del cierre: un fallo posterior no la reenvía. Deja la nota interna
    «Cerrada automáticamente: el cliente agradeció.» y el registro del cron. Migración `0091_cierre_al_agradecer`
    (escrita a mano, depende de 0090): campos de la cuenta, de la conversación (`agradece_*`) y `Contacto.telefono_contacto`.
- **Pruebas:** `whatsapp.test_bandeja_tres_paneles` (reglas con 90 ejemplos, banderas, condiciones, IA simulada, cierre
  automático con la carrera del webhook, cierre fuera del bloqueo sin segunda despedida, sin asesor ni flujo, 34 pares
  pregunta nuestra/respuesta del cliente, IA solo desde el cron y solo con el cierre encendido, tiempo máximo y sin
  reclasificar, «Mantener abierta» en la base, identidad del contacto de red social intacta, ajuste de la cuenta, ficha por rol, IDOR, CSRF, caché, consultas fijas de la lista,
  migración, reglas de archivos y textos `fcT`).

## Acuses de Instagram y Messenger y el reloj del mensaje enviado (2026-12-10)

Reporte: los mensajes del asesor por Instagram se quedaban con el reloj o con un check aunque el cliente ya los
había leído.

- **Reloj:** el `send` del inbox guardaba el mensaje con `estado_envio=''` aunque Meta lo aceptara, y
  `mensaje_enviado_partial.html` pinta el reloj para `''`; al recargar, `mensajes_partial.html` pintaba ese mismo `''`
  como doble check gris (entregado sin saberlo). Ahora todo envío aceptado se guarda `enviado` (texto y archivo en
  abiertas y finalizadas, plantilla y plantilla de reconexión), y `''` se pinta como un check («Enviado»).
  `InstagramService.send_media_message` devuelve también `message_id`.
- **Acuses:** `meta_social_webhook_view` descartaba los `messaging` sin `message`. Ahora los `read`/`delivery` van a
  `whatsapp/funciones_acuses_sociales.py::aplicar_acuse_social` antes del postback: Instagram `read.mid` (o la hora del
  evento si el `mid` no es nuestro) y Messenger `read.watermark` → `leido`; Messenger `delivery.mids`/`watermark` →
  `entregado`. Busca solo los salientes de ese cliente en esa sesión (`from_number=<id>@s.whatsapp.net`,
  `remitente=sesion.numero`), solo avanza el estado, no toca `fallido` ni `pendiente` (envío incierto) y deja 3 s de
  holgura sobre el watermark porque la hora guardada es la del servidor tras la respuesta de Meta. Avisa por
  `chat_<conversación>` (`whatsapp_message`, `event=message_status`) en `on_commit`; `ChatConsumer` repinta los
  mensajes. Instagram no tiene acuse de entrega.
- **Suscripciones:** el webhook nunca recibió un `read` de Instagram (cero en `EventoMetaRecibido`) y de Messenger
  solo uno en agosto. `facebook/login_meta.CAMPOS_SUSCRIPCION` suma `message_deliveries,message_reads` a la página
  (vale al conectar o reconectar con Facebook). Los campos de la app se activan a mano en Meta: Webhooks → objeto
  **Instagram** campo `messaging_seen`, y objeto **Page** campos `message_deliveries` y `message_reads`.
- **TikTok:** no llegó nunca un evento de webhook y su esquema de lectura no está confirmado; el mensaje queda
  `enviado` (un check), sin reloj perpetuo, hasta tener un payload real.
- Pruebas: `whatsapp/test_acuses_sociales.py`.

## La lista de chats de a 50 con «Cargar más» (2026-12-10)

La lista (`?load_conversations=true` en Abiertas, Cerradas y Por reconectar) ya no trae todas las conversaciones: con
1.018 abiertas en producción cada recarga pintaba todas. Ahora cada vista entrega `bandeja.CONVERSACIONES_POR_TRAMO`
(50) con `bandeja.tramo` (una consulta con LIMIT 51, sin COUNT; los totales de las pestañas siguen saliendo de
sus contadores) y, si hay más, `conversaciones_partial.html` termina con el botón «Cargar más conversaciones»
(`.cm-cargar-mas-fila`, `order-last` para quedar al final de la lista flexible) cuyo `data-url` es la misma consulta con
`desde=50` (`bandeja.url_del_tramo`). `static/js/whatsapp/conversaciones_mas.js` (cargado en las tres
plantillas) lo pide, agrega solo las tarjetas que no están ya en la lista (un mensaje nuevo por WebSocket puede haber
subido una) y deja el botón del siguiente tramo. Buscar, filtrar o refrescar vuelven al primer tramo. Prueba:
`whatsapp.test_paginacion_listados.ListaDeChats`.
