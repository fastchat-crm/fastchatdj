"""Ventana de 24 horas de Instagram y Messenger en la bandeja (`funcionesWhatsappConversacion.bloqueo_ventana_social`).

Meta solo acepta respuestas de Instagram y Messenger dentro de las 24 h desde el último mensaje del cliente, y no
hay plantilla para retomar. Pasado ese plazo el servidor corta el envío antes de llamar a Meta, `ver_mensajes`
avisa para bloquear el compositor y WhatsApp sigue con su regla de plantillas. Base en memoria, datos inventados
y el servicio de envío simulado:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_ventana_social
"""
import os
from datetime import timedelta

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase  # noqa: E402

from whatsapp import test_bandeja_pausadas as base  # noqa: E402
from whatsapp.funcionesWhatsappConversacion import (  # noqa: E402
    bloqueo_ventana_social, mensaje_ventana_social,
)

RUTAS_FACEBOOK = ('/facebook/conversaciones/', '/facebook/conversaciones-finalizadas/')
INSTAGRAM = '/conversaciones/instagram/abiertas/'
FACEBOOK = '/conversaciones/facebook/abiertas/'


class VentanaSocialTest(base.ConDatos):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        from whatsapp.models import SesionWhatsApp
        modulos = GroupModulo.objects.get(group=Group.objects.get(name='Equipo de prueba'))
        for orden, ruta in enumerate(RUTAS_FACEBOOK, start=100):
            modulos.modulos.add(Modulo.objects.create(url=ruta, nombre=ruta, orden=orden))
        cls.messenger = SesionWhatsApp.objects.create(
            nombre='Pagina inventada', numero='pagina-inventada', proveedor='messenger', usuario=cls.duena,
            estado='conectado', activo=True, session_id='messenger-pagina', modo_bot='ninguno')
        cls.ig_vencida = cls.conversacion(cls.instagram, 'ig-2002', 'lucia.vencida', horas=30, canal='instagram')
        cls.fb_vencida = cls.conversacion(cls.messenger, 'fb-3003', 'Jorge Vencido', horas=26, canal='messenger')
        cls.fb_al_dia = cls.conversacion(cls.messenger, 'fb-3004', 'Ana Al Dia', horas=2, canal='messenger')

    def setUp(self):
        super().setUp()
        self.servicio.send_text_message.return_value = {'success': True, 'message_id': 'mid.inventado'}

    def bloqueado(self, respuesta, red):
        self.assertIs(respuesta.get('error'), True)
        self.assertIs(respuesta.get('ventana_social'), True)
        self.assertNotIn('requiere_plantilla', respuesta)
        self.assertTrue(respuesta['message'].startswith(f'{red} solo permite responder dentro de las 24 horas'))
        self.assertIn('Podrás responder cuando el cliente vuelva a escribir.', respuesta['message'])

    def test_la_funcion_mide_desde_el_ultimo_mensaje_del_cliente(self):
        self.assertEqual(bloqueo_ventana_social(self.de_instagram)[0], False)
        bloqueada, vence = bloqueo_ventana_social(self.ig_vencida)
        self.assertIs(bloqueada, True)
        self.assertAlmostEqual((vence - (self.ahora - timedelta(hours=30))).total_seconds(), 24 * 3600, delta=1)
        self.assertEqual(bloqueo_ventana_social(self.fb_vencida)[0], True)
        self.assertEqual(bloqueo_ventana_social(self.fb_al_dia)[0], False)

    def test_whatsapp_y_baileys_no_usan_esta_regla(self):
        self.assertEqual(bloqueo_ventana_social(self.caducada), (False, None))
        baileys = self.cuenta_baileys(activo=True)
        vieja = self.conversacion(baileys, '593987000140', 'Baileys Vieja', horas=90)
        self.assertEqual(bloqueo_ventana_social(vieja), (False, None))

    def test_sin_mensajes_del_cliente_no_se_bloquea(self):
        from whatsapp.models import MensajeWhatsApp
        MensajeWhatsApp.objects.filter(conversacion=self.ig_vencida).exclude(remitente=self.instagram.numero).delete()
        self.assertEqual(bloqueo_ventana_social(self.ig_vencida), (False, None))

    def test_el_mensaje_nombra_la_red_y_la_fecha(self):
        _, vence = bloqueo_ventana_social(self.fb_vencida)
        texto = mensaje_ventana_social(self.fb_vencida, vence)
        self.assertIn('Messenger solo permite', texto)
        self.assertIn(f'(venció el {vence.strftime("%d/%m/%Y %H:%M")})', texto)

    def test_instagram_vencida_no_llega_a_meta(self):
        self.bloqueado(self.publicar(INSTAGRAM, action='send', pk=self.ig_vencida.pk, mensaje='Hola de nuevo'), 'Instagram')
        self.sin_envios()

    def test_messenger_vencida_no_llega_a_meta(self):
        self.bloqueado(self.publicar(FACEBOOK, action='send', pk=self.fb_vencida.pk, mensaje='Hola de nuevo'), 'Messenger')
        self.sin_envios()

    def test_dentro_de_las_24_horas_el_envio_sale(self):
        respuesta = self.publicar(FACEBOOK, action='send', pk=self.fb_al_dia.pk, mensaje='Te respondo')
        self.assertIs(respuesta['error'], False)
        self.servicio.send_text_message.assert_called_once()
        respuesta = self.publicar(INSTAGRAM, action='send', pk=self.de_instagram.pk, mensaje='Te respondo')
        self.assertIs(respuesta['error'], False)

    def test_reenviar_un_fallido_vencido_tampoco_sale(self):
        from whatsapp.models import MensajeWhatsApp
        fallido = MensajeWhatsApp.objects.create(conversacion=self.ig_vencida, remitente=self.instagram.numero,
                                                 mensaje='No salio', fecha=self.ahora - timedelta(hours=29),
                                                 leido=True, estado_envio='fallido')
        self.bloqueado(self.publicar(INSTAGRAM, action='reenviar_mensaje', id=fallido.pk), 'Instagram')
        self.sin_envios()

    def test_reiniciar_flujo_vencido_no_corre(self):
        from unittest import mock
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.messenger.pk).update(modo_bot='tradicional')
        with mock.patch('crm.motor_flujo_chatbot.reiniciar_flujo_tradicional') as reiniciar:
            self.bloqueado(self.publicar(FACEBOOK, action='reiniciar-flujo', id=self.fb_vencida.pk), 'Messenger')
        reiniciar.assert_not_called()

    def test_reiniciar_flujo_dentro_de_la_ventana_si_corre(self):
        from unittest import mock
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.messenger.pk).update(modo_bot='tradicional')
        resultado = mock.Mock(error=None, respuestas=['Hola, elige una opción'])
        with mock.patch('crm.motor_flujo_chatbot.reiniciar_flujo_tradicional', return_value=resultado) as reiniciar:
            respuesta = self.publicar(FACEBOOK, action='reiniciar-flujo', id=self.fb_al_dia.pk)
        self.assertEqual((respuesta['error'], respuesta['respuestas_enviadas']), (False, 1))
        reiniciar.assert_called_once()

    def test_ver_mensajes_avisa_solo_cuando_vencio(self):
        datos = self.mensajes('abiertas', self.ig_vencida, red='instagram')
        self.assertIs(datos['social_bloqueada'], True)
        self.assertTrue(datos['vence_social'])
        self.assertIn('Instagram solo permite', datos['mensaje_ventana_social'])
        datos = self.mensajes('abiertas', self.fb_al_dia, red='facebook')
        self.assertIs(datos['social_bloqueada'], False)
        self.assertEqual(datos['mensaje_ventana_social'], '')
        self.assertTrue(datos['vence_social'])

    def test_whatsapp_sigue_pidiendo_plantilla(self):
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.ventas.pk).update(activo=True)
        respuesta = self.publicar(self.ABIERTAS, action='send', pk=self.caducada.pk, mensaje='Hola')
        self.assertIs(respuesta['requiere_plantilla'], True)
        self.assertNotIn('ventana_social', respuesta)
        datos = self.mensajes('caducadas', self.caducada)
        self.assertIs(datos['social_bloqueada'], False)
        self.assertIs(datos['meta_bloqueada'], True)

    ABIERTAS = '/conversaciones/whatsapp/abiertas/'


class PlantillaVentanaSocialTest(SimpleTestCase):
    def test_el_chat_tiene_el_aviso_y_lo_aplica(self):
        html = base.leer('whatsapp/templates/whatsapp/conversaciones/listado.html')
        self.assertIn('id="composer-ventana-social-banner"', html)
        self.assertIn('{% trans "Ventana de 24 horas vencida" %}', html)
        self.assertIn("aplicarBloqueoVentanaSocial(response.social_bloqueada === true, response.mensaje_ventana_social || '');", html)
        self.assertEqual(html.count('if (response.ventana_social) aplicarBloqueoVentanaSocial(true, response.message);'), 2)
        self.assertIn("$banner.find('.cvs-texto').text(mensaje);", html)
        self.assertNotIn('.cvs-texto\').html(', html)
