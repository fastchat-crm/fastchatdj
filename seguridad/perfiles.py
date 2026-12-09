"""Perfiles del panel: administrativo (quien administra la plataforma) y cliente (todos).

El perfil activo solo decide QUÉ MENÚ se pinta; nunca concede ni quita acceso. El acceso a una pantalla lo dan los
módulos de los roles del usuario (`core/funciones_menu.py`, `secure_module`). El perfil de cada módulo y de cada
sección se guarda en las tablas (`Modulo.perfil`, `ModuloGrupo.perfil`) y se edita en Seguridad: no hay listas de
rutas en el código. Portado de Softar el 2026-12-09.

El perfil activo vive en la sesión y en una cookie firmada que recuerda la última elección entre inicios de sesión.
Todo valor que llega del navegador se valida contra `perfiles_de(usuario)`.
"""
import logging

from django.http import JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme

logger = logging.getLogger(__name__)

CLIENTE = 'cliente'
ADMINISTRATIVO = 'administrativo'
AMBOS = 'ambos'
NOMBRES = {CLIENTE: 'Normal', ADMINISTRATIVO: 'Administrador'}

GRUPO_ADMINISTRACION = 'Administrador'
SECCION_ADMINISTRATIVA = 'Plataforma'
PANTALLAS_SOLO_ADMINISTRATIVAS = ()

INICIO = '/panel/'
INICIO_ADMINISTRATIVO = INICIO
RESUMEN_PLATAFORMA = '/seguridad/resumen-plataforma/'
INICIOS = {CLIENTE: INICIO, ADMINISTRATIVO: INICIO_ADMINISTRATIVO}
RUTAS_INICIO = ('/', INICIO)
RUTAS_LIBRES = RUTAS_INICIO + ('/perfilpanel/',)

CLAVE_SESION = 'perfil_activo'
COOKIE = 'fc_perfil'
COOKIE_SALT = 'seguridad.perfiles'
COOKIE_MAX_AGE = 180 * 24 * 3600
CLAVE_CACHE_RUTAS = 'perfiles_rutas_administrativas'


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
    return INICIOS.get(perfil, INICIO)


def _perfil_de_cookie(request, usuario):
    valor = request.get_signed_cookie(COOKIE, default=None, salt=COOKIE_SALT, max_age=COOKIE_MAX_AGE)
    usuario_id, _, perfil = (valor or '').partition(':')
    return perfil if usuario_id == str(usuario.pk) else None


def perfil_activo(request):
    """Perfil activo validado: sesión, si no la última elección (cookie), si no cliente. Solo cambia con el interruptor."""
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


def rutas_administrativas():
    """URLs de los módulos guardados con perfil Administrador. Sale de la tabla; sirve para rotular, no para bloquear."""
    from seguridad.models import Modulo
    urls = Modulo.objects.filter(status=True, perfil=ADMINISTRATIVO).values_list('url', flat=True)
    return tuple(sorted({(url or '').strip().lower() for url in urls} - {'', '/'}))


def es_ruta_administrativa(ruta, rutas=None):
    ruta = (ruta or '').lower()
    return any(ruta.startswith(prefijo) for prefijo in (rutas_administrativas() if rutas is None else rutas))


def modulos_del_menu(perfil, modulos_id):
    """Compatibilidad con scripts anteriores: ya no recorta nada. El menú lo arma `core.funciones_menu.arbol_menu`."""
    ids = [pk for pk in modulos_id if pk]
    return ids, ids


def destino_seguro(request, destino, perfil=None, por_defecto=INICIO):
    """`destino` si es una ruta local de la plataforma; si no, `por_defecto`."""
    destino = (destino or '').strip()
    local = destino.startswith('/') and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    )
    return destino if local else por_defecto


def respuesta_sin_acceso(request):
    """Cuenta sin staff (p. ej. registro público): página clara con qué hacer y botón para cerrar sesión, nunca un
    bucle de redirecciones. POST y AJAX reciben 403 JSON."""
    if request.method != 'GET' or getattr(request, 'is_ajax', False):
        return JsonResponse({'error': True, 'result': False, 'to': '/logout/',
                             'message': 'Tu usuario todavía no tiene acceso al panel.'}, status=403)
    from django.shortcuts import render
    from core.funciones import addData
    data = {'titulo': 'Usuario sin acceso al panel'}
    addData(request, data)
    return render(request, 'seguridad/sin_acceso.html', data, status=403)


MENSAJE_SIN_SECCION = 'No tienes acceso a esta pantalla. Pide que la agreguen a tu rol.'


def _url_para_volver(request):
    from urllib.parse import urlparse
    referencia = request.META.get('HTTP_REFERER', '')
    if referencia:
        partes = urlparse(referencia)
        if partes.netloc == request.get_host() and partes.path != request.path and partes.path.startswith('/') and not partes.path.startswith('//'):
            return partes.path + (f'?{partes.query}' if partes.query else '')
    return INICIO


def respuesta_sin_seccion(request):
    """La pantalla no está entre los módulos de los roles del usuario: página que lo explica y cómo volver.
    POST y AJAX reciben 403 JSON."""
    if request.method != 'GET' or getattr(request, 'is_ajax', False) or request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({'error': True, 'result': False, 'message': MENSAJE_SIN_SECCION, 'sin_seccion': True}, status=403)
    from django.shortcuts import render
    from core.funciones import addData
    data = {'titulo': 'Sin acceso a esta pantalla', 'url_volver': _url_para_volver(request)}
    addData(request, data)
    return render(request, 'seguridad/sin_seccion.html', data, status=403)
