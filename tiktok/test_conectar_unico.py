"""Un solo "Conectar" en las pantallas de cuentas por red (pedido del dueño, 2026-12-06: "tenemos diferentes conectar,
cuando debíamos tener una sola"). `/whatsapp/sesiones/tiktok/`, `/whatsapp/sesiones/instagram/` y `/whatsapp/sesiones/facebook/` muestran al
cliente un único botón hacia el camino de clics (OAuth de TikTok o login de Meta), sin la ventana "Enlazar una cuenta
nueva", sin su lista de redes y sin formularios de tokens; quien no tiene el permiso no conecta.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py tiktok.test_conectar_unico
"""
import os
import re
from pathlib import Path
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402

from seguridad import perfiles  # noqa: E402
from seguridad.perfiles import CLIENTE  # noqa: E402

_entorno = {}
LISTADOS = ('tiktok', 'instagram', 'facebook')
RESTOS_DE_LA_VENTANA_VIEJA = ('Enlazar una cuenta nueva', 'formCuenta', 'conex-modal', 'conex-sidebar',
                              'redes_oauth_modal', 'Próximamente', 'name="access_token"', 'name="refresh_token"',
                              'name="client_secret"', 'Pre-registrar')


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def _cliente_http(usuario):
    cliente = Client()
    cliente.force_login(usuario)
    sesion = cliente.session
    sesion[perfiles.CLAVE_SESION] = CLIENTE
    sesion.save()
    return cliente


def _sin_scripts(html):
    return re.sub(r'<script\b[^>]*>.*?</script>', '', html, flags=re.S)


def _botones_conectar(html):
    cabecera = html[html.index('class="conex-header-right"'):html.index('class="conex-grid"')]
    return re.findall(r'<a [^>]*class="conex-btn conex-btn-primary"[^>]*href="([^"]+)"|'
                      r'<a [^>]*href="([^"]+)"[^>]*class="conex-btn conex-btn-primary"', cabecera)


class PlantillasTest(SimpleTestCase):
    def test_ninguna_plantilla_trae_la_lista_de_redes_vieja(self):
        raiz = Path(settings.BASE_DIR)
        for app in LISTADOS:
            plantilla = (raiz / app / 'templates' / app / 'cuentas' / 'listado.html').read_text(encoding='utf-8')
            with self.subTest(red=app):
                self.assertNotIn('redes_oauth_modal', plantilla)
                self.assertNotIn('Enlazar una cuenta nueva', plantilla)
                self.assertNotIn('conex-sidebar', plantilla)
                self.assertNotIn('redes_oauth_modal', (raiz / app / 'view_cuentas.py').read_text(encoding='utf-8'))

    def test_tiktok_no_tiene_formulario_de_pre_registro(self):
        raiz = Path(settings.BASE_DIR)
        plantilla = (raiz / 'tiktok' / 'templates' / 'tiktok' / 'cuentas' / 'listado.html').read_text(encoding='utf-8')
        for resto in RESTOS_DE_LA_VENTANA_VIEJA + ('btn-abrir-modal', 'Conectar cuenta', 'Red en preparación'):
            self.assertNotIn(resto, plantilla)
        self.assertFalse((raiz / 'tiktok' / 'funciones_cuentas.py').exists())


class UnSoloConectarTest(TestCase):
    PERMISOS = ('/whatsapp/sesiones/tiktok/', '/whatsapp/sesiones/instagram/', '/whatsapp/sesiones/facebook/')

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from autenticacion.models import Usuario
        from seguridad.models import GroupModulo, Modulo
        cls.dueno = Usuario.objects.create(username='dueno_cu', first_name='Dueño', is_staff=True)
        cls.invitado = Usuario.objects.create(username='invitado_cu', first_name='Invitado', is_staff=True)
        cls.jefe = Usuario.objects.create(username='jefe_cu', first_name='Jefe', is_superuser=True, is_staff=True)
        grupo = Group.objects.create(name='Clientes de prueba de conectar')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(
            *[Modulo.objects.create(url=url, nombre=url, orden=1) for url in cls.PERMISOS])
        cls.dueno.groups.add(grupo)

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        lista = mock.patch('seguridad.conexiones.red_disponible', return_value=True)
        lista.start()
        self.addCleanup(lista.stop)
        self.cliente = _cliente_http(self.dueno)

    def test_tiktok_un_boton_al_oauth_y_sin_formulario(self):
        respuesta = self.cliente.get('/whatsapp/sesiones/tiktok/')
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertEqual([a or b for a, b in _botones_conectar(html)], ['/tiktok/oauth/inicio/'])
        self.assertIn('Conectar TikTok', html)
        for resto in RESTOS_DE_LA_VENTANA_VIEJA:
            self.assertNotIn(resto, html)

    def test_tiktok_ya_no_registra_cuentas_a_mano(self):
        from whatsapp.models import SesionWhatsApp
        for accion in ('add', 'change'):
            respuesta = self.cliente.post('/whatsapp/sesiones/tiktok/', {'action': accion, 'nombre': 'Marca', 'username': 'marca',
                                                                'access_token': 'token-prueba', 'pk': '0'})
            self.assertEqual(respuesta.json(), {'error': True, 'message': 'Acción no reconocida.'})
        self.assertFalse(SesionWhatsApp.objects.filter(proveedor='tiktok').exists())

    def test_instagram_y_facebook_un_boton_al_login_de_meta_y_sin_tokens(self):
        for red in ('instagram', 'facebook'):
            with self.subTest(red=red):
                html = _sin_scripts(self.cliente.get(f'/whatsapp/sesiones/{red}/').content.decode())
                self.assertEqual([a or b for a, b in _botones_conectar(html)], [f'/facebook/oauth/inicio/?desde={red}'])
                self.assertNotIn('id="btn-abrir-modal"', html)
                for resto in RESTOS_DE_LA_VENTANA_VIEJA:
                    self.assertNotIn(resto, html)

    def test_instagram_y_facebook_no_cambian_tokens_ni_datos_desde_el_cliente(self):
        for red, vista in (('instagram', 'instagram.view_cuentas'), ('facebook', 'facebook.view_cuentas')):
            with self.subTest(red=red), mock.patch(f'{vista}.guardar_cuenta') as guardar:
                respuesta = self.cliente.post(f'/whatsapp/sesiones/{red}/', {'action': 'change', 'pk': '1', 'nombre': 'Otra'})
                self.assertTrue(respuesta.json()['error'])
                self.assertIn('solo para la administración', respuesta.json()['message'])
                guardar.assert_not_called()

    def test_el_administrador_conserva_la_conexion_con_token_sin_lista_de_redes(self):
        html = _sin_scripts(_cliente_http(self.jefe).get('/whatsapp/sesiones/instagram/', {'avanzado': '1'}).content.decode())
        self.assertIn('id="btn-abrir-modal"', html)
        self.assertIn('formCuenta', html)
        self.assertNotIn('conex-sidebar', html)
        self.assertNotIn('Enlazar una cuenta nueva', html)

    def test_sin_el_permiso_no_conecta(self):
        invitado = _cliente_http(self.invitado)
        respuesta = invitado.get('/whatsapp/sesiones/tiktok/')
        self.assertNotIn('/tiktok/oauth/inicio/', respuesta.content.decode())
        respuesta = invitado.get('/tiktok/oauth/inicio/')
        self.assertNotIn('tiktok.com', respuesta.get('Location', ''))
        self.assertNotIn('oauth_red_tiktok', invitado.session)


class PantallasPorRedAlTableroTest(TestCase):
    """Etapa 2a (2026-12-06, "esas URLs que te dije que ya no"): `/<red>/sesiones/` y `/tiktok/conectar/` llevan al
    tablero único filtrado por la red; las acciones de cada cuenta están en el menú de su tarjeta."""

    PERMISOS = ('/whatsapp/sesiones/', '/whatsapp/sesiones/tiktok/', '/whatsapp/sesiones/instagram/', '/whatsapp/sesiones/facebook/',
                '/whatsapp/sesiones/youtube/', '/whatsapp/sesiones/linkedin/')

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from autenticacion.models import Usuario
        from seguridad.models import GroupModulo, Modulo
        from whatsapp.models import SesionWhatsApp
        cls.dueno = Usuario.objects.create(username='dueno_tab', first_name='Dueña', is_staff=True)
        cls.jefe = Usuario.objects.create(username='jefe_tab', first_name='Jefe', is_superuser=True, is_staff=True)
        grupo = Group.objects.create(name='Clientes de prueba del tablero')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(
            *[Modulo.objects.create(url=url, nombre=url, orden=1) for url in cls.PERMISOS])
        cls.dueno.groups.add(grupo)
        cls.ig = SesionWhatsApp.objects.create(nombre='Instagram Café', proveedor='instagram', estado='conectado',
                                               usuario=cls.dueno, session_id='instagram-tab-1')
        cls.tk = SesionWhatsApp.objects.create(nombre='TikTok viejo', proveedor='tiktok', estado='pendiente',
                                               usuario=cls.dueno, session_id='tiktok-tab-1')

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        lista = mock.patch('seguridad.conexiones.red_disponible', return_value=True)
        lista.start()
        self.addCleanup(lista.stop)
        self.cliente = _cliente_http(self.dueno)

    def test_las_pantallas_por_red_redirigen_al_tablero_con_su_red(self):
        for ruta, red in (('/whatsapp/sesiones/instagram/', 'instagram'), ('/whatsapp/sesiones/facebook/', 'facebook'),
                          ('/whatsapp/sesiones/tiktok/', 'tiktok'), ('/tiktok/conectar/', 'tiktok'),
                          ('/whatsapp/sesiones/youtube/', 'youtube'), ('/whatsapp/sesiones/linkedin/', 'linkedin')):
            with self.subTest(ruta=ruta):
                respuesta = self.cliente.get(ruta, {'criterio': 'café'})
                self.assertEqual(respuesta.status_code, 302)
                self.assertEqual(respuesta['Location'], f'/whatsapp/sesiones/?red={red}&criterio=caf%C3%A9')

    def test_post_y_ajax_siguen_en_la_pantalla_de_la_red(self):
        respuesta = self.cliente.post('/whatsapp/sesiones/instagram/', {'action': 'diagnostico', 'pk': '999999'})
        self.assertEqual(respuesta.json(), {'error': True, 'message': 'Cuenta no encontrada.'})
        respuesta = self.cliente.get('/whatsapp/sesiones/instagram/', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(respuesta.status_code, 200)

    def test_el_administrador_abre_la_pantalla_avanzada(self):
        jefe = _cliente_http(self.jefe)
        self.assertEqual(jefe.get('/whatsapp/sesiones/instagram/').status_code, 302)
        html = _sin_scripts(jefe.get('/whatsapp/sesiones/instagram/', {'avanzado': '1'}).content.decode())
        self.assertIn('id="btn-abrir-modal"', html)
        self.assertEqual(self.cliente.get('/whatsapp/sesiones/instagram/', {'avanzado': '1'}).status_code, 302)

    def test_el_tablero_elige_la_red_y_las_tarjetas_traen_las_acciones(self):
        html = self.cliente.get('/whatsapp/sesiones/', {'red': 'instagram'}).content.decode()
        self.assertRegex(html, r'class="conex-red-tab active" data-red="instagram"')
        self.assertNotRegex(html, r'class="conex-red-tab active" data-red="todas"')
        for accion in ('probar', 'diagnostico', 'delete'):
            self.assertIn(f'data-red-accion="{accion}" data-red-url="/whatsapp/sesiones/instagram/" data-id="{self.ig.pk}"', html)
        self.assertIn(f'data-red-accion="diagnostico" data-red-url="/whatsapp/sesiones/tiktok/" data-id="{self.tk.pk}"', html)
        self.assertNotIn('?avanzado=1', html)
        for vieja in ('href="/whatsapp/sesiones/instagram/"', 'href="/whatsapp/sesiones/tiktok/"', 'href="/whatsapp/sesiones/facebook/"'):
            self.assertNotIn(vieja, html)
        self.assertIn('/static/js/whatsapp/cuentas_red.js', html)

    @mock.patch('whatsapp.view_sesiones.canales_activos', return_value={
        'whatsapp_qr': True, 'whatsapp_api': True, 'instagram': True, 'messenger': True, 'tiktok': True})
    def test_la_ventana_unica_lleva_al_camino_de_clics(self, _canales):
        html = _cliente_http(self.jefe).get('/whatsapp/sesiones/').content.decode()
        self.assertIn('href="/instagram/oauth/inicio/" class="conex-btn conex-btn-primary" data-conectar-red', html)
        self.assertIn('href="/facebook/oauth/inicio/?desde=instagram" class="conex-btn conex-btn-light" data-conectar-red', html)
        self.assertIn('href="/facebook/oauth/inicio/?desde=facebook" class="conex-btn conex-btn-primary" data-conectar-red', html)
        self.assertIn('href="/tiktok/oauth/inicio/" class="conex-btn conex-btn-primary" data-conectar-red', html)
        for viejo in ('Pre-registra', 'Genera el Page Access Token', 'Ir a Cuentas de'):
            self.assertNotIn(viejo, html)
        self.assertIn('/whatsapp/sesiones/instagram/?avanzado=1', html)


class BandejasPorRedALaUnicaTest(SimpleTestCase):
    """Etapa 2b y lote integrar_permisos_red (2026-12-08): las conversaciones y comentarios por red solo redirigen (302,
    cualquier método) a la bandeja única; la vista de antes ya no se llama."""

    def test_cada_ruta_vieja_tiene_su_destino_unificado(self):
        from whatsapp import bandeja
        casos = {
            '/whatsapp/conversaciones/': '/conversaciones/whatsapp/abiertas/',
            '/whatsapp/conversaciones-caducadas/': '/conversaciones/whatsapp/caducadas/',
            '/whatsapp/conversaciones-finalizadas/': '/conversaciones/whatsapp/cerradas/',
            '/whatsapp/conversaciones-pendiente-reconexion/': '/conversaciones/whatsapp/por-reconectar/',
            '/instagram/conversaciones/': '/conversaciones/instagram/abiertas/',
            '/facebook/conversaciones-finalizadas/': '/conversaciones/facebook/cerradas/',
            '/tiktok/conversaciones/': '/conversaciones/tiktok/abiertas/',
            '/instagram/comentarios/': '/comentarios/instagram/', '/youtube/comentarios/': '/comentarios/youtube/',
            '/linkedin/comentarios/': '/comentarios/linkedin/', '/tiktok/comentarios/': '/comentarios/tiktok/',
            '/whatsapp/sesiones/instagram/': '', '/facebook/publicaciones/': '/publicaciones/facebook/',
            '/instagram/reglas-comentarios/': '/respuestas-automaticas/instagram/', '/whatsapp/contacto/': '',
        }
        for vieja, nueva in casos.items():
            self.assertEqual(bandeja.ruta_unificada(vieja), nueva, vieja)

    def test_solo_redirige_en_cualquier_metodo(self):
        from django.test import RequestFactory
        from whatsapp.bandeja import a_la_bandeja_unica
        vista = a_la_bandeja_unica
        fabrica = RequestFactory()
        respuesta = vista(fabrica.get('/instagram/conversaciones/', {'conv': 'abc'}))
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/conversaciones/instagram/abiertas/?conv=abc'))
        for peticion in (fabrica.get('/instagram/conversaciones/', {'action': 'load_conversations'}),
                         fabrica.get('/instagram/conversaciones/', HTTP_X_REQUESTED_WITH='XMLHttpRequest'),
                         fabrica.post('/instagram/conversaciones/', {'action': 'x'})):
            respuesta = vista(peticion)
            self.assertEqual(respuesta.status_code, 302)
            self.assertTrue(respuesta['Location'].startswith('/conversaciones/instagram/abiertas/'))
            self.assertNotEqual(respuesta.content, b'vista de siempre')

    def test_las_urls_por_red_solo_redirigen(self):
        from django.test import RequestFactory
        from django.urls import resolve
        casos = {'/whatsapp/conversaciones/': '/conversaciones/whatsapp/abiertas/',
                 '/instagram/conversaciones/': '/conversaciones/instagram/abiertas/',
                 '/facebook/comentarios/': '/comentarios/facebook/',
                 '/tiktok/conversaciones-finalizadas/': '/conversaciones/tiktok/cerradas/',
                 '/youtube/comentarios/': '/comentarios/youtube/', '/linkedin/comentarios/': '/comentarios/linkedin/'}
        for ruta, destino in casos.items():
            respuesta = resolve(ruta).func(RequestFactory().post(ruta, {'action': 'x'}))
            self.assertEqual((respuesta.status_code, respuesta['Location']), (302, destino), ruta)
