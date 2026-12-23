"""Instagram con inicio de sesión unificado (23-dic-2026): Facebook Login for Business con la configuración «Instagram
Login Compatible» (`config_id` de Conexiones de la plataforma › Instagram) y el App ID y el App Secret de Meta ›
Credenciales. Conecta cuentas profesionales de Instagram sin página de Facebook; todo va a graph.facebook.com con el
`ig_user_id` (`meta/instagram.py`, `ConfigInstagram.via='unificado'`).

Flujo (vistas `instagram/view_unificado_*.py`):
1. `/instagram/unificado/oauth/inicio/` arma `https://www.facebook.com/<versión>/dialog/oauth` con `client_id`,
   `config_id`, `redirect_uri` (siempre `<base pública>/instagram/unificado/oauth/callback/`, nunca la «URL de inicio de
   sesión» de Meta ni el Host), `response_type=code`, `display=popup`, `prompt=login` y un `state` de un solo uso ligado
   a la sesión de Django y al usuario (`cuentas_oauth.iniciar`, clave `oauth_red_instagram_unificado`).
2. La vuelta valida el `state`, rechaza un `code` ya usado (`cuentas_oauth.marcar_code`, solo su huella), canjea el
   `code` en el servidor (`GET /oauth/access_token` con el App ID, el App Secret y la misma `redirect_uri`), lee el
   negocio del cliente (`GET /me?fields=client_business_id`) y las cuentas asignadas
   (`GET /me/assigned_instagram_accounts?fields=id,username`, paginado con `facebook.login_meta._listar`). Con una sola
   cuenta la conecta; con varias, las deja esperando 10 minutos en `estado_compartido` con el token cifrado
   (`guardar_pendiente`) y la persona elige en `/instagram/unificado/oauth/elegir/`.
3. Cada cuenta elegida: si es de otro equipo no se toca; si no, se suscribe a los avisos
   (`POST /{ig_user_id}/subscribed_apps` con `CAMPOS_WEBHOOK_INSTAGRAM`) y se guarda con las reglas de «Conectar con
   Facebook» (`facebook.login_meta.guardar_cuenta`: session_id `instagram-<ig_user_id>`, token cifrado, `via='unificado'`,
   `client_business_id`). Solo queda «conectado» (lista) si la suscripción se confirmó; si no, queda «pendiente» con el
   aviso en `ultimo_error` y el resultado ofrece «Reintentar». Con la primera cuenta lista, la pestaña de Conexiones
   queda «Lista» sola (`confirmar_pestana`).
4. Al eliminar la cuenta (`instagram/view_cuentas.py`, acción `delete`) se pide `DELETE /{ig_user_id}/subscribed_apps`
   (`desuscribir`).

Errores: textos propios en español (`explicar_error` clasifica el código de Meta sin mostrar su mensaje). Todas las
llamadas van por `cuentas_oauth.pedir` (host fijo graph.facebook.com, https, tiempo máximo, sin redirecciones). Ningún
token ni secreto sale a plantillas, respuestas, registros ni mensajes.
"""
import logging
import re
import secrets
from urllib.parse import urlencode

from django.db import transaction

from whatsapp import cuentas_oauth as co
from whatsapp import estado_compartido

logger = logging.getLogger(__name__)

RED = 'instagram_unificado'
VIA = 'unificado'
RUTA_PERMISO = '/whatsapp/sesiones/instagram/'
URL_TABLERO = '/whatsapp/sesiones/?red=instagram'
URL_INICIO = '/instagram/unificado/oauth/inicio/'
URL_ELEGIR = '/instagram/unificado/oauth/elegir/'
URL_RESULTADO = '/instagram/unificado/oauth/resultado/'
HOSTS_GRAPH = ('graph.facebook.com',)
CLAVE_PENDIENTE = 'instagram_unificado_pendiente'
CLAVE_RESULTADO = 'instagram_unificado_resultado'
VIGENCIA_SEG = 600
LARGO_CODE = 2048
CANCELADO = ('access_denied', 'user_denied', 'user_cancelled_login', 'user_cancelled_authorize')
ID_VALIDO = re.compile(r'^\d{1,100}$')
CODIGO_PERMISO = 10
CODIGO_MENSAJES = 200
PALABRAS_NO_PROFESIONAL = ('professional', 'business account', 'creator account', 'not a business')

SIN_CONFIGURAR = ('La plataforma todavía no tiene configurada la conexión con Instagram. Avisa al administrador de la '
                  'plataforma.')
SIN_BASE = 'El sitio no tiene una dirección pública https configurada. Avisa al administrador de la plataforma.'
EN_PRUEBA = ('La conexión directa con Instagram todavía está en prueba. Usa «Con página de Facebook» o pide ayuda al '
             'administrador de la plataforma.')
CANCELADO_TEXTO = 'Cancelaste la conexión con Instagram. No se guardó nada.'
NO_AUTORIZADO = 'Meta no autorizó la conexión con Instagram. Vuelve a intentarlo. No se guardó nada.'
VENCIDO = 'El enlace de conexión venció o no es válido. Vuelve a pulsar «Conectar con Instagram». No se guardó nada.'
CODE_USADO = 'Ese enlace de conexión ya se usó. Vuelve a pulsar «Conectar con Instagram».'
CANJE_RECHAZADO = 'Meta no aceptó la autorización. Vuelve a pulsar «Conectar con Instagram».'
SIN_LECTURA = 'No pudimos leer tus cuentas de Instagram en Meta. Vuelve a intentarlo en unos minutos.'
SIN_CUENTAS = ('Meta no nos mostró ninguna cuenta de Instagram. Vuelve a pulsar «Conectar con Instagram» y elige la '
               'cuenta en la ventana de Meta. Si no aparece, revisa que sea una cuenta profesional (de empresa o de '
               'creador) y que tu usuario la administre.')
NO_PROFESIONAL = ('Esa cuenta de Instagram no es profesional. Cámbiala a cuenta de empresa o de creador en la app de '
                  'Instagram y vuelve a conectarla.')
FALTA_PERMISO = ('Falta un permiso que MensajerIA necesita. Vuelve a pulsar «Conectar con Instagram» y acepta todos los '
                 'permisos en la ventana de Meta.')
MENSAJES_DESACTIVADOS = ('Instagram no deja leer los mensajes de esta cuenta. En la app de Instagram abre Configuración › '
                         'Mensajes y respuestas a historias › Herramientas conectadas, activa «Permitir acceso a los '
                         'mensajes» y pulsa «Reintentar».')
TOKEN_INVALIDO = ('El acceso de esta cuenta venció o se revocó en Meta. Pulsa «Reconectar» para volver a autorizarla: '
                  'sus conversaciones se conservan.')
SIN_SUSCRIPCION = ('Quedó guardada, pero Meta no activó los avisos de mensajes y comentarios, así que todavía no está '
                   'lista. Pulsa «Reintentar» en unos minutos.')
NADA_ELEGIDO = 'Marca al menos una cuenta para conectar.'

TEXTO_RESULTADO = {'conectada': 'Conectada', 'actualizada': 'Acceso renovado', 'rechazada': 'No se conectó'}


def credenciales():
    """(app_id, app_secret, config_id): el App ID y el App Secret de Meta › Credenciales y el Config ID de la pestaña
    Instagram. Lanza `ErrorRed(SIN_CONFIGURAR)` si falta algo. Solo para el servidor."""
    from seguridad.conexiones import credenciales_de
    meta = credenciales_de('meta')
    config_id = str(credenciales_de('instagram').get('config_id') or '').strip()
    if not (meta.get('app_id') and meta.get('app_secret') and config_id):
        raise co.ErrorRed(SIN_CONFIGURAR, motivo='sin_config')
    return str(meta['app_id']), str(meta['app_secret']), config_id


def hay_cuenta_lista():
    """True si hay al menos una cuenta activa y lista conectada con el inicio unificado."""
    from whatsapp.models import ConfigInstagram
    return ConfigInstagram.objects.filter(via=VIA, status=True, sesion__status=True,
                                          sesion__estado='conectado').exists()


def disponible_para(usuario):
    """True si `usuario` ve y puede usar «Conectar con Instagram» del inicio unificado: con la configuración completa,
    el superusuario siempre (para probarlo con una cuenta con rol en la app) y los demás cuando ya hay una cuenta lista
    conectada así (la pestaña de Conexiones quedó «Lista»). No llama a la red ni lanza."""
    if not getattr(usuario, 'is_authenticated', False):
        return False
    try:
        credenciales()
        return bool(getattr(usuario, 'is_superuser', False)) or hay_cuenta_lista()
    except co.ErrorRed:
        return False
    except Exception as ex:
        logger.warning('Inicio unificado de Instagram: no se pudo leer si está disponible (%s)', type(ex).__name__)
        return False


def url_retorno():
    from seguridad.conexiones import RUTA_RETORNO_UNIFICADO, base_publica
    base = base_publica()
    if not base:
        raise co.ErrorRed(SIN_BASE, motivo='sin_base')
    return base + RUTA_RETORNO_UNIFICADO


def url_autorizacion(request):
    """URL del diálogo de Meta. Guarda en la sesión el `state` (reemplaza un inicio anterior)."""
    from meta.urls import build_fb_url
    app_id, _secreto, config_id = credenciales()
    retorno = url_retorno()
    state, _reto = co.iniciar(request, RED, pkce=False)
    return build_fb_url('/dialog/oauth') + '?' + urlencode({
        'client_id': app_id, 'config_id': config_id, 'redirect_uri': retorno, 'response_type': 'code',
        'display': 'popup', 'prompt': 'login', 'state': state,
    })


def cancelar_inicio(request):
    """Consume el `state` guardado: tras cancelar en Meta, ese inicio ya no sirve."""
    request.session.pop(f'oauth_red_{RED}', None)
    request.session.modified = True


def _graph(metodo, ruta, **opciones):
    from meta.urls import build_graph_url
    return co.pedir(metodo, build_graph_url(ruta), HOSTS_GRAPH, **opciones)


def canjear(code):
    """{'access_token', 'expires_in'} a partir del `code`, canjeado en el servidor con la misma `redirect_uri`."""
    app_id, secreto, _config_id = credenciales()
    respuesta = _graph('GET', '/oauth/access_token', params={
        'client_id': app_id, 'client_secret': secreto, 'redirect_uri': url_retorno(), 'code': code})
    datos = co.json_de(respuesta) if respuesta.status_code == 200 else {}
    token = str(datos.get('access_token') or '')
    if not token:
        raise co.ErrorRed(CANJE_RECHAZADO, estado=respuesta.status_code, motivo='canje')
    return {'access_token': token, 'expires_in': datos.get('expires_in')}


def negocio_de(token):
    """`client_business_id` del cliente (`GET /me?fields=client_business_id`), o '' si Meta no lo da: no frena la
    conexión."""
    try:
        respuesta = _graph('GET', '/me', params={'fields': 'client_business_id', 'access_token': token})
    except co.ErrorRed as error:
        logger.info('Inicio unificado: no se pudo leer el negocio del cliente (%s)', error.motivo or 'error')
        return ''
    valor = str(co.json_de(respuesta).get('client_business_id') or '') if respuesta.status_code == 200 else ''
    return valor if ID_VALIDO.match(valor) else ''


def cuentas_de(token):
    """[{'id', 'usuario'}] de las cuentas de Instagram asignadas (`GET /me/assigned_instagram_accounts`, todas las
    páginas de resultados). Lanza `ErrorRed(SIN_CUENTAS)` si no hay ninguna."""
    from facebook import login_meta as lm
    try:
        filas = lm._listar('/me/assigned_instagram_accounts', token, 'id,username')
    except co.ErrorRed as error:
        raise co.ErrorRed(SIN_LECTURA, estado=error.estado, motivo=error.motivo or 'listar') from None
    cuentas, vistas = [], set()
    for fila in filas:
        ident = str(fila.get('id') or '')
        if ID_VALIDO.match(ident) and ident not in vistas:
            vistas.add(ident)
            cuentas.append({'id': ident, 'usuario': str(fila.get('username') or '')[:120]})
    if not cuentas:
        raise co.ErrorRed(SIN_CUENTAS, motivo='sin_cuentas')
    return cuentas


def explicar_error(error):
    """(texto para el cliente, pide reconectar) a partir del error de Graph. Usa el código y, para distinguir dos
    casos del mismo código, palabras del mensaje de Meta, que nunca se muestra."""
    from meta.errores_token import datos_error, pide_reconexion
    if pide_reconexion(error):
        return TOKEN_INVALIDO, True
    codigo, _subcodigo = datos_error(error)
    detalle = error.get('error') if isinstance(error, dict) and isinstance(error.get('error'), dict) else error
    mensaje = str(detalle.get('message') or '').lower() if isinstance(detalle, dict) else ''
    if codigo == CODIGO_PERMISO:
        return (NO_PROFESIONAL if any(p in mensaje for p in PALABRAS_NO_PROFESIONAL) else FALTA_PERMISO), False
    if codigo == CODIGO_MENSAJES:
        return (FALTA_PERMISO if 'permission' in mensaje else MENSAJES_DESACTIVADOS), False
    return SIN_SUSCRIPCION, False


def suscribir(ig_user_id, token):
    """Suscribe la cuenta a los avisos de la app (`POST /{ig_user_id}/subscribed_apps`). '' si Meta confirmó; si no, el
    texto para el cliente."""
    from meta.errores_token import datos_error
    from seguridad.conexiones import CAMPOS_WEBHOOK_INSTAGRAM
    try:
        respuesta = _graph('POST', f'/{ig_user_id}/subscribed_apps',
                           params={'subscribed_fields': ','.join(CAMPOS_WEBHOOK_INSTAGRAM)}, data={'access_token': token})
    except co.ErrorRed as error:
        logger.info('Inicio unificado: Meta no respondió al suscribir la cuenta %s (%s)', ig_user_id,
                    error.motivo or 'error')
        return SIN_SUSCRIPCION
    datos = co.json_de(respuesta)
    if respuesta.status_code == 200 and datos.get('success') is True:
        return ''
    codigo, subcodigo = datos_error(datos)
    logger.info('Inicio unificado: Meta no suscribió la cuenta %s (HTTP %s, código %s/%s)', ig_user_id,
                respuesta.status_code, codigo, subcodigo)
    return explicar_error(datos)[0]


def desuscribir(config):
    """Quita la suscripción de la cuenta a los avisos (`DELETE /{ig_user_id}/subscribed_apps`) al eliminarla. Solo
    cuentas del inicio unificado. True si Meta confirmó; nunca lanza ni frena la baja."""
    from meta.instagram import es_unificado
    token = str(getattr(config, 'access_token', '') or '').strip()
    ident = str(getattr(config, 'ig_user_id', '') or '')
    if not (es_unificado(config) and token and ID_VALIDO.match(ident)):
        return False
    try:
        respuesta = _graph('DELETE', f'/{ident}/subscribed_apps', params={'access_token': token})
    except co.ErrorRed as error:
        logger.info('Inicio unificado: Meta no respondió al quitar la suscripción de %s (%s)', ident,
                    error.motivo or 'error')
        return False
    confirmada = respuesta.status_code == 200 and co.json_de(respuesta).get('success') is True
    if not confirmada:
        logger.info('Inicio unificado: Meta no quitó la suscripción de %s (HTTP %s)', ident, respuesta.status_code)
    return confirmada


def recibir(request, state, code):
    """Vuelta de Meta: valida el `state` y el `code`, canjea y lee las cuentas. Con una sola cuenta la conecta y deja el
    resultado en la sesión; con varias, las deja esperando la elección. Devuelve la ruta a la que ir. Lanza `ErrorRed`
    con el texto para el cliente; antes de elegir no guarda nada en la base."""
    code = str(code or '').strip()
    try:
        co.validar_vuelta(request, RED, str(state or ''))
    except co.ErrorRed as error:
        raise co.ErrorRed(VENCIDO, motivo=error.motivo) from None
    if not code or len(code) > LARGO_CODE:
        raise co.ErrorRed(VENCIDO, motivo='code')
    if not co.marcar_code(RED, code):
        raise co.ErrorRed(CODE_USADO, motivo='code_usado')
    acceso = canjear(code)
    negocio = negocio_de(acceso['access_token'])
    cuentas = cuentas_de(acceso['access_token'])
    if len(cuentas) == 1:
        filas = conectar(request, acceso, negocio, cuentas)
        request.session[CLAVE_RESULTADO] = {'filas': filas}
        return URL_RESULTADO
    guardar_pendiente(request, acceso, negocio, cuentas)
    return URL_ELEGIR


def guardar_pendiente(request, acceso, negocio, cuentas):
    """Deja las cuentas esperando la elección (token cifrado, `VIGENCIA_SEG`) bajo una llave que solo conoce la sesión de
    este usuario."""
    from core.crypto import encrypt_text
    llave = secrets.token_urlsafe(24)
    estado_compartido.set(f'{CLAVE_PENDIENTE}:{llave}', {
        'usuario': request.user.pk, 'token': encrypt_text(acceso['access_token']),
        'expires_in': acceso.get('expires_in'), 'negocio': negocio, 'cuentas': cuentas,
    }, VIGENCIA_SEG)
    request.session[CLAVE_PENDIENTE] = llave


def pendiente(request, consumir=False):
    """Las cuentas en espera de este usuario con el token descifrado, o None. `consumir` las borra."""
    from core.crypto import decrypt_text
    llave = request.session.get(CLAVE_PENDIENTE)
    if not isinstance(llave, str) or not llave:
        return None
    guardado = estado_compartido.get(f'{CLAVE_PENDIENTE}:{llave}')
    if consumir:
        request.session.pop(CLAVE_PENDIENTE, None)
        estado_compartido.delete(f'{CLAVE_PENDIENTE}:{llave}')
    if not isinstance(guardado, dict) or guardado.get('usuario') != request.user.pk:
        return None
    cuentas = [c for c in guardado.get('cuentas') or [] if isinstance(c, dict) and ID_VALIDO.match(str(c.get('id')))]
    token = decrypt_text(guardado.get('token') or '')
    if not (cuentas and token):
        return None
    return {'acceso': {'access_token': token, 'expires_in': guardado.get('expires_in')},
            'negocio': str(guardado.get('negocio') or ''), 'cuentas': cuentas}


def opciones(usuario, datos):
    """Las cuentas en espera para «Elige qué conectar»: id, @usuario, situación (nueva, tuya u otra) y si se puede
    marcar. Sin tokens."""
    from facebook import login_meta as lm
    filas = []
    for cuenta in datos['cuentas']:
        situacion = lm.situacion(usuario, 'instagram', cuenta['id'])
        filas.append({'id': cuenta['id'], 'usuario': cuenta['usuario'], 'situacion': situacion,
                      'bloqueada': situacion == lm.OTRA, 'marcada': situacion != lm.OTRA})
    return filas


def aplicar_elegidas(request, elegidas):
    """Conecta las cuentas elegidas de las que esperan. Devuelve las filas del resultado, o None si ya no hay nada en
    espera. Lanza `ValueError(NADA_ELEGIDO)` si no se eligió ninguna de la lista."""
    datos = pendiente(request)
    if datos is None:
        return None
    ids = {c['id'] for c in datos['cuentas']}
    marcadas = [i for i in elegidas if i in ids]
    if not marcadas:
        raise ValueError(NADA_ELEGIDO)
    datos = pendiente(request, consumir=True)
    if datos is None:
        return None
    return conectar(request, datos['acceso'], datos['negocio'], [c for c in datos['cuentas'] if c['id'] in marcadas])


def _fila(nombre, resultado, detalle='', aviso=False):
    return {'nombre': nombre, 'red': 'Instagram', 'resultado': resultado, 'texto': TEXTO_RESULTADO[resultado],
            'detalle': detalle, 'aviso': aviso, 'rechazada': resultado == 'rechazada'}


def conectar_cuenta(request, cuenta, acceso, negocio):
    """Suscribe y guarda una cuenta. Devuelve su fila del resultado (sin tokens). Una cuenta de otro equipo no se toca
    ni se suscribe. Sin la suscripción confirmada la cuenta queda guardada en «pendiente» (no lista), con el aviso en
    `ultimo_error`, y no se encola su historial."""
    from core.funciones import log
    from facebook import login_meta as lm
    visible = f"@{cuenta['usuario']}" if cuenta['usuario'] else cuenta['id']
    if lm.situacion(request.user, 'instagram', cuenta['id']) == lm.OTRA:
        return _fila(visible, 'rechazada', lm.OTRO_EQUIPO)
    aviso = suscribir(cuenta['id'], acceso['access_token'])
    campos = {'ig_user_id': cuenta['id'], 'username': cuenta['usuario'], 'via': VIA, 'client_business_id': negocio,
              'token_expira_en': co.vencimiento(acceso.get('expires_in')), 'permisos': '', 'ultimo_error': aviso}
    try:
        sesion, estado = lm.guardar_cuenta(request, 'instagram', cuenta['id'], visible, cuenta['usuario'] or cuenta['id'],
                                           campos, acceso['access_token'], con='el inicio unificado',
                                           historial=not aviso)
    except co.ErrorRed as error:
        if error.motivo != 'otro_equipo':
            raise
        return _fila(visible, 'rechazada', error.mensaje)
    if aviso:
        sesion.estado = 'pendiente'
        sesion.save(update_fields=['estado'])
        log(f'Cuenta de Instagram {visible}: Meta no activó los avisos (webhooks); queda pendiente', request, 'change',
            obj=sesion.id)
        return _fila(visible, estado, aviso, aviso=True)
    return _fila(visible, estado)


def conectar(request, acceso, negocio, cuentas):
    """Conecta `cuentas` con el mismo acceso. Devuelve las filas del resultado y, si alguna quedó lista, deja «Lista» la
    pestaña de Conexiones (`confirmar_pestana`)."""
    filas = [conectar_cuenta(request, cuenta, acceso, negocio) for cuenta in cuentas]
    if any(not f['rechazada'] and not f['aviso'] for f in filas):
        confirmar_pestana()
    return filas


def confirmar_pestana():
    """Corre los «Comprobar» de Config ID y de Primera cuenta conectada de Conexiones › Instagram (solo leen la base, sin
    llamar a Meta): con una cuenta lista, la pestaña queda «Lista» sola. Un fallo aquí no frena la conexión."""
    from seguridad import comprobar_pasos
    for paso in ('credenciales', 'cuenta_conectada'):
        try:
            with transaction.atomic():
                comprobar_pasos.comprobar('instagram', paso)
        except Exception as ex:
            logger.warning('Inicio unificado: no se pudo confirmar el paso %s de Conexiones (%s)', paso,
                           type(ex).__name__)


def filas_guardadas(resultado):
    """Las filas del resultado guardado en la sesión, solo con las claves que pinta la pantalla."""
    if not isinstance(resultado, dict):
        return None
    filas = []
    for fila in resultado.get('filas') or []:
        if isinstance(fila, dict) and fila.get('resultado') in TEXTO_RESULTADO:
            filas.append(_fila(str(fila.get('nombre') or ''), fila['resultado'], str(fila.get('detalle') or ''),
                               bool(fila.get('aviso'))))
    return filas
