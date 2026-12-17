# Mapa de funcionalidades de fastchat

Inventario completo a nivel de feature: qué hace cada módulo, caso de uso y punto de
entrada. Generado 2026-07-14 desde los `urls.py`, vistas y templates reales.
Objetivo del producto: plataforma de mensajería multicanal + IA que reemplace
GoHighLevel y ManyChat.

Rutas de montaje: `whatsapp/` → `/whatsapp/`, `crm/` → `/crm/`, `agenda/` → `/agenda/`,
`voz/` → `/voz/`, `autenticacion/` → `/autenticacion/`, `seguridad/` → `/seguridad/`,
`area_geografica/` → `/area-geografica/`, `instagram/` → `/instagram/`,
`facebook/` → `/facebook/`, `tiktok/` → `/tiktok/`, `public/` → `/`.
`meta/` y `core/` son librerías sin URLs propias.

---

## Novedades (diciembre 2026)

Lo que entró del 1 al 10 de diciembre. Cada punto lleva al documento con el detalle; la pantalla Documentación
(`/seguridad/documentacion/`) muestra esta sección en su inicio y el historial de git completo en «Historial de cambios».

- **Generar con IA** (`/publicaciones/generar-con-ia/`, módulo propio separado del Planificador): editor del arte
  estilo Canva (barra contextual, clic derecho, guías, zoom y capas), editor libre con color por elemento, «Pedir a la
  IA» sobre un elemento, Sin fondo, **Carrusel** y **Reel** de punta a punta, **Pauta (opcional)** con el anuncio
  siempre creado en pausa y «Activar» en el Planificador, «**Ampliar**» las vistas previas (arte, redes, carrusel y
  reel), **borradores** automáticos y **Mis posts** con filtros por estado, miniatura, duplicar y costo de IA. Los
  **costos de IA solo los ve el superusuario** (se siguen guardando para la traza). Detalle en
  [planificador_contenido.md](planificador_contenido.md) y [magnific.md](magnific.md).
- **Uso y costos** (`/crm/centro-ia/uso/`): **costo real** por llamada (texto por tokens, imagen por imagen, video por
  segundo), **rango de fechas** (Hoy, Ayer, 7 y 30 días, mes y rango propio; un día va por hora), **Hoy en vivo** que
  se refresca cada 15 s, desgloses **por uso**, modelo, clave y usuario, y las **trazas** de cada llamada. Detalle en
  [centro_ia_uso_alertas.md](centro_ia_uso_alertas.md).
- **Respuestas automáticas por publicación** (`/respuestas-automaticas/?red=&pub=`): desde el menú de una publicación
  se abren sus reglas con la publicación firmada en la URL, reglas propias y generales («¿Cuál gana?»), formulario por
  pasos y palabras clave que coinciden enteras. Detalle en [instagram_comentarios.md](instagram_comentarios.md).
- **Acuses de lectura de Instagram y Messenger** en el chat: entregado y leído con los avisos de Meta, sin reloj en lo
  que ya se envió. Detalle en [conversaciones.md](conversaciones.md).
- **Árbol de URLs y Árbol de grupos** (`/seguridad/arbol-de-url/`, `/seguridad/arbol-de-grupos-url/`): filtros por
  perfil, rol, aplicación y texto, y «Mover a…» un módulo de sección otra vez. Detalle en [perfiles.md](perfiles.md) §22.
- **Tarifas Meta automáticas** (`/whatsapp/tarifas/`): «Actualizar desde Meta» y el cron diario
  `actualizar_tarifas_meta.py` (06:10); los envíos sin tarifa ya no salen como $0. Detalle en
  [plantillas_meta.md](plantillas_meta.md) y [cron_jobs/README.md](../../cron_jobs/README.md).
- **Conexiones de la plataforma: trámites de Meta** (`/seguridad/conexiones/`): el resultado de «Comprobar» reemplaza
  la marca a mano y App Review lista todos los permisos. Detalle en [conexiones_plataforma.md](conexiones_plataforma.md).
- **Menú y acceso solo desde las tablas** (portado de Softar): `Modulo`, `ModuloGrupo` y `GroupModulo` deciden qué se ve y
  quién entra. Detalle en [perfiles.md](perfiles.md).
- **Planificador y calendario**: reintento de la confirmación de la red al minuto, a los 2 y a los 5; el día cargado
  muestra 3 piezas en el mes y 6 en la semana con «+N más»; «Sugerir con IA» abre Generar con IA con el día elegido.
- **Documentación** (`/seguridad/documentacion/`): se arma con estos documentos (índice, buscador y fecha de cada uno)
  y suma la pestaña «Tareas programadas (cron)» para el superusuario.

---

## whatsapp/ — motor central de mensajería multicanal

### Guía de redes (`/whatsapp/centro/` y `/whatsapp/centro/<red>/`, `view_centro.py`)
- Una sola pantalla con una pestaña por guía (WhatsApp, Instagram, Facebook, TikTok, YouTube, LinkedIn y CRM e IA), en el menú como Documentación › Guía de redes. Desde el 2026-12-09 («Conexión y guía únicas») cada pestaña vive en `/whatsapp/centro/<red>/` (y `/whatsapp/centro/crm/`) y el módulo único `/whatsapp/centro/` da el permiso de todas por prefijo; las URLs viejas `/<red>/centro/` y `/crm/centro/` redirigen (`whatsapp/rutas_viejas.py`). Reglas del menú en `.ai/docs/perfiles.md` §8; plantilla `whatsapp/centro/centro.html`, estilos `static/css/whatsapp/centro.css`, cambio de URL al cambiar de pestaña en `static/js/whatsapp/centro.js`.
- Cada guía: cards de cada módulo con qué hace, cuándo usarlo, nivel (esencial/recomendado/avanzado) y orden por fases (conexión → automatización → audiencia/marketing → operación → medición). Contenido estático en `GUIAS_CANAL`; wrappers en `instagram/`, `facebook/`, `tiktok/`, `youtube/`, `linkedin/` y `crm/view_centro.py` (Centro CRM e IA: contexto de negocio → IA → flujos → proceso comercial).
- Guía transversal de conexión de redes con URLs internas y requisitos externos por canal: `docs/guia_definitiva_conexion_redes.md`.

### Sesiones / canales (`/whatsapp/sesiones/`, `view_sesiones.py`)
- Tablero de conexiones en cards con estado, badge de conversaciones abiertas y refresco AJAX por card. Canales activables desde configuración: WhatsApp QR (Baileys), WhatsApp API (Meta), Instagram, Messenger, TikTok.
- Botón **Conectar una red** (2026-11-27): el modal empieza en el paso "Conectar una red", con una tarjeta por red de la lista única `seguridad/redes.py` (WhatsApp API oficial, WhatsApp QR (Baileys), Facebook, Instagram, TikTok, LinkedIn y YouTube, siempre en ese orden). Cada tarjeta muestra el ícono con el color de la red, un resumen y sus capacidades (Conversaciones, Publicaciones, Reels, Historias, Videos) con visto si MensajerIA ya lo hace o reloj si viene. Solo es botón si la red está activa en Configuración del sitio y el usuario puede abrir la pantalla donde se conecta (`view_sesiones._redes_para_conectar`, regla de `secure_module` sobre `modulos_permitidos_id`); si no, sale sin botón y con el motivo. LinkedIn y YouTube salen habilitadas desde 2026-11-27 aunque falten las credenciales (el administrador ve "Falta configurar"). El botón abre el panel que ya existía (Meta, QR, Instagram, Facebook o TikTok) y "Elegir otra red" vuelve al paso; "Volver" dentro de un panel también regresa a las tarjetas si se llegó desde ellas, y "Reconectar" de una tarjeta QR abre directo su panel. Plantilla `whatsapp/sesiones/_elegir_red.html`, CSS `static/css/whatsapp/conectar_red.css`, lógica de pasos en `static/stylenew/sesiones.js` y matriz en `.ai/docs/redes_capacidades.md`.
- Conexión Baileys por QR (start/status/verificar/disconnect/reconnect contra el servicio Node).
- Conexión Meta Cloud API: OAuth Embedded Signup (`meta_oauth_view.py`; al terminar, si quien conecta no administra la plataforma, marca la conexión para la pestaña Estado de Meta con `seguridad.estado_meta.marcar_conexion`) o alta manual con validación dry-run (`meta_manual_view.py`); registro/verificación OTP del número; revalidar credenciales; plantilla de prueba.
- Edición de sesión: `modo_bot` (ninguno/tradicional/ia/hibrido), idioma, zona horaria, `min_sesion`, mensajes de bienvenida/despedida/handoff/reconexión, agente IA, departamentos.
- Activar/pausar servicio sin desconectar; eliminación individual/bulk/huérfanas.
- Usuarios de la sesión con roles asesor/supervisor (`PerfilSesionWhatsApp`) + modal de carga de asesores (conversaciones abiertas, 24h, disponibilidad) + logs de notificaciones de asignación. El modal de participantes (`_modal_usuarios.html`) arma el buscador, la selección y cada fila nueva con nodos de jQuery y `.text()`, porque nombre, documento, correo y teléfono los escribe cada usuario.
- Resumen de salud de la conexión (checklist con % de completitud), historial de cambios, modal post-conexión con pasos críticos Meta.
- Configuración de anuncios (Marketing API, `services_ads.py`) para atribución CTWA. Desde 2026-12-02 guardar una cuenta publicitaria nueva (o con otro token) exige que `probar_conexion` la lea con el token de esa cuenta; si no, no se guarda (`CUENTA_PUBLICITARIA_NO_VALIDA`; si Meta no respondió, `CUENTA_PUBLICITARIA_SIN_RESPUESTA`, "intenta de nuevo"): así no se copia el `act_` de otro cliente para ver su pauta en Resultados de pauta. En el modal, "Probar" y "Traer campañas" guardan primero y, si el guardado falla, muestran ese error y no prueban con la configuración vieja. El modal (`_modal_ads_config.html`) pasa por `.text()` (`textoHtml`) lo que llega de Meta o del servidor: nombre de la cuenta, moneda, gasto, mensajes y la tabla de campañas. Desde 2026-12-01 `MetaAdsService.insights()` (base de "Resultados de pauta", diseño en `staging_diseno/propuestas/reportes_y_pauta.md`) pide además `reach`, `frequency`, `action_values`, `cost_per_action_type` y `account_currency`; acepta `time_increment` (una fila por anuncio y día); recorre páginas con el cursor `after` (500 filas por página, hasta `MAX_PAGINAS`) y lee las cabeceras de uso de Meta (`leer_uso`: `X-FB-Ads-Insights-Throttle` con `app_id_util_pct` y `acc_id_util_pct`, que es la documentada para /insights, más `X-Business-Use-Case-Usage`, `X-App-Usage` y `X-Ad-Account-Usage`): con `TOPE_USO` % o un error por límite (`es_limite_de_meta`: 4, 17, 32, 613, 80000 a 80006, 80008, 80009 y 80014) deja de pedir y devuelve lo traído con `parcial`. Atribución: desde el 10-jun-2025 Meta ya devuelve la atribución de Ads Manager e ignora `use_unified_attribution_setting` y `action_report_time`; el parámetro se manda por compatibilidad y no se promete que las cifras igualen las de Ads Manager. Los errores salen con un texto fijo (`motivo_de_error`: límite, sin permiso, conexión vencida, sin respuesta, rechazo y, con el código 100 y subcódigo 1487534, "prueba con un rango de fechas más corto", que no cuenta como freno); la respuesta no lleva el mensaje crudo de Meta ni la respuesta completa (`_get` ya no devuelve `raw`). `valor_accion` lee una acción (chats `ACCION_CHATS`, compras `ACCIONES_COMPRA` por orden de preferencia, sin sumar duplicados; None si Meta no la informó o vino vacía). Pruebas: `whatsapp/test_insights_anuncios.py`.
- Cuentas publicitarias (`/whatsapp/campanas/cuentas-publicitarias/`, 2026-12-02, para la revisión de `ads_read`): botón "Conectar cuenta publicitaria" (Conectar con Facebook `desde=pauta`, Config ID de anuncios) que guarda la `act_` y su token cifrado en la `ConfigMeta` de una cuenta de WhatsApp API del dueño; lista de las conectadas con nombre, estado, gasto, impresiones, clics, chats y campañas de 30 días leídos en vivo (`MetaAdsService.probar_conexion` e `insights` por campaña, 15 minutos en `estado_compartido`, sin token), "Actualizar" y "Desconectar" (borra `ad_account_id` y `ads_access_token`). Todo filtra por `SesionWhatsApp.usuario`; los asesores reciben 403. "Resultados de pauta" lleva aquí para conectar. Con selector Español / English. Lógica en `whatsapp/cuentas_publicitarias.py`, vista `whatsapp/view_cuentas_publicitarias.py`, pruebas `whatsapp/test_cuentas_publicitarias.py`; diseño en `staging_diseno/propuestas/conectar_cuenta_publicitaria.md`.
- Pauta con IA, lote P2a Monitor (`/whatsapp/campanas/pauta-ia/`; Administrador `/seguridad/pauta-ia/`): alertas y oportunidades de la pauta de Meta calculadas con reglas fijas al final del colector `--pauta` (costo por chat sube, gasta sin chats, cansancio, mejor creativo, datos incompletos; tabla `HallazgoPauta`), con su evidencia, "Lo haré" y "Descartar" (nada cambia en Meta) y "Leer con IA" (Lucía, analista; hasta 3 lecturas por cuenta publicitaria al día; un texto que cita un número fuera de la evidencia se descarta). Detalle en `.ai/docs/metricas_diarias.md` § Pauta con IA.
- Respuestas rápidas y menús rápidos por sesión (envío interactivo: botones/list en Meta, numerado en Baileys).
- Diagnóstico Meta (`meta_diagnostico_view.py`): webhook, suscripción WABA, salud del número, trazas; foto de perfil. Los checks de salud soportan `fix_url`/`fix_url_label` (botón "ir a configurar"); el check de firma HMAC linkea a Conexiones de la plataforma › Meta › Credenciales y menciona `manage.py reprocesar_eventos_meta` para recuperar eventos rechazados. "Configurar webhook en Meta" reescribe el webhook de la app de la plataforma: solo superusuario y con la URL de `settings.URL_GENERAL`, no del Host (`docs/SEGURIDAD.md` §2.19).
- Webhook-log por sesión (`meta_webhook_log_view.py`): paginado server-side (100 por página, `?page=N` conserva fecha y filtros); el polling "en vivo" solo corre en la página 1.
- Selector global de sesión activa (`/whatsapp/sesion-activa/`).

### Contactos (`/whatsapp/contacto/`, `view_contacto.py`)
- Listado con filtros, detección de duplicados entre sesiones, export Excel.
- CRUD + importación masiva xlsx/csv con etiquetas autocreadas y reporte por fila.
- Toda acción por id busca en los contactos que el usuario ve (`permisos_sesion.contactos_visibles`, con el filtro del canal). Son editar, borrar, ver y mensajes programados, también desde Instagram y TikTok. Un id de otro cliente responde igual que uno inexistente.
- Campos personalizados (`CampoPersonalizadoContacto`/`ValorCampoContacto`) y etiquetas M2M.
- Opt-out automático (`opt_out.py`): keywords BAJA/STOP y ALTA en entrantes; errores Meta 131050→opt_out, 131030→número inválido; los crons masivos excluyen estos contactos.
- Sincronización de agenda Baileys (`sync_contacts.py`).

### Mensajes programados (por contacto)
- Programar texto+adjunto a fecha/hora (solo Baileys), enviar ahora, eliminar. Despacho por `cron_jobs/enviar_mensajes_programados.py` con claim atómico anti-doble-envío y tope de `intentos`.

### Conversaciones — inbox activo (`/conversaciones/<red>/abiertas/`, `view_conversaciones.py`)
- Bandeja por sesión con filtros (criterio, clasificación Lead→Cliente, sin responder, mías), badge no leídas, vista supervisor vs asesor (`permisos_sesion.py`).
- Hilo con estado IA, asignación, ventana Meta 24h, atribución CTWA, estadísticas.
- Envío de texto/multimedia con bloqueo por ventana 24h (pide plantilla); mensajes fallidos reenviables; responder como humano pausa el bot.
- Transcripción Whisper de notas de voz; editar/eliminar mensaje (solo Baileys); enviar plantilla Meta APPROVED desde el chat.
- Tomar conversación (asignación atómica + presentación automática), asignar/desasignar con handoff y notificación, round-robin vía API.
- Estados de atención (abierta/pendiente/resuelta), snooze, reabrir, toggle IA, bloquear cierre automático, reiniciar flujo, cerrar con/sin despedida.
- Respuesta a recordatorio de turno: "confirmar"/"cancelar" se resuelven sin LLM (`agenda/respuestas_recordatorio.py`).
- Ficha de cliente CRM desde el chat (alta manual precargada con variables del flujo), historial del contacto, cambiar clasificación/nombre.
- Feedback a mensajes del bot → crea `FaqAgente` aprobada + vectorstore.
- Asignar a pipeline Kanban; respuestas rápidas globales con `/atajo`; presencia "escribiendo" y anticolisión de agentes por WebSocket.

### Conversaciones finalizadas (`/whatsapp/conversaciones-finalizadas/`)
- Bandeja de cerradas con filtros por fechas/sentimiento/clasificación, hilo solo lectura, resumen IA, reactivación dentro de ventana o plantilla de reconexión.

### Pendientes de reconexión (`/whatsapp/conversaciones-pendiente-reconexion/`)
- Bandeja de reenganche con plantilla de reconexión o descarte; automatizado por `cron_jobs/enviar_mensaje_reconexion.py`.

### Campañas masivas (`/whatsapp/campanas/`, `view_campanas.py`)
- Campañas texto/plantilla/media con segmentación por etiquetas incluir/excluir, throttle por minuto, multi-canal (whatsapp/instagram/messenger); estados borrador→programada→enviando→completada/pausada/cancelada/error. Al crearla, la plantilla tiene que ser de una sesión del usuario y las etiquetas, del equipo (`etiquetas_del_equipo`): un id de otro cliente responde igual que uno inexistente.
- Generación de campaña con IA; detalle por envío; stats por API. Despacho por `cron_jobs/ejecutar_campanas.py` con tope diario por tier Meta.
- **Reporte de leads por campaña** (`?action=reporte` → `whatsapp/campanas/reporte.html`, helpers en `whatsapp/funciones_campanas_reporte.py`): una tarjeta por campaña con conversaciones generadas, leads/clientes por clasificación, atendidos vs. sin asesor, etiquetas del contacto y desglose por etapa de pipeline. Dos pestañas:
  - *Campañas del sistema*: como `ConversacionWhatsApp.campana_origen` no lo escribe nadie, la atribución se resuelve por `EnvioCampana.contacto` → conversaciones del contacto desde `fecha_inicio_real`/`programada_para` en adelante.
  - *Campañas en redes*: agrupa por `ConversacionWhatsApp.campaign_id` (referral CTWA/CTIG) y saca los nombres de `AnuncioMetaCache`.
- `?action=reporte_detalle&origen=sistema|meta` devuelve el JSON con los leads de una campaña (contacto, clasificación, asesor, atendida, etiquetas, pipeline/etapa). El modal arma cada fila con nodos de jQuery y `.text()`, nunca concatenando HTML: el nombre del contacto viene del perfil de WhatsApp del cliente (`push_name`) y los de etiquetas y etapas los escribe el equipo. El color de cada etiqueta solo se aplica si es `#RRGGBB` (`colorEtiqueta`).
- POST `action=sync_campanas_meta` trae las campañas de la cuenta publicitaria con `MetaAdsService.listar_campanas()` (`whatsapp/services_ads.py`) y cachea sus nombres en `AnuncioMetaCache` para dejar de mostrar IDs crudos.

### Plantillas Meta (`/whatsapp/plantillas/`)
- CRUD con categorías UTILITY/MARKETING/AUTHENTICATION, variables `{{n}}`, botones; someter a aprobación Meta, sincronizar estados; generación/edición con IA (preview 2 pasos).

### Tarifas Meta (`/whatsapp/tarifas/`)
- CRUD de tarifas por país/categoría con vigencias + simulador de costos de envíos masivos.
- «Actualizar desde Meta» (superusuario) y cron diario `cron_jobs/actualizar_tarifas_meta.py`: bajan la tarjeta oficial de Meta y cargan las tarifas nuevas con su vigencia (`whatsapp/tarifas_descarga.py`).

### Etiquetas (`/whatsapp/etiquetas/`)
- CRUD (nombre/color) por usuario, asignación individual y masiva vía API. Base de la segmentación de campañas.
- El color solo admite `#RRGGBB`: lo validan `core.validadores.es_color_hex` (con `fullmatch`) al crear y editar en `view_etiquetas.py` y al crear desde Campañas (`add_etiqueta` en `view_campanas.py`). Los nombres son texto libre y se pintan escapados. La API (`etiquetas_aplicar`) no crea etiquetas: solo aplica o quita ids existentes. En la pantalla, asignar o quitar una etiqueta exige que el contacto sea del usuario (`contactos_visibles`) y la etiqueta de su equipo (`etiquetas_del_equipo`).

### Segmentos guardados (`/whatsapp/segmentos/`, `view_segmentos.py`)
- Filtros reutilizables de contactos (`SegmentoContacto`, condiciones JSON evaluadas en `funciones_segmentos.py`): etiquetas incluir (cualquiera/todas) y excluir, canal de origen, campos personalizados (igual/contiene/vacío/con valor, vía subquery Exists), actividad reciente (con/sin mensajes en N días). Siempre excluyen opt-out e inválidos.
- Builder visual con vista previa de audiencia (conteo + muestra). Usables como audiencia de campañas (`Campana.segmento`, se recalcula al materializar envíos) y para inscripción masiva en secuencias.
- Cada usuario ve y usa solo los segmentos de su equipo (`permisos_sesion.segmentos_del_equipo`). La vista previa, los conteos y la inscripción masiva recorren solo sus contactos (`contactos_visibles`).

### Enlaces de captación / growth links (`/whatsapp/enlaces/`, `view_growth.py`)
- `EnlaceCrecimiento`: link `wa.me` con texto prellenado + marcador `(ref: codigo)` y QR (api.qrserver.com). Al llegar el mensaje con el marcador (`funciones_growth.py`, hook en `procesar_mensaje.py`): registra el uso (una vez por contacto, `UsoEnlaceCrecimiento`), aplica etiqueta (que puede disparar secuencia), inscribe en secuencia directa y/o responde mensaje fijo cortando el pipeline. La etiqueta y la secuencia del enlace tienen que ser del equipo, y solo se editan los enlaces de las sesiones del usuario. Métrica de leads por enlace.

### Secuencias drip (`/whatsapp/secuencias/`, `view_secuencias.py`)
- Series de mensajes con esperas en horas entre pasos (estilo ManyChat): CRUD de secuencia + editor de pasos, etiqueta disparadora (inscripción automática vía signal m2m al asignar la etiqueta por cualquier camino), inscripción manual con buscador de contactos (solo los del usuario: `contactos_visibles`), listado de inscripciones con cancelación. Secuencias, inscripciones y etiqueta disparadora solo del equipo (`secuencias_del_equipo`, `etiquetas_del_equipo`).
- "Salir al responder": cualquier mensaje entrante del contacto cancela sus inscripciones activas (hook en `procesar_mensaje.py`).
- Despacho por `cron_jobs/ejecutar_secuencias.py` con claim atómico, tope de intentos, respeto de opt-out y backoff de ventana Meta 24h.

### Pipeline / Kanban de ventas (`/crm/pipeline/`, alias legado `/whatsapp/pipeline/`, `view_pipeline.py`)
- Tableros con etapas (color `#RRGGBB` validado con `es_color_hex` al crear y editar, orden, probabilidad, ganado/perdido), cards ligadas a conversaciones **de cualquier canal** con valor y moneda, drag&drop con historial, comentarios; mover a "ganado" dispara Purchase a Meta CAPI (solo al píxel de la sesión o de su dueño; sin él no se reporta y queda un aviso en el log, `docs/SEGURIDAD.md` §2.20); generación de pipeline con IA.
- Diseño (2026-12-06, mismo patrón que Publicaciones y Contactos, `publicaciones.css` + `pipeline.css?v3.1`): barra en tarjeta con el proceso (select), cifras en mono (abiertas y valor en juego de las etapas que no son ganado ni perdido, `resumen_pipeline` en la vista; la moneda solo si todas coinciden), menú «Procesos» (editar, nuevo, generar con IA, eliminar), ayuda y un único botón verde «Añadir oportunidad» que abre la búsqueda de la primera columna; píldoras de red (`data-pipe-red`, `active` + `aria-pressed`) y buscador. Columnas blancas con acento fino del color de la etapa (`data-color` → `--col-color` desde `pipeline_oportunidad.js?v1.3`, sin `style=""`), nombre, cantidad y monto en mono; tarjetas con contacto, monto, red, semáforo y asesor; «Añadir aquí» en cada columna; estados vacíos por columna, por proceso sin oportunidades y sin procesos. En celular las columnas se deslizan dentro de `#kanbanWrap` (con atajos por etapa) y los controles miden 44 px. Pruebas: `seguridad/test_menu_contactos_ventas.py` y `whatsapp/test_notas_actividades.py`.
- Tablero por tramos (2026-12-10, `whatsapp/funciones_pipeline.py`): cada columna trae sus primeras 20 tarjetas (`POR_COLUMNA`, una consulta con LIMIT 21 por etapa con `select_related` y el semáforo anotado) y la insignia muestra el total de la etapa; las cuentas, los montos por etapa y las cifras de la barra salen de **una** consulta agrupada (`totales_por_etapa`). «Cargar más» (`data-pipe-mas`, `.pipe-mas` con `data-desde` y «Mostrando N de M») pide `?action=cards_etapa&pipeline=&etapa=&desde=` y recibe `{result, html, siguiente, n}` (`_cards.html`). Las píldoras de red y el buscador filtran **en la base** (`red`, `q` sobre nombre, número y nota; `fp.filtros`): `?action=tablero` devuelve por columna `{etapa, n, valor, html}` (`_columna.html`) y las cifras (`_cifras.html`), la URL guarda los filtros (`history.replaceState`) y la carga inicial los respeta. El arrastre va por delegación en `#kanbanWrap` (`static/js/whatsapp/pipeline_tablero.js?v1.0`): la tarjeta movida entra arriba de la columna de destino, las insignias suman o restan uno (`data-total`, también los atajos de celular), el `desde` de la columna de origen baja uno para no saltear tarjetas y «Cargar más» descarta las que ya están en pantalla. Plantillas: `_card.html` (una tarjeta), `_cards.html`, `_columna.html`, `_cifras.html`. Prueba con 200 tarjetas: `whatsapp/test_pipeline_tablero.py`.
- Multicanal: cada card muestra el origen del lead con el icono de la red en su color y el nombre en texto (`.pipe-canal-<slug>` y `.pipe-icono-<slug>` en `pipeline.css`; desde el 2026-12-06 sin fondos de color) (`funciones_pipeline.CANAL_PIPELINE`, `Contacto.canal`, slug en `card.canal_slug`) y el deep-link "Ir" abre el inbox del canal (`/whatsapp|instagram|facebook|tiktok/conversaciones/?conv=`); finalizadas siempre en `/whatsapp/conversaciones-finalizadas/`.

### Horarios de atención (`/whatsapp/horarios/`)
- Franjas semanales + excepciones/feriados + mensaje fuera de horario + zona horaria; duplicar entre sesiones; sincronización del perfil de negocio con Meta (leer/actualizar); generación con IA.
- Quitar una franja o una excepción solo vale en las cuentas propias (`sesion_propia`), con borrado lógico y `log()` (auditoría del 17-dic-2026); volver a poner la misma fecha revive la excepción.

### Analytics (`/whatsapp/analytics/`)
- KPIs (conversaciones, leads/clientes, mensajes IA/humanos, consumo Meta facturable, tiempos de respuesta), gráficos por día/clasificación/canal/sentimiento, ranking de agentes, ROI CTWA por anuncio, forecast de pipeline, eventos CAPI.

### Supervisión (`/whatsapp/supervision/`)
- Embudo de prospectos, rendimiento por asesor, pronóstico de ventas y monitor en vivo (esperas >10 min, sin asignar).

### Trazas / debug IA (`/whatsapp/trazas/`)
- Trazado end-to-end del pipeline (webhook→LLM→envío) con filtros por etapa/nivel/sesión/API key, timeline por mensaje y resumen en vivo con tokens/costo. Modelo `TrazaMensajeIA`.
- Alcance (listado, `resumen_vivo` y `ver_timeline`): el superusuario ve todas; los demás, las trazas de las sesiones donde son dueños o supervisores (`permisos_sesion.sesiones_del_usuario` + `es_vista_completa`, incluidas las pausadas) y las del webservice de sus API keys. Un asesor no ve trazas: son diagnóstico del perfil administrativo. Lo resuelven `_sesiones_alcance` y `_filtro_alcance` en `view_trazas.py` (docs/SEGURIDAD.md, 2.17).

### Comentarios sociales (`view_comentarios.py`, expuesto vía `/comentarios/<red>/` de la bandeja única)
- Inbox de comentarios de publicaciones (`ComentarioSocial`, canales instagram/facebook/tiktok): responder público, ocultar/mostrar, convertir en DM (private reply) → entra al pipeline de conversaciones. Acciones habilitadas para Instagram y Facebook (sender por canal en `funciones_comentarios._service_por_canal`).
- Desde 2026-11-28 la lista es una bandeja dentro del grupo de Publicaciones (segmento "Comentarios", sección Contenido del menú) y cada fila, igual que cada tarjeta de Publicaciones, abre la ventana "Publicación y comentarios": la publicación a un lado y su hilo al otro, sin salir de la pantalla (`whatsapp/comentarios_publicacion.py`, lectura por `?action=hilo`). Detalle en `.ai/docs/instagram_comentarios.md` § Ventana "Publicación y comentarios".

### YouTube y LinkedIn (`/youtube/`, `/linkedin/`, apps `youtube/` y `linkedin/`)
- Conexión por OAuth con la app de la plataforma (`/<red>/sesiones/`, `/<red>/oauth/inicio/` y `/callback/`): un canal de YouTube o una página de LinkedIn por cuenta, tokens cifrados (`ConfigOAuthRed`), renovación y desconexión con revocación. Botón "Conectar" solo con credenciales en Conexiones de la plataforma.
- YouTube: videos y Shorts en `/publicaciones/youtube/` (Shorts = Reels), subir video con privacidad, "hecho para niños", contenido sintético y promoción pagada obligatorios (`/publicaciones/youtube/nueva/`), comentarios en vivo con respuesta (`/comentarios/youtube/`), guarda de cuota compartida.
- LinkedIn: publicaciones de la página (`/publicaciones/linkedin/`), publicar texto, imagen o video (`/publicaciones/linkedin/nueva/`), comentarios en vivo con respuesta (`/comentarios/linkedin/`). Sin mensajes privados (la API pública no los ofrece). Ver `.ai/docs/linkedin_youtube.md`.

### Reglas comentario→DM (`/respuestas-automaticas/?red=instagram`, `view_reglas_comentarios.py`)
- `ReglaComentario`: automatización por keywords (sin tildes/mayúsculas; vacío = todo comentario), opcionalmente limitada a una publicación. Al matchear (primera regla por orden gana, motor en `funciones_comentarios.procesar_reglas_comentario`, disparado al ingresar el comentario por webhook): respuesta pública automática, DM (private reply, ventana Meta 7 días) y/o etiqueta al contacto si existe. Contador de usos. Canal instagram hoy; tiktok cuando se apruebe su API.

### Monitoreo webhook por canal (`/whatsapp/monitoreo/`, `/instagram/monitoreo/`, `/facebook/monitoreo/`, `/tiktok/monitoreo/`, `view_monitoreo_social.py`)

Desde 2026-07-15 WhatsApp tiene su propio monitoreo (`whatsapp/view_monitoreo.py`): mismo monitor compartido, canal 'whatsapp' = eventos `EventoMetaRecibido` SIN prefijo de canal social. El kebab de la card de sesión WhatsApp (`sesiones/_card.html`) quedó segmentado en: Configuración / Diagnóstico y auditoría / Marketing y analytics / Acciones críticas.
- Auditoría por app de los webhooks sociales: lista `EventoMetaRecibido` filtrado por prefijo de canal en `tipo_evento` (`instagram:`/`messenger:`/`tiktok:`) con stats (total, 24h, firma inválida, con error), filtros por estado y modal de payload crudo. Los receivers marcan `procesado`/`error_procesamiento` (firma inválida, unknown_target, excepción). Equivalente por canal del webhook-log por sesión de WhatsApp Meta.

### Webhooks entrantes
- Baileys (`/whatsapp/webhook_handler/` + batch), heartbeat Node (`/whatsapp/heartbeat/`), trace receiver, Meta Cloud (`/whatsapp/meta_webhook/` con HMAC + handshake), Instagram DM, Messenger, TikTok (beta). Idempotencia en dos capas (candado cache + `mensaje_id_externo`). Log e inspección de hits crudos Meta por sesión.
- Todos convergen en `procesar_mensaje.py::process_incoming_message` (contacto→conversación→opt-out→recordatorios agenda→motor flujo/IA→WebSocket).

### Webhooks salientes
- `webhooks_salientes.py`: POST firmado HMAC a suscriptores por evento, backoff exponencial, registro de entregas, auto-desactivación tras 8 fallos.

### API REST v1 (`/whatsapp/api/v1/…`, X-API-Key, rate limit 120/min)
- Contactos (list/create/get), conversaciones (list/mensajes/asignar manual o round-robin/mover etapa/enviar), mensajes a número, etiquetas bulk, evento CAPI manual, stats de campaña.
- La clave es `NODE_SECRET_KEY` (de plataforma, sin dueño), comparada en tiempo constante. Excepción: `conversaciones/<id>/enviar/` (webhook de conversación del chat) usa `?token=` por conversación (HMAC con `SECRET_KEY`), que entrega la vista del chat (`action=webhook_conversacion`); archivos de hasta 20 MB con extensiones permitidas (`docs/SEGURIDAD.md` §2.18).

### WebSocket (Channels, `routing.py`/`consumers.py`)
- `ws/chat/<conv>/` (hilo en vivo, presencia, anticolisión de agentes), `ws/session/<id>/` (QR/estado), `ws/sessionroom/<id>/` (nuevos mensajes al inbox con preview para notificación del navegador).

---

## crm/ — chatbots, agentes IA y CRM

### Motor de flujos tradicional (`/crm/departamentos_chatbots/`, editor tipo n8n)
- Departamentos chatbot (color, saludo, keywords de enrutamiento, default, reset triggers) con duplicación.
- Editor visual de grafo: nodos con posición, conexiones etiquetadas, historial de movimientos, prueba de nodos HTTP/función inline, export JSON y payload Meta.
- 13 tipos de nodo: menu, respuesta, pregunta (validaciones none/regex/email/número/cédula EC/RUC EC/fecha/teléfono), http, funcion, condicional, set_variable, cta_url, ubicacion, handoff, agenda_turno, loop, fin. Variables `{{variables.x}}`/`{{response.body...}}`.
- Generación de flujo completo por IA (descripción libre o wizard conversacional) y explicación narrativa del flujo por IA (cacheada).
- Runtime `motor_flujo_chatbot.py` (`EstadoFlujoChatbot`: nodo actual, variables, reintentos, handoff); chat de prueba dry-run por sesión.
- Handoff a humano → `helpers_asignacion.py`: pool por sesión (`PerfilSesionWhatsApp`), filtro `DisponibilidadAgente`, balanceo por carga 24h, notificación interna+push+email con log por canal.

### Endpoints y credenciales API (`/crm/endpoints_api/`)
- `EndpointApiChatbot` (base URL, headers, timeout) y `CredencialApiChatbot` (bearer/basic/apikey/custom) reutilizables en nodos http y herramientas; fusión de duplicados; stub de captura local.

### Perfil de empresa (`/crm/perfil_empresa/`)
- `PerfilNegocioIA` (industria, actividad, público objetivo) + catálogos de productos y servicios + respuestas entrenadas con tono. Alimenta el contexto de todos los agentes.

### Catálogos (`/crm/industria/`, `/crm/actividad_economica/`)
- Industrias con etapas de venta configurables (embudo) y actividades económicas.

### Clientes (`/crm/cliente/`)
- Ficha de cliente con trazabilidad de origen por canal (chatbot/cotizador/agenda/manual) y contador de recurrencia.

### Agentes IA — entrenamiento (`/crm/entrenamiento/`, `view_mientrenamiento.py`)
- CRUD/duplicación de `AgentesIA`: prompt template, contexto estático, presets de personalidad (nombre bot, tono, estilo, temperatura), mensaje de bienvenida sin LLM.
- Humanización: burbujas, delays de lectura/escritura simulados, saludo por franja, detección de ánimo (`agents_ai/humanizacion.py`).
- Config avanzada RAG por agente: `k`/`fetch_k`, presupuestos de chars, turnos de historial, snippets, max output tokens, umbral de relevancia.
- Fuentes de entrenamiento (`DetalleAgentesAI`): enlace/API (con cache), archivo (Tika+OCR, ≤10MB) o texto; contexto estático ≤40k chars o FAISS; preview de prompt/contexto/procesamiento; reprocesar RAG; inspector de chunks.
- Memoria RAG por agente (aprende pares pregunta→respuesta entre conversaciones, FAISS propio, umbral de relevancia en lectura).
- Chat de prueba con media; suite de evaluación con juez LLM (score 0-10); simulación de prompt; optimización de defaults en lote.
- Wizard 3 pasos de creación rápida (`/crm/entrenamiento/wizard/`).

### API Keys IA
- `ApiKeyIA` por proveedor (Gemini/OpenAI/Claude/Ollama/DeepSeek/Huawei MaaS) con modelo, base_url, test individual/masivo, auto-desactivación por error, token de webservice regenerable.

### Herramientas / tools (function-calling)
- `HerramientaAgente`: tools HTTP (método, params tipados que el LLM completa, headers, plantilla Jinja de respuesta, timeout, protección SSRF) o función interna registrada; generación asistida por IA; plantillas; simulador; logs de invocación (`LogHerramientaAgente`).
- Funciones internas registradas (`funciones_chatbot.py`): cotizadores (aria, am, multiple), consulta cédula; suite de agenda (`funciones_agenda.py`): init, listar servicios/días/recursos/mis citas, disponibilidad, resumen, registrar turno (acepta `recordatorio_horas_antes` pedido por el cliente).

### FAQs curables
- `FaqAgente` con estados pendiente/aprobada/desactivada, prioridad, hits; top-N inyectadas al prompt; aprendizaje automático desde conversaciones; feedback de asesores con corrección.

### Auditor IA
- `AuditoriaAgenteIA`: LLM analiza config+métricas y propone mejoras de prompt/contexto con snapshot y rollback; aplicar FAQs sugeridas.

### Acciones IA one-shot (`agents_ai/ai_actions/`)
- Generar: agente (desde descripción o desde departamento con migración de nodos a tools), departamento/flujo, herramienta, campaña multicanal, horarios+excepciones, pipeline+etapas, plantillas Meta. Base común con modo JSON forzado y registro de consumo.

### Consumo, costos y alertas
- `ConsumoTokenIA` por llamada con origen (whatsapp/chat_crm/webservice/resumidor/sentimiento/auditor/plantilla/herramienta), costo USD por tabla de precios (`agents_ai/consumo.py`), y `AlertaConsumoIA` (umbral diario/mensual por key con notificación).

### Reglas de fin de conversación
- `ReglaFinConversacion` (frases o señal LLM `[FIN_CONVERSACION]`) + `AccionFinConversacion` (email/WhatsApp a supervisor/webhook/marcar) ejecutadas al cierre.

### WebService externo
- `POST /api/ia/consultar/` (Bearer webservice_token): sistemas externos consultan al agente con texto/imagen/audio/documento y `session_id` multi-turno.

---

## agents_ai/ — motor de IA (sin URLs propias; ver `agents_ai/README.md`)

- `AgenteConsultor`: pipeline por mensaje — clasificación regex (saludo/ack-smalltalk/consulta amplia), retrieval híbrido BM25+FAISS MMR con umbral de relevancia y 1 solo embedding compartido, FAQs, APIs en vivo, memoria RAG, prompt con prefijo estático (prompt caching), invocación con o sin tool-calling (temperatura reducida en tools), señal de fin, tokens por provider.
- Providers: gemini, openai, claude, ollama, deepseek, huawei (openai_compat) con clientes cacheados y timeouts/retries acotados.
- `AgenteResumidor` (resúmenes + sentimiento), `auditor_agente.py`, `humanizacion.py`, `tools_builder.py`, `consumo.py`, `MessageStore` (historial).
- `rag/`: extracción Tika+OCR, vectorstores FAISS, reproceso. `memoria/`: historial conversacional + memoria RAG por agente.
- Colecciones RAG independientes del agente (`/crm/rag/`): `RagColeccion`/`RagFuente` con FAISS propio, indexación, prueba de consulta y asignación a sesión.

---

## agenda/ — agendamiento de turnos

- Configuración (`/agenda/configuracion/`): grupos de agenda (moneda, zona horaria, horas de recordatorio, responsable notificado), recursos reservables (color/orden/usuario), servicios (duración/precio/recursos M2M), horarios laborales por recurso con slot, excepciones (bloquear día/rango o rango extra).
- Citas (`/agenda/citas/`): calendario de turnos con crear/reagendar (encadena `turno_anterior`)/cambiar estado (pending/confirmed/cancelled/rescheduled/fulfilled/no_show)/eliminar; control de solapamientos; snapshot de precio; cálculo de slots (`helpers.py`).
- Chatbot: nodo `agenda_turno` (reservar/cancelar/reagendar) en el flujo tradicional y suite `agenda_*` como tools del agente IA.
- Notificaciones de creación (correo + push + interna al responsable) y recordatorios automáticos por cron con anticipación por grupo o por turno, catch-up, claim atómico y tope de intentos.
- Respuestas al recordatorio: `respuestas_recordatorio.py` — "confirmar"/"cancelar" deterministas sin LLM, con notificación de cancelación al responsable.

---

## voz/ — llamadas con IA (base incipiente)

- Webhook Twilio (`/voz/twilio/webhook/`): TwiML con saludo + stream WS. Demo WebRTC (`/voz/demo/`) con selector de agente.
- Pipeline STT→LLM→TTS (`services.py`): faster-whisper, Gemini (prompt telefónico corto, sin RAG aún), Piper TTS. Modelos `LlamadaVoz`/`MensajeVoz` con latencias por turno. Sin UI de gestión (solo admin).

---

## instagram/, facebook/ y tiktok/ — capas de control por canal (sin modelos propios)

- Instagram: sesiones IG (autodetección con Access Token, verify token, prueba), conversaciones DM (inbox compartido con branding IG), comentarios, reglas comentario→DM, publicaciones en vivo con moderación y private reply.
- Facebook (2026-07-14): sesiones de página (`SesionWhatsApp(proveedor='messenger')` + `ConfigMessenger`, autodetección de páginas por token), conversaciones Messenger (inbox compartido con branding FB), comentarios del feed de la página (webhook `feed`), reglas comentario→DM y publicaciones en vivo (`/{page_id}/posts`). Ver `facebook/README.md`.
- TikTok: pre-registro de cuentas Business (beta), inbox y comentarios listos para cuando se apruebe la Business Messaging API; `TikTokService` ya enchufado al dispatcher de canales.
- Publicaciones en un solo lugar (2026-11-26): `/publicaciones/<todas|instagram|facebook>/<segmento>/` junta las publicaciones de todas las cuentas de Instagram y Facebook por fecha, en segmentos Publicaciones, Reels, Videos e Historias (próximamente), con filtros por red, cuenta y comentarios nuevos, y lleva desde cada una a sus comentarios, sus reglas y su pantalla por red; YouTube queda preparado como red próxima (Shorts a Reels, videos a Videos), sin integración (`whatsapp/view_publicaciones_unificadas.py`; ver `.ai/docs/instagram_comentarios.md`).

---

## seguridad/ — administración, RBAC y config global

- Configuración global (singleton `Configuracion`): branding, canales activos, token IA del sistema, Tika, cierre higiénico. Términos y condiciones.
- Credenciales de Meta (`CredencialMetaApp`) en Conexiones de la plataforma › Meta › Credenciales (`/seguridad/conexiones/?red=meta&sub=credenciales`), con autodetección y checklist de validación (`meta/autodetect.py`, `meta/validacion.py`); `/seguridad/credencial-meta/` solo redirige allí (2026-12-02).
- RBAC: roles (`Group`), URLs por rol (`GroupModulo`), árbol de módulos/sidebar, mantenimiento de URLs. Desde Mantenimiento de URLs (`/seguridad/modulo/urls/`) cada módulo se asigna a grupos del sidebar Y se habilita a roles directamente (acciones `roles_modulo`/`guardar_roles_modulo`, crea el `GroupModulo` del rol si no existe).
- Auditoría de acciones de usuario; multi-empresa (`Empresa`); backups de BD descargables (grilla semanal).
- Documentación (`/seguridad/documentacion/`, `seguridad/docs/documentacion.py`, lógica en
  `seguridad/funciones_documentacion.py`): se arma sola con `.ai/docs/*.md`, el `README.md` de cada app, `docs/*.md` y
  los `README.md`/`AGENTS.md`/`CLAUDE.md` de la raíz. Índice lateral por grupos (Funcionalidades, Módulos del código,
  Guías técnicas, Estudios y planes, Para desarrolladores) con filtro al escribir, buscador en todo el texto
  (`?pagina=buscar&q=`, sin tildes ni mayúsculas), cada documento con su índice «En esta página» (`?pagina=doc-<slug>`),
  inicio con la sección «Novedades» de este archivo y los últimos cambios de git (`?pagina=cambios`, 60 días). El
  Markdown se dibuja con `markdown-it-py` sin HTML crudo y pasa por `nh3`; los enlaces a otro `.md` se vuelven enlaces
  de la pantalla. Las guías escritas a mano (`?pagina=conectar-whatsapp-business`, `conectar-instagram-tiktok`,
  `sesiones-whatsapp`, `mensajeria-instantanea`, `webhooks`, `novedades`) siguen en «Guías paso a paso».
- Pestaña «Tareas programadas (cron)» (`?pagina=cron`, solo superusuario, `seguridad/funciones_tareas_programadas.py`):
  lee en vivo `crontab -l` (tope de 5 s; si no puede, las líneas documentadas en `cron_jobs/README.md` con aviso) y las
  unidades de systemd que corren un script de `cron_jobs/`; muestra el horario en palabras («cada minuto», «cada día a
  las 06:10»), el script y sus argumentos, la descripción de la tabla del README, el bloqueo `flock`, el log y los
  últimos avisos de cada script en `/var/log/fastchat_crons.log` (últimos 2 MB, filtrados por el nombre del script, su
  `PROCESO` y los módulos que solo él importa; las trazas sin fecha llevan la de la línea fechada anterior como «cerca
  del»). Pestañas: Programadas, Por systemd, Sin programar, Sin su script y Otras del servidor. Lo que parece un secreto
  en un comando o en el log sale como `••••••`. Caché de 60 s y «Actualizar ahora» (`&refrescar=1`).
- Mailing masivo (listas + tareas de envío + plantillas); push broadcast (Web Push); notificaciones internas (`/notificaciones/`).
- Suplantar sesión de usuario (soporte); inicio `/panel/` según el perfil activo (cliente: tres etapas Planificación, Publicación y Seguimiento con lo pendiente de cada una, más el estado de los canales del equipo; administrativo: estado de servicios y resumen de la plataforma); menú por tipo (Mensajes, Contenido con Reels, Videos e Historias, Contactos y ventas, Campañas, Conexiones, Asistente IA y Ajustes) y, solo en el perfil administrativo, el rótulo "Administración" y Plataforma; ver `.ai/docs/perfiles.md`; `/api/enviar-mensaje/` deshabilitada: responde 410 y remite a la API v1 (`docs/SEGURIDAD.md` §2.18).

## autenticacion/ — identidad

- Login/logout, recuperación de clave, cambio obligatorio de clave, perfil propio con auditoría, CRUD de usuarios administrativos (roles, carga masiva Excel, export, cambio masivo de clave), personas/clientes (`PerfilPersona`).

## public/ — portal público

- Landing "MensajerIA", login/registro público con términos, restaurar contraseña, recordar usuario, cambiar clave, páginas institucionales (acerca de, quiénes somos, términos/privacidad), registro de visitas.
- Base compartido de landing: `templates/public/landing/baselanding.html` (navbar sticky con menú hamburguesa móvil, footer, `landing.css`). Lo extienden `landing.html` y `terminosycondiciones.html` (títulos dinámicos: `/privacidad/` → "Política de Privacidad", `/terminosycondiciones/` → "Términos y Condiciones"). Landing incluye sección `#pipeline` "Visualiza el viaje completo" con tabs CSS-only por sector (Educación/Aseguradora/Ventas) mostrando etapas completado/actual/futuro y badge de la red de origen por etapa.

## area_geografica/ — catálogos

- CRUD de países, provincias y ciudades (parroquias existe pero no expuesto).

## meta/ — librería Graph API (ver `meta/README.md`)

- URLs Graph centralizadas y versión de API, credenciales desde BD, utilidades de webhook (HMAC, handshake, extractores), autodetección y validación de credenciales, verificación de perfiles por canal, CAPI (Lead/Purchase con `ctwa_clid`), `MetaWhatsAppService` (texto/media/plantillas/sync), `InstagramService`/`MessengerService` (DMs, publicaciones, comentarios, private reply).

## core/ — infraestructura compartida

- `ModeloBase` (soft-delete + auditoría), dispatcher AJAX `/ajaxrequest/`, `addData`/`secure_module`/paginador, middleware de request actual, validadores de archivos, PDF/Excel, correo en background, push, cifrado.

## cron_jobs/ — tareas programadas (detalle en `cron_jobs/README.md`)

ejecutar_campanas (1 min) · enviar_mensajes_programados (1 min) · enviar_mensaje_reconexion (15 min) · enviar_mensaje_despedida (10 min) · reabrir_pospuestas (5 min) · reconectar_sesiones (5 min) · enviar_recordatorios_turnos (15 min) · aprender_conversaciones (diario) · enviar_correo_prueba (manual).
Lo que de verdad está programado en el servidor, con su último aviso en el log, se ve en Documentación › Tareas programadas (cron).

---

## Casos de uso transversales

1. **Atención automática multicanal**: cliente escribe por WhatsApp/Instagram → webhook → dedup → opt-out → modo_bot (flujo tradicional, IA o híbrido) → respuesta humanizada en burbujas → traza completa en `/whatsapp/trazas/`.
2. **Handoff a humano**: nodo handoff o asignación manual → selección por carga/disponibilidad → presentación automática → bot pausado → inbox en vivo por WebSocket.
3. **Agendamiento conversacional**: cliente agenda por chat (nodo `agenda_turno` o tools `agenda_*`) → notificación al responsable → recordatorio automático con confirmar/cancelar por respuesta.
4. **Marketing**: importar contactos → etiquetar → campaña segmentada con throttle y tope por tier → opt-out automático → stats y ROI CTWA → conversión reportada a Meta CAPI al ganar el pipeline.
5. **Mejora continua del agente IA**: trazas + consumo/alertas → evaluación con juez LLM → auditor propone cambios → FAQs curadas desde feedback de asesores → minería nocturna de conversaciones exitosas.
6. **Integración externa**: API REST v1, webservice IA multi-turno, webhooks salientes firmados.
- Contactos en un solo lugar (2026-11-27): `/contactos/<red>/` junta los contactos de WhatsApp, Instagram, Facebook y TikTok con chips por red, búsqueda, filtro por cuenta y paginación, con el mismo alcance y permisos de las pantallas por red, que siguen para crear, editar, etiquetar y exportar; menú con `scripts/unificar_menu_contactos.py` (ver `.ai/docs/contactos_unificados.md`). Desde el 2026-12-06 Contactos, Clientes, Segmentos y Etiquetas comparten una barra de pestañas (enlaces, `whatsapp/contactos/_pestanas.html`, etiqueta `pestanas_contactos`; solo las que el rol puede abrir) y en el menú solo queda Contactos (ver `.ai/docs/perfiles.md` §8).
- Conectar redes con todas las cuentas (2026-11-27): el tablero `/whatsapp/sesiones/` lista las cuentas propias (`usuario=request.user`) de WhatsApp (Cloud y Baileys), Facebook, Instagram, TikTok, YouTube y LinkedIn, con contadores y filtros de estado sobre todas y una fila de pestañas por red (solo las que hay). Las tarjetas de otras redes llevan a la pantalla de su red (`/facebook/sesiones/`, etc.); desconectar, eliminar (también en bloque) y las acciones de conversación solo valen para WhatsApp, y YouTube y LinkedIn no ofrecen avisos, carga de asesores ni usuarios asignables (`whatsapp/view_sesiones.py`, `_card.html`, `tablero.html`, `static/stylenew/sesiones.js`).
