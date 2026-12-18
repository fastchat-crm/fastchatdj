"""El dueño quitó el modo oscuro (18-dic-2026): la barra superior de `base.html` no ofrece el botón sol/luna y las
plantillas base arrancan en claro."""
import os

from django.conf import settings
from django.test import SimpleTestCase


def _leer(nombre):
    with open(os.path.join(settings.BASE_DIR, 'templates', nombre), encoding='utf-8') as archivo:
        return archivo.read()


class SinModoOscuroTest(SimpleTestCase):
    def test_la_barra_superior_no_tiene_el_boton_de_modo_oscuro(self):
        base = _leer('base.html')
        for marca in ('light-dark-mode', 'icofont-moon', 'icofont-sun'):
            self.assertNotIn(marca, base)

    def test_las_plantillas_base_arrancan_en_claro(self):
        for nombre in ('base.html', 'base_chat.html', 'base_lite.html'):
            self.assertIn('data-bs-theme="light"', _leer(nombre))
