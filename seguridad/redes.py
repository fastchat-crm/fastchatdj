"""Las redes que se conectan en la plataforma y lo que permite cada una: la única lista.

Pedido del dueño (2026-11-27): "en todas las ventanas de conexión tienes que mostrar todas las redes",
siempre las mismas, en el mismo orden y con los mismos nombres: WhatsApp (API oficial y QR), Facebook,
Instagram, TikTok, LinkedIn y YouTube. WhatsApp solo es conversaciones; Facebook, Instagram, TikTok y
LinkedIn tienen las que cada una permita de conversaciones, publicaciones, reels e historias; YouTube
son videos.

Módulo puro (sin base, sin red, sin Django). `capacidades` dice lo que la API oficial de cada red
permite hoy: `SI` si MensajerIA ya lo hace y `PRONTO` si todavía no (matriz con fuentes en
.ai/docs/redes_capacidades.md). Lo usan el paso "Conectar una red" de /whatsapp/sesiones/
(`opciones_conectar`), la pestaña "WhatsApp QR (Baileys)" de /seguridad/conexiones/ y
`funciones_inicio_v2.REDES_PROXIMAS` (redes próximas del inicio, hoy ninguna).

LinkedIn y YouTube se conectan por OAuth: `oauth` es la ruta que inicia ese inicio de sesión (el
enganche de su integración). Su tarjeta no es fija: la vista le pasa, por cada una, si esa ruta ya
existe (`vista`) y si la plataforma tiene sus credenciales (`lista`, `conexiones.red_disponible`), y de
ahí sale "Conectar" o "Falta configurar" (solo para el administrador). Solo sin ruta de inicio sale
"Próximamente". Sus capacidades `SI` se muestran como `PRONTO` mientras su ruta no exista.

TikTok ya publica (fotos, carruseles y videos desde el Planificador, `whatsapp/planificador.py`) y lista sus videos en
Publicaciones; sus mensajes siguen en beta. LinkedIn y YouTube también tienen interruptor en Configuración del sitio ›
Canales (`canal_linkedin_activo`, `canal_youtube_activo`): apagado, su tarjeta sale "No disponible".

Desde el modelo de perfiles (propuestas/modelo_perfiles.md, 27-nov-2026) el superusuario sigue viendo todas las redes
con su estado, pero los demás solo ven las que el administrador habilitó y configuró
(`habilitadas_por_el_administrador`): una red apagada, sin ruta o sin credenciales de la plataforma no les aparece.
"""
DISPONIBLE, PROXIMAMENTE = 'disponible', 'proximamente'
SI, PRONTO = 'si', 'pronto'
CONECTAR, NO_DISPONIBLE, FALTA_CONFIGURAR = 'conectar', 'no_disponible', 'falta_configurar'

CAPACIDADES = (
    ('conversaciones', 'Conversaciones'),
    ('publicaciones', 'Publicaciones'),
    ('reels', 'Reels'),
    ('historias', 'Historias'),
    ('videos', 'Videos'),
)
NOMBRE_CAPACIDAD = dict(CAPACIDADES)

AVISO_PLATAFORMA = 'No está activa en la plataforma.'
AVISO_NO_HABILITADA = '{nombre} no está activa en la plataforma.'
AVISO_PERMISO = 'Pide al responsable de tu equipo que la conecte.'
AVISO_CREDENCIALES = 'Carga las credenciales de la app de {nombre} en Conexiones de la plataforma.'
URL_CREDENCIALES = '/seguridad/conexiones/?red={clave}&sub=credenciales'


def _red(clave, red, nombre, icono, proveedores, canal, flujo, url, resumen, capacidades, nota='',
         estado=DISPONIBLE, falta='', oauth=None):
    return {'clave': clave, 'red': red, 'nombre': nombre, 'icono': icono, 'proveedores': proveedores,
            'canal': canal, 'flujo': flujo, 'url': url, 'resumen': resumen, 'capacidades': capacidades,
            'nota': nota, 'estado': estado, 'falta': falta, 'oauth': oauth}


# `canal`: clave de `canales_activos` en /whatsapp/sesiones/ (interruptor de Configuración del sitio).
# `flujo`: panel del modal que abre la tarjeta. `url`: pantalla donde se termina de conectar.
# `oauth`: ruta que inicia el inicio de sesión de la red (sin panel en el modal).
REDES = (
    _red('whatsapp_api', 'whatsapp', 'WhatsApp API oficial', 'fab fa-whatsapp', ('meta',), 'whatsapp_api',
         'whatsapp', '/whatsapp/sesiones/', 'Conexión oficial con Meta: plantillas, campañas y sin riesgo de bloqueo.',
         (('conversaciones', SI),)),
    _red('whatsapp_qr', 'whatsapp', 'WhatsApp QR (Baileys)', 'fab fa-whatsapp', ('baileys',), 'whatsapp_qr',
         'baileys', '/whatsapp/sesiones/', 'Vincula un teléfono con un código QR, como en WhatsApp Web.',
         (('conversaciones', SI),), nota='No es oficial: WhatsApp puede suspender el número.'),
    _red('facebook', 'facebook', 'Facebook', 'fab fa-facebook-f', ('messenger',), 'messenger', 'facebook',
         '/whatsapp/sesiones/facebook/', 'Tu página: Messenger, comentarios y publicaciones.',
         (('conversaciones', SI), ('publicaciones', SI), ('reels', SI), ('historias', SI), ('videos', SI))),
    _red('instagram', 'instagram', 'Instagram', 'fab fa-instagram', ('instagram',), 'instagram', 'instagram',
         '/whatsapp/sesiones/instagram/', 'Tu cuenta profesional: mensajes, comentarios y publicaciones.',
         (('conversaciones', SI), ('publicaciones', SI), ('reels', SI), ('historias', SI))),
    _red('tiktok', 'tiktok', 'TikTok', 'fab fa-tiktok', ('tiktok',), 'tiktok', 'tiktok', '/whatsapp/sesiones/tiktok/',
         'Tu cuenta de empresa: mensajes, comentarios y videos.',
         (('conversaciones', PRONTO), ('publicaciones', SI), ('videos', SI)),
         nota='Los mensajes de TikTok están en beta: TikTok aprueba el acceso.'),
    _red('linkedin', 'linkedin', 'LinkedIn', 'fab fa-linkedin-in', ('linkedin',), 'linkedin', None, '/whatsapp/sesiones/linkedin/',
         'Publicaciones y comentarios de tu página', (('publicaciones', SI), ('videos', SI)),
         oauth='/linkedin/oauth/inicio/',
         falta='Falta que LinkedIn apruebe la app de la plataforma y el inicio de sesión de tu página.'),
    _red('youtube', 'youtube', 'YouTube', 'fab fa-youtube', ('youtube',), 'youtube', None, '/whatsapp/sesiones/youtube/',
         'Videos y comentarios de tu canal', (('videos', SI),), oauth='/youtube/oauth/inicio/',
         falta='Falta la verificación de la app en Google y el inicio de sesión de tu canal.'),
)
POR_CLAVE = {red['clave']: red for red in REDES}
PROXIMAS = tuple(red for red in REDES if red['estado'] == PROXIMAMENTE)


def urls_permitidas(usuario):
    """URL de los módulos activos de los roles del usuario, con las equivalencias de las llaves por red
    (`whatsapp.bandeja.con_equivalentes`), o None si es superusuario (abre todo). Con `puede_abrir` da la misma regla de
    `secure_module`."""
    if getattr(usuario, 'is_superuser', False):
        return None
    from seguridad.models import GroupModulo
    from whatsapp.bandeja import con_equivalentes
    return list(con_equivalentes(GroupModulo.objects.filter(
        group__in=usuario.groups.all(), modulos__status=True).values_list('modulos__url', flat=True)))


def puede_abrir_ruta(usuario, ruta):
    permitidas = urls_permitidas(usuario)
    return True if permitidas is None else puede_abrir(permitidas, ruta)


def puede_abrir(permitidas, ruta):
    """Regla de `secure_module`: alguna URL de módulo permitida es prefijo de la ruta (sin mayúsculas), con la regla
    B1 de las llaves por red (`whatsapp.bandeja.puede_abrir`: la entrada del menú no concede una red)."""
    from whatsapp.bandeja import puede_abrir as puede_abrir_b1
    rutas = tuple(url.lower() for url in permitidas or () if url)
    return bool(rutas) and puede_abrir_b1(rutas, ruta)


# Credencial de plataforma que necesita cada red para conectarse (`seguridad/conexiones.py`); WhatsApp QR no usa
# ninguna: le basta su interruptor.
CREDENCIAL_DE_RED = {'whatsapp_api': 'meta', 'facebook': 'meta', 'instagram': 'meta', 'tiktok': 'tiktok',
                     'linkedin': 'linkedin', 'youtube': 'youtube'}


def habilitadas_por_el_administrador(tarjetas, configuradas):
    """Las tarjetas que ve el perfil cliente ("Conecta sus cuentas solo en las redes habilitadas por el administrador"):
    la red tiene su interruptor encendido y su ruta, y la plataforma tiene sus credenciales (`configuradas`, de
    `conexiones.redes_configuradas`). Una red habilitada que el usuario no puede abrir sigue a la vista con su aviso.
    En el servidor la misma regla es `conexiones.red_habilitada`."""
    configuradas = set(configuradas or ())
    return [tarjeta for tarjeta in tarjetas
            if tarjeta['accion'] != PROXIMAMENTE and tarjeta['aviso'] != AVISO_PLATAFORMA
            and (CREDENCIAL_DE_RED.get(tarjeta['clave']) is None or CREDENCIAL_DE_RED[tarjeta['clave']] in configuradas)]


def capacidades_de(red, integrada=True):
    """[{'clave', 'nombre', 'disponible'}] en el orden de CAPACIDADES. Sin `integrada`, nada está disponible."""
    propias = dict(red['capacidades'])
    return [{'clave': clave, 'nombre': nombre, 'disponible': integrada and propias[clave] == SI}
            for clave, nombre in CAPACIDADES if clave in propias]


def _accion_oauth(red, estado, permitidas, administrador, activa=True):
    if not estado.get('vista'):
        return PROXIMAMENTE, red['falta'], ''
    if not activa:
        return NO_DISPONIBLE, AVISO_PLATAFORMA, ''
    if not estado.get('lista') and administrador:
        return FALTA_CONFIGURAR, AVISO_CREDENCIALES.format(nombre=red['nombre']), URL_CREDENCIALES.format(
            clave=red['clave'])
    if not puede_abrir(permitidas, red['url']):
        return NO_DISPONIBLE, AVISO_PERMISO, ''
    return CONECTAR, '', ''


def opciones_conectar(canales_activos, permitidas, oauth=None, administrador=False):
    """Una tarjeta por red, en el orden de REDES, para el paso "Conectar una red".

    `accion` es `conectar` solo si la red está disponible y el usuario puede abrir la pantalla donde se
    conecta. Todas exigen su interruptor de la plataforma (`canales_activos`); el botón de las de siempre
    abre un panel del modal (`flujo`). Las de OAuth (`oauth` de cada una: {'vista', 'lista'})
    llevan `enlace` a su ruta de inicio; si falta configurarlas, el `administrador` ve
    `falta_configurar` con `configurar` (la pestaña de credenciales) y los demás `conectar` si tienen permiso. Si no,
    `no_disponible` con el motivo en `aviso`. Solo `conectar` y `falta_configurar` llevan botón.
    """
    activos, estados_oauth = canales_activos or {}, oauth or {}
    tarjetas = []
    for red in REDES:
        integrada, configurar = True, ''
        if red['oauth']:
            estado = estados_oauth.get(red['clave']) or {}
            integrada = bool(estado.get('vista'))
            activa = not red['canal'] or bool(activos.get(red['canal']))
            accion, aviso, configurar = _accion_oauth(red, estado, permitidas, administrador, activa)
        elif red['estado'] == PROXIMAMENTE:
            accion, aviso = PROXIMAMENTE, red['falta']
        elif not activos.get(red['canal']):
            accion, aviso = NO_DISPONIBLE, AVISO_PLATAFORMA
        elif not puede_abrir(permitidas, red['url']):
            accion, aviso = NO_DISPONIBLE, AVISO_PERMISO
        else:
            accion, aviso = CONECTAR, ''
        tarjetas.append({**red, 'capacidades': capacidades_de(red, integrada), 'accion': accion, 'aviso': aviso,
                         'enlace': red['oauth'] if accion == CONECTAR and red['oauth'] else '',
                         'configurar': configurar})
    return tarjetas


def flujos_permitidos(tarjetas):
    """Paneles del modal que alguna tarjeta puede abrir."""
    return {tarjeta['flujo'] for tarjeta in tarjetas if tarjeta['accion'] == CONECTAR and tarjeta['flujo']}
