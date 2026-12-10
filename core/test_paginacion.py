"""Ayudante compartido de paginación (`core/paginacion.py`) y su plantilla `paginacion_botones.html`, sin base de datos:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py core.test_paginacion
"""
import unittest

from django.http import QueryDict
from django.template.loader import render_to_string
from django.test import RequestFactory

from core import paginacion


class ConsultaFalsa(list):
    """Anota cada corte pedido, como haría un QuerySet con LIMIT/OFFSET."""

    def __init__(self, filas):
        super().__init__(filas)
        self.cortes = []

    def __getitem__(self, indice):
        if isinstance(indice, slice):
            self.cortes.append((indice.start, indice.stop))
        return list.__getitem__(self, indice)

    def count(self):
        return len(self)


class Paginar(unittest.TestCase):
    def test_paginas_uno_dos_y_fuera_de_rango(self):
        filas = list(range(60))
        self.assertEqual(list(paginacion.paginar(filas, 1, 25).object_list), filas[:25])
        self.assertEqual(list(paginacion.paginar(filas, '2', 25).object_list), filas[25:50])
        ultima = paginacion.paginar(filas, 99, 25)
        self.assertEqual((ultima.number, list(ultima.object_list)), (3, filas[50:]))
        self.assertEqual(paginacion.paginar(filas, 'x', 25).number, 1)
        self.assertEqual(paginacion.paginar([], 3, 25).number, 1)

    def test_cuenta_y_corta_sin_cargar_todo(self):
        consulta = ConsultaFalsa(range(100))
        pagina = paginacion.paginar(consulta, 3, 10)
        self.assertEqual(list(pagina.object_list), list(range(20, 30)))
        self.assertEqual(consulta.cortes, [(20, 30)])

    def test_consulta_sin_pagina_conserva_filtros(self):
        self.assertEqual(paginacion.consulta_sin_pagina(QueryDict('red=instagram&page=4&q=hola+mundo&vacio=')),
                         'red=instagram&q=hola+mundo&')
        self.assertEqual(paginacion.consulta_sin_pagina(QueryDict('page=2')), '')
        self.assertEqual(paginacion.consulta_sin_pagina(QueryDict('pagina=2&x=1'), 'pagina'), 'x=1&')

    def test_paginacion_desde_la_peticion(self):
        request = RequestFactory().get('/lista/', {'estado': 'nuevo', 'page': '2'})
        datos = paginacion.paginacion(request, list(range(30)), 10)
        self.assertEqual((datos['pagina'].number, datos['consulta'], datos['parametro']), (2, 'estado=nuevo&', 'page'))

    def test_tramo_pide_una_fila_de_mas(self):
        consulta = ConsultaFalsa(range(7))
        self.assertEqual(paginacion.tramo(consulta, 0, 3), ([0, 1, 2], 3))
        self.assertEqual(paginacion.tramo(consulta, '3', 3), ([3, 4, 5], 6))
        self.assertEqual(paginacion.tramo(consulta, 6, 3), ([6], None))
        self.assertEqual(paginacion.tramo(consulta, 'x', 3), ([0, 1, 2], 3))
        self.assertEqual(consulta.cortes[:3], [(0, 4), (3, 7), (6, 10)])

    def test_plantilla_con_enlaces_y_con_botones(self):
        datos = {'pagina': paginacion.paginar(list(range(60)), 2, 25), 'consulta': 'red=instagram&', 'parametro': 'page'}
        html = render_to_string('paginacion_botones.html', {'p': datos})
        self.assertIn('href="?red=instagram&amp;page=1"', html)
        self.assertIn('href="?red=instagram&amp;page=3"', html)
        self.assertIn('Página 2 de 3', html)
        self.assertIn('Mostrando 26 a 50 de 60', html)
        self.assertNotIn('btn-outline', html)
        botones = render_to_string('paginacion_botones.html', {'p': datos, 'clase': 'mi-pagina'})
        self.assertIn('data-pagina="3"', botones)
        self.assertNotIn('href=', botones)
        sola = {'pagina': paginacion.paginar(list(range(5)), 1, 25), 'consulta': '', 'parametro': 'page'}
        self.assertEqual(render_to_string('paginacion_botones.html', {'p': sola}).strip(), '')
