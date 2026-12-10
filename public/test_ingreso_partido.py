"""Pantalla partida de acceso (ingreso, registro y recuperación): marcado, campos, enlaces, CSRF y estilos."""
import json
import os
import re

from django.core.checks import run_checks
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, TestCase
from django.contrib.auth.models import AnonymousUser

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def campos(html):
    return [(m.group(1), m.group(2)) for m in re.finditer(r'<(?:input|select)\b[^>]*?\bname="([^"]+)"[^>]*?(?:autocomplete="([^"]*)")?[^>]*>', html)]


def nombres(html):
    return sorted(set(re.findall(r'<(?:input|select)\b[^>]*\bname="([^"]+)"', html)))


PANTALLAS = {
    '/login/': {
        'nombres': ['csrfmiddlewaretoken', 'password', 'usuario'],
        'enlaces': ['/restoreusername/', '/autenticacion/recuperar/', '/register/', 'href="/"'],
        'autocompletar': ['autocomplete="username"', 'autocomplete="current-password"'],
    },
    '/register/': {
        'nombres': ['csrfmiddlewaretoken', 'email', 'first_name', 'last_name', 'marca_tiempo', 'password1', 'sitio_web',
                    'telefono', 'terminoscondiciones'],
        'enlaces': ['/login/', '/terminosycondiciones/', '/privacidad/', 'href="/"'],
        'autocompletar': ['autocomplete="email"', 'autocomplete="given-name"', 'autocomplete="family-name"', 'autocomplete="tel-national"',
                          'autocomplete="new-password"'],
    },
    '/restoreusername/': {
        'nombres': ['csrfmiddlewaretoken', 'email'],
        'enlaces': ['/login/', 'href="/"'],
        'autocompletar': ['autocomplete="email"'],
    },
    '/autenticacion/recuperar/': {
        'nombres': ['csrfmiddlewaretoken', 'email', 'usuario'],
        'enlaces': ['/restoreusername/', 'href="/"'],
        'autocompletar': ['autocomplete="username"', 'autocomplete="email"'],
    },
}


class PantallaPartidaTest(TestCase):
    def setUp(self):
        self.cliente = Client()

    def test_cada_pantalla_responde_sin_sesion_con_sus_campos_y_enlaces(self):
        for ruta, esperado in PANTALLAS.items():
            respuesta = self.cliente.get(ruta)
            self.assertEqual(respuesta.status_code, 200, ruta)
            html = respuesta.content.decode()
            self.assertEqual(nombres(html), esperado['nombres'], ruta)
            for enlace in esperado['enlaces'] + esperado['autocompletar']:
                self.assertIn(enlace, html, (ruta, enlace))
            for pieza in ('acceso-partida', 'acceso-panel', 'acceso-resumen', 'aria-live="assertive"',
                          'id="ia-ojo"', 'id="i-whatsapp"', '/static/js/public/auth.js', 'install_bar.css?v1.3',
                          '/static/css/public/auth.css?v1.6', 'acceso-panel-firma', 'acceso-marca-agua'):
                self.assertIn(pieza, html, (ruta, pieza))
            for viejo in ('btn-success', 'marca_original', 'fonts.googleapis', '00cdff', 'landing_v2.css',
                          'acceso_fondo_redes', 'fc-idioma'):
                self.assertNotIn(viejo, html, (ruta, viejo))

    def test_ingreso_conserva_sysend_y_ojo_sin_bandeja_decorativa(self):
        html = self.cliente.get('/login/').content.decode()
        self.assertIn('/static/js/sysend.js', html)
        self.assertIn('data-ver-clave', html)
        self.assertIn('data-acceso="login"', html)
        self.assertNotIn('acceso-vista', html)
        self.assertIn('¿Aún no tienes cuenta?', html)
        self.assertIn('href="/register/">Crear cuenta', html)
        self.assertIn('¿Olvidaste tu usuario?', html)
        self.assertIn('¿Olvidaste tu contraseña?', html)

    def test_boton_crear_cuenta_sigue_la_logica_de_la_cabecera(self):
        peticion = RequestFactory().get('/login/')
        peticion.user = AnonymousUser()
        con_demo = render_to_string('public/seguridad/sigin.html', {'landing_demo_url': 'https://demo.example/agenda'},
                                    request=peticion)
        self.assertIn('href="https://demo.example/agenda">Solicitar demo', con_demo)
        self.assertNotIn('href="/register/">Crear cuenta', con_demo)
        sin_demo = render_to_string('public/seguridad/sigin.html', {'landing_demo_url': '/register/'}, request=peticion)
        self.assertIn('href="/register/">Crear cuenta', sin_demo)

    def test_registro_banner_beneficios_y_terminos(self):
        html = self.cliente.get('/register/').content.decode()
        self.assertIn('Entras al momento y puedes conectar tus redes. Para invitar a tu equipo te pediremos confirmar tu '
                      'correo.', html)
        for beneficio in ('Una sola bandeja', 'El anuncio detrás de cada chat', 'Un pipeline común'):
            self.assertIn(beneficio, html)
        for pieza in ('/static/js/public/registro.js', '/static/css/public/registro.css', 'Todos los campos son obligatorios.',
                      'Al crear tu cuenta aceptas los', 'data-acceso="registro"', 'Será tu usuario para iniciar sesión.'):
            self.assertIn(pieza, html, pieza)
        for viejo in ('select2', 'data-buscador', 'id="prefijotel"', 'Cédula, RUC o pasaporte'):
            self.assertNotIn(viejo, html, viejo)

    def test_el_banner_dice_la_verdad_del_flujo(self):
        self.assertIn("'email/registro_usuario.html'", leer('public/registro_seguro.py'))
        self.assertIn('is_active=True, correo_pendiente=True, is_staff=True', leer('public/view_registro.py'))
        correo = leer('templates/email/registro_usuario.html')
        self.assertIn('{{ enlace }}', correo)
        self.assertNotIn('documento', correo)

    def test_ingreso_con_credenciales_malas_devuelve_el_error_que_pinta_el_formulario(self):
        respuesta = self.cliente.post('/login/', {'usuario': 'nadie.ficticio', 'password': 'clave-inventada'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(json.loads(respuesta.content), {'resp': False, 'error': 'Usuario o clave incorrectos'})
        js = leer('static/js/public/auth.js')
        self.assertIn("'Usuario o clave incorrectos'", js)
        self.assertIn("getElementById('acceso-resumen')", js)

    def test_registro_invalido_responde_error_y_el_js_marca_el_campo_sin_borrar_lo_escrito(self):
        import time
        from django.core import signing
        from public import registro_seguro
        marca = signing.dumps(int(time.time()) - 10, salt=registro_seguro.SAL_TIEMPO)
        datos = {'email': 'ana@ejemplo.test', 'documento': '0999999999', 'first_name': 'Ana', 'last_name': 'Prueba',
                 'ciudad': '1', 'telefono': '0999999999', registro_seguro.CAMPO_TIEMPO: marca}
        respuesta = self.cliente.post('/register/', datos)
        cuerpo = json.loads(respuesta.content)
        self.assertFalse(cuerpo['respuesta'])
        self.assertIn('términos y condiciones', cuerpo['mensaje'])
        js = leer('static/js/public/auth.js')
        self.assertIn("control.setAttribute('aria-invalid', 'true');", js)
        self.assertNotIn('formulario.reset()', js)
        self.assertNotIn('.reset()', leer('static/js/public/registro.js'))

    def test_csrf_exigido_en_los_formularios(self):
        estricto = Client(enforce_csrf_checks=True)
        for ruta, datos in (('/login/', {'usuario': 'x', 'password': 'y'}), ('/register/', {'email': 'a@b.test'}),
                            ('/restoreusername/', {'email': 'a@b.test'}),
                            ('/autenticacion/recuperar/', {'usuario': 'x', 'email': 'a@b.test'})):
            self.assertEqual(estricto.post(ruta, datos).status_code, 403, ruta)

    def test_hojas_de_acceso_sin_celeste_y_con_medidas_compactas(self):
        html = self.cliente.get('/register/').content.decode()
        hojas = re.findall(r'<link rel="stylesheet" href="(/static/[^"?]+)', html)
        self.assertIn('/static/css/public/auth.css', hojas)
        for hoja in hojas:
            css = leer(hoja.lstrip('/')).lower()
            if hoja.endswith('tokens.css'):
                self.assertNotIn('var(--fc-marca)', leer('static/css/public/auth.css'))
                continue
            self.assertNotIn('#00cdff', css, hoja)
        css = leer('static/css/public/auth.css')
        self.assertNotIn('btn-outline', html)
        self.assertIn('--acceso-control: 2.5rem;', css)
        self.assertIn('--acceso-control: 2.75rem;', css)
        self.assertIn('@media (max-width: 760px)', css)
        self.assertNotIn('!important', css)
        self.assertTrue(os.path.exists(os.path.join(RAIZ, 'static/fonts/Poppins/OFL.txt')))
        for plantilla in ('base_auth.html', 'sigin.html', 'registrarse.html', '_redes_acceso.html'):
            fuente = leer('templates/public/seguridad/' + plantilla)
            self.assertNotIn('<style', fuente)
            self.assertNotIn('{#', fuente)
            self.assertNotIn('vos ', fuente)

    def test_run_checks_sin_errores(self):
        errores = [m for m in run_checks() if m.level >= 40]
        self.assertEqual(errores, [])
