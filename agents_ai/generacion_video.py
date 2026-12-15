"""Video con MiniMax para la prueba de una clave de video (Configurar IA › Claves y proveedores), con la API v2 que
usan los modelos H3.

Es asíncrono: `crear_tarea` pide el clip (`POST /v2/video_generation`) y devuelve el id de la tarea; `consultar_tarea`
pregunta su estado (`GET /v2/query/video_generation/{id}`) y, al terminar, trae la URL del clip (caduca). Cada llamada
es corta: ninguna espera a que el video termine. Solo se soportan los modelos de `MODELOS_PRUEBA`; Hailuo usa otra API
(v1, por video) y no está integrado.
Garantías, las mismas que en `agents_ai/generacion_imagen.py`:
- Solo habla con hosts oficiales por https, sin redirecciones y con tiempos de espera cortos.
- No descarga el video: la URL que entrega MiniMax se muestra al administrador si es https de un dominio de MiniMax.
- La clave nunca aparece en logs ni en los mensajes de `ErrorVideo`.
- La prueba pide el clip más corto (`DURACION_PRUEBA`) a `RESOLUCION_PRUEBA` y sin audio; 1 segundo de video =
  `TOKENS_POR_SEGUNDO` tokens de salida, con `unidad='segundo'` y el precio por segundo de
  `crm/costos_ia.PRECIOS_USD_POR_UNIDAD` congelado en `costo_usd`, y solo se registra consumo si salió el video.
"""
import base64
import logging
import re
from urllib.parse import quote, urlsplit

import requests

from agents_ai.generacion_imagen import _a_entero, _url_base
from agents_ai.providers.autorizacion import SinPermisoDePlataforma, exigir_clave
from core.crypto import descifrado_fallido

logger = logging.getLogger(__name__)

MODELOS_PRUEBA = ('MiniMax-H3', 'MiniMax-H3-Lite', 'MiniMax-H3-Highspeed')
DURACION_PRUEBA = 4
RESOLUCION_PRUEBA = '768P'
PROMPT_PRUEBA_VIDEO = 'Una taza de café humeante sobre una mesa de madera, plano fijo'
MAX_PROMPT = 1500
MAX_BYTES_IMAGEN_INICIAL = 10 * 1024 * 1024
TIEMPO_ESPERA = (4, 8)
TOKENS_POR_SEGUNDO = 1000
ORIGEN_CONSUMO = 'otro'
SUFIJOS_ENLACE = ('minimax.io', 'minimaxi.com', 'minimax.chat', 'minimaxi.chat')
ID_VALIDO = re.compile(r'^[A-Za-z0-9_.-]{1,120}$')
CATEGORIA_POR_HTTP = {400: 'parametros', 401: 'autenticacion', 402: 'saldo', 422: 'contenido', 429: 'cuota',
                      500: 'error'}
CATEGORIA_POR_CODIGO = {2013: 'parametros', 1004: 'autenticacion', 1008: 'saldo', 1026: 'contenido', 1002: 'cuota',
                        1000: 'error'}
MENSAJES = {
    'cuota': '{p} pidió esperar: límite de uso alcanzado.',
    'autenticacion': '{p} rechazó la clave.',
    'saldo': 'La cuenta de {p} no tiene saldo.',
    'contenido': '{p} bloqueó el video por su política de contenido.',
    'parametros': '{p} rechazó los parámetros de la solicitud.',
    'configuracion': 'La clave no sirve para generar video.',
    'clave_no_descifrada': 'La clave no se pudo descifrar.',
    'sin_permiso': 'La IA de la plataforma no está disponible para esta cuenta ahora.',
    'conexion': 'No hubo respuesta de {p} (conexión o tiempo de espera).',
    'respuesta': '{p} devolvió una respuesta que no es válida.',
    'tarea': '{p} no pudo terminar el video.',
    'error': '{p} respondió con un error.',
}


class ErrorVideo(Exception):
    """Fallo de la generación. `categoria` y `codigo` (HTTP o de MiniMax) son seguros de mostrar; el mensaje nunca
    lleva la clave ni texto crudo del proveedor."""

    def __init__(self, categoria, codigo=None, proveedor='MiniMax'):
        self.categoria, self.codigo = categoria, codigo
        texto = MENSAJES.get(categoria, MENSAJES['error']).format(p=proveedor)
        super().__init__(texto + (f' (código {codigo})' if codigo else ''))


def soporta_prueba(modelo):
    from agents_ai.providers.magnific import MODELO_VIDEO
    return (modelo or '').strip() in MODELOS_PRUEBA + (MODELO_VIDEO,)


def tokens_de_video(segundos):
    from seguridad.models import ParametroSistema
    try:
        por_segundo = int(ParametroSistema.valor_de('ia_tokens_por_segundo_video', TOKENS_POR_SEGUNDO) or TOKENS_POR_SEGUNDO)
    except (TypeError, ValueError):
        por_segundo = TOKENS_POR_SEGUNDO
    return (por_segundo if por_segundo > 0 else TOKENS_POR_SEGUNDO) * int(segundos)


def segundos_de_prueba(modelo):
    """Segundos que dura el clip de prueba de `modelo`: Kling (Magnific) no hace clips de menos de 5 s."""
    from agents_ai.providers.magnific import MODELO_VIDEO, duracion_video
    return duracion_video(DURACION_PRUEBA) if (modelo or '').strip() == MODELO_VIDEO else DURACION_PRUEBA


def costo_estimado_usd(modelo, segundos=None):
    """Costo estimado en USD de un clip de `segundos` (por defecto, el de la prueba): con el precio por segundo de
    `crm.costos_ia.PRECIOS_USD_POR_UNIDAD` si el modelo lo tiene; si no, con la tarifa por tokens."""
    from crm import costos_ia
    segundos = segundos_de_prueba(modelo) if segundos is None else segundos
    por_segundo = costos_ia.precio_por_unidad(modelo, 'segundo')
    if por_segundo is not None:
        return por_segundo * segundos
    return costos_ia.costo_usd(modelo, 0, tokens_de_video(segundos))


def _base(clave):
    try:
        return _url_base(clave)[:-len('/v1')] + '/v2'
    except Exception:
        raise ErrorVideo('configuracion') from None


def _exigir_clave_de_video(clave):
    from agents_ai.providers.magnific import MODELO_VIDEO, es_de_magnific
    modelo = (getattr(clave, 'modelo', '') or '').strip()
    if es_de_magnific(clave):
        if modelo != MODELO_VIDEO:
            raise ErrorVideo('configuracion', proveedor='Magnific')
        return
    if getattr(clave, 'proveedor', None) != 9 or modelo not in MODELOS_PRUEBA:
        raise ErrorVideo('configuracion')


def _magnific(clave, accion, *args, modelo=None):
    """Llama `accion` del cliente de Magnific con los mismos controles de clave y permiso que MiniMax y traduce su
    error a `ErrorVideo`."""
    from agents_ai.providers import magnific
    if descifrado_fallido(clave.descripcion):
        raise ErrorVideo('clave_no_descifrada', proveedor='Magnific')
    try:
        exigir_clave(clave.descripcion, clave, uso='video' if accion is magnific.crear_tarea else 'consulta')
    except SinPermisoDePlataforma:
        raise ErrorVideo('sin_permiso', proveedor='Magnific') from None
    try:
        return accion(clave.descripcion, modelo or magnific.MODELO_VIDEO, *args)
    except magnific.ErrorMagnific as error:
        categoria = error.categoria if error.categoria in MENSAJES else 'error'
        raise ErrorVideo(categoria, error.codigo, proveedor='Magnific') from None


def _error_de(datos, http):
    """Categoría y código del fallo: manda el HTTP; si es 200 con un objeto `error`, su código de MiniMax."""
    error = datos.get('error') if isinstance(datos.get('error'), dict) else {}
    codigo = _a_entero(error.get('code') or error.get('status_code'))
    if http in CATEGORIA_POR_HTTP:
        return CATEGORIA_POR_HTTP[http], codigo or http
    if http != 200:
        return 'error', http
    if codigo:
        return CATEGORIA_POR_CODIGO.get(codigo, 'error'), codigo
    return None, None


def _pedir(metodo, clave, ruta, uso='video', **extra):
    if descifrado_fallido(clave.descripcion):
        raise ErrorVideo('clave_no_descifrada')
    try:
        exigir_clave(clave.descripcion, clave, uso=uso)
    except SinPermisoDePlataforma:
        raise ErrorVideo('sin_permiso') from None
    try:
        respuesta = requests.request(metodo, f'{_base(clave)}/{ruta}', timeout=TIEMPO_ESPERA, allow_redirects=False,
                                     headers={'Authorization': f'Bearer {clave.descripcion}'}, **extra)
    except requests.RequestException:
        raise ErrorVideo('conexion') from None
    try:
        datos = respuesta.json()
    except ValueError:
        datos = {}
    datos = datos if isinstance(datos, dict) else {}
    categoria, codigo = _error_de(datos, respuesta.status_code)
    if categoria:
        raise ErrorVideo(categoria, codigo)
    return datos


def crear_tarea(clave, prompt=PROMPT_PRUEBA_VIDEO, duracion=DURACION_PRUEBA, resolucion=RESOLUCION_PRUEBA,
                proporcion='9:16', imagen_inicial=None):
    """Pide el clip y devuelve el id de la tarea. Sin topes ni consumo: eso lo decide quien llama. Con Magnific
    (Kling 2.6 Pro) la duración se ajusta a 5 o 10 s (`magnific.duracion_video`), `resolucion` no aplica y
    `proporcion` elige 9:16, 16:9 o 1:1. `imagen_inicial` (JPEG, bytes) pide el clip a partir de esa imagen: solo con
    un modelo que tenga la capacidad 'video_desde_imagen' (MiniMax H3: `image_url` con `role=first_frame` en un data
    URI; Magnific: `image` en base64); si no, `ErrorVideo('parametros')`."""
    from agents_ai.providers.capacidades import video_desde_imagen
    _exigir_clave_de_video(clave)
    prompt = (prompt or '').strip()
    if not prompt or not isinstance(duracion, int) or isinstance(duracion, bool) or not 4 <= duracion <= 15:
        raise ErrorVideo('parametros')
    if imagen_inicial and not video_desde_imagen(getattr(clave, 'modelo', '')):
        raise ErrorVideo('parametros')
    from agents_ai.providers import magnific
    if magnific.es_de_magnific(clave):
        try:
            cuerpo = magnific.cuerpo_video(prompt, duracion, proporcion, imagen_inicial)
        except magnific.ErrorMagnific:
            raise ErrorVideo('parametros', proveedor='Magnific') from None
        return _magnific(clave, magnific.crear_tarea, cuerpo)
    contenido = [{'type': 'text', 'text': prompt[:MAX_PROMPT]}]
    if imagen_inicial:
        if len(imagen_inicial) > MAX_BYTES_IMAGEN_INICIAL:
            raise ErrorVideo('parametros')
        contenido.append({'type': 'image_url', 'role': 'first_frame', 'image_url': {
            'url': 'data:image/jpeg;base64,' + base64.b64encode(imagen_inicial).decode('ascii')}})
    datos = _pedir('POST', clave, 'video_generation', json={
        'model': clave.modelo, 'content': contenido, 'resolution': resolucion, 'duration': duracion,
        'generate_audio': False})
    tarea = str(datos.get('task_id') or '').strip()
    if not ID_VALIDO.match(tarea):
        raise ErrorVideo('respuesta')
    return tarea


def crear_tarea_referencias(clave, prompt, referencias, duracion, proporcion='9:16', camara='', sonido=False, videos=()):
    """«Video con tu producto»: pide a Seedance 2.5 Pro (Magnific, 720p) un clip con las fotos del producto como imágenes de
    referencia y la cámara elegida, y devuelve el id de la tarea (se consulta con `consultar_tarea(clave, id, modelo=
    magnific.MODELO_SEEDANCE)`). Solo con una clave de video de Magnific; sin topes ni consumo (los decide quien llama)."""
    from agents_ai.providers import magnific
    _exigir_clave_de_video(clave)
    if not magnific.es_de_magnific(clave):
        raise ErrorVideo('configuracion')
    try:
        cuerpo = magnific.cuerpo_seedance(prompt, referencias, duracion, proporcion, camara, sonido, videos)
    except magnific.ErrorMagnific:
        raise ErrorVideo('parametros', proveedor='Magnific') from None
    return _magnific(clave, magnific.crear_tarea, cuerpo, modelo=magnific.MODELO_SEEDANCE)


def crear_tarea_vfx(clave, url, filtro, fps=30):
    """«Efecto con IA»: aplica un efecto visual de VFX (Magnific) al video de la URL pública y devuelve el id de la tarea (se
    consulta con `consultar_tarea(clave, id, modelo=magnific.MODELO_VFX)`). Solo con una clave de video de Magnific."""
    from agents_ai.providers import magnific
    _exigir_clave_de_video(clave)
    if not magnific.es_de_magnific(clave):
        raise ErrorVideo('configuracion')
    try:
        cuerpo = magnific.cuerpo_vfx(url, filtro, fps)
    except magnific.ErrorMagnific:
        raise ErrorVideo('parametros', proveedor='Magnific') from None
    return _magnific(clave, magnific.crear_tarea, cuerpo, modelo=magnific.MODELO_VFX)


def _enlace_valido(enlace):
    """True si `enlace` es https de un dominio de MiniMax. Un https de otro host no se muestra y solo deja en el log
    el host (nunca la URL completa, que lleva su firma), para saber qué dominio agregar a `SUFIJOS_ENLACE`."""
    try:
        partes = urlsplit(enlace)
        servidor = (partes.hostname or '').lower()
    except ValueError:
        return False
    if partes.scheme != 'https' or len(enlace) > 2000 or partes.username is not None or not servidor:
        return False
    if any(servidor == s or servidor.endswith('.' + s) for s in SUFIJOS_ENLACE):
        return True
    logger.warning('Video MiniMax: la URL del clip es de un host que no está en SUFIJOS_ENLACE: %s', servidor)
    return False


def consultar_tarea(clave, tarea, modelo=None):
    """('en_curso', '') mientras MiniMax trabaja; ('listo', URL del clip o '') al terminar. Lanza `ErrorVideo('tarea')`
    si la tarea falló o se canceló. Con `modelo` (Seedance) consulta la tarea de ese modelo de Magnific."""
    _exigir_clave_de_video(clave)
    if not ID_VALIDO.match(str(tarea)):
        raise ErrorVideo('parametros')
    from agents_ai.providers import magnific
    if magnific.es_de_magnific(clave):
        estado, enlaces = _magnific(clave, magnific.consultar_tarea, str(tarea), modelo=modelo)
        return ('listo', enlaces[0] if enlaces else '') if estado == 'listo' else ('en_curso', '')
    datos = _pedir('GET', clave, f'query/video_generation/{quote(str(tarea), safe="")}', uso='consulta')
    ficha = datos.get('task') if isinstance(datos.get('task'), dict) else {}
    estado = str(ficha.get('status') or '').strip().lower()
    if estado in ('queued', 'running'):
        return 'en_curso', ''
    if estado == 'succeeded':
        contenido = ficha.get('content') if isinstance(ficha.get('content'), dict) else {}
        enlace = str(contenido.get('url') or '').strip()
        return 'listo', enlace if _enlace_valido(enlace) else ''
    if estado in ('failed', 'cancelled'):
        raise ErrorVideo('tarea')
    raise ErrorVideo('respuesta')


def registrar_consumo(clave, segundos=DURACION_PRUEBA, origen=ORIGEN_CONSUMO, prompt='', respuesta=''):
    """Consumo por segundo de video con su traza: el `prompt` enviado y la `respuesta` (tarea o enlace del clip)."""
    from crm.alertas_consumo import verificar_alerta_consumo
    from crm.models import ConsumoTokenIA
    from agents_ai.providers import magnific
    if magnific.es_de_magnific(clave):
        segundos = magnific.duracion_video(int(segundos))
    tokens = tokens_de_video(segundos)
    ConsumoTokenIA.objects.create(apikey=clave, tokens_entrada=0, tokens_salida=tokens, tokens_total=tokens,
                                  modelo=clave.modelo, origen=origen, accion='generar_video', unidad='segundo',
                                  unidades=int(segundos), prompt_preview=str(prompt or '')[:300],
                                  prompt_full=str(prompt or ''), respuesta_full=str(respuesta or ''))
    verificar_alerta_consumo(clave, tokens)
