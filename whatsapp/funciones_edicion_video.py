"""Lo que la vista de «Editar video» orquesta (`whatsapp/view_crear_con_ia.py`, acciones `edicion_*`): abrir un video ya hecho
para editarlo, guardar la edición en el borrador, pedir el armado o los subtítulos a la cola y usar una versión en un post.
El video original nunca se toca: se copia a la carpeta de la persona (`edicion_video.copiar_video`) y el resultado es una
versión nueva del borrador. Ver `whatsapp/edicion_video.py` y `whatsapp/edicion_video_cola.py`."""
import json
from urllib.parse import urlencode

from . import crear_con_ia, edicion_video, edicion_video_cola, funciones_borradores_ia, planificador
from .crear_con_ia import ErrorIA

TEXTO_SIN_VIDEO = 'Ese post no tiene un video para editar todavía. Si es un reel con fotos, espera a que se arme.'
TEXTO_NO_ENCONTRADO = 'No encontramos ese video. Ábrelo desde Mis posts o sube tus clips.'


def _ruta_de_origen(usuario, pieza_id, borrador_id, token):
    """Ruta en el almacenamiento del video que se va a editar: el de una pieza propia, el elegido de un borrador propio o el de
    una variante de la pantalla."""
    if pieza_id:
        pieza = planificador.buscar(usuario, pieza_id)
        if pieza is None:
            raise ErrorIA(TEXTO_NO_ENCONTRADO)
        for archivo in (pieza.video_subido, pieza.video):
            if archivo and archivo.name:
                return archivo.name
        raise ErrorIA(TEXTO_SIN_VIDEO)
    if borrador_id:
        borrador = funciones_borradores_ia.buscar(usuario, borrador_id)
        if borrador is None:
            raise ErrorIA(TEXTO_NO_ENCONTRADO)
        elegido = (borrador.datos or {}).get('elegido')
        for imagen in borrador.imagenes or []:
            video = funciones_borradores_ia._video_valido(imagen.get('video')) if isinstance(imagen, dict) else ''
            if video and (imagen.get('token') == elegido or not elegido):
                return video
        raise ErrorIA(TEXTO_SIN_VIDEO)
    ruta = crear_con_ia.video_de_variante(usuario, token) if token else ''
    if not ruta:
        raise ErrorIA(TEXTO_SIN_VIDEO)
    return ruta


def abrir(usuario, pieza_id='', borrador_id='', token=''):
    """«Editar video» desde Mis posts o desde el resultado de un reel: copia el video, arma una edición de una escena y la deja
    en un borrador NUEVO (el post original no cambia). Devuelve {borrador, url}."""
    crear_con_ia._marca_y_permiso(usuario, [])
    ficha = edicion_video.copiar_video(usuario, _ruta_de_origen(usuario, pieza_id, borrador_id, token))
    edicion = {'escenas': [{'fuente': ficha['fuente'], 'entrada': 0, 'salida': ficha['duracion'], 'transicion': 'ninguna'}],
               'textos': [], 'subtitulos': [], 'musica': {}, 'mantener_audio': True}
    limpia = edicion_video.limpiar(edicion, usuario)
    borrador = funciones_borradores_ia.guardar_edicion(usuario, '', limpia)
    if borrador is None:
        raise ErrorIA(TEXTO_NO_ENCONTRADO)
    from .funciones_crear_ia import URL_CREAR
    return {'borrador': borrador.pk, 'url': f'{URL_CREAR}?{urlencode({"borrador": borrador.pk})}', 'escena': ficha}


def guardar(usuario, borrador_id, crudo):
    """Autoguardado de la edición en el borrador (validada). Devuelve {borrador, total}; el borrador se crea la primera vez."""
    crear_con_ia._marca_y_permiso(usuario, [])
    limpia = edicion_video.limpiar(crudo, usuario)
    borrador = funciones_borradores_ia.guardar_edicion(usuario, borrador_id, limpia)
    if borrador is None:
        raise ErrorIA(TEXTO_NO_ENCONTRADO)
    return {'borrador': borrador.pk, 'total': limpia['total']}


def pedir(usuario, tipo, borrador_id, crudo):
    """Guarda la edición y pide el armado (`armar`) o los subtítulos (`subtitulos`) a la cola. Devuelve {id, estado, pasara,
    borrador}."""
    crear_con_ia._marca_y_permiso(usuario, [])
    limpia = edicion_video.limpiar(crudo, usuario)
    borrador = funciones_borradores_ia.guardar_edicion(usuario, borrador_id, limpia)
    if borrador is None:
        raise ErrorIA(TEXTO_NO_ENCONTRADO)
    resultado = edicion_video_cola.encolar(usuario, tipo, limpia, borrador.pk)
    funciones_borradores_ia.anotar_tarea(usuario, borrador, 'edicion', {'id': resultado['id']})
    return {**resultado, 'borrador': borrador.pk}


def contexto(usuario):
    """Lo que pinta la pestaña «Editar video»: colores de Mi marca, límites, transiciones, zonas seguras en porcentaje y la
    dirección de las fuentes subidas por la persona."""
    from django.core.files.storage import default_storage
    from . import reel
    try:
        colores = edicion_video.colores_de_marca(usuario)
    except Exception:
        colores = {'principal': '#1d4ed8', 'secundario': '#0ea5e9', 'acento': '#f59e0b', 'oscuro': '#14161A', 'blanco': '#FFFFFF'}
    from . import consumos_crear_ia, efecto_video_ia
    return {'efectos': efecto_video_ia.contexto(usuario, consumos_crear_ia.puede_ver(usuario)), 'colores': colores, 'colores_json': json.dumps(colores), 'max_escenas': edicion_video.MAX_ESCENAS, 'max_segundos': edicion_video.MAX_SEGUNDOS,
            'transicion': edicion_video.DUR_TRANSICION, 'zona_superior': round(reel.ZONA_SUPERIOR * 100 / reel.ALTO, 2),
            'zona_inferior': round(reel.ZONA_INFERIOR * 100 / reel.ALTO, 2), 'margen_x': edicion_video.MARGEN_X,
            'tam_texto': round(edicion_video.TAM_TEXTO_DEFECTO, 2), 'max_pistas': edicion_video.MAX_PISTAS_AUDIO,
            'base_url': default_storage.url(edicion_video.carpeta_de(usuario) + '/'),
            'transiciones': [(c, n) for c, n in (('ninguna', 'Ninguna'), ('fundido', 'Fundido'), ('deslizar', 'Deslizar'),
                                                 ('zoom', 'Zoom'))],
            'posiciones': [('arriba', 'Arriba'), ('centro', 'Centro'), ('abajo', 'Abajo')],
            'animaciones': [('aparecer', 'Aparecer'), ('subir', 'Subir')]}


def usar(usuario, token):
    """«Usar esta versión en un post»: arma un borrador nuevo de tipo video con la versión (el borrador de la edición queda
    como está). Devuelve {borrador, url}."""
    crear_con_ia._marca_y_permiso(usuario, [])
    if not token or crear_con_ia.imagen_pendiente(usuario, token) is None or not crear_con_ia.video_de_variante(usuario, token):
        raise ErrorIA(TEXTO_NO_ENCONTRADO)
    datos = {'tipo': 'video', 'vista': 'crear', 'idea': '', 'campos': {}, 'copy': '', 'hashtags': '', 'cuentas': [],
             'consumos': [], 'imagenes': [{'token': token, 'propia': True}], 'elegido': token,
             'titulo_borrador': 'Video editado'}
    try:
        borrador = funciones_borradores_ia.guardar(usuario, '', json.dumps(datos), json.dumps([token]), token)
    except ValueError as ex:
        raise ErrorIA(str(ex)) from None
    from .funciones_crear_ia import URL_CREAR
    return {'borrador': borrador.pk, 'url': f'{URL_CREAR}?{urlencode({"borrador": borrador.pk})}'}
