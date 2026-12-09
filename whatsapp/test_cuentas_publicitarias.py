"""Pruebas de Campañas › Cuentas publicitarias (`whatsapp/cuentas_publicitarias.py`,
`whatsapp/view_cuentas_publicitarias.py`) y de la conexión `desde=pauta` de `facebook/login_meta.py`, sin red.

`requests.get` (Marketing API) y `requests.request` (OAuth) están parcheados con respuestas de Meta inventadas y
`whatsapp.estado_compartido` es un sustituto en memoria (nunca el Redis real). Usan la base SQLite en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_cuentas_publicitarias
"""
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.utils.html import escape

from facebook import login_meta as lm
from facebook.test_login_meta import TOKEN_LARGO, Base, RedMeta
from whatsapp import cuentas_publicitarias as cp
from whatsapp.services_ads import MOTIVO_VENCIDA
from whatsapp.test_cuentas_oauth import Respuesta

URL = '/whatsapp/campanas/cuentas-publicitarias/'
TOKEN_ADS = 'EAAGads-secreto-9'
TOKEN_ADS_OTRO = 'EAAGads-ajeno-8'


class MarketingApi:
    """`requests.get` falso para la Marketing API: responde por ruta y guarda cada llamada."""

    def __init__(self, cuenta=None, insights=None):
        self.cuenta = cuenta or Respuesta(200, {'name': 'Campañas Sol', 'currency': 'USD', 'account_status': 1,
                                                'business_name': 'Panadería Sol SA'})
        self.insights = insights or Respuesta(200, {'data': [
            {'campaign_id': '1', 'campaign_name': 'Pan de Navidad', 'spend': '120.50', 'impressions': '15000',
             'clicks': '420', 'actions': [{'action_type': 'onsite_conversion.messaging_conversation_started_7d',
                                           'value': '37'}]},
            {'campaign_id': '2', 'campaign_name': 'Desayunos', 'spend': '30', 'impressions': '4000', 'clicks': '90'},
        ]})
        self.llamadas = []

    def __call__(self, url, params=None, timeout=None):
        self.llamadas.append({'url': url, 'params': dict(params or {})})
        if url.endswith('/insights'):
            return self.insights
        if '/act_' in url:
            return self.cuenta
        raise AssertionError(f'Llamada no esperada: {url}')


class Pantalla(Base):
    def cuenta_whatsapp(self, usuario, act='', token='', nombre='Ventas'):
        from whatsapp.models import ConfigMeta, SesionWhatsApp
        sesion = SesionWhatsApp.objects.create(session_id=f'wa-{usuario.pk}-{nombre}', proveedor='meta', usuario=usuario,
                                               nombre=nombre, numero='593900000000', estado='conectado')
        ConfigMeta.objects.create(sesion=sesion, waba_id='1', phone_number_id=f'2{usuario.pk}{nombre}',
                                  access_token='EAAGwhatsapp', webhook_verify_token='v' * 20, ad_account_id=act,
                                  ads_access_token=token)
        return sesion

    def abrir(self, api=None, **params):
        api = api or MarketingApi()
        with mock.patch('whatsapp.services_ads.requests.get', side_effect=api):
            respuesta = self.client.get(URL, params)
        return respuesta, api


class Lista(Pantalla):
    def test_muestra_nombre_campanas_gasto_y_chats_sin_token(self):
        self.cuenta_whatsapp(self.dueno, 'act_9001', TOKEN_ADS)
        respuesta, api = self.abrir()
        html = respuesta.content.decode()
        self.assertEqual(respuesta.status_code, 200)
        for texto in ('Campañas Sol', 'Panadería Sol SA', 'act_9001', 'Pan de Navidad', 'Desayunos', '150.50', '37',
                      '19,000'):
            self.assertIn(texto, html)
        self.assertNotIn(TOKEN_ADS, html)
        self.assertNotIn('EAAGwhatsapp', html)
        self.assertEqual(api.llamadas[0]['params']['access_token'], TOKEN_ADS)
        self.assertEqual(api.llamadas[1]['params']['level'], 'campaign')
        self.assertEqual(api.llamadas[1]['params']['date_preset'], 'last_30d')

    def test_el_resumen_queda_en_cache_sin_token_y_actualizar_vuelve_a_pedir(self):
        sesion = self.cuenta_whatsapp(self.dueno, 'act_9001', TOKEN_ADS)
        self.abrir()
        self.assertNotIn(TOKEN_ADS, repr(self.estado.datos))
        _respuesta, api = self.abrir()
        self.assertEqual(api.llamadas, [])
        api = MarketingApi()
        with mock.patch('whatsapp.services_ads.requests.get', side_effect=api):
            respuesta = self.client.post(URL, {'action': 'actualizar', 'cuenta': sesion.pk})
        self.assertEqual(respuesta['Location'], f'{URL}?aviso=actualizada')
        self.assertEqual(len(api.llamadas), 2)

    def test_error_de_meta_sale_con_texto_fijo(self):
        self.cuenta_whatsapp(self.dueno, 'act_9001', TOKEN_ADS)
        api = MarketingApi(cuenta=Respuesta(400, {'error': {'message': 'Error validating access token: secreto',
                                                             'code': 190}}))
        respuesta, _api = self.abrir(api)
        self.assertContains(respuesta, escape(MOTIVO_VENCIDA))
        self.assertNotContains(respuesta, 'Error validating')

    def test_boton_conectar_con_una_y_con_varias_cuentas_de_whatsapp(self):
        sesion = self.cuenta_whatsapp(self.dueno)
        html = self.abrir()[0].content.decode()
        self.assertIn('action="/facebook/oauth/inicio/"', html)
        self.assertIn('name="desde" value="pauta"', html)
        self.assertIn(f'name="cuenta" value="{sesion.pk}"', html)
        otra = self.cuenta_whatsapp(self.dueno, nombre='Soporte')
        html = self.abrir()[0].content.decode()
        self.assertIn('id="cpub-cuenta"', html)
        self.assertIn(f'<option value="{otra.pk}">Soporte</option>', html)

    def test_sin_whatsapp_api_lleva_a_conexiones(self):
        html = self.abrir()[0].content.decode()
        self.assertNotIn('action="/facebook/oauth/inicio/"', html)
        self.assertIn('href="/whatsapp/sesiones/"', html)

    def test_en_ingles(self):
        self.cuenta_whatsapp(self.dueno)
        self.client.cookies['idioma'] = 'en'
        html = self.abrir()[0].content.decode()
        self.assertIn('Connect ad account', html)
        self.assertNotIn('Conectar cuenta publicitaria', html)

    def test_asesor_recibe_403(self):
        with mock.patch('whatsapp.view_cuentas_publicitarias.es_solo_asesor', return_value=True):
            respuesta = self.abrir()[0]
        self.assertEqual(respuesta.status_code, 403)


class Aislamiento(Pantalla):
    def test_no_lista_ni_lee_la_cuenta_publicitaria_de_otro_cliente(self):
        self.cuenta_whatsapp(self.otro, 'act_7777', TOKEN_ADS_OTRO, nombre='Ajena')
        respuesta, api = self.abrir()
        self.assertNotContains(respuesta, 'act_7777')
        self.assertNotContains(respuesta, 'Ajena')
        self.assertEqual(api.llamadas, [])

    def test_idor_desconectar_cuenta_ajena_no_cambia_nada(self):
        from whatsapp.models import ConfigMeta
        ajena = self.cuenta_whatsapp(self.otro, 'act_7777', TOKEN_ADS_OTRO, nombre='Ajena')
        respuesta = self.client.post(URL, {'action': 'desconectar', 'cuenta': ajena.pk})
        self.assertEqual(respuesta['Location'], f'{URL}?aviso=no_encontrada')
        config = ConfigMeta.objects.get(sesion=ajena)
        self.assertEqual((config.ad_account_id, config.ads_access_token), ('act_7777', TOKEN_ADS_OTRO))

    def test_idor_actualizar_cuenta_ajena_no_llama_a_meta(self):
        ajena = self.cuenta_whatsapp(self.otro, 'act_7777', TOKEN_ADS_OTRO, nombre='Ajena')
        api = MarketingApi()
        with mock.patch('whatsapp.services_ads.requests.get', side_effect=api):
            respuesta = self.client.post(URL, {'action': 'actualizar', 'cuenta': ajena.pk})
        self.assertEqual(respuesta['Location'], f'{URL}?aviso=no_encontrada')
        self.assertEqual(api.llamadas, [])

    def test_desconectar_la_propia_borra_cuenta_y_token(self):
        from whatsapp.models import ConfigMeta
        sesion = self.cuenta_whatsapp(self.dueno, 'act_9001', TOKEN_ADS)
        self.abrir()
        respuesta = self.client.post(URL, {'action': 'desconectar', 'cuenta': sesion.pk})
        self.assertEqual(respuesta['Location'], f'{URL}?aviso=desconectada')
        config = ConfigMeta.objects.get(sesion=sesion)
        self.assertEqual((config.ad_account_id, config.ads_access_token), ('', ''))
        self.assertIsNone(self.estado.get(f'{cp.CLAVE_RESUMEN}:{sesion.pk}:act_9001'))
        html, api = self.abrir(aviso='desconectada')
        self.assertNotContains(html, 'act_9001')
        self.assertEqual(api.llamadas, [])

    def test_id_invalido_no_rompe(self):
        for valor in ('', 'abc', '-1', '99999999999'):
            respuesta = self.client.post(URL, {'action': 'desconectar', 'cuenta': valor})
            self.assertEqual(respuesta['Location'], f'{URL}?aviso=no_encontrada')


class ConexionDesdePauta(Pantalla):
    def test_flujo_completo_vuelve_a_cuentas_publicitarias(self):
        from whatsapp.models import ConfigMeta
        sesion = self.cuenta_whatsapp(self.dueno)
        parametros = self.iniciar('pauta', cuenta=sesion.pk)
        self.assertEqual(parametros['config_id'], ['555000222'])
        self.assertEqual(lm.leer_state(parametros['state'][0])['d'], 'pauta')
        self.assertEqual(self.volver(RedMeta(), parametros['state'][0])['Location'], '/facebook/oauth/elegir/')
        html = self.client.get('/facebook/oauth/elegir/').content.decode()
        self.assertIn('Campañas Sol', html)
        self.assertIn(f'href="{URL}"', html)
        self.assertNotIn(TOKEN_LARGO, html)
        self.client.post('/facebook/oauth/elegir/', {'cuenta_publicitaria': 'act_9001'})
        config = ConfigMeta.objects.get(sesion=sesion)
        self.assertEqual((config.ad_account_id, config.ads_access_token), ('act_9001', TOKEN_LARGO))
        resultado = self.client.get('/facebook/oauth/resultado/').content.decode()
        self.assertIn(f'href="{URL}"', resultado)
        self.assertIn('Ver mis cuentas publicitarias', resultado)
        respuesta, api = self.abrir()
        self.assertContains(respuesta, 'Pan de Navidad')
        self.assertEqual(api.llamadas[0]['params']['access_token'], TOKEN_LARGO)

    def test_resultado_bien_conectado_no_lleva_icono_de_aviso(self):
        sesion = self.cuenta_whatsapp(self.dueno)
        self.volver(RedMeta(), self.iniciar('pauta', cuenta=sesion.pk)['state'][0])
        self.client.post('/facebook/oauth/elegir/', {'cuenta_publicitaria': 'act_9001'})
        html = self.client.get('/facebook/oauth/resultado/').content.decode()
        self.assertIn('flm-icono-ok', html)
        self.assertIn(escape(lm.VINCULADA), html)
        self.assertNotIn('flm-icono-aviso', html)

    def test_pagina_sin_avisos_de_meta_si_lleva_icono_de_aviso(self):
        self.volver(RedMeta(suscripcion=Respuesta(500, {})), self.iniciar('facebook')['state'][0])
        self.client.post('/facebook/oauth/elegir/', {'pagina': '111'})
        html = self.client.get('/facebook/oauth/resultado/').content.decode()
        self.assertIn('flm-icono-aviso', html)
        self.assertIn(escape(lm.SIN_SUSCRIPCION), html)

    def test_pauta_con_cuenta_de_whatsapp_ajena_se_rechaza(self):
        ajena = self.cuenta_whatsapp(self.otro)
        respuesta = self.client.get('/facebook/oauth/inicio/', {'desde': 'pauta', 'cuenta': ajena.pk})
        self.assertContains(respuesta, escape(lm.CUENTA_WHATSAPP))
        self.assertNotIn(lm.CLAVE_STATE, self.client.session)

    def test_elegir_en_ingles(self):
        sesion = self.cuenta_whatsapp(self.dueno)
        self.volver(RedMeta(), self.iniciar('pauta', cuenta=sesion.pk)['state'][0])
        self.client.cookies['idioma'] = 'en'
        html = self.client.get('/facebook/oauth/elegir/').content.decode()
        self.assertIn('Connect this account', html)
        self.assertIn('No ad is created, changed or paused.', html)

    def test_resultados_de_pauta_lleva_a_cuentas_publicitarias(self):
        respuesta = self.client.get('/whatsapp/campanas/resultados-pauta/')
        self.assertContains(respuesta, f'href="{URL}"')

    def test_el_dialogo_sale_con_la_url_de_retorno_fija(self):
        sesion = self.cuenta_whatsapp(self.dueno)
        respuesta = self.client.get('/facebook/oauth/inicio/', {'desde': 'pauta', 'cuenta': sesion.pk})
        destino = parse_qs(urlsplit(respuesta['Location']).query)
        self.assertEqual(destino['redirect_uri'], ['https://mensajeria.ejemplo.com/facebook/oauth/callback/'])


def setUpModule():
    from seguridad import idioma
    idioma._MULTIDIOMA_PRUEBA = idioma.MULTIDIOMA
    idioma.MULTIDIOMA = True


def tearDownModule():
    from seguridad import idioma
    idioma.MULTIDIOMA = idioma._MULTIDIOMA_PRUEBA
