"""Paso "Horario de atención" del flujo (lote L2): sale por en_horario o fuera_horario según el horario y los feriados
de la cuenta, con la migración 0077 (solo choices, sin SQL). SQLite en memoria, WhatsApp simulado y Redis falso:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_flujo_horario
"""
import os
import re
from datetime import date, datetime, time
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.apps import apps  # noqa: E402
from django.core import checks  # noqa: E402
from django.db import connection  # noqa: E402
from django.db.migrations.autodetector import MigrationAutodetector  # noqa: E402
from django.db.migrations.loader import MigrationLoader  # noqa: E402
from django.db.migrations.state import ProjectState  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import funciones_departamento_chatbot as fdc  # noqa: E402
from crm.models import ConexionNodoChatbot, DepartamentoChatBot, EstadoFlujoChatbot, OpcionDepartamentoChatBot  # noqa: E402
from crm.motor_flujo_chatbot import MotorFlujo  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.models import Contacto, ConversacionWhatsApp, ExcepcionHorario, HorarioAtencion, SesionWhatsApp  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_entorno = {}
LUNES_10 = datetime(2026, 11, 30, 10, 30)
LUNES_21 = datetime(2026, 11, 30, 21, 0)
DOMINGO_10 = datetime(2026, 12, 6, 10, 0)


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


class Servicio:
    def __init__(self):
        self.enviados = []

    def send_text_message(self, session_id, to, texto, conversacion_id=None, ia_generado=False):
        self.enviados.append(texto)
        return {'success': True, 'message_id': f'x{len(self.enviados)}'}


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create_user(username='dueno_l2', password='x', is_staff=True)
        cls.sesion = SesionWhatsApp.objects.create(nombre='Óptica Mirada', session_id='uuid-l2', proveedor='baileys',
                                                   usuario=cls.dueno, estado='conectado')
        cls.depto = DepartamentoChatBot.objects.create(nombre='Ventas')
        crear = OpcionDepartamentoChatBot.objects.create
        cls.horario = crear(departamento=cls.depto, nombre='¿Estamos atendiendo?', tipo_nodo='horario', es_inicio=True)
        cls.abierto = crear(departamento=cls.depto, nombre='Menú', tipo_nodo='fin', respuesta='Estamos atendiendo.')
        cls.cerrado = crear(departamento=cls.depto, nombre='Cerrado', tipo_nodo='fin', respuesta='Ahora estamos cerrados.')
        cls.otro = crear(departamento=cls.depto, nombre='Sin etiqueta', tipo_nodo='fin', respuesta='Salida por defecto.')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.horario, nodo_destino=cls.abierto, etiqueta='en_horario')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.horario, nodo_destino=cls.cerrado, etiqueta='fuera_horario')
        for dia in range(5):
            HorarioAtencion.objects.create(sesion=cls.sesion, dia_semana=dia, hora_inicio=time(9), hora_fin=time(19))
        cls.contacto = Contacto.objects.create(sesion=cls.sesion, contacto_numero='593980000001',
                                               from_number='593980000001', contacto_nombre='Ana')

    def setUp(self):
        parche = mock.patch.object(estado_compartido, '_conexion', return_value=RedisFalso())
        parche.start()
        self.addCleanup(parche.stop)

    def correr(self, momento, nodo=None):
        conv = ConversacionWhatsApp.objects.create(contacto=self.contacto)
        estado = EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=self.depto,
                                                   nodo_actual=nodo or self.horario)
        servicio = Servicio()
        motor = MotorFlujo(self.sesion, conv, self.contacto, 'hola', estado, servicio)
        motor.momento_simulado = momento
        motor._run_loop(consumir_mensaje=False)
        return motor, servicio


class SalidasHorario(Base):
    def test_en_horario(self):
        motor, servicio = self.correr(LUNES_10)
        self.assertEqual(servicio.enviados, ['Estamos atendiendo.'])
        traza = [t for t in motor.trace if t['etapa'] == 'horario'][0]
        self.assertEqual(traza['detalle']['salida'], 'en_horario')
        self.assertTrue(traza['ok'])

    def test_fuera_de_horario_por_hora_y_por_dia(self):
        for momento in (LUNES_21, DOMINGO_10):
            _, servicio = self.correr(momento)
            self.assertEqual(servicio.enviados, ['Ahora estamos cerrados.'], momento)

    def test_feriado_cerrado(self):
        ExcepcionHorario.objects.create(sesion=self.sesion, fecha=date(2026, 11, 30), abierto=False, motivo='Feriado')
        _, servicio = self.correr(LUNES_10)
        self.assertEqual(servicio.enviados, ['Ahora estamos cerrados.'])

    def test_cuenta_sin_horario_siempre_abierta(self):
        HorarioAtencion.objects.filter(sesion=self.sesion).delete()
        _, servicio = self.correr(DOMINGO_10)
        self.assertEqual(servicio.enviados, ['Estamos atendiendo.'])

    def test_sin_salida_fuera_usa_la_salida_sin_etiqueta_y_avisa(self):
        ConexionNodoChatbot.objects.filter(nodo_origen=self.horario, etiqueta='fuera_horario').update(status=False)
        ConexionNodoChatbot.objects.create(nodo_origen=self.horario, nodo_destino=self.otro, etiqueta='')
        motor, servicio = self.correr(LUNES_21)
        self.assertEqual(servicio.enviados, ['Salida por defecto.'])
        traza = [t for t in motor.trace if t['etapa'] == 'horario'][0]
        self.assertFalse(traza['ok'])
        self.assertIn('salida sin etiqueta', traza['detalle']['aviso'])

    def test_error_leyendo_horario_toma_en_horario(self):
        with mock.patch('whatsapp.services_horarios.dentro_de_horario', side_effect=RuntimeError('caída')):
            motor, servicio = self.correr(LUNES_21)
        self.assertEqual(servicio.enviados, ['Estamos atendiendo.'])
        traza = [t for t in motor.trace if t['etapa'] == 'horario'][0]
        self.assertFalse(traza['ok'])
        self.assertEqual(traza['detalle']['error'], 'RuntimeError')

    def test_sin_hora_simulada_usa_la_hora_real(self):
        conv = ConversacionWhatsApp.objects.create(contacto=self.contacto)
        estado = EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=self.depto, nodo_actual=self.horario)
        motor = MotorFlujo(self.sesion, conv, self.contacto, 'hola', estado, Servicio())
        with mock.patch('whatsapp.services_horarios.dentro_de_horario', return_value=True) as dentro:
            self.assertEqual(motor._salida_horario(self.horario), 'en_horario')
        self.assertIsNone(dentro.call_args.kwargs['momento'])


class EditorYMigracion(Base):
    def test_tipo_y_resumen(self):
        self.assertIn(('horario', 'Horario de atención'), OpcionDepartamentoChatBot.TIPOS_NODO)
        self.assertEqual(fdc._resumen_accion_nodo(self.horario), 'Horario de la cuenta')

    def test_lienzo_y_formulario(self):
        datos = fdc._serializar_para_canvas(self.depto)
        nodo = [n for n in datos['nodos'] if n['id'] == self.horario.id][0]
        self.assertEqual(sorted(s['etiqueta'] for s in nodo['salidas']), ['en_horario', 'fuera_horario'])
        html = render_to_string('crm/departamento_chatbots/editor_canvas.html', {
            'filtro': SimpleNamespace(pk=1, nombre='Ventas', color='#2563eb', activo_tradicional=True), 'canvas_data': datos})
        self.assertTrue('data-tipo="horario"' in html, 'data-tipo="horario"')
        js = leer('static/js/dpchat_canvas.js')
        self.assertTrue("en_horario: 'En horario', fuera_horario: 'Fuera de horario'" in js, "en_horario: 'En horario', fuera_horario: 'Fuera de horario'")
        form = leer('templates/crm/departamento_chatbots/_form_opcion.html')
        self.assertTrue('data-show-when="horario"' in form, 'data-show-when="horario"')

    def test_migracion_al_dia_y_sin_sql(self):
        loader = MigrationLoader(None, ignore_no_migrations=True)
        cambios = MigrationAutodetector(loader.project_state(), ProjectState.from_apps(apps)).changes(graph=loader.graph)
        pendientes = [op for m in cambios.get('crm', []) for op in m.operations
                      if getattr(op, 'model_name', '') == 'opciondepartamentochatbot']
        self.assertEqual(pendientes, [])
        antes = loader.project_state(('crm', '0076_apikeyia_cifrar_datos')).apps
        despues = loader.project_state(('crm', '0077_tipo_nodo_horario')).apps
        viejo = antes.get_model('crm', 'OpcionDepartamentoChatBot')._meta.get_field('tipo_nodo')
        nuevo = despues.get_model('crm', 'OpcionDepartamentoChatBot')._meta.get_field('tipo_nodo')
        self.assertIn(('horario', 'Horario de atención'), nuevo.choices)
        self.assertFalse(connection.schema_editor(collect_sql=True)._field_should_be_altered(viejo, nuevo))

    def test_checks(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])
