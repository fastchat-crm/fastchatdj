"""Pruebas de YouTube sin red ni base: clasificación de Shorts, cuota compartida, subida reanudable y comentarios.

Correr: correr_pruebas.py youtube.tests (ver .ai/docs/linkedin_youtube.md § Pruebas).
"""
import io
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from whatsapp.cuentas_oauth import ErrorRed
from whatsapp.test_cuentas_oauth import EstadoEnMemoria, Red, Respuesta
from youtube import cuota, oauth, servicio


def video(vid='abcdefghijk', duracion='PT45S', ancho=1080, alto=1920, publicado='2026-11-20T15:04:05Z', rotacion='',
          sin_archivo=False, reproductor=None):
    datos = {'id': vid, 'snippet': {'title': 'Mi video', 'publishedAt': publicado,
                                    'thumbnails': {'high': {'url': 'https://i.ytimg.com/vi/x/hq.jpg'}}},
             'contentDetails': {'duration': duracion}, 'statistics': {'likeCount': '12', 'commentCount': '3'},
             'status': {'privacyStatus': 'public'}}
    if not sin_archivo:
        datos['fileDetails'] = {'videoStreams': [{'widthPixels': ancho, 'heightPixels': alto, 'rotation': rotacion}]}
    if reproductor:
        datos['player'] = reproductor
    return datos


class Clasificacion(SimpleTestCase):
    def test_short_vertical_o_cuadrado_hasta_tres_minutos(self):
        self.assertTrue(servicio.es_short(video(duracion='PT2M59S')))
        self.assertTrue(servicio.es_short(video(duracion='PT3M', ancho=1080, alto=1080)))
        self.assertFalse(servicio.es_short(video(duracion='PT3M1S')))
        self.assertFalse(servicio.es_short(video(ancho=1920, alto=1080)))

    def test_antes_del_15_oct_2024_el_limite_es_60_segundos(self):
        self.assertFalse(servicio.es_short(video(duracion='PT90S', publicado='2024-10-14T10:00:00Z')))
        self.assertTrue(servicio.es_short(video(duracion='PT60S', publicado='2024-10-14T10:00:00Z')))

    def test_rotacion_y_respaldo_del_reproductor_y_sin_orientacion_va_a_videos(self):
        self.assertTrue(servicio.es_short(video(ancho=1920, alto=1080, rotacion='clockwise')))
        self.assertTrue(servicio.es_short(video(sin_archivo=True, reproductor={'embedWidth': '101', 'embedHeight': '180'})))
        self.assertFalse(servicio.es_short(video(sin_archivo=True)))
        self.assertFalse(servicio.es_short(video(duracion='P1DT1S')))

    def test_formato_de_publicacion_unificada(self):
        corto = servicio.publicacion(video())
        self.assertEqual((corto['media_type'], corto['media_product_type'], corto['like_count'], corto['comments_count']),
                         ('VIDEO', 'SHORTS', 12, 3))
        self.assertEqual(corto['permalink'], 'https://www.youtube.com/shorts/abcdefghijk')
        self.assertEqual(corto['timestamp'], '2026-11-20T15:04:05+0000')
        largo = servicio.publicacion(video(ancho=1920, alto=1080, duracion='PT10M'))
        self.assertEqual((largo['media_product_type'], largo['permalink']),
                         ('VIDEO', 'https://www.youtube.com/watch?v=abcdefghijk'))
        from whatsapp import publicaciones_unificadas as pub
        self.assertEqual(pub.clasificar('youtube', corto), ('reels', 'short'))
        self.assertEqual(pub.clasificar('youtube', largo), ('videos', 'video'))

    def test_duracion_iso(self):
        self.assertEqual(servicio.duracion_seg('PT1H2M3S'), 3723)
        self.assertEqual(servicio.duracion_seg('P0D'), 0)
        self.assertIsNone(servicio.duracion_seg('1:23'))


class Cuota(SimpleTestCase):
    def setUp(self):
        self.estado = EstadoEnMemoria()
        mock.patch.object(cuota, 'estado_compartido', self.estado).start()
        self.addCleanup(mock.patch.stopall)

    def test_dia_del_pacifico(self):
        from datetime import datetime, timezone
        self.assertEqual(cuota.dia_pacifico(datetime(2026, 11, 27, 7, 59, tzinfo=timezone.utc)), '2026-11-26')
        self.assertEqual(cuota.dia_pacifico(datetime(2026, 11, 27, 8, 1, tzinfo=timezone.utc)), '2026-11-27')

    def test_avisa_antes_de_pasarse_y_no_suma_lo_rechazado(self):
        with self.settings(YOUTUBE_CUOTA_DIARIA=180):
            for _ in range(3):
                cuota.reservar('comments.insert', 1)
            with self.assertRaises(cuota.CuotaAgotada):
                cuota.reservar('comments.insert', 2)
            self.assertEqual(cuota.uso()['usado'], 150)
            self.assertEqual(cuota.uso()['nivel'], 'aviso')
            cuota.reservar('videos.list')
            self.assertEqual(cuota.uso()['usado'], 151)

    def test_tope_por_cuenta_y_cubo_de_subidas(self):
        with self.settings(YOUTUBE_SUBIDAS_POR_CUENTA=2, YOUTUBE_SUBIDAS_DIARIAS=100):
            cuota.reservar('videos.insert', 5)
            cuota.reservar('videos.insert', 5)
            with self.assertRaises(cuota.CuotaAgotada) as error:
                cuota.reservar('videos.insert', 5)
            self.assertIn('Esta cuenta ya usó sus subidas', error.exception.mensaje)
            cuota.reservar('videos.insert', 6)
            self.assertEqual(cuota.uso(cuota.SUBIDAS)['usado'], 3)
            self.assertEqual(cuota.uso()['usado'], 0)

    def test_quota_exceeded_de_youtube_cierra_el_cubo(self):
        config = SimpleNamespace(access_token='ya29.x', datos={'subidas': 'UUx'}, cuenta_id='UCx', sesion_id=1)
        red = Red({('GET', 'https://www.googleapis.com/youtube/v3/playlistItems'): Respuesta(403, {
            'error': {'errors': [{'reason': 'quotaExceeded'}]}})})
        with mock.patch('requests.request', side_effect=red):
            resultado = servicio.ServicioYouTube(config).listar_publicaciones()
            self.assertEqual(resultado, {'success': False, 'error': cuota.MENSAJE_AGOTADA})
            self.assertEqual(servicio.ServicioYouTube(config).listar_publicaciones()['error'], cuota.MENSAJE_AGOTADA)
        self.assertEqual(len(red.llamadas), 1)
        self.assertEqual(cuota.uso()['nivel'], 'agotada')


class Servicio(SimpleTestCase):
    def setUp(self):
        mock.patch.object(cuota, 'estado_compartido', EstadoEnMemoria()).start()
        self.addCleanup(mock.patch.stopall)
        self.config = SimpleNamespace(access_token='ya29.token', datos={'subidas': 'UUcanal'}, cuenta_id='UCcanal',
                                      sesion_id=4, cuenta_nombre='Canal')

    def test_listar_videos_y_clasificarlos(self):
        red = Red({
            ('GET', 'https://www.googleapis.com/youtube/v3/playlistItems'): Respuesta(200, {'items': [
                {'contentDetails': {'videoId': 'abcdefghijk'}}, {'contentDetails': {'videoId': 'bad id'}},
                {'contentDetails': {'videoId': 'zyxwvutsrqp'}}]}),
            ('GET', 'https://www.googleapis.com/youtube/v3/videos'): Respuesta(200, {'items': [
                video('abcdefghijk'), video('zyxwvutsrqp', ancho=1920, alto=1080, duracion='PT12M')]}),
        })
        with mock.patch('requests.request', side_effect=red):
            resultado = servicio.ServicioYouTube(self.config).listar_publicaciones(limite=25)
        self.assertTrue(resultado['success'])
        self.assertEqual([p['media_product_type'] for p in resultado['publicaciones']], ['SHORTS', 'VIDEO'])
        self.assertIn('id=abcdefghijk%2Czyxwvutsrqp', red.llamadas[1]['url'])
        self.assertEqual(red.llamadas[0]['headers']['Authorization'], 'Bearer ya29.token')
        self.assertNotIn('ya29', red.llamadas[0]['url'])

    def test_subida_reanudable_con_decisiones_explicitas(self):
        sesion_subida = 'https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=ABC'
        partes = []

        def parte(url, opciones):
            partes.append(opciones['headers']['Content-Range'])
            if len(partes) == 1:
                return Respuesta(308, cabeceras={'Range': f'bytes=0-{servicio.TAMANO_PARTE - 1}'})
            return Respuesta(200, {'id': 'nuevo123456', 'status': {'uploadStatus': 'uploaded', 'privacyStatus': 'private'}})
        red = Red({('POST', 'https://www.googleapis.com/upload/'): Respuesta(200, cabeceras={'Location': sesion_subida}),
                   ('PUT', sesion_subida): parte})
        archivo = io.BytesIO(b'0' * (servicio.TAMANO_PARTE + 10))
        archivo.name, archivo.size = 'clip.mp4', servicio.TAMANO_PARTE + 10
        metadatos = {'titulo': 'T', 'descripcion': 'D', 'etiquetas': ['a'], 'privacidad': 'private', 'para_ninos': False,
                     'sintetico': True, 'promocion': False, 'notificar': False}
        with mock.patch('requests.request', side_effect=red):
            creado = servicio.ServicioYouTube(self.config).subir(archivo, metadatos)
        self.assertEqual(creado['id'], 'nuevo123456')
        inicio = red.llamadas[0]
        self.assertEqual(inicio['json']['status'], {'privacyStatus': 'private', 'selfDeclaredMadeForKids': False,
                                                    'containsSyntheticMedia': True, 'embeddable': True,
                                                    'license': 'youtube'})
        self.assertEqual(inicio['json']['paidProductPlacementDetails'], {'hasPaidProductPlacement': False})
        self.assertIn('notifySubscribers=false', inicio['url'])
        self.assertEqual(inicio['headers']['X-Upload-Content-Type'], 'video/mp4')
        self.assertEqual(partes, [f'bytes 0-{servicio.TAMANO_PARTE - 1}/{servicio.TAMANO_PARTE + 10}',
                                  f'bytes {servicio.TAMANO_PARTE}-{servicio.TAMANO_PARTE + 9}/{servicio.TAMANO_PARTE + 10}'])

    def test_subida_rechaza_una_direccion_de_sesion_ajena(self):
        red = Red({('POST', 'https://www.googleapis.com/upload/'): Respuesta(200, cabeceras={'Location': 'https://evil.example/u'})})
        archivo = io.BytesIO(b'0' * 10)
        archivo.name, archivo.size = 'clip.mp4', 10
        with mock.patch('requests.request', side_effect=red), self.assertRaises(ErrorRed):
            servicio.ServicioYouTube(self.config).subir(archivo, {
                'titulo': 'T', 'descripcion': '', 'etiquetas': [], 'privacidad': 'public', 'para_ninos': False,
                'sintetico': False, 'promocion': False, 'notificar': True})
        self.assertEqual(len(red.llamadas), 1)

    def test_comentarios_en_texto_plano_y_respuesta(self):
        red = Red({
            ('GET', 'https://www.googleapis.com/youtube/v3/commentThreads'): Respuesta(200, {'items': [{'snippet': {
                'videoId': 'abcdefghijk', 'totalReplyCount': 2, 'canReply': True, 'topLevelComment': {
                    'id': 'UgxComentario1', 'snippet': {'authorDisplayName': 'Ana', 'textDisplay': '<b>hola</b>',
                                                        'publishedAt': '2026-11-20T15:04:05Z', 'likeCount': 1}}}}],
                'nextPageToken': 'SIG'}),
            ('GET', 'https://www.googleapis.com/youtube/v3/videos'): Respuesta(200, {'items': [
                {'id': 'abcdefghijk', 'snippet': {'title': 'Lanzamiento de diciembre'}}]}),
            ('POST', 'https://www.googleapis.com/youtube/v3/comments'): Respuesta(200, {'id': 'resp1'}),
        })
        with mock.patch('requests.request', side_effect=red):
            hilos = servicio.ServicioYouTube(self.config).comentarios()
            servicio.ServicioYouTube(self.config).responder('UgxComentario1', 'Gracias')
            with self.assertRaises(ErrorRed):
                servicio.ServicioYouTube(self.config).responder('<script>', 'x')
        self.assertIn('allThreadsRelatedToChannelId=UCcanal', red.llamadas[0]['url'])
        self.assertIn('textFormat=plainText', red.llamadas[0]['url'])
        self.assertNotIn('moderationStatus', red.llamadas[0]['url'])
        self.assertEqual(hilos['hilos'][0]['autor'], 'Ana')
        self.assertEqual(hilos['hilos'][0]['video_titulo'], 'Lanzamiento de diciembre')
        self.assertEqual(hilos['hilos'][0]['moderacion'], '')
        self.assertIn('videos?part=snippet&id=abcdefghijk', red.llamadas[1]['url'])
        self.assertEqual(red.llamadas[2]['json'], {'snippet': {'parentId': 'UgxComentario1', 'textOriginal': 'Gracias'}})
        self.assertEqual(cuota.uso()['usado'], 52)

    def test_comentarios_retenidos_y_sin_titulo_si_youtube_falla(self):
        red = Red({
            ('GET', 'https://www.googleapis.com/youtube/v3/commentThreads'): Respuesta(200, {'items': [{'snippet': {
                'videoId': 'abcdefghijk', 'topLevelComment': {'id': 'UgxRetenido1', 'snippet': {
                    'authorDisplayName': 'Bot', 'textDisplay': 'gana dinero', 'moderationStatus': 'likelySpam'}}}}]}),
            ('GET', 'https://www.googleapis.com/youtube/v3/videos'): Respuesta(500, {}),
        })
        with mock.patch('requests.request', side_effect=red):
            hilos = servicio.ServicioYouTube(self.config).comentarios(moderacion='heldForReview')
            servicio.ServicioYouTube(self.config).comentarios(moderacion='likelySpam')
        self.assertIn('moderationStatus=heldForReview', red.llamadas[0]['url'])
        self.assertNotIn('moderationStatus', red.llamadas[2]['url'])
        self.assertEqual((hilos['hilos'][0]['moderacion'], hilos['hilos'][0]['video_titulo']), ('likelySpam', ''))


class OAuthDeGoogle(SimpleTestCase):
    def test_url_de_autorizacion_con_permiso_estrecho_offline_y_pkce(self):
        url = oauth.url_autorizacion({'client_id': 'cid'}, 'https://sitio/youtube/oauth/callback/', 'st', 'reto')
        self.assertTrue(url.startswith('https://accounts.google.com/o/oauth2/v2/auth?'))
        for parte in ('scope=https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fyoutube.force-ssl', 'access_type=offline',
                      'prompt=consent', 'code_challenge=reto', 'code_challenge_method=S256', 'state=st'):
            self.assertIn(parte, url)

    def test_canje_rechazado_no_repite_la_respuesta_de_google(self):
        red = Red({('POST', 'https://oauth2.googleapis.com/token'): Respuesta(400, {'error': 'invalid_grant',
                                                                                 'error_description': 'Bad code 4/0secreto'})})
        with mock.patch('requests.request', side_effect=red), self.assertRaises(ErrorRed) as error:
            oauth.canjear({'client_id': 'c', 'client_secret': 's'}, '4/0secreto', 'v', 'https://sitio/cb/')
        self.assertEqual(error.exception.mensaje, oauth.RECHAZO_CANJE)
        self.assertNotIn('secreto', error.exception.mensaje)


class FormularioDeSubida(SimpleTestCase):
    def test_privacidad_ninos_sintetico_y_promocion_son_obligatorios(self):
        from youtube.views import _validar
        archivo = SimpleNamespace(name='v.mp4', size=10)
        _metadatos, errores = _validar({'titulo': 'Hola'}, archivo)
        self.assertEqual(set(errores), {'privacidad', 'para_ninos', 'sintetico', 'promocion'})
        metadatos, errores = _validar({'titulo': 'Hola', 'privacidad': 'unlisted', 'para_ninos': 'no',
                                       'sintetico': 'si', 'promocion': 'no'}, archivo)
        self.assertEqual(errores, {})
        self.assertEqual((metadatos['privacidad'], metadatos['para_ninos'], metadatos['sintetico']),
                         ('unlisted', False, True))
        _m, errores = _validar({'titulo': 'a<b', 'privacidad': 'public', 'para_ninos': 'no', 'sintetico': 'no',
                                'promocion': 'no'}, SimpleNamespace(name='v.exe', size=10))
        self.assertEqual(set(errores), {'titulo', 'archivo'})


class PkceYEnlaces(SimpleTestCase):
    def test_pkce_se_puede_apagar_por_ajuste(self):
        self.assertTrue(oauth.usar_pkce())
        with self.settings(YOUTUBE_OAUTH_PKCE=False):
            self.assertFalse(oauth.usar_pkce())
        url = oauth.url_autorizacion({'client_id': 'cid'}, 'https://sitio/youtube/oauth/callback/', 'st', '')
        self.assertNotIn('code_challenge', url)
        red = Red({('POST', 'https://oauth2.googleapis.com/token'): Respuesta(200, {'access_token': 'ya29.x'})})
        with mock.patch('requests.request', side_effect=red):
            oauth.canjear({'client_id': 'c', 'client_secret': 's'}, 'code', '', 'https://sitio/cb/')
        self.assertNotIn('code_verifier', red.llamadas[0]['data'])

    def test_enlace_de_captacion_va_al_final_de_la_descripcion(self):
        from youtube.views import _validar
        enlace = {'id': 3, 'nombre': 'Promo', 'url': 'https://wa.me/593999?text=Hola%20%28ref%3A%20promo%29'}
        metadatos, errores = _validar({'titulo': 'Hola', 'descripcion': 'Mira esto', 'privacidad': 'public',
                                       'para_ninos': 'no', 'sintetico': 'no', 'promocion': 'si'},
                                      SimpleNamespace(name='v.mp4', size=10), enlace)
        self.assertEqual(errores, {})
        self.assertEqual(metadatos['descripcion'], 'Mira esto\n\n' + enlace['url'])
        self.assertTrue(metadatos['promocion'])

    def test_sesion_de_subida_vencida_tiene_mensaje_propio(self):
        mock.patch.object(cuota, 'estado_compartido', EstadoEnMemoria()).start()
        self.addCleanup(mock.patch.stopall)
        sesion = 'https://www.googleapis.com/upload/youtube/v3/videos?upload_id=X'
        red = Red({('POST', 'https://www.googleapis.com/upload/'): Respuesta(200, cabeceras={'Location': sesion}),
                   ('PUT', sesion): Respuesta(404)})
        archivo = io.BytesIO(b'0' * 10)
        archivo.name, archivo.size = 'clip.mp4', 10
        config = SimpleNamespace(access_token='ya29.t', datos={}, cuenta_id='UC', sesion_id=1)
        with mock.patch('requests.request', side_effect=red), self.assertRaises(ErrorRed) as error:
            servicio.ServicioYouTube(config).subir(archivo, {'titulo': 'T', 'descripcion': '', 'etiquetas': [],
                                                             'privacidad': 'private', 'para_ninos': False,
                                                             'sintetico': False, 'promocion': False, 'notificar': False})
        self.assertIn('venció', error.exception.mensaje)
