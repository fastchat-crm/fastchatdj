"""Inicio de sesión con Google para conectar un canal de YouTube (OAuth 2.0 de servidor web, con PKCE).

Hosts fijos: `accounts.google.com` (solo el navegador va ahí), `oauth2.googleapis.com` (canje, renovación y
revocación). Permiso pedido: `youtube.force-ssl`, el más estrecho que cubre subir videos y leer y responder
comentarios (`.ai/docs/estudio_youtube_automatizacion.md` §5 y §7). `access_type=offline` y
`prompt=consent` para recibir siempre el token de renovación. Los textos de error son propios: nunca la
respuesta de Google, que puede repetir parámetros.
"""
from urllib.parse import urlencode

from django.conf import settings

from whatsapp.cuentas_oauth import ErrorRed, RECONECTAR, json_de, pedir

URL_AUTORIZACION = 'https://accounts.google.com/o/oauth2/v2/auth'
URL_TOKEN = 'https://oauth2.googleapis.com/token'
URL_REVOCAR = 'https://oauth2.googleapis.com/revoke'
HOSTS = ('oauth2.googleapis.com',)
PERMISOS = ('https://www.googleapis.com/auth/youtube.force-ssl',)
RECHAZO_CANJE = 'Google no aceptó la autorización. Vuelve a pulsar "Conectar".'
RECHAZO_CREDENCIALES = 'Google rechazó las credenciales de la plataforma. Avisa al administrador.'


def usar_pkce():
    """PKCE (S256) en el cliente web de Google: activo salvo `settings.YOUTUBE_OAUTH_PKCE = False`."""
    return bool(getattr(settings, 'YOUTUBE_OAUTH_PKCE', True))


def url_autorizacion(credenciales, url_retorno, state, reto):
    parametros = {
        'client_id': credenciales['client_id'],
        'redirect_uri': url_retorno,
        'response_type': 'code',
        'scope': ' '.join(PERMISOS),
        'access_type': 'offline',
        'include_granted_scopes': 'true',
        'prompt': 'consent',
        'state': state,
    }
    if reto:
        parametros.update({'code_challenge': reto, 'code_challenge_method': 'S256'})
    return URL_AUTORIZACION + '?' + urlencode(parametros)


def _token(datos):
    respuesta = pedir('POST', URL_TOKEN, HOSTS, data=datos)
    cuerpo = json_de(respuesta)
    if respuesta.status_code == 200 and cuerpo.get('access_token'):
        return cuerpo
    error = str(cuerpo.get('error') or '')
    if error == 'invalid_client':
        raise ErrorRed(RECHAZO_CREDENCIALES, estado=respuesta.status_code, motivo=error)
    if error == 'invalid_grant':
        raise ErrorRed(RECHAZO_CANJE, estado=respuesta.status_code, motivo=error, reconectar=True)
    raise ErrorRed(RECHAZO_CANJE, estado=respuesta.status_code, motivo=error[:40] or 'token')


def canjear(credenciales, code, verificador, url_retorno):
    datos = {'code': code, 'client_id': credenciales['client_id'], 'client_secret': credenciales['client_secret'],
             'redirect_uri': url_retorno, 'grant_type': 'authorization_code'}
    if verificador:
        datos['code_verifier'] = verificador
    return _token(datos)


def renovar(credenciales, refresh_token):
    try:
        return _token({
            'client_id': credenciales['client_id'], 'client_secret': credenciales['client_secret'],
            'refresh_token': refresh_token, 'grant_type': 'refresh_token',
        })
    except ErrorRed as error:
        if error.motivo == 'invalid_grant':
            raise ErrorRed(RECONECTAR, estado=error.estado, motivo=error.motivo, reconectar=True) from None
        raise


def revocar(_credenciales, token):
    """True si Google confirmó la revocación (revocar el de renovación invalida también los de acceso)."""
    respuesta = pedir('POST', URL_REVOCAR, HOSTS, data={'token': token},
                      headers={'Content-Type': 'application/x-www-form-urlencoded'})
    return respuesta.status_code == 200
