"""Contactos de una cuenta pausada: se ven como historial (`permisos_sesion.contactos_historial`) pero no entran en
lo que envía (`contactos_visibles`).

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_contactos_historial
"""
import os

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import permisos_sesion  # noqa: E402
from whatsapp.models import Contacto, SesionWhatsApp  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class ContactosHistorialTest(TestCase):
    def test_la_cuenta_pausada_se_ve_en_el_historial_pero_no_para_enviar(self):
        dueno = Usuario.objects.create(username='dueno_hist')
        otro = Usuario.objects.create(username='otro_hist')
        pausada = SesionWhatsApp.objects.create(nombre='Pausada', usuario=dueno, activo=False, session_id='p1')
        ajena = SesionWhatsApp.objects.create(nombre='Ajena', usuario=otro, activo=False, session_id='p2')
        mio = Contacto.objects.create(sesion=pausada, contacto_nombre='Ana', contacto_numero='593990000001')
        Contacto.objects.create(sesion=ajena, contacto_nombre='Beto', contacto_numero='593990000002')
        self.assertEqual(list(permisos_sesion.contactos_historial(dueno)), [mio])
        self.assertEqual(list(permisos_sesion.contactos_visibles(dueno)), [])
