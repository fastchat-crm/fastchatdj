import re

from django.template.loader import render_to_string
from django.test import SimpleTestCase


class LimpiezaServiceWorkerTests(SimpleTestCase):

    def setUp(self):
        self.html = render_to_string('service_worker_unregister.html', {'csrf_token': 'token-de-prueba'})

    def test_no_espera_al_service_worker_para_limpiar(self):
        self.assertNotIn('serviceWorker.ready', self.html)

    def test_solo_limpia_si_la_pagina_llego_por_un_service_worker(self):
        self.assertIn('!navigator.serviceWorker.controller', self.html)

    def test_marca_en_cookie_que_sobrevive_al_login(self):
        self.assertIn("'limpieza_sw=' + VERSION", self.html)
        self.assertIn('max-age=31536000', self.html)

    def test_no_recarga_si_el_usuario_ya_interactuo(self):
        recargas = re.findall(r'window\.location\.href = window\.location\.href', self.html)
        self.assertEqual(len(recargas), 1)
        self.assertRegex(self.html, r'if \(!ocupado\) \{\s*window\.location\.href = window\.location\.href;')
        for evento in ('pointerdown', 'keydown', 'input', 'submit'):
            self.assertIn("'%s'" % evento, self.html)

    def test_envia_el_token_csrf_de_la_pagina(self):
        self.assertIn("datos.append('csrfmiddlewaretoken', 'token-de-prueba')", self.html)
