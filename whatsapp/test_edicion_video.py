"""Pruebas de «Editar video» de Generar con IA: validación de la edición, tiempos con transiciones, la orden de ffmpeg, el
armado real con clips diminutos generados con ffmpeg (lavfi), las subidas, abrir un video ya hecho sin tocar el original, la
cola con candado y recuperación, los subtítulos con un modelo de voz simulado y la limpieza. Nada llama a un proveedor.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_edicion_video
"""
import fcntl
import json
import os
import shutil
import subprocess
import tempfile
import time
import types
from datetime import timedelta
from unittest import mock

from django.core.files.base import ContentFile
from PIL import Image
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from whatsapp import (arte_video, edicion_subtitulos, edicion_video as ev, edicion_video_cola as cola, estado_compartido,
                      funciones_borradores_ia, funciones_edicion_video, reel)
from whatsapp.crear_con_ia import ErrorIA
from whatsapp.models import BorradorCrearIA, DestinoPublicacion, PublicacionProgramada
from whatsapp.test_crear_ia_carrusel_reel import BaseTiposIA, CREAR, setUpModule, tearDownModule  # noqa: F401
from whatsapp.test_planificador_ia_imagen import MEDIOS, jpeg

COLORES = {'principal': '#1d4ed8', 'secundario': '#0ea5e9', 'acento': '#f59e0b', 'oscuro': '#14161A', 'blanco': '#FFFFFF'}


def clip(ruta, segundos=2, audio=True, tamano='320x240', color='red'):
    entradas = ['-f', 'lavfi', '-i', f'color=c={color}:size={tamano}:rate=15:duration={segundos}']
    if audio:
        entradas += ['-f', 'lavfi', '-i', f'sine=frequency=440:duration={segundos}']
    subprocess.run([arte_video.FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', *entradas, '-pix_fmt', 'yuv420p',
                    *(['-c:a', 'aac'] if audio else []), ruta], check=True)
    return ruta


def audio(ruta, segundos=3, frecuencia=330):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    subprocess.run([arte_video.FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i',
                    f'sine=frequency={frecuencia}:duration={segundos}', '-c:a', 'aac' if ruta.endswith('.m4a') else 'libmp3lame', ruta],
                   check=True)
    return ruta


def medidas(ruta):
    salida = subprocess.run(['/usr/bin/ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                             'stream=width,height:format=duration', '-of', 'json', ruta], capture_output=True, text=True)
    datos = json.loads(salida.stdout)
    return datos['streams'][0]['width'], datos['streams'][0]['height'], float(datos['format']['duration'])


def sembrar(usuario, nombre, **opciones):
    """Deja un clip generado en la carpeta de la persona con un nombre propio válido y devuelve su nombre."""
    carpeta = os.path.join(default_storage.location, ev.carpeta_de(usuario))
    os.makedirs(carpeta, exist_ok=True)
    clave = nombre.ljust(32, '0')[:32]
    ruta = os.path.join(carpeta, f'{clave}.mp4')
    clip(ruta, **opciones)
    return f'{clave}.mp4'


@override_settings(MEDIA_ROOT=MEDIOS)
class ValidacionTest(SimpleTestCase):
    def setUp(self):
        self.usuario = types.SimpleNamespace(pk=7)
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)
        self.a = sembrar(self.usuario, 'a', segundos=3)
        self.b = sembrar(self.usuario, 'b', segundos=3, audio=False)
        carpeta = os.path.join(MEDIOS, ev.carpeta_de(self.usuario))
        with open(os.path.join(carpeta, 'c' * 32 + '.jpg'), 'wb') as archivo:
            archivo.write(jpeg(300, 300))
        self.imagen = 'c' * 32 + '.jpg'

    def edicion(self, **cambios):
        base = {'escenas': [{'fuente': self.a, 'entrada': 0.5, 'salida': 2.5, 'transicion': 'fundido'},
                            {'fuente': self.imagen, 'duracion': 3, 'transicion': 'deslizar'},
                            {'fuente': self.b, 'entrada': 0, 'salida': 2, 'transicion': 'zoom'}]}
        base.update(cambios)
        return base

    def test_los_tiempos_descuentan_el_solape_de_cada_transicion(self):
        limpia = ev.limpiar(self.edicion(), self.usuario)
        self.assertEqual(limpia['escenas'][0]['transicion'], 'ninguna')
        self.assertEqual(ev.tiempos(limpia['escenas']), [(0.0, 2.0), (1.5, 4.5), (4.0, 6.0)])
        self.assertEqual(limpia['total'], 6.0)
        sin = ev.limpiar({'escenas': [dict(e, transicion='ninguna') for e in self.edicion()['escenas']]}, self.usuario)
        self.assertEqual(sin['total'], 7.0)
        corta = [{'tipo': 'imagen', 'duracion': 0.6, 'transicion': 'ninguna'}, {'tipo': 'imagen', 'duracion': 2, 'transicion': 'fundido'}]
        self.assertEqual(ev.superposicion(corta[0], corta[1]), 0.3)

    def test_recortes_duraciones_y_textos_se_llevan_a_valores_seguros(self):
        limpia = ev.limpiar({'escenas': [
            {'fuente': self.a, 'entrada': '9', 'salida': 'x'}, {'fuente': self.imagen, 'duracion': 99}],
            'textos': [{'texto': ' Hola\n mundo ', 'inicio': -4, 'fin': 999, 'posicion': 'raro', 'animacion': 'x', 'color': 'verde'},
                       {'texto': '   '}, {'texto': 'fuera', 'inicio': 500, 'fin': 600}, 'basura'],
            'subtitulos': [{'texto': 'uno', 'inicio': 0, 'fin': 1}, {'texto': 'dos', 'inicio': float('nan'), 'fin': 1}],
            'musica': {'token': 'no es un token', 'volumen': 7}, 'mantener_audio': False}, self.usuario)
        primera, segunda = limpia['escenas']
        self.assertEqual((primera['entrada'], primera['salida']), (2.5, 3.0))
        self.assertEqual(segunda['duracion'], ev.MAXIMA_IMAGEN)
        texto = limpia['textos'][0]
        self.assertEqual((texto['texto'], texto['inicio'], texto['posicion'], texto['animacion'], texto['color']),
                         ('Hola mundo', 0, 'abajo', 'aparecer', 'principal'))
        self.assertLessEqual(texto['fin'], limpia['total'])
        self.assertEqual(len(limpia['textos']), 1)
        self.assertEqual(len(limpia['subtitulos']), 2)
        self.assertEqual(limpia['musica'], {})
        self.assertFalse(limpia['mantener_audio'])

    def test_rechaza_lo_que_no_se_puede_armar(self):
        for crudo, mensaje in (('no es json', ev.TEXTO_EDICION_INVALIDA), ({'escenas': []}, ev.TEXTO_SIN_ESCENAS),
                               ({'escenas': ['x']}, ev.TEXTO_EDICION_INVALIDA),
                               ({'escenas': [{'fuente': '../../etc/passwd'}]}, ev.TEXTO_FUENTE_FALTA),
                               ({'escenas': [{'fuente': 'f' * 32 + '.mp4'}]}, ev.TEXTO_FUENTE_FALTA),
                               ({'escenas': [{'fuente': self.a}] * (ev.MAX_ESCENAS + 1)}, ev.TEXTO_MUCHAS_ESCENAS)):
            with self.assertRaises(ErrorIA, msg=str(crudo)) as contexto:
                ev.limpiar(crudo, self.usuario)
            self.assertEqual(str(contexto.exception), mensaje)
        with self.assertRaises(ErrorIA) as largo:
            ev.limpiar({'escenas': [{'fuente': self.imagen, 'duracion': 15}] * 7}, self.usuario)
        self.assertEqual(str(largo.exception), ev.TEXTO_MUY_LARGO)
        with self.assertRaises(ErrorIA):
            ev.limpiar({'escenas': [{'fuente': self.a}], 'textos': [{'texto': 'x'}] * (ev.MAX_TEXTOS + 1)}, self.usuario)

    def test_una_fuente_de_otra_persona_no_se_acepta(self):
        otro = types.SimpleNamespace(pk=8)
        with self.assertRaises(ErrorIA):
            ev.limpiar({'escenas': [{'fuente': self.a}]}, otro)

    def test_un_archivo_con_streams_raros_no_pasa_el_sondeo(self):
        raro = os.path.join(MEDIOS, 'raro.mp4')
        clip(raro)
        con_datos = os.path.join(MEDIOS, 'dos_videos.mp4')
        subprocess.run([arte_video.FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-i', raro, '-f', 'lavfi', '-i',
                        'color=c=blue:size=64x64:rate=15:duration=1', '-map', '0', '-map', '1:v', '-c:v', 'libx264',
                        '-c:a', 'aac', '-pix_fmt', 'yuv420p', con_datos], check=True)
        self.assertIsNotNone(ev.sondear_clip(raro))
        self.assertIsNone(ev.sondear_clip(con_datos))
        texto = os.path.join(MEDIOS, 'falso.mp4')
        with open(texto, 'wb') as archivo:
            archivo.write(b'esto no es un video')
        self.assertIsNone(ev.sondear_clip(texto))

    def test_velocidad_y_volumen_por_clip_cambian_la_duracion_y_el_audio(self):
        limpia = ev.limpiar({'escenas': [{'fuente': self.a, 'entrada': 0, 'salida': 2, 'velocidad': 2, 'volumen': 0.5},
                                         {'fuente': self.a, 'entrada': 0, 'salida': 2, 'velocidad': 1.7, 'volumen': 9}]},
                            self.usuario)
        rapida, rara = limpia['escenas']
        self.assertEqual((rapida['velocidad'], rapida['volumen']), (2.0, 0.5))
        self.assertEqual((rara['velocidad'], rara['volumen']), (1.0, 2.0))
        self.assertEqual(ev.duracion_escena(rapida), 1.0)
        self.assertEqual(limpia['total'], 3.0)
        rutas = [os.path.join(MEDIOS, ev.carpeta_de(self.usuario), self.a)] * 2
        orden, total = ev.comando(limpia, rutas, tempfile.mkdtemp(), '/tmp/s.mp4', COLORES)
        grafo = orden[orden.index('-filter_complex') + 1]
        self.assertIn('setpts=(PTS-STARTPTS)/2.000', grafo)
        self.assertIn('atempo=2.000', grafo)
        self.assertIn('volume=0.50', grafo)
        self.assertIn('volume=2.00', grafo)
        self.assertEqual(orden[orden.index('-t') + 1], '2.000')
        self.assertEqual(total, 3.0)
        lenta = ev.limpiar({'escenas': [{'fuente': self.a, 'entrada': 0, 'salida': 1, 'velocidad': 0.5}]}, self.usuario)
        self.assertEqual(lenta['total'], 2.0)

    def test_el_texto_se_coloca_libre_dentro_de_la_zona_segura_y_el_viejo_sigue_valiendo(self):
        limpia = ev.limpiar(self.edicion(textos=[
            {'texto': 'Libre', 'inicio': 0, 'fin': 3, 'x': 50, 'y': 40, 'tam': 5},
            {'texto': 'Fuera', 'inicio': 0, 'fin': 3, 'x': 500, 'y': -20, 'tam': 99},
            {'texto': 'Viejo', 'inicio': 0, 'fin': 3, 'posicion': 'arriba'},
            {'texto': 'Sin y', 'inicio': 0, 'fin': 3, 'x': 50}]), self.usuario)
        libre, fuera, viejo, sin_y = limpia['textos']
        self.assertEqual((libre['x'], libre['y'], libre['tam']), (50, 40, 5))
        self.assertEqual((fuera['x'], fuera['y'], fuera['tam']), (100 - ev.MARGEN_X, ev.ZONA_SUP_PCT, 8))
        self.assertNotIn('x', viejo)
        self.assertEqual(viejo['posicion'], 'arriba')
        self.assertNotIn('x', sin_y)
        rutas = [os.path.join(MEDIOS, ev.carpeta_de(self.usuario), e['fuente']) for e in limpia['escenas']]
        carpeta = tempfile.mkdtemp()
        orden, _total = ev.comando(limpia, rutas, carpeta, '/tmp/s.mp4', COLORES)
        grafo = orden[orden.index('-filter_complex') + 1]
        self.assertIn('min(max(0.5000*w-text_w/2', grafo)
        self.assertIn('min(max(0.4000*h-text_h/2', grafo)
        self.assertIn(f'fontsize={int(5 / 100 * ev.ALTO)}', grafo)
        self.assertIn(f"y='min(max(0.1354*h-text_h/2,{reel.ZONA_SUPERIOR})", grafo)
        shutil.rmtree(carpeta, ignore_errors=True)

    def test_las_pistas_de_audio_se_validan_y_se_mezclan_con_retardo_volumen_y_fundidos(self):
        carpeta = os.path.join(MEDIOS, ev.carpeta_de(self.usuario))
        pista = 'e' * 32 + '.m4a'
        audio(os.path.join(carpeta, pista), 4)
        limpia = ev.limpiar(self.edicion(audios=[
            {'fuente': pista, 'tipo': 'voz', 'nombre': 'Locución', 'inicio': 1.5, 'entrada': 0.5, 'salida': 99, 'volumen': 0.8,
             'fade_in': 0.4, 'fade_out': 9, 'repetir': False}]), self.usuario)
        un = limpia['audios'][0]
        self.assertEqual((un['tipo'], un['inicio'], un['entrada'], un['salida'], un['volumen']), ('voz', 1.5, 0.5, un['duracion'], 0.8))
        self.assertLessEqual(un['fade_out'], un['salida'] - un['entrada'])
        self.assertFalse(un['repetir'])
        rutas = [os.path.join(carpeta, e['fuente']) for e in limpia['escenas']]
        orden, _total = ev.comando(limpia, rutas, tempfile.mkdtemp(), '/tmp/s.mp4', COLORES,
                                   rutas_audio=[os.path.join(carpeta, pista)])
        grafo = orden[orden.index('-filter_complex') + 1]
        self.assertIn('adelay=1500|1500', grafo)
        self.assertIn('afade=t=in:d=0.40', grafo)
        self.assertIn('afade=t=out', grafo)
        self.assertIn('volume=0.80', grafo)
        self.assertIn('amix=inputs=2', grafo)
        self.assertEqual(orden.count('-i'), 4)

    def test_audios_que_no_valen_se_rechazan(self):
        carpeta = os.path.join(MEDIOS, ev.carpeta_de(self.usuario))
        pista = 'f' * 32 + '.mp3'
        audio(os.path.join(carpeta, pista), 2)
        for audios in ([{'fuente': 'g' * 32 + '.mp3'}], [{'fuente': self.a}], [{'fuente': '../x.mp3'}]):
            with self.assertRaises(ErrorIA, msg=str(audios)):
                ev.limpiar(self.edicion(audios=audios), self.usuario)
        with self.assertRaises(ErrorIA) as muchas:
            ev.limpiar(self.edicion(audios=[{'fuente': pista}] * (ev.MAX_PISTAS_AUDIO + 1)), self.usuario)
        self.assertEqual(str(muchas.exception), ev.TEXTO_MUCHAS_PISTAS)
        with self.assertRaises(ErrorIA):
            ev.limpiar({'escenas': [{'fuente': pista}]}, self.usuario)
        falso = os.path.join(carpeta, 'h' * 32 + '.mp3')
        with open(falso, 'wb') as archivo:
            archivo.write(b'no es audio')
        with self.assertRaises(ErrorIA):
            ev.limpiar(self.edicion(audios=[{'fuente': 'h' * 32 + '.mp3'}]), self.usuario)
        self.assertIsNone(ev.sondear_audio(falso))
        self.assertIsNone(ev.sondear_audio(os.path.join(carpeta, self.a)))
        self.assertEqual(ev.sondear_audio(os.path.join(carpeta, pista))['codec'], 'mp3')

    def test_la_orden_de_ffmpeg_trae_transiciones_textos_musica_y_topes(self):
        limpia = ev.limpiar(self.edicion(textos=[{'texto': 'Oferta de hoy', 'inicio': 0.5, 'fin': 3, 'posicion': 'arriba',
                                                  'animacion': 'subir', 'color': 'acento'},
                                                 {'texto': 'Centro', 'inicio': 1, 'fin': 2, 'posicion': 'centro'},
                                                 {'texto': 'Abajo', 'inicio': 1, 'fin': 2, 'posicion': 'abajo'}],
                                        subtitulos=[{'texto': 'Hola', 'inicio': 0, 'fin': 1}],
                                        musica={'token': 'T' * 20, 'volumen': 0.4}), self.usuario)
        rutas = [os.path.join(MEDIOS, ev.carpeta_de(self.usuario), e['fuente']) for e in limpia['escenas']]
        carpeta = tempfile.mkdtemp()
        try:
            orden, total = ev.comando(limpia, rutas, carpeta, '/tmp/salida.mp4', COLORES, '/tmp/musica.m4a')
            grafo = orden[orden.index('-filter_complex') + 1]
            self.assertEqual(orden[:5], ['timeout', '-k', '10', '300', 'nice'])
            self.assertIn('-threads', orden)
            self.assertIn('xfade=transition=slideleft:duration=0.500:offset=1.500', grafo)
            self.assertIn('xfade=transition=zoomin:duration=0.500:offset=4.000', grafo)
            self.assertEqual(grafo.count('drawtext='), 4)
            self.assertIn(f"y='({reel.ZONA_SUPERIOR})+60*(1-", grafo)
            self.assertIn(f'h-{reel.ZONA_INFERIOR}-text_h', grafo)
            self.assertIn('(h-text_h)/2', grafo)
            self.assertIn('amix=inputs=2', grafo)
            self.assertIn('volume=0.40', grafo)
            self.assertEqual(total, 6.0)
            self.assertEqual(sorted(f for f in os.listdir(carpeta) if f.startswith('texto_')),
                             ['texto_0.txt', 'texto_1.txt', 'texto_2.txt', 'texto_3.txt'])
            self.assertEqual(orden.count('-i'), 4)
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)
        sin = dict(limpia, escenas=[dict(e, transicion='ninguna') for e in limpia['escenas']], textos=[], subtitulos=[], musica={})
        orden2, total2 = ev.comando(sin, rutas, tempfile.mkdtemp(), '/tmp/s.mp4', COLORES)
        grafo2 = orden2[orden2.index('-filter_complex') + 1]
        self.assertNotIn('xfade', grafo2)
        self.assertNotIn('drawtext', grafo2)
        self.assertIn('concat=n=2:v=1:a=0', grafo2)
        self.assertEqual(total2, 7.0)

    def test_el_audio_de_un_clip_se_silencia_o_se_mantiene(self):
        limpia = ev.limpiar({'escenas': [{'fuente': self.a, 'silencio': True}, {'fuente': self.a}]}, self.usuario)
        rutas = [os.path.join(MEDIOS, ev.carpeta_de(self.usuario), self.a)] * 2
        grafo = (lambda o: o[o.index('-filter_complex') + 1])(ev.comando(limpia, rutas, tempfile.mkdtemp(), '/tmp/s.mp4', COLORES)[0])
        self.assertIn('anullsrc', grafo)
        self.assertIn('[1:a]aresample', grafo)
        self.assertNotIn('[0:a]', grafo)
        mudo = dict(limpia, mantener_audio=False)
        grafo2 = (lambda o: o[o.index('-filter_complex') + 1])(ev.comando(mudo, rutas, tempfile.mkdtemp(), '/tmp/s.mp4', COLORES)[0])
        self.assertNotIn(':a]aresample', grafo2)


class SubtitulosUnidadTest(SimpleTestCase):
    def test_una_frase_larga_se_parte_en_subtitulos_de_dos_lineas(self):
        trozos = edicion_subtitulos.partir('Esta es una frase bastante larga que no cabe en un solo subtítulo de pantalla y '
                                           'debe partirse en varios', 0, 10)
        self.assertGreater(len(trozos), 1)
        self.assertTrue(all(len(t['texto']) <= edicion_subtitulos.MAX_CARACTERES for t in trozos))
        self.assertEqual((trozos[0]['inicio'], trozos[-1]['fin']), (0.0, 10.0))
        self.assertTrue(all(a['fin'] <= b['inicio'] + 0.011 for a, b in zip(trozos, trozos[1:])))
        self.assertEqual(edicion_subtitulos.partir('', 0, 1), [])


class FalsoModelo:
    """faster-whisper simulado: devuelve los segmentos que se le pidan y anota qué audios recibió."""

    def __init__(self, segmentos):
        self.segmentos, self.audios = segmentos, []

    def transcribe(self, audio, **opciones):
        self.audios.append(audio)
        self.opciones = opciones
        return iter([types.SimpleNamespace(text=t, start=a, end=b) for t, a, b in self.segmentos]), None


@override_settings(MEDIA_ROOT=MEDIOS)
class EdicionFlujoTest(BaseTiposIA):
    def setUp(self):
        super().setUp()
        self.carpeta_candado = tempfile.mkdtemp()
        self.candado = os.path.join(self.carpeta_candado, 'candado')
        self.addCleanup(shutil.rmtree, self.carpeta_candado, True)

    def borrador_con(self, **cambios):
        self.post({'action': 'edicion_guardar', 'edicion': json.dumps(self.edicion(**cambios))})

    def edicion(self, **cambios):
        a = sembrar(self.dueno, 'a', segundos=3)
        b = sembrar(self.dueno, 'b', segundos=3, audio=False, color='blue')
        datos = {'escenas': [{'fuente': a, 'entrada': 0, 'salida': 2}, {'fuente': b, 'entrada': 0, 'salida': 2,
                                                                         'transicion': 'fundido'}],
                 'textos': [{'texto': 'Hola', 'inicio': 0.2, 'fin': 2, 'posicion': 'arriba', 'animacion': 'subir'}],
                 'subtitulos': [{'texto': 'Subtítulo', 'inicio': 1, 'fin': 3}]}
        datos.update(cambios)
        return datos

    def correr(self, **extra):
        opciones = {'candado': self.candado, 'ancho': 270, 'alto': 480}
        opciones.update(extra)
        return cola.procesar_cola(**opciones)

    def test_subir_un_clip_y_una_imagen_les_pone_nombre_propio_y_valida_el_contenido(self):
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        with open(clip(os.path.join(carpeta, 'mi video.MP4')), 'rb') as archivo:
            ficha = self.post({'action': 'edicion_subir', 'archivo': SimpleUploadedFile('Mi Video Íntimo.MP4', archivo.read(),
                                                                                       content_type='video/mp4')}).json()
        self.assertFalse(ficha['error'], ficha)
        self.assertRegex(ficha['fuente'], r'^[0-9a-f]{32}\.mp4$')
        self.assertEqual((ficha['tipo'], ficha['audio'], ficha['ancho'], ficha['alto']), ('video', True, 320, 240))
        self.assertTrue(default_storage.exists(f'{ev.carpeta_de(self.dueno)}/{ficha["fuente"]}'))
        self.assertTrue(ficha['miniatura'].endswith('.jpg'))
        self.assertNotIn('Intimo', json.dumps(ficha))
        imagen = self.post({'action': 'edicion_subir', 'archivo': SimpleUploadedFile('foto.png', jpeg(400, 300),
                                                                                    content_type='image/png')}).json()
        self.assertEqual((imagen['tipo'], imagen['ancho']), ('imagen', 400))
        self.assertRegex(imagen['fuente'], r'^[0-9a-f]{32}\.jpg$')

    def test_las_subidas_malas_se_rechazan_sin_dejar_archivos(self):
        antes = len(default_storage.listdir(ev.carpeta_de(self.dueno))[1]) if default_storage.exists(ev.carpeta_de(self.dueno)) else 0
        for nombre, contenido in (('x.exe', b'MZ'), ('falso.mp4', b'esto no es un video'), ('rota.png', b'no es imagen'),
                                  ('vacio.mp4', b'')):
            respuesta = self.post({'action': 'edicion_subir', 'archivo': SimpleUploadedFile(nombre, contenido)})
            self.assertTrue(respuesta.json()['error'], nombre)
        with mock.patch.object(ev, 'MAX_BYTES_CLIP', 10):
            grande = self.post({'action': 'edicion_subir', 'archivo': SimpleUploadedFile('g.mp4', b'0' * 50)}).json()
        self.assertEqual(grande['message'], ev.TEXTO_ARCHIVO)
        despues = len(default_storage.listdir(ev.carpeta_de(self.dueno))[1]) if default_storage.exists(ev.carpeta_de(self.dueno)) else 0
        self.assertEqual(antes, despues)
        asesor = self.post({'action': 'edicion_subir', 'archivo': SimpleUploadedFile('a.png', jpeg(100, 100))}, self.asesor).json()
        self.assertTrue(asesor['error'])

    def test_subir_un_audio_pide_derechos_valida_el_contenido_y_le_pone_nombre_propio(self):
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        ruta = audio(os.path.join(carpeta, 'Mi canción íntima.mp3'), 3)
        with open(ruta, 'rb') as archivo:
            contenido = archivo.read()
        sin = self.post({'action': 'edicion_subir', 'archivo': SimpleUploadedFile('Mi canción.mp3', contenido)}).json()
        self.assertEqual(sin['message'], ev.TEXTO_DERECHOS)
        ficha = self.post({'action': 'edicion_subir', 'derechos': '1',
                           'archivo': SimpleUploadedFile('Mi canción íntima.mp3', contenido)}).json()
        self.assertFalse(ficha['error'], ficha)
        self.assertEqual(ficha['tipo'], 'audio')
        self.assertRegex(ficha['fuente'], r'^[0-9a-f]{32}\.mp3$')
        self.assertEqual(ficha['nombre'], 'Mi canción íntima')
        self.assertAlmostEqual(ficha['duracion'], 3, delta=0.3)
        falso = self.post({'action': 'edicion_subir', 'derechos': '1', 'archivo': SimpleUploadedFile('x.mp3', b'texto')}).json()
        self.assertEqual(falso['message'], ev.TEXTO_AUDIO)
        with mock.patch.object(ev, 'MAX_BYTES_AUDIO', 10):
            grande = self.post({'action': 'edicion_subir', 'derechos': '1', 'archivo': SimpleUploadedFile('y.mp3', contenido)}).json()
        self.assertEqual(grande['message'], ev.TEXTO_AUDIO)
        self.assertEqual(len([f for f in default_storage.listdir(ev.carpeta_de(self.dueno))[1] if f.endswith('.mp3')]), 1)

    def test_una_musica_con_ia_o_subida_entra_como_pista_por_su_token(self):
        from whatsapp import musica_crear_ia
        os.makedirs(os.path.join(MEDIOS, musica_crear_ia.DIR_MUSICA), exist_ok=True)
        ruta = f'{musica_crear_ia.DIR_MUSICA}/{"c" * 32}.m4a'
        audio(default_storage.path(ruta), 3)
        token = musica_crear_ia._guardar(self.dueno, ruta, 'Música con IA', 3, 'ia')
        edicion = self.edicion(audios=[{'token': token, 'tipo': 'musica', 'nombre': 'Música con IA', 'volumen': 0.4}])
        limpia = ev.limpiar(edicion, self.dueno)
        self.assertEqual((limpia['audios'][0]['token'], limpia['audios'][0]['repetir'], limpia['audios'][0]['volumen']), (token, True, 0.4))
        with self.assertRaises(ErrorIA):
            ev.limpiar(self.edicion(audios=[{'token': 'Z' * 20}]), self.dueno)

    def test_el_armado_mezcla_una_pista_de_audio_con_velocidad_y_texto_libre(self):
        carpeta = os.path.join(MEDIOS, ev.carpeta_de(self.dueno))
        pista = 'd' * 32 + '.mp3'
        audio(os.path.join(carpeta, pista), 5)
        edicion = self.edicion(audios=[{'fuente': pista, 'tipo': 'voz', 'inicio': 0.5, 'volumen': 1, 'fade_out': 0.5}],
                               textos=[{'texto': 'Libre', 'inicio': 0, 'fin': 2, 'x': 30, 'y': 45, 'tam': 4}])
        edicion['escenas'][0]['velocidad'] = 2
        pedido = self.post({'action': 'edicion_armar', 'edicion': json.dumps(edicion)}).json()
        self.assertFalse(pedido['error'], pedido)
        self.assertEqual(self.correr()['listos'], 1)
        listo = self.post({'action': 'edicion_estado', 'id': pedido['id']}).json()
        self.assertEqual(listo['estado'], 'listo', listo)
        ruta = default_storage.path(listo['url'].split('/media/', 1)[1])
        self.assertAlmostEqual(medidas(ruta)[2], 2.5, delta=0.25)
        flujos = subprocess.run(['/usr/bin/ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', ruta],
                                capture_output=True, text=True).stdout.split()
        self.assertEqual(sorted(flujos), ['audio', 'video'])

    def test_la_tira_de_cuadros_se_hace_una_vez_y_el_cuadro_congelado_es_una_imagen_nueva(self):
        carpeta = os.path.join(MEDIOS, ev.carpeta_de(self.dueno))
        clip_a = sembrar(self.dueno, 'a', segundos=6)
        tira = self.post({'action': 'edicion_cuadros', 'fuente': clip_a}).json()
        self.assertFalse(tira['error'], tira)
        self.assertGreaterEqual(tira['cuadros'], 4)
        self.assertEqual(tira['alto'], ev.ALTO_CUADRO)
        archivo = os.path.join(MEDIOS, tira['url'].split('/media/', 1)[1])
        with Image.open(archivo) as imagen:
            self.assertEqual(imagen.size, (tira['ancho'] * tira['cuadros'], ev.ALTO_CUADRO))
        otra = self.post({'action': 'edicion_cuadros', 'fuente': clip_a}).json()
        self.assertEqual((otra['url'], otra['cuadros']), (tira['url'], tira['cuadros']))
        self.assertEqual(len([n for n in os.listdir(carpeta) if n.startswith(clip_a.rsplit('.', 1)[0] + '_t')]), 1)
        for malo in ('../x.mp4', 'a' * 32 + '.jpg', 'z' * 32 + '.mp4', 'a' * 32 + '.mp3'):
            self.assertTrue(self.post({'action': 'edicion_cuadros', 'fuente': malo}).json()['error'], malo)
        antes = len(os.listdir(carpeta))
        ficha = self.post({'action': 'edicion_congelar', 'fuente': clip_a, 'segundo': '1.5'}).json()
        self.assertFalse(ficha['error'], ficha)
        self.assertEqual(ficha['tipo'], 'imagen')
        self.assertRegex(ficha['fuente'], r'^[0-9a-f]{32}\.jpg$')
        self.assertGreater(ficha['ancho'], 100)
        self.assertEqual(len(os.listdir(carpeta)), antes + 1)
        limpia = ev.limpiar(self.edicion(), self.dueno)
        limpia['escenas'].insert(1, {'fuente': ficha['fuente'], 'duracion': 2})
        self.assertEqual(ev.limpiar(limpia, self.dueno)['escenas'][1]['tipo'], 'imagen')
        self.assertFalse(self.post({'action': 'edicion_congelar', 'fuente': clip_a, 'segundo': 'x'}).json()['error'])

    def test_abrir_un_video_ya_hecho_lo_copia_y_no_toca_el_original(self):
        original = f'planificador/video_base/{"d" * 32}.mp4'
        os.makedirs(os.path.dirname(default_storage.path(original)), exist_ok=True)
        clip(default_storage.path(original), segundos=2)
        tamano = os.path.getsize(default_storage.path(original))
        pieza = PublicacionProgramada.objects.create(titulo='Mi reel', texto='x', tipo='reel', estado='borrador', generado_con_ia=True,
                                                     usuario_creacion=self.dueno,
                                                     programada_para=timezone.now() + timedelta(days=2))
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.sesion, red='instagram')
        pieza.video_subido.name = original
        pieza.save()
        respuesta = self.post({'action': 'edicion_abrir', 'pieza': pieza.pk}).json()
        self.assertFalse(respuesta['error'], respuesta)
        borrador = BorradorCrearIA.objects.get(pk=respuesta['borrador'])
        escena = borrador.datos['edicion']['escenas'][0]
        self.assertTrue(default_storage.exists(f'{ev.carpeta_de(self.dueno)}/{escena["fuente"]}'))
        self.assertEqual(borrador.datos['vista'], 'editar')
        self.assertEqual(borrador.tipo, 'video')
        self.assertEqual(os.path.getsize(default_storage.path(original)), tamano)
        self.assertEqual(respuesta['url'], f'{CREAR}?borrador={borrador.pk}')
        sin_video = PublicacionProgramada.objects.create(titulo='Sin video', texto='x', tipo='reel', estado='borrador',
                                                         generado_con_ia=True, usuario_creacion=self.dueno,
                                                         programada_para=timezone.now() + timedelta(days=2))
        DestinoPublicacion.objects.create(publicacion=sin_video, sesion=self.sesion, red='instagram')
        aviso = self.post({'action': 'edicion_abrir', 'pieza': sin_video.pk}).json()
        self.assertEqual(aviso['message'], funciones_edicion_video.TEXTO_SIN_VIDEO)

    def test_guardar_deja_la_edicion_en_el_borrador_y_no_guarda_una_invalida(self):
        bueno = self.post({'action': 'edicion_guardar', 'edicion': json.dumps(self.edicion())}).json()
        self.assertFalse(bueno['error'], bueno)
        borrador = BorradorCrearIA.objects.get(pk=bueno['borrador'])
        self.assertEqual(len(borrador.datos['edicion']['escenas']), 2)
        self.assertEqual(borrador.datos['vista'], 'editar')
        malo = self.post({'action': 'edicion_guardar', 'borrador': bueno['borrador'], 'edicion': json.dumps(
            {'escenas': [{'fuente': 'x' * 32 + '.mp4'}]})}).json()
        self.assertEqual(malo['message'], ev.TEXTO_FUENTE_FALTA)
        borrador.refresh_from_db()
        self.assertEqual(len(borrador.datos['edicion']['escenas']), 2)
        ajeno = self.post({'action': 'edicion_guardar', 'borrador': bueno['borrador'], 'edicion': json.dumps(self.edicion())},
                          self.asesor).json()
        self.assertTrue(ajeno['error'])

    def test_la_miniatura_del_borrador_es_la_primera_escena_y_cambia_si_cambia_la_primera(self):
        a = sembrar(self.dueno, 'ca', segundos=2)
        b = sembrar(self.dueno, 'cb', segundos=2)
        for fuente in (a, b):
            ev._miniatura(default_storage.path(f'{ev.carpeta_de(self.dueno)}/{fuente}'),
                          default_storage.path(f'{ev.carpeta_de(self.dueno)}/{fuente[:-4]}.jpg'))
        escenas = [{'fuente': a, 'entrada': 0, 'salida': 1}, {'fuente': b, 'entrada': 0, 'salida': 1}]
        primero = self.post({'action': 'edicion_guardar', 'edicion': json.dumps({'escenas': escenas})}).json()
        borrador = BorradorCrearIA.objects.get(pk=primero['borrador'])
        self.assertTrue(borrador.miniatura)
        self.assertTrue(borrador.datos['edicion_miniatura'].endswith(f'{a[:-4]}.jpg'))
        anterior = borrador.miniatura.name
        self.post({'action': 'edicion_guardar', 'borrador': borrador.pk, 'edicion': json.dumps({'escenas': escenas})})
        borrador.refresh_from_db()
        self.assertEqual(borrador.miniatura.name, anterior)
        with self.captureOnCommitCallbacks(execute=True):
            self.post({'action': 'edicion_guardar', 'borrador': borrador.pk, 'edicion': json.dumps({'escenas': escenas[::-1]})})
        borrador.refresh_from_db()
        self.assertTrue(borrador.datos['edicion_miniatura'].endswith(f'{b[:-4]}.jpg'))
        self.assertNotEqual(borrador.miniatura.name, anterior)
        self.assertFalse(default_storage.exists(anterior))

    def test_sin_cuadro_de_la_primera_escena_el_borrador_queda_sin_miniatura(self):
        bueno = self.post({'action': 'edicion_guardar', 'edicion': json.dumps(self.edicion())}).json()
        self.assertFalse(BorradorCrearIA.objects.get(pk=bueno['borrador']).miniatura)

    def test_armar_pasa_por_la_cola_y_deja_una_version_nueva_sin_pisar_nada(self):
        pedido = self.post({'action': 'edicion_armar', 'edicion': json.dumps(self.edicion())}).json()
        self.assertFalse(pedido['error'], pedido)
        self.assertEqual(pedido['estado'], 'pendiente')
        self.assertIn('No gasta IA', pedido['pasara'])
        self.assertIn('original no cambia', pedido['pasara'])
        otro = self.post({'action': 'edicion_armar', 'borrador': pedido['borrador'], 'edicion': json.dumps(self.edicion())}).json()
        self.assertEqual(otro['message'], cola.TEXTO_EN_CURSO)
        self.assertEqual(self.post({'action': 'edicion_estado', 'id': pedido['id']}).json()['estado'], 'pendiente')
        resumen = self.correr()
        self.assertEqual((resumen['listos'], resumen['errores']), (1, 0))
        listo = self.post({'action': 'edicion_estado', 'id': pedido['id']}).json()
        self.assertEqual(listo['estado'], 'listo', listo)
        ruta = listo['url'].split('/media/', 1)[1]
        ancho, alto, duracion = medidas(default_storage.path(ruta))
        self.assertEqual((ancho, alto), (270, 480))
        self.assertAlmostEqual(duracion, 3.5, delta=0.2)
        borrador = BorradorCrearIA.objects.get(pk=pedido['borrador'])
        self.assertEqual(borrador.datos['edicion_versiones'][0]['token'], listo['token'])
        self.assertIsNone(borrador.datos['edicion_tarea'])
        self.assertEqual([i['token'] for i in borrador.imagenes], [listo['token']])
        self.assertTrue(borrador.imagenes[0]['video'].startswith('planificador/video_base/'))
        self.assertEqual(borrador.datos['elegido'], listo['token'])
        self.assertTrue(borrador.miniatura)
        tarjeta = next(t for t in funciones_borradores_ia.lista(self.dueno) if t['id'] == borrador.pk)
        self.assertTrue(tarjeta['galeria'][0]['video'])
        self.assertTrue(tarjeta['video_editable'])
        self.assertEqual(self.correr()['listos'], 0)
        self.assertFalse(glob_temporales())
        nuevo = self.post({'action': 'edicion_usar', 'token': listo['token']}).json()
        self.assertFalse(nuevo['error'], nuevo)
        usado = BorradorCrearIA.objects.get(pk=nuevo['borrador'])
        self.assertEqual((usado.tipo, usado.datos['elegido']), ('video', listo['token']))
        self.assertNotEqual(usado.pk, borrador.pk)
        libre = self.post({'action': 'edicion_armar', 'edicion': json.dumps(self.edicion())}).json()
        self.assertFalse(libre['error'], libre)

    def test_con_el_candado_ocupado_no_se_hace_nada(self):
        pedido = self.post({'action': 'edicion_armar', 'edicion': json.dumps(self.edicion())}).json()
        with open(self.candado, 'a+') as archivo:
            fcntl.flock(archivo, fcntl.LOCK_EX)
            resumen = self.correr()
            fcntl.flock(archivo, fcntl.LOCK_UN)
        self.assertTrue(resumen['ocupado'])
        self.assertEqual(self.post({'action': 'edicion_estado', 'id': pedido['id']}).json()['estado'], 'pendiente')

    def test_un_trabajo_que_murio_se_recupera_una_vez_y_despues_queda_con_error(self):
        pedido = self.post({'action': 'edicion_armar', 'edicion': json.dumps(self.edicion())}).json()
        llave = cola._llave(self.dueno, pedido['id'])
        tarea = estado_compartido.get(llave)
        estado_compartido.set(llave, {**tarea, 'estado': 'procesando', 'reserva': time.time()}, ttl=600)
        self.assertEqual(self.correr()['listos'], 0)
        estado_compartido.set(llave, {**tarea, 'estado': 'procesando', 'reserva': 1.0}, ttl=600)
        resumen = self.correr()
        self.assertEqual((resumen['recuperados'], resumen['listos']), (1, 1))
        otro = self.post({'action': 'edicion_armar', 'edicion': json.dumps(self.edicion())}).json()
        llave2 = cola._llave(self.dueno, otro['id'])
        estado_compartido.set(llave2, {**estado_compartido.get(llave2), 'estado': 'procesando', 'reserva': 1.0, 'intentos': 1},
                              ttl=600)
        self.assertEqual(self.correr()['errores'], 1)
        final = self.post({'action': 'edicion_estado', 'id': otro['id']}).json()
        self.assertEqual((final['estado'], final['mensaje']), ('error', cola.TEXTO_INTERRUMPIDO))

    def test_si_ffmpeg_pasa_el_tope_o_falla_avisa_en_espanol_sin_detalles(self):
        pedido = self.post({'action': 'edicion_armar', 'edicion': json.dumps(self.edicion())}).json()
        def tarda(orden, timeout):
            raise subprocess.TimeoutExpired(orden, timeout)
        self.correr(ejecutar=tarda)
        mensaje = self.post({'action': 'edicion_estado', 'id': pedido['id']}).json()
        self.assertEqual((mensaje['estado'], mensaje['mensaje']), ('error', ev.TEXTO_TOPE))
        otro = self.post({'action': 'edicion_armar', 'edicion': json.dumps(self.edicion())}).json()
        self.correr(ejecutar=lambda orden, timeout: subprocess.CompletedProcess(orden, 1, b'', b'/ruta/secreta fallo'))
        fallo = self.post({'action': 'edicion_estado', 'id': otro['id']}).json()
        self.assertEqual(fallo['mensaje'], ev.TEXTO_FALLO)
        self.assertNotIn('secreta', json.dumps(fallo))
        self.assertFalse(glob_temporales())

    def test_los_subtitulos_salen_como_lista_editable_con_los_tiempos_de_la_linea(self):
        edicion = self.edicion(subtitulos=[])
        pedido = self.post({'action': 'edicion_subtitulos', 'edicion': json.dumps(edicion)}).json()
        self.assertFalse(pedido['error'], pedido)
        modelo = FalsoModelo([('Hola a todos, bienvenidos a nuestra tienda', 0.2, 1.4), ('Mira esta oferta', 1.5, 1.9)])
        self.correr(modelo=modelo)
        listo = self.post({'action': 'edicion_estado', 'id': pedido['id']}).json()
        self.assertEqual(listo['estado'], 'listo', listo)
        subs = listo['subtitulos']
        self.assertEqual(subs[0]['texto'], 'Hola a todos, bienvenidos a nuestra tienda')
        self.assertEqual((subs[0]['inicio'], subs[0]['fin']), (0.2, 1.4))
        self.assertEqual(len(subs), 2)
        self.assertLessEqual(subs[1]['fin'], 2.0)
        self.assertEqual(len(modelo.audios), 1)
        self.assertTrue(modelo.opciones['vad_filter'])
        self.assertFalse(glob_temporales())

    def test_sin_voz_o_sin_audio_lo_dice_claro(self):
        pedido = self.post({'action': 'edicion_subtitulos', 'edicion': json.dumps(self.edicion())}).json()
        self.correr(modelo=FalsoModelo([]))
        self.assertEqual(self.post({'action': 'edicion_estado', 'id': pedido['id']}).json()['mensaje'],
                         edicion_subtitulos.TEXTO_SIN_VOZ)
        b = sembrar(self.dueno, 'e', audio=False)
        mudo = self.post({'action': 'edicion_subtitulos', 'edicion': json.dumps({'escenas': [{'fuente': b}]})}).json()
        self.assertEqual(mudo['message'], edicion_subtitulos.TEXTO_SIN_AUDIO)
        silenciado = self.edicion()
        silenciado['escenas'][0]['silencio'] = True
        otra = self.post({'action': 'edicion_subtitulos', 'edicion': json.dumps(silenciado)}).json()
        self.assertEqual(otra['message'], edicion_subtitulos.TEXTO_SIN_AUDIO)

    def test_el_modelo_de_voz_ausente_o_lento_no_cuelga_el_trabajo(self):
        pedido = self.post({'action': 'edicion_subtitulos', 'edicion': json.dumps(self.edicion())}).json()
        with mock.patch.object(edicion_subtitulos, 'cargar_modelo', side_effect=ErrorIA(edicion_subtitulos.TEXTO_MODELO)):
            self.correr()
        self.assertEqual(self.post({'action': 'edicion_estado', 'id': pedido['id']}).json()['mensaje'], edicion_subtitulos.TEXTO_MODELO)
        otro = self.post({'action': 'edicion_subtitulos', 'edicion': json.dumps(self.edicion())}).json()
        relojes = iter([0, 0, 10 ** 6, 10 ** 6, 10 ** 6, 10 ** 6])
        usuario = self.dueno
        with self.assertRaises(ErrorIA) as contexto:
            edicion_subtitulos.transcribir(usuario, ev.limpiar(self.edicion(), usuario), modelo=FalsoModelo([('x', 0, 1)]),
                                           reloj=lambda: next(relojes))
        self.assertEqual(str(contexto.exception), edicion_subtitulos.TEXTO_TOPE)
        self.assertTrue(otro['id'])

    def test_los_topes_de_armados_por_dia_y_la_limpieza_de_fuentes_viejas(self):
        with mock.patch.object(cola, 'MAX_ARMADOS_DIA', 1):
            primero = self.post({'action': 'edicion_armar', 'edicion': json.dumps(self.edicion())}).json()
            self.correr()
            segundo = self.post({'action': 'edicion_armar', 'edicion': json.dumps(self.edicion())}).json()
        self.assertFalse(primero['error'])
        self.assertEqual(segundo['message'], cola.TEXTO_MUCHOS)
        fuente = sembrar(self.dueno, 'vieja')
        ruta = default_storage.path(f'{ev.carpeta_de(self.dueno)}/{fuente}')
        viejo = time.time() - 40 * 86400
        os.utime(ruta, (viejo, viejo))
        self.assertGreaterEqual(cola.limpiar(), 1)
        self.assertFalse(os.path.exists(ruta))
        temporal = tempfile.mkdtemp(prefix='edvid_')
        os.utime(temporal, (viejo, viejo))
        cola.limpiar()
        self.assertFalse(os.path.exists(temporal))


    def test_la_pantalla_trae_la_pestana_la_edicion_y_el_boton_de_mis_posts(self):
        original = f'planificador/video_base/{"d" * 32}.mp4'
        os.makedirs(os.path.dirname(default_storage.path(original)), exist_ok=True)
        clip(default_storage.path(original), segundos=1)
        con = PublicacionProgramada.objects.create(titulo='Con video', texto='x', tipo='reel', estado='borrador', generado_con_ia=True,
                                                   usuario_creacion=self.dueno, programada_para=timezone.now() + timedelta(days=2))
        DestinoPublicacion.objects.create(publicacion=con, sesion=self.sesion, red='instagram')
        con.video_subido.name = original
        con.save()
        sin = PublicacionProgramada.objects.create(titulo='Sin video', texto='x', tipo='publicacion', estado='borrador',
                                                   generado_con_ia=True, usuario_creacion=self.dueno,
                                                   programada_para=timezone.now() + timedelta(days=2))
        DestinoPublicacion.objects.create(publicacion=sin, sesion=self.sesion, red='instagram')
        html = self.entrar(self.dueno).get(CREAR, {'vista': 'posts'}).content.decode()
        self.assertIn('data-ci-vista="editar"', html)
        self.assertIn('data-ci-ir="editar"', html)
        self.assertIn(f'data-ed-base="/media/editar_video/u{self.dueno.pk}/"', html)
        self.assertIn('data-ed-max-escenas="12"', html)
        self.assertIn('data-ed-max-segundos="90"', html)
        self.assertIn('/static/js/whatsapp/crear_ia_editar.js?v', html)
        self.assertIn('/static/css/whatsapp/crear_ia_editar.css?v', html)
        for texto in ('Subtítulos automáticos', 'Agregar clip o imagen', 'Armar video', 'Mostrar la zona segura'):
            self.assertIn(texto, html)
        self.assertEqual(html.count('data-ed-transicion-radio'), 4)
        self.assertIn(f'data-ci-editar-video="{con.pk}" data-ci-editar-origen="pieza"', html)
        self.assertNotIn(f'data-ci-editar-video="{sin.pk}"', html)
        self.assertIn('data-ct-editar', html)

    def test_la_pantalla_con_una_edicion_guardada_la_manda_al_navegador(self):
        guardado = self.post({'action': 'edicion_guardar', 'edicion': json.dumps(self.edicion())}).json()
        html = self.entrar(self.dueno).get(CREAR, {'borrador': guardado['borrador']}).content.decode()
        self.assertIn('&quot;edicion&quot;', html)
        self.assertIn('&quot;vista&quot;: &quot;editar&quot;', html)


def glob_temporales():
    import glob
    return glob.glob(os.path.join(tempfile.gettempdir(), 'edvid_*'))
