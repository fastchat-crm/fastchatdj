from django.test import TestCase

from seguridad.models import Configuracion


class TerminosDeFabricaTest(TestCase):
    def test_sin_texto_guardado_muestra_los_terminos_de_fabrica(self):
        html = self.client.get('/terminosycondiciones/').content.decode()
        self.assertIn('0928541556001', html)
        self.assertIn('https://www.tiktok.com/legal/terms-of-service', html)
        self.assertNotIn('{%', html)

    def test_texto_guardado_reemplaza_al_de_fabrica(self):
        Configuracion.objects.create(nombre_empresa='Empresa Inventada', terminosycondiciones='<p>Texto editable</p>')
        html = self.client.get('/terminosycondiciones/').content.decode()
        self.assertIn('Texto editable', html)
        self.assertNotIn('0928541556001', html)

    def test_privacidad_no_muestra_los_terminos(self):
        html = self.client.get('/privacidad/').content.decode()
        self.assertNotIn('Ley aplicable', html)
