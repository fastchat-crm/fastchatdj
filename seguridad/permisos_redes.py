"""Pestaña «Permisos» de TikTok, LinkedIn y YouTube en Conexiones de la plataforma: cada permiso, uno por uno.

Igual que la de Meta (`seguridad/permisos_meta.py`): por cada permiso que la plataforma pide al conectar una cuenta
(la constante `PERMISOS` de `tiktok/oauth.py`, `linkedin/oauth.py` y `youtube/oauth.py`; aquí no se repite la lista),
una fila con su nombre técnico, para qué lo usa la plataforma, su estado y de dónde sale ese estado.

Estado (`estado_de`), de la fuente más fuerte a la más débil:
1. La última comprobación con la red (botón «Comprobar», menos de `VIGENCIA_DIAS` días): Concedido o No concedido.
2. Los permisos que la red entregó con el token de las cuentas conectadas (`ConfigOAuthRed.scopes`).
3. La revisión de la app marcada a mano por el Administrador (en revisión, aprobado o rechazado, con fecha y nota):
   ninguna de las tres redes deja leer por API si aprobó la app para un permiso.
4. TikTok en Sandbox: la revisión no aplica (Sandbox no pasa por revisión; solo autorizan sus usuarios de prueba).
5. Desconocido.

«Comprobar» (`comprobar`) hace lecturas mínimas con una cuenta conectada (primero una de la administración): nunca
publica, envía ni borra nada en la red. En la base sí puede escribir lo mismo que el uso normal: `token_vigente` renueva
el token si está por vencer y, solo si la red lo rechaza para siempre (sin token de renovación o `invalid_grant`), deja
la cuenta para reconectar; un fallo pasajero (tiempo, red caída, 429, 5xx) no la marca. YouTube suma la unidad a su
cuota.
- YouTube: `GET https://oauth2.googleapis.com/tokeninfo` (los scopes del token; documentado en
  https://cloud.google.com/docs/authentication/token-types, que no indica que gaste cuota) y `channels.list?mine=true`
  (1 unidad de cuota).
- LinkedIn: `POST https://www.linkedin.com/oauth/v2/introspectToken` (activo y scopes separados por comas,
  https://learn.microsoft.com/en-us/linkedin/shared/authentication/token-introspection) y, si el permiso tiene lectura,
  `organizationAcls` (LinkedIn no ata ese endpoint a un scope: probablemente rw_organization_admin) o la última
  publicación de la página (r_organization_social).
- TikTok: no tiene introspección; el estado sale de los scopes que TikTok entregó al conectar y de la lectura del
  permiso: `GET /v2/user/info/` (user.info.basic), `POST /v2/video/list/` con un video (video.list) y
  `POST /v2/post/publish/creator_info/query/` (video.publish, solo lee las opciones de la cuenta).
  `w_organization_social`, `w_organization_social_feed` y `video.upload` solo se usan escribiendo, y un permiso nuevo
  sin lectura propia se comprueba igual: se dice lo que dice el token.
Solo un «token inválido» de la red (tokeninfo 400/401, introspección `active` falso) cuenta como falla; cualquier otra
respuesta (429, 5xx, sin respuesta) queda «No se pudo comprobar» para volver a intentar.
El resultado (sin tokens) se guarda en `conexion_<red>_permisos_comprobados` y la revisión manual en
`conexion_<red>_permisos_revision` (ParametroSistema, sin migración). Documentación:
.ai/docs/conexiones_plataforma.md § 10 duodecies.
"""
import json
import logging
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from django.db import transaction

logger = logging.getLogger(__name__)

REDES = ('tiktok', 'linkedin', 'youtube')
VIGENCIA_DIAS = 30
FRENO_SEG = 3
CONCEDIDO, NO_CONCEDIDO, EN_REVISION, NO_APLICA, DESCONOCIDO = (
    'concedido', 'no_concedido', 'en_revision', 'no_aplica_sandbox', 'desconocido')
TEXTO_ESTADO = {CONCEDIDO: 'Concedido', NO_CONCEDIDO: 'No concedido', EN_REVISION: 'En revisión',
                NO_APLICA: 'No aplica en Sandbox', DESCONOCIDO: 'Desconocido'}
INSIGNIA = {CONCEDIDO: 'bg-success', NO_CONCEDIDO: 'bg-danger', EN_REVISION: 'bg-info',
            NO_APLICA: 'bg-secondary', DESCONOCIDO: 'bg-secondary'}
CORRECTO, FALLA, SIN_COMPROBAR = 'concedido', 'no_concedido', 'sin_comprobar'
TITULO = {CORRECTO: 'Correcto', FALLA: 'Falla', SIN_COMPROBAR: 'No se pudo comprobar'}
REVISION = (('pendiente', 'Sin pedir'), ('en_revision', 'En revisión'), ('aprobado', 'Aprobado'),
            ('rechazado', 'Rechazado'))
TEXTO_REVISION = dict(REVISION)
URL_TOKENINFO = 'https://oauth2.googleapis.com/tokeninfo'
URL_INTROSPECCION = 'https://www.linkedin.com/oauth/v2/introspectToken'
TIEMPO = (3.05, 8)
YOUTUBE = 'https://www.googleapis.com/auth/youtube.force-ssl'
USO = {
    ('tiktok', 'user.info.basic'): 'Leer el nombre, la foto y el identificador de la cuenta para mostrarla conectada.',
    ('tiktok', 'video.list'): 'Listar los videos de la cuenta en Publicaciones y leer sus cifras.',
    ('tiktok', 'video.publish'): 'Publicar fotos y videos directamente desde el Planificador.',
    ('tiktok', 'video.upload'): 'Enviar videos y fotos como borrador a la app de TikTok de la cuenta.',
    ('linkedin', 'rw_organization_admin'): 'Saber qué páginas de empresa administra quien conecta y leer sus datos.',
    ('linkedin', 'r_organization_social'): 'Leer las publicaciones de la página.',
    ('linkedin', 'w_organization_social'): 'Publicar, editar y borrar publicaciones como la página.',
    ('linkedin', 'r_organization_social_feed'): 'Leer los comentarios, las reacciones y las cifras de las '
                                                'publicaciones de la página.',
    ('linkedin', 'w_organization_social_feed'): 'Responder, editar y borrar comentarios como la página.',
    ('youtube', YOUTUBE): 'Leer el canal, subir videos y leer y responder comentarios.',
}
LECTURA = {
    ('tiktok', 'user.info.basic'): 'leer el perfil de la cuenta',
    ('tiktok', 'video.list'): 'leer el último video de la cuenta',
    ('tiktok', 'video.publish'): 'leer las opciones de publicación de la cuenta, sin publicar nada',
    ('linkedin', 'rw_organization_admin'): 'leer las páginas que administra la cuenta',
    ('linkedin', 'r_organization_social'): 'leer la última publicación de la página',
    ('youtube', YOUTUBE): 'leer el canal',
}
SOLO_ESCRIBIENDO = {
    ('tiktok', 'video.upload'): 'TikTok solo usa este permiso al enviar un borrador; MensajerIA no envía nada para '
                                'comprobarlo.',
    ('linkedin', 'w_organization_social'): 'LinkedIn solo usa este permiso al publicar; MensajerIA no publica nada '
                                           'para comprobarlo.',
    ('linkedin', 'w_organization_social_feed'): 'LinkedIn solo usa este permiso al comentar; MensajerIA no comenta '
                                                'nada para comprobarlo.',
}
SIN_LECTURA = 'MensajerIA todavía no tiene una lectura propia para este permiso.'
PROBABLE = {('linkedin', 'rw_organization_admin'): 'LinkedIn no ata la lectura de páginas a un permiso: probablemente '
                                                   'es rw_organization_admin.'}
SIN_RESPUESTA = 'vuelve a intentarlo en unos minutos.'
APP_REVIEW = {
    'tiktok': 'TikTok for Developers › tu app › App review',
    'linkedin': 'LinkedIn Developers › tu app › Products (Community Management API)',
    'youtube': 'Google Cloud › Google Auth Platform › Verification Center',
}


def corto(nombre):
    return str(nombre).rsplit('/', 1)[-1]


def clave(nombre):
    """Clave segura para el navegador (solo minúsculas y _): user.info.basic → user_info_basic."""
    return re.sub(r'[^a-z_]', '_', corto(nombre).lower())


def permisos_de(red):
    """Los permisos que la plataforma pide al conectar una cuenta de la red (`permisos_pedidos()` de su `oauth.py` si la
    tiene, como LinkedIn con su interruptor de comentarios; si no, la constante `PERMISOS`)."""
    from whatsapp.cuentas_oauth import modulo
    oauth = modulo(red, 'oauth')
    pedidos = getattr(oauth, 'permisos_pedidos', None)
    return tuple(pedidos() if pedidos else oauth.PERMISOS)


def por_clave(red, valor):
    return next((p for p in permisos_de(red) if clave(p) == valor), None)


def _llave(red, nombre):
    from seguridad import conexiones
    return conexiones._clave(red, nombre)


def llave_comprobados(red):
    return _llave(red, 'permisos_comprobados')


def llave_revision(red):
    return _llave(red, 'permisos_revision')


def _validar(red, valor):
    from seguridad import conexiones
    if red not in REDES:
        raise conexiones.ErrorDeValidacion({'red': 'Esta red tiene su propia pestaña de permisos.'})
    permiso = por_clave(red, valor)
    if not permiso:
        raise conexiones.ErrorDeValidacion({'permiso': 'Ese permiso no está en la lista.'})
    return permiso


def _cuentas_guardadas(red):
    """[{'scopes': set, 'nombre', 'fecha'}] de las cuentas conectadas de la red, en una consulta."""
    from whatsapp.models import ConfigOAuthRed
    filas = (ConfigOAuthRed.objects.filter(red=red, status=True, sesion__status=True, sesion__activo=True)
             .order_by('-id').values('scopes', 'cuenta_nombre', 'fecha_modificacion', 'fecha_registro')[:200])
    return [{'scopes': set(str(f['scopes'] or '').replace(',', ' ').split()), 'nombre': f['cuenta_nombre'] or '',
             'fecha': f['fecha_modificacion'] or f['fecha_registro']} for f in filas]


def cuenta_para(red):
    """La `ConfigOAuthRed` con la que se comprueba (primero una de la administración), o None. Lee la base."""
    from seguridad.perfiles import es_administrador_plataforma
    from whatsapp.models import ConfigOAuthRed
    filas = list(ConfigOAuthRed.objects.filter(red=red, status=True, sesion__status=True, sesion__activo=True,
                                               sesion__estado='conectado')
                 .select_related('sesion', 'sesion__usuario').order_by('-id')[:30])
    filas.sort(key=lambda c: not (c.sesion.usuario and es_administrador_plataforma(c.sesion.usuario)))
    return filas[0] if filas else None


def _momento(valor):
    from seguridad import conexiones
    return conexiones._momento(valor)


def _cuando(momento):
    return f'{momento:%d/%m/%Y} a las {momento:%H:%M}'


def _vista_comprobacion(dato):
    from seguridad import conexiones
    if not isinstance(dato, dict) or dato.get('resultado') not in TITULO:
        return None
    fecha = _momento(dato.get('fecha'))
    if not fecha:
        return None
    return {'resultado': dato['resultado'], 'titulo': TITULO[dato['resultado']],
            'texto': conexiones._texto(dato.get('texto'), 600), 'fecha': fecha,
            'quien': conexiones._texto(dato.get('quien'), 80), 'cuenta': conexiones._texto(dato.get('cuenta'), 80),
            'codigo': conexiones._texto(dato.get('codigo'), 60), 'mensaje': conexiones._texto(dato.get('mensaje'), 300),
            'arregla': conexiones._texto(dato.get('arregla'), 120),
            'siguiente': conexiones._texto(dato.get('siguiente'), 400),
            'vigente': fecha >= datetime.now() - timedelta(days=VIGENCIA_DIAS)}


def _vista_revision(dato):
    from seguridad import conexiones
    if not isinstance(dato, dict) or dato.get('estado') not in TEXTO_REVISION or dato.get('estado') == 'pendiente':
        return None
    return {'estado': dato['estado'], 'texto': TEXTO_REVISION[dato['estado']],
            'fecha': conexiones._fecha(dato.get('fecha')),
            'nota': conexiones._texto(dato.get('nota'), conexiones.LARGO_NOTA),
            'quien': conexiones._texto(dato.get('quien'), 80)}


def aprobado_a_mano(red, permiso):
    from seguridad import conexiones
    dato = conexiones._json(conexiones._filas(), llave_revision(red)).get(permiso)
    return isinstance(dato, dict) and dato.get('estado') == 'aprobado'


def estado_de(comprobacion, cuentas, permiso, revision, sandbox):
    """(estado, de dónde sale) de un permiso. Ver el orden en la cabecera del módulo."""
    if comprobacion and comprobacion['vigente'] and comprobacion['resultado'] in (CORRECTO, FALLA):
        quien = f" por {comprobacion['quien']}" if comprobacion['quien'] else ''
        con = f" con {comprobacion['cuenta']}" if comprobacion['cuenta'] else ''
        return (CONCEDIDO if comprobacion['resultado'] == CORRECTO else NO_CONCEDIDO,
                f"Comprobado con la red el {_cuando(comprobacion['fecha'])}{quien}{con}.")
    con_scopes = [c for c in cuentas if c['scopes']]
    if con_scopes:
        faltan = [c for c in con_scopes if permiso not in c['scopes']]
        if not faltan:
            return CONCEDIDO, (f'La red lo concedió a las {len(con_scopes)} cuentas conectadas (permisos guardados '
                               'al conectar).' if len(con_scopes) > 1 else
                               f"La red lo concedió a {con_scopes[0]['nombre'] or 'la cuenta conectada'} (permisos "
                               'guardados al conectar).')
        nombres = ', '.join(c['nombre'] for c in faltan[:3] if c['nombre'])
        return NO_CONCEDIDO, (f'Falta en {len(faltan)} de {len(con_scopes)} cuentas conectadas'
                              f"{': ' + nombres if nombres else ''} (permisos guardados al conectar).")
    if revision:
        cuando = f" el {revision['fecha']:%d/%m/%Y}" if revision['fecha'] else ''
        quien = f" por {revision['quien']}" if revision['quien'] else ''
        estado = {'en_revision': EN_REVISION, 'aprobado': CONCEDIDO, 'rechazado': NO_CONCEDIDO}[revision['estado']]
        return estado, f"Revisión de la app marcada a mano como «{revision['texto']}»{cuando}{quien}."
    if sandbox:
        return NO_APLICA, ('TikTok está en Sandbox: la app no pasa por revisión y solo autorizan sus usuarios de '
                           'prueba. Todavía no hay cuentas conectadas.')
    return DESCONOCIDO, 'Nadie conectó una cuenta todavía y no hay una revisión marcada a mano.'


def contexto(red, filas, fallos=None):
    """Lo que pinta la pestaña Permisos de la red. Una consulta a la base (las cuentas conectadas)."""
    from seguridad import conexiones
    comprobados = conexiones._json(filas, llave_comprobados(red))
    revisiones = conexiones._json(filas, llave_revision(red))
    sandbox = red == 'tiktok' and conexiones.entorno_tiktok(filas) == conexiones.TIKTOK_SANDBOX
    cuentas = _cuentas_guardadas(red)
    conteo = {}
    for grupo in (fallos or {}).get('redes') or []:
        if grupo['clave'] == red:
            conteo = {p['permiso']: p['veces'] for p in grupo['permisos']}
    lista = []
    for permiso in permisos_de(red):
        comprobacion = _vista_comprobacion(comprobados.get(permiso))
        revision = _vista_revision(revisiones.get(permiso))
        estado, fuente = estado_de(comprobacion, cuentas, permiso, revision, sandbox)
        guardada = revisiones.get(permiso) if isinstance(revisiones.get(permiso), dict) else {}
        lista.append({
            'nombre': permiso, 'corto': corto(permiso), 'clave': clave(permiso), 'uso': USO.get((red, permiso), ''),
            'lectura': LECTURA.get((red, permiso), ''), 'solo_escribiendo': SOLO_ESCRIBIENDO.get((red, permiso), ''),
            'estado': estado, 'estado_texto': TEXTO_ESTADO[estado], 'insignia': INSIGNIA[estado], 'fuente': fuente,
            'comprobacion': comprobacion, 'revision': revision,
            'revision_estado': guardada.get('estado') if guardada.get('estado') in TEXTO_REVISION else 'pendiente',
            'revision_fecha': conexiones._fecha(guardada.get('fecha')),
            'revision_nota': conexiones._texto(guardada.get('nota'), conexiones.LARGO_NOTA),
            'fallos': conteo.get(corto(permiso), 0) + (conteo.get(permiso, 0) if corto(permiso) != permiso else 0),
        })
    return {'red': red, 'permisos': lista, 'cuentas': len(cuentas), 'sandbox': sandbox,
            'concedidos': sum(p['estado'] == CONCEDIDO for p in lista), 'total': len(lista),
            'opciones_revision': REVISION, 'donde_revision': APP_REVIEW[red]}


def _resultado(estado, texto, cuenta=None, usuario=None, traduccion=None):
    traduccion = traduccion or {}
    quien = (getattr(usuario, 'get_full_name', lambda: '')() or getattr(usuario, 'username', '') or '')[:80]
    return {'resultado': estado, 'texto': texto[:600], 'fecha': datetime.now().isoformat(timespec='seconds'),
            'quien': quien, 'cuenta': _nombre(cuenta)[:80], 'codigo': traduccion.get('codigo', ''),
            'mensaje': traduccion.get('mensaje', ''), 'arregla': traduccion.get('quien_texto', ''),
            'siguiente': traduccion.get('siguiente', '')}


def _nombre(cuenta):
    if cuenta is None:
        return ''
    return str(cuenta.cuenta_nombre or cuenta.cuenta_usuario or f'Cuenta {cuenta.sesion_id}')


def _scopes_de_la_red(red, cuenta):
    """(scopes, activo, fuente) que la red dice del token; (None, None, texto) si la red no lo deja leer."""
    from whatsapp.cuentas_oauth import credenciales, json_de, modulo, pedir
    if red == 'youtube':
        respuesta = pedir('GET', f'{URL_TOKENINFO}?{urlencode({"access_token": cuenta.access_token})}',
                          modulo('youtube', 'oauth').HOSTS, tiempo=TIEMPO)
        cuerpo = json_de(respuesta)
        if respuesta.status_code in (400, 401):
            return set(), False, 'Google (tokeninfo)'
        if respuesta.status_code != 200:
            return None, None, f'Google no respondió a tokeninfo (HTTP {respuesta.status_code}): {SIN_RESPUESTA}'
        return set(str(cuerpo.get('scope') or '').split()), True, 'Google (tokeninfo)'
    if red == 'linkedin':
        datos = credenciales('linkedin')
        respuesta = pedir('POST', URL_INTROSPECCION, modulo('linkedin', 'oauth').HOSTS, tiempo=TIEMPO,
                          data={'client_id': datos['client_id'], 'client_secret': datos['client_secret'],
                                'token': cuenta.access_token},
                          headers={'Content-Type': 'application/x-www-form-urlencoded'})
        cuerpo = json_de(respuesta)
        if respuesta.status_code != 200:
            return None, None, (f'LinkedIn no respondió a la introspección del token (HTTP {respuesta.status_code}): '
                                f'{SIN_RESPUESTA}')
        activo = bool(cuerpo.get('active')) and str(cuerpo.get('status') or 'active') == 'active'
        return set(str(cuerpo.get('scope') or '').replace(',', ' ').split()), activo, 'LinkedIn (introspección)'
    guardados = set(str(cuenta.scopes or '').replace(',', ' ').split())
    return (guardados or None), None, 'TikTok, al conectar (TikTok no tiene una consulta de los permisos del token)'



def _leer_permiso(red, permiso, cuenta):
    """La lectura mínima que ejercita el permiso. Lanza `ErrorRed` si la red la rechaza."""
    if red == 'youtube':
        from youtube.servicio import ServicioYouTube
        ServicioYouTube(cuenta).canal()
    elif red == 'linkedin':
        from linkedin.servicio import ServicioLinkedIn
        servicio = ServicioLinkedIn(cuenta)
        if permiso == 'rw_organization_admin':
            servicio.paginas()
        elif permiso == 'r_organization_social':
            servicio._llamar('GET', 'posts?' + urlencode({'author': cuenta.cuenta_id, 'q': 'author', 'count': 1}),
                             'posts', cabeceras={'X-RestLi-Method': 'FINDER'})
    else:
        from tiktok.api_contenido import ClienteTikTok
        cliente = ClienteTikTok(cuenta)
        {'user.info.basic': cliente.perfil, 'video.list': lambda: cliente.videos(cuantos=1),
         'video.publish': cliente.opciones_de_publicacion}[permiso]()


def calcular(red, permiso, usuario=None):
    """El resultado de comprobar un permiso, sin guardarlo. Solo lecturas en la red."""
    from seguridad import fallos_permisos
    from whatsapp.cuentas_oauth import ErrorRed, token_vigente
    cuenta = cuenta_para(red)
    nombre_red = fallos_permisos.NOMBRE[red]
    if cuenta is None:
        return _resultado(SIN_COMPROBAR, f'No hay ninguna cuenta de {nombre_red} conectada para comprobarlo: conecta '
                                         'una en Conectar redes y vuelve a comprobar.', usuario=usuario)
    con = _nombre(cuenta) + ('' if cuenta.sesion.usuario and _es_admin(cuenta.sesion.usuario) else ', de un cliente')
    corto_ = corto(permiso)
    probable = f' {PROBABLE[(red, permiso)]}' if (red, permiso) in PROBABLE else ''
    with fallos_permisos.con_origen('comprobacion'):
        try:
            token_vigente(cuenta)
            scopes, activo, fuente = _scopes_de_la_red(red, cuenta)
            if scopes is None and activo is None and red in ('youtube', 'linkedin'):
                return _resultado(SIN_COMPROBAR, f'{fuente} ({con}).', cuenta, usuario)
            if activo is False:
                traduccion = fallos_permisos.traducir(red, {}, 401, permiso)
                return _resultado(FALLA, f'{fuente.split(" (")[0]} dice que el token de {con} no está activo.',
                                  cuenta, usuario, traduccion)
            if scopes is not None and permiso not in scopes:
                traduccion = fallos_permisos.traduccion_no_concedido(
                    red, [permiso], f'Según {fuente}, el token no tiene {corto_}.')
                return _resultado(FALLA, f'Según {fuente}, el token de {con} no tiene {corto_}.', cuenta, usuario,
                                  traduccion)
            if (red, permiso) not in LECTURA:
                aviso = SOLO_ESCRIBIENDO.get((red, permiso), SIN_LECTURA)
                if scopes is None:
                    return _resultado(SIN_COMPROBAR, f'{aviso} La cuenta {con} no guardó sus permisos al conectar: '
                                                     'vuelve a conectarla.', cuenta, usuario)
                return _resultado(CORRECTO, f'Según {fuente}, el token de {con} tiene {corto_}. {aviso}', cuenta,
                                  usuario)
            _leer_permiso(red, permiso, cuenta)
        except ErrorRed as error:
            traduccion = getattr(error, 'traduccion', None)
            if traduccion:
                return _resultado(FALLA, f'{nombre_red} no dejó {LECTURA.get((red, permiso), "leer")} ({con}): '
                                         f'{error.mensaje}{probable}', cuenta, usuario, traduccion)
            if error.reconectar:
                traduccion = fallos_permisos.traducir(red, {}, 401, permiso)
                return _resultado(FALLA, f'{con} perdió el acceso: {error.mensaje}', cuenta, usuario, traduccion)
            return _resultado(SIN_COMPROBAR, f'{nombre_red} no respondió con un resultado claro ({con}): '
                                             f'{error.mensaje}', cuenta, usuario)
    origen = f' Permisos del token según {fuente}.' if scopes is not None else ''
    if red == 'youtube':
        origen += ' Gastó 1 unidad de la cuota diaria de YouTube.'
    return _resultado(CORRECTO, f'{nombre_red} respondió bien a {LECTURA[(red, permiso)]} ({con}).{origen}{probable}',
                      cuenta, usuario)


def _es_admin(usuario):
    from seguridad.perfiles import es_administrador_plataforma
    return es_administrador_plataforma(usuario)


def _guardar(red, llave, permiso, dato, etiqueta):
    from seguridad import conexiones
    with transaction.atomic():
        guardados = conexiones._json(conexiones._filas(), llave)
        guardados[permiso] = dato
        conexiones._guardar_fila(llave, json.dumps(guardados, ensure_ascii=False),
                                 f"Conexión {conexiones._DEFINICION[red]['nombre']}: {etiqueta}")


def comprobar(red, valor, usuario=None):
    """Comprueba un permiso, guarda el resultado (sin tokens) y lo devuelve con su vista. La red se consulta fuera de
    toda transacción; solo el guardado va en un `transaction.atomic()` corto."""
    permiso = _validar(red, valor)
    try:
        resultado = calcular(red, permiso, usuario)
    except Exception as ex:
        logger.warning('permisos_redes: %s/%s no se pudo comprobar (%s)', red, corto(permiso), type(ex).__name__)
        resultado = _resultado(SIN_COMPROBAR, 'Falló la consulta en el servidor. Vuelve a intentarlo.',
                               usuario=usuario)
    _guardar(red, llave_comprobados(red), permiso, resultado, 'permisos comprobados uno por uno')
    return permiso, _vista_comprobacion(resultado)


def guardar_revision(red, valor, estado, fecha, nota, usuario):
    """La revisión de la app para un permiso, marcada a mano (la red no deja leerla): estado, fecha y nota."""
    from seguridad import conexiones
    permiso = _validar(red, valor)
    if estado not in TEXTO_REVISION:
        raise conexiones.ErrorDeValidacion({'estado': 'Elige un estado de la lista.'})
    dia = None
    if estado != 'pendiente':
        texto = str(fecha or '').strip()
        dia = conexiones._fecha(texto) if texto else date.today()
        if dia is None:
            raise conexiones.ErrorDeValidacion({'fecha': 'Usa una fecha válida.'})
        if dia > date.today():
            raise conexiones.ErrorDeValidacion({'fecha': 'La fecha no puede ser futura.'})
    quien = (getattr(usuario, 'get_full_name', lambda: '')() or getattr(usuario, 'username', '') or '')[:80]
    _guardar(red, llave_revision(red), permiso, {
        'estado': estado, 'fecha': dia.isoformat() if dia else '',
        'nota': conexiones._texto(nota, conexiones.LARGO_NOTA), 'quien': quien,
        'actualizado': datetime.now().isoformat(timespec='seconds')}, 'revisión de permisos marcada a mano')
    return permiso, TEXTO_REVISION[estado]


def freno(red, valor):
    """True si pasaron FRENO_SEG desde la última comprobación de ese permiso (`cache.add`)."""
    from django.core.cache import cache
    try:
        return bool(cache.add(f'permisos_redes:freno:{red}:{valor}', 1, FRENO_SEG))
    except Exception:
        return True
