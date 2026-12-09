"""Perfiles del panel: administrativo (quien administra la plataforma) y cliente (todos).

Sin esquema nuevo: el perfil activo vive en la sesión y en una cookie firmada que
recuerda la última elección entre inicios de sesión. Todo valor que llega del
navegador (cookie, sesión vieja, POST) se valida contra `perfiles_de(usuario)`, así
que un cliente no puede activar el perfil administrativo aunque los manipule.
Documentación: .ai/docs/perfiles.md.
"""
import logging

from django.core.cache import cache
from django.http import HttpResponseRedirect, JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme

logger = logging.getLogger(__name__)

CLIENTE = 'cliente'
ADMINISTRATIVO = 'administrativo'
NOMBRES = {CLIENTE: 'Normal', ADMINISTRATIVO: 'Administrador'}

# Mismo nombre que crea `seed_modulos` (ADMIN_GROUP_NAME).
GRUPO_ADMINISTRACION = 'Administrador'
# Nombre de la antigua sección única del Administrador. Desde el lote secciones_admin_1 (2026-12-08) las secciones de
# Administrador se marcan con `ModuloGrupo.perfil`; el nombre queda para los scripts que ya corrieron y la migración 0015.
SECCION_ADMINISTRATIVA = 'Plataforma'
# Piso de seguridad (decisión del dueño, 2026-12-08): pantallas que muestran u operan datos de toda la plataforma y que
# nunca son de cliente, estén en la sección que estén. No arma ningún menú: el menú del Administrador sale de las
# secciones con perfil Administrador, que pueden sumar rutas a este piso pero nunca quitarle ninguna.
PANTALLAS_SOLO_ADMINISTRATIVAS = (
    '/seguridad/configuracion/',
    '/seguridad/credencial-meta/',
    '/seguridad/conexiones/',
    '/seguridad/bodega-videos/',
    '/seguridad/resumen-plataforma/',
    # Resultados por red y de pauta de cualquier cliente (lote P1d/P1e, 2026-12-02): el cliente ve los suyos en
    # /publicaciones/resultados/ y /whatsapp/campanas/resultados-pauta/.
    '/seguridad/resultados-redes/',
    '/seguridad/resultados-pauta/',
    '/seguridad/pauta-ia/',
    '/seguridad/costos-clientes/',
    '/crm/centro-ia/',
    # Configurar IA (2026-11-27): el Centro de IA por secciones (`etapas.ENTRADAS_CONFIGURAR_IA`). '/crm/centro-ia/' ya
    # las cubre por prefijo; van aparte para que se lean como pantallas solo del administrador.
    '/crm/centro-ia/claves/',
    '/crm/centro-ia/modelos/',
    '/crm/centro-ia/parametros/',
    '/crm/centro-ia/uso/',
    '/crm/equipos-marca/',
    '/seguridad/terminosycondiciones/',
    '/seguridad/grupo/',
    '/seguridad/modulogrupo/',
    '/seguridad/arbol-de-url/',
    '/seguridad/arbol-de-grupos-url/',
    '/seguridad/modulo/urls/',
    '/seguridad/auditoria/',
    '/seguridad/empresas/',
    '/seguridad/databasebackup/',
    '/seguridad/administracion-mails/',
    '/seguridad/webpush-broadcast/',
    '/seguridad/documentacion/',
    '/autenticacion/usuario/',
    '/autenticacion/personas/',
    '/area-geografica/',
    '/whatsapp/tarifas/',
    '/whatsapp/meta/webhook-hits/',
    '/crm/industria/',
    '/crm/actividad_economica/',
    # Trazas y diagnóstico técnico (pedido del dueño, 2026-11-26): no le sirven al cliente.
    '/whatsapp/trazas/',
    '/cotizador/traza/',
    '/cotizador/api/traza/',
    '/whatsapp/monitoreo/',
    '/instagram/monitoreo/',
    '/facebook/monitoreo/',
    '/tiktok/monitoreo/',
)

INICIO = '/panel/'
# Inicio del perfil Administrador: desde el 2026-12-07 (pedido del dueño: "2 panel, uno para perfil administrador y otro
# para perfil cliente") es su propio panel en `/panel/` (`seguridad/panel_admin.py`), que `view_index.index` pinta según
# el perfil activo. Del 2026-11-27 a esa fecha era el resumen de la plataforma, que sigue en el menú (Resumen).
INICIO_ADMINISTRATIVO = INICIO
RESUMEN_PLATAFORMA = '/seguridad/resumen-plataforma/'
INICIOS = {CLIENTE: INICIO, ADMINISTRATIVO: INICIO_ADMINISTRATIVO}
RUTAS_INICIO = ('/', INICIO)
RUTAS_LIBRES = RUTAS_INICIO + ('/perfilpanel/',)

CLAVE_SESION = 'perfil_activo'
CLAVE_AVISO = 'perfil_aviso'
COOKIE = 'fc_perfil'
COOKIE_SALT = 'seguridad.perfiles'
COOKIE_MAX_AGE = 180 * 24 * 3600
CLAVE_CACHE_RUTAS = 'perfiles_rutas_administrativas'
TTL_CACHE_RUTAS = 60


def es_administrador_plataforma(usuario):
    """Superusuario o miembro del grupo de administración. Se memoriza en el usuario."""
    if not getattr(usuario, 'is_authenticated', False) or not getattr(usuario, 'is_active', False):
        return False
    if getattr(usuario, 'is_superuser', False):
        return True
    memo = getattr(usuario, '_fc_admin_plataforma', None)
    if memo is None:
        memo = usuario.groups.filter(name=GRUPO_ADMINISTRACION).exists()
        usuario._fc_admin_plataforma = memo
    return memo


def perfiles_de(usuario):
    """Perfiles que el usuario puede usar. Quien tiene el administrativo tiene también el cliente."""
    if not getattr(usuario, 'is_authenticated', False):
        return ()
    if es_administrador_plataforma(usuario):
        return CLIENTE, ADMINISTRATIVO
    return (CLIENTE,)


def inicio_de(perfil):
    """Inicio de un perfil: `/panel/` en los dos; la vista pinta el panel del perfil activo."""
    return INICIOS.get(perfil, INICIO)


def _perfil_de_cookie(request, usuario):
    valor = request.get_signed_cookie(COOKIE, default=None, salt=COOKIE_SALT, max_age=COOKIE_MAX_AGE)
    usuario_id, _, perfil = (valor or '').partition(':')
    return perfil if usuario_id == str(usuario.pk) else None


def perfil_activo(request):
    """Perfil activo validado: sesión, si no la última elección (cookie), si no cliente."""
    usuario = getattr(request, 'user', None)
    if not getattr(usuario, 'is_authenticated', False):
        return None
    memo = getattr(request, '_fc_perfil_activo', None)
    if memo:
        return memo
    disponibles = perfiles_de(usuario)
    elegido = request.session.get(CLAVE_SESION)
    if elegido not in disponibles:
        elegido = _perfil_de_cookie(request, usuario)
    if elegido not in disponibles:
        elegido = CLIENTE
    if request.session.get(CLAVE_SESION) != elegido:
        request.session[CLAVE_SESION] = elegido
    request._fc_perfil_activo = elegido
    return elegido


def activar_perfil(request, respuesta, perfil):
    """Activa `perfil` si el usuario lo tiene y lo recuerda en la cookie de `respuesta`."""
    usuario = request.user
    if perfil not in perfiles_de(usuario):
        return False
    if request.session.get(CLAVE_SESION) != perfil:
        request.session[CLAVE_SESION] = perfil
    request._fc_perfil_activo = perfil
    respuesta.set_signed_cookie(
        COOKIE, f'{usuario.pk}:{perfil}', salt=COOKIE_SALT, max_age=COOKIE_MAX_AGE,
        secure=request.is_secure(), httponly=True, samesite='Lax',
    )
    return True


def es_pagina_completa(request):
    """GET de una página entera que el navegador va a mostrar: ni POST, ni AJAX o fetch, ni una precarga, ni un iframe.
    Lo dicen Sec-Fetch-Dest (`document`) y Sec-Fetch-Mode (`navigate`), que mandan los navegadores actuales en HTTPS;
    si faltan (navegador viejo) no se toma como página completa: un fetch sin cabeceras no debe cambiar nada."""
    if request.method != 'GET' or getattr(request, 'is_ajax', False):
        return False
    cabeceras = getattr(request, 'headers', {})
    if (cabeceras.get('X-Requested-With') or '').lower() == 'xmlhttprequest':
        return False
    if 'prefetch' in f"{cabeceras.get('Sec-Purpose') or ''} {cabeceras.get('Purpose') or ''}".lower():
        return False
    return cabeceras.get('Sec-Fetch-Dest') == 'document' and cabeceras.get('Sec-Fetch-Mode') == 'navigate'


def _viene_del_mismo_sitio(request):
    """Navegación desde una página de la plataforma o escrita en la barra (`Sec-Fetch-Site` same-origin o none).
    Un enlace desde otro sitio no cambia el perfil en silencio: ve la pantalla para cambiar de perfil (auditoría B1)."""
    return getattr(request, 'headers', {}).get('Sec-Fetch-Site') in ('same-origin', 'none')


def pasar_a_cliente(request):
    """Deja el perfil Normal solo en la sesión, sin tocar la cookie: el cambio que hace abrir una pantalla de cliente
    dura lo que la sesión; el próximo inicio de sesión vuelve a la última elección del interruptor."""
    request.session[CLAVE_SESION] = CLIENTE
    request._fc_perfil_activo = CLIENTE
    logger.info('Perfil Normal al abrir una pantalla de cliente: usuario %s, ruta %s', request.user.pk, request.path)


def pasar_a_administrativo(request, pantalla):
    """Quien tiene los dos perfiles y abre una pantalla administrativa desde el perfil Normal (pedido del dueño,
    2026-12-05: "eso no me gusta" de la pantalla intermedia): el perfil pasa a Administrador solo en la sesión, como
    `pasar_a_cliente`, la pantalla se abre y un aviso dice qué pasó. Solo en un GET de página completa; lo demás
    sigue con la pantalla para cambiar de perfil o el 403 JSON. No da acceso nuevo: el usuario ya tiene ese perfil."""
    from django.contrib import messages
    request.session[CLAVE_SESION] = ADMINISTRATIVO
    request._fc_perfil_activo = ADMINISTRATIVO
    messages.info(request, f'Cambiaste al perfil Administrador para abrir {pantalla}.')
    logger.info('Perfil Administrador al abrir una pantalla administrativa: usuario %s, ruta %s', request.user.pk,
                request.path)


def rutas_administrativas():
    """Prefijos administrativos: el piso (`PANTALLAS_SOLO_ADMINISTRATIVAS`) más las URLs activas de las secciones activas
    con perfil Administrador (caché 60 s)."""
    rutas = cache.get(CLAVE_CACHE_RUTAS)
    if rutas is None:
        from seguridad.models import Modulo
        de_seccion = Modulo.objects.filter(
            status=True, modulogrupo__status=True, modulogrupo__perfil=ADMINISTRATIVO,
        ).values_list('url', flat=True)
        todas = {(url or '').strip().lower() for url in (*PANTALLAS_SOLO_ADMINISTRATIVAS, *de_seccion)}
        rutas = tuple(sorted(todas - {'', '/'}))
        cache.set(CLAVE_CACHE_RUTAS, rutas, TTL_CACHE_RUTAS)
    return rutas


def es_ruta_administrativa(ruta, rutas=None):
    ruta = (ruta or '').lower()
    return any(ruta.startswith(prefijo) for prefijo in (rutas_administrativas() if rutas is None else rutas))


def modulos_del_menu(perfil, modulos_id):
    """(permitidos, del_menu) con una sola consulta.

    `permitidos`: los ids que el perfil deja abrir (todos en administrativo; en cliente, sin los
    administrativos); es lo que deben usar los permisos. `del_menu`: los que se pintan en el menú, que desde el
    2026-12-09 son exactamente los mismos: el menú depende solo del rol, sin ocultar nada por las redes conectadas
    (reemplaza al «menú por redes» del 2026-11-27; ver .ai/docs/perfiles.md §12).
    """
    if perfil == ADMINISTRATIVO:
        return modulos_id, modulos_id
    ids = [pk for pk in modulos_id if pk]
    if not ids:
        return [], []
    from seguridad.models import Modulo
    rutas = rutas_administrativas()
    permitidos = [
        pk for pk, url in Modulo.objects.filter(id__in=ids, status=True).values_list('id', 'url')
        if not es_ruta_administrativa(url, rutas)
    ]
    return permitidos, permitidos


def modulos_visibles(perfil, modulos_id):
    """Ids de módulo que muestra el menú (ver `modulos_del_menu`)."""
    return modulos_del_menu(perfil, modulos_id)[1]


def nombre_de_pantalla(ruta):
    """Nombre del módulo más específico que cubre la ruta, para los avisos."""
    from seguridad.models import Modulo
    ruta = (ruta or '').lower()
    candidatos = [
        (len(url), nombre) for url, nombre in Modulo.objects.filter(status=True).values_list('url', 'nombre')
        if url and url != '/' and ruta.startswith(url.lower())
    ]
    return max(candidatos)[1] if candidatos else 'Esta pantalla'


def destino_seguro(request, destino, perfil=None, por_defecto=INICIO):
    """`destino` si es una ruta local; en perfil cliente, además, que no sea administrativa, y en el administrativo
    que lo sea (una pantalla de cliente lo devolvería al perfil Normal, ver `respuesta_por_perfil`)."""
    destino = (destino or '').strip()
    local = destino.startswith('/') and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    )
    if not local:
        return por_defecto
    if perfil in (CLIENTE, ADMINISTRATIVO):
        administrativa = es_ruta_administrativa(destino.split('?', 1)[0].split('#', 1)[0])
        if administrativa != (perfil == ADMINISTRATIVO):
            return por_defecto
    return destino


def respuesta_por_perfil(request):
    """None si la ruta se puede abrir en el perfil activo; si no, la respuesta que corresponde.

    Perfil cliente en una pantalla administrativa: quien tiene los dos perfiles ve una pantalla para cambiar de
    perfil (o pasa a Administrador si es un GET de página completa desde la misma plataforma); quien solo tiene el
    cliente vuelve a su inicio con el aviso. POST y AJAX: se atienden sin cambiar de perfil si el usuario tiene el
    perfil administrativo; si no, 403 JSON.
    Perfil administrativo (2026-11-27, `_en_perfil_administrativo`): `/` y `/panel/` pintan su panel (desde el
    2026-12-07) y una pantalla de cliente se abre y pasa el perfil a Normal, solo en un GET de página completa.
    """
    usuario = getattr(request, 'user', None)
    if not getattr(usuario, 'is_authenticated', False):
        return None
    if perfil_activo(request) == ADMINISTRATIVO:
        return _en_perfil_administrativo(request)
    if request.path in RUTAS_LIBRES or not es_ruta_administrativa(request.path):
        return None
    tiene_administrativo = ADMINISTRATIVO in perfiles_de(usuario)
    if request.method != 'GET' or getattr(request, 'is_ajax', False):
        if tiene_administrativo:
            # El perfil es una vista y el permiso es `perfiles_de` (auditoría 2026-12-05, M1): otra pestaña que abrió
            # una pantalla de cliente devolvió la sesión a Normal y la pestaña administrativa no debe recibir 403.
            # Se atiende sin cambiar el perfil de la sesión.
            logger.info('Acción administrativa desde el perfil Normal: usuario %s, ruta %s', usuario.pk, request.path)
            return None
        mensaje = 'Esta acción es exclusiva de la administración de la plataforma.'
        return JsonResponse({'error': True, 'result': False, 'message': mensaje, 'to': INICIO}, status=403)
    pantalla = nombre_de_pantalla(request.path)
    if tiene_administrativo and es_pagina_completa(request) and _viene_del_mismo_sitio(request):
        pasar_a_administrativo(request, pantalla)
        return None
    if tiene_administrativo:
        return _pantalla_cambio_de_perfil(request, pantalla)
    logger.info('Ruta administrativa bloqueada en perfil cliente: usuario %s, ruta %s', usuario.pk, request.path)
    request.session[CLAVE_AVISO] = pantalla
    return HttpResponseRedirect(INICIO)


def _en_perfil_administrativo(request):
    """El menú del Administrador solo trae administración. Si abre una pantalla de cliente (un marcador, una
    notificación, un enlace) la pantalla se abre y el perfil pasa a Normal, para que menú, miga e inicio coincidan con
    lo que ve. Solo en un GET de página completa (`es_pagina_completa`): POST, AJAX, fetch y precargas se atienden sin
    cambiar de perfil, así una acción en segundo plano nunca lo cambia. No da acceso nuevo: una pantalla de cliente se
    abre igual en los dos perfiles."""
    if not es_pagina_completa(request):
        return None
    if request.path not in RUTAS_LIBRES and not es_ruta_administrativa(request.path):
        pasar_a_cliente(request)
    return None


def respuesta_sin_acceso(request):
    """Cuenta sin staff (p. ej. registro público): página clara con qué hacer y botón para
    cerrar sesión, nunca el panel ni un bucle de redirecciones. POST y AJAX reciben 403 JSON."""
    if request.method != 'GET' or getattr(request, 'is_ajax', False):
        return JsonResponse({'error': True, 'result': False, 'to': '/logout/',
                             'message': 'Tu usuario todavía no tiene acceso al panel.'}, status=403)
    return _pantalla_sin_acceso(request)


MENSAJE_SIN_SECCION = 'Esta sección no está en tu perfil. Pide acceso a la persona que administra tu empresa.'


def _url_para_volver(request):
    from urllib.parse import urlparse
    referencia = request.META.get('HTTP_REFERER', '')
    if referencia:
        partes = urlparse(referencia)
        if partes.netloc == request.get_host() and partes.path != request.path and partes.path.startswith('/') and not partes.path.startswith('//'):
            return partes.path + (f'?{partes.query}' if partes.query else '')
    return INICIO


def respuesta_sin_seccion(request):
    """Cuenta con acceso al panel que abre una pantalla fuera de sus módulos: página fija que explica qué pasó,
    a quién pedir acceso y cómo volver. No nombra módulos ni datos de otras cuentas. POST y AJAX reciben 403 JSON."""
    if request.method != 'GET' or getattr(request, 'is_ajax', False) or request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({'error': True, 'result': False, 'message': MENSAJE_SIN_SECCION, 'sin_seccion': True}, status=403)
    from django.shortcuts import render
    from core.funciones import addData
    data = {'titulo': 'Sección fuera de tu perfil', 'url_volver': _url_para_volver(request)}
    addData(request, data)
    return render(request, 'seguridad/sin_seccion.html', data, status=403)


def _pantalla_sin_acceso(request):
    from django.shortcuts import render
    from core.funciones import addData
    data = {'titulo': 'Usuario sin acceso al panel'}
    addData(request, data)
    return render(request, 'seguridad/sin_acceso.html', data, status=403)


def _pantalla_cambio_de_perfil(request, pantalla):
    from django.shortcuts import render
    from core.funciones import addData
    data = {'titulo': 'Cambia de perfil', 'pantalla': pantalla, 'destino': request.get_full_path()}
    addData(request, data)
    return render(request, 'seguridad/perfil_requerido.html', data, status=403)
