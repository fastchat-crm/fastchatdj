"""Pruebas de `/api/enviar-mensaje/` deshabilitada (docs/SEGURIDAD.md §2.18).

Sin base de datos ni red: cualquier intento de abrir la base o de hacer una petición HTTP
(a Node o a Meta, que es como se enviaría un mensaje) hace fallar la prueba. Con el Python
del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest seguridad.test_api_mensajeria -v
"""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

import requests
from django.db.backends.base.base import BaseDatabaseWrapper
from django.middleware.csrf import CsrfViewMiddleware
from django.test import RequestFactory, override_settings

from seguridad import api_mensajeria

RUTA = '/api/enviar-mensaje/'
CLAVE_PLATAFORMA = 'clave-de-prueba-de-la-plataforma'
CUERPO = {'idSesion': 99999999, 'numero': '593000000000', 'mensaje': 'prueba'}


class SinBaseNiRed(unittest.TestCase):
    """Anota y corta todo intento de abrir la base o de salir a la red."""

    def setUp(self):
        self.intentos = []

        def bloquear_base(conexion):
            self.intentos.append('base:' + conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        def bloquear_red(sesion_http, metodo, url, *args, **kwargs):
            self.intentos.append('red:{} {}'.format(metodo, url))
            raise AssertionError('La prueba intentó una petición HTTP')

        for parche in (
            mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear_base),
            mock.patch.object(requests.Session, 'request', autospec=True, side_effect=bloquear_red),
        ):
            parche.start()
            self.addCleanup(parche.stop)
        self.fabrica = RequestFactory()

    def tearDown(self):
        self.assertEqual(self.intentos, [], 'La vista intentó usar la base o la red')

    def post_json(self, cuerpo=None, **cabeceras):
        request = self.fabrica.post(RUTA, data=json.dumps(cuerpo or CUERPO),
                                    content_type='application/json', **cabeceras)
        return api_mensajeria.enviar_mensaje_view(request)

    def assert_deshabilitada(self, respuesta):
        self.assertEqual(respuesta.status_code, 410)
        datos = json.loads(respuesta.content)
        self.assertEqual(datos['status'], 'error')
        self.assertEqual(datos['api_v1'], '/whatsapp/api/v1/mensajes/enviar/')
        self.assertIn('/whatsapp/api/v1/mensajes/enviar/', datos['message'])
        return datos


class EnviarMensajeDeshabilitadoTest(SinBaseNiRed):
    def test_la_ruta_lleva_a_la_vista_deshabilitada(self):
        """Lectura estática: importar `fastchatdj/urls.py` consulta la base (`db_table_exists`)."""
        urls = Path(__file__).resolve().parent.parent / 'fastchatdj' / 'urls.py'
        fuente = urls.read_text(encoding='utf-8')
        self.assertIn('from seguridad.api_mensajeria import enviar_mensaje_view', fuente)
        self.assertRegex(fuente, r"path\('api/enviar-mensaje/',\s*enviar_mensaje_view,")

    def test_post_sin_credenciales_se_rechaza_sin_buscar_la_sesion(self):
        self.assert_deshabilitada(self.post_json())

    @override_settings(NODE_SECRET_KEY=CLAVE_PLATAFORMA)
    def test_con_clave_ajena_o_de_plataforma_tampoco_se_envia(self):
        self.assert_deshabilitada(self.post_json(HTTP_X_API_KEY='clave-ajena'))
        self.assert_deshabilitada(self.post_json(HTTP_X_API_KEY=CLAVE_PLATAFORMA))

    def test_respuesta_identica_exista_o_no_la_sesion_o_el_contacto(self):
        a = self.post_json({'idSesion': 1, 'numero': '593999999999', 'mensaje': 'x'})
        b = self.post_json({'idSesion': 99999999, 'numero': '000', 'mensaje': 'y'})
        self.assertEqual((a.status_code, a.content), (b.status_code, b.content))

    def test_formulario_get_y_cuerpo_invalido_tambien_responden_410(self):
        self.assert_deshabilitada(api_mensajeria.enviar_mensaje_view(self.fabrica.post(RUTA, data=CUERPO)))
        self.assert_deshabilitada(api_mensajeria.enviar_mensaje_view(self.fabrica.get(RUTA, data=CUERPO)))
        self.assert_deshabilitada(api_mensajeria.enviar_mensaje_view(
            self.fabrica.post(RUTA, data=b'\xff{no json', content_type='application/json')))

    def test_csrf_no_la_intercepta_y_el_cliente_recibe_el_410(self):
        request = self.fabrica.post(RUTA, data=json.dumps(CUERPO), content_type='application/json')
        csrf = CsrfViewMiddleware(lambda r: None)
        with self.assertLogs('django.security.csrf', level='WARNING'):
            self.assertEqual(csrf.process_view(request, lambda r: None, (), {}).status_code, 403)
        self.assertIsNone(csrf.process_view(request, api_mensajeria.enviar_mensaje_view, (), {}))


if __name__ == '__main__':
    unittest.main()
