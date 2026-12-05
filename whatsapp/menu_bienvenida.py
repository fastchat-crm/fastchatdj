"""Menú de bienvenida de Instagram: preguntas de arranque (ice breakers) y menú fijo.

El cliente edita un borrador (`MenuBienvenidaSocial`), lo publica en Instagram con `POST /{page_id}/messenger_profile` y, cuando alguien toca
un botón de tipo texto, `procesar_postback_bienvenida` le responde con la ventana de 24 horas ya abierta. Solo responde desde la copia de
lo que Meta aceptó (`publicado`), nunca desde el borrador: el payload lleva un trozo de la huella y se compara con la publicación vigente
y con la anterior (los chats abiertos siguen viendo el menú viejo hasta que se vuelven a abrir). Límites de Meta (ver
`.ai/docs/instagram_comentarios.md` § Menú de bienvenida): hasta 4 preguntas; el título de un botón del menú, 30 caracteres; el menú, 5
opciones recomendadas. El límite de caracteres de la pregunta no está confirmado: se usa 80, el más prudente. Nunca usa la etiqueta de agente humano.
"""
import hashlib
import json
import logging
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.utils import timezone

from . import estado_compartido
from .diagnostico_social import _causa_graph
from .models import MenuBienvenidaSocial

logger = logging.getLogger(__name__)

MAX_PREGUNTAS = 4
MAX_MENU = 5
MAX_PREGUNTA = 80
MAX_TITULO = 30
MAX_BOTON = 20
MAX_RESPUESTA = 640
INTERVALO_PUBLICACION = timedelta(minutes=2)
FRENO_RESPUESTA_SEG = 60
PREFIJO_POSTBACK = 'bienv:'
LARGO_HUELLA_PAYLOAD = 8
TIPOS_MENU = ('enlace', 'texto')
_URL = URLValidator(schemes=['https'])


def _texto(valor, limite):
    return str(valor or '').strip()[:limite + 1]


def _url_valida(url):
    try:
        _URL(url)
    except ValidationError:
        return False
    return True


def normalizar(preguntas, menu):
    """`(preguntas, menu, error)` ya limpios. Las filas vacías se descartan; cualquier fila a medias es un error legible."""
    limpias, opciones = [], []
    for fila in preguntas or []:
        pregunta, respuesta = _texto(fila.get('pregunta'), MAX_PREGUNTA), _texto(fila.get('respuesta'), MAX_RESPUESTA)
        boton, url = _texto(fila.get('boton_titulo'), MAX_BOTON), str(fila.get('boton_url') or '').strip()
        if not (pregunta or respuesta or boton or url):
            continue
        if not pregunta or not respuesta:
            return [], [], 'Cada pregunta necesita su texto y su respuesta.'
        if len(pregunta) > MAX_PREGUNTA:
            return [], [], f'Cada pregunta admite hasta {MAX_PREGUNTA} caracteres.'
        if len(respuesta) > MAX_RESPUESTA:
            return [], [], f'Cada respuesta admite hasta {MAX_RESPUESTA} caracteres.'
        if bool(boton) != bool(url):
            return [], [], 'Al botón de una pregunta le falta el texto o la dirección.'
        if boton and (len(boton) > MAX_BOTON or not _url_valida(url)):
            return [], [], f'El botón admite hasta {MAX_BOTON} caracteres y la dirección debe empezar con https://'
        limpias.append({'pregunta': pregunta, 'respuesta': respuesta, 'boton_titulo': boton, 'boton_url': url})
    for fila in menu or []:
        titulo, tipo = _texto(fila.get('titulo'), MAX_TITULO), str(fila.get('tipo') or 'enlace')
        url, respuesta = str(fila.get('url') or '').strip(), _texto(fila.get('respuesta'), MAX_RESPUESTA)
        if not (titulo or url or respuesta):
            continue
        if not titulo or len(titulo) > MAX_TITULO:
            return [], [], f'Cada opción del menú necesita un título de hasta {MAX_TITULO} caracteres.'
        if tipo not in TIPOS_MENU:
            return [], [], 'El tipo de opción no es válido.'
        if tipo == 'enlace' and not _url_valida(url):
            return [], [], 'Las opciones de tipo enlace necesitan una dirección que empiece con https://'
        if tipo == 'texto' and (not respuesta or len(respuesta) > MAX_RESPUESTA):
            return [], [], f'Las opciones de tipo texto necesitan una respuesta de hasta {MAX_RESPUESTA} caracteres.'
        opciones.append({'titulo': titulo, 'tipo': tipo, 'url': url if tipo == 'enlace' else '', 'respuesta': respuesta if tipo == 'texto' else ''})
    if len(limpias) > MAX_PREGUNTAS:
        return [], [], f'Se admiten hasta {MAX_PREGUNTAS} preguntas de arranque.'
    if len(opciones) > MAX_MENU:
        return [], [], f'Se admiten hasta {MAX_MENU} opciones en el menú.'
    return limpias, opciones, ''


def huella(preguntas, menu):
    return hashlib.sha256(json.dumps([preguntas, menu], sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def payload_de(clave, menu_id, posicion, huella_menu=''):
    return f'{PREFIJO_POSTBACK}{menu_id}:{huella_menu[:LARGO_HUELLA_PAYLOAD]}:{clave}{posicion}'


def para_meta(registro):
    """`(ice_breakers, persistent_menu)` con la forma que espera `messenger_profile`. Listas vacías si no hay nada."""
    actual = huella(registro.preguntas, registro.menu)
    ice = [{'call_to_actions': [{'question': p['pregunta'], 'payload': payload_de('p', registro.pk, i, actual)}
                                for i, p in enumerate(registro.preguntas)], 'locale': 'default'}] if registro.preguntas else []
    acciones = []
    for i, opcion in enumerate(registro.menu):
        if opcion['tipo'] == 'enlace':
            acciones.append({'type': 'web_url', 'title': opcion['titulo'], 'url': opcion['url']})
        else:
            acciones.append({'type': 'postback', 'title': opcion['titulo'], 'payload': payload_de('m', registro.pk, i, actual)})
    menu = [{'locale': 'default', 'call_to_actions': acciones}] if acciones else []
    return ice, menu


def estado(registro):
    """sin_publicar, borrador (hay cambios sin publicar), publicado o error."""
    if registro is None or not (registro.preguntas or registro.menu or registro.huella_publicada):
        return 'sin_publicar'
    if registro.error_publicacion:
        return 'error'
    if registro.huella_publicada and registro.huella_publicada == huella(registro.preguntas, registro.menu):
        return 'publicado'
    return 'borrador'


def guardar(sesion, usuario, preguntas, menu):
    """Guarda el borrador. Devuelve `(registro, error)`."""
    limpias, opciones, error = normalizar(preguntas, menu)
    if error:
        return None, error
    registro = MenuBienvenidaSocial.objects.filter(sesion=sesion).first()
    if registro is None:
        registro = MenuBienvenidaSocial(sesion=sesion)
        registro.usuario_creacion = usuario
    registro.status = True
    registro.preguntas, registro.menu = limpias, opciones
    registro.save()
    return registro, ''


def _error_legible(resultado):
    return (_causa_graph(resultado.get('error'))[0] or 'Meta rechazó la publicación')[:200]


def publicar(registro, servicio, ahora=None):
    """Publica el borrador en Instagram. `(ok, mensaje)`. No repite lo ya publicado ni llama a Meta más de una vez cada 2 minutos.

    Un intento rechazado por Meta también deja `publicado_en` (el freno cuenta intentos); el estado queda en 'error'
    hasta la próxima publicación correcta, así que la tarjeta no muestra esa fecha como «Publicado el».
    """
    ahora = ahora or timezone.now()
    if not (registro.preguntas or registro.menu):
        return False, 'Agrega al menos una pregunta o una opción del menú.'
    actual = huella(registro.preguntas, registro.menu)
    if registro.huella_publicada == actual and not registro.error_publicacion:
        return True, 'Ya está publicado: no hay cambios.'
    if registro.publicado_en and ahora - registro.publicado_en < INTERVALO_PUBLICACION:
        return False, 'Acabas de publicar. Espera un par de minutos antes de volver a publicar.'
    ice, menu = para_meta(registro)
    resultado = servicio.publicar_bienvenida(registro.sesion.session_id, ice, menu)
    if not resultado.get('success'):
        registro.error_publicacion, registro.publicado_en = _error_legible(resultado), ahora
        registro.save()
        logger.warning('Menú de bienvenida de la cuenta %s no se publicó: %s', registro.sesion_id, registro.error_publicacion)
        return False, registro.error_publicacion
    vigente = dict(registro.publicado or {})
    vigente.pop('anterior', None)
    registro.publicado = {'huella': actual, 'preguntas': registro.preguntas, 'menu': registro.menu, 'anterior': vigente or None}
    registro.huella_publicada, registro.publicado_en, registro.error_publicacion = actual, ahora, ''
    registro.save()
    return True, 'Publicado en Instagram. Los chats que ya están abiertos lo verán al volver a abrirlos.'


def vaciar(registro, servicio, ahora=None):
    """Quita las preguntas y el menú de Instagram y vacía el borrador. `(ok, mensaje)`."""
    ahora = ahora or timezone.now()
    if registro.huella_publicada:
        resultado = servicio.publicar_bienvenida(registro.sesion.session_id, [], [])
        if not resultado.get('success'):
            registro.error_publicacion = _error_legible(resultado)
            registro.save()
            return False, registro.error_publicacion
    registro.preguntas, registro.menu, registro.publicado = [], [], {}
    registro.huella_publicada, registro.publicado_en, registro.error_publicacion = '', ahora if registro.huella_publicada else None, ''
    registro.save()
    return True, 'Se quitó el menú de bienvenida.'


def _copia_publicada(registro, trozo_huella):
    """La publicación vigente o la anterior cuyo payload coincide; None si el toque viene de algo que ya no está publicado."""
    vigente = registro.publicado or {}
    for copia in (vigente, vigente.get('anterior') or {}):
        if trozo_huella and str(copia.get('huella') or '')[:LARGO_HUELLA_PAYLOAD] == trozo_huella:
            return copia
    return None


def procesar_postback_bienvenida(sesion, evento, servicio):
    """Toque en un botón del menú de bienvenida. True si el postback era de este menú (atendido aunque no se envíe nada)."""
    payload = ((evento.get('postback') or {}).get('payload') or '')
    if not payload.startswith(PREFIJO_POSTBACK):
        return False
    if not getattr(sesion, 'activo', True):
        return True
    remitente = str((evento.get('sender') or {}).get('id') or '')
    try:
        identificador, trozo, clave = payload[len(PREFIJO_POSTBACK):].split(':', 2)
        tipo, posicion = clave[0], int(clave[1:])
        if posicion < 0:
            return True
        registro = MenuBienvenidaSocial.objects.filter(pk=int(identificador), sesion=sesion, status=True).select_related('sesion').first()
        copia = _copia_publicada(registro, trozo) if registro and tipo in ('p', 'm') else None
        fila = (copia.get('preguntas' if tipo == 'p' else 'menu') or [])[posicion] if copia else None
    except (ValueError, IndexError, TypeError, AttributeError):
        return True
    if not (remitente and fila and fila.get('respuesta')):
        return True
    if not estado_compartido.add(f'bienv_{registro.pk}_{remitente}_{trozo}_{clave}', 1, FRENO_RESPUESTA_SEG):
        return True
    boton, url = fila.get('boton_titulo'), fila.get('boton_url')
    resultado = {'success': False}
    if boton and url:
        resultado = servicio.enviar_botones(sesion.session_id, remitente, fila['respuesta'], [{'tipo': 'url', 'titulo': boton, 'url': url}])
    if not resultado.get('success'):
        texto = fila['respuesta'] + (f'\n\n{boton}: {url}' if boton and url else '')
        resultado = servicio.send_text_message(sesion.session_id, remitente, texto)
    if not resultado.get('success'):
        logger.warning('Respuesta del menú de bienvenida rechazada (cuenta %s): %s', sesion.pk, resultado.get('error'))
    return True
