"""Pruebas del planificador de contenido (lote 1): migración 0075, alcance y aprobación por rol, pantallas (permiso,
CSRF, validación de archivos), tarea de publicación con Graph simulado (idempotencia, contenedor de Instagram,
tolerancia, reintentos, cupo, tokens fuera de logs) y borrado de medios. Base SQLite en memoria y nunca red real:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador
"""
import io
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta
from unittest import mock

import django
import django.core.exceptions

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.db import IntegrityError, connection, transaction  # noqa: E402
from django.db.migrations.autodetector import MigrationAutodetector  # noqa: E402
from django.db.migrations.loader import MigrationLoader  # noqa: E402
from django.db.migrations.recorder import MigrationRecorder  # noqa: E402
from django.db.migrations.state import ProjectState  # noqa: E402
from django.test import Client, TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import planificador, planificador_publicar as pp, semaforo_publicaciones  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion, PerfilSesionWhatsApp,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)

_entorno = {}
AHORA = datetime(2026, 11, 27, 10, 0, 0)
TOKEN_IG = 'EAATOKENSECRETOIG123'
TOKEN_FB = 'EAATOKENSECRETOFB456'
MEDIOS = tempfile.mkdtemp(prefix='planificador_pruebas_')
URL = '/publicaciones/planificador/'


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def imagen_bytes(ancho=1080, alto=1350, formato='JPEG'):
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), (120, 60, 30)).save(salida, formato)
    return salida.getvalue()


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

    def publicar_post(self, sid, mensaje, foto_url=None, link=None):
        return self._r('publicar_post', sid, mensaje, foto_url, link)

    def crear_contenedor(self, sid, url, caption=''):
        return self._r('crear_contenedor', sid, url, caption)

    def estado_contenedor(self, sid, creation_id):
        return self._r('estado_contenedor', sid, creation_id,
                       defecto={'success': True, 'status': 200, 'status_code': 'FINISHED'})

    def publicar_contenedor(self, sid, creation_id):
        return self._r('publicar_contenedor', sid, creation_id)

    def enlace_media(self, sid, media_id):
        return self._r('enlace_media', sid, media_id, defecto='https://www.instagram.com/p/ABC/')

    def cupo_publicacion(self, sid):
        return self._r('cupo_publicacion', sid, defecto={'success': True, 'status': 200, 'usadas': 3, 'total': 50})

    def listar_publicaciones(self, sid, limite=25):
        return self._r('listar_publicaciones', sid, limite, defecto={'success': True, 'status': 200, 'publicaciones': []})


def ok(**datos):
    return {'success': True, 'status': 200, 'error': None, **datos}


def fallo(codigo=None, status=400, mensaje='Error de Meta', **extra):
    return {'success': False, 'status': status, 'error': {'message': mensaje, 'code': codigo, **extra}}


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo')
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.supervisor = Usuario.objects.create(username='supervisor', email='sup@ejemplo.com', is_staff=True)
        cls.asesor = Usuario.objects.create(username='asesor', email='asesor@ejemplo.com', is_staff=True)
        cls.ajeno = Usuario.objects.create(username='ajeno', email='ajeno@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('Café Aurora IG', 'instagram', cls.dueno)
        cls.fb = cls.sesion('Café Aurora', 'messenger', cls.dueno)
        cls.otra = cls.sesion('Otra marca', 'instagram', cls.ajeno)
        PerfilSesionWhatsApp.objects.create(sesion=cls.ig, usuario=cls.supervisor, rol='supervisor')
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

    def pieza(self, *sesiones, estado='borrador', cuando=None, texto='Brunch de sábado #CaféAurora', imagen=(1080, 1350),
              tipo='publicacion', creador=None):
        pieza = PublicacionProgramada(titulo='Brunch', texto=texto, tipo=tipo, programada_para=cuando or AHORA + timedelta(hours=2),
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


class MigracionTest(Base):
    def test_0075_aplicada_y_sin_cambios_pendientes_en_los_modelos(self):
        self.assertIn(('whatsapp', '0075_planificador_contenido'), MigrationRecorder(connection).applied_migrations())
        with connection.cursor() as cursor:
            tablas = set(connection.introspection.table_names(cursor))
        self.assertTrue({'whatsapp_plancontenido', 'whatsapp_plancontenido_cuentas', 'whatsapp_publicacionprogramada',
                         'whatsapp_destinopublicacion'} <= tablas)
        cargador = MigrationLoader(None, ignore_no_migrations=True)
        for app in ('whatsapp', 'crm'):
            cambios = MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(django.apps.apps)).changes(
                graph=cargador.graph, trim_to_apps={app})
            self.assertEqual(cambios, {}, f'La migración de {app} no coincide con los modelos')

    def test_restricciones_de_la_base(self):
        pieza = self.pieza(self.ig)
        with self.assertRaises(IntegrityError), transaction.atomic():
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.ig, red='instagram')
        DestinoPublicacion.objects.filter(publicacion=pieza).update(status=False)
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.ig, red='instagram', id_externo='1789')
        otra = self.pieza(self.fb)
        DestinoPublicacion.objects.filter(publicacion=otra).update(id_externo='')
        with self.assertRaises(IntegrityError), transaction.atomic():
            DestinoPublicacion.objects.create(publicacion=otra, sesion=self.ig, red='instagram', id_externo='1789')

    def test_imagenes_demasiado_grandes_y_saltos_de_linea(self):
        from PIL import Image
        salida = io.BytesIO()
        Image.new('1', (7000, 7000)).save(salida, 'PNG')
        with self.assertRaisesMessage(django.core.exceptions.ValidationError, 'megapíxeles'):
            planificador.convertir_jpeg(salida)
        form = planificador.PiezaForm({'titulo': 'x', 'texto': 'uno\r\ndos', 'tipo': 'publicacion', 'cuentas': [self.fb.pk],
                                       'programada_para': (AHORA + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')},
                                      usuario=self.dueno, ahora=AHORA)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['texto'], 'uno\ndos')

    def test_tonos_iguales_a_los_del_agente(self):
        from crm.models import AgentesIA
        from whatsapp.models import TONOS_CONTENIDO
        self.assertEqual(TONOS_CONTENIDO, AgentesIA.TONO_CHOICES)


class AlcanceYAprobacionTest(Base):
    def test_cada_usuario_ve_solo_las_piezas_de_sus_cuentas(self):
        propia, mixta, ajena = self.pieza(self.ig), self.pieza(self.ig, self.otra), self.pieza(self.otra, creador=self.ajeno)
        self.assertEqual(set(planificador.piezas_visibles(self.dueno)), {propia})
        self.assertEqual(set(planificador.piezas_visibles(self.asesor)), {propia})
        self.assertEqual(set(planificador.piezas_visibles(self.ajeno)), {ajena})
        self.assertIsNone(planificador.buscar(self.dueno, ajena.pk))
        self.assertIsNone(planificador.buscar(self.dueno, mixta.pk))
        self.assertIsNone(planificador.buscar(self.dueno, 'x1'))
        PublicacionProgramada.objects.filter(pk=propia.pk).update(status=False)
        self.assertIsNone(planificador.buscar(self.dueno, propia.pk))

    def test_cuentas_destino_solo_instagram_y_facebook_visibles(self):
        SesionWhatsApp.objects.create(nombre='WA', proveedor='baileys', estado='conectado', usuario=self.dueno, session_id='wa-1')
        self.assertEqual(set(planificador.cuentas_destino(self.dueno)), {self.ig, self.fb})
        self.assertEqual(set(planificador.cuentas_destino(self.asesor)), {self.ig, self.fb})
        self.assertEqual(set(planificador.cuentas_destino(self.ajeno)), {self.otra})

    def test_aprueba_el_dueno_o_el_supervisor_de_cada_cuenta(self):
        solo_ig, ambas = self.pieza(self.ig), self.pieza(self.ig, self.fb)
        self.assertTrue(planificador.puede_aprobar(self.dueno, ambas))
        self.assertTrue(planificador.puede_aprobar(self.supervisor, solo_ig))
        self.assertFalse(planificador.puede_aprobar(self.supervisor, ambas))
        self.assertFalse(planificador.puede_aprobar(self.asesor, solo_ig))
        with self.assertRaisesMessage(planificador.CambioNoPermitido, 'dueño o un supervisor'):
            planificador.aprobar(self.asesor, solo_ig.pk, AHORA)
        planificador.aprobar(self.supervisor, solo_ig.pk, AHORA)
        aprobada = self.recargar(solo_ig)
        self.assertEqual((aprobada.estado, aprobada.aprobada_por_id), ('programada', self.supervisor.pk))
        self.assertEqual(aprobada.huella_aprobada, planificador.huella(aprobada))
        with self.assertRaisesMessage(planificador.CambioNoPermitido, planificador.NO_ENCONTRADA):
            planificador.aprobar(self.ajeno, ambas.pk, AHORA)

    def test_no_se_aprueba_con_la_revision_en_rojo(self):
        sin_imagen = self.pieza(self.ig, imagen=None)
        vertical = self.pieza(self.ig, imagen=(1080, 1920))
        pasada = self.pieza(self.fb, cuando=AHORA - timedelta(minutes=5))
        largo = self.pieza(self.ig, texto='#a ' * 31)
        for pieza, texto in ((sin_imagen, 'necesita una imagen'), (vertical, '4:5 a 1.91:1'), (pasada, 'La hora ya pasó'),
                             (largo, '31 hashtags')):
            with self.assertRaisesMessage(planificador.CambioNoPermitido, 'corrige lo marcado en rojo'):
                planificador.aprobar(self.dueno, pieza.pk, AHORA)
            puntos = planificador.bloqueantes(planificador.revision(pieza, planificador.destinos_de(pieza), ahora=AHORA))
            self.assertTrue(any(texto in punto for punto in puntos), texto)
        facebook_sin_imagen = self.pieza(self.fb, imagen=None)
        planificador.aprobar(self.dueno, facebook_sin_imagen.pk, AHORA)

    def test_editar_una_aprobada_la_devuelve_a_borrador(self):
        pieza = self.pieza(self.ig, estado='programada')
        form = planificador.PiezaForm({'titulo': 'Brunch', 'texto': 'Otro texto', 'tipo': 'publicacion', 'cuentas': [self.ig.pk, self.fb.pk],
                                       'programada_para': (AHORA + timedelta(hours=5)).strftime('%Y-%m-%dT%H:%M')},
                                      usuario=self.dueno, pieza=pieza, ahora=AHORA)
        self.assertTrue(form.is_valid(), form.errors)
        planificador.guardar(form, self.dueno, pieza)
        editada = self.recargar(pieza)
        self.assertEqual((editada.estado, editada.huella_aprobada, editada.aprobada_por_id), ('borrador', '', None))
        self.assertEqual({d.sesion_id for d in planificador.destinos_de(editada)}, {self.ig.pk, self.fb.pk})

    def test_un_asesor_no_anula_lo_aprobado_y_solo_toca_sus_borradores(self):
        propio, ajeno = self.pieza(self.ig, creador=self.asesor), self.pieza(self.ig)
        programada = self.pieza(self.ig, estado='programada')
        for funcion in (planificador.descartar, planificador.volver_a_borrador):
            with self.assertRaisesMessage(planificador.SinPermiso, 'solo la cambia el dueño o un supervisor'):
                funcion(self.asesor, programada.pk)
        with self.assertRaises(planificador.SinPermiso):
            planificador.descartar(self.asesor, ajeno.pk)
        planificador.descartar(self.asesor, propio.pk)
        self.assertFalse(self.recargar(propio).status)
        self.assertEqual(self.recargar(programada).estado, 'programada')
        planificador.volver_a_borrador(self.supervisor, programada.pk)
        self.assertEqual(self.recargar(programada).estado, 'borrador')
        aprobada = self.pieza(self.ig, estado='programada')
        form = planificador.PiezaForm({'titulo': 'x', 'texto': 'Otro', 'tipo': 'publicacion', 'cuentas': [self.ig.pk],
                                       'programada_para': (AHORA + timedelta(hours=5)).strftime('%Y-%m-%dT%H:%M')},
                                      usuario=self.asesor, pieza=aprobada, ahora=AHORA)
        self.assertTrue(form.is_valid(), form.errors)
        with self.assertRaises(planificador.SinPermiso):
            planificador.guardar(form, self.asesor, aprobada)
        self.assertEqual(self.recargar(aprobada).estado, 'programada')
        planificador.descartar(self.dueno, aprobada.pk)
        self.assertFalse(self.recargar(aprobada).status)

    def test_reintentar_solo_dentro_de_la_tolerancia_y_con_rol(self):
        pieza = self.pieza(self.ig, self.fb, estado='programada', cuando=AHORA - timedelta(minutes=30))
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='error')
        DestinoPublicacion.objects.filter(publicacion=pieza, red='instagram').update(estado='error', id_contenedor='c-1')
        DestinoPublicacion.objects.filter(publicacion=pieza, red='facebook').update(estado='publicada', id_externo='p_1')
        with self.assertRaises(planificador.CambioNoPermitido):
            planificador.reintentar(self.asesor, pieza.pk, AHORA)
        planificador.reintentar(self.dueno, pieza.pk, AHORA)
        self.assertEqual(self.recargar(pieza).estado, 'publicando')
        destino = self.destino(pieza, 'instagram')
        self.assertEqual((destino.estado, destino.id_contenedor), ('pendiente', 'c-1'))
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='error')
        with self.assertRaisesMessage(planificador.CambioNoPermitido, 'tolerancia'):
            planificador.reintentar(self.dueno, pieza.pk, AHORA + timedelta(hours=3))


class SemaforoTest(Base):
    def test_colores_y_frases(self):
        pieza = self.pieza(self.ig, self.fb)
        destinos = planificador.destinos_de(pieza)
        self.assertEqual(semaforo_publicaciones.evaluar(pieza, destinos, AHORA).color, 'gris')
        pieza.estado = 'programada'
        self.assertEqual(semaforo_publicaciones.evaluar(pieza, destinos, AHORA).color, 'verde')
        destinos[0].error_codigo = 'cuenta_desconectada'
        semaforo = semaforo_publicaciones.evaluar(pieza, destinos, AHORA)
        self.assertEqual((semaforo.color, semaforo.url), ('amarillo', '/whatsapp/sesiones/'))
        pieza.estado, destinos[0].error_codigo = 'publicando', 'transitorio'
        destinos[0].intentos, destinos[0].proximo_intento = 1, AHORA + timedelta(minutes=5)
        self.assertEqual(semaforo_publicaciones.evaluar(pieza, destinos, AHORA).frase, 'Intento 2 de 3 a las 10:05')
        pieza.estado, pieza.motivo_error = 'error', 'Instagram rechazó la imagen. En Facebook sí salió.'
        destinos[0].estado, destinos[1].estado = 'error', 'publicada'
        semaforo = semaforo_publicaciones.evaluar(pieza, destinos, AHORA)
        self.assertEqual((semaforo.color, semaforo.progreso), ('rojo', 50))


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo')
class PublicarTest(Base):
    def correr(self, graph_ig=None, graph_fb=None, ahora=AHORA):
        return pp.publicar_pendientes(ahora=ahora, servicios={'instagram': graph_ig or Graph(), 'facebook': graph_fb or Graph()},
                                      pausa=lambda _s: None)

    def test_facebook_publica_una_vez_y_guarda_el_id(self):
        pieza = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        fb = Graph(publicar_post=ok(post_id='10_99'))
        resumen = self.correr(graph_fb=fb)
        self.assertEqual(resumen['publicadas'], 1)
        _nombre, sid, mensaje, foto, link = fb.llamadas[0]
        self.assertEqual((sid, mensaje, link), (self.fb.session_id, pieza.texto, None))
        self.assertTrue(re.match(r'^https://fastchat\.ejemplo/media/planificador/u\d+/\d{4}/\d{2}/[0-9a-f]{32}\.jpg$', foto), foto)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo, destino.enlace_publicado),
                         ('publicada', '10_99', 'https://www.facebook.com/10_99'))
        self.assertEqual(self.recargar(pieza).estado, 'publicada')
        segunda = Graph()
        self.correr(graph_fb=segunda)
        self.assertEqual(segunda.llamadas, [])

    def test_borrador_o_futura_no_se_publican(self):
        self.pieza(self.fb, cuando=AHORA - timedelta(minutes=1))
        self.pieza(self.fb, estado='programada', cuando=AHORA + timedelta(minutes=1))
        fb = Graph()
        self.correr(graph_fb=fb)
        self.assertEqual(fb.llamadas, [])

    def test_instagram_en_dos_fases_guarda_el_contenedor(self):
        pieza = self.pieza(self.ig, estado='programada', cuando=AHORA - timedelta(minutes=1))
        ig = Graph(crear_contenedor=ok(creation_id='c-77'), publicar_contenedor=ok(post_id='1789'))
        self.correr(graph_ig=ig)
        self.assertEqual(ig.nombres(), ['cupo_publicacion', 'crear_contenedor', 'estado_contenedor', 'publicar_contenedor', 'enlace_media'])
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_contenedor, destino.id_externo), ('publicada', 'c-77', '1789'))
        self.assertEqual(destino.enlace_publicado, 'https://www.instagram.com/p/ABC/')

    def test_el_contenedor_ya_creado_se_concilia_y_no_se_recrea(self):
        pieza = self.pieza(self.ig, estado='publicando', cuando=AHORA - timedelta(minutes=10))
        DestinoPublicacion.objects.filter(publicacion=pieza).update(estado='publicando', id_contenedor='c-1', ultimo_intento=AHORA - timedelta(minutes=20),
                                                                    bloqueado_hasta=AHORA - timedelta(minutes=10), bloqueado_por='otro:1')
        ig = Graph(publicar_contenedor=ok(post_id='1790'))
        self.correr(graph_ig=ig)
        self.assertNotIn('crear_contenedor', ig.nombres())
        self.assertEqual([l[2] for l in ig.llamadas if l[0] == 'publicar_contenedor'], ['c-1'])
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_contenedor_ya_publicado_se_busca_y_no_se_publica_otra_vez(self):
        pieza = self.pieza(self.ig, estado='publicando', cuando=AHORA - timedelta(minutes=10))
        DestinoPublicacion.objects.filter(publicacion=pieza).update(estado='publicando', id_contenedor='c-2', ultimo_intento=AHORA - timedelta(minutes=12),
                                                                    bloqueado_hasta=AHORA - timedelta(minutes=2))
        hace_rato = (AHORA - timedelta(minutes=11) + timedelta(hours=5)).strftime('%Y-%m-%dT%H:%M:%S+0000')
        ig = Graph(estado_contenedor=ok(status_code='PUBLISHED'),
                   listar_publicaciones=ok(publicaciones=[{'id': '1791', 'caption': pieza.texto, 'timestamp': hace_rato,
                                                           'permalink': 'https://www.instagram.com/p/XYZ/'}]))
        self.correr(graph_ig=ig)
        self.assertNotIn('publicar_contenedor', ig.nombres())
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo), ('publicada', '1791'))

    def test_sin_respuesta_al_publicar_se_concilia_en_vez_de_reintentar(self):
        pieza = self.pieza(self.ig, estado='programada', cuando=AHORA - timedelta(minutes=1))
        ig = Graph(crear_contenedor=ok(creation_id='c-3'), publicar_contenedor={'success': False, 'data': {}, 'error': 'Read timed out'},
                   estado_contenedor=[ok(status_code='FINISHED'), ok(status_code='PUBLISHED')])
        self.correr(graph_ig=ig)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.intentos), ('revisar', 0))
        self.assertEqual(ig.nombres().count('publicar_contenedor'), 1)
        self.assertEqual(self.recargar(pieza).estado, 'error')

    def test_facebook_sin_respuesta_busca_el_post_o_pasa_a_revisar(self):
        pieza = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        fb = Graph(publicar_post={'success': False, 'data': {}, 'error': 'Read timed out'})
        self.correr(graph_fb=fb)
        self.assertEqual(self.destino(pieza).estado, 'revisar')
        self.assertEqual(fb.nombres(), ['publicar_post', 'listar_publicaciones'])
        segunda = Graph()
        self.correr(graph_fb=segunda)
        self.assertEqual(segunda.llamadas, [])

    def test_vencida_no_se_publica_tarde_y_la_historia_tiene_una_hora(self):
        vencida = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(hours=3, minutes=1))
        a_tiempo = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(hours=2, minutes=59))
        historia_vencida = self.pieza(self.ig, estado='programada', tipo='historia', cuando=AHORA - timedelta(minutes=61), imagen=(1080, 1920))
        reel = self.pieza(self.ig, estado='programada', tipo='reel', cuando=AHORA - timedelta(minutes=59), imagen=(1080, 1920))
        fb, ig = Graph(publicar_post=ok(post_id='10_1')), Graph()
        resumen = self.correr(graph_ig=ig, graph_fb=fb)
        self.assertEqual(resumen['vencidas'], 2)
        self.assertEqual(len(fb.llamadas), 1)
        self.assertEqual(ig.llamadas, [])
        self.assertEqual(self.destino(vencida).error_codigo, 'fuera_de_hora')
        self.assertIn('No salió a tiempo', self.recargar(vencida).motivo_error)
        self.assertEqual(self.recargar(vencida).estado, 'error')
        self.assertEqual(self.destino(a_tiempo).estado, 'publicada')
        self.assertEqual(self.destino(historia_vencida).error_codigo, 'fuera_de_hora')
        self.assertEqual(self.destino(reel).error_codigo, 'sin_imagen')
        self.assertEqual(planificador.tolerancia('historia'), timedelta(hours=1))

    def test_reintentos_con_espera_creciente_y_maximo(self):
        pieza = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        fb = Graph(publicar_post=lambda *a: fallo(2, status=500))
        self.correr(graph_fb=fb)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.intentos, destino.proximo_intento), ('pendiente', 1, AHORA + timedelta(minutes=5)))
        self.assertEqual(self.recargar(pieza).estado, 'publicando')
        self.correr(graph_fb=fb, ahora=AHORA + timedelta(minutes=4))
        self.assertEqual(len(fb.llamadas), 1)
        self.correr(graph_fb=fb, ahora=AHORA + timedelta(minutes=5))
        destino = self.destino(pieza)
        self.assertEqual((destino.intentos, destino.proximo_intento), (2, AHORA + timedelta(minutes=20)))
        self.correr(graph_fb=fb, ahora=AHORA + timedelta(minutes=20))
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.intentos, destino.error_codigo), ('error', 3, 'agotado'))
        self.assertEqual(fb.nombres(), ['publicar_post', 'listar_publicaciones', 'publicar_post', 'listar_publicaciones',
                                        'publicar_post'])
        self.assertEqual(self.recargar(pieza).estado, 'error')

    def test_reintento_de_facebook_busca_antes_de_publicar_otra_vez(self):
        pieza = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1),
                           texto='Brunch de sábado\r\n#CaféAurora')
        self.correr(graph_fb=Graph(publicar_post=fallo(2, status=500)))
        salio = (AHORA + timedelta(minutes=1) + timedelta(hours=5)).strftime('%Y-%m-%dT%H:%M:%S+0000')
        fb = Graph(listar_publicaciones=ok(publicaciones=[{'id': '10_8', 'caption': 'Brunch de sábado\n#CaféAurora',
                                                           'timestamp': salio, 'permalink': 'https://www.facebook.com/10_8'}]))
        self.correr(graph_fb=fb, ahora=AHORA + timedelta(minutes=5))
        self.assertEqual(fb.nombres(), ['listar_publicaciones'])
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_externo), ('publicada', '10_8'))

    def test_facebook_sin_texto_no_se_reintenta_a_ciegas(self):
        pieza = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1), texto='')
        self.correr(graph_fb=Graph(publicar_post=fallo(2, status=500)))
        self.assertEqual(self.destino(pieza).estado, 'revisar')

    def test_corrida_con_datos_viejos_no_publica_lo_reemplazado(self):
        pieza = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        publicador = pp.Publicador(AHORA, {'instagram': Graph(), 'facebook': Graph(publicar_post=ok(post_id='10_9'))})
        viejo = pp.candidatos(AHORA)[0]
        nueva_hora = AHORA + timedelta(hours=5)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(texto='Texto nuevo', programada_para=nueva_hora)
        nueva = self.recargar(pieza)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(huella_aprobada=planificador.huella(nueva))
        self.assertEqual(publicador.procesar(viejo), 'omitidas')
        self.assertEqual(publicador.servicio('facebook').llamadas, [])
        self.assertEqual(self.destino(pieza).estado, 'pendiente')
        self.assertFalse(publicador._reservar(viejo))
        self.assertEqual(self.recargar(pieza).estado, 'programada')

    def test_timeout_con_contenedor_listo_espera_antes_de_volver_a_la_cola(self):
        pieza = self.pieza(self.ig, estado='programada', cuando=AHORA - timedelta(minutes=1))
        ig = Graph(crear_contenedor=ok(creation_id='c-9'), publicar_contenedor={'success': False, 'data': {}, 'error': 'Read timed out'})
        self.correr(graph_ig=ig)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.id_contenedor, destino.intentos), ('publicando', 'c-9', 0))
        self.assertFalse(planificador.detenible(self.recargar(pieza), [destino]))
        self.correr(graph_ig=Graph(estado_contenedor=ok(status_code='PUBLISHED'), listar_publicaciones={'success': False, 'status': 500}),
                    ahora=AHORA + timedelta(minutes=11))
        self.assertEqual(self.destino(pieza).estado, 'publicando')

    def test_cuenta_eliminada_no_esconde_la_pieza_y_da_error(self):
        pieza = self.pieza(self.ig, self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        SesionWhatsApp.objects.filter(pk=self.ig.pk).update(status=False)
        self.assertEqual(list(planificador.piezas_visibles(self.dueno)), [pieza])
        self.correr(graph_fb=Graph(publicar_post=ok(post_id='10_3')))
        self.assertEqual(self.destino(pieza, 'instagram').error_codigo, 'cuenta_eliminada')
        self.assertEqual(self.destino(pieza, 'facebook').estado, 'publicada')
        self.assertEqual(self.recargar(pieza).estado, 'error')

    def test_una_pieza_que_espera_reintento_se_puede_detener(self):
        pieza = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        self.correr(graph_fb=Graph(publicar_post=fallo(2, status=500)))
        self.assertEqual(self.recargar(pieza).estado, 'publicando')
        with self.assertRaises(planificador.SinPermiso):
            planificador.volver_a_borrador(self.asesor, pieza.pk)
        planificador.volver_a_borrador(self.dueno, pieza.pk)
        self.assertEqual(self.recargar(pieza).estado, 'borrador')
        fb = Graph()
        self.correr(graph_fb=fb, ahora=AHORA + timedelta(minutes=6))
        self.assertEqual(fb.llamadas, [])

    def test_error_permanente_marca_error_al_instante_con_el_motivo(self):
        pieza = self.pieza(self.ig, self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        ig = Graph(crear_contenedor=fallo(36003, mensaje='The aspect ratio is not supported.'))
        fb = Graph(publicar_post=ok(post_id='10_5'))
        self.correr(graph_ig=ig, graph_fb=fb)
        destino = self.destino(pieza, 'instagram')
        self.assertEqual((destino.estado, destino.error_codigo, destino.intentos), ('error', 'formato', 0))
        motivo = self.recargar(pieza).motivo_error
        self.assertIn('Instagram', motivo)
        self.assertIn('En Facebook sí salió.', motivo)
        self.assertEqual(self.recargar(pieza).estado, 'error')

    def test_cupo_y_acceso_vencido_posponen_sin_gastar_intento(self):
        lleno = self.pieza(self.ig, estado='programada', cuando=AHORA - timedelta(minutes=1))
        ig = Graph(cupo_publicacion=ok(usadas=50, total=50))
        self.correr(graph_ig=ig)
        destino = self.destino(lleno)
        self.assertEqual((destino.estado, destino.intentos, destino.error_codigo), ('pendiente', 0, 'cupo'))
        self.assertEqual(destino.proximo_intento, AHORA + timedelta(minutes=60))
        self.assertNotIn('crear_contenedor', ig.nombres())
        vencido = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        self.correr(graph_fb=Graph(publicar_post=fallo(190, mensaje='Error validating access token', error_subcode=464,
                                                       fbtrace_id='AbC123')))
        destino = self.destino(vencido)
        self.assertEqual((destino.estado, destino.intentos, destino.error_codigo), ('pendiente', 0, 'token_vencido'))
        self.assertIn('su perfil de Facebook no está confirmado', destino.error_detalle)
        self.assertIn('(código 190/464)', destino.error_detalle)
        self.assertNotIn('Error validating', destino.error_detalle)
        self.assertNotIn('AbC123', destino.error_detalle)

    def test_cuenta_desconectada_espera_y_sale_al_reconectar(self):
        pieza = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        SesionWhatsApp.objects.filter(pk=self.fb.pk).update(estado='desconectado')
        fb = Graph(publicar_post=ok(post_id='10_7'))
        self.correr(graph_fb=fb)
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.intentos, destino.error_codigo), ('pendiente', 0, 'cuenta_desconectada'))
        self.assertEqual(fb.llamadas, [])
        semaforo = semaforo_publicaciones.evaluar(self.recargar(pieza), [destino], AHORA)
        self.assertEqual(semaforo.color, 'amarillo')
        SesionWhatsApp.objects.filter(pk=self.fb.pk).update(estado='conectado')
        self.correr(graph_fb=fb, ahora=AHORA + timedelta(minutes=15))
        self.assertEqual(self.destino(pieza).estado, 'publicada')

    def test_contenido_cambiado_tras_aprobar_vuelve_a_borrador(self):
        pieza = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(texto='Texto cambiado a escondidas')
        fb = Graph()
        self.correr(graph_fb=fb)
        self.assertEqual(fb.llamadas, [])
        self.assertEqual(self.recargar(pieza).estado, 'borrador')

    def test_la_reserva_es_atomica(self):
        pieza = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        publicador = pp.Publicador(AHORA, {'instagram': Graph(), 'facebook': Graph()})
        destino = pp.candidatos(AHORA)[0]
        copia = pp.candidatos(AHORA)[0]
        self.assertTrue(publicador._reservar(destino))
        self.assertFalse(publicador._reservar(copia))
        self.assertEqual(self.destino(pieza).estado, 'publicando')
        self.assertEqual(self.recargar(pieza).estado, 'publicando')
        self.assertEqual(pp.candidatos(AHORA), [])
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='borrador')
        DestinoPublicacion.objects.filter(publicacion=pieza).update(estado='pendiente')
        self.assertFalse(publicador._reservar(destino))
        self.assertEqual(self.destino(pieza).estado, 'pendiente')

    def test_errores_de_graph_sin_tokens_en_logs_ni_motivos(self):
        import requests
        from meta.instagram import InstagramService, MessengerService
        pieza = self.pieza(self.fb, self.ig, estado='programada', cuando=AHORA - timedelta(minutes=1))
        red = requests.ConnectionError("HTTPSConnectionPool(host='graph.facebook.com'): Max retries exceeded with url: "
                                       f"/v22.0/1784/media?access_token={TOKEN_IG}")
        respuesta_fb = mock.Mock(status_code=400, headers={'content-type': 'application/json'}, text='')
        respuesta_fb.json.return_value = {'error': {'message': f'Invalid OAuth token {TOKEN_FB} for page', 'code': 100}}

        def http(metodo, url, **kwargs):
            if 'content_publishing_limit' in url:
                return mock.Mock(status_code=200, headers={'content-type': 'application/json'},
                                 json=mock.Mock(return_value={'data': [{'quota_usage': 1, 'config': {'quota_total': 50}}]}))
            if '/media' in url:
                raise red
            return respuesta_fb
        with mock.patch('meta.instagram.requests.request', side_effect=http), \
                self.assertLogs(level='WARNING') as registro:
            pp.publicar_pendientes(ahora=AHORA, servicios={'instagram': InstagramService(), 'facebook': MessengerService()},
                                   pausa=lambda _s: None)
        textos = '\n'.join(registro.output) + ' '.join(d.error_detalle for d in DestinoPublicacion.objects.all())
        textos += self.recargar(pieza).motivo_error
        self.assertNotIn(TOKEN_IG, textos)
        self.assertNotIn(TOKEN_FB, textos)
        self.assertEqual(self.destino(pieza, 'instagram').error_codigo, 'transitorio')
        self.assertEqual(self.destino(pieza, 'facebook').error_codigo, 'formato')

    def test_reintento_manual_en_facebook_busca_el_intento_anterior(self):
        pieza = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        self.correr(graph_fb=Graph(publicar_post=fallo(1, status=500)))
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='error')
        DestinoPublicacion.objects.filter(publicacion=pieza).update(estado='error', intentos=3)
        planificador.reintentar(self.dueno, pieza.pk, AHORA + timedelta(minutes=2))
        destino = self.destino(pieza)
        self.assertEqual((destino.intentos, destino.ultimo_intento), (0, AHORA))
        salio = (AHORA + timedelta(minutes=1, hours=5)).strftime('%Y-%m-%dT%H:%M:%S+0000')
        fb = Graph(listar_publicaciones=ok(publicaciones=[{'id': '10_11', 'caption': pieza.texto, 'timestamp': salio}]))
        self.correr(graph_fb=fb, ahora=AHORA + timedelta(minutes=3))
        self.assertEqual(fb.nombres(), ['listar_publicaciones'])
        self.assertEqual((self.destino(pieza).estado, self.destino(pieza).id_externo), ('publicada', '10_11'))

    def test_volver_a_aprobar_conserva_el_contenedor_y_no_publica_dos_veces(self):
        pieza = self.pieza(self.ig, estado='programada', cuando=AHORA + timedelta(hours=1))
        DestinoPublicacion.objects.filter(publicacion=pieza).update(id_contenedor='c-20', ultimo_intento=AHORA - timedelta(minutes=5))
        planificador.volver_a_borrador(self.dueno, pieza.pk)
        planificador.aprobar(self.dueno, pieza.pk, AHORA)
        self.assertEqual(self.destino(pieza).id_contenedor, 'c-20')
        salio = (AHORA - timedelta(minutes=4) + timedelta(hours=5)).strftime('%Y-%m-%dT%H:%M:%S+0000')
        ig = Graph(estado_contenedor=ok(status_code='PUBLISHED'),
                   listar_publicaciones=ok(publicaciones=[{'id': '1795', 'caption': pieza.texto, 'timestamp': salio}]))
        self.correr(graph_ig=ig, ahora=AHORA + timedelta(hours=1, minutes=1))
        self.assertFalse({'crear_contenedor', 'publicar_contenedor'} & set(ig.nombres()))
        self.assertEqual((self.destino(pieza).estado, self.destino(pieza).id_externo), ('publicada', '1795'))
        editada = self.pieza(self.ig, estado='programada', cuando=AHORA + timedelta(hours=2))
        DestinoPublicacion.objects.filter(publicacion=editada).update(id_contenedor='c-21')
        form = planificador.PiezaForm({'titulo': 'x', 'texto': 'Texto distinto', 'tipo': 'publicacion', 'cuentas': [self.ig.pk],
                                       'programada_para': (AHORA + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M')},
                                      usuario=self.dueno, pieza=editada, ahora=AHORA)
        self.assertTrue(form.is_valid(), form.errors)
        planificador.guardar(form, self.dueno, editada)
        self.assertEqual(self.destino(editada).id_contenedor, '')

    def test_la_corrida_respeta_su_plazo_tambien_al_conciliar(self):
        colgada = self.pieza(self.ig, estado='publicando', cuando=AHORA - timedelta(minutes=10))
        DestinoPublicacion.objects.filter(publicacion=colgada).update(estado='publicando', id_contenedor='c-30',
                                                                      bloqueado_hasta=AHORA - timedelta(minutes=1))
        self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(minutes=1))
        ig, fb = Graph(), Graph()
        resumen = pp.publicar_pendientes(ahora=AHORA, servicios={'instagram': ig, 'facebook': fb}, pausa=lambda _s: None,
                                         segundos=-1)
        self.assertEqual((ig.llamadas, fb.llamadas), ([], []))
        self.assertEqual(resumen['pendientes'], 2)
        pausas = []
        lento = pp.Publicador(AHORA, {'instagram': Graph(estado_contenedor=ok(status_code='IN_PROGRESS')), 'facebook': Graph()},
                              pausa=pausas.append, plazo=0)
        self.assertEqual(lento._esperar_contenedor(self.destino(colgada), 'c-30'), 'IN_PROGRESS')
        self.assertEqual(pausas, [])

    def test_descartar_borra_la_imagen_y_la_limpieza_incluye_errores_viejos(self):
        borrador = self.pieza(self.ig)
        ruta = self.recargar(borrador).imagen.path
        with self.captureOnCommitCallbacks(execute=True):
            planificador.descartar(self.dueno, borrador.pk)
        self.assertFalse(os.path.exists(ruta))
        self.assertEqual(self.recargar(borrador).imagen.name, '')
        vieja = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(days=31))
        nueva = self.pieza(self.fb, estado='programada', cuando=AHORA - timedelta(days=29))
        PublicacionProgramada.objects.filter(pk__in=[vieja.pk, nueva.pk]).update(estado='error')
        ruta_vieja, ruta_nueva = self.recargar(vieja).imagen.path, self.recargar(nueva).imagen.path
        self.assertEqual(pp.limpiar_medios(AHORA), 1)
        self.assertFalse(os.path.exists(ruta_vieja))
        self.assertTrue(os.path.exists(ruta_nueva))

    def test_limpieza_de_medios_a_los_30_dias(self):
        vieja = self.pieza(self.fb, estado='publicada', cuando=AHORA - timedelta(days=40))
        nueva = self.pieza(self.fb, estado='publicada', cuando=AHORA - timedelta(days=10))
        DestinoPublicacion.objects.filter(publicacion=vieja).update(estado='publicada', publicada_en=AHORA - timedelta(days=31))
        DestinoPublicacion.objects.filter(publicacion=nueva).update(estado='publicada', publicada_en=AHORA - timedelta(days=29))
        archivo_viejo = self.recargar(vieja).imagen.path
        self.assertTrue(os.path.exists(archivo_viejo))
        self.assertEqual(pp.limpiar_medios(AHORA), 1)
        self.assertFalse(os.path.exists(archivo_viejo))
        self.assertEqual(self.recargar(vieja).imagen.name, '')
        self.assertTrue(os.path.exists(self.recargar(nueva).imagen.path))
        self.assertEqual(pp.limpiar_medios(AHORA), 0)


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION='https://fastchat.ejemplo')
class PantallaTest(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        cls.sin_permiso = Usuario.objects.create(username='sinpermiso', email='sp@ejemplo.com', is_staff=True)
        PerfilSesionWhatsApp.objects.create(sesion=cls.ig, usuario=cls.sin_permiso, rol='supervisor')
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        for usuario in (cls.dueno, cls.supervisor, cls.asesor, cls.ajeno):
            usuario.groups.add(grupo)

    def pieza(self, *sesiones, cuando=None, **extra):
        return super().pieza(*sesiones, cuando=cuando or datetime.now() + timedelta(hours=3), **extra)

    def entrar(self, usuario, csrf=False):
        cliente = Client(enforce_csrf_checks=csrf)
        cliente.force_login(usuario)
        return cliente

    def token(self, cliente):
        cliente.get(URL)
        return cliente.cookies['csrftoken'].value

    def test_las_cuatro_pestanas_abren_con_el_permiso_de_publicaciones(self):
        pieza = self.pieza(self.ig, self.fb)
        cliente = self.entrar(self.dueno)
        for pestana in ('plan', 'piezas', 'aprobacion', 'publicadas'):
            respuesta = cliente.get(URL, {'pestana': pestana, 'pieza': pieza.pk})
            self.assertEqual(respuesta.status_code, 200, pestana)
            html = respuesta.content.decode()
            self.assertIn('Brunch', html)
            self.assertIn('/static/css/whatsapp/planificador.css?v', html)
        self.assertEqual(cliente.get(URL, {'vista': 'semana', 'semana': '2026-11-23'}).status_code, 200)
        self.assertEqual(cliente.get(URL, {'nueva': '1'}).status_code, 200)
        self.assertEqual(cliente.get(URL, {'editar': pieza.pk}).status_code, 200)

    def test_plantillas_sin_outline_sin_celeste_ni_comentarios(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        rutas = [os.path.join(raiz, 'templates/whatsapp/planificador', nombre) for nombre in
                 ('planificador.html', '_chip.html', '_panel.html', '_form.html', '_acciones.html')]
        rutas += [os.path.join(raiz, 'static/css/whatsapp/planificador.css'), os.path.join(raiz, 'static/js/whatsapp/planificador.js')]
        for ruta in rutas:
            with open(ruta, encoding='utf-8') as archivo:
                texto = archivo.read()
            for prohibido in ('btn-outline', '<style', '{#', '<!--', '/*', '00cdff', 'btn-info', 'btn-dark', "{% static",
                              'pl-btn-principal', '--pl-principal', '--bs-primary'):
                self.assertNotIn(prohibido, texto, f'{prohibido} en {ruta}')
            if not ruta.endswith('.css'):
                self.assertNotIn('1f2937', texto, ruta)
            self.assertIsNone(re.search(r'(^|\s)//', texto), ruta)
        plantillas = ''.join(open(ruta, encoding='utf-8').read() for ruta in rutas[:5])
        for principal in ('Nueva pieza', 'Aprobar', 'Reintentar', 'Guardar y aprobar'):
            self.assertRegex(plantillas, r'class="btn pl-btn btn-primary"[^>]*>(<i [^>]*></i>)?(\{% trans ")?' + principal, principal)
        self.assertIn('class="btn pl-btn {% if ia_posible %}btn-light{% else %}btn-primary{% endif %}" data-pl-guardar><i class="fa fa-floppy-disk me-2" aria-hidden="true"></i>{% trans "Guardar para revisar" %}', plantillas)
        self.assertIn("{% include 'whatsapp/calendario/_ventana.html'", plantillas)
        with open(rutas[-1], encoding='utf-8') as archivo:
            javascript = archivo.read()
        self.assertIn('titleText:', javascript)
        self.assertNotIn(' title:', javascript)

    def test_el_formulario_va_en_el_modal_y_el_panel_solo_muestra_el_detalle(self):
        pieza = self.pieza(self.ig, self.fb)
        cliente = self.entrar(self.dueno)

        def partes(respuesta):
            html = respuesta.content.decode()
            self.assertEqual(html.count('id="pl-modal-pieza"'), 1)
            pagina, modal = html.split('id="pl-modal-pieza"')
            modal, _, ver = modal.partition('id="pl-modal-ver"')
            return pagina + ver, modal

        pagina, modal = partes(cliente.get(URL, {'pieza': pieza.pk}))
        for marca in ('data-bs-backdrop="static"', 'aria-labelledby="pl-form-titulo"', 'tabindex="-1"', 'modal-xl',
                      'modal-dialog-scrollable', 'modal-fullscreen-sm-down'):
            self.assertIn(marca, modal[:600], marca)
        self.assertNotIn('data-pl-abierto', modal)
        self.assertNotIn('data-pl-volver', modal)
        self.assertNotIn('value="guardar"', pagina + modal)
        self.assertNotIn('data-bs-keyboard', modal[:600])
        for marca in ('id="pl-panel-titulo"', 'value="aprobar"', 'value="descartar"', 'data-pl-modal="nueva"',
                      f'editar={pieza.pk}" data-pl-modal="editar"'):
            self.assertIn(marca, pagina, marca)

        pagina, modal = partes(cliente.get(URL, {'nueva': '1'}))
        self.assertNotIn('id="pl-modal-ver"', pagina)
        self.assertNotIn('value="guardar"', pagina)
        self.assertNotIn('data-pl-pieza', modal)
        self.assertNotIn('data-pl-volver', modal)
        for marca in ('data-pl-abierto="1"', 'id="pl-form-titulo">Nueva pieza<', 'value="guardar"',
                      'csrfmiddlewaretoken', 'enctype="multipart/form-data"', 'data-bs-dismiss="modal">Cancelar<',
                      'id="pl-texto-cuenta"', 'id="pl-previa"', 'data-pl-pasos',
                      f'id="pl-cuenta-{self.ig.pk}" name="cuentas" value="{self.ig.pk}" data-pl-red="instagram"',
                      f'id="pl-cuenta-{self.fb.pk}" name="cuentas" value="{self.fb.pk}" data-pl-red="facebook"',
                      'data-pl-tipos="publicacion historia carrusel reel video"', 'id="pl-sec-redes"'):
            self.assertIn(marca, modal, marca)
        partes_en_orden = ('id="pl-sec-tipo"', '¿Dónde sale?', 'id="pl-sec-contenido"', 'id="pl-texto"', 'id="pl-imagen"',
                           'id="pl-sec-cuando"', 'class="modal-footer pl-pie-pasos"', 'data-bs-dismiss="modal">Cancelar<',
                           '</i>Guardar para revisar')
        orden = [modal.index(marca) for marca in partes_en_orden]
        self.assertEqual(orden, sorted(orden))

        pagina, modal = partes(cliente.get(URL, {'pieza': pieza.pk, 'editar': pieza.pk}))
        self.assertIn('id="pl-panel-titulo"', pagina)
        self.assertNotIn('value="guardar"', pagina)
        self.assertNotIn('data-pl-volver', modal)
        for marca in ('data-pl-abierto="1"', f'data-pl-pieza="{pieza.pk}"', 'id="pl-form-titulo">Editar pieza<',
                      f'name="pieza" value="{pieza.pk}"', 'data-pl-red="instagram" autocomplete="off" checked',
                      f'data-pl-actual="{pieza.imagen.url}"'):
            self.assertIn(marca, modal, marca)

        respuesta = cliente.post(URL, self.datos(cuentas=[], pieza=pieza.pk))
        self.assertEqual(respuesta.status_code, 200)
        pagina, modal = partes(respuesta)
        self.assertNotIn('Elige al menos una cuenta destino.', pagina)
        for marca in ('data-pl-abierto="1"', 'Elige al menos una cuenta destino.', 'No se guardó', 'pl-con-error',
                      'value="Menú navideño"'):
            self.assertIn(marca, modal, marca)
        volver = r'data-pl-volver="\?vista=semana&amp;semana=\d{4}-\d{2}-\d{2}&amp;pestana=plan'
        self.assertRegex(modal, volver + f'&amp;pieza={pieza.pk}"')
        self.assertEqual(self.recargar(pieza).titulo, 'Brunch')

        respuesta = cliente.post(URL, self.datos(cuentas=[]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertRegex(partes(respuesta)[1], volver + '"')

    def test_sin_el_modulo_no_entra(self):
        respuesta = self.entrar(self.sin_permiso).get(URL)
        self.assertIn(respuesta.status_code, (302, 403))
        self.assertNotIn(b'pl-planificador', respuesta.content)

    def test_fechas_fuera_de_rango_no_rompen(self):
        cliente = self.entrar(self.dueno)
        for consulta in ({'mes': '9999-12'}, {'vista': 'semana', 'semana': '0001-01-01'}, {'mes': 'x'}, {'pieza': '9' * 30}):
            self.assertEqual(cliente.get(URL, consulta).status_code, 200, consulta)

    def test_pieza_ajena_igual_que_inexistente(self):
        ajena = self.pieza(self.otra, creador=self.ajeno)
        cliente = self.entrar(self.dueno)
        html_ajena = cliente.get(URL, {'pieza': ajena.pk, 'editar': ajena.pk}).content.decode()
        self.assertNotIn('Otra marca', html_ajena)
        self.assertNotIn('id="pl-modal-ver"', html_ajena)
        respuestas = []
        for pk in (ajena.pk, 999999):
            respuesta = cliente.post(URL, {'action': 'aprobar', 'pieza': pk})
            respuestas.append((respuesta.status_code, respuesta['Location']))
        self.assertEqual(respuestas[0], respuestas[1])
        self.assertEqual(self.recargar(ajena).estado, 'borrador')
        guardar = cliente.post(URL, {'action': 'guardar', 'pieza': ajena.pk, 'titulo': 'x'})
        self.assertEqual((guardar.status_code, guardar['Location']), respuestas[0])

    def test_post_sin_csrf_se_rechaza(self):
        pieza = self.pieza(self.ig)
        cliente = self.entrar(self.dueno, csrf=True)
        self.assertEqual(cliente.post(URL, {'action': 'aprobar', 'pieza': pieza.pk}).status_code, 403)
        self.assertEqual(self.recargar(pieza).estado, 'borrador')
        token = self.token(cliente)
        respuesta = cliente.post(URL, {'action': 'aprobar', 'pieza': pieza.pk, 'csrfmiddlewaretoken': token, 'pestana': 'aprobacion'})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], f'{URL}?pestana=tablero&estado=revisar')
        self.assertEqual(self.recargar(pieza).estado, 'programada')

    def test_el_asesor_no_aprueba_desde_la_pantalla(self):
        pieza = self.pieza(self.ig)
        cliente = self.entrar(self.asesor)
        html = cliente.get(URL, {'pieza': pieza.pk}).content.decode()
        self.assertIn('La aprueba el dueño o un supervisor', html)
        self.assertNotIn('value="aprobar"', html)
        cliente.post(URL, {'action': 'aprobar', 'pieza': pieza.pk})
        self.assertEqual(self.recargar(pieza).estado, 'borrador')

    def test_asesor_no_anula_lo_aprobado_desde_la_pantalla(self):
        pieza = self.pieza(self.ig, estado='programada')
        cliente = self.entrar(self.asesor)
        html = cliente.get(URL, {'pieza': pieza.pk}).content.decode()
        for oculto in ('value="volver_borrador"', 'value="descartar"', f'editar={pieza.pk}'):
            self.assertNotIn(oculto, html)
        self.assertIn('Una pieza aprobada solo la cambia el dueño o un supervisor', html)
        self.assertNotIn('value="guardar"', cliente.get(URL, {'pieza': pieza.pk, 'editar': pieza.pk}).content.decode())
        for datos in ({'action': 'volver_borrador'}, {'action': 'descartar'}, self.datos()):
            respuesta = cliente.post(URL, {**datos, 'pieza': pieza.pk})
            self.assertEqual(respuesta.status_code, 403, datos['action'])
            self.assertTrue(respuesta.json()['error'])
        actual = self.recargar(pieza)
        self.assertEqual((actual.estado, actual.status, actual.texto), ('programada', True, pieza.texto))
        for quien in (self.dueno, self.supervisor):
            html = self.entrar(quien).get(URL, {'pieza': pieza.pk}).content.decode()
            for visible in ('value="volver_borrador"', 'value="descartar"', f'editar={pieza.pk}'):
                self.assertIn(visible, html, quien.username)
        respuesta = self.entrar(self.supervisor).post(URL, {'action': 'volver_borrador', 'pieza': pieza.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.recargar(pieza).estado, 'borrador')

    def test_asesor_edita_y_descarta_sus_propios_borradores(self):
        propio, ajeno = self.pieza(self.ig, self.fb, creador=self.asesor), self.pieza(self.ig)
        cliente = self.entrar(self.asesor)
        self.assertIn(f'editar={propio.pk}', cliente.get(URL, {'pieza': propio.pk}).content.decode())
        self.assertNotIn(f'editar={ajeno.pk}', cliente.get(URL, {'pieza': ajeno.pk}).content.decode())
        respuesta = cliente.post(URL, {**self.datos(titulo='Editado'), 'pieza': propio.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.recargar(propio).titulo, 'Editado')
        self.assertEqual(cliente.post(URL, {**self.datos(titulo='Ajeno'), 'pieza': ajeno.pk}).status_code, 403)
        self.assertEqual(cliente.post(URL, {'action': 'descartar', 'pieza': ajeno.pk}).status_code, 403)
        self.assertEqual(cliente.post(URL, {'action': 'descartar', 'pieza': propio.pk}).status_code, 302)
        self.assertFalse(self.recargar(propio).status)
        self.assertTrue(self.recargar(ajeno).status)

    def test_miga_en_la_seccion_contenido(self):
        from autenticacion.models import PerfilAdministrativo
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        PerfilAdministrativo.objects.create(usuario=self.dueno)
        contenido = ModuloGrupo.objects.create(nombre='Contenido', icono='fa fa-photo-film', prioridad=20)
        contenido.modulos.add(Modulo.objects.get(url='/publicaciones/'))
        respuesta = self.entrar(self.dueno).get(URL)
        self.assertEqual([m['texto'] for m in respuesta.context['migas']],
                         ['Inicio', 'Contenido', 'Publicaciones', 'Planificador de contenido'])
        planificador = Modulo.objects.create(url='/publicaciones/planificador/', nombre='Planificador', orden=4)
        contenido.modulos.add(planificador)
        GroupModulo.objects.get(group__name='Marketing').modulos.add(planificador)
        respuesta = self.entrar(self.dueno).get(URL)
        self.assertEqual([m['texto'] for m in respuesta.context['migas']], ['Inicio', 'Contenido', 'Planificador'])

    def datos(self, **extra):
        datos = {'action': 'guardar', 'titulo': 'Menú navideño', 'texto': 'Reserva tu mesa', 'tipo': 'publicacion',
                 'cuentas': [self.ig.pk, self.fb.pk], 'programada_para': (datetime.now() + timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')}
        datos.update(extra)
        return datos

    def test_crear_pieza_con_imagen_valida(self):
        cliente = self.entrar(self.asesor)
        archivo = SimpleUploadedFile('foto.png', imagen_bytes(2160, 2700, 'PNG'), content_type='image/png')
        respuesta = cliente.post(URL, self.datos(imagen=archivo))
        self.assertEqual(respuesta.status_code, 302)
        pieza = PublicacionProgramada.objects.get(titulo='Menú navideño')
        self.assertEqual(pieza.estado, 'borrador')
        self.assertRegex(pieza.imagen.name, rf'^planificador/u{self.asesor.pk}/\d{{4}}/\d{{2}}/[0-9a-f]{{32}}\.jpg$')
        self.assertEqual(planificador.dimensiones(pieza), (1080, 1350))
        self.assertEqual({d.red for d in planificador.destinos_de(pieza)}, {'instagram', 'facebook'})

    def test_validacion_de_archivos_y_de_instagram(self):
        cliente = self.entrar(self.dueno)
        casos = (
            (SimpleUploadedFile('foto.gif', imagen_bytes(1080, 1350, 'GIF'), content_type='image/gif'), 'extensión'),
            (SimpleUploadedFile('foto.png', imagen_bytes(64, 80, 'PNG') + b'\0' * (20000 * 1024 + 1), content_type='image/png'), '20MB'),
            (SimpleUploadedFile('foto.jpg', b'no es una imagen', content_type='image/jpeg'), 'imagen'),
            (SimpleUploadedFile('foto.jpg', imagen_bytes(1080, 1920), content_type='image/jpeg'), '4:5 a 1.91:1'),
        )
        for archivo, texto in casos:
            respuesta = cliente.post(URL, self.datos(imagen=archivo))
            self.assertEqual(respuesta.status_code, 200, texto)
            self.assertIn(texto, respuesta.content.decode(), texto)
        sin_imagen = cliente.post(URL, self.datos())
        self.assertIn('Instagram necesita una imagen', sin_imagen.content.decode())
        ajena = cliente.post(URL, self.datos(cuentas=[self.otra.pk]))
        self.assertEqual(ajena.status_code, 200)
        self.assertFalse(PublicacionProgramada.objects.filter(titulo='Menú navideño').exists())
        solo_facebook = cliente.post(URL, self.datos(cuentas=[self.fb.pk]))
        self.assertEqual(solo_facebook.status_code, 302)


class MenuTest(TestCase):
    def test_entrada_en_contenido_multirred_y_script_con_respaldo(self):
        import contextlib
        from django.contrib.auth.models import Group
        from scripts import agregar_menu_planificador as script
        from seguridad import etapas
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        self.assertEqual(etapas.seccion_de_url('/publicaciones/planificador/'), etapas.PLANIFICADOR)
        self.assertFalse(etapas.entrada_visible('/publicaciones/planificador/', {'whatsapp', 'youtube'}))
        self.assertTrue(etapas.entrada_visible('/publicaciones/planificador/', {'facebook'}))
        publicaciones = Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones')
        contenido = ModuloGrupo.objects.create(nombre='Contenido', icono='fa fa-photo-film', prioridad=20)
        contenido.modulos.add(publicaciones)
        rol = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Marketing'))[0]
        rol.modulos.add(publicaciones)
        otro = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Ventas'))[0]
        directorio = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directorio, True)
        with contextlib.redirect_stdout(io.StringIO()):
            script.mostrar(script.plan())
        self.assertFalse(Modulo.objects.filter(url='/publicaciones/planificador/').exists())
        ruta = script.aplicar(script.plan(), directorio)
        self.assertIsNone(script.aplicar(script.plan(), directorio))
        self.assertEqual(os.listdir(directorio), [os.path.basename(ruta)])
        entrada = Modulo.objects.get(url='/publicaciones/planificador/')
        self.assertEqual((entrada.nombre, entrada.orden, entrada.status), ('Planificación de contenido', 0, True))
        self.assertIn(entrada, contenido.modulos.all())
        self.assertIn(entrada, rol.modulos.all())
        self.assertNotIn(entrada, otro.modulos.all())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(script.revertir(ruta))
        entrada.refresh_from_db()
        self.assertFalse(entrada.status)
        self.assertNotIn(entrada, rol.modulos.all())
