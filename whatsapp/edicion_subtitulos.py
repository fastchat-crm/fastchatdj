"""«Subtítulos automáticos» de Editar video: faster-whisper (modelo `base` ya descargado, CPU, int8, 2 hilos, sin red) sobre el
audio de cada escena de video de la edición, ya recortada y puesta en su lugar de la línea de tiempo. Devuelve la lista
de subtítulos (texto, inicio y fin en segundos del video armado) para que la persona la corrija antes de quemarla. No gasta
IA de pago ni usa proveedor externo.

Lo corre `whatsapp/edicion_video_cola.py` desde el cron, un trabajo a la vez en todo el servidor, con tope de tiempo
(`TOPE_SEG`): el audio de cada escena se extrae con `nice -n 19 ffmpeg` en su propio grupo de procesos y el modelo se carga una
vez. Cada frase se parte en subtítulos de hasta 2 líneas (`MAX_CARACTERES`). Si ninguna escena tiene voz, lo dice claro.
"""
import os
import shutil
import subprocess
import tempfile
import time

from . import edicion_video, reel
from .crear_con_ia import ErrorIA

MODELO = 'base'
TOPE_SEG = 240
EXTRACCION_SEG = 60
MAX_CARACTERES = 64
TEXTO_SIN_VOZ = ('No encontramos voz en tu video: los subtítulos automáticos necesitan clips con audio hablado. Puedes '
                 'escribir los subtítulos a mano.')
TEXTO_SIN_AUDIO = 'Ningún clip de la edición tiene audio para transcribir (o los silenciaste). Puedes escribir los subtítulos a mano.'
TEXTO_MODELO = 'El reconocimiento de voz no está disponible por ahora. Puedes escribir los subtítulos a mano.'
TEXTO_TOPE = 'La transcripción tardó demasiado y se canceló. Prueba con una edición más corta.'
TEXTO_FALLO = 'No se pudieron generar los subtítulos. Inténtalo de nuevo o escríbelos a mano.'


def cargar_modelo():
    """El modelo de faster-whisper, solo desde la copia local (nunca descarga). `ErrorIA` si no está."""
    try:
        from faster_whisper import WhisperModel
        return WhisperModel(MODELO, device='cpu', compute_type='int8', cpu_threads=2, num_workers=1, local_files_only=True)
    except Exception:
        raise ErrorIA(TEXTO_MODELO) from None


def partir(texto, inicio, fin, maximo=MAX_CARACTERES):
    """Parte una frase en subtítulos de hasta `maximo` caracteres cortando en espacios y repartiendo el tiempo según el
    largo de cada uno. [{texto, inicio, fin}]."""
    palabras = str(texto or '').split()
    trozos, actual = [], ''
    for palabra in palabras:
        if actual and len(actual) + 1 + len(palabra) > maximo:
            trozos.append(actual)
            actual = palabra
        else:
            actual = f'{actual} {palabra}'.strip()
    if actual:
        trozos.append(actual)
    total = sum(len(t) for t in trozos) or 1
    salida, cursor = [], float(inicio)
    for trozo in trozos:
        duracion = (float(fin) - float(inicio)) * len(trozo) / total
        salida.append({'texto': trozo, 'inicio': round(cursor, 2), 'fin': round(cursor + duracion, 2)})
        cursor += duracion
    return salida


def _extraer(ruta, escena, destino, ejecutar):
    orden = ['nice', '-n', str(reel.PRIORIDAD)] if shutil.which('nice') else []
    orden += ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-ss', f'{escena["entrada"]:.3f}', '-t',
              f'{float(escena["salida"]) - float(escena["entrada"]):.3f}', '-i', ruta, '-vn', '-ac', '1', '-ar', '16000', '-threads', '2',
              destino]
    try:
        resultado = ejecutar(orden, timeout=EXTRACCION_SEG)
    except subprocess.TimeoutExpired:
        raise ErrorIA(TEXTO_FALLO) from None
    return resultado.returncode == 0 and os.path.exists(destino) and os.path.getsize(destino) > 0


def transcribir(usuario, edicion, modelo=None, ejecutar=reel.ejecutar_en_grupo, reloj=time.monotonic):
    """{subtitulos: [{texto, inicio, fin}]} de las escenas con voz de `edicion` (ya validada). Lanza `ErrorIA` si no hay audio,
    no hay voz, el modelo no está o se pasa el tope de tiempo. `modelo` y `ejecutar` se cambian en las pruebas."""
    escenas = edicion['escenas']
    pasos = edicion_video.tiempos(escenas)
    candidatas = [i for i, e in enumerate(escenas)
                  if e['tipo'] == 'video' and e.get('audio') and not e.get('silencio') and edicion.get('mantener_audio', True)]
    if not candidatas:
        raise ErrorIA(TEXTO_SIN_AUDIO)
    limite = reloj() + TOPE_SEG
    modelo = modelo or cargar_modelo()
    carpeta = tempfile.mkdtemp(prefix='edvid_')
    subtitulos = []
    try:
        for i in candidatas:
            ruta = edicion_video.ruta_absoluta(usuario, escenas[i]['fuente'])
            wav = os.path.join(carpeta, f'escena_{i}.wav')
            if not ruta or not _extraer(ruta, escenas[i], wav, ejecutar):
                continue
            inicio_escena, fin_escena = pasos[i]
            try:
                segmentos, _info = modelo.transcribe(wav, beam_size=1, vad_filter=True, condition_on_previous_text=False)
                for segmento in segmentos:
                    if reloj() > limite:
                        raise ErrorIA(TEXTO_TOPE)
                    texto = ' '.join(str(segmento.text or '').split())
                    if texto:
                        ritmo = float(escenas[i].get('velocidad') or 1.0)
                        subtitulos += partir(texto, min(inicio_escena + segmento.start / ritmo, fin_escena),
                                             min(inicio_escena + segmento.end / ritmo, fin_escena))
            except ErrorIA:
                raise
            except Exception:
                raise ErrorIA(TEXTO_FALLO) from None
            if reloj() > limite:
                raise ErrorIA(TEXTO_TOPE)
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)
    subtitulos = [s for s in subtitulos if s['fin'] > s['inicio']][:edicion_video.MAX_SUBTITULOS]
    if not subtitulos:
        raise ErrorIA(TEXTO_SIN_VOZ)
    return {'subtitulos': subtitulos}
