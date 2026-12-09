import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from core.funciones import log
from .perfiles import INICIO, NOMBRES, activar_perfil, destino_seguro, inicio_de, perfiles_de

logger = logging.getLogger(__name__)


@login_required
@require_POST
def cambiarPerfilActivoView(request):
    perfil = (request.POST.get('perfil') or '').strip()
    if perfil not in perfiles_de(request.user):
        logger.warning('Intento de activar un perfil no habilitado: usuario %s, perfil %r', request.user.pk, perfil[:30])
        messages.error(request, 'Tu usuario no tiene ese perfil habilitado.')
        return redirect(INICIO)
    # El interruptor manda la pantalla actual en `next` y se queda en ella: el perfil solo cambia el menú.
    pedido = (request.POST.get('next') or '').strip()
    destino = destino_seguro(request, pedido, por_defecto=inicio_de(perfil))
    respuesta = redirect(destino)
    activar_perfil(request, respuesta, perfil)
    log(f'Cambió al perfil {NOMBRES[perfil].lower()}', request, 'change')
    return respuesta
