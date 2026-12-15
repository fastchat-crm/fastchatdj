# Precios por modelo y topes por cliente y por agente (Centro de IA, pestaña "Precios y topes")

Migración `crm/migrations/0070_preciomodeloia_topeconsumoia.py`: dos tablas nuevas y vacías (SQL y reversa en el `.sql` del
lote). Solo Administrador: `/crm/centro-ia/` es una pantalla administrativa y cada acción comprueba además
`es_administrador_plataforma`. Todo llega por POST con CSRF a `centro_ia_view` (`crm/view_centro_ia_precios.py`).

Desde el 2026-11-27 los precios se ven en Configurar IA › Modelos y precios (`/crm/centro-ia/modelos/`) y los topes en
Configurar IA › Parámetros y límites (`/crm/centro-ia/parametros/`): `precios_topes` acepta `parte` (`precios` o `topes`)
y cada parte vive en `_precios.html` y `_topes.html`. El Centro de IA completo sigue con las dos. Ver `perfiles.md` §15.3.

## Precios (`PrecioModeloIA`)

- USD por millón de tokens (entrada y salida, hasta 4 decimales, de 0 a 10.000), con marca "bajo suscripción" (cuenta 0).
- `crm/costos_ia.py` toma el precio de la base (caché de 60 s) por nombre exacto o prefijo más largo; si no hay fila o la
  lectura falla, usa la tabla fija `PRECIOS_USD_POR_MILLON` (fail-open). "Cargar precios actuales" copia esa tabla a la base.
- Quitar una fila (borrado lógico) devuelve ese modelo a la tabla fija. "Uso y costos" y el cotizador usan estos precios.

## Precios por unidad y enlaces oficiales (15-dic-2026)

Los modelos de `costos_ia.PRECIOS_USD_POR_UNIDAD` (imagen, segundo de video, pista de música, vista de Ángulos) se cobran por
unidad, no por token. En Modelos y precios, la tarjeta «Precios por unidad» lista cada uno con lo que se cobra («por imagen», «por
segundo de video», «por pista», «por vista»), un campo para escribir el precio en USD (la estimación va de sugerencia gris) y su
estado: **Por confirmar** (`PRECIOS_POR_CONFIRMAR` y sin precio propio), **Confirmado por ti** o **Precio de lista**.

- **Convención, sin campos nuevos:** el precio se guarda en la misma fila de `PrecioModeloIA` con `precio_entrada` = USD por
  UNIDAD DE PRESENTACIÓN (`costos_ia.PRESENTACION_UNIDAD`: la pista de Lyria dura 30 s fijos, se escribe por pista y se cuenta por
  segundo), `precio_salida` = 0. La unidad la da la tabla del código, no la base. Se guarda con la acción `guardar_precio` y el campo `precio` (solo
  administrador de la plataforma, valida de 0 a 10.000 USD y 4 decimales, `log()`); «Quitar» (`eliminar_precio`) vuelve a la estimación.
- `precio_por_unidad` lee primero la base (caché de 60 s, `limpiar_cache_precios` al guardar) y después la tabla fija;
  `costo_unidades` usa ese precio en los modelos de unidad. Una fila de un modelo de unidad nunca se lee como precio por millón
  (`_tarifa_en_base` la salta) y no sale en la tabla de precios por millón. Escribir el precio quita la marca «por confirmar».
- **Enlace oficial** (`costos_ia.ENLACES_PRECIOS`, por id de proveedor, revisados con curl el 2026-12-15, todos 200): Google
  `ai.google.dev/gemini-api/docs/pricing`, OpenAI `developers.openai.com/api/docs/pricing`, Anthropic
  `platform.claude.com/docs/en/about-claude/pricing`, DeepSeek `api-docs.deepseek.com/quick_start/pricing`, MiniMax
  `platform.minimax.io/docs/pricing/overview`, Magnific `docs.magnific.com/pricing`. Huawei MaaS no tiene página de precios propia
  verificable: va el calculador general de Huawei Cloud. Ollama (suscripción o local) no lleva enlace. El proveedor de cada modelo sale de
  sus claves reales (`ApiKeyIA`) y, sin clave, del prefijo del nombre. Cada fila de pago muestra «Ver precios oficiales»
  (pestaña nueva, `rel="noopener noreferrer"`), también el aviso «Falta el precio de este modelo».
- Pruebas: `crm/test_precios_unidad.py`.

## Topes por cliente y por agente (`TopeConsumoIA`)

- Un tope de TOKENS por día o por mes, de un cliente (perfil dueño: cuenta el consumo de sus agentes y de sus keys) o de un
  agente. No se repite el mismo ámbito y período entre topes activos (restricción en la base).
- Se aplican en `crm/topes_ia.evaluar_topes` igual que los globales: corte, paso a humano (`pasar_a_humano`), un aviso al
  administrador por período, y fail-open si el cálculo falla.
- Sin asesor disponible, el cliente recibe "En este momento no podemos responder automáticamente; un asesor te atenderá
  pronto." una sola vez por conversación y período (las reactivaciones del bot no la repiten; si el envío falla se reintenta).
- Buscador de cliente o agente: devuelve solo id y nombre (hasta 15), para administradores.

## Pruebas

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py crm.test_precios_topes
