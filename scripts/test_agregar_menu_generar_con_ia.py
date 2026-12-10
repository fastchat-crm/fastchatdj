"""Pruebas de `scripts/agregar_menu_generar_con_ia.py` con la base en memoria (nunca toca datos reales):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_agregar_menu_generar_con_ia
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

from scripts import agregar_menu_generar_con_ia as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402


class AgregarMenuGenerarConIATest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        self.planificador = Modulo.objects.create(url=script.URL_PLANIFICADOR, nombre='Planificador', orden=0)
        self.conexiones = Modulo.objects.create(url='/whatsapp/sesiones/', nombre='Conexión de redes sociales', orden=1)
        self.seccion = ModuloGrupo.objects.create(nombre='Conexión y Planificación', icono='fa fa-calendar', prioridad=0)
        self.seccion.modulos.add(self.planificador, self.conexiones)
        self.vieja = ModuloGrupo.objects.create(nombre='Contenido', icono='fa fa-photo-film', prioridad=20, status=False)
        self.vieja.modulos.add(self.planificador)
        self.cliente = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Cliente'))[0]
        self.cliente.modulos.add(self.planificador, self.conexiones)
        self.administrador = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Administrador'))[0]
        self.administrador.modulos.add(self.planificador)
        self.asesores = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Asesores'))[0]
        self.asesores.modulos.add(self.conexiones)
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

    def modulo(self):
        from seguridad.models import Modulo
        return Modulo.objects.filter(url=script.URL).first()

    def test_vista_previa_no_escribe(self):
        codigo, salida = self.correr()
        self.assertEqual(codigo, 0)
        self.assertIn('Modo vista previa', salida)
        self.assertIn('se crea "Generar con IA"', salida)
        self.assertIn('Conexión y Planificación', salida)
        self.assertIsNone(self.modulo())
        self.assertEqual(os.listdir(self.directorio), [])

    def test_aplicar_queda_debajo_del_planificador_idempotente_y_revertir(self):
        from seguridad.models import Modulo
        codigo, salida = self.correr('--aplicar')
        self.assertEqual(codigo, 0, salida)
        self.assertIn('APLICADO', salida)
        modulo = self.modulo()
        self.assertEqual((modulo.nombre, modulo.orden, modulo.perfil, modulo.status), ('Generar con IA', 0, 'ambos', True))
        self.assertEqual(list(modulo.modulogrupo_set.all()), [self.seccion])
        self.assertEqual(set(modulo.groupmodulo_set.all()), {self.cliente, self.administrador})
        orden = sorted(self.seccion.modulos.filter(status=True).values('id', 'orden', 'url'),
                       key=lambda m: (m['orden'], m['id']))
        self.assertEqual([m['url'] for m in orden], [script.URL_PLANIFICADOR, script.URL, '/whatsapp/sesiones/'])
        self.assertIn('Nada que hacer', self.correr('--aplicar')[1])
        self.assertEqual(len(os.listdir(self.directorio)), 1)
        ruta = os.path.join(self.directorio, os.listdir(self.directorio)[0])
        with open(ruta, encoding='utf-8') as archivo:
            self.assertTrue(json.load(archivo)['aplicado'])
        codigo, salida = self.correr('--revertir', ruta)
        self.assertIn('REVERTIDO', salida)
        modulo = Modulo.objects.get(pk=modulo.pk)
        self.assertFalse(modulo.status)
        self.assertEqual((modulo.modulogrupo_set.count(), modulo.groupmodulo_set.count()), (0, 0))

    def test_reactiva_una_entrada_que_ya_existia(self):
        from seguridad.models import Modulo
        vieja = Modulo.objects.create(url=script.URL, nombre='Crear con IA', orden=9, perfil='cliente', status=False)
        self.vieja.modulos.add(vieja)
        self.correr('--aplicar')
        vieja.refresh_from_db()
        self.assertEqual((vieja.status, vieja.nombre, vieja.orden, vieja.perfil), (True, 'Generar con IA', 0, 'ambos'))
        self.assertEqual(list(vieja.modulogrupo_set.all()), [self.seccion])
        ruta = os.path.join(self.directorio, os.listdir(self.directorio)[0])
        self.correr('--revertir', ruta)
        vieja.refresh_from_db()
        self.assertEqual((vieja.status, vieja.nombre, vieja.orden, vieja.perfil), (False, 'Crear con IA', 9, 'cliente'))
        self.assertEqual(list(vieja.modulogrupo_set.all()), [self.vieja])

    def test_sin_planificador_no_aplica_nada(self):
        self.planificador.status = False
        self.planificador.save()
        with self.assertRaises(SystemExit):
            self.correr('--aplicar')
        self.assertIsNone(self.modulo())
        self.assertEqual(os.listdir(self.directorio), [])

    def test_revertir_sin_ruta(self):
        codigo, salida = self.correr('--revertir')
        self.assertEqual(codigo, 2)
        self.assertIn('Falta la ruta', salida)
