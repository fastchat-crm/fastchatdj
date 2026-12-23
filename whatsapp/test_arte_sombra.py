"""Sombra y transparencia en «Ajusta tu arte» (`whatsapp/arte_compositor.py`): sombra elegible por texto, transparencia
de la placa de un texto y de la franja de color. Sin base de datos:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_arte_sombra
"""
from django.test import SimpleTestCase
from PIL import Image, ImageChops

from whatsapp import arte_compositor as arte

MARCA = {'colores': {'principal': '#1d4ed8', 'secundario': '#64748b', 'acento': '#f59e0b'}, 'logo': None}
TEXTOS = {'titulo': 'Feliz Navidad a nuestros clientes', 'subtitulo': 'Gracias por confiar', 'boton': 'Empieza'}


def foto():
    return Image.new('RGB', (900, 1100), (200, 40, 40))


class LimpiezaTest(SimpleTestCase):
    def test_libre_acepta_sombra_y_opacidad_validas(self):
        caja = {'x': 0.1, 'y': 0.1, 'w': 0.5, 'h': 0.2, 'alinear': 'left'}
        limpio = arte.libre_limpio({'titulo': {**caja, 'sombra': 'fuerte', 'opacidad': '55'},
                                    'subtitulo': {**caja, 'sombra': 'nada', 'opacidad': 'abc'},
                                    'precio': {**caja, 'sombra': 'sin', 'opacidad': 5},
                                    'boton': {**caja, 'sombra': 'fuerte', 'opacidad': 50}})
        self.assertEqual((limpio['titulo']['sombra'], limpio['titulo']['opacidad']), ('fuerte', 55))
        self.assertNotIn('sombra', limpio['subtitulo'])
        self.assertNotIn('opacidad', limpio['subtitulo'])
        self.assertEqual((limpio['precio']['sombra'], limpio['precio']['opacidad']), ('sin', arte.OPACIDAD_MINIMA))
        self.assertNotIn('sombra', limpio['boton'])
        self.assertNotIn('opacidad', arte.libre_limpio({'titulo': {**caja, 'opacidad': 100}})['titulo'])

    def test_la_franja_acepta_transparencia_acotada(self):
        self.assertEqual(arte.diseno_limpio({'franja_opacidad': '60'})['franja_opacidad'], 60)
        self.assertEqual(arte.diseno_limpio({'franja_opacidad': 1})['franja_opacidad'], arte.OPACIDAD_MINIMA_FRANJA)
        for valor in (100, 'x', None, float('nan'), True):
            self.assertNotIn('franja_opacidad', arte.diseno_limpio({'franja_opacidad': valor}))

    def test_color_de_placa_con_opacidad(self):
        self.assertEqual(arte.color_de_placa('negro', (1, 2, 3), 50)[1], 0.5)
        self.assertEqual(arte.color_de_placa('marca', (1, 2, 3)), ((1, 2, 3), 1.0))
        self.assertIsNone(arte.color_de_placa('sin', (1, 2, 3), 50))


class DibujoTest(SimpleTestCase):
    def test_la_franja_transparente_deja_ver_la_foto(self):
        diseno = arte.diseno_limpio({'posicion': 'abajo', 'fondo': 'franja'})
        solida, _info = arte.componer(foto(), TEXTOS, diseno, MARCA, 540, 675)
        diseno = arte.diseno_limpio({'posicion': 'abajo', 'fondo': 'franja', 'franja_opacidad': 50})
        clara, _info = arte.componer(foto(), TEXTOS, diseno, MARCA, 540, 675)
        punto = (8, 670)
        self.assertNotEqual(solida.getpixel(punto), clara.getpixel(punto))
        self.assertGreater(clara.getpixel(punto)[0], solida.getpixel(punto)[0])

    def test_la_sombra_se_elige_por_texto(self):
        def dibujar(sombra):
            caja = {'x': 0.08, 'y': 0.1, 'w': 0.84, 'h': 0.25, 'alinear': 'left', 'placa': 'sin'}
            if sombra:
                caja['sombra'] = sombra
            diseno = arte.diseno_limpio({'fondo': 'sin_velo', 'libre': {'titulo': caja}})
            return arte.componer_libre(foto(), {'titulo': TEXTOS['titulo']}, diseno, MARCA, 540, 675)[0]
        automatica, sin, suave, fuerte = dibujar(None), dibujar('sin'), dibujar('suave'), dibujar('fuerte')
        self.assertIsNotNone(ImageChops.difference(automatica, sin).getbbox())
        self.assertIsNotNone(ImageChops.difference(suave, fuerte).getbbox())
        self.assertIsNone(ImageChops.difference(automatica, dibujar('auto')).getbbox())
