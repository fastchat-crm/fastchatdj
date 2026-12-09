import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from core.funciones import log
from .perfiles import (ADMINISTRATIVO, INICIO, INICIOS, NOMBRES, RUTAS_LIBRES, activar_perfil, destino_seguro,
                       inicio_de, perfiles_de)

logger = logging.getLogger(__name__)


@login_required
@require_POST
def cambiarPerfilActivoView(request):
    perfil = (request.POST.get('perfil') or '').strip()
    if perfil not in perfiles_de(request.user):
        logger.warning('Intento de activar un perfil no habilitado: usuario %s, perfil %r', request.user.pk, perfil[:30])
        messages.error(request, 'Tu usuario no tiene ese perfil habilitado.')
        return redirect(INICIO)
    # El interruptor manda la pantalla actual en `next`: si se puede abrir en el perfil elegido se queda en ella; si
    # no, va al inicio del perfil con un aviso. Un inicio no avisa: es el inicio del otro perfil.
    pedido = (request.POST.get('next') or '').strip()
    destino = destino_seguro(request, pedido, perfil, inicio_de(perfil))
    ruta_pedida = pedido.split('?', 1)[0].split('#', 1)[0]
    if pedido and destino != pedido and pedido.startswith('/') and ruta_pedida not in (*RUTAS_LIBRES, *INICIOS.values()):
        messages.info(request, 'Esa pantalla es del perfil Normal; te llevamos a tu inicio.' if perfil == ADMINISTRATIVO
                      else 'Esa pantalla es solo del perfil Administrador; te llevamos a tu inicio.')
    respuesta = redirect(destino)
    activar_perfil(request, respuesta, perfil)
    log(f'Cambió al perfil {NOMBRES[perfil].lower()}', request, 'change')
    return respuesta
