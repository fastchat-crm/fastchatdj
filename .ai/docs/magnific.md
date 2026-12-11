# Magnific (antes Freepik): imágenes y video

Pedido del dueño (2026-12-09): «registremos la key de Magnific entre los servicios; es para generar imagen y generar
videos en nuestro sistema». Magnific es el proveedor **10** de `crm.models.PROVEEDOR_CHOICES` y funciona como MiniMax:
una clave global por modelo, elegible como clave de imágenes o de video de la plataforma (Centro de IA › Claves y
`crm/claves_defecto.py`). No responde chats ni hace embeddings.

## Modelos

| Modelo del catálogo | Qué hace | API de Magnific |
|---|---|---|
| `magnific-flux-2-pro` | Imágenes (FLUX.2 [pro], 256–1440 px); edita una imagen de entrada (`input_image` en base64, hasta 4) | `POST /v1/ai/text-to-image/flux-2-pro` · `GET /v1/ai/text-to-image/flux-2-pro/{task-id}` |
| `magnific-kling-v2-6-pro` | Video (Kling 2.6 Pro, 5 o 10 s, 9:16, 16:9 o 1:1, sin audio); también desde una imagen inicial (`image` en base64, hasta 10 MB). No edita video a video | `POST /v1/ai/image-to-video/kling-v2-6-pro` · `GET /v1/ai/image-to-video/kling-v2-6/{task-id}` |
| `magnific-google-lyria` (solo consumo; no es un modelo de clave) | Música instrumental de Google Lyria, una pista de 30 s fija por tarea (`prompt` de 1 a 2500, `negative_prompt`, `seed`); formato del audio sin documentar | `POST /v1/ai/music-generation/google-lyria` · `GET /v1/ai/music-generation/google-lyria/{task-id}` |

Capacidades en `crm/claves_defecto.CAPACIDADES_MODELO` (`imagenes` + `edita` / `video` + `video_desde_imagen`, desde el 2026-12-10); precios **estimados** en
`crm/costos_ia.PRECIOS_USD_POR_UNIDAD` (0,04 USD por imagen, 0,19 USD por segundo, estimado prudente; la página oficial de precios responde 403 y los terceros dan de 0,20 a 0,93 USD por clip de 5 s de Kling 2.6 Pro; el precio real de la cuenta está en el panel de Magnific): Magnific cobra en créditos según
el plan y no publica precio por unidad. Ajústalos a lo que descuente la cuenta.

## Cómo funciona

- Cliente: `agents_ai/providers/magnific.py`. Autenticación con la cabecera `x-magnific-api-key`. Flujo asíncrono: el
  POST devuelve `data.task_id` y `data.status` (`CREATED`, `IN_PROGRESS`, `COMPLETED`, `FAILED`); el GET devuelve
  además `data.generated`, una lista de URLs del resultado.
- Imágenes: `agents_ai.generacion_imagen.solicitar_imagenes` deriva a `_imagenes_magnific` si la clave es de Magnific.
  Cada imagen es una tarea: se consulta cada 3 s hasta 150 s, se descarga la primera URL (solo https de un dominio de
  `SUFIJOS_RESULTADO`: freepik.com, magnific.com, magnific.ai; sin redirecciones; tope de 10 MB) y se valida y
  re-codifica en JPEG como las de MiniMax. Las proporciones se traducen a píxeles (`magnific.TAMANOS`); 4:5 sale nativa
  (1024×1280), sin recorte. Topes, respaldos, permiso del cliente y consumo son los mismos de MiniMax.
- Video: `agents_ai.generacion_video.crear_tarea` / `consultar_tarea` derivan a Magnific con la misma firma que usan el
  Reel con clips (`whatsapp/reel_clip.py`) y la prueba de la clave (`crm/prueba_video.py`). La duración se ajusta a 5
  o 10 s (`magnific.duracion_video`) y el consumo se registra con esa duración real.
- Errores: `ErrorImagen` y `ErrorVideo` llevan el nombre del proveedor en su mensaje («Magnific rechazó la clave.»);
  nunca la clave ni el texto crudo de la API.
- Formulario de claves (`crm/forms.py`): con Magnific el modelo es obligatorio y debe empezar con `magnific-`; no usa
  Base URL; los modelos `magnific-` no se pueden elegir con otro proveedor. «Usar para» crea la clave hermana de video o
  de imágenes con la misma clave (`crm/view_centro_ia_usar_para.py`).
- Probar: una clave de imágenes genera una imagen de pago; una de video, un clip (`crm/prueba_video.py`).
- Varias referencias (2026-12-10): `cuerpo_imagen` acepta una lista de hasta 4 imágenes y las manda en `input_image`,
  `input_image_2`, `input_image_3` e `input_image_4` (la foto del producto en «Generar con IA»).
- Música (2026-12-10): `magnific.musica(apikey, prompt, evitar, uso)` crea la tarea de Google Lyria, consulta cada 3 s
  hasta 150 s y descarga la primera URL con los mismos controles. Usa la clave de Magnific que la plataforma tenga como
  clave de video o, si no, como clave de imágenes (`whatsapp/musica_crear_ia.clave_musica`); `uso` es el de esa
  función. La página de ElevenLabs (`/v1/ai/music-generation`) que lista `llms.txt` respondía «Page Not Found» y Lyria 3
  no tiene duración, por eso Google Lyria. Precio **sin confirmar**: 0,06 USD por pista (0,002 por segundo) en
  `crm/costos_ia.PRECIOS_USD_POR_UNIDAD`.

## Registrar la clave

La clave nunca va en un archivo: la pega el administrador en Centro de IA › Claves, o se registra con
`scripts/registrar_clave_magnific.py`, que la lee solo de la variable de entorno `MAGNIFIC_API_KEY` y muestra solo sus
últimos 4 caracteres:

```
MAGNIFIC_API_KEY='…' venv/bin/python scripts/registrar_clave_magnific.py --usar-para imagenes,video --probar
MAGNIFIC_API_KEY='…' venv/bin/python scripts/registrar_clave_magnific.py --usar-para imagenes,video --probar --aplicar
```

`--probar` consulta una tarea inexistente (no genera nada): 200 o 404 = la clave entra; 401/403 = rechazada.
Respaldo en `/home/fastchat/respaldos/clave_magnific/`; `--revertir RESPALDO` desactiva lo creado y vuelve las claves
por defecto anteriores.

## Migración

Agregar `(10, 'MAGNIFIC')` a `PROVEEDOR_CHOICES` y los dos modelos a `MODELOS_DISPONIBLES` cambia las `choices` de
`ApiKeyIA.proveedor` y `ApiKeyIA.modelo`: el desarrollador corre `makemigrations crm` y `migrate crm` (solo `AlterField`
de choices; no cambia columnas). El código funciona antes de aplicarla: las choices no cambian la base.

## Pendiente de confirmar con una clave real

- El dominio desde el que Magnific entrega los resultados (el ejemplo de su documentación usa `ai-statics.freepik.com`).
  Si es otro, el log dice «el resultado viene de un host que no está en SUFIJOS_RESULTADO: <host>» y hay que agregarlo.
- Que una tarea desconocida responda 404 con una clave válida (lo usa `--probar` del script).
- Precios reales en créditos de la cuenta (también el de la música de Google Lyria).
- El formato del audio que entrega Google Lyria (se convierte siempre a M4A con ffmpeg).
- Kling 2.6 Pro también anima una imagen (`image`, base64 o URL pública); aquí solo se usa texto a video.

## Documentación leída (2026-12-09)

- https://docs.magnific.com/llms.txt
- https://docs.magnific.com/authentication
- https://docs.magnific.com/ratelimits
- https://docs.magnific.com/api-reference/text-to-image/post-flux-2-pro
- https://docs.magnific.com/api-reference/text-to-image/get-flux-2-pro-task
- https://docs.magnific.com/api-reference/image-to-video/kling-v2-6-pro
- https://docs.magnific.com/api-reference/image-to-video/kling-v2-6/task-by-id

## Documentación leída (2026-12-10)

- https://docs.magnific.com/api-reference/text-to-image/post-flux-2-pro (`input_image` a `input_image_4`)
- https://docs.magnific.com/api-reference/music-generation/google-lyria/overview, .../generate y .../task-by-id
- https://docs.magnific.com/api-reference/music-generation/lyria-3/overview (sin duración ni negative prompt)
- https://docs.magnific.com/api-reference/sound-effects/post-sound-effects (`POST /v1/ai/sound-effects`, `duration_seconds`; no se usa)
- https://docs.magnific.com/pricing (créditos; no publica precio por pista)
