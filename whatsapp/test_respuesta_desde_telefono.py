"""Lote QR-1: el asesor contesta desde el teléfono y el bot se pausa (`whatsapp/funciones_atencion.py`).

- QR (Baileys): el saliente con `origen='telefono'` pausa; con `origen='plataforma'` o sin `origen` (Node viejo) no.
- Meta en coexistencia: el eco `smb_message_echoes` (lo escrito en la app) pausa.
- La pausa deja `en_handoff` en el menú en curso y una sola traza con el motivo; `horas_reactivar_bot` lo devuelve
  al bot.

SQLite en memoria, Redis falso y envíos simulados (ni Node ni Graph):

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_respuesta_desde_telefono
"""
import json
import os
from datetime import timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import TestCase  # noqa: E402
from django.utils import timezone  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import motor_flujo_chatbot as motor_mod  # noqa: E402
from crm.models import DepartamentoChatBot, EstadoFlujoChatbot  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp import meta_webhook_view as meta_mod  # noqa: E402
from whatsapp import procesar_mensaje as pm  # noqa: E402
from whatsapp import webhook_baileys_view as baileys_mod  # noqa: E402
from whatsapp.funciones_atencion import MOTIVO_TELEFONO  # noqa: E402
from whatsapp.models import Contacto, ConversacionWhatsApp, MensajeWhatsApp, SesionWhatsApp, TrazaMensajeIA  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402
from whatsapp.test_quien_atiende_lote0 import RedisFalso, Servicio  # noqa: E402

NUMERO = '593990000321@s.whatsapp.net'


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create_user(username='dueno_tel', password='x', is_staff=True)
        cls.qr = SesionWhatsApp.objects.create(nombre='QR Ventas', numero='593990000010', session_id='uuid-tel-qr',
                                               proveedor='baileys', usuario=cls.dueno, estado='conectado',
                                               modo_bot='tradicional', horas_reactivar_bot=12)
        cls.meta = SesionWhatsApp.objects.create(nombre='Meta Ventas', numero='593990000020', session_id='uuid-tel-meta',
                                                 proveedor='meta', usuario=cls.dueno, estado='conectado',
                                                 modo_bot='tradicional', horas_reactivar_bot=12)
        cls.depto = DepartamentoChatBot.objects.create(nombre='Ventas')

    def setUp(self):
        self.servicio = Servicio()
        self.redis = RedisFalso()
        for parche in (mock.patch.object(estado_compartido, '_conexion', return_value=self.redis),
                       mock.patch('whatsapp.services.get_whatsapp_service', return_value=self.servicio),
                       mock.patch.object(pm, 'get_whatsapp_service', return_value=self.servicio),
                       mock.patch('crm.helpers_asignacion.notificar_agente_asignado'),
                       mock.patch('automatizacion.motor.disparar'),
                       mock.patch.object(motor_mod._time, 'sleep')):
            parche.start()
            self.addCleanup(parche.stop)

    def conversacion(self, sesion, con_menu=True, numero=NUMERO):
        contacto = Contacto.objects.create(sesion=sesion, from_number=numero, contacto_numero=numero.split('@')[0])
        conv = ConversacionWhatsApp.objects.create(contacto=contacto, ai_activo=True, bienvenida_enviado=True)
        MensajeWhatsApp.objects.create(conversacion=conv, remitente=numero, mensaje='hola', fecha=timezone.now())
        if con_menu:
            EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=self.depto)
        return conv

    def saliente_qr(self, conv, mid, **extra):
        """El evento de Node con el mensaje propio (fromMe), como lo enruta `webhook_handler` (sin conversacion_id:
        lo escrito en el teléfono no lo trae)."""
        evento = {'id': mid, 'from': conv.contacto.from_number, 'fromMe': True,
                  'message': {'conversation': 'Hola, soy Ana'}, **extra}
        canal = mock.Mock(group_send=mock.AsyncMock())
        baileys_mod.process_sent_message(SesionWhatsApp.objects.get(pk=self.qr.pk), evento, canal)

    def eco_meta(self, mid):
        valor = {'message_echoes': [{'id': mid, 'to': NUMERO.split('@')[0], 'type': 'text',
                                     'text': {'body': 'Te escribo desde la app'}}]}
        with mock.patch.object(meta_mod, 'get_channel_layer', return_value=mock.Mock()):
            meta_mod._procesar_eco_smb(valor, SesionWhatsApp.objects.get(pk=self.meta.pk))

    def trazas_de_pausa(self, conv):
        return [json.loads(t.detalle) for t in TrazaMensajeIA.objects.filter(conversacion=conv,
                                                                             etapa='motor_flujo_pausado')]

    def estado(self, conv):
        conv.refresh_from_db()
        flujo = EstadoFlujoChatbot.objects.filter(conversacion=conv).first()
        return conv.ai_activo, (flujo.en_handoff if flujo else None)


class RespuestaDesdeElTelefonoQR(Base):
    def test_telefono_pausa_el_bot_y_marca_el_menu_en_manos_del_asesor(self):
        conv = self.conversacion(self.qr)
        self.saliente_qr(conv, 'TEL-1', origen='telefono')
        self.assertEqual(self.estado(conv), (False, True))
        self.assertTrue(MensajeWhatsApp.objects.filter(conversacion=conv, mensaje_id_externo='TEL-1').exists())
        self.assertEqual(self.trazas_de_pausa(conv),
                         [{'accion': 'bot_pausado_por_telefono', 'motivo': MOTIVO_TELEFONO}])

    def test_un_segundo_mensaje_del_telefono_no_repite_la_traza(self):
        conv = self.conversacion(self.qr)
        self.saliente_qr(conv, 'TEL-1', origen='telefono')
        self.saliente_qr(conv, 'TEL-2', origen='telefono')
        self.assertEqual(len(self.trazas_de_pausa(conv)), 1)

    def test_plataforma_o_node_viejo_sin_origen_no_pausan(self):
        for i, (mid, extra) in enumerate((('API-1', {'origen': 'plataforma'}), ('VIEJO-1', {}))):
            with self.subTest(mid=mid):
                conv = self.conversacion(self.qr, numero=f'59399000033{i}@s.whatsapp.net')
                self.saliente_qr(conv, mid, **extra)
                self.assertEqual(self.estado(conv), (True, False))
                self.assertEqual(self.trazas_de_pausa(conv), [])

    def test_el_eco_de_un_mensaje_ya_guardado_no_pausa(self):
        conv = self.conversacion(self.qr)
        MensajeWhatsApp.objects.create(conversacion=conv, remitente=self.qr.numero, mensaje='del bot',
                                       mensaje_id_externo='BOT-1', fecha=timezone.now())
        self.saliente_qr(conv, 'BOT-1', origen='telefono')
        self.assertEqual(self.estado(conv), (True, False))

    def test_sin_menu_en_curso_solo_pausa(self):
        conv = self.conversacion(self.qr, con_menu=False)
        self.saliente_qr(conv, 'TEL-1', origen='telefono')
        self.assertEqual(self.estado(conv), (False, None))


class VueltaAlBot(Base):
    def entrante(self, texto, mid):
        evento = {'id': mid, 'from': NUMERO, 'pushName': 'Cliente', 'message': {'conversation': texto}}
        return pm.process_incoming_message(SesionWhatsApp.objects.get(pk=self.qr.pk), evento, mock.Mock())

    def test_el_cliente_escribe_enseguida_y_nadie_automatico_contesta(self):
        conv = self.conversacion(self.qr)
        self.saliente_qr(conv, 'TEL-1', origen='telefono')
        self.entrante('¿y el precio?', 'IN-1')
        self.assertEqual(self.servicio.textos, [])
        self.assertEqual(self.estado(conv), (False, True))

    def test_tras_horas_reactivar_bot_vuelve_al_bot_y_libera_el_menu(self):
        conv = self.conversacion(self.qr)
        self.saliente_qr(conv, 'TEL-1', origen='telefono')
        MensajeWhatsApp.objects.filter(conversacion=conv).update(fecha=timezone.now() - timedelta(hours=13))
        self.entrante('hola de nuevo', 'IN-2')
        conv.refresh_from_db()
        self.assertTrue(conv.ai_activo)
        self.assertFalse(EstadoFlujoChatbot.objects.get(conversacion=conv).en_handoff)
        self.assertTrue(TrazaMensajeIA.objects.filter(conversacion=conv, detalle__contains='bot_reactivado_por_inactividad')
                        .exists())


class EcoDeLaAppMeta(Base):
    def test_el_eco_de_la_app_pausa_una_sola_vez(self):
        conv = self.conversacion(self.meta)
        self.eco_meta('wamid.APP1')
        self.eco_meta('wamid.APP2')
        self.assertEqual(self.estado(conv), (False, True))
        self.assertEqual(MensajeWhatsApp.objects.filter(conversacion=conv, mensaje_id_externo__startswith='wamid.APP')
                         .count(), 2)
        self.assertEqual(len(self.trazas_de_pausa(conv)), 1)
