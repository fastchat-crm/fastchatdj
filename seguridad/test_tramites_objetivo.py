"""Pruebas del objetivo que explica la pestaña "Trámites" de Conexiones de la plataforma.

Meta no tiene Trámites: lo comprueba su pestaña Estado (seguridad/test_estado_meta.py).

Reutiliza la base cortada de seguridad/test_conexiones.py: sin base de datos ni llamadas de red.
"""
import re
from datetime import date

from django.core.checks import run_checks
from django.template.loader import render_to_string

from seguridad import conexiones as cx
from seguridad import test_conexiones as base


CON_TRAMITES = tuple(red for red in cx.REDES if red != 'meta')


class ObjetivoTramitesTest(base.SinBase):
    def pestana(self, clave):
        html = render_to_string('seguridad/conexiones/_red.html',
                                {'red': cx.red_para_pantalla(clave), 'ruta': base.RUTA,
                                 'hoy': date.today().isoformat()})
        inicio = html.index(f'id="cx-{clave}-sub-tramites"')
        fin = html.index(f'id="cx-{clave}-sub-prueba"')
        return html[inicio:fin]

    def test_cada_red_explica_el_objetivo_antes_de_la_lista(self):
        for red in CON_TRAMITES:
            pestana = self.pestana(red)
            self.assertEqual(pestana.count('data-cx-objetivo'), 1, red)
            self.assertIn('Objetivo de esta pestaña', pestana)
            nombre = cx.red_para_pantalla(red)['nombre']
            self.assertIn(f'que {nombre} exige en su consola', pestana)
            self.assertLess(pestana.index('data-cx-objetivo'), pestana.index('list-group'), red)

    def test_el_objetivo_enlaza_a_la_guia_de_la_misma_red(self):
        for red in CON_TRAMITES:
            bloque = self.pestana(red).split('data-cx-objetivo', 1)[1].split('</div>', 1)[0]
            self.assertEqual(re.findall(r'data-cx-sub="([a-z]+)"', bloque), ['guia'], red)
            self.assertNotIn('outline', bloque)
            self.assertNotIn('bg-info', bloque)

    def test_vocabulario_sin_sesion_ni_canal(self):
        for red in CON_TRAMITES:
            bloque = self.pestana(red).split('data-cx-objetivo', 1)[1].split('</div>', 1)[0].lower()
            self.assertNotIn('sesión', bloque)
            self.assertNotIn('canal', bloque)

    def test_cada_tramite_sigue_con_su_formulario(self):
        for red in CON_TRAMITES:
            pestana = self.pestana(red)
            for tramite in cx.red_para_pantalla(red)['tramites']:
                self.assertIn(f'id="cx-tramite-{red}-{tramite["clave"]}"', pestana)

    def test_meta_no_tiene_tramites_ni_prueba(self):
        html = render_to_string('seguridad/conexiones/_red.html',
                                {'red': cx.red_para_pantalla('meta'), 'ruta': base.RUTA,
                                 'hoy': date.today().isoformat()})
        self.assertNotIn('id="cx-meta-sub-tramites"', html)
        self.assertNotIn('id="cx-meta-sub-prueba"', html)
        self.assertNotIn('data-cx-sub="tramites"', html)
        self.assertNotIn('data-cx-sub="prueba"', html)

    def test_run_checks_sin_errores(self):
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])
