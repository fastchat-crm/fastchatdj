"""Pruebas de `scripts/unificar_menu_bandeja.py` sin base de datos: un ORM en memoria con la foto del
menú de producción (sección "Conversaciones" con las 14 entradas por red, roles Administrador y
Asesores) y una guardia que hace fallar la prueba si algo abre la base. Con el Python del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest scripts.test_unificar_menu_bandeja -v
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

from scripts import unificar_menu_bandeja as script

ANTERIORES = {
    105: '/whatsapp/conversaciones/', 106: '/whatsapp/conversaciones-finalizadas/',
    107: '/whatsapp/conversaciones-pendiente-reconexion/', 181: '/whatsapp/conversaciones-caducadas/',
    115: '/instagram/conversaciones/', 174: '/instagram/conversaciones-finalizadas/',
    175: '/instagram/conversaciones-pendiente-reconexion/', 164: '/facebook/conversaciones/',
    177: '/facebook/conversaciones-finalizadas/', 119: '/tiktok/conversaciones/',
    179: '/tiktok/conversaciones-finalizadas/', 116: '/instagram/comentarios/', 165: '/facebook/comentarios/',
    120: '/tiktok/comentarios/',
}
CLIENTES, CONTACTOS = 200, 201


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
    """Clases nuevas por prueba (sus registros no se comparten) con la foto de producción."""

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
    for pk, url in ANTERIORES.items():
        Modulo(pk, url, f'Pantalla {pk}', 3)
    Modulo(CLIENTES, '/crm/cliente/', 'Clientes', 2)
    Modulo(CONTACTOS, '/whatsapp/contacto/', 'Contactos', 14)
    conversaciones = ModuloGrupo(52, 'Conversaciones', 'fa fa-comments', 10)
    conversaciones.modulos.add(*ANTERIORES)
    ModuloGrupo(53, 'Contactos', 'fa fa-address-book', 20).modulos.add(CLIENTES, CONTACTOS)
    ModuloGrupo(40, 'WhatsApp', 'fab fa-whatsapp', 10, status=False).modulos.add(105, 106, 107)
    GroupModulo(1, Grupo('Administrador')).modulos.add(*ANTERIORES, CLIENTES, CONTACTOS)
    GroupModulo(2, Grupo('Asesores')).modulos.add(CLIENTES, 106, 105)
    return Modulo, ModuloGrupo, GroupModulo


class MenuTest(unittest.TestCase):
    def setUp(self):
        self.accesos_a_la_base = []

        def bloquear(conexion):
            self.accesos_a_la_base.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear))
        self.parchear(mock.patch('django.db.transaction.atomic', contextlib.nullcontext))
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
        """Foto comparable: módulos (url, status), secciones y roles con las URLs que tienen."""
        url = lambda pk: self.Modulo.registros[pk].url
        return {
            'modulos': sorted((m.url, m.nombre, m.orden, m.status) for m in self.Modulo.registros.values()),
            'secciones': {g.nombre: (g.status, sorted(url(pk) for pk in g.modulos.ids)) for g in self.ModuloGrupo.registros.values()},
            'roles': {gm.group.name: sorted(url(pk) for pk in gm.modulos.ids) for gm in self.GroupModulo.registros.values()},
        }

    def test_plan_con_el_menu_de_produccion(self):
        plan = self.plan()
        self.assertEqual({f: e['previa'] for f, e in plan['entradas'].items()}, {'conversaciones': None, 'comentarios': None})
        self.assertEqual([(r['grupo'], r['recibe']) for r in plan['roles']],
                         [('Administrador', ['conversaciones', 'comentarios']), ('Asesores', ['conversaciones'])])
        self.assertEqual(len(plan['secciones']), 1)
        seccion = plan['secciones'][0]
        self.assertEqual((seccion['id'], seccion['destino'], seccion['otras']), (52, True, []))
        self.assertEqual(sorted(seccion['quitar']), sorted(ANTERIORES))
        self.assertEqual(seccion['agregar'], ['/conversaciones/', '/comentarios/'])
        self.assertFalse(plan['sin_cambios'])
        texto = '\n'.join(script.describir(plan, script.foto()[0]))
        self.assertIn('Asesores: tenía 2 de conversaciones -> recibe Conversaciones', texto)
        self.assertIn('se quitan 14 entradas por red', texto)

    def test_aplicar_deja_dos_entradas_y_conserva_permisos(self):
        antes = self.estado()
        script.aplicar(self.plan())
        despues = self.estado()
        self.assertEqual(despues['secciones']['Conversaciones'], (True, ['/comentarios/', '/conversaciones/']))
        self.assertEqual(despues['secciones']['Contactos'], antes['secciones']['Contactos'])
        self.assertEqual(despues['secciones']['WhatsApp'], antes['secciones']['WhatsApp'])
        self.assertEqual(despues['roles']['Asesores'], sorted(antes['roles']['Asesores'] + ['/conversaciones/']))
        self.assertEqual(despues['roles']['Administrador'],
                         sorted(antes['roles']['Administrador'] + ['/conversaciones/', '/comentarios/']))
        self.assertIn(('/conversaciones/', 'Conversaciones', 0, True), despues['modulos'])
        self.assertIn(('/comentarios/', 'Comentarios', 1, True), despues['modulos'])
        self.assertTrue(all(self.Modulo.registros[pk].status for pk in ANTERIORES))

    def test_es_idempotente(self):
        script.aplicar(self.plan())
        segundo = self.plan()
        self.assertTrue(segundo['sin_cambios'])
        self.assertIn('Nada que aplicar', '\n'.join(script.describir(segundo, script.foto()[0])))

    def test_revertir_vuelve_al_menu_original(self):
        antes = self.estado()
        plan = self.plan()
        respaldo = json.loads(json.dumps(script.respaldo_de(plan)))
        script.aplicar(plan)
        script.revertir(respaldo)
        despues = self.estado()
        self.assertEqual(despues['secciones'], antes['secciones'])
        self.assertEqual(despues['roles'], antes['roles'])
        nuevas = [m for m in despues['modulos'] if m[0] in ('/conversaciones/', '/comentarios/')]
        self.assertEqual(nuevas, [('/comentarios/', 'Comentarios', 1, False), ('/conversaciones/', 'Conversaciones', 0, False)])

    def test_revertir_no_pisa_cambios_posteriores(self):
        plan = self.plan()
        respaldo = script.respaldo_de(plan)
        script.aplicar(plan)
        self.GroupModulo.registros[2].modulos.add(CONTACTOS)
        script.revertir(respaldo)
        self.assertIn('/whatsapp/contacto/', self.estado()['roles']['Asesores'])
        self.assertNotIn('/conversaciones/', self.estado()['roles']['Asesores'])

    def test_si_el_menu_por_etapas_corrio_antes_usa_seguimiento(self):
        conversaciones = self.ModuloGrupo.registros[52]
        conversaciones.status = False
        seguimiento = self.ModuloGrupo(60, 'Seguimiento', 'fa fa-comments', 30)
        seguimiento.modulos.add(*ANTERIORES, CLIENTES, CONTACTOS)
        plan = self.plan()
        destino = [s for s in plan['secciones'] if s['destino']]
        self.assertEqual([(s['nombre'], sorted(s['otras'])) for s in destino], [('Seguimiento', [CLIENTES, CONTACTOS])])
        script.aplicar(plan)
        self.assertEqual(self.estado()['secciones']['Seguimiento'],
                         (True, ['/comentarios/', '/conversaciones/', '/crm/cliente/', '/whatsapp/contacto/']))
        self.assertEqual(self.estado()['secciones']['Conversaciones'][0], False)

    def reagrupar_por_etapas(self):
        """El menú de producción tras `scripts/reagrupar_menu_etapas.py` (lote visual 1, ya publicado)."""
        for grupo in list(self.ModuloGrupo.registros.values()):
            grupo.status = False
        self.Modulo(202, '/whatsapp/analytics/', 'Analytics', 0)
        self.Modulo(203, '/whatsapp/segmentos/', 'Segmentos', 7)
        self.GroupModulo.registros[1].modulos.add(202, 203)
        self.ModuloGrupo(70, 'Planificación', 'fa fa-lightbulb', 10).modulos.add(203)
        self.ModuloGrupo(71, 'Seguimiento', 'fa fa-comments', 30).modulos.add(*ANTERIORES, CLIENTES, CONTACTOS, 202)

    def test_menu_ya_reagrupado_vista_previa_y_aplicar(self):
        self.reagrupar_por_etapas()
        antes = self.estado()
        with mock.patch('builtins.open') as abrir, contextlib.redirect_stdout(io.StringIO()) as salida:
            self.assertEqual(script.main([]), 0)
        abrir.assert_not_called()
        self.assertEqual(self.estado(), antes)
        self.assertIn('Sección "Seguimiento": se quitan 14 entradas por red', salida.getvalue())
        script.aplicar(self.plan())
        despues = self.estado()
        self.assertEqual(despues['secciones']['Seguimiento'], (True, sorted([
            '/conversaciones/', '/comentarios/', '/crm/cliente/', '/whatsapp/contacto/', '/whatsapp/analytics/'])))
        for nombre in ('Planificación', 'Conversaciones', 'Contactos', 'WhatsApp'):
            self.assertEqual(despues['secciones'][nombre], antes['secciones'][nombre])
        self.assertTrue(all(self.Modulo.registros[pk].status for pk in ANTERIORES))
        self.assertTrue(set(ANTERIORES) <= self.GroupModulo.registros[1].modulos.ids)
        self.assertTrue({105, 106} <= self.GroupModulo.registros[2].modulos.ids)
        self.assertEqual(despues['roles']['Asesores'], sorted(antes['roles']['Asesores'] + ['/conversaciones/']))
        self.assertTrue(self.plan()['sin_cambios'])

    def test_entrada_existente_inactiva_se_reactiva_y_se_restaura(self):
        self.Modulo(300, '/conversaciones/', 'Bandeja vieja', 7, status=False)
        self.GroupModulo.registros[2].modulos.add(300)
        plan = self.plan()
        self.assertEqual(plan['entradas']['conversaciones']['previa'], {'id': 300, 'status': False, 'nombre': 'Bandeja vieja', 'orden': 7})
        self.assertEqual([(r['grupo'], r['recibe']) for r in plan['roles']],
                         [('Administrador', ['conversaciones', 'comentarios']), ('Asesores', [])])
        respaldo = script.respaldo_de(plan)
        script.aplicar(plan)
        self.assertTrue(self.Modulo.registros[300].status)
        script.revertir(respaldo)
        modulo = self.Modulo.registros[300]
        self.assertEqual((modulo.status, modulo.nombre, modulo.orden), (False, 'Bandeja vieja', 7))
        self.assertIn('/conversaciones/', self.estado()['roles']['Asesores'])

    def test_sin_seccion_de_conversaciones_la_crea(self):
        self.ModuloGrupo.registros[52].modulos.ids.clear()
        self.ModuloGrupo.registros[52].status = False
        plan = self.plan()
        self.assertEqual([(s['nombre'], s['creada']) for s in plan['secciones']], [('Seguimiento', True)])
        respaldo = script.respaldo_de(plan)
        respaldo.update(script.aplicar(plan))
        creada = [g for g in self.ModuloGrupo.registros.values() if g.status and g.nombre == 'Seguimiento']
        self.assertEqual([g.id for g in creada], [respaldo['seccion_creada']])
        otra = self.ModuloGrupo(90, 'Seguimiento', 'fa fa-comments', 30)
        self.assertEqual(script.revertir(respaldo), [])
        self.assertFalse(creada[0].status)
        self.assertTrue(otra.status)

    def test_main_vista_previa_no_escribe(self):
        with mock.patch.object(script, 'aplicar') as aplicar, mock.patch('builtins.open') as abrir, \
                contextlib.redirect_stdout(io.StringIO()) as salida:
            self.assertEqual(script.main([]), 0)
        aplicar.assert_not_called()
        abrir.assert_not_called()
        self.assertIn('Modo vista previa', salida.getvalue())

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

    def test_main_no_aplica_sin_el_codigo_desplegado(self):
        with mock.patch.object(script, 'rutas_desplegadas', return_value=False), \
                mock.patch.object(script, 'aplicar') as aplicar, mock.patch('builtins.open') as abrir, \
                contextlib.redirect_stdout(io.StringIO()) as salida:
            self.assertEqual(script.main(['--aplicar']), 2)
        aplicar.assert_not_called()
        abrir.assert_not_called()
        self.assertIn('Despliega primero el código', salida.getvalue())

    def test_main_respalda_antes_de_aplicar_y_revierte_con_el_archivo(self):
        antes = self.estado()
        with tempfile.TemporaryDirectory() as carpeta, \
                mock.patch.object(script, 'DIRECTORIO_RESPALDO', carpeta), \
                mock.patch.object(script, 'rutas_desplegadas', return_value=True), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(script.main(['--aplicar']), 0)
            archivos = os.listdir(carpeta)
            self.assertEqual(len(archivos), 1)
            with open(os.path.join(carpeta, archivos[0]), encoding='utf-8') as archivo:
                self.assertEqual({k: v for k, v in json.load(archivo).items() if k in ('aplicado', 'seccion_creada')},
                                 {'aplicado': True, 'seccion_creada': None})
            self.assertEqual(self.estado()['secciones']['Conversaciones'], (True, ['/comentarios/', '/conversaciones/']))
            self.assertEqual(script.main(['--revertir', os.path.join(carpeta, archivos[0])]), 0)
        self.assertEqual(self.estado()['secciones'], antes['secciones'])
        self.assertEqual(self.estado()['roles'], antes['roles'])


if __name__ == '__main__':
    unittest.main()
