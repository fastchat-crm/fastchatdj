"""Pruebas de la ruta de migas (seguridad/migas.py) y de su lugar en templates/base.html. Sin base de datos."""
import django

django.setup()

from django.template.loader import render_to_string  # noqa: E402
from django.test import SimpleTestCase  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from seguridad import migas  # noqa: E402
from seguridad.etapas import NOMBRES_MENU  # noqa: E402

MODULOS = [{'url': '/whatsapp/campanas/', 'nombre': 'Campañas'}, {'url': '/seguridad/resumen-plataforma/', 'nombre': 'Resumen de la plataforma'},
           {'url': '/whatsapp/sesiones/', 'nombre': 'Sesiones · WhatsApp'}, {'url': '/whatsapp/', 'nombre': 'WhatsApp'}]


def textos(lista):
    return [m['texto'] for m in lista]


class MigasTest(SimpleTestCase):
    def test_panel_solo_inicio(self):
        for ruta in ('/panel/', '/'):
            self.assertEqual(migas.construir(ruta, MODULOS, 'Seguimiento', 'Panel'), [{'texto': 'Inicio', 'url': ''}])

    def test_modulo_con_su_seccion(self):
        resultado = migas.construir('/whatsapp/campanas/', MODULOS, 'Seguimiento', 'Campañas')
        self.assertEqual(resultado, [{'texto': 'Inicio', 'url': '/panel/'}, {'texto': 'Seguimiento', 'url': ''},
                                     {'texto': 'Campañas', 'url': ''}])

    def test_plataforma_administrador(self):
        resultado = migas.construir('/seguridad/resumen-plataforma/', MODULOS, 'Plataforma', 'Resumen de la plataforma')
        self.assertEqual(textos(resultado), ['Inicio', 'Plataforma', 'Resumen de la plataforma'])

    def test_se_elige_el_modulo_de_url_mas_larga(self):
        self.assertEqual(textos(migas.construir('/whatsapp/campanas/', MODULOS, 'Seguimiento', ''))[-1], 'Campañas')

    def test_subpantalla_con_accion_lleva_al_padre_con_enlace(self):
        resultado = migas.construir('/whatsapp/campanas/', MODULOS, 'Seguimiento', 'Campañas', accion='detalle')
        self.assertEqual(resultado[-2], {'texto': 'Campañas', 'url': '/whatsapp/campanas/'})
        self.assertEqual(resultado[-1], {'texto': 'Detalle', 'url': ''})

    def test_subruta_sin_modulo_propio_usa_el_titulo_de_la_pagina(self):
        resultado = migas.construir('/whatsapp/campanas/55/', MODULOS, 'Seguimiento', 'Ficha de la campaña')
        self.assertEqual(textos(resultado), ['Inicio', 'Seguimiento', 'Campañas', 'Ficha de la campaña'])
        self.assertEqual(resultado[2]['url'], '/whatsapp/campanas/')

    def test_con_titulo_reemplaza_la_ultima_miga(self):
        base = migas.construir('/whatsapp/campanas/', MODULOS, 'Seguimiento', 'Campañas', accion='detalle')
        self.assertEqual(textos(migas.con_titulo(base, 'Promo Navidad')), ['Inicio', 'Seguimiento', 'Campañas', 'Promo Navidad'])
        plana = migas.construir('/whatsapp/campanas/', MODULOS, 'Seguimiento', 'Campañas')
        resultado = migas.con_titulo(plana, 'Promo', '/whatsapp/campanas/')
        self.assertEqual((resultado[-2]['url'], resultado[-1]['texto']), ('/whatsapp/campanas/', 'Promo'))

    def test_pantalla_sin_modulo_ni_seccion(self):
        self.assertEqual(textos(migas.construir('/perfil/', [], '', 'Mi perfil')), ['Inicio', 'Mi perfil'])
        self.assertEqual(textos(migas.construir('/perfil/', [], '', '')), ['Inicio'])

    def test_perfil_normal_sin_seccion_administrativa(self):
        resultado = migas.construir('/whatsapp/campanas/', MODULOS, '', 'Campañas')
        self.assertEqual(textos(resultado), ['Inicio', 'Campañas'])

    def test_el_reporte_es_generico(self):
        resultado = migas.construir('/whatsapp/campanas/', MODULOS, 'Seguimiento', 'Campañas', accion='reporte')
        self.assertEqual(resultado[-1]['texto'], 'Reporte')

    def test_nombre_del_menu_manda(self):
        resultado = migas.construir('/whatsapp/sesiones/', MODULOS, 'Ajustes', 'Conectar redes', nombres_menu=NOMBRES_MENU)
        self.assertEqual(textos(resultado), ['Inicio', 'Ajustes', 'Conexión de redes sociales'])

    def test_no_depende_del_historial_de_la_sesion(self):
        a = migas.construir('/whatsapp/campanas/', MODULOS, 'Seguimiento', 'Campañas')
        migas.construir('/whatsapp/sesiones/', MODULOS, 'Ajustes', 'Sesiones')
        self.assertEqual(a, migas.construir('/whatsapp/campanas/', MODULOS, 'Seguimiento', 'Campañas'))


class PlantillaTest(SimpleTestCase):
    def pintar(self, lista):
        ruta = '/whatsapp/campanas/'
        contexto = {'request': SimpleNamespace(user=SimpleNamespace(is_superuser=False, is_authenticated=True, id=1, pk=1,
                                                                    is_staff=True), path=ruta, get_full_path=lambda: ruta, session={}),
                    'grupos': [], 'modulos_id': [], 'ruta_val': ruta, 'group': '', 'fecha_session_expira': 3600,
                    'csrf_token': 'prueba', 'migas': lista}
        html = render_to_string('base.html', contexto)
        inicio = html.index('aria-label="breadcrumb"')
        return html[inicio:html.index('</nav>', inicio)]

    def test_el_ultimo_va_sin_enlace_y_como_pagina_actual(self):
        html = self.pintar(migas.construir('/whatsapp/campanas/', MODULOS, 'Seguimiento', 'Campañas'))
        self.assertIn('<a href="/panel/" class="text-muted">Inicio</a>', html)
        self.assertIn('Seguimiento', html)
        self.assertIn('aria-current="page"', html)
        self.assertEqual(html.count('<a '), 1)

    def test_subpantalla_con_enlace_al_padre(self):
        html = self.pintar(migas.construir('/whatsapp/campanas/', MODULOS, 'Seguimiento', 'Campañas', accion='detalle'))
        self.assertIn('<a href="/whatsapp/campanas/" class="text-muted">Campañas</a>', html)
        self.assertIn('Detalle', html)
