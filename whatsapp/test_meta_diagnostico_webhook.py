"""Pruebas de `meta_configurar_webhook_action` (docs/SEGURIDAD.md §2.19): solo un superusuario
reescribe el webhook de la app de Meta de la plataforma y la URL sale de `settings.URL_GENERAL`,
nunca del encabezado Host.

Sin base de datos ni llamadas a Meta: se sustituyen `sesion_propia`, las credenciales de la app
y `requests.post`, y cualquier intento de abrir la base o de salir a la red hace fallar la
prueba. Con el Python del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest whatsapp.test_meta_diagnostico_webhook -v
"""
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

import requests
from django.contrib.auth.models import AnonymousUser
from django.db.backends.base.base import BaseDatabaseWrapper
from django.test import RequestFactory, override_settings
from django.urls import include, path

from whatsapp import meta_diagnostico_view as vista

urlpatterns = [path('whatsapp/', include('whatsapp.urls'))]

RUTA = '/whatsapp/sesiones/5/configurar-webhook/'
SITIO = 'https://mensajeria.ejemplo.test'
URL_ESPERADA = SITIO + '/whatsapp/meta_webhook/'
HOST_ATACANTE = 'atacante.ejemplo.test'


class Usuario:
    is_authenticated = True

    def __init__(self, superusuario):
        self.is_superuser = superusuario
        self.pk = self.id = 7


def respuesta_graph(status=200):
    return SimpleNamespace(status_code=status, text='{"success": true}', json=lambda: {'success': True})


class ConfigurarWebhookTest(unittest.TestCase):
    """ALLOWED_HOSTS=['*'] (docs/SEGURIDAD.md §2.3) es el peor caso: Django acepta cualquier Host.

    `urlpatterns` de este módulo monta `whatsapp.urls` bajo `whatsapp/` como `fastchatdj/urls.py`,
    que no se importa porque al cargarse consulta la base (`db_table_exists`).
    """

    def setUp(self):
        ajustes = override_settings(URL_GENERAL=SITIO, ALLOWED_HOSTS=['*'], ROOT_URLCONF=__name__)
        ajustes.enable()
        self.addCleanup(ajustes.disable)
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
        self.config = SimpleNamespace(webhook_verify_token='token-de-la-sesion')
        self.sesion = SimpleNamespace(id=5, pk=5, config_meta=self.config)
        self.sesion_propia = self.parchear(mock.patch.object(vista, 'sesion_propia', return_value=self.sesion))
        self.credenciales = self.parchear(mock.patch('meta.credenciales.get_meta_app_credentials',
                                                     return_value=('111', 'secreto-de-la-app')))
        self.post_graph = self.parchear(mock.patch.object(vista.requests, 'post', return_value=respuesta_graph()))
        self.fabrica = RequestFactory()

    def tearDown(self):
        self.assertEqual(self.intentos, [], 'La vista intentó usar la base o la red')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def llamar(self, usuario, metodo='post'):
        request = getattr(self.fabrica, metodo)(RUTA, HTTP_HOST=HOST_ATACANTE)
        request.user = usuario
        return vista.meta_configurar_webhook_action(request, 5)

    def assert_nada_tocado(self):
        self.sesion_propia.assert_not_called()
        self.credenciales.assert_not_called()
        self.post_graph.assert_not_called()

    def test_dueno_no_superusuario_no_puede_reescribir_el_webhook(self):
        respuesta = self.llamar(Usuario(superusuario=False))
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(json.loads(respuesta.content)['ok'])
        self.assert_nada_tocado()

    def test_anonimo_va_al_login_sin_tocar_nada(self):
        respuesta = self.llamar(AnonymousUser())
        self.assertEqual(respuesta.status_code, 302)
        self.assert_nada_tocado()

    def test_get_de_superusuario_no_hace_nada(self):
        respuesta = self.llamar(Usuario(superusuario=True), metodo='get')
        self.assertEqual(json.loads(respuesta.content), {'ok': False, 'error': 'Solo POST.'})
        self.assert_nada_tocado()

    def test_superusuario_usa_la_url_del_sitio_y_no_el_host(self):
        respuesta = self.llamar(Usuario(superusuario=True))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(json.loads(respuesta.content)['ok'])
        self.post_graph.assert_called_once()
        url_graph = self.post_graph.call_args.args[0]
        params = self.post_graph.call_args.kwargs['params']
        self.assertTrue(url_graph.endswith('/111/subscriptions'))
        self.assertEqual(params['callback_url'], URL_ESPERADA)
        self.assertNotIn(HOST_ATACANTE, params['callback_url'])
        self.assertEqual(params['verify_token'], 'token-de-la-sesion')

    def test_sin_url_del_sitio_valida_no_se_llama_a_meta(self):
        for valor in ('', None, 'http://mensajeria.ejemplo.test', 'https://', 'mensajeria.ejemplo.test',
                      'https://alguien@mensajeria.ejemplo.test', 'https://[::1'):
            with self.subTest(URL_GENERAL=valor), override_settings(URL_GENERAL=valor):
                self.post_graph.reset_mock()
                respuesta = self.llamar(Usuario(superusuario=True))
                self.assertFalse(json.loads(respuesta.content)['ok'])
                self.post_graph.assert_not_called()

    def test_url_del_sitio_con_barra_final(self):
        with override_settings(URL_GENERAL=SITIO + '/'):
            self.assertEqual(vista._url_webhook_plataforma(), URL_ESPERADA)


if __name__ == '__main__':
    unittest.main()
