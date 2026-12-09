"""Pruebas de `scripts/agregar_menu_configurar_ia.py` con la base en memoria (nunca toca datos reales):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_agregar_menu_configurar_ia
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

from scripts import agregar_menu_configurar_ia as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

PLATAFORMA = 'Plataforma'
# IA · Configuración e IA · Reportes (2026-12-05). Consumo por usuario entra desde que la pantalla tiene su pestaña.
POR_USUARIO = ('/crm/centro-ia/uso/?tab=por_usuario', 'Consumo por usuario', 5)
FICHAS = ('/crm/equipos-marca/fichas/', 'Fichas técnicas por red', 6)
NUEVAS = [('/crm/centro-ia/claves/', 'Claves y proveedores', 1), ('/crm/centro-ia/modelos/', 'Modelos y precios', 2),
          ('/crm/centro-ia/parametros/', 'Parámetros y límites', 3), ('/crm/centro-ia/uso/', 'Uso y costos', 4),
          POR_USUARIO, ('/crm/centro-ia/uso/?tab=alertas', 'Alertas de consumo', 6), FICHAS]


class AgregarMenuConfigurarIATest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        self.modulos = {url: Modulo.objects.create(url=url, nombre=nombre, orden=orden) for url, nombre, orden in (
            ('/seguridad/resumen-plataforma/', 'Resumen de la plataforma', 0), ('/crm/centro-ia/', 'Centro de IA', 1),
            ('/crm/perfil_empresa/', 'Perfil de empresa', 0))}
        self.plataforma = ModuloGrupo.objects.create(nombre=PLATAFORMA, icono='fa fa-server', prioridad=80)
        self.plataforma.modulos.add(self.modulos['/seguridad/resumen-plataforma/'], self.modulos['/crm/centro-ia/'])
        self.ajustes = ModuloGrupo.objects.create(nombre='Ajustes', icono='fa fa-sliders', prioridad=70)
        self.ajustes.modulos.add(self.modulos['/crm/perfil_empresa/'])
        self.administrador = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Administrador'))[0]
        self.administrador.modulos.add(*self.modulos.values())
        self.marketing = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Marketing'))[0]
        self.marketing.modulos.add(self.modulos['/crm/perfil_empresa/'])
        self.soporte = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Soporte IA'))[0]
        self.soporte.modulos.add(self.modulos['/crm/centro-ia/'])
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

    def estado(self):
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        return {
            'secciones': {g.nombre: (g.status, sorted(g.modulos.values_list('url', flat=True)))
                          for g in ModuloGrupo.objects.all()},
            'modulos': sorted(Modulo.objects.values_list('url', 'nombre', 'status', 'orden')),
            'roles': {gm.group.name: (gm.status, sorted(gm.modulos.values_list('url', flat=True)))
                      for gm in GroupModulo.objects.all()},
        }

    def respaldos(self):
        return sorted(os.listdir(self.directorio))

    def test_la_tupla_del_script_es_la_del_menu_sin_las_pestanas_que_aun_no_existen(self):
        from crm import view_centro_ia
        from seguridad.etapas import ENTRADAS_CONFIGURAR_IA
        self.assertEqual(sorted(ENTRADAS_CONFIGURAR_IA), sorted(NUEVAS))
        self.assertIn('por_usuario', view_centro_ia.SECCIONES['/crm/centro-ia/uso/'][3])
        self.assertEqual(list(script.entradas()), NUEVAS)
        self.assertNotIn('espera', self.correr()[1])
        uso = view_centro_ia.SECCIONES['/crm/centro-ia/uso/']
        sin_pestana = tuple(t for t in uso[3] if t != 'por_usuario')
        with mock.patch.dict(view_centro_ia.SECCIONES, {'/crm/centro-ia/uso/': (*uso[:3], sin_pestana)}):
            self.assertNotIn(POR_USUARIO, script.entradas())

    def test_la_vista_previa_no_escribe(self):
        antes = self.estado()
        codigo, texto = self.correr()
        self.assertEqual(codigo, 0)
        self.assertEqual(self.estado(), antes)
        self.assertEqual(self.respaldos(), [])
        self.assertIn('Modo vista previa', texto)
        for url, nombre, orden in NUEVAS:
            self.assertIn(f'Entrada: {url} no existe; se crea "{nombre}" (orden {orden}).', texto)
        self.assertIn(f'Sección del menú: {PLATAFORMA} (id {self.plataforma.id}).', texto)
        self.assertIn('Rol: Administrador', texto)
        self.assertIn('También los roles que ya tienen el Centro de IA: Soporte IA', texto)
        self.assertNotIn('Marketing', texto)

    def test_aplicar_crea_las_cuatro_en_plataforma_para_el_administrador(self):
        from seguridad.models import Modulo
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0, texto)
        self.assertIn('APLICADO', texto)
        for url, nombre, orden in NUEVAS:
            modulo = Modulo.objects.get(url=url)
            self.assertEqual((modulo.nombre, modulo.orden, modulo.status), (nombre, orden, True))
            self.assertEqual(list(modulo.modulogrupo_set.values_list('nombre', flat=True)), [PLATAFORMA])
            # Las Fichas no cuelgan de /crm/centro-ia/: solo van a quien ya abre /crm/equipos-marca/ (aquí, nadie).
            del_centro = url.startswith('/crm/centro-ia/')
            self.assertEqual(self.administrador.modulos.filter(pk=modulo.pk).exists(), del_centro, url)
            self.assertEqual(self.soporte.modulos.filter(pk=modulo.pk).exists(), del_centro, url)
            self.assertFalse(self.marketing.modulos.filter(pk=modulo.pk).exists())
        self.assertEqual(len(self.respaldos()), 1)
        with open(os.path.join(self.directorio, self.respaldos()[0]), encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        self.assertTrue(respaldo['aplicado'])
        self.assertEqual(sorted(respaldo['entradas']), sorted(url for url, _n, _o in NUEVAS))

    def test_las_fichas_van_al_administrador_que_ya_abre_equipos_de_marca(self):
        from seguridad.models import Modulo
        self.administrador.modulos.add(Modulo.objects.create(url='/crm/equipos-marca/', nombre='Equipos de marca', orden=5))
        self.assertEqual(self.correr('--aplicar')[0], 0)
        fichas = Modulo.objects.get(url=FICHAS[0])
        self.assertTrue(self.administrador.modulos.filter(pk=fichas.pk).exists())
        self.assertFalse(self.soporte.modulos.filter(pk=fichas.pk).exists())
        self.assertIn('Nada que hacer', self.correr('--aplicar')[1])

    def test_las_entradas_quedan_en_la_seccion_de_administrador_en_su_orden(self):
        """Desde el lote secciones_admin_2 el menú del Administrador sale de las secciones con perfil Administrador: con
        Plataforma marcada (migración 0015) las entradas salen ahí por su `orden`, hasta `scripts/separar_plataforma.py`."""
        from seguridad import etapas
        from seguridad.models import Modulo, ModuloGrupo
        from seguridad.perfiles import ADMINISTRATIVO
        self.assertEqual(self.correr('--aplicar')[0], 0)
        ModuloGrupo.objects.filter(pk=self.plataforma.pk).update(perfil=ADMINISTRATIVO)
        secciones = etapas.secciones_administrativas(list(Modulo.objects.values_list('id', flat=True)))
        self.assertEqual([s.nombre for s in secciones], [PLATAFORMA])
        pintadas = [m.nombre_menu for m in etapas.presentar_entradas_menu(list(secciones[0].modulos_activos), False)]
        self.assertEqual(pintadas, ['Resumen de la plataforma', 'Claves y proveedores', 'Modelos y precios',
                                    'Parámetros y límites', 'Uso y costos', 'Consumo por usuario', 'Alertas de consumo',
                                    'Fichas técnicas por red'])

    def test_correrlo_dos_veces_no_escribe_la_segunda(self):
        self.assertEqual(self.correr('--aplicar')[0], 0)
        despues = self.estado()
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0)
        self.assertIn('Nada que hacer', texto)
        self.assertEqual(self.estado(), despues)
        self.assertEqual(len(self.respaldos()), 1)

    def test_revertir_deja_el_menu_como_estaba(self):
        antes = self.estado()
        self.assertEqual(self.correr('--aplicar')[0], 0)
        ruta = os.path.join(self.directorio, self.respaldos()[0])
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0, texto)
        self.assertIn('REVERTIDO', texto)
        despues = self.estado()
        creadas = [fila for fila in despues['modulos'] if fila[0] in dict((u, n) for u, n, _o in NUEVAS)]
        self.assertEqual([fila[2] for fila in creadas], [False] * len(NUEVAS))
        despues['modulos'] = [fila for fila in despues['modulos'] if fila not in creadas]
        self.assertEqual(despues, antes)

    def test_reactiva_y_mueve_la_que_ya_existia_y_al_revertir_la_devuelve(self):
        from seguridad.models import Modulo
        uso = Modulo.objects.create(url='/crm/centro-ia/uso/', nombre='Consumo', orden=9, status=False)
        self.ajustes.modulos.add(uso)
        codigo, texto = self.correr()
        self.assertIn(f'Entrada: /crm/centro-ia/uso/ existe (id {uso.id}, "Consumo", orden 9, inactiva: se reactiva)', texto)
        self.assertIn('Se quita de: Ajustes.', texto)
        self.assertEqual(self.correr('--aplicar')[0], 0)
        uso.refresh_from_db()
        self.assertEqual((uso.nombre, uso.orden, uso.status), ('Uso y costos', 4, True))
        self.assertEqual(list(uso.modulogrupo_set.values_list('nombre', flat=True)), [PLATAFORMA])
        self.assertEqual(Modulo.objects.filter(url='/crm/centro-ia/uso/').count(), 1)
        self.assertEqual(self.correr('--revertir', os.path.join(self.directorio, self.respaldos()[0]))[0], 0)
        uso.refresh_from_db()
        self.assertEqual((uso.nombre, uso.orden, uso.status), ('Consumo', 9, False))
        self.assertEqual(list(uso.modulogrupo_set.values_list('nombre', flat=True)), ['Ajustes'])
        self.assertFalse(self.administrador.modulos.filter(pk=uso.pk).exists())

    def test_sin_plataforma_usa_la_seccion_del_centro_de_ia(self):
        from seguridad.models import Modulo
        self.plataforma.nombre = 'Administración vieja'
        self.plataforma.save()
        self.assertEqual(self.correr('--aplicar')[0], 0)
        self.assertEqual(list(Modulo.objects.get(url='/crm/centro-ia/claves/').modulogrupo_set.values_list('id', flat=True)),
                         [self.plataforma.id])

    def test_sin_rol_administrador_o_sin_seccion_no_aplica(self):
        from django.contrib.auth.models import Group
        antes = self.estado()
        Group.objects.filter(name='Administrador').update(name='Otro nombre')
        with self.assertRaises(SystemExit):
            self.correr('--aplicar')
        Group.objects.filter(name='Otro nombre').update(name='Administrador')
        self.plataforma.status = False
        self.plataforma.save()
        with self.assertRaises(SystemExit):
            self.correr('--aplicar')
        self.plataforma.status = True
        self.plataforma.save()
        self.assertEqual(self.estado(), antes)
        self.assertEqual(self.respaldos(), [])

    def test_sin_fila_de_permisos_del_administrador_la_crea_y_al_revertir_la_apaga(self):
        from seguridad.models import GroupModulo
        self.administrador.delete()
        self.assertEqual(self.correr('--aplicar')[0], 0)
        fila = GroupModulo.objects.get(group__name='Administrador')
        # Las del Centro de IA; las Fichas no, porque esta fila nueva no abre /crm/equipos-marca/.
        self.assertEqual(fila.modulos.count(), sum(url.startswith('/crm/centro-ia/') for url, _n, _o in NUEVAS))
        self.assertEqual(self.correr('--revertir', os.path.join(self.directorio, self.respaldos()[0]))[0], 0)
        fila.refresh_from_db()
        self.assertFalse(fila.status)

    def test_revertir_sin_respaldo_o_sin_aplicar(self):
        self.assertEqual(self.correr('--revertir')[0], 2)
        ruta = os.path.join(self.directorio, 'sin_aplicar.json')
        with open(ruta, 'w', encoding='utf-8') as archivo:
            json.dump({'aplicado': False}, archivo)
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0)
        self.assertIn('no llegó a aplicarse', texto)
