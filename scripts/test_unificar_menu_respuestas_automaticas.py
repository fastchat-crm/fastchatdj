"""Pruebas del plan de `scripts/unificar_menu_respuestas_automaticas.py` sin base de datos: solo la función pura `calcular_plan`.
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_unificar_menu_respuestas_automaticas
"""
import os
import unittest

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from scripts import unificar_menu_respuestas_automaticas as script

IG, FB, CAMPANAS, NUEVO = 1, 2, 3, 9


def modulos(con_nuevo=False, ig_activo=True, fb_activo=True):
    datos = {
        IG: {'url': '/instagram/reglas-comentarios/', 'nombre': 'Reglas de comentarios Instagram', 'status': ig_activo, 'orden': 3},
        FB: {'url': '/facebook/reglas-comentarios/', 'nombre': 'Reglas de comentarios Facebook', 'status': fb_activo, 'orden': 4},
        CAMPANAS: {'url': '/whatsapp/campanas/', 'nombre': 'Campañas', 'status': True, 'orden': 1},
    }
    if con_nuevo:
        datos[NUEVO] = {'url': '/respuestas-automaticas/', 'nombre': 'Respuestas automáticas', 'status': True, 'orden': 3}
    return datos


def secciones(con_nuevo=False):
    return [{'id': 10, 'nombre': 'Mensajes', 'icono': 'fa fa-comments', 'prioridad': 10, 'status': True,
             'modulos': [IG, FB, CAMPANAS] + ([NUEVO] if con_nuevo else [])}]


def roles(*grupos):
    return [{'id': i, 'grupo': nombre, 'modulos': lista} for i, (nombre, lista) in enumerate(grupos, start=1)]


class PlanTest(unittest.TestCase):
    def plan(self, grupos, **kw):
        con_nuevo = kw.pop('con_nuevo', False)
        return script.calcular_plan(modulos(con_nuevo, **kw), secciones(con_nuevo), roles(*grupos))

    def test_la_entrada_es_la_pantalla_unica(self):
        entrada = self.plan([('Administrador', [IG, FB])])['entrada']
        self.assertEqual((entrada['url'], entrada['nombre']), ('/respuestas-automaticas/', 'Respuestas automáticas'))
        self.assertIsNone(entrada['previa'])

    def test_recibe_la_entrada_quien_tenia_alguna_pantalla_por_red(self):
        plan = self.plan([('Administrador', [IG, FB]), ('Marketing', [FB]), ('Asesores', [CAMPANAS])])
        self.assertEqual([(r['grupo'], r['por_red'], r['recibe']) for r in plan['roles']],
                         [('Administrador', 2, True), ('Marketing', 1, True), ('Asesores', 0, False)])

    def test_las_pantallas_por_red_inactivas_no_dan_la_entrada(self):
        plan = self.plan([('Administrador', [IG, FB])], ig_activo=False, fb_activo=False)
        self.assertEqual([r['recibe'] for r in plan['roles']], [False])

    def test_quien_ya_la_tiene_no_la_recibe_de_nuevo(self):
        plan = self.plan([('Administrador', [IG, FB, NUEVO])], con_nuevo=True)
        self.assertEqual([r['recibe'] for r in plan['roles']], [False])
        self.assertEqual(plan['entrada']['previa']['id'], NUEVO)

    def test_se_pone_en_la_seccion_mensajes(self):
        plan = self.plan([('Administrador', [IG, FB])])
        self.assertEqual([(s['nombre'], s['destino']) for s in plan['secciones']], [('Mensajes', True)])

    def test_nadie_gana_acceso_a_las_pantallas_por_red(self):
        self.assertEqual(script.ANTERIORES, ('/instagram/reglas-comentarios/', '/facebook/reglas-comentarios/'))
        self.assertTrue(script.es_anterior('/Instagram/reglas-comentarios/ '))
        self.assertFalse(script.es_anterior('/respuestas-automaticas/'))


class ConstantesTest(unittest.TestCase):
    def test_el_respaldo_va_a_su_carpeta_y_con_su_nombre(self):
        self.assertEqual(script.DIRECTORIO_RESPALDO, '/home/fastchat/respaldos/menu')
        with open(script.__file__, encoding='utf-8') as archivo:
            fuente = archivo.read()
        self.assertIn('menu_respuestas_automaticas_respaldo', fuente)
        self.assertEqual(script.VISTA, 'respuestasAutomaticasView')


if __name__ == '__main__':
    unittest.main()
