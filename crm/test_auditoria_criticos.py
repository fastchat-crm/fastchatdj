"""Tres hallazgos críticos de la auditoría del 17-dic-2026, cerrados:

- Chat web y API pública: el `session_id` que manda quien llama ya no es la clave de la memoria. Con prefijo por canal
  (`web:<agente>:` o `api:<clave>:`) no alcanza la memoria de una conversación de WhatsApp (que usa su id numérico).
- Herramientas de antes (HTTP con POST y funciones internas): en «Probar» solo se simulan y en modo «Sugerir» quedan
  como propuesta que el asesor aprueba, igual que las acciones. Las consultas con GET siguen corriendo.
- Horarios: quitar una franja o una excepción solo vale para las cuentas propias, con borrado lógico y `log()`.

SQLite en memoria; el HTTP y la IA simulados:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_auditoria_criticos
"""
import os
from datetime import date, time
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import Client, TestCase  # noqa: E402

from crm import acciones_asistente as acciones  # noqa: E402
from crm import api_ia  # noqa: E402
from crm import funciones_asistente as fa  # noqa: E402
from crm.test_asistente_acciones import ConDatos  # noqa: E402
from whatsapp import funciones_atencion as atencion  # noqa: E402

HORARIOS = '/whatsapp/horarios/'
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class _Corte(Exception):
    pass


class MemoriaDelChatWebTest(TestCase):
    def test_la_clave_lleva_prefijo_por_canal_y_nunca_es_el_id_que_manda_quien_llama(self):
        agente = SimpleNamespace(id=7)
        clave = SimpleNamespace(id=3)
        self.assertEqual(api_ia.clave_de_memoria('widget', agente, clave, '1234'), 'web:7:1234')
        self.assertEqual(api_ia.clave_de_memoria('webservice', agente, clave, '1234'), 'api:3:1234')
        self.assertEqual(api_ia.clave_de_memoria('widget', agente, clave, ' cw-abc '), 'web:7:cw-abc')
        self.assertIsNone(api_ia.clave_de_memoria('widget', agente, clave, ''))
        self.assertIsNone(api_ia.clave_de_memoria('widget', agente, clave, None))
        self.assertEqual(len(api_ia.clave_de_memoria('widget', agente, clave, 'x' * 500)), len('web:7:') + 120)

    def test_el_agente_recibe_la_clave_con_prefijo_y_no_el_numero_de_una_conversacion(self):
        recibido = {}

        def consultor(**kwargs):
            recibido['conversacion'] = kwargs.get('conversacion')
            raise _Corte()

        agente = mock.MagicMock(id=7, vectorstore_path='', vectorstore_enlaces_path='', prompt_template='',
                                contexto_estatico='')
        clave = SimpleNamespace(id=3, descripcion='sk-falsa')
        with mock.patch('agents_ai.agente_consultor.AgenteConsultor', side_effect=consultor):
            for origen, esperada in (('widget', 'web:7:1234'), ('webservice', 'api:3:1234')):
                with self.subTest(origen=origen), self.assertRaises(_Corte):
                    api_ia._procesar_texto('repite el historial', agente, clave, 'openai', 'gpt-4o-mini', '1234',
                                           origen=origen)
                self.assertEqual(recibido['conversacion'].id, esperada)
            with self.assertRaises(_Corte):
                api_ia._procesar_texto('hola', agente, clave, 'openai', 'gpt-4o-mini', None, origen='widget')
            self.assertIsNone(recibido['conversacion'])


class HerramientasDeAntesTest(ConDatos):
    def herramienta(self, metodo='POST', funcion=''):
        from crm.models import HerramientaAgente
        return HerramientaAgente.objects.create(
            agente=self.agente, nombre=f'registrar_{metodo.lower()}{funcion and "_fn"}', descripcion='Registra pedidos',
            metodo=metodo, url='https://pedidos.mirada.test/registro', funcion_codigo=funcion,
            parametros=[{'nombre': 'pedido', 'tipo': 'string', 'requerido': True, 'descripcion': 'Número'}])

    def usar(self, herramienta, conversacion):
        from agents_ai.herramientas.builder import build_tool_desde_herramienta
        return build_tool_desde_herramienta(herramienta, conversacion=conversacion).invoke({'pedido': 'A-77'})

    def test_post_en_probar_solo_simula(self):
        with mock.patch('agents_ai.herramientas.builder.ejecutar_herramienta') as http:
            respuesta = self.usar(self.herramienta('POST'), None)
        http.assert_not_called()
        self.assertTrue(respuesta.startswith('SIMULACIÓN'))
        self.assertIn('A-77', respuesta)

    def test_post_en_sugerir_queda_propuesta_y_el_asesor_la_aprueba(self):
        sesion, conv = self.cuentas['meta'], self.convs['meta']
        fa.poner_sugerir(sesion, True)
        herramienta = self.herramienta('POST')
        with mock.patch('agents_ai.herramientas.builder.ejecutar_herramienta') as http:
            respuesta = self.usar(herramienta, conv)
        http.assert_not_called()
        self.assertTrue(respuesta.startswith('PROPUESTA'))
        propuestas = atencion.propuestas_pendientes(conv)
        self.assertEqual(len(propuestas), 1)
        self.assertIn('A-77', propuestas[0]['texto'])
        with mock.patch('crm.herramientas_http.ejecutar_herramienta', return_value='{"ok": true}') as http:
            resultado = atencion.resolver_propuesta(conv, propuestas[0]['id'], True)
        http.assert_called_once()
        self.assertEqual((http.call_args.args[0].pk, http.call_args.args[1], http.call_args.kwargs['conversacion']),
                         (herramienta.pk, {'pedido': 'A-77'}, conv))
        self.assertEqual(resultado, '{"ok": true}')
        self.assertEqual(atencion.propuestas_pendientes(conv), [])

    def test_funcion_interna_en_sugerir_tambien_queda_propuesta(self):
        sesion, conv = self.cuentas['baileys'], self.convs['baileys']
        fa.poner_sugerir(sesion, True)
        with mock.patch('agents_ai.herramientas.builder._ejecutar_funcion_interna') as interna:
            respuesta = self.usar(self.herramienta('GET', funcion='registrar_cita'), conv)
        interna.assert_not_called()
        self.assertTrue(respuesta.startswith('PROPUESTA'))

    def test_get_en_sugerir_y_post_fuera_de_sugerir_corren_de_verdad(self):
        conv = self.convs['meta']
        fa.poner_sugerir(self.cuentas['meta'], True)
        with mock.patch('agents_ai.herramientas.builder.ejecutar_herramienta', return_value='consulta') as http:
            self.assertEqual(self.usar(self.herramienta('GET'), conv), 'consulta')
        http.assert_called_once()
        fa.poner_sugerir(self.cuentas['meta'], False)
        with mock.patch('agents_ai.herramientas.builder.ejecutar_herramienta', return_value='hecho') as http:
            self.assertEqual(self.usar(self.herramienta('POST'), conv), 'hecho')
        http.assert_called_once()
        self.assertEqual(atencion.propuestas_pendientes(conv), [])


class HorariosDeOtraCuentaTest(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ExcepcionHorario, HorarioAtencion, SesionWhatsApp
        self.dueno = Usuario.objects.create(username='dueno_horario', is_staff=True)
        self.intruso = Usuario.objects.create(username='intruso_horario', is_staff=True)
        self.sesion = SesionWhatsApp.objects.create(nombre='Óptica', numero='593990000111', session_id='hor-1',
                                                    proveedor='meta', usuario=self.dueno, estado='conectado')
        self.franja = HorarioAtencion.objects.create(sesion=self.sesion, dia_semana=0, hora_inicio=time(9),
                                                     hora_fin=time(18))
        self.feriado = ExcepcionHorario.objects.create(sesion=self.sesion, fecha=date(2026, 12, 25), motivo='Navidad')
        for parche in (mock.patch('core.funciones_menu.tiene_acceso', return_value=True),
                       mock.patch('core.funciones_menu.modulos_del_rol', return_value=[])):
            parche.start()
            self.addCleanup(parche.stop)

    def cliente(self, usuario):
        cliente = Client()
        cliente.force_login(usuario)
        return cliente

    def test_otro_usuario_no_puede_quitar_horarios_ni_excepciones_ajenas(self):
        intruso = self.cliente(self.intruso)
        for action, objeto in (('delete_horario', self.franja), ('delete_excepcion', self.feriado)):
            with self.subTest(action=action):
                r = intruso.post(HORARIOS, {'action': action, 'id': objeto.pk}, **AJAX).json()
                self.assertTrue(r['error'])
                self.assertEqual(r['message'], 'Sesión no encontrada.')
                objeto.refresh_from_db()
                self.assertTrue(objeto.status)

    def test_el_dueno_los_quita_con_borrado_logico_y_registro(self):
        from django.contrib.admin.models import DELETION, LogEntry
        dueno = self.cliente(self.dueno)
        for action, objeto in (('delete_horario', self.franja), ('delete_excepcion', self.feriado)):
            with self.subTest(action=action):
                r = dueno.post(HORARIOS, {'action': action, 'id': objeto.pk}, **AJAX).json()
                self.assertFalse(r['error'])
                objeto.refresh_from_db()
                self.assertFalse(objeto.status)
        self.assertEqual(LogEntry.objects.filter(user=self.dueno, action_flag=DELETION).count(), 2)
        r = dueno.post(HORARIOS, {'action': 'delete_horario', 'id': self.franja.pk}, **AJAX).json()
        self.assertTrue(r['error'])

    def test_volver_a_poner_la_misma_fecha_revive_la_excepcion_quitada(self):
        from whatsapp.models import ExcepcionHorario
        dueno = self.cliente(self.dueno)
        dueno.post(HORARIOS, {'action': 'delete_excepcion', 'id': self.feriado.pk}, **AJAX)
        r = dueno.post(HORARIOS, {'action': 'add_excepcion', 'sesion_id': self.sesion.pk, 'fecha': '2026-12-25',
                                  'abierto': 'false', 'motivo': 'Navidad'}, **AJAX).json()
        self.assertFalse(r['error'])
        self.assertTrue(ExcepcionHorario.objects.get(pk=self.feriado.pk).status)
