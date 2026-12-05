"""Pruebas de la elección de píxel en `meta/capi.py` (docs/SEGURIDAD.md §2.20): solo el píxel
propio de la sesión o de su dueño; sin él no se reporta nada a Meta y queda un aviso en el log.

Sin base de datos ni llamadas a Meta: `PixelMeta.objects` y `EventoCAPI.objects` se sustituyen
por datos en memoria, `requests.post` por un simulado, y cualquier intento de abrir la base o
de salir a la red hace fallar la prueba. Con el Python del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest meta.test_capi_pixel -v
"""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

import requests
from django.db.backends.base.base import BaseDatabaseWrapper

from meta import capi
from whatsapp.models import EventoCAPI, PixelMeta


def _valores(objeto, ruta):
    """Valores de `a__b__c` sobre objetos en memoria; las relaciones a muchos son listas."""
    actuales = [objeto]
    for parte in ruta.split('__'):
        siguientes = []
        for actual in actuales:
            valor = getattr(actual, parte, None)
            siguientes.extend(valor if isinstance(valor, list) else [valor])
        actuales = siguientes
    return actuales


class Consulta:
    """Sustituye el QuerySet de `PixelMeta`: filter() compara cada ruta por igualdad."""

    def __init__(self, filas, registro):
        self.filas = filas
        self.registro = registro

    def filter(self, **campos):
        self.registro.append(campos)
        return Consulta([f for f in self.filas
                         if all(valor in _valores(f, ruta) for ruta, valor in campos.items())], self.registro)

    def order_by(self, *campos):
        return Consulta(sorted(self.filas, key=lambda f: f.pk), self.registro)

    def first(self):
        return self.filas[0] if self.filas else None


def sesion(pk, dueno_id, superusuario=False):
    usuario = SimpleNamespace(pk=dueno_id, is_superuser=superusuario) if dueno_id else None
    return SimpleNamespace(pk=pk, id=pk, usuario_id=dueno_id, usuario=usuario, pixel_meta_id=None, pixel_meta=None)


def pixel(pk, ligado_a=None, activo=True, status=True):
    return SimpleNamespace(pk=pk, id=pk, pixel_id='px{}'.format(pk), access_token='token{}'.format(pk),
                           test_event_code='', activo=activo, status=status, sesion=ligado_a,
                           sesion_id=getattr(ligado_a, 'pk', None), sesiones_vinculadas=[])


def elegir(sesion_, pixel_):
    sesion_.pixel_meta, sesion_.pixel_meta_id = pixel_, pixel_.pk
    pixel_.sesiones_vinculadas.append(sesion_)


def conversacion(sesion_):
    contacto = SimpleNamespace(contacto_numero='593900000001', contacto_nombre='Ana Pérez', external_id='')
    return SimpleNamespace(id=900, pk=900, sesion=sesion_, sesion_id=getattr(sesion_, 'pk', None),
                           contacto=contacto, ctwa_clid='clid-de-prueba', ad_id='', campaign_id='',
                           origen_canal='whatsapp', referral_source_url='',
                           capi_lead_enviado=False, capi_purchase_enviado=False, save=mock.Mock())


class EleccionDePixelTest(unittest.TestCase):
    """Empresa B (dueño 20) tiene el primer píxel activo de la plataforma: el que antes recibía
    las ventas de todas las sesiones sin píxel. Empresa A (dueño 10) tiene un píxel ligado a una
    de sus dos sesiones. El superusuario (99) tiene sesiones de dos clientes distintos."""

    def setUp(self):
        self.intentos = []

        def bloquear_base(conexion):
            self.intentos.append('base:' + conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        def bloquear_red(sesion_http, metodo, url, *args, **kwargs):
            self.intentos.append('red:{} {}'.format(metodo, url))
            raise AssertionError('La prueba intentó una petición HTTP')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True,
                                        side_effect=bloquear_base))
        self.parchear(mock.patch.object(requests.Session, 'request', autospec=True, side_effect=bloquear_red))

        self.sesion_b = sesion(3, dueno_id=20)
        self.pixel_b = pixel(1, ligado_a=self.sesion_b)
        self.sesion_a1, self.sesion_a2 = sesion(1, dueno_id=10), sesion(2, dueno_id=10)
        self.pixel_a = pixel(2, ligado_a=self.sesion_a1)
        self.sesion_x, self.sesion_y = sesion(4, dueno_id=99, superusuario=True), sesion(5, dueno_id=99, superusuario=True)
        self.pixel_x = pixel(3, ligado_a=self.sesion_x)
        self.sesion_d1, self.sesion_d2 = sesion(6, dueno_id=40), sesion(7, dueno_id=40)
        self.pixel_d = pixel(4)
        elegir(self.sesion_d1, self.pixel_d)
        self.pixel_apagado = pixel(5, activo=False)
        self.pixel_borrado = pixel(6, status=False)
        self.pixeles = [self.pixel_b, self.pixel_a, self.pixel_x, self.pixel_d, self.pixel_apagado, self.pixel_borrado]

        self.consultas = []
        self.parchear(mock.patch.object(PixelMeta, 'objects',
                                        SimpleNamespace(filter=lambda **c: Consulta(self.pixeles, self.consultas).filter(**c))))
        self.eventos = self.parchear(mock.patch.object(EventoCAPI, 'objects', mock.Mock()))
        self.eventos.create.return_value = mock.Mock(id=77, error=None)
        self.post = self.parchear(mock.patch.object(capi.requests, 'post',
                                                    return_value=SimpleNamespace(status_code=200, text='{}')))

    def tearDown(self):
        self.assertEqual(self.intentos, [], 'Se intentó usar la base o la red')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def assert_no_se_reporta(self, sesion_):
        conv = conversacion(sesion_)
        with self.assertLogs('meta.capi', level='WARNING') as avisos:
            res = capi.enviar_evento(conv, 'Purchase', value=150)
        self.assertEqual(res, {'success': False, 'error': 'no_pixel_configurado'})
        self.assertIn('sin píxel propio', avisos.output[0])
        self.post.assert_not_called()
        self.eventos.create.assert_not_called()

    def test_escenario_el_global_de_antes_era_de_otra_empresa(self):
        self.assertIs(PixelMeta.objects.filter(activo=True, status=True).order_by('pk').first(), self.pixel_b)

    def test_sesion_sin_pixel_propio_ni_del_dueno_no_reporta_al_de_otra_empresa(self):
        self.assert_no_se_reporta(sesion(8, dueno_id=30))

    def test_pixel_elegido_apagado_o_borrado_no_cae_al_de_otra_empresa(self):
        for pixel_ in (self.pixel_apagado, self.pixel_borrado):
            with self.subTest(pixel=pixel_.pk):
                sesion_ = sesion(9, dueno_id=31)
                sesion_.pixel_meta, sesion_.pixel_meta_id = pixel_, pixel_.pk
                self.assert_no_se_reporta(sesion_)

    def test_sesion_sin_dueno_no_usa_pixeles_ajenos(self):
        self.assert_no_se_reporta(sesion(10, dueno_id=None))
        self.assertNotIn(None, [v for c in self.consultas for v in c.values()])

    def test_dueno_superusuario_no_comparte_pixel_entre_sus_sesiones(self):
        self.assertIs(capi._resolver_pixel(conversacion(self.sesion_x)), self.pixel_x)
        self.assert_no_se_reporta(self.sesion_y)

    def test_pixel_elegido_en_la_sesion(self):
        sesion_ = sesion(11, dueno_id=32)
        elegir(sesion_, self.pixel_b)
        self.assertIs(capi._resolver_pixel(conversacion(sesion_)), self.pixel_b)

    def test_pixel_ligado_a_la_sesion(self):
        self.assertIs(capi._resolver_pixel(conversacion(self.sesion_a1)), self.pixel_a)

    def test_pixel_de_otra_sesion_del_mismo_dueno(self):
        self.assertIs(capi._resolver_pixel(conversacion(self.sesion_a2)), self.pixel_a)
        self.assertIs(capi._resolver_pixel(conversacion(self.sesion_d2)), self.pixel_d)

    def test_con_pixel_propio_se_envia_a_ese_pixel(self):
        res = capi.enviar_evento(conversacion(self.sesion_a2), 'Purchase', value=150)
        self.assertEqual(res['evento_capi_id'], 77)
        self.post.assert_called_once()
        self.assertTrue(self.post.call_args.args[0].endswith('/px2/events'))
        self.assertEqual(self.post.call_args.kwargs['params'], {'access_token': 'token2'})
        self.assertIs(self.eventos.create.call_args.kwargs['pixel'], self.pixel_a)

    def test_marcar_como_ganado_sin_pixel_sigue_funcionando(self):
        conv = conversacion(sesion(12, dueno_id=33))
        with self.assertLogs('meta.capi', level='WARNING'):
            res = capi.reportar_purchase(conv, value=150.0, currency='USD')
        self.assertEqual(res, {'success': False, 'error': 'no_pixel_configurado'})
        conv.save.assert_not_called()
        self.assertFalse(conv.capi_purchase_enviado)
        self.post.assert_not_called()


class ConsultasValidasEnElOrmTest(unittest.TestCase):
    """Las rutas que usa `_resolver_pixel` existen en los modelos: armar el QuerySet las valida
    sin ejecutarlo, así que no abre la base."""

    def test_rutas_de_las_consultas(self):
        with mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True,
                               side_effect=AssertionError('La prueba intentó usar la base de datos')):
            activos = PixelMeta.objects.filter(activo=True, status=True).order_by('pk')
            for campos in ({'sesion_id': 1}, {'sesion__usuario_id': 1}, {'sesiones_vinculadas__usuario_id': 1}):
                with self.subTest(campos=campos):
                    self.assertIsNotNone(activos.filter(**campos).query)


if __name__ == '__main__':
    unittest.main()
