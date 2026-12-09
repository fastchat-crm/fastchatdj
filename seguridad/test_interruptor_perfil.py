"""Interruptor de perfil coherente en todas las pantallas (2026-12-06): manda la pantalla actual en `next`; si se puede
abrir en el perfil elegido se queda ahí; si no, va al inicio del perfil con un aviso, sin ciclos. CSRF y
`destino_seguro` siguen igual. SQLite en memoria:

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
AVISO_A_NORMAL = 'Esa pantalla es solo del perfil Administrador; te llevamos a tu inicio.'
AVISO_A_ADMIN = 'Esa pantalla es del perfil Normal; te llevamos a tu inicio.'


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

    def test_pantalla_del_otro_perfil_va_al_inicio_con_aviso(self, log):
        _cliente, respuesta, avisos = self.cambiar(ADMINISTRATIVO, CLIENTE, '/crm/centro-ia/uso/')
        self.assertEqual((respuesta['Location'], avisos), (perfiles.INICIO, [AVISO_A_NORMAL]))
        cliente, respuesta, avisos = self.cambiar(CLIENTE, ADMINISTRATIVO, '/crm/endpoints_api/')
        self.assertEqual((respuesta['Location'], avisos), (perfiles.INICIO_ADMINISTRATIVO, [AVISO_A_ADMIN]))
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

    def test_sin_ciclo_el_destino_abre_en_el_perfil_elegido(self, log):
        navegacion = {'HTTP_SEC_FETCH_DEST': 'document', 'HTTP_SEC_FETCH_MODE': 'navigate',
                      'HTTP_SEC_FETCH_SITE': 'same-origin'}
        for actual, perfil, siguiente in ((CLIENTE, ADMINISTRATIVO, '/crm/endpoints_api/'),
                                          (ADMINISTRATIVO, CLIENTE, '/crm/centro-ia/uso/')):
            cliente, respuesta, _avisos = self.cambiar(actual, perfil, siguiente)
            self.assertIsNone(perfiles.respuesta_por_perfil(_peticion(cliente, respuesta['Location'], navegacion)))
            self.assertEqual(cliente.session[perfiles.CLAVE_SESION], perfil)

    def test_csrf_se_exige(self, log):
        _cliente, respuesta, _avisos = self.cambiar(CLIENTE, ADMINISTRATIVO, '/crm/centro-ia/uso/',
                                                    enforce_csrf_checks=True)
        self.assertEqual(respuesta.status_code, 403)
        log.assert_not_called()


def _peticion(cliente, ruta, cabeceras):
    """La petición GET que haría el navegador tras el redirect, con la sesión del cliente."""
    from django.contrib.sessions.backends.db import SessionStore
    from django.test import RequestFactory
    peticion = RequestFactory().get(ruta, **cabeceras)
    peticion.user = InterruptorTest.jefe
    peticion.session = SessionStore(cliente.session.session_key)
    return peticion


@mock.patch('seguridad.view_perfil_activo.log')
class TodasLasPantallasDelMenuTest(TestCase):
    """Recorre cada URL del menú (`seed_modulos.SECCIONES`, con Plataforma sembrada como en producción) y cambia a
    cada perfil desde ella: o se queda (si la pantalla es de ese perfil) o va a su inicio con aviso, y la pantalla de
    llegada se abre en ese perfil sin volver a cambiarlo (sin ciclo)."""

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
        from django.contrib.sessions.backends.db import SessionStore
        from django.test import RequestFactory
        navegacion = {'HTTP_SEC_FETCH_DEST': 'document', 'HTTP_SEC_FETCH_MODE': 'navigate',
                      'HTTP_SEC_FETCH_SITE': 'same-origin'}
        self.assertIn('/crm/endpoints_api/', self.urls)
        self.assertFalse(perfiles.es_ruta_administrativa('/crm/endpoints_api/'))
        for url in self.urls:
            administrativa = perfiles.es_ruta_administrativa(url)
            for actual, perfil in ((ADMINISTRATIVO, CLIENTE), (CLIENTE, ADMINISTRATIVO)):
                with self.subTest(url=url, perfil=perfil):
                    cliente = Client()
                    cliente.force_login(self.jefe)
                    sesion = cliente.session
                    sesion[perfiles.CLAVE_SESION] = actual
                    sesion.save()
                    respuesta = cliente.post(CAMBIO, {'perfil': perfil, 'next': url})
                    avisos = [str(m) for m in get_messages(respuesta.wsgi_request)]
                    destino = respuesta['Location']
                    if url in perfiles.RUTAS_LIBRES or url == perfiles.INICIO_ADMINISTRATIVO:
                        self.assertEqual(avisos, [])
                    elif administrativa == (perfil == ADMINISTRATIVO):
                        self.assertEqual((destino, avisos), (url, []))
                    else:
                        self.assertEqual(destino, perfiles.inicio_de(perfil))
                        self.assertEqual(len(avisos), 1)
                    peticion = RequestFactory().get(destino, **navegacion)
                    peticion.user = self.jefe
                    peticion.session = SessionStore(cliente.session.session_key)
                    peticion._messages = mock.MagicMock()
                    self.assertIsNone(perfiles.respuesta_por_perfil(peticion))
                    self.assertEqual(peticion.session[perfiles.CLAVE_SESION], perfil)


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
