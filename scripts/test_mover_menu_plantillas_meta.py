"""Pruebas de `scripts/mover_menu_plantillas_meta.py` con la base en memoria (nunca toca datos reales):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_mover_menu_plantillas_meta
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

from scripts import mover_menu_plantillas_meta as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402


class MoverMenuPlantillasMetaTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        self.plantillas = Modulo.objects.create(url=script.URL, nombre='Plantillas Meta', orden=3)
        self.campanas = Modulo.objects.create(url='/whatsapp/campanas/', nombre='Campañas masivas', orden=0)
        self.conversaciones = Modulo.objects.create(url='/conversaciones/', nombre='Conversaciones', orden=1)
        self.respuestas = Modulo.objects.create(url=script.URL_ANCLA, nombre='Respuestas automáticas', orden=3)
        self.videos = Modulo.objects.create(url='/publicaciones/todas/videos/', nombre='Videos', orden=6)
        self.seccion_campanas = ModuloGrupo.objects.create(nombre='Campañas', icono='fa fa-bullhorn', prioridad=4)
        self.seccion_campanas.modulos.add(self.campanas, self.plantillas)
        self.mensajes = ModuloGrupo.objects.create(nombre=script.SECCION_DESTINO, icono='fa fa-comments', prioridad=0)
        self.mensajes.modulos.add(self.conversaciones, self.respuestas, self.videos)
        self.inactiva = ModuloGrupo.objects.create(nombre='WhatsApp', icono='fa fa-whatsapp', prioridad=5,
                                                   status=False)
        self.inactiva.modulos.add(self.plantillas)
        self.cliente = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Cliente'))[0]
        self.cliente.modulos.add(self.plantillas, self.campanas)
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

    def orden_en(self, seccion):
        filas = seccion.modulos.filter(status=True).values('id', 'orden', 'url')
        return [m['url'] for m in sorted(filas, key=lambda m: (m['orden'], m['id']))]

    def test_vista_previa_no_escribe(self):
        codigo, salida = self.correr()
        self.assertEqual(codigo, 0)
        self.assertIn('Modo vista previa', salida)
        self.assertIn('Se quita de: Campañas', salida)
        self.assertIn('después de "Respuestas automáticas"', salida)
        self.assertIn('Orden: 3 -> 4', salida)
        self.assertEqual(self.orden_en(self.seccion_campanas), ['/whatsapp/campanas/', script.URL])
        self.plantillas.refresh_from_db()
        self.assertEqual(self.plantillas.orden, 3)
        self.assertEqual(os.listdir(self.directorio), [])

    def test_aplicar_queda_despues_de_respuestas_idempotente_y_revertir(self):
        codigo, salida = self.correr('--aplicar')
        self.assertEqual(codigo, 0, salida)
        self.assertIn('APLICADO', salida)
        self.assertEqual(self.orden_en(self.seccion_campanas), ['/whatsapp/campanas/'])
        self.assertEqual(self.orden_en(self.mensajes),
                         ['/conversaciones/', script.URL_ANCLA, script.URL, '/publicaciones/todas/videos/'])
        self.assertTrue(self.inactiva.modulos.filter(pk=self.plantillas.pk).exists())
        self.assertEqual(list(self.plantillas.groupmodulo_set.all()), [self.cliente])
        self.assertIn('Nada que hacer', self.correr('--aplicar')[1])
        self.assertEqual(len(os.listdir(self.directorio)), 1)
        ruta = os.path.join(self.directorio, os.listdir(self.directorio)[0])
        with open(ruta, encoding='utf-8') as archivo:
            self.assertTrue(json.load(archivo)['aplicado'])
        codigo, salida = self.correr('--revertir', ruta)
        self.assertIn('REVERTIDO', salida)
        self.plantillas.refresh_from_db()
        self.assertEqual(self.plantillas.orden, 3)
        self.assertEqual(set(self.plantillas.modulogrupo_set.all()), {self.seccion_campanas, self.inactiva})
        self.assertEqual(list(self.plantillas.groupmodulo_set.all()), [self.cliente])

    def test_sin_respuestas_automaticas_va_al_final(self):
        self.respuestas.status = False
        self.respuestas.save()
        self.correr('--aplicar')
        self.assertEqual(self.orden_en(self.mensajes),
                         ['/conversaciones/', '/publicaciones/todas/videos/', script.URL])

    def test_no_cambia_el_orden_si_ya_queda_despues(self):
        self.plantillas.orden = 5
        self.plantillas.save()
        codigo, salida = self.correr()
        self.assertIn('Orden: sin cambio', salida)
        self.correr('--aplicar')
        self.plantillas.refresh_from_db()
        self.assertEqual(self.plantillas.orden, 5)

    def test_sin_seccion_destino_no_aplica_nada(self):
        self.mensajes.status = False
        self.mensajes.save()
        with self.assertRaises(SystemExit):
            self.correr('--aplicar')
        self.assertEqual(self.orden_en(self.seccion_campanas), ['/whatsapp/campanas/', script.URL])
        self.assertEqual(os.listdir(self.directorio), [])

    def test_revertir_sin_ruta(self):
        codigo, salida = self.correr('--revertir')
        self.assertEqual(codigo, 2)
        self.assertIn('Falta la ruta', salida)
