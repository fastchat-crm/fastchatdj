"""Pruebas de «Pedir a la IA» sobre un elemento del arte en Crear con IA (lote 1 del Plan de generación): la propuesta
para un texto (título, subtítulo, botón o precio) que no se aplica sola, y el cambio en la imagen con la clave por
defecto de imágenes: si su modelo edita (Magnific FLUX.2 Pro), se manda la imagen; si no, se genera una imagen nueva
con la escena y el pedido. El modelo y el proveedor de imágenes siempre están simulados.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_crear_ia_elemento
"""
import base64
import json
import os
import shutil
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase, override_settings  # noqa: E402

from agents_ai import generacion_imagen  # noqa: E402
from agents_ai.providers import magnific  # noqa: E402
from crm.models import ApiKeyIA, TopeConsumoIA  # noqa: E402
from crm.test_equipos_marca import Pantallas  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp import crear_con_ia, estado_compartido  # noqa: E402
from whatsapp.models import BorradorCrearIA, PublicacionProgramada  # noqa: E402
from whatsapp.test_planificador_ia_imagen import (ELEGIDA, GENERAL, LLAMAR, MEDIOS, MINIMAX, jpeg,  # noqa: E402
                                                  setUpModule as _preparar, tearDownModule as _limpiar)

CREAR = '/publicaciones/generar-con-ia/'
TITULO_LARGO = json.dumps({'texto_facebook': 'Texto', 'texto_instagram': 'Texto', 'hashtags': ['#Moodle'],
                           'llamada_a_la_accion': 'Escríbenos', 'titulo_arte': 'NUEVO CURSO DE MOODLE PARA TODA TU UNIVERSIDAD YA',
                           'subtitulo': 'Más corto', 'boton': 'Inscríbete hoy mismo ya', 'precio': '$10'})


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


@override_settings(MEDIA_ROOT=MEDIOS)
class PedirAlElementoTest(Pantallas):
    def setUp(self):
        super().setUp()
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        self.clave_minimax = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mm-secreta-0000111122223333',
                                                     alias='MiniMax imágenes', proveedor=9, modelo='image-01')
        self.clave_magnific = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mg-secreta-0000111122223333',
                                                      alias='Magnific imágenes', proveedor=10, modelo='magnific-flux-2-pro')
        self.clave_imagen = self.clave_magnific
        TopeConsumoIA.objects.create(perfil=self.perfil, periodo='mes', tope_tokens=200000)
        for objetivo, valor in ((GENERAL, {'return_value': self.clave_plataforma}),
                                (ELEGIDA, {'side_effect': lambda funcion: self.clave_imagen if funcion == 'imagenes' else None})):
            parche = mock.patch(objetivo, **valor)
            parche.start()
            self.addCleanup(parche.stop)
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)

    def pedir_texto(self, usuario=None, **extra):
        datos = {'action': 'ia_elemento', 'campo': 'titulo_arte', 'actual': 'Curso de Moodle', 'pedido': 'Más llamativo',
                 'idea': 'curso de moodle para universidades', **extra}
        return self.entrar(usuario or self.dueno).post(CREAR, datos)

    def variante(self):
        with mock.patch(MINIMAX, return_value=[jpeg()]):
            datos = self.entrar(self.dueno).post(CREAR, {'action': 'ia_variantes', 'escena': 'Laptop on a desk',
                                                         'estilo': 'fotografia', 'posicion': 'arriba', 'variantes': '1',
                                                         'tipo': 'publicacion'}).json()
        return datos['imagenes'][0]['token']

    def cambiar(self, token, usuario=None, **extra):
        datos = {'action': 'ia_cambiar_imagen', 'imagen_ia': token, 'pedido': 'De noche', 'escena': 'Laptop on a desk',
                 'estilo': 'fotografia', 'posicion': 'arriba', 'tipo': 'publicacion', **extra}
        return self.entrar(usuario or self.dueno).post(CREAR, datos)

    def test_el_texto_vuelve_como_propuesta_respeta_el_largo_y_no_se_aplica(self):
        with mock.patch(LLAMAR, return_value=(TITULO_LARGO, 5, 5)) as llamar:
            datos = self.pedir_texto().json()
        self.assertEqual(sorted(datos), ['campo', 'consumos', 'error', 'propuesta'], datos)
        self.assertEqual(datos['propuesta'], 'Nuevo curso de moodle para toda')
        pedido = llamar.call_args.args[4] if len(llamar.call_args.args) > 4 else json.dumps(llamar.call_args.kwargs)
        self.assertIn('Más llamativo', pedido)
        self.assertIn('Curso de Moodle', pedido)
        self.assertFalse(PublicacionProgramada.objects.exists())
        self.assertFalse(BorradorCrearIA.objects.exists())
        with mock.patch(LLAMAR, return_value=(TITULO_LARGO, 5, 5)):
            boton = self.pedir_texto(campo='boton', actual='Inscríbete').json()
        self.assertEqual(boton['propuesta'], 'Inscríbete hoy mismo')

    def test_el_precio_no_se_inventa_y_el_campo_raro_se_rechaza(self):
        with mock.patch(LLAMAR, return_value=(TITULO_LARGO, 5, 5)):
            datos = self.pedir_texto(campo='precio', actual='', pedido='Más llamativo', idea='curso de moodle').json()
        self.assertTrue(datos['error'])
        self.assertEqual(datos['message'], crear_con_ia.TEXTO_SIN_PROPUESTA)
        with mock.patch(LLAMAR) as llamar:
            datos = self.pedir_texto(campo='copy').json()
        llamar.assert_not_called()
        self.assertEqual(datos['message'], crear_con_ia.TEXTO_ELEMENTO_INVALIDO)

    def test_el_asesor_no_pide_sin_csrf_es_403_y_hay_tope_de_pedidos(self):
        with mock.patch(LLAMAR) as llamar:
            datos = self.pedir_texto(usuario=self.asesor).json()
        llamar.assert_not_called()
        self.assertTrue(datos['error'])
        self.assertNotIn('propuesta', datos)
        self.assertEqual(self.entrar(self.dueno, csrf=True).post(CREAR, {'action': 'ia_elemento', 'campo': 'titulo_arte',
                                                                         'pedido': 'x'}).status_code, 403)
        with mock.patch(LLAMAR) as llamar, \
                mock.patch.object(estado_compartido, 'incr', return_value=crear_con_ia.MAX_PEDIDOS_ELEMENTO + 1):
            datos = self.pedir_texto().json()
        llamar.assert_not_called()
        self.assertEqual(datos['message'], crear_con_ia.TEXTO_MUCHOS_PEDIDOS)

    def test_con_la_clave_por_defecto_que_edita_se_manda_la_imagen_y_queda_como_variante(self):
        token = self.variante()
        with mock.patch(MINIMAX, return_value=[jpeg(color=(10, 10, 60))]) as proveedor:
            datos = self.cambiar(token).json()
        self.assertFalse(datos['error'], datos)
        self.assertTrue(datos['edita'])
        clave, prompt, proporcion, cantidad = proveedor.call_args.args
        self.assertEqual((clave.pk, proporcion, cantidad), (self.clave_magnific.pk, '4:5', 1))
        self.assertIsInstance(proveedor.call_args.kwargs['imagen_entrada'], bytes)
        self.assertIn('De noche', prompt)
        self.assertIn('No text, no letters', prompt)
        nuevo = datos['imagen']['token']
        self.assertNotEqual(nuevo, token)
        self.assertTrue(datos['imagen']['url'].startswith(f'{CREAR}?ia_imagen='))
        self.assertEqual(self.entrar(self.dueno).get(CREAR, {'ia_imagen': nuevo}).status_code, 200)
        guardado = self.entrar(self.dueno).post(CREAR, {
            'action': 'guardar_borrador', 'datos': json.dumps({'arte': {'titulo_arte': 'Curso'}}),
            'tokens': json.dumps([token, nuevo]), 'elegido': nuevo}).json()
        self.assertFalse(guardado['error'], guardado)
        borrador = BorradorCrearIA.objects.get(pk=guardado['borrador'])
        self.assertIn(nuevo, [i.get('token') for i in borrador.imagenes])

    def test_sin_capacidad_de_editar_se_genera_una_imagen_nueva_con_la_escena_y_el_pedido(self):
        token = self.variante()
        self.clave_imagen = self.clave_minimax
        with mock.patch(MINIMAX, return_value=[jpeg()]) as proveedor:
            datos = self.cambiar(token).json()
        self.assertFalse(datos['error'], datos)
        self.assertFalse(datos['edita'])
        clave, prompt, _proporcion, _cantidad = proveedor.call_args.args
        self.assertEqual(clave.pk, self.clave_minimax.pk)
        self.assertNotIn('imagen_entrada', proveedor.call_args.kwargs)
        self.assertIn('Laptop on a desk', prompt)
        self.assertIn('De noche', prompt)

    def test_el_aviso_de_lo_que_pasara_sigue_la_clave_por_defecto(self):
        with mock.patch('crm.ia_disponible.clave_de', return_value=(self.clave_magnific, '', '')):
            self.assertEqual(crear_con_ia.texto_pasara_cambio_imagen(), crear_con_ia.TEXTO_PASARA_CAMBIO_EDITA)
        with mock.patch('crm.ia_disponible.clave_de', return_value=(self.clave_minimax, '', '')):
            self.assertEqual(crear_con_ia.texto_pasara_cambio_imagen(), crear_con_ia.TEXTO_PASARA_CAMBIO_NUEVA)
        with mock.patch('crm.ia_disponible.clave_de', return_value=(self.clave_magnific, '', '')):
            pagina = self.entrar(self.dueno).get(CREAR).content.decode()
        self.assertIn(crear_con_ia.TEXTO_PASARA_CAMBIO_EDITA, pagina)
        for texto in ('data-ci-ia-abrir="texto"', 'data-ci-ia-abrir="imagen"', 'Quita objetos del fondo', 'Más llamativo'):
            self.assertIn(texto, pagina)

    def test_topes_y_cortes_del_cambio_de_imagen(self):
        token = self.variante()
        with mock.patch(MINIMAX) as proveedor, \
                mock.patch.object(estado_compartido, 'incr', return_value=crear_con_ia.MAX_TURNOS_PIEZA + 1):
            datos = self.cambiar(token).json()
        proveedor.assert_not_called()
        self.assertEqual(datos['message'], crear_con_ia.TEXTO_MUCHOS_TURNOS)
        with mock.patch(MINIMAX, side_effect=generacion_imagen.ErrorImagen('tope')):
            datos = self.cambiar(token).json()
        self.assertEqual(datos['message'], crear_con_ia.TEXTO_TOPE_IMAGEN)
        with mock.patch(MINIMAX) as proveedor:
            datos = self.cambiar(token, usuario=self.asesor).json()
            sin_pedido = self.cambiar(token, pedido='').json()
        proveedor.assert_not_called()
        self.assertTrue(datos['error'])
        self.assertEqual(sin_pedido['message'], crear_con_ia.TEXTO_SIN_CAMBIO_IMAGEN)


class EditarConMagnificTest(SimpleTestCase):
    def test_el_cuerpo_lleva_la_imagen_de_entrada_en_base64(self):
        cuerpo = magnific.cuerpo_imagen('Make it night', '4:5', b'\xff\xd8jpeg')
        self.assertEqual(cuerpo['input_image'], base64.b64encode(b'\xff\xd8jpeg').decode('ascii'))
        self.assertNotIn('input_image', magnific.cuerpo_imagen('Make it night', '4:5'))

    def test_una_clave_sin_capacidad_de_editar_no_manda_la_imagen(self):
        clave = ApiKeyIA(proveedor=9, modelo='image-01', descripcion='x')
        self.assertFalse(generacion_imagen.edita_imagen(clave))
        self.assertTrue(generacion_imagen.edita_imagen(ApiKeyIA(proveedor=10, modelo='magnific-flux-2-pro', descripcion='x')))
        with self.assertRaises(generacion_imagen.ErrorImagen) as error:
            generacion_imagen.solicitar_imagenes(clave, 'prompt', '4:5', 1, b'jpeg')
        self.assertEqual(error.exception.categoria, 'parametros')


@override_settings(MEDIA_ROOT=MEDIOS)
class CambioDeVideoTest(Pantallas):
    """«Pedir a la IA un cambio en el video»: con la clave por defecto de VIDEO, desde el cuadro del video (ningún modelo
    integrado edita video a video), en cola y aplicado solo con «Usar» (en el navegador)."""

    def setUp(self):
        super().setUp()
        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        self.clave_video = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mm-video-0000111122223333',
                                                   alias='MiniMax video', proveedor=9, modelo='MiniMax-H3')
        TopeConsumoIA.objects.create(perfil=self.perfil, periodo='mes', tope_tokens=2000000)
        for objetivo, valor in ((GENERAL, {'return_value': self.clave_plataforma}),
                                (ELEGIDA, {'side_effect': lambda funcion: self.clave_video if funcion == 'video' else None})):
            parche = mock.patch(objetivo, **valor)
            parche.start()
            self.addCleanup(parche.stop)
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)
        self.ruta = default_storage.save(f'{crear_con_ia.DIR_VIDEOS_BASE}/original.mp4', ContentFile(b'mp4'))
        self.token = 'TokenDeVideoOriginal0001'
        crear_con_ia.recordar_variante(self.dueno, self.token, jpeg(), 'video', (), self.ruta)
        for objetivo, valor in (('whatsapp.arte_video.cuadro', jpeg(1080, 1920)),
                                ('whatsapp.reel_clip.sondear_video', 7.2)):
            parche = mock.patch(objetivo, return_value=valor)
            parche.start()
            self.addCleanup(parche.stop)

    def pedir(self, usuario=None, **extra):
        datos = {'action': 'ia_video', 'imagen_ia': self.token, 'segundo': '1.5', 'pedido': 'Más movimiento', **extra}
        return self.entrar(usuario or self.dueno).post(CREAR, datos)

    def estado(self, id_cambio):
        from whatsapp import cambio_video_ia
        estado_compartido.delete(f'{cambio_video_ia._llave(self.dueno, id_cambio)}:consulta')
        return self.entrar(self.dueno).post(CREAR, {'action': 'ia_video_estado', 'id': id_cambio}).json()

    def test_se_pide_con_la_clave_de_video_desde_el_cuadro_y_queda_en_cola(self):
        with mock.patch('agents_ai.generacion_video.crear_tarea', return_value='tarea-1') as crear:
            datos = self.pedir().json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(datos['segundos'], 7)
        clave, prompt, segundos = crear.call_args.args[:3]
        self.assertEqual((clave.pk, segundos), (self.clave_video.pk, 7))
        self.assertIsInstance(crear.call_args.kwargs['imagen_inicial'], bytes)
        self.assertIn('Más movimiento', prompt)
        with mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
            otra = self.pedir().json()
        crear.assert_not_called()
        self.assertTrue(otra['error'])
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('en_curso', '')) as consultar:
            self.assertEqual(self.estado(datos['id'])['estado'], 'generando')
        consultar.assert_called_once()

    def test_al_terminar_queda_como_variante_y_el_video_base_no_cambia_hasta_usar(self):
        from crm.models import ConsumoTokenIA
        from whatsapp import cambio_video_ia
        with mock.patch('agents_ai.generacion_video.crear_tarea', return_value='tarea-2'):
            id_cambio = self.pedir().json()['id']

        def bajar(_clave, _enlace, destino):
            with open(destino, 'wb') as archivo:
                archivo.write(b'mp4-nuevo')
            return True

        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('listo', 'https://cdn.minimax.io/c.mp4')), \
                mock.patch.object(cambio_video_ia, '_descargar', side_effect=bajar):
            datos = self.estado(id_cambio)
            otra_vez = self.estado(id_cambio)
        self.assertEqual(datos['estado'], 'listo', datos)
        self.assertNotEqual(datos['token'], self.token)
        self.assertTrue(datos['video'])
        self.assertTrue(datos['url'].startswith(f'{CREAR}?ia_imagen='))
        self.assertEqual(otra_vez['token'], datos['token'])
        self.assertEqual(crear_con_ia.video_de_variante(self.dueno, self.token), self.ruta)
        self.assertNotEqual(crear_con_ia.video_de_variante(self.dueno, datos['token']), self.ruta)
        self.assertEqual(ConsumoTokenIA.objects.filter(accion='generar_video').count(), 1)

    def test_sin_capacidad_de_partir_de_una_imagen_no_se_pide_y_el_asesor_no(self):
        from whatsapp import cambio_video_ia
        with mock.patch('agents_ai.providers.capacidades.video_desde_imagen', return_value=False), \
                mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
            datos = self.pedir().json()
        crear.assert_not_called()
        self.assertEqual(datos['message'], cambio_video_ia.TEXTO_CLAVE_NO_SIRVE)
        with mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
            datos = self.pedir(usuario=self.asesor).json()
            sin_video = self.pedir(imagen_ia='NoExisteEsteToken000001').json()
        crear.assert_not_called()
        self.assertTrue(datos['error'])
        self.assertEqual(sin_video['message'], cambio_video_ia.TEXTO_SIN_VIDEO)

    def test_un_fallo_del_proveedor_cierra_el_cambio_con_un_aviso(self):
        from agents_ai import generacion_video
        from whatsapp import cambio_video_ia
        with mock.patch('agents_ai.generacion_video.crear_tarea', return_value='tarea-3'):
            id_cambio = self.pedir().json()['id']
        with mock.patch('agents_ai.generacion_video.consultar_tarea', side_effect=generacion_video.ErrorVideo('tarea')):
            datos = self.estado(id_cambio)
        self.assertTrue(datos['error'])
        self.assertEqual(datos['message'], cambio_video_ia.TEXTO_FALLO)
        self.assertNotIn('token', datos)


class VideoDesdeImagenTest(SimpleTestCase):
    def test_minimax_manda_el_primer_cuadro_y_magnific_la_imagen(self):
        from agents_ai import generacion_video
        clave = ApiKeyIA(proveedor=9, modelo='MiniMax-H3', descripcion='x')
        with mock.patch.object(generacion_video, '_pedir', return_value={'task_id': 'abc'}) as pedir:
            self.assertEqual(generacion_video.crear_tarea(clave, 'De noche', 5, '768P', imagen_inicial=b'jpeg'), 'abc')
        contenido = pedir.call_args.kwargs['json']['content']
        self.assertEqual(contenido[1]['role'], 'first_frame')
        self.assertTrue(contenido[1]['image_url']['url'].startswith('data:image/jpeg;base64,'))
        cuerpo = magnific.cuerpo_video('De noche', 7, '9:16', b'jpeg')
        self.assertEqual((cuerpo['image'], cuerpo['duration']), (base64.b64encode(b'jpeg').decode('ascii'), '10'))
        with mock.patch('agents_ai.providers.capacidades.video_desde_imagen', return_value=False), \
                self.assertRaises(generacion_video.ErrorVideo):
            generacion_video.crear_tarea(clave, 'De noche', 5, imagen_inicial=b'jpeg')
