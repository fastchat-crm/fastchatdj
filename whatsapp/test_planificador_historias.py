"""Pruebas de las historias con imagen del planificador (Instagram y Facebook): sin migración pendiente, revisión
antes de publicar, formulario y pantalla, publicador con Graph simulado (idempotencia, bloqueo, errores, tolerancia de
60 min, historias sin enlace), servicios de `meta/instagram.py` con `requests` simulado y los scripts de la historia
con IA. Base SQLite en memoria; nunca llama a Graph ni a MiniMax y no escribe en /home/fastchat/respaldos:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_historias
"""
import base64
import contextlib
import io
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import django
import django.apps

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.db.migrations.autodetector import MigrationAutodetector  # noqa: E402
from django.db.migrations.loader import MigrationLoader  # noqa: E402
from django.db.migrations.state import ProjectState  # noqa: E402
from django.test import Client, TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA  # noqa: E402
from scripts import imagen_de_prueba_minimax as script_imagen  # noqa: E402
from scripts import pieza_de_prueba as script_pieza  # noqa: E402
from whatsapp import planificador, planificador_publicar as pp  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion, PerfilSesionWhatsApp,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)

_entorno = {}
AHORA = datetime(2026, 11, 28, 10, 0, 0)
TOKEN_IG = 'EAATOKENSECRETOIG123'
TOKEN_FB = 'EAATOKENSECRETOFB456'
CLAVE_IA = 'sk-clave-global-falsa-333'
CLAVE_MINIMAX = 'mm-clave-falsa-de-prueba-123'
MEDIOS = tempfile.mkdtemp(prefix='planificador_historias_')
URL = '/publicaciones/planificador/'
DOC_INSTAGRAM = 'https://developers.facebook.com/docs/instagram-platform/content-publishing'
DOC_FACEBOOK = 'https://developers.facebook.com/docs/page-stories-api'
VERTICAL = (1080, 1920)
FEED = (1080, 1350)


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def imagen_bytes(ancho=1080, alto=1920, formato='JPEG'):
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), (120, 60, 30)).save(salida, formato)
    return salida.getvalue()


def subida(ancho=1080, alto=1920):
    return SimpleUploadedFile('historia.jpg', imagen_bytes(ancho, alto), content_type='image/jpeg')


def ok(**datos):
    return {'success': True, 'status': 200, 'error': None, **datos}


def fallo(codigo=None, status=400, mensaje='Error de Meta', **extra):
    return {'success': False, 'status': status, 'error': {'message': mensaje, 'code': codigo, **extra}}


SIN_RESPUESTA = {'success': False, 'data': {}, 'error': 'Read timed out'}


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

    def publicar_post(self, sid, mensaje, foto_url=None, link=None):
        return self._r('publicar_post', sid, mensaje, foto_url, link)

    def crear_contenedor(self, sid, url, caption=''):
        return self._r('crear_contenedor', sid, url, caption)

    def crear_contenedor_historia(self, sid, url):
        return self._r('crear_contenedor_historia', sid, url, defecto=ok(creation_id='C1'))

    def estado_contenedor(self, sid, creation_id):
        return self._r('estado_contenedor', sid, creation_id, defecto=ok(status_code='FINISHED'))

    def publicar_contenedor(self, sid, creation_id):
        return self._r('publicar_contenedor', sid, creation_id, defecto=ok(post_id='1790001'))

    def enlace_media(self, sid, media_id):
        return self._r('enlace_media', sid, media_id, defecto='https://www.instagram.com/stories/cafeaurora/1790001/')

    def cupo_publicacion(self, sid):
        return self._r('cupo_publicacion', sid, defecto=ok(usadas=3, total=100))

    def listar_publicaciones(self, sid, limite=25):
        return self._r('listar_publicaciones', sid, limite, defecto=ok(publicaciones=[]))

    def listar_historias(self, sid, limite=50, limite_miniaturas=0, plazo=None):
        return self._r('listar_historias', sid, defecto=ok(historias=[]))

    def subir_foto_historia(self, sid, url):
        return self._r('subir_foto_historia', sid, url, defecto=ok(photo_id='F1'))

    def publicar_historia(self, sid, photo_id):
        return self._r('publicar_historia', sid, photo_id, defecto=ok(post_id='H1'))

    def historia_de_foto(self, sid, photo_id):
        return self._r('historia_de_foto', sid, photo_id, defecto=ok(post_id='', url=''))


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo')
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.asesor = Usuario.objects.create(username='asesor', email='asesor@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('Café Aurora IG', 'instagram', cls.dueno)
        cls.fb = cls.sesion('Café Aurora', 'messenger', cls.dueno)
        PerfilSesionWhatsApp.objects.create(sesion=cls.ig, usuario=cls.asesor, rol='asesor')
        PerfilSesionWhatsApp.objects.create(sesion=cls.fb, usuario=cls.asesor, rol='asesor')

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

    def pieza(self, *sesiones, estado='borrador', cuando=None, texto='Hoy, café de temporada', imagen=VERTICAL,
              tipo='historia', enlace='', creador=None):
        pieza = PublicacionProgramada(titulo='Historia de temporada', texto=texto, tipo=tipo, enlace=enlace,
                                      programada_para=cuando or AHORA + timedelta(hours=2),
                                      usuario_creacion=creador or self.dueno)
        if imagen:
            pieza.imagen.save('imagen.jpg', ContentFile(imagen_bytes(*imagen)), save=False)
        pieza.save()
        for sesion in sesiones:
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

    def correr(self, graph_ig=None, graph_fb=None, ahora=AHORA):
        return pp.publicar_pendientes(ahora=ahora, servicios={'instagram': graph_ig or Graph(), 'facebook': graph_fb or Graph()},
                                      pausa=lambda _s: None)


class SistemaTest(Base):
    def test_sin_errores_del_sistema(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])

    def test_el_tipo_historia_ya_existe_y_no_hay_migracion_pendiente(self):
        self.assertIn('historia', dict(PublicacionProgramada.TIPO_CHOICES))
        cargador = MigrationLoader(None, ignore_no_migrations=True)
        estado = cargador.project_state()
        campo = estado.models['whatsapp', 'publicacionprogramada'].fields['tipo']
        self.assertIn('historia', dict(campo.choices))
        cambios = MigrationAutodetector(estado, ProjectState.from_apps(django.apps.apps)).changes(
            graph=cargador.graph, trim_to_apps={'whatsapp'})
        self.assertEqual(cambios, {}, 'El lote de historias no debe pedir una migración de whatsapp')

    def test_historia_habilitada_solo_en_instagram_y_facebook(self):
        self.assertEqual(planificador.TIPOS_HABILITADOS, ('publicacion', 'historia', 'carrusel', 'reel', 'video'))
        self.assertEqual(planificador.REDES_HISTORIA, ('instagram', 'facebook'))
        self.assertEqual(planificador.tolerancia('historia'), timedelta(minutes=60))

    def test_la_documentacion_oficial_esta_citada_y_la_version_no_se_escribe_a_mano(self):
        import inspect
        from meta import instagram
        from meta.urls import GRAPH_API_VERSION
        self.assertIn(DOC_INSTAGRAM, pp.__doc__)
        self.assertIn(DOC_FACEBOOK, pp.__doc__)
        self.assertIn(DOC_FACEBOOK, planificador.__doc__)
        self.assertIn(DOC_INSTAGRAM, instagram.InstagramService.crear_contenedor_historia.__doc__)
        self.assertIn(DOC_FACEBOOK, instagram.MessengerService.subir_foto_historia.__doc__)
        for modulo in (planificador, pp):
            self.assertIsNone(re.search(r'\bv\d{1,2}\.\d\b', inspect.getsource(modulo)), modulo.__name__)
        self.assertEqual(instagram.GRAPH_API_BASE, f'https://graph.facebook.com/{GRAPH_API_VERSION}')


class RevisionTest(Base):
    def puntos(self, pieza, destinos=None):
        return planificador.revision(pieza, destinos if destinos is not None else planificador.destinos_de(pieza), ahora=AHORA)

    def test_historia_vertical_con_texto_avisa_que_el_texto_no_se_publica_y_se_puede_aprobar(self):
        pieza = self.pieza(self.ig, self.fb)
        puntos = self.puntos(pieza)
        self.assertIn(('ok', 'Imagen de 1080 × 1920: vertical 9:16, llena la pantalla de la historia'), puntos)
        self.assertIn(('aviso', 'El texto no se publica en la historia: solo sale la imagen. Lo que quieras decir va '
                                'dentro de la imagen.'), puntos)
        self.assertIn(('ok', 'Café Aurora IG conectada'), puntos)
        self.assertEqual(planificador.bloqueantes(puntos), [])
        self.assertFalse(any('caracteres' in texto or 'feed' in texto for _nivel, texto in puntos))
        self.assertEqual(planificador.aprobar(self.dueno, pieza.pk, ahora=AHORA), 'Pieza aprobada: sale sola a su hora.')
        self.assertEqual(self.recargar(pieza).estado, 'programada')

    def test_historia_sin_imagen_no_se_aprueba(self):
        pieza = self.pieza(self.fb, imagen=None)
        puntos = self.puntos(pieza)
        self.assertIn(('error', 'La historia necesita una imagen.'), puntos)
        with self.assertRaises(planificador.CambioNoPermitido):
            planificador.aprobar(self.dueno, pieza.pk, ahora=AHORA)
        self.assertEqual(self.recargar(pieza).estado, 'borrador')

    def test_historia_que_no_es_vertical_avisa_pero_no_bloquea(self):
        for medidas in (FEED, (1080, 1080), (1920, 1080)):
            pieza = self.pieza(self.ig, imagen=medidas, texto='')
            puntos = self.puntos(pieza)
            avisos = [texto for nivel, texto in puntos if nivel == 'aviso']
            self.assertEqual(len(avisos), 1, medidas)
            self.assertIn('no es vertical 9:16 (recomendado 1080 × 1920)', avisos[0])
            self.assertEqual(planificador.bloqueantes(puntos), [], medidas)
        self.assertTrue(planificador.es_vertical_historia(720, 1280))
        self.assertTrue(planificador.es_vertical_historia(1080, 1919))
        self.assertFalse(planificador.es_vertical_historia(1080, 1350))
        self.assertFalse(planificador.es_vertical_historia(1080, 0))

    def test_que_no_se_publica_segun_lo_que_trae_la_pieza(self):
        casos = (('', '', 'ok', 'Solo sale la imagen: la historia no lleva texto ni enlace'),
                 ('', 'https://ejemplo.com/menu', 'aviso', 'El enlace no se publica en la historia: solo sale la imagen.'),
                 ('Frase', 'https://ejemplo.com/menu', 'aviso', 'El texto y el enlace no se publican en la historia: solo '
                                                                'sale la imagen. Lo que quieras decir va dentro de la imagen.'))
        for texto, enlace, nivel, esperado in casos:
            pieza = self.pieza(self.fb, texto=texto, enlace=enlace)
            self.assertIn((nivel, esperado), self.puntos(pieza), esperado)

    def test_la_historia_solo_va_a_instagram_y_facebook(self):
        pieza = self.pieza(self.ig)
        otra_red = SimpleNamespace(red='linkedin', sesion=self.ig, sesion_id=self.ig.pk)
        puntos = self.puntos(pieza, planificador.destinos_de(pieza) + [otra_red])
        self.assertIn(('error', 'Las historias solo salen en Instagram y Facebook: quita LinkedIn.'), puntos)
        self.assertFalse(any('solo salen' in texto for _nivel, texto in self.puntos(pieza)))

    def test_la_publicacion_del_feed_sigue_igual_y_el_reel_no_se_aprueba_sin_video(self):
        feed = self.pieza(self.ig, tipo='publicacion', imagen=VERTICAL)
        puntos = self.puntos(feed)
        self.assertIn(('error', 'Imagen de 1080 × 1920: el feed de Instagram acepta de 4:5 a 1.91:1'), puntos)
        self.assertIn(('ok', 'Texto: 22 de 2.200 caracteres'), puntos)
        self.assertFalse(any('historia' in texto for _nivel, texto in puntos))
        reel = self.pieza(self.ig, tipo='reel', imagen=FEED)
        puntos_reel = self.puntos(reel)
        self.assertIn(('error', 'Arma el video: revisa la vista previa y usa «Aceptar y armar el video».'), puntos_reel)
        self.assertFalse(any(nivel == 'aviso' for nivel, _texto in puntos_reel))

    def test_la_huella_cambia_con_el_tipo(self):
        pieza = self.pieza(self.fb, tipo='publicacion')
        antes = planificador.huella(pieza)
        pieza.tipo = 'historia'
        self.assertNotEqual(planificador.huella(pieza), antes)


class FormularioTest(Base):
    def datos(self, **cambios):
        datos = {'titulo': 'Historia de temporada', 'texto': 'Hoy, café de temporada', 'tipo': 'historia', 'enlace': '',
                 'cuentas': [self.ig.pk, self.fb.pk], 'programada_para': (AHORA + timedelta(days=1)).strftime(planificador.FORMATO_FECHA)}
        datos.update(cambios)
        return datos

    def form(self, datos=None, archivo=None, pieza=None):
        return planificador.PiezaForm(datos or self.datos(), {'imagen': archivo} if archivo else {}, usuario=self.dueno,
                                      pieza=pieza, ahora=AHORA)

    def test_el_formulario_ofrece_los_cinco_tipos_y_el_reel_pide_sus_imagenes(self):
        form = self.form(archivo=subida())
        self.assertEqual(list(form.fields['tipo'].choices), [('publicacion', 'Publicación'), ('historia', 'Historia'),
                                                             ('carrusel', 'Carrusel'), ('reel', 'Reel'),
                                                             ('video', 'Video')])
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIn('el texto y el enlace no se publican', form.fields['tipo'].help_text)
        self.assertEqual(form.tolerancia_historia, '1 hora')
        reel = self.form(self.datos(tipo='reel'), subida())
        self.assertFalse(reel.is_valid())
        self.assertIn('Un reel lleva de 3 a 5 imágenes: tiene 0.', reel.errores_carrusel)

    def test_la_historia_exige_imagen_y_acepta_la_vertical_que_el_feed_rechaza(self):
        sin_imagen = self.form()
        self.assertFalse(sin_imagen.is_valid())
        self.assertEqual(sin_imagen.errors['imagen'], ['La historia necesita una imagen.'])
        self.assertTrue(self.form(archivo=subida()).is_valid())
        feed = self.form(self.datos(tipo='publicacion'), subida())
        self.assertFalse(feed.is_valid())
        self.assertIn('el feed de Instagram acepta', feed.errors['imagen'][0])
        self.assertIn('Si es una historia, elige «Historia» en Tipo.', feed.errors['imagen'][0])
        ancha = self.form(self.datos(tipo='publicacion'), subida(1920, 900))
        self.assertFalse(ancha.is_valid())
        self.assertNotIn('Historia', ancha.errors['imagen'][0])
        self.assertTrue(self.form(archivo=subida(*FEED)).is_valid())
        self.assertTrue(self.form(self.datos(texto='#a ' * 40 + 'x' * 2300), subida()).is_valid())

    def test_guardar_deja_la_historia_en_borrador_sin_aprobar(self):
        form = self.form(archivo=subida())
        self.assertTrue(form.is_valid(), form.errors)
        pieza = planificador.guardar(form, self.dueno)
        self.assertEqual((pieza.tipo, pieza.estado, pieza.aprobada_por_id, pieza.huella_aprobada), ('historia', 'borrador', None, ''))
        self.assertEqual(planificador.dimensiones(pieza), VERTICAL)
        self.assertEqual({d.red for d in planificador.destinos_de(pieza)}, {'instagram', 'facebook'})
        self.assertEqual(planificador.datos_iniciales(pieza)['tipo'], 'historia')

    def test_cambiar_el_tipo_descarta_el_contenedor_y_la_foto_subida(self):
        pieza = self.pieza(self.ig, self.fb, tipo='publicacion', imagen=FEED, texto='Mismo texto')
        DestinoPublicacion.objects.filter(publicacion=pieza).update(id_contenedor='VIEJO')
        igual = self.form(self.datos(tipo='publicacion', texto='Mismo texto'), pieza=pieza)
        self.assertTrue(igual.is_valid(), igual.errors)
        planificador.guardar(igual, self.dueno, pieza)
        self.assertEqual({d.id_contenedor for d in DestinoPublicacion.objects.filter(publicacion=pieza)}, {'VIEJO'})
        historia = self.form(self.datos(tipo='historia', texto='Mismo texto'), pieza=self.recargar(pieza))
        self.assertTrue(historia.is_valid(), historia.errors)
        planificador.guardar(historia, self.dueno, self.recargar(pieza))
        self.assertEqual({d.id_contenedor for d in DestinoPublicacion.objects.filter(publicacion=pieza)}, {''})
        self.assertEqual(self.recargar(pieza).tipo, 'historia')


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo')
class PantallaTest(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        for usuario in (cls.dueno, cls.asesor):
            usuario.groups.add(grupo)

    def setUp(self):
        super().setUp()
        parche = mock.patch('meta.instagram.requests.request', side_effect=AssertionError('La pantalla no llama a Graph'))
        self.graph = parche.start()
        self.addCleanup(parche.stop)

    def pieza(self, *sesiones, cuando=None, **extra):
        return super().pieza(*sesiones, cuando=cuando or datetime.now() + timedelta(hours=3), **extra)

    def entrar(self, usuario=None):
        cliente = Client()
        cliente.force_login(usuario or self.dueno)
        return cliente

    def datos(self, **cambios):
        datos = {'action': 'guardar', 'titulo': 'Historia de temporada', 'texto': 'Hoy, café de temporada', 'tipo': 'historia',
                 'cuentas': [self.ig.pk, self.fb.pk],
                 'programada_para': (datetime.now() + timedelta(days=1)).strftime(planificador.FORMATO_FECHA)}
        datos.update(cambios)
        return datos

    def test_el_selector_ofrece_historia_y_reel(self):
        html = self.entrar().get(URL, {'nueva': '1'}).content.decode()
        self.assertIn('id="pl-tipo-publicacion" value="publicacion" data-pl-tipo-nombre="Publicación" checked>', html)
        self.assertIn('id="pl-tipo-historia" value="historia" data-pl-tipo-nombre="Historia">', html)
        self.assertIn('id="pl-tipo-reel" value="reel" data-pl-tipo-nombre="Reel">', html)
        self.assertNotIn('Reel · próximamente', html)
        self.assertNotIn('Historia · próximamente', html)
        self.assertIn('id="pl-tipo-ayuda"', html)
        self.assertIn('el texto y el enlace no se publican', html)
        self.assertIn('se reintenta hasta 3 horas después (una historia, hasta 1 hora); luego queda vencida', html)
        self.assertIn('Una historia la pide vertical, 9:16 (1080 × 1920), y se elige «Historia» en el paso 1.', html)
        from django.template.loader import get_template
        with open(get_template('whatsapp/planificador/_form.html').origin.name, encoding='utf-8') as archivo:
            fuente = archivo.read()
        for prohibido in ('<style', '<!--', '{#', '{% static', 'Historia · próximamente'):
            self.assertNotIn(prohibido, fuente)

    def test_guardar_una_historia_la_deja_en_borrador_y_la_revision_dice_que_el_texto_no_sale(self):
        cliente = self.entrar()
        respuesta = cliente.post(URL, {**self.datos(), 'imagen': subida()})
        self.assertEqual(respuesta.status_code, 302, respuesta.content[:300])
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual((pieza.tipo, pieza.estado, pieza.aprobada_por_id), ('historia', 'borrador', None))
        self.assertEqual(respuesta['Location'], f'{URL}?pieza={pieza.pk}')
        html = cliente.get(URL, {'pieza': pieza.pk}).content.decode()
        for esperado in ('Revisión antes de publicar', 'vertical 9:16, llena la pantalla de la historia',
                         'El texto no se publica en la historia: solo sale la imagen.', 'pl-imagen-historia',
                         'value="aprobar"', 'Borrador · espera aprobación'):
            self.assertIn(esperado, html)
        self.assertNotIn('disabled><i class="fa fa-check me-2"', html)
        editar = cliente.get(URL, {'pieza': pieza.pk, 'editar': pieza.pk}).content.decode()
        self.assertIn('id="pl-tipo-historia" value="historia" data-pl-tipo-nombre="Historia" checked>', editar)
        self.assertIn('id="pl-tipo-publicacion" value="publicacion" data-pl-tipo-nombre="Publicación">', editar)
        self.assertFalse(self.graph.called)

    def test_historia_sin_imagen_vuelve_al_formulario_con_el_error(self):
        respuesta = self.entrar().post(URL, self.datos())
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertIn('La historia necesita una imagen.', html)
        self.assertIn('id="pl-tipo-historia" value="historia" data-pl-tipo-nombre="Historia" checked>', html)
        self.assertEqual(PublicacionProgramada.objects.count(), 0)

    def test_nada_sale_sin_aprobacion_y_el_asesor_no_aprueba(self):
        pieza = self.pieza(self.ig, self.fb, cuando=AHORA - timedelta(minutes=5))
        ig, fb = Graph(), Graph()
        self.correr(graph_ig=ig, graph_fb=fb)
        self.assertEqual((ig.llamadas, fb.llamadas), ([], []))
        futura = self.pieza(self.ig, self.fb, creador=self.asesor)
        cliente = self.entrar(self.asesor)
        self.assertNotIn('value="aprobar"', cliente.get(URL, {'pieza': futura.pk}).content.decode())
        self.assertEqual(cliente.post(URL, {'action': 'aprobar', 'pieza': futura.pk}).status_code, 403)
        self.assertEqual(self.recargar(futura).estado, 'borrador')
        self.assertEqual(self.entrar().post(URL, {'action': 'aprobar', 'pieza': futura.pk}).status_code, 302)
        self.assertEqual(self.recargar(futura).estado, 'programada')
        self.assertEqual(self.recargar(pieza).estado, 'borrador')

    def test_la_lista_filtra_por_tipo_historia(self):
        historia = self.pieza(self.ig)
        feed = self.pieza(self.fb, tipo='publicacion', imagen=FEED)
        cliente = self.entrar()
        html = cliente.get(URL, {'pestana': 'piezas', 'tipo': 'historia'}).content.decode()
        self.assertIn('<option value="historia" selected>Historia</option>', html)
        self.assertIn(f'pieza={historia.pk}#pl-detalle', html)
        self.assertNotIn(f'pieza={feed.pk}#pl-detalle', html)
        todas = cliente.get(URL, {'pestana': 'piezas'}).content.decode()
        self.assertIn(f'pieza={historia.pk}#pl-detalle', todas)
        self.assertIn(f'pieza={feed.pk}#pl-detalle', todas)


class PublicarInstagramTest(Base):
    def lista(self, minutos=1, **extra):
        return self.pieza(self.ig, estado='programada', cuando=AHORA - timedelta(minutes=minutos), **extra)

    def test_publica_la_historia_con_contenedor_stories_y_sin_texto(self):
        pieza = self.lista()
        ig, fb = Graph(), Graph()
        resumen = self.correr(graph_ig=ig, graph_fb=fb)
        self.assertEqual(resumen['publicadas'], 1)
        self.assertEqual(ig.nombres(), ['cupo_publicacion', 'crear_contenedor_historia', 'estado_contenedor',
                                        'publicar_contenedor', 'enlace_media'])
        _nombre, sid, url = ig.de('crear_contenedor_historia')[0]
        self.assertEqual(sid, self.ig.session_id)
        self.assertTrue(re.match(r'^https://fastchat\.ejemplo/media/planificador/u\d+/\d{4}/\d{2}/[0-9a-f]{32}\.jpg$', url), url)
        self.assertNotIn(pieza.texto, repr(ig.llamadas))
        self.assertEqual(ig.de('publicar_contenedor')[0][2], 'C1')
        self.assertEqual(fb.llamadas, [])
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo, destino.id_contenedor, destino.publicada_en),
                         ('publicada', '1790001', 'C1', AHORA))
        self.assertEqual(destino.enlace_publicado, 'https://www.instagram.com/stories/cafeaurora/1790001/')
        self.assertEqual(self.recargar(pieza).estado, 'publicada')
        segunda = Graph()
        self.correr(graph_ig=segunda)
        self.assertEqual(segunda.llamadas, [])

    def test_una_historia_sin_enlace_permanente_queda_publicada_igual(self):
        pieza = self.lista()
        self.correr(graph_ig=Graph(enlace_media=''))
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo, destino.enlace_publicado, destino.error_codigo),
                         ('publicada', '1790001', '', ''))
        self.assertEqual((self.recargar(pieza).estado, self.recargar(pieza).motivo_error), ('publicada', ''))

    def test_tolerancia_de_60_minutos(self):
        vencida, a_tiempo = self.lista(61), self.lista(59)
        ig = Graph()
        resumen = self.correr(graph_ig=ig)
        self.assertEqual((resumen['vencidas'], resumen['publicadas']), (1, 1))
        self.assertEqual(len(ig.de('crear_contenedor_historia')), 1)
        self.assertEqual(self.destino(vencida).error_codigo, 'fuera_de_hora')
        self.assertIn('pasó la tolerancia de 1 hora', self.recargar(vencida).motivo_error)
        self.assertEqual(self.destino(a_tiempo).estado, 'publicada')

    def test_sin_respuesta_al_publicar_se_concilia_con_el_contenedor_y_no_publica_dos_veces(self):
        pieza = self.lista()
        historias = ok(historias=[
            {'id': '1790777', 'media_type': 'IMAGE', 'permalink': 'https://www.instagram.com/stories/cafeaurora/1790777/',
             'timestamp': '2026-11-28T15:00:05+0000'},
            {'id': '1790111', 'media_type': 'IMAGE', 'permalink': '', 'timestamp': '2026-11-28T08:00:00+0000'}])
        ig = Graph(publicar_contenedor=SIN_RESPUESTA, listar_historias=historias,
                   estado_contenedor=[ok(status_code='FINISHED'), ok(status_code='PUBLISHED')])
        resumen = self.correr(graph_ig=ig)
        self.assertEqual(resumen['publicadas'], 1)
        self.assertEqual(ig.nombres().count('publicar_contenedor'), 1)
        self.assertNotIn('listar_publicaciones', ig.nombres())
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo), ('publicada', '1790777'))
        self.assertEqual(destino.enlace_publicado, 'https://www.instagram.com/stories/cafeaurora/1790777/')

    def test_contenedor_publicado_sin_poder_reconocer_la_historia_queda_publicada_sin_id(self):
        for historias in ([], [{'id': '1', 'media_type': 'IMAGE', 'timestamp': '2026-11-28T15:00:01+0000'},
                               {'id': '2', 'media_type': 'IMAGE', 'timestamp': '2026-11-28T15:00:02+0000'}]):
            pieza = self.lista()
            ig = Graph(publicar_contenedor=SIN_RESPUESTA, listar_historias=ok(historias=historias),
                       estado_contenedor=[ok(status_code='FINISHED'), ok(status_code='PUBLISHED')])
            self.correr(graph_ig=ig)
            destino = self.destino(pieza)
            self.assertEqual((destino.estado, destino.id_externo, destino.enlace_publicado), ('publicada', '', ''))
            self.assertEqual(self.recargar(pieza).estado, 'publicada')
            segunda = Graph()
            self.correr(graph_ig=segunda)
            self.assertEqual(segunda.llamadas, [])

    def test_sin_respuesta_y_contenedor_sin_publicar_espera_y_luego_publica_una_sola_vez(self):
        pieza = self.lista()
        ig = Graph(publicar_contenedor=SIN_RESPUESTA)
        resumen = self.correr(graph_ig=ig)
        self.assertEqual(resumen['pospuestas'], 1)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_contenedor), ('publicando', 'C1'))
        self.assertGreater(destino.bloqueado_hasta, AHORA)
        dentro = Graph()
        self.correr(graph_ig=dentro, ahora=AHORA + timedelta(seconds=30))
        self.assertEqual(dentro.llamadas, [])
        despues = Graph()
        self.correr(graph_ig=despues, ahora=AHORA + timedelta(minutes=11))
        self.assertEqual(despues.nombres().count('crear_contenedor_historia'), 0)
        self.assertEqual(despues.nombres().count('publicar_contenedor'), 1)
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_errores_de_meta_con_la_misma_clasificacion_que_las_publicaciones(self):
        casos = ((fallo(190), 'pendiente', 'token_vencido', 'Venció o se revocó el acceso'),
                 (fallo(4), 'pendiente', 'cupo', 'llegó a su cupo'),
                 (fallo(2, status=500), 'pendiente', 'transitorio', 'Meta no respondió (intento 2 de 3)'),
                 (fallo(36003), 'error', 'formato', 'Instagram rechazó la imagen de la historia (código 36003): revisa el formato.'),
                 (fallo(10), 'error', 'permiso', 'Falta un permiso de Meta: revisa instagram_basic y instagram_content_publish'),
                 (fallo(999), 'error', 'permanente', 'Instagram rechazó la historia (código 999).'))
        for respuesta, estado, codigo, texto in casos:
            pieza = self.lista()
            self.correr(graph_ig=Graph(crear_contenedor_historia=respuesta))
            destino = self.destino(pieza)
            self.assertEqual((destino.estado, destino.error_codigo), (estado, codigo), codigo)
            self.assertIn(texto, destino.error_detalle, codigo)
            self.assertEqual(destino.id_contenedor, '', codigo)
            PublicacionProgramada.objects.filter(pk=pieza.pk).update(status=False)

    def test_cupo_lleno_pospone_sin_crear_el_contenedor(self):
        pieza = self.lista()
        ig = Graph(cupo_publicacion=ok(usadas=100, total=100))
        self.assertEqual(self.correr(graph_ig=ig)['pospuestas'], 1)
        self.assertEqual(ig.nombres(), ['cupo_publicacion'])
        self.assertEqual((self.destino(pieza).estado, self.destino(pieza).error_codigo, self.destino(pieza).intentos),
                         ('pendiente', 'cupo', 0))

    def test_contenedor_en_proceso_se_revisa_despues_sin_crear_otro(self):
        pieza = self.lista()
        ig = Graph(estado_contenedor=ok(status_code='IN_PROGRESS'))
        self.assertEqual(self.correr(graph_ig=ig)['pospuestas'], 1)
        self.assertEqual((self.destino(pieza).error_codigo, self.destino(pieza).id_contenedor), ('contenedor_en_proceso', 'C1'))
        despues = Graph()
        self.correr(graph_ig=despues, ahora=AHORA + timedelta(minutes=6))
        self.assertNotIn('crear_contenedor_historia', despues.nombres())
        self.assertEqual(despues.de('publicar_contenedor')[0][2], 'C1')
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_el_token_no_queda_en_el_detalle_guardado(self):
        pieza = self.lista()
        self.correr(graph_ig=Graph(crear_contenedor_historia=fallo(999, mensaje=f'Bad token {TOKEN_IG} access_token={TOKEN_IG}')))
        self.assertNotIn(TOKEN_IG, self.destino(pieza).error_detalle)
        self.assertNotIn(TOKEN_IG, self.recargar(pieza).motivo_error)

    def test_el_feed_no_usa_el_contenedor_de_historias(self):
        pieza = self.lista(tipo='publicacion', imagen=FEED)
        ig = Graph(crear_contenedor=ok(creation_id='C9'))
        self.correr(graph_ig=ig)
        self.assertNotIn('crear_contenedor_historia', ig.nombres())
        self.assertEqual(ig.de('crear_contenedor')[0][3], pieza.texto)
        self.assertEqual(self.destino(pieza).estado, 'publicada')


class PublicarFacebookTest(Base):
    def lista(self, minutos=1, **extra):
        return self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=minutos), **extra)

    def test_sube_la_foto_sin_publicar_y_publica_la_historia_una_vez(self):
        pieza = self.lista(enlace='https://ejemplo.com/menu')
        fb = Graph(historia_de_foto=ok(post_id='H1', url='https://facebook.com/stories/828348'))
        resumen = self.correr(graph_fb=fb)
        self.assertEqual(resumen['publicadas'], 1)
        self.assertEqual(fb.nombres(), ['subir_foto_historia', 'publicar_historia', 'historia_de_foto'])
        _nombre, sid, url = fb.de('subir_foto_historia')[0]
        self.assertEqual(sid, self.fb.session_id)
        self.assertTrue(url.startswith('https://fastchat.ejemplo/media/planificador/'), url)
        self.assertEqual(fb.de('publicar_historia')[0][1:], (self.fb.session_id, 'F1'))
        self.assertNotIn(pieza.texto, repr(fb.llamadas))
        self.assertNotIn('ejemplo.com/menu', repr(fb.llamadas))
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo, destino.id_contenedor, destino.enlace_publicado),
                         ('publicada', 'H1', 'F1', 'https://facebook.com/stories/828348'))
        self.assertEqual(self.recargar(pieza).estado, 'publicada')
        segunda = Graph()
        self.correr(graph_fb=segunda)
        self.assertEqual(segunda.llamadas, [])

    def test_sin_enlace_permanente_no_falla(self):
        for respuesta in (ok(post_id='', url=''), ok(post_id='H1', url=''), SIN_RESPUESTA):
            pieza = self.lista()
            self.correr(graph_fb=Graph(historia_de_foto=respuesta, publicar_historia=ok(post_id=f'H{pieza.pk}')))
            destino = self.destino(pieza)
            self.assertEqual((destino.estado, destino.id_externo, destino.enlace_publicado, destino.error_codigo),
                             ('publicada', f'H{pieza.pk}', '', ''))
            self.assertEqual(self.recargar(pieza).estado, 'publicada')

    def test_instagram_y_facebook_en_la_misma_pieza(self):
        pieza = self.pieza(self.ig, self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        ig, fb = Graph(), Graph()
        resumen = self.correr(graph_ig=ig, graph_fb=fb)
        self.assertEqual(resumen['publicadas'], 2)
        self.assertNotIn('publicar_post', fb.nombres())
        self.assertNotIn('crear_contenedor', ig.nombres())
        self.assertEqual({d.estado for d in DestinoPublicacion.objects.filter(publicacion=pieza)}, {'publicada'})
        self.assertEqual(self.recargar(pieza).estado, 'publicada')

    def test_si_falla_la_subida_se_reintenta_y_no_queda_foto(self):
        pieza = self.lista()
        fb = Graph(subir_foto_historia=[fallo(2, status=500), SIN_RESPUESTA, ok(photo_id='F3')])
        self.assertEqual(self.correr(graph_fb=fb)['reintentos'], 1)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.intentos, destino.id_contenedor, destino.proximo_intento),
                         ('pendiente', 1, '', AHORA + timedelta(minutes=5)))
        self.assertEqual(self.correr(graph_fb=fb, ahora=AHORA + timedelta(minutes=5))['reintentos'], 1)
        self.assertEqual(self.destino(pieza).intentos, 2)
        self.correr(graph_fb=fb, ahora=AHORA + timedelta(minutes=20))
        self.assertEqual(fb.nombres().count('subir_foto_historia'), 3)
        self.assertEqual(fb.de('publicar_historia')[0][2], 'F3')
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_reintento_tras_un_500_busca_la_historia_antes_de_publicar_otra(self):
        salio = self.lista()
        fb = Graph(publicar_historia=fallo(2, status=500))
        self.assertEqual(self.correr(graph_fb=fb)['reintentos'], 1)
        self.assertEqual((self.destino(salio).estado, self.destino(salio).id_contenedor), ('pendiente', 'F1'))
        segunda = Graph(historia_de_foto=ok(post_id='H7', url='https://facebook.com/stories/7'))
        self.correr(graph_fb=segunda, ahora=AHORA + timedelta(minutes=5))
        self.assertEqual(segunda.nombres(), ['historia_de_foto'])
        self.assertEqual(segunda.llamadas[0][2], 'F1')
        destino = self.destino(salio)
        self.assertEqual((destino.estado, destino.id_externo, destino.enlace_publicado),
                         ('publicada', 'H7', 'https://facebook.com/stories/7'))

    def test_reintento_sin_historia_previa_publica_con_la_misma_foto(self):
        pieza = self.lista()
        self.correr(graph_fb=Graph(publicar_historia=fallo(2, status=500)))
        segunda = Graph()
        self.correr(graph_fb=segunda, ahora=AHORA + timedelta(minutes=5))
        self.assertEqual(segunda.nombres(), ['historia_de_foto', 'publicar_historia', 'historia_de_foto'])
        self.assertEqual(segunda.de('publicar_historia')[0][2], 'F1')
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_si_no_se_puede_revisar_el_intento_anterior_no_publica_a_ciegas(self):
        pieza = self.lista()
        self.correr(graph_fb=Graph(publicar_historia=fallo(2, status=500)))
        segunda = Graph(historia_de_foto=SIN_RESPUESTA)
        self.correr(graph_fb=segunda, ahora=AHORA + timedelta(minutes=5))
        self.assertEqual(segunda.nombres(), ['historia_de_foto'])
        self.assertEqual((self.destino(pieza).estado, self.destino(pieza).intentos), ('pendiente', 2))

    def test_sin_respuesta_de_photo_stories_espera_la_reserva_y_concilia_con_la_foto(self):
        pieza = self.lista()
        fb = Graph(publicar_historia=SIN_RESPUESTA)
        resumen = self.correr(graph_fb=fb)
        self.assertEqual(resumen['pospuestas'], 1)
        self.assertEqual(fb.nombres(), ['subir_foto_historia', 'publicar_historia', 'historia_de_foto'])
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_contenedor), ('publicando', 'F1'))
        self.assertEqual(self.recargar(pieza).estado, 'publicando')
        dentro = Graph()
        self.correr(graph_fb=dentro, ahora=AHORA + timedelta(seconds=30))
        self.assertEqual(dentro.llamadas, [])
        despues = Graph(historia_de_foto=ok(post_id='H9', url=''))
        resumen = self.correr(graph_fb=despues, ahora=AHORA + timedelta(minutes=11))
        self.assertEqual(despues.nombres(), ['historia_de_foto'])
        self.assertEqual((self.destino(pieza).estado, self.destino(pieza).id_externo), ('publicada', 'H9'))
        self.assertEqual(self.recargar(pieza).estado, 'publicada')

    def test_si_la_historia_no_aparece_antes_de_10_minutos_sigue_preguntando_sin_volver_a_publicar(self):
        pieza = self.lista()
        self.correr(graph_fb=Graph(publicar_historia=SIN_RESPUESTA))
        for minutos in (2, 5, 9):
            ronda = Graph()
            self.correr(graph_fb=ronda, ahora=AHORA + timedelta(minutes=minutos))
            self.assertNotIn('publicar_historia', ronda.nombres(), minutos)
            self.assertNotIn('subir_foto_historia', ronda.nombres(), minutos)
            self.assertEqual(self.destino(pieza).estado, 'publicando', minutos)
        despues = Graph()
        self.correr(graph_fb=despues, ahora=AHORA + timedelta(minutes=11))
        self.assertEqual(despues.nombres().count('publicar_historia'), 1)
        self.assertEqual(despues.de('publicar_historia')[0][2], 'F1')

    def test_si_la_historia_no_aparece_al_vencer_la_reserva_se_publica_con_la_misma_foto(self):
        pieza = self.lista()
        self.correr(graph_fb=Graph(publicar_historia=SIN_RESPUESTA))
        despues = Graph()
        self.correr(graph_fb=despues, ahora=AHORA + timedelta(minutes=11))
        self.assertEqual(despues.nombres(), ['historia_de_foto', 'historia_de_foto', 'publicar_historia', 'historia_de_foto'])
        self.assertNotIn('subir_foto_historia', despues.nombres())
        self.assertEqual(despues.de('publicar_historia')[0][2], 'F1')
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_proceso_muerto_antes_de_subir_la_foto_vuelve_a_la_cola(self):
        pieza = self.lista()
        DestinoPublicacion.objects.filter(publicacion=pieza).update(estado='publicando', ultimo_intento=AHORA - timedelta(minutes=15),
                                                                    bloqueado_hasta=AHORA - timedelta(minutes=5))
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='publicando')
        fb = Graph()
        resumen = self.correr(graph_fb=fb)
        self.assertEqual(resumen['conciliadas'], 1)
        self.assertEqual(fb.nombres(), ['subir_foto_historia', 'publicar_historia', 'historia_de_foto'])
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_bloqueo_una_corrida_en_paralelo_no_publica_la_misma_historia(self):
        pieza = self.lista()
        paralela = Graph()

        def a_mitad(*_args):
            self.correr(graph_fb=paralela)
            return ok(photo_id='F1')

        fb = Graph(subir_foto_historia=a_mitad)
        self.correr(graph_fb=fb)
        self.assertEqual(paralela.llamadas, [])
        self.assertEqual(fb.nombres().count('publicar_historia'), 1)
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_errores_de_meta_y_cuenta_sin_conectar(self):
        casos = ((fallo(190), 'pendiente', 'token_vencido', 'Venció o se revocó el acceso'),
                 (fallo(200), 'error', 'permiso', 'Falta un permiso de Meta: revisa pages_manage_posts, pages_read_engagement y '
                                                  'pages_show_list'),
                 (fallo(100), 'error', 'formato', 'Facebook rechazó la imagen de la historia (código 100): revisa el formato.'),
                 (fallo(368), 'error', 'permanente', 'Facebook rechazó la historia (código 368).'))
        for respuesta, estado, codigo, texto in casos:
            pieza = self.lista()
            self.correr(graph_fb=Graph(publicar_historia=respuesta))
            destino = self.destino(pieza)
            self.assertEqual((destino.estado, destino.error_codigo), (estado, codigo), codigo)
            self.assertIn(texto, destino.error_detalle, codigo)
            self.assertEqual(destino.id_contenedor, 'F1', codigo)
            PublicacionProgramada.objects.filter(pk=pieza.pk).update(status=False)
        pieza = self.lista()
        SesionWhatsApp.objects.filter(pk=self.fb.pk).update(estado='desconectado')
        try:
            fb = Graph()
            self.assertEqual(self.correr(graph_fb=fb)['pospuestas'], 1)
            self.assertEqual(fb.llamadas, [])
            self.assertEqual((self.destino(pieza).estado, self.destino(pieza).error_codigo, self.destino(pieza).intentos),
                             ('pendiente', 'cuenta_desconectada', 0))
        finally:
            SesionWhatsApp.objects.filter(pk=self.fb.pk).update(estado='conectado')

    def test_historia_sin_imagen_o_editada_tras_aprobarse_no_sale(self):
        sin_imagen = self.lista(imagen=None)
        fb = Graph()
        self.correr(graph_fb=fb)
        self.assertEqual(fb.llamadas, [])
        destino = self.destino(sin_imagen)
        self.assertEqual((destino.estado, destino.error_codigo, destino.error_detalle),
                         ('error', 'sin_imagen', 'La historia necesita una imagen.'))
        editada = self.lista()
        PublicacionProgramada.objects.filter(pk=editada.pk).update(tipo='publicacion')
        self.correr(graph_fb=fb)
        self.assertEqual(fb.llamadas, [])
        self.assertEqual(self.recargar(editada).estado, 'borrador')

    def test_el_feed_de_facebook_sigue_con_publicar_post(self):
        pieza = self.lista(tipo='publicacion', imagen=FEED)
        fb = Graph(publicar_post=ok(post_id='10_99'))
        self.correr(graph_fb=fb)
        self.assertEqual(fb.nombres(), ['publicar_post'])
        self.assertEqual((self.destino(pieza).estado, self.destino(pieza).enlace_publicado),
                         ('publicada', 'https://www.facebook.com/10_99'))


class ServiciosGraphTest(Base):
    class Http:
        def __init__(self, datos, estado=200):
            self.status_code, self.datos, self.headers, self.text = estado, datos, {'content-type': 'application/json'}, ''

        def json(self):
            return self.datos

    def llamar(self, funcion, respuesta):
        with mock.patch('meta.instagram.requests.request', return_value=respuesta) as pedido:
            resultado = funcion()
        return resultado, pedido.call_args

    def test_instagram_crea_el_contenedor_stories_sin_caption(self):
        from meta.instagram import GRAPH_API_BASE, InstagramService
        resultado, llamada = self.llamar(
            lambda: InstagramService().crear_contenedor_historia(self.ig.session_id, 'https://fastchat.ejemplo/media/h.jpg'),
            self.Http({'id': '17900'}))
        self.assertEqual((resultado['success'], resultado['creation_id']), (True, '17900'))
        self.assertEqual(llamada.args, ('post', f'{GRAPH_API_BASE}/1784{self.ig.pk}/media'))
        self.assertEqual(llamada.kwargs['json'], {'image_url': 'https://fastchat.ejemplo/media/h.jpg', 'media_type': 'STORIES'})
        vacio, _llamada = self.llamar(lambda: InstagramService().crear_contenedor_historia(self.ig.session_id, 'u'), self.Http({}))
        self.assertEqual((vacio['success'], vacio['creation_id']), (False, None))
        self.assertEqual(InstagramService().crear_contenedor_historia('no-existe', 'u')['success'], False)

    def test_facebook_sube_la_foto_sin_publicar_y_publica_con_photo_stories(self):
        from meta.instagram import GRAPH_API_BASE, MessengerService
        pagina = f'10{self.fb.pk}'
        subida_foto, llamada = self.llamar(
            lambda: MessengerService().subir_foto_historia(self.fb.session_id, 'https://fastchat.ejemplo/media/h.jpg'),
            self.Http({'id': '555'}))
        self.assertEqual((subida_foto['success'], subida_foto['photo_id']), (True, '555'))
        self.assertEqual(llamada.args, ('post', f'{GRAPH_API_BASE}/{pagina}/photos'))
        self.assertEqual(llamada.kwargs['json'], {'url': 'https://fastchat.ejemplo/media/h.jpg', 'published': False})
        publicada, llamada = self.llamar(lambda: MessengerService().publicar_historia(self.fb.session_id, 555),
                                         self.Http({'success': True, 'post_id': 1234}))
        self.assertEqual((publicada['success'], publicada['post_id']), (True, 1234))
        self.assertEqual(llamada.args, ('post', f'{GRAPH_API_BASE}/{pagina}/photo_stories'))
        self.assertEqual(llamada.kwargs['json'], {'photo_id': '555'})
        rechazada, _llamada = self.llamar(lambda: MessengerService().publicar_historia(self.fb.session_id, '555'),
                                          self.Http({'error': {'message': 'Permissions error', 'code': 200}}, 403))
        self.assertEqual((rechazada['success'], rechazada['post_id'], pp.clasificar(rechazada)), (False, None, ('permiso', 200)))
        sin_id, _llamada = self.llamar(lambda: MessengerService().subir_foto_historia(self.fb.session_id, 'u'), self.Http({}))
        self.assertEqual((sin_id['success'], sin_id['photo_id'], pp.clasificar(sin_id)[0]), (False, None, 'desconocido'))

    def test_facebook_reconoce_la_historia_por_la_foto(self):
        from meta.instagram import GRAPH_API_BASE, MessengerService
        historias = {'data': [{'post_id': '900', 'status': 'PUBLISHED', 'media_id': '111', 'url': 'https://facebook.com/stories/900'},
                              {'post_id': '901', 'status': 'ARCHIVED', 'media_id': '555', 'url': 'https://facebook.com/stories/901'}]}
        encontrada, llamada = self.llamar(lambda: MessengerService().historia_de_foto(self.fb.session_id, '555'), self.Http(historias))
        self.assertEqual((encontrada['success'], encontrada['post_id'], encontrada['url']),
                         (True, '901', 'https://facebook.com/stories/901'))
        self.assertEqual(llamada.args, ('get', f'{GRAPH_API_BASE}/10{self.fb.pk}/stories'))
        ninguna, _llamada = self.llamar(lambda: MessengerService().historia_de_foto(self.fb.session_id, '777'), self.Http(historias))
        self.assertEqual((ninguna['success'], ninguna['post_id'], ninguna['url']), (True, '', ''))

    def test_un_error_de_red_no_deja_el_token_en_el_resultado(self):
        import requests
        from meta.instagram import MessengerService
        error = requests.ConnectionError(f'Max retries exceeded with url: /photo_stories?access_token={TOKEN_FB}')
        with mock.patch('meta.instagram.requests.request', side_effect=error):
            resultado = MessengerService().publicar_historia(self.fb.session_id, '555')
        self.assertFalse(resultado['success'])
        self.assertNotIn(TOKEN_FB, str(resultado))
        self.assertEqual(pp.clasificar(resultado)[0], 'desconocido')


class MensajeHistoria:
    content = 'FRASE: Tu café de temporada te espera\nIMAGEN: Taza de café humeante sobre una mesa de madera clara, luz de mañana, espacio despejado arriba'


class Proveedor:
    name = 'huawei'

    def __init__(self, mensaje=MensajeHistoria):
        self.prompts, self.llm_args, self.mensaje = [], None, mensaje

    def default_model(self):
        return 'deepseek-v4.1-flash'

    def get_llm(self, clave, modelo, max_tokens, temperature, base_url=None):
        self.llm_args = (clave, modelo, max_tokens)
        proveedor = self
        return SimpleNamespace(invoke=lambda prompt: proveedor.prompts.append(prompt) or proveedor.mensaje())

    def extract_tokens(self, mensaje):
        return 140, 60


@override_settings(MEDIA_ROOT=MEDIOS)
class HistoriaConIATest(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.dueno, nombre_empresa='Café Aurora',
                                                    descripcion_empresa='Cafetería de especialidad en Quito.',
                                                    publico_objetivo='Profesionales que trabajan cerca.')
        AgentesIA.objects.create(perfil=cls.perfil, nombre='Agente', tono='amigable')
        cls.clave = ApiKeyIA.objects.create(descripcion=CLAVE_IA, proveedor=7, modelo='deepseek-v4.1-flash', es_global=True)

    def setUp(self):
        super().setUp()
        self.directorio = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directorio, True)
        parche = mock.patch.object(script_pieza, 'DIRECTORIO_RESPALDO', self.directorio)
        parche.start()
        self.addCleanup(parche.stop)
        graph = mock.patch('meta.instagram.requests.request', side_effect=AssertionError('El script de prueba no llama a Graph'))
        graph.start()
        self.addCleanup(graph.stop)

    def archivo_imagen(self, nombre, ancho, alto):
        ruta = os.path.join(self.directorio, nombre)
        with open(ruta, 'wb') as archivo:
            archivo.write(imagen_bytes(ancho, alto))
        return ruta

    def correr(self, *argumentos):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida), mock.patch.object(script_pieza, 'vista_previa', return_value=[]):
            codigo = script_pieza.main(list(argumentos))
        texto = salida.getvalue()
        for secreto in (TOKEN_IG, TOKEN_FB, CLAVE_IA):
            self.assertNotIn(secreto, texto)
        return codigo, texto

    def test_la_ia_propone_la_frase_y_el_pedido_de_imagen_vertical_sin_crear_nada(self):
        proveedor = Proveedor()
        frase, pedido = os.path.join(self.directorio, 'frase.txt'), os.path.join(self.directorio, 'pedido.txt')
        with mock.patch('agents_ai.ai_actions.base.get_provider', return_value=proveedor):
            codigo, texto = self.correr('--usuario', 'dueno', '--tipo', 'historia', '--generar-texto', '--guardar-texto', frase,
                                        '--guardar-pedido', pedido)
        self.assertEqual(codigo, 0)
        self.assertIn('Frase (va dentro de la imagen): Tu café de temporada te espera', texto)
        self.assertIn('Pedido de imagen vertical 9:16: Taza de café humeante', texto)
        self.assertIn('Esto es lo que pasará con --aplicar', texto)
        self.assertIn('no se creó ninguna pieza', texto)
        prompt = proveedor.prompts[0]
        for esperado in ('Cafetería de especialidad en Quito.', 'sin voseo', 'vertical 9:16', 'hasta 8 palabras', 'Sin precios',
                         'Tono amigable', 'FRASE:', 'IMAGEN:'):
            self.assertIn(esperado, prompt)
        with open(frase, encoding='utf-8') as archivo:
            self.assertEqual(archivo.read().strip(), 'Tu café de temporada te espera')
        with open(pedido, encoding='utf-8') as archivo:
            guardado = archivo.read().strip()
        self.assertTrue(guardado.startswith('Taza de café humeante'))
        self.assertTrue(guardado.endswith('Formato vertical 9:16.'))
        consumo = ConsumoTokenIA.objects.get()
        self.assertEqual((consumo.apikey_id, consumo.origen, consumo.tokens_total), (self.clave.pk, 'otro', 200))
        self.assertEqual(PublicacionProgramada.objects.count(), 0)

    def test_una_respuesta_sin_las_dos_partes_no_se_acepta(self):
        class Incompleto:
            content = 'Tu café de temporada te espera'
        with mock.patch('agents_ai.ai_actions.base.get_provider', return_value=Proveedor(Incompleto)):
            with self.assertRaises(SystemExit) as error:
                self.correr('--usuario', 'dueno', '--tipo', 'historia', '--generar-texto')
        self.assertIn('no devolvió la frase y el pedido de imagen', str(error.exception))
        self.assertEqual(script_pieza.propuesta_historia('- frase: «Hola»\n* Imagen: mesa con café, formato 9:16'),
                         ('Hola', 'mesa con café, formato 9:16'))

    def test_valida_que_la_imagen_sea_vertical(self):
        vertical = self.archivo_imagen('vertical.jpg', 720, 1280)
        feed = self.archivo_imagen('feed.jpg', 1080, 1350)
        ok_v, mensajes, medidas = script_pieza.validar_imagen(self.dueno, vertical, 'historia')
        self.assertEqual((ok_v, medidas), (True, (720, 1280)))
        self.assertIn('vertical 9:16', mensajes[0])
        ok_f, mensajes, _medidas = script_pieza.validar_imagen(self.dueno, feed, 'historia')
        self.assertFalse(ok_f)
        self.assertIn('no es vertical 9:16', mensajes[0])
        self.assertTrue(script_pieza.validar_imagen(self.dueno, feed)[0])
        _codigo, texto = self.correr('--usuario', 'dueno', '--tipo', 'historia', '--imagen', feed)
        self.assertIn('Imagen NO sirve', texto)
        self.assertEqual(PublicacionProgramada.objects.count(), 0)

    def test_aplicar_crea_la_historia_en_borrador_idempotente_y_revertir_la_descarta(self):
        vertical = self.archivo_imagen('vertical.jpg', 1080, 1920)
        frase = os.path.join(self.directorio, 'frase.txt')
        with open(frase, 'w', encoding='utf-8') as archivo:
            archivo.write('Tu café de temporada te espera\n')
        argumentos = ('--usuario', 'dueno', '--tipo', 'historia', '--cuentas', f'{self.ig.pk},{self.fb.pk}', '--imagen', vertical,
                      '--texto-archivo', frase, '--aplicar')
        codigo, texto = self.correr(*argumentos)
        self.assertEqual(codigo, 0, texto)
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual((pieza.tipo, pieza.estado, pieza.aprobada_por_id, pieza.huella_aprobada, pieza.texto),
                         ('historia', 'borrador', None, '', 'Tu café de temporada te espera'))
        self.assertIn('creada en BORRADOR', texto)
        self.assertIn('De la historia solo sale la imagen', texto)
        respaldos = [nombre for nombre in os.listdir(self.directorio) if nombre.startswith('pieza_de_prueba_')]
        self.assertEqual(len(respaldos), 1)
        with open(os.path.join(self.directorio, respaldos[0]), encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        self.assertEqual((respaldo['pieza_id'], respaldo['tipo']), (pieza.pk, 'historia'))
        self.assertFalse(os.path.exists('/home/fastchat/respaldos/planificador/' + respaldos[0]))
        _codigo, texto = self.correr(*argumentos)
        self.assertIn('no se creó otra', texto)
        self.assertEqual(PublicacionProgramada.objects.count(), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.correr('--revertir', os.path.join(self.directorio, respaldos[0]))
        pieza.refresh_from_db()
        self.assertEqual((pieza.status, pieza.imagen.name), (False, ''))

    def test_aplicar_no_crea_la_historia_sin_imagen_vertical(self):
        feed = self.archivo_imagen('feed.jpg', 1080, 1350)
        for extra in (('--imagen', feed), ()):
            with self.assertRaises(SystemExit) as error:
                self.correr('--usuario', 'dueno', '--tipo', 'historia', '--cuentas', str(self.fb.pk), *extra, '--aplicar')
            self.assertIn('No se creó la historia', str(error.exception))
        self.assertEqual(PublicacionProgramada.objects.count(), 0)
        self.assertEqual([n for n in os.listdir(self.directorio) if n.endswith('.json')], [])

    def test_la_historia_pide_pages_show_list_en_facebook(self):
        self.assertIn('pages_show_list', script_pieza.PERMISOS_HISTORIA['facebook'])
        self.assertNotIn('pages_show_list', script_pieza.PERMISOS_PUBLICAR['facebook'])
        servicio = SimpleNamespace(obtener_perfil=lambda _sid: ok(perfil={}))
        permisos = ['pages_manage_posts', 'pages_read_engagement']
        with mock.patch('whatsapp.diagnostico_social.scopes_del_token', return_value=(permisos, '')):
            self.assertEqual(script_pieza.comprobar(self.fb, {'facebook': servicio}), (True, 'lista'))
            self.assertEqual(script_pieza.comprobar(self.fb, {'facebook': servicio}, 'historia'),
                             (False, 'token vivo, pero falta el permiso pages_show_list'))

    def test_minimax_genera_la_imagen_en_9_16(self):
        from PIL import Image
        clave = os.path.join(self.directorio, 'clave.txt')
        with open(clave, 'w', encoding='utf-8') as archivo:
            archivo.write(CLAVE_MINIMAX + '\n')
        os.chmod(clave, 0o600)
        codificada = io.BytesIO()
        Image.new('RGB', (720, 1280), (200, 120, 40)).save(codificada, 'PNG')
        respuesta = SimpleNamespace(status_code=200, json=lambda: {'base_resp': {'status_code': 0}, 'data': {
            'image_base64': [base64.b64encode(codificada.getvalue()).decode()]}})
        llamadas = []
        cliente = SimpleNamespace(post=lambda url, **kwargs: llamadas.append((url, kwargs)) or respuesta)
        salida, lineas = os.path.join(self.directorio, 'historia.jpg'), []
        codigo = script_imagen.main(['--archivo-clave', clave, '--prompt', 'Taza de café, formato vertical 9:16', '--proporcion', '9:16',
                                     '--salida', salida], cliente=cliente, salida_texto=lineas.append)
        self.assertEqual((codigo, lineas), (0, [f'OK 720x1280 {salida}']))
        self.assertNotIn(CLAVE_MINIMAX, ' '.join(lineas))
        self.assertEqual(llamadas[0][1]['json']['aspect_ratio'], '9:16')
        with Image.open(salida) as imagen:
            self.assertEqual(imagen.size, (720, 1280))
        self.assertTrue(planificador.es_vertical_historia(720, 1280))
        self.assertTrue(script_pieza.validar_imagen(self.dueno, salida, 'historia')[0])
