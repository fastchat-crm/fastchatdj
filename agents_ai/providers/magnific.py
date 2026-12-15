"""Magnific (antes Freepik): imágenes con FLUX.2 [pro], video con Kling 2.6 Pro y música con Google Lyria, por su API
asíncrona.

Documentación leída el 2026-12-09:
- Autenticación: cabecera `x-magnific-api-key` (https://docs.magnific.com/authentication).
- Imagen: `POST /v1/ai/text-to-image/flux-2-pro` y `GET /v1/ai/text-to-image/flux-2-pro/{task-id}`
  (https://docs.magnific.com/api-reference/text-to-image/post-flux-2-pro y .../get-flux-2-pro-task). Con `input_image`
  (base64, JPEG/PNG/WebP) la misma tarea edita esa imagen (leído el 2026-12-10). Acepta hasta 4 imágenes de referencia:
  `input_image`, `input_image_2`, `input_image_3` e `input_image_4` (misma página, leída el 2026-12-10).
- Video: `POST /v1/ai/image-to-video/kling-v2-6-pro` (texto o imagen) y `GET /v1/ai/image-to-video/kling-v2-6/{task-id}`
  (https://docs.magnific.com/api-reference/image-to-video/kling-v2-6-pro y .../kling-v2-6/task-by-id).
- Música: `POST /v1/ai/music-generation/google-lyria` y `GET /v1/ai/music-generation/google-lyria/{task-id}`
  (https://docs.magnific.com/api-reference/music-generation/google-lyria/overview, .../generate y .../task-by-id, leídos
  el 2026-12-10): `prompt` (1 a 2500 caracteres), `negative_prompt` y `seed` opcionales; cada tarea da una sola pista
  instrumental de 30 s fija (no hay parámetro de duración). El formato del audio no está documentado: quien llama lo
  convierte. La página de ElevenLabs (`/v1/ai/music-generation`) que lista `llms.txt` responde «Page Not Found» ese día.
  Precio: la API descuenta créditos (https://docs.magnific.com/pricing) pero no publica cuántos por pista.
- Cambio de cámara: `POST /v1/ai/image-change-camera` y `GET /v1/ai/image-change-camera/{task-id}`
  (https://docs.magnific.com/api-reference/image-change-camera/overview.md y .../change-camera.md, leídos el 2026-12-15):
  `image` es una URL https pública (no acepta base64), `horizontal_angle` 0 a 360 (0 frente, 90 derecha, 180 atrás, 270
  izquierda), `vertical_angle` -30 a 90 (0 a la altura de los ojos), `zoom` 0 a 10 (0 plano abierto, 10 detalle), `seed`
  (mínimo 1) y `output_format` png o jpeg. Precio sin publicar: ver `crm/costos_ia.PRECIOS_POR_CONFIRMAR`.
- Edición con texto: `POST /v1/ai/text-to-image/seedream-v4-5-edit` y `GET .../seedream-v4-5-edit/{task-id}`
  (https://docs.magnific.com/api-reference/text-to-image/post-seedream-v4-5-edit.md, leído el 2026-12-15): `prompt` (hasta 4096
  caracteres), `reference_images` (1 a 5, base64 o URL pública, mínimo 256×256, hasta 10 MB, JPG o PNG), `aspect_ratio`
  (`square_1_1`, `widescreen_16_9`, `social_story_9_16`, `portrait_2_3`, `traditional_3_4`, `standard_3_2`, `classic_4_3`,
  `cinematic_21_9`), `seed` (0 a 4294967295) y `enable_safety_checker`. Precio sin publicar: `PRECIOS_POR_CONFIRMAR`.
- Video con referencias: `POST /v1/ai/video/seedance-2-5-pro-{480p|720p|1080p}` y `GET .../seedance-2-5-pro-{res}/{task-id}`
  (https://docs.magnific.com/api-reference/video/seedance-2-5-pro/overview.md y .../generate-720p.md, leídos el 2026-12-16):
  `prompt` (hasta 40000 caracteres; cita las referencias como `@Image1`…), `reference_images` (hasta 30, URL pública o base64; no
  se puede combinar con `image`), `duration` (entero de 4 a 30 s), `aspect_ratio` (`social_story_9_16`, `widescreen_16_9`,
  `square_1_1`, `traditional_3_4`, `classic_4_3`, `film_horizontal_21_9`, `film_vertical_9_21`), `camera_fixed`, `camera_motion` (más
  de 50 presets: `pushIn`, `pullOut`, `orbitRight`, `panLeft`, `craneUp`, `handheld`…), `sound_effects` (por defecto true: audio
  nativo), `no_music`, `enable_safety_checker` y `output_format`. NO tiene semilla. La resolución se elige con el endpoint (aquí
  siempre 720p) y la URL del video vale 30 minutos. Precio sin publicar: `crm/costos_ia.PRECIOS_POR_CONFIRMAR`.
- Flujo: el POST devuelve `data.task_id` y `data.status` (CREATED, IN_PROGRESS, COMPLETED, FAILED); el GET devuelve
  además `data.generated`, una lista de URLs del resultado.

Garantías, las mismas que en `agents_ai/generacion_imagen.py`:
- Solo habla con `api.magnific.com` por https, sin redirecciones y con tiempos de espera.
- Descarga el resultado solo de https de un dominio de `SUFIJOS_RESULTADO`, con tope de bytes; un host distinto deja en el
  log solo el host (nunca la URL completa, que lleva su firma).
- La clave nunca aparece en logs ni en los mensajes de error.
La clase `MagnificProvider` solo registra el proveedor: Magnific no responde chats ni hace embeddings.
"""
import base64
import logging
import re
import time
from urllib.parse import quote, urlsplit

import requests

from .autorizacion import exigir_clave
from .base import BaseProvider

logger = logging.getLogger(__name__)

PROVEEDOR_MAGNIFIC = 10
URL_API = 'https://api.magnific.com/v1/ai'
HOST_API = 'api.magnific.com'
CABECERA_CLAVE = 'x-magnific-api-key'
PREFIJO_MODELO = 'magnific-'
MODELO_IMAGEN = 'magnific-flux-2-pro'
MODELO_VIDEO = 'magnific-kling-v2-6-pro'
MODELO_MUSICA = 'magnific-google-lyria'
MODELO_CAMARA = 'magnific-change-camera'
MODELO_EDICION = 'magnific-seedream-v4-5-edit'
MODELO_SEEDANCE = 'magnific-seedance-2-5-pro'
MODELO_EFECTO = 'magnific-sound-effects'
MODELO_VOZ = 'magnific-elevenlabs-voiceover'
MODELO_VFX = 'magnific-vfx'
RUTAS = {
    MODELO_IMAGEN: ('text-to-image/flux-2-pro', 'text-to-image/flux-2-pro'),
    MODELO_VIDEO: ('image-to-video/kling-v2-6-pro', 'image-to-video/kling-v2-6'),
    MODELO_MUSICA: ('music-generation/google-lyria', 'music-generation/google-lyria'),
    MODELO_CAMARA: ('image-change-camera', 'image-change-camera'),
    MODELO_EDICION: ('text-to-image/seedream-v4-5-edit', 'text-to-image/seedream-v4-5-edit'),
    MODELO_SEEDANCE: ('video/seedance-2-5-pro-720p', 'video/seedance-2-5-pro-720p'),
    MODELO_EFECTO: ('sound-effects', 'sound-effects'),
    MODELO_VOZ: ('voiceover', 'voiceover'),
    MODELO_VFX: ('video/vfx', 'video/vfx'),
}
USO_MODELO = {MODELO_IMAGEN: 'imagenes', MODELO_VIDEO: 'video', MODELO_MUSICA: 'video', MODELO_CAMARA: 'imagenes',
              MODELO_EDICION: 'imagenes', MODELO_SEEDANCE: 'video', MODELO_EFECTO: 'video', MODELO_VOZ: 'video', MODELO_VFX: 'video'}
MAX_IMAGENES_ENTRADA = 4
CAMPOS_IMAGEN_ENTRADA = ('input_image', 'input_image_2', 'input_image_3', 'input_image_4')
SEGUNDOS_MUSICA = 30
SEGUNDOS_EFECTO = (0.5, 22)
VELOCIDAD_VOZ = (0.7, 1.2)
MAX_CARACTERES_VOZ = 40000
RE_VOZ = re.compile(r'^[A-Za-z0-9]{10,40}$')
ESPERA_MUSICA_SEG = 150
SUFIJOS_RESULTADO = ('freepik.com', 'magnific.com', 'magnific.ai')
TAMANOS = {
    '1:1': (1024, 1024), '16:9': (1440, 816), '9:16': (816, 1440), '4:3': (1280, 960), '3:4': (960, 1280),
    '3:2': (1440, 960), '2:3': (960, 1440), '21:9': (1440, 624), '4:5': (1024, 1280),
}
PROPORCION_VIDEO = {'16:9': 'widescreen_16_9', '9:16': 'social_story_9_16', '1:1': 'square_1_1'}
DURACIONES_VIDEO = (5, 10)
MAX_PROMPT = 2500
TIEMPO_ESPERA = (10, 60)
ESPERA_IMAGEN_SEG = 150
PAUSA_CONSULTA_SEG = 3
MAX_BYTES_RESULTADO = 10 * 1024 * 1024
ID_VALIDO = re.compile(r'^[A-Za-z0-9_.-]{1,120}$')
EN_CURSO = ('CREATED', 'IN_PROGRESS')
CATEGORIA_POR_HTTP = {400: 'parametros', 401: 'autenticacion', 402: 'saldo', 403: 'autenticacion', 422: 'parametros',
                      429: 'cuota'}


class ErrorMagnific(Exception):
    """Fallo de Magnific. `categoria` usa las mismas palabras que `ErrorImagen` y `ErrorVideo` para que quien llama la
    traduzca a su propio error; `codigo` es el HTTP o None."""

    def __init__(self, categoria, codigo=None):
        self.categoria, self.codigo = categoria, codigo
        super().__init__(categoria)


def es_modelo_magnific(modelo):
    return (modelo or '').strip().startswith(PREFIJO_MODELO)


def es_de_magnific(clave):
    return getattr(clave, 'proveedor', None) == PROVEEDOR_MAGNIFIC


def resultado_permitido(enlace):
    """True si `enlace` es https de un dominio de `SUFIJOS_RESULTADO`. Otro host solo deja el host en el log."""
    try:
        partes = urlsplit(enlace)
        servidor = (partes.hostname or '').lower()
    except ValueError:
        return False
    if partes.scheme != 'https' or len(enlace) > 2000 or partes.username is not None or not servidor:
        return False
    if any(servidor == s or servidor.endswith('.' + s) for s in SUFIJOS_RESULTADO):
        return True
    logger.warning('Magnific: el resultado viene de un host que no está en SUFIJOS_RESULTADO: %s', servidor)
    return False


def _pedir(metodo, apikey, ruta, uso, **extra):
    """JSON de la respuesta de la API. Pasa por el control único (`exigir_clave`) con `uso`. Lanza ErrorMagnific con la
    categoría del HTTP; nunca el texto crudo."""
    exigir_clave(apikey, uso=uso)
    try:
        respuesta = requests.request(metodo, f'{URL_API}/{ruta}', timeout=TIEMPO_ESPERA, allow_redirects=False,
                                     headers={CABECERA_CLAVE: apikey, 'Accept': 'application/json'}, **extra)
    except requests.RequestException:
        raise ErrorMagnific('conexion') from None
    http = respuesta.status_code
    if http != 200:
        raise ErrorMagnific(CATEGORIA_POR_HTTP.get(http, 'error'), http)
    try:
        datos = respuesta.json()
    except ValueError:
        raise ErrorMagnific('respuesta') from None
    data = datos.get('data') if isinstance(datos, dict) else None
    if not isinstance(data, dict):
        raise ErrorMagnific('respuesta')
    return data


def crear_tarea(apikey, modelo, cuerpo, uso=None):
    """Crea la tarea de `modelo` y devuelve su id. `uso` cambia el de `USO_MODELO` (la música puede ir con la clave de
    imágenes)."""
    if modelo not in RUTAS:
        raise ErrorMagnific('configuracion')
    data = _pedir('POST', apikey, RUTAS[modelo][0], uso or USO_MODELO[modelo], json=cuerpo)
    tarea = str(data.get('task_id') or '').strip()
    if not ID_VALIDO.match(tarea):
        raise ErrorMagnific('respuesta')
    if str(data.get('status') or '').upper() == 'FAILED':
        raise ErrorMagnific('tarea')
    return tarea


def consultar_tarea(apikey, modelo, tarea):
    """('en_curso', []) mientras Magnific trabaja; ('listo', [URLs permitidas]) al terminar. FAILED -> 'tarea'."""
    if modelo not in RUTAS:
        raise ErrorMagnific('configuracion')
    if not ID_VALIDO.match(str(tarea)):
        raise ErrorMagnific('parametros')
    data = _pedir('GET', apikey, f'{RUTAS[modelo][1]}/{quote(str(tarea), safe="")}', 'consulta')
    estado = str(data.get('status') or '').strip().upper()
    if estado in EN_CURSO:
        return 'en_curso', []
    if estado == 'COMPLETED':
        generados = data.get('generated') if isinstance(data.get('generated'), list) else []
        return 'listo', [str(g).strip() for g in generados if isinstance(g, str) and resultado_permitido(str(g).strip())]
    if estado == 'FAILED':
        raise ErrorMagnific('tarea')
    raise ErrorMagnific('respuesta')


def descargar(enlace, apikey, maximo=None):
    """Bytes del resultado, solo de un dominio permitido y con tope de tamaño. La descarga no lleva la clave, pero pasa
    por el control con ella: solo descarga quien pudo pedir la tarea."""
    exigir_clave(apikey, uso='consulta')
    if not resultado_permitido(enlace):
        raise ErrorMagnific('respuesta')
    try:
        respuesta = requests.get(enlace, timeout=TIEMPO_ESPERA, allow_redirects=False, stream=True)
    except requests.RequestException:
        raise ErrorMagnific('conexion') from None
    try:
        if respuesta.status_code != 200:
            raise ErrorMagnific('respuesta', respuesta.status_code)
        crudo = respuesta.raw.read((maximo or MAX_BYTES_RESULTADO) + 1, decode_content=True)
    finally:
        respuesta.close()
    if not crudo or len(crudo) > (maximo or MAX_BYTES_RESULTADO):
        raise ErrorMagnific('respuesta')
    return crudo


def imagenes_de_entrada(imagen_entrada):
    """Lista de imágenes de entrada (bytes): una sola o una lista de hasta `MAX_IMAGENES_ENTRADA`."""
    if not imagen_entrada:
        return []
    lista = list(imagen_entrada) if isinstance(imagen_entrada, (list, tuple)) else [imagen_entrada]
    return [i for i in lista if i]


def cuerpo_imagen(prompt, proporcion, imagen_entrada=None):
    """Cuerpo de FLUX.2 Pro. Con `imagen_entrada` (JPEG, bytes, o una lista de hasta 4) la tarea edita esa imagen o
    combina esas referencias siguiendo el prompt (`input_image`, `input_image_2`… en base64,
    https://docs.magnific.com/api-reference/text-to-image/post-flux-2-pro)."""
    if proporcion not in TAMANOS:
        raise ErrorMagnific('parametros')
    ancho, alto = TAMANOS[proporcion]
    cuerpo = {'prompt': prompt[:MAX_PROMPT], 'width': ancho, 'height': alto, 'prompt_upsampling': False}
    entradas = imagenes_de_entrada(imagen_entrada)
    if len(entradas) > MAX_IMAGENES_ENTRADA or any(len(i) > MAX_BYTES_RESULTADO for i in entradas):
        raise ErrorMagnific('parametros')
    for campo, entrada in zip(CAMPOS_IMAGEN_ENTRADA, entradas):
        cuerpo[campo] = base64.b64encode(entrada).decode('ascii')
    return cuerpo


def imagen(apikey, prompt, proporcion, espera_seg=ESPERA_IMAGEN_SEG, dormir=time.sleep, imagen_entrada=None):
    """Bytes de una imagen: crea la tarea, consulta cada `PAUSA_CONSULTA_SEG` hasta `espera_seg` y descarga la primera
    URL. Con `imagen_entrada` edita esa imagen. Sin topes ni consumo: eso lo decide `agents_ai.generacion_imagen`."""
    tarea = crear_tarea(apikey, MODELO_IMAGEN, cuerpo_imagen(prompt, proporcion, imagen_entrada))
    limite = time.monotonic() + espera_seg
    while True:
        estado, enlaces = consultar_tarea(apikey, MODELO_IMAGEN, tarea)
        if estado == 'listo':
            if not enlaces:
                raise ErrorMagnific('respuesta')
            return descargar(enlaces[0], apikey)
        if time.monotonic() >= limite:
            raise ErrorMagnific('conexion')
        dormir(PAUSA_CONSULTA_SEG)


def duracion_video(segundos):
    """Duración que acepta Kling 2.6 Pro (5 o 10 s): la más cercana por arriba, con tope de 10."""
    return DURACIONES_VIDEO[0] if segundos <= DURACIONES_VIDEO[0] else DURACIONES_VIDEO[1]


RANGO_HORIZONTAL, RANGO_VERTICAL, RANGO_ZOOM = (0, 360), (-30, 90), (0, 10)


def cuerpo_camara(url_imagen, horizontal, vertical, zoom, semilla=None):
    """Cuerpo de Change Camera. `url_imagen` debe ser https público (Magnific la descarga); los tres controles son enteros
    dentro de su rango y `semilla` (mínimo 1) repite el resultado. Salida siempre JPEG."""
    try:
        partes = urlsplit(str(url_imagen or ''))
    except ValueError:
        raise ErrorMagnific('parametros') from None
    if partes.scheme != 'https' or not partes.hostname or len(str(url_imagen)) > 2000:
        raise ErrorMagnific('parametros')
    valores = []
    for valor, (minimo, maximo) in ((horizontal, RANGO_HORIZONTAL), (vertical, RANGO_VERTICAL), (zoom, RANGO_ZOOM)):
        if isinstance(valor, bool) or not isinstance(valor, int) or not minimo <= valor <= maximo:
            raise ErrorMagnific('parametros')
        valores.append(valor)
    cuerpo = {'image': str(url_imagen), 'horizontal_angle': valores[0], 'vertical_angle': valores[1], 'zoom': valores[2],
              'output_format': 'jpeg'}
    if semilla is not None:
        if isinstance(semilla, bool) or not isinstance(semilla, int) or semilla < 1:
            raise ErrorMagnific('parametros')
        cuerpo['seed'] = semilla
    return cuerpo


ASPECTOS_EDICION = {'square_1_1': 1.0, 'widescreen_16_9': 16 / 9, 'social_story_9_16': 9 / 16, 'portrait_2_3': 2 / 3,
                    'traditional_3_4': 3 / 4, 'standard_3_2': 3 / 2, 'classic_4_3': 4 / 3, 'cinematic_21_9': 21 / 9}
MAX_PROMPT_EDICION = 4096


def aspecto_mas_cercano(ancho, alto):
    """El `aspect_ratio` de Seedream más parecido a `ancho`×`alto`."""
    proporcion = (ancho / alto) if ancho and alto else 1.0
    return min(ASPECTOS_EDICION, key=lambda clave: abs(ASPECTOS_EDICION[clave] - proporcion))


def cuerpo_edicion(prompt, jpeg, aspecto='square_1_1', semilla=None):
    """Cuerpo de Seedream 4.5 Edit con la foto (JPEG, bytes, hasta 10 MB) como imagen de referencia en base64."""
    prompt = (prompt or '').strip()
    if not prompt or not jpeg or len(jpeg) > MAX_BYTES_RESULTADO or aspecto not in ASPECTOS_EDICION:
        raise ErrorMagnific('parametros')
    cuerpo = {'prompt': prompt[:MAX_PROMPT_EDICION], 'reference_images': [base64.b64encode(jpeg).decode('ascii')],
              'aspect_ratio': aspecto, 'enable_safety_checker': True}
    if semilla is not None:
        if isinstance(semilla, bool) or not isinstance(semilla, int) or not 0 <= semilla <= 4294967295:
            raise ErrorMagnific('parametros')
        cuerpo['seed'] = semilla
    return cuerpo


def cuerpo_video(prompt, segundos, proporcion='9:16', imagen_inicial=None):
    """Cuerpo de Kling 2.6 Pro. Con `imagen_inicial` (JPEG, bytes) el clip parte de esa imagen (`image` en base64,
    hasta 10 MB; https://docs.magnific.com/api-reference/image-to-video/kling-v2-6-pro, leído el 2026-12-10)."""
    cuerpo = {'prompt': prompt[:MAX_PROMPT], 'duration': str(duracion_video(segundos)),
              'aspect_ratio': PROPORCION_VIDEO.get(proporcion, PROPORCION_VIDEO['9:16']), 'generate_audio': False}
    if imagen_inicial:
        if len(imagen_inicial) > MAX_BYTES_RESULTADO:
            raise ErrorMagnific('parametros')
        cuerpo['image'] = base64.b64encode(imagen_inicial).decode('ascii')
    return cuerpo


ASPECTOS_SEEDANCE = {'9:16': 'social_story_9_16', '16:9': 'widescreen_16_9', '1:1': 'square_1_1', '4:5': 'traditional_3_4'}
CAMARAS_SEEDANCE = ('pushIn', 'pullOut', 'orbitRight', 'panLeft', 'panRight', 'craneUp', 'headTracking', 'handheld')
MAX_REFERENCIAS = 4
MAX_VIDEOS_REFERENCIA = 2
RE_URL_VIDEO = re.compile(r'^https://[^\s]{4,1900}$')
RANGO_DURACION_SEEDANCE = (4, 30)


def cuerpo_seedance(prompt, referencias, duracion, proporcion='9:16', camara='', sonido=False, videos=()):
    """Cuerpo de Seedance 2.5 Pro con las fotos del producto como `reference_images` (JPEG en bytes, de 1 a `MAX_REFERENCIAS`,
    hasta 10 MB cada una, en base64). `camara` es un preset de `CAMARAS_SEEDANCE` o '' para cámara fija (`camera_fixed`); con
    `sonido` genera audio nativo sin música (`no_music`). Sin semilla: la API no la tiene."""
    prompt = (prompt or '').strip()
    entradas = imagenes_de_entrada(referencias) if referencias else []
    videos = [str(v) for v in (videos or ())]
    minimo, maximo = RANGO_DURACION_SEEDANCE
    if (not prompt or not (1 <= len(entradas) <= MAX_REFERENCIAS or (not entradas and videos))
            or len(videos) > MAX_VIDEOS_REFERENCIA or any(not RE_URL_VIDEO.match(v) for v in videos) or any(len(i) > MAX_BYTES_RESULTADO for i in entradas)
            or isinstance(duracion, bool) or not isinstance(duracion, int) or not minimo <= duracion <= maximo
            or proporcion not in ASPECTOS_SEEDANCE or (camara and camara not in CAMARAS_SEEDANCE)):
        raise ErrorMagnific('parametros')
    cuerpo = {'prompt': prompt[:MAX_PROMPT], 'duration': duracion, 'aspect_ratio': ASPECTOS_SEEDANCE[proporcion], 'sound_effects': bool(sonido),
              'enable_safety_checker': True}
    if entradas:
        cuerpo['reference_images'] = [base64.b64encode(i).decode('ascii') for i in entradas]
    if videos:
        cuerpo['reference_videos'] = videos
    if sonido:
        cuerpo['no_music'] = True
    if camara:
        cuerpo['camera_motion'] = camara
    elif camara is not None:
        cuerpo['camera_fixed'] = True
    return cuerpo


def cuerpo_musica(prompt, evitar=''):
    """Cuerpo de Google Lyria: `prompt` (1 a 2500 caracteres) y, si viene, `negative_prompt`. Sin duración: la pista
    dura siempre `SEGUNDOS_MUSICA`."""
    prompt = (prompt or '').strip()
    if not prompt:
        raise ErrorMagnific('parametros')
    cuerpo = {'prompt': prompt[:MAX_PROMPT]}
    if (evitar or '').strip():
        cuerpo['negative_prompt'] = evitar.strip()[:MAX_PROMPT]
    return cuerpo


def musica(apikey, prompt, evitar='', uso='video', espera_seg=ESPERA_MUSICA_SEG, dormir=time.sleep):
    """Bytes de una pista instrumental de Google Lyria: crea la tarea, consulta cada `PAUSA_CONSULTA_SEG` hasta
    `espera_seg` y descarga la primera URL. Sin topes ni consumo: eso lo decide `whatsapp/musica_crear_ia.py`."""
    tarea = crear_tarea(apikey, MODELO_MUSICA, cuerpo_musica(prompt, evitar), uso=uso)
    limite = time.monotonic() + espera_seg
    while True:
        estado, enlaces = consultar_tarea(apikey, MODELO_MUSICA, tarea)
        if estado == 'listo':
            if not enlaces:
                raise ErrorMagnific('respuesta')
            return descargar(enlaces[0], apikey)
        if time.monotonic() >= limite:
            raise ErrorMagnific('conexion')
        dormir(PAUSA_CONSULTA_SEG)


def cuerpo_efecto(texto, segundos, bucle=False):
    """Cuerpo de Sound Effects (doc oficial https://docs.magnific.com/api-reference/sound-effects/post-sound-effects.md):
    `text` de 1 a 2500 caracteres, `duration_seconds` de 0,5 a 22 y `loop` (el efecto se repite sin cortes)."""
    texto = (texto or '').strip()
    minimo, maximo = SEGUNDOS_EFECTO
    if (not texto or isinstance(segundos, bool) or not isinstance(segundos, (int, float)) or not minimo <= segundos <= maximo):
        raise ErrorMagnific('parametros')
    return {'text': texto[:MAX_PROMPT], 'duration_seconds': segundos, 'loop': bool(bucle)}


FILTROS_VFX = (1, 2, 3, 4, 5, 6, 7, 8)
SEGUNDOS_MAX_VFX = 20


def cuerpo_vfx(url, filtro, fps=30):
    """Cuerpo de VFX (doc https://docs.magnific.com/api-reference/video/vfx/apply-effects.md): `video` es una URL https pública,
    `filter_type` un entero de 1 a 8 y `fps` de 1 a 60."""
    if (not RE_URL_VIDEO.match(str(url or '')) or isinstance(filtro, bool) or filtro not in FILTROS_VFX or isinstance(fps, bool)
            or not isinstance(fps, int) or not 1 <= fps <= 60):
        raise ErrorMagnific('parametros')
    return {'video': url, 'filter_type': filtro, 'fps': fps}


def cuerpo_voz(texto, voice_id, velocidad=1.0):
    """Cuerpo de Voiceover (ElevenLabs, doc https://docs.magnific.com/api-reference/voiceover/generate.md): `text` de 1 a 40000
    caracteres, `voice_id` de la biblioteca de ElevenLabs y `speed` de 0,7 a 1,2."""
    texto = (texto or '').strip()
    minimo, maximo = VELOCIDAD_VOZ
    if (not texto or len(texto) > MAX_CARACTERES_VOZ or not RE_VOZ.match(str(voice_id or '')) or isinstance(velocidad, bool)
            or not isinstance(velocidad, (int, float)) or not minimo <= velocidad <= maximo):
        raise ErrorMagnific('parametros')
    return {'text': texto, 'voice_id': voice_id, 'speed': velocidad}


def voz(apikey, texto, voice_id, velocidad=1.0, uso='video', espera_seg=ESPERA_MUSICA_SEG, dormir=time.sleep):
    """Bytes de una voz en off: crea la tarea, consulta cada `PAUSA_CONSULTA_SEG` hasta `espera_seg` y descarga la primera URL.
    Sin topes ni consumo: eso lo decide `whatsapp/musica_crear_ia.py`."""
    tarea = crear_tarea(apikey, MODELO_VOZ, cuerpo_voz(texto, voice_id, velocidad), uso=uso)
    limite = time.monotonic() + espera_seg
    while True:
        estado, enlaces = consultar_tarea(apikey, MODELO_VOZ, tarea)
        if estado == 'listo':
            if not enlaces:
                raise ErrorMagnific('respuesta')
            return descargar(enlaces[0], apikey)
        if time.monotonic() >= limite:
            raise ErrorMagnific('conexion')
        dormir(PAUSA_CONSULTA_SEG)


def efecto(apikey, texto, segundos, bucle=False, uso='video', espera_seg=ESPERA_MUSICA_SEG, dormir=time.sleep):
    """Bytes de un efecto de sonido: crea la tarea, consulta cada `PAUSA_CONSULTA_SEG` hasta `espera_seg` y descarga la
    primera URL. Sin topes ni consumo: eso lo decide `whatsapp/musica_crear_ia.py`."""
    tarea = crear_tarea(apikey, MODELO_EFECTO, cuerpo_efecto(texto, segundos, bucle), uso=uso)
    limite = time.monotonic() + espera_seg
    while True:
        estado, enlaces = consultar_tarea(apikey, MODELO_EFECTO, tarea)
        if estado == 'listo':
            if not enlaces:
                raise ErrorMagnific('respuesta')
            return descargar(enlaces[0], apikey)
        if time.monotonic() >= limite:
            raise ErrorMagnific('conexion')
        dormir(PAUSA_CONSULTA_SEG)


class MagnificProvider(BaseProvider):
    """Registro del proveedor 10. Magnific genera imágenes y video (`agents_ai.generacion_imagen` y
    `agents_ai.generacion_video`); no responde chats ni hace embeddings."""
    name = 'magnific'

    def default_model(self) -> str:
        return MODELO_IMAGEN

    def get_llm(self, apikey, model_name, max_output_tokens, temperature=0.1, base_url=None, razonamiento=True):
        raise NotImplementedError('Magnific solo genera imágenes y video: no responde chats.')

    def get_embeddings(self, apikey, base_url=None):
        raise NotImplementedError('Magnific no hace embeddings. Usa una clave de Gemini u OpenAI para el vectorstore.')

    def extract_tokens(self, ai_message):
        return 0, 0

    def list_models(self, api_key):
        return [(MODELO_IMAGEN, '[Magnific] FLUX.2 Pro — solo imágenes'),
                (MODELO_VIDEO, '[Magnific] Kling 2.6 Pro — solo video')]
