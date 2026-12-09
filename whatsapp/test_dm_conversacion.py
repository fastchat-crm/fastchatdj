"""El mensaje directo enviado desde un comentario queda en Conversaciones (`funciones_comentarios.enviar_dm_comentario`).
Base en memoria, Meta simulado:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_dm_conversacion
"""
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import TestCase  # noqa: E402

from whatsapp import funciones_comentarios as fc  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402


class Servicio:
    def __init__(self, respuesta):
        self.respuesta = respuesta

    def enviar_dm_desde_comentario(self, session_id, comment_id, texto):
        return dict(self.respuesta)


class DmConversacionTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ComentarioSocial, SesionWhatsApp
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True)
        self.ig = SesionWhatsApp.objects.create(nombre='Marca', session_id='ig-m', proveedor='instagram', usuario=self.yo,
                                                numero='17841')
        self.comentario = ComentarioSocial.objects.create(sesion=self.ig, canal='instagram', comment_id='c1', media_id='m1',
                                                          autor_username='hectorllerena1h', texto='precio?')

    def enviar(self, respuesta, usuario='yo'):
        with mock.patch.object(fc, 'service_por_canal', return_value=Servicio(respuesta)):
            return fc.enviar_dm_comentario(self.comentario, 'Hola, te paso los precios', self.yo if usuario else None)

    def test_el_dm_crea_contacto_conversacion_y_mensaje(self):
        from whatsapp.models import Contacto, MensajeWhatsApp
        self.enviar({'success': True, 'recipient_id': 'IGSID9', 'message_id': 'mid.1'})
        contacto = Contacto.objects.get(sesion=self.ig, external_id='IGSID9')
        self.assertEqual((contacto.from_number, contacto.contacto_numero, contacto.canal, contacto.contacto_nombre),
                         ('IGSID9@s.whatsapp.net', 'IGSID9', 'instagram', 'hectorllerena1h'))
        self.assertIsNotNone(contacto.fecha_ultimo_mensaje)
        mensaje = MensajeWhatsApp.objects.get(conversacion__contacto=contacto)
        self.assertEqual((mensaje.mensaje, mensaje.remitente, mensaje.agente_id, mensaje.es_automatico, mensaje.estado_envio,
                          mensaje.mensaje_id_externo), ('Hola, te paso los precios', '17841', self.yo.pk, False, 'enviado', 'mid.1'))
        self.comentario.refresh_from_db()
        self.assertTrue(self.comentario.dm_enviado)
        self.assertEqual(self.comentario.conversacion_id, mensaje.conversacion_id)

    def test_reutiliza_el_contacto_y_la_conversacion_abierta(self):
        from whatsapp.models import ConversacionWhatsApp, MensajeWhatsApp
        self.enviar({'success': True, 'recipient_id': 'IGSID9'})
        self.enviar({'success': True, 'recipient_id': 'IGSID9'}, usuario=None)
        self.assertEqual(ConversacionWhatsApp.objects.filter(contacto__external_id='IGSID9').count(), 1)
        automatico = MensajeWhatsApp.objects.filter(conversacion__contacto__external_id='IGSID9').order_by('id').last()
        self.assertTrue(automatico.es_automatico)
        self.assertIsNone(automatico.agente_id)

    def test_si_meta_lo_rechaza_no_queda_nada(self):
        from whatsapp.models import Contacto
        self.enviar({'success': False, 'error': 'x'})
        self.assertFalse(Contacto.objects.filter(sesion=self.ig).exists())

    def test_sin_id_de_meta_no_inventa_contacto(self):
        from whatsapp.models import Contacto
        self.enviar({'success': True})
        self.assertFalse(Contacto.objects.filter(sesion=self.ig).exists())
        self.comentario.refresh_from_db()
        self.assertTrue(self.comentario.dm_enviado)
