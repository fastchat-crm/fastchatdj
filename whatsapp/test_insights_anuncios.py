"""Insights de la Marketing API (`MetaAdsService.insights`) con respuestas grabadas: campos nuevos, una fila por día,
paginación con `after`, freno por las cabeceras de uso de Meta y errores con texto fijo. Desde el 10-jun-2025 Meta ya
devuelve la atribución de Ads Manager; `use_unified_attribution_setting` se manda solo por compatibilidad.
Ningún error de `insights()` lleva el mensaje crudo de Meta ni la respuesta completa: lo que devuelve puede llegar a
una pantalla.
Sin base de datos ni llamadas reales:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_insights_anuncios
"""
import json
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase

from whatsapp import services_ads as ads

TOKEN = 'EAAG-token-de-prueba-que-no-debe-salir'
FILA_1 = {'campaign_id': '7001', 'campaign_name': 'Menú navideño', 'adset_id': '8001', 'adset_name': 'Quito 25-45',
          'ad_id': '9001', 'ad_name': 'Video pernil', 'account_currency': 'USD', 'spend': '12.40', 'impressions': '2100',
          'reach': '1500', 'frequency': '1.4', 'clicks': '61', 'date_start': '2026-11-28', 'date_stop': '2026-11-28',
          'actions': [{'action_type': 'onsite_conversion.messaging_conversation_started_7d', 'value': '5'},
                      {'action_type': 'link_click', 'value': '58'}],
          'action_values': [{'action_type': 'omni_purchase', 'value': '84.50'}]}
FILA_2 = {**FILA_1, 'date_start': '2026-11-29', 'date_stop': '2026-11-29', 'spend': '9.10', 'actions': []}
FILA_3 = {**FILA_1, 'ad_id': '9002', 'ad_name': 'Carrusel'}


class Respuesta:
    def __init__(self, cuerpo, estado=200, cabeceras=None):
        self.status_code = estado
        self._cuerpo = cuerpo
        self.headers = cabeceras or {}

    def json(self):
        return self._cuerpo


def pagina(filas, despues=None):
    cuerpo = {'data': filas}
    if despues:
        cuerpo['paging'] = {'cursors': {'before': 'x', 'after': despues}, 'next': f'https://graph.invalid/next?after={despues}'}
    return cuerpo


def uso(porcentaje, espera=0):
    return {'X-Business-Use-Case-Usage': json.dumps({'1234': [{'type': 'ads_insights', 'call_count': 3,
                                                                'total_cputime': porcentaje, 'total_time': 5,
                                                                'estimated_time_to_regain_access': espera}]})}


class InsightsAnunciosTest(SimpleTestCase):
    def setUp(self):
        self.servicio = ads.MetaAdsService(SimpleNamespace(ad_account_id='1234', ads_access_token=TOKEN, access_token=''))

    def pedir(self, respuestas, **opciones):
        pedidos = []

        def get(url, params=None, timeout=None):
            pedidos.append((url, dict(params)))
            return respuestas[len(pedidos) - 1]

        with mock.patch.object(ads.requests, 'get', side_effect=get):
            resultado = self.servicio.insights(**opciones)
        return resultado, pedidos

    def test_pide_los_campos_nuevos_por_dia(self):
        resultado, pedidos = self.pedir([Respuesta(pagina([FILA_1, FILA_2]))],
                                        time_range={'since': '2026-11-28', 'until': '2026-11-30'}, time_increment=1)
        url, params = pedidos[0]
        self.assertTrue(url.endswith('/act_1234/insights'))
        for campo in ('reach', 'frequency', 'action_values', 'cost_per_action_type', 'account_currency', 'spend', 'ad_id'):
            self.assertIn(campo, params['fields'].split(','))
        self.assertEqual(params['time_increment'], 1)
        self.assertEqual(params['use_unified_attribution_setting'], 'true')
        self.assertEqual(params['limit'], ads.LIMITE_FILAS)
        self.assertEqual(json.loads(params['time_range']), {'since': '2026-11-28', 'until': '2026-11-30'})
        self.assertNotIn('date_preset', params)
        self.assertEqual(resultado, {'error': False, 'rows': [FILA_1, FILA_2], 'parcial': False, 'motivo': '',
                                     'uso': {'porcentaje': 0, 'espera_min': 0}})

    def test_recorre_las_paginas_con_el_cursor(self):
        resultado, pedidos = self.pedir([Respuesta(pagina([FILA_1], 'c1')), Respuesta(pagina([FILA_2], 'c2')),
                                         Respuesta(pagina([FILA_3]))], time_increment=1)
        self.assertEqual([p[1].get('after') for p in pedidos], [None, 'c1', 'c2'])
        self.assertEqual(resultado['rows'], [FILA_1, FILA_2, FILA_3])
        self.assertFalse(resultado['parcial'])

    def test_tope_de_paginas(self):
        respuestas = [Respuesta(pagina([FILA_1], f'c{n}')) for n in range(3)]
        resultado, pedidos = self.pedir(respuestas, max_paginas=2)
        self.assertEqual(len(pedidos), 2)
        self.assertTrue(resultado['parcial'])
        self.assertEqual(resultado['motivo'], ads.MOTIVO_PAGINAS)

    def test_frena_cuando_meta_informa_uso_alto(self):
        resultado, pedidos = self.pedir([Respuesta(pagina([FILA_1], 'c1'), cabeceras=uso(82, espera=7)),
                                         Respuesta(pagina([FILA_2]))])
        self.assertEqual(len(pedidos), 1)
        self.assertTrue(resultado['parcial'])
        self.assertEqual(resultado['motivo'], ads.MOTIVO_FRENO)
        self.assertEqual(resultado['uso'], {'porcentaje': 82, 'espera_min': 7})

    def test_error_por_limite_despues_de_la_primera_pagina_devuelve_lo_traido(self):
        limite = {'error': {'code': 80004, 'message': 'There have been too many calls to this ad-account.'}}
        resultado, _ = self.pedir([Respuesta(pagina([FILA_1], 'c1')), Respuesta(limite, estado=400)])
        self.assertEqual(resultado['rows'], [FILA_1])
        self.assertTrue(resultado['parcial'])
        self.assertEqual(resultado['motivo'], ads.MOTIVO_FRENO)

    def test_otro_error_despues_de_la_primera_pagina_usa_un_texto_fijo(self):
        resultado, _ = self.pedir([Respuesta(pagina([FILA_1], 'c1')), Respuesta({'error': {'code': 1, 'message': 'raro'}}, estado=500)])
        self.assertEqual(resultado['motivo'], ads.MOTIVO_CORTE)

    def test_error_en_la_primera_pagina_sin_texto_crudo_ni_respuesta(self):
        crudo = 'Calls to this api have exceeded the rate limit. token=' + TOKEN
        resultado, _ = self.pedir([Respuesta({'error': {'code': 613, 'message': crudo}},
                                             estado=400, cabeceras={'x-app-usage': json.dumps({'call_count': 100})})])
        self.assertTrue(resultado['error'])
        self.assertTrue(resultado['limite'])
        self.assertEqual(resultado['codigo'], 613)
        self.assertEqual((resultado['message'], resultado['motivo']), (ads.MOTIVO_LIMITE, ads.MOTIVO_LIMITE))
        self.assertEqual(resultado['uso']['porcentaje'], 100)
        self.assertNotIn('raw', resultado)
        texto = json.dumps(resultado)
        self.assertNotIn(TOKEN, texto)
        self.assertNotIn('exceeded', texto)

    def test_textos_fijos_por_tipo_de_error(self):
        casos = [({'code': 10, 'message': '(#10) Not enough permission'}, ads.MOTIVO_SIN_PERMISO),
                 ({'code': 200, 'message': 'x'}, ads.MOTIVO_SIN_PERMISO),
                 ({'code': 190, 'message': 'Error validating access token'}, ads.MOTIVO_VENCIDA),
                 ({'code': 2, 'message': 'Unexpected'}, ads.MOTIVO_RECHAZO),
                 ({'code': 100, 'error_subcode': 1487534, 'message': 'Please reduce the amount of data'}, ads.MOTIVO_RANGO)]
        for error, motivo in casos:
            resultado, _ = self.pedir([Respuesta({'error': error}, estado=400)])
            self.assertEqual(resultado['motivo'], motivo, error)
            self.assertNotIn(error['message'], json.dumps(resultado))

    def test_demasiados_datos_no_es_freno(self):
        datos = {'error': {'code': 100, 'error_subcode': 1487534, 'message': 'Please reduce the amount of data'}}
        resultado, _ = self.pedir([Respuesta(datos, estado=400)])
        self.assertEqual((resultado['codigo'], resultado['subcodigo'], resultado['limite']), (100, 1487534, False))
        resultado, _ = self.pedir([Respuesta(pagina([FILA_1], 'c1')), Respuesta(datos, estado=400)])
        self.assertEqual((resultado['parcial'], resultado['motivo']), (True, ads.MOTIVO_RANGO))

    def test_error_de_red_sin_codigo(self):
        with mock.patch.object(ads.requests, 'get', side_effect=ads.requests.ConnectionError(f'url?access_token={TOKEN}')):
            resultado = self.servicio.insights()
        self.assertEqual(resultado['motivo'], ads.MOTIVO_SIN_RESPUESTA)
        self.assertNotIn(TOKEN, json.dumps(resultado))

    def test_sin_cuenta_publicitaria(self):
        servicio = ads.MetaAdsService(SimpleNamespace(ad_account_id='', ads_access_token=TOKEN, access_token=''))
        with mock.patch.object(ads.requests, 'get') as get:
            self.assertTrue(servicio.insights()['error'])
        get.assert_not_called()

    def test_el_llamado_de_siempre_sigue_funcionando(self):
        resultado, pedidos = self.pedir([Respuesta(pagina([FILA_1]))])
        self.assertEqual(pedidos[0][1]['date_preset'], 'maximum')
        self.assertEqual(pedidos[0][1]['level'], 'ad')
        self.assertNotIn('time_increment', pedidos[0][1])
        self.assertEqual(resultado['rows'], [FILA_1])


class AyudantesTest(SimpleTestCase):
    def test_leer_uso(self):
        cabeceras = {'X-App-Usage': json.dumps({'call_count': 12, 'total_cputime': 30, 'total_time': 9}),
                     'X-Ad-Account-Usage': json.dumps({'acc_id_util_pct': 41.6}),
                     'x-business-use-case-usage': json.dumps({'1': [{'call_count': 5, 'estimated_time_to_regain_access': 0}],
                                                              '2': [{'total_time': 64, 'estimated_time_to_regain_access': 3}]})}
        self.assertEqual(ads.leer_uso(cabeceras), {'porcentaje': 64, 'espera_min': 3})

    def test_leer_uso_con_la_cabecera_de_insights(self):
        cabeceras = {'X-FB-Ads-Insights-Throttle': json.dumps({'app_id_util_pct': 81.5, 'acc_id_util_pct': 12,
                                                               'ads_api_access_tier': 'standard_access'})}
        self.assertEqual(ads.leer_uso(cabeceras), {'porcentaje': 81, 'espera_min': 0})
        cabeceras = {'x-fb-ads-insights-throttle': json.dumps({'app_id_util_pct': 3, 'acc_id_util_pct': 77})}
        self.assertEqual(ads.leer_uso(cabeceras)['porcentaje'], 77)

    def test_frena_por_la_cabecera_de_insights(self):
        servicio = ads.MetaAdsService(SimpleNamespace(ad_account_id='1234', ads_access_token=TOKEN, access_token=''))
        respuestas = [Respuesta(pagina([FILA_1], 'c1'), cabeceras={'X-FB-Ads-Insights-Throttle': json.dumps({'app_id_util_pct': 90})}),
                      Respuesta(pagina([FILA_2]))]
        with mock.patch.object(ads.requests, 'get', side_effect=respuestas) as get:
            resultado = servicio.insights()
        self.assertEqual(get.call_count, 1)
        self.assertEqual((resultado['parcial'], resultado['motivo']), (True, ads.MOTIVO_FRENO))

    def test_leer_uso_tolera_cabeceras_rotas(self):
        self.assertEqual(ads.leer_uso({'X-App-Usage': 'no es json', 'x-ad-account-usage': '[1, 2]'}), {'porcentaje': 0, 'espera_min': 0})
        self.assertEqual(ads.leer_uso(None), {'porcentaje': 0, 'espera_min': 0})

    def test_valor_accion(self):
        self.assertEqual(ads.valor_accion(FILA_1['actions'], ads.ACCION_CHATS), 5.0)
        self.assertEqual(ads.valor_accion(FILA_1['action_values'], ads.ACCIONES_COMPRA), 84.5)
        self.assertIsNone(ads.valor_accion(FILA_2['actions'], ads.ACCION_CHATS))
        self.assertIsNone(ads.valor_accion(None, ads.ACCION_CHATS))
        repetidas = [{'action_type': 'offsite_conversion.fb_pixel_purchase', 'value': '84.50'},
                     {'action_type': 'purchase', 'value': '84.50'}, {'action_type': 'omni_purchase', 'value': '84.50'}]
        self.assertEqual(ads.valor_accion(repetidas, ads.ACCIONES_COMPRA), 84.5)
        self.assertEqual(ads.valor_accion(repetidas[:2], ads.ACCIONES_COMPRA), 84.5)
        self.assertIsNone(ads.valor_accion([{'action_type': ads.ACCION_CHATS, 'value': None}], ads.ACCION_CHATS))
        self.assertIsNone(ads.valor_accion([{'action_type': ads.ACCION_CHATS, 'value': ''}], ads.ACCION_CHATS))
        self.assertIsNone(ads.valor_accion([{'action_type': ads.ACCION_CHATS}], ads.ACCION_CHATS))
        self.assertEqual(ads.valor_accion([{'action_type': ads.ACCION_CHATS, 'value': '0'}], ads.ACCION_CHATS), 0.0)

    def test_codigos_de_limite(self):
        validos = (4, 17, 32, 613, 80000, 80001, 80002, 80003, 80004, 80005, 80006, 80008, 80009, 80014)
        self.assertTrue(all(ads.es_limite_de_meta(c) for c in validos))
        self.assertFalse(any(ads.es_limite_de_meta(c) for c in (1, 10, 100, 190, 80007, 80010, 80011, 80012, 80013, 80015, None, '4')))


class IdCuentaPublicitariaTest(SimpleTestCase):
    def servicio(self, cuenta):
        return ads.MetaAdsService(SimpleNamespace(ad_account_id=cuenta, ads_access_token='t', access_token=''))

    def test_un_id_que_no_es_act_y_numeros_no_llama_a_meta(self):
        for cuenta in ('admin', 'act_admin', 'act_12a'):
            servicio = self.servicio(cuenta)
            self.assertFalse(servicio.id_valido)
            with mock.patch.object(ads.requests, 'get') as get:
                for resultado in (servicio.probar_conexion(), servicio.listar_campanas(), servicio.insights()):
                    self.assertTrue(resultado['error'])
                    self.assertEqual(resultado['message'], ads.MOTIVO_ID_INVALIDO)
                get.assert_not_called()

    def test_act_con_numeros_o_solo_numeros_es_valido(self):
        self.assertTrue(self.servicio('act_123456').id_valido)
        self.assertTrue(self.servicio('123456').id_valido)
