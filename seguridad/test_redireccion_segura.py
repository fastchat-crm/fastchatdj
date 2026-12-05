"""Redirección abierta: /notificaciones/?action=abrirUrl, `redirect_to` de Departamentos y de Agentes IA y `next_url`
solo llevan a rutas de este sitio (`seguridad.redireccion.url_interna`); los enlaces de una notificación no pueden ir
a "//otro.sitio". Base SQLite en memoria y Redis falso:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_redireccion_segura
"""
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from seguridad.html_seguro import sanear_notificacion  # noqa: E402
from seguridad.models import Notificacion  # noqa: E402
from seguridad.redireccion import url_interna  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402

URL = '/notificaciones/'
AJENAS = ('https://ajeno.com/robar', 'http://ajeno.com', '//ajeno.com', '///ajeno.com', '/\\ajeno.com', '\\\\ajeno.com',
          'https:ajeno.com', 'javascript:alert(1)', ' //ajeno.com', 'https://testserver.ajeno.com/')
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def leer(relativa):
    with open(os.path.join(settings.BASE_DIR, relativa), encoding='utf-8') as archivo:
        return archivo.read()


class UrlInternaTest(SimpleTestCase):
    def peticion(self, seguro=False):
        return RequestFactory().get('/', secure=seguro)

    def test_solo_rutas_de_este_sitio(self):
        peticion = self.peticion()
        for ajena in AJENAS + ('', None, '   '):
            self.assertEqual(url_interna(peticion, ajena), '/panel/', ajena)
        for propia in ('/whatsapp/conversaciones/?conv=abc', '/crm/centro-ia/#claves', 'http://testserver/panel/'):
            self.assertEqual(url_interna(peticion, propia), propia)
        self.assertEqual(url_interna(peticion, '//ajeno.com', por_defecto=''), '')

    @override_settings(URL_GENERAL='https://mensajeria.ejemplo.com')
    def test_acepta_el_dominio_de_url_general_y_en_https_exige_https(self):
        seguro = self.peticion(seguro=True)
        self.assertEqual(url_interna(seguro, 'https://mensajeria.ejemplo.com/whatsapp/conversaciones/?conv=1'),
                         'https://mensajeria.ejemplo.com/whatsapp/conversaciones/?conv=1')
        self.assertEqual(url_interna(seguro, 'http://mensajeria.ejemplo.com/x'), '/panel/')
        self.assertEqual(url_interna(seguro, 'https://ejemplo.com/x'), '/panel/')


class NotificacionesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = Usuario.objects.create(username='usuario_rs', email='u@ejemplo.com', is_staff=True,
                                             is_superuser=True)

    def setUp(self):
        aislar = mock.patch.object(estado_compartido, '_conexion', side_effect=ConnectionError('Redis aislado'))
        aislar.start()
        self.addCleanup(aislar.stop)
        push = mock.patch('pwa.notificaciones.enviar_push_usuario', create=True)
        push.start()
        self.addCleanup(push.stop)
        self.cliente = Client()
        self.cliente.force_login(self.usuario)

    def abrir(self, **parametros):
        return self.cliente.get(URL, {'action': 'abrirUrl', **parametros})

    def test_url_origen_ajena_va_al_panel_y_la_interna_si_redirige(self):
        for ajena in AJENAS:
            respuesta = self.abrir(urlOrigen=ajena)
            self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/panel/'), ajena)
        respuesta = self.abrir(urlOrigen='/whatsapp/conversaciones/?estado=abiertas')
        self.assertEqual(respuesta['Location'], '/whatsapp/conversaciones/?estado=abiertas')
        self.assertEqual(self.abrir()['Location'], '/panel/')

    def test_la_url_guardada_en_la_notificacion_tambien_se_valida(self):
        mala = Notificacion.objects.create(destinatario=self.usuario, titulo='x', cuerpo='x', url='https://ajeno.com/x')
        respuesta = self.abrir(id=mala.pk, urlOrigen='/crm/centro-ia/')
        self.assertEqual(respuesta['Location'], '/crm/centro-ia/')
        mala.refresh_from_db()
        self.assertTrue(mala.leido)
        doble = Notificacion.objects.create(destinatario=self.usuario, titulo='x', cuerpo='x', url='//ajeno.com')
        self.assertEqual(self.abrir(id=doble.pk)['Location'], '/panel/')
        buena = Notificacion.objects.create(destinatario=self.usuario, titulo='x', cuerpo='x',
                                            url='/whatsapp/conversaciones/?conv=tok')
        self.assertEqual(self.abrir(id=buena.pk, urlOrigen='https://ajeno.com')['Location'],
                         '/whatsapp/conversaciones/?conv=tok')

    @override_settings(URL_GENERAL='https://mensajeria.ejemplo.com')
    def test_los_enlaces_absolutos_del_propio_sitio_siguen_funcionando(self):
        propia = Notificacion.objects.create(destinatario=self.usuario, titulo='x', cuerpo='x',
                                             url='https://mensajeria.ejemplo.com/whatsapp/conversaciones/?conv=t')
        self.assertEqual(self.abrir(id=propia.pk)['Location'],
                         'https://mensajeria.ejemplo.com/whatsapp/conversaciones/?conv=t')

    def test_chequeos_de_django(self):
        from django.core.checks import run_checks
        from django.core.management.base import SystemCheckError
        errores = [m for m in run_checks() if m.is_serious()]
        if errores:
            raise SystemCheckError(errores)


class EnlacesDeNotificacionTest(SimpleTestCase):
    def test_un_href_que_empieza_por_dos_barras_se_elimina(self):
        for mala in ('//evil.com', '//evil.com/x', '/\\evil.com', 'javascript:alert(1)', 'https:///evil.com', '/'):
            salida = sanear_notificacion(f'<a href="{mala}">ver</a>')
            self.assertNotIn('href', salida, mala)
            self.assertIn('>ver</a>', salida)
        for buena in ('/crm/entrenamiento/', 'https://developers.facebook.com/apps/', 'http://ejemplo.com/x'):
            self.assertIn(f'href="{buena}"', sanear_notificacion(f'<a href="{buena}">ver</a>'), buena)


class OrigenesTest(SimpleTestCase):
    def test_cada_redirect_con_destino_de_fuera_pasa_por_url_interna(self):
        casos = {
            'seguridad/view_notificaciones.py': ("redirect(url_interna(request, request.GET.get('urlOrigen')))",
                                                 "url_interna(request, notificacion.url, por_defecto='')"),
            'crm/view_departamento_chatbot.py': ("url_interna(request, request.POST.get('redirect_to'), por_defecto='')",),
            'crm/view_mientrenamiento.py': ("'to': url_interna(request, request.POST.get('redirect_to'), por_defecto=''),",),
            'autenticacion/view_login.py': ("url = url_interna(request, request.POST.get('next_url'))",),
        }
        for ruta, fragmentos in casos.items():
            fuente = leer(ruta)
            for fragmento in fragmentos:
                self.assertIn(fragmento, fuente, ruta)
        self.assertNotIn("redirect(request.GET.get('urlOrigen')", leer('seguridad/view_notificaciones.py'))
        self.assertNotIn("'to': request.POST['redirect_to']", leer('crm/view_mientrenamiento.py'))
        self.assertEqual(leer('crm/view_mientrenamiento.py').count("'to': url_interna(request"), 2)
