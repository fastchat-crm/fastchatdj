"""Pruebas de `scripts/agregar_menu_resultados.py` con la base en memoria (nunca toca datos reales):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_agregar_menu_resultados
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

from scripts import agregar_menu_resultados as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

RED, PAUTA = '/publicaciones/resultados/', '/whatsapp/campanas/resultados-pauta/'
RED_ADMIN, PAUTA_ADMIN = '/seguridad/resultados-redes/', '/seguridad/resultados-pauta/'


class AgregarMenuResultadosTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        self.publicaciones = Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones', orden=0)
        self.campanas = Modulo.objects.create(url='/whatsapp/campanas/', nombre='Campañas masivas', orden=0)
        self.resumen = Modulo.objects.create(url='/seguridad/resumen-plataforma/', nombre='Resumen', orden=0)
        self.contenido = ModuloGrupo.objects.create(nombre='Contenido', icono='fa fa-photo-film', prioridad=20)
        self.contenido.modulos.add(self.publicaciones)
        self.seccion_campanas = ModuloGrupo.objects.create(nombre='Campañas', icono='fa fa-bullhorn', prioridad=40)
        self.seccion_campanas.modulos.add(self.campanas)
        self.plataforma = ModuloGrupo.objects.create(nombre='Plataforma', icono='fa fa-server', prioridad=80)
        self.plataforma.modulos.add(self.resumen)
        self.administrador = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Administrador'))[0]
        self.administrador.modulos.add(self.publicaciones, self.campanas, self.resumen)
        self.marketing = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Marketing'))[0]
        self.marketing.modulos.add(self.publicaciones, self.campanas)
        self.asesores = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Asesores'))[0]
        self.asesores.modulos.add(self.publicaciones)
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
        self.assertIn(f'Entrada {RED}: no existe; se crea "Resultados por red"', salida)
        self.assertIsNone(self.modulo(RED))
        self.assertEqual(os.listdir(self.directorio), [])

    def test_aplicar_idempotente_y_revertir(self):
        codigo, salida = self.correr('--aplicar')
        self.assertEqual(codigo, 0)
        self.assertIn('APLICADO', salida)
        respaldos = os.listdir(self.directorio)
        self.assertEqual(len(respaldos), 1)
        red, pauta, red_admin, pauta_admin = (self.modulo(u) for u in (RED, PAUTA, RED_ADMIN, PAUTA_ADMIN))
        self.assertEqual(list(red.modulogrupo_set.all()), [self.contenido])
        self.assertEqual(list(pauta.modulogrupo_set.all()), [self.seccion_campanas])
        self.assertEqual(list(red_admin.modulogrupo_set.all()), [self.plataforma])
        self.assertEqual((red.nombre, red.orden, pauta.nombre, red_admin.orden, pauta_admin.orden),
                         ('Resultados por red', 0, 'Resultados de pauta', 0, 1))
        self.assertEqual(set(red.groupmodulo_set.all()), {self.administrador, self.marketing})
        self.assertEqual(set(pauta.groupmodulo_set.all()), {self.administrador, self.marketing})
        self.assertEqual(set(red_admin.groupmodulo_set.all()), {self.administrador})
        codigo, salida = self.correr('--aplicar')
        self.assertIn('Nada que hacer', salida)
        self.assertEqual(len(os.listdir(self.directorio)), 1)
        ruta = os.path.join(self.directorio, respaldos[0])
        with open(ruta, encoding='utf-8') as archivo:
            self.assertTrue(json.load(archivo)['aplicado'])
        codigo, salida = self.correr('--revertir', ruta)
        self.assertIn('REVERTIDO', salida)
        for url in (RED, PAUTA, RED_ADMIN, PAUTA_ADMIN):
            modulo = self.modulo(url)
            self.assertFalse(modulo.status)
            self.assertEqual(modulo.modulogrupo_set.count(), 0)
            self.assertEqual(modulo.groupmodulo_set.count(), 0)

    def test_reactiva_y_mueve_una_entrada_que_ya_existia(self):
        from seguridad.models import Modulo
        vieja = Modulo.objects.create(url=RED, nombre='Viejo nombre', orden=9, status=False)
        self.seccion_campanas.modulos.add(vieja)
        self.correr('--aplicar')
        vieja.refresh_from_db()
        self.assertEqual((vieja.status, vieja.nombre, vieja.orden), (True, 'Resultados por red', 0))
        self.assertEqual(list(vieja.modulogrupo_set.all()), [self.contenido])
        ruta = os.path.join(self.directorio, os.listdir(self.directorio)[0])
        self.correr('--revertir', ruta)
        vieja.refresh_from_db()
        self.assertEqual((vieja.status, vieja.nombre, vieja.orden), (False, 'Viejo nombre', 9))
        self.assertEqual(list(vieja.modulogrupo_set.all()), [self.seccion_campanas])

    def test_con_la_seccion_analiticas_la_entrada_va_ahi_y_no_junto_a_publicaciones(self):
        from seguridad.models import ModuloGrupo
        resultados = ModuloGrupo.objects.create(nombre='Analíticas', icono='fa fa-chart-line', prioridad=20)
        codigo, salida = self.correr('--aplicar')
        self.assertEqual(codigo, 0, salida)
        self.assertEqual(list(self.modulo(RED).modulogrupo_set.all()), [resultados])
        self.assertEqual(list(self.modulo(PAUTA).modulogrupo_set.all()), [self.seccion_campanas])
        self.assertIn('Nada que hacer', self.correr('--aplicar')[1])

    def test_sin_seccion_no_aplica_nada(self):
        self.plataforma.status = False
        self.plataforma.save()
        with self.assertRaises(SystemExit):
            self.correr('--aplicar')
        self.assertIsNone(self.modulo(RED))
        self.assertEqual(os.listdir(self.directorio), [])

    def test_revertir_sin_ruta(self):
        codigo, salida = self.correr('--revertir')
        self.assertEqual(codigo, 2)
