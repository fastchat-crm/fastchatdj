"""`/instagram/unificado/oauth/callback/`: URL de retorno del inicio de sesión unificado, registrada en Meta y enviada
siempre como `redirect_uri`.

Cancelar en Meta (`error=access_denied` u otro) consume el `state` y vuelve a Redes conectadas › Instagram sin guardar
nada. Si no, `funciones_unificado.recibir` valida el `state` y el `code`, canjea en el servidor y lee las cuentas: con una
la conecta y va al resultado; con varias va a «Elige qué conectar». Detrás de `bandeja.con_guardia` con el permiso de
`/whatsapp/sesiones/instagram/`; en la ventana emergente la cierra (`whatsapp/ventana_conectar.py`).
"""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables

from seguridad.idioma import con_idioma
from whatsapp import bandeja, ventana_conectar
from whatsapp import cuentas_oauth as co

from . import funciones_unificado as fu

logger = logging.getLogger(__name__)


@con_idioma
@login_required
@never_cache
def oauthUnificadoCallbackView(request):

    @sensitive_variables('code')
    def vuelta(request):
        error = str(request.GET.get('error') or request.GET.get('error_reason') or '')
        if error:
            fu.cancelar_inicio(request)
            messages.error(request, fu.CANCELADO_TEXTO if error in fu.CANCELADO else fu.NO_AUTORIZADO)
            return HttpResponseRedirect(fu.URL_TABLERO)
        code = request.GET.get('code')
        try:
            destino = fu.recibir(request, request.GET.get('state'), code)
        except co.ErrorRed as fallo:
            logger.info('Conectar con Instagram (inicio unificado) rechazado (%s)', fallo.motivo or 'error')
            messages.error(request, fallo.mensaje)
            return HttpResponseRedirect(fu.URL_TABLERO)
        return HttpResponseRedirect(destino)

    return ventana_conectar.entregar(request, bandeja.con_guardia(request, fu.RUTA_PERMISO, vuelta))
