"""`/instagram/oauth/resultado/`: lo que se conectó con Instagram Login, una sola vez (la pantalla de resultado de
«Conectar con Facebook», `facebook/login_meta.html`). Sin resultado pendiente vuelve a Redes conectadas."""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from core.funciones import addData
from seguridad.idioma import con_idioma
from whatsapp import bandeja

from . import login_instagram as li


@con_idioma
@login_required
@never_cache
def oauthInstagramResultadoView(request):
    resultado = request.session.pop(li.CLAVE_RESULTADO, None)
    if not isinstance(resultado, dict):
        return HttpResponseRedirect(li.URL_TABLERO)
    filas = [f for f in resultado.get('filas') or [] if isinstance(f, dict)]

    def pantalla(request):
        data = {'titulo': 'Conectar con Instagram', 'descripcion': 'Conexión con Instagram', 'ruta': request.path}
        addData(request, data)
        data.update({'modo': 'resultado', 'desde': 'instagram', 'para': 'paginas', 'volver': li.URL_TABLERO,
                     'filas': filas, 'conectadas': sum(1 for f in filas if f.get('estado') != 'rechazada')})
        return render(request, 'facebook/login_meta.html', data)

    return bandeja.con_guardia(request, li.RUTA_PERMISO, pantalla)
