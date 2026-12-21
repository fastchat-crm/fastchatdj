"""Conexión verificada: qué funciones de una cuenta de Facebook o Instagram tienen hoy su permiso de Meta.

`permisos_de_cuenta(sesion)` pregunta a Meta los permisos del token con `diagnostico_social.scopes_del_token`
(`debug_token` con el App Token: `/me/permissions` no sirve para un token de página) y devuelve, por función
(Responder mensajes, Comentarios, Publicar, Historias), si está lista o qué permiso falta activar. El resultado se
guarda en la caché `CACHE_SEGUNDOS` (los fallos, `CACHE_FALLO_SEGUNDOS`); la llave lleva el id de la cuenta y una
huella del token, así que una cuenta reconectada con otro token se vuelve a consultar. `permisos_en_cache(sesion)`
solo lee la caché: la pantalla Conectar redes la usa al pintar las tarjetas, sin llamar a Meta en cada carga.

Instagram Login (`ConfigInstagram.via='instagram'`): el token es de la app de Instagram y `debug_token` no lo
inspecciona. Los permisos son los que Instagram concedió al conectar (`ConfigInstagram.permisos`, ver
`diagnostico_social.permisos_guardados`), sin llamar a la red, y se comparan con `FUNCIONES['instagram_login']`.

Fallo seguro: si Meta no responde, falta la app de Meta de la plataforma o no devuelve permisos, cada función queda
"No se pudo verificar", nunca "Listo". El texto de un fallo es fijo: el error crudo de `requests` puede traer la URL
con el token y nunca se muestra, se guarda ni se registra. En la caché solo van los nombres de los permisos.
"""
import hashlib
import logging

from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

CACHE_SEGUNDOS = 10 * 60
CACHE_FALLO_SEGUNDOS = 60
ESPERA_MINIMA_SEGUNDOS = 15
LISTO, FALTA, SIN_VERIFICAR = 'listo', 'falta', 'sin_verificar'
RED_DE_PROVEEDOR = {'messenger': 'facebook', 'instagram': 'instagram'}
FUNCIONES = {
    'facebook': (
        ('mensajes', 'Responder mensajes', ('pages_messaging',)),
        ('comentarios', 'Comentarios', ('pages_read_user_content', 'pages_manage_engagement')),
        ('publicar', 'Publicar', ('pages_manage_posts', 'pages_read_engagement')),
        ('historias', 'Historias', ('pages_manage_posts', 'pages_read_engagement', 'pages_show_list')),
    ),
    'instagram': (
        ('mensajes', 'Responder mensajes', ('instagram_manage_messages',)),
        ('comentarios', 'Comentarios', ('instagram_manage_comments',)),
        ('publicar', 'Publicar', ('instagram_basic', 'instagram_content_publish')),
        ('historias', 'Historias', ('instagram_basic', 'instagram_content_publish')),
    ),
    'instagram_login': (
        ('mensajes', 'Responder mensajes', ('instagram_business_manage_messages',)),
        ('comentarios', 'Comentarios', ('instagram_business_manage_comments',)),
        ('publicar', 'Publicar', ('instagram_business_basic', 'instagram_business_content_publish')),
        ('historias', 'Historias', ('instagram_business_basic', 'instagram_business_content_publish')),
    ),
}
SIN_APP_META = 'No se pudo verificar: la plataforma todavía no tiene configurada su app de Meta.'
SIN_RESPUESTA = 'No se pudo verificar: Meta no respondió. Prueba de nuevo en unos minutos.'
SIN_TOKEN = 'No se pudo verificar: la cuenta no tiene guardada su conexión con Meta.'
SIN_PERMISOS = 'No se pudo verificar: Meta no devolvió los permisos de esta cuenta.'
COMO_ACTIVAR = ('Después de activar un permiso en Meta, genera un token nuevo y pégalo en la cuenta desde Gestionar: '
                'el token anterior no recibe el permiso.')
COMO_ACTIVAR_INSTAGRAM = ('Vuelve a conectar la cuenta con «Conectar con Instagram» y acepta todos los permisos: el '
                          'token anterior no recibe el permiso.')
SIN_PERMISOS_INSTAGRAM = ('No se pudo verificar: la cuenta no tiene guardados los permisos que Instagram concedió al '
                          'conectarla. Vuelve a conectarla con «Conectar con Instagram».')


def red_de(sesion):
    """'facebook' o 'instagram' según la cuenta, o '' si no es de Meta por token."""
    return RED_DE_PROVEEDOR.get(getattr(sesion, 'proveedor', ''), '')


def _config(sesion):
    return getattr(sesion, 'config_instagram' if sesion.proveedor == 'instagram' else 'config_messenger', None)


def _token(sesion):
    return (getattr(_config(sesion), 'access_token', '') or '').strip()


def _tabla(sesion, red):
    """Clave de `FUNCIONES`: 'instagram_login' para una cuenta conectada con Instagram Login; si no, la red."""
    from .diagnostico_social import es_login_instagram
    return 'instagram_login' if red == 'instagram' and es_login_instagram(_config(sesion)) else red


def _llave(sesion, token):
    huella = hashlib.sha256(token.encode('utf-8')).hexdigest()[:16] if token else 'sin-token'
    return f'permisos_cuenta:{sesion.pk}:{huella}'


def _consultar(token, config=None):
    """(permisos, texto_de_fallo). El texto de fallo es siempre una de las frases fijas de arriba. Con Instagram Login,
    los permisos guardados al conectar (sin llamar a la red)."""
    if not token:
        return None, SIN_TOKEN
    from .diagnostico_social import es_login_instagram, permisos_guardados
    if es_login_instagram(config):
        permisos = permisos_guardados(config)
        return (sorted(set(permisos)), '') if permisos else (None, SIN_PERMISOS_INSTAGRAM)
    from .diagnostico_social import scopes_del_token
    try:
        permisos, error = scopes_del_token(token)
    except Exception:
        logger.warning('Conexión verificada: no se pudieron leer los permisos de una cuenta')
        return None, SIN_RESPUESTA
    if error:
        logger.info('Conexión verificada: Meta no devolvió los permisos de una cuenta')
        return None, SIN_APP_META if error.startswith('Faltan App ID') else SIN_RESPUESTA
    if not permisos:
        return None, SIN_PERMISOS
    return sorted({str(p) for p in permisos}), ''


def _enlace_meta():
    from meta.credenciales import get_meta_app_credentials
    from seguridad.conexiones_consola import enlace_consola
    try:
        app_id, _secreto = get_meta_app_credentials()
    except Exception:
        app_id = ''
    return enlace_consola('meta', 'acceso_avanzado', app_id)


def _presentar(red, guardado, tabla=None):
    permisos = guardado.get('permisos')
    verificado = permisos is not None
    tabla = tabla or red
    funciones = []
    for clave, etiqueta, requeridos in FUNCIONES[tabla]:
        faltan = [p for p in requeridos if p not in permisos] if verificado else []
        estado = SIN_VERIFICAR if not verificado else (FALTA if faltan else LISTO)
        texto = {LISTO: 'Listo', FALTA: 'Falta activar: ' + ', '.join(faltan),
                 SIN_VERIFICAR: 'No se pudo verificar'}[estado]
        funciones.append({'clave': clave, 'etiqueta': etiqueta, 'estado': estado, 'faltan': faltan,
                          'requeridos': list(requeridos), 'texto': texto})
    hay_faltantes = any(f['estado'] == FALTA for f in funciones)
    funciona = ('no' if hay_faltantes else 'si') if verificado else 'sin_comprobar'
    return {'red': red, 'verificado': verificado, 'funciones': funciones, 'hay_faltantes': hay_faltantes,
            'funciona': funciona,
            'fallo': guardado.get('fallo', ''), 'en': guardado.get('en'),
            'como_activar': (COMO_ACTIVAR_INSTAGRAM if tabla == 'instagram_login' else COMO_ACTIVAR) if hay_faltantes else '',
            'enlace': _enlace_meta() if hay_faltantes and tabla != 'instagram_login' else None}


def permisos_en_cache(sesion):
    """Lo último que se supo de la cuenta sin llamar a Meta, o None si no hay nada vigente."""
    red = red_de(sesion)
    if not red:
        return None
    try:
        guardado = cache.get(_llave(sesion, _token(sesion)))
    except Exception:
        return None
    return _presentar(red, guardado, _tabla(sesion, red)) if guardado else None


def _tomar_freno(sesion):
    """Cerrojo propio por cuenta (`cache.add`): True si pasaron ESPERA_MINIMA_SEGUNDOS desde la última consulta a
    Meta de esa cuenta, con cualquier token. Si la caché falla, no frena."""
    try:
        return bool(cache.add(f'permisos_cuenta:freno:{sesion.pk}', 1, ESPERA_MINIMA_SEGUNDOS))
    except Exception:
        return True


def permisos_de_cuenta(sesion, forzar=False):
    """Permisos por función de la cuenta. Usa la caché si está vigente; con `forzar`, vuelve a preguntar a Meta salvo
    que el freno de la cuenta (`_tomar_freno`) siga puesto y haya un resultado guardado. None si la cuenta no es de
    Facebook ni Instagram."""
    red = red_de(sesion)
    if not red:
        return None
    token = _token(sesion)
    llave = _llave(sesion, token)
    try:
        guardado = cache.get(llave)
    except Exception:
        guardado = None
    tabla = _tabla(sesion, red)
    if guardado and not forzar:
        return _presentar(red, guardado, tabla)
    if not _tomar_freno(sesion) and guardado:
        return _presentar(red, guardado, tabla)
    permisos, fallo = _consultar(token, _config(sesion))
    guardado = {'permisos': permisos, 'fallo': fallo, 'en': timezone.now()}
    try:
        cache.set(llave, guardado, CACHE_SEGUNDOS if permisos is not None else CACHE_FALLO_SEGUNDOS)
    except Exception:
        logger.warning('Conexión verificada: no se pudo guardar en la caché el resultado de la cuenta %s', sesion.pk)
    return _presentar(red, guardado, tabla)


def permisos_para(sesion, clave):
    """(permisos, verificado) de la función `clave`: los que faltan si Meta respondió y falta alguno; si no, todos los
    que esa función necesita. Lo usa el Planificador para decir qué permiso falta cuando Meta rechaza por permisos."""
    red = red_de(sesion)
    requeridos = next((r for c, _e, r in FUNCIONES.get(_tabla(sesion, red), ()) if c == clave), ())
    try:
        estado = permisos_de_cuenta(sesion, forzar=True)
    except Exception:
        logger.warning('Conexión verificada: falló la consulta de permisos de la cuenta %s', getattr(sesion, 'pk', None))
        estado = None
    funcion = next((f for f in (estado or {}).get('funciones', ()) if f['clave'] == clave), None)
    if funcion and funcion['faltan']:
        return list(funcion['faltan']), True
    return list(requeridos), False
