from django.contrib.auth import logout, login
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.contrib import messages
from django.http import HttpResponseBadRequest, HttpResponseForbidden, HttpResponseNotFound
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST

from core.funciones import log
from seguridad.perfiles import CLAVE_SESION, destino_seguro, perfil_activo, perfiles_de
from autenticacion.models import Usuario


@csrf_protect
@login_required
@require_POST
def cambiarSesionView(request):
    # Suplantación de sesión: SOLO superusuarios. Sin este guard, cualquier
    # visitante podía loguearse como el usuario que quisiera pasando ?pk=.
    if not request.user.is_superuser:
        return HttpResponseForbidden('No autorizado.')
    if 'user_anterior' in request.session:
        messages.error(request, 'Vuelve a tu usuario antes de entrar como otro usuario.')
        return redirect('/panel/')
    user_pk = request.POST.get('pk', '').strip()
    path = request.POST.get('path', '').strip()
    if not (user_pk.isascii() and user_pk.isdigit() and len(user_pk) <= 18) or not path:
        return HttpResponseBadRequest('Solicitud no válida.')
    userNuevaSesion = Usuario.objects.filter(is_active=True, id=int(user_pk)).first()
    if userNuevaSesion is None:
        return HttpResponseNotFound('Usuario no encontrado.')
    path = destino_seguro(request, path)
    pkUserAnterior = request.user.pk
    # El perfil activo (Administrador o Normal) se guarda para devolverlo al regresar: logout() vacía la sesión y la
    # cookie del interruptor no lo sabe si el perfil se activó solo en la sesión (`perfiles.pasar_a_administrativo`).
    perfil_anterior = perfil_activo(request)
    log(f"Superuser {request.user.username} cambió sesión al usuario {userNuevaSesion.username}",
        request, "change", obj=userNuevaSesion.id)
    logout(request)
    login(request, userNuevaSesion)
    request.session['user_anterior'] = pkUserAnterior
    request.session['url'] = path
    request.session['perfil_anterior'] = perfil_anterior
    perfil_nueva_sesion = userNuevaSesion.get_perfil_per()
    if perfil_nueva_sesion:
        request.session['perfilprincipal'] = perfil_nueva_sesion.id
    messages.success(request, "Ahora te encuentras logueado con el usuario {} - {}".format(userNuevaSesion.username,
                                                                                           userNuevaSesion.get_full_name()))
    return redirect('/panel/')


@login_required
def regresarSesionView(request):
    # Solo tiene sentido si esta sesión nació de una suplantación previa.
    if 'user_anterior' not in request.session:
        return HttpResponseForbidden('No autorizado.')
    anterior = str(request.session['user_anterior'])
    userAnteriorSesion = None
    if anterior.isascii() and anterior.isdigit() and len(anterior) <= 18:
        userAnteriorSesion = Usuario.objects.filter(is_active=True, id=int(anterior)).first()
    if userAnteriorSesion is None:
        log(f"Se cerró la sesión de {request.user.username}: el usuario anterior ({anterior[:30]}) no está disponible",
            request, "change", obj=request.user.id)
        for clave in ('user_anterior', 'url', 'perfil_anterior'):
            request.session.pop(clave, None)
        logout(request)
        messages.error(request, 'No se pudo volver a tu usuario porque ya no está disponible. Inicia sesión de nuevo.')
        return redirect('/login/')
    if 'path' in request.GET:
        path = request.GET['path']
    else:
        path = request.session.get('url', '')
    perfil_anterior = request.session.get('perfil_anterior')
    log(f"Superusuario {userAnteriorSesion.username} regresó de la sesión de {request.user.username}",
        request, "change", user=userAnteriorSesion, obj=request.user.id)
    logout(request)
    login(request, userAnteriorSesion)
    if perfil_anterior in perfiles_de(userAnteriorSesion):
        request.session[CLAVE_SESION] = perfil_anterior
    perfil_anterior_sesion = userAnteriorSesion.get_perfil_per()
    if perfil_anterior_sesion:
        request.session['perfilprincipal'] = perfil_anterior_sesion.id
    messages.success(request, "Regresaste a tu sesión {} - {}".format(userAnteriorSesion.username,
                                                                      userAnteriorSesion.get_full_name()))
    return redirect(destino_seguro(request, path))
