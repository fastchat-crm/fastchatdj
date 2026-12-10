"""Bandeja única: las conversaciones y los comentarios de todas las redes en un solo lugar.

`/conversaciones/<red>/<estado>/` y `/comentarios/<red>/` (`whatsapp/view_bandeja.py`) delegan en
las vistas de siempre. Este módulo arma el catálogo de redes y estados, sus URLs, quién puede abrir
cada una y el contexto de la barra común (`whatsapp/bandeja/_barra.html` en el chat y
`_barra_pagina.html` en comentarios). Las URLs por red de antes (`/<red>/conversaciones*/`, `/<red>/comentarios/`)
solo redirigen (302, `a_la_bandeja_unica`) a su URL integrada.

Permisos (regla B1, lote integrar_permisos_red del 2026-12-08): cada red, y en conversaciones cada estado, la concede
su llave integrada, que es su propia URL: `/conversaciones/<red>/<estado>/`, `/comentarios/<red>/`,
`/publicaciones/<red>/` y `/respuestas-automaticas/<red>/` (`llaves_de_red`). Las entradas del menú
(`/conversaciones/`, `/comentarios/`, `/publicaciones/`, `/respuestas-automaticas/`, `RAICES`) abren su raíz pero no
conceden ninguna red (`puede_abrir`, `con_guardia`). Mientras queden módulos con las URLs por red de antes, cada una
equivale a su llave integrada y al revés (`puede_abrir`; `con_equivalentes` para las listas de URLs), así el código se despliega antes que los datos
(`scripts/integrar_permisos_red.py`) y las pantallas que aún enlazan o comprueban una URL de antes siguen igual.
Ver .ai/docs/conversaciones.md § Bandeja única.
"""
import copy
from functools import lru_cache

from django.db.models import Count, F, Q
from django.http import HttpResponseRedirect

from core.funciones import secure_module

AREA = 'Mensajes'
PREFIJO_CONVERSACIONES = '/conversaciones/'
PREFIJO_COMENTARIOS = '/comentarios/'
PREFIJO_PUBLICACIONES = '/publicaciones/'
CONVERSACIONES_POR_TRAMO = 50
PREFIJO_RESPUESTAS = '/respuestas-automaticas/'
RAICES = (PREFIJO_CONVERSACIONES, PREFIJO_COMENTARIOS, PREFIJO_PUBLICACIONES, PREFIJO_RESPUESTAS)

REDES = ('whatsapp', 'instagram', 'facebook', 'tiktok')
CANAL_DE_RED = {'whatsapp': None, 'instagram': 'instagram', 'facebook': 'messenger', 'tiktok': 'tiktok'}
RED_DE_PROVEEDOR = {
    'baileys': 'whatsapp', 'meta': 'whatsapp', 'instagram': 'instagram', 'messenger': 'facebook', 'tiktok': 'tiktok',
}
TODAS = 'todas'
CLAVE_CUENTA_EN_PAUSA = 'bandeja_cuenta_en_pausa'
REDES_COMENTARIO = ('instagram', 'facebook', 'tiktok')
REDES_COMENTARIO_EN_VIVO = ('youtube', 'linkedin')
REDES_REGLAS = ('instagram', 'facebook')
NOMBRE_RED = {'whatsapp': 'WhatsApp', 'instagram': 'Instagram', 'facebook': 'Facebook', 'tiktok': 'TikTok',
              'youtube': 'YouTube', 'linkedin': 'LinkedIn', TODAS: 'Todas'}
ICONO_RED = {
    'whatsapp': 'fab fa-whatsapp', 'instagram': 'fab fa-instagram', 'facebook': 'fab fa-facebook',
    'tiktok': 'fab fa-tiktok', 'youtube': 'fab fa-youtube', 'linkedin': 'fab fa-linkedin', TODAS: 'fa fa-layer-group',
}

ESTADOS_CONVERSACION = {
    'abiertas': {
        'nombre': 'Abiertas', 'icono': 'fa fa-comment-dots', 'clave_url': 'url_conversaciones',
        'clave_total': 'total_abiertas', 'id_total': 'total-abiertas-badge',
        'ayuda': 'Conversaciones en curso',
    },
    'caducadas': {
        'nombre': 'Caducadas', 'icono': 'fa fa-ban', 'clave_url': 'url_caducadas',
        'clave_total': 'total_caducadas', 'id_total': 'total-caducadas-badge',
        'ayuda': 'El cliente escribió hace más de 24 horas: solo puedes retomarlas con una plantilla aprobada',
    },
    'por-reconectar': {
        'nombre': 'Por reconectar', 'icono': 'fa fa-hourglass-half', 'clave_url': 'url_pendientes',
        'clave_total': None, 'id_total': '',
        'ayuda': 'Les enviaste una plantilla para retomar la conversación y esperas su respuesta',
    },
    'cerradas': {
        'nombre': 'Cerradas', 'icono': 'fa fa-check-circle', 'clave_url': 'url_finalizadas',
        'clave_total': 'total_finalizadas', 'id_total': 'total-finalizadas-badge',
        'ayuda': 'Conversaciones finalizadas',
    },
}
ORDEN_ESTADOS = ('abiertas', 'caducadas', 'por-reconectar', 'cerradas')
ESTADOS_TODAS = ('abiertas', 'caducadas', 'cerradas')

def _branding(red):
    from .view_conversaciones import BRANDING_INBOX_CANAL
    return BRANDING_INBOX_CANAL[CANAL_DE_RED[red]]


def tramo(consulta, desde, limite=CONVERSACIONES_POR_TRAMO):
    """«Cargar más» de la lista de chats: `limite` filas de `consulta` a partir de `desde` y el `desde` del tramo
    siguiente (None si no quedan). Una consulta con LIMIT `limite + 1`, sin COUNT."""
    try:
        desde = max(0, int(str(desde).strip()))
    except (TypeError, ValueError):
        desde = 0
    filas = list(consulta[desde:desde + limite + 1])
    return (filas[:limite], desde + limite) if len(filas) > limite else (filas, None)


def url_del_tramo(request, desde):
    """La misma dirección pedida (ruta y filtros) con `desde`: el enlace de «Cargar más»."""
    consulta = request.GET.copy()
    consulta['desde'] = desde
    return f'{request.path}?{consulta.urlencode()}'


def red_de_canal(canal_fijo):
    """Red de la bandeja para el `canal_fijo` de las vistas de conversaciones (None = WhatsApp)."""
    return next((red for red, canal in CANAL_DE_RED.items() if canal == (canal_fijo or None)), 'whatsapp')


def estados_de_red(red):
    """Estados que existen en la red, en orden: Caducadas solo en WhatsApp, Por reconectar donde hay plantillas."""
    branding = _branding(red)
    disponibles = {'abiertas', 'cerradas'}
    if branding.get('tiene_caducadas'):
        disponibles.add('caducadas')
    if branding.get('tiene_pendientes'):
        disponibles.add('por-reconectar')
    return [estado for estado in ORDEN_ESTADOS if estado in disponibles]


def url_conversaciones(red, estado):
    return f'{PREFIJO_CONVERSACIONES}{red}/{estado}/'


def url_conversaciones_red(red, estado):
    """Llave de ese estado de la red (regla B1): su URL integrada; '' si la red no lo tiene."""
    return url_conversaciones(red, estado) if estado in estados_de_red(red) else ''


def proveedores_de(redes):
    return [proveedor for proveedor, red in RED_DE_PROVEEDOR.items() if red in redes]


def redes_permitidas(rutas, redes, estado):
    """Redes de `redes` donde el rol tiene la llave de ese estado (regla B1)."""
    return [red for red in redes if ruta_permiso_conversaciones(rutas, red, estado)]


def filtro_bandeja_todas(usuario, proveedores, cuenta=None):
    """Q de la bandeja "Todas": lo que el usuario puede leer sesión por sesión (`filtro_conversaciones_legibles`:
    cuentas activas y en pausa), solo de los proveedores de las redes que su rol abre y, con `cuenta`, de esa sesión.

    El alcance de `filtro_conversaciones_legibles` ya se limita a las sesiones del usuario, así que una
    cuenta de otro equipo, eliminada o inexistente no devuelve nada.
    """
    from .permisos_sesion import filtro_conversaciones_legibles
    filtro = filtro_conversaciones_legibles(usuario) & Q(contacto__sesion__proveedor__in=list(proveedores))
    if cuenta is not None:
        filtro &= Q(contacto__sesion_id=cuenta)
    return filtro


def url_comentarios(red):
    return f'{PREFIJO_COMENTARIOS}{red}/'


def url_comentarios_red(red):
    """Llave de los comentarios de la red (regla B1): su URL integrada; 'todas' no tiene."""
    return url_comentarios(red) if red in REDES_COMENTARIO + REDES_COMENTARIO_EN_VIVO else ''


def url_reglas_red(red):
    """Llave de las respuestas automáticas de la red (regla B1); '' si la red no tiene reglas de comentarios."""
    return f'{PREFIJO_RESPUESTAS}{red}/' if red in REDES_REGLAS else ''


@lru_cache(maxsize=None)
def _llaves():
    from .publicaciones_unificadas import REDES as REDES_PUBLICACION
    llaves = {}
    for red in REDES:
        branding = _branding(red)
        for estado in estados_de_red(red):
            llaves[url_conversaciones(red, estado)] = branding[ESTADOS_CONVERSACION[estado]['clave_url']]
    for red in REDES_COMENTARIO + REDES_COMENTARIO_EN_VIVO:
        llaves[url_comentarios(red)] = f'/{red}/comentarios/'
    for red in REDES_PUBLICACION:
        llaves[f'{PREFIJO_PUBLICACIONES}{red}/'] = f'/{red}/publicaciones/'
    for red in REDES_REGLAS:
        llaves[url_reglas_red(red)] = f'/{red}/reglas-comentarios/'
    return tuple(llaves.items())


def llaves_de_red():
    """{llave integrada por red: URL por red de antes que reemplaza}. Es el catálogo de la regla B1, del editor de
    roles y de `scripts/integrar_permisos_red.py`."""
    return dict(_llaves())


NOMBRE_TIPO_LLAVE = {'conversaciones': 'Conversaciones', 'comentarios': 'Comentarios', 'publicaciones': 'Publicaciones',
                     'respuestas-automaticas': 'Respuestas automáticas'}


def nombre_de_llave(llave):
    """Nombre del `Modulo` de una llave: «Conversaciones · Instagram · Abiertas», «Comentarios · YouTube»,
    «Respuestas automáticas · Facebook». Lo usan `scripts/integrar_permisos_red.py` y `seed_modulos`."""
    partes = [parte for parte in llave.split('/') if parte]
    nombre = f'{NOMBRE_TIPO_LLAVE[partes[0]]} · {NOMBRE_RED[partes[1]]}'
    return f"{nombre} · {ESTADOS_CONVERSACION[partes[2]]['nombre']}" if len(partes) > 2 else nombre


def llaves_por_tipo():
    """[(tipo, [(red, llave)])]: las llaves por red agrupadas por tipo, para el editor de roles. Contactos usa las URLs
    por red de siempre (`contactos_unificados.URL_POR_RED`): su pantalla integrada es de solo lectura y el alta, la
    edición y la importación siguen en la de cada red."""
    from . import contactos_unificados
    from .publicaciones_unificadas import REDES as REDES_PUBLICACION
    llaves = llaves_de_red()
    tipos = []
    for estado in ORDEN_ESTADOS:
        filas = [(red, url_conversaciones(red, estado)) for red in REDES if url_conversaciones(red, estado) in llaves]
        tipos.append((f"Conversaciones · {ESTADOS_CONVERSACION[estado]['nombre']}", filas))
    tipos.append(('Comentarios', [(red, url_comentarios_red(red)) for red in REDES_COMENTARIO + REDES_COMENTARIO_EN_VIVO]))
    tipos.append(('Publicaciones', [(red, f'{PREFIJO_PUBLICACIONES}{red}/') for red in REDES_PUBLICACION]))
    tipos.append(('Respuestas automáticas', [(red, url_reglas_red(red)) for red in REDES_REGLAS]))
    tipos.append(('Contactos', list(contactos_unificados.URL_POR_RED.items())))
    return tipos


def es_llave_de_red(ruta):
    """True si `ruta` es (o cuelga de) una llave integrada por red: `/<raíz>/<red>/...` con la red con nombre propio."""
    partes = (ruta or '').lower().split('/')
    return len(partes) > 3 and f'/{partes[1]}/' in RAICES and partes[2] in NOMBRE_RED and partes[2] != TODAS


def con_equivalentes(rutas):
    """`rutas` (en minúsculas) más la otra cara de cada par de `llaves_de_red`: la llave integrada de cada URL por red
    de antes que tenga el rol y la URL de antes de cada llave integrada. Así el código funciona antes y después del
    script de datos. TRANSITORIO: cuando no quede ningún `Modulo` con URLs por red de antes, se quita esta función y
    sus usos (`puede_abrir`, `seguridad.redes.urls_permitidas`, `seguridad.funciones_inicio.urls_permitidas`) y el
    cambio de ruta de `con_guardia`; ver .ai/docs/conversaciones.md § Llaves de red integradas."""
    rutas = tuple((ruta or '').lower() for ruta in rutas if ruta)
    presentes = set(rutas)
    extra = []
    for llave, anterior in _llaves():
        if llave in presentes and anterior not in presentes:
            extra.append(anterior)
        elif anterior in presentes and llave not in presentes:
            extra.append(llave)
    return rutas + tuple(extra)


def ruta_unificada(ruta):
    """URL integrada que reemplaza a la URL por red `ruta` (conversaciones en cualquier estado, comentarios,
    publicaciones o reglas); '' si `ruta` no es una de ellas."""
    ruta = (ruta or '').lower()
    return next((llave for llave, anterior in _llaves() if ruta and anterior == ruta), '')


def a_la_bandeja_unica(request, *args, **kwargs):
    """Vista de las URLs por red de conversaciones y comentarios: solo redirige (302) a su URL integrada, con la misma
    consulta, en cualquier método. Decisión del dueño del 2026-12-08 ("Redirigir y borrar de BD"): su módulo se borra y
    el permiso es la llave integrada, que la bandeja única comprueba (`con_guardia`)."""
    destino = ruta_unificada(request.path) or PREFIJO_CONVERSACIONES
    consulta = request.GET.urlencode()
    return HttpResponseRedirect(f'{destino}?{consulta}' if consulta else destino)


def en_bandeja(request):
    return (getattr(request, 'path', '') or '').startswith(PREFIJO_CONVERSACIONES)


def branding_inbox(request, canal_fijo):
    """`BRANDING_INBOX_CANAL` del canal; dentro de `/conversaciones/` sus URLs apuntan a la bandeja.

    Las plantillas y las respuestas JSON (pestañas, AJAX, redirecciones tras cerrar o reactivar)
    salen de estas URLs, así quien entra por la bandeja no vuelve a las rutas por red.
    """
    from .view_conversaciones import BRANDING_INBOX_CANAL
    branding = BRANDING_INBOX_CANAL.get(canal_fijo, BRANDING_INBOX_CANAL[None])
    if not en_bandeja(request):
        return branding
    red = red_de_canal(canal_fijo)
    unificado = dict(branding)
    for estado in estados_de_red(red):
        unificado[ESTADOS_CONVERSACION[estado]['clave_url']] = url_conversaciones(red, estado)
    return unificado


def _memo(usuario, clave, calcular):
    """Una sola consulta por petición: el usuario de la petición guarda el resultado."""
    if not hasattr(usuario, clave):
        setattr(usuario, clave, calcular())
    return getattr(usuario, clave)


def rutas_del_usuario(usuario):
    """URLs de módulo que el usuario puede abrir, con la misma fuente que `secure_module`.

    None significa todas (superusuario); una tupla vacía, ninguna.
    """
    if getattr(usuario, 'is_superuser', False):
        return None
    if not getattr(usuario, 'is_staff', False):
        return ()

    def calcular():
        from seguridad.models import GroupModulo, Modulo
        ids = GroupModulo.objects.filter(group__in=usuario.groups.all()).values_list('modulos__id', flat=True)
        return tuple((url or '').lower() for url in Modulo.objects.filter(status=True, id__in=ids).values_list('url', flat=True))
    return _memo(usuario, '_fc_bandeja_rutas', calcular)


def puede_abrir(rutas, ruta):
    """Regla de `secure_module` sobre `rutas_del_usuario`: algún módulo es prefijo de la ruta. Regla B1: una ruta por
    red (`es_llave_de_red`) no la concede la entrada del menú de su raíz (`RAICES`), solo una llave de esa red; la ruta
    de la red entera (`/conversaciones/instagram/`) la abre cualquier llave que cuelgue de ella. Una llave y su URL por
    red de antes (`llaves_de_red`) valen lo mismo mientras quede alguno de los dos módulos (`con_equivalentes`)."""
    if rutas is None:
        return True
    ruta = (ruta or '').lower()
    if not ruta:
        return False
    llave = es_llave_de_red(ruta)
    return any((ruta.startswith(prefijo) and not (llave and prefijo in RAICES)) or (llave and prefijo.startswith(ruta))
               for prefijo in con_equivalentes(rutas))


def ruta_permiso_conversaciones(rutas, red, estado):
    """Llave que concede ver ese estado de la red; None si el rol no la tiene.

    La entrada `/conversaciones/` no cuenta: es solo el menú y la raíz, así nadie gana redes ni
    estados que su rol no tenía.
    """
    llave = url_conversaciones_red(red, estado)
    return llave if llave and puede_abrir(rutas, llave) else None


def ruta_permiso_comentarios(rutas, red, redes):
    """Igual para comentarios. 'Todas' pide permiso en cada red que mezcla."""
    if red == TODAS:
        llaves = [url_comentarios_red(r) for r in redes]
        return llaves[0] if llaves and all(puede_abrir(rutas, llave) for llave in llaves) else None
    llave = url_comentarios_red(red)
    return llave if llave and puede_abrir(rutas, llave) else None


def con_guardia(request, ruta_permiso, vista, *args, **kwargs):
    """Corre `vista(request, ...)` detrás de `secure_module`, evaluado sobre `ruta_permiso`.

    `secure_module` decide por `request.path`. Aquí recibe una copia de la petición con la ruta que
    concede el permiso (la raíz o la llave de la red) y la vista recibe la petición original, así la
    regla de acceso (staff, perfil, módulos por prefijo) es exactamente la de siempre. Además, una llave por
    red pide la llave o su URL de antes (`puede_abrir`): la entrada del menú de su raíz no basta; sin ellas, la página
    «Sin acceso». Si el rol solo tiene la URL de antes (antes de correr el script de datos), `secure_module` se evalúa
    sobre esa URL.
    """
    from seguridad.perfiles import respuesta_sin_seccion
    copia = copy.copy(request)
    copia.path = ruta_permiso
    anterior = dict(_llaves()).get((ruta_permiso or '').lower())
    if anterior:
        rutas = rutas_del_usuario(request.user)
        if rutas is not None and not any(ruta_permiso.lower().startswith(p) for p in rutas) \
                and any(anterior.startswith(p) for p in rutas):
            copia.path = anterior

    def protegida(_copia):
        if es_llave_de_red(ruta_permiso) and not puede_abrir(rutas_del_usuario(request.user), ruta_permiso):
            return respuesta_sin_seccion(request)
        return vista(request, *args, **kwargs)
    return secure_module(protegida)(copia)


def redes_conversacion(usuario):
    """Redes con al menos una sesión que el usuario puede leer (dueño o miembro; activa o en pausa), en el orden
    de `REDES`. Una red con todas sus cuentas en pausa sigue en la bandeja: se leen, no se responden."""
    from .permisos_sesion import sesiones_legibles
    proveedores = _memo(usuario, '_fc_bandeja_proveedores', lambda: set(sesiones_legibles(usuario).values_list('proveedor', flat=True)))
    return [red for red in REDES if any(RED_DE_PROVEEDOR.get(p) == red for p in proveedores)]


def cuenta_en_pausa_pedida(request):
    """Id de la cuenta en pausa que la bandeja debe mostrar, o None.

    `leer_sesion_id` solo acepta y guarda cuentas activas: es la sesión global con la que trabajan los envíos,
    las campañas y los contactos. Una cuenta en pausa que el usuario puede leer se acepta aquí cuando llega en
    `?sesion=` y se recuerda aparte, solo para la bandeja, hasta que el usuario elige otra cuenta (en la bandeja o
    en el selector global). Elegirla aquí nunca la convierte en la sesión global; la que ya era global y se pausó
    después la resuelve `sesion_global_vigente`.
    """
    from core.funciones import WA_SESION_ACTIVA_KEY, decrypt_sesion_id
    from .permisos_sesion import sesiones_legibles
    sesion = getattr(request, 'session', None)
    if sesion is None:
        return None

    def en_pausa(pk):
        return sesiones_legibles(request.user).filter(pk=pk, activo=False).exists()

    sesion_global = sesion.get(WA_SESION_ACTIVA_KEY) or 0
    pedida = decrypt_sesion_id((request.GET.get('sesion') or request.GET.get('sesion_id') or '').strip(), default=None)
    if pedida is not None:
        if en_pausa(pedida):
            if sesion.get(CLAVE_CUENTA_EN_PAUSA) != [pedida, sesion_global]:
                sesion[CLAVE_CUENTA_EN_PAUSA] = [pedida, sesion_global]
            return pedida
        sesion.pop(CLAVE_CUENTA_EN_PAUSA, None)
        return None
    recordada = sesion.get(CLAVE_CUENTA_EN_PAUSA)
    if recordada:
        if recordada[1] == sesion_global and en_pausa(recordada[0]):
            return recordada[0]
        sesion.pop(CLAVE_CUENTA_EN_PAUSA, None)
    return None


def cuenta_del_encabezado(request, cuentas):
    """La cuenta elegida en el selector del encabezado (`session['wa_sesion_id']`) como filtro por defecto de una
    pantalla, solo si está entre `cuentas` (objetos con `pk` y `activo`, o dicts con `id` y `en_pausa`): si es de otra
    red o el usuario ya no la ve, None ("Todas"). Una cuenta en pausa no se elige si hay otra activa, como en
    `sesion_global_vigente`. Solo lee: no cambia la selección del encabezado. Pedido del dueño del 2026-12-05: que
    cada pantalla arranque con la cuenta marcada arriba."""
    from core.funciones import WA_SESION_ACTIVA_KEY
    try:
        elegida = int(getattr(request, 'session', {}).get(WA_SESION_ACTIVA_KEY) or 0)
    except (TypeError, ValueError):
        return None
    if not elegida:
        return None

    def datos(cuenta):
        if isinstance(cuenta, dict):
            return cuenta.get('id'), not cuenta.get('en_pausa')
        return cuenta.pk, getattr(cuenta, 'activo', True)

    filas = [datos(c) for c in cuentas]
    activa = dict(filas).get(elegida)
    if activa is None:
        return None
    if not activa and any(a for _i, a in filas):
        return None
    return elegida


def sesion_global_vigente(sesiones, sesion_id):
    """`sesion_id` tal como lo da `leer_sesion_id`, salvo que esa cuenta esté en pausa y haya otra activa: None.

    `leer_sesion_id` devuelve la sesión global guardada sin revalidarla, así que puede ser una cuenta que se pausó
    después de elegirla. Nadie la pidió para leer (eso es `cuenta_en_pausa_pedida`), y la bandeja debe abrir en
    una cuenta que se pueda atender: con None la vista cae en la primera de `sesiones`, que van ordenadas con las
    activas primero. Es lo que pasaba antes de que las cuentas en pausa entraran al selector. Si todas las cuentas
    de la red están en pausa, se respeta la guardada y se abre para leer.
    """
    if sesion_id and sesiones.filter(pk=sesion_id, activo=False).exists() and sesiones.filter(activo=True).exists():
        return None
    return sesion_id


def redes_comentario(usuario, en_vivo=False):
    """Redes con cuentas cuyo inbox de comentarios ve el usuario (mismo alcance que `comentariosView`). Con
    `en_vivo`, las de `REDES_COMENTARIO_EN_VIVO` (YouTube y LinkedIn: el proveedor se llama como la red)."""
    from .permisos_sesion import sesiones_vista_completa
    proveedores = _memo(usuario, '_fc_bandeja_proveedores_comentarios',
                        lambda: set(sesiones_vista_completa(usuario).values_list('proveedor', flat=True)))
    if en_vivo:
        return [red for red in REDES_COMENTARIO_EN_VIVO if red in proveedores]
    return [red for red in REDES_COMENTARIO if any(RED_DE_PROVEEDOR.get(p) == red for p in proveedores)]


def redes_comentario_en_vivo(usuario):
    """YouTube y LinkedIn con cuentas cuyo inbox de comentarios ve el usuario (misma consulta memorizada que
    `redes_comentario`). Sus comentarios se leen en vivo de la API: no son `ComentarioSocial`."""
    return [red for red in redes_comentario(usuario, en_vivo=True) if red in REDES_COMENTARIO_EN_VIVO]


def no_leidas_por_red(usuario):
    """Conversaciones abiertas con mensajes del cliente sin leer, por red.

    Es el mismo número que el "sin leer" que tenía la pestaña Abiertas de cada red (`badge_scope` de
    `conversacionesSinGuardia`): en las sesiones donde el usuario tiene vista completa, todas; en las demás,
    solo las que tiene asignadas.
    """
    from .models import ConversacionWhatsApp
    from .permisos_sesion import sesiones_visibles, sesiones_vista_completa
    filas = (
        ConversacionWhatsApp.objects
        .filter(
            Q(contacto__sesion__in=sesiones_visibles(usuario)),
            Q(contacto__sesion__in=sesiones_vista_completa(usuario)) | Q(asignado_a=usuario),
            contacto__status=True, status=True, estado_conversacion=0,
            mensajes__leido=False, mensajes__remitente=F('contacto__contacto_numero'),
        )
        .values('contacto__sesion__proveedor')
        .annotate(total=Count('id', distinct=True))
        .order_by()
    )
    totales = {}
    for fila in filas:
        red = RED_DE_PROVEEDOR.get(fila['contacto__sesion__proveedor'])
        if red:
            totales[red] = totales.get(red, 0) + fila['total']
    return totales


def nuevos_por_red(usuario):
    """Comentarios nuevos por red, con el alcance de `comentariosView`."""
    from .models import ComentarioSocial
    from .permisos_sesion import sesiones_vista_completa
    filas = (
        ComentarioSocial.objects
        .filter(status=True, estado='nuevo', dm_enviado=False, sesion__in=sesiones_vista_completa(usuario))
        .values('canal').annotate(total=Count('id')).order_by()
    )
    return {fila['canal']: fila['total'] for fila in filas}


def destino_conversacion(usuario, conversacion):
    """(red, estado) donde vive una conversación que el usuario puede ver; None si no puede."""
    from .permisos_sesion import puede_ver_conversacion
    if not conversacion or not puede_ver_conversacion(usuario, conversacion):
        return None
    red = RED_DE_PROVEEDOR.get(getattr(conversacion.sesion, 'proveedor', ''))
    if not red:
        return None
    estados = estados_de_red(red)
    if conversacion.estado_conversacion == 1 or conversacion.conversacion_finalizada:
        if conversacion.pendiente_reconexion and not conversacion.reconectada and 'por-reconectar' in estados:
            return red, 'por-reconectar'
        return red, 'cerradas'
    if 'caducadas' in estados and conversacion.vence_meta_expirada:
        return red, 'caducadas'
    return red, 'abiertas'


def abre_conversaciones(rutas):
    """True si el rol tiene al menos una llave de conversaciones por red (lo único que concede)."""
    return any(puede_abrir(rutas, url) for url in (url_conversaciones_red(r, e) for r in REDES for e in estados_de_red(r)) if url)


def abre_comentarios(rutas):
    return any(puede_abrir(rutas, url_comentarios_red(r)) for r in REDES_COMENTARIO + REDES_COMENTARIO_EN_VIVO)


def areas_seguimiento(rutas, actual):
    """Conversaciones y Comentarios (sección Mensajes del menú) si el usuario puede abrir las dos.

    La barra las enlaza para saltar de una a otra: el layout del chat no tiene menú lateral.
    """
    conversaciones, comentarios = abre_conversaciones(rutas), abre_comentarios(rutas)
    if not (conversaciones and comentarios):
        return []
    return [
        {'clave': 'conversaciones', 'nombre': 'Conversaciones', 'url': PREFIJO_CONVERSACIONES, 'activa': actual == 'conversaciones'},
        {'clave': 'comentarios', 'nombre': 'Comentarios', 'url': PREFIJO_COMENTARIOS, 'activa': actual == 'comentarios'},
    ]


def _item_red(red, url, activa, contador, etiqueta_contador):
    return {
        'clave': red, 'nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red], 'url': url,
        'activa': activa, 'contador': contador or 0, 'etiqueta_contador': etiqueta_contador,
    }


def _contar(items, totales, incluir_activa=True):
    """Contador de cada chip: lo de su red; el de "Todas", la suma de todas."""
    for item in items:
        if incluir_activa or not item['activa']:
            item['contador'] = sum(totales.values()) if item['clave'] == TODAS else totales.get(item['clave'], 0)


def barra_conversaciones(request, canal_fijo, estado_actual, totales=None):
    """Contexto de la barra en las pantallas de conversaciones de la bandeja.

    Chips de la barra superior: "Todas" (con dos o más redes) y cada red con sesiones que el usuario
    puede leer, activas o en pausa (más la actual), que su rol abre. Pestañas: los estados de la red actual que su rol abre.
    Cambiar de red conserva el estado si la otra red lo tiene. Los totales de las pestañas vienen de
    la vista; el contador de cada chip son las conversaciones sin leer de esa red con el alcance de
    `filtro_conversaciones_visibles`.
    """
    usuario = request.user
    totales = totales or {}
    rutas = rutas_del_usuario(usuario)
    red_actual = red_de_canal(canal_fijo)
    disponibles = redes_conversacion(usuario)
    redes = []
    for red in REDES:
        if red not in disponibles and red != red_actual:
            continue
        estados = [e for e in estados_de_red(red) if ruta_permiso_conversaciones(rutas, red, e)]
        if not estados and red != red_actual:
            continue
        destino = estado_actual if estado_actual in estados else (estados[0] if estados else estado_actual)
        redes.append(_item_red(red, url_conversaciones(red, destino), red == red_actual, 0, 'sin leer'))
    if len(redes) > 1 and len(redes_permitidas(rutas, disponibles, 'abiertas')) > 1:
        estado_todas = estado_actual if estado_actual in ESTADOS_TODAS else 'abiertas'
        redes.insert(0, _item_red(TODAS, url_conversaciones(TODAS, estado_todas), False, 0, 'sin leer'))
    if disponibles:
        _contar(redes, no_leidas_por_red(usuario))
    estados = []
    for estado in estados_de_red(red_actual):
        if estado != estado_actual and not ruta_permiso_conversaciones(rutas, red_actual, estado):
            continue
        info = ESTADOS_CONVERSACION[estado]
        estados.append({
            'clave': estado, 'nombre': info['nombre'], 'icono': info['icono'], 'ayuda': info['ayuda'],
            'url': url_conversaciones(red_actual, estado), 'activo': estado == estado_actual,
            'total': totales.get(info['clave_total']) if info['clave_total'] else None, 'id_total': info['id_total'],
        })
    return {
        'tipo': 'conversaciones', 'area': AREA, 'areas': areas_seguimiento(rutas, 'conversaciones'),
        'redes': redes, 'estados': estados, 'red_actual': red_actual, 'nombre_red_actual': NOMBRE_RED[red_actual], 'sin_redes': not disponibles,
        'puede_conectar': puede_abrir(rutas, '/whatsapp/sesiones/'),
        'url_conversaciones': PREFIJO_CONVERSACIONES if abre_conversaciones(rutas) else '',
    }


def barra_comentarios(request, canal_fijo):
    """Contexto de la barra en las pantallas de comentarios de la bandeja.

    Los estados (Nuevos, Respondidos, Ocultos) siguen en las tarjetas y el filtro de la pantalla. YouTube y
    LinkedIn van como chips propios (sus comentarios llegan en vivo y no entran en "Todas").
    """
    usuario = request.user
    rutas = rutas_del_usuario(usuario)
    red_actual = canal_fijo or TODAS
    disponibles = redes_comentario(usuario)
    en_vivo = redes_comentario_en_vivo(usuario)
    redes = []
    if len(disponibles) > 1 and ruta_permiso_comentarios(rutas, TODAS, disponibles):
        redes.append(_item_red(TODAS, url_comentarios(TODAS), red_actual == TODAS, 0, 'nuevos'))
    for red in REDES_COMENTARIO:
        if red == red_actual or (red in disponibles and ruta_permiso_comentarios(rutas, red, disponibles)):
            redes.append(_item_red(red, url_comentarios(red), red == red_actual, 0, 'nuevos'))
    if red_actual == TODAS and not any(r['clave'] == TODAS for r in redes):
        redes.insert(0, _item_red(TODAS, url_comentarios(TODAS), True, 0, 'nuevos'))
    if len(redes) > 1:
        _contar(redes, nuevos_por_red(usuario), incluir_activa=False)
    for red in REDES_COMENTARIO_EN_VIVO:
        if red == red_actual or (red in en_vivo and puede_abrir(rutas, url_comentarios_red(red))):
            redes.append(_item_red(red, url_comentarios(red), red == red_actual, 0, 'nuevos'))
    if red_actual in REDES_COMENTARIO_EN_VIVO and len(redes) == 1:
        redes = []
    return {
        'tipo': 'comentarios', 'area': AREA, 'areas': areas_seguimiento(rutas, 'comentarios'),
        'redes': redes if len(redes) > 1 else [], 'red_actual': red_actual,
        'nombre_red_actual': NOMBRE_RED[red_actual],
        'sin_redes': not disponibles and red_actual not in REDES_COMENTARIO_EN_VIVO,
        'url_conversaciones': PREFIJO_CONVERSACIONES if abre_conversaciones(rutas) else '',
    }


def barra_todas(request, estado_actual, redes, cuenta=None):
    """Barra de la bandeja "Todas": la fila de redes con "Todas" activa y las pestañas Abiertas, Caducadas y
    Cerradas (las que el rol abre en al menos una red; Caducadas solo existe en WhatsApp). Conserva el filtro
    de cuenta al cambiar de estado.
    """
    usuario = request.user
    rutas = rutas_del_usuario(usuario)
    disponibles = redes_conversacion(usuario)
    items = [_item_red(TODAS, url_conversaciones(TODAS, estado_actual), True, 0, 'sin leer')]
    for red in disponibles:
        estados = [e for e in estados_de_red(red) if ruta_permiso_conversaciones(rutas, red, e)]
        if estados:
            destino = estado_actual if estado_actual in estados else estados[0]
            items.append(_item_red(red, url_conversaciones(red, destino), False, 0, 'sin leer'))
    _contar(items, no_leidas_por_red(usuario))
    sufijo = f'?cuenta={cuenta}' if cuenta is not None else ''
    estados = []
    for estado in ESTADOS_TODAS:
        if estado != estado_actual and not redes_permitidas(rutas, disponibles, estado):
            continue
        info = ESTADOS_CONVERSACION[estado]
        estados.append({
            'clave': estado, 'nombre': info['nombre'], 'icono': info['icono'], 'ayuda': info['ayuda'],
            'url': url_conversaciones(TODAS, estado) + sufijo, 'activo': estado == estado_actual,
            'total': None, 'id_total': '',
        })
    return {
        'tipo': 'conversaciones', 'area': AREA, 'areas': areas_seguimiento(rutas, 'conversaciones'),
        'redes': items, 'estados': estados, 'red_actual': TODAS,
        'nombre_red_actual': NOMBRE_RED[TODAS], 'sin_redes': not disponibles,
        'puede_conectar': puede_abrir(rutas, '/whatsapp/sesiones/'),
        'url_conversaciones': PREFIJO_CONVERSACIONES,
    }
