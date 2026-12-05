"""Verificar ahora para WhatsApp API oficial, WhatsApp QR, TikTok, LinkedIn y YouTube: ¿funciona la cuenta, sí o no?

Mismo patrón que `permisos_cuenta.py` (Facebook e Instagram). `verificacion_de_cuenta(sesion, forzar=False)` hace una
consulta de solo lectura a la red y devuelve, por función, "Listo", "Falta activar: <permiso>", un aviso o "No se pudo
comprobar", más la línea "Funciona: Sí / No / No se pudo comprobar" con la hora. `verificacion_en_cache(sesion)` solo
lee la caché: la pantalla Conectar redes la usa al pintar las tarjetas, sin llamar a ninguna red en cada carga.

Qué se consulta (endpoints confirmados en la documentación oficial; ver .ai/docs/redes_capacidades.md § 3d):
- WhatsApp API oficial: `GET /{phone-number-id}?fields=verified_name,display_phone_number,quality_rating,
  code_verification_status,status,health_status`, `GET /{waba-id}?fields=account_review_status` y
  `GET /{waba-id}/message_templates?status=APPROVED&fields=id&limit=100` (cuántas plantillas aprobadas).
  `messaging_limit_tier` no figura en la referencia actual del número: no se pide.
- WhatsApp QR: `WhatsAppService.check_session_status` (servicio Node propio, `GET /session/<id>`), sin cambiar nada.
- TikTok, LinkedIn y YouTube: `Servicio(config).comprobar()` de cada red (perfil, páginas administradas o canal) con el
  token vigente (`cuentas_oauth.token_vigente`, que lo renueva si hace falta) y los permisos concedidos que la red
  devolvió al conectar (`ConfigOAuthRed.scopes`) frente a los que necesita cada función.

Caché `CACHE_SEGUNDOS` (fallos `CACHE_FALLO_SEGUNDOS`) con llave por cuenta y huella del token, y freno propio por
cuenta con `cache.add` (`ESPERA_MINIMA_SEGUNDOS`). Una cuenta en pausa no llama a ninguna red. Fallo seguro: si la red no
responde, cada función queda "No se pudo comprobar", nunca "Listo". Los textos de fallo son propios (`ErrorRed.mensaje`
o frases fijas): nunca la respuesta cruda, que puede traer el token; lo que se registra pasa por `enmascarar`.
"""
import hashlib
import logging
import re

from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

CACHE_SEGUNDOS = 10 * 60
CACHE_FALLO_SEGUNDOS = 60
ESPERA_MINIMA_SEGUNDOS = 15
LISTO, AVISO, FALTA, SIN_VERIFICAR = 'listo', 'aviso', 'falta', 'sin_verificar'
SI, NO, SIN_COMPROBAR = 'si', 'no', 'sin_comprobar'
REDES = ('meta', 'baileys', 'tiktok', 'linkedin', 'youtube')
REDES_OAUTH = ('tiktok', 'linkedin', 'youtube')
NOMBRE = {'meta': 'WhatsApp API', 'baileys': 'WhatsApp QR', 'tiktok': 'TikTok', 'linkedin': 'LinkedIn',
          'youtube': 'YouTube'}
PREFIJO_GOOGLE = 'https://www.googleapis.com/auth/'
FUNCIONES = {
    'meta': (
        ('mensajes', 'Enviar mensajes', ()),
        ('plantillas', 'Plantillas', ()),
        ('calidad', 'Calidad del número', ()),
    ),
    'baileys': (
        ('servicio', 'Servicio de WhatsApp QR', ()),
        ('numero', 'Número enlazado', ()),
        ('mensajes', 'Enviar mensajes', ()),
    ),
    'tiktok': (
        ('perfil', 'Ver el perfil', ('user.info.basic',)),
        ('videos', 'Ver los videos', ('video.list',)),
        ('publicar', 'Publicar videos', ('video.publish',)),
    ),
    'linkedin': (
        ('pagina', 'Administrar la página', ('rw_organization_admin|r_organization_admin',)),
        ('publicar', 'Publicar', ('w_organization_social|w_organization_social_feed',)),
        ('comentarios', 'Comentarios', ('r_organization_social|r_organization_social_feed',
                                        'w_organization_social|w_organization_social_feed')),
    ),
    'youtube': (
        ('canal', 'Ver el canal', ()),
        ('publicar', 'Publicar videos', ('youtube.upload|youtube|youtubepartner|youtube.force-ssl',)),
        ('comentarios', 'Comentarios', ('youtube.force-ssl',)),
    ),
}
CALIDAD = {'GREEN': (LISTO, 'Alta'), 'YELLOW': (AVISO, 'Media: cuida los mensajes que envías'),
           'RED': (FALTA, 'Baja: Meta puede limitar el número'),
           'NA': (LISTO, 'Sin calificar todavía (número nuevo)'),
           'UNKNOWN': (LISTO, 'Sin calificar todavía (número nuevo)')}
REVISION_CUENTA = {'PENDING': 'La cuenta de WhatsApp Business está en revisión en Meta.',
                   'DEFERRED': 'Meta aplazó la revisión de la cuenta de WhatsApp Business.',
                   'REJECTED': 'Meta rechazó la cuenta de WhatsApp Business.'}
CODIGO = re.compile(r'^[A-Z_0-9]{1,40}$')
ESTADOS_MALOS = ('DISCONNECTED', 'FLAGGED', 'RESTRICTED', 'BANNED')
FUNCION_CLAVE = {'meta': 'mensajes', 'baileys': 'mensajes', 'tiktok': 'publicar', 'linkedin': 'publicar',
                 'youtube': 'publicar'}
TOPE_PLANTILLAS = 100

PAUSADA = 'No se comprueba: la cuenta está en pausa. Reactívala para comprobarla.'
SIN_RESPUESTA = 'No se pudo comprobar: la red no respondió. Prueba de nuevo en unos minutos.'
SIN_DATOS_META = 'No se pudo comprobar: la cuenta no tiene guardados su token y su número de Meta.'
TOKEN_META = 'Meta rechazó el token de la cuenta: genera uno nuevo y pégalo en la cuenta desde Gestionar.'
PERMISO_META = 'Meta no dejó leer el número con este token: revisa que tenga whatsapp_business_management.'
NO_RESPONDE_NODE = 'No se pudo comprobar: el servicio de WhatsApp QR no respondió. Prueba de nuevo en unos minutos.'
SIN_SOCKET = 'El número no está enlazado en el servicio de WhatsApp QR: vuelve a escanear el código QR.'
SIN_CONEXION_OAUTH = 'La cuenta no tiene guardada su conexión. Vuelve a conectar la cuenta.'
VENCIDO = 'El acceso a la cuenta venció o se quitó en la red. Vuelve a conectar la cuenta.'
TIKTOK_MENSAJES = ('No se pudo comprobar: esta cuenta de TikTok usa la conexión de mensajes (Business Messaging, en '
                   'beta), que todavía no se comprueba desde aquí.')
SIN_SCOPES = 'La red no informó los permisos concedidos'
GENERAL = 'No se pudo comprobar la cuenta. Prueba de nuevo en unos minutos.'


def red_de(sesion):
    """Clave de la red de la cuenta ('meta', 'baileys', 'tiktok', 'linkedin', 'youtube') o '' si no aplica."""
    proveedor = getattr(sesion, 'proveedor', '')
    return proveedor if proveedor in REDES else ''


def _config(sesion, nombre):
    try:
        return getattr(sesion, nombre, None)
    except Exception:
        return None


def _semilla(sesion, red):
    if red == 'meta':
        config = _config(sesion, 'config_meta')
        return f"{getattr(config, 'phone_number_id', '')}:{(getattr(config, 'access_token', '') or '').strip()}"
    if red == 'baileys':
        return str(getattr(sesion, 'session_id', '') or '')
    return (getattr(_config(sesion, 'config_oauth'), 'access_token', '') or '').strip()


def _llave(sesion, red):
    semilla = _semilla(sesion, red)
    huella = hashlib.sha256(semilla.encode('utf-8')).hexdigest()[:16] if semilla.strip(':') else 'sin-token'
    return f'verificar_cuenta:{sesion.pk}:{huella}'


def _sin_verificar(red, fallo, reconectar=False):
    return {'resultados': {}, 'fallo': fallo, 'reconectar': reconectar, 'verificado': False}


def _codigo(valor):
    valor = str(valor or '').upper()
    return valor if CODIGO.match(valor) else ''


def _graph(ruta, token, parametros):
    from meta.urls import build_graph_url
    from .cuentas_oauth import pedir
    return pedir('GET', build_graph_url(ruta), ('graph.facebook.com',), params=parametros,
                 headers={'Authorization': f'Bearer {token}'})


def _error_graph(respuesta):
    from .cuentas_oauth import json_de
    error = json_de(respuesta).get('error')
    codigo = error.get('code') if isinstance(error, dict) else None
    return respuesta.status_code == 401 or codigo == 190, respuesta.status_code == 403 or codigo in (10, 200)


def _comprobar_meta(sesion):
    from .cuentas_oauth import ErrorRed, json_de
    config = _config(sesion, 'config_meta')
    token = (getattr(config, 'access_token', '') or '').strip()
    numero_id = str(getattr(config, 'phone_number_id', '') or '').strip()
    waba_id = str(getattr(config, 'waba_id', '') or '').strip()
    if not (token and numero_id.isdigit()):
        return _sin_verificar('meta', SIN_DATOS_META)
    try:
        respuesta = _graph(f'/{numero_id}', token, {
            'fields': 'verified_name,display_phone_number,quality_rating,code_verification_status,status,health_status'})
    except ErrorRed as error:
        logger.info('Verificar cuenta: Meta no respondió la consulta del número (%s)', error.motivo or 'red')
        return _sin_verificar('meta', SIN_RESPUESTA)
    if respuesta.status_code != 200:
        token_malo, sin_permiso = _error_graph(respuesta)
        logger.info('Verificar cuenta: Meta respondió %s a la consulta del número', respuesta.status_code)
        if token_malo:
            return _sin_verificar('meta', TOKEN_META, reconectar=True)
        return _sin_verificar('meta', PERMISO_META if sin_permiso else SIN_RESPUESTA)
    numero = json_de(respuesta)
    estado = _codigo(numero.get('status'))
    salud = numero.get('health_status') if isinstance(numero.get('health_status'), dict) else {}
    envio = _codigo(salud.get('can_send_message'))
    revision = ''
    plantillas = None
    hay_mas = False
    if waba_id.isdigit():
        try:
            cuenta = _graph(f'/{waba_id}', token, {'fields': 'account_review_status'})
            if cuenta.status_code == 200:
                revision = _codigo(json_de(cuenta).get('account_review_status'))
            lista = _graph(f'/{waba_id}/message_templates', token,
                           {'status': 'APPROVED', 'fields': 'id', 'limit': TOPE_PLANTILLAS})
            if lista.status_code == 200:
                cuerpo = json_de(lista)
                datos = cuerpo.get('data') if isinstance(cuerpo.get('data'), list) else []
                plantillas = len(datos)
                hay_mas = bool((cuerpo.get('paging') or {}).get('next')) if isinstance(cuerpo.get('paging'), dict) else False
            else:
                logger.info('Verificar cuenta: Meta respondió %s al listar plantillas', lista.status_code)
        except ErrorRed as error:
            logger.info('Verificar cuenta: Meta no respondió la consulta de la cuenta (%s)', error.motivo or 'red')
    resultados = {}
    if envio == 'BLOCKED':
        resultados['mensajes'] = (FALTA, 'Meta bloqueó el envío de este número', [])
    elif estado in ESTADOS_MALOS:
        resultados['mensajes'] = (FALTA, f'El número no está conectado en Meta (estado {estado})', [])
    elif revision in REVISION_CUENTA:
        resultados['mensajes'] = (FALTA if revision == 'REJECTED' else AVISO, REVISION_CUENTA[revision], [])
    elif envio == 'LIMITED':
        resultados['mensajes'] = (AVISO, 'Envía con límites: Meta marcó una restricción', [])
    elif estado and estado != 'CONNECTED':
        resultados['mensajes'] = (AVISO, f'Estado desconocido en Meta ({estado})', [])
    elif envio == 'AVAILABLE' or estado == 'CONNECTED':
        resultados['mensajes'] = (LISTO, 'Listo', [])
    else:
        resultados['mensajes'] = (SIN_VERIFICAR, 'No se pudo comprobar', [])
    if plantillas is None:
        resultados['plantillas'] = (SIN_VERIFICAR, 'No se pudo comprobar', [])
    elif plantillas == 0:
        resultados['plantillas'] = (FALTA, 'No tiene plantillas aprobadas', [])
    else:
        cuantas = f'{plantillas} o más' if hay_mas else str(plantillas)
        texto = '1 plantilla aprobada' if cuantas == '1' else f'{cuantas} plantillas aprobadas'
        resultados['plantillas'] = (LISTO, f'Listo: {texto}', [])
    calidad = _codigo(numero.get('quality_rating')) or 'UNKNOWN'
    estado_calidad, texto_calidad = CALIDAD.get(calidad, (SIN_VERIFICAR, 'No se pudo comprobar'))
    resultados['calidad'] = (estado_calidad, texto_calidad, [])
    nombre = str(numero.get('verified_name') or '')[:100]
    return {'resultados': resultados, 'fallo': '', 'reconectar': False, 'verificado': True,
            'detalle': f'Nombre verificado: {nombre}' if nombre else ''}


def _comprobar_baileys(sesion):
    from .services import WhatsAppService
    session_id = str(getattr(sesion, 'session_id', '') or '')
    try:
        respuesta = WhatsAppService().check_session_status(session_id)
    except Exception as ex:
        logger.warning('Verificar cuenta: el servicio de WhatsApp QR falló (%s)', type(ex).__name__)
        return _sin_verificar('baileys', NO_RESPONDE_NODE)
    if not respuesta.get('success'):
        if respuesta.get('not_found'):
            return {'resultados': {'servicio': (LISTO, 'Responde', []),
                                   'numero': (FALTA, 'No enlazado: vuelve a escanear el código QR', []),
                                   'mensajes': (FALTA, 'No envía mientras el número no esté enlazado', [])},
                    'fallo': SIN_SOCKET, 'reconectar': False, 'verificado': True}
        return _sin_verificar('baileys', NO_RESPONDE_NODE)
    conectado = bool(respuesta.get('connected'))
    activo = bool(respuesta.get('is_active'))
    return {'resultados': {
        'servicio': (LISTO, 'Responde', []),
        'numero': (LISTO, 'Enlazado', []) if conectado else (FALTA, 'No enlazado: vuelve a escanear el código QR', []),
        'mensajes': (LISTO, 'Listo', []) if conectado and activo else (
            FALTA, 'No envía mientras el número no esté enlazado' if not conectado else 'El servicio tiene la cuenta '
                                                                                       'detenida', []),
    }, 'fallo': '' if conectado else SIN_SOCKET, 'reconectar': False, 'verificado': True}


def _normalizar(permiso):
    permiso = str(permiso or '').strip()
    return permiso[len(PREFIJO_GOOGLE):] if permiso.startswith(PREFIJO_GOOGLE) else permiso


def _concedidos(config):
    return {_normalizar(p) for p in str(getattr(config, 'scopes', '') or '').replace(',', ' ').split() if p}


def _comprobar_oauth(sesion, red):
    from . import cuentas_oauth as co
    config = _config(sesion, 'config_oauth')
    if config is None or not (config.access_token or config.refresh_token):
        if red == 'tiktok' and _config(sesion, 'config_tiktok') is not None and config is None:
            return _sin_verificar(red, TIKTOK_MENSAJES)
        return _sin_verificar(red, SIN_CONEXION_OAUTH, reconectar=True)
    try:
        co.token_vigente(config)
        co.modulo(red, 'servicio').Servicio(config).comprobar()
    except co.ErrorRed as error:
        logger.info('Verificar cuenta: %s no confirmó la cuenta (%s)', red, co.enmascarar(error.motivo or 'error'))
        if error.reconectar:
            mensaje = error.mensaje if error.mensaje and error.mensaje != co.RECONECTAR else VENCIDO
            return _sin_verificar(red, mensaje, reconectar=True)
        return _sin_verificar(red, 'No se pudo comprobar. ' + (error.mensaje or GENERAL))
    except Exception as ex:
        logger.warning('Verificar cuenta: la comprobación de %s falló (%s)', red, type(ex).__name__)
        return _sin_verificar(red, GENERAL)
    concedidos = _concedidos(config)
    resultados = {}
    for clave, _etiqueta, requeridos in FUNCIONES[red]:
        if not requeridos:
            resultados[clave] = (LISTO, 'Listo', [])
        elif not concedidos:
            resultados[clave] = (SIN_VERIFICAR, SIN_SCOPES, [])
        else:
            faltan = [r.split('|')[0] for r in requeridos if not concedidos.intersection(r.split('|'))]
            resultados[clave] = (FALTA, 'Falta activar: ', faltan) if faltan else (LISTO, 'Listo', [])
    return {'resultados': resultados, 'fallo': '', 'reconectar': False, 'verificado': True}


def _consultar(sesion, red):
    if red == 'meta':
        return _comprobar_meta(sesion)
    if red == 'baileys':
        return _comprobar_baileys(sesion)
    return _comprobar_oauth(sesion, red)


def _presentar(sesion, red, guardado):
    verificado = bool(guardado.get('verificado'))
    resultados = guardado.get('resultados') or {}
    funciones = []
    for clave, etiqueta, requeridos in FUNCIONES[red]:
        estado, texto, faltan = resultados.get(clave) or (SIN_VERIFICAR, 'No se pudo comprobar', [])
        if not verificado:
            estado, texto, faltan = SIN_VERIFICAR, 'No se pudo comprobar', []
        funciones.append({'clave': clave, 'etiqueta': etiqueta, 'estado': estado, 'texto': texto,
                          'faltan': list(faltan), 'requeridos': [r.split('|')[0] for r in requeridos]})
    reconectar = bool(guardado.get('reconectar'))
    clave = next((f for f in funciones if f['clave'] == FUNCION_CLAVE[red]), None)
    if reconectar or (verificado and any(f['estado'] == FALTA for f in funciones)):
        funciona = NO
    elif verificado and clave is not None and clave['estado'] != SIN_VERIFICAR:
        funciona = SI
    else:
        funciona = SIN_COMPROBAR
    return {'red': red, 'nombre_red': NOMBRE[red], 'verificado': verificado, 'funciones': funciones,
            'funciona': funciona, 'fallo': guardado.get('fallo', ''), 'detalle': guardado.get('detalle', ''),
            'en': guardado.get('en'), 'pausada': bool(guardado.get('pausada')),
            'reconectar': f'/{red}/oauth/inicio/' if reconectar and red in REDES_OAUTH else '',
            'hay_faltantes': any(f['estado'] == FALTA and f['faltan'] for f in funciones)}


def verificacion_en_cache(sesion):
    """Lo último que se supo de la cuenta sin llamar a la red, o None si no hay nada vigente."""
    red = red_de(sesion)
    if not red:
        return None
    if not getattr(sesion, 'activo', True):
        return _presentar(sesion, red, {'fallo': PAUSADA, 'pausada': True})
    try:
        guardado = cache.get(_llave(sesion, red))
    except Exception:
        return None
    return _presentar(sesion, red, guardado) if guardado else None


def _tomar_freno(sesion):
    """Cerrojo propio por cuenta (`cache.add`): True si pasaron ESPERA_MINIMA_SEGUNDOS desde la última consulta de esa
    cuenta. Si la caché falla, no frena."""
    try:
        return bool(cache.add(f'verificar_cuenta:freno:{sesion.pk}', 1, ESPERA_MINIMA_SEGUNDOS))
    except Exception:
        return True


def verificacion_de_cuenta(sesion, forzar=False):
    """Estado por función de la cuenta. Usa la caché si está vigente; con `forzar`, vuelve a consultar salvo que el freno
    de la cuenta siga puesto y haya un resultado guardado. Una cuenta en pausa no consulta. None si la red no aplica."""
    red = red_de(sesion)
    if not red:
        return None
    if not getattr(sesion, 'activo', True):
        return _presentar(sesion, red, {'fallo': PAUSADA, 'pausada': True})
    try:
        guardado = cache.get(_llave(sesion, red))
    except Exception:
        guardado = None
    if guardado and not forzar:
        return _presentar(sesion, red, guardado)
    if not _tomar_freno(sesion) and guardado:
        return _presentar(sesion, red, guardado)
    try:
        guardado = _consultar(sesion, red)
    except Exception as ex:
        logger.warning('Verificar cuenta: falló la consulta de la cuenta %s (%s)', sesion.pk, type(ex).__name__)
        guardado = _sin_verificar(red, GENERAL)
    guardado['en'] = timezone.now()
    try:
        cache.set(_llave(sesion, red), guardado, CACHE_SEGUNDOS if guardado.get('verificado') else CACHE_FALLO_SEGUNDOS)
    except Exception:
        logger.warning('Verificar cuenta: no se pudo guardar en la caché el resultado de la cuenta %s', sesion.pk)
    return _presentar(sesion, red, guardado)
