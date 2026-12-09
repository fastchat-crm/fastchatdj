"""Cliente de la API REST versionada de LinkedIn (Community Management API) para una página de empresa.

Hosts fijos: `api.linkedin.com` para la API; las direcciones de subida que entrega LinkedIn solo se aceptan en
https y bajo `linkedin.com`. Cabeceras: `LinkedIn-Version` (`settings.LINKEDIN_API_VERSION`, AAAAMM) y
`X-Restli-Protocol-Version: 2.0.0`. Qué hace: páginas que administra el usuario (`organizationAcls` +
`organizations`), publicaciones de la página (Posts API), publicar texto, imagen (Images API) o video
(Videos API, en partes) y leer y responder comentarios (`socialActions`). LinkedIn no tiene reels ni
historias y su API pública no permite leer ni enviar mensajes privados de una página: no se ofrecen.
El token llega vigente (`cuentas_oauth.token_vigente`); este módulo no escribe en la base.
"""
import logging
import re
import time
from datetime import datetime, timezone as tz
from types import SimpleNamespace
from urllib.parse import quote, urlencode, urlsplit

from django.conf import settings
from django.utils import timezone

from whatsapp.cuentas_oauth import RECONECTAR, ErrorRed, json_de, pedir

from .oauth import RECONECTAR_COMENTARIOS, faltan_permisos_comentarios, permisos_pedidos

logger = logging.getLogger(__name__)

API = 'https://api.linkedin.com/rest'
HOSTS = ('api.linkedin.com',)
VERSION_POR_DEFECTO = '202611'
URN_ORGANIZACION = re.compile(r'^urn:li:organization:(\d{1,20})$')
URN_PUBLICACION = re.compile(r'^urn:li:(share|ugcPost):\d{1,30}$')
URN_COMENTARIO = re.compile(r'^urn:li:comment:\(urn:li:(activity|share|ugcPost):\d{1,30},\d{1,30}\)$')
LARGO_TEXTO = 3000
TIPOS_IMAGEN = {'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'gif': 'image/gif'}
TIPOS_VIDEO = {'mp4': 'video/mp4'}
MAXIMO_IMAGEN = 8 * 1024 * 1024
MAXIMO_VIDEO = 100 * 1024 * 1024
ESPERAS_VIDEO = (2, 3, 5, 5, 5)
TIEMPO_SUBIDA = (3.05, 120)
RESERVADOS = re.compile(r'([\\|{}@\[\]()<>#*_~])')
MENSAJES = {
    401: RECONECTAR,
    403: 'LinkedIn no permitió la operación: revisa que sigas siendo administrador de la página.',
    404: 'LinkedIn no encontró lo que pediste.',
    429: 'LinkedIn limitó las consultas por ahora. Vuelve a intentarlo en unos minutos.',
}

# Permiso que ejercita cada operación (`_llamar`), para «Fallos recientes por permisos»: Community Management API,
# https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api (Permissions). LinkedIn no
# ata organizationAcls ni organizations a un scope (su tabla lista r_organization_admin y la guía de migración
# rw_organization_admin): esa atribución es probable y la pantalla lo dice. `socialActions` y `socialMetadata` usan los
# `_feed` desde junio de 2023 (comments-api, social-metadata-api y guía de migración de Community Management API).
PERMISO_DE_OPERACION = {
    'organizationAcls': 'rw_organization_admin', 'organizations': 'rw_organization_admin',
    'posts': 'r_organization_social', 'posts.get': 'r_organization_social',
    'socialMetadata': 'r_organization_social_feed', 'comments': 'r_organization_social_feed',
    'videos.get': 'w_organization_social', 'images': 'w_organization_social',
    'images.upload': 'w_organization_social', 'videos': 'w_organization_social',
    'videos.upload': 'w_organization_social',
    'posts.create': 'w_organization_social', 'posts.update': 'w_organization_social',
    'posts.delete': 'w_organization_social', 'comments.create': 'w_organization_social_feed',
}


def version():
    valor = str(getattr(settings, 'LINKEDIN_API_VERSION', VERSION_POR_DEFECTO) or VERSION_POR_DEFECTO)
    return valor if re.match(r'^\d{6}$', valor) else VERSION_POR_DEFECTO


def texto_linkedin(texto):
    """Escapa los caracteres reservados del formato de texto de LinkedIn para que se publique tal cual."""
    return RESERVADOS.sub(r'\\\1', str(texto or ''))


def url_en_texto(url):
    """URL lista para ir en el texto: `_` y `~` (reservados en el formato de LinkedIn) van codificados."""
    return str(url or '').replace('_', '%5F').replace('~', '%7E')


def comentario_final(texto, enlace=None):
    """Texto que se publica: el de la persona, escapado, y al final el enlace de captación si se eligió."""
    final = texto_linkedin(texto)
    if enlace:
        final += '\n\n' + url_en_texto(enlace['url'])
    return final


def _host_subida(url):
    partes = urlsplit(url or '')
    host = partes.hostname or ''
    return partes.scheme == 'https' and (host == 'linkedin.com' or host.endswith('.linkedin.com')) and '@' not in partes.netloc


def _marca_graph(milisegundos):
    try:
        fecha = datetime.fromtimestamp(int(milisegundos) / 1000, tz=tz.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return ''
    return fecha.strftime('%Y-%m-%dT%H:%M:%S+0000')


def fecha_local(milisegundos):
    try:
        fecha = datetime.fromtimestamp(int(milisegundos) / 1000, tz=tz.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return fecha if settings.USE_TZ else timezone.make_naive(fecha, timezone.get_current_timezone())


def _tipo(publicacion):
    contenido = publicacion.get('content') or {}
    medio = str((contenido.get('media') or {}).get('id') or '')
    if medio.startswith('urn:li:video:'):
        return 'VIDEO'
    if medio.startswith('urn:li:image:') or contenido.get('multiImage'):
        return 'IMAGE'
    if contenido.get('article'):
        return 'ARTICLE'
    if medio.startswith('urn:li:document:'):
        return 'DOCUMENT'
    return 'TEXT'


def publicacion(item, metricas=None):
    """Una publicación de la Posts API con el formato de `listar_publicaciones` de Graph."""
    urn = str(item.get('id') or '')
    datos = (metricas or {}).get(urn) or {}
    return {
        'id': urn,
        'media_type': _tipo(item),
        'media_product_type': 'FEED',
        'thumbnail_url': '',
        'media_url': '',
        'permalink': f'https://www.linkedin.com/feed/update/{urn}/' if URN_PUBLICACION.match(urn) else '',
        'caption': str(item.get('commentary') or ''),
        'timestamp': _marca_graph(item.get('publishedAt') or item.get('createdAt')),
        'like_count': datos.get('reacciones'),
        'comments_count': datos.get('comentarios'),
    }


class ServicioLinkedIn:
    """Llamadas de una página. `config` es su `ConfigOAuthRed` (cuenta_id = URN de la organización)."""

    def __init__(self, config):
        self.config = config

    def _cabeceras(self, extra=None):
        return {'Authorization': f'Bearer {self.config.access_token}', 'LinkedIn-Version': version(),
                'X-Restli-Protocol-Version': '2.0.0', 'Accept': 'application/json', **(extra or {})}

    def _fallo(self, respuesta, operacion, registrar_estados=(401, 403)):
        """`registrar_estados`: estados que van a «Fallos recientes por permisos». Las lecturas cuyo 403 se ignora (nombres de las
        páginas, cifras de las publicaciones) solo registran el 401, que sí se propaga."""
        traduccion = None
        if respuesta.status_code in (401, 403) and respuesta.status_code in registrar_estados:
            from seguridad.fallos_permisos import registrar
            traduccion = registrar('linkedin', json_de(respuesta), respuesta.status_code,
                                   PERMISO_DE_OPERACION.get(operacion, ''),
                                   sesion_id=getattr(self.config, 'sesion_id', None),
                                   concedidos=getattr(self.config, 'scopes', ''))
        if respuesta.status_code == 401:
            error = ErrorRed(RECONECTAR, estado=401, motivo='no_autorizado', reconectar=True)
        else:
            logger.info('LinkedIn %s respondió %s', operacion, respuesta.status_code)
            error = ErrorRed(MENSAJES.get(respuesta.status_code, 'LinkedIn no pudo completar la operación. Vuelve a '
                                                                 'intentarlo.'),
                             estado=respuesta.status_code, motivo=str(respuesta.status_code))
        error.traduccion = traduccion
        raise error

    def _llamar(self, metodo, ruta, operacion, esperado=(200,), **opciones):
        cabeceras = self._cabeceras(opciones.pop('cabeceras', None))
        registrar_estados = opciones.pop('registrar_estados', (401, 403))
        respuesta = pedir(metodo, f'{API}/{ruta}', HOSTS, headers=cabeceras, **opciones)
        if respuesta.status_code not in esperado:
            self._fallo(respuesta, operacion, registrar_estados)
        return respuesta

    def paginas(self):
        """[{'id' (URN), 'nombre', 'usuario'}] de las páginas que administra el usuario del token."""
        respuesta = self._llamar('GET', 'organizationAcls?' + urlencode(
            {'q': 'roleAssignee', 'role': 'ADMINISTRATOR', 'state': 'APPROVED', 'count': 50}), 'organizationAcls')
        urns = []
        for elemento in json_de(respuesta).get('elements') or []:
            urn = str((elemento or {}).get('organization') or (elemento or {}).get('organizationalTarget') or '')
            if URN_ORGANIZACION.match(urn) and urn not in urns:
                urns.append(urn)
        if not urns:
            return []
        ids = [URN_ORGANIZACION.match(urn).group(1) for urn in urns]
        nombres = {}
        try:
            detalle = self._llamar('GET', f"organizations?ids=List({','.join(ids)})", 'organizations',
                                   registrar_estados=(401,))
            for clave, valor in (json_de(detalle).get('results') or {}).items():
                if isinstance(valor, dict):
                    nombres[str(clave)] = valor
        except ErrorRed as error:
            if error.reconectar:
                raise
        paginas = []
        for urn, numero in zip(urns, ids):
            datos = nombres.get(numero) or {}
            paginas.append({'id': urn, 'nombre': str(datos.get('localizedName') or f'Página {numero}')[:200],
                            'usuario': str(datos.get('vanityName') or '')[:150]})
        return paginas

    def comprobar(self):
        """Que el usuario del token siga administrando la página conectada."""
        pagina = next((p for p in self.paginas() if p['id'] == self.config.cuenta_id), None)
        if pagina is None:
            raise ErrorRed('Tu usuario de LinkedIn ya no administra esta página. Vuelve a conectarla.',
                           motivo='sin_pagina', reconectar=True)
        return pagina

    def faltan_permisos_comentarios(self):
        """Permisos `_feed` que no trae el token de la página (conectada antes de pedirlos): sin ellos LinkedIn niega
        comentarios, reacciones y cifras, y no se llama para no sumar fallos."""
        return faltan_permisos_comentarios(getattr(self.config, 'scopes', ''))

    def _sin_permisos_comentarios(self):
        if self.faltan_permisos_comentarios():
            raise ErrorRed(RECONECTAR_COMENTARIOS, estado=403, motivo='permisos_comentarios')

    def _metricas(self, urns):
        """{urn: {'reacciones', 'comentarios'}} con una consulta agrupada; vacío si LinkedIn no la entrega o si el
        token no trae los permisos de comentarios (las cifras quedan sin dato hasta reconectar)."""
        validos = [urn for urn in urns if URN_PUBLICACION.match(urn)]
        if not validos or self.faltan_permisos_comentarios():
            return {}
        lista = ','.join(quote(urn, safe='') for urn in validos)
        try:
            respuesta = self._llamar('GET', f'socialMetadata?ids=List({lista})', 'socialMetadata',
                                     registrar_estados=(401,))
        except ErrorRed as error:
            if error.reconectar:
                raise
            return {}
        metricas = {}
        for urn, datos in (json_de(respuesta).get('results') or {}).items():
            if not isinstance(datos, dict):
                continue
            resumen = datos.get('commentSummary') or {}
            reacciones = datos.get('reactionSummaries') or {}
            total = sum(int((v or {}).get('count') or 0) for v in reacciones.values()) if isinstance(reacciones, dict) else None
            metricas[str(urn)] = {'comentarios': resumen.get('count') if isinstance(resumen.get('count'), int) else None,
                                  'reacciones': total}
        return metricas

    def listar_publicaciones(self, session_id=None, limite=25, campos_extra=None):
        """Mismo contrato que el de Graph: {'success': True, 'publicaciones': [...]} o {'success': False, 'error'}."""
        try:
            respuesta = self._llamar('GET', 'posts?' + urlencode({
                'author': self.config.cuenta_id, 'q': 'author', 'count': max(1, min(int(limite), 50)),
                'sortBy': 'LAST_MODIFIED'}), 'posts', cabeceras={'X-RestLi-Method': 'FINDER'})
            elementos = [e for e in json_de(respuesta).get('elements') or [] if isinstance(e, dict)
                         and str(e.get('lifecycleState') or 'PUBLISHED') == 'PUBLISHED']
            metricas = self._metricas([str(e.get('id') or '') for e in elementos])
            return {'success': True, 'publicaciones': [publicacion(e, metricas) for e in elementos]}
        except ErrorRed as error:
            return {'success': False, 'error': error.mensaje, 'reconectar': error.reconectar, 'motivo': error.motivo}

    def _subir_imagen(self, archivo):
        respuesta = self._llamar('POST', 'images?action=initializeUpload', 'images', json={
            'initializeUploadRequest': {'owner': self.config.cuenta_id}})
        valor = json_de(respuesta).get('value') or {}
        destino, urn = str(valor.get('uploadUrl') or ''), str(valor.get('image') or '')
        if not _host_subida(destino) or not urn.startswith('urn:li:image:'):
            raise ErrorRed('LinkedIn no entregó una dirección de subida válida.', motivo='destino')
        archivo.seek(0)
        subida = pedir('PUT', destino, (urlsplit(destino).hostname,), tiempo=TIEMPO_SUBIDA, data=archivo.read(),
                       headers={'Authorization': f'Bearer {self.config.access_token}'})
        if subida.status_code not in (200, 201):
            self._fallo(subida, 'images.upload')
        return urn

    def _subir_video(self, archivo):
        total = int(archivo.size or 0)
        respuesta = self._llamar('POST', 'videos?action=initializeUpload', 'videos', json={
            'initializeUploadRequest': {'owner': self.config.cuenta_id, 'fileSizeBytes': total,
                                        'uploadCaptions': False, 'uploadThumbnail': False}})
        valor = json_de(respuesta).get('value') or {}
        urn = str(valor.get('video') or '')
        instrucciones = [i for i in valor.get('uploadInstructions') or [] if isinstance(i, dict)]
        if not urn.startswith('urn:li:video:') or not instrucciones:
            raise ErrorRed('LinkedIn no entregó las instrucciones de subida del video.', motivo='instrucciones')
        etiquetas = []
        for parte in instrucciones:
            destino = str(parte.get('uploadUrl') or '')
            primero, ultimo = int(parte.get('firstByte') or 0), int(parte.get('lastByte') or 0)
            if not _host_subida(destino) or primero < 0 or ultimo < primero or ultimo >= total:
                raise ErrorRed('LinkedIn no entregó una dirección de subida válida.', motivo='destino')
            archivo.seek(primero)
            subida = pedir('PUT', destino, (urlsplit(destino).hostname,), tiempo=TIEMPO_SUBIDA,
                           data=archivo.read(ultimo - primero + 1),
                           headers={'Authorization': f'Bearer {self.config.access_token}',
                                    'Content-Type': 'application/octet-stream'})
            if subida.status_code not in (200, 201):
                self._fallo(subida, 'videos.upload')
            etiquetas.append(str(subida.headers.get('ETag') or ''))
        self._llamar('POST', 'videos?action=finalizeUpload', 'videos', json={'finalizeUploadRequest': {
            'video': urn, 'uploadToken': str(valor.get('uploadToken') or ''), 'uploadedPartIds': etiquetas}})
        for espera in ESPERAS_VIDEO:
            estado = json_de(self._llamar('GET', f"videos/{quote(urn, safe='')}", 'videos.get')).get('status')
            if estado == 'AVAILABLE':
                break
            if estado == 'PROCESSING_FAILED':
                raise ErrorRed('LinkedIn no pudo procesar el video. Revisa que sea MP4 de 3 segundos a 30 minutos.',
                               motivo='video')
            time.sleep(espera)
        return urn

    def publicar(self, texto, archivo=None, tipo='', enlace=None):
        """Publica como la página: texto solo, o con una imagen o un video, y al final el enlace de captación si se
        eligió. Devuelve el URN creado."""
        cuerpo = {
            'author': self.config.cuenta_id, 'commentary': comentario_final(texto, enlace), 'visibility': 'PUBLIC',
            'distribution': {'feedDistribution': 'MAIN_FEED', 'targetEntities': [],
                             'thirdPartyDistributionChannels': []},
            'lifecycleState': 'PUBLISHED', 'isReshareDisabledByAuthor': False,
        }
        if archivo is not None and tipo == 'imagen':
            cuerpo['content'] = {'media': {'id': self._subir_imagen(archivo)}}
        elif archivo is not None and tipo == 'video':
            cuerpo['content'] = {'media': {'id': self._subir_video(archivo)}}
        respuesta = self._llamar('POST', 'posts', 'posts.create', esperado=(201,), json=cuerpo)
        return str(respuesta.headers.get('x-restli-id') or '')

    def texto_actual(self, publicacion_urn):
        """`commentary` actual de una publicación de la página (Posts API, GET), tal como lo guarda LinkedIn."""
        if not URN_PUBLICACION.match(str(publicacion_urn or '')):
            raise ErrorRed('La publicación elegida no es válida.', motivo='publicacion')
        respuesta = self._llamar('GET', f"posts/{quote(publicacion_urn, safe='')}", 'posts.get')
        return str(json_de(respuesta).get('commentary') or '')

    def editar_publicacion(self, publicacion_urn, texto):
        """Cambia el texto de una publicación de la página (Posts API, PARTIAL_UPDATE de `commentary`)."""
        if not URN_PUBLICACION.match(str(publicacion_urn or '')):
            raise ErrorRed('La publicación elegida no es válida.', motivo='publicacion')
        self._llamar('POST', f"posts/{quote(publicacion_urn, safe='')}", 'posts.update', esperado=(200, 204),
                     cabeceras={'X-RestLi-Method': 'PARTIAL_UPDATE'},
                     json={'patch': {'$set': {'commentary': texto_linkedin(texto)}}})
        return True

    def eliminar_publicacion(self, publicacion_urn):
        """Borra una publicación de la página (Posts API, DELETE). LinkedIn responde 204."""
        if not URN_PUBLICACION.match(str(publicacion_urn or '')):
            raise ErrorRed('La publicación elegida no es válida.', motivo='publicacion')
        self._llamar('DELETE', f"posts/{quote(publicacion_urn, safe='')}", 'posts.delete', esperado=(200, 204),
                     cabeceras={'X-RestLi-Method': 'DELETE'})
        return True

    def comentarios(self, publicacion_urn=None, pagina=None, limite=20):
        """Comentarios de una publicación de la página, del más reciente al más antiguo."""
        if not URN_PUBLICACION.match(str(publicacion_urn or '')):
            raise ErrorRed('Elige una publicación de la página para ver sus comentarios.', motivo='publicacion')
        self._sin_permisos_comentarios()
        inicio = int(pagina) if str(pagina or '').isdigit() else 0
        respuesta = self._llamar('GET', f"socialActions/{quote(publicacion_urn, safe='')}/comments?" + urlencode(
            {'start': inicio, 'count': max(1, min(int(limite), 50))}), 'comments')
        cuerpo = json_de(respuesta)
        hilos = []
        for elemento in cuerpo.get('elements') or []:
            if not isinstance(elemento, dict):
                continue
            autor = str(elemento.get('actor') or '')
            propio = autor == self.config.cuenta_id
            hilos.append({
                'id': str(elemento.get('$URN') or elemento.get('commentUrn') or ''),
                'video_id': '',
                'autor': self.config.cuenta_nombre if propio else 'Miembro de LinkedIn',
                'propio': propio,
                'texto': str((elemento.get('message') or {}).get('text') or ''),
                'fecha': fecha_local((elemento.get('created') or {}).get('time')),
                'me_gusta': 0, 'respuestas': int((elemento.get('commentsSummary') or {}).get('aggregatedTotalComments') or 0),
                'puede_responder': not propio,
            })
        total = int(((cuerpo.get('paging') or {}).get('total')) or 0)
        siguiente = str(inicio + len(hilos)) if total > inicio + len(hilos) else ''
        return {'hilos': hilos, 'siguiente': siguiente}

    def responder(self, comentario_urn, texto, publicacion_urn=''):
        """Respuesta pública de la página a un comentario de una de sus publicaciones."""
        if not URN_PUBLICACION.match(str(publicacion_urn or '')) or not URN_COMENTARIO.match(str(comentario_urn or '')):
            raise ErrorRed('El comentario elegido no es válido.', motivo='comentario')
        self._sin_permisos_comentarios()
        self._llamar('POST', f"socialActions/{quote(publicacion_urn, safe='')}/comments", 'comments.create',
                     esperado=(200, 201), json={'actor': self.config.cuenta_id, 'object': publicacion_urn,
                                                'parentComment': comentario_urn,
                                                'message': {'text': texto}})
        return True


Servicio = ServicioLinkedIn
CLAVE_PENDIENTE = 'linkedin_paginas_pendientes'
TTL_PENDIENTE_SEG = 600
FALTA_PERMISO = ('No concediste todos los permisos que necesita MensajerIA para tu página. Vuelve a pulsar '
                 '"Conectar" y acepta los permisos.')


def conectar(request, tokens):
    """Vuelta del inicio de sesión de LinkedIn: con una página la conecta; con varias pide elegir una.

    Con varias, los tokens esperan cifrados en Redis (`estado_compartido`, 10 minutos) bajo una clave aleatoria
    que solo conoce la sesión de este usuario; nunca van a la sesión de Django ni al navegador.
    """
    import secrets
    from django.http import HttpResponseRedirect
    from core.crypto import encrypt_text
    from whatsapp import estado_compartido
    from whatsapp.view_cuentas_oauth import guardar_y_volver
    concedidos = set(str(tokens.get('scope') or '').replace(',', ' ').split())
    pedidos = permisos_pedidos()
    if concedidos and not concedidos.issuperset(pedidos):
        from seguridad.fallos_permisos import registrar_no_concedido
        registrar_no_concedido('linkedin', [p for p in pedidos if p not in concedidos],
                               getattr(getattr(request, 'user', None), 'pk', None))
        raise ErrorRed(FALTA_PERMISO, motivo='permiso')
    temporal = SimpleNamespace(access_token=str(tokens.get('access_token') or ''), cuenta_id='', cuenta_nombre='')
    paginas = ServicioLinkedIn(temporal).paginas()
    if not paginas:
        raise ErrorRed('Tu usuario de LinkedIn no administra ninguna página de empresa. Pide al superadministrador '
                       'de la página que te dé el rol de administrador.', motivo='sin_paginas')
    if len(paginas) == 1:
        return guardar_y_volver(request, 'linkedin', {**paginas[0], 'datos': {}}, tokens)
    llave = secrets.token_urlsafe(24)
    seguros = {clave: str(tokens.get(clave) or '') for clave in ('access_token', 'refresh_token', 'expires_in',
                                                                  'refresh_token_expires_in', 'scope')}
    estado_compartido.set(f'linkedin_pendiente:{llave}', {
        'usuario': request.user.pk, 'paginas': paginas,
        'tokens': {clave: encrypt_text(valor) if clave.endswith('token') else valor for clave, valor in seguros.items()},
    }, TTL_PENDIENTE_SEG)
    request.session[CLAVE_PENDIENTE] = llave
    return HttpResponseRedirect('/linkedin/oauth/pagina/')


def pendiente(request, consumir=False):
    """Datos de la elección de página en curso de este usuario (tokens descifrados), o None."""
    from core.crypto import decrypt_text
    from whatsapp import estado_compartido
    llave = request.session.get(CLAVE_PENDIENTE)
    if not isinstance(llave, str) or not llave:
        return None
    guardado = estado_compartido.get(f'linkedin_pendiente:{llave}')
    if consumir:
        request.session.pop(CLAVE_PENDIENTE, None)
        estado_compartido.delete(f'linkedin_pendiente:{llave}')
    if not isinstance(guardado, dict) or guardado.get('usuario') != request.user.pk:
        return None
    tokens = {clave: decrypt_text(valor) if clave.endswith('token') else valor
              for clave, valor in (guardado.get('tokens') or {}).items()}
    return {'paginas': guardado.get('paginas') or [], 'tokens': tokens}
