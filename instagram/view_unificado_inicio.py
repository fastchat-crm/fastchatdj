"""`/instagram/unificado/oauth/inicio/`: lleva al diálogo de Meta del inicio de sesión unificado (lógica en
`instagram/funciones_unificado.py`).

Detrás de `bandeja.con_guardia` con el permiso de `/whatsapp/sesiones/instagram/` (la misma regla de `secure_module` que
«Conectar con Facebook»). Con `?ventana=<id>` la conexión va en una ventana emergente (`whatsapp/ventana_conectar.py`).
Los errores vuelven a Redes conectadas › Instagram con el aviso.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.views.decorators.cache import never_cache

from seguridad.conexiones import aviso_red_no_habilitada
from seguridad.idioma import con_idioma
from whatsapp import bandeja, ventana_conectar
from whatsapp import cuentas_oauth as co

from . import funciones_unificado as fu


@con_idioma
@login_required
@never_cache
def oauthUnificadoInicioView(request):
    ventana_conectar.marcar(request)

    def inicio(request):
        aviso = aviso_red_no_habilitada(request.user, 'instagram')
        if not aviso and not fu.disponible_para(request.user):
            aviso = fu.EN_PRUEBA
        if aviso:
            messages.error(request, aviso)
            return HttpResponseRedirect(fu.URL_TABLERO)
        try:
            return HttpResponseRedirect(fu.url_autorizacion(request))
        except co.ErrorRed as error:
            messages.error(request, error.mensaje)
            return HttpResponseRedirect(fu.URL_TABLERO)

    return ventana_conectar.entregar(request, bandeja.con_guardia(request, fu.RUTA_PERMISO, inicio))
