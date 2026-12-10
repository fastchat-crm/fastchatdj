"""Acuses de Instagram y Messenger en el chat (`funciones_acuses_sociales`) y estado del mensaje recién enviado.

Un mensaje del asesor que Meta aceptó queda `enviado` (un check), no sin estado (reloj). Los acuses del webhook
(`read` con `mid` de Instagram, `read`/`delivery` con `watermark` de Messenger) lo avanzan a entregado o leído, sin
bajar de estado, sin tocar fallidos ni envíos inciertos, y avisan al chat por WebSocket. Base en memoria, datos
inventados, Meta y la capa de canales simulados:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_acuses_sociales
"""
import json
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import RequestFactory, SimpleTestCase  # noqa: E402

from whatsapp import test_bandeja_pausadas as base  # noqa: E402
from whatsapp.funciones_acuses_sociales import aplicar_acuse_social, es_acuse_social  # noqa: E402

INSTAGRAM = '/conversaciones/instagram/abiertas/'
CLIENTE_IG = '1876000000000001'
CLIENTE_FB = '2760000000000002'
PAGINA = 'pagina-inventada'


def _ms(fecha):
    return int(fecha.timestamp() * 1000)


class AcusesSocialesTest(base.ConDatos):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from whatsapp.models import MensajeWhatsApp, SesionWhatsApp
        cls.messenger = SesionWhatsApp.objects.create(
            nombre='Pagina inventada', numero=PAGINA, proveedor='messenger', usuario=cls.duena,
            estado='conectado', activo=True, session_id='messenger-pagina', modo_bot='ninguno')
        cls.conv_ig = cls.conversacion(cls.instagram, f'{CLIENTE_IG}@s.whatsapp.net', 'cliente.ig', horas=1,
                                       canal='instagram')
        cls.conv_fb = cls.conversacion(cls.messenger, f'{CLIENTE_FB}@s.whatsapp.net', 'Cliente FB', horas=1,
                                       canal='messenger')

        def saliente(conv, sesion, texto, minutos, estado, mid=None):
            return MensajeWhatsApp.objects.create(
                conversacion=conv, remitente=sesion.numero, mensaje=texto, leido=True, estado_envio=estado,
                fecha=cls.ahora - timedelta(minutes=minutos), mensaje_id_externo=mid)

        cls.ig_sin_estado = saliente(cls.conv_ig, cls.instagram, 'Hola', 10, '', 'mid.ig.1')
        cls.ig_enviado = saliente(cls.conv_ig, cls.instagram, 'Te cuento', 8, 'enviado')
        cls.ig_leido_por_mid = saliente(cls.conv_ig, cls.instagram, '555', 6, 'enviado', 'mid.ig.3')
        cls.ig_posterior = saliente(cls.conv_ig, cls.instagram, 'Otro', 2, 'enviado', 'mid.ig.4')
        cls.ig_fallido = saliente(cls.conv_ig, cls.instagram, 'No salio', 9, 'fallido')
        cls.ig_incierto = saliente(cls.conv_ig, cls.instagram, 'Quizas', 7, 'pendiente')
        cls.fb_uno = saliente(cls.conv_fb, cls.messenger, 'Uno', 10, 'enviado', 'm_uno')
        cls.fb_dos = saliente(cls.conv_fb, cls.messenger, 'Dos', 5, '', 'm_dos')
        cls.fb_tres = saliente(cls.conv_fb, cls.messenger, 'Tres', 1, 'enviado', 'm_tres')

    def setUp(self):
        super().setUp()
        self.capa = mock.MagicMock(name='capa de canales')
        self.capa.group_send = mock.AsyncMock(name='group_send')
        parche = mock.patch('whatsapp.funciones_acuses_sociales.get_channel_layer', return_value=self.capa)
        parche.start()
        self.addCleanup(parche.stop)

    def estado(self, mensaje):
        mensaje.refresh_from_db()
        return mensaje.estado_envio

    def grupos_avisados(self):
        return [llamada.args[0] for llamada in self.capa.group_send.call_args_list]

    def test_instagram_read_con_mid_marca_leido_hasta_ese_mensaje(self):
        evento = {'sender': {'id': CLIENTE_IG}, 'recipient': {'id': 'ig-propio'},
                  'timestamp': _ms(self.ahora), 'read': {'mid': 'mid.ig.3'}}
        with self.captureOnCommitCallbacks(execute=True):
            resultado = aplicar_acuse_social(self.instagram, evento, {'ig-propio'})
        self.assertEqual(resultado, {'estado': 'leido', 'conversaciones': [self.conv_ig.pk]})
        for mensaje in (self.ig_sin_estado, self.ig_enviado, self.ig_leido_por_mid):
            self.assertEqual(self.estado(mensaje), 'leido')
        self.assertEqual(self.estado(self.ig_posterior), 'enviado')
        self.assertEqual(self.estado(self.ig_fallido), 'fallido')
        self.assertEqual(self.estado(self.ig_incierto), 'pendiente')
        self.assertEqual(self.grupos_avisados(), [f'chat_{self.conv_ig.pk}'])
        aviso = self.capa.group_send.call_args.args[1]
        self.assertEqual((aviso['type'], aviso['event'], aviso['estado_envio']),
                         ('whatsapp_message', 'message_status', 'leido'))

    def test_instagram_read_con_mid_desconocido_usa_la_hora_del_evento(self):
        evento = {'sender': {'id': CLIENTE_IG}, 'timestamp': _ms(self.ahora - timedelta(minutes=4)),
                  'read': {'mid': 'mid.que.no.esta'}}
        aplicar_acuse_social(self.instagram, evento)
        self.assertEqual(self.estado(self.ig_leido_por_mid), 'leido')
        self.assertEqual(self.estado(self.ig_posterior), 'enviado')

    def test_messenger_delivery_y_read_por_watermark(self):
        entrega = {'sender': {'id': CLIENTE_FB},
                   'delivery': {'mids': ['m_tres'], 'watermark': _ms(self.ahora - timedelta(minutes=4))}}
        with self.captureOnCommitCallbacks(execute=True):
            aplicar_acuse_social(self.messenger, entrega)
        self.assertEqual([self.estado(m) for m in (self.fb_uno, self.fb_dos, self.fb_tres)],
                         ['entregado', 'entregado', 'entregado'])
        lectura = {'sender': {'id': CLIENTE_FB}, 'read': {'watermark': _ms(self.ahora - timedelta(minutes=4))}}
        aplicar_acuse_social(self.messenger, lectura)
        self.assertEqual([self.estado(m) for m in (self.fb_uno, self.fb_dos, self.fb_tres)],
                         ['leido', 'leido', 'entregado'])
        self.assertEqual(self.grupos_avisados(), [f'chat_{self.conv_fb.pk}'])

    def test_una_entrega_tardia_no_baja_un_leido(self):
        aplicar_acuse_social(self.messenger, {'sender': {'id': CLIENTE_FB}, 'read': {'watermark': _ms(self.ahora)}})
        resultado = aplicar_acuse_social(self.messenger, {'sender': {'id': CLIENTE_FB},
                                                          'delivery': {'watermark': _ms(self.ahora)}})
        self.assertEqual(resultado['conversaciones'], [])
        self.assertEqual(self.estado(self.fb_uno), 'leido')

    def test_acuse_de_la_propia_cuenta_o_de_otra_sesion_no_toca_nada(self):
        evento = {'sender': {'id': 'ig-propio'}, 'read': {'mid': 'mid.ig.3'}}
        self.assertIsNone(aplicar_acuse_social(self.instagram, evento, {'ig-propio'}))
        ajeno = {'sender': {'id': CLIENTE_IG}, 'read': {'watermark': _ms(self.ahora)}}
        self.assertEqual(aplicar_acuse_social(self.messenger, ajeno)['conversaciones'], [])
        self.assertEqual(self.estado(self.ig_enviado), 'enviado')

    def test_el_webhook_aplica_el_acuse_sin_crear_mensajes(self):
        from whatsapp import meta_social_webhook_view as vista
        from whatsapp.models import ConfigInstagram, MensajeWhatsApp
        antes = MensajeWhatsApp.objects.count()
        cuerpo = json.dumps({'object': 'instagram', 'entry': [{'id': 'ig-propio', 'time': _ms(self.ahora), 'messaging': [
            {'sender': {'id': CLIENTE_IG}, 'recipient': {'id': 'ig-propio'}, 'timestamp': _ms(self.ahora),
             'read': {'mid': 'mid.ig.3'}}]}]})
        peticion = RequestFactory().post('/instagram/webhook/', data=cuerpo, content_type='application/json')
        config = SimpleNamespace(sesion=self.instagram, ig_user_id='ig-propio', page_id='pagina-ig')
        with mock.patch.object(vista, '_resolver_config_por_entry', return_value=config), \
                mock.patch.object(vista, '_validar_hmac', return_value=True), \
                mock.patch('meta.credenciales.get_meta_app_secrets', return_value='x'), \
                mock.patch.object(vista, 'get_channel_layer', return_value=self.capa), \
                mock.patch.object(vista, 'process_incoming_message') as procesar:
            respuesta = vista._procesar_post_social(peticion, ConfigInstagram, 'instagram')
        self.assertEqual(respuesta.status_code, 200)
        procesar.assert_not_called()
        self.assertEqual(MensajeWhatsApp.objects.count(), antes)
        self.assertEqual(self.estado(self.ig_leido_por_mid), 'leido')

    def test_envio_del_asesor_queda_enviado_con_su_id(self):
        from whatsapp.models import MensajeWhatsApp
        self.servicio.send_text_message.return_value = {'success': True, 'message_id': 'mid.nuevo'}
        respuesta = self.publicar(INSTAGRAM, action='send', pk=self.conv_ig.pk, mensaje='Hola desde el panel')
        self.assertIs(respuesta['error'], False)
        nuevo = MensajeWhatsApp.objects.get(mensaje_id_externo='mid.nuevo')
        self.assertEqual(nuevo.estado_envio, 'enviado')
        self.assertIn('fa fa-check text-muted', respuesta['mensaje_html'])
        self.assertNotIn('fa-clock', respuesta['mensaje_html'])


class AcuseFormaTest(SimpleTestCase):

    def test_solo_read_o_delivery_sin_message_es_acuse(self):
        self.assertTrue(es_acuse_social({'sender': {'id': '1'}, 'read': {'mid': 'x'}}))
        self.assertTrue(es_acuse_social({'sender': {'id': '1'}, 'delivery': {'watermark': 1}}))
        self.assertFalse(es_acuse_social({'sender': {'id': '1'}, 'message': {'mid': 'x', 'text': 'hola'}}))
        self.assertFalse(es_acuse_social({'sender': {'id': '1'}, 'postback': {'payload': 'x'}}))

    def test_la_pagina_se_suscribe_a_entregas_y_lecturas(self):
        from facebook.login_meta import CAMPOS_SUSCRIPCION
        campos = CAMPOS_SUSCRIPCION.split(',')
        self.assertIn('message_deliveries', campos)
        self.assertIn('message_reads', campos)

    def test_capacidades_declaran_acuses_en_instagram_y_messenger(self):
        from whatsapp.capacidades import ESTATICAS
        self.assertTrue(ESTATICAS['instagram']['acuses'])
        self.assertTrue(ESTATICAS['messenger']['acuses'])
        self.assertFalse(ESTATICAS['tiktok']['acuses'])
