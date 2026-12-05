import hashlib
import logging
import time

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.utils.timezone import activate
from django.views.decorators.http import require_http_methods

from autenticacion.models import Usuario
from core.email_config import send_html_mail
from core.funciones import addData, get_client_ip
from fastchatdj import settings
from seguridad.models import Configuracion
from whatsapp import estado_compartido

activate(settings.TIME_ZONE)

logger = logging.getLogger(__name__)

# Una sola respuesta para correo registrado o no, cuenta inactiva, error o límite
# superado: la ruta no sirve para averiguar qué correos están registrados.
AVISO_GENERICO = 'Si el correo está registrado, te enviamos tu usuario.'
# Contadores en Redis (estado_compartido) para que valgan entre procesos: la caché de
# Django es por proceso. 5 intentos cada 15 min por IP y por correo (mismo límite que
# autenticacion/recuperar_clave.py) y como máximo un correo por cuenta en esa ventana.
MAX_INTENTOS = 5
VENTANA_SEG = 15 * 60


def _supera_limite(request, email):
    """Cuenta primero la IP y, si ya pasó el límite, no toca el contador del correo: una IP
    bloqueada no agota los intentos de cuentas ajenas. El correo va como hash, no en claro."""
    if estado_compartido.incr(f'recordar_usuario_ip_{get_client_ip(request)}', VENTANA_SEG) > MAX_INTENTOS:
        return True
    huella = hashlib.sha256(email.lower().encode('utf-8')).hexdigest()
    return estado_compartido.incr(f'recordar_usuario_email_{huella}', VENTANA_SEG) > MAX_INTENTOS


@require_http_methods(['GET', 'POST'])
def recordarusername(request):
    data = {'titulo': 'Recuperar Nombre de Usuario', 'url_auth': True}
    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip()
        try:
            if email and not _supera_limite(request, email):
                us = Usuario.objects.filter(email=email, is_active=True).first()
                if us and estado_compartido.add(f'recordar_usuario_enviado_{us.pk}', 1, VENTANA_SEG):
                    confi = Configuracion.objects.first()
                    datos = {
                        'sucursal': confi.nombre_empresa if confi else '',
                        'usuario': us,
                        'fecha': str(time.strftime("%Y-%m-%d %H:%M")),
                        'correo': str(settings.EMAIL_HOST_USER)
                    }
                    send_html_mail('Recordar nombre de usuario', "email/restaurar.html", datos, [us.email], [], [])
        except Exception:
            logger.exception('Fallo al enviar el recordatorio de nombre de usuario')
        messages.success(request, AVISO_GENERICO)
        return JsonResponse({'resp': True, 'url': '/', 'mensaje': AVISO_GENERICO})

    addData(request, data)
    if request.user.username != "":
        return redirect('/')
    return render(request, 'public/seguridad/recover_username.html', data)
