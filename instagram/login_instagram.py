"""Conectar una cuenta profesional de Instagram con Instagram Login (API de Instagram con Instagram Login), sin página de
Facebook. Lote 2 de «Instagram Login directo».

Flujo (vistas `instagram/view_login_inicio.py`, `view_login_callback.py` y `view_login_resultado.py`):
1. `/instagram/oauth/inicio/` arma `https://www.instagram.com/oauth/authorize` con el Instagram App ID de Conexiones de la
   plataforma (`credenciales_de('instagram')`), la URL de retorno fija `<base pública>/instagram/oauth/callback/`, los
   permisos `instagram_business_*` y un `state` de un solo uso ligado a la sesión de Django y al usuario
   (`cuentas_oauth.iniciar`). Por ahora solo para superusuarios (`disponible_para`).
2. La vuelta valida el `state` (`cuentas_oauth.validar_vuelta`), quita el `#_` final del `code`, rechaza un `code` ya
   usado (`cuentas_oauth.marcar_code`), canjea el `code` por el token corto (`POST api.instagram.com/oauth/access_token`),
   este por el de 60 días (`GET graph.instagram.com/access_token`, `ig_exchange_token`) y lee el perfil
   (`GET graph.instagram.com/<versión>/me`). El id de la cuenta es `user_id` (el de la cuenta profesional, igual al
   `entry.id` de los webhooks), no `id`.
3. Guarda con las mismas reglas de la conexión por Facebook (`facebook.login_meta.guardar_cuenta`: session_id
   'instagram-<ig_user_id>', cuenta nueva a nombre de quien conecta, «Conectada en otro equipo» si es ajena). Una cuenta
   que ya estaba conectada por Facebook y la reconecta su mismo equipo pasa a `via='instagram'` sin página.
4. Suscribe la cuenta a los webhooks (`POST graph.instagram.com/<versión>/me/subscribed_apps`). Si falla, la cuenta
   queda guardada con el aviso en `ultimo_error`.

Todas las llamadas van por `cuentas_oauth.pedir` (hosts fijos, https, tiempo máximo, sin redirecciones). Ningún token
ni secreto sale a plantillas, respuestas, registros ni mensajes: los errores son textos propios en español.
"""
import logging
import re
from urllib.parse import urlencode

from meta.urls import GRAPH_API_VERSION
from whatsapp import cuentas_oauth as co

logger = logging.getLogger(__name__)

RED = 'instagram'
RUTA_PERMISO = '/whatsapp/sesiones/instagram/'
URL_TABLERO = '/whatsapp/sesiones/?red=instagram'
URL_RESULTADO = '/instagram/oauth/resultado/'
URL_AUTORIZAR = 'https://www.instagram.com/oauth/authorize'
URL_TOKEN = 'https://api.instagram.com/oauth/access_token'
URL_GRAPH = 'https://graph.instagram.com'
HOSTS_TOKEN = ('api.instagram.com',)
HOSTS_GRAPH = ('graph.instagram.com',)
CAMPOS_PERFIL = 'user_id,username,account_type,profile_picture_url'
CAMPOS_SUSCRIPCION = 'messages,messaging_postbacks,message_reactions,messaging_seen,comments'
CLAVE_RESULTADO = 'login_instagram_resultado'
CANCELADO = ('access_denied', 'user_denied', 'user_cancelled_login', 'user_cancelled_authorize')
ID_VALIDO = re.compile(r'^\d{1,100}$')
LARGO_PERMISOS = 2000

SOLO_SUPERUSUARIO = ('La conexión con Instagram Login todavía está en prueba. Usa «Con página de Facebook» o pide ayuda '
                     'al administrador de la plataforma.')
CANCELADO_TEXTO = 'Cancelaste la conexión con Instagram. No se guardó nada.'
NO_AUTORIZADO = 'Instagram no autorizó la conexión. Vuelve a intentarlo.'
CANJE_RECHAZADO = 'Instagram no aceptó la autorización. Vuelve a pulsar «Conectar con Instagram».'
SIN_TOKEN_LARGO = ('Instagram no entregó el acceso de 60 días. Vuelve a pulsar «Conectar con Instagram» en unos '
                   'minutos.')
SIN_PERFIL = 'No pudimos leer tu cuenta de Instagram. Vuelve a intentarlo en unos minutos.'
NO_PROFESIONAL = ('Esa cuenta de Instagram es personal. Cámbiala a cuenta profesional (empresa o creador) en la app de '
                  'Instagram y vuelve a conectarla.')
SIN_SUSCRIPCION = ('Quedó conectada, pero Instagram no activó los avisos de mensajes y comentarios. Vuelve a conectarla '
                   'en unos minutos o avisa al administrador.')


def disponible_para(usuario):
    """True si el usuario ve y puede usar «Conectar con Instagram»: por ahora solo el superusuario (decisión del dueño:
    oculto para los clientes hasta probarlo de punta a punta) y solo con el Instagram App ID y su secreto cargados."""
    from seguridad.conexiones import red_disponible
    return bool(getattr(usuario, 'is_superuser', False)) and red_disponible(RED)


def url_autorizacion(request):
    """URL de la ventana de Instagram. Guarda en la sesión el `state` (reemplaza un inicio anterior)."""
    from seguridad.conexiones import PERMISOS_INSTAGRAM_LOGIN
    credenciales = co.credenciales(RED)
    retorno = co.url_retorno(RED)
    state, _reto = co.iniciar(request, RED, pkce=False)
    return URL_AUTORIZAR + '?' + urlencode({
        'client_id': credenciales['client_id'], 'redirect_uri': retorno, 'response_type': 'code',
        'scope': ','.join(PERMISOS_INSTAGRAM_LOGIN), 'state': state,
    })


def limpiar_code(code):
    """El `code` tal como llega, sin el `#_` que Instagram agrega al final."""
    code = str(code or '').strip()
    return code[:-2] if code.endswith('#_') else code


def _permisos(valor):
    if isinstance(valor, (list, tuple)):
        valor = ','.join(str(p) for p in valor)
    return ','.join(str(valor or '').replace(',', ' ').split())[:LARGO_PERMISOS]


def canjear(code):
    """{'access_token', 'expires_in', 'permisos'} con el token de 60 días a partir del `code`."""
    credenciales = co.credenciales(RED)
    respuesta = co.pedir('POST', URL_TOKEN, HOSTS_TOKEN, data={
        'client_id': credenciales['client_id'], 'client_secret': credenciales['client_secret'],
        'grant_type': 'authorization_code', 'redirect_uri': co.url_retorno(RED), 'code': code})
    cuerpo = co.json_de(respuesta) if respuesta.status_code == 200 else {}
    if isinstance(cuerpo.get('data'), list) and cuerpo['data'] and isinstance(cuerpo['data'][0], dict):
        cuerpo = cuerpo['data'][0]
    corto = str(cuerpo.get('access_token') or '')
    if not corto:
        raise co.ErrorRed(CANJE_RECHAZADO, estado=respuesta.status_code, motivo='canje')
    largo = co.pedir('GET', f'{URL_GRAPH}/access_token', HOSTS_GRAPH, params={
        'grant_type': 'ig_exchange_token', 'client_secret': credenciales['client_secret'], 'access_token': corto})
    datos = co.json_de(largo) if largo.status_code == 200 else {}
    if not datos.get('access_token'):
        raise co.ErrorRed(SIN_TOKEN_LARGO, estado=largo.status_code, motivo='token_largo')
    return {'access_token': str(datos['access_token']), 'expires_in': datos.get('expires_in'),
            'permisos': _permisos(cuerpo.get('permissions'))}


def perfil(token):
    """{'id', 'usuario'} de la cuenta profesional. El id es `user_id` (el de los webhooks), no `id`."""
    respuesta = co.pedir('GET', f'{URL_GRAPH}/{GRAPH_API_VERSION}/me', HOSTS_GRAPH,
                         params={'fields': CAMPOS_PERFIL, 'access_token': token})
    datos = co.json_de(respuesta) if respuesta.status_code == 200 else {}
    ident = str(datos.get('user_id') or '')
    if not ID_VALIDO.match(ident):
        raise co.ErrorRed(SIN_PERFIL, estado=respuesta.status_code, motivo='perfil')
    if str(datos.get('account_type') or '').upper() == 'PERSONAL':
        raise co.ErrorRed(NO_PROFESIONAL, motivo='personal')
    return {'id': ident, 'usuario': str(datos.get('username') or '')[:120]}


def suscribir(token):
    """Suscribe la cuenta a los webhooks de la app. True si Instagram confirmó."""
    try:
        respuesta = co.pedir('POST', f'{URL_GRAPH}/{GRAPH_API_VERSION}/me/subscribed_apps', HOSTS_GRAPH,
                             params={'subscribed_fields': CAMPOS_SUSCRIPCION}, data={'access_token': token})
    except co.ErrorRed as error:
        logger.info('Suscripción de Instagram no confirmada (%s)', error.motivo or 'error')
        return False
    return respuesta.status_code == 200 and co.json_de(respuesta).get('success') is True


def conectar(request, code):
    """Canjea, lee el perfil, guarda la cuenta y la suscribe. Devuelve la fila del resultado (sin tokens).

    Lanza `ErrorRed` si algo falla antes de guardar. Una cuenta de otro equipo no se toca: vuelve como fila
    'rechazada' con `OTRO_EQUIPO`.
    """
    from core.funciones import log
    from facebook import login_meta as lm
    tokens = canjear(code)
    cuenta = perfil(tokens['access_token'])
    visible = f"@{cuenta['usuario']}" if cuenta['usuario'] else cuenta['id']
    campos = {'ig_user_id': cuenta['id'], 'page_id': '', 'username': cuenta['usuario'], 'via': 'instagram',
              'token_expira_en': co.vencimiento(tokens['expires_in']), 'permisos': tokens['permisos'],
              'ultimo_error': ''}
    try:
        sesion, estado = lm.guardar_cuenta(request, 'instagram', cuenta['id'], visible,
                                           cuenta['usuario'] or cuenta['id'], campos, tokens['access_token'],
                                           con='Instagram', historial=False)
    except co.ErrorRed as error:
        if error.motivo != 'otro_equipo':
            raise
        return {'nombre': visible, 'red': 'Instagram', 'estado': 'rechazada', 'detalle': error.mensaje}
    fila = {'nombre': visible, 'red': 'Instagram', 'estado': estado, 'detalle': ''}
    if not suscribir(tokens['access_token']):
        config = sesion.config_instagram
        config.ultimo_error = SIN_SUSCRIPCION
        config.save()
        log(f'Cuenta de Instagram {visible}: Instagram no activó los avisos (webhooks)', request, 'change',
            obj=sesion.id)
        fila['detalle'], fila['aviso'] = SIN_SUSCRIPCION, True
    return fila
