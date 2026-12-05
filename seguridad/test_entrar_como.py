"""Pruebas de "Entrar como": botón en los listados de usuarios, aviso de suplantación en base.html y
endurecimiento de seguridad/cambiar_sesion_view.py. Base SQLite en memoria (fastchatdj.ajustes_prueba_memoria)."""
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.auth import SESSION_KEY  # noqa: E402
from django.contrib.sessions.backends.db import SessionStore  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import Client, RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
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


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.jefe = crear('jefe', is_superuser=True, is_staff=True)
        cls.otro = crear('otro', is_staff=True)
        cls.inactivo = crear('inactivo', is_staff=True, is_active=False)
        cls.comun = crear('comun', is_staff=True)

    def entrar(self, usuario, **consulta):
        peticion = RequestFactory().post('/seguridad/cambiar-sesion/', consulta)
        peticion._dont_enforce_csrf_checks = True
        peticion.user = usuario
        peticion.session = SessionStore()
        peticion._messages = mock.MagicMock()
        with mock.patch.object(vista, 'log'):
            return vista.cambiarSesionView(peticion), peticion


class CambiarSesionTest(Base):
    def test_no_superusuario_recibe_403(self):
        respuesta, peticion = self.entrar(self.comun, pk=self.otro.pk, path='/')
        self.assertEqual(respuesta.status_code, 403)
        self.assertNotIn('user_anterior', peticion.session)

    def test_faltan_parametros_o_pk_no_numerico_400(self):
        for consulta in ({}, {'pk': self.otro.pk}, {'path': '/'}, {'pk': 'abc', 'path': '/'}, {'pk': '1 or 1', 'path': '/'},
                         {'pk': '-3', 'path': '/'}, {'pk': '9' * 40, 'path': '/'}, {'pk': '', 'path': '/'}):
            respuesta, _ = self.entrar(self.jefe, **consulta)
            self.assertEqual(respuesta.status_code, 400, consulta)

    def test_usuario_inexistente_o_inactivo_404(self):
        for pk in (self.inactivo.pk, 999999):
            respuesta, _ = self.entrar(self.jefe, pk=pk, path='/')
            self.assertEqual(respuesta.status_code, 404, pk)

    def test_suplanta_y_guarda_al_usuario_anterior(self):
        respuesta, peticion = self.entrar(self.jefe, pk=self.otro.pk, path='/autenticacion/personas/')
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(peticion.session['user_anterior'], self.jefe.pk)
        self.assertEqual(peticion.session[SESSION_KEY], str(self.otro.pk))
        self.assertEqual(peticion.session['url'], '/autenticacion/personas/')

    def test_path_externo_no_es_redireccion_abierta(self):
        for externo in ('https://malo.example/x', '//malo.example/x', 'javascript:alert(1)', 'http://127.0.0.1.malo.example/'):
            _, peticion = self.entrar(self.jefe, pk=self.otro.pk, path=externo)
            self.assertEqual(peticion.session['url'], perfiles_inicio(), externo)

    def test_regresar_vuelve_a_una_ruta_local(self):
        _, peticion = self.entrar(self.jefe, pk=self.otro.pk, path='https://malo.example/')
        regreso = RequestFactory().get('/seguridad/regresar-sesion/', {'path': 'https://malo.example/'})
        regreso.user, regreso.session, regreso._messages = peticion.user, peticion.session, mock.MagicMock()
        respuesta = vista.regresarSesionView(regreso)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], perfiles_inicio())

    def test_no_se_encadena_la_suplantacion(self):
        peticion = RequestFactory().post('/seguridad/cambiar-sesion/', {'pk': self.comun.pk, 'path': '/'})
        peticion._dont_enforce_csrf_checks = True
        peticion.user, peticion._messages = self.jefe, mock.MagicMock()
        peticion.session = SessionStore()
        peticion.session['user_anterior'] = self.otro.pk
        with mock.patch.object(vista, 'log') as auditoria:
            respuesta = vista.cambiarSesionView(peticion)
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/panel/'))
        self.assertEqual(peticion.session['user_anterior'], self.otro.pk)
        self.assertNotIn(SESSION_KEY, peticion.session)
        auditoria.assert_not_called()
        self.assertIn('Vuelve a tu usuario', peticion._messages.add.call_args[0][1])

    def test_get_no_suplanta_405_y_post_sin_csrf_se_rechaza(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.jefe)
        self.assertEqual(cliente.get('/seguridad/cambiar-sesion/', {'pk': self.otro.pk, 'path': '/'}).status_code, 405)
        respuesta = cliente.post('/seguridad/cambiar-sesion/', {'pk': self.otro.pk, 'path': '/'})
        self.assertEqual(respuesta.status_code, 403)
        self.assertNotIn('user_anterior', cliente.session)

    def test_regresar_deja_registro(self):
        sesion = SessionStore()
        sesion['user_anterior'] = self.jefe.pk
        regreso = RequestFactory().get('/seguridad/regresar-sesion/')
        regreso.user, regreso.session, regreso._messages = self.otro, sesion, mock.MagicMock()
        with mock.patch.object(vista, 'log') as auditoria:
            vista.regresarSesionView(regreso)
        auditoria.assert_called_once()
        texto, _peticion, accion = auditoria.call_args[0]
        self.assertEqual(texto, 'Superusuario jefe regresó de la sesión de otro')
        self.assertEqual((auditoria.call_args[1]['user'], auditoria.call_args[1]['obj']), (self.jefe, self.otro.pk))

    def test_regresar_fallido_registra_el_id_invalido(self):
        with mock.patch.object(vista, 'log') as auditoria:
            self._regresar(999999)
        self.assertIn('999999', auditoria.call_args[0][0])

    def _regresar(self, anterior):
        sesion = SessionStore()
        sesion['user_anterior'] = anterior
        sesion['url'] = '/autenticacion/personas/'
        regreso = RequestFactory().get('/seguridad/regresar-sesion/')
        regreso.user, regreso.session, regreso._messages = self.otro, sesion, mock.MagicMock()
        return vista.regresarSesionView(regreso), regreso

    def test_regresar_sin_suplantacion_403(self):
        regreso = RequestFactory().get('/seguridad/regresar-sesion/')
        regreso.user, regreso.session = self.otro, SessionStore()
        self.assertEqual(vista.regresarSesionView(regreso).status_code, 403)

    def test_regresar_con_usuario_anterior_inactivo_o_inexistente_va_al_login(self):
        for anterior in (self.inactivo.pk, 999999, 'abc', '', None):
            respuesta, regreso = self._regresar(anterior)
            self.assertEqual(respuesta.status_code, 302, anterior)
            self.assertEqual(respuesta['Location'], '/login/', anterior)
            self.assertNotIn('user_anterior', regreso.session, anterior)
            self.assertNotIn('url', regreso.session, anterior)
            self.assertNotIn(SESSION_KEY, regreso.session, anterior)
            self.assertIn('Inicia sesión de nuevo', regreso._messages.add.call_args[0][1], anterior)

    def test_regresar_sin_ruta_guardada_no_falla(self):
        sesion = SessionStore()
        sesion['user_anterior'] = self.jefe.pk
        regreso = RequestFactory().get('/seguridad/regresar-sesion/')
        regreso.user, regreso.session, regreso._messages = self.otro, sesion, mock.MagicMock()
        respuesta = vista.regresarSesionView(regreso)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], perfiles_inicio())


def perfiles_inicio():
    from seguridad.perfiles import INICIO
    return INICIO


class Plantillas(Base):
    def _base(self, anterior):
        ruta = '/panel/'
        contexto = {
            'request': SimpleNamespace(user=self.otro, path=ruta, get_full_path=lambda: ruta, session={}),
            'grupos': [], 'modulos_id': [], 'ruta_val': ruta, 'group': '', 'fecha_session_expira': 3600,
            'csrf_token': 'prueba', 'sesion_anterior': anterior,
        }
        return render_to_string('base.html', contexto)

    def test_aviso_solo_si_se_suplanta(self):
        con = self._base(True)
        self.assertIn('Estás viendo como <b>Otro</b>', con)
        self.assertIn('Volver a mi cuenta</a>', con)
        self.assertIn('href="/seguridad/regresar-sesion/">Volver a mi cuenta', con)
        self.assertNotIn('Estás viendo como', self._base(False))
        self.assertNotIn('Estás viendo como', self._base(None))

    def _listado(self, plantilla, quien):
        filas = [self.jefe, self.otro, self.comun, self.inactivo]
        for fila in filas:
            fila.es_administrativo, fila.es_persona, fila.datos = False, True, fila.username
        ruta = '/autenticacion/usuario/'
        contexto = {
            'request': SimpleNamespace(user=quien, path=ruta, get_full_path=lambda: ruta, session={}, GET={}),
            'listado': filas, 'modulo': 'Usuario', 'dict_url_vars': '', 'grupos': [], 'modulos_id': [],
            'ruta_val': ruta, 'group': '', 'fecha_session_expira': 3600, 'csrf_token': 'prueba', 'list_count': 4,
            'paging': SimpleNamespace(has_other_pages=False, num_pages=1, number=1, count=4),
            'url_vars': '', 'criterio': '', 'search': '',
        }
        return render_to_string(plantilla, contexto)

    def test_boton_solo_para_superusuarios_activos_y_no_en_la_fila_propia(self):
        for plantilla in ('autenticacion/usuario/listado.html', 'autenticacion/personas/listado.html'):
            html = self._listado(plantilla, self.jefe)
            self.assertIn('<form method="post" action="/seguridad/cambiar-sesion/"', html, plantilla)
            self.assertIn('name="csrfmiddlewaretoken"', html, plantilla)
            self.assertNotIn('cambiar-sesion/?', html, plantilla)
            self.assertIn(f'name="pk" value="{self.otro.pk}"', html, plantilla)
            self.assertIn(f'name="pk" value="{self.comun.pk}"', html, plantilla)
            self.assertNotIn(f'name="pk" value="{self.jefe.pk}"', html, plantilla)
            self.assertNotIn(f'name="pk" value="{self.inactivo.pk}"', html, plantilla)
            self.assertEqual(html.count('Entrar como'), 2, plantilla)
            self.assertNotIn('Entrar como', self._listado(plantilla, self.otro), plantilla)
            self.assertNotIn('cambiar-sesion', self._listado(plantilla, self.otro), plantilla)
