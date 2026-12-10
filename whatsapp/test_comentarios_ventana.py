"""Pruebas de la ventana "Publicación y comentarios", la bandeja de comentarios y su lugar en el menú
(`whatsapp/comentarios_publicacion.py`, `whatsapp/view_comentarios.py`, `whatsapp/publicaciones_unificadas.py`,
`scripts/mover_menu_comentarios.py`). Base SQLite en memoria y nunca red real: las publicaciones y las acciones de
Graph están simuladas.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_comentarios_ventana
"""
import contextlib
import io
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.auth.models import Group  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from seguridad import etapas  # noqa: E402
from seguridad.models import GroupModulo, Modulo, ModuloGrupo  # noqa: E402
from whatsapp import comentarios_publicacion as ventana  # noqa: E402
from whatsapp import publicaciones_unificadas as pub  # noqa: E402
from whatsapp.models import ComentarioSocial, PerfilSesionWhatsApp, SesionWhatsApp  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AHORA = datetime.now().replace(microsecond=0)
_entorno = {}
XHR = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
ERROR_PERMISO = {'message': '(#200) Permissions error', 'type': 'OAuthException', 'code': 200, 'fbtrace_id': 'AbC123'}
ARCHIVOS = (
    'whatsapp/templates/whatsapp/comentarios/listado.html', 'whatsapp/templates/whatsapp/comentarios/_ventana.html',
    'whatsapp/templates/whatsapp/publicaciones/_tarjeta.html', 'whatsapp/templates/whatsapp/publicaciones/_segmentos.html',
    'whatsapp/templates/whatsapp/publicaciones/listado.html', 'static/css/whatsapp/comentarios_ventana.css',
    'static/css/whatsapp/comentarios_bandeja.css', 'static/js/whatsapp/comentarios_ventana.js',
)


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def graph(media_id, tipo='IMAGE', superficie='FEED', **extra):
    datos = {
        'id': media_id, 'caption': f'Texto de {media_id}', 'media_type': tipo, 'media_product_type': superficie,
        'media_url': f'https://cdn.ejemplo.com/{media_id}.jpg', 'permalink': f'https://www.ejemplo.com/p/{media_id}',
        'timestamp': (AHORA - timedelta(hours=5)).strftime('%Y-%m-%dT%H:%M:%S+0000'), 'comments_count': 4, 'like_count': 9,
    }
    datos.update(extra)
    return datos


class Servicio:
    """Servicio de Graph simulado para las acciones: anota cada llamada y responde lo programado."""

    def __init__(self):
        self.llamadas, self.respuesta = [], {'success': True, 'status': 200, 'error': None}

    def responder_comentario(self, sid, comment_id, texto):
        self.llamadas.append(('responder', sid, comment_id, texto))
        return dict(self.respuesta)

    def ocultar_comentario(self, sid, comment_id, ocultar=True):
        self.llamadas.append(('ocultar' if ocultar else 'mostrar', sid, comment_id))
        return dict(self.respuesta)

    def enviar_dm_desde_comentario(self, sid, comment_id, texto):
        self.llamadas.append(('enviar_dm', sid, comment_id, texto))
        return dict(self.respuesta)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = cls.usuario('dueno')
        cls.supervisor = cls.usuario('supervisor')
        cls.asesor = cls.usuario('asesor')
        cls.ajeno = cls.usuario('ajeno')
        cls.solo_instagram = cls.usuario('soloinstagram')
        cls.sin_modulo = cls.usuario('sinmodulo')
        cls.ig = cls.sesion('Café Aurora IG', 'instagram', cls.dueno)
        cls.fb = cls.sesion('Café Aurora', 'messenger', cls.dueno)
        cls.tt = cls.sesion('Café Aurora TikTok', 'tiktok', cls.dueno)
        cls.otra = cls.sesion('Otra marca', 'instagram', cls.ajeno)
        for usuario, rol in ((cls.supervisor, 'supervisor'), (cls.asesor, 'asesor'), (cls.solo_instagram, 'supervisor'),
                             (cls.sin_modulo, 'supervisor')):
            for sesion in (cls.ig, cls.fb):
                PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=usuario, rol=rol)
        cls.modulos = {url: Modulo.objects.create(url=url, nombre=nombre, orden=orden) for url, nombre, orden in (
            ('/conversaciones/', 'Conversaciones', 0), ('/comentarios/', 'Comentarios', 1), ('/publicaciones/', 'Publicaciones', 0),
            ('/instagram/comentarios/', 'Comentarios · Instagram', 7), ('/facebook/comentarios/', 'Comentarios Facebook', 5),
            ('/tiktok/comentarios/', 'Comentarios TikTok', 5), ('/instagram/publicaciones/', 'Publicaciones Instagram', 8),
            ('/facebook/publicaciones/', 'Publicaciones Facebook', 6), ('/whatsapp/analytics/', 'Analytics', 4),
        )}
        cls.mensajes = ModuloGrupo.objects.create(nombre='Mensajes', icono='fa fa-comments', prioridad=10)
        cls.mensajes.modulos.add(cls.modulos['/conversaciones/'], cls.modulos['/comentarios/'], cls.modulos['/whatsapp/analytics/'])
        cls.contenido = ModuloGrupo.objects.create(nombre='Contenido', icono='fa fa-photo-film', prioridad=20)
        cls.contenido.modulos.add(cls.modulos['/publicaciones/'])
        cls.rol_todo = cls.rol('Moderación', [url for url in cls.modulos if url != '/whatsapp/analytics/'],
                               cls.dueno, cls.supervisor, cls.asesor, cls.ajeno)
        cls.rol('Solo Instagram', ['/comentarios/', '/instagram/comentarios/'], cls.solo_instagram)
        cls.rol('Reportes', ['/whatsapp/analytics/'], cls.sin_modulo)
        cls.c1 = cls.comentario(cls.ig, 'ig-1', 'maria.lopez', '¿Hacen envíos a Cuenca?', 180)
        cls.c2 = cls.comentario(cls.ig, 'ig-1', 'pedro_ruiz', 'Precio por favor', 120, estado='respondido',
                                respuesta_texto='Te escribimos por interno.', respondido_por=cls.dueno,
                                respondido_en=AHORA - timedelta(minutes=100), dm_enviado=True)
        cls.c3 = cls.comentario(cls.ig, 'ig-1', 'cuenta.rara', 'Compra seguidores aquí', 60, estado='oculto')
        cls.c4 = cls.comentario(cls.ig, 'ig-1', 'ana.mora', 'Yo también quiero saber', 30, parent_id=cls.c1.comment_id)
        cls.c5 = cls.comentario(cls.ig, 'ig-2', 'luis', 'Qué buen reel', 10)
        cls.f1 = cls.comentario(cls.fb, 'pagina7_v1', 'Rosa Vera', '¿A qué hora abren?', 45)
        cls.f2 = cls.comentario(cls.fb, 'pagina7_p9', 'Carlos Paz', 'Excelente', 300, estado='respondido', respuesta_texto='Gracias')
        cls.t1 = cls.comentario(cls.tt, 'tt-1', 'tiktokera', 'Me encanta', 20)
        cls.ajeno_c = cls.comentario(cls.otra, 'ig-1', 'cliente.secreto', 'Dato privado de otra marca', 15)

    @classmethod
    def usuario(cls, nombre):
        return Usuario.objects.create(username=nombre, email=f'{nombre}@ejemplo.com', is_staff=True)

    @classmethod
    def sesion(cls, nombre, proveedor, usuario):
        return SesionWhatsApp.objects.create(nombre=nombre, proveedor=proveedor, estado='conectado', usuario=usuario,
                                             session_id=f'{proveedor}-{nombre}')

    @classmethod
    def rol(cls, nombre, urls, *usuarios):
        grupo = Group.objects.create(name=nombre)
        rol = GroupModulo.objects.get_or_create(group=grupo)[0]
        rol.modulos.add(*[cls.modulos[url] for url in urls])
        for usuario in usuarios:
            usuario.groups.add(grupo)
        return rol

    @classmethod
    def comentario(cls, sesion, media_id, autor, texto, minutos, **campos):
        canal = {'instagram': 'instagram', 'messenger': 'facebook', 'tiktok': 'tiktok'}[sesion.proveedor]
        total = ComentarioSocial.objects.count() + 1
        return ComentarioSocial.objects.create(
            sesion=sesion, canal=canal, comment_id=f'c{total}-{sesion.pk}', media_id=media_id, autor_username=autor,
            autor_external_id=f'autor{total}', texto=texto, fecha_comentario=AHORA - timedelta(minutes=minutos), **campos)

    def setUp(self):
        cache.clear()
        self.en_vivo = {
            self.ig.pk: {'publicaciones': [graph('ig-1'), graph('ig-2', 'VIDEO', 'REELS', media_url='https://cdn.ejemplo.com/ig-2.mp4',
                                                               thumbnail_url='https://cdn.ejemplo.com/ig-2.jpg')]},
            self.fb.pk: {'pagina': 'pagina7', 'publicaciones': [
                graph('pagina7_p9', superficie=None),
                graph('v1', 'VIDEO', 'REELS', media_url='', thumbnail_url='https://cdn.ejemplo.com/v1.jpg')]},
        }
        self.pedidas = []

        def en_vivo(cuentas, actualizar=False, plazo=None):
            self.pedidas.append((sorted(c.pk for c in cuentas), plazo))
            return {c.pk: self.en_vivo.get(c.pk, {'publicaciones': []}) for c in cuentas}

        self.servicio = Servicio()
        for parche in (mock.patch.object(pub, 'publicaciones_en_vivo', side_effect=en_vivo),
                       mock.patch('whatsapp.funciones_comentarios.service_por_canal', return_value=self.servicio),
                       mock.patch('whatsapp.view_comentarios.log')):
            parche.start()
            self.addCleanup(parche.stop)

    def entrar(self, usuario, csrf=False):
        cliente = Client(enforce_csrf_checks=csrf)
        cliente.force_login(usuario)
        return cliente

    def hilo(self, usuario, ruta='/comentarios/instagram/', **consulta):
        consulta.setdefault('cuenta', self.ig.pk)
        consulta.setdefault('publicacion', 'ig-1')
        return self.entrar(usuario).get(ruta, {'action': 'hilo', **consulta}, **XHR)


class PuntoDeLecturaTest(Base):
    def test_devuelve_la_publicacion_y_el_hilo_del_mas_antiguo_al_mas_reciente(self):
        respuesta = self.hilo(self.dueno)
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertFalse(datos['error'])
        self.assertEqual([m['id'] for m in datos['comentarios']], [self.c1.pk, self.c2.pk, self.c3.pk, self.c4.pk])
        self.assertEqual([m['autor'] for m in datos['comentarios']], ['@maria.lopez', '@pedro_ruiz', '@cuenta.rara', '@ana.mora'])
        self.assertEqual([m['estado_texto'] for m in datos['comentarios']], ['Nuevo', 'Respondido', 'Oculto', 'Nuevo'])
        self.assertEqual([m['hace'] for m in datos['comentarios']][:3], ['hace 3 h', 'hace 2 h', 'hace 1 h'])
        self.assertRegex(datos['comentarios'][3]['hace'], r'^hace 3\d min$')
        respondido = datos['comentarios'][1]
        self.assertEqual((respondido['respuesta'], respondido['respuesta_de'], respondido['mensaje_directo']),
                         ('Te escribimos por interno.', 'Tu respuesta', True))
        self.assertEqual((datos['comentarios'][3]['en_hilo'], datos['comentarios'][3]['responde_a']), (True, '@maria.lopez'))
        self.assertEqual(datos['pagina'], {'numero': 1, 'paginas': 1, 'total': 4, 'nuevos': 2, 'hay_anteriores': False,
                                           'hay_recientes': False})
        self.assertTrue(datos['acciones'])
        publicacion = datos['publicacion']
        self.assertEqual((publicacion['red'], publicacion['nombre_red'], publicacion['cuenta'], publicacion['cuenta_id']),
                         ('instagram', 'Instagram', 'Café Aurora IG', self.ig.pk))
        self.assertEqual((publicacion['imagen'], publicacion['texto'], publicacion['enlace'], publicacion['video']),
                         ('https://cdn.ejemplo.com/ig-1.jpg', 'Texto de ig-1', 'https://www.ejemplo.com/p/ig-1', ''))
        self.assertTrue(publicacion['fecha'] and publicacion['fecha_texto'])
        self.assertEqual(publicacion['aviso'], '')
        self.assertEqual(self.pedidas, [([self.ig.pk], ventana.PLAZO_VENTANA)])

    def test_reel_con_archivo_trae_el_video_y_sin_archivo_la_miniatura_con_enlace(self):
        reel = self.hilo(self.dueno, publicacion='ig-2').json()['publicacion']
        self.assertEqual((reel['tipo'], reel['nombre_tipo'], reel['video'], reel['imagen']),
                         ('reel', 'Reel', 'https://cdn.ejemplo.com/ig-2.mp4', 'https://cdn.ejemplo.com/ig-2.jpg'))
        facebook = self.hilo(self.dueno, '/comentarios/facebook/', cuenta=self.fb.pk, publicacion='v1').json()
        self.assertEqual((facebook['publicacion']['tipo'], facebook['publicacion']['video'], facebook['publicacion']['imagen'],
                          facebook['publicacion']['enlace']),
                         ('reel', '', 'https://cdn.ejemplo.com/v1.jpg', 'https://www.ejemplo.com/p/v1'))
        self.assertEqual([m['id'] for m in facebook['comentarios']], [self.f1.pk])
        self.assertEqual(facebook['comentarios'][0]['autor'], 'Rosa Vera')
        desde_la_lista = self.hilo(self.dueno, '/comentarios/facebook/', cuenta=self.fb.pk, publicacion='pagina7_v1',
                                   comentario=self.f1.pk).json()
        self.assertEqual((desde_la_lista['publicacion']['imagen'], desde_la_lista['elegido']),
                         ('https://cdn.ejemplo.com/v1.jpg', self.f1.pk))
        self.assertEqual([m['id'] for m in desde_la_lista['comentarios']], [self.f1.pk])

    def test_cuenta_ajena_inexistente_o_invalida_responden_igual_y_sin_datos(self):
        cuerpos = set()
        for cuenta in (self.otra.pk, 999999, 'x', '', '²', '9' * 30, '-1', self.tt.pk):
            respuesta = self.hilo(self.dueno, cuenta=cuenta)
            self.assertEqual(respuesta.status_code, 404, cuenta)
            self.assertNotIn('Dato privado', respuesta.content.decode())
            cuerpos.add(respuesta.content)
        self.assertEqual(cuerpos, {json.dumps({'error': True, 'message': 'Publicación no encontrada.'}).encode()})
        for consulta in ({'publicacion': ''}, {'publicacion': 'x' * 121}):
            self.assertEqual(self.hilo(self.dueno, **consulta).status_code, 404)
        self.assertEqual(self.pedidas, [])

    def test_el_hilo_de_mi_cuenta_no_mezcla_comentarios_de_otra_con_el_mismo_id_de_publicacion(self):
        propios = self.hilo(self.dueno).json()
        self.assertNotIn(self.ajeno_c.pk, [m['id'] for m in propios['comentarios']])
        ajenos = self.hilo(self.ajeno, cuenta=self.otra.pk).json()
        self.assertEqual([m['id'] for m in ajenos['comentarios']], [self.ajeno_c.pk])
        self.assertEqual(self.hilo(self.ajeno).status_code, 404)

    def test_alcance_el_de_la_lista_dueno_y_supervisor_si_asesor_no(self):
        self.assertEqual(self.hilo(self.supervisor).status_code, 200)
        antes = self.hilo(self.asesor, '/instagram/comentarios/')
        self.assertEqual(antes.status_code, 302)
        self.assertTrue(antes['Location'].startswith('/comentarios/instagram/?'), antes['Location'])
        self.assertEqual(self.hilo(self.asesor).status_code, 403)
        lista = self.entrar(self.asesor).get('/instagram/comentarios/', follow=True)
        self.assertEqual(lista.status_code, 200)
        self.assertNotIn('¿Hacen envíos a Cuenca?', lista.content.decode())
        self.assertNotIn('data-cv-comentario', lista.content.decode())

    def test_la_ruta_de_una_red_no_entrega_cuentas_de_otra_y_todas_si(self):
        self.assertEqual(self.hilo(self.dueno, '/comentarios/instagram/', cuenta=self.fb.pk, publicacion='pagina7_p9').status_code, 404)
        antes = self.hilo(self.dueno, '/instagram/comentarios/', cuenta=self.fb.pk, publicacion='pagina7_p9')
        self.assertEqual(antes.status_code, 302)
        self.assertTrue(antes['Location'].startswith('/comentarios/instagram/?'), antes['Location'])
        todas = self.hilo(self.dueno, '/comentarios/todas/', cuenta=self.fb.pk, publicacion='pagina7_p9')
        self.assertEqual((todas.status_code, [m['id'] for m in todas.json()['comentarios']]), (200, [self.f2.pk]))
        directa = self.hilo(self.dueno, '/comentarios/facebook/', cuenta=self.fb.pk, publicacion='pagina7_p9')
        self.assertEqual(directa.status_code, 200)

    def test_permisos_por_rol_los_de_la_lista(self):
        self.assertEqual(self.hilo(self.solo_instagram, '/comentarios/instagram/').status_code, 200)
        antes = self.hilo(self.solo_instagram, '/instagram/comentarios/')
        self.assertEqual(antes.status_code, 302)
        self.assertTrue(antes['Location'].startswith('/comentarios/instagram/?'), antes['Location'])
        casos = (
            (self.solo_instagram, '/comentarios/facebook/', self.fb.pk, 'pagina7_p9'),
            (self.solo_instagram, '/facebook/comentarios/', self.fb.pk, 'pagina7_p9'),
            (self.solo_instagram, '/comentarios/todas/', self.fb.pk, 'pagina7_p9'),
            (self.sin_modulo, '/comentarios/instagram/', self.ig.pk, 'ig-1'),
            (self.sin_modulo, '/instagram/comentarios/', self.ig.pk, 'ig-1'),
            (self.sin_modulo, '/comentarios/todas/', self.ig.pk, 'ig-1'),
        )
        for usuario, ruta, cuenta, publicacion in casos:
            respuesta = self.hilo(usuario, ruta, cuenta=cuenta, publicacion=publicacion)
            cuerpo = respuesta.content.decode()
            self.assertIn(respuesta.status_code, (302, 403), (usuario.username, ruta))
            self.assertNotIn('"comentarios"', cuerpo, (usuario.username, ruta))
            for texto in ('¿Hacen envíos a Cuenca?', 'Excelente'):
                self.assertNotIn(texto, cuerpo, (usuario.username, ruta))
        anonimo = Client().get('/comentarios/instagram/', {'action': 'hilo', 'cuenta': self.ig.pk, 'publicacion': 'ig-1'}, **XHR)
        self.assertEqual(anonimo.status_code, 302)

    def test_paginado_del_mas_reciente_hacia_atras_y_pagina_del_comentario_elegido(self):
        viejos = [self.comentario(self.ig, 'ig-9', f'autor{i}', f'Comentario {i}', 1000 - i) for i in range(65)]
        primera = self.hilo(self.dueno, publicacion='ig-9').json()
        self.assertEqual(primera['pagina'], {'numero': 1, 'paginas': 3, 'total': 65, 'nuevos': 65, 'hay_anteriores': True,
                                             'hay_recientes': False})
        self.assertEqual([m['id'] for m in primera['comentarios']], [c.pk for c in viejos[35:]])
        tercera = self.hilo(self.dueno, publicacion='ig-9', page=3, solo_hilo=1).json()
        self.assertEqual([m['id'] for m in tercera['comentarios']], [c.pk for c in viejos[:5]])
        self.assertNotIn('publicacion', tercera)
        self.assertEqual(tercera['pagina']['hay_recientes'], True)
        elegido = self.hilo(self.dueno, publicacion='ig-9', comentario=viejos[2].pk).json()
        self.assertEqual((elegido['pagina']['numero'], elegido['elegido']), (3, viejos[2].pk))
        self.assertIn(viejos[2].pk, [m['id'] for m in elegido['comentarios']])
        self.assertEqual(self.hilo(self.dueno, publicacion='ig-9', page=99).json()['pagina']['numero'], 3)
        de_otra = self.hilo(self.dueno, publicacion='ig-9', comentario=self.ajeno_c.pk).json()
        self.assertEqual((de_otra['pagina']['numero'], de_otra['elegido']), (1, None))

    def test_sin_consultas_por_comentario(self):
        def consultas(publicacion):
            cliente = self.entrar(self.dueno)
            with CaptureQueriesContext(connection) as capturadas:
                respuesta = cliente.get('/comentarios/instagram/', {'action': 'hilo', 'cuenta': self.ig.pk,
                                                                    'publicacion': publicacion}, **XHR)
            self.assertEqual(respuesta.status_code, 200)
            return len(capturadas), len(respuesta.json()['comentarios'])
        for i in range(30):
            self.comentario(self.ig, 'ig-8', f'autor{i}', f'Comentario {i}', 500 - i, estado='respondido',
                            respuesta_texto='Gracias', respondido_por=self.supervisor)
        con_uno, uno = consultas('ig-2')
        con_treinta, treinta = consultas('ig-8')
        self.assertEqual((uno, treinta), (1, 30))
        self.assertLessEqual(con_treinta, con_uno + 1)

    def test_publicacion_fuera_de_las_recientes_error_de_la_red_y_tiktok_avisan_sin_jerga(self):
        self.comentario(self.ig, 'ig-vieja', 'nostalgia', 'Qué recuerdos', 5)
        vieja = self.hilo(self.dueno, publicacion='ig-vieja').json()
        self.assertEqual((vieja['publicacion']['imagen'], vieja['publicacion']['aviso']), ('', ventana.SIN_VISTA_PREVIA))
        self.assertEqual(len(vieja['comentarios']), 1)
        self.en_vivo[self.ig.pk] = {'error': 'Falta un permiso o la app no tiene acceso'}
        aviso = self.hilo(self.dueno).json()['publicacion']['aviso']
        self.assertIn('le falta un permiso de Meta', aviso)
        for jerga in ('la app', 'Token', 'token', 'OAuth', '#'):
            self.assertNotIn(jerga, aviso)
        self.en_vivo[self.ig.pk] = {'error': 'Token inválido o expirado'}
        self.assertIn('venció', self.hilo(self.dueno).json()['publicacion']['aviso'])
        self.assertEqual(len(self.hilo(self.dueno).json()['comentarios']), 4)
        tiktok = self.hilo(self.dueno, '/comentarios/tiktok/', cuenta=self.tt.pk, publicacion='tt-1').json()
        self.assertEqual((tiktok['acciones'], tiktok['sin_acciones']), (False, ventana.SIN_ACCIONES))
        self.assertIn('TikTok todavía no entrega la vista previa', tiktok['publicacion']['aviso'])
        self.assertEqual([m['autor'] for m in tiktok['comentarios']], ['@tiktokera'])

    def test_un_fallo_al_pedir_la_publicacion_no_impide_leer_el_hilo(self):
        with mock.patch.object(pub, 'publicaciones_en_vivo', side_effect=RuntimeError('token=EAAsecreto')):
            respuesta = self.hilo(self.dueno)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.json()['comentarios']), 4)
        self.assertNotIn('EAAsecreto', respuesta.content.decode())
        self.assertIn('No pudimos traer la vista previa', respuesta.json()['publicacion']['aviso'])


class AccionesDesdeLaVentanaTest(Base):
    def token(self, cliente):
        cliente.get('/comentarios/instagram/')
        return cliente.cookies['csrftoken'].value

    def test_sin_csrf_se_rechaza_y_no_llama_a_la_red(self):
        cliente = self.entrar(self.dueno, csrf=True)
        respuesta = cliente.post('/comentarios/instagram/', {'action': 'responder', 'pk': self.c1.pk, 'texto': 'Hola'}, **XHR)
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.servicio.llamadas, [])
        self.assertEqual(ComentarioSocial.objects.get(pk=self.c1.pk).estado, 'nuevo')

    def test_responder_ocultar_mostrar_y_mensaje_directo_con_csrf(self):
        cliente = self.entrar(self.dueno, csrf=True)
        token = self.token(cliente)

        def enviar(**datos):
            return cliente.post('/comentarios/instagram/', {**datos, 'csrfmiddlewaretoken': token}, **XHR).json()

        self.assertEqual(enviar(action='responder', pk=self.c1.pk, texto='Sí, a todo el país.'),
                         {'error': False, 'message': 'Respuesta publicada.', 'reload': True})
        c1 = ComentarioSocial.objects.get(pk=self.c1.pk)
        self.assertEqual((c1.estado, c1.respuesta_texto, c1.respondido_por_id), ('respondido', 'Sí, a todo el país.', self.dueno.pk))
        self.assertFalse(enviar(action='ocultar', pk=self.c4.pk)['error'])
        self.assertEqual(ComentarioSocial.objects.get(pk=self.c4.pk).estado, 'oculto')
        self.assertFalse(enviar(action='mostrar', pk=self.c3.pk)['error'])
        self.assertEqual(ComentarioSocial.objects.get(pk=self.c3.pk).estado, 'nuevo')
        directo = enviar(action='enviar_dm', pk=self.c4.pk, texto='Te cuento por aquí')
        self.assertEqual((directo['error'], directo['message']),
                         (False, 'Mensaje directo enviado. Cuando el autor responda, la conversación aparecerá en Conversaciones.'))
        self.assertTrue(ComentarioSocial.objects.get(pk=self.c4.pk).dm_enviado)
        self.assertEqual([llamada[0] for llamada in self.servicio.llamadas], ['responder', 'ocultar', 'mostrar', 'enviar_dm'])
        self.assertEqual(self.servicio.llamadas[0], ('responder', self.ig.session_id, self.c1.comment_id, 'Sí, a todo el país.'))
        hilo = self.hilo(self.dueno, comentario=self.c1.pk, solo_hilo=1).json()
        primero = next(m for m in hilo['comentarios'] if m['id'] == self.c1.pk)
        self.assertEqual((primero['estado'], primero['respuesta'], primero['respuesta_de']),
                         ('respondido', 'Sí, a todo el país.', 'Tu respuesta'))

    def test_comentario_ajeno_inexistente_o_sin_texto_no_llegan_a_la_red(self):
        cliente = self.entrar(self.dueno)
        for pk in (self.ajeno_c.pk, 999999, 'x'):
            self.assertEqual(cliente.post('/comentarios/instagram/', {'action': 'ocultar', 'pk': pk}).json(),
                             {'error': True, 'message': 'Comentario no encontrado.'})
        self.assertEqual(cliente.post('/comentarios/instagram/', {'action': 'responder', 'pk': self.c1.pk, 'texto': '  '}).json(),
                         {'error': True, 'message': 'Escribe la respuesta.'})
        self.assertEqual(cliente.post('/comentarios/tiktok/', {'action': 'responder', 'pk': self.t1.pk, 'texto': 'Hola'}).json(),
                         {'error': True, 'message': 'Esta red todavía no permite esta acción.'})
        antes = self.entrar(self.asesor).post('/instagram/comentarios/', {'action': 'ocultar', 'pk': self.c1.pk})
        self.assertEqual((antes.status_code, antes['Location']), (302, '/comentarios/instagram/'))
        self.assertEqual(self.entrar(self.asesor).post('/comentarios/instagram/', {'action': 'ocultar', 'pk': self.c1.pk}).status_code, 403)
        self.assertEqual(self.servicio.llamadas, [])
        self.assertEqual(ComentarioSocial.objects.get(pk=self.ajeno_c.pk).estado, 'nuevo')

    def test_si_falta_el_permiso_de_meta_el_mensaje_es_claro_y_sin_el_error_crudo(self):
        self.servicio.respuesta = {'success': False, 'status': 400, 'error': dict(ERROR_PERMISO)}
        cliente = self.entrar(self.dueno)
        for accion, inicio, que in (('responder', 'No se pudo responder. ', 'responder comentarios'),
                                    ('ocultar', 'No se pudo ocultar. ', 'ocultar comentarios'),
                                    ('enviar_dm', 'No se pudo enviar el mensaje directo. ', 'enviar mensajes directos')):
            datos = cliente.post('/comentarios/instagram/', {'action': accion, 'pk': self.c1.pk, 'texto': 'Hola'}).json()
            self.assertTrue(datos['error'])
            self.assertTrue(datos['message'].startswith(inicio), datos['message'])
            self.assertIn(f'le falta un permiso de Meta para {que}', datos['message'])
            self.assertIn('Conectar redes', datos['message'])
            for crudo in ('OAuthException', '#200', 'fbtrace', 'AbC123', '{', 'code', 'Permissions error'):
                self.assertNotIn(crudo, datos['message'])
        self.assertEqual(ComentarioSocial.objects.get(pk=self.c1.pk).estado, 'nuevo')


class MotivoYTextosTest(SimpleTestCase):
    def test_motivo_claro_por_causa(self):
        casos = (
            ('responder', {'code': 190, 'message': 'Error validating access token'}, 'Vuelve a conectar la cuenta'),
            ('ocultar', {'code': 10, 'message': 'Application does not have permission'}, 'le falta un permiso de Meta para ocultar comentarios'),
            ('mostrar', {'code': 200}, 'volver a mostrar comentarios'),
            ('responder', {'code': 4}, 'esperar unos minutos'),
            ('responder', {'code': 368}, 'restringió temporalmente'),
            ('responder', {'code': 100, 'message': 'Unsupported post request'}, 'ya no existe en la red'),
            ('responder', {'code': 100, 'error_subcode': 33, 'message': 'Unsupported post request'}, 'no admite esta acción'),
            ('ocultar', {'code': 200, 'error_subcode': 33}, 'le falta un permiso de Meta para ocultar comentarios'),
            ('enviar_dm', {'code': 100}, '7 días'),
            ('enviar_dm', {'code': 10, 'error_subcode': 2018278, 'message': 'This message is sent outside of allowed window'}, '7 días'),
            ('enviar_dm', {'code': 551}, '7 días'),
            ('responder', {'code': 1, 'message': 'An unknown error occurred'}, 'Meta no aceptó la acción'),
            ('responder', 'config_instagram_no_encontrada', 'no tiene guardada su conexión'),
            ('responder', 'HTTPSConnectionPool(host=graph.facebook.com): Read timed out', 'No pudimos comunicarnos con Meta'),
            ('responder', None, 'No pudimos comunicarnos con Meta'),
        )
        for accion, error, esperado in casos:
            mensaje = ventana.motivo_claro(accion, error)
            self.assertIn(esperado, mensaje, (accion, error))
            for crudo in ('OAuth', 'Unsupported', 'unknown', 'HTTPS', 'graph.facebook', 'config_', '(#', 'access token'):
                self.assertNotIn(crudo, mensaje, (accion, error))

    def test_hora_relativa(self):
        ahora = datetime(2026, 11, 28, 12, 0)
        casos = ((timedelta(seconds=20), 'ahora'), (timedelta(minutes=5), 'hace 5 min'), (timedelta(hours=3, minutes=10), 'hace 3 h'),
                 (timedelta(days=1, hours=2), 'ayer'), (timedelta(days=4), 'hace 4 días'), (timedelta(seconds=-30), 'ahora'))
        for diferencia, esperado in casos:
            self.assertEqual(ventana.hace(ahora - diferencia, ahora), esperado)
        self.assertEqual(ventana.hace(None, ahora), '')
        self.assertRegex(ventana.hace(datetime(2026, 11, 2, 9, 0), ahora), r'^2 \w+\.?$')
        self.assertRegex(ventana.hace(datetime(2025, 3, 2, 9, 0), ahora), r'^2 \w+\.? 2025$')

    def test_como_se_nombra_al_autor(self):
        def autor(canal, usuario, externo=''):
            return ventana.nombre_autor(mock.Mock(canal=canal, autor_username=usuario, autor_external_id=externo))
        self.assertEqual(autor('instagram', 'maria.lopez'), '@maria.lopez')
        self.assertEqual(autor('facebook', 'Rosa Vera'), 'Rosa Vera')
        self.assertEqual(autor('tiktok', '@yaconarroba'), '@yaconarroba')
        self.assertEqual(autor('instagram', '', '17841400'), '@17841400')
        self.assertEqual(autor('instagram', '', ''), 'Alguien')

    def test_id_de_comentarios_de_reels_y_videos_de_facebook(self):
        self.assertEqual(pub.id_de_comentarios('facebook', 'v1', 'VIDEO', 'pagina7'), 'pagina7_v1')
        self.assertEqual(pub.id_de_comentarios('facebook', 'pagina7_p9', 'IMAGE', 'pagina7'), 'pagina7_p9')
        self.assertEqual(pub.id_de_comentarios('facebook', 'v1', 'VIDEO', ''), 'v1')
        self.assertEqual(pub.id_de_comentarios('instagram', 'ig-2', 'VIDEO', 'pagina7'), 'ig-2')


class NuevosPorPublicacionTest(Base):
    def publicaciones(self):
        return pub.listado(self.dueno, None, [self.ig, self.fb], 'publicaciones')

    def test_conteo_agrupado_de_nuevos_por_publicacion_en_una_sola_consulta(self):
        normales = [pub.normalizar('instagram', self.ig, graph('ig-1'), self.dueno),
                    pub.normalizar('instagram', self.ig, graph('ig-2', 'VIDEO', 'REELS'), self.dueno),
                    pub.normalizar('instagram', self.ig, graph('ig-sin'), self.dueno),
                    pub.normalizar('facebook', self.fb, graph('v1', 'VIDEO', 'REELS'), self.dueno, 'pagina7'),
                    pub.normalizar('facebook', self.fb, graph('pagina7_p9', superficie=None), self.dueno, 'pagina7'),
                    pub.normalizar('instagram', self.otra, graph('ig-1'), self.ajeno)]
        with self.assertNumQueries(1):
            pub.anotar_comentarios(normales)
        self.assertEqual([(p['id'], p['comentarios_crm'], p['comentarios_nuevos']) for p in normales],
                         [('ig-1', 4, 2), ('ig-2', 1, 1), ('ig-sin', 0, 0), ('v1', 1, 1), ('pagina7_p9', 1, 0), ('ig-1', 1, 1)])
        ComentarioSocial.objects.filter(pk=self.c1.pk).update(status=False)
        pub.anotar_comentarios(normales[:1])
        self.assertEqual((normales[0]['comentarios_crm'], normales[0]['comentarios_nuevos']), (3, 1))

    def test_la_columna_comentarios_no_queda_por_debajo_de_los_del_crm(self):
        atrasada = pub.normalizar('instagram', self.ig, graph('ig-1'), self.dueno)
        atrasada['comentarios'] = 0
        al_dia = pub.normalizar('instagram', self.ig, graph('ig-1'), self.dueno)
        al_dia['comentarios'] = 9
        sin_dato = pub.normalizar('instagram', self.ig, graph('ig-1'), self.dueno)
        sin_dato['comentarios'] = None
        pub.anotar_comentarios([atrasada, al_dia, sin_dato])
        self.assertEqual([p['comentarios'] for p in (atrasada, al_dia, sin_dato)], [4, 9, None])

    def test_listado_marca_las_que_tienen_nuevos_y_el_filtro_deja_solo_esas(self):
        todas = self.publicaciones()
        self.assertEqual({p['id']: p['comentarios_nuevos'] for p in todas['publicaciones']}, {'ig-1': 2, 'pagina7_p9': 0})
        self.assertEqual(todas['con_nuevos'], 1)
        filtradas = pub.listado(self.dueno, None, [self.ig, self.fb], 'publicaciones', solo_nuevos=True)
        self.assertEqual([p['id'] for p in filtradas['publicaciones']], ['ig-1'])
        self.assertEqual(filtradas['totales'], {'publicaciones': 1, 'reels': 2, 'videos': 0, 'historias': 0})
        reels = pub.listado(self.dueno, None, [self.ig, self.fb], 'reels')
        self.assertEqual({p['id']: (p['comentarios_nuevos'], p['url_ventana']) for p in reels['publicaciones']},
                         {'ig-2': (1, '/comentarios/instagram/'), 'v1': (1, '/comentarios/facebook/')})

    def test_la_pantalla_muestra_la_insignia_abre_la_ventana_y_filtra(self):
        cliente = self.entrar(self.dueno)
        respuesta = cliente.get('/publicaciones/todas/')
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertRegex(html, r'pub-fila-nuevos"><i class="fa fa-comment" aria-hidden="true"></i>2 nuevos<')
        self.assertIn(f'data-cv-url="/comentarios/instagram/" data-cv-cuenta="{self.ig.pk}" data-cv-publicacion="ig-1"', html)
        self.assertIn(f'data-cv-url="/comentarios/facebook/" data-cv-cuenta="{self.fb.pk}" data-cv-publicacion="pagina7_p9"', html)
        self.assertEqual(html.count('class="pub-media-abrir" data-cv-abrir'), 2)
        self.assertIn('id="cv-ventana"', html)
        self.assertIn('/static/js/whatsapp/comentarios_ventana.js?v', html)
        self.assertIn('Con comentarios nuevos (1)', html)
        self.assertRegex(html, r'href="/comentarios/"[^>]*><i class="fa fa-comments" aria-hidden="true"></i><span>Comentarios</span>'
                               r'<span class="pub-segmento-total pub-segmento-nuevos">5<')
        filtrada = cliente.get('/publicaciones/todas/', {'comentarios': 'nuevos'}).content.decode()
        self.assertIn('data-cv-publicacion="ig-1"', filtrada)
        self.assertNotIn('data-cv-publicacion="pagina7_p9"', filtrada)
        reels = cliente.get('/publicaciones/todas/reels/').content.decode()
        for publicacion in ('ig-2', 'v1'):
            self.assertIn(f'data-cv-publicacion="{publicacion}"', reels)
        self.assertEqual(reels.count('>1 nuevo<'), 2)

    def test_vistas_y_crecimiento_de_las_fotos_diarias_en_una_sola_consulta(self):
        from whatsapp.models import MetricaPublicacionDia
        hoy = AHORA.date()
        for dias, me_gusta, vistas, alcance in ((6, 1, 50, None), (2, 3, None, 80), (0, 8, 120, None)):
            MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='ig-1',
                                                 fecha=hoy - timedelta(days=dias), me_gusta=me_gusta, comentarios=1)
            MetricaPublicacionDia.objects.filter(publicacion_id='ig-1', fecha=hoy - timedelta(days=dias)).update(
                vistas=vistas, alcance=alcance)
        MetricaPublicacionDia.objects.create(sesion=self.fb, red='facebook', publicacion_id='ig-1', fecha=hoy, vistas=999)
        publicaciones = [pub.normalizar('instagram', self.ig, graph('ig-1'), self.dueno),
                         pub.normalizar('instagram', self.ig, graph('ig-2', timestamp='2020-01-01T00:00:00+0000'),
                                        self.dueno)]
        with self.assertNumQueries(1):
            pub.anotar_metricas(publicaciones, hoy=hoy)
        self.assertEqual([(p['vistas'], p['crecimiento']) for p in publicaciones], [(120, 13 - 4), (None, 0)])
        with self.assertNumQueries(0):
            pub.anotar_metricas([dict(publicaciones[0], segmento='historias')], hoy=hoy)

    def test_segmento_comentarios_segun_el_rol(self):
        todo = ['/instagram/comentarios/', '/facebook/comentarios/', '/tiktok/comentarios/', '/instagram/publicaciones/']
        with self.assertNumQueries(1):
            segmento = pub.segmento_comentarios(self.dueno, todo, 'todas')
        self.assertEqual((segmento['url'], segmento['nuevos'], segmento['activo']), ('/comentarios/', 5, False))
        self.assertEqual(pub.segmento_comentarios(self.dueno, todo, 'instagram')['url'], '/comentarios/instagram/')
        self.assertEqual(pub.segmento_comentarios(self.dueno, todo, 'instagram')['nuevos'], 3)
        self.assertEqual(pub.segmento_comentarios(self.dueno, ['/facebook/comentarios/'], 'instagram')['url'], '/comentarios/')
        self.assertIsNone(pub.segmento_comentarios(self.dueno, ['/instagram/publicaciones/'], 'instagram'))
        with self.assertNumQueries(0):
            self.assertIsNone(pub.segmento_comentarios(self.dueno, (), 'todas'))
            en_vivo = pub.segmento_comentarios(self.dueno, ['/youtube/comentarios/'], 'youtube')
        self.assertEqual((en_vivo['url'], en_vivo['nuevos']), ('/comentarios/youtube/', None))


class BandejaDeComentariosTest(Base):
    def test_lista_como_bandeja_en_orden_de_llegada_con_miniatura_y_dentro_de_publicaciones(self):
        respuesta = self.entrar(self.dueno).get('/comentarios/todas/')
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        orden = [int(pk) for pk in re.findall(r'data-cv-comentario="(\d+)"', html)]
        self.assertEqual(orden, [c.pk for c in (self.c5, self.t1, self.c1, self.f1, self.c3, self.c2, self.f2)])
        self.assertNotIn('Dato privado', html)
        self.assertIn(f'data-cv-url="/comentarios/todas/" data-cv-cuenta="{self.ig.pk}" data-cv-publicacion="ig-1" '
                      f'data-cv-comentario="{self.c1.pk}"', html)
        self.assertIn('<img src="https://cdn.ejemplo.com/ig-1.jpg" alt=""', html)
        self.assertIn('<img src="https://cdn.ejemplo.com/v1.jpg" alt=""', html)
        self.assertIn('@maria.lopez<span class="visually-hidden">: abrir la publicación y sus comentarios</span>', html)
        self.assertIn('Rosa Vera<span', html)
        self.assertIn('cv-insignia cv-insignia-nuevo">Sin responder<', html)
        self.assertIn('cv-insignia cv-insignia-oculto">Oculto<', html)
        self.assertIn('Mensaje directo enviado', html)
        self.assertIn('<span>Fecha y hora</span>', html)
        self.assertIn('Esperando tu respuesta', html)
        self.assertIn('/static/css/whatsapp/comentarios_tabla.css?v1.1', html)
        self.assertRegex(html, r'href="/publicaciones/todas/"[^>]*><i class="fa fa-images" aria-hidden="true"></i><span>Publicaciones</span></a>')
        self.assertRegex(html, r'pub-segmento active" href="/comentarios/todas/" aria-current="page">'
                               r'<i class="fa fa-comments" aria-hidden="true"></i><span>Comentarios</span></a>')
        self.assertEqual(re.findall(r'com-estado(?: active)?" href="([^"]+)"[^>]*>(\w+)<span class="com-estado-total">(\d+)<', html),
                         [('/comentarios/todas/', 'Todos', '7'), ('/comentarios/todas/?estado=nuevo', 'Nuevos', '4'),
                          ('/comentarios/todas/?estado=respondido', 'Respondidos', '2'),
                          ('/comentarios/todas/?estado=oculto', 'Ocultos', '1')])
        self.assertIn('id="cv-ventana"', html)
        self.assertEqual(self.pedidas, [([self.ig.pk, self.fb.pk], ventana.PLAZO_MINIATURAS)])
        pantalla = html[html.index('com-bandeja'):html.index('id="cv-ventana"')]
        for viejo in ('<table', 'Canal', 'alert-info', 'text-primary', 'text-success', 'bg-info', 'modalRespuesta', 'DM enviado',
                      'un DM', 'inbox'):
            self.assertNotIn(viejo, pantalla, viejo)

    def test_si_el_cliente_vuelve_a_escribir_queda_sin_responder_y_sube_por_su_ultimo_mensaje(self):
        hijo = self.comentario(self.ig, 'ig-1', 'pedro_ruiz', 'No me llegó nada', 5, parent_id=self.c2.comment_id)
        cliente = self.entrar(self.dueno)
        html = cliente.get('/comentarios/todas/').content.decode()
        orden = [int(pk) for pk in re.findall(r'data-cv-comentario="(\d+)"', html)]
        self.assertEqual(orden[:2], [self.c2.pk, self.c5.pk])
        self.assertNotIn(hijo.pk, orden)
        fila = html[html.index(f'data-cv-comentario="{self.c2.pk}"'):]
        fila = fila[:fila.index('</li>')]
        self.assertIn('cv-insignia cv-insignia-nuevo">Sin responder<', fila)
        self.assertIn('El cliente volvió a escribir:', fila)
        self.assertIn('class="btn btn-primary com-tboton"', fila)
        self.assertIn('Comentó', fila)
        self.assertEqual(re.findall(r'com-estado(?: active)?" href="[^"]+"[^>]*>(\w+)<span class="com-estado-total">(\d+)<', html),
                         [('Todos', '7'), ('Nuevos', '5'), ('Respondidos', '1'), ('Ocultos', '1')])
        pendientes = cliente.get('/comentarios/todas/?estado=nuevo').content.decode()
        self.assertIn(f'data-cv-comentario="{self.c2.pk}"', pendientes)
        respondidos = cliente.get('/comentarios/todas/?estado=respondido').content.decode()
        self.assertEqual([int(pk) for pk in re.findall(r'data-cv-comentario="(\d+)"', respondidos)], [self.f2.pk])

    def test_una_respuesta_del_hilo_no_es_fila_propia_pero_una_huerfana_si(self):
        cliente = self.entrar(self.dueno)
        html = cliente.get('/comentarios/todas/').content.decode()
        orden = [int(pk) for pk in re.findall(r'data-cv-comentario="(\d+)"', html)]
        self.assertNotIn(self.c4.pk, orden)
        fila = html[html.index(f'data-cv-comentario="{self.c1.pk}"'):]
        self.assertIn('Yo también quiero saber', fila[:fila.index('</li>')])
        huerfana = self.comentario(self.ig, 'ig-1', 'sin.raiz', 'Respuesta a un comentario que no guardamos', 1,
                                   parent_id='raiz-que-no-existe')
        html = cliente.get('/comentarios/todas/?estado=nuevo').content.decode()
        orden = [int(pk) for pk in re.findall(r'data-cv-comentario="(\d+)"', html)]
        self.assertEqual(orden[0], huerfana.pk)
        self.assertNotIn(self.c4.pk, orden)

    def test_filtros_por_estado_cuenta_y_texto(self):
        cliente = self.entrar(self.dueno)

        def filas(**consulta):
            html = cliente.get('/comentarios/todas/', consulta).content.decode()
            return [int(pk) for pk in re.findall(r'data-cv-comentario="(\d+)"', html)]

        self.assertEqual(filas(estado='respondido'), [self.c2.pk, self.f2.pk])
        self.assertEqual(filas(sesion=self.fb.pk), [self.f1.pk, self.f2.pk])
        self.assertEqual(filas(criterio='envíos'), [self.c1.pk])
        self.assertEqual(filas(criterio='ig-1', sesion=self.ig.pk, estado='nuevo'), [self.c1.pk])
        self.assertEqual(filas(sesion=self.otra.pk), [])
        self.assertEqual(filas(estado='inventado'), filas())
        vacia = cliente.get('/comentarios/todas/', {'criterio': 'nadie-dijo-esto'}).content.decode()
        self.assertIn('No hay comentarios con estos filtros.', vacia)

    def test_las_urls_de_antes_llevan_a_la_lista_de_su_red(self):
        cliente = self.entrar(self.dueno)
        for ruta, propio, de_otra_red in (('/instagram/comentarios/', self.c1, self.f1), ('/facebook/comentarios/', self.f1, self.c1),
                                          ('/tiktok/comentarios/', self.t1, self.c1), ('/comentarios/instagram/', self.c1, self.t1),
                                          ('/comentarios/facebook/', self.f2, self.c1), ('/comentarios/tiktok/', self.t1, self.f1)):
            respuesta = cliente.get(ruta)
            if not ruta.startswith('/comentarios/'):
                red = ruta.split('/')[1]
                self.assertEqual((respuesta.status_code, respuesta['Location']), (302, f'/comentarios/{red}/'), ruta)
                ruta = f'/comentarios/{red}/'
                respuesta = cliente.get(ruta)
            self.assertEqual(respuesta.status_code, 200, ruta)
            html = respuesta.content.decode()
            self.assertIn(f'data-cv-comentario="{propio.pk}"', html, ruta)
            self.assertNotIn(f'data-cv-comentario="{de_otra_red.pk}"', html, ruta)
            self.assertIn(f'data-cv-url="{ruta}"', html, ruta)
        raiz = cliente.get('/comentarios/')
        self.assertEqual((raiz.status_code, raiz['Location']), (302, '/comentarios/todas/'))
        desde_tarjeta = cliente.get('/comentarios/instagram/', {'criterio': 'ig-2', 'sesion': self.ig.pk}).content.decode()
        self.assertEqual(re.findall(r'data-cv-comentario="(\d+)"', desde_tarjeta), [str(self.c5.pk)])

    def test_sin_consultas_por_fila(self):
        cliente = self.entrar(self.dueno)
        with CaptureQueriesContext(connection) as pocas:
            cliente.get('/comentarios/instagram/', {'criterio': 'ig-2'})
        for i in range(20):
            self.comentario(self.ig, 'ig-1', f'autor{i}', f'Otro comentario {i}', 400 + i)
        with CaptureQueriesContext(connection) as muchas:
            html = cliente.get('/comentarios/instagram/').content.decode()
        self.assertEqual(html.count('data-cv-comentario='), 24)
        self.assertLessEqual(len(muchas), len(pocas) + 1)


class MenuTest(Base):
    def test_comentarios_va_con_publicaciones_en_las_reglas_y_en_la_semilla(self):
        from seguridad.management.commands.seed_modulos import SECCIONES
        for url in ('/comentarios/', '/comentarios/todas/', '/instagram/comentarios/', '/youtube/comentarios/'):
            self.assertEqual(etapas.seccion_de_url(url), etapas.MENSAJES_Y_PUBLICACIONES, url)
        for url in ('/conversaciones/', '/instagram/reglas-comentarios/', '/facebook/reglas-comentarios/'):
            self.assertEqual(etapas.seccion_de_url(url), etapas.MENSAJES_Y_PUBLICACIONES, url)
        menu = {s['nombre']: [m[0] for m in sorted(s['modulos'], key=lambda m: m[2])] for s in SECCIONES}
        # Desde el 2026-12-05 Mensajes y Contenido son una sola sección: Comentarios va al final, después de Publicaciones.
        self.assertEqual(menu[etapas.MENSAJES_Y_PUBLICACIONES][-1], '/comentarios/')
        self.assertLess(menu[etapas.MENSAJES_Y_PUBLICACIONES].index('/publicaciones/'),
                        menu[etapas.MENSAJES_Y_PUBLICACIONES].index('/comentarios/'))
        self.assertTrue(etapas.entrada_visible('/comentarios/', {'tiktok'}))
        self.assertFalse(etapas.entrada_visible('/comentarios/', {'whatsapp'}))

    def test_script_vista_previa_aplicar_con_respaldo_idempotente_y_revertir(self):
        from scripts import mover_menu_comentarios as script
        directorio = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directorio, True)
        self.assertEqual(script.DIRECTORIO_RESPALDO, '/home/fastchat/respaldos/menu')
        entrada = self.modulos['/comentarios/']
        Modulo.objects.filter(pk=entrada.pk).update(orden=3)
        roles_antes = {rol.pk: sorted(rol.modulos.values_list('id', flat=True)) for rol in GroupModulo.objects.all()}
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            script.mostrar(script.plan())
        self.assertIn('Esto es lo que pasará: sale de Mensajes y entra en Contenido.', salida.getvalue())
        self.assertIn('Los permisos de los roles no cambian.', salida.getvalue())
        self.assertEqual(os.listdir(directorio), [])
        self.assertIn(entrada, self.mensajes.modulos.all())
        self.assertNotIn(entrada, self.contenido.modulos.all())

        ruta = script.aplicar(script.plan(), directorio)
        self.assertTrue(ruta.startswith(directorio))
        self.assertNotIn(entrada, self.mensajes.modulos.all())
        self.assertIn(entrada, self.contenido.modulos.all())
        self.assertEqual([m.url for m in self.contenido.modulos_activos()], ['/publicaciones/', '/comentarios/'])
        self.assertEqual(Modulo.objects.get(pk=entrada.pk).orden, 8)
        self.assertIn(self.modulos['/conversaciones/'], self.mensajes.modulos.all())
        self.assertEqual({rol.pk: sorted(rol.modulos.values_list('id', flat=True)) for rol in GroupModulo.objects.all()}, roles_antes)
        with open(ruta, encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        self.assertEqual((respaldo['aplicado'], respaldo['secciones'], respaldo['orden'], respaldo['destino']),
                         (True, [self.mensajes.pk], 3, self.contenido.pk))

        self.assertIsNone(script.aplicar(script.plan(), directorio))
        self.assertEqual(os.listdir(directorio), [os.path.basename(ruta)])
        with contextlib.redirect_stdout(io.StringIO()) as segunda:
            script.mostrar(script.plan())
        self.assertIn('Nada que hacer', segunda.getvalue())

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(script.revertir(ruta))
        self.assertIn(entrada, self.mensajes.modulos.all())
        self.assertNotIn(entrada, self.contenido.modulos.all())
        self.assertEqual(Modulo.objects.get(pk=entrada.pk).orden, 3)
        self.assertEqual({rol.pk: sorted(rol.modulos.values_list('id', flat=True)) for rol in GroupModulo.objects.all()}, roles_antes)

    def test_script_no_aplica_sin_la_entrada_o_sin_la_seccion_y_no_revierte_un_respaldo_a_medias(self):
        from scripts import mover_menu_comentarios as script
        directorio = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directorio, True)
        Modulo.objects.filter(url='/comentarios/').update(status=False)
        with self.assertRaises(SystemExit):
            script.aplicar(script.plan(), directorio)
        Modulo.objects.filter(url='/comentarios/').update(status=True)
        ModuloGrupo.objects.filter(pk=self.contenido.pk).update(status=False)
        with self.assertRaises(SystemExit):
            script.aplicar(script.plan(), directorio)
        self.assertEqual(os.listdir(directorio), [])
        a_medias = os.path.join(directorio, 'a_medias.json')
        with open(a_medias, 'w', encoding='utf-8') as archivo:
            json.dump({'aplicado': False, 'modulo_id': self.modulos['/comentarios/'].pk, 'secciones': [], 'orden': 9}, archivo)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(script.revertir(a_medias))
        self.assertIn(self.modulos['/comentarios/'], self.mensajes.modulos.all())

    def test_despues_de_mover_el_menu_pinta_comentarios_junto_a_publicaciones_y_lo_marca_activo(self):
        from scripts import mover_menu_comentarios as script
        from seguridad import migas
        directorio = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directorio, True)
        script.aplicar(script.plan(), directorio)
        secciones = list(ModuloGrupo.objects.filter(status=True).order_by('prioridad'))
        self.assertEqual([s.nombre for s in secciones if s.modulos.filter(url='/comentarios/').exists()], ['Contenido'])
        entradas = etapas.presentar_entradas_menu(list(self.contenido.modulos_activos()), True, ruta='/comentarios/todas/')
        self.assertEqual([(m.nombre_menu, m.activo_menu) for m in entradas], [('Publicaciones', False), ('Comentarios', True)])
        en_mensajes = etapas.presentar_entradas_menu(list(self.mensajes.modulos_activos()), True, ruta='/comentarios/todas/')
        self.assertEqual([(m.nombre_menu, m.activo_menu) for m in en_mensajes], [('Conversaciones', False), ('Analítica de mensajes', False)])
        filas = [{'id': m.id, 'url': m.url, 'nombre': m.nombre} for m in self.modulos.values()]
        modulo = migas.modulo_mas_especifico('/comentarios/todas/', [f for f in filas if '/comentarios/todas/'.startswith(f['url'])])
        self.assertEqual(migas.seccion_del_modulo(ModuloGrupo.objects.filter(status=True), modulo), 'Contenido')


class ReglasDelRepositorioTest(SimpleTestCase):
    def test_run_checks_sin_errores(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])

    def test_plantillas_css_y_js_sin_comentarios_estilos_sueltos_celeste_ni_outline(self):
        for ruta in ARCHIVOS:
            texto = leer(ruta)
            for prohibido in ('<style', 'style="', '{#', '<!--', '/*', '{% static', '{% load static', 'btn-outline', '00cdff',
                              'bg-info', 'alert-info', 'btn-info', '--bs-primary', '--fc-marca', '--fc-accion', 'tenés',
                              'podés', 'querés', 'escribí', 'elegí', 'hacé', '!important'):
                self.assertNotIn(prohibido, texto, (ruta, prohibido))
            if ruta.endswith(('.js', '.css')):
                self.assertIsNone(re.search(r'(^|\s)//', texto), ruta)
            for enlace in re.findall(r'(?:href|src)="(/static/[^"]+\.(?:css|js)[^"]*)"', texto):
                self.assertRegex(enlace, r'\.(css|js)\?v\d', ruta)
        for ruta in ARCHIVOS[:5]:
            for palabra in ('Canal', 'canal ', 'sesión', 'Sesión', ' DM', 'inbox'):
                self.assertNotIn(palabra, re.sub(r'\{[%{].*?[%}]\}', '', leer(ruta)), (ruta, palabra))

    def test_el_js_nunca_pinta_texto_con_html(self):
        javascript = leer('static/js/whatsapp/comentarios_ventana.js')
        for prohibido in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', '.html(', 'eval(', 'alert(', 'confirm('):
            self.assertNotIn(prohibido, javascript, prohibido)
        self.assertIn('textContent', javascript)
        self.assertIn("'X-Requested-With': 'XMLHttpRequest'", javascript)
        self.assertIn('csrfmiddlewaretoken', javascript)
        self.assertIn("/^https:\\/\\//i", javascript)

    def test_atras_cierra_la_ventana_sin_salir_de_la_pantalla(self):
        javascript = leer('static/js/whatsapp/comentarios_ventana.js')
        self.assertIn("window.history.pushState({cv: 1}, '')", javascript)
        self.assertIn("window.addEventListener('popstate'", javascript)
        self.assertIn('window.history.back()', javascript)
        self.assertIsNone(re.search(r'(?<!iniciar )sesi[oó]n', javascript, re.IGNORECASE))

    def test_ventana_clara_y_compacta_y_los_enlaces_tactiles_miden_44_en_celular(self):
        css = leer('static/css/whatsapp/comentarios_ventana.css')
        cerrar = css.split('.cv-cabecera .cv-cerrar {', 1)[1].split('}', 1)[0]
        self.assertNotIn('invert(1)', cerrar)
        self.assertIn('background-color: var(--cv-superficie);', css.split('.cv-modal .cv-cabecera {', 1)[1].split('}', 1)[0])
        self.assertIn('max-width: min(1200px, calc(100vw - 32px));', css)
        self.assertIn('height: min(900px, 90vh);', css)
        escritorio = css.split('@media (min-width: 992px) {', 1)[1]
        for regla in ('.cv-columnas {\n        flex-direction: row;', '.cv-publicacion {\n        flex: 0 0 44%;',
                      '.cv-hilo {\n        flex: 1 1 auto;'):
            self.assertIn(regla, escritorio)
        self.assertIn('overflow-y: auto;', escritorio.split('.cv-publicacion {', 1)[1].split('}', 1)[0])
        self.assertIn('@media (max-width: 991.98px) {', css)
        ventana = leer('whatsapp/templates/whatsapp/comentarios/_ventana.html')
        self.assertIn('class="col-12 cv-publicacion"', ventana)
        self.assertIn('class="col-12 cv-hilo"', ventana)
        celular = css.split('@media (max-width: 575.98px) {', 1)[1]
        enlace = celular.split('.cv-meta-enlace {', 1)[1].split('}', 1)[0]
        self.assertIn('min-height: 44px;', enlace)
        for ruta in ('whatsapp/templates/whatsapp/contactos/listado.html', 'whatsapp/templates/whatsapp/contactos/vacio.html'):
            self.assertIn('/static/css/whatsapp/publicaciones.css?v1.11', leer(ruta), ruta)

    def test_botones_del_sistema_publicado_y_versiones_subidas(self):
        ventana_html = leer('whatsapp/templates/whatsapp/comentarios/_ventana.html')
        lista = leer('whatsapp/templates/whatsapp/comentarios/listado.html')
        for clase in re.findall(r'class="(btn [^"]*)"', ventana_html + lista):
            if 'btn-close' in clase:
                continue
            self.assertRegex(clase, r'^btn (btn-sm )?btn-(primary|light|danger)\b', clase)
        self.assertIn('{% csrf_token %}', ventana_html)
        self.assertIn('modal-fullscreen-sm-down', ventana_html)
        self.assertNotIn('modal-xl', ventana_html)
        self.assertIn('/static/css/whatsapp/comentarios_bandeja.css?v1.0', lista)
        self.assertIn('/static/css/whatsapp/publicaciones.css?v1.11', lista)
        produccion = ("{% extends 'base.html' %}\n{% load i18n idioma %}\n{% load templatefunctions %}\n{% block head %}\n"
                      '    <link rel="stylesheet" href="/static/css/whatsapp/comentarios_listado.css?v')
        self.assertTrue(lista.startswith(produccion))
        self.assertIn('/static/css/whatsapp/publicaciones.css?v1.11', leer('whatsapp/templates/whatsapp/publicaciones/listado.html'))
        self.assertIn("{% extends 'base.html' %}", lista)
        css = leer('static/css/whatsapp/publicaciones.css')
        self.assertIn('.pub-vigencia,\n.pub-fila-nuevos {\n    background: var(--pub-activo);', css)


class UltimoMensajeTest(SimpleTestCase):
    def test_dice_quien_escribio_lo_ultimo_y_si_el_cliente_volvio(self):
        ahora = AHORA
        comentario = ComentarioSocial(comment_id='u1', autor_username='ana', texto='¿Precio?',
                                      fecha_comentario=ahora - timedelta(hours=1), estado='nuevo')
        ultimo = ventana.ultimo_mensaje(comentario, [], None, ahora)
        self.assertEqual((ultimo['de'], ultimo['es_comentario'], ultimo['volvio']), ('cliente', True, False))
        comentario.respuesta_texto, comentario.respondido_en = 'Te escribimos', ahora - timedelta(minutes=30)
        ultimo = ventana.ultimo_mensaje(comentario, [], None, ahora)
        self.assertEqual((ultimo['de'], ultimo['quien'], ultimo['texto']), ('marca', 'Tu marca', 'Te escribimos'))
        hijo = ComentarioSocial(comment_id='u2', parent_id='u1', autor_username='ana', texto='Gracias',
                                fecha_comentario=ahora - timedelta(minutes=5))
        ultimo = ventana.ultimo_mensaje(comentario, [hijo], None, ahora)
        self.assertEqual((ultimo['de'], ultimo['texto'], ultimo['volvio']), ('cliente', 'Gracias', True))
        self.assertTrue(ultimo['fecha_dia'])


class ResponderEnElHiloTest(SimpleTestCase):
    """Facebook no deja responder a una respuesta (código 100): la respuesta se publica en el mismo hilo."""

    RECHAZO = {'success': False, 'error': {'code': 100, 'error_subcode': 33, 'message': 'Unsupported post request'}}

    def _responder(self, canal, parent_id, respuestas):
        from whatsapp import funciones_comentarios
        servicio = mock.Mock()
        servicio.responder_comentario.side_effect = [dict(r) for r in respuestas]
        comentario = mock.Mock(canal=canal, parent_id=parent_id, comment_id='C1')
        comentario.sesion.session_id = 'sesion-1'
        with mock.patch.object(funciones_comentarios, 'service_por_canal', return_value=servicio):
            resultado = funciones_comentarios.responder_comentario(comentario, 'Gracias', None)
        return resultado, servicio, comentario

    def test_respuesta_a_una_respuesta_de_facebook_va_al_comentario_principal(self):
        resultado, servicio, comentario = self._responder('facebook', 'P1', [self.RECHAZO, {'success': True, 'reply_id': 'R9'}])
        self.assertTrue(resultado['success'])
        self.assertTrue(resultado['en_hilo'])
        self.assertEqual([llamada.args for llamada in servicio.responder_comentario.call_args_list],
                         [('sesion-1', 'C1', 'Gracias'), ('sesion-1', 'P1', 'Gracias')])
        self.assertEqual((comentario.estado, comentario.respuesta_texto), ('respondido', 'Gracias'))
        comentario.save.assert_called_once()

    def test_si_el_hilo_tambien_falla_no_se_marca_respondido(self):
        resultado, servicio, comentario = self._responder('facebook', 'P1', [self.RECHAZO, self.RECHAZO])
        self.assertFalse(resultado['success'])
        self.assertNotIn('en_hilo', resultado)
        self.assertEqual(servicio.responder_comentario.call_count, 2)
        comentario.save.assert_not_called()

    def test_no_reintenta_sin_comentario_principal_ni_en_otra_red_ni_con_otro_error(self):
        for canal, parent_id, rechazo in (('facebook', '', self.RECHAZO), ('instagram', 'P1', self.RECHAZO),
                                          ('facebook', 'P1', {'success': False, 'error': {'code': 200}}),
                                          ('facebook', 'P1', {'success': False, 'error': 'timeout'})):
            resultado, servicio, comentario = self._responder(canal, parent_id, [rechazo])
            self.assertFalse(resultado['success'], (canal, parent_id))
            self.assertEqual(servicio.responder_comentario.call_count, 1, (canal, parent_id, rechazo))
            comentario.save.assert_not_called()

    def test_comentario_principal_responde_directo(self):
        resultado, servicio, _comentario = self._responder('facebook', '', [{'success': True, 'reply_id': 'R1'}])
        self.assertTrue(resultado['success'])
        self.assertNotIn('en_hilo', resultado)
        self.assertEqual(servicio.responder_comentario.call_count, 1)
