"""Historial de publicaciones entre dos fechas (lote `historial_fechas`): validación de la vista, "Esto es lo que
pasará" por red, cada red cortando por `desde` y `hasta`, series dentro del rango, avance con el rango y compatibilidad
con las importaciones sin `hasta`. Respuestas simuladas y estado compartido en memoria (nunca el Redis real):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_historial_fechas
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from whatsapp import historial_publicaciones as historial
from whatsapp.view_historial_publicaciones import AVISO_HASTA_INSTAGRAM
from whatsapp.test_historial_publicaciones import AHORA, Base, Graph, falla, marca, medios, ok, pagina_ig

ZONA = ZoneInfo('America/Guayaquil')


def unix_local(anio, mes, dia):
    return int(datetime(anio, mes, dia, tzinfo=ZONA).timestamp())


def fechas(sesion, desde, hasta):
    trabajo, creada = historial.encolar(sesion, historial.RANGO_FECHAS, desde=desde, hasta=hasta)
    assert creada
    return trabajo


def guardadas(sesion):
    from whatsapp.models import PublicacionImportada
    return sorted(PublicacionImportada.objects.filter(sesion=sesion).values_list('publicacion_id', flat=True))


class VistaConFechas(Base):
    def pedir(self, metodo, sesion, ruta='', **datos):
        self.client.force_login(self.dueno)
        url = f'/whatsapp/historial-publicaciones/{sesion.pk}/{ruta}'
        return self.client.post(url, datos) if metodo == 'post' else self.client.get(url, datos)

    def test_estado_trae_atajos_hoy_y_lo_que_pasara_sin_la_opcion_todo(self):
        datos = self.pedir('get', self.ig).json()['fechas']
        self.assertEqual((datos['hoy'], datos['minimo'], datos['maximo_anios']), ('2026-12-06', '2004-01-01', 2))
        self.assertEqual([(a['valor'], a['texto'], a['desde'], a['hasta']) for a in datos['atajos']],
                         [('30d', 'Últimos 30 días', '2026-11-06', '2026-12-06'),
                          ('90d', 'Últimos 90 días', '2026-09-07', '2026-12-06'),
                          ('1a', 'Último año', '2025-12-06', '2026-12-06')])
        self.assertEqual((datos['desde'], datos['hasta'], datos['error']), ('2026-09-07', '2026-12-06', ''))
        self.assertIn('publicadas del 07/09/2026 al 06/12/2026', datos['que_pasara'][0])
        self.assertNotIn('rangos', self.pedir('get', self.ig).json())

    def test_lo_que_pasara_cambia_con_las_fechas_y_avisa_si_no_sirven(self):
        datos = self.pedir('get', self.ig, desde='2026-01-01', hasta='2026-03-31').json()['fechas']
        self.assertIn('del 01/01/2026 al 31/03/2026', datos['que_pasara'][0])
        self.assertTrue(any('últimos 90 días: para estas fechas no habrá cifras diarias' in p for p in datos['que_pasara']))
        malo = self.pedir('get', self.ig, desde='2026-12-01', hasta='2026-11-01').json()['fechas']
        self.assertEqual((malo['error'], malo['que_pasara']),
                         ('La fecha desde no puede ser posterior a la fecha hasta.', []))

    def test_traer_valida_en_el_servidor_y_no_encola_nada(self):
        from whatsapp.models import ImportacionHistorial
        casos = [
            ({}, 'Elige la fecha desde y la fecha hasta.'),
            ({'desde': '2026-11-01'}, 'Elige la fecha desde y la fecha hasta.'),
            ({'rango': 'todo'}, 'Elige la fecha desde y la fecha hasta.'),
            ({'desde': '01/11/2026', 'hasta': '2026-12-01'}, 'Las fechas no son válidas: elígelas en el calendario.'),
            ({'desde': '2026-12-02', 'hasta': '2026-12-01'}, 'La fecha desde no puede ser posterior a la fecha hasta.'),
            ({'desde': '2026-12-01', 'hasta': '2026-12-07'}, 'La fecha hasta no puede ser posterior a hoy.'),
            ({'desde': '2024-12-05', 'hasta': '2026-12-06'}, 'Se pueden traer como mucho 2 años por vez: acorta las fechas.'),
            ({'desde': '2003-12-31', 'hasta': '2004-06-01'}, 'Elige una fecha desde a partir del 01/01/2004.'),
        ]
        for datos, motivo in casos:
            with self.subTest(datos=datos):
                respuesta = self.pedir('post', self.ig, 'traer/', **datos)
                self.assertEqual(respuesta.status_code, 400)
                self.assertEqual(respuesta.json(), {'error': True, 'message': motivo})
        self.assertFalse(ImportacionHistorial.objects.exists())

    def test_traer_guarda_el_dia_completo_y_admite_justo_dos_anios(self):
        from whatsapp.models import ImportacionHistorial
        respuesta = self.pedir('post', self.ig, 'traer/', desde='2024-12-06', hasta='2026-12-06')
        self.assertEqual(respuesta.status_code, 200)
        trabajo = ImportacionHistorial.objects.get(sesion=self.ig)
        self.assertEqual((trabajo.rango, trabajo.desde, trabajo.hasta),
                         ('fechas', datetime(2024, 12, 6), datetime(2026, 12, 6, 23, 59, 59, 999999)))
        self.assertTrue(respuesta.json()['importacion']['texto'].endswith('· del 06/12/2024 al 06/12/2026'))

    def test_dos_anios_de_calendario_con_29_de_febrero(self):
        hoy = date(2026, 12, 6)
        self.assertEqual(historial.validar_fechas('2024-02-29', '2026-02-28', hoy)[2], '')
        self.assertEqual(historial.validar_fechas('2024-02-29', '2026-03-01', hoy)[2],
                         'Se pueden traer como mucho 2 años por vez: acorta las fechas.')
        self.assertEqual(historial.validar_fechas('2023-03-01', '2025-03-01', hoy)[2], '')
        self.assertEqual(historial.validar_fechas('2023-03-01', '2025-03-02', hoy)[2],
                         'Se pueden traer como mucho 2 años por vez: acorta las fechas.')

    def test_invitado_no_lanza_aunque_las_fechas_sirvan(self):
        from whatsapp.models import ImportacionHistorial, PerfilSesionWhatsApp
        PerfilSesionWhatsApp.objects.create(sesion=self.ig, usuario=self.invitado, rol='asesor')
        self.client.force_login(self.invitado)
        respuesta = self.client.post(f'/whatsapp/historial-publicaciones/{self.ig.pk}/traer/',
                                     {'desde': '2026-11-01', 'hasta': '2026-12-01'})
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(ImportacionHistorial.objects.exists())


class QuePasaraPorRed(Base):
    def pasos(self, sesion, desde, hasta):
        from whatsapp.view_historial_publicaciones import que_pasara
        return que_pasara(sesion, desde, hasta, date(2026, 12, 6))

    def test_instagram_recorta_la_serie_a_90_dias(self):
        pasos = self.pasos(self.ig, date(2026, 6, 1), date(2026, 12, 6))
        self.assertIn('10.000 publicaciones más recientes', pasos[1])
        self.assertNotIn(AVISO_HASTA_INSTAGRAM, pasos)
        self.assertIn(AVISO_HASTA_INSTAGRAM, self.pasos(self.ig, date(2026, 6, 1), date(2026, 9, 30)))
        self.assertTrue(any(p.startswith('Después se guardan las cifras diarias de la cuenta (alcance) del 08/09/2026 '
                                         'al 05/12/2026. Instagram solo las da de los últimos 90 días.') for p in pasos))

    def test_solo_hoy_dice_que_hoy_no_tiene_cifras_diarias(self):
        self.assertIn(historial.SIN_SERIE_HOY, self.pasos(self.fb, date(2026, 12, 6), date(2026, 12, 6)))

    def test_facebook_trae_la_serie_completa_dentro_de_dos_anios(self):
        pasos = self.pasos(self.fb, date(2026, 1, 1), date(2026, 3, 31))
        self.assertTrue(any('unas 600 publicaciones por año' in p for p in pasos))
        self.assertIn('Después se guardan las cifras diarias de la cuenta (vistas, alcance, interacciones y seguidores '
                      'nuevos) del 01/01/2026 al 31/03/2026.', pasos)

    def test_redes_sin_filtro_de_fecha_avisan_que_tarda_mas(self):
        youtube = self.pasos(self.yt, date(2026, 1, 1), date(2026, 3, 31))
        self.assertTrue(any('YouTube no permite pedir por fechas' in p for p in youtube))
        self.assertTrue(any('mitad de la cuota diaria' in p for p in youtube))
        self.assertTrue(any('cifras diarias del canal necesitan' in p for p in youtube))
        self.assertTrue(any('LinkedIn no permite pedir por fechas' in p for p in self.pasos(self.li, date(2026, 1, 1),
                                                                                             date(2026, 3, 31))))
        self.assertFalse(any('no permite pedir por fechas' in p for p in self.pasos(self.yt, date(2026, 11, 1),
                                                                                     date(2026, 12, 6))))
        tiktok = self.pasos(self.tt, date(2026, 1, 1), date(2026, 3, 31))
        self.assertTrue(any('solo los videos públicos' in p for p in tiktok))
        self.assertFalse(any('no permite pedir por fechas' in p for p in tiktok))
        self.assertTrue(any('TikTok no entrega cifras diarias' in p for p in tiktok))


class RedesCortanPorFechas(Base):
    def test_instagram_pide_since_until_sigue_la_paginacion_por_tiempo_y_filtra(self):
        def media(params):
            if params.get('__paging_token') == 'abc':
                return pagina_ig([m for m in medios(0, 9, 10) if m['id'] in ('m6', 'm8')], 'c9')
            return ok({'data': [m for m in medios(0, 5, 10) if m['id'] in ('m0', 'm2', 'm4')],
                       'paging': {'next': 'https://graph.invalid/v21.0/ig1/media?until=1790000000&__paging_token=abc'
                                          '&access_token=no-se-guarda'}})
        servicio = Graph({('ig1/media', ''): media, ('ig1/media', 'c9'): lambda p: falla(1),
                          ('ig1/insights', ''): ok({'data': []})})
        trabajo = fechas(self.ig, date(2026, 10, 1), date(2026, 11, 20))
        with self.con_contexto(self.ig, 'instagram', servicio):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        self.assertEqual(guardadas(self.ig), ['m2', 'm4', 'm6'])
        pedidos = [p for path, p in servicio.pedidos if path == 'ig1/media']
        self.assertEqual(len(pedidos), 2)
        self.assertEqual((pedidos[0]['since'], pedidos[0]['until']), (unix_local(2026, 10, 1), unix_local(2026, 11, 21)))
        self.assertNotIn('after', pedidos[0])
        self.assertEqual((pedidos[1]['__paging_token'], pedidos[1]['until']), ('abc', '1790000000'))
        self.assertNotIn('access_token', pedidos[1])
        trabajo.refresh_from_db()
        self.assertNotIn('access_token', trabajo.cursor)

    def test_graph_por_tiempo_sin_final_termina_con_pagina_vacia_antes_de_desde(self):
        antes_de_desde = unix_local(2026, 10, 1) - 86400

        def media(params):
            if params.get('__paging_token'):
                return ok({'data': [], 'paging': {'next': f'https://graph.invalid/ig1/media?until={antes_de_desde - 86400}'
                                                          f'&__paging_token=zzz'}})
            return ok({'data': [m for m in medios(0, 5, 10) if m['id'] == 'm4'],
                       'paging': {'next': f'https://graph.invalid/ig1/media?until={antes_de_desde}&__paging_token=abc'}})
        servicio = Graph({('ig1/media', ''): media, ('ig1/insights', ''): ok({'data': []})})
        trabajo = fechas(self.ig, date(2026, 10, 1), date(2026, 11, 20))
        with self.con_contexto(self.ig, 'instagram', servicio):
            self.assertEqual(self.hasta_terminar(trabajo, maximo=5), 'terminado')
        self.assertEqual(len([p for path, p in servicio.pedidos if path == 'ig1/media']), 2)
        self.assertEqual(guardadas(self.ig), ['m4'])

    def test_graph_con_cursor_repetido_termina(self):
        def posts(params):
            return ok({'data': [], 'paging': {'cursors': {'after': 'x'}, 'next': 'n'}})
        servicio = Graph({('pagina1/posts', ''): posts, ('pagina1/posts', 'x'): posts,
                          ('pagina1/insights', ''): ok({'data': []})})
        trabajo = fechas(self.fb, date(2026, 11, 1), date(2026, 11, 30))
        with self.con_contexto(self.fb, 'facebook', servicio):
            self.assertEqual(self.hasta_terminar(trabajo, maximo=5), 'terminado')
        self.assertEqual([p.get('after') for path, p in servicio.pedidos if path == 'pagina1/posts'], [None, 'x'])

    def test_facebook_pide_since_until_y_no_guarda_fuera_del_rango(self):
        post = lambda n: {'id': f'p{n}', 'message': f'Mensaje {n}', 'created_time': marca(n),
                          'reactions': {'summary': {'total_count': 1}}, 'comments': {'summary': {'total_count': 0}}}
        servicio = Graph({('pagina1/posts', ''): ok({'data': [post(3), post(10), post(20)],
                                                     'paging': {'cursors': {'after': 'x'}, 'next': 'n'}}),
                          ('pagina1/posts', 'x'): ok({'data': [post(30), post(50)],
                                                      'paging': {'cursors': {'after': 'y'}, 'next': 'n'}}),
                          ('pagina1/insights', ''): ok({'data': []})})
        trabajo = fechas(self.fb, date(2026, 11, 1), date(2026, 11, 30))
        with self.con_contexto(self.fb, 'facebook', servicio):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        self.assertEqual(guardadas(self.fb), ['p10', 'p20', 'p30'])
        posts = [p for path, p in servicio.pedidos if path == 'pagina1/posts']
        self.assertEqual([p.get('after') for p in posts], [None, 'x'])
        self.assertTrue(all((p['since'], p['until']) == (unix_local(2026, 11, 1), unix_local(2026, 12, 1)) for p in posts))
        series = [p for path, p in servicio.pedidos if path == 'pagina1/insights']
        self.assertEqual([(p['since'], p['until']) for p in series], [('2026-11-01', '2026-12-01')])

    def test_tiktok_empieza_en_hasta_y_corta_al_pasar_desde(self):
        unix = lambda dias: int((AHORA - timedelta(days=dias)).timestamp())
        video = lambda dias: {'id': f'v{dias}', 'titulo': 'Video', 'fecha': unix(dias), 'vistas': 1}
        cursores = []
        paginas = {str(unix_local(2026, 12, 1) * 1000): {'videos': [video(2), video(10), video(20)], 'cursor': 222,
                                                         'hay_mas': True},
                   '222': {'videos': [video(30), video(40)], 'cursor': 333, 'hay_mas': True}}

        def videos(cursor=None, crudos=False):
            cursores.append(cursor)
            return paginas[cursor]
        trabajo = fechas(self.tt, date(2026, 11, 1), date(2026, 11, 30))
        with self.con_contexto(self.tt, 'tiktok', SimpleNamespace(videos=videos)):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        self.assertEqual(cursores, [str(unix_local(2026, 12, 1) * 1000), '222'])
        self.assertEqual(guardadas(self.tt), ['v10', 'v20', 'v30'])

    def test_youtube_salta_las_nuevas_y_corta_al_pasar_desde(self):
        publicado = {'aaaaaaaaaaa': '2026-12-03T10:00:00Z', 'bbbbbbbbbbb': '2026-11-20T10:00:00Z',
                     'ccccccccccc': '2026-11-10T10:00:00Z', 'ddddddddddd': '2026-10-01T10:00:00Z'}
        tokens = []

        def get(recurso, operacion, parametros):
            if recurso == 'channels':
                return {'items': [{'contentDetails': {'relatedPlaylists': {'uploads': 'UU1'}}}]}
            if recurso == 'playlistItems':
                tokens.append(parametros.get('pageToken'))
                ids = ('aaaaaaaaaaa', 'bbbbbbbbbbb') if not parametros.get('pageToken') else ('ccccccccccc', 'ddddddddddd')
                return {'items': [{'contentDetails': {'videoId': v}} for v in ids],
                        'nextPageToken': 'T2' if not parametros.get('pageToken') else 'T3'}
            return {'items': [{'id': v, 'snippet': {'title': v, 'publishedAt': publicado[v]}, 'statistics': {}}
                              for v in parametros['id'].split(',')]}
        trabajo = fechas(self.yt, date(2026, 11, 1), date(2026, 11, 30))
        from unittest import mock
        with self.con_contexto(self.yt, 'youtube', SimpleNamespace(_get=get)), \
                mock.patch('youtube.cuota.uso', return_value={'porcentaje': 0}):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        self.assertEqual(tokens, [None, 'T2'])
        self.assertEqual(guardadas(self.yt), ['bbbbbbbbbbb', 'ccccccccccc'])
        trabajo.refresh_from_db()
        self.assertIsNone(trabajo.total_estimado)

    def test_linkedin_filtra_en_memoria_y_la_serie_no_pasa_de_hasta(self):
        rutas = []
        ms = lambda dias: int((AHORA - timedelta(days=dias)).timestamp() * 1000)

        def llamar(metodo, ruta, operacion, esperado=(200,), cabeceras=None, **opciones):
            rutas.append(ruta)
            if ruta.startswith('posts?') and 'start=0' in ruta:
                cuerpo = {'elements': [{'id': 'urn:li:share:1', 'commentary': 'Nueva', 'publishedAt': ms(2)},
                                       {'id': 'urn:li:share:2', 'commentary': 'Dentro', 'publishedAt': ms(10)}],
                          'paging': {'links': [{'rel': 'next', 'href': '/rest/posts?start=2'}]}}
            elif ruta.startswith('posts?'):
                cuerpo = {'elements': [{'id': 'urn:li:share:3', 'commentary': 'Vieja', 'publishedAt': ms(40)}],
                          'paging': {'links': [{'rel': 'next', 'href': '/rest/posts?start=3'}]}}
            else:
                cuerpo = {'elements': []}
            return SimpleNamespace(status_code=200, json=lambda: cuerpo)
        servicio = SimpleNamespace(_llamar=llamar, _metricas=lambda urns: {})
        trabajo = fechas(self.li, date(2026, 11, 15), date(2026, 12, 1))
        with self.con_contexto(self.li, 'linkedin', servicio):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        self.assertEqual(guardadas(self.li), ['urn:li:share:2'])
        self.assertEqual(sum(1 for r in rutas if r.startswith('posts?')), 2)
        inicio = int(datetime(2026, 11, 15, tzinfo=ZoneInfo('UTC')).timestamp() * 1000)
        fin = int(datetime(2026, 12, 2, tzinfo=ZoneInfo('UTC')).timestamp() * 1000)
        estadisticas = [r for r in rutas if r.startswith('organizationalEntityShareStatistics')]
        self.assertEqual(len(estadisticas), 1)
        self.assertIn(f'timeRange:(start:{inicio},end:{fin})', estadisticas[0])


class SeriesYAvance(Base):
    def test_serie_de_instagram_dentro_del_rango(self):
        servicio = Graph({('ig1/media', ''): pagina_ig([]), ('ig1/insights', ''): ok({'data': []})})
        trabajo = fechas(self.ig, date(2026, 10, 1), date(2026, 11, 20))
        with self.con_contexto(self.ig, 'instagram', servicio):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        series = [p for path, p in servicio.pedidos if path == 'ig1/insights']
        dia = lambda m, d: int(datetime(2026, m, d, tzinfo=ZoneInfo('UTC')).timestamp())
        self.assertEqual([(p['since'], p['until']) for p in series], [(dia(10, 22), dia(11, 21)), (dia(10, 1), dia(10, 22))])

    def test_serie_de_instagram_fuera_de_los_90_dias_no_se_pide_y_se_explica(self):
        servicio = Graph({('ig1/media', ''): pagina_ig([]), ('ig1/insights', ''): ok({'data': []})})
        trabajo = fechas(self.ig, date(2026, 6, 1), date(2026, 7, 31))
        with self.con_contexto(self.ig, 'instagram', servicio):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        self.assertFalse([p for path, p in servicio.pedidos if path == 'ig1/insights'])
        trabajo.refresh_from_db()
        self.assertIn('Instagram solo da las cifras diarias de la cuenta de los últimos 90 días', historial.avance(trabajo)['nota'])

    def test_rango_de_hoy_explica_que_hoy_no_tiene_cifras_diarias(self):
        servicio = Graph({('pagina1/posts', ''): ok({'data': []}), ('pagina1/insights', ''): ok({'data': []})})
        trabajo = fechas(self.fb, date(2026, 12, 6), date(2026, 12, 6))
        with self.con_contexto(self.fb, 'facebook', servicio):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        self.assertFalse([p for path, p in servicio.pedidos if path == 'pagina1/insights'])
        trabajo.refresh_from_db()
        self.assertEqual(trabajo.datos['series'], historial.SIN_SERIE_HOY)

    def test_avance_usa_desde_y_hasta_y_muestra_el_rango(self):
        trabajo = fechas(self.ig, date(2026, 9, 1), date(2026, 11, 30))
        trabajo.estado, trabajo.procesadas, trabajo.mas_vieja_en = 'corriendo', 12, datetime(2026, 10, 16, 12, 0)
        datos = historial.avance(trabajo)
        self.assertEqual(datos['porcentaje'], 50)
        self.assertEqual(datos['texto'], '12 publicaciones · Instagram @ig · del 01/09/2026 al 30/11/2026')
        self.assertEqual(datos['rango_texto'], 'del 01/09/2026 al 30/11/2026')


class Compatibilidad(Base):
    def test_importacion_sin_hasta_sigue_como_antes(self):
        servicio = Graph({('ig1/media', ''): pagina_ig(medios(0, 3)), ('ig1/insights', ''): ok({'data': []})})
        trabajo = self.importacion(self.ig, rango='90d')
        self.assertIsNone(trabajo.hasta)
        with self.con_contexto(self.ig, 'instagram', servicio):
            self.assertEqual(self.hasta_terminar(trabajo), 'terminado')
        media = [p for path, p in servicio.pedidos if path == 'ig1/media']
        self.assertTrue(all('since' not in p and 'until' not in p for p in media))
        self.assertEqual(guardadas(self.ig), ['m0', 'm1', 'm2'])
        self.assertEqual(historial.avance(trabajo)['texto'], '3 publicaciones · Instagram @ig')

    def test_automatica_al_conectar_sigue_siendo_el_ultimo_anio_sin_hasta(self):
        trabajo, creada = historial.encolar(self.ig, automatica=True)
        self.assertTrue(creada)
        self.assertEqual((trabajo.rango, trabajo.desde, trabajo.hasta), ('1a', AHORA - timedelta(days=365), None))

    def test_rango_de_fechas_sin_fechas_no_encola(self):
        self.assertEqual(historial.encolar(self.ig, historial.RANGO_FECHAS), (None, False))
        self.assertEqual(historial.encolar(self.ig, historial.RANGO_FECHAS, desde=date(2026, 12, 2),
                                           hasta=date(2026, 12, 1)), (None, False))
