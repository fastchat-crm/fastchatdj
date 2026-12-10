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

CREAR = '/publicaciones/planificador/crear/'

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

    def test_la_pantalla_trae_ajusta_tu_arte(self):
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        for marca in ('data-ci-vista="arte"', 'Ajusta tu arte', 'Me gusta, elegir redes', 'Mostrar márgenes y zonas seguras',
                      'Posición del texto', 'Color de la marca', 'Fondo del texto', 'Copy del post', 'Otro copy',
                      'Otra versión', 'Subir mía', 'Acercar', 'data-ci-subir', 'El texto se ve'):
            self.assertIn(marca, html)
        self.assertNotIn('style=', html.split('data-ci-vista="arte"', 1)[1].split('</section>', 1)[0])
