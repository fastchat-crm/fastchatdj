"""Fallos por permisos de las redes: el traductor único, el registro y la lista «Fallos recientes por permisos».

Pedido (fase 2.3 de Conexiones de la plataforma): cuando una red rechaza una operación por un permiso, el Administrador
ve qué permiso falta, a quién le toca arreglarlo (al cliente reconectando su cuenta o a la plataforma pidiendo el
permiso en la revisión de la app) y el siguiente paso, con el mensaje exacto de la red.

- `traducir(red, error, estado, permiso)`: el traductor. Envuelve los que ya existen, no los reescribe:
  `meta/errores_token.texto_error_token` (código 190), `tiktok/api_contenido.MENSAJES`, `youtube/servicio.FALTA_PERMISO`
  y `linkedin/servicio.FALTA_PERMISO`. Reconoce Graph 10, 190 (y 102) y 200–299 con su subcódigo;
  `scope_not_authorized`, `scope_permission_missed` y `access_token_invalid` de TikTok; `insufficientPermissions`,
  `forbidden` y `authError` de Google (403/401); 401 y 403 `ACCESS_DENIED` de LinkedIn. Lo usan las comprobaciones de
  `seguridad/permisos_redes.py`, `seguridad/validar_permisos_meta.py` y la lista de fallos.
- `registrar(...)`: guarda un fallo real (`FalloPermisoRed`) desde los puntos donde ya se capturan esos errores
  (`ServicioYouTube._fallo`, `ServicioLinkedIn._fallo`, `ClienteTikTok._leer`, la vuelta de conexión de YouTube y
  LinkedIn, la publicación del Planificador y los comentarios y publicaciones de Facebook e Instagram). Nunca lanza y
  todo lo que toca la base (lecturas, alta y limpieza) va en su propio `transaction.atomic()`, así un fallo no aborta la
  transacción de quien llama. Frena repeticiones de la misma cuenta, permiso y código durante `FRENO_SEG` y borra lo que
  pasa de `DIAS_GUARDADOS` una vez al día; los dos cerrojos van en `whatsapp.estado_compartido` (Redis, compartido entre
  procesos). Algunos servicios corren en hilos de consulta (`publicaciones_unificadas`, `colector_metricas`): ahí
  también se guarda el fallo, con la conexión propia del hilo, que el hilo cierra al terminar.
- `con_origen(origen)`: marca de dónde vienen los fallos registrados dentro del bloque (Comprobar, Publicar).
- `recientes()`: últimos `DIAS` días agrupados por red y permiso (cuentas con `Count`, sin tope de filas), con cuatro
  consultas y caché de `CACHE_SEG`.

El mensaje de la red se guarda casi tal cual: solo se tapan valores con forma de token o secreto, el `fbtrace_id` de
Meta, ids numéricos largos y correos (`_limpio`). Solo lo ve el Administrador en Conexiones de la plataforma.
Documentación: .ai/docs/conexiones_plataforma.md § 10 duodecies.
"""
import hashlib
import json
import logging
import re
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

DIAS = 7
DIAS_GUARDADOS = 30
CACHE_SEG = 60
FRENO_SEG = 60
LIMPIEZA_SEG = 24 * 3600
LARGO_MENSAJE = 300
CACHE_RECIENTES = 'conexiones:fallos_permisos:v1'
CLIENTE, PLATAFORMA = 'cliente', 'plataforma'
QUIEN_TEXTO = {CLIENTE: 'Le toca al cliente: reconectar su cuenta',
               PLATAFORMA: 'Le toca a la plataforma: pedir el permiso en la revisión de la app'}
NOMBRE = {'meta': 'Meta', 'tiktok': 'TikTok', 'linkedin': 'LinkedIn', 'youtube': 'YouTube'}
ICONO = {'meta': 'fab fa-meta', 'tiktok': 'fab fa-tiktok', 'linkedin': 'fab fa-linkedin-in',
         'youtube': 'fab fa-youtube'}
SIN_PERMISO = 'Permiso sin identificar'
CODIGO_SIN_CONCEDER = 'no concedido al conectar'
CODIGO_NO_APROBADO = 'sin aprobar en la app'
SIGUIENTE_NO_APROBADO = ('Confirma en LinkedIn Developers › tu app › Auth que aparecen estos permisos (llegan con '
                         'Community Management API) o apaga «Pedir a LinkedIn los permisos de comentarios (_feed)» en '
                         'Conexiones › LinkedIn.')
ORIGEN = {'publicar': 'Publicar', 'comentarios': 'Comentarios', 'publicaciones': 'Publicaciones',
          'conectar': 'Conectar la cuenta', 'operacion': 'Uso de la cuenta',
          'comprobacion': 'Comprobar en Conexiones'}
CUENTAS = {'messenger': '/whatsapp/sesiones/facebook/', 'instagram': '/whatsapp/sesiones/instagram/', 'meta': '/whatsapp/sesiones/',
           'tiktok': '/whatsapp/sesiones/tiktok/', 'linkedin': '/whatsapp/sesiones/linkedin/', 'youtube': '/whatsapp/sesiones/youtube/'}
CODIGOS_TOKEN_TIKTOK = ('access_token_invalid',)
CODIGOS_PERMISO_TIKTOK = ('scope_not_authorized', 'scope_permission_missed')
CODIGOS_APP_TIKTOK = ('unaudited_client_can_only_post_to_private_accounts',)
MOTIVOS_GOOGLE = ('insufficientPermissions', 'forbidden', 'authError')
SUBCODIGOS_VENTANA_META = (2018278, 2018108, 2018109)
PERMISOS_PROBABLES = {('linkedin', 'rw_organization_admin')}
_TAPAR = (
    re.compile(r'(?i)(fbtrace_id["\']?\s*[:=]\s*["\']?)[\w\-/+=]+'),
    re.compile(r'(?i)(bearer\s+)[^\s,;]+'),
    re.compile(r'(?i)((?:access_token|refresh_token|input_token|id_token|client_secret|app_secret|appsecret_proof|'
               r'code_verifier|code)=)[^\s&"\',;]+'),
    re.compile(r'(?i)("(?:access_token|refresh_token|input_token|client_secret|app_secret)"\s*:\s*")[^"]+'),
    re.compile(r'(?i)(\b(?:access_token|refresh_token|input_token|id_token|client_secret|app_secret|appsecret_proof|'
               r'code_verifier)["\']?\s*:\s*["\']?)(?!\*\*\*)[^\s"\',;&{}\[\]()]+'),
    re.compile(r'()\b\d{10,20}(?:\||%7C)[0-9a-f]{32}\b'),
    re.compile(r'()ya29\.[0-9A-Za-z_\-.]+'),
    re.compile(r'()1//[0-9A-Za-z_\-]+'),
    re.compile(r'()(?<![A-Za-z0-9])(?:EAA|AQ)[A-Za-z0-9_\-]{30,}'),
    re.compile(r'()(?<![A-Za-z0-9])(?:act|clt|rft)\.[A-Za-z0-9_\-.!*]{20,}'),
    re.compile(r'(urn:li:person:)[A-Za-z0-9_\-]+'),
    re.compile(r'()[\w.+\-]+@[\w\-]+\.[\w.\-]+'),
    re.compile(r'(?i)(\b(?:user_id|uid|psid|igsid|open_id|sender_id|recipient_id)["\']?\s*[:=]\s*["\']?)'
               r'(?!\*\*\*)[\w\-.]+'),
    re.compile(r'(?i)(\b(?:user|member|person|usuario|miembro)\s+)\d{5,}\b'),
)
ORIGEN_ACTUAL = threading.local()


@contextmanager
def con_origen(origen):
    """Los fallos registrados dentro del bloque quedan con este origen (p. ej. 'comprobacion' o 'publicar')."""
    anterior = getattr(ORIGEN_ACTUAL, 'valor', '')
    ORIGEN_ACTUAL.valor = origen
    try:
        yield
    finally:
        ORIGEN_ACTUAL.valor = anterior


def _sin_traductor(red):
    return {'es_permiso': False, 'red': red, 'permiso': '', 'codigo': '', 'quien': '', 'quien_texto': '',
            'siguiente': '', 'mensaje': ''}


def _limpio(texto):
    """El mensaje de la red en una línea, con los valores de tokens (también `access_token: valor`, `tok_EAAB…` y los
    `act.`/`rft.` de TikTok), secretos, `fbtrace_id`, ids de personas (tras `user_id`, `uid`, `psid`, `igsid`,
    `open_id`, `sender_id`, `recipient_id`, `urn:li:person:` o un número tras «User»/«member») y correos tapados con
    ***. Los ids de objetos, páginas, organizaciones y apps, las fechas y los códigos de error quedan a la vista: el
    Administrador los necesita."""
    limpio = ' '.join(''.join(c if c.isprintable() else ' ' for c in str(texto or '')).split())
    for patron in _TAPAR:
        limpio = patron.sub(lambda m: m.group(1) + '***', limpio)
    return limpio.strip()[:LARGO_MENSAJE]


def _cuerpo(error):
    """El dict del error de la red (acepta el dict, `{'error': {...}}` o el texto JSON)."""
    if isinstance(error, (str, bytes)):
        try:
            error = json.loads(error)
        except (TypeError, ValueError):
            return {'message': str(error)} if isinstance(error, str) else {}
    if isinstance(error, dict) and isinstance(error.get('error'), dict):
        return error['error']
    return error if isinstance(error, dict) else {}


def _resultado(red, permiso, codigo, quien, siguiente, mensaje):
    return {'es_permiso': True, 'red': red, 'permiso': str(permiso or '')[:120], 'codigo': str(codigo or '')[:60],
            'quien': quien, 'quien_texto': QUIEN_TEXTO[quien], 'siguiente': siguiente, 'mensaje': _limpio(mensaje)}


def _permiso_en_texto(texto, nombres):
    texto = str(texto or '')
    return next((nombre for nombre in nombres if re.search(r'(?<![a-z_.])' + re.escape(nombre) + r'(?![a-z_])', texto)),
                '')


def _en_app_meta(permiso):
    """'aprobado' o 'sin_aprobar' según la última lectura de la app (pestaña Permisos de Meta), o ''."""
    if not permiso:
        return ''
    try:
        from seguridad import conexiones
        from seguridad.permisos_meta import LLAVE
        app = conexiones._json(conexiones._filas(), LLAVE).get('app')
    except Exception as ex:
        logger.info('fallos_permisos: no se pudo leer el estado de la app de Meta (%s)', type(ex).__name__)
        return ''
    return str((app or {}).get(permiso) or '') if isinstance(app, dict) else ''


def _meta(error, permiso, en_app=None):
    from meta.errores_token import CODIGOS_ACCESO, datos_error, texto_error_token
    from seguridad.permisos_meta import POR_NOMBRE
    cuerpo = _cuerpo(error)
    codigo, subcodigo = datos_error(cuerpo)
    if codigo is None or not (codigo in CODIGOS_ACCESO or codigo == 10 or 200 <= codigo <= 299):
        return _sin_traductor('meta')
    if subcodigo in SUBCODIGOS_VENTANA_META:
        return _sin_traductor('meta')
    referencia = f'Graph {codigo}' + (f'/{subcodigo}' if subcodigo is not None else '')
    mensaje = cuerpo.get('message') or ''
    permiso = permiso or _permiso_en_texto(mensaje, sorted(POR_NOMBRE, key=len, reverse=True))
    if codigo in CODIGOS_ACCESO:
        return _resultado('meta', permiso, referencia, CLIENTE, texto_error_token(cuerpo), mensaje)
    nombre = permiso or 'el permiso que pide Meta'
    en_app = _en_app_meta(permiso) if en_app is None else en_app
    if en_app == 'aprobado':
        return _resultado('meta', permiso, referencia, CLIENTE,
                          f'Meta ya aprobó {nombre} para la app: el cliente debe volver a conectar su cuenta y '
                          'aceptarlo.', mensaje)
    if en_app == 'sin_aprobar':
        return _resultado('meta', permiso, referencia, PLATAFORMA,
                          f'Pide el Acceso avanzado de {nombre} en App Review (Conexiones › Meta › Permisos) y, '
                          'cuando Meta lo apruebe, que el cliente vuelva a conectar su cuenta.', mensaje)
    return _resultado('meta', permiso, referencia, PLATAFORMA,
                      f'Revisa en Conexiones › Meta › Permisos si Meta aprobó {nombre} para la app: si no, pídelo en '
                      'App Review; si ya está aprobado, el cliente debe volver a conectar su cuenta y aceptarlo.',
                      mensaje)


def _tiktok(error, estado, permiso):
    from tiktok.api_contenido import MENSAJES
    cuerpo = _cuerpo(error)
    codigo = str(cuerpo.get('code') or (error if isinstance(error, str) and ' ' not in error else '') or '')
    if codigo not in CODIGOS_TOKEN_TIKTOK + CODIGOS_PERMISO_TIKTOK + CODIGOS_APP_TIKTOK:
        return _sin_traductor('tiktok')
    referencia = f'{estado} {codigo}' if estado else codigo
    siguiente = MENSAJES[codigo][0]
    if codigo in CODIGOS_APP_TIKTOK:
        return _resultado('tiktok', permiso, referencia, PLATAFORMA,
                          f'{siguiente} Pide la auditoría de Content Posting API en TikTok for Developers; mientras '
                          'tanto solo se publica en cuentas privadas.', cuerpo.get('message') or '')
    if codigo in CODIGOS_PERMISO_TIKTOK:
        siguiente = (f'{siguiente} Si el permiso {permiso or "que falta"} no está en los productos aprobados de la '
                     'app de TikTok, pídelo primero en su revisión.')
    return _resultado('tiktok', permiso, referencia, CLIENTE, siguiente, cuerpo.get('message') or '')


def _google(error, estado, permiso):
    from whatsapp.cuentas_oauth import RECONECTAR
    from youtube.servicio import FALTA_PERMISO, _motivo
    cuerpo = error if isinstance(error, dict) else {}
    motivo = _motivo(cuerpo) or (error if isinstance(error, str) else '')
    if motivo not in MOTIVOS_GOOGLE and estado not in (401,):
        return _sin_traductor('youtube')
    detalle = cuerpo.get('error') if isinstance(cuerpo.get('error'), dict) else {}
    referencia = ' '.join(str(p) for p in (estado, motivo) if p)
    siguiente = RECONECTAR if (estado == 401 or motivo == 'authError') else FALTA_PERMISO
    if motivo == 'forbidden':
        siguiente = ('YouTube no dejó hacerlo con esta cuenta: puede que el video no sea de este canal o que sus '
                     'comentarios estén restringidos. Si pasa con todo, el cliente debe volver a conectar el canal '
                     'correcto y aceptar el permiso de YouTube.')
    return _resultado('youtube', permiso, referencia, CLIENTE, siguiente, detalle.get('message') or '')


def _linkedin(error, estado, permiso, aprobado):
    from linkedin.servicio import FALTA_PERMISO
    from whatsapp.cuentas_oauth import RECONECTAR
    cuerpo = error if isinstance(error, dict) else {}
    if estado not in (401, 403):
        return _sin_traductor('linkedin')
    codigo = str(cuerpo.get('code') or ('ACCESS_DENIED' if estado == 403 else ''))
    referencia = ' '.join(str(p) for p in (estado, codigo) if p)
    mensaje = cuerpo.get('message') or ''
    if estado == 401:
        return _resultado('linkedin', permiso, referencia, CLIENTE, RECONECTAR, mensaje)
    if aprobado:
        return _resultado('linkedin', permiso, referencia, CLIENTE,
                          'El token ya tiene el permiso: el cliente probablemente ya no administra la página. Que '
                          'pida el rol de administrador y vuelva a conectarla.', mensaje)
    return _resultado('linkedin', permiso, referencia, PLATAFORMA,
                      f'Confirma que LinkedIn aprobó {permiso or "el permiso"} para la app (Community Management '
                      'API); si ya está aprobado, el cliente debe volver a conectar la página como administrador.',
                      mensaje)


def _aprobado_a_mano(red, permiso):
    try:
        from seguridad import permisos_redes
        return permisos_redes.aprobado_a_mano(red, permiso)
    except Exception as ex:
        logger.info('fallos_permisos: no se pudo leer la revisión de %s (%s)', red, type(ex).__name__)
        return False


def _scopes(concedidos):
    if isinstance(concedidos, str):
        return set(concedidos.replace(',', ' ').split())
    return set(concedidos or ())


def traducir(red, error=None, estado=None, permiso='', concedidos=None):
    """Qué permiso falta, a quién le toca y el siguiente paso; `es_permiso` False si no es un error de permisos.
    `concedidos`: los scopes del token de la cuenta (si el permiso está, un 403 de LinkedIn es del cliente)."""
    try:
        if red == 'meta':
            return _meta(error, permiso)
        if red == 'tiktok':
            return _tiktok(error, estado, permiso)
        if red == 'youtube':
            return _google(error, estado, permiso)
        if red == 'linkedin':
            aprobado = estado == 403 and (permiso in _scopes(concedidos) or _aprobado_a_mano(red, permiso))
            return _linkedin(error, estado, permiso, aprobado)
    except Exception as ex:
        logger.warning('fallos_permisos: no se pudo traducir un error de %s (%s)', red, type(ex).__name__)
    return _sin_traductor(red)


def _primera_vez(clave, segundos):
    """True si `clave` no estaba en `whatsapp.estado_compartido` (Redis, compartido entre procesos); si falla, True."""
    from whatsapp import estado_compartido
    try:
        return bool(estado_compartido.add(clave, 1, segundos))
    except Exception:
        return True


def _frenado(red, sesion_id, permiso, codigo):
    huella = hashlib.sha256(f'{red}|{sesion_id}|{permiso}|{codigo}'.encode('utf-8')).hexdigest()[:32]
    return not _primera_vez(f'fallos_permisos:freno:{huella}', FRENO_SEG)


def _limpiar_viejos():
    from django.db import transaction

    from seguridad.models import FalloPermisoRed
    try:
        if _primera_vez('fallos_permisos:limpieza', LIMPIEZA_SEG):
            with transaction.atomic():
                FalloPermisoRed.objects.filter(fecha__lt=datetime.now() - timedelta(days=DIAS_GUARDADOS)).delete()
    except Exception as ex:
        logger.info('fallos_permisos: no se pudo limpiar (%s)', type(ex).__name__)


def registrar(red, error=None, estado=None, permiso='', sesion_id=None, usuario_id=None, origen='operacion',
              traduccion=None, concedidos=None):
    """Guarda un fallo real por permisos. Devuelve la traducción, o None si no era de permisos. Nunca lanza."""
    from django.db import transaction
    try:
        with transaction.atomic():
            traduccion = traduccion or traducir(red, error, estado, permiso, concedidos)
            if not traduccion['es_permiso']:
                return None
            if _frenado(red, sesion_id, traduccion['permiso'], traduccion['codigo']):
                return traduccion
            from seguridad.models import FalloPermisoRed
            from whatsapp.models import SesionWhatsApp
            origen = getattr(ORIGEN_ACTUAL, 'valor', '') or origen
            canal, cuenta, cliente = '', '', usuario_id
            if sesion_id:
                fila = SesionWhatsApp.objects.filter(pk=sesion_id).values('proveedor', 'nombre', 'usuario_id').first()
                if fila:
                    canal, cuenta, cliente = fila['proveedor'] or '', fila['nombre'] or '', fila['usuario_id']
            FalloPermisoRed.objects.create(red=red, canal=canal[:20], permiso=traduccion['permiso'],
                                           codigo=traduccion['codigo'], mensaje=traduccion['mensaje'],
                                           origen=str(origen or '')[:40], sesion_id=sesion_id, cuenta=cuenta[:150],
                                           cliente_id=cliente, quien=traduccion['quien'])
    except Exception as ex:
        logger.warning('fallos_permisos: no se pudo registrar un fallo de %s (%s)', red, type(ex).__name__)
        if traduccion is None:
            traduccion = traducir(red, error, estado, permiso, concedidos)
        return traduccion if traduccion['es_permiso'] else None
    _limpiar_viejos()
    return traduccion


def _enlace(fila, traduccion):
    from seguridad.conexiones import URL_PANTALLA
    permisos = f"{URL_PANTALLA}?red={fila['red']}&sub=permisos"
    if traduccion['quien'] == PLATAFORMA or fila['canal'] not in CUENTAS:
        return permisos, 'Abrir los permisos de la app'
    return CUENTAS[fila['canal']], 'Abrir la cuenta'


def _calcular():
    """Cuatro consultas: los grupos (red y permiso) con sus cuentas, clientes y la última fila; el detalle de esas
    últimas filas; los nombres de las cuentas; los nombres de los clientes."""
    from django.contrib.auth import get_user_model
    from django.db.models import Count, Max, Q

    from seguridad.models import FalloPermisoRed
    recientes_ = FalloPermisoRed.objects.filter(status=True, fecha__gte=datetime.now() - timedelta(days=DIAS))
    grupos = list(recientes_.order_by().values('red', 'permiso').annotate(
        veces=Count('id'), cuentas=Count('sesion_id', distinct=True), clientes=Count('cliente_id', distinct=True),
        ultima=Max('fecha')))
    ultimos = {}
    if grupos:
        condicion = Q()
        for grupo in grupos:
            condicion |= Q(red=grupo['red'], permiso=grupo['permiso'], fecha=grupo['ultima'])
        for fila in recientes_.filter(condicion).order_by('-id').values(
                'red', 'canal', 'permiso', 'codigo', 'mensaje', 'origen', 'cliente_id', 'fecha', 'quien'):
            ultimos.setdefault((fila['red'], fila['permiso']), fila)
    nombres = {}
    for fila in recientes_.exclude(cuenta='').order_by('red', 'permiso', 'cuenta').values('red', 'permiso',
                                                                                            'cuenta').distinct():
        lista = nombres.setdefault((fila['red'], fila['permiso']), [])
        if fila['cuenta'] not in lista and len(lista) < 3:
            lista.append(fila['cuenta'])
    ids = {f['cliente_id'] for f in ultimos.values() if f['cliente_id']}
    usuarios = {u['pk']: (f"{u['first_name']} {u['last_name']}".strip() or u['username'])
                for u in get_user_model().objects.filter(pk__in=ids).values('pk', 'first_name', 'last_name',
                                                                            'username')} if ids else {}
    por_red = {}
    for grupo in grupos:
        ultimo = ultimos.get((grupo['red'], grupo['permiso']))
        if ultimo is None:
            continue
        red, permiso = grupo['red'], grupo['permiso']
        traduccion = traducir_guardado(ultimo)
        enlace, rotulo = _enlace(ultimo, traduccion)
        por_red.setdefault(red, []).append({
            'permiso': permiso or SIN_PERMISO, 'veces': grupo['veces'], 'cuentas': grupo['cuentas'],
            'clientes': grupo['clientes'], 'nombres': nombres.get((red, permiso), []), 'codigo': ultimo['codigo'],
            'probable': (red, permiso) in PERMISOS_PROBABLES and ultimo['codigo'] != CODIGO_SIN_CONCEDER,
            'mensaje': ultimo['mensaje'], 'fecha': ultimo['fecha'], 'origen': ORIGEN.get(ultimo['origen'], ''),
            'cliente': usuarios.get(ultimo['cliente_id'], ''), 'quien': traduccion['quien'],
            'quien_texto': traduccion['quien_texto'], 'siguiente': traduccion['siguiente'], 'enlace': enlace,
            'enlace_texto': rotulo,
        })
    redes = []
    for red in NOMBRE:
        if red in por_red:
            permisos = sorted(por_red[red], key=lambda p: (-p['veces'], p['permiso']))
            redes.append({'clave': red, 'nombre': NOMBRE[red], 'icono': ICONO[red], 'permisos': permisos,
                          'veces': sum(p['veces'] for p in permisos)})
    return {'redes': redes, 'total': sum(r['veces'] for r in redes), 'dias': DIAS, 'calculado': datetime.now()}


def _siguiente_sin_conceder(red):
    if red == 'tiktok':
        from tiktok.api_contenido import MENSAJES
        return MENSAJES['scope_not_authorized'][0]
    from importlib import import_module
    return import_module(f'{red}.servicio').FALTA_PERMISO


def traduccion_no_concedido(red, faltan, mensaje=''):
    """La traducción de un token al que le faltan permisos (lo dijo la red al conectar o al consultarlo)."""
    nombres = ', '.join(str(p).rsplit('/', 1)[-1] for p in faltan)
    return _resultado(red, nombres, CODIGO_SIN_CONCEDER, CLIENTE, _siguiente_sin_conceder(red),
                      mensaje or f'Al volver del inicio de sesión, {NOMBRE[red]} no concedió: {nombres}.')


def registrar_no_concedido(red, faltan, usuario_id):
    """La vuelta de conexión de una cuenta trajo el token sin todos los permisos pedidos: es un fallo del cliente."""
    try:
        traduccion = traduccion_no_concedido(red, faltan)
    except Exception as ex:
        logger.warning('fallos_permisos: no se pudo traducir la vuelta de %s (%s)', red, type(ex).__name__)
        return None
    return registrar(red, usuario_id=usuario_id, origen='conectar', traduccion=traduccion)


def registrar_no_aprobado(red, permisos, usuario_id):
    """La red rechazó la conexión porque la app de la plataforma no tiene aprobados los permisos pedidos (LinkedIn:
    `unauthorized_scope_error`): le toca a la plataforma. Devuelve la traducción, o None si no se pudo registrar."""
    traduccion = _resultado(red, ' '.join(permisos), CODIGO_NO_APROBADO, PLATAFORMA, SIGUIENTE_NO_APROBADO, '')
    return registrar(red, usuario_id=usuario_id, origen='conectar', traduccion=traduccion)


def traducir_guardado(fila):
    """La traducción de un fallo guardado a partir de su código (sin la respuesta cruda, que no se guarda). A quién le
    toca sale de lo que se decidió al registrarlo (`quien`), sin volver a leer la base."""
    red, codigo, permiso = fila['red'], str(fila['codigo'] or ''), fila['permiso']
    cliente = fila.get('quien') == CLIENTE
    if codigo == CODIGO_SIN_CONCEDER and red in NOMBRE:
        return _resultado(red, permiso, codigo, CLIENTE, _siguiente_sin_conceder(red), '')
    if codigo == CODIGO_NO_APROBADO and red in NOMBRE:
        return _resultado(red, permiso, codigo, PLATAFORMA, SIGUIENTE_NO_APROBADO, '')
    if red == 'meta':
        numeros = re.findall(r'\d+', codigo)
        error = {'code': int(numeros[0]) if numeros else None,
                 'error_subcode': int(numeros[1]) if len(numeros) > 1 else None}
        try:
            return _meta(error, permiso, 'aprobado' if cliente else '')
        except Exception as ex:
            logger.warning('fallos_permisos: no se pudo traducir un fallo guardado (%s)', type(ex).__name__)
            return _sin_traductor(red)
    partes = codigo.split()
    estado = int(partes[0]) if partes and partes[0].isdigit() else None
    motivo = partes[-1] if partes and not partes[-1].isdigit() else ''
    if red == 'tiktok':
        return traducir('tiktok', {'code': motivo}, estado, permiso)
    if red == 'youtube':
        return traducir('youtube', {'error': {'errors': [{'reason': motivo}]}} if motivo else {}, estado, permiso)
    if red == 'linkedin':
        try:
            return _linkedin({'code': motivo} if motivo else {}, estado, permiso, cliente)
        except Exception as ex:
            logger.warning('fallos_permisos: no se pudo traducir un fallo guardado (%s)', type(ex).__name__)
    return _sin_traductor(red)


def recientes():
    """{'redes': [...], 'total', 'dias'} de los fallos por permisos de los últimos `DIAS` días. Caché corta; si algo
    falla, None (la pestaña lo dice)."""
    from django.core.cache import cache
    try:
        guardado = cache.get(CACHE_RECIENTES)
    except Exception:
        guardado = None
    if guardado is not None:
        return guardado
    try:
        datos = _calcular()
    except Exception as ex:
        logger.warning('fallos_permisos: no se pudo armar la lista (%s)', type(ex).__name__)
        return None
    try:
        cache.set(CACHE_RECIENTES, datos, CACHE_SEG)
    except Exception:
        pass
    return datos
