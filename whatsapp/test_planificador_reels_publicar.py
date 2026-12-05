"""Pruebas de la publicación de reels del planificador (lote A4): aprobar un reel con video listo, revisión del video
(3 a 90 s, 9:16, tamaño), Instagram (contenedor REELS con la URL pública del MP4, sondeo con tope, media_publish y
conciliación sin duplicar) y Facebook (video_reels: iniciar, subir y publicar, con el `video_id` como llave de
idempotencia), permisos ("Falta activar en Meta"), errores sin tokens y los servicios de `meta/instagram.py` con
`requests` simulado. Graph siempre simulado; base SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_reels_publicar
"""
import io
import os
import shutil
import tempfile
from datetime import datetime, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.test import Client, TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import planificador, planificador_publicar as pp, reel_cola  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion, MedioPublicacion,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)

_entorno = {}
MEDIOS = tempfile.mkdtemp(prefix='planificador_reels_a4_')
URL = '/publicaciones/planificador/'
TOKEN_IG = 'EAATOKENREELIG111'
TOKEN_FB = 'EAATOKENREELFB222'
AHORA = datetime(2026, 11, 30, 10, 0, 0)


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def imagen_bytes():
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (1080, 1920), (30, 60, 120)).save(salida, 'JPEG')
    return salida.getvalue()


def ok(**datos):
    return {'success': True, 'status': 200, 'error': None, **datos}


def fallo(codigo=None, status=400, mensaje='Error de Meta', **extra):
    return {'success': False, 'status': status, 'error': {'message': mensaje, 'code': codigo}, **extra}


SIN_RESPUESTA = {'success': False, 'data': {}, 'error': 'Read timed out'}
PUBLICADO = ok(video_status='ready', subida='complete', proceso='complete', publicacion='complete', publicado=True,
               enlace='https://www.facebook.com/reel/777')
EN_PROCESO = ok(video_status='processing', subida='complete', proceso='in_progress', publicacion='not_started',
                publicado=False, enlace='')
SUBIDO = ok(video_status='upload_complete', subida='complete', proceso='not_started', publicacion='not_started',
            publicado=False, enlace='')


class Graph:
    """Servicios de Graph simulados: anotan cada llamada y responden lo programado (valor, lista o función)."""

    def __init__(self, **respuestas):
        self.llamadas, self.respuestas = [], respuestas

    def _r(self, nombre, *args, defecto=None):
        self.llamadas.append((nombre,) + args)
        valor = self.respuestas.get(nombre, defecto)
        if callable(valor):
            return valor(*args)
        if isinstance(valor, list):
            return valor.pop(0)
        return valor

    def nombres(self):
        return [llamada[0] for llamada in self.llamadas]

    def de(self, nombre):
        return [llamada for llamada in self.llamadas if llamada[0] == nombre]

    def crear_contenedor_reel(self, sid, url, caption='', share_to_feed=True, thumb_offset=None):
        return self._r('crear_contenedor_reel', sid, url, caption, share_to_feed, thumb_offset,
                       defecto=ok(creation_id='REEL1'))

    def estado_contenedor(self, sid, creation_id):
        return self._r('estado_contenedor', sid, creation_id, defecto=ok(status_code='FINISHED'))

    def publicar_contenedor(self, sid, creation_id):
        return self._r('publicar_contenedor', sid, creation_id, defecto=ok(post_id='1790555'))

    def enlace_media(self, sid, media_id):
        return self._r('enlace_media', sid, media_id, defecto='https://www.instagram.com/reel/ABC/')

    def cupo_publicacion(self, sid):
        return self._r('cupo_publicacion', sid, defecto=ok(usadas=1, total=100))

    def listar_publicaciones(self, sid, limite=25):
        return self._r('listar_publicaciones', sid, limite, defecto=ok(publicaciones=[]))

    def iniciar_reel(self, sid):
        return self._r('iniciar_reel', sid, defecto=ok(video_id='777', upload_url=''))

    def subir_reel(self, sid, video_id, url):
        return self._r('subir_reel', sid, video_id, url, defecto=ok())

    def publicar_reel(self, sid, video_id, descripcion=''):
        return self._r('publicar_reel', sid, video_id, descripcion, defecto=ok(post_id=''))

    def estado_reel(self, sid, video_id):
        return self._r('estado_reel', sid, video_id, defecto=PUBLICADO)


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo')
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.ajeno = Usuario.objects.create(username='ajeno', email='ajeno@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('Café Aurora IG', 'instagram', cls.dueno)
        cls.fb = cls.sesion('Café Aurora', 'messenger', cls.dueno)

    @classmethod
    def sesion(cls, nombre, proveedor, usuario):
        sesion = SesionWhatsApp.objects.create(nombre=nombre, proveedor=proveedor, estado='conectado', usuario=usuario,
                                               session_id=f'{proveedor}-{nombre}')
        if proveedor == 'instagram':
            ConfigInstagram.objects.create(sesion=sesion, ig_user_id=f'1784{sesion.pk}', page_id='p', access_token=TOKEN_IG,
                                           webhook_verify_token='v')
        else:
            ConfigMessenger.objects.create(sesion=sesion, page_id=f'10{sesion.pk}', access_token=TOKEN_FB,
                                           webhook_verify_token='v')
        return sesion

    def setUp(self):
        cache.clear()

    def pieza(self, *sesiones, estado='programada', cuando=None, duracion=24, formato='vertical', texto='Café de temporada',
              enlace=''):
        pieza = PublicacionProgramada(titulo='Reel de temporada', texto=texto, tipo='reel', enlace=enlace,
                                      programada_para=cuando or AHORA - timedelta(minutes=5), usuario_creacion=self.dueno,
                                      guion={'gancho': 'G', 'frases': ['A', 'B'], 'cierre': 'C'})
        pieza.video.save('reel.mp4', ContentFile(b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 64), save=False)
        pieza.duracion_seg, pieza.formato = duracion, formato
        pieza.save()
        for orden in range(3):
            medio = MedioPublicacion(publicacion=pieza, orden=orden, usuario_creacion=self.dueno)
            medio.imagen.save('imagen.jpg', ContentFile(imagen_bytes()), save=False)
            medio.save()
        for sesion in sesiones or (self.ig, self.fb):
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion, red=planificador.PROVEEDOR_RED[sesion.proveedor])
        if estado != 'borrador':
            pieza.estado, pieza.aprobada_por, pieza.aprobada_en = estado, self.dueno, AHORA - timedelta(days=1)
            pieza.huella_aprobada = planificador.huella(pieza)
            pieza.save()
        return pieza

    def destino(self, pieza, red=None):
        consulta = DestinoPublicacion.objects.filter(publicacion=pieza, status=True)
        return consulta.get(red=red) if red else consulta.get()

    def recargar(self, pieza):
        return PublicacionProgramada.objects.get(pk=pieza.pk)

    def correr(self, graph_ig=None, graph_fb=None, ahora=AHORA, pausas=None):
        return pp.publicar_pendientes(ahora=ahora, servicios={'instagram': graph_ig or Graph(), 'facebook': graph_fb or Graph()},
                                      pausa=(pausas.append if pausas is not None else (lambda _s: None)))


class RevisionTest(Base):
    def puntos(self, pieza):
        return planificador.revision(pieza, planificador.destinos_de(pieza), ahora=AHORA - timedelta(days=1))

    def test_duracion_formato_y_tamano(self):
        valido = self.pieza(estado='borrador', cuando=AHORA + timedelta(days=1))
        self.assertEqual(planificador.bloqueantes(self.puntos(valido)), [])
        corto = self.pieza(estado='borrador', duracion=2)
        largo = self.pieza(estado='borrador', duracion=95)
        horizontal = self.pieza(estado='borrador', formato='horizontal')
        self.assertIn('El video dura 2 s: un reel dura de 3 a 90 s. Ármalo de nuevo.', planificador.bloqueantes(self.puntos(corto)))
        self.assertIn('El video dura 95 s: un reel dura de 3 a 90 s. Ármalo de nuevo.', planificador.bloqueantes(self.puntos(largo)))
        self.assertIn('El video no es vertical 9:16: ármalo de nuevo.', planificador.bloqueantes(self.puntos(horizontal)))
        with mock.patch('whatsapp.planificador.tamano_video', return_value=150 * 1024 * 1024):
            self.assertIn('El video pesa 150,0 MB: hasta 100 MB.', planificador.bloqueantes(self.puntos(valido)))
        with mock.patch('whatsapp.planificador.tamano_video', return_value=None):
            self.assertIn('No se pudo leer el video: ármalo de nuevo.', planificador.bloqueantes(self.puntos(valido)))

    def test_aprobar_un_reel_con_video_listo(self):
        pieza = self.pieza(estado='borrador', cuando=datetime.now() + timedelta(days=1))
        self.assertEqual(planificador.aprobar(self.dueno, pieza.pk), 'Pieza aprobada: sale sola a su hora.')
        self.assertEqual(self.recargar(pieza).estado, 'programada')


class PublicarInstagramTest(Base):
    def test_contenedor_reels_con_la_url_publica_sondeo_y_una_sola_publicacion(self):
        pieza = self.pieza(self.ig)
        estados = [ok(status_code='IN_PROGRESS')] * 3 + [ok(status_code='FINISHED')]
        ig, pausas = Graph(estado_contenedor=list(estados)), []
        resumen = self.correr(graph_ig=ig, pausas=pausas)
        self.assertEqual(resumen['publicadas'], 1)
        llamada = ig.de('crear_contenedor_reel')[0]
        self.assertRegex(llamada[2], r'^https://fastchat\.ejemplo/media/planificador/u\d+/\d{4}/\d{2}/[0-9a-f]{32}\.mp4$')
        self.assertEqual(llamada[3:], ('Café de temporada', True, planificador.REEL_THUMB_MS))
        self.assertEqual(pausas, [pp.PAUSA_REEL_SEG] * 3)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo, destino.enlace_publicado, destino.id_contenedor),
                         ('publicada', '1790555', 'https://www.instagram.com/reel/ABC/', 'REEL1'))
        self.assertEqual(self.recargar(pieza).estado, 'publicada')
        segunda = Graph()
        self.correr(graph_ig=segunda)
        self.assertEqual(segunda.llamadas, [])

    def test_si_sigue_procesando_se_pospone_sin_gastar_intento_y_no_crea_otro_contenedor(self):
        pieza = self.pieza(self.ig)
        ig = Graph(estado_contenedor=ok(status_code='IN_PROGRESS'))
        pausas = []
        self.assertEqual(self.correr(graph_ig=ig, pausas=pausas)['pospuestas'], 1)
        self.assertEqual(len(ig.de('estado_contenedor')), pp.CONSULTAS_REEL)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.intentos, destino.error_codigo), ('pendiente', 0, 'contenedor_en_proceso'))
        self.assertIn('sigue procesando el video del reel', destino.error_detalle)
        luego = Graph()
        self.assertEqual(self.correr(graph_ig=luego, ahora=AHORA + timedelta(minutes=6))['publicadas'], 1)
        self.assertEqual(luego.de('crear_contenedor_reel'), [])
        self.assertEqual(luego.de('publicar_contenedor')[0][2], 'REEL1')

    def test_el_sondeo_no_pasa_del_plazo_de_la_corrida(self):
        self.pieza(self.ig)
        ig = Graph(estado_contenedor=ok(status_code='IN_PROGRESS'))
        pp.publicar_pendientes(ahora=AHORA, servicios={'instagram': ig, 'facebook': Graph()}, pausa=lambda _s: None,
                               segundos=5)
        self.assertEqual(len(ig.de('estado_contenedor')), 1)

    def test_tope_la_tolerancia_corta_un_reel_que_nunca_termina(self):
        pieza = self.pieza(self.ig, cuando=AHORA - timedelta(hours=3, minutes=1))
        ig = Graph()
        self.assertEqual(self.correr(graph_ig=ig)['vencidas'], 1)
        self.assertEqual(self.destino(pieza).error_codigo, 'fuera_de_hora')
        self.assertEqual(ig.llamadas, [])

    def test_error_al_procesar_el_video(self):
        pieza = self.pieza(self.ig)
        self.correr(graph_ig=Graph(estado_contenedor=ok(status_code='ERROR')))
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.error_codigo), ('error', 'contenedor'))
        self.assertEqual(destino.error_detalle, 'Instagram no pudo procesar el video del reel: revisa el formato y vuelve '
                                                'a armarlo.')

    def test_timeout_al_publicar_concilia_por_el_texto_y_no_publica_dos_veces(self):
        pieza = self.pieza(self.ig)
        ig = Graph(publicar_contenedor=SIN_RESPUESTA, estado_contenedor=[ok(status_code='FINISHED')] * 2)
        self.correr(graph_ig=ig)
        self.assertEqual(self.destino(pieza).estado, 'publicando')
        DestinoPublicacion.objects.filter(publicacion=pieza).update(bloqueado_hasta=AHORA - timedelta(minutes=1))
        publicado = {'id': '1790999', 'caption': 'Café de temporada', 'timestamp': '2026-11-30T15:01:00+0000',
                     'permalink': 'https://www.instagram.com/reel/XYZ/'}
        luego = Graph(estado_contenedor=ok(status_code='PUBLISHED'), listar_publicaciones=ok(publicaciones=[publicado]))
        self.correr(graph_ig=luego, ahora=AHORA + timedelta(minutes=11))
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo), ('publicada', '1790999'))
        self.assertEqual(luego.de('publicar_contenedor'), [])
        self.assertEqual(luego.de('crear_contenedor_reel'), [])

    def test_permiso_dice_que_falta_activar_en_meta(self):
        pieza = self.pieza(self.ig)
        ig = Graph(crear_contenedor_reel=fallo(10, status=403, mensaje=f'(#10) Permissions error token={TOKEN_IG}'))
        with mock.patch('whatsapp.permisos_cuenta.permisos_para', return_value=(['instagram_content_publish'], True)) as permisos:
            self.correr(graph_ig=ig)
        self.assertEqual(permisos.call_args[0][1], 'publicar')
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.error_codigo), ('error', 'permiso'))
        self.assertTrue(destino.error_detalle.startswith('Falta activar en Meta: instagram_content_publish'))
        self.assertNotIn(TOKEN_IG, destino.error_detalle)

    def test_permiso_del_reel_de_instagram_suma_pages_read_engagement(self):
        pieza = self.pieza(self.ig)
        ig = Graph(crear_contenedor_reel=fallo(10, status=403, mensaje='(#10) Permissions error'))
        with mock.patch('whatsapp.permisos_cuenta.permisos_para',
                        return_value=(['instagram_basic', 'instagram_content_publish'], False)):
            self.correr(graph_ig=ig)
        self.assertEqual(self.destino(pieza).error_detalle, 'Falta un permiso de Meta: revisa instagram_basic, '
                                                            'instagram_content_publish y pages_read_engagement')
        from whatsapp.permisos_cuenta import FUNCIONES
        self.assertNotIn('pages_read_engagement', dict((c, r) for c, _e, r in FUNCIONES['instagram'])['publicar'])

    def test_formato_rechazado_sin_token_en_lo_guardado(self):
        pieza = self.pieza(self.ig)
        ig = Graph(crear_contenedor_reel=fallo(36003, mensaje=f'Video inválido access_token={TOKEN_IG}'))
        self.correr(graph_ig=ig)
        destino = self.destino(pieza)
        self.assertEqual(destino.error_codigo, 'formato')
        self.assertTrue(destino.error_detalle.startswith('Instagram rechazó el video del reel (código 36003)'))
        self.assertNotIn(TOKEN_IG, destino.error_detalle + self.recargar(pieza).motivo_error)


class PublicarFacebookTest(Base):
    def test_iniciar_subir_y_publicar_una_sola_vez(self):
        pieza = self.pieza(self.fb, enlace='https://cafeaurora.ejemplo')
        fb = Graph()
        self.assertEqual(self.correr(graph_fb=fb)['publicadas'], 1)
        self.assertEqual(fb.nombres(), ['iniciar_reel', 'subir_reel', 'publicar_reel', 'estado_reel'])
        self.assertRegex(fb.de('subir_reel')[0][3], r'^https://fastchat\.ejemplo/media/planificador/.+\.mp4$')
        self.assertEqual(fb.de('publicar_reel')[0][2:], ('777', 'Café de temporada\n\nhttps://cafeaurora.ejemplo'))
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo, destino.id_contenedor, destino.enlace_publicado),
                         ('publicada', '777', '777', 'https://www.facebook.com/reel/777'))
        segunda = Graph()
        self.correr(graph_fb=segunda)
        self.assertEqual(segunda.llamadas, [])

    def test_publicando_en_proceso_espera_y_concilia_sin_publicar_otra_vez(self):
        pieza = self.pieza(self.fb)
        fb = Graph(estado_reel=EN_PROCESO)
        self.correr(graph_fb=fb)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_contenedor), ('publicando', '777'))
        DestinoPublicacion.objects.filter(pk=destino.pk).update(bloqueado_hasta=AHORA - timedelta(minutes=1))
        luego = Graph()
        self.correr(graph_fb=luego, ahora=AHORA + timedelta(minutes=11))
        self.assertEqual(luego.nombres(), ['estado_reel'])
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_timeout_al_publicar_no_duplica(self):
        pieza = self.pieza(self.fb)
        fb = Graph(publicar_reel=SIN_RESPUESTA, estado_reel=EN_PROCESO)
        self.correr(graph_fb=fb)
        self.assertEqual(self.destino(pieza).estado, 'publicando')
        self.assertEqual(len(fb.de('publicar_reel')), 1)

    def test_si_la_subida_falla_reintenta_con_el_mismo_video(self):
        pieza = self.pieza(self.fb)
        fb = Graph(subir_reel=fallo(2, status=500, mensaje=f'Oops {TOKEN_FB}'))
        self.assertEqual(self.correr(graph_fb=fb)['reintentos'], 1)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.intentos, destino.id_contenedor), ('pendiente', 1, '777'))
        self.assertNotIn(TOKEN_FB, destino.error_detalle)
        luego = Graph(estado_reel=[ok(video_status='uploading', subida='in_progress', proceso='not_started',
                                      publicacion='not_started', publicado=False, enlace=''), PUBLICADO])
        self.correr(graph_fb=luego, ahora=AHORA + timedelta(minutes=6))
        self.assertEqual(luego.nombres(), ['estado_reel', 'subir_reel', 'publicar_reel', 'estado_reel'])
        self.assertEqual(luego.de('subir_reel')[0][2], '777')
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_reintento_que_ya_habia_salido_no_vuelve_a_publicar(self):
        pieza = self.pieza(self.fb)
        DestinoPublicacion.objects.filter(publicacion=pieza).update(id_contenedor='777', ultimo_intento=AHORA - timedelta(minutes=20))
        fb = Graph()
        self.correr(graph_fb=fb)
        self.assertEqual(fb.nombres(), ['estado_reel'])
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_subido_sin_publicar_termina_con_el_mismo_video_sin_subir_otra_vez(self):
        pieza = self.pieza(self.fb)
        DestinoPublicacion.objects.filter(publicacion=pieza).update(id_contenedor='777')
        completado = ok(video_status='ready', subida='complete', proceso='complete', publicacion='complete',
                        publicado=False, enlace='')
        fb = Graph(estado_reel=[SUBIDO, completado])
        self.correr(graph_fb=fb)
        self.assertEqual(fb.nombres(), ['estado_reel', 'publicar_reel', 'estado_reel'])
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_video_con_error_en_meta(self):
        pieza = self.pieza(self.fb)
        fb = Graph(estado_reel=ok(video_status='error', subida='complete', proceso='error', publicacion='not_started',
                                  publicado=False, enlace=''))
        self.correr(graph_fb=fb)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.error_codigo), ('error', 'formato'))
        self.assertIn('Facebook no pudo procesar el video del reel', destino.error_detalle)

    def test_video_vencido_o_con_subida_fallida_empieza_de_nuevo(self):
        for numero, estado_video in enumerate(('expired', 'upload_failed')):
            with self.subTest(estado_video=estado_video):
                pieza = self.pieza(self.fb)
                DestinoPublicacion.objects.filter(publicacion=pieza).update(id_contenedor='666')
                fb = Graph(estado_reel=ok(video_status=estado_video, subida='error', proceso='not_started',
                                          publicacion='not_started', publicado=False, enlace=''))
                self.correr(graph_fb=fb)
                destino = self.destino(pieza)
                self.assertEqual((destino.estado, destino.id_contenedor, destino.intentos), ('pendiente', '', 0))
                self.assertEqual(fb.nombres(), ['estado_reel'])
                luego = Graph(iniciar_reel=ok(video_id=f'90{numero}', upload_url=''))
                self.correr(graph_fb=luego, ahora=AHORA + timedelta(minutes=1))
                self.assertEqual(luego.nombres(), ['iniciar_reel', 'subir_reel', 'publicar_reel', 'estado_reel'])
                self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_video_vencido_fuera_de_tolerancia_queda_vencido(self):
        pieza = self.pieza(self.fb, cuando=AHORA - timedelta(hours=2, minutes=59))
        DestinoPublicacion.objects.filter(publicacion=pieza).update(id_contenedor='666', estado='publicando',
                                                                      bloqueado_hasta=AHORA - timedelta(minutes=1))
        fb = Graph(estado_reel=ok(video_status='expired', subida='complete', proceso='not_started',
                                  publicacion='not_started', publicado=False, enlace=''))
        self.correr(graph_fb=fb, ahora=AHORA + timedelta(minutes=5))
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.error_codigo, destino.id_contenedor), ('error', 'fuera_de_hora', ''))

    def test_tope_de_30_reels_por_dia_en_la_pagina_espera_sin_gastar_intento(self):
        otra = self.pieza(self.fb)
        DestinoPublicacion.objects.filter(publicacion=otra).delete()
        for numero in range(pp.LIMITE_REELS_FB):
            hecha = PublicacionProgramada.objects.create(titulo=f'Reel {numero}', tipo='reel', programada_para=AHORA,
                                                         estado='publicada', usuario_creacion=self.dueno)
            DestinoPublicacion.objects.create(publicacion=hecha, sesion=self.fb, red='facebook', estado='publicada',
                                              publicada_en=AHORA - timedelta(hours=23), id_externo=f'v{numero}')
        pieza = self.pieza(self.fb)
        fb = Graph()
        self.assertEqual(self.correr(graph_fb=fb)['pospuestas'], 1)
        self.assertEqual(fb.llamadas, [])
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.intentos, destino.error_codigo), ('pendiente', 0, 'cupo_reels'))
        self.assertTrue(destino.error_detalle.startswith('Facebook permite 30 reels por día en esta página'))
        DestinoPublicacion.objects.filter(id_externo='v0').update(publicada_en=AHORA - timedelta(hours=25))
        self.correr(graph_fb=Graph(), ahora=AHORA + timedelta(minutes=61))
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_permiso_pide_los_permisos_de_pagina(self):
        pieza = self.pieza(self.fb)
        fb = Graph(iniciar_reel=fallo(200, status=403, mensaje='(#200) Requires pages_manage_posts permission'))
        with mock.patch('whatsapp.permisos_cuenta.permisos_para', return_value=(['pages_manage_posts'], False)) as permisos:
            self.correr(graph_fb=fb)
        self.assertEqual(permisos.call_args[0][1], 'historias')
        destino = self.destino(pieza)
        self.assertEqual(destino.error_codigo, 'permiso')
        self.assertEqual(destino.error_detalle, 'Falta un permiso de Meta: revisa pages_manage_posts')

    def test_instagram_y_facebook_en_la_misma_pieza_y_la_limpieza_a_los_30_dias(self):
        pieza = self.pieza()
        self.correr(graph_ig=Graph(), graph_fb=Graph())
        pieza = self.recargar(pieza)
        self.assertEqual(pieza.estado, 'publicada')
        nombre = os.path.join(MEDIOS, pieza.video.name)
        self.assertEqual(reel_cola.limpiar_videos(datetime.now()), 0)
        DestinoPublicacion.objects.filter(publicacion=pieza).update(publicada_en=datetime.now() - timedelta(days=31))
        self.assertEqual(reel_cola.limpiar_videos(datetime.now()), 1)
        self.assertFalse(os.path.exists(nombre))


class ServiciosGraphTest(Base):
    def respuesta(self, datos, estado=200):
        r = mock.Mock(status_code=estado, headers={'content-type': 'application/json'})
        r.json.return_value = datos
        r.text = str(datos)
        return r

    def test_instagram_crea_el_contenedor_reels(self):
        from meta.instagram import InstagramService
        with mock.patch('meta.instagram.requests.request', return_value=self.respuesta({'id': 'C9'})) as pedido:
            res = InstagramService().crear_contenedor_reel(self.ig.session_id, 'https://x/v.mp4', 'Hola', thumb_offset=1500)
        self.assertEqual(res['creation_id'], 'C9')
        args, kwargs = pedido.call_args
        self.assertTrue(args[1].endswith(f'/1784{self.ig.pk}/media'))
        self.assertEqual(kwargs['json'], {'media_type': 'REELS', 'video_url': 'https://x/v.mp4', 'caption': 'Hola',
                                          'share_to_feed': True, 'thumb_offset': 1500})

    def test_facebook_iniciar_publicar_y_estado(self):
        from meta.instagram import MessengerService
        servicio = MessengerService()
        with mock.patch('meta.instagram.requests.request', return_value=self.respuesta({'video_id': '55', 'upload_url': 'u'})) as pedido:
            self.assertEqual(servicio.iniciar_reel(self.fb.session_id)['video_id'], '55')
        self.assertEqual(pedido.call_args.kwargs['json'], {'upload_phase': 'start'})
        self.assertTrue(pedido.call_args.args[1].endswith(f'/10{self.fb.pk}/video_reels'))
        with mock.patch('meta.instagram.requests.request', return_value=self.respuesta({'success': True})) as pedido:
            self.assertTrue(servicio.publicar_reel(self.fb.session_id, '55', 'Texto')['success'])
        self.assertEqual(pedido.call_args.kwargs['json'], {'upload_phase': 'finish', 'video_id': '55',
                                                           'video_state': 'PUBLISHED', 'description': 'Texto'})
        estado = {'status': {'video_status': 'ready', 'uploading_phase': {'status': 'complete'},
                             'processing_phase': {'status': 'complete'},
                             'publishing_phase': {'status': 'complete', 'publish_status': 'published'}},
                  'permalink_url': '/reel/55/'}
        with mock.patch('meta.instagram.requests.request', return_value=self.respuesta(estado)):
            res = servicio.estado_reel(self.fb.session_id, '55')
        self.assertEqual((res['publicado'], res['subida'], res['proceso'], res['publicacion'], res['enlace']),
                         (True, 'complete', 'complete', 'complete', 'https://www.facebook.com/reel/55/'))
        completado = {'status': {'video_status': 'READY', 'uploading_phase': {'status': 'completed'},
                                 'processing_phase': {'status': 'completed'},
                                 'publishing_phase': {'status': 'completed', 'publish_status': 'published'}}}
        with mock.patch('meta.instagram.requests.request', return_value=self.respuesta(completado)):
            res = servicio.estado_reel(self.fb.session_id, '55')
        self.assertEqual((res['video_status'], res['subida'], res['proceso'], res['publicacion'], res['publicado']),
                         ('ready', 'complete', 'complete', 'complete', True))
        vencido = {'status': {'video_status': 'expired', 'uploading_phase': {'status': 'error'}}}
        with mock.patch('meta.instagram.requests.request', return_value=self.respuesta(vencido)):
            res = servicio.estado_reel(self.fb.session_id, '55')
        self.assertEqual((res['video_status'], res['subida'], res['publicado']), ('expired', 'error', False))

    def test_facebook_sube_con_file_url_a_rupload_y_no_deja_el_token(self):
        from meta.instagram import RUPLOAD_BASE, MessengerService
        from meta.urls import GRAPH_API_VERSION
        self.assertEqual(RUPLOAD_BASE, f'https://rupload.facebook.com/video-upload/{GRAPH_API_VERSION}')
        with mock.patch('meta.instagram.requests.post', return_value=self.respuesta({'success': True})) as pedido:
            self.assertTrue(MessengerService().subir_reel(self.fb.session_id, '55', 'https://x/v.mp4')['success'])
        self.assertEqual(pedido.call_args.args[0], f'{RUPLOAD_BASE}/55')
        self.assertEqual(pedido.call_args.kwargs['headers'], {'Authorization': f'OAuth {TOKEN_FB}', 'file_url': 'https://x/v.mp4'})
        import requests
        with mock.patch('meta.instagram.requests.post', side_effect=requests.ConnectionError(f'fallo {TOKEN_FB}')):
            res = MessengerService().subir_reel(self.fb.session_id, '55', 'https://x/v.mp4')
        self.assertFalse(res['success'])
        self.assertNotIn(TOKEN_FB, res['error'])


class PantallaTest(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        cls.dueno.groups.add(grupo)

    def test_el_panel_deja_aprobar_y_dice_lo_que_pasara(self):
        pieza = self.pieza(estado='borrador', cuando=datetime.now() + timedelta(days=1))
        cliente = Client()
        cliente.force_login(self.dueno)
        html = cliente.get(URL, {'pieza': pieza.pk}).content.decode()
        for esperado in ('Borrador · espera aprobación', 'Esto es lo que pasará al aprobar',
                         'Instagram (Café Aurora IG): sale un reel de 24 s', 'Facebook (Café Aurora): sale un reel de la página',
                         'Video de 24 s: Instagram y Facebook aceptan de 3 a 90 s'):
            self.assertIn(esperado, html)
        self.assertRegex(html, r'<button type="submit" class="btn pl-btn btn-primary"><i class="fa fa-check')
        self.assertNotIn('siguiente actualización', html)
        respuesta = cliente.post(URL, {'action': 'aprobar', 'pieza': pieza.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.recargar(pieza).estado, 'programada')
