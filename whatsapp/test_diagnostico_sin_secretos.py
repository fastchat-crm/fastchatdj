"""Errores de red de Graph sin token ni App Secret: el texto de `requests` trae la URL con la query y ninguna respuesta,
pantalla ni log debe repetirlo. Sin base de datos y sin llamar a Meta:
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_diagnostico_sin_secretos
"""
import json
import logging
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

import requests  # noqa: E402
from django.test import RequestFactory, SimpleTestCase  # noqa: E402

TOKEN = 'EAAFICTICIOTOKENPAGINA123'
SECRETO = 'secretoficticiodelaapp456'
APP_ID = '123456789012345'
APP = 'meta.credenciales.get_meta_app_credentials'
FUGAS = (TOKEN, SECRETO, f'{APP_ID}%7C', f'{APP_ID}|')


def caida(*_args, **_kwargs):
    raise requests.ConnectionError(
        "HTTPSConnectionPool(host='graph.facebook.com', port=443): Max retries exceeded with url: "
        f"/v21.0/debug_token?input_token={TOKEN}&access_token={APP_ID}%7C{SECRETO} (Caused by NewConnectionError("
        "'Failed to establish a new connection: [Errno 111] Connection refused'))")


class SinSecretos(SimpleTestCase):
    def setUp(self):
        for objetivo in (mock.patch(APP, return_value=(APP_ID, SECRETO)), mock.patch('requests.get', side_effect=caida),
                         mock.patch('requests.post', side_effect=caida), mock.patch('requests.request', side_effect=caida)):
            objetivo.start()
            self.addCleanup(objetivo.stop)

    def limpio(self, valor, donde):
        texto = valor if isinstance(valor, str) else json.dumps(valor, default=str, ensure_ascii=False)
        for fuga in FUGAS:
            self.assertNotIn(fuga, texto, donde)
        return texto

    def respuesta(self, respuesta, donde):
        return self.limpio(respuesta.content.decode(), donde)


class DiagnosticoTest(SinSecretos):
    def test_scopes_del_token_devuelve_un_texto_fijo_y_registra_solo_el_tipo(self):
        from whatsapp.diagnostico_social import scopes_del_token
        with self.assertLogs('whatsapp.diagnostico_social', logging.WARNING) as registro:
            permisos, error = scopes_del_token(TOKEN)
        self.assertEqual(permisos, [])
        self.assertEqual(error, 'No se pudo consultar los permisos del token: Meta no respondió. '
                                'Inténtalo de nuevo en unos minutos.')
        self.limpio(registro.output, 'log')
        self.assertIn('ConnectionError', ' '.join(registro.output))

    def test_diagnosticar_conexion_de_facebook_e_instagram_no_muestra_secretos(self):
        from whatsapp.diagnostico_social import diagnosticar_conexion
        config = SimpleNamespace(access_token=TOKEN, page_id='101', ig_user_id='1784', webhook_verificado_en=None)
        for proveedor, servicio in (('messenger', 'MessengerService'), ('instagram', 'InstagramService')):
            sesion = SimpleNamespace(id=1, session_id='s1', proveedor=proveedor, config_messenger=config,
                                     config_instagram=config, estado='conectado', save=lambda **_k: None)
            with mock.patch(f'meta.instagram.{servicio}.obtener_perfil', return_value={'success': True, 'perfil': {'name': 'Demo'}}):
                diagnostico = diagnosticar_conexion(sesion)
            texto = self.limpio(diagnostico, proveedor)
            self.assertIn('Meta no respondió', texto)

    def test_el_error_general_del_diagnostico_es_un_texto_fijo(self):
        from whatsapp import diagnostico_social
        sesion = SimpleNamespace(id=1, proveedor='messenger')
        with mock.patch.object(diagnostico_social, '_diag_meta', side_effect=RuntimeError(f'url?access_token={TOKEN}')):
            diagnostico = diagnostico_social.diagnosticar_conexion(sesion)
        self.assertEqual(diagnostico['pasos'][0]['detalle'], 'Falló una consulta del diagnóstico (RuntimeError).')
        self.limpio(diagnostico, 'general')


class GraphTest(SinSecretos):
    def test_detectar_desde_el_token_en_facebook_e_instagram(self):
        from facebook.funciones_cuentas import autodetectar_desde_token as facebook
        from instagram.funciones_cuentas import autodetectar_desde_token as instagram
        for funcion in (facebook, instagram):
            resultado = funcion(TOKEN)
            self.assertFalse(resultado['success'])
            self.assertIn('ConnectionError', self.limpio(resultado, funcion.__module__))

    def test_perfiles_de_meta(self):
        from meta import perfiles
        config = SimpleNamespace(access_token=TOKEN, ig_user_id='1784', page_id='101')
        sesion = SimpleNamespace(id=1)
        self.limpio(perfiles.validar_instagram_desde_graph(sesion, config), 'instagram')
        self.limpio(perfiles.validar_messenger_desde_graph(sesion, config), 'messenger')
        self.limpio(perfiles._graph_get_usuario(TOKEN, '55', [['name']]), 'usuario')
        self.assertIn('ConnectionError', self.limpio(perfiles.diagnosticar_token(TOKEN), 'token'))

    def test_api_de_anuncios_sin_secretos_en_respuesta_ni_log(self):
        from whatsapp.services_ads import MetaAdsService
        servicio = MetaAdsService(SimpleNamespace(ad_account_id='act_1', ads_access_token=TOKEN, access_token=''))
        with self.assertLogs('whatsapp.services_ads', logging.WARNING) as registro:
            resultado = servicio._get('act_1/campaigns', {})
        self.assertTrue(resultado['error'])
        self.limpio(resultado, 'anuncios')
        self.limpio(registro.output, 'log anuncios')

    def test_suscripcion_del_webhook_con_el_app_token(self):
        from whatsapp import meta_diagnostico_view as vista
        pedido = RequestFactory().post('/whatsapp/sesiones/1/configurar-webhook/')
        pedido.user = SimpleNamespace(is_superuser=True, is_authenticated=True)
        config = SimpleNamespace(webhook_verify_token='verificacion')
        with mock.patch.object(vista, 'sesion_propia', return_value=SimpleNamespace(config_meta=config)), \
                mock.patch.object(vista, '_url_webhook_plataforma', return_value='https://ejemplo.invalid/webhook/'):
            respuesta = vista.meta_configurar_webhook_action(pedido, 1)
        self.assertIn('ConnectionError', self.respuesta(respuesta, 'webhook'))

    def test_error_general_de_las_pantallas_de_cuentas(self):
        from facebook import view_cuentas as facebook
        from instagram import view_cuentas as instagram
        from tiktok import view_cuentas as tiktok
        for modulo in (facebook, instagram, tiktok):
            pedido = RequestFactory().post('/x/', {'action': 'diagnostico', 'pk': '1'})
            pedido.user = SimpleNamespace(is_superuser=False, pk=1)
            fallo = requests.ConnectionError(f'url: /v21.0/me?access_token={APP_ID}%7C{SECRETO}&input_token={TOKEN}')
            with mock.patch.object(modulo, '_sesion_del_usuario', side_effect=fallo):
                respuesta = modulo._procesar_accion(pedido)
            texto = self.respuesta(respuesta, modulo.__name__)
            self.assertIn('access_token=***', texto)

    def test_pieza_de_prueba_tapa_token_y_secreto_al_imprimir(self):
        from scripts.pieza_de_prueba import _limpio
        sesion = SimpleNamespace(proveedor='messenger', config_messenger=SimpleNamespace(access_token=TOKEN))
        try:
            caida()
        except requests.ConnectionError as ex:
            self.limpio(_limpio(str(ex), sesion), 'pieza de prueba')
            self.limpio(_limpio(str(ex)), 'pieza de prueba sin cuenta')


class ChequeosTest(SimpleTestCase):
    def test_chequeos_de_django(self):
        from django.core.checks import run_checks
        from django.core.management.base import SystemCheckError
        errores = [m for m in run_checks() if m.is_serious()]
        if errores:
            raise SystemCheckError(errores)
