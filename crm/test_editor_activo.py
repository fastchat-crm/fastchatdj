"""Interruptor Activo del editor visual de flujos (lote L0): "esto es lo que pasará" antes de activar o desactivar el
departamento, alcance por usuario y registro del cambio. Base SQLite en memoria y Redis falso:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_editor_activo
"""
import json
import os
import re
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core import checks  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import view_departamento_chatbot as vista  # noqa: E402
from crm.models import DepartamentoChatBot, EstadoFlujoChatbot, OpcionDepartamentoChatBot  # noqa: E402
from crm.permisos_departamento import acceso_denegado_departamento  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.models import Contacto, ConversacionWhatsApp, SesionWhatsApp  # noqa: E402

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
    def __init__(self):
        self.llamadas = 0

    def __getattr__(self, nombre):
        def llamada(*args, **kwargs):
            self.llamadas += 1
            return None
        return llamada


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.jefe = Usuario.objects.create_user(username='jefe_l0', password='x', is_staff=True, is_superuser=True)
        cls.dueno = Usuario.objects.create_user(username='dueno_l0', password='x', is_staff=True)
        cls.ajeno = Usuario.objects.create_user(username='ajeno_l0', password='x', is_staff=True)
        cls.depto = DepartamentoChatBot.objects.create(nombre='Ventas', activo_tradicional=True, usuario_creacion=cls.dueno)
        cls.otro = DepartamentoChatBot.objects.create(nombre='Soporte', activo_tradicional=True)
        cls.sesion = SesionWhatsApp.objects.create(nombre='Óptica Mirada', session_id='uuid-l0', proveedor='baileys',
                                                   usuario=cls.dueno, estado='conectado')
        cls.sesion.departamentos.add(cls.depto)
        cls.sesion_b = SesionWhatsApp.objects.create(nombre='Mirada Sur', session_id='uuid-l0b', proveedor='baileys',
                                                     usuario=cls.dueno, estado='conectado', departamento_default=cls.depto)
        nodo = OpcionDepartamentoChatBot.objects.create(departamento=cls.depto, nombre='Inicio', es_inicio=True)
        for i, (fin, handoff, con_nodo) in enumerate(((False, False, True), (False, False, True), (True, False, True),
                                                      (False, True, True), (False, False, False))):
            contacto = Contacto.objects.create(sesion=cls.sesion, contacto_numero=f'59398000{i}',
                                               from_number=f'59398000{i}', contacto_nombre=f'C{i}')
            conv = ConversacionWhatsApp.objects.create(contacto=contacto)
            EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=cls.depto, finalizado=fin,
                                              en_handoff=handoff, nodo_actual=nodo if con_nodo else None)

    def setUp(self):
        self.redis = RedisFalso()
        parche = mock.patch.object(estado_compartido, '_conexion', return_value=self.redis)
        parche.start()
        self.addCleanup(parche.stop)
        self.rf = RequestFactory()

    def get(self, usuario, **params):
        req = self.rf.get('/crm/departamentos_chatbots/', params)
        req.user = usuario
        return req

    def post(self, usuario, **params):
        req = self.rf.post('/crm/departamentos_chatbots/', params)
        req.user = usuario
        return req


class ImpactoActivo(Base):
    def test_desactivar_lista_cuentas_y_conversaciones_en_curso(self):
        resp = vista._accion_impacto_activo(self.get(self.dueno, action='impacto_activo', id=self.depto.pk, activo='0'))
        datos = json.loads(resp.content)
        self.assertTrue(datos['result'])
        self.assertFalse(datos['activar'])
        self.assertEqual(datos['cuentas'], ['Mirada Sur', 'Óptica Mirada'])
        self.assertEqual(datos['en_curso'], 2)

    def test_activar(self):
        datos = json.loads(vista._accion_impacto_activo(
            self.get(self.dueno, action='impacto_activo', id=self.depto.pk, activo='1')).content)
        self.assertTrue(datos['activar'])

    def test_no_escribe_nada(self):
        antes = DepartamentoChatBot.objects.get(pk=self.depto.pk).activo_tradicional
        vista._accion_impacto_activo(self.get(self.dueno, id=self.depto.pk, activo='0'))
        self.assertEqual(DepartamentoChatBot.objects.get(pk=self.depto.pk).activo_tradicional, antes)

    def test_departamento_ajeno_o_invalido(self):
        for usuario, valor in ((self.ajeno, self.depto.pk), (self.dueno, self.otro.pk), (self.dueno, 'x'),
                               (self.dueno, 999999)):
            resp = vista._accion_impacto_activo(self.get(usuario, id=valor, activo='0'))
            self.assertEqual(resp.status_code, 404, (usuario.username, valor))


class CambiarActivo(Base):
    def test_desactiva_y_activa_con_registro(self):
        with mock.patch.object(vista, 'log') as registro:
            resp = vista._accion_cambiar_activo(self.post(self.dueno, action='cambiar_activo', id=self.depto.pk, activo='0'))
            self.assertEqual(json.loads(resp.content), {'error': False, 'activo': False})
            self.assertFalse(DepartamentoChatBot.objects.get(pk=self.depto.pk).activo_tradicional)
            self.assertIn('Desactivó', registro.call_args[0][0])
            vista._accion_cambiar_activo(self.post(self.dueno, id=self.depto.pk, activo='1'))
            self.assertTrue(DepartamentoChatBot.objects.get(pk=self.depto.pk).activo_tradicional)
            self.assertEqual(registro.call_count, 2)

    def test_mismo_valor_no_registra(self):
        with mock.patch.object(vista, 'log') as registro:
            vista._accion_cambiar_activo(self.post(self.dueno, id=self.depto.pk, activo='1'))
        registro.assert_not_called()

    def test_solo_cambia_el_campo_activo(self):
        DepartamentoChatBot.objects.filter(pk=self.depto.pk).update(nombre='Ventas editado por otro')
        with mock.patch.object(vista, 'log'):
            vista._accion_cambiar_activo(self.post(self.dueno, id=self.depto.pk, activo='0'))
        self.assertEqual(DepartamentoChatBot.objects.get(pk=self.depto.pk).nombre, 'Ventas editado por otro')

    def test_ajeno_no_puede(self):
        resp = vista._accion_cambiar_activo(self.post(self.ajeno, id=self.depto.pk, activo='0'))
        self.assertEqual(resp.status_code, 404)
        self.assertTrue(DepartamentoChatBot.objects.get(pk=self.depto.pk).activo_tradicional)
        self.assertTrue(acceso_denegado_departamento(self.post(self.ajeno, action='cambiar_activo', id=self.depto.pk),
                                                     'cambiar_activo'))
        self.assertTrue(acceso_denegado_departamento(self.get(self.ajeno, action='impacto_activo', id=self.depto.pk),
                                                     'impacto_activo'))

    def test_superusuario_puede(self):
        with mock.patch.object(vista, 'log'):
            resp = vista._accion_cambiar_activo(self.post(self.jefe, id=self.otro.pk, activo='0'))
        self.assertEqual(json.loads(resp.content)['activo'], False)


class Despacho(Base):
    def test_acciones_despachadas_en_la_vista(self):
        fuente = leer('crm/view_departamento_chatbot.py')
        self.assertRegex(fuente, r"action == 'cambiar_activo':\n\s+return _accion_cambiar_activo\(request\)")
        self.assertRegex(fuente, r"action == 'impacto_activo':\n\s+return _accion_impacto_activo\(request\)")

    def test_despacho_real_por_la_vista(self):
        from django.contrib.sessions.backends.db import SessionStore
        from django.contrib.messages.storage.fallback import FallbackStorage
        req = self.get(self.jefe, action='impacto_activo', id=self.depto.pk, activo='0')
        req.session = SessionStore()
        req.session.save()
        req._messages = FallbackStorage(req)
        resp = vista.departamentoChatbotsView(req)
        self.assertEqual(resp.status_code, 200, getattr(resp, 'url', ''))
        self.assertEqual(json.loads(resp.content)['en_curso'], 2)
        req = self.post(self.jefe, action='cambiar_activo', id=self.depto.pk, activo='0')
        req.session = SessionStore()
        req.session.save()
        req._messages = FallbackStorage(req)
        with mock.patch.object(vista, 'log'):
            resp = vista.departamentoChatbotsView(req)
        self.assertEqual(json.loads(resp.content), {'error': False, 'activo': False})


class Plantilla(Base):
    def test_interruptor_y_modal(self):
        html = render_to_string('crm/departamento_chatbots/editor_canvas.html', {
            'filtro': SimpleNamespace(pk=self.depto.pk, nombre='Ventas', color='#2563eb', activo_tradicional=False),
            'canvas_data': {'nodos': []},
        })
        self.assertIn('id="dpcActivo"', html)
        self.assertNotIn('checked', re.search(r'<input[^>]+id="dpcActivo"[^>]*>', html).group(0))
        self.assertIn('Inactivo', html)
        self.assertIn('Esto es lo que pasará', html)
        self.assertRegex(html, r'/static/js/dpchat_activo\.js\?v\d+\.\d+')
        self.assertRegex(html, r'dpchat_canvas\.css\?v\d+\.\d+')

    def test_js_sin_innerhtml_ni_comentarios(self):
        js = leer('static/js/dpchat_activo.js')
        self.assertNotIn('innerHTML', js)
        self.assertNotRegex(js, r'(^|\s)//|/\*')

    def test_checks(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])
