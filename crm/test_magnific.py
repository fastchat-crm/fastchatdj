"""Magnific como proveedor de imágenes (FLUX.2 Pro) y video (Kling 2.6 Pro), sin red: todo HTTP va simulado y la clave
es de prueba. Cubre el cliente (`agents_ai/providers/magnific.py`), su registro, `generacion_imagen` y
`generacion_video` con una clave de Magnific, las capacidades, el precio y «Usar para»."""
import io
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase, TestCase  # noqa: E402

from agents_ai import generacion_imagen, generacion_video  # noqa: E402
from agents_ai.providers import magnific  # noqa: E402

CLAVE_PRUEBA = 'clave-de-prueba-123'


def png(ancho=64, alto=64):
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), (200, 30, 30)).save(salida, format='PNG')
    return salida.getvalue()


def respuesta(http=200, datos=None):
    r = mock.Mock(status_code=http)
    r.json.return_value = datos if datos is not None else {}
    return r


def clave(modelo=magnific.MODELO_IMAGEN, proveedor=magnific.PROVEEDOR_MAGNIFIC):
    return SimpleNamespace(id=7, proveedor=proveedor, modelo=modelo, descripcion=CLAVE_PRUEBA, base_url='')


@mock.patch('agents_ai.providers.magnific.exigir_clave', lambda valor, **_k: valor)
class ClienteTest(SimpleTestCase):
    def test_cada_llamada_pasa_por_el_control_con_su_uso(self):
        usos = []
        datos = {'data': {'task_id': 't', 'status': 'CREATED'}}
        with mock.patch('agents_ai.providers.magnific.exigir_clave', lambda valor, uso: usos.append(uso)), \
                mock.patch('agents_ai.providers.magnific.requests.request', return_value=respuesta(datos=datos)):
            magnific.crear_tarea(CLAVE_PRUEBA, magnific.MODELO_IMAGEN, {'prompt': 'x'})
            magnific.crear_tarea(CLAVE_PRUEBA, magnific.MODELO_VIDEO, {'prompt': 'x', 'duration': '5'})
            magnific.consultar_tarea(CLAVE_PRUEBA, magnific.MODELO_IMAGEN, 't')
        self.assertEqual(usos, ['imagenes', 'video', 'consulta'])

    def test_crear_tarea_usa_la_ruta_y_la_cabecera_de_la_documentacion(self):
        with mock.patch('agents_ai.providers.magnific.requests.request',
                        return_value=respuesta(datos={'data': {'task_id': 'abc-123', 'status': 'CREATED'}})) as pedir:
            tarea = magnific.crear_tarea(CLAVE_PRUEBA, magnific.MODELO_IMAGEN, {'prompt': 'hola'})
        self.assertEqual(tarea, 'abc-123')
        metodo, url = pedir.call_args.args
        self.assertEqual((metodo, url), ('POST', 'https://api.magnific.com/v1/ai/text-to-image/flux-2-pro'))
        opciones = pedir.call_args.kwargs
        self.assertEqual(opciones['headers']['x-magnific-api-key'], CLAVE_PRUEBA)
        self.assertFalse(opciones['allow_redirects'])

    def test_consultar_tarea_de_video_usa_la_ruta_de_kling_v2_6(self):
        datos = {'data': {'task_id': 't1', 'status': 'COMPLETED',
                          'generated': ['https://ai-statics.freepik.com/x/video.mp4', 'https://malo.example/v.mp4']}}
        with mock.patch('agents_ai.providers.magnific.requests.request', return_value=respuesta(datos=datos)) as pedir:
            estado, enlaces = magnific.consultar_tarea(CLAVE_PRUEBA, magnific.MODELO_VIDEO, 't1')
        self.assertEqual(pedir.call_args.args[1], 'https://api.magnific.com/v1/ai/image-to-video/kling-v2-6/t1')
        self.assertEqual((estado, enlaces), ('listo', ['https://ai-statics.freepik.com/x/video.mp4']))

    def test_estados_en_curso_y_fallido(self):
        for estado in ('CREATED', 'IN_PROGRESS'):
            with mock.patch('agents_ai.providers.magnific.requests.request',
                            return_value=respuesta(datos={'data': {'task_id': 't', 'status': estado}})):
                self.assertEqual(magnific.consultar_tarea(CLAVE_PRUEBA, magnific.MODELO_IMAGEN, 't'), ('en_curso', []))
        with mock.patch('agents_ai.providers.magnific.requests.request',
                        return_value=respuesta(datos={'data': {'task_id': 't', 'status': 'FAILED'}})):
            with self.assertRaises(magnific.ErrorMagnific) as error:
                magnific.consultar_tarea(CLAVE_PRUEBA, magnific.MODELO_IMAGEN, 't')
        self.assertEqual(error.exception.categoria, 'tarea')

    def test_errores_http_sin_la_clave(self):
        for http, categoria in ((401, 'autenticacion'), (402, 'saldo'), (429, 'cuota'), (400, 'parametros'),
                                (503, 'error')):
            with mock.patch('agents_ai.providers.magnific.requests.request', return_value=respuesta(http)):
                with self.assertRaises(magnific.ErrorMagnific) as error:
                    magnific.crear_tarea(CLAVE_PRUEBA, magnific.MODELO_IMAGEN, {'prompt': 'x'})
            self.assertEqual((error.exception.categoria, error.exception.codigo), (categoria, http))
            self.assertNotIn(CLAVE_PRUEBA, str(error.exception))

    def test_id_de_tarea_raro_se_rechaza(self):
        with mock.patch('agents_ai.providers.magnific.requests.request',
                        return_value=respuesta(datos={'data': {'task_id': '../../x', 'status': 'CREATED'}})):
            with self.assertRaises(magnific.ErrorMagnific):
                magnific.crear_tarea(CLAVE_PRUEBA, magnific.MODELO_IMAGEN, {'prompt': 'x'})

    def test_solo_descarga_de_dominios_permitidos(self):
        self.assertTrue(magnific.resultado_permitido('https://ai-statics.freepik.com/a.jpg'))
        self.assertTrue(magnific.resultado_permitido('https://cdn.magnific.com/a.jpg'))
        for malo in ('http://ai-statics.freepik.com/a.jpg', 'https://freepik.com.malo.example/a.jpg',
                     'https://usuario@ai-statics.freepik.com/a.jpg', 'https://127.0.0.1/a.jpg'):
            self.assertFalse(magnific.resultado_permitido(malo), malo)
        with self.assertRaises(magnific.ErrorMagnific):
            magnific.descargar('https://malo.example/a.jpg', CLAVE_PRUEBA)

    def test_imagen_espera_y_descarga(self):
        secuencia = [respuesta(datos={'data': {'task_id': 't9', 'status': 'CREATED'}}),
                     respuesta(datos={'data': {'task_id': 't9', 'status': 'IN_PROGRESS'}}),
                     respuesta(datos={'data': {'task_id': 't9', 'status': 'COMPLETED',
                                               'generated': ['https://ai-statics.freepik.com/t9.png']}})]
        descarga = mock.Mock(status_code=200)
        descarga.raw.read.return_value = png()
        dormidas = []
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=secuencia) as pedir, \
                mock.patch('agents_ai.providers.magnific.requests.get', return_value=descarga) as bajar:
            crudo = magnific.imagen(CLAVE_PRUEBA, 'un café', '4:5', dormir=dormidas.append)
        self.assertEqual(crudo, png())
        self.assertEqual(pedir.call_args_list[0].kwargs['json'],
                         {'prompt': 'un café', 'width': 1024, 'height': 1280, 'prompt_upsampling': False})
        self.assertEqual(dormidas, [magnific.PAUSA_CONSULTA_SEG])
        self.assertFalse(bajar.call_args.kwargs['allow_redirects'])

    def test_imagen_que_no_termina_corta_por_tiempo(self):
        en_curso = respuesta(datos={'data': {'task_id': 't', 'status': 'IN_PROGRESS'}})
        with mock.patch('agents_ai.providers.magnific.requests.request', return_value=en_curso), \
                mock.patch('agents_ai.providers.magnific.time.monotonic', side_effect=[0, 0, 999]):
            with self.assertRaises(magnific.ErrorMagnific) as error:
                magnific.imagen(CLAVE_PRUEBA, 'x', '1:1', espera_seg=10, dormir=lambda _s: None)
        self.assertEqual(error.exception.categoria, 'conexion')

    def test_cuerpo_de_video_y_duracion(self):
        self.assertEqual(magnific.cuerpo_video('mar', 4, '9:16'),
                         {'prompt': 'mar', 'duration': '5', 'aspect_ratio': 'social_story_9_16', 'generate_audio': False})
        self.assertEqual(magnific.cuerpo_video('mar', 8, '16:9')['duration'], '10')
        self.assertEqual(magnific.cuerpo_video('mar', 15, '1:1')['aspect_ratio'], 'square_1_1')
        with self.assertRaises(magnific.ErrorMagnific):
            magnific.cuerpo_imagen('x', '5:7')


class RegistroTest(SimpleTestCase):
    def test_proveedor_modelos_capacidades_y_precio(self):
        from agents_ai.providers import PROVEEDOR_ID_TO_NAME, get_provider, listar_modelos_disponibles
        from agents_ai.providers.capacidades import es_modelo_imagen, es_modelo_video, no_responde_chat
        from crm import costos_ia
        from crm.models import PROVEEDOR_CHOICES
        self.assertIn((10, 'MAGNIFIC'), PROVEEDOR_CHOICES)
        self.assertEqual(PROVEEDOR_ID_TO_NAME[10], 'magnific')
        self.assertIsInstance(get_provider(10), magnific.MagnificProvider)
        self.assertEqual([m for m, _t in listar_modelos_disponibles(10)], [magnific.MODELO_IMAGEN, magnific.MODELO_VIDEO])
        self.assertTrue(es_modelo_imagen(magnific.MODELO_IMAGEN) and es_modelo_video(magnific.MODELO_VIDEO))
        self.assertTrue(no_responde_chat(magnific.MODELO_IMAGEN) and no_responde_chat(magnific.MODELO_VIDEO))
        self.assertEqual(costos_ia.precio_por_unidad(magnific.MODELO_IMAGEN, 'imagen'), 0.05)
        self.assertEqual(costos_ia.precio_por_unidad(magnific.MODELO_VIDEO, 'segundo'), 0.045)
        self.assertEqual(costos_ia.texto_precio_imagen(magnific.MODELO_IMAGEN), '0,05')
        self.assertEqual(costos_ia.texto_precio_imagen('image-01'), '0,0035')

    def test_no_responde_chats(self):
        with self.assertRaises(Exception):
            get = magnific.MagnificProvider().get_llm
            get(CLAVE_PRUEBA, magnific.MODELO_IMAGEN, 10)

    def test_usar_para_reconoce_los_modelos_de_magnific(self):
        from crm import view_centro_ia_usar_para as usar_para
        self.assertEqual(usar_para._proveedor_del_modelo(magnific.MODELO_VIDEO), 10)
        self.assertEqual(usar_para._proveedor_del_modelo('image-01'), 9)
        self.assertEqual(usar_para.modelos(clave(), 'video'), [(magnific.MODELO_VIDEO, magnific.MODELO_VIDEO)])
        self.assertEqual(usar_para.modelos(clave(magnific.MODELO_VIDEO), 'imagenes'),
                         [(magnific.MODELO_IMAGEN, magnific.MODELO_IMAGEN)])


@mock.patch('agents_ai.generacion_imagen.exigir_clave', lambda *a, **k: None)
class GeneracionImagenTest(SimpleTestCase):
    def test_clave_de_magnific_genera_jpeg(self):
        with mock.patch('agents_ai.providers.magnific.imagen', return_value=png(80, 100)) as pedir:
            imagenes = generacion_imagen.solicitar_imagenes(clave(), 'una taza', '4:5', 2)
        self.assertEqual(len(imagenes), 2)
        self.assertTrue(all(i[:3] == b'\xff\xd8\xff' for i in imagenes))
        self.assertEqual(pedir.call_args.args, (CLAVE_PRUEBA, 'una taza', '4:5'))

    def test_error_de_magnific_con_su_nombre_y_sin_la_clave(self):
        with mock.patch('agents_ai.providers.magnific.imagen',
                        side_effect=magnific.ErrorMagnific('autenticacion', 401)):
            with self.assertRaises(generacion_imagen.ErrorImagen) as error:
                generacion_imagen.solicitar_imagen(clave(), 'x')
        self.assertEqual(str(error.exception), 'Magnific rechazó la clave. (código 401)')
        self.assertEqual(error.exception.categoria, 'autenticacion')
        self.assertNotIn(CLAVE_PRUEBA, str(error.exception))

    def test_minimax_conserva_sus_mensajes(self):
        self.assertEqual(str(generacion_imagen.ErrorImagen('autenticacion')), 'MiniMax rechazó la clave.')

    def test_clave_de_video_o_de_otro_proveedor_no_sirve(self):
        for otra in (clave(magnific.MODELO_VIDEO), clave(proveedor=2)):
            with self.assertRaises(generacion_imagen.ErrorImagen) as error:
                generacion_imagen.solicitar_imagen(otra, 'x')
            self.assertEqual(error.exception.categoria, 'configuracion')
        self.assertTrue(generacion_imagen.es_clave_de_imagenes(clave()))
        self.assertTrue(generacion_imagen.es_clave_de_imagenes(clave('image-01', 9)))


@mock.patch('agents_ai.generacion_video.exigir_clave', lambda *a, **k: None)
class GeneracionVideoTest(SimpleTestCase):
    def test_crear_y_consultar_con_magnific(self):
        video = clave(magnific.MODELO_VIDEO)
        self.assertTrue(generacion_video.soporta_prueba(magnific.MODELO_VIDEO))
        with mock.patch('agents_ai.providers.magnific.crear_tarea', return_value='v1') as crear:
            self.assertEqual(generacion_video.crear_tarea(video, 'olas', 6, '768P'), 'v1')
        self.assertEqual(crear.call_args.args, (CLAVE_PRUEBA, magnific.MODELO_VIDEO,
                                                {'prompt': 'olas', 'duration': '10', 'aspect_ratio': 'social_story_9_16',
                                                 'generate_audio': False}))
        with mock.patch('agents_ai.providers.magnific.consultar_tarea', return_value=('en_curso', [])):
            self.assertEqual(generacion_video.consultar_tarea(video, 'v1'), ('en_curso', ''))
        with mock.patch('agents_ai.providers.magnific.consultar_tarea',
                        return_value=('listo', ['https://ai-statics.freepik.com/v1.mp4'])):
            self.assertEqual(generacion_video.consultar_tarea(video, 'v1'),
                             ('listo', 'https://ai-statics.freepik.com/v1.mp4'))

    def test_errores_con_su_nombre(self):
        with mock.patch('agents_ai.providers.magnific.consultar_tarea', side_effect=magnific.ErrorMagnific('tarea')):
            with self.assertRaises(generacion_video.ErrorVideo) as error:
                generacion_video.consultar_tarea(clave(magnific.MODELO_VIDEO), 'v1')
        self.assertEqual(str(error.exception), 'Magnific no pudo terminar el video.')
        with self.assertRaises(generacion_video.ErrorVideo) as error:
            generacion_video.crear_tarea(clave(magnific.MODELO_IMAGEN), 'x', 5)
        self.assertEqual(error.exception.categoria, 'configuracion')


class RegistrarClaveTest(TestCase):
    @classmethod
    def setUpClass(cls):
        from whatsapp.test_cuentas_oauth import base_en_memoria
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        import importlib
        import sys
        import tempfile
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
        self.script = importlib.import_module('registrar_clave_magnific')
        self.directorio = tempfile.mkdtemp()
        self.entorno = {'MAGNIFIC_API_KEY': 'clave-prueba-ABCD', 'MAGNIFIC_MODELO': 'text-to-image/flux-2-pro'}

    def correr(self, argv, entorno=None):
        import contextlib
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida), mock.patch.object(self.script, 'DIRECTORIO_RESPALDO', self.directorio):
            self.script.ejecutar(argv, self.entorno if entorno is None else entorno)
        return salida.getvalue()

    def test_registra_cifrada_y_deja_las_claves_de_la_plataforma(self):
        from crm import claves_defecto
        from crm.models import ApiKeyIA
        with mock.patch('requests.get', return_value=mock.Mock(status_code=404)):
            salida = self.correr(['--usar-para', 'imagenes,video', '--probar', '--aplicar'])
        self.assertNotIn('clave-prueba', salida)
        self.assertIn('…ABCD', salida)
        modelos = sorted(ApiKeyIA.objects.filter(proveedor=10, es_global=True, status=True).values_list('modelo', flat=True))
        self.assertEqual(modelos, [magnific.MODELO_IMAGEN, magnific.MODELO_VIDEO])
        self.assertEqual(claves_defecto.clave_por_defecto('imagenes').modelo, magnific.MODELO_IMAGEN)
        self.assertEqual(claves_defecto.clave_por_defecto('video').modelo, magnific.MODELO_VIDEO)
        respaldo = salida.split('Respaldo: ')[1].strip()
        self.assertNotIn('clave-prueba', open(respaldo).read())
        self.correr(['--revertir', respaldo])
        self.assertFalse(ApiKeyIA.objects.filter(proveedor=10, status=True).exists())
        self.assertIsNone(claves_defecto.clave_por_defecto('imagenes'))

    def test_si_la_prueba_falla_no_guarda(self):
        from crm.models import ApiKeyIA
        with mock.patch('requests.get', return_value=mock.Mock(status_code=401)):
            with self.assertRaises(self.script.ErrorEntrada) as error:
                self.correr(['--usar-para', 'imagenes', '--probar', '--aplicar'])
        self.assertIn('autenticacion', str(error.exception))
        self.assertFalse(ApiKeyIA.objects.exists())

    def test_sin_variable_o_modelo_desconocido(self):
        with self.assertRaises(self.script.ErrorEntrada):
            self.correr([], {})
        with self.assertRaises(self.script.ErrorEntrada):
            self.correr([], {'MAGNIFIC_API_KEY': 'clave-prueba-ABCD', 'MAGNIFIC_MODELO': 'otro'})
