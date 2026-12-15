"""Cola de «Editar video» (armado del video y subtítulos automáticos), sin Celery y sin campos nuevos. La corre el cron
`cron_jobs/armar_reels.py` cada minuto (`procesar_cola`), igual que `whatsapp/reel_cola.py`:

  1. `encolar` valida la edición (`edicion_video.limpiar`), la deja en el borrador y crea la tarea en el estado compartido
     (una activa por persona, y un tope diario de armados). Nada pesado pasa en la petición.
  2. `procesar_cola` toma un candado de archivo (`flock` sin espera: un solo trabajo a la vez en todo el servidor), recupera
     las tareas `procesando` con la reserva vencida (el proceso murió) y procesa la pendiente más antigua: el armado corre
     `timeout -k 10 300 nice -n 19 ffmpeg -threads 2` en su propio grupo de procesos (`edicion_video.armar`) y los
     subtítulos, faster-whisper con tope de tiempo (`edicion_subtitulos.transcribir`).
  3. El video armado queda como una versión más del borrador (`funciones_borradores_ia.unir_edicion`): el original no se
     pisa. La persona lo ve en el editor y decide si lo usa en un post (`usar`).
  4. `limpiar` borra las carpetas temporales `edvid_*` de más de 1 hora y las fuentes subidas hace más de 30 días.
La pantalla pregunta `estado` cada pocos segundos; la tarea sobrevive a recargar porque el borrador guarda su id.
"""
import fcntl
import glob
import logging
import os
import secrets
import shutil
import tempfile
import time
from contextlib import contextmanager
from datetime import date

from . import crear_con_ia, edicion_subtitulos, edicion_video, estado_compartido, reel
from .crear_con_ia import ErrorIA

logger = logging.getLogger(__name__)

CANDADO = '/run/lock/fastchat-editar-video.lock'
LLAVE_COLA = 'edicion_video:cola'
VIGENCIA_SEG = 3 * 3600
LEASE_SEG = 12 * 60
SEGUNDOS_POR_CORRIDA = 8 * 60
MAX_ARMADOS_DIA = 20
MAX_SUBTITULOS_DIA = 30
DIAS_FUENTES = 30
HORAS_TEMPORAL = 1
PENDIENTE, PROCESANDO, LISTO, ERROR = 'pendiente', 'procesando', 'listo', 'error'
TIPOS = ('armar', 'subtitulos')
TEXTO_EN_CURSO = 'Ya hay un trabajo tuyo en cola o armándose: espera a que termine.'
TEXTO_MUCHOS = 'Llegaste al máximo de armados de video por hoy. Vuelve mañana.'
TEXTO_NO_ENCONTRADO = 'Ese trabajo ya no está disponible.'
TEXTO_INTERRUMPIDO = 'El trabajo se interrumpió. Vuelve a intentarlo.'
TEXTO_GENERICO = 'No se pudo completar el trabajo. Vuelve a intentarlo.'
TEXTO_PASARA = ('Se arma un video nuevo de {segundos} s en 9:16 con tus escenas, transiciones, textos{subs} y música. No gasta IA. '
                'Tarda unos minutos en segundo plano y puedes seguir trabajando. Tu video original no cambia: la versión nueva '
                'queda en este borrador y tú decides si la usas.')


def _llave(usuario, id_tarea):
    return f'edicion_video:{usuario.pk}:{id_tarea}'


def _llave_activa(usuario):
    return f'edicion_video:activa:{usuario.pk}'


def _miembro(usuario, id_tarea):
    return f'{usuario.pk}:{id_tarea}'


def texto_pasara(edicion):
    return TEXTO_PASARA.format(segundos=round(edicion['total']), subs=', subtítulos' if edicion['subtitulos'] else '')


def encolar(usuario, tipo, crudo, borrador_id=None):
    """Valida la edición y crea el trabajo `tipo` (`armar` o `subtitulos`). Devuelve {id, estado, pasara}. Lanza `ErrorIA`."""
    if tipo not in TIPOS:
        raise ErrorIA(edicion_video.TEXTO_EDICION_INVALIDA)
    perfil, _marca, _base = crear_con_ia._marca_y_permiso(usuario, [])
    edicion = edicion_video.limpiar(crudo, usuario)
    if tipo == 'subtitulos' and not any(e['tipo'] == 'video' and e.get('audio') and not e.get('silencio')
                                        for e in edicion['escenas']):
        raise ErrorIA(edicion_subtitulos.TEXTO_SIN_AUDIO)
    id_tarea = secrets.token_hex(8)
    if not estado_compartido.add(_llave_activa(usuario), id_tarea, VIGENCIA_SEG):
        raise ErrorIA(TEXTO_EN_CURSO)
    cupo = f'edicion_video:dia:{tipo}:{perfil.pk}:{date.today():%Y%m%d}'
    if estado_compartido.incr(cupo, ttl=86400) > (MAX_ARMADOS_DIA if tipo == 'armar' else MAX_SUBTITULOS_DIA):
        estado_compartido.incr(cupo, ttl=86400, cantidad=-1)
        estado_compartido.delete(_llave_activa(usuario))
        raise ErrorIA(TEXTO_MUCHOS)
    tarea = {'id': id_tarea, 'usuario': usuario.pk, 'perfil': perfil.pk, 'tipo': tipo, 'estado': PENDIENTE, 'creada': time.time(),
             'borrador': int(borrador_id) if borrador_id else None, 'edicion': edicion, 'mensaje': '', 'intentos': 0}
    estado_compartido.set(_llave(usuario, id_tarea), tarea, ttl=VIGENCIA_SEG)
    estado_compartido.sumar_a_conjunto(LLAVE_COLA, _miembro(usuario, id_tarea), ttl=VIGENCIA_SEG)
    return {'id': id_tarea, 'estado': PENDIENTE, 'pasara': texto_pasara(edicion)}


def estado(usuario, id_tarea):
    """Estado de la tarea para la pantalla: {id, tipo, estado, mensaje, y al terminar token y url del video armado o los
    subtítulos}. Lanza `ErrorIA` si no existe o venció."""
    if not isinstance(id_tarea, str) or not id_tarea.isalnum() or len(id_tarea) > 32:
        raise ErrorIA(TEXTO_NO_ENCONTRADO)
    tarea = estado_compartido.get(_llave(usuario, id_tarea))
    if not isinstance(tarea, dict) or tarea.get('id') != id_tarea:
        raise ErrorIA(TEXTO_NO_ENCONTRADO)
    salida = {'id': id_tarea, 'tipo': tarea['tipo'], 'estado': tarea['estado'], 'mensaje': tarea.get('mensaje') or '',
              'transcurrido': int(max(0, time.time() - float(tarea.get('creada') or 0)))}
    for campo in ('token', 'url', 'segundos', 'subtitulos'):
        if campo in tarea:
            salida[campo] = tarea[campo]
    return salida


@contextmanager
def _candado(ruta=None):
    ruta = ruta or CANDADO
    try:
        archivo = open(ruta, 'a+')
    except OSError:
        yield False
        return
    try:
        try:
            fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(archivo, fcntl.LOCK_UN)
    finally:
        archivo.close()


def _usuario(usuario_id):
    from autenticacion.models import Usuario
    return Usuario.objects.filter(pk=usuario_id, is_active=True).first()


def _terminar(usuario, tarea, **cambios):
    """Deja la tarea en su estado final, suelta el turno de la persona y la saca de la cola."""
    tarea = {**tarea, **cambios}
    estado_compartido.set(_llave(usuario, tarea['id']), tarea, ttl=VIGENCIA_SEG)
    if estado_compartido.get(_llave_activa(usuario)) == tarea['id']:
        estado_compartido.delete(_llave_activa(usuario))
    estado_compartido.quitar_de_conjunto(LLAVE_COLA, _miembro(usuario, tarea['id']))
    return tarea


def guardar_video(usuario, ruta_mp4, duracion):
    """Guarda el MP4 armado en `planificador/video_base/` y lo deja como una variante más (token con su primer cuadro).
    Devuelve (token, ruta)."""
    from django.core.files import File
    from django.core.files.storage import default_storage
    from . import arte_video
    with open(ruta_mp4, 'rb') as archivo:
        ruta = default_storage.save(f'{crear_con_ia.DIR_VIDEOS_BASE}/{secrets.token_hex(16)}.mp4', File(archivo))
    try:
        jpeg = arte_video.cuadro(default_storage.path(ruta))
    except arte_video.ErrorVideo:
        default_storage.delete(ruta)
        raise
    token = secrets.token_urlsafe(18)
    crear_con_ia.recordar_variante(usuario, token, jpeg, 'video', (), ruta)
    return token, ruta


def _armar(usuario, tarea, ejecutar, ancho, alto):
    from django.core.files.storage import default_storage
    from . import funciones_borradores_ia
    carpeta = tempfile.mkdtemp(prefix='edvid_')
    try:
        destino = os.path.join(carpeta, 'video.mp4')
        segundos = edicion_video.armar(usuario, tarea['edicion'], destino, ancho, alto, ejecutar=ejecutar)
        token, ruta = guardar_video(usuario, destino, segundos)
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)
    cambios = {'token': token, 'ruta': ruta, 'url': default_storage.url(ruta), 'segundos': segundos}
    tarea = _terminar(usuario, tarea, estado=LISTO, **cambios)
    try:
        funciones_borradores_ia.unir_edicion(usuario, tarea)
    except Exception:
        logger.exception('Editar video: no se pudo poner la versión %s en su borrador', tarea['id'])
    return tarea


def _procesar(tarea, ejecutar, modelo, ancho, alto):
    usuario = _usuario(tarea['usuario'])
    if usuario is None:
        estado_compartido.quitar_de_conjunto(LLAVE_COLA, f'{tarea["usuario"]}:{tarea["id"]}')
        return None
    try:
        if tarea['tipo'] == 'armar':
            return _armar(usuario, tarea, ejecutar, ancho, alto)
        resultado = edicion_subtitulos.transcribir(usuario, tarea['edicion'], modelo=modelo, ejecutar=ejecutar)
        return _terminar(usuario, tarea, estado=LISTO, subtitulos=resultado['subtitulos'])
    except ErrorIA as ex:
        return _terminar(usuario, tarea, estado=ERROR, mensaje=str(ex))
    except Exception:
        logger.exception('Editar video: falló el trabajo %s (%s)', tarea['id'], tarea['tipo'])
        return _terminar(usuario, tarea, estado=ERROR, mensaje=TEXTO_GENERICO)


def _pendientes():
    """[(creada, usuario_id, id)] de las tareas de la cola, de la más antigua a la más nueva."""
    salida = []
    for miembro in estado_compartido.miembros(LLAVE_COLA):
        usuario_id, _sep, id_tarea = miembro.partition(':')
        if not usuario_id.isdigit() or not id_tarea.isalnum() or len(id_tarea) > 32:
            estado_compartido.quitar_de_conjunto(LLAVE_COLA, miembro)
            continue
        tarea = estado_compartido.get(f'edicion_video:{usuario_id}:{id_tarea}')
        if not isinstance(tarea, dict):
            estado_compartido.quitar_de_conjunto(LLAVE_COLA, miembro)
            continue
        salida.append((float(tarea.get('creada') or 0), int(usuario_id), id_tarea, tarea))
    return sorted(salida, key=lambda fila: fila[0])


def procesar_cola(ahora=None, ejecutar=reel.ejecutar_en_grupo, modelo=None, candado=None, ancho=edicion_video.ANCHO,
                  alto=edicion_video.ALTO, segundos=SEGUNDOS_POR_CORRIDA):
    """Una corrida del cron: {listos, errores, recuperados, ocupado}. Un solo trabajo a la vez en todo el servidor (candado de
    archivo) y hasta `segundos` de corrida. Un trabajo `procesando` con la reserva vencida vuelve a `pendiente` una vez y
    después queda con error."""
    resumen = {'listos': 0, 'errores': 0, 'recuperados': 0, 'ocupado': False}
    with _candado(candado) as tomado:
        if not tomado:
            resumen['ocupado'] = True
            return resumen
        inicio = time.monotonic()
        while time.monotonic() - inicio < segundos:
            ahora_real = ahora if ahora is not None else time.time()
            elegida = None
            for _creada, usuario_id, id_tarea, tarea in _pendientes():
                llave = f'edicion_video:{usuario_id}:{id_tarea}'
                if tarea['estado'] == PROCESANDO:
                    if ahora_real - float(tarea.get('reserva') or 0) > LEASE_SEG:
                        tarea = {**tarea, 'intentos': int(tarea.get('intentos') or 0) + 1}
                        if tarea['intentos'] >= 2:
                            usuario = _usuario(usuario_id)
                            if usuario is not None:
                                _terminar(usuario, tarea, estado=ERROR, mensaje=TEXTO_INTERRUMPIDO)
                            resumen['errores'] += 1
                            continue
                        tarea['estado'] = PENDIENTE
                        estado_compartido.set(llave, tarea, ttl=VIGENCIA_SEG)
                        resumen['recuperados'] += 1
                    else:
                        continue
                if tarea['estado'] == PENDIENTE and elegida is None:
                    elegida = (llave, tarea)
            if elegida is None:
                break
            llave, tarea = elegida
            tarea = {**tarea, 'estado': PROCESANDO, 'reserva': ahora_real}
            estado_compartido.set(llave, tarea, ttl=VIGENCIA_SEG)
            final = _procesar(tarea, ejecutar, modelo, ancho, alto)
            if final is not None:
                resumen['listos' if final['estado'] == LISTO else 'errores'] += 1
    return resumen


def limpiar(ahora=None):
    """Borra las carpetas temporales `edvid_*` de más de 1 hora y las fuentes de `media/editar_video` de más de 30 días.
    Devuelve cuántas cosas borró."""
    from django.core.files.storage import default_storage
    ahora = ahora or time.time()
    borradas = 0
    for carpeta in glob.glob(os.path.join(tempfile.gettempdir(), 'edvid_*')):
        try:
            if ahora - os.path.getmtime(carpeta) > HORAS_TEMPORAL * 3600:
                shutil.rmtree(carpeta, ignore_errors=True)
                borradas += 1
        except OSError:
            continue
    try:
        usuarios, _archivos = default_storage.listdir(edicion_video.DIR_FUENTES)
    except (OSError, FileNotFoundError):
        return borradas
    for usuario in usuarios:
        base = f'{edicion_video.DIR_FUENTES}/{usuario}'
        try:
            _carpetas, archivos = default_storage.listdir(base)
        except (OSError, FileNotFoundError):
            continue
        for nombre in archivos:
            try:
                if ahora - os.path.getmtime(default_storage.path(f'{base}/{nombre}')) > DIAS_FUENTES * 86400:
                    default_storage.delete(f'{base}/{nombre}')
                    borradas += 1
            except OSError:
                continue
    return borradas
