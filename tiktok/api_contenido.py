"""Cliente de TikTok para una cuenta conectada por OAuth: perfil y videos (Display API) y publicar video (Content Posting API).

Solo habla con `open.tiktokapis.com` y con el host de subida que TikTok devuelve al iniciar la publicación (siempre https
y de `*.tiktokapis.com`). Cada método devuelve datos simples; cualquier fallo de TikTok sale como `ErrorRed` con un texto
propio en español, sin tokens ni la respuesta cruda. Mientras la app no pase la auditoría de Content Posting, TikTok
deja todo lo publicado como privado ("SELF_ONLY"). `publicar_video` usa la privacidad y las opciones que eligió la
persona (Content Sharing Guidelines: sin valor por defecto) y no publica si la cuenta ya no las permite.
Referencia: https://developers.tiktok.com/doc/content-posting-api-reference-direct-post
Documentación: .ai/docs/tiktok_oauth.md.
"""
import math
from urllib.parse import urlsplit

from whatsapp.cuentas_oauth import ErrorRed, RECONECTAR, json_de, pedir

API = 'https://open.tiktokapis.com'
HOSTS = ('open.tiktokapis.com',)
CAMPOS_PERFIL = 'open_id,display_name,avatar_url'
CAMPOS_VIDEO = 'id,title,video_description,cover_image_url,create_time,share_url,duration,view_count,like_count,comment_count,share_count'
MAXIMO_VIDEOS = 20
TIPOS_VIDEO = ('mp4', 'mov', 'webm')
MAXIMO_VIDEO = 500 * 1024 * 1024
TROZO_MAXIMO = 64 * 1024 * 1024
TROZO_MINIMO = 5 * 1024 * 1024
PRIVACIDAD = ('PUBLIC_TO_EVERYONE', 'MUTUAL_FOLLOW_FRIENDS', 'FOLLOWER_OF_CREATOR', 'SELF_ONLY')
NOMBRE_PRIVACIDAD = {'PUBLIC_TO_EVERYONE': 'Todo el mundo', 'MUTUAL_FOLLOW_FRIENDS': 'Amigos (se siguen mutuamente)',
                     'FOLLOWER_OF_CREATOR': 'Seguidores', 'SELF_ONLY': 'Solo yo'}
MAXIMO_FOTOS = 35
LARGO_DESCRIPCION_FOTO = 4000
TIPO_MIME = {'mp4': 'video/mp4', 'mov': 'video/quicktime', 'webm': 'video/webm'}
TEXTO_PRIVACIDAD_NO_DISPONIBLE = ('La privacidad elegida ya no está disponible en tu cuenta de TikTok: edita la pieza y '
                                  'elige otra.')
TEXTO_MARCA_PRIVADA = 'El contenido de marca no puede ser privado: elige otra opción de quién puede verlo.'
LARGO_TITULO = 2200
MENSAJES = {
    'access_token_invalid': (RECONECTAR, True),
    'scope_not_authorized': ('Falta un permiso de TikTok. Vuelve a pulsar "Reconectar" y acepta todos los permisos.', True),
    'scope_permission_missed': ('Falta un permiso de TikTok. Vuelve a pulsar "Reconectar" y acepta todos los permisos.', True),
    'rate_limit_exceeded': ('TikTok pidió esperar un momento. Vuelve a intentarlo en unos minutos.', False),
    'spam_risk_too_many_posts': ('TikTok limitó las publicaciones de hoy para esta cuenta. Vuelve a intentarlo mañana.', False),
    'spam_risk_user_banned_from_posting': ('TikTok no deja publicar a esta cuenta por ahora.', False),
    'unaudited_client_can_only_post_to_private_accounts': (
        'La app de MensajerIA aún no pasó la auditoría de publicación de TikTok: la cuenta debe ser privada.', False),
    'url_ownership_unverified': ('TikTok no pudo verificar el dominio del sitio. Avisa al administrador.', False),
    'reached_active_user_cap': ('TikTok llegó al tope diario de cuentas que pueden publicar desde MensajerIA. Vuelve a '
                                'intentarlo mañana.', False),
    'privacy_level_option_mismatch': (TEXTO_PRIVACIDAD_NO_DISPONIBLE, False),
    'invalid_publish_id': ('TikTok ya no reconoce esta publicación.', False),
    'spam_risk_too_many_pending_share': ('Ya hay 5 envíos a la bandeja de TikTok sin terminar en las últimas 24 horas: '
                                         'termina o borra alguno en la app de TikTok y vuelve a intentarlo.', False),
    'app_version_check_failed': ('Para recibir borradores, la app de TikTok de la cuenta debe estar en la versión 31.8 o '
                                 'más nueva: actualízala y vuelve a intentarlo.', False),
    'photo_pull_failed': ('TikTok no pudo descargar las fotos del sitio. Avisa al administrador.', False),
    'token_not_authorized_for_specified_publish_id': ('TikTok ya no reconoce esta publicación.', False),
}
FALLOS = {
    'file_format_check_failed': 'TikTok no aceptó el formato del video: súbelo en MP4 (H.264).',
    'duration_check_failed': 'TikTok no aceptó la duración del video.',
    'frame_rate_check_failed': 'TikTok no aceptó los cuadros por segundo del video (de 23 a 60).',
    'picture_size_check_failed': 'TikTok no aceptó las medidas del video (de 360 a 4096 px por lado).',
    'internal': 'TikTok tuvo un problema interno al procesar el video.',
    'publish_cancelled': 'La publicación se canceló en TikTok.',
    'photo_pull_failed': 'TikTok no pudo descargar las fotos del sitio (dirección no verificada o no pública).',
    'video_pull_failed': 'TikTok no pudo descargar el video del sitio.',
    'auth_removed': 'Se quitó el permiso de MensajerIA en TikTok: vuelve a conectar la cuenta.',
    'spam_risk_too_many_posts': 'TikTok limitó las publicaciones de hoy para esta cuenta. Vuelve a intentarlo mañana.',
    'spam_risk_user_banned_from_posting': 'TikTok no deja publicar a esta cuenta por ahora.',
    'spam_risk_text': 'TikTok rechazó el texto del video: revísalo y vuelve a aprobarlo.',
    'spam_risk': 'TikTok rechazó la publicación por riesgo de spam.',
}
FALLOS_REINTENTABLES = ('internal',)
GENERICO = 'TikTok no pudo completar la solicitud. Vuelve a intentarlo más tarde.'


def _verificar(respuesta):
    """Cuerpo `data` de una respuesta de TikTok; lanza `ErrorRed` si el estado o el código de error no es "ok"."""
    cuerpo = json_de(respuesta)
    error = cuerpo.get('error') if isinstance(cuerpo.get('error'), dict) else {}
    codigo = str(error.get('code') or ('ok' if respuesta.status_code == 200 else ''))
    if respuesta.status_code == 200 and codigo == 'ok':
        datos = cuerpo.get('data')
        return datos if isinstance(datos, dict) else {}
    mensaje, reconectar = MENSAJES.get(codigo, (GENERICO, respuesta.status_code == 401))
    raise ErrorRed(mensaje, estado=respuesta.status_code, motivo=codigo[:40] or 'error', reconectar=reconectar)


class ClienteTikTok:
    """`config` es la `ConfigOAuthRed` de la cuenta (con su token vigente: usa `cuentas_oauth.token_vigente` antes)."""

    def __init__(self, config):
        self.config = config

    def _cabecera(self, extra=None):
        return {'Authorization': f'Bearer {self.config.access_token}', **(extra or {})}

    def _leer(self, respuesta, permiso=''):
        """`_verificar`; si TikTok rechaza el token o un permiso, el fallo va a «Fallos recientes por permisos»
        (`seguridad/fallos_permisos.py`) y el error lleva su traducción."""
        try:
            return _verificar(respuesta)
        except ErrorRed as error:
            from seguridad.fallos_permisos import (CODIGOS_APP_TIKTOK, CODIGOS_PERMISO_TIKTOK, CODIGOS_TOKEN_TIKTOK,
                                                   registrar)
            cuerpo = json_de(respuesta)
            codigo = str((cuerpo.get('error') if isinstance(cuerpo.get('error'), dict) else {}).get('code') or '')
            if codigo in CODIGOS_PERMISO_TIKTOK + CODIGOS_TOKEN_TIKTOK + CODIGOS_APP_TIKTOK:
                error.traduccion = registrar('tiktok', cuerpo, respuesta.status_code, permiso,
                                             sesion_id=getattr(self.config, 'sesion_id', None))
            raise

    def perfil(self):
        respuesta = pedir('GET', f'{API}/v2/user/info/?fields={CAMPOS_PERFIL}', HOSTS, headers=self._cabecera())
        usuario = self._leer(respuesta, 'user.info.basic').get('user') or {}
        return {'id': str(usuario.get('open_id') or ''), 'nombre': str(usuario.get('display_name') or ''),
                'avatar': str(usuario.get('avatar_url') or '')}

    def videos(self, cursor=None, cuantos=MAXIMO_VIDEOS, crudos=False):
        """Una página de videos. Con `crudos=True` (lo usa el colector de métricas) una cifra que TikTok no mandó
        queda en None; sin él, en 0, como siempre la muestra la pantalla."""
        cifra = (lambda v, clave: v.get(clave)) if crudos else (lambda v, clave: v.get(clave) or 0)
        cuerpo = {'max_count': max(1, min(int(cuantos), MAXIMO_VIDEOS))}
        if cursor:
            cuerpo['cursor'] = int(cursor)
        respuesta = pedir('POST', f'{API}/v2/video/list/?fields={CAMPOS_VIDEO}', HOSTS,
                          headers=self._cabecera({'Content-Type': 'application/json'}), json=cuerpo)
        datos = self._leer(respuesta, 'video.list')
        return {
            'videos': [{
                'id': str(v.get('id') or ''), 'titulo': str(v.get('title') or v.get('video_description') or ''),
                'portada': str(v.get('cover_image_url') or ''), 'enlace': str(v.get('share_url') or ''),
                'fecha': v.get('create_time'), 'duracion': v.get('duration'),
                'vistas': cifra(v, 'view_count'), 'me_gusta': cifra(v, 'like_count'),
                'comentarios': cifra(v, 'comment_count'), 'compartidos': cifra(v, 'share_count'),
            } for v in (datos.get('videos') or []) if isinstance(v, dict)],
            'cursor': datos.get('cursor'), 'hay_mas': bool(datos.get('has_more')),
        }

    def opciones_de_publicacion(self):
        """Lo que la cuenta permite hoy (`creator_info`; TikTok exige consultarlo antes de publicar): niveles de privacidad
        (solo los que devuelve, sin elegir ninguno), si los comentarios, el dúo y el stitch están apagados en la cuenta,
        la duración máxima del video y el nombre, usuario y foto de quien publica."""
        respuesta = pedir('POST', f'{API}/v2/post/publish/creator_info/query/', HOSTS,
                          headers=self._cabecera({'Content-Type': 'application/json; charset=UTF-8'}))
        datos = self._leer(respuesta, 'video.publish')
        niveles = [n for n in (datos.get('privacy_level_options') or []) if n in PRIVACIDAD]
        duracion = datos.get('max_video_post_duration_sec')
        return {'privacidad': niveles, 'duracion_maxima': duracion if isinstance(duracion, int) else None,
                'nombre': str(datos.get('creator_nickname') or ''), 'usuario': str(datos.get('creator_username') or ''),
                'avatar': str(datos.get('creator_avatar_url') or ''),
                'comentarios_apagados': bool(datos.get('comment_disabled')),
                'duo_apagado': bool(datos.get('duet_disabled')), 'stitch_apagado': bool(datos.get('stitch_disabled'))}

    def publicar_video(self, titulo, contenido, tamano, privacidad=None, opciones=None, tipo='mp4', al_iniciar=None):
        """Direct Post con FILE_UPLOAD: consulta `creator_info`, inicia la publicación con lo que la persona eligió y sube el
        video por trozos. Devuelve el `publish_id`; el estado final se consulta con `estado_publicacion` (TikTok lo
        procesa de forma asíncrona).

        `contenido`: bytes o un archivo abierto en binario. `privacidad`: la que eligió la persona; si la cuenta ya no la
        permite, no se publica (TikTok no deja elegir por ella). `opciones`: `comentarios`, `duo` y `stitch` (permitir),
        `marca_propia` (promociona tu marca) y `contenido_marca` (colaboración pagada). `al_iniciar(publish_id)` se llama
        en cuanto TikTok acepta la publicación, antes de subir: así quien llama guarda el id aunque la subida falle.
        Trozos (https://developers.tiktok.com/doc/content-posting-api-media-transfer-guide): hasta 64 MB va entero; más,
        en trozos de 64 MB y el último lleva el resto (total = tamaño // trozo)."""
        titulo = (titulo or '').strip()[:LARGO_TITULO]
        opciones = opciones or {}
        if not 0 < tamano <= MAXIMO_VIDEO or (isinstance(contenido, (bytes, bytearray)) and len(contenido) != tamano):
            raise ErrorRed('El video está vacío o es demasiado grande.', motivo='tamano')
        cuenta = self.opciones_de_publicacion()
        if privacidad not in cuenta['privacidad']:
            raise ErrorRed(TEXTO_PRIVACIDAD_NO_DISPONIBLE, motivo='privacidad')
        if opciones.get('contenido_marca') and privacidad == 'SELF_ONLY':
            raise ErrorRed(TEXTO_MARCA_PRIVADA, motivo='privacidad')
        trozo, total = self._trozos(tamano)
        respuesta = pedir('POST', f'{API}/v2/post/publish/video/init/', HOSTS,
                          headers=self._cabecera({'Content-Type': 'application/json; charset=UTF-8'}), json={
                              'post_info': {
                                  'title': titulo, 'privacy_level': privacidad,
                                  'disable_comment': cuenta['comentarios_apagados'] or not opciones.get('comentarios'),
                                  'disable_duet': cuenta['duo_apagado'] or not opciones.get('duo'),
                                  'disable_stitch': cuenta['stitch_apagado'] or not opciones.get('stitch'),
                                  'brand_content_toggle': bool(opciones.get('contenido_marca')),
                                  'brand_organic_toggle': bool(opciones.get('marca_propia'))},
                              'source_info': {'source': 'FILE_UPLOAD', 'video_size': tamano, 'chunk_size': trozo,
                                              'total_chunk_count': total}})
        publish_id = self._subir(self._leer(respuesta, 'video.publish'), contenido, tamano, trozo, total, tipo,
                                 al_iniciar)
        return {'publish_id': publish_id, 'privacidad': privacidad}

    @staticmethod
    def _trozos(tamano):
        """(trozo, total): hasta 64 MB va entero; más, trozos de 64 MB y el último con el resto (total = tamaño // trozo)."""
        trozo = tamano if tamano <= TROZO_MAXIMO else TROZO_MAXIMO
        return trozo, tamano // trozo

    def enviar_video_borrador(self, contenido, tamano, tipo='mp4', al_iniciar=None):
        """Upload a la bandeja (`video.upload`, https://developers.tiktok.com/doc/content-posting-api-reference-upload-video):
        el video llega como borrador a la app de TikTok de la cuenta y la persona lo termina ahí (texto, sonido de la
        biblioteca de TikTok, privacidad) y lo publica. Sin `post_info`: la API no recibe texto ni privacidad. TikTok
        permite como mucho 5 envíos pendientes cada 24 horas por cuenta."""
        if not 0 < tamano <= MAXIMO_VIDEO or (isinstance(contenido, (bytes, bytearray)) and len(contenido) != tamano):
            raise ErrorRed('El video está vacío o es demasiado grande.', motivo='tamano')
        trozo, total = self._trozos(tamano)
        respuesta = pedir('POST', f'{API}/v2/post/publish/inbox/video/init/', HOSTS,
                          headers=self._cabecera({'Content-Type': 'application/json; charset=UTF-8'}), json={
                              'source_info': {'source': 'FILE_UPLOAD', 'video_size': tamano, 'chunk_size': trozo,
                                              'total_chunk_count': total}})
        publish_id = self._subir(self._leer(respuesta, 'video.upload'), contenido, tamano, trozo, total, tipo,
                                 al_iniciar)
        return {'publish_id': publish_id}

    def publicar_fotos(self, urls, descripcion, borrador=False, privacidad=None, opciones=None):
        """Foto o carrusel de fotos (https://developers.tiktok.com/doc/content-posting-api-reference-photo-post):
        `/v2/post/publish/content/init/` con `media_type=PHOTO` y `PULL_FROM_URL` (TikTok descarga cada JPEG de su URL
        https pública, que debe estar en el dominio o prefijo verificado en URL properties; no sigue redirecciones).
        Directo (`DIRECT_POST`, `video.publish`): privacidad elegida (debe estar en `creator_info`), comentarios,
        `auto_add_music` (`opciones['musica']`) y contenido comercial. Borrador (`MEDIA_UPLOAD`, `video.upload`): solo el
        texto; llega a la bandeja de la app. Hasta 35 fotos JPEG o WebP de hasta 1080p y 20 MB cada una."""
        opciones = opciones or {}
        urls = [str(u) for u in urls or []]
        if not 1 <= len(urls) <= MAXIMO_FOTOS or not all(u.startswith('https://') for u in urls):
            raise ErrorRed('Las fotos no tienen una dirección pública válida.', motivo='fotos')
        info = {'description': (descripcion or '').strip()[:LARGO_DESCRIPCION_FOTO]}
        if not borrador:
            cuenta = self.opciones_de_publicacion()
            if privacidad not in cuenta['privacidad']:
                raise ErrorRed(TEXTO_PRIVACIDAD_NO_DISPONIBLE, motivo='privacidad')
            if opciones.get('contenido_marca') and privacidad == 'SELF_ONLY':
                raise ErrorRed(TEXTO_MARCA_PRIVADA, motivo='privacidad')
            info.update({'privacy_level': privacidad,
                         'disable_comment': cuenta['comentarios_apagados'] or not opciones.get('comentarios'),
                         'auto_add_music': bool(opciones.get('musica')),
                         'brand_content_toggle': bool(opciones.get('contenido_marca')),
                         'brand_organic_toggle': bool(opciones.get('marca_propia'))})
        respuesta = pedir('POST', f'{API}/v2/post/publish/content/init/', HOSTS,
                          headers=self._cabecera({'Content-Type': 'application/json; charset=UTF-8'}), json={
                              'post_info': info, 'media_type': 'PHOTO',
                              'post_mode': 'MEDIA_UPLOAD' if borrador else 'DIRECT_POST',
                              'source_info': {'source': 'PULL_FROM_URL', 'photo_cover_index': 0, 'photo_images': urls}})
        publish_id = str(self._leer(respuesta, 'video.upload' if borrador else 'video.publish').get('publish_id') or '')
        if not publish_id:
            raise ErrorRed(GENERICO, motivo='fotos')
        return {'publish_id': publish_id}

    def _subir(self, datos, contenido, tamano, trozo, total, tipo, al_iniciar):
        """Sube el video por trozos al `upload_url` (siempre https de `*.tiktokapis.com`) y devuelve el `publish_id`.
        `al_iniciar(publish_id)` se llama antes de subir."""
        publish_id, destino = str(datos.get('publish_id') or ''), str(datos.get('upload_url') or '')
        partes = urlsplit(destino)
        if not publish_id or partes.scheme != 'https' or not (partes.hostname or '').endswith('.tiktokapis.com'):
            raise ErrorRed(GENERICO, motivo='subida')
        if al_iniciar is not None:
            al_iniciar(publish_id)
        tipo_mime = TIPO_MIME.get(str(tipo or '').lower(), 'video/mp4')
        for numero in range(total):
            inicio = numero * trozo
            fin = tamano - 1 if numero == total - 1 else inicio + trozo - 1
            if isinstance(contenido, (bytes, bytearray)):
                parte = contenido[inicio:fin + 1]
            else:
                contenido.seek(inicio)
                parte = contenido.read(fin - inicio + 1)
            if len(parte) != fin - inicio + 1:
                raise ErrorRed('No se pudo leer el video completo del servidor.', motivo='subida')
            subida = pedir('PUT', destino, (partes.hostname,), tiempo=(3.05, 120), data=parte, headers={
                'Content-Type': tipo_mime, 'Content-Range': f'bytes {inicio}-{fin}/{tamano}'})
            if subida.status_code not in (200, 201, 206):
                raise ErrorRed(GENERICO, estado=subida.status_code, motivo='subida')
        return publish_id

    def estado_publicacion(self, publish_id):
        """Estado de una publicación (`/v2/post/publish/status/fetch/`): `estado` (PROCESSING_UPLOAD, PUBLISH_COMPLETE,
        FAILED…), `motivo` (fail_reason) y `id_post` (el primero de `publicaly_available_post_id`: solo llega cuando el
        video es público y pasó la moderación)."""
        respuesta = pedir('POST', f'{API}/v2/post/publish/status/fetch/', HOSTS,
                          headers=self._cabecera({'Content-Type': 'application/json; charset=UTF-8'}),
                          json={'publish_id': str(publish_id)})
        datos = _verificar(respuesta)
        ids = datos.get('publicaly_available_post_id') or []
        return {'estado': str(datos.get('status') or ''), 'motivo': str(datos.get('fail_reason') or '')[:80],
                'id_post': str(ids[0]) if isinstance(ids, list) and ids else ''}
