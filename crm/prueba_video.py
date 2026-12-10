"""«Probar» de una clave de video de MiniMax o Magnific (Configurar IA › Claves y proveedores), asíncrono y sin bloquear un worker.

`iniciar` crea la tarea (un clip de `DURACION_PRUEBA` segundos, el más corto) y guarda su id; `estado` la consulta una vez
por llamada y, cuando termina, registra el consumo y devuelve el enlace del clip. Dos frenos: una prueba cada
`FRENO_SEG` por clave y una espera máxima de `ESPERA_MAX_SEG` por tarea. Antes de crear la tarea se respetan el tope de la
clave y los topes globales. El freno, la tarea en curso y la marca de consumo viven en `whatsapp.estado_compartido`
(Redis), no en la caché de Django, que es de cada proceso: con varios workers, una consulta cae en otro proceso y el
freno tiene que valer para todos. El navegador nunca manda el id de la tarea: lo lee el servidor. Los errores se
clasifican con `crm/errores_ia.py` como en la prueba de imágenes; la prueba no apaga la clave. Nunca devuelve la clave ni
texto crudo del proveedor.
"""
import logging
import time

from django.db import transaction

from agents_ai import generacion_video as video
from agents_ai.generacion_imagen import CLASE_POR_CATEGORIA
from whatsapp import estado_compartido

logger = logging.getLogger(__name__)

FRENO_SEG = 600
ESPERA_MAX_SEG = 600
VIGENCIA_TAREA_SEG = 1800
SEGUNDOS_ENTRE_CONSULTAS = 5
CLASE_POR_CATEGORIA_VIDEO = {**CLASE_POR_CATEGORIA, 'tarea': 'desconocido'}
ESTADO_POR_CATEGORIA = {'autenticacion': 'auth', 'saldo': 'quota', 'cuota': 'ritmo', 'contenido': 'contenido',
                        'conexion': 'pasajero', 'configuracion': 'incompleta', 'parametros': 'incompleta'}


def _clave_freno(clave):
    return f'prueba_video:freno:{clave.pk}'


def _clave_tarea(clave):
    return f'prueba_video:tarea:{clave.pk}'


def texto_costo(modelo):
    """Costo aproximado de la prueba en USD, con coma decimal: «0,16»; '' si el modelo no tiene prueba de video."""
    if not video.soporta_prueba(modelo):
        return ''
    return f'{video.costo_estimado_usd(modelo):.2f}'.replace('.', ',')


def _nombre(clave):
    """Nombre del proveedor de video para los avisos: «MiniMax» o «Magnific»."""
    return 'Magnific' if getattr(clave, 'proveedor', None) == 10 else 'MiniMax'


def _base(clave):
    return {'id': clave.id, 'alias': clave.alias or clave.get_proveedor_display(),
            'proveedor': clave.get_proveedor_display(), 'modelo': clave.modelo, 'es_video': True,
            'prompt': video.PROMPT_PRUEBA_VIDEO, 'respuesta': ''}


def _fallo(clave, error, ms=0):
    from crm import errores_ia, topes_ia
    clase = CLASE_POR_CATEGORIA_VIDEO.get(error.categoria, '')
    titulo = errores_ia.ETIQUETAS.get(clase) or topes_ia.TITULO_SIN_RESPUESTA
    if clase == errores_ia.CONTENIDO:
        titulo = 'Video bloqueado por el filtro del proveedor'
    return {**_base(clave), 'ok': False, 'status': ESTADO_POR_CATEGORIA.get(error.categoria, 'error'), 'clase': clase,
            'titulo': titulo, 'message': str(error), 'activo': bool(clave.estado), 'ms': ms}


def _aviso(clave, titulo, mensaje):
    return {**_base(clave), 'ok': False, 'status': 'incompleta', 'clase': '', 'titulo': titulo, 'message': mensaje,
            'activo': bool(clave.estado), 'ms': 0}


def _pendiente(clave, tarea):
    return {**_base(clave), 'ok': True, 'pendiente': True, 'status': 'pendiente', 'activo': True,
            'segundos': int(time.time() - tarea['inicio']), 'espera': SEGUNDOS_ENTRE_CONSULTAS,
            'message': f'{_nombre(clave)} está generando el clip.'}


def _tope_alcanzado(clave):
    from crm import topes_ia
    try:
        return topes_ia.clave_agotada(clave) or topes_ia.evaluar_topes(claves=[clave]).cortar
    except Exception:
        logger.exception('Prueba de video: no se pudieron revisar los topes de la clave %s', clave.id)
        return True


def iniciar(clave):
    """Crea la tarea de la prueba. Con una tarea en curso la retoma sin pedir otra; con una prueba reciente o un tope
    alcanzado no llama al proveedor."""
    if not video.soporta_prueba(clave.modelo):
        return _aviso(clave, 'Prueba no disponible',
                      'La prueba de video de este modelo todavía no está integrada: solo se prueban los modelos H3.')
    actual = estado_compartido.get(_clave_tarea(clave))
    if actual:
        return _pendiente(clave, actual)
    if _tope_alcanzado(clave):
        return _aviso(clave, 'Tope alcanzado',
                      'La clave llegó a su tope de consumo o hay un tope global alcanzado: la prueba no se hizo.')
    if not estado_compartido.add(_clave_freno(clave), 1, FRENO_SEG):
        return _aviso(clave, 'Prueba reciente',
                      f'Esta clave ya tuvo una prueba de video hace menos de {FRENO_SEG // 60} minutos. Espera para '
                      'repetirla: cada prueba genera un clip de pago.')
    inicio = time.time()
    try:
        id_tarea = video.crear_tarea(clave)
    except video.ErrorVideo as ex:
        estado_compartido.delete(_clave_freno(clave))
        return _fallo(clave, ex, int((time.time() - inicio) * 1000))
    tarea = {'id': id_tarea, 'inicio': inicio, 'modelo': clave.modelo}
    estado_compartido.set(_clave_tarea(clave), tarea, VIGENCIA_TAREA_SEG)
    return _pendiente(clave, tarea)


def _registrar(clave, id_tarea):
    if not estado_compartido.add(f'prueba_video:consumo:{id_tarea}', 1, 86400):
        return
    try:
        with transaction.atomic():
            video.registrar_consumo(clave, prompt=video.PROMPT_PRUEBA_VIDEO, respuesta=f'Tarea {id_tarea}')
    except Exception:
        logger.exception('Prueba de video: no se pudo registrar el consumo de la clave %s', clave.id)


def estado(clave):
    """Una consulta de la tarea en curso: pendiente, terminada (con el enlace del clip) o fallida."""
    tarea = estado_compartido.get(_clave_tarea(clave))
    if not tarea or tarea.get('modelo') != clave.modelo:
        return _aviso(clave, 'Sin prueba en curso',
                      'No hay una prueba de video en curso para esta clave. Vuelve a pulsar Probar.')
    ms = int((time.time() - tarea['inicio']) * 1000)
    try:
        situacion, enlace = video.consultar_tarea(clave, tarea['id'])
    except video.ErrorVideo as ex:
        if ex.categoria in ('conexion', 'cuota') and time.time() - tarea['inicio'] < ESPERA_MAX_SEG:
            return _pendiente(clave, tarea)
        estado_compartido.delete(_clave_tarea(clave))
        return _fallo(clave, ex, ms)
    if situacion == 'en_curso':
        if time.time() - tarea['inicio'] > ESPERA_MAX_SEG:
            estado_compartido.delete(_clave_tarea(clave))
            return _aviso(clave, 'La tarea tardó demasiado',
                          f'{_nombre(clave)} no terminó el clip en {ESPERA_MAX_SEG // 60} minutos. Si llegó a '
                          f'generarlo, su costo aparece en tu cuenta de {_nombre(clave)} y no en el consumo de aquí.')
        return _pendiente(clave, tarea)
    estado_compartido.delete(_clave_tarea(clave))
    _registrar(clave, tarea['id'])
    if not clave.estado:
        clave.estado = True
        clave.msgerror = None
        clave.save()
    return {**_base(clave), 'ok': True, 'status': 'ok', 'activo': True, 'aviso_costo': True, 'ms': ms,
            'respuesta': f'Clip de {video.DURACION_PRUEBA} s generado', 'enlace': enlace,
            'message': f'Generación de video OK. La prueba generó un clip de {video.DURACION_PRUEBA} s de pago '
                       f'(≈{texto_costo(clave.modelo)} USD), ya sumado al consumo.'}
