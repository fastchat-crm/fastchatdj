"""Pruebas del video en Crear con IA (lote 4): primer cuadro, capa transparente del arte, video final recortado al lienzo
con la capa encima, y la acción «Subir mi video». Usa ffmpeg con un video de prueba (testsrc); la IA nunca se llama.
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_arte_video
"""
import io
import json
import os
import subprocess
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image

from whatsapp import arte_video, crear_con_ia
from whatsapp.test_arte_compositor import CREAR, MARCA, TEXTOS, URL, AjustaTuArteTest, setUpModule, tearDownModule  # noqa: F401


def video_de_prueba(carpeta, segundos=2):
    ruta = os.path.join(carpeta, 'prueba.mp4')
    subprocess.run([arte_video.FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i',
                    f'testsrc=duration={segundos}:size=320x240:rate=10', '-pix_fmt', 'yuv420p', ruta], check=True)
    return ruta


def medidas(crudo_mp4):
    with tempfile.NamedTemporaryFile(suffix='.mp4') as archivo:
        archivo.write(crudo_mp4)
        archivo.flush()
        salida = subprocess.run(['/usr/bin/ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                                 'stream=width,height', '-of', 'csv=p=0', archivo.name], capture_output=True, text=True)
    return tuple(int(v) for v in salida.stdout.strip().split(','))


class VideoTest(SimpleTestCase):
    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.ruta = video_de_prueba(self.carpeta)

    def test_el_cuadro_es_un_jpeg(self):
        self.assertEqual(Image.open(io.BytesIO(arte_video.cuadro(self.ruta))).format, 'JPEG')
        with self.assertRaises(arte_video.ErrorVideo):
            arte_video.cuadro(os.path.join(self.carpeta, 'no-existe.mp4'))

    def test_la_capa_es_transparente_salvo_el_arte(self):
        diseno = {'esquema': 'franja_oferta', 'posicion': 'abajo', 'fondo': 'auto'}
        self.assertEqual(arte_video.diseno_para_video(diseno)['fondo'], 'franja')
        capa = Image.open(io.BytesIO(arte_video.capa(arte_video.cuadro(self.ruta), TEXTOS, diseno, MARCA, 270, 480,
                                                     'tiktok')))
        self.assertEqual((capa.mode, capa.size), ('RGBA', (270, 480)))
        alfa = capa.getchannel('A')
        self.assertEqual(alfa.getpixel((135, 60)), 0)
        self.assertGreater(alfa.getpixel((10, 470)), 240)

    def test_el_video_final_sale_en_el_lienzo_con_la_capa(self):
        capa = arte_video.capa(arte_video.cuadro(self.ruta), TEXTOS, {'posicion': 'arriba'}, MARCA, 270, 480, 'tiktok')
        mp4 = arte_video.renderizar(self.ruta, capa, 270, 480)
        self.assertEqual(medidas(mp4), (270, 480))
        solo_gancho = arte_video.renderizar(self.ruta, capa, 270, 480, hasta=1)
        self.assertEqual(medidas(solo_gancho), (270, 480))


class SubirVideoTest(AjustaTuArteTest):
    def test_subir_mi_video_da_un_cuadro_para_el_arte_y_el_video_final(self):
        carpeta = tempfile.mkdtemp()
        with open(video_de_prueba(carpeta), 'rb') as archivo:
            crudo = archivo.read()
        respuesta = self.entrar(self.dueno).post(CREAR, {
            'action': 'video_subir', 'tipo': 'video',
            'video': SimpleUploadedFile('clip.mp4', crudo, content_type='video/mp4')}).json()
        self.assertFalse(respuesta['error'])
        self.assertTrue(crear_con_ia.imagen_pendiente(self.dueno, respuesta['token']))
        ruta = crear_con_ia.video_de_variante(self.dueno, respuesta['token'])
        self.assertTrue(ruta.startswith(crear_con_ia.DIR_VIDEOS_BASE + '/'))
        mp4 = crear_con_ia.video_final(self.dueno, ruta, crear_con_ia.imagen_pendiente(self.dueno, respuesta['token']),
                                       crear_con_ia.textos_arte({'titulo_arte': 'Mira esto'}),
                                       crear_con_ia.diseno_arte(json.dumps({'posicion': 'arriba'})))
        self.assertEqual(medidas(mp4), (1080, 1920))
        malo = self.entrar(self.dueno).post(CREAR, {
            'action': 'video_subir', 'video': SimpleUploadedFile('clip.avi', b'x', content_type='video/avi')}).json()
        self.assertEqual(malo, {'error': True, 'message': crear_con_ia.TEXTO_VIDEO_INVALIDO})


class EditorDeVideoTest(AjustaTuArteTest):
    def subir(self):
        carpeta = tempfile.mkdtemp()
        with open(video_de_prueba(carpeta), 'rb') as archivo:
            crudo = archivo.read()
        return self.entrar(self.dueno).post(CREAR, {
            'action': 'video_subir', 'tipo': 'video',
            'video': SimpleUploadedFile('clip.mp4', crudo, content_type='video/mp4')}).json()

    def test_subir_da_el_video_para_el_editor_y_la_capa_es_transparente(self):
        respuesta = self.subir()
        self.assertTrue(respuesta['video'].endswith('.mp4'))
        self.assertIn(crear_con_ia.DIR_VIDEOS_BASE, respuesta['video'])
        capa = self.entrar(self.dueno).post(CREAR, {
            'action': 'video_capa', 'imagen_ia': respuesta['token'], 'tipo': 'video',
            'datos_arte': json.dumps({'titulo_arte': 'Mira esto', 'boton': 'Reserva'}),
            'arte_diseno': json.dumps({'posicion': 'arriba'})})
        self.assertEqual((capa.status_code, capa['Content-Type']), (200, 'image/png'))
        imagen = Image.open(io.BytesIO(capa.content))
        self.assertEqual((imagen.mode, imagen.size), ('RGBA', (540, 960)))
        self.assertEqual(imagen.getpixel((270, 900))[3], 0)
        self.assertEqual(self.entrar(self.supervisor).post(CREAR, {'action': 'video_capa', 'imagen_ia': respuesta['token'],
                                                                   'tipo': 'video'}).status_code, 404)

    def test_enviar_un_video_arma_el_video_y_valida_las_cuentas(self):
        respuesta = self.subir()
        enviado = self.entrar(self.dueno).post(CREAR, {
            'action': 'enviar', 'tipo': 'video', 'imagen_ia': respuesta['token'], 'cuentas': [self.sesion.pk],
            'hasta': '3', 'datos_arte': json.dumps({'titulo_arte': 'Mira esto'}),
            'arte_diseno': json.dumps({'posicion': 'arriba'}), 'programada_para': '2099-01-01T10:00'}).json()
        self.assertTrue(enviado[0]['error'])
        self.assertIn('dura 2 s', enviado[0]['message'])
        self.assertFalse(crear_con_ia.ruta_video_de_variante(self.supervisor, respuesta['token']))
