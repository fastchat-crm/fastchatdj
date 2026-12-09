"""Respuestas y menciones de historias en el chat y en la pestaña Historias (`InteraccionHistoria`, migración 0085).
Base en memoria, sin red:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python manage.py test whatsapp.test_respuestas_historia
"""
import os
from datetime import timedelta

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from whatsapp import meta_social_webhook_view as webhook
from whatsapp import publicaciones_unificadas as pu
from whatsapp.test_cuentas_oauth import base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class WebhookTest(SimpleTestCase):
    def mensaje(self, **msg):
        return {'sender': {'id': 'u1'}, 'timestamp': 1700000000000, 'message': {'mid': 'mid1', **msg}}

    def test_la_respuesta_trae_la_imagen_de_la_historia(self):
        evento, = webhook._social_a_eventos_internos(
            self.mensaje(text='hola', reply_to={'story': {'id': 'st1', 'url': 'https://cdn/h.jpg'}}), 'instagram')
        self.assertEqual((evento['_story_id'], evento['_story_url']), ('st1', 'https://cdn/h.jpg'))

    def test_sin_url_no_trae_imagen(self):
        evento, = webhook._social_a_eventos_internos(self.mensaje(text='hola', reply_to={'story': {'id': 'st1'}}), 'instagram')
        self.assertNotIn('_story_url', evento)

    def test_el_pipeline_guarda_la_interaccion_en_su_propio_punto_de_guardado(self):
        fuente = leer('whatsapp/procesar_mensaje.py')
        self.assertIn("if event_data.get('_story_id') or event_data.get('_mencion_historia'):", fuente)
        self.assertIn('with _transaccion.atomic():', fuente)

    def test_el_chat_carga_la_interaccion_sin_consultas_por_mensaje(self):
        for ruta in ('whatsapp/view_conversaciones.py', 'whatsapp/view_conversaciones_finalizadas.py',
                     'whatsapp/view_conversaciones_pendiente_reconexion.py', 'whatsapp/consumers.py',
                     'whatsapp/funcionesWhatsappConversacion.py'):
            self.assertIn("select_related('interaccion_historia')", leer(ruta), ruta)

    def test_estilos_sin_comentarios_y_version_nueva(self):
        css = leer('static/css/whatsapp/chat_layout.css')
        self.assertIn('.msg-historia-mini img', css)
        self.assertIn('chat_layout.css?v3.3', leer('templates/base_chat.html'))
        plantilla = leer('whatsapp/templates/whatsapp/conversaciones/mensajes_partial.html')
        self.assertNotIn('{#', plantilla)
        self.assertNotIn('<!--', plantilla)


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import Contacto, ConversacionWhatsApp, SesionWhatsApp
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True)
        self.sesion = SesionWhatsApp.objects.create(nombre='Marca', session_id='instagram-marca', proveedor='instagram',
                                                    usuario=self.yo, estado='conectado', numero='marca')
        self.contacto = Contacto.objects.create(sesion=self.sesion, contacto_numero='u9', from_number='u9@s.whatsapp.net',
                                                contacto_nombre='Ana', canal='instagram', external_id='u9')
        self.conversacion = ConversacionWhatsApp.objects.create(contacto=self.contacto)

    def mensaje(self, texto='me encanta', minutos=0):
        from whatsapp.models import MensajeWhatsApp
        return MensajeWhatsApp.objects.create(conversacion=self.conversacion, remitente='u9', mensaje=texto,
                                              fecha=timezone.now() + timedelta(minutes=minutos))

    def interaccion(self, mensaje, **datos):
        from whatsapp.models import InteraccionHistoria
        valores = {'tipo': 'respuesta', 'id_historia': 'st1'}
        valores.update(datos)
        return InteraccionHistoria.objects.create(mensaje=mensaje, **valores)

    def historia(self, id_='st1', imagen='https://cdn/guardada.jpg'):
        from whatsapp.models import HistoriaSocial
        ahora = timezone.now()
        return HistoriaSocial.objects.create(sesion=self.sesion, red='instagram', id_externo=id_, imagen_url=imagen,
                                             fecha_publicacion=ahora - timedelta(hours=1),
                                             fecha_vencimiento=ahora + timedelta(hours=23))

    def chat(self):
        from whatsapp.models import MensajeWhatsApp
        mensajes = (MensajeWhatsApp.objects.filter(conversacion=self.conversacion)
                    .select_related('interaccion_historia').order_by('fecha'))
        return render_to_string('whatsapp/conversaciones/mensajes_partial.html',
                                {'mensajes': mensajes, 'conversacion': self.conversacion})


class ChatTest(ConBase):
    def test_respuesta_con_la_miniatura_guardada(self):
        self.historia()
        self.interaccion(self.mensaje(), imagen_url='https://cdn/de-meta.jpg')
        html = self.chat()
        self.assertIn('Respondió a tu historia', html)
        self.assertIn('src="https://cdn/guardada.jpg"', html)
        self.assertNotIn('de-meta.jpg', html)

    def test_sin_historia_guardada_usa_la_imagen_que_mando_meta(self):
        self.interaccion(self.mensaje(), imagen_url='https://cdn/de-meta.jpg')
        self.assertIn('src="https://cdn/de-meta.jpg"', self.chat())

    def test_sin_imagen_sale_solo_la_etiqueta(self):
        self.interaccion(self.mensaje())
        html = self.chat()
        self.assertIn('Respondió a tu historia', html)
        self.assertNotIn('msg-historia-mini', html)

    def test_mencion(self):
        self.interaccion(self.mensaje(''), tipo='mencion', id_historia='')
        html = self.chat()
        self.assertIn('Te mencionó en su historia', html)
        self.assertNotIn('Respondió a tu historia', html)

    def test_mensaje_normal_sin_marca(self):
        self.mensaje('hola')
        self.assertNotIn('msg-historia', self.chat())


class TarjetaHistoriaTest(ConBase):
    def tarjetas(self):
        h = self.historia()
        tarjeta = pu.normalizar_historia(self.sesion, h, self.yo, timezone.now())
        pu.anotar_respuestas_historia([tarjeta])
        return tarjeta

    def test_cuenta_las_respuestas_y_enlaza_al_chat_mas_reciente(self):
        from core.funciones import decrypt_sesion_id
        from whatsapp.models import Contacto, ConversacionWhatsApp
        self.interaccion(self.mensaje(minutos=-10))
        otro = Contacto.objects.create(sesion=self.sesion, contacto_numero='u8', from_number='u8@s.whatsapp.net',
                                       contacto_nombre='Leo', canal='instagram', external_id='u8')
        reciente = ConversacionWhatsApp.objects.create(contacto=otro)
        from whatsapp.models import MensajeWhatsApp
        m = MensajeWhatsApp.objects.create(conversacion=reciente, remitente='u8', mensaje='wow', fecha=timezone.now())
        self.interaccion(m)
        tarjeta = self.tarjetas()
        self.assertEqual(tarjeta['respuestas'], 2)
        self.assertTrue(tarjeta['url_respuestas'].startswith('/conversaciones/?conv='))
        self.assertEqual(int(decrypt_sesion_id(tarjeta['url_respuestas'].split('conv=')[1])), reciente.pk)

    def test_menciones_y_otras_historias_no_cuentan(self):
        self.interaccion(self.mensaje(), tipo='mencion')
        self.interaccion(self.mensaje(minutos=1), id_historia='otra')
        tarjeta = self.tarjetas()
        self.assertEqual((tarjeta['respuestas'], tarjeta['url_respuestas']), (0, ''))

    def test_respuestas_de_otra_cuenta_no_cuentan(self):
        from whatsapp.models import Contacto, ConversacionWhatsApp, MensajeWhatsApp, SesionWhatsApp
        ajena = SesionWhatsApp.objects.create(nombre='Otra', session_id='instagram-otra', proveedor='instagram',
                                              usuario=self.yo, estado='conectado')
        c = Contacto.objects.create(sesion=ajena, contacto_numero='u7', from_number='u7@s.whatsapp.net',
                                    contacto_nombre='Eva', canal='instagram', external_id='u7')
        conv = ConversacionWhatsApp.objects.create(contacto=c)
        self.interaccion(MensajeWhatsApp.objects.create(conversacion=conv, remitente='u7', mensaje='x', fecha=timezone.now()))
        self.assertEqual(self.tarjetas()['respuestas'], 0)

    def test_la_tarjeta_muestra_el_boton_y_el_conteo(self):
        self.interaccion(self.mensaje())
        tarjeta = self.tarjetas()
        html = render_to_string('whatsapp/publicaciones/_tarjeta.html', {'p': tarjeta})
        self.assertIn('1 respuesta por mensaje', html)
        self.assertIn('Ver la respuesta', html)
        self.assertIn(f'href="{tarjeta["url_respuestas"]}"', html)
        self.assertIn('btn btn-primary', html)

    def test_sin_respuestas_no_hay_boton(self):
        html = render_to_string('whatsapp/publicaciones/_tarjeta.html', {'p': self.tarjetas()})
        self.assertIn('0 respuestas por mensaje', html)
        self.assertNotIn('Ver la respuesta', html)


class IdExternoLargoTest(TestCase):
    def test_el_id_externo_admite_los_identificadores_largos_de_instagram(self):
        from whatsapp.models import MensajeWhatsApp
        self.assertEqual(MensajeWhatsApp._meta.get_field('mensaje_id_externo').max_length, 255)
