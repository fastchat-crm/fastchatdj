"""Lote 6 del Asistente IA, «Motor en un camino»: pruebas de caracterización.

Fijan lo que hace hoy el mensaje entrante en cada camino, por WhatsApp QR (Baileys) y por Meta, para que el cambio
del motor a un solo lugar que decide (menú → asistente → asesor) no cambie nada que el dueño use:

- matriz modo de la cuenta × bot pausado × modo Sugerir: qué sale al cliente (saludo, menú, respuesta del asistente)
  y qué queda (borrador);
- con un menú en curso: opción válida, texto que no es opción (tradicional e híbrido);
- paso «Pasar a un asesor» del menú con asesor y sin asesores; botón Bot de la bandeja; reapertura de una «resuelta»;
  reactivación por horas; tope de consumo de la IA con asesor y sin asesores; eco de la app en Meta (coexistencia).
Los grupos, el título de 24 caracteres en Meta, la pausa por respuesta desde el teléfono y la acción del asistente
ya los fijan `test_quien_atiende_lote0`, `test_respuesta_desde_telefono` y `crm.test_asistente_acciones`.

SQLite en memoria, Redis falso, la IA y los envíos simulados:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_motor_un_camino
"""
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client  # noqa: E402
from django.utils import timezone  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import topes_ia  # noqa: E402
from crm.funciones_asistente import poner_sugerir  # noqa: E402
from crm.models import (AgentesIA, ConexionNodoChatbot, EstadoFlujoChatbot, OpcionDepartamentoChatBot,  # noqa: E402
                        PerfilNegocioIA)
from seguridad import perfiles  # noqa: E402
from whatsapp import meta_webhook_view as meta_mod  # noqa: E402
from whatsapp import procesar_mensaje as pm  # noqa: E402
from whatsapp.funciones_atencion import borrador_asistente  # noqa: E402
from whatsapp.models import (ConversacionWhatsApp, MensajeWhatsApp, PerfilSesionWhatsApp,  # noqa: E402
                             SesionWhatsApp, TrazaMensajeIA)
from whatsapp.test_quien_atiende_lote0 import MENU, RESPUESTA_2, SALUDO  # noqa: E402
from whatsapp.test_quien_atiende_lote0 import Base as BaseLote0  # noqa: E402

RESPUESTA_IA = 'Los lentes con filtro azul cuestan 45 dólares.'
OPCION_ASESOR = 'Hablar con un asesor humano'
MENSAJE_HANDOFF = 'Te paso con un asesor.'
BANDEJA = '/conversaciones/whatsapp/abiertas/'
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
CLAVE = SimpleNamespace(id=1, proveedor='openai', descripcion='clave-falsa', modelo='', base_url='')


class ConsultorFalso:
    def __init__(self, **kwargs):
        self.model_name = 'modelo-falso'
        self.desglose_prompt = None

    def consultar(self, texto, descripcion):
        return SimpleNamespace(respuesta=RESPUESTA_IA, tokens_total=0, tokens_entrada=0, tokens_salida=0,
                               fin_detectado=False)

    consultar_con_listas = consultar


class Base(BaseLote0):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Usuario.objects.filter(pk=cls.dueno.pk).update(is_superuser=True)
        cls.ana = Usuario.objects.create_user(username='ana_mc', password='x', first_name='Ana', is_staff=True)
        perfil = PerfilNegocioIA.objects.create(usuario=cls.dueno, nombre_empresa='Óptica Mirada')
        cls.agente = AgentesIA.objects.create(perfil=perfil, nombre='Sofía', descripcion='Vender lentes',
                                              humanizar_timing=False)
        config = dict(cls.menu.config)
        config['opciones'] = config['opciones'] + [{'etiqueta': OPCION_ASESOR, 'valor': 'asesor', 'salida': 'c'}]
        OpcionDepartamentoChatBot.objects.filter(pk=cls.menu.pk).update(config=config)
        handoff = OpcionDepartamentoChatBot.objects.create(departamento=cls.depto, nombre='Asesor', tipo_nodo='handoff',
                                                           respuesta=MENSAJE_HANDOFF)
        ConexionNodoChatbot.objects.create(nodo_origen=cls.menu, nodo_destino=handoff, etiqueta='c')
        for sesion in (cls.qr, cls.meta):
            SesionWhatsApp.objects.filter(pk=sesion.pk).update(agente_ia=cls.agente)

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        super().setUp()
        for parche in (mock.patch('crm.topes_ia.tiene_claves', return_value=True),
                       mock.patch('crm.ia_disponible.permitir_mensajes', return_value=(None, None)),
                       mock.patch('crm.topes_ia.claves_o_corte', return_value=([CLAVE], topes_ia.SIN_CORTE)),
                       mock.patch('agents_ai.agente_consultor.AgenteConsultor', ConsultorFalso),
                       mock.patch('crm.topes_ia._avisar_admin')):
            parche.start()
            self.addCleanup(parche.stop)
        self.addCleanup(mock.patch.stopall)
        self.numeros = 0

    def numero(self):
        self.numeros += 1
        return f'59398{self.numeros:07d}@s.whatsapp.net'

    def entrante(self, sesion, mid, texto='hola', numero=None, mensaje=None, al_confirmar=False):
        """`al_confirmar`: corre también lo que el webhook deja para después del commit (el texto de espera del
        tope de consumo), cada cosa por separado como en producción."""
        sesion = SesionWhatsApp.objects.get(pk=sesion.pk)
        evento = {'id': mid, 'from': numero, 'pushName': 'Cliente', 'message': mensaje or {'conversation': texto}}
        canal = mock.Mock(group_send=mock.AsyncMock())
        with self.captureOnCommitCallbacks() as pendientes:
            respuesta = pm.process_incoming_message(sesion, evento, canal)
        if al_confirmar:
            for pendiente in pendientes:
                try:
                    pendiente()
                except TypeError:
                    pass
        return respuesta

    def salio(self):
        """Lo que salió al cliente desde la última vez: (textos, menús con botones)."""
        textos, botones = list(self.servicio.textos), list(self.servicio.botones)
        self.servicio.textos.clear()
        self.servicio.botones.clear()
        return textos, botones

    def vio_menu(self, sesion, textos, botones):
        if sesion.proveedor == 'meta':
            return any(cuerpo == MENU for cuerpo, _titulos in botones)
        return any(MENU in texto for texto in textos)

    def estado(self, conv):
        conv.refresh_from_db()
        flujo = EstadoFlujoChatbot.objects.filter(conversacion=conv).first()
        return conv.ai_activo, (flujo.en_handoff if flujo else None)

    def asesor(self, sesion):
        PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=self.ana, rol='asesor')

    def etapas_de(self, conv):
        return set(TrazaMensajeIA.objects.filter(conversacion=conv).values_list('etapa', flat=True))


class MatrizPrimerMensaje(Base):
    """Primer mensaje de un cliente nuevo: qué sale y qué queda, por cuenta, modo, pausa y Sugerir."""

    def esperado(self, modo, pausado, sugerir):
        if modo == 'ninguno' or pausado:
            return {'saludo': False, 'menu': False, 'asistente': False, 'borrador': False}
        if sugerir:
            return {'saludo': False, 'menu': False, 'asistente': False, 'borrador': True}
        return {'saludo': True, 'menu': modo in ('tradicional', 'hibrido'), 'asistente': modo == 'ia',
                'borrador': False}

    def test_matriz_modo_pausa_y_sugerir_en_qr_y_meta(self):
        from whatsapp.models import Contacto
        for sesion in (self.qr, self.meta):
            for modo in ('ninguno', 'tradicional', 'hibrido', 'ia'):
                for pausado in (False, True):
                    for sugerir in (False, True):
                        with self.subTest(cuenta=sesion.proveedor, modo=modo, pausado=pausado, sugerir=sugerir):
                            self.ajustar(sesion, modo_bot=modo)
                            poner_sugerir(SesionWhatsApp.objects.get(pk=sesion.pk), sugerir)
                            numero = self.numero()
                            if pausado:
                                contacto = Contacto.objects.create(sesion=sesion, from_number=numero,
                                                                   contacto_numero=numero.split('@')[0])
                                ConversacionWhatsApp.objects.create(contacto=contacto, ai_activo=False)
                            self.entrante(sesion, f'M-{numero}', texto='hola', numero=numero)
                            conv = self.conversacion_de(sesion, numero)
                            textos, botones = self.salio()
                            obtenido = {'saludo': SALUDO in textos, 'menu': self.vio_menu(sesion, textos, botones),
                                        'asistente': RESPUESTA_IA in textos,
                                        'borrador': borrador_asistente(conv) == RESPUESTA_IA}
                            self.assertEqual(obtenido, self.esperado(modo, pausado, sugerir))
                            etapas = self.etapas_de(conv)
                            if modo == 'ninguno':
                                self.assertIn('modo_bot_ninguno', etapas)
                            elif pausado:
                                self.assertIn('motor_flujo_pausado', etapas)
                            elif modo in ('tradicional', 'hibrido') and not sugerir:
                                self.assertIn('motor_flujo', etapas)
                            else:
                                self.assertIn('agente_asignado', etapas)
                            self.assertFalse(MensajeWhatsApp.objects.filter(conversacion=conv, ia_generado=True,
                                                                            mensaje=RESPUESTA_IA)
                                             .exists() != (obtenido['asistente']))

    def test_modo_ia_sin_asistente_solo_saluda_en_qr_y_meta(self):
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                SesionWhatsApp.objects.filter(pk=sesion.pk).update(modo_bot='ia', agente_ia=None)
                numero = self.numero()
                self.entrante(sesion, f'S-{numero}', numero=numero)
                self.assertEqual(self.salio(), ([SALUDO], []))


class MenuEnCurso(Base):
    def test_opcion_valida_responde_el_paso_en_qr_y_meta(self):
        for sesion in (self.qr, self.meta):
            for modo in ('tradicional', 'hibrido'):
                with self.subTest(cuenta=sesion.proveedor, modo=modo):
                    self.ajustar(sesion, modo_bot=modo)
                    numero = self.numero()
                    self.entrante(sesion, f'A-{numero}', numero=numero)
                    self.salio()
                    self.entrante(sesion, f'B-{numero}', texto='2', numero=numero)
                    textos, botones = self.salio()
                    self.assertIn(RESPUESTA_2, textos)
                    self.assertNotIn(RESPUESTA_IA, textos)

    def test_texto_que_no_es_opcion(self):
        """Tradicional: vuelve a mostrar el menú y no contesta el asistente. Híbrido: igual, el menú en curso manda."""
        for sesion in (self.qr, self.meta):
            for modo in ('tradicional', 'hibrido'):
                with self.subTest(cuenta=sesion.proveedor, modo=modo):
                    self.ajustar(sesion, modo_bot=modo)
                    numero = self.numero()
                    self.entrante(sesion, f'A-{numero}', numero=numero)
                    self.salio()
                    self.entrante(sesion, f'B-{numero}', texto='¿cuánto cuestan los lentes?', numero=numero)
                    textos, botones = self.salio()
                    self.assertTrue(self.vio_menu(sesion, textos, botones), (textos, botones))
                    self.assertNotIn(RESPUESTA_IA, textos)


class PasoPasarAUnAsesor(Base):
    def elegir_asesor(self, sesion):
        self.ajustar(sesion, modo_bot='tradicional')
        numero = self.numero()
        self.entrante(sesion, f'A-{numero}', numero=numero)
        self.salio()
        self.entrante(sesion, f'B-{numero}', texto='3', numero=numero)
        return self.conversacion_de(sesion, numero), numero

    def test_con_asesor_asigna_pausa_y_el_menu_queda_en_manos_del_asesor(self):
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                self.asesor(sesion)
                conv, numero = self.elegir_asesor(sesion)
                textos, _botones = self.salio()
                self.assertIn(MENSAJE_HANDOFF, textos)
                conv.refresh_from_db()
                self.assertEqual(conv.asignado_a_id, self.ana.pk)
                self.assertEqual(self.estado(conv), (False, True))
                self.entrante(sesion, f'C-{numero}', texto='¿hola?', numero=numero)
                self.assertEqual(self.salio(), ([], []))
                self.assertIn('motor_flujo_pausado', self.etapas_de(conv))

    def test_sin_asesores_avisa_y_el_bot_sigue(self):
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                conv, _numero = self.elegir_asesor(sesion)
                textos, _botones = self.salio()
                self.assertNotIn(MENSAJE_HANDOFF, textos)
                self.assertTrue(textos, 'sin asesores el cliente recibe un aviso')
                conv.refresh_from_db()
                self.assertIsNone(conv.asignado_a_id)
                self.assertEqual(self.estado(conv)[0], True)
                self.assertNotEqual(self.estado(conv)[1], True)


class VolverAlBot(Base):
    def en_manos_del_asesor(self, sesion):
        self.ajustar(sesion, modo_bot='tradicional')
        self.asesor(sesion)
        numero = self.numero()
        self.entrante(sesion, f'A-{numero}', numero=numero)
        self.entrante(sesion, f'B-{numero}', texto='3', numero=numero)
        self.salio()
        conv = self.conversacion_de(sesion, numero)
        self.assertEqual(self.estado(conv), (False, True))
        return conv, numero

    def test_boton_bot_devuelve_al_bot_y_el_menu_empieza_de_nuevo(self):
        cliente = Client()
        cliente.force_login(Usuario.objects.get(pk=self.dueno.pk))
        sesion_http = cliente.session
        sesion_http[perfiles.CLAVE_SESION] = perfiles.CLIENTE
        sesion_http.save()
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                conv, numero = self.en_manos_del_asesor(sesion)
                with mock.patch('whatsapp.view_conversaciones.log'):
                    r = cliente.post(BANDEJA, {'action': 'toggle-bot', 'id': conv.pk}, **AJAX).json()
                self.assertEqual((r['error'], r['ai_activo']), (False, True))
                self.assertEqual(self.estado(conv), (True, False))
                self.entrante(sesion, f'C-{numero}', texto='hola', numero=numero)
                textos, botones = self.salio()
                self.assertTrue(self.vio_menu(sesion, textos, botones))
                with mock.patch('whatsapp.view_conversaciones.log'):
                    r = cliente.post(BANDEJA, {'action': 'toggle-bot', 'id': conv.pk}, **AJAX).json()
                self.assertEqual(r['ai_activo'], False)
                conv.refresh_from_db()
                self.assertFalse(conv.ai_activo)

    def test_reabrir_una_resuelta_devuelve_al_bot(self):
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                conv, numero = self.en_manos_del_asesor(sesion)
                ConversacionWhatsApp.objects.filter(pk=conv.pk).update(estado_atencion='resuelta')
                self.entrante(sesion, f'C-{numero}', texto='hola otra vez', numero=numero)
                conv.refresh_from_db()
                self.assertEqual(conv.estado_atencion, 'abierta')
                self.assertEqual(self.estado(conv), (True, False))
                textos, botones = self.salio()
                self.assertTrue(self.vio_menu(sesion, textos, botones))

    def test_horas_sin_mensajes_devuelven_al_bot(self):
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                self.ajustar(sesion, horas_reactivar_bot=12)
                conv, numero = self.en_manos_del_asesor(sesion)
                MensajeWhatsApp.objects.filter(conversacion=conv).update(fecha=timezone.now() - timedelta(hours=13))
                self.entrante(sesion, f'C-{numero}', texto='hola de nuevo', numero=numero)
                self.assertEqual(self.estado(conv), (True, False))
                textos, botones = self.salio()
                self.assertTrue(self.vio_menu(sesion, textos, botones))
                self.assertTrue(TrazaMensajeIA.objects.filter(conversacion=conv,
                                                              detalle__contains='bot_reactivado_por_inactividad')
                                .exists())

    def test_antes_de_las_horas_sigue_con_el_asesor(self):
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                self.ajustar(sesion, horas_reactivar_bot=12)
                conv, numero = self.en_manos_del_asesor(sesion)
                self.entrante(sesion, f'C-{numero}', texto='¿sigues ahí?', numero=numero)
                self.assertEqual(self.estado(conv), (False, True))
                self.assertEqual(self.salio(), ([], []))


class TopeDeConsumo(Base):
    def cortar(self):
        corte = topes_ia.ResultadoTopes(True, 'tope_diario', topes_ia.TEXTOS['tope_diario'], 'dia-1', 60)
        mock.patch('crm.topes_ia.claves_o_corte', side_effect=lambda agente, conv: (
            topes_ia.pasar_a_humano(corte, conv, agente), ([], corte))[1]).start()

    def test_con_asesor_pasa_al_asesor_y_pausa(self):
        self.cortar()
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                self.ajustar(sesion, modo_bot='ia')
                self.asesor(sesion)
                numero = self.numero()
                self.entrante(sesion, f'T-{numero}', texto='¿precio?', numero=numero, al_confirmar=True)
                conv = self.conversacion_de(sesion, numero)
                textos, _botones = self.salio()
                self.assertNotIn(RESPUESTA_IA, textos)
                self.assertNotIn(topes_ia.TEXTO_ESPERA, textos)
                self.assertEqual((conv.asignado_a_id, conv.ai_activo), (self.ana.pk, False))
                self.assertEqual(self.estado(conv)[1], None)

    def test_sin_asesores_pausa_y_avisa_al_cliente_que_espere(self):
        self.cortar()
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                self.ajustar(sesion, modo_bot='ia')
                numero = self.numero()
                self.entrante(sesion, f'T-{numero}', texto='¿precio?', numero=numero, al_confirmar=True)
                conv = self.conversacion_de(sesion, numero)
                textos, _botones = self.salio()
                self.assertIn(topes_ia.TEXTO_ESPERA, textos)
                self.assertNotIn(RESPUESTA_IA, textos)
                self.assertEqual((conv.asignado_a_id, conv.ai_activo), (None, False))


class EcoDeLaAppMeta(Base):
    def test_el_eco_pausa_y_el_cliente_que_escribe_despues_no_recibe_nada_automatico(self):
        self.ajustar(self.meta, modo_bot='tradicional')
        numero = self.numero()
        self.entrante(self.meta, f'A-{numero}', numero=numero)
        self.salio()
        valor = {'message_echoes': [{'id': 'wamid.APP-1', 'to': numero.split('@')[0], 'type': 'text',
                                     'text': {'body': 'Te escribo desde la app'}}]}
        with mock.patch.object(meta_mod, 'get_channel_layer', return_value=mock.Mock()):
            meta_mod._procesar_eco_smb(valor, SesionWhatsApp.objects.get(pk=self.meta.pk))
        conv = self.conversacion_de(self.meta, numero)
        self.assertEqual(self.estado(conv), (False, True))
        self.entrante(self.meta, f'B-{numero}', texto='¿y el precio?', numero=numero)
        self.assertEqual(self.salio(), ([], []))
