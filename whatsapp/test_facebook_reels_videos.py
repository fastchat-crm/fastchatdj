"""Pruebas de Reels y Videos de Facebook en las publicaciones unificadas, con respuestas de Graph simuladas
(`meta/instagram.py` `MessengerService.listar_reels` y `listar_videos`, `whatsapp/publicaciones_unificadas.py`).
Sin base de datos ni red:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_facebook_reels_videos
"""
from unittest import mock

from meta.instagram import MessengerService
from whatsapp import publicaciones_unificadas as pub
from whatsapp.test_publicaciones_unificadas import (DUENO, FACEBOOK, SinBaseDeDatos, Usuario, configuracion, post_fb)


def video(id_, fecha='2026-11-20T15:04:05+0000', descripcion='Un video', **extra):
    return {'id': id_, 'description': descripcion, 'created_time': fecha, 'permalink_url': f'/pagina/videos/{id_}/',
            'picture': f'https://cdn.ejemplo.com/{id_}.jpg', 'length': 31.5,
            'comments': {'summary': {'total_count': 4}}, 'reactions': {'summary': {'total_count': 9}}, **extra}


def graph_simulado(respuestas, llamadas=None):
    def graph(servicio, metodo, path, config, **kwargs):
        if llamadas is not None:
            llamadas.append((path, kwargs['params']['limit'], kwargs['params']['fields']))
        borde = path.split('/', 1)[1]
        return dict(respuestas[borde])
    return mock.patch.object(MessengerService, '_graph_request', autospec=True, side_effect=graph)


def ok(*filas):
    return {'success': True, 'status': 200, 'data': {'data': list(filas)}, 'error': None}


def falla(codigo, mensaje='(#200) Missing Permissions SECRETO-TOKEN'):
    return {'success': False, 'status': 403, 'data': {}, 'error': {'code': codigo, 'message': mensaje}}


class ServicioTest(SinBaseDeDatos):
    def servicio(self):
        servicio = MessengerService()
        servicio._config = lambda _session_id: configuracion(12)
        return servicio

    def test_reels_y_videos_piden_su_borde_con_limite_y_se_normalizan(self):
        llamadas = []
        with graph_simulado({'video_reels': ok(video('r1')), 'videos': ok(video('v1'))}, llamadas):
            reels = self.servicio().listar_reels('s', limite=25)
            videos = self.servicio().listar_videos('s', limite=25)
        self.assertEqual([(l[0], l[1]) for l in llamadas], [('pagina12/video_reels', 25), ('pagina12/videos', 25)])
        self.assertIn('picture', llamadas[0][2])
        self.assertIn('comments.summary(true).limit(0)', llamadas[1][2])
        reel, normal = reels['publicaciones'][0], videos['publicaciones'][0]
        self.assertEqual((reel['media_type'], reel['media_product_type']), ('VIDEO', 'REELS'))
        self.assertEqual((normal['media_type'], normal['media_product_type']), ('VIDEO', 'VIDEO'))
        self.assertEqual(reel['permalink'], 'https://www.facebook.com/pagina/videos/r1/')
        self.assertEqual((reel['comments_count'], reel['like_count'], reel['duracion']), (4, 9, 31.5))
        self.assertEqual(reel['thumbnail_url'], 'https://cdn.ejemplo.com/r1.jpg')

    def test_sin_configuracion_o_con_error_de_graph_no_lanza(self):
        servicio = MessengerService()
        servicio._config = lambda _session_id: None
        self.assertFalse(servicio.listar_reels('s')['success'])
        with graph_simulado({'video_reels': falla(200), 'videos': falla(10)}):
            self.assertFalse(self.servicio().listar_reels('s')['success'])
            self.assertEqual(self.servicio().listar_videos('s')['publicaciones'], [])


class PedirFacebookTest(SinBaseDeDatos):
    def pedir(self, posts, reels, videos):
        servicio = MessengerService()
        servicio._config = lambda _session_id: configuracion(12)
        with graph_simulado({'posts': posts, 'video_reels': reels, 'videos': videos}):
            with mock.patch.object(pub, '_servicio', return_value=servicio):
                return pub._pedir('facebook', FACEBOOK.session_id, configuracion(12))

    def test_junta_feed_reels_y_videos_sin_repetir_un_reel_en_videos(self):
        respuesta = self.pedir(ok({'id': 'p1', 'message': 'Hola', 'created_time': '2026-11-20T10:00:00+0000'}),
                               ok(video('r1')), ok(video('r1'), video('v1')))
        self.assertTrue(respuesta['success'])
        self.assertEqual(respuesta['avisos'], {})
        self.assertEqual(sorted(p['id'] for p in respuesta['publicaciones']), ['p1', 'r1', 'v1'])
        segmentos = {p['id']: pub.clasificar('facebook', p) for p in respuesta['publicaciones']}
        self.assertEqual(segmentos['r1'], ('reels', 'reel'))
        self.assertEqual(segmentos['v1'], ('videos', 'video'))

    def test_un_video_que_ya_esta_en_el_feed_se_muestra_una_sola_vez_en_videos(self):
        feed = ok({'id': 'pagina_v1', 'message': 'Mismo video', 'full_picture': 'https://cdn.ejemplo.com/a.jpg'},
                  {'id': 'pagina_p2', 'message': 'Solo texto'})
        respuesta = self.pedir(feed, ok(), ok(video('v1')))
        ids = sorted(p['id'] for p in respuesta['publicaciones'])
        self.assertEqual(ids, ['pagina_p2', 'v1'])

    def test_falta_de_permiso_en_reels_deja_el_feed_y_los_videos_y_avisa(self):
        respuesta = self.pedir(ok({'id': 'p1', 'message': 'Hola'}), falla(200), ok(video('v1')))
        self.assertTrue(respuesta['success'])
        self.assertEqual(sorted(p['id'] for p in respuesta['publicaciones']), ['p1', 'v1'])
        self.assertEqual(list(respuesta['avisos']), ['reels'])
        self.assertIn('pages_read_engagement', respuesta['avisos']['reels'])
        self.assertIn('los reels', respuesta['avisos']['reels'])
        self.assertNotIn('SECRETO', respuesta['avisos']['reels'])

    def test_otros_errores_dan_la_causa_legible_sin_el_texto_crudo(self):
        respuesta = self.pedir(ok({'id': 'p1'}), ok(video('r1')), falla(190, 'token SECRETO-TOKEN vencido'))
        self.assertEqual(list(respuesta['avisos']), ['videos'])
        self.assertNotIn('SECRETO', respuesta['avisos']['videos'])
        respuesta = self.pedir(ok({'id': 'p1'}), falla(10), falla(299))
        self.assertTrue(all('pages_read_engagement' in a for a in respuesta['avisos'].values()))

    def test_si_falla_el_feed_falla_todo_sin_pedir_reels_ni_videos(self):
        llamadas = []
        servicio = MessengerService()
        servicio._config = lambda _session_id: configuracion(12)
        with graph_simulado({'posts': falla(190), 'video_reels': ok(), 'videos': ok()}, llamadas):
            with mock.patch.object(pub, '_servicio', return_value=servicio):
                respuesta = pub._pedir('facebook', FACEBOOK.session_id, configuracion(12))
        self.assertFalse(respuesta['success'])
        self.assertEqual({l[0] for l in llamadas}, {'pagina12/posts'})

    def test_sin_metodos_de_reels_y_videos_sigue_igual_que_antes(self):
        class Antiguo:
            def listar_publicaciones(self, session_id, limite=25, campos_extra=()):
                return {'success': True, 'publicaciones': [{'id': 'p1'}]}
        respuesta = pub._pedir_facebook(Antiguo(), 's')
        self.assertEqual(([p['id'] for p in respuesta['publicaciones']], respuesta['avisos']), (['p1'], {}))

    def test_la_paginacion_pide_un_solo_lote_por_cuenta_y_borde(self):
        llamadas = []
        servicio = MessengerService()
        servicio._config = lambda _session_id: configuracion(12)
        with graph_simulado({'posts': ok(), 'video_reels': ok(), 'videos': ok()}, llamadas):
            with mock.patch.object(pub, '_servicio', return_value=servicio):
                pub._pedir('facebook', FACEBOOK.session_id, configuracion(12))
        self.assertEqual([(l[0], l[1]) for l in llamadas],
                         [('pagina12/posts', 25), ('pagina12/video_reels', 25), ('pagina12/videos', 25)])


class ListadoTest(SinBaseDeDatos):
    def listar(self, segmento, resultado):
        with mock.patch.object(pub, 'publicaciones_en_vivo', return_value={FACEBOOK.pk: resultado}), \
                mock.patch.object(pub, 'publicaciones_guardadas', return_value=[]), \
                mock.patch.object(pub.historias_sociales, 'historias_de', return_value=[]), \
                mock.patch.object(pub, 'anotar_comentarios'), mock.patch.object(pub, 'anotar_reglas'), \
                mock.patch.object(pub, 'anotar_metricas'):
            return pub.listado(Usuario(DUENO), None, [FACEBOOK], segmento)

    def resultado(self):
        reel = dict(video('r1'), media_type='VIDEO', media_product_type='REELS', thumbnail_url='https://cdn.ejemplo.com/r1.jpg',
                    caption='Un reel', timestamp='2026-11-20T15:04:05+0000', permalink='https://www.facebook.com/r1')
        feed = dict(post_fb('p1', 1))
        return {'publicaciones': [reel, feed], 'avisos': {'videos': 'Aviso de videos de prueba.'}}

    def test_cada_segmento_muestra_lo_suyo_con_su_total(self):
        reels = self.listar('reels', self.resultado())
        self.assertEqual([p['id'] for p in reels['publicaciones']], ['r1'])
        self.assertEqual((reels['totales']['reels'], reels['totales']['publicaciones']), (1, 1))
        self.assertEqual(reels['publicaciones'][0]['nombre_tipo'], 'Reel')
        self.assertEqual(reels['errores'], [])

    def test_el_aviso_sale_solo_en_la_pestana_del_segmento_que_fallo(self):
        videos = self.listar('videos', self.resultado())
        self.assertEqual([e['causa'] for e in videos['errores']], ['Aviso de videos de prueba.'])
        for segmento in ('publicaciones', 'reels'):
            self.assertEqual(self.listar(segmento, self.resultado())['errores'], [], segmento)

    def test_la_cabecera_del_aviso_nombra_el_segmento(self):
        import os
        textos = pub.textos_segmento('reels', ['facebook'], 0)
        self.assertEqual((textos['articulo'], pub.textos_segmento('videos', ['facebook'], 0)['articulo']), ('los', 'los'))
        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates/whatsapp/publicaciones/listado.html')
        with open(ruta, encoding='utf-8') as archivo:
            self.assertIn('No pudimos traer {{ articulo }} {{ tipo }} de', archivo.read())
