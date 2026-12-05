"""Pruebas de LinkedIn sin red ni base: páginas, publicaciones, publicar texto/imagen/video y comentarios.

Correr: correr_pruebas.py linkedin.tests (ver .ai/docs/linkedin_youtube.md § Pruebas).
"""
import io
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from linkedin import oauth, servicio
from whatsapp.cuentas_oauth import ErrorRed
from whatsapp.test_cuentas_oauth import EstadoEnMemoria, Red, Respuesta, SesionFalsa

API = 'https://api.linkedin.com/rest/'
ORG = 'urn:li:organization:123'


def config():
    return SimpleNamespace(access_token='AQVtoken', cuenta_id=ORG, cuenta_nombre='Mi Empresa', sesion_id=9)


class Paginas(SimpleTestCase):
    def test_paginas_que_administra_con_nombre(self):
        red = Red({
            ('GET', API + 'organizationAcls'): Respuesta(200, {'elements': [
                {'organization': ORG, 'role': 'ADMINISTRATOR', 'state': 'APPROVED'},
                {'organizationalTarget': 'urn:li:organization:456'}, {'organization': 'urn:li:person:x'}]}),
            ('GET', API + 'organizations'): Respuesta(200, {'results': {'123': {'localizedName': 'Mi Empresa',
                                                                                'vanityName': 'miempresa'}}}),
        })
        with mock.patch('requests.request', side_effect=red):
            paginas = servicio.ServicioLinkedIn(config()).paginas()
        self.assertEqual(paginas, [{'id': ORG, 'nombre': 'Mi Empresa', 'usuario': 'miempresa'},
                                   {'id': 'urn:li:organization:456', 'nombre': 'Página 456', 'usuario': ''}])
        cabeceras = red.llamadas[0]['headers']
        self.assertEqual((cabeceras['LinkedIn-Version'], cabeceras['X-Restli-Protocol-Version']), ('202611', '2.0.0'))
        self.assertIn('organizations?ids=List(123,456)', red.llamadas[1]['url'])

    def test_conectar_con_varias_paginas_guarda_tokens_cifrados_y_pide_elegir(self):
        estado = EstadoEnMemoria()
        request = RequestFactory().get('/')
        request.session = SesionFalsa()
        request.user = SimpleNamespace(pk=3)
        red = Red({('GET', API + 'organizationAcls'): Respuesta(200, {'elements': [
            {'organization': ORG}, {'organization': 'urn:li:organization:456'}]}),
            ('GET', API + 'organizations'): Respuesta(200, {'results': {}})})
        tokens = {'access_token': 'AQVsecreto', 'refresh_token': 'AQXrenovar', 'expires_in': 5183999,
                  'scope': 'r_organization_social,w_organization_social,rw_organization_admin'}
        with mock.patch('requests.request', side_effect=red), mock.patch('whatsapp.estado_compartido', estado):
            respuesta = servicio.conectar(request, tokens)
            self.assertEqual(respuesta['Location'], '/linkedin/oauth/pagina/')
            guardado = next(iter(estado.datos.values()))
            self.assertNotIn('AQVsecreto', str(guardado))
            self.assertNotIn('AQXrenovar', str(guardado))
            datos = servicio.pendiente(request)
            self.assertEqual(datos['tokens']['access_token'], 'AQVsecreto')
            otro = RequestFactory().get('/')
            otro.session, otro.user = SesionFalsa(request.session), SimpleNamespace(pk=4)
            self.assertIsNone(servicio.pendiente(otro))
            servicio.pendiente(request, consumir=True)
            self.assertIsNone(servicio.pendiente(request))

    def test_permisos_no_concedidos_se_rechazan(self):
        with self.assertRaises(ErrorRed) as error:
            servicio.conectar(None, {'access_token': 'x', 'scope': 'r_organization_social'})
        self.assertEqual(error.exception.mensaje, servicio.FALTA_PERMISO)


class Publicaciones(SimpleTestCase):
    def test_listar_publicaciones_con_metricas_y_clasificacion(self):
        red = Red({
            ('GET', API + 'posts'): Respuesta(200, {'elements': [
                {'id': 'urn:li:share:1', 'commentary': 'Hola', 'publishedAt': 1764000000000, 'lifecycleState': 'PUBLISHED'},
                {'id': 'urn:li:ugcPost:2', 'commentary': 'Video', 'createdAt': 1764000000000,
                 'content': {'media': {'id': 'urn:li:video:9'}}},
                {'id': 'urn:li:share:3', 'lifecycleState': 'DRAFT'}]}),
            ('GET', API + 'socialMetadata'): Respuesta(200, {'results': {
                'urn:li:share:1': {'commentSummary': {'count': 4}, 'reactionSummaries': {'LIKE': {'count': 7}}}}}),
        })
        with mock.patch('requests.request', side_effect=red):
            resultado = servicio.ServicioLinkedIn(config()).listar_publicaciones()
        self.assertTrue(resultado['success'])
        primera, segunda = resultado['publicaciones']
        self.assertEqual((primera['media_type'], primera['comments_count'], primera['like_count']), ('TEXT', 4, 7))
        self.assertEqual(primera['permalink'], 'https://www.linkedin.com/feed/update/urn:li:share:1/')
        self.assertEqual(segunda['media_type'], 'VIDEO')
        self.assertEqual(red.llamadas[0]['headers']['X-RestLi-Method'], 'FINDER')
        self.assertIn('author=urn%3Ali%3Aorganization%3A123', red.llamadas[0]['url'])
        from whatsapp import publicaciones_unificadas as pub
        self.assertEqual(pub.clasificar('linkedin', primera), ('publicaciones', 'texto'))
        self.assertEqual(pub.clasificar('linkedin', segunda), ('videos', 'video'))

    def test_publicar_texto_escapado(self):
        red = Red({('POST', API + 'posts'): Respuesta(201, cabeceras={'x-restli-id': 'urn:li:share:77'})})
        with mock.patch('requests.request', side_effect=red):
            urn = servicio.ServicioLinkedIn(config()).publicar('Hola (equipo) #marca @ana')
        self.assertEqual(urn, 'urn:li:share:77')
        cuerpo = red.llamadas[0]['json']
        self.assertEqual(cuerpo['author'], ORG)
        self.assertEqual(cuerpo['commentary'], 'Hola \\(equipo\\) \\#marca \\@ana')
        self.assertEqual((cuerpo['visibility'], cuerpo['lifecycleState']), ('PUBLIC', 'PUBLISHED'))

    def test_publicar_imagen_y_video_por_partes(self):
        subida = 'https://www.linkedin.com/dms-uploads/abc'
        red = Red({
            ('POST', API + 'images?action=initializeUpload'): Respuesta(200, {'value': {'uploadUrl': subida,
                                                                                    'image': 'urn:li:image:5'}}),
            ('POST', API + 'videos?action=initializeUpload'): Respuesta(200, {'value': {
                'video': 'urn:li:video:8', 'uploadToken': 'tk', 'uploadInstructions': [
                    {'uploadUrl': subida + '/1', 'firstByte': 0, 'lastByte': 3},
                    {'uploadUrl': subida + '/2', 'firstByte': 4, 'lastByte': 5}]}}),
            ('PUT', subida): lambda url, opciones: Respuesta(201, cabeceras={'ETag': 'etag-' + url[-1]}),
            ('POST', API + 'videos?action=finalizeUpload'): Respuesta(200),
            ('GET', API + 'videos/'): Respuesta(200, {'status': 'AVAILABLE'}),
            ('POST', API + 'posts'): Respuesta(201, cabeceras={'x-restli-id': 'urn:li:share:78'}),
        })
        imagen = io.BytesIO(b'png'); imagen.name, imagen.size = 'a.png', 3
        clip = io.BytesIO(b'abcdef'); clip.name, clip.size = 'a.mp4', 6
        with mock.patch('requests.request', side_effect=red):
            servicio.ServicioLinkedIn(config()).publicar('Imagen', imagen, 'imagen')
            servicio.ServicioLinkedIn(config()).publicar('Video', clip, 'video')
        posts = [l['json'] for l in red.llamadas if l['url'] == API + 'posts']
        self.assertEqual(posts[0]['content'], {'media': {'id': 'urn:li:image:5'}})
        self.assertEqual(posts[1]['content'], {'media': {'id': 'urn:li:video:8'}})
        final = next(l['json'] for l in red.llamadas if 'finalizeUpload' in l['url'])
        self.assertEqual(final['finalizeUploadRequest']['uploadedPartIds'], ['etag-1', 'etag-2'])
        self.assertEqual([l['data'] for l in red.llamadas if l['metodo'] == 'PUT'][1:], [b'abcd', b'ef'])

    def test_direccion_de_subida_fuera_de_linkedin_se_rechaza(self):
        red = Red({('POST', API + 'images?action=initializeUpload'): Respuesta(200, {'value': {
            'uploadUrl': 'https://evil.example/up', 'image': 'urn:li:image:5'}})})
        imagen = io.BytesIO(b'x'); imagen.name, imagen.size = 'a.png', 1
        with mock.patch('requests.request', side_effect=red), self.assertRaises(ErrorRed):
            servicio.ServicioLinkedIn(config()).publicar('x', imagen, 'imagen')
        self.assertEqual(len(red.llamadas), 1)


class Comentarios(SimpleTestCase):
    def test_listar_y_responder_como_la_pagina(self):
        comentario = 'urn:li:comment:(urn:li:activity:111,222)'
        red = Red({
            ('GET', API + 'socialActions/urn%3Ali%3Ashare%3A1/comments'): Respuesta(200, {'elements': [
                {'$URN': comentario, 'actor': 'urn:li:person:abc', 'message': {'text': 'Buen post'},
                 'created': {'time': 1764000000000}},
                {'$URN': 'urn:li:comment:(urn:li:activity:111,333)', 'actor': ORG, 'message': {'text': 'Gracias'}}],
                'paging': {'total': 2}}),
            ('POST', API + 'socialActions/urn%3Ali%3Ashare%3A1/comments'): Respuesta(201),
        })
        with mock.patch('requests.request', side_effect=red):
            hilos = servicio.ServicioLinkedIn(config()).comentarios('urn:li:share:1')
            servicio.ServicioLinkedIn(config()).responder(comentario, 'Gracias por leer', 'urn:li:share:1')
            for malo in (('urn:li:comment:x', 'urn:li:share:1'), (comentario, 'urn:li:share:../x')):
                with self.assertRaises(ErrorRed):
                    servicio.ServicioLinkedIn(config()).responder(malo[0], 'x', malo[1])
        self.assertEqual([h['autor'] for h in hilos['hilos']], ['Miembro de LinkedIn', 'Mi Empresa'])
        self.assertEqual([h['puede_responder'] for h in hilos['hilos']], [True, False])
        self.assertEqual(red.llamadas[1]['json'], {'actor': ORG, 'object': 'urn:li:share:1', 'parentComment': comentario,
                                                   'message': {'text': 'Gracias por leer'}})

    def test_sin_publicacion_valida_no_llama(self):
        with mock.patch('requests.request', side_effect=AssertionError('no debe llamar')), self.assertRaises(ErrorRed):
            servicio.ServicioLinkedIn(config()).comentarios('urn:li:person:1')


class OAuthDeLinkedIn(SimpleTestCase):
    def test_url_sin_pkce_y_revocacion_no_documentada_no_llama(self):
        url = oauth.url_autorizacion({'client_id': 'cid'}, 'https://sitio/linkedin/oauth/callback/', 'st')
        self.assertTrue(url.startswith('https://www.linkedin.com/oauth/v2/authorization?'))
        self.assertIn('scope=rw_organization_admin+r_organization_social+w_organization_social', url)
        self.assertNotIn('code_challenge', url)
        self.assertFalse(oauth.usar_pkce())
        with mock.patch('requests.request', side_effect=AssertionError('no debe llamar')):
            self.assertFalse(oauth.revocar({'client_id': 'c', 'client_secret': 's'}, 'AQVtoken'))

    def test_enlace_de_captacion_al_final_y_sin_caracteres_reservados(self):
        enlace = {'id': 1, 'nombre': 'Taller', 'url': 'https://wa.me/593999?text=Hola%20%28ref%3A%20taller_dic%29'}
        final = servicio.comentario_final('Inscríbete (cupos) #taller', enlace)
        self.assertEqual(final, 'Inscríbete \\(cupos\\) \\#taller\n\nhttps://wa.me/593999?text=Hola%20%28ref%3A%20taller%5Fdic%29')
        red = Red({('POST', API + 'posts'): Respuesta(201, cabeceras={'x-restli-id': 'urn:li:share:79'})})
        with mock.patch('requests.request', side_effect=red):
            servicio.ServicioLinkedIn(config()).publicar('Hola', enlace=enlace)
        self.assertTrue(red.llamadas[0]['json']['commentary'].endswith('taller%5Fdic%29'))
