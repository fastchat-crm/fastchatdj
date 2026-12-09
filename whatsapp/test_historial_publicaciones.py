"""Historial de publicaciones (`whatsapp/historial_publicaciones.py`, `view_historial_publicaciones.py`,
`cron_jobs/importar_historial.py`) con respuestas simuladas: ninguna llamada a las redes y el estado compartido en
memoria (nunca el Redis real). SQLite en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_historial_publicaciones
"""
import json
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, TestCase

from whatsapp import estado_compartido
from whatsapp import historial_publicaciones as historial
from whatsapp.test_cuentas_oauth import SesionFalsa, base_en_memoria

AHORA = datetime(2026, 12, 6, 12, 0, 0)
CONFIG = SimpleNamespace(access_token='token-de-prueba', ig_user_id='ig1', page_id='pagina1', cuenta_id='urn:li:organization:5',
                         datos={})


class RedisFalso:
    """Lo que usa `estado_compartido` de redis-py (get, set con NX y EX, delete, incrby, ttl, expire) y el borrado
    condicional en Lua del candado. Nunca el Redis real."""

    def __init__(self):
        self.datos = {}

    def get(self, clave):
        return self.datos.get(clave)

    def set(self, clave, valor, ex=None, nx=False):
        if nx and clave in self.datos:
            return None
        self.datos[clave] = valor
        return True

    def delete(self, *claves):
        return sum(self.datos.pop(clave, None) is not None for clave in claves)

    def incrby(self, clave, cantidad):
        self.datos[clave] = str(int(self.datos.get(clave) or 0) + cantidad)
        return int(self.datos[clave])

    def ttl(self, clave):
        return 60

    def expire(self, clave, segundos):
        return True

    def eval(self, script, cuantas, clave, token, *argumentos):
        if self.datos.get(clave) == token:
            return self.delete(clave)
        return 0


def ok(data):
    return {'success': True, 'status': 200, 'data': data, 'error': None}


def falla(codigo, mensaje='error'):
    return {'success': False, 'status': 400, 'data': {}, 'error': {'code': codigo, 'message': mensaje}}


def marca(dias_atras):
    return (AHORA - timedelta(days=dias_atras)).strftime('%Y-%m-%dT%H:%M:%S+0000')


class Graph:
    """Servicio de Graph falso: responde por ruta y cursor y guarda cada pedido."""

    def __init__(self, paginas, insights=None):
        self.paginas, self.insights, self.pedidos = paginas, insights, []

    def _graph_request(self, metodo, path, config, timeout=15, params=None):
        params = dict(params or {})
        self.pedidos.append((path, params))
        if path == '':
            return self.insights(params) if callable(self.insights) else (self.insights or ok({}))
        respuesta = self.paginas.get((path, params.get('after', '')))
        if callable(respuesta):
            return respuesta(params)
        return respuesta or falla(100)


def medios(desde, cuantos, dias_por_medio=10):
    return [{'id': f'm{n}', 'caption': f'Texto completo de la publicación {n} ' * 3, 'media_type': 'IMAGE',
             'media_product_type': 'FEED', 'permalink': f'https://www.instagram.com/p/{n}/',
             'media_url': f'https://cdn.invalid/{n}.jpg', 'timestamp': marca(n * dias_por_medio),
             'like_count': n + 1, 'comments_count': n} for n in range(desde, desde + cuantos)]


def pagina_ig(lista, siguiente=''):
    datos = {'data': lista}
    if siguiente:
        datos['paging'] = {'cursors': {'after': siguiente}, 'next': 'https://graph.invalid/next'}
    return ok(datos)


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import SesionWhatsApp
        self.redis = RedisFalso()
        mock.patch.object(estado_compartido, '_conexion', return_value=self.redis).start()
        mock.patch('core.funciones.log').start()
        mock.patch.object(historial, 'ahora', return_value=AHORA).start()
        self.addCleanup(mock.patch.stopall)
        self.dueno = Usuario.objects.create_user(username='dueno', password='x', is_staff=True)
        self.otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True)
        self.invitado = Usuario.objects.create_user(username='invitado', password='x', is_staff=True)
        crear = lambda nombre, proveedor, usuario=None: SesionWhatsApp.objects.create(
            nombre=nombre, numero=nombre, session_id=f'{nombre}-s', usuario=usuario or self.dueno, proveedor=proveedor,
            estado='conectado')
        self.ig = crear('ig', 'instagram')
        self.fb = crear('fb', 'messenger')
        self.tt = crear('tt', 'tiktok')
        self.yt = crear('yt', 'youtube')
        self.li = crear('li', 'linkedin')
        self.ajena = crear('ajena', 'instagram', self.otro)
        from whatsapp.models import ConfigOAuthRed
        for sesion in (self.tt, self.yt, self.li):
            ConfigOAuthRed.objects.create(sesion=sesion, red=sesion.proveedor, cuenta_id=f'{sesion.proveedor}-1',
                                          access_token='acceso')
        self.crear = crear

    def con_contexto(self, sesion, red, servicio):
        contexto = historial.Contexto(sesion, red, servicio, CONFIG)
        return mock.patch.object(historial, 'preparar', return_value=contexto)

    def importacion(self, sesion, rango='todo'):
        trabajo, creada = historial.encolar(sesion, rango)
        self.assertTrue(creada)
        return trabajo

    def hasta_terminar(self, trabajo, maximo=20):
        for _ in range(maximo):
            estado = historial.procesar(trabajo)
            if estado not in historial.ACTIVOS:
                return estado
        return estado


class ImportacionPorRed(Base):
    def test_instagram_pagina_hasta_el_final_con_texto_completo_hora_y_cifras(self):
        from whatsapp.models import PublicacionImportada, SerieCuentaDia
        servicio = Graph({('ig1/media', ''): pagina_ig(medios(0, 3), 'c1'), ('ig1/media', 'c1'): pagina_ig(medios(3, 3), 'c2'),
                          ('ig1/media', 'c2'): pagina_ig(medios(6, 2)),
                          ('ig1', ''): ok({'media_count': 8}),
                          ('ig1/insights', ''): ok({'data': [{'name': 'reach', 'period': 'day', 'values': [
                              {'value': 40, 'end_time': '2026-12-05T08:00:00+0000'},
                              {'value': 55, 'end_time': '2026-12-04T08:00:00+0000'}]}]})},
                         insights=lambda p: ok({i: {'insights': {'data': [{'name': 'views', 'values': [{'value': 100}]}]}}
                                                for i in p['ids'].split(',')}))
        trabajo = self.importacion(self.ig)
        with self.con_contexto(self.ig, 'instagram', servicio):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        trabajo.refresh_from_db()
        self.assertEqual((trabajo.procesadas, trabajo.nuevas, trabajo.total_estimado), (8, 8, 8))
        publicacion = PublicacionImportada.objects.get(sesion=self.ig, publicacion_id='m1')
        self.assertTrue(publicacion.texto.startswith('Texto completo de la publicación 1'))
        self.assertGreater(len(publicacion.texto), 100)
        self.assertEqual((publicacion.me_gusta, publicacion.comentarios, publicacion.vistas, publicacion.alcance),
                         (2, 1, 100, None))
        self.assertEqual(publicacion.publicada_en, historial._fecha_graph(marca(10)))
        self.assertIsNotNone(publicacion.publicada_en)
        self.assertEqual(publicacion.miniatura, 'https://cdn.invalid/1.jpg')
        self.assertEqual(publicacion.cifras_leidas_en, AHORA)
        self.assertEqual(dict(SerieCuentaDia.objects.filter(sesion=self.ig, metrica='alcance').values_list('fecha', 'valor')),
                         {date(2026, 12, 4): 40, date(2026, 12, 3): 55})
        self.assertEqual(estado_compartido.get(historial.clave_avance(trabajo.pk))['estado'], 'terminado')

    def test_rango_corta_en_publicaciones_viejas(self):
        from whatsapp.models import PublicacionImportada
        servicio = Graph({('ig1/media', ''): pagina_ig(medios(0, 5, dias_por_medio=25), 'c1'),
                          ('ig1/media', 'c1'): pagina_ig(medios(5, 5, dias_por_medio=25), 'c2'),
                          ('ig1/insights', ''): ok({'data': []})})
        trabajo = self.importacion(self.ig, rango='90d')
        with self.con_contexto(self.ig, 'instagram', servicio):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        self.assertEqual(PublicacionImportada.objects.filter(sesion=self.ig).count(), 4)
        self.assertNotIn(('ig1/media', {'fields': historial.CAMPOS_IG, 'limit': 50, 'after': 'c2'}), servicio.pedidos)

    def test_facebook_sin_read_insights_repite_sin_metricas_y_lo_recuerda(self):
        from whatsapp.models import PublicacionImportada, SerieCuentaDia
        post = lambda n: {'id': f'p{n}', 'message': f'Mensaje {n}', 'created_time': marca(n), 'permalink_url': f'https://fb.invalid/{n}',
                          'full_picture': 'https://fb.invalid/i.jpg', 'reactions': {'summary': {'total_count': 7}},
                          'comments': {'summary': {'total_count': 2}}}

        def posts(params):
            if 'insights' in params['fields']:
                return falla(10)
            return ok({'data': [post(1), post(2)], 'paging': {'cursors': {'after': 'x'}, 'next': 'n'}}) if not params.get('after') \
                else ok({'data': [post(3)]})

        def pagina_insights(params):
            return ok({'data': [{'name': 'page_media_view', 'period': 'day', 'values': [{'value': 900, 'end_time': '2026-12-05T08:00:00+0000'}]},
                                {'name': 'page_daily_follows_unique', 'period': 'day', 'values': [{'value': 3, 'end_time': '2026-12-05T08:00:00+0000'}]}]})
        servicio = Graph({('pagina1/posts', ''): posts, ('pagina1/posts', 'x'): posts, ('pagina1/insights', ''): pagina_insights})
        trabajo = self.importacion(self.fb, rango='90d')
        with self.con_contexto(self.fb, 'facebook', servicio):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        trabajo.refresh_from_db()
        self.assertTrue(trabajo.datos['fb_sin_insights'])
        self.assertEqual(sum(1 for path, p in servicio.pedidos if path == 'pagina1/posts' and 'insights' in p['fields']), 1)
        fila = PublicacionImportada.objects.get(sesion=self.fb, publicacion_id='p1')
        self.assertEqual((fila.me_gusta, fila.comentarios, fila.compartidos, fila.vistas, fila.faltan),
                         (7, 2, 0, None, ['vistas', 'alcance']))
        self.assertEqual(PublicacionImportada.objects.filter(sesion=self.fb).count(), 3)
        self.assertEqual(SerieCuentaDia.objects.get(sesion=self.fb, metrica='vistas', fecha=date(2026, 12, 4)).valor, 900)
        self.assertEqual(SerieCuentaDia.objects.get(sesion=self.fb, metrica='seguidores_nuevos').valor, 3)

    def test_tiktok_pagina_con_cursor_y_sin_serie(self):
        from whatsapp.models import PublicacionImportada, SerieCuentaDia
        unix = lambda dias: int((AHORA - timedelta(days=dias)).timestamp())
        paginas = {None: {'videos': [{'id': f'v{n}', 'titulo': f'Video {n}', 'portada': 'https://p.invalid/c.jpg', 'enlace': 'https://t.invalid',
                                      'fecha': unix(n), 'vistas': 10, 'me_gusta': None, 'comentarios': 1, 'compartidos': 0}
                                     for n in range(20)], 'cursor': 111, 'hay_mas': True},
                   '111': {'videos': [{'id': 'v99', 'titulo': 'Último', 'fecha': unix(400), 'vistas': 3}], 'cursor': 0,
                           'hay_mas': False}}
        cliente = SimpleNamespace(videos=lambda cursor=None, crudos=False: paginas[cursor])
        trabajo = self.importacion(self.tt)
        with self.con_contexto(self.tt, 'tiktok', cliente):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        trabajo.refresh_from_db()
        self.assertEqual(PublicacionImportada.objects.filter(sesion=self.tt).count(), 21)
        self.assertEqual(PublicacionImportada.objects.get(publicacion_id='v1').faltan, ['me_gusta'])
        self.assertIn('TikTok no entrega', trabajo.datos['series'])
        self.assertFalse(SerieCuentaDia.objects.filter(sesion=self.tt).exists())

    def test_youtube_pagina_subidas_y_respeta_la_mitad_de_la_cuota(self):
        from whatsapp.models import PublicacionImportada
        pedidos = []

        def get(recurso, operacion, parametros):
            pedidos.append((recurso, dict(parametros)))
            if recurso == 'channels':
                return {'items': [{'contentDetails': {'relatedPlaylists': {'uploads': 'UU1'}}, 'statistics': {'videoCount': '3'}}]}
            if recurso == 'playlistItems':
                if parametros.get('pageToken'):
                    return {'items': [{'contentDetails': {'videoId': 'ccccccccccc'}}]}
                return {'items': [{'contentDetails': {'videoId': v}} for v in ('aaaaaaaaaaa', 'bbbbbbbbbbb')], 'nextPageToken': 'T2'}
            return {'items': [{'id': v, 'snippet': {'title': f'Título {v[0]}', 'description': 'Descripción larga',
                                                    'publishedAt': '2026-10-01T10:30:00Z'},
                               'statistics': {'viewCount': '50', 'likeCount': '5', 'commentCount': '1'}}
                              for v in parametros['id'].split(',')]}
        servicio = SimpleNamespace(_get=get)
        trabajo = self.importacion(self.yt)
        uso = {'porcentaje': 10}
        with self.con_contexto(self.yt, 'youtube', servicio), mock.patch('youtube.cuota.uso', side_effect=lambda: uso):
            uso['porcentaje'] = 50
            self.assertEqual(historial.procesar(trabajo), 'pausa_cupo')
            self.assertEqual(pedidos, [])
            trabajo.refresh_from_db()
            self.assertIn('se reanuda', historial.avance(trabajo)['nota'].lower())
            self.assertGreater(trabajo.proxima_en, AHORA)
            uso['porcentaje'] = 0
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        fila = PublicacionImportada.objects.get(publicacion_id='aaaaaaaaaaa')
        self.assertEqual((fila.vistas, fila.me_gusta, fila.texto), (50, 5, 'Título a\n\nDescripción larga'))
        self.assertEqual(PublicacionImportada.objects.filter(sesion=self.yt).count(), 3)
        trabajo.refresh_from_db()
        self.assertEqual(trabajo.total_estimado, 3)

    def test_linkedin_sigue_el_enlace_next_y_trae_estadisticas_por_dia(self):
        from whatsapp.models import PublicacionImportada, SerieCuentaDia
        llamadas = []
        inicio_dia = int(datetime(2026, 12, 1).timestamp() * 1000)
        ms = lambda dias: int((AHORA - timedelta(days=dias)).timestamp() * 1000)

        def llamar(metodo, ruta, operacion, esperado=(200,), cabeceras=None, **opciones):
            llamadas.append(ruta)
            if ruta.startswith('posts?'):
                if 'start=0' in ruta:
                    cuerpo = {'elements': [{'id': 'urn:li:share:1', 'commentary': 'Hola', 'publishedAt': ms(10)}],
                              'paging': {'links': [{'rel': 'next', 'href': '/rest/posts?start=1'}]}}
                else:
                    cuerpo = {'elements': [{'id': 'urn:li:share:2', 'commentary': 'Adiós', 'publishedAt': ms(20)}],
                              'paging': {'links': []}}
            elif ruta.startswith('organizationalEntityShareStatistics'):
                cuerpo = {'elements': [{'timeRange': {'start': inicio_dia, 'end': inicio_dia + 86400000},
                                        'totalShareStatistics': {'impressionCount': 300, 'uniqueImpressionsCount': 200,
                                                                 'clickCount': 9, 'likeCount': 4}}]}
            else:
                cuerpo = {'elements': [{'timeRange': {'start': inicio_dia}, 'followerGains': {'organicFollowerGain': 2,
                                                                                              'paidFollowerGain': 1}}]}
            return SimpleNamespace(status_code=200, json=lambda: cuerpo)
        servicio = SimpleNamespace(_llamar=llamar, _metricas=lambda urns: {u: {'reacciones': 8, 'comentarios': 1} for u in urns})
        trabajo = self.importacion(self.li, rango='1a')
        with self.con_contexto(self.li, 'linkedin', servicio):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        self.assertEqual(sorted(PublicacionImportada.objects.filter(sesion=self.li).values_list('publicacion_id', flat=True)),
                         ['urn:li:share:1', 'urn:li:share:2'])
        self.assertIn('sortBy=CREATED', llamadas[0])
        self.assertEqual(SerieCuentaDia.objects.get(sesion=self.li, metrica='impresiones').valor, 300)
        self.assertEqual(SerieCuentaDia.objects.get(sesion=self.li, metrica='seguidores_nuevos').valor, 3)


class TrabajoEnSegundoPlano(Base):
    def servicio_tres_paginas(self, corte=None):
        estado = {'cortar': corte}

        def pagina(cursor, siguiente, desde):
            def responder(params):
                if estado['cortar'] == cursor:
                    estado['cortar'] = None
                    raise ConnectionError('sin red')
                return pagina_ig(medios(desde, 2), siguiente)
            return responder
        return Graph({('ig1/media', ''): pagina('', 'c1', 0), ('ig1/media', 'c1'): pagina('c1', 'c2', 2),
                      ('ig1/media', 'c2'): pagina('c2', '', 4), ('ig1/insights', ''): ok({'data': []})})

    def test_reanuda_desde_el_cursor_tras_un_corte(self):
        from whatsapp.models import PublicacionImportada
        servicio = self.servicio_tres_paginas(corte='c1')
        trabajo = self.importacion(self.ig)
        with self.con_contexto(self.ig, 'instagram', servicio):
            self.assertEqual(historial.procesar(trabajo), 'corriendo')
            trabajo.refresh_from_db()
            self.assertEqual((trabajo.cursor, trabajo.procesadas, trabajo.reintentos), ('c1', 2, 1))
            self.assertEqual(trabajo.proxima_en, AHORA + historial.ESPERA_REINTENTO)
            self.assertEqual(historial.pendientes(), [])
            with mock.patch.object(historial, 'ahora', return_value=AHORA + timedelta(minutes=6)):
                self.assertEqual([t.pk for t in historial.pendientes(AHORA + timedelta(minutes=6))], [trabajo.pk])
                self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        self.assertEqual(PublicacionImportada.objects.filter(sesion=self.ig).count(), 6)
        self.assertEqual([p for p, params in servicio.pedidos if p == 'ig1/media' and not params.get('after')], ['ig1/media'])

    def test_limite_de_meta_pausa_con_hora_y_se_reanuda(self):
        llamadas = {'n': 0}

        def primera(params):
            llamadas['n'] += 1
            return falla(4, 'Application request limit reached') if llamadas['n'] == 1 else pagina_ig(medios(0, 2))
        servicio = Graph({('ig1/media', ''): primera, ('ig1/insights', ''): ok({'data': []})})
        trabajo = self.importacion(self.ig)
        with self.con_contexto(self.ig, 'instagram', servicio):
            self.assertEqual(historial.procesar(trabajo), 'pausa_cupo')
            trabajo.refresh_from_db()
            self.assertEqual(trabajo.proxima_en, AHORA + historial.PAUSA_LIMITE)
            avance = historial.avance(trabajo)
            self.assertIn('Se reanuda a las 13:00', avance['nota'])
            self.assertEqual(historial.pendientes(), [])
            despues = AHORA + timedelta(hours=1, minutes=1)
            with mock.patch.object(historial, 'ahora', return_value=despues):
                self.assertEqual([t.pk for t in historial.pendientes(despues)], [trabajo.pk])
                self.assertEqual(self.hasta_terminar(trabajo), 'terminado')

    def test_token_vencido_se_detiene_con_mensaje_claro(self):
        servicio = Graph({('ig1/media', ''): falla(190)})
        trabajo = self.importacion(self.ig)
        with self.con_contexto(self.ig, 'instagram', servicio):
            self.assertEqual(historial.procesar(trabajo), 'error')
        trabajo.refresh_from_db()
        self.assertIn('190', trabajo.motivo)
        self.assertNotIn('token-de-prueba', trabajo.motivo)

    def test_permiso_faltante_en_oauth_se_detiene(self):
        from whatsapp.cuentas_oauth import ErrorRed

        def videos(cursor=None, crudos=False):
            raise ErrorRed('Falta un permiso', motivo='scope_not_authorized', reconectar=True)
        trabajo = self.importacion(self.tt)
        with self.con_contexto(self.tt, 'tiktok', SimpleNamespace(videos=videos)):
            self.assertEqual(historial.procesar(trabajo), 'error')
        trabajo.refresh_from_db()
        self.assertIn('video.list', trabajo.motivo)

    def test_idempotente_dos_importaciones_no_duplican(self):
        from whatsapp.models import PublicacionImportada
        for _ in range(2):
            trabajo = self.importacion(self.ig)
            with self.con_contexto(self.ig, 'instagram', self.servicio_tres_paginas()):
                self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        self.assertEqual(PublicacionImportada.objects.filter(sesion=self.ig).count(), 6)
        trabajo.refresh_from_db()
        self.assertEqual((trabajo.nuevas, trabajo.actualizadas), (0, 6))

    def test_una_sola_activa_por_cuenta(self):
        primera = self.importacion(self.ig)
        otra, creada = historial.encolar(self.ig, '90d')
        self.assertFalse(creada)
        self.assertEqual(otra.pk, primera.pk)

    def test_candado_por_cuenta(self):
        trabajo = self.importacion(self.ig)
        candado = historial.CandadoCuenta(self.ig.pk)
        self.assertTrue(candado.tomar())
        self.assertEqual(historial.procesar(trabajo), 'ocupado')
        self.assertEqual(historial.procesar_pendientes()['ocupadas'], 1)
        candado.soltar()
        self.assertEqual(self.redis.datos, {k: v for k, v in self.redis.datos.items() if 'candado' not in k})
        with self.con_contexto(self.ig, 'instagram', self.servicio_tres_paginas()):
            self.assertEqual(historial.procesar(trabajo), 'corriendo')

    def test_tanda_pequena_por_corrida(self):
        trabajo = self.importacion(self.ig)
        servicio = self.servicio_tres_paginas()
        with self.con_contexto(self.ig, 'instagram', servicio):
            historial.procesar(trabajo)
        paginas = [p for p, _ in servicio.pedidos if p == 'ig1/media']
        self.assertEqual(len(paginas), historial.PAGINAS_POR_TANDA['instagram'])


class Conectar(Base):
    def _request(self, usuario):
        request = RequestFactory().get('/')
        request.user = usuario
        request.session = SesionFalsa()
        return request

    def test_conectar_por_oauth_encola_el_ultimo_ano(self):
        from whatsapp import cuentas_oauth as co
        from whatsapp.models import ImportacionHistorial
        with self.captureOnCommitCallbacks(execute=True):
            sesion = co.guardar_cuenta(self._request(self.dueno), 'linkedin',
                                       {'id': 'urn:li:organization:9', 'nombre': 'Página', 'usuario': '', 'datos': {}},
                                       {'access_token': 'acceso', 'refresh_token': 'renovar', 'expires_in': 3600})
        trabajo = ImportacionHistorial.objects.get(sesion=sesion)
        self.assertEqual((trabajo.rango, trabajo.estado, trabajo.automatica, trabajo.red), ('1a', 'en_cola', True, 'linkedin'))
        with self.captureOnCommitCallbacks(execute=True):
            co.guardar_cuenta(self._request(self.dueno), 'linkedin',
                              {'id': 'urn:li:organization:9', 'nombre': 'Página', 'usuario': '', 'datos': {}},
                              {'access_token': 'acceso2', 'refresh_token': 'renovar2', 'expires_in': 3600})
        self.assertEqual(ImportacionHistorial.objects.filter(sesion=sesion).count(), 1)

    def test_conectar_con_facebook_encola_instagram_y_pagina(self):
        from facebook import login_meta
        from whatsapp.models import ImportacionHistorial
        with self.captureOnCommitCallbacks(execute=True):
            sesion, _ = login_meta.guardar_cuenta(self._request(self.dueno), 'instagram', '1784', '@marca', 'marca',
                                                  {'ig_user_id': '1784', 'page_id': '55', 'username': 'marca'}, 'tok')
        self.assertTrue(ImportacionHistorial.objects.filter(sesion=sesion, automatica=True, red='instagram').exists())

    def test_reconectar_no_repite_si_termino_hace_poco(self):
        from whatsapp.models import ImportacionHistorial
        trabajo = self.importacion(self.ig)
        ImportacionHistorial.objects.filter(pk=trabajo.pk).update(estado='terminado', terminada_en=AHORA - timedelta(days=1))
        _, creada = historial.encolar(self.ig, automatica=True)
        self.assertFalse(creada)
        _, creada = historial.encolar(self.ig, '1a')
        self.assertTrue(creada)

    def test_tiktok_solo_de_mensajes_no_se_importa(self):
        solo_mensajes = self.crear('tt2', 'tiktok')
        self.assertFalse(historial.importable(solo_mensajes))
        self.assertEqual(historial.encolar(solo_mensajes), (None, False))
        self.assertTrue(historial.importable(self.tt))


class Pantalla(Base):
    def setUp(self):
        super().setUp()
        from whatsapp.models import PerfilSesionWhatsApp
        PerfilSesionWhatsApp.objects.create(sesion=self.ig, usuario=self.invitado, rol='asesor')

    def pedir(self, usuario, metodo, sesion, ruta='', **datos):
        self.client.force_login(usuario)
        url = f'/whatsapp/historial-publicaciones/{sesion.pk}/{ruta}'
        return self.client.post(url, datos) if metodo == 'post' else self.client.get(url)

    def test_estado_y_avance_del_dueno(self):
        trabajo = self.importacion(self.ig, rango='todo')
        trabajo.total_estimado, trabajo.procesadas, trabajo.estado = 1840, 312, 'corriendo'
        trabajo.save()
        respuesta = self.pedir(self.dueno, 'get', self.ig)
        datos = respuesta.json()
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(datos['puede_lanzar'])
        self.assertEqual(datos['importacion']['texto'], '312 de 1.840 publicaciones · Instagram @ig')
        self.assertEqual(datos['importacion']['porcentaje'], 17)
        self.assertEqual([a['valor'] for a in datos['fechas']['atajos']], ['30d', '90d', '1a'])
        self.assertTrue(any('No se publica' in paso for paso in datos['fechas']['que_pasara']))
        self.assertNotIn('token', json.dumps(datos).lower())

    def test_avance_en_vivo_sale_del_estado_compartido(self):
        trabajo = self.importacion(self.ig)
        vivo = {**historial.avance(trabajo), 'texto': 'en vivo'}
        estado_compartido.set(historial.clave_avance(trabajo.pk), vivo, ttl=60)
        self.assertEqual(self.pedir(self.dueno, 'get', self.ig).json()['importacion']['texto'], 'en vivo')

    def test_dueno_lanza_con_fechas_y_no_duplica(self):
        from whatsapp.models import ImportacionHistorial
        respuesta = self.pedir(self.dueno, 'post', self.ig, 'traer/', desde='2026-09-07', hasta='2026-12-06')
        self.assertEqual(respuesta.status_code, 200)
        trabajo = ImportacionHistorial.objects.get(sesion=self.ig)
        self.assertEqual((trabajo.rango, trabajo.pedido_por_id, trabajo.automatica), ('fechas', self.dueno.pk, False))
        self.assertEqual(self.pedir(self.dueno, 'post', self.ig, 'traer/', desde='2026-01-01', hasta='2026-12-06').status_code, 409)
        self.assertEqual(self.pedir(self.dueno, 'post', self.ig, 'traer/', rango='todo').status_code, 400)

    def test_invitado_ve_el_avance_pero_no_lanza(self):
        from whatsapp.models import ImportacionHistorial
        respuesta = self.pedir(self.invitado, 'get', self.ig)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.json()['puede_lanzar'])
        self.assertEqual(self.pedir(self.invitado, 'post', self.ig, 'traer/', rango='1a').status_code, 403)
        self.assertFalse(ImportacionHistorial.objects.filter(sesion=self.ig).exists())

    def test_resumen_para_publicaciones_solo_del_equipo(self):
        from whatsapp.models import ImportacionHistorial
        activa = self.importacion(self.ig)
        vieja = self.importacion(self.fb)
        ImportacionHistorial.objects.filter(pk=vieja.pk).update(estado='terminado', terminada_en=AHORA - timedelta(days=3))
        self.importacion(self.ajena)
        self.client.force_login(self.dueno)
        datos = self.client.get('/whatsapp/historial-publicaciones/').json()
        self.assertEqual([i['id'] for i in datos['importaciones']], [activa.pk])
        self.client.force_login(self.invitado)
        self.assertEqual([i['id'] for i in self.client.get('/whatsapp/historial-publicaciones/').json()['importaciones']],
                         [activa.pk])
        self.client.force_login(self.otro)
        self.assertNotIn(activa.pk, [i['id'] for i in self.client.get('/whatsapp/historial-publicaciones/').json()['importaciones']])

    def test_aislamiento_entre_clientes(self):
        from whatsapp.models import ImportacionHistorial
        self.assertEqual(self.pedir(self.otro, 'get', self.ig).status_code, 404)
        self.assertEqual(self.pedir(self.dueno, 'get', self.ajena).status_code, 404)
        self.assertEqual(self.pedir(self.dueno, 'post', self.ajena, 'traer/', rango='1a').status_code, 404)
        self.assertFalse(ImportacionHistorial.objects.filter(sesion=self.ajena).exists())

    def test_consulta_paginada_acotada_a_las_cuentas_visibles(self):
        historial.guardar_filas(self.ig, 'instagram', [historial._fila(f'm{n}', publicada_en=AHORA - timedelta(days=n),
                                                                       vistas=n) for n in range(30)])
        historial.guardar_filas(self.ajena, 'instagram', [historial._fila('x1', publicada_en=AHORA)])
        pagina = historial.consultar_importadas([self.ig], red='instagram', pagina=2, por_pagina=10)
        self.assertEqual((pagina['total'], pagina['pagina'], pagina['paginas'], pagina['hay_mas']), (30, 2, 3, True))
        self.assertEqual(pagina['filas'][0].publicacion_id, 'm10')
        rango = historial.consultar_importadas([self.ig], desde=(AHORA - timedelta(days=5)).date(), hasta=AHORA.date(),
                                               orden='vistas')
        self.assertEqual([f.publicacion_id for f in rango['filas']][:2], ['m5', 'm4'])
        self.assertEqual(historial.consultar_importadas([self.ig], cuenta=self.ajena)['total'], 0)


class Colector(Base):
    def test_retencion_no_borra_lo_importado(self):
        from whatsapp import colector_metricas as colector
        from whatsapp.models import MetricaPublicacionDia, PublicacionImportada, SerieCuentaDia
        vieja = date(2020, 1, 1)
        historial.guardar_filas(self.ig, 'instagram', [historial._fila('m1', publicada_en=datetime(2020, 1, 1))])
        SerieCuentaDia.objects.create(sesion=self.ig, red='instagram', metrica='alcance', fecha=vieja, valor=4)
        MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='m1', fecha=vieja)
        colector.retencion(hoy=date(2026, 12, 6))
        self.assertFalse(MetricaPublicacionDia.objects.exists())
        self.assertEqual((PublicacionImportada.objects.count(), SerieCuentaDia.objects.count()), (1, 1))

    def test_colector_nocturno_guarda_en_el_historial_sin_pisar_el_texto_completo(self):
        from whatsapp import colector_metricas as colector
        from whatsapp.models import PublicacionImportada
        historial.guardar_filas(self.ig, 'instagram', [historial._fila('m1', texto='Texto completo ' * 30, vistas=5)])
        filas = [colector._fila('m1', texto='Corto', vistas=9, miniatura='https://cdn.invalid/' + 'a' * 600),
                 colector._fila('m2', texto='Nueva', me_gusta=1)]
        colector.guardar_organico(self.ig, 'instagram', colector._resultado(filas), date(2026, 12, 6))
        m1 = PublicacionImportada.objects.get(publicacion_id='m1')
        self.assertEqual(m1.vistas, 9)
        self.assertTrue(m1.texto.startswith('Texto completo'))
        self.assertGreater(len(m1.miniatura), 600)
        self.assertEqual(PublicacionImportada.objects.get(publicacion_id='m2').texto, 'Nueva')

    def test_refresco_semanal_de_lo_viejo_por_tandas(self):
        from whatsapp.models import PublicacionImportada
        historial.guardar_filas(self.ig, 'instagram', [historial._fila(f'v{n}', publicada_en=AHORA - timedelta(days=200),
                                                                       me_gusta=1) for n in range(5)])
        historial.guardar_filas(self.ig, 'instagram', [historial._fila('r1', publicada_en=AHORA - timedelta(days=3))])
        PublicacionImportada.objects.update(cifras_leidas_en=AHORA - timedelta(days=8))
        servicio = Graph({}, insights=lambda p: ok({i: {'like_count': 40, 'comments_count': 2, 'thumbnail_url': 'https://cdn.invalid/n.jpg'}
                                                    for i in p['ids'].split(',')}) if 'like_count' in p['fields'] else ok({}))
        with self.con_contexto(self.ig, 'instagram', servicio):
            resumen = historial.refrescar_importadas(tope_por_cuenta=3, cuentas=[self.ig.pk])
        self.assertEqual(resumen, [{'cuenta': self.ig.pk, 'red': 'instagram', 'leidas': 3, 'estado': 'completo'}])
        self.assertEqual(PublicacionImportada.objects.filter(me_gusta=40).count(), 3)
        self.assertEqual(PublicacionImportada.objects.get(publicacion_id='r1').cifras_leidas_en, AHORA - timedelta(days=8))
        with self.con_contexto(self.ig, 'instagram', servicio):
            historial.refrescar_importadas(tope_por_cuenta=3, cuentas=[self.ig.pk])
        self.assertEqual(PublicacionImportada.objects.filter(me_gusta=40).count(), 5)
        self.assertEqual(historial.refrescar_importadas(vista_previa=True, cuentas=[self.ig.pk]), [])


class PublicacionesLeeElHistorial(Base):
    """Paso 2: Publicaciones mezcla lo de hoy (en vivo) con el historial guardado, sin duplicar, por fecha."""

    def listar(self, en_vivo, **filtros):
        from whatsapp import publicaciones_unificadas as pub
        respuestas = {self.ig.pk: {'publicaciones': en_vivo}, self.fb.pk: {'publicaciones': []}}
        with mock.patch.object(pub, 'publicaciones_en_vivo', return_value=respuestas):
            return pub.listado(self.dueno, ('/publicaciones/',), [self.ig, self.fb], **filtros)

    def guardar(self):
        historial.guardar_filas(self.ig, 'instagram', [
            historial._fila('m1', tipo='feed:image', publicada_en=AHORA - timedelta(days=2), texto='Copia vieja de m1',
                            me_gusta=1),
            historial._fila('m2', tipo='feed:carousel_album', publicada_en=AHORA - timedelta(days=200), texto='Navidad 2025',
                            miniatura='https://cdn.invalid/2.jpg', me_gusta=50),
            historial._fila('m3', tipo='reels:video', publicada_en=AHORA - timedelta(days=400), texto='Reel viejo')])
        historial.guardar_filas(self.fb, 'facebook', [
            historial._fila('p9', tipo='publicacion', publicada_en=AHORA - timedelta(days=30), texto='Solo texto')])
        historial.guardar_filas(self.ajena, 'instagram', [historial._fila('x1', publicada_en=AHORA, texto='Ajena')])

    def test_mezcla_sin_duplicar_y_por_fecha_de_publicacion(self):
        self.guardar()
        en_vivo = [{'id': 'm1', 'media_type': 'IMAGE', 'media_product_type': 'FEED', 'caption': 'En vivo m1',
                    'timestamp': marca(2), 'like_count': 9}]
        with mock.patch('django.utils.timezone.now', return_value=AHORA):
            resultado = self.listar(en_vivo)
        ids = [p['id'] for p in resultado['publicaciones']]
        self.assertEqual(ids, ['m1', 'p9', 'm2'])
        self.assertTrue(resultado['con_historial'])
        primera = resultado['publicaciones'][0]
        self.assertEqual((primera['texto'], primera['reacciones'], primera['guardada']), ('En vivo m1', 9, False))
        vieja = resultado['publicaciones'][2]
        self.assertEqual((vieja['guardada'], vieja['tipo'], vieja['fecha'], vieja['imagen']),
                         (True, 'carrusel', AHORA - timedelta(days=200), 'https://cdn.invalid/2.jpg'))
        self.assertTrue(vieja['fecha_dia'])
        self.assertEqual(resultado['totales']['reels'], 1)
        self.assertNotIn('x1', ids)

    def test_filtro_de_fechas_tambien_en_lo_guardado(self):
        self.guardar()
        with mock.patch('django.utils.timezone.now', return_value=AHORA):
            rango = self.listar([], desde=(AHORA - timedelta(days=250)).date(), hasta=(AHORA - timedelta(days=100)).date())
            semana = self.listar([], dias=7)
        self.assertEqual([p['id'] for p in rango['publicaciones']], ['m2'])
        self.assertEqual([p['id'] for p in semana['publicaciones']], ['m1'])

    def test_sin_historial_cae_a_lo_de_hoy(self):
        en_vivo = [{'id': 'v1', 'media_type': 'IMAGE', 'media_product_type': 'FEED', 'timestamp': marca(1)}]
        resultado = self.listar(en_vivo)
        self.assertEqual([p['id'] for p in resultado['publicaciones']], ['v1'])
        self.assertFalse(resultado['con_historial'])

    def test_hora_en_la_zona_de_la_cuenta(self):
        from whatsapp import publicaciones_unificadas as pub
        local = datetime(2026, 12, 5, 23, 30)
        fila = {'fecha': local, 'zona': 'Europe/Madrid'}
        pub.anotar_fechas([fila], hoy=date(2026, 12, 6))
        esperado = pub._en_zona(local, 'Europe/Madrid')
        self.assertEqual(fila['fecha_hora'], f'{esperado:%H:%M}')
        self.assertNotEqual(esperado, local)
        sin_zona = {'fecha': local, 'zona': 'No/Existe'}
        pub.anotar_fechas([sin_zona], hoy=date(2026, 12, 6))
        self.assertEqual(sin_zona['fecha_hora'], '23:30')

    def test_periodo_este_anio_en_la_pantalla(self):
        from whatsapp import publicaciones_unificadas as pub
        self.assertEqual(pub.PERIODOS[pub.ANIO], 'Este año')
        self.assertEqual(pub.inicio_del_anio(date(2026, 12, 6)), date(2026, 1, 1))


class CalendarioConHistorial(Base):
    def test_el_calendario_suma_lo_importado_sin_repetir_lo_del_colector(self):
        from whatsapp import calendario_publicaciones as datos
        from whatsapp.models import MetricaPublicacionDia
        hace_un_anio = AHORA - timedelta(days=300)
        historial.guardar_filas(self.ig, 'instagram', [
            historial._fila('viejo', tipo='reels:video', publicada_en=hace_un_anio, texto='Reel de enero', me_gusta=70),
            historial._fila('m1', tipo='feed:image', publicada_en=AHORA - timedelta(days=3), texto='Del historial')])
        historial.guardar_filas(self.ajena, 'instagram', [historial._fila('ajeno', publicada_en=hace_un_anio)])
        MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='m1', fecha=AHORA.date(),
                                             tipo='feed', publicada_en=AHORA - timedelta(days=3), texto_corto='Del colector',
                                             me_gusta=12)
        items = datos.publicaciones_de_rango(self.dueno, AHORA - timedelta(days=365), AHORA, cuentas_usuario=[self.ig])
        self.assertEqual([(i.id_externo, i.tipo, i.texto) for i in items],
                         [('viejo', 'reel', 'Reel de enero'), ('m1', 'publicacion', 'Del colector')])
        self.assertEqual(items[0].momento, hace_un_anio)
        self.assertEqual(datos._tipo_importado('instagram', 'feed:carousel_album'), 'carrusel')
        self.assertEqual(datos._tipo_importado('youtube', 'short'), 'video')


class Migracion(TestCase):
    def test_la_migracion_cubre_los_modelos(self):
        from django.apps import apps
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ProjectState
        loader = MigrationLoader(None, ignore_no_migrations=True)
        cambios = MigrationAutodetector(loader.project_state(), ProjectState.from_apps(apps)).changes(graph=loader.graph)
        pendientes = [op for migracion in cambios.get('whatsapp', []) for op in migracion.operations
                      if getattr(op, 'model_name', getattr(op, 'name', '')).lower() in
                      ('publicacionimportada', 'seriecuentadia', 'importacionhistorial')]
        self.assertEqual(pendientes, [])
        operaciones = loader.get_migration('whatsapp', '0089_historial_publicaciones').operations
        self.assertTrue(all(type(op).__name__ == 'CreateModel' for op in operaciones))
