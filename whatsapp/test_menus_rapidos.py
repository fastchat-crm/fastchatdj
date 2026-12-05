"""Menús rápidos: el color solo admite #RRGGBB al guardar y el listado nunca lo concatena como texto libre.

Hallazgo de seguridad: `m.color` iba dentro de `style="background:…"` al armar HTML en JS, y el nombre del menú en el
`title` de SweetAlert, que se pinta como HTML. Sin base de datos: la sesión y el modelo son dobles.
"""
import json
import os
import re
import unittest
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.staging_settings')
django.setup()

from django.db.backends.base.base import BaseDatabaseWrapper  # noqa: E402
from django.test import RequestFactory  # noqa: E402

from whatsapp import view_sesiones  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OPCIONES = json.dumps([{'etiqueta': 'Lunes', 'valor': 'lunes'}])


class GuardarMenuRapidoTest(unittest.TestCase):

    def setUp(self):
        parche = mock.patch.object(BaseDatabaseWrapper, 'ensure_connection',
                                   side_effect=AssertionError('La prueba intentó usar la base de datos'))
        parche.start()
        self.addCleanup(parche.stop)

    def guardar(self, **datos):
        modelo = mock.MagicMock()
        modelo.objects.create.return_value = mock.Mock(id=3)
        modelo.objects.filter.return_value.first.return_value = mock.Mock(id=5)
        request = RequestFactory().post('/whatsapp/sesiones/', {'sesion_id': '7', 'nombre': 'Horarios', 'opciones': OPCIONES, **datos})
        request.user = mock.Mock()
        with mock.patch.object(view_sesiones.SesionWhatsApp, 'objects') as sesiones, \
                mock.patch('whatsapp.models.MenuRapidoSesion', modelo), mock.patch.object(view_sesiones, 'log'):
            sesiones.filter.return_value.first.return_value = mock.Mock(id=7)
            respuesta = view_sesiones._accion_menu_rapido_guardar(request)
        return json.loads(respuesta.content), modelo

    def test_guarda_un_hex_valido(self):
        for valor, guardado in (('#00AAff', '#00AAff'), (' #1f2937 ', '#1f2937'), (None, '#16a34a')):
            datos = {} if valor is None else {'color': valor}
            resultado, modelo = self.guardar(**datos)
            self.assertFalse(resultado['error'], valor)
            self.assertEqual(modelo.objects.create.call_args.kwargs['color'], guardado)

    def test_rechaza_lo_que_no_es_un_hex(self):
        for valor in ('red', '#12345', '#1234567', '#abcdeg', 'url(x)', '#aabbcc\nx', '" onmouseover="alert(1)',
                      '#fff;background:url(x)', 'rgb(0,0,0)'):
            for extra in ({}, {'id': '5'}):
                resultado, modelo = self.guardar(color=valor, **extra)
                self.assertTrue(resultado['error'], (valor, extra))
                self.assertEqual(resultado['message'], 'El color debe tener el formato #RRGGBB.')
                modelo.objects.create.assert_not_called()
                modelo.objects.filter.assert_not_called()

    def test_la_expresion_no_acepta_salto_final(self):
        self.assertIsNone(view_sesiones.COLOR_MENU_RAPIDO.fullmatch('#aabbcc\n'))
        self.assertIsNotNone(view_sesiones.COLOR_MENU_RAPIDO.fullmatch('#AaBb09'))


class ListadoMenusRapidosTest(unittest.TestCase):

    def setUp(self):
        with open(os.path.join(RAIZ, 'whatsapp/templates/whatsapp/conversaciones/listado.html'), encoding='utf-8') as archivo:
            self.listado = archivo.read()

    def test_el_color_solo_se_aplica_validado(self):
        self.assertIn("return /^#[0-9a-fA-F]{6}$/.test(color || '') ? color : (porDefecto || 'var(--chat-acento-texto)');", self.listado)
        self.assertIn('chip.style.background = colorMenuRapido(m.color);', self.listado)
        self.assertIn("""style="background:' + colorMenuRapido(m.color) + '\"""", self.listado)
        self.assertIn("$('#mr-form-color').val(colorMenuRapido(menu.color, '#007b99'));", self.listado)
        usos = re.findall(r'\b(?:m|menu)\.color\b', self.listado)
        self.assertEqual(len(usos), len(re.findall(r'colorMenuRapido\((?:m|menu)\.color', self.listado)))

    def test_el_nombre_va_como_texto_en_la_confirmacion(self):
        self.assertIn("""titleText: 'Enviar menú "' + menu.nombre + '"?',""", self.listado)
        self.assertNotIn("""title: 'Enviar menú "' + menu.nombre""", self.listado)


if __name__ == '__main__':
    unittest.main()
