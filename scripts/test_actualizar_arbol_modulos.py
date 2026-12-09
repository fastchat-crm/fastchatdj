"""Pruebas de `scripts/actualizar_arbol_modulos.py` sobre una SQLite en memoria. No escriben en /home/fastchat/respaldos.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_actualizar_arbol_modulos
"""
import contextlib
import io
import json
import os
import shutil
import tempfile
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import TestCase  # noqa: E402

from scripts import actualizar_arbol_modulos as script  # noqa: E402
from seguridad import arbol_modulos, etapas  # noqa: E402
from seguridad.test_arbol_modulos import crear_menu_aprobado  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402


class ActualizarArbolModulosTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from seguridad.models import ModuloGrupo
        self.modulos, self.secciones, self.rol = crear_menu_aprobado()
        self.secciones[etapas.MENSAJES_Y_PUBLICACIONES].modulos.remove(self.modulos['/comentarios/'])
        self.secciones[etapas.ANALITICAS].modulos.add(self.modulos['/comentarios/'])
        self.secciones[etapas.AJUSTES].modulos.add(self.modulos['/whatsapp/analytics/'])
        self.modulos['/crm/rag/'].nombre = 'Conocimiento RAG'
        self.modulos['/crm/rag/'].save()
        self.vacia = ModuloGrupo.objects.create(nombre='Seguimiento', icono='fa fa-comments', prioridad=95)
        self.directorio = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directorio, True)
        for parche in (mock.patch.object(script, 'DIRECTORIO_RESPALDO', self.directorio),
                       mock.patch.object(arbol_modulos, 'url_existe', lambda url: True)):
            parche.start()
            self.addCleanup(parche.stop)
        self.calcular = arbol_modulos.calcular_plan
        mock.patch.object(arbol_modulos, 'calcular_plan',
                          lambda m, s, **k: self.calcular(m, s, existe=lambda url: True, **k)).start()
        self.addCleanup(mock.patch.stopall)

    def correr(self, *argumentos):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            codigo = script.main(list(argumentos))
        return codigo, salida.getvalue()

    def estado(self):
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        return {
            'secciones': {g.id: (g.nombre, g.status, sorted(g.modulos.values_list('url', flat=True)))
                          for g in ModuloGrupo.objects.all()},
            'modulos': sorted(Modulo.objects.values_list('id', 'url', 'nombre', 'status', 'orden')),
            'roles': {gm.group.name: sorted(gm.modulos.values_list('id', flat=True)) for gm in GroupModulo.objects.all()},
        }

    def test_el_respaldo_de_verdad_no_es_el_de_las_pruebas(self):
        self.assertEqual(script.DIRECTORIO_RESPALDO, self.directorio)
        self.assertNotIn('/home/fastchat/respaldos', self.directorio)

    def test_la_vista_previa_dice_lo_que_pasara_fila_por_fila_y_no_escribe(self):
        antes = self.estado()
        codigo, salida = self.correr()
        self.assertEqual(codigo, 0)
        self.assertIn('ESTO ES LO QUE PASARÁ', salida)
        self.assertIn('Comentarios (/comentarios/): Analíticas -> Mensajes y publicaciones', salida)
        self.assertIn('Analítica de mensajes (/whatsapp/analytics/): Analíticas, Ajustes -> Analíticas', salida)
        self.assertIn('Conocimiento RAG -> Conocimiento (/crm/rag/)', salida)
        self.assertIn(f'Seguimiento (id {self.vacia.id})', salida)
        self.assertIn('Modo vista previa: no se escribió nada', salida)
        self.assertEqual(self.estado(), antes)
        self.assertEqual(os.listdir(self.directorio), [])

    def test_aplicar_deja_el_arbol_como_el_menu_sin_tocar_permisos_y_es_idempotente(self):
        roles = self.estado()['roles']
        codigo, salida = self.correr('--aplicar')
        self.assertEqual(codigo, 0, salida)
        estado = self.estado()
        self.assertEqual(estado['roles'], roles)
        self.assertIn('/comentarios/', estado['secciones'][self.secciones[etapas.MENSAJES_Y_PUBLICACIONES].id][2])
        self.assertNotIn('/comentarios/', estado['secciones'][self.secciones[etapas.ANALITICAS].id][2])
        self.assertNotIn('/whatsapp/analytics/', estado['secciones'][self.secciones[etapas.AJUSTES].id][2])
        self.assertFalse(estado['secciones'][self.vacia.id][1])
        self.assertIn((self.modulos['/crm/rag/'].id, '/crm/rag/', 'Conocimiento', True, self.modulos['/crm/rag/'].orden),
                      estado['modulos'])
        respaldos = os.listdir(self.directorio)
        self.assertEqual(len(respaldos), 1)
        with open(os.path.join(self.directorio, respaldos[0]), encoding='utf-8') as archivo:
            self.assertTrue(json.load(archivo)['aplicado'])
        self.assertTrue(self.calcular(*arbol_modulos.foto(), existe=lambda url: True)['sin_cambios'])
        codigo, salida = self.correr('--aplicar')
        self.assertEqual(codigo, 0)
        self.assertIn('Nada que aplicar', salida)
        self.assertEqual(self.estado(), estado)
        self.assertEqual(len(os.listdir(self.directorio)), 1)

    def test_revertir_deja_todo_como_estaba(self):
        antes = self.estado()
        self.correr('--aplicar')
        ruta = os.path.join(self.directorio, os.listdir(self.directorio)[0])
        codigo, salida = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0, salida)
        self.assertEqual(self.estado(), antes)

    def test_un_fallo_a_medias_no_deja_cambios(self):
        antes = self.estado()
        original = script.aplicar

        def falla(plan):
            original({**plan, 'desactivar': []})
            raise RuntimeError('corte a medias')
        with mock.patch.object(script, 'aplicar', falla), self.assertRaises(RuntimeError):
            self.correr('--aplicar')
        self.assertEqual(self.estado(), antes)
        respaldos = os.listdir(self.directorio)
        if respaldos:
            with open(os.path.join(self.directorio, respaldos[0]), encoding='utf-8') as archivo:
                respaldo = json.load(archivo)
            self.assertFalse(respaldo['aplicado'])
            codigo, salida = self.correr('--revertir', os.path.join(self.directorio, respaldos[0]))
            self.assertEqual(codigo, 2)
            self.assertIn('no hay nada que revertir', salida)

    def test_si_la_transaccion_no_confirma_el_respaldo_no_queda_aplicado(self):
        from django.db import transaction
        real = transaction.atomic
        profundidad = [0]

        @contextlib.contextmanager
        def falla_al_confirmar(*args, **kwargs):
            profundidad[0] += 1
            try:
                with real(*args, **kwargs):
                    yield
            finally:
                profundidad[0] -= 1
            if profundidad[0] == 0:
                raise RuntimeError('fallo al confirmar')
        with mock.patch.object(transaction, 'atomic', falla_al_confirmar), self.assertRaises(RuntimeError):
            self.correr('--aplicar')
        respaldos = os.listdir(self.directorio)
        self.assertEqual(len(respaldos), 1)
        with open(os.path.join(self.directorio, respaldos[0]), encoding='utf-8') as archivo:
            self.assertFalse(json.load(archivo)['aplicado'])

    def test_revertir_rechaza_respaldos_de_otros_scripts(self):
        ruta = os.path.join(self.directorio, 'otro.json')
        with open(ruta, 'w', encoding='utf-8') as archivo:
            json.dump({'aplicado': True, 'renombres': [], 'traslados': []}, archivo)
        antes = self.estado()
        codigo, _salida = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 2)
        self.assertEqual(self.estado(), antes)
