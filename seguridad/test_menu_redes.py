"""Tests del menú del perfil normal (seguridad/etapas.py, perfiles.modulos_del_menu y el menú de
templates/base.html). Desde el 2026-12-09 el menú depende solo del rol: no se oculta nada por las redes conectadas. No tocan la base de datos (SimpleTestCase): todo son objetos en memoria y mocks.
"""
import re
from unittest import mock

import django

django.setup()

from django.test import SimpleTestCase, override_settings  # noqa: E402

from seguridad import perfiles  # noqa: E402
from seguridad.perfiles import ADMINISTRATIVO, CLIENTE  # noqa: E402

RUTAS = ('/seguridad/configuracion/', '/area-geografica/', '/whatsapp/tarifas/')


class UsuarioFalso:
    def __init__(self, pk=7):
        self.pk = self.id = pk
        self.is_superuser = False
        self.is_active = True
        self.is_authenticated = True
        self.is_staff = True


def _sesiones_del_equipo(proveedores):
    """Mocks de `redes_visibles`: la consulta de proveedores sobre `sesiones_del_usuario`."""
    consulta = mock.MagicMock()
    consulta.filter.return_value.values_list.return_value.distinct.return_value = proveedores
    return (mock.patch('whatsapp.permisos_sesion.sesiones_del_usuario', return_value='subconsulta'),
            mock.patch('whatsapp.models.SesionWhatsApp.objects', consulta), consulta)


class MenuPorRedesTest(SimpleTestCase):
    """Perfil normal: el menú muestra todo lo que el rol da (menos lo administrativo), con o sin redes conectadas."""

    MODULOS = [
        (1, '/whatsapp/conversaciones/'), (2, '/instagram/comentarios/'), (3, '/facebook/publicaciones/'),
        (4, '/tiktok/contactos/'), (5, '/whatsapp/sesiones/'), (6, '/crm/pipeline/'),
        (7, '/seguridad/configuracion/'), (8, '/whatsapp/etiquetas/'), (9, '/conversaciones/'),
    ]
    MULTIRED = [(10, '/conversaciones/'), (11, '/comentarios/'), (12, '/publicaciones/'), (13, '/crm/pipeline/')]

    def _menu(self, perfil, modulos=None):
        modulos = modulos or self.MODULOS
        consulta = mock.MagicMock()
        consulta.filter.return_value.values_list.return_value = modulos
        with mock.patch('seguridad.perfiles.rutas_administrativas', return_value=RUTAS), \
                mock.patch('seguridad.models.Modulo.objects', consulta):
            return perfiles.modulos_del_menu(perfil, [pk for pk, _url in modulos]), consulta

    def test_cliente_sin_redes_ve_todo_lo_que_su_rol_da(self):
        # Antes (menú por redes) quedaba [5, 6, 8, 9]: ahora ve también lo de cada red y lo multirred.
        permitidos, del_menu = self._menu(CLIENTE)[0]
        self.assertEqual(del_menu, [1, 2, 3, 4, 5, 6, 8, 9])
        self.assertEqual(permitidos, del_menu)
        self.assertNotIn(7, del_menu)  # /seguridad/configuracion/ es administrativa

    def test_multirred_se_ven_sin_ninguna_red(self):
        todos = [pk for pk, _url in self.MULTIRED]
        self.assertEqual(self._menu(CLIENTE, self.MULTIRED)[0], (todos, todos))

    def test_administrador_ve_todo(self):
        ids = [pk for pk, _url in self.MODULOS]
        self.assertEqual(self._menu(ADMINISTRATIVO)[0], (ids, ids))

    def test_modulos_visibles_es_el_menu(self):
        with mock.patch('seguridad.perfiles.modulos_del_menu', return_value=([1, 2], [1])):
            self.assertEqual(perfiles.modulos_visibles(CLIENTE, [1, 2]), [1])

    def test_entrada_visible(self):
        from seguridad.etapas import entrada_visible
        casos = (
            ('/comentarios/', set(), False), ('/comentarios/', {'whatsapp'}, False),
            ('/comentarios/', {'tiktok'}, True), ('/comentarios/', {'facebook'}, True),
            ('/comentarios/', {'instagram'}, True), ('/publicaciones/', {'tiktok'}, True),
            ('/publicaciones/', {'whatsapp'}, False), ('/Publicaciones/', {'instagram'}, True),
            ('/publicaciones/', {'facebook'}, True), ('/conversaciones/', set(), True),
            ('/instagram/publicaciones/', {'facebook'}, False), ('/whatsapp/sesiones/', set(), True),
            ('/crm/pipeline/', set(), True), (None, set(), True),
        )
        for url, redes, esperado in casos:
            self.assertIs(entrada_visible(url, redes), esperado, (url, redes))

    def test_las_consultas_no_crecen_con_los_modulos(self):
        urls = [url for _pk, url in self.MODULOS + self.MULTIRED]
        for cantidad in (9, 900):
            modulos = [(pk, urls[pk % len(urls)]) for pk in range(1, cantidad + 1)]
            _listas, consulta = self._menu(CLIENTE, modulos)
            self.assertEqual(consulta.filter.call_count, 1, cantidad)

    def test_redes_salen_de_las_cuentas_del_equipo_incluidas_las_pausadas(self):
        from seguridad import etapas
        casos = ((['baileys'], {'whatsapp'}), (['meta', 'instagram'], {'whatsapp', 'instagram'}),
                 (['messenger'], {'facebook'}), (['tiktok'], {'tiktok'}), ([], set()))
        for proveedores, esperado in casos:
            parche_equipo, parche_sesiones, sesiones = _sesiones_del_equipo(proveedores)
            with parche_equipo as equipo, parche_sesiones:
                self.assertEqual(etapas.redes_visibles(UsuarioFalso()), esperado, proveedores)
            equipo.assert_called_once()
            sesiones.filter.assert_called_once_with(pk__in='subconsulta')

    def test_mapa_de_redes(self):
        from seguridad.etapas import red_de_url
        casos = {
            '/instagram/publicaciones/': 'instagram', '/facebook/comentarios/': 'facebook',
            '/tiktok/sesiones/': 'tiktok', '/whatsapp/conversaciones/': 'whatsapp',
            '/whatsapp/conversaciones-finalizadas/': 'whatsapp', '/whatsapp/contacto/': 'whatsapp',
            '/whatsapp/plantillas/': 'whatsapp', '/whatsapp/secuencias/': 'whatsapp', '/whatsapp/enlaces/': 'whatsapp',
            '/whatsapp/sesiones/': None, '/whatsapp/etiquetas/': None, '/whatsapp/segmentos/': None,
            '/whatsapp/campanas/': None, '/whatsapp/analytics/': None, '/whatsapp/horarios/': None,
            '/whatsapp/centro/': None, '/instagram/centro/': None, '/facebook/centro/': None, '/tiktok/centro/': None,
            '/crm/centro/': None,
            '/crm/pipeline/': None, '/agenda/citas/': None, '/conversaciones/': None, '/comentarios/': None,
            '/publicaciones/': None,
            '/conversaciones/whatsapp/cerradas/': None,
        }
        for url, red in casos.items():
            self.assertEqual(red_de_url(url), red, url)

    def test_nombre_sin_red(self):
        from seguridad.etapas import _nombre_sin_red
        casos = {
            ('Sesiones · Instagram', 'Instagram'): 'Sesiones',
            ('Reglas de comentarios Facebook', 'Facebook'): 'Reglas de comentarios',
            ('Comentarios de Instagram', 'Instagram'): 'Comentarios',
            ('Publicaciones en Facebook', 'Facebook'): 'Publicaciones',
            ('Respuestas para TikTok', 'TikTok'): 'Respuestas',
            ('Publicaciones', 'Instagram'): 'Publicaciones',
            ('Instagram', 'Instagram'): 'Instagram',
        }
        for (nombre, red), esperado in casos.items():
            self.assertEqual(_nombre_sin_red(nombre, red), esperado, nombre)

    def test_presentacion_agrupa_por_red_y_conectar_redes_primero(self):
        from types import SimpleNamespace
        from seguridad.etapas import presentar_entradas_menu
        modulos = [
            SimpleNamespace(id=1, url='/instagram/sesiones/', nombre='Sesiones · Instagram'),
            SimpleNamespace(id=4, url='/crm/pipeline/', nombre='Pipeline de ventas'),
            SimpleNamespace(id=3, url='/whatsapp/conversaciones/', nombre='Conversaciones · WhatsApp'),
            SimpleNamespace(id=2, url='/whatsapp/sesiones/', nombre='Sesiones · WhatsApp'),
            SimpleNamespace(id=5, url='/facebook/reglas-comentarios/', nombre='Reglas de comentarios Facebook'),
        ]
        agrupadas = presentar_entradas_menu(list(modulos), agrupar=True)
        self.assertEqual([m.id for m in agrupadas], [2, 4, 3, 5])
        self.assertEqual([m.nombre_menu for m in agrupadas],
                         ['Conexión de redes sociales', 'Pipeline de ventas', 'Conversaciones', 'Reglas de comentarios'])
        self.assertEqual([m.etiqueta_menu for m in agrupadas],
                         ['Conexión de redes sociales', 'Pipeline de ventas', 'Conversaciones · WhatsApp',
                          'Reglas de comentarios · Facebook'])
        self.assertIn('Sesiones', agrupadas[0].buscar_menu)
        self.assertEqual([(m.red_menu or {}).get('nombre') for m in agrupadas], [None, None, 'WhatsApp', 'Facebook'])
        como_siempre = presentar_entradas_menu(list(modulos), agrupar=False)
        self.assertEqual([m.id for m in como_siempre], [2, 4, 3, 5])
        self.assertEqual([m.nombre_menu for m in como_siempre],
                         ['Conexión de redes sociales', 'Pipeline de ventas', 'Conversaciones · WhatsApp',
                          'Reglas de comentarios Facebook'])
        self.assertEqual([m.red_menu for m in como_siempre], [None, None, None, None])

    def test_sin_subtitulos_de_ajustes_y_plataforma_con_los_suyos(self):
        from types import SimpleNamespace
        from seguridad.etapas import presentar_entradas_menu
        ajustes = [
            SimpleNamespace(id=1, url='/crm/rag/', nombre='Conocimiento RAG'),
            SimpleNamespace(id=2, url='/whatsapp/centro/', nombre='Centro WhatsApp'),
            SimpleNamespace(id=3, url='/instagram/reglas-comentarios/', nombre='Reglas de comentarios Instagram'),
            SimpleNamespace(id=4, url='/whatsapp/sesiones/', nombre='Sesiones · WhatsApp'),
            SimpleNamespace(id=5, url='/tiktok/sesiones/', nombre='Sesiones · TikTok'),
            SimpleNamespace(id=6, url='/instagram/centro/', nombre='Centro Instagram'),
        ]
        como_siempre = presentar_entradas_menu(list(ajustes), agrupar=False)
        self.assertEqual([m.id for m in como_siempre], [4, 1, 2, 3])
        self.assertEqual([m.red_menu for m in como_siempre], [None] * 4)
        self.assertEqual([m.nombre_menu for m in como_siempre],
                         ['Conexión de redes sociales', 'Conocimiento', 'Guías de uso', 'Reglas de comentarios Instagram'])
        agrupadas = presentar_entradas_menu(list(ajustes), agrupar=True)
        self.assertEqual([m.id for m in agrupadas], [4, 1, 2, 3])
        self.assertEqual([(m.red_menu or {}).get('nombre') for m in agrupadas], [None, None, None, 'Instagram'])
        self.assertEqual(agrupadas[-1].nombre_menu, 'Reglas de comentarios')
        plataforma = [
            SimpleNamespace(id=1, url='/area-geografica/pais/', nombre='País'),
            SimpleNamespace(id=2, url='/autenticacion/personas/', nombre='Clientes'),
            SimpleNamespace(id=3, url='/crm/centro-ia/claves/', nombre='Claves y proveedores'),
        ]
        # Sin subtítulos de Plataforma (lote secciones_admin_2): sus secciones son de la base y van en su orden.
        pintadas = presentar_entradas_menu(plataforma, agrupar=False)
        self.assertEqual([m.id for m in pintadas], [1, 2, 3])
        self.assertEqual([m.red_menu for m in pintadas], [None] * 3)

    def test_sin_permiso_para_conectar_redes_se_ven_las_sesiones_de_cada_red(self):
        from types import SimpleNamespace
        from seguridad.etapas import presentar_entradas_menu
        modulos = [SimpleNamespace(id=1, url='/whatsapp/sesiones/', nombre='Sesiones · WhatsApp'),
                   SimpleNamespace(id=2, url='/instagram/sesiones/', nombre='Sesiones · Instagram')]
        self.assertEqual([m.id for m in presentar_entradas_menu(list(modulos), agrupar=False, visibles=[2])], [1, 2])
        self.assertEqual([m.id for m in presentar_entradas_menu(list(modulos), agrupar=False, visibles=[1, 2])], [1])

    def test_sin_conectar_redes_se_ven_las_sesiones_de_cada_red(self):
        from types import SimpleNamespace
        from seguridad.etapas import presentar_entradas_menu
        entradas = presentar_entradas_menu([SimpleNamespace(id=1, url='/tiktok/sesiones/', nombre='Sesiones · TikTok')],
                                           agrupar=False)
        self.assertEqual([(m.id, m.nombre_menu, m.red_menu) for m in entradas], [(1, 'Sesiones · TikTok', None)])
        entradas = presentar_entradas_menu([SimpleNamespace(id=1, url='/tiktok/sesiones/', nombre='Sesiones · TikTok')],
                                           agrupar=True)
        self.assertEqual([(m.id, m.nombre_menu, m.red_menu['nombre']) for m in entradas], [(1, 'Sesiones', 'TikTok')])


# base.html resuelve nombres de URL ({% url %}): se fijan las URL reales del proyecto para no depender del
# entorno de pruebas (fastchatdj/staging_urls.py solo existe en staging).
@override_settings(ROOT_URLCONF='fastchatdj.urls')
class MenuLateralRenderTest(SimpleTestCase):
    """Integración: el fragmento del menú de templates/base.html con y sin agrupar por red."""

    def _menu(self, agrupar, ruta='/instagram/conversaciones/'):
        from types import SimpleNamespace
        from django.template.loader import render_to_string
        modulos = [
            SimpleNamespace(id=1, url='/crm/pipeline/', nombre='Pipeline de ventas'),
            SimpleNamespace(id=2, url='/whatsapp/conversaciones/', nombre='Conversaciones · WhatsApp'),
            SimpleNamespace(id=3, url='/instagram/conversaciones/', nombre='Conversaciones · Instagram'),
            SimpleNamespace(id=4, url='/whatsapp/sesiones/', nombre='Sesiones · WhatsApp'),
        ]
        contexto = {
            'request': SimpleNamespace(user=UsuarioFalso(), path=ruta, get_full_path=lambda: ruta, session={}),
            'grupos': [SimpleNamespace(nombre='Seguimiento', icono='fa fa-comments', modulos_activos=modulos)],
            'modulos_id': [1, 2, 3, 4], 'ruta_val': ruta, 'group': 'Seguimiento', 'fecha_session_expira': 3600,
            'csrf_token': 'prueba',
        }
        if agrupar is not None:
            contexto['agrupar_menu_por_red'] = agrupar
        html = render_to_string('base.html', contexto)
        inicio = html.index('id="sidebarSeguimiento"')
        return html[inicio:html.index('</ul>', inicio)]

    def test_agrupado_con_subtitulos_nombres_completos_y_activo(self):
        menu = self._menu(True)
        self.assertLess(menu.index('Conexión de redes sociales'), menu.index('Pipeline de ventas'))
        self.assertNotIn('data-red-titulo="grupo-', menu)
        self.assertRegex(menu, r'<li class="[^"]*\bmenu-label\b[^"]*" data-red-titulo="whatsapp">')
        self.assertRegex(menu, r'<li class="[^"]*\bmenu-label\b[^"]*" data-red-titulo="instagram">')
        self.assertLess(menu.index('data-red-titulo="whatsapp"'), menu.index('data-red-titulo="instagram"'))
        self.assertIn('aria-label="Conversaciones · Instagram"', menu)
        self.assertIn('data-buscar="Conexión de redes sociales Sesiones · WhatsApp"', menu)
        enlaces = re.findall(r'<a class="([^"]*)"[^>]*>([^<]*)</a>', menu)
        self.assertEqual([texto for clase, texto in enlaces if 'active' in clase.split()], ['Conversaciones'])
        self.assertIn('aria-label="Conversaciones · Instagram">Conversaciones</a>', menu)

    def test_sin_agrupar_sin_subtitulos_y_conectar_redes_primero(self):
        for agrupar in (False, None):
            menu = self._menu(agrupar)
            self.assertNotIn('data-red-titulo=', menu, agrupar)
            self.assertIn('>Conversaciones · Instagram</a>', menu, agrupar)
            self.assertLess(menu.index('Conexión de redes sociales'), menu.index('Pipeline de ventas'), agrupar)
