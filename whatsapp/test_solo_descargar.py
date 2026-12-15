"""Pruebas de «Solo generar y descargar» de Generar con IA: los formatos nuevos (YouTube, Estados de WhatsApp,
Pinterest y X), el .zip de todas las redes sin marcar cuentas, el video en 9:16, 4:5, 1:1 y 16:9 con el sobrante
desenfocado (ffmpeg con un video de prueba) y las diapositivas del carrusel en 1:1 y 4:5. La IA nunca se llama.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_solo_descargar
"""
import io
import json
import os
import subprocess
import tempfile
import zipfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from PIL import Image

from whatsapp import arte_compositor, arte_video, crear_con_ia, crear_ia_descargas
from whatsapp.test_arte_compositor import MARCA, TEXTOS, ruidosa
from whatsapp.test_arte_video import medidas
from whatsapp.test_crear_ia_carrusel_reel import CREAR, BaseTiposIA, setUpModule, tearDownModule  # noqa: F401
from whatsapp.test_planificador_ia_imagen import MEDIOS, MINIMAX, jpeg


def video_rojo(carpeta, segundos=1):
    ruta = os.path.join(carpeta, 'rojo.mp4')
    subprocess.run([arte_video.FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i',
                    f'color=c=red:size=320x240:rate=10:duration={segundos}', '-pix_fmt', 'yuv420p', ruta], check=True)
    return ruta


def jpeg_de(imagen):
    salida = io.BytesIO()
    imagen.save(salida, 'JPEG')
    return salida.getvalue()


class FormatosNuevosTest(SimpleTestCase):
    MEDIDAS = {'youtube_miniatura': (1280, 720), 'youtube_shorts': (1080, 1920), 'whatsapp_estado': (1080, 1920),
               'pinterest': (1000, 1500), 'x_horizontal': (1600, 900)}

    def test_cada_formato_nuevo_sale_en_su_medida(self):
        base = jpeg_de(ruidosa())
        for formato, medida in self.MEDIDAS.items():
            jpeg_arte, _info = arte_compositor.componer_formato(base, TEXTOS, {}, MARCA, formato, 'youtube')
            self.assertEqual(Image.open(io.BytesIO(jpeg_arte)).size, medida, formato)

    def test_solo_son_de_descarga_y_no_agregan_publicacion(self):
        self.assertEqual(crear_con_ia.formatos_descarga_de('publicacion', 'youtube'), ('youtube_miniatura', 'youtube_shorts'))
        self.assertEqual(crear_con_ia.formatos_descarga_de('publicacion', 'whatsapp'), ('whatsapp_estado',))
        self.assertEqual(crear_con_ia.formatos_descarga_de('publicacion', 'pinterest'), ('pinterest',))
        self.assertEqual(crear_con_ia.formatos_descarga_de('publicacion', 'x'), ('x_horizontal',))
        self.assertEqual(crear_con_ia.formatos_descarga_de('publicacion', 'instagram'),
                         crear_con_ia.formatos_de('publicacion', 'instagram'))
        for red in ('youtube', 'whatsapp', 'pinterest', 'x'):
            self.assertEqual(crear_con_ia.formatos_de('publicacion', red), ())
            self.assertNotIn(red, crear_con_ia.FORMATOS_RED['publicacion'])
        self.assertEqual(crear_con_ia.opciones_formatos('publicacion', ['youtube', 'x']), [])

    def test_la_lista_de_la_pantalla_trae_todas_las_redes_de_cada_tipo(self):
        redes = [r['red'] for r in crear_ia_descargas.lista_para_pantalla('publicacion')]
        self.assertEqual(redes, ['instagram', 'facebook', 'linkedin', 'tiktok', 'youtube', 'whatsapp', 'pinterest', 'x'])
        video = crear_ia_descargas.lista_para_pantalla('video')
        self.assertEqual([f['medidas'] for f in video[0]['formatos']], ['1080×1920', '1080×1350', '1080×1080'])
        youtube = [r for r in video if r['red'] == 'youtube'][0]
        self.assertEqual([f['medidas'] for f in youtube['formatos']], ['1920×1080', '1080×1920'])


class ZipParaTodasLasRedesTest(BaseTiposIA):
    def token(self):
        with mock.patch(MINIMAX, return_value=[jpeg(color=(30, 40, 60))]):
            datos = self.post({'action': 'ia_variantes', 'escena': 'Office', 'estilo': 'fotografia', 'posicion': 'arriba',
                               'variantes': '1', 'tipo': 'publicacion'}).json()
        return datos['imagenes'][0]['token']

    def pedir(self, tipo, usuario=None, **extra):
        return self.post({'action': 'descargar_zip', 'modo': 'todas', 'imagen_ia': self.token(), 'tipo': tipo,
                          'datos_arte': json.dumps({'titulo_arte': 'Servicios de software', 'boton': 'Reserva'}),
                          'arte_diseno': json.dumps({'posicion': 'arriba'}), 'texto': 'Copy general',
                          'textos_red': json.dumps({'instagram': 'Copy de Instagram'}), **extra}, usuario)

    def test_la_publicacion_baja_todas_las_redes_y_formatos_sin_marcar_nada(self):
        respuesta = self.pedir('publicacion')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'application/zip')
        self.assertIn('para-todas-las-redes.zip', respuesta['Content-Disposition'])
        archivo = zipfile.ZipFile(io.BytesIO(respuesta.content))
        nombres = sorted(archivo.namelist())
        esperados = sorted(
            [f'{red}/{formato}_{arte_compositor.FORMATOS[formato]["ancho"]}x{arte_compositor.FORMATOS[formato]["alto"]}.jpg'
             for red in crear_con_ia.redes_de_descarga('publicacion')
             for formato in crear_con_ia.formatos_descarga_de('publicacion', red)]
            + [f'{red}/copy.txt' for red in crear_con_ia.redes_de_descarga('publicacion')])
        self.assertEqual(nombres, esperados)
        self.assertEqual(len([n for n in nombres if n.endswith('.jpg')]), 16)
        self.assertEqual(archivo.read('instagram/copy.txt').decode(), 'Copy de Instagram')
        self.assertEqual(archivo.read('youtube/copy.txt').decode(), 'Copy general')
        self.assertEqual(Image.open(io.BytesIO(archivo.read('pinterest/pinterest_1000x1500.jpg'))).size, (1000, 1500))
        self.assertEqual(Image.open(io.BytesIO(archivo.read('youtube/youtube_miniatura_1280x720.jpg'))).size, (1280, 720))

    def test_la_historia_baja_instagram_facebook_whatsapp_y_shorts(self):
        archivo = zipfile.ZipFile(io.BytesIO(self.pedir('historia').content))
        self.assertEqual(sorted(n for n in archivo.namelist() if n.endswith('.jpg')),
                         ['facebook/historia_1080x1920.jpg', 'instagram/historia_1080x1920.jpg',
                          'whatsapp/whatsapp_estado_1080x1920.jpg', 'youtube/youtube_shorts_1080x1920.jpg'])

    def test_el_descargar_todo_de_las_redes_marcadas_sigue_igual(self):
        respuesta = self.post({'action': 'descargar_zip', 'imagen_ia': self.token(), 'tipo': 'publicacion',
                               'pares': json.dumps([['instagram', 'cuadrado']]), 'datos_arte': '{}',
                               'arte_diseno': '{}', 'texto': 'Hola'})
        self.assertEqual(sorted(zipfile.ZipFile(io.BytesIO(respuesta.content)).namelist()),
                         ['copy_instagram.txt', 'instagram_cuadrado_1080x1080.jpg'])

    def test_una_red_solo_de_descarga_tambien_se_baja_suelta_y_otro_usuario_no_puede(self):
        token = self.token()
        suelta = self.post({'action': 'arte_adaptar', 'imagen_ia': token, 'tipo': 'publicacion', 'red': 'pinterest',
                            'formato': 'pinterest', 'completo': '1', 'datos_arte': '{}', 'arte_diseno': '{}'})
        self.assertEqual(Image.open(io.BytesIO(suelta.content)).size, (1000, 1500))
        malo = self.post({'action': 'arte_adaptar', 'imagen_ia': token, 'tipo': 'publicacion', 'red': 'pinterest',
                          'formato': 'feed', 'datos_arte': '{}', 'arte_diseno': '{}'}).json()
        self.assertTrue(malo['error'])
        ajeno = self.post({'action': 'descargar_zip', 'modo': 'todas', 'imagen_ia': token, 'tipo': 'publicacion',
                           'datos_arte': '{}', 'arte_diseno': '{}'}, self.supervisor)
        self.assertEqual(ajeno.status_code, 404)


class ConVideo:
    def subir_video(self):
        carpeta = tempfile.mkdtemp()
        with open(video_rojo(carpeta), 'rb') as archivo:
            crudo = archivo.read()
        datos = self.post({'action': 'video_subir', 'tipo': 'video',
                           'video': SimpleUploadedFile('clip.mp4', crudo, content_type='video/mp4')}).json()
        self.assertFalse(datos['error'], datos)
        return datos['token']


@override_settings(MEDIA_ROOT=MEDIOS)
class VideoEnTodosLosFormatosTest(ConVideo, BaseTiposIA):
    def pedir(self, token, **extra):
        return self.post({'imagen_ia': token, 'tipo': 'video', 'datos_arte': json.dumps({'titulo_arte': 'Mira esto'}),
                          'arte_diseno': json.dumps({'posicion': 'abajo', 'fondo': 'franja'}), 'texto': 'Copy general',
                          **extra})

    def test_cada_formato_sale_en_su_medida(self):
        token = self.subir_video()
        for clave, medida in (('9x16', (1080, 1920)), ('4x5', (1080, 1350)), ('1x1', (1080, 1080)), ('16x9', (1920, 1080))):
            respuesta = self.pedir(token, action='video_formato', formato_video=clave)
            self.assertEqual(respuesta.status_code, 200, clave)
            self.assertEqual(respuesta['Content-Type'], 'video/mp4')
            self.assertIn(f'video-{clave}.mp4', respuesta['Content-Disposition'])
            self.assertEqual(medidas(respuesta.content), medida, clave)
        self.assertEqual(self.pedir(token, action='video_formato', formato_video='raro').status_code, 404)

    def test_el_video_no_se_recorta_y_el_sobrante_se_rellena_con_el_mismo_video(self):
        token = self.subir_video()
        mp4 = self.pedir(token, action='video_formato', formato_video='9x16').content
        with tempfile.NamedTemporaryFile(suffix='.mp4') as archivo:
            archivo.write(mp4)
            archivo.flush()
            cuadro = Image.open(io.BytesIO(arte_video.cuadro(archivo.name, 0))).convert('RGB')
        for punto in ((540, 150), (540, 400), (540, 960)):
            rojo, verde, azul = cuadro.getpixel(punto)
            self.assertGreater(rojo, 150, punto)
            self.assertLess(verde, 90, punto)
            self.assertLess(azul, 90, punto)

    def test_el_zip_trae_los_cuatro_videos_el_leeme_y_el_copy_de_cada_red(self):
        token = self.subir_video()
        respuesta = self.pedir(token, action='descargar_zip', modo='todas', textos_red=json.dumps({'tiktok': 'Para TikTok'}))
        self.assertEqual(respuesta.status_code, 200)
        archivo = zipfile.ZipFile(io.BytesIO(respuesta.content))
        self.assertEqual(sorted(n for n in archivo.namelist() if n.startswith('video/')),
                         ['video/video_16x9_1920x1080.mp4', 'video/video_1x1_1080x1080.mp4',
                          'video/video_4x5_1080x1350.mp4', 'video/video_9x16_1080x1920.mp4'])
        self.assertEqual(medidas(archivo.read('video/video_1x1_1080x1080.mp4')), (1080, 1080))
        self.assertIn('YouTube: Horizontal 16:9', archivo.read('LEEME.txt').decode())
        self.assertEqual(archivo.read('tiktok/copy.txt').decode(), 'Para TikTok')
        self.assertEqual(archivo.read('youtube/copy.txt').decode(), 'Copy general')

    def test_sin_video_avisa(self):
        token = self.subir()
        respuesta = self.pedir(token, action='video_formato', formato_video='9x16')
        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(respuesta.json()['message'], crear_ia_descargas.TEXTO_SIN_VIDEO)


@override_settings(MEDIA_ROOT=MEDIOS)
class CarruselParaDescargarTest(BaseTiposIA):
    def test_todas_las_diapositivas_en_1_1_y_4_5_numeradas(self):
        tokens = [self.subir((200, 40, 40)), self.subir((40, 200, 40)), self.subir((40, 40, 200))]
        diapositivas = json.dumps([{'token': t, 'titulo': f'Consejo {n}', 'texto': 'Texto corto', 'boton': '', 'precio': ''}
                                   for n, t in enumerate(tokens, 1)])
        respuesta = self.post({'action': 'carrusel_zip', 'diapositivas': diapositivas, 'texto': 'Tres consejos #Cafe',
                               'arte_diseno': json.dumps({'posicion': 'abajo'})})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'application/zip')
        archivo = zipfile.ZipFile(io.BytesIO(respuesta.content))
        self.assertEqual(sorted(archivo.namelist()),
                         ['1x1/diapositiva_01.jpg', '1x1/diapositiva_02.jpg', '1x1/diapositiva_03.jpg',
                          '4x5/diapositiva_01.jpg', '4x5/diapositiva_02.jpg', '4x5/diapositiva_03.jpg', 'copy.txt'])
        self.assertEqual(Image.open(io.BytesIO(archivo.read('1x1/diapositiva_02.jpg'))).size, (1080, 1080))
        self.assertEqual(Image.open(io.BytesIO(archivo.read('4x5/diapositiva_03.jpg'))).size, (1080, 1350))
        self.assertEqual(archivo.read('copy.txt').decode(), 'Tres consejos #Cafe')

    def test_avisa_si_falta_una_imagen_y_el_asesor_no_descarga(self):
        token = self.subir()
        sin_imagen = self.post({'action': 'carrusel_zip', 'diapositivas': json.dumps(
            [{'token': token, 'titulo': 'Uno'}, {'token': '', 'titulo': 'Dos'}])})
        self.assertEqual(sin_imagen.status_code, 404)
        self.assertIn('2', sin_imagen.json()['message'])
        ajeno = self.post({'action': 'carrusel_zip', 'diapositivas': json.dumps(
            [{'token': token, 'titulo': 'Uno'}, {'token': token, 'titulo': 'Dos'}])}, self.supervisor)
        self.assertEqual(ajeno.status_code, 404)


@override_settings(MEDIA_ROOT=MEDIOS)
class ReelParaDescargarTest(ConVideo, BaseTiposIA):
    def pedir_reel(self, token, **extra):
        return self.post({'imagen_ia': token, 'tipo': 'reel', 'modo_reel': 'video',
                          'datos_arte': json.dumps({'titulo_arte': 'Así nace tu café'}),
                          'arte_diseno': json.dumps({'posicion': 'arriba', 'fondo': 'franja'}), 'texto': 'Copy del reel',
                          **extra})

    def pieza_reel(self, con_video):
        from datetime import timedelta

        from django.core.files.base import ContentFile
        from django.utils import timezone

        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        pieza = PublicacionProgramada.objects.create(titulo='Mi reel', texto='Texto del reel', tipo='reel', estado='borrador',
                                                     generado_con_ia=True, usuario_creacion=self.dueno,
                                                     programada_para=timezone.now() + timedelta(days=2))
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.sesion, red='instagram')
        if con_video:
            with open(video_rojo(tempfile.mkdtemp()), 'rb') as archivo:
                pieza.video_subido.save('reel.mp4', ContentFile(archivo.read()))
        return pieza

    def test_el_video_del_reel_baja_por_formato_y_en_zip(self):
        token = self.subir_video()
        respuesta = self.pedir_reel(token, action='video_formato', formato_video='4x5')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(medidas(respuesta.content), (1080, 1350))
        archivo = zipfile.ZipFile(io.BytesIO(self.pedir_reel(token, action='descargar_zip', modo='todas').content))
        self.assertEqual(len([n for n in archivo.namelist() if n.endswith('.mp4')]), 4)
        self.assertEqual(archivo.read('instagram/copy.txt').decode(), 'Copy del reel')

    def test_un_reel_sin_video_o_con_fotos_avisa_primero_arma_el_reel(self):
        token = self.subir_video()
        fotos = self.pedir_reel(token, action='video_formato', formato_video='9x16', modo_reel='fotos')
        self.assertEqual(fotos.status_code, 404)
        self.assertEqual(fotos.json()['message'], crear_ia_descargas.TEXTO_ARMA_REEL)
        sin_video = self.pedir_reel(self.subir(), action='descargar_zip', modo='todas')
        self.assertEqual(sin_video.json()['message'], crear_ia_descargas.TEXTO_ARMA_REEL)

    def test_el_reel_ya_armado_de_mis_posts_baja_en_los_cuatro_formatos(self):
        pieza = self.pieza_reel(True)
        suelto = self.post({'action': 'reel_armado', 'pieza': pieza.pk, 'formato_video': '1x1'})
        self.assertEqual(medidas(suelto.content), (1080, 1080))
        respuesta = self.post({'action': 'reel_armado', 'pieza': pieza.pk})
        self.assertEqual(respuesta['Content-Type'], 'application/zip')
        archivo = zipfile.ZipFile(io.BytesIO(respuesta.content))
        self.assertEqual(sorted(n for n in archivo.namelist() if n.endswith('.mp4')),
                         ['video/video_16x9_1920x1080.mp4', 'video/video_1x1_1080x1080.mp4',
                          'video/video_4x5_1080x1350.mp4', 'video/video_9x16_1080x1920.mp4'])
        self.assertIn('LEEME.txt', archivo.namelist())
        self.assertEqual(archivo.read('youtube/copy.txt').decode(), 'Texto del reel')
        html = self.entrar(self.dueno).get(CREAR, {'vista': 'posts'}).content.decode()
        self.assertRegex(html, rf'data-ci-reel-zip="{pieza.pk}" data-ci-reel-armado="1"')

    def test_el_reel_sin_mp4_todavia_o_ajeno_avisa_y_no_arma_nada(self):
        sin_mp4 = self.pieza_reel(False)
        respuesta = self.post({'action': 'reel_armado', 'pieza': sin_mp4.pk})
        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(respuesta.json()['message'], crear_ia_descargas.TEXTO_ARMA_REEL)
        html = self.entrar(self.dueno).get(CREAR, {'vista': 'posts'}).content.decode()
        self.assertRegex(html, rf'data-ci-reel-zip="{sin_mp4.pk}" data-ci-reel-armado=""')
        inexistente = self.post({'action': 'reel_armado', 'pieza': 999999})
        self.assertEqual(inexistente.status_code, 404)
        self.assertEqual(inexistente.json()['message'], crear_ia_descargas.TEXTO_ARMA_REEL)
