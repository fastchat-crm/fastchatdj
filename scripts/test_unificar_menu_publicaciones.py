"""Pruebas de `scripts/unificar_menu_publicaciones.py` sin base de datos: un ORM en memoria con el menú de
producción por etapas (sección "Publicación" con las dos pantallas de publicaciones por red, roles
Administrador, Marketing y Asesores, y una sección vieja inactiva) y una guardia que hace fallar la prueba
si algo abre la base. Con el Python del proyecto, desde la raíz del árbol:

    set -a && . /etc/fastchatdj.env && set +a && DJANGO_SETTINGS_MODULE=previa_settings \\
    PYTHONPATH=/home/fastchat/staging_diseno/previa /home/fastchat/fastchatdj/venv/bin/python \\
    /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_unificar_menu_publicaciones
"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

from django.db.backends.base.base import BaseDatabaseWrapper

from scripts import unificar_menu_publicaciones as script

INSTAGRAM, FACEBOOK = 130, 131
REGLAS_IG, CAMPANAS, SEGMENTOS, CONVERSACIONES = 140, 141, 142, 143
ANTERIORES = {INSTAGRAM: '/instagram/publicaciones/', FACEBOOK: '/facebook/publicaciones/'}


class M2M:
    def __init__(self):
        self.ids = set()

    def add(self, *objetos):
        self.ids.update(getattr(o, 'id', o) for o in objetos)

    def remove(self, *objetos):
        self.ids.difference_update(getattr(o, 'id', o) for o in objetos)

    def values_list(self, campo, flat=False):
        return sorted(self.ids)


class Consulta:
    def __init__(self, filas):
        self.filas = list(filas)

    def filter(self, **condiciones):
        def cumple(fila):
            for campo, valor in condiciones.items():
                if campo == 'pk__in':
                    if fila.id not in set(valor):
                        return False
                elif getattr(fila, 'id' if campo == 'pk' else campo) != valor:
                    return False
            return True
        return Consulta(f for f in self.filas if cumple(f))

    def order_by(self, *campos):
        filas = list(self.filas)
        for campo in reversed(campos):
            inverso = campo.startswith('-')
            nombre = campo.lstrip('-')
            filas.sort(key=lambda f: (getattr(f, nombre) is None, getattr(f, nombre) or 0), reverse=inverso)
        return Consulta(filas)

    def select_related(self, *campos):
        return self

    def all(self):
        return self

    def first(self):
        return self.filas[0] if self.filas else None

    def get(self, **condiciones):
        encontradas = self.filter(**condiciones).filas
        assert len(encontradas) == 1, condiciones
        return encontradas[0]

    def values_list(self, campo, flat=False):
        return [getattr(f, campo) for f in self.filas]

    def __iter__(self):
        return iter(self.filas)


class Manager:
    def __init__(self, modelo):
        self.modelo = modelo

    def __getattr__(self, nombre):
        return getattr(Consulta(sorted(self.modelo.registros.values(), key=lambda f: f.id)), nombre)


class Grupo:
    def __init__(self, name):
        self.name = name


def mundo():
    """Clases nuevas por prueba (sus registros no se comparten) con la foto del menú de producción."""

    class Base:
        registros = {}
        siguiente = [1000]

        def __init__(self, id=None, **campos):
            self.id = id
            for campo, valor in campos.items():
                setattr(self, campo, valor)
            if id is not None:
                type(self).registros[id] = self

        def save(self):
            if self.id is None:
                self.siguiente[0] += 1
                self.id = self.siguiente[0]
            type(self).registros[self.id] = self

    class Modulo(Base):
        registros = {}

        def __init__(self, id=None, url='', nombre='', orden=0, status=True):
            super().__init__(id, url=url, nombre=nombre, orden=orden, status=status)

    class ModuloGrupo(Base):
        registros = {}

        def __init__(self, id=None, nombre='', icono='', prioridad=None, status=True):
            self.modulos = M2M()
            super().__init__(id, nombre=nombre, icono=icono, prioridad=prioridad, status=status)

    class GroupModulo(Base):
        registros = {}

        def __init__(self, id=None, group=None, status=True):
            self.modulos = M2M()
            super().__init__(id, group=group, status=status)

    for modelo in (Modulo, ModuloGrupo, GroupModulo):
        modelo.objects = Manager(modelo)
    Modulo(INSTAGRAM, ANTERIORES[INSTAGRAM], 'Publicaciones', 9)
    Modulo(FACEBOOK, ANTERIORES[FACEBOOK], 'Publicaciones Facebook', 9)
    Modulo(REGLAS_IG, '/instagram/reglas-comentarios/', 'Reglas de comentarios Instagram', 5)
    Modulo(CAMPANAS, '/whatsapp/campanas/', 'Campañas masivas', 17)
    Modulo(SEGMENTOS, '/whatsapp/segmentos/', 'Segmentos', 7)
    Modulo(CONVERSACIONES, '/conversaciones/', 'Conversaciones', 0)
    ModuloGrupo(70, 'Planificación', 'fa fa-lightbulb', 10).modulos.add(SEGMENTOS)
    ModuloGrupo(71, 'Publicación', 'fa fa-paper-plane', 20).modulos.add(INSTAGRAM, FACEBOOK, REGLAS_IG, CAMPANAS)
    ModuloGrupo(72, 'Seguimiento', 'fa fa-comments', 30).modulos.add(CONVERSACIONES)
    ModuloGrupo(41, 'Instagram', 'fab fa-instagram', 12, status=False).modulos.add(INSTAGRAM, REGLAS_IG)
    GroupModulo(1, Grupo('Administrador')).modulos.add(INSTAGRAM, FACEBOOK, REGLAS_IG, CAMPANAS, SEGMENTOS, CONVERSACIONES)
    GroupModulo(2, Grupo('Marketing')).modulos.add(INSTAGRAM, REGLAS_IG, CAMPANAS)
    GroupModulo(3, Grupo('Asesores')).modulos.add(CONVERSACIONES)
    return Modulo, ModuloGrupo, GroupModulo


class MenuTest(unittest.TestCase):
    def setUp(self):
        self.accesos_a_la_base = []

        def bloquear(conexion):
            self.accesos_a_la_base.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear))
        self.atomicas = []
        self.parchear(mock.patch('django.db.transaction.atomic', lambda: self.atomicas.append(1) or contextlib.nullcontext()))
        self.modelos = mundo()
        self.Modulo, self.ModuloGrupo, self.GroupModulo = self.modelos
        self.parchear(mock.patch.object(script, '_modelos', return_value=self.modelos))

    def tearDown(self):
        self.assertEqual(self.accesos_a_la_base, [], 'La prueba intentó usar la base de datos')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def plan(self):
        return script.calcular_plan(*script.foto())

    def estado(self):
        """Foto comparable: módulos (url, nombre, orden, status), secciones y roles con las URLs que tienen."""
        url = lambda pk: self.Modulo.registros[pk].url
        return {
            'modulos': sorted((m.url, m.nombre, m.orden, m.status) for m in self.Modulo.registros.values()),
            'secciones': {g.nombre: (g.status, sorted(url(pk) for pk in g.modulos.ids)) for g in self.ModuloGrupo.registros.values()},
            'roles': {gm.group.name: sorted(url(pk) for pk in gm.modulos.ids) for gm in self.GroupModulo.registros.values()},
        }

    def test_plan_con_el_menu_de_produccion(self):
        plan = self.plan()
        self.assertIsNone(plan['entrada']['previa'])
        self.assertEqual([(r['grupo'], r['por_red'], r['recibe']) for r in plan['roles']],
                         [('Administrador', 2, True), ('Marketing', 1, True), ('Asesores', 0, False)])
        self.assertEqual(len(plan['secciones']), 1)
        seccion = plan['secciones'][0]
        self.assertEqual((seccion['nombre'], seccion['destino'], seccion['agregar']), ('Publicación', True, True))
        self.assertEqual(sorted(seccion['quitar']), sorted(ANTERIORES))
        self.assertEqual(sorted(seccion['otras']), [REGLAS_IG, CAMPANAS])
        self.assertFalse(plan['sin_cambios'])
        texto = '\n'.join(script.describir(plan, script.foto()[0]))
        self.assertIn('Marketing: tenía 1 de publicaciones por red -> recibe Publicaciones', texto)
        self.assertIn('Asesores: sin pantallas de publicaciones por red, no cambia', texto)
        self.assertIn('Sección "Publicación": se quitan 2 entradas por red', texto)

    def test_aplicar_deja_una_entrada_y_conserva_permisos(self):
        antes = self.estado()
        script.aplicar(self.plan())
        despues = self.estado()
        self.assertEqual(self.atomicas, [1])
        self.assertEqual(despues['secciones']['Publicación'],
                         (True, ['/instagram/reglas-comentarios/', '/publicaciones/', '/whatsapp/campanas/']))
        for nombre in ('Planificación', 'Seguimiento', 'Instagram'):
            self.assertEqual(despues['secciones'][nombre], antes['secciones'][nombre], nombre)
        self.assertEqual(despues['roles']['Administrador'], sorted(antes['roles']['Administrador'] + ['/publicaciones/']))
        self.assertEqual(despues['roles']['Marketing'], sorted(antes['roles']['Marketing'] + ['/publicaciones/']))
        self.assertEqual(despues['roles']['Asesores'], antes['roles']['Asesores'])
        self.assertIn(('/publicaciones/', 'Publicaciones', 0, True), despues['modulos'])
        self.assertTrue(all(self.Modulo.registros[pk].status for pk in ANTERIORES))

    def test_correrlo_dos_veces_no_cambia_nada(self):
        script.aplicar(self.plan())
        despues = self.estado()
        segundo = self.plan()
        self.assertTrue(segundo['sin_cambios'])
        self.assertIn('Nada que aplicar', '\n'.join(script.describir(segundo, script.foto()[0])))
        script.aplicar(segundo)
        self.assertEqual(self.estado(), despues)

    def test_revertir_vuelve_al_menu_original(self):
        antes = self.estado()
        plan = self.plan()
        respaldo = script.respaldo_de(plan)
        respaldo.update(script.aplicar(plan))
        respaldo = json.loads(json.dumps(respaldo))
        self.assertEqual(script.revertir(respaldo), [])
        despues = self.estado()
        self.assertEqual(despues['secciones'], antes['secciones'])
        self.assertEqual(despues['roles'], antes['roles'])
        self.assertEqual([m for m in despues['modulos'] if m[0] == '/publicaciones/'], [('/publicaciones/', 'Publicaciones', 0, False)])

    def test_revertir_no_pisa_cambios_posteriores(self):
        plan = self.plan()
        respaldo = script.respaldo_de(plan)
        respaldo.update(script.aplicar(plan))
        self.GroupModulo.registros[3].modulos.add(SEGMENTOS)
        self.ModuloGrupo.registros[71].modulos.add(SEGMENTOS)
        entrada = self.Modulo.registros[respaldo['entrada_id']]
        entrada.nombre, entrada.orden = 'Mis publicaciones', 4
        script.revertir(respaldo)
        estado = self.estado()
        self.assertIn('/whatsapp/segmentos/', estado['roles']['Asesores'])
        self.assertIn('/whatsapp/segmentos/', estado['secciones']['Publicación'][1])
        self.assertNotIn('/publicaciones/', estado['roles']['Marketing'])
        self.assertEqual((entrada.nombre, entrada.orden, entrada.status), ('Mis publicaciones', 4, False))

    def test_revertir_avisa_si_la_seccion_quedo_inactiva(self):
        plan = self.plan()
        respaldo = script.respaldo_de(plan)
        respaldo.update(script.aplicar(plan))
        self.ModuloGrupo.registros[71].status = False
        avisos = script.revertir(respaldo)
        self.assertEqual(len(avisos), 1)
        self.assertIn('Publicación está inactiva', avisos[0])
        self.assertFalse(self.ModuloGrupo.registros[71].status)

    def test_entrada_existente_inactiva_se_reactiva_y_se_restaura(self):
        self.Modulo(300, '/publicaciones/', 'Publicaciones viejas', 7, status=False)
        self.GroupModulo.registros[2].modulos.add(300)
        plan = self.plan()
        self.assertEqual(plan['entrada']['previa'], {'id': 300, 'status': False, 'nombre': 'Publicaciones viejas', 'orden': 7})
        self.assertEqual([(r['grupo'], r['recibe']) for r in plan['roles']],
                         [('Administrador', True), ('Marketing', False), ('Asesores', False)])
        respaldo = script.respaldo_de(plan)
        respaldo.update(script.aplicar(plan))
        self.assertTrue(self.Modulo.registros[300].status)
        script.revertir(respaldo)
        modulo = self.Modulo.registros[300]
        self.assertEqual((modulo.status, modulo.nombre, modulo.orden), (False, 'Publicaciones viejas', 7))
        self.assertIn('/publicaciones/', self.estado()['roles']['Marketing'])

    def test_las_pantallas_por_red_inactivas_no_dan_la_entrada(self):
        self.Modulo.registros[INSTAGRAM].status = False
        plan = self.plan()
        self.assertEqual([(r['grupo'], r['por_red'], r['recibe']) for r in plan['roles']],
                         [('Administrador', 1, True), ('Marketing', 0, False), ('Asesores', 0, False)])
        self.assertEqual(sorted(plan['secciones'][0]['quitar']), sorted(ANTERIORES))

    def test_revertir_encuentra_la_entrada_por_su_id(self):
        self.Modulo(300, '/Publicaciones/', 'Publicaciones viejas', 7, status=False)
        plan = self.plan()
        self.assertEqual(plan['entrada']['previa']['id'], 300)
        respaldo = script.respaldo_de(plan)
        respaldo.update(script.aplicar(plan))
        self.assertEqual(respaldo['entrada_id'], 300)
        self.Modulo(301, '/publicaciones/', 'Otra', 0, status=True)
        self.assertEqual(script.revertir(json.loads(json.dumps(respaldo))), [])
        self.assertFalse(self.Modulo.registros[300].status)
        self.assertTrue(self.Modulo.registros[301].status)
        self.assertNotIn(300, self.GroupModulo.registros[1].modulos.ids)

    def test_si_la_entrada_ya_esta_en_una_seccion_no_se_duplica(self):
        self.Modulo(300, '/publicaciones/', 'Publicaciones', 0)
        self.ModuloGrupo.registros[70].modulos.add(300)
        plan = self.plan()
        destino = [s for s in plan['secciones'] if s['destino']]
        self.assertEqual([(s['nombre'], s['agregar']) for s in destino], [('Planificación', False)])
        script.aplicar(plan)
        estado = self.estado()
        self.assertIn('/publicaciones/', estado['secciones']['Planificación'][1])
        self.assertNotIn('/publicaciones/', estado['secciones']['Publicación'][1])
        self.assertTrue(self.plan()['sin_cambios'])

    def test_sin_seccion_con_publicaciones_ni_publicacion_la_crea(self):
        self.ModuloGrupo.registros[71].modulos.ids.clear()
        self.ModuloGrupo.registros[71].status = False
        plan = self.plan()
        self.assertEqual([(s['nombre'], s['creada']) for s in plan['secciones']], [('Publicación', True)])
        respaldo = script.respaldo_de(plan)
        respaldo.update(script.aplicar(plan))
        creada = [g for g in self.ModuloGrupo.registros.values() if g.status and g.nombre == 'Publicación']
        self.assertEqual([g.id for g in creada], [respaldo['seccion_creada']])
        otra = self.ModuloGrupo(90, 'Publicación', 'fa fa-paper-plane', 20)
        self.assertEqual(script.revertir(respaldo), [])
        self.assertFalse(creada[0].status)
        self.assertTrue(otra.status)

    def test_revertir_no_desactiva_la_seccion_creada_si_tiene_entradas_nuevas(self):
        self.ModuloGrupo.registros[71].modulos.ids.clear()
        self.ModuloGrupo.registros[71].status = False
        plan = self.plan()
        respaldo = script.respaldo_de(plan)
        respaldo.update(script.aplicar(plan))
        creada = self.ModuloGrupo.registros[respaldo['seccion_creada']]
        creada.modulos.add(CAMPANAS)
        avisos = script.revertir(respaldo)
        self.assertEqual(len(avisos), 1)
        self.assertIn('tiene entradas nuevas', avisos[0])
        self.assertTrue(creada.status)
        self.assertEqual(sorted(creada.modulos.ids), [CAMPANAS])

    def test_main_escribe_el_respaldo_dentro_de_la_transaccion(self):
        eventos = []

        class Atomico:
            def __enter__(self):
                eventos.append('abre')

            def __exit__(self, *excepcion):
                eventos.append('confirma')

        aplicar = script.aplicar
        with mock.patch('django.db.transaction.atomic', Atomico), \
                mock.patch.object(script, 'rutas_desplegadas', return_value=True), \
                mock.patch.object(script, '_escribir', side_effect=lambda ruta, datos: eventos.append(('escribe', datos['aplicado']))), \
                mock.patch.object(script, 'aplicar', side_effect=lambda plan: eventos.append('aplica') or aplicar(plan)), \
                mock.patch('os.makedirs'), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(script.main(['--aplicar']), 0)
        self.assertEqual(eventos, ['abre', ('escribe', False), 'aplica', 'abre', 'confirma', ('escribe', True), 'confirma'])

    def test_main_vista_previa_no_escribe(self):
        with mock.patch.object(script, 'aplicar') as aplicar, mock.patch('builtins.open') as abrir, \
                contextlib.redirect_stdout(io.StringIO()) as salida:
            self.assertEqual(script.main([]), 0)
        aplicar.assert_not_called()
        abrir.assert_not_called()
        self.assertIn('Modo vista previa', salida.getvalue())

    def test_main_no_aplica_sin_el_codigo_desplegado(self):
        with mock.patch.object(script, 'rutas_desplegadas', return_value=False), \
                mock.patch.object(script, 'aplicar') as aplicar, mock.patch('builtins.open') as abrir, \
                contextlib.redirect_stdout(io.StringIO()) as salida:
            self.assertEqual(script.main(['--aplicar']), 2)
        aplicar.assert_not_called()
        abrir.assert_not_called()
        self.assertIn('Despliega primero el código', salida.getvalue())

    def test_revertir_sin_ruta_o_con_respaldo_no_aplicado(self):
        with contextlib.redirect_stdout(io.StringIO()) as salida:
            self.assertEqual(script.main(['--revertir']), 2)
        self.assertIn('Falta la ruta del respaldo', salida.getvalue())
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as archivo:
            json.dump({**script.respaldo_de(self.plan()), 'aplicado': False}, archivo)
        self.addCleanup(os.remove, archivo.name)
        with mock.patch.object(script, 'revertir') as revertir, contextlib.redirect_stdout(io.StringIO()) as salida:
            self.assertEqual(script.main(['--revertir', archivo.name]), 2)
        revertir.assert_not_called()
        self.assertIn('no corresponde a una aplicación terminada', salida.getvalue())

    def test_main_respalda_aplica_una_sola_vez_y_revierte_con_el_archivo(self):
        antes = self.estado()
        with tempfile.TemporaryDirectory() as carpeta, \
                mock.patch.object(script, 'DIRECTORIO_RESPALDO', carpeta), \
                mock.patch.object(script, 'rutas_desplegadas', return_value=True), \
                contextlib.redirect_stdout(io.StringIO()) as salida:
            self.assertEqual(script.main(['--aplicar']), 0)
            self.assertEqual(script.main(['--aplicar']), 0)
            archivos = os.listdir(carpeta)
            self.assertEqual(len(archivos), 1)
            self.assertTrue(archivos[0].startswith('menu_publicaciones_respaldo_'))
            with open(os.path.join(carpeta, archivos[0]), encoding='utf-8') as archivo:
                guardado = json.load(archivo)
            self.assertEqual((guardado['aplicado'], guardado['seccion_creada']), (True, None))
            self.assertEqual([r['grupo'] for r in guardado['roles']], ['Administrador', 'Marketing'])
            self.assertIn('Nada que aplicar', salida.getvalue())
            self.assertEqual(script.main(['--revertir', os.path.join(carpeta, archivos[0])]), 0)
        self.assertEqual(self.estado()['secciones'], antes['secciones'])
        self.assertEqual(self.estado()['roles'], antes['roles'])

    def test_rutas_desplegadas_mira_la_vista_unificada(self):
        from django.urls import Resolver404
        vista = mock.Mock(func=mock.Mock(__name__='publicacionesUnificadasView'))
        with mock.patch('django.urls.resolve', return_value=vista) as resolver:
            self.assertTrue(script.rutas_desplegadas())
        resolver.assert_called_once_with('/publicaciones/')
        with mock.patch('django.urls.resolve', side_effect=Resolver404()):
            self.assertFalse(script.rutas_desplegadas())


if __name__ == '__main__':
    unittest.main()
