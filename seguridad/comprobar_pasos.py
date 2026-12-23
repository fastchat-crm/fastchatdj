"""Botón de cada paso de la pestaña Estado de Instagram (inicio unificado), TikTok, LinkedIn y YouTube.

Pedido del dueño (2026-12-06): "no tienes los botones para comprobar cada cosa; en cada red te está faltando".
Cada paso de `conexiones._comprobacion` es automático (botón «Comprobar», solo lectura) o manual (botón «Marcar como
hecho», confirmación de la persona). El último resultado de cada paso se guarda en `conexion_<red>_comprobacion_pasos`
(ParametroSistema, sin migración): {paso: {'resultado', 'texto', 'fecha'}} para los automáticos y
{paso: {'resultado': 'a_mano', 'quien', 'fecha'}} para los manuales.

| Paso | Cómo se comprueba |
|---|---|
| Credenciales cargadas | `probar_credenciales` del juego en uso (canje de un código inventado o acceso de app; en Instagram, el Config ID por formato y con el App ID y el App Secret de Meta cargados: «Comprobado» solo por deducción, con una cuenta conectada con el inicio unificado) |
| Primera cuenta conectada (inicio unificado) | una cuenta activa con `ConfigInstagram.via='unificado'` (Meta aceptó el Config ID y la URL de retorno al conectarla); sin la URL de retorno en el sistema o sin cuenta, no está listo. Al conectar la primera cuenta, `instagram/funciones_unificado.confirmar_pestana` corre este «Comprobar» y el de Credenciales |
| URI de redirección (LinkedIn, YouTube) | pide la pantalla de autorización con nuestro `redirect_uri`, sin seguir redirecciones ni iniciar sesión: el error `redirect_uri_mismatch` (o el de LinkedIn) frente a la pantalla de inicio de sesión |
| Dominio (YouTube, TikTok) | el archivo de verificación de `VERIFICACION_DOMINIO_DIR` responde igual en la raíz del sitio |
| YouTube Data API v3 habilitada | `channels.list?mine=true` (1 unidad) con el token del último canal conectado: `accessNotConfigured` = no habilitada |
| Permiso concedido (YouTube, LinkedIn) | scopes guardados del último token en `ConfigOAuthRed`, sin llamar a la red |
| Business Messaging API (TikTok, opcional) | con el App ID y el Secret cargados, la consulta de webhooks de TikTok API for Business (`conexiones._probar_tiktok_mensajeria`); sin cargar, queda "sin configurar" |
| Última comprobación / webhook | `conexiones.probar_conexion` |
| Marca (YouTube, parcial) | la página principal, la privacidad y las condiciones responden 200 en el sitio; Branding no se puede leer |
| Usuarios de prueba (YouTube, deducción) | un canal conectado con acceso vigente: en «Testing» solo se conectan usuarios de prueba |
| App en producción (YouTube, deducción) | Google renovó el acceso de un canal más de 7 días después del consentimiento (en «Testing» vence a los 7 días); fechas en `ConfigOAuthRed.datos` (`cuentas_oauth.MARCA_CONSENTIMIENTO`, `MARCA_RENOVACION`) |
| Ampliación de cuota (YouTube, deducción) | el contador propio de `youtube/cuota.py` pasó hoy de 10.000 unidades sin `quotaExceeded` |
| Nivel Development y app verificada (LinkedIn, deducción) | una página conectada responde y tiene los permisos de organización |
| Verificación de Google, nivel Standard de LinkedIn | no hay forma documentada de leerlo: «Comprobar» explica por qué y muestra lo que ve el sistema |
| Revisión de la app de TikTok (Live, deducción) | una cuenta cuyo acceso es del par de Producción cargado ahora (`cuentas_oauth.MARCA_ENTORNO` y `MARCA_CLAVE`) responde a una lectura: TikTok no da acceso a sus APIs hasta aprobar la app |
| Auditoría de Content Posting (TikTok, deducción) | lo que ya se guardó: una publicación con id público (TikTok solo lo da si es pública) o el código `unaudited_client_can_only_post_to_private_accounts` en `FalloPermisoRed` |
| Trámites de Meta | verificación del negocio (`GET /{business-id}?fields=verification_status`), permisos aprobados en App Review (`GET /{app-id}/permissions`), modo Live (deducción: una persona, token USER o PAGE, que no está en `GET /{app-id}/roles` ni entre los usuarios de prueba autorizó una cuenta de un cliente, con ids comprobados comparables con una cuenta de la administración) y URL de retorno (deducción: una conexión correcta de un cliente) |

Nada escribe en las redes. Textos fijos: nunca un token, un secreto ni la respuesta cruda.
Documentación: .ai/docs/conexiones_plataforma.md § 10 undecies, § 10 quaterdecies y § 10 quindecies.
"""
import json
import logging
import os
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

NOMBRE = 'comprobacion_pasos'
COMPROBADO, NO_LISTO, SIN_COMPROBAR, A_MANO = 'comprobado', 'no_listo', 'sin_comprobar', 'a_mano'
TITULO = {COMPROBADO: 'Comprobado', NO_LISTO: 'No está listo', SIN_COMPROBAR: 'No se pudo comprobar'}
ESTADO_ITEM = {COMPROBADO: 'ok', NO_LISTO: 'falta'}
REDES = ('tiktok', 'linkedin', 'youtube')
# Instagram (Instagram Login) no tiene «Probar conexión» ni trámites: solo sus pasos propios de `AUTOMATICOS`.
REDES_CON_PASOS = REDES + ('instagram',)
# Meta tiene su propia pestaña Estado (`estado_meta`): aquí solo se comprueban sus trámites.
REDES_CON_TRAMITES = REDES_CON_PASOS + ('meta',)
TIEMPO_CORTO = (3.05, 5)
DIRECTORIO_VERIFICACION = '/home/fastchat/verificacion_dominio'
PREFIJO_ARCHIVO = {'youtube': 'google', 'tiktok': 'tiktok'}
SIN_RED = 'La red no respondió a tiempo. Vuelve a intentarlo en unos minutos.'
DIAS_TESTING = 7
CUOTA_POR_DEFECTO = 10000
PAGINAS_MARCA = ('sitio', 'privacidad', 'terminos')
# Pasos que llaman a la red y no tienen otro freno: la vista no deja repetirlos antes de `FRENO_PRUEBA_SEG` (por red y
# paso, para todos los usuarios), así no se gasta cuota de la red de más.
CON_FRENO = (('tiktok', 'revision_app'), ('meta', 'verificacion_negocio'), ('meta', 'acceso_avanzado'),
             ('meta', 'app_publicada'))
CODIGO_SIN_AUDITAR = 'unaudited_client_can_only_post_to_private_accounts'
LIMITE_ROLES = 100
CUENTAS_META_POR_TIPO = 2
# «App en modo Live» no empieza una lectura a Meta si ya pasaron más de estos segundos: con el tiempo máximo de una
# lectura (`conexiones.TIEMPO_MAXIMO`, 3,05 + 6 s) termina antes de los 20 s del AJAX de la pantalla.
PLAZO_META_LIVE_SEG = 10
# Largo del texto guardado de cada resultado (antes se cortaba en `LARGO_ANTERIOR`, a veces a mitad de palabra) y
# cuántos nombres sueltos guarda (los permisos sin aprobar de App Review van aparte, como lista, y se pintan enteros).
LARGO_RESULTADO = 600
LARGO_ANTERIOR = 400
MAX_LISTA = 40


def _sin_cuenta(red):
    from seguridad.conexiones import _DEFINICION
    return (SIN_COMPROBAR, f"Nadie ha conectado todavía una cuenta de {_DEFINICION[red]['nombre']}: conecta una en "
                           'Conectar redes y vuelve a comprobar.')


def _ultima_cuenta(red):
    from whatsapp.models import ConfigOAuthRed
    return (ConfigOAuthRed.objects.filter(red=red, status=True, sesion__status=True)
            .select_related('sesion').order_by('-id').first())


def _cuentas_conectadas(red):
    """Las últimas 50 cuentas activas de la red, con su sesión y su responsable (para las deducciones de YouTube)."""
    from whatsapp.models import ConfigOAuthRed
    return list(ConfigOAuthRed.objects.filter(red=red, status=True, sesion__status=True, sesion__activo=True)
                .select_related('sesion__usuario').order_by('-pk')[:50])


def _cuantas_conectadas(red):
    from whatsapp.models import ConfigOAuthRed
    return ConfigOAuthRed.objects.filter(red=red, status=True, sesion__status=True, sesion__activo=True).count()


def _de_la_administracion(config):
    from seguridad.perfiles import es_administrador_plataforma
    usuario = getattr(config.sesion, 'usuario', None)
    return bool(usuario and es_administrador_plataforma(usuario))


def _cuenta_y_duenio(config):
    from seguridad.conexiones import _texto
    return (f'«{_texto(config.cuenta_nombre or config.cuenta_id, 60)}»'
            f"{' (de la administración)' if _de_la_administracion(config) else ' (de un cliente)'}")


def _credenciales(red, filas):
    from seguridad import conexiones, probar_credenciales as pc
    bloque = {'tiktok': conexiones.GRUPO_DE_ENTORNO[conexiones.entorno_tiktok(filas)],
              'instagram': 'unificado'}.get(red, 'principal')
    estado, texto = pc.PRUEBAS[(red, bloque)](filas)
    return {pc.FUNCIONA: COMPROBADO, pc.FALLA: NO_LISTO}.get(estado, SIN_COMPROBAR), texto


def _prueba(red, _filas):
    """«Última comprobación correcta»: corre la misma prueba de «Probar conexión» (`conexiones.probar_conexion`, que la
    guarda) y resume el resultado en la fila. La vista le aplica el mismo freno por red y por usuario que a «Probar»."""
    from seguridad import conexiones
    resultado = conexiones.probar_conexion(red)
    todos = resultado.get('pasos') or []
    listos = sum(1 for p in todos if p.get('estado') == 'ok')
    resumen = f'{listos} de {len(todos)} puntos listos'
    if resultado['resultado'] == conexiones.SI:
        avisos = len(todos) - listos
        return COMPROBADO, (f'La prueba de conexión pasó ahora: {resumen}'
                            + (f'; {avisos} para revisar en la pestaña Prueba.' if avisos else '.'))
    pasos = [p for p in todos if p.get('estado') == 'falta'] or [p for p in todos if p.get('estado') != 'ok']
    motivo = (pasos[0].get('detalle') or pasos[0].get('texto')) if pasos else 'sin detalle'
    if resultado['resultado'] == conexiones.SIN_COMPROBAR:
        return SIN_COMPROBAR, f'No se pudo comprobar ahora ({resumen}): {motivo}'
    return NO_LISTO, f'La prueba de conexión falló ahora ({resumen}): {motivo} Revisa la pestaña Prueba.'


def _scopes(red, _filas, permisos):
    cuenta = _ultima_cuenta(red)
    if not cuenta:
        return _sin_cuenta(red)
    concedidos = set(str(cuenta.scopes or '').replace(',', ' ').split())
    if not concedidos:
        return SIN_COMPROBAR, ('La última cuenta conectada no guardó los permisos concedidos: vuelve a conectarla '
                               'para leerlos.')
    faltan = [p.rsplit('/', 1)[-1] for p in permisos if p not in concedidos]
    momento = cuenta.fecha_modificacion or cuenta.fecha_registro
    cuando = f'{momento:%d/%m/%Y}' if momento else ''
    if faltan:
        return NO_LISTO, (f"La última cuenta conectada{' el ' + cuando if cuando else ''} no recibió "
                          f"{', '.join(faltan)}: añádelo en la consola y vuelve a conectar la cuenta.")
    nombres = ', '.join(p.rsplit('/', 1)[-1] for p in permisos)
    return COMPROBADO, f"La red concedió {nombres} a la última cuenta conectada{' el ' + cuando if cuando else ''}."


def _permisos(red, filas):
    from whatsapp.cuentas_oauth import modulo
    return _scopes(red, filas, modulo(red, 'oauth').PERMISOS)


def _api_youtube(_red, _filas):
    from whatsapp.cuentas_oauth import ErrorRed, token_vigente
    from youtube.servicio import ServicioYouTube
    cuenta = _ultima_cuenta('youtube')
    if not cuenta:
        return _sin_cuenta('youtube')
    try:
        token_vigente(cuenta)
        ServicioYouTube(cuenta).canal()
    except ErrorRed as error:
        if error.motivo in ('accessNotConfigured', 'SERVICE_DISABLED'):
            return NO_LISTO, ('Google responde que YouTube Data API v3 no está habilitada en el proyecto '
                              '(accessNotConfigured): habilítala en la Biblioteca de APIs.')
        if error.reconectar:
            return SIN_COMPROBAR, ('El último canal conectado perdió el acceso: vuelve a conectarlo y comprueba de '
                                   'nuevo.')
        return SIN_COMPROBAR, f'YouTube no respondió con un resultado claro ({error.motivo or error.estado}).'
    return COMPROBADO, 'YouTube Data API v3 respondió a una lectura del último canal conectado.'


def _pedir(url):
    import requests
    try:
        return requests.get(url, timeout=TIEMPO_CORTO, allow_redirects=False,
                            headers={'User-Agent': 'Mozilla/5.0 (comprobacion de configuracion)'}), ''
    except requests.Timeout:
        return None, SIN_RED
    except requests.RequestException:
        return None, 'No se pudo llegar a la red desde el servidor.'


def _redirect(red, _filas):
    from whatsapp.cuentas_oauth import ErrorRed, credenciales, modulo, url_retorno
    try:
        retorno = url_retorno(red)
        url = modulo(red, 'oauth').url_autorizacion(credenciales(red), retorno, 'comprobacion', '')
    except ErrorRed as error:
        return NO_LISTO, str(error)
    respuesta, fallo = _pedir(url)
    if respuesta is None:
        return SIN_COMPROBAR, fallo
    destino = respuesta.headers.get('Location', '')
    texto = f'{destino} {respuesta.text[:20000]}'.lower()
    if 'redirect_uri_mismatch' in texto or 'redirect_uri does not match' in texto or \
            'invalid_redirect_uri' in texto or 'error=redirect_uri' in texto:
        return NO_LISTO, f'La red no tiene registrada la URL de retorno {retorno}: cópiala en su consola.'
    if 'invalid_client' in texto or 'deleted_client' in texto:
        return NO_LISTO, 'La red no reconoce el Client ID guardado: revisa Credenciales.'
    if respuesta.status_code in (301, 302, 303) and destino:
        return COMPROBADO, f'La red aceptó la URL de retorno {retorno} y pasó a su pantalla de inicio de sesión.'
    return SIN_COMPROBAR, (f'La red respondió sin un resultado claro (estado HTTP {respuesta.status_code}): la URL de '
                           'retorno no se comprobó.')


def _dominio(red, _filas):
    from seguridad.conexiones import base_publica
    base = base_publica()
    if not base:
        return NO_LISTO, 'El sitio no tiene una dirección pública https configurada.'
    carpeta = getattr(settings, 'VERIFICACION_DOMINIO_DIR', DIRECTORIO_VERIFICACION)
    try:
        nombres = sorted(n for n in os.listdir(carpeta) if n.startswith(PREFIJO_ARCHIVO[red]))
    except OSError:
        nombres = []
    if not nombres:
        return NO_LISTO, (f'No hay archivo de verificación de dominio de {PREFIJO_ARCHIVO[red].capitalize()} en el '
                          'servidor: descárgalo de la consola y súbelo a la raíz del sitio.')
    try:
        with open(os.path.join(carpeta, nombres[0]), 'rb') as archivo:
            esperado = archivo.read(4096).strip()
    except OSError:
        return SIN_COMPROBAR, 'No se pudo leer el archivo de verificación en el servidor.'
    url = f'{base}/{nombres[0]}'
    respuesta, fallo = _pedir(url)
    if respuesta is None:
        return SIN_COMPROBAR, fallo
    if respuesta.status_code == 200 and respuesta.content[:4096].strip() == esperado:
        return COMPROBADO, f'El archivo de verificación responde en {url}.'
    return NO_LISTO, f'{url} no devuelve el archivo de verificación (estado HTTP {respuesta.status_code}).'


def _youtube_urls(red, filas):
    estado, texto = _redirect(red, filas)
    if estado != COMPROBADO:
        return estado, texto
    estado_dominio, texto_dominio = _dominio(red, filas)
    return estado_dominio, f'{texto} {texto_dominio}'


def _tiktok_urls(red, filas):
    estado, texto = _dominio(red, filas)
    return estado, texto + (' El Redirect URI no lo deja leer TikTok: se confirma al conectar la primera cuenta.'
                            if estado == COMPROBADO else '')


def _tiktok_mensajeria(_red, filas):
    from seguridad import conexiones
    datos = conexiones.credenciales_de('tiktok', filas)
    if not (datos.get('business_app_id') and datos.get('business_secret')):
        return SIN_COMPROBAR, ('Sin configurar: es opcional. Carga el App ID y el Secret de TikTok API for Business '
                               'cuando TikTok te dé acceso y vuelve a comprobar.')
    primero = conexiones._probar_tiktok_mensajeria(filas)[1][0]
    if primero['estado'] == 'ok':
        return COMPROBADO, ('TikTok aceptó el App ID y el Secret en la consulta de Business Messaging API: el acceso '
                            'responde.')
    if primero['detalle'] in conexiones.FALLO_DE_RED.values():
        return SIN_COMPROBAR, primero['detalle']
    return NO_LISTO, primero['detalle']


def _marca(red, _filas):
    """Comprobación parcial de Branding: las páginas públicas que Google pide responden 200 en el sitio. El nombre, el
    logo y el correo de soporte no se pueden leer."""
    from seguridad.conexiones import _DEFINICION, base_publica
    base = base_publica()
    if not base:
        return NO_LISTO, 'El sitio no tiene una dirección pública https configurada.'
    for dato in _DEFINICION[red]['datos']:
        if dato['clave'] not in PAGINAS_MARCA:
            continue
        url = base + dato['ruta']
        respuesta, fallo = _pedir(url)
        if respuesta is None:
            return SIN_COMPROBAR, fallo
        if respuesta.status_code != 200:
            return NO_LISTO, (f"{dato['etiqueta']} ({url}) no responde (estado HTTP {respuesta.status_code}): Google "
                              'la pide en Branding.')
    return COMPROBADO, ('Comprobación parcial: la página principal, la política de privacidad y las condiciones '
                        'responden en el sitio. Google no deja leer Branding (nombre, logo y correo de soporte): '
                        'revísalos en la consola.')


def _usuarios_prueba(red, _filas):
    """Deducción: un canal conectado con acceso vigente. En «Testing» solo pueden conectarse los usuarios de prueba."""
    from seguridad.conexiones import cuenta_oauth_para_probar
    from whatsapp.cuentas_oauth import ErrorRed, enmascarar, token_vigente
    config, con = cuenta_oauth_para_probar(red)
    if config is None:
        return _sin_cuenta(red)
    try:
        token_vigente(config)
    except ErrorRed as error:
        return SIN_COMPROBAR, f'{enmascarar(error.mensaje)} {con} Sin un acceso que funcione no se puede deducir.'
    return COMPROBADO, ('Deducción: el canal conectado tiene un acceso vigente de Google. En «Testing» solo se conectan '
                        'los usuarios de prueba, así que esa cuenta lo es o la app ya está en producción. Google no '
                        f'deja leer la lista. {con}')


def _marca_de_tiempo(config, nombre):
    """Fecha guardada en `ConfigOAuthRed.datos`, en la misma forma (con o sin zona) que `timezone.now()`."""
    from seguridad.conexiones import _momento
    momento = _momento((config.datos or {}).get(nombre) if isinstance(config.datos, dict) else None)
    if momento is None:
        return None
    if timezone.is_aware(momento) and not settings.USE_TZ:
        return timezone.make_naive(momento)
    if timezone.is_naive(momento) and settings.USE_TZ:
        return timezone.make_aware(momento)
    return momento


def _dia(momento):
    return f'{timezone.localtime(momento) if timezone.is_aware(momento) else momento:%d/%m/%Y}'


def _publicada_por(config, consentimiento, renovado):
    return COMPROBADO, (f'Deducción: Google renovó el {_dia(renovado)} el acceso de {_cuenta_y_duenio(config)}, '
                        f'conectado el {_dia(consentimiento)}. En «Testing» esa autorización vence a los 7 '
                        'días, así que la app está en producción (o es de uso interno). Google no deja leer el estado.')


def _app_publicada(red, _filas):
    """Deducción documentada: con la app en «Testing», Google vence la autorización a los 7 días del consentimiento
    (developers.google.com/identity/protocols/oauth2#expiration). Si renovó el acceso de un canal más de 7 días después
    de conectarlo, la app no está en «Testing». Las fechas las guarda `cuentas_oauth` en `ConfigOAuthRed.datos`.
    Solo cuentas activas, primero las de la administración; el texto dice de quién es la cuenta. Antes prueba (y renueva
    si hace falta, sin gastar cuota de YouTube) la de consentimiento más antiguo, de la administración si hay."""
    from whatsapp.cuentas_oauth import MARCA_CONSENTIMIENTO, MARCA_RENOVACION, ErrorRed, enmascarar, token_vigente
    cuentas = sorted((c for c in _cuentas_conectadas(red) if c.refresh_token),
                     key=lambda config: not _de_la_administracion(config))
    if not cuentas:
        return _sin_cuenta(red)
    limite = timedelta(days=DIAS_TESTING)
    fechadas = []
    for config in cuentas:
        consentimiento = _marca_de_tiempo(config, MARCA_CONSENTIMIENTO)
        renovado = _marca_de_tiempo(config, MARCA_RENOVACION)
        if consentimiento and renovado and renovado - consentimiento > limite:
            return _publicada_por(config, consentimiento, renovado)
        if consentimiento:
            fechadas.append((consentimiento, config))
    if not fechadas:
        return SIN_COMPROBAR, ('Los canales se conectaron antes de que se guardara la fecha de conexión: reconecta uno y '
                               'vuelve a comprobar pasados 7 días. Google no deja leer el estado de publicación.')
    consentimiento, config = min(fechadas, key=lambda par: (not _de_la_administracion(par[1]), par[0]))
    nombre = _cuenta_y_duenio(config)
    if timezone.now() - consentimiento <= limite:
        return SIN_COMPROBAR, (f'Todavía no hay evidencia: {nombre} se conectó el '
                               f'{_dia(consentimiento)}. Si Google sigue renovando su acceso '
                               'pasados 7 días, la app no está en «Testing». Google no deja leer el estado.')
    try:
        token_vigente(config)
    except ErrorRed as error:
        if error.reconectar:
            return SIN_COMPROBAR, (f'Google no renovó el acceso de {nombre}, conectado el '
                                   f'{_dia(consentimiento)}. Pasa en «Testing» a los 7 días, pero '
                                   'también si la persona quitó el acceso: revisa Audience, reconecta y vuelve a '
                                   'comprobar pasados 7 días.')
        return SIN_COMPROBAR, enmascarar(error.mensaje)
    renovado = _marca_de_tiempo(config, MARCA_RENOVACION)
    if renovado and renovado - consentimiento > limite:
        return _publicada_por(config, consentimiento, renovado)
    return SIN_COMPROBAR, (f'El acceso de {nombre} sigue vigente y Google todavía no lo renovó desde que se guarda '
                           'esa fecha: vuelve a comprobar cuando venza (dura poco, normalmente una hora).')


def _verificacion_app(red, _filas):
    """Sin comprobación posible: Google no tiene una API que diga si verificó la app. Muestra lo que ve el sistema."""
    canales = _cuantas_conectadas(red)
    return SIN_COMPROBAR, (f'Google no deja leer si verificó la app: no hay una API para eso. Lo que ve el sistema: '
                           f'{canales} canal{"es" if canales != 1 else ""} conectado{"s" if canales != 1 else ""}. Si al '
                           'conectar un canal aparece «Google no verificó esta app», todavía no está aprobada; '
                           'Google avisa la respuesta por correo y en Verification Center.')


def _auditoria_cuota(_red, _filas):
    """Deducción: el contador propio (`youtube/cuota.py`) pasó hoy de las 10.000 unidades diarias por defecto sin que
    YouTube respondiera `quotaExceeded`. Google no documenta una consulta de la cuota asignada con estas credenciales."""
    from whatsapp import estado_compartido
    from youtube import cuota
    uso = cuota.uso()
    agotada = estado_compartido.get(cuota._clave_agotada(cuota.GENERAL, cuota.dia_pacifico()))
    if uso['usado'] > CUOTA_POR_DEFECTO and not agotada:
        return COMPROBADO, (f"Deducción: hoy el contador propio reservó {uso['usado']} unidades sin que YouTube "
                            'respondiera quotaExceeded, más que las 10.000 diarias que da por defecto. Google no deja '
                            'leer la cuota asignada.')
    return SIN_COMPROBAR, ('Google no deja leer la cuota asignada con estas credenciales. Hoy van '
                           f"{uso['usado']} de {uso['limite']} unidades (contador propio). Si YouTube atiende más de "
                           '10.000 en un día, «Comprobar» lo deduce.')


def _evidencia_linkedin(red):
    """(estado, texto) de la deducción del nivel Development, con freno por red como `conexiones.freno_de_prueba`:
    durante `FRENO_PRUEBA_SEG` se reutiliza la última lectura (así «Comprobar todo» llama a LinkedIn una sola vez para
    los dos pasos) y, si otra comprobación la está haciendo, no se vuelve a llamar. None si no hay página conectada."""
    from django.core.cache import cache
    from seguridad.conexiones import FRENO_PRUEBA_SEG
    clave = f'conexiones:freno:evidencia:{red}'
    try:
        guardada = cache.get(clave)
        libre = guardada is None and cache.add(clave + ':candado', 1, FRENO_PRUEBA_SEG)
    except Exception:
        guardada, libre = None, True
    if isinstance(guardada, dict):
        return tuple(guardada['evidencia']) if guardada.get('evidencia') else None
    if not libre:
        return SIN_COMPROBAR, ('Otra comprobación está leyendo LinkedIn en este momento: espera unos segundos y vuelve '
                               'a comprobar.')
    evidencia = _leer_evidencia_linkedin(red)
    try:
        cache.set(clave, {'evidencia': list(evidencia) if evidencia else None}, FRENO_PRUEBA_SEG)
    except Exception:
        pass
    return evidencia


def _leer_evidencia_linkedin(red):
    """Una página conectada que responde (`organizationAcls`) y tiene los permisos de organización."""
    from linkedin.oauth import PERMISOS
    from seguridad.conexiones import _paso_cuenta_oauth, cuenta_oauth_para_probar
    elegida = cuenta_oauth_para_probar(red)
    config, con = elegida
    if config is None:
        return None
    paso, _hay = _paso_cuenta_oauth(red, elegida)
    if paso['estado'] != 'ok':
        return SIN_COMPROBAR, f"No se pudo leer la página conectada: {paso['detalle']}"
    concedidos = set(str(config.scopes or '').replace(',', ' ').split())
    faltan = [p for p in PERMISOS if p not in concedidos]
    if not concedidos:
        return SIN_COMPROBAR, f'La página no guardó los permisos concedidos: reconéctala para leerlos. {con}'
    if faltan:
        return SIN_COMPROBAR, f"LinkedIn no concedió {', '.join(faltan)}: no se puede deducir el nivel. {con}"
    return COMPROBADO, f"{', '.join(PERMISOS)} concedidos y la página respondió. {con}"


def _nivel_desarrollo(red, _filas):
    evidencia = _evidencia_linkedin(red)
    if evidencia is None:
        return _sin_cuenta(red)
    estado, texto = evidencia
    if estado != COMPROBADO:
        return estado, texto
    return COMPROBADO, (f'Deducción: {texto} Esos permisos de organización solo llegan con un producto de Marketing '
                        'aprobado (Community Management API u otro). LinkedIn no deja leer el nivel.')


def _app_verificada(red, _filas):
    evidencia = _evidencia_linkedin(red)
    if evidencia is None:
        return _sin_cuenta(red)
    estado, texto = evidencia
    if estado != COMPROBADO:
        return estado, texto
    return COMPROBADO, (f'Deducción: {texto} LinkedIn exige que la Página verifique la app antes de aprobar el nivel '
                        'Development de Community Management API. LinkedIn no deja leer la verificación.')


def _nivel_estandar(red, _filas):
    """Sin comprobación posible: LinkedIn no deja leer el nivel y no publica los límites de Standard."""
    paginas = _cuantas_conectadas(red)
    return SIN_COMPROBAR, ('LinkedIn no deja leer el nivel de la app ni publica los límites de Standard, así que no se '
                           f'puede deducir. Lo que ve el sistema: {paginas} página{"s" if paginas != 1 else ""} '
                           f'conectada{"s" if paginas != 1 else ""}. Development admite 500 llamadas al día por app; el '
                           'uso real está en Analytics de tu app en el portal de LinkedIn.')


def _datos_de(config):
    return config.datos if isinstance(getattr(config, 'datos', None), dict) else {}


def _tiktok_live(red, filas):
    """Deducción: TikTok dice que no hay acceso a sus APIs hasta que aprueba la app
    (developers.tiktok.com/doc/getting-started-faq). Una cuenta cuyo último canje o renovación se hizo con el par de
    Producción que está guardado ahora (`cuentas_oauth.MARCA_ENTORNO` y `MARCA_CLAVE`, los 4 últimos caracteres del Client
    key) y que responde ahora a una lectura de su perfil (`user.info.basic`) prueba que esa app de Producción tiene una
    revisión aprobada (Live). TikTok no deja leer el estado. Primero una cuenta de la administración; renueva el acceso
    si hace falta, como el uso normal, y vuelve a mirar las marcas después."""
    from seguridad import conexiones, fallos_permisos
    from tiktok.api_contenido import ClienteTikTok
    from whatsapp.cuentas_oauth import MARCA_CLAVE, MARCA_ENTORNO, ErrorRed, enmascarar, token_vigente
    if conexiones.entorno_tiktok(filas) == conexiones.TIKTOK_SANDBOX:
        return SIN_COMPROBAR, ('El entorno en uso es Sandbox: ahí no hace falta la revisión y no se puede deducir. '
                               'Cuando TikTok apruebe la app, cambia a Producción en Credenciales y vuelve a comprobar.')
    if conexiones.clave_de_sandbox_en_produccion(filas):
        return SIN_COMPROBAR, conexiones.CLAVE_DE_SANDBOX
    clave = str(conexiones.credenciales_de('tiktok', filas).get('client_key') or '').strip()
    if len(clave) < 8:
        return SIN_COMPROBAR, 'Falta el Client key de Producción en Credenciales: sin él no se puede deducir.'

    def del_par_actual(config):
        datos = _datos_de(config)
        return datos.get(MARCA_ENTORNO) == conexiones.TIKTOK_PRODUCCION and datos.get(MARCA_CLAVE) == clave[-4:]

    cuentas = _cuentas_conectadas(red)
    if not cuentas:
        return _sin_cuenta(red)
    de_produccion = sorted((c for c in cuentas if del_par_actual(c) and getattr(c.sesion, 'estado', '') == 'conectado'),
                           key=lambda config: not _de_la_administracion(config))
    if not de_produccion:
        return SIN_COMPROBAR, ('Ninguna cuenta conectada tiene guardado que se conectó con el Client key de Producción '
                               'que está cargado ahora: se anota al conectarla y cada vez que TikTok renueva su acceso '
                               '(cada 24 horas). Vuelve a comprobar mañana o reconecta una cuenta. TikTok no deja leer el '
                               'estado de la revisión.')
    config = de_produccion[0]
    nombre = _cuenta_y_duenio(config)
    try:
        with fallos_permisos.con_origen('comprobacion'):
            token_vigente(config)
            ClienteTikTok(config).perfil()
    except ErrorRed as error:
        return SIN_COMPROBAR, (f'{enmascarar(error.mensaje)} No se pudo leer {nombre}: sin una lectura que funcione no '
                               'se puede deducir.')
    if not del_par_actual(config):
        return SIN_COMPROBAR, (f'El acceso de {nombre} se renovó y ya no consta que sea del Client key de Producción '
                               'cargado ahora: no se puede deducir.')
    return COMPROBADO, (f'Deducción: el acceso de {nombre} es del Client key de Producción cargado ahora y TikTok '
                        'respondió a una lectura de su perfil. TikTok no da acceso a sus APIs hasta aprobar la app, así '
                        'que esa app de Producción tiene una revisión aprobada (Live). TikTok no deja leer el estado.')


def _sin_zona(momento):
    if momento is not None and timezone.is_aware(momento):
        return timezone.make_naive(momento)
    return momento


def _evidencia_auditoria():
    """(última publicación pública, último rechazo por falta de auditoría, publicaciones con «Todo el mundo» que
    salieron sin id público), de lo que ya guardó el Planificador. Solo lee la base. El rechazo sale del código de
    error que guardó `fallos_permisos.registrar` (`FalloPermisoRed.codigo`, «<estado HTTP> <código>»), no del texto."""
    from django.db.models import Max
    from seguridad.models import FalloPermisoRed
    from whatsapp.models import DestinoPublicacion
    destinos = DestinoPublicacion.objects.filter(status=True, red='tiktok')
    publica = (destinos.filter(estado='publicada').exclude(id_externo='').order_by('-publicada_en')
               .values_list('publicada_en', flat=True).first())
    rechazo = (FalloPermisoRed.objects.filter(status=True, red='tiktok', codigo__endswith=CODIGO_SIN_AUDITAR)
               .aggregate(m=Max('fecha'))['m'])
    privadas = 0
    for destino in (destinos.filter(estado='publicada', id_externo='').select_related('publicacion')
                    .order_by('-publicada_en')[:20]):
        opciones = destino.publicacion.opciones_red if isinstance(destino.publicacion.opciones_red, dict) else {}
        tiktok = opciones.get('tiktok') if isinstance(opciones.get('tiktok'), dict) else {}
        privadas += tiktok.get('privacidad') == 'PUBLIC_TO_EVERYONE' and tiktok.get('modo') != 'borrador'
    return _sin_zona(publica), _sin_zona(rechazo), privadas


def _tiktok_auditoria(_red, _filas):
    """Deducción con lo que ya guardó el Planificador, sin llamar a TikTok: TikTok solo devuelve el id público de una
    publicación (`publicaly_available_post_id`) cuando es pública y pasó la moderación, y las apps sin auditar solo
    publican en «Solo yo» (developers.tiktok.com/doc/content-sharing-guidelines). Una publicación con id público prueba
    la auditoría; el error `unaudited_client_can_only_post_to_private_accounts` (Direct Post API) prueba que falta. Manda
    lo más reciente."""
    publica, rechazo, privadas = _evidencia_auditoria()
    if publica and (rechazo is None or publica >= rechazo):
        return COMPROBADO, (f'Deducción: la publicación del {_dia(publica)} salió pública: TikTok devolvió su id público, '
                            'que solo da cuando lo publicado es público y pasó la moderación. Las apps sin auditar solo '
                            'publican en «Solo yo». TikTok no deja leer la auditoría.')
    if rechazo:
        return NO_LISTO, (f'TikTok respondió {CODIGO_SIN_AUDITAR} el {_dia(rechazo)}: la auditoría de Content Posting '
                          'API no está aprobada y solo se puede publicar en cuentas privadas. Pídela en TikTok for '
                          'Developers.')
    extra = (f' {privadas} publicaci{"ones" if privadas != 1 else "ón"} con «Todo el mundo» salieron sin id público: '
             'TikTok las dejó privadas (falta la auditoría) o la moderación no terminó.') if privadas else ''
    return SIN_COMPROBAR, ('Todavía no hay evidencia. Publica desde el Planificador una pieza en TikTok con «Todo el '
                           'mundo»: si sale pública, la auditoría está aprobada; si TikTok la rechaza, no. TikTok no deja '
                           f'leer la auditoría.{extra}')


def _app_de_meta():
    """(app_id, App Token) de las credenciales de Meta, o ('', '') si falta el App ID o el App Secret."""
    from seguridad import conexiones
    _fila, app_id, secreto, _origen = conexiones._meta_actual()
    return (app_id, f'{app_id}|{secreto}') if app_id and secreto else ('', '')


SIN_APP_META = 'Faltan el App ID o el App Secret de Meta en Credenciales: sin ellos no se puede preguntar a Meta.'


def _meta_verificacion(_red, _filas):
    """Directo: `GET /{business-id}?fields=verification_status` con el System User Token
    (`permisos_meta._verificacion_del_negocio`, la misma lectura de «Comprobar con Meta»)."""
    from seguridad import conexiones, permisos_meta as pm
    fila, _app_id, _secreto, _origen = conexiones._meta_actual()
    business_id = (getattr(fila, 'business_id', '') or '').strip() if fila else ''
    token = (getattr(fila, 'system_user_token', '') or '').strip() if fila else ''
    falta = [nombre for nombre, valor in (('el Business Manager ID', business_id), ('el System User Token', token))
             if not valor]
    if falta:
        return SIN_COMPROBAR, (f"Para leer la verificación hace falta {' y '.join(falta)} en Credenciales: Meta la da "
                               'con GET /{business-id}?fields=verification_status y un token del negocio.')
    estado = pm._verificacion_del_negocio(business_id, token)
    if estado == pm.VERIFICADO:
        return COMPROBADO, 'Meta dice que el negocio dueño de la app está verificado (verification_status: verified).'
    if estado == pm.EN_REVISION:
        return NO_LISTO, 'Meta dice que la verificación del negocio está en revisión: espera su respuesta.'
    if estado == pm.SIN_VERIFICAR:
        return NO_LISTO, ('Meta dice que el negocio no está verificado: empieza o retoma la verificación en el '
                          'Business Manager.')
    return SIN_COMPROBAR, ('Meta no devolvió la verificación: revisa que el Business Manager ID sea el del negocio '
                           'dueño de la app y que el System User Token sea de ese negocio.')


def _meta_acceso_avanzado(_red, _filas):
    """Directo: `GET /{app-id}/permissions` con el App Token (`permisos_meta._permisos_de_la_app`, la misma lectura de la
    pestaña Permisos): `live` es aprobado en la revisión. Cuentan los permisos no opcionales del catálogo."""
    from seguridad import permisos_meta as pm
    app_id, app_token = _app_de_meta()
    if not app_id:
        return SIN_COMPROBAR, SIN_APP_META
    estados, motivo = pm._permisos_de_la_app(app_id, app_token)
    if motivo:
        return SIN_COMPROBAR, motivo
    requeridos = [p['nombre'] for p in pm.CATALOGO if not p['opcional']]
    sin_aprobar = [n for n in requeridos if estados.get(n) != pm.APROBADO]
    if sin_aprobar:
        return NO_LISTO, (f'Meta dice que {len(sin_aprobar)} de {len(requeridos)} permisos que usan tus clientes no '
                          'están aprobados en App Review (abajo, cada uno). Pídelos en App Review > Permissions and '
                          'Features.'), sin_aprobar
    return COMPROBADO, (f'Meta dice que los {len(requeridos)} permisos que usan tus clientes están aprobados en App '
                        'Review (estado live en /{app-id}/permissions).')


def _ids_de_meta(app_id, app_token, edge, campo):
    """Ids de `GET /{app-id}/<edge>` con el App Token (`roles`: personas con rol, campo `user`; `accounts`: usuarios de
    prueba, campo `id`, pidiendo solo `fields=id` para que Meta no mande sus tokens), o None si Meta no los dio completos
    (error, respuesta rara o más de una página)."""
    from meta.urls import build_graph_url
    from seguridad import conexiones
    parametros = {'access_token': app_token, 'limit': LIMITE_ROLES}
    if campo == 'id':
        parametros['fields'] = 'id'
    estado, cuerpo, fallo = conexiones._consultar(build_graph_url(f'/{app_id}/{edge}'), parametros)
    if fallo or estado != 200 or not isinstance(cuerpo, dict) or not isinstance(cuerpo.get('data'), list):
        return None
    paginas = cuerpo.get('paging') if isinstance(cuerpo.get('paging'), dict) else {}
    if paginas.get('next'):
        return None
    return {str(f.get(campo) or '') for f in cuerpo['data'] if isinstance(f, dict) and f.get(campo)}


def _persona_del_token(token, app_id, app_token):
    """El id de la persona que autorizó el token (`debug_token`), o '' si no es válido, es de otra app o no es de una
    persona. Solo cuentan `type` USER, o PAGE con `user_id` (el de quien dio la página); un SYSTEM_USER (conexión de un
    clic o token pegado a mano) o un `type` que no venga no dicen nada de quién autorizó. La referencia de debug_token no
    lista `type`; la guía de depuración de tokens lo muestra («"type":"USER"»)."""
    from meta.urls import build_graph_url
    from seguridad import conexiones
    estado, cuerpo, fallo = conexiones._consultar(build_graph_url('/debug_token'),
                                                  {'input_token': token, 'access_token': app_token})
    datos = cuerpo.get('data') if not fallo and estado == 200 and isinstance(cuerpo, dict) else None
    if not isinstance(datos, dict) or datos.get('is_valid') is not True or str(datos.get('app_id') or '') != app_id:
        return ''
    if str(datos.get('type') or '').upper() not in ('USER', 'PAGE'):
        return ''
    return str(datos.get('user_id') or '')


def _meta_live(_red, _filas):
    """Deducción: en modo Development Meta solo deja pedir permisos a personas con rol en la app
    (developers.facebook.com/docs/development/build-and-test/app-modes). Si el token de una cuenta de un cliente lo
    autorizó una persona (`debug_token` type USER, o PAGE con `user_id`) que no está en `GET /{app-id}/roles` ni entre
    los usuarios de prueba (`GET /{app-id}/accounts`), la app está en modo Live. Solo las cuentas de clientes pueden
    probarlo: las de la administración (también las páginas con token pegado a mano, que solo puede cargar la
    administración) sirven únicamente para comprobar que los ids son comparables (una suya cuyo `user_id` SÍ está en
    /roles); sin esa prueba no se deduce nada. Se saltan el usuario del sistema y los números dados de alta a mano.
    Para en la primera evidencia y no empieza una lectura después de `PLAZO_META_LIVE_SEG`. Meta no deja leer el
    modo."""
    import time
    from seguridad import permisos_meta as pm
    inicio = time.monotonic()
    app_id, app_token = _app_de_meta()
    if not app_id:
        return SIN_COMPROBAR, SIN_APP_META
    cuentas = [c for c in pm.cuentas_a_probar(CUENTAS_META_POR_TIPO)
               if c['tipo'] != 'sistema' and c['token'] and not c.get('manual')]
    propias = [c for c in cuentas if c['propia']]
    ajenas = [c for c in cuentas if not c['propia']]
    if not ajenas:
        return SIN_COMPROBAR, ('Ningún cliente ha conectado todavía una página, una cuenta de Instagram o un número por '
                               'inicio de sesión: solo una cuenta de un cliente puede probar el modo Live (la '
                               'administración tiene rol en la app). Meta no deja leer el modo de la app.')
    tarde = (SIN_COMPROBAR, 'Meta tardó demasiado en responder. Vuelve a intentarlo en unos minutos.')

    def a_tiempo():
        return time.monotonic() - inicio < PLAZO_META_LIVE_SEG

    roles = _ids_de_meta(app_id, app_token, 'roles', 'user')
    if not roles:
        return SIN_COMPROBAR, 'Meta no devolvió completas las personas con rol en la app. Vuelve a intentarlo.'
    if not a_tiempo():
        return tarde
    de_prueba = _ids_de_meta(app_id, app_token, 'accounts', 'id')
    if de_prueba is None:
        return SIN_COMPROBAR, 'Meta no devolvió completos los usuarios de prueba de la app. Vuelve a intentarlo.'
    comparables = False
    for cuenta in propias:
        if not a_tiempo():
            return tarde
        if _persona_del_token(cuenta['token'], app_id, app_token) in roles:
            comparables = True
            break
    if not comparables:
        return SIN_COMPROBAR, ('No se puede deducir: hace falta una página o cuenta conectada por alguien de la '
                               'administración que tenga rol en la app, para comprobar que Meta da el mismo id en /roles '
                               'y en debug_token. Conecta una con tu usuario de Facebook y vuelve a comprobar. Meta no '
                               'deja leer el modo de la app.')
    for cuenta in ajenas:
        if not a_tiempo():
            return tarde
        usuario = _persona_del_token(cuenta['token'], app_id, app_token)
        if usuario and usuario not in roles and usuario not in de_prueba:
            return COMPROBADO, (f"Deducción: la cuenta «{cuenta['nombre']}» de un cliente la autorizó una persona sin rol "
                                'en la app ni usuario de prueba. En modo Development Meta solo deja pedir permisos a '
                                'personas con rol, así que la app está en modo Live. Ojo: si a esa persona le quitaron '
                                'el rol después de conectar, esto no vale. Meta no deja leer el modo.')
    return SIN_COMPROBAR, ('Las cuentas de clientes conectadas las autorizaron personas con rol en la app o usuarios de '
                           'prueba (o Meta no dejó leer quién): eso no prueba el modo Live. Se deduce cuando conecte una '
                           'cuenta un cliente sin rol.')


def _meta_urls(_red, filas):
    """Deducción sin llamar a Meta: la app no deja leer sus «Valid OAuth Redirect URIs» (el nodo Application no tiene ese
    campo) y Meta exige el modo estricto, que solo acepta las URL de esa lista
    (developers.facebook.com/docs/facebook-login/security/). La última conexión correcta de un cliente por cada vuelta
    (`estado_meta.marcar_conexion`) prueba que Meta aceptó esa URL de retorno; no prueba los «Allowed domains». Cuentan
    las vueltas de lo que está configurado. El dominio sale de los ajustes del servidor (`base_publica`), que no guardan
    cuándo cambió: una conexión de antes de un cambio de dominio seguiría contando."""
    from seguridad import conexiones, estado_meta
    fila = conexiones._meta_actual()[0]
    retorno = next(d['ruta'] for d in conexiones._DEFINICION['meta']['datos'] if d['clave'] == 'oauth')
    usadas = []
    if fila and getattr(fila, 'config_id', ''):
        usadas.append(('la conexión de un clic de WhatsApp', estado_meta.LLAVE_UN_CLIC, retorno))
    if conexiones.configs_login_meta(filas).get('config_paginas'):
        usadas.append(('Facebook e Instagram', estado_meta.LLAVE_LOGIN, conexiones.RUTA_RETORNO_PAGINAS))
    if not usadas:
        return SIN_COMPROBAR, ('Todavía no hay un Config ID cargado (ni el de WhatsApp ni el de páginas): ninguna URL de '
                               'retorno está en uso. Meta no deja leer las URL registradas.')
    confirmadas, faltan = [], []
    for nombre, llave, ruta in usadas:
        momento = estado_meta._fecha(filas.get(llave))
        (confirmadas if momento else faltan).append(f'{ruta} ({nombre}' + (f', {momento:%d/%m/%Y})' if momento else ')'))
    if not faltan:
        return COMPROBADO, (f"Deducción: Meta aceptó la URL de retorno {', '.join(confirmadas)} en la última conexión "
                            'correcta de un cliente. Meta exige el modo estricto, que solo acepta las URL registradas. '
                            'Esto no prueba los «Allowed domains». Meta no deja leer la lista.')
    return SIN_COMPROBAR, (f"Sin confirmar todavía: {', '.join(faltan)}. Se confirma sola con la primera conexión correcta "
                           'de un cliente por esa vuelta. Meta no deja leer las URL registradas.'
                           + (f" Ya confirmada: {', '.join(confirmadas)}." if confirmadas else ''))


def _instagram_cuenta(_red, _filas):
    """Instagram (inicio unificado): la comprobación real del Config ID y de la URL de retorno es conectar la primera
    cuenta, porque Meta no tiene una consulta que los valide sin una. Comprobado si hay una cuenta activa conectada con
    el inicio unificado (`ConfigInstagram` con `via='unificado'`): al conectarla, Meta aceptó el código de esa
    configuración con esa URL de retorno. Sin llamar a la red."""
    from seguridad import conexiones
    from whatsapp.models import ConfigInstagram
    if not conexiones._ruta_activa(conexiones.RUTA_RETORNO_UNIFICADO):
        return NO_LISTO, ('Todavía no se puede conectar ninguna cuenta: el sistema no atiende la URL de retorno del '
                          'inicio unificado. Hasta entonces el Config ID solo se revisa por su formato.')
    cuentas = ConfigInstagram.objects.filter(via='unificado', status=True, sesion__status=True)
    ultima = cuentas.order_by('-pk').values_list('username', 'ig_user_id').first()
    if ultima is None:
        return NO_LISTO, ('Nadie ha conectado todavía una cuenta con el inicio unificado: conéctala en Redes conectadas '
                          '› Instagram › «Conectar con Instagram» y vuelve a comprobar.')
    nombre = f'@{ultima[0]}' if ultima[0] else ultima[1]
    return COMPROBADO, (f'Hay {cuentas.count()} cuenta(s) conectada(s) con el inicio unificado (la última, {nombre}): '
                        'Meta aceptó el Config ID y la URL de retorno al conectarla. Si cambiaste el Config ID '
                        'después, vuelve a conectar una cuenta para confirmarlo.')


AUTOMATICOS = {
    'credenciales': _credenciales,
    ('instagram', 'credenciales'): _credenciales,
    ('instagram', 'cuenta_conectada'): _instagram_cuenta,
    'prueba': _prueba,
    'webhook': _prueba,
    ('youtube', 'api_habilitada'): _api_youtube,
    ('youtube', 'permiso_youtube'): _permisos,
    ('youtube', 'urls_registradas'): _youtube_urls,
    ('linkedin', 'permisos_auth'): _permisos,
    ('linkedin', 'urls_registradas'): _redirect,
    ('tiktok', 'urls_registradas'): _tiktok_urls,
    ('tiktok', 'mensajeria_beta'): _tiktok_mensajeria,
    ('youtube', 'marca'): _marca,
    ('youtube', 'usuarios_prueba'): _usuarios_prueba,
    ('youtube', 'app_publicada'): _app_publicada,
    ('youtube', 'verificacion_app'): _verificacion_app,
    ('youtube', 'auditoria_cuota'): _auditoria_cuota,
    ('linkedin', 'app_verificada'): _app_verificada,
    ('linkedin', 'nivel_desarrollo'): _nivel_desarrollo,
    ('linkedin', 'nivel_estandar'): _nivel_estandar,
    ('tiktok', 'revision_app'): _tiktok_live,
    ('tiktok', 'auditoria_publicacion'): _tiktok_auditoria,
    ('meta', 'urls_registradas'): _meta_urls,
    ('meta', 'verificacion_negocio'): _meta_verificacion,
    ('meta', 'acceso_avanzado'): _meta_acceso_avanzado,
    ('meta', 'app_publicada'): _meta_live,
}


def funcion(red, paso):
    return AUTOMATICOS.get((red, paso)) or (AUTOMATICOS.get(paso) if red in REDES else None)


def freno(red, paso):
    """True si se puede comprobar ya: los pasos de `CON_FRENO` no se repiten antes de `FRENO_PRUEBA_SEG` (cerrojo por
    red y paso, `cache.add`). Los demás pasos siempre pasan; si la caché falla, también."""
    from django.core.cache import cache
    from seguridad.conexiones import FRENO_PRUEBA_SEG
    if (red, paso) not in CON_FRENO:
        return True
    try:
        return bool(cache.add(f'conexiones:freno:paso:{red}:{paso}', 1, FRENO_PRUEBA_SEG))
    except Exception:
        return True


def soltar_freno(red, paso):
    """Libera el cerrojo de `freno` cuando la petición no llega a comprobar (el cupo la rechazó)."""
    from django.core.cache import cache
    if (red, paso) not in CON_FRENO:
        return
    try:
        cache.delete(f'conexiones:freno:paso:{red}:{paso}')
    except Exception:
        return


def llave(red):
    from seguridad import conexiones
    return conexiones._clave(red, NOMBRE)


def _guardar(red, paso, dato):
    from seguridad import conexiones
    with transaction.atomic():
        guardados = conexiones._json(conexiones._filas(), llave(red))
        if dato is None:
            guardados.pop(paso, None)
        else:
            guardados[paso] = dato
        conexiones._guardar_fila(llave(red), json.dumps(guardados, ensure_ascii=False),
                                 f"Conexión {conexiones._DEFINICION[red]['nombre']}: comprobación de cada paso")


def _validar(red, paso):
    from seguridad import conexiones
    if red not in REDES_CON_TRAMITES:
        raise conexiones.ErrorDeValidacion({'red': 'Esta red tiene su propia comprobación.'})
    pasos = {t['clave'] for t in conexiones._DEFINICION[red]['tramites']}
    if red in REDES:
        pasos |= {'credenciales', 'prueba', 'webhook'}
    pasos |= {clave[1] for clave in AUTOMATICOS if isinstance(clave, tuple) and clave[0] == red}
    if paso not in pasos:
        raise conexiones.ErrorDeValidacion({'paso': 'Ese paso no existe en esta red.'})


def _corto(texto, maximo):
    """Texto de una línea de hasta `maximo` caracteres sin partir una palabra: si sobra, corta en el último espacio y
    termina en «…»."""
    from seguridad import conexiones
    limpio = conexiones._texto(texto, len(str(texto or '')))
    if len(limpio) <= maximo:
        return limpio
    return limpio[:maximo + 1].rsplit(' ', 1)[0].rstrip(' ,;:') + '…'


def _lista(valores):
    """Nombres sueltos de un resultado (los permisos sin aprobar de App Review): textos cortos, como mucho
    `MAX_LISTA`. Lo que no sea una lista de textos queda vacío."""
    from seguridad import conexiones
    if not isinstance(valores, (list, tuple)):
        return []
    return [conexiones._texto(v, 80) for v in valores if isinstance(v, str) and v.strip()][:MAX_LISTA]


def comprobar(red, paso):
    """Comprueba un paso automático, guarda el resultado sin secretos y lo devuelve."""
    from seguridad import conexiones
    _validar(red, paso)
    if not funcion(red, paso):
        raise conexiones.ErrorDeValidacion({'paso': 'Ese paso se confirma a mano: la red no deja leerlo.'})
    filas = conexiones._filas()
    try:
        estado, texto, *lista = funcion(red, paso)(red, filas)
    except conexiones.ErrorDeValidacion:
        raise
    except Exception as ex:
        logger.warning('comprobar_pasos: %s/%s no se pudo comprobar (%s)', red, paso, type(ex).__name__)
        estado, texto, lista = SIN_COMPROBAR, 'Falló la consulta en el servidor. Vuelve a intentarlo.', []
    dato = {'resultado': estado, 'texto': _corto(texto, LARGO_RESULTADO),
            'fecha': datetime.now().isoformat(timespec='seconds')}
    if lista and _lista(lista[0]):
        dato['lista'] = _lista(lista[0])
    _guardar(red, paso, dato)
    return {**dato, 'titulo': TITULO[estado], 'lista': dato.get('lista', [])}


def marcar(red, paso, hecho, usuario):
    """«Marcar como hecho» o «Desmarcar» de un paso manual: guarda el trámite y quién lo confirmó."""
    from seguridad import conexiones
    _validar(red, paso)
    if funcion(red, paso):
        raise conexiones.ErrorDeValidacion({'paso': 'Este paso se comprueba con el botón «Comprobar».'})
    nombre, _texto = conexiones.guardar_tramite(red, paso, conexiones.APROBADO if hecho else conexiones.PENDIENTE,
                                                '', None)
    quien = (getattr(usuario, 'get_full_name', lambda: '')() or getattr(usuario, 'username', '') or '')[:80]
    _guardar(red, paso, {'resultado': A_MANO, 'quien': quien, 'fecha': datetime.now().isoformat(timespec='seconds')}
             if hecho else None)
    return nombre


MANO_ANTES = 'Sin comprobar'
MANO_ANTES_DETALLE = ('Confirmado a mano antes, sin comprobar: pulsa «Comprobar». No cuenta como listo hasta que '
                      '«Comprobar» lo confirme.')


def _gris_mano_antes(item):
    """Marca a mano de antes sin ningún resultado de «Comprobar»: gris, y el aviso va en `mano_antes`, que la plantilla
    pinta en el lugar del resultado (así el primer «Comprobar» lo reemplaza sin recargar)."""
    item.update(estado='aviso', estado_texto=MANO_ANTES, insignia='bg-secondary', mano_antes=MANO_ANTES_DETALLE)


def _texto_guardado(dato):
    """Texto de un resultado guardado. Los de antes de `LARGO_RESULTADO` se guardaban cortados en `LARGO_ANTERIOR`
    caracteres, a veces a mitad de palabra: se cortan en la última palabra entera."""
    from seguridad import conexiones
    texto = conexiones._texto(dato.get('texto'), LARGO_RESULTADO)
    if len(texto) == LARGO_ANTERIOR and 'lista' not in dato:
        return _corto(texto, LARGO_ANTERIOR - 1)
    return texto


def agregar(red, items, filas):
    """Suma a cada paso su botón y su último resultado; un resultado automático manda sobre el estado guardado. En
    un trámite automático el estado sale solo del último «Comprobar»: Comprobado es listo, No está listo es falta y No
    se pudo comprobar es «No se pudo comprobar» (aviso; la insignia ya lo dice, así que el resultado no repite el
    título). Una marca a mano de antes (cualquier estado que no sea pendiente) nunca cuenta: sin ningún resultado de
    «Comprobar» queda en gris («Sin comprobar», con «Confirmado a mano antes» en `mano_antes`); con cualquier resultado
    ese aviso desaparece y manda el resultado.
    Devuelve {'sistema', 'mano', 'sin'}: pasos obligatorios listos comprobados por el sistema, confirmados a mano y
    listos solo por lo guardado (sin comprobar todavía)."""
    from seguridad import conexiones
    guardados = conexiones._json(filas, llave(red))
    cuenta = {'sistema': 0, 'mano': 0, 'sin': 0}
    for item in items:
        automatico = bool(funcion(red, item['paso']))
        item['comprobable'] = automatico
        item['marcable'] = not automatico and bool(item['tramite'])
        dato = guardados.get(item['paso'])
        dato = dato if isinstance(dato, dict) else {}
        fecha = conexiones._momento(dato.get('fecha'))
        item['resultado'] = None
        item['confirmado'] = None
        item['mano_antes'] = ''
        marca_vieja = automatico and bool(item['tramite']) and item['estado'] != 'falta'
        if automatico and dato.get('resultado') in TITULO and fecha:
            item['resultado'] = {'resultado': dato['resultado'], 'titulo': TITULO[dato['resultado']],
                                 'texto': _texto_guardado(dato), 'lista': _lista(dato.get('lista')), 'fecha': fecha}
            if dato['resultado'] in ESTADO_ITEM:
                estado = ESTADO_ITEM[dato['resultado']]
                item.update(estado=estado, estado_texto=conexiones.TEXTO_PASO[estado],
                            insignia=conexiones.INSIGNIA_PASO[estado])
            elif item['tramite']:
                item.update(estado='aviso', estado_texto=TITULO[SIN_COMPROBAR],
                            insignia=conexiones.INSIGNIA_PASO['aviso'])
            if item['estado_texto'] == TITULO[SIN_COMPROBAR]:
                item['resultado']['titulo'] = ''
        elif marca_vieja:
            _gris_mano_antes(item)
        elif item['marcable'] and item['estado'] == 'ok' and dato.get('resultado') == A_MANO and fecha:
            item['confirmado'] = {'quien': conexiones._texto(dato.get('quien'), 80), 'fecha': fecha}
        if item['estado'] == 'ok':
            item['verificado'] = 'sistema' if item['resultado'] else 'mano' if item['marcable'] else ''
        else:
            item['verificado'] = ''
        if item['obligatorio'] and item['estado'] == 'ok':
            cuenta[item['verificado'] or 'sin'] += 1
    return cuenta
