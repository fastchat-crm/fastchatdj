"""Barra inferior de tipos, etiquetas de salida y botones del sistema en el editor visual de flujos (lote L1).

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_editor_barra
"""
import os
import re
from types import SimpleNamespace

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core import checks  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import SimpleTestCase  # noqa: E402

from crm.models import OpcionDepartamentoChatBot  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def render(nodos):
    return render_to_string('crm/departamento_chatbots/editor_canvas.html', {
        'filtro': SimpleNamespace(pk=7, nombre='Ventas', color='#2563eb', activo_tradicional=True),
        'canvas_data': {'nodos': nodos},
    })


class BarraInferior(SimpleTestCase):
    def test_tipos_validos_y_guia(self):
        html = render([])
        tipos = re.findall(r'class="dpc-paleta-item" draggable="true" data-tipo="([a-z_]+)"', html)
        validos = {v for v, _ in OpcionDepartamentoChatBot.TIPOS_NODO}
        self.assertGreaterEqual(len(tipos), 8)
        self.assertTrue(set(tipos) <= validos, set(tipos) - validos)
        self.assertTrue('Para unir pasos, arrastra el punto lateral de uno hasta el otro.' in html, 'Para unir pasos, arrastra el punto lateral de uno hasta el otro.')
        self.assertFalse('lateal' in html, 'lateal')

    def test_botones_del_sistema_sin_verde_ni_outline(self):
        html = render([])
        self.assertTrue('class="dpc-shell fc-botones"' in html, 'class="dpc-shell fc-botones"')
        self.assertTrue('/static/css/core/componentes.css' in html, '/static/css/core/componentes.css')
        self.assertFalse('btn-success' in html, 'btn-success')
        self.assertFalse('btn-outline' in html, 'btn-outline')
        self.assertGreaterEqual(html.count('class="modal fade fc-botones"'), 3)
        self.assertTrue(re.search(r'dpchat_canvas\.css\?v\d+\.\d+', html))
        self.assertTrue(re.search(r'dpchat_canvas\.js\?v\d+\.\d+', html))


class Javascript(SimpleTestCase):
    def setUp(self):
        self.js = leer('static/js/dpchat_canvas.js')

    def test_etiquetas_con_textcontent(self):
        cuerpo = self.js[self.js.index('function ponerEtiquetasSalida'):self.js.index('function ponerEtiquetasSalida') + 600]
        self.assertRegex(cuerpo, r'tag\.textContent = [^;]*s\.etiqueta')
        self.assertNotIn('innerHTML', cuerpo)

    def test_paleta_abre_formulario_con_tipo(self):
        self.assertIn("abrirFormNodo(0, item.dataset.tipo)", self.js)
        self.assertIn("abrirFormNodo(0, tipo)", self.js)
        self.assertIn("aplicarTipoFormulario(bodyEl, tipo)", self.js)
        self.assertRegex(self.js, r"bindNuevoPasoBtn\(null\);\n\s+bindPaleta\(\);\n\s+return;")

    def test_drop_solo_acepta_tipos_de_la_barra(self):
        self.assertIn('permitidos.indexOf(tipo) < 0', self.js)
        self.assertNotIn('[data-tipo="\' + tipo', self.js)

    def test_sin_comentarios_nuevos(self):
        for ruta in ('static/js/dpchat_canvas.js', 'static/stylenew/dpchat_canvas.css'):
            fuente = leer(ruta)
            nuevo = fuente[fuente.find('dpc-out-label') if ruta.endswith('.css') else fuente.find('function bindPaleta'):]
            self.assertNotRegex(nuevo, r'(^|\s)//|/\*', ruta)

    def test_checks(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])


class BajasDeL0(SimpleTestCase):
    def test_activo_manda_x_requested_with_y_texto_prudente(self):
        js = leer('static/js/dpchat_activo.js')
        self.assertEqual(js.count("'X-Requested-With': 'XMLHttpRequest'"), 2)
        self.assertTrue('pueden seguir si el cliente responde' in js)
        self.assertFalse('seguirán hasta terminar' in js)

    def test_controles_de_44_en_celular(self):
        css = leer('static/stylenew/dpchat_canvas.css')
        self.assertTrue('.dpc-toolbar > .btn,' in css)
        self.assertRegex(css, r'\.dpc-search \.form-control \{\n\s+min-height: 44px;')
