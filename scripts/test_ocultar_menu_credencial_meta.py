"""Pruebas de `scripts/ocultar_menu_credencial_meta.py` sobre una SQLite en memoria (nunca la base real).

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_ocultar_menu_credencial_meta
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

from scripts import ocultar_menu_credencial_meta as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402


class OcultarMenuCredencialMetaTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        self.plataforma = ModuloGrupo.objects.create(nombre='Plataforma', icono='fa fa-cog', prioridad=80)
        self.otra = ModuloGrupo.objects.create(nombre='Conexiones', icono='fa fa-plug', prioridad=20)
        self.vieja = Modulo.objects.create(url=script.URL, nombre='Credenciales Meta App', orden=0)
        self.conexiones = Modulo.objects.create(url='/seguridad/conexiones/', nombre='Conexiones de la plataforma', orden=0)
        self.plataforma.modulos.add(self.vieja, self.conexiones)
        self.otra.modulos.add(self.vieja)
        self.rol = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Administrador'))[0]
        self.rol.modulos.add(self.vieja, self.conexiones)
        self.directorio = tempfile.mkdtemp()
        parche = mock.patch.object(script, 'DIRECTORIO_RESPALDO', self.directorio)
        parche.start()
        self.addCleanup(parche.stop)

    def correr(self, *argv):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            codigo = script.main(list(argv))
        return codigo, salida.getvalue()

    def test_vista_previa_no_escribe(self):
        codigo, texto = self.correr()
        self.assertEqual(codigo, 0)
        self.assertIn('sale de Conexiones, Plataforma', texto)
        self.assertIn('Modo vista previa', texto)
        self.assertEqual({s['id'] for s in script.foto()[0]['secciones']}, {self.plataforma.id, self.otra.id})
        self.assertEqual(os.listdir(self.directorio), [])

    def test_aplicar_respalda_quita_y_revertir_devuelve(self):
        from seguridad.models import Modulo
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0)
        self.assertEqual(script.foto()[0]['secciones'], [])
        self.vieja.refresh_from_db()
        self.assertTrue(self.vieja.status)
        self.assertEqual(set(self.rol.modulos.values_list('url', flat=True)), {script.URL, '/seguridad/conexiones/'})
        self.assertIn(self.conexiones, self.plataforma.modulos.all())
        archivos = os.listdir(self.directorio)
        self.assertEqual(len(archivos), 1)
        ruta = os.path.join(self.directorio, archivos[0])
        self.assertTrue(json.load(open(ruta))['aplicado'])
        self.assertIn('Nada que aplicar', self.correr('--aplicar')[1])
        self.assertEqual(len(os.listdir(self.directorio)), 1)
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0)
        self.assertEqual({s['id'] for s in script.foto()[0]['secciones']}, {self.plataforma.id, self.otra.id})
        self.assertEqual(Modulo.objects.filter(url=script.URL).count(), 1)

    def test_revertir_rechaza_un_respaldo_sin_aplicar(self):
        ruta = os.path.join(self.directorio, 'x.json')
        json.dump({'quitar': [], 'aplicado': False}, open(ruta, 'w'))
        self.assertEqual(self.correr('--revertir', ruta)[0], 2)
