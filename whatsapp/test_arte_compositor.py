"""Pruebas de «Ajusta tu arte» (lote 2 del nuevo Crear con IA): el compositor (posiciones, contraste y velo, título que
no cabe, zonas seguras, logo blanco en fondo oscuro, sin texto) y las acciones del Planificador (vista previa en vivo,
subir mi foto y guardar el arte compuesto con su imagen original). La IA siempre está simulada.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_arte_compositor
"""
import io
import json
import os
import shutil
from datetime import datetime, timedelta
from unittest import mock
from urllib.parse import unquote

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

import numpy as np  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import SimpleTestCase, override_settings  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from crm.models import ApiKeyIA, TopeConsumoIA  # noqa: E402
from crm.test_equipos_marca import Pantallas  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp import arte_compositor as arte  # noqa: E402
from whatsapp import crear_con_ia  # noqa: E402
from whatsapp.models import PublicacionProgramada  # noqa: E402
from whatsapp.test_planificador_ia_imagen import (ELEGIDA, GENERAL, MEDIOS, MINIMAX, URL, archivos_en_disco,  # noqa: E402
                                                  jpeg, setUpModule as _preparar, tearDownModule as _limpiar)

CREAR = '/publicaciones/generar-con-ia/'

TEXTOS = {'titulo': 'Servicios de software a medida', 'subtitulo': 'Para universidades', 'boton': 'Reserva',
          'precio': '$350'}
MARCA = {'colores': {'principal': '#1A2C55', 'secundario': '#6DBD45', 'acento': '#2A9BC4'}, 'logo': None}


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


def logo(color=(26, 44, 85)):
    imagen = Image.new('RGBA', (400, 120), (0, 0, 0, 0))
    ImageDraw.Draw(imagen).rectangle((0, 20, 380, 100), fill=(*color, 255))
    return imagen


def ruidosa(ancho=1080, alto=1350):
    semilla = np.random.default_rng(7)
    return Image.fromarray(semilla.integers(0, 256, (alto, ancho, 3), dtype=np.uint8), 'RGB')


class ComposicionTest(SimpleTestCase):
    def test_las_seis_posiciones_respetan_el_margen_y_sin_texto_no_tiene_caja(self):
        margen = round(arte.MARGEN * 1080)
        for posicion in ('arriba', 'abajo', 'izquierda', 'derecha', 'centro'):
            caja = arte.maquetar(1080, 1350, posicion).texto
            self.assertGreaterEqual(round(caja.x), margen - 1, posicion)
            self.assertLessEqual(round(caja.x2), 1080 - margen + 1, posicion)
            self.assertGreaterEqual(round(caja.y), margen - 1, posicion)
            self.assertLessEqual(round(caja.y2), 1350 - margen + 1, posicion)
        self.assertIsNone(arte.maquetar(1080, 1350, 'sin_texto').texto)
        imagen, info = arte.componer(Image.new('RGB', (900, 1100), (120, 140, 160)), TEXTOS,
                                     {'posicion': 'sin_texto'}, MARCA)
        self.assertEqual(imagen.size, (1080, 1350))
        self.assertEqual(info['quitados'], [])

    def test_zonas_seguras_de_historia_y_tiktok_sin_logo_fijo(self):
        historia = arte.maquetar(1080, 1920, 'arriba', zona='historia')
        self.assertGreaterEqual(historia.texto.y, 250)
        self.assertEqual(len(historia.seguras), 2)
        tiktok = arte.maquetar(1080, 1920, 'abajo', zona='tiktok')
        self.assertLessEqual(tiktok.texto.y2, 1920 - 420)
        self.assertLessEqual(tiktok.texto.x2, 1080 - 150)
        self.assertIsNone(tiktok.logo)

    def test_sobre_una_imagen_ruidosa_pone_velo_hasta_el_contraste_minimo(self):
        _imagen, info = arte.componer(ruidosa(), TEXTOS, {'posicion': 'arriba', 'fondo': 'auto'}, MARCA)
        self.assertGreater(info['velo'], 0)
        _imagen, sin_velo = arte.componer(ruidosa(), TEXTOS, {'posicion': 'arriba', 'fondo': 'sin_velo'}, MARCA)
        self.assertEqual(sin_velo['velo'], 0)
        _imagen, clara = arte.componer(Image.new('RGB', (1080, 1350), (245, 245, 245)), TEXTOS,
                                       {'posicion': 'arriba'}, MARCA)
        self.assertEqual(clara['velo'], 0)

    def test_el_titulo_nunca_se_corta(self):
        largo = {'titulo': 'Plataformas Moodle listas para universidades colegios institutos y centros de '
                           'capacitación en todo el país este mes', 'subtitulo': 'Con soporte y hosting incluidos',
                 'boton': 'Pide tu demo gratis'}
        _imagen, info = arte.componer(Image.new('RGB', (1080, 1920), (240, 240, 240)), largo,
                                      {'posicion': 'izquierda'}, MARCA, 1080, 1920, 'historia')
        self.assertTrue(info['quitados'])
        if 'titulo' in info['quitados']:
            self.assertTrue(info['sobra'])
        bloque = arte._medir(largo, 'moderna', arte.Caja(0, 0, 200, 120), 120)
        visible = ' '.join(bloque['titulo'])
        self.assertEqual((visible + ' ' + bloque['sobra']).split(), largo['titulo'].split())

    def test_el_logo_pasa_a_blanco_sobre_fondo_oscuro(self):
        marca = {**MARCA, 'logo': logo()}
        _imagen, oscuro = arte.componer(Image.new('RGB', (1080, 1350), (15, 15, 20)), TEXTOS, {}, marca)
        _imagen, claro = arte.componer(Image.new('RGB', (1080, 1350), (250, 250, 250)), TEXTOS, {}, marca)
        self.assertTrue(oscuro['logo_blanco'])
        self.assertFalse(claro['logo_blanco'])
        blanco = arte.logo_blanco(logo())
        self.assertEqual(blanco.getpixel((100, 50))[:3], (255, 255, 255))
        self.assertEqual(blanco.getpixel((5, 5))[3], 0)

    def test_el_diseno_se_valida_y_la_grilla_espera_productos(self):
        limpio = arte.diseno_limpio({'esquema': 'grilla_productos', 'posicion': 'diagonal', 'letra': 'comic',
                                     'zoom': '9', 'color': 'acento', 'logo': 'ninguno'})
        self.assertEqual((limpio['esquema'], limpio['posicion'], limpio['letra'], limpio['zoom'], limpio['color'],
                          limpio['logo']), ('titular_arriba', 'arriba', 'moderna', 2.5, 'acento', 'ninguno'))
        self.assertEqual(arte.diseno_limpio('basura'), arte.DISENO_DEFECTO)

    def test_esquemas_tipograficos_usan_fondo_de_marca_y_los_tamanos_salen_por_tipo(self):
        imagen, _info = arte.componer(None, TEXTOS, {'esquema': 'tipografico_centrado', 'posicion': 'centro'}, MARCA)
        self.assertEqual(imagen.getpixel((5, 5)), arte.hex_a_rgb('#1A2C55'))
        for tipo, medida in (('publicacion', (1080, 1350)), ('historia', (1080, 1920))):
            crudo, _info = arte.componer_jpeg(jpeg(), TEXTOS, {}, MARCA, tipo)
            self.assertEqual(Image.open(io.BytesIO(crudo)).size, medida)
        vista, _info = arte.componer_jpeg(jpeg(), TEXTOS, {}, MARCA, 'publicacion', escala=0.5)
        self.assertEqual(Image.open(io.BytesIO(vista)).size, (540, 675))


LIBRE = {'titulo': {'x': 0.1, 'y': 0.6, 'w': 0.8, 'h': 0.18, 'alinear': 'center', 'oculto': False},
         'boton': {'x': 0.3, 'y': 0.82, 'w': 0.4, 'h': 0.07, 'alinear': 'center', 'oculto': False}}


class SinFondoTest(SimpleTestCase):
    """«Sin fondo»: en cualquier posición la foto ocupa todo el lienzo y el texto va encima con sombra, sin franja."""
    VERDE = (0, 160, 0)

    def test_abajo_sin_fondo_no_lleva_franja_y_la_foto_llena_el_lienzo(self):
        foto = Image.new('RGB', (1080, 1350), self.VERDE)
        con_franja, _info = arte.componer(foto, TEXTOS, {'posicion': 'abajo', 'fondo': 'auto'}, MARCA)
        sin_fondo, info = arte.componer(foto, TEXTOS, {'posicion': 'abajo', 'fondo': 'sin_velo'}, MARCA)
        self.assertEqual(con_franja.getpixel((1075, 1345)), arte.hex_a_rgb('#1A2C55'))
        self.assertEqual(sin_fondo.getpixel((1075, 1345)), self.VERDE)
        self.assertEqual(info['velo'], 0)
        self.assertGreater(info['cajas']['titulo']['y'], 0.6)

    def test_el_texto_sin_fondo_se_lee_por_su_color_y_su_sombra(self):
        oscura = Image.new('RGB', (1080, 1350), (25, 25, 25))
        final, _info = arte.componer(oscura, {'titulo': TEXTOS['titulo']}, {'posicion': 'izquierda', 'fondo': 'sin_velo'},
                                     MARCA, 1080, 1080)
        pixeles = np.asarray(final.convert('L'))
        self.assertGreater(int((pixeles > 230).sum()), 500)
        clara = Image.new('RGB', (1080, 1350), (235, 235, 235))
        final2, _info2 = arte.componer(clara, {'titulo': TEXTOS['titulo']}, {'posicion': 'abajo', 'fondo': 'sin_velo'},
                                       MARCA)
        self.assertGreater(int((np.asarray(final2.convert('L')) < 60).sum()), 500)

    def test_automatico_y_franja_no_cambian(self):
        foto = Image.new('RGB', (1080, 1350), self.VERDE)
        for fondo in ('auto', 'franja'):
            final, _info = arte.componer(foto, TEXTOS, {'posicion': 'abajo', 'fondo': fondo}, MARCA)
            self.assertEqual(final.getpixel((1075, 1345)), arte.hex_a_rgb('#1A2C55'), fondo)
            self.assertEqual(final.getpixel((5, 5)), self.VERDE, fondo)
        self.assertEqual(arte.FONDOS['sin_velo'], 'Sin fondo')

    def test_fondo_por_texto_se_valida_y_se_dibuja(self):
        limpio = arte.libre_limpio({'titulo': {**LIBRE['titulo'], 'placa': 'negro'},
                                    'subtitulo': {**LIBRE['titulo'], 'placa': 'arcoiris'},
                                    'boton': {**LIBRE['boton'], 'placa': 'blanco'},
                                    'precio': {'x': 0.7, 'y': 0.1, 'w': 0.2, 'h': 0.15, 'placa': 'sin'}})
        self.assertEqual(limpio['titulo']['placa'], 'negro')
        self.assertNotIn('placa', limpio['subtitulo'])
        self.assertNotIn('placa', limpio['boton'])
        self.assertEqual(limpio['precio']['placa'], 'sin')
        verde = Image.new('RGB', (1080, 1350), self.VERDE)
        caja = LIBRE['titulo']

        def blancos(imagen):
            zona = np.asarray(imagen)[int(caja['y'] * 1350):int((caja['y'] + caja['h']) * 1350)]
            return int(np.all(zona == np.array(arte.BLANCO, dtype=np.uint8), axis=-1).sum())

        con_placa, _info = arte.componer(verde, {'titulo': 'Hola'}, {'libre': {'titulo': {**caja, 'placa': 'blanco'}}},
                                         MARCA, 1080, 1350)
        sin_placa, _info2 = arte.componer(verde, {'titulo': 'Hola'}, {'libre': {'titulo': {**caja, 'placa': 'sin'}},
                                                                      'fondo': 'franja'}, MARCA, 1080, 1350)
        self.assertGreater(blancos(con_placa), 5000)
        self.assertEqual(blancos(sin_placa), 0)
        precio = {'x': 0.7, 'y': 0.1, 'w': 0.2, 'h': 0.15, 'alinear': 'center', 'oculto': False}
        centro_arriba = (int(0.8 * 1080), int(0.105 * 1350))
        sin_circulo, _i = arte.componer(verde, {'precio': '$9'}, {'libre': {'precio': {**precio, 'placa': 'sin'}}},
                                        MARCA, 1080, 1350)
        con_circulo, _j = arte.componer(verde, {'precio': '$9'}, {'libre': {'precio': precio}}, MARCA, 1080, 1350)
        self.assertEqual(sin_circulo.getpixel(centro_arriba), self.VERDE)
        self.assertEqual(con_circulo.getpixel(centro_arriba), arte.hex_a_rgb('#2A9BC4'))


class EditorLibreTest(SimpleTestCase):
    def test_el_diseno_libre_se_valida_sin_lanzar(self):
        limpio = arte.diseno_limpio({'libre': {
            'titulo': {'x': 0.1, 'y': 0.2, 'w': 0.5, 'h': 0.1, 'alinear': 'right'},
            'logo': {'x': 2, 'y': -1, 'w': 0, 'h': 5, 'alinear': 'diagonal', 'oculto': 'si'},
            'subtitulo': {'x': 'a', 'y': 0, 'w': 0.1, 'h': 0.1},
            'precio': {'x': float('nan'), 'y': 0, 'w': 0.1, 'h': 0.1},
            'script': {'x': 0, 'y': 0, 'w': 0.5, 'h': 0.5},
            'boton': 'no es caja'}})
        self.assertEqual(limpio['libre']['titulo'], {'x': 0.1, 'y': 0.2, 'w': 0.5, 'h': 0.1, 'alinear': 'right',
                                                     'oculto': False})
        self.assertEqual(limpio['libre']['logo'], {'x': 0.97, 'y': 0.0, 'w': 0.03, 'h': 1.0, 'alinear': 'right',
                                                   'oculto': False})
        self.assertEqual(set(limpio['libre']), {'titulo', 'logo'})
        for basura in (None, 'texto', [], {'libre': 'x'}, {'libre': {'titulo': None}}):
            self.assertNotIn('libre', arte.diseno_limpio(basura if isinstance(basura, dict) else {'libre': basura}))

    def test_el_modo_automatico_devuelve_las_cajas_de_cada_elemento(self):
        _arte, info = arte.componer(Image.new('RGB', (900, 1100), (210, 200, 190)), TEXTOS, {'posicion': 'arriba'},
                                    {**MARCA, 'logo': logo()}, 1080, 1350)
        self.assertEqual(set(info['cajas']), {'titulo', 'subtitulo', 'boton', 'precio', 'logo'})
        for caja in info['cajas'].values():
            self.assertTrue(0 <= caja['x'] and caja['x'] + caja['w'] <= 1.0001 and 0 <= caja['y']
                            and caja['y'] + caja['h'] <= 1.0001, caja)
        self.assertLess(info['cajas']['titulo']['y'], 0.2)
        self.assertEqual(arte.libre_limpio(info['cajas'])['titulo']['alinear'], 'left')

    def test_el_titulo_queda_dentro_de_su_caja_y_lo_oculto_no_se_dibuja(self):
        blanco = Image.new('RGB', (1080, 1350), (255, 255, 255))
        textos = {'titulo': TEXTOS['titulo'], 'boton': TEXTOS['boton']}
        final, info = arte.componer(blanco, textos, {'libre': LIBRE, 'fondo': 'sin_velo'}, MARCA, 1080, 1350)
        self.assertTrue(info['libre'])
        self.assertEqual(info['desborda'], [])
        pixeles = np.asarray(final.convert('L'))
        oscuros = np.argwhere(pixeles < 100)
        dentro = pixeles[int(0.6 * 1350):int(0.78 * 1350), int(0.1 * 1080):int(0.9 * 1080)]
        self.assertGreater(int((dentro < 100).sum()), 500)
        fuera = pixeles[:int(0.55 * 1350), :]
        self.assertEqual(int((fuera < 100).sum()), 0)
        self.assertTrue(len(oscuros))
        oculto = {**LIBRE, 'titulo': {**LIBRE['titulo'], 'oculto': True}}
        sin_titulo, info2 = arte.componer(blanco, textos, {'libre': oculto, 'fondo': 'sin_velo'}, MARCA, 1080, 1350)
        zona = np.asarray(sin_titulo.convert('L'))[int(0.6 * 1350):int(0.78 * 1350), int(0.1 * 1080):int(0.9 * 1080)]
        self.assertEqual(int((zona < 100).sum()), 0)
        self.assertTrue(info2['cajas']['titulo']['oculto'])

    def test_el_texto_que_no_entra_avisa_y_la_zona_insegura_tambien(self):
        chica = {'titulo': {'x': 0.1, 'y': 0.9, 'w': 0.04, 'h': 0.03, 'alinear': 'left', 'oculto': False}}
        _arte, info = arte.componer(None, {'titulo': 'Un título bastante largo para una caja diminuta'},
                                    {'libre': chica}, MARCA, 1080, 1920, 'historia')
        self.assertEqual(info['desborda'], ['titulo'])
        self.assertEqual(info['inseguros'], ['titulo'])

    def test_el_color_por_elemento_se_valida_y_el_boton_lo_usa(self):
        limpio = arte.libre_limpio({'titulo': {**LIBRE['titulo'], 'color': 'acento', 'fondo': 'negro'},
                                    'boton': {**LIBRE['boton'], 'color': '#ff0000', 'fondo': 'principal'},
                                    'logo': {'x': 0.7, 'y': 0.9, 'w': 0.2, 'h': 0.06, 'color': 'blanco'}})
        self.assertEqual(limpio['titulo']['color'], 'acento')
        self.assertNotIn('fondo', limpio['titulo'])
        self.assertNotIn('color', limpio['boton'])
        self.assertEqual(limpio['boton']['fondo'], 'principal')
        self.assertNotIn('color', limpio['logo'])
        boton = {'boton': {**LIBRE['boton'], 'fondo': 'principal', 'color': 'blanco'}}
        final, info = arte.componer(Image.new('RGB', (1080, 1350), (240, 240, 240)), {'boton': 'Reserva'},
                                    {'libre': boton}, MARCA, 1080, 1350)
        caja = boton['boton']
        borde = final.getpixel((int((caja['x'] + 0.03) * 1080), int((caja['y'] + caja['h'] / 2) * 1350)))
        self.assertEqual(borde, arte.hex_a_rgb('#1A2C55'))
        self.assertEqual(info['poco_contraste'], [])
        apagado = {'titulo': {**LIBRE['titulo'], 'color': 'blanco'}}
        _final, info2 = arte.componer(Image.new('RGB', (1080, 1350), (255, 255, 255)), {'titulo': 'Hola'},
                                      {'libre': apagado, 'fondo': 'sin_velo'}, MARCA, 1080, 1350)
        self.assertEqual(info2['poco_contraste'], ['titulo'])

    def test_el_encuadre_mueve_el_recorte_de_la_imagen(self):
        mitades = Image.new('RGB', (1000, 1000), (255, 0, 0))
        ImageDraw.Draw(mitades).rectangle((500, 0, 999, 999), fill=(0, 0, 255))
        self.assertEqual(arte.diseno_limpio({'encuadre': {'x': 0.9, 'y': -2}})['encuadre'], {'x': 0.5, 'y': -0.5})
        self.assertNotIn('encuadre', arte.diseno_limpio({'encuadre': {'x': 'a'}}))
        self.assertNotIn('encuadre', arte.diseno_limpio({'encuadre': {'x': 0, 'y': 0}}))
        izquierda, _i = arte.componer(mitades, {}, {'posicion': 'sin_texto', 'zoom': 2, 'encuadre': {'x': -0.5, 'y': 0}},
                                      MARCA, 800, 1000)
        derecha, _i = arte.componer(mitades, {}, {'posicion': 'sin_texto', 'zoom': 2, 'encuadre': {'x': 0.5, 'y': 0}},
                                    MARCA, 800, 1000)
        self.assertEqual(izquierda.getpixel((400, 500)), (255, 0, 0))
        self.assertEqual(derecha.getpixel((400, 500)), (0, 0, 255))
        libre, _i = arte.componer(mitades, {}, {'libre': LIBRE, 'zoom': 2, 'encuadre': {'x': 0.5, 'y': 0}}, MARCA, 800,
                                  1000)
        self.assertEqual(libre.getpixel((400, 100)), (0, 0, 255))

    def test_el_orden_y_la_negrita_se_validan_sin_lanzar(self):
        limpio = arte.libre_limpio({'titulo': {**LIBRE['titulo'], 'orden': 4, 'negrita': False},
                                    'subtitulo': {**LIBRE['titulo'], 'orden': 99, 'negrita': 'si'},
                                    'boton': {**LIBRE['boton'], 'orden': True, 'negrita': True},
                                    'precio': {**LIBRE['boton'], 'orden': -1},
                                    'logo': {**LIBRE['boton'], 'orden': '2'}})
        self.assertEqual(limpio['titulo']['orden'], 4)
        self.assertIs(limpio['titulo']['negrita'], False)
        for elemento in ('subtitulo', 'boton', 'precio', 'logo'):
            self.assertNotIn('orden', limpio[elemento], elemento)
        self.assertNotIn('negrita', limpio['subtitulo'])
        self.assertNotIn('negrita', limpio['boton'])
        self.assertEqual(arte.orden_de_dibujo({}), list(arte.ELEMENTOS_LIBRES))
        self.assertEqual(arte.orden_de_dibujo({'titulo': {'orden': 9}, 'logo': {'orden': 0}})[0], 'logo')
        self.assertEqual(arte.orden_de_dibujo({'titulo': {'orden': 9}})[-1], 'titulo')
        self.assertEqual(arte.rol_de_texto('titulo', {}), 'titulo')
        self.assertEqual(arte.rol_de_texto('titulo', {'negrita': False}), 'texto')
        self.assertEqual(arte.rol_de_texto('subtitulo', {}), 'texto')
        self.assertEqual(arte.rol_de_texto('subtitulo', {'negrita': True}), 'boton')

    def test_el_orden_decide_que_elemento_queda_encima(self):
        caja = {'x': 0.35, 'y': 0.4, 'w': 0.3, 'h': 0.15, 'alinear': 'center', 'oculto': False}
        fondo = Image.new('RGB', (1080, 1350), (240, 240, 240))
        textos = {'boton': 'Reserva', 'precio': '$9'}
        punto = (int(0.5 * 1080), int((caja['y'] + caja['h'] * 0.08) * 1350))
        precio_encima, _i = arte.componer(fondo, textos, {'libre': {'boton': {**caja, 'fondo': 'negro'},
                                                                    'precio': dict(caja)}}, MARCA, 1080, 1350)
        boton_encima, _j = arte.componer(fondo, textos, {'libre': {'boton': {**caja, 'fondo': 'negro', 'orden': 1},
                                                                   'precio': {**caja, 'orden': 0}}}, MARCA, 1080, 1350)
        self.assertEqual(precio_encima.getpixel(punto), arte.hex_a_rgb('#2A9BC4'))
        self.assertEqual(boton_encima.getpixel(punto), arte.OSCURO)
        _arte, info = arte.componer(fondo, textos, {'libre': {'precio': {**caja, 'orden': 3}}}, MARCA, 1080, 1350)
        self.assertEqual(info['cajas']['precio']['orden'], 3)

    def test_la_negrita_cambia_la_letra_del_subtitulo(self):
        blanco = Image.new('RGB', (1080, 1350), (255, 255, 255))
        caja = {'x': 0.1, 'y': 0.3, 'w': 0.8, 'h': 0.1, 'alinear': 'left', 'oculto': False}
        regular, _i = arte.componer(blanco, {'subtitulo': 'Para universidades'}, {'libre': {'subtitulo': caja},
                                                                                  'fondo': 'sin_velo'}, MARCA, 1080, 1350)
        negrita, info = arte.componer(blanco, {'subtitulo': 'Para universidades'},
                                      {'libre': {'subtitulo': {**caja, 'negrita': True}}, 'fondo': 'sin_velo'}, MARCA,
                                      1080, 1350)
        self.assertNotEqual(np.asarray(regular).tobytes(), np.asarray(negrita).tobytes())
        self.assertIs(info['cajas']['subtitulo']['negrita'], True)

    def test_otros_formatos_y_el_video_conservan_el_modo_libre(self):
        diseno = arte.diseno_para_formato({'libre': LIBRE, 'posicion': 'arriba'}, 'horizontal', 'linkedin')
        self.assertEqual(diseno['libre']['titulo'], LIBRE['titulo'])
        self.assertNotEqual(diseno['esquema'], 'split')
        _jpeg, info = arte.componer_formato(jpeg(color=(30, 40, 60)), TEXTOS, {'libre': LIBRE}, MARCA, 'cuadrado',
                                            'instagram')
        self.assertTrue(info['libre'])
        from whatsapp import arte_video
        png = arte_video.capa(jpeg(color=(30, 40, 60)), TEXTOS, {'libre': LIBRE}, MARCA, 540, 960, 'tiktok')
        self.assertEqual(Image.open(io.BytesIO(png)).mode, 'RGBA')


@override_settings(MEDIA_ROOT=MEDIOS)
class AjustaTuArteTest(Pantallas):
    def setUp(self):
        super().setUp()
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        self.clave_imagen = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mm-secreta-0000111122223333',
                                                    alias='MiniMax imágenes', proveedor=9, modelo='image-01')
        TopeConsumoIA.objects.create(perfil=self.perfil, periodo='mes', tope_tokens=200000)
        for objetivo, valor in ((GENERAL, {'return_value': self.clave_plataforma}),
                                (ELEGIDA, {'side_effect': lambda f: self.clave_imagen if f == 'imagenes' else None})):
            parche = mock.patch(objetivo, **valor)
            parche.start()
            self.addCleanup(parche.stop)
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)

    def variante(self):
        with mock.patch(MINIMAX, return_value=[jpeg(color=(30, 40, 60))]):
            datos = self.entrar(self.dueno).post(CREAR, {'action': 'ia_variantes', 'escena': 'Office', 'estilo': 'fotografia',
                                                       'posicion': 'arriba', 'variantes': '1',
                                                       'tipo': 'publicacion'}).json()
        return datos['imagenes'][0]['token']

    def componer(self, usuario, token, **extra):
        return self.entrar(usuario).post(CREAR, {
            'action': 'arte_componer', 'imagen_ia': token, 'tipo': 'publicacion',
            'datos_arte': json.dumps({'titulo_arte': 'Servicios de software', 'boton': 'Reserva'}),
            'arte_diseno': json.dumps({'esquema': 'franja_oferta', 'posicion': 'abajo', 'fondo': 'franja'}), **extra})

    def test_la_vista_previa_es_un_jpeg_a_media_escala_solo_para_quien_genero(self):
        token = self.variante()
        respuesta = self.componer(self.dueno, token, guias='1')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'image/jpeg')
        self.assertEqual(respuesta['Cache-Control'], 'private, no-store')
        self.assertEqual(Image.open(io.BytesIO(respuesta.content)).size, (540, 675))
        self.assertEqual(self.componer(self.supervisor, token).status_code, 404)
        self.assertEqual(archivos_en_disco(), [])

    def test_subir_mi_foto_la_deja_lista_para_el_arte(self):
        salida = io.BytesIO()
        Image.new('RGB', (1200, 1500), (200, 100, 50)).save(salida, 'PNG')
        datos = self.entrar(self.dueno).post(CREAR, {'action': 'arte_subir', 'tipo': 'publicacion',
                                                    'foto': SimpleUploadedFile('mia.png', salida.getvalue(),
                                                                               content_type='image/png')}).json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(self.componer(self.dueno, datos['token']).status_code, 200)
        mala = self.entrar(self.dueno).post(CREAR, {'action': 'arte_subir', 'foto': SimpleUploadedFile(
            'mala.png', b'no es imagen', content_type='image/png')}).json()
        self.assertEqual(mala['message'], crear_con_ia.TEXTO_FOTO_INVALIDA)

    def test_guardar_compone_el_arte_y_conserva_la_imagen_original(self):
        token = self.variante()
        diseno = {'esquema': 'franja_oferta', 'posicion': 'abajo', 'fondo': 'franja', 'letra': 'impacto'}
        respuesta = self.entrar(self.dueno).post(CREAR, {
            'action': 'enviar', 'titulo': 'Servicios', 'texto': 'Conoce nuestros servicios.', 'tipo': 'publicacion',
            'cuentas': [self.sesion.pk], 'imagen_ia': token, 'arte_diseno': json.dumps(diseno),
            'datos_arte': json.dumps({'titulo_arte': 'Servicios de software', 'boton': 'Reserva',
                                      'posicion': 'abajo', 'escena': 'Office'}),
            'programada_para': (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')}).json()
        self.assertFalse(respuesta[0]['error'], respuesta)
        pieza = PublicacionProgramada.objects.get()
        guardado = pieza.datos_ia['arte']
        self.assertEqual(guardado['diseno']['esquema'], 'franja_oferta')
        self.assertEqual(guardado['diseno']['letra'], 'impacto')
        self.assertTrue(guardado['base'].startswith(crear_con_ia.DIR_BASES_ARTE + '/'))
        base = crear_con_ia.base_de_pieza(pieza)
        self.assertIsNotNone(base)
        with pieza.imagen.open('rb') as archivo:
            final = Image.open(io.BytesIO(archivo.read())).convert('RGB')
        self.assertEqual(final.size, (1080, 1350))
        self.assertNotEqual(final.getpixel((540, 1300)), Image.open(io.BytesIO(base)).convert('RGB').getpixel((432, 1060)))
        vista = self.entrar(self.dueno).post(CREAR, {'action': 'arte_componer', 'pieza': pieza.pk, 'tipo': 'publicacion',
                                                   'arte_diseno': json.dumps(diseno)})
        self.assertEqual(vista.status_code, 200)

    def test_la_vista_previa_manda_las_cajas_y_guardar_conserva_el_modo_libre(self):
        token = self.variante()
        respuesta = self.componer(self.dueno, token)
        cajas = json.loads(unquote(respuesta['X-Arte-Cajas']))
        self.assertIn('titulo', cajas)
        diseno = {'posicion': 'arriba', 'libre': LIBRE}
        libre = self.entrar(self.dueno).post(CREAR, {
            'action': 'arte_componer', 'imagen_ia': token, 'tipo': 'publicacion',
            'datos_arte': json.dumps({'titulo_arte': 'Servicios de software', 'boton': 'Reserva'}),
            'arte_diseno': json.dumps(diseno)})
        self.assertEqual(libre.status_code, 200)
        self.assertEqual(json.loads(unquote(libre['X-Arte-Cajas']))['titulo'],
                         LIBRE['titulo'])
        guardado = self.entrar(self.dueno).post(CREAR, {
            'action': 'enviar', 'titulo': 'Servicios', 'texto': 'Conoce nuestros servicios.', 'tipo': 'publicacion',
            'cuentas': [self.sesion.pk], 'imagen_ia': token, 'arte_diseno': json.dumps(diseno),
            'datos_arte': json.dumps({'titulo_arte': 'Servicios de software', 'boton': 'Reserva', 'escena': 'Office'}),
            'programada_para': (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')}).json()
        self.assertFalse(guardado[0]['error'], guardado)
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual(pieza.datos_ia['arte']['diseno']['libre']['titulo'], LIBRE['titulo'])
        reabierta = crear_con_ia.arte_para_reabrir(pieza)
        self.assertEqual(json.loads(reabierta['diseno'])['libre']['boton'], LIBRE['boton'])

    def test_la_pantalla_trae_ajusta_tu_arte(self):
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        for marca in ('data-ci-vista="arte"', 'Ajusta tu arte', 'Me gusta, elegir redes', 'Mostrar márgenes y zonas seguras',
                      'Posición del texto', 'Color de la marca', 'Fondo del texto', 'Copy del post', 'Otro copy',
                      'Otra versión', 'Subir mía', 'Acercar', 'data-ci-subir', 'El texto se ve', 'data-ci-edicion',
                      'Volver al diseño automático', 'Deshacer', 'Más grande', 'Más pequeño'):
            self.assertIn(marca, html)
        self.assertNotIn('style=', html.split('data-ci-vista="arte"', 1)[1].split('</section>', 1)[0])
