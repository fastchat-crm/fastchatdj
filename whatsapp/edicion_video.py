"""«Editar video» de Generar con IA (línea de tiempo tipo Canva, sin gastar IA): escenas de video e imagen que se reordenan,
se recortan y se unen con transiciones, textos y subtítulos con tiempo, música opcional y 9:16 de salida. Aquí vive lo que no
es de la petición web: las fuentes subidas, la validación de la edición y la orden de ffmpeg. El armado final va en segundo
plano (`whatsapp/edicion_video_cola.py`, el cron `armar_reels.py`) y los subtítulos automáticos con faster-whisper están en
`whatsapp/edicion_subtitulos.py`. Ver .ai/docs/planificador_contenido.md § Editar video.

La edición es un JSON (`limpiar`) que se guarda en el borrador (`datos['edicion']`), sin campos nuevos:
  {escenas: [{fuente, tipo, entrada, salida | duracion, transicion, silencio, audio, clip}], textos: [{texto, inicio, fin, posicion,
  animacion, color, x, y, tam}], subtitulos: [{texto, inicio, fin}], audios: [{fuente | token, tipo, inicio, entrada, salida,
  volumen, fade_in, fade_out, repetir}], mantener_audio}   (escenas de video: también velocidad y volumen)
Todos los tiempos son del video armado (segundos). La transición de una escena es la que la une con la anterior y solapa
`DUR_TRANSICION` segundos (menos si la escena es corta), así que `tiempos` da el inicio y el fin reales de cada una.
Las fuentes siempre están en `media/editar_video/u<id>/<32 hex>.<ext>`: el nombre lo pone el servidor, nunca la persona.
"""
import io
import logging
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time

from . import crear_con_ia, reel
from .crear_con_ia import ErrorIA

logger = logging.getLogger(__name__)

ALTO_REF = reel.ALTO
DIR_FUENTES = 'editar_video'
MAX_ESCENAS = 12
MAX_SEGUNDOS = 90
MAX_TEXTOS = 30
MAX_SUBTITULOS = 150
MAX_BYTES_CLIP = 100 * 1024 * 1024
MAX_BYTES_IMAGEN = 20 * 1024 * 1024
MAX_SEGUNDOS_CLIP = 30 * 60
MINIMO_ESCENA = 0.5
DURACION_IMAGEN = 4.0
MAXIMA_IMAGEN = 15.0
DUR_TRANSICION = 0.5
logger = logging.getLogger(__name__)

ANCHO, ALTO, FPS = reel.ANCHO, reel.ALTO, reel.FPS
EXTENSIONES_VIDEO = ('mp4', 'mov', 'webm')
EXTENSIONES_IMAGEN = ('jpg', 'jpeg', 'png', 'webp')
CODECS_VIDEO = ('h264', 'hevc', 'vp8', 'vp9', 'av1', 'mpeg4')
CODECS_AUDIO = ('aac', 'mp3', 'opus', 'vorbis', 'pcm_s16le', 'flac', 'ac3', 'eac3')
FORMATOS_CONTENEDOR = ('mov', 'mp4', 'matroska', 'webm')
RE_FUENTE = re.compile(r'^[0-9a-f]{32}\.(mp4|mov|webm|jpg|mp3|wav|m4a)$')
EXTENSIONES_AUDIO = ('mp3', 'wav', 'm4a')
VELOCIDADES = (0.5, 1.0, 1.5, 2.0)
TIPOS_AUDIO = ('audio', 'musica', 'voz', 'efecto')
MAX_PISTAS_AUDIO = 8
MAX_CUADROS = 24
ALTO_CUADRO = 120
TOPE_CUADROS_SEG = 45
RE_TIRA = re.compile(r'^(?P<base>[0-9a-f]{32})_t(?P<n>\d+)_(?P<ancho>\d+)\.jpg$')
MAX_BYTES_AUDIO = 30 * 1024 * 1024
MAX_SEGUNDOS_AUDIO = 10 * 60
TAM_TEXTO = (1.5, 8.0)
TAM_TEXTO_DEFECTO = 64 / ALTO_REF * 100
TAM_SUBTITULO = 50 / ALTO_REF * 100
TRANSICIONES = {'ninguna': '', 'fundido': 'fade', 'deslizar': 'slideleft', 'zoom': 'zoomin'}
POSICIONES = ('arriba', 'centro', 'abajo')
ANIMACIONES = ('aparecer', 'subir')
COLORES = ('principal', 'secundario', 'acento', 'oscuro', 'blanco')
MAX_TEXTO = 120
MARGEN_X = 8.0
ZONA_SUP_PCT = round(reel.ZONA_SUPERIOR * 100 / reel.ALTO, 2)
ZONA_INF_PCT = round(reel.ZONA_INFERIOR * 100 / reel.ALTO, 2)
MAX_SUBTITULO = 90
TEXTO_SIN_ESCENAS = 'Agrega al menos una escena: sube un clip o una imagen.'
TEXTO_MUCHAS_ESCENAS = f'Una edición lleva hasta {MAX_ESCENAS} escenas.'
TEXTO_MUY_LARGO = f'El video no puede pasar de {MAX_SEGUNDOS} segundos: recorta las escenas o quita alguna.'
TEXTO_EDICION_INVALIDA = 'No se pudo leer la edición. Recarga la página e inténtalo de nuevo.'
TEXTO_FUENTE_FALTA = 'Falta un clip o una imagen de la edición: vuelve a subirlo y a ponerlo en la escena.'
TEXTO_ARCHIVO = ('Sube un clip MP4, MOV o WebM de hasta 100 MB, una imagen JPG, PNG o WebP de hasta 20 MB, o un audio MP3, '
                 'WAV o M4A de hasta 30 MB.')
TEXTO_AUDIO = 'No se pudo leer ese audio. Usa un MP3, WAV o M4A normal de hasta 10 minutos y 30 MB.'
TEXTO_DERECHOS = 'Marca que tienes los derechos de este audio antes de subirlo.'
TEXTO_AUDIO_FALTA = 'Falta un audio de la edición: vuelve a subirlo o a crearlo.'
TEXTO_SIN_CUADRO = 'No se pudo sacar ese cuadro del clip. Elige otro momento.'
TEXTO_MUCHAS_PISTAS = f'Una edición lleva hasta {MAX_PISTAS_AUDIO} pistas de audio.'
TEXTO_CLIP_RARO = 'No se pudo leer ese clip. Usa un MP4, MOV o WebM normal (un video y, si tiene, un audio).'
TEXTO_CLIP_LARGO = f'Ese clip dura más de {MAX_SEGUNDOS_CLIP // 60} minutos: recórtalo antes de subirlo.'
TEXTO_IMAGEN = 'No pudimos leer esa imagen. Sube un JPG, PNG o WebP de hasta 20 MB.'
TEXTO_MUCHOS_TEXTOS = f'Una edición lleva hasta {MAX_TEXTOS} textos y {MAX_SUBTITULOS} subtítulos.'


def carpeta_de(usuario):
    return f'{DIR_FUENTES}/u{usuario.pk}'


def ruta_fuente(usuario, fuente):
    """Ruta (en el almacenamiento) de una fuente de la persona, o '' si el nombre no es uno de los que pone el servidor."""
    return f'{carpeta_de(usuario)}/{fuente}' if RE_FUENTE.match(str(fuente or '')) else ''


def ruta_absoluta(usuario, fuente):
    from django.core.files.storage import default_storage
    ruta = ruta_fuente(usuario, fuente)
    if not ruta or not default_storage.exists(ruta):
        return ''
    return default_storage.path(ruta)


def sondear_clip(ruta, ejecutar=subprocess.run):
    """{duracion, ancho, alto, audio, codec} de un clip con ffprobe, o None si no cumple: un contenedor conocido, un solo
    video de un códec normal y como máximo un audio de un códec normal (sin datos, subtítulos ni adjuntos)."""
    import json
    orden = ['ffprobe', '-v', 'error', '-show_entries', 'format=format_name,duration:stream=index,codec_type,codec_name',
             '-of', 'json', ruta]
    try:
        resultado = ejecutar(orden, timeout=20, capture_output=True, check=False, stdin=subprocess.DEVNULL)
        datos = json.loads(resultado.stdout or b'{}')
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if resultado.returncode != 0:
        return None
    streams = datos.get('streams') or []
    videos = [s for s in streams if s.get('codec_type') == 'video']
    audios = [s for s in streams if s.get('codec_type') == 'audio']
    otros = [s for s in streams if s.get('codec_type') not in ('video', 'audio')]
    formatos = str((datos.get('format') or {}).get('format_name') or '').split(',')
    if (len(videos) != 1 or len(audios) > 1 or otros or videos[0].get('codec_name') not in CODECS_VIDEO
            or (audios and audios[0].get('codec_name') not in CODECS_AUDIO)
            or not any(f in FORMATOS_CONTENEDOR for f in formatos)):
        return None
    medidas = reel.sondear_video(ruta, ejecutar=ejecutar)
    if medidas is None:
        return None
    return {'duracion': round(medidas['duracion'], 2), 'ancho': medidas['ancho'], 'alto': medidas['alto'],
            'audio': bool(audios), 'codec': medidas['codec']}


def _miniatura(ruta_video, destino):
    from . import arte_video
    try:
        jpeg = arte_video.cuadro(ruta_video)
    except arte_video.ErrorVideo:
        return False
    with open(destino, 'wb') as archivo:
        archivo.write(jpeg)
    return True


def guardar_subida(usuario, archivo, derechos=False):
    """«Subir clip o imagen»: valida tamaño, extensión y contenido (ffprobe en un clip, Pillow en una imagen) y lo deja en la
    carpeta de la persona con un nombre propio. Devuelve {fuente, tipo, duracion, ancho, alto, audio, url, miniatura}. Lanza
    `ErrorIA` (aviso en español)."""
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage
    from PIL import Image
    crear_con_ia._marca_y_permiso(usuario, [])
    nombre = os.path.basename(str(getattr(archivo, 'name', '') or ''))
    extension = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''
    tamano = getattr(archivo, 'size', 0) or 0
    if archivo is None or not tamano:
        raise ErrorIA(TEXTO_ARCHIVO)
    base = secrets.token_hex(16)
    if extension in EXTENSIONES_AUDIO:
        return _guardar_audio(usuario, archivo, nombre, extension, tamano, base, derechos)
    if extension in EXTENSIONES_IMAGEN:
        if tamano > MAX_BYTES_IMAGEN:
            raise ErrorIA(TEXTO_ARCHIVO)
        try:
            with Image.open(archivo) as imagen:
                imagen.load()
                imagen = imagen.convert('RGB')
                imagen.thumbnail((2160, 2160))
                salida = io.BytesIO()
                imagen.save(salida, 'JPEG', quality=90)
                ancho, alto = imagen.size
        except (OSError, ValueError, Image.DecompressionBombError):
            raise ErrorIA(TEXTO_IMAGEN) from None
        ruta = default_storage.save(f'{carpeta_de(usuario)}/{base}.jpg', ContentFile(salida.getvalue()))
        return {'fuente': os.path.basename(ruta), 'tipo': 'imagen', 'duracion': DURACION_IMAGEN, 'ancho': ancho,
                'alto': alto, 'audio': False, 'url': default_storage.url(ruta), 'miniatura': default_storage.url(ruta)}
    if extension not in EXTENSIONES_VIDEO or tamano > MAX_BYTES_CLIP:
        raise ErrorIA(TEXTO_ARCHIVO)
    ruta = default_storage.save(f'{carpeta_de(usuario)}/{base}.{extension}', archivo)
    medidas = sondear_clip(default_storage.path(ruta))
    if medidas is None or medidas['duracion'] < MINIMO_ESCENA:
        default_storage.delete(ruta)
        raise ErrorIA(TEXTO_CLIP_RARO)
    if medidas['duracion'] > MAX_SEGUNDOS_CLIP:
        default_storage.delete(ruta)
        raise ErrorIA(TEXTO_CLIP_LARGO)
    miniatura = f'{carpeta_de(usuario)}/{base}.jpg'
    if _miniatura(default_storage.path(ruta), default_storage.path(miniatura)):
        url_miniatura = default_storage.url(miniatura)
    else:
        url_miniatura = ''
    return {'fuente': os.path.basename(ruta), 'tipo': 'video', 'url': default_storage.url(ruta), 'miniatura': url_miniatura,
            **{c: medidas[c] for c in ('duracion', 'ancho', 'alto', 'audio')}}


def _nombre_visible(nombre):
    """El nombre del archivo subido solo para mostrarlo (letras, números, espacios, punto, guion y guion bajo, hasta 60)."""
    limpio = re.sub(r'[^\w .\-]', '', os.path.splitext(os.path.basename(str(nombre or '')))[0], flags=re.UNICODE)
    return ' '.join(limpio.split())[:60] or 'Mi audio'


def sondear_audio(ruta, ejecutar=subprocess.run):
    """{duracion, codec} de un audio con ffprobe, o None si no cumple: solo audio (sin video, datos ni subtítulos; se tolera la
    carátula de un MP3), de un códec normal y un contenedor conocido."""
    import json
    orden = ['ffprobe', '-v', 'error', '-show_entries', 'format=format_name,duration:stream=codec_type,codec_name:'
             'stream_disposition=attached_pic', '-of', 'json', ruta]
    try:
        resultado = ejecutar(orden, timeout=20, capture_output=True, check=False, stdin=subprocess.DEVNULL)
        datos = json.loads(resultado.stdout or b'{}')
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if resultado.returncode != 0:
        return None
    streams = datos.get('streams') or []
    audios = [s for s in streams if s.get('codec_type') == 'audio']
    otros = [s for s in streams if s.get('codec_type') != 'audio'
             and not (s.get('codec_type') == 'video' and (s.get('disposition') or {}).get('attached_pic'))]
    formatos = str((datos.get('format') or {}).get('format_name') or '').split(',')
    try:
        duracion = float((datos.get('format') or {}).get('duration') or 0)
    except (TypeError, ValueError):
        return None
    if (len(audios) != 1 or otros or audios[0].get('codec_name') not in CODECS_AUDIO or duracion <= 0
            or not any(f in ('mp3', 'wav', 'mov', 'mp4', 'm4a', 'flac', 'ogg') for f in formatos)):
        return None
    return {'duracion': round(duracion, 2), 'codec': audios[0].get('codec_name')}


def _guardar_audio(usuario, archivo, nombre, extension, tamano, base, derechos):
    """Sube un audio propio (MP3, WAV o M4A): pide la declaración de derechos, valida tamaño y contenido con ffprobe y lo deja
    en la carpeta de la persona con un nombre del servidor. Devuelve {fuente, tipo: 'audio', duracion, nombre, url}."""
    from django.core.files.storage import default_storage
    if tamano > MAX_BYTES_AUDIO:
        raise ErrorIA(TEXTO_AUDIO)
    if not derechos:
        raise ErrorIA(TEXTO_DERECHOS)
    ruta = default_storage.save(f'{carpeta_de(usuario)}/{base}.{extension}', archivo)
    medidas = sondear_audio(default_storage.path(ruta))
    if medidas is None or medidas['duracion'] < 0.5 or medidas['duracion'] > MAX_SEGUNDOS_AUDIO:
        default_storage.delete(ruta)
        raise ErrorIA(TEXTO_AUDIO)
    return {'fuente': os.path.basename(ruta), 'tipo': 'audio', 'duracion': medidas['duracion'], 'audio': True,
            'nombre': _nombre_visible(nombre), 'url': default_storage.url(ruta)}


def copiar_video(usuario, ruta_origen):
    """Copia un video que ya existe en el almacenamiento (el de una pieza o de un borrador) a la carpeta de la persona para
    editarlo sin tocar el original. Devuelve la misma ficha que `guardar_subida` o lanza `ErrorIA`."""
    from django.core.files import File
    from django.core.files.storage import default_storage
    if not ruta_origen or not default_storage.exists(ruta_origen):
        raise ErrorIA(TEXTO_FUENTE_FALTA)
    with default_storage.open(ruta_origen, 'rb') as origen:
        origen.name = os.path.basename(ruta_origen)
        extension = ruta_origen.rsplit('.', 1)[-1].lower()
        if extension not in EXTENSIONES_VIDEO:
            raise ErrorIA(TEXTO_ARCHIVO)
        archivo = File(origen, name=f'copia.{extension}')
        archivo.size = default_storage.size(ruta_origen)
        return guardar_subida(usuario, archivo)


def _orden_cuadro(ruta, segundo, destino, alto):
    return ['nice', '-n', '19', 'ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-ss', f'{segundo:.3f}', '-i', ruta,
            '-frames:v', '1', '-an', *(['-vf', f'scale=-2:{alto}'] if alto else []), '-q:v', '4' if alto else '2', destino]


def _clip_de(usuario, fuente):
    """(ruta absoluta, medidas) de un clip de la persona, o lanza `ErrorIA`."""
    if fuente.rsplit('.', 1)[-1] not in EXTENSIONES_VIDEO:
        raise ErrorIA(TEXTO_FUENTE_FALTA)
    ruta = ruta_absoluta(usuario, fuente)
    medidas = sondear_clip(ruta) if ruta else None
    if medidas is None:
        raise ErrorIA(TEXTO_FUENTE_FALTA)
    return ruta, medidas


def tira_de_cuadros(usuario, fuente, ejecutar=subprocess.run):
    """La tira de cuadros de un clip para la línea de tiempo: un solo JPEG con hasta `MAX_CUADROS` cuadros repartidos en todo el
    clip (uno cada ~1,5 s), hecha con ffmpeg y guardada junto al clip (`<fuente>_t<n>_<ancho>.jpg`) para no repetirla. Devuelve
    {url, cuadros, ancho, alto, duracion}. Lanza `ErrorIA`."""
    from django.core.files.storage import default_storage
    from PIL import Image
    ruta, medidas = _clip_de(usuario, fuente)
    base = fuente.rsplit('.', 1)[0]
    carpeta = carpeta_de(usuario)
    existentes = [m for m in (RE_TIRA.match(n) for n in default_storage.listdir(carpeta)[1]) if m and m.group('base') == base]
    if existentes:
        m = existentes[0]
        return {'url': default_storage.url(f'{carpeta}/{m.group(0)}'), 'cuadros': int(m.group('n')), 'ancho': int(m.group('ancho')),
                'alto': ALTO_CUADRO, 'duracion': medidas['duracion']}
    cantidad = int(min(MAX_CUADROS, max(4, round(medidas['duracion'] / 1.5))))
    temporal = tempfile.mkdtemp(prefix='edvid_')
    try:
        imagenes, limite = [], time.monotonic() + TOPE_CUADROS_SEG
        for k in range(cantidad):
            destino = os.path.join(temporal, f'{k}.jpg')
            if time.monotonic() < limite:
                try:
                    ejecutar(_orden_cuadro(ruta, (k + 0.5) * medidas['duracion'] / cantidad, destino, ALTO_CUADRO), timeout=15,
                             capture_output=True, check=False, stdin=subprocess.DEVNULL)
                except (OSError, subprocess.TimeoutExpired):
                    logger.warning('Editar video: no se pudo sacar un cuadro de la tira')
            try:
                with Image.open(destino) as cuadro:
                    imagenes.append(cuadro.convert('RGB'))
            except (OSError, ValueError):
                imagenes.append(None)
        validos = [i for i in imagenes if i is not None]
        if not validos:
            raise ErrorIA(TEXTO_SIN_CUADRO)
        ancho = validos[0].width
        tira = Image.new('RGB', (ancho * cantidad, ALTO_CUADRO), (20, 22, 26))
        for k, imagen in enumerate(imagenes):
            if imagen is not None:
                tira.paste(imagen.resize((ancho, ALTO_CUADRO)), (k * ancho, 0))
        salida = io.BytesIO()
        tira.save(salida, 'JPEG', quality=70)
    finally:
        shutil.rmtree(temporal, ignore_errors=True)
    from django.core.files.base import ContentFile
    nombre = default_storage.save(f'{carpeta}/{base}_t{cantidad}_{ancho}.jpg', ContentFile(salida.getvalue()))
    return {'url': default_storage.url(nombre), 'cuadros': cantidad, 'ancho': ancho, 'alto': ALTO_CUADRO, 'duracion': medidas['duracion']}


def congelar_cuadro(usuario, fuente, segundo, ejecutar=subprocess.run):
    """«Congelar cuadro»: saca el cuadro del clip en `segundo` (del clip original) a tamaño completo y lo guarda como una imagen
    más de la persona. Devuelve la misma ficha que `guardar_subida` (una imagen). Lanza `ErrorIA`."""
    from django.core.files.base import ContentFile
    ruta, medidas = _clip_de(usuario, fuente)
    instante = _numero(segundo, 0, max(0, medidas['duracion'] - 0.05), 0)
    temporal = tempfile.mkdtemp(prefix='edvid_')
    try:
        destino = os.path.join(temporal, 'cuadro.jpg')
        try:
            ejecutar(_orden_cuadro(ruta, instante, destino, 0), timeout=30, capture_output=True, check=False, stdin=subprocess.DEVNULL)
            with open(destino, 'rb') as archivo:
                contenido = archivo.read()
        except (OSError, subprocess.TimeoutExpired):
            raise ErrorIA(TEXTO_SIN_CUADRO) from None
    finally:
        shutil.rmtree(temporal, ignore_errors=True)
    if not contenido:
        raise ErrorIA(TEXTO_SIN_CUADRO)
    archivo = ContentFile(contenido, name='cuadro.jpg')
    return guardar_subida(usuario, archivo)


def _numero(valor, minimo, maximo, defecto):
    try:
        numero = float(str(valor).replace(',', '.')) if isinstance(valor, str) else float(valor)
    except (TypeError, ValueError):
        return defecto
    if numero != numero or numero in (float('inf'), float('-inf')):
        return defecto
    return round(min(max(numero, minimo), maximo), 2)


def _texto(valor, maximo):
    return ' '.join(str(valor or '').replace('\r', '\n').replace('\n', ' ').split())[:maximo]


def limpiar(crudo, usuario):
    """La edición validada: escenas con su fuente real (existente y de la persona), recortes dentro del clip, transiciones,
    textos y subtítulos acotados, música y volumen. Lanza `ErrorIA`; todo lo que no se reconoce se descarta o se lleva a un
    valor seguro."""
    import json
    try:
        datos = json.loads(crudo) if isinstance(crudo, str) else crudo
    except ValueError:
        raise ErrorIA(TEXTO_EDICION_INVALIDA) from None
    if not isinstance(datos, dict):
        raise ErrorIA(TEXTO_EDICION_INVALIDA)
    crudas = datos.get('escenas') if isinstance(datos.get('escenas'), list) else []
    if not crudas:
        raise ErrorIA(TEXTO_SIN_ESCENAS)
    if len(crudas) > MAX_ESCENAS:
        raise ErrorIA(TEXTO_MUCHAS_ESCENAS)
    escenas = []
    for cruda in crudas:
        if not isinstance(cruda, dict):
            raise ErrorIA(TEXTO_EDICION_INVALIDA)
        fuente = str(cruda.get('fuente') or '')
        absoluta = ruta_absoluta(usuario, fuente)
        if not absoluta or fuente.rsplit('.', 1)[-1] in EXTENSIONES_AUDIO:
            raise ErrorIA(TEXTO_FUENTE_FALTA)
        transicion = cruda.get('transicion') if cruda.get('transicion') in TRANSICIONES else 'ninguna'
        if fuente.endswith('.jpg'):
            escenas.append({'fuente': fuente, 'tipo': 'imagen', 'duracion': _numero(
                cruda.get('duracion'), MINIMO_ESCENA, MAXIMA_IMAGEN, DURACION_IMAGEN), 'transicion': transicion})
            continue
        medidas = sondear_clip(absoluta)
        if medidas is None:
            raise ErrorIA(TEXTO_CLIP_RARO)
        entrada = _numero(cruda.get('entrada'), 0, max(0, medidas['duracion'] - MINIMO_ESCENA), 0)
        salida = _numero(cruda.get('salida'), entrada + MINIMO_ESCENA, medidas['duracion'], medidas['duracion'])
        velocidad = _numero(cruda.get('velocidad'), 0.5, 2.0, 1.0)
        escenas.append({'fuente': fuente, 'tipo': 'video', 'entrada': entrada, 'salida': salida, 'transicion': transicion,
                        'silencio': bool(cruda.get('silencio')), 'audio': medidas['audio'], 'clip': medidas['duracion'],
                        'velocidad': velocidad if velocidad in VELOCIDADES else 1.0,
                        'volumen': _numero(cruda.get('volumen'), 0, 2, 1.0)})
    escenas[0]['transicion'] = 'ninguna'
    total = tiempos(escenas)[-1][1]
    if total > MAX_SEGUNDOS + 0.01:
        raise ErrorIA(TEXTO_MUY_LARGO)
    textos, subtitulos = [], []
    for cruda in (datos.get('textos') if isinstance(datos.get('textos'), list) else []):
        if isinstance(cruda, dict) and _texto(cruda.get('texto'), MAX_TEXTO):
            inicio = _numero(cruda.get('inicio'), 0, total, 0)
            fin = min(_numero(cruda.get('fin'), 0, total, min(total, inicio + 3)), total)
            if fin <= inicio:
                continue
            texto = {'texto': _texto(cruda.get('texto'), MAX_TEXTO), 'inicio': inicio, 'fin': fin,
                     'posicion': cruda.get('posicion') if cruda.get('posicion') in POSICIONES else 'abajo',
                     'animacion': cruda.get('animacion') if cruda.get('animacion') in ANIMACIONES else 'aparecer',
                     'color': cruda.get('color') if cruda.get('color') in COLORES else 'principal'}
            if cruda.get('x') is not None and cruda.get('y') is not None:
                texto['x'] = _numero(cruda.get('x'), MARGEN_X, 100 - MARGEN_X, 50)
                texto['y'] = _numero(cruda.get('y'), ZONA_SUP_PCT, 100 - ZONA_INF_PCT, 50)
            if cruda.get('tam') is not None:
                texto['tam'] = _numero(cruda.get('tam'), TAM_TEXTO[0], TAM_TEXTO[1], round(TAM_TEXTO_DEFECTO, 2))
            textos.append(texto)
    for cruda in (datos.get('subtitulos') if isinstance(datos.get('subtitulos'), list) else []):
        if isinstance(cruda, dict) and _texto(cruda.get('texto'), MAX_SUBTITULO):
            inicio = _numero(cruda.get('inicio'), 0, total, 0)
            fin = min(_numero(cruda.get('fin'), 0, total, min(total, inicio + 2)), total)
            if fin <= inicio:
                continue
            subtitulos.append({'texto': _texto(cruda.get('texto'), MAX_SUBTITULO), 'inicio': inicio, 'fin': fin})
    if len(textos) > MAX_TEXTOS or len(subtitulos) > MAX_SUBTITULOS:
        raise ErrorIA(TEXTO_MUCHOS_TEXTOS)
    audios = _limpiar_audios(datos.get('audios'), usuario, total)
    musica = datos.get('musica') if isinstance(datos.get('musica'), dict) else {}
    token = str(musica.get('token') or '') if crear_con_ia.RE_TOKEN.match(str(musica.get('token') or '')) else ''
    return {'escenas': escenas, 'textos': textos, 'subtitulos': subtitulos, 'audios': audios,
            'musica': {'token': token, 'volumen': _numero(musica.get('volumen'), 0, 1, 0.3)} if token else {},
            'mantener_audio': datos.get('mantener_audio') is not False, 'total': round(total, 2)}


def _limpiar_audios(crudo, usuario, total):
    """Las pistas de audio validadas: cada una con su fuente real (un audio subido a la carpeta de la persona o una música ya
    creada o subida en Crear con IA), el tramo que se usa, dónde empieza en el video, volumen y fundidos."""
    from . import musica_crear_ia
    if not isinstance(crudo, list):
        return []
    if len(crudo) > MAX_PISTAS_AUDIO:
        raise ErrorIA(TEXTO_MUCHAS_PISTAS)
    salida = []
    for cruda in crudo:
        if not isinstance(cruda, dict):
            continue
        token = str(cruda.get('token') or '')
        fuente = str(cruda.get('fuente') or '')
        if token:
            guardada = musica_crear_ia.buscar(usuario, token) if crear_con_ia.RE_TOKEN.match(token) else None
            from django.core.files.storage import default_storage
            if guardada is None or not default_storage.exists(guardada['ruta']):
                raise ErrorIA(TEXTO_AUDIO_FALTA)
            absoluta = default_storage.path(guardada['ruta'])
            origen = {'token': token, 'url': default_storage.url(guardada['ruta'])}
        else:
            if fuente.rsplit('.', 1)[-1] not in EXTENSIONES_AUDIO:
                raise ErrorIA(TEXTO_AUDIO_FALTA)
            absoluta = ruta_absoluta(usuario, fuente)
            if not absoluta:
                raise ErrorIA(TEXTO_AUDIO_FALTA)
            origen = {'fuente': fuente}
        medidas = sondear_audio(absoluta)
        if medidas is None:
            raise ErrorIA(TEXTO_AUDIO)
        tipo = cruda.get('tipo') if cruda.get('tipo') in TIPOS_AUDIO else ('musica' if token else 'audio')
        entrada = _numero(cruda.get('entrada'), 0, max(0, medidas['duracion'] - 0.2), 0)
        salida_pista = _numero(cruda.get('salida'), entrada + 0.2, medidas['duracion'], medidas['duracion'])
        largo = salida_pista - entrada
        salida.append({**origen, 'tipo': tipo, 'nombre': _texto(cruda.get('nombre'), 60) or 'Audio',
                       'inicio': _numero(cruda.get('inicio'), 0, MAX_SEGUNDOS, 0), 'entrada': entrada, 'salida': salida_pista,
                       'duracion': medidas['duracion'], 'volumen': _numero(cruda.get('volumen'), 0, 2, 1.0),
                       'fade_in': _numero(cruda.get('fade_in'), 0, min(10, largo), 0),
                       'fade_out': _numero(cruda.get('fade_out'), 0, min(10, largo), 0),
                       'repetir': bool(cruda.get('repetir')) if 'repetir' in cruda else tipo == 'musica'})
    return salida


def superposicion(escena_anterior, escena):
    """Segundos que `escena` solapa con la anterior por su transición."""
    if escena_anterior is None or escena.get('transicion', 'ninguna') == 'ninguna':
        return 0.0
    return round(min(DUR_TRANSICION, duracion_escena(escena_anterior) / 2, duracion_escena(escena) / 2), 3)


def duracion_escena(escena):
    """Segundos que dura la escena en el video armado: la imagen, su duración; el clip, lo recortado entre la velocidad."""
    if escena.get('tipo') == 'imagen':
        return float(escena['duracion'])
    return (float(escena['salida']) - float(escena['entrada'])) / float(escena.get('velocidad') or 1.0)


def tiempos(escenas):
    """[(inicio, fin)] de cada escena en el video armado, con el solape de las transiciones."""
    salida, inicio = [], 0.0
    for i, escena in enumerate(escenas):
        if i:
            inicio = salida[-1][1] - superposicion(escenas[i - 1], escena)
        salida.append((round(inicio, 3), round(inicio + duracion_escena(escena), 3)))
    return salida


def _color_ffmpeg(hexa, alfa=None):
    cuerpo = '0x' + str(hexa).lstrip('#').upper()
    return f'{cuerpo}@{alfa}' if alfa is not None else cuerpo


def _envolver(texto, ancho_caracteres, max_lineas):
    import textwrap
    lineas = textwrap.wrap(texto, width=ancho_caracteres) or ['']
    if len(lineas) > max_lineas:
        lineas = lineas[:max_lineas]
        lineas[-1] = lineas[-1][:max(1, ancho_caracteres - 1)] + '…'
    return '\n'.join(lineas)


def _capas_de_texto(edicion, carpeta, colores, escala, ruta_fuente, ancho=ANCHO, alto=ALTO):
    """Filtros `drawtext` de los textos con tiempo y de los subtítulos, con el texto en archivos (sin escapes). Los textos
    quedan dentro de la zona segura de `reel.py` (arriba, centro o abajo); los subtítulos van abajo, en caja de la marca."""
    from . import arte_compositor
    filtros = []
    margen_alto = int(reel.ZONA_SUPERIOR * escala)
    margen_bajo = int(reel.ZONA_INFERIOR * escala)
    elementos = [dict(t, tipo='texto') for t in edicion['textos']] + [dict(s, tipo='subtitulo', posicion='abajo',
                                                                            animacion='aparecer', color='principal')
                                                                   for s in edicion['subtitulos']]
    for indice, elemento in enumerate(elementos):
        subtitulo = elemento['tipo'] == 'subtitulo'
        por_cien = elemento.get('tam') or (TAM_SUBTITULO if subtitulo else TAM_TEXTO_DEFECTO)
        tamano = max(10, int(por_cien / 100 * alto))
        caracteres = max(8, int(0.84 * ancho / (0.58 * tamano)))
        archivo = os.path.join(carpeta, f'texto_{indice}.txt')
        with open(archivo, 'w', encoding='utf-8') as salida:
            salida.write(_envolver(elemento['texto'], caracteres, 2 if subtitulo else 4))
        caja = colores.get(elemento['color']) or colores['principal']
        texto_rgb = arte_compositor.mejor_texto(arte_compositor.luminancia(arte_compositor.hex_a_rgb(caja)))
        color_texto = '0x%02X%02X%02X' % tuple(texto_rgb)
        a, b = float(elemento['inicio']), float(elemento['fin'])
        aparece = f'min(1,max(0,(t-{a:.2f})/0.35))'
        y_base = {'arriba': str(margen_alto), 'centro': '(h-text_h)/2', 'abajo': f'h-{margen_bajo}-text_h'}[elemento['posicion']]
        x_expr = '(w-text_w)/2'
        if elemento.get('x') is not None and elemento.get('y') is not None:
            x_expr = f"min(max({elemento['x'] / 100:.4f}*w-text_w/2,{int(ancho * 0.03)}),w-{int(ancho * 0.03)}-text_w)"
            y_base = f"min(max({elemento['y'] / 100:.4f}*h-text_h/2,{margen_alto}),h-{margen_bajo}-text_h)"
        y = f"({y_base})+{int(60 * escala)}*(1-{aparece})" if elemento['animacion'] == 'subir' else y_base
        filtros.append(
            f"drawtext=fontfile='{ruta_fuente}':textfile='{archivo}':fontsize={tamano}:"
            f"fontcolor={color_texto}:box=1:boxcolor={_color_ffmpeg(caja, 0.88)}:boxborderw={max(4, int(22 * escala))}:"
            f"line_spacing={max(2, int(10 * escala))}:x='{x_expr}':y='{y}':alpha='{aparece}':"
            f"enable='between(t,{a:.2f},{b:.2f})'")
    return filtros


def comando(edicion, rutas, carpeta, salida, colores, musica=None, ancho=ANCHO, alto=ALTO, hilos=reel.HILOS,
            tope=reel.TOPE_SEG, ruta_fuente=reel.FUENTE, rutas_audio=None):
    """(orden de ffmpeg, duración total). `rutas` es la ruta absoluta de cada escena, en el mismo orden; `musica`, la ruta de
    la pista (o None); `colores` {principal, secundario, acento, oscuro, blanco} en #rrggbb. La orden lleva `timeout` y
    `nice` como el armado de reels, con `-threads` acotados. `ancho` y `alto` valen 1080×1920 salvo en las pruebas."""
    escenas = edicion['escenas']
    escala = alto / ALTO
    pasos = tiempos(escenas)
    total = pasos[-1][1]
    entradas, filtros = [], []
    mantener = edicion.get('mantener_audio', True)
    for i, (escena, ruta) in enumerate(zip(escenas, rutas)):
        dur = duracion_escena(escena)
        velocidad = float(escena.get('velocidad') or 1.0)
        if escena['tipo'] == 'imagen':
            entradas += ['-loop', '1', '-framerate', str(FPS), '-t', f'{dur:.3f}', '-i', ruta]
        else:
            entradas += ['-ss', f'{escena["entrada"]:.3f}', '-t', f'{dur * velocidad:.3f}', '-i', ruta]
        ritmo = f'setpts=(PTS-STARTPTS)/{velocidad:.3f}' if velocidad != 1.0 else 'setpts=PTS-STARTPTS'
        filtros.append(f'[{i}:v]scale={ancho}:{alto}:force_original_aspect_ratio=increase:flags=bicubic,crop={ancho}:{alto},'
                       f'setsar=1,fps={FPS},format=yuv420p,{ritmo}[v{i}]')
        con_audio = escena['tipo'] == 'video' and escena.get('audio') and mantener and not escena.get('silencio')
        if con_audio:
            tempo = f',atempo={velocidad:.3f}' if velocidad != 1.0 else ''
            volumen = float(escena.get('volumen') if escena.get('volumen') is not None else 1.0)
            tono = f',volume={volumen:.2f}' if volumen != 1.0 else ''
            filtros.append(f'[{i}:a]aresample=48000,aformat=channel_layouts=stereo{tempo}{tono},atrim=duration={dur:.3f},'
                           f'asetpts=PTS-STARTPTS[a{i}]')
        else:
            filtros.append(f'anullsrc=r=48000:cl=stereo,atrim=duration={dur:.3f},asetpts=PTS-STARTPTS[a{i}]')
    video, audio = 'v0', 'a0'
    for i in range(1, len(escenas)):
        solape = superposicion(escenas[i - 1], escenas[i])
        if solape:
            filtros.append(f'[{video}][v{i}]xfade=transition={TRANSICIONES[escenas[i]["transicion"]]}:'
                           f'duration={solape:.3f}:offset={pasos[i][0]:.3f}[x{i}]')
            filtros.append(f'[{audio}][a{i}]acrossfade=d={solape:.3f}[ax{i}]')
        else:
            filtros.append(f'[{video}][v{i}]concat=n=2:v=1:a=0[x{i}]')
            filtros.append(f'[{audio}][a{i}]concat=n=2:v=0:a=1[ax{i}]')
        video, audio = f'x{i}', f'ax{i}'
    capas = _capas_de_texto(edicion, carpeta, colores, escala, ruta_fuente, ancho, alto)
    filtros.append(f'[{video}]' + (','.join(capas + ['format=yuv420p']) if capas else 'format=yuv420p') + '[vf]')
    indice_musica = len(escenas)
    mezcla = []
    for pista, ruta_pista in zip(edicion.get('audios') or [], rutas_audio or []):
        largo = min(float(pista['salida']) - float(pista['entrada']), total - float(pista['inicio']))
        if pista.get('repetir'):
            largo = total - float(pista['inicio'])
        if largo <= 0.05 or not ruta_pista:
            continue
        n = indice_musica
        indice_musica += 1
        entradas += (['-stream_loop', '-1'] if pista.get('repetir') else ['-ss', f'{pista["entrada"]:.3f}']) + ['-i', ruta_pista]
        cadena = f'[{n}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={largo:.3f},asetpts=PTS-STARTPTS'
        if float(pista.get('fade_in') or 0) > 0:
            cadena += f',afade=t=in:d={min(float(pista["fade_in"]), largo):.2f}'
        if float(pista.get('fade_out') or 0) > 0:
            fo = min(float(pista['fade_out']), largo)
            cadena += f',afade=t=out:st={max(0.0, largo - fo):.3f}:d={fo:.2f}'
        retardo = int(round(float(pista['inicio']) * 1000))
        cadena += f',volume={float(pista.get("volumen", 1.0)):.2f}' + (f',adelay={retardo}|{retardo}' if retardo else '')
        filtros.append(cadena + f'[p{n}]')
        mezcla.append(f'[p{n}]')
    if mezcla:
        filtros.append(f'[{audio}]' + ''.join(mezcla) + f'amix=inputs={1 + len(mezcla)}:duration=first:dropout_transition=0:normalize=0[am]')
        audio = 'am'
    if musica:
        entradas += ['-stream_loop', '-1', '-i', musica]
        volumen = float((edicion.get('musica') or {}).get('volumen', 0.3))
        filtros.append(f'[{indice_musica}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={total:.3f},'
                       f'asetpts=PTS-STARTPTS,volume={volumen:.2f},afade=t=out:st={max(0, total - 1.2):.3f}:d=1.2[mu]')
        filtros.append(f'[{audio}][mu]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[ao]')
        audio = 'ao'
    orden = ['timeout', '-k', str(reel.GRACIA_SEG), str(tope)] if shutil.which('timeout') else []
    orden += ['nice', '-n', str(reel.PRIORIDAD)] if shutil.which('nice') else []
    orden += ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-threads', str(hilos),
              '-filter_complex_threads', str(hilos)]
    orden += entradas + ['-filter_complex', ';'.join(filtros), '-map', '[vf]', '-map', f'[{audio}]',
                         '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-profile:v', 'high', '-pix_fmt', 'yuv420p',
                         '-r', str(FPS), '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-threads', str(hilos),
                         '-movflags', '+faststart', '-t', f'{total:.3f}', '-map_metadata', '-1', salida]
    return orden, total


def colores_de_marca(usuario):
    """{principal, secundario, acento, oscuro, blanco} de Mi marca, en #rrggbb, para los textos y subtítulos."""
    from . import arte_compositor
    marca = crear_con_ia.marca_para_arte(usuario, con_logo=False)['colores']
    return {'principal': marca.get('principal') or arte_compositor.COLORES_DEFECTO['principal'],
            'secundario': marca.get('secundario') or arte_compositor.COLORES_DEFECTO['secundario'],
            'acento': marca.get('acento') or arte_compositor.COLORES_DEFECTO['acento'],
            'oscuro': '#14161A', 'blanco': '#FFFFFF'}


def armar(usuario, edicion, destino, ancho=ANCHO, alto=ALTO, ejecutar=reel.ejecutar_en_grupo, tope=reel.TOPE_SEG):
    """Arma el MP4 de `edicion` (ya validada con `limpiar`) en `destino`. Devuelve la duración. Lanza `ErrorIA` con un aviso en
    español; el tope de tiempo mata el grupo de procesos de ffmpeg."""
    from . import musica_crear_ia
    from django.core.files.storage import default_storage
    rutas = [ruta_absoluta(usuario, e['fuente']) for e in edicion['escenas']]
    if not all(rutas):
        raise ErrorIA(TEXTO_FUENTE_FALTA)
    musica = None
    token = (edicion.get('musica') or {}).get('token')
    if token:
        guardada = musica_crear_ia.buscar(usuario, token)
        if guardada is None or not default_storage.exists(guardada['ruta']):
            raise ErrorIA(musica_crear_ia.TEXTO_VENCIDA)
        musica = default_storage.path(guardada['ruta'])
    rutas_audio = []
    for pista in edicion.get('audios') or []:
        if pista.get('token'):
            guardada = musica_crear_ia.buscar(usuario, pista['token'])
            rutas_audio.append(default_storage.path(guardada['ruta']) if guardada else '')
        else:
            rutas_audio.append(ruta_absoluta(usuario, pista.get('fuente') or ''))
    if not all(rutas_audio):
        raise ErrorIA(TEXTO_AUDIO_FALTA)
    carpeta = tempfile.mkdtemp(prefix='edvid_')
    try:
        orden, total = comando(edicion, rutas, carpeta, destino, colores_de_marca(usuario), musica, ancho, alto, tope=tope,
                               rutas_audio=rutas_audio)
        try:
            resultado = ejecutar(orden, timeout=tope + reel.GRACIA_SEG + 5)
        except subprocess.TimeoutExpired:
            raise ErrorIA(TEXTO_TOPE) from None
        if resultado.returncode in reel.CODIGOS_TOPE:
            raise ErrorIA(TEXTO_TOPE)
        if resultado.returncode != 0 or not os.path.exists(destino) or os.path.getsize(destino) == 0:
            raise ErrorIA(TEXTO_FALLO)
        return round(total, 2)
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


TEXTO_TOPE = 'El armado tardó más de 5 minutos y se canceló. Usa menos escenas, clips más cortos o menos efectos.'
TEXTO_FALLO = 'No se pudo armar el video. Revisa los clips y la música, y vuelve a intentarlo.'
