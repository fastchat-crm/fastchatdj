"""Pruebas del video propio en TikTok (lote TikTok, 6-dic-2026): crear una pieza de video para una cuenta de TikTok,
privacidad sin preselección y solo con las opciones de `creator_info`, publicar con init + subida + estado y los
parámetros elegidos, errores de TikTok en español, aislamiento por dueño y la lista de videos en Publicaciones. TikTok,
ffprobe y Redis siempre simulados; base SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_tiktok
"""
import json
import os
import shutil
import tempfile
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import Client, TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from tiktok import api_contenido  # noqa: E402
from whatsapp import planificador, planificador_publicar as pp, reel_cola  # noqa: E402
from whatsapp.cuentas_oauth import ErrorRed  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigOAuthRed, DestinoPublicacion,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)

_entorno = {}
MEDIOS = tempfile.mkdtemp(prefix='planificador_tiktok_')
URL = '/publicaciones/planificador/'
TOKEN = 'act.TOKENTIKTOKSECRETO123'
AHORA = datetime(2026, 12, 6, 10, 0, 0)
VIDEO = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 2036
CREADOR = {'privacidad': ['PUBLIC_TO_EVERYONE', 'MUTUAL_FOLLOW_FRIENDS', 'SELF_ONLY'], 'duracion_maxima': 600,
           'nombre': 'Café Aurora', 'usuario': 'cafeaurora', 'avatar': 'https://p16.tiktokcdn.com/a.jpg',
           'comentarios_apagados': False, 'duo_apagado': True, 'stitch_apagado': False}
SONDEO = {'formato': 'mov,mp4,m4a', 'duracion': 21.4, 'ancho': 1080, 'alto': 1920, 'codec': 'h264'}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def respuesta(estado=200, cuerpo=None):
    return SimpleNamespace(status_code=estado, json=lambda: cuerpo if cuerpo is not None else {})


def ok(datos):
    return respuesta(200, {'data': datos, 'error': {'code': 'ok', 'message': '', 'log_id': 'x'}})


def falla(codigo, estado=403):
    return respuesta(estado, {'data': {}, 'error': {'code': codigo, 'message': f'crudo {TOKEN}', 'log_id': 'x'}})


class TikTokFalso:
    """`pedir` de `tiktok/api_contenido.py` simulado: anota cada llamada y responde lo programado por ruta."""

    def __init__(self, creador=None, init=None, estados=None, subida=201):
        self.llamadas = []
        self.creador = creador or {'privacy_level_options': ['PUBLIC_TO_EVERYONE', 'SELF_ONLY'],
                                   'creator_nickname': 'Café Aurora', 'creator_username': 'cafeaurora',
                                   'comment_disabled': False, 'duet_disabled': True, 'stitch_disabled': False,
                                   'max_video_post_duration_sec': 600}
        self.init = init or ok({'publish_id': 'v_pub_123', 'upload_url': 'https://open-upload.tiktokapis.com/video/?up=1'})
        self.estados = list(estados or [ok({'status': 'PUBLISH_COMPLETE', 'publicaly_available_post_id': [7311]})])
        self.subida = subida

    def __call__(self, metodo, url, hosts, **opciones):
        self.llamadas.append((metodo, url, opciones))
        if url.endswith('/creator_info/query/'):
            return ok(self.creador)
        if url.endswith('/video/init/'):
            return self.init
        if url.endswith('/status/fetch/'):
            return self.estados.pop(0) if len(self.estados) > 1 else self.estados[0]
        return respuesta(self.subida, {})

    def de(self, final):
        return [llamada for llamada in self.llamadas if llamada[1].endswith(final)]


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo')
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.ajeno = Usuario.objects.create(username='ajeno', email='ajeno@ejemplo.com', is_staff=True)
        cls.tiktok = cls.cuenta_tiktok('Café Aurora TikTok', cls.dueno, 'open_aurora')
        cls.tiktok_ajena = cls.cuenta_tiktok('Otra marca TikTok', cls.ajeno, 'open_otra')
        cls.ig = SesionWhatsApp.objects.create(nombre='Café Aurora IG', proveedor='instagram', estado='conectado',
                                               usuario=cls.dueno, session_id='ig-aurora')
        ConfigInstagram.objects.create(sesion=cls.ig, ig_user_id='1784', page_id='p', access_token='EAAIG',
                                       webhook_verify_token='v')
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(
            Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'),
            Modulo.objects.create(url='/whatsapp/sesiones/tiktok/', nombre='Sesiones TikTok'),
            Modulo.objects.create(url='/tiktok/publicaciones/', nombre='Publicaciones TikTok'),
            Modulo.objects.create(url='/instagram/publicaciones/', nombre='Publicaciones Instagram'),
            Modulo.objects.create(url='/facebook/publicaciones/', nombre='Publicaciones Facebook'))
        for usuario in (cls.dueno, cls.ajeno):
            usuario.groups.add(grupo)

    @classmethod
    def cuenta_tiktok(cls, nombre, usuario, open_id):
        sesion = SesionWhatsApp.objects.create(nombre=nombre, proveedor='tiktok', estado='conectado', usuario=usuario,
                                               session_id=f'tiktok-{open_id}')
        ConfigOAuthRed.objects.create(sesion=sesion, red='tiktok', cuenta_id=open_id, cuenta_nombre=nombre,
                                      access_token=TOKEN, refresh_token='rft.RENOVAR',
                                      token_expira_en=datetime.now() + timedelta(days=1), datos={'imagen': ''})
        return sesion

    def setUp(self):
        cache.clear()

    def entrar(self, usuario=None):
        cliente = Client()
        cliente.force_login(usuario or self.dueno)
        return cliente

    def pieza(self, sesion=None, estado='programada', opciones=None, cuando=None, texto='Nuestro café de temporada #cafe'):
        pieza = PublicacionProgramada(titulo='Video de temporada', texto=texto, tipo='video',
                                      programada_para=cuando or AHORA - timedelta(minutes=2), usuario_creacion=self.dueno)
        pieza.video_subido.save('video.mp4', ContentFile(VIDEO), save=False)
        pieza.opciones_red = {
            'video': {'segundos': 21, 'ancho': 1080, 'alto': 1920, 'extension': 'mp4', 'bytes': len(VIDEO), 'nombre': 'a.mp4'},
            'tiktok': opciones or {'sesion': self.tiktok.pk, 'privacidad': 'PUBLIC_TO_EVERYONE', 'comentarios': True,
                                   'duo': False, 'stitch': True, 'divulgar': True, 'marca_propia': True,
                                   'contenido_marca': False, 'nombre': 'Café Aurora', 'usuario': 'cafeaurora'}}
        pieza.save()
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion or self.tiktok, red='tiktok')
        if estado != 'borrador':
            pieza.estado, pieza.aprobada_por, pieza.aprobada_en = estado, self.dueno, AHORA - timedelta(hours=1)
            pieza.huella_aprobada = planificador.huella(pieza)
            pieza.save()
        return pieza

    def destino(self, pieza):
        return DestinoPublicacion.objects.get(publicacion=pieza, status=True)

    def correr(self, falso, ahora=AHORA, pausas=None):
        with mock.patch('tiktok.api_contenido.pedir', side_effect=falso):
            return pp.publicar_pendientes(ahora=ahora, servicios={'instagram': None, 'facebook': None,
                                                                  'tiktok': api_contenido.ClienteTikTok},
                                          pausa=(pausas.append if pausas is not None else (lambda _s: None)))


class ModeloTest(Base):
    def test_sin_migraciones_pendientes(self):
        from django.apps import apps
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.questioner import NonInteractiveMigrationQuestioner
        from django.db.migrations.state import ProjectState
        loader = MigrationLoader(None, ignore_no_migrations=True)
        cambios = MigrationAutodetector(loader.project_state(), ProjectState.from_apps(apps),
                                        NonInteractiveMigrationQuestioner()).changes(graph=loader.graph)
        self.assertNotIn('whatsapp', cambios)
        self.assertIn(('whatsapp', '0088_video_tiktok'), loader.graph.nodes)

    def test_las_cuentas_de_tiktok_solo_por_oauth_y_solo_para_video(self):
        mensajes = SesionWhatsApp.objects.create(nombre='TikTok mensajes', proveedor='tiktok', estado='conectado',
                                                 usuario=self.dueno, session_id='tiktok-dm')
        ofrecidas = set(planificador.cuentas_destino(self.dueno).values_list('pk', flat=True))
        self.assertIn(self.tiktok.pk, ofrecidas)
        self.assertNotIn(mensajes.pk, ofrecidas)
        self.assertNotIn(self.tiktok_ajena.pk, ofrecidas)
        from whatsapp.view_planificador import _tipos_de_red
        self.assertEqual(_tipos_de_red('tiktok'), ['publicacion', 'carrusel', 'video'])
        self.assertEqual(_tipos_de_red('instagram'), ['publicacion', 'historia', 'carrusel', 'reel'])


class FormularioTest(Base):
    def datos(self, **extra):
        datos = {'action': 'guardar', 'titulo': 'Video de temporada', 'texto': 'Nuestro café #cafe', 'tipo': 'video',
                 'cuentas': [self.tiktok.pk], 'tiktok_privacidad': 'PUBLIC_TO_EVERYONE', 'tiktok_comentarios': '1',
                 'programada_para': (datetime.now() + timedelta(days=1)).strftime(planificador.FORMATO_FECHA),
                 'video_subido': SimpleUploadedFile('mi video.mp4', VIDEO, content_type='video/mp4')}
        datos.update(extra)
        return datos

    def guardar(self, datos, creador=None, sondeo=SONDEO, usuario=None):
        with mock.patch('whatsapp.planificador.creador_tiktok', return_value=dict(creador or CREADOR)) as consulta, \
                mock.patch('whatsapp.reel.sondear_video', return_value=sondeo):
            return self.entrar(usuario).post(URL, datos), consulta

    def test_crear_una_pieza_de_video_para_tiktok(self):
        respuesta, consulta = self.guardar(self.datos(tiktok_divulgar='1', tiktok_contenido_marca='1'))
        self.assertEqual(respuesta.status_code, 302, respuesta.content[:600])
        consulta.assert_called_once()
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual((pieza.tipo, pieza.estado, pieza.imagen.name), ('video', 'borrador', ''))
        self.assertRegex(pieza.video_subido.name, r'^planificador/u\d+/\d{4}/\d{2}/[0-9a-f]{32}\.mp4$')
        self.assertEqual(pieza.opciones_red['video']['segundos'], 21)
        self.assertEqual(pieza.opciones_red['tiktok'], {
            'sesion': self.tiktok.pk, 'modo': 'directo', 'privacidad': 'PUBLIC_TO_EVERYONE', 'comentarios': True,
            'duo': False, 'stitch': False, 'musica': False, 'divulgar': True, 'marca_propia': False,
            'contenido_marca': True, 'nombre': 'Café Aurora', 'usuario': 'cafeaurora'})
        destino = self.destino(pieza)
        self.assertEqual((destino.red, destino.sesion_id), ('tiktok', self.tiktok.pk))
        html = self.entrar().get(URL, {'pieza': pieza.pk}).content.decode()
        for esperado in ('Esto es lo que pasará al aprobar', 'Quién lo ve: Todo el mundo', 'Permite comentarios.',
                         'Sale con el audio que trae tu video.',
                         '«Colaboración pagada»', planificador.TEXTO_SIN_AUDITORIA, 'Política de Contenido de Marca',
                         'Política de Confirmación de Uso de Música de TikTok', planificador.URL_MUSICA_TIKTOK,
                         planificador.TEXTO_PROCESO_TIKTOK, '<video class="pl-reel-video"', 'Nada sale hasta que la apruebes.'):
            self.assertIn(esperado, html)

    def test_privacidad_sin_preseleccion_y_solo_las_opciones_de_la_cuenta(self):
        html = self.entrar().get(URL, {'nueva': '1', 'tipo': 'video'}).content.decode()
        inicio = html.index('id="pl-tiktok-privacidad"')
        lista = html[inicio:html.index('</select>', inicio)]
        self.assertEqual(lista.count('<option'), 1)
        self.assertIn('<option value="">Elige una opción</option>', lista)
        self.assertNotIn('selected', lista)
        self.assertIn('data-pl-valor=""', lista)
        for interruptor in ('pl-tiktok-comentarios', 'pl-tiktok-duo', 'pl-tiktok-stitch', 'pl-tiktok-divulgar'):
            etiqueta = html[html.index(f'id="{interruptor}"') - 120:html.index(f'id="{interruptor}"') + 220]
            self.assertNotIn('checked', etiqueta)
        self.assertIn('Al publicar, aceptas', html)
        self.assertIn('Política de Confirmación de Uso de Música de TikTok', html)
        with mock.patch('whatsapp.planificador.creador_tiktok', return_value=dict(CREADOR, privacidad=['FOLLOWER_OF_CREATOR', 'SELF_ONLY'])):
            datos = json.loads(self.entrar().get(URL, {'tiktok_creador': self.tiktok.pk}).content)
        self.assertEqual(datos['privacidad'], [{'valor': 'FOLLOWER_OF_CREATOR', 'texto': 'Seguidores'},
                                               {'valor': 'SELF_ONLY', 'texto': 'Solo yo'}])
        self.assertEqual((datos['nombre'], datos['usuario'], datos['comentarios'], datos['duo'], datos['stitch']),
                         ('Café Aurora', 'cafeaurora', True, False, True))
        respuesta, _ = self.guardar(self.datos(tiktok_privacidad=''))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('Elige quién puede verlo en TikTok.', respuesta.content.decode())
        respuesta, _ = self.guardar(self.datos(tiktok_privacidad='PUBLIC_TO_EVERYONE'),
                                    creador=dict(CREADOR, privacidad=['SELF_ONLY']))
        self.assertIn('Elige quién puede verlo en TikTok.', respuesta.content.decode())
        self.assertFalse(PublicacionProgramada.objects.exists())

    def test_reglas_de_tiktok_en_el_servidor(self):
        casos = (
            (self.datos(tiktok_duo='1'), {}, 'Tu cuenta de TikTok no lo permite'),
            (self.datos(tiktok_divulgar='1'), {}, 'Indica si tu contenido te promociona a ti, a un tercero o a ambos.'),
            (self.datos(tiktok_divulgar='1', tiktok_contenido_marca='1', tiktok_privacidad='SELF_ONLY'), {},
             'El contenido de marca no puede ser privado'),
            (self.datos(), {'duracion_maxima': 15}, 'Tu cuenta de TikTok publica videos de hasta 15 s: este dura 21 s.'),
            (self.datos(cuentas=[self.tiktok.pk, self.ig.pk]), {}, 'Tu propio video sale en TikTok, LinkedIn y YouTube: quita Instagram.'),
            (self.datos(video_subido=SimpleUploadedFile('v.avi', VIDEO)), {}, 'Sube el video en MP4, MOV o WebM.'),
            (self.datos(video_subido=SimpleUploadedFile('v.mp4', b'no es un video')), {}, 'El archivo no es un video MP4 válido.'),
            (self.datos(tipo='historia'), {}, planificador.TEXTO_TIKTOK_TIPOS),
            (self.datos(tipo='publicacion'), {}, planificador.TEXTO_TIKTOK_SIN_IMAGEN),
        )
        for datos, creador, error in casos:
            respuesta, _ = self.guardar(datos, creador=dict(CREADOR, **creador))
            self.assertEqual(respuesta.status_code, 200, error)
            self.assertIn(error, respuesta.content.decode(), error)
        respuesta, _ = self.guardar(self.datos(), sondeo=dict(SONDEO, duracion=1.2))
        self.assertIn('debe durar de 3 s a 10 min', respuesta.content.decode())
        with mock.patch('whatsapp.planificador.creador_tiktok', side_effect=ErrorRed(api_contenido.MENSAJES['scope_not_authorized'][0])), \
                mock.patch('whatsapp.reel.sondear_video', return_value=SONDEO):
            html = self.entrar().post(URL, self.datos()).content.decode()
        self.assertIn('TikTok: Falta un permiso de TikTok.', html)
        self.assertFalse(PublicacionProgramada.objects.exists())

    def test_enviar_como_borrador_no_pide_privacidad(self):
        respuesta, _ = self.guardar(self.datos(tiktok_modo='borrador', tiktok_privacidad='', tiktok_comentarios='1'),
                                    creador=dict(CREADOR, privacidad=[]))
        self.assertEqual(respuesta.status_code, 302, respuesta.content[:600])
        pieza = PublicacionProgramada.objects.get()
        opciones = pieza.opciones_red['tiktok']
        self.assertEqual((opciones['modo'], opciones['privacidad'], opciones['comentarios']), ('borrador', '', False))
        html = self.entrar().get(URL, {'pieza': pieza.pk}).content.decode()
        self.assertIn('llega como borrador a la bandeja de la app de TikTok', html)
        self.assertIn('ponle música de TikTok si quieres', html)
        self.assertNotIn(planificador.TEXTO_SIN_AUDITORIA, html)

    def test_foto_y_carrusel_de_fotos_para_tiktok_con_musica(self):
        from io import BytesIO
        from PIL import Image

        def jpg(nombre):
            salida = BytesIO()
            Image.new('RGB', (1080, 1350), (20, 90, 120)).save(salida, 'JPEG')
            return SimpleUploadedFile(nombre, salida.getvalue(), content_type='image/jpeg')
        datos = self.datos(tipo='carrusel', tiktok_musica='1', tiktok_duo='1', imagenes=[jpg('1.jpg'), jpg('2.jpg')])
        del datos['video_subido']
        respuesta, _ = self.guardar(datos)
        self.assertEqual(respuesta.status_code, 302, respuesta.content[:800])
        pieza = PublicacionProgramada.objects.get()
        opciones = pieza.opciones_red['tiktok']
        self.assertEqual((pieza.tipo, opciones['musica'], opciones['duo'], pieza.video_subido.name), ('carrusel', True, False, ''))
        lineas = planificador.que_pasara(pieza, planificador.destinos_de(pieza))
        self.assertTrue(any('una publicación de fotos con 2 fotos' in linea and 'canción recomendada' in linea
                            for linea in lineas), lineas)
        html = self.entrar().get(URL, {'nueva': '1'}).content.decode()
        for esperado in ('name="tiktok_modo"', 'Publicar directo', 'Enviar a TikTok como borrador',
                         planificador.TEXTO_MUSICA_TIKTOK, 'Añadir música automáticamente', 'nunca historia ni reel armado'):
            self.assertIn(esperado, html)

    def test_un_cliente_no_publica_en_la_cuenta_de_otro(self):
        respuesta, consulta = self.guardar(self.datos(cuentas=[self.tiktok_ajena.pk]))
        self.assertEqual(respuesta.status_code, 200)
        consulta.assert_not_called()
        self.assertFalse(PublicacionProgramada.objects.exists())
        with mock.patch('whatsapp.planificador.creador_tiktok') as consulta:
            ajena = self.entrar().get(URL, {'tiktok_creador': self.tiktok_ajena.pk})
            no_es_tiktok = self.entrar().get(URL, {'tiktok_creador': self.ig.pk})
        self.assertEqual((ajena.status_code, no_es_tiktok.status_code), (404, 404))
        consulta.assert_not_called()
        pieza = self.pieza(estado='borrador', cuando=datetime.now() + timedelta(days=1))
        self.assertEqual(self.entrar(self.ajeno).get(URL, {'pieza': pieza.pk}).status_code, 200)
        self.assertIsNone(planificador.buscar(self.ajeno, pieza.pk))
        respuesta = self.entrar(self.ajeno).post(URL, {'action': 'aprobar', 'pieza': pieza.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(PublicacionProgramada.objects.get(pk=pieza.pk).estado, 'borrador')

    def test_revision_avisa_la_auditoria_sin_impedir_aprobar(self):
        pieza = self.pieza(estado='borrador', cuando=datetime.now() + timedelta(days=1))
        puntos = planificador.revision(pieza, planificador.destinos_de(pieza))
        self.assertIn(('aviso', planificador.TEXTO_SIN_AUDITORIA), puntos)
        self.assertEqual(planificador.bloqueantes(puntos), [])
        from seguridad.models import ParametroSistema
        with mock.patch.object(ParametroSistema, 'valor_de', return_value='1'):
            self.assertNotIn(('aviso', planificador.TEXTO_SIN_AUDITORIA), planificador.revision(pieza, planificador.destinos_de(pieza)))
        self.assertEqual(planificador.aprobar(self.dueno, pieza.pk), 'Pieza aprobada: sale sola a su hora.')


class PublicarTest(Base):
    def test_publicar_llama_a_init_subida_y_estado_con_lo_elegido(self):
        pieza = self.pieza()
        falso = TikTokFalso(estados=[ok({'status': 'PROCESSING_UPLOAD'}),
                                     ok({'status': 'PUBLISH_COMPLETE', 'publicaly_available_post_id': [7311]})])
        pausas = []
        resumen = self.correr(falso, pausas=pausas)
        self.assertEqual(resumen['publicadas'], 1)
        self.assertEqual(pausas, [pp.PAUSA_TIKTOK_SEG])
        self.assertEqual([llamada[1].rsplit('/v2/', 1)[-1] for llamada in falso.llamadas if 'open.tiktokapis' in llamada[1]],
                         ['post/publish/creator_info/query/', 'post/publish/video/init/', 'post/publish/status/fetch/',
                          'post/publish/status/fetch/'])
        cuerpo = falso.de('/video/init/')[0][2]['json']
        self.assertEqual(cuerpo['post_info'], {
            'title': 'Nuestro café de temporada #cafe', 'privacy_level': 'PUBLIC_TO_EVERYONE', 'disable_comment': False,
            'disable_duet': True, 'disable_stitch': False, 'brand_content_toggle': False, 'brand_organic_toggle': True})
        self.assertEqual(cuerpo['source_info'], {'source': 'FILE_UPLOAD', 'video_size': len(VIDEO),
                                                 'chunk_size': len(VIDEO), 'total_chunk_count': 1})
        subida = [llamada for llamada in falso.llamadas if llamada[0] == 'PUT'][0]
        self.assertEqual(subida[1], 'https://open-upload.tiktokapis.com/video/?up=1')
        self.assertEqual(subida[2]['headers'], {'Content-Type': 'video/mp4', 'Content-Range': f'bytes 0-{len(VIDEO) - 1}/{len(VIDEO)}'})
        self.assertEqual(subida[2]['data'], VIDEO)
        self.assertEqual(falso.de('/status/fetch/')[0][2]['json'], {'publish_id': 'v_pub_123'})
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_contenedor, destino.id_externo, destino.enlace_publicado),
                         ('publicada', 'v_pub_123', '7311', 'https://www.tiktok.com/@cafeaurora/video/7311'))
        self.assertEqual(PublicacionProgramada.objects.get(pk=pieza.pk).estado, 'publicada')
        segunda = TikTokFalso()
        self.correr(segunda)
        self.assertEqual(segunda.llamadas, [])

    def test_borrador_va_a_la_bandeja_y_queda_enviado(self):
        pieza = self.pieza(opciones={'sesion': self.tiktok.pk, 'modo': 'borrador', 'privacidad': '', 'nombre': 'Café Aurora',
                                     'usuario': 'cafeaurora'})
        falso = TikTokFalso(estados=[ok({'status': 'SEND_TO_USER_INBOX'})])
        self.assertEqual(self.correr(falso)['publicadas'], 1)
        self.assertEqual(falso.de('/post/publish/video/init/'), [])
        self.assertEqual(falso.de('/creator_info/query/'), [])
        inicio = falso.de('/inbox/video/init/')
        self.assertEqual(inicio[0][2]['json'], {'source_info': {'source': 'FILE_UPLOAD', 'video_size': len(VIDEO),
                                                                'chunk_size': len(VIDEO), 'total_chunk_count': 1}})
        self.assertEqual(len([llamada for llamada in falso.llamadas if llamada[0] == 'PUT']), 1)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_contenedor, destino.id_externo), ('enviada', 'v_pub_123', ''))
        pieza = PublicacionProgramada.objects.get(pk=pieza.pk)
        self.assertEqual(pieza.estado, 'publicada')
        from whatsapp.view_planificador import presentar
        presentada = presentar(pieza, AHORA)
        self.assertEqual(presentada.linea_estado, ('publicada', 'Enviado a TikTok como borrador'))
        self.assertEqual(presentada.destinos[0].estado_nombre, 'Enviado a TikTok como borrador')
        self.assertIn('Enviado a TikTok como borrador', presentada.frase)

    def test_foto_directo_y_carrusel_en_borrador_por_url_publica(self):
        from whatsapp.models import MedioPublicacion
        foto = PublicacionProgramada(titulo='Foto', texto='Hola #cafe', tipo='publicacion', usuario_creacion=self.dueno,
                                     programada_para=AHORA - timedelta(minutes=1))
        foto.imagen.save('imagen.jpg', ContentFile(b'\xff\xd8jpeg'), save=False)
        foto.opciones_red = {'tiktok': {'sesion': self.tiktok.pk, 'modo': 'directo', 'privacidad': 'SELF_ONLY',
                                        'comentarios': True, 'musica': True, 'usuario': 'cafeaurora'}}
        carrusel = PublicacionProgramada(titulo='Carrusel', texto='Dos fotos', tipo='carrusel', usuario_creacion=self.dueno,
                                         programada_para=AHORA - timedelta(minutes=1),
                                         opciones_red={'tiktok': {'sesion': self.tiktok.pk, 'modo': 'borrador'}})
        for pieza in (foto, carrusel):
            pieza.save()
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.tiktok, red='tiktok')
        for orden in range(2):
            medio = MedioPublicacion(publicacion=carrusel, orden=orden, usuario_creacion=self.dueno)
            medio.imagen.save('imagen.jpg', ContentFile(b'\xff\xd8jpeg'), save=False)
            medio.save()
        for pieza in (foto, carrusel):
            pieza.estado, pieza.aprobada_por, pieza.aprobada_en = 'programada', self.dueno, AHORA - timedelta(hours=1)
            pieza.huella_aprobada = planificador.huella(pieza)
            pieza.save()
        falso = TikTokFalso(init=ok({'publish_id': 'p_pub_url~v2'}),
                            estados=[ok({'status': 'PUBLISH_COMPLETE'}), ok({'status': 'SEND_TO_USER_INBOX'})])
        with mock.patch('tiktok.api_contenido.pedir', side_effect=lambda m, u, h, **o: (
                falso.llamadas.append((m, u, o)) or ok({'publish_id': f'p{len(falso.llamadas)}'})) if u.endswith('/content/init/')
                else falso(m, u, h, **o)):
            pp.publicar_pendientes(ahora=AHORA, servicios={'instagram': None, 'facebook': None,
                                                           'tiktok': api_contenido.ClienteTikTok}, pausa=lambda _s: None)
        cuerpos = [llamada[2]['json'] for llamada in falso.llamadas if llamada[1].endswith('/content/init/')]
        self.assertEqual(len(cuerpos), 2)
        directo = next(c for c in cuerpos if c['post_mode'] == 'DIRECT_POST')
        borrador = next(c for c in cuerpos if c['post_mode'] == 'MEDIA_UPLOAD')
        self.assertEqual(directo['media_type'], 'PHOTO')
        self.assertEqual(directo['post_info'], {'description': 'Hola #cafe', 'privacy_level': 'SELF_ONLY',
                                                'disable_comment': False, 'auto_add_music': True,
                                                'brand_content_toggle': False, 'brand_organic_toggle': False})
        self.assertEqual(directo['source_info']['source'], 'PULL_FROM_URL')
        self.assertRegex(directo['source_info']['photo_images'][0],
                         r'^https://fastchat\.ejemplo/media/planificador/u\d+/\d{4}/\d{2}/[0-9a-f]{32}\.jpg$')
        self.assertEqual(borrador['post_info'], {'description': 'Dos fotos'})
        self.assertEqual(len(borrador['source_info']['photo_images']), 2)
        estados = {d.publicacion_id: d.estado for d in DestinoPublicacion.objects.filter(publicacion__in=[foto, carrusel])}
        self.assertEqual(sorted(estados.values()), ['enviada', 'publicada'])

    def test_subida_por_trozos_con_el_ultimo_mas_grande(self):
        enviados = []

        def falso(metodo, url, hosts, **opciones):
            if url.endswith('/creator_info/query/'):
                return ok({'privacy_level_options': ['SELF_ONLY']})
            if url.endswith('/video/init/'):
                enviados.append(opciones['json']['source_info'])
                return ok({'publish_id': 'p', 'upload_url': 'https://open-upload.tiktokapis.com/v'})
            enviados.append(opciones['headers']['Content-Range'])
            return respuesta(206)
        contenido = bytes(range(25))
        with mock.patch('tiktok.api_contenido.pedir', side_effect=falso), \
                mock.patch.object(api_contenido, 'TROZO_MAXIMO', 10):
            import io
            api_contenido.ClienteTikTok(SimpleNamespace(access_token=TOKEN)).publicar_video(
                't', io.BytesIO(contenido), 25, 'SELF_ONLY', tipo='webm')
        self.assertEqual(enviados, [{'source': 'FILE_UPLOAD', 'video_size': 25, 'chunk_size': 10, 'total_chunk_count': 2},
                                    'bytes 0-9/25', 'bytes 10-24/25'])

    def test_si_tiktok_sigue_procesando_se_revisa_despues_sin_subir_otra_vez(self):
        pieza = self.pieza()
        falso = TikTokFalso(estados=[ok({'status': 'PROCESSING_UPLOAD'})])
        self.assertEqual(self.correr(falso)['pospuestas'], 1)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_contenedor, destino.intentos), ('pendiente', 'v_pub_123', 0))
        self.assertIn('TikTok sigue procesando el video', destino.error_detalle)
        with self.assertRaises(planificador.CambioNoPermitido):
            planificador.descartar(self.dueno, pieza.pk)
        despues = TikTokFalso(estados=[ok({'status': 'PUBLISH_COMPLETE'})])
        self.correr(despues, ahora=AHORA + timedelta(hours=4))
        self.assertEqual([llamada[1].rsplit('/', 2)[-2] for llamada in despues.llamadas], ['fetch'])
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo, destino.enlace_publicado), ('publicada', '', ''))
        from whatsapp.view_planificador import TEXTO_TIKTOK_SIN_ID, presentar
        presentada = presentar(PublicacionProgramada.objects.get(pk=pieza.pk), AHORA + timedelta(hours=4))
        self.assertEqual(presentada.destinos[0].detalle, TEXTO_TIKTOK_SIN_ID)

    def test_errores_de_tiktok_en_espanol_y_sin_tokens(self):
        pieza = self.pieza()
        self.correr(TikTokFalso(init=falla('spam_risk_too_many_posts')))
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.error_codigo), ('error', 'permanente'))
        self.assertEqual(destino.error_detalle, 'TikTok limitó las publicaciones de hoy para esta cuenta. Vuelve a intentarlo mañana.')
        segunda = self.pieza()
        self.correr(TikTokFalso(estados=[ok({'status': 'FAILED', 'fail_reason': 'file_format_check_failed'})]))
        destino = self.destino(segunda)
        self.assertEqual((destino.estado, destino.error_codigo, destino.id_contenedor), ('error', 'formato', ''))
        self.assertEqual(destino.error_detalle, 'TikTok no aceptó el formato del video: súbelo en MP4 (H.264).')
        tercera = self.pieza()
        self.correr(TikTokFalso(init=falla('rate_limit_exceeded', 429)))
        destino = self.destino(tercera)
        self.assertEqual((destino.estado, destino.intentos, destino.error_codigo), ('pendiente', 1, 'transitorio'))
        self.assertIn('TikTok no pudo recibir el video (intento 2 de 3)', destino.error_detalle)
        cuarta = self.pieza()
        self.correr(TikTokFalso(init=falla('access_token_invalid', 401)))
        destino = self.destino(cuarta)
        self.assertEqual((destino.estado, destino.error_codigo, destino.intentos), ('pendiente', 'token_vencido', 0))
        for fila in DestinoPublicacion.objects.all():
            self.assertNotIn(TOKEN, fila.error_detalle)
            self.assertNotIn('crudo', fila.error_detalle)

    def test_privacidad_que_ya_no_permite_la_cuenta_no_se_cambia_sola(self):
        pieza = self.pieza()
        falso = TikTokFalso(creador={'privacy_level_options': ['SELF_ONLY']})
        self.correr(falso)
        destino = self.destino(pieza)
        self.assertEqual(destino.estado, 'error')
        self.assertEqual(destino.error_detalle, api_contenido.TEXTO_PRIVACIDAD_NO_DISPONIBLE)
        self.assertEqual(falso.de('/video/init/'), [])

    def test_el_video_se_borra_30_dias_despues_de_publicado(self):
        pieza = self.pieza()
        self.correr(TikTokFalso())
        ruta = PublicacionProgramada.objects.get(pk=pieza.pk).video_subido.path
        self.assertTrue(os.path.exists(ruta))
        self.assertEqual(reel_cola.limpiar_videos(datetime.now() + timedelta(days=31)), 1)
        self.assertFalse(os.path.exists(ruta))
        self.assertEqual(PublicacionProgramada.objects.get(pk=pieza.pk).video_subido.name, '')


class RedisFalso:
    def __init__(self):
        self.datos = {}

    def get(self, clave, default=None):
        return self.datos.get(clave, default)

    def set(self, clave, valor, ttl=None, timeout=None):
        self.datos[clave] = valor

    def add(self, clave, valor, ttl=None, timeout=None):
        if clave in self.datos:
            return False
        self.datos[clave] = valor
        return True

    def delete(self, clave):
        self.datos.pop(clave, None)


class PublicacionesTest(Base):
    VIDEOS = {'videos': [{'id': '7311', 'titulo': 'Nuestro café de temporada', 'portada': 'https://p16.tiktokcdn.com/c.jpg',
                          'enlace': 'https://www.tiktok.com/@cafeaurora/video/7311', 'fecha': 1765000000, 'duracion': 21,
                          'vistas': 1520, 'me_gusta': 87, 'comentarios': 9, 'compartidos': 4}],
              'cursor': None, 'hay_mas': False}

    def test_lista_de_videos_de_tiktok_en_publicaciones(self):
        from whatsapp import publicaciones_unificadas as pub
        with mock.patch.object(pub, 'estado_compartido', RedisFalso()), \
                mock.patch('tiktok.api_contenido.ClienteTikTok.videos', return_value=self.VIDEOS) as videos:
            respuesta = self.entrar().get('/publicaciones/tiktok/videos/')
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        videos.assert_called_once_with(cuantos=pub.LIMITE_POR_CUENTA, crudos=True)
        html = respuesta.content.decode()
        for esperado in ('Nuestro café de temporada', 'https://p16.tiktokcdn.com/c.jpg', '1520 vistas', '87',
                         '9 comentarios', 'https://www.tiktok.com/@cafeaurora/video/7311', 'Café Aurora TikTok'):
            self.assertIn(esperado, html)
        self.assertNotIn('Otra marca TikTok', html)
        self.assertNotIn('data-cv-url', html)

    def test_pildoras_fijas_de_las_cinco_redes(self):
        import re
        from whatsapp import publicaciones_unificadas as pub
        with mock.patch.object(pub, 'estado_compartido', RedisFalso()), \
                mock.patch('tiktok.api_contenido.ClienteTikTok.videos', return_value=self.VIDEOS):
            html = self.entrar().get('/publicaciones/tiktok/videos/').content.decode()
        nav = html[html.index('class="pub-redes"'):html.index('</nav>', html.index('class="pub-redes"'))]
        self.assertEqual(re.findall(r'pub-icono-(\w+)', nav), ['todas', 'instagram', 'facebook', 'tiktok', 'youtube', 'linkedin'])
        facebook = nav[nav.index('pub-icono-facebook'):nav.index('pub-icono-tiktok')]
        self.assertIn('Sin conectar', facebook)
        tiktok = nav[nav.index('pub-icono-tiktok'):nav.index('pub-icono-youtube')]
        self.assertNotIn('Sin conectar', tiktok)
        youtube = nav[nav.index('pub-icono-youtube'):nav.index('pub-icono-linkedin')]
        self.assertIn('Sin acceso', youtube)
        self.assertNotIn('href="/publicaciones/youtube/', nav)
        self.assertIn('<option value="%s"' % self.tiktok.pk, html)
        self.assertNotIn('<option value="%s"' % self.ig.pk, html)

    def test_red_sin_cuentas_invita_a_conectar_segun_el_permiso(self):
        sin_permiso = self.entrar().get('/publicaciones/facebook/').content.decode()
        self.assertIn('Aún no conectas Facebook.', sin_permiso)
        self.assertIn('Pide al responsable de tu equipo que la conecte.', sin_permiso)
        self.assertNotIn('?conectar=facebook', sin_permiso)
        from seguridad.models import GroupModulo, Modulo
        grupo = GroupModulo.objects.get(group__name='Marketing')
        grupo.modulos.add(Modulo.objects.create(url='/whatsapp/sesiones/', nombre='Conectar redes'),
                          Modulo.objects.create(url='/whatsapp/sesiones/facebook/', nombre='Páginas de Facebook'))
        con_permiso = self.entrar().get('/publicaciones/facebook/').content.decode()
        self.assertIn('href="/whatsapp/sesiones/?conectar=facebook"', con_permiso)
        self.assertIn('Conectar Facebook', con_permiso)
        self.assertEqual(self.entrar().get('/tiktok/publicaciones/', {'cuenta': self.tiktok.pk})['Location'],
                         f'/publicaciones/tiktok/?cuenta={self.tiktok.pk}')

    def test_tiktok_sin_videos_publicos_lo_explica(self):
        from whatsapp import publicaciones_unificadas as pub
        with mock.patch.object(pub, 'estado_compartido', RedisFalso()), \
                mock.patch('tiktok.api_contenido.ClienteTikTok.videos', return_value={'videos': [], 'cursor': None,
                                                                                     'hay_mas': False}):
            html = self.entrar().get('/publicaciones/tiktok/videos/').content.decode()
        self.assertIn(pub.TEXTO_TIKTOK_SIN_VIDEOS, html)

    def test_la_tarjeta_de_redes_conectadas_muestra_el_nombre_y_no_pendiente(self):
        from django.template.loader import get_template
        sesion = SesionWhatsApp.objects.select_related('config_oauth').get(pk=self.tiktok.pk)
        html = get_template('whatsapp/sesiones/_card.html').render({'sesion': sesion})
        self.assertIn('Café Aurora TikTok', html)
        self.assertNotIn('Pendiente de username', html)

    def test_la_tarjeta_de_la_cuenta_muestra_foto_y_desconectar(self):
        ConfigOAuthRed.objects.filter(sesion=self.tiktok).update(datos={'avatar': 'https://p16.tiktokcdn.com/a.jpg'})
        html = self.entrar().get('/tiktok/conectar/').content.decode()
        for esperado in ('Café Aurora TikTok', 'src="https://p16.tiktokcdn.com/a.jpg"', 'value="desconectar"',
                         'Desconectar', '/publicaciones/tiktok/?cuenta=', '/publicaciones/planificador/?nueva=1&amp;tipo=video'):
            self.assertIn(esperado, html)


class PublicarFaltantesTest(Base):
    """Caso real (pieza 2, 4-dic-2026): salió en Facebook, falló Instagram (9007) y 42 h después no había cómo arreglarla."""

    def setUp(self):
        super().setUp()
        from whatsapp.models import ConfigMessenger
        self.fb = SesionWhatsApp.objects.create(nombre='Café Aurora', proveedor='messenger', estado='conectado',
                                                usuario=self.dueno, session_id='fb-aurora')
        ConfigMessenger.objects.create(sesion=self.fb, page_id='10', access_token='EAAFB', webhook_verify_token='v')
        self.ahora = datetime.now()
        pieza = PublicacionProgramada(titulo='Pieza 2', texto='Café', tipo='publicacion', usuario_creacion=self.dueno,
                                      programada_para=self.ahora - timedelta(hours=42))
        pieza.save()
        self.ig_destino = DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.ig, red='instagram')
        self.fb_destino = DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.fb, red='facebook')
        pieza.estado, pieza.aprobada_por, pieza.aprobada_en = 'error', self.dueno, self.ahora - timedelta(hours=43)
        pieza.huella_aprobada = planificador.huella(pieza)
        pieza.save()
        DestinoPublicacion.objects.filter(pk=self.fb_destino.pk).update(
            estado='publicada', id_externo='10_99', publicada_en=self.ahora - timedelta(hours=42))
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(
            estado='error', error_codigo='formato', id_contenedor='IGC1', intentos=1,
            error_detalle='Instagram rechazó la imagen o el texto (código 9007): revisa el formato.')
        self.pieza = pieza

    def test_vuelve_a_la_cola_solo_instagram_sin_tocar_facebook(self):
        with self.assertRaises(planificador.CambioNoPermitido) as ctx:
            planificador.reintentar(self.dueno, self.pieza.pk)
        self.assertIn('usa «Reintentar ahora» en Instagram', str(ctx.exception))
        html = self.entrar().get(URL, {'pestana': 'tablero', 'pieza': self.pieza.pk}).content.decode()
        for esperado in ('Reintentar ahora', 'value="reintentar_red"', 'no se vuelve a publicar',
                         'Esto es lo que pasará: Estaba programada para el'):
            self.assertIn(esperado, html)
        respuesta = self.entrar().post(URL, {'action': 'reintentar_red', 'pieza': self.pieza.pk,
                                             'destino': self.ig_destino.pk})
        self.assertEqual(respuesta.status_code, 302)
        ig, fb = (DestinoPublicacion.objects.get(pk=d.pk) for d in (self.ig_destino, self.fb_destino))
        self.assertEqual((ig.estado, ig.id_contenedor, ig.intentos, ig.error_codigo), ('pendiente', 'IGC1', 0, ''))
        self.assertEqual((fb.estado, fb.id_externo), ('publicada', '10_99'))
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        self.assertEqual(pieza.estado, 'publicando')
        pedido = pieza.opciones_red[planificador.CLAVE_FALTANTES]
        self.assertEqual((pedido['usuario'], pedido['destinos']), (self.dueno.pk, [ig.pk]))
        self.assertGreater(planificador.vence_destino(pieza, ig), self.ahora)
        self.assertLess(planificador.vence_destino(pieza, fb), self.ahora)
        self.assertEqual(planificador.huella(pieza), pieza.huella_aprobada)

    def test_quien_no_aprueba_no_puede(self):
        from whatsapp.models import PerfilSesionWhatsApp
        asesor = Usuario.objects.create(username='asesor', email='asesor@ejemplo.com', is_staff=True)
        for sesion in (self.ig, self.fb):
            PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=asesor, rol='asesor')
        with self.assertRaises(planificador.SinPermiso):
            planificador.reintentar_destino(asesor, self.pieza.pk, self.ig_destino.pk)
        self.assertEqual(DestinoPublicacion.objects.get(pk=self.ig_destino.pk).estado, 'error')
        with self.assertRaises(planificador.CambioNoPermitido):
            planificador.reintentar_destino(self.ajeno, self.pieza.pk, self.ig_destino.pk)

    def test_sin_ninguna_red_publicada_se_mantiene_lo_de_siempre(self):
        DestinoPublicacion.objects.filter(pk=self.fb_destino.pk).update(estado='error', id_externo='')
        with self.assertRaises(planificador.CambioNoPermitido) as ctx:
            planificador.reintentar(self.dueno, self.pieza.pk)
        self.assertEqual(str(ctx.exception), 'Ya pasó la tolerancia de la hora programada: edítala y elige una nueva hora.')
        html = self.entrar().get(URL, {'pestana': 'tablero', 'pieza': self.pieza.pk}).content.decode()
        self.assertNotIn('value="reintentar"', html)
        self.assertIn('value="reintentar_red"', html)

    def test_las_acciones_antiguas_ya_no_existen(self):
        for accion in ('publicar_faltantes', 'dejar_asi', 'corregir_red'):
            self.assertFalse(hasattr(planificador, accion), accion)
            respuesta = self.entrar().post(URL, {'action': accion, 'pieza': self.pieza.pk, 'red': 'instagram',
                                                 'texto_red': 'otro'})
            self.assertEqual(respuesta['Location'], URL, accion)
        self.assertEqual(DestinoPublicacion.objects.get(pk=self.ig_destino.pk).estado, 'error')
        self.assertTrue(DestinoPublicacion.objects.get(pk=self.ig_destino.pk).status)

    def test_descartar_instagram_sale_de_por_arreglar_y_sigue_publicada_en_facebook(self):
        from whatsapp.view_planificador import FuenteReal, condicion_pestana, presentar
        fuente = FuenteReal(self.dueno)
        self.assertTrue(fuente.base.filter(condicion_pestana('arreglar', self.ahora)).filter(pk=self.pieza.pk).exists())
        html = self.entrar().get(URL, {'pestana': 'tablero', 'pieza': self.pieza.pk}).content.decode()
        for esperado in ('value="descartar_red"', 'Descartar esta red', 'No se publicará en Instagram (Café Aurora IG)'):
            self.assertIn(esperado, html)
        respuesta = self.entrar().post(URL, {'action': 'descartar_red', 'pieza': self.pieza.pk,
                                             'destino': self.ig_destino.pk})
        self.assertEqual(respuesta.status_code, 302)
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        self.assertEqual(pieza.estado, 'publicada')
        self.assertFalse(fuente.base.filter(condicion_pestana('arreglar', self.ahora)).filter(pk=pieza.pk).exists())
        self.assertTrue(fuente.base.filter(condicion_pestana('publicada', self.ahora)).filter(pk=pieza.pk).exists())
        fb = DestinoPublicacion.objects.get(pk=self.fb_destino.pk)
        self.assertEqual((fb.status, fb.estado, fb.id_externo), (True, 'publicada', '10_99'))
        self.assertFalse(DestinoPublicacion.objects.get(pk=self.ig_destino.pk).status)
        nota = pieza.opciones_red[planificador.CLAVE_NO_PUBLICADO][0]
        self.assertEqual((nota['red'], nota['usuario'], nota['persona']), ('instagram', self.dueno.pk, 'dueno'))
        presentada = presentar(pieza, self.ahora)
        self.assertEqual(presentada.linea_estado,
                         ('publicada', f'Publicada en Facebook · Instagram descartada por dueno el {self.ahora:%d/%m}'))
        html = self.entrar().get(URL, {'pestana': 'tablero', 'pieza': pieza.pk}).content.decode()
        self.assertIn('No se publicó', html)
        self.assertIn('Lo dejó así dueno el', html)
        self.assertNotIn('value="reintentar_red"', html)

    def test_corregir_texto_solo_para_instagram(self):
        from whatsapp.planificador_publicar import texto_para
        respuesta = self.entrar().post(URL, {'action': 'editar_red', 'pieza': self.pieza.pk,
                                             'destino': self.ig_destino.pk, 'texto_red': 'Café nuevo #cafe'})
        self.assertEqual(respuesta.status_code, 302)
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        self.assertEqual((pieza.texto, texto_para(pieza, 'instagram', self.ig_destino), texto_para(pieza, 'facebook')),
                         ('Café', 'Café nuevo #cafe', 'Café'))
        self.assertEqual(planificador.huella(pieza), pieza.huella_aprobada)
        ig = DestinoPublicacion.objects.get(pk=self.ig_destino.pk)
        self.assertEqual((ig.estado, ig.id_contenedor), ('pendiente', ''))
        self.assertEqual(DestinoPublicacion.objects.get(pk=self.fb_destino.pk).estado, 'publicada')
        self.assertGreater(planificador.vence_destino(pieza, ig), self.ahora)
        with self.assertRaises(planificador.CambioNoPermitido):
            planificador.editar_destino(self.dueno, pieza.pk, self.fb_destino.pk, 'otro')

    def test_error_de_formato_avisa_la_imagen_y_duplica_para_instagram(self):
        from whatsapp.view_planificador import presentar
        presentada = presentar(PublicacionProgramada.objects.get(pk=self.pieza.pk), self.ahora, vista_completa=None)
        fallo = presentada.fallidos[0]
        self.assertEqual((fallo.red, fallo.puede_editar_red, fallo.imagen_red, fallo.aviso), ('instagram', True, False, ''))
        respuesta = self.entrar().post(URL, {'action': 'duplicar_para', 'pieza': self.pieza.pk, 'destino': self.ig_destino.pk})
        self.assertEqual(respuesta.status_code, 302)
        nueva = PublicacionProgramada.objects.exclude(pk=self.pieza.pk).get()
        self.assertIn(f'editar={nueva.pk}', respuesta['Location'])
        self.assertEqual((nueva.estado, nueva.texto, nueva.titulo), ('borrador', 'Café', 'Pieza 2 (para Instagram)'))
        self.assertEqual([(d.red, d.sesion_id) for d in DestinoPublicacion.objects.filter(publicacion=nueva)],
                         [('instagram', self.ig.pk)])
        self.assertEqual(PublicacionProgramada.objects.get(pk=self.pieza.pk).estado, 'error')
