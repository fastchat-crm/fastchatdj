"""Pruebas de las publicaciones unificadas (`whatsapp/publicaciones_unificadas.py` y
`whatsapp/view_publicaciones_unificadas.py`) sin base de datos ni red: cuentas y servicios de Graph
simulados, Redis sustituido por un diccionario, consultas sustituidas y una guardia que hace fallar la
prueba si algo abre la base. Con el Python del proyecto, desde la raíz del árbol:

    set -a && . /etc/fastchatdj.env && set +a && DJANGO_SETTINGS_MODULE=previa_settings \\
    PYTHONPATH=/home/fastchat/staging_diseno/previa /home/fastchat/fastchatdj/venv/bin/python \\
    /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_publicaciones_unificadas
"""
import os
import re
import threading
import time
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

from django.contrib.auth.models import AnonymousUser
from django.db.backends.base.base import BaseDatabaseWrapper
from django.db.models.query import QuerySet
from django.http import HttpResponse
from django.test import RequestFactory

from autenticacion.models import Usuario as UsuarioModelo
from whatsapp import bandeja
from whatsapp import publicaciones_unificadas as pub
from whatsapp import view_publicaciones_unificadas as vista
from whatsapp.reglas_publicacion import url_de_publicacion
from whatsapp.models import (ComentarioSocial, HistoriaSocial, MetricaPublicacionDia, PublicacionImportada, ReglaComentario,
                             SesionWhatsApp)

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DUENO, SUPERVISOR, OTRO_EQUIPO = 1, 2, 5
RUTAS_PUBLICACIONES = ('/instagram/publicaciones/', '/facebook/publicaciones/', '/publicaciones/')
SOLO_FACEBOOK = ('/facebook/publicaciones/', '/publicaciones/', '/facebook/comentarios/', '/instagram/comentarios/')


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def _luminancia(color):
    valores = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lineal = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in valores]
    return 0.2126 * lineal[0] + 0.7152 * lineal[1] + 0.0722 * lineal[2]


def contraste(texto, fondo):
    claro, oscuro = sorted((_luminancia(texto), _luminancia(fondo)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


class Usuario:
    def __init__(self, pk, is_superuser=False, is_staff=True):
        self.pk = self.id = pk
        self.is_superuser = is_superuser
        self.is_staff = is_staff
        self.is_authenticated = True
        self.is_active = True


class Cuenta:
    """Imita lo que usa la vista de `SesionWhatsApp` (sin configuración: esa se carga aparte)."""

    def __init__(self, pk, proveedor, nombre, dueno=DUENO):
        self.pk = self.id = pk
        self.proveedor = proveedor
        self.nombre = nombre
        self.usuario_id = dueno
        self.session_id = f'{proveedor}-{pk}'


def configuracion(pk):
    return SimpleNamespace(access_token=f'token-{pk}', ig_user_id=f'ig{pk}', page_id=f'pagina{pk}')


INSTAGRAM, FACEBOOK, INSTAGRAM_AJENA = Cuenta(11, 'instagram', 'Café Aurora'), Cuenta(12, 'messenger', 'Aurora Página'), \
    Cuenta(21, 'instagram', 'Otra tienda', dueno=OTRO_EQUIPO)
AHORA = datetime(2026, 11, 26, 12, 0)


def graph_fecha(horas_atras):
    return (AHORA - timedelta(hours=horas_atras)).strftime('%Y-%m-%dT%H:%M:%S+0000')


def post(media_id, horas_atras, media_type='IMAGE', superficie='FEED', **extra):
    datos = {
        'id': media_id, 'caption': f'Texto de {media_id}', 'media_type': media_type, 'media_product_type': superficie,
        'media_url': f'https://cdn.ejemplo.com/{media_id}.jpg', 'permalink': f'https://www.ejemplo.com/p/{media_id}',
        'timestamp': graph_fecha(horas_atras), 'comments_count': 2, 'like_count': 10,
    }
    datos.update(extra)
    return {k: v for k, v in datos.items() if v is not None}


def post_fb(media_id, horas_atras, con_imagen=True, **extra):
    datos = post(media_id, horas_atras, 'IMAGE' if con_imagen else 'TEXT', superficie=None, shares_count=1, **extra)
    if not con_imagen:
        datos['media_url'] = ''
    return datos


GRAPH = {
    INSTAGRAM.session_id: [post('ig-1', 1), post('ig-2', 30, 'VIDEO', 'REELS', thumbnail_url='https://cdn.ejemplo.com/r.jpg'),
                           post('ig-3', 50, 'CAROUSEL_ALBUM'), post('ig-4', 60, 'VIDEO', 'FEED', thumbnail_url='https://cdn.ejemplo.com/v.jpg'),
                           post('ig-5', 70, 'IMAGE', 'AD')],
    FACEBOOK.session_id: [post_fb('fb-1', 5), post_fb('fb-2', 40, con_imagen=False)],
}


class RedisFalso:
    """Lo que usa la vista de `whatsapp.estado_compartido` (get/set), compartido entre hilos como Redis."""

    def __init__(self):
        self.datos = {}
        self.ttl = {}
        self.cerrojo = threading.Lock()

    def get(self, clave, default=None):
        with self.cerrojo:
            return self.datos.get(clave, default)

    def set(self, clave, valor, ttl=None, timeout=None):
        with self.cerrojo:
            self.datos[clave] = valor
            self.ttl[clave] = ttl

    def add(self, clave, valor, ttl=None, timeout=None):
        with self.cerrojo:
            if clave in self.datos:
                return False
            self.datos[clave] = valor
            self.ttl[clave] = ttl
            return True

    def delete(self, clave):
        with self.cerrojo:
            self.datos.pop(clave, None)


class SinBaseDeDatos(unittest.TestCase):
    """Corta y anota todo intento de abrir la base (se anota porque hay código que captura Exception)."""

    def setUp(self):
        self.accesos_a_la_base = []

        def bloquear(conexion):
            self.accesos_a_la_base.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear))
        self.redis = RedisFalso()
        self.parchear(mock.patch.object(pub, 'estado_compartido', self.redis))
        self.configs_pedidas = []
        self.parchear(mock.patch.object(pub, 'configuraciones', side_effect=lambda cuentas: (
            self.configs_pedidas.append(sorted(c.pk for c in cuentas)) or {c.pk: configuracion(c.pk) for c in cuentas})))
        self.fabrica = RequestFactory(SERVER_NAME='127.0.0.1')

    def tearDown(self):
        self.assertEqual(self.accesos_a_la_base, [], 'La prueba intentó usar la base de datos')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def peticion(self, ruta, usuario=None, **datos):
        request = self.fabrica.get(ruta, data=datos)
        request.user = usuario or AnonymousUser()
        request.session = {}
        return request

    def graph_simulado(self, respuestas=None):
        """Sustituye la llamada a Graph por cuenta y anota qué `session_id` se pidió."""
        respuestas = respuestas or GRAPH
        pedidas = []

        def pedir(red, session_id, config):
            pedidas.append(session_id)
            valor = respuestas.get(session_id, [])
            if isinstance(valor, dict):
                return valor
            return {'success': True, 'publicaciones': [dict(p) for p in valor]}

        self.parchear(mock.patch.object(pub, '_pedir', side_effect=pedir))
        return pedidas

    def consultas_capturadas(self, filas_por_modelo=None):
        """Sustituye la ejecución de consultas: anota el SQL compilado y devuelve filas simuladas."""
        filas_por_modelo = filas_por_modelo or {}
        capturadas = []

        def ejecutar(qs):
            if qs._result_cache is None:
                capturadas.append((qs.model, str(qs.query)))
                qs._result_cache = list(filas_por_modelo.get(qs.model, []))

        self.parchear(mock.patch.object(QuerySet, '_fetch_all', ejecutar))
        return capturadas


class ClasificacionTest(SinBaseDeDatos):
    """El segmento sale de lo que entrega Graph (`media_product_type` y `media_type`), sin suponer nada."""

    def test_instagram(self):
        casos = {
            ('IMAGE', 'FEED'): ('publicaciones', 'imagen'),
            ('CAROUSEL_ALBUM', 'FEED'): ('publicaciones', 'carrusel'),
            ('VIDEO', 'REELS'): ('reels', 'reel'),
            ('VIDEO', 'FEED'): ('videos', 'video'),
            ('VIDEO', None): ('videos', 'video'),
            ('IMAGE', 'STORY'): ('historias', 'imagen'),
            ('VIDEO', 'STORY'): ('historias', 'video'),
            ('IMAGE', 'AD'): (None, ''),
            ('NUEVO', 'FEED'): ('publicaciones', ''),
        }
        for (tipo, superficie), esperado in casos.items():
            with self.subTest(tipo=tipo, superficie=superficie):
                self.assertEqual(pub.clasificar('instagram', post('x', 1, tipo, superficie)), esperado)
        self.assertEqual(pub.clasificar('instagram', {'media_type': 'video', 'media_product_type': 'reels'}), ('reels', 'reel'))

    def test_youtube_preparado_videos_a_videos_y_shorts_a_reels(self):
        self.assertEqual(pub.clasificar('youtube', {'media_type': 'VIDEO', 'media_product_type': 'SHORTS'}), ('reels', 'short'))
        self.assertEqual(pub.clasificar('youtube', {'media_product_type': 'shorts'}), ('reels', 'short'))
        for superficie in ('VIDEO_ON_DEMAND', 'LIVE_STREAM', None):
            with self.subTest(superficie=superficie):
                self.assertEqual(pub.clasificar('youtube', {'media_type': 'VIDEO', 'media_product_type': superficie}),
                                 ('videos', 'video'))
        self.assertEqual(pub.SEGMENTOS_DE_RED['youtube'], ('reels', 'videos'))
        self.assertEqual((pub.NOMBRE_RED['youtube'], pub.ICONO_RED['youtube']), ('YouTube', 'fab fa-youtube'))

    def test_youtube_y_linkedin_integrados_con_su_pantalla_por_red(self):
        self.assertEqual(pub.REDES_PROXIMAS, ())
        for red in ('youtube', 'linkedin'):
            for catalogo in (pub.REDES, pub.PROVEEDOR_DE_RED, pub.CONFIG_DE_RED, pub.CAMPOS_EXTRA):
                self.assertIn(red, catalogo)
            self.assertEqual(pub.CONFIG_DE_RED[red], 'config_oauth')
            self.assertEqual(pub.redes_abiertas([f'/{red}/publicaciones/'], [red]), [red])
            self.assertEqual(pub.redes_abiertas(['/instagram/publicaciones/'], [red]), [])
        self.assertEqual(pub.SEGMENTOS_DE_RED['linkedin'], ('publicaciones', 'videos'))
        self.assertEqual(pub.segmento_inicial(['youtube']), 'videos')
        self.assertEqual(pub.segmento_inicial(['youtube', 'instagram']), 'publicaciones')
        self.assertFalse(pub.segmento_existe('historias', ['youtube', 'linkedin']))
        self.assertFalse(pub.segmento_existe('reels', ['linkedin']))

    def test_facebook_feed_es_publicacion_y_sus_reels_y_videos_van_a_su_segmento(self):
        self.assertEqual(pub.clasificar('facebook', post_fb('f', 1)), ('publicaciones', ''))
        self.assertEqual(pub.clasificar('facebook', post_fb('f', 1, con_imagen=False)), ('publicaciones', 'texto'))
        self.assertEqual(pub.clasificar('facebook', post('f', 1, 'VIDEO', 'REELS')), ('reels', 'reel'))
        self.assertEqual(pub.clasificar('facebook', post('f', 1, 'VIDEO', 'VIDEO')), ('videos', 'video'))

    def test_segmentos_que_entrega_cada_red(self):
        self.assertTrue(pub.segmento_disponible('reels', ['instagram', 'facebook']))
        self.assertTrue(pub.segmento_disponible('reels', ['facebook']))
        self.assertTrue(pub.segmento_disponible('videos', ['facebook']))
        self.assertTrue(pub.segmento_disponible('historias', ['instagram', 'facebook']))
        self.assertTrue(pub.segmento_disponible('publicaciones', ['facebook']))
        reels = pub.textos_segmento('reels', ['instagram', 'facebook'], 1)
        self.assertEqual((reels['resumen'], reels['proximamente']), ('1 reel', None))
        self.assertEqual(reels['nota'], '')
        self.assertEqual(reels['articulo'], 'los')
        self.assertIsNone(pub.textos_segmento('videos', ['facebook'], 0)['proximamente'])
        for red in ('facebook', 'instagram'):
            historias = pub.textos_segmento('historias', [red], 0)
            self.assertIsNone(historias['proximamente'])
            self.assertEqual(historias['nota'], pub.TEXTO_HISTORIAS)
        self.assertEqual(pub.textos_segmento('publicaciones', ['instagram', 'facebook'], 3)['resumen'], '3 publicaciones')

    def test_ninguna_red_tiene_segmentos_previstos_y_historias_ya_se_entrega(self):
        self.assertEqual(pub.SEGMENTOS_PREVISTOS, {})
        for red in ('instagram', 'facebook'):
            self.assertIn('historias', pub.SEGMENTOS_DE_RED[red])
        self.assertFalse(pub.segmento_existe('historias', ['youtube', 'linkedin']))


class CatalogoTest(SinBaseDeDatos):
    def test_urls(self):
        self.assertEqual(pub.url_publicaciones('todas'), '/publicaciones/todas/')
        self.assertEqual(pub.url_publicaciones('todas', 'publicaciones'), '/publicaciones/todas/')
        self.assertEqual(pub.url_publicaciones('instagram', 'reels', comentarios='', cuenta=11),
                         '/publicaciones/instagram/reels/?cuenta=11')
        self.assertEqual(pub.url_publicaciones_red('facebook'), '/publicaciones/facebook/')
        self.assertEqual(pub.url_formulario_red('youtube'), '/publicaciones/youtube/nueva/')
        self.assertEqual(pub.url_reglas_red('instagram'), '/respuestas-automaticas/instagram/')

    def test_la_entrada_es_generica_y_va_en_contenido(self):
        from seguridad import etapas
        for url in ('/publicaciones/', '/publicaciones/todas/reels/', '/publicaciones/instagram/'):
            self.assertIsNone(etapas.red_de_url(url), url)
            self.assertEqual(etapas.seccion_de_url(url), etapas.MENSAJES_Y_PUBLICACIONES, url)

    def test_ruta_de_la_vista(self):
        patron = re.search(r"re_path\(r'(\^publicaciones/[^']*)' \+ _redes\('publicaciones'\) \+ r'([^']*)', "
                           r"publicacionesUnificadasView\)", leer('fastchatdj/urls.py'))
        self.assertIsNotNone(patron)
        ruta = re.compile(patron.group(1) + '|'.join((pub.TODAS,) + pub.REDES) + patron.group(2))
        self.assertEqual(ruta.match('publicaciones/').groupdict(), {'red': None, 'segmento': None})
        self.assertEqual(ruta.match('publicaciones/todas/').groupdict(), {'red': 'todas', 'segmento': None})
        for segmento in pub.SEGMENTOS:
            self.assertEqual(ruta.match(f'publicaciones/instagram/{segmento}/').groupdict(),
                             {'red': 'instagram', 'segmento': segmento})
        for red in ('youtube', 'linkedin', 'tiktok'):
            self.assertEqual(ruta.match(f'publicaciones/{red}/videos/').groupdict(), {'red': red, 'segmento': 'videos'})
        for invalida in ('publicaciones/whatsapp/', 'publicaciones/todas/x/',
                         'publicaciones/reels/'):
            self.assertIsNone(ruta.match(invalida), invalida)


class PermisosTest(SinBaseDeDatos):
    """Regla B1: cada red la concede su llave integrada (`/publicaciones/<red>/`) o, mientras exista, la URL por red de
    antes, que equivale a ella; la entrada sola no concede nada."""

    def test_redes_abiertas_por_la_pantalla_de_antes(self):
        ambas = ['instagram', 'facebook']
        self.assertEqual(pub.redes_abiertas(None, ambas), ambas)
        self.assertEqual(pub.redes_abiertas(SOLO_FACEBOOK, ambas), ['facebook'])
        self.assertEqual(pub.redes_abiertas(('/publicaciones/',), ambas), [])
        self.assertEqual(pub.redes_abiertas((), ambas), [])
        self.assertEqual(pub.redes_abiertas(RUTAS_PUBLICACIONES, ['facebook']), ['facebook'])
        self.assertEqual(pub.redes_abiertas(('/publicaciones/', '/publicaciones/instagram/'), ambas), ['instagram'])

    def test_enlaces_de_cada_tarjeta_solo_a_pantallas_que_el_rol_abre(self):
        propia = pub.normalizar('instagram', INSTAGRAM, post('ig-1', 1), Usuario(DUENO))
        ajena = pub.normalizar('instagram', INSTAGRAM, post('ig-1', 1), Usuario(SUPERVISOR))
        pub.enlazar([propia, ajena], ('/instagram/publicaciones/', '/instagram/reglas-comentarios/'))
        self.assertEqual(propia['url_pantalla'], '/publicaciones/instagram/?cuenta=11')
        self.assertEqual(propia['url_comentarios'], '')
        self.assertEqual(propia['url_reglas'], url_de_publicacion(11, 'ig-1', 'instagram'))
        self.assertEqual(ajena['url_reglas'], '')
        pub.enlazar([propia], ('/instagram/publicaciones/', '/instagram/comentarios/'))
        self.assertEqual(propia['url_comentarios'], '/comentarios/instagram/?criterio=ig-1&sesion=11')


class DespachoTest(SinBaseDeDatos):
    def setUp(self):
        super().setUp()
        self.rutas = self.parchear(mock.patch.object(bandeja, 'rutas_del_usuario', return_value=RUTAS_PUBLICACIONES))
        self.con_cuentas = self.parchear(mock.patch.object(pub, 'redes_con_cuentas', return_value=['instagram', 'facebook']))
        self.guardia = self.parchear(mock.patch.object(bandeja, 'con_guardia', return_value=HttpResponse('ok')))
        self.usuario = UsuarioModelo(pk=DUENO, is_superuser=False, is_staff=True)

    def abrir(self, ruta, red=None, segmento=None, **datos):
        return vista.publicacionesUnificadasView(self.peticion(ruta, self.usuario, **datos), red=red, segmento=segmento)

    def test_la_raiz_lleva_a_todas_con_dos_redes_y_conserva_los_filtros(self):
        respuesta = self.abrir('/publicaciones/', comentarios='nuevos', page='3', actualizar='1', tipo='video')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/publicaciones/todas/?comentarios=nuevos'))
        self.guardia.assert_not_called()

    def test_la_raiz_conserva_el_periodo_y_el_orden(self):
        respuesta = self.abrir('/publicaciones/', periodo='30', orden='vistas', otro='x')
        self.assertEqual(respuesta['Location'], '/publicaciones/todas/?periodo=30&orden=vistas')

    def test_con_una_red_la_raiz_lleva_a_esa_red_y_todas_vuelve_a_la_raiz(self):
        self.con_cuentas.return_value = ['facebook']
        self.assertEqual(self.abrir('/publicaciones/')['Location'], '/publicaciones/facebook/')
        self.assertEqual(self.abrir('/publicaciones/todas/reels/', 'todas', 'reels')['Location'], '/publicaciones/?segmento=reels')
        self.assertEqual(self.abrir('/publicaciones/?segmento=reels')['Location'], '/publicaciones/facebook/reels/')
        self.assertEqual(self.abrir('/publicaciones/?segmento=otro')['Location'], '/publicaciones/facebook/')
        self.guardia.assert_not_called()

    def test_todas_y_cada_red_pasan_por_la_guardia_de_su_llave(self):
        self.abrir('/publicaciones/todas/', 'todas')
        args, kw = self.guardia.call_args
        self.assertEqual(args[1:], ('/publicaciones/instagram/', vista._render))
        self.assertEqual(kw, {'red': 'todas', 'segmento': 'publicaciones', 'redes': ['instagram', 'facebook'],
                              'abiertas': ['instagram', 'facebook']})
        self.abrir('/publicaciones/facebook/reels/', 'facebook', 'reels')
        args, kw = self.guardia.call_args
        self.assertEqual((args[1], kw['redes'], kw['segmento']), ('/publicaciones/facebook/', ['facebook'], 'reels'))

    def test_b1_un_rol_sin_la_pantalla_de_instagram_no_llega_a_instagram_en_ningun_segmento(self):
        self.rutas.return_value = SOLO_FACEBOOK
        self.assertEqual(self.abrir('/publicaciones/')['Location'], '/publicaciones/facebook/')
        for segmento in pub.SEGMENTOS:
            raiz = '/publicaciones/' + ('' if segmento == 'publicaciones' else f'?segmento={segmento}')
            self.assertEqual(self.abrir(f'/publicaciones/todas/{segmento}/', 'todas', segmento)['Location'], raiz)
            self.assertEqual(self.abrir(f'/publicaciones/instagram/{segmento}/', 'instagram', segmento)['Location'], raiz)
        self.guardia.assert_not_called()
        self.abrir('/publicaciones/facebook/reels/', 'facebook', 'reels')
        self.assertEqual(self.guardia.call_args.kwargs['redes'], ['facebook'])

    def test_la_entrada_sola_no_abre_ninguna_red(self):
        self.rutas.return_value = ('/publicaciones/',)
        self.abrir('/publicaciones/')
        args, kw = self.guardia.call_args
        self.assertEqual(args[1:], ('/publicaciones/', vista._render_vacio))
        self.assertEqual(kw, {'sin_permiso': True, 'cuenta_no_disponible': False})
        self.assertEqual(self.abrir('/publicaciones/instagram/reels/', 'instagram', 'reels')['Location'],
                         '/publicaciones/?segmento=reels')

    def test_sin_cuentas_pantalla_vacia_detras_de_la_guardia_de_la_llave(self):
        self.con_cuentas.return_value = []
        self.rutas.return_value = ('/facebook/publicaciones/',)
        self.abrir('/publicaciones/')
        args, kw = self.guardia.call_args
        self.assertEqual(args[1:], ('/publicaciones/facebook/', vista._render_vacio))
        self.assertEqual(kw, {'sin_permiso': False, 'cuenta_no_disponible': False})

    def test_entrada_estable_por_cuenta(self):
        capturadas = self.consultas_capturadas()
        with mock.patch.object(QuerySet, 'first', return_value='instagram'):
            self.assertEqual(self.abrir('/publicaciones/', cuenta='11')['Location'], '/publicaciones/instagram/?cuenta=11')
            self.assertEqual(self.abrir('/publicaciones/', cuenta='011')['Location'], '/publicaciones/instagram/?cuenta=011')
        self.assertEqual(capturadas, [])

    def test_cuenta_ajena_inexistente_o_rara_da_la_misma_pantalla_vacia(self):
        capturadas = self.consultas_capturadas()
        for valor in ('21', '999', 'x', '-1', '²', '0', '99999999999'):
            self.guardia.reset_mock()
            respuesta = self.abrir('/publicaciones/', cuenta=valor)
            self.assertEqual(respuesta.status_code, 200, valor)
            args, kw = self.guardia.call_args
            self.assertIs(args[2], vista._render_vacio)
            self.assertEqual(kw, {'sin_permiso': False, 'cuenta_no_disponible': True})
        self.assertEqual(len(capturadas), 2)
        for _modelo, sql in capturadas:
            self.assertIn(f'"usuario_id" = {DUENO}', sql)

    def test_cuenta_de_una_red_que_el_rol_no_abre_tampoco(self):
        self.rutas.return_value = SOLO_FACEBOOK
        with mock.patch.object(QuerySet, 'first', return_value='instagram'):
            self.abrir('/publicaciones/', cuenta='11')
        self.assertEqual(self.guardia.call_args.kwargs, {'sin_permiso': False, 'cuenta_no_disponible': True})

    def test_post_no_permitido(self):
        request = self.fabrica.post('/publicaciones/todas/', data={'action': 'publicar_post'})
        request.user, request.session = self.usuario, {}
        self.assertEqual(vista.publicacionesUnificadasView(request, red='todas').status_code, 405)
        self.guardia.assert_not_called()


class RenderTest(SinBaseDeDatos):
    """La vista completa detrás de la guardia real (con `secure_module` simulado) y datos simulados."""

    def setUp(self):
        super().setUp()
        self.rutas = self.parchear(mock.patch.object(bandeja, 'rutas_del_usuario', return_value=RUTAS_PUBLICACIONES))
        self.con_cuentas = self.parchear(mock.patch.object(pub, 'redes_con_cuentas', return_value=['instagram', 'facebook']))
        self.parchear(mock.patch.object(bandeja, 'secure_module', lambda vista_: vista_))
        self.parchear(mock.patch.object(vista, 'addData'))
        self.render = self.parchear(mock.patch.object(vista, 'render', return_value=HttpResponse('ok')))
        self.cuentas_de = self.parchear(mock.patch.object(pub, 'cuentas_de', side_effect=lambda usuario, redes: [
            c for c in (INSTAGRAM, FACEBOOK) if pub.RED_DE_PROVEEDOR[c.proveedor] in redes]))
        self.pedidas = self.graph_simulado()
        self.consultas_capturadas()
        self.nuevos_por_red = self.parchear(mock.patch.object(bandeja, 'nuevos_por_red', return_value={}))
        self.planificadas = self.parchear(mock.patch.object(vista, 'pendientes_planificador', return_value=None))
        self.usuario = Usuario(DUENO)

    def abrir(self, ruta, red, segmento=None, **datos):
        self.render.reset_mock()
        vista.publicacionesUnificadasView(self.peticion(ruta, self.usuario, **datos), red=red, segmento=segmento)
        return self.render.call_args.args[1:] if self.render.called else None

    def test_avisa_lo_planificado_sin_publicar(self):
        _plantilla, contexto = self.abrir('/publicaciones/todas/', 'todas')
        self.assertIsNone(contexto['planificadas'])
        self.assertIs(self.planificadas.call_args.args[1], RUTAS_PUBLICACIONES)
        aviso = {'total': 3, 'arreglar': 1, 'revisar': 2, 'programada': 0, 'urgente': True,
                 'url': '/publicaciones/planificador/?pestana=tablero&estado=arreglar'}
        self.planificadas.return_value = aviso
        _plantilla, contexto = self.abrir('/publicaciones/todas/', 'todas')
        self.assertEqual(contexto['planificadas'], aviso)

    def test_plantilla_del_aviso_de_planificadas(self):
        html = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                 'whatsapp/templates/whatsapp/publicaciones/listado.html'), encoding='utf-8').read()
        aviso = html.split('{% if planificadas %}')[1].split('pub-aviso-franja')[0]
        self.assertIn('href="{{ planificadas.url }}"', aviso)
        self.assertIn('{% trans "Ir al planificador" %}', aviso)
        self.assertIn('{% if planificadas.urgente %}alert-danger{% else %}alert-primary{% endif %}', aviso)
        self.assertNotIn('btn-outline', aviso)

    def test_todas_mezcla_las_redes_por_fecha_en_cada_segmento(self):
        plantilla, contexto = self.abrir('/publicaciones/todas/', 'todas')
        self.assertEqual(plantilla, 'whatsapp/publicaciones/listado.html')
        self.assertEqual([p['id'] for p in contexto['publicaciones']], ['ig-1', 'fb-1', 'fb-2', 'ig-3'])
        self.assertEqual(sorted(self.pedidas), sorted([INSTAGRAM.session_id, FACEBOOK.session_id]))
        barra = contexto['barra']
        self.assertEqual([(r['clave'], r['activa']) for r in barra['redes']],
                         [('todas', True), ('instagram', False), ('facebook', False), ('tiktok', False), ('youtube', False),
                          ('linkedin', False)])
        self.assertEqual(barra['proximas'], [])
        self.assertEqual([(s['clave'], s['total'], s['proximamente']) for s in barra['segmentos']],
                         [('publicaciones', 4, False), ('reels', 1, False), ('videos', 1, False), ('historias', 0, False)])
        self.assertEqual(contexto['segmento']['resumen'], '4 publicaciones')
        _plantilla, reels = self.abrir('/publicaciones/todas/reels/', 'todas', 'reels')
        self.assertEqual([p['id'] for p in reels['publicaciones']], ['ig-2'])
        self.assertEqual(reels['segmento']['nota'], '')
        self.assertEqual({r['clave']: r['url'] for r in reels['barra']['redes']}, {
            'todas': '/publicaciones/todas/reels/', 'instagram': '/publicaciones/instagram/reels/',
            'facebook': '/publicaciones/facebook/reels/', 'tiktok': '', 'youtube': '', 'linkedin': ''})
        _plantilla, videos = self.abrir('/publicaciones/todas/videos/', 'todas', 'videos')
        self.assertEqual([p['id'] for p in videos['publicaciones']], ['ig-4'])
        self.assertEqual(sorted(self.pedidas), sorted([INSTAGRAM.session_id, FACEBOOK.session_id]))

    def test_historias_se_entrega_y_avisa_que_se_copia_cada_hora(self):
        _plantilla, historias = self.abrir('/publicaciones/todas/historias/', 'todas', 'historias')
        self.assertEqual(historias['publicaciones'], [])
        self.assertIsNone(historias['segmento']['proximamente'])
        self.assertEqual(historias['segmento']['nota'], pub.TEXTO_HISTORIAS)
        _plantilla, reels_fb = self.abrir('/publicaciones/facebook/reels/', 'facebook', 'reels')
        self.assertIsNone(reels_fb['segmento']['proximamente'])
        self.assertEqual([(s['clave'], s['proximamente']) for s in reels_fb['barra']['segmentos']],
                         [('publicaciones', False), ('reels', False), ('videos', False), ('historias', False)])

    def test_b1_sin_la_pantalla_de_instagram_no_se_pide_ni_se_muestra_instagram(self):
        self.rutas.return_value = SOLO_FACEBOOK
        for segmento in pub.SEGMENTOS:
            self.assertIsNone(self.abrir(f'/publicaciones/todas/{segmento}/', 'todas', segmento))
        for segmento in pub.SEGMENTOS:
            _plantilla, contexto = self.abrir(f'/publicaciones/facebook/{segmento}/', 'facebook', segmento)
            self.assertEqual({p['red'] for p in contexto['publicaciones']} - {'facebook'}, set())
            self.assertEqual([(r['clave'], r['sin_acceso'], r['url'] == '') for r in contexto['barra']['redes']],
                             [('instagram', True, True), ('facebook', False, False), ('tiktok', True, True),
                              ('youtube', True, True), ('linkedin', True, True)])
            self.assertEqual(contexto['barra']['proximas'], [])
            self.assertEqual([c['id'] for c in contexto['barra']['cuentas']], [FACEBOOK.pk])
            self.assertEqual(self.cuentas_de.call_args.args[1], ['facebook'])
        self.assertEqual(set(self.pedidas), {FACEBOOK.session_id})

    def test_alcance_por_equipo_el_segmento_no_agrega_cuentas(self):
        for segmento in pub.SEGMENTOS:
            _plantilla, contexto = self.abrir(f'/publicaciones/todas/{segmento}/', 'todas', segmento, cuenta='21')
            self.assertTrue(contexto['cuenta_no_disponible'], segmento)
            self.assertNotIn('publicaciones', contexto)
        self.assertEqual(self.pedidas, [])
        _plantilla, contexto = self.abrir('/publicaciones/todas/reels/', 'todas', 'reels', cuenta='11')
        self.assertEqual(self.pedidas, [INSTAGRAM.session_id])
        self.assertEqual({p['cuenta_id'] for p in contexto['publicaciones']}, {INSTAGRAM.pk})

    def test_filtrar_por_cuenta_y_comentarios_nuevos(self):
        self.consultas_capturadas({ComentarioSocial: [{'sesion_id': 11, 'media_id': 'ig-3', 'total': 4, 'nuevos': 2}]})
        _plantilla, contexto = self.abrir('/publicaciones/instagram/', 'instagram', cuenta='11', comentarios='nuevos')
        self.assertEqual([p['id'] for p in contexto['publicaciones']], ['ig-3'])
        barra = contexto['barra']
        self.assertEqual((barra['filtros'], barra['con_nuevos']), ({'cuenta': 11, 'comentarios': 'nuevos'}, 1))
        self.assertEqual([(s['clave'], s['total']) for s in barra['segmentos'][:3]],
                         [('publicaciones', 1), ('reels', 0), ('videos', 0)])
        self.assertEqual(contexto['consulta_pagina'], 'cuenta=11&comentarios=nuevos&')
        self.assertEqual(barra['nuevas'][0]['url'], '/publicaciones/instagram/?cuenta=11')
        self.assertEqual(barra['formularios'], [])
        self.assertEqual(barra['segmentos'][1]['url'], '/publicaciones/instagram/reels/?cuenta=11&comentarios=nuevos')

    def test_orden_y_periodo_validados_y_en_la_paginacion(self):
        _plantilla, contexto = self.abrir('/publicaciones/instagram/', 'instagram', orden='x', periodo='5')
        barra = contexto['barra']
        self.assertEqual((barra['orden'], barra['periodo'], barra['filtros']), ('recientes', '', {}))
        self.assertEqual(contexto['consulta_pagina'], '')
        with mock.patch.object(pub.timezone, 'now', return_value=AHORA):
            _plantilla, contexto = self.abrir('/publicaciones/instagram/', 'instagram', orden='reacciones', periodo='7')
        barra = contexto['barra']
        self.assertEqual(barra['filtros'], {'periodo': '7', 'orden': 'reacciones'})
        self.assertEqual(contexto['consulta_pagina'], 'periodo=7&orden=reacciones&')
        self.assertEqual([o['clave'] for o in barra['ordenes'] if o['activa']], ['reacciones'])
        self.assertEqual([p['clave'] for p in barra['periodos'] if p['activa']], ['7'])
        self.assertEqual([p['id'] for p in contexto['publicaciones']], ['ig-1', 'ig-3'])

    def test_cuenta_ajena_o_de_otra_red_da_la_misma_pantalla_vacia(self):
        for ruta, red, cuenta in (('/publicaciones/facebook/', 'facebook', '11'), ('/publicaciones/todas/', 'todas', '21'),
                                  ('/publicaciones/todas/', 'todas', '999'), ('/publicaciones/todas/', 'todas', '²')):
            plantilla, contexto = self.abrir(ruta, red, cuenta=cuenta)
            self.assertEqual(plantilla, 'whatsapp/publicaciones/vacio.html')
            self.assertTrue(contexto['cuenta_no_disponible'])
        self.assertEqual(self.pedidas, [])


class ListadoTest(SinBaseDeDatos):
    def setUp(self):
        super().setUp()
        self.usuario = Usuario(DUENO)

    def test_normaliza_lo_que_trae_graph(self):
        reel = pub.normalizar('instagram', INSTAGRAM, post('v', 1, 'VIDEO', 'REELS', thumbnail_url='https://cdn.ejemplo.com/t.jpg'),
                              self.usuario)
        self.assertEqual((reel['segmento'], reel['tipo'], reel['nombre_tipo'], reel['imagen']),
                         ('reels', 'reel', 'Reel', 'https://cdn.ejemplo.com/t.jpg'))
        texto = pub.normalizar('facebook', FACEBOOK, post_fb('t', 1, con_imagen=False), self.usuario)
        self.assertEqual((texto['tipo'], texto['imagen'], texto['nombre_tipo']), ('texto', '', 'Texto'))
        foto_fb = pub.normalizar('facebook', FACEBOOK, post_fb('f', 1), self.usuario)
        self.assertEqual((foto_fb['tipo'], foto_fb['nombre_tipo']), ('', 'Publicación'))
        inseguro = pub.normalizar('instagram', INSTAGRAM, post('x', 1, media_url='http://cdn.ejemplo.com/x.jpg',
                                                               permalink='javascript:alert(1)'), self.usuario)
        self.assertEqual((inseguro['imagen'], inseguro['enlace']), ('', ''))
        raro = pub.normalizar('instagram', INSTAGRAM, post('r', 1, like_count=True, timestamp='ayer'), self.usuario)
        self.assertEqual((raro['reacciones'], raro['fecha']), (None, None))
        self.assertTrue(reel['propia'])
        self.assertFalse(pub.normalizar('instagram', INSTAGRAM_AJENA, post('a', 1), self.usuario)['propia'])

    def test_fecha_con_la_convencion_del_proyecto(self):
        fecha = pub._fecha('2026-11-20T15:04:05+0000')
        self.assertIsNotNone(fecha)
        self.assertEqual(fecha.tzinfo is not None, bool(django.conf.settings.USE_TZ))

    def test_segmentos_totales_y_anuncios_fuera(self):
        self.consultas_capturadas()
        self.graph_simulado()
        resultado = pub.listado(self.usuario, RUTAS_PUBLICACIONES, [INSTAGRAM, FACEBOOK], 'publicaciones')
        self.assertEqual([p['id'] for p in resultado['publicaciones']], ['ig-1', 'fb-1', 'fb-2', 'ig-3'])
        self.assertEqual(resultado['totales'], {'publicaciones': 4, 'reels': 1, 'videos': 1, 'historias': 0})
        todas = [p['id'] for s in pub.SEGMENTOS for p in pub.listado(self.usuario, RUTAS_PUBLICACIONES,
                                                                       [INSTAGRAM, FACEBOOK], s)['publicaciones']]
        self.assertNotIn('ig-5', todas)

    def test_errores_sin_texto_crudo_y_una_cuenta_que_falla_no_tumba_las_demas(self):
        self.consultas_capturadas()
        self.graph_simulado({INSTAGRAM.session_id: GRAPH[INSTAGRAM.session_id],
                             FACEBOOK.session_id: {'success': False, 'error': 'HTTPSConnectionPool: /posts?access_token=SECRETO'}})
        rutas = ('/instagram/publicaciones/', '/facebook/publicaciones/', '/whatsapp/sesiones/facebook/')
        resultado = pub.listado(self.usuario, rutas, [INSTAGRAM, FACEBOOK])
        self.assertEqual([p['id'] for p in resultado['publicaciones']], ['ig-1', 'ig-3'])
        self.assertEqual(resultado['errores'], [{'cuenta': 'Aurora Página', 'red': 'facebook', 'icono': 'fab fa-facebook',
                                                 'causa': 'No se pudo contactar la API (red o timeout)',
                                                 'url_cuenta': '/whatsapp/sesiones/facebook/', 'url_reconectar': ''}])
        self.assertNotIn('SECRETO', repr(self.redis.datos))

    def test_causa_de_error_en_espanol(self):
        self.assertEqual(pub.causa_error({'code': 190, 'message': 'Invalid OAuth access token'}),
                         'Facebook rechazó el acceso guardado de esta cuenta. Vuelve a conectar la cuenta. (código 190)')
        self.assertEqual(pub.causa_error({'code': 1, 'message': 'An unknown error occurred'}), pub.ERROR_DESCONOCIDO)
        self.assertEqual(pub.causa_error('config_instagram_no_encontrada'), 'No hay configuración cargada para la sesión')

    def test_excepcion_en_el_hilo(self):
        self.consultas_capturadas()
        self.parchear(mock.patch.object(pub, '_pedir', side_effect=TimeoutError('lento')))
        resultado = pub.listado(self.usuario, ('/instagram/publicaciones/',), [INSTAGRAM])
        self.assertEqual([e['causa'] for e in resultado['errores']], ['No se pudo contactar la API (red o timeout)'])

    def test_periodo_deja_fuera_lo_viejo_y_lo_sin_fecha_tambien_en_los_totales(self):
        self.consultas_capturadas()
        self.graph_simulado({INSTAGRAM.session_id: [post('nueva', 2), post('semana', 24 * 6), post('vieja', 24 * 10),
                                                    post('sin-fecha', 1, timestamp='ayer'),
                                                    post('reel-viejo', 24 * 40, 'VIDEO', 'REELS')]})
        with mock.patch.object(pub.timezone, 'now', return_value=AHORA):
            todo = pub.listado(self.usuario, RUTAS_PUBLICACIONES, [INSTAGRAM])
            siete = pub.listado(self.usuario, RUTAS_PUBLICACIONES, [INSTAGRAM], dias=7)
            noventa = pub.listado(self.usuario, RUTAS_PUBLICACIONES, [INSTAGRAM], 'reels', dias=90)
        self.assertEqual([p['id'] for p in todo['publicaciones']], ['nueva', 'semana', 'vieja', 'sin-fecha'])
        self.assertEqual([p['id'] for p in siete['publicaciones']], ['nueva', 'semana'])
        self.assertEqual((siete['totales']['publicaciones'], siete['totales']['reels']), (2, 0))
        self.assertEqual([p['id'] for p in noventa['publicaciones']], ['reel-viejo'])

    def test_cada_orden(self):
        publicaciones = [
            post('a', 1, like_count=5, comments_count=9, shares_count=None),
            post('b', 2, like_count=50, comments_count=1, shares_count=4),
            post('c', 3, like_count=None, comments_count=3, shares_count=7),
            post('d', 4, like_count=50, comments_count=None, shares_count=None),
        ]
        filas = [(INSTAGRAM.pk, 'a', AHORA.date(), None, None, None, 30, None),
                 (INSTAGRAM.pk, 'c', AHORA.date(), None, None, None, None, 70)]
        self.consultas_capturadas({MetricaPublicacionDia: filas})
        self.graph_simulado({INSTAGRAM.session_id: publicaciones})
        esperado = {'recientes': ['a', 'b', 'c', 'd'], 'reacciones': ['b', 'd', 'a', 'c'],
                    'comentarios': ['a', 'c', 'b', 'd'], 'vistas': ['c', 'a', 'b', 'd'],
                    'compartidas': ['c', 'b', 'a', 'd'], 'destacando': ['b', 'd', 'a', 'c']}
        self.assertEqual(set(esperado), set(pub.ORDENES))
        with mock.patch.object(pub.timezone, 'now', return_value=AHORA):
            for orden, ids in esperado.items():
                resultado = pub.listado(self.usuario, RUTAS_PUBLICACIONES, [INSTAGRAM], orden=orden)
                self.assertEqual([p['id'] for p in resultado['publicaciones']], ids, orden)

    def test_vistas_y_crecimiento_con_una_sola_consulta(self):
        hoy = AHORA.date()
        filas = [
            (INSTAGRAM.pk, 'con-fotos', hoy - timedelta(days=6), 1, 1, 0, 40, None),
            (INSTAGRAM.pk, 'con-fotos', hoy - timedelta(days=3), 4, 2, 1, None, 90),
            (INSTAGRAM.pk, 'con-fotos', hoy - timedelta(days=1), 8, 2, 1, None, 95),
            (INSTAGRAM.pk, 'solo-vieja', hoy - timedelta(days=8), 1, 0, None, None, 25),
            (FACEBOOK.pk, 'con-fotos', hoy, 0, 0, 0, 999, None),
        ]
        capturadas = self.consultas_capturadas({MetricaPublicacionDia: filas})
        con_fotos = pub.normalizar('instagram', INSTAGRAM, post('con-fotos', 24 * 10, like_count=20, comments_count=5),
                                   self.usuario)
        nueva = pub.normalizar('instagram', INSTAGRAM, post('nueva', 5, like_count=6, comments_count=2), self.usuario)
        vieja = pub.normalizar('instagram', INSTAGRAM, post('solo-vieja', 24 * 9), self.usuario)
        historia = dict(nueva, segmento='historias', id='h1')
        with mock.patch.object(pub.timezone, 'now', return_value=AHORA):
            pub.anotar_metricas([con_fotos, nueva, vieja, historia], hoy=hoy)
        self.assertEqual(len(capturadas), 1)
        modelo, sql = capturadas[0]
        self.assertIs(modelo, MetricaPublicacionDia)
        self.assertIn(f'"sesion_id" IN ({INSTAGRAM.pk})', sql)
        self.assertNotIn('h1', sql)
        self.assertIn(str(hoy - timedelta(days=pub.DIAS_FOTOS)), sql)
        self.assertEqual((con_fotos['vistas'], con_fotos['crecimiento']), (95, 25 - 7))
        self.assertEqual((nueva['vistas'], nueva['crecimiento']), (None, 8))
        self.assertEqual((vieja['vistas'], vieja['crecimiento']), (25, 0))
        self.assertEqual((historia['vistas'], historia['crecimiento'], historia['destacando']), (None, 0, False))
        capturadas.clear()
        pub.anotar_metricas([historia], hoy=hoy)
        self.assertEqual(capturadas, [])

    def test_todas_salen_con_cifras_aunque_no_haya_fotos(self):
        normal = pub.normalizar('instagram', INSTAGRAM, post('x', 1), self.usuario)
        historia = pub.normalizar_historia(INSTAGRAM, SimpleNamespace(
            red='instagram', tipo='IMAGE', id_externo='h', fecha_publicacion=AHORA, imagen_url='', permalink='',
            fecha_vencimiento=AHORA + timedelta(hours=24)), self.usuario, AHORA)
        for publicacion in (normal, historia):
            self.assertEqual((publicacion['vistas'], publicacion['crecimiento'], publicacion['destacando']), (None, 0, False))

    def test_destacando_solo_las_tres_que_mas_crecen_desde_el_minimo(self):
        def lista(*crecimientos):
            return [dict(pub.normalizar('instagram', INSTAGRAM, post(f'p{n}', n), self.usuario), crecimiento=c)
                    for n, c in enumerate(crecimientos)]

        publicaciones = lista(10, 2, 3, 7, 5, 20)
        pub.marcar_destacando(publicaciones)
        self.assertEqual([p['id'] for p in publicaciones if p['destacando']], ['p0', 'p3', 'p5'])
        publicaciones = lista(2, 3, 1, 0)
        pub.marcar_destacando(publicaciones)
        self.assertEqual([p['id'] for p in publicaciones if p['destacando']], ['p1'])
        publicaciones = lista(2, 2, -4)
        pub.marcar_destacando(publicaciones)
        self.assertFalse(any(p['destacando'] for p in publicaciones))
        self.assertEqual((pub.DIAS_DESTACANDO, pub.MINIMO_DESTACANDO, pub.MAX_DESTACANDO), (3, 3, 3))

    def test_barra_con_orden_periodo_y_columnas(self):
        def barra(**extra):
            return pub.barra('todas', 'reels', ['instagram', 'facebook'], ['instagram', 'facebook'], [INSTAGRAM, FACEBOOK],
                             **extra)

        por_defecto = barra()
        self.assertEqual((por_defecto['orden'], por_defecto['periodo'], por_defecto['filtros']), ('recientes', '', {}))
        self.assertEqual([c['clave'] for c in por_defecto['columnas']], ['reacciones', 'comentarios', 'vistas', 'compartidas'])
        self.assertFalse(any(c['activa'] for c in por_defecto['columnas']))
        self.assertEqual(por_defecto['columnas'][0]['url'], '/publicaciones/todas/reels/?orden=reacciones')
        self.assertEqual([p['clave'] for p in por_defecto['periodos']], ['7', '30', '90', 'anio', 'rango'])
        self.assertEqual([o['clave'] for o in por_defecto['ordenes'] if o['activa']], ['recientes'])
        puesto = barra(cuenta=INSTAGRAM, solo_nuevos=True, orden='vistas', periodo='30')
        self.assertEqual(puesto['filtros'], {'cuenta': 11, 'comentarios': 'nuevos', 'periodo': '30', 'orden': 'vistas'})
        self.assertEqual({r['clave']: r['url'] for r in puesto['redes']}, {
            'todas': '/publicaciones/todas/reels/?comentarios=nuevos&periodo=30&orden=vistas',
            'instagram': '/publicaciones/instagram/reels/?comentarios=nuevos&periodo=30&orden=vistas',
            'facebook': '/publicaciones/facebook/reels/?comentarios=nuevos&periodo=30&orden=vistas'})
        self.assertEqual([(c['clave'], c['activa']) for c in puesto['columnas'] if c['activa']], [('vistas', True)])
        self.assertEqual(puesto['columnas'][3]['url'],
                         '/publicaciones/todas/reels/?cuenta=11&comentarios=nuevos&periodo=30&orden=compartidas')
        self.assertEqual(puesto['url_actualizar'],
                         '/publicaciones/todas/reels/?cuenta=11&comentarios=nuevos&periodo=30&orden=vistas&actualizar=1')
        self.assertIn('periodo=30&orden=vistas', puesto['segmentos'][0]['url'])
        rara = barra(orden='otro', periodo='15')
        self.assertEqual((rara['orden'], rara['periodo'], rara['filtros']), ('recientes', '', {}))

    def test_reglas_solo_de_cuentas_propias_y_con_su_filtro(self):
        capturadas = self.consultas_capturadas({ReglaComentario: [{'sesion_id': 11, 'media_id': 'ig-1', 'total': 2, 'activas': 1}]})
        self.graph_simulado({INSTAGRAM.session_id: [post('ig-1', 1), post('ig-2', 2)],
                             INSTAGRAM_AJENA.session_id: [post('aj-1', 3)]})
        rutas = ('/instagram/publicaciones/', '/instagram/reglas-comentarios/')
        resultado = pub.listado(self.usuario, rutas, [INSTAGRAM, INSTAGRAM_AJENA])
        por_id = {p['id']: p for p in resultado['publicaciones']}
        self.assertEqual((por_id['ig-1']['reglas'], por_id['ig-1']['reglas_activas'], por_id['ig-1']['url_reglas']),
                         (2, 1, url_de_publicacion(11, 'ig-1', 'instagram')))
        self.assertEqual(por_id['ig-2']['url_reglas'], url_de_publicacion(11, 'ig-2', 'instagram'))
        self.assertEqual(por_id['ig-2']['url_asistente'], url_de_publicacion(11, 'ig-2', 'instagram', crear=1))
        self.assertEqual(por_id['aj-1']['url_reglas'], '')
        reglas = [sql for modelo, sql in capturadas if modelo is ReglaComentario]
        self.assertEqual(len(reglas), 1)
        self.assertIn('"sesion_id" IN (11)', reglas[0])
        self.assertNotIn('aj-1', reglas[0])


class ConsultasAcotadasTest(SinBaseDeDatos):
    """Las consultas no crecen con las cuentas ni con las publicaciones, y Graph se llama una vez por cuenta."""

    def mundo(self, cantidad):
        cuentas = [Cuenta(100 + n, 'instagram' if n % 2 else 'messenger', f'Cuenta {n:02d}') for n in range(cantidad)]
        respuestas = {c.session_id: [post(f'{c.pk}-{i}', i) for i in range(pub.LIMITE_POR_CUENTA)] for c in cuentas}
        return cuentas, respuestas

    def correr(self, cantidad):
        self.redis.datos.clear()
        self.configs_pedidas.clear()
        cuentas, respuestas = self.mundo(cantidad)
        pedidas = self.graph_simulado(respuestas)
        capturadas = self.consultas_capturadas()
        rutas = (*RUTAS_PUBLICACIONES, '/instagram/reglas-comentarios/', '/facebook/reglas-comentarios/')
        return cuentas, pedidas, capturadas, pub.listado(Usuario(DUENO), rutas, cuentas)

    def test_dos_consultas_sin_importar_cuantas_cuentas_o_publicaciones(self):
        for cantidad in (2, 8):
            with self.subTest(cuentas=cantidad):
                cuentas, pedidas, capturadas, resultado = self.correr(cantidad)
                self.assertEqual(len(resultado['publicaciones']), cantidad * pub.LIMITE_POR_CUENTA)
                self.assertEqual(sorted(pedidas), sorted(c.session_id for c in cuentas))
                self.assertEqual(self.configs_pedidas, [sorted(c.pk for c in cuentas)])
                self.assertEqual([modelo for modelo, _sql in capturadas],
                                 [PublicacionImportada, HistoriaSocial, ComentarioSocial, ReglaComentario,
                                  MetricaPublicacionDia])
                self.assertIn('LIMIT', capturadas[0][1])
                self.assertIn('GROUP BY', capturadas[2][1])
                self.assertIn(f'{cuentas[-1].pk}-{pub.LIMITE_POR_CUENTA - 1}', capturadas[2][1])

    def test_tope_de_cuentas_y_configuracion_solo_de_las_que_se_piden(self):
        cuentas, pedidas, _capturadas, resultado = self.correr(pub.MAX_CUENTAS + 3)
        self.assertEqual(len(pedidas), pub.MAX_CUENTAS)
        self.assertEqual((resultado['cargadas'], resultado['omitidas']), (pub.MAX_CUENTAS, 3))
        self.assertEqual(self.configs_pedidas, [sorted(c.pk for c in cuentas[:pub.MAX_CUENTAS])])

    def test_cache_compartida_y_actualizar_con_freno(self):
        pedidas = self.graph_simulado()
        pub.publicaciones_en_vivo([INSTAGRAM, FACEBOOK])
        pub.publicaciones_en_vivo([INSTAGRAM, FACEBOOK])
        self.assertEqual(len(pedidas), 2)
        self.assertEqual(len(self.configs_pedidas), 1)
        pub.publicaciones_en_vivo([INSTAGRAM], actualizar=True)
        self.assertEqual(len(pedidas), 2)
        clave = pub.clave_cache('instagram', INSTAGRAM)
        self.redis.datos[clave]['en'] = time.time() - pub.MINIMO_ACTUALIZAR_SEG - 1
        pub.publicaciones_en_vivo([INSTAGRAM], actualizar=True)
        self.assertEqual(len(pedidas), 3)
        self.assertEqual(self.redis.ttl[clave], pub.TTL_CACHE)
        self.assertEqual(self.redis.ttl[pub.clave_cache('facebook', FACEBOOK)], pub.TTL_CACHE)

    def test_plazo_total_sin_pedidos_repetidos_y_lo_que_llega_tarde_queda_en_cache(self):
        liberar = threading.Event()
        pedidas = []

        def pedir(red, session_id, config):
            pedidas.append(session_id)
            if red == 'facebook':
                liberar.wait(5)
            return {'success': True, 'publicaciones': [post(f'{session_id}-1', 1)]}

        self.parchear(mock.patch.object(pub, '_pedir', side_effect=pedir))
        self.parchear(mock.patch.object(pub, 'PLAZO_SEG', 0.3))
        inicio = time.monotonic()
        resultados = pub.publicaciones_en_vivo([INSTAGRAM, FACEBOOK])
        self.assertLess(time.monotonic() - inicio, 3)
        self.assertEqual(resultados[FACEBOOK.pk], {'error': pub.SIN_RESPUESTA})
        self.assertIn('publicaciones', resultados[INSTAGRAM.pk])
        clave = pub.clave_cache('facebook', FACEBOOK)
        self.assertIsNone(self.redis.get(clave))
        self.assertEqual(self.redis.ttl[clave + ':en_curso'], pub.EN_CURSO_SEG)
        otra_carga = pub.publicaciones_en_vivo([INSTAGRAM, FACEBOOK])
        self.assertEqual(otra_carga[FACEBOOK.pk], {'error': pub.SIN_RESPUESTA})
        self.assertEqual(pedidas.count(FACEBOOK.session_id), 1)
        liberar.set()
        limite = time.monotonic() + 5
        while self.redis.get(clave) is None and time.monotonic() < limite:
            time.sleep(0.02)
        self.assertIn('publicaciones', self.redis.get(clave))
        self.assertIsNone(self.redis.get(clave + ':en_curso'))
        self.assertIn('publicaciones', pub.publicaciones_en_vivo([FACEBOOK])[FACEBOOK.pk])
        self.assertEqual(pedidas.count(FACEBOOK.session_id), 1)

    def test_si_graph_rechaza_el_campo_extra_reintenta_con_los_de_siempre(self):
        llamadas = []

        class Servicio:
            def listar_publicaciones(self, session_id, limite=25, campos_extra=()):
                llamadas.append(tuple(campos_extra))
                if campos_extra:
                    return {'success': False, 'error': {'code': codigo, 'message': '(#100) nonexisting field'}}
                return {'success': True, 'publicaciones': [post('v', 1, 'VIDEO', None)]}

        self.parchear(mock.patch('whatsapp.funciones_comentarios.service_por_canal', return_value=Servicio()))
        codigo = 100
        respuesta = pub._pedir('instagram', INSTAGRAM.session_id, configuracion(11))
        self.assertEqual(llamadas, [('media_product_type',), ()])
        self.assertEqual(pub.clasificar('instagram', respuesta['publicaciones'][0]), ('videos', 'video'))
        llamadas.clear()
        codigo = 190
        self.assertFalse(pub._pedir('instagram', INSTAGRAM.session_id, configuracion(11))['success'])
        self.assertEqual(llamadas, [('media_product_type',)])
        llamadas.clear()
        pub._pedir('facebook', FACEBOOK.session_id, configuracion(12))
        self.assertEqual(llamadas, [()])

    def test_el_hilo_usa_la_configuracion_cargada_sin_consultar_la_base(self):
        from meta.instagram import InstagramService
        llamadas = []

        def graph(servicio, metodo, path, config, **kwargs):
            llamadas.append((type(servicio).__name__, path, config.access_token, kwargs['params']['limit'],
                             kwargs['params']['fields'].split(',')))
            return {'success': True, 'status': 200, 'data': {'data': [post('ig-1', 1)]}, 'error': None}

        with mock.patch.object(InstagramService, '_graph_request', autospec=True, side_effect=graph):
            instagram = pub._pedir('instagram', INSTAGRAM.session_id, configuracion(11))
            facebook = pub._pedir('facebook', FACEBOOK.session_id, configuracion(12))
        self.assertTrue(instagram['success'] and facebook['success'])
        self.assertEqual([l[:4] for l in llamadas], [('InstagramService', 'ig11/media', 'token-11', pub.LIMITE_POR_CUENTA),
                                                     ('MessengerService', 'pagina12/posts', 'token-12', pub.LIMITE_POR_CUENTA),
                                                     ('MessengerService', 'pagina12/video_reels', 'token-12', pub.LIMITE_POR_CUENTA),
                                                     ('MessengerService', 'pagina12/videos', 'token-12', pub.LIMITE_POR_CUENTA)])
        self.assertIn('media_product_type', llamadas[0][4])
        self.assertNotIn('media_product_type', llamadas[1][4])

    def test_la_pantalla_por_red_pide_lo_de_siempre(self):
        from meta.instagram import InstagramService, MessengerService
        campos = []
        instagram, facebook = InstagramService(), MessengerService()
        instagram._config = facebook._config = lambda _session_id: configuracion(11)
        with mock.patch.object(InstagramService, '_graph_request', autospec=True, side_effect=lambda s, m, p, c, **kw: (
                campos.append(kw['params']['fields']) or {'success': True, 'status': 200, 'data': {'data': []}, 'error': None})):
            instagram.listar_publicaciones('instagram-11')
            facebook.listar_publicaciones('messenger-11')
            facebook.listar_publicaciones('messenger-11', campos_extra=('media_product_type',))
        self.assertEqual(campos[0], 'id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,comments_count,like_count')
        self.assertEqual(campos[1], campos[2])
        self.assertNotIn('media_product_type', campos[2])

    def test_consultas_de_cuentas_con_su_alcance(self):
        usuario = UsuarioModelo(pk=DUENO, is_superuser=False)
        sql = str(pub.cuentas_visibles(usuario).query)
        for fragmento in (f'"usuario_id" = {DUENO}', '= supervisor', '"proveedor" IN (instagram, messenger, tiktok, youtube, linkedin)'):
            self.assertIn(fragmento, sql)
        capturadas = self.consultas_capturadas()
        self.assertEqual(pub.cuentas_de(usuario, ['facebook']), [])
        self.assertEqual(len(capturadas), 1)
        sql = capturadas[0][1]
        self.assertIn('"proveedor" IN (messenger)', sql)
        self.assertNotIn('access_token', sql)
        self.assertIn(f'"usuario_id" = {DUENO}', sql)

    def test_configuraciones_en_una_consulta(self):
        capturadas = self.consultas_capturadas()
        self.assertEqual(type(self).configuraciones_reales([INSTAGRAM, FACEBOOK]), {})
        self.assertEqual([modelo for modelo, _sql in capturadas], [SesionWhatsApp])
        self.assertIn('whatsapp_configinstagram', capturadas[0][1])
        self.assertIn('whatsapp_configmessenger', capturadas[0][1])

    configuraciones_reales = staticmethod(pub.configuraciones)

    def test_redes_con_cuentas_una_consulta_por_peticion(self):
        capturadas = self.consultas_capturadas({})
        usuario = UsuarioModelo(pk=DUENO, is_superuser=False)
        self.assertEqual(pub.redes_con_cuentas(usuario), [])
        self.assertEqual(pub.redes_con_cuentas(usuario), [])
        self.assertEqual(len(capturadas), 1)


CAMPOS_IG_ANTES = 'id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,comments_count,like_count'
CAMPOS_FB_ANTES = ('id,message,full_picture,permalink_url,created_time,shares,'
                   'comments.filter(stream).summary(true).limit(0),reactions.summary(true).limit(0)')
CAMPOS_FB_INSIGHTS_ANTES = ',insights.metric(post_media_view,post_total_media_view_unique,post_clicks){name,values}'


class PedidoDeSiempreTest(SinBaseDeDatos):
    """La pantalla por red y el reconciliador de comentarios piden a Graph los mismos `fields` que antes del
    parche (sin `campos_extra`); los textos esperados son los de `meta/instagram.py` antes del cambio."""

    def setUp(self):
        super().setUp()
        from meta.instagram import InstagramService, MessengerService
        self.pedidos = []
        self.respuesta = lambda numero: {'success': True, 'status': 200, 'data': {'data': []}, 'error': None}

        def graph(servicio, metodo, path, config, **kwargs):
            self.pedidos.append((type(servicio).__name__, path, kwargs['params']['fields'], kwargs['params']['limit']))
            return self.respuesta(len(self.pedidos))

        config = configuracion(11)
        self.parchear(mock.patch.object(InstagramService, '_graph_request', autospec=True, side_effect=graph))
        self.parchear(mock.patch.object(InstagramService, '_config', lambda servicio, session_id: config))
        self.parchear(mock.patch.object(MessengerService, '_config', lambda servicio, session_id: config))

    def pantalla_por_red(self, canal):
        """El pedido de siempre de cada red (`listar_publicaciones` sin campos extra), el que hacía la grilla por red
        de antes y que siguen usando el reconciliador y el colector."""
        from whatsapp.funciones_comentarios import service_por_canal
        self.assertTrue(service_por_canal(canal).listar_publicaciones(f'{canal}-11')['success'])

    def test_pantalla_por_red(self):
        self.pantalla_por_red('instagram')
        self.pantalla_por_red('facebook')
        self.assertEqual(self.pedidos, [
            ('InstagramService', 'ig11/media', CAMPOS_IG_ANTES, 25),
            ('MessengerService', 'pagina11/posts', CAMPOS_FB_ANTES + CAMPOS_FB_INSIGHTS_ANTES, 25),
        ])

    def test_pantalla_por_red_de_facebook_sin_insights(self):
        self.respuesta = lambda numero: ({'success': False, 'status': 400, 'data': {}, 'error': {'code': 10}} if numero == 1
                                         else {'success': True, 'status': 200, 'data': {'data': []}, 'error': None})
        self.pantalla_por_red('facebook')
        self.assertEqual([pedido[2] for pedido in self.pedidos], [CAMPOS_FB_ANTES + CAMPOS_FB_INSIGHTS_ANTES, CAMPOS_FB_ANTES])

    def test_reconciliador_de_comentarios(self):
        from whatsapp import funciones_comentarios
        reglas = mock.MagicMock()
        reglas.exclude.return_value.values_list.return_value.distinct.return_value = []
        reglas.filter.return_value.exists.return_value = True
        with mock.patch.object(funciones_comentarios.ReglaComentario, 'objects') as objetos:
            objetos.filter.return_value = reglas
            for canal in ('instagram', 'facebook'):
                sesion = SimpleNamespace(session_id=f'{canal}-11')
                self.assertEqual(funciones_comentarios.reconciliar_comentarios_sesion(sesion, canal), (0, ''))
        self.assertEqual(self.pedidos, [
            ('InstagramService', 'ig11/media', CAMPOS_IG_ANTES, 10),
            ('MessengerService', 'pagina11/posts', CAMPOS_FB_ANTES + CAMPOS_FB_INSIGHTS_ANTES, 10),
        ])


class ConexionDelHiloTest(SinBaseDeDatos):
    """Cada hilo cierra su conexión a la base al terminar, sin tocar la de una petición en transacción."""

    def test_cada_hilo_cierra_su_conexion(self):
        cierres = []
        conexion = mock.MagicMock(in_atomic_block=False)
        conexion.close.side_effect = lambda: cierres.append(threading.current_thread() is threading.main_thread())
        self.parchear(mock.patch.object(pub, 'connection', conexion))
        self.graph_simulado()
        pub.publicaciones_en_vivo([INSTAGRAM, FACEBOOK])
        self.assertEqual(cierres, [False, False])

    def test_no_cierra_la_conexion_de_una_transaccion(self):
        conexion = mock.MagicMock(in_atomic_block=True)
        self.parchear(mock.patch.object(pub, 'connection', conexion))
        self.graph_simulado()
        pub._pedir_y_guardar('instagram', INSTAGRAM.pk, INSTAGRAM.session_id, configuracion(11), 'clave')
        conexion.close.assert_not_called()


class GraphSinTokenTest(SinBaseDeDatos):
    """Un error de red de `requests` trae la URL con el token: no debe llegar ni al log ni a la respuesta."""

    def test_error_de_red_sin_token(self):
        import requests
        from meta.instagram import InstagramService
        token = 'EAATOKENSECRETO123'
        error = requests.ConnectionError("HTTPSConnectionPool(host='graph.facebook.com', port=443): Max retries exceeded "
                                         f"with url: /v19.0/ig11/media?access_token={token}&fields=id")
        with mock.patch('meta.instagram.requests.request', side_effect=error), \
                self.assertLogs('meta.instagram', level='ERROR') as registro:
            respuesta = InstagramService()._graph_request('get', 'ig11/media', SimpleNamespace(access_token=token))
        self.assertFalse(respuesta['success'])
        self.assertIn('access_token=***', respuesta['error'])
        self.assertNotIn(token, respuesta['error'])
        self.assertNotIn(token, '\n'.join(registro.output))
        self.assertIn('ConnectionError', registro.output[0])

    def test_otro_error_conserva_el_traceback(self):
        from meta.instagram import InstagramService
        with mock.patch('meta.instagram.requests.request', side_effect=KeyError('campo')), \
                self.assertLogs('meta.instagram', level='ERROR') as registro:
            InstagramService()._graph_request('get', 'ig11/media', SimpleNamespace(access_token='t'))
        self.assertIn('Traceback', registro.output[0])


class PlantillasTest(SinBaseDeDatos):
    BARRA = {
        'redes': [
            {'clave': 'todas', 'nombre': 'Todas', 'icono': 'fa fa-layer-group', 'url': '/publicaciones/todas/', 'activa': True},
            {'clave': 'instagram', 'nombre': 'Instagram', 'icono': 'fab fa-instagram', 'url': '/publicaciones/instagram/',
             'activa': False},
        ],
        'proximas': [{'clave': 'youtube', 'nombre': 'YouTube', 'icono': 'fab fa-youtube'}],
        'segmentos': [
            {'clave': 'publicaciones', 'nombre': 'Publicaciones', 'icono': 'fa fa-images', 'url': '/publicaciones/todas/',
             'activo': True, 'proximamente': False, 'total': 4},
            {'clave': 'historias', 'nombre': 'Historias', 'icono': 'fa fa-clock', 'url': '/publicaciones/todas/historias/',
             'activo': False, 'proximamente': True, 'total': None},
        ],
        'url_actual': '/publicaciones/todas/', 'url_actualizar': '/publicaciones/todas/?actualizar=1',
        'cuentas': [{'id': 11, 'activa': True, 'texto': 'Instagram · Café Aurora'}],
        'solo_nuevos': False, 'con_nuevos': 2,
        'periodos': [{'clave': '7', 'nombre': 'Últimos 7 días', 'activa': False},
                     {'clave': '30', 'nombre': 'Últimos 30 días', 'activa': True}],
        'ordenes': [{'clave': 'recientes', 'nombre': 'Más recientes', 'activa': False},
                    {'clave': 'vistas', 'nombre': 'Más vistas', 'activa': True}],
        'nuevas': [{'red': 'instagram', 'nombre': 'Instagram', 'icono': 'fab fa-instagram', 'url': '/publicaciones/instagram/'},
                   {'red': 'facebook', 'nombre': 'Facebook', 'icono': 'fab fa-facebook', 'url': '/publicaciones/facebook/'}],
        'formularios': [],
    }

    def render(self, plantilla, contexto):
        from django.template.loader import render_to_string
        return render_to_string(plantilla, contexto)

    def test_barra(self):
        html = self.render('whatsapp/publicaciones/_barra.html', {'barra': self.BARRA})
        self.assertIn('class="pub-red active" aria-current="page"', html)
        self.assertIn('<option value="11" selected>Instagram · Café Aurora</option>', html)
        self.assertIn('Con comentarios nuevos (2)', html)
        self.assertIn('data-bandeja-filtro', html)
        self.assertNotIn('data-bs-toggle="dropdown"', html)
        self.assertNotIn('Nueva publicación', html)
        self.assertIn('/static/js/whatsapp/bandeja.js?v', html)
        for nombre in ('cuenta', 'periodo', 'orden', 'comentarios'):
            self.assertEqual(html.count(f'name="{nombre}"'), 1, nombre)
        self.assertIn('<option value="30" selected>Últimos 30 días</option>', html)
        self.assertIn('<option value="">Cualquier fecha</option>', html)
        self.assertIn('<option value="vistas" selected>Más vistas</option>', html)
        self.assertNotIn('name="tipo"', html)
        self.assertNotIn('<label', html)
        self.assertNotIn('pub-filtrar', html)
        self.assertEqual(html.count('<select '), 4)
        self.assertEqual(len(re.findall(r'<select [^>]*class="form-select form-select-sm pub-campo[^"]*" aria-label="[^"]+"', html)), 4)
        self.assertIn('<noscript><button type="submit"', html)
        self.assertEqual(html.split('<noscript>')[1].count('type="submit"'), 1)
        self.assertEqual(html.count('type="submit"'), 1)
        self.assertIn('<span class="pub-red pub-red-proxima"><i class="fab fa-youtube pub-icono-youtube" aria-hidden="true">'
                      '</i><span>YouTube</span><span class="pub-segmento-estado">Próximamente</span></span>', html)
        self.assertNotIn('youtube/', html)
        una_red = dict(self.BARRA, redes=[], nuevas=self.BARRA['nuevas'][1:])
        html = self.render('whatsapp/publicaciones/_barra.html', {'barra': una_red})
        self.assertIn('Publicaciones de Facebook', html)
        self.assertNotIn('YouTube', html)
        self.assertNotIn('Nueva publicación', html)
        self.assertNotIn('pub-redes', html)
        formulario = {'red': 'youtube', 'icono': 'fab fa-youtube', 'texto': 'Subir video a YouTube',
                      'url': '/publicaciones/youtube/nueva/?cuenta=5'}
        html = self.render('whatsapp/publicaciones/_barra.html', {'barra': dict(una_red, formularios=[formulario])})
        self.assertIn('href="/publicaciones/youtube/nueva/?cuenta=5" class="btn btn-primary pub-boton"', html)
        self.assertIn('Subir video a YouTube', html)
        con_planificador = dict(una_red, formularios=[formulario], url_nueva='/publicaciones/planificador/?nueva=1')
        html = self.render('whatsapp/publicaciones/_barra.html', {'barra': con_planificador})
        self.assertIn('href="/publicaciones/youtube/nueva/?cuenta=5" class="btn pub-boton-sec pub-boton"', html)
        self.assertIn('href="/publicaciones/planificador/?nueva=1" class="btn btn-primary pub-boton"', html)

    def test_segmentos(self):
        html = self.render('whatsapp/publicaciones/_segmentos.html', {'barra': self.BARRA})
        self.assertIn('class="nav nav-pills pub-segmentos"', html)
        self.assertIn('class="nav-link pub-segmento active" href="/publicaciones/todas/" aria-current="page"', html)
        self.assertIn('<span class="pub-segmento-total">4</span>', html)
        self.assertIn('<span>Historias</span><span class="pub-segmento-estado">Próximamente</span>', html)
        self.assertIn('data-bandeja', html)

    def test_proximamente_con_las_insignias_de_las_redes_que_lo_tendran(self):
        self.assertIn("{% include 'whatsapp/publicaciones/_proximamente.html' %}",
                      leer('whatsapp/templates/whatsapp/publicaciones/listado.html'))
        redes = [{'clave': 'instagram', 'nombre': 'Instagram', 'icono': 'fab fa-instagram'},
                 {'clave': 'facebook', 'nombre': 'Facebook', 'icono': 'fab fa-facebook'}]
        segmento = {'icono': 'fa fa-clock', 'proximamente': {'titulo': 'Historias: próximamente', 'texto': 'Texto.', 'redes': redes}}
        html = self.render('whatsapp/publicaciones/_proximamente.html', {'segmento': segmento})
        self.assertIn('Historias: próximamente', html)
        self.assertIn('id="pub-proximamente-redes">Llegarán desde:</p>', html)
        self.assertIn('aria-labelledby="pub-proximamente-redes"', html)
        insignias = re.findall(r'<span class="pub-insignia pub-insignia-(\w+)"><i class="([^"]+)" aria-hidden="true"></i>(\w+)</span>', html)
        self.assertEqual(insignias, [('instagram', 'fab fa-instagram', 'Instagram'), ('facebook', 'fab fa-facebook', 'Facebook')])
        html = self.render('whatsapp/publicaciones/_proximamente.html',
                           {'segmento': dict(segmento, proximamente=dict(segmento['proximamente'], redes=redes[1:]))})
        self.assertEqual(re.findall(r'pub-insignia-(\w+)', html), ['facebook'])

    def fila(self, p):
        return self.render('whatsapp/publicaciones/_tarjeta.html', {'p': p})

    def test_tarjeta(self):
        p = pub.normalizar('instagram', INSTAGRAM, post('ig-1', 1), Usuario(DUENO))
        p.update(comentarios_crm=4, comentarios_nuevos=2, url_pantalla='/instagram/publicaciones/?cuenta=11',
                 url_comentarios='/comentarios/instagram/?criterio=ig-1&sesion=11', url_reglas='', vistas=1200)
        html = self.fila(p)
        self.assertTrue(html.startswith('<article class="pub-fila"'))
        self.assertIn('alt="Imagen de Café Aurora"', html)
        self.assertIn('loading="lazy"', html)
        self.assertIn('2 nuevos', html)
        self.assertIn('Comentarios (4)', html)
        self.assertIn('class="btn btn-primary pub-boton pub-accion"', html)
        self.assertNotIn('Reglas', html)
        self.assertIn('target="_blank" rel="noopener noreferrer"', html)
        self.assertIn('<span class="pub-fila-red pub-insignia pub-insignia-instagram" title="Instagram"><i class="fab fa-instagram" '
                      'aria-hidden="true"></i><span class="visually-hidden">Instagram</span></span>', html)
        self.assertEqual(html.count('class="pub-texto"'), 1)
        self.assertEqual(html.count('class="pub-fila-cifra"'), 4)
        self.assertIn('<span aria-hidden="true">10</span><span class="visually-hidden" id="cifra-11-ig-1-reacciones">10 me gusta</span>', html)
        self.assertIn('<span class="visually-hidden" id="cifra-11-ig-1-comentarios">2 comentarios</span>', html)
        self.assertIn('<span class="visually-hidden" id="cifra-11-ig-1-vistas">1200 vistas</span>', html)
        self.assertIn('<span aria-hidden="true">—</span><span class="visually-hidden" id="cifra-11-ig-1-compartidas">Compartidas: sin dato</span>', html)
        self.assertNotIn('pub-destacando', html)
        reel = pub.normalizar('instagram', INSTAGRAM, post('r', 1, 'VIDEO', 'REELS', thumbnail_url='https://cdn.ejemplo.com/t.jpg'),
                              Usuario(DUENO))
        self.assertIn('<i class="fa fa-film" aria-hidden="true"></i>Reel</span>', self.fila(reel))
        texto = pub.normalizar('facebook', FACEBOOK, post_fb('fb-2', 1, con_imagen=False), Usuario(DUENO))
        html = self.fila(texto)
        self.assertIn('<p class="pub-texto">Texto de fb-2</p>', html)
        self.assertIn('pub-insignia-facebook', html)
        self.assertIn('Compartida 1 vez', html)
        self.assertIn('10 reacciones', html)
        self.assertNotIn('<img', html)
        self.assertIn('<span class="pub-fila-sin-imagen" title="Texto sin vista previa"><i class="fa fa-align-left pub-icono-facebook" '
                      'aria-hidden="true"></i></span>', html)
        self.assertIn('href="https://www.ejemplo.com/p/fb-2" class="btn pub-boton-sec pub-boton pub-accion" target="_blank"', html)
        self.assertNotIn('pub-mas', html)
        sin_texto = pub.normalizar('instagram', INSTAGRAM, post('s', 1, caption=None), Usuario(DUENO))
        self.assertIn('<p class="pub-texto pub-sin-texto">Sin texto</p>', self.fila(sin_texto))

    def test_destacando_en_la_fila(self):
        p = pub.normalizar('instagram', INSTAGRAM, post('ig-1', 1), Usuario(DUENO))
        p.update(destacando=True, crecimiento=12)
        html = self.fila(p)
        self.assertIn('class="pub-fila pub-fila-destacando"', html)
        self.assertIn('<span class="pub-marca pub-destacando" title="+12 interacciones en los últimos 3 días">'
                      '<i class="fa fa-fire" aria-hidden="true"></i>Destacando</span>', html)

    def test_la_fila_de_una_historia_cuenta_las_respuestas_en_comentarios(self):
        historia = pub.normalizar_historia(INSTAGRAM, SimpleNamespace(
            red='instagram', tipo='IMAGE', id_externo='h', fecha_publicacion=AHORA, imagen_url='', permalink='',
            fecha_vencimiento=AHORA - timedelta(hours=1)), Usuario(DUENO), AHORA)
        historia['respuestas'] = 3
        html = self.fila(historia)
        self.assertIn('Vencida', html)
        self.assertIn('<span class="visually-hidden">3 respuestas por mensaje</span>', html)
        self.assertNotIn('fa-comment"', html)
        self.assertEqual(html.count('<span aria-hidden="true">—</span>'), 3)
        self.assertNotIn('pub-accion', html)

    def test_acciones_de_la_tarjeta_en_el_orden_en_que_se_ven(self):
        def acciones(**enlaces):
            p = pub.normalizar('instagram', INSTAGRAM, post('ig-1', 1, **enlaces.pop('graph', {})), Usuario(DUENO))
            p.update(url_pantalla='/instagram/publicaciones/?cuenta=11', **enlaces)
            html = self.fila(p)
            pie = html[html.index('class="pub-fila-acciones"'):]
            principal = re.findall(r'class="btn [^"]*pub-accion"[^>]*>(?:<i [^>]*></i>)?([^<]+)', pie)
            menu = re.findall(r'class="dropdown-item pub-opcion"[^>]*><i [^>]*></i>([^<]+)', pie)
            return principal, menu

        self.assertEqual(acciones(url_comentarios='/c/', url_ventana='/comentarios/instagram/', url_reglas='/r/',
                                  url_asistente='/a/'),
                         (['Comentarios'], ['Ver sus comentarios en la lista', 'Crear respuesta automática', 'Respuestas automáticas',
                                            'Ver en Instagram']))
        self.assertEqual(acciones(url_comentarios='/c/', url_reglas=''), (['Comentarios'], ['Ver en Instagram']))
        self.assertEqual(acciones(url_comentarios='', url_reglas='/r/', reglas=2),
                         (['Respuestas automáticas (2)'], ['Ver en Instagram']))
        self.assertEqual(acciones(url_comentarios='', url_reglas=''), (['Ver en Instagram'], []))
        self.assertEqual(acciones(url_respuestas='/conversaciones/?conv=x', respuestas=1, url_comentarios='/c/',
                                  url_reglas='/r/'), (['Ver la respuesta'], ['Respuestas automáticas', 'Ver en Instagram']))
        sin_enlace = pub.normalizar('instagram', INSTAGRAM, post('ig-1', 1, permalink=None), Usuario(DUENO))
        sin_enlace['url_pantalla'] = '/instagram/publicaciones/?cuenta=11'
        html = self.fila(sin_enlace)
        self.assertNotIn('pub-mas', html)
        self.assertNotIn('pub-accion', html)

    def test_la_fila_ya_no_ofrece_la_pantalla_por_red(self):
        self.assertNotIn('url_pantalla', leer('whatsapp/templates/whatsapp/publicaciones/_tarjeta.html'))
        variantes = [dict(), dict(url_comentarios='/c/', url_ventana='/v/', url_reglas='/r/', url_asistente='/a/'),
                     dict(url_reglas='/r/'), dict(enlace='')]
        for enlaces in variantes:
            for red, cuenta, datos in (('instagram', INSTAGRAM, post('ig-1', 1)), ('facebook', FACEBOOK, post_fb('fb-1', 1))):
                p = pub.normalizar(red, cuenta, datos, Usuario(DUENO))
                p.update(url_pantalla=f'/{red}/publicaciones/?cuenta={cuenta.pk}', **enlaces)
                html = self.fila(p).lower()
                self.assertNotIn('pantalla de', html, (red, enlaces))
                self.assertNotIn(f'/{red}/publicaciones/', html, (red, enlaces))

    def test_lista_con_cabecera_que_ordena(self):
        listado = leer('whatsapp/templates/whatsapp/publicaciones/listado.html')
        self.assertNotIn('pub-rejilla', listado)
        self.assertIn('<div class="card pub-lista">', listado)
        self.assertIn('{% for columna in barra.columnas %}', listado)
        self.assertIn('aria-sort="descending"', listado)
        self.assertIn("{% include 'whatsapp/publicaciones/_tarjeta.html' %}", listado)
        self.assertIn('/static/css/whatsapp/publicaciones.css?v1.12', listado)
        css = leer('static/css/whatsapp/publicaciones.css')
        self.assertIn('grid-template-columns: 64px 72px minmax(0, 1fr) repeat(4, 100px) auto;', css)
        self.assertIn('font-variant-numeric: tabular-nums;', css)
        escritorio = css.split('@media (min-width: 992px) {', 1)[1]
        self.assertIn('.pub-lista-cabecera {\n        align-items: center;', escritorio)
        self.assertIn('.pub-lista-cabecera {\n    display: none;\n}', css)
        for clase in ('.pub-rejilla', '.pub-tarjeta', '.pub-etiqueta', '.pub-metricas', '.pub-media {', '.pub-cuerpo',
                      '.pub-cabecera', '.pub-accion-fila', '.pub-filtrar'):
            self.assertNotIn(clase, css, clase)
        self.assertIn('.pub-insignia {', css)
        self.assertIn('background: var(--bs-warning-bg-subtle);', css.split('.pub-destacando {', 1)[1].split('}', 1)[0])

    def test_reglas_del_repositorio_en_plantillas_y_css(self):
        plantillas = [f'whatsapp/templates/whatsapp/publicaciones/{n}'
                      for n in ('_barra.html', '_proximamente.html', '_segmentos.html', '_tarjeta.html', 'listado.html',
                                'vacio.html')]
        for ruta in plantillas:
            contenido = leer(ruta)
            for prohibido in ('<style', 'style="', '{#', '<!--', '{% static', 'tenés', 'podés', 'querés', 'escribí'):
                self.assertNotIn(prohibido, contenido, (ruta, prohibido))
            for enlace in re.findall(r'href="(/static/[^"]+)"', contenido):
                self.assertRegex(enlace, r'\.css\?v\d', ruta)
        css = leer('static/css/whatsapp/publicaciones.css')
        self.assertNotIn('/*', css)
        self.assertNotIn('!important', css)
        colores = re.findall(r'([\w-]+):\s*(#[0-9a-fA-F]{3,8})', css)
        self.assertEqual(colores, [('--pub-instagram', '#e1306c'), ('--pub-facebook', '#1877f2'), ('--pub-youtube', '#ff0000'),
                                   ('--pub-linkedin', '#0a66c2'), ('--pub-instagram-fondo', '#c13584'),
                                   ('--pub-facebook-fondo', '#0866ff'), ('--pub-youtube-fondo', '#cc0000'),
                                   ('--pub-linkedin-fondo', '#0a66c2'), ('--pub-activo-texto', '#ffffff'),
                                   ('--pub-gris-texto', '#1f2937'), ('--pub-activo', '#e5e7eb'), ('--pub-activo-texto', '#111827'),
                                   ('--pub-gris', '#374151'), ('--pub-gris-hover', '#4b5563'),
                                   ('--pub-gris-texto', '#f3f4f6')])
        self.assertGreaterEqual(contraste('#ffffff', '#2563eb'), 4.5)
        self.assertIn('--pub-activo: var(--fc-btn-primario', css)
        self.assertIn('--pub-gris: var(--fc-btn-secundario', css)
        self.assertGreaterEqual(contraste('#ffffff', '#0a66c2'), 4.5)
        for nombre, fondo in colores:
            if nombre.endswith('-fondo'):
                self.assertGreaterEqual(contraste('#ffffff', fondo), 4.5, fondo)
        self.assertLess(contraste('#ffffff', '#ff0000'), 4.5)
        for bloque in re.finditer(r'([^{}]+)\{([^{}]*)\}', css):
            if re.search(r'var\(--pub-(instagram|facebook|youtube|linkedin)', bloque.group(2)):
                self.assertRegex(bloque.group(1).strip(), r'^\.pub-(icono|insignia)-(instagram|facebook|youtube|linkedin)$')
        self.assertIn('color: var(--bs-white)', css[css.index('.pub-insignia {'):])
        self.assertNotRegex(css.lower(), r'rgba?\(\s*\d')
        self.assertNotIn('--bs-primary', css)
        self.assertIn('.is-cargando', css)


if __name__ == '__main__':
    unittest.main()


class FechaYRangoTest(SinBaseDeDatos):
    """Pedido del dueño (6-dic-2026): la fecha y hora de publicación como dato principal, la lista como línea de tiempo
    por día y filtrar por un rango de fechas."""
    BARRA = PlantillasTest.BARRA
    render = PlantillasTest.render
    fila = PlantillasTest.fila

    def test_fecha_y_hora_como_columna_y_no_en_la_linea_de_datos(self):
        from datetime import date
        hoy = date(2026, 12, 6)
        filas = [{'fecha': datetime(2026, 12, 6, 16, 45)}, {'fecha': datetime(2026, 12, 5, 9, 5)},
                 {'fecha': datetime(2026, 12, 4, 8, 0)}, {'fecha': datetime(2025, 11, 30, 23, 10)},
                 {'fecha': datetime(2026, 12, 1, 0, 0), 'con_hora': False}, {'fecha': None}]
        pub.anotar_fechas(filas, hoy)
        self.assertEqual([(f['fecha_dia'], f['fecha_hora'], f['grupo_dia']) for f in filas], [
            ('Hoy', '16:45', 'Hoy'), ('Ayer', '09:05', 'Ayer'), ('4 dic', '08:00', 'Viernes 4 de diciembre'),
            ('30 nov 2025', '23:10', 'Domingo 30 de noviembre 2025'), ('1 dic', '', 'Martes 1 de diciembre'),
            ('', '', 'Sin fecha')])
        p = pub.normalizar('instagram', INSTAGRAM, post('ig-1', 1), Usuario(DUENO))
        pub.anotar_fechas([p], hoy)
        html = self.fila(p)
        inicio = html.index('<time class="pub-fila-fecha"')
        self.assertLess(inicio, html.index('class="pub-fila-media"'))
        self.assertIn(f'<span class="pub-fecha-dia">{p["fecha_dia"]}</span><span class="pub-fecha-hora">{p["fecha_hora"]}</span>', html)
        self.assertNotIn('pub-dato pub-fecha', html)
        sin_hora = dict(p, fecha_hora='')
        self.assertNotIn('pub-fecha-hora', self.fila(sin_hora))
        listado = leer('whatsapp/templates/whatsapp/publicaciones/listado.html')
        self.assertLess(listado.index('<span class="pub-lista-fecha">{% trans "Fecha" %}</span>'),
                        listado.index('<span class="pub-lista-publicacion">'))
        css = leer('static/css/whatsapp/publicaciones.css')
        self.assertIn('grid-template-columns: 64px 72px minmax(0, 1fr) repeat(4, 100px) auto;', css)
        self.assertIn('.pub-fecha-hora {', css)

    def test_separadores_por_dia_solo_en_orden_por_fecha(self):
        listado = leer('whatsapp/templates/whatsapp/publicaciones/listado.html')
        self.assertIn('{% if barra.por_fecha %}{% ifchanged p.grupo_dia %}<h3 class="pub-grupo-dia">', listado)
        barra = pub.barra('todas', 'publicaciones', ['instagram'], ['instagram'], [INSTAGRAM])
        self.assertTrue(barra['por_fecha'])
        self.assertEqual(barra['orden'], 'recientes')
        self.assertFalse(pub.barra('todas', 'publicaciones', ['instagram'], ['instagram'], [INSTAGRAM], orden='vistas')['por_fecha'])

    def test_rango_de_fechas_en_la_url_y_rango_invertido(self):
        from datetime import date
        self.assertEqual(pub.leer_rango('2026-12-01', '2026-12-04'), (date(2026, 12, 1), date(2026, 12, 4), ''))
        self.assertEqual(pub.leer_rango('2026-12-05', '2026-12-01'), (None, None, pub.TEXTO_RANGO_INVERTIDO))
        self.assertEqual(pub.leer_rango('nada', ''), (None, None, ''))
        barra = pub.barra('todas', 'publicaciones', ['instagram', 'facebook'], ['instagram', 'facebook'], [INSTAGRAM],
                          periodo='rango', desde=date(2026, 12, 1), hasta=date(2026, 12, 4))
        self.assertEqual(barra['filtros'], {'periodo': 'rango', 'desde': '2026-12-01', 'hasta': '2026-12-04'})
        self.assertIn('periodo=rango&desde=2026-12-01&hasta=2026-12-04', barra['redes'][1]['url'])
        html = self.render('whatsapp/publicaciones/_barra.html', {'barra': dict(self.BARRA, **{
            k: barra[k] for k in ('rango', 'desde', 'hasta')}, error_rango=pub.TEXTO_RANGO_INVERTIDO)})
        for esperado in ('type="date" id="pub-desde" name="desde" value="2026-12-01"', 'name="hasta" value="2026-12-04"',
                         'aria-invalid="true"', pub.TEXTO_RANGO_INVERTIDO, 'role="alert"'):
            self.assertIn(esperado, html)
        self.assertNotIn('name="desde"', self.render('whatsapp/publicaciones/_barra.html', {'barra': self.BARRA}))
        self.assertIn('desde', vista.CONSULTA_PERMITIDA)
        publicaciones = [{'fecha': datetime(2026, 12, d, 12, 0)} for d in (1, 3, 5)]
        filtradas = [p for p in publicaciones if date(2026, 12, 2) <= p['fecha'].date() <= date(2026, 12, 4)]
        self.assertEqual(len(filtradas), 1)


class NuevaPiezaDesdePublicacionesTest(unittest.TestCase):
    def test_url_por_segmento(self):
        self.assertEqual(pub.url_nueva_pieza('publicaciones'), '/publicaciones/planificador/?nueva=1')
        self.assertEqual(pub.url_nueva_pieza('historias'), '/publicaciones/planificador/?nueva=1&tipo=historia')
        self.assertEqual(pub.url_nueva_pieza('reels'), '/publicaciones/planificador/?nueva=1&tipo=reel')
        self.assertEqual(pub.url_nueva_pieza('videos'), '/publicaciones/planificador/?nueva=1')

    def test_un_solo_boton_cuando_hay_planificador(self):
        from django.template.loader import render_to_string
        barra = {'redes': [], 'segmentos': [], 'nuevas': [{'red': 'instagram', 'nombre': 'Instagram', 'icono': 'x', 'url': '/instagram/publicaciones/'},
                                                       {'red': 'facebook', 'nombre': 'Facebook', 'icono': 'y', 'url': '/facebook/publicaciones/'}],
                 'url_nueva': '/publicaciones/planificador/?nueva=1', 'cuentas': [], 'filtros': {}, 'url_actual': '/p/',
                 'url_actualizar': '/p/?actualizar=1'}
        html = render_to_string('whatsapp/publicaciones/_barra.html', {'barra': barra})
        self.assertIn('href="/publicaciones/planificador/?nueva=1" class="btn btn-primary pub-boton"', html)
        self.assertNotIn('dropdown-toggle', html)
