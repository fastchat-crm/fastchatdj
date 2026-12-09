"""Pruebas de `scripts/unificar_menu_guias.py` (guías de uso unificadas) sobre una SQLite en memoria.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_unificar_menu_guias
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

from scripts import unificar_menu_guias as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

NOMBRES_ANTES = {
    '/whatsapp/centro/': 'Guía de uso', '/instagram/centro/': 'Centro Instagram', '/facebook/centro/': 'Centro Facebook',
    '/tiktok/centro/': 'Centro TikTok', '/crm/centro/': 'Centro CRM e IA',
}
NOMBRES_DESPUES = {
    '/whatsapp/centro/': 'Guía de WhatsApp', '/instagram/centro/': 'Guía de Instagram', '/facebook/centro/': 'Guía de Facebook',
    '/tiktok/centro/': 'Guía de TikTok', '/crm/centro/': 'Guía del CRM e IA',
}


class UnificarMenuGuiasTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from seguridad.semilla_anterior import secciones_anteriores
        SECCIONES = secciones_anteriores()
        from unittest import mock as simulacion
        semilla = simulacion.patch('seguridad.management.commands.seed_modulos.SECCIONES', SECCIONES)
        semilla.start()
        self.addCleanup(semilla.stop)
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        self.modulos, self.secciones = {}, {}
        for posicion, seccion in enumerate(SECCIONES, start=1):
            grupo = ModuloGrupo.objects.create(nombre=seccion['nombre'], icono=seccion['icono'], prioridad=posicion * 10)
            self.secciones[seccion['nombre']] = grupo
            for url, nombre, orden in seccion['modulos']:
                self.modulos[url] = Modulo.objects.create(url=url, nombre=NOMBRES_ANTES.get(url, nombre),
                                                          orden=0 if url == script.GUIA_CRM else orden)
                if url != script.GUIA_CRM:
                    grupo.modulos.add(self.modulos[url])
        self.secciones['Asistente IA'].modulos.add(self.modulos[script.GUIA_CRM])
        self.roles = {}
        for nombre, urls in (('Administrador', list(self.modulos)), ('Marca', ['/instagram/centro/', '/crm/centro/'])):
            self.roles[nombre] = GroupModulo.objects.get_or_create(group=Group.objects.create(name=nombre))[0]
            self.roles[nombre].modulos.add(*(self.modulos[url] for url in urls))
        self.directorio = tempfile.mkdtemp()
        parche = mock.patch.object(script, 'DIRECTORIO_RESPALDO', self.directorio)
        parche.start()
        self.addCleanup(parche.stop)

    def correr(self, *argumentos):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            codigo = script.main(list(argumentos))
        return codigo, salida.getvalue()

    def estado(self):
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        return {
            'secciones': {(g.id, g.nombre): (g.icono, g.prioridad, g.status, sorted(g.modulos.values_list('url', flat=True)))
                          for g in ModuloGrupo.objects.all()},
            'modulos': sorted(Modulo.objects.values_list('id', 'url', 'nombre', 'status', 'orden')),
            'roles': {gm.group.name: sorted(gm.modulos.values_list('url', flat=True)) for gm in GroupModulo.objects.all()},
        }

    def respaldos(self):
        return sorted(os.listdir(self.directorio))

    def test_el_respaldo_de_verdad_no_es_el_de_las_pruebas(self):
        self.assertNotEqual(self.directorio, '/home/fastchat/respaldos/menu')
        self.assertFalse(self.directorio.startswith('/home/fastchat/respaldos'))

    def test_la_vista_previa_no_escribe_y_muestra_nombres_y_traslado(self):
        antes = self.estado()
        codigo, texto = self.correr()
        self.assertEqual(codigo, 0)
        self.assertIn('Modo vista previa: no se escribió nada.', texto)
        self.assertEqual(self.estado(), antes)
        self.assertEqual(self.respaldos(), [])
        for linea in ('Guía de uso -> Guía de WhatsApp (/whatsapp/centro/)', 'Centro Instagram -> Guía de Instagram (/instagram/centro/)',
                      'Centro CRM e IA -> Guía del CRM e IA (/crm/centro/)', 'sección Asistente IA -> Planificador; orden 0 -> 7',
                      'No se tocan los permisos por rol'):
            self.assertIn(linea, texto)

    def test_aplicar_renombra_y_mueve_la_guia_del_crm_sin_tocar_permisos_ni_urls(self):
        antes = self.estado()
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0, texto)
        despues = self.estado()
        self.assertEqual(despues['roles'], antes['roles'])
        self.assertEqual([m[:2] for m in despues['modulos']], [m[:2] for m in antes['modulos']])
        self.assertEqual([m[3] for m in despues['modulos']], [m[3] for m in antes['modulos']])
        nombres = {url: nombre for _pk, url, nombre, _s, _o in despues['modulos']}
        for url, nombre in NOMBRES_DESPUES.items():
            self.assertEqual(nombres[url], nombre, url)
        cambiados = {m[1] for m, n in zip(antes['modulos'], despues['modulos']) if m != n}
        self.assertEqual(cambiados, set(NOMBRES_DESPUES))
        secciones = {nombre: urls for (_pk, nombre), (_i, _p, _s, urls) in despues['secciones'].items()}
        self.assertIn('/crm/centro/', secciones['Planificador'])
        self.assertNotIn('/crm/centro/', secciones['Asistente IA'])
        for (clave, valor), (_c, previo) in zip(sorted(despues['secciones'].items()), sorted(antes['secciones'].items())):
            if clave[1] not in ('Planificador', 'Asistente IA'):
                self.assertEqual(valor, previo, clave)
        self.assertEqual(self.modulos['/crm/centro/'].__class__.objects.get(url='/crm/centro/').orden, 7)
        self.assertEqual(len(self.respaldos()), 1)
        self.assertTrue(self.respaldos()[0].startswith('menu_guias_respaldo_'))
        with open(os.path.join(self.directorio, self.respaldos()[0]), encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        self.assertTrue(respaldo['aplicado'])
        self.assertEqual(len(respaldo['renombres']), 5)
        self.assertEqual(len(respaldo['traslados']), 1)
        self.assertIn('APLICADO. Respaldo:', texto)

    def test_los_modulos_inactivos_no_se_renombran(self):
        from seguridad.models import Modulo
        inactivo = Modulo.objects.create(url='/crm/centro/', nombre='Centro CRM e IA (viejo)', orden=99, status=False)
        self.secciones['Asistente IA'].modulos.add(inactivo)
        modulos, secciones = script.foto()
        plan = script.calcular_plan(modulos, secciones)
        self.assertEqual(len(plan['renombres']), 5)
        self.assertNotIn(inactivo.id, [r['id'] for r in plan['renombres']])
        self.assertNotIn(inactivo.id, [t['id'] for t in plan['traslados']])
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0, texto)
        self.assertNotIn('(viejo)', texto)
        inactivo.refresh_from_db()
        self.assertEqual((inactivo.nombre, inactivo.orden, inactivo.status), ('Centro CRM e IA (viejo)', 99, False))
        self.assertEqual(list(inactivo.modulogrupo_set.values_list('nombre', flat=True)), ['Asistente IA'])
        self.assertEqual(Modulo.objects.get(pk=self.modulos['/crm/centro/'].pk).nombre, 'Guía del CRM e IA')
        self.assertEqual(self.correr('--aplicar')[1].count('Nada que aplicar'), 1)

    def test_la_vista_previa_avisa_de_los_roles_que_verian_la_seccion_vacia(self):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo
        self.assertNotIn('verán la sección', self.correr()[1])
        for nombre, urls in (('Solo IA', ['/crm/centro/', '/crm/entrenamiento/']),
                             ('IA y horarios', ['/crm/centro/', '/whatsapp/horarios/']),
                             ('IA y cuentas', ['/crm/centro/', '/whatsapp/sesiones/']),
                             ('Sin guía', ['/crm/entrenamiento/'])):
            GroupModulo.objects.get_or_create(group=Group.objects.create(name=nombre))[0].modulos.add(
                *(self.modulos[url] for url in urls))
        antes = self.estado()
        codigo, texto = self.correr()
        self.assertEqual(codigo, 0)
        self.assertIn('AVISO: Con el traslado, estos roles verán la sección Planificador vacía en el menú (tienen la guía del CRM '
                      'e IA y ninguna entrada visible de esa sección): IA y horarios, Solo IA. Sus permisos no cambian', texto)
        self.assertEqual(self.estado(), antes)
        self.assertEqual(self.respaldos(), [])
        self.correr('--aplicar')
        self.assertEqual(self.estado()['roles'], antes['roles'])
        self.assertNotIn('verán la sección', self.correr()[1])

    def test_el_menu_queda_coherente_con_las_reglas_despues_de_aplicar(self):
        from seguridad import etapas
        from seguridad.models import ModuloGrupo
        self.correr('--aplicar')
        for grupo in ModuloGrupo.objects.filter(status=True):
            for modulo in grupo.modulos.all():
                if modulo.url in etapas.GUIAS_USO:
                    self.assertEqual(grupo.nombre, etapas.seccion_de_url(modulo.url), modulo.url)

    def test_si_ya_esta_aplicado_avisa_y_no_escribe(self):
        self.correr('--aplicar')
        aplicado = self.estado()
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0)
        self.assertIn('Nada que aplicar', texto)
        self.assertEqual(self.estado(), aplicado)
        self.assertEqual(len(self.respaldos()), 1)
        codigo, texto = self.correr()
        self.assertEqual(texto.count('sin cambios'), 2)

    def test_revertir_deja_nombres_orden_y_seccion_como_estaban(self):
        antes = self.estado()
        self.correr('--aplicar')
        ruta = os.path.join(self.directorio, self.respaldos()[0])
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0, texto)
        self.assertIn('REVERTIDO', texto)
        self.assertEqual(self.estado(), antes)

    def test_revertir_pide_un_respaldo_terminado_de_este_script(self):
        ruta = os.path.join(self.directorio, 'otro.json')
        with open(ruta, 'w', encoding='utf-8') as archivo:
            json.dump({'aplicado': False, 'renombres': [], 'traslados': []}, archivo)
        antes = self.estado()
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 2)
        self.assertIn('no hay nada que revertir', texto)
        self.assertEqual(self.estado(), antes)
        self.assertEqual(self.correr('--revertir')[0], 2)

    def test_si_falla_a_medias_no_queda_nada_escrito_en_la_base(self):
        antes = self.estado()
        de_verdad = script.aplicar

        def aplica_y_falla(plan):
            de_verdad(plan)
            raise RuntimeError('corte')

        with mock.patch.object(script, 'aplicar', side_effect=aplica_y_falla):
            with self.assertRaises(RuntimeError):
                self.correr('--aplicar')
        self.assertEqual(self.estado(), antes)
        with open(os.path.join(self.directorio, self.respaldos()[0]), encoding='utf-8') as archivo:
            self.assertFalse(json.load(archivo)['aplicado'])

    def test_sin_seccion_de_destino_avisa_y_solo_renombra(self):
        from seguridad.models import ModuloGrupo
        conexiones = ModuloGrupo.objects.get(nombre='Planificador')
        conexiones.status = False
        conexiones.save()
        codigo, texto = self.correr()
        self.assertEqual(codigo, 0)
        self.assertIn('AVISO: No hay una sección activa', texto)
        modulos, secciones = script.foto()
        plan = script.calcular_plan(modulos, secciones)
        self.assertEqual(plan['traslados'], [])
        self.assertEqual(len(plan['renombres']), 5)

    def test_con_la_guia_de_whatsapp_en_otra_seccion_la_del_crm_va_con_ella(self):
        self.secciones['Planificador'].modulos.remove(self.modulos['/whatsapp/centro/'])
        self.secciones['Ajustes'].modulos.add(self.modulos['/whatsapp/centro/'])
        modulos, secciones = script.foto()
        plan = script.calcular_plan(modulos, secciones)
        self.assertEqual([t['destino_nombre'] for t in plan['traslados']], ['Ajustes'])
