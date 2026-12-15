"""Pruebas de «Referencias y música» en Generar con IA: la foto del producto del paso 1 (subida y validación, mejorarla
con FLUX.2 Pro de Magnific con las fotos como referencia, usarla tal cual sin gastar IA cuando la clave no edita, la
diapositiva que parte de su foto, los textos que saben que hay producto y la foto que se anima sin gastar la IA de
imágenes) y la música del Reel y del Video (Google Lyria por la API de Magnific con su cuerpo y su espera, consumo y
costo, el «Esto es lo que pasará», la música subida con sus validaciones, la mezcla con ffmpeg y el envío). Todo HTTP
de Magnific, la IA, ffmpeg y ffprobe van simulados; el estado compartido usa un Redis falso.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_crear_ia_referencias_musica
"""
import json
import os
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.files.base import ContentFile  # noqa: E402
from django.core.files.storage import default_storage  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import SimpleTestCase, override_settings  # noqa: E402

from agents_ai.providers import magnific  # noqa: E402
from crm.models import ApiKeyIA, ConsumoTokenIA  # noqa: E402
from whatsapp import consumos_crear_ia, crear_con_ia, estado_compartido, musica_crear_ia, planificador  # noqa: E402
from whatsapp.models import PublicacionProgramada  # noqa: E402
from whatsapp.test_crear_ia_carrusel_reel import MP4, VERTICAL, BaseTiposIA  # noqa: E402
from whatsapp.test_planificador_ia_imagen import (LLAMAR, MEDIOS, MINIMAX, TEXTO, jpeg,  # noqa: E402
                                                  setUpModule as _preparar, tearDownModule as _limpiar)

CLAVE_PRUEBA = 'clave-de-prueba-123'


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


def fecha():
    return (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')


def respuesta(datos):
    r = mock.Mock(status_code=200)
    r.json.return_value = datos
    return r


class RedisFalso:
    """Lo que usa `whatsapp.estado_compartido` de redis-py: GET, SET (NX y EX), DELETE, INCRBY, TTL y EXPIRE."""

    def __init__(self):
        self.datos = {}

    def _vigente(self, clave):
        actual = self.datos.get(clave)
        if actual is None or actual[1] <= time.monotonic():
            self.datos.pop(clave, None)
            return None
        return actual

    def get(self, clave):
        actual = self._vigente(clave)
        return None if actual is None else actual[0]

    def set(self, clave, valor, ex=None, nx=False):
        if nx and self._vigente(clave) is not None:
            return None
        self.datos[clave] = (valor, time.monotonic() + (ex or 10 ** 9), ex or -1)
        return True

    def delete(self, *claves):
        return sum(self.datos.pop(clave, None) is not None for clave in claves)

    def incrby(self, clave, cantidad):
        actual = self._vigente(clave)
        valor = int(actual[0]) + cantidad if actual else cantidad
        self.datos[clave] = (str(valor), actual[1] if actual else time.monotonic() + 10 ** 9, actual[2] if actual else -1)
        return valor

    def ttl(self, clave):
        actual = self._vigente(clave)
        return -2 if actual is None else actual[2]

    def expire(self, clave, segundos):
        actual = self._vigente(clave)
        if actual:
            self.datos[clave] = (actual[0], time.monotonic() + segundos, segundos)
        return True


@mock.patch('agents_ai.providers.magnific.exigir_clave', lambda valor, **_k: valor)
class ProveedorMusicaTest(SimpleTestCase):
    def test_la_musica_usa_google_lyria_espera_y_descarga(self):
        secuencia = [respuesta({'data': {'task_id': 'm1', 'status': 'CREATED'}}),
                     respuesta({'data': {'task_id': 'm1', 'status': 'IN_PROGRESS'}}),
                     respuesta({'data': {'task_id': 'm1', 'status': 'COMPLETED',
                                         'generated': ['https://ai-statics.freepik.com/m1.mp3']}})]
        descarga = mock.Mock(status_code=200)
        descarga.raw.read.return_value = b'ID3audio'
        dormidas, usos = [], []
        with mock.patch('agents_ai.providers.magnific.exigir_clave', lambda valor, uso: usos.append(uso)), \
                mock.patch('agents_ai.providers.magnific.requests.request', side_effect=secuencia) as pedir, \
                mock.patch('agents_ai.providers.magnific.requests.get', return_value=descarga):
            crudo = magnific.musica(CLAVE_PRUEBA, 'happy jingle', 'vocals', uso='imagenes', dormir=dormidas.append)
        self.assertEqual(crudo, b'ID3audio')
        metodo, url = pedir.call_args_list[0].args
        self.assertEqual((metodo, url), ('POST', 'https://api.magnific.com/v1/ai/music-generation/google-lyria'))
        self.assertEqual(pedir.call_args_list[0].kwargs['json'], {'prompt': 'happy jingle', 'negative_prompt': 'vocals'})
        self.assertEqual(pedir.call_args_list[1].args[1],
                         'https://api.magnific.com/v1/ai/music-generation/google-lyria/m1')
        self.assertEqual(usos, ['imagenes', 'consulta', 'consulta', 'consulta'])
        self.assertEqual(dormidas, [magnific.PAUSA_CONSULTA_SEG])
        with self.assertRaises(magnific.ErrorMagnific):
            magnific.cuerpo_musica('   ')

    def test_los_efectos_de_sonido_usan_sound_effects_con_texto_duracion_y_bucle(self):
        secuencia = [respuesta({'data': {'task_id': 'e1', 'status': 'CREATED'}}),
                     respuesta({'data': {'task_id': 'e1', 'status': 'COMPLETED', 'generated': ['https://ai-statics.freepik.com/e1.mp3']}})]
        descarga = mock.Mock(status_code=200)
        descarga.raw.read.return_value = b'ID3efecto'
        with mock.patch('agents_ai.providers.magnific.exigir_clave', lambda valor, uso: None), \
                mock.patch('agents_ai.providers.magnific.requests.request', side_effect=secuencia) as pedir, \
                mock.patch('agents_ai.providers.magnific.requests.get', return_value=descarga):
            crudo = magnific.efecto(CLAVE_PRUEBA, 'Aplausos de un público pequeño', 4.5, True, dormir=lambda _s: None)
        self.assertEqual(crudo, b'ID3efecto')
        self.assertEqual(pedir.call_args_list[0].args, ('POST', 'https://api.magnific.com/v1/ai/sound-effects'))
        self.assertEqual(pedir.call_args_list[0].kwargs['json'],
                         {'text': 'Aplausos de un público pequeño', 'duration_seconds': 4.5, 'loop': True})
        self.assertEqual(pedir.call_args_list[1].args[1], 'https://api.magnific.com/v1/ai/sound-effects/e1')
        for texto, segundos in (('', 5), ('ok', 0.1), ('ok', 23), ('ok', True), ('ok', 'x')):
            with self.assertRaises(magnific.ErrorMagnific, msg=str((texto, segundos))):
                magnific.cuerpo_efecto(texto, segundos)

    def test_la_voz_en_off_usa_voiceover_con_voz_velocidad_y_texto(self):
        secuencia = [respuesta({'data': {'task_id': 'v1', 'status': 'CREATED'}}),
                     respuesta({'data': {'task_id': 'v1', 'status': 'COMPLETED', 'generated': ['https://ai-statics.freepik.com/v1.mp3']}})]
        descarga = mock.Mock(status_code=200)
        descarga.raw.read.return_value = b'ID3voz'
        with mock.patch('agents_ai.providers.magnific.exigir_clave', lambda valor, uso: None), \
                mock.patch('agents_ai.providers.magnific.requests.request', side_effect=secuencia) as pedir, \
                mock.patch('agents_ai.providers.magnific.requests.get', return_value=descarga):
            crudo = magnific.voz(CLAVE_PRUEBA, 'Hola, bienvenidos', 'pNInz6obpgDQGcFmaJgB', 1.1, dormir=lambda _s: None)
        self.assertEqual(crudo, b'ID3voz')
        self.assertEqual(pedir.call_args_list[0].args, ('POST', 'https://api.magnific.com/v1/ai/voiceover'))
        self.assertEqual(pedir.call_args_list[0].kwargs['json'], {'text': 'Hola, bienvenidos', 'voice_id': 'pNInz6obpgDQGcFmaJgB', 'speed': 1.1})
        self.assertEqual(pedir.call_args_list[1].args[1], 'https://api.magnific.com/v1/ai/voiceover/v1')
        for texto, voz, ritmo in (('', 'pNInz6obpgDQGcFmaJgB', 1), ('ok', '../x', 1), ('ok', 'pNInz6obpgDQGcFmaJgB', 0.5),
                                  ('ok', 'pNInz6obpgDQGcFmaJgB', 1.3), ('x' * 40001, 'pNInz6obpgDQGcFmaJgB', 1)):
            with self.assertRaises(magnific.ErrorMagnific, msg=str((texto[:5], voz, ritmo))):
                magnific.cuerpo_voz(texto, voz, ritmo)

    def test_flux_acepta_hasta_cuatro_imagenes_de_referencia(self):
        cuerpo = magnific.cuerpo_imagen('x', '4:5', [b'a', b'b', b'c', b'd'])
        self.assertEqual([c for c in cuerpo if c.startswith('input_image')],
                         ['input_image', 'input_image_2', 'input_image_3', 'input_image_4'])
        self.assertEqual(magnific.cuerpo_imagen('x', '4:5', b'a')['input_image'], 'YQ==')
        with self.assertRaises(magnific.ErrorMagnific):
            magnific.cuerpo_imagen('x', '4:5', [b'a'] * 5)

    def test_la_orden_de_mezcla_pone_la_musica_con_fundidos_y_baja_el_audio_original(self):
        sin = musica_crear_ia.comando_mezcla('/v.mp4', '/m.m4a', '/s.mp4', 10.0, False)
        self.assertIn('ffmpeg', sin)
        self.assertEqual(sin[sin.index('-stream_loop') + 1], '-1')
        self.assertEqual(sin[sin.index('-c:v') + 1], 'copy')
        self.assertEqual(sin[sin.index('-t') + 1], '10.000')
        filtro = sin[sin.index('-filter_complex') + 1]
        self.assertIn('afade=t=out:st=8.500:d=1.5', filtro)
        self.assertNotIn('amix', filtro)
        con = musica_crear_ia.comando_mezcla('/v.mp4', '/m.m4a', '/s.mp4', 10.0, True)
        filtro = con[con.index('-filter_complex') + 1]
        self.assertIn('[0:a]aformat=channel_layouts=stereo,volume=0.25[o]', filtro)
        self.assertIn('amix=inputs=2:duration=first', filtro)
        self.assertEqual(con[-1], '/s.mp4')

    def test_el_prompt_de_musica_es_instrumental_con_animo_y_marca(self):
        marca = SimpleNamespace(nombre='Café Aurora', industria='cafetería')
        prompt = musica_crear_ia.prompt_musica('Promo 2x1 en hamburguesas', 'energica', marca)
        self.assertIn('energetic', prompt)
        self.assertIn('Café Aurora', prompt)
        self.assertIn('«Promo 2x1 en hamburguesas»', prompt)
        self.assertIn('No vocals', prompt)
        self.assertIn('upbeat', musica_crear_ia.prompt_musica('', 'otro', SimpleNamespace(nombre='')))


@override_settings(MEDIA_ROOT=MEDIOS)
class ReferenciasTest(BaseTiposIA):
    def setUp(self):
        super().setUp()
        self.redis = RedisFalso()
        parche = mock.patch.object(estado_compartido, '_conexion', return_value=self.redis)
        parche.start()
        self.addCleanup(parche.stop)

    def con_magnific(self):
        self.clave_imagen.proveedor, self.clave_imagen.modelo = magnific.PROVEEDOR_MAGNIFIC, magnific.MODELO_IMAGEN
        self.clave_imagen.save()

    def productos(self, *colores):
        fotos = [SimpleUploadedFile(f'hamburguesa{n}.jpg', jpeg(800, 800, color), content_type='image/jpeg')
                 for n, color in enumerate(colores or [(200, 80, 40)], 1)]
        datos = self.post({'action': 'producto_subir', 'tipo': 'publicacion', 'fotos': fotos}).json()
        self.assertFalse(datos['error'], datos)
        return [f['token'] for f in datos['fotos']]

    def test_la_pantalla_trae_la_foto_del_producto_y_la_musica(self):
        html = self.entrar(self.dueno).get('/publicaciones/generar-con-ia/').content.decode()
        for marca in ('Foto de tu producto', 'Que la IA la mejore', 'Usarla tal cual', 'data-cp="ci"', 'data-cp="ct-c"',
                      'data-cp="ct-r"', 'data-cm="ci"', 'data-cm="ct-r"', 'name="ci_cm_si"', 'Subir música',
                      'Crear música con IA', '/static/js/whatsapp/crear_ia_referencias.js?v1.2',
                      'data-ci-medio-caja', 'name="ci_medio"',
                      '/static/css/whatsapp/crear_ia_referencias.css?v1.0', crear_con_ia.TEXTO_PRODUCTO_SIN_EDICION,
                      musica_crear_ia.TEXTO_NO_DISPONIBLE):
            self.assertIn(marca, html)
        self.assertIn('data-cp-sin-edicion', html)
        self.assertNotIn('Costo estimado', html[html.index('data-cm="ci"'):])
        self.assertNotIn('data-cm-precio', html)

    def test_subir_fotos_del_producto_valida_cantidad_tipo_y_contenido(self):
        tokens = self.productos((200, 80, 40), (40, 160, 90))
        self.assertEqual(len(tokens), 2)
        self.assertIsNotNone(crear_con_ia.imagen_pendiente(self.dueno, tokens[0]))
        muchas = [SimpleUploadedFile(f'f{n}.jpg', jpeg(), content_type='image/jpeg') for n in range(5)]
        self.assertEqual(self.post({'action': 'producto_subir', 'fotos': muchas}).json()['message'],
                         crear_con_ia.TEXTO_PRODUCTOS_CANTIDAD)
        self.assertEqual(self.post({'action': 'producto_subir'}).json()['message'], crear_con_ia.TEXTO_PRODUCTOS_CANTIDAD)
        gif = SimpleUploadedFile('anim.gif', b'GIF89a' + b'0' * 40, content_type='image/gif')
        falsa = SimpleUploadedFile('falsa.jpg', b'no soy una imagen', content_type='image/jpeg')
        buena = SimpleUploadedFile('buena.jpg', jpeg(), content_type='image/jpeg')
        self.assertIn('«anim.gif» no sirve', self.post({'action': 'producto_subir', 'fotos': [buena, gif]}).json()['message'])
        self.assertIn('«falsa.jpg» no sirve', self.post({'action': 'producto_subir', 'fotos': [falsa]}).json()['message'])
        with self.assertRaises(crear_con_ia.ErrorIA):
            crear_con_ia.leer_productos(json.dumps([f'TokenValidoDeProducto{n:03d}' for n in range(5)]))
        self.assertEqual(crear_con_ia.leer_productos('no es json'), [])

    def test_mejorar_con_magnific_edita_con_las_fotos_como_referencia(self):
        self.con_magnific()
        tokens = self.productos((200, 80, 40), (40, 160, 90))
        with mock.patch(MINIMAX, return_value=[jpeg(), jpeg()]) as pedir:
            datos = self.post({'action': 'ia_variantes', 'escena': '', 'variantes': '2', 'tipo': 'publicacion',
                               'productos': json.dumps(tokens)}).json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(len(datos['imagenes']), 2)
        self.assertNotIn(datos['imagenes'][0]['token'], tokens)
        clave, prompt, proporcion, n = pedir.call_args.args[:4]
        self.assertEqual((clave.pk, proporcion, n), (self.clave_imagen.pk, '4:5', 2))
        self.assertIn('Keep the product exactly recognizable', prompt)
        self.assertIn('2 input images', prompt)
        self.assertIn(crear_con_ia.ESCENA_PRODUCTO, prompt)
        entradas = pedir.call_args.kwargs['imagen_entrada']
        self.assertEqual(entradas, crear_con_ia.referencias_de(self.dueno, tokens))
        consumo = ConsumoTokenIA.objects.get(pk__in=datos['consumos'])
        self.assertEqual((consumo.accion, consumo.unidad), ('editar_imagen', 'imagen'))
        self.assertIn('[Imagen de entrada 2:', consumo.prompt_full)

    def test_si_la_clave_no_edita_vuelve_la_foto_tal_cual_sin_gastar_ia(self):
        tokens = self.productos()
        with mock.patch(MINIMAX) as pedir:
            datos = self.post({'action': 'ia_variantes', 'escena': 'mesa', 'tipo': 'publicacion',
                               'productos': json.dumps(tokens)}).json()
            reel = self.post({'action': 'tipos_imagen', 'tipo': 'reel', 'escena': 'mesa',
                              'productos': json.dumps(tokens)}).json()
        pedir.assert_not_called()
        self.assertTrue(datos['tal_cual'])
        self.assertEqual([i['token'] for i in datos['imagenes']], tokens)
        self.assertEqual(datos['aviso'], crear_con_ia.TEXTO_PRODUCTO_SIN_EDICION)
        self.assertEqual((reel['imagen']['token'], reel['imagen']['tal_cual']), (tokens[0], True))
        self.assertFalse(ConsumoTokenIA.objects.filter(unidad='imagen').exists())
        vencida = self.post({'action': 'ia_variantes', 'escena': 'mesa',
                             'productos': json.dumps(['TokenQueYaNoExiste0000001'])}).json()
        self.assertEqual(vencida['message'], crear_con_ia.TEXTO_PRODUCTO_VENCIDO)

    def test_cada_diapositiva_parte_de_su_foto(self):
        self.con_magnific()
        tokens = self.productos((200, 80, 40), (40, 160, 90))
        with mock.patch(MINIMAX, return_value=[jpeg()]) as pedir:
            datos = self.post({'action': 'tipos_imagen', 'tipo': 'carrusel', 'escena': 'Mesa de madera',
                               'productos': json.dumps(tokens), 'indice': '3'}).json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(pedir.call_args.kwargs['imagen_entrada'], crear_con_ia.referencias_de(self.dueno, tokens[1:]))
        self.assertIn('carousel series', pedir.call_args.args[1])
        self.assertIn('the product in the input image', pedir.call_args.args[1])

    def test_los_textos_saben_que_hay_foto_del_producto(self):
        with mock.patch(LLAMAR, return_value=(TEXTO, 10, 10)) as llamar:
            self.post({'action': 'ia_textos', 'idea': 'mejora esta foto y promociona dos por uno', 'productos': '1'})
            self.post({'action': 'ia_textos', 'idea': 'promo', 'productos': 'x'})
        self.assertIn('subió una foto de su producto', str(llamar.call_args_list[0]))
        self.assertIn('«2x1»', str(llamar.call_args_list[0]))
        self.assertNotIn('subió una foto', str(llamar.call_args_list[-1]))
        self.assertEqual(crear_con_ia.cantidad_productos('9'), crear_con_ia.MAX_PRODUCTOS)

    def test_la_foto_del_producto_se_anima_sin_gastar_ia_de_imagenes(self):
        token = self.productos()[0]
        with mock.patch(MINIMAX) as pedir, \
                mock.patch('agents_ai.generacion_video.crear_tarea', return_value='tarea-foto') as crear:
            datos = self.post({'action': 'video_animar', 'imagen_ia': token, 'segundos': '5'}).json()
        self.assertFalse(datos['error'], datos)
        pedir.assert_not_called()
        self.assertEqual(crear.call_args.args[0].pk, self.clave_video.pk)
        self.assertTrue(crear.call_args.kwargs['imagen_inicial'])
        self.assertFalse(ConsumoTokenIA.objects.filter(unidad='imagen').exists())


@override_settings(MEDIA_ROOT=MEDIOS)
class MusicaTest(BaseTiposIA):
    def setUp(self):
        super().setUp()
        self.redis = RedisFalso()
        parche = mock.patch.object(estado_compartido, '_conexion', return_value=self.redis)
        parche.start()
        self.addCleanup(parche.stop)

    def con_magnific_video(self):
        self.clave_video.proveedor, self.clave_video.modelo = magnific.PROVEEDOR_MAGNIFIC, magnific.MODELO_VIDEO
        self.clave_video.save()

    def pista(self, origen='ia'):
        ruta = default_storage.save(f'{musica_crear_ia.DIR_MUSICA}/pista.m4a', ContentFile(b'\x00\x00\x00\x18ftypM4A ' + b'0' * 64))
        return musica_crear_ia._guardar(self.dueno, ruta, musica_crear_ia.NOMBRE_IA, 30, origen), ruta

    def test_crear_musica_con_ia_usa_magnific_y_registra_su_consumo(self):
        self.con_magnific_video()
        with mock.patch('agents_ai.providers.magnific.musica', return_value=b'RIFFpista') as pedir, \
                mock.patch.object(musica_crear_ia, '_a_m4a', return_value=(b'm4a', 30)) as convertir:
            datos = self.post({'action': 'musica_ia', 'idea': 'Promo 2x1 en hamburguesas', 'animo': 'alegre'}).json()
        self.assertFalse(datos['error'], datos)
        apikey, prompt, evitar = pedir.call_args.args
        self.assertEqual((apikey, pedir.call_args.kwargs['uso']), (self.clave_video.descripcion, 'video'))
        self.assertIn('Promo 2x1 en hamburguesas', prompt)
        self.assertIn('vocals', evitar)
        convertir.assert_called_once_with(b'RIFFpista')
        musica = datos['musica']
        self.assertEqual((musica['nombre'], musica['segundos']), (musica_crear_ia.NOMBRE_IA, 30))
        self.assertTrue(musica['url'].endswith('.m4a'))
        self.assertIsNone(datos['costo'])
        consumo = ConsumoTokenIA.objects.get(pk__in=datos['consumos'])
        self.assertEqual((consumo.modelo, consumo.unidad, consumo.accion, int(consumo.unidades)),
                         (magnific.MODELO_MUSICA, 'segundo', 'generar_musica', 30))
        self.assertEqual(float(consumo.costo_usd), 0.06)
        self.assertEqual(consumos_crear_ia.resumen([consumo.pk])['lineas'][0]['tipo'], 'Música')
        self.assertEqual(musica_crear_ia.buscar(self.dueno, musica['token'])['origen'], 'ia')
        self.assertIsNone(musica_crear_ia.buscar(self.supervisor, musica['token']))

    def test_sin_clave_de_magnific_o_con_tope_no_se_crea_musica(self):
        with mock.patch('agents_ai.providers.magnific.musica') as pedir:
            sin_clave = self.post({'action': 'musica_ia', 'idea': 'promo'}).json()
            self.con_magnific_video()
            with mock.patch.object(estado_compartido, 'incr', return_value=musica_crear_ia.MAX_MUSICAS_DIA + 1):
                tope = self.post({'action': 'musica_ia', 'idea': 'promo'}).json()
            asesor = self.post({'action': 'musica_ia', 'idea': 'promo'}, self.asesor).json()
        pedir.assert_not_called()
        self.assertEqual(sin_clave['message'], musica_crear_ia.TEXTO_NO_DISPONIBLE)
        self.assertEqual(tope['message'], musica_crear_ia.TEXTO_MUCHAS)
        self.assertTrue(asesor['error'])
        with mock.patch('agents_ai.providers.magnific.musica', side_effect=magnific.ErrorMagnific('contenido')):
            rechazo = self.post({'action': 'musica_ia', 'idea': 'promo'}).json()
        self.assertEqual(rechazo['message'], musica_crear_ia.TEXTO_CONTENIDO)
        self.assertFalse(ConsumoTokenIA.objects.filter(modelo=magnific.MODELO_MUSICA).exists())

    def test_crear_un_efecto_de_sonido_usa_la_clave_de_magnific_y_registra_su_consumo(self):
        self.con_magnific_video()
        with mock.patch('agents_ai.providers.magnific.efecto', return_value=b'ID3efecto') as pedir, \
                mock.patch.object(musica_crear_ia, '_a_m4a', return_value=(b'm4a', 6)):
            datos = self.post({'action': 'efecto_ia', 'descripcion': 'Aplausos de un público pequeño', 'segundos': '6', 'bucle': '1'}).json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(pedir.call_args.args, (self.clave_video.descripcion, 'Aplausos de un público pequeño', 6.0, True))
        self.assertEqual(pedir.call_args.kwargs['uso'], 'video')
        efecto = datos['musica']
        self.assertEqual((efecto['nombre'], efecto['segundos']), ('Aplausos de un público pequeño', 6))
        consumo = ConsumoTokenIA.objects.get(pk__in=datos['consumos'])
        self.assertEqual((consumo.modelo, consumo.unidad, consumo.accion, int(consumo.unidades)),
                         (magnific.MODELO_EFECTO, 'segundo', 'generar_efecto_sonido', 6))
        self.assertEqual(float(consumo.costo_usd), 0.06)
        self.assertEqual(musica_crear_ia.buscar(self.dueno, efecto['token'])['origen'], 'efecto')
        self.assertIsNone(musica_crear_ia.buscar(self.supervisor, efecto['token']))
        with mock.patch('agents_ai.providers.magnific.efecto') as nada:
            vacio = self.post({'action': 'efecto_ia', 'descripcion': '   ', 'segundos': '6'}).json()
            asesor = self.post({'action': 'efecto_ia', 'descripcion': 'lluvia'}, self.asesor).json()
        nada.assert_not_called()
        self.assertEqual(vacio['message'], musica_crear_ia.TEXTO_SIN_EFECTO)
        self.assertTrue(asesor['error'])
        with mock.patch('agents_ai.providers.magnific.efecto', return_value=b'x') as largo, \
                mock.patch.object(musica_crear_ia, '_a_m4a', return_value=(b'm4a', 22)):
            self.post({'action': 'efecto_ia', 'descripcion': 'trueno', 'segundos': '99'})
        self.assertEqual(largo.call_args.args[2], 22.0)

    def test_crear_una_voz_en_off_cuenta_bloques_y_respeta_el_tope_de_caracteres(self):
        self.con_magnific_video()
        guion = 'Hola, bienvenidos a nuestra tienda.'
        with mock.patch('agents_ai.providers.magnific.voz', return_value=b'ID3voz') as pedir, \
                mock.patch.object(musica_crear_ia, '_a_m4a', return_value=(b'm4a', 4)):
            datos = self.post({'action': 'voz_ia', 'guion': guion, 'voz': 'hombre', 'velocidad': '1,1'}).json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(pedir.call_args.args, (self.clave_video.descripcion, guion, 'pNInz6obpgDQGcFmaJgB', 1.1))
        self.assertEqual(datos['musica']['nombre'], 'Voz: ' + guion[:30])
        consumo = ConsumoTokenIA.objects.get(pk__in=datos['consumos'])
        self.assertEqual((consumo.modelo, consumo.accion, int(consumo.unidades)), (magnific.MODELO_VOZ, 'generar_voz_en_off', 4))
        self.assertEqual(float(consumo.costo_usd), 0.012)
        self.assertEqual(musica_crear_ia.buscar(self.dueno, datos['musica']['token'])['origen'], 'voz')
        self.assertEqual(consumos_crear_ia.resumen([consumo.pk])['lineas'][0]['tipo'], 'Voz en off')
        with mock.patch('agents_ai.providers.magnific.voz') as nada:
            vacio = self.post({'action': 'voz_ia', 'guion': '  '}).json()
            largo = self.post({'action': 'voz_ia', 'guion': 'a' * (musica_crear_ia.MAX_CARACTERES_VOZ + 1)}).json()
            asesor = self.post({'action': 'voz_ia', 'guion': guion}, self.asesor).json()
        nada.assert_not_called()
        self.assertEqual(vacio['message'], musica_crear_ia.TEXTO_SIN_GUION)
        self.assertEqual(largo['message'], musica_crear_ia.TEXTO_GUION_LARGO)
        self.assertTrue(asesor['error'])
        self.assertIn('2 bloques', musica_crear_ia.texto_pasara_voz(self.dueno, 15))
        self.assertIn('≈$0,006', musica_crear_ia.texto_pasara_voz(self.root, 15))
        self.assertNotIn('Costo estimado', musica_crear_ia.texto_pasara_voz(self.dueno, 15))
        self.assertEqual(musica_crear_ia.bloques_de_voz('x' * 11), 2)

    def test_el_guion_con_ia_sale_limpio_sin_gastar_voz(self):
        propuesta = {'titulo': 't', 'texto': 'Hola 😀 amigos, hoy dos por uno en hamburguesas. #oferta #promo', 'idea_imagen': ''}
        with mock.patch.object(crear_con_ia, 'proponer', return_value=propuesta) as texto:
            datos = self.post({'action': 'guion_ia', 'idea': 'promo 2x1'}).json()
            vacio = self.post({'action': 'guion_ia', 'idea': ''}).json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(datos['guion'], 'Hola amigos, hoy dos por uno en hamburguesas.')
        self.assertIn('promo 2x1', texto.call_args.args[2])
        self.assertTrue(vacio['error'])
        self.assertFalse(ConsumoTokenIA.objects.filter(modelo=magnific.MODELO_VOZ).exists())

    def test_lo_que_pasara_del_efecto_muestra_el_costo_solo_al_superusuario(self):
        self.assertNotIn('Costo estimado', musica_crear_ia.texto_pasara_efecto(self.dueno))
        self.assertIn('≈$0,01 por segundo de sonido (sin confirmar)', musica_crear_ia.texto_pasara_efecto(self.root))
        self.assertIn('pasara_efecto', musica_crear_ia.contexto(self.dueno))

    def test_lo_que_pasara_muestra_el_costo_solo_al_superusuario(self):
        self.assertEqual(musica_crear_ia.contexto(self.dueno)['precio'], '')
        self.assertEqual(musica_crear_ia.contexto(self.root)['precio'], 0.06)
        self.assertNotIn('Costo estimado', musica_crear_ia.texto_pasara(self.dueno))
        self.assertIn('30 s', musica_crear_ia.texto_pasara(self.dueno))
        self.assertIn('≈$0,06 por pista (sin confirmar)', musica_crear_ia.texto_pasara(self.root))

    def test_subir_musica_pide_derechos_y_valida_el_archivo(self):
        wav = SimpleUploadedFile('cancion.wav', b'RIFF0000WAVE', content_type='audio/wav')
        self.assertEqual(self.post({'action': 'musica_subir', 'musica': wav, 'derechos': '1'}).json()['message'],
                         'Sube la música en MP3 o M4A.')
        self.assertEqual(self.post({'action': 'musica_subir', 'derechos': '1'}).json()['message'],
                         musica_crear_ia.TEXTO_SIN_ARCHIVO)
        with mock.patch.object(planificador, 'validar_musica', return_value=('mp3', 25, 'cancion.mp3')):
            sin_derechos = self.post({'action': 'musica_subir', 'musica': SimpleUploadedFile('cancion.mp3', b'ID3x')}).json()
            datos = self.post({'action': 'musica_subir', 'derechos': '1',
                               'musica': SimpleUploadedFile('cancion.mp3', b'ID3x')}).json()
        self.assertEqual(sin_derechos['message'], planificador.TEXTO_FALTA_DERECHOS)
        self.assertFalse(datos['error'], datos)
        self.assertEqual((datos['musica']['nombre'], datos['musica']['segundos']), ('cancion.mp3', 25))
        self.assertEqual(datos['consumos'], [])

    def test_el_reel_con_video_lleva_la_musica_mezclada(self):
        ruta_video = default_storage.save('planificador/video_base/clip.mp4', ContentFile(MP4))
        token_video = 'TokenDeVideoDelReel00001'
        crear_con_ia.recordar_variante(self.dueno, token_video, jpeg(1080, 1920), 'video', (), ruta_video)
        token_musica, ruta_musica = self.pista()
        ordenes = []

        def ffmpeg(orden, timeout):
            ordenes.append(orden)
            with open(orden[-1], 'wb') as salida:
                salida.write(MP4)
            return SimpleNamespace(returncode=0)

        with mock.patch('whatsapp.crear_con_ia.video_final', return_value=MP4), \
                mock.patch('whatsapp.reel.sondear_video', return_value=VERTICAL), \
                mock.patch('whatsapp.reel.sondear_audio', return_value=None), \
                mock.patch('whatsapp.reel.ejecutar_en_grupo', side_effect=ffmpeg):
            respuesta_ = self.post({'action': 'reel_enviar', 'modo': 'ia', 'imagen_ia': token_video,
                                    'musica': token_musica, 'datos_arte': json.dumps({'titulo_arte': 'Así nace tu café'}),
                                    'arte_diseno': json.dumps({'posicion': 'arriba'}), 'cuentas': [self.sesion.pk],
                                    'programada_para': fecha()}).json()
        self.assertFalse(respuesta_[0]['error'], respuesta_)
        self.assertEqual(len(ordenes), 1)
        self.assertIn(default_storage.path(ruta_musica), ordenes[0])
        self.assertNotIn('amix', ordenes[0][ordenes[0].index('-filter_complex') + 1])
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual(pieza.datos_ia['arte']['musica'], {'nombre': musica_crear_ia.NOMBRE_IA, 'origen': 'ia',
                                                            'segundos': 30})
        crear_con_ia.recordar_variante(self.dueno, token_video, jpeg(1080, 1920), 'video', (), ruta_video)
        with mock.patch('whatsapp.crear_con_ia.video_final', return_value=MP4):
            vencida = self.post({'action': 'reel_enviar', 'modo': 'ia', 'imagen_ia': token_video,
                                 'musica': 'TokenDeMusicaQueNoExiste01', 'cuentas': [self.sesion.pk],
                                 'programada_para': fecha()}).json()
        self.assertEqual(vencida[0]['message'], musica_crear_ia.TEXTO_VENCIDA)

    def test_la_historia_con_video_arma_el_mp4_con_musica_y_sigue_siendo_historia(self):
        ruta_video = default_storage.save('planificador/video_base/historia.mp4', ContentFile(MP4))
        token_video = 'TokenDeVideoDeHistoria001'
        crear_con_ia.recordar_variante(self.dueno, token_video, jpeg(1080, 1920), 'video', (), ruta_video)
        token_musica, _ruta = self.pista()

        def ffmpeg(orden, timeout):
            with open(orden[-1], 'wb') as salida:
                salida.write(MP4)
            return SimpleNamespace(returncode=0)

        with mock.patch('whatsapp.crear_con_ia.video_final', return_value=MP4) as final, \
                mock.patch('whatsapp.reel.sondear_video', return_value=VERTICAL), \
                mock.patch('whatsapp.reel.sondear_audio', return_value=None), \
                mock.patch('whatsapp.reel.ejecutar_en_grupo', side_effect=ffmpeg) as ejecutar:
            respuesta_ = self.post({'action': 'enviar', 'tipo': 'historia', 'medio': 'video', 'imagen_ia': token_video,
                                    'musica': token_musica, 'datos_arte': json.dumps({'titulo_arte': 'Promo 2x1'}),
                                    'arte_diseno': json.dumps({'posicion': 'arriba'}), 'cuentas': [self.sesion.pk],
                                    'programada_para': fecha()}).json()
        self.assertFalse(respuesta_[0]['error'], respuesta_)
        self.assertEqual((final.call_args.args[1], final.call_args.args[5]), (ruta_video, 'historia'))
        ejecutar.assert_called_once()
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual(pieza.tipo, 'historia')
        self.assertTrue(pieza.video_subido)
        self.assertEqual(pieza.datos_ia['arte']['video_base'], ruta_video)
        self.assertEqual(pieza.datos_ia['arte']['musica']['origen'], 'ia')

    def test_si_ffmpeg_falla_no_se_envia(self):
        token_musica, _ruta = self.pista()
        with mock.patch('whatsapp.reel.sondear_video', return_value=VERTICAL), \
                mock.patch('whatsapp.reel.sondear_audio', return_value=('mp4', 7.0, 'aac')), \
                mock.patch('whatsapp.reel.ejecutar_en_grupo', return_value=SimpleNamespace(returncode=1)) as ejecutar:
            with self.assertRaises(crear_con_ia.ErrorIA) as error:
                musica_crear_ia.mezclar(self.dueno, MP4, token_musica)
        self.assertEqual(str(error.exception), musica_crear_ia.TEXTO_MEZCLA)
        self.assertIn('amix', ' '.join(ejecutar.call_args.args[0]))

    def test_el_reel_con_fotos_guarda_la_musica_en_la_pieza(self):
        fotos = [self.subir(), self.subir(), self.subir()]
        token_musica, _ruta = self.pista()
        with mock.patch.object(planificador, 'validar_musica', return_value=('m4a', 30, 'Música con IA.m4a')):
            respuesta_ = self.post({'action': 'reel_enviar', 'modo': 'fotos', 'fotos': json.dumps(fotos),
                                    'gancho': 'Así nace tu café', 'frase_1': 'Grano tostado',
                                    'frase_2': 'Molido al momento', 'cierre': 'Café Aurora', 'musica': token_musica,
                                    'cuentas': [self.sesion.pk], 'programada_para': fecha()}).json()
        self.assertFalse(respuesta_[0]['error'], respuesta_)
        pieza = PublicacionProgramada.objects.get()
        self.assertTrue(pieza.musica.name.endswith('.m4a'))
        self.assertEqual(pieza.guion['musica_nombre'], 'Música con IA.m4a')
        self.assertEqual(pieza.guion['derechos']['usuario'], self.dueno.pk)

    def test_la_pista_descargada_se_convierte_a_m4a(self):
        def ffmpeg(orden, timeout):
            with open(orden[-1], 'wb') as salida:
                salida.write(b'm4a')
            return SimpleNamespace(returncode=0)

        crudo, segundos = musica_crear_ia._a_m4a(b'RIFFpista', ejecutar=ffmpeg, sondear=lambda _r: ('mp4', 29.6, 'aac'))
        self.assertEqual((crudo, segundos), (b'm4a', 30))
        with self.assertRaises(crear_con_ia.ErrorIA):
            musica_crear_ia._a_m4a(b'nada', ejecutar=ffmpeg, sondear=lambda _r: None)
        orden = musica_crear_ia.comando_audio('/e', '/s.m4a')
        self.assertEqual(orden[orden.index('-c:a') + 1], 'aac')
        self.assertIn('-vn', orden)
