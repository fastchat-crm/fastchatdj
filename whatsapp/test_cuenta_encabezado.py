"""La cuenta elegida en el encabezado como filtro por defecto de las pantallas unificadas (`bandeja.cuenta_del_encabezado`).
Base en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_cuenta_encabezado
"""
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import RequestFactory, SimpleTestCase, TestCase  # noqa: E402

from whatsapp import bandeja  # noqa: E402
from whatsapp import view_comentarios  # noqa: E402
from whatsapp import view_contactos_unificados as vista_contactos  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def peticion(elegida=None):
    return SimpleNamespace(session={'wa_sesion_id': elegida} if elegida is not None else {})


def cuenta(pk, activo=True):
    return SimpleNamespace(pk=pk, activo=activo)


class CuentaDelEncabezadoTest(SimpleTestCase):
    def test_sin_eleccion_o_todas_es_none(self):
        self.assertIsNone(bandeja.cuenta_del_encabezado(peticion(), [cuenta(1)]))
        self.assertIsNone(bandeja.cuenta_del_encabezado(peticion(0), [cuenta(1)]))
        self.assertIsNone(bandeja.cuenta_del_encabezado(peticion('x'), [cuenta(1)]))

    def test_solo_si_la_pantalla_muestra_esa_cuenta(self):
        self.assertEqual(bandeja.cuenta_del_encabezado(peticion(2), [cuenta(1), cuenta(2)]), 2)
        self.assertIsNone(bandeja.cuenta_del_encabezado(peticion(9), [cuenta(1), cuenta(2)]))

    def test_en_pausa_solo_si_no_hay_otra_activa(self):
        self.assertIsNone(bandeja.cuenta_del_encabezado(peticion(2), [cuenta(1), cuenta(2, activo=False)]))
        self.assertEqual(bandeja.cuenta_del_encabezado(peticion(2), [cuenta(2, activo=False)]), 2)

    def test_acepta_las_filas_de_conversaciones_todas(self):
        filas = [{'id': 1, 'en_pausa': False}, {'id': 2, 'en_pausa': True}]
        self.assertEqual(bandeja.cuenta_del_encabezado(peticion(1), filas), 1)
        self.assertIsNone(bandeja.cuenta_del_encabezado(peticion(2), filas))

    def test_las_cuatro_pantallas_lo_usan_y_todas_explicito_se_respeta(self):
        def leer(ruta):
            with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
                return archivo.read()
        for ruta in ('whatsapp/view_publicaciones_unificadas.py', 'whatsapp/view_contactos_unificados.py'):
            fuente = leer(ruta)
            self.assertIn("if 'cuenta' not in request.GET:\n        cuenta_id = bandeja.cuenta_del_encabezado(request, cuentas)", fuente)
            self.assertIn("'cuenta=&' if 'cuenta' in request.GET", fuente)
        self.assertIn("cuenta = bandeja.cuenta_del_encabezado(request, cuentas)", leer('whatsapp/view_bandeja.py'))
        self.assertIn("cuenta_del_encabezado(\n            request, [s for s in sesiones if s.proveedor in PROVEEDOR_POR_CANAL.values()])",
                      leer('whatsapp/view_comentarios.py'))
        todas = leer('whatsapp/templates/whatsapp/bandeja/todas.html')
        self.assertIn('<input type="hidden" name="cuenta" value="{{ cuenta_actual|default_if_none:\'\' }}">', todas)


class PantallasTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import Contacto, SesionWhatsApp
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True)
        self.wa = SesionWhatsApp.objects.create(nombre='Ventas', session_id='baileys-v', proveedor='baileys', usuario=self.yo)
        self.ig = SesionWhatsApp.objects.create(nombre='Marca', session_id='ig-m', proveedor='instagram', usuario=self.yo)
        Contacto.objects.create(sesion=self.wa, contacto_nombre='Ana', contacto_numero='5931', from_number='5931')
        Contacto.objects.create(sesion=self.ig, contacto_nombre='Beto', contacto_numero='ig-1', from_number='ig-1')

    def contactos(self, consulta, elegida):
        request = RequestFactory().get('/contactos/todas/', consulta)
        request.user = self.yo
        request.session = {'wa_sesion_id': elegida}
        capturado = {}
        with mock.patch.object(vista_contactos, 'addData'), \
                mock.patch.object(vista_contactos, 'render', side_effect=lambda r, t, d: capturado.update(d)):
            vista_contactos._render(request, 'todas', ['whatsapp', 'instagram'], ['whatsapp', 'instagram'])
        return capturado

    def test_contactos_arranca_con_la_cuenta_del_encabezado(self):
        datos = self.contactos({}, self.ig.pk)
        self.assertEqual(datos['total'], 1)
        self.assertEqual(datos['barra']['filtros'].get('cuenta'), self.ig.pk)

    def test_todas_explicito_gana_al_encabezado(self):
        datos = self.contactos({'cuenta': ''}, self.ig.pk)
        self.assertEqual(datos['total'], 2)
        self.assertNotIn('cuenta', datos['barra']['filtros'])
        self.assertTrue(datos['consulta_pagina'].endswith('cuenta=&'))

    def test_una_cuenta_que_no_es_de_la_pantalla_no_filtra(self):
        self.assertEqual(self.contactos({}, 999)['total'], 2)

    def test_comentarios_arranca_con_la_cuenta_del_encabezado_si_es_de_comentarios(self):
        from whatsapp.models import ComentarioSocial
        ComentarioSocial.objects.create(sesion=self.ig, canal='instagram', comment_id='c1', media_id='m', texto='hola')
        capturado = {}

        def llamar(elegida, consulta=None):
            capturado.clear()
            request = RequestFactory().get('/comentarios/', consulta or {})
            request.user = self.yo
            request.session = {'wa_sesion_id': elegida}
            with mock.patch.object(view_comentarios, 'addData'), \
                    mock.patch.object(view_comentarios, 'render', side_effect=lambda r, t, d: capturado.update(d)):
                view_comentarios.comentariosSinGuardia(request)
            return dict(capturado)

        self.assertEqual(llamar(self.ig.pk).get('sesion_filtro'), self.ig.pk)
        self.assertIsNone(llamar(self.wa.pk).get('sesion_filtro'))
        self.assertIsNone(llamar(self.ig.pk, {'sesion': ''}).get('sesion_filtro'))

    def test_comentarios_de_una_publicacion_en_todas_sus_redes(self):
        from whatsapp.models import ComentarioSocial, SesionWhatsApp
        fb = SesionWhatsApp.objects.create(nombre='Pagina', session_id='fb-p', proveedor='messenger', usuario=self.yo)
        ComentarioSocial.objects.create(sesion=self.ig, canal='instagram', comment_id='c1', media_id='17890', texto='ig')
        ComentarioSocial.objects.create(sesion=fb, canal='facebook', comment_id='c2', media_id='101_202', texto='fb')
        ComentarioSocial.objects.create(sesion=fb, canal='facebook', comment_id='c3', media_id='otra', texto='otra')
        request = RequestFactory().get('/comentarios/', {'medios': '17890,101_202,<script>'})
        request.user = self.yo
        request.session = {'wa_sesion_id': self.ig.pk}
        capturado = {}
        with mock.patch.object(view_comentarios, 'addData'), \
                mock.patch.object(view_comentarios, 'render', side_effect=lambda r, t, d: capturado.update(d)):
            view_comentarios.comentariosSinGuardia(request)
        self.assertEqual(capturado['medios_filtro'], ['17890', '101_202'])
        self.assertEqual(capturado['list_count'], 2)
        self.assertIsNone(capturado.get('sesion_filtro'))

