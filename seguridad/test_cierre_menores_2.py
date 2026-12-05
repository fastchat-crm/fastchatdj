"""Segundo cierre de detalles menores: contraste de los avisos SweetAlert, botones y enlaces del acceso público sin
celeste, barra de instalación y aviso de notificaciones que solo se ocultan con una ventana modal, y rótulo de la
sección administrativa del menú que no sale solo."""
import re
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings
from django.test import SimpleTestCase

BASE = Path(settings.BASE_DIR)


def leer(ruta):
    return (BASE / ruta).read_text(encoding='utf-8')


def luminancia(color):
    color = color.lstrip('#')
    canales = [int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lineales = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
    return 0.2126 * lineales[0] + 0.7152 * lineales[1] + 0.0722 * lineales[2]


def contraste(a, b):
    claro, oscuro = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


def bloque(css, selector):
    inicio = css.index(selector + ' {')
    return css[inicio:css.index('}', inicio)]


def variable(bloque_css, nombre):
    return re.search(re.escape(nombre) + r':\s*(#[0-9a-fA-F]{6})', bloque_css).group(1)


class AvisoSweetAlertTest(SimpleTestCase):
    def test_el_mensaje_usa_el_color_del_texto_y_pasa_aa_en_claro_y_oscuro(self):
        css = leer('static/css/core/componentes.css')
        regla = re.search(r'body \.swal2-container \.swal2-popup \.swal2-title,\s*'
                          r'body \.swal2-container \.swal2-popup \.swal2-content,\s*'
                          r'body \.swal2-container \.swal2-popup \.swal2-html-container \{\s*'
                          r'color: var\(--bs-body-color\);\s*\}', css)
        self.assertIsNotNone(regla)
        self.assertIn('body .swal2-container .swal2-popup {\n    background: var(--bs-secondary-bg);\n}', css)
        self.assertNotIn('swal2-popup:not(.swal2-toast)', css)
        tema = leer('static/assets_riz/css/bootstrap.min.css')
        claro = tema[tema.index(':root'):tema.index('[data-bs-theme=dark]')]
        oscuro = tema[tema.index('[data-bs-theme=dark] {'):]
        oscuro = oscuro[:oscuro.index('}')]
        for bloque_tema in (claro, oscuro):
            texto, fondo = variable(bloque_tema, '--bs-body-color'), variable(bloque_tema, '--bs-secondary-bg')
            self.assertGreaterEqual(contraste(texto, fondo), 4.5, (texto, fondo))
        self.assertLess(contraste('#95a0c5', '#ffffff'), 4.5)
        self.assertIn('/static/css/core/componentes.css?v1.3', leer('templates/base.html'))
        self.assertIn('.swal2-popup .swal2-content {\n    color: #95a0c5;', leer('static/assets_riz/css/app.min.css'))


class AccesoPublicoSinCelesteTest(SimpleTestCase):
    def test_boton_principal_y_enlaces_en_azul_con_contraste_aa(self):
        css = leer('static/css/public/auth.css')
        raiz = bloque(css, ':root')
        primario, texto = variable(raiz, '--acceso-primario'), variable(raiz, '--acceso-primario-texto')
        self.assertEqual(primario, '#2563eb')
        self.assertGreaterEqual(contraste(primario, texto), 4.5)
        self.assertGreaterEqual(contraste(variable(raiz, '--acceso-primario-hover'), texto), 4.5)
        for fondo in ('#ffffff', '#f4f6f9'):
            self.assertGreaterEqual(contraste(variable(raiz, '--acceso-enlace'), fondo), 4.5, fondo)
            self.assertGreaterEqual(contraste(variable(raiz, '--acceso-enlace-hover'), fondo), 4.5, fondo)
        boton = bloque(css, '.acceso .acceso-enviar,\n.cabecera .boton-accion')
        self.assertIn('background: var(--acceso-primario);', boton)
        self.assertIn('color: var(--acceso-primario-texto);', boton)
        self.assertIn('color: var(--acceso-enlace);', bloque(css, '.acceso .acceso-legal'))
        self.assertNotIn('00cdff', css.lower())
        marca = leer('static/css/public/marca_original.css')
        for selector in ('.acceso-enviar', '.boton-accion'):
            self.assertIn('background: var(--green-500);', bloque(marca, selector), selector)
        self.assertIn('color: var(--acceso-realce);', bloque(css, '.acceso .acceso-titulo em'))
        self.assertGreaterEqual(contraste(variable(raiz, '--acceso-realce'), '#000000'), 4.5)
        self.assertIn('color: var(--acceso-enlace);', bloque(css, '.acceso .acceso-ojo[aria-pressed="true"]'))
        self.assertIn('border-color: var(--acceso-primario);', bloque(css, '.acceso .acceso-control:focus'))
        self.assertIn('0 0 0 1px var(--acceso-primario)', bloque(css, '.acceso .acceso-control:focus-visible'))
        self.assertIn('.acceso :focus-visible {\n    outline-color: var(--acceso-primario);\n}', css)
        self.assertIn('/static/css/public/auth.css?v1.5', leer('templates/public/seguridad/base_auth.html'))
        self.assertNotIn('marca_original', leer('templates/public/seguridad/base_auth.html'))


class BarrasConToastTest(SimpleTestCase):
    def test_se_ocultan_con_una_ventana_modal_y_no_con_un_toast(self):
        for ruta, selector in (('static/css/pwa/install_bar.css', '.pwa-bar'),
                               ('static/css/pwa/push_optin.css', '.push-snack')):
            css = leer(ruta)
            self.assertIn(f'body.swal2-shown:not(.swal2-toast-shown) {selector} {{', css)
            self.assertNotIn(f'body.swal2-shown {selector}', css)
        sweet = leer('static/sweetalert2/sweetalert2.js')
        self.assertIn('"toast-shown"', sweet)
        for plantilla in ('templates/base.html', 'templates/base_chat.html', 'templates/public/base.html',
                          'templates/public/base_riz.html', 'templates/public/seguridad/base_auth.html'):
            self.assertIn('/static/css/pwa/install_bar.css?v1.3', leer(plantilla), plantilla)
        for plantilla in ('templates/base.html', 'templates/base_chat.html'):
            self.assertIn('/static/css/pwa/push_optin.css?v1.2', leer(plantilla), plantilla)


class RotuloAdministrativoTest(SimpleTestCase):
    def test_filtro_de_secciones_visibles(self):
        from seguridad.templatetags.templatefunctions import alguna_seccion_en_menu
        uno, dos = SimpleNamespace(id=1), SimpleNamespace(id=2)
        oculta = SimpleNamespace(nombre='Planes', modulos_activos=[uno], enlace='')
        visible = SimpleNamespace(nombre='Clientes', modulos_activos=[dos], enlace='')
        directa = SimpleNamespace(nombre='Inicio', modulos_activos=[], enlace='/seguridad/inicio/')

        class Grupo:
            nombre = 'Plataforma'

            def modulos_activos(self):
                return [dos]

        self.assertFalse(alguna_seccion_en_menu([oculta], [2]))
        self.assertFalse(alguna_seccion_en_menu([], [2]))
        self.assertFalse(alguna_seccion_en_menu(None, [2]))
        self.assertTrue(alguna_seccion_en_menu([oculta, visible], [2]))
        self.assertTrue(alguna_seccion_en_menu([directa], []))
        self.assertTrue(alguna_seccion_en_menu(visible, [2]))
        self.assertFalse(alguna_seccion_en_menu(oculta, [2]))
        self.assertTrue(alguna_seccion_en_menu(Grupo(), [2]))
        self.assertFalse(alguna_seccion_en_menu(Grupo(), None))
        from seguridad.etapas import ENTRADAS_OCULTAS
        solo_ocultas = SimpleNamespace(nombre='IA', enlace='',
                                       modulos_activos=[SimpleNamespace(id=7, url=ENTRADAS_OCULTAS[0].upper())])
        self.assertFalse(alguna_seccion_en_menu([solo_ocultas], [7]))
        self.assertTrue(alguna_seccion_en_menu([solo_ocultas, visible], [7, 2]))

    def test_la_plantilla_solo_pinta_el_rotulo_con_secciones_visibles(self):
        from django.template import Context, Template
        plantilla = leer('templates/base.html')
        self.assertIn('{% if not menu_administrativo or grupos|alguna_seccion_en_menu:modulos_id %}', plantilla)
        self.assertIn('grupo.nombre == seccion_administrativa and grupo|alguna_seccion_en_menu:modulos_id %}',
                      plantilla)
        inicio = plantilla.index('{% if not menu_administrativo or grupos|alguna_seccion_en_menu:modulos_id %}')
        cierre = '</li>\n                    {% endif %}'
        fragmento = '{% load i18n idioma templatefunctions %}' + plantilla[inicio:plantilla.index(cierre, inicio) + len(cierre)]
        oculta = SimpleNamespace(nombre='Planes', modulos_activos=[SimpleNamespace(id=1)], enlace='')
        casos = ((True, [oculta], [], False), (True, [oculta], [1], True), (False, [], [], True))
        for administrativo, grupos, ids, sale in casos:
            html = Template(fragmento).render(Context({'menu_administrativo': administrativo, 'grupos': grupos,
                                                       'modulos_id': ids}))
            self.assertEqual('menu-label' in html, sale, (administrativo, ids))


class BusquedaDeCampanasTest(SimpleTestCase):
    def test_borrar_no_recarga_al_instante_y_conserva_el_foco(self):
        guion = leer('static/js/whatsapp/campanas_listado.js')
        self.assertNotIn("if (!caja.value && caja.defaultValue) { filtrar(); }", guion)
        self.assertIn('window.clearTimeout(espera);', guion)
        self.assertIn('}, 700);', guion)
        self.assertIn("window.sessionStorage.setItem('cl-foco-busqueda', '1')", guion)
        self.assertIn('caja.focus();', guion)
        self.assertNotIn('catch (e) { return; }', guion)
        self.assertLess(guion.index("window.addEventListener('pageshow'"), guion.index('if (caja) {'))
        self.assertNotIn('return;', guion[guion.index('if (caja) {'):])
        plantilla = leer('whatsapp/templates/whatsapp/campanas/listado.html')
        self.assertIn('/static/js/whatsapp/campanas_listado.js?v1.2', plantilla)
        self.assertIn('/static/css/whatsapp/campanas_listado.css?v1.2', plantilla)
        self.assertIn('enterkeyhint="search"', plantilla)

    def test_opciones_del_menu_a_44_px_por_debajo_de_992(self):
        css = leer('static/css/whatsapp/campanas_listado.css')
        self.assertIn('.cl-menu .dropdown-item { display: flex; align-items: center; '
                      'min-height: var(--fc-control-alto, 44px); }', css)
        componentes = leer('static/css/core/componentes.css')
        self.assertIn('--fc-control-alto: 44px;', componentes.split('@media (min-width: 992px)')[0])
        self.assertIn('--fc-control-alto: 38px;', componentes.split('@media (min-width: 992px)')[1][:400])


class ChequeosTest(SimpleTestCase):
    def test_run_checks_sin_errores(self):
        from django.core.checks import run_checks
        from django.core.checks.messages import ERROR
        errores = [m for m in run_checks(include_deployment_checks=False) if m.level >= ERROR]
        self.assertEqual(errores, [])
