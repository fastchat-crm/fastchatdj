"""Pruebas del reel con el video propio de la persona (pedido del dueño 2026-12-10: Reel y Video siguen siendo tipos
distintos; el reel acepta además un video vertical subido). Formulario (vertical 9:16, de 3 a 90 s, MP4 o MOV), guardado
sin imágenes ni armado, revisión, publicación en Instagram y Facebook con `video_subido`, que la cola nunca lo arme ni
gaste cupo, que el tipo Video no cambió y que ffprobe respete la rotación del celular. ffprobe y Graph siempre
simulados; base SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_reel_subido
"""
import io
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.http import QueryDict  # noqa: E402
from django.test import Client, TestCase, override_settings  # noqa: E402
from django.utils.datastructures import MultiValueDict  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import planificador, planificador_publicar as pp, reel, reel_cola  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion, MedioPublicacion,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp, TrabajoVideo)

_entorno = {}
MEDIOS = tempfile.mkdtemp(prefix='planificador_reel_subido_')
CANDADO = os.path.join(MEDIOS, 'reels.lock')
URL = '/publicaciones/planificador/'
AHORA = datetime(2026, 12, 10, 10, 0, 0)
MP4 = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 2036
WEBM = b'\x1a\x45\xdf\xa3' + b'\x00' * 2044
VERTICAL = {'formato': 'mov,mp4,m4a', 'duracion': 20.2, 'ancho': 1080, 'alto': 1920, 'codec': 'h264'}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def imagen_bytes():
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (1080, 1920), (30, 60, 120)).save(salida, 'JPEG')
    return salida.getvalue()


def video(nombre='mi reel.mp4', contenido=MP4):
    return SimpleUploadedFile(nombre, contenido, content_type='video/mp4')


def sondeo(**cambios):
    return mock.patch('whatsapp.reel.sondear_video', return_value={**VERTICAL, **cambios})


def ok(**datos):
    return {'success': True, 'status': 200, 'error': None, **datos}


class Graph:
    """Graph simulado: anota cada llamada y responde lo de siempre."""

    def __init__(self):
        self.llamadas = []

    def _r(self, nombre, *args, defecto=None):
        self.llamadas.append((nombre,) + args)
        return defecto

    def de(self, nombre):
        return [llamada for llamada in self.llamadas if llamada[0] == nombre]

    def crear_contenedor_reel(self, sid, url, caption='', share_to_feed=True, thumb_offset=None):
        return self._r('crear_contenedor_reel', sid, url, caption, defecto=ok(creation_id='REEL1'))

    def estado_contenedor(self, sid, creation_id):
        return self._r('estado_contenedor', sid, creation_id, defecto=ok(status_code='FINISHED'))

    def publicar_contenedor(self, sid, creation_id):
        return self._r('publicar_contenedor', sid, creation_id, defecto=ok(post_id='1790555'))

    def enlace_media(self, sid, media_id):
        return self._r('enlace_media', sid, media_id, defecto='https://www.instagram.com/reel/ABC/')

    def cupo_publicacion(self, sid):
        return self._r('cupo_publicacion', sid, defecto=ok(usadas=1, total=100))

    def listar_publicaciones(self, sid, limite=25):
        return self._r('listar_publicaciones', sid, limite, defecto=ok(publicaciones=[]))

    def iniciar_reel(self, sid):
        return self._r('iniciar_reel', sid, defecto=ok(video_id='777', upload_url=''))

    def subir_reel(self, sid, video_id, url):
        return self._r('subir_reel', sid, video_id, url, defecto=ok())

    def publicar_reel(self, sid, video_id, descripcion=''):
        return self._r('publicar_reel', sid, video_id, descripcion, defecto=ok(post_id=''))

    def crear_contenedor_historia_video(self, sid, url):
        return self._r('crear_contenedor_historia_video', sid, url, defecto=ok(creation_id='HIST1'))

    def iniciar_historia_video(self, sid):
        return self._r('iniciar_historia_video', sid, defecto=ok(video_id='888'))

    def publicar_historia_video(self, sid, video_id):
        return self._r('publicar_historia_video', sid, video_id, defecto=ok(post_id='5550001'))

    def historia_de_foto(self, sid, photo_id):
        return self._r('historia_de_foto', sid, photo_id, defecto=ok(post_id='', url=''))

    def estado_reel(self, sid, video_id):
        return self._r('estado_reel', sid, video_id, defecto=ok(
            video_status='ready', subida='complete', proceso='complete', publicacion='complete', publicado=True,
            enlace='https://www.facebook.com/reel/777'))


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo', REEL_CANDADO=CANDADO)
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('Café Aurora IG', 'instagram')
        cls.fb = cls.sesion('Café Aurora', 'messenger')

    @classmethod
    def sesion(cls, nombre, proveedor):
        sesion = SesionWhatsApp.objects.create(nombre=nombre, proveedor=proveedor, estado='conectado', usuario=cls.dueno,
                                               session_id=f'{proveedor}-{nombre}')
        if proveedor == 'instagram':
            ConfigInstagram.objects.create(sesion=sesion, ig_user_id=f'1784{sesion.pk}', page_id='p',
                                           access_token='EAASUBIDO1', webhook_verify_token='v')
        else:
            ConfigMessenger.objects.create(sesion=sesion, page_id=f'10{sesion.pk}', access_token='EAASUBIDO2',
                                           webhook_verify_token='v')
        return sesion

    def setUp(self):
        cache.clear()

    def formulario(self, pieza=None, archivo=None, sondear=None, **cambios):
        datos = {'titulo': 'Reel de temporada', 'texto': 'Café de temporada', 'tipo': 'reel', 'origen_reel': 'subido',
                 'cuentas': [self.ig.pk, self.fb.pk],
                 'programada_para': (datetime.now() + timedelta(days=1)).strftime(planificador.FORMATO_FECHA)}
        datos.update(cambios)
        consulta = QueryDict(mutable=True)
        for clave, valor in datos.items():
            if isinstance(valor, (list, tuple)):
                consulta.setlist(clave, [str(v) for v in valor])
            elif valor is not None:
                consulta[clave] = str(valor)
        archivos = MultiValueDict({'video_subido': [archivo]} if archivo is not None else {})
        with sondear or sondeo():
            form = planificador.PiezaForm(consulta, archivos, usuario=self.dueno, pieza=pieza)
            form.is_valid()
        return form

    def subido(self, estado='borrador', cuando=None, **medidas):
        datos = {'segundos': 20, 'ancho': 1080, 'alto': 1920, 'extension': 'mp4', 'bytes': len(MP4), 'nombre': 'r.mp4',
                 **medidas}
        pieza = PublicacionProgramada(titulo='Reel propio', texto='Café de temporada', tipo='reel',
                                      programada_para=cuando or datetime.now() + timedelta(days=1),
                                      usuario_creacion=self.dueno, opciones_red={'video': datos},
                                      duracion_seg=datos['segundos'], formato='vertical')
        pieza.video_subido.save('video.mp4', ContentFile(MP4), save=False)
        pieza.save()
        for sesion in (self.ig, self.fb):
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion,
                                              red=planificador.PROVEEDOR_RED[sesion.proveedor])
        if estado != 'borrador':
            pieza.estado, pieza.aprobada_por, pieza.aprobada_en = estado, self.dueno, AHORA - timedelta(days=1)
            pieza.huella_aprobada = planificador.huella(pieza)
            pieza.save()
        return pieza

    def recargar(self, pieza):
        return PublicacionProgramada.objects.get(pk=pieza.pk)


class FormularioTest(Base):
    def test_video_vertical_se_guarda_sin_imagenes_ni_armado_y_pasa_la_revision(self):
        form = self.formulario(archivo=video())
        self.assertTrue(form.is_valid(), form.errors)
        pieza = planificador.guardar(form, self.dueno)
        self.assertEqual((pieza.tipo, pieza.estado, pieza.duracion_seg, pieza.formato), ('reel', 'borrador', 20, 'vertical'))
        self.assertRegex(pieza.video_subido.name, r'^planificador/u\d+/\d{4}/\d{2}/[0-9a-f]{32}\.mp4$')
        self.assertFalse(pieza.video)
        self.assertEqual(planificador.medios_de(pieza), [])
        self.assertTrue(planificador.reel_subido(pieza))
        self.assertEqual(planificador.video_de_reel(pieza).name, pieza.video_subido.name)
        puntos = planificador.revision(pieza, planificador.destinos_de(pieza))
        self.assertEqual(planificador.bloqueantes(puntos), [])
        self.assertIn(('ok', 'Tu video vertical de 20 s · 1080 × 1920: sale tal cual, sin armar'), puntos)
        lineas = planificador.que_pasara(pieza, planificador.destinos_de(pieza))
        self.assertTrue(any(l.startswith('Instagram (Café Aurora IG): sale un reel de 20 s') for l in lineas))
        self.assertEqual(planificador.aprobar(self.dueno, pieza.pk), 'Pieza aprobada: sale sola a su hora.')

    def test_video_horizontal_da_el_error_de_9_16(self):
        form = self.formulario(archivo=video(), sondear=sondeo(ancho=1920, alto=1080))
        self.assertFalse(form.is_valid())
        self.assertIn('Un reel es vertical 9:16 (1080 × 1920). Tu video es 1920 × 1080.', form.errors['video_subido'])

    def test_video_de_120_segundos_da_error(self):
        form = self.formulario(archivo=video(), sondear=sondeo(duracion=120.0))
        self.assertFalse(form.is_valid())
        self.assertIn('El video dura 2 min 00 s: un reel dura de 3 a 90 s.', form.errors['video_subido'])

    def test_vertical_muy_pequeno_y_webm_no_sirven(self):
        pequeno = self.formulario(archivo=video(), sondear=sondeo(ancho=360, alto=640))
        self.assertIn('Un reel mide al menos 540 × 960 (mejor 1080 × 1920). Tu video es 360 × 640.',
                      pequeno.errors['video_subido'])
        webm = self.formulario(archivo=video('mi reel.webm', WEBM))
        self.assertIn(planificador.TEXTO_REEL_EXTENSION, webm.errors['video_subido'])

    def test_sin_video_pide_subirlo_y_solo_instagram_y_facebook(self):
        sin = self.formulario()
        self.assertIn(planificador.TEXTO_REEL_SIN_VIDEO, sin.errors['video_subido'])
        pieza = self.subido()
        destinos = planificador.destinos_de(pieza)
        destinos[0].red = 'linkedin'
        puntos = planificador.revision(pieza, destinos)
        self.assertIn(('error', 'El reel solo sale en Instagram y Facebook: quita LinkedIn.'), puntos)

    def test_sin_la_opcion_un_reel_con_imagenes_sigue_siendo_armado(self):
        form = self.formulario(origen_reel=None)
        self.assertFalse(form.reel_subido)
        self.assertIn('gancho', form.errors)

    def test_pasar_un_reel_armado_a_video_propio_quita_imagenes_musica_y_video_armado(self):
        pieza = PublicacionProgramada(titulo='Reel', texto='Hola', tipo='reel', usuario_creacion=self.dueno,
                                      programada_para=datetime.now() + timedelta(days=1),
                                      guion={'gancho': 'G', 'frases': ['A', 'B'], 'cierre': 'C'})
        pieza.musica.save('musica.mp3', ContentFile(b'ID3' + b'\x00' * 64), save=False)
        pieza.video.save('reel.mp4', ContentFile(MP4), save=False)
        pieza.duracion_seg, pieza.formato = 24, 'vertical'
        pieza.save()
        for orden in range(3):
            medio = MedioPublicacion(publicacion=pieza, orden=orden, usuario_creacion=self.dueno)
            medio.imagen.save('imagen.jpg', ContentFile(imagen_bytes()), save=False)
            medio.save()
        for sesion in (self.ig, self.fb):
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion,
                                              red=planificador.PROVEEDOR_RED[sesion.proveedor])
        self.assertEqual(planificador.datos_iniciales(pieza)['origen_reel'], 'armado')
        form = self.formulario(pieza=pieza, archivo=video(), sondear=sondeo(duracion=45.0))
        self.assertTrue(form.is_valid(), form.errors)
        with self.captureOnCommitCallbacks(execute=True):
            planificador.guardar(form, self.dueno, pieza=pieza)
        pieza = self.recargar(pieza)
        self.assertEqual((bool(pieza.video), bool(pieza.musica), pieza.guion, pieza.duracion_seg), (False, False, {}, 45))
        self.assertTrue(pieza.video_subido)
        self.assertEqual(planificador.medios_de(pieza), [])
        self.assertEqual(planificador.datos_iniciales(pieza)['origen_reel'], 'subido')

    def test_volver_a_armado_borra_el_video_subido(self):
        pieza = self.subido()
        imagenes = [SimpleUploadedFile(f'{i}.jpg', imagen_bytes(), content_type='image/jpeg') for i in range(3)]
        datos = QueryDict(mutable=True)
        for clave, valor in {'titulo': 'Reel', 'texto': 'Hola', 'tipo': 'reel', 'origen_reel': 'armado', 'gancho': 'G',
                             'frase_1': 'A', 'frase_2': 'B', 'cierre': 'C',
                             'programada_para': (datetime.now() + timedelta(days=1)).strftime(planificador.FORMATO_FECHA)
                             }.items():
            datos[clave] = valor
        datos.setlist('cuentas', [str(self.ig.pk), str(self.fb.pk)])
        form = planificador.PiezaForm(datos, MultiValueDict({'imagenes': imagenes}), usuario=self.dueno, pieza=pieza)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.reel_subido)
        with self.captureOnCommitCallbacks(execute=True):
            planificador.guardar(form, self.dueno, pieza=pieza)
        pieza = self.recargar(pieza)
        self.assertFalse(pieza.video_subido)
        self.assertNotIn('video', pieza.opciones_red)
        self.assertEqual(len(planificador.medios_de(pieza)), 3)
        self.assertFalse(planificador.reel_subido(pieza))


class PublicarTest(Base):
    def correr(self, ig, fb):
        return pp.publicar_pendientes(ahora=AHORA, servicios={'instagram': ig, 'facebook': fb}, pausa=lambda _s: None)

    def test_instagram_y_facebook_publican_el_video_subido(self):
        pieza = self.subido(estado='programada', cuando=AHORA - timedelta(minutes=5))
        ig, fb = Graph(), Graph()
        resumen = self.correr(ig, fb)
        self.assertEqual(resumen['publicadas'], 2)
        esperada = f'https://fastchat.ejemplo{pieza.video_subido.url}'
        self.assertEqual(ig.de('crear_contenedor_reel')[0][2], esperada)
        self.assertEqual(fb.de('subir_reel')[0][3], esperada)
        self.assertEqual(self.recargar(pieza).estado, 'publicada')


class HistoriaEnVideoTest(Base):
    def historia(self, **cambios):
        return self.formulario(archivo=video(), tipo='historia', origen_reel=None, **cambios)

    def test_historia_con_video_se_guarda_y_dice_lo_que_pasara(self):
        form = self.historia()
        self.assertTrue(form.is_valid(), form.errors)
        pieza = planificador.guardar(form, self.dueno)
        self.assertEqual(pieza.tipo, 'historia')
        self.assertTrue(planificador.historia_en_video(pieza))
        destinos = planificador.destinos_de(pieza)
        puntos = planificador.revision(pieza, destinos)
        self.assertEqual(planificador.bloqueantes(puntos), [])
        self.assertIn(('ok', 'Instagram: sale como historia en video (24 h)'), puntos)
        self.assertIn(('ok', 'Facebook: sale como historia en video (24 h)'), puntos)
        lineas = planificador.que_pasara(pieza, destinos)
        self.assertTrue(any(l.startswith('Instagram (Café Aurora IG): sale 1 historia en video de 20 s') for l in lineas),
                        lineas)
        self.assertTrue(any(l.startswith('Facebook (Café Aurora): sale 1 historia en video de 20 s') for l in lineas))

    def test_mas_de_60_s_da_el_motivo_por_red(self):
        form = self.historia(sondear=sondeo(duracion=75.0))
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors['video_subido'],
                         ['Instagram: la historia debe durar de 3 a 60 s; tu video dura 1 min 15 s. Quita la cuenta o '
                          'sube otro video.',
                          'Facebook: la historia debe durar de 3 a 60 s; tu video dura 1 min 15 s. Quita la cuenta o '
                          'sube otro video.'])

    def test_horizontal_solo_lo_rechaza_facebook(self):
        form = self.historia(sondear=sondeo(ancho=1920, alto=1080))
        self.assertEqual(form.errors['video_subido'],
                         ['Facebook: la historia es vertical 9:16; tu video es 1920 × 1080. Quita la cuenta o sube otro '
                          'video.'])
        self.assertTrue(self.historia(sondear=sondeo(ancho=1920, alto=1080), cuentas=[self.ig.pk]).is_valid())

    def test_publica_la_historia_en_video_en_instagram_y_facebook(self):
        form = self.historia()
        self.assertTrue(form.is_valid(), form.errors)
        pieza = planificador.guardar(form, self.dueno)
        pieza.programada_para = AHORA - timedelta(minutes=5)
        pieza.estado, pieza.aprobada_por, pieza.aprobada_en = 'programada', self.dueno, AHORA - timedelta(days=1)
        pieza.huella_aprobada = planificador.huella(pieza)
        pieza.save()
        ig, fb = Graph(), Graph()
        resumen = pp.publicar_pendientes(ahora=AHORA, servicios={'instagram': ig, 'facebook': fb},
                                         pausa=lambda _s: None)
        self.assertEqual(resumen['publicadas'], 2)
        esperada = f'https://fastchat.ejemplo{pieza.video_subido.url}'
        self.assertEqual(ig.de('crear_contenedor_historia_video')[0][2], esperada)
        self.assertEqual(ig.de('publicar_contenedor')[0][2], 'HIST1')
        self.assertEqual(fb.de('iniciar_historia_video'), [('iniciar_historia_video', 'messenger-Café Aurora')])
        self.assertEqual(fb.de('subir_reel')[0][2:], ('888', esperada))
        self.assertEqual(fb.de('publicar_historia_video')[0][2], '888')
        self.assertFalse(fb.de('iniciar_reel'))
        self.assertEqual(self.recargar(pieza).estado, 'publicada')


class ColaTest(Base):
    def test_un_reel_con_video_propio_no_se_arma_ni_gasta_cupo(self):
        pieza = self.subido()
        antes = planificador.cupo_reels(self.dueno.pk).usados
        with self.assertRaisesMessage(planificador.CambioNoPermitido, planificador.TEXTO_REEL_NO_SE_ARMA):
            planificador.encolar_reel(self.dueno, pieza.pk)
        self.assertEqual(TrabajoVideo.objects.count(), 0)
        self.assertEqual(planificador.cupo_reels(self.dueno.pk).usados, antes)

    def test_la_cola_no_pone_un_video_armado_sobre_un_reel_con_video_propio(self):
        pieza = self.subido()
        TrabajoVideo.objects.create(publicacion=pieza, cliente=self.dueno, estado='pendiente',
                                    guion={'imagenes': [], 'gancho': 'g', 'frases': ['a', 'b'], 'cierre': 'c',
                                           'musica': '', 'marca': 'Café Aurora', 'color': '#1d4ed8'})

        def armar(guion, imagenes, musica_ruta, salida, carpeta):
            with open(salida, 'wb') as archivo:
                archivo.write(MP4)
            return 24.0
        reel_cola.procesar_cola(armar=armar, ruta=CANDADO)
        pieza = self.recargar(pieza)
        self.assertFalse(pieza.video)
        self.assertTrue(pieza.video_subido)


class VideoATodasLasRedesTest(Base):
    def test_el_tipo_video_sale_como_reel_en_instagram_y_facebook_sin_volverse_reel(self):
        form = self.formulario(archivo=video(), tipo='video', origen_reel=None)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.reel_subido)
        pieza = planificador.guardar(form, self.dueno)
        self.assertEqual(pieza.tipo, 'video')
        self.assertEqual([planificador.forma_en_red(pieza, d.red) for d in planificador.destinos_de(pieza)],
                         ['reel', 'reel'])

    def pieza_video(self, estado='borrador', cuando=None, **medidas):
        datos = {'segundos': 20, 'ancho': 1080, 'alto': 1920, 'extension': 'mp4', 'bytes': len(MP4), 'nombre': 'v.mp4',
                 **medidas}
        pieza = PublicacionProgramada(titulo='Video', texto='Café de temporada', tipo='video',
                                      programada_para=cuando or datetime.now() + timedelta(days=1),
                                      usuario_creacion=self.dueno, opciones_red={'video': datos})
        pieza.video_subido.save('video.mp4', ContentFile(MP4), save=False)
        pieza.save()
        for sesion in (self.ig, self.fb):
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion,
                                              red=planificador.PROVEEDOR_RED[sesion.proveedor])
        if estado != 'borrador':
            pieza.estado, pieza.aprobada_por, pieza.aprobada_en = estado, self.dueno, AHORA - timedelta(days=1)
            pieza.huella_aprobada = planificador.huella(pieza)
            pieza.save()
        return pieza

    def test_video_de_120_s_apaga_facebook_con_el_motivo_e_instagram_sigue(self):
        form = self.formulario(archivo=video(), tipo='video', origen_reel=None, sondear=sondeo(duracion=120.0))
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors['video_subido'],
                         ['Facebook: el reel debe durar de 3 a 90 s; tu video dura 2 min 00 s. Quita la cuenta o sube '
                          'otro video.'])
        solo_ig = self.formulario(archivo=video(), tipo='video', origen_reel=None, sondear=sondeo(duracion=120.0),
                                  cuentas=[self.ig.pk])
        self.assertTrue(solo_ig.is_valid(), solo_ig.errors)

    def test_motivo_concreto_por_red(self):
        medidas = {'segundos': 20, 'ancho': 1080, 'alto': 1920, 'extension': 'mp4', 'bytes': 1000}
        self.assertEqual(planificador.motivo_video_en_red('instagram', medidas), '')
        self.assertEqual(planificador.motivo_video_en_red('facebook', medidas), '')
        self.assertEqual(planificador.motivo_video_en_red('tiktok', {**medidas, 'segundos': 500}), '')
        self.assertEqual(planificador.motivo_video_en_red('facebook', {**medidas, 'ancho': 1920, 'alto': 1080}),
                         'Facebook: el reel es vertical 9:16; tu video es 1920 × 1080.')
        self.assertEqual(planificador.motivo_video_en_red('instagram', {**medidas, 'ancho': 1920, 'alto': 1080}), '')
        self.assertEqual(planificador.motivo_video_en_red('instagram', {**medidas, 'segundos': 16 * 60}),
                         'Instagram: el reel debe durar de 3 s a 15 min; tu video dura 16 min 00 s.')
        self.assertEqual(planificador.motivo_video_en_red('instagram', {**medidas, 'extension': 'webm'}),
                         'Instagram: el reel se sube en MP4 o MOV; tu video es WEBM.')

    def test_revision_y_lo_que_pasara_dicen_reel_por_red(self):
        pieza = self.pieza_video()
        destinos = planificador.destinos_de(pieza)
        puntos = planificador.revision(pieza, destinos)
        self.assertEqual(planificador.bloqueantes(puntos), [])
        self.assertIn(('ok', 'Instagram: sale como reel'), puntos)
        self.assertIn(('ok', 'Facebook: sale como reel'), puntos)
        lineas = planificador.que_pasara(pieza, destinos)
        self.assertTrue(any(l.startswith('Instagram (Café Aurora IG): sale un reel de 20 s') for l in lineas), lineas)
        self.assertTrue(any(l.startswith('Facebook (Café Aurora): sale un reel de la página de 20 s') for l in lineas))
        largo = self.pieza_video(segundos=120)
        self.assertIn('Facebook: el reel debe durar de 3 a 90 s; tu video dura 2 min 00 s. Quita la cuenta o sube otro '
                      'video.', planificador.bloqueantes(planificador.revision(largo, planificador.destinos_de(largo))))

    def test_la_cuenta_de_instagram_y_facebook_admite_video_en_el_paso_donde(self):
        from whatsapp.view_planificador import _destino, _tipos_de_red
        self.assertIn('video', _tipos_de_red('facebook'))
        self.assertIn('video', _tipos_de_red('instagram'))
        pieza = self.pieza_video()
        self.assertEqual([_destino(d, pieza).forma for d in planificador.destinos_de(pieza)], ['reel', 'reel'])

    def test_generar_con_ia_ofrece_instagram_y_facebook_para_video_con_su_tope(self):
        from whatsapp import funciones_crear_ia
        grupos = {g['red']: g for g in funciones_crear_ia.cuentas_por_red(self.dueno)}
        self.assertIn('video', grupos['instagram']['tipos'].split())
        self.assertIn('video', grupos['facebook']['tipos'].split())
        self.assertEqual((grupos['instagram']['reel_seg'], grupos['facebook']['reel_seg']), ('3-900', '3-90'))

    def test_publicar_un_video_en_instagram_y_facebook_usa_el_camino_del_reel(self):
        pieza = self.pieza_video(estado='programada', cuando=AHORA - timedelta(minutes=5))
        ig, fb = Graph(), Graph()
        resumen = pp.publicar_pendientes(ahora=AHORA, servicios={'instagram': ig, 'facebook': fb},
                                         pausa=lambda _s: None)
        self.assertEqual(resumen['publicadas'], 2)
        esperada = f'https://fastchat.ejemplo{pieza.video_subido.url}'
        self.assertEqual(ig.de('crear_contenedor_reel')[0][2], esperada)
        self.assertEqual(fb.de('subir_reel')[0][3], esperada)
        self.assertEqual(len(fb.de('iniciar_reel')), 1)
        self.assertEqual(self.recargar(pieza).estado, 'publicada')


class RotacionTest(TestCase):
    def ffprobe(self, stream):
        salida = {'format': {'format_name': 'mov,mp4,m4a', 'duration': '12.0'},
                  'streams': [{'codec_type': 'video', 'codec_name': 'h264', **stream}]}
        return lambda orden, **_o: subprocess.CompletedProcess(orden, 0, json.dumps(salida).encode(), b'')

    def test_el_video_del_celular_grabado_de_pie_se_lee_vertical(self):
        acostado = {'width': 1920, 'height': 1080}
        lateral = reel.sondear_video('/x.mp4', ejecutar=self.ffprobe({**acostado, 'side_data_list': [{'rotation': -90}]}))
        etiqueta = reel.sondear_video('/x.mp4', ejecutar=self.ffprobe({**acostado, 'tags': {'rotate': '90'}}))
        plano = reel.sondear_video('/x.mp4', ejecutar=self.ffprobe(acostado))
        self.assertEqual((lateral['ancho'], lateral['alto']), (1080, 1920))
        self.assertEqual((etiqueta['ancho'], etiqueta['alto']), (1080, 1920))
        self.assertEqual((plano['ancho'], plano['alto']), (1920, 1080))


class PantallaTest(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(
            Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        cls.dueno.groups.add(grupo)

    def entrar(self):
        cliente = Client()
        cliente.force_login(self.dueno)
        return cliente

    def test_el_modal_muestra_las_dos_opciones_del_reel(self):
        html = self.entrar().get(URL, {'nueva': '1', 'tipo': 'reel'}).content.decode()
        self.assertIn('id="pl-origen-subido" value="subido" data-pl-origen-reel checked', html)
        self.assertIn('id="pl-origen-armado" value="armado" data-pl-origen-reel>', html)
        self.assertIn('Subir mi video vertical', html)
        self.assertIn('Armar con imágenes', html)
        self.assertIn('data-pl-reel-maximo-seg="90"', html)

    def test_guardar_desde_la_pantalla_y_ver_el_video_en_el_panel(self):
        cliente = self.entrar()
        datos = {'action': 'guardar', 'titulo': 'Reel propio', 'texto': 'Café', 'tipo': 'reel', 'origen_reel': 'subido',
                 'cuentas': [self.ig.pk, self.fb.pk], 'video_subido': video(),
                 'programada_para': (datetime.now() + timedelta(days=1)).strftime(planificador.FORMATO_FECHA)}
        with sondeo():
            respuesta = cliente.post(URL, datos)
        self.assertEqual(respuesta.status_code, 302, respuesta.content[:600])
        pieza = PublicacionProgramada.objects.get()
        html = cliente.get(URL, {'pieza': pieza.pk}).content.decode()
        self.assertIn('Tu propio video vertical: sale tal cual lo subiste', html)
        self.assertIn(f'src="{pieza.video_subido.url}"', html)
        self.assertNotIn('value="armar_reel"', html)
        self.assertNotIn('class="pl-fotograma"', html)
