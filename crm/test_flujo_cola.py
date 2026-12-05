"""Paso "Derivar a una cola" (lote L5): pasa la conversación a un grupo de asesores, a cualquier asesor de la cuenta o a
otro departamento de la misma cuenta, con mensaje de traspaso y salida "sin_asesores". Sin migración de datos: la cola
vive en `config` del paso; 0079 solo agrega la opción del tipo. SQLite en memoria, WhatsApp simulado y Redis falso:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_flujo_cola
"""
import os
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
from django.test import RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import borrador_flujo as bf  # noqa: E402
from crm import funciones_departamento_chatbot as fdc  # noqa: E402
from crm.helpers_asignacion import candidatos_ordenados  # noqa: E402
from crm.models import ConexionNodoChatbot, DepartamentoChatBot, EstadoFlujoChatbot, OpcionDepartamentoChatBot  # noqa: E402
from crm.motor_flujo_chatbot import MotorFlujo  # noqa: E402
from crm.motor_simulado import ejecutar_turno_prueba  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.models import Contacto, ConversacionWhatsApp, PerfilSesionWhatsApp, SesionWhatsApp  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class RedisFalso:
    def __getattr__(self, nombre):
        return lambda *a, **k: None


class Servicio:
    def __init__(self):
        self.enviados = []

    def send_text_message(self, session_id, to, texto, *args, **kwargs):
        self.enviados.append(texto)
        return {'success': True}


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create_user(username='dueno_l5', password='x', is_staff=True)
        cls.ana = Usuario.objects.create_user(username='ana_l5', password='x', is_staff=True, first_name='Ana')
        cls.beto = Usuario.objects.create_user(username='beto_l5', password='x', is_staff=True, first_name='Beto')
        cls.extrano = Usuario.objects.create_user(username='extrano_l5', password='x', is_staff=True)
        cls.sesion = SesionWhatsApp.objects.create(nombre='Óptica Mirada', session_id='uuid-l5', proveedor='baileys',
                                                   usuario=cls.dueno, estado='conectado')
        for u in (cls.ana, cls.beto):
            PerfilSesionWhatsApp.objects.create(sesion=cls.sesion, usuario=u, rol='asesor')
        cls.ventas = DepartamentoChatBot.objects.create(nombre='Ventas', usuario_creacion=cls.dueno)
        cls.soporte = DepartamentoChatBot.objects.create(nombre='Soporte', mensaje_saludo='Hola, es Soporte.')
        cls.ajeno = DepartamentoChatBot.objects.create(nombre='Ajeno')
        cls.sesion.departamentos.add(cls.ventas, cls.soporte)
        cls.inicio_soporte = OpcionDepartamentoChatBot.objects.create(
            departamento=cls.soporte, nombre='Inicio soporte', tipo_nodo='fin', es_inicio=True, respuesta='Cuéntanos tu problema.')
        OpcionDepartamentoChatBot.objects.create(departamento=cls.ajeno, nombre='X', tipo_nodo='fin', es_inicio=True, respuesta='ajeno')
        cls.cola = OpcionDepartamentoChatBot.objects.create(departamento=cls.ventas, nombre='Derivar a Ventas',
                                                            tipo_nodo='cola', respuesta='Te paso con un asesor.')
        cls.sin = OpcionDepartamentoChatBot.objects.create(departamento=cls.ventas, nombre='Sin asesores',
                                                           tipo_nodo='fin', respuesta='Déjanos tu número.')
        cls.contacto = Contacto.objects.create(sesion=cls.sesion, contacto_numero='59391', from_number='59391')

    def setUp(self):
        for objetivo, atributo in ((estado_compartido, '_conexion'),):
            p = mock.patch.object(objetivo, atributo, return_value=RedisFalso())
            p.start()
            self.addCleanup(p.stop)
        for ruta in ('crm.helpers_asignacion.notificar_agente_asignado', 'crm.helpers_asignacion._avisar_cliente_asignacion'):
            p = mock.patch(ruta)
            p.start()
            self.addCleanup(p.stop)

    def configurar(self, **cfg):
        OpcionDepartamentoChatBot.objects.filter(pk=self.cola.pk).update(config=cfg)

    def correr(self):
        conv = ConversacionWhatsApp.objects.create(contacto=self.contacto)
        estado = EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=self.ventas,
                                                   nodo_actual=OpcionDepartamentoChatBot.objects.get(pk=self.cola.pk))
        servicio = Servicio()
        motor = MotorFlujo(SesionWhatsApp.objects.get(pk=self.sesion.pk), conv, self.contacto, 'hola', estado, servicio)
        motor._run_loop(consumir_mensaje=False)
        conv.refresh_from_db()
        estado.refresh_from_db()
        return motor, servicio, conv, estado


class Motor(Base):
    def test_grupo_asigna_solo_a_sus_asesores(self):
        self.configurar(destino='equipo', asesores=[self.beto.id], mensaje='Te paso con Ventas.')
        motor, servicio, conv, estado = self.correr()
        self.assertEqual(conv.asignado_a_id, self.beto.id)
        self.assertTrue(motor.handoff and estado.en_handoff)
        self.assertEqual(servicio.enviados, ['Te paso con Ventas.'])

    def test_cualquiera_de_la_cuenta(self):
        self.configurar(destino='cuenta', mensaje='Te paso con un asesor.')
        _, _, conv, _ = self.correr()
        self.assertIn(conv.asignado_a_id, {self.ana.id, self.beto.id})

    def test_sin_asesores_sigue_por_su_salida(self):
        ConexionNodoChatbot.objects.create(nodo_origen=self.cola, nodo_destino=self.sin, etiqueta='sin_asesores')
        self.configurar(destino='equipo', asesores=[self.extrano.id], mensaje='Te paso con Ventas.')
        motor, servicio, conv, _ = self.correr()
        self.assertIsNone(conv.asignado_a_id)
        self.assertEqual(servicio.enviados, ['Déjanos tu número.'])
        self.assertFalse(motor.handoff)

    def test_sin_asesores_ni_salida_avisa_y_reintenta(self):
        self.configurar(destino='equipo', asesores=[self.extrano.id])
        motor, servicio, conv, estado = self.correr()
        self.assertIn('no hay un asesor disponible', servicio.enviados[0])
        self.assertEqual(estado.nodo_actual_id, self.cola.id)
        self.assertFalse(estado.en_handoff)

    def test_otro_departamento_de_la_cuenta(self):
        self.configurar(destino='departamento', departamento_id=self.soporte.id, mensaje='Te paso a Soporte.')
        motor, servicio, conv, estado = self.correr()
        self.assertEqual(servicio.enviados, ['Te paso a Soporte.', 'Hola, es Soporte.', 'Cuéntanos tu problema.'])
        self.assertEqual(estado.departamento_id, self.soporte.id)
        self.assertIsNone(conv.asignado_a_id)

    def test_departamento_ajeno_o_copia_no(self):
        copia = bf.crear_borrador(self.soporte)
        ConexionNodoChatbot.objects.create(nodo_origen=self.cola, nodo_destino=self.sin, etiqueta='sin_asesores')
        for destino in (self.ajeno.id, copia.id, 999999):
            self.configurar(destino='departamento', departamento_id=destino)
            _, servicio, _, estado = self.correr()
            self.assertEqual(servicio.enviados, ['Déjanos tu número.'], destino)
            self.assertEqual(estado.departamento_id, self.ventas.id)

    def test_filtro_de_candidatos(self):
        conv = ConversacionWhatsApp.objects.create(contacto=self.contacto)
        self.assertEqual({u.id for u, _ in candidatos_ordenados(conv, solo_usuarios=[self.ana.id])}, {self.ana.id})
        self.assertEqual({u.id for u, _ in candidatos_ordenados(conv)}, {self.ana.id, self.beto.id})

    def test_simulador_no_asigna(self):
        self.configurar(destino='equipo', asesores=[self.ana.id], mensaje='Te paso con Ventas.')
        OpcionDepartamentoChatBot.objects.filter(pk=self.cola.pk).update(es_inicio=True)
        with mock.patch('crm.helpers_asignacion.auto_asignar_agente', side_effect=AssertionError('asignó')):
            r = ejecutar_turno_prueba(SesionWhatsApp.objects.get(pk=self.sesion.pk), self.dueno, 'hola',
                                      departamento=self.ventas)
        self.assertTrue(any('Se asignaría a Ana' in t['label'] for t in r['timeline']))
        self.assertIsNone(ConversacionWhatsApp.objects.filter(asignado_a=self.ana).first())


class Formulario(Base):
    def peticion(self, **datos):
        req = RequestFactory().post('/crm/departamentos_chatbots/', datos)
        req.user = self.dueno
        return req

    def test_config_valida(self):
        cfg = fdc.config_cola(self.peticion(cola_destino='equipo', cola_asesores=[str(self.ana.id), str(self.extrano.id)]), self.cola)
        self.assertEqual(cfg, {'destino': 'equipo', 'mensaje': 'Te paso con un asesor.', 'asesores': [self.ana.id]})
        cfg = fdc.config_cola(self.peticion(cola_destino='departamento', cola_departamento=str(self.soporte.id)), self.cola)
        self.assertEqual(cfg['departamento_id'], self.soporte.id)
        self.assertEqual(fdc.config_cola(self.peticion(cola_destino='raro'), self.cola)['destino'], 'cuenta')

    def test_config_invalida(self):
        with self.assertRaises(ValueError):
            fdc.config_cola(self.peticion(cola_destino='equipo', cola_asesores=[str(self.extrano.id)]), self.cola)
        with self.assertRaises(ValueError):
            fdc.config_cola(self.peticion(cola_destino='departamento', cola_departamento=str(self.ajeno.id)), self.cola)

    def test_opciones_desde_la_copia_usan_su_real(self):
        copia = bf.crear_borrador(self.ventas)
        asesores, deptos = fdc.opciones_cola(copia)
        self.assertEqual(set(asesores.values_list('id', flat=True)), {self.dueno.id, self.ana.id, self.beto.id})
        self.assertEqual(list(deptos), [self.soporte])

    def test_resumen_y_formulario(self):
        self.configurar(destino='equipo', asesores=[self.ana.id, self.beto.id])
        self.assertEqual(fdc._resumen_accion_nodo(OpcionDepartamentoChatBot.objects.get(pk=self.cola.pk)), 'Cola: 2 asesores')
        asesores, deptos = fdc.opciones_cola(self.ventas)
        html = render_to_string('crm/departamento_chatbots/_form_opcion.html', {
            'tipos_nodo_choices': OpcionDepartamentoChatBot.TIPOS_NODO, 'opcion': None, 'cola_asesores': asesores,
            'cola_departamentos': deptos, 'cola_destino': 'equipo', 'cola_asesores_elegidos': [self.ana.id]})
        self.assertTrue('data-show-when="cola"' in html)
        self.assertTrue(f'<option value="{self.ana.id}" selected>Ana</option>' in html)
        self.assertTrue('sin_asesores' in html)


class Migracion(TestCase):
    def test_solo_choices(self):
        loader = MigrationLoader(None, ignore_no_migrations=True)
        antes = loader.project_state(('crm', '0078_borrador_flujo')).apps
        despues = loader.project_state(('crm', '0079_tipo_nodo_cola')).apps
        viejo = antes.get_model('crm', 'OpcionDepartamentoChatBot')._meta.get_field('tipo_nodo')
        nuevo = despues.get_model('crm', 'OpcionDepartamentoChatBot')._meta.get_field('tipo_nodo')
        self.assertIn(('cola', 'Derivar a una cola'), nuevo.choices)
        self.assertFalse(connection.schema_editor(collect_sql=True)._field_should_be_altered(viejo, nuevo))
        cambios = MigrationAutodetector(loader.project_state(), ProjectState.from_apps(apps)).changes(graph=loader.graph)
        self.assertFalse([op for m in cambios.get('crm', []) for op in m.operations
                          if getattr(op, 'model_name', '') == 'opciondepartamentochatbot'])

    def test_checks(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])
