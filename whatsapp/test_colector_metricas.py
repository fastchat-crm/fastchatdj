"""Colector de métricas (`whatsapp/colector_metricas.py`, `cron_jobs/recolectar_metricas.py`, `scripts/rellenar_metricas.py`)
con respuestas grabadas y sin llamadas reales. Las pruebas de la corrida usan SQLite en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_colector_metricas
"""
import importlib.util
import json
import os
import threading
import time
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, TestCase

from meta.instagram import InstagramService, MessengerService
from whatsapp import colector_metricas as colector
from whatsapp.test_cuentas_oauth import base_en_memoria, estado_en_memoria

HOY = date(2026, 12, 2)
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = SimpleNamespace(access_token='token-de-prueba', ig_user_id='ig1', page_id='pagina1')


def ok(data):
    return {'success': True, 'status': 200, 'data': data, 'error': None}


def falla(codigo, mensaje='error'):
    return {'success': False, 'status': 400, 'data': {}, 'error': {'code': codigo, 'message': mensaje}}


def insights(**valores):
    return {'insights': {'data': [{'name': n, 'values': [{'value': v}]} for n, v in valores.items()]}}


def con_graph(servicio, respuestas):
    pedidos = []

    def graph(metodo, path, config, **kwargs):
        pedidos.append((path, dict(kwargs.get('params') or {})))
        return respuestas[len(pedidos) - 1]

    servicio._graph_request = graph
    servicio._config = lambda session_id: CONFIG
    return pedidos


def cargar_modulo(ruta, nombre):
    especificacion = importlib.util.spec_from_file_location(nombre, os.path.join(RAIZ, ruta))
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    return modulo


MEDIOS_IG = {'data': [
    {'id': '1789', 'caption': 'Menú navideño', 'media_type': 'VIDEO', 'media_product_type': 'REELS', 'permalink': 'https://i.invalid/1',
     'timestamp': '2026-11-30T15:00:00+0000', 'like_count': 31, 'comments_count': 7},
    {'id': '1790', 'caption': 'Brunch', 'media_type': 'IMAGE', 'media_product_type': 'FEED', 'permalink': 'https://i.invalid/2',
     'timestamp': '2026-11-28T15:00:00+0000', 'comments_count': 2},
    {'id': '1500', 'caption': 'Vieja', 'media_type': 'IMAGE', 'timestamp': '2026-05-01T15:00:00+0000', 'like_count': 9, 'comments_count': 1},
]}


class LectoresTest(SimpleTestCase):
    def setUp(self):
        estado_en_memoria(self)

    def test_instagram_con_permiso_de_metricas(self):
        servicio = InstagramService()
        pedidos = con_graph(servicio, [ok(MEDIOS_IG), ok({'1789': {'id': '1789', **insights(views=900, reach=600, saved=4, shares=3)},
                                                          '1790': {'id': '1790', **insights(views=120)}})])
        resultado = colector.leer_instagram(servicio, 'ig-1', CONFIG, HOY)
        self.assertEqual((resultado['estado'], resultado['llamadas']), ('completo', 2))
        self.assertEqual(pedidos[1][1]['ids'], '1789,1790')
        primera, segunda = resultado['filas']
        self.assertEqual((primera['me_gusta'], primera['vistas'], primera['alcance'], primera['guardados'], primera['tipo']),
                         (31, 900, 600, 4, 'reels'))
        self.assertEqual((segunda['me_gusta'], segunda['vistas'], segunda['alcance']), (None, 120, None))
        self.assertEqual(len(resultado['filas']), 2)

    def test_instagram_codigo_100_pide_cada_metrica_y_guarda_las_vistas(self):
        servicio = InstagramService()
        pedidos = con_graph(servicio, [
            ok(MEDIOS_IG), falla(100, '(#100) The metric shares is not supported for this media'),
            ok({'1789': {'id': '1789', **insights(views=900)}, '1790': {'id': '1790', **insights(views=120)}}),
            ok({'1789': {'id': '1789', **insights(reach=600)}}),
            ok({'1789': {'id': '1789', **insights(saved=4)}}),
            falla(100, '(#100) The metric shares is not supported for this media')])
        resultado = colector.leer_instagram(servicio, 'ig-1', CONFIG, HOY)
        self.assertEqual([p[1]['fields'] for p in pedidos[2:]],
                         ['insights.metric(views){name,values}', 'insights.metric(reach){name,values}',
                          'insights.metric(saved){name,values}', 'insights.metric(shares){name,values}'])
        primera, segunda = resultado['filas']
        self.assertEqual((primera['vistas'], primera['alcance'], primera['guardados'], primera['compartidos']), (900, 600, 4, None))
        self.assertEqual(segunda['vistas'], 120)
        self.assertEqual(primera['faltan'], ['compartidos'])
        self.assertEqual(resultado['estado'], 'parcial')

    def test_instagram_sin_permiso_de_metricas_no_inventa_ceros(self):
        servicio = InstagramService()
        con_graph(servicio, [ok(MEDIOS_IG), falla(10, '(#10) Application does not have permission for this action')])
        resultado = colector.leer_instagram(servicio, 'ig-1', CONFIG, HOY)
        self.assertEqual(resultado['estado'], 'sin_permiso')
        self.assertIn('instagram_manage_insights', resultado['motivo'])
        primera = resultado['filas'][0]
        self.assertEqual((primera['me_gusta'], primera['comentarios'], primera['vistas'], primera['alcance']), (31, 7, None, None))
        self.assertEqual(primera['faltan'], ['vistas', 'alcance', 'guardados', 'compartidos'])

    def test_instagram_token_vencido_y_limite(self):
        servicio = InstagramService()
        con_graph(servicio, [falla(190, 'Error validating access token: token=EAAG-secreto')])
        resultado = colector.leer_instagram(servicio, 'ig-1', CONFIG, HOY)
        self.assertEqual((resultado['estado'], resultado['filas']), ('sin_conexion', []))
        self.assertNotIn('EAAG', json.dumps(resultado, default=str))
        servicio = InstagramService()
        con_graph(servicio, [falla(4, 'Application request limit reached')])
        resultado = colector.leer_instagram(servicio, 'ig-1', CONFIG, HOY)
        self.assertEqual((resultado['estado'], resultado['freno']), ('parcial', True))
        servicio = InstagramService()
        con_graph(servicio, [{'success': False, 'data': {}, 'error': 'ConnectionError'}])
        self.assertEqual(colector.leer_instagram(servicio, 'ig-1', CONFIG, HOY)['estado'], 'error')

    def test_facebook_sin_read_insights(self):
        servicio = MessengerService()
        posts = {'data': [{'id': '100_1', 'message': 'Hola', 'created_time': '2026-11-30T15:00:00+0000',
                           'shares': {'count': 2}, 'comments': {'summary': {'total_count': 3}}, 'reactions': {'summary': {'total_count': 9}}},
                          {'id': '100_2', 'message': 'Sin resumen', 'created_time': '2026-11-30T16:00:00+0000'}]}
        con_graph(servicio, [falla(10, '(#10) Requires read_insights permission'), ok(posts)])
        resultado = colector.leer_facebook(servicio, 'fb-1', CONFIG, HOY)
        self.assertEqual((resultado['estado'], resultado['llamadas']), ('sin_permiso', 2))
        fila = resultado['filas'][0]
        self.assertEqual((fila['me_gusta'], fila['comentarios'], fila['compartidos'], fila['vistas'], fila['faltan']),
                         (9, 3, 2, None, ['vistas', 'alcance']))
        sin_resumen = resultado['filas'][1]
        self.assertEqual((sin_resumen['me_gusta'], sin_resumen['comentarios'], sin_resumen['compartidos']), (None, None, 0))
        grilla = MessengerService()
        con_graph(grilla, [falla(10), ok(posts)])
        self.assertEqual(grilla.listar_publicaciones('fb-1')['publicaciones'][1]['like_count'], 0)

    def test_facebook_con_limite_en_las_metricas_pone_el_freno(self):
        servicio = MessengerService()
        posts = {'data': [{'id': '100_1', 'created_time': '2026-11-30T15:00:00+0000', 'reactions': {'summary': {'total_count': 9}}}]}
        con_graph(servicio, [falla(613, 'Calls to this api have exceeded the rate limit.'), ok(posts)])
        resultado = colector.leer_facebook(servicio, 'fb-1', CONFIG, HOY)
        self.assertEqual((resultado['estado'], resultado['motivo'], resultado['freno']), ('parcial', colector.MOTIVO_FRENO, True))
        self.assertEqual(resultado['filas'][0]['me_gusta'], 9)

    def test_tiktok_pagina_y_corta_en_videos_viejos(self):
        from whatsapp.cuentas_oauth import ErrorRed
        reciente = int(time.mktime((2026, 11, 30, 12, 0, 0, 0, 0, 0)))
        viejo = int(time.mktime((2026, 6, 1, 12, 0, 0, 0, 0, 0)))
        cliente = mock.MagicMock()
        cliente.videos.side_effect = [
            {'videos': [{'id': 'v1', 'titulo': 'Capuchino', 'fecha': reciente, 'vistas': 1800, 'me_gusta': 120, 'comentarios': 9, 'compartidos': 4}],
             'cursor': 10, 'hay_mas': True},
            {'videos': [{'id': 'v0', 'titulo': 'Viejo', 'fecha': viejo, 'vistas': 5}], 'cursor': 20, 'hay_mas': True}]
        resultado = colector.leer_tiktok(cliente, HOY)
        self.assertEqual((resultado['estado'], resultado['llamadas'], len(resultado['filas'])), ('completo', 2, 1))
        self.assertEqual(resultado['filas'][0]['alcance'], None)
        self.assertEqual(cliente.videos.call_args_list[0].kwargs, {'cursor': None, 'crudos': True})
        cliente = mock.MagicMock()
        cliente.videos.return_value = {'videos': [{'id': 'v2', 'fecha': reciente, 'vistas': 50, 'me_gusta': None,
                                                   'comentarios': 0, 'compartidos': None}], 'hay_mas': False}
        fila = colector.leer_tiktok(cliente, HOY)['filas'][0]
        self.assertEqual((fila['vistas'], fila['me_gusta'], fila['comentarios'], fila['faltan']), (50, None, 0, ['me_gusta', 'compartidos']))
        cliente = mock.MagicMock()
        cliente.videos.side_effect = ErrorRed('Falta un permiso de TikTok.', motivo='scope_not_authorized')
        self.assertEqual(colector.leer_tiktok(cliente, HOY)['estado'], 'sin_permiso')
        cliente.videos.side_effect = ErrorRed('Vuelve a conectar.', reconectar=True)
        self.assertEqual(colector.leer_tiktok(cliente, HOY)['estado'], 'sin_conexion')

    def test_tiktok_cliente_crudo_y_pantalla_igual(self):
        from tiktok import api_contenido
        respuesta = mock.MagicMock(status_code=200)
        cuerpo = {'data': {'videos': [{'id': 'v1', 'title': 'Capuchino', 'view_count': 1800, 'like_count': 0}],
                           'cursor': 1, 'has_more': False}, 'error': {'code': 'ok'}}
        with mock.patch.object(api_contenido, 'pedir', return_value=respuesta), mock.patch.object(api_contenido, 'json_de', return_value=cuerpo):
            cliente = api_contenido.ClienteTikTok(SimpleNamespace(access_token='t'))
            crudo = cliente.videos(crudos=True)['videos'][0]
            pantalla = cliente.videos()['videos'][0]
        self.assertEqual((crudo['vistas'], crudo['me_gusta'], crudo['comentarios'], crudo['compartidos']), (1800, 0, None, None))
        self.assertEqual((pantalla['vistas'], pantalla['me_gusta'], pantalla['comentarios'], pantalla['compartidos']), (1800, 0, 0, 0))

    def test_youtube_para_al_aviso_de_cuota(self):
        llamadas = []

        class Servicio:
            def _get(self, recurso, operacion, parametros):
                llamadas.append(operacion)
                return {}

            def videos(self, limite=25):
                self._get('playlistItems', 'playlistItems.list', {})
                return []

        with mock.patch('youtube.cuota.uso', return_value={'nivel': 'aviso', 'porcentaje': 81}):
            resultado = colector.leer_youtube(Servicio(), HOY)
        self.assertEqual((resultado['estado'], resultado['motivo'], llamadas), ('parcial', colector.MOTIVO_CUOTA, []))
        with mock.patch('youtube.cuota.uso', return_value={'nivel': 'ok', 'porcentaje': 10}):
            self.assertEqual(colector.leer_youtube(Servicio(), HOY)['estado'], 'completo')
        self.assertEqual(llamadas, ['playlistItems.list'])

    def test_youtube_cuota_y_estadisticas(self):
        from youtube.cuota import CuotaAgotada
        servicio = mock.MagicMock()
        servicio.videos.return_value = [{'id': 'abc123def45', 'snippet': {'title': 'Short', 'publishedAt': '2026-11-29T10:00:00Z'},
                                         'statistics': {'viewCount': '4200', 'likeCount': '260'}}]
        resultado = colector.leer_youtube(servicio, HOY)
        fila = resultado['filas'][0]
        self.assertEqual((fila['vistas'], fila['me_gusta'], fila['comentarios'], fila['alcance']), (4200, 260, None, None))
        servicio.videos.side_effect = CuotaAgotada('agotada')
        self.assertEqual(colector.leer_youtube(servicio, HOY)['estado'], 'parcial')
        from whatsapp.cuentas_oauth import ErrorRed
        servicio.videos.side_effect = ErrorRed('Cuota', estado=403, motivo='quotaExceeded')
        self.assertEqual(colector.leer_youtube(servicio, HOY)['motivo'], colector.MOTIVO_CUOTA)
        servicio.videos.side_effect = ErrorRed('Vuelve a conectar.', estado=401, reconectar=True)
        self.assertEqual(colector.leer_youtube(servicio, HOY)['estado'], 'sin_conexion')

    def test_linkedin(self):
        servicio = mock.MagicMock()
        servicio.listar_publicaciones.return_value = {'success': True, 'publicaciones': [
            {'id': 'urn:li:share:1', 'caption': 'Cenas', 'timestamp': '2026-11-29T10:00:00+0000', 'like_count': 84, 'comments_count': None}]}
        fila = colector.leer_linkedin(servicio, HOY)['filas'][0]
        self.assertEqual((fila['me_gusta'], fila['comentarios'], fila['vistas']), (84, None, None))
        servicio.listar_publicaciones.return_value = {'success': False, 'error': 'Tu usuario de LinkedIn ya no administra esta página.'}
        resultado = colector.leer_linkedin(servicio, HOY)
        self.assertEqual((resultado['estado'], resultado['motivo']), ('error', colector.MOTIVO_RECHAZO))
        servicio.listar_publicaciones.return_value = {'success': False, 'error': 'Vuelve a conectar.', 'reconectar': True,
                                                      'motivo': 'no_autorizado'}
        resultado = colector.leer_linkedin(servicio, HOY)
        self.assertEqual((resultado['estado'], resultado['motivo']), ('sin_conexion', colector.MOTIVO_VENCIDA))

    def test_linkedin_avisa_si_hay_que_reconectar(self):
        from linkedin.servicio import ServicioLinkedIn
        from whatsapp.cuentas_oauth import ErrorRed
        servicio = ServicioLinkedIn(SimpleNamespace(access_token='t', cuenta_id='urn:li:organization:1'))
        with mock.patch.object(ServicioLinkedIn, '_llamar', side_effect=ErrorRed('Vuelve a conectar.', estado=401, motivo='no_autorizado', reconectar=True)):
            respuesta = servicio.listar_publicaciones(limite=5)
        self.assertEqual((respuesta['success'], respuesta['reconectar'], respuesta['motivo']), (False, True, 'no_autorizado'))

    def test_fila_de_anuncio(self):
        fila = colector.fila_de_anuncio({
            'campaign_id': '7001', 'campaign_name': 'Navidad', 'ad_id': '9001', 'account_currency': 'USD', 'spend': '12.40',
            'impressions': '2100', 'reach': '1500', 'frequency': '1.4', 'clicks': '61',
            'actions': [{'action_type': 'onsite_conversion.messaging_conversation_started_7d', 'value': '5'},
                        {'action_type': 'video_view', 'value': '300'}],
            'action_values': [{'action_type': 'purchase', 'value': '84.50'}]})
        self.assertEqual((fila['gasto'], fila['chats_meta'], fila['valor_compras_meta'], fila['frecuencia']),
                         (Decimal('12.40'), 5, Decimal('84.5'), Decimal('1.4')))
        self.assertEqual(fila['acciones'], {'onsite_conversion.messaging_conversation_started_7d': '5'})
        sin_acciones = colector.fila_de_anuncio({'ad_id': '1', 'spend': '0'})
        self.assertEqual((sin_acciones['chats_meta'], sin_acciones['impresiones'], sin_acciones['alcance']), (None, None, None))


class Respuesta:
    def __init__(self, cuerpo, estado=200, cabeceras=None):
        self.status_code, self._cuerpo, self.headers = estado, cuerpo, cabeceras or {}

    def json(self):
        return self._cuerpo


def fila_insights(anuncio, dia, gasto, chats='3'):
    return {'campaign_id': '7001', 'campaign_name': 'Navidad', 'adset_id': '8001', 'adset_name': 'Quito', 'ad_id': anuncio,
            'ad_name': f'Anuncio {anuncio}', 'account_currency': 'USD', 'spend': gasto, 'impressions': '1000', 'reach': '700',
            'clicks': '20', 'date_start': dia, 'date_stop': dia,
            'actions': [{'action_type': 'onsite_conversion.messaging_conversation_started_7d', 'value': chats}]}


class CorridaTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigMeta, SesionWhatsApp
        self.estado = estado_en_memoria(self)
        mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        self.dueno = Usuario.objects.create_user(username='dueno', password='x', is_staff=True)
        crear = lambda nombre, proveedor, **extra: SesionWhatsApp.objects.create(
            nombre=nombre, numero=nombre, session_id=f'{nombre}-s', usuario=self.dueno, proveedor=proveedor,
            estado='conectado', **extra)
        self.ig = crear('ig', 'instagram')
        self.fb = crear('fb', 'messenger')
        self.inactiva = crear('ig2', 'instagram', activo=False)
        self.wa1 = crear('wa1', 'meta')
        self.wa2 = crear('wa2', 'meta')
        ConfigMeta.objects.create(sesion=self.wa1, waba_id='w1', phone_number_id='1', access_token='T1', ad_account_id='1234')
        ConfigMeta.objects.create(sesion=self.wa2, waba_id='w2', phone_number_id='2', access_token='T2', ad_account_id='act_1234')
        self.respuestas = {}

    def preparar_con(self, por_cuenta):
        def preparar(sesion, hoy, freno=None):
            valor = por_cuenta[sesion.pk]
            red = colector.REDES_ORGANICAS[sesion.proveedor]
            return red, valor if isinstance(valor, dict) else valor
        return mock.patch.object(colector, '_preparar_organica', side_effect=preparar)

    def fila(self, publicacion, **metricas):
        return colector._fila(publicacion, tipo='publicacion', publicada_en=None, texto='x', **metricas)

    def test_dos_corridas_no_duplican_y_el_dia_sale_de_la_foto_anterior(self):
        from whatsapp.models import MetricaCuentaDia, MetricaPublicacionDia
        MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='1789', fecha=HOY - timedelta(days=1),
                                             me_gusta=20, comentarios=5, vistas=500)
        lectura = lambda: colector._resultado([self.fila('1789', me_gusta=31, comentarios=7, vistas=900, alcance=600),
                                               self.fila('1790', me_gusta=3)], llamadas=2)
        with self.preparar_con({self.ig.pk: lectura, self.fb.pk: colector._resultado(estado='sin_conexion', motivo='x')}):
            for _ in range(2):
                colector.Corrida(hoy=HOY, hilos=1).organico()
        self.assertEqual(MetricaPublicacionDia.objects.filter(fecha=HOY).count(), 2)
        self.assertEqual(MetricaCuentaDia.objects.filter(fecha=HOY).count(), 2)
        dia = MetricaCuentaDia.objects.get(sesion=self.ig, fecha=HOY)
        self.assertEqual((dia.me_gusta, dia.comentarios, dia.vistas, dia.alcance, dia.estado, dia.origen),
                         (11, 2, 400, None, 'completo', 'foto'))
        self.assertEqual(MetricaCuentaDia.objects.get(sesion=self.fb, fecha=HOY).estado, 'sin_conexion')
        self.assertFalse(MetricaCuentaDia.objects.filter(sesion=self.inactiva).exists())

    def test_tiktok_solo_de_mensajes_no_entra(self):
        from whatsapp.models import ConfigOAuthRed, SesionWhatsApp
        mensajes = SesionWhatsApp.objects.create(nombre='tt', numero='tt', session_id='tt-s', usuario=self.dueno,
                                                 proveedor='tiktok', estado='conectado')
        oauth = SesionWhatsApp.objects.create(nombre='tt2', numero='tt2', session_id='tt2-s', usuario=self.dueno,
                                              proveedor='tiktok', estado='conectado')
        ConfigOAuthRed.objects.create(sesion=oauth, red='tiktok', cuenta_id='open-1')
        ids = [s.pk for s in colector.cuentas_organicas()]
        self.assertIn(oauth.pk, ids)
        self.assertNotIn(mensajes.pk, ids)
        self.assertEqual(ids, sorted(ids))

    def test_primer_dia_no_inventa_ceros(self):
        from whatsapp.models import MetricaCuentaDia, MetricaPublicacionDia
        with self.preparar_con({self.ig.pk: lambda: colector._resultado([self.fila('1789', me_gusta=31)], llamadas=1),
                                self.fb.pk: lambda: colector._resultado([], llamadas=1)}):
            colector.Corrida(hoy=HOY, hilos=1).organico()
        self.assertEqual(MetricaPublicacionDia.objects.get().me_gusta, 31)
        dia = MetricaCuentaDia.objects.get(sesion=self.ig, fecha=HOY)
        self.assertEqual((dia.me_gusta, dia.vistas), (None, None))
        self.assertEqual(MetricaCuentaDia.objects.get(sesion=self.fb, fecha=HOY).me_gusta, None)

    def test_estados_y_un_fallo_no_pisa_un_dia_completo(self):
        from whatsapp.models import MetricaCuentaDia
        for estado in ('sin_permiso', 'sin_conexion', 'parcial', 'error'):
            with self.preparar_con({self.ig.pk: lambda e=estado: colector._resultado(estado=e, motivo=f'motivo {e}', llamadas=1),
                                    self.fb.pk: colector._resultado(estado='sin_conexion')}):
                colector.Corrida(hoy=HOY, hilos=1).organico([self.ig.pk])
            dia = MetricaCuentaDia.objects.get(sesion=self.ig, fecha=HOY)
            self.assertEqual((dia.estado, dia.motivo), (estado, f'motivo {estado}'))
        with self.preparar_con({self.ig.pk: lambda: colector._resultado([self.fila('1', me_gusta=1)], llamadas=1)}):
            colector.Corrida(hoy=HOY, hilos=1).organico([self.ig.pk])
        with self.preparar_con({self.ig.pk: lambda: colector._resultado(estado='error', motivo='cayó', llamadas=1)}):
            colector.Corrida(hoy=HOY, hilos=1).organico([self.ig.pk])
        self.assertEqual(MetricaCuentaDia.objects.get(sesion=self.ig, fecha=HOY).estado, 'completo')

    def test_tope_de_llamadas(self):
        from whatsapp.models import MetricaCuentaDia
        llamadas = []
        lector = lambda: llamadas.append(1) or colector._resultado([], llamadas=3)
        with self.preparar_con({self.ig.pk: lector, self.fb.pk: lector}):
            corrida = colector.Corrida(hoy=HOY, hilos=1, tope_llamadas=4)
            corrida.organico()
        self.assertEqual(len(llamadas), 1)
        self.assertEqual(MetricaCuentaDia.objects.get(sesion=self.fb, fecha=HOY).motivo, colector.MOTIVO_TOPE)
        self.assertEqual(MetricaCuentaDia.objects.get(sesion=self.fb, fecha=HOY).estado, 'parcial')

    def test_cuatro_hilos_como_maximo(self):
        from whatsapp.models import SesionWhatsApp
        cuentas = {self.ig.pk: None, self.fb.pk: None}
        for n in range(6):
            cuentas[SesionWhatsApp.objects.create(nombre=f'x{n}', numero=f'x{n}', session_id=f'x{n}', usuario=self.dueno,
                                                  proveedor='instagram', estado='conectado').pk] = None
        en_curso, maximo, candado = [0], [0], threading.Lock()

        def lector():
            with candado:
                en_curso[0] += 1
                maximo[0] = max(maximo[0], en_curso[0])
            time.sleep(0.05)
            with candado:
                en_curso[0] -= 1
            return colector._resultado([], llamadas=1)

        with self.preparar_con({pk: lector for pk in cuentas}), mock.patch.object(colector.connection, 'close'):
            corrida = colector.Corrida(hoy=HOY, hilos=8)
            corrida.organico()
        self.assertEqual(corrida.hilos, 4)
        self.assertLessEqual(maximo[0], 4)
        self.assertGreater(maximo[0], 1)
        self.assertEqual(len(corrida.resumen), 8)

    def test_vista_previa_no_llama_ni_escribe(self):
        from whatsapp.models import MetricaCuentaDia
        with mock.patch.object(colector, '_preparar_organica') as preparar, mock.patch('whatsapp.services_ads.requests.get') as get:
            corrida = colector.Corrida(hoy=HOY, vista_previa=True)
            corrida.organico()
            corrida.pauta()
        preparar.assert_not_called()
        get.assert_not_called()
        self.assertFalse(MetricaCuentaDia.objects.exists())
        self.assertEqual({f['estado'] for f in corrida.resumen}, {'vista_previa'})
        self.assertEqual([f['llamadas_estimadas'] for f in corrida.resumen if f['red'] == 'meta'], [5])

    def pedir_pauta(self, respuestas, **opciones):
        pedidos = []

        def get(url, params=None, timeout=None):
            pedidos.append((url, dict(params)))
            return respuestas[len(pedidos) - 1]

        with mock.patch('whatsapp.services_ads.requests.get', side_effect=get):
            corrida = colector.Corrida(hoy=HOY, hilos=1)
            corrida.pauta(**opciones)
        return corrida, pedidos

    def test_pauta_una_vez_por_cuenta_publicitaria_y_sin_duplicar(self):
        from whatsapp.models import MetricaAnuncioDia, MetricaCuentaDia
        filas = [fila_insights('9001', '2026-11-29', '10.00'), fila_insights('9001', '2026-11-30', '12.40', '5'),
                 fila_insights('9002', '2026-11-30', '3.10', '0')]
        for _ in range(2):
            corrida, pedidos = self.pedir_pauta([Respuesta({'data': filas})])
            self.assertEqual(len(pedidos), 1)
        self.assertIn('act_1234', pedidos[0][0])
        self.assertEqual(json.loads(pedidos[0][1]['time_range']), {'since': '2026-11-29', 'until': '2026-12-01'})
        self.assertEqual(MetricaAnuncioDia.objects.count(), 3)
        self.assertEqual(set(MetricaAnuncioDia.objects.values_list('sesion_id', flat=True)), {self.wa1.pk})
        anuncio = MetricaAnuncioDia.objects.get(anuncio_id='9001', fecha=date(2026, 11, 30))
        self.assertEqual((anuncio.gasto, anuncio.chats_meta, anuncio.moneda), (Decimal('12.40'), 5, 'USD'))
        dias = {d.fecha: d for d in MetricaCuentaDia.objects.filter(fuente='pauta')}
        self.assertEqual(dias[date(2026, 11, 30)].gasto, Decimal('15.50'))
        self.assertEqual(dias[date(2026, 12, 1)].gasto, Decimal('0'))
        self.assertEqual((dias[date(2026, 11, 29)].estado, dias[date(2026, 11, 29)].origen, dias[date(2026, 11, 29)].red),
                         ('completo', 'diario', 'meta'))
        self.assertEqual(corrida.resumen[0]['cuenta'], self.wa1.pk)

    def crear_meta(self, nombre, usuario, act, token='T'):
        from whatsapp.models import ConfigMeta, SesionWhatsApp
        sesion = SesionWhatsApp.objects.create(nombre=nombre, numero=nombre, session_id=f'{nombre}-s', usuario=usuario,
                                               proveedor='meta', estado='conectado')
        ConfigMeta.objects.create(sesion=sesion, waba_id=f'w{nombre}', phone_number_id=nombre, access_token=token, ad_account_id=act)
        return sesion

    def test_primera_vez_gana_la_de_menor_id_que_puede_leer(self):
        from autenticacion.models import Usuario
        otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True)
        sin_token = self.crear_meta('wa0', self.dueno, '999', token='')
        ajena = self.crear_meta('wa9', otro, '999')
        self.crear_meta('wa8', self.dueno, 'act_999')
        self.crear_meta('wa7', self.dueno, '999')
        duenas = dict(colector.cuentas_de_pauta())
        self.assertEqual(duenas['act_999'].pk, ajena.pk)
        self.assertNotEqual(duenas['act_999'].pk, sin_token.pk)

    def intento(self, sesion, estado, minutos):
        from django.utils import timezone
        from whatsapp.models import MetricaCuentaDia
        return MetricaCuentaDia.objects.create(sesion=sesion, fuente='pauta', red='meta', fecha=HOY - timedelta(days=minutos),
                                               estado=estado, capturado_en=timezone.now() - timedelta(minutes=minutos))

    def test_otro_equipo_no_se_queda_la_cuenta_sumando_sesiones(self):
        from autenticacion.models import Usuario
        self.intento(self.wa2, 'completo', 1)
        self.assertEqual(dict(colector.cuentas_de_pauta())['act_1234'].pk, self.wa2.pk)
        otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True)
        for n in range(3):
            self.crear_meta(f'x{n}', otro, '1234')
        self.assertEqual(dict(colector.cuentas_de_pauta())['act_1234'].pk, self.wa2.pk)

    def test_la_duena_que_pierde_el_permiso_pasa_a_la_siguiente(self):
        self.intento(self.wa1, 'completo', 30)
        self.assertEqual(dict(colector.cuentas_de_pauta())['act_1234'].pk, self.wa1.pk)
        self.intento(self.wa1, 'sin_permiso', 5)
        self.assertEqual(dict(colector.cuentas_de_pauta())['act_1234'].pk, self.wa2.pk)
        self.intento(self.wa2, 'parcial', 1)
        self.assertEqual(dict(colector.cuentas_de_pauta())['act_1234'].pk, self.wa2.pk)

    def test_la_duena_que_desaparece_pasa_a_la_de_menor_id(self):
        self.intento(self.wa1, 'completo', 1)
        self.wa1.activo = False
        self.wa1.save()
        self.assertEqual(dict(colector.cuentas_de_pauta())['act_1234'].pk, self.wa2.pk)

    def noches(self, cuantas, sirve):
        """Corre la pauta `cuantas` noches seguidas; responde sin permiso salvo al token de `sirve`. Dueña de cada noche."""
        duenas = []

        def get(url, params=None, timeout=None):
            if params.get('access_token') == sirve:
                return Respuesta({'data': [fila_insights('9001', params and json.loads(params['time_range'])['until'], '5.00')]})
            return Respuesta({'error': {'code': 10, 'message': 'no'}}, estado=400)

        for noche in range(cuantas):
            with mock.patch('whatsapp.services_ads.requests.get', side_effect=get):
                corrida = colector.Corrida(hoy=HOY + timedelta(days=noche), hilos=1)
                corrida.pauta()
            duenas.append(corrida.resumen[0]['cuenta'])
        return duenas

    def test_la_rotacion_termina_fija_en_la_que_sirve(self):
        o0 = self.crear_meta('o0', self.dueno, '1234', token='T-SIRVE')
        self.assertEqual(self.noches(5, 'T-SIRVE'), [self.wa1.pk, self.wa2.pk, o0.pk, o0.pk, o0.pk])

    def test_si_todas_fallan_avanza_una_por_noche(self):
        o0 = self.crear_meta('o0', self.dueno, '1234', token='T-NADA')
        self.assertEqual(self.noches(5, 'ninguno'), [self.wa1.pk, self.wa2.pk, o0.pk, self.wa1.pk, self.wa2.pk])

    def test_pauta_completa_pone_en_cero_lo_que_ya_no_vuelve(self):
        from whatsapp.models import MetricaAnuncioDia, MetricaCuentaDia
        primera = [fila_insights('9001', '2026-11-30', '12.40', '5'), fila_insights('9002', '2026-11-30', '3.10')]
        self.pedir_pauta([Respuesta({'data': primera})])
        segunda = [{**fila_insights('9001', '2026-11-30', '11.00'), 'actions': []}]
        self.pedir_pauta([Respuesta({'data': segunda})])
        cero = MetricaAnuncioDia.objects.get(anuncio_id='9002')
        self.assertEqual((cero.gasto, cero.impresiones, cero.alcance, cero.clics, cero.chats_meta, cero.valor_compras_meta,
                          cero.frecuencia, cero.acciones, cero.anuncio_nombre),
                         (Decimal('0'), 0, 0, 0, 0, None, None, {}, 'Anuncio 9002'))
        anuncio = MetricaAnuncioDia.objects.get(anuncio_id='9001')
        self.assertEqual((anuncio.gasto, anuncio.acciones, anuncio.chats_meta), (Decimal('11.00'), {}, 5))
        self.assertEqual(MetricaCuentaDia.objects.get(fuente='pauta', fecha=date(2026, 11, 30)).gasto, Decimal('11.00'))

    def test_la_duena_es_la_de_menor_id_y_cuenta_filtra(self):
        self.assertEqual([s.pk for _, s in colector.cuentas_de_pauta()], [self.wa1.pk])
        self.assertEqual(colector.cuentas_de_pauta([self.wa2.pk]), [])
        self.assertEqual(colector.cuentas_de_pauta([self.wa1.pk])[0][0], 'act_1234')

    def test_pauta_sin_permiso_parcial_y_freno(self):
        from whatsapp.models import MetricaCuentaDia
        self.pedir_pauta([Respuesta({'error': {'code': 10, 'message': 'no'}}, estado=400)])
        dia = MetricaCuentaDia.objects.get(fuente='pauta')
        self.assertEqual((dia.estado, dia.gasto, dia.fecha), ('sin_permiso', None, HOY))
        MetricaCuentaDia.objects.all().delete()
        pagina = {'data': [fila_insights('9001', '2026-11-30', '12.40')],
                  'paging': {'cursors': {'after': 'c1'}, 'next': 'https://graph.invalid/next'}}
        uso = {'X-FB-Ads-Insights-Throttle': json.dumps({'app_id_util_pct': 90})}
        corrida, pedidos = self.pedir_pauta([Respuesta(pagina, cabeceras=uso)])
        self.assertEqual(len(pedidos), 1)
        self.assertTrue(corrida.freno_meta)
        dias = {d.fecha: d for d in MetricaCuentaDia.objects.filter(fuente='pauta')}
        self.assertEqual((dias[date(2026, 11, 30)].estado, dias[date(2026, 11, 30)].gasto), ('parcial', Decimal('12.40')))
        self.assertNotIn(date(2026, 12, 1), dias)

    def test_freno_de_meta_actua_dentro_de_la_misma_corrida(self):
        from whatsapp.models import MetricaCuentaDia
        servicio_fb = MessengerService()
        pedidos_fb = con_graph(servicio_fb, [ok({'data': []})])
        primera = lambda: colector._resultado(estado='parcial', motivo=colector.MOTIVO_FRENO, llamadas=1, freno=True)

        def preparar(sesion, hoy, freno=None):
            if sesion.pk == self.ig.pk:
                return 'instagram', primera
            return 'facebook', lambda: colector.leer_facebook(servicio_fb, 'fb-1', CONFIG, hoy, freno)

        with mock.patch.object(colector, '_preparar_organica', side_effect=preparar):
            corrida = colector.Corrida(hoy=HOY, hilos=1)
            corrida.organico()
        self.assertTrue(corrida.freno_meta)
        self.assertEqual(pedidos_fb, [])
        dia = MetricaCuentaDia.objects.get(sesion=self.fb, fecha=HOY)
        self.assertEqual((dia.estado, dia.motivo), ('parcial', colector.MOTIVO_FRENO))

    def test_freno_puesto_antes_salta_sin_preparar_lector(self):
        from whatsapp.models import MetricaCuentaDia
        llamadas = []
        with self.preparar_con({self.ig.pk: lambda: llamadas.append('ig') or colector._resultado([], llamadas=1),
                                self.fb.pk: lambda: llamadas.append('fb') or colector._resultado([], llamadas=1)}):
            corrida = colector.Corrida(hoy=HOY, hilos=1)
            corrida.freno.set()
            corrida.organico()
        self.assertEqual(llamadas, [])
        self.assertEqual(MetricaCuentaDia.objects.get(sesion=self.ig, fecha=HOY).motivo, colector.MOTIVO_FRENO)

    def test_pase_parcial_no_pisa_un_dia_completo(self):
        from whatsapp.models import MetricaCuentaDia, MetricaPublicacionDia
        MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='1789', fecha=HOY - timedelta(days=1),
                                             me_gusta=20, vistas=500)
        completa = lambda: colector._resultado([self.fila('1789', me_gusta=31, vistas=900)], llamadas=2)
        parcial = lambda: colector._resultado([self.fila('1789', me_gusta=33, faltan=['vistas'])], estado='sin_permiso',
                                              motivo='falta', llamadas=1)
        with self.preparar_con({self.ig.pk: completa}):
            colector.Corrida(hoy=HOY, hilos=1).organico([self.ig.pk])
        with self.preparar_con({self.ig.pk: parcial}):
            colector.Corrida(hoy=HOY, hilos=1).organico([self.ig.pk])
        foto = MetricaPublicacionDia.objects.get(fecha=HOY)
        self.assertEqual((foto.me_gusta, foto.vistas, foto.faltan), (33, 900, []))
        dia = MetricaCuentaDia.objects.get(sesion=self.ig, fecha=HOY)
        self.assertEqual((dia.estado, dia.me_gusta, dia.vistas, dia.llamadas), ('completo', 13, 400, 3))

    def test_pauta_parcial_no_pisa_un_dia_completo(self):
        from whatsapp.models import MetricaAnuncioDia, MetricaCuentaDia
        filas = [fila_insights('9001', '2026-11-30', '12.40', '5'), fila_insights('9002', '2026-11-30', '3.10')]
        self.pedir_pauta([Respuesta({'data': filas})])
        pagina = {'data': [{**fila_insights('9001', '2026-11-30', '12.40'), 'reach': None, 'actions': []}],
                  'paging': {'cursors': {'after': 'c1'}, 'next': 'https://graph.invalid/next'}}
        self.pedir_pauta([Respuesta(pagina, cabeceras={'X-FB-Ads-Insights-Throttle': json.dumps({'app_id_util_pct': 95})})])
        self.pedir_pauta([Respuesta({'error': {'code': 2, 'message': 'x'}}, estado=500)])
        dias = {d.fecha: d for d in MetricaCuentaDia.objects.filter(fuente='pauta')}
        self.assertEqual((dias[date(2026, 11, 30)].estado, dias[date(2026, 11, 30)].gasto), ('completo', Decimal('15.50')))
        self.assertEqual((dias[date(2026, 12, 1)].estado, dias[date(2026, 12, 1)].gasto), ('completo', Decimal('0')))
        anuncio = MetricaAnuncioDia.objects.get(anuncio_id='9001')
        self.assertEqual((anuncio.alcance, anuncio.chats_meta), (700, 5))

    def test_relleno_de_pauta_en_tramos_de_30_dias(self):
        corrida, pedidos = self.pedir_pauta([Respuesta({'data': []}), Respuesta({'data': []})], dias=45)
        self.assertEqual([json.loads(p[1]['time_range']) for p in pedidos],
                         [{'since': '2026-10-18', 'until': '2026-11-16'}, {'since': '2026-11-17', 'until': '2026-12-01'}])

    def test_retencion_en_tandas(self):
        from whatsapp.models import MetricaAnuncioDia, MetricaCuentaDia, MetricaPublicacionDia
        viejo, reciente = date(2025, 10, 1), date(2026, 11, 1)
        for n in range(7):
            MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id=str(n), fecha=viejo)
        MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='nuevo', fecha=reciente)
        MetricaCuentaDia.objects.create(sesion=self.ig, fuente='organico', red='instagram', fecha=viejo)
        MetricaCuentaDia.objects.create(sesion=self.ig, fuente='organico', red='instagram', fecha=date(2023, 10, 1))
        MetricaAnuncioDia.objects.create(sesion=self.wa1, cuenta_publicitaria='act_1', anuncio_id='1', fecha=date(2023, 1, 1))
        youtube = {f'YouTube {clave}': 0 for clave in ('publicaciones', 'textos_de_fotos', 'cifras_antiguas',
                                                      'cuentas_de_baja', 'sin_autorizacion', 'primera_vez',
                                                      'aplazados')}
        self.assertEqual(colector.retencion(hoy=date(2026, 12, 1), vista_previa=True),
                         {'MetricaPublicacionDia': 7, 'MetricaCuentaDia': 1, 'MetricaAnuncioDia': 1, **youtube})
        self.assertEqual(MetricaPublicacionDia.objects.count(), 8)
        borrados = []
        original = MetricaPublicacionDia.objects.filter

        with mock.patch.object(MetricaPublicacionDia.objects, 'filter', side_effect=lambda *a, **k: (borrados.append(k), original(*a, **k))[1]):
            resultado = colector.retencion(hoy=date(2026, 12, 1), tanda=3)
        self.assertEqual(resultado, {'MetricaPublicacionDia': 7, 'MetricaCuentaDia': 1, 'MetricaAnuncioDia': 1, **youtube})
        self.assertEqual(len([k for k in borrados if 'id__in' in k]), 3)
        self.assertEqual(list(MetricaPublicacionDia.objects.values_list('publicacion_id', flat=True)), ['nuevo'])
        self.assertEqual(MetricaCuentaDia.objects.get().fecha, viejo)

    def test_run_checks_sin_errores(self):
        from django.core import checks
        self.assertEqual([m for m in checks.run_checks() if m.level >= checks.ERROR], [])


class ComandosTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        self.estado = estado_en_memoria(self)
        self.cron = cargar_modulo('cron_jobs/recolectar_metricas.py', 'recolectar_metricas_prueba')
        self.relleno = cargar_modulo('scripts/rellenar_metricas.py', 'rellenar_metricas_prueba')

    def test_candado_por_tarea_atomico_y_con_latido(self):
        organico, otro_organico, pauta = colector.Candado('organico'), colector.Candado('organico'), colector.Candado('pauta')
        self.assertTrue(organico.tomar())
        self.assertFalse(otro_organico.tomar())
        self.assertTrue(pauta.tomar())
        self.assertEqual(self.estado.get(colector.CLAVE_CANDADO + ':organico'), organico.token)
        otro_organico.soltar()
        self.assertIsNotNone(self.estado.get(colector.CLAVE_CANDADO + ':organico'))
        self.assertTrue(organico.renovar())
        organico.soltar()
        pauta.soltar()
        self.assertIsNone(self.estado.get(colector.CLAVE_CANDADO + ':organico'))
        self.assertIsNone(self.estado.get(colector.CLAVE_CANDADO + ':pauta'))
        ajeno = colector.Candado('retencion')
        self.assertTrue(ajeno.tomar())
        self.estado.set(colector.CLAVE_CANDADO + ':retencion', 'de-otro')
        self.assertFalse(ajeno.renovar())
        ajeno.soltar()
        self.assertEqual(self.estado.get(colector.CLAVE_CANDADO + ':retencion'), 'de-otro')

    def test_el_latido_renueva_mientras_corre(self):
        candado = colector.Candado('organico', latido=0.05)
        with mock.patch.object(colector.Candado, 'renovar', return_value=True) as renovar:
            self.assertTrue(candado.tomar())
            time.sleep(0.25)
            candado.soltar()
        self.assertGreaterEqual(renovar.call_count, 2)

    def test_candado_perdido_corta_antes_de_escribir(self):
        from whatsapp.models import MetricaCuentaDia
        candado = colector.Candado('organico', latido=0.05)
        with mock.patch.object(colector.Candado, 'renovar', return_value=False):
            self.assertTrue(candado.tomar())
            candado._hilo.join(1)
        self.assertTrue(candado.perdido.is_set())
        corrida = colector.Corrida(hilos=1)
        corrida.candado = candado
        with mock.patch.object(colector, 'cuentas_organicas', return_value=[SimpleNamespace(pk=1, proveedor='instagram')]), \
                mock.patch.object(colector, '_preparar_organica', return_value=('instagram', lambda: colector._resultado([]))):
            with self.assertRaises(colector.CandadoPerdido):
                corrida.organico()
        self.assertFalse(MetricaCuentaDia.objects.exists())
        with self.assertRaises(colector.CandadoPerdido):
            colector.retencion(candado=candado)
        candado.soltar()

    def test_cron_avisa_si_se_pierde_el_candado(self):
        registros = []
        with mock.patch.object(colector.Corrida, 'organico', side_effect=colector.CandadoPerdido()):
            salida = self.cron.ejecutar(self.cron.leer_argumentos(['--organico']), registrar=lambda t, e: registros.append((t, e)))
        self.assertEqual(salida, 1)
        self.assertIn('se perdió el candado', registros[-1][0])
        self.assertIsNone(self.estado.get(colector.CLAVE_CANDADO + ':organico'))

    def test_cron_salta_la_tarea_ocupada_y_sigue_con_las_otras(self):
        ocupado = colector.Candado('organico')
        self.assertTrue(ocupado.tomar())
        registros = []
        with mock.patch.object(colector.Corrida, 'organico') as organico, mock.patch.object(colector.Corrida, 'pauta') as pauta:
            salida = self.cron.ejecutar(self.cron.leer_argumentos(['--organico', '--pauta', '--cuenta', '42', '--cuenta', '43']),
                                        registrar=lambda t, e: registros.append((t, e)))
        self.assertEqual(salida, 3)
        organico.assert_not_called()
        pauta.assert_called_once_with([42, 43])
        self.assertIsNone(self.estado.get(colector.CLAVE_CANDADO + ':pauta'))
        self.assertEqual(self.estado.get(colector.CLAVE_CANDADO + ':organico'), ocupado.token)
        ocupado.soltar()

    def test_cron_suelta_el_candado_y_pasa_las_cuentas(self):
        registros = []
        with mock.patch.object(colector.Corrida, 'organico') as organico, mock.patch.object(colector.Corrida, 'pauta') as pauta:
            salida = self.cron.ejecutar(self.cron.leer_argumentos(['--organico', '--pauta', '--cuenta', '42', '--cuenta', '43']),
                                        registrar=lambda t, e: registros.append((t, e)))
        self.assertEqual(salida, 0)
        organico.assert_called_once_with([42, 43])
        pauta.assert_called_once_with([42, 43])
        self.assertIsNone(self.estado.get(colector.CLAVE_CANDADO + ':organico'))
        self.assertTrue(registros[-1][1])

    def test_cron_vista_previa_no_toma_candado_ni_borra(self):
        with mock.patch.object(colector, 'retencion', return_value={'MetricaPublicacionDia': 0}) as retencion, \
                mock.patch.object(colector.Candado, 'tomar') as tomar:
            salida = self.cron.ejecutar(self.cron.leer_argumentos(['--retencion', '--vista-previa']), registrar=lambda t, e: None)
        self.assertEqual(salida, 0)
        tomar.assert_not_called()
        retencion.assert_called_once_with(vista_previa=True, candado=None)

    def test_cron_exige_una_tarea(self):
        with self.assertRaises(SystemExit):
            self.cron.leer_argumentos([])

    def test_relleno_por_defecto_es_vista_previa(self):
        with mock.patch.object(colector.Corrida, 'pauta') as pauta, mock.patch.object(colector.Candado, 'tomar') as tomar:
            self.assertEqual(self.relleno.ejecutar(self.relleno.leer_argumentos(['--dias', '60', '--cuenta', '7'])), 0)
        tomar.assert_not_called()
        pauta.assert_called_once_with([7], dias=60)
        with self.assertRaises(SystemExit):
            self.relleno.leer_argumentos(['--dias', '91'])

    def test_relleno_aplicado_toma_el_candado_de_pauta(self):
        with mock.patch.object(colector.Corrida, 'pauta'):
            self.assertEqual(self.relleno.ejecutar(self.relleno.leer_argumentos(['--aplicar'])), 0)
        self.assertIsNone(self.estado.get(colector.CLAVE_CANDADO + ':pauta'))
        ocupado = colector.Candado('pauta')
        ocupado.tomar()
        with mock.patch.object(colector.Corrida, 'pauta') as pauta:
            self.assertEqual(self.relleno.ejecutar(self.relleno.leer_argumentos(['--aplicar'])), 3)
        pauta.assert_not_called()
        ocupado.soltar()
