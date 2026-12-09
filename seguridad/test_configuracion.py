"""Pruebas de Configuración del sitio por pestañas y de la pestaña Landing (seguridad/landing_config.py).

Sin base de datos ni `media/` real: cualquier intento de abrir la base hace fallar la prueba, las filas
de ParametroSistema viven en un diccionario y las fotos se escriben en un directorio temporal. Con el
Python del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest seguridad.test_configuracion -v
"""
import io
import json
import os
import re
import shutil
import tempfile
import unittest
from contextlib import contextmanager, nullcontext
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.backends.base.base import BaseDatabaseWrapper
from django.db.utils import OperationalError
from django.http import QueryDict
from django.template.loader import render_to_string
from django.test import RequestFactory, override_settings
from django.utils.datastructures import MultiValueDict
from PIL import Image

from public import view_landing
from seguridad import landing_config as lc
from seguridad import perfiles
from seguridad import view_configuracion as vc
from seguridad import view_configuracion_terminos as vt
from seguridad.html_seguro import sanear_html
from autenticacion.models import Usuario
from public import view_acerade, view_quienessomos, view_terminoscondiciones
from seguridad.forms import ConfiguracionForm, PESTANAS_CONFIGURACION
from seguridad.models import Configuracion

NOMBRE_GENERADO = re.compile(r'^landing/[a-z0-9]+(?:-[a-z0-9]+)*\.(?:webp|jpg|png)$')


def foto(ancho, alto, formato='JPEG', nombre=None, modo='RGB', color=(200, 120, 40), exif=None, mitades=False):
    imagen = Image.new(modo, (ancho, alto), color)
    if mitades:
        imagen.paste((0, 0, 255), (ancho // 2, 0, ancho, alto))
    salida = io.BytesIO()
    opciones = {'exif': exif} if exif is not None else {}
    imagen.save(salida, formato, **opciones)
    extension = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp', 'GIF': 'gif'}[formato]
    return SimpleUploadedFile(nombre or 'foto.{}'.format(extension), salida.getvalue())


class UsuarioFalso:
    def __init__(self, pk=1, superusuario=True, grupos=(), staff=True, activo=True, autenticado=True):
        self.pk = self.id = pk
        self.is_superuser = superusuario
        self.is_staff = staff
        self.is_active = activo
        self.is_authenticated = autenticado
        self._grupos = set(grupos)
        self.groups = self

    def filter(self, name=None):
        return mock.Mock(exists=mock.Mock(return_value=name in self._grupos))

    def all(self):
        return []


class SinBase(unittest.TestCase):
    """Base cortada, filas en memoria, transacción simulada y MEDIA_ROOT temporal."""

    def setUp(self):
        self.accesos_a_la_base = []

        def bloquear(conexion):
            self.accesos_a_la_base.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear))
        self.media = tempfile.mkdtemp(prefix='flujo_g_media_')
        self.addCleanup(shutil.rmtree, self.media, True)
        ajustes = override_settings(MEDIA_ROOT=self.media, MEDIA_URL='/media/')
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        self.assertEqual(os.path.realpath(default_storage.location), os.path.realpath(self.media))
        self.filas = {}
        self.pila = []
        self.parchear(mock.patch.object(lc, '_leer_valores', side_effect=lambda: dict(self.filas)))
        self.parchear(mock.patch.object(lc, '_leer_para_editar', side_effect=lambda clave: self.filas.get(clave)))
        self.parchear(mock.patch.object(lc, '_escribir', side_effect=self._escribir))
        self.parchear(mock.patch.object(lc, '_transaccion', side_effect=self._transaccion))
        self.parchear(mock.patch.object(lc, '_al_confirmar', side_effect=self._al_confirmar))

    def tearDown(self):
        self.assertEqual(self.accesos_a_la_base, [], 'Se intentó usar la base de datos')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def _escribir(self, clave, valor, request):
        self.assertIn(clave, lc.CLAVES)
        self.filas[clave] = json.dumps(valor, ensure_ascii=False)

    @contextmanager
    def _transaccion(self):
        respaldo = dict(self.filas)
        pendientes = []
        self.pila.append(pendientes)
        try:
            yield
        except Exception:
            self.pila.pop()
            self.filas.clear()
            self.filas.update(respaldo)
            raise
        self.pila.pop()
        for funcion in pendientes:
            funcion()

    def _al_confirmar(self, funcion):
        if self.pila:
            self.pila[-1].append(funcion)
        else:
            funcion()

    def fila(self, clave):
        return json.loads(self.filas[clave])

    def archivos(self):
        carpeta = os.path.join(self.media, 'landing')
        return sorted(os.listdir(carpeta)) if os.path.isdir(carpeta) else []

    def abrir(self, nombre):
        return Image.open(os.path.join(self.media, nombre))


class ProcesarFotoTest(SinBase):
    def test_jpeg_grande_genera_maestra_y_dos_webp_exactos(self):
        dato = lc.subir_imagen('portada', foto(2000, 2500), 'Equipo revisando chats', None)
        guardado = self.fila('landing_imagen_portada')
        for clave in ('maestra', 'grande', 'pequena'):
            self.assertRegex(guardado[clave], NOMBRE_GENERADO)
            self.assertTrue(os.path.exists(os.path.join(self.media, guardado[clave])))
        grande, pequena, maestra = self.abrir(guardado['grande']), self.abrir(guardado['pequena']), self.abrir(guardado['maestra'])
        self.assertEqual((grande.format, grande.size), ('WEBP', (1280, 1600)))
        self.assertEqual((pequena.format, pequena.size), ('WEBP', (640, 800)))
        self.assertEqual((maestra.format, maestra.size), ('JPEG', (2000, 2500)))
        self.assertEqual(guardado['alt'], 'Equipo revisando chats')
        self.assertEqual(dato['foto']['srcset'], '/media/{} 640w, /media/{} 1280w'.format(guardado['pequena'], guardado['grande']))
        self.assertEqual(len(self.archivos()), 3)

    def test_recorta_al_centro_y_no_agranda(self):
        lc.subir_imagen('portada', foto(2400, 1200, mitades=True, color=(255, 0, 0)), 'Alt', None)
        guardado = self.fila('landing_imagen_portada')
        self.assertEqual((guardado['ancho'], guardado['alto']), (960, 1200))
        self.assertEqual((guardado['ancho_pequeno'], guardado['alto_pequeno']), (640, 800))
        grande = self.abrir(guardado['grande']).convert('RGB')
        self.assertEqual(grande.size, (960, 1200))
        rojo, azul = grande.getpixel((100, 600)), grande.getpixel((860, 600))
        self.assertGreater(rojo[0], 200)
        self.assertLess(rojo[2], 60)
        self.assertGreater(azul[2], 200)
        self.assertLess(azul[0], 60)

    def test_foto_pequena_se_rechaza_con_sus_medidas(self):
        with self.assertRaises(lc.ErrorLanding) as error:
            lc.subir_imagen('portada', foto(600, 700), 'Alt', None)
        self.assertIn('560 × 700 px', str(error.exception))
        self.assertIn('640 × 800 px', str(error.exception))
        self.assertEqual(self.archivos(), [])
        self.assertEqual(self.filas, {})

    def test_svg_nunca_se_acepta(self):
        svg = SimpleUploadedFile('logo.svg', b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
        with self.assertRaisesRegex(lc.ErrorLanding, 'Formato no permitido'):
            lc.subir_imagen('portada', svg, 'Alt', None)
        self.assertEqual(self.archivos(), [])

    def test_texto_con_extension_jpg_no_es_imagen(self):
        with self.assertRaisesRegex(lc.ErrorLanding, 'no es una imagen válida'):
            lc.subir_imagen('portada', SimpleUploadedFile('foto.jpg', b'<html>hola</html>'), 'Alt', None)

    def test_jpeg_truncado_no_es_imagen(self):
        completo = foto(1400, 1750).read()
        with self.assertRaisesRegex(lc.ErrorLanding, 'no es una imagen válida'):
            lc.subir_imagen('portada', SimpleUploadedFile('foto.jpg', completo[:len(completo) // 2]), 'Alt', None)
        self.assertEqual(self.archivos(), [])

    def test_gif_con_extension_png_se_rechaza(self):
        with self.assertRaisesRegex(lc.ErrorLanding, 'Formato no permitido'):
            lc.subir_imagen('portada', foto(1400, 1750, formato='GIF', nombre='foto.png'), 'Alt', None)

    def test_png_con_extension_jpg_se_guarda_como_png(self):
        lc.subir_imagen('portada', foto(1400, 1750, formato='PNG', nombre='foto.jpg'), 'Alt', None)
        self.assertTrue(self.fila('landing_imagen_portada')['maestra'].endswith('-maestra.png'))

    def test_peso_maximo_antes_de_decodificar(self):
        grande = SimpleUploadedFile('foto.jpg', b'0' * (lc.LIMITE_BYTES + 1))
        with mock.patch('PIL.Image.open') as abrir:
            with self.assertRaisesRegex(lc.ErrorLanding, 'el máximo es 8 MB'):
                lc.subir_imagen('portada', grande, 'Alt', None)
        abrir.assert_not_called()

    def test_demasiados_megapixeles_no_se_decodifican(self):
        with self.assertRaisesRegex(lc.ErrorLanding, 'demasiado grande'):
            lc.subir_imagen('portada', foto(8000, 6000, formato='PNG', modo='1', color=0), 'Alt', None)
        self.assertEqual(self.archivos(), [])

    def test_png_con_transparencia(self):
        lc.subir_imagen('ejemplo_campana', foto(1300, 1000, formato='PNG', modo='RGBA', color=(0, 120, 150, 128)), 'Alt', None)
        guardado = self.fila('landing_imagen_ejemplo_campana')
        self.assertEqual(self.abrir(guardado['grande']).size, (1200, 900))
        self.assertEqual(self.abrir(guardado['pequena']).mode, 'RGBA')

    def test_endereza_por_exif_y_quita_metadatos(self):
        exif = Image.Exif()
        exif[0x0112] = 6
        exif[0x010F] = 'CamaraDePrueba'
        lc.subir_imagen('ejemplo_campana', foto(1000, 1400, exif=exif), 'Alt', None)
        guardado = self.fila('landing_imagen_ejemplo_campana')
        self.assertEqual((guardado['ancho'], guardado['alto']), (1200, 900))
        maestra = self.abrir(guardado['maestra'])
        self.assertEqual(maestra.size, (1400, 1000))
        self.assertNotIn(0x0112, maestra.getexif())
        self.assertNotIn(0x010F, maestra.getexif())

    def test_maestra_limitada_a_2560(self):
        lc.subir_imagen('portada', foto(3200, 4000), 'Alt', None)
        self.assertEqual(self.abrir(self.fila('landing_imagen_portada')['maestra']).size, (2048, 2560))

    def test_reemplazar_borra_la_foto_anterior_al_confirmar(self):
        lc.subir_imagen('portada', foto(1400, 1750), 'Primera', None)
        primeros = set(self.archivos())
        lc.subir_imagen('portada', foto(1500, 1875), 'Segunda', None)
        segundos = set(self.archivos())
        self.assertEqual(len(segundos), 3)
        self.assertFalse(primeros & segundos)
        self.assertEqual(self.fila('landing_imagen_portada')['alt'], 'Segunda')

    def test_si_falla_la_escritura_no_quedan_archivos(self):
        with mock.patch.object(lc, '_escribir', side_effect=RuntimeError('fallo de base')):
            with self.assertRaises(RuntimeError):
                lc.subir_imagen('portada', foto(1400, 1750), 'Alt', None)
        self.assertEqual(self.archivos(), [])

    def test_quitar_vuelve_a_la_ilustracion_y_borra_archivos(self):
        lc.subir_imagen('para_pauta', foto(1000, 1250), 'Especialista', None)
        dato = lc.quitar_imagen('para_pauta', None)
        self.assertIsNone(dato['foto'])
        self.assertEqual(self.archivos(), [])
        self.assertEqual(self.fila('landing_imagen_para_pauta'), {'alt': 'Especialista'})
        self.assertIsNone(lc.contexto_landing()['landing_imagenes']['para_pauta'])

    def test_quitar_sin_foto_avisa(self):
        with self.assertRaisesRegex(lc.ErrorLanding, 'ya no estaba publicada'):
            lc.quitar_imagen('portada', None)

    def test_hueco_desconocido_no_se_usa_como_ruta(self):
        for hueco in ('../../fastchatdj/settings', 'configuracion', '', None):
            with self.assertRaisesRegex(lc.ErrorLanding, 'no existe'):
                lc.subir_imagen(hueco, foto(1400, 1750), 'Alt', None)
        self.assertEqual(self.archivos(), [])

    def test_texto_alternativo_obligatorio_y_antes_de_procesar(self):
        with mock.patch.object(lc, 'procesar_imagen') as procesar:
            with self.assertRaises(lc.ErrorLanding) as error:
                lc.subir_imagen('portada', foto(1400, 1750), '   ', None)
        procesar.assert_not_called()
        self.assertIn('alt-portada', error.exception.campos)


class ContextoLandingTest(SinBase):
    def test_sin_datos_usa_lo_del_flujo_b(self):
        contexto = lc.contexto_landing()
        self.assertEqual(set(contexto['landing_imagenes']), {i['clave'] for i in lc.IMAGENES})
        self.assertTrue(all(v is None for v in contexto['landing_imagenes'].values()))
        self.assertEqual(contexto['landing_demo_url'], '')
        self.assertEqual(contexto['testimonios'], [])
        self.assertEqual(contexto['landing_canales']['tiktok'], {'estado': 'beta', 'etiqueta': 'Beta'})
        self.assertEqual(contexto['landing_canales']['linkedin'], {'estado': 'proximamente', 'etiqueta': 'Próximamente'})
        self.assertEqual(contexto['landing_canales']['whatsapp'], {'estado': 'disponible', 'etiqueta': ''})
        self.assertEqual(contexto['landing_canales']['youtube'], {'estado': 'proximamente', 'etiqueta': 'Próximamente'})

    def test_foto_publicada_llega_con_srcset_medidas_y_alt(self):
        lc.subir_imagen('ejemplo_reporte', foto(1600, 1200), 'Dos colegas', None)
        imagen = lc.contexto_landing()['landing_imagenes']['ejemplo_reporte']
        self.assertEqual((imagen['ancho'], imagen['alto']), (1200, 900))
        self.assertIn('600w', imagen['srcset'])
        self.assertEqual(imagen['alt'], 'Dos colegas')
        self.assertEqual(imagen['sizes'], lc.IMAGENES_POR_CLAVE['ejemplo_reporte']['sizes'])

    def test_archivo_borrado_del_disco_vuelve_a_la_ilustracion(self):
        lc.subir_imagen('portada', foto(1400, 1750), 'Alt', None)
        os.remove(os.path.join(self.media, self.fila('landing_imagen_portada')['grande']))
        self.assertIsNone(lc.contexto_landing()['landing_imagenes']['portada'])
        self.assertTrue(lc.datos_pestana()['grupos_imagenes'][0]['imagenes'][0]['archivo_perdido'])

    def test_json_roto_no_rompe_el_landing(self):
        self.filas.update({clave: '{roto' for clave in lc.CLAVES})
        contexto = lc.contexto_landing()
        self.assertEqual(contexto['landing_demo_url'], '')
        self.assertEqual(contexto['testimonios'], [])

    def test_base_caida_no_rompe_el_landing(self):
        with mock.patch.object(lc, '_leer_valores', side_effect=OperationalError('sin conexión')):
            with self.assertLogs('seguridad.landing_config', 'ERROR'):
                contexto = lc.contexto_landing()
        self.assertEqual(contexto['landing_demo_url'], '')
        self.assertIsNone(contexto['landing_imagenes']['portada'])

    def test_nombres_fuera_de_landing_se_ignoran_y_no_se_borran(self):
        otro = os.path.join(self.media, 'configuracion')
        os.makedirs(otro)
        with open(os.path.join(otro, 'logo.webp'), 'wb') as archivo:
            archivo.write(b'x')
        self.filas['landing_imagen_portada'] = json.dumps({
            'grande': 'configuracion/logo.webp', 'pequena': '../logo.webp', 'ancho': 10, 'alto': 10,
            'ancho_pequeno': 5, 'alto_pequeno': 5})
        self.assertIsNone(lc.contexto_landing()['landing_imagenes']['portada'])
        lc.borrar_archivos(['configuracion/logo.webp', '../logo.webp', 'landing/../configuracion/logo.webp'])
        self.assertTrue(os.path.exists(os.path.join(otro, 'logo.webp')))

    def test_enlace_guardado_peligroso_cae_al_defecto(self):
        self.filas[lc.CLAVE_DEMO] = json.dumps({'url': 'javascript:alert(1)'})
        self.assertEqual(lc.contexto_landing()['landing_demo_url'], '')

    def test_testimonios_solo_visibles_y_completos(self):
        self.filas[lc.CLAVE_TESTIMONIOS] = json.dumps([
            {'id': 'a' * 12, 'nombre': 'Ana', 'cargo': 'Gerente', 'empresa': 'Uno', 'texto': 'Muy útil', 'visible': True},
            {'id': 'b' * 12, 'nombre': 'Beto', 'texto': 'Oculto', 'visible': False},
            {'id': 'c' * 12, 'nombre': 'Caro', 'texto': '', 'visible': True},
            {'id': '../../x', 'nombre': 'Intruso', 'texto': 'Sin id válido', 'visible': True},
        ])
        self.assertEqual(lc.contexto_landing()['testimonios'], [
            {'texto': 'Muy útil', 'nombre': 'Ana', 'cargo': 'Gerente', 'empresa': 'Uno', 'foto': ''}])

    def test_estado_de_canal_invalido_usa_el_defecto(self):
        self.filas[lc.CLAVE_CANALES] = json.dumps({'tiktok': 'publicado', 'linkedin': 'disponible'})
        canales = lc.contexto_landing()['landing_canales']
        self.assertEqual(canales['tiktok']['estado'], 'beta')
        self.assertEqual(canales['linkedin'], {'estado': 'disponible', 'etiqueta': ''})


class EnlaceTest(unittest.TestCase):
    def test_acepta_los_esquemas_permitidos(self):
        casos = {
            'https://calendly.com/mensajeria/demo': 'https://calendly.com/mensajeria/demo',
            'http://ejemplo.com/demo': 'http://ejemplo.com/demo',
            'mailto:ventas@ejemplo.com': 'mailto:ventas@ejemplo.com',
            'mailto:ventas@ejemplo.com?subject=Demo': 'mailto:ventas@ejemplo.com?subject=Demo',
            'tel:+593-99-123-4567': 'tel:+593991234567',
            '/register/': '/register/',
            '/#cta': '/#cta',
            '#cta': '#cta',
            '  /register/  ': '/register/',
            '': '/defecto/',
        }
        for valor, esperado in casos.items():
            self.assertEqual(lc.validar_enlace(valor, '/defecto/'), esperado, valor)

    def test_rechaza_esquemas_y_rutas_peligrosas(self):
        for valor in ('javascript:alert(1)', 'JaVaScRiPt:alert(1)', ' javascript:alert(1)', 'data:text/html,hola',
                      'vbscript:msgbox', '//evil.com', '/\\evil.com', '\\\\evil.com', 'ftp://evil.com', 'https://',
                      'mailto:no-es-correo', 'tel:12', 'https://ok.com/a b', 'https://ok.com/\nx', '/ruta con espacio',
                      'evil.com', '#', 'x' * 301, 'https://ok.com/"x', "https://ok.com/'x", 'https://ok.com/<b>',
                      'tel:+593 99 123 4567', 'mailto:a@b.com?subject=Demo de', '/a`b'):
            with self.assertRaises(ValueError, msg=valor):
                lc.validar_enlace(valor, '/defecto/')


class GuardarLandingTest(SinBase):
    def post(self, datos):
        consulta = QueryDict(mutable=True)
        for clave, valor in datos.items():
            consulta[clave] = valor
        return consulta

    def test_guarda_demo_canales_y_texto_alternativo(self):
        lc.guardar_landing(self.post({
            'demo_url': 'https://calendly.com/demo', 'alt-portada': 'Nuevo texto',
            **{'canal-{}'.format(c): 'disponible' for c, _ in lc.CANALES},
        }), MultiValueDict(), None)
        contexto = lc.contexto_landing()
        self.assertEqual(contexto['landing_demo_url'], 'https://calendly.com/demo')
        self.assertEqual(contexto['landing_canales']['tiktok']['estado'], 'disponible')
        self.assertEqual(self.fila('landing_imagen_portada'), {'alt': 'Nuevo texto'})

    def test_alt_igual_al_de_flujo_b_no_crea_filas(self):
        lc.guardar_landing(self.post({'alt-{}'.format(i['clave']): i['alt'] for i in lc.IMAGENES}), MultiValueDict(), None)
        self.assertEqual(self.filas, {})

    def test_con_errores_no_guarda_nada(self):
        with self.assertRaises(lc.ErrorLanding) as error:
            lc.guardar_landing(self.post({
                'demo_url': 'javascript:alert(1)', 'canal-tiktok': 'publicado',
                'testimonios_orden': '1', 'testimonio-1-texto': 'Sin nombre',
            }), MultiValueDict(), None)
        self.assertEqual(set(error.exception.campos), {'demo_url', 'canal-tiktok', 'testimonio-1-nombre'})
        self.assertEqual(self.filas, {})

    def test_canales_que_no_llegan_conservan_su_estado(self):
        lc.guardar_landing(self.post({'canal-linkedin': 'beta'}), MultiValueDict(), None)
        self.assertEqual(self.fila(lc.CLAVE_CANALES), {
            'whatsapp': 'disponible', 'instagram': 'disponible', 'messenger': 'disponible',
            'tiktok': 'beta', 'linkedin': 'beta', 'youtube': 'proximamente', 'meta_ads': 'disponible'})

    def test_alt_vacio_con_foto_publicada_es_error(self):
        lc.subir_imagen('portada', foto(1400, 1750), 'Alt', None)
        with self.assertRaises(lc.ErrorLanding) as error:
            lc.guardar_landing(self.post({'alt-portada': '  '}), MultiValueDict(), None)
        self.assertIn('alt-portada', error.exception.campos)

    def test_testimonios_nuevos_en_orden_y_con_foto(self):
        archivos = MultiValueDict({'testimonio-101-foto': [foto(400, 300)]})
        lc.guardar_landing(self.post({
            'testimonios_orden': '102,101',
            'testimonio-101-nombre': 'Ana', 'testimonio-101-texto': 'Llegan más chats', 'testimonio-101-visible': 'on',
            'testimonio-102-nombre': 'Luis', 'testimonio-102-texto': 'Medimos cada anuncio', 'testimonio-102-visible': 'on',
            'testimonio-102-cargo': 'Pauta', 'testimonio-102-empresa': 'Agencia Uno',
        }), archivos, None)
        guardados = self.fila(lc.CLAVE_TESTIMONIOS)
        self.assertEqual([t['nombre'] for t in guardados], ['Luis', 'Ana'])
        self.assertTrue(all(re.fullmatch(r'[a-f0-9]{12}', t['id']) for t in guardados))
        self.assertEqual(self.abrir(guardados[1]['foto']['archivo']).size, (144, 144))
        visibles = lc.contexto_landing()['testimonios']
        self.assertTrue(visibles[1]['foto'].startswith('/media/landing/testimonio-'))

    def test_testimonio_existente_quita_su_foto_y_la_borra(self):
        lc.guardar_landing(self.post({'testimonios_orden': '1', 'testimonio-1-nombre': 'Ana', 'testimonio-1-texto': 'Hola'}),
                           MultiValueDict({'testimonio-1-foto': [foto(300, 300)]}), None)
        identificador = self.fila(lc.CLAVE_TESTIMONIOS)[0]['id']
        self.assertEqual(len(self.archivos()), 2)
        lc.guardar_landing(self.post({'testimonios_orden': '1', 'testimonio-1-id': identificador,
                                      'testimonio-1-nombre': 'Ana', 'testimonio-1-texto': 'Hola',
                                      'testimonio-1-quitar_foto': 'on'}), MultiValueDict(), None)
        guardado = self.fila(lc.CLAVE_TESTIMONIOS)[0]
        self.assertEqual(guardado['id'], identificador)
        self.assertIsNone(guardado['foto'])
        self.assertEqual(self.archivos(), [])

    def test_quitar_un_testimonio_borra_su_foto(self):
        lc.guardar_landing(self.post({'testimonios_orden': '1', 'testimonio-1-nombre': 'Ana', 'testimonio-1-texto': 'Hola'}),
                           MultiValueDict({'testimonio-1-foto': [foto(300, 300)]}), None)
        lc.guardar_landing(self.post({'testimonios_orden': ''}), MultiValueDict(), None)
        self.assertEqual(self.fila(lc.CLAVE_TESTIMONIOS), [])
        self.assertEqual(self.archivos(), [])

    def test_id_inventado_no_hereda_foto_ajena(self):
        lc.guardar_landing(self.post({'testimonios_orden': '1', 'testimonio-1-nombre': 'Ana', 'testimonio-1-texto': 'Hola'}),
                           MultiValueDict({'testimonio-1-foto': [foto(300, 300)]}), None)
        original = self.fila(lc.CLAVE_TESTIMONIOS)[0]
        lc.guardar_landing(self.post({
            'testimonios_orden': '1,2',
            'testimonio-1-id': original['id'], 'testimonio-1-nombre': 'Ana', 'testimonio-1-texto': 'Hola',
            'testimonio-2-id': '../' + original['foto']['archivo'], 'testimonio-2-nombre': 'Copia', 'testimonio-2-texto': 'x',
        }), MultiValueDict(), None)
        copia = self.fila(lc.CLAVE_TESTIMONIOS)[1]
        self.assertNotEqual(copia['id'], original['id'])
        self.assertIsNone(copia['foto'])

    def test_fila_vacia_se_ignora(self):
        lc.guardar_landing(self.post({'testimonios_orden': '7', 'testimonio-7-nombre': ' ', 'testimonio-7-texto': ''}),
                           MultiValueDict(), None)
        self.assertEqual(self.fila(lc.CLAVE_TESTIMONIOS), [])

    def test_maximo_de_testimonios(self):
        datos = {'testimonios_orden': ','.join(str(n) for n in range(1, 14))}
        for n in range(1, 14):
            datos.update({'testimonio-{}-nombre'.format(n): 'Nombre {}'.format(n), 'testimonio-{}-texto'.format(n): 'Texto'})
        with self.assertRaises(lc.ErrorLanding) as error:
            lc.guardar_landing(self.post(datos), MultiValueDict(), None)
        self.assertIn('testimonios', error.exception.campos)

    def test_foto_de_testimonio_invalida_marca_su_campo_y_no_deja_archivos(self):
        with self.assertRaises(lc.ErrorLanding) as error:
            lc.guardar_landing(self.post({'testimonios_orden': '3', 'testimonio-3-nombre': 'Ana', 'testimonio-3-texto': 'Hola'}),
                               MultiValueDict({'testimonio-3-foto': [SimpleUploadedFile('a.svg', b'<svg/>')]}), None)
        self.assertIn('testimonio-3-foto', error.exception.campos)
        self.assertEqual(self.archivos(), [])
        self.assertEqual(self.filas, {})


class FormularioPorPestanasTest(unittest.TestCase):
    def test_cada_campo_esta_en_una_sola_pestana(self):
        campos = set(ConfiguracionForm(instance=Configuracion(nombre_empresa='X')).fields)
        en_pestanas = [c for p in PESTANAS_CONFIGURACION for c in p['campos']]
        self.assertEqual(set(en_pestanas), campos)
        self.assertEqual(len(en_pestanas), len(set(en_pestanas)))

    def test_interruptores_nativos_y_etiquetas_en_espanol(self):
        form = ConfiguracionForm(instance=Configuracion(nombre_empresa='X'))
        interruptor = form.fields['canal_tiktok_activo'].widget.attrs
        self.assertEqual((interruptor['class'], interruptor['role']), ('form-check-input', 'switch'))
        for campo, nombre in (('canal_linkedin_activo', 'LinkedIn'), ('canal_youtube_activo', 'YouTube')):
            self.assertEqual(form.fields[campo].widget.attrs['role'], 'switch')
            self.assertEqual(form.fields[campo].label, nombre)
        self.assertNotIn('data-render', interruptor)
        self.assertEqual(form.fields['token_ia'].widget.attrs['class'], 'form-select')
        self.assertEqual(form.fields['nombre_empresa'].label, 'Nombre de la empresa')
        self.assertEqual(form.fields['telefono'].widget.attrs['aria-describedby'], 'id_telefono-ayuda')

    def test_formulario_de_pestana_solo_trae_sus_campos(self):
        for pestana in PESTANAS_CONFIGURACION:
            if pestana['campos']:
                form = vc.formulario_de(pestana)(instance=Configuracion(nombre_empresa='X'))
                self.assertEqual(list(form.fields), list(pestana['campos']))


class VistaConfiguracionTest(SinBase):
    def setUp(self):
        super().setUp()
        self.confi = Configuracion(pk=1, nombre_empresa='MensajerIA', alias='M', telefono='0990000000',
                                   email='hola@ejemplo.com', canal_whatsapp_qr_activo=True, canal_whatsapp_api_activo=True,
                                   canal_instagram_activo=True, canal_messenger_activo=True, canal_tiktok_activo=True,
                                   dias_nuevo=30, dias_cierre_higienico=3)
        objetos = mock.MagicMock()
        objetos.count.return_value = 1
        self.parchear(mock.patch.object(Configuracion, 'objects', objetos))
        self.parchear(mock.patch.object(Configuracion, 'get_instancia', return_value=self.confi))
        self.guardados = []
        self.parchear(mock.patch.object(Configuracion, 'save', autospec=True,
                                        side_effect=lambda instancia, **kw: self.guardados.append(kw)))
        self.parchear(mock.patch.object(vc, 'addData'))
        self.log = self.parchear(mock.patch.object(vc, 'log'))
        self.parchear(mock.patch.object(vc, 'salva_logs', side_effect=lambda *a: self.fail('salva_logs: {}'.format(a[-1]))))
        self.parchear(mock.patch.object(perfiles, 'rutas_administrativas', return_value=perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS))
        self.parchear(mock.patch.object(vc.transaction, 'atomic', side_effect=lambda *a, **k: nullcontext()))
        self.fabrica = RequestFactory(SERVER_NAME='127.0.0.1')

    def peticion(self, datos, usuario=None, perfil=perfiles.ADMINISTRATIVO):
        request = self.fabrica.post('/seguridad/configuracion/', data=datos)
        request.user = usuario or UsuarioFalso()
        request.session = {perfiles.CLAVE_SESION: perfil}
        return request

    def responder(self, datos, **kwargs):
        respuesta = vc.configuracion(self.peticion(datos, **kwargs))
        return respuesta, json.loads(respuesta.content)

    def test_puede_editar_solo_superusuario_en_perfil_administrativo(self):
        casos = (
            (UsuarioFalso(), perfiles.ADMINISTRATIVO, True),
            (UsuarioFalso(), perfiles.CLIENTE, False),
            (UsuarioFalso(superusuario=False, grupos=(perfiles.GRUPO_ADMINISTRACION,)), perfiles.ADMINISTRATIVO, False),
            (UsuarioFalso(autenticado=False), perfiles.ADMINISTRATIVO, False),
        )
        for usuario, perfil, esperado in casos:
            self.assertIs(vc.puede_editar_configuracion(self.peticion({}, usuario=usuario, perfil=perfil)), esperado)

    def test_perfil_cliente_no_llega_a_la_vista(self):
        with mock.patch.object(lc, 'guardar_landing') as guardar:
            respuesta, cuerpo = self.responder({'action': 'landing_guardar'}, perfil=perfiles.CLIENTE)
        self.assertEqual(respuesta.status_code, 403)
        guardar.assert_not_called()

    def test_administrador_sin_superusuario_no_guarda_ni_sube(self):
        usuario = UsuarioFalso(superusuario=False, grupos=(perfiles.GRUPO_ADMINISTRACION,))
        with mock.patch('core.funciones.GroupModulo'), mock.patch('core.funciones.Modulo'):
            for accion in ('change', 'landing_subir_imagen', 'landing_guardar', 'eliminar_logo'):
                respuesta, cuerpo = self.responder({'action': accion, 'pestana': 'general', 'nombre_empresa': 'Otra'},
                                                   usuario=usuario)
                self.assertEqual(respuesta.status_code, 403, accion)
                self.assertEqual(cuerpo['message'], vc.MENSAJE_SIN_PERMISO)
        self.assertEqual(self.guardados, [])
        self.assertEqual(self.filas, {})

    def test_guardar_una_pestana_solo_toca_sus_campos_y_no_recarga(self):
        respuesta, cuerpo = self.responder({'action': 'change', 'pestana': 'general', 'nombre_empresa': 'Nueva',
                                            'alias': 'N', 'titulo': '', 'descripcion': ''})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(cuerpo[0]['error'])
        self.assertNotIn('to', cuerpo[0])
        self.assertEqual(cuerpo[0]['message'], 'Guardaste los cambios de General.')
        self.assertIn('value="Nueva"', cuerpo[0]['html'])
        self.assertEqual(set(self.guardados[0]['update_fields']), {'nombre_empresa', 'alias', 'titulo', 'descripcion'})
        self.assertEqual((self.confi.telefono, self.confi.email), ('0990000000', 'hola@ejemplo.com'))

    def test_interruptor_apagado_solo_en_su_pestana(self):
        respuesta, cuerpo = self.responder({'action': 'change', 'pestana': 'canales', 'canal_whatsapp_qr_activo': 'on'})
        self.assertFalse(cuerpo[0]['error'])
        self.assertTrue(self.confi.canal_whatsapp_qr_activo)
        self.assertFalse(self.confi.canal_tiktok_activo)
        self.assertFalse(self.confi.canal_linkedin_activo)
        self.assertFalse(self.confi.canal_youtube_activo)
        self.assertTrue({'canal_linkedin_activo', 'canal_youtube_activo'} <= set(self.guardados[0]['update_fields']))
        self.assertNotIn('nombre_empresa', self.guardados[0]['update_fields'])

    def test_error_en_una_pestana_no_guarda_ni_redirige(self):
        respuesta, cuerpo = self.responder({'action': 'change', 'pestana': 'general', 'nombre_empresa': ''})
        self.assertTrue(cuerpo[0]['error'])
        self.assertIn('nombre_empresa', cuerpo[0]['form'][0])
        self.assertNotIn('to', cuerpo[0])
        self.assertEqual(self.guardados, [])

    def test_pestanas_sin_campos_no_se_guardan_con_change(self):
        for pestana in ('landing', 'legal'):
            respuesta, cuerpo = self.responder({'action': 'change', 'pestana': pestana})
            self.assertTrue(cuerpo[0]['error'])
        self.assertEqual(self.guardados, [])

    def test_guardar_landing_por_la_vista(self):
        respuesta, cuerpo = self.responder({'action': 'landing_guardar', 'demo_url': 'mailto:ventas@ejemplo.com',
                                            'testimonios_orden': ''})
        self.assertFalse(cuerpo['error'])
        self.assertIn('Todavía no hay testimonios', cuerpo['html_testimonios'])
        self.assertEqual(self.fila(lc.CLAVE_DEMO), {'tipo': 'enlace', 'url': 'mailto:ventas@ejemplo.com'})
        self.log.assert_called_once()

    def test_errores_del_landing_vuelven_por_campo(self):
        respuesta, cuerpo = self.responder({'action': 'landing_guardar', 'demo_url': 'javascript:alert(1)'})
        self.assertTrue(cuerpo['error'])
        self.assertEqual(list(cuerpo['form'][0]), ['demo_url'])
        self.assertEqual(self.filas, {})

    def test_subir_y_quitar_foto_por_la_vista(self):
        respuesta, cuerpo = self.responder({'action': 'landing_subir_imagen', 'clave': 'portada',
                                            'alt': 'Equipo <b>feliz</b>', 'foto': foto(1400, 1750)})
        self.assertFalse(cuerpo['error'], cuerpo)
        self.assertIn('Foto propia', cuerpo['html'])
        self.assertIn('src="/media/landing/portada-', cuerpo['html'])
        self.assertIn('Equipo &lt;b&gt;feliz&lt;/b&gt;', cuerpo['html'])
        respuesta, cuerpo = self.responder({'action': 'landing_quitar_imagen', 'clave': 'portada'})
        self.assertFalse(cuerpo['error'])
        self.assertIn('Sin foto propia', cuerpo['html'])
        self.assertEqual(self.archivos(), [])

    def test_tika_con_url_ajena_solo_para_quien_edita(self):
        usuario = UsuarioFalso(superusuario=False, grupos=(perfiles.GRUPO_ADMINISTRACION,))
        self.confi.tika_activo = False
        with mock.patch('core.funciones.GroupModulo'), mock.patch('core.funciones.Modulo'), \
                mock.patch('agents_ai.rag.tika_client.ping_tika') as sondear:
            respuesta, cuerpo = self.responder({'action': 'estado_tika', 'url': 'http://127.0.0.1:6379'}, usuario=usuario)
        sondear.assert_not_called()
        self.assertFalse(cuerpo['estado']['activo'])

    def test_change_sin_pestana_o_desconocida_responde_400(self):
        svg = SimpleUploadedFile('fondo.svg', b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        for pestana in (None, 'otra'):
            datos = {'action': 'change', 'nombre_empresa': 'X', 'dias_nuevo': '30', 'dias_cierre_higienico': '3',
                     'fondo_perfil': svg}
            if pestana:
                datos['pestana'] = pestana
            respuesta, cuerpo = self.responder(datos)
            self.assertEqual(respuesta.status_code, 400)
            self.assertIn('pestaña', cuerpo['message'])
        self.assertEqual(self.guardados, [])
        self.assertTrue(self.confi.canal_tiktok_activo)


class ParcialImagenTest(unittest.TestCase):
    imagen = {'src': '/media/landing/portada-ab-1280.webp', 'srcset': '/media/landing/portada-ab-640.webp 640w, '
              '/media/landing/portada-ab-1280.webp 1280w', 'ancho': 1280, 'alto': 1600,
              'alt': 'Equipo "feliz" <script>', 'sizes': '90vw'}

    def pintar(self, **contexto):
        return render_to_string('public/landing/_imagen.html', contexto).strip()

    def test_con_foto_pinta_img_completa_y_escapada(self):
        html = self.pintar(imagen=self.imagen, prioridad=True, ilustracion='public/landing/ilustraciones/portada.html')
        self.assertTrue(html.startswith('<img '))
        for parte in ('srcset="/media/landing/portada-ab-640.webp 640w, /media/landing/portada-ab-1280.webp 1280w"',
                      'width="1280"', 'height="1600"', 'sizes="90vw"', 'fetchpriority="high"', 'decoding="async"',
                      'alt="Equipo &quot;feliz&quot; &lt;script&gt;"'):
            self.assertIn(parte, html)
        self.assertNotIn('loading="lazy"', html)
        self.assertNotIn('<svg', html)

    def test_sizes_del_flujo_b_manda_y_sin_prioridad_es_diferida(self):
        html = self.pintar(imagen=self.imagen, sizes='(min-width: 992px) 40vw, 90vw')
        self.assertIn('sizes="(min-width: 992px) 40vw, 90vw"', html)
        self.assertIn('loading="lazy"', html)

    def test_sin_foto_pinta_la_ilustracion(self):
        html = self.pintar(imagen=None, ilustracion='public/landing/ilustraciones/portada.html')
        self.assertTrue(html.startswith('<svg'))
        self.assertNotIn('<img', html)

    def test_sin_foto_ni_ilustracion_no_pinta_nada(self):
        self.assertEqual(self.pintar(imagen={}), '')


class VistaPublicaTest(SinBase):
    def test_landing_recibe_el_contexto(self):
        with mock.patch.object(view_landing, 'addData'), mock.patch.object(view_landing, 'render') as pintar:
            request = RequestFactory().get('/')
            request.user = UsuarioFalso(autenticado=False)
            view_landing.home_view(request)
        datos = pintar.call_args[0][2]
        for clave in ('landing_imagenes', 'landing_demo_url', 'landing_whatsapp', 'testimonios', 'landing_canales'):
            self.assertIn(clave, datos)

    def test_con_sesion_se_ve_el_panel_salvo_vista_landing(self):
        with mock.patch.object(view_landing, 'index', return_value='panel'), \
                mock.patch.object(view_landing, 'landing_view', return_value='landing'):
            for ruta, esperado in (('/', 'panel'), ('/?vista=landing', 'landing'), ('/?vista=otra', 'panel')):
                request = RequestFactory().get(ruta)
                request.user = UsuarioFalso()
                self.assertEqual(view_landing.home_view(request), esperado, ruta)


class TelefonoYDemoTest(SinBase):
    def test_normaliza_numeros_de_ecuador(self):
        casos = {'0991234567': '0991234567', '+593 99 123 4567': '0991234567', '593991234567': '0991234567',
                 '(099) 123-4567': '0991234567', '991234567': '0991234567', '02 234 5678': '022345678',
                 '5930991234567': '0991234567', '': '', None: ''}
        for valor, esperado in casos.items():
            self.assertEqual(lc.normalizar_telefono(valor), esperado, valor)
        for valor in ('099 abc 4567', '+1 555 123 4567', '12345', 'tel:0991234567'):
            with self.assertRaises(ValueError, msg=valor):
                lc.normalizar_telefono(valor)

    def test_whatsapp_listo_para_wa_me_aunque_el_dato_sea_viejo(self):
        self.assertEqual(lc.whatsapp_de('0991234567'), '593991234567')
        self.assertEqual(lc.whatsapp_de('no es un numero'), '')
        contexto = lc.contexto_landing(Configuracion(nombre_empresa='X', telefono='099 123 4567'))
        self.assertEqual(contexto['landing_whatsapp'], '593991234567')
        self.assertEqual(lc.contexto_landing()['landing_whatsapp'], '')

    def test_destinos_del_boton_de_demo(self):
        confi = Configuracion(nombre_empresa='X', telefono='0991234567', email='ventas@ejemplo.com')
        esperado = {
            '': '',
            'whatsapp': 'https://wa.me/593991234567?text=Hola%2C%20quiero%20una%20demo%20de%20MensajerIA',
            'correo': 'mailto:ventas@ejemplo.com?subject=Demo%20de%20MensajerIA',
            'enlace': 'https://calendly.com/demo',
        }
        for tipo, url in esperado.items():
            lc.guardar_landing(self._post(tipo), MultiValueDict(), None, confi)
            self.assertEqual(lc.contexto_landing(confi)['landing_demo_url'], url, tipo)

    def _post(self, tipo):
        consulta = QueryDict(mutable=True)
        consulta['demo_tipo'] = tipo
        consulta['demo_url'] = 'https://calendly.com/demo' if tipo == 'enlace' else ''
        return consulta

    def test_destino_sin_dato_de_contacto_es_error(self):
        sin_contacto = Configuracion(nombre_empresa='X', telefono='', email='')
        for tipo, campo in (('whatsapp', 'demo_tipo'), ('correo', 'demo_tipo'), ('enlace', 'demo_url'), ('otro', 'demo_tipo')):
            with self.assertRaises(lc.ErrorLanding) as error:
                lc.guardar_landing(self._post(tipo) if tipo != 'enlace' else QueryDict('demo_tipo=enlace&demo_url='),
                                   MultiValueDict(), None, sin_contacto)
            self.assertIn(campo, error.exception.campos, tipo)
        self.assertEqual(self.filas, {})

    def test_whatsapp_sin_telefono_en_el_landing_cae_a_crear_cuenta(self):
        self.filas[lc.CLAVE_DEMO] = json.dumps({'tipo': 'whatsapp', 'url': ''})
        self.assertEqual(lc.contexto_landing(Configuracion(nombre_empresa='X', telefono=''))['landing_demo_url'], '')


class SaneadoLegalTest(unittest.TestCase):
    def test_quita_lo_peligroso_y_conserva_el_texto(self):
        sucio = ('<h2 onclick="x()">Uso</h2><p style="color:red">Texto <strong>legal</strong></p>'
                 '<script>alert(1)</script><img src=x onerror=alert(2)><iframe src="https://evil.com"></iframe>'
                 '<a href="javascript:alert(3)">mal</a><a href="https://ejemplo.com/privacidad">bien</a>'
                 '<form action="/x"><input name="clave"></form><ul><li>uno</li></ul>')
        limpio = sanear_html(sucio)
        for prohibido in ('<script', 'alert(1)', 'onerror', 'onclick', '<iframe', 'javascript:', 'style=', '<form',
                          '<input', '<img'):
            self.assertNotIn(prohibido, limpio)
        for permitido in ('<h2>Uso</h2>', '<strong>legal</strong>', '<ul><li>uno</li></ul>',
                          'href="https://ejemplo.com/privacidad"', 'rel="noopener noreferrer nofollow"'):
            self.assertIn(permitido, limpio)

    def test_vacio(self):
        self.assertEqual(sanear_html(None), '')
        self.assertEqual(sanear_html(''), '')


class TerminosTest(SinBase):
    def setUp(self):
        super().setUp()
        self.confi = Configuracion(pk=1, nombre_empresa='MensajerIA', terminosycondiciones='<p>Viejo</p>')
        objetos = mock.MagicMock()
        objetos.count.return_value = 1
        self.parchear(mock.patch.object(Configuracion, 'objects', objetos))
        self.parchear(mock.patch.object(Configuracion, 'get_instancia', return_value=self.confi))
        self.guardados = []
        self.parchear(mock.patch.object(Configuracion, 'save', autospec=True,
                                        side_effect=lambda instancia, *a, **kw: self.guardados.append(instancia.terminosycondiciones)))
        for modulo in (vt, vc):
            self.parchear(mock.patch.object(modulo, 'addData'))
        self.parchear(mock.patch.object(vt, 'log'))
        self.parchear(mock.patch.object(vt, 'salva_logs', side_effect=lambda *a: self.fail('salva_logs: {}'.format(a[-1]))))
        self.parchear(mock.patch.object(perfiles, 'rutas_administrativas', return_value=perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS))
        self.parchear(mock.patch.object(vt.transaction, 'atomic', side_effect=lambda *a, **k: nullcontext()))

    def enviar(self, usuario, texto):
        request = RequestFactory(SERVER_NAME='127.0.0.1').post('/seguridad/terminosycondiciones/',
                                                               data={'action': 'change', 'terminosycondiciones': texto})
        request.user = usuario
        request.session = {perfiles.CLAVE_SESION: perfiles.ADMINISTRATIVO}
        request._messages = mock.MagicMock()
        return vt.confiTerminos(request)

    def test_solo_superusuario_edita_el_texto_legal(self):
        usuario = UsuarioFalso(superusuario=False, grupos=(perfiles.GRUPO_ADMINISTRACION,))
        with mock.patch('core.funciones.GroupModulo'), mock.patch('core.funciones.Modulo'):
            respuesta = self.enviar(usuario, '<p>Nuevo</p>')
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.guardados, [])
        self.assertNotIn(lc.CLAVE_LEGAL, self.filas)

    def test_guarda_saneado_y_registra_la_fecha(self):
        respuesta = self.enviar(Usuario(pk=1, is_superuser=True, is_staff=True, is_active=True),
                                '<p>Nuevo</p><script>alert(1)</script><a href="javascript:x()">x</a>')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(self.guardados)
        self.assertNotIn('script', self.guardados[-1])
        self.assertNotIn('javascript:', self.guardados[-1])
        self.assertIn('<p>Nuevo</p>', self.guardados[-1])
        self.assertEqual(lc.fecha_legal().isoformat(), json.loads(self.filas[lc.CLAVE_LEGAL])['fecha'])

    def test_sin_cambios_no_mueve_la_fecha(self):
        self.enviar(Usuario(pk=1, is_superuser=True, is_staff=True, is_active=True), '<p>Viejo</p>')
        self.assertNotIn(lc.CLAVE_LEGAL, self.filas)


class PaginasPublicasTest(SinBase):
    def pintar(self, modulo, vista, ruta, confi):
        def agregar(request, data):
            data['confi'] = confi
        with mock.patch.object(modulo, 'addData', side_effect=agregar), mock.patch.object(modulo, 'render') as render:
            request = RequestFactory().get(ruta)
            request.user = UsuarioFalso(autenticado=False)
            vista(request)
        return render.call_args[0][2]

    def test_terminos_se_sanean_al_mostrar_y_usan_la_fecha_guardada(self):
        self.filas[lc.CLAVE_LEGAL] = json.dumps({'fecha': '2026-11-20'})
        confi = Configuracion(nombre_empresa='X', terminosycondiciones='<p>Hola</p><script>alert(1)</script>')
        datos = self.pintar(view_terminoscondiciones, view_terminoscondiciones.terminosycondiciones,
                            '/terminosycondiciones/', confi)
        self.assertEqual(datos['confi'].terminosycondiciones, '<p>Hola</p>')
        self.assertEqual(datos['fecha'].isoformat(), '2026-11-20')
        self.assertIn('landing_demo_url', datos)

    def test_privacidad_usa_su_propio_texto_y_su_fecha(self):
        self.filas[lc.CLAVE_LEGAL] = json.dumps({'fecha': '2026-11-20'})
        confi = Configuracion(nombre_empresa='X', terminosycondiciones='<p>Hola</p>')
        datos = self.pintar(view_terminoscondiciones, view_terminoscondiciones.terminosycondiciones, '/privacidad/', confi)
        self.assertTrue(datos['es_privacidad'])
        self.assertEqual(datos['privacidad_propia'], '')
        self.assertEqual(datos['fecha'], view_terminoscondiciones.FECHA_PRIVACIDAD_DEFECTO)
        self.filas[lc.CLAVE_PRIVACIDAD] = json.dumps({'html': '<p>Propia</p><script>x</script>', 'fecha': '2026-12-05'})
        datos = self.pintar(view_terminoscondiciones, view_terminoscondiciones.terminosycondiciones, '/privacidad/', confi)
        self.assertEqual(datos['privacidad_propia'], '<p>Propia</p>')
        self.assertEqual(datos['fecha'].isoformat(), '2026-12-05')

    def test_acerca_de_y_quienes_somos_reciben_whatsapp_y_demo(self):
        confi = Configuracion(nombre_empresa='X', telefono='0991234567')
        for modulo, vista, ruta in ((view_acerade, view_acerade.acercade, '/acercade/'),
                                    (view_quienessomos, view_quienessomos.quienessomos, '/quienes-somos/')):
            datos = self.pintar(modulo, vista, ruta, confi)
            self.assertEqual(datos['landing_whatsapp'], '593991234567')
            self.assertEqual(datos['landing_demo_url'], '')

    def test_contacto_normaliza_el_telefono_al_guardar(self):
        form = vc.formulario_de(next(p for p in PESTANAS_CONFIGURACION if p['id'] == 'contacto'))(
            data={'telefono': '+593 99 123 4567'}, instance=Configuracion(nombre_empresa='X'))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.instance.telefono, '0991234567')
        form = vc.formulario_de(next(p for p in PESTANAS_CONFIGURACION if p['id'] == 'contacto'))(
            data={'telefono': '099-abc'}, instance=Configuracion(nombre_empresa='X'))
        self.assertFalse(form.is_valid())
        self.assertIn('Ecuador', form.errors['telefono'][0])


def imagen_sitio(formato, nombre, tamano=(64, 64)):
    salida = io.BytesIO()
    Image.new('RGBA' if formato in ('PNG', 'ICO', 'WEBP') else 'RGB', tamano, (0, 123, 153, 255)).save(salida, formato)
    return SimpleUploadedFile(nombre, salida.getvalue())


class ImagenesDelSitioTest(unittest.TestCase):
    marca = next(p for p in PESTANAS_CONFIGURACION if p['id'] == 'marca')

    def formulario(self, archivos, instancia=None):
        return vc.formulario_de(self.marca)(data={}, files=MultiValueDict({k: [v] for k, v in archivos.items()}),
                                            instance=instancia or Configuracion(nombre_empresa='X'))

    def test_acepta_png_jpg_webp_e_ico_por_contenido(self):
        for archivo in (imagen_sitio('PNG', 'logo.png'), imagen_sitio('JPEG', 'logo.jpg'), imagen_sitio('JPEG', 'logo.JPEG'),
                        imagen_sitio('WEBP', 'logo.webp'), imagen_sitio('ICO', 'favicon.ico')):
            form = self.formulario({'logo_sistema': archivo, 'ico': imagen_sitio('ICO', 'favicon.ico')})
            self.assertTrue(form.is_valid(), (archivo.name, form.errors))

    def test_rechaza_svg_por_extension_y_disfrazado(self):
        svg = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>'
        casos = {'logo.svg': 'No se aceptan archivos SVG', 'logo.SVG': 'No se aceptan archivos SVG',
                 'logo.png': 'es un SVG o un documento de texto', 'favicon.ico': 'es un SVG o un documento de texto'}
        for nombre, mensaje in casos.items():
            for campo in ('logo_sistema', 'logo_sistema_white', 'ico', 'fondoprincipal', 'imagenprincipal', 'imagen_landing'):
                form = self.formulario({campo: SimpleUploadedFile(nombre, svg)})
                self.assertFalse(form.is_valid(), (nombre, campo))
                self.assertIn(mensaje, form.errors[campo][0], (nombre, campo))

    def test_rechaza_extension_que_no_coincide_y_archivos_falsos(self):
        form = self.formulario({'logo_sistema': imagen_sitio('JPEG', 'logo.png')})
        self.assertIn('dice .png pero es un JPG', form.errors['logo_sistema'][0])
        form = self.formulario({'ico': SimpleUploadedFile('favicon.ico', b'\x00\x00\x01\x00' + b'basura' * 4)})
        self.assertIn('dañado', form.errors['ico'][0])
        form = self.formulario({'logo_sistema': imagen_sitio('GIF', 'logo.gif')})
        self.assertIn('Formato no permitido', form.errors['logo_sistema'][0])

    def test_peso_maximo(self):
        grande = SimpleUploadedFile('logo.png', b'\x89PNG\r\n\x1a\n' + b'0' * (2 * 1024 * 1024))
        self.assertIn('el máximo es 2 MB', self.formulario({'logo_sistema': grande}).errors['logo_sistema'][0])

    def test_lo_ya_subido_no_se_toca(self):
        instancia = Configuracion(nombre_empresa='X')
        instancia.logo_sistema.name = 'configuracion/logo-viejo.svg'
        form = self.formulario({}, instancia)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.instance.logo_sistema.name, 'configuracion/logo-viejo.svg')

    def test_el_selector_de_archivos_no_ofrece_svg(self):
        aceptados = self.formulario({}).fields['logo_sistema'].widget.attrs['accept']
        self.assertNotIn('svg', aceptados)
        self.assertIn('.webp', aceptados)



class RevisionTest(SinBase):
    def test_json_con_forma_inesperada_no_tumba_nada(self):
        self.filas.update({lc.CLAVE_CANALES: json.dumps({'whatsapp': [], 'tiktok': {'a': 1}}),
                           lc.CLAVE_DEMO: json.dumps({'tipo': [], 'url': {'x': 1}}),
                           lc.CLAVE_TESTIMONIOS: json.dumps([{'id': 'a' * 12, 'nombre': ['x'], 'texto': {'y': 1}, 'visible': True}]),
                           lc.clave_imagen('portada'): json.dumps({'grande': ['x'], 'alt': ['y'], 'origen': [1]})})
        datos = lc.datos_pestana()
        self.assertEqual(datos['demo_tipo'], '')
        self.assertEqual({c['clave']: c['estado'] for c in datos['canales']}['whatsapp'], 'disponible')
        contexto = lc.contexto_landing()
        self.assertEqual(contexto['landing_canales']['tiktok']['estado'], 'beta')
        self.assertEqual(contexto['landing_demo_url'], '')

    def test_saneado_conserva_clases_code_y_pre(self):
        limpio = sanear_html('<div class="container mb-3"><h2 class="titulo"><i class="fas fa-shield-alt"></i> Datos</h2>'
                             '<p class="text-muted" style="color:red" onclick="x()">Texto</p>'
                             '<pre class="bloque"><code>pip install</code></pre>'
                             '<span class="ok mal{} &quot;x">y</span><b class="">z</b></div>')
        for permitido in ('<div class="container mb-3">', '<i class="fas fa-shield-alt"></i>', '<p class="text-muted">',
                          '<pre class="bloque"><code>pip install</code></pre>', '<span class="ok">', '<b>z</b>'):
            self.assertIn(permitido, limpio)
        for prohibido in ('style=', 'onclick', 'mal{}', '&quot;x'):
            self.assertNotIn(prohibido, limpio)

    def test_imagen_del_sitio_con_demasiados_pixeles(self):
        salida = io.BytesIO()
        Image.new('1', (8000, 6000), 0).save(salida, 'PNG')
        form = vc.formulario_de(next(p for p in PESTANAS_CONFIGURACION if p['id'] == 'marca'))(
            data={}, files=MultiValueDict({'logo_sistema': [SimpleUploadedFile('logo.png', salida.getvalue())]}),
            instance=Configuracion(nombre_empresa='X'))
        self.assertIn('demasiado grande', form.errors['logo_sistema'][0])

    def test_contacto_se_guarda_si_el_telefono_viejo_no_cambia(self):
        contacto = next(p for p in PESTANAS_CONFIGURACION if p['id'] == 'contacto')
        instancia = Configuracion(nombre_empresa='X', telefono='+1 555 123 4567', email='viejo@ejemplo.com')
        form = vc.formulario_de(contacto)(data={'telefono': '+1 555 123 4567', 'email': 'nuevo@ejemplo.com'}, instance=instancia)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.instance.telefono, '+1 555 123 4567')
        self.assertEqual(lc.whatsapp_de('0991234567'), '593991234567')

    def test_fotos_de_fabrica_vista_previa_carga_idempotente_y_revertir(self):
        vista = lc.cargar_fotos_de_fabrica()
        self.assertEqual([a for _, a, _ in vista], ['cargar'] * 9)
        self.assertEqual(self.filas, {})
        lc.subir_imagen('para_pauta', foto(1000, 1250), 'Subida por el admin', None)
        cargadas = lc.cargar_fotos_de_fabrica(aplicar=True)
        self.assertEqual(sum(1 for _, a, _ in cargadas if a == 'cargar'), 8)
        portada = self.fila(lc.clave_imagen('portada'))
        self.assertEqual((portada['origen'], portada['ancho'], portada['alto']), ('fabrica', 1280, 1600))
        self.assertEqual(portada['alt'], lc.IMAGENES_POR_CLAVE['portada']['alt'])
        self.assertEqual(lc.datos_pestana()['grupos_imagenes'][0]['imagenes'][0]['origen'], 'fabrica')
        self.assertEqual(sum(1 for _, a, _ in lc.cargar_fotos_de_fabrica(aplicar=True) if a == 'cargar'), 0)
        revertidas = lc.cargar_fotos_de_fabrica(aplicar=True, revertir=True)
        self.assertEqual(sum(1 for _, a, _ in revertidas if a == 'quitar'), 8)
        self.assertEqual(self.fila(lc.clave_imagen('para_pauta'))['alt'], 'Subida por el admin')
        self.assertEqual(len(self.archivos()), 3)
