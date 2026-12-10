"""Listado de Automatizaciones (`/automatizacion/`) paginado con `core.funciones.paginador` y `paginacion.html`: 24 por
página, página 2 y fuera de rango, consultas que no crecen con las filas y las ejecuciones con su propio paginador:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py automatizacion.test_listado
"""
import re

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from whatsapp.test_cuentas_oauth import base_en_memoria

RUTA = '/automatizacion/'
CUANTAS = 60
EJECUCIONES = 60


def nombres(html):
    return re.findall(r'<h6>(Regla \d+)</h6>', html)


class ListadoTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        from autenticacion.models import Usuario
        from automatizacion.models import AccionAutomatizacion, Automatizacion, EjecucionAutomatizacion
        cls.dueno = Usuario.objects.create_superuser(username='dueno', password='x', email='d@d.invalid')
        Automatizacion.objects.bulk_create([
            Automatizacion(usuario=cls.dueno, nombre=f'Regla {n:03d}', evento='contacto_creado') for n in range(CUANTAS)])
        reglas = list(Automatizacion.objects.order_by('nombre'))
        AccionAutomatizacion.objects.bulk_create(
            [AccionAutomatizacion(automatizacion=r, tipo='esperar', parametros={'cantidad': 2, 'unidad': 'dias'}, orden=0)
             for r in reglas]
            + [AccionAutomatizacion(automatizacion=r, tipo='notificar', parametros={}, orden=1) for r in reglas])
        EjecucionAutomatizacion.objects.bulk_create([
            EjecucionAutomatizacion(automatizacion=reglas[0], estado='esperando' if n % 2 else 'completada')
            for n in range(EJECUCIONES)])

    def setUp(self):
        self.client.force_login(self.dueno)

    def test_paginas_de_24_con_el_paginador_del_sistema(self):
        uno = self.client.get(RUTA).content.decode()
        self.assertEqual(nombres(uno), [f'Regla {n:03d}' for n in range(24)])
        self.assertIn('Mostrando registros del 1 al 24 de un total de 60 registros', uno)
        self.assertEqual(uno.count('class="dataTables_paginate"'), 4)
        self.assertIn('href="?page=2"', uno)
        self.assertIn('esperar 2 dias → notificar', uno)
        self.assertIn('30 en curso', uno)
        dos = self.client.get(RUTA, {'page': 2}).content.decode()
        self.assertEqual(nombres(dos), [f'Regla {n:03d}' for n in range(24, 48)])
        fuera = self.client.get(RUTA, {'page': 99}).content.decode()
        self.assertEqual(nombres(fuera), [f'Regla {n:03d}' for n in range(48, 60)])
        self.assertIn('Mostrando registros del 49 al 60 de un total de 60 registros', fuera)

    def test_las_ejecuciones_tienen_su_propio_paginador_y_conservan_la_pagina_del_listado(self):
        html = self.client.get(RUTA, {'page': 2, 'pagina_ejecuciones': 3}).content.decode()
        self.assertEqual(nombres(html)[0], 'Regla 024')
        self.assertIn('Mostrando registros del 51 al 60 de un total de 60 registros', html)
        self.assertIn('href="?pagina_ejecuciones=2&amp;page=2"', html)
        self.assertIn('href="?page=1&amp;pagina_ejecuciones=3"', html)

    def test_consultas_que_no_crecen_con_las_filas(self):
        self.client.get(RUTA)
        with CaptureQueriesContext(connection) as consultas:
            self.client.get(RUTA, {'page': 2})
        de_reglas = [q['sql'][:100] for q in consultas.captured_queries if 'automatizacion_' in q['sql']]
        self.assertLessEqual(len(de_reglas), 6, de_reglas)
