"""Pruebas de «Generar video con IA» en el tipo Video de «Generar con IA» y de «Usar mi imagen como primer cuadro» (Video
y Reel): el cuadro 9:16 con la clave de imágenes, la animación con la clave de VIDEO (`video_animar`, el mismo
`crear_ia_carrusel_reel.animar_imagen` del reel), el consumo registrado al terminar, el borrador que guarda el video
generado y el texto viejo «próximo lote» fuera de la pantalla. Proveedores, ffmpeg y ffprobe simulados.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_crear_ia_video_ia
"""
import io
import json
import os
import secrets
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import override_settings  # noqa: E402
from PIL import Image  # noqa: E402

from crm.models import ConsumoTokenIA  # noqa: E402
from whatsapp import cambio_video_ia, crear_con_ia, crear_ia_carrusel_reel as tipos, funciones_borradores_ia  # noqa: E402
from whatsapp.test_crear_ia_carrusel_reel import (CREAR, MP4, BaseTiposIA, setUpModule as _preparar,  # noqa: E402
                                                  tearDownModule as _limpiar)
from whatsapp.test_planificador_ia_imagen import MEDIOS, MINIMAX, jpeg  # noqa: E402


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


def bajar(_clave, _enlace, destino):
    with open(destino, 'wb') as archivo:
        archivo.write(MP4)
    return True


@override_settings(MEDIA_ROOT=MEDIOS)
class VideoConIATest(BaseTiposIA):
    def animar(self, token, accion='video_animar', segundos='5'):
        tarea = f'tarea-video-{secrets.token_hex(6)}'
        with mock.patch('agents_ai.generacion_video.crear_tarea', return_value=tarea) as crear:
            datos = self.post({'action': accion, 'imagen_ia': token, 'movimiento': 'slow push in',
                               'segundos': segundos}).json()
        return datos, crear

    def terminar(self, id_cambio):
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('listo', 'https://cdn.minimax.io/c.mp4')), \
                mock.patch.object(cambio_video_ia, '_descargar', side_effect=bajar), \
                mock.patch('whatsapp.reel_clip.sondear_video', return_value=5.0), \
                mock.patch('whatsapp.arte_video.cuadro', return_value=jpeg(1080, 1920)):
            return self.post({'action': 'ia_video_estado', 'id': id_cambio}).json()

    def test_la_pantalla_ofrece_generar_video_y_ya_no_dice_proximo_lote(self):
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        self.assertNotIn('próximo lote', html)
        self.assertFalse(hasattr(__import__('whatsapp.funciones_crear_ia', fromlist=['x']), 'TEXTO_VIDEO_IA_PENDIENTE'))
        inicio = html.index('data-ci-panel-origen="video_ia"')
        panel = html[inicio:html.index('data-ci-estado-imagen', inicio)]
        for marca in ('¿Qué debe mostrar el video?', 'Movimiento', 'Estilo', 'Duración', '5 s', '10 s',
                      'data-ci-v-generar', 'Esto es lo que pasará', 'Usar mi imagen como primer cuadro', 'data-ci-v-progreso'):
            self.assertIn(marca, panel)
        self.assertNotIn('data-ci-v-ve-costos', panel)
        self.assertEqual(html.count('Usar mi imagen como primer cuadro'), 2)
        self.assertIn('data-ct-r-foto-cuadro', html)

    def test_el_video_genera_su_cuadro_9_16_lo_anima_con_la_clave_de_video_y_registra_el_consumo(self):
        with mock.patch(MINIMAX, return_value=[jpeg(1080, 1920)]) as minimax:
            imagen = self.post({'action': 'tipos_imagen', 'tipo': 'video', 'escena': 'Barista sirviendo café'}).json()
        self.assertFalse(imagen['error'], imagen)
        self.assertEqual(minimax.call_args.args[2], '9:16')
        self.assertEqual(len(imagen['consumos']), 1)
        datos, crear = self.animar(imagen['imagen']['token'], segundos='10')
        self.assertFalse(datos['error'], datos)
        clave, prompt, segundos, _resolucion, proporcion = crear.call_args.args[:5]
        self.assertEqual((clave.pk, segundos, proporcion), (self.clave_video.pk, 10, '9:16'))
        self.assertIn('slow push in', prompt)
        antes = ConsumoTokenIA.objects.count()
        listo = self.terminar(datos['id'])
        self.assertEqual(listo['estado'], 'listo', listo)
        self.assertEqual(ConsumoTokenIA.objects.count(), antes + 1)
        consumo = ConsumoTokenIA.objects.latest('id')
        self.assertEqual((consumo.apikey_id, consumo.accion), (self.clave_video.pk, 'generar_video'))
        self.assertEqual(listo['consumos'], [consumo.pk])
        self.assertTrue(crear_con_ia.video_de_variante(self.dueno, listo['token']))
        self.assertTrue(listo['video'])
        self.assertEqual(self.terminar(datos['id'])['consumos'], [])

    def test_mi_imagen_como_primer_cuadro_se_recorta_a_9_16_y_no_gasta_la_ia_de_imagenes(self):
        foto = self.subir(ancho=1600, alto=900)
        for accion in ('video_animar', 'reel_animar'):
            with mock.patch(MINIMAX) as minimax:
                datos, crear = self.animar(foto, accion)
            self.assertFalse(datos['error'], datos)
            minimax.assert_not_called()
            ancho, alto = Image.open(io.BytesIO(crear.call_args.kwargs['imagen_inicial'])).size
            self.assertAlmostEqual(ancho / alto, 9 / 16, places=2)
            self.terminar(datos['id'])
        sin_cuadro = self.post({'action': 'video_animar', 'imagen_ia': 'NoExisteEsteToken000001'}).json()
        self.assertEqual(sin_cuadro['message'], tipos.TEXTO_REEL_SIN_IMAGEN)

    def test_el_borrador_del_video_guarda_el_video_generado_y_su_primer_cuadro(self):
        with mock.patch(MINIMAX, return_value=[jpeg(1080, 1920)]):
            cuadro = self.post({'action': 'tipos_imagen', 'tipo': 'video', 'escena': 'Barista'}).json()['imagen']['token']
        datos, _crear = self.animar(cuadro)
        listo = self.terminar(datos['id'])
        estado = {'tipo': 'video', 'vista': 'arte', 'idea': 'café', 'campos': {'titulo_arte': 'Así nace tu café'},
                  'imagenes': [{'token': listo['token'], 'propia': True}],
                  'generar_video': {'primer': 'ia', 'escena': 'Barista', 'movimiento': 'slow push in', 'segundos': '5',
                                    'cuadro': cuadro, 'cuadro_propio': False, 'tarea': {'id': datos['id'], 'segundos': 5}}}
        guardado = self.post({'action': 'guardar_borrador', 'datos': json.dumps(estado),
                              'tokens': json.dumps([listo['token'], cuadro]), 'elegido': listo['token']}).json()
        self.assertFalse(guardado['error'], guardado)
        borrador = funciones_borradores_ia.buscar(self.dueno, guardado['borrador'])
        reabierto = funciones_borradores_ia.para_reabrir(self.dueno, borrador)
        por_token = {i['token']: i for i in reabierto['imagenes']}
        self.assertTrue(por_token[listo['token']]['video'])
        self.assertIn(cuadro, por_token)
        self.assertEqual(reabierto['datos']['elegido'], listo['token'])
        self.assertEqual(reabierto['datos']['generar_video']['cuadro'], cuadro)
        self.assertTrue(crear_con_ia.video_de_variante(self.dueno, listo['token']))
        copia = funciones_borradores_ia.duplicar(self.dueno, borrador_id=borrador.pk)
        generar = copia.datos['generar_video']
        self.assertIsNone(generar['tarea'])
        self.assertIn(generar['cuadro'], {i['token'] for i in copia.imagenes})
        self.assertNotEqual(generar['cuadro'], cuadro)

    def test_el_costo_del_video_con_ia_solo_lo_ve_el_superusuario(self):
        self.assertFalse(tipos.contexto(self.dueno)['ve_costos'])
        self.assertTrue(tipos.contexto(self.root)['ve_costos'])
