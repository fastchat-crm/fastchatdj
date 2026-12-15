"""Cambio de ángulo del producto («Ángulos del producto» de Generar con IA): la IA muestra el MISMO producto desde otro
punto de vista. Funciones puras de motor, sin request ni estado de pantalla; el flujo (tareas en segundo plano, borrador,
consumos de la pantalla) está en `whatsapp/angulos_producto.py`.

- Selector: giro (8 posiciones), altura (4) y distancia (3) → `pose`, con los grados de Magnific (`horizontal`,
  `vertical`, `zoom`) y la frase en inglés del vocabulario de la LoRA de 96 poses («right side view elevated shot medium
  shot»), que sirve para el respaldo y para el texto «esto es lo que pasará».
- Motor principal: Magnific Change Camera (`agents_ai/providers/magnific.py`), con la misma clave de Magnific de las
  imágenes. Es una tarea asíncrona: `crear_tarea` y `consultar`. La foto viaja por una URL https pública (la arma quien
  llama).
- Respaldo (`respaldo_de`): si la tarea falla o la clave no tiene ese modelo, Gemini `gemini-2.5-flash-image` con la foto de
  referencia (la clave de respaldo de la de imágenes, `agents_ai/providers/gemini_imagen.py`) o, con una clave de Magnific,
  FLUX.2 Pro editando la foto con la frase de la pose. `generar_respaldo` es síncrono.
- Topes, permiso del cliente y consumo (unidad «imagen», acción `cambiar_angulo`) como `generacion_imagen`; el consumo de
  las tareas de Magnific lo registra quien cierra la tarea (`registrar_consumo`, una vez por tarea).
Nada llama a un proveedor sin pasar por `exigir_clave`. Lanza siempre `generacion_imagen.ErrorImagen` (aviso seguro).
"""
import logging

from agents_ai import generacion_imagen
from agents_ai.generacion_imagen import ErrorImagen
from agents_ai.providers import gemini_imagen, magnific

logger = logging.getLogger(__name__)

ORIGEN_CONSUMO = 'contenido_imagen'
GIROS = (
    ('frente', 'Frente', 0, 'front view'),
    ('frente_derecha', 'Frente-derecha (3/4)', 45, 'front-right three-quarter view'),
    ('derecha', 'Derecha', 90, 'right side view'),
    ('atras_derecha', 'Atrás-derecha', 135, 'back-right three-quarter view'),
    ('atras', 'Atrás', 180, 'back view'),
    ('atras_izquierda', 'Atrás-izquierda', 225, 'back-left three-quarter view'),
    ('izquierda', 'Izquierda', 270, 'left side view'),
    ('frente_izquierda', 'Frente-izquierda (3/4)', 315, 'front-left three-quarter view'),
)
ALTURAS = (
    ('abajo', 'Desde abajo', -30, 'low-angle shot'),
    ('ojos', 'A los ojos', 0, 'eye-level shot'),
    ('alto', 'Alto', 30, 'elevated shot'),
    ('arriba', 'Desde arriba', 60, 'high-angle shot'),
)
DISTANCIAS = (
    ('detalle', 'Detalle', 8, 'close-up shot'),
    ('medio', 'Medio', 5, 'medium shot'),
    ('completo', 'Completo', 2, 'wide shot'),
)
POSE_DEFECTO = {'giro': 'frente', 'altura': 'ojos', 'distancia': 'medio'}
CENITAL = ('cenital', 'Desde arriba (cenital)', 90, 'top-down overhead shot')
SET_CARRUSEL = (
    {'giro': 'frente', 'altura': 'alto', 'distancia': 'medio'},
    {'giro': 'frente_derecha', 'altura': 'alto', 'distancia': 'medio'},
    {'giro': 'derecha', 'altura': 'ojos', 'distancia': 'medio'},
    {'giro': 'frente', 'altura': 'ojos', 'distancia': 'detalle'},
)
MAX_BYTES_FOTO = 10 * 1024 * 1024
MAX_INSTRUCCIONES = 300
LADO_MAXIMO = 1440


def _fila(tabla, clave, defecto):
    return next((f for f in tabla if f[0] == clave), None) or next(f for f in tabla if f[0] == defecto)


def pose(giro='frente', altura='ojos', distancia='medio'):
    """La pose del selector, con lo desconocido llevado al valor por defecto: {giro, altura, distancia, horizontal,
    vertical, zoom, frase (inglés), etiqueta (español)}."""
    g = _fila(GIROS, giro, POSE_DEFECTO['giro'])
    a = _fila(ALTURAS, altura, POSE_DEFECTO['altura'])
    d = _fila(DISTANCIAS, distancia, POSE_DEFECTO['distancia'])
    return {'giro': g[0], 'altura': a[0], 'distancia': d[0], 'horizontal': g[2], 'vertical': a[2], 'zoom': d[2],
            'frase': f'{g[3]} {a[3]} {d[3]}', 'etiqueta': f'{g[1]} · {a[1].lower()} · {d[1].lower()}'}


def _entero(valor, minimo, maximo):
    """El entero de `valor` (número o texto numérico, redondeado) dentro de [minimo, maximo]; `ValueError` si no es un número
    finito de ese rango."""
    import math
    if isinstance(valor, bool) or valor is None:
        raise ValueError('grados')
    try:
        numero = float(str(valor).strip().replace(',', '.')) if isinstance(valor, str) else float(valor)
    except (TypeError, ValueError):
        raise ValueError('grados') from None
    if not math.isfinite(numero) or not minimo <= numero <= maximo:
        raise ValueError('grados')
    return int(round(numero))


def _distancia_circular(a, b):
    diferencia = abs(a - b) % 360
    return min(diferencia, 360 - diferencia)


def pose_libre(horizontal, vertical, zoom):
    """Pose con grados exactos (Magnific acepta cualquier entero: horizontal 0-360, vertical -30-90, zoom 0-10). La frase en
    inglés y la etiqueta en español usan la posición del selector más cercana, para el respaldo y los textos. `ValueError`
    si un valor no es un número de su rango."""
    h, v, z = _entero(horizontal, 0, 360), _entero(vertical, -30, 90), _entero(zoom, 0, 10)
    g = min(GIROS, key=lambda fila: _distancia_circular(fila[2], h))
    a = CENITAL if v >= 75 else min(ALTURAS, key=lambda fila: abs(fila[2] - v))
    d = min(DISTANCIAS, key=lambda fila: abs(fila[2] - z))
    return {'giro': g[0], 'altura': a[0], 'distancia': d[0], 'horizontal': h, 'vertical': v, 'zoom': z,
            'frase': f'{g[3]} {a[3]} {d[3]}', 'etiqueta': f'{g[1]} · {a[1].lower()} · {d[1].lower()}'}


def igual_a_la_foto(la_pose):
    """True si la pose es casi la vista de la foto original (de frente ±20°, a la altura de los ojos ±10° y distancia media):
    pedirla gastaría IA para devolver lo mismo."""
    return (_distancia_circular(la_pose['horizontal'], 0) <= 20 and abs(la_pose['vertical']) <= 10
            and 4 <= la_pose['zoom'] <= 6)


def poses_del_set():
    return [pose(**p) for p in SET_CARRUSEL]


def opciones():
    """Lo que pinta el selector: [(clave, nombre, valor)] de giros, alturas y distancias (sin frases ni claves)."""
    return {'giros': [(c, n, v) for c, n, v, _f in GIROS], 'alturas': [(c, n, v) for c, n, v, _f in ALTURAS],
            'distancias': [(c, n, v) for c, n, v, _f in DISTANCIAS]}


def prompt_respaldo(la_pose, instrucciones=''):
    """Instrucción para los modelos de edición con texto: la misma foto vista desde la pose, sin inventar partes ni texto, más
    lo que la persona pidió (fondo, luz, sombra…)."""
    texto = (f'Show the exact same product from a different camera position: {la_pose["frase"]}. Keep the product identical: '
             'same shape, proportions, colors, materials and every label, logo and print exactly as they appear in the '
             'photo; do not invent new parts or text. No added text, no watermark.')
    instrucciones = ' '.join(str(instrucciones or '').split())[:MAX_INSTRUCCIONES]
    if instrucciones:
        return texto + f' Extra instructions from the user (in Spanish): «{instrucciones}».'
    return texto + ' Same lighting style and a clean, neutral studio background.'


def prompt_ajuste(instrucciones):
    """Segundo paso de una vista con instrucciones: la foto ya girada por Change Camera se retoca con Seedream sin mover la
    cámara ni cambiar el producto; solo fondo, luz, sombra y lo que la persona pidió."""
    instrucciones = ' '.join(str(instrucciones or '').split())[:MAX_INSTRUCCIONES]
    return ('Keep this exact photo composition: the same product, the same camera angle, framing, size and position. Do not '
            'rotate, redraw or move the product; keep its shape, proportions, colors, materials and every label, logo and '
            'print exactly as they are. No added text, no watermark. Only apply these changes from the user (in Spanish): '
            f'«{instrucciones}».')


def motor_de(clave):
    """'camara' si la clave es de Magnific (Change Camera), 'respaldo' si solo se puede con Gemini o FLUX, '' si la clave
    de imágenes no sirve para cambiar el ángulo."""
    if magnific.es_de_magnific(clave):
        return 'camara'
    return 'respaldo' if respaldo_de(clave) is not None else ''


def respaldo_de(clave):
    """('gemini', clave) o ('flux', clave) con la que se hace el respaldo, o None. Gemini: la propia clave si es de
    Gemini de imágenes o su clave de respaldo activa; FLUX.2 Pro: una clave de Magnific que edita imágenes."""
    candidatas = [clave]
    respaldo = getattr(clave, 'clave_respaldo', None)
    if respaldo is not None and getattr(respaldo, 'status', True):
        candidatas.append(respaldo)
    for candidata in candidatas:
        if gemini_imagen.es_de_gemini(candidata) and generacion_imagen.es_modelo_imagen(candidata.modelo):
            return 'gemini', candidata
    if magnific.es_de_magnific(clave) and generacion_imagen.edita_imagen(clave):
        return 'flux', clave
    return None


def _categoria(error):
    categoria = 'error' if error.categoria == 'tarea' else error.categoria
    return categoria if categoria in generacion_imagen.MENSAJES else 'error'


def _con_topes(clave, perfil_id):
    from crm import topes_ia
    elegida = topes_ia.clave_disponible(clave)
    if elegida is None or topes_ia.evaluar_topes(claves=[elegida], perfil_id=perfil_id).cortar:
        raise ErrorImagen('tope', proveedor='Magnific')
    return elegida


def crear_tarea(clave, url_imagen, la_pose, semilla, perfil_id):
    """Id de la tarea de Change Camera para la foto en `url_imagen` (https pública) vista desde `la_pose`. Aplica el cupo de
    la clave, los topes del cliente y su permiso. Lanza `ErrorImagen`."""
    elegida = _con_topes(clave, perfil_id)
    try:
        cuerpo = magnific.cuerpo_camara(url_imagen, la_pose['horizontal'], la_pose['vertical'], la_pose['zoom'], semilla)
        with generacion_imagen._permiso_del_cliente(perfil_id):
            return magnific.crear_tarea(elegida.descripcion, magnific.MODELO_CAMARA, cuerpo)
    except magnific.ErrorMagnific as error:
        generacion_imagen._informar_error(elegida, ErrorImagen(_categoria(error), error.codigo, proveedor='Magnific'),
                                          ORIGEN_CONSUMO)
        raise ErrorImagen(_categoria(error), error.codigo, proveedor='Magnific') from None
    except generacion_imagen.SinPermisoDePlataforma:
        raise ErrorImagen('sin_permiso', proveedor='Magnific') from None


def crear_tarea_edicion(clave, jpeg, la_pose, instrucciones, semilla, perfil_id, ancho=1024, alto=1024, prompt=''):
    """Id de la tarea de Seedream 4.5 Edit (Magnific) que muestra la foto desde `la_pose` siguiendo las instrucciones de
    texto, con la foto como imagen de referencia; con `prompt` se usa ese texto tal cual (el retoque del segundo paso,
    `prompt_ajuste`). Mismos topes y permiso que `crear_tarea`."""
    elegida = _con_topes(clave, perfil_id)
    try:
        cuerpo = magnific.cuerpo_edicion(prompt or prompt_respaldo(la_pose, instrucciones), jpeg,
                                         magnific.aspecto_mas_cercano(ancho, alto), semilla)
        with generacion_imagen._permiso_del_cliente(perfil_id):
            return magnific.crear_tarea(elegida.descripcion, magnific.MODELO_EDICION, cuerpo)
    except magnific.ErrorMagnific as error:
        generacion_imagen._informar_error(elegida, ErrorImagen(_categoria(error), error.codigo, proveedor='Magnific'),
                                          ORIGEN_CONSUMO)
        raise ErrorImagen(_categoria(error), error.codigo, proveedor='Magnific') from None
    except generacion_imagen.SinPermisoDePlataforma:
        raise ErrorImagen('sin_permiso', proveedor='Magnific') from None


def consultar(clave, tarea, perfil_id, modelo=magnific.MODELO_CAMARA):
    """('en_curso', None) o ('listo', JPEG en bytes) de una tarea de Change Camera (o de Seedream Edit con `modelo`). Lanza
    `ErrorImagen`."""
    try:
        with generacion_imagen._permiso_del_cliente(perfil_id):
            situacion, enlaces = magnific.consultar_tarea(clave.descripcion, modelo, tarea)
            if situacion == 'en_curso':
                return 'en_curso', None
            if not enlaces:
                raise magnific.ErrorMagnific('respuesta')
            crudo = magnific.descargar(enlaces[0], clave.descripcion)
    except magnific.ErrorMagnific as error:
        raise ErrorImagen(_categoria(error), error.codigo, proveedor='Magnific') from None
    except generacion_imagen.SinPermisoDePlataforma:
        raise ErrorImagen('sin_permiso', proveedor='Magnific') from None
    return 'listo', _a_jpeg(crudo, 'Magnific')


def _a_jpeg(crudo, proveedor):
    import base64
    try:
        return generacion_imagen._validar_jpeg(base64.b64encode(crudo).decode('ascii'))
    except ErrorImagen:
        raise ErrorImagen('respuesta', proveedor=proveedor) from None


def generar_respaldo(motor, clave, jpeg, la_pose, perfil_id, instrucciones=''):
    """JPEG de la foto vista desde `la_pose` con el respaldo (`respaldo_de`): síncrono. Registra su consumo. Lanza
    `ErrorImagen`."""
    prompt = prompt_respaldo(la_pose, instrucciones)
    if motor == 'flux':
        return generacion_imagen.generar_imagenes(clave, prompt, '1:1', 1, perfil_id=perfil_id, origen=ORIGEN_CONSUMO,
                                                  imagen_entrada=jpeg)[0]
    elegida = _con_topes(clave, perfil_id)
    try:
        with generacion_imagen._permiso_del_cliente(perfil_id):
            salida = gemini_imagen.editar_imagen(elegida.descripcion, elegida.modelo, jpeg, prompt)
    except gemini_imagen.ErrorGemini as error:
        raise ErrorImagen(_categoria(error), error.codigo, proveedor='Gemini') from None
    except generacion_imagen.SinPermisoDePlataforma:
        raise ErrorImagen('sin_permiso', proveedor='Gemini') from None
    registrar_consumo(elegida, perfil_id, prompt, elegida.modelo)
    return salida


def registrar_consumo(clave, perfil_id, prompt, modelo=None):
    """Consumo de una imagen de ángulo: unidad «imagen» y acción `cambiar_angulo` (su precio, en `crm/costos_ia`). Devuelve
    el id del consumo o None. Nunca lanza."""
    from crm.alertas_consumo import verificar_alerta_consumo
    from crm.models import ConsumoTokenIA
    try:
        tokens = generacion_imagen.tokens_por_imagen()
        extra = {'perfil_id': perfil_id} if perfil_id and any(f.name == 'perfil' for f in ConsumoTokenIA._meta.fields) else {}
        consumo = ConsumoTokenIA.objects.create(
            apikey=clave, tokens_entrada=0, tokens_salida=tokens, tokens_total=tokens, modelo=modelo or magnific.MODELO_CAMARA,
            origen=ORIGEN_CONSUMO, accion='cambiar_angulo', unidad='imagen', unidades=1, prompt_preview=str(prompt)[:300],
            prompt_full=str(prompt), respuesta_full='1 imagen JPEG', **extra)
        verificar_alerta_consumo(clave, tokens)
        return consumo.pk
    except Exception:
        logger.exception('Ángulos del producto: no se pudo registrar el consumo de la key %s', getattr(clave, 'id', '?'))
        return None
