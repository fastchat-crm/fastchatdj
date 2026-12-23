"""`/instagram/unificado/oauth/resultado/`: lo que se conectó con el inicio de sesión unificado, una sola vez. Cada cuenta
que quedó sin los avisos de Meta (no lista) lleva «Reintentar». Sin resultado pendiente vuelve a Redes conectadas."""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from core.funciones import addData
from seguridad.idioma import con_idioma
from whatsapp import bandeja

from . import funciones_unificado as fu


@con_idioma
@login_required
@never_cache
def oauthUnificadoResultadoView(request):
    filas = fu.filas_guardadas(request.session.pop(fu.CLAVE_RESULTADO, None))
    if filas is None:
        return HttpResponseRedirect(fu.URL_TABLERO)

    def pantalla(request):
        data = {'titulo': 'Conectar con Instagram', 'descripcion': 'Conexión con Instagram', 'ruta': request.path}
        addData(request, data)
        data.update({'modo': 'resultado', 'volver': fu.URL_TABLERO, 'reintentar': fu.URL_INICIO, 'filas': filas,
                     'listas': sum(1 for f in filas if not f['rechazada'] and not f['aviso']),
                     'pendientes': sum(1 for f in filas if f['aviso'])})
        return render(request, 'instagram/unificado.html', data)

    return bandeja.con_guardia(request, fu.RUTA_PERMISO, pantalla)
