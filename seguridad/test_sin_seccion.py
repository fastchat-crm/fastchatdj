"""Pantalla fija para quien abre una sección que no está en su perfil (`secure_module` → `respuesta_sin_seccion`). Sin base de datos.

    correr_pruebas.py seguridad.test_sin_seccion
"""
import json
import os
from types import SimpleNamespace
from unittest import mock

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from core import funciones
from seguridad import perfiles

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _usuario():
    return SimpleNamespace(is_authenticated=True, is_superuser=False, is_staff=True, pk=7, groups=mock.MagicMock())


class RespuestaSinSeccionTest(SimpleTestCase):
    def setUp(self):
        self.fabrica = RequestFactory()

    def _peticion(self, metodo='get', ruta='/whatsapp/campanas/', **extra):
        request = getattr(self.fabrica, metodo)(ruta, **extra)
        request.user = _usuario()
        request.session = {}
        return request

    def _mostrar(self, request):
        capturado = {}

        def falso_render(req, plantilla, datos, status=200):
            capturado.update(plantilla=plantilla, datos=datos, status=status)
            return HttpResponse('pantalla', status=status)

        with mock.patch('django.shortcuts.render', falso_render), mock.patch.object(funciones, 'addData', lambda r, d: None):
            respuesta = perfiles.respuesta_sin_seccion(request)
        return respuesta, capturado

    def test_get_muestra_la_pantalla_con_403_y_sin_redirigir(self):
        respuesta, capturado = self._mostrar(self._peticion())
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(capturado['plantilla'], 'seguridad/sin_seccion.html')
        self.assertEqual(capturado['status'], 403)

    def test_el_boton_volver_usa_la_pagina_anterior_del_mismo_sitio(self):
        request = self._peticion(HTTP_REFERER='http://testserver/conversaciones/todas/?x=1')
        _, capturado = self._mostrar(request)
        self.assertEqual(capturado['datos']['url_volver'], '/conversaciones/todas/?x=1')

    def test_el_boton_volver_ignora_sitios_ajenos_y_la_misma_pantalla(self):
        for referencia in ('https://otro.example/panel/', 'http://testserver/whatsapp/campanas/', ''):
            request = self._peticion(HTTP_REFERER=referencia)
            _, capturado = self._mostrar(request)
            self.assertEqual(capturado['datos']['url_volver'], '/panel/', referencia)

    def test_el_boton_volver_rechaza_rutas_que_empiezan_por_dos_barras(self):
        for referencia in ('http://testserver//sitio-ajeno.example/x', 'http://testserver///x'):
            request = self._peticion(HTTP_REFERER=referencia)
            _, capturado = self._mostrar(request)
            self.assertEqual(capturado['datos']['url_volver'], '/panel/', referencia)

    def test_post_y_ajax_reciben_json_403_con_el_mismo_mensaje(self):
        for request in (self._peticion('post'), self._peticion(HTTP_X_REQUESTED_WITH='XMLHttpRequest')):
            respuesta = perfiles.respuesta_sin_seccion(request)
            self.assertEqual(respuesta.status_code, 403)
            datos = json.loads(respuesta.content)
            self.assertEqual(datos['message'], perfiles.MENSAJE_SIN_SECCION)
            self.assertIs(datos['sin_seccion'], True)

    def test_el_mensaje_no_nombra_modulos_ni_rutas(self):
        self.assertNotIn('campanas', perfiles.MENSAJE_SIN_SECCION.lower())
        self.assertNotIn('/', perfiles.MENSAJE_SIN_SECCION)


class SecureModuleSinPermisoTest(SimpleTestCase):
    def test_sin_modulo_permitido_responde_la_pantalla_y_no_redirige(self):
        request = RequestFactory().get('/whatsapp/campanas/')
        request.user = _usuario()
        request.session = {}
        modulos = mock.MagicMock()
        modulos.annotate.return_value.filter.return_value.exists.return_value = False
        llamada = []
        vista = funciones.secure_module(lambda r: llamada.append(r) or HttpResponse('vista'))
        with mock.patch.object(funciones, 'GroupModulo'), mock.patch.object(funciones, 'Modulo') as Modulo, \
                mock.patch.object(perfiles, 'respuesta_por_perfil', return_value=None), \
                mock.patch.object(perfiles, 'respuesta_sin_seccion', return_value=HttpResponse('sin', status=403)) as sin:
            Modulo.objects.filter.return_value = modulos
            respuesta = vista(request)
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(llamada, [])
        sin.assert_called_once_with(request)


class PlantillaSinSeccionTest(SimpleTestCase):
    def setUp(self):
        with open(os.path.join(RAIZ, 'templates/seguridad/sin_seccion.html'), encoding='utf-8') as archivo:
            self.texto = archivo.read()

    def test_dice_que_no_esta_en_su_perfil_a_quien_pedir_acceso_y_da_salida(self):
        self.assertIn('Esta sección no está en tu perfil', self.texto)
        self.assertIn('Pide acceso a la persona que administra tu', self.texto)
        self.assertIn('{{ url_volver }}', self.texto)
        self.assertIn('href="/panel/"', self.texto)

    def test_el_candado_es_gris_y_la_hoja_esta_enlazada(self):
        self.assertIn('/static/css/seguridad/sin_seccion.css?v1.0', self.texto)
        with open(os.path.join(RAIZ, 'static/css/seguridad/sin_seccion.css'), encoding='utf-8') as archivo:
            css = archivo.read()
        self.assertIn('#e5e7eb', css)
        self.assertIn('#374151', css)
        self.assertNotIn('00cdff', css)

    def test_sigue_las_reglas_del_proyecto(self):
        for prohibido in ('<style', 'style="', '{#', '<!--', '{% static', '|safe', 'btn-outline'):
            self.assertNotIn(prohibido, self.texto)
        for voseo in ('tenés', 'podés', 'Pedí', 'avisá'):
            self.assertNotIn(voseo, self.texto)
