"""Pruebas de "Gestionar publicación" (`whatsapp/acciones_publicacion.py`, `campanas_publicacion.py`,
`view_acciones_publicacion.py` y los métodos nuevos de `youtube/servicio.py` y `linkedin/servicio.py`) sin base de datos
ni red: cuentas, Graph, YouTube, LinkedIn, la Marketing API y Redis simulados. Desde la raíz del árbol:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
    /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_acciones_publicacion
"""
import json
import re
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.http import HttpResponse
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase

from linkedin import servicio as servicio_linkedin
from seguridad import redes as catalogo_redes
from whatsapp import acciones_publicacion as acciones
from whatsapp import bandeja
from whatsapp import campanas_publicacion as campanas
from whatsapp import cifras_publicacion as cifras
from whatsapp import publicaciones_unificadas as pub
from whatsapp import test_publicaciones_unificadas as base
from whatsapp import view_acciones_publicacion as vista
from whatsapp.cuentas_oauth import ErrorRed
from whatsapp.models import PublicacionImportada
from whatsapp.test_cuentas_oauth import EstadoEnMemoria, Red, Respuesta, base_en_memoria
from youtube import cuota
from youtube import servicio as servicio_youtube

INSTAGRAM, FACEBOOK = base.INSTAGRAM, base.FACEBOOK
YOUTUBE = base.Cuenta(13, 'youtube', 'Canal Aurora')
LINKEDIN = base.Cuenta(14, 'linkedin', 'Aurora SAC')
TOKENS = ('token-11', 'token-12', 'ya29', 'AQV')


def publicacion(red='facebook', **extra):
    datos = {'id': '123_456', 'red': red, 'nombre_red': pub.NOMBRE_RED[red], 'icono_red': pub.ICONO_RED[red],
             'cuenta_id': 12, 'cuenta_nombre': 'Aurora Página', 'fecha': None, 'texto': 'Hola mundo', 'imagen': '',
             'icono_tipo': 'fa fa-image', 'enlace': 'https://www.facebook.com/123_456', 'segmento': 'publicaciones',
             'id_comentarios': '123_456', 'tipo': 'imagen', 'reacciones': 3, 'comentarios': 1, 'compartidos': 0,
             'cruda': {'id': '123_456', 'media_type': 'IMAGE'}}
    datos.update(extra)
    return datos


def graph(success=True, error=None, status=200):
    return {'success': success, 'status': status, 'data': {'success': success}, 'error': error}


class ServicioGraph:
    def __init__(self, respuesta):
        self.respuesta, self.llamadas = respuesta, []

    def _graph_request(self, metodo, ruta, config, json=None, params=None, timeout=15):
        self.llamadas.append((metodo, ruta, json))
        return self.respuesta


class Usuario(base.Usuario):
    username = 'ana'

    def get_full_name(self):
        return 'Ana Pérez'


class CatalogoTest(SimpleTestCase):
    def test_cada_red_que_publica_tiene_sus_tres_acciones_y_sale_de_la_lista_unica(self):
        self.assertEqual(set(acciones.REGLAS), set(pub.REDES))
        for red, reglas in acciones.REGLAS.items():
            self.assertIn(red, catalogo_redes.POR_CLAVE)
            self.assertEqual(set(reglas), set(acciones.ACCIONES))
            for regla in reglas.values():
                self.assertEqual(regla['permitida'], not regla['razon'])
                self.assertTrue(regla['permiso'] or regla['razon'])
        orden = [fila['clave'] for fila in acciones.capacidades()]
        self.assertEqual(orden, [red['clave'] for red in catalogo_redes.REDES if red['clave'] in acciones.REGLAS])

    def test_lo_que_no_se_puede_dice_la_razon_exacta(self):
        self.assertEqual(acciones.REGLAS['instagram']['editar']['razon'],
                         'Instagram no permite editar el pie por API; edítalo en la app de Instagram.')
        self.assertFalse(any(regla['permitida'] for regla in acciones.REGLAS['tiktok'].values()))
        self.assertFalse(acciones._login_pide('instagram_manage_contents'))
        eliminar = acciones.REGLAS['instagram']['eliminar']
        self.assertEqual((eliminar['permitida'], eliminar['permiso']), (False, 'instagram_manage_contents'))
        self.assertIn('permiso instagram_manage_contents, que la plataforma todavía no pide al conectar', eliminar['razon'])
        self.assertFalse(acciones.REGLAS['linkedin']['ocultar']['permitida'])
        carrusel = acciones.que_pasara('instagram', publicacion('instagram', tipo='carrusel'))
        self.assertIn('Es un carrusel: Instagram lo borra completo, con todas sus fotos.', carrusel)
        self.assertEqual({acciones.REGLAS['facebook'][a]['permiso'] for a in acciones.ACCIONES}, {'pages_manage_posts'})


class AccionesDeTest(SimpleTestCase):
    def test_ocultar_se_vuelve_mostrar_y_youtube_habla_de_privacidad(self):
        nombres = lambda p: [(a['accion'], a['nombre'], a['permitida']) for a in acciones.acciones_de(p)]
        self.assertEqual(nombres(publicacion(oculta=True)), [('editar', 'Editar texto', True), ('mostrar', 'Mostrar', True),
                                                              ('eliminar', 'Eliminar', True)])
        self.assertEqual(nombres(publicacion('youtube'))[1], ('ocultar', 'Hacer privado', True))
        self.assertEqual(nombres(publicacion('youtube', oculta=True))[1], ('mostrar', 'Hacer público', True))

    def test_historias_sin_acciones_eliminada_todo_deshabilitado(self):
        self.assertEqual(acciones.acciones_de(publicacion(segmento='historias')), [])
        eliminada = acciones.acciones_de(publicacion(eliminada=True))
        self.assertTrue(all(not a['permitida'] and a['razon'] == acciones.YA_ELIMINADA for a in eliminada))

    def test_video_de_facebook_no_se_oculta_y_linkedin_con_menciones_no_se_edita(self):
        video = acciones.acciones_de(publicacion(segmento='reels', tipo='reel'))
        self.assertTrue(all(not a['permitida'] and a['razon'] == acciones.RAZON_VIDEO_FACEBOOK for a in video))
        linkedin = acciones.acciones_de(publicacion('linkedin', texto='Hola {hashtag|\\#|ventas}'))
        self.assertFalse(linkedin[0]['permitida'])
        self.assertIn('menciones o hashtags', linkedin[0]['razon'])

    def test_validar_texto_antes_de_gastar_cuota(self):
        for red, texto, titulo, error in (
                ('facebook', '  ', '', acciones.TEXTO_VACIO),
                ('linkedin', 'x' * 3001, '', 'El texto pasa el máximo de 3.000 caracteres de LinkedIn.'),
                ('youtube', 'desc', ' ', acciones.TITULO_VACIO),
                ('youtube', 'desc', 'a<b', 'YouTube no acepta los signos < y > en el título.'),
                ('youtube', 'precio > 10', 'Título', 'YouTube no acepta los signos < y > en el texto de la descripción.'),
                ('youtube', 'é' * 2600, 'Título', acciones.DESCRIPCION_LARGA),
                ('youtube', 'desc', 'x' * 101, 'El título pasa el máximo de 100 caracteres de YouTube.')):
            with self.subTest(red=red, error=error), self.assertRaisesMessage(acciones.Rechazo, error):
                acciones.validar_texto(red, texto, titulo)
        self.assertEqual(acciones.validar_texto('facebook', ' Nuevo\r\ntexto ', 'ignorado'), ('Nuevo\ntexto', ''))
        self.assertEqual(acciones.validar_texto('youtube', 'é' * 2500, 'Título'), ('é' * 2500, 'Título'))


class EdicionTest(SimpleTestCase):
    def setUp(self):
        parche = mock.patch.object(acciones, 'pagina_ajena', return_value=False)
        parche.start()
        self.addCleanup(parche.stop)

    def fresco(self, **extra):
        datos = {'ok': True, 'titulo': '', 'texto': 'Hola mundo', 'menciones': False, 'motivo': ''}
        datos.update(extra)
        return mock.patch.object(acciones, 'texto_fresco', return_value=datos)

    def test_youtube_descripcion_sin_tocar_se_reenvia_la_recien_leida(self):
        datos = {'texto': 'Descripción larga', 'titulo': 'Nuevo título', 'huella_texto': acciones.huella('Descripción larga'),
                 'huella_titulo': acciones.huella('Título viejo')}
        with self.fresco(titulo='Título viejo', texto='Descripción larga'):
            self.assertEqual(acciones.preparar_edicion(YOUTUBE, 'youtube', publicacion('youtube'), datos),
                             ('Descripción larga', 'Nuevo título', None))
            datos['texto'] = 'Otra descripción'
            self.assertEqual(acciones.preparar_edicion(YOUTUBE, 'youtube', publicacion('youtube'), datos)[2],
                             'Otra descripción')
        datos.update(texto='Descripción larga', titulo='Título viejo')
        with mock.patch.object(acciones, 'texto_fresco') as fresco, \
                self.assertRaisesMessage(acciones.Rechazo, acciones.SIN_CAMBIOS):
            acciones.preparar_edicion(YOUTUBE, 'youtube', publicacion('youtube'), datos)
        fresco.assert_not_called()

    def test_youtube_cambio_en_youtube_con_el_editor_abierto_da_409(self):
        datos = {'texto': 'Mi descripción', 'titulo': 'Mi título', 'huella_texto': acciones.huella('Descripción'),
                 'huella_titulo': acciones.huella('Título')}
        for cambiado in ({'titulo': 'Título cambiado en Studio', 'texto': 'Descripción'},
                         {'titulo': 'Título', 'texto': 'Descripción cambiada en Studio'}):
            with self.subTest(**cambiado), self.fresco(**cambiado), self.assertRaises(acciones.Rechazo) as rechazo:
                acciones.preparar_edicion(YOUTUBE, 'youtube', publicacion('youtube'), datos)
            self.assertEqual((rechazo.exception.estado, rechazo.exception.mensaje),
                             (409, acciones.CAMBIO_EN_LA_RED.format(red='YouTube')))
        with self.assertRaisesMessage(acciones.Rechazo, acciones.VOLVER_A_ABRIR):
            acciones.preparar_edicion(YOUTUBE, 'youtube', publicacion('youtube'), {**datos, 'huella_titulo': ''})
        for huella in ('', 'x' * 32, 'zz'):
            with self.subTest(huella=huella), self.assertRaisesMessage(acciones.Rechazo, acciones.VOLVER_A_ABRIR):
                acciones.preparar_edicion(YOUTUBE, 'youtube', publicacion('youtube'), {**datos, 'huella_texto': huella})

    def test_facebook_relee_y_no_escribe_encima_de_un_cambio_en_la_red(self):
        datos = {'texto': 'Nuevo', 'huella_texto': acciones.huella('Hola mundo')}
        with self.fresco():
            self.assertEqual(acciones.preparar_edicion(FACEBOOK, 'facebook', publicacion(), datos), ('Nuevo', '', 'Nuevo'))
        with self.fresco(texto='Lo cambiaron en Facebook'), self.assertRaises(acciones.Rechazo) as rechazo:
            acciones.preparar_edicion(FACEBOOK, 'facebook', publicacion(), datos)
        self.assertEqual((rechazo.exception.estado, rechazo.exception.mensaje),
                         (409, acciones.CAMBIO_EN_LA_RED.format(red='Facebook')))
        with self.fresco(ok=False, motivo='Meta pide esperar.'), self.assertRaises(acciones.Rechazo) as rechazo:
            acciones.preparar_edicion(FACEBOOK, 'facebook', publicacion(), datos)
        self.assertEqual(rechazo.exception.estado, 502)
        self.assertIn('Meta pide esperar.', rechazo.exception.mensaje)
        with self.fresco(menciones=True), self.assertRaisesMessage(acciones.Rechazo, acciones.MENCIONES['facebook']):
            acciones.preparar_edicion(FACEBOOK, 'facebook', publicacion(), datos)
        with self.fresco(), self.assertRaisesMessage(acciones.Rechazo, acciones.SIN_CAMBIOS):
            acciones.preparar_edicion(FACEBOOK, 'facebook', publicacion(), {**datos, 'texto': 'Hola mundo'})

    def test_detalle_sin_lectura_fresca_no_ofrece_editar(self):
        p = publicacion('youtube', id='abcdefghijk', texto='Título')
        with mock.patch.object(acciones, 'anotar', side_effect=lambda lista: [
                q.update(oculta=False, eliminada=False, acciones=acciones.acciones_de(q)) for q in lista]), \
                self.fresco(ok=False, motivo='YouTube no respondió.'):
            datos = acciones.detalle(base.Usuario(1), YOUTUBE, 'youtube', p)
        self.assertFalse(datos['acciones']['editar']['permitida'])
        self.assertIn('no dejamos editarlo para no borrar nada', datos['acciones']['editar']['razon'])
        self.assertTrue(datos['reintentar'])
        html = render_to_string('whatsapp/publicaciones/_acciones.html', {**datos, 'csrf': 'x', 'panel': ''})
        self.assertNotIn('data-pa-panel="editar"', html)
        self.assertIn('data-pa-recargar', html)
        with mock.patch.object(acciones, 'anotar', side_effect=lambda lista: [
                q.update(oculta=False, eliminada=False, acciones=acciones.acciones_de(q)) for q in lista]), \
                self.fresco(titulo='Título', texto='Descripción con enlaces'):
            datos = acciones.detalle(base.Usuario(1), YOUTUBE, 'youtube', p)
        html = render_to_string('whatsapp/publicaciones/_acciones.html', {**datos, 'csrf': 'x', 'panel': ''})
        self.assertIn('Descripción con enlaces</textarea>', html)
        self.assertIn(f'name="huella_texto" value="{acciones.huella("Descripción con enlaces")}"', html)
        with mock.patch.object(acciones, 'anotar', side_effect=lambda lista: [
                q.update(oculta=False, eliminada=False, acciones=acciones.acciones_de(q)) for q in lista]), \
                self.fresco(menciones=True):
            datos = acciones.detalle(base.Usuario(1), FACEBOOK, 'facebook', publicacion())
        self.assertEqual(datos['acciones']['editar']['razon'], acciones.MENCIONES['facebook'])


class PaginaYPrivacidadTest(base.SinBaseDeDatos):
    def test_pagina_ajena_por_el_prefijo_de_la_pagina_actual(self):
        self.parchear(mock.patch.object(pub, 'configuraciones', return_value={12: SimpleNamespace(page_id='123')}))
        self.assertFalse(acciones.pagina_ajena(FACEBOOK, 'facebook', publicacion(id='123_456')))
        self.assertTrue(acciones.pagina_ajena(FACEBOOK, 'facebook', publicacion(id='999_456')))
        self.assertTrue(acciones.pagina_ajena(FACEBOOK, 'facebook', publicacion(id='1234_456')))
        self.assertFalse(acciones.pagina_ajena(INSTAGRAM, 'instagram', publicacion('instagram', id='9001')))
        with mock.patch.object(acciones, 'anotar', side_effect=lambda lista: [
                q.update(oculta=False, eliminada=False, acciones=acciones.acciones_de(q)) for q in lista]), \
                mock.patch.object(acciones, 'texto_fresco') as fresco:
            datos = acciones.detalle(base.Usuario(1), FACEBOOK, 'facebook', publicacion(id='999_456'))
        fresco.assert_not_called()
        self.assertTrue(all(a['razon'] == acciones.OTRA_PAGINA and not a['permitida'] for a in datos['acciones'].values()))

    def test_100_sin_subcodigo_33_no_confirma_que_ya_no_existe(self):
        respuestas = [graph(False, {'code': 100, 'error_subcode': 33, 'message': 'x'}, 400),
                      graph(False, {'code': 100, 'message': 'x'}, 400)]

        class Servicio(ServicioGraph):
            def _graph_request(self, metodo, ruta, config, json=None, params=None, timeout=15):
                return respuestas.pop(0)

        self.parchear(mock.patch.object(pub, '_servicio', return_value=Servicio(None)))
        self.assertNotIn('ya_no_existe', acciones.llamar_red('facebook', FACEBOOK, publicacion(), 'eliminar'))

    def test_youtube_privado_en_la_red_se_muestra_como_oculto_y_programado_sin_acciones_de_privacidad(self):
        self.consultas_capturadas()
        privado = publicacion('youtube', id='abcdefghijk', cruda={'privacidad': 'private', 'publicar_en': ''})
        publico = publicacion('youtube', id='abcdefghijk', cruda={'privacidad': 'unlisted', 'publicar_en': ''})
        programado = publicacion('youtube', id='abcdefghijk',
                                 cruda={'privacidad': 'private', 'publicar_en': '2026-12-24T10:00:00Z'})
        acciones.anotar([privado, publico, programado])
        self.assertEqual((privado['oculta'], privado['acciones'][1]['accion']), (True, 'mostrar'))
        self.assertFalse(publico['oculta'])
        self.assertEqual((programado['acciones'][1]['permitida'], programado['acciones'][1]['razon']),
                         (False, acciones.PROGRAMADO))
        self.assertTrue(programado['acciones'][0]['permitida'] and programado['acciones'][2]['permitida'])


class TextoFrescoTest(base.SinBaseDeDatos):
    def test_facebook_pide_mensaje_y_menciones(self):
        servicio = ServicioGraph({'success': True, 'data': {'message': 'Hola @Ana', 'message_tags': [{'id': '1'}]}})
        self.parchear(mock.patch.object(pub, '_servicio', return_value=servicio))
        fresco = acciones.texto_fresco(FACEBOOK, 'facebook', publicacion())
        self.assertEqual((fresco['ok'], fresco['texto'], fresco['menciones']), (True, 'Hola @Ana', True))
        self.assertEqual(servicio.llamadas, [('get', '123_456', None)])
        servicio.respuesta = graph(False, {'code': 4, 'message': 'raw token-12'}, 400)
        fresco = acciones.texto_fresco(FACEBOOK, 'facebook', publicacion())
        self.assertFalse(fresco['ok'])
        self.assertNotIn('token-12', fresco['motivo'])

    def test_youtube_y_linkedin_leen_de_la_red(self):
        servicio = mock.Mock()
        servicio.video_propio.return_value = {'snippet': {'title': 'T', 'description': 'D'}}
        servicio.texto_actual.return_value = 'Hola \\(mundo\\) {hashtag|\\#|ventas}'
        configs = {13: SimpleNamespace(), 14: SimpleNamespace()}
        with mock.patch.object(pub, 'configuraciones', return_value=configs), \
                mock.patch.object(cuota, 'estado_compartido', EstadoEnMemoria()), \
                mock.patch('whatsapp.cuentas_oauth.token_vigente'), \
                mock.patch('whatsapp.cuentas_oauth.modulo', return_value=SimpleNamespace(Servicio=lambda c: servicio)):
            youtube = acciones.texto_fresco(YOUTUBE, 'youtube', publicacion('youtube', id='abcdefghijk'))
            linkedin = acciones.texto_fresco(LINKEDIN, 'linkedin', publicacion('linkedin', id='urn:li:share:7'))
            servicio.video_propio.side_effect = ErrorRed('YouTube no respondió.', estado=503)
            fallo = acciones.texto_fresco(YOUTUBE, 'youtube', publicacion('youtube', id='abcdefghijk'))
        self.assertEqual((youtube['titulo'], youtube['texto']), ('T', 'D'))
        self.assertEqual(linkedin['texto'], 'Hola (mundo) {hashtag|#|ventas}')
        self.assertTrue(linkedin['menciones'])
        self.assertEqual((fallo['ok'], fallo['motivo']), (False, 'YouTube no respondió.'))


class AnotarTest(base.SinBaseDeDatos):
    def test_una_consulta_para_la_pagina_y_marca_local(self):
        from django.utils import timezone
        momento = timezone.now()
        capturadas = self.consultas_capturadas({PublicacionImportada: [
            (12, '123_456', False, momento, 'Ana', 'Pérez', 'ana', 'ya no estaba en la red', ''),
            (11, 'ig-1', True, None, None, None, None, '', '')]})
        lista = [publicacion(), publicacion('instagram', id='ig-1', cuenta_id=11), publicacion(id='otra'),
                 publicacion(segmento='historias', id='h')]
        acciones.anotar(lista)
        self.assertEqual([modelo for modelo, _sql in capturadas], [PublicacionImportada])
        self.assertIn('"eliminada_en" IS NULL', capturadas[0][1])
        self.assertTrue(lista[0]['eliminada'])
        self.assertEqual(lista[0]['eliminada_por'], 'Ana Pérez')
        self.assertTrue(lista[0]['eliminada_texto'].startswith('Eliminada de Facebook el '))
        self.assertTrue(lista[0]['eliminada_texto'].endswith(' por Ana Pérez (ya no estaba en la red)'))
        self.assertTrue(lista[1]['oculta'])
        self.assertEqual(lista[1]['acciones'][1]['accion'], 'mostrar')
        self.assertFalse(lista[2]['oculta'] or lista[2]['eliminada'])
        self.assertTrue(lista[2]['con_campanas'])
        self.assertEqual((lista[3]['acciones'], lista[3]['con_campanas']), ([], False))


class LlamarMetaTest(base.SinBaseDeDatos):
    def llamar(self, respuesta, accion, p=None, texto='Nuevo'):
        servicio = ServicioGraph(respuesta)
        self.parchear(mock.patch.object(pub, '_servicio', return_value=servicio))
        resultado = acciones.llamar_red(p['red'] if p else 'facebook', FACEBOOK, p or publicacion(), accion, texto)
        return servicio, resultado

    def test_cada_accion_en_su_ruta_de_graph(self):
        for accion, esperado in (('editar', ('post', '123_456', {'message': 'Nuevo'})),
                                 ('eliminar', ('delete', '123_456', None)),
                                 ('ocultar', ('post', '123_456', {'is_hidden': True})),
                                 ('mostrar', ('post', '123_456', {'is_hidden': False}))):
            with self.subTest(accion=accion):
                servicio, resultado = self.llamar(graph(), accion)
                self.assertEqual(servicio.llamadas, [esperado])
                self.assertTrue(resultado['ok'])

    def test_errores_accionables_sin_texto_crudo(self):
        casos = (
            ({'code': 200, 'message': 'Requires pages_manage_posts token-12'}, 'eliminar',
             'A esta cuenta le falta el permiso pages_manage_posts de Meta para eliminar la publicación.'),
            ({'code': 10, 'message': 'x'}, 'ocultar', 'permiso pages_manage_posts de Meta para ocultar la publicación'),
            ({'code': 100, 'error_subcode': 33, 'message': 'Unsupported post request token-12'}, 'editar',
             'La publicación ya no existe en Facebook'),
            ({'code': 4, 'message': 'x'}, 'editar', 'Meta pide esperar unos minutos'),
            ({'code': 1234, 'error_subcode': 99, 'message': 'raw token-12'}, 'editar',
             'Facebook no aceptó el cambio (código 1234, subcódigo 99).'),
            ({'code': 100, 'error_user_msg': 'Esta publicación no se puede borrar.', 'message': 'raw'}, 'eliminar',
             'Facebook no aceptó el cambio: Esta publicación no se puede borrar.'),
            ({'code': 100, 'message': 'raw'}, 'editar', acciones.SOLO_DE_LA_APP),
            ({'code': 200, 'message': 'raw'}, 'editar', acciones.SOLO_DE_LA_APP),
            ({'code': 190, 'error_subcode': 463, 'message': 'expired token-12'}, 'editar', 'venció'),
            ('Error de red https://graph.facebook.com/?access_token=token-12', 'editar', 'No pudimos comunicarnos con Meta'),
            ('config_messenger_no_encontrada', 'editar', acciones.SIN_CONEXION),
        )
        _servicio, resultado = self.llamar(graph(False, {'code': 10, 'message': 'x'}, 403), 'eliminar',
                                           publicacion('instagram', id='ig-1'))
        self.assertIn('falta el permiso instagram_manage_contents de Meta para eliminar la publicación', resultado['mensaje'])
        for error, accion, esperado in casos:
            with self.subTest(error=error):
                _servicio, resultado = self.llamar(graph(False, error, 400), accion)
                self.assertFalse(resultado['ok'])
                self.assertIn(esperado, resultado['mensaje'])
                for token in TOKENS:
                    self.assertNotIn(token, resultado['mensaje'])
                self.assertNotIn('raw', resultado['mensaje'])

    def test_ya_no_existe_en_facebook_se_confirma_con_una_lectura(self):
        respuestas = [graph(False, {'code': 100, 'error_subcode': 33, 'message': 'x'}, 400),
                      graph(False, {'code': 100, 'error_subcode': 33, 'message': 'x'}, 400)]

        class Servicio(ServicioGraph):
            def _graph_request(self, metodo, ruta, config, json=None, params=None, timeout=15):
                self.llamadas.append((metodo, ruta, params))
                return respuestas.pop(0)

        servicio = Servicio(None)
        self.parchear(mock.patch.object(pub, '_servicio', return_value=servicio))
        self.assertTrue(acciones.llamar_red('facebook', FACEBOOK, publicacion(), 'eliminar')['ya_no_existe'])
        self.assertEqual(servicio.llamadas[1], ('get', '123_456', {'fields': 'id'}))
        respuestas[:] = [graph(False, {'code': 100, 'error_subcode': 33, 'message': 'x'}, 400), graph()]
        self.assertNotIn('ya_no_existe', acciones.llamar_red('facebook', FACEBOOK, publicacion(), 'eliminar'))

    def test_sin_configuracion_o_excepcion_no_lanza(self):
        self.parchear(mock.patch.object(pub, 'configuraciones', return_value={}))
        self.assertEqual(acciones.llamar_red('facebook', FACEBOOK, publicacion(), 'editar', 'x')['mensaje'],
                         acciones.SIN_CONEXION)
        pub.configuraciones.return_value = {12: base.configuracion(12)}
        self.parchear(mock.patch.object(pub, '_servicio', side_effect=RuntimeError('token-12')))
        resultado = acciones.llamar_red('facebook', FACEBOOK, publicacion(), 'editar', 'x')
        self.assertEqual(resultado, {'ok': False, 'mensaje': acciones.SIN_RESPUESTA.format(red='Facebook'),
                                     'codigo': 'RuntimeError'})


class LlamarOAuthTest(SimpleTestCase):
    def setUp(self):
        self.config = SimpleNamespace(access_token='ya29.t', cuenta_id='UCcanal', sesion_id=13)
        self.servicio = mock.Mock()
        self.estado = EstadoEnMemoria()
        for parche in (mock.patch.object(pub, 'configuraciones', return_value={13: self.config, 14: self.config}),
                       mock.patch.object(cuota, 'estado_compartido', self.estado),
                       mock.patch('whatsapp.cuentas_oauth.token_vigente'),
                       mock.patch('whatsapp.cuentas_oauth.modulo',
                                  return_value=SimpleNamespace(Servicio=lambda config: self.servicio))):
            parche.start()
            self.addCleanup(parche.stop)

    def test_youtube_y_linkedin_llaman_a_su_metodo(self):
        p = publicacion('youtube', id='abcdefghijk')
        self.assertTrue(acciones.llamar_red('youtube', YOUTUBE, p, 'editar', 'Desc', 'Título', descripcion=None)['ok'])
        self.servicio.editar_video.assert_called_once_with('abcdefghijk', 'Título', None)
        self.servicio.cambiar_privacidad.return_value = 'unlisted'
        self.assertEqual(acciones.llamar_red('youtube', YOUTUBE, p, 'ocultar')['anterior'], 'unlisted')
        acciones.llamar_red('youtube', YOUTUBE, p, 'mostrar', privacidad='unlisted')
        acciones.llamar_red('youtube', YOUTUBE, p, 'mostrar', privacidad='private')
        self.assertEqual(self.servicio.cambiar_privacidad.call_args_list,
                         [mock.call('abcdefghijk', 'private'), mock.call('abcdefghijk', 'unlisted'),
                          mock.call('abcdefghijk', 'public')])
        acciones.llamar_red('youtube', YOUTUBE, p, 'eliminar')
        self.servicio.eliminar_video.assert_called_once_with('abcdefghijk')
        contadores = {clave.split(':')[4]: valor for clave, valor in self.estado.datos.items() if ':dueno:1:' in clave}
        self.assertEqual(contadores, {'lectura': 4, 'videos.update': 3, 'videos.delete': 1})

    def test_la_reserva_del_dueno_se_devuelve_si_youtube_falla_o_no_escribe(self):
        p = publicacion('youtube', id='abcdefghijk')
        self.servicio.editar_video.side_effect = ErrorRed('YouTube no respondió.', estado=503)
        self.servicio.eliminar_video.side_effect = RuntimeError('caída')
        self.assertFalse(acciones.llamar_red('youtube', YOUTUBE, p, 'editar', 'd', 't')['ok'])
        self.assertFalse(acciones.llamar_red('youtube', YOUTUBE, p, 'eliminar')['ok'])
        self.servicio.cambiar_privacidad.return_value = 'private'
        self.assertTrue(acciones.llamar_red('youtube', YOUTUBE, p, 'ocultar')['ok'])
        contadores = {clave.split(':')[4]: valor for clave, valor in self.estado.datos.items() if ':dueno:1:' in clave}
        self.assertEqual(contadores, {'lectura': 1, 'videos.update': 0, 'videos.delete': 0})
        self.assertEqual((cuota.CAMBIOS_POR_DUENO, cuota.BORRADOS_POR_DUENO, cuota.LECTURAS_POR_DUENO), (20, 10, 150))
        urn = 'urn:li:share:7'
        acciones.llamar_red('linkedin', LINKEDIN, publicacion('linkedin', id=urn), 'editar', 'Nuevo')
        self.servicio.editar_publicacion.assert_called_once_with(urn, 'Nuevo')
        acciones.llamar_red('linkedin', LINKEDIN, publicacion('linkedin', id=urn), 'eliminar')
        self.servicio.eliminar_publicacion.assert_called_once_with(urn)

    def test_errores_con_el_permiso_y_la_cuota(self):
        p = publicacion('youtube', id='abcdefghijk')
        self.servicio.eliminar_video.side_effect = ErrorRed('YouTube no permitió la operación.', estado=403, motivo='forbidden')
        resultado = acciones.llamar_red('youtube', YOUTUBE, p, 'eliminar')
        self.assertIn('permiso youtube.force-ssl', resultado['mensaje'])
        self.assertEqual(resultado['codigo'], '403')
        self.servicio.editar_publicacion.side_effect = ErrorRed('x', estado=403)
        self.assertIn('w_organization_social', acciones.llamar_red('linkedin', LINKEDIN, publicacion('linkedin'), 'editar',
                                                                     'x')['mensaje'])
        self.servicio.eliminar_publicacion.side_effect = ErrorRed('x', estado=404)
        resultado = acciones.llamar_red('linkedin', LINKEDIN, publicacion('linkedin'), 'eliminar')
        self.assertEqual(resultado['mensaje'],
                         'La publicación ya no existe en LinkedIn: quizá se borró desde la app. Actualiza la lista.')
        self.assertTrue(resultado['ya_no_existe'])
        self.servicio.editar_publicacion.side_effect = ErrorRed('x', estado=404)
        self.assertNotIn('ya_no_existe', acciones.llamar_red('linkedin', LINKEDIN, publicacion('linkedin'), 'editar', 'x'))
        self.estado.datos[f'youtube:cuota:dueno:1:videos.delete:{cuota.dia_pacifico()}'] = 999
        self.servicio.eliminar_video.reset_mock()
        self.assertEqual(acciones.llamar_red('youtube', YOUTUBE, p, 'eliminar')['mensaje'],
                         cuota.TOPES_POR_DUENO['videos.delete'][2])
        self.servicio.eliminar_video.assert_not_called()
        self.servicio.editar_video.side_effect = cuota.CuotaAgotada(cuota.MENSAJE_AGOTADA)
        self.assertEqual(acciones.llamar_red('youtube', YOUTUBE, p, 'editar', 'd', 't'),
                         {'ok': False, 'mensaje': cuota.MENSAJE_AGOTADA, 'codigo': 'cuota'})


class ServicioYouTubeTest(SimpleTestCase):
    def setUp(self):
        mock.patch.object(cuota, 'estado_compartido', EstadoEnMemoria()).start()
        self.addCleanup(mock.patch.stopall)
        self.config = SimpleNamespace(access_token='ya29.token', datos={}, cuenta_id='UCcanal', sesion_id=4)
        self.video = {'id': 'abcdefghijk', 'snippet': {'channelId': 'UCcanal', 'title': 'Viejo', 'description': 'Antes',
                                                       'categoryId': '27', 'tags': ['a', 'b'], 'defaultLanguage': 'es'},
                      'status': {'privacyStatus': 'public', 'embeddable': False, 'license': 'creativeCommon',
                                 'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': True}}

    def red(self, **extra):
        rutas = {('GET', servicio_youtube.API + '/videos'): Respuesta(200, {'items': [self.video]}),
                 ('PUT', servicio_youtube.API + '/videos'): Respuesta(200, {'id': 'abcdefghijk'}),
                 ('DELETE', servicio_youtube.API + '/videos'): Respuesta(204)}
        rutas.update(extra)
        return Red(rutas)

    def test_editar_reenvia_lo_que_youtube_borraria(self):
        red = self.red()
        with mock.patch('requests.request', side_effect=red):
            servicio_youtube.ServicioYouTube(self.config).editar_video('abcdefghijk', 'Nuevo', 'Después')
        put = red.llamadas[1]
        self.assertIn('part=snippet', put['url'])
        self.assertEqual(put['json'], {'id': 'abcdefghijk', 'snippet': {
            'categoryId': '27', 'tags': ['a', 'b'], 'defaultLanguage': 'es', 'title': 'Nuevo', 'description': 'Después'}})
        self.assertEqual(cuota.uso()['usado'], 51)

    def test_sin_descripcion_nueva_reenvia_la_que_tiene_ahora(self):
        self.video['snippet']['description'] = 'La de ahora, con enlaces'
        red = self.red()
        with mock.patch('requests.request', side_effect=red):
            servicio_youtube.ServicioYouTube(self.config).editar_video('abcdefghijk', 'Nuevo')
        self.assertEqual(red.llamadas[1]['json']['snippet']['description'], 'La de ahora, con enlaces')

    def test_tope_diario_por_cuenta_de_cambios_y_borrados(self):
        for _ in range(cuota.DEFECTOS['YOUTUBE_CAMBIOS_POR_CUENTA']):
            cuota.reservar('videos.update', 4)
        with self.assertRaisesMessage(cuota.CuotaAgotada, cuota.MENSAJE_TOPE_CUENTA['videos.update']):
            cuota.reservar('videos.update', 4)
        cuota.reservar('videos.update', 5)
        for _ in range(cuota.DEFECTOS['YOUTUBE_BORRADOS_POR_CUENTA']):
            cuota.reservar('videos.delete', 4)
        with self.assertRaisesMessage(cuota.CuotaAgotada, cuota.MENSAJE_TOPE_CUENTA['videos.delete']):
            cuota.reservar('videos.delete', 4)

    def test_privacidad_conserva_el_estado_y_eliminar_cuesta_50(self):
        red = self.red()
        with mock.patch('requests.request', side_effect=red):
            servicio = servicio_youtube.ServicioYouTube(self.config)
            self.assertEqual(servicio.cambiar_privacidad('abcdefghijk', 'private'), 'public')
            servicio.eliminar_video('abcdefghijk')
        self.assertEqual(red.llamadas[1]['json']['status'], {
            'embeddable': False, 'license': 'creativeCommon', 'selfDeclaredMadeForKids': False,
            'containsSyntheticMedia': True, 'privacyStatus': 'private'})
        self.assertEqual((red.llamadas[2]['metodo'], red.llamadas[2]['url']),
                         ('DELETE', servicio_youtube.API + '/videos?id=abcdefghijk'))
        self.assertEqual(cuota.uso()['usado'], 101)
        self.assertNotIn('ya29', ''.join(llamada['url'] for llamada in red.llamadas))

    def test_ya_privado_no_escribe_y_programado_no_se_toca(self):
        self.video['status']['privacyStatus'] = 'private'
        red = self.red()
        with mock.patch('requests.request', side_effect=red):
            self.assertEqual(servicio_youtube.ServicioYouTube(self.config).cambiar_privacidad('abcdefghijk', 'private'),
                             'private')
        self.assertEqual([llamada['metodo'] for llamada in red.llamadas], ['GET'])
        self.assertEqual(cuota.uso()['usado'], 1)
        self.video['status']['publishAt'] = '2026-12-24T10:00:00Z'
        for destino in ('public', 'private'):
            with mock.patch('requests.request', side_effect=red), self.assertRaisesMessage(ErrorRed, servicio_youtube.PROGRAMADO):
                servicio_youtube.ServicioYouTube(self.config).cambiar_privacidad('abcdefghijk', destino)
        self.assertNotIn('PUT', [llamada['metodo'] for llamada in red.llamadas])
        self.assertEqual(servicio_youtube.publicacion(self.video)['publicar_en'], '2026-12-24T10:00:00Z')

    def test_tope_por_dueno_suma_todos_sus_canales(self):
        tope = cuota.TOPES_POR_DUENO['videos.update'][1]
        for n in range(tope):
            cuota.reservar_dueno('videos.update', 7)
        with self.assertRaisesMessage(cuota.CuotaAgotada, cuota.TOPES_POR_DUENO['videos.update'][2]):
            cuota.reservar_dueno('videos.update', 7)
        cuota.reservar_dueno('videos.update', 8)
        for _ in range(cuota.TOPES_POR_DUENO['lectura'][1]):
            cuota.reservar_dueno('lectura', 7)
        with self.assertRaisesMessage(cuota.CuotaAgotada, cuota.TOPES_POR_DUENO['lectura'][2]):
            cuota.reservar_dueno('lectura', 7)
        self.assertEqual(cuota.reservar_dueno('lectura', None), 0)

    def test_video_de_otro_canal_o_id_raro_no_se_toca(self):
        self.video['snippet']['channelId'] = 'UCotro'
        red = self.red()
        with mock.patch('requests.request', side_effect=red), self.assertRaises(ErrorRed) as error:
            servicio_youtube.ServicioYouTube(self.config).eliminar_video('abcdefghijk/../x')
        self.assertEqual(error.exception.motivo, 'video')
        with mock.patch('requests.request', side_effect=red), self.assertRaises(ErrorRed) as error:
            servicio_youtube.ServicioYouTube(self.config).editar_video('abcdefghijk', 'a', 'b')
        self.assertEqual(error.exception.estado, 404)
        self.assertEqual([llamada['metodo'] for llamada in red.llamadas], ['GET'])


class ServicioLinkedInTest(SimpleTestCase):
    def setUp(self):
        self.config = SimpleNamespace(access_token='AQVtoken', cuenta_id='urn:li:organization:1', sesion_id=9)

    def test_editar_y_eliminar_con_su_metodo_restli(self):
        api = 'https://api.linkedin.com/rest/posts/urn%3Ali%3Ashare%3A7'
        red = Red({('POST', api): Respuesta(204), ('DELETE', api): Respuesta(204)})
        with mock.patch('requests.request', side_effect=red):
            servicio = servicio_linkedin.ServicioLinkedIn(self.config)
            servicio.editar_publicacion('urn:li:share:7', 'Hola (mundo) #ventas')
            servicio.eliminar_publicacion('urn:li:share:7')
        editar, borrar = red.llamadas
        self.assertEqual(editar['headers']['X-RestLi-Method'], 'PARTIAL_UPDATE')
        self.assertEqual(editar['json'], {'patch': {'$set': {'commentary': 'Hola \\(mundo\\) \\#ventas'}}})
        self.assertEqual(borrar['headers']['X-RestLi-Method'], 'DELETE')
        with self.assertRaises(ErrorRed):
            servicio_linkedin.ServicioLinkedIn(self.config).eliminar_publicacion('urn:li:organization:1')

    def test_texto_actual(self):
        api = 'https://api.linkedin.com/rest/posts/urn%3Ali%3Ashare%3A7'
        red = Red({('GET', api): Respuesta(200, {'commentary': 'Hola \\(mundo\\)'})})
        with mock.patch('requests.request', side_effect=red):
            self.assertEqual(servicio_linkedin.ServicioLinkedIn(self.config).texto_actual('urn:li:share:7'), 'Hola \\(mundo\\)')


class CrmTest(base.SinBaseDeDatos):
    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(acciones, 'estado_compartido', self.redis))
        self.objetos = self.parchear(mock.patch.object(PublicacionImportada, 'objects'))
        self.fila = mock.Mock(pk=77, oculta=False, privacidad_anterior='')
        self.objetos.get_or_create.return_value = (self.fila, True)
        self.objetos.filter.return_value.values_list.return_value.first.return_value = 77
        self.parchear(mock.patch.object(acciones, '_pieza_unica', return_value=None))
        self.request = SimpleNamespace(user=Usuario(base.DUENO))
        self.request.user.username = 'ana'
        clave = pub.clave_cache('facebook', FACEBOOK)
        self.redis.set(clave, {'publicaciones': [{'id': '123_456', 'caption': 'Hola mundo'}, {'id': 'otra'}], 'en': 1})
        self.clave = clave

    def test_editar_actualiza_historial_pieza_y_cache(self):
        pieza = mock.Mock(texto='Hola mundo')
        acciones._pieza_unica.return_value = pieza
        cambios = acciones.actualizar_crm(self.request, FACEBOOK, 'facebook', publicacion(), 'editar', 'Nuevo')
        self.assertEqual(cambios, {'texto': 'Nuevo', 'fila': 77})
        self.assertEqual(self.objetos.filter.call_args_list[0], mock.call(sesion_id=12, red='facebook',
                                                                          publicacion_id='123_456'))
        self.assertEqual(self.objetos.filter.return_value.update.call_args.kwargs['texto'], 'Nuevo')
        self.assertEqual(pieza.texto, 'Nuevo')
        pieza.save.assert_called_once_with(request=self.request)
        self.assertEqual(self.redis.get(self.clave)['publicaciones'][0]['caption'], 'Nuevo')
        self.assertEqual(self.redis.ttl[self.clave], pub.TTL_CACHE)

    def test_eliminar_marca_sin_borrar_y_quita_de_la_cache(self):
        cambios = acciones.actualizar_crm(self.request, FACEBOOK, 'facebook', publicacion(), 'eliminar')
        self.assertTrue(cambios['eliminada'])
        self.assertEqual(cambios['eliminada_por'], 'Ana Pérez')
        self.assertIs(self.fila.eliminada_por, self.request.user)
        self.fila.save.assert_called_once_with(request=self.request)
        self.fila.delete.assert_not_called()
        self.assertEqual(self.objetos.get_or_create.call_args.kwargs['defaults']['tipo'], 'publicacion')
        self.assertEqual([p['id'] for p in self.redis.get(self.clave)['publicaciones']], ['otra'])

    def test_ocultar_y_mostrar_quedan_marcados(self):
        self.assertEqual(acciones.actualizar_crm(self.request, FACEBOOK, 'facebook', publicacion(), 'ocultar'),
                         {'oculta': True, 'privacidad_anterior': '', 'fila': 77})
        self.assertEqual(acciones.actualizar_crm(self.request, FACEBOOK, 'facebook', publicacion(), 'mostrar'),
                         {'oculta': False, 'privacidad_anterior': '', 'fila': 77})

    def test_youtube_guarda_la_privacidad_anterior_y_la_etiqueta_la_nombra(self):
        cambios = acciones.actualizar_crm(self.request, YOUTUBE, 'youtube', publicacion('youtube'), 'ocultar',
                                          anterior='unlisted')
        self.assertEqual(cambios['privacidad_anterior'], 'unlisted')
        acciones.actualizar_crm(self.request, YOUTUBE, 'youtube', publicacion('youtube'), 'ocultar', anterior='private')
        self.assertEqual(self.fila.privacidad_anterior, 'unlisted')
        mostrar = acciones.acciones_de(publicacion('youtube', oculta=True, privacidad_anterior='unlisted'))[1]
        self.assertEqual((mostrar['accion'], mostrar['nombre']), ('mostrar', 'Volver a no listado'))

    def test_mostrar_en_youtube_restaura_limpia_y_pone_la_privacidad_real_en_la_cache(self):
        clave = pub.clave_cache('youtube', YOUTUBE)
        self.redis.set(clave, {'publicaciones': [{'id': '123_456', 'privacidad': 'private'}]})
        self.fila.privacidad_anterior = 'unlisted'
        cambios = acciones.actualizar_crm(self.request, YOUTUBE, 'youtube', publicacion('youtube'), 'mostrar')
        self.assertEqual(cambios['privacidad_anterior'], '')
        self.assertEqual(self.redis.get(clave)['publicaciones'][0]['privacidad'], 'unlisted')

    def test_ya_no_estaba_queda_con_su_nota(self):
        cambios = acciones.actualizar_crm(self.request, FACEBOOK, 'facebook', publicacion(), 'eliminar',
                                          nota=acciones.YA_NO_ESTABA)
        self.assertEqual(self.fila.eliminada_nota, 'ya no estaba en la red')
        self.assertEqual(cambios['eliminada_nota'], 'ya no estaba en la red')

    def test_fila_nueva_de_youtube_sin_texto_para_que_el_colector_lo_complete(self):
        acciones.fila_local(YOUTUBE, 'youtube', publicacion('youtube', texto='Solo el título'))
        self.assertEqual(self.objetos.get_or_create.call_args.kwargs['defaults']['texto'], '')
        acciones.fila_local(FACEBOOK, 'facebook', publicacion())
        self.assertEqual(self.objetos.get_or_create.call_args.kwargs['defaults']['texto'], 'Hola mundo')

    def test_tipo_de_la_fila_nueva_como_el_historial(self):
        self.assertEqual(acciones._tipo_importada('instagram', publicacion(
            'instagram', cruda={'media_type': 'VIDEO', 'media_product_type': 'REELS'})), 'reels:video')
        self.assertEqual(acciones._tipo_importada('youtube', publicacion('youtube', tipo='short')), 'short')
        self.assertEqual(acciones._tipo_importada('linkedin', publicacion('linkedin', cruda={'media_type': 'TEXT'})), 'text')

    def test_registro_con_quien_que_y_respuesta_sin_tokens(self):
        with mock.patch('core.funciones.log') as log:
            acciones.registrar(self.request, FACEBOOK, 'facebook', publicacion(), 'eliminar',
                               {'ok': True, 'codigo': '200', 'mensaje': ''}, objeto=77)
            acciones.registrar(self.request, FACEBOOK, 'facebook', publicacion(), 'editar',
                               {'ok': False, 'codigo': '200', 'mensaje': 'Falta el permiso pages_manage_posts.'})
        primero, segundo = log.call_args_list
        self.assertEqual(primero.args[0], 'Publicaciones: ana eliminó la publicación 123_456 de Facebook (cuenta 12). '
                                          'Facebook respondió bien (código 200)')
        self.assertEqual((primero.args[2], primero.kwargs['obj']), ('del', 77))
        self.assertIn('lo rechazó (código 200): Falta el permiso pages_manage_posts.', segundo.args[0])
        self.assertEqual(segundo.args[2], 'change')


class CampanasTest(base.SinBaseDeDatos):
    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(campanas, 'estado_compartido', self.redis))
        self.sesion = SimpleNamespace(pk=50, config_meta=SimpleNamespace(ad_account_id='777', ads_access_token='ads-token',
                                                                          access_token=''))
        self.parchear(mock.patch('whatsapp.cuentas_publicitarias.cuentas_whatsapp', return_value=[self.sesion]))
        self.parchear(mock.patch.object(campanas, 'gastos', return_value={'a1': (Decimal('25.5'), 'USD')}))
        self.paginas = [{'data': [
            {'id': 'a1', 'name': 'Anuncio 1', 'effective_status': 'ACTIVE',
             'campaign': {'id': 'c1', 'name': 'Navidad', 'effective_status': 'ACTIVE'},
             'creative': {'effective_object_story_id': '123_456', 'effective_instagram_media_id': 'ig-9'}},
            {'id': 'a2', 'name': 'Anuncio 2', 'effective_status': 'PAUSED',
             'campaign': {'id': 'c2', 'name': 'Verano', 'effective_status': 'PAUSED'},
             'creative': {'object_story_id': '123_456'}},
            {'id': 'a3', 'name': 'Otro', 'effective_status': 'ACTIVE', 'campaign': {'id': 'c3', 'name': 'Ajena'},
             'creative': {'effective_object_story_id': '123_999'}},
        ], 'paging': {'cursors': {'after': 'X'}, 'next': 'https://graph'}}, {'data': [], 'paging': {}}]
        self.pedidos = []

        def get(servicio, ruta, parametros):
            self.pedidos.append((ruta, dict(parametros), servicio.token))
            return self.paginas.pop(0)

        self.parchear(mock.patch('whatsapp.services_ads.MetaAdsService._get', autospec=True, side_effect=get))

    def test_facebook_por_historia_activas_primero_y_cache(self):
        datos = campanas.de_publicacion(FACEBOOK, 'facebook', publicacion(), ('/whatsapp/campanas/resultados-pauta/',))
        self.assertEqual([(c['nombre'], c['estado'], c['activa'], c['gasto_texto']) for c in datos['campanas']],
                         [('Navidad', 'Activa', True, '25.50 USD'), ('Verano', 'Pausada', False, '')])
        self.assertEqual([c['nombre'] for c in datos['activas']], ['Navidad'])
        self.assertEqual(datos['campanas'][0]['url'], '/whatsapp/campanas/resultados-pauta/?cuenta_publicitaria=act_777')
        ruta, parametros, token = self.pedidos[0]
        self.assertEqual((ruta, token), ('act_777/ads', 'ads-token'))
        self.assertIn('creative{effective_object_story_id,object_story_id,effective_instagram_media_id,'
                      'source_instagram_media_id}', parametros['fields'])
        self.assertEqual(self.pedidos[1][1]['after'], 'X')
        self.assertFalse(datos['incompleto'])
        self.assertEqual(self.redis.ttl['publicaciones_acciones:anuncios:50:act_777'], campanas.TTL)
        guardado = self.redis.get('publicaciones_acciones:anuncios:50:act_777')
        self.assertNotIn('ads-token', json.dumps(guardado))
        campanas.de_publicacion(FACEBOOK, 'facebook', publicacion(), ())
        self.assertEqual(len(self.pedidos), 2)
        self.assertEqual(campanas.gastos.call_args.args[1], {'a1', 'a2'})

    def test_mas_paginas_que_el_tope_o_fallo_a_la_mitad_queda_incompleto(self):
        pagina = lambda n: {'data': [{'id': f'x{n}', 'creative': {}}], 'paging': {'cursors': {'after': str(n)}, 'next': 'https://g'}}
        self.paginas[:] = [pagina(n) for n in range(campanas.MAX_PAGINAS)]
        datos = campanas.de_publicacion(FACEBOOK, 'facebook', publicacion(), ())
        self.assertTrue(datos['incompleto'])
        self.assertEqual(datos['avisos'], ['act_777: ' + campanas.INCOMPLETO.format(n=campanas.MAX_PAGINAS)])
        self.assertEqual(self.redis.ttl['publicaciones_acciones:anuncios:50:act_777'], campanas.TTL_ERROR)
        self.redis.datos.clear()
        self.paginas[:] = [pagina(0), {'error': True, 'codigo': 1, 'message': 'x'}]
        self.assertTrue(campanas.de_publicacion(FACEBOOK, 'facebook', publicacion(), ())['incompleto'])
        html = render_to_string('whatsapp/publicaciones/_acciones_campanas.html', {
            'campanas': [], 'activas': [], 'avisos': ['act_777: x'], 'incompleto': True})
        self.assertNotIn('Ninguna campaña pagada', html)
        self.assertIn('No pudimos revisar si alguna campaña la usa', html)

    def test_instagram_por_su_media_y_sin_enlace_si_el_rol_no_abre_resultados(self):
        datos = campanas.de_publicacion(INSTAGRAM, 'instagram', publicacion('instagram', id='ig-9', id_comentarios='ig-9'), ())
        self.assertEqual([c['nombre'] for c in datos['campanas']], ['Navidad'])
        self.assertEqual(datos['campanas'][0]['url'], '')

    def test_sin_cuenta_error_de_meta_y_redes_sin_anuncios(self):
        self.paginas[:] = [{'error': True, 'codigo': 200, 'message': 'raw ads-token'}]
        datos = campanas.de_publicacion(FACEBOOK, 'facebook', publicacion(), ())
        self.assertEqual(datos['avisos'], ['act_777: La cuenta publicitaria no dio permiso para leer sus anuncios '
                                           '(ads_read): vuelve a conectarla.'])
        self.assertEqual(self.redis.ttl['publicaciones_acciones:anuncios:50:act_777'], campanas.TTL_ERROR)
        from whatsapp import cuentas_publicitarias
        cuentas_publicitarias.cuentas_whatsapp.return_value = []
        self.assertEqual(campanas.de_publicacion(FACEBOOK, 'facebook', publicacion(), ())['sin_cuenta'], campanas.SIN_CUENTA)
        self.assertIn('LinkedIn no tiene anuncios', campanas.de_publicacion(LINKEDIN, 'linkedin', publicacion('linkedin'),
                                                                           ())['no_aplica'])


class VistaTest(base.SinBaseDeDatos):
    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(bandeja, 'rutas_del_usuario', return_value=base.RUTAS_PUBLICACIONES))
        self.parchear(mock.patch.object(bandeja, 'secure_module', lambda vista_: vista_))
        self.parchear(mock.patch('seguridad.perfiles.respuesta_por_perfil', return_value=None))
        self.cuenta = self.parchear(mock.patch.object(cifras, 'cuenta_visible', return_value=FACEBOOK))
        self.p = publicacion()
        self.buscar = self.parchear(mock.patch.object(acciones, 'buscar', side_effect=lambda *a: dict(self.p)))
        self.parchear(mock.patch.object(acciones, 'anotar', side_effect=lambda lista: [
            p.update(oculta=p.get('oculta', False), eliminada=False, acciones=acciones.acciones_de(p),
                     con_campanas=True, eliminada_texto='') for p in lista]))
        self.administra = self.parchear(mock.patch('whatsapp.cuentas_oauth.puede_administrar', return_value=True))
        self.llamar = self.parchear(mock.patch.object(acciones, 'llamar_red', return_value={'ok': True, 'mensaje': '',
                                                                                             'codigo': '200'}))
        self.crm = self.parchear(mock.patch.object(acciones, 'actualizar_crm', return_value={'texto': 'Nuevo', 'fila': 77}))
        self.registrar = self.parchear(mock.patch.object(acciones, 'registrar'))
        self.parchear(mock.patch.object(acciones, 'estado_compartido', self.redis))
        self.fresco = self.parchear(mock.patch.object(acciones, 'texto_fresco', return_value={
            'ok': True, 'titulo': '', 'texto': 'Hola mundo', 'menciones': False, 'motivo': ''}))
        self.ajena = self.parchear(mock.patch.object(acciones, 'pagina_ajena', return_value=False))
        self.parchear(mock.patch.object(acciones, 'id_fila', return_value=77))
        self.usuario = Usuario(base.DUENO)
        self.huella = acciones.huella('Hola mundo')

    def post(self, **datos):
        request = self.fabrica.post(acciones.URL, data={'cuenta': '12', 'publicacion': '123_456', **datos})
        request.user, request.session = self.usuario, {}
        request._dont_enforce_csrf_checks = True
        respuesta = vista.accionesPublicacionView(request)
        return respuesta.status_code, json.loads(respuesta.content)

    def test_editar_llama_a_la_red_pone_al_dia_y_registra(self):
        estado, datos = self.post(action='editar', texto='Nuevo', huella_texto=self.huella)
        self.assertEqual(estado, 200)
        self.assertEqual(datos['message'], 'Listo: el texto se cambió en Facebook.')
        self.assertEqual(datos['publicacion']['texto'], 'Nuevo')
        self.assertEqual(self.llamar.call_args.args[3:], ('editar', 'Nuevo', ''))
        self.assertEqual(self.llamar.call_args.kwargs['descripcion'], 'Nuevo')
        self.crm.assert_called_once()
        self.registrar.assert_called_once()
        self.assertEqual(self.registrar.call_args.kwargs['objeto'], 77)
        self.assertEqual(self.redis.datos, {})

    def test_publicacion_de_otra_pagina_no_llama_a_la_red(self):
        self.ajena.return_value = True
        self.assertEqual(self.post(action='eliminar'), (409, {'error': True, 'message': acciones.OTRA_PAGINA}))
        self.llamar.assert_not_called()
        self.crm.assert_not_called()

    def test_el_candado_de_otra_peticion_no_se_borra(self):
        clave = f'{vista.CANDADO}:12:123_456'

        def otra_peticion_toma_el_candado(*a, **k):
            self.redis.set(clave, 'de-otra-peticion')
            return {'ok': True, 'mensaje': '', 'codigo': '200'}

        self.llamar.side_effect = otra_peticion_toma_el_candado
        self.assertEqual(self.post(action='eliminar')[0], 200)
        self.assertEqual(self.redis.get(clave), 'de-otra-peticion')
        self.assertEqual(acciones.CANDADO_SEG, 120)

    def test_una_accion_a_la_vez_por_publicacion(self):
        self.redis.set(f'{vista.CANDADO}:12:123_456', 1)
        self.assertEqual(self.post(action='eliminar'), (409, {'error': True, 'message': acciones.EN_CURSO}))
        self.llamar.assert_not_called()
        self.redis.delete(f'{vista.CANDADO}:12:123_456')
        self.llamar.side_effect = lambda *a, **k: self.assertIn(f'{vista.CANDADO}:12:123_456', self.redis.datos) or {
            'ok': True, 'mensaje': '', 'codigo': '200'}
        self.assertEqual(self.post(action='eliminar')[0], 200)
        self.assertNotIn(f'{vista.CANDADO}:12:123_456', self.redis.datos)

    def test_crm_falla_despues_de_la_red_registra_y_avisa(self):
        orden = []
        self.registrar.side_effect = lambda *a, **k: orden.append('registrar')

        def falla(*a, **k):
            orden.append('crm')
            raise RuntimeError('base caída')

        self.crm.side_effect = falla
        estado, datos = self.post(action='eliminar')
        self.assertEqual(estado, 200)
        self.assertEqual(orden, ['registrar', 'crm'])
        self.assertEqual(datos['aviso'], acciones.CRM_PENDIENTE.format(red='Facebook'))
        self.assertTrue(datos['publicacion']['eliminada'])

    def test_ya_no_existe_marca_eliminada_con_nota(self):
        self.llamar.return_value = {'ok': False, 'ya_no_existe': True, 'codigo': '100',
                                    'mensaje': 'La publicación ya no existe en Facebook.'}
        self.crm.return_value = {'eliminada': True, 'eliminada_nota': acciones.YA_NO_ESTABA, 'fila': 77}
        estado, datos = self.post(action='eliminar')
        self.assertEqual((estado, datos['message']), (200, 'Ya no estaba en Facebook: quedó marcada como eliminada en el CRM.'))
        self.assertEqual(self.crm.call_args.kwargs['nota'], 'ya no estaba en la red')
        self.assertTrue(datos['publicacion']['eliminada_texto'].endswith('(ya no estaba en la red)'))
        self.registrar.assert_called_once()

    def test_editar_sin_huella_o_con_cambio_en_la_red_no_llama(self):
        self.assertEqual(self.post(action='editar', texto='Nuevo'), (400, {'error': True, 'message': acciones.VOLVER_A_ABRIR}))
        self.fresco.return_value = {**self.fresco.return_value, 'texto': 'Lo cambiaron'}
        self.assertEqual(self.post(action='editar', texto='Nuevo', huella_texto=self.huella)[0], 409)
        self.llamar.assert_not_called()

    def test_la_red_rechaza_registra_y_no_toca_el_crm(self):
        self.llamar.return_value = {'ok': False, 'mensaje': 'A esta cuenta le falta el permiso pages_manage_posts.',
                                    'codigo': '200'}
        estado, datos = self.post(action='eliminar')
        self.assertEqual((estado, datos['message']), (502, 'A esta cuenta le falta el permiso pages_manage_posts.'))
        self.crm.assert_not_called()
        self.registrar.assert_called_once()

    def test_guardas_cuenta_permiso_accion_y_estado(self):
        self.cuenta.return_value = None
        self.assertEqual(self.post(action='eliminar'), (404, {'error': True, 'message': 'Publicación no encontrada.'}))
        self.cuenta.return_value = FACEBOOK
        self.assertEqual(self.post(action='borrar_todo')[0], 400)
        self.administra.return_value = False
        self.assertEqual(self.post(action='eliminar'), (403, {'error': True, 'message': acciones.SIN_PERMISO_CUENTA}))
        self.administra.return_value = True
        self.p = publicacion('instagram')
        estado, datos = self.post(action='editar', texto='x', huella_texto=self.huella)
        self.assertEqual((estado, datos['message']), (409, acciones.REGLAS['instagram']['editar']['razon']))
        self.p = publicacion(oculta=True)
        self.assertEqual(self.post(action='ocultar'), (409, {'error': True, 'message': 'La publicación ya está oculta.'}))
        self.assertEqual(self.post(action='mostrar')[0], 200)
        self.p = publicacion()
        self.assertEqual(self.post(action='editar', texto='Hola mundo', huella_texto=self.huella),
                         (400, {'error': True, 'message': acciones.SIN_CAMBIOS}))
        self.buscar.side_effect = lambda *a: None
        self.assertEqual(self.post(action='eliminar')[0], 404)
        self.llamar.assert_called_once()

    def test_pasa_por_la_guardia_de_la_llave_de_su_red(self):
        with mock.patch.object(bandeja, 'con_guardia', return_value=HttpResponse('ok')) as guardia:
            request = self.peticion(acciones.URL, self.usuario, cuenta='12', publicacion='123_456')
            vista.accionesPublicacionView(request)
        self.assertEqual(guardia.call_args.args[1:], ('/publicaciones/facebook/', vista._mostrar))

    def test_get_dibuja_la_ventana_y_el_bloque_de_campanas(self):
        self.parchear(mock.patch.object(acciones, 'detalle', side_effect=lambda u, c, r, p: {
            'p': {**p, 'oculta': False, 'eliminada': False}, 'acciones': {
                'editar': acciones.acciones_de(p)[0], 'ocultar': acciones.acciones_de(p)[1],
                'eliminar': acciones.acciones_de(p)[2]},
            'texto_editable': p['texto'], 'largo': 63206, 'que_pasara': acciones.que_pasara('facebook', p)}))
        respuesta = vista.accionesPublicacionView(self.peticion(acciones.URL, self.usuario, cuenta='12',
                                                                publicacion='123_456', panel='eliminar'))
        html = respuesta.content.decode()
        self.assertIn('data-pa-panel="eliminar"', html)
        self.assertIn('Esto es lo que pasará', html)
        self.assertIn('Se borra de Facebook y nadie más podrá verla. No se puede deshacer.', html)
        self.assertIn('data-pa-espera-campanas', html)
        self.assertIn('data-pa-panel-inicial="eliminar"', html)
        self.parchear(mock.patch.object(campanas, 'de_publicacion', return_value={
            'aplica': True, 'campanas': [{'nombre': 'Navidad', 'cuenta_publicitaria': 'act_1', 'estado': 'Activa',
                                          'activa': True, 'anuncios': [1], 'gasto_texto': '25.50 USD', 'url': '/x'}],
            'activas': [{'nombre': 'Navidad'}], 'avisos': []}))
        html = vista.accionesPublicacionView(self.peticion(acciones.URL, self.usuario, cuenta='12', publicacion='123_456',
                                                           action='campanas')).content.decode()
        self.assertIn('data-pa-activas="1"', html)
        self.assertIn('Una campaña activa usa esta publicación', html)
        self.assertIn('25.50 USD', html)


class PlantillasTest(SimpleTestCase):
    def test_tarjeta_con_menu_de_acciones_y_razones(self):
        p = publicacion('instagram', id='ig-1', cuenta_id=11, segmento='publicaciones', comentarios_crm=0,
                        comentarios_nuevos=0, url_ventana='', url_comentarios='', url_reglas='', url_asistente='',
                        url_respuestas='', fecha_dia='', grupo_dia='', vistas=None, oculta=True, eliminada=False)
        p['acciones'] = acciones.acciones_de(p)
        p['con_campanas'] = True
        html = render_to_string('whatsapp/publicaciones/_tarjeta.html', {'p': p})
        self.assertIn('data-pa-cuenta="11" data-pa-publicacion="ig-1"', html)
        self.assertIn('Instagram no permite editar el pie por API; edítalo en la app de Instagram.', html)
        self.assertIn('data-pa-abrir="campanas"', html)
        self.assertIn('data-pa="marca"', html)
        sin = render_to_string('whatsapp/publicaciones/_tarjeta.html', {'p': {**p, 'acciones': [], 'con_campanas': False}})
        self.assertNotIn('data-pa-', sin)

    def test_reglas_de_la_casa(self):
        for ruta in ('whatsapp/templates/whatsapp/publicaciones/_acciones.html',
                     'whatsapp/templates/whatsapp/publicaciones/_acciones_ventana.html',
                     'whatsapp/templates/whatsapp/publicaciones/_acciones_campanas.html',
                     'static/js/whatsapp/acciones_publicacion.js', 'static/css/whatsapp/acciones_publicacion.css'):
            texto = base.leer(ruta)
            with self.subTest(ruta=ruta):
                self.assertNotIn('<style', texto)
                self.assertNotIn('style="', texto)
                self.assertNotIn('{% static', texto)
                self.assertNotIn('outline-', texto)
                self.assertIsNone(re.search(r'<!--|\{#|/\*|(?<![:\'"])//', texto))
                self.assertNotIn('vos ', texto)
        listado = base.leer('whatsapp/templates/whatsapp/publicaciones/listado.html')
        self.assertIn('/static/css/whatsapp/acciones_publicacion.css?v1.0', listado)
        self.assertIn("{% include 'whatsapp/publicaciones/_acciones_ventana.html' %}", listado)
        self.assertIn('/static/js/whatsapp/acciones_publicacion.js?v1.0',
                      base.leer('whatsapp/templates/whatsapp/publicaciones/_acciones_ventana.html'))
        urls = base.leer('fastchatdj/urls.py')
        self.assertIn("path('publicaciones/acciones/', accionesPublicacionView),", urls)
        self.assertLess(urls.index("path('publicaciones/acciones/'"), urls.index('publicacionesUnificadasView),'))

    def test_migracion_a_mano_solo_agrega_campos(self):
        migracion = base.leer('whatsapp/migrations/0090_publicacion_acciones.py')
        self.assertIn("('whatsapp', '0089_historial_publicaciones')", migracion)
        self.assertEqual(migracion.count('migrations.AddField('), 5)
        self.assertNotIn('RemoveField', migracion)
        campos = {campo.name for campo in PublicacionImportada._meta.get_fields()}
        self.assertTrue({'oculta', 'eliminada_en', 'eliminada_por', 'eliminada_nota', 'privacidad_anterior'} <= campos)


class DePuntaAPuntaTest(TestCase):
    """La ruta real con la base en memoria: sesión, `secure_module`, CSRF, `cuenta_visible`, `buscar`, `actualizar_crm` y
    LogEntry reales; solo la red (lista en vivo, lectura del texto y la acción) está simulada."""

    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from autenticacion.models import Usuario as UsuarioModelo
        from seguridad.models import GroupModulo, Modulo
        from whatsapp.models import ConfigMessenger, SesionWhatsApp
        grupo = Group.objects.create(name='Clientes acciones')
        rol = GroupModulo.objects.get_or_create(group=grupo)[0]
        for orden, ruta in enumerate(('/publicaciones/', '/facebook/publicaciones/')):
            rol.modulos.add(Modulo.objects.create(url=ruta, nombre=ruta, orden=orden))
        cls.dueno = UsuarioModelo.objects.create_user(username='duena.acciones', password='x', is_staff=True)
        cls.intruso = UsuarioModelo.objects.create_user(username='otro.acciones', password='x', is_staff=True)
        for usuario in (cls.dueno, cls.intruso):
            usuario.groups.add(grupo)
        cls.cuenta = SesionWhatsApp.objects.create(nombre='Página de la dueña', proveedor='messenger', estado='conectado',
                                                   usuario=cls.dueno, session_id='messenger-acciones')
        ConfigMessenger.objects.create(sesion=cls.cuenta, page_id='555', page_name='Página', access_token='T',
                                       webhook_verify_token='v')
        cls.fila = PublicacionImportada.objects.create(sesion=cls.cuenta, red='facebook', publicacion_id='555_1',
                                                       tipo='publicacion', texto='Hola mundo')

    def setUp(self):
        memoria = EstadoEnMemoria()
        for parche in (mock.patch.object(pub, 'estado_compartido', memoria),
                       mock.patch.object(acciones, 'estado_compartido', memoria),
                       mock.patch.object(pub, 'publicaciones_en_vivo', return_value={}),
                       mock.patch.object(acciones, 'texto_fresco', return_value={
                           'ok': True, 'titulo': '', 'texto': 'Hola mundo', 'menciones': False, 'motivo': ''})):
            parche.start()
            self.addCleanup(parche.stop)
        self.llamar = mock.patch.object(acciones, 'llamar_red', return_value={'ok': True, 'mensaje': '', 'codigo': '200'})
        self.llamar.start()
        self.addCleanup(self.llamar.stop)

    def cliente(self, usuario):
        from django.test import Client
        cliente = Client(enforce_csrf_checks=True, SERVER_NAME='127.0.0.1')
        cliente.force_login(usuario)
        return cliente

    def datos(self, **extra):
        return {'cuenta': self.cuenta.pk, 'publicacion': '555_1', **extra}

    def token(self, cliente):
        respuesta = cliente.get(acciones.URL, self.datos())
        self.assertEqual(respuesta.status_code, 200)
        return cliente.cookies['csrftoken'].value

    def test_la_cuenta_de_otro_da_404_sin_tocar_la_red(self):
        cliente = self.cliente(self.intruso)
        self.assertEqual(cliente.get(acciones.URL, self.datos()).status_code, 404)
        token = cliente.cookies['csrftoken'].value if 'csrftoken' in cliente.cookies else self.token(self.cliente(self.dueno))
        cliente.cookies['csrftoken'] = token
        respuesta = cliente.post(acciones.URL, self.datos(action='eliminar', csrfmiddlewaretoken=token))
        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(json.loads(respuesta.content)['message'], 'Publicación no encontrada.')
        acciones.llamar_red.assert_not_called()
        self.fila.refresh_from_db()
        self.assertIsNone(self.fila.eliminada_en)

    def test_sin_csrf_no_pasa_y_con_csrf_elimina_marca_y_registra(self):
        from django.contrib.admin.models import DELETION, LogEntry
        cliente = self.cliente(self.dueno)
        self.assertEqual(cliente.post(acciones.URL, self.datos(action='eliminar')).status_code, 403)
        acciones.llamar_red.assert_not_called()
        token = self.token(cliente)
        respuesta = cliente.post(acciones.URL, self.datos(action='eliminar', csrfmiddlewaretoken=token))
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.fila.refresh_from_db()
        self.assertIsNotNone(self.fila.eliminada_en)
        self.assertEqual(self.fila.eliminada_por_id, self.dueno.pk)
        registro = LogEntry.objects.get(user=self.dueno)
        self.assertEqual(registro.action_flag, DELETION)
        self.assertEqual(registro.object_id, str(self.fila.pk))
        self.assertIn('eliminó la publicación 555_1 de Facebook', registro.change_message)

    def test_publicacion_de_la_pagina_anterior_no_se_toca(self):
        anterior = PublicacionImportada.objects.create(sesion=self.cuenta, red='facebook', publicacion_id='444_9',
                                                       tipo='publicacion', texto='De la página anterior')
        cliente = self.cliente(self.dueno)
        token = self.token(cliente)
        respuesta = cliente.post(acciones.URL, {'cuenta': self.cuenta.pk, 'publicacion': '444_9', 'action': 'eliminar',
                                                'csrfmiddlewaretoken': token})
        self.assertEqual((respuesta.status_code, json.loads(respuesta.content)['message']), (409, acciones.OTRA_PAGINA))
        acciones.llamar_red.assert_not_called()
        anterior.refresh_from_db()
        self.assertIsNone(anterior.eliminada_en)

    def test_ya_no_existe_queda_marcada_con_nota(self):
        acciones.llamar_red.return_value = {'ok': False, 'ya_no_existe': True, 'codigo': '404',
                                            'mensaje': 'La publicación ya no existe en Facebook.'}
        cliente = self.cliente(self.dueno)
        token = self.token(cliente)
        respuesta = cliente.post(acciones.URL, self.datos(action='eliminar', csrfmiddlewaretoken=token))
        self.assertEqual(respuesta.status_code, 200)
        self.fila.refresh_from_db()
        self.assertEqual(self.fila.eliminada_nota, 'ya no estaba en la red')
        self.assertIn('(ya no estaba en la red)', json.loads(respuesta.content)['publicacion']['eliminada_texto'])
