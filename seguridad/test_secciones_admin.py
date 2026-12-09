"""Pruebas del lote secciones_admin (staging_diseno/propuestas/secciones_admin_bd.md) sobre una SQLite en memoria: campo
`ModuloGrupo.perfil`, migración 0015, piso de seguridad y `rutas_administrativas` por perfil, y la foto del menú
(`scripts/foto_menu_admin.py`).

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_secciones_admin
"""
import os

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import TestCase  # noqa: E402

from seguridad.perfiles import (ADMINISTRATIVO, CLIENTE, PANTALLAS_SOLO_ADMINISTRATIVAS,  # noqa: E402
                                SECCION_ADMINISTRATIVA, es_ruta_administrativa, rutas_administrativas)
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402


class BaseMenu(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    @staticmethod
    def modulo(url, nombre, orden=0, status=True):
        from seguridad.models import Modulo
        return Modulo.objects.create(url=url, nombre=nombre, orden=orden, status=status)

    @staticmethod
    def seccion(nombre, prioridad, *modulos, perfil=CLIENTE, status=True, icono='fa fa-folder'):
        from seguridad.models import ModuloGrupo
        grupo = ModuloGrupo.objects.create(nombre=nombre, icono=icono, prioridad=prioridad, perfil=perfil, status=status)
        grupo.modulos.add(*modulos)
        return grupo


class PerfilDeSeccionTest(BaseMenu):
    def test_por_defecto_cliente(self):
        grupo = self.seccion('Ajustes', 70)
        self.assertEqual(grupo.perfil, CLIENTE)

    def test_migracion_marca_plataforma_activa_o_no(self):
        import importlib

        from django.apps import apps

        from seguridad.models import ModuloGrupo
        migracion = importlib.import_module('seguridad.migrations.0015_modulogrupo_perfil')
        activa = self.seccion(SECCION_ADMINISTRATIVA, 80)
        inactiva = self.seccion(SECCION_ADMINISTRATIVA, 90, status=False)
        otra = self.seccion('Ajustes', 70)
        migracion.marcar_plataforma(apps, None)
        self.assertEqual(ModuloGrupo.objects.get(pk=activa.pk).perfil, ADMINISTRATIVO)
        self.assertEqual(ModuloGrupo.objects.get(pk=inactiva.pk).perfil, ADMINISTRATIVO)
        self.assertEqual(ModuloGrupo.objects.get(pk=otra.pk).perfil, CLIENTE)


class RutasAdministrativasTest(BaseMenu):
    def test_documentacion_esta_en_el_piso(self):
        self.assertIn('/seguridad/documentacion/', PANTALLAS_SOLO_ADMINISTRATIVAS)
        self.assertTrue(es_ruta_administrativa('/seguridad/documentacion/', PANTALLAS_SOLO_ADMINISTRATIVAS))

    def test_suma_las_urls_de_secciones_administrativas(self):
        self.seccion('Técnico', 89, self.modulo('/plataforma/propia/', 'Propia'), perfil=ADMINISTRATIVO)
        self.assertIn('/plataforma/propia/', rutas_administrativas())
        self.assertTrue(set(rutas_administrativas()) >= {r.lower() for r in PANTALLAS_SOLO_ADMINISTRATIVAS})

    def test_por_perfil_y_no_por_nombre(self):
        self.seccion(SECCION_ADMINISTRATIVA, 80, self.modulo('/de/cliente/', 'Se llama Plataforma pero es de cliente'))
        self.seccion('Sitio', 87, self.modulo('/apagada/', 'Sección apagada'), perfil=ADMINISTRATIVO, status=False)
        self.seccion('Sitio', 87, self.modulo('/modulo/apagado/', 'Módulo apagado', status=False), perfil=ADMINISTRATIVO)
        rutas = rutas_administrativas()
        self.assertNotIn('/de/cliente/', rutas)
        self.assertNotIn('/apagada/', rutas)
        self.assertNotIn('/modulo/apagado/', rutas)
        self.assertEqual(rutas, tuple(sorted({r.lower() for r in PANTALLAS_SOLO_ADMINISTRATIVAS})))

    def test_mismas_rutas_que_antes_con_plataforma_marcada(self):
        """Con Plataforma marcada por la migración da lo mismo que la regla vieja (por nombre)."""
        from seguridad.models import Modulo
        urls = ('/seguridad/resumen-plataforma/', '/seguridad/documentacion/', '/whatsapp/trazas/', '/nueva/admin/')
        self.seccion(SECCION_ADMINISTRATIVA, 80, *(self.modulo(url, url) for url in urls), perfil=ADMINISTRATIVO)
        self.seccion('Ajustes', 70, self.modulo('/crm/perfil_empresa/', 'Perfil de empresa'))
        por_nombre = Modulo.objects.filter(status=True, modulogrupo__status=True,
                                           modulogrupo__nombre=SECCION_ADMINISTRATIVA).values_list('url', flat=True)
        viejas = tuple(sorted({u.lower() for u in (*PANTALLAS_SOLO_ADMINISTRATIVAS, *por_nombre)} - {'', '/'}))
        self.assertEqual(rutas_administrativas(), viejas)

    def test_semilla_administrador_cubierta_por_el_piso(self):
        """Invariante: toda URL de una sección de Administrador de la semilla está cubierta por el piso."""
        from seguridad.management.commands.seed_modulos import SECCIONES
        urls = [url for s in SECCIONES if s.get('perfil') == ADMINISTRATIVO for url, _n, _o in s['modulos']]
        self.assertEqual(len(urls), 42)
        self.assertNotIn(SECCION_ADMINISTRATIVA, [s['nombre'] for s in SECCIONES])
        for url in urls:
            self.assertTrue(es_ruta_administrativa(url, PANTALLAS_SOLO_ADMINISTRATIVAS), url)


class FotoMenuTest(BaseMenu):
    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import Group

        from autenticacion.models import Usuario
        from seguridad.models import GroupModulo
        resumen = self.modulo('/seguridad/resumen-plataforma/', 'Resumen de la plataforma')
        roles = self.modulo('/seguridad/grupo/', 'Roles de usuario', 3)
        docs = self.modulo('/seguridad/documentacion/', 'Documentación', 4)
        self.contactos = self.modulo('/contactos/', 'Contactos')
        self.seccion('Resumen', 81, resumen, perfil=ADMINISTRATIVO, icono='fa fa-gauge-high')
        self.seccion('Clientes y usuarios', 82, roles, perfil=ADMINISTRATIVO, icono='fa fa-users')
        self.seccion('Sitio', 87, docs, perfil=ADMINISTRATIVO, icono='fa fa-globe')
        self.seccion('Contactos y ventas', 40, self.contactos)
        admin_grupo, cliente_grupo = Group.objects.create(name='Administrador'), Group.objects.create(name='Cliente')
        GroupModulo.objects.get_or_create(group=admin_grupo)[0].modulos.add(resumen, roles, docs, self.contactos)
        GroupModulo.objects.get_or_create(group=cliente_grupo)[0].modulos.add(self.contactos, docs)
        self.admin = Usuario.objects.create_user(username='admin_foto', password='x', is_staff=True)
        self.admin.groups.add(admin_grupo)
        self.usuario = Usuario.objects.create_user(username='cliente_foto', password='x', is_staff=True)
        self.usuario.groups.add(cliente_grupo)
        from unittest import mock
        parche = mock.patch('autenticacion.models.Usuario.es_administrativo', return_value=True)
        parche.start()
        self.addCleanup(parche.stop)

    def test_foto_y_comparar(self):
        from scripts import foto_menu_admin
        antes = foto_menu_admin.foto()
        menu = antes['administrador'][str(self.admin.id)]
        self.assertEqual([s['nombre'] for s in menu], ['Resumen', 'Clientes y usuarios', 'Sitio'])
        self.assertEqual(menu[0]['enlace'], '/seguridad/resumen-plataforma/')
        self.assertNotIn(str(self.usuario.id), antes['administrador'])
        cliente = antes['cliente'][str(self.usuario.id)]
        self.assertEqual(cliente['permitidos'], [self.contactos.id])
        self.assertEqual(cliente['secciones'], [['Contactos y ventas', [self.contactos.id]]])
        self.assertEqual(foto_menu_admin.comparar(antes, foto_menu_admin.foto()), [])
        etiquetas = self.modulo('/whatsapp/etiquetas/', 'Etiquetas')
        self.seccion('Otra', 50, etiquetas)
        from seguridad.models import GroupModulo
        GroupModulo.objects.get(group__name='Cliente').modulos.add(etiquetas)
        diferencias = foto_menu_admin.comparar(antes, foto_menu_admin.foto())
        self.assertEqual(len(diferencias), 1)
        self.assertIn(f'Perfil Cliente, usuario {self.usuario.id}', diferencias[0])

    def test_no_escribe_en_la_base(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from scripts import foto_menu_admin
        with CaptureQueriesContext(connection) as consultas:
            foto_menu_admin.foto()
        escrituras = [c['sql'] for c in consultas.captured_queries
                      if c['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE'))]
        self.assertEqual(escrituras, [])


# ---- Lote secciones_admin_2: menú del Administrador desde la base, separar Plataforma y guardas de Administrar Sidebar.

# Las 42 pantallas de Plataforma como están en producción (secciones_admin_bd.md §1.2): (url, nombre, orden de hoy).
PLATAFORMA_HOY = (
    ('/seguridad/resumen-plataforma/', 'Resumen de la plataforma', 0),
    ('/autenticacion/personas/', 'Clientes de la plataforma', 1), ('/autenticacion/usuario/', 'Administrativos', 0),
    ('/seguridad/empresas/', 'Empresas', 2), ('/seguridad/grupo/', 'Roles de usuario', 3),
    ('/seguridad/conexiones/', 'Conexiones de la plataforma', 0), ('/whatsapp/tarifas/', 'Tarifas Meta', 1),
    ('/seguridad/bodega-videos/', 'Bodega de videos', 1),
    ('/crm/centro-ia/claves/', 'Claves y proveedores', 1), ('/crm/centro-ia/modelos/', 'Modelos y precios', 2),
    ('/crm/centro-ia/parametros/', 'Parámetros y límites', 3), ('/crm/equipos-marca/', 'Equipos de marca', 5),
    ('/crm/equipos-marca/fichas/', 'Fichas técnicas por red', 6), ('/crm/centro-ia/', 'Centro de IA', 1),
    ('/crm/centro-ia/uso/', 'Uso y costos', 4), ('/crm/centro-ia/uso/?tab=por_usuario', 'Consumo por usuario', 5),
    ('/crm/centro-ia/uso/?tab=alertas', 'Alertas de consumo', 6), ('/whatsapp/trazas/', 'Trazas IA', 4),
    ('/whatsapp/monitoreo/', 'Monitoreo WhatsApp', 13), ('/instagram/monitoreo/', 'Monitoreo Instagram', 10),
    ('/facebook/monitoreo/', 'Monitoreo Facebook', 8), ('/tiktok/monitoreo/', 'Monitoreo TikTok', 5),
    ('/seguridad/configuracion/', 'Configuración del sitio', 0),
    ('/seguridad/terminosycondiciones/', 'Términos y condiciones', 1),
    ('/seguridad/administracion-mails/', 'Administración de correos', 2),
    ('/seguridad/webpush-broadcast/', 'Push broadcast', 3), ('/seguridad/documentacion/', 'Documentación', 4),
    ('/area-geografica/pais/', 'País', 0), ('/area-geografica/provincia/', 'Provincia', 1),
    ('/area-geografica/ciudad/', 'Ciudad', 2), ('/crm/industria/', 'Industria', 4),
    ('/crm/actividad_economica/', 'Actividad económica', 5),
    ('/seguridad/modulogrupo/', 'Secciones del sidebar', 0), ('/seguridad/modulo/urls/', 'Mantenimiento URLs', 1),
    ('/seguridad/arbol-de-url/', 'Árbol de URLs', 2), ('/seguridad/arbol-de-grupos-url/', 'Árbol de grupos', 4),
    ('/seguridad/databasebackup/', 'Backup BD', 6), ('/seguridad/auditoria/', 'Auditoría', 5),
    ('/seguridad/resultados-redes/', 'Resultados por red', 0), ('/seguridad/resultados-pauta/', 'Resultados de pauta', 1),
    ('/seguridad/pauta-ia/', 'Pauta con IA', 2), ('/seguridad/costos-clientes/', 'Costos por cliente', 3),
)
# Foto aprobada del menú del Administrador de hoy (secciones_admin_bd.md §1.2): se escribe aquí, no se toma de la semilla.
# (sección, icono, enlace directo, nombres que pinta el menú en orden)
MENU_APROBADO = [
    ('Resumen', 'fa fa-gauge-high', '/seguridad/resumen-plataforma/', []),
    ('Clientes y usuarios', 'fa fa-users', '', ['Clientes de la plataforma', 'Administrativos', 'Empresas',
                                                'Roles de usuario']),
    ('Conexiones de la plataforma', 'fa fa-plug', '', ['Conexiones de la plataforma', 'Tarifas Meta', 'Bodega de videos']),
    ('IA · Configuración', 'fa fa-microchip', '', ['Claves y proveedores', 'Modelos y precios', 'Parámetros y límites',
                                                   'Equipos de marca', 'Fichas técnicas por red']),
    ('IA · Reportes', 'fa fa-chart-pie', '', ['Uso y costos', 'Consumo por usuario', 'Alertas de consumo', 'Trazas IA']),
    ('Monitoreo', 'fa fa-heart-pulse', '', ['Monitoreo WhatsApp', 'Monitoreo Instagram', 'Monitoreo Facebook',
                                            'Monitoreo TikTok']),
    ('Sitio', 'fa fa-globe', '', ['Configuración del sitio', 'Términos y condiciones', 'Administración de correos',
                                  'Push broadcast', 'Documentación']),
    ('Catálogos', 'fa fa-list', '', ['País', 'Provincia', 'Ciudad', 'Industria', 'Actividad económica']),
    ('Técnico', 'fa fa-screwdriver-wrench', '', ['Secciones del sidebar', 'Mantenimiento URLs', 'Backup BD', 'Auditoría']),
    ('Resultados de clientes', 'fa fa-chart-line', '', ['Resultados por red', 'Resultados de pauta', 'Pauta con IA',
                                                        'Costos por cliente']),
]
OCULTAS_APROBADAS = {'IA · Configuración': ['/crm/centro-ia/'],
                     'Técnico': ['/seguridad/arbol-de-url/', '/seguridad/arbol-de-grupos-url/']}


def _resumen_menu(menu):
    """(sección, icono, enlace, nombres) de una foto de `foto_menu_admin.menu_administrador`."""
    return [(s['nombre'], s['icono'], s['enlace'], [e['nombre_menu'] for e in s['entradas']]) for s in menu]


class MenuComoProduccion(BaseMenu):
    """Base de prueba con el menú de producción del 2026-12-08: Plataforma (perfil Administrador por la migración) con
    sus 42 pantallas y su orden de hoy, dos secciones de cliente y los roles Administrador, Cliente, Asesores y Staff."""

    def setUp(self):
        super().setUp()
        from unittest import mock

        from django.contrib.auth.models import Group

        from autenticacion.models import Usuario
        from seguridad.models import GroupModulo
        self.por_url = {url: self.modulo(url, nombre, orden) for url, nombre, orden in PLATAFORMA_HOY}
        self.plataforma = self.seccion(SECCION_ADMINISTRATIVA, 80, *self.por_url.values(), perfil=ADMINISTRATIVO,
                                       icono='fa fa-server')
        self.contactos = self.modulo('/contactos/', 'Contactos')
        self.citas = self.modulo('/agenda/citas/', 'Citas', 3)
        self.perfil_empresa = self.modulo('/crm/perfil_empresa/', 'Perfil de empresa')
        self.ventas = self.seccion('Contactos y ventas', 40, self.contactos, self.citas, icono='fa fa-address-book')
        self.ajustes = self.seccion('Ajustes', 70, self.perfil_empresa, icono='fa fa-sliders')
        todos = [*self.por_url.values(), self.contactos, self.citas, self.perfil_empresa]
        self.roles = {}
        for nombre, modulos in (('Administrador', todos), ('Cliente', [self.contactos, self.citas, self.perfil_empresa]),
                                ('Asesores', [self.contactos]), ('Staff', [])):
            grupo = Group.objects.create(name=nombre)
            GroupModulo.objects.get_or_create(group=grupo)[0].modulos.set(modulos)
            self.roles[nombre] = grupo
        self.usuarios = {}
        for nombre in ('Administrador', 'Cliente', 'Asesores', 'Staff'):
            usuario = Usuario.objects.create_user(username=f'u_{nombre.lower()}', password='x', is_staff=True)
            usuario.groups.add(self.roles[nombre])
            self.usuarios[nombre] = usuario
        parche = mock.patch('autenticacion.models.Usuario.es_administrativo', return_value=True)
        parche.start()
        self.addCleanup(parche.stop)

    def foto_aprobada(self, foto_cliente):
        """Foto del lote 1 (antes de separar) armada con el menú aprobado y el perfil Cliente medido antes de aplicar."""
        menu = []
        for nombre, icono, enlace, nombres in MENU_APROBADO:
            por_nombre = {modulo.nombre: modulo for modulo in self.por_url.values()}
            entradas = [{'id': por_nombre[n].id, 'nombre_menu': n, 'etiqueta_menu': n, 'url': por_nombre[n].url}
                        for n in nombres]
            if enlace:
                ocultas = [self.por_url[enlace].id]
            else:
                ocultas = sorted(self.por_url[url].id for url in OCULTAS_APROBADAS.get(nombre, ()))
            menu.append({'nombre': nombre, 'icono': icono, 'enlace': enlace, 'entradas': entradas, 'ocultas': ocultas})
        return {'administrador': {str(self.usuarios['Administrador'].id): menu}, 'cliente': foto_cliente['cliente'],
                'rutas': foto_cliente['rutas']}

    def separar(self, foto_antes=None):
        from scripts import foto_menu_admin, separar_plataforma
        from seguridad.arbol_modulos import foto
        antes = foto_menu_admin.foto()
        plan = separar_plataforma.calcular_plan(*foto())
        separar_plataforma.aplicar_y_comparar(plan, foto_antes or self.foto_aprobada(antes))
        return antes, plan


class SemillaAdministradorTest(BaseMenu):
    def test_semilla_crea_las_diez_secciones_con_el_menu_aprobado(self):
        from django.contrib.auth.models import Group
        from django.core.management import call_command

        from autenticacion.models import Usuario
        from scripts import foto_menu_admin
        from seguridad.models import ModuloGrupo
        with open(os.devnull, 'w') as nada:
            call_command('seed_modulos', stdout=nada)
        secciones = ModuloGrupo.objects.filter(status=True, perfil=ADMINISTRATIVO).order_by('prioridad')
        self.assertEqual([(s.nombre, s.prioridad) for s in secciones],
                         [(n, 81 + i) for i, (n, *_r) in enumerate(MENU_APROBADO)])
        admin = Usuario.objects.create_user(username='semilla', password='x', is_staff=True, is_superuser=True)
        admin.groups.add(Group.objects.get(name='Administrador'))
        menu = foto_menu_admin.menu_administrador(foto_menu_admin._modulos_id(admin))
        self.assertEqual(_resumen_menu(menu), MENU_APROBADO)
        self.assertNotIn('/seguridad/credencial-meta/', [m.url for s in secciones for m in s.modulos.all()])
        self.assertIn('/seguridad/credencial-meta/', rutas_administrativas())


class MenuDesdeLaBaseTest(BaseMenu):
    def test_orden_ocultas_enlace_y_permisos(self):
        from seguridad.etapas import secciones_administrativas
        b = self.modulo('/seguridad/configuracion/', 'B', 2)
        a = self.modulo('/seguridad/documentacion/', 'A', 1)
        oculta = self.modulo('/seguridad/arbol-de-url/', 'Oculta', 0)
        solo = self.modulo('/seguridad/resumen-plataforma/', 'Resumen', 0)
        sin_permiso = self.modulo('/seguridad/auditoria/', 'Auditoría', 0)
        self.seccion('Segunda', 20, b, a, oculta, perfil=ADMINISTRATIVO)
        self.seccion('Primera', 10, solo, perfil=ADMINISTRATIVO)
        self.seccion('Ajena', 30, sin_permiso, perfil=ADMINISTRATIVO)
        self.seccion('Solo oculta', 40, self.modulo('/seguridad/arbol-de-grupos-url/', 'Árbol', 0), perfil=ADMINISTRATIVO)
        self.seccion('De cliente', 5, self.modulo('/contactos/', 'Contactos'))
        self.seccion('Apagada', 1, self.modulo('/seguridad/empresas/', 'Empresas'), perfil=ADMINISTRATIVO, status=False)
        ids = [b.id, a.id, oculta.id, solo.id, *self._ids_de('/seguridad/arbol-de-grupos-url/', '/contactos/',
                                                             '/seguridad/empresas/')]
        menu = secciones_administrativas(ids + [None])
        self.assertEqual([s.nombre for s in menu], ['Primera', 'Segunda'])
        self.assertEqual(menu[0].enlace, '/seguridad/resumen-plataforma/')
        self.assertEqual([m.nombre for m in menu[1].modulos_activos], ['Oculta', 'A', 'B'])
        self.assertEqual(menu[1].enlace, '')

    @staticmethod
    def _ids_de(*urls):
        from seguridad.models import Modulo
        return list(Modulo.objects.filter(url__in=urls).values_list('id', flat=True))

    def test_seccion_de_una_pantalla_con_ocultas_es_enlace(self):
        from seguridad.etapas import secciones_administrativas
        visible = self.modulo('/seguridad/modulogrupo/', 'Secciones del sidebar', 1)
        oculta = self.modulo('/seguridad/arbol-de-url/', 'Árbol de URLs', 0)
        self.seccion('Técnico', 89, visible, oculta, perfil=ADMINISTRATIVO)
        menu = secciones_administrativas([visible.id, oculta.id])
        self.assertEqual(menu[0].enlace, '/seguridad/modulogrupo/')

    def test_enlace_directo_en_la_plantilla(self):
        import re

        from django.test import override_settings

        from seguridad.etapas import secciones_administrativas
        from seguridad.test_perfil_administrador import _html_base, _menu_lateral
        unica = self.modulo('/seguridad/auditoria/', 'Auditoría', 0)
        dos = [self.modulo('/seguridad/configuracion/', 'Configuración del sitio', 0),
               self.modulo('/seguridad/documentacion/', 'Documentación', 1)]
        self.seccion('Técnico', 89, unica, perfil=ADMINISTRATIVO, icono='fa fa-screwdriver-wrench')
        self.seccion('Sitio', 87, *dos, perfil=ADMINISTRATIVO, icono='fa fa-globe')
        grupos = secciones_administrativas([unica.id] + [m.id for m in dos])
        with override_settings(ROOT_URLCONF='fastchatdj.urls'):
            menu = _menu_lateral(_html_base(grupos, ADMINISTRATIVO, True, ruta='/panel/'))
        self.assertRegex(menu, r'<a class="nav-link [^"]*" href="/seguridad/auditoria/">\s*<i class="fa fa-screwdriver-wrench')
        self.assertNotIn('id="sidebarTécnico"', menu)
        self.assertIn('id="sidebarSitio"', menu)
        self.assertEqual(re.findall(r'<i class="[^"]+ menu-icon"></i>\s*<span>([^<]+)</span>', menu), ['Sitio', 'Técnico'])

    def test_perfil_cliente_no_ve_secciones_de_administrador(self):
        from django.contrib.auth.models import Group
        from django.contrib.sessions.backends.db import SessionStore
        from django.test import RequestFactory
        from unittest import mock

        from autenticacion.models import PerfilAdministrativo, Usuario
        from core.funciones import addData
        from seguridad.models import GroupModulo
        contactos = self.modulo('/crm/perfil_empresa/', 'Perfil de empresa')
        tecnico = self.modulo('/nueva/pantalla/', 'Nueva de Administrador')
        self.seccion('Ajustes', 70, contactos)
        self.seccion('Técnico', 89, tecnico, perfil=ADMINISTRATIVO)
        grupo = Group.objects.create(name='Cliente')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.set([contactos, tecnico])
        usuario = Usuario.objects.create_user(username='cli_menu', password='x', is_staff=True)
        usuario.groups.add(grupo)
        PerfilAdministrativo.objects.create(usuario=usuario)
        peticion = RequestFactory().get('/crm/perfil_empresa/')
        peticion.user, peticion.session = usuario, SessionStore()
        peticion.session['perfil_activo'] = CLIENTE
        peticion.session.create()
        data = {}
        with mock.patch('seguridad.etapas.redes_visibles', return_value=set()):
            addData(peticion, data)
        self.assertEqual([g.nombre for g in data['grupos']], ['Ajustes'])
        self.assertNotIn(tecnico.id, data['modulos_permitidos_id'])


class SepararPlataformaTest(MenuComoProduccion):
    def test_vista_previa_no_escribe(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from scripts import separar_plataforma
        from seguridad.arbol_modulos import foto
        with CaptureQueriesContext(connection) as consultas:
            plan = separar_plataforma.calcular_plan(*foto())
            texto = '\n'.join(separar_plataforma.describir(plan))
        self.assertEqual([c['sql'] for c in consultas.captured_queries
                          if c['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE'))], [])
        self.assertEqual(plan['problemas'], [])
        self.assertEqual(len(plan['secciones']), 10)
        self.assertEqual(sorted(d['url'] for d in plan['ordenes']), sorted([
            '/autenticacion/usuario/', '/autenticacion/personas/', '/seguridad/bodega-videos/', '/whatsapp/trazas/',
            '/whatsapp/monitoreo/', '/instagram/monitoreo/', '/facebook/monitoreo/', '/tiktok/monitoreo/',
            '/seguridad/auditoria/']))
        self.assertIn('Plataforma (id', texto)
        self.assertIn('se desactiva: no se borra', texto)

    def test_aplicar_deja_el_menu_igual_y_nadie_gana_ni_pierde(self):
        from scripts import foto_menu_admin
        from seguridad.models import ModuloGrupo
        antes, _plan = self.separar()
        despues = foto_menu_admin.foto()
        admin = str(self.usuarios['Administrador'].id)
        self.assertEqual(_resumen_menu(despues['administrador'][admin]), MENU_APROBADO)
        self.assertEqual(foto_menu_admin.comparar(self.foto_aprobada(antes), despues), [])
        for nombre in ('Cliente', 'Asesores', 'Staff', 'Administrador'):
            uid = str(self.usuarios[nombre].id)
            self.assertEqual(antes['cliente'][uid], despues['cliente'][uid], nombre)
        self.assertEqual(antes['rutas'], despues['rutas'])
        plataforma = ModuloGrupo.objects.get(pk=self.plataforma.pk)
        self.assertFalse(plataforma.status)
        self.assertEqual(plataforma.modulos.count(), 0)
        self.assertEqual(ModuloGrupo.objects.filter(status=True, perfil=ADMINISTRATIVO).count(), 10)

    def test_es_idempotente_y_se_revierte(self):
        from scripts import separar_plataforma
        from seguridad.arbol_modulos import foto
        estado_inicial = foto()
        _antes, plan = self.separar()
        segundo = separar_plataforma.calcular_plan(*foto())
        self.assertTrue(segundo['sin_cambios'])
        from seguridad.models import ModuloGrupo
        creadas = list(ModuloGrupo.objects.filter(perfil=ADMINISTRATIVO, status=True).values_list('id', flat=True))
        respaldo = {'plataforma': plan['plataforma'], 'secciones': [{'id': None, 'modulos': s['modulos']}
                                                                    for s in plan['secciones']],
                    'ordenes': [{'id': d['id'], 'orden_antes': d['orden_antes']} for d in plan['ordenes']],
                    'secciones_creadas': creadas, 'aplicado': True}
        self.assertEqual(separar_plataforma.revertir(respaldo), [])
        modulos, secciones = foto()
        self.assertEqual(modulos, estado_inicial[0])
        quitar = lambda lista: sorted((s['id'], s['nombre'], s['status'], tuple(s['modulos'])) for s in lista)  # noqa: E731
        self.assertEqual(quitar(secciones), quitar(estado_inicial[1]))

    def test_si_la_foto_no_coincide_no_cambia_nada(self):
        from scripts import foto_menu_admin, separar_plataforma
        from seguridad.arbol_modulos import foto
        estado_inicial = foto()
        antes = foto_menu_admin.foto()
        distinta = self.foto_aprobada(antes)
        admin = str(self.usuarios['Administrador'].id)
        distinta['administrador'][admin][1]['entradas'].reverse()
        with self.assertRaises(separar_plataforma.FotoDistinta) as error:
            self.separar(distinta)
        self.assertTrue(error.exception.diferencias)
        self.assertEqual(foto(), estado_inicial)

    def test_main_respalda_aplicado_y_revertir_vuelve_a_la_foto_previa(self):
        import contextlib
        import io
        import json
        import tempfile
        from unittest import mock

        from scripts import foto_menu_admin, separar_plataforma
        from seguridad.arbol_modulos import foto
        estado_inicial = foto()
        directorio = tempfile.mkdtemp()
        ruta_foto = os.path.join(directorio, 'foto.json')
        with open(ruta_foto, 'w', encoding='utf-8') as archivo:
            json.dump(self.foto_aprobada(foto_menu_admin.foto()), archivo)
        salida = io.StringIO()
        with mock.patch.object(separar_plataforma, 'DIRECTORIO_RESPALDO', directorio), contextlib.redirect_stdout(salida):
            self.assertEqual(separar_plataforma.main(['--aplicar', '--foto', ruta_foto]), 0, salida.getvalue())
        ruta = next(os.path.join(directorio, n) for n in os.listdir(directorio) if n.startswith('separar_plataforma_'))
        with open(ruta, encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        self.assertTrue(respaldo['aplicado'])
        self.assertEqual(len(respaldo['secciones_creadas']), 10)
        self.assertIn('foto_previa', respaldo)
        with contextlib.redirect_stdout(salida):
            self.assertEqual(separar_plataforma.main(['--revertir', ruta]), 0, salida.getvalue())
        self.assertIn('el menú es igual al de antes de aplicar', salida.getvalue())
        self.assertEqual(foto()[0], estado_inicial[0])
        with contextlib.redirect_stdout(salida):
            self.assertEqual(separar_plataforma.main(['--revertir', ruta]), 0, salida.getvalue())

    def test_si_el_menu_cambia_entre_la_vista_previa_y_la_transaccion_no_aplica(self):
        from scripts import foto_menu_admin, separar_plataforma
        from seguridad.arbol_modulos import foto
        plan = separar_plataforma.calcular_plan(*foto())
        self.plataforma.modulos.add(self.modulo('/seguridad/otra-mas/', 'Otra más'))
        estado = foto()
        with self.assertRaises(separar_plataforma.PlanCambiado):
            separar_plataforma.aplicar_y_comparar(plan, self.foto_aprobada(foto_menu_admin.foto()))
        self.assertEqual(foto(), estado)

    def test_se_niega_si_una_pantalla_esta_en_otra_seccion_o_no_tiene_destino(self):
        from scripts import separar_plataforma
        from seguridad.arbol_modulos import foto
        self.ajustes.modulos.add(self.por_url['/seguridad/configuracion/'])
        self.plataforma.modulos.add(self.modulo('/seguridad/sin-destino/', 'Sin destino'))
        plan = separar_plataforma.calcular_plan(*foto())
        texto = ' '.join(plan['problemas'])
        self.assertIn('Configuración del sitio (/seguridad/configuracion/) está también en Ajustes', texto)
        self.assertIn('Sin destino (/seguridad/sin-destino/) no tiene sección de Administrador', texto)


class ImpactoDeCambioTest(MenuComoProduccion):
    """`arbol_modulos.impacto_de_cambio` sobre fotos (decisiones del dueño, 2026-12-08)."""

    def setUp(self):
        super().setUp()
        self.separar()
        from seguridad.arbol_modulos import foto
        from seguridad.view_modulogrupo import roles_no_administrador
        self.antes, self.roles_cliente = foto(), roles_no_administrador()

    def impacto(self, cambiar):
        import copy

        from seguridad.arbol_modulos import impacto_de_cambio
        despues = copy.deepcopy(self.antes)
        cambiar(*despues)
        return impacto_de_cambio(self.antes, despues, self.roles_cliente)

    @staticmethod
    def _seccion(secciones, nombre):
        return next(s for s in secciones if s['nombre'] == nombre and s['status'])

    def test_ordenar_renombrar_icono_y_mover_en_el_mismo_perfil_pasan(self):
        def cambiar(modulos, secciones):
            sitio, tecnico = self._seccion(secciones, 'Sitio'), self._seccion(secciones, 'Técnico')
            sitio['nombre'], sitio['icono'], sitio['prioridad'] = 'Sitio web', 'fa fa-earth', 99
            documentacion = self.por_url['/seguridad/documentacion/'].id
            sitio['modulos'].remove(documentacion)
            tecnico['modulos'].append(documentacion)
            modulos[self.por_url['/seguridad/auditoria/'].id]['orden'] = 0
            ventas, ajustes = self._seccion(secciones, 'Contactos y ventas'), self._seccion(secciones, 'Ajustes')
            ventas['modulos'].remove(self.citas.id)
            ajustes['modulos'].append(self.citas.id)
        self.assertEqual(self.impacto(cambiar), {'roles': []})

    def test_pantalla_de_la_lista_fija_en_seccion_de_cliente_ya_no_se_rechaza(self):
        def cambiar(_modulos, secciones):
            self._seccion(secciones, 'Ajustes')['modulos'].append(self.por_url['/seguridad/configuracion/'].id)
        self.assertEqual(self.impacto(cambiar), {'roles': []})

    def test_pasar_sitio_a_cliente_o_borrarla_ya_no_se_rechaza(self):
        def a_cliente(_modulos, secciones):
            self._seccion(secciones, 'Sitio')['perfil'] = CLIENTE

        def borrar(_modulos, secciones):
            self._seccion(secciones, 'Sitio')['status'] = False
        self.assertEqual(self.impacto(a_cliente), {'roles': []})
        self.assertEqual(self.impacto(borrar), {'roles': []})

    def test_pantalla_de_cliente_a_seccion_de_administrador_pide_confirmacion(self):
        def cambiar(_modulos, secciones):
            self._seccion(secciones, 'Contactos y ventas')['modulos'].remove(self.citas.id)
            self._seccion(secciones, 'Técnico')['modulos'].append(self.citas.id)
        impacto = self.impacto(cambiar)
        self.assertEqual(impacto['roles'], [{'rol': 'Cliente', 'gana': [], 'pierde': [('Citas', '/agenda/citas/')]}])

    def test_pantalla_nueva_de_administrador_que_vuelve_a_cliente_pide_confirmacion(self):
        from seguridad.models import GroupModulo
        nueva = self.modulo('/seguridad/nueva/', 'Nueva')
        GroupModulo.objects.get(group__name='Asesores').modulos.add(nueva)
        from seguridad.arbol_modulos import foto
        from seguridad.view_modulogrupo import roles_no_administrador
        self._seccion(self.antes[1], 'Técnico')['modulos'].append(nueva.id)
        self.antes = (foto()[0], self.antes[1])
        self.roles_cliente = roles_no_administrador()

        def cambiar(_modulos, secciones):
            self._seccion(secciones, 'Técnico')['modulos'].remove(nueva.id)
            self._seccion(secciones, 'Ajustes')['modulos'].append(nueva.id)
        impacto = self.impacto(cambiar)
        self.assertEqual(impacto['roles'], [{'rol': 'Asesores', 'gana': [('Nueva', '/seguridad/nueva/')], 'pierde': []}])


class AdministrarSidebarTest(MenuComoProduccion):
    """POST a /seguridad/modulogrupo/: campo Perfil, aviso con confirmación y caché."""

    URL = '/seguridad/modulogrupo/'

    def setUp(self):
        super().setUp()
        from unittest import mock

        from django.test import Client
        self.separar()
        for nombre in ('log', 'salva_logs'):
            parche = mock.patch(f'seguridad.view_modulogrupo.{nombre}')
            parche.start()
            self.addCleanup(parche.stop)
        from autenticacion.models import Usuario
        jefe = Usuario.objects.create_user(username='jefe_sidebar', password='x', is_staff=True, is_superuser=True)
        self.http = Client()
        self.http.force_login(jefe)
        sesion = self.http.session
        sesion['perfil_activo'] = ADMINISTRATIVO
        sesion.save()

    def grupo(self, nombre):
        from seguridad.models import ModuloGrupo
        return ModuloGrupo.objects.get(nombre=nombre, status=True)

    def pantalla(self, url):
        import json

        from seguridad.models import Modulo
        modulo = Modulo.objects.get(url=url)
        return json.dumps({'nombre': modulo.nombre, 'url': modulo.url, 'orden': modulo.orden})

    def cambiar(self, grupo, urls, **datos):
        cuerpo = {'action': 'change', 'pk': grupo.pk, 'nombre': grupo.nombre, 'icono': grupo.icono,
                  'prioridad': grupo.prioridad, 'perfil': grupo.perfil, 'c_modulos': [self.pantalla(u) for u in urls]}
        cuerpo.update(datos)
        return self.http.post(self.URL, cuerpo)

    def urls(self, grupo):
        return sorted(grupo.modulos.values_list('url', flat=True))

    def test_el_formulario_trae_el_campo_perfil(self):
        respuesta = self.http.get(self.URL, {'action': 'change', 'pk': self.grupo('Sitio').pk})
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertIn('name="perfil"', html)
        self.assertIn('<option value="administrativo" selected>Administrador</option>', html)

    def test_renombrar_y_cambiar_icono_se_guarda_sin_preguntar_y_conserva_las_pantallas_fuera_del_arbol(self):
        reportes = self.grupo('IA · Reportes')
        antes = self.urls(reportes)
        cache.set('perfiles_rutas_administrativas', ('/vieja/',), 60)
        respuesta = self.cambiar(reportes, [u for u in antes if '?' not in u], nombre='IA · Informes', icono='fa fa-chart-bar')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertFalse(respuesta.json()[0]['error'])
        reportes.refresh_from_db()
        self.assertEqual((reportes.nombre, reportes.icono, reportes.perfil), ('IA · Informes', 'fa fa-chart-bar', ADMINISTRATIVO))
        self.assertEqual(self.urls(reportes), antes)
        self.assertIsNone(cache.get('perfiles_rutas_administrativas'))

    def test_mover_una_pantalla_de_cliente_a_administrador_avisa_y_solo_guarda_con_confirmacion(self):
        tecnico = self.grupo('Técnico')
        urls = self.urls(tecnico) + ['/agenda/citas/']
        respuesta = self.cambiar(tecnico, urls)
        self.assertEqual(respuesta.status_code, 409)
        datos = respuesta.json()
        self.assertTrue(datos['confirmar'])
        self.assertEqual(datos['cambios'], [{'rol': 'Cliente', 'gana': [], 'pierde': ['Citas (/agenda/citas/)']}])
        self.assertIn('Rol «Cliente» pierde: Citas (/agenda/citas/).', datos['message'])
        self.assertNotIn('/agenda/citas/', self.urls(tecnico))
        cache.set('perfiles_rutas_administrativas', ('/vieja/',), 60)
        respuesta = self.cambiar(tecnico, urls, confirmar_cambio='1')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertIn('/agenda/citas/', self.urls(tecnico))
        self.assertIsNone(cache.get('perfiles_rutas_administrativas'))
        self.assertIn('/agenda/citas/', rutas_administrativas())

    def test_pasar_a_cliente_una_seccion_con_pantallas_de_la_lista_fija_se_guarda(self):
        sitio = self.grupo('Sitio')
        antes = self.urls(sitio)
        respuesta = self.cambiar(sitio, antes, perfil=CLIENTE, confirmar_cambio='1')
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.json()[0]['error'], respuesta.json())
        sitio.refresh_from_db()
        self.assertEqual(sitio.perfil, CLIENTE)
        self.assertIn('/seguridad/configuracion/', rutas_administrativas())

    def test_quitar_una_pantalla_de_la_lista_fija_del_menu_de_administrador_se_guarda(self):
        sitio = self.grupo('Sitio')
        antes = self.urls(sitio)
        respuesta = self.cambiar(sitio, [u for u in antes if u != '/seguridad/documentacion/'], confirmar_cambio='1')
        self.assertFalse(respuesta.json()[0]['error'], respuesta.json())
        self.assertNotIn('/seguridad/documentacion/', self.urls(sitio))

    def test_borrar_seccion_de_administrador_se_guarda_y_una_de_cliente_pide_confirmacion(self):
        from seguridad.models import ModuloGrupo
        monitoreo = self.grupo('Monitoreo')
        respuesta = self.http.post(self.URL, {'action': 'delete', 'id': monitoreo.pk})
        self.assertEqual(respuesta.json(), {'error': False})
        self.assertFalse(ModuloGrupo.objects.get(pk=monitoreo.pk).status)
        ajustes = self.grupo('Ajustes')
        respuesta = self.http.post(self.URL, {'action': 'delete', 'id': ajustes.pk})
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(respuesta.json()['cambios'][0]['rol'], 'Cliente')
        respuesta = self.http.post(self.URL, {'action': 'delete', 'id': ajustes.pk, 'confirmar_cambio': '1'})
        self.assertEqual(respuesta.json(), {'error': False})
        ajustes.refresh_from_db()
        self.assertFalse(ajustes.status)

    def test_renombrar_y_cambiar_icono_con_el_formulario_real_deja_el_menu_identico(self):
        import html as html_lib
        import re

        from scripts import foto_menu_admin
        admin = str(self.usuarios['Administrador'].id)
        antes = foto_menu_admin.foto()['administrador'][admin]
        for nombre, nuevo, icono in (('Monitoreo', 'Monitoreo de redes', 'fa fa-wave-square'),
                                     ('Técnico', 'Herramientas', 'fa fa-toolbox')):
            grupo = self.grupo(nombre)
            pagina = self.http.get(self.URL, {'action': 'change', 'pk': grupo.pk}).content.decode()
            marcadas = [html_lib.unescape(v) for v in re.findall(
                r'name="c_modulos"\s+value=\'([^\']*)\'\s+checked', pagina)]
            self.assertTrue(marcadas, nombre)
            respuesta = self.http.post(self.URL, {'action': 'change', 'pk': grupo.pk, 'nombre': nuevo, 'icono': icono,
                                                  'prioridad': grupo.prioridad, 'perfil': grupo.perfil,
                                                  'c_modulos': marcadas})
            self.assertEqual(respuesta.status_code, 200, respuesta.content)
            self.assertFalse(respuesta.json()[0]['error'], respuesta.content)
        despues = foto_menu_admin.foto()['administrador'][admin]
        renombres = {'Monitoreo': ('Monitoreo de redes', 'fa fa-wave-square'), 'Técnico': ('Herramientas', 'fa fa-toolbox')}
        esperado = [{**s, 'nombre': renombres[s['nombre']][0], 'icono': renombres[s['nombre']][1]}
                    if s['nombre'] in renombres else s for s in antes]
        self.assertEqual(despues, esperado)

    def test_nueva_seccion_de_administrador(self):
        respuesta = self.http.post(self.URL, {'action': 'add', 'nombre': 'Diagnóstico', 'icono': 'fa fa-stethoscope',
                                              'prioridad': 91, 'perfil': ADMINISTRATIVO, 'c_modulos': []})
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(self.grupo('Diagnóstico').perfil, ADMINISTRATIVO)
