"""Validar los permisos de Meta uno por uno, antes de pedir la aprobación (pestaña Meta › Permisos).

Pedido del dueño (2026-12-06): "debería tener para validar uno por uno por si acaso y antes de pedir la aprobación, y
botón de ir a validar a Meta directamente esa opción". Meta exige al menos una llamada correcta con cada permiso en los
30 días previos a pedir el Acceso avanzado (https://developers.facebook.com/docs/app-review/submission-guide/): el botón
"Request advanced access" queda gris hasta que Meta registra esa llamada, lo que puede tardar hasta dos días.

- `validar(nombre)` hace la llamada de LECTURA que la plataforma ya usa para ese permiso, con el token de una cuenta
  conectada (primero una de la administración) o con el System User Token de Credenciales. Solo `requests.get`, con
  tiempo máximo corto y sin redirecciones; nunca publica, envía ni cambia nada en Meta.
- Tres permisos solo se usan escribiendo (`SOLO_ESCRIBIENDO`): no se llama a Meta; se dice qué vio MensajerIA y que la
  prueba completa se hace en la cuenta de prueba. `ads_management` es del token del píxel y aquí no se prueba.
- El resultado (sin tokens ni el texto de error de Meta, solo código y subcódigo) se guarda por permiso en
  `conexion_meta_validaciones` (ParametroSistema, sin migración). Las lecturas de la base van antes de llamar a Meta y
  el guardado al final, en un `transaction.atomic()` corto: la vista no abre una transacción para esta acción.
- `agregar(pm, filas, app_id)` suma a cada fila de la pestaña Permisos la última validación y el enlace a App Review.
- Un error de permisos o de acceso suma a quién le toca arreglarlo y el siguiente paso, del traductor único
  `seguridad/fallos_permisos.traducir`; el resultado guarda también quién validó.
Documentación: .ai/docs/conexiones_plataforma.md § 10 septies.
"""
import json
import logging
import re
from datetime import datetime

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

LLAVE = 'conexion_meta_validaciones'
TIEMPO_MAXIMO = (3.05, 5)
FUNCIONA, NO_SE_PUDO, ERROR, SOLO_ESCRIBIENDO, NO_SE_PRUEBA = (
    'funciona', 'no_se_pudo', 'error', 'solo_escribiendo', 'no_se_prueba')
TITULO = {FUNCIONA: 'Funciona', NO_SE_PUDO: 'No se pudo probar', ERROR: 'Error de Meta',
          SOLO_ESCRIBIENDO: 'Se prueba escribiendo', NO_SE_PRUEBA: 'No se prueba aquí'}
EN_APP = {'aprobado': 'Aprobado', 'sin_aprobar': 'Sin aprobar', 'sin_comprobar': 'No se pudo leer'}
SIN_LEER = 'Sin leer todavía'
FRENO_SEG = 3
PROVEEDOR = {'whatsapp': 'meta', 'anuncios': 'meta', 'facebook': 'messenger', 'instagram': 'instagram'}
CONFIG = {'meta': 'config_meta', 'messenger': 'config_messenger', 'instagram': 'config_instagram'}
FALTA_CUENTA = {
    'whatsapp': 'no hay ningún número de WhatsApp API conectado con su token y el id de su cuenta de WhatsApp '
                'Business. Conecta uno en Sesiones.',
    'anuncios': 'ningún número de WhatsApp API conectado tiene una cuenta publicitaria (act_…) configurada.',
    'facebook': 'no hay ninguna página de Facebook conectada. Conecta una en Sesiones.',
    'instagram': 'no hay ninguna cuenta de Instagram conectada. Conecta una en Sesiones.',
    'sistema': 'falta el System User Token en Meta › Credenciales.',
    'negocio': 'faltan el Business Manager ID o el System User Token en Meta › Credenciales.',
}
FALLO_RED = {'tiempo': 'Meta no respondió a tiempo. Vuelve a probar en unos minutos.',
             'red': 'No se pudo conectar con Meta. Revisa la salida a internet del servidor.'}
PRUEBA_COMPLETA = ('La prueba completa se hace en la cuenta de prueba de la app (un usuario con rol en la app o el '
                   'Graph API Explorer).')


def _una(ruta, parametros):
    def prueba(cuenta, leer):
        return leer(ruta.format(**cuenta), parametros)
    return prueba


def _dos(ruta_lista, parametros_lista, ruta_detalle, parametros_detalle, vacio):
    """Lee el primer elemento de una lista y después su detalle. Si la lista está vacía: (None, motivo)."""
    def prueba(cuenta, leer):
        cuerpo, fallo = leer(ruta_lista.format(**cuenta), parametros_lista)
        if fallo:
            return cuerpo, fallo
        primero = next((f for f in (cuerpo.get('data') or []) if isinstance(f, dict) and f.get('id')), None)
        if not primero or not re.fullmatch(r'[0-9_]{3,60}', str(primero['id'])):
            return None, 'vacio:' + vacio
        return leer(ruta_detalle.format(id=primero['id']), parametros_detalle)
    return prueba


PRUEBAS = {
    'whatsapp_business_management': (
        'whatsapp', 'leer los números de la cuenta de WhatsApp Business',
        _una('/{waba_id}/phone_numbers', {'fields': 'id', 'limit': 1})),
    'business_management': (
        'negocio', 'leer el portafolio comercial con el usuario del sistema',
        _una('/{business_id}', {'fields': 'id,name'})),
    'pages_show_list': (
        'sistema', 'listar las páginas que ve el usuario del sistema',
        _una('/me/accounts', {'fields': 'id', 'limit': 1})),
    'pages_messaging': (
        'facebook', 'leer las conversaciones de Messenger de la página',
        _una('/{page_id}/conversations', {'fields': 'id', 'limit': 1})),
    'pages_read_engagement': (
        'facebook', 'leer las publicaciones de la página',
        _una('/{page_id}/posts', {'fields': 'id', 'limit': 1})),
    'pages_read_user_content': (
        'facebook', 'leer los comentarios de la última publicación de la página',
        _dos('/{page_id}/posts', {'fields': 'id', 'limit': 1}, '/{id}/comments', {'fields': 'id', 'limit': 1},
             'la página no tiene publicaciones para leer sus comentarios.')),
    'pages_manage_metadata': (
        'facebook', 'leer a qué apps está suscrita la página',
        _una('/{page_id}/subscribed_apps', {})),
    'read_insights': (
        'facebook', 'leer las métricas de la última publicación de la página',
        _dos('/{page_id}/posts', {'fields': 'id', 'limit': 1}, '/{id}/insights', {'metric': 'post_clicks'},
             'la página no tiene publicaciones para leer sus métricas.')),
    'instagram_basic': (
        'instagram', 'leer el perfil de la cuenta de Instagram',
        _una('/{ig_user_id}', {'fields': 'id,username,media_count'})),
    'instagram_manage_comments': (
        'instagram', 'leer los comentarios de la última publicación de Instagram',
        _dos('/{ig_user_id}/media', {'fields': 'id', 'limit': 1}, '/{id}/comments', {'fields': 'id', 'limit': 1},
             'la cuenta no tiene publicaciones para leer sus comentarios.')),
    'instagram_manage_messages': (
        'instagram', 'leer las conversaciones de Instagram de la cuenta',
        _una('/{page_id}/conversations', {'platform': 'instagram', 'fields': 'id', 'limit': 1})),
    'instagram_content_publish': (
        'instagram', 'leer el cupo de publicaciones de la cuenta, sin publicar nada',
        _una('/{ig_user_id}/content_publishing_limit', {'fields': 'quota_usage'})),
    'ads_read': (
        'anuncios', 'leer la cuenta publicitaria',
        _una('/{ad_account_id}', {'fields': 'id,name,account_status'})),
}
SOLO_ESCRIBIENDO_TEXTO = {
    'whatsapp_business_messaging': 'Meta solo usa este permiso al enviar un mensaje de WhatsApp.',
    'pages_manage_engagement': 'Meta solo usa este permiso al responder u ocultar un comentario de la página.',
    'pages_manage_posts': 'Meta solo usa este permiso al publicar en la página.',
}
NO_SE_PRUEBA_TEXTO = {
    'ads_management': 'lo pide el token del píxel (API de conversiones), que se carga aparte en cada número.',
}


def _catalogo():
    from seguridad.permisos_meta import POR_NOMBRE
    return POR_NOMBRE


def _datos_cuenta(sesion, tipo):
    """Lo que necesita la llamada de esa cuenta (sin pasar el modelo a los hilos ni a la respuesta), o None. Una cuenta
    de Instagram Login (`via='instagram'`) no sirve: su token es de la app de Instagram, no de la Meta App, y no tiene
    página para `/{page_id}/conversations`."""
    config = getattr(sesion, CONFIG[sesion.proveedor], None)
    if getattr(config, 'via', '') == 'instagram':
        return None
    token = (getattr(config, 'access_token', '') or '').strip()
    if tipo == 'anuncios':
        cuenta = str(getattr(config, 'ad_account_id', '') or '').strip()
        token = (getattr(config, 'ads_access_token', '') or '').strip() or token
        cuenta = cuenta if cuenta.startswith('act_') else f'act_{cuenta}'
        if not token or not re.fullmatch(r'act_\d{3,30}', cuenta):
            return None
        return {'ad_account_id': cuenta, 'token': token}
    if tipo == 'whatsapp':
        ids = {'waba_id': str(getattr(config, 'waba_id', '') or '').strip()}
    elif tipo == 'facebook':
        ids = {'page_id': str(getattr(config, 'page_id', '') or '').strip()}
    else:
        ids = {'ig_user_id': str(getattr(config, 'ig_user_id', '') or '').strip(),
               'page_id': str(getattr(config, 'page_id', '') or '').strip()}
    if not token or not all(re.fullmatch(r'\d{3,30}', v) for v in ids.values()):
        return None
    return {**ids, 'token': token}


def cuenta_para(tipo):
    """{'nombre', 'propia', 'token', ids...} de la cuenta con la que se prueba, o None. Primero una de la
    administración. Lee la base: se llama antes de hablar con Meta."""
    from seguridad import conexiones
    if tipo in ('sistema', 'negocio'):
        fila, _app_id, _secreto, _origen = conexiones._meta_actual()
        token = (getattr(fila, 'system_user_token', '') or '').strip() if fila else ''
        negocio = (getattr(fila, 'business_id', '') or '').strip() if fila else ''
        if not token or (tipo == 'negocio' and not re.fullmatch(conexiones.ID_NUMERICO, negocio)):
            return None
        return {'nombre': 'Usuario del sistema', 'propia': True, 'token': token, 'business_id': negocio}
    from seguridad.perfiles import es_administrador_plataforma
    from seguridad.permisos_meta import _nombre_cuenta
    from whatsapp.models import SesionWhatsApp
    proveedor = PROVEEDOR[tipo]
    filas = (SesionWhatsApp.objects.filter(status=True, activo=True, estado='conectado', proveedor=proveedor)
             .select_related('usuario', CONFIG[proveedor]).order_by('-pk')[:30])
    candidatas = []
    for sesion in filas:
        datos = _datos_cuenta(sesion, tipo)
        if datos:
            propia = bool(sesion.usuario and es_administrador_plataforma(sesion.usuario))
            candidatas.append({**datos, 'nombre': _nombre_cuenta(sesion), 'propia': propia})
    candidatas.sort(key=lambda c: not c['propia'])
    return candidatas[0] if candidatas else None


def _leer_con(token):
    """La única forma de hablar con Meta aquí: GET, tiempo máximo corto, sin redirecciones. (cuerpo, fallo): fallo es
    '' si Meta respondió bien, 'meta' si respondió con un error, 'tiempo' o 'red'. Nunca registra la URL ni el texto
    de la excepción (llevan el token)."""
    import requests
    from meta.urls import build_graph_url

    def leer(ruta, parametros):
        try:
            respuesta = requests.get(build_graph_url(ruta), params={**parametros, 'access_token': token},
                                     timeout=TIEMPO_MAXIMO, allow_redirects=False,
                                     headers={'Accept': 'application/json'})
        except requests.Timeout:
            return {}, 'tiempo'
        except requests.RequestException as ex:
            logger.info('validar_permisos_meta: Meta no respondió (%s)', type(ex).__name__)
            return {}, 'red'
        try:
            cuerpo = respuesta.json()
        except ValueError:
            cuerpo = None
        cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
        if 200 <= respuesta.status_code < 300 and 'error' not in cuerpo:
            return cuerpo, ''
        return cuerpo, 'meta'
    return leer


def _codigo(codigo, subcodigo):
    if codigo is None:
        return ''
    return f' (código {codigo}' + (f', subcódigo {subcodigo}' if subcodigo is not None else '') + ')'


def texto_error(cuerpo, que):
    """Frase fija para el error de Meta, con código y subcódigo; nunca el `message` ni el `fbtrace_id`."""
    from meta.errores_token import datos_error, texto_error_token
    codigo, subcodigo = datos_error(cuerpo)
    acceso = texto_error_token(cuerpo)
    if acceso:
        return f'Meta no dejó {que}. {acceso}'
    if codigo == 10 or (codigo is not None and 200 <= codigo <= 299):
        frase = (f'Meta no dejó {que}: la app no tiene este permiso aprobado o la cuenta no lo aceptó al conectarse. '
                 'Con una cuenta que tenga un rol en la app debería funcionar aunque falte la aprobación.')
    elif codigo in (4, 17, 32, 613) or (codigo is not None and 80000 <= codigo <= 80099):
        frase = 'Meta limitó las consultas por ahora. Espera unos minutos y vuelve a validar.'
    elif codigo in (1, 2):
        frase = 'Meta tuvo un fallo temporal. Vuelve a validar en unos minutos.'
    elif codigo == 100:
        frase = f'Meta no reconoce lo que se pidió al {que} (el id guardado de la cuenta o un dato de la consulta).'
    else:
        frase = f'Meta rechazó la consulta al {que}.'
    return frase + _codigo(codigo, subcodigo)


def _evidencia(nombre):
    """(texto, momento) de lo que ya pasó en la plataforma para un permiso que solo se usa escribiendo."""
    from seguridad.estado_meta import _consulta, evidencia_local
    if nombre == 'whatsapp_business_messaging':
        return 'el último aviso de WhatsApp de Meta (mensajes y entregas)', (
            (evidencia_local().get('avisos') or {}).get('whatsapp'))
    if nombre == 'pages_manage_posts':
        def ultima():
            from whatsapp.models import DestinoPublicacion
            return (DestinoPublicacion.objects.filter(status=True, red='facebook', estado='publicada',
                                                      publicada_en__isnull=False)
                    .order_by('-publicada_en').values_list('publicada_en', flat=True).first())
        return 'la última publicación en una página de Facebook', _consulta(ultima, None)

    def respuesta():
        from django.db.models import Max
        from whatsapp.models import ComentarioSocial
        return ComentarioSocial.objects.filter(status=True, canal='facebook').aggregate(
            ultima=Max('respondido_en'))['ultima']
    return 'la última respuesta a un comentario de Facebook', _consulta(respuesta, None)


def _cuando(momento):
    if timezone.is_aware(momento):
        momento = timezone.localtime(momento)
    return f'{momento:%d/%m/%Y} a las {momento:%H:%M}'


def _resultado(estado, texto, cuenta=None):
    return {'resultado': estado, 'texto': texto[:600], 'fecha': datetime.now().isoformat(timespec='seconds'),
            'cuenta': (cuenta or {}).get('nombre', '')[:80]}


def _que_hacer(cuerpo, nombre):
    """' Le toca a …: siguiente paso' del traductor único, o '' si no es un error de permisos o de acceso."""
    from meta.errores_token import CODIGOS_ACCESO, datos_error
    from seguridad.fallos_permisos import traducir
    traduccion = traducir('meta', cuerpo, permiso=nombre)
    if not traduccion['es_permiso']:
        return ''
    if datos_error(cuerpo)[0] in CODIGOS_ACCESO:
        return f" {traduccion['quien_texto']}."
    return f" {traduccion['quien_texto']}: {traduccion['siguiente']}"


def calcular(nombre):
    """El resultado de validar un permiso, sin guardarlo. Solo lecturas en Meta."""
    if nombre in NO_SE_PRUEBA_TEXTO:
        return _resultado(NO_SE_PRUEBA, NO_SE_PRUEBA_TEXTO[nombre])
    if nombre in SOLO_ESCRIBIENDO_TEXTO:
        que, momento = _evidencia(nombre)
        visto = (f'MensajerIA vio {que} el {_cuando(momento)}.' if momento
                 else f'MensajerIA todavía no tiene registro de {que}.')
        return _resultado(SOLO_ESCRIBIENDO, f'{SOLO_ESCRIBIENDO_TEXTO[nombre]} Para validarlo, MensajerIA no publica '
                                            f'ni envía nada. {visto} {PRUEBA_COMPLETA}')
    tipo, que, prueba = PRUEBAS[nombre]
    cuenta = cuenta_para(tipo)
    if not cuenta:
        return _resultado(NO_SE_PUDO, FALTA_CUENTA[tipo])
    con = f"{cuenta['nombre']}{'' if cuenta['propia'] else ', de un cliente'}"
    cuerpo, fallo = prueba(cuenta, _leer_con(cuenta['token']))
    if not fallo:
        return _resultado(FUNCIONA, f'Meta respondió bien al {que} ({con}).', cuenta)
    if fallo.startswith('vacio:'):
        return _resultado(NO_SE_PUDO, f'{fallo[6:]} Se probó con {con}.', cuenta)
    if fallo in FALLO_RED:
        return _resultado(NO_SE_PUDO, FALLO_RED[fallo], cuenta)
    return _resultado(ERROR, f'{texto_error(cuerpo, que)} Se probó con {con}.{_que_hacer(cuerpo, nombre)}', cuenta)


def validar(nombre, usuario=None):
    """Valida un permiso, guarda el resultado (sin tokens, con quién lo validó) y lo devuelve. Meta se consulta fuera de
    toda transacción."""
    from seguridad import conexiones
    if nombre not in _catalogo():
        raise conexiones.ErrorDeValidacion({'permiso': 'Ese permiso no está en la lista.'})
    resultado = calcular(nombre)
    nombre_usuario = getattr(usuario, 'get_full_name', lambda: '')() or getattr(usuario, 'username', '') or ''
    resultado['quien'] = nombre_usuario[:80]
    with transaction.atomic():
        guardados = conexiones._json(conexiones._filas(), LLAVE)
        guardados[nombre] = resultado
        conexiones._guardar_fila(LLAVE, json.dumps(guardados, ensure_ascii=False),
                                 'Conexión Meta: validación de permisos uno por uno')
    return resultado


def freno(nombre):
    """True si pasaron FRENO_SEG desde la última validación de ese permiso (cerrojo propio, `cache.add`)."""
    from django.core.cache import cache
    try:
        return bool(cache.add(f'validar_permisos_meta:freno:{nombre}', 1, FRENO_SEG))
    except Exception:
        return True


def url_meta(app_id):
    """App Review › Permissions and Features de la app; '' sin un App ID numérico. Meta no documenta un filtro por
    permiso en esa página: se busca el nombre con el botón Copiar."""
    from seguridad import conexiones
    app_id = str(app_id or '').strip()
    return conexiones.URL_PERMISOS_APP.format(app_id=app_id) if re.fullmatch(conexiones.ID_NUMERICO, app_id) else ''


def vista(dato):
    """Lo que pinta una fila a partir de lo guardado; None si nunca se validó."""
    from seguridad import conexiones
    if not isinstance(dato, dict) or dato.get('resultado') not in TITULO:
        return None
    return {'resultado': dato['resultado'], 'titulo': TITULO[dato['resultado']],
            'texto': conexiones._texto(dato.get('texto'), 600), 'fecha': conexiones._momento(dato.get('fecha')),
            'quien': conexiones._texto(dato.get('quien'), 80)}


def agregar(pm, filas, app_id):
    """Suma a cada permiso de la pestaña Permisos su última validación, su estado en la app en palabras y el enlace a
    App Review. Sin llamadas a Meta."""
    from seguridad import conexiones
    if not pm:
        return pm
    guardados = conexiones._json(filas, LLAVE)
    pm['url_meta'] = url_meta(app_id)
    pm['total_validables'] = len(pm.get('catalogo') or [])
    for permiso in pm.get('catalogo') or []:
        permiso['validacion'] = vista(guardados.get(permiso['nombre']))
        permiso['en_app_corto'] = EN_APP.get(permiso.get('en_app'), SIN_LEER)
        permiso['se_prueba_escribiendo'] = permiso['nombre'] in SOLO_ESCRIBIENDO_TEXTO
    return pm
