"""Hallazgos «Medio» M1-M5 y B1 de `staging_diseno/propuestas/auditoria_perfiles_urls_2026-12-05.md`.
Las clases SimpleTestCase no tocan la base; las TestCase usan la SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_auditoria_medio
"""
import json
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.test import Client, RequestFactory, SimpleTestCase, TestCase  # noqa: E402

from seguridad import perfiles  # noqa: E402
from seguridad.perfiles import ADMINISTRATIVO, CLIENTE  # noqa: E402
from seguridad.test_perfil_administrador import NAVEGACION, RUTAS, UsuarioFalso, _peticion  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def dar_modulo(usuario, url, activo=True):
    from django.contrib.auth.models import Group
    from seguridad.models import GroupModulo, Modulo
    grupo = Group.objects.create(name=f'rol-{usuario.pk}-{url}-{activo}')
    rol, _ = GroupModulo.objects.get_or_create(group=grupo)
    rol.modulos.add(Modulo.objects.create(url=url, nombre=url))
    if not activo:
        GroupModulo.objects.filter(pk=rol.pk).update(status=False)
    usuario.groups.add(grupo)


@mock.patch('seguridad.perfiles.nombre_de_pantalla', return_value='Configuración del sitio')
@mock.patch('seguridad.perfiles.rutas_administrativas', return_value=RUTAS)
class DosPestanasTest(SimpleTestCase):
    """M1: abrir una pantalla de cliente en otra pestaña ya no deja la pestaña administrativa con 403."""

    def test_dos_pestanas_ya_no_se_pisan(self, _rutas, _nombre):
        sesion = {perfiles.CLAVE_SESION: CLIENTE}

        def pedir(ruta, metodo='get', cabeceras=NAVEGACION):
            request = _peticion(ruta, metodo=metodo, cabeceras=cabeceras)
            request.session = sesion
            return perfiles.respuesta_por_perfil(request)

        self.assertIsNone(pedir('/seguridad/configuracion/'))
        self.assertEqual(sesion[perfiles.CLAVE_SESION], ADMINISTRATIVO)
        self.assertIsNone(pedir('/whatsapp/campanas/'))
        self.assertEqual(sesion[perfiles.CLAVE_SESION], CLIENTE)
        with self.assertLogs('seguridad.perfiles', level='INFO') as registro:
            self.assertIsNone(pedir('/seguridad/configuracion/', metodo='post', cabeceras={}))
        self.assertIn('Acción administrativa desde el perfil Normal', registro.output[-1])
        self.assertEqual(sesion[perfiles.CLAVE_SESION], CLIENTE)
        request = _peticion('/seguridad/configuracion/', perfil=CLIENTE, ajax=True)
        self.assertIsNone(perfiles.respuesta_por_perfil(request))

    def test_quien_solo_tiene_el_normal_sigue_con_403(self, _rutas, _nombre):
        solo_normal = UsuarioFalso(superusuario=False)
        for request in (_peticion('/seguridad/configuracion/', perfil=CLIENTE, metodo='post', usuario=solo_normal),
                        _peticion('/seguridad/configuracion/', perfil=CLIENTE, ajax=True, usuario=solo_normal)):
            respuesta = perfiles.respuesta_por_perfil(request)
            self.assertEqual(respuesta.status_code, 403)
            self.assertEqual(json.loads(respuesta.content)['message'],
                             'Esta acción es exclusiva de la administración de la plataforma.')


@mock.patch('seguridad.perfiles._pantalla_cambio_de_perfil', return_value=HttpResponse('cambiar', status=403))
@mock.patch('seguridad.perfiles.nombre_de_pantalla', return_value='Configuración del sitio')
@mock.patch('seguridad.perfiles.rutas_administrativas', return_value=RUTAS)
class CambioDesdeOtroSitioTest(SimpleTestCase):
    """B1: el cambio automático a Administrador solo desde la misma plataforma o la barra de direcciones."""

    def test_desde_otro_sitio_sale_la_pantalla_de_cambio(self, _rutas, _nombre, pantalla):
        for sitio in ('cross-site', 'same-site'):
            request = _peticion('/seguridad/configuracion/', perfil=CLIENTE,
                                cabeceras={**NAVEGACION, 'HTTP_SEC_FETCH_SITE': sitio})
            self.assertEqual(perfiles.respuesta_por_perfil(request).status_code, 403, sitio)
            self.assertEqual(request.session[perfiles.CLAVE_SESION], CLIENTE, sitio)
        sin_sitio = {k: v for k, v in NAVEGACION.items() if k != 'HTTP_SEC_FETCH_SITE'}
        request = _peticion('/seguridad/configuracion/', perfil=CLIENTE, cabeceras=sin_sitio)
        self.assertEqual(perfiles.respuesta_por_perfil(request).status_code, 403)
        self.assertEqual(pantalla.call_count, 3)

    def test_desde_la_plataforma_o_la_barra_cambia(self, _rutas, _nombre, pantalla):
        for sitio in ('same-origin', 'none'):
            request = _peticion('/seguridad/configuracion/', perfil=CLIENTE,
                                cabeceras={**NAVEGACION, 'HTTP_SEC_FETCH_SITE': sitio})
            self.assertIsNone(perfiles.respuesta_por_perfil(request), sitio)
            self.assertEqual(request.session[perfiles.CLAVE_SESION], ADMINISTRATIVO, sitio)
        pantalla.assert_not_called()


class AltaManualWhatsAppTest(TestCase):
    """M3: validar y conectar a mano pasan por la guardia del tablero de cuentas (`/whatsapp/sesiones/`)."""

    RUTAS = ('/whatsapp/meta/manual/validar/', '/whatsapp/meta/manual/conectar/')

    def setUp(self):
        from autenticacion.models import Usuario
        cache.clear()
        self.sin_modulo = Usuario.objects.create(username='sin_modulo', is_staff=True)
        self.sin_staff = Usuario.objects.create(username='sin_staff', is_staff=False)
        self.con_modulo = Usuario.objects.create(username='con_modulo', is_staff=True)
        dar_modulo(self.con_modulo, '/whatsapp/sesiones/')

    def post(self, usuario, ruta):
        cliente = Client()
        cliente.force_login(usuario)
        with mock.patch('whatsapp.meta_manual_view.aviso_red_no_habilitada', return_value=None), \
                mock.patch('whatsapp.meta_manual_view._validar_con_graph',
                           return_value={'ok': False, 'error': 'Meta rechazó'}) as graph:
            respuesta = cliente.post(ruta, {'nombre': 'X', 'waba_id': '1', 'phone_number_id': '2',
                                            'access_token': 't'})
        return respuesta, graph

    def test_sin_modulo_o_sin_staff_403_sin_llamar_a_meta_ni_crear_nada(self):
        from whatsapp.models import SesionWhatsApp
        for usuario in (self.sin_modulo, self.sin_staff):
            for ruta in self.RUTAS:
                respuesta, graph = self.post(usuario, ruta)
                self.assertEqual(respuesta.status_code, 403, (usuario.username, ruta))
                graph.assert_not_called()
        self.assertFalse(SesionWhatsApp.objects.exists())

    def test_con_el_modulo_de_cuentas_sigue_como_antes(self):
        for ruta in self.RUTAS:
            respuesta, graph = self.post(self.con_modulo, ruta)
            self.assertEqual(respuesta.status_code, 200, ruta)
            self.assertEqual(json.loads(respuesta.content), {'ok': False, 'error': 'Meta rechazó'})
            graph.assert_called_once()


class AdminDjangoTest(TestCase):
    """M4: /admin/ solo para superusuarios; los clientes del panel son staff."""

    def test_staff_no_entra_y_superusuario_si(self):
        from autenticacion.models import Usuario
        staff = Usuario.objects.create(username='staff_admin', is_staff=True)
        jefe = Usuario.objects.create(username='jefe_admin', is_staff=True, is_superuser=True)
        cliente = Client()
        cliente.force_login(staff)
        respuesta = cliente.get('/admin/')
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('/admin/login/', respuesta['Location'])
        cliente.force_login(jefe)
        self.assertEqual(cliente.get('/admin/').status_code, 200)


class RedisFalso:
    def __init__(self):
        self.valores = {}

    def incrby(self, clave, cantidad):
        self.valores[clave] = self.valores.get(clave, 0) + cantidad
        return self.valores[clave]

    def ttl(self, _clave):
        return 60

    def expire(self, _clave, _segundos):
        return True


class AjaxPublicoTest(TestCase):
    """M5: sin sesión ya no se puede preguntar por cédulas ni usuarios; el correo del registro sigue, con límite."""

    def setUp(self):
        from autenticacion.models import Usuario
        cache.clear()
        Usuario.objects.create(username='existe', email='existe@ejemplo.com', documento='0102030405')
        self.redis = RedisFalso()
        parche = mock.patch('whatsapp.estado_compartido._conexion', return_value=self.redis)
        parche.start()
        self.addCleanup(parche.stop)

    def test_cedula_usuario_y_documento_exigen_sesion(self):
        cliente = Client()
        for accion, datos in (('consultarcedulaadmin', {'cedula': '0102030405'}), ('duplicado', {'username': 'existe'}),
                              ('duplicado-documento', {'documento': '0102030405'})):
            respuesta = cliente.get(f'/ajaxrequest/{accion}', datos)
            self.assertEqual(respuesta.status_code, 403, accion)
            self.assertNotIn('true', respuesta.content.decode().lower(), accion)

    def test_cedula_usuario_y_documento_solo_para_superusuario(self):
        from autenticacion.models import Usuario
        consultas = (('consultarcedulaadmin', {'cedula': '0102030405'}, {'state': True}),
                     ('duplicado', {'username': 'existe'}, {'respuesta': True}),
                     ('duplicado-documento', {'documento': '0102030405'}, {'respuesta': True}))
        cliente = Client()
        for usuario in (Usuario.objects.create(username='registrado', is_staff=False),
                        Usuario.objects.create(username='del_panel', is_staff=True)):
            cliente.force_login(usuario)
            for accion, datos, _esperado in consultas:
                respuesta = cliente.get(f'/ajaxrequest/{accion}', datos)
                self.assertEqual(respuesta.status_code, 403, (usuario.username, accion))
                self.assertNotIn('true', respuesta.content.decode().lower(), (usuario.username, accion))
        cliente.force_login(Usuario.objects.create(username='jefe_ajax', is_staff=True, is_superuser=True))
        for accion, datos, esperado in consultas:
            self.assertEqual(json.loads(cliente.get(f'/ajaxrequest/{accion}', datos).content), esperado, accion)

    def test_correo_duplicado_ya_no_responde_sin_sesion(self):
        cliente = Client(REMOTE_ADDR='203.0.113.7')
        respuesta = cliente.get('/ajaxrequest/duplicado-mail', {'mail': 'existe@ejemplo.com'})
        self.assertEqual(respuesta.status_code, 403)
        self.assertNotIn('respuesta', respuesta.content.decode())

    def test_con_sesion_no_hay_limite(self):
        from autenticacion.models import Usuario
        cliente = Client(REMOTE_ADDR='203.0.113.9')
        cliente.force_login(Usuario.objects.create(username='con_sesion', is_staff=True))
        for _ in range(25):
            self.assertEqual(cliente.get('/ajaxrequest/duplicado-mail', {'mail': 'x@ejemplo.com'}).status_code, 200)


class EnlacesAlAdminTest(TestCase):
    """M4: quien no es superusuario no recibe enlaces ni redirecciones al admin de Django, que ya no lo deja pasar."""

    def peticion(self, usuario):
        from django.contrib.messages.storage.fallback import FallbackStorage
        request = RequestFactory().get('/seguridad/configuracion/')
        request.user = usuario
        request.session = {perfiles.CLAVE_SESION: ADMINISTRATIVO}
        request._messages = FallbackStorage(request)
        return request

    def test_sin_configuracion_el_superusuario_va_al_admin_y_los_demas_ven_un_aviso(self):
        from autenticacion.models import Usuario
        from seguridad import view_configuracion as vc
        jefe = Usuario.objects.create(username='jefe_conf', is_staff=True, is_superuser=True)
        cliente = Usuario.objects.create(username='cliente_conf', is_staff=True)
        self.assertEqual(vc.sin_configuracion(self.peticion(jefe))['Location'], '/admin/seguridad/configuracion/add/')
        request = self.peticion(cliente)
        respuesta = vc.sin_configuracion(request)
        self.assertEqual(respuesta['Location'], '/panel/')
        self.assertEqual([str(m) for m in request._messages], [vc.MENSAJE_SIN_CONFIGURACION])

    def test_las_dos_pantallas_usan_el_aviso(self):
        from autenticacion.models import Usuario
        from seguridad import view_configuracion as vc
        from seguridad import view_configuracion_terminos as vt
        from seguridad.models import Configuracion
        Configuracion.objects.all().delete()
        jefe = Usuario.objects.create(username='jefe_conf2', is_staff=True, is_superuser=True)
        for vista in (vc.configuracion, vt.confiTerminos):
            with mock.patch.object(vc, 'sin_configuracion', return_value=HttpResponse('aviso')) as aviso, \
                    mock.patch.object(vt, 'sin_configuracion', aviso):
                self.assertEqual(vista(self.peticion(jefe)).content, b'aviso', vista.__name__)
            aviso.assert_called_once()

    def test_el_formulario_del_flujo_solo_enlaza_al_admin_para_el_superusuario(self):
        from django.template.loader import render_to_string
        from crm.models import OpcionDepartamentoChatBot
        base = {'tipos_nodo_choices': OpcionDepartamentoChatBot.TIPOS_NODO, 'opcion': None}
        self.assertNotIn('/admin/', render_to_string('crm/departamento_chatbots/_form_opcion.html', base))
        self.assertIn('/admin/crm/endpointapichatbot/', render_to_string(
            'crm/departamento_chatbots/_form_opcion.html', {**base, 'es_superusuario': True}))
