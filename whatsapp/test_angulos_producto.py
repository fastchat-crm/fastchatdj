"""Pruebas de «Ángulos del producto» de Generar con IA: el selector y su mapa de poses, el cuerpo de Magnific Change
Camera, el respaldo con Gemini, el flujo completo (pedir, preguntar el estado, consumo, borrador y foto temporal), el
set de 4 vistas con la misma semilla, el paso al carrusel y el cron. Magnific y Gemini siempre están simulados: no se
hace ninguna llamada real ni se gasta dinero.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_angulos_producto
"""
import base64
import io
import json
import os
import shutil
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.files.storage import default_storage  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import SimpleTestCase, override_settings  # noqa: E402
from PIL import Image  # noqa: E402

from agents_ai import generacion_camara  # noqa: E402
from agents_ai.providers import gemini_imagen, magnific  # noqa: E402
from crm import costos_ia  # noqa: E402
from crm.models import ApiKeyIA, ConsumoTokenIA, TopeConsumoIA  # noqa: E402
from crm.test_equipos_marca import Pantallas  # noqa: E402
from seguridad.models import GroupModulo, Modulo, Notificacion  # noqa: E402
from whatsapp import angulos_producto, crear_con_ia, estado_compartido, generaciones_ia_fondo  # noqa: E402
from whatsapp.models import BorradorCrearIA  # noqa: E402
from whatsapp.test_planificador_ia_imagen import (ELEGIDA, GENERAL, MEDIOS, jpeg,  # noqa: E402
                                                  setUpModule as _preparar, tearDownModule as _limpiar)

CREAR = '/publicaciones/generar-con-ia/'
BASE = 'https://prueba.example'
ENLACE = 'https://ai-statics.freepik.com/vista.jpg'


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


def respuesta(datos, http=200):
    return mock.Mock(status_code=http, json=mock.Mock(return_value=datos))


def descarga(crudo):
    resp = mock.Mock(status_code=200)
    resp.raw.read.return_value = crudo
    return resp


class FalsoMagnific:
    """Magnific simulado: cada POST crea una tarea («t1», «t2»…); cada GET devuelve el estado que se le indique."""

    def __init__(self, situacion='COMPLETED'):
        self.situacion, self.creadas, self.consultas = situacion, [], []

    def __call__(self, metodo, url, **kwargs):
        if metodo == 'POST':
            self.creadas.append((url, kwargs['json']))
            return respuesta({'data': {'task_id': f't{len(self.creadas)}', 'status': 'CREATED'}})
        self.consultas.append(url)
        datos = {'task_id': url.rsplit('/', 1)[-1], 'status': self.situacion}
        if self.situacion == 'COMPLETED':
            datos['generated'] = [ENLACE]
        return respuesta({'data': datos})


class PosesTest(SimpleTestCase):
    def test_el_selector_se_traduce_a_grados_y_a_la_frase_de_la_pose(self):
        la_pose = generacion_camara.pose('derecha', 'alto', 'medio')
        self.assertEqual((la_pose['horizontal'], la_pose['vertical'], la_pose['zoom']), (90, 30, 5))
        self.assertEqual(la_pose['frase'], 'right side view elevated shot medium shot')
        self.assertEqual([g[2] for g in generacion_camara.GIROS], [0, 45, 90, 135, 180, 225, 270, 315])
        self.assertEqual([a[2] for a in generacion_camara.ALTURAS], [-30, 0, 30, 60])
        self.assertEqual(len(generacion_camara.DISTANCIAS), 3)
        self.assertEqual(generacion_camara.pose('raro', 'x', 'y')['frase'], 'front view eye-level shot medium shot')

    def test_los_grados_libres_se_validan_y_toman_la_frase_mas_cercana(self):
        libre = generacion_camara.pose_libre(100, 47, 7)
        self.assertEqual((libre['horizontal'], libre['vertical'], libre['zoom']), (100, 47, 7))
        self.assertEqual(libre['frase'], 'right side view high-angle shot close-up shot')
        redondeada = generacion_camara.pose_libre('12,6', 10.4, '5')
        self.assertEqual((redondeada['horizontal'], redondeada['vertical'], redondeada['zoom']), (13, 10, 5))
        self.assertIn('top-down overhead', generacion_camara.pose_libre(0, 80, 5)['frase'])
        self.assertEqual(generacion_camara.pose_libre(355, -25, 1)['frase'], 'front view low-angle shot wide shot')
        for malo in ((361, 0, 5), (-1, 0, 5), (0, 91, 5), (0, -31, 5), (0, 0, 11), (0, 0, -1), ('abc', 0, 5), (None, 0, 5),
                     (True, 0, 5), (float('nan'), 0, 5), (float('inf'), 0, 5)):
            with self.assertRaises(ValueError, msg=str(malo)):
                generacion_camara.pose_libre(*malo)

    def test_la_vista_de_la_foto_se_reconoce_con_su_tolerancia(self):
        igual = generacion_camara.igual_a_la_foto
        self.assertTrue(igual(generacion_camara.pose_libre(0, 0, 5)))
        self.assertTrue(igual(generacion_camara.pose_libre(340, -10, 4)))
        self.assertTrue(igual(generacion_camara.pose_libre(20, 10, 6)))
        for lejos in ((21, 0, 5), (0, 11, 5), (0, -11, 5), (0, 0, 3), (0, 0, 7), (180, 0, 5)):
            self.assertFalse(igual(generacion_camara.pose_libre(*lejos)), lejos)

    def test_el_set_trae_frente_tres_cuartos_lado_y_detalle(self):
        frases = [p['frase'] for p in generacion_camara.poses_del_set()]
        self.assertEqual(len(set(frases)), 4)
        self.assertTrue(frases[0].startswith('front view') and 'close-up' in frases[3])

    def test_el_cuerpo_de_magnific_valida_la_url_los_rangos_y_la_semilla(self):
        cuerpo = magnific.cuerpo_camara(ENLACE, 45, 30, 5, 99)
        self.assertEqual(cuerpo, {'image': ENLACE, 'horizontal_angle': 45, 'vertical_angle': 30, 'zoom': 5,
                                  'output_format': 'jpeg', 'seed': 99})
        for malo in (('http://x.test/a.jpg', 0, 0, 5), (ENLACE, 361, 0, 5), (ENLACE, 0, -31, 5), (ENLACE, 0, 91, 5),
                     (ENLACE, 0, 0, 11), (ENLACE, 0.5, 0, 5)):
            with self.assertRaises(magnific.ErrorMagnific):
                magnific.cuerpo_camara(*malo)
        with self.assertRaises(magnific.ErrorMagnific):
            magnific.cuerpo_camara(ENLACE, 0, 0, 5, 0)

    def test_el_cuerpo_de_seedream_lleva_la_foto_en_base64_y_valida(self):
        cuerpo = magnific.cuerpo_edicion('prompt', b'\xff\xd8x', 'portrait_2_3', 7)
        self.assertEqual(cuerpo['reference_images'], [base64.b64encode(b'\xff\xd8x').decode()])
        self.assertEqual((cuerpo['aspect_ratio'], cuerpo['seed'], cuerpo['enable_safety_checker']), ('portrait_2_3', 7, True))
        self.assertEqual(magnific.aspecto_mas_cercano(1000, 1000), 'square_1_1')
        self.assertEqual(magnific.aspecto_mas_cercano(800, 1200), 'portrait_2_3')
        self.assertEqual(magnific.aspecto_mas_cercano(1920, 1080), 'widescreen_16_9')
        for malo in (('', b'x', 'square_1_1', None), ('p', b'', 'square_1_1', None), ('p', b'x', 'raro', None),
                     ('p', b'x', 'square_1_1', -1), ('p', b'x', 'square_1_1', 2 ** 32)):
            with self.assertRaises(magnific.ErrorMagnific):
                magnific.cuerpo_edicion(*malo)

    def test_las_instrucciones_entran_al_prompt_junto_con_la_pose(self):
        la_pose = generacion_camara.pose('izquierda')
        con = generacion_camara.prompt_respaldo(la_pose, 'fondo blanco   de estudio')
        self.assertIn('left side view', con)
        self.assertIn('«fondo blanco de estudio»', con)
        self.assertNotIn('neutral studio background', con)
        self.assertIn('neutral studio background', generacion_camara.prompt_respaldo(la_pose))

    def test_aviso_de_foto_plana_para_logos_y_graficos_pero_no_para_fotos(self):
        def archivo(imagen, formato):
            salida = io.BytesIO()
            imagen.save(salida, formato)
            salida.seek(0)
            return salida
        logo = Image.new('RGB', (300, 300), (255, 255, 255))
        for x in range(100, 200):
            for y in range(100, 200):
                logo.putpixel((x, y), (20, 40, 160))
        transparente = Image.new('RGBA', (200, 200), (0, 0, 0, 0))
        for x in range(60, 140):
            for y in range(60, 140):
                transparente.putpixel((x, y), (200, 30, 30, 255))
        foto = archivo(Image.open(io.BytesIO(jpeg(600, 600))), 'JPEG')
        import random
        ruido = Image.new('RGB', (200, 200))
        ruido.putdata([(random.randint(0, 255), random.randint(0, 255), random.randint(0, 255)) for _ in range(200 * 200)])
        self.assertEqual(crear_con_ia.aviso_foto_plana(archivo(logo, 'PNG')), crear_con_ia.TEXTO_FOTO_PLANA)
        self.assertEqual(crear_con_ia.aviso_foto_plana(archivo(transparente, 'PNG')), crear_con_ia.TEXTO_FOTO_PLANA)
        self.assertEqual(crear_con_ia.aviso_foto_plana(archivo(ruido, 'JPEG')), '')
        self.assertEqual(crear_con_ia.aviso_foto_plana(io.BytesIO(b'no es una imagen')), '')
        self.assertEqual(crear_con_ia.aviso_foto_plana(None), '')

    def test_el_precio_esta_en_el_catalogo_marcado_por_confirmar(self):
        self.assertEqual(costos_ia.precio_por_unidad(magnific.MODELO_CAMARA, 'imagen'), 0.05)
        self.assertTrue(costos_ia.precio_por_confirmar(magnific.MODELO_CAMARA))
        self.assertEqual(costos_ia.precio_por_unidad(magnific.MODELO_EDICION, 'imagen'), 0.04)
        self.assertTrue(costos_ia.precio_por_confirmar(magnific.MODELO_EDICION))
        self.assertFalse(costos_ia.precio_por_confirmar(magnific.MODELO_IMAGEN))

    def test_el_motor_depende_de_la_clave_de_imagenes(self):
        self.assertEqual(generacion_camara.motor_de(ApiKeyIA(proveedor=10, modelo='magnific-flux-2-pro', descripcion='x')), 'camara')
        self.assertEqual(generacion_camara.motor_de(ApiKeyIA(proveedor=2, modelo='gemini-2.5-flash-image', descripcion='x')), 'respaldo')
        self.assertEqual(generacion_camara.motor_de(ApiKeyIA(proveedor=9, modelo='image-01', descripcion='x')), '')

    def test_gemini_manda_la_foto_y_la_instruccion_y_lee_la_imagen(self):
        salida = io.BytesIO()
        Image.new('RGB', (16, 16), (10, 20, 30)).save(salida, 'PNG')
        cuerpo = json.dumps({'candidates': [{'content': {'parts': [{'inlineData': {
            'data': base64.b64encode(salida.getvalue()).decode('ascii')}}]}}]}).encode()
        resp = mock.Mock(status_code=200)
        resp.raw.read.return_value = cuerpo
        with mock.patch('agents_ai.providers.gemini_imagen.exigir_clave', lambda valor, **_k: valor), \
                mock.patch('agents_ai.providers.gemini_imagen.requests.post', return_value=resp) as enviar:
            imagen = gemini_imagen.editar_imagen('clave-secreta', 'gemini-2.5-flash-image', jpeg(), 'show it from the left')
        self.assertEqual(Image.open(io.BytesIO(imagen)).format, 'JPEG')
        self.assertEqual(enviar.call_args.args[0],
                         'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-image:generateContent')
        self.assertEqual(enviar.call_args.kwargs['headers'], {'x-goog-api-key': 'clave-secreta'})
        self.assertFalse(enviar.call_args.kwargs['allow_redirects'])
        partes = enviar.call_args.kwargs['json']['contents'][0]['parts']
        self.assertEqual(partes[0]['text'], 'show it from the left')
        self.assertEqual(partes[1]['inline_data']['mime_type'], 'image/jpeg')
        with self.assertRaises(gemini_imagen.ErrorGemini):
            gemini_imagen.editar_imagen('c', '../otro', jpeg(), 'x')


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION=BASE)
@mock.patch('agents_ai.providers.magnific.exigir_clave', lambda valor, **_k: valor)
class AngulosFlujoTest(Pantallas):
    def setUp(self):
        super().setUp()
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        self.gemini = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='gm-secreta-0000111122223333',
                                              alias='Gemini imágenes', proveedor=2, modelo='gemini-2.5-flash-image')
        self.clave_imagen = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mg-secreta-0000111122223333',
                                                    alias='Magnific imágenes', proveedor=10, modelo='magnific-flux-2-pro')
        TopeConsumoIA.objects.create(perfil=self.perfil, periodo='mes', tope_tokens=2000000)
        for objetivo, valor in ((GENERAL, {'return_value': self.clave_plataforma}),
                                (ELEGIDA, {'side_effect': lambda funcion: self.clave_imagen if funcion == 'imagenes' else None})):
            parche = mock.patch(objetivo, **valor)
            parche.start()
            self.addCleanup(parche.stop)
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)

    def post(self, datos, usuario=None):
        return self.entrar(usuario or self.dueno).post(CREAR, datos)

    def foto(self):
        subida = SimpleUploadedFile('producto.jpg', jpeg(600, 600), content_type='image/jpeg')
        datos = self.post({'action': 'arte_subir', 'tipo': 'publicacion', 'foto': subida}).json()
        self.assertFalse(datos['error'], datos)
        return datos['token']

    def pedir(self, falso, token, poses, usuario=None, **extra):
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falso):
            return self.post({'action': 'angulos_pedir', 'token': token, 'poses': poses, **extra}, usuario).json()

    def estado(self, falso, id_tarea, descargado=None):
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falso), \
                mock.patch('agents_ai.providers.magnific.requests.get', return_value=descarga(descargado or jpeg(512, 512))):
            return self.post({'action': 'angulos_estado', 'id': id_tarea}).json()

    def sin_pausa(self, id_tarea):
        estado_compartido.delete(f'crear_ia:angulos:{self.dueno.pk}:{id_tarea}:consulta')

    def test_una_vista_pide_la_tarea_con_la_foto_publica_la_cierra_y_queda_en_su_borrador(self):
        token = self.foto()
        falso = FalsoMagnific()
        pedida = self.pedir(falso, token, json.dumps([{'giro': 'derecha', 'altura': 'alto', 'distancia': 'medio'}]),
                            nombre='Taza')
        self.assertFalse(pedida['error'], pedida)
        url, cuerpo = falso.creadas[0]
        self.assertEqual(url, 'https://api.magnific.com/v1/ai/image-change-camera')
        self.assertEqual((cuerpo['horizontal_angle'], cuerpo['vertical_angle'], cuerpo['zoom']), (90, 30, 5))
        self.assertTrue(cuerpo['image'].startswith(f'{BASE}/media/angulos_tmp/') and cuerpo['image'].endswith('/foto.jpg'))
        self.assertEqual(len(default_storage.listdir('angulos_tmp')[0]), 1)
        self.assertEqual(pedida['vistas'][0]['etiqueta'], 'Derecha · alto · medio')
        self.assertNotIn('magnific', json.dumps(pedida).lower())
        listo = self.estado(falso, pedida['id'])
        self.assertEqual(listo['estado'], 'listo', listo)
        vista = listo['vistas'][0]
        self.assertEqual(vista['estado'], 'listo')
        self.assertTrue(vista['url'].startswith(f'{CREAR}?ia_imagen='))
        self.assertIsNotNone(crear_con_ia.imagen_pendiente(self.dueno, vista['token']))
        self.assertEqual(default_storage.listdir('angulos_tmp')[0], [])
        consumo = ConsumoTokenIA.objects.get(accion='cambiar_angulo')
        self.assertEqual((consumo.modelo, consumo.unidad, consumo.unidades), ('magnific-change-camera', 'imagen', 1))
        borrador = BorradorCrearIA.objects.get(pk=pedida['borrador'])
        self.assertEqual(borrador.datos['vista'], 'angulos')
        self.assertEqual(borrador.datos['titulo_borrador'], 'Ángulos de Taza')
        self.assertEqual([i['token'] for i in borrador.imagenes], [vista['token']])
        self.assertEqual(borrador.datos['angulos']['vistas'][0]['etiqueta'], 'Derecha · alto · medio')
        self.assertTrue(borrador.miniatura)
        self.assertIn(consumo.pk, borrador.datos['consumos'])

    def test_con_instrucciones_primero_gira_la_camara_y_despues_retoca_sin_mover_el_producto(self):
        falso = FalsoMagnific()
        pedida = self.pedir(falso, self.foto(), json.dumps([{'giro': 'izquierda', 'altura': 'alto', 'distancia': 'medio'}]),
                            instrucciones='fondo blanco de estudio, sombra suave')
        self.assertFalse(pedida['error'], pedida)
        url, cuerpo = falso.creadas[0]
        self.assertEqual(url, 'https://api.magnific.com/v1/ai/image-change-camera')
        self.assertEqual((cuerpo['horizontal_angle'], cuerpo['vertical_angle']), (270, 30))
        sigue = self.estado(falso, pedida['id'])
        self.assertEqual(sigue['estado'], 'generando', sigue)
        giro = [v for v in sigue['vistas'] if v['etiqueta'].endswith(angulos_producto.SUFIJO_GIRO)]
        self.assertEqual([v['estado'] for v in giro], ['listo'])
        self.assertTrue(giro[0]['token'])
        url, cuerpo = falso.creadas[1]
        self.assertEqual(url, 'https://api.magnific.com/v1/ai/text-to-image/seedream-v4-5-edit')
        self.assertIn('same camera angle', cuerpo['prompt'])
        self.assertIn('fondo blanco de estudio, sombra suave', cuerpo['prompt'])
        self.assertEqual(len(cuerpo['reference_images']), 1)
        self.assertNotIn('horizontal_angle', cuerpo)
        self.sin_pausa(pedida['id'])
        listo = self.estado(falso, pedida['id'])
        self.assertEqual(listo['estado'], 'listo', listo)
        self.assertEqual(falso.consultas, ['https://api.magnific.com/v1/ai/image-change-camera/t1',
                                           'https://api.magnific.com/v1/ai/text-to-image/seedream-v4-5-edit/t2'])
        modelos = sorted(ConsumoTokenIA.objects.filter(accion='cambiar_angulo').values_list('modelo', flat=True))
        self.assertEqual(modelos, ['magnific-change-camera', 'magnific-seedream-v4-5-edit'])
        borrador = BorradorCrearIA.objects.get(pk=pedida['borrador'])
        self.assertEqual(len(borrador.imagenes), 2)
        self.assertIn(giro[0]['token'], [v['token'] for v in borrador.datos['angulos']['vistas']])
        self.assertEqual(len(listo['vistas']), 2)
        ids = set(ConsumoTokenIA.objects.filter(accion='cambiar_angulo').values_list('pk', flat=True))
        self.assertTrue(ids <= set(borrador.datos['consumos']))

    def test_los_colores_de_mi_marca_viajan_en_hexadecimal_al_retoque(self):
        falso = FalsoMagnific()
        pedida = self.pedir(falso, self.foto(), json.dumps([{'giro': 'derecha'}]),
                            instrucciones=angulos_producto.FRASE_MARCA)
        self.estado(falso, pedida['id'])
        prompt = falso.creadas[1][1]['prompt']
        self.assertIn('Colores de mi marca: principal #', prompt)
        self.assertNotIn('Colores de mi marca', json.dumps(self.estado(falso, pedida['id'])))

    def test_sin_instrucciones_sigue_con_change_camera(self):
        falso = FalsoMagnific()
        self.pedir(falso, self.foto(), json.dumps([{'giro': 'derecha'}]), instrucciones='   ')
        self.assertTrue(falso.creadas[0][0].endswith('/image-change-camera'))

    def test_si_seedream_falla_el_respaldo_conserva_las_instrucciones(self):
        falso = FalsoMagnific('FAILED')
        pedida = self.pedir(falso, self.foto(), json.dumps([{'giro': 'atras'}]), instrucciones='luz natural')
        self.estado(falso, pedida['id'])
        self.sin_pausa(pedida['id'])
        with mock.patch('agents_ai.generacion_camara.generacion_imagen.generar_imagenes', return_value=[jpeg(512, 512)]) as flux:
            self.assertEqual(self.estado(falso, pedida['id'])['estado'], 'listo')
        self.assertIn('luz natural', flux.call_args.args[1])
        self.assertIn('back view', flux.call_args.args[1])

    def test_subir_una_foto_plana_avisa_pero_no_bloquea(self):
        logo = Image.new('RGB', (300, 300), (255, 255, 255))
        for x in range(100, 200):
            for y in range(100, 200):
                logo.putpixel((x, y), (20, 40, 160))
        salida = io.BytesIO()
        logo.save(salida, 'PNG')
        datos = self.post({'action': 'arte_subir', 'tipo': 'publicacion', 'angulos': '1',
                           'foto': SimpleUploadedFile('logo.png', salida.getvalue(), content_type='image/png')}).json()
        self.assertFalse(datos['error'], datos)
        self.assertTrue(datos['token'])
        self.assertEqual(datos['aviso'], crear_con_ia.TEXTO_FOTO_PLANA)
        import random
        ruido = Image.new('RGB', (200, 200))
        ruido.putdata([(random.randint(0, 255), random.randint(0, 255), random.randint(0, 255)) for _ in range(200 * 200)])
        foto = io.BytesIO()
        ruido.save(foto, 'JPEG')
        normal = self.post({'action': 'arte_subir', 'tipo': 'publicacion', 'angulos': '1',
                            'foto': SimpleUploadedFile('f.jpg', foto.getvalue(), content_type='image/jpeg')}).json()
        self.assertEqual(normal['aviso'], '')

    def test_el_servidor_acepta_grados_libres_y_los_manda_tal_cual(self):
        falso = FalsoMagnific()
        pedida = self.pedir(falso, self.foto(), json.dumps([{'horizontal': 123, 'vertical': 47, 'zoom': 7}]))
        self.assertFalse(pedida['error'], pedida)
        cuerpo = falso.creadas[0][1]
        self.assertEqual((cuerpo['horizontal_angle'], cuerpo['vertical_angle'], cuerpo['zoom']), (123, 47, 7))
        self.assertEqual(pedida['vistas'][0]['etiqueta'], 'Atrás-derecha · desde arriba · detalle')

    def test_el_servidor_rechaza_grados_fuera_de_rango_o_de_otro_tipo_sin_llamar_a_nadie(self):
        falso = FalsoMagnific()
        for malo in ({'horizontal': 361, 'vertical': 0, 'zoom': 5}, {'horizontal': 90, 'vertical': 91, 'zoom': 5},
                     {'horizontal': 90, 'vertical': -31, 'zoom': 5}, {'horizontal': 90, 'vertical': 0, 'zoom': 11},
                     {'horizontal': 'abc', 'vertical': 0, 'zoom': 5}, {'horizontal': True, 'vertical': 0, 'zoom': 5},
                     {'horizontal': None, 'vertical': 0, 'zoom': 5}):
            pedida = self.pedir(falso, self.foto(), json.dumps([malo]))
            self.assertEqual(pedida['message'], angulos_producto.TEXTO_PEDIDO_INVALIDO, malo)
        self.assertEqual(falso.creadas, [])

    def test_la_vista_casi_igual_a_la_foto_se_rechaza_sin_gastar_ia(self):
        falso = FalsoMagnific()
        for igual in ({'horizontal': 0, 'vertical': 0, 'zoom': 5}, {'horizontal': 350, 'vertical': -8, 'zoom': 5},
                      {'horizontal': 15, 'vertical': 10, 'zoom': 6}, {}, {'giro': 'frente', 'altura': 'ojos', 'distancia': 'medio'}):
            pedida = self.pedir(falso, self.foto(), json.dumps([igual]), instrucciones='fondo blanco')
            self.assertEqual(pedida['message'], angulos_producto.TEXTO_MISMA_VISTA, igual)
        self.assertEqual(falso.creadas, [])
        self.assertFalse(default_storage.exists('angulos_tmp') and default_storage.listdir('angulos_tmp')[0])
        distinta = self.pedir(falso, self.foto(), json.dumps([{'horizontal': 25, 'vertical': 0, 'zoom': 5}]))
        self.assertFalse(distinta['error'], distinta)

    def test_el_costo_de_las_vistas_lo_ve_el_superusuario_con_su_monto(self):
        self.dueno.is_superuser = True
        self.dueno.save()
        falso = FalsoMagnific()
        pedida = self.pedir(falso, self.foto(), json.dumps([{'giro': 'derecha'}]))
        listo = self.estado(falso, pedida['id'])
        self.assertTrue(listo['consumos'])
        costo = self.post({'action': 'costo_ia', 'consumos': json.dumps(listo['consumos'])}).json()['costo']
        self.assertEqual((costo['total'], costo['texto']), (0.05, '$0,05'))
        html = self.entrar(self.dueno).get(CREAR).content.decode().split('data-ci-vista="angulos"')[1].split('data-ci-vista="posts"')[0]
        self.assertIn('data-ang-ve-costos', html)

    def test_un_administrador_que_no_es_superusuario_no_ve_ni_la_etiqueta_ni_el_costo(self):
        self.dueno.is_staff = True
        self.dueno.save()
        html = self.entrar(self.dueno).get(CREAR).content.decode().split('data-ci-vista="angulos"')[1].split('data-ci-vista="posts"')[0]
        self.assertNotIn('data-ang-ve-costos', html)
        self.assertNotIn('USD', html)

    def test_el_set_pide_cuatro_vistas_con_la_misma_semilla(self):
        falso = FalsoMagnific()
        pedida = self.pedir(falso, self.foto(), 'set')
        self.assertEqual(len(pedida['vistas']), 4)
        self.assertEqual(len(falso.creadas), 4)
        self.assertEqual(len({c['seed'] for _u, c in falso.creadas}), 1)
        angulos = [(c['horizontal_angle'], c['vertical_angle'], c['zoom']) for _u, c in falso.creadas]
        self.assertEqual(angulos, [(0, 30, 5), (45, 30, 5), (90, 0, 5), (0, 0, 8)])
        listo = self.estado(falso, pedida['id'])
        self.assertEqual([v['estado'] for v in listo['vistas']], ['listo'] * 4)
        self.assertEqual(ConsumoTokenIA.objects.filter(accion='cambiar_angulo').count(), 4)

    def test_mientras_sigue_en_curso_no_cierra_y_no_cobra(self):
        falso = FalsoMagnific('IN_PROGRESS')
        pedida = self.pedir(falso, self.foto(), json.dumps([{'giro': 'derecha'}]))
        self.assertEqual(self.estado(falso, pedida['id'])['estado'], 'generando')
        self.assertFalse(ConsumoTokenIA.objects.filter(accion='cambiar_angulo').exists())
        self.assertEqual(len(default_storage.listdir('angulos_tmp')[0]), 1)
        otra = self.pedir(falso, self.foto(), json.dumps([{'giro': 'derecha'}]))
        self.assertEqual(otra['message'], angulos_producto.TEXTO_EN_CURSO)

    def test_si_la_tarea_falla_usa_el_respaldo_de_gemini_una_sola_vez(self):
        self.clave_imagen.clave_respaldo = self.gemini
        self.clave_imagen.save()
        falso = FalsoMagnific('FAILED')
        pedida = self.pedir(falso, self.foto(), json.dumps([{'giro': 'izquierda'}]))
        primero = self.estado(falso, pedida['id'])
        self.assertEqual(primero['estado'], 'generando')
        self.sin_pausa(pedida['id'])
        with mock.patch('agents_ai.generacion_camara.gemini_imagen.editar_imagen', return_value=jpeg(512, 512)) as editar:
            segundo = self.estado(falso, pedida['id'])
        self.assertEqual(segundo['estado'], 'listo', segundo)
        self.assertEqual(editar.call_args.args[1], 'gemini-2.5-flash-image')
        self.assertIn('left side view', editar.call_args.args[3])
        consumo = ConsumoTokenIA.objects.get(accion='cambiar_angulo')
        self.assertEqual(consumo.modelo, 'gemini-2.5-flash-image')

    def test_sin_gemini_el_respaldo_es_flux_con_la_misma_clave_de_magnific(self):
        falso = FalsoMagnific('FAILED')
        pedida = self.pedir(falso, self.foto(), json.dumps([{'giro': 'atras'}]))
        self.estado(falso, pedida['id'])
        self.sin_pausa(pedida['id'])
        with mock.patch('agents_ai.generacion_camara.generacion_imagen.generar_imagenes', return_value=[jpeg(512, 512)]) as flux:
            estado = self.estado(falso, pedida['id'])
        self.assertEqual(estado['estado'], 'listo', estado)
        self.assertIn('back view', flux.call_args.args[1])
        self.assertEqual(flux.call_args.kwargs['imagen_entrada'][:2], b'\xff\xd8')

    def test_si_tambien_falla_el_respaldo_avisa_sin_detalles_del_proveedor(self):
        from agents_ai.generacion_imagen import ErrorImagen
        falso = FalsoMagnific('FAILED')
        pedida = self.pedir(falso, self.foto(), json.dumps([{'giro': 'derecha'}]))
        self.estado(falso, pedida['id'])
        self.sin_pausa(pedida['id'])
        with mock.patch('agents_ai.generacion_camara.generacion_imagen.generar_imagenes', side_effect=ErrorImagen('error', 500)):
            estado = self.estado(falso, pedida['id'])
        self.assertEqual(estado['estado'], 'error')
        self.assertEqual(estado['vistas'][0]['message'], angulos_producto.TEXTO_FALLO)
        self.assertFalse(ConsumoTokenIA.objects.filter(accion='cambiar_angulo').exists())
        self.assertFalse(default_storage.exists('angulos_tmp') and default_storage.listdir('angulos_tmp')[0])

    def test_sin_foto_con_pedido_raro_o_sin_permiso_avisa_y_no_llama_a_nadie(self):
        falso = FalsoMagnific()
        sin_foto = self.pedir(falso, '', json.dumps([{'giro': 'derecha'}]))
        self.assertEqual(sin_foto['message'], angulos_producto.TEXTO_SIN_FOTO)
        raro = self.pedir(falso, self.foto(), 'no es json')
        self.assertEqual(raro['message'], angulos_producto.TEXTO_PEDIDO_INVALIDO)
        asesor = self.pedir(falso, self.foto(), json.dumps([{'giro': 'derecha'}]), usuario=self.asesor)
        self.assertTrue(asesor['error'])
        self.assertEqual(falso.creadas, [])
        self.assertFalse(default_storage.exists('angulos_tmp') and default_storage.listdir('angulos_tmp')[0])

    def test_otro_usuario_no_ve_el_estado_de_las_vistas(self):
        falso = FalsoMagnific()
        pedida = self.pedir(falso, self.foto(), json.dumps([{'giro': 'derecha'}]))
        ajeno = self.post({'action': 'angulos_estado', 'id': pedida['id']}, self.supervisor).json()
        self.assertTrue(ajeno['error'])
        self.assertEqual(ajeno['message'], angulos_producto.TEXTO_NO_ENCONTRADO)

    def test_el_tope_diario_de_vistas_corta_antes_de_llamar(self):
        falso = FalsoMagnific()
        with mock.patch.object(angulos_producto, 'MAX_VISTAS_DIA', 3):
            pedida = self.pedir(falso, self.foto(), 'set')
        self.assertEqual(pedida['message'], angulos_producto.TEXTO_MUCHAS_VISTAS)
        self.assertEqual(falso.creadas, [])

    def test_el_cron_cierra_la_tarea_y_avisa_si_la_persona_se_fue(self):
        falso = FalsoMagnific()
        pedida = self.pedir(falso, self.foto(), json.dumps([{'giro': 'derecha'}]))
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falso), \
                mock.patch('agents_ai.providers.magnific.requests.get', return_value=descarga(jpeg(512, 512))):
            resumen = generaciones_ia_fondo.sondear_pendientes()
        self.assertEqual((resumen['listos'], resumen['avisos']), (1, 1))
        aviso = Notificacion.objects.get(destinatario=self.dueno)
        self.assertEqual(aviso.titulo, 'Tus vistas del producto están listas')
        self.assertEqual(aviso.url, f'{CREAR}?borrador={pedida["borrador"]}')
        borrador = BorradorCrearIA.objects.get(pk=pedida['borrador'])
        self.assertEqual(len(borrador.imagenes), 1)
        self.assertEqual(estado_compartido.miembros(angulos_producto.LLAVE_PENDIENTES), [])

    def test_mandar_al_carrusel_arma_un_borrador_de_carrusel_con_las_vistas(self):
        falso = FalsoMagnific()
        pedida = self.pedir(falso, self.foto(), 'set')
        tokens = [v['token'] for v in self.estado(falso, pedida['id'])['vistas']]
        respuesta = self.post({'action': 'angulos_carrusel', 'tokens': json.dumps(tokens)}).json()
        self.assertFalse(respuesta['error'], respuesta)
        carrusel = BorradorCrearIA.objects.get(pk=respuesta['borrador'])
        self.assertEqual(carrusel.datos['tipo'], 'carrusel')
        self.assertEqual([d['token'] for d in carrusel.datos['carrusel']['diapositivas']], tokens)
        self.assertEqual(len(carrusel.imagenes), 4)
        self.assertEqual(respuesta['to'], f'{CREAR}?borrador={carrusel.pk}')
        pocas = self.post({'action': 'angulos_carrusel', 'tokens': json.dumps(tokens[:1])}).json()
        self.assertEqual(pocas['message'], angulos_producto.TEXTO_SIN_VISTAS)
        ajeno = self.post({'action': 'angulos_carrusel', 'tokens': json.dumps(tokens)}, self.supervisor).json()
        self.assertTrue(ajeno['error'])

    def test_usar_en_un_post_abre_un_borrador_nuevo_de_publicacion_con_la_vista(self):
        falso = FalsoMagnific()
        pedida = self.pedir(falso, self.foto(), json.dumps([{'giro': 'derecha'}]))
        token = self.estado(falso, pedida['id'])['vistas'][0]['token']
        respuesta = self.post({'action': 'angulos_usar', 'token': token}).json()
        self.assertFalse(respuesta['error'], respuesta)
        post = BorradorCrearIA.objects.get(pk=respuesta['borrador'])
        self.assertNotEqual(post.pk, pedida['borrador'])
        self.assertEqual((post.datos['tipo'], post.datos['vista'], post.datos['elegido']), ('publicacion', 'arte', token))
        self.assertEqual([i['token'] for i in post.imagenes], [token])
        self.assertEqual(respuesta['to'], f'{CREAR}?borrador={post.pk}')
        self.assertTrue(self.post({'action': 'angulos_usar', 'token': 'x' * 32}).json()['error'])
        self.assertTrue(self.post({'action': 'angulos_usar', 'token': token}, self.supervisor).json()['error'])

    def test_la_pantalla_trae_la_seccion_sin_claves_ni_modelos_y_el_costo_solo_para_el_administrador(self):
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        self.assertIn('data-ci-vista="angulos"', html)
        self.assertIn('data-ci-ir="angulos"', html)
        self.assertEqual(html.count('data-ang-marca='), 8)
        self.assertIn('data-ang-orbita', html)
        self.assertIn('role="slider"', html)
        self.assertRegex(html, r'id="ang-altura" min="-30" max="90"')
        self.assertRegex(html, r'id="ang-distancia" min="0" max="10"')
        self.assertIn('Vista aproximada: la IA dibuja el ángulo real', html)
        self.assertIn('data-ang-misma-vista', html)
        self.assertIn('Es casi la misma vista de tu foto', html)
        self.assertIn('Funciona mejor con', html)
        self.assertIn('data-ang-instrucciones', html)
        self.assertEqual(html.count('data-ang-chip='), 5)
        self.assertIn('Fondo con los colores de mi marca', html)
        self.assertIn('/static/js/whatsapp/crear_ia_angulos.js?v', html)
        self.assertIn('/static/css/whatsapp/crear_ia_angulos.css?v', html)
        zona = html.split('data-ci-vista="angulos"')[1].split('data-ci-vista="posts"')[0]
        self.assertNotIn('data-ang-ve-costos', zona)
        self.assertNotIn('USD', zona)
        for prohibido in ('change-camera', 'flux', 'gemini', 'magnific', 'por confirmar'):
            self.assertNotIn(prohibido, zona.lower())
        self.dueno.is_superuser = True
        self.dueno.save()
        admin = self.entrar(self.dueno).get(CREAR).content.decode().split('data-ci-vista="angulos"')[1].split('data-ci-vista="posts"')[0]
        self.assertIn('data-ang-ve-costos', admin)
        self.assertIn('precio por confirmar', admin)
