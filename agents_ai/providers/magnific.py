"""Magnific (antes Freepik): imágenes con FLUX.2 [pro] y video con Kling 2.6 Pro, por su API asíncrona.

Documentación leída el 2026-12-09:
- Autenticación: cabecera `x-magnific-api-key` (https://docs.magnific.com/authentication).
- Imagen: `POST /v1/ai/text-to-image/flux-2-pro` y `GET /v1/ai/text-to-image/flux-2-pro/{task-id}`
  (https://docs.magnific.com/api-reference/text-to-image/post-flux-2-pro y .../get-flux-2-pro-task). Con `input_image`
  (base64, JPEG/PNG/WebP) la misma tarea edita esa imagen (leído el 2026-12-10).
- Video: `POST /v1/ai/image-to-video/kling-v2-6-pro` (texto o imagen) y `GET /v1/ai/image-to-video/kling-v2-6/{task-id}`
  (https://docs.magnific.com/api-reference/image-to-video/kling-v2-6-pro y .../kling-v2-6/task-by-id).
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
RUTAS = {
    MODELO_IMAGEN: ('text-to-image/flux-2-pro', 'text-to-image/flux-2-pro'),
    MODELO_VIDEO: ('image-to-video/kling-v2-6-pro', 'image-to-video/kling-v2-6'),
}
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


def crear_tarea(apikey, modelo, cuerpo):
    """Crea la tarea de `modelo` y devuelve su id."""
    if modelo not in RUTAS:
        raise ErrorMagnific('configuracion')
    data = _pedir('POST', apikey, RUTAS[modelo][0], 'video' if modelo == MODELO_VIDEO else 'imagenes', json=cuerpo)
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


def descargar(enlace, apikey):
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
        crudo = respuesta.raw.read(MAX_BYTES_RESULTADO + 1, decode_content=True)
    finally:
        respuesta.close()
    if not crudo or len(crudo) > MAX_BYTES_RESULTADO:
        raise ErrorMagnific('respuesta')
    return crudo


def cuerpo_imagen(prompt, proporcion, imagen_entrada=None):
    """Cuerpo de FLUX.2 Pro. Con `imagen_entrada` (JPEG, bytes) la tarea edita esa imagen siguiendo el prompt
    (`input_image` en base64, https://docs.magnific.com/api-reference/text-to-image/post-flux-2-pro)."""
    if proporcion not in TAMANOS:
        raise ErrorMagnific('parametros')
    ancho, alto = TAMANOS[proporcion]
    cuerpo = {'prompt': prompt[:MAX_PROMPT], 'width': ancho, 'height': alto, 'prompt_upsampling': False}
    if imagen_entrada:
        if len(imagen_entrada) > MAX_BYTES_RESULTADO:
            raise ErrorMagnific('parametros')
        cuerpo['input_image'] = base64.b64encode(imagen_entrada).decode('ascii')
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
