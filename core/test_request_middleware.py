"""Pruebas de `RequestMiddleware` (core/custom_middleware.py). Sin base de datos.

    correr_pruebas.py core.test_request_middleware
"""
import threading
from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from core.custom_middleware import RequestMiddleware, get_current_request


def _responder(request):
    return HttpResponse('ok')


class RequestMiddlewareTest(SimpleTestCase):
    def setUp(self):
        self.fabrica = RequestFactory()

    def _peticion(self, metodo='get', ruta='/panel/', usuario=None):
        request = getattr(self.fabrica, metodo)(ruta)
        request.user = usuario or AnonymousUser()
        request.session = {}
        return request

    def test_durante_la_peticion_se_ve_la_peticion_actual(self):
        vistas = []

        def vista(request):
            vistas.append(get_current_request())
            return HttpResponse('ok')

        request = self._peticion()
        RequestMiddleware(vista)(request)
        self.assertIs(vistas[0], request)

    def test_al_terminar_el_hilo_queda_limpio(self):
        RequestMiddleware(_responder)(self._peticion())
        self.assertIsNone(get_current_request())

    def test_se_limpia_aunque_la_vista_falle(self):
        def vista_que_falla(request):
            raise ValueError('falla de prueba')

        with self.assertRaises(ValueError):
            RequestMiddleware(vista_que_falla)(self._peticion())
        self.assertIsNone(get_current_request())

    def test_se_limpia_cuando_bloquea_por_cambio_de_clave(self):
        usuario = SimpleNamespace(is_authenticated=True, cambio_clave=True)

        def vista(request):
            raise AssertionError('No debía llegar a la vista con el cambio de clave pendiente')

        respuesta = RequestMiddleware(vista)(self._peticion(metodo='post', usuario=usuario))
        self.assertEqual(respuesta.status_code, 403)
        self.assertIsNone(get_current_request())

    def test_un_hilo_reutilizado_no_arrastra_la_peticion_anterior(self):
        """Como un hilo de gunicorn gthread: atiende una petición y luego corre código suelto."""
        visto = {}

        def hilo():
            RequestMiddleware(_responder)(self._peticion())
            visto['despues'] = get_current_request()

        trabajador = threading.Thread(target=hilo)
        trabajador.start()
        trabajador.join()
        self.assertIn('despues', visto)
        self.assertIsNone(visto['despues'])

    def test_otro_hilo_no_ve_la_peticion_en_curso(self):
        visto = {}

        def vista(request):
            otro = threading.Thread(target=lambda: visto.setdefault('otro', get_current_request()))
            otro.start()
            otro.join()
            return HttpResponse('ok')

        RequestMiddleware(vista)(self._peticion())
        self.assertIsNone(visto['otro'])
