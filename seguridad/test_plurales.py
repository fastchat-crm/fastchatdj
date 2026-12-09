"""Plurales de las plantillas: "sesión" y "conversación" no se pluralizan con `pluralize:"es"` (daría "sesiónes"). Sin base de datos.

    correr_pruebas.py seguridad.test_plurales
"""
import os
import re

from django.template import Context, Engine
from django.test import SimpleTestCase

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OMITIR = {'venv', 'node_modules', 'static', 'media', 'logs', '.git', '__pycache__'}


def _plantillas():
    for carpeta, subcarpetas, archivos in os.walk(RAIZ):
        subcarpetas[:] = [s for s in subcarpetas if s not in OMITIR]
        for nombre in archivos:
            if nombre.endswith('.html'):
                yield os.path.join(carpeta, nombre)


class PluralesTest(SimpleTestCase):
    def test_ninguna_plantilla_pluraliza_palabras_en_on_con_es(self):
        malas = []
        for ruta in _plantillas():
            with open(ruta, encoding='utf-8') as archivo:
                for numero, linea in enumerate(archivo, 1):
                    if re.search(r'ón\{\{[^}]*pluralize:"es"', linea):
                        malas.append(f'{os.path.relpath(ruta, RAIZ)}:{numero}')
        self.assertEqual(malas, [])

    def test_la_forma_usada_da_singular_y_plural_correctos(self):
        plantilla = Engine().from_string('sesi{% if n == 1 %}ón{% else %}ones{% endif %}')
        self.assertEqual(plantilla.render(Context({'n': 1})), 'sesión')
        self.assertEqual(plantilla.render(Context({'n': 0})), 'sesiones')
        self.assertEqual(plantilla.render(Context({'n': 2})), 'sesiones')

    def test_el_panel_usa_la_forma_correcta(self):
        with open(os.path.join(RAIZ, 'templates/seguridad/panel/_mosaico.html'), encoding='utf-8') as archivo:
            texto = archivo.read()
        self.assertIn('publicaci{% if m.mas == 1 %}ón más{% else %}ones más{% endif %}', texto)
        from seguridad.panel_social import _plural
        self.assertEqual([_plural(n, 'cliente', 'clientes') for n in (0, 1, 2)], ['clientes', 'cliente', 'clientes'])

    def test_los_dias_del_calendario_del_panel_estan_en_espanol(self):
        from seguridad.panel_social import DIAS_CORTOS, MESES
        self.assertEqual(len(DIAS_CORTOS), 7)
        self.assertEqual(DIAS_CORTOS[0], 'Lun')
        self.assertEqual(DIAS_CORTOS[6], 'Dom')
        self.assertEqual(MESES[11], 'diciembre')
        for ruta in ('seguridad/view_index.py', 'seguridad/panel_social.py'):
            with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
                self.assertNotIn("strftime('%a')", archivo.read())


class IconosIconoirTest(SimpleTestCase):
    def _leer(self, relativa):
        with open(os.path.join(RAIZ, relativa), encoding='utf-8') as archivo:
            return archivo.read()

    def test_la_base_enlaza_iconoir_una_sola_vez_con_un_booleano(self):
        base = self._leer('templates/base.html')
        self.assertEqual(base.count('iconos_iconoir.css'), 1)
        self.assertIn('{% if cargar_iconoir %}', base)
        self.assertNotIn('{% for grupo in grupos %}{% if grupo.icono', base)

    def test_las_pantallas_con_iconos_de_todas_las_familias_lo_cargan_siempre(self):
        for relativa in ('templates/seguridad/modulogrupo/listado_arbol.html', 'templates/seguridad/modulogrupo/form.html',
                         'templates/seguridad/modulogrupo/listado.html', 'templates/seguridad/modulossistema/listado.html'):
            self.assertIn('/static/css/core/iconos_iconoir.css?v1.0', self._leer(relativa), relativa)

    def test_el_perfil_ya_no_pinta_iconos_iconoir_y_por_eso_no_enlaza_la_hoja(self):
        self.assertNotIn('iconoir', self._leer('templates/autenticacion/perfil.html'))

    def test_el_manejador_global_de_403_inserta_texto_y_no_html(self):
        base = self._leer('templates/base.html')
        self.assertIn('$(document).ajaxError(', base)
        self.assertIn('text: datos.message', base)
