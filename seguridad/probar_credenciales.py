"""Botón «Probar estas credenciales» junto a cada bloque de la pestaña Credenciales de cada red.

Pedido del dueño (2026-12-06): "opción en cada credenciales probar, así como en FB, IG, YouTube, LinkedIn y TikTok".
Prueba lo GUARDADO de un bloque, sin salir de la pestaña, y guarda el último resultado por bloque en
`conexion_<red>_prueba_credenciales` (ParametroSistema, sin migración). Comparte el código con "Probar conexión":

| Bloque | Qué hace | Función |
|---|---|---|
| Meta › App de Meta for Developers (WhatsApp API, Facebook e Instagram) | `GET /{app-id}/subscriptions` con el App Token: Meta acepta o no el App ID y el App Secret; de paso, qué webhooks apuntan a este sitio | `conexiones.calcular_prueba('meta')` |
| TikTok › App de TikTok API for Business | `GET business/webhook/list/` con App ID y Secret | `conexiones._probar_tiktok_mensajeria` |
| TikTok › App de TikTok for Developers (Producción y Sandbox, cada uno con su par) | `POST /v2/oauth/token/` con `grant_type=client_credentials`: TikTok entrega un acceso de app (no se guarda) o responde `invalid_client`. Si el Client key de Producción es igual al de Sandbox, no llama y avisa (`conexiones.CLAVE_DE_SANDBOX`) | `_tiktok_developers` |
| LinkedIn y YouTube › cliente OAuth | canje de un código inventado: `invalid_grant` = cliente y secreto aceptados; `invalid_client` = rechazados; otra respuesta no comprueba el secreto | `conexiones._paso_secreto` |
| Instagram (inicio unificado) › Configuración del inicio unificado | sin llamar a la red: Config ID cargado, numérico y distinto del App ID de Meta, y Meta › Credenciales con App ID y App Secret; «Funciona» solo por deducción, con una cuenta activa conectada con el inicio unificado | `_instagram_unificado` |

Ninguna crea ni cambia nada en la red. Solo textos fijos: nunca un secreto ni la respuesta cruda. Las llamadas van fuera
de toda transacción; el guardado, al final, en un `transaction.atomic()` corto.
Documentación: .ai/docs/conexiones_plataforma.md § 10 octies.
"""
import json
import logging
from datetime import datetime

from django.db import transaction

logger = logging.getLogger(__name__)

NOMBRE = 'prueba_credenciales'
FUNCIONA, FALLA, SIN_COMPROBAR = 'si', 'no', 'sin_comprobar'
TITULO = {FUNCIONA: 'Funciona', FALLA: 'No funciona', SIN_COMPROBAR: 'No se pudo comprobar'}
URL_TOKEN_TIKTOK = 'https://open.tiktokapis.com/v2/oauth/token/'


def _del_primer_paso(prueba, aceptado):
    """Meta y TikTok API for Business: el primer paso de `calcular_prueba` dice si la red aceptó las credenciales."""
    from seguridad import conexiones
    pasos = prueba.get('pasos') or []
    primero = pasos[0] if pasos else {'estado': 'falta', 'detalle': 'La red no respondió.'}
    if primero['estado'] != 'ok':
        en_red = primero['detalle'] in conexiones.FALLO_DE_RED.values()
        return (SIN_COMPROBAR if en_red else FALLA), primero['detalle']
    faltan = [p['texto'] for p in pasos[1:] if p['estado'] != 'ok']
    texto = aceptado + (f" Falta registrar con este sitio: {', '.join(faltan)}; lo ves en la pestaña Estado."
                        if faltan else '')
    return FUNCIONA, texto


def _meta(filas):
    from seguridad import conexiones
    return _del_primer_paso(conexiones.calcular_prueba('meta', filas),
                            'Meta aceptó el App ID y el App Secret guardados.')


def _tiktok_mensajeria(filas):
    from seguridad import conexiones
    return _del_primer_paso({'pasos': conexiones._probar_tiktok_mensajeria(filas)[1]},
                            'TikTok aceptó el App ID y el Secret de la app de mensajes.')


def _tiktok_developers(filas, prefijo=''):
    """Producción (`client_key`) o Sandbox (`sandbox_client_key`): cada entorno tiene su propio par."""
    import requests
    from seguridad import conexiones
    datos = conexiones.credenciales_de('tiktok', filas)
    llave, secreto = datos.get(prefijo + 'client_key'), datos.get(prefijo + 'client_secret')
    if not (llave and secreto):
        return FALLA, 'Falta el Client key o el Client secret: cárgalos y guarda antes de probar.'
    if not prefijo and conexiones.clave_de_sandbox_en_produccion(filas):
        return FALLA, conexiones.CLAVE_DE_SANDBOX
    try:
        respuesta = requests.post(URL_TOKEN_TIKTOK, timeout=conexiones.TIEMPO_MAXIMO, allow_redirects=False,
                                  headers={'Content-Type': 'application/x-www-form-urlencoded'},
                                  data={'client_key': llave, 'client_secret': secreto,
                                        'grant_type': 'client_credentials'})
    except requests.Timeout:
        return SIN_COMPROBAR, conexiones.FALLO_DE_RED['tiempo']
    except requests.RequestException:
        return SIN_COMPROBAR, conexiones.FALLO_DE_RED['red']
    try:
        cuerpo = respuesta.json()
    except ValueError:
        cuerpo = {}
    cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
    if respuesta.status_code == 200 and cuerpo.get('access_token'):
        return FUNCIONA, 'TikTok aceptó el Client key y el Client secret (entregó un acceso de app, que no se guarda).'
    if str(cuerpo.get('error') or '') in ('invalid_client', 'unauthorized_client'):
        return FALLA, 'TikTok no aceptó el Client key o el Client secret. Revísalos y vuelve a guardarlos.'
    return SIN_COMPROBAR, (f'TikTok respondió sin un resultado claro (estado HTTP {respuesta.status_code}): las '
                           'credenciales no se comprobaron.')


def _oauth(clave, filas):
    from seguridad import conexiones
    datos = conexiones.credenciales_de(clave, filas)
    if not (datos.get('client_id') and datos.get('client_secret')):
        return FALLA, 'Falta el Client ID o el secreto: cárgalos y guarda antes de probar.'
    paso, _comprobado = conexiones._paso_secreto(clave, datos)
    estado = {'ok': FUNCIONA, 'falta': FALLA}.get(paso['estado'], SIN_COMPROBAR)
    return estado, paso['detalle']


def _instagram_unificado(filas):
    """Instagram (inicio unificado): Meta no tiene una consulta que valide un Config ID sin una cuenta, así que no llama a
    la red. Revisa lo que sí se puede saber: que esté cargado y tenga solo números, que no sea el App ID de Meta y que
    Meta › Credenciales tenga el App ID y el App Secret con que se canjea el código. «Funciona» solo por deducción: una
    cuenta activa conectada con el inicio unificado (Meta aceptó el código de esta configuración al conectarla)."""
    from seguridad import conexiones
    from whatsapp.models import ConfigInstagram
    config_id = str(conexiones.credenciales_de('instagram', filas).get('config_id') or '').strip()
    if not config_id:
        return FALLA, 'Falta el Config ID: cópialo de la configuración «Instagram Login Compatible» y guarda.'
    if not conexiones._APP_META.fullmatch(config_id):
        return FALLA, conexiones.FORMATO_CONFIG_UNIFICADO
    _fila, app_id, app_secret, _origen = conexiones._meta_actual()
    if not (app_id and app_secret):
        return FALLA, 'Faltan el App ID o el App Secret de Meta: cárgalos en la pestaña Meta › Credenciales.'
    if config_id == str(app_id):
        return FALLA, ('Ese es el App ID de Meta. Copia el Configuration ID de la configuración «Instagram Login '
                       'Compatible»: es otro número.')
    ultima = (ConfigInstagram.objects.filter(via='unificado', status=True, sesion__status=True)
              .order_by('-pk').values_list('username', 'ig_user_id').first())
    if ultima:
        nombre = f'@{ultima[0]}' if ultima[0] else ultima[1]
        return FUNCIONA, (f'Deducción: Meta aceptó esta configuración al conectar {nombre} con el inicio unificado. Si '
                          'cambiaste el Config ID después, conecta otra cuenta para confirmarlo.')
    return SIN_COMPROBAR, ('Está cargado con el formato correcto y Meta › Credenciales tiene el App ID y el App Secret, '
                           'pero no se comprobó con Meta: no hay una consulta que valide un Config ID sin una cuenta. La '
                           'comprobación real llega al conectar la primera cuenta.')

PRUEBAS = {
    ('meta', 'principal'): _meta,
    ('instagram', 'unificado'): _instagram_unificado,
    ('tiktok', 'principal'): _tiktok_developers,
    ('tiktok', 'sandbox'): lambda filas: _tiktok_developers(filas, 'sandbox_'),
    ('tiktok', 'mensajeria'): _tiktok_mensajeria,
    ('linkedin', 'principal'): lambda filas: _oauth('linkedin', filas),
    ('youtube', 'principal'): lambda filas: _oauth('youtube', filas),
}


def llave(red):
    from seguridad import conexiones
    return conexiones._clave(red, NOMBRE)


def probar(red, bloque):
    """Prueba lo guardado de un bloque, guarda el resultado sin secretos y lo devuelve: {'resultado', 'titulo',
    'texto', 'fecha'}."""
    from seguridad import conexiones
    if (red, bloque) not in PRUEBAS:
        raise conexiones.ErrorDeValidacion({'bloque': 'Ese bloque no tiene una prueba.'})
    filas = conexiones._filas()
    estado, texto = PRUEBAS[(red, bloque)](filas)
    resultado = {'resultado': estado, 'texto': conexiones._texto(texto, 400),
                 'fecha': datetime.now().isoformat(timespec='seconds')}
    with transaction.atomic():
        guardados = conexiones._json(conexiones._filas(), llave(red))
        guardados[bloque] = resultado
        conexiones._guardar_fila(llave(red), json.dumps(guardados, ensure_ascii=False),
                                 f"Conexión {conexiones._DEFINICION[red]['nombre']}: prueba de credenciales")
    return {**resultado, 'titulo': TITULO[estado]}


def agregar(red, credenciales, filas):
    """Suma a cada bloque de `credenciales['grupos']` si se puede probar y su última prueba. Sin llamadas a la red.
    En Meta, una prueba anterior al último cambio de credenciales queda marcada como vieja."""
    from seguridad import conexiones
    guardados = conexiones._json(filas, llave(red))
    modificada = credenciales.get('modificada')
    for grupo in credenciales.get('grupos') or []:
        grupo['probable'] = (red, grupo['clave']) in PRUEBAS
        dato = guardados.get(grupo['clave'])
        if not grupo['probable'] or not isinstance(dato, dict) or dato.get('resultado') not in TITULO:
            grupo['prueba'] = None
            continue
        fecha = conexiones._momento(dato.get('fecha'))
        grupo['prueba'] = {'resultado': dato['resultado'], 'titulo': TITULO[dato['resultado']],
                           'texto': conexiones._texto(dato.get('texto'), 400), 'fecha': fecha,
                           'vencida': bool(fecha and modificada and modificada.replace(tzinfo=None) > fecha)}
    return credenciales
