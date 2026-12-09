"""Fichas técnicas por red y tipo (`whatsapp/fichas_tecnicas.py`, migración 0086), la revisión que las lee, la pantalla
del administrador y las cifras de las publicadas en el Planificador. Base en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_fichas_tecnicas
"""
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402
from django.utils import timezone  # noqa: E402

from whatsapp import fichas_tecnicas as ft  # noqa: E402
from whatsapp import planificador  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402


class FichasTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        cache.clear()

    def test_la_migracion_carga_las_ocho_fichas_con_los_valores_del_codigo(self):
        from whatsapp.models import FichaTecnica
        self.assertEqual(FichaTecnica.objects.filter(status=True).count(), 8)
        feed = ft.ficha('instagram', 'publicacion')
        self.assertTrue(feed.guardada)
        self.assertEqual((feed.limite_texto, feed.limite_hashtags, feed.proporcion_min, feed.proporcion_max),
                         (planificador.LIMITE_TEXTO_IG, planificador.LIMITE_HASHTAGS_IG) + planificador.PROPORCION_IG)
        self.assertEqual((ft.ficha('instagram', 'carrusel').imagenes_min, ft.ficha('instagram', 'carrusel').imagenes_max),
                         (planificador.CARRUSEL_MINIMO, planificador.CARRUSEL_MAXIMO))
        historia = ft.ficha('instagram', 'historia')
        self.assertEqual((historia.ancho, historia.alto, historia.publica_texto), planificador.MEDIDAS_HISTORIA + (False,))
        for (red, tipo), datos in ft.PREDETERMINADAS.items():
            guardada = ft.ficha(red, tipo)
            self.assertEqual({c: getattr(guardada, c) for c in ('ancho', 'alto', 'limite_texto', 'imagenes_max')},
                             {c: datos[c] for c in ('ancho', 'alto', 'limite_texto', 'imagenes_max')}, (red, tipo))

    def test_sin_tabla_usa_las_predeterminadas(self):
        with mock.patch.object(ft, '_guardadas', return_value={}):
            self.assertFalse(ft.ficha('instagram', 'publicacion').guardada)
            self.assertEqual(ft.ficha('instagram', 'publicacion').limite_texto, 2200)
        self.assertIsNone(ft.ficha('tiktok', 'publicacion'))

    def test_la_revision_lee_la_ficha(self):
        from whatsapp.models import FichaTecnica
        FichaTecnica.objects.filter(red='instagram', tipo='publicacion').update(limite_texto=10, limite_hashtags=1)
        ft.olvidar()
        self.assertEqual(planificador.limites_ig(), (10, 1))
        pieza = SimpleNamespace(texto='Un texto largo #uno #dos', imagen=None, enlace='')
        puntos = planificador._revision_publicacion(pieza, [SimpleNamespace(red='instagram')])
        self.assertIn(('error', 'Texto: 24 de 10 caracteres'), puntos)
        self.assertIn(('error', '2 hashtags: Instagram acepta hasta 1'), puntos)
        FichaTecnica.objects.filter(red='instagram', tipo='publicacion').update(proporcion_min='1.000')
        ft.olvidar()
        self.assertFalse(planificador.proporcion_valida_ig(1080, 1350))
        self.assertTrue(planificador.proporcion_valida_ig(1080, 1080))

    def test_texto_para_la_ia(self):
        texto = ft.texto_para_ia('instagram', 'historia')
        self.assertIn('Instagram, historia:', texto)
        self.assertIn('1080 × 1920', texto)
        self.assertIn('El texto no se publica', texto)
        self.assertIn('De 2 a 10 imágenes', ft.texto_para_ia('instagram', 'carrusel'))
        self.assertIn('Duración de 3 a 90 segundos', ft.texto_para_ia('facebook', 'reel'))
        self.assertEqual(ft.texto_para_ia('tiktok', 'reel'), '')


class PantallaTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def peticion(self, metodo='get', datos=None, admin=True):
        from autenticacion.models import Usuario
        from crm import view_fichas_tecnicas as vista
        usuario = Usuario.objects.create_user(username=f'u{Usuario.objects.count()}', password='x', is_staff=True)
        request = getattr(RequestFactory(), metodo)(vista.URL, datos or {})
        request.user = usuario
        request._messages = mock.MagicMock()
        capturado = {}
        with mock.patch.object(vista, 'es_administrador_plataforma', return_value=admin), \
                mock.patch.object(vista, 'addData'), mock.patch.object(vista, 'log'), \
                mock.patch.object(vista, 'render', side_effect=lambda r, t, d: capturado.update(d) or 'ok'):
            respuesta = vista._fichas(request)
        return respuesta, capturado

    def test_solo_el_administrador(self):
        respuesta, _ = self.peticion(admin=False)
        self.assertEqual(respuesta.status_code, 403)

    def test_lista_y_edita_una_ficha(self):
        from whatsapp.models import FichaTecnica
        ficha = FichaTecnica.objects.get(red='instagram', tipo='publicacion', status=True)
        _r, datos = self.peticion(datos={'ficha': ficha.pk})
        self.assertEqual(len(datos['fichas']), 8)
        self.assertEqual(datos['elegida'].pk, ficha.pk)
        campos = {k: v for k, v in datos['form'].initial.items() if v is not None}
        campos.update({'limite_texto': 2000, 'action': 'guardar', 'ficha': ficha.pk, 'publica_texto': 'on'})
        respuesta, _ = self.peticion('post', campos)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(ft.ficha('instagram', 'publicacion').limite_texto, 2000)

    def test_no_guarda_rangos_al_reves(self):
        from whatsapp.models import FichaTecnica
        ficha = FichaTecnica.objects.get(red='instagram', tipo='carrusel', status=True)
        _r, datos = self.peticion(datos={'ficha': ficha.pk})
        campos = {k: v for k, v in datos['form'].initial.items() if v is not None}
        campos.update({'imagenes_min': 8, 'imagenes_max': 3, 'action': 'guardar', 'ficha': ficha.pk, 'publica_texto': 'on'})
        _r, datos = self.peticion('post', campos)
        self.assertIn('imagenes_max', datos['form'].errors)


class MetricasTarjetaTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def test_suma_la_ultima_foto_de_cada_red(self):
        from autenticacion.models import Usuario
        from whatsapp import view_planificador as vista
        from whatsapp.models import MetricaPublicacionDia, SesionWhatsApp
        yo = Usuario.objects.create_user(username='yo', password='x')
        ig = SesionWhatsApp.objects.create(nombre='IG', session_id='ig', proveedor='instagram', usuario=yo)
        fb = SesionWhatsApp.objects.create(nombre='FB', session_id='fb', proveedor='messenger', usuario=yo)
        hoy = timezone.now().date()
        for sesion, pub, dia, gusta, coment, vistas, alcance in ((ig, 'm1', hoy - timedelta(days=1), 1, 0, 10, None),
                                                                 (ig, 'm1', hoy, 4, 2, 50, None),
                                                                 (fb, 'p1', hoy, 3, 1, None, 20)):
            MetricaPublicacionDia.objects.create(sesion=sesion, red='instagram' if sesion == ig else 'facebook',
                                                 publicacion_id=pub, fecha=dia, me_gusta=gusta, comentarios=coment,
                                                 vistas=vistas, alcance=alcance)
        destinos = [SimpleNamespace(sesion_id=ig.pk, id_externo='m1', salio=True),
                    SimpleNamespace(sesion_id=fb.pk, id_externo='p1', salio=True)]
        publicada = SimpleNamespace(estado='publicada', destinos=destinos)
        sin_fotos = SimpleNamespace(estado='publicada', destinos=[SimpleNamespace(sesion_id=ig.pk, id_externo='zz', salio=True)])
        borrador = SimpleNamespace(estado='borrador', destinos=[])
        vista.con_metricas([publicada, sin_fotos, borrador])
        self.assertEqual((publicada.metricas.me_gusta, publicada.metricas.comentarios, publicada.metricas.vistas), (7, 3, 70))
        self.assertIsNone(sin_fotos.metricas)
        self.assertIsNone(borrador.metricas)
