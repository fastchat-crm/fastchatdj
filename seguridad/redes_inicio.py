"""Tarjetas de red y "Mis cuentas" del inicio original (`templates/seguridad/index.html`).

`preparar_inicio` lee una sola vez lo que comparten "Mis cuentas" y la guía de puesta en marcha:
las sesiones del equipo (`funciones_inicio.sesiones_del_equipo`, sobre
`permisos_sesion.sesiones_del_usuario`: dueño o miembro, pausadas incluidas; nunca cuentas de otro
equipo) y las pantallas que el usuario puede abrir (`modulos_permitidos_id` de `addData`: el menú por
redes oculta las redes sin cuentas, pero ocultar no quita el permiso). `cuentas_del_inicio` arma una
fila por cuenta: red, nombre o número, estado y un botón. "Ingresar" usa la entrada de la bandeja única
(`/conversaciones/?cuenta=<id>&red=<red>`), que abre la bandeja de esa red con la cuenta elegida; solo
se ofrece si el usuario puede abrir la bandeja de esa red, la misma pantalla que la concede allí. Una
cuenta caída lleva a reconectarla y una pausada a reactivarla, si el usuario es su responsable. Ningún
enlace apunta a una pantalla fuera de sus permisos. Si algo falla, el inicio sale sin esto.
"""
import logging
from urllib.parse import urlencode

from django.db import transaction

logger = logging.getLogger(__name__)

URL_BANDEJA_UNICA = '/conversaciones/'
CUENTAS_A_LA_VISTA = 6
ORDEN_DE_RED = {'whatsapp': 0, 'facebook': 1, 'instagram': 2, 'tiktok': 3, 'youtube': 4, 'linkedin': 5}
PRIORIDAD_DE_ESTADO = {'desconectado': 0, 'error': 0, 'pendiente': 1, 'pausado': 2, 'conectado': 3}
ESTADOS_CUENTA = {
    'conectado': {'texto': 'Conectada', 'clase': 'estado-conectado', 'punto': 'conectado'},
    'pendiente': {'texto': 'Pendiente', 'clase': 'estado-pendiente', 'punto': 'pendiente'},
    'desconectado': {'texto': 'Desconectada', 'clase': 'estado-error', 'punto': 'error'},
    'error': {'texto': 'Con error', 'clase': 'estado-error', 'punto': 'error'},
    'pausado': {'texto': 'Pausada', 'clase': 'estado-desconectado', 'punto': 'desconectado'},
}
ESTADOS_CAIDOS = ('desconectado', 'error', 'pendiente')
RED_DE_CUENTA = {
    'meta': {'texto': 'WhatsApp oficial', 'clase': 'canal-wa-oficial', 'avatar': '', 'icono': 'fab fa-whatsapp'},
    'baileys': {'texto': 'WhatsApp QR', 'clase': 'canal-baileys', 'avatar': '', 'icono': 'fab fa-whatsapp'},
    'messenger': {'texto': 'Facebook', 'clase': 'canal-messenger', 'avatar': 'avatar-messenger',
                  'icono': 'fab fa-facebook-messenger'},
    'instagram': {'texto': 'Instagram', 'clase': 'canal-instagram', 'avatar': 'avatar-instagram',
                  'icono': 'fab fa-instagram'},
    'tiktok': {'texto': 'TikTok', 'clase': 'canal-tiktok', 'avatar': 'avatar-tiktok', 'icono': 'fab fa-tiktok'},
    'youtube': {'texto': 'YouTube', 'clase': 'canal-youtube', 'avatar': 'avatar-youtube', 'icono': 'fab fa-youtube'},
    'linkedin': {'texto': 'LinkedIn', 'clase': 'canal-linkedin', 'avatar': 'avatar-linkedin', 'icono': 'fab fa-linkedin'},
}
# YouTube y LinkedIn (cuentas por OAuth, whatsapp/cuentas_oauth.py): no tienen bandeja de conversaciones;
# "Ingresar" lleva a sus publicaciones en la vista unificada, que concede su pantalla por red.
CANALES_OAUTH = {
    'youtube': {'clave': 'youtube', 'nombre': 'YouTube', 'icono': 'fab fa-youtube', 'sesiones': '/whatsapp/sesiones/youtube/',
                'bandeja': '/publicaciones/youtube/'},
    'linkedin': {'clave': 'linkedin', 'nombre': 'LinkedIn', 'icono': 'fab fa-linkedin',
                 'sesiones': '/whatsapp/sesiones/linkedin/', 'bandeja': '/publicaciones/linkedin/'},
}
BOTON_DE_ESTADO = {
    'desconectado': 'btn-danger', 'error': 'btn-danger', 'pendiente': 'btn-primary', 'pausado': 'btn-light',
}
NOTA_AVISAR = 'Avisa al responsable para reconectarla.'


def redes_proximas():
    """Las redes que el inicio muestra como "Próximamente" junto a las tarjetas de red (hoy ninguna)."""
    try:
        from seguridad.funciones_inicio_v2 import REDES_PROXIMAS
    except ImportError:
        logger.exception('No se pudieron leer las redes próximas del inicio')
        return ()
    return REDES_PROXIMAS


def preparar_inicio(usuario, data):
    """Usuario, sesiones de su equipo, pantallas que puede abrir y redes donde el equipo tiene cuentas
    (`etapas.redes_visibles`, la misma consulta del menú por redes), o None si la lectura falla.

    Corre en un punto de guardado: con ATOMIC_REQUESTS, una consulta fallida no deja inservible la
    transacción de la petición y el resto del inicio se pinta igual.
    """
    try:
        from seguridad.etapas import redes_visibles
        from seguridad.funciones_inicio import sesiones_del_equipo, urls_permitidas
        modulos = data.get('modulos_permitidos_id')
        if modulos is None:
            modulos = data.get('modulos_id')
        with transaction.atomic():
            permitidas = urls_permitidas(modulos)
            sesiones = sesiones_del_equipo(usuario)
            redes = redes_visibles(usuario)
    except Exception:
        logger.exception('No se pudieron leer las cuentas del equipo para el inicio')
        return None
    return {'usuario': usuario, 'sesiones': sesiones, 'permitidas': permitidas, 'redes': redes}


def url_ingresar(red, sesion_pk):
    """Entrada estable de la bandeja única para una cuenta: redirige a la bandeja de su red con la cuenta
    elegida. La bandeja comprueba que el usuario atienda esa cuenta (`sesiones_visibles`)."""
    return f"{URL_BANDEJA_UNICA}?{urlencode({'cuenta': sesion_pk, 'red': red})}"


def puede_abrir(permitidas, ruta):
    """Regla de `secure_module`: alguna URL de módulo permitida es prefijo de la ruta (sin mayúsculas), con la regla
    B1 de las llaves por red (`whatsapp.bandeja.puede_abrir`: la entrada del menú no concede una red)."""
    from whatsapp.bandeja import puede_abrir as puede_abrir_b1
    rutas = tuple(url for url in permitidas if url)
    return bool(rutas) and puede_abrir_b1(rutas, ruta)


def _detalle(sesion):
    numero = (sesion.numero or '').strip()
    if sesion.proveedor == 'meta':
        return getattr(getattr(sesion, 'config_meta', None), 'display_phone_number', '') or (f'+{numero}' if numero else '')
    if sesion.proveedor == 'baileys':
        return f'+{numero}' if numero else ''
    if sesion.proveedor in ('instagram', 'tiktok'):
        return f"@{numero.lstrip('@')}" if numero else ''
    if sesion.proveedor in CANALES_OAUTH:
        return numero
    return ''


def _cuenta(sesion, usuario, permitidas):
    from seguridad.funciones_inicio import CANAL_DE_PROVEEDOR, _fila_sesion
    canal = CANAL_DE_PROVEEDOR.get(sesion.proveedor) or CANALES_OAUTH[sesion.proveedor]
    fila = _fila_sesion(sesion, usuario, canal['sesiones'] if puede_abrir(permitidas, canal['sesiones']) else '')
    estado = fila['estado']
    detalle = _detalle(sesion)
    nombre = (sesion.nombre or '').strip() or detalle or 'Cuenta sin nombre'
    caida = estado in ESTADOS_CAIDOS
    if (caida or estado == 'pausado') and fila['accion_url']:
        boton = {'texto': fila['accion_texto'], 'url': fila['accion_url'], 'clase': BOTON_DE_ESTADO[estado]}
    elif estado != 'pausado' and puede_abrir(permitidas, canal['bandeja']):
        url = (f"/publicaciones/{canal['clave']}/?{urlencode({'cuenta': sesion.pk})}" if sesion.proveedor in CANALES_OAUTH
               else url_ingresar(canal['clave'], sesion.pk))
        boton = {'texto': 'Ingresar', 'url': url, 'clase': 'btn-primary'}
    else:
        boton = None
    return {
        'red': canal['clave'],
        **{f'red_{campo}': valor for campo, valor in RED_DE_CUENTA[sesion.proveedor].items()},
        'nombre': nombre,
        'detalle': detalle if detalle != nombre else '',
        'estado': estado,
        **{f'estado_{campo}': valor for campo, valor in ESTADOS_CUENTA[estado].items()},
        'boton': boton,
        'nota': NOTA_AVISAR if caida and not fila['accion_url'] and fila['avisar_responsable'] else '',
    }


def _orden(cuenta):
    return PRIORIDAD_DE_ESTADO[cuenta['estado']], ORDEN_DE_RED[cuenta['red']], cuenta['nombre'].lower()


def cuentas_del_inicio(preparado, confi):
    """Lo que pinta `seguridad/_cuentas_inicio.html`, o None si no hay nada que mostrar.

    Primero las cuentas que piden atención, después por red (en el orden de las tarjetas) y nombre; las
    primeras `CUENTAS_A_LA_VISTA` se ven y el resto se despliega. Sin cuentas, invita a conectar las
    redes cuyo tablero puede abrir el usuario; si no puede abrir ninguno, no se muestra nada.
    """
    if not preparado:
        return None
    try:
        from seguridad.etapas import URL_CONECTAR_REDES
        from seguridad.funciones_inicio import CANAL_DE_PROVEEDOR
        from seguridad.funciones_inicio_v2 import _tableros
        usuario, sesiones, permitidas = preparado['usuario'], preparado['sesiones'], preparado['permitidas']
        url_conectar = URL_CONECTAR_REDES if puede_abrir(permitidas, URL_CONECTAR_REDES) else ''
        cuentas = sorted((_cuenta(s, usuario, permitidas) for s in sesiones
                          if s.proveedor in CANAL_DE_PROVEEDOR or s.proveedor in CANALES_OAUTH), key=_orden)
        conectar = [{'nombre': canal['nombre'], 'icono': canal['icono'], 'url': canal['sesiones']}
                    for canal in _tableros(sesiones, permitidas, confi)]
    except Exception:
        logger.exception('No se pudo armar "Mis cuentas" del inicio')
        return None
    if not cuentas and not conectar:
        return None
    return {
        'lista': cuentas,
        'total': len(cuentas),
        'conectadas': sum(1 for cuenta in cuentas if cuenta['estado'] == 'conectado'),
        'limite': CUENTAS_A_LA_VISTA,
        'ocultas': max(len(cuentas) - CUENTAS_A_LA_VISTA, 0),
        'conectar': conectar,
        'url_conectar': url_conectar,
    }


def _en_lista(nombres, conjuncion='o'):
    """'A', 'A o B', 'A, B o C' (o con 'y')."""
    if len(nombres) < 2:
        return ''.join(nombres)
    return f"{', '.join(nombres[:-1])} {conjuncion} {nombres[-1]}"


def tarjeta_sin_redes(preparado, confi):
    """La tarjeta "Aún no has enlazado ninguna red", que el inicio muestra cuando "Mis cuentas" no se ve.

    Muestra las redes en el orden de las tarjetas de arriba: primero las que se pueden conectar (las
    activas en la plataforma; todas, si ninguna lo está) y después las próximas (`REDES_PROXIMAS`), con
    `pronto`. El texto nombra unas y otras, y el botón "Conectar redes" (`etapas.URL_CONECTAR_REDES`,
    donde se conecta cualquier red) solo sale si el usuario puede abrir esa pantalla; sin datos
    preparados no hay botón. Si algo falla, None: la plantilla usa su texto general y no pinta botón.
    """
    try:
        from seguridad.etapas import URL_CONECTAR_REDES
        conectables, proximas = _redes_de_la_plataforma(confi)
        texto = f"Conecta {_en_lista([canal['nombre'] for canal in conectables])} para empezar a recibir conversaciones."
        if proximas:
            texto += f" {_en_lista([red['nombre'] for red in proximas], 'y')}, muy pronto."
        permitidas = preparado['permitidas'] if preparado else set()
        return {
            'redes': [{'clave': canal['clave'], 'icono': canal['icono'], 'pronto': False} for canal in conectables]
            + [{'clave': red['clave'], 'icono': red['icono'], 'pronto': True} for red in proximas],
            'texto': texto,
            'url_conectar': URL_CONECTAR_REDES if puede_abrir(permitidas, URL_CONECTAR_REDES) else '',
        }
    except Exception:
        logger.exception('No se pudo armar la tarjeta "Aún no has enlazado ninguna red" del inicio')
        return None


def _redes_de_la_plataforma(confi):
    """La lista de redes del inicio en el orden de las tarjetas de arriba: (conectables, próximas). Las
    conectables son las activas en la plataforma (todas, si ninguna lo está; LinkedIn y YouTube, si su interruptor
    de Configuración del sitio › Canales está encendido); las próximas salen de
    `REDES_PROXIMAS`. La usan la tarjeta "Aún no has enlazado ninguna red" y "Conectar otra red"."""
    from seguridad.funciones_inicio import CANALES
    from seguridad.funciones_inicio_v2 import _canal_habilitado
    en_orden = sorted(CANALES, key=lambda canal: ORDEN_DE_RED[canal['clave']])
    conectables = [canal for canal in en_orden if _canal_habilitado(canal, confi)] or en_orden
    from seguridad.redes import POR_CLAVE
    for clave in sorted(CANALES_OAUTH, key=ORDEN_DE_RED.get):
        if not getattr(confi, f'canal_{clave}_activo', True):
            continue
        conectables.append({**CANALES_OAUTH[clave], 'icono': (POR_CLAVE.get(clave) or {}).get('icono') or CANALES_OAUTH[clave]['icono']})
    return conectables, list(redes_proximas())


def canales_de_la_fila(canales_def, preparado):
    """Las tarjetas de red de arriba del inicio, al estilo de Odoo: solo las redes con cuentas del equipo
    (`preparado['redes']`, de `etapas.redes_visibles`), en el orden de `canales_def`, cuya clave va
    primero. Sin datos preparados salen todas, como antes."""
    if not preparado or preparado.get('redes') is None:
        return list(canales_def)
    return [canal for canal in canales_def if canal[0] in preparado['redes']]


def tarjeta_conectar_red(preparado, confi):
    """La tarjeta "Conectar otra red" del final de la fila, o None.

    Sale solo si la fila tiene alguna red del equipo (sin ninguna, la fila no se muestra y la invitación
    es la de "Mis cuentas" o la tarjeta "Aún no has enlazado ninguna red") y si el usuario puede abrir
    `etapas.URL_CONECTAR_REDES`. Muestra en pequeño las redes que faltan y las próximas.
    """
    if not preparado or not preparado.get('redes'):
        return None
    try:
        from seguridad.etapas import URL_CONECTAR_REDES
        if not puede_abrir(preparado['permitidas'], URL_CONECTAR_REDES):
            return None
        conectables, proximas = _redes_de_la_plataforma(confi)
        faltan = [canal for canal in conectables if canal['clave'] not in preparado['redes']]
        etiqueta = 'Conectar otra red'
        if faltan:
            etiqueta += f". Faltan {_en_lista([canal['nombre'] for canal in faltan], 'y')}"
        if proximas:
            etiqueta += f". {_en_lista([red['nombre'] for red in proximas], 'y')}, muy pronto"
        return {
            'url': URL_CONECTAR_REDES,
            'faltan': [{'clave': canal['clave'], 'nombre': canal['nombre'], 'icono': canal['icono']}
                       for canal in faltan],
            'proximas': [{'clave': red['clave'], 'nombre': red['nombre'], 'icono': red['icono']} for red in proximas],
            'etiqueta': f'{etiqueta}.',
        }
    except Exception:
        logger.exception('No se pudo armar la tarjeta "Conectar otra red" del inicio')
        return None


NOMBRE_DE_RED = {'whatsapp': 'WhatsApp', 'facebook': 'Facebook', 'instagram': 'Instagram', 'tiktok': 'TikTok',
                 'youtube': 'YouTube', 'linkedin': 'LinkedIn'}
ICONO_DE_RED = {'whatsapp': 'fab fa-whatsapp', 'facebook': 'fab fa-facebook-f', 'instagram': 'fab fa-instagram',
                'tiktok': 'fab fa-tiktok', 'youtube': 'fab fa-youtube', 'linkedin': 'fab fa-linkedin-in'}
# Bandeja y comentarios de cada red (rutas de fastchatdj/urls.py); las publicaciones salen de
# `whatsapp.publicaciones_unificadas.SEGMENTOS_DE_RED`, la misma regla de la vista unificada.
REDES_CON_MENSAJES = ('whatsapp', 'facebook', 'instagram', 'tiktok')
REDES_CON_COMENTARIOS = ('facebook', 'instagram', 'tiktok', 'youtube', 'linkedin')
ICONO_MENSAJES = 'fa fa-comments'
ICONO_COMENTARIOS = 'fa fa-comment-dots'
ICONO_CONEXION = 'fa fa-plug'


def _accesos_de_red(clave, permitidas):
    """Accesos de una red en el orden mensajes, publicaciones por tipo, comentarios y conexión, solo hacia
    pantallas que el usuario puede abrir; más los tipos de publicación previstos, sin enlace."""
    from seguridad.funciones_inicio import CANAL_DE_PROVEEDOR
    from whatsapp.publicaciones_unificadas import SEGMENTOS, SEGMENTOS_DE_RED, SEGMENTOS_PREVISTOS
    accesos = []
    if clave in REDES_CON_MENSAJES:
        accesos.append({'nombre': 'Mensajes', 'icono': ICONO_MENSAJES, 'url': f'/conversaciones/{clave}/'})
    for segmento in SEGMENTOS_DE_RED.get(clave, ()):
        nombre, icono = SEGMENTOS[segmento]
        accesos.append({'nombre': nombre, 'icono': icono, 'url': f'/publicaciones/{clave}/{segmento}/'})
    if clave in REDES_CON_COMENTARIOS:
        accesos.append({'nombre': 'Comentarios', 'icono': ICONO_COMENTARIOS, 'url': f'/comentarios/{clave}/'})
    tableros = [canal['sesiones'] for canal in list(CANAL_DE_PROVEEDOR.values()) + list(CANALES_OAUTH.values())
                if canal['clave'] == clave]
    if tableros:
        accesos.append({'nombre': 'Conexión', 'icono': ICONO_CONEXION, 'url': tableros[0]})
    visibles = [acceso for acceso in accesos if puede_abrir(permitidas, acceso['url'])]
    previstos = [{'nombre': SEGMENTOS[segmento][0], 'icono': SEGMENTOS[segmento][1]}
                 for segmento in SEGMENTOS_PREVISTOS.get(clave, ())]
    return visibles, previstos


def mis_redes_del_inicio(cuentas, preparado):
    """Las cuentas de `cuentas_del_inicio` agrupadas por red, una sola vez en el inicio: por cada red su
    resumen de estados y los accesos que permite (mensajes, publicaciones, reels, videos, comentarios,
    conexión). Dentro de cada red se conserva el orden de las cuentas: primero las que piden atención."""
    if not cuentas or not cuentas.get('lista') or not preparado:
        return []
    try:
        grupos = {}
        for cuenta in cuentas['lista']:
            grupos.setdefault(cuenta['red'], []).append(cuenta)
        redes = []
        for clave in sorted(grupos, key=lambda red: ORDEN_DE_RED.get(red, len(ORDEN_DE_RED))):
            lista = grupos[clave]
            accesos, previstos = _accesos_de_red(clave, preparado['permitidas'])
            redes.append({
                'clave': clave,
                'nombre': NOMBRE_DE_RED.get(clave, clave.title()),
                'icono': ICONO_DE_RED.get(clave, 'fa fa-share-nodes'),
                'cuentas': lista,
                'total': len(lista),
                'conectadas': sum(1 for cuenta in lista if cuenta['estado'] == 'conectado'),
                'pausadas': sum(1 for cuenta in lista if cuenta['estado'] == 'pausado'),
                'caidas': sum(1 for cuenta in lista if cuenta['estado'] in ESTADOS_CAIDOS),
                'accesos': accesos,
                'previstos': previstos,
            })
        return redes
    except Exception:
        logger.exception('No se pudo agrupar "Mis redes" del inicio')
        return []
