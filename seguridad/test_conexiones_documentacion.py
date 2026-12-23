"""Conexiones de la plataforma: documentación oficial y paso a paso de cada credencial y trámite, "Probar conexión" en
LinkedIn y YouTube, y la línea "Funciona: Sí / No / No se pudo comprobar" en todas las redes. Sin llamar a las redes:
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_conexiones_documentacion
"""
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlsplit

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import SimpleTestCase, TestCase, override_settings  # noqa: E402

from seguridad import conexiones as cx, puesta_en_marcha as pm  # noqa: E402

BASE = Path(settings.BASE_DIR)
HOSTS_OFICIALES = {'developers.facebook.com', 'business.facebook.com', 'developers.tiktok.com',
                   'business-api.tiktok.com', 'learn.microsoft.com', 'www.linkedin.com', 'developers.google.com',
                   'support.google.com', 'docs.cloud.google.com'}
CAMPOS_META = ('app_id', 'app_secret', 'config_id', 'config_paginas', 'config_anuncios', 'business_id', 'system_user_id', 'system_user_token')
FILA_META = SimpleNamespace(app_id='123456789012345', app_secret='secreto-ficticio-de-app', config_id='',
                            business_id='', system_user_id='', system_user_token='', es_tech_provider=False,
                            fecha_modificacion=datetime.now() - timedelta(days=5), fecha_registro=datetime.now())
META = (FILA_META, FILA_META.app_id, FILA_META.app_secret, 'pantalla')
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def todos():
    """(red, tipo, nombre, documentación) de cada campo y cada trámite de las cuatro redes."""
    salida = [('meta', 'campo', nombre, cx.documentacion('meta', nombre)) for nombre in CAMPOS_META]
    for red, definicion in cx._DEFINICION.items():
        salida += [(red, 'campo', c['nombre'], cx.documentacion(red, c['nombre'])) for c in definicion['campos']]
        salida += [(red, 'tramite', t['clave'], cx.documentacion(red, t['clave'], tramite=True))
                   for t in definicion['tramites']]
    return salida


def prueba_guardada(resultado, pasos, ok=False):
    return {'conexion_youtube_prueba': json.dumps({'ok': ok, 'fecha': datetime.now().isoformat(timespec='seconds'),
                                                   'pasos': pasos, 'resultado': resultado})}


class DocumentacionTest(SimpleTestCase):
    def test_cada_campo_y_tramite_tiene_doc_url_https_oficial_y_de_3_a_6_pasos(self):
        filas = todos()
        self.assertEqual(len(filas), 8 + 4 + 4 + 4 + 3 + 5 + 3 + 8 + 2 + 2)
        for red, tipo, nombre, doc in filas:
            donde = f'{red} {tipo} {nombre}'
            partes = urlsplit(doc['doc_url'])
            self.assertEqual(partes.scheme, 'https', donde)
            self.assertIn(partes.hostname, HOSTS_OFICIALES, donde)
            self.assertTrue(3 <= len(doc['pasos']) <= 6, donde)
            for paso in doc['pasos']:
                self.assertTrue(paso.endswith('.') and len(paso) <= 160, (donde, paso))
                self.assertNotRegex(paso.lower(), r'\b(vos|tenés|podés|querés|pegalo|copialo|entrá|andá)\b', donde)
        generales = {(r, n) for r, _t, n, d in filas if d['doc_general']}
        self.assertEqual(generales, {('meta', 'business_id'), ('tiktok', 'business_app_id'),
                                     ('tiktok', 'business_secret'), ('tiktok', 'mensajeria_beta')})

    def test_los_datos_viven_solo_en_conexiones_py(self):
        urls = {d['doc_url'] for *_r, d in todos()}
        for nombre in ('_red.html', '_documentacion.html', '_baileys.html', 'panel.html'):
            plantilla = BASE / 'templates/seguridad/conexiones' / nombre
            texto = plantilla.read_text()
            for url in urls:
                self.assertNotIn(url, texto, plantilla.name)

    def test_las_vistas_llevan_la_documentacion(self):
        youtube = cx._red('youtube', {}, META, 'https://ejemplo.invalid', completa=True)
        campo = youtube['credenciales']['grupos'][0]['campos'][0]
        self.assertEqual((campo['nombre'], campo['doc_url']), ('client_id', 'https://support.google.com/cloud/answer/15549257'))
        self.assertTrue(all(t['doc_url'] and t['pasos'] for t in youtube['tramites']))
        meta = cx._red('meta', {}, META, 'https://ejemplo.invalid', completa=True)
        self.assertEqual([c['nombre'] for c in meta['credenciales']['grupos'][0]['campos']], list(CAMPOS_META))
        self.assertTrue(all(c['doc_url'] for c in meta['credenciales']['grupos'][0]['campos']))

    def test_plantilla_con_enlace_en_pestana_nueva_y_desplegable(self):
        for red in ('youtube', 'meta', 'tiktok', 'linkedin'):
            datos = cx._red(red, {}, META, 'https://ejemplo.invalid', completa=True)
            html = render_to_string('seguridad/conexiones/_red.html', {'red': datos, 'redes': [datos], 'activa': red})
            self.assertIn('Cómo obtenerlo (documentación oficial)', html, red)
            if red != 'meta':
                self.assertIn('Cómo hacerlo (documentación oficial)', html, red)
            self.assertIn('<summary>Paso a paso</summary>', html, red)
            self.assertIn('target="_blank" rel="noopener noreferrer"', html, red)
            self.assertNotRegex(html, r'btn-outline|00cdff|bg-info')
        tarjeta = render_to_string('seguridad/conexiones/_documentacion.html', {'doc': cx.documentacion('meta', 'business_id')})
        self.assertIn('documentación oficial): página general', tarjeta)
        css = (BASE / 'static/css/seguridad/conexiones.css').read_text()
        self.assertIn('#cx .cx-pasos > summary', css)
        self.assertNotRegex(css, r'/\*|00cdff')
        self.assertIn('/static/css/seguridad/conexiones.css?v2.5',
                      (BASE / 'templates/seguridad/conexiones/panel.html').read_text())


class ProbarTest(TestCase):
    def setUp(self):
        cache.clear()
        self.datos = {'client_id': 'cliente-ficticio.apps', 'client_secret': 'secreto-ficticio-123'}
        parche = mock.patch.object(cx, 'credenciales_de', return_value=self.datos)
        parche.start()
        self.addCleanup(parche.stop)
        red = mock.patch('requests.get', return_value=SimpleNamespace(
            status_code=302, text='', headers={'Location': 'https://accounts.google.com/v3/signin/identifier'}))
        self.get = red.start()
        self.addCleanup(red.stop)

    def con_base(self):
        return override_settings(URL_GENERAL='https://ejemplo.invalid', BASE_URL_PRODUCCION='https://ejemplo.invalid',
                                 VERIFICACION_DOMINIO_DIR='/nonexistent/verificacion_dominio')

    def token(self, error, estado=400, descripcion=''):
        cuerpo = {'error': error, 'error_description': descripcion} if error else {}
        return mock.patch('requests.post', return_value=SimpleNamespace(status_code=estado, json=lambda: cuerpo))

    def test_comprobacion_indirecta_del_secreto_en_google_y_linkedin(self):
        casos = (('youtube', 'invalid_grant', '', 'ok', True), ('youtube', 'invalid_client', '', 'falta', False),
                 ('youtube', 'redirect_uri_mismatch', '', 'falta', False), ('youtube', '', '', 'aviso', False),
                 ('linkedin', 'invalid_grant', '', 'ok', True),
                 ('linkedin', 'invalid_request', 'Unable to retrieve access token: authorization code not found', 'ok',
                  True),
                 ('linkedin', 'invalid_client_id', 'Client authentication failed', 'falta', False),
                 ('linkedin', 'invalid_client', '', 'falta', False),
                 ('linkedin', 'invalid_redirect_uri', '', 'aviso', False))
        for red, error, descripcion, estado, comprobado in casos:
            with self.con_base(), self.token(error, descripcion=descripcion) as post:
                paso, secreto = cx._paso_secreto(red, self.datos)
            self.assertEqual((paso['estado'], secreto), (estado, comprobado), (red, error))
            self.assertIn('comprobación indirecta', paso['texto'])
            self.assertEqual(post.call_args[0][0], cx.URL_TOKEN[red])
            self.assertEqual(post.call_args[1]['data']['code'], cx.CODIGO_INVENTADO)
            self.assertNotIn(self.datos['client_secret'], json.dumps(paso))
        import requests
        with self.con_base(), mock.patch('requests.post', side_effect=requests.ConnectionError('url?client_secret=x')):
            paso, secreto = cx._paso_secreto('linkedin', self.datos)
        self.assertEqual((paso['estado'], secreto), ('aviso', False))
        self.assertNotIn('client_secret', json.dumps(paso))

    def test_si_sin_secreto_comprobado_lo_aclara(self):
        sin = cx._ultima_prueba('linkedin', {'conexion_linkedin_prueba': json.dumps(
            {'ok': True, 'fecha': datetime.now().isoformat(timespec='seconds'), 'pasos': [], 'resultado': cx.SI,
             'secreto_comprobado': False})})
        self.assertEqual(sin['funciona_texto'], 'Funciona: Sí con las cuentas actuales; la clave secreta no se comprobó')
        con = cx._ultima_prueba('linkedin', {'conexion_linkedin_prueba': json.dumps(
            {'ok': True, 'fecha': datetime.now().isoformat(timespec='seconds'), 'pasos': [], 'resultado': cx.SI,
             'secreto_comprobado': True})})
        self.assertEqual(con['funciona_texto'], 'Funciona: Sí')

    def test_linkedin_sin_cuenta_no_se_puede_afirmar_que_funciona(self):
        with self.con_base(), self.token('invalid_grant'):
            correcta, pasos, resultado, extra = cx._probar_oauth('linkedin', {})
        self.assertEqual(self.get.call_count, 1)
        self.assertFalse(self.get.call_args[1]['allow_redirects'])
        self.assertEqual((correcta, resultado, extra), (False, cx.SIN_COMPROBAR, {'secreto_comprobado': True}))
        self.assertEqual([(p['estado'], p['detalle']) for p in pasos[-2:]],
                         [('aviso', cx.SIN_CUENTA_OAUTH['linkedin'])] * 2)
        self.assertIn('Conecta una página de LinkedIn para terminar la comprobación', cx.SIN_CUENTA_OAUTH['linkedin'])

    def test_sin_cuenta_conectada_no_se_puede_afirmar_que_funciona(self):
        with self.con_base(), self.token('invalid_grant'):
            correcta, pasos, resultado, _extra = cx._probar_oauth('youtube', {})
        self.assertEqual((correcta, resultado), (False, cx.SIN_COMPROBAR))
        self.assertEqual(pasos[3]['detalle'], cx.SIN_CUENTA_OAUTH['youtube'])
        self.assertIn('Conecta un canal de YouTube para terminar la comprobación', pasos[3]['detalle'])

    def test_con_cuenta_conectada_funciona_y_los_errores_van_enmascarados(self):
        from whatsapp.cuentas_oauth import ErrorRed
        from whatsapp.models import ConfigOAuthRed, SesionWhatsApp
        from core import crypto
        original = getattr(settings._wrapped, 'SECRET_KEY', '')
        settings.SECRET_KEY = original or 'clave-ficticia-de-pruebas'
        crypto._FERNET = None

        def restaurar():
            settings.SECRET_KEY = original
            crypto._FERNET = None
        self.addCleanup(restaurar)
        sesion = SesionWhatsApp.objects.create(nombre='Canal demo', session_id='yt-demo', proveedor='youtube',
                                               estado='conectado', activo=True)
        ConfigOAuthRed.objects.create(sesion=sesion, red='youtube', cuenta_id='UCdemo', access_token='ya29.ficticio')
        with self.con_base(), self.token('invalid_grant'), \
                mock.patch('whatsapp.cuentas_oauth.token_vigente', return_value='ya29.ficticio'), \
                mock.patch('youtube.servicio.ServicioYouTube.comprobar', return_value={'nombre': 'Canal demo'}):
            correcta, pasos, resultado, extra = cx._probar_oauth('youtube', {})
        self.assertEqual((correcta, resultado, extra), (True, cx.SI, {'secreto_comprobado': True}))
        self.assertIn('Canal demo', pasos[3]['detalle'])
        self.assertIn('Se probó con la cuenta «Canal demo», de un cliente.', pasos[3]['detalle'])
        from django.contrib.auth import get_user_model
        jefe = get_user_model().objects.create(username='jefe-demo', is_superuser=True, is_staff=True, is_active=True)
        propia = SesionWhatsApp.objects.create(nombre='Canal propio', session_id='yt-propio', proveedor='youtube',
                                               estado='conectado', activo=True, usuario=jefe)
        ConfigOAuthRed.objects.create(sesion=propia, red='youtube', cuenta_id='UCpropio', access_token='ya29.propio')
        with self.con_base(), self.token(''), \
                mock.patch('whatsapp.cuentas_oauth.token_vigente', return_value='ya29.propio'), \
                mock.patch('youtube.servicio.ServicioYouTube.comprobar', return_value={'nombre': 'Canal propio'}):
            correcta, pasos, resultado, extra = cx._probar_oauth('youtube', {})
        self.assertEqual((resultado, extra), (cx.SIN_COMPROBAR, {'secreto_comprobado': False}))
        self.assertIn('Se probó con la cuenta «Canal propio» de la administración.', pasos[3]['detalle'])
        error = ErrorRed('Vuelve a conectar la cuenta. access_token=ya29.secreto', estado=401, reconectar=True)
        with self.con_base(), self.token('invalid_grant'), \
                mock.patch('whatsapp.cuentas_oauth.token_vigente', side_effect=error):
            correcta, pasos, resultado, _extra = cx._probar_oauth('youtube', {})
        self.assertEqual(resultado, cx.NO)
        self.assertNotIn('ya29.secreto', json.dumps(pasos))

    def test_resultado_guardado_y_linea_grande(self):
        guardado = {}
        with self.con_base(), mock.patch.object(cx, '_filas', return_value={}), \
                mock.patch.object(cx, '_guardar_fila', side_effect=lambda c, v, e: guardado.update({c: v})), \
                self.token('invalid_client', 401):
            resultado = cx.probar_conexion('youtube')
        self.assertEqual(resultado['resultado'], cx.NO)
        ultima = cx._ultima_prueba('youtube', guardado)
        self.assertEqual(ultima['funciona_texto'], 'Funciona: No')
        self.assertEqual(ultima['falta'], 'Google no aceptó el Client ID o el secreto. Revísalos en Credenciales.')
        self.assertEqual(ultima['doc_url'], 'https://support.google.com/cloud/answer/15549257')
        red = cx._red('youtube', guardado, META, 'https://ejemplo.invalid', completa=True)
        html = render_to_string('seguridad/conexiones/_red.html', {'red': red, 'redes': [red], 'activa': 'youtube'})
        self.assertIn('cx-funciona cx-funciona-no', html)
        self.assertIn('<b>Qué falta:</b>', html)
        self.assertIn('Cómo resolverlo (documentación oficial)', html)
        sin = cx._ultima_prueba('youtube', prueba_guardada(cx.SIN_COMPROBAR, [
            {'texto': 'Consulta', 'estado': 'aviso', 'detalle': cx.SIN_CUENTA}]))
        self.assertEqual((sin['funciona_texto'], sin['motivo'], sin['doc_url']),
                         ('No se pudo comprobar', cx.SIN_CUENTA, ''))
        si = cx._ultima_prueba('youtube', prueba_guardada(cx.SI, [], ok=True))
        self.assertEqual(si['funciona_texto'], 'Funciona: Sí')
        antigua = cx._ultima_prueba('meta', {'conexion_meta_prueba': json.dumps(
            {'ok': True, 'fecha': datetime.now().isoformat(timespec='seconds'), 'pasos': []})})
        self.assertEqual(antigua['resultado'], cx.SI)
        nueva = cx._red('tiktok', {}, META, 'https://ejemplo.invalid', completa=True)
        html = render_to_string('seguridad/conexiones/_red.html', {'red': nueva, 'redes': [nueva], 'activa': 'tiktok'})
        self.assertIn('Todavía no se probó: pulsa Probar conexión.', html)

    def test_meta_y_tiktok_sin_respuesta_de_la_red_es_no_se_pudo_comprobar(self):
        self.assertEqual(cx._resultado_de(False, [cx._paso('App', 'falta', cx.FALLO_DE_RED['red'])]), cx.SIN_COMPROBAR)
        self.assertEqual(cx._resultado_de(False, [cx._paso('App', 'falta', 'Meta rechazó la app.')]), cx.NO)
        self.assertEqual(cx._resultado_de(True, []), cx.SI)

    def test_freno_de_15_segundos_por_red(self):
        self.assertTrue(cx.freno_de_prueba('linkedin'))
        self.assertFalse(cx.freno_de_prueba('linkedin'))
        self.assertTrue(cx.freno_de_prueba('youtube'))
        self.assertEqual(cx.FRENO_PRUEBA_SEG, 15)

    def test_las_cuatro_redes_tienen_prueba(self):
        self.assertEqual(set(cx._PRUEBAS), {'meta', 'tiktok', 'linkedin', 'youtube'})
        self.assertTrue(all(cx.PRUEBA_AUTOMATICA.get(r) for r in cx._PRUEBAS))

    def test_la_descripcion_de_la_prueba_va_en_lenguaje_llano(self):
        jerga = re.compile(r'GET |endpoint|invalid_|RFC|webhook|token|/\{|canje|cuota|\bcanal|sesión|\bvos\b|podés|tenés',
                           re.IGNORECASE)
        for red, texto in cx.PRUEBA_AUTOMATICA.items():
            self.assertNotRegex(texto, jerga, red)
            self.assertLessEqual(len(texto), 400, red)
        self.assertIn('que la app está preparada para recibir los mensajes nuevos', cx.PRUEBA_AUTOMATICA['meta'])
        self.assertNotIn('la app recibe los mensajes', cx.PRUEBA_AUTOMATICA['meta'])
        self.assertIn('el Client key y el Client secret de Producción y de Sandbox', cx.PRUEBA_AUTOMATICA['tiktok'])
        self.assertIn('No publica ni cambia nada en TikTok.', cx.PRUEBA_AUTOMATICA['tiktok'])
        for red in ('linkedin', 'youtube'):
            texto = cx.PRUEBA_AUTOMATICA[red]
            self.assertIn('que el Client ID y el secreto son correctos, sin entrar a ninguna cuenta.', texto, red)
            self.assertIn('primero una de la administración', texto, red)
            self.assertIn('queda marcada para que la vuelvas a conectar. No publica nada.', texto, red)
        self.assertIn('gasta una parte mínima del límite diario de YouTube', cx.PRUEBA_AUTOMATICA['youtube'])
        for red, texto in cx.PRUEBA_AUTOMATICA.items():
            self.assertNotRegex(texto, r'recibe los mensajes|garantiza|siempre funciona', red)

    def test_whatsapp_qr_dice_si_funciona_y_cuantos_numeros_hay(self):
        from whatsapp.models import SesionWhatsApp
        for i in range(2):
            SesionWhatsApp.objects.create(nombre=f'QR {i}', session_id=f'qr-{i}', proveedor='baileys',
                                          estado='conectado', activo=True)
        SesionWhatsApp.objects.create(nombre='QR caída', session_id='qr-x', proveedor='baileys', estado='desconectado')
        with mock.patch.object(cx, '_salud_baileys', return_value=cx._servicio_baileys(True, 'En marcha.')), \
                mock.patch.object(cx, '_latido_baileys', return_value=None):
            estado = cx.estado_baileys(True)
        self.assertEqual((estado['funciona'], estado['funciona_texto'], estado['numeros']), (cx.SI, 'Funciona: Sí', 2))
        html = render_to_string('seguridad/conexiones/_baileys.html', {'baileys': estado})
        self.assertIn('Funciona: Sí', html)
        self.assertIn('2 números conectados', html)
        with mock.patch.object(cx, '_salud_baileys', return_value=cx._servicio_baileys(False, 'No responde.')), \
                mock.patch.object(cx, '_latido_baileys', return_value=None):
            caido = cx.estado_baileys(True)
        self.assertEqual((caido['funciona_texto'], caido['falta']),
                         ('Funciona: No', 'Servicio de WhatsApp QR (Node): No responde.'))

    def test_puesta_en_marcha_trata_sin_comprobar_como_por_revisar(self):
        red = {'clave': 'linkedin', 'credenciales': {'completas': True, 'ilegible': False}, 'comprobacion': [],
               'prueba': {'automatica': True, 'ultima': {'ok': False, 'fecha': datetime.now(), 'vencida': False,
                                                          'resultado': cx.SIN_COMPROBAR, 'motivo': cx.SIN_CUENTA,
                                                          'pasos': []}}}
        fila = pm.capacidad_red([d for d in pm.REDES if d[0] == 'linkedin'][0], red, None)
        self.assertEqual(fila['estado'], pm.REVISAR)
        self.assertIn('conecta una cuenta primero', fila['falta'])

    def test_chequeos_de_django(self):
        from django.core.checks import run_checks
        from django.core.management.base import SystemCheckError
        errores = [m for m in run_checks() if m.is_serious()]
        if errores:
            raise SystemCheckError(errores)

    def test_sin_comentarios_en_plantillas_nuevas(self):
        texto = (BASE / 'templates/seguridad/conexiones/_documentacion.html').read_text()
        self.assertFalse(re.search(r'<!--|\{#', texto))
