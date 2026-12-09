"""Inicio de sesión con LinkedIn para conectar una página de empresa (OAuth 2.0 de tres patas).

Hosts fijos: `www.linkedin.com` (autorización en el navegador, canje, renovación y revocación). Permisos de
Community Management API: `rw_organization_admin` (páginas que administra el usuario), `r_organization_social`
y `w_organization_social` (leer y publicar las publicaciones de la página, Posts, Images y Videos API) y
`r_organization_social_feed` y `w_organization_social_feed` (leer y responder comentarios y leer reacciones y
cifras: `socialActions` y `socialMetadata` los exigen desde junio de 2023, guía de migración de Community Management
API y Comments API en learn.microsoft.com). Los dos últimos solo se piden con el interruptor de Conexiones ›
LinkedIn encendido (`permisos_pedidos`); entonces una página conectada antes debe volver a conectarse para los
comentarios (`faltan_permisos_comentarios`): LinkedIn no amplía un token ya entregado. LinkedIn
no documenta PKCE para apps web: el `state` de un solo uso cubre la vuelta. El token de acceso dura 60 días; el de
renovación (365 días, sin reinicio) solo lo reciben los socios aprobados de Marketing Developer Platform, así que lo
normal es volver a conectar antes de los 60 días (la pantalla de cuentas muestra la fecha). LinkedIn no documenta un
endpoint de revocación: al desconectar se borran los tokens y el usuario puede quitar el acceso en LinkedIn,
Configuración > Privacidad de datos > Servicios permitidos (`URL_SERVICIOS_PERMITIDOS`). Textos de error propios.
"""
from urllib.parse import urlencode

from whatsapp.cuentas_oauth import ErrorRed, RECONECTAR, json_de, pedir

URL_AUTORIZACION = 'https://www.linkedin.com/oauth/v2/authorization'
URL_TOKEN = 'https://www.linkedin.com/oauth/v2/accessToken'
URL_SERVICIOS_PERMITIDOS = 'https://www.linkedin.com/psettings/permitted-services'
HOSTS = ('www.linkedin.com',)
PERMISOS = ('rw_organization_admin', 'r_organization_social', 'w_organization_social')
PERMISOS_COMENTARIOS = ('r_organization_social_feed', 'w_organization_social_feed')
NO_APROBADO = 'La plataforma todavía no tiene aprobado ese permiso en LinkedIn; avisa al administrador.'
RECONECTAR_COMENTARIOS = 'Reconecta para aceptar los permisos nuevos de comentarios.'
RECHAZO_CANJE = 'LinkedIn no aceptó la autorización. Vuelve a pulsar "Conectar".'
RECHAZO_CREDENCIALES = 'LinkedIn rechazó las credenciales de la plataforma. Avisa al administrador.'


def pide_permisos_comentarios():
    """El interruptor de Conexiones › LinkedIn «Pedir a LinkedIn los permisos de comentarios (_feed)» (apagado por
    defecto: si la app de LinkedIn no los tiene, pedirlos rompe toda conexión)."""
    from seguridad.conexiones import permisos_comentarios_linkedin
    return permisos_comentarios_linkedin()


def permisos_pedidos():
    """Los permisos que se piden al conectar: los de siempre y, con el interruptor encendido, los de comentarios."""
    return tuple(PERMISOS) + (PERMISOS_COMENTARIOS if pide_permisos_comentarios() else ())


def faltan_permisos_comentarios(scopes):
    """Permisos de comentarios que no trae el token guardado (`ConfigOAuthRed.scopes`). Vacío con el interruptor
    apagado, si los trae o si no se sabe qué concedió (sin scopes guardados no se inventa la falta)."""
    concedidos = set(str(scopes or '').replace(',', ' ').split())
    if not concedidos or not pide_permisos_comentarios():
        return []
    return [permiso for permiso in PERMISOS_COMENTARIOS if permiso not in concedidos]


def usar_pkce():
    return False


def url_autorizacion(credenciales, url_retorno, state, _reto=''):
    return URL_AUTORIZACION + '?' + urlencode({
        'response_type': 'code',
        'client_id': credenciales['client_id'],
        'redirect_uri': url_retorno,
        'state': state,
        'scope': ' '.join(permisos_pedidos()),
    })


def _token(datos):
    respuesta = pedir('POST', URL_TOKEN, HOSTS, data=datos,
                      headers={'Content-Type': 'application/x-www-form-urlencoded'})
    cuerpo = json_de(respuesta)
    if respuesta.status_code == 200 and cuerpo.get('access_token'):
        return cuerpo
    error = str(cuerpo.get('error') or '')
    if error in ('invalid_client', 'unauthorized_client'):
        raise ErrorRed(RECHAZO_CREDENCIALES, estado=respuesta.status_code, motivo=error)
    if error == 'invalid_grant' or respuesta.status_code == 401:
        raise ErrorRed(RECHAZO_CANJE, estado=respuesta.status_code, motivo=error or 'invalid_grant', reconectar=True)
    raise ErrorRed(RECHAZO_CANJE, estado=respuesta.status_code, motivo=error[:40] or 'token')


def canjear(credenciales, code, _verificador, url_retorno):
    return _token({
        'grant_type': 'authorization_code', 'code': code, 'redirect_uri': url_retorno,
        'client_id': credenciales['client_id'], 'client_secret': credenciales['client_secret'],
    })


def renovar(credenciales, refresh_token):
    try:
        return _token({
            'grant_type': 'refresh_token', 'refresh_token': refresh_token,
            'client_id': credenciales['client_id'], 'client_secret': credenciales['client_secret'],
        })
    except ErrorRed as error:
        if error.reconectar:
            raise ErrorRed(RECONECTAR, estado=error.estado, motivo=error.motivo, reconectar=True) from None
        raise


def revocar(_credenciales, _token):
    """LinkedIn no documenta la revocación: no se llama a nada y se devuelve False (los tokens se borran igual)."""
    return False
