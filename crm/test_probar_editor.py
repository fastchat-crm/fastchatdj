"""Probar bot dentro del editor visual (lote L4): corre el BORRADOR (o el publicado si no hay borrador) con el mismo motor,
sin efectos reales, marca por dónde va, fuerza la salida del paso Horario y solo hace una llamada HTTP real cuando la
persona la confirma para ese paso y ese mensaje. SQLite en memoria, Redis falso y red bloqueada:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_probar_editor
"""
import json
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.messages.storage.fallback import FallbackStorage  # noqa: E402
from django.contrib.sessions.backends.db import SessionStore  # noqa: E402
from django.core import checks  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import borrador_flujo as bf  # noqa: E402
from crm import motor_flujo_chatbot as motor_mod  # noqa: E402
from crm import view_departamento_chatbot as vista  # noqa: E402
from crm.models import (ConexionNodoChatbot, DepartamentoChatBot, EndpointApiChatbot, EstadoFlujoChatbot,  # noqa: E402
                        OpcionDepartamentoChatBot, con_borradores)
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.models import Contacto, ConversacionWhatsApp, MensajeWhatsApp, SesionWhatsApp  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_entorno = {}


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
        cls.dueno = Usuario.objects.create_user(username='dueno_l4', password='x', is_staff=True)
        cls.ajeno = Usuario.objects.create_user(username='ajeno_l4', password='x', is_staff=True)
        cls.jefe = Usuario.objects.create_user(username='jefe_l4', password='x', is_staff=True, is_superuser=True)
        cls.sesion = SesionWhatsApp.objects.create(nombre='Óptica Mirada', session_id='uuid-l4', proveedor='baileys',
                                                   usuario=cls.dueno, estado='conectado')
        cls.real = DepartamentoChatBot.objects.create(nombre='Ventas', usuario_creacion=cls.dueno)
        cls.sesion.departamentos.add(cls.real)
        crear = OpcionDepartamentoChatBot.objects.create
        cls.inicio = crear(departamento=cls.real, nombre='Bienvenida', tipo_nodo='respuesta', es_inicio=True,
                           respuesta='Hola desde el publicado.')
        cls.horario = crear(departamento=cls.real, nombre='¿Atendemos?', tipo_nodo='horario')
        cls.abierto = crear(departamento=cls.real, nombre='Abierto', tipo_nodo='fin', respuesta='Estamos atendiendo.')
        cls.cerrado = crear(departamento=cls.real, nombre='Cerrado', tipo_nodo='fin', respuesta='Estamos cerrados.')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.inicio, nodo_destino=cls.horario, etiqueta='')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.horario, nodo_destino=cls.abierto, etiqueta='en_horario')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.horario, nodo_destino=cls.cerrado, etiqueta='fuera_horario')

    def setUp(self):
        parche = mock.patch.object(estado_compartido, '_conexion', return_value=RedisFalso())
        parche.start()
        self.addCleanup(parche.stop)
        for ruta in ('requests.request', 'requests.Session.request', 'django.core.mail.send_mail',
                     'whatsapp.services.get_whatsapp_service', 'crm.helpers_asignacion.auto_asignar_agente'):
            p = mock.patch(ruta, side_effect=prohibido(ruta))
            p.start()
            self.addCleanup(p.stop)
        self.rf = RequestFactory()
        self.session = SessionStore()
        self.session.save()

    def peticion(self, usuario, datos, depto=None):
        req = self.rf.post('/crm/departamentos_chatbots/',
                           {'action': 'probar_borrador', 'id': (depto or self.real).pk, **datos})
        req.user = usuario
        req.session = self.session
        req._messages = FallbackStorage(req)
        return req

    def probar(self, **datos):
        return vista.departamentoChatbotsView(self.peticion(self.jefe, datos))

    def directo(self, usuario, depto=None, **datos):
        with con_borradores():
            return vista._accion_probar_borrador(self.peticion(usuario, datos, depto))

    def json(self, **datos):
        return json.loads(self.probar(**datos).content)

    def conteos(self):
        return [m.objects.count() for m in (Contacto, ConversacionWhatsApp, MensajeWhatsApp, EstadoFlujoChatbot)] + [
            OpcionDepartamentoChatBot.todos.count(), ConexionNodoChatbot.todos.count(), DepartamentoChatBot.todos.count()]


class ProbarBorrador(Base):
    def test_sin_borrador_usa_el_publicado(self):
        r = self.json(mensaje='hola', horario='dentro')
        self.assertFalse(r['borrador'])
        self.assertEqual(r['respuestas'], ['Hola desde el publicado.', 'Estamos atendiendo.'])
        self.assertEqual(r['ruta'][0], self.inicio.id)

    def test_con_borrador_usa_la_copia_y_no_deja_rastro(self):
        copia = bf.crear_borrador(self.real)
        with con_borradores():
            nodo = OpcionDepartamentoChatBot.objects.get(departamento=copia, origen=self.inicio)
            nodo.respuesta = 'Hola desde el borrador.'
            nodo.save()
            ids_copia = set(OpcionDepartamentoChatBot.objects.filter(departamento=copia).values_list('id', flat=True))
        antes = self.conteos()
        r = self.json(mensaje='hola', horario='fuera')
        self.assertTrue(r['borrador'])
        self.assertEqual(r['respuestas'], ['Hola desde el borrador.', 'Estamos cerrados.'])
        self.assertTrue(set(r['ruta']) <= ids_copia)
        self.assertEqual(self.conteos(), antes)
        self.assertTrue(any('hora simulada' in t['label'] for t in r['timeline']))

    def test_reiniciar(self):
        self.json(mensaje='hola', horario='dentro')
        self.assertIn(f'probar_editor_{self.real.id}', self.session)
        self.assertEqual(self.json(reiniciar='1'), {'error': False})
        self.assertNotIn(f'probar_editor_{self.real.id}', self.session)

    def test_ajeno_no_puede_y_dueno_si(self):
        self.assertEqual(self.directo(self.ajeno, mensaje='hola').status_code, 404)
        r = json.loads(self.directo(self.dueno, mensaje='hola', horario='dentro').content)
        self.assertEqual(r['cuenta'], 'Óptica Mirada')

    def test_sin_cuenta(self):
        otro = Usuario.objects.create_user(username='sin_cuenta_l4', password='x', is_staff=True)
        depto = DepartamentoChatBot.objects.create(nombre='Suelto', usuario_creacion=otro)
        r = json.loads(self.directo(otro, depto=depto, mensaje='hola').content)
        self.assertTrue(r['error'])
        self.assertIn('cuenta', r['message'])


class HttpConConfirmacion(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.endpoint = EndpointApiChatbot.objects.create(nombre='Stock', base_url='https://api.ejemplo.test')
        cls.http = OpcionDepartamentoChatBot.objects.create(departamento=cls.real, nombre='Consultar stock',
                                                            tipo_nodo='http', endpoint=cls.endpoint)
        ConexionNodoChatbot.objects.filter(nodo_origen=cls.inicio).update(nodo_destino=cls.http)
        ConexionNodoChatbot.objects.create(nodo_origen=cls.http, nodo_destino=cls.abierto, etiqueta='ok')

    def test_simulada_y_luego_real_solo_si_se_confirma(self):
        with mock.patch.object(motor_mod, 'ejecutar_http', return_value=('ok', {}, 200, '')) as real:
            r = self.json(mensaje='hola')
            real.assert_not_called()
            self.assertEqual(r['http_pendientes'], [{'nodo_id': self.http.id, 'nombre': 'Consultar stock',
                                                     'destino': 'https://api.ejemplo.test'}])
            r = self.json(mensaje='hola', repetir='1', http_real=str(self.http.id))
            self.assertEqual(real.call_count, 1)
            self.assertEqual(r['http_pendientes'], [])
            self.assertTrue(any('REAL' in t['label'] for t in r['timeline']))
            self.json(mensaje='otra')
            self.assertEqual(real.call_count, 1)

    def test_repetir_parte_del_estado_anterior(self):
        with mock.patch.object(motor_mod, 'ejecutar_http', return_value=('ok', {}, 200, '')):
            primero = self.json(mensaje='hola')
            repetido = self.json(mensaje='hola', repetir='1', http_real=str(self.http.id))
        self.assertEqual(primero['respuestas'], repetido['respuestas'])

    def test_http_real_ignora_valores_basura(self):
        with mock.patch.object(motor_mod, 'ejecutar_http') as real:
            self.json(mensaje='hola', repetir='1', http_real='x')
        real.assert_not_called()


class Pantalla(TestCase):
    def test_boton_y_panel(self):
        html = render_to_string('crm/departamento_chatbots/editor_canvas.html', {
            'filtro': SimpleNamespace(pk=1, nombre='Ventas', color='#2563eb', activo_tradicional=True),
            'canvas_data': {'nodos': []}})
        self.assertTrue('id="dpcBtnProbar"' in html)
        self.assertTrue('id="dpcSim"' in html)
        self.assertTrue('Prueba sin efectos' in html)
        self.assertFalse('action=preview' in html)
        self.assertTrue('/static/js/dpchat_probar.js?v1.0' in html)

    def test_js(self):
        js = leer('static/js/dpchat_probar.js')
        self.assertNotIn('innerHTML', js)
        self.assertNotRegex(js, r'(^|\s)//|/\*')
        self.assertIn("window.confirm('Se llamará de verdad a '", js)

    def test_checks(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])


class RevisionL4(HttpConConfirmacion):
    def test_llamada_real_solo_si_se_ofrecio_y_una_vez(self):
        with mock.patch.object(motor_mod, 'ejecutar_http', return_value=('ok', {}, 200, '')) as real:
            self.json(mensaje='hola', repetir='1', http_real=str(self.http.id))
            real.assert_not_called()
            self.json(mensaje='hola')
            self.json(mensaje='hola', repetir='1', http_real=str(self.http.id))
            self.assertEqual(real.call_count, 1)
            self.json(mensaje='hola', repetir='1', http_real=str(self.http.id))
            self.assertEqual(real.call_count, 1)

    def test_timeout_maximo_de_10_segundos(self):
        EndpointApiChatbot.objects.filter(pk=self.endpoint.pk).update(timeout_seg=60)
        vistos = []
        def falsa(nodo, contexto, _traza_extra=None):
            vistos.append(nodo.config.get('timeout_seg'))
            return 'ok', {}, 200, ''
        with mock.patch.object(motor_mod, 'ejecutar_http', side_effect=falsa):
            self.json(mensaje='hola')
            self.json(mensaje='hola', repetir='1', http_real=str(self.http.id))
        self.assertEqual(vistos, [10])
        self.assertEqual(OpcionDepartamentoChatBot.objects.get(pk=self.http.pk).config.get('timeout_seg'), None)

    def test_sin_cuenta_vinculada_no_toma_cuentas_de_otro_cliente(self):
        otro = Usuario.objects.create_user(username='otro_cliente_l4', password='x', is_staff=True)
        SesionWhatsApp.objects.create(nombre='Cuenta ajena', session_id='uuid-ajena-l4', proveedor='baileys', usuario=otro)
        suelto = DepartamentoChatBot.objects.create(nombre='Suelto', usuario_creacion=self.dueno)
        req = self.peticion(self.jefe, {}, suelto)
        self.assertEqual(vista._cuenta_para_probar(req, suelto), self.sesion)
        sin_dueno = DepartamentoChatBot.objects.create(nombre='Sin dueño')
        self.assertIsNone(vista._cuenta_para_probar(req, sin_dueno))

