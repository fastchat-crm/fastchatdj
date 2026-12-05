"""Cliente de TikTok para una cuenta conectada por OAuth: perfil y videos (Display API) y publicar video (Content Posting API).

Solo habla con `open.tiktokapis.com` y con el host de subida que TikTok devuelve al iniciar la publicación (siempre https
y de `*.tiktokapis.com`). Cada método devuelve datos simples; cualquier fallo de TikTok sale como `ErrorRed` con un texto
propio en español, sin tokens ni la respuesta cruda. Mientras la app no pase la auditoría de Content Posting, TikTok
deja todo lo publicado como privado ("SELF_ONLY"): `publicar_video` pide el nivel más abierto que permita la cuenta.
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
}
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

    def perfil(self):
        respuesta = pedir('GET', f'{API}/v2/user/info/?fields={CAMPOS_PERFIL}', HOSTS, headers=self._cabecera())
        usuario = _verificar(respuesta).get('user') or {}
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
        datos = _verificar(respuesta)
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
        """Niveles de privacidad que la cuenta permite hoy (TikTok lo exige antes de publicar)."""
        respuesta = pedir('POST', f'{API}/v2/post/publish/creator_info/query/', HOSTS,
                          headers=self._cabecera({'Content-Type': 'application/json; charset=UTF-8'}))
        datos = _verificar(respuesta)
        niveles = [n for n in (datos.get('privacy_level_options') or []) if n in PRIVACIDAD]
        return {'privacidad': niveles or ['SELF_ONLY'], 'duracion_maxima': datos.get('max_video_post_duration_sec'),
                'nombre': str(datos.get('creator_nickname') or '')}

    def publicar_video(self, titulo, contenido, tamano, privacidad=None):
        """Sube un video MP4/MOV/WEBM (`contenido`: bytes) y devuelve el `publish_id`. El estado final se consulta con
        `estado_publicacion`: TikTok lo procesa de forma asíncrona."""
        titulo = (titulo or '').strip()[:LARGO_TITULO]
        if not 0 < tamano <= MAXIMO_VIDEO or len(contenido) != tamano:
            raise ErrorRed('El video está vacío o es demasiado grande.', motivo='tamano')
        permitidas = self.opciones_de_publicacion()['privacidad']
        nivel = privacidad if privacidad in permitidas else permitidas[0]
        trozo = tamano if tamano <= TROZO_MAXIMO else TROZO_MAXIMO
        total = max(1, math.ceil(tamano / trozo)) if tamano > TROZO_MAXIMO else 1
        respuesta = pedir('POST', f'{API}/v2/post/publish/video/init/', HOSTS,
                          headers=self._cabecera({'Content-Type': 'application/json; charset=UTF-8'}), json={
                              'post_info': {'title': titulo, 'privacy_level': nivel},
                              'source_info': {'source': 'FILE_UPLOAD', 'video_size': tamano, 'chunk_size': trozo,
                                              'total_chunk_count': total}})
        datos = _verificar(respuesta)
        publish_id, destino = str(datos.get('publish_id') or ''), str(datos.get('upload_url') or '')
        partes = urlsplit(destino)
        if not publish_id or partes.scheme != 'https' or not (partes.hostname or '').endswith('.tiktokapis.com'):
            raise ErrorRed(GENERICO, motivo='subida')
        for numero in range(total):
            inicio = numero * trozo
            fin = min(inicio + trozo, tamano) - 1
            subida = pedir('PUT', destino, (partes.hostname,), tiempo=(3.05, 120), data=contenido[inicio:fin + 1], headers={
                'Content-Type': 'video/mp4', 'Content-Range': f'bytes {inicio}-{fin}/{tamano}'})
            if subida.status_code not in (200, 201, 206):
                raise ErrorRed(GENERICO, estado=subida.status_code, motivo='subida')
        return {'publish_id': publish_id, 'privacidad': nivel}

    def estado_publicacion(self, publish_id):
        respuesta = pedir('POST', f'{API}/v2/post/publish/status/fetch/', HOSTS,
                          headers=self._cabecera({'Content-Type': 'application/json; charset=UTF-8'}),
                          json={'publish_id': str(publish_id)})
        datos = _verificar(respuesta)
        return {'estado': str(datos.get('status') or ''), 'motivo': str(datos.get('fail_reason') or '')[:80]}
