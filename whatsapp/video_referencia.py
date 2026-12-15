"""Seedance 2.5 Pro con videos de referencia (`reference_videos`) en Generar con IA: «Cambiar este video con IA» y «Copiar el
movimiento de un video» (pedido del dueño, 2026-12-16).

API (doc oficial https://docs.magnific.com/api-reference/video/seedance-2-5-pro/overview.md): hasta 10 videos de referencia, cada
uno por URL https pública, MP4 o MOV de 2 a 30 s (30 s en total), 24 a 60 fps, hasta 200 MB, de 409.600 a 8.295.044 píxeles y
relación de aspecto de 0,4 a 2,5; se citan como `@Video1` en el prompt, se combinan con `reference_images` y con la cámara, y no
con `image`. Imitan el movimiento, la acción o el estilo: es una generación nueva, no una edición cuadro a cuadro. Se cobra la
duración del clip MÁS la de las referencias (tope 30 s) a la tarifa de referencia; el precio no se publica (por confirmar).

`preparar` valida el video de partida con ffprobe y lo recorta y normaliza con ffmpeg (720p aproximado, 30 fps, sin audio, relación
acotada) a un MP4 temporal en `media/video_ref_tmp/<32 hex>/ref.mp4` con URL no enumerable; se borra al cerrar la tarea y, si
quedó huérfano, lo borra el cron (`limpiar_temporales`). El clip pasa por el camino de siempre de `cambio_video_ia`.
Nunca se muestran al cliente claves, modelos ni costos. Ver .ai/docs/planificador_contenido.md § Cambio en el video.
"""
import logging
import math
import os
import secrets
import shutil
import subprocess
import time

from django.conf import settings

from . import cambio_video_ia, crear_con_ia, estado_compartido
from .crear_con_ia import ErrorIA

logger = logging.getLogger(__name__)

DIR_TEMPORAL = 'video_ref_tmp'
VIDA_TEMPORAL_SEG = 3 * 3600
SEGUNDOS_REFERENCIA = (5, 10, 15)
MAX_SEGUNDOS_REFERENCIA = 15
SEGUNDOS_POR_DEFECTO = 10
MIN_SEGUNDOS_REFERENCIA = 2
MAX_SEGUNDOS_COBRO = 30
AREA_OBJETIVO = 1280 * 720
RELACION = (0.45, 2.2)
TOPE_FFMPEG_SEG = 180
GRACIA_FFMPEG_SEG = 10
AVISO_NUEVO = 'La IA genera un video nuevo que imita el movimiento (o el estilo) de tu video; no es el mismo video retocado.'
MODOS = {'movimiento': 'Copiar el movimiento de la cámara', 'estilo': 'Copiar el estilo'}
PROPORCIONES = {'9:16': 9 / 16, '4:5': 4 / 5, '1:1': 1.0, '16:9': 16 / 9}
MAX_PEDIDO = 400
TEXTO_SIN_URL = 'La copia de un video necesita una dirección pública de la plataforma. Avisa al administrador.'
TEXTO_REF_CORTA = 'El video de referencia dura menos de 2 segundos. Elige otro más largo.'
TEXTO_REF_INVALIDA = 'No se pudo leer ese video. Sube un MP4, MOV o WebM normal.'
TEXTO_SIN_REFERENCIA = 'Elige o sube el video de referencia.'
TEXTO_MODO = 'Elige qué copiar del video: el movimiento de la cámara o el estilo.'
TEXTO_CAMBIO = 'Cuenta qué quieres cambiar en el video.'
TEXTO_PASARA_CAMBIO = (AVISO_NUEVO + ' Se generará 1 clip de {segundos} s que sigue el movimiento de tu video (se usan sus primeros {ref} s) y '
                       'aplica el cambio que pediste{fotos}. Se cobran el clip nuevo más los segundos del video de referencia (tope de '
                       '30 s): como máximo {maximo} s. Tarda unos minutos y puedes seguir trabajando. Tu video no cambia hasta que '
                       'pulses «Usar». Cuenta para el tope de IA del mes.')
TEXTO_PASARA_COPIA = ('La IA genera un video nuevo que imita {modo} de tu video; no es el mismo video retocado. Se generará 1 clip de '
                      '{segundos} s con tu producto, igual que en las fotos. No copia a las personas, los textos ni los logos del video. '
                      'Se cobran {cobro} s: {segundos} s de tu clip + {ref} s del video de referencia (tope de 30 s). Tarda unos minutos y '
                      'puedes seguir trabajando. El clip queda en tu borrador. Cuenta para el tope de IA del mes.')


def _base_publica():
    base = str(getattr(settings, 'BASE_URL_PRODUCCION', '') or '').rstrip('/')
    return base if base.startswith('https://') else ''


def disponible():
    return bool(_base_publica())


def _par(valor):
    return int(2 * round(valor / 2))


def medidas_objetivo(ancho, alto):
    """(ancho, alto) pares del video de referencia normalizado: de unos 720p de área, con la relación acotada a `RELACION`."""
    relacion = min(max(ancho / max(alto, 1), RELACION[0]), RELACION[1])
    w = _par(math.sqrt(AREA_OBJETIVO * relacion))
    return w, _par(w / relacion)


def comando(origen, salida, desde, segundos, ancho, alto):
    w, h = medidas_objetivo(ancho, alto)
    filtro = f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps=30,format=yuv420p'
    return ['timeout', '-k', str(GRACIA_FFMPEG_SEG), str(TOPE_FFMPEG_SEG), 'nice', '-n', '19', 'ffmpeg', '-hide_banner', '-loglevel', 'error',
            '-nostdin', '-y', '-threads', '2', '-ss', f'{desde:.2f}', '-t',
            f'{segundos:.2f}', '-i', origen, '-vf', filtro, '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '28',
            '-movflags', '+faststart', '-map_metadata', '-1', salida]


def _segundos(valor, minimo=MIN_SEGUNDOS_REFERENCIA, maximo=MAX_SEGUNDOS_REFERENCIA):
    try:
        return min(max(int(valor), minimo), maximo)
    except (TypeError, ValueError):
        return min(max(SEGUNDOS_POR_DEFECTO, minimo), maximo)


def preparar(origen, desde=0, segundos=SEGUNDOS_POR_DEFECTO, ejecutar=subprocess.run, minimo=MIN_SEGUNDOS_REFERENCIA,
             maximo=MAX_SEGUNDOS_REFERENCIA):
    """Valida el video `origen` (ruta absoluta), lo recorta y lo normaliza como referencia y devuelve
    (ruta relativa temporal, URL https pública, segundos reales, ancho, alto del original). Lanza `ErrorIA`."""
    from django.core.files.storage import default_storage
    from . import edicion_video
    base = _base_publica()
    if not base:
        raise ErrorIA(TEXTO_SIN_URL)
    medidas = edicion_video.sondear_clip(origen)
    if medidas is None:
        raise ErrorIA(TEXTO_REF_INVALIDA)
    try:
        desde = min(max(float(desde or 0), 0.0), max(0.0, medidas['duracion'] - minimo))
    except (TypeError, ValueError):
        desde = 0.0
    reales = min(_segundos(segundos, minimo, maximo), medidas['duracion'] - desde)
    if reales < minimo - 0.01:
        raise ErrorIA(TEXTO_REF_CORTA)
    carpeta = f'{DIR_TEMPORAL}/{secrets.token_hex(16)}'
    destino = os.path.join(default_storage.path(carpeta), 'ref.mp4')
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    try:
        resultado = ejecutar(comando(origen, destino, desde, reales, medidas['ancho'], medidas['alto']), timeout=TOPE_FFMPEG_SEG + GRACIA_FFMPEG_SEG + 5,
                             capture_output=True, check=False, stdin=subprocess.DEVNULL)
        correcto = getattr(resultado, 'returncode', 1) == 0 and os.path.exists(destino) and os.path.getsize(destino) > 0
    except (OSError, subprocess.TimeoutExpired):
        correcto = False
    if not correcto or edicion_video.sondear_clip(destino) is None:
        shutil.rmtree(os.path.dirname(destino), ignore_errors=True)
        raise ErrorIA(TEXTO_REF_INVALIDA)
    ruta = f'{carpeta}/ref.mp4'
    return ruta, base + default_storage.url(ruta), int(round(reales)), medidas['ancho'], medidas['alto']


def borrar_temporal(ruta):
    from django.core.files.storage import default_storage
    if str(ruta or '').startswith(DIR_TEMPORAL + '/') and '..' not in str(ruta):
        try:
            shutil.rmtree(os.path.dirname(default_storage.path(ruta)), ignore_errors=True)
        except OSError:
            logger.warning('Video de referencia: no se pudo borrar el temporal')


def limpiar_temporales(ahora=None):
    """Borra las referencias temporales de tareas que vencieron sin cerrarse. Devuelve cuántas. Lo llama el cron."""
    from django.core.files.storage import default_storage
    ahora = ahora or time.time()
    borradas = 0
    try:
        carpetas, _archivos = default_storage.listdir(DIR_TEMPORAL)
    except (OSError, FileNotFoundError):
        return 0
    for carpeta in carpetas:
        ruta = f'{DIR_TEMPORAL}/{carpeta}/ref.mp4'
        try:
            vencida = ahora - os.path.getmtime(default_storage.path(ruta)) > VIDA_TEMPORAL_SEG
        except OSError:
            vencida = True
        if vencida:
            borrar_temporal(ruta)
            borradas += 1
    return borradas


def proporcion_de(ancho, alto):
    relacion = ancho / max(alto, 1)
    return min(PROPORCIONES, key=lambda clave: abs(PROPORCIONES[clave] - relacion))


def _imagenes(cantidad):
    return ' and '.join(f'@Image{i}' for i in range(1, cantidad + 1)) if cantidad > 1 else '@Image1'


def prompt_cambio(pedido, fotos):
    texto = ('Recreate @Video1 keeping exactly its motion, action, camera movement, pacing and composition. Change requested by the '
             f'user (in Spanish): «{pedido}». ')
    if fotos:
        texto += (f'The product shown is exactly the one in {_imagenes(fotos)}: keep its shape, proportions, colors, materials and '
                  'every label and logo identical. ')
    return texto + 'No text, no captions, no subtitles and no added logos.'


def prompt_copia(modo, escena, fotos):
    texto = ('A professional product video. The product is exactly the one in ' + _imagenes(fotos) + ': keep its shape, proportions, '
             'colors, materials and every label, logo and print identical, without inventing new parts. ')
    if modo == 'movimiento':
        texto += 'Copy the camera movement and pacing of @Video1, but not its subjects, people, text or logos. '
    else:
        texto += 'Match the visual style, color grading, lighting and rhythm of @Video1, but not its subjects, people, text or logos. '
    if escena:
        texto += f'Scene requested by the user (in Spanish): «{escena}». '
    return texto + 'No text, no captions, no subtitles and no added logos.'


def _pedir_tarea(usuario, perfil, clave, ref, prompt, referencias, segundos, proporcion, sonido, borrador, destino, pieza_abierta):
    from agents_ai import generacion_video as video
    from agents_ai.providers import magnific
    from crm import claves_defecto, ia_disponible
    ruta, url, segundos_ref = ref[0], ref[1], ref[2]
    id_cambio = secrets.token_hex(8)
    if not estado_compartido.add(cambio_video_ia._llave_en_curso(usuario), id_cambio, cambio_video_ia.ESPERA_MAX_SEG):
        borrar_temporal(ruta)
        raise ErrorIA(cambio_video_ia.TEXTO_EN_CURSO)
    try:
        with ia_disponible.autorizar(perfil.pk, claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
            tarea = video.crear_tarea_referencias(clave, prompt, referencias, segundos, proporcion, None, bool(sonido), videos=[url])
    except video.ErrorVideo as error:
        estado_compartido.delete(cambio_video_ia._llave_en_curso(usuario))
        borrar_temporal(ruta)
        logger.warning('Video con referencia: no se pudo pedir el clip (%s)', error.categoria)
        raise ErrorIA(cambio_video_ia.TEXTO_CONTENIDO if error.categoria == 'contenido' else cambio_video_ia.TEXTO_FALLO) from None
    cobro = min(MAX_SEGUNDOS_COBRO, segundos + segundos_ref)
    cambio_video_ia.registrar(usuario, id_cambio, {'tarea': tarea, 'clave': clave.pk, 'modelo': magnific.MODELO_SEEDANCE,
                                                   'modelo_clave': clave.modelo, 'modelo_tarea': magnific.MODELO_SEEDANCE,
                                                   'perfil': perfil.pk, 'duracion': segundos, 'duracion_cobro': cobro,
                                                   'ref_tmp': ruta}, borrador, destino, pieza_abierta)
    return {'id': id_cambio, 'segundos': segundos}


def pedir_cambio(usuario, perfil, clave, origen, pedido, fotos, borrador=None, pieza_abierta=None):
    """«Cambiar este video con IA»: `origen` es la ruta absoluta del video; `fotos` son los JPEG opcionales del producto (hasta 4).
    Devuelve {id, segundos}. Lanza `ErrorIA`."""
    ref = preparar(origen)
    segundos = min(max(ref[2], 4), MAX_SEGUNDOS_REFERENCIA)
    return _pedir_tarea(usuario, perfil, clave, ref, prompt_cambio(pedido, len(fotos)), fotos, segundos,
                        proporcion_de(ref[3], ref[4]), False, borrador, 'video_ia', pieza_abierta)


def cambiar_desde(usuario, perfil, clave, origen, pedido, fotos_crudo, productos_crudo, borrador=None, pieza_abierta=None):
    """Entrada de `cambio_video_ia.pedir` con una clave de Magnific: las fotos del producto son opcionales (JSON con tokens e ids)."""
    import json
    from . import video_producto
    def hay(crudo):
        try:
            return bool(json.loads(crudo or '[]'))
        except (TypeError, ValueError):
            return False
    fotos = video_producto.referencias_de(usuario, perfil, fotos_crudo, productos_crudo) if hay(fotos_crudo) or hay(productos_crudo) else []
    return pedir_cambio(usuario, perfil, clave, origen, pedido, fotos, borrador, pieza_abierta)


def contexto():
    """Textos y opciones de la pantalla: copiar el movimiento o el estilo de un video, y «esto es lo que pasará» de cada modo."""
    return {'disponible': disponible(), 'modos': list(MODOS.items()), 'segundos': list(SEGUNDOS_REFERENCIA),
            'pasara_cambio': TEXTO_PASARA_CAMBIO.format(segundos='de 4 a 10', ref='10', maximo='20', fotos=' (y tus fotos del producto, si las agregas)'),
            'pasara_copia': TEXTO_PASARA_COPIA}


def pedir_copia(usuario, perfil, clave, origen, modo, desde, segundos_ref, fotos, segundos, proporcion, sonido, escena, borrador=None,
                destino='generar_video'):
    """«Copiar el movimiento de un video» (o su estilo) con las fotos del producto. Devuelve {id, segundos}. Lanza `ErrorIA`."""
    if modo not in MODOS:
        raise ErrorIA(TEXTO_MODO)
    ref = preparar(origen, desde, segundos_ref)
    return _pedir_tarea(usuario, perfil, clave, ref, prompt_copia(modo, escena, len(fotos)), fotos, segundos, proporcion, sonido,
                        borrador, destino, None)
