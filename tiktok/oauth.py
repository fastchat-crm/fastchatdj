"""Inicio de sesión con TikTok (Login Kit v2) para conectar la cuenta de un cliente (OAuth 2.0 de tres patas).

Hosts fijos: `www.tiktok.com` (autorización en el navegador) y `open.tiktokapis.com` (canje, renovación y
revocación). Permisos: `user.info.basic` (perfil), `video.list` (sus videos, Display API) y `video.publish` /
`video.upload` (Content Posting API). TikTok pide la `client_key` (aquí `client_id`) y separa los permisos con comas. El
flujo web usa el `client_secret` y no PKCE; el `state` de un solo uso cubre la vuelta (`USAR_PKCE` queda en False y el
resto del código ya soporta PKCE si el sandbox lo exigiera). El token de acceso dura 24 horas y el de renovación 365 días,
así que se renueva solo (`cuentas_oauth.token_vigente`). Textos de error propios: nunca la respuesta cruda.
Documentación: .ai/docs/tiktok_oauth.md.
"""
from urllib.parse import urlencode

from whatsapp.cuentas_oauth import ErrorRed, RECONECTAR, json_de, pedir

URL_AUTORIZACION = 'https://www.tiktok.com/v2/auth/authorize/'
URL_TOKEN = 'https://open.tiktokapis.com/v2/oauth/token/'
URL_REVOCAR = 'https://open.tiktokapis.com/v2/oauth/revoke/'
HOSTS = ('www.tiktok.com', 'open.tiktokapis.com')
PERMISOS = ('user.info.basic', 'video.list', 'video.publish', 'video.upload')
PERMISOS_MINIMOS = ('user.info.basic',)
USAR_PKCE = False
RECHAZO_CANJE = 'TikTok no aceptó la autorización. Vuelve a pulsar "Conectar".'
RECHAZO_CREDENCIALES = 'TikTok rechazó las credenciales de la plataforma. Avisa al administrador.'
CABECERA = {'Content-Type': 'application/x-www-form-urlencoded'}


def usar_pkce():
    return USAR_PKCE


def url_autorizacion(credenciales, url_retorno, state, reto=''):
    parametros = {
        'client_key': credenciales['client_id'],
        'scope': ','.join(PERMISOS),
        'response_type': 'code',
        'redirect_uri': url_retorno,
        'state': state,
    }
    if reto:
        parametros.update({'code_challenge': reto, 'code_challenge_method': 'S256'})
    return URL_AUTORIZACION + '?' + urlencode(parametros)


def _token(datos):
    respuesta = pedir('POST', URL_TOKEN, HOSTS, data=datos, headers=CABECERA)
    cuerpo = json_de(respuesta)
    if respuesta.status_code == 200 and cuerpo.get('access_token'):
        cuerpo['refresh_token_expires_in'] = cuerpo.get('refresh_expires_in') or cuerpo.get('refresh_token_expires_in') or 0
        return cuerpo
    error = str(cuerpo.get('error') or '')
    if error in ('invalid_client', 'unauthorized_client'):
        raise ErrorRed(RECHAZO_CREDENCIALES, estado=respuesta.status_code, motivo=error)
    if error == 'invalid_grant' or respuesta.status_code == 401:
        raise ErrorRed(RECHAZO_CANJE, estado=respuesta.status_code, motivo=error or 'invalid_grant', reconectar=True)
    raise ErrorRed(RECHAZO_CANJE, estado=respuesta.status_code, motivo=error[:40] or 'token')


def canjear(credenciales, code, verificador, url_retorno):
    datos = {
        'client_key': credenciales['client_id'], 'client_secret': credenciales['client_secret'], 'code': code,
        'grant_type': 'authorization_code', 'redirect_uri': url_retorno,
    }
    if verificador:
        datos['code_verifier'] = verificador
    return _token(datos)


def renovar(credenciales, refresh_token):
    try:
        return _token({
            'client_key': credenciales['client_id'], 'client_secret': credenciales['client_secret'],
            'grant_type': 'refresh_token', 'refresh_token': refresh_token,
        })
    except ErrorRed as error:
        if error.reconectar:
            raise ErrorRed(RECONECTAR, estado=error.estado, motivo=error.motivo, reconectar=True) from None
        raise


def revocar(credenciales, token):
    """Pide a TikTok que invalide el token. True si lo confirmó; los tokens se borran igual al desconectar."""
    respuesta = pedir('POST', URL_REVOCAR, HOSTS, data={
        'client_key': credenciales['client_id'], 'client_secret': credenciales['client_secret'], 'token': token,
    }, headers=CABECERA)
    return respuesta.status_code == 200 and not json_de(respuesta).get('error')
