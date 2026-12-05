"""Pruebas de seguridad de la API v1 (`whatsapp/api_rest.py`, docs/SEGURIDAD.md §2.18): token por
conversación del webhook `conversaciones/<id>/enviar/` y clave global comparada en tiempo constante.

Sin base de datos ni red: se sustituyen las consultas, el servicio de envío y el channel layer, y
cualquier intento de abrir la base o de hacer una petición HTTP hace fallar la prueba. Ningún
mensaje sale. Con el Python del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest whatsapp.test_api_rest_seguridad -v
"""
import hmac
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

import requests
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.backends.base.base import BaseDatabaseWrapper
from django.test import RequestFactory, override_settings

from whatsapp import api_rest
from whatsapp.models import ConversacionWhatsApp, MensajeWhatsApp

CLAVE_PLATAFORMA = 'clave-de-prueba-de-la-plataforma'
CONV_ID = 41


class SinBaseNiRed(unittest.TestCase):
    def setUp(self):
        self.intentos = []

        def bloquear_base(conexion):
            self.intentos.append('base:' + conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        def bloquear_red(sesion_http, metodo, url, *args, **kwargs):
            self.intentos.append('red:{} {}'.format(metodo, url))
            raise AssertionError('La prueba intentó una petición HTTP')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True,
                                        side_effect=bloquear_base))
        self.parchear(mock.patch.object(requests.Session, 'request', autospec=True, side_effect=bloquear_red))
        self.fabrica = RequestFactory()

    def tearDown(self):
        self.assertEqual(self.intentos, [], 'Se intentó usar la base o la red')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado


class _EscenarioConversacion(SinBaseNiRed):
    def setUp(self):
        super().setUp()
        sesion = SimpleNamespace(id=7, session_id='s-7', numero='593900000000', es_baileys=False, activo=True)
        contacto = SimpleNamespace(sesion=sesion, from_number='593911111111')
        self.conv = SimpleNamespace(id=CONV_ID, pk=CONV_ID, contacto=contacto, conversacion_finalizada=False)
        self.objetos = self.parchear(mock.patch.object(ConversacionWhatsApp, 'objects', mock.Mock()))
        self.objetos.select_related.return_value.get.return_value = self.conv
        self.servicio = mock.Mock()
        self.servicio.send_text_message.return_value = {'success': True, 'message_id': 'wamid.prueba'}
        self.obtener_servicio = self.parchear(mock.patch.object(api_rest, 'get_whatsapp_service',
                                                                return_value=self.servicio))
        self.mensajes = self.parchear(mock.patch.object(MensajeWhatsApp, 'objects', mock.Mock()))
        self.mensajes.create.return_value = mock.Mock(id=900)
        self.parchear(mock.patch('channels.layers.get_channel_layer', return_value=None))

    def enviar(self, token=None, conv_id=CONV_ID, **datos):
        ruta = '/whatsapp/api/v1/conversaciones/{}/enviar/'.format(conv_id)
        if token is not None:
            ruta += '?token=' + token
        return api_rest.conversacion_enviar(self.fabrica.post(ruta, data=datos or {'texto': 'hola'}), conv_id)

    def assert_nada_enviado(self):
        self.objetos.select_related.assert_not_called()
        self.servicio.send_text_message.assert_not_called()
        self.servicio.send_media_message.assert_not_called()


class TokenConversacionTest(_EscenarioConversacion):
    def test_token_largo_distinto_por_conversacion_y_estable(self):
        token = api_rest.token_conversacion(CONV_ID)
        self.assertRegex(token, r'^[0-9a-f]{64}$')
        self.assertEqual(token, api_rest.token_conversacion(str(CONV_ID)))
        self.assertNotEqual(token, api_rest.token_conversacion(CONV_ID + 1))
        self.assertEqual(api_rest.ruta_webhook_conversacion(CONV_ID),
                         '/whatsapp/api/v1/conversaciones/{}/enviar/?token={}'.format(CONV_ID, token))

    def test_sin_token_o_invalido_401_sin_buscar_la_conversacion(self):
        for token in (None, '', 'x' * 64, api_rest.token_conversacion(CONV_ID + 1),
                      api_rest.token_conversacion(CONV_ID).upper()):
            with self.subTest(token=token):
                respuesta = self.enviar(token)
                self.assertEqual(respuesta.status_code, 401)
                self.assertEqual(json.loads(respuesta.content)['error'], 'unauthorized')
        self.assert_nada_enviado()

    def test_respuesta_igual_exista_o_no_la_conversacion(self):
        a, b = self.enviar('malo', conv_id=CONV_ID), self.enviar('malo', conv_id=99999999)
        self.assertEqual((a.status_code, a.content), (b.status_code, b.content))
        self.assert_nada_enviado()

    def test_comparacion_en_tiempo_constante(self):
        with mock.patch('whatsapp.api_rest.hmac.compare_digest', wraps=hmac.compare_digest) as comparar:
            self.enviar('y' * 64)
        comparar.assert_called_once()

    def test_falla_cerrada_si_no_se_puede_calcular_el_token(self):
        with mock.patch.object(api_rest, 'salted_hmac', side_effect=RuntimeError('sin SECRET_KEY')):
            self.assertEqual(self.enviar('cualquiera').status_code, 401)
        self.assert_nada_enviado()

    def test_con_token_valido_envia_por_el_servicio_simulado(self):
        respuesta = self.enviar(api_rest.token_conversacion(CONV_ID))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(json.loads(respuesta.content)['success'])
        self.servicio.send_text_message.assert_called_once()

    def test_archivo_con_extension_no_permitida_o_grande_no_se_envia(self):
        token = api_rest.token_conversacion(CONV_ID)
        for archivo in (SimpleUploadedFile('pagina.html', b'<script></script>', content_type='text/html'),
                        SimpleUploadedFile('dibujo.svg', b'<svg/>', content_type='image/svg+xml'),
                        SimpleUploadedFile('grande.pdf', b'x' * (api_rest.MAX_KB_ARCHIVO_WEBHOOK * 1024 + 1),
                                           content_type='application/pdf')):
            with self.subTest(archivo=archivo.name):
                respuesta = self.enviar(token, texto='hola', archivo=archivo)
                self.assertEqual(respuesta.status_code, 400)
                self.assertEqual(json.loads(respuesta.content)['error'], 'archivo_invalido')
        self.servicio.send_text_message.assert_not_called()
        self.servicio.send_media_message.assert_not_called()


class TokenPorCabeceraYAccionDelChatTest(_EscenarioConversacion):
    def test_token_por_cabecera_x_webhook_token(self):
        request = self.fabrica.post('/whatsapp/api/v1/conversaciones/{}/enviar/'.format(CONV_ID), data={'texto': 'hola'},
                                    HTTP_X_WEBHOOK_TOKEN=api_rest.token_conversacion(CONV_ID))
        self.assertEqual(api_rest.conversacion_enviar(request, CONV_ID).status_code, 200)
        request = self.fabrica.post('/whatsapp/api/v1/conversaciones/{}/enviar/'.format(CONV_ID), data={'texto': 'hola'},
                                    HTTP_X_WEBHOOK_TOKEN='malo')
        self.assertEqual(api_rest.conversacion_enviar(request, CONV_ID).status_code, 401)

    def test_ruta_solo_para_dueno_supervisor_o_superusuario(self):
        roles = {1: 'supervisor', 2: 'supervisor', 3: 'asesor'}
        self.conv.contacto.sesion.rol_de_usuario = lambda usuario: roles.get(usuario.id)
        self.objetos.select_related.return_value.filter.return_value.first.return_value = self.conv
        esperada = api_rest.ruta_webhook_conversacion(CONV_ID)
        for uid, superusuario, permitido in ((1, False, True), (2, False, True), (9, True, True),
                                             (3, False, False), (4, False, False)):
            with self.subTest(usuario=uid):
                usuario = SimpleNamespace(id=uid, is_superuser=superusuario)
                self.assertEqual(api_rest.ruta_webhook_para(usuario, CONV_ID), esperada if permitido else None)

    def test_id_inexistente_o_invalido_igual_que_ajeno(self):
        self.objetos.select_related.return_value.filter.return_value.first.return_value = None
        usuario = SimpleNamespace(id=1, is_superuser=False)
        for pk in (99999999, 'abc', None):
            with self.subTest(pk=pk):
                self.assertIsNone(api_rest.ruta_webhook_para(usuario, pk))


class ClaveGlobalApiV1Test(SinBaseNiRed):
    """`_autorizar`: misma respuesta y mismo límite que antes; solo cambia la comparación."""

    def setUp(self):
        super().setUp()
        ajustes = override_settings(NODE_SECRET_KEY=CLAVE_PLATAFORMA)
        ajustes.enable()
        self.addCleanup(ajustes.disable)

    def peticion(self, clave=None):
        cabeceras = {'HTTP_X_API_KEY': clave} if clave is not None else {}
        return self.fabrica.post('/whatsapp/api/v1/mensajes/enviar/', content_type='application/json',
                                 data=json.dumps({'sesion_id': 99999999, 'destino': '000', 'texto': 'x'}), **cabeceras)

    def assert_rechazada(self, respuesta):
        self.assertEqual(respuesta.status_code, 401)
        self.assertEqual(json.loads(respuesta.content), {'error': 'unauthorized'})

    def test_sin_clave_o_con_clave_ajena_no_se_envia(self):
        for clave in (None, '', 'clave-ajena', CLAVE_PLATAFORMA + 'x'):
            with self.subTest(clave=clave):
                self.assert_rechazada(api_rest.enviar_mensaje(self.peticion(clave)))

    def test_comparacion_en_tiempo_constante(self):
        with mock.patch('whatsapp.api_rest.hmac.compare_digest', wraps=hmac.compare_digest) as comparar:
            self.assert_rechazada(api_rest._autorizar(self.peticion('x' * len(CLAVE_PLATAFORMA))))
        comparar.assert_called_once()
        self.assertIsNone(api_rest._autorizar(self.peticion(CLAVE_PLATAFORMA)))

    def test_falla_cerrada_sin_clave_configurada(self):
        for configurada in ('', None):
            with self.subTest(NODE_SECRET_KEY=configurada), override_settings(NODE_SECRET_KEY=configurada):
                self.assert_rechazada(api_rest._autorizar(self.peticion('')))
                self.assert_rechazada(api_rest._autorizar(self.peticion('None')))


if __name__ == '__main__':
    unittest.main()
