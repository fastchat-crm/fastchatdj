"""Cliente de YouTube Data API v3 para un canal conectado (`ConfigOAuthRed` con red 'youtube').

Hosts fijos: `www.googleapis.com` (datos y subida reanudable; la URI de sesión de la subida debe volver al
mismo host). Cada llamada reserva su costo en `youtube/cuota.py` antes de salir. El token llega ya vigente
(`whatsapp.cuentas_oauth.token_vigente`, en el hilo de la petición): este módulo no escribe en la base, así
puede correr en los hilos de las publicaciones unificadas.

Clasificación de Shorts (`es_short`): la regla publicada por YouTube (Ayuda 15424877): video cuadrado o
vertical de hasta 3 minutos subido desde el 15-oct-2024 (antes, hasta 60 s). La orientación sale de
`fileDetails` (solo para el dueño del canal) o, si falta, de `player.embedWidth/embedHeight`. Sin
orientación conocida, el video va a Videos. YouTube no tiene mensajes privados por API.
"""
import logging
import re
import time
from types import SimpleNamespace
from datetime import date, datetime, timezone as tz
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.utils import timezone

from whatsapp.cuentas_oauth import RECONECTAR, ErrorRed, json_de, pedir

from . import cuota
from .oauth import PERMISOS

logger = logging.getLogger(__name__)

API = 'https://www.googleapis.com/youtube/v3'
SUBIDA = 'https://www.googleapis.com/upload/youtube/v3/videos'
HOSTS = ('www.googleapis.com',)
TAMANO_PARTE = 8 * 1024 * 1024
INTENTOS_PARTE = 3
TIEMPO_PARTE = (3.05, 120)
ID_VIDEO = re.compile(r'^[A-Za-z0-9_-]{11}$')
ID_COMENTARIO = re.compile(r'^[A-Za-z0-9_.-]{10,120}$')
DURACION = re.compile(r'^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$')
INICIO_SHORTS_3_MIN = date(2024, 10, 15)
PRIVACIDADES = ('public', 'unlisted', 'private')
PROGRAMADO = 'Este video está programado; cámbialo en YouTube Studio.'
LARGO_TITULO = 100
LARGO_DESCRIPCION = 5000
LARGO_ETIQUETAS = 500
LARGO_COMENTARIO = 10000
CATEGORIA_POR_DEFECTO = '22'
TIPOS_VIDEO = {
    'mp4': 'video/mp4', 'm4v': 'video/x-m4v', 'mov': 'video/quicktime', 'webm': 'video/webm',
    'avi': 'video/x-msvideo', 'mpg': 'video/mpeg', 'mpeg': 'video/mpeg', 'mkv': 'video/x-matroska',
    '3gp': 'video/3gpp',
}
MAXIMO_VIDEO = 100 * 1024 * 1024
MENSAJES = {
    401: RECONECTAR,
    403: 'YouTube no permitió la operación con esta cuenta.',
    404: 'YouTube no encontró lo que pediste.',
}
MOTIVOS_CUOTA = ('quotaExceeded', 'uploadLimitExceeded', 'dailyLimitExceeded', 'rateLimitExceeded')
MODERACIONES = ('heldForReview',)


def _motivo(cuerpo):
    errores = ((cuerpo.get('error') or {}).get('errors') or []) if isinstance(cuerpo.get('error'), dict) else []
    return str((errores[0] or {}).get('reason') or '') if errores else ''


def _registrar_fallo(config, cuerpo, estado):
    """Un 401 o un 403 por permisos va a «Fallos recientes por permisos» (`seguridad/fallos_permisos.py`). Devuelve la
    traducción (qué falta, a quién le toca y qué hacer) o None. Nunca lanza."""
    if estado not in (401, 403):
        return None
    from seguridad.fallos_permisos import registrar
    return registrar('youtube', cuerpo, estado, PERMISOS[0], sesion_id=getattr(config, 'sesion_id', None))


def duracion_seg(texto):
    """Segundos de una duración ISO 8601 de YouTube ('PT2M10S'), o None si no se entiende."""
    coincide = DURACION.match(str(texto or ''))
    if not coincide or not any(coincide.groups()):
        return None
    dias, horas, minutos, segundos = (int(parte or 0) for parte in coincide.groups())
    return ((dias * 24 + horas) * 60 + minutos) * 60 + segundos


def _entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def orientacion(video):
    """(ancho, alto) conocidos del video, o (None, None)."""
    flujos = ((video.get('fileDetails') or {}).get('videoStreams') or [])
    if flujos and isinstance(flujos[0], dict):
        ancho, alto = _entero(flujos[0].get('widthPixels')), _entero(flujos[0].get('heightPixels'))
        if ancho and alto:
            if str(flujos[0].get('rotation') or '') in ('clockwise', 'counterClockwise'):
                ancho, alto = alto, ancho
            return ancho, alto
    reproductor = video.get('player') or {}
    ancho, alto = _entero(reproductor.get('embedWidth')), _entero(reproductor.get('embedHeight'))
    return (ancho, alto) if ancho and alto else (None, None)


def _fecha_iso(texto):
    try:
        return datetime.strptime(str(texto or ''), '%Y-%m-%dT%H:%M:%S%z')
    except ValueError:
        try:
            return datetime.strptime(str(texto or ''), '%Y-%m-%dT%H:%M:%S.%f%z')
        except ValueError:
            return None


def es_short(video):
    """True si el video cumple la regla de Shorts de YouTube (ver el docstring del módulo)."""
    segundos = duracion_seg((video.get('contentDetails') or {}).get('duration'))
    ancho, alto = orientacion(video)
    if segundos is None or not ancho or not alto or alto < ancho:
        return False
    publicado = _fecha_iso((video.get('snippet') or {}).get('publishedAt'))
    limite = 180 if publicado is None or publicado.date() >= INICIO_SHORTS_3_MIN else 60
    return segundos <= limite


def _miniatura(snippet):
    miniaturas = snippet.get('thumbnails') or {}
    for tamano in ('maxres', 'standard', 'high', 'medium', 'default'):
        url = str((miniaturas.get(tamano) or {}).get('url') or '')
        if url.startswith('https://'):
            return url
    return ''


def _marca_graph(texto):
    """'2026-11-20T15:04:05Z' de YouTube al formato de Graph que entienden las publicaciones unificadas."""
    fecha = _fecha_iso(texto)
    return fecha.astimezone(tz.utc).strftime('%Y-%m-%dT%H:%M:%S+0000') if fecha else ''


def fecha_local(texto):
    """Fecha de YouTube con la convención del proyecto (naive local si USE_TZ=False)."""
    fecha = _fecha_iso(texto)
    if fecha is None:
        return None
    return fecha if settings.USE_TZ else timezone.make_naive(fecha, timezone.get_current_timezone())


def publicacion(video):
    """Un video con el formato de `listar_publicaciones` de Graph (lo que espera `publicaciones_unificadas`)."""
    snippet = video.get('snippet') or {}
    estadisticas = video.get('statistics') or {}
    corto = es_short(video)
    vid = str(video.get('id') or '')
    return {
        'id': vid,
        'media_type': 'VIDEO',
        'media_product_type': 'SHORTS' if corto else 'VIDEO',
        'thumbnail_url': _miniatura(snippet),
        'permalink': f'https://www.youtube.com/shorts/{vid}' if corto else f'https://www.youtube.com/watch?v={vid}',
        'caption': str(snippet.get('title') or ''),
        'timestamp': _marca_graph(snippet.get('publishedAt')),
        'like_count': _entero(estadisticas.get('likeCount')),
        'comments_count': _entero(estadisticas.get('commentCount')),
        'privacidad': str((video.get('status') or {}).get('privacyStatus') or ''),
        'publicar_en': str((video.get('status') or {}).get('publishAt') or ''),
    }


class ServicioYouTube:
    """Llamadas de un canal. `config` es su `ConfigOAuthRed`, con el token ya vigente."""

    def __init__(self, config):
        self.config = config

    def _cabeceras(self):
        return {'Authorization': f'Bearer {self.config.access_token}', 'Accept': 'application/json'}

    def _fallo(self, respuesta, operacion):
        cuerpo = json_de(respuesta)
        motivo = _motivo(cuerpo)
        if motivo in MOTIVOS_CUOTA:
            if motivo != 'rateLimitExceeded':
                cuota.marcar_agotada(operacion)
            raise ErrorRed(cuota.MENSAJE_AGOTADA, estado=respuesta.status_code, motivo=motivo)
        traduccion = _registrar_fallo(self.config, cuerpo, respuesta.status_code)
        if respuesta.status_code == 401:
            error = ErrorRed(RECONECTAR, estado=401, motivo=motivo or 'no_autorizado', reconectar=True)
            error.traduccion = traduccion
            raise error
        mensaje = MENSAJES.get(respuesta.status_code, 'YouTube no pudo completar la operación. Vuelve a intentarlo.')
        if motivo == 'commentsDisabled':
            mensaje = 'Los comentarios de este video están desactivados.'
        logger.info('YouTube %s respondió %s (%s)', operacion, respuesta.status_code, motivo or 'sin motivo')
        error = ErrorRed(mensaje, estado=respuesta.status_code, motivo=motivo)
        error.traduccion = traduccion
        raise error

    def _get(self, recurso, operacion, parametros):
        cuota.reservar(operacion)
        respuesta = pedir('GET', f'{API}/{recurso}?{urlencode(parametros)}', HOSTS, headers=self._cabeceras())
        if respuesta.status_code != 200:
            self._fallo(respuesta, operacion)
        return json_de(respuesta)

    def canal(self):
        """{'id', 'nombre', 'usuario', 'datos'} del canal elegido en el inicio de sesión de Google."""
        cuerpo = self._get('channels', 'channels.list', {'part': 'snippet,contentDetails', 'mine': 'true'})
        items = cuerpo.get('items') or []
        if not items:
            raise ErrorRed('La cuenta de Google elegida no tiene un canal de YouTube.', motivo='sin_canal')
        item = items[0]
        snippet = item.get('snippet') or {}
        subidas = ((item.get('contentDetails') or {}).get('relatedPlaylists') or {}).get('uploads') or ''
        usuario = str(snippet.get('customUrl') or '')
        return {
            'id': str(item.get('id') or ''), 'nombre': str(snippet.get('title') or '')[:200],
            'usuario': usuario if usuario.startswith('@') or not usuario else f'@{usuario}',
            'datos': {'subidas': str(subidas), 'imagen': _miniatura(snippet)},
        }

    def comprobar(self):
        """Que el token siga sirviendo y siga entregando el mismo canal (1 unidad)."""
        canal = self.canal()
        if canal['id'] != self.config.cuenta_id:
            raise ErrorRed('Tu cuenta de Google ya no entrega este canal. Vuelve a conectarlo.', motivo='otro_canal',
                           reconectar=True)
        return canal

    def videos(self, limite=25):
        """Videos más recientes del canal (lista de subidas), con detalles para clasificarlos."""
        subidas = (self.config.datos or {}).get('subidas') or self.canal()['datos']['subidas']
        lista = self._get('playlistItems', 'playlistItems.list', {
            'part': 'contentDetails', 'playlistId': subidas, 'maxResults': max(1, min(int(limite), 50)),
        })
        ids = [str((item.get('contentDetails') or {}).get('videoId') or '') for item in lista.get('items') or []]
        ids = [vid for vid in ids if ID_VIDEO.match(vid)]
        if not ids:
            return []
        parametros = {'part': 'snippet,contentDetails,statistics,status,player,fileDetails', 'id': ','.join(ids),
                      'maxWidth': 180}
        try:
            cuerpo = self._get('videos', 'videos.list', parametros)
        except ErrorRed as error:
            if error.estado != 403:
                raise
            parametros['part'] = 'snippet,contentDetails,statistics,status,player'
            cuerpo = self._get('videos', 'videos.list', parametros)
        return [video for video in cuerpo.get('items') or [] if isinstance(video, dict)]

    def listar_publicaciones(self, session_id=None, limite=25, campos_extra=None):
        """Mismo contrato que el de Graph: {'success': True, 'publicaciones': [...]} o {'success': False, 'error'}."""
        try:
            return {'success': True, 'publicaciones': [publicacion(video) for video in self.videos(limite)]}
        except ErrorRed as error:
            return {'success': False, 'error': error.mensaje}
        except cuota.CuotaAgotada as agotada:
            return {'success': False, 'error': agotada.mensaje}

    def comentarios(self, video_id=None, pagina=None, limite=20, moderacion=''):
        """Hilos de comentarios del canal (o de un video), del más reciente al más antiguo, en texto plano, con el título
        de su video (`videos.list`, 1 unidad por página; sin título si YouTube no lo entrega). `moderacion`
        ('heldForReview') trae los retenidos para revisión en vez de los publicados
        (`commentThreads.list?moderationStatus=`, solo para el dueño del canal; `likelySpam` está obsoleto y YouTube lo
        devuelve vacío). Cada hilo dice su estado en `moderacion` (YouTube solo lo llena en retenidos o spam)."""
        parametros = {'part': 'snippet', 'maxResults': max(1, min(int(limite), 100)), 'order': 'time',
                      'textFormat': 'plainText'}
        if moderacion in MODERACIONES:
            parametros['moderationStatus'] = moderacion
        if video_id:
            if not ID_VIDEO.match(str(video_id)):
                raise ErrorRed('El video pedido no es válido.', motivo='video')
            parametros['videoId'] = video_id
        else:
            parametros['allThreadsRelatedToChannelId'] = self.config.cuenta_id
        if pagina:
            parametros['pageToken'] = str(pagina)[:200]
        cuerpo = self._get('commentThreads', 'commentThreads.list', parametros)
        hilos = []
        for hilo in cuerpo.get('items') or []:
            snippet = (hilo or {}).get('snippet') or {}
            principal = snippet.get('topLevelComment') or {}
            datos = principal.get('snippet') or {}
            hilos.append({
                'id': str(principal.get('id') or hilo.get('id') or ''),
                'video_id': str(snippet.get('videoId') or ''),
                'autor': str(datos.get('authorDisplayName') or 'Usuario de YouTube')[:150],
                'texto': str(datos.get('textDisplay') or datos.get('textOriginal') or ''),
                'fecha': fecha_local(datos.get('publishedAt')),
                'me_gusta': _entero(datos.get('likeCount')) or 0,
                'respuestas': _entero(snippet.get('totalReplyCount')) or 0,
                'puede_responder': bool(snippet.get('canReply', True)),
                'moderacion': str(datos.get('moderationStatus') or ''),
                'video_titulo': '',
            })
        titulos = self.titulos([hilo['video_id'] for hilo in hilos])
        for hilo in hilos:
            hilo['video_titulo'] = titulos.get(hilo['video_id'], '')
        return {'hilos': hilos, 'siguiente': str(cuerpo.get('nextPageToken') or '')}

    def titulos(self, ids):
        """{id: título} de hasta 50 videos (`videos.list` de `snippet`, 1 unidad), leídos en vivo: no se guardan. Si
        YouTube no responde o la cuota no alcanza, vacío (los comentarios se muestran igual)."""
        validos = list(dict.fromkeys(vid for vid in ids if ID_VIDEO.match(str(vid or ''))))[:50]
        if not validos:
            return {}
        try:
            cuerpo = self._get('videos', 'videos.list', {'part': 'snippet', 'id': ','.join(validos)})
        except ErrorRed as error:
            if error.reconectar:
                raise
            return {}
        except cuota.CuotaAgotada:
            return {}
        return {str(video.get('id') or ''): str((video.get('snippet') or {}).get('title') or '')
                for video in cuerpo.get('items') or [] if isinstance(video, dict)}

    def responder(self, comentario_id, texto, publicacion=''):
        """Respuesta pública a un comentario de primer nivel, como el canal. Cuesta 50 unidades."""
        if not ID_COMENTARIO.match(str(comentario_id or '')):
            raise ErrorRed('El comentario elegido no es válido.', motivo='comentario')
        cuota.reservar('comments.insert', self.config.sesion_id)
        respuesta = pedir('POST', f'{API}/comments?part=snippet', HOSTS, headers=self._cabeceras(),
                          json={'snippet': {'parentId': comentario_id, 'textOriginal': texto}})
        if respuesta.status_code != 200:
            self._fallo(respuesta, 'comments.insert')
        return str(json_de(respuesta).get('id') or '')

    def video_propio(self, video_id):
        """`snippet` y `status` de un video del canal (1 unidad), para editarlo sin perder lo que no se toca."""
        if not ID_VIDEO.match(str(video_id or '')):
            raise ErrorRed('El video pedido no es válido.', motivo='video')
        items = self._get('videos', 'videos.list', {'part': 'snippet,status', 'id': video_id}).get('items') or []
        video = items[0] if items and isinstance(items[0], dict) else None
        if video is None or str((video.get('snippet') or {}).get('channelId') or '') != self.config.cuenta_id:
            raise ErrorRed('YouTube no encontró este video en tu canal.', estado=404, motivo='video')
        return video

    def _actualizar(self, parte, cuerpo):
        cuota.reservar('videos.update', self.config.sesion_id)
        respuesta = pedir('PUT', f'{API}/videos?part={parte}', HOSTS, headers=self._cabeceras(), json=cuerpo)
        if respuesta.status_code != 200:
            self._fallo(respuesta, 'videos.update')
        return json_de(respuesta)

    def editar_video(self, video_id, titulo, descripcion=None):
        """Cambia título y descripción (videos.update, 50 unidades). YouTube borra lo que no se manda en `snippet`:
        se reenvían la categoría, las etiquetas y los idiomas que ya tenía. Con `descripcion` None se reenvía la que el
        video tiene en este momento (la recién leída), nunca una copia guardada."""
        snippet = dict(self.video_propio(video_id).get('snippet') or {})
        nuevo = {clave: snippet[clave] for clave in ('categoryId', 'tags', 'defaultLanguage', 'defaultAudioLanguage')
                 if snippet.get(clave)}
        nuevo.update(title=titulo, description=str(snippet.get('description') or '') if descripcion is None else descripcion)
        nuevo.setdefault('categoryId', CATEGORIA_POR_DEFECTO)
        return self._actualizar('snippet', {'id': video_id, 'snippet': nuevo})

    def cambiar_privacidad(self, video_id, privacidad):
        """Privado (oculto) o público (videos.update de `status`, 50 unidades). YouTube vuelve a sus valores por defecto
        `embeddable`, `publicStatsViewable` y `license` si no se mandan: se reenvía el estado leído. Devuelve la
        privacidad que tenía antes, para volver a ella al mostrarlo. Si ya tiene la pedida, no escribe ni gasta las 50
        unidades; un video programado (privado con `publishAt`) no se toca: se cambia en YouTube Studio."""
        if privacidad not in PRIVACIDADES:
            raise ErrorRed('La privacidad pedida no es válida.', motivo='privacidad')
        estado = dict(self.video_propio(video_id).get('status') or {})
        if estado.get('publishAt') and estado.get('privacyStatus') == 'private':
            raise ErrorRed(PROGRAMADO, motivo='programado')
        if estado.get('privacyStatus') == privacidad:
            return privacidad
        nuevo = {clave: estado[clave] for clave in ('embeddable', 'license', 'publicStatsViewable',
                                                    'selfDeclaredMadeForKids', 'containsSyntheticMedia')
                 if clave in estado}
        nuevo['privacyStatus'] = privacidad
        self._actualizar('status', {'id': video_id, 'status': nuevo})
        return str(estado.get('privacyStatus') or '')

    def eliminar_video(self, video_id):
        """Borra el video del canal (videos.delete, 50 unidades). YouTube responde 204 sin cuerpo."""
        if not ID_VIDEO.match(str(video_id or '')):
            raise ErrorRed('El video pedido no es válido.', motivo='video')
        cuota.reservar('videos.delete', self.config.sesion_id)
        respuesta = pedir('DELETE', f"{API}/videos?{urlencode({'id': video_id})}", HOSTS, headers=self._cabeceras())
        if respuesta.status_code not in (200, 204):
            self._fallo(respuesta, 'videos.delete')
        return True

    def subir(self, archivo, metadatos):
        """Sube un video con el protocolo reanudable, en partes de `TAMANO_PARTE`. Devuelve el video creado.

        `metadatos`: titulo, descripcion, etiquetas (lista), privacidad, para_ninos, sintetico, promocion,
        notificar. Todo se envía siempre de forma explícita: la privacidad, "hecho para niños", el contenido
        sintético y la promoción pagada los decide la persona en el formulario.
        """
        extension = (archivo.name.rsplit('.', 1)[-1] if '.' in archivo.name else '').lower()
        tipo = TIPOS_VIDEO.get(extension, 'application/octet-stream')
        total = int(archivo.size or 0)
        cuota.reservar('videos.insert', self.config.sesion_id)
        try:
            return self._subir(archivo, metadatos, tipo, total)
        except ErrorRed as error:
            if not getattr(error, 'subida_empezada', True):
                cuota.devolver('videos.insert', self.config.sesion_id)
            raise

    def _subir(self, archivo, metadatos, tipo, total):
        """La subida reanudable. Un `ErrorRed` lleva `subida_empezada`: False si YouTube no llegó a recibir ninguna
        parte (se puede reintentar y la cuota se devuelve), True si ya se enviaron bytes (el resultado es incierto)."""
        cuerpo = {
            'snippet': {'title': metadatos['titulo'], 'description': metadatos['descripcion'],
                        'tags': metadatos['etiquetas'], 'categoryId': CATEGORIA_POR_DEFECTO},
            'status': {'privacyStatus': metadatos['privacidad'], 'selfDeclaredMadeForKids': metadatos['para_ninos'],
                       'containsSyntheticMedia': metadatos['sintetico'], 'embeddable': True, 'license': 'youtube'},
            'paidProductPlacementDetails': {'hasPaidProductPlacement': metadatos['promocion']},
        }
        parametros = urlencode({'uploadType': 'resumable', 'part': 'snippet,status,paidProductPlacementDetails',
                                'notifySubscribers': 'true' if metadatos['notificar'] else 'false'})
        try:
            inicio = pedir('POST', f'{SUBIDA}?{parametros}', HOSTS, json=cuerpo, headers={
                **self._cabeceras(), 'X-Upload-Content-Length': str(total), 'X-Upload-Content-Type': tipo})
            if inicio.status_code != 200:
                self._fallo(inicio, 'videos.insert')
            destino = inicio.headers.get('Location') or ''
            if (urlsplit(destino).hostname or '') not in HOSTS:
                raise ErrorRed('YouTube no entregó una dirección de subida válida.', motivo='destino')
        except ErrorRed as error:
            error.subida_empezada = False
            raise
        enviado = 0
        archivo.seek(0)
        try:
            return self._partes(archivo, destino, total, tipo)
        except ErrorRed as error:
            error.subida_empezada = True
            raise

    def _partes(self, archivo, destino, total, tipo):
        enviado = 0
        while enviado < total:
            bloque = archivo.read(TAMANO_PARTE)
            if not bloque:
                break
            final = enviado + len(bloque) - 1
            respuesta = self._parte(destino, bloque, enviado, final, total, tipo)
            if respuesta.status_code in (200, 201):
                video = json_de(respuesta)
                return {'id': str(video.get('id') or ''),
                        'estado': str((video.get('status') or {}).get('uploadStatus') or ''),
                        'privacidad': str((video.get('status') or {}).get('privacyStatus') or '')}
            rango = respuesta.headers.get('Range') or ''
            enviado = int(rango.rsplit('-', 1)[-1]) + 1 if re.match(r'^bytes=0-\d+$', rango) else final + 1
            archivo.seek(enviado)
        raise ErrorRed('La subida terminó sin que YouTube confirmara el video. Revisa tu canal antes de reintentar.',
                       motivo='sin_confirmar')

    def _parte(self, destino, bloque, inicio, final, total, tipo):
        for intento in range(INTENTOS_PARTE):
            try:
                respuesta = pedir('PUT', destino, HOSTS, tiempo=TIEMPO_PARTE, data=bloque, headers={
                    'Authorization': f'Bearer {self.config.access_token}', 'Content-Type': tipo,
                    'Content-Length': str(len(bloque)), 'Content-Range': f'bytes {inicio}-{final}/{total}'})
            except ErrorRed:
                if intento + 1 == INTENTOS_PARTE:
                    raise
                time.sleep(2 ** intento)
                continue
            if respuesta.status_code in (200, 201, 308):
                return respuesta
            if respuesta.status_code in (500, 502, 503, 504) and intento + 1 < INTENTOS_PARTE:
                time.sleep(2 ** intento)
                continue
            if respuesta.status_code == 404:
                raise ErrorRed('La sesión de subida de YouTube venció. Vuelve a subir el video.', estado=404,
                               motivo='sesion_subida')
            self._fallo(respuesta, 'videos.insert')
        raise ErrorRed('YouTube no recibió el video. Vuelve a intentarlo.', motivo='parte')


Servicio = ServicioYouTube
FALTA_PERMISO = ('No concediste el permiso para administrar tus videos y comentarios de YouTube. Vuelve a pulsar '
                 '"Conectar" y marca la casilla de YouTube.')


def conectar(request, tokens):
    """Vuelta del inicio de sesión de Google: confirma el canal elegido y lo guarda en el equipo del usuario."""
    from whatsapp.view_cuentas_oauth import guardar_y_volver
    concedidos = set(str(tokens.get('scope') or '').split())
    if concedidos and not concedidos.issuperset(PERMISOS):
        from seguridad.fallos_permisos import registrar_no_concedido
        registrar_no_concedido('youtube', [p for p in PERMISOS if p not in concedidos],
                               getattr(getattr(request, 'user', None), 'pk', None))
        raise ErrorRed(FALTA_PERMISO, motivo='permiso')
    temporal = SimpleNamespace(access_token=str(tokens.get('access_token') or ''), datos={}, cuenta_id='',
                               sesion_id=None)
    try:
        canal = ServicioYouTube(temporal).canal()
    except cuota.CuotaAgotada as agotada:
        raise ErrorRed(agotada.mensaje, motivo='cuota') from None
    if not canal['id']:
        raise ErrorRed('La cuenta de Google elegida no tiene un canal de YouTube.', motivo='sin_canal')
    return guardar_y_volver(request, 'youtube', canal, tokens)
