"""`/instagram/oauth/callback/`: URL de retorno fija registrada en Meta para Instagram Login.

Valida el `state` y el `code`, canjea, guarda la cuenta y la suscribe (`instagram/login_instagram.py`); termina en
`/instagram/oauth/resultado/`. Cancelar o cualquier error vuelve a Redes conectadas › Instagram con el aviso, sin
guardar nada. Detrás de `bandeja.con_guardia` con el permiso de `/whatsapp/sesiones/instagram/`; en la ventana emergente
la cierra (`whatsapp/ventana_conectar.py`).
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

from . import login_instagram as li

logger = logging.getLogger(__name__)


@con_idioma
@login_required
@never_cache
def oauthInstagramCallbackView(request):

    @sensitive_variables('code')
    def vuelta(request):
        error = str(request.GET.get('error') or request.GET.get('error_reason') or '')
        if error:
            request.session.pop(f'oauth_red_{li.RED}', None)
            messages.error(request, li.CANCELADO_TEXTO if error in li.CANCELADO else li.NO_AUTORIZADO)
            return HttpResponseRedirect(li.URL_TABLERO)
        code = li.limpiar_code(request.GET.get('code'))
        try:
            co.validar_vuelta(request, li.RED, str(request.GET.get('state') or ''))
            if not code or len(code) > 2048:
                raise co.ErrorRed(co.VUELTA_INVALIDA, motivo='code')
            if not co.marcar_code(li.RED, code):
                raise co.ErrorRed(co.CODE_USADO, motivo='code_usado')
            fila = li.conectar(request, code)
        except co.ErrorRed as fallo:
            logger.info('Conectar con Instagram rechazado (%s)', fallo.motivo or 'error')
            messages.error(request, fallo.mensaje)
            return HttpResponseRedirect(li.URL_TABLERO)
        request.session[li.CLAVE_RESULTADO] = {'filas': [fila]}
        return HttpResponseRedirect(li.URL_RESULTADO)

    return ventana_conectar.entregar(request, bandeja.con_guardia(request, li.RUTA_PERMISO, vuelta))
