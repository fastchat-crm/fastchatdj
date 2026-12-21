"""Conectar con Facebook (Facebook Login for Business): páginas, cuentas de Instagram profesional y cuenta publicitaria.

Flujo (vistas en `facebook/view_login_meta.py`):
1. `/facebook/oauth/inicio/?desde=facebook|instagram|anuncios[&cuenta=<id>]` arma el diálogo de Meta con el `config_id`
   de las credenciales de Meta (`seguridad.conexiones.config_login_meta`), un `state` firmado (`django.core.signing`,
   10 minutos) cuyo nonce queda en la sesión de Django del usuario, y la URL de retorno fija
   `<base pública>/facebook/oauth/callback/` (nunca desde el Host). `cuenta` es la cuenta de WhatsApp API del usuario
   donde se guarda la cuenta publicitaria. `desde=pauta` es la misma conexión de anuncios que vuelve a Campañas › Cuentas
   publicitarias (`whatsapp/cuentas_publicitarias.py`) en vez de a `/whatsapp/sesiones/`.
2. La vuelta valida el `state` (firma, nonce de la sesión, mismo usuario, vigencia; se consume aunque falle), rechaza un
   `code` ya usado (`cuentas_oauth.marcar_code`), canjea el `code` por el token de usuario y este por uno de larga
   duración, y lista `/me/accounts` (páginas con su token de página y su `instagram_business_account`) o
   `/me/adaccounts`. Nada se guarda en la base: las opciones esperan en `estado_compartido` 10 minutos, con los tokens
   cifrados (`core.crypto`), bajo una llave que solo conoce la sesión de este usuario.
3. "Elige qué conectar" muestra las opciones y lo que pasará; solo al aceptar se crean o actualizan las cuentas con el
   mismo modelo de la conexión manual (`SesionWhatsApp` + `ConfigMessenger` o `ConfigInstagram`, `session_id`
   'messenger-<page_id>' o 'instagram-<ig_user_id>') y se suscribe la página a la app (`POST /{page-id}/subscribed_apps`,
   permiso pages_manage_metadata). En anuncios se guardan `ad_account_id` y `ads_access_token` en `ConfigMeta`.
   Una cuenta de Instagram conectada por aquí queda con `via='facebook'` (también si antes se conectó con Instagram
   Login, `instagram/login_instagram.py`, que usa este mismo `guardar_cuenta`).

Alcance (decisión de este lote): cada cuenta nueva queda a nombre de quien conecta. Una página o cuenta de Instagram
activa en MensajerIA solo la actualiza su responsable o un supervisor de ella (`puede_actualizar`); para cualquier otro,
también un superusuario, aparece como "Conectada en otro equipo" y no se puede elegir: los webhooks se enrutan por el
id de la página, así que una página tiene un solo dueño. Para moverla, el administrador la da de baja y el nuevo dueño
la conecta (la sesión vieja se archiva con su historial, igual que en `cuentas_oauth.guardar_cuenta`). Una cuenta
publicitaria sí puede quedar en varias cuentas de WhatsApp: solo se lee y Meta ya comprobó que quien conecta tiene
acceso a ella.

Ningún token sale a plantillas, respuestas, registros ni mensajes: los errores son textos propios en español.
"""
import logging
import secrets
import time
from urllib.parse import urlencode

from django.core import signing
from django.db import transaction

from whatsapp import cuentas_oauth as co
from whatsapp import estado_compartido

logger = logging.getLogger(__name__)

HOSTS_GRAPH = ('graph.facebook.com',)
RUTA_RETORNO = '/facebook/oauth/callback/'
SAL_STATE = 'facebook.login_meta.state'
CLAVE_STATE = 'login_meta_state'
CLAVE_PENDIENTE = 'login_meta_pendiente'
CLAVE_RESULTADO = 'login_meta_resultado'
VIGENCIA_SEG = 600
MAXIMO_PAGINAS_GRAPH = 5
CAMPOS_SUSCRIPCION = 'messages,messaging_postbacks,message_deliveries,message_reads,feed'

ORIGENES = {
    'facebook': {'para': 'paginas', 'red': 'facebook', 'ruta': '/whatsapp/sesiones/facebook/'},
    'instagram': {'para': 'paginas', 'red': 'instagram', 'ruta': '/whatsapp/sesiones/instagram/'},
    'anuncios': {'para': 'anuncios', 'red': 'whatsapp_api', 'ruta': '/whatsapp/sesiones/'},
    'pauta': {'para': 'anuncios', 'red': 'whatsapp_api', 'ruta': '/whatsapp/campanas/cuentas-publicitarias/'},
}

SIN_CONFIGURAR = ('La plataforma todavía no tiene configurada la conexión con Facebook. Avisa al administrador de '
                  'la plataforma.')
SIN_BASE = 'El sitio no tiene una dirección pública https configurada. Avisa al administrador de la plataforma.'
VENCIDO = 'El enlace de conexión venció o no es válido. Vuelve a pulsar "Conectar con Facebook".'
CODE_USADO = 'Ese enlace de conexión ya se usó. Vuelve a pulsar "Conectar con Facebook".'
CANCELADO = 'Cancelaste la conexión con Facebook. No se guardó nada.'
NO_AUTORIZADO = 'Meta no autorizó la conexión. Vuelve a intentarlo.'
CANJE_RECHAZADO = 'Meta no aceptó la autorización. Vuelve a pulsar "Conectar con Facebook".'
SIN_LECTURA = 'No pudimos leer tus cuentas en Meta. Vuelve a intentarlo en unos minutos.'
SIN_PAGINAS = ('Tu usuario de Facebook no administra ninguna página, o no elegiste ninguna en la ventana de Meta. '
               'Vuelve a pulsar "Conectar con Facebook" y elige al menos una página.')
SIN_ANUNCIOS = ('Tu usuario de Facebook no tiene cuentas publicitarias, o no elegiste ninguna en la ventana de Meta. '
                'Vuelve a pulsar "Conectar cuenta publicitaria" y elige una.')
CUENTA_WHATSAPP = 'No encontramos esa cuenta de WhatsApp API entre las tuyas.'
OTRO_EQUIPO = 'Conectada en otro equipo. Pide al administrador de la plataforma que la libere.'
SIN_SUSCRIPCION = ('Quedó conectada, pero Meta no activó los avisos de mensajes. Vuelve a conectarla en unos minutos '
                   'o avisa al administrador.')
NADA_ELEGIDO = 'Marca al menos una opción para conectar.'
VINCULADA = 'Quedó vinculada a tu cuenta de WhatsApp API con acceso de solo lectura (ads_read).'

FALTA_CONFIG, FALTA_BASE = 'sin_config', 'sin_base'
NUEVA, TUYA, OTRA = 'nueva', 'tuya', 'otra'


def origen(desde):
    return ORIGENES.get(desde) or ORIGENES['facebook']


def credenciales_app(para):
    """(app_id, app_secret, config_id) para `para` ('paginas' o 'anuncios'). Lanza `ErrorRed` si falta algo."""
    from seguridad.conexiones import config_login_meta, credenciales_de
    datos = credenciales_de('meta')
    config_id = config_login_meta(para)
    if not (datos.get('app_id') and datos.get('app_secret') and config_id):
        raise co.ErrorRed(SIN_CONFIGURAR, motivo=FALTA_CONFIG)
    return datos['app_id'], datos['app_secret'], config_id


def url_retorno():
    from seguridad.conexiones import base_publica
    base = base_publica()
    if not base:
        raise co.ErrorRed(SIN_BASE, motivo=FALTA_BASE)
    return base + RUTA_RETORNO


def iniciar(request, desde, cuenta=None):
    """URL del diálogo de Meta. Guarda en la sesión el nonce del `state` (reemplaza un inicio anterior)."""
    from meta.urls import build_fb_url
    app_id, _secreto, config_id = credenciales_app(origen(desde)['para'])
    retorno = url_retorno()
    nonce = secrets.token_urlsafe(24)
    request.session[CLAVE_STATE] = {'nonce': nonce, 'usuario': request.user.pk, 'creado': int(time.time())}
    state = signing.dumps({'n': nonce, 'u': request.user.pk, 'd': desde, 'c': cuenta}, salt=SAL_STATE, compress=True)
    return build_fb_url('/dialog/oauth') + '?' + urlencode({
        'client_id': app_id, 'config_id': config_id, 'redirect_uri': retorno, 'state': state,
        'response_type': 'code', 'override_default_response_type': 'true',
    })


def leer_state(state):
    """Contenido firmado del `state` ({'n', 'u', 'd', 'c'}) o None si la firma no vale o venció."""
    if not isinstance(state, str) or not state or len(state) > 1024:
        return None
    try:
        datos = signing.loads(state, salt=SAL_STATE, max_age=VIGENCIA_SEG)
    except signing.BadSignature:
        return None
    return datos if isinstance(datos, dict) else None


def validar_state(request, state):
    """{'desde', 'cuenta'} si el `state` es el de este usuario y esta sesión. El inicio se consume siempre."""
    guardado = request.session.pop(CLAVE_STATE, None)
    request.session.modified = True
    datos = leer_state(state)
    if not isinstance(guardado, dict) or datos is None:
        raise co.ErrorRed(VENCIDO, motivo='state')
    if not secrets.compare_digest(str(guardado.get('nonce') or ''), str(datos.get('n') or '')):
        raise co.ErrorRed(VENCIDO, motivo='state')
    if guardado.get('usuario') != request.user.pk or datos.get('u') != request.user.pk:
        raise co.ErrorRed(VENCIDO, motivo='usuario')
    if time.time() - int(guardado.get('creado') or 0) > VIGENCIA_SEG:
        raise co.ErrorRed(VENCIDO, motivo='vencido')
    desde = datos.get('d') if datos.get('d') in ORIGENES else 'facebook'
    return {'desde': desde, 'cuenta': datos.get('c')}


def _graph(metodo, ruta, **opciones):
    from meta.urls import build_graph_url
    return co.pedir(metodo, build_graph_url(ruta), HOSTS_GRAPH, **opciones)


def canjear(code, para):
    """Token de usuario de larga duración a partir del `code`. Si el canje a larga duración falla, sigue el corto."""
    app_id, app_secret, _config = credenciales_app(para)
    respuesta = _graph('GET', '/oauth/access_token', params={
        'client_id': app_id, 'client_secret': app_secret, 'redirect_uri': url_retorno(), 'code': code})
    token = co.json_de(respuesta).get('access_token') if respuesta.status_code == 200 else ''
    if not token:
        raise co.ErrorRed(CANJE_RECHAZADO, estado=respuesta.status_code, motivo='canje')
    try:
        largo = _graph('GET', '/oauth/access_token', params={
            'grant_type': 'fb_exchange_token', 'client_id': app_id, 'client_secret': app_secret,
            'fb_exchange_token': token})
        if largo.status_code == 200 and co.json_de(largo).get('access_token'):
            token = co.json_de(largo)['access_token']
    except co.ErrorRed as error:
        logger.info('Canje a token de larga duración no confirmado (%s)', error.motivo or 'error')
    return str(token)


def _listar(ruta, token, campos):
    """Filas de una lista de Graph siguiendo `paging.next` (hasta `MAXIMO_PAGINAS_GRAPH` páginas)."""
    respuesta = _graph('GET', ruta, params={'fields': campos, 'limit': 100, 'access_token': token})
    filas = []
    for _vuelta in range(MAXIMO_PAGINAS_GRAPH):
        cuerpo = co.json_de(respuesta)
        if respuesta.status_code != 200:
            raise co.ErrorRed(SIN_LECTURA, estado=respuesta.status_code, motivo='listar')
        filas.extend(f for f in (cuerpo.get('data') or []) if isinstance(f, dict))
        siguiente = str((cuerpo.get('paging') or {}).get('next') or '')
        if not siguiente:
            break
        respuesta = co.pedir('GET', siguiente, HOSTS_GRAPH)
    return filas


def paginas_de(token):
    """[{'id', 'nombre', 'token', 'instagram': {'id', 'usuario'} | None}] de las páginas que eligió la persona."""
    paginas = []
    for fila in _listar('/me/accounts', token, 'id,name,access_token,instagram_business_account{id,username}'):
        if not (fila.get('id') and fila.get('access_token')):
            continue
        ig = fila.get('instagram_business_account') or {}
        paginas.append({
            'id': str(fila['id'])[:100], 'nombre': str(fila.get('name') or '')[:150], 'token': str(fila['access_token']),
            'instagram': {'id': str(ig['id'])[:100], 'usuario': str(ig.get('username') or '')[:120]}
            if isinstance(ig, dict) and ig.get('id') else None,
        })
    if not paginas:
        raise co.ErrorRed(SIN_PAGINAS, motivo='sin_paginas')
    return paginas


def anuncios_de(token):
    """[{'id': 'act_…', 'nombre', 'moneda'}] de las cuentas publicitarias que eligió la persona."""
    cuentas = []
    for fila in _listar('/me/adaccounts', token, 'id,account_id,name,currency'):
        ident = str(fila.get('id') or '')
        if not ident.startswith('act_') and fila.get('account_id'):
            ident = f"act_{fila['account_id']}"
        if ident.startswith('act_'):
            cuentas.append({'id': ident[:64], 'nombre': str(fila.get('name') or ident)[:150],
                            'moneda': str(fila.get('currency') or '')[:8]})
    if not cuentas:
        raise co.ErrorRed(SIN_ANUNCIOS, motivo='sin_anuncios')
    return cuentas


def cuenta_whatsapp(usuario, cuenta_id):
    """La cuenta de WhatsApp API (`proveedor='meta'`) del usuario con su `ConfigMeta`, o None."""
    from whatsapp.models import SesionWhatsApp
    try:
        cuenta_id = int(cuenta_id)
    except (TypeError, ValueError):
        return None
    if cuenta_id <= 0 or cuenta_id > 2 ** 31 - 1:
        return None
    sesion = (SesionWhatsApp.objects.filter(pk=cuenta_id, status=True, proveedor='meta', usuario=usuario)
              .select_related('config_meta').first())
    return sesion if sesion is not None and getattr(sesion, 'config_meta', None) is not None else None


def guardar_pendiente(request, vuelta, paginas=None, anuncios=None, token=''):
    """Deja las opciones esperando la aceptación (tokens cifrados, 10 minutos) y devuelve la llave."""
    from core.crypto import encrypt_text
    llave = secrets.token_urlsafe(24)
    estado_compartido.set(f'{CLAVE_PENDIENTE}:{llave}', {
        'usuario': request.user.pk, 'desde': vuelta['desde'], 'cuenta': vuelta.get('cuenta'),
        'paginas': [{**p, 'token': encrypt_text(p['token'])} for p in (paginas or [])],
        'anuncios': anuncios or [], 'token': encrypt_text(token) if token else '',
    }, VIGENCIA_SEG)
    request.session[CLAVE_PENDIENTE] = llave
    return llave


def pendiente(request, consumir=False):
    """Las opciones en espera de este usuario con los tokens descifrados, o None."""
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
    return {
        'desde': guardado.get('desde') if guardado.get('desde') in ORIGENES else 'facebook',
        'cuenta': guardado.get('cuenta'),
        'paginas': [{**p, 'token': decrypt_text(p.get('token') or '')} for p in guardado.get('paginas') or []],
        'anuncios': guardado.get('anuncios') or [],
        'token': decrypt_text(guardado.get('token') or ''),
    }


def puede_actualizar(usuario, sesion):
    """Actualizar una cuenta activa: su responsable o un supervisor de ella (no basta con ser superusuario)."""
    return sesion.usuario_id == usuario.pk or sesion.es_supervisor(usuario)


def _destino(proveedor):
    from whatsapp.models import ConfigInstagram, ConfigMessenger
    if proveedor == 'messenger':
        return ConfigMessenger, 'config_messenger', 'page_id'
    return ConfigInstagram, 'config_instagram', 'ig_user_id'


def situacion(usuario, proveedor, externo):
    """NUEVA, TUYA u OTRA para la página o cuenta de Instagram `externo`."""
    from whatsapp.models import SesionWhatsApp
    modelo, _relacion, campo = _destino(proveedor)
    sesion = SesionWhatsApp.objects.filter(session_id=f'{proveedor}-{externo}').first()
    otras = modelo.objects.filter(**{campo: externo}, sesion__status=True)
    if sesion is not None:
        otras = otras.exclude(sesion=sesion)
    if otras.exists() or (sesion is not None and sesion.proveedor != proveedor):
        return OTRA
    if sesion is None:
        return NUEVA
    if sesion.status:
        return TUYA if puede_actualizar(usuario, sesion) else OTRA
    return TUYA if sesion.usuario_id == usuario.pk else NUEVA


def guardar_cuenta(request, proveedor, externo, nombre, numero, campos, token, con='Facebook', historial=True):
    """Crea o actualiza la cuenta con el mismo modelo y campos de la conexión manual. (sesión, 'conectada' | 'actualizada').

    Lanza `ErrorRed(OTRO_EQUIPO)` si la cuenta es de otro equipo. `con` es la vía que se nombra en el registro
    ('Facebook' o 'Instagram', `instagram/login_instagram.py`). `historial=False` no encola la importación del historial
    (la de Instagram todavía lee con el token de página de graph.facebook.com).
    """
    from core.funciones import log
    from facebook.funciones_cuentas import generar_verify_token
    from whatsapp.models import SesionWhatsApp
    modelo, relacion, campo = _destino(proveedor)
    usuario = request.user
    session_id = f'{proveedor}-{externo}'
    with transaction.atomic():
        sesion = SesionWhatsApp.objects.select_for_update().filter(session_id=session_id).first()
        otras = modelo.objects.filter(**{campo: externo}, sesion__status=True)
        if sesion is not None:
            otras = otras.exclude(sesion=sesion)
        ajena = otras.exists() or (sesion is not None and sesion.proveedor != proveedor) or (
            sesion is not None and sesion.status and not puede_actualizar(usuario, sesion))
        if ajena:
            if sesion is not None:
                log(f'Conectar con {con} rechazado: {session_id} (sesión {sesion.id}) es de otro equipo',
                    request, 'change', obj=sesion.id)
            raise co.ErrorRed(OTRO_EQUIPO, motivo='otro_equipo')
        if sesion is not None and not sesion.status and sesion.usuario_id != usuario.pk:
            co.archivar_sesion(sesion)
            log(f'Conectar con {con}: la sesión {sesion.id}, dada de baja y de otro responsable, quedó archivada',
                request, 'change', obj=sesion.id)
            sesion = None
        nueva = sesion is None
        if nueva:
            sesion = SesionWhatsApp(session_id=session_id, proveedor=proveedor, usuario=usuario)
        if nueva or not sesion.status:
            sesion.nombre = nombre[:150]
            sesion.activo = True
        sesion.status = True
        sesion.numero = numero[:50]
        sesion.estado = 'conectado'
        sesion.save()
        config = modelo.objects.filter(sesion=sesion).first() or modelo(
            sesion=sesion, webhook_verify_token=generar_verify_token())
        config.status = True
        for nombre_campo, valor in campos.items():
            setattr(config, nombre_campo, valor)
        config.access_token = token
        config.save()
    if historial:
        from whatsapp.historial_publicaciones import cuenta_conectada
        cuenta_conectada(sesion)
    texto = 'Página de Facebook' if proveedor == 'messenger' else 'Cuenta de Instagram'
    log(f'{texto} {"conectada" if nueva else "reconectada"} con {con}: {sesion.nombre}', request,
        'add' if nueva else 'change', obj=sesion.id)
    return sesion, 'conectada' if nueva else 'actualizada'


def suscribir_pagina(page_id, token):
    """Suscribe la página a la app para que Meta mande sus webhooks (pages_manage_metadata). True si Meta confirmó."""
    try:
        respuesta = _graph('POST', f'/{page_id}/subscribed_apps',
                           data={'subscribed_fields': CAMPOS_SUSCRIPCION, 'access_token': token})
    except co.ErrorRed as error:
        logger.info('Suscripción de página no confirmada (%s)', error.motivo or 'error')
        return False
    return respuesta.status_code == 200 and co.json_de(respuesta).get('success') is True


def aplicar_paginas(request, datos, elegidas_fb, elegidas_ig):
    """Conecta lo elegido. Devuelve las filas del resultado ({'nombre', 'red', 'estado', 'detalle'} y `aviso` si Meta no
    activó los avisos), sin tokens."""
    filas, suscribir = [], {}
    for pagina in datos['paginas']:
        ig = pagina.get('instagram')
        pedidos = []
        if pagina['id'] in elegidas_fb:
            pedidos.append(('messenger', pagina['id'], pagina['nombre'] or pagina['id'], pagina['nombre'] or pagina['id'],
                            {'page_id': pagina['id'], 'page_name': pagina['nombre']}, 'Facebook'))
        if ig and ig['id'] in elegidas_ig:
            visible = f"@{ig['usuario']}" if ig['usuario'] else ig['id']
            pedidos.append(('instagram', ig['id'], visible, ig['usuario'] or ig['id'],
                            {'ig_user_id': ig['id'], 'page_id': pagina['id'], 'username': ig['usuario'], 'via': 'facebook',
                             'token_expira_en': None, 'ultimo_error': ''}, 'Instagram'))
        for proveedor, externo, nombre, numero, campos, red in pedidos:
            try:
                _sesion, estado = guardar_cuenta(request, proveedor, externo, nombre, numero, campos, pagina['token'])
            except co.ErrorRed as error:
                filas.append({'nombre': nombre, 'red': red, 'estado': 'rechazada', 'detalle': error.mensaje})
                continue
            filas.append({'nombre': nombre, 'red': red, 'estado': estado, 'detalle': '', 'pagina': pagina['id']})
            suscribir[pagina['id']] = pagina['token']
    confirmadas = {page_id for page_id, token in suscribir.items() if suscribir_pagina(page_id, token)}
    for fila in filas:
        if fila.pop('pagina', None) not in (None, *confirmadas):
            fila['detalle'], fila['aviso'] = SIN_SUSCRIPCION, True
    return filas


def aplicar_anuncios(request, datos, elegida):
    """Guarda la cuenta publicitaria elegida y el token en la `ConfigMeta` de la cuenta de WhatsApp. Filas del resultado."""
    from core.funciones import log
    cuenta = next((c for c in datos['anuncios'] if c['id'] == elegida), None)
    if cuenta is None:
        raise co.ErrorRed(NADA_ELEGIDO, motivo='nada')
    sesion = cuenta_whatsapp(request.user, datos.get('cuenta'))
    if sesion is None:
        raise co.ErrorRed(CUENTA_WHATSAPP, motivo='cuenta')
    config = sesion.config_meta
    config.ad_account_id = cuenta['id']
    config.ads_access_token = datos['token']
    config.save()
    log(f'Cuenta publicitaria {cuenta["id"]} conectada con Facebook en la sesión {sesion.id}', request, 'change',
        obj=sesion.id)
    return [{'nombre': cuenta['nombre'], 'red': 'Anuncios', 'estado': 'conectada',
             'detalle': VINCULADA}]
