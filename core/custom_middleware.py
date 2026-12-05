from django.utils.functional import SimpleLazyObject
from core.funciones import get_client_ip
import threading
_local = threading.local()


class InitialDataApp(object):
    def __call__(self, request):
        self.process_request(request)
        response = self.get_response(request)
        return response

    def __init__(self, get_response=None):
        if get_response is not None:
            self.get_response = get_response

    # def __call__(self, request):
    #     self.process_request(request)
    #     return self.get_response(request)

    def process_request(self, request):
        from seguridad.models import Configuracion
        request.is_ajax = (request.headers.get('X-Requested-With') or "").lower().replace(" ", "") == 'XMLHttpRequest'.lower()
        request.config = Configuracion.get_instancia()
        request.ipAdd = get_client_ip(request)

# Rutas que un usuario con `cambio_clave=True` puede usar: la pantalla de
# cambio, cerrar sesión y los recursos de la PWA.
RUTAS_LIBRES_CAMBIO_CLAVE = (
    '/changepass/', '/logout/', '/autenticacion/logout/',
    '/static/', '/media/', '/manifest.json', '/serviceworker.js', '/offline/',
)


def _respuesta_cambio_clave_obligatorio(request):
    """Obliga en el servidor el cambio de clave (antes solo lo hacía un
    `window.location` en base.html, que se salta sin JavaScript). La sesión
    de soporte (`user_anterior`, suplantación) queda exenta."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated or not getattr(user, 'cambio_clave', False):
        return None
    if 'user_anterior' in request.session:
        return None
    if request.path.startswith(RUTAS_LIBRES_CAMBIO_CLAVE):
        return None
    es_ajax = (request.headers.get('X-Requested-With') or '').lower() == 'xmlhttprequest'
    if request.method != 'GET' or es_ajax:
        from django.http import JsonResponse
        return JsonResponse(
            {'error': True, 'result': False,
             'message': 'Debes cambiar tu contraseña antes de continuar.', 'to': '/changepass/'},
            status=403,
        )
    from django.shortcuts import redirect
    return redirect('/changepass/')


class RequestMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _local.request = request
        try:
            bloqueo = _respuesta_cambio_clave_obligatorio(request)
            if bloqueo is not None:
                return bloqueo
            return self.get_response(request)
        finally:
            # gunicorn gthread reutiliza sus hilos: sin limpiar, el hilo conservaba
            # esta petición y el código que corre fuera de una petición la veía
            # (ModeloBase.save podía firmar con el usuario anterior).
            _local.request = None

def get_current_request():
    return getattr(_local, 'request', None)