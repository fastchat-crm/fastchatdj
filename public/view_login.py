import base64
from django.contrib import messages
from django.contrib.auth.models import User
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from core.funciones import addData, ip_client_address, get_decrypt, datetime, get_client_ip, log
from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.utils.timezone import activate
from fastchatdj import settings
from fastchatdj.settings import EMAIL_HOST_USER, URL_GENERAL
from seguridad.models import Empresa
from seguridad.idioma import con_idioma
from seguridad.perfiles import destino_seguro

activate(settings.TIME_ZONE)

# Mismo mensaje para usuario inexistente, clave errónea, cuenta inactiva (ModelBackend
# la rechaza) y error interno.
ERROR_CREDENCIALES = 'Usuario o clave incorrectos'


@con_idioma
def login_tienda(request):
    data = {'titulo': 'Iniciar Sesión', 'url_auth':True}
    addData(request, data)
    if request.method == 'GET':
        des, data['next'] = get_decrypt(request.GET.get('next'))
        if not des:
            data['next'] = request.GET.get('next')
        if request.user.username != "":
            return redirect('/')
        # return render(request, 'public/seguridad/login.html', data)
        return render(request, 'public/seguridad/sigin.html', data)
    datos = {'resp': False}
    try:
        addData(request, data)
        if request.method == 'POST':
            usuario_, password = request.POST['usuario'], request.POST['password']
            # Sin consultar antes si el usuario existe: `authenticate` calcula el hash
            # también para usuarios inexistentes, así ni el mensaje ni el tiempo de
            # respuesta delatan qué cuentas existen (docs/SEGURIDAD.md, 2.16).
            user = authenticate(username=usuario_, password=password)
            if user is not None:
                if user.is_active:
                    login(request, user)
                    empresa_selected = Empresa.objects.filter(status=True).order_by('-id').first()
                    request.session['empresa_selected'] = empresa_selected.id if empresa_selected else None
                    datos['resp'] = True
                    ipreal = get_client_ip(request)
                    ip = ipreal if ipreal != '127.0.0.1' else '127.0.0.1'
                    log(f"Ha iniciado sesion desde la ip: {ip}", request, "add", obj='login')
                    destino = destino_seguro(request, request.POST.get('next'), por_defecto=None)
                    if destino:
                        datos['redirect'] = destino
                else:
                    datos['error'] = 'Este usuario a sido desvinculado del sistema'
            else:
                datos['error'] = ERROR_CREDENCIALES
            return JsonResponse(datos)
    except Exception as ex:
        datos['error'] = ERROR_CREDENCIALES
        messages.error(request, ex)
        return JsonResponse(datos)


def logout_tienda(request):
    logout(request)
    return redirect('/')
