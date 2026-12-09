"""Fichas técnicas por red y tipo de pieza (`FichaTecnica`): la única fuente de medidas y límites que usan la revisión
del Planificador y, desde el lote 2 del equipo orquestado, la IA al crear contenido.

`ficha(red, tipo)` devuelve la ficha guardada o, si no hay (antes de la migración 0086 o una red sin ficha), la
predeterminada, que son los mismos números que el Planificador tenía en el código. Las fichas se leen una vez y se
guardan en la caché 5 minutos; `olvidar()` la limpia al editarlas. Diseño:
staging_diseno/propuestas/orquestador_contenido.md § 2.1.
"""
import logging
from types import SimpleNamespace

from django.core.cache import cache

logger = logging.getLogger(__name__)

CLAVE_CACHE = 'fichas_tecnicas:v1'
SEGUNDOS_CACHE = 300
CAMPOS = ('ancho', 'alto', 'ancho_minimo', 'proporcion_min', 'proporcion_max', 'peso_max_mb', 'formatos', 'limite_texto',
          'limite_hashtags', 'publica_texto', 'enlaces_funcionan', 'imagenes_min', 'imagenes_max', 'duracion_min',
          'duracion_max', 'buenas_practicas')
_FEED = dict(ancho=1080, alto=1350, ancho_minimo=320, proporcion_min=0.8, proporcion_max=1.91, peso_max_mb=8,
             formatos='JPEG', limite_texto=2200, limite_hashtags=30, publica_texto=True, enlaces_funcionan=False,
             imagenes_min=1, imagenes_max=1, duracion_min=None, duracion_max=None, buenas_practicas='')
_VERTICAL = dict(_FEED, alto=1920, proporcion_min=0.556, proporcion_max=0.569)
PREDETERMINADAS = {
    ('instagram', 'publicacion'): _FEED,
    ('instagram', 'historia'): dict(_VERTICAL, limite_texto=0, limite_hashtags=0, publica_texto=False),
    ('instagram', 'carrusel'): dict(_FEED, formatos='JPEG, PNG', imagenes_min=2, imagenes_max=10),
    ('instagram', 'reel'): dict(_VERTICAL, peso_max_mb=300, formatos='MP4 (H.264, AAC)', imagenes_min=3, imagenes_max=5,
                                duracion_min=3, duracion_max=90),
    ('facebook', 'publicacion'): dict(_FEED, proporcion_min=0.5, formatos='JPEG, PNG', limite_texto=63206,
                                      enlaces_funcionan=True, imagenes_min=0),
    ('facebook', 'historia'): dict(_VERTICAL, limite_texto=0, limite_hashtags=0, publica_texto=False),
    ('facebook', 'carrusel'): dict(_FEED, proporcion_min=0.5, formatos='JPEG, PNG', limite_texto=63206,
                                   enlaces_funcionan=True, imagenes_min=2, imagenes_max=10),
    ('facebook', 'reel'): dict(_VERTICAL, peso_max_mb=300, formatos='MP4 (H.264, AAC)', limite_texto=63206,
                               imagenes_min=3, imagenes_max=5, duracion_min=3, duracion_max=90),
}
NOMBRE_RED = {'instagram': 'Instagram', 'facebook': 'Facebook', 'tiktok': 'TikTok', 'linkedin': 'LinkedIn',
              'youtube': 'YouTube'}
NOMBRE_TIPO = {'publicacion': 'publicación', 'historia': 'historia', 'carrusel': 'carrusel', 'reel': 'reel'}


def _desde_fila(fila):
    datos = {campo: getattr(fila, campo) for campo in CAMPOS}
    datos['proporcion_min'] = float(datos['proporcion_min'])
    datos['proporcion_max'] = float(datos['proporcion_max'])
    return datos


def _guardadas():
    datos = cache.get(CLAVE_CACHE)
    if datos is not None:
        return datos
    try:
        from .models import FichaTecnica
        datos = {(f.red, f.tipo): _desde_fila(f) for f in FichaTecnica.objects.filter(status=True)}
    except Exception as ex:
        logger.warning('Fichas técnicas: no se pudieron leer, se usan las predeterminadas (%s)', type(ex).__name__)
        return {}
    cache.set(CLAVE_CACHE, datos, SEGUNDOS_CACHE)
    return datos


def olvidar():
    cache.delete(CLAVE_CACHE)


def ficha(red, tipo):
    """La ficha de `red` y `tipo` como SimpleNamespace (con `red`, `tipo` y `guardada`), o None si no hay ni guardada ni
    predeterminada."""
    datos = _guardadas().get((red, tipo))
    guardada = datos is not None
    if datos is None:
        datos = PREDETERMINADAS.get((red, tipo))
    if datos is None:
        return None
    return SimpleNamespace(red=red, tipo=tipo, guardada=guardada, **datos)


def proporcion_valida(ficha_red, ancho, alto):
    if not ancho or not alto:
        return False
    return ficha_red.proporcion_min <= ancho / alto <= ficha_red.proporcion_max


def texto_para_ia(red, tipo):
    """Las reglas de la ficha en frases cortas, para el mensaje de cada especialista (lote 2)."""
    f = ficha(red, tipo)
    if f is None:
        return ''
    lineas = [f'{NOMBRE_RED.get(red, red)}, {NOMBRE_TIPO.get(tipo, tipo)}:',
              f'- Imagen de {f.ancho} × {f.alto} px (proporción entre {f.proporcion_min:g} y {f.proporcion_max:g}), '
              f'{f.formatos}, hasta {f.peso_max_mb} MB.']
    if f.publica_texto:
        lineas.append(f'- Texto de hasta {f.limite_texto} caracteres y {f.limite_hashtags} hashtags.')
    else:
        lineas.append('- El texto no se publica: lo que deba leerse va dentro de la imagen.')
    lineas.append('- Los enlaces se pueden tocar.' if f.enlaces_funcionan else '- Los enlaces no se pueden tocar.')
    if f.imagenes_max > 1:
        lineas.append(f'- De {f.imagenes_min} a {f.imagenes_max} imágenes.')
    if f.duracion_max:
        lineas.append(f'- Duración de {f.duracion_min or 1} a {f.duracion_max} segundos.')
    if f.buenas_practicas:
        lineas.append(f'- {f.buenas_practicas}')
    return '\n'.join(lineas)
