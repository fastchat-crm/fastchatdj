"""Cada inicio de sesión deja el selector del encabezado en «Todas las cuentas» (`session['wa_sesion_id'] = 0`):
login normal, «Entrar como» y volver de «Entrar como». Un `?sesion=` posterior sigue fijando la cuenta.
Base SQLite en memoria (fastchatdj.ajustes_prueba_memoria)."""
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.sessions.backends.db import SessionStore  # noqa: E402
from django.test import Client, RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from core import funciones  # noqa: E402
from core.funciones import WA_SESION_ACTIVA_KEY, leer_sesion_id  # noqa: E402
from public import view_login  # noqa: E402
from seguridad import cambiar_sesion_view as vista  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def crear(nombre, **extra):
    return Usuario.objects.create(username=nombre, first_name=nombre.title(), email=f'{nombre}@ejemplo.com', **extra)


class LoginTodasLasCuentasTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.jefe = crear('jefe', is_superuser=True, is_staff=True)
        cls.otro = crear('otro', is_staff=True)
        cls.jefe.set_password('Clave-Segura-9'), cls.otro.set_password('Clave-Segura-9')
        cls.jefe.save(), cls.otro.save()

    def _peticion(self, metodo, ruta, datos, usuario=None, sesion=None):
        peticion = getattr(RequestFactory(), metodo)(ruta, datos)
        peticion._dont_enforce_csrf_checks = True
        peticion.session = sesion if sesion is not None else SessionStore()
        peticion.user = usuario or SimpleNamespace(is_authenticated=False, username='')
        peticion._messages = mock.MagicMock()
        return peticion

    def _login_normal(self, sesion, **extra):
        datos = {'usuario': 'otro', 'password': 'Clave-Segura-9', **extra}
        peticion = self._peticion('post', '/login/', datos, sesion=sesion)
        with mock.patch.object(view_login, 'log'), mock.patch.object(view_login, 'addData'):
            respuesta = view_login.login_tienda(peticion)
        return respuesta, peticion

    def test_login_normal_con_cuenta_previa_queda_en_todas(self):
        sesion = SessionStore()
        sesion[WA_SESION_ACTIVA_KEY] = 77
        respuesta, peticion = self._login_normal(sesion)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(b'"resp": true', respuesta.content)
        self.assertEqual(peticion.session[WA_SESION_ACTIVA_KEY], 0)

    def test_login_sin_clave_previa_tambien_queda_en_cero(self):
        _, peticion = self._login_normal(SessionStore())
        self.assertEqual(peticion.session[WA_SESION_ACTIVA_KEY], 0)

    def test_login_fallido_no_toca_la_eleccion(self):
        sesion = SessionStore()
        sesion[WA_SESION_ACTIVA_KEY] = 77
        _, peticion = self._login_normal(sesion, password='mala')
        self.assertEqual(peticion.session[WA_SESION_ACTIVA_KEY], 77)

    def test_login_real_con_cliente_mismo_usuario_resetea(self):
        cliente = Client()
        sesion = cliente.session
        sesion[WA_SESION_ACTIVA_KEY] = 77
        sesion.save()
        self.assertTrue(cliente.login(username='otro', password='Clave-Segura-9'))
        self.assertEqual(cliente.session[WA_SESION_ACTIVA_KEY], 0)

    def test_entrar_como_queda_en_todas(self):
        sesion = SessionStore()
        sesion[WA_SESION_ACTIVA_KEY] = 77
        peticion = self._peticion('post', '/seguridad/cambiar-sesion/', {'pk': self.otro.pk, 'path': '/'},
                                  usuario=self.jefe, sesion=sesion)
        with mock.patch.object(vista, 'log'):
            vista.cambiarSesionView(peticion)
        self.assertEqual(peticion.session[WA_SESION_ACTIVA_KEY], 0)

    def test_volver_de_entrar_como_queda_en_todas(self):
        sesion = SessionStore()
        sesion['user_anterior'] = self.jefe.pk
        sesion[WA_SESION_ACTIVA_KEY] = 77
        peticion = self._peticion('get', '/seguridad/regresar-sesion/', {}, usuario=self.otro, sesion=sesion)
        with mock.patch.object(vista, 'log'):
            vista.regresarSesionView(peticion)
        self.assertEqual(peticion.session[WA_SESION_ACTIVA_KEY], 0)

    def test_deep_link_posterior_sigue_fijando_la_cuenta(self):
        _, peticion = self._login_normal(SessionStore())
        enlace = self._peticion('get', '/whatsapp/campanas/', {'sesion': 55}, usuario=self.otro, sesion=peticion.session)
        with mock.patch.object(funciones, '_sesion_visible_para', return_value=True):
            self.assertEqual(leer_sesion_id(enlace), 55)
        self.assertEqual(enlace.session[WA_SESION_ACTIVA_KEY], 55)
        self.assertIsNone(leer_sesion_id(self._peticion('get', '/x/', {}, sesion=SessionStore())))
