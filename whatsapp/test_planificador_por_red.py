"""Pruebas del fallo parcial por red del Planificador (7-dic-2026): una pieza que salió en unas redes y falló en otras
se arregla desde la pantalla, red por red, con «Reintentar ahora» (solo ese destino, con candado), «Editar y
reintentar» (texto e imagen solo para esa red) y «Descartar esta red» (rastro de quién y cuándo); el estado se deriva
de los destinos («Publicada en 1 de 2 · 1 con error») y la política de reintentos automáticos no cambia. Graph
simulado y base SQLite en memoria, nunca red real ni Redis real:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_por_red
"""
import io
import os
import shutil
import tempfile
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import planificador, planificador_publicar as pp  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion, PerfilSesionWhatsApp,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)

_entorno = {}
MEDIOS = tempfile.mkdtemp(prefix='planificador_por_red_')
URL = '/publicaciones/planificador/'
TOKEN_IG = 'EAATOKENSECRETOIG789'


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def jpeg(ancho=1080, alto=1350):
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), (30, 90, 160)).save(salida, 'JPEG')
    return salida.getvalue()


class Graph:
    """Servicios de Graph simulados: anotan cada llamada y responden lo programado."""

    def __init__(self, **respuestas):
        self.llamadas, self.respuestas = [], respuestas

    def _r(self, nombre, *args, defecto=None):
        self.llamadas.append((nombre,) + args)
        valor = self.respuestas.get(nombre, defecto)
        return valor(*args) if callable(valor) else valor

    def nombres(self):
        return [llamada[0] for llamada in self.llamadas]

    def publicar_post(self, sid, mensaje, foto_url=None, link=None):
        return self._r('publicar_post', sid, mensaje, foto_url, link)

    def crear_contenedor(self, sid, url, caption=''):
        return self._r('crear_contenedor', sid, url, caption, defecto={'success': True, 'status': 200,
                                                                         'creation_id': 'IGC_NUEVO'})

    def estado_contenedor(self, sid, creation_id):
        return self._r('estado_contenedor', sid, creation_id,
                       defecto={'success': True, 'status': 200, 'status_code': 'FINISHED'})

    def publicar_contenedor(self, sid, creation_id):
        return self._r('publicar_contenedor', sid, creation_id, defecto={'success': True, 'status': 200,
                                                                           'post_id': '17999'})

    def enlace_media(self, sid, media_id):
        return self._r('enlace_media', sid, media_id, defecto='https://www.instagram.com/p/NUEVO/')

    def cupo_publicacion(self, sid):
        return self._r('cupo_publicacion', sid, defecto={'success': True, 'status': 200, 'usadas': 1, 'total': 50})

    def posts_en_ventana(self, sid, desde, hasta, limite=25, timeout=10):
        return self._r('posts_en_ventana', sid, desde, hasta, timeout,
                       defecto={'success': True, 'status': 200, 'publicaciones': [], 'hay_mas': False})

    def listar_publicaciones(self, sid, limite=25):
        return self._r('listar_publicaciones', sid, limite, defecto={'success': True, 'status': 200, 'publicaciones': []})


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo')
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True,
                                           first_name='Ana', last_name='Ríos')
        cls.asesor = Usuario.objects.create(username='asesor', email='asesor@ejemplo.com', is_staff=True)
        cls.ajeno = Usuario.objects.create(username='ajeno', email='ajeno@ejemplo.com', is_staff=True)
        cls.ig = SesionWhatsApp.objects.create(nombre='Café Aurora IG', proveedor='instagram', estado='conectado',
                                               usuario=cls.dueno, session_id='ig-aurora')
        ConfigInstagram.objects.create(sesion=cls.ig, ig_user_id='1784', page_id='p', access_token=TOKEN_IG,
                                       webhook_verify_token='v')
        cls.fb = SesionWhatsApp.objects.create(nombre='Café Aurora', proveedor='messenger', estado='conectado',
                                               usuario=cls.dueno, session_id='fb-aurora')
        ConfigMessenger.objects.create(sesion=cls.fb, page_id='10', access_token='EAAFB', webhook_verify_token='v')
        for sesion in (cls.ig, cls.fb):
            PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=cls.asesor, rol='asesor')
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(
            Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        for usuario in (cls.dueno, cls.asesor, cls.ajeno):
            usuario.groups.add(grupo)

    def setUp(self):
        cache.clear()
        self.ahora = datetime.now().replace(microsecond=0)
        pieza = PublicacionProgramada(titulo='Pieza a medias', texto='Café de temporada', tipo='publicacion',
                                      usuario_creacion=self.dueno, programada_para=self.ahora - timedelta(hours=1))
        pieza.imagen.save('imagen.jpg', ContentFile(jpeg()), save=False)
        pieza.save()
        self.ig_destino = DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.ig, red='instagram')
        self.fb_destino = DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.fb, red='facebook')
        pieza.estado, pieza.aprobada_por, pieza.aprobada_en = 'error', self.dueno, self.ahora - timedelta(hours=2)
        pieza.huella_aprobada = planificador.huella(pieza)
        pieza.save()
        DestinoPublicacion.objects.filter(pk=self.fb_destino.pk).update(
            estado='publicada', id_externo='10_99', enlace_publicado='https://www.facebook.com/10_99',
            publicada_en=self.ahora - timedelta(hours=1))
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(
            estado='error', error_codigo='formato', id_contenedor='IGC1', intentos=1,
            ultimo_intento=self.ahora - timedelta(minutes=58), fecha_modificacion=self.ahora - timedelta(minutes=58),
            error_detalle='Instagram rechazó la imagen o el texto (código 36003): revisa el formato.')
        self.pieza = pieza

    def entrar(self, usuario=None, csrf=False):
        cliente = Client(enforce_csrf_checks=csrf)
        cliente.force_login(usuario or self.dueno)
        return cliente

    def leer(self, modelo, destino):
        return modelo.objects.get(pk=destino.pk)

    def publicar(self, graph):
        with mock.patch.object(pp.Publicador, '_buscar_publicado', return_value=None):
            return pp.publicar_pendientes(ahora=datetime.now(), servicios={'instagram': graph, 'facebook': graph},
                                          pausa=lambda s: None)


class ReintentarAhoraTest(Base):
    def test_vuelve_a_la_cola_solo_ese_destino_y_publica_sin_tocar_facebook(self):
        with mock.patch.object(pp, 'lanzar_publicacion') as lanzar, self.captureOnCommitCallbacks(execute=True):
            respuesta = self.entrar().post(URL, {'action': 'reintentar_red', 'pieza': self.pieza.pk,
                                                 'destino': self.ig_destino.pk, 'pestana': 'tablero'})
        self.assertEqual(respuesta.status_code, 302)
        lanzar.assert_called_once_with()
        ig, fb = self.leer(DestinoPublicacion, self.ig_destino), self.leer(DestinoPublicacion, self.fb_destino)
        self.assertEqual((ig.estado, ig.id_contenedor, ig.intentos, ig.error_codigo), ('pendiente', 'IGC1', 0, ''))
        self.assertEqual((fb.estado, fb.id_externo), ('publicada', '10_99'))
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        self.assertEqual(pieza.estado, 'publicando')
        self.assertEqual(pieza.opciones_red[planificador.CLAVE_FALTANTES]['destinos'], [ig.pk])
        self.assertGreater(planificador.vence_destino(pieza, ig), self.ahora)
        graph = Graph()
        self.publicar(graph)
        self.assertNotIn('publicar_post', graph.nombres())
        self.assertNotIn('crear_contenedor', graph.nombres())
        self.assertIn(('publicar_contenedor', 'ig-aurora', 'IGC1'), graph.llamadas)
        self.assertEqual(self.leer(DestinoPublicacion, self.ig_destino).estado, 'publicada')
        self.assertEqual(PublicacionProgramada.objects.get(pk=self.pieza.pk).estado, 'publicada')

    def test_doble_clic_y_tarea_en_curso_no_lo_vuelven_a_poner_en_la_cola(self):
        planificador.reintentar_destino(self.dueno, self.pieza.pk, self.ig_destino.pk)
        with self.assertRaises(planificador.CambioNoPermitido) as ctx:
            planificador.reintentar_destino(self.dueno, self.pieza.pk, self.ig_destino.pk)
        self.assertEqual(str(ctx.exception), planificador.TEXTO_SIN_FALLO)
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(estado='publicando')
        for accion in (planificador.reintentar_destino, planificador.descartar_red):
            with self.assertRaises(planificador.CambioNoPermitido):
                accion(self.dueno, self.pieza.pk, self.ig_destino.pk)
        with self.assertRaises(planificador.CambioNoPermitido):
            planificador.reintentar_destino(self.dueno, self.pieza.pk, self.fb_destino.pk)
        self.assertEqual(self.leer(DestinoPublicacion, self.fb_destino).estado, 'publicada')

    def test_permisos_csrf_y_pieza_ajena(self):
        datos = {'action': 'reintentar_red', 'pieza': self.pieza.pk, 'destino': self.ig_destino.pk}
        self.assertEqual(self.entrar(self.asesor).post(URL, datos).status_code, 403)
        self.assertEqual(self.entrar(csrf=True).post(URL, datos).status_code, 403)
        self.assertEqual(self.entrar(self.ajeno).post(URL, datos)['Location'], URL)
        self.assertEqual(self.entrar().get(URL, datos).status_code, 200)
        self.assertEqual(self.leer(DestinoPublicacion, self.ig_destino).estado, 'error')
        with self.assertRaises(planificador.CambioNoPermitido) as ctx:
            planificador.reintentar_destino(self.dueno, self.pieza.pk, '999999')
        self.assertEqual(str(ctx.exception), planificador.TEXTO_RED_NO_ESTA)

    def test_cuenta_eliminada_no_se_reintenta(self):
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(error_codigo='cuenta_eliminada')
        with self.assertRaises(planificador.CambioNoPermitido):
            planificador.reintentar_destino(self.dueno, self.pieza.pk, self.ig_destino.pk)


class EditarYReintentarTest(Base):
    def test_texto_e_imagen_nuevos_solo_para_instagram(self):
        original = self.pieza.imagen.name
        imagen = SimpleUploadedFile('nueva.png', jpeg(1080, 1080), content_type='image/png')
        with mock.patch.object(pp, 'lanzar_publicacion'), self.captureOnCommitCallbacks(execute=True):
            respuesta = self.entrar().post(URL, {'action': 'editar_red', 'pieza': self.pieza.pk,
                                                 'destino': self.ig_destino.pk, 'texto_red': 'Café nuevo #cafe',
                                                 'imagen_red': imagen, 'pestana': 'tablero'})
        self.assertEqual(respuesta.status_code, 302)
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        propia = planificador.imagen_de_destino(pieza, self.ig_destino)
        self.assertTrue(propia.startswith(f'planificador/u{self.dueno.pk}/') and propia.endswith('.jpg'))
        self.assertTrue(pieza.imagen.storage.exists(propia))
        self.assertEqual(pieza.imagen.name, original)
        self.assertEqual(pp.texto_para(pieza, 'instagram'), 'Café de temporada')
        self.assertEqual((pieza.texto, pp.texto_para(pieza, 'instagram', self.ig_destino),
                          pp.texto_para(pieza, 'facebook', self.fb_destino)),
                         ('Café de temporada', 'Café nuevo #cafe', 'Café de temporada'))
        self.assertEqual(pp.url_publica(pieza, 'instagram', self.ig_destino), f'https://fastchat.ejemplo/media/{propia}')
        self.assertEqual(pp.url_publica(pieza, 'instagram'), f'https://fastchat.ejemplo/media/{original}')
        self.assertEqual(pp.url_publica(pieza, 'facebook'), f'https://fastchat.ejemplo/media/{original}')
        self.assertEqual(planificador.huella(pieza), pieza.huella_aprobada)
        self.assertEqual((pieza.estado, pieza.aprobada_por_id), ('publicando', self.dueno.pk))
        self.assertEqual(pieza.opciones_red[planificador.CLAVE_APROBADO_DESTINO][str(self.ig_destino.pk)]['usuario'],
                         self.dueno.pk)
        ig = self.leer(DestinoPublicacion, self.ig_destino)
        self.assertEqual((ig.estado, ig.id_contenedor), ('pendiente', ''))
        self.assertEqual(self.leer(DestinoPublicacion, self.fb_destino).estado, 'publicada')
        graph = Graph()
        self.publicar(graph)
        self.assertIn(('crear_contenedor', 'ig-aurora', f'https://fastchat.ejemplo/media/{propia}', 'Café nuevo #cafe'),
                      graph.llamadas)
        self.assertNotIn('publicar_post', graph.nombres())
        self.assertEqual(PublicacionProgramada.objects.get(pk=self.pieza.pk).estado, 'publicada')

    def test_imagen_que_instagram_no_acepta_no_se_guarda(self):
        antes = set(os.listdir(os.path.dirname(self.pieza.imagen.path)))
        imagen = SimpleUploadedFile('alta.jpg', jpeg(1080, 1920), content_type='image/jpeg')
        with self.assertRaises(planificador.CambioNoPermitido) as ctx:
            planificador.editar_destino(self.dueno, self.pieza.pk, self.ig_destino.pk, 'Café de temporada', imagen)
        self.assertIn('acepta de 4:5 a 1.91:1', str(ctx.exception))
        self.assertEqual(set(os.listdir(os.path.dirname(self.pieza.imagen.path))), antes)
        self.assertEqual(self.leer(DestinoPublicacion, self.ig_destino).estado, 'error')
        self.assertEqual(planificador.imagenes_propias(PublicacionProgramada.objects.get(pk=self.pieza.pk)), [])

    def test_sin_cambios_o_fallo_que_no_es_de_contenido(self):
        with self.assertRaises(planificador.CambioNoPermitido) as ctx:
            planificador.editar_destino(self.dueno, self.pieza.pk, self.ig_destino.pk, 'Café de temporada')
        self.assertEqual(str(ctx.exception), planificador.TEXTO_SIN_CAMBIOS)
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(error_codigo='permiso')
        with self.assertRaises(planificador.CambioNoPermitido) as ctx:
            planificador.editar_destino(self.dueno, self.pieza.pk, self.ig_destino.pk, 'Otro texto')
        self.assertEqual(str(ctx.exception), planificador.TEXTO_EDITAR_SOLO_CONTENIDO)
        with self.assertRaises(planificador.SinPermiso):
            planificador.editar_destino(self.asesor, self.pieza.pk, self.ig_destino.pk, 'Otro texto')

    def test_descartar_la_pieza_y_la_limpieza_borran_la_imagen_de_la_red(self):
        planificador.editar_destino(self.dueno, self.pieza.pk, self.ig_destino.pk, 'Café de temporada',
                                    SimpleUploadedFile('n.jpg', jpeg(1080, 1080), content_type='image/jpeg'))
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        propia = planificador.imagen_de_destino(pieza, self.ig_destino)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='publicada')
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(estado='publicada',
                                                                         publicada_en=self.ahora - timedelta(days=40))
        DestinoPublicacion.objects.filter(pk=self.fb_destino.pk).update(publicada_en=self.ahora - timedelta(days=40))
        pp.limpiar_medios(ahora=self.ahora)
        self.assertFalse(pieza.imagen.storage.exists(propia))
        self.assertFalse(pieza.imagen.storage.exists(pieza.imagen.name))


class DescartarRedTest(Base):
    def test_queda_publicada_en_facebook_con_rastro(self):
        from whatsapp.view_planificador import FuenteReal, condicion_pestana, presentar
        fuente = FuenteReal(self.dueno)
        respuesta = self.entrar().post(URL, {'action': 'descartar_red', 'pieza': self.pieza.pk,
                                             'destino': self.ig_destino.pk, 'pestana': 'tablero'})
        self.assertEqual(respuesta.status_code, 302)
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        self.assertEqual(pieza.estado, 'publicada')
        self.assertFalse(self.leer(DestinoPublicacion, self.ig_destino).status)
        self.assertEqual(self.leer(DestinoPublicacion, self.fb_destino).estado, 'publicada')
        nota = planificador.no_publicados(pieza)[0]
        self.assertEqual((nota['red'], nota['usuario'], nota['persona'], nota['destino']),
                         ('instagram', self.dueno.pk, 'Ana Ríos', self.ig_destino.pk))
        self.assertIn('36003', nota['error'])
        self.assertFalse(fuente.base.filter(condicion_pestana('arreglar', self.ahora)).filter(pk=pieza.pk).exists())
        dia = f'{datetime.now():%d/%m}'
        self.assertEqual(presentar(pieza, self.ahora).linea_estado,
                         ('publicada', 'Publicada'))
        lista = self.entrar().get(URL, {'pestana': 'tablero', 'estado': 'publicada'}).content.decode()
        self.assertIn('pl-estado-publicada">Publicada<', lista)
        self.assertIn(f'pl-pieza-descartadas">Instagram descartada por Ana Ríos el {dia}<', lista)
        self.assertNotIn('con error', lista)
        semana = self.entrar().get(URL, {'pestana': 'plan', 'semana': pieza.programada_para.strftime('%Y-%m-%d')})
        tarjeta = semana.content.decode().split('Pieza a medias')[1].split('</article>')[0]
        self.assertNotIn('cs-post-aviso', tarjeta)
        self.assertNotIn('cs-et-rojo', tarjeta)
        from django.contrib.admin.models import LogEntry
        self.assertTrue(LogEntry.objects.filter(user_id=self.dueno.pk, object_id=str(pieza.pk),
                                                change_message__startswith='Descartó sin publicar').exists())

    def test_descartada_junto_a_otra_con_error_solo_cuenta_las_que_siguen(self):
        tk = SesionWhatsApp.objects.create(nombre='Café TikTok', proveedor='messenger', estado='conectado',
                                           usuario=self.dueno, session_id='fb-otra')
        ConfigMessenger.objects.create(sesion=tk, page_id='11', access_token='EAAFB2', webhook_verify_token='v')
        otra = DestinoPublicacion.objects.create(publicacion=self.pieza, sesion=tk, red='facebook', estado='error',
                                                 error_codigo='formato')
        planificador.descartar_red(self.dueno, self.pieza.pk, otra.pk)
        from whatsapp.view_planificador import presentar
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        self.assertEqual(presentar(pieza, self.ahora).linea_estado,
                         ('error', 'Publicada en 1 de 2 · 1 con error'))
        self.assertEqual(presentar(pieza, self.ahora).descartadas,
                         f'Facebook descartada por Ana Ríos el {datetime.now():%d/%m}')

    def test_con_otra_red_pendiente_rehace_la_huella_y_la_tarea_sigue(self):
        DestinoPublicacion.objects.filter(pk=self.fb_destino.pk).update(estado='pendiente', id_externo='',
                                                                         enlace_publicado='', publicada_en=None)
        PublicacionProgramada.objects.filter(pk=self.pieza.pk).update(estado='publicando')
        planificador.descartar_red(self.dueno, self.pieza.pk, self.ig_destino.pk)
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        self.assertEqual(pieza.estado, 'programada')
        self.assertEqual(planificador.huella(pieza), pieza.huella_aprobada)
        graph = Graph(publicar_post={'success': True, 'status': 200, 'post_id': '10_100'})
        with mock.patch.object(pp.Publicador, '_buscar_publicado', return_value=None):
            pp.publicar_pendientes(ahora=datetime.now(), servicios={'instagram': graph, 'facebook': graph},
                                   pausa=lambda s: None)
        self.assertEqual(graph.nombres(), ['publicar_post'])
        self.assertEqual(PublicacionProgramada.objects.get(pk=self.pieza.pk).estado, 'publicada')

    def test_la_unica_red_no_se_descarta(self):
        DestinoPublicacion.objects.filter(pk=self.fb_destino.pk).delete()
        with self.assertRaises(planificador.CambioNoPermitido) as ctx:
            planificador.descartar_red(self.dueno, self.pieza.pk, self.ig_destino.pk)
        self.assertEqual(str(ctx.exception), planificador.TEXTO_UNICA_RED)


class PantallaTest(Base):
    def test_lista_y_detalle_muestran_el_fallo_por_red_con_sus_tres_acciones(self):
        lista = self.entrar().get(URL, {'pestana': 'tablero', 'estado': 'arreglar'}).content.decode()
        ig = self.ig_destino.pk
        for esperado in ('Publicada en 1 de 2 · 1 con error', 'Instagram · Café Aurora IG:', 'Formato rechazado',
                         'código 36003', 'Falló el ', 'Intentos: 1 de 3', 'Te toca a ti:', 'Editar y reintentar',
                         'value="reintentar_red"', 'value="descartar_red"', f'name="destino" value="{ig}"',
                         f'id="pl-red-modal-{ig}"', 'value="editar_red"', 'enctype="multipart/form-data"',
                         'data-pl-pasara="Esto es lo que pasará: Sale ahora solo en Instagram (Café Aurora IG)',
                         'Facebook (Café Aurora), donde ya salió, no se vuelve a publicar',
                         'class="btn btn-danger pl-btn"', 'Descartar esta red', 'En Facebook sí salió.'):
            self.assertIn(esperado, lista, esperado)
        self.assertNotIn(f'name="destino" value="{self.fb_destino.pk}"', lista)
        detalle = self.entrar().get(URL, {'pestana': 'tablero', 'pieza': self.pieza.pk}).content.decode()
        panel = detalle.split('id="pl-detalle"')[1]
        for esperado in ('Publicada en 1 de 2 · 1 con error', f'id="pl-red-modal-{ig}-detalle"', 'Reintentar ahora',
                         'Esto es lo que pasará:', 'Lo que cambies sale ahora solo en Instagram (Café Aurora IG)',
                         'Texto solo para Instagram', 'name="imagen_red"', 'En Facebook (Café Aurora) sí salió.',
                         'href="https://www.facebook.com/10_99" target="_blank" rel="noopener noreferrer"'):
            self.assertIn(esperado, panel, esperado)
        self.assertNotIn('value="publicar_faltantes"', panel)
        asesor = self.entrar(self.asesor).get(URL, {'pestana': 'tablero', 'estado': 'arreglar'}).content.decode()
        for oculto in ('value="reintentar_red"', 'value="descartar_red"', 'value="editar_red"'):
            self.assertNotIn(oculto, asesor)

    def test_calendario_dice_el_resumen_por_red(self):
        semana = self.entrar().get(URL, {'pestana': 'plan', 'semana': self.pieza.programada_para.strftime('%Y-%m-%d')})
        self.assertIn('Publicada en 1 de 2 · 1 con error', semana.content.decode())


class PoliticaDeReintentosTest(Base):
    def test_solo_los_fallos_pasajeros_se_reintentan_solos(self):
        self.assertEqual(pp.ESPERAS_REINTENTO, (timedelta(minutes=5), timedelta(minutes=15)))
        self.assertEqual(DestinoPublicacion._meta.get_field('max_intentos').default, 3)
        casos = {('transitorio', 500): {'success': False, 'status': 500, 'error': {'code': 1}},
                 ('transitorio', 429): {'success': False, 'status': 429, 'error': {}},
                 ('cupo', 400): {'success': False, 'status': 400, 'error': {'code': 4}},
                 ('desconocido', None): {'success': False, 'status': None, 'error': 'timeout'},
                 ('permiso', 403): {'success': False, 'status': 403, 'error': {'code': 10}},
                 ('formato', 400): {'success': False, 'status': 400, 'error': {'code': 36003}}}
        for (clase, _), respuesta in casos.items():
            self.assertEqual(pp.clasificar(respuesta)[0], clase)

    def test_un_fallo_de_contenido_no_gasta_reintentos_automaticos(self):
        planificador.reintentar_destino(self.dueno, self.pieza.pk, self.ig_destino.pk)
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(id_contenedor='')
        graph = Graph(crear_contenedor={'success': False, 'status': 400,
                                        'error': {'code': 36003, 'message': f'Bad aspect ratio {TOKEN_IG}'}})
        self.publicar(graph)
        ig = self.leer(DestinoPublicacion, self.ig_destino)
        self.assertEqual((ig.estado, ig.error_codigo, ig.intentos, ig.proximo_intento), ('error', 'formato', 0, None))
        self.assertNotIn(TOKEN_IG, ig.error_detalle)
        self.assertEqual(PublicacionProgramada.objects.get(pk=self.pieza.pk).estado, 'error')


class RevisionDeLaPrimeraPasadaTest(Base):
    """Hallazgos de la revisión independiente: carrera con `recalcular` (I1), duplicado en Facebook sin texto (I2),
    hora original en «esto es lo que pasará» (M1), permiso solo sobre la cuenta que falló (M2), traducción del permiso
    de ESTE destino (M3) y una sola vía para reintentar (M4)."""

    def facebook_sin_texto_por_revisar(self):
        PublicacionProgramada.objects.filter(pk=self.pieza.pk).update(texto='')
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(huella_aprobada=planificador.huella(pieza))
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(
            estado='publicada', id_externo='1799', error_codigo='', error_detalle='')
        DestinoPublicacion.objects.filter(pk=self.fb_destino.pk).update(
            estado='revisar', id_externo='', enlace_publicado='', publicada_en=None, error_codigo='revisar',
            ultimo_intento=self.ahora - timedelta(minutes=50), error_detalle='No se confirmó si salió en Facebook.')

    def test_i1_no_se_reintenta_mientras_otra_red_se_publica(self):
        DestinoPublicacion.objects.filter(pk=self.fb_destino.pk).update(estado='publicando')
        PublicacionProgramada.objects.filter(pk=self.pieza.pk).update(estado='publicando')
        with self.assertRaises(planificador.CambioNoPermitido) as ctx:
            planificador.reintentar_destino(self.dueno, self.pieza.pk, self.ig_destino.pk)
        self.assertEqual(str(ctx.exception), planificador.TEXTO_ESPERA_PUBLICANDO)
        html = self.entrar().get(URL, {'pestana': 'tablero', 'pieza': self.pieza.pk}).content.decode()
        self.assertNotIn('value="reintentar_red"', html)

    def test_i1_recalcular_bloquea_la_pieza_antes_de_leer_los_destinos(self):
        from django.db.models.query import QuerySet
        orden, original_bloquear, original_iter = [], QuerySet.select_for_update, QuerySet._fetch_all

        def bloquear(consulta, *args, **kwargs):
            orden.append(('bloquear', consulta.model.__name__))
            return original_bloquear(consulta, *args, **kwargs)

        def leer(consulta):
            if consulta.model is DestinoPublicacion and consulta._result_cache is None:
                orden.append(('leer', 'DestinoPublicacion'))
            return original_iter(consulta)

        with mock.patch.object(QuerySet, 'select_for_update', bloquear), mock.patch.object(QuerySet, '_fetch_all', leer):
            pp.recalcular(self.pieza.pk, self.ahora, desde=('error',))
        self.assertEqual(orden[:2], [('bloquear', 'PublicacionProgramada'), ('leer', 'DestinoPublicacion')])

    def test_i1_una_pieza_atascada_con_un_destino_pendiente_sale_igual(self):
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(estado='pendiente', error_codigo='',
                                                                         proximo_intento=None)
        self.assertEqual(PublicacionProgramada.objects.get(pk=self.pieza.pk).estado, 'error')
        graph = Graph()
        self.publicar(graph)
        self.assertIn(('publicar_contenedor', 'ig-aurora', 'IGC1'), graph.llamadas)
        self.assertEqual(self.leer(DestinoPublicacion, self.ig_destino).estado, 'publicada')
        self.assertEqual(PublicacionProgramada.objects.get(pk=self.pieza.pk).estado, 'publicada')

    def test_i2_si_ya_salio_en_facebook_queda_publicada_sin_volver_a_publicar(self):
        self.facebook_sin_texto_por_revisar()
        comprobar = mock.Mock(return_value=('salio', '10_77', 'https://www.facebook.com/10_77'))
        mensaje = planificador.reintentar_destino(self.dueno, self.pieza.pk, self.fb_destino.pk, comprobar=comprobar)
        self.assertIn('Ya había salido', mensaje)
        fb = self.leer(DestinoPublicacion, self.fb_destino)
        self.assertEqual((fb.estado, fb.id_externo), ('publicada', '10_77'))
        self.assertEqual(PublicacionProgramada.objects.get(pk=self.pieza.pk).estado, 'publicada')

    def test_i2_sin_poder_comprobar_exige_la_confirmacion_y_despues_no_busca(self):
        self.facebook_sin_texto_por_revisar()
        dudoso = mock.Mock(return_value=('dudoso',))
        with self.assertRaises(planificador.CambioNoPermitido) as ctx:
            planificador.reintentar_destino(self.dueno, self.pieza.pk, self.fb_destino.pk, comprobar=dudoso)
        self.assertEqual(str(ctx.exception), planificador.TEXTO_CONFIRMAR_REVISADO)
        self.assertEqual(self.leer(DestinoPublicacion, self.fb_destino).estado, 'revisar')
        with self.assertRaises(planificador.CambioNoPermitido):
            planificador.reintentar(self.dueno, self.pieza.pk)
        html = self.entrar().get(URL, {'pestana': 'tablero', 'estado': 'arreglar'}).content.decode()
        for esperado in ('name="revisado" value="1" required', 'Revisé la página y no salió',
                         'href="https://www.facebook.com/10" target="_blank"', 'solo sale si confirmas'):
            self.assertIn(esperado, html)
        planificador.reintentar_destino(self.dueno, self.pieza.pk, self.fb_destino.pk, revisado=True, comprobar=dudoso)
        fb = self.leer(DestinoPublicacion, self.fb_destino)
        self.assertEqual((fb.estado, fb.ultimo_intento), ('pendiente', None))
        graph = Graph(publicar_post={'success': True, 'status': 200, 'post_id': '10_101'})
        pp.publicar_pendientes(ahora=datetime.now(), servicios={'instagram': graph, 'facebook': graph},
                               pausa=lambda s: None)
        self.assertEqual(graph.nombres(), ['publicar_post'])

    def test_i2_n3_n4_la_pagina_se_revisa_en_una_ventana_acotada_y_por_tipo(self):
        self.facebook_sin_texto_por_revisar()
        destino = self.leer(DestinoPublicacion, self.fb_destino)
        dentro = (destino.ultimo_intento + timedelta(minutes=2) + timedelta(hours=5)).strftime('%Y-%m-%dT%H:%M:%S+0000')
        foto = {'id': '10_55', 'texto': '', 'tipo': 'photo', 'enlace': 'https://f/55', 'fecha': dentro}
        casos = (([foto, dict(foto, id='10_1', texto='Otro'), dict(foto, id='10_2', tipo='video_inline'),
                   dict(foto, id='10_3', tipo='album')], False, ('salio', '10_55', 'https://f/55')),
                 ([dict(foto, tipo='video_inline'), dict(foto, id='10_4', tipo='share')], False, ('no',)),
                 ([], True, ('dudoso',)),
                 ([foto, dict(foto, id='10_56')], False, ('dudoso',)),
                 ([dict(foto, tipo='algo_nuevo')], False, ('dudoso',)),
                 ([dict(foto, fecha=(destino.ultimo_intento + timedelta(hours=6)).strftime('%Y-%m-%dT%H:%M:%S+0000'))],
                  False, ('no',)),
                 ([dict(foto, fecha='')], False, ('dudoso',)))
        for publicaciones, hay_mas, esperado in casos:
            graph = Graph(posts_en_ventana={'success': True, 'status': 200, 'publicaciones': publicaciones,
                                            'hay_mas': hay_mas})
            self.assertEqual(pp.comprobar_sin_texto(destino, {'instagram': graph, 'facebook': graph}), esperado)
        _, _, desde, hasta, timeout = graph.llamadas[0]
        from zoneinfo import ZoneInfo
        from django.conf import settings
        inicio = (destino.ultimo_intento - pp.HOLGURA_CONCILIAR).replace(tzinfo=ZoneInfo(settings.TIME_ZONE))
        self.assertEqual((desde, hasta - desde, timeout),
                         (inicio.timestamp(), (pp.HOLGURA_CONCILIAR + pp.VENTANA_INTENTO).total_seconds(), 10))
        graph = Graph(posts_en_ventana={'success': False, 'status': None, 'error': 'timeout'})
        self.assertEqual(pp.comprobar_sin_texto(destino, {'instagram': graph, 'facebook': graph}), ('dudoso',))

    def test_n1_editar_una_cuenta_no_toca_otra_cuenta_de_la_misma_red(self):
        otra = SesionWhatsApp.objects.create(nombre='Otra marca IG', proveedor='instagram', estado='conectado',
                                             usuario=self.ajeno, session_id='ig-otra')
        ConfigInstagram.objects.create(sesion=otra, ig_user_id='1785', page_id='q', access_token='EAAOTRA',
                                       webhook_verify_token='v')
        supervisor = Usuario.objects.create(username='sup_ig', email='sup@ejemplo.com', is_staff=True)
        for sesion, rol in ((self.ig, 'supervisor'), (self.fb, 'asesor'), (otra, 'asesor')):
            PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=supervisor, rol=rol)
        otro = DestinoPublicacion.objects.create(publicacion=self.pieza, sesion=otra, red='instagram', estado='error',
                                                 error_codigo='formato')
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(huella_aprobada=planificador.huella(pieza))
        planificador.editar_destino(supervisor, self.pieza.pk, self.ig_destino.pk, 'Solo para Café Aurora IG')
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        self.assertEqual(pp.texto_para(pieza, 'instagram', self.ig_destino), 'Solo para Café Aurora IG')
        self.assertEqual(pp.texto_para(pieza, 'instagram', otro), 'Café de temporada')
        self.assertEqual((pieza.aprobada_por_id, self.leer(DestinoPublicacion, otro).estado), (self.dueno.pk, 'error'))
        with self.assertRaises(planificador.SinPermiso):
            planificador.editar_destino(supervisor, self.pieza.pk, otro.pk, 'Cambio ajeno')

    def test_n2_el_rescate_solo_mira_piezas_recientes_y_nunca_publica_tarde(self):
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(estado='pendiente', error_codigo='',
                                                                         proximo_intento=None)
        PublicacionProgramada.objects.filter(pk=self.pieza.pk).update(programada_para=self.ahora - timedelta(days=3))
        vieja = PublicacionProgramada.objects.create(titulo='Vieja', texto='x', tipo='publicacion', estado='error',
                                                     usuario_creacion=self.dueno,
                                                     programada_para=self.ahora - timedelta(days=10))
        DestinoPublicacion.objects.create(publicacion=vieja, sesion=self.fb, red='facebook', estado='pendiente')
        self.assertEqual(list(pp.atascadas(datetime.now()).values_list('publicacion_id', flat=True)), [self.pieza.pk])
        graph = Graph()
        self.publicar(graph)
        self.assertEqual(graph.nombres(), [])
        ig = self.leer(DestinoPublicacion, self.ig_destino)
        self.assertEqual((ig.estado, ig.error_codigo), ('error', 'fuera_de_hora'))
        self.assertEqual(PublicacionProgramada.objects.get(pk=vieja.pk).estado, 'error')

    def test_n5_permiso_sin_traduccion_anotada_usa_el_fallo_de_ese_intento_o_un_texto_neutro(self):
        from seguridad.models import FalloPermisoRed
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(
            error_codigo='permiso', error_detalle='Falta activar en Meta: instagram_content_publish')
        destino = self.leer(DestinoPublicacion, self.ig_destino)
        fila = FalloPermisoRed.objects.create(red='meta', canal='instagram', permiso='instagram_content_publish',
                                              codigo='Graph 10', origen='publicar', sesion_id=self.ig.pk,
                                              quien='plataforma', fecha=destino.ultimo_intento + timedelta(seconds=20))
        lista = self.entrar().get(URL, {'pestana': 'tablero', 'estado': 'arreglar'}).content.decode()
        self.assertIn('Le toca a la plataforma:', lista)
        self.assertIn('permiso: instagram_content_publish', lista)
        FalloPermisoRed.objects.filter(pk=fila.pk).update(fecha=destino.ultimo_intento - timedelta(days=1))
        lista = self.entrar().get(URL, {'pestana': 'tablero', 'estado': 'arreglar'}).content.decode()
        self.assertIn('Falta un permiso:</strong> Revisa en Conexiones si hay que reconectar', lista)
        self.assertNotIn('Te toca a ti:</strong> Reconecta', lista)
        self.assertNotIn('Le toca a la plataforma:', lista)

    def test_n7_cada_destino_usa_solo_su_ventana(self):
        from seguridad.models import FalloPermisoRed
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(error_codigo='permiso')
        destino = self.leer(DestinoPublicacion, self.ig_destino)
        otro = SimpleNamespace(id=999, sesion_id=self.ig.pk, ultimo_intento=destino.ultimo_intento + timedelta(hours=4),
                               fallo_en=destino.ultimo_intento + timedelta(hours=4))
        propio = SimpleNamespace(id=destino.pk, sesion_id=self.ig.pk, ultimo_intento=destino.ultimo_intento,
                                 fallo_en=destino.fecha_modificacion)
        FalloPermisoRed.objects.create(red='meta', canal='instagram', permiso='pages_manage_posts', codigo='Graph 10',
                                       origen='publicar', sesion_id=self.ig.pk, quien='plataforma',
                                       fecha=destino.ultimo_intento + timedelta(hours=2))
        self.assertEqual(planificador.traducciones_del_intento([propio, otro]), {})
        with mock.patch.object(planificador, 'MAXIMO_VENTANAS_PERMISO', 1):
            FalloPermisoRed.objects.create(red='meta', canal='instagram', permiso='x', codigo='Graph 10',
                                           origen='publicar', sesion_id=self.ig.pk, quien='plataforma',
                                           fecha=otro.ultimo_intento)
            self.assertEqual(planificador.traducciones_del_intento([propio, otro]), {})

    def test_m1_esto_es_lo_que_pasara_dice_la_hora_original(self):
        PublicacionProgramada.objects.filter(pk=self.pieza.pk).update(programada_para=self.ahora - timedelta(days=2))
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        linea = planificador.que_pasara_reintentar(pieza, self.ig_destino, planificador._destinos_vivos(pieza), self.ahora)
        hora = pieza.programada_para
        self.assertTrue(linea.startswith(f'Estaba programada para el {hora:%d/%m} a las {hora:%H:%M} y esa hora ya pasó: '
                                         f'sale ahora solo en Instagram'), linea)
        a_tiempo = planificador.que_pasara_reintentar(self.pieza, self.ig_destino, [], self.pieza.programada_para)
        self.assertTrue(a_tiempo.startswith('Sale ahora solo en Instagram'), a_tiempo)

    def test_m2_basta_ser_supervisor_de_la_cuenta_que_fallo(self):
        supervisor = Usuario.objects.create(username='sup_ig', email='sup@ejemplo.com', is_staff=True)
        PerfilSesionWhatsApp.objects.create(sesion=self.ig, usuario=supervisor, rol='supervisor')
        PerfilSesionWhatsApp.objects.create(sesion=self.fb, usuario=supervisor, rol='asesor')
        planificador.reintentar_destino(supervisor, self.pieza.pk, self.ig_destino.pk)
        self.assertEqual(self.leer(DestinoPublicacion, self.ig_destino).estado, 'pendiente')
        DestinoPublicacion.objects.filter(pk=self.fb_destino.pk).update(estado='error', error_codigo='formato')
        PublicacionProgramada.objects.filter(pk=self.pieza.pk).update(estado='error')
        with self.assertRaises(planificador.SinPermiso):
            planificador.reintentar_destino(supervisor, self.pieza.pk, self.fb_destino.pk)

    def test_m3_el_permiso_que_se_explica_es_el_de_este_destino(self):
        from seguridad.models import FalloPermisoRed
        FalloPermisoRed.objects.create(red='meta', canal='instagram', permiso='pages_manage_posts', codigo='Graph 10',
                                       origen='publicar', sesion_id=self.ig.pk, quien='cliente')
        DestinoPublicacion.objects.filter(pk=self.ig_destino.pk).update(estado='pendiente', error_codigo='',
                                                                         id_contenedor='')
        PublicacionProgramada.objects.filter(pk=self.pieza.pk).update(estado='publicando')
        graph = Graph(crear_contenedor={'success': False, 'status': 403, 'error': {
            'code': 10, 'message': '(#10) Application does not have permission for instagram_content_publish'}})
        with mock.patch('seguridad.fallos_permisos._en_app_meta', return_value='sin_aprobar'), \
                mock.patch('whatsapp.permisos_cuenta.permisos_para', return_value=(['instagram_content_publish'], True)):
            self.publicar(graph)
        pieza = PublicacionProgramada.objects.get(pk=self.pieza.pk)
        anotado = planificador.traduccion_permiso(pieza, self.ig_destino)
        self.assertEqual((anotado['quien'], anotado['permiso']), ('plataforma', 'instagram_content_publish'))
        lista = self.entrar().get(URL, {'pestana': 'tablero', 'estado': 'arreglar'}).content.decode()
        self.assertIn('Le toca a la plataforma:', lista)
        self.assertIn('permiso: instagram_content_publish', lista)
        self.assertNotIn('pages_manage_posts', lista)


class EsperaConciliarTest(SimpleTestCase):
    def test_pregunta_al_minuto_luego_a_los_2_y_5_y_despues_cada_10(self):
        from types import SimpleNamespace as N
        from whatsapp import planificador_publicar as pp
        ahora = datetime(2026, 12, 10, 16, 40)
        espera = lambda minutos: pp.espera_conciliar(N(ultimo_intento=ahora - timedelta(minutes=minutos)), ahora)
        self.assertEqual(espera(0.2), timedelta(minutes=1))
        self.assertEqual(espera(3), timedelta(minutes=2))
        self.assertEqual(espera(10), timedelta(minutes=5))
        self.assertEqual(espera(20), pp.LEASE)
        self.assertEqual(pp.espera_conciliar(N(ultimo_intento=None), ahora), pp.LEASE)


class EnlaceRespaldoTest(SimpleTestCase):
    def test_tiktok_lleva_al_perfil_y_youtube_linkedin_se_arman_con_su_id(self):
        from types import SimpleNamespace as N
        from whatsapp.planificador import enlace_respaldo as _enlace_respaldo
        self.assertEqual(_enlace_respaldo(N(red='tiktok', id_externo='', sesion=N(nombre='hectorllerena27'))),
                         'https://www.tiktok.com/@hectorllerena27')
        self.assertEqual(_enlace_respaldo(N(red='tiktok', id_externo='', sesion=N(nombre='Mi cuenta <x>'))), '')
        self.assertEqual(_enlace_respaldo(N(red='youtube', id_externo='dQw4w9WgXcQ', sesion=None)),
                         'https://www.youtube.com/watch?v=dQw4w9WgXcQ')
        self.assertEqual(_enlace_respaldo(N(red='linkedin', id_externo='urn:li:share:7123', sesion=None)),
                         'https://www.linkedin.com/feed/update/urn:li:share:7123')
        self.assertEqual(_enlace_respaldo(N(red='facebook', id_externo='1_2', sesion=None)), '')
