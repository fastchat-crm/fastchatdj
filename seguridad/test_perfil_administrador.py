"""Perfil Administrador con menú propio (2026-11-27): menú solo de administración, selector Normal | Administrador
en el menú del avatar, inicio por perfil, la regla "el Administrador abre una pantalla de cliente" y Configurar IA.
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_perfil_administrador
Las clases SimpleTestCase no tocan la base; las TestCase usan la SQLite en memoria. Ver .ai/docs/perfiles.md §15.
"""
import json
import os
import re
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.messages.storage.fallback import FallbackStorage  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings  # noqa: E402
from django.urls import resolve  # noqa: E402

from seguridad import etapas, migas, perfiles  # noqa: E402
from seguridad.perfiles import ADMINISTRATIVO, CLIENTE, COOKIE  # noqa: E402

SECCIONES_ADMINISTRADOR = ['Resumen', 'Clientes y usuarios', 'Conexiones de la plataforma', 'IA · Configuración',
                           'IA · Reportes', 'Monitoreo', 'Sitio', 'Catálogos', 'Técnico', 'Resultados de clientes']
SECCIONES_CLIENTE = [etapas.MENSAJES_Y_PUBLICACIONES, etapas.ANALITICAS, etapas.PLANIFICADOR, etapas.CONTACTOS_Y_VENTAS,
                     etapas.CAMPANAS, etapas.ASISTENTE_IA, etapas.AJUSTES]
# Configurar IA partida en dos (decisión del dueño, 2026-12-05).
CONFIGURAR_IA = ['Claves y proveedores', 'Modelos y precios', 'Parámetros y límites', 'Equipos de marca',
                 'Fichas técnicas por red']
REPORTES_IA = ['Uso y costos', 'Consumo por usuario', 'Alertas de consumo', 'Trazas IA']
# Entradas del menú de IA (con las `?tab=` y las Fichas) y, de ellas, las pantallas del Centro de IA (`view_centro_ia.SECCIONES`).
RUTAS_MENU_IA = [url for url, _nombre, _orden in etapas.ENTRADAS_CONFIGURAR_IA]
RUTAS_IA = [url for url in RUTAS_MENU_IA if url.startswith('/crm/centro-ia/') and '?' not in url]
INICIO_ADMIN = '/panel/'
RUTAS = tuple(sorted(set(perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS) | {'/seguridad/documentacion/'}))
NAVEGACION = {'HTTP_SEC_FETCH_DEST': 'document', 'HTTP_SEC_FETCH_MODE': 'navigate', 'HTTP_SEC_FETCH_SITE': 'same-origin'}

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def _semilla():
    from seguridad.management.commands.seed_modulos import SECCIONES
    return SECCIONES


def _secciones_admin_de_la_semilla():
    """Las secciones de Administrador de seed_modulos como las arma la base: módulos por `orden`, `id`."""
    secciones, pk = [], 0
    for seccion in _semilla():
        if seccion.get('perfil') != ADMINISTRATIVO:
            continue
        modulos = []
        for url, nombre, orden in seccion['modulos']:
            pk += 1
            modulos.append(SimpleNamespace(id=pk, url=url, nombre=nombre, orden=orden))
        secciones.append(SimpleNamespace(nombre=seccion['nombre'], icono=seccion['icono'],
                                         modulos=sorted(modulos, key=lambda m: (m.orden, m.id))))
    return secciones


def _menu_admin_de_la_semilla(visibles=None):
    return etapas.armar_secciones_administrativas(_secciones_admin_de_la_semilla(), visibles)


def _grupos_cliente():
    grupos, pk = [], 0
    for seccion in _semilla():
        if seccion.get('perfil') == ADMINISTRATIVO:
            continue
        modulos = []
        for url, nombre, orden in sorted(seccion['modulos'], key=lambda m: m[2]):
            pk += 1
            modulos.append(SimpleNamespace(id=pk, url=url, nombre=nombre, orden=orden))
        grupos.append(SimpleNamespace(nombre=seccion['nombre'], icono=seccion['icono'], modulos_activos=modulos))
    return grupos


class UsuarioFalso:
    def __init__(self, pk=7, superusuario=True, staff=True, grupos=()):
        self.pk = self.id = pk
        self.is_superuser = superusuario
        self.is_staff = staff
        self.is_active = True
        self.is_authenticated = True
        self.groups = SimpleNamespace(filter=lambda name=None: SimpleNamespace(exists=lambda: name in grupos))


def _peticion(ruta, perfil=ADMINISTRATIVO, metodo='get', usuario=None, cabeceras=None, ajax=False, datos=None):
    request = getattr(RequestFactory(), metodo)(ruta, data=datos or {}, **(cabeceras or {}))
    request.user = usuario or UsuarioFalso()
    request.session = {perfiles.CLAVE_SESION: perfil}
    request.is_ajax = ajax
    request._messages = FallbackStorage(request)
    return request


def _html_base(grupos, perfil, menu_administrativo, ruta='/seguridad/configuracion/', perfiles_usuario=None,
               plantilla='base.html', **extra):
    usuario = SimpleNamespace(is_authenticated=True, is_superuser=True, is_staff=True, pk=1, id=1, first_name='Ana',
                              username='ana', get_full_name='Ana', groups_str='Administrador', get_foto_gris='')
    contexto = {
        'request': SimpleNamespace(user=usuario, path=ruta, get_full_path=lambda: ruta, session={}, GET={}),
        'grupos': grupos, 'modulos_id': [m.id for g in grupos for m in g.modulos_activos], 'ruta_val': ruta,
        'fecha_session_expira': 3600, 'csrf_token': 'token-de-prueba', 'agrupar_menu_por_red': perfil == CLIENTE,
        'seccion_administrativa': '', 'perfil_activo': perfil, 'inicio_perfil': perfiles.inicio_de(perfil),
        'nombreempresa': 'Empresa de prueba', 'alias': 'Empresa de prueba',
        'perfiles_usuario': perfiles_usuario if perfiles_usuario is not None else [
            (CLIENTE, perfiles.NOMBRES[CLIENTE]), (ADMINISTRATIVO, perfiles.NOMBRES[ADMINISTRATIVO])],
        **extra,
    }
    if menu_administrativo:
        contexto['menu_administrativo'] = True
    return render_to_string(plantilla, contexto)


def _menu_lateral(html):
    inicio = html.index('class="startbar-menu"')
    return html[inicio:html.index('class="startbar-overlay', inicio)]


class MenuAdministradorTest(SimpleTestCase):
    """`etapas.armar_secciones_administrativas`: el menú del perfil Administrador, sin base de datos."""

    def secciones(self, visibles=None):
        return _menu_admin_de_la_semilla(visibles)

    def test_solo_administracion_con_las_secciones_en_el_orden_pedido(self):
        secciones = self.secciones()
        self.assertEqual([s.nombre for s in secciones], SECCIONES_ADMINISTRADOR)
        for seccion in secciones:
            for modulo in seccion.modulos_activos:
                self.assertTrue(perfiles.es_ruta_administrativa(modulo.url, RUTAS), modulo.url)
        urls = {m.url for s in secciones for m in s.modulos_activos}
        for url in ('/conversaciones/', '/publicaciones/', '/contactos/', '/whatsapp/campanas/', '/whatsapp/sesiones/',
                    '/crm/entrenamiento/', '/crm/perfil_empresa/'):
            self.assertNotIn(url, urls)

    def test_ia_configuracion_e_ia_reportes_traen_sus_entradas_en_orden_y_esconden_el_centro_completo(self):
        secciones = {s.nombre: s for s in self.secciones()}
        for nombre, esperadas in ((etapas.CONFIGURAR_IA, CONFIGURAR_IA), (etapas.REPORTES_IA, REPORTES_IA)):
            pintadas = etapas.presentar_entradas_menu(list(secciones[nombre].modulos_activos), False, None, None)
            self.assertEqual([m.nombre_menu for m in pintadas], esperadas, nombre)
            self.assertTrue(all(m.red_menu is None for m in pintadas))
        self.assertIn('/crm/centro-ia/', [m.url for m in secciones[etapas.CONFIGURAR_IA].modulos_activos])
        self.assertNotIn('/crm/centro-ia/', [m.url for s in secciones.values()
                                             for m in etapas.presentar_entradas_menu(list(s.modulos_activos), False)])

    def test_resumen_es_enlace_directo_y_las_demas_secciones_se_despliegan(self):
        secciones = self.secciones()
        self.assertEqual(secciones[0].enlace, perfiles.RESUMEN_PLATAFORMA)
        self.assertTrue(all(not s.enlace for s in secciones[1:]))

    def test_seccion_con_solo_entradas_ocultas_no_sale(self):
        tecnico = SimpleNamespace(nombre='Técnico', icono='fa fa-wrench', modulos=[
            SimpleNamespace(id=1, url='/seguridad/arbol-de-url/', nombre='Árbol de URLs', orden=0)])
        sitio = SimpleNamespace(nombre='Sitio', icono='fa fa-globe', modulos=[
            SimpleNamespace(id=3, url='/seguridad/documentacion/', nombre='Documentación', orden=0),
            SimpleNamespace(id=4, url='/seguridad/configuracion/', nombre='Configuración', orden=1)])
        secciones = etapas.armar_secciones_administrativas([tecnico, sitio])
        self.assertEqual([s.nombre for s in secciones], ['Sitio'])
        self.assertFalse(hasattr(etapas, 'OTRAS_PANTALLAS'))

    def test_resumen_con_otra_entrada_deja_de_ser_enlace(self):
        resumen = SimpleNamespace(nombre='Resumen', icono='fa fa-gauge-high', modulos=[
            SimpleNamespace(id=1, url='/seguridad/resumen-plataforma/', nombre='Resumen', orden=0),
            SimpleNamespace(id=2, url='/seguridad/resumen-plataforma/extra/', nombre='Extra', orden=1)])
        self.assertEqual(etapas.armar_secciones_administrativas([resumen])[0].enlace, '')

    def test_las_rutas_de_ia_son_administrativas_y_de_su_seccion(self):
        from seguridad.management.commands.seed_modulos import seccion_de_semilla
        for url in RUTAS_MENU_IA:
            self.assertTrue(perfiles.es_ruta_administrativa(url, perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS), url)
            self.assertEqual(etapas.seccion_de_url(url), perfiles.SECCION_ADMINISTRATIVA)
            esperada = etapas.REPORTES_IA if url.startswith('/crm/centro-ia/uso/') else etapas.CONFIGURAR_IA
            self.assertEqual(seccion_de_semilla(url)['nombre'], esperada, url)
        for url in ('/crm/centro-ia/', '/crm/equipos-marca/', '/crm/centro-ia/ver-clave/'):
            self.assertEqual(seccion_de_semilla(url)['nombre'], etapas.CONFIGURAR_IA, url)
        self.assertEqual(seccion_de_semilla('/whatsapp/trazas/')['nombre'], etapas.REPORTES_IA)
        self.assertIn('/crm/centro-ia/', etapas.ENTRADAS_OCULTAS)

    def test_las_entradas_con_pestana_no_dan_acceso_a_ninguna_ruta(self):
        # `secure_module` compara la ruta pedida por prefijo con la URL del Modulo: una URL con `?` nunca la cubre.
        for url in RUTAS_MENU_IA:
            if '?' in url:
                for ruta in ('/crm/centro-ia/uso/', '/crm/centro-ia/', '/crm/centro-ia/claves/'):
                    self.assertFalse(ruta.startswith(url), (ruta, url))


@override_settings(ROOT_URLCONF='fastchatdj.urls')
class MenuRenderTest(SimpleTestCase):
    """El menú lateral de templates/base.html en cada perfil."""

    def test_administrador_solo_ve_administracion_con_un_rotulo_arriba(self):
        grupos = _menu_admin_de_la_semilla()
        menu = _menu_lateral(_html_base(grupos, ADMINISTRATIVO, True))
        self.assertRegex(menu, r'<li class="menu-label pt-0 mt-0">\s*<span>Administración</span>')
        self.assertNotIn('<span>Menu</span>', menu)
        self.assertNotIn('<span>Panel</span>', menu)
        self.assertNotIn('data-menu-titulo', menu)
        self.assertNotIn('data-red-titulo', menu)
        nombres = re.findall(r'<i class="[^"]+ menu-icon"></i>\s*<span>([^<]+)</span>', menu)
        self.assertEqual(nombres, SECCIONES_ADMINISTRADOR)
        for seccion in SECCIONES_CLIENTE:
            self.assertNotIn(f'id="sidebar{seccion.replace(" ", "")}"', menu)
        self.assertRegex(menu, r'<a class="nav-link [^"]*" href="/seguridad/resumen-plataforma/">\s*'
                               r'<i class="fa fa-gauge-high')
        ia = menu[menu.index('id="sidebarIA·Configuración"'):]
        ia = ia[:ia.index('</ul>')]
        self.assertEqual(re.findall(r'>([^<>]+)</a>', ia), CONFIGURAR_IA)
        reportes = menu[menu.index('id="sidebarIA·Reportes"'):]
        reportes = reportes[:reportes.index('</ul>')]
        self.assertEqual(re.findall(r'>([^<>]+)</a>', reportes), REPORTES_IA)
        # La URL ya trae `?`: el menú le suma sus parámetros con `&`, no con otro `?` (sería tab="alertas?").
        self.assertIn('href="/crm/centro-ia/uso/?tab=alertas&amp;', reportes)
        self.assertNotIn('?tab=alertas?', reportes)
        self.assertNotIn('>Centro de IA</a>', menu)
        self.assertIn('data-buscar="Claves y proveedores"', ia)

    def test_normal_igual_que_antes_sin_administracion(self):
        menu = _menu_lateral(_html_base(_grupos_cliente(), CLIENTE, False, ruta='/whatsapp/campanas/'))
        self.assertRegex(menu, r'<li class="menu-label pt-0 mt-0">\s*<span>Menu</span>')
        self.assertIn('<span>Panel</span>', menu)
        self.assertNotIn('Administración', menu)
        nombres = re.findall(r'<i class="[^"]+ menu-icon"></i>\s*<span>([^<]+)</span>', menu)
        self.assertEqual(nombres, ['Panel'] + SECCIONES_CLIENTE)
        for seccion in SECCIONES_ADMINISTRADOR:
            self.assertNotIn(f'id="sidebar{seccion.replace(" ", "")}"', menu)

    def test_la_entrada_activa_y_su_seccion_abierta_en_el_administrador(self):
        grupos = _menu_admin_de_la_semilla()
        menu = _menu_lateral(_html_base(grupos, ADMINISTRATIVO, True, ruta='/crm/centro-ia/modelos/',
                                        group=etapas.CONFIGURAR_IA))
        self.assertIn('class="collapse show"\n                                 id="sidebarIA·Configuración"', menu)
        self.assertEqual(re.findall(r'<a class="nav-link active"[^>]*>([^<]+)</a>', menu), ['Modelos y precios'])


@override_settings(ROOT_URLCONF='fastchatdj.urls')
class InterruptorRenderTest(SimpleTestCase):
    """Selector de perfil dentro del menú del avatar (base.html y base_chat.html), no en la barra superior (pedido del
    dueño, 2026-11-28: "eso va en el dropdown, no ahí")."""

    FORMULARIO = '<form method="post" action="/seguridad/perfil-activo/" class="perfil-menu"'

    def selector(self, html):
        inicio = html.index(self.FORMULARIO)
        return html[inicio:html.index('</form>', inicio)]

    def menu_del_avatar(self, html, plantilla):
        if plantilla == 'base.html':
            inicio = html.index('<img src="" alt="" class="thumb-lg rounded-circle">')
            return html[inicio:html.index('Cerrar Sesión', inicio)]
        inicio = html.index('class="chat-user-btn"')
        return html[inicio:html.index('Cerrar sesión', inicio)]

    def test_va_en_el_menu_del_avatar_con_la_activa_marcada(self):
        for plantilla, ruta in (('base.html', '/seguridad/configuracion/'), ('base_chat.html', '/conversaciones/')):
            for perfil, activa, otra in ((ADMINISTRATIVO, 'Administrador', 'Normal'), (CLIENTE, 'Normal', 'Administrador')):
                html = _html_base([], perfil, perfil == ADMINISTRATIVO, ruta=ruta, plantilla=plantilla)
                self.assertEqual(html.count('action="/seguridad/perfil-activo/"'), 1, plantilla)
                control = self.selector(self.menu_del_avatar(html, plantilla))
                self.assertIn('Perfil activo</small>', control)
                self.assertIn('name="csrfmiddlewaretoken" value="token-de-prueba"', control)
                self.assertIn(f'<input type="hidden" name="next" value="{ruta}">', control)
                self.assertNotIn('outline', control)
                clave = ADMINISTRATIVO if perfil == ADMINISTRATIVO else CLIENTE
                otra_clave = CLIENTE if perfil == ADMINISTRATIVO else ADMINISTRATIVO
                self.assertRegex(control, rf'<button type="submit" name="perfil" value="{clave}"\s+'
                                          rf'class="dropdown-item perfil-menu-opcion active" aria-current="true">'
                                          rf'\s*<i[^>]*></i>\s*<span>{activa}</span>\s*<i class="fa fa-check')
                self.assertRegex(control, rf'<button type="submit" name="perfil" value="{otra_clave}"\s+'
                                          rf'class="dropdown-item perfil-menu-opcion">\s*<i[^>]*></i>\s*<span>{otra}</span>'
                                          rf'\s*</button>')
                self.assertIn('/static/css/seguridad/selector_perfil.css?v1.2', html)

    def test_en_la_barra_superior_no_queda_nada_del_perfil(self):
        html = _html_base([], ADMINISTRATIVO, True)
        barra = html[html.index('class="topbar d-print-none"'):html.index('class="dropdown topbar-item"')]
        self.assertNotIn('perfil', barra.lower())
        chat = _html_base([], CLIENTE, False, ruta='/conversaciones/', plantilla='base_chat.html')
        barra = chat[chat.index('class="chat-navbar-actions"'):chat.index('class="chat-user-btn"')]
        self.assertNotIn('perfil-activo', barra)

    def test_no_sale_con_un_solo_perfil(self):
        for plantilla in ('base.html', 'base_chat.html'):
            html = _html_base([], CLIENTE, False, perfiles_usuario=[(CLIENTE, 'Normal')], plantilla=plantilla)
            self.assertNotIn('perfil-activo', html.split('</head>', 1)[1], plantilla)

    def test_resaltado_azul_sin_celeste_y_con_contraste(self):
        from core.tema_organizacion import contraste
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, 'static/css/seguridad/selector_perfil.css'), encoding='utf-8') as archivo:
            hoja = archivo.read()
        self.assertNotIn('00cdff', hoja.lower())
        self.assertNotIn('btn-outline', hoja)
        pares = re.findall(r'background-color: (#[0-9a-f]{6});\s+color: (?:var\(--fc-btn-primario, )?(#[0-9a-f]{6})', hoja)
        self.assertEqual(pares, [('#eff6ff', '#2563eb'), ('#212c41', '#60a5fa')])
        for fondo, texto in pares:
            self.assertGreaterEqual(contraste(texto, fondo), 4.5, (texto, fondo))


class InicioPorPerfilTest(SimpleTestCase):
    def test_inicio_de_cada_perfil(self):
        self.assertEqual(perfiles.inicio_de(CLIENTE), '/panel/')
        self.assertEqual(perfiles.inicio_de(ADMINISTRATIVO), '/panel/')
        self.assertEqual(perfiles.inicio_de(None), '/panel/')

    @mock.patch('seguridad.perfiles.rutas_administrativas', return_value=RUTAS)
    def test_raiz_y_panel_pintan_el_panel_del_administrador(self, _rutas):
        # Desde el 2026-12-07 el inicio del Administrador es su propio panel en /panel/ (seguridad/panel_admin.py): ni
        # "/" ni "/panel/" redirigen al resumen de la plataforma, y no cambian el perfil.
        for ruta in ('/', '/panel/'):
            peticion = _peticion(ruta, cabeceras=NAVEGACION)
            self.assertIsNone(perfiles.respuesta_por_perfil(peticion), ruta)
            self.assertEqual(peticion.session[perfiles.CLAVE_SESION], ADMINISTRATIVO, ruta)
            self.assertIsNone(perfiles.respuesta_por_perfil(_peticion(ruta, perfil=CLIENTE, cabeceras=NAVEGACION)), ruta)
            self.assertIsNone(perfiles.respuesta_por_perfil(_peticion(ruta, ajax=True, cabeceras=NAVEGACION)), ruta)
            self.assertIsNone(perfiles.respuesta_por_perfil(_peticion(ruta, metodo='post')), ruta)
            self.assertIsNone(perfiles.respuesta_por_perfil(_peticion(ruta)), ruta)
        self.assertIsNone(perfiles.respuesta_por_perfil(_peticion(perfiles.RESUMEN_PLATAFORMA, cabeceras=NAVEGACION)))

    @mock.patch('seguridad.perfiles.rutas_administrativas', return_value=RUTAS)
    def test_sin_superusuario_no_redirige_para_no_entrar_en_bucle(self, _rutas):
        miembro = UsuarioFalso(superusuario=False, grupos=(perfiles.GRUPO_ADMINISTRACION,))
        for ruta in ('/', '/panel/'):
            self.assertIsNone(perfiles.respuesta_por_perfil(_peticion(ruta, usuario=miembro, cabeceras=NAVEGACION)), ruta)
        self.assertEqual(perfiles.inicio_de(perfiles.perfil_activo(_peticion('/', usuario=miembro))), INICIO_ADMIN)

    def test_la_miga_de_inicio_apunta_al_inicio_del_perfil(self):
        modulos = [{'id': 1, 'url': '/seguridad/resumen-plataforma/', 'nombre': 'Resumen de la plataforma'},
                   {'id': 2, 'url': '/crm/centro-ia/claves/', 'nombre': 'Claves y proveedores'}]
        inicio = perfiles.inicio_de(ADMINISTRATIVO)
        self.assertEqual(migas.construir('/panel/', modulos, '', 'Inicio', inicio=inicio), [{'texto': 'Inicio', 'url': ''}])
        self.assertEqual(migas.construir('/seguridad/resumen-plataforma/', modulos, 'Resumen', 'Resumen de la plataforma',
                                         inicio=inicio)[0], {'texto': 'Inicio', 'url': '/panel/'})
        resultado = migas.construir('/crm/centro-ia/claves/', modulos, etapas.CONFIGURAR_IA, 'Claves y proveedores',
                                    inicio=inicio)
        self.assertEqual(resultado, [{'texto': 'Inicio', 'url': inicio}, {'texto': etapas.CONFIGURAR_IA, 'url': ''},
                                     {'texto': 'Claves y proveedores', 'url': ''}])
        self.assertEqual(migas.construir('/whatsapp/campanas/', [], '', 'Campañas')[0]['url'], '/panel/')

    def test_la_seccion_de_la_miga_sale_de_las_secciones_del_administrador(self):
        secciones = _menu_admin_de_la_semilla()
        claves = next(m for s in secciones for m in s.modulos_activos if m.url == '/crm/centro-ia/claves/')
        centro = next(m for s in secciones for m in s.modulos_activos if m.url == '/crm/centro-ia/')
        self.assertEqual(migas.seccion_del_modulo(secciones, {'id': claves.id}), etapas.CONFIGURAR_IA)
        self.assertEqual(migas.seccion_del_modulo(secciones, {'id': centro.id}), etapas.CONFIGURAR_IA)
        self.assertEqual(migas.seccion_del_modulo(secciones, {'id': 99999}), '')

    @override_settings(ROOT_URLCONF='fastchatdj.urls')
    def test_logo_y_atras_llevan_al_inicio_del_perfil(self):
        html = _html_base([], ADMINISTRATIVO, True, ruta='/crm/centro-ia/claves/')
        self.assertIn('<a href="/panel/" class="logo">', html)
        self.assertRegex(html, r'href="/panel/"\s+class="btn btn-default btn-sm">')
        html = _html_base([], ADMINISTRATIVO, True, ruta='/panel/')
        self.assertNotIn('Atrás', html)
        html = _html_base([], CLIENTE, False, ruta='/whatsapp/campanas/')
        self.assertIn('<a href="/panel/" class="logo">', html)
        self.assertRegex(html, r'href="/panel/"\s+class="btn btn-default btn-sm">')


@mock.patch('seguridad.perfiles.nombre_de_pantalla', return_value='Configuración del sitio')
@mock.patch('seguridad.perfiles.rutas_administrativas', return_value=RUTAS)
class AdministradorAbreRutaDeClienteTest(SimpleTestCase):
    """En perfil Administrador, una pantalla de cliente se abre y el perfil pasa a Normal, solo en GET de página
    completa; POST, AJAX, fetch y precargas se atienden sin cambiar de perfil."""

    def perfil_tras(self, request):
        self.assertIsNone(perfiles.respuesta_por_perfil(request))
        return request.session[perfiles.CLAVE_SESION]

    def test_get_de_pagina_completa_pasa_a_normal(self, _rutas, _nombre):
        for cabeceras in (NAVEGACION, {**NAVEGACION, 'HTTP_SEC_FETCH_SITE': 'cross-site'}):
            request = _peticion('/whatsapp/campanas/', cabeceras=cabeceras)
            self.assertEqual(self.perfil_tras(request), CLIENTE)
            self.assertEqual(request._fc_perfil_activo, CLIENTE)

    def test_post_ajax_fetch_y_precargas_no_cambian_el_perfil(self, _rutas, _nombre):
        casos = (
            _peticion('/whatsapp/campanas/', metodo='post', datos={'action': 'x'}),
            _peticion('/whatsapp/campanas/', ajax=True),
            _peticion('/whatsapp/campanas/', cabeceras={'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}),
            _peticion('/whatsapp/campanas/', cabeceras={'HTTP_SEC_FETCH_DEST': 'empty', 'HTTP_SEC_FETCH_MODE': 'cors'}),
            _peticion('/whatsapp/campanas/', cabeceras={'HTTP_SEC_FETCH_DEST': 'iframe', 'HTTP_SEC_FETCH_MODE': 'navigate'}),
            _peticion('/whatsapp/campanas/', cabeceras={**NAVEGACION, 'HTTP_SEC_PURPOSE': 'prefetch'}),
            _peticion('/whatsapp/campanas/', cabeceras={**NAVEGACION, 'HTTP_PURPOSE': 'prefetch'}),
            _peticion('/whatsapp/campanas/', cabeceras={**NAVEGACION, 'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}),
            _peticion('/whatsapp/campanas/'),
            _peticion('/whatsapp/campanas/', metodo='head', cabeceras=NAVEGACION),
        )
        for request in casos:
            self.assertEqual(self.perfil_tras(request), ADMINISTRATIVO, (request.method, dict(request.headers)))

    def test_pantallas_administrativas_y_comunes_no_cambian_el_perfil(self, _rutas, _nombre):
        for ruta in ('/seguridad/configuracion/', '/crm/centro-ia/claves/', '/perfilpanel/'):
            self.assertEqual(self.perfil_tras(_peticion(ruta, cabeceras=NAVEGACION)), ADMINISTRATIVO, ruta)

    def test_el_cambio_no_escribe_la_cookie_de_la_ultima_eleccion(self, _rutas, _nombre):
        from core.funciones import secure_module

        def vista(request):
            return HttpResponse('ok')
        request = _peticion('/whatsapp/campanas/', cabeceras=NAVEGACION)
        respuesta = secure_module(vista)(request)
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn(COOKIE, respuesta.cookies)
        self.assertEqual(request.session[perfiles.CLAVE_SESION], CLIENTE)

    def test_por_secure_module_la_vista_se_atiende_en_los_dos_casos(self, _rutas, _nombre):
        from core.funciones import secure_module
        llamadas = []

        def vista(request):
            llamadas.append((request.method, perfiles.perfil_activo(request)))
            return HttpResponse('ok')
        envuelta = secure_module(vista)
        self.assertEqual(envuelta(_peticion('/whatsapp/campanas/', metodo='post')).status_code, 200)
        self.assertEqual(envuelta(_peticion('/whatsapp/campanas/', cabeceras=NAVEGACION)).status_code, 200)
        self.assertEqual(llamadas, [('POST', ADMINISTRATIVO), ('GET', CLIENTE)])

    def test_el_normal_sigue_sin_abrir_rutas_administrativas(self, _rutas, _nombre):
        for ruta in ('/seguridad/configuracion/', *RUTAS_IA):
            solo_normal = UsuarioFalso(superusuario=False)
            respuesta = perfiles.respuesta_por_perfil(_peticion(ruta, perfil=CLIENTE, usuario=solo_normal))
            self.assertEqual((respuesta.status_code, respuesta['Location']), (302, perfiles.INICIO), ruta)
            respuesta = perfiles.respuesta_por_perfil(_peticion(ruta, perfil=CLIENTE, metodo='post', usuario=solo_normal))
            self.assertEqual(respuesta.status_code, 403, ruta)
            self.assertTrue(json.loads(respuesta.content)['error'])
            # Auditoría M1: quien tiene el perfil administrativo no recibe 403 en el Normal (dos pestañas).
            self.assertIsNone(perfiles.respuesta_por_perfil(_peticion(ruta, perfil=CLIENTE, metodo='post')), ruta)
            with mock.patch('seguridad.perfiles._pantalla_cambio_de_perfil', return_value=HttpResponse(status=403)):
                self.assertEqual(perfiles.respuesta_por_perfil(_peticion(ruta, perfil=CLIENTE)).status_code, 403, ruta)


@override_settings(ALLOWED_HOSTS=['testserver'])
@mock.patch('seguridad.perfiles.rutas_administrativas', return_value=RUTAS)
class DestinoPorPerfilTest(SimpleTestCase):
    def test_cada_perfil_solo_vuelve_a_sus_pantallas(self, _rutas):
        request = _peticion('/seguridad/perfil-activo/', metodo='post')
        inicio = perfiles.INICIO_ADMINISTRATIVO
        self.assertEqual(perfiles.destino_seguro(request, '/seguridad/configuracion/?x=1', ADMINISTRATIVO, inicio),
                         '/seguridad/configuracion/?x=1')
        self.assertEqual(perfiles.destino_seguro(request, '/whatsapp/campanas/', ADMINISTRATIVO, inicio), inicio)
        self.assertEqual(perfiles.destino_seguro(request, '/panel/', ADMINISTRATIVO, inicio), inicio)
        self.assertEqual(perfiles.destino_seguro(request, '//otro.com/', ADMINISTRATIVO, inicio), inicio)
        self.assertEqual(perfiles.destino_seguro(request, '/whatsapp/campanas/#x', CLIENTE), '/whatsapp/campanas/#x')
        self.assertEqual(perfiles.destino_seguro(request, '/seguridad/configuracion/', CLIENTE), perfiles.INICIO)


def _cliente_http(usuario, perfil, **kwargs):
    cliente = Client(**kwargs)
    cliente.force_login(usuario)
    sesion = cliente.session
    sesion[perfiles.CLAVE_SESION] = perfil
    sesion.save()
    return cliente


class BaseConUsuarios(TestCase):
    @classmethod
    def setUpTestData(cls):
        from autenticacion.models import Usuario
        cls.jefe = Usuario.objects.create(username='jefe_pa', first_name='Jefe', is_superuser=True, is_staff=True)
        cls.comun = Usuario.objects.create(username='comun_pa', first_name='Comun', is_staff=True)

    def setUp(self):
        from django.core.cache import cache
        cache.clear()


@mock.patch('seguridad.view_perfil_activo.log')
class InterruptorPostTest(BaseConUsuarios):
    def test_sin_csrf_se_rechaza(self, log):
        cliente = _cliente_http(self.jefe, CLIENTE, enforce_csrf_checks=True)
        respuesta = cliente.post('/seguridad/perfil-activo/', {'perfil': ADMINISTRATIVO})
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(cliente.session[perfiles.CLAVE_SESION], CLIENTE)
        log.assert_not_called()

    def test_lleva_al_inicio_del_perfil_elegido_y_lo_recuerda(self, log):
        cliente = _cliente_http(self.jefe, CLIENTE)
        respuesta = cliente.post('/seguridad/perfil-activo/', {'perfil': ADMINISTRATIVO})
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, perfiles.INICIO_ADMINISTRATIVO))
        self.assertEqual(cliente.session[perfiles.CLAVE_SESION], ADMINISTRATIVO)
        self.assertIn(COOKIE, respuesta.cookies)
        respuesta = cliente.post('/seguridad/perfil-activo/', {'perfil': CLIENTE})
        self.assertEqual(respuesta['Location'], perfiles.INICIO)
        self.assertEqual(cliente.session[perfiles.CLAVE_SESION], CLIENTE)

    def test_next_seguro_y_del_perfil(self, log):
        cliente = _cliente_http(self.jefe, CLIENTE)
        for siguiente, esperado in (('/crm/centro-ia/uso/', '/crm/centro-ia/uso/'),
                                    ('https://otro.com/', perfiles.INICIO_ADMINISTRATIVO),
                                    ('/whatsapp/campanas/', perfiles.INICIO_ADMINISTRATIVO)):
            respuesta = cliente.post('/seguridad/perfil-activo/', {'perfil': ADMINISTRATIVO, 'next': siguiente})
            self.assertEqual(respuesta['Location'], esperado, siguiente)

    def test_quien_solo_tiene_el_normal_no_cambia(self, log):
        cliente = _cliente_http(self.comun, CLIENTE)
        respuesta = cliente.post('/seguridad/perfil-activo/', {'perfil': ADMINISTRATIVO})
        self.assertEqual(respuesta['Location'], perfiles.INICIO)
        self.assertEqual(cliente.session[perfiles.CLAVE_SESION], CLIENTE)
        self.assertNotIn(COOKIE, respuesta.cookies)


class MenuConAddDataTest(BaseConUsuarios):
    """`addData` real: en el perfil Administrador solo administración; los permisos no cambian."""

    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import Group
        from autenticacion.models import PerfilAdministrativo
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        self.modulos = {}
        for seccion in _semilla():
            grupo = ModuloGrupo.objects.create(nombre=seccion['nombre'], icono=seccion['icono'],
                                               prioridad=seccion['prioridad'], perfil=seccion.get('perfil', CLIENTE))
            for url, nombre, orden in seccion['modulos']:
                self.modulos[url] = Modulo.objects.create(url=url, nombre=nombre, orden=orden)
                grupo.modulos.add(self.modulos[url])
        administradores = Group.objects.create(name=perfiles.GRUPO_ADMINISTRACION)
        GroupModulo.objects.get_or_create(group=administradores)[0].modulos.add(*self.modulos.values())
        self.jefe.groups.add(administradores)
        PerfilAdministrativo.objects.get_or_create(usuario=self.jefe)

    def datos(self, perfil, ruta='/crm/centro-ia/claves/'):
        from django.contrib.sessions.backends.db import SessionStore
        from core.funciones import addData
        peticion = RequestFactory().get(ruta)
        peticion.user = self.jefe
        peticion.session = SessionStore()
        peticion.session[perfiles.CLAVE_SESION] = perfil
        peticion.session.create()
        data = {}
        addData(peticion, data)
        return data

    def test_administrador_secciones_inicio_y_miga(self):
        data = self.datos(ADMINISTRATIVO)
        self.assertEqual([g.nombre for g in data['grupos']], SECCIONES_ADMINISTRADOR)
        self.assertTrue(data['menu_administrativo'])
        self.assertEqual(data['inicio_perfil'], perfiles.INICIO_ADMINISTRATIVO)
        self.assertEqual(data['group'], etapas.CONFIGURAR_IA)
        self.assertEqual(data['migas'][0], {'texto': 'Inicio', 'url': perfiles.INICIO_ADMINISTRATIVO})
        self.assertEqual([m['texto'] for m in data['migas']], ['Inicio', etapas.CONFIGURAR_IA, 'Claves y proveedores'])
        self.assertEqual(set(data['modulos_permitidos_id']), {m.id for m in self.modulos.values()})

    def test_normal_como_siempre(self):
        data = self.datos(CLIENTE, ruta='/whatsapp/campanas/')
        # Sin redes no salen las entradas multirred, pero desde el 2026-12-05 cada sección de cliente tiene alguna genérica
        # (Conversaciones, Analítica de mensajes, Conexión de redes sociales), así que salen todas.
        self.assertEqual([g.nombre for g in data['grupos']], SECCIONES_CLIENTE)
        self.assertNotIn('menu_administrativo', data)
        self.assertEqual(data['inicio_perfil'], perfiles.INICIO)
        self.assertEqual(data['migas'][0], {'texto': 'Inicio', 'url': perfiles.INICIO})
        administrativas = {m.id for url, m in self.modulos.items() if perfiles.es_ruta_administrativa(url)}
        self.assertFalse(administrativas & set(data['modulos_permitidos_id']))

    def test_en_el_panel_la_miga_es_solo_inicio_y_el_resumen_cuelga_de_el(self):
        data = self.datos(ADMINISTRATIVO, ruta=perfiles.INICIO_ADMINISTRATIVO)
        self.assertEqual(data['migas'], [{'texto': 'Inicio', 'url': ''}])
        data = self.datos(ADMINISTRATIVO, ruta=perfiles.RESUMEN_PLATAFORMA)
        self.assertEqual(data['migas'][0], {'texto': 'Inicio', 'url': '/panel/'})
        self.assertEqual(data['group'], 'Resumen')


class ConfigurarIATest(BaseConUsuarios):
    """Las cuatro pantallas de IA · Configuración e IA · Reportes: solo administrador, con su título, sus pestañas y el POST con CSRF."""

    def pagina(self, ruta):
        respuesta = _cliente_http(self.jefe, ADMINISTRATIVO).get(ruta)
        self.assertEqual(respuesta.status_code, 200, ruta)
        return respuesta.content.decode()

    def pestanas(self, html):
        return re.findall(r'data-bs-target="#(cia[A-Za-z]+)"\s+type="button" role="tab"', html)

    def test_las_rutas_resuelven_a_la_vista_del_centro_de_ia(self):
        from crm.view_centro_ia import SECCIONES
        for url in ['/crm/centro-ia/', *RUTAS_IA]:
            self.assertEqual(resolve(url).func.__module__, 'core.funciones', url)
        self.assertEqual(sorted(SECCIONES), sorted(RUTAS_IA))

    def test_cada_seccion_con_su_titulo_y_solo_sus_pestanas(self):
        casos = {
            '/crm/centro-ia/claves/': ('Claves y proveedores', ['ciaClaves', 'ciaVector']),
            '/crm/centro-ia/modelos/': ('Modelos y precios', []),
            '/crm/centro-ia/parametros/': ('Parámetros y límites', ['ciaParams', 'ciaLimites', 'ciaTopes', 'ciaConstructor']),
            '/crm/centro-ia/uso/': ('Uso y costos', ['ciaUso', 'ciaPorUsuario', 'ciaAlertas', 'ciaOptim']),
        }
        for ruta, (titulo, pestanas) in casos.items():
            html = self.pagina(ruta)
            self.assertIn(f'<title>{titulo} |', html, ruta)
            self.assertEqual(self.pestanas(html), pestanas, ruta)
            self.assertNotIn('btn-outline', html, ruta)
        modelos = self.pagina('/crm/centro-ia/modelos/')
        self.assertIn('data-parte="precios"', modelos)
        self.assertRegex(modelos, r'class="tab-pane fade show active" id="ciaPrecios"')
        parametros = self.pagina('/crm/centro-ia/parametros/')
        self.assertIn('data-parte="topes"', parametros)
        self.assertIn('Topes por clave', parametros)
        self.assertRegex(parametros, r'class="tab-pane fade show active" id="ciaParams"')
        uso = self.pagina('/crm/centro-ia/uso/')
        self.assertRegex(uso, r'class="tab-pane fade show active" id="ciaUso"')

    def test_sin_el_banner_las_pestanas_van_directo_con_una_linea_pequena(self):
        from crm.view_centro_ia import SECCIONES
        html = self.pagina('/crm/centro-ia/')
        self.assertNotIn('cia-hero', html)
        self.assertRegex(html, r'<p class="text-muted small mb-2">Todo lo que gobierna el motor')
        for ruta in RUTAS_IA:
            html = self.pagina(ruta)
            self.assertNotIn('cia-hero', html, ruta)
            descripcion = SECCIONES[ruta][2]
            self.assertIn(f'title="{descripcion}">{descripcion}</h6>', html, ruta)
            self.assertNotRegex(html, r'<p class="text-muted small mb-2">' + re.escape(descripcion), ruta)
            self.assertNotIn('Todo lo que gobierna el motor', html, ruta)

    def test_el_centro_completo_sigue_con_todas_sus_pestanas(self):
        html = self.pagina('/crm/centro-ia/')
        self.assertIn('<title>Centro de IA |', html)
        self.assertEqual(self.pestanas(html), ['ciaClaves', 'ciaParams', 'ciaLimites', 'ciaVector', 'ciaOptim', 'ciaUso',
                                               'ciaPorUsuario', 'ciaAlertas', 'ciaPrecios'])
        self.assertIn('data-parte=""', html)
        self.assertNotIn('Topes por clave', html)

    def test_perfil_normal_no_las_abre(self):
        for ruta in RUTAS_IA:
            cliente = _cliente_http(self.comun, CLIENTE)
            respuesta = cliente.get(ruta)
            self.assertEqual((respuesta.status_code, respuesta['Location']), (302, perfiles.INICIO), ruta)
            respuesta = cliente.post(ruta, {'action': 'precios_topes'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            self.assertEqual(respuesta.status_code, 403, ruta)

    def test_el_post_exige_csrf(self):
        for ruta in RUTAS_IA:
            cliente = _cliente_http(self.jefe, ADMINISTRATIVO, enforce_csrf_checks=True)
            self.assertEqual(cliente.post(ruta, {'action': 'precios_topes'}).status_code, 403, ruta)

    def test_modelos_trae_solo_precios_y_parametros_solo_topes(self):
        cliente = _cliente_http(self.jefe, ADMINISTRATIVO)
        precios = cliente.post('/crm/centro-ia/modelos/', {'action': 'precios_topes', 'parte': 'precios'}).json()
        self.assertFalse(precios['error'])
        self.assertIn('Precios por modelo', precios['html'])
        self.assertNotIn('Topes por cliente y por agente', precios['html'])
        self.assertNotIn('ciaPtTopes', precios['html'])
        topes = cliente.post('/crm/centro-ia/parametros/', {'action': 'precios_topes', 'parte': 'topes'}).json()
        self.assertIn('Topes por cliente y por agente', topes['html'])
        self.assertNotIn('Precios por modelo', topes['html'])
        ambos = cliente.post('/crm/centro-ia/', {'action': 'precios_topes', 'parte': 'otra'}).json()
        self.assertIn('Precios de modelos', ambos['html'])
        self.assertIn('Topes por cliente y por agente', ambos['html'])

    def test_las_acciones_existentes_siguen_por_cada_ruta(self):
        from crm.models import PrecioModeloIA
        cliente = _cliente_http(self.jefe, ADMINISTRATIVO)
        with mock.patch('crm.view_centro_ia_precios.log'):
            respuesta = cliente.post('/crm/centro-ia/modelos/', {'action': 'guardar_precio', 'modelo': 'modelo-x',
                                                                 'precio_entrada': '1', 'precio_salida': '2'}).json()
        self.assertFalse(respuesta['error'], respuesta)
        self.assertTrue(PrecioModeloIA.objects.filter(modelo='modelo-x', status=True).exists())
        respuesta = cliente.post('/crm/centro-ia/uso/', {'action': 'uso_costos', 'dias': '7'}).json()
        self.assertFalse(respuesta['error'])
        self.assertEqual(cliente.post('/crm/centro-ia/claves/', {'action': 'nada'}).json()['message'],
                         'Acción no reconocida.')


class FichaClienteTest(BaseConUsuarios):
    """Clientes y usuarios › ficha de solo lectura (propuestas/modelo_perfiles.md): cuentas por red con su estado,
    usuarios del equipo por red y "Entrar como"; nada de contenido del cliente."""

    def setUp(self):
        super().setUp()
        from autenticacion.models import PerfilPersona, Usuario
        from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
        self.cliente = Usuario.objects.create(username='marca_demo', first_name='Marca', last_name='Demo',
                                              is_staff=True)
        PerfilPersona.objects.create(usuario=self.cliente)
        asesora = Usuario.objects.create(username='asesora_demo', is_staff=True)
        supervisor = Usuario.objects.create(username='supervisor_demo', is_staff=True)

        def cuenta(proveedor, estado, activo, nombre):
            return SesionWhatsApp.objects.create(usuario=self.cliente, proveedor=proveedor, estado=estado, activo=activo,
                                                 nombre=nombre, session_id=f'{nombre}-{proveedor}')
        ventas = cuenta('baileys', 'conectado', True, 'Ventas')
        cuenta('meta', 'conectado', False, 'Atención')
        tienda = cuenta('instagram', 'error', True, 'Tienda')
        for usuario_, sesion in ((asesora, ventas), (asesora, tienda), (supervisor, tienda), (self.cliente, ventas)):
            PerfilSesionWhatsApp.objects.create(usuario=usuario_, sesion=sesion)

    def test_cuentas_por_red_con_estado_y_usuarios_sin_contenido(self):
        from seguridad.resumen_plataforma import ficha_cliente
        ficha = ficha_cliente(self.cliente)
        redes = {fila['clave']: fila for fila in ficha['redes_cliente']}
        self.assertEqual(list(redes), ['whatsapp', 'instagram'])
        self.assertEqual((len(redes['whatsapp']['cuentas']), redes['whatsapp']['conectada'], redes['whatsapp']['pausada'],
                          redes['whatsapp']['usuarios']), (2, 1, 1, 1))
        self.assertEqual((redes['instagram']['caida'], redes['instagram']['usuarios']), (1, 2))
        self.assertEqual(ficha['totales_cliente'], {'conectada': 1, 'pausada': 1, 'caida': 1, 'cuentas': 3, 'usuarios': 2})
        texto = str(ficha)
        for prohibido in ('mensaje', 'conversacion', 'publicacion', 'contacto'):
            self.assertNotIn(prohibido, texto.lower())

    def test_la_pantalla_es_de_solo_lectura_y_lleva_entrar_como(self):
        cliente_http = _cliente_http(self.jefe, ADMINISTRATIVO)
        respuesta = cliente_http.get(f'/autenticacion/personas/?action=ficha&pk={self.cliente.pk}')
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertIn('Marca Demo', html)
        self.assertIn('Ventas', html)
        self.assertIn('Tienda', html)
        self.assertIn('action="/seguridad/cambiar-sesion/"', html)
        self.assertIn(f'name="pk" value="{self.cliente.pk}"', html)
        self.assertNotIn('btn-outline', html)
        listado = cliente_http.get('/autenticacion/personas/').content.decode()
        self.assertIn(f'?pk={self.cliente.pk}&action=ficha', listado)

    def test_una_cuenta_sin_nombre_sale_como_cuenta_y_su_id_sin_el_numero(self):
        from seguridad.resumen_plataforma import ficha_cliente
        from whatsapp.models import SesionWhatsApp
        sin_nombre = SesionWhatsApp.objects.create(usuario=self.cliente, proveedor='baileys', estado='conectado',
                                                   activo=True, nombre='', numero='593990001111', session_id='sin-nombre')
        ficha = ficha_cliente(self.cliente)
        nombres = [cuenta['nombre'] for fila in ficha['redes_cliente'] for cuenta in fila['cuentas']]
        self.assertIn(f'Cuenta {sin_nombre.pk}', nombres)
        self.assertNotIn('593990001111', str(ficha))

    def test_un_pk_con_digitos_que_no_son_ascii_vuelve_al_listado(self):
        cliente_http = _cliente_http(self.jefe, ADMINISTRATIVO)
        for pk in ('²', '١٢', '3²'):
            respuesta = cliente_http.get('/autenticacion/personas/', {'action': 'ficha', 'pk': pk})
            self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/autenticacion/personas/'), pk)

    def test_solo_el_administrador_y_un_cliente_que_existe(self):
        respuesta = _cliente_http(self.comun, CLIENTE).get(f'/autenticacion/personas/?action=ficha&pk={self.cliente.pk}')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, perfiles.INICIO))
        respuesta = _cliente_http(self.jefe, ADMINISTRATIVO).get('/autenticacion/personas/?action=ficha&pk=999999')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/autenticacion/personas/'))


class NormalSinInfraestructuraDeIATest(BaseConUsuarios):
    """Perfil Normal sin claves, modelos, costos ni consumo de IA (propuestas/modelo_perfiles.md)."""

    def setUp(self):
        super().setUp()
        from crm.models import AgentesIA, ApiKeyIA, PerfilNegocioIA
        self.perfil = PerfilNegocioIA.objects.create(usuario=self.jefe, nombre_empresa='Empresa Demo')
        self.claves = [ApiKeyIA.objects.create(perfil=self.perfil, descripcion=f'sk-demo-{n}', alias=f'Clave {n}',
                                               proveedor=3) for n in (1, 2)]
        self.agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Ventas Demo')
        self.agente.apikey.set(self.claves)

    def datos_del_formulario(self):
        from django import forms as djforms
        from crm.forms import AgentesIAForm
        form = AgentesIAForm(instance=self.agente)
        datos = {'action': 'changeagente', 'pk': str(self.agente.pk)}
        for nombre, campo in form.fields.items():
            if nombre == 'apikey':
                continue
            valor = form[nombre].value()
            if isinstance(campo, djforms.BooleanField):
                if valor:
                    datos[nombre] = 'on'
            elif valor is not None:
                datos[nombre] = valor
        return datos

    def test_editar_el_agente_sin_el_selector_conserva_sus_claves(self):
        cliente_http = _cliente_http(self.jefe, CLIENTE)
        with mock.patch('crm.view_mientrenamiento.log'):
            respuesta = cliente_http.post('/crm/entrenamiento/', {**self.datos_del_formulario(), 'nombre': 'Ventas'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.json()[0]['error'], respuesta.content[:300])
        self.agente.refresh_from_db()
        self.assertEqual(self.agente.nombre, 'Ventas')
        self.assertEqual(sorted(self.agente.apikey.values_list('id', flat=True)), sorted(c.id for c in self.claves))

    def test_las_pantallas_del_normal_no_muestran_claves_ni_modelos(self):
        cliente_http = _cliente_http(self.jefe, CLIENTE)
        formulario = cliente_http.get(f'/crm/entrenamiento/?action=procedimiento&id={self.agente.pk}').content.decode()
        self.assertNotIn('name="apikey"', formulario)
        self.assertNotIn('agenteModeloLLM', formulario)
        listado = cliente_http.get('/crm/entrenamiento/').content.decode()
        self.assertIn('Ventas Demo', listado)
        for prohibido in ('Clave 1', 'onclick="optimizarAgentesDefaults()"', 'Las API keys se administran',
                          'key(s) activa'):
            self.assertNotIn(prohibido, listado)
        conocimiento = cliente_http.get('/crm/rag/').content.decode()
        self.assertNotIn('name="apikey_id"', conocimiento)

    def test_conocimiento_conserva_su_clave_si_no_viene_el_selector(self):
        from crm.models import RagColeccion
        coleccion = RagColeccion.objects.create(perfil=self.perfil, nombre='Catálogo', apikey=self.claves[0])
        cliente_http = _cliente_http(self.jefe, CLIENTE)
        with mock.patch('crm.view_rag.log'):
            respuesta = cliente_http.post('/crm/rag/', {'action': 'change_coleccion', 'id': coleccion.pk,
                                                         'nombre': 'Catálogo 2026'})
        self.assertFalse(respuesta.json()['error'], respuesta.content[:300])
        coleccion.refresh_from_db()
        self.assertEqual((coleccion.nombre, coleccion.apikey_id), ('Catálogo 2026', self.claves[0].id))


class ConectarRedesConfiguradasTest(SimpleTestCase):
    """El cliente solo ve las redes que el administrador habilitó y configuró; el superusuario las ve todas."""

    ACTIVAS = {'whatsapp_qr': True, 'whatsapp_api': True, 'instagram': True, 'messenger': True, 'tiktok': True,
               'linkedin': True, 'youtube': True}
    URLS = {'/whatsapp/sesiones/', '/whatsapp/sesiones/instagram/', '/whatsapp/sesiones/facebook/', '/whatsapp/sesiones/tiktok/',
            '/whatsapp/sesiones/linkedin/', '/whatsapp/sesiones/youtube/'}

    def claves(self, tarjetas):
        return [tarjeta['clave'] for tarjeta in tarjetas]

    def test_solo_las_habilitadas_y_configuradas(self):
        from seguridad import redes
        oauth = {'linkedin': {'vista': True, 'lista': True}, 'youtube': {'vista': True, 'lista': False}}
        tarjetas = redes.opciones_conectar({**self.ACTIVAS, 'messenger': False}, self.URLS, oauth)
        self.assertEqual(self.claves(redes.habilitadas_por_el_administrador(tarjetas, {'meta', 'linkedin'})),
                         ['whatsapp_api', 'whatsapp_qr', 'instagram', 'linkedin'])
        self.assertEqual(self.claves(redes.habilitadas_por_el_administrador(tarjetas, set())), ['whatsapp_qr'])
        sin_permiso = redes.opciones_conectar(self.ACTIVAS, {'/conversaciones/'}, oauth)
        visibles = {t['clave']: t for t in redes.habilitadas_por_el_administrador(sin_permiso, {'meta'})}
        self.assertEqual(visibles['instagram']['aviso'], redes.AVISO_PERMISO)

    def test_la_vista_filtra_al_cliente_y_no_al_superusuario(self):
        from seguridad import redes
        from whatsapp import view_sesiones
        datos = {'canales_activos': self.ACTIVAS, 'modulos_permitidos_id': [1]}
        oauth = {'linkedin': {'vista': True, 'lista': False}, 'youtube': {'vista': False, 'lista': False}}
        with mock.patch.object(view_sesiones, 'listas_para_conectar', return_value=oauth), \
                mock.patch.object(view_sesiones, 'urls_permitidas', return_value=self.URLS), \
                mock.patch.object(view_sesiones, 'redes_configuradas', return_value={'meta'}) as configuradas:
            cliente = view_sesiones._redes_para_conectar(SimpleNamespace(user=SimpleNamespace(is_superuser=False)), datos)
            jefe = view_sesiones._redes_para_conectar(SimpleNamespace(user=SimpleNamespace(is_superuser=True)), datos)
        configuradas.assert_called_once_with(oauth)
        self.assertEqual(self.claves(cliente), ['whatsapp_api', 'whatsapp_qr', 'facebook', 'instagram'])
        self.assertEqual(self.claves(jefe), [red['clave'] for red in redes.REDES])

    def test_redes_configuradas_lee_las_credenciales_de_la_plataforma(self):
        from seguridad import conexiones
        with mock.patch.object(conexiones, 'red_disponible', side_effect=lambda clave: clave == 'meta'):
            self.assertEqual(conexiones.redes_configuradas({'linkedin': {'lista': True}, 'youtube': {'lista': False}}),
                             {'meta', 'linkedin'})


class RedHabilitadaTest(SimpleTestCase):
    """`conexiones.red_habilitada`: interruptor de Configuración del sitio (si la red tiene) y credenciales de la
    plataforma (si las usa); ante un error, cerrada. `aviso_red_no_habilitada`: el superusuario siempre puede."""

    ACTIVOS = {'whatsapp_qr': True, 'whatsapp_api': True, 'instagram': False, 'messenger': True, 'tiktok': True,
               'linkedin': True, 'youtube': True}

    def test_interruptor_y_credenciales_de_cada_red(self):
        from seguridad import conexiones
        from seguridad.redes import REDES
        with mock.patch('seguridad.models.Configuracion.get_instancia', return_value=None), \
                mock.patch('whatsapp.view_sesiones.canales_activos', return_value=self.ACTIVOS), \
                mock.patch.object(conexiones, 'red_disponible', side_effect=lambda clave: clave in {'meta', 'linkedin'}):
            estado = {red['clave']: conexiones.red_habilitada(red['clave']) for red in REDES}
        self.assertEqual(estado, {'whatsapp_api': True, 'whatsapp_qr': True, 'facebook': True, 'instagram': False,
                                  'tiktok': False, 'linkedin': True, 'youtube': False})
        with mock.patch('seguridad.models.Configuracion.get_instancia', return_value=None), \
                mock.patch('whatsapp.view_sesiones.canales_activos', return_value={**self.ACTIVOS, 'linkedin': False}), \
                mock.patch.object(conexiones, 'red_disponible', return_value=True):
            self.assertFalse(conexiones.red_habilitada('linkedin'))
            self.assertTrue(conexiones.red_habilitada('youtube'))

    def test_ante_un_error_queda_cerrada_y_el_superusuario_siempre_puede(self):
        from seguridad import conexiones
        with mock.patch('seguridad.models.Configuracion.get_instancia', side_effect=RuntimeError('sin base')):
            self.assertFalse(conexiones.red_habilitada('whatsapp_qr'))
        with mock.patch.object(conexiones, 'red_habilitada', return_value=False):
            self.assertEqual(conexiones.aviso_red_no_habilitada(SimpleNamespace(is_superuser=True), 'tiktok'), '')
            self.assertEqual(conexiones.aviso_red_no_habilitada(SimpleNamespace(is_superuser=False), 'tiktok'),
                             'TikTok no está activa en la plataforma.')
        with mock.patch.object(conexiones, 'red_habilitada', return_value=True):
            self.assertEqual(conexiones.aviso_red_no_habilitada(SimpleNamespace(is_superuser=False), 'tiktok'), '')


class ConectarRedesEnElServidorTest(BaseConUsuarios):
    """Cada vista que inicia una conexión (OAuth, QR, alta manual o por token) rechaza en el servidor, con su aviso de
    siempre y sin iniciar nada, la red que el administrador no habilitó o no configuró; el superusuario sigue pudiendo."""

    PERMISOS = ('/whatsapp/', '/whatsapp/sesiones/facebook/', '/whatsapp/sesiones/instagram/', '/whatsapp/sesiones/tiktok/', '/whatsapp/sesiones/linkedin/',
                '/whatsapp/sesiones/youtube/')

    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Clientes de prueba de redes')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(
            *[Modulo.objects.create(url=url, nombre=url, orden=1) for url in self.PERMISOS])
        self.comun.groups.add(grupo)
        self.normal = _cliente_http(self.comun, CLIENTE)
        self.superusuario = _cliente_http(self.jefe, CLIENTE)
        apagada = mock.patch('seguridad.conexiones.red_habilitada', return_value=False)
        apagada.start()
        self.addCleanup(apagada.stop)

    def mensajes(self, respuesta):
        from django.contrib.messages import get_messages
        return [str(mensaje) for mensaje in get_messages(respuesta.wsgi_request)]

    def test_tiktok_linkedin_y_youtube_no_salen_a_la_red(self):
        credenciales = {'client_id': 'id-prueba', 'client_key': 'ck-prueba', 'client_secret': 'secreto-prueba'}
        for red, nombre, volver in (('tiktok', 'TikTok', '/tiktok/conectar/'), ('linkedin', 'LinkedIn', '/whatsapp/sesiones/linkedin/'),
                                    ('youtube', 'YouTube', '/whatsapp/sesiones/youtube/')):
            with self.subTest(red=red), \
                    mock.patch('seguridad.conexiones.credenciales_de', return_value=credenciales), \
                    mock.patch('seguridad.conexiones.base_publica', return_value='https://mensajeria.ejemplo.com'):
                respuesta = self.normal.get(f'/{red}/oauth/inicio/')
                self.assertEqual((respuesta.status_code, respuesta['Location']), (302, volver))
                self.assertIn(f'{nombre} no está activa en la plataforma.', self.mensajes(respuesta))
                self.assertNotIn(f'oauth_red_{red}', self.normal.session)
                respuesta = self.superusuario.get(f'/{red}/oauth/inicio/')
                self.assertTrue(respuesta['Location'].startswith('https://'), respuesta['Location'])
                self.assertIn(f'oauth_red_{red}', self.superusuario.session)

    def test_whatsapp_api_por_oauth_y_por_alta_manual(self):
        aviso = 'WhatsApp API oficial no está activa en la plataforma.'
        datos = {'nombre': 'Ventas', 'waba_id': '11', 'phone_number_id': '22', 'access_token': 'token-prueba'}
        with mock.patch('whatsapp.meta_manual_view._validar_con_graph', return_value={'ok': False, 'error': 'Meta: no'}) as graph:
            popup = self.normal.get('/whatsapp/meta/oauth/start/').content.decode()
            validar = self.normal.post('/whatsapp/meta/manual/validar/', datos).json()
            conectar = self.normal.post('/whatsapp/meta/manual/conectar/', datos).json()
            graph.assert_not_called()
            self.assertIn(json.dumps(aviso)[1:-1], popup)
            self.assertNotIn('meta_oauth_state', self.normal.session)
            self.assertEqual((validar, conectar), ({'ok': False, 'error': aviso}, {'ok': False, 'error': aviso}))
            self.assertEqual(self.superusuario.post('/whatsapp/meta/manual/conectar/', datos).json()['error'], 'Meta: no')
        with mock.patch('whatsapp.meta_oauth_view._creds_listas', return_value=True), \
                mock.patch('whatsapp.meta_oauth_view._creds_meta', return_value=('app-prueba', 'secreto')), \
                mock.patch('whatsapp.common_meta.get_meta_config_id', return_value='config-prueba'):
            respuesta = self.superusuario.get('/whatsapp/meta/oauth/start/')
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('meta_oauth_state', self.superusuario.session)

    def test_whatsapp_qr_no_crea_la_sesion(self):
        from whatsapp.models import SesionWhatsApp
        respuesta = self.normal.post('/whatsapp/sesiones/', {'action': 'baileys_start', 'acepta_riesgo_qr': '1'}).json()
        self.assertEqual(respuesta, {'error': True, 'message': 'WhatsApp QR (Baileys) no está activa en la plataforma.'})
        self.assertFalse(SesionWhatsApp.objects.filter(proveedor='baileys').exists())
        respuesta = self.superusuario.post('/whatsapp/sesiones/', {'action': 'baileys_start'}).json()
        self.assertIn('acepta el aviso de riesgo', respuesta['message'])

    def test_facebook_e_instagram_ni_detectan_ni_guardan(self):
        for app, nombre in (('facebook', 'Facebook'), ('instagram', 'Instagram')):
            with self.subTest(red=app), \
                    mock.patch(f'{app}.view_cuentas.guardar_cuenta', return_value={'success': False, 'error': 'x'}) as guardar, \
                    mock.patch(f'{app}.view_cuentas.autodetectar_desde_token') as detectar:
                for accion in ('autodetectar', 'add'):
                    respuesta = self.normal.post(f'/whatsapp/sesiones/{app}/', {'action': accion, 'access_token': 'token'}).json()
                    self.assertEqual(respuesta, {'error': True, 'message': f'{nombre} no está activa en la plataforma.'})
                guardar.assert_not_called()
                detectar.assert_not_called()
                self.assertEqual(self.superusuario.post(f'/whatsapp/sesiones/{app}/', {'action': 'add'}).json()['message'], 'x')
                guardar.assert_called_once()


class MenuActivoAzulTest(SimpleTestCase):
    """La opción activa del menú lateral (texto, ícono, barrita y fondo de la sección abierta) va en el azul de los
    botones primarios y no en celeste, con contraste de 4,5:1 o más en modo claro y oscuro. La hoja va antes de la del
    tema de la organización, que sigue mandando si la organización eligió sus colores."""

    def leer(self, ruta):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, ruta), encoding='utf-8') as archivo:
            return archivo.read()

    def test_base_carga_la_hoja_antes_del_tema(self):
        base = self.leer('templates/base.html')
        hojas = re.findall(r'href="(/static/css/core/componentes\.css[^"]*|/static/css/core/menu_lateral\.css[^"]*|'
                           r'\{\{ tema_css_url \}\})"', base)
        self.assertEqual(hojas, ['/static/css/core/componentes.css?v1.3', '/static/css/core/menu_lateral.css?v1.2',
                                 '{{ tema_css_url }}'])

    def test_azul_y_contraste_en_claro_y_oscuro(self):
        from core.tema_organizacion import contraste
        hoja = self.leer('static/css/core/menu_lateral.css')
        self.assertNotIn('00cdff', hoja.lower())
        claro, oscuro = re.findall(r'--fc-menu-activo: ([^;]+);\s+--fc-menu-activo-fondo: (#[0-9a-f]{6});', hoja)
        self.assertEqual(claro[0], 'var(--fc-btn-primario, #2563eb)')
        primario = re.search(r'--fc-btn-primario: (#[0-9a-f]{6});', self.leer('static/css/core/componentes.css')).group(1)
        for texto, fondo in ((primario, claro[1]), (primario, '#ffffff'), (oscuro[0], oscuro[1]), (oscuro[0], '#202221')):
            self.assertGreaterEqual(contraste(texto, fondo), 4.5, (texto, fondo))


class ChequeosDelSistemaTest(SimpleTestCase):
    def test_django_no_reporta_errores(self):
        from django.core.checks import ERROR, run_checks
        self.assertEqual([mensaje.id for mensaje in run_checks() if mensaje.level >= ERROR], [])
