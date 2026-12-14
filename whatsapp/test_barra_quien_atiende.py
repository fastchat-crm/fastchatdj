"""Lote 8 del Asistente IA: barra «Quién atiende y por qué» de la bandeja (`funciones_atencion.barra_quien_atiende`).

- Cada motivo de la decisión única del lote 6 (`quien_atiende`) da su texto y su acción: «Pausar asistente» cuando
  contesta algo automático, «Devolver al bot» cuando está pausado y ninguna cuando nadie automático puede contestar.
- «Pausar asistente» deja la conversación a quien lo pulsa si no tenía asesor (si tenía otro, no se le quita) y pausa
  por `pasar_a_humano`; «Devolver al bot» por `devolver_al_bot`, con log. La bandeja la refresca con
  `?action=quien-atiende`. El botón viejo «Bot ACTIVO / PAUSADO» ya no está en la cabecera. Igual con WhatsApp QR
  (Baileys), Meta e Instagram.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_barra_quien_atiende
"""
import json
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import Client  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm.funciones_asistente import poner_sugerir  # noqa: E402
from crm.models import EstadoFlujoChatbot  # noqa: E402
from seguridad import perfiles  # noqa: E402
from whatsapp import funciones_atencion as atencion  # noqa: E402
from whatsapp.models import (Contacto, ConversacionWhatsApp, HistorialAsignacion, SesionWhatsApp,  # noqa: E402
                             TrazaMensajeIA)
from whatsapp.test_motor_un_camino import Base  # noqa: E402

BANDEJA = '/conversaciones/whatsapp/abiertas/'
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}


class ConBarra(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.instagram = SesionWhatsApp.objects.create(nombre='@opticamirada', session_id='ig-l8', proveedor='instagram',
                                                      usuario=cls.dueno, estado='conectado', modo_bot='ia',
                                                      agente_ia=cls.agente)

    def setUp(self):
        super().setUp()
        self.cliente = Client()
        self.cliente.force_login(Usuario.objects.get(pk=self.dueno.pk))
        sesion = self.cliente.session
        sesion[perfiles.CLAVE_SESION] = perfiles.CLIENTE
        sesion.save()

    def conversacion(self, sesion, ai_activo=True):
        numero = self.numero()
        contacto = Contacto.objects.create(sesion=sesion, from_number=numero, contacto_numero=numero.split('@')[0])
        return ConversacionWhatsApp.objects.create(contacto=contacto, ai_activo=ai_activo)

    def barra(self, conv, usuario=None):
        conv = ConversacionWhatsApp.objects.get(pk=conv.pk)
        return atencion.barra_quien_atiende(conv, usuario)

    def pedir(self, conv, hacer):
        with mock.patch('whatsapp.view_conversaciones.log') as log:
            r = self.cliente.post(BANDEJA, {'action': 'quien-atiende', 'id': conv.pk, 'hacer': hacer}, **AJAX).json()
        return r, log


class TextosTest(ConBarra):
    def test_cada_motivo_da_su_texto_y_su_accion_en_qr_meta_e_instagram(self):
        casos = [
            ({'modo_bot': 'ia'}, False, True, ('asistente', 'Responde el Asistente', 'pausar', 'bot')),
            ({'modo_bot': 'ia'}, True, True, ('asistente_borrador', 'El Asistente prepara borradores: tú los envías',
                                              'pausar', 'bot')),
            ({'modo_bot': 'tradicional'}, False, True, ('menu', 'Menú del chat', 'pausar', 'bot')),
            ({'modo_bot': 'hibrido'}, False, True, ('menu_y_asistente', 'Menú del chat y Asistente', 'pausar', 'bot')),
            ({'modo_bot': 'ia'}, False, False, ('pausado_por_asesor', 'Pausado: sin asesor asignado', 'devolver',
                                                'humano')),
            ({'modo_bot': 'ia', 'agente_ia': None}, False, True,
             ('sin_asistente', 'Nadie responde automáticamente: la cuenta no tiene un Asistente listo', '', 'nadie')),
            ({'modo_bot': 'ninguno'}, False, True,
             ('cuenta_apagada', 'Nadie responde automáticamente: la cuenta tiene el Asistente apagado', '', 'nadie')),
        ]
        for sesion in (self.qr, self.meta, self.instagram):
            for campos, sugerir, ai_activo, esperado in casos:
                with self.subTest(cuenta=sesion.proveedor, motivo=esperado[0]):
                    SesionWhatsApp.objects.filter(pk=sesion.pk).update(**{'agente_ia': self.agente, **campos})
                    poner_sugerir(SesionWhatsApp.objects.get(pk=sesion.pk), sugerir)
                    barra = self.barra(self.conversacion(sesion, ai_activo))
                    self.assertEqual((barra['motivo'], barra['titulo'], barra['accion'], barra['tono']), esperado)
                    self.assertTrue(barra['detalle'])
                    self.assertEqual(bool(barra['accion_texto']), bool(barra['accion']))

    def test_pausada_con_asesor_dice_quien_la_atiende_segun_quien_mira(self):
        conv = self.conversacion(self.qr, ai_activo=False)
        ConversacionWhatsApp.objects.filter(pk=conv.pk).update(asignado_a=self.ana)
        self.assertEqual(self.barra(conv)['titulo'], 'Pausado: lo atiende Ana')
        self.assertEqual(self.barra(conv, Usuario.objects.get(pk=self.dueno.pk))['titulo'], 'Pausado: lo atiende Ana')
        self.assertEqual(self.barra(conv, self.ana)['titulo'], 'Pausado: lo atiendes tú')


class BotonTest(ConBarra):
    def test_pausar_sin_asignar_y_devolver_al_bot_en_qr_meta_e_instagram(self):
        for sesion in (self.qr, self.meta, self.instagram):
            with self.subTest(cuenta=sesion.proveedor):
                SesionWhatsApp.objects.filter(pk=sesion.pk).update(modo_bot='hibrido' if sesion != self.instagram
                                                                   else 'ia')
                conv = self.conversacion(sesion)
                EstadoFlujoChatbot.objects.create(conversacion=conv)
                r, log = self.pedir(conv, 'pausar')
                self.assertFalse(r['error'])
                self.assertEqual((r['quien_atiende']['motivo'], r['quien_atiende']['titulo'], r['ai_activo']),
                                 ('pausado_por_asesor', 'Pausado: lo atiendes tú', False))
                conv.refresh_from_db()
                self.assertEqual((conv.ai_activo, conv.asignado_a_id), (False, self.dueno.pk))
                self.assertIsNotNone(conv.fecha_asignacion)
                self.assertTrue(HistorialAsignacion.objects.filter(conversacion=conv, asignado_a=self.dueno,
                                                                   asignado_por=self.dueno).exists())
                self.assertTrue(EstadoFlujoChatbot.objects.get(conversacion=conv).en_handoff)
                detalle = json.loads(TrazaMensajeIA.objects.filter(conversacion=conv, etapa='motor_flujo_pausado')
                                     .latest('id').detalle)
                self.assertEqual((detalle['accion'], detalle['motivo'], detalle['asesor']),
                                 ('pasar_a_humano', 'bandeja', None))
                log.assert_called_once()
                r, _log = self.pedir(conv, 'pausar')
                self.assertTrue(r.get('error') if isinstance(r, dict) else r[0]['error'])
                r, log = self.pedir(conv, 'devolver')
                self.assertEqual((r['error'], r['ai_activo']), (False, True))
                conv.refresh_from_db()
                self.assertTrue(conv.ai_activo)
                self.assertFalse(EstadoFlujoChatbot.objects.get(conversacion=conv).en_handoff)
                log.assert_called_once()

    def test_si_ya_tiene_otro_asesor_no_se_lo_quita(self):
        for sesion in (self.qr, self.meta, self.instagram):
            with self.subTest(cuenta=sesion.proveedor):
                SesionWhatsApp.objects.filter(pk=sesion.pk).update(modo_bot='ia')
                conv = self.conversacion(sesion)
                ConversacionWhatsApp.objects.filter(pk=conv.pk).update(asignado_a=self.ana)
                r, _log = self.pedir(conv, 'pausar')
                self.assertEqual(r['quien_atiende']['titulo'], 'Pausado: lo atiende Ana')
                conv.refresh_from_db()
                self.assertEqual((conv.ai_activo, conv.asignado_a_id), (False, self.ana.pk))
                self.assertFalse(HistorialAsignacion.objects.filter(conversacion=conv).exists())

    def test_la_cabecera_ya_no_tiene_el_boton_viejo_del_bot(self):
        html = self.cliente.get(BANDEJA).content.decode()
        for viejo in ('id="btn-toggle-bot"', 'id="bot-toggle-container"', 'id="bot-estado-label"', 'onclick="toggleBot()"'):
            self.assertNotIn(viejo, html)
        self.assertIn("if (!sinRefrescarBarra && window.quienAtiende) { window.quienAtiende.refrescar(); }", html)
        self.assertIn("if (!conversacionActiva || !document.getElementById('btn-toggle-bot')) return;", html)

    def test_la_bandeja_refresca_la_barra_y_la_muestra_arriba_del_hilo(self):
        conv = self.conversacion(self.meta)
        datos = self.cliente.get(BANDEJA, {'action': 'quien-atiende', 'pk': conv.pk}, **AJAX).json()
        self.assertEqual((datos['result'], datos['quien_atiende']['motivo']), (True, 'menu'))
        html = self.cliente.get(BANDEJA).content.decode()
        self.assertLess(html.index('id="quien-atiende"'), html.index('id="chat-messages"'))
        self.assertIn('/static/js/whatsapp/quien_atiende.js', html)
        ajeno = Usuario.objects.create_user(username='ajeno_l8', password='x', is_staff=True)
        otra = SesionWhatsApp.objects.create(nombre='Ajena', numero='593990008888', session_id='l8-ajena',
                                             proveedor='baileys', usuario=ajeno, estado='conectado', modo_bot='ia')
        conv_ajena = self.conversacion(otra)
        r, _log = self.pedir(conv_ajena, 'pausar')
        self.assertTrue(r.get('error') if isinstance(r, dict) else r[0]['error'])
        conv_ajena.refresh_from_db()
        self.assertTrue(conv_ajena.ai_activo)
