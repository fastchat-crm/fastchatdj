"""Lote 9 del Asistente IA: caracterización del mensaje entrante del chat web (`crm/chat_widget.widget_mensaje_view`)
antes de pasarlo por el camino único del lote 6. Fija lo que ve el visitante y lo que queda en el panel:

- respuesta del asistente (200) con la sesión del widget, sin crear contacto si no dejó correo ni teléfono;
- con correo o teléfono, el lead entra al panel: cuenta «Cotizador Web», contacto, conversación y tarjeta del embudo;
- tope de consumo (503, pasa a un asesor sin conversación), sin claves (409), widget no autorizado (403), mensaje
  vacío (400).
No fija trazas internas: el lote 9 las agrega a propósito.

SQLite en memoria; la IA simulada:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_chat_web_caracterizacion
"""
import contextlib
import json
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import chat_widget, topes_ia  # noqa: E402
from crm.models import AgentesIA, PerfilNegocioIA  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.models import (Contacto, ConversacionEnPipeline, ConversacionWhatsApp, EtapaPipeline,  # noqa: E402
                             MensajeWhatsApp, PipelineVenta, SesionWhatsApp)
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402
from whatsapp.test_quien_atiende_lote0 import RedisFalso  # noqa: E402

RESPUESTA = 'Hola, el plan familiar cuesta 45 dólares al mes.'
TOKENS = {'entrada': 10, 'salida': 12, 'total': 22}


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create_user(username='dueno_web', password='x', is_staff=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.dueno, nombre_empresa='Seguros Andinos')
        cls.agente = AgentesIA.objects.create(perfil=cls.perfil, nombre='Lucía', descripcion='Cotizar seguros')
        cls.pipeline = PipelineVenta.objects.create(nombre='Ventas', es_default=True, usuario_creacion=cls.dueno)
        cls.etapa = EtapaPipeline.objects.create(pipeline=cls.pipeline, nombre='Nuevo Lead', orden=1)

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.clave = SimpleNamespace(id=1, proveedor='openai', modelo='gpt-4o-mini', descripcion='sk-falsa',
                                     perfil_id=self.perfil.pk, alias='Propia')
        self.procesar = mock.MagicMock(return_value=(RESPUESTA, TOKENS))
        for parche in (mock.patch.object(estado_compartido, '_conexion', return_value=RedisFalso()),
                       mock.patch.object(chat_widget, '_resolver_embed_key', return_value={'a': self.agente.pk}),
                       mock.patch.object(chat_widget, '_origen_permitido', return_value=True),
                       mock.patch('crm.topes_ia.claves_para', return_value=[self.clave]),
                       mock.patch('crm.topes_ia.evaluar_topes', return_value=topes_ia.SIN_CORTE),
                       mock.patch('crm.api_ia._proveedor_y_modelo', return_value=('openai', 'gpt-4o-mini')),
                       mock.patch('crm.ia_disponible.autorizar', return_value=contextlib.nullcontext()),
                       mock.patch('crm.api_ia._procesar_texto', self.procesar)):
            parche.start()
            self.addCleanup(parche.stop)

    def pedir(self, mensaje='¿Cuánto cuesta el plan familiar?', session_id='web-sesion-1', **extra):
        cuerpo = {'embed_key': 'clave-publica', 'mensaje': mensaje, 'session_id': session_id, **extra}
        peticion = RequestFactory().post('/chat-widget/api/mensaje/', json.dumps(cuerpo),
                                         content_type='application/json', REMOTE_ADDR='10.0.0.9')
        respuesta = chat_widget.widget_mensaje_view(peticion)
        return respuesta.status_code, json.loads(respuesta.content)


class RespuestaTest(Base):
    def test_el_asistente_responde_con_la_sesion_del_widget(self):
        estado, datos = self.pedir()
        self.assertEqual((estado, datos['ok'], datos['respuesta'], datos['session_id']),
                         (200, True, RESPUESTA, 'web-sesion-1'))
        self.assertEqual(datos['tokens'], TOKENS)
        args, kwargs = self.procesar.call_args
        self.assertEqual((args[0], args[1], args[5], kwargs['origen']),
                         ('¿Cuánto cuesta el plan familiar?', self.agente, 'web-sesion-1', 'widget'))

    def test_sin_correo_ni_telefono_no_entra_nada_al_panel(self):
        self.pedir()
        self.assertFalse(Contacto.objects.exists())
        self.assertFalse(ConversacionWhatsApp.objects.exists())
        self.assertFalse(MensajeWhatsApp.objects.exists())

    def test_con_correo_el_lead_entra_al_panel_y_el_visitante_recibe_la_respuesta(self):
        estado, datos = self.pedir('Soy Ana, mi correo es ana@example.com', lead_context={'nombre': 'Ana Torres'})
        self.assertEqual((estado, datos['respuesta']), (200, RESPUESTA))
        sesion = SesionWhatsApp.objects.get(session_id=f'web-cotizador-emp{self.perfil.pk}')
        self.assertEqual((sesion.nombre, sesion.usuario_id, sesion.agente_ia_id), ('Cotizador Web', self.dueno.pk,
                                                                                    self.agente.pk))
        contacto = Contacto.objects.get(sesion=sesion)
        self.assertEqual((contacto.contacto_numero, contacto.contacto_nombre), ('web:web-sesion-1', 'Ana Torres'))
        conv = ConversacionWhatsApp.objects.get(contacto=contacto)
        self.assertTrue(ConversacionEnPipeline.objects.filter(conversacion=conv, etapa=self.etapa).exists())
        self.assertFalse(MensajeWhatsApp.objects.exists())
        self.pedir('¿y para dos personas?')
        self.assertEqual(Contacto.objects.count(), 1)


class CortesTest(Base):
    def test_tope_de_consumo_503_y_pasa_a_un_asesor_sin_conversacion(self):
        corte = topes_ia.ResultadoTopes(True, 'tope_diario', topes_ia.TEXTOS['tope_diario'], 'dia-1', 60)
        with mock.patch('crm.topes_ia.evaluar_topes', return_value=corte), \
                mock.patch('crm.topes_ia.pasar_a_humano') as pasar:
            estado, datos = self.pedir()
        self.assertEqual((estado, datos['ok']), (503, False))
        pasar.assert_called_once_with(corte, None, self.agente)
        self.procesar.assert_not_called()

    def test_sin_claves_409(self):
        with mock.patch('crm.topes_ia.claves_para', return_value=[]), \
                mock.patch('crm.ia_disponible.usa_claves_sin_cuenta', return_value=False):
            estado, datos = self.pedir()
        self.assertEqual((estado, datos['ok']), (409, False))

    def test_widget_no_autorizado_y_mensaje_vacio(self):
        with mock.patch.object(chat_widget, '_resolver_embed_key', return_value=None):
            self.assertEqual(self.pedir()[0], 403)
        self.assertEqual(self.pedir(mensaje='   ')[0], 400)
        self.procesar.assert_not_called()
