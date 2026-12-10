"""Pruebas de Carrusel y Reel en «Generar con IA» (`whatsapp/crear_ia_carrusel_reel.py`): las tarjetas habilitadas, las
diapositivas propuestas por la IA de textos, una imagen por diapositiva (4:5) o el cuadro del reel (9:16) con la clave de
imágenes y su tope diario, la animación con la clave de video, el envío como pieza normal del Planificador (carrusel con
sus imágenes en orden; reel con el video y la marca encima o armado con fotos) y los borradores. El modelo, el proveedor
de imágenes, el de video, ffmpeg y ffprobe siempre están simulados; Redis es el estado compartido local de las pruebas.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_crear_ia_carrusel_reel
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

from django.core.files.base import ContentFile  # noqa: E402
from django.core.files.storage import default_storage  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import override_settings  # noqa: E402
from PIL import Image  # noqa: E402

from crm.models import ApiKeyIA, TopeConsumoIA  # noqa: E402
from crm.test_equipos_marca import Pantallas  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp import crear_con_ia, crear_ia_carrusel_reel as tipos, estado_compartido, funciones_borradores_ia  # noqa: E402
from whatsapp.models import BorradorCrearIA, PublicacionProgramada  # noqa: E402
from whatsapp.test_planificador_ia_imagen import (ELEGIDA, GENERAL, LLAMAR, MEDIOS, MINIMAX, jpeg,  # noqa: E402
                                                  setUpModule as _preparar, tearDownModule as _limpiar)

CREAR = '/publicaciones/generar-con-ia/'
MP4 = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 2036
VERTICAL = {'formato': 'mov,mp4,m4a', 'duracion': 7.0, 'ancho': 1080, 'alto': 1920, 'codec': 'h264'}
COMUNES = {'texto_facebook': 'Cinco consejos para tu café.', 'texto_instagram': 'Cinco consejos para elegir tu café.',
           'hashtags': ['#Cafe', 'sinnumeral', '#Aurora'], 'llamada_a_la_accion': 'Escríbenos hoy mismo por favor'}
DIAPOSITIVAS = json.dumps({**COMUNES, 'boton': 'Pide el tuyo', 'diapositivas': [
    {'titulo': 'ELIGE EL GRANO CORRECTO PARA TU NEGOCIO HOY', 'texto': 'Arábica para dulzor, robusta para cuerpo',
     'escena': 'Coffee beans on a wooden table'},
    {'titulo': 'Muele justo antes', 'texto': 'El aroma dura minutos', 'escena': 'Grinder with fresh coffee'},
    'no soy un objeto',
    {'titulo': '', 'texto': ''},
    {'titulo': 'Pide tu bolsa', 'texto': '2x1 este sábado', 'escena': ''}]})
REEL = json.dumps({**COMUNES, 'titulo_arte': 'Así nace tu café', 'subtitulo': 'Cada mañana', 'boton': 'Pide ya',
                   'escena': 'Barista pouring coffee, steam', 'movimiento': 'slow push in',
                   'gancho': 'Así nace tu café', 'frases': ['Grano tostado', 'Molido al momento', 'Servido caliente', 'Sobra'],
                   'cierre': 'Café Aurora'})


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


def fecha():
    return (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')


@override_settings(MEDIA_ROOT=MEDIOS)
class BaseTiposIA(Pantallas):
    """Marca, claves de imágenes y de video simuladas y carpeta de medios propia; la usan también las pruebas de
    «Generar video con IA» (`whatsapp/test_crear_ia_video_ia.py`)."""

    def setUp(self):
        super().setUp()
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        self.clave_imagen = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mm-secreta-0000111122223333',
                                                    alias='MiniMax imágenes', proveedor=9, modelo='image-01')
        self.clave_video = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mm-video-0000111122223333',
                                                   alias='MiniMax video', proveedor=9, modelo='MiniMax-H3')
        TopeConsumoIA.objects.create(perfil=self.perfil, periodo='mes', tope_tokens=2000000)
        claves = {'imagenes': self.clave_imagen, 'video': self.clave_video}
        for objetivo, valor in ((GENERAL, {'return_value': self.clave_plataforma}),
                                (ELEGIDA, {'side_effect': lambda funcion: claves.get(funcion)})):
            parche = mock.patch(objetivo, **valor)
            parche.start()
            self.addCleanup(parche.stop)
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)

    def post(self, datos, usuario=None):
        return self.entrar(usuario or self.dueno).post(CREAR, datos)

    def subir(self, color=(180, 120, 60), ancho=864, alto=1080):
        foto = SimpleUploadedFile('foto.jpg', jpeg(ancho, alto, color), content_type='image/jpeg')
        datos = self.post({'action': 'arte_subir', 'tipo': 'publicacion', 'foto': foto}).json()
        self.assertFalse(datos['error'], datos)
        return datos['token']


@override_settings(MEDIA_ROOT=MEDIOS)
class CarruselReelTest(BaseTiposIA):
    def test_las_tarjetas_estan_activas_y_la_pantalla_carga_su_parcial(self):
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        for tipo in ('carrusel', 'reel'):
            inicio = html.index(f'id="ci-tipo-{tipo}"')
            self.assertNotIn('disabled', html[inicio:html.index('>', inicio)])
        self.assertNotIn('Por ahora se arma desde', html)
        self.assertIn('data-ct ', html)
        self.assertIn('/static/js/whatsapp/crear_con_ia_tipos.js?v', html)
        self.assertIn('/static/css/whatsapp/crear_con_ia_tipos.css?v', html)
        self.assertNotIn('data-ct-ve-costos', html)
        self.assertIn('Armar con mis fotos', html)

    def test_la_ia_propone_las_diapositivas_limpias_sin_guardar_nada(self):
        with mock.patch(LLAMAR, return_value=(DIAPOSITIVAS, 10, 10)) as llamar:
            datos = self.post({'action': 'carrusel_textos', 'idea': 'consejos para elegir café', 'cantidad': '3'}).json()
        self.assertFalse(datos['error'], datos)
        llamar.assert_called_once()
        self.assertIn('exactamente 3', str(llamar.call_args))
        self.assertEqual([d['titulo'] for d in datos['diapositivas']],
                         ['Elige el grano correcto para tu', 'Muele justo antes', 'Pide tu bolsa'])
        self.assertTrue(datos['diapositivas'][2]['escena'].startswith('consejos para elegir café'))
        self.assertEqual(datos['hashtags'], ['#Cafe', '#Aurora'])
        self.assertEqual(datos['boton'], 'Pide el tuyo')
        self.assertIsNone(datos['costo'])
        self.assertFalse(PublicacionProgramada.objects.exists())
        self.assertFalse(BorradorCrearIA.objects.exists())

    def test_sin_diapositivas_avisa_y_el_asesor_no_pide(self):
        with mock.patch(LLAMAR, return_value=(json.dumps({**COMUNES, 'diapositivas': []}), 5, 5)):
            vacio = self.post({'action': 'carrusel_textos', 'idea': 'café'}).json()
        self.assertEqual(vacio['message'], tipos.TEXTO_SIN_DIAPOSITIVAS)
        with mock.patch(LLAMAR) as llamar:
            asesor = self.post({'action': 'carrusel_textos', 'idea': 'café'}, self.asesor).json()
            sin_idea = self.post({'action': 'carrusel_textos', 'idea': '  '}).json()
        llamar.assert_not_called()
        self.assertTrue(asesor['error'])
        self.assertEqual(sin_idea['message'], crear_con_ia.TEXTO_SIN_IDEA)

    def test_textos_del_reel_traen_gancho_frases_y_escena(self):
        with mock.patch(LLAMAR, return_value=(REEL, 10, 10)):
            datos = self.post({'action': 'reel_textos', 'idea': 'cómo preparamos tu café'}).json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual((datos['titulo_arte'], datos['gancho'], datos['cierre']),
                         ('Así nace tu café', 'Así nace tu café', 'Café Aurora'))
        self.assertEqual(datos['frases'], ['Grano tostado', 'Molido al momento', 'Servido caliente'])
        self.assertEqual((datos['escena'], datos['movimiento']), ('Barista pouring coffee, steam', 'slow push in'))

    def test_una_imagen_por_diapositiva_en_4_5_y_el_cuadro_del_reel_en_9_16(self):
        with mock.patch(MINIMAX, return_value=[jpeg()]) as minimax:
            carrusel = self.post({'action': 'tipos_imagen', 'tipo': 'carrusel', 'escena': 'Coffee beans',
                                  'estilo': 'fotografia', 'posicion': 'abajo'}).json()
            reel = self.post({'action': 'tipos_imagen', 'tipo': 'reel', 'escena': 'Barista pouring coffee'}).json()
        self.assertFalse(carrusel['error'], carrusel)
        self.assertEqual([llamada.args[2] for llamada in minimax.call_args_list], ['4:5', '9:16'])
        self.assertIn('carousel series', minimax.call_args_list[0].args[1])
        self.assertIn('No text', minimax.call_args_list[0].args[1])
        self.assertTrue(carrusel['imagen']['url'].startswith(f'{CREAR}?ia_imagen='))
        self.assertIsNotNone(crear_con_ia.imagen_pendiente(self.dueno, reel['imagen']['token']))
        self.assertEqual(len(carrusel['consumos']), 1)
        with mock.patch(MINIMAX) as minimax, \
                mock.patch.object(estado_compartido, 'incr', return_value=tipos.MAX_IMAGENES_DIA + 1):
            tope = self.post({'action': 'tipos_imagen', 'tipo': 'carrusel', 'escena': 'Coffee'}).json()
        minimax.assert_not_called()
        self.assertEqual(tope['message'], tipos.TEXTO_MUCHAS_IMAGENES)
        with mock.patch(MINIMAX) as minimax:
            asesor = self.post({'action': 'tipos_imagen', 'tipo': 'carrusel', 'escena': 'Coffee'}, self.asesor).json()
        minimax.assert_not_called()
        self.assertTrue(asesor['error'])

    def diapositivas(self, tokens):
        return json.dumps([{'token': token, 'titulo': f'Consejo {n}', 'texto': 'Texto corto', 'boton': '', 'precio': ''}
                           for n, token in enumerate(tokens, 1)])

    def test_enviar_el_carrusel_deja_la_pieza_con_sus_imagenes_compuestas_en_orden(self):
        tokens = [self.subir((200, 40, 40)), self.subir((40, 200, 40)), self.subir((40, 40, 200))]
        respuesta = self.post({'action': 'carrusel_enviar', 'diapositivas': self.diapositivas(tokens),
                               'arte_diseno': json.dumps({'posicion': 'abajo', 'libre': {'titulo': {}}}),
                               'cuentas': [self.sesion.pk], 'texto': 'Cinco consejos.\n\n#Cafe', 'copy': 'Cinco consejos.',
                               'hashtags': '#Cafe', 'idea': 'consejos de café', 'programada_para': fecha()}).json()
        self.assertFalse(respuesta[0]['error'], respuesta)
        pieza = PublicacionProgramada.objects.get()
        self.assertIn(f'pieza={pieza.pk}', respuesta[0]['to'])
        self.assertEqual((pieza.tipo, pieza.estado, pieza.titulo, pieza.generado_con_ia),
                         ('carrusel', 'borrador', 'Consejo 1', True))
        medios = list(pieza.medios.filter(status=True).order_by('orden'))
        self.assertEqual(len(medios), 3)
        colores = []
        for medio in medios:
            with default_storage.open(medio.imagen.name, 'rb') as archivo:
                imagen = Image.open(io.BytesIO(archivo.read())).convert('RGB')
            self.assertEqual(imagen.size, (1080, 1350))
            colores.append(max(range(3), key=lambda canal: imagen.getpixel((540, 300))[canal]))
        self.assertEqual(colores, [0, 1, 2])
        self.assertEqual(medios[1].texto_alternativo, 'Consejo 2 · Texto corto')
        arte = pieza.datos_ia['arte']
        self.assertNotIn('base', arte)
        self.assertNotIn('libre', arte['diseno'])
        self.assertEqual([d['titulo'] for d in arte['diapositivas']], ['Consejo 1', 'Consejo 2', 'Consejo 3'])
        self.assertEqual(pieza.datos_ia['crear']['idea'], 'consejos de café')
        self.assertIsNone(crear_con_ia.imagen_pendiente(self.dueno, tokens[0]))
        from whatsapp import funciones_crear_ia
        self.assertEqual(funciones_crear_ia.url_reabrir(pieza), '')

    def test_cada_diapositiva_se_compone_con_su_propio_diseno(self):
        tokens = [self.subir((90, 90, 90)), self.subir((90, 90, 90))]
        propio = {'libre': {'titulo': {'x': 0.1, 'y': 0.7, 'w': 0.8, 'h': 0.15, 'alinear': 'center', 'color': 'blanco',
                                       'negrita': False, 'orden': 3},
                            'inventado': {'x': 0, 'y': 0, 'w': 1, 'h': 1}},
                  'encuadre': {'x': 0.2, 'y': -0.1}, 'zoom': 9}
        diapositivas = [{'token': tokens[0], 'titulo': 'Mismo título', 'texto': 'Igual'},
                        {'token': tokens[1], 'titulo': 'Mismo título', 'texto': 'Igual', 'diseno': propio}]
        real = crear_con_ia.componer_arte
        with mock.patch.object(crear_con_ia, 'componer_arte', wraps=real) as componer:
            respuesta = self.post({'action': 'carrusel_enviar', 'diapositivas': json.dumps(diapositivas),
                                   'arte_diseno': json.dumps({'posicion': 'arriba', 'libre': {'titulo': {}}}),
                                   'cuentas': [self.sesion.pk], 'texto': 'Copy', 'programada_para': fecha()}).json()
        self.assertFalse(respuesta[0]['error'], respuesta)
        disenos = [llamada.args[3] for llamada in componer.call_args_list]
        self.assertEqual(len(disenos), 2)
        self.assertNotIn('libre', disenos[0])
        self.assertEqual(disenos[0]['zoom'], 1.0)
        self.assertEqual(disenos[1]['posicion'], 'arriba')
        self.assertEqual(set(disenos[1]['libre']), {'titulo'})
        self.assertEqual(disenos[1]['libre']['titulo']['y'], 0.7)
        self.assertEqual(disenos[1]['libre']['titulo']['color'], 'blanco')
        self.assertEqual(disenos[1]['encuadre'], {'x': 0.2, 'y': -0.1})
        self.assertEqual(disenos[1]['zoom'], 2.5)
        pieza = PublicacionProgramada.objects.get()
        medios = list(pieza.medios.filter(status=True).order_by('orden'))
        imagenes = []
        for medio in medios:
            with default_storage.open(medio.imagen.name, 'rb') as archivo:
                imagenes.append(archivo.read())
        self.assertNotEqual(imagenes[0], imagenes[1])
        guardadas = pieza.datos_ia['arte']['diapositivas']
        self.assertNotIn('diseno', guardadas[0])
        self.assertEqual(guardadas[1]['diseno']['libre']['titulo']['x'], 0.1)
        self.assertNotIn('libre', pieza.datos_ia['arte']['diseno'])

    def test_el_borrador_guarda_y_devuelve_el_diseno_de_cada_diapositiva(self):
        tokens = [self.subir(), self.subir()]
        propio = {'libre': {'titulo': {'x': 0.05, 'y': 0.6, 'w': 0.9, 'h': 0.2, 'alinear': 'right', 'placa': 'negro'}},
                  'encuadre': {'x': 0.1, 'y': 0}, 'zoom': 1.3}
        estado = {'tipo': 'carrusel', 'vista': 'crear', 'idea': 'consejos',
                  'campos': {'titulo_arte': 'Consejo 1', 'subtitulo': 'Texto'},
                  'diseno': {'posicion': 'abajo', **propio},
                  'carrusel': {'diseno': {'posicion': 'abajo'}, 'elegida': 1, 'diapositivas': [
                      {'token': tokens[0], 'titulo': 'Consejo 1'},
                      {'token': tokens[1], 'titulo': 'Consejo 2', 'diseno': propio}]}}
        guardado = self.post({'action': 'guardar_borrador', 'datos': json.dumps(estado), 'tokens': json.dumps(tokens),
                              'elegido': tokens[0]}).json()
        self.assertFalse(guardado['error'], guardado)
        html = self.entrar(self.dueno).get(f'{CREAR}?borrador={guardado["borrador"]}').content.decode()
        import html as html_lib
        import re
        crudo = re.search(r'data-ci-borrador="([^"]*)"', html).group(1)
        reabierto = json.loads(html_lib.unescape(crudo))
        diapositivas = reabierto['datos']['carrusel']['diapositivas']
        self.assertNotIn('diseno', diapositivas[0])
        self.assertEqual(diapositivas[1]['diseno'], propio)
        self.assertEqual(reabierto['datos']['carrusel']['elegida'], 1)
        self.assertEqual({i['token'] for i in reabierto['imagenes']}, set(tokens))
        copia = funciones_borradores_ia.duplicar(self.dueno, borrador_id=guardado['borrador'])
        self.assertEqual(copia.datos['carrusel']['diapositivas'][1]['diseno'], propio)

    def test_el_carrusel_avisa_lo_que_falta_y_no_guarda(self):
        token = self.subir()
        base = {'action': 'carrusel_enviar', 'cuentas': [self.sesion.pk], 'programada_para': fecha()}
        una = self.post({**base, 'diapositivas': self.diapositivas([token])}).json()
        sin_imagen = self.post({**base, 'diapositivas': self.diapositivas([token, ''])}).json()
        vencida = self.post({**base, 'diapositivas': self.diapositivas([token, 'NoExisteEsteToken000001'])}).json()
        sin_cuentas = self.post({'action': 'carrusel_enviar', 'diapositivas': self.diapositivas([token, token])}).json()
        self.assertEqual(una[0]['message'], tipos.TEXTO_CANTIDAD)
        self.assertEqual(sin_imagen[0]['message'], tipos.TEXTO_DIAPOSITIVA_SIN_IMAGEN.format(n=2))
        self.assertEqual(vencida[0]['message'], tipos.TEXTO_DIAPOSITIVA_VENCIDA.format(n=2))
        self.assertEqual(sin_cuentas[0]['message'], 'Elige al menos una cuenta donde publicar.')
        ajena = self.post({**base, 'cuentas': [self.sesion_ajena.pk], 'diapositivas': self.diapositivas([token, token])}).json()
        self.assertTrue(ajena[0]['error'])
        self.assertFalse(PublicacionProgramada.objects.exists())

    def video_variante(self):
        ruta = default_storage.save(f'{crear_con_ia.DIR_VIDEOS_BASE}/clip.mp4', ContentFile(MP4))
        token = 'TokenDeVideoDelReel00001'
        crear_con_ia.recordar_variante(self.dueno, token, jpeg(1080, 1920), 'video', (), ruta)
        return token, ruta

    def test_enviar_el_reel_con_video_pone_la_marca_encima_y_sale_como_reel_subido(self):
        token, ruta = self.video_variante()
        with mock.patch('whatsapp.crear_con_ia.video_final', return_value=MP4) as final, \
                mock.patch('whatsapp.reel.sondear_video', return_value=VERTICAL):
            respuesta = self.post({'action': 'reel_enviar', 'modo': 'ia', 'imagen_ia': token, 'hasta': '3',
                                   'datos_arte': json.dumps({'titulo_arte': 'Así nace tu café'}),
                                   'arte_diseno': json.dumps({'posicion': 'arriba'}), 'cuentas': [self.sesion.pk],
                                   'texto': 'Mira cómo lo hacemos.', 'programada_para': fecha()}).json()
        self.assertFalse(respuesta[0]['error'], respuesta)
        self.assertEqual(final.call_args.args[1], ruta)
        self.assertEqual(final.call_args.kwargs['hasta'], 3)
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual((pieza.tipo, pieza.estado, pieza.titulo), ('reel', 'borrador', 'Así nace tu café'))
        self.assertTrue(pieza.video_subido)
        self.assertFalse(pieza.medios.filter(status=True).exists())
        self.assertEqual((pieza.datos_ia['arte']['video_base'], pieza.datos_ia['arte']['origen']), (ruta, 'ia'))
        sin_video = self.post({'action': 'reel_enviar', 'modo': 'video', 'imagen_ia': self.subir(),
                               'cuentas': [self.sesion.pk], 'programada_para': fecha()}).json()
        self.assertEqual(sin_video[0]['message'], tipos.TEXTO_REEL_SIN_VIDEO)
        sin_modo = self.post({'action': 'reel_enviar', 'cuentas': [self.sesion.pk]}).json()
        self.assertEqual(sin_modo[0]['message'], tipos.TEXTO_SIN_MODO)

    def test_el_reel_con_fotos_queda_armado_con_su_guion(self):
        fotos = [self.subir(), self.subir(), self.subir()]
        datos = {'action': 'reel_enviar', 'modo': 'fotos', 'fotos': json.dumps(fotos), 'gancho': 'Así nace tu café',
                 'frase_1': 'Grano tostado', 'frase_2': 'Molido al momento', 'cierre': 'Café Aurora',
                 'cuentas': [self.sesion.pk], 'programada_para': fecha()}
        pocas = self.post({**datos, 'fotos': json.dumps(fotos[:2])}).json()
        self.assertEqual(pocas[0]['message'], tipos.TEXTO_REEL_FOTOS)
        respuesta = self.post(datos).json()
        self.assertFalse(respuesta[0]['error'], respuesta)
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual((pieza.tipo, pieza.video_subido.name or ''), ('reel', ''))
        self.assertEqual(pieza.medios.filter(status=True).count(), 3)
        self.assertEqual(pieza.guion['frases'], ['Grano tostado', 'Molido al momento'])

    def test_animar_el_reel_usa_la_clave_de_video_y_termina_como_variante(self):
        with mock.patch(MINIMAX, return_value=[jpeg(1080, 1920)]):
            cuadro = self.post({'action': 'tipos_imagen', 'tipo': 'reel', 'escena': 'Barista'}).json()['imagen']['token']
        with mock.patch('agents_ai.generacion_video.crear_tarea', return_value='tarea-reel') as crear:
            datos = self.post({'action': 'reel_animar', 'imagen_ia': cuadro, 'movimiento': 'slow push in',
                               'segundos': '10'}).json()
        self.assertFalse(datos['error'], datos)
        clave, prompt, segundos = crear.call_args.args[:3]
        self.assertEqual((clave.pk, segundos), (self.clave_video.pk, 10))
        self.assertIn('slow push in', prompt)
        self.assertIsInstance(crear.call_args.kwargs['imagen_inicial'], bytes)
        with mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
            otra = self.post({'action': 'reel_animar', 'imagen_ia': cuadro}).json()
        crear.assert_not_called()
        self.assertTrue(otra['error'])
        from whatsapp import cambio_video_ia

        def bajar(_clave, _enlace, destino):
            with open(destino, 'wb') as archivo:
                archivo.write(MP4)
            return True

        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('listo', 'https://cdn.minimax.io/c.mp4')), \
                mock.patch.object(cambio_video_ia, '_descargar', side_effect=bajar), \
                mock.patch('whatsapp.reel_clip.sondear_video', return_value=10.0), \
                mock.patch('whatsapp.arte_video.cuadro', return_value=jpeg(1080, 1920)):
            listo = self.post({'action': 'ia_video_estado', 'id': datos['id']}).json()
        self.assertEqual(listo['estado'], 'listo', listo)
        self.assertTrue(crear_con_ia.video_de_variante(self.dueno, listo['token']))

    def test_sin_capacidad_de_animar_ni_imagen_no_se_pide(self):
        with mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
            sin_imagen = self.post({'action': 'reel_animar', 'imagen_ia': 'NoExisteEsteToken000001'}).json()
        self.assertEqual(sin_imagen['message'], tipos.TEXTO_REEL_SIN_IMAGEN)
        token = self.subir()
        with mock.patch('agents_ai.providers.capacidades.video_desde_imagen', return_value=False), \
                mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
            datos = self.post({'action': 'reel_animar', 'imagen_ia': token}).json()
        crear.assert_not_called()
        self.assertEqual(datos['message'], tipos.TEXTO_VIDEO_NO_SIRVE)

    def test_el_borrador_del_carrusel_dice_su_tipo_y_se_duplica_con_sus_imagenes(self):
        tokens = [self.subir(), self.subir()]
        estado = {'tipo': 'carrusel', 'vista': 'crear', 'idea': 'consejos',
                  'campos': {'titulo_arte': 'Consejo 1', 'subtitulo': 'Texto'}, 'diseno': {'posicion': 'abajo'},
                  'carrusel': {'diapositivas': [{'token': t, 'titulo': f'Consejo {n}'} for n, t in enumerate(tokens, 1)]}}
        datos = self.post({'action': 'guardar_borrador', 'datos': json.dumps(estado), 'tokens': json.dumps(tokens),
                           'elegido': tokens[0]}).json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(funciones_borradores_ia.lista(self.dueno)[0]['tipo'], 'Carrusel')
        copia = funciones_borradores_ia.duplicar(self.dueno, borrador_id=datos['borrador'])
        nuevos = [d['token'] for d in copia.datos['carrusel']['diapositivas']]
        self.assertEqual(copia.datos['tipo'], 'carrusel')
        self.assertEqual(len(nuevos), 2)
        self.assertFalse(set(nuevos) & set(tokens))
        self.assertEqual(set(nuevos), {i['token'] for i in copia.imagenes})

    def test_el_costo_solo_lo_ve_el_superusuario(self):
        self.assertIsNone(self.post({'action': 'costo_ia', 'consumos': '[1, 2]'}).json()['costo'])
        self.assertFalse(tipos.contexto(self.dueno, admin=True)['ve_costos'])
        self.assertTrue(tipos.contexto(self.root)['ve_costos'])
