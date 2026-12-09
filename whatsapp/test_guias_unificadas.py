"""Guías de uso unificadas: una entrada del menú sin subtítulo de red, una pantalla con una pestaña por guía según los
permisos del rol, las URL de siempre y "Secuencias" fuera del menú.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_guias_unificadas
"""
import os
import re
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import Client, SimpleTestCase, TestCase  # noqa: E402

from seguridad import etapas, migas, perfiles  # noqa: E402
from seguridad.perfiles import ADMINISTRATIVO, CLIENTE  # noqa: E402
from whatsapp import view_centro  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLAVES = ['whatsapp', 'instagram', 'facebook', 'tiktok', 'crm']
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def leer(relativa):
    with open(os.path.join(RAIZ, relativa), encoding='utf-8') as archivo:
        return archivo.read()


def _semilla():
    from seguridad.management.commands.seed_modulos import SECCIONES
    return SECCIONES


def _seccion(nombre):
    seccion = next(s for s in _semilla() if s['nombre'] == nombre)
    return [SimpleNamespace(id=pk, url=url, nombre=nombre_, orden=orden)
            for pk, (url, nombre_, orden) in enumerate(sorted(seccion['modulos'], key=lambda m: m[2]), start=1)]


def _pintadas(modulos, agrupar, visibles=None, ruta=None):
    return [(m.nombre_menu, m.url, (m.red_menu or {}).get('nombre'), m.activo_menu)
            for m in etapas.presentar_entradas_menu(modulos, agrupar, visibles, ruta)
            if visibles is None or m.id in visibles]


class ReglasDelMenuTest(SimpleTestCase):
    def test_las_pestanas_son_las_guias_del_menu_en_el_mismo_orden(self):
        self.assertEqual([url for _clave, _nombre, url, _icono in view_centro.PESTANAS], list(etapas.GUIAS_USO))
        self.assertEqual([clave for clave, _nombre, _url, _icono in view_centro.PESTANAS], CLAVES)
        self.assertEqual(set(view_centro.GUIAS_CANAL), set(CLAVES))
        self.assertEqual(set(etapas.RENOMBRES_GUIAS), set(etapas.GUIAS_USO))

    def test_las_guias_no_son_de_ninguna_red_y_van_en_conexiones(self):
        for url in etapas.GUIAS_USO:
            self.assertIsNone(etapas.red_de_url(url), url)
            self.assertTrue(etapas.entrada_visible(url, set()), url)
            self.assertEqual(etapas.seccion_de_url(url), etapas.PLANIFICADOR, url)
        self.assertEqual(etapas.red_de_url('/whatsapp/plantillas/'), 'whatsapp')
        self.assertEqual(etapas.red_de_url('/instagram/comentarios/'), 'instagram')

    def test_perfil_normal_una_entrada_sin_subtitulo_de_red(self):
        self.assertEqual(_pintadas(_seccion(etapas.PLANIFICADOR), True),
                         [('Planificación de contenido', '/publicaciones/planificador/', None, False),
                          ('Conexión de redes sociales', '/whatsapp/sesiones/', None, False), ('Guías de uso', '/whatsapp/centro/', None, False)])

    def test_perfil_administrador_la_misma_entrada_y_fuera_de_su_menu_de_administracion(self):
        self.assertEqual(_pintadas(_seccion(etapas.PLANIFICADOR), False),
                         [('Planificación de contenido', '/publicaciones/planificador/', None, False),
                          ('Conexión de redes sociales', '/whatsapp/sesiones/', None, False), ('Guías de uso', '/whatsapp/centro/', None, False)])
        pk = iter(range(1, 1000))
        secciones = [SimpleNamespace(nombre=s['nombre'], icono=s['icono'], modulos=[
            SimpleNamespace(id=next(pk), url=url, nombre=nombre, orden=orden) for url, nombre, orden in s['modulos']])
            for s in _semilla() if s.get('perfil') == perfiles.ADMINISTRATIVO]
        administracion = etapas.armar_secciones_administrativas(secciones)
        self.assertTrue(administracion)
        urls = {m.url for s in administracion for m in s.modulos_activos}
        self.assertFalse(urls & set(etapas.GUIAS_USO))
        self.assertNotIn('/whatsapp/secuencias/', urls)

    def test_sin_la_guia_de_whatsapp_la_entrada_es_la_primera_que_el_rol_ve(self):
        modulos = _seccion(etapas.PLANIFICADOR)
        ids = {m.url: m.id for m in modulos}
        visibles = [ids['/tiktok/centro/'], ids['/instagram/centro/'], ids['/crm/centro/']]
        self.assertEqual(_pintadas(modulos, True, visibles), [('Guías de uso', '/instagram/centro/', None, False)])
        entrada = next(m for m in etapas.presentar_entradas_menu(_seccion(etapas.PLANIFICADOR), True, visibles)
                       if m.url == '/instagram/centro/')
        self.assertEqual(entrada.buscar_menu, 'Guías de uso Guía de Instagram Guía de TikTok')
        self.assertEqual(_pintadas(_seccion(etapas.PLANIFICADOR), True, [ids['/crm/centro/']]), [])
        self.assertEqual(_pintadas(_seccion(etapas.PLANIFICADOR), True, [ids['/whatsapp/sesiones/']]),
                         [('Conexión de redes sociales', '/whatsapp/sesiones/', None, False)])

    def test_la_entrada_queda_marcada_en_las_cinco_guias(self):
        for ruta in etapas.GUIAS_USO:
            activas = [nombre for nombre, _url, _red, activa in _pintadas(_seccion(etapas.PLANIFICADOR), True, None, ruta) if activa]
            self.assertEqual(activas, ['Guías de uso'], ruta)
        ids = {m.url: m.id for m in _seccion(etapas.PLANIFICADOR)}
        solo_tiktok = _pintadas(_seccion(etapas.PLANIFICADOR), True, [ids['/tiktok/centro/']], '/crm/centro/')
        self.assertEqual(solo_tiktok, [('Guías de uso', '/tiktok/centro/', None, True)])
        asistente = _pintadas(_seccion(etapas.ASISTENTE_IA), True, None, '/crm/centro/')
        self.assertFalse(any(activa for _n, _u, _r, activa in asistente))
        self.assertNotIn('Guías de uso', [nombre for nombre, _u, _r, _a in asistente])

    def test_conectar_redes_sigue_primero_aunque_la_guia_venga_antes(self):
        modulos = [SimpleNamespace(id=1, url='/whatsapp/centro/', nombre='Guía de WhatsApp'),
                   SimpleNamespace(id=2, url='/whatsapp/sesiones/', nombre='Cuentas · WhatsApp')]
        self.assertEqual([m.nombre_menu for m in etapas.presentar_entradas_menu(modulos, True)], ['Conexión de redes sociales', 'Guías de uso'])
        # La Planificación de contenido va antes que la conexión de redes (decisión del dueño, 2026-12-05).
        modulos.append(SimpleNamespace(id=3, url='/publicaciones/planificador/', nombre='Planificador'))
        self.assertEqual([m.nombre_menu for m in etapas.presentar_entradas_menu(modulos, True)],
                         ['Planificación de contenido', 'Conexión de redes sociales', 'Guías de uso'])

    def test_el_titulo_lo_pone_la_vista_y_las_guias_no_van_en_nombres_menu(self):
        self.assertEqual(view_centro.TITULO, 'Guías de uso')
        self.assertEqual(etapas.NOMBRE_GUIAS_USO, view_centro.TITULO)
        self.assertEqual(etapas.NOMBRES_MENU['/whatsapp/sesiones/'], 'Conexión de redes sociales')
        for url in etapas.GUIAS_USO:
            self.assertNotIn(url, etapas.NOMBRES_MENU, url)

    def test_la_semilla_lleva_las_cinco_guias_en_conexiones_con_sus_nombres(self):
        conexiones = {url: nombre for url, nombre, _orden in next(
            s for s in _semilla() if s['nombre'] == etapas.PLANIFICADOR)['modulos']}
        for url, nombre in etapas.RENOMBRES_GUIAS.items():
            self.assertEqual(conexiones.get(url), nombre, url)


class SecuenciasFueraDelMenuTest(SimpleTestCase):
    def test_no_se_pinta_en_ningun_perfil_y_conserva_seccion_permiso_y_miga(self):
        self.assertIn('/whatsapp/secuencias/', etapas.ENTRADAS_OCULTAS)
        for agrupar in (True, False):
            self.assertNotIn('/whatsapp/secuencias/', [url for _n, url, _r, _a in _pintadas(_seccion(etapas.CAMPANAS), agrupar)])
        self.assertEqual(etapas.seccion_de_url('/whatsapp/secuencias/'), etapas.CAMPANAS)
        self.assertIn('/whatsapp/secuencias/', [m.url for m in _seccion(etapas.CAMPANAS)])
        textos = [m['texto'] for m in migas.construir('/whatsapp/secuencias/', [{'url': '/whatsapp/secuencias/', 'nombre': 'Secuencias'}],
                                                      etapas.CAMPANAS, 'Secuencias')]
        self.assertEqual(textos, ['Inicio', 'Campañas', 'Secuencias'])
        self.assertNotIn('ENTRADAS_OCULTAS', leer('core/funciones.py'))

    def test_campanas_queda_coherente_con_el_subtitulo_de_whatsapp(self):
        self.assertEqual([(nombre, red) for nombre, _url, red, _a in _pintadas(_seccion(etapas.CAMPANAS), True)],
                         [('Campañas masivas', None), ('Enlaces a WhatsApp', None), ('Plantillas de WhatsApp', None)])
        self.assertEqual([nombre for nombre, _url, _red, _a in _pintadas(_seccion(etapas.CAMPANAS), False)],
                         ['Campañas masivas', 'Enlaces a WhatsApp', 'Plantillas de WhatsApp'])

    def test_en_secuencias_no_se_marca_otra_entrada(self):
        self.assertEqual([n for n, _u, _r, activa in _pintadas(_seccion(etapas.CAMPANAS), True, None, '/whatsapp/secuencias/') if activa], [])


class TextosYEstiloTest(SimpleTestCase):
    def _textos(self):
        for guia in view_centro.GUIAS_CANAL.values():
            yield guia['titulo']
            yield guia['descripcion']
            for fase in guia['fases']:
                yield fase['titulo']
                yield fase['descripcion']
                for modulo in fase['modulos']:
                    yield modulo['nombre']
                    yield modulo['para_que']
                    yield modulo['cuando']

    def test_las_guias_dicen_red_y_cuenta(self):
        for texto in self._textos():
            self.assertNotRegex(texto, r'(?i)\bsesi[oó]n(es)?\b|\bcanal(es)?\b|multicanal', texto)
        nombres = [m['nombre'] for g in view_centro.GUIAS_CANAL.values() for f in g['fases'] for m in f['modulos']]
        for nombre in ('Cuentas de WhatsApp', 'Cuentas de Instagram', 'Cuentas de Facebook', 'Cuentas de TikTok'):
            self.assertIn(nombre, nombres)
        self.assertIn('Los mensajes directos se activan cuando TikTok apruebe', leer('whatsapp/view_centro.py'))
        tiktok = [m['url'] for f in view_centro.GUIAS_CANAL['tiktok']['fases'] for m in f['modulos']]
        self.assertIn('/publicaciones/planificador/', tiktok)
        self.assertIn('/publicaciones/tiktok/videos/', tiktok)

    def test_no_cambian_las_url_de_los_modulos_de_las_guias(self):
        urls = {m['nombre']: m['url'] for g in view_centro.GUIAS_CANAL.values() for f in g['fases'] for m in f['modulos']}
        self.assertEqual(urls['Cuentas de WhatsApp'], '/whatsapp/sesiones/')
        for nombre, red in (('Instagram', 'instagram'), ('Facebook', 'facebook'), ('TikTok', 'tiktok')):
            self.assertEqual(urls[f'Cuentas de {nombre}'], f'/whatsapp/sesiones/?red={red}')
        self.assertEqual(urls['Secuencias'], '/whatsapp/secuencias/')

    def test_los_niveles_tienen_su_insignia(self):
        niveles = {m['nivel'] for g in view_centro.GUIAS_CANAL.values() for f in g['fases'] for m in f['modulos']}
        self.assertEqual(niveles, {'esencial', 'recomendado', 'avanzado'})
        estilos = leer('static/css/whatsapp/centro.css')
        for nivel in niveles:
            self.assertIn(f'.centro-nivel-{nivel} {{', estilos)

    def test_plantilla_y_estilos_sin_celeste_ni_botones_de_borde(self):
        plantilla = leer('whatsapp/templates/whatsapp/centro/centro.html')
        estilos = leer('static/css/whatsapp/centro.css')
        for prohibido in ('alert-info', 'bg-primary', 'bg-info', 'btn-outline', 'text-primary', 'text-info', '<style', '{% static',
                          '<!--', '{#'):
            self.assertNotIn(prohibido, plantilla, prohibido)
        for prohibido in ('#00cdff', '--bs-primary', '--bs-info', '--fc-marca', '--fc-accion', '#0d6efd', '/*'):
            self.assertNotIn(prohibido, estilos.lower(), prohibido)
        self.assertIn('/static/css/whatsapp/centro.css?v1.3', plantilla)
        self.assertIn('/static/js/whatsapp/centro.js?v1.0', plantilla)
        self.assertIn('<a href="{{ m.url }}" class="btn btn-primary">', plantilla)
        self.assertNotIn('btn-sm', plantilla)
        self.assertIn('¿Cómo usar esta guía?', plantilla)
        self.assertNotIn('//', leer('static/js/whatsapp/centro.js'))

    def test_en_celular_las_pestanas_se_parten_en_filas_sin_tira_deslizable(self):
        estilos = leer('static/css/whatsapp/centro.css')
        for prohibido in ('overflow', 'flex-wrap: nowrap', 'max-content'):
            self.assertNotIn(prohibido, estilos, prohibido)
        celular = estilos[estilos.index('@media (max-width: 575.98px)'):]
        self.assertIn('padding-right: 10px;', celular)
        self.assertIn('padding-left: 10px;', celular)
        self.assertIn('min-height: 44px;', estilos[estilos.index('@media (max-width: 991.98px)'):])

    def test_los_textos_sobre_el_lienzo_cambian_con_el_tema_oscuro(self):
        estilos = leer('static/css/whatsapp/centro.css')
        oscuro = estilos[estilos.index('[data-bs-theme=dark] .centro-guias {'):]
        oscuro = oscuro[:oscuro.index('}')]
        self.assertIn('--centro-texto: var(--bs-body-color);', oscuro)
        self.assertIn('--centro-texto-suave: var(--bs-secondary-color);', oscuro)
        self.assertIn('--centro-texto-suave: var(--fc-texto-suave, #4f566e);', estilos)
        for regla in ('.centro-pestanas .nav-link {', '.centro-header > i {', '.centro-resumen {', '.centro-fase-desc {',
                      '.centro-cuando {'):
            cuerpo = estilos[estilos.index(regla):]
            self.assertIn('color: var(--centro-texto-suave);', cuerpo[:cuerpo.index('}')], regla)
        self.assertIn('class="container-fluid p-0 centro-guias"', leer('whatsapp/templates/whatsapp/centro/centro.html'))

    def test_el_proyecto_pasa_las_comprobaciones_de_django(self):
        from django.core.checks import ERROR, run_checks
        self.assertEqual([e for e in run_checks() if e.level >= ERROR], [])


def _cliente_http(usuario, perfil):
    cliente = Client()
    cliente.force_login(usuario)
    sesion = cliente.session
    sesion[perfiles.CLAVE_SESION] = perfil
    sesion.save()
    return cliente


@mock.patch('seguridad.view_perfil_activo.log')
class PantallaGuiasTest(TestCase):
    """La pantalla de verdad: `secure_module`, `addData`, el menú de `base.html` y las pestañas por rol."""

    PERMISOS_MARCA = ('/whatsapp/sesiones/', '/instagram/centro/', '/crm/centro/', '/whatsapp/campanas/', '/whatsapp/secuencias/')

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from autenticacion.models import PerfilAdministrativo, Usuario
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        cls.jefe = Usuario.objects.create(username='jefe_guias', first_name='Jefe', is_superuser=True, is_staff=True)
        cls.marca = Usuario.objects.create(username='marca_guias', first_name='Marca', is_staff=True)
        cls.modulos = {}
        for seccion in _semilla():
            grupo = ModuloGrupo.objects.create(nombre=seccion['nombre'], icono=seccion['icono'], prioridad=seccion['prioridad'])
            for url, nombre, orden in seccion['modulos']:
                cls.modulos[url] = Modulo.objects.create(url=url, nombre=nombre, orden=orden)
                grupo.modulos.add(cls.modulos[url])
        administradores = Group.objects.create(name=perfiles.GRUPO_ADMINISTRACION)
        GroupModulo.objects.get_or_create(group=administradores)[0].modulos.add(*cls.modulos.values())
        cls.jefe.groups.add(administradores)
        PerfilAdministrativo.objects.get_or_create(usuario=cls.jefe)
        PerfilAdministrativo.objects.get_or_create(usuario=cls.marca)
        rol = Group.objects.create(name='Marca de prueba')
        GroupModulo.objects.get_or_create(group=rol)[0].modulos.add(*(cls.modulos[url] for url in cls.PERMISOS_MARCA))
        cls.marca.groups.add(rol)

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def pestanas(self, html):
        return re.findall(r'id="guia-pestana-(\w+)"', html)

    def activa(self, html):
        return re.findall(r'class="nav-link fw-medium text-nowrap active" id="guia-pestana-(\w+)"', html)

    def menu(self, html, seccion):
        if f'id="sidebar{seccion}"' not in html:
            return None
        bloque = html[html.index(f'id="sidebar{seccion}"'):]
        bloque = bloque[:bloque.index('</ul>')]
        return bloque

    def test_las_url_de_siempre_abren_su_pestana_con_las_cinco_guias(self, _log):
        cliente = _cliente_http(self.jefe, CLIENTE)
        for clave, _nombre, url, _icono in view_centro.PESTANAS:
            with self.subTest(url=url):
                respuesta = cliente.get(url)
                self.assertEqual(respuesta.status_code, 200)
                html = respuesta.content.decode()
                self.assertEqual(self.pestanas(html), CLAVES)
                self.assertEqual(self.activa(html), [clave])
                self.assertIn(f'<section class="tab-pane fade show active" id="guia-panel-{clave}"', html)
                self.assertEqual(html.count('tab-pane fade show active'), 1)
                self.assertIn('<title>Guías de uso |', html)
                self.assertNotIn('Otras guías', html)
                self.assertNotIn('alert-info', html[html.index('id="guias"'):html.index('centro.js')])
                self.assertEqual(respuesta.context['titulo'], 'Guías de uso')
                self.assertEqual([m['texto'] for m in respuesta.context['migas']], ['Inicio', 'Planificador', 'Guías de uso'])
                self.assertEqual(respuesta.context['group'], etapas.PLANIFICADOR)

    def test_perfil_normal_el_menu_tiene_una_entrada_marcada_y_sin_subtitulo(self, _log):
        cliente = _cliente_http(self.jefe, CLIENTE)
        for url in ('/whatsapp/centro/', '/tiktok/centro/', '/crm/centro/'):
            with self.subTest(url=url):
                html = cliente.get(url).content.decode()
                conexiones = self.menu(html, 'Planificador')
                self.assertEqual(re.findall(r'>([^<>]+)</a>', conexiones), ['Planificación de contenido', 'Conexión de redes sociales', 'Guías de uso'])
                self.assertNotIn('data-red-titulo=', conexiones)
                self.assertRegex(conexiones, r'<a class="nav-link active"\s+href="/whatsapp/centro/\?[^"]*">Guías de uso</a>')
                self.assertEqual(conexiones.count('nav-link active'), 1)
                asistente = self.menu(html, 'AsistenteIA')
                self.assertNotIn('Guías de uso', asistente)
                self.assertNotIn('nav-link active', asistente)
                self.assertNotIn('>Secuencias</a>', html)

    def test_sin_redes_conectadas_la_entrada_sigue_en_el_menu(self, _log):
        html = _cliente_http(self.jefe, CLIENTE).get('/whatsapp/centro/').content.decode()
        self.assertIn('>Guías de uso</a>', self.menu(html, 'Planificador'))
        # El menú depende solo del rol (2026-12-09): sin redes también sale la Planificación de contenido.
        self.assertIn('/publicaciones/planificador/', self.menu(html, 'Planificador'))

    def test_perfil_administrador_su_menu_no_lleva_guias_ni_secuencias(self, _log):
        from django.contrib.sessions.backends.db import SessionStore
        from django.test import RequestFactory
        from core.funciones import addData
        peticion = RequestFactory().get('/seguridad/configuracion/')
        peticion.user = self.jefe
        peticion.session = SessionStore()
        peticion.session[perfiles.CLAVE_SESION] = ADMINISTRATIVO
        peticion.session.create()
        data = {}
        addData(peticion, data)
        self.assertTrue(data['menu_administrativo'])
        urls = {m.url for g in data['grupos'] for m in g.modulos_activos}
        self.assertFalse(urls & set(etapas.GUIAS_USO))
        self.assertNotIn('/whatsapp/secuencias/', urls)
        self.assertNotIn(etapas.PLANIFICADOR, [g.nombre for g in data['grupos']])
        permitidos = set(data['modulos_permitidos_id'])
        for url in (*etapas.GUIAS_USO, '/whatsapp/secuencias/'):
            self.assertIn(self.modulos[url].id, permitidos, url)

    def test_el_rol_solo_ve_las_pestanas_de_las_guias_que_puede_abrir(self, _log):
        cliente = _cliente_http(self.marca, CLIENTE)
        for url, clave in (('/instagram/centro/', 'instagram'), ('/crm/centro/', 'crm')):
            with self.subTest(url=url):
                respuesta = cliente.get(url)
                self.assertEqual(respuesta.status_code, 200)
                html = respuesta.content.decode()
                self.assertEqual(self.pestanas(html), ['instagram', 'crm'])
                self.assertEqual(self.activa(html), [clave])
                for ajena in ('whatsapp', 'facebook', 'tiktok'):
                    self.assertNotIn(f'guia-panel-{ajena}', html)
                self.assertNotIn('Guía de TikTok', html)
                conexiones = self.menu(html, 'Planificador')
                self.assertEqual(re.findall(r'>([^<>]+)</a>', conexiones), ['Conexión de redes sociales', 'Guías de uso'])
                self.assertRegex(conexiones, r'<a class="nav-link active"\s+href="/instagram/centro/\?[^"]*">Guías de uso</a>')

    def test_el_rol_no_abre_las_guias_que_no_tiene(self, _log):
        cliente = _cliente_http(self.marca, CLIENTE)
        for url in ('/whatsapp/centro/', '/facebook/centro/', '/tiktok/centro/'):
            with self.subTest(url=url):
                respuesta = cliente.get(url)
                self.assertEqual(respuesta.status_code, 403)
                self.assertNotIn(b'id="guias"', respuesta.content)
                self.assertNotIn(b'guia-panel-', respuesta.content)

    def test_el_aviso_403_conserva_su_titulo(self, _log):
        cliente = _cliente_http(self.marca, CLIENTE)
        for url in ('/whatsapp/centro/', '/facebook/centro/', '/tiktok/centro/'):
            with self.subTest(url=url):
                respuesta = cliente.get(url)
                self.assertEqual(respuesta.status_code, 403)
                self.assertTemplateUsed(respuesta, 'seguridad/sin_seccion.html')
                self.assertEqual(respuesta.context['titulo'], 'Sección fuera de tu perfil')
                html = respuesta.content.decode()
                self.assertIn('<title>Sección fuera de tu perfil |', html)
                self.assertNotIn('<title>Guías de uso', html)
                self.assertIn('Esta sección no está en tu perfil', html)
                self.assertNotIn('Guías de uso', [m['texto'] for m in respuesta.context['migas']])
        sin_guias = self._usuario_con('sin_guias', 'Solo campañas', ['/whatsapp/campanas/'])
        respuesta = _cliente_http(sin_guias, CLIENTE).get('/crm/centro/')
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(respuesta.context['titulo'], 'Sección fuera de tu perfil')

    def _usuario_con(self, usuario, rol, urls):
        from django.contrib.auth.models import Group
        from autenticacion.models import PerfilAdministrativo, Usuario
        from seguridad.models import GroupModulo
        nuevo = Usuario.objects.create(username=usuario, is_staff=True)
        PerfilAdministrativo.objects.get_or_create(usuario=nuevo)
        grupo = Group.objects.create(name=rol)
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(*(self.modulos[url] for url in urls))
        nuevo.groups.add(grupo)
        return nuevo

    def test_con_una_sola_guia_no_hay_pestanas(self, _log):
        sola = self._usuario_con('sola_guias', 'Solo TikTok', ['/tiktok/centro/'])
        respuesta = _cliente_http(sola, CLIENTE).get('/tiktok/centro/')
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertEqual(self.pestanas(html), [])
        self.assertNotIn('role="tablist"', html)
        self.assertIn('<section class="tab-pane fade show active" id="guia-panel-tiktok">', html)
        self.assertIn('Cuentas de TikTok', html)
        self.assertRegex(self.menu(html, 'Planificador'), r'<a class="nav-link active"\s+href="/tiktok/centro/\?[^"]*">Guías de uso</a>')

    def test_secuencias_sigue_abriendo_con_su_permiso_y_su_miga(self, _log):
        respuesta = _cliente_http(self.marca, CLIENTE).get('/whatsapp/secuencias/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual([m['texto'] for m in respuesta.context['migas']], ['Inicio', 'Campañas', 'Secuencias'])
        self.assertNotIn('>Secuencias</a>', self.menu(respuesta.content.decode(), 'Campañas'))
