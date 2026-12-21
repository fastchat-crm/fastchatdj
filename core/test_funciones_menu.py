"""Menú y acceso desde las tablas (core/funciones_menu.py): `modulos_del_rol`, `tiene_acceso`, `arbol_menu` y
`modulo_activo`. Base real en SQLite en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py core.test_funciones_menu
"""
import os

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase, TestCase  # noqa: E402

from core import funciones_menu  # noqa: E402


def _modulo(pk, url, orden=0, perfil='ambos'):
    return {'id': pk, 'url': url, 'nombre': url, 'orden': orden, 'perfil': perfil}


class TieneAccesoTest(SimpleTestCase):
    MODULOS = [_modulo(1, '/whatsapp/campanas/'), _modulo(2, '/crm/'), _modulo(3, '')]

    def test_permite_la_url_del_modulo_y_las_que_cuelgan_de_ella(self):
        self.assertTrue(funciones_menu.tiene_acceso(self.MODULOS, '/whatsapp/campanas/'))
        self.assertTrue(funciones_menu.tiene_acceso(self.MODULOS, '/whatsapp/campanas/nueva/?x=1'))

    def test_no_distingue_mayusculas_en_la_ruta(self):
        self.assertTrue(funciones_menu.tiene_acceso(self.MODULOS, '/WhatsApp/Campanas/'))

    def test_niega_una_ruta_que_no_cuelga_de_ningun_modulo(self):
        self.assertFalse(funciones_menu.tiene_acceso(self.MODULOS, '/whatsapp/sesiones/'))
        self.assertFalse(funciones_menu.tiene_acceso(self.MODULOS, '/'))

    def test_niega_sin_modulos_o_sin_ruta(self):
        self.assertFalse(funciones_menu.tiene_acceso([], '/crm/'))
        self.assertFalse(funciones_menu.tiene_acceso(self.MODULOS, None))

    def test_un_modulo_con_url_vacia_no_abre_nada(self):
        self.assertFalse(funciones_menu.tiene_acceso([_modulo(3, '  ')], '/cualquiera/'))


class ModuloActivoTest(SimpleTestCase):
    def test_gana_el_modulo_de_url_mas_larga_que_cubre_la_ruta(self):
        modulos = [_modulo(1, '/publicaciones/'), _modulo(2, '/publicaciones/todas/reels/')]
        self.assertEqual(funciones_menu.modulo_activo(modulos, '/publicaciones/todas/reels/?p=2')['id'], 2)
        self.assertEqual(funciones_menu.modulo_activo(modulos, '/publicaciones/instagram/reels/')['id'], 1)

    def test_devuelve_none_si_ningun_modulo_cubre_la_ruta(self):
        self.assertIsNone(funciones_menu.modulo_activo([_modulo(1, '/crm/')], '/whatsapp/'))
        self.assertIsNone(funciones_menu.modulo_activo([], '/whatsapp/'))
        self.assertIsNone(funciones_menu.modulo_activo([_modulo(1, '/crm/')], None))

    def test_la_raiz_y_las_urls_vacias_nunca_son_el_modulo_activo(self):
        modulos = [_modulo(1, '/'), _modulo(2, ''), _modulo(3, '/crm/')]
        self.assertIsNone(funciones_menu.modulo_activo(modulos, '/panel/'))
        self.assertEqual(funciones_menu.modulo_activo(modulos, '/crm/rag/')['id'], 3)


class ArbolSinBaseTest(SimpleTestCase):
    def test_sin_modulos_del_perfil_no_hay_secciones_ni_consulta(self):
        self.assertEqual(funciones_menu.arbol_menu('cliente', []), ([], []))
        solo_admin = [_modulo(1, '/seguridad/clientes/', perfil='administrativo')]
        self.assertEqual(funciones_menu.arbol_menu('cliente', solo_admin), ([], []))


class ConMenu(TestCase):
    @classmethod
    def setUpClass(cls):
        from whatsapp.test_cuentas_oauth import base_en_memoria
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from autenticacion.models import Usuario
        self.Group = Group
        self.usuario = Usuario.objects.create(username='usuario_menu', is_staff=True)
        self.rol = Group.objects.create(name='Rol del menu')
        self.usuario.groups.add(self.rol)

    def modulo(self, url, orden=0, perfil='ambos', status=True):
        from seguridad.models import Modulo
        return Modulo.objects.create(url=url, nombre=url.strip('/'), orden=orden, perfil=perfil, status=status)

    def seccion(self, nombre, prioridad, modulos, perfil='cliente', status=True):
        from seguridad.models import ModuloGrupo
        seccion = ModuloGrupo.objects.create(nombre=nombre, icono='fa fa-x', prioridad=prioridad, perfil=perfil,
                                             status=status)
        seccion.modulos.add(*modulos)
        return seccion

    def dar_al_rol(self, *modulos, rol=None, status=True):
        from seguridad.models import GroupModulo
        asignacion, _ = GroupModulo.objects.get_or_create(group=rol or self.rol)
        asignacion.status = status
        asignacion.save()
        asignacion.modulos.add(*modulos)
        return asignacion

    def arbol(self, perfil='cliente'):
        modulos = funciones_menu.modulos_del_rol(self.usuario)
        return funciones_menu.arbol_menu(perfil, modulos)


class ModulosDelRolTest(ConMenu):
    def test_devuelve_los_modulos_de_todos_los_roles_del_usuario(self):
        otro = self.Group.objects.create(name='Otro rol')
        self.usuario.groups.add(otro)
        a, b = self.modulo('/a/'), self.modulo('/b/')
        self.dar_al_rol(a)
        self.dar_al_rol(b, rol=otro)
        self.assertEqual({m['url'] for m in funciones_menu.modulos_del_rol(self.usuario)}, {'/a/', '/b/'})

    def test_no_devuelve_modulos_de_roles_ajenos(self):
        ajeno = self.Group.objects.create(name='Rol ajeno')
        self.dar_al_rol(self.modulo('/mio/'))
        self.dar_al_rol(self.modulo('/ajeno/'), rol=ajeno)
        self.assertEqual([m['url'] for m in funciones_menu.modulos_del_rol(self.usuario)], ['/mio/'])

    def test_excluye_modulos_inactivos(self):
        self.dar_al_rol(self.modulo('/activo/'), self.modulo('/apagado/', status=False))
        self.assertEqual([m['url'] for m in funciones_menu.modulos_del_rol(self.usuario)], ['/activo/'])

    def test_excluye_la_asignacion_inactiva_del_rol(self):
        self.dar_al_rol(self.modulo('/a/'), status=False)
        self.assertEqual(funciones_menu.modulos_del_rol(self.usuario), [])

    def test_ordena_por_orden_y_luego_por_id(self):
        tercero, segundo, primero = self.modulo('/c/', orden=5), self.modulo('/b/', orden=2), self.modulo('/a/', orden=2)
        self.dar_al_rol(tercero, segundo, primero)
        self.assertEqual([m['url'] for m in funciones_menu.modulos_del_rol(self.usuario)], ['/b/', '/a/', '/c/'])

    def test_un_usuario_sin_roles_no_tiene_modulos(self):
        self.dar_al_rol(self.modulo('/a/'))
        self.usuario.groups.clear()
        self.assertEqual(funciones_menu.modulos_del_rol(self.usuario), [])


class ArbolMenuTest(ConMenu):
    def test_incluye_las_secciones_del_perfil_activo_y_las_de_ambos(self):
        m1, m2, m3 = self.modulo('/a/'), self.modulo('/b/'), self.modulo('/c/')
        self.dar_al_rol(m1, m2, m3)
        self.seccion('De cliente', 10, [m1], perfil='cliente')
        self.seccion('De admin', 20, [m2], perfil='administrativo')
        self.seccion('De ambos', 30, [m3], perfil='ambos')
        self.assertEqual([s.nombre for s in self.arbol('cliente')[0]], ['De cliente', 'De ambos'])
        self.assertEqual([s.nombre for s in self.arbol('administrativo')[0]], ['De admin', 'De ambos'])

    def test_solo_trae_modulos_de_los_roles_del_usuario(self):
        propio, ajeno = self.modulo('/propio/'), self.modulo('/ajeno/')
        self.dar_al_rol(propio)
        self.seccion('Mezcla', 10, [propio, ajeno])
        secciones, en_menu = self.arbol()
        self.assertEqual([m.url for m in secciones[0].modulos_activos], ['/propio/'])
        self.assertEqual(en_menu, [propio.id])

    def test_filtra_los_modulos_por_el_perfil_activo(self):
        cliente, admin, ambos = (self.modulo('/c/', perfil='cliente'), self.modulo('/a/', perfil='administrativo'),
                                 self.modulo('/m/', perfil='ambos'))
        self.dar_al_rol(cliente, admin, ambos)
        self.seccion('Mezcla', 10, [cliente, admin, ambos], perfil='ambos')
        self.assertEqual([m.url for m in self.arbol('cliente')[0][0].modulos_activos], ['/c/', '/m/'])
        self.assertEqual([m.url for m in self.arbol('administrativo')[0][0].modulos_activos], ['/a/', '/m/'])

    def test_no_devuelve_secciones_inactivas(self):
        modulo = self.modulo('/a/')
        self.dar_al_rol(modulo)
        self.seccion('Apagada', 10, [modulo], status=False)
        self.assertEqual(self.arbol(), ([], []))

    def test_no_devuelve_modulos_inactivos_aunque_sigan_en_la_seccion(self):
        activo, apagado = self.modulo('/a/'), self.modulo('/b/', status=False)
        self.dar_al_rol(activo, apagado)
        self.seccion('Con apagado', 10, [activo, apagado])
        secciones, en_menu = self.arbol()
        self.assertEqual([m.url for m in secciones[0].modulos_activos], ['/a/'])
        self.assertEqual(en_menu, [activo.id])

    def test_no_devuelve_modulos_de_una_asignacion_inactiva(self):
        modulo = self.modulo('/a/')
        self.dar_al_rol(modulo, status=False)
        self.seccion('Sola', 10, [modulo])
        self.assertEqual(self.arbol(), ([], []))

    def test_no_devuelve_secciones_vacias_para_el_usuario(self):
        propio, ajeno = self.modulo('/propio/'), self.modulo('/ajeno/')
        self.dar_al_rol(propio)
        self.seccion('Con entradas', 10, [propio])
        self.seccion('Sin entradas', 20, [ajeno])
        self.seccion('Sin modulos', 30, [])
        self.assertEqual([s.nombre for s in self.arbol()[0]], ['Con entradas'])

    def test_ordena_las_secciones_por_prioridad(self):
        a, b, c = self.modulo('/a/'), self.modulo('/b/'), self.modulo('/c/')
        self.dar_al_rol(a, b, c)
        self.seccion('Ultima', 30, [a])
        self.seccion('Primera', 10, [b])
        self.seccion('Segunda', 20, [c])
        self.assertEqual([s.nombre for s in self.arbol()[0]], ['Primera', 'Segunda', 'Ultima'])

    def test_ordena_los_modulos_de_cada_seccion_por_orden_y_luego_id(self):
        tercero, segundo, primero = self.modulo('/c/', orden=3), self.modulo('/b/', orden=1), self.modulo('/a/', orden=1)
        self.dar_al_rol(tercero, segundo, primero)
        self.seccion('Orden', 10, [tercero, segundo, primero])
        self.assertEqual([m.url for m in self.arbol()[0][0].modulos_activos], ['/b/', '/a/', '/c/'])

    def test_en_menu_trae_los_ids_de_los_modulos_pintados_en_el_orden_del_menu(self):
        a, b, c = self.modulo('/a/', orden=2), self.modulo('/b/', orden=1), self.modulo('/c/')
        self.dar_al_rol(a, b, c)
        self.seccion('Segunda', 20, [c])
        self.seccion('Primera', 10, [a, b])
        self.assertEqual(self.arbol()[1], [b.id, a.id, c.id])

    def test_un_modulo_en_dos_secciones_se_pinta_en_ambas(self):
        modulo = self.modulo('/a/')
        self.dar_al_rol(modulo)
        self.seccion('Una', 10, [modulo])
        self.seccion('Otra', 20, [modulo])
        self.assertEqual([[m.url for m in s.modulos_activos] for s in self.arbol()[0]], [['/a/'], ['/a/']])

    def test_la_seccion_trae_nombre_icono_perfil_prioridad_y_los_datos_de_cada_modulo(self):
        modulo = self.modulo('/a/', orden=4)
        self.dar_al_rol(modulo)
        seccion = self.seccion('Datos', 10, [modulo])
        encontrada = self.arbol()[0][0]
        self.assertEqual((encontrada.id, encontrada.nombre, encontrada.icono, encontrada.perfil, encontrada.prioridad),
                         (seccion.id, 'Datos', 'fa fa-x', 'cliente', 10))
        pintado = encontrada.modulos_activos[0]
        self.assertEqual((pintado.id, pintado.url, pintado.nombre, pintado.orden), (modulo.id, '/a/', 'a', 4))

    def test_las_consultas_no_crecen_con_los_modulos(self):
        modulos = [self.modulo(f'/m{i}/') for i in range(30)]
        self.dar_al_rol(*modulos)
        self.seccion('Chica', 10, modulos[:3])
        datos_chicos = funciones_menu.modulos_del_rol(self.usuario)
        with self.assertNumQueries(2):
            funciones_menu.arbol_menu('cliente', datos_chicos[:3])
        self.seccion('Grande', 20, modulos)
        with self.assertNumQueries(2):
            funciones_menu.arbol_menu('cliente', datos_chicos)
