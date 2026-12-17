"""Una escena del reel como clip de video generado con IA (MiniMax, modelos H3), sin migración.

Flujo:
  1. En el panel del reel (borrador sin video), la persona elige una escena (hasta `CLIPS_MAXIMO` por reel), escribe la
     descripción (viene con el texto de la escena) y ve "esto es lo que pasará": qué escena cambia, la duración, que
     tarda unos minutos y que usa IA. El Administrador de la plataforma ve además el costo estimado en dólares; el cliente
     solo ve "usa tu saldo de IA" (nunca claves, modelos ni costos).
  2. `pedir` revisa permisos, la clave de video de la plataforma (`crm.claves_defecto`, función `video`, modelos H3), el
     tope mensual del cliente, el tope de la clave y los topes globales y del cliente, y crea la tarea en MiniMax
     (`agents_ai.generacion_video.crear_tarea`: una llamada corta). El clip queda en `pieza.guion['clips']` con estado
     `generando`. El navegador nunca manda el id de la tarea ni el de la clave.
  3. `procesar_clips` (lo llama `cron_jobs/armar_reels.py` cada minuto, con su propio candado de archivo) recorre solo
     las piezas con la marca `guion['clips_en_curso']` (la pone y la quita `con_marca` según quede algún clip
     `generando`) y consulta cada tarea una vez; al terminar registra el consumo una sola vez (marca en `whatsapp.estado_compartido` y `consumo` en el
     clip), descarga el MP4 solo desde hosts https de `SUFIJOS_ENLACE`, sin redirecciones, con tope de tamaño y de tiempo,
     lo revisa con ffprobe y lo guarda junto al video del reel (`media/planificador/u<id>/<aaaa>/<mm>/<uuid4>.mp4`). Ningún
     worker web espera a MiniMax: la pantalla solo lee el estado guardado (`?estado_clips=<id>`).
  4. Al armar el reel, cada clip listo reemplaza la imagen de su escena (el clip sigue a su imagen aunque cambie el orden).
     ffmpeg lo escala y recorta a 1080 × 1920, 30 fps, sin su audio y a la duración de la escena; la franja de texto y los
     fundidos no cambian. Si falla, la escena vuelve a su imagen y el panel lo avisa: nunca rompe el reel.
Ver .ai/docs/planificador_contenido.md § 12b.
"""
import logging
import math
import os
import secrets
import shutil
import tempfile
import time
import uuid
from contextlib import contextmanager

from django.conf import settings
from django.core.files import File
from django.db import transaction

from . import estado_compartido, planificador
from .planificador import CambioNoPermitido

logger = logging.getLogger(__name__)

CLIPS_MAXIMO = 2
DURACION_MINIMA, DURACION_MAXIMA = 4, 15
RESOLUCION = '768P'
MAX_DESCRIPCION = 600
ESPERA_MAX_SEG = 20 * 60
VENCE_SEG = ESPERA_MAX_SEG + 5 * 60
MAX_BYTES = 60 * 1024 * 1024
TIEMPO_DESCARGA = (5, 20)
DESCARGA_MAX_SEG = 120
TROZO = 8192
FRENO_SEG = 60
EN_CURSO_POR_MARCA = 2
ORIGEN_CONSUMO = 'contenido'
CANDADO = '/run/lock/fastchat-clips-reel.lock'
GENERANDO, LISTO, ERROR = 'generando', 'listo', 'error'
MARCA_EN_CURSO = 'clips_en_curso'
TEXTO_TOPE = 'Llegaste al tope de IA de este mes. Pide al administrador que lo amplíe o espera al próximo mes.'
TEXTO_SIN_PERMISO = 'Solo el dueño de la marca o un supervisor de sus cuentas puede generar videos con IA.'
TEXTO_FALLO = 'No se pudo generar el clip: la escena queda con su imagen. Vuelve a intentarlo en unos minutos.'
TEXTO_CONTENIDO = ('El proveedor rechazó la descripción por su política de contenido: la escena queda con su imagen. '
                   'Cambia la descripción y vuelve a intentarlo.')
TEXTO_TARDO = 'El clip tardó demasiado y se canceló: la escena queda con su imagen.'
TEXTO_DESCARGA = 'El clip se generó, pero no se pudo traer al servidor: la escena queda con su imagen.'
TEXTO_EN_VIDEO = 'No se pudo usar el clip al armar el video: la escena quedó con su imagen.'
TEXTO_DESCARTADA = 'La pieza se descartó mientras se generaba el clip.'
TEXTO_ESPERA_CLIP = 'Espera a que termine el clip de video con IA para armar el reel.'
TEXTO_RECIENTE = 'Acabas de pedir un clip para este reel. Espera un minuto para pedir otro.'
TEXTO_MUCHOS_EN_CURSO = (f'Tu marca ya tiene {EN_CURSO_POR_MARCA} clips de video generándose. Espera a que termine uno '
                         f'para pedir otro.')
TEXTO_CAMBIO_TIPO = 'Espera a que termine el clip de video con IA para cambiar el tipo de la pieza.'


def ruta_candado():
    return getattr(settings, 'REEL_CLIPS_CANDADO', CANDADO)


def duracion_clip(n_escenas):
    """Segundos del clip: la duración de la escena del reel, hacia arriba (el sobrante se recorta), entre 4 y 15."""
    from . import reel
    segundos = math.ceil(reel.duracion_escena(n_escenas) - 1e-6)
    return max(DURACION_MINIMA, min(DURACION_MAXIMA, segundos))


def clips_de(pieza):
    guion = pieza.guion if isinstance(pieza.guion, dict) else {}
    return [c for c in guion.get('clips') or [] if isinstance(c, dict) and c.get('id')]


def con_marca(guion, clips):
    """El guion con `clips` y con la marca `MARCA_EN_CURSO` solo si alguno se está generando: el cron recorre solo las
    piezas marcadas. Todo lo que cambia los clips de una pieza pasa por aquí."""
    guion = {k: v for k, v in (guion if isinstance(guion, dict) else {}).items() if k != MARCA_EN_CURSO}
    guion['clips'] = clips
    if any(isinstance(c, dict) and c.get('estado') == GENERANDO for c in clips):
        guion[MARCA_EN_CURSO] = True
    return guion


def vigentes(pieza, medios=None):
    """Los clips de las imágenes que el reel todavía tiene, con su escena actual (1, 2, …) en `escena`."""
    medios = planificador.medios_de(pieza) if medios is None else medios
    posicion = {m.imagen.name: numero for numero, m in enumerate(medios, 1)}
    salida = []
    for clip in clips_de(pieza):
        if clip.get('imagen') in posicion:
            salida.append({**clip, 'escena': posicion[clip['imagen']]})
    return sorted(salida, key=lambda c: c['escena'])


def vencido(clip, ahora=None):
    """True si el clip lleva más de `VENCE_SEG` generándose: ya no bloquea la pieza y se puede quitar (el cron, que lo
    cierra a los `ESPERA_MAX_SEG`, no pudo hacerlo, p. ej. por un fallo repetido)."""
    try:
        inicio = float(clip.get('inicio') or 0)
    except (TypeError, ValueError):
        inicio = 0
    return (ahora or time.time()) - inicio > VENCE_SEG


def en_curso(clip, ahora=None):
    return clip.get('estado') == GENERANDO and not vencido(clip, ahora)


def generando(pieza):
    return any(en_curso(c) for c in clips_de(pieza))


def para_armar(pieza, medios=None):
    """{índice de escena (texto, desde 0): nombre del MP4} de los clips listos, para el guion de la cola."""
    return {str(c['escena'] - 1): c['archivo'] for c in vigentes(pieza, medios)
            if c.get('estado') == LISTO and c.get('archivo')}


def _clave_video():
    from agents_ai import generacion_video as video
    from crm import claves_defecto
    clave = claves_defecto.clave_elegida(claves_defecto.VIDEO)
    if clave is None or not video.soporta_prueba(clave.modelo):
        return None
    return clave


def perfil_de_pieza(pieza, destinos=None):
    """(id del cliente dueño de las cuentas de la pieza, su `PerfilNegocioIA` o None)."""
    from crm.models import PerfilNegocioIA
    destinos = planificador._destinos_vivos(pieza) if destinos is None else destinos
    cliente_id = planificador.cliente_de(destinos)
    if not cliente_id:
        return None, None
    return cliente_id, PerfilNegocioIA.objects.filter(usuario_id=cliente_id, status=True).first()


def clips_en_curso_de(cliente_id, ahora=None):
    """Los clips que se están generando en los reels del cliente (sin los vencidos)."""
    from .models import PublicacionProgramada
    if not cliente_id:
        return []
    piezas = (PublicacionProgramada.objects.filter(tipo='reel', guion__has_key='clips', destinos__status=True,
                                                    destinos__sesion__usuario_id=cliente_id)
              .distinct().only('pk', 'guion'))
    return [c for pieza in piezas.iterator() for c in clips_de(pieza) if en_curso(c, ahora)]


def tokens_pendientes(clips):
    from agents_ai import generacion_video as video
    return sum(video.tokens_de_video(int(c.get('duracion') or DURACION_MINIMA)) for c in clips)


def _pasa_con_pendientes(clave, perfil_id, pendientes):
    """True si el consumo ya registrado más `pendientes` (los clips en curso y el que se pide, que se registran al
    terminar) pasa el tope de la clave, un tope del cliente (el propio o, sin propio, el por defecto) o un tope global."""
    from crm import claves_defecto, topes_ia
    if clave.tope_tokens and topes_ia.consumo_de_clave(clave) + pendientes > clave.tope_tokens:
        return True
    for tope in topes_ia.topes_de_ambito(None, perfil_id):
        if topes_ia.consumo_de_tope(tope) + pendientes > tope.tope_tokens:
            return True
    if claves_defecto.supera_tope_por_defecto(perfil_id, pendientes=pendientes):
        return True
    for periodo, parametro in (('dia', 'tope_tokens_diario'), ('mes', 'tope_tokens_mensual')):
        limite = topes_ia._parametro(parametro)
        if limite and topes_ia.consumo_de_plataforma(periodo) + pendientes > limite:
            return True
    return False


def disponibilidad(usuario, pieza, admin=False):
    """(perfil, clave, aviso) del cliente dueño de la pieza. `aviso` es '' si el usuario puede pedir un clip ahora; si no,
    el motivo exacto (`crm.ia_disponible`: sin clave de video, apagada por el administrador, tope de la cuenta...), sin
    claves, modelos ni costos; con `admin`, la versión del administrador de la plataforma. Cuenta los clips de la marca
    que todavía se generan (su consumo se registra al terminar) y el que se pediría."""
    from crm import claves_defecto, ia_disponible, topes_ia
    from crm import equipos_marca as eq
    try:
        cliente_id, perfil = perfil_de_pieza(pieza)
    except Exception:
        logger.exception('Clips del reel: no se pudo leer la marca de la pieza %s', getattr(pieza, 'pk', None))
        return None, None, ia_disponible.TEXTO_LECTURA
    if perfil is None or not eq.puede_ajustar(usuario, perfil):
        return perfil, None, TEXTO_SIN_PERMISO
    try:
        pendientes = clips_en_curso_de(cliente_id)
    except Exception:
        logger.exception('Clips del reel: no se pudieron leer los clips en curso de la marca %s', perfil.pk)
        return perfil, None, TEXTO_TOPE
    if len(pendientes) >= EN_CURSO_POR_MARCA:
        return perfil, None, TEXTO_MUCHOS_EN_CURSO
    estado = ia_disponible.estado(perfil.pk, claves_defecto.VIDEO, fresco=True)
    if not estado.ok:
        return perfil, None, ia_disponible.texto(estado, admin)
    clave = _clave_video()
    if clave is None:
        return perfil, None, ia_disponible.texto(ia_disponible.Estado(ia_disponible.SIN_CLAVE, claves_defecto.VIDEO),
                                                 admin)
    try:
        nuevo = tokens_pendientes([{'duracion': duracion_clip(len(planificador.medios_de(pieza)) or 3)}])
        cortado = (topes_ia.clave_agotada(clave)
                   or topes_ia.evaluar_topes(claves=[clave], perfil_id=perfil.pk).cortar
                   or _pasa_con_pendientes(clave, perfil.pk, tokens_pendientes(pendientes) + nuevo))
    except Exception:
        logger.exception('Clips del reel: no se pudieron revisar los topes de la marca %s', perfil.pk)
        cortado = True
    if cortado:
        return perfil, None, TEXTO_TOPE
    return perfil, clave, ''


def costo_texto(clave, segundos):
    """Costo estimado del clip en USD con coma decimal («0,45»), solo para el Administrador; '' si no se puede calcular."""
    from agents_ai import generacion_video as video
    try:
        return f'{video.costo_estimado_usd(clave.modelo, segundos):.2f}'.replace('.', ',')
    except Exception:
        return ''


def que_pasara(segundos, admin=False, clave=None):
    """"Esto es lo que pasará" al pedir el clip. La escena la completa la pantalla (`{escena}` va en un span aparte)."""
    lineas = [f'Se genera con IA un clip de video de {segundos} segundos a partir de tu descripción. La franja de texto, '
              f'los fundidos y la música del reel no cambian; el clip no trae sonido.',
              'Tarda unos minutos. Puedes seguir trabajando: aquí verás cuándo está listo.',
              'Si el clip no sale, la escena queda con su imagen y te avisamos.']
    if admin and clave is not None:
        costo = costo_texto(clave, segundos)
        lineas.append(f'Costo estimado: ≈{costo} USD, que se suma al consumo de IA del cliente.' if costo else
                      'Se suma al consumo de IA del cliente.')
    else:
        lineas.append('Usa tu saldo de IA del mes.')
    return lineas


def _limpiar_descripcion(texto):
    texto = ' '.join(str(texto or '').split())
    return texto[:MAX_DESCRIPCION]


def _guardar_clips(pieza, clips):
    guion = con_marca(pieza.guion, clips)
    pieza.guion = guion
    from .models import PublicacionProgramada
    PublicacionProgramada.objects.filter(pk=pieza.pk).update(guion=guion)


def _exigir_editable(usuario, pieza):
    destinos = planificador._destinos_vivos(pieza)
    if pieza.tipo != 'reel':
        raise CambioNoPermitido('Solo un reel lleva clips de video.')
    if pieza.estado != 'borrador':
        raise CambioNoPermitido('Los clips se piden con la pieza en borrador.')
    planificador.exigir_tocar(usuario, pieza, destinos)
    if pieza.video_subido:
        raise CambioNoPermitido('Este reel usa tu propio video: no lleva clips.')
    if pieza.video:
        raise CambioNoPermitido('El video ya está armado. Edita la pieza para volver a armarlo con un clip.')
    if planificador.video_en_curso(pieza):
        raise CambioNoPermitido(planificador.TEXTO_VIDEO_ARMANDOSE)
    return destinos


def pedir(usuario, pk, escena, descripcion):
    """Crea la tarea del clip para la escena `escena` (1, 2, …) tras aceptar "esto es lo que pasará". Devuelve el
    mensaje para la persona. Lanza `CambioNoPermitido` o `SinPermiso`."""
    from agents_ai import generacion_video as video
    descripcion = _limpiar_descripcion(descripcion)
    if not descripcion:
        raise CambioNoPermitido('Describe qué debe pasar en el clip.')
    texto = str(escena or '').strip()
    numero = int(texto) if texto.isascii() and texto.isdigit() and len(texto) <= 2 else 0
    with transaction.atomic():
        pieza = planificador.buscar(usuario, pk, bloquear=True)
        if pieza is None:
            raise CambioNoPermitido(planificador.NO_ENCONTRADA)
        _exigir_editable(usuario, pieza)
        faltan = planificador.faltan_guion(pieza)
        if faltan:
            raise CambioNoPermitido(f'Antes de pedir un clip: {faltan[0]}')
        medios = planificador.medios_de(pieza)
        if not 1 <= numero <= len(medios):
            raise CambioNoPermitido('Elige una escena del reel.')
        actuales = vigentes(pieza, medios)
        if generando(pieza):
            raise CambioNoPermitido('Ya se está generando un clip para este reel: espera a que termine.')
        imagen = medios[numero - 1].imagen.name
        otros = [c for c in actuales if c['imagen'] != imagen and c.get('estado') == LISTO]
        if len(otros) >= CLIPS_MAXIMO:
            raise CambioNoPermitido(f'Un reel lleva hasta {CLIPS_MAXIMO} escenas en video: quita un clip para pedir otro.')
        from autenticacion.models import Usuario
        list(Usuario.objects.select_for_update().filter(pk=planificador.cliente_de(planificador._destinos_vivos(pieza))))
        from seguridad.perfiles import es_administrador_plataforma
        perfil, clave, aviso = disponibilidad(usuario, pieza, es_administrador_plataforma(usuario))
        if aviso:
            raise CambioNoPermitido(aviso)
        if not estado_compartido.add(f'reel_clip:freno:{pieza.pk}', 1, FRENO_SEG):
            raise CambioNoPermitido(TEXTO_RECIENTE)
        segundos = duracion_clip(len(medios))
        try:
            from crm import claves_defecto, ia_disponible
            with ia_disponible.autorizar(perfil.pk, claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
                tarea = video.crear_tarea(clave, descripcion, segundos, RESOLUCION)
        except video.ErrorVideo as error:
            estado_compartido.delete(f'reel_clip:freno:{pieza.pk}')
            logger.warning('Clips del reel: la pieza %s no pudo pedir el clip (%s)', pieza.pk, error.categoria)
            raise CambioNoPermitido(TEXTO_CONTENIDO if error.categoria == 'contenido' else TEXTO_FALLO) from None
        sobrantes = [c.get('archivo') for c in clips_de(pieza) if c.get('imagen') == imagen and c.get('archivo')]
        clips = [c for c in clips_de(pieza) if c.get('imagen') != imagen]
        clips.append({'id': secrets.token_hex(8), 'imagen': imagen, 'descripcion': descripcion, 'duracion': segundos,
                      'estado': GENERANDO, 'tarea': tarea, 'clave': clave.pk, 'modelo': clave.modelo,
                      'perfil': perfil.pk, 'usuario': usuario.id, 'inicio': time.time(), 'archivo': '', 'motivo': '',
                      'consumo': False})
        _guardar_clips(pieza, clips)
        _borrar_al_confirmar(sobrantes)
    return (f'Generando el clip de la escena {numero}. Tarda unos minutos: aquí verás cuándo está listo. Después arma '
            f'el video del reel.')


def quitar(usuario, pk, clip_id):
    """Quita un clip listo o con error: la escena vuelve a su imagen y el archivo se borra."""
    with transaction.atomic():
        pieza = planificador.buscar(usuario, pk, bloquear=True)
        if pieza is None:
            raise CambioNoPermitido(planificador.NO_ENCONTRADA)
        _exigir_editable(usuario, pieza)
        clip = next((c for c in clips_de(pieza) if c['id'] == str(clip_id or '')), None)
        if clip is None:
            raise CambioNoPermitido('Ese clip ya no está.')
        if en_curso(clip):
            raise CambioNoPermitido('El clip se está generando: espera a que termine para quitarlo.')
        if clip.get('estado') == GENERANDO:
            _registrar_consumo(clip)
        _guardar_clips(pieza, [c for c in clips_de(pieza) if c['id'] != clip['id']])
        _borrar_al_confirmar([clip.get('archivo')])
    return 'Clip quitado: la escena vuelve a su imagen.'


def _almacen():
    from .models import PublicacionProgramada
    return PublicacionProgramada._meta.get_field('video').storage


def _borrar_al_confirmar(nombres):
    nombres = [n for n in nombres if n]
    if nombres:
        almacen = _almacen()
        transaction.on_commit(lambda: [_borrar(almacen, n) for n in nombres])


def _borrar(almacen, nombre):
    try:
        almacen.delete(nombre)
    except Exception as ex:
        logger.warning('Clips del reel: no se pudo borrar un clip (%s)', type(ex).__name__)


def borrar_archivos(guion):
    """Borra los MP4 de los clips de un guion (limpieza de la pieza) y registra el consumo de los que seguían
    generándose (MiniMax ya los cobró y el cron deja de consultarlos). Devuelve cuántos archivos borró."""
    almacen = _almacen()
    borrados = 0
    for clip in (guion or {}).get('clips') or []:
        if isinstance(clip, dict) and clip.get('estado') == GENERANDO and clip.get('tarea'):
            _registrar_consumo(clip)
        nombre = clip.get('archivo') if isinstance(clip, dict) else ''
        if nombre:
            _borrar(almacen, nombre)
            borrados += 1
    return borrados


def cerrar_al_descartar(pieza):
    """Al descartar la pieza (con ella bloqueada): cada clip que se generaba queda con error y su consumo se registra una
    sola vez al confirmar (MiniMax ya trabaja en él); así deja de contar como en curso sin esquivar el tope."""
    clips, cerrados = [], []
    for clip in clips_de(pieza):
        if clip.get('estado') == GENERANDO:
            clip = {**clip, 'estado': ERROR, 'motivo': TEXTO_DESCARTADA, 'consumo': True}
            cerrados.append(clip)
        clips.append(clip)
    if cerrados:
        pieza.guion = con_marca(pieza.guion, clips)
        transaction.on_commit(lambda: [_registrar_consumo(c) for c in cerrados])
    return len(cerrados)


def marcar_fallido(pieza_id, imagenes_fallidas):
    """Tras armar el reel sin un clip que falló en ffmpeg: ese clip queda con error y aviso (la escena ya usó su imagen)."""
    from .models import PublicacionProgramada
    with transaction.atomic():
        pieza = PublicacionProgramada.objects.select_for_update().filter(pk=pieza_id).first()
        if pieza is None:
            return
        clips = []
        for clip in clips_de(pieza):
            if clip.get('imagen') in imagenes_fallidas and clip.get('estado') == LISTO:
                clip = {**clip, 'estado': ERROR, 'motivo': TEXTO_EN_VIDEO}
            clips.append(clip)
        _guardar_clips(pieza, clips)


@contextmanager
def candado(ruta=None):
    import fcntl
    archivo = open(ruta or ruta_candado(), 'a+')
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


def _registrar_consumo(clip):
    """Registra el consumo del clip una sola vez aunque dos corridas lleguen juntas (marca en el estado compartido)."""
    from agents_ai import generacion_video as video
    from crm.alertas_consumo import verificar_alerta_consumo
    from crm.models import ApiKeyIA, ConsumoTokenIA
    if not estado_compartido.add(f'reel_clip:consumo:{clip["tarea"]}', 1, 7 * 86400):
        return
    clave = ApiKeyIA.objects.filter(pk=clip.get('clave')).first()
    if clave is None:
        return
    cobro = clip.get('duracion_cobro') or clip.get('duracion') or DURACION_MINIMA
    tokens = video.tokens_de_video(cobro)
    extra = {'perfil_id': clip['perfil']} if clip.get('perfil') and any(
        f.name == 'perfil' for f in ConsumoTokenIA._meta.fields) else {}
    try:
        with transaction.atomic():
            ConsumoTokenIA.objects.create(apikey=clave, tokens_entrada=0, tokens_salida=tokens, tokens_total=tokens,
                                          modelo=clip.get('modelo') or clave.modelo, origen=ORIGEN_CONSUMO,
                                          accion='generar_video', unidad='segundo',
                                          unidades=int(cobro), usuario_id=clip.get('usuario'), **extra)
            verificar_alerta_consumo(clave, tokens)
    except Exception:
        logger.exception('Clips del reel: no se pudo registrar el consumo de la tarea %s', clip['tarea'])


def descargar(enlace, destino, sesion=None):
    """Descarga el clip a `destino`. Solo https de `SUFIJOS_ENLACE`, sin redirecciones, hasta `MAX_BYTES` y
    `DESCARGA_MAX_SEG`. True si quedó entero."""
    import requests
    from agents_ai import generacion_video as video
    if not enlace or not video._enlace_valido(enlace):
        return False
    import threading
    cliente = sesion or requests
    inicio = time.monotonic()
    vencio = threading.Event()
    reloj = None
    try:
        with cliente.get(enlace, stream=True, timeout=TIEMPO_DESCARGA, allow_redirects=False) as respuesta:
            def cortar():
                vencio.set()
                try:
                    respuesta.close()
                except Exception:
                    pass
            reloj = threading.Timer(max(1, DESCARGA_MAX_SEG - (time.monotonic() - inicio)), cortar)
            reloj.daemon = True
            reloj.start()
            if respuesta.status_code != 200:
                return False
            largo = respuesta.headers.get('Content-Length')
            if largo and str(largo).isdigit() and int(largo) > MAX_BYTES:
                return False
            total = 0
            with open(destino, 'wb') as archivo:
                for trozo in respuesta.iter_content(TROZO):
                    total += len(trozo)
                    if total > MAX_BYTES or vencio.is_set() or time.monotonic() - inicio > DESCARGA_MAX_SEG:
                        return False
                    archivo.write(trozo)
    except Exception:
        return False
    finally:
        if reloj is not None:
            reloj.cancel()
    return total > 0 and not vencio.is_set()


def sondear_video(ruta, ejecutar=None):
    """Duración en segundos si `ruta` es un video que ffprobe lee (con pista de video); si no, None."""
    import json
    import subprocess
    ejecutar = ejecutar or subprocess.run
    orden = ['ffprobe', '-v', 'error', '-f', 'mp4', '-show_entries', 'format=duration:stream=codec_type', '-of', 'json',
             ruta]
    try:
        resultado = ejecutar(orden, timeout=20, capture_output=True, check=False, stdin=subprocess.DEVNULL)
        datos = json.loads(resultado.stdout or b'{}')
        duracion = float((datos.get('format') or {}).get('duration') or 0)
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
        return None
    if resultado.returncode != 0 or duracion <= 0 or not any(
            s.get('codec_type') == 'video' for s in datos.get('streams') or []):
        return None
    return duracion


def _cerrar(pieza_id, clip_id, cambios, archivo=None):
    """Aplica `cambios` al clip si sigue generándose; si ya no está, borra el archivo recién guardado."""
    from .models import PublicacionProgramada
    with transaction.atomic():
        pieza = PublicacionProgramada.objects.select_for_update().filter(pk=pieza_id).first()
        clips = clips_de(pieza) if pieza is not None else []
        if not any(c['id'] == clip_id and c.get('estado') == GENERANDO for c in clips):
            if archivo:
                _borrar(_almacen(), archivo)
            return False
        _guardar_clips(pieza, [{**c, **cambios} if c['id'] == clip_id else c for c in clips])
    return True


def _quitar_marca(pieza_id):
    """Quita una marca que quedó sin clips generándose (la pieza se bloquea y se vuelve a mirar)."""
    from .models import PublicacionProgramada
    with transaction.atomic():
        pieza = PublicacionProgramada.objects.select_for_update().filter(pk=pieza_id).first()
        if pieza is not None and isinstance(pieza.guion, dict) and MARCA_EN_CURSO in pieza.guion:
            _guardar_clips(pieza, clips_de(pieza))


def _guardar_mp4(pieza, ruta):
    from .models import PublicacionProgramada
    campo = PublicacionProgramada._meta.get_field('video')
    nombre = campo.generate_filename(pieza, f'clip_{uuid.uuid4().hex[:8]}.mp4')
    with open(ruta, 'rb') as archivo:
        return campo.storage.save(nombre, File(archivo))


def procesar_clip(pieza, clip, ahora=None, descargar_clip=None, sondear=None):
    """Una consulta de la tarea del clip. Devuelve 'en_curso', 'listo' o 'error'."""
    from agents_ai import generacion_video as video
    from crm import claves_defecto, ia_disponible
    from crm.models import ApiKeyIA
    ahora = ahora or time.time()
    vencido = ahora - float(clip.get('inicio') or 0) > ESPERA_MAX_SEG
    clave = ApiKeyIA.objects.filter(pk=clip.get('clave'), status=True).first()
    if clave is None or clave.modelo != clip.get('modelo'):
        _cerrar(pieza.pk, clip['id'], {'estado': ERROR, 'motivo': TEXTO_FALLO})
        return ERROR
    try:
        with ia_disponible.autorizar(clip.get('perfil'), claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
            situacion, enlace = video.consultar_tarea(clave, clip['tarea'])
    except video.ErrorVideo as error:
        if error.categoria in ('conexion', 'cuota') and not vencido:
            return 'en_curso'
        _cerrar(pieza.pk, clip['id'], {'estado': ERROR,
                                       'motivo': TEXTO_CONTENIDO if error.categoria == 'contenido' else TEXTO_FALLO})
        return ERROR
    if situacion == 'en_curso':
        if vencido:
            _cerrar(pieza.pk, clip['id'], {'estado': ERROR, 'motivo': TEXTO_TARDO})
            return ERROR
        return 'en_curso'
    _registrar_consumo(clip)
    carpeta = tempfile.mkdtemp(prefix='reel_clip_')
    try:
        ruta = os.path.join(carpeta, 'clip.mp4')
        if not (descargar_clip or descargar)(enlace, ruta) or (sondear or sondear_video)(ruta) is None:
            _cerrar(pieza.pk, clip['id'], {'estado': ERROR, 'motivo': TEXTO_DESCARGA, 'consumo': True})
            return ERROR
        nombre = _guardar_mp4(pieza, ruta)
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)
    if not _cerrar(pieza.pk, clip['id'], {'estado': LISTO, 'archivo': nombre, 'consumo': True, 'motivo': ''}, nombre):
        return ERROR
    return LISTO


def procesar_clips(ruta=None, ahora=None, **opciones):
    """Una corrida: consulta cada clip que se está generando. Devuelve un resumen."""
    from .models import PublicacionProgramada
    resumen = {'ocupado': False, 'listos': 0, 'errores': 0, 'en_curso': 0}
    with candado(ruta) as tengo:
        if not tengo:
            resumen['ocupado'] = True
            return resumen
        piezas = (PublicacionProgramada.objects.filter(tipo='reel', guion__has_key=MARCA_EN_CURSO)
                  .order_by('pk').only('pk', 'guion', 'usuario_creacion'))
        for pieza in piezas.iterator():
            if not any(c.get('estado') == GENERANDO for c in clips_de(pieza)):
                _quitar_marca(pieza.pk)
                continue
            for clip in clips_de(pieza):
                if clip.get('estado') != GENERANDO:
                    continue
                if vencido(clip, ahora):
                    _registrar_consumo(clip)
                    _cerrar(pieza.pk, clip['id'], {'estado': ERROR, 'motivo': TEXTO_FALLO, 'consumo': True})
                    resumen['errores'] += 1
                    continue
                try:
                    resultado = procesar_clip(pieza, clip, ahora, **opciones)
                except Exception as ex:
                    logger.error('Clips del reel: la pieza %s falló al revisar su clip (%s)', pieza.pk, type(ex).__name__)
                    continue
                clave = {'listo': 'listos', 'error': 'errores'}.get(resultado, 'en_curso')
                resumen[clave] += 1
    return resumen
