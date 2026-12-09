"""Métricas de las publicaciones de Facebook (`MessengerService.listar_publicaciones`) con respuestas grabadas.

Meta retiró post_impressions y post_impressions_unique: se piden post_media_view (vistas), post_total_media_view_unique
(alcance) y post_clicks. Si Graph rechaza el pedido con métricas, la grilla sale igual con un segundo pedido; solo si
el rechazo fue por código 100 se pide cada métrica aparte. Una métrica se recuerda 24 horas como rechazada (con su
propia fecha) solo si Graph dice que es inválida o si otra métrica funcionó con los mismos ids; otros 100, como un
campo que el nodo no admite, solo la saltan en esa carga. Sin permiso, con un límite o un error de red: como mucho 2 llamadas.
Sin base de datos ni llamadas reales:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py meta.test_metricas_facebook
"""
import os
import time
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from meta.instagram import MessengerService
from whatsapp.test_cuentas_oauth import estado_en_memoria

CONFIG = SimpleNamespace(access_token='token-de-prueba', page_id='pagina1', ig_user_id='')
BASE = MessengerService._CAMPOS_POSTS_BASE
TODAS = 'post_media_view,post_total_media_view_unique,post_clicks'
CON_METRICAS = BASE + ',insights.metric(' + TODAS + '){name,values}'
CLAVE = MessengerService._CLAVE_RECHAZADAS + ':pagina1'


def ok(data):
    return {'success': True, 'status': 200, 'data': data, 'error': None}


def falla(codigo, mensaje='(#100) The value must be a valid insights metric'):
    return {'success': False, 'status': 400, 'data': {}, 'error': {'code': codigo, 'message': mensaje}}


def falla_de_red():
    return {'success': False, 'data': {}, 'error': 'ConnectionError: no se pudo conectar'}


def insights(**valores):
    return {'insights': {'data': [{'name': nombre, 'period': 'lifetime', 'values': [{'value': valor}]}
                                  for nombre, valor in valores.items()]}}


POST_1 = {'id': '100_1', 'message': 'Menú navideño', 'full_picture': 'https://x.invalid/1.jpg',
          'permalink_url': 'https://facebook.com/100_1', 'created_time': '2026-11-27T15:00:00+0000',
          'shares': {'count': 4}, 'comments': {'summary': {'total_count': 7}}, 'reactions': {'summary': {'total_count': 31}}}
POST_2 = {'id': '100_2', 'message': 'Brunch', 'created_time': '2026-11-20T15:00:00+0000',
          'comments': {'summary': {'total_count': 0}}, 'reactions': {'summary': {'total_count': 2}}}
GRABADA_CON_METRICAS = {'data': [{**POST_1, **insights(post_media_view=910, post_total_media_view_unique=630, post_clicks=12)},
                                 {**POST_2, **insights(post_media_view=40)}],
                        'paging': {'cursors': {'before': 'a', 'after': 'b'}}}
GRABADA_SIN_METRICAS = {'data': [POST_1, POST_2]}


class MetricasFacebookTest(SimpleTestCase):
    def setUp(self):
        self.estado = estado_en_memoria(self)

    def listar(self, respuestas):
        pedidos = []

        def graph(servicio, metodo, path, config, **kwargs):
            pedidos.append((path, dict(kwargs.get('params') or {})))
            return respuestas[len(pedidos) - 1]

        with mock.patch.object(MessengerService, '_graph_request', autospec=True, side_effect=graph), \
                mock.patch.object(MessengerService, '_config', lambda servicio, session_id: CONFIG):
            resultado = MessengerService().listar_publicaciones('fb-1', limite=25)
        return resultado, pedidos

    def test_pide_las_metricas_vigentes_y_no_las_retiradas(self):
        resultado, pedidos = self.listar([ok(GRABADA_CON_METRICAS)])
        self.assertEqual(len(pedidos), 1)
        self.assertEqual(pedidos[0][1]['fields'], CON_METRICAS)
        self.assertNotIn('post_impressions', pedidos[0][1]['fields'])
        primera, segunda = resultado['publicaciones']
        self.assertEqual((primera['vistas'], primera['alcance'], primera['clics']), (910, 630, 12))
        self.assertEqual((primera['like_count'], primera['comments_count'], primera['shares_count']), (31, 7, 4))
        self.assertEqual((segunda['vistas'], segunda['alcance'], segunda['clics']), (40, None, None))
        self.assertNotIn('impresiones', primera)

    def test_metrica_invalida_las_otras_llegan_y_la_rechazada_se_recuerda(self):
        resultado, pedidos = self.listar([
            falla(100), ok(GRABADA_SIN_METRICAS),
            ok({'100_1': {'id': '100_1', **insights(post_media_view=910)}, '100_2': {'id': '100_2', **insights(post_media_view=40)}}),
            ok({'100_1': {'id': '100_1', **insights(post_total_media_view_unique=630)}, '100_2': {'id': '100_2'}}),
            falla(100),
        ])
        self.assertEqual([p[1]['fields'] for p in pedidos],
                         [CON_METRICAS, BASE, 'insights.metric(post_media_view){name,values}',
                          'insights.metric(post_total_media_view_unique){name,values}', 'insights.metric(post_clicks){name,values}'])
        self.assertEqual([p[0] for p in pedidos[2:]], ['', '', ''])
        self.assertEqual(pedidos[2][1]['ids'], '100_1,100_2')
        primera, segunda = resultado['publicaciones']
        self.assertEqual((primera['vistas'], primera['alcance'], primera['clics']), (910, 630, None))
        self.assertEqual((segunda['vistas'], segunda['alcance'], segunda['clics']), (40, None, None))
        self.assertEqual(list(self.estado.get(CLAVE)), ['post_clicks'])

        resultado, pedidos = self.listar([ok({'data': [{**POST_1, **insights(post_media_view=911, post_total_media_view_unique=631)}]})])
        self.assertEqual(len(pedidos), 1)
        self.assertEqual(pedidos[0][1]['fields'], BASE + ',insights.metric(post_media_view,post_total_media_view_unique){name,values}')
        self.assertEqual((resultado['publicaciones'][0]['vistas'], resultado['publicaciones'][0]['clics']), (911, None))

    def test_todas_rechazadas_pide_solo_la_grilla(self):
        ahora = time.time()
        self.estado.set(CLAVE, {'post_media_view': ahora, 'post_total_media_view_unique': ahora, 'post_clicks': ahora})
        resultado, pedidos = self.listar([ok(GRABADA_SIN_METRICAS)])
        self.assertEqual([p[1]['fields'] for p in pedidos], [BASE])
        self.assertTrue(all(p['vistas'] is None for p in resultado['publicaciones']))

    def test_sin_permiso_limite_o_red_como_mucho_dos_llamadas(self):
        for primera in (falla(10, '(#10) Requires read_insights permission'), falla(200, '(#200) Missing Permissions'),
                        falla(4, 'Application request limit reached'), falla(613, 'Calls to this api have exceeded the rate limit.'),
                        falla_de_red()):
            resultado, pedidos = self.listar([primera, ok(GRABADA_SIN_METRICAS)])
            self.assertEqual([p[1]['fields'] for p in pedidos], [CON_METRICAS, BASE], primera)
            self.assertEqual(len(resultado['publicaciones']), 2)
            self.assertTrue(all(p['vistas'] is None and p['alcance'] is None and p['clics'] is None
                                for p in resultado['publicaciones']))
        self.assertIsNone(self.estado.get(CLAVE))

    def test_un_fallo_que_no_es_metrica_invalida_corta_las_sueltas(self):
        resultado, pedidos = self.listar([falla(100), ok(GRABADA_SIN_METRICAS), falla(613, 'limit')])
        self.assertEqual(len(pedidos), 3)
        self.assertTrue(all(p['vistas'] is None for p in resultado['publicaciones']))
        self.assertIsNone(self.estado.get(CLAVE))

    def test_un_100_que_no_es_metrica_invalida_no_marca_nada(self):
        foto = 'Tried accessing nonexisting field (insights) on node type (Photo)'
        resultado, pedidos = self.listar([falla(100, foto), ok(GRABADA_SIN_METRICAS), falla(100, foto), falla(100, foto), falla(100, foto)])
        self.assertEqual(len(pedidos), 5)
        self.assertTrue(all(p['vistas'] is None for p in resultado['publicaciones']))
        self.assertIsNone(self.estado.get(CLAVE))
        _resultado, pedidos = self.listar([ok(GRABADA_CON_METRICAS)])
        self.assertEqual(pedidos[0][1]['fields'], CON_METRICAS)

    def test_otro_100_marca_si_otra_metrica_funciono_con_los_mismos_ids(self):
        rechazo = 'Unsupported get request.'
        resultado, _pedidos = self.listar([
            falla(100), ok(GRABADA_SIN_METRICAS),
            ok({'100_1': {'id': '100_1', **insights(post_media_view=910)}}), falla(100, rechazo), ok({'100_1': {'id': '100_1', **insights(post_clicks=12)}}),
        ])
        self.assertEqual(list(self.estado.get(CLAVE)), ['post_total_media_view_unique'])
        self.assertEqual((resultado['publicaciones'][0]['vistas'], resultado['publicaciones'][0]['clics']), (910, 12))

    def test_un_100_que_nombra_un_objeto_no_es_evidencia(self):
        objeto = 'Object with ID 100_2 does not exist, cannot be loaded due to missing permissions'
        resultado, _pedidos = self.listar([
            falla(100), ok(GRABADA_SIN_METRICAS),
            ok({'100_1': {'id': '100_1', **insights(post_media_view=910)}}), falla(100, objeto), falla(100, objeto),
        ])
        self.assertIsNone(self.estado.get(CLAVE))
        self.assertEqual(resultado['publicaciones'][0]['vistas'], 910)
        self.assertEqual(resultado['codigo_metricas'], 100)

    def test_la_memoria_es_por_pagina(self):
        self.listar([falla(100), ok(GRABADA_SIN_METRICAS), ok({}), ok({}), falla(100)])
        self.assertEqual(list(self.estado.get(CLAVE)), ['post_clicks'])
        self.assertIsNone(self.estado.get(MessengerService._CLAVE_RECHAZADAS + ':otra_pagina'))
        self.assertEqual(MessengerService()._metricas_vigentes('otra_pagina'),
                         ['post_media_view', 'post_total_media_view_unique', 'post_clicks'])

    def test_codigo_de_metricas_para_el_colector(self):
        resultado, _ = self.listar([ok(GRABADA_CON_METRICAS)])
        self.assertIsNone(resultado['codigo_metricas'])
        resultado, _ = self.listar([falla(10, '(#10) Requires read_insights permission'), ok(GRABADA_SIN_METRICAS)])
        self.assertEqual(resultado['codigo_metricas'], 10)

    def test_cada_marca_tiene_su_fecha_y_vence_sola(self):
        servicio = MessengerService()
        with mock.patch('meta.instagram.time.time', return_value=1000.0):
            servicio._marcar_rechazada('post_clicks', 'pagina1')
        with mock.patch('meta.instagram.time.time', return_value=1000.0 + 20 * 3600):
            servicio._marcar_rechazada('post_total_media_view_unique', 'pagina1')
            self.assertEqual(self.estado.get(CLAVE)['post_clicks'], 1000.0)
            self.assertEqual(servicio._metricas_vigentes('pagina1'), ['post_media_view'])
        with mock.patch('meta.instagram.time.time', return_value=1000.0 + 25 * 3600):
            self.assertEqual(servicio._metricas_vigentes('pagina1'), ['post_media_view', 'post_clicks'])

    def test_si_no_se_puede_leer_el_estado_se_piden_todas(self):
        with mock.patch('whatsapp.estado_compartido.get', side_effect=RuntimeError('sin redis')):
            self.assertEqual(MessengerService()._metricas_vigentes('pagina1'), ['post_media_view', 'post_total_media_view_unique', 'post_clicks'])
        self.estado.set(CLAVE, ['formato', 'viejo'])
        self.assertEqual(len(MessengerService()._metricas_vigentes('pagina1')), 3)

    def test_cuenta_caida_no_pide_metricas_sueltas(self):
        resultado, pedidos = self.listar([falla(190, 'Error validating access token'), falla(190, 'Error validating access token')])
        self.assertEqual(len(pedidos), 2)
        self.assertFalse(resultado['success'])
        self.assertEqual(resultado['publicaciones'], [])

    def test_mas_de_cincuenta_publicaciones_se_piden_por_tandas(self):
        muchas = {'data': [{'id': f'100_{n}'} for n in range(60)]}
        respuestas = [falla(100), ok(muchas)] + [ok({}) for _ in range(6)]
        _resultado, pedidos = self.listar(respuestas)
        tandas = [len(p[1]['ids'].split(',')) for p in pedidos[2:]]
        self.assertEqual(tandas, [50, 10, 50, 10, 50, 10])

    def test_run_checks_sin_errores(self):
        from django.core import checks
        errores = [m for m in checks.run_checks() if m.level >= checks.ERROR]
        self.assertEqual(errores, [])


class MetricasEnLaVistaUnificadaTest(SimpleTestCase):
    """Las métricas de Facebook que mostraba la grilla por red de antes, ahora en `/publicaciones/facebook/`: vistas (o,
    si Meta no las da, el alcance) en la columna de vistas y los clics en la tarjeta, del mismo pedido (sin llamadas
    extra por publicación)."""

    def tarjeta(self, **metricas):
        from types import SimpleNamespace
        from whatsapp import publicaciones_unificadas as pub
        cuenta = SimpleNamespace(pk=1, nombre='Pagina', numero='', usuario_id=1, zona_horaria='')
        cruda = {'id': '100_1', 'media_type': 'TEXT', 'caption': 'Hola', 'timestamp': '2026-12-01T10:00:00+0000',
                 'like_count': 1, 'comments_count': 0, 'shares_count': 0, 'vistas': None, 'alcance': None, 'clics': None,
                 **metricas}
        return pub.normalizar('facebook', cuenta, cruda, SimpleNamespace(pk=1))

    def pintar(self, publicacion):
        return ' '.join(render_to_string('whatsapp/publicaciones/_tarjeta.html', {'p': publicacion}).split())

    def test_vistas_o_alcance_y_clics(self):
        self.assertEqual((self.tarjeta()['vistas'], self.tarjeta()['clics']), (None, None))
        self.assertEqual(self.tarjeta(vistas=910, alcance=630)['vistas'], 910)
        self.assertEqual(self.tarjeta(alcance=630)['vistas'], 630)
        self.assertEqual(self.tarjeta(clics=12)['clics'], 12)
        self.assertEqual(self.tarjeta(vistas=0)['vistas'], 0)

    def test_la_tarjeta_pinta_los_clics_solo_si_llegaron(self):
        self.assertIn('Clics: 12', self.pintar(self.tarjeta(clics=12)))
        self.assertIn('data-clics', self.pintar(self.tarjeta(clics=0)))
        self.assertNotIn('data-clics', self.pintar(self.tarjeta()))
        self.assertNotIn('text-info', self.pintar(self.tarjeta(vistas=1, clics=1)))

