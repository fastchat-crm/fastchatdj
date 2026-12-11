"""Interruptor de perfil en todas las pantallas: manda la pantalla actual en `next` y se queda en ella, porque desde el
2026-12-09 el perfil solo cambia el menú (el acceso lo dan los módulos de los roles). CSRF y `destino_seguro` siguen
igual. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_interruptor_perfil
"""
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.messages import get_messages  # noqa: E402
from django.test import Client, TestCase  # noqa: E402

from seguridad import perfiles  # noqa: E402
from seguridad.perfiles import ADMINISTRATIVO, CLIENTE  # noqa: E402

_entorno = {}
CAMBIO = '/seguridad/perfil-activo/'


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


@mock.patch('seguridad.view_perfil_activo.log')
class InterruptorTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from autenticacion.models import Usuario
        cls.jefe = Usuario.objects.create(username='jefe_int', is_superuser=True, is_staff=True)

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def cambiar(self, perfil_actual, perfil, siguiente, **kwargs):
        cliente = Client(**kwargs)
        cliente.force_login(self.jefe)
        sesion = cliente.session
        sesion[perfiles.CLAVE_SESION] = perfil_actual
        sesion.save()
        respuesta = cliente.post(CAMBIO, {'perfil': perfil, 'next': siguiente})
        avisos = [str(m) for m in get_messages(respuesta.wsgi_request)]
        return cliente, respuesta, avisos

    def test_se_queda_en_la_pantalla_si_vale_en_el_perfil(self, log):
        for actual, perfil, siguiente in ((ADMINISTRATIVO, CLIENTE, '/crm/endpoints_api/?criterio=erp'),
                                          (CLIENTE, ADMINISTRATIVO, '/crm/centro-ia/uso/'),
                                          (CLIENTE, CLIENTE, '/whatsapp/campanas/')):
            cliente, respuesta, avisos = self.cambiar(actual, perfil, siguiente)
            self.assertEqual((respuesta.status_code, respuesta['Location']), (302, siguiente), siguiente)
            self.assertEqual(avisos, [], siguiente)
            self.assertEqual(cliente.session[perfiles.CLAVE_SESION], perfil)

    def test_pantalla_marcada_del_otro_perfil_tambien_se_queda(self, log):
        _cliente, respuesta, avisos = self.cambiar(ADMINISTRATIVO, CLIENTE, '/crm/centro-ia/uso/')
        self.assertEqual((respuesta['Location'], avisos), ('/crm/centro-ia/uso/', []))
        cliente, respuesta, avisos = self.cambiar(CLIENTE, ADMINISTRATIVO, '/crm/endpoints_api/')
        self.assertEqual((respuesta['Location'], avisos), ('/crm/endpoints_api/', []))
        self.assertEqual(cliente.session[perfiles.CLAVE_SESION], ADMINISTRATIVO)

    def test_desde_un_inicio_no_avisa(self, log):
        for actual, perfil, siguiente, esperado in (
                (CLIENTE, ADMINISTRATIVO, '/panel/', perfiles.INICIO_ADMINISTRATIVO),
                (ADMINISTRATIVO, CLIENTE, perfiles.INICIO_ADMINISTRATIVO, perfiles.INICIO),
                (CLIENTE, ADMINISTRATIVO, '', perfiles.INICIO_ADMINISTRATIVO)):
            _cliente, respuesta, avisos = self.cambiar(actual, perfil, siguiente)
            self.assertEqual((respuesta['Location'], avisos), (esperado, []), siguiente)

    def test_destino_externo_no_se_sigue(self, log):
        _cliente, respuesta, _avisos = self.cambiar(CLIENTE, ADMINISTRATIVO, 'https://otro.com/seguridad/grupo/')
        self.assertEqual(respuesta['Location'], perfiles.INICIO_ADMINISTRATIVO)

    def test_el_perfil_elegido_queda_activo_en_la_pantalla(self, log):
        for actual, perfil, siguiente in ((CLIENTE, ADMINISTRATIVO, '/crm/endpoints_api/'),
                                          (ADMINISTRATIVO, CLIENTE, '/crm/centro-ia/uso/')):
            cliente, respuesta, _avisos = self.cambiar(actual, perfil, siguiente)
            self.assertEqual(perfiles.perfil_activo(_peticion(cliente, respuesta['Location'])), perfil)

    def test_csrf_se_exige(self, log):
        _cliente, respuesta, _avisos = self.cambiar(CLIENTE, ADMINISTRATIVO, '/crm/centro-ia/uso/',
                                                    enforce_csrf_checks=True)
        self.assertEqual(respuesta.status_code, 403)
        log.assert_not_called()


def _peticion(cliente, ruta):
    """La petición GET que haría el navegador tras el redirect, con la sesión del cliente."""
    from django.contrib.sessions.backends.db import SessionStore
    from django.test import RequestFactory
    peticion = RequestFactory().get(ruta)
    peticion.user = InterruptorTest.jefe
    peticion.session = SessionStore(cliente.session.session_key)
    return peticion


@mock.patch('seguridad.view_perfil_activo.log')
class TodasLasPantallasDelMenuTest(TestCase):
    """Recorre cada URL del menú (`seed_modulos.SECCIONES`) y cambia a cada perfil desde ella: se queda en la misma
    pantalla, sin aviso, y el perfil elegido queda activo."""

    @classmethod
    def setUpTestData(cls):
        from autenticacion.models import Usuario
        from seguridad.management.commands.seed_modulos import SECCIONES
        from seguridad.models import Modulo, ModuloGrupo
        cls.jefe = Usuario.objects.create(username='jefe_menu', is_superuser=True, is_staff=True)
        cls.urls = []
        for seccion in SECCIONES:
            grupo = ModuloGrupo.objects.create(nombre=seccion['nombre'], icono='fa fa-circle', prioridad=1)
            for url, nombre, orden in seccion['modulos']:
                grupo.modulos.add(Modulo.objects.create(url=url, nombre=nombre, orden=orden))
                cls.urls.append(url)

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def test_cada_url_en_los_dos_perfiles(self, log):
        self.assertIn('/crm/endpoints_api/', self.urls)
        for url in self.urls:
            for actual, perfil in ((ADMINISTRATIVO, CLIENTE), (CLIENTE, ADMINISTRATIVO)):
                with self.subTest(url=url, perfil=perfil):
                    cliente = Client()
                    cliente.force_login(self.jefe)
                    sesion = cliente.session
                    sesion[perfiles.CLAVE_SESION] = actual
                    sesion.save()
                    respuesta = cliente.post(CAMBIO, {'perfil': perfil, 'next': url})
                    avisos = [str(m) for m in get_messages(respuesta.wsgi_request)]
                    self.assertEqual((respuesta['Location'], avisos), (url, []))
                    self.assertEqual(cliente.session[perfiles.CLAVE_SESION], perfil)


class PlantillasTest(TestCase):
    def test_los_interruptores_mandan_la_pantalla_actual(self):
        from types import SimpleNamespace
        from django.template.loader import render_to_string
        ruta = '/crm/endpoints_api/?criterio=a&b=1'
        contexto = {'perfiles_usuario': [(CLIENTE, 'Normal'), (ADMINISTRATIVO, 'Administrador')],
                    'perfil_activo': CLIENTE, 'csrf_token': 'x',
                    'request': SimpleNamespace(get_full_path=lambda: ruta)}
        for plantilla in ('seguridad/_selector_perfil.html', 'seguridad/_cambio_perfil.html'):
            html = render_to_string(plantilla, contexto)
            self.assertIn('<input type="hidden" name="next" value="/crm/endpoints_api/?criterio=a&amp;b=1">', html,
                          plantilla)
            self.assertEqual(html.count('name="next"'), 1, plantilla)
