"""Permisos de Meta de la plataforma: cuáles usa el código, quién los tiene y dónde se autorizan.

Pestaña "Permisos" de Meta en Conexiones de la plataforma (solo administración).

- `CATALOGO` sale del código real: los permisos que piden los endpoints que llamamos (`meta/instagram.py`,
  `meta/whatsapp.py`, `whatsapp/services_ads.py`, `meta/validacion.py`) y los que piden las guías de conexión de
  `/whatsapp/sesiones/facebook/` e `/whatsapp/sesiones/instagram/` (`pages_manage_metadata`, para el webhook de la página).
  Cada fila dice para qué lo usamos, qué funciones dependen de él y qué nivel de acceso hace falta: las cuentas de
  los clientes no tienen un rol en la app, así que todo lo que se usa con ellas pide Acceso avanzado.
- `probar_permisos()` lee con el App Token el estado de revisión de cada permiso en la app (`GET /{app-id}/permissions`,
  `status` live o unapproved: https://developers.facebook.com/docs/graph-api/reference/application/permissions/ y
  https://developers.facebook.com/docs/graph-api/reference/application-permission/) y toma unas pocas cuentas
  conectadas (primero las de la administración) y el usuario del sistema de las credenciales de Meta. Por cada token,
  `debug_token` da los permisos concedidos (`scopes` y `granular_scopes` solo listan los concedidos:
  https://developers.facebook.com/docs/graph-api/reference/debug_token/) y `GET /me/permissions` con el mismo token
  dice cuáles rechazó la persona (granted o declined: https://developers.facebook.com/docs/facebook-login/guides/
  permissions/request-revoke). Un token de página no tiene una persona detrás: ahí un permiso no concedido sale como
  "Falta". El resultado se guarda (sin tokens) en `conexion_meta_permisos`. Las cuentas de Instagram conectadas con
  Instagram Login (`ConfigInstagram.via='instagram'`) no entran: su token es de la app de Instagram, `debug_token` no
  lo inspecciona y sus permisos (`instagram_business_*`) quedan guardados al conectar (`ConfigInstagram.permisos`).
- Lo que no está documentado en la API es la etiqueta Acceso estándar o avanzado de cada permiso: se ve en App Review >
  Permissions and Features (https://developers.facebook.com/docs/graph-api/overview/access-levels/).
- Nunca se muestra ni se guarda un token, el App Secret ni el error crudo de Meta: solo textos fijos.
"""
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

logger = logging.getLogger(__name__)

AVANZADO = 'Avanzado'
CONCEDIDO, FALTA, RECHAZADO, SIN_COMPROBAR, NO_APLICA = 'concedido', 'falta', 'rechazado', 'sin_comprobar', 'no_aplica'
TEXTO_ESTADO = {CONCEDIDO: 'Concedido', FALTA: 'Falta', RECHAZADO: 'Rechazado por el usuario',
                SIN_COMPROBAR: 'No se pudo comprobar', NO_APLICA: 'No aplica'}
FRENO_SEG = 15
MAXIMO_POR_TIPO = 2
TIEMPO_MAXIMO = (3.05, 6)
LLAVE = 'conexion_meta_permisos'
SIN_CUENTAS = ('No hay cuentas de Facebook, Instagram o WhatsApp API conectadas ni un usuario del sistema en '
               'Credenciales de Meta: no hay token de cuenta que probar. El estado de revisión de cada permiso en la '
               'app sí se lee con el App Token; la etiqueta Acceso estándar o avanzado no está en la API y se ve en '
               'App Review > Permissions and Features.')
APROBADO, SIN_APROBAR = 'aprobado', 'sin_aprobar'
TEXTO_APP = {APROBADO: 'Aprobado por Meta', SIN_APROBAR: 'Sin aprobar', SIN_COMPROBAR: 'No se pudo comprobar'}
SIN_APP = 'Faltan el App ID o el App Secret de la plataforma: sin ellos Meta no deja inspeccionar los tokens.'
SIN_RESPUESTA = 'Meta no respondió. Vuelve a probar en unos minutos.'
TOKEN_INVALIDO = 'Meta dice que el token de esta cuenta ya no es válido: reconéctala.'
SIN_TOKEN = 'La cuenta no tiene guardado su token.'

TIPOS = {
    'whatsapp': {'texto': 'WhatsApp API', 'reconectar': '/whatsapp/sesiones/'},
    'facebook': {'texto': 'Página de Facebook', 'reconectar': '/whatsapp/sesiones/facebook/'},
    'instagram': {'texto': 'Cuenta de Instagram', 'reconectar': '/whatsapp/sesiones/instagram/'},
    'sistema': {'texto': 'Usuario del sistema (Credenciales de Meta)', 'reconectar': '/seguridad/conexiones/?red=meta&sub=credenciales'},
}
PROVEEDOR_A_TIPO = {'meta': 'whatsapp', 'messenger': 'facebook', 'instagram': 'instagram'}


def _permiso(nombre, grupo, uso, funciones, tipos, opcional=False, nota=''):
    return {'nombre': nombre, 'grupo': grupo, 'uso': uso, 'funciones': funciones, 'nivel': AVANZADO,
            'tipos': tipos, 'opcional': opcional, 'nota': nota}


CATALOGO = (
    _permiso('whatsapp_business_messaging', 'WhatsApp',
             'Enviar y recibir mensajes de WhatsApp desde los números oficiales.',
             ('Bandeja de WhatsApp oficial', 'Campañas y plantillas', 'Plantilla de prueba'), ('whatsapp', 'sistema')),
    _permiso('whatsapp_business_management', 'WhatsApp',
             'Leer y administrar la cuenta de WhatsApp Business: números, plantillas y webhook.',
             ('Conexión guiada', 'Plantillas', 'Verificar el número', 'Perfil de empresa'), ('whatsapp', 'sistema')),
    _permiso('business_management', 'WhatsApp',
             'Leer el portafolio comercial y sus cuentas de WhatsApp con el usuario del sistema.',
             ('Credenciales de Meta: detección automática y validación',), ('sistema',)),
    _permiso('pages_show_list', 'Facebook',
             'Listar las páginas que administra quien conecta.',
             ('Detectar la página o la cuenta de Instagram desde el token', 'Historias de la página'),
             ('facebook', 'instagram')),
    _permiso('pages_messaging', 'Facebook',
             'Enviar y recibir mensajes de Messenger de la página.',
             ('Bandeja de Messenger', 'Respuestas privadas a comentarios'), ('facebook',)),
    _permiso('pages_read_engagement', 'Facebook',
             'Leer las publicaciones de la página y sus datos básicos.',
             ('Publicaciones', 'Planificador', 'Cuentas de Instagram ligadas a la página'), ('facebook', 'instagram')),
    _permiso('pages_read_user_content', 'Facebook',
             'Leer los comentarios que la gente deja en la página.',
             ('Comentarios de Facebook',), ('facebook',)),
    _permiso('pages_manage_engagement', 'Facebook',
             'Responder y ocultar comentarios de la página.',
             ('Comentarios de Facebook', 'Respuestas automáticas a comentarios'), ('facebook',)),
    _permiso('pages_manage_posts', 'Facebook',
             'Publicar en la página: fotos, textos, carruseles, reels e historias.',
             ('Planificador', 'Publicar en Facebook'), ('facebook',)),
    _permiso('pages_manage_metadata', 'Facebook',
             'Suscribir la página al webhook para recibir mensajes y comentarios al instante.',
             ('Webhook de Messenger y de Instagram',), ('facebook',)),
    _permiso('read_insights', 'Facebook',
             'Leer las métricas de las publicaciones de la página.',
             ('Métricas en Publicaciones',), ('facebook',), opcional=True,
             nota='Si falta, Publicaciones se muestra sin métricas.'),
    _permiso('instagram_basic', 'Instagram',
             'Leer el perfil, las publicaciones y las historias activas de la cuenta.',
             ('Publicaciones de Instagram', 'Historias', 'Detectar la cuenta desde el token'), ('instagram',)),
    _permiso('instagram_content_publish', 'Instagram',
             'Publicar fotos, carruseles, historias y reels.',
             ('Planificador', 'Publicar reels y carruseles'), ('instagram',)),
    _permiso('instagram_manage_comments', 'Instagram',
             'Leer, responder y ocultar comentarios.',
             ('Comentarios de Instagram', 'Respuestas automáticas a comentarios'), ('instagram',)),
    _permiso('instagram_manage_messages', 'Instagram',
             'Enviar y recibir mensajes directos.',
             ('Bandeja de Instagram', 'Menú de bienvenida'), ('instagram',)),
    _permiso('ads_read', 'Anuncios',
             'Leer las campañas y los anuncios de la cuenta publicitaria.',
             ('Anuncios Click-to-WhatsApp: origen de las conversaciones',), ('whatsapp',), opcional=True,
             nota='Solo se prueba en números con una cuenta publicitaria configurada.'),
    _permiso('ads_management', 'Anuncios',
             'Enviar los eventos de conversión al píxel (API de conversiones).',
             ('Conversiones del pipeline (CAPI)',), (), opcional=True,
             nota='Lo pide el token del píxel, que se carga aparte: aquí no se prueba.'),
)
POR_NOMBRE = {p['nombre']: p for p in CATALOGO}


def _nombre_cuenta(sesion):
    for atributo, campo, prefijo in (('config_meta', 'display_phone_number', ''), ('config_messenger', 'page_name', ''),
                                     ('config_instagram', 'username', '@')):
        valor = getattr(getattr(sesion, atributo, None), campo, '') or ''
        if valor:
            return f'{prefijo}{valor}'[:80]
    return (sesion.nombre or f'Cuenta {sesion.pk}')[:80]


def _token_de(sesion, tipo):
    atributo = {'whatsapp': 'config_meta', 'facebook': 'config_messenger', 'instagram': 'config_instagram'}[tipo]
    return (getattr(getattr(sesion, atributo, None), 'access_token', '') or '').strip()


def cuentas_a_probar(maximo=MAXIMO_POR_TIPO):
    """[{'tipo', 'nombre', 'propia', 'token', 'publicitaria', 'manual'}]: hasta `maximo` cuentas activas y conectadas
    de cada tipo, primero las de la administración, y el usuario del sistema de las credenciales de Meta si tiene token.
    `manual`: número de WhatsApp dado de alta a mano con su token (`ConfigMeta.alta_manual`)."""
    from seguridad.perfiles import es_administrador_plataforma
    from whatsapp.models import SesionWhatsApp
    cuentas = []
    filas = (SesionWhatsApp.objects.filter(status=True, activo=True, estado='conectado',
                                           proveedor__in=tuple(PROVEEDOR_A_TIPO))
             .select_related('usuario', 'config_meta', 'config_messenger', 'config_instagram')
             .order_by('-pk')[:60])
    por_tipo = {}
    for sesion in filas:
        tipo = PROVEEDOR_A_TIPO[sesion.proveedor]
        if tipo == 'instagram' and getattr(getattr(sesion, 'config_instagram', None), 'via', '') == 'instagram':
            continue
        propia = bool(sesion.usuario and es_administrador_plataforma(sesion.usuario))
        por_tipo.setdefault(tipo, []).append((not propia, sesion, propia))
    for tipo in ('whatsapp', 'facebook', 'instagram'):
        for _orden, sesion, propia in sorted(por_tipo.get(tipo, []), key=lambda c: c[0])[:maximo]:
            config = getattr(sesion, 'config_meta', None) if tipo == 'whatsapp' else None
            cuentas.append({'tipo': tipo, 'nombre': _nombre_cuenta(sesion), 'propia': propia,
                            'token': _token_de(sesion, tipo),
                            'publicitaria': bool(config and getattr(config, 'ad_account_id', '')),
                            'manual': bool(config and getattr(config, 'alta_manual', False))})
    from seguridad import conexiones
    fila, _app_id, _secreto, _origen = conexiones._meta_actual()
    token = (getattr(fila, 'system_user_token', '') or '').strip() if fila else ''
    if token:
        cuentas.append({'tipo': 'sistema', 'nombre': 'Usuario del sistema', 'propia': True, 'token': token,
                        'publicitaria': False, 'manual': False})
    return cuentas


def _inspeccionar(token, app_token):
    """(concedidos, rechazados, motivo). Solo HTTP: corre en un hilo, sin tocar la base."""
    import requests
    from meta.urls import build_graph_url
    if not token:
        return None, None, SIN_TOKEN
    try:
        respuesta = requests.get(build_graph_url('/debug_token'), timeout=TIEMPO_MAXIMO, allow_redirects=False,
                                 params={'input_token': token, 'access_token': app_token})
        datos = (respuesta.json() or {}).get('data') or {}
    except (requests.RequestException, ValueError, AttributeError) as ex:
        logger.warning('permisos_meta: debug_token no respondió (%s)', type(ex).__name__)
        return None, None, SIN_RESPUESTA
    if not datos:
        return None, None, SIN_RESPUESTA
    if datos.get('is_valid') is False:
        return None, None, TOKEN_INVALIDO
    concedidos = {str(s) for s in datos.get('scopes') or []}
    for granular in datos.get('granular_scopes') or []:
        if isinstance(granular, dict) and granular.get('scope'):
            concedidos.add(str(granular['scope']))
    rechazados = set()
    try:
        permisos = requests.get(build_graph_url('/me/permissions'), timeout=TIEMPO_MAXIMO, allow_redirects=False,
                                params={'access_token': token}).json()
        for fila in (permisos or {}).get('data') or []:
            if fila.get('status') == 'declined':
                rechazados.add(str(fila.get('permission')))
            elif fila.get('status') == 'granted':
                concedidos.add(str(fila.get('permission')))
    except (requests.RequestException, ValueError, AttributeError) as ex:
        logger.info('permisos_meta: /me/permissions no respondió (%s)', type(ex).__name__)
    return concedidos, rechazados, ''


def _permisos_de_la_app(app_id, app_token):
    """({permiso: 'aprobado' o 'sin_aprobar'}, motivo). `GET /{app-id}/permissions` con el App Token: `live` es
    aprobado por Meta; `unapproved`, o un permiso que no aparece, es sin aprobar."""
    import requests
    from meta.urls import build_graph_url
    try:
        cuerpo = requests.get(build_graph_url(f'/{app_id}/permissions'), timeout=TIEMPO_MAXIMO, allow_redirects=False,
                              params={'access_token': app_token}).json()
    except (requests.RequestException, ValueError) as ex:
        logger.warning('permisos_meta: /{app-id}/permissions no respondió (%s)', type(ex).__name__)
        return {}, SIN_RESPUESTA
    if not isinstance(cuerpo, dict) or not isinstance(cuerpo.get('data'), list):
        return {}, SIN_RESPUESTA
    estados = {str(f.get('permission')): (APROBADO if f.get('status') == 'live' else SIN_APROBAR)
               for f in cuerpo['data'] if isinstance(f, dict)}
    return {p['nombre']: estados.get(p['nombre'], SIN_APROBAR) for p in CATALOGO}, ''


def _estado(permiso, cuenta, concedidos, rechazados, motivo):
    if cuenta['tipo'] not in permiso['tipos'] or (permiso['nombre'] == 'ads_read' and not cuenta['publicitaria']):
        return NO_APLICA
    if motivo:
        return SIN_COMPROBAR
    if permiso['nombre'] in concedidos:
        return CONCEDIDO
    if permiso['nombre'] in rechazados:
        return RECHAZADO
    return FALTA


def freno():
    """True si pasaron FRENO_SEG desde la última prueba de permisos (cerrojo propio, `cache.add`)."""
    from django.core.cache import cache
    try:
        return bool(cache.add('permisos_meta:freno', 1, FRENO_SEG))
    except Exception:
        return True


def armar_resultado(cuentas, app_id, secreto, app, inspecciones):
    """El resultado que se guarda (sin tokens): `app` es (estados, motivo) de `_permisos_de_la_app` e `inspecciones`, la
    salida de `_inspeccionar` de cada cuenta, en el mismo orden. Sin llamadas a Meta ni a la base."""
    resultado = {'fecha': datetime.now().isoformat(timespec='seconds'), 'motivo': '', 'cuentas': [], 'app': {},
                 'app_motivo': ''}
    if not (app_id and secreto):
        resultado['motivo'] = resultado['app_motivo'] = SIN_APP
        return resultado
    resultado['app'], resultado['app_motivo'] = app
    if not cuentas:
        resultado['motivo'] = SIN_CUENTAS
    for cuenta, (concedidos, rechazados, motivo) in zip(cuentas, inspecciones):
        resultado['cuentas'].append({
            'tipo': cuenta['tipo'], 'nombre': cuenta['nombre'], 'propia': cuenta['propia'], 'motivo': motivo,
            'permisos': {p['nombre']: _estado(p, cuenta, concedidos or set(), rechazados or set(), motivo)
                         for p in CATALOGO}})
    return resultado


def guardar_resultado(resultado):
    from seguridad import conexiones
    conexiones._guardar_fila(LLAVE, json.dumps(resultado, ensure_ascii=False), 'Conexión Meta: permisos probados')


def probar_permisos(maximo_por_tipo=MAXIMO_POR_TIPO):
    """Pregunta a Meta los permisos de cada cuenta elegida, guarda el resultado sin tokens y lo devuelve. "Comprobar
    todo" de la pestaña Estado (`seguridad/estado_meta.py`) hace las mismas consultas con `armar_resultado`, en paralelo
    y fuera de la transacción."""
    from seguridad import conexiones
    cuentas = cuentas_a_probar(maximo_por_tipo)
    _fila, app_id, secreto, _origen = conexiones._meta_actual()
    app, inspecciones = ({}, ''), []
    if app_id and secreto:
        app_token = f'{app_id}|{secreto}'
        app = _permisos_de_la_app(app_id, app_token)
        if cuentas:
            with ThreadPoolExecutor(max_workers=min(6, len(cuentas))) as hilos:
                inspecciones = list(hilos.map(lambda c: _inspeccionar(c['token'], app_token), cuentas))
    resultado = armar_resultado(cuentas, app_id, secreto, app, inspecciones)
    guardar_resultado(resultado)
    return resultado


def contexto(filas, app_id=''):
    """Lo que pinta la pestaña: el catálogo, la última prueba por permiso y por cuenta, y dónde autorizar."""
    from seguridad import conexiones
    from seguridad.conexiones_consola import enlace_consola
    guardado = conexiones._json(filas, LLAVE)
    cuentas = []
    for cuenta in guardado.get('cuentas') or []:
        tipo = cuenta.get('tipo') if cuenta.get('tipo') in TIPOS else 'facebook'
        cuentas.append({'tipo': tipo, 'tipo_texto': TIPOS[tipo]['texto'], 'reconectar': TIPOS[tipo]['reconectar'],
                        'nombre': conexiones._texto(cuenta.get('nombre'), 80), 'propia': bool(cuenta.get('propia')),
                        'motivo': conexiones._texto(cuenta.get('motivo'), 200),
                        'permisos': cuenta.get('permisos') if isinstance(cuenta.get('permisos'), dict) else {}})
    filas_permisos, pendientes = [], 0
    app = guardado.get('app') if isinstance(guardado.get('app'), dict) else {}
    app_motivo = conexiones._texto(guardado.get('app_motivo'), 200)
    for permiso in CATALOGO:
        estados = []
        for cuenta in cuentas:
            estado = cuenta['permisos'].get(permiso['nombre'], NO_APLICA)
            estado = estado if estado in TEXTO_ESTADO else SIN_COMPROBAR
            if estado != NO_APLICA:
                estados.append({'cuenta': cuenta['nombre'], 'tipo_texto': cuenta['tipo_texto'], 'estado': estado,
                                'estado_texto': TEXTO_ESTADO[estado], 'reconectar': cuenta['reconectar']})
        falta = any(e['estado'] == FALTA for e in estados)
        rechazado = [e for e in estados if e['estado'] == RECHAZADO]
        en_app = app.get(permiso['nombre'])
        en_app = en_app if en_app in (APROBADO, SIN_APROBAR) else (SIN_COMPROBAR if guardado.get('fecha') else None)
        sin_aprobar = en_app == SIN_APROBAR
        sin_permiso = [e for e in estados if e['estado'] == FALTA] if en_app == APROBADO else []
        pendientes += bool((falta or rechazado or sin_aprobar) and not permiso['opcional'])
        filas_permisos.append({**permiso, 'estados': estados, 'falta': falta, 'rechazado': rechazado,
                               'en_app': en_app, 'en_app_texto': TEXTO_APP.get(en_app, ''), 'sin_aprobar': sin_aprobar,
                               'pedir_acceso': sin_aprobar or (falta and en_app != APROBADO),
                               'reconectar_falta': sin_permiso,
                               'listo': bool(estados) and en_app == APROBADO
                               and all(e['estado'] == CONCEDIDO for e in estados),
                               'funciones_texto': ', '.join(permiso['funciones'])})
    consola = enlace_consola('meta', 'acceso_avanzado', app_id)
    requeridos = [p for p in filas_permisos if not p['opcional']]
    return {'catalogo': filas_permisos, 'cuentas': cuentas, 'fecha': conexiones._momento(guardado.get('fecha')),
            'motivo': conexiones._texto(guardado.get('motivo'), 400), 'app_motivo': app_motivo,
            'pendientes': pendientes, 'consola': consola, 'requeridos': len(requeridos),
            'aprobados_app': sum(p['en_app'] == APROBADO for p in requeridos),
            'sin_aprobar_app': sum(p['en_app'] == SIN_APROBAR for p in requeridos),
            'doc_niveles': conexiones.DOCUMENTACION[('meta', 'permiso', 'niveles')]['doc_url'],
            'doc_verificacion': conexiones.documentacion('meta', 'verificacion_negocio', tramite=True)['doc_url'],
            'doc_revision': conexiones.DOCUMENTACION[('meta', 'permiso', 'app_review')]['doc_url'],
            'listos': [p for p in filas_permisos if p['listo']],
            'por_revisar': [p for p in filas_permisos if not p['listo'] and not p['opcional']],
            'opcionales': [p for p in filas_permisos if not p['listo'] and p['opcional']]}


PERMISOS_TECH_PROVIDER = ('whatsapp_business_management', 'whatsapp_business_messaging')
LISTO_TECH, FALTA_TECH = 'listo', 'falta'
VERIFICADO, SIN_VERIFICAR, EN_REVISION = 'verificado', 'sin_verificar', 'en_revision'
TEXTO_VERIFICACION = {VERIFICADO: 'Verificado', SIN_VERIFICAR: 'Sin verificar', EN_REVISION: 'En revisión por Meta',
                      SIN_COMPROBAR: 'No se pudo comprobar, revísalo en Meta'}
ESTADOS_VERIFICACION = {'verified': VERIFICADO, 'not_verified': SIN_VERIFICAR, 'failed': SIN_VERIFICAR,
                        'rejected': SIN_VERIFICAR, 'expired': SIN_VERIFICAR, 'pending': EN_REVISION,
                        'pending_submission': EN_REVISION, 'pending_need_more_info': EN_REVISION,
                        'revoked': SIN_VERIFICAR}
LISTO_PARA_ENCENDER = 'Listo para encender'
NO_SE_PUDO = 'No se pudo comprobar, revísalo en Meta'
ENCENDIDA_ANTES = 'Encendida antes de tiempo: tus clientes verán la ventana de Meta y les fallará.'


def _verificacion_del_negocio(business_id, token):
    """Estado de la verificación del negocio con el System User Token (`GET /{business_id}?fields=verification_status`).
    Si no hay token o id, o Meta no lo devuelve, SIN_COMPROBAR. Nunca guarda ni devuelve el texto de Meta."""
    import re
    import requests
    from meta.urls import build_graph_url
    from seguridad.conexiones import ID_NUMERICO
    if not (token and re.fullmatch(ID_NUMERICO, str(business_id or ''))):
        return SIN_COMPROBAR
    try:
        cuerpo = requests.get(build_graph_url(f'/{business_id}'), timeout=TIEMPO_MAXIMO, allow_redirects=False,
                              params={'fields': 'verification_status', 'access_token': token}).json()
    except (requests.RequestException, ValueError) as ex:
        logger.info('permisos_meta: la verificación del negocio no respondió (%s)', type(ex).__name__)
        return SIN_COMPROBAR
    estado = cuerpo.get('verification_status') if isinstance(cuerpo, dict) else None
    return ESTADOS_VERIFICACION.get(str(estado).lower(), SIN_COMPROBAR) if estado else SIN_COMPROBAR


def _y(textos):
    return ', '.join(textos[:-1]) + ' y ' + textos[-1] if len(textos) > 1 else ''.join(textos)


def estado_tech_provider(app=None, verificacion=None):
    """¿La app ya puede ser Tech Provider (conexión guiada de un clic)? Compartida por Credenciales (botón "Comprobar
    con Meta") y la pestaña Estado. Usa la misma consulta que "Probar permisos" para el estado de revisión de
    whatsapp_business_management y whatsapp_business_messaging (`_permisos_de_la_app`, una sola llamada) y, con el System
    User Token, la verificación del negocio. `app` y `verificacion`: esas dos lecturas ya hechas (las pasa "Comprobar
    todo" de la pestaña Estado, que las hace en paralelo y comparte `app` con los permisos de las cuentas). Devuelve
    textos fijos, sin tokens ni el error crudo de Meta:
    {'estado': 'listo'|'falta'|'sin_comprobar', 'texto', 'permisos': [{'nombre', 'estado', 'estado_texto'}],
    'verificacion': {'estado', 'estado_texto'}, 'encendida', 'aviso', 'enlaces'}."""
    from seguridad import conexiones
    fila, app_id, secreto, _origen = conexiones._meta_actual()
    business_id = (getattr(fila, 'business_id', '') or '').strip() if fila else ''
    token = (getattr(fila, 'system_user_token', '') or '').strip() if fila else ''
    encendida = bool(fila and getattr(fila, 'es_tech_provider', False))
    estados = {}
    if app_id and secreto:
        estados, motivo = app if app is not None else _permisos_de_la_app(app_id, f'{app_id}|{secreto}')
        estados = {} if motivo else estados
    permisos = []
    for nombre in PERMISOS_TECH_PROVIDER:
        estado = estados.get(nombre, SIN_COMPROBAR)
        permisos.append({'nombre': nombre, 'estado': estado, 'estado_texto': TEXTO_APP[estado]})
    if verificacion is None:
        verificacion = _verificacion_del_negocio(business_id, token)
    faltan = [f"{p['nombre']} aprobado" for p in permisos if p['estado'] == SIN_APROBAR]
    if verificacion in (SIN_VERIFICAR, EN_REVISION):
        faltan.append('la verificación del negocio')
    if faltan:
        estado, texto = FALTA_TECH, 'Todavía no: falta ' + _y(faltan) + '.'
    elif any(p['estado'] == SIN_COMPROBAR for p in permisos) or verificacion == SIN_COMPROBAR:
        estado, texto = SIN_COMPROBAR, NO_SE_PUDO + '.'
    else:
        estado, texto = LISTO_TECH, LISTO_PARA_ENCENDER + '.'
    pendiente = any(p['estado'] == SIN_APROBAR for p in permisos) or verificacion in (SIN_VERIFICAR, EN_REVISION)
    return {'estado': estado, 'texto': texto, 'permisos': permisos,
            'verificacion': {'estado': verificacion, 'estado_texto': TEXTO_VERIFICACION[verificacion]},
            'encendida': encendida, 'aviso': ENCENDIDA_ANTES if encendida and pendiente else '',
            'enlaces': conexiones.enlaces_tech_provider(app_id, business_id),
            'fecha': datetime.now().isoformat(timespec='seconds')}
