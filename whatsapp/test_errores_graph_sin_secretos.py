"""Segundo lote de errores de Graph sin token ni App Secret: foto de perfil y plantillas, conexión por OAuth y alta
manual, pantallas del superusuario, CAPI, API REST y el filtro de registros. Sin base de datos y sin llamar a Meta:
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_errores_graph_sin_secretos
"""
import io
import logging
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

import requests  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import RequestFactory, SimpleTestCase  # noqa: E402

from whatsapp.test_diagnostico_sin_secretos import APP_ID, SECRETO, TOKEN, SinSecretos, caida  # noqa: E402

SECRETO_HEX = '0123456789abcdef0123456789abcdef'
FUGAS_HEX = (SECRETO_HEX, TOKEN)


def respuesta_ok(datos, contenido=b''):
    return SimpleNamespace(status_code=200, json=lambda: datos, text='', content=contenido,
                           headers={'Content-Type': 'image/png'}, raise_for_status=lambda: None)


def config_meta():
    return SimpleNamespace(access_token=TOKEN, phone_number_id='1001', waba_id='2002')


class FotoYPlantillaTest(SinSecretos):
    def test_foto_de_perfil_devuelve_un_texto_fijo_en_el_json(self):
        from whatsapp import meta_foto_perfil_view as vista
        sesion = SimpleNamespace(session_id='s1', config_meta=config_meta())
        pedido = RequestFactory().post('/whatsapp/sesiones/1/profile-picture/', {
            'foto': SimpleUploadedFile('foto.png', b'\x89PNG\r\n\x1a\n' + b'0' * 64, content_type='image/png')})
        pedido.user = SimpleNamespace(is_authenticated=True, is_superuser=True, is_staff=True, pk=1)
        with mock.patch.object(vista.SesionWhatsApp.objects, 'filter') as filtro, \
                mock.patch('seguridad.perfiles.respuesta_por_perfil', return_value=None), \
                mock.patch.object(vista.MetaWhatsAppService, '_get_config', return_value=config_meta()):
            filtro.return_value.first.return_value = sesion
            respuesta = vista.meta_actualizar_foto_perfil(pedido, 1)
        texto = self.respuesta(respuesta, 'foto de perfil')
        self.assertIn('No se pudo subir el archivo a Meta (ConnectionError).', texto)

    def test_paso_tres_de_la_foto_no_repite_la_excepcion(self):
        from meta.whatsapp import MetaWhatsAppService
        servicio = MetaWhatsAppService()
        with mock.patch.object(servicio, '_get_config', return_value=config_meta()), \
                mock.patch.object(servicio, '_resumable_upload', return_value={'success': True, 'handle': 'h'}):
            resultado = servicio.actualizar_foto_perfil('s1', b'abc', 'image/png')
        self.assertIn('ConnectionError', self.limpio(resultado, 'paso 3'))

    def test_plantilla_con_encabezado_no_muestra_el_token(self):
        from meta.whatsapp import MetaWhatsAppService
        plantilla = SimpleNamespace(header_contenido='https://ejemplo.invalid/foto.png', header_tipo='IMAGE',
                                    config_meta=config_meta())
        with mock.patch('requests.get', return_value=respuesta_ok({}, b'imagen')):
            with self.assertRaises(ValueError) as error:
                MetaWhatsAppService()._ejemplo_header_handle(plantilla)
        self.assertIn('ConnectionError', self.limpio(str(error.exception), 'plantilla'))

    def test_descarga_del_ejemplo_solo_dice_el_tipo(self):
        from meta.whatsapp import MetaWhatsAppService
        plantilla = SimpleNamespace(header_contenido='https://ejemplo.invalid/foto.png', header_tipo='IMAGE',
                                    config_meta=config_meta())
        with self.assertRaises(ValueError) as error:
            MetaWhatsAppService()._ejemplo_header_handle(plantilla)
        self.assertTrue(str(error.exception).endswith(': ConnectionError.'))
        self.limpio(str(error.exception), 'descarga')


class ConexionTest(SinSecretos):
    def test_callback_de_oauth_registra_solo_el_tipo(self):
        from whatsapp import meta_oauth_view as vista
        pedido = RequestFactory().get('/whatsapp/meta/oauth/callback/', {'code': 'c', 'state': 'e'})
        pedido.session = {'meta_oauth_state': 'e', 'meta_oauth_user_id': 1}
        fallo = requests.ConnectionError(f'/oauth/access_token?client_secret={SECRETO}&fb_exchange_token={TOKEN}')
        llamadas = [respuesta_ok({'access_token': TOKEN}), fallo, fallo]

        def get(*_a, **_k):
            siguiente = llamadas.pop(0)
            if isinstance(siguiente, Exception):
                raise siguiente
            return siguiente

        with mock.patch('autenticacion.models.Usuario.objects') as usuarios, \
                mock.patch.object(vista, '_creds_meta', return_value=(APP_ID, SECRETO)), \
                mock.patch('requests.get', side_effect=get), \
                self.assertLogs('whatsapp.meta_oauth_view', logging.WARNING) as registro:
            usuarios.get.return_value = SimpleNamespace(id=1)
            respuesta = vista.meta_oauth_callback(pedido)
        self.respuesta(respuesta, 'popup')
        self.limpio(registro.output, 'log oauth')
        self.assertEqual(len(registro.output), 2)
        self.assertIn('debug_token fallo: ConnectionError', registro.output[1])

    def test_alta_manual_registra_solo_el_tipo(self):
        from whatsapp.meta_manual_view import _validar_con_graph
        with self.assertLogs('whatsapp.meta_manual_view', logging.WARNING) as registro:
            resultado = _validar_con_graph('2002', '1001', TOKEN)
        self.assertFalse(resultado['ok'])
        self.limpio(resultado, 'alta manual')
        self.limpio(registro.output, 'log alta manual')
        self.assertIn('ConnectionError', registro.output[0])


class SuperusuarioTest(SinSecretos):
    def test_autodetectar_meta(self):
        from meta.autodetect import auto_detectar_meta
        self.assertIn('ConnectionError', self.limpio(auto_detectar_meta(APP_ID, SECRETO, TOKEN), 'app'))
        app = respuesta_ok({'name': 'App'})
        with mock.patch('requests.get', side_effect=lambda url, params=None, **_k: app if (params or {}).get(
                'fields', '').startswith('id,name,namespace') else caida()):
            resultado = auto_detectar_meta(APP_ID, SECRETO, TOKEN)
        self.assertIn('System User Token (ConnectionError)', self.limpio(resultado, 'token del sistema'))

    def test_validar_credenciales(self):
        from meta.validacion import validar_credenciales
        self.assertIn('ConnectionError', self.limpio(validar_credenciales(APP_ID, SECRETO, '', '', TOKEN, ''), 'app'))
        app = respuesta_ok({'id': APP_ID, 'name': 'App'})
        token = respuesta_ok({'data': {'is_valid': True, 'scopes': [], 'user_id': '7'}})

        def get(url, **_k):
            if url.endswith(f'/{APP_ID}'):
                return app
            if url.endswith('/debug_token'):
                return token
            return caida()

        with mock.patch('requests.get', side_effect=get):
            checks = validar_credenciales(APP_ID, SECRETO, '3003', '7', TOKEN, '4004')
        texto = self.limpio(checks, 'checks')
        self.assertGreaterEqual(texto.count('Error de red (ConnectionError)'), 3)
        with mock.patch('requests.get', side_effect=lambda url, **_k: app if url.endswith(f'/{APP_ID}') else caida()):
            self.limpio(validar_credenciales(APP_ID, SECRETO, '', '', TOKEN, ''), 'token')

    def test_detalle_tecnico_del_superusuario_va_enmascarado(self):
        from core.errores_usuario import mensaje_de_error
        pedido = RequestFactory().post('/x/')
        pedido.user = SimpleNamespace(is_superuser=True, pk=1)
        fallo = requests.ConnectionError(f'/debug_token?input_token={TOKEN}&access_token={APP_ID}|{SECRETO_HEX}')
        with self.assertLogs('core.errores_usuario', logging.ERROR):
            texto = mensaje_de_error(pedido, fallo)
        self.assertIn('Detalle técnico: ConnectionError:', texto)
        for fuga in FUGAS_HEX:
            self.assertNotIn(fuga, texto)

    def test_capi_guarda_y_devuelve_el_error_enmascarado(self):
        from meta import capi
        evento = SimpleNamespace(id=7, error='', save=lambda **_k: None)
        conv = SimpleNamespace(id=1, sesion_id=1, ctwa_clid='c', ad_id='', campaign_id='', origen_canal='whatsapp',
                               referral_source_url='')
        pixel = SimpleNamespace(pixel_id='9', access_token=TOKEN, test_event_code='')
        with mock.patch.object(capi, '_resolver_pixel', return_value=pixel), \
                mock.patch.object(capi, '_build_user_data', return_value={'ctwa_clid': 'c'}), \
                mock.patch.object(capi.EventoCAPI, 'objects') as objetos, \
                self.assertLogs('meta.capi', logging.ERROR):
            objetos.create.return_value = evento
            resultado = capi.enviar_evento(conv, 'Lead')
        self.assertFalse(resultado['success'])
        self.assertTrue(evento.error.startswith('ConnectionError: '))
        self.limpio(evento.error, 'EventoCAPI.error')
        self.limpio(resultado, 'capi')

    def test_api_rest_devuelve_un_texto_fijo(self):
        from whatsapp import api_rest

        def vista(_pedido):
            caida()

        with mock.patch.object(api_rest, '_autorizar', return_value=None), \
                self.assertLogs('whatsapp.api_rest', logging.ERROR):
            respuesta = api_rest.api_endpoint(vista)(RequestFactory().get('/api/v1/x/'))
        self.assertEqual(respuesta.status_code, 500)
        self.assertEqual(self.respuesta(respuesta, 'api'), '{"error": "error_interno (ConnectionError)"}')


class EnmascararTest(SimpleTestCase):
    def test_patrones_nuevos(self):
        from whatsapp.cuentas_oauth import enmascarar
        for texto in (f'app_secret={SECRETO_HEX}', f'appsecret_proof={SECRETO_HEX}&x=1',
                      f'url {APP_ID}|{SECRETO_HEX} fin', f'url /x?y={APP_ID}%7C{SECRETO_HEX}'):
            self.assertNotIn(SECRETO_HEX, enmascarar(texto), texto)
        self.assertEqual(enmascarar(f'clave {APP_ID}|{SECRETO_HEX}.'), 'clave ***.')
        self.assertEqual(len(enmascarar('a' * 900)), 500)

    def test_enmascarar_no_se_come_las_llaves_del_json(self):
        from whatsapp.cuentas_oauth import enmascarar
        self.assertEqual(enmascarar('{"error":{"code":190,"error_subcode":463}}'),
                         '{"error":{"code":***,"error_subcode":***}}')
        self.assertEqual(enmascarar(f'{{"access_token":"{TOKEN}"}}'), '{"access_token":"***"}')


class PatronesDeRegistroTest(SimpleTestCase):
    def tapar(self, texto):
        from whatsapp.cuentas_oauth import _SECRETOS_REGISTRO, _tapar
        return _tapar(texto, _SECRETOS_REGISTRO)

    def test_codigos_de_meta_baileys_y_voz_siguen_visibles(self):
        for texto in ('Meta respondió status_code=400',
                      'Meta: {"error":{"message":"Error validating access token","type":"OAuthException",'
                      '"code":190,"error_subcode":463,"fbtrace_id":"AbC123"}}',
                      "Baileys: {'reason': 'loggedOut', 'statusCode': 401, 'willReconnect': False}",
                      'HS: SESION s1 disconnected reason=loggedOut code=401 ',
                      '[voz] WS Twilio cerrado code=1000',
                      'token=123 expira en 5184000',
                      'if r.status_code != 200 and token_valido:'):
            self.assertEqual(self.tapar(texto), texto)

    def test_tokens_y_secretos_se_tapan(self):
        casos = {
            f'/v21.0/debug_token?input_token={TOKEN}&access_token={APP_ID}%7C{SECRETO_HEX}':
                '/v21.0/debug_token?input_token=***&access_token=***',
            f'/oauth/access_token?client_id=1&client_secret={SECRETO}&code=AQBx-1_2&redirect_uri=x':
                '/oauth/access_token?client_id=1&client_secret=***&code=***&redirect_uri=x',
            f'{{"access_token": "{TOKEN}", "token_type": "bearer"}}': '{"access_token": "***", "token_type": "bearer"}',
            f'app_secret={SECRETO_HEX} appsecret_proof={SECRETO_HEX}': 'app_secret=*** appsecret_proof=***',
            f'Authorization: Bearer {TOKEN}': 'Authorization: Bearer ***',
            f'clave {APP_ID}|{SECRETO_HEX}.': 'clave ***.',
            f'fb_exchange_token={TOKEN}&x=1': 'fb_exchange_token=***&x=1',
        }
        for texto, esperado in casos.items():
            self.assertEqual(self.tapar(texto), esperado)


class FiltroRegistrosTest(SimpleTestCase):
    def test_el_filtro_tapa_mensaje_y_traza_de_logger_exception(self):
        from whatsapp.cuentas_oauth import FiltroSinSecretos, instalar_filtro_sin_secretos
        salida = io.StringIO()
        handler = logging.StreamHandler(salida)
        handler.setFormatter(logging.Formatter('%(levelname)s %(message)s'))
        registrador = logging.getLogger('prueba.filtro_sin_secretos')
        registrador.addHandler(handler)
        registrador.propagate = False
        self.addCleanup(registrador.removeHandler, handler)
        instalar_filtro_sin_secretos()
        instalar_filtro_sin_secretos()
        self.assertEqual(sum(isinstance(f, FiltroSinSecretos) for f in handler.filters), 1)
        try:
            caida()
        except requests.ConnectionError as ex:
            registrador.exception('Falló Graph: %s', ex)
        texto = salida.getvalue()
        self.assertIn('Traceback', texto)
        self.assertIn('ConnectionError', texto)
        self.assertIn('input_token=***', texto)
        for fuga in (TOKEN, SECRETO, f'{APP_ID}%7C'):
            self.assertNotIn(fuga, texto)

    def test_el_filtro_deja_visibles_los_codigos_del_registro(self):
        from whatsapp.cuentas_oauth import FiltroSinSecretos
        registro = logging.LogRecord('x', logging.WARNING, __file__, 1, 'Meta %s: %s', (
            'status_code=400', '{"error":{"code":190,"error_subcode":463}}'), None)
        FiltroSinSecretos().filter(registro)
        self.assertEqual(registro.getMessage(), 'Meta status_code=400: {"error":{"code":190,"error_subcode":463}}')

    def test_ready_instala_el_filtro_en_el_handler_de_ultimo_recurso(self):
        from whatsapp.cuentas_oauth import FiltroSinSecretos
        self.assertTrue(any(isinstance(f, FiltroSinSecretos) for f in logging.lastResort.filters))


class ChequeosTest(SimpleTestCase):
    def test_chequeos_de_django(self):
        from django.core.checks import run_checks
        from django.core.management.base import SystemCheckError
        errores = [m for m in run_checks() if m.is_serious()]
        if errores:
            raise SystemCheckError(errores)
