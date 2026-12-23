"""Traductor único de los errores de acceso (token) de Meta a un texto fijo, claro y en español.

Graph responde `OAuthException` con `code` 190 cuando el token de una cuenta ya no sirve; `error_subcode` dice por qué
(https://developers.facebook.com/docs/graph-api/guides/error-handling). Este módulo convierte ese error, venga como dict
(`{'code', 'error_subcode', 'message', 'fbtrace_id'}`), como `{'error': {...}}` o como el texto JSON de la respuesta, en
una frase propia con el código entre paréntesis para soporte ("(código 190/464)"). Nunca devuelve el dict, el `message`
de Meta ni el `fbtrace_id`.

- `texto_error_token(error)`: la frase si es un error de acceso; '' si no lo es.
- `texto_error_graph(error, generico)`: la frase de acceso o, para cualquier otro error, `generico` con el código.
- `pide_reconexion(error)`: True solo con el código 190 (el token quedó inservible).
- `marcar_reconexion(sesion, error)`: con 190, pasa una cuenta de Facebook o Instagram de 'conectado' a
  'desconectado' (sin migración: el estado que ya usan LinkedIn, YouTube y TikTok cuando la red pide reconectar) y
  deja una marca en `whatsapp.estado_compartido` con la huella del token rechazado.
- `reactivar_si_responde(sesion)`: la vuelta. Si Graph acaba de responder bien con el token de una cuenta que esta
  regla dejó en 'desconectado' (marca presente y misma huella de token), la devuelve a 'conectado'. Sin marca (Redis
  la perdió o la desconexión vino de otro lado) no hace nada: la cuenta espera "Volver a conectar".
- `url_reconectar(sesion, usuario=None)`: el flujo "Conectar con Facebook" que corresponde a la cuenta. Una cuenta de
  Instagram conectada con Instagram Login (`via='instagram'`) vuelve por `/instagram/oauth/inicio/` solo si `usuario`
  puede usar ese flujo (`instagram.login_instagram.disponible_para`: hoy el superusuario); una conectada con el inicio
  unificado (`via='unificado'`) vuelve por `/instagram/unificado/oauth/inicio/` si `usuario` puede usarlo
  (`instagram.funciones_unificado.disponible_para`); si no, la de Facebook.

Los textos se traducen al llamar (`gettext`), así siguen el idioma de la vista (`seguridad.idioma.con_idioma`); sus
msgid viven en `whatsapp/locale/en/LC_MESSAGES/django.po`. Pruebas: `meta/test_errores_token.py`.
"""
import hashlib
import json
import logging

from django.utils.translation import gettext

logger = logging.getLogger(__name__)

CODIGO_TOKEN = 190
CODIGOS_ACCESO = (102, CODIGO_TOKEN)
PROVEEDORES_RECONEXION = ('messenger', 'instagram')
CONFIG_DE_PROVEEDOR = {'messenger': 'config_messenger', 'instagram': 'config_instagram'}
CLAVE_MARCA = 'meta:desconectada_por_token:{}'
TTL_MARCA = 30 * 24 * 3600
URL_RECONECTAR = {
    'messenger': '/facebook/oauth/inicio/?desde=facebook',
    'instagram': '/facebook/oauth/inicio/?desde=instagram',
}
URL_RECONECTAR_INSTAGRAM_LOGIN = '/instagram/oauth/inicio/'
TEXTOS_SUBCODIGO = {
    458: ('Quien conectó esta cuenta quitó el acceso de la aplicación en Facebook. Vuelve a conectar la cuenta y '
          'acepta los permisos.'),
    459: ('Facebook pide un control de seguridad a quien conectó esta cuenta. Entra a facebook.com, completa la '
          'verificación y vuelve a conectar la cuenta.'),
    460: ('Quien conectó esta cuenta cambió su contraseña de Facebook y el acceso guardado dejó de valer. Vuelve a '
          'conectar la cuenta.'),
    463: 'El acceso guardado de esta cuenta venció. Vuelve a conectar la cuenta.',
    464: ('Facebook no acepta la sesión de quien conectó esta cuenta: su perfil de Facebook no está confirmado o está '
          'en revisión. Confírmalo en facebook.com y vuelve a conectar la cuenta.'),
    467: ('Facebook ya no acepta el acceso guardado de esta cuenta: se cerró la sesión o se quitó el permiso. Vuelve '
          'a conectar la cuenta.'),
}
TEXTO_TOKEN = 'Facebook rechazó el acceso guardado de esta cuenta. Vuelve a conectar la cuenta.'
TEXTO_SESION = 'La sesión con Facebook de esta cuenta ya no es válida. Vuelve a conectar la cuenta.'


def _entero(valor):
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        return valor
    texto = str(valor or '').strip()
    return int(texto) if texto.isascii() and texto.isdigit() and len(texto) <= 12 else None


def datos_error(error):
    """(código, subcódigo) de un error de Graph; (None, None) si no se reconoce. Acepta el dict del error, el dict
    `{'error': {...}}` o el texto JSON de la respuesta."""
    if isinstance(error, (str, bytes)):
        try:
            error = json.loads(error)
        except (TypeError, ValueError):
            return None, None
    if isinstance(error, dict) and isinstance(error.get('error'), dict):
        error = error['error']
    if not isinstance(error, dict):
        return None, None
    return _entero(error.get('code')), _entero(error.get('error_subcode'))


def _con_codigo(texto, codigo, subcodigo):
    if codigo is None:
        return texto
    referencia = f'{codigo}/{subcodigo}' if subcodigo is not None else str(codigo)
    return f"{texto} {gettext('(código %(codigo)s)') % {'codigo': referencia}}"


def es_error_token(error):
    return datos_error(error)[0] in CODIGOS_ACCESO


def pide_reconexion(error):
    return datos_error(error)[0] == CODIGO_TOKEN


def texto_error_token(error):
    """Frase fija para un error de acceso de Meta (código 190 con su subcódigo, o 102); '' si no es de acceso."""
    codigo, subcodigo = datos_error(error)
    if codigo not in CODIGOS_ACCESO:
        return ''
    if codigo == CODIGO_TOKEN:
        texto = gettext(TEXTOS_SUBCODIGO.get(subcodigo, TEXTO_TOKEN))
    else:
        texto = gettext(TEXTO_SESION)
    return _con_codigo(texto, codigo, subcodigo)


def texto_error_graph(error, generico):
    """La frase de acceso si el error es de token; si no, `generico` (ya traducido) con el código de Meta."""
    texto = texto_error_token(error)
    if texto:
        return texto
    codigo, subcodigo = datos_error(error)
    return _con_codigo(generico, codigo, subcodigo)


def url_reconectar(sesion, usuario=None):
    proveedor = getattr(sesion, 'proveedor', '')
    if proveedor == 'instagram' and usuario is not None:
        config = getattr(sesion, 'config_instagram', None)
        if getattr(config, 'via', '') == 'unificado':
            from instagram.funciones_unificado import URL_INICIO, disponible_para as unificado_disponible
            if unificado_disponible(usuario):
                return URL_INICIO
        if getattr(config, 'via', '') == 'instagram':
            from instagram.login_instagram import disponible_para
            if disponible_para(usuario):
                return URL_RECONECTAR_INSTAGRAM_LOGIN
    return URL_RECONECTAR.get(proveedor, '')


def _huella_token(sesion):
    """Huella corta (sha256) del token guardado de la cuenta, para no guardar ni comparar el token en sí."""
    try:
        config = getattr(sesion, CONFIG_DE_PROVEEDOR.get(getattr(sesion, 'proveedor', ''), ''), None)
    except Exception:
        config = None
    token = (getattr(config, 'access_token', '') or '').strip()
    return hashlib.sha256(token.encode('utf-8')).hexdigest()[:16] if token else ''


def marcar_reconexion(sesion, error):
    """Con código 190, deja la cuenta de Facebook o Instagram en 'desconectado' si estaba 'conectado' y guarda la
    marca de que fue esta regla. Devuelve True si cambió. Un UPDATE condicionado, sin `save()`: no toca otros campos
    ni pisa un cambio hecho a la vez."""
    if not pide_reconexion(error) or getattr(sesion, 'proveedor', '') not in PROVEEDORES_RECONEXION:
        return False
    from whatsapp import estado_compartido
    from whatsapp.models import SesionWhatsApp
    cambiadas = SesionWhatsApp.objects.filter(pk=sesion.pk, estado='conectado').update(estado='desconectado')
    if cambiadas:
        sesion.estado = 'desconectado'
        codigo, subcodigo = datos_error(error)
        estado_compartido.set(CLAVE_MARCA.format(sesion.pk), {'huella': _huella_token(sesion), 'subcodigo': subcodigo},
                              ttl=TTL_MARCA)
        logger.info('Meta rechazó el token de la cuenta %s (código %s/%s): queda para volver a conectar',
                    sesion.pk, codigo, subcodigo)
    return bool(cambiadas)


def reactivar_si_responde(sesion):
    """Llamar después de una respuesta correcta de Graph con el token de `sesion`. Devuelve True si la cuenta volvió a
    'conectado': solo Facebook o Instagram, solo desde 'desconectado', solo con la marca de `marcar_reconexion` y solo
    si el token es el mismo que Meta rechazó (con otro token la cuenta ya pasó por "Conectar con Facebook")."""
    if getattr(sesion, 'proveedor', '') not in PROVEEDORES_RECONEXION or getattr(sesion, 'estado', '') != 'desconectado':
        return False
    from django.utils import timezone

    from whatsapp import estado_compartido
    from whatsapp.models import SesionWhatsApp
    clave = CLAVE_MARCA.format(sesion.pk)
    marca = estado_compartido.get(clave)
    huella = _huella_token(sesion)
    if not isinstance(marca, dict) or not huella or marca.get('huella') != huella:
        return False
    cambiadas = (SesionWhatsApp.objects.filter(pk=sesion.pk, estado='desconectado')
                 .update(estado='conectado', ultima_conexion=timezone.now()))
    estado_compartido.delete(clave)
    if cambiadas:
        sesion.estado = 'conectado'
        logger.info('Meta volvió a aceptar el token de la cuenta %s (subcódigo %s): vuelve a conectado',
                    sesion.pk, marca.get('subcodigo'))
    return bool(cambiadas)
