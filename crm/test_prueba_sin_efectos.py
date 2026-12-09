""""Probar" el flujo tradicional sin efectos reales (lote L0b): no crea contactos, conversaciones, mensajes ni trazas;
no asigna ni avisa a asesores; no llama APIs ni funciones internas; no envía correos ni nada a WhatsApp; solo el
dueño o su equipo prueban la cuenta. SQLite en memoria, Redis falso y red bloqueada:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_prueba_sin_efectos
"""
import json
import os
import re
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

import requests  # noqa: E402
from django.contrib.messages.storage.fallback import FallbackStorage  # noqa: E402
from django.contrib.sessions.backends.db import SessionStore  # noqa: E402
from django.core import checks  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from automatizacion.models import EjecucionAutomatizacion  # noqa: E402
from core.funciones import get_encrypt  # noqa: E402
from crm import motor_flujo_chatbot as motor_mod  # noqa: E402
from crm import view_prueba_chatbot as vista  # noqa: E402
from crm.funciones_chatbot import FUNCIONES_REGISTRADAS  # noqa: E402
from crm.models import ConexionNodoChatbot, DepartamentoChatBot, EstadoFlujoChatbot, OpcionDepartamentoChatBot  # noqa: E402
from crm.motor_simulado import MotorSimulado, ejecutar_turno_prueba  # noqa: E402
from seguridad.models import Notificacion  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.models import (Contacto, ConversacionWhatsApp, HistorialAsignacion, MensajeWhatsApp,  # noqa: E402
                             PerfilSesionWhatsApp, SesionWhatsApp, TrazaMensajeIA)

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_entorno = {}
MODELOS = (Contacto, ConversacionWhatsApp, MensajeWhatsApp, EstadoFlujoChatbot, TrazaMensajeIA, HistorialAsignacion,
           Notificacion, EjecucionAutomatizacion)


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class RedisFalso:
    def __getattr__(self, nombre):
        return lambda *a, **k: None


def prohibido(nombre):
    def falla(*args, **kwargs):
        raise AssertionError(f'Efecto real en la prueba: {nombre}')
    return falla


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create_user(username='dueno_l0b', password='x', is_staff=True,
                                                first_name='Dora', last_name='Dueña')
        cls.asesor = Usuario.objects.create_user(username='asesor_l0b', password='x', is_staff=True,
                                                 first_name='Ana', last_name='Asesora')
        cls.ajeno = Usuario.objects.create_user(username='ajeno_l0b', password='x', is_staff=True)
        cls.sesion = SesionWhatsApp.objects.create(nombre='Óptica Mirada', session_id='uuid-l0b', proveedor='baileys',
                                                   usuario=cls.dueno, estado='conectado')
        PerfilSesionWhatsApp.objects.create(sesion=cls.sesion, usuario=cls.asesor, rol='asesor')
        cls.depto = DepartamentoChatBot.objects.create(nombre='Ventas', es_default=True)
        cls.sesion.departamentos.add(cls.depto)
        crear = OpcionDepartamentoChatBot.objects.create
        cls.menu = crear(departamento=cls.depto, nombre='Menú', tipo_nodo='menu', es_inicio=True,
                         respuesta='¿En qué te ayudamos?')
        cls.precios = crear(departamento=cls.depto, nombre='Precios', tipo_nodo='respuesta', opcion_padre=cls.menu,
                            respuesta='Lentes desde $45.')
        cls.asesoria = crear(departamento=cls.depto, nombre='Asesor', tipo_nodo='respuesta', opcion_padre=cls.menu,
                             respuesta='Revisamos tu caso.')
        cls.http = crear(departamento=cls.depto, nombre='Consultar stock', tipo_nodo='http')
        cls.funcion = crear(departamento=cls.depto, nombre='Cotizar', tipo_nodo='funcion',
                            config={'funcion_codigo': next(iter(FUNCIONES_REGISTRADAS))})
        cls.handoff = crear(departamento=cls.depto, nombre='Pasar a asesor', tipo_nodo='handoff',
                            respuesta='Te paso con un asesor.')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.asesoria, nodo_destino=cls.http, etiqueta='')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.http, nodo_destino=cls.funcion, etiqueta='ok')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.funcion, nodo_destino=cls.handoff, etiqueta='ok')
        cls.enc = get_encrypt(cls.sesion.id)[1]
        # `@secure_module`: el rol de quien prueba tiene el módulo de departamentos del chatbot.
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Flujos l0b')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(
            Modulo.objects.create(url='/crm/departamentos_chatbots/', nombre='Departamentos', orden=1))
        for usuario in (cls.dueno, cls.asesor, cls.ajeno):
            usuario.groups.add(grupo)
        cls.sin_modulo = Usuario.objects.create_user(username='sin_modulo_l0b', password='x', is_staff=True)

    def setUp(self):
        self.rf = RequestFactory()
        for objetivo, atributo in ((estado_compartido, '_conexion'),):
            parche = mock.patch.object(objetivo, atributo, return_value=RedisFalso())
            parche.start()
            self.addCleanup(parche.stop)
        for ruta in ('requests.request', 'requests.Session.request', 'django.core.mail.send_mail',
                     'django.core.mail.EmailMessage.send', 'whatsapp.services.get_whatsapp_service',
                     'crm.helpers_asignacion.auto_asignar_agente', 'crm.helpers_asignacion.notificar_agente_asignado',
                     'crm.helpers_correo_flujo.notificar_asesores_depto'):
            parche = mock.patch(ruta, side_effect=prohibido(ruta))
            parche.start()
            self.addCleanup(parche.stop)
        self.session = SessionStore()
        self.session.save()

    def conteos(self):
        return {m.__name__: m.objects.count() for m in MODELOS}

    def post(self, usuario, **datos):
        req = self.rf.post(f'/crm/departamentos_chatbots/prueba/{self.enc}/', datos)
        req.user = usuario
        req.session = self.session
        req._messages = FallbackStorage(req)
        return vista.probar_chatbot_view(req, self.enc)


class SinEfectos(Base):
    def test_flujo_completo_no_deja_rastro(self):
        antes = self.conteos()
        r1 = json.loads(self.post(self.dueno, action='send', mensaje='hola').content)
        self.assertFalse(r1['error'])
        self.assertIn('¿En qué te ayudamos?', ' '.join(r1['respuestas']))
        self.assertEqual(r1['traza']['estado']['nodo_actual']['id'], self.menu.id)
        r2 = json.loads(self.post(self.dueno, action='send', mensaje='Asesor').content)
        self.assertEqual(self.conteos(), antes)
        self.assertTrue(r2['handoff'])
        self.assertIn('Te paso con un asesor.', r2['respuestas'])
        etapas = {t['etapa']: t for t in r2['traza']['timeline']}
        self.assertIn('http_simulado', etapas)
        self.assertIn('funcion_simulada', etapas)
        self.assertIn('Ana Asesora', etapas['asignacion_simulada']['label'])
        self.assertIn('no se asignó ni se avisó', etapas['asignacion_simulada']['label'])

    def test_estado_entre_mensajes_y_reinicio(self):
        self.post(self.dueno, action='send', mensaje='hola')
        r = json.loads(self.post(self.dueno, action='send', mensaje='Precios').content)
        self.assertIn('Lentes desde $45.', r['respuestas'])
        self.assertEqual(json.loads(self.post(self.dueno, action='reset').content), {'error': False})
        self.assertNotIn(vista._clave_estado(self.sesion.id), self.session)
        r = json.loads(self.post(self.dueno, action='send', mensaje='hola').content)
        self.assertEqual(r['traza']['estado']['nodo_actual']['id'], self.menu.id)

    def test_en_handoff_no_sigue(self):
        self.post(self.dueno, action='send', mensaje='hola')
        self.post(self.dueno, action='send', mensaje='Asesor')
        r = json.loads(self.post(self.dueno, action='send', mensaje='¿hola?').content)
        self.assertEqual(r['respuestas'], [])
        self.assertTrue(r['handoff'])

    def test_paso_borrado_vuelve_al_inicio(self):
        estado = {'departamento_id': self.depto.id, 'nodo_actual_id': 999999, 'variables': {}, 'intentos': 0,
                  'finalizado': False, 'en_handoff': False}
        resultado = ejecutar_turno_prueba(self.sesion, self.dueno, 'hola', estado)
        self.assertEqual(resultado['nodo_actual']['id'], self.menu.id)

    def test_departamento_ajeno_en_el_estado_se_ignora(self):
        otro = DepartamentoChatBot.objects.create(nombre='Ajeno')
        nodo = OpcionDepartamentoChatBot.objects.create(departamento=otro, nombre='X', tipo_nodo='fin', respuesta='ajeno')
        estado = {'departamento_id': otro.id, 'nodo_actual_id': nodo.id}
        resultado = ejecutar_turno_prueba(self.sesion, self.dueno, 'hola', estado)
        self.assertNotIn('ajeno', resultado['respuestas'])

    def test_excepcion_del_motor_no_deja_rastro(self):
        antes = self.conteos()
        with mock.patch.object(MotorSimulado, 'ejecutar', side_effect=RuntimeError('rompe')):
            r = json.loads(self.post(self.dueno, action='send', mensaje='hola').content)
        self.assertIn('rompe', r['error_motor'])
        self.assertEqual(self.conteos(), antes)


class Acceso(Base):
    def test_ajeno_no_prueba_la_cuenta(self):
        resp = self.post(self.ajeno, action='send', mensaje='hola')
        self.assertEqual(resp.status_code, 404)
        req = self.rf.get(f'/crm/departamentos_chatbots/prueba/{self.enc}/')
        req.user, req.session = self.ajeno, self.session
        self.assertEqual(vista.probar_chatbot_view(req, self.enc).status_code, 302)

    def test_sin_el_modulo_no_entra(self):
        PerfilSesionWhatsApp.objects.create(sesion=self.sesion, usuario=self.sin_modulo, rol='asesor')
        resp = self.post(self.sin_modulo, action='send', mensaje='hola')
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(json.loads(resp.content)['sin_seccion'])
        self.assertIn('@secure_module\ndef probar_chatbot_view', leer('crm/view_prueba_chatbot.py'))

    def test_miembro_del_equipo_si(self):
        self.assertEqual(vista._obtener_sesion_para_usuario(self.enc, self.asesor), self.sesion)
        self.assertIsNone(vista._obtener_sesion_para_usuario('basura', self.dueno))

    def test_pagina(self):
        req = self.rf.get(f'/crm/departamentos_chatbots/prueba/{self.enc}/')
        req.user, req.session = self.dueno, self.session
        req._messages = FallbackStorage(req)
        resp = vista.probar_chatbot_view(req, self.enc)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertTrue('Prueba sin efectos' in html)
        self.assertTrue('/static/js/dpchat_prueba.js?v1.0' in html)


class MotorReal(TestCase):
    def test_ganchos_del_motor_real_siguen_igual(self):
        motor = motor_mod.MotorFlujo.__new__(motor_mod.MotorFlujo)
        motor.conversation, motor.estado = object(), mock.Mock(variables={'a': 1})
        nodo = mock.Mock(endpoint=None)
        with mock.patch.object(motor_mod, 'ejecutar_http', return_value=('ok', {}, 200, '')) as http:
            self.assertEqual(motor._llamar_http(nodo, {'c': 1}, {}), ('ok', {}, 200, ''))
        http.assert_called_once_with(nodo, {'c': 1}, _traza_extra={})
        with mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value='u') as asignar:
            self.assertEqual(motor._auto_asignar('conv', motivo='handoff'), 'u')
        asignar.assert_called_once_with('conv', motivo='handoff')
        with mock.patch.object(motor_mod, '_notificar_excepcion_chatbot') as aviso:
            motor._avisar_excepcion('n', 'c', etapa='http')
        aviso.assert_called_once_with('n', 'c', etapa='http')
        fn = mock.Mock(return_value={'etiqueta': 'ok'})
        motor.session = mock.Mock(usuario_id=7)
        with mock.patch('crm.permisos_departamento.endpoint_permitido', return_value=True) as permitido:
            motor._llamar_funcion(fn, mock.Mock(endpoint='e'), {'x': 1})
        permitido.assert_called_once_with('e', 7)
        fn.assert_called_once_with(motor.conversation, {'a': 1}, {'x': 1}, endpoint='e')

    def test_sin_llamadas_directas_fuera_de_los_ganchos(self):
        fuente = leer('crm/motor_flujo_chatbot.py')
        self.assertEqual(len(re.findall(r'auto_asignar_agente\(', fuente)), 1)
        self.assertEqual(len(re.findall(r'[^_]ejecutar_http\(', fuente)), 2)
        self.assertEqual(len(re.findall(r'_notificar_excepcion_chatbot\(', fuente)), 2)

    def test_js_sin_innerhtml_ni_comentarios(self):
        js = leer('static/js/dpchat_prueba.js')
        self.assertNotIn('innerHTML', js)
        self.assertNotRegex(js, r'(^|\s)//|/\*')

    def test_checks(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])
