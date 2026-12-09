"""Sender TikTok Business Messaging API — interfaz paralela a WhatsAppService.

Estado: la API está en beta y requiere aprobación de TikTok. Este servicio
queda pre-construido con la interfaz estándar del dispatcher
(`get_whatsapp_service`); los endpoints siguen la doc v1.3 de
business-api.tiktok.com y pueden requerir ajuste fino cuando la app sea
aprobada y se pruebe contra el sandbox real.

Docs: https://business-api.tiktok.com/portal/docs (Business Messaging v1.3)
"""
from __future__ import annotations

import logging
from typing import Optional

import requests

from whatsapp.models import ConfigTikTok, SesionWhatsApp
from whatsapp.servicio_canal_base import ServicioCanalBase

logger = logging.getLogger(__name__)

TIKTOK_API_VERSION = 'v1.3'
TIKTOK_API_BASE = f'https://business-api.tiktok.com/open_api/{TIKTOK_API_VERSION}'


class TikTokService(ServicioCanalBase):
    """Envía DMs desde una cuenta TikTok Business autorizada por OAuth."""

    def _config(self, session_id: str) -> Optional[ConfigTikTok]:
        try:
            sesion = SesionWhatsApp.objects.select_related('config_tiktok').get(
                session_id=session_id
            )
        except SesionWhatsApp.DoesNotExist:
            return None
        return getattr(sesion, 'config_tiktok', None)

    _LIMITE_CHARS_MENSAJE = 1000

    def send_text_message(self, session_id, to, text, conversacion_id=None, simularEscritura=False):
        config = self._config(session_id)
        if not config:
            return {'success': False, 'error': 'config_tiktok_no_encontrada'}
        if not config.access_token:
            return {'success': False, 'error': 'cuenta_tiktok_sin_token_oauth'}
        recipient_id = to.split('@')[0] if '@' in (to or '') else to
        from whatsapp.servicio_canal_base import partir_texto_por_limite
        partes = partir_texto_por_limite(text, self._LIMITE_CHARS_MENSAJE) or ['']
        resultado = {'success': False, 'error': 'texto_vacio'}
        for parte in partes:
            payload = {
                'business_id': config.business_id,
                'recipient':   {'open_id': recipient_id},
                'message':     {'type': 'text', 'text': parte},
            }
            try:
                r = requests.post(
                    f'{TIKTOK_API_BASE}/business/message/send/',
                    headers={'Access-Token': config.access_token},
                    json=payload,
                    timeout=15,
                )
                data = r.json() if r.headers.get('content-type', '').startswith('application/json') else {}
                ok = r.status_code == 200 and data.get('code') == 0
                if not ok:
                    config.error_mensaje = str(data.get('message') or r.text[:400])
                    config.save()
                resultado = {
                    'success':    ok,
                    'status':     r.status_code,
                    'message_id': (data.get('data') or {}).get('message_id'),
                    'error':      None if ok else (data.get('message') or r.text[:400]),
                }
                if not ok:
                    return resultado
            except Exception as e:
                logger.exception("TikTok send error")
                return {'success': False, 'error': str(e)}
        return resultado

    def send_media_message(self, session_id, to, file_path=None, file_content=None,
                           caption=None, filename=None, media_url=None,
                           media_type='image', conversacion_id=None, **kwargs):
        return {'success': False, 'error': 'Envío de archivos no disponible en TikTok (API en beta).'}

    def send_presence_update(self, session_id, to, presence='composing'):
        return {'success': True, 'skipped': 'tiktok_presence_no_soportado'}

    def close_session(self, session_id):
        return {'success': True, 'skipped': 'tiktok_no_requiere_cierre'}

    def format_phone_number(self, numero):
        return numero


def conectar(request, tokens):
    """Vuelta del inicio de sesión de TikTok (Login Kit): confirma el perfil y guarda la cuenta en el equipo del usuario."""
    from whatsapp.cuentas_oauth import ErrorRed
    from whatsapp.view_cuentas_oauth import guardar_y_volver
    from . import oauth
    from .api_contenido import ClienteTikTok
    concedidos = set(str(tokens.get('scope') or '').replace(',', ' ').split())
    if concedidos and not concedidos.issuperset(oauth.PERMISOS_MINIMOS):
        raise ErrorRed('TikTok no concedió el permiso para ver tu perfil. Vuelve a pulsar "Conectar" y acepta.',
                       motivo='permiso')
    from types import SimpleNamespace
    temporal = SimpleNamespace(access_token=str(tokens.get('access_token') or ''), datos={}, cuenta_id='', sesion_id=None)
    perfil = ClienteTikTok(temporal).perfil()
    identificador = perfil['id'] or str(tokens.get('open_id') or '')
    if not identificador:
        raise ErrorRed('TikTok no devolvió los datos de la cuenta. Vuelve a intentarlo.', motivo='sin_cuenta')
    cuenta = {'id': identificador, 'nombre': perfil['nombre'] or 'Cuenta de TikTok', 'usuario': '',
              'datos': {'imagen': perfil['avatar']}}
    return guardar_y_volver(request, 'tiktok', cuenta, tokens)


def mensajeria_activa():
    """True si el canal de mensajes directos (Business Messaging, en beta) está encendido y tiene sus credenciales.

    Detrás de la bandera `Configuracion.canal_tiktok_activo` y de las credenciales "TikTok API for Business" de
    Conexiones de la plataforma. Mientras sea False no se envía ni se espera ningún mensaje."""
    try:
        from seguridad.conexiones import credenciales_de
        from seguridad.models import Configuracion
        datos = credenciales_de('tiktok')
        return bool(getattr(Configuracion.get_instancia(), 'canal_tiktok_activo', False)
                    and datos.get('business_app_id') and datos.get('business_secret'))
    except Exception:
        return False


def _marca_graph(segundos):
    """Fecha de TikTok (segundos desde 1970) con el formato de Graph ('2026-12-06T15:04:05+0000'), o ''."""
    from datetime import datetime, timezone
    try:
        return datetime.fromtimestamp(int(segundos), tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S+0000')
    except (TypeError, ValueError, OverflowError, OSError):
        return ''


def publicacion(video):
    """Un video de TikTok con el formato de `listar_publicaciones` de Graph (lo que espera `publicaciones_unificadas`)."""
    return {
        'id': video['id'], 'media_type': 'VIDEO', 'media_product_type': 'VIDEO',
        'thumbnail_url': video['portada'], 'permalink': video['enlace'], 'caption': video['titulo'],
        'timestamp': _marca_graph(video['fecha']), 'like_count': video['me_gusta'],
        'comments_count': video['comentarios'], 'shares_count': video['compartidos'], 'view_count': video['vistas'],
    }


class ServicioTikTokOAuth:
    """Lo que las pantallas usan de una cuenta conectada por OAuth: comprobar que el token sigue sirviendo y la lista de
    videos para Publicaciones."""

    def __init__(self, config):
        from .api_contenido import ClienteTikTok
        self.config = config
        self.cliente = ClienteTikTok(config)

    def comprobar(self):
        perfil = self.cliente.perfil()
        if self.config.cuenta_id and perfil['id'] and perfil['id'] != self.config.cuenta_id:
            from whatsapp.cuentas_oauth import ErrorRed
            raise ErrorRed('Esta conexión ya no es de la misma cuenta de TikTok. Vuelve a conectarla.',
                           motivo='otra_cuenta', reconectar=True)
        return {'nombre': perfil['nombre'], 'imagen': perfil['avatar']}

    def listar_publicaciones(self, session_id=None, limite=25, campos_extra=None):
        """Mismo contrato que el de Graph: {'success': True, 'publicaciones': [...]} o {'success': False, 'error'}. Una
        página de `video.list` (hasta 20, el tope de TikTok) con vistas, me gusta, comentarios y compartidos."""
        from whatsapp.cuentas_oauth import ErrorRed
        try:
            lista = self.cliente.videos(cuantos=limite, crudos=True)
        except ErrorRed as error:
            return {'success': False, 'error': error.mensaje}
        return {'success': True, 'publicaciones': [publicacion(v) for v in lista['videos'] if v['id']]}


Servicio = ServicioTikTokOAuth
