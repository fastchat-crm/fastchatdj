"""Sender Instagram Graph API (DMs) — interfaz paralela a WhatsAppService."""
from __future__ import annotations

import logging
import time
import re
from typing import Optional

import requests

from whatsapp.models import ConfigInstagram, SesionWhatsApp
from whatsapp.servicio_canal_base import ServicioCanalBase

from .urls import GRAPH_API_VERSION

logger = logging.getLogger(__name__)

GRAPH_API_BASE = f'https://graph.facebook.com/{GRAPH_API_VERSION}'
GRAPH_INSTAGRAM_BASE = f'https://graph.instagram.com/{GRAPH_API_VERSION}'
RUPLOAD_BASE = f'https://rupload.facebook.com/video-upload/{GRAPH_API_VERSION}'
FASE_HECHA = {'complete', 'completed'}
VIA_INSTAGRAM = 'instagram'
VIA_UNIFICADO = 'unificado'
CODIGO_PARAMETRO = 100
_INSIGHTS_EN_CAMPOS = re.compile(r'^insights\.metric\(([^)]*)\)\{name,values\}$')


def es_login_instagram(config):
    """True si la cuenta se conectó con Instagram Login (`ConfigInstagram.via='instagram'`): token de Instagram de 60
    días, host graph.instagram.com y sin página de Facebook. Las cuentas de Messenger no tienen `via`."""
    return getattr(config, 'via', '') == VIA_INSTAGRAM


def es_unificado(config):
    """True si la cuenta se conectó con el inicio de sesión unificado de Meta (`ConfigInstagram.via='unificado'`): host
    graph.facebook.com con `access_token`, como la vía de Facebook, pero sin página: todo va al `ig_user_id`, nunca a
    `/me` (`instagram/funciones_unificado.py`)."""
    return getattr(config, 'via', '') == VIA_UNIFICADO


def _con_valores(filas):
    """Filas de `/insights` con `values`: algunas métricas de Instagram Login llegan con `total_value`."""
    salida = []
    for fila in filas or []:
        if isinstance(fila, dict) and not fila.get('values') and isinstance(fila.get('total_value'), dict):
            fila = {**fila, 'values': [{'value': fila['total_value'].get('value')}]}
        salida.append(fila)
    return salida


def _sin_token(texto, token):
    """El texto de un error sin el token: los errores de red de `requests` traen la URL con `access_token`."""
    if token:
        texto = texto.replace(token, '***')
    return re.sub(r'(access_token=)[^&\s\'"]+', r'\1***', texto)


class InstagramService(ServicioCanalBase):
    """Envía mensajes desde una cuenta Instagram Business vinculada a una FB Page o conectada con Instagram Login
    (`via='instagram'`: graph.instagram.com, sin página; ver `_graph_request`).

    Docs: https://developers.facebook.com/docs/messenger-platform/instagram/
    """

    _ERROR_CONFIG = 'config_instagram_no_encontrada'
    _LIMITE_CHARS_MENSAJE = 1000

    def _config(self, session_id: str) -> Optional[ConfigInstagram]:
        try:
            sesion = SesionWhatsApp.objects.select_related('config_instagram').get(
                session_id=session_id
            )
        except SesionWhatsApp.DoesNotExist:
            return None
        return getattr(sesion, 'config_instagram', None)

    @staticmethod
    def _cuenta_mensajes(config):
        """Nodo que envía los mensajes: la cuenta profesional (`ig_user_id`) con Instagram Login o con el inicio
        unificado; la página con Facebook."""
        return config.ig_user_id if es_login_instagram(config) or es_unificado(config) else config.page_id

    def _por_id(self, metodo, config, params, timeout):
        """El pedido por lotes `GET /?ids=...` es de graph.facebook.com: Instagram Login no lo tiene. Arma la misma
        respuesta ({id: objeto}) con un pedido por id. `fields=insights.metric(...){name,values}` pasa a
        `GET /{id}/insights?metric=...` (devuelto como {'insights': {'data': [...]}}); otros campos, a
        `GET /{id}?fields=...`. Un id que Instagram rechaza por parámetro (código 100: una publicación sin esas métricas)
        se salta; cualquier otro fallo (permiso, límite, token, red) corta y se devuelve tal cual."""
        campos = str((params or {}).get('fields') or '')
        otros = {clave: valor for clave, valor in (params or {}).items() if clave not in ('ids', 'fields')}
        metricas = _INSIGHTS_EN_CAMPOS.match(campos)
        datos = {}
        for ident in [i.strip() for i in str((params or {}).get('ids') or '').split(',') if i.strip()]:
            if metricas:
                res = self._graph_request(metodo, f'{ident}/insights', config, timeout=timeout,
                                          params={**otros, 'metric': metricas.group(1)})
            else:
                res = self._graph_request(metodo, ident, config, timeout=timeout,
                                          params={**otros, 'fields': campos} if campos else otros)
            if not res['success']:
                error = res.get('error')
                if isinstance(error, dict) and error.get('code') == CODIGO_PARAMETRO:
                    continue
                return {**res, 'data': {}}
            cuerpo = res.get('data') or {}
            datos[ident] = {'id': ident, 'insights': {'data': _con_valores(cuerpo.get('data'))}} if metricas else cuerpo
        return {'success': True, 'status': 200, 'data': datos, 'error': None}

    def _graph_request(self, metodo, path, config, json=None, params=None, timeout=15):
        """Llamada Graph con el shape de respuesta estándar del paquete:
        {'success', 'status', 'data', 'error'} — nunca lanza al caller.

        Con Instagram Login (`es_login_instagram`) va a graph.instagram.com con el token en el encabezado
        `Authorization: Bearer`; un `GET /?ids=...` se resuelve por id (`_por_id`). Con Facebook, graph.facebook.com con
        `access_token` en la consulta, como siempre."""
        login_instagram = es_login_instagram(config)
        if login_instagram and not path and (params or {}).get('ids'):
            return self._por_id(metodo, config, params, timeout)
        try:
            if login_instagram:
                r = requests.request(
                    metodo,
                    f'{GRAPH_INSTAGRAM_BASE}/{path}',
                    params=dict(params or {}),
                    json=json,
                    timeout=timeout,
                    headers={'Authorization': f'Bearer {config.access_token}'},
                )
            else:
                r = requests.request(
                    metodo,
                    f'{GRAPH_API_BASE}/{path}',
                    params={'access_token': config.access_token, **(params or {})},
                    json=json,
                    timeout=timeout,
                )
            ok = 200 <= r.status_code < 300
            data = r.json() if r.headers.get('content-type', '').startswith('application/json') else {}
            return {
                'success': ok,
                'status':  r.status_code,
                'data':    data,
                'error':   None if ok else (data.get('error') or r.text[:400]),
            }
        except Exception as e:
            detalle = _sin_token(str(e), getattr(config, 'access_token', '') or '')
            logger.error("Graph API error %s /%s: %s: %s", metodo, path, type(e).__name__, detalle,
                         exc_info=not isinstance(e, requests.RequestException))
            return {'success': False, 'data': {}, 'error': detalle}

    def send_text_message(self, session_id, to, text, conversacion_id=None, simularEscritura=False):
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        recipient_id = to.split('@')[0] if '@' in (to or '') else to
        # Instagram/Messenger rechazan mensajes > 1000 chars (error 100) y el
        # cliente no recibe nada — se entrega en partes secuenciales.
        from whatsapp.servicio_canal_base import partir_texto_por_limite
        partes = partir_texto_por_limite(text, self._LIMITE_CHARS_MENSAJE) or ['']
        resultado = {'success': False, 'error': 'texto_vacio'}
        for parte in partes:
            payload = {
                'recipient': {'id': recipient_id},
                'message':   {'text': parte},
                'messaging_type': 'RESPONSE',
            }
            resultado = self._graph_request('post', f'{self._cuenta_mensajes(config)}/messages', config, json=payload)
            resultado['message_id'] = resultado.pop('data').get('message_id')
            if not resultado['success']:
                return resultado
        return resultado

    def send_media_message(self, session_id, to, file_path=None, file_content=None,
                           caption=None, filename=None, media_url=None,
                           media_type='image', conversacion_id=None, **kwargs):
        """media_type: image|video|audio|file. Usa `media_url` (URL pública) en Graph.

        `file_path`/`file_content`/`conversacion_id` forman parte del contrato
        común (`ServicioCanalBase`); Instagram Graph solo acepta URL pública,
        así que sin `media_url` se responde con error claro."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        if not media_url:
            return {'success': False, 'error': 'media_url_requerida_en_instagram'}
        recipient_id = to.split('@')[0] if '@' in (to or '') else to
        payload = {
            'recipient': {'id': recipient_id},
            'message': {
                'attachment': {
                    'type':    media_type,
                    'payload': {'url': media_url, 'is_reusable': True},
                },
            },
        }
        res = self._graph_request('post', f'{self._cuenta_mensajes(config)}/messages', config, json=payload, timeout=20)
        res['message_id'] = (res.pop('data') or {}).get('message_id')
        return res

    def obtener_perfil(self, session_id):
        """Valida el token: GET /{ig_user_id}?fields=username,name,followers_count."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('get', config.ig_user_id, config, params={
            'fields': 'username,name,followers_count,media_count,profile_picture_url',
        })
        data = res.pop('data')
        res['perfil'] = data if res['success'] else None
        return res

    def listar_publicaciones(self, session_id, limite=25, campos_extra=()):
        """GET /{ig_user_id}/media con métricas básicas por publicación.

        `campos_extra` suma campos de IG Media al pedido; sin él, el pedido es el de siempre. La vista
        unificada de publicaciones pide `media_product_type` (FEED, REELS) para separar feed y reels.
        """
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('get', f'{config.ig_user_id}/media', config, timeout=20, params={
            'fields': 'id,caption,media_type,media_url,thumbnail_url,'
                      'permalink,timestamp,comments_count,like_count' + ''.join(f',{c}' for c in campos_extra),
            'limit': limite,
        })
        data = res.pop('data')
        res['publicaciones'] = data.get('data', []) if res['success'] else []
        return res

    def listar_historias(self, session_id, limite=50, limite_miniaturas=0, plazo=None):
        """GET /{ig_user_id}/stories: solo las historias activas (24 horas). Pide `instagram_basic` (y las páginas
        con `pages_show_list` y `pages_read_engagement`). Devuelve {'success', 'historias': [{id, media_type,
        media_url, thumbnail_url, permalink, timestamp}], 'error'}; timeout corto, nunca lanza."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('get', f'{config.ig_user_id}/stories', config, timeout=10, params={
            'fields': 'id,media_type,media_url,thumbnail_url,permalink,timestamp', 'limit': limite,
        })
        data = res.pop('data')
        res['historias'] = data.get('data', []) if res['success'] else []
        return res

    _CAMPOS_COMENTARIO_IG = 'id,text,username,from,timestamp,parent_id,hidden'

    @staticmethod
    def _normalizar_comentario_ig(c, parent_id=''):
        autor = c.get('from') or {}
        return {
            'id':           c.get('id'),
            'texto':        c.get('text') or '',
            'autor_id':     str(autor.get('id') or ''),
            'autor_nombre': c.get('username') or autor.get('username') or '',
            'fecha':        c.get('timestamp') or '',
            'parent_id':    str(c.get('parent_id') or parent_id or ''),
        }

    def listar_comentarios_publicacion(self, session_id, media_id):
        """GET /{media_id}/comments — comentarios en vivo de una publicación,
        normalizados a {id, texto, autor_id, autor_nombre, fecha, parent_id}.

        Incluye las **respuestas anidadas** pidiendo la arista `replies`: el edge
        `/comments` de Instagram solo devuelve comentarios de primer nivel, pero
        el `comments_count` del media SÍ cuenta las respuestas — sin esto la
        grilla decía "8 comentarios" y el modal mostraba 5. Es el equivalente al
        `filter=stream` que ya usa `MessengerService` para páginas de Facebook.
        """
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        campos = self._CAMPOS_COMENTARIO_IG
        res = self._graph_request('get', f'{media_id}/comments', config, timeout=20, params={
            'fields': f'{campos},replies{{{campos}}}',
            'limit': 100,
        })
        data = res.pop('data')
        comentarios = []
        if res['success']:
            for c in data.get('data', []):
                comentarios.append(self._normalizar_comentario_ig(c))
                for r in ((c.get('replies') or {}).get('data') or []):
                    comentarios.append(self._normalizar_comentario_ig(r, parent_id=c.get('id')))
        res['comentarios'] = comentarios
        return res

    def publicar_post(self, session_id, mensaje, foto_url=None, link=None):
        """Publica en el feed de Instagram (flujo de 2 pasos: container →
        media_publish). Instagram exige una imagen con URL pública; `link`
        no está soportado (va dentro del caption si se necesita)."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        if not foto_url:
            return {'success': False, 'error': 'Instagram requiere una imagen (URL pública) para publicar.'}
        res1 = self._crear_contenedor(config, foto_url, mensaje)
        if not res1['success']:
            res1.pop('creation_id', None)
            return res1
        return self._publicar_contenedor(config, res1['creation_id'])

    def _crear_contenedor(self, config, imagen_url, caption, historia=False):
        cuerpo = {'image_url': imagen_url, 'caption': caption or ''}
        if historia:
            cuerpo = {'image_url': imagen_url, 'media_type': 'STORIES'}
        res = self._graph_request('post', f'{config.ig_user_id}/media', config, timeout=30, json=cuerpo)
        data = res.pop('data')
        res['creation_id'] = data.get('id') if res['success'] else None
        if res['success'] and not res['creation_id']:
            return {'success': False, 'error': 'Meta no devolvió el creation_id del container.', 'creation_id': None}
        return res

    def _publicar_contenedor(self, config, creation_id):
        res = self._graph_request('post', f'{config.ig_user_id}/media_publish', config, timeout=30, json={
            'creation_id': creation_id,
        })
        data = res.pop('data')
        res['post_id'] = data.get('id')
        return res

    def crear_contenedor(self, session_id, imagen_url, caption=''):
        """Fase 1 de una publicación de feed (`POST /{ig_user_id}/media`): devuelve `creation_id`. Un contenedor sin
        publicar no sale solo y caduca a las 24 h, así que volver a crearlo nunca publica dos veces."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'creation_id': None}
        return self._crear_contenedor(config, imagen_url, caption)

    def crear_contenedor_historia(self, session_id, imagen_url):
        """Fase 1 de una historia con imagen: `POST /{ig_user_id}/media` con `media_type=STORIES` e `image_url`
        (JPEG de hasta 8 MB; Meta recomienda 9:16). No lleva `caption`: la referencia lo describe para imagen, video
        y carrusel, no para historias, y los stickers de enlace no se publican por API. Devuelve `creation_id`; se
        publica con `publicar_contenedor` como el feed. Pide `instagram_basic`, `instagram_content_publish` y
        `pages_read_engagement`. Docs: https://developers.facebook.com/docs/instagram-platform/content-publishing y
        https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media"""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'creation_id': None}
        return self._crear_contenedor(config, imagen_url, '', historia=True)

    def crear_contenedor_historia_video(self, session_id, video_url):
        """Fase 1 de una historia en video: `POST /{ig_user_id}/media` con `media_type=STORIES` y `video_url` (URL
        pública del MP4 o MOV, de 3 a 60 s, 9:16 recomendado), sin `caption`. Instagram descarga y procesa el video:
        `status_code` pasa de IN_PROGRESS a FINISHED (o ERROR) y se publica con `publicar_contenedor`. Pide
        `instagram_basic`, `instagram_content_publish` y `pages_read_engagement`. Docs:
        https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media"""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'creation_id': None}
        res = self._graph_request('post', f'{config.ig_user_id}/media', config, timeout=30,
                                  json={'video_url': video_url, 'media_type': 'STORIES'})
        data = res.pop('data')
        res['creation_id'] = data.get('id') if res['success'] else None
        if res['success'] and not res['creation_id']:
            return {'success': False, 'error': 'Meta no devolvió el creation_id del container.', 'creation_id': None}
        return res

    def crear_contenedor_carrusel(self, session_id, imagenes_url, caption=''):
        """Fase 1 de un carrusel (de 2 a 10 imágenes): un contenedor hijo por imagen (`POST /{ig_user_id}/media` con
        `image_url` e `is_carousel_item=true`) y después el contenedor `media_type=CAROUSEL` con `children` (los ids en
        orden) y `caption`. Devuelve `creation_id` del contenedor CAROUSEL; se publica con `publicar_contenedor` como el
        feed y cuenta como una sola publicación en el cupo de 24 h. Un hijo que falla corta antes de crear el carrusel
        (`fase='hijos'`): un contenedor sin publicar no sale y caduca a las 24 h. Instagram recorta todas las imágenes
        a la proporción de la primera. Pide `instagram_basic`, `instagram_content_publish` y `pages_read_engagement`.
        Docs: https://developers.facebook.com/docs/instagram-platform/content-publishing#carousel-posts"""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'creation_id': None}
        hijos = []
        for imagen_url in imagenes_url:
            res = self._graph_request('post', f'{config.ig_user_id}/media', config, timeout=30, json={
                'image_url': imagen_url, 'is_carousel_item': True,
            })
            data = res.pop('data')
            if not res['success'] or not data.get('id'):
                if res['success']:
                    res = {'success': False, 'error': 'Meta no devolvió el id de una imagen del carrusel.'}
                return {**res, 'creation_id': None, 'fase': 'hijos'}
            hijos.append(str(data['id']))
        res = self._graph_request('post', f'{config.ig_user_id}/media', config, timeout=30, json={
            'media_type': 'CAROUSEL', 'children': ','.join(hijos), 'caption': caption or '',
        })
        data = res.pop('data')
        res['creation_id'] = data.get('id') if res['success'] else None
        if res['success'] and not res['creation_id']:
            return {'success': False, 'error': 'Meta no devolvió el creation_id del carrusel.', 'creation_id': None}
        return res

    def crear_contenedor_reel(self, session_id, video_url, caption='', share_to_feed=True, thumb_offset=None):
        """Fase 1 de un reel: `POST /{ig_user_id}/media` con `media_type=REELS`, `video_url` (URL pública del MP4: MOV o
        MP4 H.264, 9:16, de 3 s a 15 min, hasta 300 MB, `moov` al inicio), `caption`, `share_to_feed` (también sale en
        la cuadrícula del perfil) y `thumb_offset` (milisegundo del video que se usa de portada). Instagram descarga y
        procesa el video: `status_code` pasa de IN_PROGRESS a FINISHED (o ERROR) y se publica con
        `publicar_contenedor`. Pide `instagram_basic`, `instagram_content_publish` y `pages_read_engagement`. Docs:
        https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media"""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'creation_id': None}
        cuerpo = {'media_type': 'REELS', 'video_url': video_url, 'caption': caption or '',
                  'share_to_feed': bool(share_to_feed)}
        if thumb_offset is not None:
            cuerpo['thumb_offset'] = int(thumb_offset)
        res = self._graph_request('post', f'{config.ig_user_id}/media', config, timeout=30, json=cuerpo)
        data = res.pop('data')
        res['creation_id'] = data.get('id') if res['success'] else None
        if res['success'] and not res['creation_id']:
            return {'success': False, 'error': 'Meta no devolvió el creation_id del reel.', 'creation_id': None}
        return res

    def estado_contenedor(self, session_id, creation_id):
        """`status_code` del contenedor (EXPIRED, ERROR, FINISHED, IN_PROGRESS o PUBLISHED) y `detalle` (`status`)."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'status_code': '', 'detalle': ''}
        res = self._graph_request('get', str(creation_id), config, params={'fields': 'status_code,status'})
        data = res.pop('data')
        res['status_code'] = data.get('status_code') or ''
        res['detalle'] = data.get('status') or ''
        return res

    def publicar_contenedor(self, session_id, creation_id):
        """Fase 2 (`POST /{ig_user_id}/media_publish`): devuelve `post_id`, el id del media publicado."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'post_id': None}
        return self._publicar_contenedor(config, creation_id)

    def enlace_media(self, session_id, media_id):
        """`permalink` de un media publicado; '' si Graph no lo entrega."""
        config = self._config(session_id)
        if not config:
            return ''
        res = self._graph_request('get', str(media_id), config, params={'fields': 'permalink'})
        return (res.get('data') or {}).get('permalink') or '' if res['success'] else ''

    def cupo_publicacion(self, session_id):
        """Publicaciones hechas por API en 24 h (`content_publishing_limit`): `usadas` y `total`, o None si no vienen."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'usadas': None, 'total': None}
        res = self._graph_request('get', f'{config.ig_user_id}/content_publishing_limit', config,
                                  params={'fields': 'quota_usage,config'})
        filas = res.pop('data').get('data')
        fila = filas[0] if isinstance(filas, list) and filas and isinstance(filas[0], dict) else {}
        res['usadas'] = fila.get('quota_usage')
        res['total'] = (fila.get('config') or {}).get('quota_total')
        return res

    def responder_comentario(self, session_id, comment_id, texto):
        """Respuesta pública a un comentario: POST /{comment_id}/replies."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('post', f'{comment_id}/replies', config, json={'message': texto})
        res['reply_id'] = res.pop('data').get('id')
        return res

    def ocultar_comentario(self, session_id, comment_id, ocultar=True):
        """Oculta/muestra un comentario: POST /{comment_id} con `hide`."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('post', str(comment_id), config, json={'hide': bool(ocultar)})
        res.pop('data')
        return res

    def enviar_dm_desde_comentario(self, session_id, comment_id, texto):
        """Private reply: DM al autor de un comentario (ventana de 7 días, uno por comentario).
        POST /{page_id}/messages con recipient.comment_id (con Instagram Login, /{ig_user_id}/messages)."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        payload = {
            'recipient': {'comment_id': comment_id},
            'message':   {'text': texto},
        }
        res = self._graph_request('post', f'{self._cuenta_mensajes(config)}/messages', config, json=payload)
        data = res.pop('data')
        res['message_id'] = data.get('message_id')
        res['recipient_id'] = data.get('recipient_id')
        return res

    @staticmethod
    def _boton_graph(boton):
        """Normaliza un botón al shape de Graph. `boton` es
        {'tipo': 'postback'|'url', 'titulo', 'payload'|'url'}."""
        titulo = (boton.get('titulo') or '')[:20]
        if boton.get('tipo') == 'url':
            return {'type': 'web_url', 'title': titulo, 'url': boton.get('url')}
        return {'type': 'postback', 'title': titulo, 'payload': boton.get('payload')}

    def _enviar_plantilla_botones(self, session_id, recipient, texto, botones):
        """Button template (máx. 3 botones, texto ≤ 640 chars, título ≤ 20).
        `recipient` es {'comment_id': …} para private reply o {'id': …} para DM."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        payload = {
            'recipient': recipient,
            'message': {
                'attachment': {
                    'type': 'template',
                    'payload': {
                        'template_type': 'button',
                        'text': (texto or '')[:640],
                        'buttons': [self._boton_graph(b) for b in botones[:3]],
                    },
                },
            },
        }
        if 'id' in recipient:
            payload['messaging_type'] = 'RESPONSE'
        res = self._graph_request('post', f'{self._cuenta_mensajes(config)}/messages', config, json=payload)
        data = res.pop('data')
        res['message_id'] = data.get('message_id')
        res['recipient_id'] = data.get('recipient_id')
        return res

    def _enviar_plantilla_tarjeta(self, session_id, recipient, titulo, subtitulo, imagen_url, botones):
        """Plantilla genérica (tarjeta): imagen, título ≤ 80, subtítulo ≤ 80 y hasta 3 botones (postback o link).
        `recipient` es {'comment_id': …} para private reply o {'id': …} para DM con la ventana abierta."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        elemento = {'title': (titulo or '')[:80]}
        if subtitulo:
            elemento['subtitle'] = subtitulo[:80]
        if imagen_url:
            elemento['image_url'] = imagen_url
        if botones:
            elemento['buttons'] = [self._boton_graph(b) for b in botones[:3]]
        payload = {
            'recipient': recipient,
            'message': {
                'attachment': {
                    'type': 'template',
                    'payload': {'template_type': 'generic', 'elements': [elemento]},
                },
            },
        }
        if 'id' in recipient:
            payload['messaging_type'] = 'RESPONSE'
        res = self._graph_request('post', f'{self._cuenta_mensajes(config)}/messages', config, json=payload)
        data = res.pop('data')
        res['message_id'] = data.get('message_id')
        res['recipient_id'] = data.get('recipient_id')
        return res

    def enviar_tarjeta_desde_comentario(self, session_id, comment_id, titulo, subtitulo, imagen_url, botones):
        """Private reply con tarjeta (una sola por comentario)."""
        return self._enviar_plantilla_tarjeta(session_id, {'comment_id': comment_id}, titulo, subtitulo, imagen_url, botones)

    def enviar_tarjeta(self, session_id, to, titulo, subtitulo, imagen_url, botones):
        """DM con tarjeta a un IGSID/PSID (requiere la ventana de 24h abierta)."""
        recipient_id = to.split('@')[0] if '@' in (to or '') else to
        return self._enviar_plantilla_tarjeta(session_id, {'id': recipient_id}, titulo, subtitulo, imagen_url, botones)

    def publicar_bienvenida(self, session_id, ice_breakers, menu_persistente):
        """Publica (o, con listas vacías, quita) las preguntas de arranque y el menú fijo de Instagram:
        `POST /{page_id}/messenger_profile` con `platform: instagram` (con Instagram Login, `/me/messenger_profile` en
        graph.instagram.com; con el inicio unificado, `/{ig_user_id}/messenger_profile` en graph.facebook.com). No envía `composer_input_disabled` (no disponible en Instagram). Si Instagram lo rechaza,
        el error vuelve en la respuesta y `menu_bienvenida` lo muestra con un texto propio."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        if es_login_instagram(config):
            perfil = 'me/messenger_profile'
        else:
            perfil = f'{config.ig_user_id if es_unificado(config) else config.page_id}/messenger_profile'
        campos = {'ice_breakers': ice_breakers, 'persistent_menu': menu_persistente}
        con_datos = {campo: valor for campo, valor in campos.items() if valor}
        vacios = [campo for campo, valor in campos.items() if not valor]
        res = {'success': True}
        if con_datos:
            res = self._graph_request('post', perfil, config, json={'platform': 'instagram', **con_datos})
        if vacios and res.get('success'):
            res = self._graph_request('delete', perfil, config, json={'platform': 'instagram', 'fields': vacios})
        res.pop('data', None)
        return res

    def enviar_botones_desde_comentario(self, session_id, comment_id, texto, botones):
        """Private reply con botones (postback y/o link)."""
        return self._enviar_plantilla_botones(session_id, {'comment_id': comment_id}, texto, botones)

    def enviar_botones(self, session_id, to, texto, botones):
        """DM con botones a un IGSID/PSID (requiere la ventana de 24h abierta)."""
        recipient_id = to.split('@')[0] if '@' in (to or '') else to
        return self._enviar_plantilla_botones(session_id, {'id': recipient_id}, texto, botones)

    def enviar_dm_boton_desde_comentario(self, session_id, comment_id, texto, boton, payload_boton):
        """Private reply con un único botón postback (mensaje de apertura)."""
        return self.enviar_botones_desde_comentario(session_id, comment_id, texto, [
            {'tipo': 'postback', 'titulo': boton, 'payload': payload_boton},
        ])

    def sigue_a_la_cuenta(self, session_id, user_id):
        """¿El usuario (IGSID) sigue a la cuenta? GET /{igsid}?fields=is_user_follow_business.
        `sigue` es True/False, o None si Meta no lo informa (hay que fallar abierto)."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'sigue': None, 'error': self._ERROR_CONFIG}
        res = self._graph_request('get', str(user_id), config, params={
            'fields': 'is_user_follow_business',
        })
        data = res.pop('data')
        valor = data.get('is_user_follow_business') if res['success'] else None
        res['sigue'] = valor if isinstance(valor, bool) else None
        return res

    def send_presence_update(self, session_id, to, presence='composing'):
        return {'success': True, 'skipped': 'instagram_presence_no_soportado'}

    def close_session(self, session_id):
        return {'success': True, 'skipped': 'instagram_no_requiere_cierre'}

    def format_phone_number(self, numero):
        return numero


class MessengerService(InstagramService):
    """Messenger = misma API que IG pero sobre `config_messenger`. Reutilizamos
    todo el comportamiento y solo cambiamos el resolver de config, más los
    endpoints que difieren para páginas de Facebook (perfil, feed y comentarios
    del feed: responder es `/{comment_id}/comments` y ocultar usa `is_hidden`)."""

    _ERROR_CONFIG = 'config_messenger_no_encontrada'

    def _config(self, session_id: str):  # type: ignore[override]
        try:
            sesion = SesionWhatsApp.objects.select_related('config_messenger').get(
                session_id=session_id
            )
        except SesionWhatsApp.DoesNotExist:
            return None
        return getattr(sesion, 'config_messenger', None)

    def obtener_perfil(self, session_id):
        """Valida el token de página: GET /{page_id} con campos de página."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('get', config.page_id, config, params={
            'fields': 'id,name,category,fan_count,verification_status,picture',
        })
        data = res.pop('data')
        if res['success']:
            data['username'] = data.get('name', '')
            data['followers_count'] = data.get('fan_count', 0)
        res['perfil'] = data if res['success'] else None
        return res

    def listar_comentarios_publicacion(self, session_id, post_id):  # type: ignore[override]
        """GET /{post_id}/comments (filter=stream incluye respuestas anidadas),
        normalizado a {id, texto, autor_id, autor_nombre, fecha, parent_id}."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('get', f'{post_id}/comments', config, timeout=20, params={
            'fields': 'id,message,from{id,name},created_time,parent{id}',
            'limit': 100,
            'filter': 'stream',
        })
        data = res.pop('data')
        comentarios = []
        if res['success']:
            for c in data.get('data', []):
                autor = c.get('from') or {}
                comentarios.append({
                    'id':           c.get('id'),
                    'texto':        c.get('message') or '',
                    'autor_id':     str(autor.get('id') or ''),
                    'autor_nombre': autor.get('name') or '',
                    'fecha':        c.get('created_time') or '',
                    'parent_id':    str(((c.get('parent') or {}).get('id')) or ''),
                })
        res['comentarios'] = comentarios
        return res

    def publicar_post(self, session_id, mensaje, foto_url=None, link=None):  # type: ignore[override]
        """Publica en la página: con `foto_url` → POST /{page_id}/photos;
        sin foto → POST /{page_id}/feed con message (+ link opcional)."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        if foto_url:
            res = self._graph_request('post', f'{config.page_id}/photos', config, timeout=30, json={
                'url': foto_url,
                'caption': mensaje or '',
            })
        else:
            if not (mensaje or link):
                return {'success': False, 'error': 'La publicación necesita un texto, un link o una imagen.'}
            payload = {'message': mensaje or ''}
            if link:
                payload['link'] = link
            res = self._graph_request('post', f'{config.page_id}/feed', config, timeout=30, json=payload)
        data = res.pop('data')
        res['post_id'] = data.get('post_id') or data.get('id')
        return res

    def publicar_carrusel(self, session_id, mensaje, fotos_url):
        """Publicación de la página con varias fotos (el carrusel de Facebook): sube cada foto sin publicar
        (`POST /{page_id}/photos` con `url` y `published=false`) y publica una sola entrada en
        `POST /{page_id}/feed` con `message` y `attached_media` (`[{"media_fbid": id}, ...]`, en orden). Una foto que
        falla al subir corta antes de publicar (`fase='fotos'`): una foto sin publicar no sale sola. Devuelve
        `post_id`. Pide `pages_manage_posts`, `pages_read_engagement` y `pages_show_list`.
        Docs: https://developers.facebook.com/docs/graph-api/reference/page/feed/ y
        https://developers.facebook.com/docs/graph-api/reference/page/photos/"""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'post_id': None}
        fotos = []
        for foto_url in fotos_url:
            res = self._graph_request('post', f'{config.page_id}/photos', config, timeout=30, json={
                'url': foto_url, 'published': False,
            })
            data = res.pop('data')
            if not res['success'] or not data.get('id'):
                if res['success']:
                    res = {'success': False, 'error': 'Meta no devolvió el id de una foto del carrusel.'}
                return {**res, 'post_id': None, 'fase': 'fotos'}
            fotos.append(str(data['id']))
        res = self._graph_request('post', f'{config.page_id}/feed', config, timeout=30, json={
            'message': mensaje or '', 'attached_media': [{'media_fbid': foto} for foto in fotos],
        })
        data = res.pop('data')
        res['post_id'] = (data.get('id') or data.get('post_id')) if res['success'] else None
        return res

    def subir_foto_historia(self, session_id, foto_url):
        """Paso 1 de una historia de la página (Page Stories API): `POST /{page_id}/photos` con `url` y
        `published=false`. La foto queda subida sin publicarse y no sale sola. Devuelve `photo_id`.
        Docs: https://developers.facebook.com/docs/page-stories-api"""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'photo_id': None}
        res = self._graph_request('post', f'{config.page_id}/photos', config, timeout=30, json={
            'url': foto_url,
            'published': False,
        })
        data = res.pop('data')
        res['photo_id'] = data.get('id') if res['success'] else None
        if res['success'] and not res['photo_id']:
            return {'success': False, 'error': 'Meta no devolvió el id de la foto.', 'photo_id': None}
        return res

    def publicar_historia(self, session_id, photo_id):
        """Paso 2: `POST /{page_id}/photo_stories` con `photo_id`. Solo recibe la foto: una historia no lleva texto
        ni enlace. Devuelve `post_id`, el id de la historia. Pide `pages_manage_posts`, `pages_read_engagement` y
        `pages_show_list` (y `business_management` con un usuario del sistema). Una foto ya usada en otra
        publicación no sirve para una historia."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'post_id': None}
        res = self._graph_request('post', f'{config.page_id}/photo_stories', config, timeout=30, json={
            'photo_id': str(photo_id),
        })
        data = res.pop('data')
        res['post_id'] = data.get('post_id') if res['success'] else None
        return res

    def iniciar_historia_video(self, session_id):
        """Paso 1 de una historia en video de la página: `POST /{page_id}/video_stories` con `upload_phase=start`.
        Devuelve `video_id` (con él se sube con `subir_reel`, que usa el mismo `rupload`, y se publica) y `upload_url`.
        Un video iniciado y sin publicar no sale solo. Docs: https://developers.facebook.com/docs/page-stories-api"""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'video_id': None}
        res = self._graph_request('post', f'{config.page_id}/video_stories', config, timeout=30,
                                  json={'upload_phase': 'start'})
        data = res.pop('data')
        res['video_id'] = str(data.get('video_id') or '') if res['success'] else None
        if res['success'] and not res['video_id']:
            return {'success': False, 'error': 'Meta no devolvió el video_id de la historia.', 'video_id': None}
        return res

    def publicar_historia_video(self, session_id, video_id):
        """Paso 3: `POST /{page_id}/video_stories` con `upload_phase=finish` y `video_id`. Devuelve `post_id`, el id de
        la historia. Mismos permisos que `publicar_historia`. Una historia no lleva texto ni enlace."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'post_id': None}
        res = self._graph_request('post', f'{config.page_id}/video_stories', config, timeout=30, json={
            'upload_phase': 'finish', 'video_id': str(video_id),
        })
        data = res.pop('data')
        if res['success'] and data.get('success') is False:
            return {'success': False, 'status': res.get('status'), 'error': 'Meta no aceptó publicar la historia.',
                    'post_id': None}
        res['post_id'] = str(data.get('post_id') or '') if res['success'] else None
        return res

    def iniciar_reel(self, session_id):
        """Paso 1 de un reel de la página: `POST /{page_id}/video_reels` con `upload_phase=start`. Devuelve `video_id`
        (la llave del reel: con él se sube, se publica y se concilia) y `upload_url`. Un video iniciado y sin publicar
        no sale solo. Docs: https://developers.facebook.com/docs/video-api/guides/reels-publishing"""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'video_id': None}
        res = self._graph_request('post', f'{config.page_id}/video_reels', config, timeout=30,
                                  json={'upload_phase': 'start'})
        data = res.pop('data')
        res['video_id'] = str(data.get('video_id') or '') if res['success'] else None
        res['upload_url'] = data.get('upload_url') or ''
        if res['success'] and not res['video_id']:
            return {'success': False, 'error': 'Meta no devolvió el video_id del reel.', 'video_id': None}
        return res

    def subir_reel(self, session_id, video_id, video_url):
        """Paso 2: Meta descarga el MP4 desde `video_url` (`POST https://rupload.facebook.com/video-upload/<versión>/
        <video_id>` con los encabezados `Authorization: OAuth <token de página>` y `file_url`). Volver a subir al mismo
        `video_id` no crea otro reel. Nunca lanza; el error no lleva el token."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        token = getattr(config, 'access_token', '') or ''
        try:
            r = requests.post(f'{RUPLOAD_BASE}/{video_id}', timeout=60,
                              headers={'Authorization': f'OAuth {token}', 'file_url': video_url})
            ok = 200 <= r.status_code < 300
            data = r.json() if r.headers.get('content-type', '').startswith('application/json') else {}
            error = None if ok and data.get('success', True) else (data.get('error') or data.get('debug_info')
                                                                    or _sin_token(r.text[:400], token))
            return {'success': ok and data.get('success', True) is not False, 'status': r.status_code, 'error': error}
        except Exception as e:
            detalle = _sin_token(str(e), token)
            logger.error('Graph API error post rupload: %s: %s', type(e).__name__, detalle)
            return {'success': False, 'error': detalle}

    def publicar_reel(self, session_id, video_id, descripcion=''):
        """Paso 3: `POST /{page_id}/video_reels` con `upload_phase=finish`, `video_id`, `video_state=PUBLISHED` y
        `description`. Pide `pages_show_list`, `pages_read_engagement` y `pages_manage_posts` (la persona con la tarea
        CREATE_CONTENT en la página). Meta procesa y publica el reel después: el estado se lee con `estado_reel`."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('post', f'{config.page_id}/video_reels', config, timeout=30, json={
            'upload_phase': 'finish', 'video_id': str(video_id), 'video_state': 'PUBLISHED',
            'description': descripcion or '',
        })
        data = res.pop('data')
        if res['success'] and data.get('success') is False:
            return {'success': False, 'status': res.get('status'), 'error': 'Meta no aceptó publicar el reel.'}
        res['post_id'] = str(data.get('post_id') or '')
        return res

    def estado_reel(self, session_id, video_id):
        """Estado del reel (`GET /{video_id}?fields=status,permalink_url`): `video_status` (en minúsculas: `ready`,
        `processing`, `expired`, `upload_failed`, `error`…) y las fases `subida`, `proceso` y `publicacion`
        (`not_started`, `in_progress`, `complete` o `error`; Meta escribe `complete` o `completed` y aquí siempre queda
        `complete`), `publicado` (True si `publishing_phase.publish_status` es `published`) y `enlace` (absoluto)."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('get', str(video_id), config, timeout=15,
                                  params={'fields': 'status,permalink_url'})
        data = res.pop('data')
        estado = data.get('status') or {}
        def fase(clave):
            valor = str(((estado.get(clave) or {}).get('status')) or '').lower()
            return 'complete' if valor in FASE_HECHA else valor
        publicacion = estado.get('publishing_phase') or {}
        enlace = data.get('permalink_url') or ''
        if enlace.startswith('/'):
            enlace = 'https://www.facebook.com' + enlace
        res.update({'video_status': str(estado.get('video_status') or '').lower(), 'subida': fase('uploading_phase'),
                    'proceso': fase('processing_phase'), 'publicacion': fase('publishing_phase'),
                    'publicado': str(publicacion.get('publish_status') or '').lower() == 'published', 'enlace': enlace})
        return res

    def historia_de_foto(self, session_id, photo_id):
        """Historia de la página hecha con la foto `photo_id` (`GET /{page_id}/stories`, campo `media_id`), publicada
        o archivada: `post_id` y `url`, vacíos si no aparece. Sirve para saber si un intento anterior salió."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'post_id': '', 'url': ''}
        res = self._graph_request('get', f'{config.page_id}/stories', config, timeout=10, params={
            'fields': 'post_id,status,creation_time,media_type,media_id,url', 'limit': 50,
        })
        data = res.pop('data')
        res['post_id'] = res['url'] = ''
        if res['success']:
            for fila in data.get('data', []):
                if photo_id and str(fila.get('media_id') or '') == str(photo_id) and fila.get('post_id'):
                    res['post_id'], res['url'] = str(fila['post_id']), fila.get('url') or ''
                    break
        return res

    # comments con filter(stream): el summary default solo cuenta comentarios
    # de PRIMER nivel — las respuestas anidadas no ("FB dice 3, acá 1").
    # reactions en vez de likes: likes.summary solo cuenta el "Me gusta"
    # clásico; ama/encanta/asombra/etc. no entran ("FB dice 2 likes, acá 0").
    _CAMPOS_POSTS_BASE = ('id,message,full_picture,permalink_url,created_time,shares,'
                          'comments.filter(stream).summary(true).limit(0),'
                          'reactions.summary(true).limit(0)')
    # Métricas por publicación (read_insights + pages_read_engagement). Meta retiró post_impressions* y
    # post_impressions_unique: post_media_view son las vistas y post_total_media_view_unique el alcance.
    # Ver meta/README.md § Métricas de Facebook.
    _METRICAS_POST = (('post_media_view', 'vistas'), ('post_total_media_view_unique', 'alcance'), ('post_clicks', 'clics'))
    _IDS_POR_PEDIDO = 50
    _CODIGO_METRICA_INVALIDA = 100
    _CLAVE_RECHAZADAS = 'meta:facebook:metricas_rechazadas'
    _TTL_RECHAZADAS = 24 * 3600
    # Texto con el que Graph rechaza una métrica que no existe: "(#100) The value must be a valid insights metric".
    # Otros 100 (un campo que el nodo no admite, "Tried accessing nonexisting field (insights) on node type (Photo)",
    # o un id inaccesible) no dicen nada de la métrica y no la marcan. Un 100 que nombra un objeto ("Object with ID
    # ... does not exist") habla de una publicación, no de la métrica: nunca cuenta como evidencia.
    _TEXTO_METRICA_INVALIDA = re.compile(r'valid insights metric|invalid (insights )?metric', re.IGNORECASE)
    _TEXTO_OBJETO = re.compile(r'object with id|does not exist', re.IGNORECASE)

    @staticmethod
    def _codigo_error(res):
        error = (res or {}).get('error')
        return error.get('code') if isinstance(error, dict) else None

    @staticmethod
    def _mensaje_error(res):
        error = (res or {}).get('error')
        return str(error.get('message') or '') if isinstance(error, dict) else ''

    @staticmethod
    def _metricas_de(objeto):
        """{nombre de métrica: primer valor} del bloque `insights` de un objeto de Graph."""
        metricas = {}
        for m in (((objeto or {}).get('insights') or {}).get('data') or []):
            valores = m.get('values') or []
            if valores and m.get('name'):
                metricas[m['name']] = valores[0].get('value')
        return metricas

    def _clave_rechazadas(self, page_id):
        return f'{self._CLAVE_RECHAZADAS}:{page_id}'

    def _rechazadas(self, page_id):
        """{métrica: momento en que Meta la rechazó como inválida en esta página} con las marcas de menos de 24 horas.
        La memoria es por página (`meta:facebook:metricas_rechazadas:{page_id}`): un rechazo en una no apaga las otras.

        Cada métrica tiene su propia fecha: una marca nueva no renueva las otras. Dos procesos que marcan a la vez
        pueden pisarse y perder una marca; se acepta, porque lo peor es repetir una vez el pedido de esa métrica."""
        from whatsapp import estado_compartido
        guardadas = estado_compartido.get(self._clave_rechazadas(page_id), {}) or {}
        ahora = time.time()
        if not isinstance(guardadas, dict):
            return {}
        return {metrica: cuando for metrica, cuando in guardadas.items()
                if isinstance(cuando, (int, float)) and ahora - cuando < self._TTL_RECHAZADAS}

    def _metricas_vigentes(self, page_id):
        """Las métricas de `_METRICAS_POST` que Meta no rechazó como inválidas en las últimas 24 horas. Si el estado
        compartido no se puede leer, se piden todas."""
        try:
            rechazadas = self._rechazadas(page_id)
        except Exception as ex:
            logger.warning('No se pudo leer las métricas rechazadas de Facebook (%s): se piden todas', type(ex).__name__)
            rechazadas = {}
        return [metrica for metrica, _clave in self._METRICAS_POST if metrica not in rechazadas]

    def _marcar_rechazada(self, metrica, page_id):
        from whatsapp import estado_compartido
        try:
            rechazadas = self._rechazadas(page_id)
            rechazadas[metrica] = time.time()
            estado_compartido.set(self._clave_rechazadas(page_id), rechazadas, ttl=self._TTL_RECHAZADAS)
        except Exception as ex:
            logger.warning('No se pudo recordar la métrica rechazada de Facebook (%s)', type(ex).__name__)
            return
        logger.warning('Graph rechazó la métrica de Facebook %s como inválida: no se pide por 24 horas', metrica)

    def _metricas_sueltas(self, config, ids, metricas):
        """Pide cada métrica aparte (`GET /?ids=...`, tandas de 50) cuando Graph rechazó el pedido con todas por
        código 100. Un 100 en una métrica solo la salta en esta carga; se recuerda 24 horas (`_marcar_rechazada`)
        solo si el mensaje dice que la métrica es inválida o si otra métrica funcionó con los mismos ids en esta
        corrida. Cualquier otro fallo (permiso, límite, red) corta todas. Devuelve {id: {métrica: valor}}."""
        por_post = {}
        tandas = [ids[inicio:inicio + self._IDS_POR_PEDIDO] for inicio in range(0, len(ids), self._IDS_POR_PEDIDO)]
        tandas_que_funcionaron, fallidas, cortado = set(), [], False
        for metrica in metricas:
            for numero, tanda in enumerate(tandas):
                res = self._graph_request('get', '', config, timeout=20, params={
                    'ids': ','.join(tanda),
                    'fields': f'insights.metric({metrica}){{name,values}}',
                })
                if not res['success']:
                    if self._codigo_error(res) != self._CODIGO_METRICA_INVALIDA:
                        cortado = True
                        break
                    mensaje = self._mensaje_error(res)
                    fallidas.append((metrica, numero, bool(self._TEXTO_METRICA_INVALIDA.search(mensaje)),
                                     bool(self._TEXTO_OBJETO.search(mensaje))))
                    break
                tandas_que_funcionaron.add(numero)
                for post_id, objeto in (res.get('data') or {}).items():
                    if isinstance(objeto, dict):
                        por_post.setdefault(post_id, {}).update(self._metricas_de(objeto))
            if cortado:
                break
        for metrica, numero, dice_invalida, nombra_objeto in fallidas:
            if not nombra_objeto and (dice_invalida or numero in tandas_que_funcionaron):
                self._marcar_rechazada(metrica, config.page_id)
        return por_post

    def listar_publicaciones(self, session_id, limite=25, campos_extra=()):
        """GET /{page_id}/posts normalizado al shape de IG para reusar la grilla. `campos_extra` se acepta
        por compatibilidad con `InstagramService` y hoy no se usa: la normalización de abajo es fija.
        Pide las métricas vigentes (vistas, alcance y clics, menos las que Meta rechazó en las últimas 24 horas)
        en el mismo request. Si Graph lo rechaza, repite el pedido sin métricas para no romper la grilla; solo si
        el rechazo fue por métrica inválida (código 100) pide cada métrica aparte (`_metricas_sueltas`). Sin
        permiso, con un límite de Meta o un error de red son como mucho 2 llamadas. Lo que no llega queda en None.
        `codigo_metricas` es el código con el que Graph rechazó el pedido con métricas (None si no lo rechazó): el
        colector de métricas lo usa para saber si falta `read_insights` (10 o 200). `me_gusta_crudo` y
        `comentarios_crudo` son los totales tal como llegaron (None si falta el summary); la grilla sigue usando
        `like_count` y `comments_count`, que ponen 0 en ese caso."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        vigentes = self._metricas_vigentes(config.page_id)
        campos = self._CAMPOS_POSTS_BASE + (f",insights.metric({','.join(vigentes)}){{name,values}}" if vigentes else '')
        res = self._graph_request('get', f'{config.page_id}/posts', config, timeout=20, params={
            'fields': campos,
            'limit': limite,
        })
        con_metricas = res['success'] and bool(vigentes)
        sueltas, codigo_metricas = False, None
        if not res['success'] and vigentes:
            codigo_metricas = self._codigo_error(res)
            sueltas = codigo_metricas == self._CODIGO_METRICA_INVALIDA
            res = self._graph_request('get', f'{config.page_id}/posts', config, timeout=20, params={
                'fields': self._CAMPOS_POSTS_BASE,
                'limit': limite,
            })
        data = res.pop('data')
        publicaciones = []
        if res['success']:
            posts = [post for post in data.get('data', []) if isinstance(post, dict)]
            if con_metricas:
                metricas_por_post = {post.get('id'): self._metricas_de(post) for post in posts}
            elif sueltas:
                metricas_por_post = self._metricas_sueltas(
                    config, [str(post['id']) for post in posts if post.get('id')], vigentes)
            else:
                metricas_por_post = {}
            for post in posts:
                comments = ((post.get('comments') or {}).get('summary') or {})
                likes = ((post.get('reactions') or {}).get('summary') or {})
                metricas = metricas_por_post.get(post.get('id')) or {}
                fila = {
                    'id':             post.get('id'),
                    'caption':        post.get('message') or '',
                    'media_type':     'IMAGE' if post.get('full_picture') else 'TEXT',
                    'media_url':      post.get('full_picture') or '',
                    'thumbnail_url':  post.get('full_picture') or '',
                    'permalink':      post.get('permalink_url') or '',
                    'timestamp':      post.get('created_time') or '',
                    'comments_count': comments.get('total_count', 0),
                    'like_count':     likes.get('total_count', 0),
                    'shares_count':   (post.get('shares') or {}).get('count', 0),
                    'me_gusta_crudo':    likes.get('total_count') if isinstance(likes.get('total_count'), int) else None,
                    'comentarios_crudo': comments.get('total_count') if isinstance(comments.get('total_count'), int) else None,
                }
                for metrica, clave in self._METRICAS_POST:
                    fila[clave] = metricas.get(metrica)
                publicaciones.append(fila)
        res['publicaciones'] = publicaciones
        res['codigo_metricas'] = codigo_metricas
        return res

    def posts_en_ventana(self, session_id, desde, hasta, limite=25, timeout=10):
        """GET /{page_id}/posts entre dos momentos (`since`/`until`, en segundos Unix) con el tipo de cada adjunto
        (`attachments{type}`: photo, album, video_inline, share…), para reconocer un post sin texto. Devuelve
        {'success', 'publicaciones': [{id, texto, tipo, fecha, enlace}], 'hay_mas'}; timeout corto, nunca lanza."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG, 'publicaciones': [], 'hay_mas': False}
        res = self._graph_request('get', f'{config.page_id}/posts', config, timeout=timeout, params={
            'fields': 'id,message,created_time,permalink_url,attachments{type}', 'limit': limite,
            'since': int(desde), 'until': int(hasta),
        })
        data = res.pop('data') or {}
        res['publicaciones'], res['hay_mas'] = [], False
        if res['success']:
            for post in data.get('data', []):
                if not isinstance(post, dict):
                    continue
                adjuntos = (post.get('attachments') or {}).get('data') or []
                res['publicaciones'].append({
                    'id': post.get('id'), 'texto': post.get('message') or '', 'fecha': post.get('created_time') or '',
                    'tipo': (adjuntos[0].get('type') or '') if adjuntos and isinstance(adjuntos[0], dict) else '',
                    'enlace': post.get('permalink_url') or ''})
            res['hay_mas'] = bool((data.get('paging') or {}).get('next'))
        return res

    _CAMPOS_VIDEO = ('id,title,description,created_time,permalink_url,picture,length,'
                     'comments.summary(true).limit(0),reactions.summary(true).limit(0)')

    def listar_historias(self, session_id, limite=50, limite_miniaturas=20, plazo=None):  # type: ignore[override]
        """GET /{page_id}/stories (Page Stories): `post_id`, `status`, `creation_time`, `media_type` (photo o
        video), `media_id` y `url`. Solo las publicadas y activas. Pide `pages_read_engagement` y
        `pages_show_list`. La miniatura sale de `GET /{media_id}?fields=picture`, si Graph la da (best effort):
        se piden como mucho `limite_miniaturas` y ninguna después de `plazo` (hora de `time.monotonic()`)."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('get', f'{config.page_id}/stories', config, timeout=10, params={
            'fields': 'post_id,status,creation_time,media_type,media_id,url', 'limit': limite,
        })
        data = res.pop('data')
        historias, pedidas = [], 0
        if res['success']:
            for fila in data.get('data', []):
                if str(fila.get('status') or 'PUBLISHED').upper() != 'PUBLISHED':
                    continue
                miniatura = ''
                if fila.get('media_id') and pedidas < limite_miniaturas and (plazo is None or time.monotonic() < plazo):
                    pedidas += 1
                    extra = self._graph_request('get', str(fila['media_id']), config, timeout=8,
                                                params={'fields': 'picture'})
                    miniatura = (extra.get('data') or {}).get('picture') or '' if extra.get('success') else ''
                historias.append({
                    'id': fila.get('post_id') or fila.get('media_id'),
                    'media_type': 'VIDEO' if str(fila.get('media_type') or '').lower() == 'video' else 'IMAGE',
                    'media_url': '', 'thumbnail_url': miniatura, 'permalink': fila.get('url') or '',
                    'timestamp': fila.get('creation_time') or '',
                })
        res['historias'] = historias
        return res

    def _listar_videos_de_pagina(self, session_id, borde, superficie, limite):
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('get', f'{config.page_id}/{borde}', config, timeout=8, params={
            'fields': self._CAMPOS_VIDEO, 'limit': limite,
        })
        data = res.pop('data')
        publicaciones = []
        if res['success']:
            for video in data.get('data', []):
                enlace = video.get('permalink_url') or ''
                if enlace.startswith('/'):
                    enlace = 'https://www.facebook.com' + enlace
                publicaciones.append({
                    'id':                 video.get('id'),
                    'caption':            video.get('description') or video.get('title') or '',
                    'media_type':         'VIDEO',
                    'media_product_type': superficie,
                    'media_url':          '',
                    'thumbnail_url':      video.get('picture') or '',
                    'permalink':          enlace,
                    'timestamp':          video.get('created_time') or '',
                    'duracion':           video.get('length'),
                    'comments_count':     ((video.get('comments') or {}).get('summary') or {}).get('total_count', 0),
                    'like_count':         ((video.get('reactions') or {}).get('summary') or {}).get('total_count', 0),
                })
        res['publicaciones'] = publicaciones
        return res

    def listar_reels(self, session_id, limite=25):
        """GET /{page_id}/video_reels normalizado al shape de las publicaciones (`media_product_type` REELS).
        Pide `pages_read_engagement` y `pages_show_list`; un solo pedido de `limite` reels, sin recorrer páginas."""
        return self._listar_videos_de_pagina(session_id, 'video_reels', 'REELS', limite)

    def listar_videos(self, session_id, limite=25):
        """GET /{page_id}/videos normalizado al shape de las publicaciones (`media_product_type` VIDEO).
        Pide `pages_read_engagement` y `pages_show_list`; un solo pedido de `limite` videos, sin recorrer páginas."""
        return self._listar_videos_de_pagina(session_id, 'videos', 'VIDEO', limite)

    def sigue_a_la_cuenta(self, session_id, user_id):  # type: ignore[override]
        """Las páginas de Facebook no exponen si el usuario las sigue."""
        return {'success': True, 'sigue': None, 'error': None}

    def responder_comentario(self, session_id, comment_id, texto):
        """Respuesta pública en el feed de página: POST /{comment_id}/comments."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('post', f'{comment_id}/comments', config, json={'message': texto})
        res['reply_id'] = res.pop('data').get('id')
        return res

    def ocultar_comentario(self, session_id, comment_id, ocultar=True):
        """Oculta/muestra un comentario del feed: POST /{comment_id} con `is_hidden`."""
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': self._ERROR_CONFIG}
        res = self._graph_request('post', str(comment_id), config, json={'is_hidden': bool(ocultar)})
        res.pop('data')
        return res
