"""Pruebas de "Conectar" en ventana emergente (whatsapp/ventana_conectar.py). Sin red ni base de datos: la sesión de
Django es un diccionario y las credenciales están simuladas."""
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.http import HttpResponse, HttpResponseRedirect  # noqa: E402
from django.test import RequestFactory, SimpleTestCase  # noqa: E402

from facebook import view_login_meta  # noqa: E402
from whatsapp import cuentas_oauth as co  # noqa: E402
from whatsapp import ventana_conectar as vc  # noqa: E402
from whatsapp import view_cuentas_oauth as comunes  # noqa: E402

ARBOL = Path(settings.BASE_DIR)
ID = 'abc123def456'


class Sesion(dict):
    modified = False


def peticion(ruta='/tiktok/oauth/inicio/', consulta=None, sesion=None):
    req = RequestFactory().get(ruta, consulta or {})
    req.user = SimpleNamespace(pk=7, id=7, is_authenticated=True, is_active=True, is_superuser=False, is_staff=True)
    req.session = sesion if sesion is not None else Sesion()
    req._messages = mock.MagicMock()
    return req


def leer(ruta):
    return (ARBOL / ruta).read_text(encoding='utf-8')


class MarcaTest(SimpleTestCase):
    def test_solo_un_id_valido_marca_la_ventana_y_sin_el_se_borra(self):
        req = peticion(consulta={'ventana': ID})
        vc.marcar(req)
        self.assertEqual(vc.activa(req), ID)
        for malo in ('1', 'ABC123DEF', 'abc', 'a' * 33, '../x', ''):
            otra = peticion(consulta={'ventana': malo}, sesion=req.session)
            vc.marcar(otra)
            self.assertEqual(vc.activa(otra), '', malo)
            vc.marcar(peticion(consulta={'ventana': ID}, sesion=req.session))
        vc.marcar(peticion(sesion=req.session))
        self.assertNotIn(vc.CLAVE, req.session)

    def test_la_marca_vence(self):
        req = peticion()
        req.session[vc.CLAVE] = {'id': ID, 'creada': int(time.time()) - vc.VIGENCIA_SEG - 1}
        self.assertEqual(vc.activa(req), '')
        req.session[vc.CLAVE] = 'cualquier cosa'
        self.assertEqual(vc.activa(req), '')

    def test_sin_sesion_no_falla(self):
        req = RequestFactory().get('/', {'ventana': ID})
        vc.marcar(req)
        self.assertEqual(vc.activa(req), '')
        respuesta = HttpResponseRedirect('/whatsapp/sesiones/')
        self.assertIs(vc.entregar(req, respuesta), respuesta)


class EntregarTest(SimpleTestCase):
    def marcada(self):
        req = peticion(consulta={'ventana': ID})
        vc.marcar(req)
        return req

    def test_una_vuelta_a_mensajeria_cierra_la_ventana_y_lleva_a_la_pagina_de_origen(self):
        req = self.marcada()
        pagina = vc.entregar(req, HttpResponseRedirect('/facebook/oauth/elegir/'))
        html = pagina.content.decode()
        self.assertEqual(pagina.status_code, 200)
        self.assertEqual(pagina['Cache-Control'], 'no-store')
        self.assertIn('data-destino="/facebook/oauth/elegir/"', html)
        self.assertIn(f'data-ventana="{ID}"', html)
        self.assertIn(f'data-canal="{vc.CANAL}"', html)
        self.assertIn('href="/facebook/oauth/elegir/"', html)
        self.assertIn('/static/js/whatsapp/ventana_conectar.js?v1.0', html)
        self.assertNotIn(vc.CLAVE, req.session)
        segunda = HttpResponseRedirect('/whatsapp/sesiones/')
        self.assertIs(vc.entregar(req, segunda), segunda)

    def test_lo_que_va_a_la_red_o_fuera_sigue_en_la_ventana(self):
        for destino in ('https://www.tiktok.com/v2/auth/authorize/?x=1', '//malo.example/', 'http://malo.example/'):
            req = self.marcada()
            respuesta = HttpResponseRedirect(destino)
            self.assertIs(vc.entregar(req, respuesta), respuesta, destino)
            self.assertEqual(vc.activa(req), ID, destino)
        req = self.marcada()
        pagina = HttpResponse('pantalla')
        self.assertIs(vc.entregar(req, pagina), pagina)

    def test_sin_ventana_todo_sigue_igual(self):
        req = peticion()
        respuesta = HttpResponseRedirect('/tiktok/conectar/')
        self.assertIs(vc.entregar(req, respuesta), respuesta)


class VistasTest(SimpleTestCase):
    def test_inicio_de_oauth_sin_credenciales_en_ventana_cierra_y_deja_el_aviso(self):
        req = peticion(consulta={'ventana': ID})
        with mock.patch('seguridad.conexiones.credenciales_de', return_value={}):
            pagina = comunes.oauth_inicio(req, 'tiktok')
        self.assertEqual(pagina.status_code, 200)
        self.assertIn('data-destino="/tiktok/conectar/"', pagina.content.decode())
        req._messages.add.assert_called()

    def test_inicio_de_oauth_en_ventana_va_a_la_red_y_recuerda_la_ventana(self):
        req = peticion(consulta={'ventana': ID})
        with mock.patch('seguridad.conexiones.credenciales_de', return_value={'client_key': 'ck', 'client_secret': 'cs'}), \
                mock.patch('seguridad.conexiones.base_publica', return_value='https://mensajeria.ejemplo.com'), \
                mock.patch('seguridad.conexiones.red_habilitada', return_value=True):
            respuesta = comunes.oauth_inicio(req, 'tiktok')
        self.assertTrue(respuesta['Location'].startswith('https://www.tiktok.com/'))
        self.assertEqual(vc.activa(req), ID)

    def test_la_vuelta_de_oauth_en_ventana_entrega_el_resultado(self):
        req = peticion('/tiktok/oauth/callback/', {'error': 'access_denied'})
        req.session[vc.CLAVE] = {'id': ID, 'creada': int(time.time())}
        pagina = comunes.oauth_callback(req, 'tiktok')
        self.assertIn('data-destino="/tiktok/conectar/"', pagina.content.decode())
        self.assertIn('Cancelaste la conexión', req._messages.add.call_args[0][1])
        self.assertNotIn(vc.CLAVE, req.session)

    def test_la_vuelta_sin_ventana_sigue_como_antes(self):
        req = peticion('/tiktok/oauth/callback/', {'error': 'access_denied'})
        respuesta = comunes.oauth_callback(req, 'tiktok')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/tiktok/conectar/'))
        self.assertIsInstance(co.NOMBRE_RED['tiktok'], str)

    def test_error_de_meta_en_ventana_va_como_aviso_a_la_pagina_de_origen(self):
        req = peticion('/facebook/oauth/callback/')
        req.session[vc.CLAVE] = {'id': ID, 'creada': int(time.time())}
        respuesta = view_login_meta._error(req, 'instagram', 'Meta no autorizó la conexión.')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/whatsapp/sesiones/?red=instagram'))
        self.assertEqual(req._messages.add.call_args[0][1], 'Meta no autorizó la conexión.')
        pagina = vc.entregar(req, respuesta)
        self.assertIn('data-destino="/whatsapp/sesiones/?red=instagram"', pagina.content.decode())


class EstaticosTest(SimpleTestCase):
    def test_botones_de_conectar_y_reconectar_abren_la_ventana(self):
        for ruta in ('whatsapp/templates/whatsapp/sesiones/_elegir_red.html',
                     'whatsapp/templates/whatsapp/sesiones/_pane_facebook.html',
                     'whatsapp/templates/whatsapp/sesiones/_pane_instagram.html',
                     'whatsapp/templates/whatsapp/sesiones/_pane_tiktok.html',
                     'whatsapp/templates/whatsapp/sesiones/_acciones_red.html',
                     'whatsapp/templates/whatsapp/sesiones/_card.html',
                     'whatsapp/templates/whatsapp/sesiones/_verificar_cuenta.html'):
            self.assertIn('data-conectar-red', leer(ruta), ruta)
        self.assertIn('/static/js/whatsapp/cuentas_red.js?v1.2', leer('whatsapp/templates/whatsapp/sesiones/tablero.html'))

    def test_js_abre_centrada_con_respaldo_y_responde_solo_a_su_ventana(self):
        js = leer('static/js/whatsapp/cuentas_red.js')
        for pieza in ("window.open(url, 'fc_conectar_' + id", "'ventana=' + id", 'new BroadcastChannel(CANAL_VENTANA)',
                      'e.origin !== window.location.origin', '!ventanasAbiertas[datos.ventana]', 'if (!ventana) return false;',
                      "tipo: 'fc-conectar-red-recibido'", 'window.location.assign(destino)'):
            self.assertIn(pieza, js, pieza)
        ventana = leer('static/js/whatsapp/ventana_conectar.js')
        for pieza in ('new BroadcastChannel(nombreCanal)', 'window.opener.postMessage(mensaje, window.location.origin)',
                      'window.close()', 'window.location.replace(destino)'):
            self.assertIn(pieza, ventana, pieza)

    def test_sin_comentarios_ni_estilos_en_linea_ni_botones_de_borde(self):
        for ruta in ('whatsapp/templates/whatsapp/sesiones/ventana_conectar.html', 'static/js/whatsapp/ventana_conectar.js',
                     'static/css/whatsapp/ventana_conectar.css', 'static/js/whatsapp/cuentas_red.js'):
            texto = leer(ruta)
            for marca in ('<!--', '{#', '/*', '<style', 'style="', 'outline', '{% static', '#00cdff'):
                self.assertNotIn(marca, texto, (ruta, marca))
        self.assertNotIn('//', leer('static/js/whatsapp/ventana_conectar.js'))
