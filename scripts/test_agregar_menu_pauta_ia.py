"""Pruebas de `scripts/agregar_menu_pauta_ia.py` con la base en memoria (nunca toca datos reales):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_agregar_menu_pauta_ia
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

from django.test import TestCase  # noqa: E402

from scripts import agregar_menu_pauta_ia as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

CLIENTE, ADMIN = '/whatsapp/campanas/pauta-ia/', '/seguridad/pauta-ia/'


class AgregarMenuPautaIaTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        self.campanas = Modulo.objects.create(url='/whatsapp/campanas/', nombre='Campañas masivas', orden=0)
        self.resumen = Modulo.objects.create(url='/seguridad/resumen-plataforma/', nombre='Resumen', orden=0)
        self.seccion_campanas = ModuloGrupo.objects.create(nombre='Campañas', icono='fa fa-bullhorn', prioridad=40)
        self.seccion_campanas.modulos.add(self.campanas)
        self.plataforma = ModuloGrupo.objects.create(nombre='Plataforma', icono='fa fa-server', prioridad=80)
        self.plataforma.modulos.add(self.resumen)
        self.administrador = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Administrador'))[0]
        self.administrador.modulos.add(self.campanas, self.resumen)
        self.marketing = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Marketing'))[0]
        self.marketing.modulos.add(self.campanas)
        self.asesores = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Asesores'))[0]
        self.asesores.modulos.add(self.campanas)
        self.directorio = tempfile.mkdtemp()
        for parche in (mock.patch.object(script, 'DIRECTORIO_RESPALDO', self.directorio),
                       mock.patch.object(script, 'preparar_django')):
            parche.start()
            self.addCleanup(parche.stop)

    def correr(self, *argumentos):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            codigo = script.main(list(argumentos))
        return codigo, salida.getvalue()

    def modulo(self, url):
        from seguridad.models import Modulo
        return Modulo.objects.filter(url=url).first()

    def test_vista_previa_no_escribe(self):
        codigo, salida = self.correr()
        self.assertEqual(codigo, 0)
        self.assertIn('Modo vista previa', salida)
        self.assertIn(f'Entrada {CLIENTE}: no existe; se crea "Pauta con IA"', salida)
        self.assertIsNone(self.modulo(CLIENTE))
        self.assertEqual(os.listdir(self.directorio), [])

    def test_aplicar_idempotente_y_revertir(self):
        codigo, salida = self.correr('--aplicar')
        self.assertEqual(codigo, 0)
        self.assertIn('APLICADO', salida)
        respaldos = os.listdir(self.directorio)
        self.assertEqual(len(respaldos), 1)
        self.assertTrue(respaldos[0].startswith('menu_pauta_ia_respaldo_'))
        cliente, admin = self.modulo(CLIENTE), self.modulo(ADMIN)
        self.assertEqual(list(cliente.modulogrupo_set.all()), [self.seccion_campanas])
        self.assertEqual(list(admin.modulogrupo_set.all()), [self.plataforma])
        self.assertEqual((cliente.nombre, cliente.orden, admin.orden), ('Pauta con IA', 6, 2))
        self.assertEqual(set(cliente.groupmodulo_set.all()), {self.administrador, self.marketing})
        self.assertEqual(set(admin.groupmodulo_set.all()), {self.administrador})
        codigo, salida = self.correr('--aplicar')
        self.assertIn('Nada que hacer', salida)
        self.assertEqual(len(os.listdir(self.directorio)), 1)
        ruta = os.path.join(self.directorio, respaldos[0])
        with open(ruta, encoding='utf-8') as archivo:
            self.assertTrue(json.load(archivo)['aplicado'])
        codigo, salida = self.correr('--revertir', ruta)
        self.assertIn('REVERTIDO', salida)
        for url in (CLIENTE, ADMIN):
            modulo = self.modulo(url)
            self.assertFalse(modulo.status)
            self.assertEqual(modulo.modulogrupo_set.count(), 0)
            self.assertEqual(modulo.groupmodulo_set.count(), 0)

    def test_sin_seccion_no_aplica_nada(self):
        self.plataforma.status = False
        self.plataforma.save()
        with self.assertRaises(SystemExit):
            self.correr('--aplicar')
        self.assertIsNone(self.modulo(CLIENTE))
        self.assertEqual(os.listdir(self.directorio), [])
