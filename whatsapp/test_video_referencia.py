"""Pruebas de Seedance con videos de referencia: «Cambiar este video con IA» (reemplaza el camino viejo con una clave de Magnific) y
«Copiar el movimiento de un video». Cuerpo de la API, normalización con ffmpeg real sobre clips diminutos, pedido, cobro con los
segundos de la referencia, limpieza del temporal y negativas. Magnific siempre simulado: ninguna llamada real ni gasto.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_video_referencia
"""
import json
import os
import subprocess
import tempfile
import shutil
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import SimpleTestCase, override_settings

from agents_ai.providers import magnific
from crm.models import ConsumoTokenIA
from whatsapp import cambio_video_ia, edicion_video as ev, video_referencia
from whatsapp.crear_con_ia import ErrorIA
from whatsapp.models import BorradorCrearIA
from whatsapp.test_edicion_video import clip, sembrar
from whatsapp.test_planificador_ia_imagen import MEDIOS
from whatsapp.test_video_producto import ConClaveDeMagnific, FalsoSeedance, MP4, jpeg, setUpModule, tearDownModule  # noqa: F401

PUBLICA = 'https://prueba.example'


class CuerpoTest(SimpleTestCase):
    FOTO = b'\xff\xd8foto'
    URL = 'https://prueba.example/media/video_ref_tmp/abc/ref.mp4'

    def test_el_cuerpo_lleva_los_videos_de_referencia_con_o_sin_fotos(self):
        solo = magnific.cuerpo_seedance('copia @Video1', [], 5, '9:16', None, False, [self.URL])
        self.assertEqual(solo['reference_videos'], [self.URL])
        for campo in ('reference_images', 'camera_fixed', 'camera_motion', 'image'):
            self.assertNotIn(campo, solo)
        mixto = magnific.cuerpo_seedance('copia @Video1', [self.FOTO], 10, '1:1', None, True, [self.URL])
        self.assertEqual((len(mixto['reference_images']), mixto['reference_videos'], mixto['no_music']), (1, [self.URL], True))
        fija = magnific.cuerpo_seedance('v', [self.FOTO], 5, '1:1', '')
        self.assertTrue(fija['camera_fixed'])
        self.assertNotIn('reference_videos', fija)

    def test_rechaza_referencias_que_la_api_no_admite(self):
        for malo in (('v', [], 5, '9:16', None, False, []), ('v', [], 5, '9:16', None, False, ['http://x.example/a.mp4']),
                     ('v', [], 5, '9:16', None, False, ['https://a.example/1.mp4'] * 3), ('v', [], 5, '9:16', None, False, ['no es url'])):
            with self.assertRaises(magnific.ErrorMagnific, msg=str(malo[-1])):
                magnific.cuerpo_seedance(*malo)


class NormalizarTest(SimpleTestCase):
    def test_las_medidas_cumplen_pixeles_y_relacion_de_la_api(self):
        for ancho, alto in ((320, 240), (1080, 1920), (3000, 500), (200, 2000), (1920, 1080), (540, 960)):
            w, h = video_referencia.medidas_objetivo(ancho, alto)
            self.assertEqual((w % 2, h % 2), (0, 0))
            self.assertTrue(409600 <= w * h <= 8295044, (ancho, alto, w, h))
            self.assertTrue(0.4 <= w / h <= 2.5, (ancho, alto, w, h))
        self.assertEqual(video_referencia.proporcion_de(1080, 1920), '9:16')
        self.assertEqual(video_referencia.proporcion_de(1920, 1080), '16:9')
        self.assertEqual(video_referencia.proporcion_de(1000, 1000), '1:1')
        self.assertEqual(video_referencia.proporcion_de(800, 1000), '4:5')

    def test_preparar_recorta_normaliza_y_deja_una_url_publica_no_enumerable(self):
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        origen = clip(os.path.join(carpeta, 'o.mp4'), segundos=6, audio=True)
        with override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION=PUBLICA):
            ruta, url, segundos, ancho, alto = video_referencia.preparar(origen, desde=1, segundos=4)
            self.assertEqual(video_referencia.comando('a', 'b', 0, 5, 540, 960)[:6], ['timeout', '-k', '10', '180', 'nice', '-n'])
            self.assertIn('-threads', video_referencia.comando('a', 'b', 0, 5, 540, 960))
            self.assertRegex(ruta, r'^video_ref_tmp/[0-9a-f]{32}/ref\.mp4$')
            self.assertTrue(url.startswith(PUBLICA + '/') and url.endswith('/ref.mp4'))
            medidas = ev.sondear_clip(default_storage.path(ruta))
            self.assertEqual(segundos, 4)
            self.assertAlmostEqual(medidas['duracion'], 4, delta=0.4)
            self.assertFalse(medidas['audio'])
            self.assertGreaterEqual(medidas['ancho'] * medidas['alto'], 409600)
            video_referencia.borrar_temporal(ruta)
            self.assertFalse(default_storage.exists(ruta))
            corto = clip(os.path.join(carpeta, 'c.mp4'), segundos=1)
            with self.assertRaises(ErrorIA):
                video_referencia.preparar(corto)
            falso = os.path.join(carpeta, 'f.mp4')
            with open(falso, 'wb') as archivo:
                archivo.write(b'no es video')
            with self.assertRaises(ErrorIA):
                video_referencia.preparar(falso)
        with override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION=''), self.assertRaises(ErrorIA) as sin:
            video_referencia.preparar(origen)
        self.assertEqual(str(sin.exception), video_referencia.TEXTO_SIN_URL)

    def test_el_texto_de_copiar_llega_con_sus_marcas_para_que_la_pantalla_lo_complete(self):
        with override_settings(BASE_URL_PRODUCCION=PUBLICA):
            contexto = video_referencia.contexto()
        self.assertTrue(contexto['disponible'])
        for marca in ('{segundos}', '{modo}', '{ref}', '{cobro}'):
            self.assertIn(marca, contexto['pasara_copia'])
        self.assertEqual([c for c, _n in contexto['modos']], ['movimiento', 'estilo'])

    def test_los_temporales_huerfanos_se_borran(self):
        with override_settings(MEDIA_ROOT=MEDIOS):
            ruta = default_storage.save(f'{video_referencia.DIR_TEMPORAL}/{"a" * 32}/ref.mp4', ContentFile(b'x'))
            self.assertEqual(video_referencia.limpiar_temporales(), 0)
            self.assertEqual(video_referencia.limpiar_temporales(ahora=10 ** 11), 1)
            self.assertFalse(default_storage.exists(ruta))


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION=PUBLICA)
@mock.patch('agents_ai.providers.magnific.exigir_clave', lambda valor, **_k: valor)
class PedidoTest(ConClaveDeMagnific):
    def setUp(self):
        super().setUp()
        self.fuente = sembrar(self.dueno, 'ab', segundos=6)

    def pedir(self, falso, datos, usuario=None):
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falso):
            return self.post(datos, usuario).json()

    def copia(self, falso, **extra):
        datos = {'action': 'video_producto', 'fotos': json.dumps([self.foto()]), 'segundos': '10', 'proporcion': '9:16',
                 'tipo': 'video', 'referencia': self.fuente, 'modo': 'movimiento', **extra}
        return self.pedir(falso, datos)

    def temporales(self):
        base = default_storage.path(video_referencia.DIR_TEMPORAL)
        return os.listdir(base) if os.path.isdir(base) else []

    def test_copiar_el_movimiento_manda_el_video_de_referencia_y_cobra_sus_segundos(self):
        falso = FalsoSeedance()
        pedido = self.copia(falso, ref_segundos='5')
        self.assertFalse(pedido['error'], pedido)
        cuerpo = falso.creadas[0][1]
        self.assertEqual(len(cuerpo['reference_images']), 1)
        self.assertEqual(len(cuerpo['reference_videos']), 1)
        self.assertRegex(cuerpo['reference_videos'][0], r'^https://prueba\.example/media/video_ref_tmp/[0-9a-f]{32}/ref\.mp4$')
        self.assertNotIn('camera_motion', cuerpo)
        self.assertNotIn('camera_fixed', cuerpo)
        self.assertIn('Copy the camera movement and pacing of @Video1', cuerpo['prompt'])
        self.assertIn('@Image1', cuerpo['prompt'])
        self.assertEqual((cuerpo['duration'], cuerpo['aspect_ratio']), (10, 'social_story_9_16'))
        cambio = cambio_video_ia.estado_compartido.get(cambio_video_ia._llave(self.dueno, pedido['id']))
        self.assertEqual((cambio['duracion'], cambio['duracion_cobro']), (10, 15))
        self.assertEqual(len(self.temporales()), 1)
        estilo = FalsoSeedance()
        cambio_video_ia.estado_compartido.delete(cambio_video_ia._llave_en_curso(self.dueno))
        por_defecto = self.copia(estilo, modo='estilo')
        self.assertIn('Match the visual style', estilo.creadas[0][1]['prompt'])
        cambio = cambio_video_ia.estado_compartido.get(cambio_video_ia._llave(self.dueno, por_defecto['id']))
        self.assertEqual(cambio['duracion_cobro'], 16)

    def test_al_terminar_se_cobra_con_los_segundos_de_la_referencia_y_se_borra_el_temporal(self):
        falso = FalsoSeedance()
        pedido = self.copia(falso, ref_segundos='5')
        descarga = mock.Mock(status_code=200)
        descarga.raw.read.return_value = MP4
        cambio_video_ia.estado_compartido.delete(f'{cambio_video_ia._llave(self.dueno, pedido["id"])}:consulta')
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falso), \
                mock.patch('agents_ai.providers.magnific.requests.get', return_value=descarga), \
                mock.patch('whatsapp.reel_clip.sondear_video', return_value=10.0), \
                mock.patch('whatsapp.arte_video.cuadro', return_value=jpeg(1080, 1920)):
            listo = self.post({'action': 'ia_video_estado', 'id': pedido['id']}).json()
        self.assertEqual(listo['estado'], 'listo', listo)
        consumo = ConsumoTokenIA.objects.get(accion='generar_video')
        self.assertEqual((consumo.modelo, consumo.unidad, int(consumo.unidades)), (magnific.MODELO_SEEDANCE, 'segundo', 15))
        self.assertEqual(float(consumo.costo_usd), 1.5)
        self.assertEqual(self.temporales(), [])

    def test_si_la_api_rechaza_el_pedido_no_queda_temporal_ni_turno(self):
        import requests
        falso = mock.Mock(side_effect=requests.ConnectionError('sin red'))
        with mock.patch('agents_ai.providers.magnific.requests.request', falso):
            respuesta = self.post({'action': 'video_producto', 'fotos': json.dumps([self.foto()]), 'segundos': '5', 'proporcion': '9:16',
                                   'tipo': 'video', 'referencia': self.fuente, 'modo': 'estilo'}).json()
        self.assertTrue(respuesta['error'])
        self.assertEqual(self.temporales(), [])
        self.assertIsNone(cambio_video_ia.estado_compartido.get(cambio_video_ia._llave_en_curso(self.dueno)))

    def test_las_negativas_de_copiar_no_llaman_a_nadie(self):
        falso = FalsoSeedance()
        casos = ((self.copia(falso, modo='otro'), video_referencia.TEXTO_MODO),
                 (self.copia(falso, referencia='../x.mp4'), video_referencia.TEXTO_SIN_REFERENCIA),
                 (self.copia(falso, referencia='z' * 32 + '.mp4'), video_referencia.TEXTO_SIN_REFERENCIA),
                 (self.copia(falso, fotos='[]'), video_producto_sin_fotos()))
        for respuesta, mensaje in casos:
            self.assertEqual(respuesta['message'], mensaje)
        self.assertEqual(falso.creadas, [])
        self.assertEqual(self.temporales(), [])
        with override_settings(BASE_URL_PRODUCCION=''):
            self.assertEqual(self.copia(falso)['message'], video_referencia.TEXTO_SIN_URL)
        asesor = self.pedir(falso, {'action': 'video_producto', 'fotos': json.dumps([self.foto()]), 'segundos': '5',
                                    'proporcion': '9:16', 'referencia': self.fuente, 'modo': 'estilo'}, self.asesor)
        self.assertTrue(asesor['error'])

    def test_cambiar_el_video_con_una_clave_de_magnific_usa_seedance_y_conserva_el_movimiento(self):
        origen = default_storage.save('planificador/video_base/original.mp4', ContentFile(b'x'))
        shutil.copy(default_storage.path(f'{ev.carpeta_de(self.dueno)}/{self.fuente}'), default_storage.path(origen))
        falso = FalsoSeedance()
        with mock.patch('whatsapp.crear_con_ia.video_de_variante', return_value=origen):
            respuesta = self.pedir(falso, {'action': 'ia_video', 'imagen_ia': 'T' * 20, 'pedido': 'que sea de noche', 'tipo': 'video',
                                           'fotos': json.dumps([self.foto()])})
        self.assertFalse(respuesta['error'], respuesta)
        url, cuerpo = falso.creadas[0]
        self.assertTrue(url.endswith('seedance-2-5-pro-720p'))
        self.assertEqual(len(cuerpo['reference_videos']), 1)
        self.assertEqual(len(cuerpo['reference_images']), 1)
        self.assertIn('keeping exactly its motion', cuerpo['prompt'])
        self.assertIn('«que sea de noche»', cuerpo['prompt'])
        self.assertNotIn('camera_fixed', cuerpo)
        self.assertEqual(respuesta['segundos'], 6)
        cambio = cambio_video_ia.estado_compartido.get(cambio_video_ia._llave(self.dueno, respuesta['id']))
        self.assertEqual((cambio['modelo'], cambio['duracion_cobro']), (magnific.MODELO_SEEDANCE, 12))
        sin = FalsoSeedance()
        cambio_video_ia.estado_compartido.delete(cambio_video_ia._llave_en_curso(self.dueno))
        with mock.patch('whatsapp.crear_con_ia.video_de_variante', return_value=origen):
            self.pedir(sin, {'action': 'ia_video', 'imagen_ia': 'T' * 20, 'pedido': 'estilo cine', 'tipo': 'video'})
        self.assertNotIn('reference_images', sin.creadas[0][1])
        self.assertNotIn('@Image', sin.creadas[0][1]['prompt'])

    def test_lo_que_pasara_del_cambio_dice_que_es_una_version_nueva_y_el_costo_solo_va_al_administrador(self):
        cliente = cambio_video_ia.texto_pasara(False)
        self.assertIn('no es el mismo video retocado', cliente)
        self.assertIn('como máximo 20 s', cliente)
        self.assertNotIn('Costo estimado', cliente)
        self.assertIn('Costo estimado: hasta ≈2,00 USD (sin confirmar)', cambio_video_ia.texto_pasara(True))
        with override_settings(BASE_URL_PRODUCCION=''):
            self.assertIn('a partir del cuadro que ves', cambio_video_ia.texto_pasara(False))

    def test_sin_direccion_publica_el_cambio_sigue_por_el_camino_viejo(self):
        origen = default_storage.save('planificador/video_base/otro.mp4', ContentFile(b'x'))
        falso = FalsoSeedance()
        with override_settings(BASE_URL_PRODUCCION=''), mock.patch('whatsapp.crear_con_ia.video_de_variante', return_value=origen), \
                mock.patch('whatsapp.arte_video.cuadro', return_value=jpeg(540, 960)), \
                mock.patch('whatsapp.reel_clip.sondear_video', return_value=5.0):
            self.pedir(falso, {'action': 'ia_video', 'imagen_ia': 'T' * 20, 'pedido': 'de noche', 'tipo': 'video'})
        self.assertEqual([u for u, _c in falso.creadas if 'seedance' in u], [])


def video_producto_sin_fotos():
    from whatsapp import video_producto
    return video_producto.TEXTO_SIN_FOTOS
