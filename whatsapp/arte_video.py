"""Crear con IA, video: la capa del arte (título, botón, precio y logo) sobre un video, con ffmpeg y sin librerías
nuevas. Funciones puras, sin request; las llaman `whatsapp/crear_con_ia.py` y la vista del Planificador.

- `cuadro`: el primer cuadro del video (JPEG). El flujo de Crear con IA lo usa como imagen de la pieza: «Ajusta tu
  arte», la vista previa en vivo y la adaptación a redes trabajan sobre ese cuadro, igual que con una foto.
- `capa`: la capa transparente (PNG RGBA) con lo que el compositor pone encima. Se obtiene por diferencia entre el arte
  compuesto sobre negro y sobre blanco; por eso el fondo «Automático» (velo que depende de la imagen) pasa a «Franja de
  color» y el logo usa la decisión blanco/color tomada sobre el cuadro real.
- `renderizar`: recorta el video al centro del lienzo destino (sin estirar ni difuminar), le pone la capa (todo el clip
  o solo los primeros segundos, para el «gancho» de reels y TikTok) y lo deja en MP4 H.264 + AAC con tope de tiempo.
  Con `desenfocar` no recorta: el video queda entero y centrado y el espacio sobrante se rellena con el mismo video
  desenfocado (descargas de Crear con IA en 9:16, 1:1, 4:5 y 16:9).
"""
import io
import os
import subprocess
import tempfile

import numpy as np
from PIL import Image

from whatsapp import arte_compositor

FFMPEG = '/usr/bin/ffmpeg'
TIEMPO_MAXIMO = 120
SEGUNDO_CUADRO = 0.5


class ErrorVideo(Exception):
    """El video no se pudo leer o procesar; el mensaje es para la persona."""


def _correr(argumentos, tiempo=TIEMPO_MAXIMO):
    try:
        resultado = subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', *argumentos],
                                   capture_output=True, timeout=tiempo, check=False)
    except subprocess.TimeoutExpired:
        raise ErrorVideo('El video tardó demasiado en procesarse. Prueba con uno más corto.') from None
    except OSError:
        raise ErrorVideo('No se pudo procesar el video en este momento.') from None
    if resultado.returncode != 0:
        raise ErrorVideo('No se pudo leer el video. Usa un MP4, MOV o WebM válido.')


def cuadro(ruta, segundo=SEGUNDO_CUADRO):
    """JPEG (bytes) de un cuadro del video; si el video es más corto que `segundo`, el primero."""
    with tempfile.TemporaryDirectory() as carpeta:
        salida = os.path.join(carpeta, 'cuadro.jpg')
        for inicio in (segundo, 0):
            try:
                _correr(['-ss', str(inicio), '-i', ruta, '-frames:v', '1', '-q:v', '2', salida], 60)
            except ErrorVideo:
                continue
            if os.path.exists(salida) and os.path.getsize(salida):
                with open(salida, 'rb') as archivo:
                    return archivo.read()
    raise ErrorVideo('No se pudo leer el video. Usa un MP4, MOV o WebM válido.')


def diseno_para_video(diseno):
    """El diseño apto para video: el velo automático depende de la imagen y no sirve sobre un video que se mueve, así que
    pasa a «Franja de color»."""
    limpio = arte_compositor.diseno_limpio(diseno)
    if limpio.get('fondo') == 'auto':
        limpio['fondo'] = 'franja'
    return limpio


def capa(fondo_jpeg, textos, diseno, marca, ancho, alto, zona=''):
    """PNG RGBA (bytes) del tamaño del lienzo con solo lo que el compositor pone encima del video."""
    diseno = diseno_para_video(diseno)
    real = arte_compositor.abrir(fondo_jpeg) if fondo_jpeg else None
    _arte, info = arte_compositor.componer(real, textos, diseno, marca, ancho, alto, zona)
    blanco_logo = info.get('logo_blanco')
    negro, _i = arte_compositor.componer(Image.new('RGB', (ancho, alto), (0, 0, 0)), textos, diseno, marca, ancho, alto,
                                         zona, logo_blanco_forzado=blanco_logo)
    blanco, _i = arte_compositor.componer(Image.new('RGB', (ancho, alto), (255, 255, 255)), textos, diseno, marca, ancho,
                                          alto, zona, logo_blanco_forzado=blanco_logo)
    c0 = np.asarray(negro.convert('RGB'), dtype=np.float32)
    c1 = np.asarray(blanco.convert('RGB'), dtype=np.float32)
    alfa = np.clip(1.0 - (c1 - c0).mean(axis=2) / 255.0, 0.0, 1.0)
    color = np.where(alfa[..., None] > 0.004, c0 / np.maximum(alfa[..., None], 0.004), 0)
    rgba = np.dstack([np.clip(color, 0, 255), alfa * 255.0]).astype(np.uint8)
    salida = io.BytesIO()
    Image.fromarray(rgba, 'RGBA').save(salida, 'PNG')
    return salida.getvalue()


def _filtro_con_relleno(ancho, alto, habilitar, con_capa=True):
    chico_ancho, chico_alto = max(2, ancho // 8), max(2, alto // 8)
    return (f'[0:v]split=2[a][b];'
            f'[a]scale={ancho}:{alto}:force_original_aspect_ratio=increase,crop={ancho}:{alto},'
            f'scale={chico_ancho}:{chico_alto},boxblur=6:2,scale={ancho}:{alto},setsar=1[f];'
            f'[b]scale={ancho}:{alto}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1[p];'
            f'[f][p]overlay=(W-w)/2:(H-h)/2[v];'
            + (f'[v][1:v]overlay=0:0{habilitar}[s]' if con_capa else '[v]null[s]'))


def renderizar(ruta, capa_png, ancho, alto, hasta=None, tiempo=TIEMPO_MAXIMO, desenfocar=False):
    """MP4 (bytes) del video recortado al centro del lienzo `ancho`×`alto` con la capa encima (todo el clip o hasta el
    segundo `hasta`). Con `desenfocar`, el video entero queda centrado y el sobrante se rellena con el mismo video
    desenfocado; ahí `capa_png` puede ser None (un reel ya armado trae su arte puesto). Conserva el audio si lo hay."""
    habilitar = f":enable='lt(t,{float(hasta):.2f})'" if hasta else ''
    if desenfocar:
        filtro = _filtro_con_relleno(ancho, alto, habilitar, capa_png is not None)
    else:
        filtro = (f'[0:v]scale={ancho}:{alto}:force_original_aspect_ratio=increase,crop={ancho}:{alto},setsar=1[v];'
                  f'[v][1:v]overlay=0:0{habilitar}[s]')
    with tempfile.TemporaryDirectory() as carpeta:
        ruta_capa = os.path.join(carpeta, 'capa.png')
        salida = os.path.join(carpeta, 'video.mp4')
        entradas = ['-i', ruta]
        if capa_png is not None:
            with open(ruta_capa, 'wb') as archivo:
                archivo.write(capa_png)
            entradas += ['-i', ruta_capa]
        _correr([*entradas, '-filter_complex', filtro, '-map', '[s]', '-map', '0:a?',
                 '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
                 '-movflags', '+faststart', '-t', '600', salida], tiempo)
        with open(salida, 'rb') as archivo:
            return archivo.read()
