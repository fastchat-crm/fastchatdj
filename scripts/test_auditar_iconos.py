"""Pruebas de `scripts/auditar_iconos.py`. No necesitan Django ni base de datos:

    python -m unittest scripts.test_auditar_iconos -v
"""
import os
import unittest

from scripts import auditar_iconos as a


class FuentesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proyecto = a.Proyecto()

    def familias(self, base):
        return {(c['familia'], c['peso']) for c in self.proyecto.hoja_de_pagina(base).caras}

    def test_cada_base_carga_sus_fuentes_y_existen_en_disco(self):
        esperadas = {
            'base.html': {('font awesome 6 free', 900), ('font awesome 6 brands', 400), ('line awesome free', 900), ('icofont', 400)},
            'base_chat.html': {('font awesome 6 free', 900), ('font awesome 6 free', 400), ('font awesome 6 brands', 400)},
            'base_lite.html': {('font awesome 6 free', 900), ('font awesome 6 brands', 400)},
            'public/base.html': {('font awesome 6 free', 900), ('font awesome 6 brands', 400)},
        }
        for base, familias in esperadas.items():
            hoja = self.proyecto.hoja_de_pagina(base)
            self.assertLessEqual(familias, self.familias(base), base)
            self.assertEqual(hoja.faltantes, [], base)
            for cara in hoja.caras:
                if 'awesome' in cara['familia'] or cara['familia'] == 'icofont':
                    self.assertTrue(cara['archivo'] and os.path.isfile(cara['archivo']), (base, cara))

    def test_base_chat_suma_font_awesome_6_6_0(self):
        rutas = [a.relativa(r) for r in self.proyecto.hoja_de_pagina('base_chat.html').rutas]
        self.assertIn('static/css/core/iconos.css', rutas)
        self.assertIn('static/fontawesome-6.6.0/css/all.css', rutas)


class EvaluacionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hoja = a.Proyecto().hoja_de_pagina('base.html')

    def motivo(self, clases):
        return self.hoja.evaluar(clases.split())[0]

    def test_iconos_buenos(self):
        for clases in ('fa fa-trash-alt', 'fas fa-gear', 'far fa-bell', 'fab fa-whatsapp', 'fa-brands fa-tiktok',
                       'fa-solid fa-house', 'la la-whatsapp', 'lab la-whatsapp', 'la la-star-o', 'las la-user',
                       'iconoir-home', 'icofont-home', 'fa fa-close', 'fa fa-wand-magic-sparkles'):
            self.assertEqual(self.motivo(clases), 'ok', clases)

    def test_nombres_que_no_existen(self):
        for clases in ('fa fa-trash-o', 'fa fa-sparkles', 'fa fa-list-tree', 'fa fa-arrow-left-right',
                       'fa fa-wifi-slash', 'bi bi-arrow-clockwise', 'icofont-no-existe', 'las la-star-o'):
            self.assertEqual(self.motivo(clases), 'sin_regla', clases)

    def test_prefijo_o_estilo_sin_glifo(self):
        for clases in ('fas fa-whatsapp', 'fa fa-instagram', 'fa-solid fa-facebook', 'far fa-gear',
                       'fa-brands fa-house', 'las la-whatsapp'):
            self.assertEqual(self.motivo(clases), 'sin_glifo', clases)

    def test_sin_clase_de_estilo_y_iconoir_inexistente(self):
        self.assertEqual(self.motivo('fa-check'), 'sin_fuente')
        self.assertEqual(self.motivo('iconoir-no-existe'), 'cuadro')

    def test_modificadores_no_son_nombres(self):
        for token in ('fa-2x', 'fa-fw', 'fa-spin', 'fa-solid', 'fa-brands', 'la-lg', 'la-spin'):
            self.assertFalse(self.hoja.es_nombre(token), token)
        for token in ('fa-trash', 'fa-trash-o', 'la-user', 'iconoir-home'):
            self.assertTrue(self.hoja.es_nombre(token), token)


class ExtraccionTest(unittest.TestCase):
    def test_expande_ramas_de_plantilla(self):
        variantes = {t for t, _d in a._expandir(
            "fas fa-{% if tipo == 'email' %}envelope{% elif tipo == 'whatsapp' %}whatsapp{% else %}link{% endif %}")}
        self.assertEqual(variantes, {'fas fa-envelope', 'fas fa-whatsapp', 'fas fa-link'})
        variantes = {t.strip() for t, dinamico in a._expandir("fa {{ activo|yesno:'fa-toggle-on,fa-toggle-off' }}") if not dinamico}
        self.assertEqual(variantes, {'fa fa-toggle-on', 'fa fa-toggle-off'})

    def test_atributo_class_con_comillas_dentro_de_etiquetas(self):
        texto = '<i class="fa {% if x == "a" %}fa-check{% endif %}"></i>'
        self.assertEqual([v for _p, v in a._atributos_class(texto)], ['fa {% if x == "a" %}fa-check{% endif %}'])

    def test_detecta_iconos_rotos_en_plantillas_js_y_python(self):
        auditoria = a.Auditoria()
        hojas = {'base.html': auditoria.proyecto.hoja_de_pagina('base.html')}
        hallazgos, vistos = [], {}
        auditoria._evaluar_clases('fas fa-whatsapp me-1', 'x.html', 1, hojas, True, hallazgos, vistos)
        auditoria._evaluar_clases('fa-sparkles', 'x.js', 2, hojas, False, hallazgos, vistos)
        auditoria._evaluar_clases('fa-spin fa-fw', 'x.js', 3, hojas, False, hallazgos, vistos)
        self.assertEqual([(h.linea, h.nombre, h.motivo) for h in hallazgos],
                         [(1, 'fa-whatsapp', 'sin_glifo'), (2, 'fa-sparkles', 'sin_regla')])
        self.assertEqual(hallazgos[0].sugerencia, 'fab fa-whatsapp me-1')


class ProyectoTest(unittest.TestCase):
    def test_ningun_icono_roto_en_el_proyecto(self):
        hallazgos = a.Auditoria().ejecutar()
        self.assertEqual(hallazgos, [], '\n' + '\n'.join(repr(h) for h in hallazgos))


if __name__ == '__main__':
    unittest.main()
