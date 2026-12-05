"""Etiquetas, etapas de pipeline y departamentos: el color solo admite #RRGGBB y los nombres se pintan como texto.

Hallazgo XSS (MEDIO): el modal de leads del reporte de campañas y el modal "Asignar a pipeline" armaban HTML
concatenando nombres y colores. Sin base de datos: modelos, permisos, transacciones y bitácora son dobles.
"""
import contextlib
import json
import os
import re
import unittest
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.staging_settings')
django.setup()

from django.core.exceptions import ValidationError  # noqa: E402
from django.db.backends.base.base import BaseDatabaseWrapper  # noqa: E402
from django.test import RequestFactory  # noqa: E402

from core.validadores import es_color_hex  # noqa: E402
from whatsapp import view_campanas, view_etiquetas, view_pipeline  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ERROR = 'El color debe tener el formato #RRGGBB.'
INVALIDOS = ('red', '#12345', '#1234567', '#abcdeg', 'url(x)', '#aabbcc\nx', '" onmouseover="alert(1)',
             '#fff;background:url(x)', 'rgb(0,0,0)', '"><img src=x onerror=alert(1)>')


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class ColorHexTest(unittest.TestCase):

    def test_solo_rrggbb(self):
        for valor in ('#00AAff', '#000000', '#FFFFFF'):
            self.assertTrue(es_color_hex(valor), valor)
        for valor in INVALIDOS + ('#aabbcc\n', '', None, 123, ' #aabbcc'):
            self.assertFalse(es_color_hex(valor), repr(valor))


class SinBaseDeDatos(unittest.TestCase):

    def setUp(self):
        for parche in (
            mock.patch.object(BaseDatabaseWrapper, 'ensure_connection',
                              side_effect=AssertionError('La prueba intentó usar la base de datos')),
            mock.patch('django.db.transaction.atomic', return_value=contextlib.nullcontext()),
            mock.patch('seguridad.perfiles.respuesta_por_perfil', return_value=None),
        ):
            parche.start()
            self.addCleanup(parche.stop)

    @staticmethod
    def post(ruta, **datos):
        request = RequestFactory().post(ruta, datos)
        request.user = mock.Mock(is_authenticated=True, is_superuser=True, is_staff=True)
        request.session = {}
        return request


class EtiquetasTest(SinBaseDeDatos):

    def llamar(self, accion, **datos):
        modelo = mock.MagicMock()
        modelo.DoesNotExist = type('DoesNotExist', (Exception,), {})
        modelo.objects.filter.return_value.exists.return_value = False
        modelo.objects.create.return_value = mock.Mock(id=1, nombre='VIP')
        existente = mock.Mock(nombre='VIP', color='#0d6efd')
        modelo.objects.get.return_value = existente
        with mock.patch.object(view_etiquetas, 'EtiquetaContacto', modelo), \
                mock.patch.object(view_etiquetas, 'addData'), mock.patch.object(view_etiquetas, 'log'):
            respuesta = view_etiquetas.etiquetasView(self.post('/whatsapp/etiquetas/', action=accion, **datos))
        return json.loads(respuesta.content), modelo, existente

    def test_crear_con_color_valido(self):
        resultado, modelo, _ = self.llamar('add', nombre='VIP', color=' #00AAff ')
        self.assertEqual(resultado, {'error': False, 'reload': True})
        self.assertEqual(modelo.objects.create.call_args.kwargs['color'], '#00AAff')

    def test_crear_o_editar_con_color_invalido_no_guarda(self):
        for valor in INVALIDOS:
            resultado, modelo, _ = self.llamar('add', nombre='VIP', color=valor)
            self.assertEqual(resultado, {'error': True, 'message': ERROR}, valor)
            modelo.objects.create.assert_not_called()
            resultado, _, existente = self.llamar('change', pk='5', nombre='Otra', color=valor)
            self.assertEqual(resultado, {'error': True, 'message': ERROR}, valor)
            existente.save.assert_not_called()
            self.assertEqual(existente.nombre, 'VIP')

    def test_editar_valida_y_renombra(self):
        resultado, _, existente = self.llamar('change', pk='5', nombre='Clientes', color='#123ABC')
        self.assertEqual(resultado, {'error': False, 'reload': True})
        self.assertEqual((existente.nombre, existente.color), ('Clientes', '#123ABC'))
        existente.save.assert_called_once()
        resultado, _, existente = self.llamar('change', pk='5', nombre='Clientes')
        self.assertEqual(existente.color, '#0d6efd')
        existente.save.assert_called_once()


class EtiquetaDesdeCampanasTest(SinBaseDeDatos):

    def llamar(self, **datos):
        modelo = mock.MagicMock()
        modelo.objects.filter.return_value.first.return_value = None
        modelo.return_value = mock.Mock(id=9, nombre='Nuevo', color=datos.get('color'))
        with mock.patch.object(view_campanas, 'EtiquetaContacto', modelo), mock.patch.object(view_campanas, 'log'):
            respuesta = view_campanas._manejar_post(self.post('/whatsapp/campanas/', action='add_etiqueta', nombre='Nuevo', **datos))
        return json.loads(respuesta.content), modelo

    def test_valida_el_color(self):
        resultado, modelo = self.llamar(color='#00AAff')
        self.assertFalse(resultado['error'])
        self.assertEqual(modelo.call_args.kwargs['color'], '#00AAff')
        for valor in INVALIDOS:
            resultado, modelo = self.llamar(color=valor)
            self.assertEqual(resultado, {'error': True, 'message': ERROR}, valor)
            modelo.assert_not_called()


class EtapasPipelineTest(SinBaseDeDatos):

    def llamar(self, accion, **datos):
        modelo = mock.MagicMock()
        modelo.objects.create.return_value = mock.Mock(id=4)
        etapa = SimpleNamespace(nombre='Nuevo', color='#6c757d', probabilidad_cierre=0, es_ganado=False,
                                es_perdido=False, orden=1, save=mock.Mock())
        modelo.objects.filter.return_value.filter.return_value.first.return_value = etapa
        with mock.patch.object(view_pipeline, 'EtapaPipeline', modelo), \
                mock.patch.object(view_pipeline, 'pipelines_visibles'), \
                mock.patch.object(view_pipeline, 'cards_pipeline_visibles'), \
                mock.patch.object(view_pipeline, 'addData'), mock.patch.object(view_pipeline, 'log'):
            respuesta = view_pipeline.pipelineView(self.post('/crm/pipeline/', action=accion, **datos))
        return json.loads(respuesta.content), modelo, etapa

    def test_crear_etapa(self):
        resultado, modelo, _ = self.llamar('add_etapa', pipeline_id='2', nombre='Cierre', orden='3', color='#00AAff')
        self.assertEqual(resultado, {'error': False, 'etapa_id': 4})
        self.assertEqual(modelo.objects.create.call_args.kwargs['color'], '#00AAff')
        for valor in INVALIDOS:
            resultado, modelo, _ = self.llamar('add_etapa', pipeline_id='2', nombre='Cierre', orden='3', color=valor)
            self.assertEqual(resultado, {'error': True, 'message': ERROR}, valor)
            modelo.objects.create.assert_not_called()

    def test_editar_etapa(self):
        resultado, _, etapa = self.llamar('editar_etapa', etapa_id='7', nombre='Ganado', color='#22AA44')
        self.assertEqual(resultado, {'error': False, 'message': 'Etapa actualizada.'})
        self.assertEqual((etapa.nombre, etapa.color), ('Ganado', '#22AA44'))
        for valor in INVALIDOS:
            resultado, _, etapa = self.llamar('editar_etapa', etapa_id='7', nombre='Ganado', color=valor)
            self.assertEqual(resultado, {'error': True, 'message': ERROR}, valor)
            etapa.save.assert_not_called()
            self.assertEqual((etapa.nombre, etapa.color), ('Nuevo', '#6c757d'))


class DepartamentoTest(unittest.TestCase):

    def test_formulario_valida_el_color(self):
        from crm.forms import DepartamentoChatBotForm
        formulario = DepartamentoChatBotForm.__new__(DepartamentoChatBotForm)
        for valor in INVALIDOS:
            formulario.cleaned_data = {'color': valor}
            with self.assertRaises(ValidationError) as contexto:
                formulario.clean_color()
            self.assertEqual(contexto.exception.messages, [ERROR], valor)
        formulario.cleaned_data = {'color': ' #00AAff '}
        self.assertEqual(formulario.clean_color(), '#00AAff')


class PlantillasTest(unittest.TestCase):

    def test_reporte_arma_las_filas_sin_concatenar_html(self):
        reporte = leer('whatsapp/templates/whatsapp/campanas/reporte.html')
        funcion = reporte[reporte.index('function pintarLeads'):reporte.index("$(document).on('click', '.btn-ver-leads'")]
        self.assertIsNone(re.search(r"'<[^']*'\s*\+|\+\s*'<", funcion))
        self.assertNotIn('.html(', funcion)
        self.assertIn(".text(e.nombre).css('background-color', colorEtiqueta(e.color))", funcion)
        self.assertIn("$('<td>').text(l.contacto || '')", funcion)
        self.assertIn("return /^#[0-9a-fA-F]{6}$/.test(color || '') ? color : '#6c757d';", reporte)

    def test_modal_de_pipeline_crea_las_opciones_como_nodos(self):
        modal = leer('whatsapp/templates/whatsapp/conversaciones/_modal_asignar_pipeline.html')
        self.assertIn("$et.append($('<option>').val(e.id).attr('data-color', colorEtapaPipeline(e.color)).text(e.nombre));", modal)
        self.assertNotIn("'<option value=\"' + e.id", modal)

    def test_color_de_departamento_filtrado(self):
        editor = leer('static/js/dpchat_editor.js')
        self.assertIn("+ colorValido(d.color, '#888') + '\"></span> '", editor)
        self.assertNotIn("escHtml(d.color || '#888')", editor)
        lienzo = leer('static/js/dpchat_canvas.js')
        self.assertIn("if (dot && /^#[0-9a-fA-F]{6}$/.test(dot.dataset.color || '')) {", lienzo)
        self.assertIn("js/dpchat_editor.js' %}?v=22", leer('templates/crm/departamento_chatbots/form_pagina.html'))
        self.assertRegex(leer('templates/crm/departamento_chatbots/editor_canvas.html'), r'dpchat_canvas\.js\?v\d+\.\d+')


if __name__ == '__main__':
    unittest.main()
