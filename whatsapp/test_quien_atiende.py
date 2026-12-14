"""Lote 6 del Asistente IA, «Motor en un camino»: el único lugar que decide (`funciones_atencion.quien_atiende`).

- Matriz modo de la cuenta × bot pausado × modo Sugerir × asistente con claves → motivo, pasos y saludo.
- El webhook deja la traza `quien_atiende` con el motivo, por WhatsApp QR (Baileys) y por Meta.
- El botón Bot, la reapertura de una «resuelta» y la reactivación por horas pasan por `devolver_al_bot`; el tope de
  consumo de la IA pasa por `pasar_a_humano` con los mismos parámetros de asignación de antes.
Las pruebas de caracterización de `test_motor_un_camino` fijan que el resultado para el cliente no cambió.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_quien_atiende
"""
import json
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.utils import timezone  # noqa: E402

from crm import topes_ia  # noqa: E402
from crm.funciones_asistente import poner_sugerir  # noqa: E402
from whatsapp import funciones_atencion as atencion  # noqa: E402
from whatsapp.models import (Contacto, ConversacionWhatsApp, MensajeWhatsApp, SesionWhatsApp,  # noqa: E402
                             TrazaMensajeIA)
from whatsapp.test_motor_un_camino import Base  # noqa: E402


class DecisionTest(Base):
    def decision(self, modo, pausado=False, sugerir=False, ia_activa=True):
        return atencion.quien_atiende(SimpleNamespace(modo_bot=modo), SimpleNamespace(ai_activo=not pausado),
                                      ia_activa, sugerir=sugerir)

    def test_matriz_de_la_decision(self):
        casos = [
            (('ninguno', False, False, True), ('cuenta_apagada', (), False)),
            (('ninguno', True, True, True), ('cuenta_apagada', (), False)),
            (('ia', True, False, True), ('pausado_por_asesor', (), False)),
            (('tradicional', True, True, True), ('pausado_por_asesor', (), False)),
            (('tradicional', False, False, True), ('menu', ('menu',), True)),
            (('tradicional', False, False, False), ('menu', ('menu',), True)),
            (('hibrido', False, False, True), ('menu_y_asistente', ('menu', 'asistente'), True)),
            (('hibrido', False, False, False), ('menu', ('menu',), True)),
            (('ia', False, False, True), ('asistente', ('asistente',), True)),
            (('ia', False, False, False), ('sin_asistente', (), True)),
            (('ia', False, True, True), ('asistente_borrador', ('asistente',), False)),
            (('hibrido', False, True, True), ('asistente_borrador', ('asistente',), False)),
            (('tradicional', False, True, True), ('asistente_borrador', ('asistente',), False)),
            (('tradicional', False, True, False), ('sin_asistente', (), False)),
        ]
        for (modo, pausado, sugerir, ia_activa), esperado in casos:
            with self.subTest(modo=modo, pausado=pausado, sugerir=sugerir, ia_activa=ia_activa):
                decision = self.decision(modo, pausado, sugerir, ia_activa)
                self.assertEqual((decision.motivo, decision.pasos, decision.saluda), esperado)
                self.assertIn(decision.motivo, atencion.POR_QUE)

    def test_el_webhook_deja_la_traza_con_el_motivo_en_qr_y_meta(self):
        for sesion in (self.qr, self.meta):
            for modo, sugerir, motivo in (('tradicional', False, 'menu'), ('hibrido', False, 'menu_y_asistente'),
                                          ('ia', False, 'asistente'), ('ia', True, 'asistente_borrador'),
                                          ('ninguno', False, 'cuenta_apagada')):
                with self.subTest(cuenta=sesion.proveedor, modo=modo, sugerir=sugerir):
                    self.ajustar(sesion, modo_bot=modo)
                    poner_sugerir(SesionWhatsApp.objects.get(pk=sesion.pk), sugerir)
                    numero = self.numero()
                    self.entrante(sesion, f'Q-{numero}', numero=numero)
                    conv = self.conversacion_de(sesion, numero)
                    trazas = TrazaMensajeIA.objects.filter(conversacion=conv, etapa='quien_atiende')
                    self.assertEqual(trazas.count(), 1)
                    detalle = json.loads(trazas.get().detalle)
                    self.assertEqual((detalle['motivo'], detalle['modo_bot'], detalle['sugerir']),
                                     (motivo, modo, sugerir))
                    self.assertEqual(detalle['por_que'], atencion.POR_QUE[motivo])

    def test_con_el_bot_pausado_la_traza_dice_que_atiende_un_asesor(self):
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                numero = self.numero()
                contacto = Contacto.objects.create(sesion=sesion, from_number=numero,
                                                   contacto_numero=numero.split('@')[0])
                conv = ConversacionWhatsApp.objects.create(contacto=contacto, ai_activo=False)
                self.entrante(sesion, f'P-{numero}', numero=numero)
                detalle = json.loads(TrazaMensajeIA.objects.get(conversacion=conv, etapa='quien_atiende').detalle)
                self.assertEqual((detalle['motivo'], detalle['ai_activo']), ('pausado_por_asesor', False))


class CaminosUnicosTest(Base):
    def en_manos_del_asesor(self, sesion):
        self.ajustar(sesion, modo_bot='tradicional', horas_reactivar_bot=12)
        self.asesor(sesion)
        numero = self.numero()
        self.entrante(sesion, f'A-{numero}', numero=numero)
        self.entrante(sesion, f'B-{numero}', texto='3', numero=numero)
        return self.conversacion_de(sesion, numero), numero

    def test_reabrir_y_las_horas_vuelven_al_bot_por_devolver_al_bot(self):
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                conv, numero = self.en_manos_del_asesor(sesion)
                ConversacionWhatsApp.objects.filter(pk=conv.pk).update(estado_atencion='resuelta')
                with mock.patch('whatsapp.procesar_mensaje.devolver_al_bot', wraps=atencion.devolver_al_bot) as espia:
                    self.entrante(sesion, f'C-{numero}', numero=numero)
                self.assertEqual(espia.call_count, 1)
                conv, numero = self.en_manos_del_asesor(sesion)
                MensajeWhatsApp.objects.filter(conversacion=conv).update(fecha=timezone.now() - timedelta(hours=13))
                with mock.patch('whatsapp.procesar_mensaje.devolver_al_bot', wraps=atencion.devolver_al_bot) as espia:
                    self.entrante(sesion, f'D-{numero}', numero=numero)
                self.assertEqual(espia.call_count, 1)
                self.assertEqual(self.estado(conv), (True, False))

    def test_devolver_al_bot_no_falla_si_no_se_puede_liberar_el_menu(self):
        conv, _numero = self.en_manos_del_asesor(self.qr)
        with mock.patch('crm.motor_flujo_chatbot.liberar_handoff', side_effect=RuntimeError('caída')):
            atencion.devolver_al_bot(conv)
        conv.refresh_from_db()
        self.assertTrue(conv.ai_activo)

    def test_el_tope_de_consumo_pasa_por_pasar_a_humano_y_asigna_como_antes(self):
        contacto = Contacto.objects.create(sesion=self.qr, from_number=self.numero(), contacto_numero='5939')
        conv = ConversacionWhatsApp.objects.create(contacto=contacto, ai_activo=True)
        corte = topes_ia.ResultadoTopes(True, 'tope_diario', topes_ia.TEXTOS['tope_diario'], 'dia-1', 60)
        with mock.patch('whatsapp.funciones_atencion.pasar_a_humano', wraps=atencion.pasar_a_humano) as espia, \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value=None) as asignar:
            topes_ia.pasar_a_humano(corte, conv, self.agente)
        asignar.assert_called_once_with(conv, motivo='tope_ia', pausar_ia=True)
        self.assertEqual(espia.call_args.kwargs['asignacion'], {'motivo': 'tope_ia'})
        conv.refresh_from_db()
        self.assertFalse(conv.ai_activo)
        detalle = json.loads(TrazaMensajeIA.objects.get(conversacion=conv, etapa='motor_flujo_pausado').detalle)
        self.assertEqual((detalle['accion'], detalle['motivo'], detalle['asesor']),
                         ('pasar_a_humano', 'tope_diario', None))
