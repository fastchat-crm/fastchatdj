"""Cuentas de YouTube y LinkedIn conectadas por OAuth: lo que comparten las dos redes.

Cada red pone lo suyo en su app (`youtube/oauth.py`, `linkedin/oauth.py` y sus `servicio.py`); aquí vive:
- el inicio del inicio de sesión: `state` aleatorio ligado a la sesión de Django y al usuario, de un solo
  uso y con vencimiento (`VIGENCIA_STATE_SEG`), más PKCE (S256) cuando la red lo admite;
- la vuelta: valida el `state`, rechaza un `code` ya usado (huella en `estado_compartido`, nunca el code) y
  canjea con la URL de retorno armada desde `seguridad.conexiones.base_publica()` (nunca desde el Host);
- el guardado: crea o actualiza la `SesionWhatsApp` (`session_id` = '<red>-<id externo>') con el usuario
  como responsable y su `ConfigOAuthRed` con los tokens cifrados. Una cuenta que ya es de otro equipo no
  se mueve: se rechaza con el mismo criterio de TikTok (docs/SEGURIDAD.md §2.14);
- el token vigente (renovación con candado entre procesos), la desconexión con revocación y el texto
  de los botones "Conectar", "Falta configurar" y "Sin acceso";
- `pedir`, el único camino a la red: hosts fijos, https, tiempo máximo y sin seguir redirecciones.

Ningún token sale a plantillas, respuestas, registros ni mensajes de error: los errores son textos propios
en español y lo que se registra pasa por `enmascarar`. Documentación: .ai/docs/linkedin_youtube.md.
"""
import base64
import hashlib
import logging
import re
import secrets
import time
from datetime import timedelta
from importlib import import_module
from urllib.parse import urlsplit

from django.db import transaction
from django.utils import timezone

from . import estado_compartido

logger = logging.getLogger(__name__)

REDES = ('youtube', 'linkedin', 'tiktok')
NOMBRE_RED = {'youtube': 'YouTube', 'linkedin': 'LinkedIn', 'tiktok': 'TikTok'}
ICONO_RED = {'youtube': 'fab fa-youtube', 'linkedin': 'fab fa-linkedin', 'tiktok': 'fab fa-tiktok'}
VIGENCIA_STATE_SEG = 600
MARGEN_RENOVAR_SEG = 300
CANDADO_RENOVAR_SEG = 30
HUELLA_CODE_SEG = 3600
TIEMPO_MAXIMO = (3.05, 20)
LARGO_ERROR = 300
# YouTube: cuándo dio la persona su consentimiento (cada conexión) y cuándo Google renovó el acceso por última vez, en
# `ConfigOAuthRed.datos`. Con eso Conexiones › YouTube deduce que la app no está en «Testing»: ahí Google vence la
# autorización a los 7 días del consentimiento (`seguridad/comprobar_pasos._app_publicada`). Solo fechas, sin secretos.
MARCA_CONSENTIMIENTO = 'consentimiento'
MARCA_RENOVACION = 'renovado'
# TikTok: con qué entorno de TikTok for Developers ('produccion' o 'sandbox') y con qué Client key (sus 4 últimos
# caracteres, que no son secretos) se canjeó o se renovó por última vez el acceso de la cuenta. Salen del mismo par que
# se usó en ese canje o renovación (`credenciales`). Un token de renovación solo lo acepta el cliente al que se emitió
# (RFC 6749 § 6). Con eso Conexiones › TikTok deduce que la app de Producción está aprobada
# (`seguridad/comprobar_pasos._tiktok_live`). Sin secretos.
MARCA_ENTORNO = 'entorno'
MARCA_CLAVE = 'clave_app'
URL_CONEXIONES = '/seguridad/conexiones/'

FALLO_DE_RED = {
    'tiempo': 'La red no respondió a tiempo. Vuelve a intentarlo en unos minutos.',
    'red': 'No se pudo conectar con la red. Vuelve a intentarlo en unos minutos.',
    'destino': 'La red respondió con una dirección no permitida.',
}
VUELTA_INVALIDA = 'El enlace de conexión venció o no es válido. Vuelve a pulsar "Conectar".'
CODE_USADO = 'Ese enlace de conexión ya se usó. Vuelve a pulsar "Conectar".'
OTRO_EQUIPO = ('Esta cuenta ya está conectada en otro equipo. Pide al administrador de la plataforma que la '
               'libere.')
SIN_CREDENCIALES = 'La plataforma todavía no tiene configurada esta red.'
RECONECTAR = 'La red pidió volver a conectar la cuenta. Pulsa "Reconectar".'

_SECRETOS = (
    re.compile(r'(?i)(bearer\s+)[^\s,;]+'),
    re.compile(r'(?i)((?:access_token|refresh_token|id_token|client_secret|app_secret|appsecret_proof|code|'
               r'code_verifier|token)["\']?\s*[=:]\s*["\']?)[^\s&"\',;{}\[\]()]+'),
    re.compile(r'(?i)\b\d{10,20}(?:\||%7C)[0-9a-f]{32}\b'),
    re.compile(r'ya29\.[0-9A-Za-z_\-.]+'),
    re.compile(r'1//[0-9A-Za-z_\-]+'),
    re.compile(r'AQ[A-Za-z0-9_\-]{30,}'),
)
# Para registros (`FiltroSinSecretos`): más estrictos que `_SECRETOS` para no tapar `status_code=400`, el `code` y el
# `error_subcode` de Meta ni el `statusCode` de Baileys. `code` solo como parámetro de query; los demás nombres con
# límite delante, y un valor que es solo un número corto queda visible.
_VALOR_REGISTRO = r'(?!\d{1,9}(?:[\s&"\',;{}\[\]()]|$))[^\s&"\',;{}\[\]()]+'
_SECRETOS_REGISTRO = (
    re.compile(r'(?i)(bearer\s+)[^\s,;]+'),
    re.compile(r'(?i)([?&](?:code|code_verifier)=)' + _VALOR_REGISTRO),
    re.compile(r'(?i)((?<![A-Za-z0-9_])(?:[A-Za-z0-9]+_)*(?:token|secret|appsecret_proof)["\']?\s*[=:]\s*["\']?)'
               + _VALOR_REGISTRO),
) + _SECRETOS[2:]


class ErrorRed(Exception):
    """Fallo al hablar con la red. `mensaje` es seguro para mostrar: nunca lleva tokens ni la respuesta cruda."""

    def __init__(self, mensaje, estado=None, motivo='', reconectar=False):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.estado = estado
        self.motivo = motivo
        self.reconectar = reconectar


def _tapar(texto, patrones):
    texto = str(texto or '')
    for patron in patrones:
        texto = patron.sub(lambda m: (m.group(1) if m.groups() else '') + '***', texto)
    return texto


def enmascarar(texto):
    """Texto sin tokens ni secretos (para registros). No reemplaza a no registrar la respuesta cruda."""
    return _tapar(texto, _SECRETOS)[:500]


class FiltroSinSecretos(logging.Filter):
    """Tapa con `_SECRETOS_REGISTRO` el mensaje, la traza y la pila de cada registro, sin recortar: el texto de un
    error de `requests` (también el de `logger.exception`) trae la URL con `access_token`, `input_token` o el App
    Token."""

    def filter(self, record):
        try:
            mensaje = record.getMessage()
            limpio = _tapar(mensaje, _SECRETOS_REGISTRO)
            if limpio != mensaje:
                record.msg, record.args = limpio, None
            if record.exc_info and not record.exc_text:
                record.exc_text = logging.Formatter().formatException(record.exc_info)
            if record.exc_text:
                record.exc_text = _tapar(record.exc_text, _SECRETOS_REGISTRO)
            if record.stack_info:
                record.stack_info = _tapar(record.stack_info, _SECRETOS_REGISTRO)
        except Exception:  # un registro nunca debe perderse por el filtro
            pass
        return True


def instalar_filtro_sin_secretos():
    """Agrega `FiltroSinSecretos` a los handlers ya configurados: el de la raíz, los de cada logger y el de último
    recurso. Se llama desde `WhatsappConfig.ready()`, después de que Django aplicó `LOGGING`."""
    registradores = [logging.getLogger()] + [r for r in list(logging.Logger.manager.loggerDict.values())
                                              if isinstance(r, logging.Logger)]
    handlers = [h for r in registradores for h in r.handlers]
    if logging.lastResort is not None:
        handlers.append(logging.lastResort)
    for handler in handlers:
        if not any(isinstance(f, FiltroSinSecretos) for f in handler.filters):
            handler.addFilter(FiltroSinSecretos())


def modulo(red, nombre):
    """`youtube.oauth`, `linkedin.servicio`, etc. Solo para las redes de `REDES`."""
    if red not in REDES:
        raise ValueError('Red no soportada')
    return import_module(f'{red}.{nombre}')


def pedir(metodo, url, hosts, tiempo=TIEMPO_MAXIMO, **opciones):
    """Petición https a uno de `hosts`, sin seguir redirecciones. Los fallos de red salen como `ErrorRed`."""
    import requests
    try:
        partes = urlsplit(url)
        valido = partes.scheme == 'https' and (partes.hostname or '') in hosts and '@' not in partes.netloc
    except ValueError:
        valido = False
    if not valido:
        raise ErrorRed(FALLO_DE_RED['destino'], motivo='destino')
    try:
        return requests.request(metodo, url, timeout=tiempo, allow_redirects=False, **opciones)
    except requests.Timeout:
        raise ErrorRed(FALLO_DE_RED['tiempo'], motivo='tiempo') from None
    except requests.RequestException:
        raise ErrorRed(FALLO_DE_RED['red'], motivo='red') from None


def json_de(respuesta):
    try:
        datos = respuesta.json()
    except ValueError:
        return {}
    return datos if isinstance(datos, dict) else {}


def credenciales(red):
    """Credenciales de plataforma de la red (con el secreto en claro): solo para llamar a la red. En TikTok llevan
    además el entorno del par ('produccion' o 'sandbox'), que no es secreto."""
    from seguridad.conexiones import credenciales_de, credenciales_tiktok_oauth
    if red == 'tiktok':
        par = credenciales_tiktok_oauth()
        datos = {'client_id': par['client_id'], 'client_secret': par['client_secret'], 'entorno': par['entorno']}
    else:
        datos = credenciales_de(red)
    if not (datos.get('client_id') and datos.get('client_secret')):
        raise ErrorRed(SIN_CREDENCIALES, motivo='sin_credenciales')
    return datos


def url_retorno(red):
    """URL de retorno registrada en la consola de la red: base pública de la configuración + ruta fija."""
    from seguridad.conexiones import base_publica
    base = base_publica()
    if not base:
        raise ErrorRed('El sitio no tiene una dirección pública https configurada.', motivo='sin_base')
    return f'{base}/{red}/oauth/callback/'


def _clave_sesion(red):
    return f'oauth_red_{red}'


def iniciar(request, red, pkce):
    """(state, reto PKCE) nuevos para `red`. Reemplaza cualquier inicio anterior de la misma red."""
    state = secrets.token_urlsafe(32)
    verificador = secrets.token_urlsafe(64) if pkce else ''
    request.session[_clave_sesion(red)] = {
        'state': state, 'verificador': verificador, 'usuario': request.user.pk, 'creado': int(time.time()),
    }
    reto = ''
    if pkce:
        reto = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode('ascii')).digest()).rstrip(b'=').decode('ascii')
    return state, reto


def validar_vuelta(request, red, state):
    """Verificador PKCE ('' si la red no lo usa) si el `state` es el de este usuario y está vigente.

    El inicio guardado se consume siempre (un solo uso), también cuando no coincide.
    """
    guardado = request.session.pop(_clave_sesion(red), None)
    request.session.modified = True
    if not isinstance(guardado, dict) or not isinstance(state, str) or not state:
        raise ErrorRed(VUELTA_INVALIDA, motivo='state')
    if not secrets.compare_digest(str(guardado.get('state') or ''), state):
        raise ErrorRed(VUELTA_INVALIDA, motivo='state')
    if guardado.get('usuario') != request.user.pk:
        raise ErrorRed(VUELTA_INVALIDA, motivo='usuario')
    if time.time() - int(guardado.get('creado') or 0) > VIGENCIA_STATE_SEG:
        raise ErrorRed(VUELTA_INVALIDA, motivo='vencido')
    return str(guardado.get('verificador') or '')


def marcar_code(red, code):
    """True la primera vez que llega ese `code`; False si ya se usó (se guarda solo su huella)."""
    huella = hashlib.sha256(f'{red}:{code}'.encode('utf-8')).hexdigest()
    return estado_compartido.add(f'oauth_code:{huella}', 1, HUELLA_CODE_SEG)


def vencimiento(segundos):
    """Fecha de vencimiento a partir de `expires_in`, o None si no llega un número válido."""
    try:
        segundos = int(segundos)
    except (TypeError, ValueError):
        return None
    return timezone.now() + timedelta(seconds=max(0, segundos)) if segundos > 0 else None


def _session_id(red, cuenta_id):
    return f'{red}-{cuenta_id}'[:255]


def _del_equipo(usuario, sesion):
    from .permisos_sesion import equipo_de_sesion
    return usuario.pk in equipo_de_sesion(sesion)


def guardar_cuenta(request, red, cuenta, tokens):
    """Crea o actualiza la sesión de la cuenta externa y sus tokens cifrados. Devuelve la `SesionWhatsApp`.

    `cuenta`: {'id', 'nombre', 'usuario', 'datos'}; `tokens`: {'access_token', 'refresh_token', 'expires_in',
    'refresh_token_expires_in', 'scope'}. Una sesión activa de la misma cuenta solo se actualiza si el
    usuario es de su equipo (si no, `ErrorRed`). Una dada de baja solo la recupera su propio responsable: si era
    de otro dueño (también frente a un superusuario) se archiva (`archivar_sesion`) y se crea una sesión nueva,
    así el equipo nuevo no hereda su historial.
    """
    from core.funciones import log
    from .models import ConfigOAuthRed, SesionWhatsApp
    usuario = request.user
    session_id = _session_id(red, cuenta['id'])
    nombre = (cuenta.get('nombre') or NOMBRE_RED[red])[:150]
    with transaction.atomic():
        sesion = SesionWhatsApp.objects.select_for_update().filter(session_id=session_id).first()
        if sesion is not None and sesion.proveedor != red:
            raise ErrorRed(OTRO_EQUIPO, motivo='otro_proveedor')
        if sesion is not None and sesion.status and not _del_equipo(usuario, sesion):
            log(f'Conexión de {NOMBRE_RED[red]} rechazada: la cuenta (sesión {sesion.id}) es de otro equipo',
                request, 'change', obj=sesion.id)
            raise ErrorRed(OTRO_EQUIPO, motivo='otro_equipo')
        if sesion is not None and not sesion.status and sesion.usuario_id != usuario.pk:
            archivar_sesion(sesion)
            log(f'Cuenta de {NOMBRE_RED[red]}: la sesión {sesion.id}, dada de baja y de otro responsable, quedó '
                f'archivada con su historial; se crea una sesión nueva', request, 'change', obj=sesion.id)
            sesion = None
        nueva = sesion is None
        if nueva:
            sesion = SesionWhatsApp(session_id=session_id, proveedor=red, usuario=usuario)
        sesion.status = True
        sesion.activo = True
        sesion.nombre = nombre
        sesion.numero = (cuenta.get('usuario') or '')[:50]
        sesion.estado = 'conectado'
        sesion.save()
        config = ConfigOAuthRed.objects.filter(sesion=sesion).first() or ConfigOAuthRed(sesion=sesion)
        config.status = True
        config.red = red
        config.cuenta_id = str(cuenta['id'])[:150]
        config.cuenta_nombre = nombre[:200]
        config.cuenta_usuario = (cuenta.get('usuario') or '')[:150]
        config.datos = cuenta.get('datos') or {}
        if red == 'youtube' and isinstance(config.datos, dict):
            config.datos = {**config.datos, MARCA_CONSENTIMIENTO: timezone.now().isoformat(timespec='seconds')}
        if red == 'tiktok' and isinstance(config.datos, dict):
            config.datos = {**config.datos, **{marca: tokens[marca] for marca in (MARCA_ENTORNO, MARCA_CLAVE)
                                               if tokens.get(marca)}}
        aplicar_tokens(config, tokens)
        config.ultimo_error = ''
        config.ultima_sincronizacion = timezone.now()
        config.save()
    from .historial_publicaciones import cuenta_conectada
    cuenta_conectada(sesion)
    accion = 'conectada' if nueva else 'reconectada'
    log(f'Cuenta de {NOMBRE_RED[red]} {accion}: {nombre}', request, 'add' if nueva else 'change', obj=sesion.id)
    return sesion


def archivar_sesion(sesion):
    """Libera el identificador externo de una sesión dada de baja: su historial (contactos, configuración) se queda
    con ella y con su responsable, y la cuenta puede volver a conectarse como sesión nueva."""
    from .models import SesionWhatsApp
    archivada = f'archivada-{sesion.pk}-{sesion.session_id}'[:255]
    SesionWhatsApp.objects.filter(pk=sesion.pk, status=False).update(session_id=archivada)
    sesion.session_id = archivada


def aplicar_tokens(config, tokens):
    """Copia a `config` lo que devolvió la red. Un refresh token que no vuelve se conserva."""
    config.access_token = str(tokens.get('access_token') or '')
    if tokens.get('refresh_token'):
        config.refresh_token = str(tokens['refresh_token'])
        config.refresh_expira_en = vencimiento(tokens.get('refresh_token_expires_in'))
    config.token_expira_en = vencimiento(tokens.get('expires_in'))
    if tokens.get('scope'):
        config.scopes = ' '.join(str(tokens['scope']).replace(',', ' ').split())[:2000]


def _vigente(config, margen=MARGEN_RENOVAR_SEG):
    if not config.access_token:
        return False
    if config.token_expira_en is None:
        return True
    return config.token_expira_en - timezone.now() > timedelta(seconds=margen)


def marcar_error(config, mensaje, reconectar=False):
    """Guarda el último error (texto propio, sin secretos) y, si la red pidió reconectar, el estado de la sesión."""
    config.ultimo_error = (mensaje or '')[:LARGO_ERROR]
    config.save()
    if reconectar:
        sesion = config.sesion
        sesion.estado = 'desconectado'
        sesion.save()


def _datos_guardados(config):
    """`datos` tal como están en la base (otro proceso pudo sumar claves, como `retencion_desde`), o None."""
    from .models import ConfigOAuthRed
    if not getattr(config, 'pk', None):
        return None
    return ConfigOAuthRed.objects.filter(pk=config.pk).values_list('datos', flat=True).first()


def marcas_de_app(credenciales_red):
    """TikTok: {MARCA_ENTORNO, MARCA_CLAVE} del par con el que se canjeó o renovó, o {} si no se sabe el entorno o la
    clave (nunca se anota un entorno por defecto)."""
    entorno = str(credenciales_red.get('entorno') or '')
    clave = str(credenciales_red.get('client_id') or '')
    if entorno not in ('produccion', 'sandbox') or len(clave) < 8:
        return {}
    return {MARCA_ENTORNO: entorno, MARCA_CLAVE: clave[-4:]}


def _anotar_renovacion(config, marcas=None):
    """YouTube y TikTok: suma a `datos` la fecha de esta renovación (`MARCA_RENOVACION`) y, en TikTok, el entorno y la
    clave del par con el que se renovó (`marcas_de_app`; si no se saben, quita los de antes), sobre lo último guardado
    en la base, para no pisar lo que otro proceso escribió. La
    lectura va en su propio punto de guardado: si falla (un `DatabaseError` en PostgreSQL deja abortada la transacción),
    no rompe la transacción de la petición (`ATOMIC_REQUESTS`) y el token renovado se guarda igual. Nunca impide
    guardar el token renovado: si algo falla, no se anota."""
    try:
        en_memoria = config.datos if isinstance(config.datos, dict) else {}
        with transaction.atomic():
            guardados = _datos_guardados(config)
        actuales = {**en_memoria, **(guardados if isinstance(guardados, dict) else {})}
        if marcas is not None:
            actuales = {k: v for k, v in actuales.items() if k not in (MARCA_ENTORNO, MARCA_CLAVE)}
        config.datos = {**actuales, **(marcas or {}), MARCA_RENOVACION: timezone.now().isoformat(timespec='seconds')}
    except Exception as ex:
        logger.warning('cuentas_oauth: no se pudo anotar la fecha de renovación (%s)', type(ex).__name__)


def token_vigente(config):
    """Token de acceso listo para usar; lo renueva si vence en menos de `MARGEN_RENOVAR_SEG`.

    Escribe en la base: llamarlo en el hilo de la petición, nunca dentro de los hilos de consulta. Guarda los tokens
    renovados y, solo cuando la red los rechaza para siempre (no hay token de renovación y el de acceso venció, o la
    renovación responde `invalid_grant`/401: `ErrorRed.reconectar`), guarda el error y deja la sesión en
    'desconectado'. Un fallo pasajero (tiempo, red caída, 429, 5xx, candado de otra renovación) lanza `ErrorRed` sin
    marcar nada. Lo usa también «Comprobar» de Conexiones de la plataforma (`seguridad/permisos_redes.py`).
    """
    if _vigente(config):
        return config.access_token
    if not config.refresh_token:
        if config.access_token and _vigente(config, margen=0):
            return config.access_token
        marcar_error(config, RECONECTAR, reconectar=True)
        raise ErrorRed(RECONECTAR, motivo='sin_refresh', reconectar=True)
    candado = f'oauth_renovar:{config.pk}'
    if not estado_compartido.add(candado, 1, CANDADO_RENOVAR_SEG):
        config.refresh_from_db()
        if _vigente(config, margen=0):
            return config.access_token
        raise ErrorRed('Se está renovando el acceso a la cuenta. Vuelve a intentarlo en unos segundos.',
                       motivo='renovando')
    try:
        red = config.red
        try:
            par = credenciales(red)
            tokens = modulo(red, 'oauth').renovar(par, config.refresh_token)
        except ErrorRed as error:
            if error.reconectar:
                marcar_error(config, RECONECTAR, reconectar=True)
            raise
        aplicar_tokens(config, tokens)
        if red in ('youtube', 'tiktok'):
            _anotar_renovacion(config, marcas_de_app(par) if red == 'tiktok' else None)
        config.ultimo_error = ''
        config.save()
        return config.access_token
    finally:
        estado_compartido.delete(candado)


def _borrar_datos_youtube(sesion, motivo, request=None):
    """Borra lo guardado de YouTube de la cuenta (`youtube/retencion.py`) en su propio punto de guardado. Nunca rompe a
    quien la llama: si falla, la cuenta ya quedó dada de baja y el cron de retención lo borra la noche siguiente."""
    try:
        from youtube.retencion import borrar_de_cuenta
        with transaction.atomic():
            return borrar_de_cuenta(sesion, motivo, request)
    except Exception as ex:
        logger.warning('No se pudieron borrar los datos de YouTube de la cuenta %s (%s)', sesion.pk, type(ex).__name__)
        return {}


def desconectar(request, sesion):
    """Revoca el acceso ante la red (si la red lo permite), borra los tokens y da de baja la sesión.

    La baja es lógica (`status=False`): la cuenta deja de verse y su responsable puede volver a conectarla.
    En YouTube además borra en el momento lo guardado de la cuenta (publicaciones, cifras, series, importaciones y
    cachés, `youtube/retencion.py`) y el nombre del canal (Developer Policies III.E.4). Es el único borrado inmediato:
    un `invalid_grant` de Google solo deja la cuenta «Hay que reconectarla» y la retención la borra si pasan 30 días
    sin una comprobación correcta.
    Devuelve True si la red confirmó la revocación.
    """
    from core.funciones import log
    config = getattr(sesion, 'config_oauth', None)
    revocada = False
    if config is not None and (config.refresh_token or config.access_token):
        try:
            token = (config.access_token or config.refresh_token) if config.red == 'tiktok' else (
                config.refresh_token or config.access_token)
            revocada = bool(modulo(config.red, 'oauth').revocar(credenciales(config.red), token))
        except ErrorRed as error:
            logger.info('Revocación de %s no confirmada (%s)', config.red, error.motivo or 'error')
    if config is not None:
        config.access_token = ''
        config.refresh_token = ''
        config.token_expira_en = None
        config.refresh_expira_en = None
        config.scopes = ''
        config.datos = {}
        config.ultimo_error = ''
        config.save()
    if sesion.proveedor == 'youtube':
        if config is not None:
            config.cuenta_nombre = ''
            config.cuenta_usuario = ''
            config.save()
        sesion.nombre = NOMBRE_RED['youtube']
        sesion.numero = ''
    sesion.estado = 'desconectado'
    sesion.activo = False
    sesion.status = False
    sesion.save()
    if sesion.proveedor == 'youtube':
        _borrar_datos_youtube(sesion, 'desconectada por el usuario', request)
    red = NOMBRE_RED.get(sesion.proveedor, sesion.proveedor)
    log(f'Cuenta de {red} desconectada ({"acceso revocado" if revocada else "sin confirmación de la red"})',
        request, 'delete', obj=sesion.id)
    return revocada


def cuentas_del_equipo(usuario, red):
    """Cuentas de `red` del equipo del usuario: dueño o miembro activo (pausadas incluidas).

    También para el superusuario: en el perfil normal ve las cuentas de su equipo, como en la bandeja.
    """
    from .models import SesionWhatsApp
    from .permisos_sesion import sesiones_del_usuario
    qs = SesionWhatsApp.objects.filter(status=True, proveedor=red, pk__in=sesiones_del_usuario(usuario))
    return qs.select_related('config_oauth', 'usuario').order_by('nombre', 'id')


def cuenta_del_equipo(usuario, red, pk):
    """Una cuenta de `red` del equipo del usuario, o None (igual si no existe que si es de otro equipo)."""
    try:
        pk = int(pk)
    except (TypeError, ValueError):
        return None
    if pk <= 0 or pk > 2 ** 31 - 1:
        return None
    return cuentas_del_equipo(usuario, red).filter(pk=pk).first()


def puede_administrar(usuario, sesion):
    """Desconectar o reconectar: el responsable de la cuenta, un supervisor de ella o `ve_todo` (perfil Administrador)."""
    from .permisos_sesion import ve_todo
    if ve_todo(usuario):
        return True
    return sesion.usuario_id == usuario.pk or sesion.es_supervisor(usuario)


def estado_conexion(red, usuario, rutas):
    """Botón de conexión de la red para este usuario.

    {'accion': 'conectar' | 'sin_permiso' | 'falta_configurar', 'texto', 'url', 'aviso'}.
    Conectar exige poder abrir la pantalla de cuentas de la red. Sin credenciales de plataforma
    (`red_disponible`), el administrador de la plataforma ve "Falta configurar" con el enlace a
    Conexiones de la plataforma y el resto sigue viendo "Conectar" (o "Sin acceso" sin permiso): si pulsa
    conectar, `oauth_inicio` le muestra el error de credenciales.
    """
    from seguridad.conexiones import red_disponible
    from seguridad.perfiles import es_administrador_plataforma
    from .bandeja import puede_abrir
    if not red_disponible(red) and es_administrador_plataforma(usuario):
        return {'accion': 'falta_configurar', 'texto': 'Falta configurar',
                'url': f'{URL_CONEXIONES}?red={red}&sub=credenciales',
                'aviso': 'Carga las credenciales de la app en Conexiones de la plataforma.'}
    if puede_abrir(rutas, f'/whatsapp/sesiones/{red}/'):
        return {'accion': 'conectar', 'texto': 'Conectar', 'url': f'/{red}/oauth/inicio/', 'aviso': ''}
    return {'accion': 'sin_permiso', 'texto': 'Sin acceso', 'url': '',
            'aviso': 'Pide al responsable de tu equipo que la conecte.'}


def enlaces_de_captacion(usuario):
    """Enlaces de captación (wa.me con código, `EnlaceCrecimiento`) activos de las cuentas de WhatsApp del usuario.

    Es la atribución que ya existe sin permisos nuevos: pegado al final de un video o de una publicación, cada
    persona que escribe por WhatsApp desde ese enlace queda contada como lead suyo (`UsoEnlaceCrecimiento`). Mismo
    alcance que la pantalla de enlaces (`/whatsapp/enlaces/`: cuentas de las que el usuario es responsable).
    """
    from .models import EnlaceCrecimiento
    filas = (EnlaceCrecimiento.objects.filter(status=True, activo=True, sesion__status=True, sesion__usuario=usuario)
             .select_related('sesion').order_by('nombre', 'id'))
    enlaces = []
    for enlace in filas:
        url = enlace.url_whatsapp()
        if url.startswith('https://wa.me/') and not url.startswith('https://wa.me/?'):
            enlaces.append({'id': enlace.pk, 'nombre': enlace.nombre, 'url': url})
    return enlaces


def enlace_elegido(usuario, valor):
    """El enlace de captación pedido si es del usuario; None si no se pidió o no es suyo."""
    valor = str(valor or '').strip()
    if not valor:
        return None
    return next((enlace for enlace in enlaces_de_captacion(usuario) if str(enlace['id']) == valor), None)
