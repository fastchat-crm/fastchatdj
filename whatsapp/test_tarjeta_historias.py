"""Pruebas de IG-2 e IG-3: tarjeta con imagen y su respaldo, respuestas a historias, menciones, migración 0078 y SQL.
Base en memoria y Meta simulado:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_tarjeta_historias
"""
import io
import json
import os
import re
import tempfile
from datetime import timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from whatsapp import asistente_reglas as asistente
from whatsapp import funciones_comentarios as fc
from whatsapp import meta_social_webhook_view as webhook
from whatsapp import view_reglas_comentarios as vista
from whatsapp.test_cuentas_oauth import EstadoEnMemoria, base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def imagen(nombre='tarjeta.png', formato='PNG', tamano=(40, 20)):
    from PIL import Image
    buffer = io.BytesIO()
    Image.new('RGB', tamano, (30, 90, 200)).save(buffer, formato)
    return SimpleUploadedFile(nombre, buffer.getvalue(), content_type='image/' + formato.lower())


def png(nombre='tarjeta.png', tamano=(40, 20)):
    return imagen(nombre, 'PNG', tamano)


OK = {'success': True, 'message_id': 'm1', 'recipient_id': 'r1'}
RECHAZO_GRAPH = {'success': False, 'error': {'code': 100, 'message': 'rechazado'}}
RECHAZO_RED = {'success': False, 'error': 'Error de red'}


class ServicioFalso:
    def __init__(self, tarjeta_comentario=OK, apertura=OK, botones_comentario=OK, tarjeta=OK, botones=OK, texto=OK):
        self.resultados = {'tarjeta_comentario': tarjeta_comentario, 'apertura': apertura,
                           'botones_comentario': botones_comentario, 'tarjeta': tarjeta, 'botones': botones, 'texto': texto,
                           'texto_comentario': texto}
        self.llamadas = []

    def _r(self, clave, *datos):
        self.llamadas.append((clave, datos))
        return dict(self.resultados[clave])

    def enviar_tarjeta_desde_comentario(self, sid, cid, titulo, subtitulo, imagen, botones):
        return self._r('tarjeta_comentario', cid, titulo, subtitulo, imagen, botones)

    def enviar_dm_boton_desde_comentario(self, sid, cid, texto, boton, payload):
        return self._r('apertura', cid, texto, boton, payload)

    def enviar_botones_desde_comentario(self, sid, cid, texto, botones):
        return self._r('botones_comentario', cid, texto, botones)

    def enviar_tarjeta(self, sid, to, titulo, subtitulo, imagen, botones):
        return self._r('tarjeta', to, titulo, subtitulo, imagen, botones)

    def enviar_botones(self, sid, to, texto, botones):
        return self._r('botones', to, texto, botones)

    def enviar_dm_desde_comentario(self, sid, cid, texto):
        return self._r('texto_comentario', cid, texto)

    def send_text_message(self, sid, to, texto, *args, **kwargs):
        return self._r('texto', to, texto)

    def sigue_a_la_cuenta(self, sid, user_id):
        return {'sigue': True}

    def claves(self):
        return [clave for clave, _ in self.llamadas]


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigInstagram, SesionWhatsApp
        self.addCleanup(mock.patch.stopall)
        self.estado = EstadoEnMemoria()
        mock.patch.object(fc, 'estado_compartido', self.estado).start()
        mock.patch.object(vista, 'log').start()
        mock.patch.object(vista, 'addData').start()
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True)
        self.sesion = SesionWhatsApp.objects.create(nombre='Marca', session_id='instagram-marca', proveedor='instagram',
                                                    usuario=self.yo, estado='conectado')
        ConfigInstagram.objects.create(sesion=self.sesion, ig_user_id='ig1', access_token='t', username='marca')
        self.servicio = ServicioFalso()
        mock.patch.object(fc, 'service_por_canal', lambda canal: self.servicio).start()
        self.n = 0

    def regla(self, **datos):
        from whatsapp.models import ReglaComentario
        valores = {'sesion': self.sesion, 'canal': 'instagram', 'nombre': 'R', 'keywords': 'precio',
                   'mensaje_dm': 'Texto de respaldo', 'respuesta_publica': '', 'tarjeta_titulo': 'Lista de precios',
                   'tarjeta_subtitulo': 'Toca el botón'}
        valores.update(datos)
        regla = ReglaComentario(**valores)
        regla.usuario_creacion = self.yo
        regla.save()
        return regla

    def comentario(self, texto='precio', media='555'):
        from whatsapp.models import ComentarioSocial
        self.n += 1
        return ComentarioSocial.objects.create(sesion=self.sesion, canal='instagram', comment_id=f'c{self.n}', media_id=media,
                                               autor_external_id='u1', autor_username='ana', texto=texto)

    def contacto(self, **datos):
        from whatsapp.models import Contacto
        valores = {'sesion': self.sesion, 'contacto_numero': 'u9', 'from_number': 'u9@s.whatsapp.net', 'contacto_nombre': 'Ana',
                   'canal': 'instagram', 'external_id': 'u9'}
        valores.update(datos)
        return Contacto.objects.create(**valores)

    def enlace(self, regla, titulo='Ver precios', url='https://tienda.com/p'):
        from whatsapp.models import EnlaceRastreado
        return EnlaceRastreado.objects.create(regla=regla, codigo=f'cod{regla.pk}', titulo=titulo, url_destino=url, orden=1)

    def historia(self, id_, vigente=True, **datos):
        from whatsapp.models import HistoriaSocial
        ahora = timezone.now()
        publicada = ahora - timedelta(hours=2 if vigente else 30)
        return HistoriaSocial.objects.create(sesion=self.sesion, red='instagram', id_externo=id_, fecha_publicacion=publicada,
                                             fecha_vencimiento=publicada + timedelta(hours=24), **datos)


@override_settings(URL_GENERAL='https://sitio.test', MEDIA_URL='/media/')
class TarjetaTest(ConBase):
    def test_tarjeta_directa_como_respuesta_privada(self):
        regla = self.regla()
        self.enlace(regla)
        comentario = self.comentario()
        fc._enviar_dm_regla(comentario, fc.ReglaComentario.objects.prefetch_related('enlaces').get(pk=regla.pk))
        self.assertEqual(self.servicio.claves(), ['tarjeta_comentario'])
        _, (cid, titulo, subtitulo, imagen, botones) = self.servicio.llamadas[0]
        self.assertEqual((cid, titulo, subtitulo, imagen), (comentario.comment_id, 'Lista de precios', 'Toca el botón', ''))
        self.assertEqual([b['titulo'] for b in botones], ['Ver precios'])
        self.assertTrue(botones[0]['url'].startswith('https://sitio.test/r/cod'))
        comentario.refresh_from_db()
        self.assertTrue(comentario.dm_enviado)
        self.assertEqual(self.estado.get(fc.CLAVE_TARJETA_DIRECTA.format(sesion_id=self.sesion.pk)), 'si')

    def test_si_meta_la_rechaza_sale_el_boton_de_apertura_y_se_recuerda(self):
        self.servicio = ServicioFalso(tarjeta_comentario=RECHAZO_GRAPH)
        regla = self.regla()
        primero = self.comentario()
        with self.assertLogs('whatsapp.funciones_comentarios', level='WARNING'):
            fc._enviar_dm_regla(primero, regla)
        self.assertEqual(self.servicio.claves(), ['tarjeta_comentario', 'apertura'])
        _, (cid, texto, boton, payload) = self.servicio.llamadas[1]
        self.assertEqual((boton, payload), (fc.BOTON_TARJETA, f'regla:{regla.pk}:{primero.pk}'))
        self.assertEqual(self.estado.get(fc.CLAVE_TARJETA_DIRECTA.format(sesion_id=self.sesion.pk)), 'no')
        segundo = self.comentario()
        fc._enviar_dm_regla(segundo, regla)
        self.assertEqual(self.servicio.claves(), ['tarjeta_comentario', 'apertura', 'apertura'])

    def test_un_fallo_de_red_no_apaga_la_tarjeta_directa(self):
        self.servicio = ServicioFalso(tarjeta_comentario=RECHAZO_RED)
        with self.assertLogs('whatsapp.funciones_comentarios', level='WARNING'):
            fc._enviar_dm_regla(self.comentario(), self.regla())
        self.assertIsNone(self.estado.get(fc.CLAVE_TARJETA_DIRECTA.format(sesion_id=self.sesion.pk)))
        self.assertTrue(fc._tarjeta_directa_permitida(self.sesion))

    def test_exigir_seguir_va_con_apertura_y_no_con_tarjeta_directa(self):
        regla = self.regla(exigir_seguir=True)
        fc._enviar_dm_regla(self.comentario(), regla)
        self.assertEqual(self.servicio.claves(), ['apertura'])

    def test_con_mensaje_de_apertura_propio_se_usa_ese(self):
        regla = self.regla(mensaje_apertura='¿Te la mando?', boton_apertura='Sí, mándala')
        fc._enviar_dm_regla(self.comentario(), regla)
        self.assertEqual(self.servicio.claves(), ['apertura'])
        self.assertEqual(self.servicio.llamadas[0][1][2], 'Sí, mándala')

    def test_si_todo_falla_cae_a_botones_y_texto(self):
        self.servicio = ServicioFalso(tarjeta_comentario=RECHAZO_GRAPH, apertura=RECHAZO_GRAPH, botones_comentario=RECHAZO_GRAPH)
        regla = self.regla()
        self.enlace(regla)
        regla = fc.ReglaComentario.objects.prefetch_related('enlaces').get(pk=regla.pk)
        with self.assertLogs('whatsapp.funciones_comentarios', level='WARNING'):
            fc._enviar_dm_regla(self.comentario(), regla)
        self.assertEqual(self.servicio.claves(), ['tarjeta_comentario', 'apertura', 'botones_comentario', 'texto_comentario'])
        self.assertIn('Ver precios: https://sitio.test/r/cod', self.servicio.llamadas[-1][1][1])

    def test_regla_sin_tarjeta_no_cambia(self):
        regla = self.regla(tarjeta_titulo='', tarjeta_subtitulo='')
        self.assertFalse(regla.tiene_tarjeta())
        fc._enviar_dm_regla(self.comentario(), regla)
        self.assertEqual(self.servicio.claves(), ['texto_comentario'])

    def test_el_toque_del_boton_entrega_la_tarjeta(self):
        regla = self.regla()
        self.enlace(regla)
        comentario = self.comentario()
        evento = {'sender': {'id': 'u1'}, 'postback': {'payload': f'regla:{regla.pk}:{comentario.pk}'}}
        self.assertTrue(fc.procesar_postback_regla(self.sesion, evento))
        self.assertEqual(self.servicio.claves(), ['tarjeta'])
        _, (para, titulo, subtitulo, imagen, botones) = self.servicio.llamadas[0]
        self.assertEqual((para, titulo, len(botones)), ('u1', 'Lista de precios', 1))
        comentario.refresh_from_db()
        self.assertIsNotNone(comentario.dm_entregado_en)

    def test_si_la_tarjeta_falla_tras_el_toque_van_los_botones(self):
        self.servicio = ServicioFalso(tarjeta=RECHAZO_GRAPH)
        regla = self.regla()
        self.enlace(regla)
        comentario = self.comentario()
        evento = {'sender': {'id': 'u1'}, 'postback': {'payload': f'regla:{regla.pk}:{comentario.pk}'}}
        with self.assertLogs('whatsapp.funciones_comentarios', level='WARNING'):
            fc.procesar_postback_regla(self.sesion, evento)
        self.assertEqual(self.servicio.claves(), ['tarjeta', 'botones'])
        comentario.refresh_from_db()
        self.assertIsNotNone(comentario.dm_entregado_en)

    def test_url_de_la_imagen_se_arma_al_enviar(self):
        regla = self.regla()
        self.assertEqual(fc.url_imagen_tarjeta(regla), '')
        regla.tarjeta_imagen.name = 'reglas_tarjetas/a.png'
        self.assertEqual(fc.url_imagen_tarjeta(regla), 'https://sitio.test/media/reglas_tarjetas/a.png')

    def test_titulo_y_subtitulo_se_personalizan_y_recortan(self):
        regla = self.regla(tarjeta_titulo='Hola {usuario} ' + 'x' * 100, tarjeta_subtitulo='{usuario}')
        titulo, subtitulo, _ = fc._datos_tarjeta(regla, 'ana')
        self.assertTrue(titulo.startswith('Hola ana'))
        self.assertEqual((len(titulo), subtitulo), (80, 'ana'))


class TrivialTest(SimpleTestCase):
    def test_trivial(self):
        for texto in ('jaja', 'JAJAJA', 'jejeje', 'jiji', 'hahaha', 'xd', 'xdxd', '😂😂', '👍', '❤️', 'ok', 'Okay', 'hola', 'Hola!!',
                      'gracias', 'si', 'aaaa', '...', '', 'buenas tardes', 'wow', 'jajajaja 😂'):
            self.assertTrue(fc.es_texto_trivial(texto), texto)

    def test_no_trivial(self):
        for texto in ('quiero el precio', 'cuánto cuesta', 'me interesa', 'link por favor', 'dónde queda', 'hola, cuánto sale?',
                      'info', 'sorteo'):
            self.assertFalse(fc.es_texto_trivial(texto), texto)


class HistoriasTest(ConBase):
    def regla_historia(self, historia='st1', **datos):
        valores = {'media_id': historia, 'disparar_por_dm': True, 'keywords': '', 'tarjeta_titulo': '', 'tarjeta_subtitulo': ''}
        valores.update(datos)
        return self.regla(**valores)

    def test_cualquier_respuesta_que_pida_algo_dispara_la_regla_de_esa_historia(self):
        self.historia('st1')
        regla = self.regla_historia()
        contacto = self.contacto()
        self.assertTrue(fc.procesar_reglas_dm(contacto, 'quiero saber el precio', 'st1'))
        self.assertEqual(self.servicio.claves(), ['texto'])
        regla.refresh_from_db()
        self.assertEqual(regla.usos, 1)

    def test_no_responde_a_textos_triviales(self):
        self.historia('st1')
        self.regla_historia()
        contacto = self.contacto()
        for texto in ('jajaja', '😂', 'ok', '👍', 'hola', 'gracias', 'xd'):
            self.assertFalse(fc.procesar_reglas_dm(contacto, texto, 'st1'), texto)
        self.assertEqual(self.servicio.llamadas, [])

    def test_solo_la_historia_elegida_y_no_los_mensajes_sueltos(self):
        self.historia('st1')
        self.historia('st2')
        self.regla_historia('st1')
        contacto = self.contacto()
        self.assertFalse(fc.procesar_reglas_dm(contacto, 'quiero el precio', 'st2'))
        self.assertFalse(fc.procesar_reglas_dm(contacto, 'quiero el precio', ''))
        self.assertEqual(self.servicio.llamadas, [])

    def test_si_la_atiende_un_asesor_no_dispara(self):
        from whatsapp.models import ConversacionWhatsApp
        self.historia('st1')
        self.regla_historia()
        contacto = self.contacto()
        ConversacionWhatsApp.objects.create(contacto=contacto, asignado_a=self.yo)
        self.assertFalse(fc.procesar_reglas_dm(contacto, 'quiero el precio', 'st1'))
        self.assertEqual(self.servicio.llamadas, [])

    def test_una_vez_cada_24_horas_por_persona(self):
        self.historia('st1')
        self.regla_historia()
        contacto = self.contacto()
        self.assertTrue(fc.procesar_reglas_dm(contacto, 'quiero el precio', 'st1'))
        self.assertFalse(fc.procesar_reglas_dm(contacto, 'quiero el precio otra vez', 'st1'))
        self.assertEqual(len(self.servicio.llamadas), 1)

    def test_con_palabra_clave_solo_responde_si_coincide(self):
        self.historia('st1')
        self.regla_historia(keywords='sorteo')
        contacto = self.contacto()
        self.assertFalse(fc.procesar_reglas_dm(contacto, 'quiero el precio', 'st1'))
        self.assertTrue(fc.procesar_reglas_dm(contacto, 'participo en el sorteo', 'st1'))

    def test_las_reglas_de_siempre_siguen_igual(self):
        self.regla(media_id='555', disparar_por_dm=True, tarjeta_titulo='', tarjeta_subtitulo='')
        contacto = self.contacto()
        self.assertFalse(fc.procesar_reglas_dm(contacto, 'hola', 'st9'))
        self.assertTrue(fc.procesar_reglas_dm(contacto, 'el precio por favor', 'st9'))

    def test_regla_normal_sin_palabras_no_se_come_los_mensajes(self):
        self.regla_historia(historia='', media_id='')
        self.assertFalse(fc.procesar_reglas_dm(self.contacto(), 'quiero el precio', ''))

    def test_la_tarjeta_viaja_en_el_mensaje_por_historia(self):
        self.historia('st1')
        self.regla_historia(tarjeta_titulo='Hola', tarjeta_subtitulo='')
        fc.procesar_reglas_dm(self.contacto(), 'quiero el precio', 'st1')
        self.assertEqual(self.servicio.claves(), ['tarjeta'])

    def test_regla_de_historia_no_atrapa_comentarios(self):
        from whatsapp.models import ComentarioSocial
        self.historia('st1')
        self.regla_historia()
        self.regla(media_id=asistente.MEDIA_SOLO_MENCION, keywords='', disparar_por_mencion=True, tarjeta_titulo='', tarjeta_subtitulo='')
        comentario = self.comentario('quiero el precio', media='777')
        self.assertIsNone(fc.procesar_reglas_comentario(comentario))
        self.assertEqual(self.servicio.llamadas, [])
        self.assertEqual(ComentarioSocial.objects.get(pk=comentario.pk).regla_id, None)


class MencionTest(ConBase):
    def regla_mencion(self, **datos):
        valores = {'media_id': asistente.MEDIA_SOLO_MENCION, 'keywords': '', 'disparar_por_mencion': True,
                   'tarjeta_titulo': '', 'tarjeta_subtitulo': ''}
        valores.update(datos)
        return self.regla(**valores)

    def test_responde_una_vez_al_dia_por_persona(self):
        regla = self.regla_mencion()
        contacto = self.contacto()
        self.assertTrue(fc.procesar_reglas_mencion(contacto))
        self.assertFalse(fc.procesar_reglas_mencion(contacto))
        otra = self.contacto(contacto_numero='u10', from_number='u10@s.whatsapp.net', external_id='u10')
        self.assertTrue(fc.procesar_reglas_mencion(otra))
        regla.refresh_from_db()
        self.assertEqual((len(self.servicio.llamadas), regla.usos), (2, 2))

    def test_sin_regla_o_con_la_regla_pausada_no_responde(self):
        contacto = self.contacto()
        self.assertFalse(fc.procesar_reglas_mencion(contacto))
        self.regla_mencion(activa=False)
        self.assertFalse(fc.procesar_reglas_mencion(contacto))
        self.assertEqual(self.servicio.llamadas, [])

    def test_ignora_a_la_propia_cuenta_y_a_otras_redes(self):
        self.regla_mencion()
        propia = self.contacto(contacto_numero='ig1', from_number='ig1@s.whatsapp.net', external_id='ig1')
        self.assertFalse(fc.procesar_reglas_mencion(propia))
        messenger = self.contacto(contacto_numero='m1', from_number='m1@s.whatsapp.net', external_id='m1', canal='messenger')
        self.assertFalse(fc.procesar_reglas_mencion(messenger))
        self.assertEqual(self.servicio.llamadas, [])

    def test_si_meta_la_rechaza_queda_en_el_log_y_devuelve_falso(self):
        self.servicio = ServicioFalso(texto=RECHAZO_GRAPH)
        self.regla_mencion()
        with self.assertLogs('whatsapp.funciones_comentarios', level='WARNING') as registro:
            self.assertFalse(fc.procesar_reglas_mencion(self.contacto()))
        self.assertIn('mención', ' '.join(registro.output))

    def test_la_regla_con_tarjeta_responde_con_tarjeta(self):
        self.regla_mencion(tarjeta_titulo='Gracias', tarjeta_subtitulo='')
        self.assertTrue(fc.procesar_reglas_mencion(self.contacto()))
        self.assertEqual(self.servicio.claves(), ['tarjeta'])


class WebhookTest(SimpleTestCase):
    def mensaje(self, **msg):
        return {'sender': {'id': 'u1'}, 'timestamp': 1700000000000, 'message': {'mid': 'mid1', **msg}}

    def test_respuesta_a_historia_trae_el_id(self):
        eventos = webhook._social_a_eventos_internos(self.mensaje(text='precio', reply_to={'story': {'id': 'st1', 'url': 'https://x'}}), 'instagram')
        self.assertEqual([(e['_story_id'], e['message']['conversation']) for e in eventos], [('st1', 'precio')])
        self.assertNotIn('_mencion_historia', eventos[0])

    def test_mensaje_normal_no_trae_marcas(self):
        evento, = webhook._social_a_eventos_internos(self.mensaje(text='hola'), 'instagram')
        self.assertNotIn('_story_id', evento)
        self.assertNotIn('_mencion_historia', evento)

    def test_mencion_con_imagen(self):
        eventos = webhook._social_a_eventos_internos(self.mensaje(attachments=[{'type': 'story_mention', 'payload': {'url': 'https://cdn/x.jpg?a=1'}}]), 'instagram')
        self.assertEqual(len(eventos), 1)
        self.assertTrue(eventos[0]['_mencion_historia'])
        self.assertEqual((eventos[0]['mediaType'], eventos[0]['caption']), ('imageMessage', 'Mención en una historia'))

    def test_mencion_con_video(self):
        evento, = webhook._social_a_eventos_internos(self.mensaje(attachments=[{'type': 'story_mention', 'payload': {'url': 'https://cdn/x.mp4?a=1'}}]), 'instagram')
        self.assertEqual(evento['mediaType'], 'videoMessage')

    def test_mencion_sin_direccion_igual_se_marca(self):
        evento, = webhook._social_a_eventos_internos(self.mensaje(attachments=[{'type': 'story_mention', 'payload': {}}]), 'instagram')
        self.assertTrue(evento['_mencion_historia'])

    def test_un_adjunto_normal_no_es_mencion(self):
        evento, = webhook._social_a_eventos_internos(self.mensaje(attachments=[{'type': 'image', 'payload': {'url': 'https://cdn/x.jpg'}}]), 'instagram')
        self.assertNotIn('_mencion_historia', evento)
        self.assertEqual(evento['mediaType'], 'imageMessage')

    def test_el_pipeline_pasa_el_id_de_la_historia_y_la_mencion(self):
        fuente = leer('whatsapp/procesar_mensaje.py')
        self.assertIn("procesar_reglas_dm(contacto, message_text, event_data.get('_story_id') or '')", fuente)
        self.assertIn("event_data.get('_mencion_historia') and contacto.canal == 'instagram'", fuente)


@override_settings(URL_GENERAL='https://sitio.test', MEDIA_URL='/media/')
class VistaTest(ConBase):
    def setUp(self):
        super().setUp()
        self.carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(self.carpeta.cleanup)
        self.ajustes = override_settings(MEDIA_ROOT=self.carpeta.name)
        self.ajustes.enable()
        self.addCleanup(self.ajustes.disable)
        self.fabrica = RequestFactory()

    def post(self, canal='instagram', usuario=None, **datos):
        request = self.fabrica.post('/instagram/reglas-comentarios/', datos)
        request.user = usuario or self.yo
        respuesta = vista.reglasComentariosView(request, canal)
        return json.loads(respuesta.content)

    def datos(self, **extra):
        datos = {'action': 'add', 'sesion_id': str(self.sesion.pk), 'nombre': 'Tarjeta', 'keywords': 'precio',
                 'mensaje_dm': 'Respaldo', 'respuesta_publica': 'Listo', 'tarjeta_titulo': 'Lista de precios',
                 'tarjeta_subtitulo': 'Toca el botón', 'tarjeta_imagen': png(), 'activa': 'on', 'acepto': '1'}
        datos.update(extra)
        return datos

    def test_crea_regla_con_tarjeta_e_imagen(self):
        from whatsapp.models import ReglaComentario
        respuesta = self.post(**self.datos())
        self.assertFalse(respuesta['error'], respuesta)
        regla = ReglaComentario.objects.get()
        self.assertEqual((regla.tarjeta_titulo, regla.tarjeta_subtitulo, regla.tiene_tarjeta()), ('Lista de precios', 'Toca el botón', True))
        self.assertTrue(regla.tarjeta_imagen.name.startswith('reglas_tarjetas/'))
        self.assertTrue(os.path.exists(regla.tarjeta_imagen.path))

    def test_extension_y_contenido_se_validan(self):
        from whatsapp.models import ReglaComentario
        for archivo in (SimpleUploadedFile('a.gif', b'GIF89a', content_type='image/gif'),
                        SimpleUploadedFile('a.png', b'no soy una imagen', content_type='image/png'),
                        SimpleUploadedFile('a.exe', b'MZ', content_type='application/octet-stream'),
                        SimpleUploadedFile('a.svg', b'<svg onload=alert(1)></svg>', content_type='image/svg+xml')):
            respuesta = self.post(**self.datos(tarjeta_imagen=archivo))
            self.assertEqual(respuesta, {'error': True, 'message': vista.TEXTO_IMAGEN}, archivo.name)
        self.assertEqual(ReglaComentario.objects.count(), 0)
        self.assertEqual(os.listdir(self.carpeta.name), [])

    def test_se_valida_el_formato_real_y_no_solo_la_extension(self):
        from whatsapp.models import ReglaComentario
        engañadas = [imagen('foto.jpg', 'WEBP'), imagen('foto.png', 'WEBP'), imagen('foto.jpg', 'GIF'), imagen('foto.png', 'JPEG'),
                     imagen('foto.jpeg', 'PNG'), imagen('foto.jpg', 'BMP')]
        for archivo in engañadas:
            respuesta = self.post(**self.datos(tarjeta_imagen=archivo))
            self.assertEqual(respuesta, {'error': True, 'message': vista.TEXTO_IMAGEN}, archivo.name)
        self.assertEqual(ReglaComentario.objects.count(), 0)
        for nombre, formato in (('a.jpg', 'JPEG'), ('b.JPEG', 'JPEG'), ('c.png', 'PNG')):
            respuesta = self.post(**self.datos(nombre=nombre, tarjeta_imagen=imagen(nombre, formato)))
            self.assertFalse(respuesta['error'], (nombre, respuesta))
        self.assertEqual(ReglaComentario.objects.count(), 3)

    def test_imagen_de_mas_de_3_mb_se_rechaza(self):
        grande = SimpleUploadedFile('g.png', png().read() + b'0' * (3 * 1024 * 1024 + 10), content_type='image/png')
        respuesta = self.post(**self.datos(tarjeta_imagen=grande))
        self.assertEqual(respuesta, {'error': True, 'message': vista.TEXTO_IMAGEN})

    def test_la_tarjeta_pide_titulo_y_respaldo(self):
        self.assertIn('título', self.post(**self.datos(tarjeta_titulo=''))['message'])
        sin_titulo = self.datos(tarjeta_titulo='', tarjeta_imagen='')
        self.assertIn('título', self.post(**sin_titulo)['message'])
        self.assertIn('Mensaje DM', self.post(**self.datos(mensaje_dm=''))['message'])
        self.assertIn('80', self.post(**self.datos(tarjeta_titulo='x' * 81))['message'])
        self.assertIn('80', self.post(**self.datos(tarjeta_subtitulo='x' * 81))['message'])

    def test_cambiar_imagen_borra_la_anterior_y_quitar_la_borra(self):
        from whatsapp.models import ReglaComentario
        self.post(**self.datos())
        regla = ReglaComentario.objects.get()
        vieja = regla.tarjeta_imagen.path
        cambio = self.datos(action='change', pk=str(regla.pk), tarjeta_imagen=png('nueva.png'))
        self.assertFalse(self.post(**cambio)['error'])
        regla.refresh_from_db()
        self.assertFalse(os.path.exists(vieja))
        self.assertTrue(os.path.exists(regla.tarjeta_imagen.path))
        nueva = regla.tarjeta_imagen.path
        quitar = self.datos(action='change', pk=str(regla.pk), tarjeta_imagen='', quitar_imagen='on')
        self.assertFalse(self.post(**quitar)['error'])
        regla.refresh_from_db()
        self.assertEqual(regla.tarjeta_imagen.name, '')
        self.assertFalse(os.path.exists(nueva))

    def test_editar_sin_subir_conserva_la_imagen(self):
        from whatsapp.models import ReglaComentario
        self.post(**self.datos())
        regla = ReglaComentario.objects.get()
        nombre = regla.tarjeta_imagen.name
        self.assertFalse(self.post(**self.datos(action='change', pk=str(regla.pk), tarjeta_imagen='', nombre='Nuevo'))['error'])
        regla.refresh_from_db()
        self.assertEqual((regla.nombre, regla.tarjeta_imagen.name), ('Nuevo', nombre))

    def test_regla_ajena_no_se_edita(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ReglaComentario
        self.post(**self.datos())
        regla = ReglaComentario.objects.get()
        otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True)
        respuesta = self.post(usuario=otro, **self.datos(action='change', pk=str(regla.pk), tarjeta_imagen=''))
        self.assertEqual(respuesta, {'error': True, 'message': 'Regla no encontrada.'})

    def test_menciones_solo_en_instagram_y_con_mensaje(self):
        self.assertFalse(self.post(**self.datos(disparar_por_mencion='on', tarjeta_imagen=''))['error'])
        self.assertIn('Mensaje DM', self.post(**self.datos(disparar_por_mencion='on', mensaje_dm='', tarjeta_titulo='', tarjeta_imagen='', tarjeta_subtitulo=''))['message'])

    def test_asistente_crea_regla_de_historia_sin_palabra_y_con_dm_forzado(self):
        from whatsapp.models import ReglaComentario
        self.historia('st1')
        datos = self.datos(asistente='1', media_id='st1', keywords='', respuesta_publica='', tarjeta_titulo='', tarjeta_subtitulo='', tarjeta_imagen='')
        respuesta = self.post(**datos)
        self.assertFalse(respuesta['error'], respuesta)
        regla = ReglaComentario.objects.get()
        self.assertEqual((regla.media_id, regla.disparar_por_dm, regla.orden, regla.keywords), ('st1', True, asistente.ORDEN_PUBLICACION, ''))

    def test_asistente_exige_palabra_si_no_es_historia_ni_mencion(self):
        datos = self.datos(asistente='1', media_id='555', keywords='', tarjeta_titulo='', tarjeta_subtitulo='', tarjeta_imagen='')
        self.assertIn('palabra clave', self.post(**datos)['message'])

    def test_asistente_crea_regla_de_menciones(self):
        from whatsapp.models import ReglaComentario
        datos = self.datos(asistente='1', media_id=asistente.MEDIA_SOLO_MENCION, keywords='', respuesta_publica='', tarjeta_titulo='',
                           tarjeta_subtitulo='', tarjeta_imagen='')
        respuesta = self.post(**datos)
        self.assertFalse(respuesta['error'], respuesta)
        regla = ReglaComentario.objects.get()
        self.assertEqual((regla.disparar_por_mencion, regla.disparar_por_dm, regla.orden), (True, False, asistente.ORDEN_TODAS))

    def test_regla_manual_sin_palabra_con_dm_sigue_prohibida_si_no_es_de_historia(self):
        datos = self.datos(keywords='', disparar_por_dm='on', tarjeta_titulo='', tarjeta_subtitulo='', tarjeta_imagen='', media_id='555')
        self.assertIn('palabras clave', self.post(**datos)['message'])

    def test_historias_vigentes_solo_instagram_activas_y_con_https(self):
        self.historia('vieja', vigente=False)
        self.historia('segura', imagen_url='https://cdn.ejemplo.com/a.jpg')
        self.historia('insegura', imagen_url='http://cdn.ejemplo.com/b.jpg')
        historias = asistente.historias_vigentes(self.sesion)
        self.assertEqual(sorted(h['id'] for h in historias), ['insegura', 'segura'])
        self.assertEqual({h['id']: h['imagen'] for h in historias}, {'segura': 'https://cdn.ejemplo.com/a.jpg', 'insegura': ''})
        self.assertTrue(all(h['fecha'].startswith('vence en') for h in historias))

    def test_el_endpoint_de_publicaciones_incluye_las_historias_aunque_falle_graph(self):
        from whatsapp import publicaciones_unificadas as pub
        self.historia('st1')
        request = self.fabrica.get('/instagram/reglas-comentarios/', {'action': 'publicaciones', 'sesion_id': str(self.sesion.pk)})
        request.user = self.yo
        with mock.patch.object(pub, 'publicaciones_en_vivo', return_value={self.sesion.pk: {'error': 'Meta no respondió a tiempo.'}}):
            respuesta = json.loads(vista.reglasComentariosView(request, 'instagram').content)
        self.assertTrue(respuesta['error'])
        self.assertEqual([h['id'] for h in respuesta['historias']], ['st1'])


class MigracionTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def test_comprobaciones_de_django(self):
        from django.core.checks import run_checks
        errores = [e for e in run_checks() if e.level >= 40]
        self.assertEqual(errores, [])

    def test_desde_0077_solo_aparecen_las_cuatro_columnas_de_la_regla(self):
        from django.apps import apps
        from django.db import connection
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ProjectState
        cargador = MigrationLoader(connection)
        desde = cargador.project_state([('whatsapp', '0077_actividadpipeline')])
        hasta = cargador.project_state([('whatsapp', '0078_tarjeta_menciones_regla')])
        cambios = MigrationAutodetector(desde, hasta).changes(graph=cargador.graph)
        operaciones = [op for migracion in cambios.get('whatsapp', []) for op in migracion.operations]
        self.assertEqual(sorted((type(op).__name__, op.model_name, op.name) for op in operaciones),
                         [('AddField', 'reglacomentario', 'disparar_por_mencion'),
                          ('AddField', 'reglacomentario', 'tarjeta_imagen'), ('AddField', 'reglacomentario', 'tarjeta_subtitulo'),
                          ('AddField', 'reglacomentario', 'tarjeta_titulo')])
        nombres = {nombre for (app, nombre) in desde.models if app == 'whatsapp'}
        self.assertLessEqual({'notainterna', 'actividadpipeline'}, nombres)
        self.assertLessEqual({'notainterna', 'actividadpipeline'}, {m._meta.model_name for m in apps.get_app_config('whatsapp').get_models()})

    def test_modelos_y_migraciones_coinciden(self):
        from django.apps import apps
        from django.db import connection
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ProjectState
        cargador = MigrationLoader(connection)
        cambios = MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(apps)).changes(graph=cargador.graph)
        self.assertEqual(cambios.get('whatsapp'), None, [op.describe() for m in cambios.get('whatsapp', []) for op in m.operations])

    def test_la_migracion_0078_depende_de_0077_y_solo_agrega_cuatro_columnas(self):
        from django.db import connection
        from django.db.migrations.loader import MigrationLoader
        cargador = MigrationLoader(connection)
        migracion = cargador.graph.nodes[('whatsapp', '0078_tarjeta_menciones_regla')]
        self.assertEqual(sorted(migracion.dependencies), [('whatsapp', '0077_actividadpipeline')])
        self.assertEqual(sorted((op.__class__.__name__, op.name) for op in migracion.operations),
                         [('AddField', 'disparar_por_mencion'), ('AddField', 'tarjeta_imagen'),
                          ('AddField', 'tarjeta_subtitulo'), ('AddField', 'tarjeta_titulo')])
        self.assertEqual(len(cargador.graph.leaf_nodes('whatsapp')), 1)
        self.assertIn(('whatsapp', '0078_tarjeta_menciones_regla'), cargador.graph.forwards_plan(cargador.graph.leaf_nodes('whatsapp')[0]))

    def test_las_columnas_existen_con_su_valor_por_defecto(self):
        from django.db import connection
        from whatsapp.models import ReglaComentario
        with connection.cursor() as cursor:
            columnas = {c.name for c in connection.introspection.get_table_description(cursor, 'whatsapp_reglacomentario')}
        self.assertLessEqual({'tarjeta_imagen', 'tarjeta_titulo', 'tarjeta_subtitulo', 'disparar_por_mencion'}, columnas)
        for nombre, largo in (('tarjeta_imagen', 100), ('tarjeta_titulo', 80), ('tarjeta_subtitulo', 80)):
            self.assertEqual(ReglaComentario._meta.get_field(nombre).max_length, largo, nombre)
        self.assertEqual(ReglaComentario._meta.get_field('disparar_por_mencion').default, False)

    def test_el_sql_a_mano_coincide_con_la_migracion(self):
        sql = leer('../lote_ig23_migracion.sql') if os.path.exists(os.path.join(RAIZ, '../lote_ig23_migracion.sql')) else None
        if sql is None:
            self.skipTest('El SQL vive junto a los parches, fuera del árbol.')
        altas = re.findall(r'ADD COLUMN "(\w+)" (\w+(?:\(\d+\))?) DEFAULT (\S+) NOT NULL', sql)
        self.assertEqual(sorted(altas), sorted([('disparar_por_mencion', 'boolean', 'false'), ('tarjeta_imagen', 'varchar(100)', "''"),
                                                ('tarjeta_titulo', 'varchar(80)', "''"), ('tarjeta_subtitulo', 'varchar(80)', "''")]))
        self.assertEqual(sql.count('DROP DEFAULT'), 4)


class ArchivosTest(SimpleTestCase):
    def test_sin_comentarios_ni_outline_en_lo_nuevo(self):
        listado = leer('whatsapp/templates/whatsapp/reglas_comentarios/listado.html')
        asistente_html = leer('whatsapp/templates/whatsapp/reglas_comentarios/_asistente.html')
        for texto in (listado, asistente_html):
            self.assertNotIn('<!--', texto)
            self.assertNotIn('{#', texto)
            self.assertNotIn('<style', texto)
            self.assertNotIn('btn-outline', texto)
        for ruta in ('static/js/whatsapp/asistente_reglas.js', 'static/js/whatsapp/reglas_comentarios.js'):
            js = leer(ruta)
            self.assertIsNone(re.search(r'(^|[^:"\'])//\s', js, re.M), ruta)
            self.assertNotIn('/*', js)
            self.assertNotIn('innerHTML', js)
        for ruta in ('static/css/whatsapp/asistente_reglas.css', 'static/css/whatsapp/reglas_comentarios.css'):
            self.assertNotIn('/*', leer(ruta))

    def test_el_formulario_sube_archivos_y_las_versiones_subieron(self):
        listado = leer('whatsapp/templates/whatsapp/reglas_comentarios/listado.html')
        self.assertIn('enctype="multipart/form-data"', leer('whatsapp/templates/whatsapp/reglas_comentarios/_modal_regla.html'))
        for version in ('asistente_reglas.css?v1.5', 'asistente_reglas.js?v1.3', 'reglas_comentarios.css?v1.3', 'reglas_comentarios.js?v1.7'):
            self.assertIn(version, listado)

    def test_nada_de_human_agent(self):
        for ruta in ('whatsapp/funciones_comentarios.py', 'meta/instagram.py', 'whatsapp/asistente_reglas.py'):
            self.assertNotIn('human_agent', leer(ruta).lower().replace("'human_agent'", ''))
            self.assertNotIn('HUMAN_AGENT', leer(ruta))

    def test_la_tarjeta_va_como_plantilla_generica(self):
        fuente = leer('meta/instagram.py')
        self.assertIn("'template_type': 'generic'", fuente)
        self.assertIn('def enviar_tarjeta_desde_comentario', fuente)
        self.assertIn("'subtitle'", fuente)


if __name__ == '__main__':
    import unittest
    unittest.main()
