"""«Editar video» de Generar con IA (línea de tiempo tipo Canva, sin gastar IA): escenas de video e imagen que se reordenan,
se recortan y se unen con transiciones, textos y subtítulos con tiempo, música opcional y 9:16 de salida. Aquí vive lo que no
es de la petición web: las fuentes subidas, la validación de la edición y la orden de ffmpeg. El armado final va en segundo
plano (`whatsapp/edicion_video_cola.py`, el cron `armar_reels.py`) y los subtítulos automáticos con faster-whisper están en
`whatsapp/edicion_subtitulos.py`. Ver .ai/docs/planificador_contenido.md § Editar video.

La edición es un JSON (`limpiar`) que se guarda en el borrador (`datos['edicion']`), sin campos nuevos:
  {escenas: [{fuente, tipo, entrada, salida | duracion, transicion, silencio, audio, clip}], textos: [{texto, inicio, fin, posicion,
  animacion, color}], subtitulos: [{texto, inicio, fin}], musica: {token, volumen}, mantener_audio}
Todos los tiempos son del video armado (segundos). La transición de una escena es la que la une con la anterior y solapa
`DUR_TRANSICION` segundos (menos si la escena es corta), así que `tiempos` da el inicio y el fin reales de cada una.
Las fuentes siempre están en `media/editar_video/u<id>/<32 hex>.<ext>`: el nombre lo pone el servidor, nunca la persona.
"""
import io
import os
import re
import secrets
import shutil
import subprocess
import tempfile

from . import crear_con_ia, reel
from .crear_con_ia import ErrorIA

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
ANCHO, ALTO, FPS = reel.ANCHO, reel.ALTO, reel.FPS
EXTENSIONES_VIDEO = ('mp4', 'mov', 'webm')
EXTENSIONES_IMAGEN = ('jpg', 'jpeg', 'png', 'webp')
CODECS_VIDEO = ('h264', 'hevc', 'vp8', 'vp9', 'av1', 'mpeg4')
CODECS_AUDIO = ('aac', 'mp3', 'opus', 'vorbis', 'pcm_s16le', 'flac', 'ac3', 'eac3')
FORMATOS_CONTENEDOR = ('mov', 'mp4', 'matroska', 'webm')
RE_FUENTE = re.compile(r'^[0-9a-f]{32}\.(mp4|mov|webm|jpg)$')
TRANSICIONES = {'ninguna': '', 'fundido': 'fade', 'deslizar': 'slideleft', 'zoom': 'zoomin'}
POSICIONES = ('arriba', 'centro', 'abajo')
ANIMACIONES = ('aparecer', 'subir')
COLORES = ('principal', 'secundario', 'acento', 'oscuro', 'blanco')
MAX_TEXTO = 120
MAX_SUBTITULO = 90
TEXTO_SIN_ESCENAS = 'Agrega al menos una escena: sube un clip o una imagen.'
TEXTO_MUCHAS_ESCENAS = f'Una edición lleva hasta {MAX_ESCENAS} escenas.'
TEXTO_MUY_LARGO = f'El video no puede pasar de {MAX_SEGUNDOS} segundos: recorta las escenas o quita alguna.'
TEXTO_EDICION_INVALIDA = 'No se pudo leer la edición. Recarga la página e inténtalo de nuevo.'
TEXTO_FUENTE_FALTA = 'Falta un clip o una imagen de la edición: vuelve a subirlo y a ponerlo en la escena.'
TEXTO_ARCHIVO = 'Sube un clip MP4, MOV o WebM de hasta 100 MB, o una imagen JPG, PNG o WebP de hasta 20 MB.'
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


def guardar_subida(usuario, archivo):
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
        if not absoluta:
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
        escenas.append({'fuente': fuente, 'tipo': 'video', 'entrada': entrada, 'salida': salida, 'transicion': transicion,
                        'silencio': bool(cruda.get('silencio')), 'audio': medidas['audio'], 'clip': medidas['duracion']})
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
            textos.append({'texto': _texto(cruda.get('texto'), MAX_TEXTO), 'inicio': inicio, 'fin': fin,
                           'posicion': cruda.get('posicion') if cruda.get('posicion') in POSICIONES else 'abajo',
                           'animacion': cruda.get('animacion') if cruda.get('animacion') in ANIMACIONES else 'aparecer',
                           'color': cruda.get('color') if cruda.get('color') in COLORES else 'principal'})
    for cruda in (datos.get('subtitulos') if isinstance(datos.get('subtitulos'), list) else []):
        if isinstance(cruda, dict) and _texto(cruda.get('texto'), MAX_SUBTITULO):
            inicio = _numero(cruda.get('inicio'), 0, total, 0)
            fin = min(_numero(cruda.get('fin'), 0, total, min(total, inicio + 2)), total)
            if fin <= inicio:
                continue
            subtitulos.append({'texto': _texto(cruda.get('texto'), MAX_SUBTITULO), 'inicio': inicio, 'fin': fin})
    if len(textos) > MAX_TEXTOS or len(subtitulos) > MAX_SUBTITULOS:
        raise ErrorIA(TEXTO_MUCHOS_TEXTOS)
    musica = datos.get('musica') if isinstance(datos.get('musica'), dict) else {}
    token = str(musica.get('token') or '') if crear_con_ia.RE_TOKEN.match(str(musica.get('token') or '')) else ''
    return {'escenas': escenas, 'textos': textos, 'subtitulos': subtitulos,
            'musica': {'token': token, 'volumen': _numero(musica.get('volumen'), 0, 1, 0.3)} if token else {},
            'mantener_audio': datos.get('mantener_audio') is not False, 'total': round(total, 2)}


def superposicion(escena_anterior, escena):
    """Segundos que `escena` solapa con la anterior por su transición."""
    if escena_anterior is None or escena.get('transicion', 'ninguna') == 'ninguna':
        return 0.0
    return round(min(DUR_TRANSICION, duracion_escena(escena_anterior) / 2, duracion_escena(escena) / 2), 3)


def duracion_escena(escena):
    return float(escena['duracion']) if escena.get('tipo') == 'imagen' else float(escena['salida']) - float(escena['entrada'])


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


def _capas_de_texto(edicion, carpeta, colores, escala, ruta_fuente):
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
        tamano = max(10, int((50 if subtitulo else 64) * escala))
        archivo = os.path.join(carpeta, f'texto_{indice}.txt')
        with open(archivo, 'w', encoding='utf-8') as salida:
            salida.write(_envolver(elemento['texto'], 30 if subtitulo else 22, 2 if subtitulo else 4))
        caja = colores.get(elemento['color']) or colores['principal']
        texto_rgb = arte_compositor.mejor_texto(arte_compositor.luminancia(arte_compositor.hex_a_rgb(caja)))
        color_texto = '0x%02X%02X%02X' % tuple(texto_rgb)
        a, b = float(elemento['inicio']), float(elemento['fin'])
        aparece = f'min(1,max(0,(t-{a:.2f})/0.35))'
        y_base = {'arriba': str(margen_alto), 'centro': '(h-text_h)/2', 'abajo': f'h-{margen_bajo}-text_h'}[elemento['posicion']]
        y = f"({y_base})+{int(60 * escala)}*(1-{aparece})" if elemento['animacion'] == 'subir' else y_base
        filtros.append(
            f"drawtext=fontfile='{ruta_fuente}':textfile='{archivo}':fontsize={tamano}:"
            f"fontcolor={color_texto}:box=1:boxcolor={_color_ffmpeg(caja, 0.88)}:boxborderw={max(4, int(22 * escala))}:"
            f"line_spacing={max(2, int(10 * escala))}:x=(w-text_w)/2:y='{y}':alpha='{aparece}':"
            f"enable='between(t,{a:.2f},{b:.2f})'")
    return filtros


def comando(edicion, rutas, carpeta, salida, colores, musica=None, ancho=ANCHO, alto=ALTO, hilos=reel.HILOS,
            tope=reel.TOPE_SEG, ruta_fuente=reel.FUENTE):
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
        if escena['tipo'] == 'imagen':
            entradas += ['-loop', '1', '-framerate', str(FPS), '-t', f'{dur:.3f}', '-i', ruta]
        else:
            entradas += ['-ss', f'{escena["entrada"]:.3f}', '-t', f'{dur:.3f}', '-i', ruta]
        filtros.append(f'[{i}:v]scale={ancho}:{alto}:force_original_aspect_ratio=increase:flags=bicubic,crop={ancho}:{alto},'
                       f'setsar=1,fps={FPS},format=yuv420p,setpts=PTS-STARTPTS[v{i}]')
        con_audio = escena['tipo'] == 'video' and escena.get('audio') and mantener and not escena.get('silencio')
        if con_audio:
            filtros.append(f'[{i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={dur:.3f},'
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
    capas = _capas_de_texto(edicion, carpeta, colores, escala, ruta_fuente)
    filtros.append(f'[{video}]' + (','.join(capas + ['format=yuv420p']) if capas else 'format=yuv420p') + '[vf]')
    indice_musica = len(escenas)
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
    carpeta = tempfile.mkdtemp(prefix='edvid_')
    try:
        orden, total = comando(edicion, rutas, carpeta, destino, colores_de_marca(usuario), musica, ancho, alto, tope=tope)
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
