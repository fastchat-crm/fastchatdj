"""Pruebas de la Bodega de videos (seguridad/bodega_videos.py, seguridad/view_bodega_videos.py y
scripts/registrar_videos_existentes.py). Base SQLite en memoria creada desde los modelos (sin correr las migraciones,
que en este servidor tardan más de una hora) y media en una carpeta temporal. La migración 0012 escrita a mano se
compara con el modelo en `MigracionYPlantillasTest`. Desde la raíz del proyecto:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_bodega_videos
"""
import importlib.util
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

from django.conf import settings  # noqa: E402
from django.core.exceptions import ValidationError  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.test import RequestFactory, TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from core.validadores import FileMaxSizeInMbValidator  # noqa: E402
from seguridad import bodega_videos as bodega  # noqa: E402
from seguridad import perfiles  # noqa: E402
from seguridad import view_bodega_videos as vista  # noqa: E402
from seguridad.models import VideoAutorizacion, ruta_video_autorizacion  # noqa: E402

RUTA = '/seguridad/bodega-videos/'
BASE = 'https://mensajeria.ejemplo.com'
MP4 = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 2048
WEBM = b'\x1a\x45\xdf\xa3' + b'\x00' * 1024
CARPETA = re.compile(r'^videos_autorizacion/[0-9a-f]{32}/[a-z0-9_]+\.(mp4|mov|webm)$')
SCRIPT = Path(settings.BASE_DIR) / 'scripts' / 'registrar_videos_existentes.py'
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    from django.db import connections
    connections['default'].settings_dict['TEST']['MIGRATE'] = False
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def crear_usuario(nombre, **extra):
    return Usuario.objects.create(username=nombre, first_name=nombre.title(), email=f'{nombre}@ejemplo.com', **extra)


def cargar_script():
    especificacion = importlib.util.spec_from_file_location('registrar_videos_existentes', SCRIPT)
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    return modulo


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('jefe_bv', is_superuser=True, is_staff=True)
        cls.staff = crear_usuario('staff_bv', is_staff=True)

    def setUp(self):
        self.media = tempfile.mkdtemp(prefix='bodega_videos_')
        self.addCleanup(shutil.rmtree, self.media, True)
        for ajuste in (override_settings(MEDIA_ROOT=self.media, URL_GENERAL=BASE, BASE_URL_PRODUCCION=BASE),):
            ajuste.enable()
            self.addCleanup(ajuste.disable)
        for parche in (mock.patch.object(perfiles, 'rutas_administrativas',
                                         return_value=perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS),
                       mock.patch.object(bodega, 'duracion_de', return_value=83),
                       mock.patch.object(vista, 'addData')):
            parche.start()
            self.addCleanup(parche.stop)
        self.render = mock.patch.object(vista, 'render', return_value=HttpResponse('pantalla')).start()
        self.addCleanup(mock.patch.stopall)
        self.fabrica = RequestFactory(SERVER_NAME='127.0.0.1')

    def peticion(self, metodo='get', datos=None, usuario=None, perfil=perfiles.ADMINISTRATIVO, ajax=True):
        extra = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'} if ajax else {}
        request = getattr(self.fabrica, metodo)(RUTA, data=datos or {}, **extra)
        request.user = usuario or self.admin
        request.session = {perfiles.CLAVE_SESION: perfil}
        request.is_ajax = ajax
        request._messages = mock.MagicMock()
        request._dont_enforce_csrf_checks = True
        return request

    def responder(self, datos, **kwargs):
        respuesta = vista.bodega_videos_view(self.peticion('post', datos, **kwargs))
        return respuesta, json.loads(respuesta.content)

    def subir(self, nombre='Demo WhatsApp.mp4', contenido=MP4, **cambios):
        datos = {'action': 'subir', 'titulo': 'Video 1 · WhatsApp', 'red': 'meta',
                 'permisos': 'whatsapp_business_messaging,  whatsapp_business_messaging, pages_manage_posts',
                 'descripcion': 'Muestra el envío y la recepción de mensajes.', 'estado': 'ensayo',
                 'donde_se_usa': 'Meta › App Review', 'guion': '1. Entrar', 'notas_revisor': '',
                 'archivo': SimpleUploadedFile(nombre, contenido, content_type='video/mp4')}
        datos.update(cambios)
        return self.responder(datos)

    def ruta_disco(self, video):
        return os.path.join(self.media, video.archivo.name)


class AccesoTest(Base):
    def test_superusuario_en_perfil_administrador_ve_la_pantalla(self):
        respuesta = vista.bodega_videos_view(self.peticion(ajax=False))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(self.render.call_args[0][1], 'seguridad/bodega_videos/panel.html')

    def test_superusuario_en_perfil_cliente_recibe_rechazo(self):
        respuesta, datos = self.subir()
        self.assertEqual(respuesta.status_code, 200, datos)
        respuesta = vista.bodega_videos_view(self.peticion('post', {'action': 'dar_de_baja', 'id': '1'},
                                                           perfil=perfiles.CLIENTE))
        self.assertIn(respuesta.status_code, (302, 403))
        self.assertTrue(VideoAutorizacion.objects.filter(status=True).exists())
        self.assertNotEqual(vista.bodega_videos_view(self.peticion(perfil=perfiles.CLIENTE)).status_code, 200)

    def test_staff_sin_superusuario_recibe_rechazo(self):
        for perfil in (perfiles.ADMINISTRATIVO, perfiles.CLIENTE):
            respuesta = vista.bodega_videos_view(self.peticion(
                'post', {'action': 'subir', 'titulo': 'x', 'red': 'meta', 'descripcion': 'x', 'estado': 'ensayo',
                         'archivo': SimpleUploadedFile('x.mp4', MP4)}, usuario=self.staff, perfil=perfil))
            self.assertIn(respuesta.status_code, (302, 403))
            self.assertNotEqual(vista.bodega_videos_view(self.peticion(usuario=self.staff, perfil=perfil)).status_code,
                                200)
        self.assertFalse(VideoAutorizacion.objects.exists())

    def test_la_ruta_es_administrativa_y_esta_en_conexiones_de_la_plataforma(self):
        from seguridad import etapas
        self.assertIn(RUTA, perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS)
        from seguridad.management.commands.seed_modulos import seccion_de_semilla
        self.assertEqual(seccion_de_semilla(RUTA)['nombre'], 'Conexiones de la plataforma')
        self.assertEqual(etapas.seccion_de_url(RUTA), perfiles.SECCION_ADMINISTRATIVA)


class SubidaTest(Base):
    def test_subir_guarda_en_carpeta_no_adivinable_con_nombre_saneado(self):
        respuesta, datos = self.subir(nombre='Mi Vídeo <demo>.MP4')
        self.assertEqual(respuesta.status_code, 200, datos)
        video = VideoAutorizacion.objects.get()
        self.assertRegex(video.archivo.name, CARPETA)
        self.assertTrue(video.archivo.name.endswith('/mi_video_demo.mp4'))
        self.assertTrue(os.path.exists(self.ruta_disco(video)))
        self.assertEqual((video.peso_bytes, video.duracion_seg, video.usuario_creacion_id),
                         (len(MP4), 83, self.admin.pk))
        self.assertEqual(video.permisos, 'whatsapp_business_messaging, pages_manage_posts')
        self.assertEqual(video.nombre_original, 'Mi Vídeo <demo>.MP4')

    def test_dos_subidas_no_comparten_carpeta(self):
        carpetas = {ruta_video_autorizacion(None, 'a.mp4').split('/')[1] for _ in range(50)}
        self.assertEqual(len(carpetas), 50)
        self.assertTrue(all(re.fullmatch(r'[0-9a-f]{32}', carpeta) for carpeta in carpetas))

    def test_webm_se_acepta(self):
        respuesta, datos = self.subir(nombre='demo.webm', contenido=WEBM)
        self.assertEqual(respuesta.status_code, 200, datos)

    def test_extension_invalida_se_rechaza(self):
        for nombre in ('demo.avi', 'demo.html', 'demo'):
            respuesta, datos = self.subir(nombre=nombre)
            self.assertEqual(respuesta.status_code, 400)
            self.assertIn('archivo', datos['campos'])
        self.assertFalse(VideoAutorizacion.objects.exists())

    def test_contenido_que_no_es_video_se_rechaza(self):
        respuesta, datos = self.subir(contenido=b'<html><script>alert(1)</script></html>')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('archivo', datos['campos'])
        self.assertFalse(VideoAutorizacion.objects.exists())

    def test_tamano_mayor_al_limite_se_rechaza(self):
        validador = next(v for v in VideoAutorizacion._meta.get_field('archivo').validators
                         if isinstance(v, FileMaxSizeInMbValidator))
        self.assertEqual(validador.fileSize, 80)
        grande = mock.Mock(file=mock.Mock(size=81 * 1000 * 1024))
        with self.assertRaises(ValidationError):
            validador(grande)
        with mock.patch.object(validador, 'fileSize', 0.001):
            respuesta, datos = self.subir()
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('archivo', datos['campos'])
        self.assertFalse(VideoAutorizacion.objects.exists())

    def test_subir_sin_archivo_se_rechaza(self):
        respuesta, datos = self.subir(archivo='')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('archivo', datos['campos'])

    def test_ventana_de_subir_se_arma(self):
        respuesta = vista.bodega_videos_view(self.peticion(datos={'action': 'formulario', 'modo': 'subir'}))
        html = json.loads(respuesta.content)['html']
        self.assertIn('name="archivo"', html)
        self.assertIn('accept=".mp4,.mov,.webm"', html)
        self.assertIn('data-bv-permiso="whatsapp_business_messaging"', html)
        self.assertIn('data-bv-permiso="video.publish"', html)


class AccionesTest(Base):
    def setUp(self):
        super().setUp()
        self.subir()
        self.video = VideoAutorizacion.objects.get()

    def test_enlace_copiado_es_absoluto_y_apunta_al_archivo(self):
        vista.bodega_videos_view(self.peticion(ajax=False))
        fila = self.render.call_args[0][2]['filas'][0]
        self.assertEqual(fila['enlace'], f'{BASE}/media/{self.video.archivo.name}')
        self.assertTrue(os.path.exists(os.path.join(self.media, fila['enlace'][len(BASE + '/media/'):])))
        self.assertEqual(fila['descarga'], 'video-1-whatsapp-meta.mp4')

    def test_filtros(self):
        self.subir(titulo='Demo TikTok', red='tiktok', permisos='video.publish', estado='listo')
        for filtros, esperados in (({'red': 'tiktok'}, ['Demo TikTok']), ({'estado': 'ensayo'}, ['Video 1 · WhatsApp']),
                                   ({'q': 'video.publish'}, ['Demo TikTok']), ({'red': 'linkedin'}, [])):
            vista.bodega_videos_view(self.peticion(datos=filtros, ajax=False))
            titulos = [f['video'].titulo for f in self.render.call_args[0][2]['filas']]
            self.assertEqual(titulos, esperados, filtros)

    def test_dar_de_baja_no_borra_el_archivo(self):
        ruta = self.ruta_disco(self.video)
        respuesta, datos = self.responder({'action': 'dar_de_baja', 'id': str(self.video.pk)})
        self.assertEqual(respuesta.status_code, 200, datos)
        self.video.refresh_from_db()
        self.assertFalse(self.video.status)
        self.assertTrue(os.path.exists(ruta))
        vista.bodega_videos_view(self.peticion(ajax=False))
        self.assertEqual(self.render.call_args[0][2]['filas'], [])

    def test_editar_cambia_datos_sin_tocar_el_archivo(self):
        nombre = self.video.archivo.name
        respuesta, datos = self.responder({'action': 'editar', 'id': str(self.video.pk), 'titulo': 'Nuevo título',
                                           'red': 'meta', 'permisos': 'pages_manage_posts', 'descripcion': 'Otra',
                                           'estado': 'enviado', 'donde_se_usa': '', 'guion': '',
                                           'notas_revisor': 'Pidieron subtítulos en inglés'})
        self.assertEqual(respuesta.status_code, 200, datos)
        self.video.refresh_from_db()
        self.assertEqual((self.video.titulo, self.video.estado, self.video.archivo.name),
                         ('Nuevo título', 'enviado', nombre))
        self.assertEqual(self.video.notas_revisor, 'Pidieron subtítulos en inglés')

    def test_reemplazar_cambia_de_carpeta_y_conserva_el_anterior(self):
        anterior = self.ruta_disco(self.video)
        respuesta, datos = self.responder({'action': 'reemplazar', 'id': str(self.video.pk),
                                           'archivo': SimpleUploadedFile('v2.mov', MP4 + b'\x01')})
        self.assertEqual(respuesta.status_code, 200, datos)
        self.video.refresh_from_db()
        self.assertRegex(self.video.archivo.name, CARPETA)
        self.assertTrue(self.video.archivo.name.endswith('/v2.mov'))
        self.assertTrue(os.path.exists(anterior))
        self.assertTrue(os.path.exists(self.ruta_disco(self.video)))
        self.assertEqual(self.video.peso_bytes, len(MP4) + 1)

    def test_reemplazar_con_extension_invalida_se_rechaza(self):
        nombre = self.video.archivo.name
        respuesta, datos = self.responder({'action': 'reemplazar', 'id': str(self.video.pk),
                                           'archivo': SimpleUploadedFile('v2.exe', MP4)})
        self.assertEqual(respuesta.status_code, 400)
        self.video.refresh_from_db()
        self.assertEqual(self.video.archivo.name, nombre)

    def test_video_dado_de_baja_no_se_edita(self):
        self.responder({'action': 'dar_de_baja', 'id': str(self.video.pk)})
        respuesta, _ = self.responder({'action': 'editar', 'id': str(self.video.pk), 'titulo': 'x', 'red': 'meta',
                                       'descripcion': 'x', 'estado': 'ensayo'})
        self.assertEqual(respuesta.status_code, 404)


class ScriptInicialTest(Base):
    def crear_archivos(self, nombres):
        for posicion, nombre in enumerate(nombres):
            carpeta = os.path.join(self.media, 'videos_meta', f'{posicion:032x}')
            os.makedirs(carpeta, exist_ok=True)
            with open(os.path.join(carpeta, nombre), 'wb') as archivo:
                archivo.write(MP4)

    def test_registra_los_cuatro_sin_mover_y_es_idempotente(self):
        script = cargar_script()
        nombres = [datos['archivo'] for datos in script.VIDEOS]
        self.assertEqual(len(nombres), 4)
        self.crear_archivos(nombres)
        antes = sorted(str(p) for p in Path(self.media).rglob('*') if p.is_file())
        self.assertEqual(len(script.aplicar(self.media)), 4)
        self.assertEqual(script.aplicar(self.media), [])
        self.assertEqual(VideoAutorizacion.objects.count(), 4)
        self.assertEqual(sorted(str(p) for p in Path(self.media).rglob('*') if p.is_file()), antes)
        for video in VideoAutorizacion.objects.all():
            self.assertTrue(video.archivo.name.startswith('videos_meta/'))
            self.assertEqual((video.red, video.estado, video.peso_bytes, video.duracion_seg), ('meta', 'ensayo', len(MP4), 83))
            self.assertTrue(video.descripcion and video.permisos and video.guion)
        self.assertTrue(all(registrado for _, _, registrado in script.plan(self.media)))

    def test_dado_de_baja_no_se_vuelve_a_registrar_y_falta_se_omite(self):
        script = cargar_script()
        self.crear_archivos([script.VIDEOS[0]['archivo']])
        self.assertEqual(len(script.aplicar(self.media)), 1)
        VideoAutorizacion.objects.update(status=False)
        self.assertEqual(script.aplicar(self.media), [])
        self.assertEqual([ruta for _, ruta, _ in script.plan(self.media)][1:], [None, None, None])


class MigracionYPlantillasTest(TestCase):
    def test_la_migracion_coincide_con_el_modelo(self):
        from django.apps import apps
        from django.db import connection
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ProjectState
        cambios = MigrationAutodetector(MigrationLoader(connection).project_state(),
                                        ProjectState.from_apps(apps))._detect_changes()
        operaciones = [op for migracion in cambios.get('seguridad', []) for op in migracion.operations
                       if getattr(op, 'model_name', getattr(op, 'name', '')).lower() == 'videoautorizacion']
        self.assertEqual(operaciones, [])

    def test_plantillas_css_y_js_sin_estilos_en_linea_ni_comentarios(self):
        base = Path(settings.BASE_DIR)
        for ruta in (*sorted((base / 'templates' / 'seguridad' / 'bodega_videos').glob('*.html')),
                     base / 'static' / 'css' / 'seguridad' / 'bodega_videos.css',
                     base / 'static' / 'js' / 'seguridad' / 'bodega_videos.js'):
            texto = ruta.read_text(encoding='utf-8')
            for prohibido in ('<style', 'style="', '{% static', '{% load static', '<!--', '{#', '/*', ' // '):
                self.assertNotIn(prohibido, texto, f'{ruta.name}: {prohibido}')
