"""Pruebas de los reels del planificador (lotes A1 y A2): migración 0081 (campos de video y `TrabajoVideo`), formulario
(imágenes, textos por escena, música con validación real y casilla de derechos), revisión, vista previa por fotogramas,
"esto es lo que pasará" con el tope del mes, cola (toma atómica, lease, candado de archivo, un trabajo a la vez,
`nice -n 19`, `-threads 2`, tope de 5 minutos), estado en la pantalla, alcance, limpieza de los MP4 y los arreglos
del revisor de carruseles (punto de 44 px, archivos huérfanos, nombres de red y botón de archivo en español). La
publicación del reel en Instagram y Facebook (lote A4) está en `test_planificador_reels_publicar.py`. ffmpeg y ffprobe siempre simulados; base SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_reels
"""
import fcntl
import io
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta
from unittest import mock

import django
import django.apps

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.db.migrations.autodetector import MigrationAutodetector  # noqa: E402
from django.db.migrations.loader import MigrationLoader  # noqa: E402
from django.db.migrations.state import ProjectState  # noqa: E402
from django.test import Client, TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import planificador, reel, reel_cola  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion, MedioPublicacion,  # noqa: E402
                             PerfilSesionWhatsApp, PublicacionProgramada, SesionWhatsApp, TrabajoVideo)

_entorno = {}
MEDIOS = tempfile.mkdtemp(prefix='planificador_reels_')
CANDADO = os.path.join(MEDIOS, 'reels.lock')
URL = '/publicaciones/planificador/'
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERTICAL = (1080, 1920)
MP3 = b'ID3\x03\x00\x00\x00\x00\x00\x00' + b'\xff\xfb\x90\x00' * 64
M4A = b'\x00\x00\x00\x20ftypM4A \x00\x00\x00\x00' + b'\x00' * 64


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def imagen_bytes(ancho=1080, alto=1920, formato='JPEG'):
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), (30, 60, 120)).save(salida, formato)
    return salida.getvalue()


def subida(nombre='foto.jpg', medidas=VERTICAL):
    return SimpleUploadedFile(nombre, imagen_bytes(*medidas), content_type='image/jpeg')


def musica(nombre='tema.mp3', contenido=MP3):
    return SimpleUploadedFile(nombre, contenido, content_type='audio/mpeg')


def sondeo(formato='mp3', segundos=95.0, codec='mp3'):
    return mock.patch('whatsapp.reel.sondear_audio', return_value=(formato, segundos, codec))


def armado_falso(duracion=24.0):
    """Simula `reel.armar`: escribe un MP4 vacío de prueba y anota con qué se llamó."""
    llamadas = []

    def armar(guion, imagenes, musica_ruta, salida, carpeta):
        llamadas.append({'guion': guion, 'imagenes': imagenes, 'musica': musica_ruta})
        with open(salida, 'wb') as archivo:
            archivo.write(b'\x00\x00\x00\x18ftypmp42video-de-prueba')
        return duracion
    armar.llamadas = llamadas
    return armar


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo', REEL_CANDADO=CANDADO)
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.asesor = Usuario.objects.create(username='asesor', email='asesor@ejemplo.com', is_staff=True)
        cls.ajeno = Usuario.objects.create(username='ajeno', email='ajeno@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('Café Aurora IG', 'instagram', cls.dueno)
        cls.fb = cls.sesion('Café Aurora', 'messenger', cls.dueno)
        cls.ig_ajena = cls.sesion('Otra marca IG', 'instagram', cls.ajeno)
        PerfilSesionWhatsApp.objects.create(sesion=cls.ig, usuario=cls.asesor, rol='asesor')
        PerfilSesionWhatsApp.objects.create(sesion=cls.fb, usuario=cls.asesor, rol='asesor')

    @classmethod
    def sesion(cls, nombre, proveedor, usuario):
        sesion = SesionWhatsApp.objects.create(nombre=nombre, proveedor=proveedor, estado='conectado', usuario=usuario,
                                               session_id=f'{proveedor}-{nombre}')
        if proveedor == 'instagram':
            ConfigInstagram.objects.create(sesion=sesion, ig_user_id=f'1784{sesion.pk}', page_id='p', access_token='EAAREEL1',
                                           webhook_verify_token='v')
        else:
            ConfigMessenger.objects.create(sesion=sesion, page_id=f'10{sesion.pk}', access_token='EAAREEL2',
                                           webhook_verify_token='v')
        return sesion

    def setUp(self):
        cache.clear()

    def pieza(self, *sesiones, imagenes=4, frases=('Tostamos cada mañana', 'Lo llevamos a tu oficina'), cuando=None,
              creador=None, con_musica=False, video=False, estado='borrador'):
        creador = creador or self.dueno
        pieza = PublicacionProgramada(titulo='Reel de temporada', texto='Café de temporada', tipo='reel',
                                      programada_para=cuando or datetime.now() + timedelta(days=1),
                                      usuario_creacion=creador,
                                      guion={'gancho': '¿Tu café se enfría esperando?', 'frases': list(frases),
                                             'cierre': 'Café fresco, sin esperas'})
        if con_musica:
            pieza.musica.save('musica.mp3', ContentFile(MP3), save=False)
            pieza.guion.update({'musica_nombre': 'tema.mp3', 'musica_seg': 95,
                                'derechos': {'usuario': creador.pk, 'fecha': '2026-11-29 10:00'}})
        if video:
            pieza.video.save('reel.mp4', ContentFile(b'mp4'), save=False)
            pieza.duracion_seg, pieza.formato = 24, 'vertical'
        pieza.save()
        for orden in range(imagenes):
            medio = MedioPublicacion(publicacion=pieza, orden=orden, usuario_creacion=creador)
            medio.imagen.save('imagen.jpg', ContentFile(imagen_bytes()), save=False)
            medio.save()
        for sesion in sesiones or (self.ig, self.fb):
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion, red=planificador.PROVEEDOR_RED[sesion.proveedor])
        if estado != 'borrador':
            pieza.estado, pieza.aprobada_por, pieza.aprobada_en = estado, self.dueno, datetime.now()
            pieza.huella_aprobada = planificador.huella(pieza)
            pieza.save()
        return pieza

    def recargar(self, pieza):
        return PublicacionProgramada.objects.get(pk=pieza.pk)

    def formulario(self, pieza=None, imagenes=(), audio=None, **cambios):
        from django.http import QueryDict
        from django.utils.datastructures import MultiValueDict
        datos = {'titulo': 'Reel de temporada', 'texto': 'Café de temporada', 'tipo': 'reel',
                 'cuentas': [self.ig.pk, self.fb.pk], 'gancho': '¿Tu café se enfría esperando?',
                 'frase_1': 'Tostamos cada mañana', 'frase_2': 'Lo llevamos a tu oficina',
                 'cierre': 'Café fresco, sin esperas',
                 'programada_para': (datetime.now() + timedelta(days=1)).strftime(planificador.FORMATO_FECHA)}
        datos.update(cambios)
        consulta = QueryDict(mutable=True)
        for clave, valor in datos.items():
            if isinstance(valor, (list, tuple)):
                consulta.setlist(clave, [str(v) for v in valor])
            elif valor is not None:
                consulta[clave] = str(valor)
        archivos = MultiValueDict({'imagenes': list(imagenes)})
        if audio is not None:
            archivos['musica'] = audio
        return planificador.PiezaForm(consulta, archivos, usuario=self.dueno, pieza=pieza)

    def trabajo(self, pieza, estado='pendiente', cliente=None, **extra):
        trabajo = TrabajoVideo(publicacion=pieza, cliente=cliente or self.dueno, estado=estado,
                               guion={'imagenes': [m.imagen.name for m in planificador.medios_de(pieza)],
                                      'gancho': 'g', 'frases': ['a', 'b'], 'cierre': 'c', 'musica': '',
                                      'marca': 'Café Aurora', 'color': '#1d4ed8'}, **extra)
        trabajo.save()
        return trabajo


class SistemaTest(Base):
    def test_sin_errores_del_sistema(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])

    def test_la_0081_cuelga_de_la_0080_y_no_queda_nada_pendiente(self):
        from django.db import connection
        cargador = MigrationLoader(connection)
        nodo = cargador.graph.nodes[('whatsapp', '0081_reel_video')]
        self.assertIn(('whatsapp', '0080_mediopublicacion_carrusel'), nodo.dependencies)
        self.assertEqual(len(cargador.graph.leaf_nodes('whatsapp')), 1)
        self.assertIn(('whatsapp', '0081_reel_video'), cargador.graph.forwards_plan(cargador.graph.leaf_nodes('whatsapp')[0]))
        self.assertEqual(sorted(type(op).__name__ for op in nodo.operations), ['AddField'] * 5 + ['CreateModel'])
        cambios = MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(django.apps.apps)).changes(
            graph=cargador.graph, trim_to_apps={'whatsapp'})
        self.assertEqual(cambios, {}, 'La migración 0081 no coincide con los modelos')
        with connection.cursor() as cursor:
            columnas = {c.name for c in connection.introspection.get_table_description(cursor, 'whatsapp_publicacionprogramada')}
            trabajo = {c.name for c in connection.introspection.get_table_description(cursor, 'whatsapp_trabajovideo')}
        self.assertTrue({'video', 'duracion_seg', 'formato', 'guion', 'musica'} <= columnas)
        self.assertTrue({'publicacion_id', 'cliente_id', 'estado', 'guion', 'intentos', 'bloqueado_hasta', 'bloqueado_por',
                         'segundos_render', 'motivo_error', 'status'} <= trabajo)

    def test_nombres_de_red_bien_escritos(self):
        for red, nombre in (('linkedin', 'LinkedIn'), ('youtube', 'YouTube'), ('tiktok', 'TikTok'),
                            ('instagram', 'Instagram'), ('facebook', 'Facebook')):
            self.assertEqual(planificador.NOMBRE_RED[red], nombre)

    def test_el_reel_esta_habilitado_en_instagram_y_facebook(self):
        self.assertIn('reel', planificador.TIPOS_HABILITADOS)
        self.assertIn(('reel', 'Reel'), planificador.TIPOS_FORMULARIO)
        self.assertEqual(planificador.REDES_REEL, ('instagram', 'facebook'))


class FotogramasTest(Base):
    def test_gancho_frases_y_cierre_en_su_escena_y_dentro_de_la_duracion(self):
        escenas = reel.escenas(4, 'G', ['F1', 'F2'], 'C')
        self.assertEqual([(e['imagen'], e['tipo'], e['texto']) for e in escenas],
                         [(0, 'gancho', 'G'), (1, 'frase', 'F1'), (2, 'frase', 'F2'), (3, 'cierre', 'C')])
        self.assertEqual(escenas[0]['inicio'], 0.2)
        self.assertEqual(escenas[-1]['fin'], 24.0)
        tres = reel.escenas(3, 'G', ['F1', 'F2', 'F3'], 'C')
        self.assertEqual([e['imagen'] for e in tres], [0, 1, 1, 1, 2])
        self.assertTrue(all(a['fin'] <= b['inicio'] + 0.01 for a, b in zip(tres, tres[1:])))

    def test_el_comando_usa_timeout_nice_19_dos_hilos_y_el_tope_de_5_minutos(self):
        carpeta = tempfile.mkdtemp(dir=MEDIOS)
        rutas = []
        for i in range(3):
            ruta = os.path.join(carpeta, f'{i}.jpg')
            with open(ruta, 'wb') as archivo:
                archivo.write(imagen_bytes(1080, 1350))
            rutas.append(ruta)
        salida = os.path.join(carpeta, 'reel.mp4')
        visto = {}

        def ejecutar(orden, **opciones):
            visto.update(orden=orden, **opciones)
            with open(salida, 'wb') as archivo:
                archivo.write(b'mp4')
            return subprocess.CompletedProcess(orden, 0)
        guion = {'gancho': 'G', 'frases': ['A', 'B'], 'cierre': 'C', 'marca': 'Café Aurora', 'color': '#1d4ed8'}
        self.assertEqual(reel.armar(guion, rutas, os.path.join(carpeta, 'tema.mp3'), salida, carpeta, ejecutar=ejecutar), 24.0)
        orden = visto['orden']
        self.assertEqual(orden[:8], ['timeout', '-k', '10', '300', 'nice', '-n', '19', 'ffmpeg'])
        self.assertEqual(orden[orden.index('-threads') + 1], '2')
        self.assertEqual(orden[orden.index('-filter_complex_threads') + 1], '2')
        self.assertEqual(visto['timeout'], 315)
        for pedazo in ('libx264', 'yuv420p', '+faststart', 'open-gop=0', 'aac', '48000'):
            self.assertIn(pedazo, orden)
        self.assertEqual(orden[-1], salida)

        def falla(orden, **opciones):
            return subprocess.CompletedProcess(orden, 1, b'', b'/ruta/secreta: error')
        os.remove(salida)
        with self.assertRaises(reel.ErrorReel) as error:
            reel.armar(guion, rutas, None, salida, carpeta, ejecutar=falla)
        self.assertNotIn('/', str(error.exception))
        with self.assertRaises(reel.ErrorReel):
            reel.armar(guion, rutas[:2], None, salida, carpeta, ejecutar=falla)

        def vencio(orden, **opciones):
            return subprocess.CompletedProcess(orden, 124)
        with self.assertRaises(subprocess.TimeoutExpired):
            reel.armar(guion, rutas, None, salida, carpeta, ejecutar=vencio)

    def test_si_vence_la_espera_se_mata_el_grupo_entero(self):
        import time
        marca = os.path.join(tempfile.mkdtemp(dir=MEDIOS), 'pid')
        with self.assertRaises(subprocess.TimeoutExpired):
            reel.ejecutar_en_grupo(['sh', '-c', f'echo $$ > {marca}; sleep 30 & sleep 30 & wait'], timeout=1)
        time.sleep(0.3)
        with open(marca) as archivo:
            grupo = int(archivo.read().strip())
        with self.assertRaises(ProcessLookupError):
            os.killpg(grupo, 0)


class FormularioTest(Base):
    def test_un_reel_con_cuatro_imagenes_y_sus_textos_se_guarda_en_borrador_sin_musica(self):
        form = self.formulario(imagenes=[subida(f'{i}.jpg', (1080, 1350)) for i in range(4)])
        self.assertTrue(form.is_valid(), form.errors)
        pieza = planificador.guardar(form, self.dueno)
        self.assertEqual((pieza.tipo, pieza.estado), ('reel', 'borrador'))
        self.assertEqual(len(planificador.medios_de(pieza)), 4)
        self.assertEqual(planificador.textos_reel(pieza), ('¿Tu café se enfría esperando?',
                                                           ['Tostamos cada mañana', 'Lo llevamos a tu oficina'],
                                                           'Café fresco, sin esperas'))
        self.assertFalse(pieza.musica)
        self.assertFalse(pieza.video)

    def test_cantidad_de_imagenes_y_textos_obligatorios(self):
        pocas = self.formulario(imagenes=[subida(f'{i}.jpg') for i in range(2)])
        self.assertFalse(pocas.is_valid())
        self.assertIn('Un reel lleva de 3 a 5 imágenes: tiene 2.', pocas.errores_carrusel)
        muchas = self.formulario(imagenes=[subida(f'{i}.jpg') for i in range(6)])
        self.assertFalse(muchas.is_valid())
        sin_textos = self.formulario(imagenes=[subida(f'{i}.jpg') for i in range(3)], gancho='', frase_2='', cierre='  ')
        self.assertFalse(sin_textos.is_valid())
        self.assertEqual(set(sin_textos.errors) >= {'gancho', 'frase_1', 'cierre'}, True)

    def test_musica_valida_con_la_casilla_guarda_la_declaracion(self):
        with sondeo():
            form = self.formulario(imagenes=[subida(f'{i}.jpg') for i in range(3)], audio=musica(),
                                   derechos_musica='1')
            self.assertTrue(form.is_valid(), form.errors)
        pieza = planificador.guardar(form, self.dueno)
        self.assertTrue(pieza.musica.name.endswith('.mp3'))
        self.assertTrue(pieza.musica.name.startswith(f'planificador/u{self.dueno.pk}/'))
        self.assertEqual(pieza.guion['musica_nombre'], 'tema.mp3')
        self.assertEqual(pieza.guion['derechos']['usuario'], self.dueno.pk)

    def test_la_casilla_de_derechos_es_obligatoria_si_hay_musica(self):
        with sondeo():
            form = self.formulario(imagenes=[subida(f'{i}.jpg') for i in range(3)], audio=musica())
            self.assertFalse(form.is_valid())
        self.assertEqual(form.errors['derechos_musica'], [planificador.TEXTO_FALTA_DERECHOS])

    def test_valida_el_audio_en_el_servidor(self):
        imagenes = lambda: [subida(f'{i}.jpg') for i in range(3)]  # noqa: E731
        casos = [
            (musica('tema.wav', b'RIFF....WAVE'), sondeo(), 'Sube la música en MP3 o M4A.'),
            (musica('falso.mp3', b'esto no es audio, es texto'), sondeo(), 'El archivo no es un audio MP3 válido.'),
            (musica('tema.m4a', MP3), sondeo('mov,mp4,m4a', 60, 'aac'), 'El archivo no es un audio M4A válido.'),
            (musica('tema.mp3'), sondeo('mov,mp4,m4a', 60, 'aac'), 'El archivo no es un audio MP3 válido.'),
            (musica('tema.mp3'), mock.patch('whatsapp.reel.sondear_audio', return_value=None),
             'El archivo no es un audio MP3 válido.'),
            (musica('largo.mp3'), sondeo(segundos=11 * 60), 'La música dura 11 min: sube una de hasta 10 minutos.'),
            (musica('pesado.mp3', MP3 + b'\x00' * (15 * 1024 * 1024)), sondeo(), 'La música pesa más de 15 MB.'),
        ]
        for archivo, parche, mensaje in casos:
            with self.subTest(archivo=archivo.name, mensaje=mensaje), parche:
                form = self.formulario(imagenes=imagenes(), audio=archivo, derechos_musica='1')
                self.assertFalse(form.is_valid())
                self.assertEqual(form.errors['musica'], [mensaje])
                self.assertNotIn(MEDIOS, str(form.errors))
        with sondeo('mov,mp4,m4a', 60, 'aac'):
            form = self.formulario(imagenes=imagenes(), audio=musica('tema.m4a', M4A), derechos_musica='1')
            self.assertTrue(form.is_valid(), form.errors)

    def test_editar_textos_imagenes_o_musica_descarta_el_video(self):
        pieza = self.pieza(video=True)
        nombre_video = pieza.video.name
        orden = ','.join(f'm{m.pk}' for m in planificador.medios_de(pieza))
        igual = self.formulario(pieza, orden_medios=orden, frase_1='Tostamos cada mañana')
        self.assertTrue(igual.is_valid(), igual.errors)
        self.assertTrue(planificador.guardar(igual, self.dueno, pieza).video)
        cambio = self.formulario(pieza, orden_medios=orden, frase_1='Tostamos cada tarde')
        self.assertTrue(cambio.is_valid(), cambio.errors)
        with self.captureOnCommitCallbacks(execute=True):
            editada = planificador.guardar(cambio, self.dueno, self.recargar(pieza))
        self.assertFalse(editada.video)
        self.assertIsNone(editada.duracion_seg)
        self.assertFalse(os.path.exists(os.path.join(MEDIOS, nombre_video)))

    def test_el_video_descartado_no_reusa_lo_que_ya_se_subio_a_meta(self):
        pieza = self.pieza(video=True)
        DestinoPublicacion.objects.filter(publicacion=pieza).update(estado='error', id_contenedor='c-viejo')
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='error')
        orden = ','.join(f'm{m.pk}' for m in planificador.medios_de(pieza))
        igual = self.formulario(pieza, orden_medios=orden)
        self.assertTrue(igual.is_valid(), igual.errors)
        planificador.guardar(igual, self.dueno, self.recargar(pieza))
        self.assertEqual(set(DestinoPublicacion.objects.filter(publicacion=pieza).values_list('id_contenedor', flat=True)),
                         {'c-viejo'})
        cambio = self.formulario(pieza, orden_medios=orden, cierre='Café fresco, siempre')
        self.assertTrue(cambio.is_valid(), cambio.errors)
        editada = planificador.guardar(cambio, self.dueno, self.recargar(pieza))
        self.assertFalse(editada.video)
        self.assertEqual(set(DestinoPublicacion.objects.filter(publicacion=pieza).values_list('id_contenedor', flat=True)),
                         {''})

    def test_no_se_edita_mientras_el_video_se_arma(self):
        pieza = self.pieza()
        self.trabajo(pieza, 'procesando')
        orden = ','.join(f'm{m.pk}' for m in planificador.medios_de(pieza))
        form = self.formulario(pieza, orden_medios=orden)
        self.assertTrue(form.is_valid(), form.errors)
        with self.assertRaisesMessage(planificador.CambioNoPermitido, planificador.TEXTO_VIDEO_ARMANDOSE):
            planificador.guardar(form, self.dueno, pieza)

    def test_dejar_de_ser_reel_borra_musica_y_video(self):
        pieza = self.pieza(con_musica=True, video=True)
        archivos = [pieza.musica.name, pieza.video.name]
        form = self.formulario(pieza, tipo='publicacion', cuentas=[self.fb.pk])
        self.assertTrue(form.is_valid(), form.errors)
        with self.captureOnCommitCallbacks(execute=True):
            editada = planificador.guardar(form, self.dueno, pieza)
        self.assertEqual((editada.tipo, bool(editada.musica), bool(editada.video), editada.guion), ('publicacion', False, False, {}))
        for nombre in archivos:
            self.assertFalse(os.path.exists(os.path.join(MEDIOS, nombre)))


class HuerfanosTest(Base):
    def test_si_la_transaccion_falla_se_borran_los_archivos_ya_guardados(self):
        antes = set()
        for raiz, _carpetas, archivos in os.walk(MEDIOS):
            antes |= {os.path.join(raiz, a) for a in archivos}
        with sondeo():
            form = self.formulario(imagenes=[subida(f'{i}.jpg') for i in range(3)], audio=musica(), derechos_musica='1')
            self.assertTrue(form.is_valid(), form.errors)
        with mock.patch.object(DestinoPublicacion, 'save', side_effect=RuntimeError('falla de base')):
            with self.assertRaises(RuntimeError):
                planificador.guardar(form, self.dueno)
        despues = set()
        for raiz, _carpetas, archivos in os.walk(MEDIOS):
            despues |= {os.path.join(raiz, a) for a in archivos}
        self.assertEqual(despues - antes, set())
        self.assertFalse(PublicacionProgramada.objects.exists())

    def test_guardar_medios_solo_tambien_limpia_si_falla(self):
        pieza = self.pieza(imagenes=0)
        form = self.formulario(imagenes=[subida(f'{i}.jpg') for i in range(3)])
        self.assertTrue(form.is_valid(), form.errors)
        escritos = []
        original = MedioPublicacion.save

        def guardar_y_fallar(medio, *args, **kwargs):
            escritos.append(medio.imagen.name)
            if len(escritos) == 2:
                raise RuntimeError('falla')
            return original(medio, *args, **kwargs)
        with mock.patch.object(MedioPublicacion, 'save', guardar_y_fallar):
            with self.assertRaises(RuntimeError):
                planificador._guardar_medios(form, pieza, self.dueno.pk)
        for nombre in escritos:
            self.assertFalse(os.path.exists(os.path.join(MEDIOS, nombre)), nombre)


class RevisionTest(Base):
    def puntos(self, pieza):
        return planificador.revision(pieza, planificador.destinos_de(pieza))

    def test_sin_video_no_se_aprueba(self):
        pieza = self.pieza()
        puntos = self.puntos(pieza)
        self.assertIn(('error', 'Arma el video: revisa la vista previa y usa «Aceptar y armar el video».'), puntos)
        self.assertIn(('ok', '4 imágenes, una por escena, en el orden de la vista previa'), puntos)
        self.assertIn(('ok', 'Sin música: el reel sale sin audio'), puntos)
        self.assertNotIn(('error', planificador.TEXTO_TIPO_NO_DISPONIBLE), puntos)

    def test_con_video_listo_se_aprueba_y_la_huella_incluye_el_video(self):
        pieza = self.pieza(con_musica=True, video=True)
        puntos = self.puntos(pieza)
        self.assertEqual(planificador.bloqueantes(puntos), [])
        self.assertIn(('ok', 'Video de 24 s: Instagram y Facebook aceptan de 3 a 90 s'), puntos)
        self.assertIn(('ok', 'Vertical 9:16 (1080 × 1920)'), puntos)
        self.assertTrue(any('declaraste que tienes los derechos' in t for _n, t in puntos))
        lineas = planificador.que_pasara(pieza, planificador.destinos_de(pieza))
        self.assertTrue(any(l.startswith('Instagram (Café Aurora IG): sale un reel de 24 s') for l in lineas))
        self.assertTrue(any(l.startswith('Facebook (Café Aurora): sale un reel de la página de 24 s') for l in lineas))
        self.assertIn('El video se borra del servidor 30 días después de publicado.', lineas)
        self.assertEqual(planificador.aprobar(self.dueno, pieza.pk), 'Pieza aprobada: sale sola a su hora.')
        pieza = self.recargar(pieza)
        self.assertEqual(pieza.estado, 'programada')
        antes = planificador.huella(pieza)
        pieza.video = ''
        self.assertNotEqual(planificador.huella(pieza), antes)

    def test_red_que_no_admite_reel_y_textos_que_faltan(self):
        pieza = self.pieza(frases=('Solo una',))
        destinos = planificador.destinos_de(pieza)
        destinos[0].red = 'linkedin'
        puntos = planificador.revision(pieza, destinos)
        self.assertIn(('error', 'El reel solo sale en Instagram y Facebook: quita LinkedIn.'), puntos)
        self.assertIn(('error', 'El reel lleva 2 o 3 frases para las escenas del medio.'), puntos)


class TopeTest(Base):
    def test_diez_por_mes_uno_en_cola_y_los_errores_no_cuentan(self):
        pieza = self.pieza()
        for _ in range(9):
            self.trabajo(pieza, 'listo')
        self.trabajo(pieza, 'error')
        cupo = planificador.cupo_reels(self.dueno.pk)
        self.assertEqual((cupo.limite, cupo.usados, cupo.quedan, cupo.en_cola), (10, 9, 1, 0))
        self.assertEqual(planificador.bloqueo_cupo(cupo), '')
        lineas = planificador.que_pasara_armar(pieza, cupo)
        self.assertIn('Esto usará 1 de tus 10 reels del mes: llevas 9 y te quedarán 0.', lineas)
        mensaje = planificador.encolar_reel(self.dueno, pieza.pk)
        self.assertIn('usó 1 de tus 10 reels del mes', mensaje)
        otra = self.pieza()
        with self.assertRaisesMessage(planificador.CambioNoPermitido, 'Ya tienes un reel en cola'):
            planificador.encolar_reel(self.dueno, otra.pk)
        TrabajoVideo.objects.filter(estado='pendiente').update(estado='listo')
        with self.assertRaisesMessage(planificador.CambioNoPermitido, 'Ya usaste tus 10 reels de este mes.'):
            planificador.encolar_reel(self.dueno, otra.pk)

    def test_el_tope_se_configura_por_plan_y_por_cliente(self):
        from seguridad.models import ParametroSistema
        ParametroSistema.objects.create(clave='planificador_reels_mes', etiqueta='Reels por mes', tipo='entero', valor='20')
        cache.clear()
        self.assertEqual(planificador.limite_reels(self.dueno.pk), 20)
        ParametroSistema.objects.create(clave=f'planificador_reels_mes_u{self.dueno.pk}', etiqueta='Reels del cliente',
                                        tipo='entero', valor='3')
        cache.clear()
        self.assertEqual(planificador.limite_reels(self.dueno.pk), 3)
        self.assertEqual(planificador.limite_reels(self.ajeno.pk), 20)

    def test_descartar_mientras_se_arma_cuenta_y_los_errores_del_sistema_no(self):
        pieza = self.pieza()
        self.trabajo(pieza, 'error', motivo_error=planificador.TEXTO_PIEZA_CAMBIO)
        self.trabajo(pieza, 'error', motivo_error=reel_cola.TEXTO_TOPE)
        self.trabajo(pieza, 'error', motivo_error=reel_cola.TEXTO_GENERICO)
        self.assertEqual(planificador.cupo_reels(self.dueno.pk).usados, 1)

    def test_el_inicio_del_mes_va_en_hora_local(self):
        from datetime import timezone as zona
        from django.utils import timezone
        pieza = self.pieza()
        trabajo = self.trabajo(pieza, 'listo')
        ahora = datetime.now()
        primero_utc = datetime(ahora.year, ahora.month, 1, 3, 0, tzinfo=zona.utc)
        local = timezone.make_naive(primero_utc)
        self.assertEqual(local.day != 1 or local.hour != 3, True)
        TrabajoVideo.objects.filter(pk=trabajo.pk).update(fecha_registro=local.replace(hour=0, minute=30))
        self.assertEqual(planificador.cupo_reels(self.dueno.pk, primero_utc).usados, 1)

    def test_el_mes_anterior_no_cuenta(self):
        pieza = self.pieza()
        viejo = self.trabajo(pieza, 'listo')
        TrabajoVideo.objects.filter(pk=viejo.pk).update(fecha_registro=datetime.now().replace(day=1) - timedelta(days=2))
        self.assertEqual(planificador.cupo_reels(self.dueno.pk).usados, 0)

    def test_encolar_exige_el_guion_completo_y_sin_video(self):
        incompleta = self.pieza(imagenes=2)
        with self.assertRaisesMessage(planificador.CambioNoPermitido, 'Antes de armar el video: Un reel lleva de 3 a 5'):
            planificador.encolar_reel(self.dueno, incompleta.pk)
        lista = self.pieza(video=True)
        with self.assertRaisesMessage(planificador.CambioNoPermitido, 'El video ya está listo.'):
            planificador.encolar_reel(self.dueno, lista.pk)
        self.assertEqual(TrabajoVideo.objects.count(), 0)

    def test_el_guion_en_cola_lleva_imagenes_musica_y_marca(self):
        from crm.models import PerfilNegocioIA
        PerfilNegocioIA.objects.update_or_create(usuario=self.dueno, defaults={'nombre_empresa': 'Café Aurora'})
        pieza = self.pieza(con_musica=True)
        planificador.encolar_reel(self.dueno, pieza.pk)
        trabajo = TrabajoVideo.objects.get()
        self.assertEqual((trabajo.estado, trabajo.cliente_id), ('pendiente', self.dueno.pk))
        self.assertEqual(trabajo.guion['imagenes'], [m.imagen.name for m in planificador.medios_de(pieza)])
        self.assertEqual(trabajo.guion['musica'], pieza.musica.name)
        self.assertEqual(trabajo.guion['marca'], 'Café Aurora')
        self.assertRegex(trabajo.guion['color'], r'^#[0-9a-f]{6}$')


class AlcanceTest(Base):
    def test_un_ajeno_no_encola_ni_ve_el_estado(self):
        pieza = self.pieza()
        with self.assertRaisesMessage(planificador.CambioNoPermitido, planificador.NO_ENCONTRADA):
            planificador.encolar_reel(self.ajeno, pieza.pk)
        self.assertEqual(TrabajoVideo.objects.count(), 0)

    def test_un_asesor_no_encola_un_borrador_ajeno_pero_si_el_suyo(self):
        pieza = self.pieza()
        with self.assertRaises(planificador.SinPermiso):
            planificador.encolar_reel(self.asesor, pieza.pk)
        propia = self.pieza(creador=self.asesor)
        planificador.encolar_reel(self.asesor, propia.pk)
        self.assertEqual(TrabajoVideo.objects.get().cliente_id, self.dueno.pk)


class ColaTest(Base):
    def test_toma_atomica_un_solo_proceso_gana(self):
        pieza = self.pieza()
        trabajo = self.trabajo(pieza)
        ahora = datetime.now()
        primero = reel_cola.tomar(ahora, 'host:1')
        self.assertEqual((primero.pk, primero.estado, primero.bloqueado_por, primero.intentos), (trabajo.pk, 'procesando', 'host:1', 1))
        self.assertEqual(primero.bloqueado_hasta, ahora + timedelta(minutes=10))
        self.assertIsNone(reel_cola.tomar(ahora, 'host:2'))
        with mock.patch.object(TrabajoVideo.objects, 'filter', wraps=TrabajoVideo.objects.filter) as filtro:
            reel_cola.tomar(ahora, 'host:3')
        self.assertTrue(any(llamada.kwargs.get('estado') == 'pendiente' for llamada in filtro.call_args_list))

    def test_lease_vencido_vuelve_a_la_cola_y_al_segundo_queda_con_error(self):
        pieza = self.pieza()
        trabajo = self.trabajo(pieza, 'procesando', intentos=1, bloqueado_por='host:9',
                               bloqueado_hasta=datetime.now() - timedelta(minutes=1))
        self.assertEqual(reel_cola.recuperar_vencidos(datetime.now()), 1)
        trabajo.refresh_from_db()
        self.assertEqual((trabajo.estado, trabajo.bloqueado_por), ('pendiente', ''))
        TrabajoVideo.objects.filter(pk=trabajo.pk).update(estado='procesando', intentos=2,
                                                          bloqueado_hasta=datetime.now() - timedelta(minutes=1))
        reel_cola.recuperar_vencidos(datetime.now())
        trabajo.refresh_from_db()
        self.assertEqual((trabajo.estado, trabajo.motivo_error), ('error', reel_cola.TEXTO_INTERRUMPIDO))
        vigente = self.trabajo(pieza, 'procesando', bloqueado_hasta=datetime.now() + timedelta(minutes=5))
        reel_cola.recuperar_vencidos(datetime.now())
        vigente.refresh_from_db()
        self.assertEqual(vigente.estado, 'procesando')

    def test_procesar_deja_el_video_en_la_pieza_y_borra_la_carpeta_temporal(self):
        pieza = self.pieza(con_musica=True)
        planificador.encolar_reel(self.dueno, pieza.pk)
        armar = armado_falso()
        resumen = reel_cola.procesar_cola(armar=armar, ruta=CANDADO)
        self.assertEqual((resumen['listos'], resumen['errores']), (1, 0))
        trabajo = TrabajoVideo.objects.get()
        self.assertEqual(trabajo.estado, 'listo')
        self.assertIsNotNone(trabajo.segundos_render)
        pieza = self.recargar(pieza)
        self.assertRegex(pieza.video.name, rf'^planificador/u{self.dueno.pk}/\d{{4}}/\d{{2}}/[0-9a-f]{{32}}\.mp4$')
        self.assertEqual((pieza.duracion_seg, pieza.formato, pieza.estado), (24, 'vertical', 'borrador'))
        self.assertTrue(os.path.exists(os.path.join(MEDIOS, pieza.video.name)))
        llamada = armar.llamadas[0]
        self.assertEqual(len(llamada['imagenes']), 4)
        self.assertTrue(llamada['musica'].endswith('.mp3'))
        self.assertEqual(planificador.bloqueantes(planificador.revision(pieza, planificador.destinos_de(pieza))), [])
        self.assertEqual(TrabajoVideo.objects.get().guion['salida'], pieza.video.name)

    def test_el_video_nuevo_descarta_lo_que_quedo_subido_a_meta(self):
        pieza = self.pieza()
        DestinoPublicacion.objects.filter(publicacion=pieza).update(id_contenedor='c-de-antes')
        planificador.encolar_reel(self.dueno, pieza.pk)
        self.assertEqual(reel_cola.procesar_cola(armar=armado_falso(), ruta=CANDADO)['listos'], 1)
        self.assertEqual(set(DestinoPublicacion.objects.filter(publicacion=pieza).values_list('id_contenedor', flat=True)),
                         {''})

    def test_un_trabajo_a_la_vez_y_en_orden(self):
        primera, segunda = self.pieza(), self.pieza()
        self.trabajo(primera)
        self.trabajo(segunda, cliente=self.ajeno)
        orden = []

        def armar(guion, imagenes, musica_ruta, salida, carpeta):
            orden.append(TrabajoVideo.objects.filter(estado='procesando').count())
            with open(salida, 'wb') as archivo:
                archivo.write(b'mp4')
            return 24.0
        reel_cola.procesar_cola(armar=armar, ruta=CANDADO)
        self.assertEqual(orden, [1, 1])
        self.assertEqual(list(TrabajoVideo.objects.values_list('estado', flat=True)), ['listo', 'listo'])

    def test_con_el_candado_tomado_no_arma_nada(self):
        pieza = self.pieza()
        self.trabajo(pieza)
        armar = armado_falso()
        with open(CANDADO, 'a+') as otro:
            fcntl.flock(otro.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                resumen = reel_cola.procesar_cola(armar=armar, ruta=CANDADO)
            finally:
                fcntl.flock(otro.fileno(), fcntl.LOCK_UN)
        self.assertTrue(resumen['ocupado'])
        self.assertEqual(armar.llamadas, [])
        self.assertEqual(TrabajoVideo.objects.get().estado, 'pendiente')

    def test_errores_sin_rutas_tope_y_reintentar(self):
        pieza = self.pieza()
        planificador.encolar_reel(self.dueno, pieza.pk)

        def tarda(*_args):
            raise subprocess.TimeoutExpired(['ffmpeg', '/srv/secreto'], 300)
        reel_cola.procesar_cola(armar=tarda, ruta=CANDADO)
        trabajo = TrabajoVideo.objects.get()
        self.assertEqual((trabajo.estado, trabajo.motivo_error), ('error', reel_cola.TEXTO_TOPE))
        self.assertEqual(planificador.cupo_reels(self.dueno.pk).usados, 0)
        planificador.encolar_reel(self.dueno, pieza.pk)

        def revienta(*_args):
            raise ValueError(f'{MEDIOS}/archivo token=EAAREEL1')
        reel_cola.procesar_cola(armar=revienta, ruta=CANDADO)
        ultimo = TrabajoVideo.objects.order_by('-id').first()
        self.assertEqual(ultimo.motivo_error, reel_cola.TEXTO_GENERICO)
        self.assertNotIn('/', ultimo.motivo_error)
        self.assertFalse(self.recargar(pieza).video)

    def test_si_falta_una_imagen_queda_con_error(self):
        pieza = self.pieza()
        planificador.encolar_reel(self.dueno, pieza.pk)
        os.remove(planificador.medios_de(pieza)[0].imagen.path)
        armar = armado_falso()
        reel_cola.procesar_cola(armar=armar, ruta=CANDADO)
        self.assertEqual(TrabajoVideo.objects.get().motivo_error, reel_cola.TEXTO_FALTAN_ARCHIVOS)
        self.assertEqual(armar.llamadas, [])

    def test_si_la_pieza_se_descarta_mientras_se_arma_el_video_no_se_guarda(self):
        pieza = self.pieza()
        planificador.encolar_reel(self.dueno, pieza.pk)

        def armar_y_descartar(guion, imagenes, musica_ruta, salida, carpeta):
            PublicacionProgramada.objects.filter(pk=pieza.pk).update(status=False)
            with open(salida, 'wb') as archivo:
                archivo.write(b'mp4')
            return 24.0
        antes = {os.path.join(r, a) for r, _c, archivos in os.walk(MEDIOS) for a in archivos}
        resumen = reel_cola.procesar_cola(armar=armar_y_descartar, ruta=CANDADO)
        self.assertEqual(resumen['descartados'], 1)
        trabajo = TrabajoVideo.objects.get()
        self.assertEqual((trabajo.estado, trabajo.motivo_error), ('error', reel_cola.TEXTO_PIEZA_CAMBIO))
        self.assertFalse(self.recargar(pieza).video)
        despues = {os.path.join(r, a) for r, _c, archivos in os.walk(MEDIOS) for a in archivos}
        self.assertEqual(despues - antes, set())

    def test_borra_temporales_viejos_y_el_mp4_que_dejo_un_armado_muerto(self):
        import time
        carpeta = tempfile.mkdtemp(dir=MEDIOS)
        vieja, nueva = os.path.join(carpeta, 'reel_viejo'), os.path.join(carpeta, 'reel_nuevo')
        otra = os.path.join(carpeta, 'otra_cosa')
        for ruta in (vieja, nueva, otra):
            os.makedirs(ruta)
        hace = time.time() - 2 * 3600
        os.utime(vieja, (hace, hace))
        os.utime(otra, (hace, hace))
        self.assertEqual(reel_cola.limpiar_temporales(carpeta=carpeta), 1)
        self.assertEqual((os.path.exists(vieja), os.path.exists(nueva), os.path.exists(otra)), (False, True, True))
        pieza = self.pieza()
        huerfano = 'planificador/u1/2026/11/huerfano.mp4'
        os.makedirs(os.path.join(MEDIOS, 'planificador/u1/2026/11'), exist_ok=True)
        with open(os.path.join(MEDIOS, huerfano), 'wb') as archivo:
            archivo.write(b'mp4')
        trabajo = self.trabajo(pieza, 'procesando', intentos=1, bloqueado_por='host:9',
                               bloqueado_hasta=datetime.now() - timedelta(minutes=1))
        TrabajoVideo.objects.filter(pk=trabajo.pk).update(guion={**trabajo.guion, 'salida': huerfano})
        reel_cola.recuperar_vencidos(datetime.now())
        self.assertFalse(os.path.exists(os.path.join(MEDIOS, huerfano)))
        self.assertEqual(TrabajoVideo.objects.get(pk=trabajo.pk).estado, 'pendiente')

    def test_descartar_cancela_lo_que_esperaba_en_cola(self):
        pieza = self.pieza()
        planificador.encolar_reel(self.dueno, pieza.pk)
        planificador.descartar(self.dueno, pieza.pk)
        self.assertEqual(TrabajoVideo.objects.get().estado, 'error')


class LimpiezaTest(Base):
    def test_treinta_dias_tras_publicar_y_24_horas_tras_descartar(self):
        ahora = datetime.now()
        publicada_vieja = self.pieza(video=True, con_musica=True)
        publicada_nueva = self.pieza(video=True)
        descartada_vieja = self.pieza(video=True)
        descartada_nueva = self.pieza(video=True)
        borrador = self.pieza(video=True)
        con_error = self.pieza(video=True, cuando=ahora - timedelta(days=40))
        PublicacionProgramada.objects.filter(pk=con_error.pk).update(estado='error')
        for pieza, dias in ((publicada_vieja, 31), (publicada_nueva, 29)):
            PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='publicada')
            DestinoPublicacion.objects.filter(publicacion=pieza).update(estado='publicada',
                                                                         publicada_en=ahora - timedelta(days=dias))
        PublicacionProgramada.objects.filter(pk=descartada_vieja.pk).update(status=False, fecha_modificacion=ahora - timedelta(hours=25))
        PublicacionProgramada.objects.filter(pk=descartada_nueva.pk).update(status=False, fecha_modificacion=ahora - timedelta(hours=23))
        archivo_viejo = os.path.join(MEDIOS, publicada_vieja.video.name)
        self.assertTrue(os.path.exists(archivo_viejo))
        self.assertEqual(reel_cola.limpiar_videos(ahora), 3)
        self.assertFalse(os.path.exists(archivo_viejo))
        estado = {p.pk: (bool(p.video), bool(p.musica)) for p in PublicacionProgramada.objects.all()}
        self.assertEqual(estado[publicada_vieja.pk], (False, False))
        self.assertEqual(estado[descartada_vieja.pk], (False, False))
        self.assertTrue(estado[publicada_nueva.pk][0])
        self.assertTrue(estado[descartada_nueva.pk][0])
        self.assertTrue(estado[borrador.pk][0])
        self.assertTrue(estado[con_error.pk][0])
        self.assertEqual(reel_cola.limpiar_videos(ahora), 0)


class PantallaTest(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        for usuario in (cls.dueno, cls.asesor, cls.ajeno):
            usuario.groups.add(grupo)

    def entrar(self, usuario=None):
        cliente = Client()
        cliente.force_login(usuario or self.dueno)
        return cliente

    def test_el_modal_ofrece_el_reel_con_textos_musica_y_casilla(self):
        html = self.entrar().get(URL, {'nueva': '1'}).content.decode()
        self.assertIn('id="pl-tipo-reel" value="reel" data-pl-tipo-nombre="Reel">', html)
        self.assertNotIn('Reel · próximamente', html)
        for esperado in ('id="pl-gancho" name="gancho"', 'id="pl-frase-3" name="frase_3"', 'id="pl-cierre" name="cierre"',
                         'id="pl-musica" name="musica" type="file" accept=".mp3,.m4a"', 'name="derechos_musica"',
                         planificador.TEXTO_DERECHOS, 'data-pl-maximo-reel="5"', 'Elegir imagen', 'Elegir música',
                         'Agregar imágenes', 'Ningún archivo elegido', 'class="pl-archivo-input"'):
            self.assertIn(esperado, html)
        self.assertNotIn('class="form-control pl-control" id="pl-imagenes"', html)

    def test_guardar_un_reel_desde_la_pantalla_y_ver_fotogramas_y_lo_que_pasara(self):
        cliente = self.entrar()
        datos = {'action': 'guardar', 'titulo': 'Reel de temporada', 'texto': 'Café', 'tipo': 'reel',
                 'cuentas': [self.ig.pk, self.fb.pk], 'gancho': '¿Tu café <b>se enfría</b>?', 'frase_1': 'Uno',
                 'frase_2': 'Dos', 'cierre': 'Tres',
                 'programada_para': (datetime.now() + timedelta(days=1)).strftime(planificador.FORMATO_FECHA),
                 'imagenes': [subida(f'{i}.jpg') for i in range(3)]}
        respuesta = cliente.post(URL, datos)
        self.assertEqual(respuesta.status_code, 302, respuesta.content[:400])
        pieza = PublicacionProgramada.objects.get()
        html = cliente.get(URL, {'pieza': pieza.pk}).content.decode()
        self.assertEqual(html.count('class="pl-fotograma"'), 4)
        self.assertIn('&lt;b&gt;se enfría&lt;/b&gt;', html)
        self.assertNotIn('<b>se enfría</b>', html)
        for esperado in ('Vista previa por fotogramas', 'pl-zona-arriba', 'Esto es lo que pasará al armar el video',
                         'Esto usará 1 de tus 10 reels del mes', 'value="armar_reel"', 'Aceptar y armar el video',
                         'Arma el video: revisa la vista previa', 'Después lo revisas y lo apruebas para que salga a su hora',
                         'Borrador · falta el video'):
            self.assertIn(esperado, html)
        respuesta = cliente.post(URL, {'action': 'armar_reel', 'pieza': pieza.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(TrabajoVideo.objects.get().estado, 'pendiente')
        html = cliente.get(URL, {'pieza': pieza.pk}).content.decode()
        self.assertIn('En cola', html)
        self.assertIn('Borrador · armando video', html)
        self.assertIn(f'data-pl-reel-espera="?estado_video={pieza.pk}"', html)
        self.assertNotIn('value="armar_reel"', html)
        self.assertNotIn(f'editar={pieza.pk}" data-pl-modal="editar"', html)
        estado = cliente.get(URL, {'estado_video': pieza.pk}).json()
        self.assertEqual((estado['error'], estado['estado']), (False, 'pendiente'))
        reel_cola.procesar_cola(armar=armado_falso(), ruta=CANDADO)
        html = cliente.get(URL, {'pieza': pieza.pk}).content.decode()
        self.assertIn('Video listo', html)
        self.assertIn('<video class="pl-reel-video" src="/media/planificador/', html)
        self.assertIn('Borrador · espera aprobación', html)
        self.assertRegex(html, r'<button type="submit" class="btn pl-btn btn-primary"><i class="fa fa-check')
        self.assertIn('Esto es lo que pasará al aprobar', html)
        self.assertIn('sale un reel de 24 s con el texto', html)

    def test_estado_de_un_reel_ajeno_responde_como_inexistente(self):
        pieza = self.pieza()
        respuesta = self.entrar(self.ajeno).get(URL, {'estado_video': pieza.pk})
        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(respuesta.json()['message'], planificador.NO_ENCONTRADA)
        respuesta = self.entrar(self.ajeno).post(URL, {'action': 'armar_reel', 'pieza': pieza.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(TrabajoVideo.objects.count(), 0)

    def test_error_muestra_el_motivo_y_permite_volver_a_armar(self):
        pieza = self.pieza()
        self.trabajo(pieza, 'error', motivo_error=reel_cola.TEXTO_TOPE)
        html = self.entrar().get(URL, {'pieza': pieza.pk}).content.decode()
        self.assertIn('No se pudo armar', html)
        self.assertIn(reel_cola.TEXTO_TOPE, html)
        self.assertIn('Volver a armar el video', html)

    def test_tope_lleno_avisa_y_deshabilita(self):
        pieza = self.pieza()
        otra = self.pieza()
        for _ in range(10):
            self.trabajo(otra, 'listo')
        html = self.entrar().get(URL, {'pieza': pieza.pk}).content.decode()
        self.assertIn('Ya usaste tus 10 reels de este mes.', html)
        self.assertRegex(html, r'<button type="submit" class="btn pl-btn btn-primary" disabled><i class="fa fa-film')

    def test_plantillas_css_y_js_sin_comentarios_ni_estilos_ni_outline(self):
        rutas = ['templates/whatsapp/planificador/_form.html', 'templates/whatsapp/planificador/_panel.html',
                 'templates/whatsapp/planificador/_reel.html', 'templates/whatsapp/planificador/_chip.html',
                 'templates/whatsapp/planificador/planificador.html', 'static/css/whatsapp/planificador.css',
                 'static/js/whatsapp/planificador.js']
        for ruta in rutas:
            with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
                texto = archivo.read()
            for prohibido in ('btn-outline', '<style', '{#', '<!--', '/*', '00cdff', 'btn-info', '{% static', 'innerHTML'):
                self.assertNotIn(prohibido, texto, f'{prohibido} en {ruta}')
            self.assertIsNone(re.search(r'\b(vos|podés|tenés|elegí|subí|arrastrá|quitá|armá)\b', texto), ruta)
        with open(os.path.join(RAIZ, 'templates/whatsapp/planificador/planificador.html'), encoding='utf-8') as archivo:
            plantilla = archivo.read()
        self.assertRegex(plantilla, r'/static/css/whatsapp/planificador\.css\?v\d+\.\d+')
        self.assertRegex(plantilla, r'/static/js/whatsapp/planificador\.js\?v\d+\.\d+')

    def test_el_punto_del_carrusel_mide_44_en_celular(self):
        with open(os.path.join(RAIZ, 'static/css/whatsapp/planificador.css'), encoding='utf-8') as archivo:
            css = archivo.read()
        bloque = css[css.index('@media (max-width: 575.98px) {\n    .pl-carrusel-alt'):]
        bloque = bloque[:bloque.index('\n}\n')]
        self.assertRegex(bloque, r'\.pl-carrusel-punto \{\s+width: 44px;\s+height: 44px;')
