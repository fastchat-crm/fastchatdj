"""Pruebas de `scripts/unificar_menu_contactos.py` con la base en memoria (nunca toca datos reales):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_unificar_menu_contactos
"""
import contextlib
import io
import json
import os
import tempfile
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import TestCase

from scripts import unificar_menu_contactos as script
from whatsapp.test_cuentas_oauth import base_en_memoria


class MenuDeContactosTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        self.por_red = [Modulo.objects.create(url=url, nombre=f'Contactos {url}') for url in script.ANTERIORES]
        self.otro = Modulo.objects.create(url='/whatsapp/etiquetas/', nombre='Etiquetas')
        self.seguimiento = ModuloGrupo.objects.create(nombre='Seguimiento', icono='fa fa-comments', prioridad=3)
        self.seguimiento.modulos.add(*self.por_red, self.otro)
        self.admin = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Administrador'))[0]
        self.admin.modulos.add(*self.por_red, self.otro)
        self.sin_contactos = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Marketing'))[0]
        self.sin_contactos.modulos.add(self.otro)
        self.directorio = tempfile.mkdtemp()
        parches = [mock.patch.object(script, 'DIRECTORIO_RESPALDO', self.directorio),
                   mock.patch.object(script, 'rutas_desplegadas', return_value=True)]
        for parche in parches:
            parche.start()
            self.addCleanup(parche.stop)

    def correr(self, *argumentos):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            codigo = script.main(list(argumentos))
        return codigo, salida.getvalue()

    def entrada(self):
        from seguridad.models import Modulo
        return Modulo.objects.filter(url='/contactos/').first()

    def test_la_vista_previa_no_escribe_nada(self):
        codigo, texto = self.correr()
        self.assertEqual(codigo, 0)
        self.assertIn('Modo vista previa', texto)
        self.assertIsNone(self.entrada())
        self.assertEqual(os.listdir(self.directorio), [])

    def test_aplicar_crea_la_entrada_la_pone_en_seguimiento_y_conserva_los_permisos_por_red(self):
        codigo, _texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0)
        entrada = self.entrada()
        self.assertTrue(entrada.status)
        self.assertEqual(entrada.nombre, 'Contactos')
        self.assertEqual(sorted(self.seguimiento.modulos.values_list('url', flat=True)), ['/contactos/', '/whatsapp/etiquetas/'])
        self.assertIn(entrada, self.admin.modulos.all())
        self.assertNotIn(entrada, self.sin_contactos.modulos.all())
        self.assertEqual(sorted(self.admin.modulos.values_list('url', flat=True)),
                         sorted([*script.ANTERIORES, '/contactos/', '/whatsapp/etiquetas/']))
        from seguridad.models import Modulo
        self.assertTrue(all(Modulo.objects.get(pk=m.pk).status for m in self.por_red))
        archivos = os.listdir(self.directorio)
        self.assertEqual(len(archivos), 1)
        with open(os.path.join(self.directorio, archivos[0]), encoding='utf-8') as archivo:
            self.assertTrue(json.load(archivo)['aplicado'])

    def test_aplicar_dos_veces_no_cambia_nada_la_segunda(self):
        self.correr('--aplicar')
        _codigo, texto = self.correr('--aplicar')
        self.assertIn('Nada que aplicar', texto)
        self.assertEqual(len(os.listdir(self.directorio)), 1)

    def test_revertir_devuelve_el_menu_y_los_roles(self):
        self.correr('--aplicar')
        ruta = os.path.join(self.directorio, os.listdir(self.directorio)[0])
        codigo, _texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0)
        self.assertFalse(self.entrada().status)
        self.assertEqual(sorted(self.seguimiento.modulos.values_list('url', flat=True)),
                         sorted([*script.ANTERIORES, '/whatsapp/etiquetas/']))
        self.assertNotIn(self.entrada(), self.admin.modulos.all())

    def test_sin_el_codigo_desplegado_no_aplica(self):
        with mock.patch.object(script, 'rutas_desplegadas', return_value=False):
            codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 2)
        self.assertIn('no resuelve', texto)
        self.assertIsNone(self.entrada())

    def test_la_ruta_unificada_resuelve_a_la_vista_del_script(self):
        from django.urls import resolve
        self.assertEqual(resolve(script.ENTRADA[0]).func.__name__, script.VISTA)
