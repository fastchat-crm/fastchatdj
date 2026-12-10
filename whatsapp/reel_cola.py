"""Cola de armado de reels (`TrabajoVideo`). La corre `cron_jobs/armar_reels.py` cada minuto.

`procesar_cola()` en cada corrida:
  1. Toma un candado de archivo (`flock` sin espera): un solo armado a la vez en todo el servidor. Si otra corrida lo
     tiene, sale sin hacer nada.
  2. Recupera los trabajos `procesando` con la reserva vencida (el proceso murió): vuelven a `pendiente` hasta
     MAXIMO_INTENTOS y después quedan con error.
  3. Toma el pendiente más antiguo con `UPDATE ... SET estado='procesando' WHERE id=... AND estado='pendiente'` y un
     lease de 10 minutos; si no actualiza una fila, otro proceso lo tomó.
  4. Arma el MP4 en una carpeta temporal (`whatsapp/reel.py`: `timeout -k 10 300 nice -n 19`, `-threads 2`, en su
     propio grupo de procesos) y lo guarda en `media/planificador/`. La pieza recibe el video solo si sigue activa, en
     borrador, sin video y sin video propio (un reel con `video_subido` nunca se arma ni gasta cupo: `planificador.armar`
     lo rechaza); si no, el archivo se borra.
  5. Sigue con el siguiente mientras quede tiempo de la corrida.
Si el guion trae clips de video con IA (`guion['clips']`, ver `whatsapp/reel_clip.py`), esas escenas van en video. Un clip
que falta se omite; si ffmpeg falla con clips, el reel se arma de nuevo sin ellos y los clips quedan con aviso.
`limpiar_videos()` borra el MP4 (la música y los clips con IA) 30 días después de publicada la pieza y 24 horas después de descartada;
un reel en borrador conserva su video. Al empezar, borra las carpetas temporales `reel_*` de más de 1 hora y el MP4 que
un armado muerto haya dejado sin poner en la pieza (anotado en `guion['salida']` antes de guardarlo). Los errores
guardados no llevan rutas ni detalles internos. Ver .ai/docs/planificador_contenido.md § Reels.
"""
import fcntl
import glob
import logging
import os
import shutil
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.core.files import File
from django.db import transaction
from django.db.models import F, Max, Q
from django.utils import timezone

from . import planificador, reel

logger = logging.getLogger(__name__)

LEASE = timedelta(minutes=10)
MAXIMO_INTENTOS = 2
SEGUNDOS_POR_CORRIDA = 8 * 60
CANDADO = '/run/lock/fastchat-armar-reels.lock'
DIAS_PUBLICADO = 30
HORAS_DESCARTADO = 24
LOTE_LIMPIEZA = 200
TEXTO_TOPE = ('El armado tardó más de 5 minutos y se canceló. Vuelve a intentarlo; si se repite, usa imágenes más '
              'livianas.')
TEXTO_INTERRUMPIDO = 'El armado se interrumpió dos veces. Vuelve a intentarlo.'
TEXTO_FALTAN_ARCHIVOS = 'Falta una imagen o la música del reel: edita la pieza, súbelas de nuevo y vuelve a armarlo.'
TEXTO_GENERICO = 'No se pudo armar el video. Vuelve a intentarlo.'
TEXTO_PIEZA_CAMBIO = planificador.TEXTO_PIEZA_CAMBIO
PREFIJO_TEMPORAL = 'reel_'
TOPE_CON_CLIPS = 180
HORAS_TEMPORAL = 1


def _proceso():
    return f'{socket.gethostname()}:{os.getpid()}'[:60]


def ruta_candado():
    return getattr(settings, 'REEL_CANDADO', CANDADO)


@contextmanager
def candado(ruta=None):
    """True si este proceso tiene el candado (nadie más arma); False si otro ya lo tiene."""
    ruta = ruta or ruta_candado()
    archivo = open(ruta, 'a+')
    try:
        try:
            fcntl.flock(archivo.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(archivo.fileno(), fcntl.LOCK_UN)
    finally:
        archivo.close()


def limpiar_temporales(ahora_epoca=None, carpeta=None):
    """Borra las carpetas temporales `reel_*` de más de 1 hora (las deja un armado que murió a mitad)."""
    limite = (ahora_epoca or time.time()) - HORAS_TEMPORAL * 3600
    borradas = 0
    for ruta in glob.glob(os.path.join(carpeta or tempfile.gettempdir(), f'{PREFIJO_TEMPORAL}*')):
        try:
            if os.path.isdir(ruta) and not os.path.islink(ruta) and os.path.getmtime(ruta) < limite:
                shutil.rmtree(ruta, ignore_errors=True)
                borradas += 1
        except OSError:
            continue
    return borradas


def _borrar_salida_huerfana(trabajo):
    """Si un armado murió entre guardar el MP4 y ponerlo en la pieza, borra ese archivo (anotado en `guion['salida']`)."""
    from .models import PublicacionProgramada
    nombre = (trabajo.guion or {}).get('salida')
    if not nombre or PublicacionProgramada.objects.filter(video=nombre).exists():
        return
    try:
        PublicacionProgramada._meta.get_field('video').storage.delete(nombre)
    except Exception as ex:
        logger.warning('Reels: no se pudo borrar el video huérfano del trabajo %s (%s)', trabajo.pk, type(ex).__name__)


def recuperar_vencidos(ahora):
    """Los `procesando` cuya reserva venció: borra el MP4 que hubieran dejado a medias y vuelven a la cola o, tras
    MAXIMO_INTENTOS, quedan con error."""
    from .models import TrabajoVideo
    vencidos = TrabajoVideo.objects.filter(status=True, estado='procesando', bloqueado_hasta__lt=ahora)
    for trabajo in vencidos:
        _borrar_salida_huerfana(trabajo)
    devueltos = vencidos.filter(intentos__lt=MAXIMO_INTENTOS).update(
        estado='pendiente', bloqueado_hasta=None, bloqueado_por='', fecha_modificacion=ahora)
    fallidos = vencidos.filter(intentos__gte=MAXIMO_INTENTOS).update(
        estado='error', motivo_error=TEXTO_INTERRUMPIDO, bloqueado_hasta=None, bloqueado_por='', fecha_modificacion=ahora)
    return devueltos + fallidos


def tomar(ahora, proceso=None):
    """Reserva atómica del pendiente más antiguo. Devuelve el trabajo reservado o None."""
    from .models import TrabajoVideo
    proceso = proceso or _proceso()
    for pk in TrabajoVideo.objects.filter(status=True, estado='pendiente').order_by('fecha_registro', 'id') \
            .values_list('pk', flat=True)[:5]:
        tomado = TrabajoVideo.objects.filter(pk=pk, status=True, estado='pendiente').update(
            estado='procesando', bloqueado_hasta=ahora + LEASE, bloqueado_por=proceso, intentos=F('intentos') + 1,
            motivo_error='', fecha_modificacion=ahora)
        if tomado:
            return TrabajoVideo.objects.select_related('publicacion').get(pk=pk)
    return None


def _fallar(trabajo, motivo, proceso):
    from .models import TrabajoVideo
    TrabajoVideo.objects.filter(pk=trabajo.pk, estado='procesando', bloqueado_por=proceso).update(
        estado='error', motivo_error=motivo[:300], bloqueado_hasta=None, bloqueado_por='',
        fecha_modificacion=timezone.now())
    return 'error'


def _rutas(trabajo):
    """Rutas en disco de las imágenes y la música del guion, o None si falta alguna."""
    from .models import PublicacionProgramada
    almacen = PublicacionProgramada._meta.get_field('video').storage
    guion = trabajo.guion or {}
    nombres = list(guion.get('imagenes') or [])
    rutas = []
    for nombre in nombres + ([guion['musica']] if guion.get('musica') else []):
        if not nombre or not almacen.exists(nombre):
            return None, None
        rutas.append(almacen.path(nombre))
    return rutas[:len(nombres)], (rutas[len(nombres)] if guion.get('musica') else None)


def _rutas_clips(trabajo, n):
    """{índice de escena: ruta en disco} de los clips del guion que existen; los que faltan se omiten."""
    from .models import PublicacionProgramada
    almacen = PublicacionProgramada._meta.get_field('video').storage
    rutas = {}
    for indice, nombre in ((trabajo.guion or {}).get('clips') or {}).items():
        texto = str(indice)
        if texto.isdigit() and int(texto) < n and nombre and almacen.exists(nombre):
            rutas[int(texto)] = almacen.path(nombre)
    return rutas


def _armar_con_clips(trabajo, armar, imagenes, musica, salida, carpeta):
    """Arma con los clips (con un tope menor, `TOPE_CON_CLIPS`, para que quepa un segundo intento dentro del lease); si
    ffmpeg falla o pasa ese tope, de nuevo sin clips. Devuelve (duración, escenas sin su clip)."""
    clips = _rutas_clips(trabajo, len(imagenes))
    if not clips:
        return armar(trabajo.guion, imagenes, musica, salida, carpeta), []
    try:
        return armar(trabajo.guion, imagenes, musica, salida, carpeta, clips=clips, tope=TOPE_CON_CLIPS), []
    except (reel.ErrorReel, subprocess.TimeoutExpired) as error:
        logger.warning('Reels: el trabajo %s no se armó con sus clips (%s); se arma con las imágenes', trabajo.pk,
                       type(error).__name__)
    if os.path.exists(salida):
        os.remove(salida)
    return armar(trabajo.guion, imagenes, musica, salida, carpeta), sorted(clips)


def procesar(trabajo, armar=None, proceso=None):
    """Arma el video de un trabajo ya reservado. Devuelve 'listo', 'error' o 'descartado'."""
    from .models import DestinoPublicacion, PublicacionProgramada, TrabajoVideo
    proceso = proceso or trabajo.bloqueado_por
    armar = armar or reel.armar
    imagenes, musica = _rutas(trabajo)
    if imagenes is None:
        return _fallar(trabajo, TEXTO_FALTAN_ARCHIVOS, proceso)
    carpeta = tempfile.mkdtemp(prefix=PREFIJO_TEMPORAL)
    inicio = time.monotonic()
    try:
        salida = os.path.join(carpeta, 'reel.mp4')
        try:
            duracion, sin_clip = _armar_con_clips(trabajo, armar, imagenes, musica, salida, carpeta)
        except reel.ErrorReel as error:
            return _fallar(trabajo, str(error), proceso)
        except subprocess.TimeoutExpired:
            logger.warning('Reels: el trabajo %s pasó el tope de %s s', trabajo.pk, reel.TOPE_SEG)
            return _fallar(trabajo, TEXTO_TOPE, proceso)
        except Exception as ex:
            logger.error('Reels: el trabajo %s falló (%s)', trabajo.pk, type(ex).__name__)
            return _fallar(trabajo, TEXTO_GENERICO, proceso)
        pieza = trabajo.publicacion
        campo = PublicacionProgramada._meta.get_field('video')
        previsto = campo.generate_filename(pieza, 'reel.mp4')
        anotado = TrabajoVideo.objects.filter(pk=trabajo.pk, estado='procesando', bloqueado_por=proceso).update(
            guion={**(trabajo.guion or {}), 'salida': previsto})
        if not anotado:
            return 'descartado'
        with open(salida, 'rb') as archivo:
            nombre = campo.storage.save(previsto, File(archivo))
        if nombre != previsto:
            TrabajoVideo.objects.filter(pk=trabajo.pk).update(guion={**(trabajo.guion or {}), 'salida': nombre})
        segundos = round(time.monotonic() - inicio, 1)
        ahora = timezone.now()
        with transaction.atomic():
            propio = TrabajoVideo.objects.filter(pk=trabajo.pk, estado='procesando', bloqueado_por=proceso).update(
                estado='listo', segundos_render=segundos, bloqueado_hasta=None, bloqueado_por='', fecha_modificacion=ahora)
            puesto = propio and PublicacionProgramada.objects.filter(
                pk=pieza.pk, status=True, tipo='reel', estado='borrador', video='', video_subido='').update(
                video=nombre, duracion_seg=round(duracion), formato='vertical', fecha_modificacion=ahora)
            if puesto:
                DestinoPublicacion.objects.filter(publicacion_id=pieza.pk).exclude(id_contenedor='').update(id_contenedor='')
            else:
                transaction.set_rollback(True)
        if not puesto:
            campo.storage.delete(nombre)
            _fallar(trabajo, TEXTO_PIEZA_CAMBIO, proceso)
            return 'descartado'
        if sin_clip:
            from . import reel_clip
            nombres = trabajo.guion.get('imagenes') or []
            reel_clip.marcar_fallido(pieza.pk, {nombres[i] for i in sin_clip if i < len(nombres)})
        logger.info('Reels: trabajo %s listo en %s s', trabajo.pk, segundos)
        return 'listo'
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def procesar_cola(ahora=None, segundos=SEGUNDOS_POR_CORRIDA, armar=None, ruta=None):
    """Una corrida de la cola. Devuelve un resumen; `ocupado` si otra corrida tiene el candado."""
    resumen = {'ocupado': False, 'listos': 0, 'errores': 0, 'descartados': 0, 'recuperados': 0}
    with candado(ruta) as tengo:
        if not tengo:
            resumen['ocupado'] = True
            return resumen
        plazo = time.monotonic() + segundos
        limpiar_temporales()
        resumen['recuperados'] = recuperar_vencidos(ahora or timezone.now())
        proceso = _proceso()
        while time.monotonic() < plazo:
            trabajo = tomar(ahora or timezone.now(), proceso)
            if trabajo is None:
                break
            resultado = procesar(trabajo, armar, proceso)
            clave = {'listo': 'listos', 'error': 'errores'}.get(resultado, 'descartados')
            resumen[clave] += 1
    return resumen


def limpiar_videos(ahora=None, lote=LOTE_LIMPIEZA):
    """Borra el MP4 y la música de los reels (y el video que subió la persona, `video_subido`) publicados hace más de 30
    días (la última red que salió) y de los descartados hace más de 24 horas. Un borrador (o una pieza con error)
    conserva su video. Devuelve cuántos archivos borró. Un archivo que ya no existe no es un error."""
    from .models import PublicacionProgramada
    ahora = ahora or timezone.now()
    limite = ahora - timedelta(days=DIAS_PUBLICADO)
    piezas = (PublicacionProgramada.objects.filter(~Q(video='') | ~Q(musica='') | ~Q(video_subido='')
                                                   | Q(guion__has_key='clips'))
              .annotate(ultima=Max('destinos__publicada_en', filter=Q(destinos__status=True)))
              .filter(Q(status=True, estado='publicada', ultima__lte=limite)
                      | Q(status=False, fecha_modificacion__lte=ahora - timedelta(hours=HORAS_DESCARTADO)))
              .order_by('pk')[:lote])
    borrados = 0
    for pieza in piezas:
        cambios = {}
        for campo in ('video', 'musica', 'video_subido'):
            archivo = getattr(pieza, campo)
            if not archivo:
                continue
            try:
                archivo.storage.delete(archivo.name)
            except Exception as ex:
                logger.warning('Reels: no se pudo borrar un archivo de la pieza %s (%s)', pieza.pk, type(ex).__name__)
                continue
            cambios[campo] = ''
            borrados += 1
        if isinstance(pieza.guion, dict) and 'clips' in pieza.guion:
            from . import reel_clip
            borrados += reel_clip.borrar_archivos(pieza.guion)
            cambios['guion'] = {k: v for k, v in pieza.guion.items() if k not in ('clips', reel_clip.MARCA_EN_CURSO)}
        if cambios:
            filtro = {campo: getattr(pieza, campo).name for campo in cambios if campo != 'guion'}
            PublicacionProgramada.objects.filter(pk=pieza.pk, **filtro).update(**cambios)
    return borrados
