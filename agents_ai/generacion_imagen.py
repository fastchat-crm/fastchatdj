"""Generación de imágenes con MiniMax (`POST /v1/image_generation`, modelo `image-01`).

Punto de entrada: `generar_imagen(clave, prompt, proporcion) -> bytes` (JPEG). Lo usarán el Planificador y el equipo de
marca. Garantías:
- Pide siempre `response_format=base64`: nunca descarga URLs (sin SSRF).
- Solo habla con hosts oficiales por https, sin redirecciones y con tiempos de espera.
- Valida que lo recibido sea una imagen (Pillow), su tamaño en bytes y en píxeles, y la vuelve a codificar en JPEG.
- La clave nunca aparece en logs ni en los mensajes de `ErrorImagen`.
- Con `perfil_id` el consumo queda atribuido a ese cliente (`ConsumoTokenIA.perfil`), también con una key global.
- Respeta el tope de la key (y su respaldo, que también debe ser de imágenes) y los topes globales; solo registra
  consumo si salió una imagen: 1 imagen = `TOKENS_POR_IMAGEN` tokens de salida, con `unidad='imagen'` y el costo por
  imagen de `crm/costos_ia.PRECIOS_USD_POR_UNIDAD` congelado en `costo_usd`.
"""
import base64
import binascii
import io
import json
import logging
from urllib.parse import urlsplit

import requests

from agents_ai.providers.capacidades import es_modelo_imagen
from agents_ai.providers.autorizacion import SinPermisoDePlataforma, exigir_clave
from core.crypto import descifrado_fallido
from agents_ai.providers.minimax import HOSTS_MINIMAX, base_permitida

logger = logging.getLogger(__name__)

URL_OFICIAL = 'https://api.minimax.io/v1'
PROPORCIONES = ('1:1', '16:9', '4:3', '3:2', '2:3', '3:4', '9:16', '21:9')  # las de image-01; '4:5' se recorta de 3:4
MAX_PROMPT = 1500
MAX_N = 9
MAX_BYTES_IMAGEN = 10 * 1024 * 1024
MAX_BYTES_RESPUESTA = 40 * 1024 * 1024
MAX_LADO_PX = 2048
TIEMPO_ESPERA = (10, 180)
TOKENS_POR_IMAGEN = 1000
PARAMETRO_TOKENS_IMAGEN = 'ia_tokens_por_imagen'


def tokens_por_imagen():
    """Tokens que cuenta cada imagen para los topes: el parámetro `ia_tokens_por_imagen` (Parámetros y límites) o
    `TOKENS_POR_IMAGEN`. No es su costo en USD, que se guarda aparte."""
    from seguridad.models import ParametroSistema
    try:
        valor = int(ParametroSistema.valor_de(PARAMETRO_TOKENS_IMAGEN, TOKENS_POR_IMAGEN) or TOKENS_POR_IMAGEN)
        return valor if valor > 0 else TOKENS_POR_IMAGEN
    except (TypeError, ValueError):
        return TOKENS_POR_IMAGEN
ORIGEN_CONSUMO = 'contenido_imagen'
CATEGORIAS = {1002: 'cuota', 1004: 'autenticacion', 2049: 'autenticacion', 1008: 'saldo', 1026: 'contenido',
              2013: 'parametros'}
MENSAJES = {
    'cuota': '{p} pidió esperar: límite de uso alcanzado.',
    'autenticacion': '{p} rechazó la clave.',
    'saldo': 'La cuenta de {p} no tiene saldo.',
    'contenido': '{p} bloqueó la imagen por su política de contenido.',
    'parametros': '{p} rechazó los parámetros de la solicitud.',
    'tope': 'La key de imágenes llegó a su tope de consumo.',
    'configuracion': 'La key no sirve para generar imágenes.',
    'clave_no_descifrada': 'La clave no se pudo descifrar.',
    'sin_permiso': 'La IA de la plataforma no está disponible para esta cuenta ahora.',
    'conexion': 'No hubo respuesta de {p} (conexión o tiempo de espera).',
    'respuesta': '{p} devolvió una respuesta que no es una imagen válida.',
    'error': '{p} respondió con un error.',
}


class ErrorImagen(Exception):
    """Fallo de generación. `categoria` y `codigo` (HTTP o de MiniMax) son seguros de mostrar; el mensaje nunca lleva
    la clave ni texto crudo del proveedor."""

    def __init__(self, categoria, codigo=None, proveedor='MiniMax'):
        self.categoria, self.codigo = categoria, codigo
        texto = MENSAJES.get(categoria, MENSAJES['error']).format(p=proveedor)
        super().__init__(texto + (f' (código {codigo})' if codigo else ''))


def es_clave_de_imagenes(clave):
    """True si `clave` genera imágenes con un proveedor integrado aquí: MiniMax (image-01) o Magnific (FLUX.2 Pro)."""
    from agents_ai.providers.magnific import PROVEEDOR_MAGNIFIC
    return getattr(clave, 'proveedor', None) in (9, PROVEEDOR_MAGNIFIC) and es_modelo_imagen(getattr(clave, 'modelo', ''))


def edita_imagen(clave):
    """True si `clave` genera imágenes aquí y su modelo tiene la capacidad 'edita' (`crm/claves_defecto.CAPACIDADES_MODELO`):
    hoy Magnific FLUX.2 Pro (`input_image`). MiniMax image-01 solo acepta una referencia de personaje: con ella se genera
    una imagen nueva."""
    from agents_ai.providers.capacidades import permite_editar
    return es_clave_de_imagenes(clave) and permite_editar(getattr(clave, 'modelo', ''))


def _url_base(clave):
    base = (getattr(clave, 'base_url', '') or '').strip().rstrip('/')
    if base and not base_permitida(base):
        raise ErrorImagen('configuracion')
    base = base or URL_OFICIAL
    if not base.endswith('/v1'):
        base += '/v1'
    partes = urlsplit(base)
    if partes.scheme != 'https' or (partes.hostname or '').lower() not in HOSTS_MINIMAX:
        raise ErrorImagen('configuracion')
    return base


def _url_endpoint(clave):
    return _url_base(clave) + '/image_generation'


def _a_entero(valor):
    try:
        return int(str(valor).strip() or 0)
    except (TypeError, ValueError):
        return 0


def _recortar_a_4_5(img):
    """Recorte al centro a 4:5 (ancho/alto = 0,8) de una imagen 3:4, que es lo más cercano que pide `image-01`."""
    ancho, alto = img.size
    nuevo_alto = min(alto, ancho * 5 // 4)
    arriba = (alto - nuevo_alto) // 2
    return img.crop((0, arriba, ancho, arriba + nuevo_alto))


def _validar_jpeg(datos_b64, recortar_4_5=False):
    from PIL import Image
    if not isinstance(datos_b64, str) or len(datos_b64) > MAX_BYTES_IMAGEN * 4 // 3 + 8:
        raise ErrorImagen('respuesta')
    try:
        crudo = base64.b64decode(datos_b64, validate=True)
    except (binascii.Error, ValueError):
        raise ErrorImagen('respuesta') from None
    if not crudo or len(crudo) > MAX_BYTES_IMAGEN:
        raise ErrorImagen('respuesta')
    try:
        with Image.open(io.BytesIO(crudo)) as img:
            if img.format not in ('JPEG', 'PNG', 'WEBP') or max(img.size) > MAX_LADO_PX:
                raise ErrorImagen('respuesta')
            img.verify()
        with Image.open(io.BytesIO(crudo)) as img:
            salida = io.BytesIO()
            final = img.convert('RGB')
            if recortar_4_5:
                final = _recortar_a_4_5(final)
            final.save(salida, format='JPEG', quality=92)  # sin metadatos
    except ErrorImagen:
        raise
    except Exception:
        raise ErrorImagen('respuesta') from None
    return salida.getvalue()


def _leer_cuerpo(respuesta):
    """JSON de la respuesta o {} si no se puede leer, con tope de tamaño."""
    try:
        crudo = respuesta.raw.read(MAX_BYTES_RESPUESTA + 1, decode_content=True)
        if len(crudo) > MAX_BYTES_RESPUESTA:
            raise ErrorImagen('respuesta')
        datos = json.loads(crudo)
        return datos if isinstance(datos, dict) else {}
    except ErrorImagen:
        raise
    except Exception:
        return {}


def solicitar_imagenes(clave, prompt, proporcion='1:1', n=1, imagen_entrada=None):
    """Una llamada a MiniMax, sin topes ni consumo (la usa también la prueba del script). Devuelve una lista de
    JPEG (bytes), de 1 a 9. `4:5` pide 3:4 y recorta al centro; las demás proporciones son las de `image-01`. Con una
    clave de Magnific cada imagen es una tarea de FLUX.2 Pro (`_imagenes_magnific`). `imagen_entrada` (JPEG, bytes)
    pide editar esa imagen: solo con una clave que `edita_imagen`; con otra, `ErrorImagen('parametros')`."""
    if not es_clave_de_imagenes(clave):
        raise ErrorImagen('configuracion')
    if imagen_entrada and not edita_imagen(clave):
        raise ErrorImagen('parametros')
    from agents_ai.providers import magnific
    if magnific.es_de_magnific(clave):
        return _imagenes_magnific(clave, prompt, proporcion, n, imagen_entrada)
    prompt = (prompt or '').strip()
    if (not prompt or proporcion not in PROPORCIONES + ('4:5',) or not isinstance(n, int) or isinstance(n, bool)
            or not 1 <= n <= MAX_N):
        raise ErrorImagen('parametros')
    pedida = '3:4' if proporcion == '4:5' else proporcion
    cuerpo = {'model': clave.modelo, 'prompt': prompt[:MAX_PROMPT], 'aspect_ratio': pedida,
              'response_format': 'base64', 'n': n}
    if descifrado_fallido(clave.descripcion):
        raise ErrorImagen('clave_no_descifrada')
    try:
        exigir_clave(clave.descripcion, clave, uso='imagenes')
    except SinPermisoDePlataforma:
        raise ErrorImagen('sin_permiso') from None
    try:
        respuesta = requests.post(_url_endpoint(clave), json=cuerpo, timeout=TIEMPO_ESPERA, allow_redirects=False,
                                  headers={'Authorization': f'Bearer {clave.descripcion}'}, stream=True)
    except requests.RequestException:
        raise ErrorImagen('conexion') from None
    try:
        datos = _leer_cuerpo(respuesta)
    finally:
        respuesta.close()
    base = datos.get('base_resp') if isinstance(datos.get('base_resp'), dict) else {}
    codigo = _a_entero(base.get('status_code'))
    http = respuesta.status_code
    if codigo:  # el código de MiniMax manda, llegue con HTTP 200 o con otro
        raise ErrorImagen(CATEGORIAS.get(codigo, 'error'), codigo)
    if http != 200:
        raise ErrorImagen({401: 'autenticacion', 403: 'autenticacion', 429: 'cuota'}.get(http, 'error'), http)
    data = datos.get('data') if isinstance(datos.get('data'), dict) else {}
    meta = datos.get('metadata') if isinstance(datos.get('metadata'), dict) else {}
    imagenes = data.get('image_base64')
    imagenes = [i for i in imagenes if i] if isinstance(imagenes, list) else []
    if not imagenes:  # nunca se descargan `image_urls`
        raise ErrorImagen('contenido' if _a_entero(meta.get('failed_count')) else 'respuesta')
    return [_validar_jpeg(i, recortar_4_5=(proporcion == '4:5')) for i in imagenes[:n]]


def _imagenes_magnific(clave, prompt, proporcion='1:1', n=1, imagen_entrada=None):
    """Lista de JPEG (bytes) de Magnific: una tarea de FLUX.2 Pro por imagen, con su espera y su descarga
    (`agents_ai/providers/magnific.py`). Mismos controles de clave y de permiso que MiniMax."""
    from agents_ai.providers import magnific
    prompt = (prompt or '').strip()
    if (not prompt or proporcion not in magnific.TAMANOS or not isinstance(n, int) or isinstance(n, bool)
            or not 1 <= n <= MAX_N):
        raise ErrorImagen('parametros', proveedor='Magnific')
    if descifrado_fallido(clave.descripcion):
        raise ErrorImagen('clave_no_descifrada', proveedor='Magnific')
    try:
        exigir_clave(clave.descripcion, clave, uso='imagenes')
    except SinPermisoDePlataforma:
        raise ErrorImagen('sin_permiso', proveedor='Magnific') from None
    salida = []
    for _ in range(n):
        try:
            crudo = magnific.imagen(clave.descripcion, prompt, proporcion, imagen_entrada=imagen_entrada)
        except magnific.ErrorMagnific as error:
            categoria = 'error' if error.categoria == 'tarea' else error.categoria
            raise ErrorImagen(categoria if categoria in MENSAJES else 'error', error.codigo, proveedor='Magnific') from None
        try:
            salida.append(_validar_jpeg(base64.b64encode(crudo).decode('ascii')))
        except ErrorImagen:
            raise ErrorImagen('respuesta', proveedor='Magnific') from None
    return salida


def solicitar_imagen(clave, prompt, proporcion='1:1'):
    """Una imagen (JPEG, bytes). Ver `solicitar_imagenes`."""
    return solicitar_imagenes(clave, prompt, proporcion, 1)[0]


def _clave_con_cupo(clave):
    """`clave` o, si llegó a su tope, el primer respaldo que también sea de imágenes y tenga cupo."""
    from crm import topes_ia
    elegida = topes_ia.clave_disponible(clave)
    while elegida is not None and not es_clave_de_imagenes(elegida):
        elegida = topes_ia.clave_disponible(elegida.clave_respaldo) if elegida.clave_respaldo_id else None
    return elegida


def _traza_imagenes(imagenes):
    """Lo que respondió el proveedor, sin las imágenes: cuántas y su tamaño."""
    tamanos = ', '.join(f'{max(1, round(len(i) / 1024))} KB' for i in imagenes if isinstance(i, (bytes, bytearray)))
    return f'{len(imagenes)} imagen(es) JPEG' + (f': {tamanos}' if tamanos else '')


def registrar_consumo(clave, origen=ORIGEN_CONSUMO, imagenes=1, perfil_id=None, prompt='', respuesta='',
                      edicion=False):
    """Consumo por imagen con su traza: el `prompt` enviado y la `respuesta` resumida (nunca los bytes). Con
    `edicion` la acción es «Editar imagen»."""
    from crm.alertas_consumo import verificar_alerta_consumo
    from crm.models import ConsumoTokenIA
    tokens = tokens_por_imagen() * imagenes
    extra = {'perfil_id': perfil_id} if perfil_id and any(f.name == 'perfil' for f in ConsumoTokenIA._meta.fields) else {}
    ConsumoTokenIA.objects.create(apikey=clave, tokens_entrada=0, tokens_salida=tokens, tokens_total=tokens,
                                  modelo=clave.modelo, origen=origen,
                                  accion='editar_imagen' if edicion else 'generar_imagen', unidad='imagen',
                                  unidades=imagenes, prompt_preview=str(prompt or '')[:300],
                                  prompt_full=str(prompt or ''), respuesta_full=str(respuesta or ''), **extra)
    verificar_alerta_consumo(clave, tokens)


# Categoría de ErrorImagen -> clase del clasificador único (`crm/errores_ia.py`). Las demás (parámetros, configuración,
# tope) no son un fallo del proveedor y no tocan la clave.
CLASE_POR_CATEGORIA = {'autenticacion': 'credencial', 'saldo': 'cupo', 'cuota': 'ritmo', 'contenido': 'contenido',
                       'conexion': 'pasajero', 'respuesta': 'desconocido', 'error': 'desconocido'}


def _informar_error(clave, error, origen):
    """Pasa el fallo por `topes_ia.registrar_error_de_clave`, el único punto que decide sobre una clave: credencial ->
    desactivada, saldo -> en pausa, ritmo -> pausa corta. Nunca lleva la clave ni el texto crudo del proveedor."""
    clase = CLASE_POR_CATEGORIA.get(error.categoria)
    if clase is None:
        return
    try:
        from crm import topes_ia
        topes_ia.registrar_error_de_clave(clave, error, origen=origen, forzar=clase)
    except Exception:
        logger.exception('No se pudo registrar el error de imagen de la key %s', getattr(clave, 'id', '?'))


def _permiso_del_cliente(perfil_id):
    """El permiso de la IA de la plataforma del cliente para imágenes (`crm.ia_disponible.autorizar`, canal de
    contenido). Sin cliente no da ninguno: lo trae quien llama (el «Probar» del Administrador)."""
    import contextlib
    if not perfil_id:
        return contextlib.nullcontext()
    from crm import claves_defecto, ia_disponible
    return ia_disponible.autorizar(perfil_id, claves_defecto.IMAGENES, ia_disponible.CANAL_CONTENIDO)


def generar_imagenes(clave, prompt, proporcion='1:1', n=1, perfil_id=None, origen=ORIGEN_CONSUMO, imagen_entrada=None):
    """Lista de JPEG (bytes), de 1 a 9. Lanza `ErrorImagen`. `perfil_id` aplica además los topes de ese cliente y
    atribuye el consumo a ese cliente si la base tiene `ConsumoTokenIA.perfil`. `imagen_entrada` edita esa imagen, o
    combina una lista de hasta 4 referencias (Magnific FLUX.2 Pro; ver `edita_imagen`); si la clave con cupo no puede
    editar, `ErrorImagen('parametros')`."""
    from crm import topes_ia
    elegida = _clave_con_cupo(clave)
    if elegida is None:
        raise ErrorImagen('tope')
    corte = topes_ia.evaluar_topes(claves=[elegida], perfil_id=perfil_id)
    if corte.cortar:
        raise ErrorImagen('tope')
    try:
        with _permiso_del_cliente(perfil_id):
            extra = {'imagen_entrada': imagen_entrada} if imagen_entrada else {}
            imagenes = solicitar_imagenes(elegida, prompt, proporcion, n, **extra)
    except ErrorImagen as error:
        _informar_error(elegida, error, origen)
        raise
    try:
        entradas = [i for i in (imagen_entrada if isinstance(imagen_entrada, (list, tuple)) else [imagen_entrada])
                    if isinstance(i, (bytes, bytearray))]
        enviado = str(prompt or '') + ''.join(f'\n\n[Imagen de entrada {n}: {max(1, round(len(i) / 1024))} KB]'
                                              for n, i in enumerate(entradas, 1))
        registrar_consumo(elegida, origen, imagenes=len(imagenes), perfil_id=perfil_id, prompt=enviado,
                          respuesta=_traza_imagenes(imagenes), edicion=bool(imagen_entrada))
    except Exception:
        logger.exception('No se pudo registrar el consumo de la imagen de la key %s', getattr(elegida, 'id', '?'))
    return imagenes


def generar_imagen(clave, prompt, proporcion='1:1', perfil_id=None, origen=ORIGEN_CONSUMO):
    """JPEG (bytes) para `prompt`: lo que usan el Planificador y el equipo de marca. Lanza `ErrorImagen`."""
    return generar_imagenes(clave, prompt, proporcion, 1, perfil_id, origen)[0]
