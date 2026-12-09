"""Landing pública «Esencial» (propuesta A) y pantalla de ingreso (variante 1): estructura, configuración y reglas del repo."""
import os
import re
from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, SimpleTestCase, TestCase

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REDES = ('WhatsApp', 'Instagram', 'Facebook', 'TikTok', 'LinkedIn', 'YouTube')
PLANTILLAS = ('templates/public/landing/baselanding.html', 'templates/public/landing/landing.html',
              'templates/public/landing/_demo_avatar.html', 'templates/public/landing/_demo_bandeja.html',
              'templates/public/landing/_demo_conversacion.html', 'templates/public/landing/_demo_planificador.html',
              'templates/public/landing/_demo_pipeline.html', 'templates/public/landing/acercade.html',
              'templates/public/landing/quienessomos.html', 'templates/public/seguridad/base_auth.html',
              'templates/public/seguridad/sigin.html', 'templates/public/seguridad/_redes_acceso.html')
HOJAS = ('static/css/public/landing_esencial.css', 'static/css/public/auth.css')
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


def pintar(plantilla, contexto=None, ruta='/'):
    peticion = RequestFactory().get(ruta)
    peticion.user = AnonymousUser()
    return render_to_string(plantilla, contexto or {}, request=peticion)


def confi(**datos):
    base = {'direccion': '', 'telefono': '', 'email': ''}
    base.update(datos)
    return SimpleNamespace(**base)


def luminancia(color):
    canales = [int(color.lstrip('#')[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    canales = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
    return 0.2126 * canales[0] + 0.7152 * canales[1] + 0.0722 * canales[2]


def contraste(uno, otro):
    a, b = sorted((luminancia(uno), luminancia(otro)), reverse=True)
    return (a + 0.05) / (b + 0.05)


class LandingPublicaTest(TestCase):
    def setUp(self):
        self.html = Client().get('/').content.decode()

    def test_responde_sin_sesion_con_un_solo_h1_y_las_secciones(self):
        respuesta = Client().get('/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(re.findall(r'<h1\b', self.html)), 1)
        self.assertIn('Todas tus redes en <em>una sola bandeja.</em>', self.html)
        for ancla in ('id="redes"', 'id="funciones"', 'id="planes"', 'id="preguntas"', 'href="/#redes"',
                      'href="/#funciones"', 'href="/#planes"', 'href="/#preguntas"', 'href="/login/">Ingresar'):
            self.assertIn(ancla, self.html, ancla)
        for parcial in ('Bandeja · Café Aurora', 'Planificador · 8 al 12 de diciembre', 'Pipeline · Pedidos y eventos',
                        'Borrador de la IA'):
            self.assertIn(parcial, self.html, parcial)
        self.assertEqual(self.html.count('role="img" aria-label="Ejemplo'), 4)

    def test_nombra_las_seis_redes_sin_beta_ni_proximamente(self):
        franja = self.html[self.html.index('id="redes"'):self.html.index('id="funciones"')]
        for red in REDES:
            self.assertIn(red, franja, red)
        self.assertIn('WhatsApp, Instagram, Facebook (con Messenger), TikTok, LinkedIn y YouTube.', self.html)
        for texto in ('Beta', 'beta', 'Próximamente', 'todavía no está disponible', 'chip-'):
            self.assertNotIn(texto, self.html, texto)

    def test_los_estados_de_canal_configurados_no_se_pintan(self):
        canales = {'tiktok': {'estado': 'beta', 'etiqueta': 'Beta'},
                   'linkedin': {'estado': 'proximamente', 'etiqueta': 'Próximamente'},
                   'youtube': {'estado': 'proximamente', 'etiqueta': 'Próximamente'}}
        for plantilla, ruta in (('public/landing/landing.html', '/'), ('public/landing/acercade.html', '/acercade/'),
                                ('public/landing/quienessomos.html', '/quienes-somos/')):
            html = pintar(plantilla, {'landing_canales': canales, 'titulo': 'MensajerIA'}, ruta)
            self.assertNotIn('Beta', html, plantilla)
            self.assertNotIn('Próximamente', html, plantilla)
            self.assertNotIn(' beta', html, plantilla)
            for red in REDES:
                self.assertIn(red, html, (plantilla, red))

    def test_sin_selector_de_idioma_ni_fuentes_externas(self):
        for ruta in ('/', '/login/', '/acercade/', '/terminosycondiciones/', '/eliminacion-de-datos/'):
            html = Client().get(ruta).content.decode()
            for prohibido in ('fc-idioma', 'selector_idioma', 'fonts.googleapis', 'fonts.gstatic', 'landing_v2.css',
                              'marca_original.css', 'landing_atractivo.css'):
                self.assertNotIn(prohibido, html, (ruta, prohibido))
        self.assertIn('/static/css/public/landing_esencial.css?v1.0', self.html)
        self.assertIn('/static/js/public/landing.js?v1.3', self.html)

    def test_el_boton_principal_cambia_con_el_destino_de_demo(self):
        con_demo = pintar('public/landing/landing.html', {'landing_demo_url': 'https://demo.example/agenda'})
        self.assertEqual(con_demo.count('href="https://demo.example/agenda">Solicitar demo'), 6)
        self.assertNotIn('href="/register/">Crear cuenta', con_demo)
        self.assertIn('Agenda una demo', con_demo)
        sin_demo = pintar('public/landing/landing.html', {'landing_demo_url': ''})
        self.assertEqual(sin_demo.count('href="/register/">Crear cuenta'), 6)
        self.assertNotIn('Solicitar demo', sin_demo)
        self.assertIn('Crea tu cuenta y te ayudamos a conectar la primera.', sin_demo)

    def test_la_barra_de_contacto_solo_muestra_lo_configurado(self):
        vacia = pintar('public/landing/landing.html', {'confi': confi()})
        self.assertNotIn('class="barra-sup"', vacia)
        self.assertNotIn('wa.me', vacia)
        solo_correo = pintar('public/landing/landing.html', {'confi': confi(email='hola@ejemplo.test')})
        barra = solo_correo[solo_correo.index('class="barra-sup"'):solo_correo.index('<header')]
        self.assertIn('href="mailto:hola@ejemplo.test">hola@ejemplo.test', barra)
        for ausente in ('href="#i-telefono"', 'href="#i-ubicacion"', 'Soporte por WhatsApp'):
            self.assertNotIn(ausente, barra, ausente)
        completa = pintar('public/landing/landing.html', {
            'confi': confi(direccion='Quito, Ecuador', telefono='0991234567', email='hola@ejemplo.test'),
            'landing_whatsapp': '593991234567'})
        barra = completa[completa.index('class="barra-sup"'):completa.index('<header')]
        for presente in ('Quito, Ecuador', '0991234567', 'href="https://wa.me/593991234567"', 'Soporte por WhatsApp'):
            self.assertIn(presente, barra, presente)
        self.assertIn('https://wa.me/593991234567?text=', completa)

    def test_sin_datos_de_contacto_inventados(self):
        for ruta in PLANTILLAS:
            fuente = leer(ruta)
            for inventado in ('000 0000', 'mensajeria.ec', 'hola@'):
                self.assertNotIn(inventado, fuente, (ruta, inventado))

    def test_testimonios_solo_si_hay_configurados(self):
        self.assertNotIn('titulo-testimonios', pintar('public/landing/landing.html', {'testimonios': []}))
        html = pintar('public/landing/landing.html', {'testimonios': [
            {'texto': 'Respondemos todo desde un lugar.', 'nombre': 'Ana Prueba', 'cargo': 'Gerente', 'empresa': 'Tienda',
             'foto': ''}]})
        self.assertIn('Respondemos todo desde un lugar.', html)
        self.assertLess(html.index('titulo-testimonios'), html.index('id="preguntas"'))
        self.assertGreater(html.index('titulo-testimonios'), html.index('id="planes"'))

    def test_planes_con_nombres_reales_y_sin_precios(self):
        for plan in ('<h3>Inicial</h3>', '<h3>Equipo Omnicanal</h3>', '<h3>Negocio</h3>'):
            self.assertIn(plan, self.html)
        self.assertEqual(self.html.count('class="plan-precio">A consultar'), 2)
        self.assertIn('class="plan-precio">A medida', self.html)
        planes = self.html[self.html.index('id="planes"'):self.html.index('id="preguntas"')]
        self.assertNotRegex(planes, r'\$\s?\d')

    def test_pie_con_enlaces_legales_y_paginas(self):
        pie = self.html[self.html.rfind('<footer'):]
        for enlace in ('href="/privacidad/">Privacidad', 'href="/terminosycondiciones/">Términos',
                       'href="/eliminacion-de-datos/">Eliminación de datos', 'href="/acercade/">Acerca de',
                       'href="/quienes-somos/">Quiénes somos'):
            self.assertEqual(pie.count(enlace), 1, enlace)

    def test_las_otras_paginas_usan_la_misma_cabecera_y_pie(self):
        for ruta in ('/acercade/', '/quienes-somos/', '/terminosycondiciones/', '/privacidad/', '/eliminacion-de-datos/'):
            respuesta = Client().get(ruta)
            self.assertEqual(respuesta.status_code, 200, ruta)
            html = respuesta.content.decode()
            self.assertEqual(len(re.findall(r'<h1\b', html)), 1, ruta)
            for pieza in ('class="cabecera"', 'class="pie"', 'class="legal-card"', 'landing_esencial.css'):
                self.assertIn(pieza, html, (ruta, pieza))


class IngresoTest(TestCase):
    def test_formulario_igual_con_csrf_y_las_seis_redes(self):
        respuesta = Client().get('/login/')
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertEqual(sorted(set(re.findall(r'<input\b[^>]*\bname="([^"]+)"', html))),
                         ['csrfmiddlewaretoken', 'password', 'usuario'])
        for pieza in ('action="/login/" method="post" id="frm-logear" data-acceso="login"', 'autocomplete="username"',
                      'autocomplete="current-password"', 'data-ver-clave', 'id="acceso-resumen"',
                      'href="/restoreusername/"', 'href="/autenticacion/recuperar/"', 'href="/register/">Crear cuenta',
                      'acceso-boton-cta', 'Todas tus redes en <em>una sola bandeja.</em>', 'Código Base · Ecuador',
                      'class="acceso-marca-agua" aria-hidden="true"'):
            self.assertIn(pieza, html, pieza)
        panel = html[html.index('<aside class="acceso-panel"'):html.index('</aside>')]
        for red in REDES:
            self.assertIn(red, panel, red)
        for viejo in ('acceso-vista', 'acceso-chat', 'acceso_fondo_redes', 'fc-idioma', 'Messenger</li>'):
            self.assertNotIn(viejo, html, viejo)

    def test_csrf_exigido(self):
        estricto = Client(enforce_csrf_checks=True)
        self.assertEqual(estricto.post('/login/', {'usuario': 'x', 'password': 'y'}).status_code, 403)


class ReglasDelRepoTest(SimpleTestCase):
    def test_plantillas_sin_estilos_ni_static_ni_comentarios(self):
        for ruta in PLANTILLAS:
            fuente = leer(ruta)
            for prohibido in ('<style', 'style="', '{% static', '{#', '<!--', ' vos ', 'podés', 'tenés'):
                self.assertNotIn(prohibido, fuente, (ruta, prohibido))

    def test_hojas_sin_comentarios_ni_important_y_fuentes_locales(self):
        for ruta in HOJAS:
            css = leer(ruta)
            self.assertNotIn('/*', css, ruta)
            self.assertNotIn('!important', css, ruta)
            self.assertNotIn('googleapis', css, ruta)
            for fuente in re.findall(r'url\("(/static/fonts/[^"]+)"\)', css):
                self.assertTrue(os.path.exists(os.path.join(RAIZ, fuente.lstrip('/'))), fuente)
        self.assertTrue(os.path.exists(os.path.join(RAIZ, 'static/fonts/JetBrainsMono/JetBrainsMono-OFL.txt')))
        self.assertTrue(os.path.exists(os.path.join(RAIZ, 'static/img/public/mensajeria_marca_agua.webp')))
        self.assertLess(os.path.getsize(os.path.join(RAIZ, 'static/img/public/mensajeria_marca_agua.webp')), 40000)
        self.assertIn('@media (prefers-reduced-motion: reduce)', leer('static/css/public/landing_esencial.css'))
        self.assertIn('/static/css/public/auth.css?v1.6', leer('templates/public/seguridad/base_auth.html'))

    def test_contrastes_aa_de_la_paleta(self):
        pares = (('#137a86', '#ffffff'), ('#137a86', '#f4f6f9'), ('#1b2a41', '#6cc04a'), ('#1b2a41', '#5eb03d'),
                 ('#5bc8d4', '#1b2a41'), ('#c3ccd9', '#1b2a41'), ('#9fabbd', '#13203a'), ('#5f6b7f', '#f4f6f9'),
                 ('#ffffff', '#1b2a41'), ('#2f7d1c', '#edf7e8'), ('#8a5a00', '#fdf4e1'))
        css = leer('static/css/public/landing_esencial.css') + leer('static/css/public/auth.css')
        for texto, fondo in pares:
            self.assertIn(texto, css.lower())
            self.assertGreaterEqual(contraste(texto, fondo), 4.5, (texto, fondo))
