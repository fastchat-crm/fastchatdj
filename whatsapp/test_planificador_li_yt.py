"""Pruebas de LinkedIn y YouTube como destinos del Planificador (entrega 2): cuentas, formulario con lo que pide
YouTube, publicación con los servicios de youtube/ y linkedin/ simulados, cuota, fallos por red y la comprobación de
una subida «por revisar» antes de reintentar. SQLite en memoria, nunca red real:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_li_yt
"""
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
from django.test import TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import planificador, planificador_publicar as pp  # noqa: E402
from whatsapp.cuentas_oauth import ErrorRed  # noqa: E402
from whatsapp.models import ConfigOAuthRed, DestinoPublicacion, PublicacionProgramada, SesionWhatsApp  # noqa: E402

_entorno = {}
MEDIOS = tempfile.mkdtemp(prefix='planificador_li_yt_')
VIDEO = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 2036
YOUTUBE = {'titulo': 'Café de temporada', 'etiquetas': ['cafe'], 'privacidad': 'unlisted', 'para_ninos': False,
           'sintetico': False, 'promocion': False, 'notificar': False}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo')
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.yt = cls.cuenta('youtube', 'Canal Aurora')
        cls.li = cls.cuenta('linkedin', 'Café Aurora SA')

    @classmethod
    def cuenta(cls, red, nombre):
        sesion = SesionWhatsApp.objects.create(nombre=nombre, proveedor=red, estado='conectado', usuario=cls.dueno,
                                               session_id=f'{red}-aurora')
        ConfigOAuthRed.objects.create(sesion=sesion, red=red, cuenta_id='urn:li:organization:1' if red == 'linkedin'
                                      else 'UC1', cuenta_nombre=nombre, access_token='token-de-prueba',
                                      token_expira_en=datetime.now() + timedelta(days=1))
        return sesion

    def setUp(self):
        cache.clear()
        self.ahora = datetime.now().replace(microsecond=0)
        self.parches = [mock.patch('whatsapp.cuentas_oauth.token_vigente', side_effect=lambda c: 'token-de-prueba')]
        for parche in self.parches:
            parche.start()

    def tearDown(self):
        for parche in self.parches:
            parche.stop()

    def pieza(self, *sesiones, tipo='video', opciones=None, minutos=-1):
        pieza = PublicacionProgramada(titulo='Café', texto='Nuevo café de temporada #cafe', tipo=tipo,
                                      usuario_creacion=self.dueno, programada_para=self.ahora + timedelta(minutes=minutos),
                                      opciones_red={'video': {'segundos': 20, 'extension': 'mp4'}, 'youtube': YOUTUBE,
                                                    **(opciones or {})})
        if tipo == 'video':
            pieza.video_subido.save('video.mp4', ContentFile(VIDEO), save=False)
        pieza.save()
        for sesion in sesiones:
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion, red=sesion.proveedor)
        pieza.estado, pieza.aprobada_por, pieza.aprobada_en = 'programada', self.dueno, self.ahora
        pieza.huella_aprobada = planificador.huella(pieza)
        pieza.save()
        return pieza

    def correr(self):
        return pp.publicar_pendientes(ahora=datetime.now(), servicios={'instagram': object(), 'facebook': object(),
                                                                       'tiktok': object()}, pausa=lambda s: None)

    def destino(self, pieza, red):
        return DestinoPublicacion.objects.get(publicacion=pieza, red=red)


class CuentasYFormularioTest(Base):
    def test_las_cuentas_de_linkedin_y_youtube_se_ofrecen_y_estan_listas(self):
        ids = set(planificador.cuentas_destino(self.dueno).values_list('pk', flat=True))
        self.assertTrue({self.yt.pk, self.li.pk} <= ids)
        self.assertIsNone(planificador.cuenta_lista(SesionWhatsApp.objects.get(pk=self.yt.pk)))
        self.assertEqual(planificador.TIPOS_POR_RED_OAUTH, {'linkedin': ('publicacion', 'video'), 'youtube': ('video',)})

    def test_youtube_exige_titulo_privacidad_y_las_tres_declaraciones(self):
        form = planificador.PiezaForm(usuario=self.dueno, ahora=self.ahora)
        form.cleaned_data, form._errors = {'tipo': 'video'}, {}
        form._limpiar_youtube({'yt_titulo': '', 'yt_privacidad': '', 'yt_para_ninos': ''}, 'Texto', None)
        for campo in ('yt_titulo', 'yt_privacidad', 'yt_para_ninos', 'yt_sintetico', 'yt_promocion', 'video_subido'):
            self.assertIn(campo, form.errors, campo)
        form = planificador.PiezaForm(usuario=self.dueno, ahora=self.ahora)
        form.cleaned_data, form._errors = {'tipo': 'video'}, {}
        archivo = ContentFile(VIDEO, name='v.mp4')
        form._limpiar_youtube({'yt_titulo': 'Café', 'yt_privacidad': 'private', 'yt_para_ninos': 'no',
                               'yt_sintetico': 'no', 'yt_promocion': 'si', 'yt_etiquetas': 'cafe, aurora'}, 'Texto', archivo)
        self.assertEqual(dict(form.errors), {})
        self.assertEqual(form.opciones_youtube['privacidad'], 'private')
        self.assertTrue(form.opciones_youtube['promocion'])
        self.assertEqual(form.opciones_youtube['etiquetas'], ['cafe', 'aurora'])

    def test_revision_pide_los_datos_de_youtube_y_avisa_la_cuota(self):
        pieza = self.pieza(self.yt, opciones={'youtube': {}})
        textos = ' '.join(t for _, t in planificador.revision(pieza, planificador._destinos_vivos(pieza)))
        self.assertIn('Completa los datos de YouTube', textos)
        self.assertIn('subidas al día para toda la plataforma', textos)


class PublicarTest(Base):
    def test_youtube_sube_con_las_opciones_y_guarda_el_enlace(self):
        pieza = self.pieza(self.yt)
        with mock.patch('youtube.servicio.ServicioYouTube.subir', return_value={'id': 'abcdefghijk'}) as subir:
            self.correr()
        metadatos = subir.call_args[0][1]
        self.assertEqual((metadatos['titulo'], metadatos['privacidad'], metadatos['descripcion']),
                         ('Café de temporada', 'unlisted', 'Nuevo café de temporada #cafe'))
        destino = self.destino(pieza, 'youtube')
        self.assertEqual((destino.estado, destino.id_externo, destino.enlace_publicado),
                         ('publicada', 'abcdefghijk', 'https://www.youtube.com/watch?v=abcdefghijk'))

    def test_cuota_de_youtube_pospone_sin_gastar_intento(self):
        from youtube.cuota import CuotaAgotada
        pieza = self.pieza(self.yt)
        with mock.patch('youtube.servicio.ServicioYouTube.subir', side_effect=CuotaAgotada('Cuota agotada.')):
            self.correr()
        destino = self.destino(pieza, 'youtube')
        self.assertEqual((destino.estado, destino.error_codigo, destino.intentos), ('pendiente', 'cupo', 0))
        self.assertIsNotNone(destino.proximo_intento)

    def test_linkedin_con_imagen_y_un_tipo_que_no_admite(self):
        from PIL import Image
        import io
        salida = io.BytesIO()
        Image.new('RGB', (800, 800), (10, 20, 30)).save(salida, 'JPEG')
        pieza = self.pieza(self.li, tipo='publicacion', opciones={'youtube': {}})
        pieza.imagen.save('imagen.jpg', ContentFile(salida.getvalue()), save=False)
        pieza.huella_aprobada = planificador.huella(pieza)
        pieza.save()
        with mock.patch('linkedin.servicio.ServicioLinkedIn.publicar', return_value='urn:li:share:77') as publicar:
            self.correr()
        self.assertEqual(publicar.call_args[0][2], 'imagen')
        destino = self.destino(pieza, 'linkedin')
        self.assertEqual((destino.estado, destino.enlace_publicado),
                         ('publicada', 'https://www.linkedin.com/feed/update/urn:li:share:77/'))
        historia = self.pieza(self.yt, tipo='historia')
        self.correr()
        self.assertEqual(self.destino(historia, 'youtube').error_codigo, 'tipo')

    def test_subida_sin_confirmar_pasa_a_revisar_y_el_reintento_comprueba_antes(self):
        pieza = self.pieza(self.li)
        with mock.patch('linkedin.servicio.ServicioLinkedIn.publicar',
                        side_effect=ErrorRed('LinkedIn no confirmó.', motivo='tiempo')):
            self.correr()
        destino = self.destino(pieza, 'linkedin')
        self.assertEqual(destino.estado, 'revisar')
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='error')
        with self.assertRaises(planificador.CambioNoPermitido) as ctx:
            planificador.reintentar_destino(self.dueno, pieza.pk, destino.pk, comprobar=lambda d: ('dudoso',))
        self.assertEqual(str(ctx.exception), planificador.TEXTO_CONFIRMAR_REVISADO)
        salio = (destino.ultimo_intento + timedelta(minutes=1, hours=5)).strftime('%Y-%m-%dT%H:%M:%S+0000')
        lista = {'success': True, 'publicaciones': [{'id': 'urn:li:share:9', 'caption': 'Nuevo café de temporada #cafe',
                                                     'timestamp': salio, 'permalink': 'https://l/9'}]}
        with mock.patch('linkedin.servicio.ServicioLinkedIn.listar_publicaciones', return_value=lista):
            resultado = pp.comprobar_sin_texto(self.destino(pieza, 'linkedin'))
        self.assertEqual(resultado, ('salio', 'urn:li:share:9', 'https://l/9'))
        mensaje = planificador.reintentar_destino(self.dueno, pieza.pk, destino.pk, comprobar=lambda d: resultado)
        self.assertIn('Ya había salido', mensaje)
        self.assertEqual(self.destino(pieza, 'linkedin').id_externo, 'urn:li:share:9')

    def test_permiso_de_youtube_es_error_por_red_con_sus_acciones(self):
        pieza = self.pieza(self.yt, self.li)
        with mock.patch('youtube.servicio.ServicioYouTube.subir',
                        side_effect=ErrorRed('Falta el permiso de YouTube.', estado=403, motivo='forbidden')), \
                mock.patch('linkedin.servicio.ServicioLinkedIn.publicar', return_value='urn:li:share:5'):
            self.correr()
        pieza = PublicacionProgramada.objects.get(pk=pieza.pk)
        self.assertEqual((pieza.estado, self.destino(pieza, 'youtube').error_codigo), ('error', 'permiso'))
        from whatsapp.view_planificador import presentar
        presentada = presentar(pieza, datetime.now(), vista_completa=None)
        self.assertEqual(presentada.linea_estado, ('error', 'Publicada en 1 de 2 · 1 con error'))
        self.assertTrue(presentada.fallidos[0].puede_reintentar)


class RevisionEntrega2Test(Base):
    def test_i1_la_cuota_se_devuelve_si_youtube_no_recibio_nada(self):
        from types import SimpleNamespace
        from youtube import cuota
        from youtube.servicio import ServicioYouTube
        config = ConfigOAuthRed.objects.get(sesion=self.yt)
        antes = cuota.uso(cuota.SUBIDAS)
        with mock.patch('youtube.servicio.pedir', return_value=SimpleNamespace(status_code=503, headers={},
                                                                             json=lambda: {})):
            with self.assertRaises(ErrorRed) as ctx:
                ServicioYouTube(config).subir(ContentFile(VIDEO, name='v.mp4'), dict(YOUTUBE, descripcion='x'))
        self.assertFalse(ctx.exception.subida_empezada)
        self.assertEqual(cuota.uso(cuota.SUBIDAS), antes)

    def test_i1_tope_por_dueno_y_falla_antes_de_subir_reintenta_sin_buscar(self):
        from youtube import cuota
        primera, segunda = self.pieza(self.yt), self.pieza(self.yt)
        with override_settings(YOUTUBE_SUBIDAS_POR_DUENO=1), \
                mock.patch('youtube.servicio.ServicioYouTube.subir', return_value={'id': 'abcdefghijk'}):
            self.correr()
        estados = sorted((self.destino(primera, 'youtube').estado, self.destino(segunda, 'youtube').estado))
        self.assertEqual(estados, ['pendiente', 'publicada'])
        pendiente = primera if self.destino(primera, 'youtube').estado == 'pendiente' else segunda
        self.assertEqual(self.destino(pendiente, 'youtube').error_codigo, 'cupo')
        tercera = self.pieza(self.yt)
        error = ErrorRed('YouTube no respondió.', estado=503)
        error.subida_empezada = False
        with override_settings(YOUTUBE_SUBIDAS_POR_DUENO=5), \
                mock.patch('youtube.servicio.ServicioYouTube.subir', side_effect=error):
            self.correr()
        destino = self.destino(tercera, 'youtube')
        self.assertEqual((destino.estado, destino.intentos, destino.ultimo_intento), ('pendiente', 1, None))
        self.assertEqual(cuota.reservar_dueno('videos.insert', self.dueno.pk), 2)

    def test_i2_un_corte_despues_de_enviar_bytes_va_a_revisar(self):
        pieza = self.pieza(self.yt)
        error = ErrorRed('YouTube no respondió.', estado=503)
        error.subida_empezada = True
        with mock.patch('youtube.servicio.ServicioYouTube.subir', side_effect=error):
            self.correr()
        self.assertEqual(self.destino(pieza, 'youtube').estado, 'revisar')

    def buscar(self, pieza, red, publicaciones, hace_min=60):
        destino = self.destino(pieza, red)
        base = datetime.now() - timedelta(minutes=hace_min)
        servicio = 'youtube.servicio.ServicioYouTube' if red == 'youtube' else 'linkedin.servicio.ServicioLinkedIn'
        with mock.patch(f'{servicio}.listar_publicaciones', return_value={'success': True, 'publicaciones': [
                dict(p, timestamp=(base + timedelta(minutes=p.pop('min', 1), hours=5)).strftime('%Y-%m-%dT%H:%M:%S+0000'))
                for p in publicaciones]}):
            return pp.Publicador(datetime.now(), {}).buscar_li_yt(destino, pieza, base)

    def test_i2_youtube_solo_dice_no_salio_cuando_la_lista_cubre_la_ventana(self):
        pieza = self.pieza(self.yt)
        uno = {'id': 'v1', 'caption': 'Café de temporada', 'permalink': 'https://y/v1'}
        self.assertEqual(self.buscar(pieza, 'youtube', [dict(uno)]), ('v1', 'https://y/v1'))
        self.assertEqual(self.buscar(pieza, 'youtube', [], hace_min=5), pp.DUDOSO)
        self.assertIsNone(self.buscar(pieza, 'youtube', [{'id': 'v0', 'caption': 'Viejo', 'min': -500}]))
        self.assertEqual(self.buscar(pieza, 'youtube', [dict(uno), dict(uno, id='v2')]), pp.DUDOSO)
        self.assertEqual(self.buscar(pieza, 'youtube', [{'id': 'v3', 'caption': 'Otro video'}]), pp.DUDOSO)
        llenas = [{'id': f'n{i}', 'caption': f'Nuevo {i}', 'min': 50 + i} for i in range(10)]
        self.assertEqual(self.buscar(pieza, 'youtube', llenas), pp.DUDOSO)

    def test_i2_linkedin_reconoce_el_texto_escapado_y_las_url_codificadas(self):
        pieza = self.pieza(self.li, tipo='publicacion', opciones={'youtube': {}})
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(texto='Mira https://a.com/mi_cafe~1 #cafe')
        pieza = PublicacionProgramada.objects.get(pk=pieza.pk)
        publicado = {'id': 'urn:li:share:3', 'caption': 'Mira https://a.com/mi%5Fcafe%7E1 \\#cafe', 'permalink': 'p'}
        self.assertEqual(self.buscar(pieza, 'linkedin', [publicado]), ('urn:li:share:3', 'p'))

    def test_comentarios_no_se_enlazan_en_linkedin_y_si_la_publicacion(self):
        pieza = self.pieza(self.li, tipo='publicacion', opciones={'youtube': {}})
        DestinoPublicacion.objects.filter(publicacion=pieza).update(
            estado='publicada', id_externo='urn:li:share:8', enlace_publicado='https://www.linkedin.com/feed/update/urn:li:share:8/',
            publicada_en=datetime.now())
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='publicada')
        from whatsapp.view_planificador import FuenteReal, _con_comentarios, presentar
        fuente = FuenteReal(self.dueno)
        fuente.ve_comentarios = lambda red: True
        presentada = _con_comentarios(presentar(PublicacionProgramada.objects.get(pk=pieza.pk), datetime.now(),
                                                vista_completa=None), fuente, None)
        self.assertEqual(presentada.comentarios, [])
        self.assertEqual(presentada.destinos[0].enlace, 'https://www.linkedin.com/feed/update/urn:li:share:8/')

    def test_limites_de_video_de_linkedin_y_youtube_al_programar(self):
        pieza = self.pieza(self.li, self.yt, opciones={'video': {'segundos': 2000, 'extension': 'mp4', 'bytes': 50_000}})
        form = planificador.PiezaForm(usuario=self.dueno, pieza=pieza, ahora=self.ahora)
        form.cleaned_data, form._errors = {'tipo': 'video'}, {}
        form._limpiar_video({'tipo': 'video', **{f'yt_{c}': v for c, v in (('titulo', 'T'), ('privacidad', 'public'),
                            ('para_ninos', 'no'), ('sintetico', 'no'), ('promocion', 'no'))}},
                            [self.li, self.yt], {'linkedin', 'youtube'}, 'Texto')
        errores = ' '.join(form.errors.get('video_subido', []))
        for esperado in ('75 KB a 500 MB', '3 s a 30 min', 'hasta 15 min si el canal no está verificado'):
            self.assertIn(esperado, errores)
        self.assertIn('LinkedIn: MP4 de 75 KB a 500 MB', planificador.TEXTO_LIMITES_VIDEO)
