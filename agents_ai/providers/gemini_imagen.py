"""Gemini (`gemini-2.5-flash-image`): edita una imagen con una foto de referencia y una instrucción, por la API REST
`models/<modelo>:generateContent`. Es el respaldo del cambio de ángulo del producto cuando Magnific no puede
(`agents_ai/generacion_camara.py`).

Garantías, las mismas que las de `magnific.py`: solo habla con `generativelanguage.googleapis.com` por https, sin
redirecciones, con tiempos de espera y con tope de bytes; la clave va en la cabecera `x-goog-api-key` y nunca aparece en
logs ni en los mensajes de error; lo recibido se valida con Pillow. Documentación: https://ai.google.dev/gemini-api/docs/image-generation
(edición con imagen y texto, `responseModalities` IMAGE).
"""
import base64
import binascii
import io
import logging
import re

import requests

from .autorizacion import exigir_clave

logger = logging.getLogger(__name__)

HOST = 'generativelanguage.googleapis.com'
URL_BASE = f'https://{HOST}/v1beta/models'
PROVEEDOR_GEMINI = 2
TIEMPO_ESPERA = (10, 120)
MAX_BYTES = 10 * 1024 * 1024
MAX_BYTES_RESPUESTA = 40 * 1024 * 1024
MAX_PROMPT = 2000
MODELO_VALIDO = re.compile(r'^gemini-[a-z0-9.\-]{1,60}$')
CATEGORIA_POR_HTTP = {400: 'parametros', 401: 'autenticacion', 403: 'autenticacion', 429: 'cuota'}


class ErrorGemini(Exception):
    """Fallo de Gemini con la misma `categoria` que `ErrorImagen`; nunca lleva la clave ni el texto crudo."""

    def __init__(self, categoria, codigo=None):
        self.categoria, self.codigo = categoria, codigo
        super().__init__(categoria)


def es_de_gemini(clave):
    return getattr(clave, 'proveedor', None) == PROVEEDOR_GEMINI and bool(MODELO_VALIDO.match(str(getattr(clave, 'modelo', ''))))


def editar_imagen(apikey, modelo, jpeg, prompt):
    """JPEG (bytes) de la imagen editada: manda la foto (`inline_data`) y la instrucción y lee la primera imagen de la
    respuesta. Lanza `ErrorGemini`."""
    from PIL import Image
    if not MODELO_VALIDO.match(str(modelo or '')) or not jpeg or len(jpeg) > MAX_BYTES or not str(prompt or '').strip():
        raise ErrorGemini('parametros')
    exigir_clave(apikey, uso='imagenes')
    cuerpo = {'contents': [{'parts': [{'text': str(prompt)[:MAX_PROMPT]},
                                      {'inline_data': {'mime_type': 'image/jpeg',
                                                       'data': base64.b64encode(jpeg).decode('ascii')}}]}],
              'generationConfig': {'responseModalities': ['IMAGE']}}
    try:
        respuesta = requests.post(f'{URL_BASE}/{modelo}:generateContent', json=cuerpo, timeout=TIEMPO_ESPERA,
                                  allow_redirects=False, headers={'x-goog-api-key': apikey}, stream=True)
    except requests.RequestException:
        raise ErrorGemini('conexion') from None
    try:
        if respuesta.status_code != 200:
            raise ErrorGemini(CATEGORIA_POR_HTTP.get(respuesta.status_code, 'error'), respuesta.status_code)
        crudo = respuesta.raw.read(MAX_BYTES_RESPUESTA + 1, decode_content=True)
    finally:
        respuesta.close()
    if len(crudo) > MAX_BYTES_RESPUESTA:
        raise ErrorGemini('respuesta')
    import json
    try:
        datos = json.loads(crudo)
    except ValueError:
        raise ErrorGemini('respuesta') from None
    partes = []
    for candidato in (datos.get('candidates') or []) if isinstance(datos, dict) else []:
        contenido = candidato.get('content') if isinstance(candidato, dict) else None
        partes += (contenido.get('parts') or []) if isinstance(contenido, dict) else []
    for parte in partes:
        entrada = parte.get('inlineData') or parte.get('inline_data') if isinstance(parte, dict) else None
        if isinstance(entrada, dict) and entrada.get('data'):
            try:
                imagen = base64.b64decode(entrada['data'], validate=True)
                with Image.open(io.BytesIO(imagen)) as abierta:
                    abierta.verify()
                with Image.open(io.BytesIO(imagen)) as abierta:
                    salida = io.BytesIO()
                    abierta.convert('RGB').save(salida, format='JPEG', quality=92)
            except (binascii.Error, ValueError, OSError):
                raise ErrorGemini('respuesta') from None
            return salida.getvalue()
    raise ErrorGemini('contenido' if partes else 'respuesta')
