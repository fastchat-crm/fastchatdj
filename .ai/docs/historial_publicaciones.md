# Historial de publicaciones (importación en segundo plano)

Pedido del dueño (2026-12-06): tener guardadas las publicaciones de cada cuenta hasta la fecha, para poder responder
"por lo anterior", sin depender de las 25 más recientes que Publicaciones lee en vivo. Se importa solo al conectar una
cuenta y se puede repetir con el botón "Traer historial" eligiendo fecha desde y hasta (lote `historial_fechas`,
2026-12-08: "que pida fecha desde y hasta para no traer todo a lo loco").

Código: `whatsapp/historial_publicaciones.py` (lógica), `whatsapp/view_historial_publicaciones.py` (estado y botón),
`cron_jobs/importar_historial.py` (motor), parcial `whatsapp/templates/whatsapp/historial/_historial_cuenta.html`,
`static/css/whatsapp/historial_publicaciones.css`, `static/js/whatsapp/historial_publicaciones.js`. Pruebas:
`whatsapp/test_historial_publicaciones.py`.

## Tablas (migración `whatsapp/0089_historial_publicaciones`, escrita a mano, solo `CreateModel`)

| Modelo | Qué guarda | Clave única | Retención |
|---|---|---|---|
| `PublicacionImportada` | Una publicación: red, cuenta, id en la red, tipo, fecha y hora de publicación, texto completo, enlace, miniatura (`miniatura_leida_en`), cifras de la última lectura (me gusta/reacciones, comentarios, compartidos, guardados, vistas, alcance; None = no se da) con `cifras_leidas_en` y `faltan` | `sesion, red, publicacion_id` | Ninguna, salvo YouTube: 30 días sin lectura o sin autorización comprobada (`youtube/retencion.py`) |
| `SerieCuentaDia` | Una cifra diaria de la cuenta tal como la da la red hacia atrás (`metrica`, `fecha`, `valor`) | `sesion, metrica, fecha` | Ninguna |
| `ImportacionHistorial` | El trabajo: rango, estado (`en_cola`, `corriendo`, `pausa_cupo`, `terminado`, `error`), fase (`publicaciones`, `series`, `fin`), cursor, contadores, publicación más vieja leída, `proxima_en`, motivo en español | parcial: una activa por cuenta | Ninguna |

**Por qué tablas nuevas y no ampliar las de métricas** (evidencia en `.ai/docs/metricas_diarias.md`):
`MetricaPublicacionDia` es una foto por día (clave con `fecha`) que se borra a los 13 meses; meter ahí miles de
publicaciones viejas multiplicaría filas y su "primer día" no se puede calcular. `MetricaCuentaDia` guarda lo que sumaron
las publicaciones entre fotos y "Resultados por red" compara periodos con esa suma: mezclar el alcance único de la cuenta
que da la red cambiaría esas comparaciones. Por eso:
- Fuente de verdad del **catálogo y las cifras actuales** de cada publicación: `PublicacionImportada`. La escriben la
  importación, el colector de cada noche (las de los últimos 90 días, `guardar_desde_colector` dentro de
  `colector_metricas.guardar_organico`: crea las nuevas, actualiza cifras y miniatura y solo pone el texto si no había,
  porque el de la importación es más completo) y el refresco semanal de las más viejas.
- Fuente de verdad de la **evolución diaria** de una publicación: `MetricaPublicacionDia` (sin cambios). Las cifras de lo
  importado son los totales del momento de la lectura: no se inventa evolución pasada.

## Qué trae cada red (con los permisos que ya se piden)

| Red | Publicaciones | Hasta dónde | Series diarias de la cuenta |
|---|---|---|---|
| Instagram | `GET /{ig-user-id}/media` (50 por página, cursor `after`) con `media_product_type`, texto, enlace, `thumbnail_url`/`media_url`, me gusta y comentarios; vistas, alcance, guardados y compartidos con `GET /?ids=...&fields=insights.metric(...)` (1 llamada por página) | Las 10.000 más recientes ([referencia](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media)) | `reach` diario (`metric_type=time_series`), solo 90 días: Meta guarda las métricas de usuario 90 días ([insights](https://developers.facebook.com/docs/instagram-platform/insights), [referencia](https://developers.facebook.com/docs/instagram-platform/api-reference/instagram-user/insights)). `follower_count` ya no figura y `views` solo da total |
| Facebook | `GET /{page-id}/posts` (50 por página) con reacciones, comentarios, compartidos y, con `read_insights`, `post_media_view` y `post_total_media_view_unique` en el mismo pedido; si Graph rechaza las métricas se repite sin ellas y se recuerda (`datos.fb_sin_insights`) | Meta entrega unas 600 publicaciones por año ([feed](https://developers.facebook.com/docs/graph-api/reference/page/feed/)) | `page_media_view` (vistas), `page_total_media_view_unique` (alcance), `page_post_engagements` (interacciones), `page_daily_follows_unique` (seguidores nuevos); 90 días por pedido, 2 años hacia atrás ([page insights](https://developers.facebook.com/docs/graph-api/reference/page/insights/), [retiradas del 15-nov-2025](https://developers.facebook.com/docs/platforminsights/page/deprecated-metrics)). Si una métrica no existe (código 100) se piden de a una |
| TikTok | `video.list` (20 por página, cursor en milisegundos), vistas, me gusta, comentarios y compartidos | Solo videos públicos ([video.list](https://developers.tiktok.com/doc/tiktok-api-v2-video-list)) | No hay |
| YouTube | `playlistItems.list` de la lista de subidas (50, `pageToken`) + `videos.list` (título + descripción, vistas, me gusta, comentarios): 2 unidades por cada 50 videos ([costos](https://developers.google.com/youtube/v3/determine_quota_cost)) | Toda la lista de subidas | Necesita YouTube Analytics con `yt-analytics.readonly` (y `youtube.readonly`); `youtube.force-ssl` no basta ([reports.query](https://developers.google.com/youtube/analytics/reference/reports/query)). No se implementa: anotado para cuando se pida el permiso |
| LinkedIn | Posts API `q=author`, `sortBy=CREATED`, 50 por página, `start`; se sigue mientras haya enlace `next`; reacciones y comentarios con `socialMetadata` ([posts](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api)) | Sin tope documentado | `organizationalEntityShareStatistics` por día (impresiones, alcance, clics, reacciones, comentarios, compartidos) y `organizationalEntityFollowerStatistics` (seguidores nuevos orgánicos + pagados), últimos 12 meses ([share](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/organizations/share-statistics), [seguidores](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/organizations/follower-statistics)) |

Rangos: `fechas` (el del botón: `desde` y `hasta`), `1a` (el automático al conectar) y, solo en importaciones
anteriores, `90d` y `todo`. Las redes entregan de la más nueva a la más vieja: no se guarda nada anterior a `desde` ni
posterior a `hasta` y la fase termina en la primera página que trae algo anterior a `desde`. Las series no pasan del
rango ni de lo que guarda la red. Detalle en "Rango de fechas" más abajo.

**Miniaturas que caducan:** las de Instagram y Facebook son direcciones firmadas de la CDN de Meta (sin plazo
documentado) y la portada de TikTok dura 6 horas ([video object](https://developers.tiktok.com/doc/tiktok-api-v2-video-object)).
Se refrescan solas: el colector de cada noche (últimos 90 días) y el refresco semanal (`refrescar_cifras`: IG
`?ids=...&fields=thumbnail_url,media_url`, FB `full_picture`, TikTok `video.query` con hasta 20 ids). Para mostrar una
portada de TikTok de más de 6 horas, la pantalla debe usar la miniatura como imagen opcional (con respaldo) o pedir el
refresco de esas ids antes; `miniatura_leida_en` dice cuándo se leyó.

## Segundo plano, tandas y cupos

- `cron_jobs/importar_historial.py` cada minuto (con `flock`): `procesar_pendientes` toma hasta 3 importaciones con
  `proxima_en` vencida y hace una tanda de cada una (Instagram, Facebook, YouTube y LinkedIn 2 páginas; TikTok 3), sin
  hilos, con un tope de 40 segundos por corrida. Una página a la vez en memoria; el cursor y los contadores quedan en la
  base después de cada página.
- Candado por cuenta en Redis (`historial:candado:cuenta:<id>`, SET NX, 5 minutos, se suelta con el borrado condicional
  del colector): dos corridas no procesan la misma cuenta; además, una sola importación activa por cuenta en la base.
- Cupos: código de límite de Meta (`services_ads.es_limite_de_meta`), 429 de LinkedIn o `rate_limit_exceeded` de TikTok →
  `pausa_cupo` por 1 hora. YouTube: antes de cada llamada, si la cuota compartida del día va en 50 % o más
  (`PROPORCION_YOUTUBE`), pausa hasta la medianoche del Pacífico + 5 minutos (el otro 50 % queda para el uso normal; la
  guarda general de `youtube/cuota.py` sigue en 95 %). Una página de 50 videos cuesta 2 unidades.
- Token vencido (Meta 190 con el texto de `meta/errores_token.py`, OAuth `reconectar`) o permiso faltante → `error` con
  un texto en español que dice qué hacer. Un fallo de red se reintenta a los 5 minutos; 5 seguidos → `error`.
- Avance en vivo: `estado_compartido` (`historial:avance:<id>`, 6 horas) después de cada página; el endpoint lo usa si
  coincide con el estado de la base y si no, calcula el avance desde la base.

## Automático al conectar

`historial_publicaciones.cuenta_conectada(sesion)` se llama al final de `cuentas_oauth.guardar_cuenta` (TikTok, LinkedIn,
YouTube) y de `facebook/login_meta.guardar_cuenta` (Instagram y Facebook por "Continuar con Facebook"); encola el último
año con `transaction.on_commit` y nunca rompe la conexión. Si ya hay una activa, no crea otra; si una terminó bien hace
menos de 7 días, una reconexión no la repite (el botón sí). La conexión manual de Instagram o Facebook por token
(`instagram/` y `facebook/funciones_cuentas.py`) no encola: se usa el botón.

## Barra y botón

- `GET /whatsapp/historial-publicaciones/<id>/` → `{importable, puede_lanzar, importacion: {texto, nota, porcentaje,
  estado, proxima, rango_texto, ...}, fechas: {hoy, minimo, maximo_dias, atajos: [{valor, texto, desde, hasta}], desde,
  hasta, error, que_pasara}}`. Con `?desde=AAAA-MM-DD&hasta=AAAA-MM-DD` devuelve "Esto es lo que pasará" con esas fechas
  o, en `fechas.error`, por qué no sirven (el formulario lo pide al cambiar una fecha). Texto: "312 de 1.840
  publicaciones · Instagram @cuenta" cuando se sabe el total (Instagram `media_count` y YouTube `videoCount`, solo con
  rango `todo`, ya no se ofrece); con rango de fechas, "312 publicaciones · Instagram @cuenta · del 01/09/2026 al
  08/12/2026" y el porcentaje sale de las fechas (de `hasta`, o de hoy si es antes, a la publicación más vieja leída,
  frente a `desde`).
- `POST /whatsapp/historial-publicaciones/<id>/traer/` con `desde` y `hasta` (obligatorias) → 400 con el motivo si no
  sirven; si sirven, encola (409 si ya hay una activa).
- `GET /whatsapp/historial-publicaciones/` → `{importaciones: [...]}`: la última importación de cada cuenta del equipo
  que está activa o terminó (bien o con error) en las últimas `HORAS_RESUMEN` = 24 horas desde `terminada_en`, cada una
  con `cerrable` (las activas no). Lo usa la franja de Publicaciones.
- Alcance: la cuenta debe ser del equipo (`sesiones_del_usuario`; si no, 404). Lanzar: dueño o supervisor
  (`cuentas_oauth.puede_administrar`); un invitado (asesor) ve el avance y recibe 403. Sin tokens ni respuestas crudas.
- Publicaciones (`publicaciones/listado.html`, debajo de las píldoras): `whatsapp/historial/_historial_resumen.html`
  muestra una barra por cuenta mientras se importa (y el resultado durante 24 horas); oculta si no hay nada. Lote
  `historial_resumen_cerrable` (2026-12-09, "solo necesito que salga un rato", entregado dentro del lote `historial_ux`):
  cada importación terminada o con error tiene su «Cerrar» (botón gris relleno con X, `aria-label` «Cerrar historial
  de <red> <cuenta>», con `cuenta` que manda la vista) y el bloque tiene otro («Cerrar todo el historial») que cierra
  todas cuando ninguna está en curso; las activas no se pueden cerrar. La lista solo se vuelve a pintar si cambió algo
  (el foco no se pierde con la consulta de cada 5 s) y, al cerrar, el foco pasa al siguiente «Cerrar», al título o, si
  ya no queda nada, a lo que sigue en la página. Lo leído de `localStorage` se descarta si no es un objeto de números. Lo cerrado se recuerda en `localStorage` del navegador
  (`fcHistorialCerradas:<id del usuario>`, ids de importación, se olvidan a los 2 días): como el servidor deja de
  mandarlas a las 24 horas, no hace falta guardar nada en la base ni una migración. Sin `localStorage` (navegación
  privada) se cierra igual hasta recargar. Con la página abierta, la franja se vuelve a pedir cada 10 minutos para
  que lo vencido desaparezca solo. No hace
  falta pulsar nada: la importación del último año se lanza sola al conectar.
- Modal «Traer historial» (lote `historial_ux`, 2026-12-09, "hagámosla modal para que no se vea feo"): la tarjeta
  solo tiene el botón; abre un único modal Bootstrap de la página (`whatsapp/historial/_historial_modal.html`, incluido
  una vez en `sesiones/tablero.html`; el JS lo mueve al `body`) con título «Traer historial · <red> <cuenta>», atajos,
  Desde/Hasta, "Esto es lo que pasará" (con scroll propio en escritorio) y pie «Cancelar» (gris) / «Traer ahora»
  (primario). En celular ocupa la pantalla (`modal-fullscreen-sm-down`). Bootstrap atrapa el foco y cierra con Esc; al
  cerrarse el foco vuelve al botón o, si ya no se ve (la importación empezó), al texto de la tarjeta. Al confirmar se
  cierra y la tarjeta muestra la barra como antes. Un 400 del servidor se muestra dentro del modal.
- Parcial por cuenta: se incluye en la tarjeta de Redes conectadas (`sesiones/_card.html`, cuentas de IG, FB, TikTok, YouTube y
  LinkedIn); `tablero.html` carga el CSS y el JS. Para otra pantalla: `{% include 'whatsapp/historial/_historial_cuenta.html' %}`
  con `sesion` en el contexto, más el `<link>` y el `<script>` con `?v` y, una sola vez por página,
  `{% include 'whatsapp/historial/_historial_modal.html' %}`. El JS busca bloques nuevos cada 2 s (sirve con
  las tarjetas que se recargan) y consulta cada 5 s mientras la importación está activa; al terminar avisa con
  `mensajeSuccess`.

## Rango de fechas (lote `historial_fechas`, 2026-12-08)

- Formulario de la tarjeta: atajos que solo rellenan las fechas («Últimos 30 días», «Últimos 90 días», el que viene
  puesto, y «Último año»), dos campos de fecha obligatorios y "Esto es lo que pasará" con las fechas elegidas. Ya no hay
  opción «Todo».
- Validación en el servidor (`historial_publicaciones.validar_fechas`, la usan la vista y la vista previa): las dos
  fechas, desde ≤ hasta, hasta ≤ hoy, desde a partir del 01/01/2004 y como mucho `ANIOS_MAXIMOS_RANGO` = 2 años de
  calendario entre una y otra (`sumar_anios`: un 29 de febrero llega al 28 de febrero dos años después). Dos años es lo más que llega una serie diaria (Facebook); Instagram da 90 días de serie y
  LinkedIn 12 meses, y "Esto es lo que pasará" dice qué parte del rango tendrá cifras diarias en cada red.
- Modelo: `ImportacionHistorial.hasta` (migración `whatsapp/0093_historial_hasta`, columna nula; también agrega la
  opción `fechas` a `rango`). Se guarda del inicio del día `desde` al final del día `hasta`. `hasta` vacío = sin
  límite: así siguen las automáticas y todas las importaciones anteriores.
- Cada red: Instagram (`/media`) y Facebook (`/posts`) piden con `since` y `until`; si Graph pagina por tiempo y no da
  cursores, el cursor guarda los parámetros del enlace `next` con el prefijo `q:` (sin el token). Instagram documenta
  `since`/`until` en `/{ig-user-id}/media` ("This endpoint supports time-based pagination. Include since and until
  query-string parameters with Unix timestamp or strtotime data values to define a time range.",
  [IG User Media](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media),
  leído el 2026-12-08); si Meta no respetara `until`, el filtro en memoria lo cubre y "Esto es lo que pasará" avisa
  que puede tardar más. Para no paginar sin final, la fase termina si el cursor se repite o si una página llega vacía
  y el `until` del cursor `q:` ya es anterior o igual a `desde`. TikTok empieza la
  primera página con el cursor en `hasta` (TikTok devuelve lo publicado antes de esa marca). YouTube (lista de subidas)
  y LinkedIn (Posts API) no filtran por fecha: se recorren desde lo más nuevo sin guardar lo posterior a `hasta`, y se
  avisa que tarda más. En todas, `_paso_publicaciones` vuelve a filtrar en memoria y corta al pasar `desde`.
- Series: del día anterior a hoy (o `hasta`, si es antes) hacia atrás, hasta `desde` o lo que guarda la red. Si el rango
  queda fuera (p. ej. Instagram de hace 6 meses, o solo hoy, que aún no terminó) no se pide nada y la nota final lo
  explica con el mismo texto de "Esto es lo que pasará" (`motivo_serie_fuera`).
- Automáticas al conectar: sin cambios (último año, sin `hasta`).
- Despliegue: `aplicar_historial_fechas_v2.sh`. Primero compila, corre `check` y las pruebas sobre una copia del código
  con el parche (sin tocar producción). Después, con el candado del cron tomado, respalda la base (pg_dump), vuelve a
  comprobar que el parche entra y que los archivos siguen iguales a los probados, copia solo la migración 0093 y la
  aplica con el código viejo todavía en marcha (la columna nueva es nula: el código viejo y el cron no la ven), aplica
  el resto del parche y reinicia enseguida. Así el cron de cada minuto nunca corre código que lea `hasta` sin la
  columna. Si se corta con la 0093 ya puesta, volver a correrlo sigue desde el código.

## Colector nocturno y retención

- `recolectar_metricas.py --organico` sigue igual y además guarda en `PublicacionImportada` (ver arriba).
- `recolectar_metricas.py --importadas` (05:15): lo importado con más de 90 días y sin leer en 7 días, hasta 300 por
  cuenta y noche, las más atrasadas primero, por ids (IG y FB `?ids=` de a 50, TikTok `video.query` de a 20, YouTube
  `videos.list` de a 50, LinkedIn `socialMetadata` de a 50). Un cupo de Meta frena las demás cuentas de Meta esa noche.
- `--retencion` no toca `PublicacionImportada` ni `SerieCuentaDia` (prueba `test_retencion_no_borra_lo_importado`),
  salvo las de YouTube (ver abajo).

## Publicaciones lee del historial (paso 2)

- `publicaciones_unificadas.listado` junta lo de hoy (en vivo, las 25 más recientes por cuenta, en caché 5 minutos) con
  el historial guardado (`publicaciones_guardadas`: una sola consulta, `historial_publicaciones.consulta_importadas(...)[:1000]`,
  con el mismo filtro de fechas). Una publicación que llegó en vivo no se repite: manda la versión en vivo (cifras más
  frescas). Una cuenta sin historial muestra solo lo de hoy, como antes. Tope: las 1.000 más recientes del filtro
  (`MAX_HISTORIAL`); para ir más atrás se elige un rango de fechas.
- Cada fila guardada pasa por `normalizar_importada` (forma de Graph con `_como_graph`: Instagram guarda
  `superficie:formato`, p. ej. `feed:carousel_album` o `reels:video`, para clasificar igual que en vivo) y lleva
  `guardada=True`. La fecha es la original de publicación.
- Fecha y hora como dato principal (ya estaba en la tarjeta y en la tabla, con separadores por día): ahora en la zona
  horaria de cada cuenta (`SesionWhatsApp.zona_horaria`, `_en_zona`); con una zona vacía o desconocida, la del sitio.
- Filtro de fechas en la barra: «Últimos 7 días», «Últimos 30 días», «Últimos 90 días», «Este año» (`periodo=anio`,
  desde el 1 de enero) y «Elegir fechas…» (rango libre). Orden por defecto: más reciente primero. Paginación de 24 con
  «Anteriores».
- El resumen de la lista dice «Las de hoy y las del historial guardado, por fecha de publicación» cuando hay historial.
- Las píldoras de todas las redes siguen saliendo aunque no haya cuenta conectada (sin cambios).

## Despliegue

1. Aplicar el parche; si ya existe otra `whatsapp/0089_*`, renombrar esta
   a la siguiente libre y cambiar su `dependencies` a la última.
2. `cd /home/fastchat/fastchatdj && venv/bin/python manage.py migrate whatsapp` (solo crea las 3 tablas).
3. Reiniciar el servicio web (rutas, plantilla y JS nuevos).
4. Instalar las líneas de crontab de `cron_jobs/README.md` (`importar_historial.py` cada minuto y
   `recolectar_metricas.py --importadas` a las 05:15).

## Marcas de acciones (lote `publicaciones_acciones`)

`PublicacionImportada.oculta`, `eliminada_en`, `eliminada_por`, `eliminada_nota` y `privacidad_anterior` (migración 0090) los escribe "Gestionar publicación"
(`whatsapp/acciones_publicacion.py`). La importación y el colector no los tocan; una publicación eliminada sigue en el historial
y la lista de Publicaciones la muestra como "Eliminada". Ver `.ai/docs/publicacion_redes.md` § 8.

## YouTube: refresco y borrado en 30 días (2026-12-07, lote `cumplimiento_redes`)

Developer Policies de YouTube (III.E.4, leídas el 2026-12-07): lo que no es estadística (título, descripción,
miniatura, nombre del canal) se refresca o se borra a los 30 días; las estadísticas leídas con el token del dueño se
conservan mientras el canal siga autorizado, comprobándolo al menos cada 30 días (III.E.4.b).

- `refrescar_importadas` empieza comprobando cada canal de YouTube conectado, también los pausados
  (`refrescar_canal_youtube`, `channels.list`, 1 unidad, si no se comprobó en `DIAS_COMPROBACION` = 7 días): refresca
  nombre, usuario, foto y lista de subidas y deja la fecha en `ConfigOAuthRed.ultima_sincronizacion`.
- Después trata YouTube aparte: todas sus publicaciones guardadas, de cualquier antigüedad, sin lectura en
  `youtube.retencion.DIAS_REFRESCO` (7) días, hasta `TOPE_REFRESCO_POR_CUENTA` (2.500) por canal y noche, con `videos.list`
  de a 50 ids (1 unidad cada 50) y la pausa de cuota de siempre (50 %). Reemplaza título y descripción (`texto`), cifras y
  miniatura, y el texto y la miniatura de las fotos diarias de esos videos (`refrescar_textos_de_fotos`). Un video que
  YouTube ya no devuelve no se marca leído.
- El colector de cada noche (`leer_youtube`) trae título y descripción y `guardar_desde_colector` reemplaza el texto
  de YouTube (`texto_fresco`); en las demás redes sigue poniéndolo solo si no había.
- `--retencion` borra las publicaciones de YouTube sin lectura en 30 días (el video ya no está), vacía texto y miniatura
  de sus fotos viejas y borra todo lo de los canales dados de baja, sin tokens o sin autorización comprobada en 30 días.
  Desconectar un canal lo borra al momento (publicaciones, importaciones, fotos, días, series y cachés); un
  `invalid_grant` solo pide reconectar y entra en el plazo de 30 días. `--retencion` no depende del orden de los crons:
  comprueba ella misma el canal antes de borrarlo.
- La retención trabaja canal por canal con conteos en la auditoría y, la primera noche que ve un canal conectado, solo
  lo marca (`datos.retencion_desde`) sin borrar nada de él. Un canal conectado solo se borra entero si pasaron 30 días
  desde lo más reciente entre `ultima_sincronizacion`, el alta y esa marca, y la propia retención intentó comprobarlo
  esa noche (`comprobar_autorizacion`, que usa `refrescar_canal_youtube`: 'ok', 'sin_intentar' o 'fallo') y falló; con
  la cuota en pausa se aplaza (`YouTube aplazados`). Un `invalid_grant` no borra: solo pide reconectar. Las cifras no se borran por antigüedad salvo que el dueño
  encienda `youtube.retencion.BORRAR_CIFRAS_ANTIGUAS` (ver `.ai/docs/metricas_diarias.md` § YouTube, 30 días).
- Al reconectar un canal borrado, `cuenta_conectada` vuelve a encolar la importación (sus importaciones anteriores se
  borraron con los datos).

## Publicaciones paginadas en la base (2026-12-10)

`/publicaciones/<red>/<segmento>/` pide a `publicaciones_unificadas.listado(..., pagina=N)` solo la página. En el orden
por fecha (el de siempre) el historial guardado se cuenta y se corta en la base (`_listado_paginado`): un COUNT agrupado
por red y tipo da los totales de cada segmento (`segmento_de_tipo`), la página sale con LIMIT y solo sus filas pasan por
lo caro (comentarios, reglas, enlaces firmados, cifras diarias, fechas y `acciones.anotar`). Lo en vivo de la caché y las
historias ya están acotados y se suman en memoria; «Con comentarios nuevos» usa `nuevos_por_publicacion` (una consulta
agrupada con solo las publicaciones que tienen nuevos) y «Destacando» anota solo las candidatas (publicadas en los
últimos `DIAS_DESTACANDO` días o con foto diaria en esos días). En los órdenes por cifra se ordena en memoria (hasta
`MAX_HISTORIAL`) y también solo la página lleva enlaces, reglas y fechas. Es inevitable: las en vivo llegan de Graph
(no están en la base) y las vistas y el crecimiento salen de las fotos diarias; por eso, con historial y un orden por
cifra, el resumen dice «Las de hoy y las 1000 más recientes del historial guardado, en el orden elegido». Con 260 publicaciones guardadas, la página 2
bajó de 405 ms a 140 ms en la prueba (`whatsapp.test_paginacion_listados`). El paginador del sistema
(`core.funciones.paginador` sobre `range(total)` en `_pagina`, con `templates/paginacion.html`) va arriba y abajo.

Imágenes: `imagen_vigente` descarta la URL de Meta cuyo `oe` (vencimiento en hexadecimal) ya pasó, así la tarjeta pinta
el icono del tipo con el color de la red en vez de una imagen rota; si una imagen igual falla al cargar,
`static/js/whatsapp/bandeja.js` cambia la `img[data-pub-imagen]` por ese mismo icono. Las historias no se pueden volver a
pedir a Meta pasado su día: su imagen vence a los ~5 días (`HistoriaSocial.imagen_url`) y desde ahí se ve el icono.

**Instagram Login (2026-12-21, lote 3 de «Instagram Login directo»):** una cuenta con `ConfigInstagram.via='instagram'`
lee por graph.instagram.com con el mismo código: `Contexto.graph` usa `InstagramService._graph_request`, que elige host y
token por vía y resuelve `GET /?ids=...` (que Instagram Login no tiene) con un pedido por id (`/{id}/insights?metric=...`
o `/{id}?fields=...`), con la misma forma de respuesta. Cuesta una llamada por publicación en vez de una por página; un
id sin esas métricas (código 100) se salta y queda sin cifras. «Conectar con Instagram» vuelve a encolar la importación.
Igual para `colector_metricas.leer_instagram`. Ver `instagram/README.md` § lote 3.
