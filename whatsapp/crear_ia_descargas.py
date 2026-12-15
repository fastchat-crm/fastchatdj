"""«Solo generar y descargar» de Generar con IA: lo que se genera sale listo para todas las redes sin publicar y sin volver
a gastar IA (todo se compone con ffmpeg y el compositor, a partir de la imagen o el video que ya existen).

- `zip_para_todas_las_redes` (publicación e historia): un .zip con una carpeta por red (`<red>/<formato>_<ancho>x<alto>.jpg`
  y `<red>/copy.txt`) con todos los formatos de `crear_con_ia.formatos_descarga_de`, sin exigir cuentas conectadas ni redes
  marcadas en «Dónde».
- Video: `FORMATOS_VIDEO` (9:16, 1:1, 4:5 y 16:9). El video queda entero y centrado y el sobrante se rellena con el mismo
  video desenfocado (`arte_video.renderizar` con `desenfocar`); encima, la capa del arte de ese formato. `video_en_formato`
  arma uno (descarga por formato) y `zip_de_videos` los cuatro, con `LEEME.txt` que dice qué archivo va en cada red. Las
  dos son una sola petición, con el mismo tope de tiempo que el video de «Enviar» (`arte_video.TIEMPO_MAXIMO`, repartido
  entre los formatos); el .zip de video no usa cola porque no pasa de ese tope.
- Carrusel: `crear_ia_carrusel_reel.zip_de_diapositivas`.
Solo descarga: no agrega publicación a YouTube, WhatsApp, Pinterest ni X. Nada se escribe en la base.
"""
import io
import json
import time
import zipfile

from . import arte_compositor, arte_video, crear_con_ia
from .crear_con_ia import ErrorIA

FORMATOS_VIDEO = {
    '9x16': {'nombre': 'Vertical 9:16', 'formato': 'tiktok'},
    '4x5': {'nombre': 'Vertical 4:5', 'formato': 'feed'},
    '1x1': {'nombre': 'Cuadrado 1:1', 'formato': 'cuadrado'},
    '16x9': {'nombre': 'Horizontal 16:9', 'formato': 'video_horizontal'},
}
VIDEO_POR_RED = {
    'instagram': ('9x16', '4x5', '1x1'),
    'facebook': ('9x16', '4x5', '1x1', '16x9'),
    'linkedin': ('16x9', '1x1', '4x5'),
    'tiktok': ('9x16',),
    'youtube': ('16x9', '9x16'),
    'whatsapp': ('9x16',),
    'pinterest': ('9x16',),
    'x': ('16x9', '1x1'),
}
USO_VIDEO = {'9x16': 'Reels, TikTok, YouTube Shorts y Estados', '4x5': 'feed de Instagram y Facebook',
             '1x1': 'feed de Instagram, Facebook, LinkedIn y X', '16x9': 'YouTube, X, LinkedIn y Facebook'}
TEXTO_SIN_VIDEO = 'Sube o genera tu video antes de descargarlo.'
TEXTO_FORMATO_VIDEO = 'Elige un formato de video: 9:16, 4:5, 1:1 o 16:9.'
TEXTO_VIDEO_TARDO = 'El video tardó demasiado en armarse. Descarga un formato a la vez o usa un video más corto.'
TEXTO_ARMA_REEL = ('Primero arma el reel: con tu video o el hecho con IA se descarga aquí; con tus fotos, el reel se arma '
                   'al enviarlo a publicación y luego lo bajas desde Mis posts.')
TEXTO_TIPO_SIN_ZIP = 'Este tipo de pieza no tiene descarga para todas las redes.'


def copy_de(red, textos_red, texto_general):
    """El copy de una red: el que la persona escribió para esa red o, si no, el general del post."""
    return str((textos_red or {}).get(red) or texto_general or '').strip()[:5000]


def es_video(tipo, medio=''):
    """True si la pieza es un video: tipo Video, reel o una historia en video."""
    return tipo in ('video', 'reel') or (tipo == 'historia' and medio == 'video')


def lista_para_pantalla(tipo):
    """[{red, nombre, formatos: [{nombre, medidas}]}] de lo que lleva el .zip de ese tipo (imágenes), o de video."""
    salida = []
    if tipo == 'video':
        for red, claves in VIDEO_POR_RED.items():
            formatos = []
            for clave in claves:
                lienzo = arte_compositor.FORMATOS[FORMATOS_VIDEO[clave]['formato']]
                formatos.append({'nombre': FORMATOS_VIDEO[clave]['nombre'], 'medidas': f"{lienzo['ancho']}×{lienzo['alto']}"})
            salida.append({'red': red, 'nombre': crear_con_ia.NOMBRE_RED_ARTE.get(red, red.title()), 'formatos': formatos})
        return salida
    for red in crear_con_ia.redes_de_descarga(tipo):
        formatos = [{'nombre': arte_compositor.FORMATOS[c]['nombre'],
                     'medidas': f"{arte_compositor.FORMATOS[c]['ancho']}×{arte_compositor.FORMATOS[c]['alto']}"}
                    for c in crear_con_ia.formatos_descarga_de(tipo, red)]
        salida.append({'red': red, 'nombre': crear_con_ia.NOMBRE_RED_ARTE.get(red, red.title()), 'formatos': formatos})
    return salida


def lista_de_todos_los_tipos():
    """{tipo: lista_para_pantalla(tipo)} de los tipos con descarga para todas las redes (para el JSON de la pantalla)."""
    return {tipo: lista_para_pantalla(tipo) for tipo in ('publicacion', 'historia', 'video')}


def zip_para_todas_las_redes(usuario, base, textos, diseno, tipo, textos_red, texto_general='', horizontales=None):
    """Bytes de un .zip con el arte de todas las redes y formatos del tipo (`publicacion` o `historia`) a escala completa,
    una carpeta por red con sus imágenes y su `copy.txt`. No pide cuentas ni redes marcadas y no llama a la IA. Lanza
    `ErrorIA` si falta la imagen o el tipo no lleva imágenes."""
    if not base:
        raise ErrorIA(crear_con_ia.TEXTO_SIN_BASE)
    tipo = crear_con_ia._tipo_pasos(tipo)
    redes = crear_con_ia.redes_de_descarga(tipo)
    if not redes or tipo == 'video':
        raise ErrorIA(TEXTO_TIPO_SIN_ZIP)
    horizontales = horizontales or {}
    hechas, salida = {}, io.BytesIO()
    with zipfile.ZipFile(salida, 'w', zipfile.ZIP_DEFLATED) as archivo:
        for red in redes:
            for formato in crear_con_ia.formatos_descarga_de(tipo, red):
                logo = arte_compositor.diseno_para_formato(diseno, formato, red)['logo']
                clave = (formato, logo, bool(horizontales.get(formato)))
                if clave not in hechas:
                    hechas[clave] = crear_con_ia.adaptar_arte(usuario, horizontales.get(formato) or base, textos, diseno,
                                                              red, formato, tipo)[0]
                medidas = arte_compositor.FORMATOS[formato]
                archivo.writestr(f'{red}/{formato}_{medidas["ancho"]}x{medidas["alto"]}.jpg', hechas[clave])
            copy = copy_de(red, textos_red, texto_general)
            if copy:
                archivo.writestr(f'{red}/copy.txt', copy)
    return salida.getvalue()


def ruta_de_video(usuario, token, pieza=None, aviso=''):
    """Ruta (en el almacenamiento) del video de la pieza: el de la variante `token` o, al reabrir una pieza, el guardado en
    `datos_ia['arte']['video_base']`. Lanza `ErrorIA` si no hay."""
    ruta = crear_con_ia.video_de_variante(usuario, token) if token else ''
    if not ruta and pieza is not None:
        previa = str(((pieza.datos_ia or {}).get('arte') or {}).get('video_base') or '')
        ruta = previa if previa.startswith(crear_con_ia.DIR_VIDEOS_BASE + '/') and '..' not in previa else ''
    if not ruta:
        raise ErrorIA(aviso or TEXTO_SIN_VIDEO)
    return ruta


def _armar_video(usuario, ruta, base, textos, diseno, clave, tipo, hasta, tiempo):
    from django.core.files.storage import default_storage
    if clave not in FORMATOS_VIDEO:
        raise ErrorIA(TEXTO_FORMATO_VIDEO)
    if not base:
        raise ErrorIA(crear_con_ia.TEXTO_SIN_BASE)
    formato = FORMATOS_VIDEO[clave]['formato']
    lienzo = arte_compositor.FORMATOS[formato]
    zona = 'historia' if tipo == 'historia' and clave == '9x16' else lienzo['zona']
    try:
        capa = arte_video.capa(base, textos, arte_compositor.diseno_para_formato(diseno, formato),
                               crear_con_ia.marca_para_arte(usuario), lienzo['ancho'], lienzo['alto'], zona)
        return arte_video.renderizar(default_storage.path(ruta), capa, lienzo['ancho'], lienzo['alto'], hasta=hasta,
                                     tiempo=tiempo, desenfocar=True)
    except arte_video.ErrorVideo as ex:
        raise ErrorIA(str(ex)) from None


def video_en_formato(usuario, ruta, base, textos, diseno, clave, tipo='video', hasta=None):
    """MP4 (bytes) del video en uno de `FORMATOS_VIDEO`: entero y centrado, relleno desenfocado y la capa del arte de ese
    formato encima (todo el clip o solo los primeros segundos, `hasta`). No llama a la IA."""
    return _armar_video(usuario, ruta, base, textos, diseno, clave, tipo, hasta, arte_video.TIEMPO_MAXIMO)


def leeme_de_videos(textos_red):
    """Texto de `LEEME.txt`: qué archivo de `video/` va en cada red."""
    lineas = ['Videos listos para descargar. Cada formato sale una sola vez en la carpeta video/; esto es lo que va en cada red:', '']
    for red, claves in VIDEO_POR_RED.items():
        archivos = ', '.join(f'{FORMATOS_VIDEO[c]["nombre"]} ({USO_VIDEO[c]})' for c in claves)
        lineas.append(f'{crear_con_ia.NOMBRE_RED_ARTE.get(red, red.title())}: {archivos}')
    return '\n'.join(lineas)


def zip_de_videos(usuario, ruta, base, textos, diseno, tipo, textos_red, texto_general='', hasta=None):
    """Bytes de un .zip con el video en los cuatro formatos (`video/video_<formato>_<ancho>x<alto>.mp4`), `LEEME.txt` y el
    copy de cada red (`<red>/copy.txt`). El tiempo total de armado es el de un solo video de «Enviar»
    (`arte_video.TIEMPO_MAXIMO`): si se acaba, lanza `ErrorIA` y no se descarga nada a medias."""
    return _zip_con(lambda clave, restante: _armar_video(usuario, ruta, base, textos, diseno, clave, tipo, hasta, restante),
                    textos_red, texto_general)


def _zip_con(armar_uno, textos_red, texto_general):
    limite = time.monotonic() + arte_video.TIEMPO_MAXIMO
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, 'w', zipfile.ZIP_STORED) as archivo:
        for clave in FORMATOS_VIDEO:
            restante = int(limite - time.monotonic())
            if restante < 5:
                raise ErrorIA(TEXTO_VIDEO_TARDO)
            lienzo = arte_compositor.FORMATOS[FORMATOS_VIDEO[clave]['formato']]
            archivo.writestr(f'video/video_{clave}_{lienzo["ancho"]}x{lienzo["alto"]}.mp4', armar_uno(clave, restante))
        archivo.writestr('LEEME.txt', leeme_de_videos(textos_red))
        for red in VIDEO_POR_RED:
            copy = copy_de(red, textos_red, texto_general)
            if copy:
                archivo.writestr(f'{red}/copy.txt', copy)
    return salida.getvalue()


def _render_armado(ruta, clave, tiempo):
    """El MP4 de un reel ya armado en un formato: entero, relleno desenfocado y sin capa nueva (el arte ya va puesto)."""
    from django.core.files.storage import default_storage
    if clave not in FORMATOS_VIDEO:
        raise ErrorIA(TEXTO_FORMATO_VIDEO)
    lienzo = arte_compositor.FORMATOS[FORMATOS_VIDEO[clave]['formato']]
    try:
        return arte_video.renderizar(default_storage.path(ruta), None, lienzo['ancho'], lienzo['alto'], tiempo=tiempo,
                                     desenfocar=True)
    except arte_video.ErrorVideo as ex:
        raise ErrorIA(str(ex)) from None


def ruta_de_reel_armado(usuario, pieza_id):
    """(pieza, ruta del MP4 final) del reel `pieza_id` del usuario: el que subió o hizo con IA (`video_subido`) o el que
    armó la cola de reels (`video`). Lanza `ErrorIA` («Primero arma el reel») si no existe, no es un reel o aún no
    tiene MP4."""
    from . import planificador
    pieza = planificador.buscar(usuario, pieza_id) if pieza_id else None
    if pieza is None or pieza.tipo != 'reel':
        raise ErrorIA(TEXTO_ARMA_REEL)
    for archivo in (pieza.video_subido, pieza.video):
        if archivo and archivo.name:
            return pieza, archivo.name
    raise ErrorIA(TEXTO_ARMA_REEL)


def armar_reel(usuario, post):
    """(bytes, tipo de contenido, nombre) del reel ya armado de Mis posts (`pieza`): un formato (`formato_video`) o el .zip
    con los cuatro, el `LEEME.txt` y el copy del post. Sin IA y sin cola."""
    pieza, ruta = ruta_de_reel_armado(usuario, post.get('pieza'))
    clave = post.get('formato_video') or ''
    if clave:
        return _render_armado(ruta, clave, arte_video.TIEMPO_MAXIMO), 'video/mp4', f'reel-{clave}.mp4'
    return (_zip_con(lambda c, restante: _render_armado(ruta, c, restante), {}, str(pieza.texto or '')), 'application/zip',
            'reel-para-todas-las-redes.zip')


def armar(usuario, post, pieza, base, textos, diseno, tipo, horizontales=None):
    """(bytes, tipo de contenido, nombre del archivo) de lo que pide la acción `video_formato` (un video en un formato) o
    `descargar_zip` con `modo=todas` (el .zip de todas las redes: imágenes, o videos si la pieza es un video). Lee del
    POST el copy de cada red, el copy general, el formato de video, el token del video y el gancho."""
    from . import funciones_crear_ia
    try:
        textos_red = json.loads(post.get('textos_red') or '{}')
    except ValueError:
        textos_red = {}
    textos_red = textos_red if isinstance(textos_red, dict) else {}
    texto = post.get('texto') or ''
    video = es_video(tipo, post.get('medio') or '')
    if tipo == 'reel' and post.get('modo_reel') == 'fotos':
        raise ErrorIA(TEXTO_ARMA_REEL)
    if post.get('action') == 'video_formato' or video:
        ruta = ruta_de_video(usuario, post.get('imagen_ia') or '', pieza, TEXTO_ARMA_REEL if tipo == 'reel' else '')
        hasta = funciones_crear_ia._hasta(post.get('hasta'))
        if post.get('action') == 'video_formato':
            clave = post.get('formato_video') or ''
            return video_en_formato(usuario, ruta, base, textos, diseno, clave, tipo, hasta), 'video/mp4', f'video-{clave}.mp4'
        return (zip_de_videos(usuario, ruta, base, textos, diseno, tipo, textos_red, texto, hasta), 'application/zip',
                'para-todas-las-redes.zip')
    return (zip_para_todas_las_redes(usuario, base, textos, diseno, tipo, textos_red, texto, horizontales),
            'application/zip', 'para-todas-las-redes.zip')
