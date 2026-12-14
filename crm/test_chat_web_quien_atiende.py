"""Lote 9 del Asistente IA (alternativa mínima, decisión del dueño): el chat web por la decisión única del lote 6.

- Cada mensaje del widget deja la traza `quien_atiende` como WhatsApp, con `canal: chat_web`; si la decisión no es
  «asistente» (pausado, borrador) lleva `aplicado: False` y la nota: el widget no tiene canal de salida.
- El visitante recibe lo mismo que antes, diga lo que diga la decisión (lo fija `test_chat_web_caracterizacion`).
- «El cliente escribió» solo con la conversación del lead: la que se crea en esa misma petición o la que se encuentra
  por el `session_id` guardado en `PerfilContacto.intereses_json`.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_chat_web_quien_atiende
"""
import json
from unittest import mock

from crm.funciones_asistente import poner_sugerir
from crm.test_chat_web_caracterizacion import RESPUESTA, Base
from whatsapp.funciones_atencion import NOTA_CHAT_WEB
from whatsapp.models import ConversacionWhatsApp, PerfilContacto, SesionWhatsApp, TrazaMensajeIA


class ChatWebQuienAtiendeTest(Base):
    def setUp(self):
        super().setUp()
        self.disparar = mock.patch('automatizacion.motor.disparar', return_value=0).start()
        self.addCleanup(mock.patch.stopall)

    def avisos(self):
        """Los «El cliente escribió» (registrar_lead también dispara «Se inició una conversación» por su señal)."""
        return [c for c in self.disparar.call_args_list if c.args[0] == 'mensaje_recibido']

    def traza(self):
        traza = TrazaMensajeIA.objects.filter(etapa='quien_atiende').latest('id')
        return traza, json.loads(traza.detalle)

    def lead(self):
        self.pedir('Mi correo es ana@example.com')
        self.disparar.reset_mock()
        return ConversacionWhatsApp.objects.get()

    def test_sin_lead_deja_la_traza_y_no_avisa_a_las_reglas(self):
        estado, datos = self.pedir()
        self.assertEqual((estado, datos['respuesta']), (200, RESPUESTA))
        traza, detalle = self.traza()
        self.assertEqual((traza.numero, traza.sesion_id, traza.conversacion_id), ('web:web-sesion-1', None, None))
        self.assertEqual((detalle['motivo'], detalle['canal'], detalle['aplicado']), ('asistente', 'chat_web', True))
        self.assertNotIn('nota', detalle)
        self.assertEqual(self.avisos(), [])

    def test_el_lead_nuevo_avisa_a_las_reglas_y_luego_se_encuentra_por_la_sesion(self):
        self.pedir('Soy Ana, mi correo es ana@example.com')
        conv = ConversacionWhatsApp.objects.get()
        self.assertEqual(PerfilContacto.objects.get().intereses_json['session_id'], 'web-sesion-1')
        (aviso,) = self.avisos()
        contexto = aviso.args[1]
        self.assertEqual((contexto['conversacion_id'], contexto['canal'], contexto['primer_mensaje']),
                         (conv.pk, 'chat_web', 'si'))
        self.assertEqual(aviso.kwargs['usuario'], self.dueno.pk)
        self.disparar.reset_mock()
        self.pedir('¿y para dos personas?')
        traza, detalle = self.traza()
        self.assertEqual((traza.conversacion_id, detalle['motivo']), (conv.pk, 'asistente'))
        (aviso,) = self.avisos()
        self.assertEqual((aviso.args[1]['conversacion_id'], aviso.args[1]['primer_mensaje'], aviso.args[1]['texto']),
                         (conv.pk, 'no', '¿y para dos personas?'))

    def test_con_telefono_tambien_se_encuentra_por_la_sesion(self):
        self.pedir('Mi número es 0991234567', session_id='web-sesion-2')
        conv = ConversacionWhatsApp.objects.get()
        self.assertNotEqual(conv.contacto.contacto_numero, 'web:web-sesion-2')
        self.disparar.reset_mock()
        self.pedir('gracias', session_id='web-sesion-2')
        self.assertEqual(self.traza()[0].conversacion_id, conv.pk)
        (aviso,) = self.avisos()
        self.assertEqual(aviso.args[1]['conversacion_id'], conv.pk)

    def test_pausado_o_sugerir_se_anotan_sin_aplicar_y_el_visitante_recibe_lo_mismo(self):
        conv = self.lead()
        ConversacionWhatsApp.objects.filter(pk=conv.pk).update(ai_activo=False)
        estado, datos = self.pedir('¿siguen ahí?')
        self.assertEqual((estado, datos['respuesta']), (200, RESPUESTA))
        _traza, detalle = self.traza()
        self.assertEqual((detalle['motivo'], detalle['aplicado'], detalle['nota']),
                         ('pausado_por_asesor', False, NOTA_CHAT_WEB))
        ConversacionWhatsApp.objects.filter(pk=conv.pk).update(ai_activo=True)
        poner_sugerir(SesionWhatsApp.objects.get(), True)
        estado, datos = self.pedir('otra pregunta')
        self.assertEqual((estado, datos['respuesta']), (200, RESPUESTA))
        self.assertEqual(self.traza()[1]['motivo'], 'asistente_borrador')
        self.assertEqual(self.traza()[1]['aplicado'], False)

    def test_si_la_decision_falla_el_visitante_igual_recibe_la_respuesta(self):
        with mock.patch('whatsapp.funciones_atencion.quien_atiende', side_effect=RuntimeError('caída')):
            estado, datos = self.pedir()
        self.assertEqual((estado, datos['respuesta']), (200, RESPUESTA))
        self.assertFalse(TrazaMensajeIA.objects.filter(etapa='quien_atiende').exists())
