"""Pruebas de «Video con tu producto» (Seedance 2.5 Pro de Magnific con las fotos del producto como referencia): el cuerpo de
la API validado, los botones de cámara traducidos a sus valores reales, el pedido con todos los controles, el consumo con el
modelo real, el estado por `ia_video_estado`, las negativas (sin fotos, demasiadas, clave que no es de Magnific, otra tarea en
curso) y la pantalla. Magnific siempre simulado: ninguna llamada real ni gasto.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_video_producto
"""
import base64
import json
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings

from agents_ai.providers import magnific
from crm import costos_ia
from crm.models import ApiKeyIA, ConsumoTokenIA, ProductoIA
from seguridad.models import Notificacion
from whatsapp import cambio_video_ia, generaciones_ia_fondo, video_producto
from whatsapp.models import BorradorCrearIA
from whatsapp.test_crear_ia_carrusel_reel import MP4, CREAR, BaseTiposIA, setUpModule, tearDownModule  # noqa: F401
from whatsapp.test_planificador_ia_imagen import ELEGIDA, MEDIOS, jpeg

ENLACE = 'https://ai-statics.freepik.com/seedance.mp4'


def respuesta(datos, http=200):
    return mock.Mock(status_code=http, json=mock.Mock(return_value=datos))


class FalsoSeedance:
    def __init__(self, situacion='COMPLETED'):
        self.situacion, self.creadas, self.consultas = situacion, [], []

    def __call__(self, metodo, url, **kwargs):
        if metodo == 'POST':
            self.creadas.append((url, kwargs['json']))
            return respuesta({'data': {'task_id': f's{len(self.creadas)}', 'status': 'CREATED'}})
        self.consultas.append(url)
        datos = {'task_id': url.rsplit('/', 1)[-1], 'status': self.situacion}
        if self.situacion == 'COMPLETED':
            datos['generated'] = [ENLACE]
        return respuesta({'data': datos})


class CuerpoTest(SimpleTestCase):
    FOTO = b'\xff\xd8foto'

    def test_el_cuerpo_lleva_las_referencias_la_camara_y_el_sonido(self):
        cuerpo = magnific.cuerpo_seedance('video', [self.FOTO, self.FOTO], 10, '9:16', 'pushIn', True)
        self.assertEqual(cuerpo['reference_images'], [base64.b64encode(self.FOTO).decode()] * 2)
        self.assertEqual((cuerpo['duration'], cuerpo['aspect_ratio'], cuerpo['camera_motion']), (10, 'social_story_9_16', 'pushIn'))
        self.assertEqual((cuerpo['sound_effects'], cuerpo['no_music']), (True, True))
        self.assertNotIn('camera_fixed', cuerpo)
        self.assertNotIn('seed', cuerpo)
        fija = magnific.cuerpo_seedance('video', [self.FOTO], 5, '1:1', '', False)
        self.assertEqual((fija['camera_fixed'], fija['sound_effects'], fija['aspect_ratio']), (True, False, 'square_1_1'))
        self.assertNotIn('camera_motion', fija)
        self.assertNotIn('no_music', fija)
        self.assertEqual(magnific.cuerpo_seedance('v', [self.FOTO], 5, '4:5')['aspect_ratio'], 'traditional_3_4')

    def test_rechaza_lo_que_la_api_no_admite(self):
        for malo in (('', [self.FOTO], 5, '9:16', ''), ('v', [], 5, '9:16', ''), ('v', [self.FOTO] * 5, 5, '9:16', ''),
                     ('v', [self.FOTO], 3, '9:16', ''), ('v', [self.FOTO], 31, '9:16', ''), ('v', [self.FOTO], True, '9:16', ''),
                     ('v', [self.FOTO], 5, '21:9', ''), ('v', [self.FOTO], 5, '9:16', 'fisheye'),
                     ('v', [b'x' * (magnific.MAX_BYTES_RESULTADO + 1)], 5, '9:16', '')):
            with self.assertRaises(magnific.ErrorMagnific, msg=str(malo[2:])):
                magnific.cuerpo_seedance(*malo)

    def test_los_botones_de_camara_usan_presets_reales_de_la_api(self):
        presets = {p for _c, _n, p in video_producto.CAMARAS if p}
        self.assertEqual(presets, set(magnific.CAMARAS_SEEDANCE))
        self.assertEqual(len(video_producto.CAMARAS), 9)
        self.assertEqual(set(video_producto.FRASE_CAMARA), {c for c, _n, _p in video_producto.CAMARAS})
        self.assertIn('@Image1 and @Image2', video_producto.prompt_de('girar', '', 2))
        self.assertIn('«taza sobre mesa»', video_producto.prompt_de('fija', 'taza sobre mesa', 1))

    def test_el_precio_esta_marcado_por_confirmar_con_enlace_oficial(self):
        self.assertEqual(costos_ia.precio_por_unidad(magnific.MODELO_SEEDANCE, 'segundo'), 0.10)
        self.assertEqual(magnific.RUTAS[magnific.MODELO_SEEDANCE][0], 'video/seedance-2-5-pro-720p')
        fila = [f for f in costos_ia.filas_unidad() if f['modelo'] == magnific.MODELO_SEEDANCE][0]
        self.assertEqual((fila['rotulo'], fila['por_confirmar']), ('por segundo de video', True))
        self.assertIn('docs.magnific.com/pricing', fila['enlace'])


@override_settings(MEDIA_ROOT=MEDIOS)
@mock.patch('agents_ai.providers.magnific.exigir_clave', lambda valor, **_k: valor)
class ConClaveDeMagnific(BaseTiposIA):
    """Clave de video de Magnific como la elegida por la plataforma; la usan también las pruebas de la pantalla."""

    def setUp(self):
        super().setUp()
        self.video_magnific = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mg-video-0000111122223333',
                                                      alias='Magnific video', proveedor=10, modelo='magnific-kling-v2-6-pro')
        self.clave_actual = self.video_magnific
        parche = mock.patch(ELEGIDA, side_effect=lambda f: {'imagenes': self.clave_imagen, 'video': self.clave_actual}.get(f))
        parche.start()
        self.addCleanup(parche.stop)

    def foto(self, color=(200, 120, 60)):
        return self.subir(color, 600, 600)


@override_settings(MEDIA_ROOT=MEDIOS)
@mock.patch('agents_ai.providers.magnific.exigir_clave', lambda valor, **_k: valor)
class VideoProductoTest(ConClaveDeMagnific):
    def pedir(self, falso, fotos, usuario=None, **extra):
        datos = {'action': 'video_producto', 'fotos': json.dumps(fotos), 'camara': 'acercarse', 'segundos': '10',
                 'proporcion': '9:16', 'tipo': 'video', **extra}
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falso):
            return self.post(datos, usuario).json()

    def terminar(self, falso, id_cambio):
        descarga = mock.Mock(status_code=200)
        descarga.raw.read.return_value = MP4
        cambio_video_ia.estado_compartido.delete(f'{cambio_video_ia._llave(self.dueno, id_cambio)}:consulta')
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falso), \
                mock.patch('agents_ai.providers.magnific.requests.get', return_value=descarga), \
                mock.patch('whatsapp.reel_clip.sondear_video', return_value=10.0), \
                mock.patch('whatsapp.arte_video.cuadro', return_value=jpeg(1080, 1920)):
            return self.post({'action': 'ia_video_estado', 'id': id_cambio}).json()

    def test_el_pedido_manda_las_fotos_la_camara_la_duracion_y_la_proporcion(self):
        falso = FalsoSeedance()
        pedido = self.pedir(falso, [self.foto(), self.foto((20, 90, 200))], escena='sobre una mesa de madera')
        self.assertFalse(pedido['error'], pedido)
        self.assertEqual(pedido['segundos'], 10)
        url, cuerpo = falso.creadas[0]
        self.assertEqual(url, 'https://api.magnific.com/v1/ai/video/seedance-2-5-pro-720p')
        self.assertEqual(len(cuerpo['reference_images']), 2)
        self.assertEqual((cuerpo['camera_motion'], cuerpo['duration'], cuerpo['aspect_ratio'], cuerpo['sound_effects']),
                         ('pushIn', 10, 'social_story_9_16', False))
        self.assertIn('@Image1 and @Image2', cuerpo['prompt'])
        self.assertIn('sobre una mesa de madera', cuerpo['prompt'])
        borrador = BorradorCrearIA.objects.get(pk=pedido['borrador'])
        self.assertEqual(borrador.datos['generar_video']['tarea']['id'], pedido['id'])

    def test_los_controles_fija_y_con_sonido_cambian_el_cuerpo(self):
        falso = FalsoSeedance()
        self.pedir(falso, [self.foto()], camara='fija', segundos='5', proporcion='1:1', sonido='1')
        cuerpo = falso.creadas[0][1]
        self.assertEqual((cuerpo['camera_fixed'], cuerpo['aspect_ratio'], cuerpo['sound_effects'], cuerpo['no_music']),
                         (True, 'square_1_1', True, True))
        self.assertNotIn('camera_motion', cuerpo)

    def test_al_terminar_queda_el_video_en_el_borrador_con_el_consumo_del_modelo_real(self):
        falso = FalsoSeedance()
        pedido = self.pedir(falso, [self.foto()])
        listo = self.terminar(falso, pedido['id'])
        self.assertEqual(listo['estado'], 'listo', listo)
        self.assertTrue(listo['token'])
        self.assertEqual(falso.consultas[0], 'https://api.magnific.com/v1/ai/video/seedance-2-5-pro-720p/s1')
        consumo = ConsumoTokenIA.objects.get(accion='generar_video')
        self.assertEqual((consumo.modelo, consumo.unidad, consumo.unidades), ('magnific-seedance-2-5-pro', 'segundo', 10))
        self.assertEqual(float(consumo.costo_usd), 1.0)
        borrador = BorradorCrearIA.objects.get(pk=pedido['borrador'])
        self.assertTrue(any(i.get('video') for i in borrador.imagenes))
        self.assertIsNone(borrador.datos['generar_video']['tarea'])
        self.assertIn(consumo.pk, borrador.datos['consumos'])

    def test_el_cron_termina_el_clip_y_avisa_si_la_persona_se_fue(self):
        falso = FalsoSeedance()
        self.pedir(falso, [self.foto()])
        descarga = mock.Mock(status_code=200)
        descarga.raw.read.return_value = MP4
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falso), \
                mock.patch('agents_ai.providers.magnific.requests.get', return_value=descarga), \
                mock.patch('whatsapp.reel_clip.sondear_video', return_value=10.0), \
                mock.patch('whatsapp.arte_video.cuadro', return_value=jpeg(1080, 1920)):
            resumen = generaciones_ia_fondo.sondear_pendientes()
        self.assertEqual((resumen['listos'], resumen['avisos']), (1, 1))
        self.assertEqual(Notificacion.objects.get(destinatario=self.dueno).titulo, generaciones_ia_fondo.TITULO_LISTO)

    def test_los_productos_de_material_de_la_empresa_tambien_sirven_como_referencia(self):
        producto = ProductoIA(perfil=self.perfil, nombre='Taza', precio=5)
        producto.foto.save('taza.jpg', SimpleUploadedFile('taza.jpg', jpeg(500, 500), content_type='image/jpeg'))
        falso = FalsoSeedance()
        pedido = self.pedir(falso, [self.foto()], productos=json.dumps([producto.pk]))
        self.assertFalse(pedido['error'], pedido)
        self.assertEqual(len(falso.creadas[0][1]['reference_images']), 2)

    def test_las_negativas_no_llaman_a_nadie(self):
        falso = FalsoSeedance()
        token = self.foto()
        casos = ((self.pedir(falso, []), video_producto.TEXTO_SIN_FOTOS),
                 (self.pedir(falso, [token] * 5), video_producto.TEXTO_MUCHAS_FOTOS),
                 (self.pedir(falso, [token], camara='fisheye'), video_producto.TEXTO_PEDIDO),
                 (self.pedir(falso, [token], segundos='7'), video_producto.TEXTO_PEDIDO),
                 (self.pedir(falso, [token], proporcion='21:9'), video_producto.TEXTO_PEDIDO))
        for respuesta_json, mensaje in casos:
            self.assertEqual(respuesta_json['message'], mensaje)
        self.assertTrue(self.pedir(falso, [token], usuario=self.asesor)['error'])
        self.assertEqual(falso.creadas, [])

    def test_con_otra_clave_de_video_no_llama_a_magnific_y_el_bloque_sale_deshabilitado(self):
        self.clave_actual = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mm-video-0000111122223333',
                                                    alias='MiniMax video', proveedor=9, modelo='MiniMax-H3')
        falso = FalsoSeedance()
        pedido = self.pedir(falso, [self.foto()])
        self.assertEqual(pedido['message'], video_producto.TEXTO_CLAVE_NO_SIRVE)
        self.assertEqual(falso.creadas, [])

    def test_una_segunda_tarea_espera_a_la_primera(self):
        falso = FalsoSeedance('IN_PROGRESS')
        primero = self.pedir(falso, [self.foto()])
        otro = self.pedir(falso, [self.foto()])
        self.assertFalse(primero['error'])
        self.assertEqual(otro['message'], cambio_video_ia.TEXTO_EN_CURSO)
        self.assertEqual(len(falso.creadas), 1)

    def test_si_magnific_rechaza_el_pedido_avisa_en_espanol_y_libera_el_turno(self):
        def falla(metodo, url, **kwargs):
            return respuesta({}, 400)
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falla):
            malo = self.post({'action': 'video_producto', 'fotos': json.dumps([self.foto()]), 'camara': 'girar',
                              'segundos': '5', 'proporcion': '9:16'}).json()
        self.assertEqual(malo['message'], cambio_video_ia.TEXTO_FALLO)
        libre = self.pedir(FalsoSeedance('IN_PROGRESS'), [self.foto()])
        self.assertFalse(libre['error'], libre)
