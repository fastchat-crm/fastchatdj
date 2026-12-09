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

- Fuente: `ConsumoTokenIA` agregado con `values().annotate()`; una consulta por dimensión (día y modelo, clave, cliente,
  marca, especialista), en total 5. Nunca se leen `prompt_full`, `respuesta_full`, `mensaje_usuario` ni `prompt_preview`.
- Período: 7, 30 o 90 días (otro valor cae a 30). Gráfico de barras de tokens por día con ApexCharts, que ya carga
  `base.html`; tablas por modelo (20), por clave (20), por cliente (50), por marca (50) y por especialista (20) con aviso
  de cuántas quedan fuera.
- Cliente = dueño del perfil de la clave (`ApiKeyIA.perfil.usuario`); las claves sin perfil salen como "Claves globales".
- Marca = `ConsumoTokenIA.perfil`, la marca a la que se le cuenta el contenido de Equipos de marca hecho con claves de la
  plataforma (nombre de empresa o, si falta, el del dueño); las filas sin marca no entran en esta tabla.
- Especialista = `ConsumoTokenIA.rol_experto`, con el cargo de la base inicial (`crm/equipos_marca_base.py`); incluye las
  pruebas del administrador.
- Costo estimado = `crm/costos_ia.costo_usd` (los modelos con suscripción fija cuentan 0). Equivalente de referencia =
  `costo_referencia_usd` (lo que costaría en un modelo de pago por token).
- La pestaña se carga al abrirla, por POST con CSRF a la misma URL (`action=uso_costos`), y devuelve HTML y la serie.
  Enlace a Trazas IA (`/whatsapp/trazas/`).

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
  - Períodos rápidos Hoy (por defecto) · Ayer · 7 días · 30 días · Este mes · Rango (desde/hasta). «Hoy» es desde la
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
