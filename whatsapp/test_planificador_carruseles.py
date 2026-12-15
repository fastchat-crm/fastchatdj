"""Pruebas de los carruseles del planificador (de 2 a 10 imágenes en Instagram y Facebook): migración 0080 y tabla
`MedioPublicacion`, validación en el servidor (cantidad, JPEG o PNG, tamaño, proporción de Instagram, orden), edición
(quitar, reordenar, agregar), revisión antes de publicar y "esto es lo que pasará", pantalla (modal, vista previa,
alcance y aprobación), publicador con Graph simulado (contenedores hijos y CAROUSEL, fotos sin publicar y
`attached_media`, errores, permisos, conciliación, una sola publicación) y los servicios de `meta/instagram.py` con
`requests` simulado. Base SQLite en memoria; nunca llama a Graph:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_carruseles
"""
import io
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta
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
from django.utils import translation  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import planificador, planificador_publicar as pp  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion, MedioPublicacion,  # noqa: E402
                             PerfilSesionWhatsApp, PublicacionProgramada, SesionWhatsApp)

_entorno = {}
AHORA = datetime(2026, 11, 29, 10, 0, 0)
TOKEN_IG = 'EAATOKENSECRETOIGCARRUSEL1'
TOKEN_FB = 'EAATOKENSECRETOFBCARRUSEL2'
MEDIOS = tempfile.mkdtemp(prefix='planificador_carruseles_')
URL = '/publicaciones/planificador/'
FEED = (1080, 1350)
CUADRADA = (1080, 1080)
VERTICAL = (1080, 1920)
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def imagen_bytes(ancho=1080, alto=1350, formato='JPEG', color=(120, 60, 30)):
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), color).save(salida, formato)
    return salida.getvalue()


def subida(nombre='foto.jpg', medidas=FEED, formato='JPEG', tipo='image/jpeg'):
    return SimpleUploadedFile(nombre, imagen_bytes(*medidas, formato=formato), content_type=tipo)


def ok(**datos):
    return {'success': True, 'status': 200, 'error': None, **datos}


def fallo(codigo=None, status=400, mensaje='Error de Meta', **extra):
    return {'success': False, 'status': status, 'error': {'message': mensaje, 'code': codigo}, **extra}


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
        return self._r('publicar_post', sid, mensaje, foto_url, link, defecto=ok(post_id='P1'))

    def publicar_carrusel(self, sid, mensaje, fotos):
        return self._r('publicar_carrusel', sid, mensaje, list(fotos), defecto=ok(post_id='10_99'))

    def crear_contenedor(self, sid, url, caption=''):
        return self._r('crear_contenedor', sid, url, caption, defecto=ok(creation_id='C1'))

    def crear_contenedor_carrusel(self, sid, urls, caption=''):
        return self._r('crear_contenedor_carrusel', sid, list(urls), caption, defecto=ok(creation_id='CAR1'))

    def estado_contenedor(self, sid, creation_id):
        return self._r('estado_contenedor', sid, creation_id, defecto=ok(status_code='FINISHED'))

    def publicar_contenedor(self, sid, creation_id):
        return self._r('publicar_contenedor', sid, creation_id, defecto=ok(post_id='1790001'))

    def enlace_media(self, sid, media_id):
        return self._r('enlace_media', sid, media_id, defecto='https://www.instagram.com/p/CARRUSEL1/')

    def cupo_publicacion(self, sid):
        return self._r('cupo_publicacion', sid, defecto=ok(usadas=3, total=100))

    def listar_publicaciones(self, sid, limite=25):
        return self._r('listar_publicaciones', sid, limite, defecto=ok(publicaciones=[]))


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo')
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.asesor = Usuario.objects.create(username='asesor', email='asesor@ejemplo.com', is_staff=True)
        cls.ajeno = Usuario.objects.create(username='ajeno', email='ajeno@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('Café Aurora IG', 'instagram', cls.dueno)
        cls.fb = cls.sesion('Café Aurora', 'messenger', cls.dueno)
        cls.ig_ajena = cls.sesion('Otra marca IG', 'instagram', cls.ajeno)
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

    def pieza(self, *sesiones, estado='borrador', cuando=None, texto='Cuatro sabores de temporada', medidas=(FEED,) * 4,
              enlace='', creador=None):
        pieza = PublicacionProgramada(titulo='Carrusel de temporada', texto=texto, tipo='carrusel', enlace=enlace,
                                      programada_para=cuando or AHORA + timedelta(hours=2),
                                      usuario_creacion=creador or self.dueno)
        pieza.save()
        for orden, tamano in enumerate(medidas):
            medio = MedioPublicacion(publicacion=pieza, orden=orden, usuario_creacion=creador or self.dueno)
            medio.imagen.save('imagen.jpg', ContentFile(imagen_bytes(*tamano)), save=False)
            medio.save()
        for sesion in sesiones:
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion, red=planificador.PROVEEDOR_RED[sesion.proveedor])
        if estado != 'borrador':
            pieza.estado, pieza.aprobada_por, pieza.aprobada_en = estado, self.dueno, AHORA - timedelta(days=1)
            pieza.huella_aprobada = planificador.huella(pieza)
            pieza.save()
        return pieza

    def medios(self, pieza):
        return list(MedioPublicacion.objects.filter(publicacion=pieza, status=True).order_by('orden', 'id'))

    def destino(self, pieza, red=None):
        consulta = DestinoPublicacion.objects.filter(publicacion=pieza, status=True)
        return consulta.get(red=red) if red else consulta.get()

    def recargar(self, pieza):
        return PublicacionProgramada.objects.get(pk=pieza.pk)

    def correr(self, graph_ig=None, graph_fb=None, ahora=AHORA):
        return pp.publicar_pendientes(ahora=ahora, servicios={'instagram': graph_ig or Graph(), 'facebook': graph_fb or Graph()},
                                      pausa=lambda _s: None)

    def formulario(self, pieza=None, archivos=(), **cambios):
        from django.utils.datastructures import MultiValueDict
        datos = {'titulo': 'Carrusel de temporada', 'texto': 'Cuatro sabores', 'tipo': 'carrusel',
                 'cuentas': [self.ig.pk, self.fb.pk], 'programada_para': (AHORA + timedelta(days=1)).strftime(planificador.FORMATO_FECHA)}
        datos.update(cambios)
        from django.http import QueryDict
        consulta = QueryDict(mutable=True)
        for clave, valor in datos.items():
            if isinstance(valor, (list, tuple)):
                consulta.setlist(clave, [str(v) for v in valor])
            else:
                consulta[clave] = str(valor)
        return planificador.PiezaForm(consulta, MultiValueDict({'imagenes': list(archivos)}), usuario=self.dueno,
                                      pieza=pieza, ahora=AHORA)


class SistemaTest(Base):
    def test_sin_errores_del_sistema(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])

    def test_la_0080_crea_la_tabla_cuelga_de_la_0079_y_no_queda_nada_pendiente(self):
        from django.db import connection
        cargador = MigrationLoader(connection)
        nodo = cargador.graph.nodes[('whatsapp', '0080_mediopublicacion_carrusel')]
        self.assertIn(('whatsapp', '0079_menu_bienvenida_en_vivo'), nodo.dependencies)
        hoja = cargador.graph.leaf_nodes('whatsapp')[0]
        self.assertIn(('whatsapp', '0080_mediopublicacion_carrusel'), cargador.graph.forwards_plan(hoja))
        self.assertEqual(sorted(type(op).__name__ for op in nodo.operations), ['AlterField', 'CreateModel'])
        cambios = MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(django.apps.apps)).changes(
            graph=cargador.graph, trim_to_apps={'whatsapp'})
        self.assertEqual(cambios, {}, 'La migración 0080 no coincide con los modelos')
        with connection.cursor() as cursor:
            self.assertIn('whatsapp_mediopublicacion', connection.introspection.table_names(cursor))
            columnas = {c.name for c in connection.introspection.get_table_description(cursor, 'whatsapp_mediopublicacion')}
        self.assertTrue({'publicacion_id', 'imagen', 'orden', 'texto_alternativo', 'status', 'usuario_creacion_id'} <= columnas)
        self.assertIn('carrusel', dict(PublicacionProgramada.TIPO_CHOICES))

    def test_el_medio_hereda_de_modelo_base_y_se_borra_con_la_pieza(self):
        from core.custom_models import ModeloBase
        self.assertTrue(issubclass(MedioPublicacion, ModeloBase))
        pieza = self.pieza(self.ig)
        self.assertEqual(MedioPublicacion.objects.filter(publicacion=pieza).count(), 4)
        PublicacionProgramada.objects.filter(pk=pieza.pk).delete()
        self.assertEqual(MedioPublicacion.objects.count(), 0)

    def test_carrusel_habilitado_solo_en_instagram_y_facebook(self):
        self.assertIn('carrusel', planificador.TIPOS_HABILITADOS)
        self.assertEqual(planificador.REDES_CARRUSEL, ('instagram', 'facebook', 'tiktok'))
        self.assertEqual((planificador.CARRUSEL_MINIMO, planificador.CARRUSEL_MAXIMO), (2, 10))
        self.assertEqual(planificador.extensiones_carrusel(), ['jpg', 'jpeg', 'png'])

    def test_la_documentacion_oficial_esta_citada(self):
        import inspect
        from meta import instagram
        self.assertIn('content-publishing#carousel-posts', instagram.InstagramService.crear_contenedor_carrusel.__doc__)
        self.assertIn('reference/page/feed', instagram.MessengerService.publicar_carrusel.__doc__)
        self.assertIn('content-publishing#carousel-posts', pp.__doc__)
        for modulo in (planificador, pp):
            self.assertIsNone(re.search(r'\bv\d{1,2}\.\d\b', inspect.getsource(modulo)), modulo.__name__)
        with open(os.path.join(RAIZ, '.ai/docs/planificador_contenido.md'), encoding='utf-8') as archivo:
            doc = archivo.read()
        self.assertIn('## 11. Carruseles', doc)
        self.assertIn('0080_mediopublicacion_carrusel', doc)


class FormularioTest(Base):
    def test_cuatro_imagenes_con_la_misma_proporcion_se_guardan_en_orden_y_en_borrador(self):
        archivos = [subida(f'f{i}.jpg', FEED) for i in range(4)]
        form = self.formulario(archivos=archivos, orden_medios='n2,n0,n3,n1', alt_n2='Taza de canela')
        self.assertTrue(form.is_valid(), form.errors)
        with self.captureOnCommitCallbacks(execute=True):
            pieza = planificador.guardar(form, self.dueno)
        medios = self.medios(pieza)
        self.assertEqual((pieza.tipo, pieza.estado, pieza.imagen.name or ''), ('carrusel', 'borrador', ''))
        self.assertEqual([m.orden for m in medios], [0, 1, 2, 3])
        self.assertEqual(medios[0].texto_alternativo, 'Taza de canela')
        self.assertTrue(all(m.imagen.name.startswith(f'planificador/u{self.dueno.pk}/') and m.imagen.name.endswith('.jpg')
                            for m in medios))

    def test_cantidad_de_imagenes(self):
        una = self.formulario(archivos=[subida()])
        self.assertFalse(una.is_valid())
        self.assertIn('Un carrusel lleva de 2 a 10 imágenes: tiene 1.', una.errores_carrusel)
        self.assertIn('Revisa las imágenes del carrusel.', una.non_field_errors())
        once = self.formulario(archivos=[subida(f'{i}.jpg') for i in range(11)])
        self.assertFalse(once.is_valid())
        self.assertIn('Un carrusel lleva de 2 a 10 imágenes: elegiste 11 nuevas.', once.errores_carrusel)
        diez = self.formulario(archivos=[subida(f'{i}.jpg', CUADRADA) for i in range(10)])
        self.assertTrue(diez.is_valid(), diez.errors)

    def test_solo_jpeg_o_png_de_verdad_y_hasta_20_mb(self):
        png = self.formulario(archivos=[subida('a.png', FEED, 'PNG', 'image/png'), subida('b.jpg')])
        self.assertTrue(png.is_valid(), png.errors)
        webp = self.formulario(archivos=[subida('a.webp', FEED, 'WEBP', 'image/webp'), subida('b.jpg')])
        self.assertFalse(webp.is_valid())
        self.assertTrue(any('Imagen 1 (a.webp)' in e for e in webp.errores_carrusel), webp.errores_carrusel)
        disfrazada = self.formulario(archivos=[subida('a.png', FEED, 'WEBP', 'image/png'), subida('b.jpg')])
        self.assertFalse(disfrazada.is_valid())
        self.assertIn('Imagen 1 (a.png): no es una imagen JPG ni PNG válida.', disfrazada.errores_carrusel)
        rota = SimpleUploadedFile('rota.jpg', b'no es una imagen', content_type='image/jpeg')
        self.assertFalse(self.formulario(archivos=[rota, subida('b.jpg')]).is_valid())
        grande = subida('grande.jpg')
        grande.size = 21 * 1024 * 1024
        pesada = self.formulario(archivos=[grande, subida('b.jpg')])
        self.assertFalse(pesada.is_valid())
        self.assertTrue(any(e.startswith('Imagen 1 (grande.jpg)') for e in pesada.errores_carrusel))

    def test_instagram_exige_la_misma_proporcion_y_de_4_5_a_1_91(self):
        mezcla = self.formulario(archivos=[subida('a.jpg', FEED), subida('b.jpg', CUADRADA)])
        self.assertFalse(mezcla.is_valid())
        self.assertTrue(any('misma proporción' in e for e in mezcla.errores_carrusel))
        vertical = self.formulario(archivos=[subida('a.jpg', VERTICAL), subida('b.jpg', VERTICAL)])
        self.assertFalse(vertical.is_valid())
        self.assertIn('La imagen 1 mide 1080 × 1920: el feed de Instagram acepta de 4:5 a 1.91:1.', vertical.errores_carrusel)
        solo_facebook = self.formulario(archivos=[subida('a.jpg', FEED), subida('b.jpg', CUADRADA)], cuentas=[self.fb.pk])
        self.assertTrue(solo_facebook.is_valid(), solo_facebook.errors)

    def test_un_orden_que_no_corresponde_se_rechaza(self):
        for orden in ('n0,n0', 'n0,n5', 'm999,n0', 'x,n1'):
            form = self.formulario(archivos=[subida('a.jpg'), subida('b.jpg')], orden_medios=orden)
            self.assertFalse(form.is_valid(), orden)
            self.assertIn('El orden de las imágenes no es válido: vuelve a abrir la pieza y elígelas de nuevo.',
                          form.errores_carrusel)

    def test_editar_quita_reordena_y_agrega_y_borra_el_archivo_quitado(self):
        pieza = self.pieza(self.ig, self.fb, estado='programada')
        destino = self.destino(pieza, 'instagram')
        destino.id_contenedor = 'CAR-VIEJO'
        destino.save()
        a, b, c, d = self.medios(pieza)
        quitado = b.imagen.name
        form = self.formulario(pieza=pieza, archivos=[subida('nueva.jpg')], orden_medios=f'm{d.pk},m{a.pk},n0,m{c.pk}',
                               alt_n0='Nueva')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.carrusel_cambio)
        with self.captureOnCommitCallbacks(execute=True):
            planificador.guardar(form, self.dueno, pieza)
        medios = self.medios(pieza)
        self.assertEqual([m.pk for m in medios][:2], [d.pk, a.pk])
        self.assertEqual(medios[3].pk, c.pk)
        self.assertEqual(medios[2].texto_alternativo, 'Nueva')
        self.assertFalse(MedioPublicacion.objects.get(pk=b.pk).status)
        self.assertEqual(MedioPublicacion.objects.get(pk=b.pk).imagen.name or '', '')
        self.assertFalse(os.path.exists(os.path.join(MEDIOS, quitado)))
        pieza = self.recargar(pieza)
        self.assertEqual((pieza.estado, pieza.huella_aprobada), ('borrador', ''))
        self.assertEqual(self.destino(pieza, 'instagram').id_contenedor, '')

    def test_cambiar_solo_el_texto_alternativo_conserva_el_contenedor(self):
        pieza = self.pieza(self.ig, estado='programada', texto='Cuatro sabores')
        destino = self.destino(pieza)
        destino.id_contenedor = 'CAR-1'
        destino.save()
        orden = ','.join(f'm{m.pk}' for m in self.medios(pieza))
        form = self.formulario(pieza=pieza, orden_medios=orden, cuentas=[self.ig.pk],
                               **{f'alt_m{self.medios(pieza)[0].pk}': 'Portada'})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.carrusel_cambio)
        planificador.guardar(form, self.dueno, pieza)
        self.assertEqual(self.destino(pieza).id_contenedor, 'CAR-1')
        self.assertEqual(self.medios(pieza)[0].texto_alternativo, 'Portada')

    def test_dejar_de_ser_carrusel_quita_las_imagenes(self):
        pieza = self.pieza(self.fb)
        nombres = [m.imagen.name for m in self.medios(pieza)]
        form = self.formulario(pieza=pieza, tipo='publicacion', cuentas=[self.fb.pk])
        self.assertTrue(form.is_valid(), form.errors)
        with self.captureOnCommitCallbacks(execute=True):
            planificador.guardar(form, self.dueno, pieza)
        self.assertEqual(self.medios(pieza), [])
        self.assertFalse(any(os.path.exists(os.path.join(MEDIOS, n)) for n in nombres))

    def test_un_carrusel_no_va_a_una_red_que_no_lo_admite(self):
        with mock.patch.object(planificador, 'REDES_CARRUSEL', ('facebook',)):
            form = self.formulario(archivos=[subida('a.jpg'), subida('b.jpg')])
            self.assertFalse(form.is_valid())
            self.assertIn('El carrusel solo sale en Instagram, Facebook y TikTok: quita Instagram.', form.errors['cuentas'])


class RevisionTest(Base):
    def puntos(self, pieza):
        return planificador.revision(pieza, planificador.destinos_de(pieza), ahora=AHORA)

    def test_revision_de_un_carrusel_valido(self):
        pieza = self.pieza(self.ig, self.fb)
        puntos = self.puntos(pieza)
        self.assertEqual(planificador.bloqueantes(puntos), [])
        textos = [t for _n, t in puntos]
        self.assertIn('4 imágenes, en el orden de la vista previa; la primera es la portada', textos)
        self.assertIn('Todas las imágenes tienen la misma proporción (1080 × 1350)', textos)
        self.assertIn('Texto: 27 de 2.200 caracteres', textos)

    def test_lo_que_impide_aprobar(self):
        una = self.pieza(self.ig, medidas=(FEED,))
        self.assertIn('Un carrusel lleva de 2 a 10 imágenes: tiene 1.', planificador.bloqueantes(self.puntos(una)))
        mezcla = self.pieza(self.ig, medidas=(FEED, CUADRADA, FEED))
        self.assertTrue(any('Instagram recorta todas a la proporción de la primera' in t
                            for t in planificador.bloqueantes(self.puntos(mezcla))))
        vertical = self.pieza(self.ig, medidas=(VERTICAL, VERTICAL))
        self.assertTrue(any('El feed de Instagram acepta de 4:5 a 1.91:1: la 1 mide 1080 × 1920' in t
                            for t in planificador.bloqueantes(self.puntos(vertical))))
        largo = self.pieza(self.ig, texto='#a ' * 31)
        self.assertIn('31 hashtags: Instagram acepta hasta 30', planificador.bloqueantes(self.puntos(largo)))
        with self.assertRaises(planificador.CambioNoPermitido):
            planificador.aprobar(self.dueno, una.pk, ahora=AHORA)

    def test_solo_facebook_con_proporciones_distintas_avisa_sin_bloquear(self):
        pieza = self.pieza(self.fb, medidas=(FEED, CUADRADA))
        puntos = self.puntos(pieza)
        self.assertEqual(planificador.bloqueantes(puntos), [])
        self.assertTrue(any(n == 'aviso' and 'Facebook las muestra con tamaños distintos' in t for n, t in puntos))

    def test_una_red_que_no_admite_carrusel_bloquea(self):
        pieza = self.pieza(self.ig)
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.fb, red='linkedin')
        self.assertIn('El carrusel solo sale en Instagram, Facebook y TikTok: quita LinkedIn.',
                      planificador.bloqueantes(self.puntos(pieza)))

    def test_esto_es_lo_que_pasara(self):
        pieza = self.pieza(self.ig, self.fb, enlace='https://cafe.ejemplo/temporada')
        lineas = planificador.que_pasara(pieza, planificador.destinos_de(pieza))
        self.assertEqual(lineas[0], 'Facebook (Café Aurora): sale una publicación con 4 fotos en este orden y el texto, '
                                    'con el enlace al final.')
        self.assertEqual(lineas[1], 'Instagram (Café Aurora IG): sale un carrusel con 4 imágenes en este orden y el '
                                    'texto. Cuenta como una publicación en el cupo diario de Instagram.')
        self.assertIn('si Meta falla, se reintenta hasta 3 horas después y nunca sale tarde', lineas[2])
        with translation.override('en'):
            ingles = planificador.que_pasara(pieza, planificador.destinos_de(pieza))
        self.assertIn('if Meta fails, it is retried for up to 3 hours afterwards and never goes out late.', ingles[2])
        self.assertEqual(planificador.que_pasara(PublicacionProgramada(tipo='publicacion'), []), [])

    def test_la_huella_cambia_con_el_orden_y_no_cambia_la_de_las_demas_piezas(self):
        pieza = self.pieza(self.ig)
        antes = planificador.huella(pieza)
        a, b = self.medios(pieza)[:2]
        MedioPublicacion.objects.filter(pk=a.pk).update(orden=1)
        MedioPublicacion.objects.filter(pk=b.pk).update(orden=0)
        self.assertNotEqual(planificador.huella(self.recargar(pieza)), antes)
        feed = PublicacionProgramada(tipo='publicacion', texto='x', programada_para=AHORA)
        import hashlib
        import json
        esperado = hashlib.sha256(json.dumps(['publicacion', 'x', '', '', [], AHORA.strftime(planificador.FORMATO_FECHA)],
                                             ensure_ascii=False).encode('utf-8')).hexdigest()
        self.assertEqual(planificador.huella(feed, []), esperado)


class PantallaTest(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        for usuario in (cls.dueno, cls.asesor, cls.ajeno):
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
        datos = {'action': 'guardar', 'titulo': 'Carrusel de temporada', 'texto': 'Cuatro sabores', 'tipo': 'carrusel',
                 'cuentas': [self.ig.pk, self.fb.pk],
                 'programada_para': (datetime.now() + timedelta(days=1)).strftime(planificador.FORMATO_FECHA)}
        datos.update(cambios)
        return datos

    def test_el_modal_ofrece_el_carrusel_con_su_lista_ordenable(self):
        html = self.entrar().get(URL, {'nueva': '1'}).content.decode()
        self.assertIn('id="pl-tipo-carrusel" value="carrusel" data-pl-tipo-nombre="Carrusel">', html)
        self.assertIn('data-pl-carrusel data-pl-maximo="10" hidden', html)
        self.assertIn('name="imagenes" type="file" accept=".jpg,.jpeg,.png" multiple', html)
        self.assertIn('name="orden_medios" id="pl-orden-medios"', html)
        self.assertIn(planificador.TEXTO_REDES_CARRUSEL, html)
        self.assertIn('data-pl-admite-carrusel="1"', html)
        self.assertIn('Carrusel: de 2 a 10 imágenes con el texto, en Instagram, Facebook y TikTok.', html)

    def test_guardar_un_carrusel_y_verlo_en_el_panel_con_la_revision(self):
        cliente = self.entrar()
        respuesta = cliente.post(URL, {**self.datos(), 'imagenes': [subida(f'{i}.jpg') for i in range(4)]})
        self.assertEqual(respuesta.status_code, 302, respuesta.content[:400])
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual((pieza.tipo, pieza.estado, len(self.medios(pieza))), ('carrusel', 'borrador', 4))
        html = cliente.get(URL, {'pieza': pieza.pk}).content.decode()
        self.assertEqual(html.count('class="carousel-item'), 4)
        for esperado in (f'id="pl-carrusel-{pieza.pk}"', 'data-bs-slide="next"', '1 / 4', 'Ver la imagen 4 de 4',
                         'Revisión antes de publicar', 'Esto es lo que pasará al aprobar',
                         'sale un carrusel con 4 imágenes en este orden', 'Nada sale hasta que la apruebes.',
                         'value="aprobar"', 'Borrador · espera aprobación'):
            self.assertIn(esperado, html)
        editar = cliente.get(URL, {'pieza': pieza.pk, 'editar': pieza.pk}).content.decode()
        self.assertIn('id="pl-tipo-carrusel" value="carrusel" data-pl-tipo-nombre="Carrusel" checked>', editar)
        self.assertEqual(editar.count('class="pl-carrusel-item"'), 4)
        self.assertIn('data-pl-mover="-1" aria-label="Mover la imagen 1 antes" disabled', editar)
        self.assertIn('aria-label="Quitar la imagen 4"', editar)
        self.assertIn(f'value="{",".join("m%d" % m.pk for m in self.medios(pieza))}"', editar)
        self.assertFalse(self.graph.called)

    def test_un_carrusel_con_errores_vuelve_al_modal_con_el_detalle(self):
        respuesta = self.entrar().post(URL, {**self.datos(), 'imagenes': [subida('sola.jpg')]})
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertIn('Un carrusel lleva de 2 a 10 imágenes: tiene 1.', html)
        self.assertIn('Revisa las imágenes del carrusel.', html)
        self.assertIn('Las imágenes nuevas que elegiste no se conservaron', html)
        self.assertIn('pl-carrusel pl-con-error', html)
        self.assertEqual(PublicacionProgramada.objects.count(), 0)

    def test_alcance_nada_sale_sin_aprobacion_y_el_asesor_no_aprueba(self):
        pieza = self.pieza(self.ig, self.fb, creador=self.asesor)
        ajena = self.pieza(self.ig_ajena, creador=self.ajeno)
        cliente = self.entrar(self.asesor)
        html = cliente.get(URL, {'pieza': pieza.pk}).content.decode()
        self.assertNotIn('value="aprobar"', html)
        self.assertEqual(cliente.post(URL, {'action': 'aprobar', 'pieza': pieza.pk}).status_code, 403)
        self.assertEqual(self.recargar(pieza).estado, 'borrador')
        ig, fb = Graph(), Graph()
        pp.publicar_pendientes(ahora=datetime.now() + timedelta(hours=4), servicios={'instagram': ig, 'facebook': fb},
                               pausa=lambda _s: None)
        self.assertEqual((ig.llamadas, fb.llamadas), ([], []))
        dueno = self.entrar()
        self.assertNotIn(f'id="pl-carrusel-{ajena.pk}"', dueno.get(URL, {'pieza': ajena.pk}).content.decode())
        self.assertEqual(dueno.get(URL, {'pieza': ajena.pk, 'editar': ajena.pk}).content.decode().count('pl-carrusel-item'), 0)
        dueno.post(URL, {'action': 'aprobar', 'pieza': ajena.pk})
        self.assertEqual(self.recargar(ajena).estado, 'borrador')
        self.assertEqual(dueno.post(URL, {'action': 'aprobar', 'pieza': pieza.pk}).status_code, 302)
        self.assertEqual(self.recargar(pieza).estado, 'programada')

    def test_editar_una_pieza_ajena_no_toca_sus_imagenes(self):
        ajena = self.pieza(self.ig_ajena, creador=self.ajeno)
        orden = ','.join(f'm{m.pk}' for m in self.medios(ajena))
        respuesta = self.entrar().post(URL, {**self.datos(cuentas=[self.ig.pk]), 'pieza': ajena.pk, 'orden_medios': orden})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(self.medios(ajena)), 4)
        self.assertEqual(self.recargar(ajena).titulo, 'Carrusel de temporada')
        self.assertEqual(PublicacionProgramada.objects.count(), 1)

    def test_el_tablero_filtra_por_carrusel_y_muestra_la_portada(self):
        carrusel = self.pieza(self.ig)
        feed = PublicacionProgramada.objects.create(titulo='Feed', texto='x', tipo='publicacion', usuario_creacion=self.dueno,
                                                    programada_para=datetime.now() + timedelta(hours=3))
        DestinoPublicacion.objects.create(publicacion=feed, sesion=self.fb, red='facebook')
        cliente = self.entrar()
        html = cliente.get(URL, {'pestana': 'tablero', 'tipo': 'carrusel'}).content.decode()
        self.assertIn('<option value="carrusel" selected>Carrusel</option>', html)
        self.assertIn(f'pieza={carrusel.pk}#pl-detalle', html)
        self.assertNotIn(f'pieza={feed.pk}#pl-detalle', html)
        self.assertIn(self.medios(carrusel)[0].imagen.url, html)
        self.assertIn('fa fa-clone', html)

    def test_el_tablero_no_hace_una_consulta_por_carrusel(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def contar():
            cliente = self.entrar()
            cliente.get(URL, {'pestana': 'tablero'})
            with CaptureQueriesContext(connection) as consultas:
                self.assertEqual(cliente.get(URL, {'pestana': 'tablero'}).status_code, 200)
            return len(consultas)

        for _vez in range(2):
            self.pieza(self.ig, self.fb)
        pocas = contar()
        for _vez in range(3):
            self.pieza(self.ig, self.fb)
        self.assertEqual(contar(), pocas)

    def test_plantillas_css_y_js_sin_comentarios_ni_estilos_ni_outline(self):
        rutas = ['templates/whatsapp/planificador/_form.html', 'templates/whatsapp/planificador/_panel.html',
                 'templates/whatsapp/planificador/_revision.html', 'templates/whatsapp/planificador/_chip.html',
                 'templates/whatsapp/planificador/planificador.html', 'static/css/whatsapp/planificador.css',
                 'static/js/whatsapp/planificador.js']
        for ruta in rutas:
            with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
                texto = archivo.read()
            for prohibido in ('btn-outline', '<style', '{#', '<!--', '/*', '00cdff', 'btn-info', '{% static'):
                self.assertNotIn(prohibido, texto, f'{prohibido} en {ruta}')
            self.assertIsNone(re.search(r'\b(vos|podés|tenés|elegí|subí|arrastrá|quitá)\b', texto), ruta)
        with open(os.path.join(RAIZ, 'templates/whatsapp/planificador/planificador.html'), encoding='utf-8') as archivo:
            plantilla = archivo.read()
        self.assertRegex(plantilla, r'/static/css/whatsapp/planificador\.css\?v\d+\.\d+')
        self.assertRegex(plantilla, r'/static/js/whatsapp/planificador\.js\?v\d+\.\d+')


class PublicarInstagramTest(Base):
    def lista(self, *sesiones, minutos=1, **extra):
        return self.pieza(*(sesiones or (self.ig,)), estado='programada', cuando=AHORA - timedelta(minutes=minutos), **extra)

    def test_crea_los_hijos_y_el_carrusel_y_publica_una_sola_vez(self):
        pieza = self.lista(enlace='https://cafe.ejemplo')
        ig = Graph()
        self.assertEqual(self.correr(graph_ig=ig)['publicadas'], 1)
        llamada = ig.de('crear_contenedor_carrusel')[0]
        urls = [f'https://fastchat.ejemplo{m.imagen.url}' for m in self.medios(pieza)]
        self.assertEqual(llamada[2:], (urls, 'Cuatro sabores de temporada'))
        self.assertEqual(ig.de('publicar_contenedor')[0][2], 'CAR1')
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_contenedor, destino.id_externo, destino.enlace_publicado),
                         ('publicada', 'CAR1', '1790001', 'https://www.instagram.com/p/CARRUSEL1/'))
        self.assertEqual(self.recargar(pieza).estado, 'publicada')
        otra = Graph()
        self.correr(graph_ig=otra, ahora=AHORA + timedelta(minutes=5))
        self.assertEqual(otra.llamadas, [])
        self.assertNotIn('crear_contenedor', ig.nombres())

    def test_si_falla_un_hijo_se_reintenta_sin_crear_ni_publicar(self):
        pieza = self.lista()
        ig = Graph(crear_contenedor_carrusel=fallo(2, 500, 'Service temporarily unavailable', fase='hijos', creation_id=None))
        self.assertEqual(self.correr(graph_ig=ig)['reintentos'], 1)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.intentos, destino.id_contenedor), ('pendiente', 1, ''))
        self.assertNotIn('publicar_contenedor', ig.nombres())
        sin_respuesta = Graph(crear_contenedor_carrusel={**SIN_RESPUESTA, 'creation_id': None, 'fase': 'hijos'})
        self.correr(graph_ig=sin_respuesta, ahora=AHORA + timedelta(minutes=6))
        self.assertEqual(self.destino(pieza).estado, 'pendiente')

    def test_error_de_permiso_dice_que_falta_activar_en_meta(self):
        pieza = self.lista()
        ig = Graph(crear_contenedor_carrusel=fallo(10, 403, 'Application does not have permission', creation_id=None))
        with mock.patch('whatsapp.permisos_cuenta.permisos_para', return_value=(['instagram_content_publish'], True)) as permisos:
            self.assertEqual(self.correr(graph_ig=ig)['errores'], 1)
        self.assertEqual(permisos.call_args.args[1], 'publicar')
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.error_codigo), ('error', 'permiso'))
        self.assertIn('Falta activar en Meta', destino.error_detalle)
        self.assertIn('instagram_content_publish', destino.error_detalle)
        self.assertNotIn(TOKEN_IG, destino.error_detalle)

    def test_formato_rechazado_es_error_inmediato(self):
        pieza = self.lista()
        ig = Graph(crear_contenedor_carrusel=fallo(36003, 400, 'The aspect ratio is not supported', creation_id=None))
        self.correr(graph_ig=ig)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.error_codigo), ('error', 'formato'))
        self.assertEqual(self.recargar(pieza).estado, 'error')

    def test_sin_respuesta_al_publicar_concilia_por_el_texto_y_no_publica_dos_veces(self):
        pieza = self.lista()
        ig = Graph(publicar_contenedor=SIN_RESPUESTA,
                   estado_contenedor=[ok(status_code='FINISHED'), ok(status_code='PUBLISHED')],
                   listar_publicaciones=ok(publicaciones=[{'id': '1795', 'caption': 'Cuatro sabores  de temporada',
                                                           'timestamp': '2026-11-29T15:00:00+0000',
                                                           'permalink': 'https://www.instagram.com/p/X/'}]))
        self.correr(graph_ig=ig)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo), ('publicada', '1795'))
        self.assertEqual(len(ig.de('publicar_contenedor')), 1)
        self.assertEqual(len(ig.de('crear_contenedor_carrusel')), 1)

    def test_un_carrusel_que_perdio_imagenes_no_sale(self):
        pieza = self.lista()
        MedioPublicacion.objects.filter(publicacion=pieza).exclude(pk=self.medios(pieza)[0].pk).update(status=False)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(huella_aprobada=planificador.huella(self.recargar(pieza)))
        ig = Graph()
        self.correr(graph_ig=ig)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.error_codigo), ('error', 'sin_imagen'))
        self.assertIn('Un carrusel lleva de 2 a 10 imágenes', destino.error_detalle)
        self.assertNotIn('crear_contenedor_carrusel', ig.nombres())

    def test_editado_tras_aprobarse_vuelve_a_borrador_sin_publicar(self):
        pieza = self.lista()
        a, b = self.medios(pieza)[:2]
        MedioPublicacion.objects.filter(pk=a.pk).update(orden=1)
        MedioPublicacion.objects.filter(pk=b.pk).update(orden=0)
        ig = Graph()
        self.correr(graph_ig=ig)
        self.assertEqual(ig.llamadas, [])
        self.assertEqual(self.recargar(pieza).estado, 'borrador')

    def test_una_red_que_no_admite_carrusel_da_error_sin_llamar_a_meta(self):
        pieza = self.lista()
        with mock.patch.object(planificador, 'REDES_CARRUSEL', ('facebook',)):
            ig = Graph()
            self.correr(graph_ig=ig)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.error_codigo, destino.error_detalle),
                         ('error', 'tipo', 'El carrusel solo sale en Instagram, Facebook y TikTok.'))
        self.assertEqual([n for n in ig.nombres() if n != 'cupo_publicacion'], [])


class PublicarFacebookTest(Base):
    def lista(self, *sesiones, **extra):
        return self.pieza(*(sesiones or (self.fb,)), estado='programada', cuando=AHORA - timedelta(minutes=1), **extra)

    def test_sube_las_fotos_y_publica_una_entrada_con_el_enlace_al_final(self):
        pieza = self.lista(enlace='https://cafe.ejemplo/temporada')
        fb = Graph()
        self.assertEqual(self.correr(graph_fb=fb)['publicadas'], 1)
        _n, _sid, texto, fotos = fb.de('publicar_carrusel')[0]
        self.assertEqual(texto, 'Cuatro sabores de temporada\n\nhttps://cafe.ejemplo/temporada')
        self.assertEqual(fotos, [f'https://fastchat.ejemplo{m.imagen.url}' for m in self.medios(pieza)])
        self.assertNotIn('publicar_post', fb.nombres())
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo, destino.enlace_publicado),
                         ('publicada', '10_99', 'https://www.facebook.com/10_99'))

    def test_si_falla_la_subida_de_una_foto_se_reintenta_sin_revisar(self):
        pieza = self.lista()
        fb = Graph(publicar_carrusel={**SIN_RESPUESTA, 'post_id': None, 'fase': 'fotos'})
        self.assertEqual(self.correr(graph_fb=fb)['reintentos'], 1)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.intentos), ('pendiente', 1))
        segunda = Graph()
        self.correr(graph_fb=segunda, ahora=AHORA + timedelta(minutes=6))
        self.assertEqual(segunda.nombres(), ['listar_publicaciones', 'publicar_carrusel'])
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_sin_respuesta_del_feed_busca_el_post_antes_de_publicar_otra_vez(self):
        pieza = self.lista()
        encontrado = ok(publicaciones=[{'id': '10_77', 'caption': 'Cuatro sabores de temporada',
                                        'timestamp': '2026-11-29T15:00:00+0000', 'permalink': 'https://www.facebook.com/10_77'}])
        fb = Graph(publicar_carrusel={**SIN_RESPUESTA, 'post_id': None}, listar_publicaciones=encontrado)
        self.correr(graph_fb=fb)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo), ('publicada', '10_77'))
        self.assertEqual(len(fb.de('publicar_carrusel')), 1)

    def test_permiso_y_cuenta_sin_conectar(self):
        pieza = self.lista()
        fb = Graph(publicar_carrusel=fallo(200, 403, 'Requires pages_manage_posts permission', post_id=None))
        with mock.patch('whatsapp.permisos_cuenta.permisos_para', return_value=(['pages_manage_posts'], True)):
            self.correr(graph_fb=fb)
        destino = self.destino(pieza)
        self.assertEqual(destino.error_codigo, 'permiso')
        self.assertIn('Falta activar en Meta', destino.error_detalle)
        self.assertIn('pages_manage_posts', destino.error_detalle)
        otra = self.lista()
        SesionWhatsApp.objects.filter(pk=self.fb.pk).update(estado='desconectado')
        nada = Graph()
        self.correr(graph_fb=nada, ahora=AHORA + timedelta(minutes=1))
        self.assertEqual(nada.llamadas, [])
        self.assertEqual(self.destino(otra).error_codigo, 'cuenta_desconectada')

    def test_instagram_y_facebook_en_la_misma_pieza(self):
        pieza = self.lista(self.ig, self.fb)
        ig, fb = Graph(), Graph()
        self.correr(graph_ig=ig, graph_fb=fb)
        self.assertEqual(self.recargar(pieza).estado, 'publicada')
        self.assertEqual((len(ig.de('crear_contenedor_carrusel')), len(fb.de('publicar_carrusel'))), (1, 1))


class MediosTest(Base):
    def test_descartar_borra_los_archivos_del_carrusel(self):
        pieza = self.pieza(self.ig)
        nombres = [m.imagen.name for m in self.medios(pieza)]
        with self.captureOnCommitCallbacks(execute=True):
            planificador.descartar(self.dueno, pieza.pk)
        self.assertFalse(any(os.path.exists(os.path.join(MEDIOS, n)) for n in nombres))
        self.assertEqual(MedioPublicacion.objects.filter(publicacion=pieza).exclude(imagen='').count(), 0)

    def test_limpiar_medios_a_los_30_dias_de_publicado(self):
        vieja = self.pieza(self.ig, estado='programada')
        reciente = self.pieza(self.ig, estado='programada')
        DestinoPublicacion.objects.filter(publicacion=vieja).update(estado='publicada', publicada_en=AHORA - timedelta(days=31))
        DestinoPublicacion.objects.filter(publicacion=reciente).update(estado='publicada', publicada_en=AHORA - timedelta(days=2))
        PublicacionProgramada.objects.filter(pk__in=[vieja.pk, reciente.pk]).update(estado='publicada')
        self.assertEqual(pp.limpiar_medios(ahora=AHORA), 4)
        self.assertEqual(MedioPublicacion.objects.filter(publicacion=vieja).exclude(imagen='').count(), 0)
        self.assertEqual(MedioPublicacion.objects.filter(publicacion=reciente).exclude(imagen='').count(), 4)


class ServiciosGraphTest(Base):
    class Http:
        def __init__(self, datos, estado=200):
            self.status_code, self.datos, self.headers, self.text = estado, datos, {'content-type': 'application/json'}, ''

        def json(self):
            return self.datos

    def test_instagram_crea_un_hijo_por_imagen_y_el_contenedor_carousel(self):
        from meta.instagram import GRAPH_API_BASE, InstagramService
        respuestas = [self.Http({'id': 'H1'}), self.Http({'id': 'H2'}), self.Http({'id': 'H3'}), self.Http({'id': 'CAR'})]
        urls = ['https://fastchat.ejemplo/media/1.jpg', 'https://fastchat.ejemplo/media/2.jpg', 'https://fastchat.ejemplo/media/3.jpg']
        with mock.patch('meta.instagram.requests.request', side_effect=respuestas) as pedido:
            resultado = InstagramService().crear_contenedor_carrusel(self.ig.session_id, urls, 'Hola')
        self.assertEqual((resultado['success'], resultado['creation_id']), (True, 'CAR'))
        llamadas = pedido.call_args_list
        self.assertEqual([c.args for c in llamadas], [('post', f'{GRAPH_API_BASE}/1784{self.ig.pk}/media')] * 4)
        self.assertEqual([c.kwargs['json'] for c in llamadas[:3]],
                         [{'image_url': u, 'is_carousel_item': True} for u in urls])
        self.assertEqual(llamadas[3].kwargs['json'], {'media_type': 'CAROUSEL', 'children': 'H1,H2,H3', 'caption': 'Hola'})

    def test_instagram_corta_si_falla_un_hijo(self):
        from meta.instagram import InstagramService
        respuestas = [self.Http({'id': 'H1'}), self.Http({'error': {'message': 'Invalid image', 'code': 36003}}, 400)]
        with mock.patch('meta.instagram.requests.request', side_effect=respuestas) as pedido:
            resultado = InstagramService().crear_contenedor_carrusel(self.ig.session_id, ['a', 'b', 'c'], 'Hola')
        self.assertEqual(pedido.call_count, 2)
        self.assertEqual((resultado['success'], resultado['creation_id'], resultado['fase']), (False, None, 'hijos'))
        self.assertEqual(pp.clasificar(resultado), ('formato', 36003))
        no_lista = {'success': False, 'status': 400, 'error': {'code': 9007, 'error_subcode': 2207027,
                                                                'message': 'Media ID is not available'}}
        self.assertEqual(pp.clasificar(no_lista), ('transitorio', 9007))
        self.assertFalse(InstagramService().crear_contenedor_carrusel('no-existe', ['a', 'b'])['success'])

    def test_facebook_sube_fotos_sin_publicar_y_publica_con_attached_media(self):
        from meta.instagram import GRAPH_API_BASE, MessengerService
        pagina = f'10{self.fb.pk}'
        respuestas = [self.Http({'id': '501'}), self.Http({'id': '502'}), self.Http({'id': f'{pagina}_900'})]
        with mock.patch('meta.instagram.requests.request', side_effect=respuestas) as pedido:
            resultado = MessengerService().publicar_carrusel(self.fb.session_id, 'Hola', ['u1', 'u2'])
        self.assertEqual((resultado['success'], resultado['post_id']), (True, f'{pagina}_900'))
        llamadas = pedido.call_args_list
        self.assertEqual([c.args for c in llamadas], [('post', f'{GRAPH_API_BASE}/{pagina}/photos')] * 2
                         + [('post', f'{GRAPH_API_BASE}/{pagina}/feed')])
        self.assertEqual([c.kwargs['json'] for c in llamadas[:2]], [{'url': 'u1', 'published': False},
                                                                    {'url': 'u2', 'published': False}])
        self.assertEqual(llamadas[2].kwargs['json'], {'message': 'Hola', 'attached_media': [{'media_fbid': '501'},
                                                                                            {'media_fbid': '502'}]})

    def test_facebook_corta_si_falla_una_foto_y_no_deja_el_token(self):
        import requests
        from meta.instagram import MessengerService
        error = requests.ConnectionError(f'Max retries exceeded with url: /photos?access_token={TOKEN_FB}')
        with mock.patch('meta.instagram.requests.request', side_effect=error) as pedido:
            resultado = MessengerService().publicar_carrusel(self.fb.session_id, 'Hola', ['u1', 'u2'])
        self.assertEqual(pedido.call_count, 1)
        self.assertEqual((resultado['success'], resultado['post_id'], resultado['fase']), (False, None, 'fotos'))
        self.assertNotIn(TOKEN_FB, str(resultado))
        self.assertEqual(pp.clasificar(resultado)[0], 'desconocido')
