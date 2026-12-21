"""Diagnóstico de conectividad para sesiones sociales (Instagram, Messenger, TikTok).

On-demand (no persiste nada nuevo salvo `SesionWhatsApp.estado`): corre chequeos
secuenciales y devuelve una lista de pasos con causa concreta y solución accionable,
para que el operador entienda POR QUÉ una sesión no conecta y cómo resolverlo.

Devuelve: {'ok': bool, 'resumen': str,
           'pasos': [{'label','ok','detalle','solucion','enlace','enlace_texto'}]}
Cada red arma su propia card/menú; esta lógica de backend es compartida.

Los pasos que fallan por permisos traen `enlace` al panel de Meta donde se
activan — el administrador de la plataforma no tiene por qué saber de memoria en
qué pantalla de developers.facebook.com vive cada scope. El front escapa los
textos con `escHtml`, así que el enlace va como campo aparte y NO embebido en el
HTML de `solucion`.
"""
import logging

from django.utils import timezone

from meta.errores_token import CODIGOS_ACCESO, texto_error_graph, texto_error_token

CAUSA_DESCONOCIDA = 'Meta rechazó la consulta'

logger = logging.getLogger(__name__)


def _paso(label, ok, detalle='', solucion='', enlace='', enlace_texto=''):
    return {'label': label, 'ok': bool(ok), 'detalle': detalle, 'solucion': solucion,
            'enlace': enlace, 'enlace_texto': enlace_texto}


def url_permisos_meta():
    """URL de la pantalla donde se activan los permisos de la Meta App.

    Con App ID conocido apunta directo a la app; si no, al listado de apps.
    """
    try:
        from meta.credenciales import get_meta_app_credentials
        app_id, _ = get_meta_app_credentials()
    except Exception:
        app_id = None
    if app_id:
        return f'https://developers.facebook.com/apps/{app_id}/app-review/permissions/'
    return 'https://developers.facebook.com/apps/'


# Dónde se activa cada permiso y para qué sirve, en criollo. Se muestra en el
# diagnóstico y en el modal de comentarios para que el admin sepa qué pedir.
COMO_ACTIVAR_PERMISOS = (
    'Activalos en developers.facebook.com → tu app → "Revisión de la app" → '
    '"Permisos y funciones": busca cada permiso y pide al menos Acceso estándar '
    '(alcanza para páginas que administras; el Acceso avanzado solo hace '
    'falta para páginas de terceros y requiere App Review). '
    'Después vuelve a conectar la página desde Redes conectadas (/whatsapp/sesiones/): '
    'el Page Access Token se emite con los permisos que había al momento de '
    'autorizar y NO se actualiza solo — sin reautorizar, el token viejo sigue sin el permiso.'
)


def _causa_graph(error):
    """Traduce el error crudo de Graph (dict con code/subcode/message, o string
    de red) a (causa_legible, solucion_accionable). Nunca devuelve el `message` de Meta: un código sin
    traducción propia sale como `CAUSA_DESCONOCIDA` con el código (`meta.errores_token.texto_error_graph`)."""
    if isinstance(error, dict):
        code = error.get('code')
        sub = error.get('error_subcode')
        if code in CODIGOS_ACCESO:
            return ('Token inválido o expirado', texto_error_token(error))
        if code in (10, 200, 803, 3) or sub in (33,):
            return ('Falta un permiso o la app no tiene acceso',
                    'Para leer y moderar comentarios de una página de Facebook hacen falta '
                    'pages_read_user_content (leerlos) y pages_manage_engagement '
                    '(responder/ocultar): pages_read_engagement por sí solo NO alcanza —  '
                    'solo cubre el contenido propio de la página— y Graph responde '
                    '"(#200) Missing Permissions". '
                    + COMO_ACTIVAR_PERMISOS)
        if code == 100:
            return ('Identificador (Page ID / IG user ID) incorrecto',
                    'Vuelve a autodetectar desde el token para recuperar el ID correcto.')
        if code in (4, 17, 32, 613):
            return ('Límite de solicitudes alcanzado (rate limit)',
                    'Espera unos minutos antes de reintentar.')
        if code == 368:
            return ('Cuenta o página restringida por Meta',
                    'Revisa el estado de la página en Meta Business Manager (bloqueo por políticas).')
        return (texto_error_graph(error, CAUSA_DESCONOCIDA), 'Revisa el detalle y el estado de la app en Meta.')
    # error como string → red / config
    texto = str(error or '')
    if 'config' in texto:
        return ('No hay configuración cargada para la sesión',
                'Vuelve a crear o editar la sesión con sus credenciales.')
    return ('No se pudo contactar la API (red o timeout)',
            'Verifica la conectividad del servidor y que la API sea accesible desde aquí.')


CAPACIDADES_SCOPES = {
    'messenger': [
        ('Ver publicaciones de la página', ('pages_read_engagement',)),
        ('Leer comentarios de la gente', ('pages_read_user_content',)),
        ('Responder / ocultar comentarios', ('pages_manage_engagement',)),
        ('Enviar y recibir mensajes (DM)', ('pages_messaging',)),
    ],
    'instagram': [
        ('Ver publicaciones de la cuenta', ('instagram_basic',)),
        ('Leer y responder comentarios', ('instagram_manage_comments',)),
        ('Enviar y recibir mensajes (DM)', ('instagram_manage_messages',)),
    ],
    'instagram_login': [
        ('Ver publicaciones de la cuenta', ('instagram_business_basic',)),
        ('Leer y responder comentarios', ('instagram_business_manage_comments',)),
        ('Enviar y recibir mensajes (DM)', ('instagram_business_manage_messages',)),
        ('Publicar', ('instagram_business_content_publish',)),
    ],
}
RECONECTAR_INSTAGRAM = ('Vuelve a conectar la cuenta con «Conectar con Instagram» y acepta todos los permisos: el token '
                        'de Instagram se emite con los permisos de ese momento.')
SIN_PERMISOS_GUARDADOS = ('La cuenta no tiene guardados los permisos que Instagram concedió al conectarla. '
                          + RECONECTAR_INSTAGRAM)


def es_login_instagram(config):
    from meta.instagram import es_login_instagram as es_login
    return es_login(config)


def permisos_guardados(config):
    """Permisos que Instagram concedió al conectar con Instagram Login (`ConfigInstagram.permisos`, separados por
    coma). `debug_token` es de la Meta App y no sirve para un token de Instagram."""
    return [p.strip() for p in str(getattr(config, 'permisos', '') or '').split(',') if p.strip()]


def scopes_del_token(access_token):
    """Scopes concedidos al Page Access Token, vía `debug_token` de Graph.

    Devuelve `(scopes, error)`. Necesita el App Token (`app_id|app_secret`):
    `/me/permissions` no sirve porque solo aplica a tokens de USUARIO, y sobre un
    token de PÁGINA devuelve "(#100) nonexisting field (permissions)".
    """
    import requests

    from meta.credenciales import get_meta_app_credentials
    from meta.urls import GRAPH_API_VERSION

    if not (access_token or '').strip():
        return [], 'No hay token de acceso para inspeccionar.'
    app_id, app_secret = get_meta_app_credentials()
    if not (app_id and app_secret):
        return [], 'Faltan App ID / App Secret de la Meta App para inspeccionar el token.'
    try:
        r = requests.get(
            f'https://graph.facebook.com/{GRAPH_API_VERSION}/debug_token',
            params={'input_token': access_token, 'access_token': f'{app_id}|{app_secret}'},
            timeout=20,
        )
        data = (r.json() or {}).get('data') or {}
    except Exception as ex:
        logger.warning('No se pudieron consultar los permisos del token (%s)', type(ex).__name__)
        return [], 'No se pudo consultar los permisos del token: Meta no respondió. Inténtalo de nuevo en unos minutos.'
    if not data:
        return [], 'Meta no devolvió información del token (¿es de otra app?).'
    return list(data.get('scopes') or []), ''


def _pasos_permisos(canal, access_token, config=None):
    """Un paso por capacidad del canal, diciendo qué scope falta para cada una.

    Sin esto el diagnóstico daba "Conexión correcta" con un token que lee el
    perfil pero no los comentarios: `pages_read_engagement` alcanza para ver las
    publicaciones propias, y Graph solo responde `(#200) Missing Permissions`
    recién al pedir el edge `/comments`. Con Instagram Login los permisos son los
    guardados al conectar (`permisos_guardados`), sin `debug_token`.
    """
    if canal == 'instagram' and es_login_instagram(config):
        return _pasos_permisos_instagram_login(config)
    capacidades = CAPACIDADES_SCOPES.get(canal) or []
    if not capacidades:
        return []
    scopes, error = scopes_del_token(access_token)
    if error:
        return [_paso('Permisos del token', False, error,
                      'Revisa las credenciales de la Meta App en Conexiones de la plataforma › Meta › Credenciales.',
                      enlace='/seguridad/conexiones/?red=meta&sub=credenciales',
                      enlace_texto='Abrir credenciales de Meta')]
    pasos = []
    for etiqueta, requeridos in capacidades:
        faltantes = [s for s in requeridos if s not in scopes]
        pasos.append(_paso(
            etiqueta, not faltantes,
            'Permiso concedido.' if not faltantes else f"Falta el permiso {', '.join(faltantes)}.",
            '' if not faltantes else
            f"Falta {', '.join(faltantes)}. {COMO_ACTIVAR_PERMISOS}",
            enlace='' if not faltantes else url_permisos_meta(),
            enlace_texto='' if not faltantes else 'Abrir "Permisos y funciones" en Meta',
        ))
    return pasos


def _pasos_permisos_instagram_login(config):
    scopes = permisos_guardados(config)
    if not scopes:
        return [_paso('Permisos del token', False, SIN_PERMISOS_GUARDADOS, RECONECTAR_INSTAGRAM)]
    pasos = []
    for etiqueta, requeridos in CAPACIDADES_SCOPES['instagram_login']:
        faltantes = [s for s in requeridos if s not in scopes]
        pasos.append(_paso(
            etiqueta, not faltantes,
            'Permiso concedido.' if not faltantes else f"Falta el permiso {', '.join(faltantes)}.",
            '' if not faltantes else f"Falta {', '.join(faltantes)}. {RECONECTAR_INSTAGRAM}"))
    return pasos


def _paso_vigencia(config):
    """Vencimiento del token de Instagram (60 días; lo renueva `cron_jobs/renovar_tokens_instagram.py`)."""
    expira = getattr(config, 'token_expira_en', None)
    if not expira:
        return _paso('Vigencia del token', True, 'Instagram no informó el vencimiento del token.')
    vigente = expira > timezone.now()
    return _paso('Vigencia del token', vigente,
                 f'Vence el {timezone.localtime(expira):%Y-%m-%d %H:%M}; se renueva solo antes de vencer.' if vigente
                 else 'El token de Instagram está vencido.',
                 '' if vigente else RECONECTAR_INSTAGRAM)


def _diag_meta(sesion, canal):
    """Diagnóstico para Instagram (canal='instagram') y Messenger (canal='messenger')."""
    from meta.instagram import InstagramService, MessengerService
    config = getattr(sesion, 'config_instagram' if canal == 'instagram' else 'config_messenger', None)
    id_attr = 'ig_user_id' if canal == 'instagram' else 'page_id'
    id_label = 'IG User ID' if canal == 'instagram' else 'Page ID'
    servicio = InstagramService() if canal == 'instagram' else MessengerService()
    webhook_url = '/instagram/webhook/' if canal == 'instagram' else '/facebook/webhook/'

    pasos = []
    if not config:
        pasos.append(_paso('Configuración de la cuenta', False,
                           'La sesión no tiene credenciales cargadas.',
                           'Edita la sesión y carga el token de acceso.'))
        return {'ok': False, 'resumen': 'Sin configuración', 'pasos': pasos}
    pasos.append(_paso('Configuración de la cuenta', True, 'Credenciales cargadas.'))
    login_instagram = canal == 'instagram' and es_login_instagram(config)

    tiene_token = bool((config.access_token or '').strip())
    pasos.append(_paso('Token de acceso', tiene_token,
                       'Token presente.' if tiene_token else 'No hay token de acceso.',
                       '' if tiene_token else (RECONECTAR_INSTAGRAM if login_instagram
                                               else 'Edita la sesión y pega un Page Access Token válido.')))
    if login_instagram and tiene_token:
        pasos.append(_paso_vigencia(config))
        error_guardado = (getattr(config, 'ultimo_error', '') or '').strip()
        if error_guardado:
            pasos.append(_paso('Último aviso de la conexión', False, error_guardado[:300], RECONECTAR_INSTAGRAM))

    id_val = getattr(config, id_attr, None)
    pasos.append(_paso(id_label, bool(id_val),
                       f'{id_label}: {id_val}' if id_val else f'Falta el {id_label}.',
                       '' if id_val else 'Autodetecta desde el token para recuperar el identificador.'))

    api_ok = False
    if tiene_token and id_val:
        res = servicio.obtener_perfil(sesion.session_id)
        api_ok = bool(res.get('success'))
        if api_ok:
            perfil = res.get('perfil') or {}
            nombre = perfil.get('username') or perfil.get('name') or ''
            pasos.append(_paso('Respuesta de la API', True,
                               f'Conectado como {nombre}.' if nombre else 'La API respondió correctamente.'))
        else:
            causa, solucion = _causa_graph(res.get('error'))
            pasos.append(_paso('Respuesta de la API', False, causa, solucion))
    else:
        pasos.append(_paso('Respuesta de la API', False,
                           'No se probó: falta token o identificador.',
                           'Completa los pasos anteriores.'))

    if api_ok:
        pasos.extend(_pasos_permisos(canal, config.access_token, config))

    verif = bool(getattr(config, 'webhook_verificado_en', None))
    pasos.append(_paso('Webhook verificado', verif,
                       'El webhook está verificado.' if verif else 'El webhook aún no fue verificado por Meta.',
                       '' if verif else f'Configura la URL {webhook_url} en el panel de Meta y verifica el token.'))

    # Solo PROMOVEMOS a 'conectado' cuando la API respondió OK. No degradamos a
    # 'error' desde acá: un fallo transitorio (rate limit, timeout de red) al
    # momento del diagnóstico marcaría como rota una sesión sana. El estado de
    # error lo fija el flujo real (envío/recepción) o la acción "Probar conexión".
    if api_ok and sesion.estado != 'conectado':
        sesion.estado = 'conectado'
        sesion.save(update_fields=['estado'])

    # `ok` sigue significando "la sesión conecta" (es lo que promueve el estado y
    # lo que mira el tablero). El resumen sí distingue el caso intermedio: token
    # válido pero con capacidades bloqueadas — antes decía "Conexión correcta"
    # con pasos en rojo debajo, que fue justo cómo los comentarios de Facebook
    # pasaron semanas rotos sin que el tablero lo notara.
    ok = api_ok
    bloqueadas = [p['label'] for p in pasos if not p['ok']] if api_ok else []
    if not api_ok:
        resumen = 'La sesión no puede conectar — revisa los pasos marcados.'
    elif bloqueadas:
        resumen = f"Conecta, pero hay {len(bloqueadas)} función(es) bloqueada(s): {', '.join(bloqueadas)}."
    else:
        resumen = 'Conexión correcta'
    return {'ok': ok, 'resumen': resumen, 'pasos': pasos}


def _diag_tiktok(sesion):
    """Diagnóstico para TikTok. La Business Messaging API está en beta: no hay
    prueba de perfil en vivo, así que se valida credenciales, expiración y el
    último error registrado."""
    config = getattr(sesion, 'config_tiktok', None)
    pasos = []
    if not config:
        pasos.append(_paso('Configuración de la cuenta', False,
                           'La sesión no tiene credenciales TikTok cargadas.',
                           'Edita la sesión y carga los datos de la cuenta Business.'))
        return {'ok': False, 'resumen': 'Sin configuración', 'pasos': pasos}
    pasos.append(_paso('Configuración de la cuenta', True, 'Credenciales cargadas.'))

    tiene_token = bool((config.access_token or '').strip())
    pasos.append(_paso('Token de acceso', tiene_token,
                       'Token presente.' if tiene_token else 'No hay token OAuth.',
                       '' if tiene_token else 'Completa el flujo OAuth de TikTok para obtener el token.'))

    expira = getattr(config, 'token_expira_en', None)
    if expira:
        vigente = expira > timezone.now()
        pasos.append(_paso('Vigencia del token', vigente,
                           f'Vence el {expira:%Y-%m-%d %H:%M}.' if vigente else 'El token está vencido.',
                           '' if vigente else 'Renueva el token (refresh) o reconecta la cuenta.'))

    id_val = getattr(config, 'business_id', None) or getattr(config, 'open_id', None)
    pasos.append(_paso('Identificador del negocio', bool(id_val),
                       f'ID: {id_val}' if id_val else 'Falta business_id / open_id.',
                       '' if id_val else 'Reconecta la cuenta Business para obtener el identificador.'))

    err = (getattr(config, 'error_mensaje', '') or '').strip()
    if err:
        pasos.append(_paso('Último error registrado', False, err,
                           'Revisa el mensaje: suele indicar token vencido o permiso faltante.'))

    verif = bool(getattr(config, 'webhook_verificado_en', None))
    secret = bool((getattr(config, 'client_secret', '') or '').strip())
    pasos.append(_paso('Webhook verificado', verif,
                       'Webhook verificado.' if verif else 'El webhook aún no fue verificado.',
                       '' if verif else 'Configura la URL /tiktok/webhook/ y verifica el token.'))
    pasos.append(_paso('Firma del webhook (client_secret)', secret,
                       'client_secret configurado (webhook fail-closed).' if secret
                       else 'Sin client_secret: el webhook no valida firma (modo beta).',
                       '' if secret else 'Carga el client_secret de la app TikTok para validar la firma.'))

    ok = tiene_token and bool(id_val) and not err
    resumen = ('Credenciales OK (API en beta, sin prueba en vivo)' if ok
               else 'Faltan datos o hay un error registrado — revisa los pasos.')
    return {'ok': ok, 'resumen': resumen, 'pasos': pasos}


def diagnosticar_conexion(sesion):
    """Punto de entrada. Devuelve pasos con causa+solución según el proveedor."""
    prov = getattr(sesion, 'proveedor', '')
    try:
        if prov == 'instagram':
            return _diag_meta(sesion, 'instagram')
        if prov == 'messenger':
            return _diag_meta(sesion, 'messenger')
        if prov == 'tiktok':
            return _diag_tiktok(sesion)
    except Exception as e:
        logger.exception('Diagnóstico de conexión falló para sesión %s', getattr(sesion, 'id', None))
        return {'ok': False, 'resumen': 'No se pudo completar el diagnóstico.',
                'pasos': [_paso('Diagnóstico', False, f'Falló una consulta del diagnóstico ({type(e).__name__}).',
                                'Reintenta; si persiste, revisa los logs del servidor.')]}
    return {'ok': False, 'resumen': 'Canal no soportado',
            'pasos': [_paso('Canal', False, f'Proveedor «{prov}» no soportado por el diagnóstico.', '')]}
