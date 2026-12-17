"""Menú por tipo (seguridad/etapas.py, seed_modulos, addData y el menú de templates/base.html):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_menu_por_tipo
Las clases sin base son SimpleTestCase; `MenuSegunPerfilTest` corre `addData` sobre la SQLite en memoria.
"""
import os
import re
from types import SimpleNamespace

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase, TestCase, override_settings  # noqa: E402

from seguridad import etapas, perfiles  # noqa: E402

ESTRUCTURA = {
    etapas.MENSAJES_Y_PUBLICACIONES: ['/conversaciones/', '/respuestas-automaticas/',
                                      '/publicaciones/', '/publicaciones/todas/reels/', '/publicaciones/todas/videos/',
                                      '/publicaciones/todas/historias/', '/comentarios/'],
    etapas.ANALITICAS: ['/publicaciones/resultados/', '/whatsapp/analytics/', '/whatsapp/supervision/'],
    etapas.PLANIFICADOR: ['/publicaciones/planificador/', '/whatsapp/sesiones/', '/whatsapp/centro/', '/whatsapp/horarios/'],
    etapas.CONTACTOS_Y_VENTAS: ['/contactos/', '/crm/cliente/', '/crm/pipeline/', '/agenda/citas/', '/whatsapp/segmentos/',
                                '/whatsapp/etiquetas/'],
    etapas.CAMPANAS: ['/whatsapp/campanas/', '/whatsapp/secuencias/', '/whatsapp/enlaces/', '/whatsapp/plantillas/'],
    etapas.ASISTENTE_IA: ['/crm/entrenamiento/', '/crm/entrenamiento/wizard/', '/crm/rag/',
                          '/crm/departamentos_chatbots/', '/crm/endpoints_api/', '/automatizacion/',
                          '/crm/mi-equipo-de-marca/'],
    etapas.AJUSTES: ['/crm/perfil_empresa/', '/agenda/configuracion/', '/objetos/'],
}
SUBTITULOS_PLATAFORMA = ['Resumen', 'Clientes y usuarios', 'Conexiones de la plataforma', 'IA · Configuración',
                         'IA · Reportes', 'Monitoreo', 'Sitio', 'Catálogos', 'Técnico']


def _semilla():
    """La semilla con las secciones de Administrador juntas en una Plataforma, como se pinta en la ventana entre el
    código del lote secciones_admin_2 y `scripts/separar_plataforma.py --aplicar` (y como la usan `etapas.ORDEN` y los
    scripts viejos hasta el lote 4)."""
    from seguridad.management.commands.seed_modulos import FUERA_DEL_MENU, SECCIONES
    plataforma = {'nombre': perfiles.SECCION_ADMINISTRATIVA, 'icono': 'fa fa-server', 'prioridad': 80,
                  'modulos': [m for s in SECCIONES if s.get('perfil') == perfiles.ADMINISTRATIVO for m in s['modulos']]}
    return [s for s in SECCIONES if s.get('perfil') != perfiles.ADMINISTRATIVO] + [plataforma], FUERA_DEL_MENU


class SeccionesTest(SimpleTestCase):
    def test_secciones_en_el_orden_aprobado_y_plataforma_al_final(self):
        # Decisión del dueño, 2026-12-05.
        self.assertEqual(etapas.ORDEN, ('Mensajes y publicaciones', 'Analíticas', 'Planificador', 'Contactos y ventas',
                                        'Campañas', 'Asistente IA', 'Ajustes', perfiles.SECCION_ADMINISTRATIVA))
        self.assertEqual([etapas.ICONOS[n] for n in etapas.ORDEN[:3]],
                         ['fa fa-comments', 'fa fa-chart-line', 'fa fa-calendar-days'])
        self.assertEqual(set(etapas.ICONOS), set(etapas.ORDEN))
        secciones, _fuera = _semilla()
        self.assertEqual([s['nombre'] for s in secciones], list(etapas.ORDEN))
        self.assertEqual([s['prioridad'] for s in secciones], sorted(s['prioridad'] for s in secciones))
        self.assertTrue(all(s['icono'] == etapas.ICONOS[s['nombre']] for s in secciones))

    def test_cada_entrada_en_su_seccion(self):
        for seccion, urls in ESTRUCTURA.items():
            for url in urls:
                self.assertEqual(etapas.seccion_de_url(url), seccion, url)
        casos = {
            '/whatsapp/sesiones/instagram/': etapas.PLANIFICADOR, '/whatsapp/sesiones/linkedin/': etapas.PLANIFICADOR,
            '/whatsapp/conversaciones-finalizadas/': etapas.MENSAJES_Y_PUBLICACIONES, '/youtube/comentarios/': etapas.MENSAJES_Y_PUBLICACIONES,
            '/facebook/publicaciones/': etapas.MENSAJES_Y_PUBLICACIONES, '/publicaciones/instagram/reels/': etapas.MENSAJES_Y_PUBLICACIONES,
            '/whatsapp/contacto/': etapas.CONTACTOS_Y_VENTAS, '/tiktok/contactos/': etapas.CONTACTOS_Y_VENTAS,
            '/cotizador/': etapas.CONTACTOS_Y_VENTAS, '/cotizador/traza/': perfiles.SECCION_ADMINISTRATIVA,
            '/crm/centro-ia/': perfiles.SECCION_ADMINISTRATIVA, '/seguridad/resumen-plataforma/': perfiles.SECCION_ADMINISTRATIVA,
            # Analíticas y Planificador van antes en SECCIONES_MENU: '/publicaciones/' no se lleva sus entradas.
            '/publicaciones/resultados/?red=instagram': etapas.ANALITICAS, '/publicaciones/instagram/': etapas.MENSAJES_Y_PUBLICACIONES,
            '/publicaciones/planificador/?pieza=3': etapas.PLANIFICADOR, '/publicaciones/todas/': etapas.MENSAJES_Y_PUBLICACIONES,
            '/whatsapp/campanas/resultados-pauta/': etapas.CAMPANAS,
            '/seguridad/resultados-redes/': perfiles.SECCION_ADMINISTRATIVA,
            '/seguridad/resultados-pauta/': perfiles.SECCION_ADMINISTRATIVA,
        }
        for url, seccion in casos.items():
            self.assertEqual(etapas.seccion_de_url(url), seccion, url)

    def test_la_semilla_tiene_la_estructura_aprobada_en_su_orden(self):
        secciones, _fuera = _semilla()
        for seccion in secciones:
            if seccion['nombre'] == perfiles.SECCION_ADMINISTRATIVA:
                continue
            ordenadas = [url for url, _nombre, _orden in sorted(seccion['modulos'], key=lambda m: m[2])
                         if url not in etapas.SESIONES_POR_RED]
            self.assertEqual(ordenadas, ESTRUCTURA[seccion['nombre']], seccion['nombre'])

    def test_las_secciones_de_administrador_de_la_semilla_y_las_de_cliente_no_se_cruzan(self):
        # Desde el lote secciones_admin_2 los antiguos subtítulos de Plataforma son secciones de la base.
        from seguridad.management.commands.seed_modulos import SECCIONES, seccion_de_semilla
        esperados = SUBTITULOS_PLATAFORMA + ['Resultados de clientes']
        self.assertEqual([s['nombre'] for s in SECCIONES if s.get('perfil') == perfiles.ADMINISTRATIVO], esperados)
        self.assertFalse(hasattr(etapas, 'SUBGRUPOS_MENU') or hasattr(etapas, 'subgrupo_de_url'))
        for seccion in SECCIONES:
            for url, _nombre, _orden in seccion['modulos']:
                destino = seccion_de_semilla(url)
                if seccion.get('perfil') == perfiles.ADMINISTRATIVO:
                    self.assertEqual(destino['nombre'], seccion['nombre'], url)
                else:
                    self.assertIsNone(destino, url)

    def test_reels_videos_e_historias_solo_con_las_redes_que_los_entregan(self):
        from whatsapp.publicaciones_unificadas import SEGMENTOS_DE_RED
        multirred = dict(etapas.ENTRADAS_MULTIRED)
        for url, _nombre, _orden in etapas.ENTRADAS_CONTENIDO:
            tipo = url.rstrip('/').rsplit('/', 1)[1]
            self.assertEqual(set(multirred[url]), {red for red, tipos in SEGMENTOS_DE_RED.items() if tipo in tipos}, url)
        self.assertTrue(etapas.entrada_visible('/publicaciones/todas/reels/', {'youtube'}))
        self.assertFalse(etapas.entrada_visible('/publicaciones/todas/historias/', {'youtube', 'linkedin'}))
        self.assertTrue(etapas.entrada_visible('/publicaciones/todas/videos/', {'linkedin'}))
        self.assertFalse(etapas.entrada_visible('/publicaciones/todas/videos/', {'whatsapp'}))
        self.assertTrue(etapas.entrada_visible('/publicaciones/', {'linkedin'}))

    def test_el_inicio_sigue_por_etapas_con_sus_iconos(self):
        self.assertEqual([nombre for _clave, nombre, _d, _e in etapas.ETAPAS_INICIO],
                         [etapas.PLANIFICACION, etapas.PUBLICACION, etapas.SEGUIMIENTO])
        self.assertEqual(set(etapas.ICONOS_ETAPAS), {etapas.PLANIFICACION, etapas.PUBLICACION, etapas.SEGUIMIENTO})


class EntradaActivaTest(SimpleTestCase):
    CONTENIDO = [
        SimpleNamespace(id=1, url='/publicaciones/', nombre='Publicaciones'),
        SimpleNamespace(id=2, url='/publicaciones/todas/reels/', nombre='Reels'),
        SimpleNamespace(id=3, url='/publicaciones/todas/videos/', nombre='Videos'),
        SimpleNamespace(id=4, url='/publicaciones/todas/historias/', nombre='Historias'),
    ]

    def activas(self, ruta, visibles=None):
        entradas = etapas.presentar_entradas_menu([SimpleNamespace(**vars(m)) for m in self.CONTENIDO], True, visibles, ruta)
        return [m.nombre_menu for m in entradas if m.activo_menu]

    def test_solo_la_entrada_mas_especifica_queda_activa(self):
        self.assertEqual(self.activas('/publicaciones/todas/reels/'), ['Publicaciones'])
        self.assertEqual(self.activas('/publicaciones/instagram/historias/'), ['Publicaciones'])
        self.assertEqual(self.activas('/publicaciones/facebook/videos/'), ['Publicaciones'])
        self.assertEqual(self.activas('/publicaciones/instagram/'), ['Publicaciones'])
        self.assertEqual(self.activas('/publicaciones/todas/publicaciones/'), ['Publicaciones'])
        self.assertEqual(self.activas('/conversaciones/'), [])
        self.assertEqual(self.activas(None), [])

    def test_una_entrada_oculta_no_se_lleva_la_marca(self):
        self.assertEqual(self.activas('/publicaciones/todas/reels/', visibles=[1, 3, 4]), ['Publicaciones'])


class UsuarioFalso:
    pk = id = 7
    is_superuser = False
    is_active = True
    is_authenticated = True
    is_staff = True


@override_settings(ROOT_URLCONF='fastchatdj.urls')
class MenuRenderTest(SimpleTestCase):
    """Integración: el menú lateral de templates/base.html con las secciones nuevas."""

    def _html(self, grupos, seccion_administrativa, agrupar, ruta='/whatsapp/campanas/'):
        from django.template.loader import render_to_string
        ids = [m.id for g in grupos for m in g.modulos_activos]
        contexto = {
            'request': SimpleNamespace(user=UsuarioFalso(), path=ruta, get_full_path=lambda: ruta, session={}),
            'grupos': grupos, 'modulos_id': ids, 'ruta_val': ruta, 'group': grupos[0].nombre,
            'fecha_session_expira': 3600, 'csrf_token': 'prueba', 'agrupar_menu_por_red': agrupar,
            'seccion_administrativa': seccion_administrativa,
        }
        return render_to_string('base.html', contexto)

    def _grupos(self, con_plataforma):
        secciones, _fuera = _semilla()
        grupos, pk = [], 0
        for seccion in secciones:
            if seccion['nombre'] == perfiles.SECCION_ADMINISTRATIVA and not con_plataforma:
                continue
            modulos = []
            for url, nombre, orden in sorted(seccion['modulos'], key=lambda m: m[2]):
                pk += 1
                modulos.append(SimpleNamespace(id=pk, url=url, nombre=nombre, orden=orden))
            grupos.append(SimpleNamespace(nombre=seccion['nombre'], icono=seccion['icono'], modulos_activos=modulos))
        return grupos

    def test_administrador_ve_el_rotulo_justo_antes_de_plataforma(self):
        html = self._html(self._grupos(True), perfiles.SECCION_ADMINISTRATIVA, False)
        rotulo = re.search(r'<li class="menu-label[^"]*" data-menu-titulo>\s*<span>Administración</span>', html)
        self.assertIsNotNone(rotulo)
        self.assertEqual(html.count('data-menu-titulo'), 1)
        self.assertLess(html.index('id="sidebarAjustes"'), rotulo.start())
        siguiente = html.index('<li class="nav-item">', rotulo.end())
        self.assertIn('href="#sidebarPlataforma"', html[siguiente:siguiente + 300])
        posiciones = [html.index(f'id="sidebar{nombre.replace(" ", "")}"') for nombre in etapas.ORDEN]
        self.assertEqual(posiciones, sorted(posiciones))

    def test_perfil_normal_sin_rotulo_ni_plataforma(self):
        html = self._html(self._grupos(False), '', True)
        self.assertNotIn('data-menu-titulo', html)
        self.assertNotIn('Administración</span>', html)
        self.assertNotIn('<span>Plataforma</span>', html)
        self.assertRegex(html, r'<li class="menu-label" data-menu-seccion="[^"]*">\s*<span>Contactos y ventas</span>')

    def test_el_rotulo_no_sale_si_el_contexto_no_lo_pide(self):
        self.assertNotIn('data-menu-titulo', self._html(self._grupos(True), '', False))

    def test_subtitulos_de_red_dentro_de_las_secciones_nuevas(self):
        html = self._html(self._grupos(False), '', True)
        campanas = html[html.index('id="sidebarCampañas"'):]
        campanas = campanas[:campanas.index('</ul>')]
        self.assertLess(campanas.index('>Campañas masivas</a>'), campanas.index('>Enlaces a WhatsApp</a>'))
        self.assertIn('>Plantillas de WhatsApp</a>', campanas)
        self.assertNotIn('data-red-titulo=', campanas)
        mensajes = html[html.index('id="sidebarMensajesypublicaciones"'):]
        mensajes = mensajes[:mensajes.index('</ul>')]
        # Desde el lote integrar_permisos_red (2026-12-08) las reglas por red son una sola entrada, Respuestas
        # automáticas, así que la sección ya no lleva subtítulos de red.
        self.assertNotIn('data-red-titulo=', mensajes)
        self.assertEqual(re.findall(r'>([^<>]+)</a>', mensajes)[:4],
                         ['Conversaciones', 'Respuestas automáticas', 'Publicaciones', 'Comentarios'])
        self.assertNotIn('/whatsapp/analytics/', mensajes)
        self.assertNotIn('/publicaciones/planificador/', mensajes)
        analiticas = html[html.index('id="sidebarAnalíticas"'):]
        analiticas = analiticas[:analiticas.index('</ul>')]
        self.assertEqual(re.findall(r'>([^<>]+)</a>', analiticas),
                         ['Resultados por red', 'Analítica de mensajes', 'Supervisión'])
        conexiones = html[html.index('id="sidebarPlanificador"'):]
        conexiones = conexiones[:conexiones.index('</ul>')]
        enlaces = re.findall(r'>([^<>]+)</a>', conexiones)
        self.assertEqual(enlaces, ['Planificación de contenido', 'Conexión de redes sociales', 'Guías de uso'])
        self.assertNotIn('/whatsapp/sesiones/instagram/', conexiones)
        self.assertNotIn('data-red-titulo=', conexiones)
        for oculta in ('/whatsapp/centro/instagram/', '/whatsapp/centro/facebook/', '/whatsapp/centro/tiktok/', '/whatsapp/centro/crm/', '/whatsapp/horarios/'):
            self.assertNotIn(oculta, conexiones)
        self.assertNotIn('data-red-titulo="grupo-', conexiones)

    def test_administrador_sin_subtitulos_de_red_ni_de_plataforma(self):
        # Los subtítulos de Plataforma ya no existen (lote secciones_admin_2): Plataforma entera se pinta sin ellos.
        html = self._html(self._grupos(True), perfiles.SECCION_ADMINISTRATIVA, False)
        self.assertNotIn('data-red-titulo=', html[:html.index('data-menu-titulo')])
        plataforma = html[html.index('id="sidebarPlataforma"'):]
        plataforma = plataforma[:plataforma.index('</ul>')]
        self.assertNotIn('data-red-titulo=', plataforma)
        self.assertIn('>Configuración del sitio</a>', plataforma)

    def test_en_reels_se_marca_publicaciones_porque_reels_ya_no_esta_en_el_menu(self):
        html = self._html(self._grupos(False), '', True, ruta='/publicaciones/instagram/reels/')
        activos = re.findall(r'<a class="nav-link active"[^>]*>([^<]+)</a>', html)
        self.assertEqual(activos, ['Publicaciones'])
        self.assertNotIn('>Reels</a>', html)


class MenuSegunPerfilTest(TestCase):
    """`addData` real (SQLite en memoria): el perfil normal no recibe Plataforma ni el rótulo; el administrador recibe
    solo administración (una sección por subtítulo de Plataforma, sin las de cliente)."""

    @classmethod
    def setUpClass(cls):
        from whatsapp.test_cuentas_oauth import base_en_memoria
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from autenticacion.models import PerfilAdministrativo, Usuario
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        modulos = {url: Modulo.objects.create(url=url, nombre=url.strip('/'), orden=0) for url in (
            '/conversaciones/', '/whatsapp/campanas/', '/seguridad/configuracion/', '/seguridad/documentacion/')}
        for nombre, prioridad, urls in ((etapas.MENSAJES_Y_PUBLICACIONES, 10, ['/conversaciones/']),
                                        (etapas.CAMPANAS, 40, ['/whatsapp/campanas/']),
                                        ('Sitio', 87, ['/seguridad/configuracion/', '/seguridad/documentacion/'])):
            seccion = ModuloGrupo.objects.create(
                nombre=nombre, icono=etapas.ICONOS.get(nombre, 'fa fa-globe'), prioridad=prioridad,
                perfil=perfiles.ADMINISTRATIVO if nombre == 'Sitio' else perfiles.CLIENTE)
            seccion.modulos.add(*(modulos[url] for url in urls))
        administradores = Group.objects.create(name=perfiles.GRUPO_ADMINISTRACION)
        GroupModulo.objects.get_or_create(group=administradores)[0].modulos.add(*modulos.values())
        self.admin = Usuario.objects.create(username='admin_menu', is_staff=True)
        self.admin.groups.add(administradores)
        self.cliente = Usuario.objects.create(username='cliente_menu', is_staff=True)
        self.cliente.groups.add(administradores)
        self.cliente_sin_rol = Usuario.objects.create(username='normal_menu', is_staff=True)
        marketing = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=marketing)[0].modulos.add(*modulos.values())
        self.cliente_sin_rol.groups.add(marketing)
        for usuario in (self.admin, self.cliente, self.cliente_sin_rol):
            PerfilAdministrativo.objects.create(usuario=usuario)

    def _data(self, usuario, perfil):
        from django.contrib.sessions.backends.db import SessionStore
        from django.core.cache import cache
        from django.test import RequestFactory
        from core.funciones import addData
        cache.clear()
        peticion = RequestFactory().get('/whatsapp/campanas/')
        peticion.user = usuario
        peticion.session = SessionStore()
        peticion.session[perfiles.CLAVE_SESION] = perfil
        peticion.session.create()
        data = {}
        addData(peticion, data)
        return data

    def test_perfil_normal_sin_secciones_administrativas_ni_rotulo(self):
        for usuario, perfil in ((self.cliente_sin_rol, perfiles.ADMINISTRATIVO), (self.cliente, perfiles.CLIENTE)):
            data = self._data(usuario, perfil)
            self.assertEqual(data['perfil_activo'], perfiles.CLIENTE)
            self.assertEqual([g.nombre for g in data['grupos']], [etapas.MENSAJES_Y_PUBLICACIONES, etapas.CAMPANAS])
            self.assertEqual(data['seccion_administrativa'], '')

    def test_administrador_recibe_solo_administracion_sin_perder_permisos(self):
        from seguridad.models import Modulo
        data = self._data(self.admin, perfiles.ADMINISTRATIVO)
        self.assertEqual(data['perfil_activo'], perfiles.ADMINISTRATIVO)
        self.assertEqual([g.nombre for g in data['grupos']], ['Sitio'])
        self.assertTrue(data['menu_administrativo'])
        self.assertEqual(data['seccion_administrativa'], '')
        self.assertNotIn('group', data)
        self.assertLessEqual(set(Modulo.objects.values_list('id', flat=True)), set(data['modulos_permitidos_id']))
