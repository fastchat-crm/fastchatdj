"""Regla del dueño: quien está invitado a una cuenta (supervisor o asesor en PerfilSesionWhatsApp) no la desconecta
ni la elimina. Cubre el tablero «Redes conectadas» (WhatsApp Baileys y API) y las pantallas de cuentas de Instagram,
Facebook y TikTok: el invitado recibe «no encontrada» y nada cambia; el dueño sigue pudiendo. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_invitados_no_desconectan
"""
import json
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class _Base(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        cache.clear()
        self.dueno = Usuario.objects.create(username='dueno_redes', is_staff=True)
        self.supervisor = Usuario.objects.create(username='sup_redes', is_staff=True)
        self.asesor = Usuario.objects.create(username='ase_redes', is_staff=True)

    def cuenta(self, proveedor):
        from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
        sesion = SesionWhatsApp.objects.create(nombre=f'Cuenta {proveedor}', proveedor=proveedor, estado='conectado',
                                               usuario=self.dueno, session_id=f'{proveedor}-redes')
        PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=self.supervisor, rol='supervisor')
        PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=self.asesor, rol='asesor')
        return sesion

    def post(self, vista, usuario, datos):
        request = RequestFactory().post('/x/', datos)
        request.user = usuario
        with mock.patch('whatsapp.view_sesiones.WhatsAppService'):
            return json.loads(vista(request).content)

    def intacta(self, sesion):
        from whatsapp.models import SesionWhatsApp
        fila = SesionWhatsApp.objects.get(pk=sesion.pk)
        return (fila.status, fila.estado) == (True, 'conectado')


class TableroWhatsAppTest(_Base):
    def test_invitados_no_desconectan_ni_eliminan(self):
        from whatsapp.view_sesiones import _accion_delete, _accion_delete_bulk, _accion_disconnect
        for proveedor in ('baileys', 'meta'):
            sesion = self.cuenta(proveedor)
            for invitado in (self.supervisor, self.asesor):
                self.assertTrue(self.post(_accion_disconnect, invitado, {'id': sesion.pk})['error'], proveedor)
                self.assertTrue(self.post(_accion_delete, invitado, {'id': sesion.pk})[0]['error'], proveedor)
                self.assertEqual(self.post(_accion_delete_bulk, invitado, {'ids': str(sesion.pk)})['eliminadas'], 0)
                self.assertTrue(self.intacta(sesion), (proveedor, invitado.username))
            sesion.delete()

    def test_el_dueno_desconecta_y_elimina(self):
        from whatsapp.models import SesionWhatsApp
        from whatsapp.view_sesiones import _accion_delete, _accion_disconnect
        for proveedor in ('baileys', 'meta'):
            sesion = self.cuenta(proveedor)
            self.assertFalse(self.post(_accion_disconnect, self.dueno, {'id': sesion.pk})['error'], proveedor)
            self.assertEqual(SesionWhatsApp.objects.get(pk=sesion.pk).estado, 'desconectado')
            self.assertFalse(self.post(_accion_delete, self.dueno, {'id': sesion.pk})['error'], proveedor)
            self.assertFalse(SesionWhatsApp.objects.get(pk=sesion.pk).status)
            sesion.delete()


class CuentasDeCadaRedTest(_Base):
    REDES = (('instagram', 'instagram.view_cuentas'), ('messenger', 'facebook.view_cuentas'),
             ('tiktok', 'tiktok.view_cuentas'))

    def vista(self, modulo):
        import importlib
        return importlib.import_module(modulo)._procesar_accion

    def test_invitados_no_eliminan(self):
        for proveedor, modulo in self.REDES:
            sesion = self.cuenta(proveedor)
            for invitado in (self.supervisor, self.asesor):
                respuesta = self.post(self.vista(modulo), invitado, {'action': 'delete', 'pk': sesion.pk})
                self.assertTrue(respuesta['error'], (proveedor, invitado.username))
                self.assertTrue(self.intacta(sesion), (proveedor, invitado.username))
            sesion.delete()

    def test_el_dueno_elimina(self):
        from whatsapp.models import SesionWhatsApp
        for proveedor, modulo in self.REDES:
            sesion = self.cuenta(proveedor)
            respuesta = self.post(self.vista(modulo), self.dueno, {'action': 'delete', 'pk': sesion.pk})
            self.assertFalse(respuesta['error'], (proveedor, respuesta))
            self.assertFalse(SesionWhatsApp.objects.get(pk=sesion.pk).status, proveedor)
            sesion.delete()
