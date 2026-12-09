"""Editor de URLs de un rol (`seguridad/view_grupourls.py`): guardar no borra los módulos que el formulario no pinta
(los que no están en ninguna sección activa del menú, como las llaves de permiso por red). Base en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_grupourls_conservar
"""
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import Client, TestCase  # noqa: E402

from whatsapp import estado_compartido  # noqa: E402
from whatsapp.test_cuentas_oauth import EstadoEnMemoria, base_en_memoria  # noqa: E402


class ConservarNoMostradosTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from autenticacion.models import PerfilAdministrativo, Usuario
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        estado = EstadoEnMemoria()
        for nombre in ('get', 'set', 'add', 'delete'):
            parche = mock.patch.object(estado_compartido, nombre, getattr(estado, nombre))
            parche.start()
            self.addCleanup(parche.stop)
        self.en_menu = Modulo.objects.create(nombre='Panel', url='/prueba/panel/', orden=1)
        self.en_menu_2 = Modulo.objects.create(nombre='Otra', url='/prueba/otra/', orden=2)
        self.en_seccion_inactiva = Modulo.objects.create(nombre='Vieja', url='/prueba/vieja/', orden=3)
        self.llave_red = Modulo.objects.create(nombre='Conversaciones WhatsApp', url='/whatsapp/conversaciones/',
                                               orden=4)
        activa = ModuloGrupo.objects.create(nombre='Sección', icono='fa fa-home', prioridad=1)
        activa.modulos.add(self.en_menu, self.en_menu_2)
        inactiva = ModuloGrupo.objects.create(nombre='Antigua', icono='fa fa-home', prioridad=2, status=False)
        inactiva.modulos.add(self.en_seccion_inactiva)
        self.rol, _ = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Cliente prueba'))
        self.rol.modulos.add(self.en_menu, self.en_seccion_inactiva, self.llave_red)
        admin = Usuario.objects.create(username='admin_prueba', is_superuser=True, is_staff=True,
                                       bienvenida_vista=True)
        PerfilAdministrativo.objects.create(usuario=admin)
        self.cliente = Client()
        self.cliente.force_login(admin)
        self.ruta = f'/seguridad/grupo/urls/{self.rol.pk}/cliente-prueba/'

    def guardar(self, *modulos):
        datos = {'action': 'change', 'pk': self.rol.pk, 'group': self.rol.group_id,
                 'modulos': [m.pk for m in modulos]}
        respuesta = self.cliente.post(self.ruta, datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.json()[0]['error'], respuesta.content)

    def asignados(self):
        return set(self.rol.modulos.values_list('pk', flat=True))

    def test_guardar_sin_cambios_conserva_todo(self):
        antes = self.asignados()
        self.guardar(self.en_menu)
        self.assertEqual(self.asignados(), antes)

    def test_quitar_y_agregar_del_menu_conserva_los_no_mostrados(self):
        self.guardar(self.en_menu_2)
        self.assertEqual(self.asignados(), {self.en_menu_2.pk, self.en_seccion_inactiva.pk, self.llave_red.pk})

    def test_desmarcar_todo_solo_quita_lo_del_menu(self):
        self.guardar()
        self.assertEqual(self.asignados(), {self.en_seccion_inactiva.pk, self.llave_red.pk})

    def test_un_modulo_no_mostrado_enviado_igual_queda(self):
        self.guardar(self.en_menu, self.llave_red)
        self.assertIn(self.llave_red.pk, self.asignados())
