import asyncio
import logging

from core.correos_background import enviar_correo_html
from core.email_config import send_html_mail, conectar_cuenta
from core.funciones import addData, salva_auditoria, log
from fastchatdj import settings
from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.utils.timezone import activate
from autenticacion.models import Usuario
from core.funciones import get_client_ip
from public.registro_seguro import LARGO_MINIMO_CLAVE, SESION_CAMBIO_SIN_ACTUAL, SESION_CLAVE_DOCUMENTO, error_de_clave, \
    supera_intentos_clave_actual

activate(settings.TIME_ZONE)
from django.template.loader import render_to_string
from random import choice
from django.core import mail
from django.contrib.auth import authenticate
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.utils.html import strip_tags
from seguridad.models import *
import time
from django.utils.timezone import activate

logger = logging.getLogger(__name__)


def _sin_clave_actual(request, usuario):
    """Solo el cambio obligatorio recién autenticado (quien acaba de escribir su clave en el login) se salta la
    clave actual."""
    return bool(getattr(usuario, 'cambio_clave', False) and request.session.get(SESION_CAMBIO_SIN_ACTUAL))


@login_required()
def changepass(request):
    confi = Configuracion.objects.first()
    data = {'titulo': 'Cambiar Contraseña', 'url_auth':True}
    addData(request, data)
    resp = {'resp': False}
    if request.method == 'POST':
        if 'passNew' in request.POST:
            try:
                user_ = Usuario.objects.get(id=request.user.id)
                pass_ = request.POST['passNew']
                if not _sin_clave_actual(request, user_):
                    if supera_intentos_clave_actual(get_client_ip(request), user_.pk):
                        return JsonResponse({'resp': False, 'campo': 'passActual',
                                             'error': 'Demasiados intentos con la contraseña actual. Espera 15 minutos o usa «¿Olvidaste tu contraseña?».'})
                    if not user_.check_password(request.POST.get('passActual') or ''):
                        return JsonResponse({'resp': False, 'error': 'Tu contraseña actual no es correcta.', 'campo': 'passActual'})
                if 'passNew2' in request.POST and pass_ != request.POST['passNew2']:
                    return JsonResponse({'resp': False, 'error': 'Las contraseñas no coinciden.', 'campo': 'passNew2'})
                error = error_de_clave(pass_, user_)
                if error:
                    return JsonResponse({'resp': False, 'error': error, 'campo': 'passNew'})
                with transaction.atomic():
                    user_.set_password(pass_)
                    user_.cambio_clave = False
                    user_.save()
                    login(request, user_)
                    request.session.pop(SESION_CLAVE_DOCUMENTO, None)
                    request.session.pop(SESION_CAMBIO_SIN_ACTUAL, None)
                    log(f"Cambio contraseña manual {user_.get_full_name()}", request, "change")
                    resp['resp'] = True
                    resp['url'] = '/'
                    messages.success(request, f"Su contraseña actualizada con éxito")
            except Exception as ex:
                logger.error('Fallo al cambiar la contraseña del usuario %s (%s)', request.user.id, type(ex).__name__)
                resp['error'] = 'No se pudo guardar la contraseña.'
            return JsonResponse(resp)
        else:
            data['error'] = 'Credenciales Incorrectas'
            return JsonResponse(data)

    elif request.method == 'GET':
        data['clave_es_documento'] = bool(request.session.get(SESION_CLAVE_DOCUMENTO))
        data['pide_clave_actual'] = not _sin_clave_actual(request, request.user)
        data['largo_minimo_clave'] = LARGO_MINIMO_CLAVE
        return render(request, 'public/seguridad/cambiarclave.html', data)
