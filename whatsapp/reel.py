"""Armado de un reel vertical (1080 × 1920, 30 fps, H.264) con 3 a 5 imágenes, textos por escena y música opcional.

Viene del prototipo `staging_diseno/prototipos/reel/armar_reel.py` convertido en funciones: la cola
(`whatsapp/reel_cola.py`) llama a `armar()` y la pantalla usa `escenas()` para la vista previa por fotogramas, que no
gasta CPU del servidor. Estructura: gancho en la primera imagen, frases en las del medio y cierre con la marca en la
última. Cada escena tiene zoom suave, fundido con la siguiente y el texto en una franja que entra subiendo, siempre
dentro de la zona segura de Reels (fuera de la barra superior y del pie de texto y los botones).

ffmpeg corre con `timeout -k 10 300 nice -n 19 … -threads 2`, en su propio grupo de procesos: el tope de 5 minutos lo
aplica `timeout` aunque el cron muera con SIGKILL, y si la espera vence se termina el grupo entero (`killpg`). El costo: un reel de 24 s cuesta unos 140 s de CPU y ~1 GB
de memoria (medido en este servidor; ver staging_diseno/propuestas/reels_a1.md § 2). La música es la que sube el
cliente, que declara tener los derechos; sin música, el reel sale sin audio. Una escena puede llevar un clip de video
generado con IA en lugar de su imagen (`clips`, ver `whatsapp/reel_clip.py`): se escala y recorta a 1080 × 1920, 30 fps,
sin su audio y a la duración de la escena, con la misma franja de texto y los mismos fundidos.
"""
import json
import os
import shutil
import signal
import subprocess

ANCHO, ALTO, FPS = 1080, 1920, 30
ZONA_SUPERIOR = 260
ZONA_INFERIOR = 640
MARGEN_LATERAL = 90
ZOOM = 0.08
SOBREESCALA = 1.10
DURACION = 24.0
TRANSICION = 0.6
COLOR = '#1d4ed8'
FUENTE = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
HILOS = 2
PRIORIDAD = 19
TOPE_SEG = 300
GRACIA_SEG = 10
CODIGOS_TOPE = (124, 137, -9)
CRF, PRESET = 21, 'medium'
POSICION_GANCHO, POSICION_FRASE = 0.18, 0.42


class ErrorReel(Exception):
    """El reel no se pudo armar; el mensaje se muestra tal cual al cliente (sin rutas ni detalles internos)."""


def hex_a_rgb(color):
    color = str(color or COLOR).lstrip('#')
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def duracion_escena(n, duracion=DURACION, transicion=TRANSICION):
    return (duracion + (n - 1) * transicion) / n


def repartir_textos(n, gancho, frases, cierre):
    """Textos de cada escena: gancho en la primera, cierre en la última, frases en las del medio (en orden)."""
    medio = n - 2
    por_escena = [[] for _ in range(medio)]
    for i, frase in enumerate(frases):
        por_escena[min(i * medio // len(frases), medio - 1)].append(frase)
    return [[gancho]] + por_escena + [[cierre]]


def _tramos(i, n, cuantos, dur, transicion):
    inicio = 0.25 if i == 0 else transicion + 0.1
    fin = dur - (0.05 if i == n - 1 else transicion + 0.05)
    tramo = (fin - inicio) / cuantos
    return [(inicio + j * tramo, inicio + (j + 1) * tramo) for j in range(cuantos)]


def escenas(n, gancho, frases, cierre, duracion=DURACION, transicion=TRANSICION):
    """Un fotograma por texto, en orden: imagen (índice), tipo (gancho, frase o cierre), texto y segundos de inicio y
    fin dentro del video. Es lo que pinta la vista previa y lo mismo que arma ffmpeg."""
    dur = duracion_escena(n, duracion, transicion)
    salida = []
    for i, textos in enumerate(repartir_textos(n, gancho, frases, cierre)):
        base = i * (dur - transicion)
        for j, (t0, t1) in enumerate(_tramos(i, n, len(textos), dur, transicion)):
            tipo = 'gancho' if i == 0 else ('cierre' if i == n - 1 else 'frase')
            salida.append({'imagen': i, 'tipo': tipo, 'texto': textos[j], 'inicio': round(base + t0, 1),
                           'fin': round(min(base + t1, duracion), 1)})
    return salida


def _fuente(ruta, tam):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(ruta, tam)
    except OSError:
        return ImageFont.load_default()


def ajustar_lineas(dibujo, texto, fuente, ancho_max):
    lineas, actual = [], ''
    for palabra in texto.split():
        prueba = f'{actual} {palabra}'.strip()
        if dibujo.textlength(prueba, font=fuente) <= ancho_max or not actual:
            actual = prueba
        else:
            lineas.append(actual)
            actual = palabra
    if actual:
        lineas.append(actual)
    return lineas or ['']


def fuente_que_cabe(texto, ruta, tam, ancho_max, max_lineas):
    from PIL import Image, ImageDraw
    prueba = ImageDraw.Draw(Image.new('RGB', (10, 10)))
    while True:
        fuente = _fuente(ruta, tam)
        lineas = ajustar_lineas(prueba, texto, fuente, ancho_max)
        if len(lineas) <= max_lineas or tam <= 36:
            return fuente, lineas
        tam -= 4


def preparar_base(ruta, destino):
    """La imagen en 9:16, un 10 % más grande. Si no es vertical, va entera sobre su versión desenfocada."""
    from PIL import Image, ImageFilter, ImageOps
    w, h = round(ANCHO * SOBREESCALA), round(ALTO * SOBREESCALA)
    w += w % 2
    h += h % 2
    with Image.open(ruta) as original:
        img = ImageOps.exif_transpose(original).convert('RGB')
    if abs(img.width / img.height - ANCHO / ALTO) < 0.06:
        base = ImageOps.fit(img, (w, h), Image.LANCZOS)
    else:
        base = ImageOps.fit(img, (w, h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(40))
        base = Image.blend(base, Image.new('RGB', (w, h), (8, 15, 35)), 0.45)
        frente = ImageOps.contain(img, (w, h), Image.LANCZOS)
        base.paste(frente, ((w - frente.width) // 2, (h - frente.height) // 2))
    base.save(destino, 'PNG')
    return destino


def tarjeta_texto(texto, destino, claro, color, ruta_fuente, tam):
    """Franja de contraste: clara (blanca con letra de marca) para el gancho o de marca (letra blanca) para las frases."""
    from PIL import Image, ImageDraw
    ancho_max = ANCHO - 2 * MARGEN_LATERAL
    relleno_x, relleno_y = 52, 40
    fuente, lineas = fuente_que_cabe(texto, ruta_fuente, tam, ancho_max - 2 * relleno_x, 4)
    tam_real = getattr(fuente, 'size', tam)
    interlinea = int(tam_real * 1.22)
    dibujo = ImageDraw.Draw(Image.new('RGB', (10, 10)))
    ancho_texto = max(dibujo.textlength(linea, font=fuente) for linea in lineas)
    w = int(min(ancho_max, ancho_texto + 2 * relleno_x))
    h = int(interlinea * len(lineas) + 2 * relleno_y - (interlinea - tam_real) + 14)
    img = Image.new('RGBA', (w, h + 12), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    marca = hex_a_rgb(color)
    fondo, letra = ((255, 255, 255, 240), marca + (255,)) if claro else (marca + (232,), (255, 255, 255, 255))
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=28, fill=fondo)
    acento = marca + (255,) if claro else (255, 255, 255, 255)
    d.rounded_rectangle((relleno_x, h - 16, relleno_x + 120, h - 8), radius=4, fill=acento)
    y = relleno_y - 4
    for linea in lineas:
        d.text(((w - d.textlength(linea, font=fuente)) / 2, y), linea, font=fuente, fill=letra)
        y += interlinea
    img.save(destino, 'PNG')
    return destino, img.width, img.height


def iniciales(marca):
    return ''.join(parte[0] for parte in str(marca or '').split()[:2]).upper() or 'M'


def tarjeta_cierre(cierre, marca, lema, destino, color, ruta_fuente):
    """Capa de cierre a pantalla completa: velo del color de marca, monograma, nombre, lema (si hay) y la frase."""
    from PIL import Image, ImageDraw
    azul = hex_a_rgb(color)
    img = Image.new('RGBA', (ANCHO, ALTO), azul + (150,))
    d = ImageDraw.Draw(img)
    ancho_max = ANCHO - 2 * MARGEN_LATERAL
    lado, cx, y = 180, ANCHO // 2, ZONA_SUPERIOR + 120
    d.rounded_rectangle((cx - lado // 2, y, cx + lado // 2, y + lado), radius=40, fill=(255, 255, 255, 255))
    d.text((cx, y + lado / 2), iniciales(marca), font=_fuente(ruta_fuente, 84), fill=azul + (255,), anchor='mm')
    y += lado + 56
    if marca:
        f_marca, l_marca = fuente_que_cabe(marca, ruta_fuente, 104, ancho_max, 1)
        d.text((cx, y), l_marca[0], font=f_marca, fill=(255, 255, 255, 255), anchor='mt')
        y += getattr(f_marca, 'size', 104) + 26
    if lema:
        d.text((cx, y), lema, font=_fuente(ruta_fuente, 44), fill=(255, 255, 255, 225), anchor='mt')
        y += 44
    y += 70
    f_c, lineas = fuente_que_cabe(cierre, ruta_fuente, 60, ancho_max - 100, 4)
    inter = int(getattr(f_c, 'size', 60) * 1.22)
    alto_f = inter * len(lineas) + 72
    ancho_f = int(min(ancho_max, max(d.textlength(linea, font=f_c) for linea in lineas) + 100))
    d.rounded_rectangle((cx - ancho_f // 2, y, cx + ancho_f // 2, y + alto_f), radius=28, fill=(255, 255, 255, 245))
    ty = y + 36
    for linea in lineas:
        d.text((cx, ty), linea, font=f_c, fill=azul + (255,), anchor='mt')
        ty += inter
    img.save(destino, 'PNG')
    return destino


def comando(guion, imagenes, musica, salida, carpeta, ruta_fuente=FUENTE, hilos=HILOS, prioridad=PRIORIDAD,
            tope=TOPE_SEG, clips=None):
    """La orden de ffmpeg (con `timeout` y `nice`) y la duración total. Prepara en `carpeta` las imágenes base y las franjas.
    `clips`: {índice de escena: ruta del MP4} de las escenas que van en video en lugar de su imagen."""
    clips = clips or {}
    n = len(imagenes)
    if not 3 <= n <= 5:
        raise ErrorReel('El reel lleva de 3 a 5 imágenes.')
    frases = [f for f in guion.get('frases') or [] if f]
    if not 2 <= len(frases) <= 3 or not guion.get('gancho') or not guion.get('cierre'):
        raise ErrorReel('Faltan textos del reel: gancho, 2 o 3 frases y cierre.')
    color = guion.get('color') or COLOR
    tr = TRANSICION
    duracion = float(guion.get('duracion') or DURACION)
    dur = duracion_escena(n, duracion, tr)
    textos = repartir_textos(n, guion['gancho'], frases, guion['cierre'])
    entradas, filtros, capas = [], [], []
    for i, ruta in enumerate(imagenes):
        if clips.get(i):
            entradas += ['-stream_loop', '-1', '-t', f'{dur:.3f}', '-an', '-f', 'mp4', '-i', clips[i]]
            continue
        base = preparar_base(ruta, os.path.join(carpeta, f'base_{i}.png'))
        entradas += ['-loop', '1', '-framerate', str(FPS), '-t', f'{dur:.3f}', '-i', base]
    idx = n
    zona_util = ALTO - ZONA_SUPERIOR - ZONA_INFERIOR
    for i, lista in enumerate(textos):
        if i == n - 1:
            ruta = tarjeta_cierre(lista[0], guion.get('marca') or '', guion.get('lema') or '',
                                  os.path.join(carpeta, 'cierre.png'), color, ruta_fuente)
            entradas += ['-loop', '1', '-framerate', str(FPS), '-t', f'{dur:.3f}', '-i', ruta]
            capas.append([(idx, 0, 0, 'cierre')])
            idx += 1
            continue
        lista_capas = []
        for j, texto in enumerate(lista):
            ruta, w, h = tarjeta_texto(texto, os.path.join(carpeta, f'texto_{i}_{j}.png'), i == 0, color, ruta_fuente,
                                       72 if i == 0 else 62)
            y = ZONA_SUPERIOR + int(zona_util * (POSICION_GANCHO if i == 0 else POSICION_FRASE)) - h // 2
            y = max(ZONA_SUPERIOR, min(y, ALTO - ZONA_INFERIOR - h))
            entradas += ['-loop', '1', '-framerate', str(FPS), '-t', f'{dur:.3f}', '-i', ruta]
            lista_capas.append((idx, (ANCHO - w) // 2, y, 'texto'))
            idx += 1
        capas.append(lista_capas)
    total = dur * n - tr * (n - 1)
    audio_idx = None
    if musica:
        entradas += ['-stream_loop', '-1', '-t', f'{total:.3f}', '-i', musica]
        audio_idx = idx
    for i in range(n):
        if clips.get(i):
            filtros.append(f'[{i}:v]scale={ANCHO}:{ALTO}:force_original_aspect_ratio=increase:flags=bicubic,'
                           f'crop={ANCHO}:{ALTO},setsar=1,fps={FPS},trim=duration={dur:.3f},setpts=PTS-STARTPTS,'
                           f'format=rgb24[b{i}]')
            actual = f'b{i}'
            for j, ((k, x, y, tipo), (t0, t1)) in enumerate(zip(capas[i], _tramos(i, n, len(capas[i]), dur, tr))):
                filtros.extend(_capa(i, j, k, x, y, tipo, t0, t1, n, actual))
                actual = f'o{i}_{j}'
            filtros.append(f'[{actual}]format=yuv420p[e{i}]')
            continue
        z = f'(1+{ZOOM}*t/{dur:.3f})' if i % 2 == 0 else f'(1+{ZOOM}*(1-t/{dur:.3f}))'
        px = '0.5' if i % 3 == 0 else (f'(0.35+0.3*t/{dur:.3f})' if i % 3 == 1 else f'(0.65-0.3*t/{dur:.3f})')
        filtros.append(f"[{i}:v]format=rgb24,scale=w='{ANCHO}*{z}':h='{ALTO}*{z}':eval=frame:flags=bicubic,"
                       f"crop=w={ANCHO}:h={ALTO}:x='(iw-ow)*{px}':y='(ih-oh)/2',setsar=1,fps={FPS}[b{i}]")
        actual = f'b{i}'
        for j, ((k, x, y, tipo), (t0, t1)) in enumerate(zip(capas[i], _tramos(i, n, len(capas[i]), dur, tr))):
            filtros.extend(_capa(i, j, k, x, y, tipo, t0, t1, n, actual))
            actual = f'o{i}_{j}'
        filtros.append(f'[{actual}]format=yuv420p[e{i}]')
    previo = 'e0'
    for i in range(1, n):
        filtros.append(f'[{previo}][e{i}]xfade=transition=fade:duration={tr}:offset={i * (dur - tr):.3f}[x{i}]')
        previo = f'x{i}'
    filtros.append(f'[{previo}]fade=t=out:st={total - 0.5:.3f}:d=0.5,format=yuv420p[v]')
    if audio_idx is not None:
        filtros.append(f'[{audio_idx}:a]aformat=channel_layouts=stereo,afade=t=in:d=0.8,'
                       f'afade=t=out:st={total - 1.5:.3f}:d=1.5,volume=0.9[a]')
    orden = ['timeout', '-k', str(GRACIA_SEG), str(tope)] if shutil.which('timeout') else []
    orden += ['nice', '-n', str(prioridad)] if shutil.which('nice') else []
    orden += ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-threads', str(hilos),
              '-filter_complex_threads', str(hilos)]
    orden += entradas + ['-filter_complex', ';'.join(filtros), '-map', '[v]']
    if audio_idx is not None:
        orden += ['-map', '[a]', '-c:a', 'aac', '-b:a', '128k', '-ar', '48000']
    orden += ['-c:v', 'libx264', '-preset', PRESET, '-crf', str(CRF), '-profile:v', 'high', '-pix_fmt', 'yuv420p',
              '-r', str(FPS), '-g', str(FPS * 2), '-x264-params', 'open-gop=0', '-threads', str(hilos),
              '-movflags', '+faststart', '-t', f'{total:.3f}', '-map_metadata', '-1', salida]
    return orden, total


def _capa(i, j, k, x, y, tipo, t0, t1, n, actual):
    """Filtros de una franja de texto (o del cierre) sobre la escena `i`: entra con fundido y sube; sale antes del cambio."""
    entra = 0.6 if tipo == 'cierre' else 0.5
    cadena = f'[{k}:v]format=rgba,fade=t=in:st={t0:.2f}:d={entra}:alpha=1'
    if i != n - 1:
        cadena += f',fade=t=out:st={t1 - 0.35:.2f}:d=0.35:alpha=1'
    ey = f'{y}+48*pow(1-min(1,max(0,(t-{t0:.2f})/{entra})),2)' if tipo == 'texto' else '0'
    return [cadena + f'[t{i}_{j}]', f"[{actual}][t{i}_{j}]overlay=x={x}:y='{ey}':eval=frame:shortest=1[o{i}_{j}]"]


def ejecutar_en_grupo(orden, timeout):
    """Corre la orden en una sesión propia (su grupo de procesos). Si pasa `timeout`, mata el grupo entero y lanza
    subprocess.TimeoutExpired."""
    proceso = subprocess.Popen(orden, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=True)
    try:
        salida, errores = proceso.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proceso.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proceso.communicate()
        raise
    return subprocess.CompletedProcess(orden, proceso.returncode, salida, errores)


def armar(guion, imagenes, musica, salida, carpeta, ejecutar=ejecutar_en_grupo, tope=TOPE_SEG, clips=None):
    """Arma el MP4 en `salida`. Devuelve la duración en segundos. Lanza ErrorReel (mensaje para el cliente) o
    subprocess.TimeoutExpired si pasa del tope (ffmpeg se termina). `clips`: escenas en video (ver `comando`)."""
    if shutil.which('ffmpeg') is None and ejecutar is ejecutar_en_grupo:
        raise ErrorReel('El servidor no tiene con qué armar el video: avisa al administrador.')
    orden, total = comando(guion, imagenes, musica, salida, carpeta, tope=tope, clips=clips)
    resultado = ejecutar(orden, timeout=tope + GRACIA_SEG + 5)
    if resultado.returncode in CODIGOS_TOPE:
        raise subprocess.TimeoutExpired(orden, tope)
    if resultado.returncode != 0 or not os.path.exists(salida) or os.path.getsize(salida) == 0:
        raise ErrorReel('No se pudo armar el video. Revisa que las imágenes y la música se abran bien y vuelve a '
                        'intentarlo.')
    return round(total, 2)


def _rotacion(stream):
    """Grados de rotación del stream (0, 90, 180 o 270) según su etiqueta `rotate` o su `side_data_list`."""
    valores = [(stream.get('tags') or {}).get('rotate')]
    valores += [d.get('rotation') for d in stream.get('side_data_list') or [] if isinstance(d, dict)]
    for valor in valores:
        try:
            return int(round(float(valor))) % 360
        except (TypeError, ValueError):
            continue
    return 0


def sondear_video(ruta, ejecutar=subprocess.run):
    """{'formato', 'duracion', 'ancho', 'alto', 'codec'} del primer video con ffprobe, o None si no se puede leer como
    video (lo usa el video que sube la persona en el planificador). Ancho y alto son los que se ven: un video del
    celular grabado de pie suele guardarse acostado con una rotación de 90° (etiqueta `rotate` o `rotation` en los datos
    del stream), y entonces se intercambian."""
    orden = ['ffprobe', '-v', 'error', '-show_entries',
             'format=format_name,duration:stream=codec_type,codec_name,width,height:stream_tags=rotate:'
             'stream_side_data=rotation', '-of', 'json', ruta]
    try:
        resultado = ejecutar(orden, timeout=20, capture_output=True, check=False, stdin=subprocess.DEVNULL)
        datos = json.loads(resultado.stdout or b'{}')
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    videos = [s for s in datos.get('streams') or [] if s.get('codec_type') == 'video']
    if resultado.returncode != 0 or not videos:
        return None
    try:
        duracion = float((datos.get('format') or {}).get('duration') or 0)
        ancho, alto = int(videos[0].get('width') or 0), int(videos[0].get('height') or 0)
    except (TypeError, ValueError):
        return None
    if not duracion or not ancho or not alto:
        return None
    if _rotacion(videos[0]) % 180 == 90:
        ancho, alto = alto, ancho
    return {'formato': (datos.get('format') or {}).get('format_name') or '', 'duracion': duracion, 'ancho': ancho,
            'alto': alto, 'codec': videos[0].get('codec_name') or ''}


def sondear_audio(ruta, ejecutar=subprocess.run):
    """(formato, duración en segundos, códec) del audio con ffprobe, o None si no se puede leer como audio."""
    orden = ['ffprobe', '-v', 'error', '-show_entries', 'format=format_name,duration:stream=codec_type,codec_name',
             '-of', 'json', ruta]
    try:
        resultado = ejecutar(orden, timeout=15, capture_output=True, check=False, stdin=subprocess.DEVNULL)
        datos = json.loads(resultado.stdout or b'{}')
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    audios = [s for s in datos.get('streams') or [] if s.get('codec_type') == 'audio']
    formato = (datos.get('format') or {}).get('format_name') or ''
    try:
        duracion = float((datos.get('format') or {}).get('duration') or 0)
    except (TypeError, ValueError):
        duracion = 0
    if resultado.returncode != 0 or not audios or not duracion:
        return None
    return formato, duracion, audios[0].get('codec_name') or ''
