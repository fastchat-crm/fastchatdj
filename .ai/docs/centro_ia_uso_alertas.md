# Centro de IA: pestañas "Uso y costos" y "Alertas de consumo"

Pedido del dueño: ver cuánto gasta la IA de toda la plataforma y recibir avisos antes de pasarse. Solo Administrador:
`/crm/centro-ia/` está en `PANTALLAS_SOLO_ADMINISTRATIVAS` y las dos acciones nuevas comprueban además
`es_administrador_plataforma`. Sin migraciones ni tablas nuevas (la pestaña «Consumo por usuario» sí trae la migración
`0082`, ver abajo).

Desde el 2026-11-27 las dos pestañas, con Optimización, forman Configurar IA › Uso y costos (`/crm/centro-ia/uso/`).
Desde el 2026-12-05 van en la sección del Administrador IA · Reportes: Uso y costos y, como entradas propias del menú,
Alertas de consumo (`/crm/centro-ia/uso/?tab=alertas`) y Consumo por usuario (`?tab=por_usuario`, cuando exista esa
pestaña), junto a Trazas IA. Ver `perfiles.md` §15.3.

## Uso y costos (`crm/uso_ia.py`)

Rehecha el 2026-12-10 (pedido del dueño: «filtrar por rango de fechas, ver en tiempo real el gasto, por key, por uso
—imagen, video—, por día, por hora, por usuario»).

- **Costo real**: se suma el `costo_usd` congelado en cada llamada (texto por tokens, imágenes por imagen, video por
  segundo, `crm/costos_ia.py`). Solo las filas viejas sin él se calculan con los precios de hoy y salen «estimado».
  Antes la pantalla recalculaba todo por tokens y una imagen de Magnific (0,05 US$) salía a 0,001.
- **Unidades reales**: tokens solo para texto; imágenes y segundos de video aparte («3 imágenes», «5 s de video»). Los
  registros viejos de un modelo de imágenes que guardaban tokens se cuentan como imágenes (1 imagen = 1.000 tokens).
- **Período** (mismos nombres que «Consumo por usuario» y en la URL: `?periodo=&desde=&hasta=`): Hoy, Ayer, Últimos 7
  días, Últimos 30 días (por defecto), Este mes, Mes anterior y Rango (desde/hasta, como mucho 366 días;
  `consumo_usuarios.periodo_de`). Todo respeta el período: tarjetas, gráfico y desgloses. Al cambiarlo se reescribe la
  URL y la otra pestaña se recarga con él al abrirla (evento `cia:periodo`). Un período de un día va **por hora**.
- **Hoy en vivo** (`_uso_vivo.html`, `uso_ia.en_vivo`, 3 consultas): gasto de hoy desde las 00:00, de la última hora y
  la última llamada (modelo, usuario, uso, costo, hace cuánto). Se refresca cada 15 s con `action=uso_vivo` y se pausa
  si la pestaña del navegador o la de Uso no está visible.
- **Tarjetas**: Tokens de texto (más imágenes y segundos), Llamadas, Costo y Equivalente de referencia (el texto a
  precio de `MODELO_REFERENCIA`; imágenes y video a su precio).
- **Gráfico**: US$ por día (o por hora), con llamadas y unidades en el tooltip.
- **Desgloses** (llamadas, unidades, US$ y % del total, de mayor a menor costo): Por modelo, Por uso, Por clave, Por
  usuario, Por cliente, Por marca, Por especialista y «Llamadas y trazas» (las últimas 50 del período).
- **Por uso** (`uso_ia.uso_de`, deducido de `origen`, `accion`, `unidad`, `modelo`, `ventana` y `rol_experto`): Texto
  / chat (whatsapp, chat_crm, webservice, widget, chatbot), Texto en Generar con IA y Planificador (`contenido` desde
  `/publicaciones/generar-con-ia/` o el Planificador), Texto de equipos de marca, Mi marca (`/crm/perfil_empresa/`,
  `/crm/mi-equipo-de-marca/` o acción `llenar_marca*`), Generación de imagen, Edición de imagen (`editar_imagen`),
  Generación de video, Resúmenes y sentimiento, Asistentes de configuración, Auditoría, Análisis de imagen,
  Comentarios, Otros y «Sin identificar» (filas sin origen).
  Desde el 17-dic-2026 las acciones de Generar con IA que se miden en segundos ya no caen en «Generación de video»
  (`uso_ia.POR_ACCION`): Música con IA (`generar_musica`), Efectos de sonido con IA (`generar_efecto_sonido`), Voz en
  off con IA (`generar_voz_en_off`), Efectos de video con IA (`generar_efecto_video`) y Ángulos del producto
  (`cambiar_angulo`). La columna de unidades dice «s de audio» en música y sonido y «bloques de 10 caracteres» en la
  voz (`texto_unidades(fila, uso)`). Los consumos que registra un proceso de fondo (clips del reel, «Rehacer este video
  con IA», efectos de video) guardan el usuario que los pidió, así que ya no salen como «Sistema».
- Consultas: el resumen hace 8 agregadas (día u hora y modelo, clave, cliente, marca, especialista, uso, usuario,
  últimas llamadas) y nunca lee los textos del prompt ni de la respuesta.

### Trazas de cada llamada (`crm/trazas_consumo.py`)

- Sin tablas nuevas ni migración: `ConsumoTokenIA` ya tenía `prompt_full`, `respuesta_full`, `mensaje_usuario` y
  `prompt_preview`. «Ver traza» (en «Llamadas y trazas», en la franja en vivo y en el detalle de «Consumo por
  usuario») pide `action=traza_consumo&id=` y abre un modal con los datos de la llamada y las pestañas «Lo que se
  envió», «Lo que respondió» y «Pedido de la persona». Solo administrador de la plataforma (403 si no).
- Al guardar (`ConsumoTokenIA._completar_trazabilidad`) y al mostrar, `limpiar` oculta claves de API, `Bearer`,
  `api_key=`, `password=`, JWT, cambia imágenes en base64 por su tamaño y recorta cada texto a 20.000 caracteres.
- Quién guarda la traza desde el 2026-12-10: el motor de equipos de marca (`crm/equipos_marca_motor._registrar`:
  sistema + mensaje y la respuesta del modelo o el motivo del fallo; cubre Generar con IA, Planificador, Mi marca y
  las pruebas), las imágenes (`agents_ai/generacion_imagen.registrar_consumo`: el prompt, el tamaño de la imagen de
  entrada y «N imágenes JPEG: tamaños», nunca los bytes) y las pruebas de video (`generacion_video.registrar_consumo`:
  prompt y tarea). El chat de prueba de agentes y la API ya la guardaban. Sin traza todavía: los clips del reel
  (`whatsapp/reel_clip._registrar_consumo`), el pipeline de WhatsApp (`procesar_mensaje`), resumidor/sentimiento y
  `agents_ai/ai_actions/base.log_consumo`; el modal lo dice.

## Consumo por usuario (`crm/consumo_usuarios.py`, 2026-12-05)

Pedido del dueño: saber quién gastó la IA, desde qué ventana, en qué acción y cuánto. Pestaña solo Administrador
(`por_usuario` en `PESTANAS_SOLO_ADMIN`, en Configurar IA › Uso y costos y en el Centro completo); las dos acciones
(`consumo_por_usuario`, `consumo_por_usuario_csv`) comprueban además `es_administrador_plataforma` (403 si no).

- Registro (migración `crm/0082_consumo_ia_por_usuario`, solo AddField/AddIndex, sin migrar datos): `ConsumoTokenIA`
  suma `usuario` (FK, SET_NULL), `ventana` (ruta sin parámetros, 200), `accion` (código corto, 60; por defecto el
  `origen`), `costo_usd` (congelado al guardar), `unidad` ('tokens', 'imagen', 'segundo') y `unidades`; índice
  (`usuario`, `fecha`).
- `ConsumoTokenIA.save()` (solo al crear) completa usuario y ventana desde la petición en curso
  (`core.custom_middleware.get_current_request`) cuando no vienen dados: usuario autenticado y `request.path`. Sin
  petición (cron, webhook, hilo aparte) el usuario queda vacío y se muestra «Sistema». No hace consultas extra (el
  usuario ya está en la petición; los precios salen de la caché de 60 s de `costos_ia`) y nunca lanza: si algo falla
  el consumo se guarda igual. `bulk_create` y `update()` no pasan por aquí.
- Costo congelado: `costos_ia.costo_desde_consumo`. Imágenes y video se cobran por unidad con
  `costos_ia.PRECIOS_USD_POR_UNIDAD` (editable: image-01 0,0035/imagen, H3 0,08/0,04/0,06 por segundo, Hailuo 0,045/s
  estimado, Gemini Flash Image 0,039/imagen); una fila exacta del modelo en `PrecioModeloIA` manda (por tokens
  equivalentes, 1 unidad = 1.000 tokens de salida). Registran unidades `agents_ai/generacion_imagen.registrar_consumo`
  (`generar_imagen`), `agents_ai/generacion_video.registrar_consumo` y `whatsapp/reel_clip._registrar_consumo`
  (`generar_video`). No hay generación de imágenes con Gemini en el código: solo su precio.
- Pantalla (pedido del dueño: «por fechas, por acción, por usuario, ver en tiempo real, ver por hoy cuántos tokens y
  cuánto en dinero»):
  - Períodos rápidos Hoy (por defecto) · Ayer · 7 días · 30 días · Este mes · Mes anterior · Rango (desde/hasta; compartido con «Uso y costos» por la URL). «Hoy» es desde la
    medianoche local del servidor (`TIME_ZONE` America/Guayaquil; el proyecto no usa `USE_TZ`).
  - Franja fija «Hoy» arriba, aunque se mire otro período: tokens, llamadas y US$ desde las 00:00 y 24 barras por hora
    (HTML y CSS, alto en 20 niveles `.cia-pu-n0`…`n20`, tokens y US$ de cada hora en el `title`). Usa los filtros que no
    son de fecha.
  - Totales del período con números grandes en monoespaciada: llamadas, tokens de entrada, de salida (y total) y US$.
  - Filtros usuario (más «Sistema» y «Sin dato»), acción u origen, ventana (contiene), marca y modelo (contiene); se
    aplican al cambiar, sin botón. Cambiar de período recarga también el formulario (la lista de usuarios es la del
    período).
  - «En vivo» (activo por defecto cuando el período incluye hoy): cada 15 s (`consumo_usuarios.REFRESCO_SEG`) pide
    `action=consumo_por_usuario_vivo`, que devuelve solo los resultados (no el formulario, para no pisar lo que se
    escribe) en 4 consultas; se pausa si la pestaña del navegador o la del Centro no está visible y muestra «Actualizado
    hace X s».
  - Tabla por usuario (llamadas, tokens de entrada y salida, US$) con
  «Ver llamadas», y detalle paginado de 50 (fecha, usuario y marca, ventana, acción, modelo, tokens o unidades, US$),
  sin textos del prompt ni de la respuesta. Las filas anteriores a la migración (sin usuario y sin acción) salen como
  «Sin dato» y su costo se calcula con los precios de hoy, marcado «estimado».
- Consultas: carga completa 6 (agregado por usuario y modelo, horas de hoy, total y página del detalle, usuarios del
  período, marcas); refresco en vivo 4 (sin los selectores). No crecen con la cantidad de usuarios. Índices usados:
  `fecha` y (`usuario`, `fecha`).
- CSV del detalle filtrado (hasta 50.000 filas, UTF-8 con BOM, celdas que empiezan con = + - @ neutralizadas), por
  POST con CSRF; cada exportación deja registro con `log`.
- Archivos: `crm/consumo_usuarios.py`, `crm/view_centro_ia_uso.py`, `crm/templates/crm/centro_ia/_consumo_usuarios.html`
  (formulario) y `_consumo_usuarios_resultados.html` (lo que se refresca),
  `static/js/crm/centro_ia_consumo_usuarios.js`, `static/css/crm/centro_ia.css` (`.cia-pu-*`).

## Alertas de consumo (`crm/view_centro_ia_uso.py`)

- Una tarjeta por clave activa (hasta 200) con umbral diario y mensual, consumo de hoy y del mes, último aviso y los
  administradores a quienes avisar (superusuarios o grupo Administrador activos).
- Guarda con `action=guardar_alerta` sobre `AlertaConsumoIA`. Validación: enteros de 0 a 10.000.000.000; el mensual no puede
  ser menor que el diario; con algún umbral, al menos un destinatario válido; la clave debe existir y estar activa.
  Cada guardado deja registro con `log`.
- Quien envía los avisos sigue siendo `crm/alertas_consumo.py` (una vez por día y umbral, notificación interna).

## Corrección en la plantilla

`crm/templates/crm/centro_ia/index.html` tenía un `</div>` de menos en el modal "Conocimiento de", así que el panel de
Optimización quedaba dentro del modal y nunca se veía. Se cerró el modal y los paneles nuevos y el de Optimización
viven dentro de `.tab-content`.

## Pruebas

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py crm.test_uso_alertas
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py crm.test_consumo_por_usuario
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py crm.test_equipos_marca_motor

## «Llamadas y trazas» paginadas (2026-12-10)

La pestaña mostraba las últimas 50 llamadas del período sin forma de ver las anteriores. Ahora `uso_ia.llamadas(periodo,
pagina)` entrega la página (COUNT + LIMIT de a `LIMITE_LLAMADAS`, con el paginador del sistema `core.funciones.paginador`
y el parámetro `pagina`) en `crm/centro_ia/_uso_llamadas.html`, que incluye `paginacion.html` arriba y abajo dentro de
`.cia-uso-llamadas-paginas`; `centro_ia_uso.js?v1.4` toma el clic en sus enlaces, pide la acción `uso_llamadas` con el
mismo período y la página del enlace y reemplaza solo la lista. Los desgloses por modelo, clave, cliente, marca y usuario siguen siendo
rankings agregados en la base con «y N más».
