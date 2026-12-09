"""Pruebas de las cuentas de YouTube y LinkedIn conectadas por OAuth (`whatsapp/cuentas_oauth.py` y sus vistas).

Sin red: `requests.request` está parcheado en todas, y `whatsapp.estado_compartido` es un sustituto en memoria
en las que usan la base. Las que usan la base (`ConBase`) exigen SQLite en memoria: con cualquier otra base se
omiten para no tocar datos reales. Para correrlas de verdad, con los ajustes del repositorio:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_cuentas_oauth youtube.tests linkedin.tests
"""
import json
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, SimpleTestCase, TestCase

from whatsapp import cuentas_oauth as co

_BASE_LISTA = []


def base_en_memoria():
    """Aplica todas las migraciones una vez sobre la SQLite en memoria; omite si la base no es esa."""
    from django.db import connection
    if connection.vendor != 'sqlite' or str(connection.settings_dict.get('NAME')) not in (':memory:', ''):
        raise unittest.SkipTest('Necesitan SQLite en memoria: DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria.')
    if not _BASE_LISTA:
        from django.db.migrations.executor import MigrationExecutor
        ejecutor = MigrationExecutor(connection)
        ejecutor.migrate(ejecutor.loader.graph.leaf_nodes())
        _BASE_LISTA.append(True)


class EstadoEnMemoria:
    """Sustituto de `whatsapp.estado_compartido` (get, set, add, incr con cantidad, delete, delete_many)."""

    def __init__(self):
        self.datos = {}

    def get(self, clave, default=None):
        return self.datos.get(clave, default)

    def set(self, clave, valor, ttl=None, timeout=None):
        self.datos[clave] = valor

    def add(self, clave, valor, ttl=None, timeout=None):
        if clave in self.datos:
            return False
        self.datos[clave] = valor
        return True

    def incr(self, clave, ttl=None, timeout=None, cantidad=1):
        self.datos[clave] = self.datos.get(clave, 0) + cantidad
        return self.datos[clave]

    def delete(self, clave):
        self.datos.pop(clave, None)

    def delete_many(self, claves):
        for clave in claves:
            self.delete(clave)


def estado_en_memoria(caso):
    """Parchea las funciones de `whatsapp.estado_compartido` con un `EstadoEnMemoria` durante la prueba `caso`."""
    estado = EstadoEnMemoria()
    for nombre in ('get', 'set', 'add', 'incr', 'delete', 'delete_many'):
        parche = mock.patch(f'whatsapp.estado_compartido.{nombre}', getattr(estado, nombre))
        parche.start()
        caso.addCleanup(parche.stop)
    return estado


class Respuesta:
    def __init__(self, estado=200, cuerpo=None, cabeceras=None):
        self.status_code = estado
        self._cuerpo = cuerpo if cuerpo is not None else {}
        self.headers = cabeceras or {}

    def json(self):
        if isinstance(self._cuerpo, Exception):
            raise self._cuerpo
        return self._cuerpo


class Red:
    """`requests.request` falso: responde por (método, prefijo de URL) y guarda cada llamada."""

    def __init__(self, rutas):
        self.rutas = rutas
        self.llamadas = []

    def __call__(self, metodo, url, **opciones):
        self.llamadas.append({'metodo': metodo, 'url': url, **opciones})
        for (m, prefijo), respuesta in self.rutas.items():
            if m == metodo and url.startswith(prefijo):
                return respuesta(url, opciones) if callable(respuesta) else respuesta
        raise AssertionError(f'Llamada no esperada: {metodo} {url}')


class SesionFalsa(dict):
    modified = False


def peticion(usuario_pk=7):
    request = RequestFactory().get('/')
    request.session = SesionFalsa()
    request.user = SimpleNamespace(pk=usuario_pk, is_authenticated=True, is_superuser=False)
    return request


class StateYPkce(SimpleTestCase):
    def test_state_de_un_solo_uso_ligado_al_usuario_y_con_pkce_s256(self):
        request = peticion()
        state, reto = co.iniciar(request, 'youtube', pkce=True)
        guardado = request.session['oauth_red_youtube']
        self.assertGreaterEqual(len(state), 40)
        import base64
        import hashlib
        esperado = base64.urlsafe_b64encode(hashlib.sha256(guardado['verificador'].encode()).digest()).rstrip(b'=')
        self.assertEqual(reto, esperado.decode())
        self.assertEqual(co.validar_vuelta(request, 'youtube', state), guardado['verificador'])
        with self.assertRaises(co.ErrorRed) as segunda:
            co.validar_vuelta(request, 'youtube', state)
        self.assertEqual(segunda.exception.mensaje, co.VUELTA_INVALIDA)

    def test_state_invalido_vencido_o_de_otro_usuario_se_rechaza_y_se_consume(self):
        for caso in ('otro', 'vencido', 'usuario', 'vacio', 'otra_red'):
            request = peticion()
            state, _reto = co.iniciar(request, 'linkedin', pkce=False)
            if caso == 'vencido':
                request.session['oauth_red_linkedin']['creado'] = int(time.time()) - co.VIGENCIA_STATE_SEG - 1
            if caso == 'usuario':
                request.user = SimpleNamespace(pk=99, is_authenticated=True, is_superuser=False)
            pedido = {'otro': state + 'x', 'vacio': ''}.get(caso, state)
            red = 'youtube' if caso == 'otra_red' else 'linkedin'
            with self.assertRaises(co.ErrorRed, msg=caso):
                co.validar_vuelta(request, red, pedido)
            if red == 'linkedin':
                self.assertNotIn('oauth_red_linkedin', request.session, caso)

    def test_code_reutilizado_se_detecta_por_huella_sin_guardar_el_code(self):
        guardado = {}

        def agregar(clave, valor, ttl=None):
            if clave in guardado:
                return False
            guardado[clave] = valor
            return True
        with mock.patch('whatsapp.estado_compartido.add', side_effect=agregar):
            self.assertTrue(co.marcar_code('youtube', '4/0AbCdEf-secreto'))
            self.assertFalse(co.marcar_code('youtube', '4/0AbCdEf-secreto'))
            self.assertTrue(co.marcar_code('linkedin', '4/0AbCdEf-secreto'))
        self.assertFalse(any('secreto' in clave for clave in guardado))


class PedirYEnmascarar(SimpleTestCase):
    def test_solo_hosts_fijos_https_sin_redirecciones_y_con_tiempo_maximo(self):
        red = Red({('GET', 'https://www.googleapis.com/'): Respuesta()})
        with mock.patch('requests.request', side_effect=red):
            co.pedir('GET', 'https://www.googleapis.com/youtube/v3/channels', ('www.googleapis.com',))
            for malo in ('http://www.googleapis.com/x', 'https://evil.example/x', 'https://u@www.googleapis.com/x',
                         'https://www.googleapis.com.evil.example/x', 'javascript:alert(1)'):
                with self.assertRaises(co.ErrorRed, msg=malo):
                    co.pedir('GET', malo, ('www.googleapis.com',))
        self.assertEqual(len(red.llamadas), 1)
        self.assertIs(red.llamadas[0]['allow_redirects'], False)
        self.assertEqual(red.llamadas[0]['timeout'], co.TIEMPO_MAXIMO)

    def test_fallos_de_red_no_devuelven_el_texto_de_la_excepcion(self):
        import requests
        for excepcion, clave in ((requests.Timeout('https://x?access_token=ya29.secreto'), 'tiempo'),
                                 (requests.ConnectionError('Bearer ya29.secreto'), 'red')):
            with mock.patch('requests.request', side_effect=excepcion):
                with self.assertRaises(co.ErrorRed) as error:
                    co.pedir('GET', 'https://www.googleapis.com/x', ('www.googleapis.com',))
            self.assertEqual(error.exception.mensaje, co.FALLO_DE_RED[clave])
            self.assertNotIn('secreto', str(error.exception))

    def test_enmascarar_quita_tokens_y_secretos(self):
        texto = ('Authorization: Bearer ya29.a0AfH6SM token 1//0gAbC-def refresh_token=1//xyz client_secret=GOCSPX-abc '
                 '{"access_token": "AQV' + 'x' * 40 + '"} code=4/0Abc')
        limpio = co.enmascarar(texto)
        for secreto in ('ya29.a0AfH6SM', '1//0gAbC-def', '1//xyz', 'GOCSPX-abc', 'AQVxxxx', '4/0Abc'):
            self.assertNotIn(secreto, limpio)


class EstadoDelBoton(SimpleTestCase):
    def _estado(self, disponible, rutas, admin=False):
        usuario = SimpleNamespace(pk=1, is_authenticated=True, is_active=True, is_superuser=admin,
                                  _fc_admin_plataforma=admin)
        with mock.patch('seguridad.conexiones.red_disponible', return_value=disponible):
            return co.estado_conexion('youtube', usuario, rutas)

    def test_conectar_falta_configurar_y_sin_acceso_sin_credenciales(self):
        self.assertEqual(self._estado(True, ('/whatsapp/sesiones/youtube/',))['accion'], 'conectar')
        self.assertEqual(self._estado(True, ('/whatsapp/sesiones/youtube/',))['url'], '/youtube/oauth/inicio/')
        self.assertEqual(self._estado(True, ())['accion'], 'sin_permiso')
        falta = self._estado(False, None, admin=True)
        self.assertEqual((falta['accion'], falta['texto']), ('falta_configurar', 'Falta configurar'))
        self.assertEqual(falta['url'], '/seguridad/conexiones/?red=youtube&sub=credenciales')
        normal = self._estado(False, ('/whatsapp/sesiones/youtube/',))
        self.assertEqual((normal['accion'], normal['texto'], normal['url']), ('conectar', 'Conectar', '/youtube/oauth/inicio/'))
        self.assertEqual(self._estado(False, ())['accion'], 'sin_permiso')


class ConBase(TestCase):
    """Flujo real con la base en memoria: alta, otro equipo, cifrado, desconexión y vistas."""

    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.estado = estado_en_memoria(self)
        from autenticacion.models import Usuario
        self.dueno = Usuario.objects.create_user(username='dueno_a', password='x', is_staff=True, is_superuser=True)
        self.otro = Usuario.objects.create_user(username='dueno_b', password='x', is_staff=True, is_superuser=True)
        self.log = mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        mock.patch('seguridad.conexiones.credenciales_de',
                   side_effect=lambda red, filas=None: {'client_id': 'cliente-123', 'client_secret': 'secreto-abc-123'}).start()
        mock.patch('seguridad.conexiones.base_publica', return_value='https://mensajeria.ejemplo.com').start()
        mock.patch('seguridad.conexiones.red_disponible', return_value=True).start()

    def _request(self, usuario):
        request = RequestFactory().get('/')
        request.user = usuario
        request.session = SesionFalsa()
        return request

    def _cuenta(self, usuario, cuenta_id='UCcanal123', tokens=None):
        return co.guardar_cuenta(self._request(usuario), 'youtube',
                                 {'id': cuenta_id, 'nombre': 'Canal A', 'usuario': '@canala', 'datos': {'subidas': 'UUx'}},
                                 tokens or {'access_token': 'ya29.acceso-1', 'refresh_token': '1//renovar-1',
                                            'expires_in': 3599, 'scope': 'https://www.googleapis.com/auth/youtube.force-ssl'})

    def test_alta_crea_sesion_del_equipo_y_tokens_cifrados_en_la_base(self):
        from django.db import connection
        sesion = self._cuenta(self.dueno)
        self.assertEqual((sesion.proveedor, sesion.session_id, sesion.usuario_id, sesion.estado),
                         ('youtube', 'youtube-UCcanal123', self.dueno.pk, 'conectado'))
        config = sesion.config_oauth
        self.assertEqual(config.access_token, 'ya29.acceso-1')
        with connection.cursor() as cursor:
            cursor.execute('select access_token, refresh_token from whatsapp_configoauthred where id=%s', [config.pk])
            crudo = cursor.fetchone()
        self.assertTrue(all(valor.startswith('gAAAAA') for valor in crudo))
        self.assertNotIn('acceso-1', ''.join(crudo))
        self.assertNotIn('renovar-1', ''.join(crudo))

    def test_cuenta_de_otro_equipo_no_se_mueve(self):
        sesion = self._cuenta(self.dueno)
        with self.assertRaises(co.ErrorRed) as error:
            self._cuenta(self.otro, tokens={'access_token': 'ya29.del-otro'})
        self.assertEqual(error.exception.mensaje, co.OTRO_EQUIPO)
        sesion.refresh_from_db()
        self.assertEqual(sesion.usuario_id, self.dueno.pk)
        self.assertEqual(sesion.config_oauth.access_token, 'ya29.acceso-1')

    def test_reconectar_del_mismo_equipo_actualiza_tokens_y_conserva_el_refresh(self):
        self._cuenta(self.dueno)
        sesion = self._cuenta(self.dueno, tokens={'access_token': 'ya29.acceso-2', 'expires_in': 3599})
        self.assertEqual(sesion.config_oauth.access_token, 'ya29.acceso-2')
        self.assertEqual(sesion.config_oauth.refresh_token, '1//renovar-1')

    def test_desconectar_revoca_borra_tokens_y_da_de_baja(self):
        sesion = self._cuenta(self.dueno)
        red = Red({('POST', 'https://oauth2.googleapis.com/revoke'): Respuesta(200)})
        with mock.patch('requests.request', side_effect=red):
            self.assertTrue(co.desconectar(self._request(self.dueno), sesion))
        self.assertEqual(red.llamadas[0]['data'], {'token': '1//renovar-1'})
        sesion.refresh_from_db()
        self.assertEqual((sesion.status, sesion.activo, sesion.estado), (False, False, 'desconectado'))
        self.assertEqual((sesion.config_oauth.access_token, sesion.config_oauth.refresh_token), ('', ''))

    def test_token_vencido_se_renueva_y_un_invalid_grant_pide_reconectar(self):
        from datetime import timedelta
        from django.utils import timezone
        sesion = self._cuenta(self.dueno)
        config = sesion.config_oauth
        config.token_expira_en = timezone.now() - timedelta(minutes=1)
        config.save()
        red = Red({('POST', 'https://oauth2.googleapis.com/token'): Respuesta(200, {'access_token': 'ya29.nuevo', 'expires_in': 3599})})
        with mock.patch('requests.request', side_effect=red):
            self.assertEqual(co.token_vigente(config), 'ya29.nuevo')
        self.assertEqual(red.llamadas[0]['data']['grant_type'], 'refresh_token')
        config.token_expira_en = timezone.now() - timedelta(minutes=1)
        config.save()
        with mock.patch('requests.request', side_effect=Red({('POST', 'https://oauth2.googleapis.com/token'):
                                                              Respuesta(400, {'error': 'invalid_grant'})})):
            with self.assertRaises(co.ErrorRed) as error:
                co.token_vigente(config)
        self.assertTrue(error.exception.reconectar)
        sesion.refresh_from_db()
        self.assertEqual(sesion.estado, 'desconectado')
        self.assertEqual(sesion.config_oauth.ultimo_error, co.RECONECTAR)

    def test_youtube_guarda_la_fecha_del_consentimiento_y_de_cada_renovacion(self):
        from datetime import timedelta
        from django.utils import timezone
        config = self._cuenta(self.dueno).config_oauth
        self.assertEqual(set(config.datos), {'subidas', co.MARCA_CONSENTIMIENTO})
        config.token_expira_en = timezone.now() - timedelta(minutes=1)
        config.save()
        from whatsapp.models import ConfigOAuthRed
        ConfigOAuthRed.objects.filter(pk=config.pk).update(datos={**config.datos, 'retencion_desde': '2026-12-01'})
        red = Red({('POST', 'https://oauth2.googleapis.com/token'): Respuesta(200, {'access_token': 'ya29.nuevo',
                                                                                    'expires_in': 3599})})
        with mock.patch('requests.request', side_effect=red):
            co.token_vigente(config)
        config.refresh_from_db()
        self.assertEqual(set(config.datos), {'subidas', 'retencion_desde', co.MARCA_CONSENTIMIENTO,
                                             co.MARCA_RENOVACION})
        self.assertEqual(config.access_token, 'ya29.nuevo')
        self.assertNotIn('ya29', json.dumps(config.datos))
        linkedin = co.guardar_cuenta(self._request(self.dueno), 'linkedin',
                                     {'id': 'urn:li:organization:56', 'nombre': 'Página B', 'datos': {}},
                                     {'access_token': 'AQVacceso', 'expires_in': 3600})
        self.assertEqual(linkedin.config_oauth.datos, {})

    def test_tiktok_guarda_el_entorno_y_la_clave_del_par_usado_al_conectar_y_al_renovar(self):
        from datetime import timedelta
        from django.utils import timezone
        par = {'client_id': 'awclave1234', 'client_secret': 'secreto-abc-123', 'entorno': 'sandbox'}
        mock.patch('seguridad.conexiones.credenciales_tiktok_oauth', side_effect=lambda: dict(par)).start()
        tokens = {'access_token': 'act.acceso-1', 'refresh_token': 'rft.renovar-1', 'expires_in': 86400,
                  **co.marcas_de_app(co.credenciales('tiktok'))}
        sesion = co.guardar_cuenta(self._request(self.dueno), 'tiktok', {'id': 'open123', 'nombre': 'Marca', 'datos': {}},
                                   tokens)
        config = sesion.config_oauth
        self.assertEqual(config.datos, {co.MARCA_ENTORNO: 'sandbox', co.MARCA_CLAVE: '1234'})
        red = Red({('POST', 'https://open.tiktokapis.com/v2/oauth/token/'): Respuesta(200, {
            'access_token': 'act.nuevo', 'expires_in': 86400, 'refresh_token': 'rft.renovar-2',
            'refresh_expires_in': 31536000})})
        par.update(client_id='awotraclave9876', entorno='produccion')
        config.token_expira_en = timezone.now() - timedelta(minutes=1)
        config.save()
        with mock.patch('requests.request', side_effect=red):
            co.token_vigente(config)
        config.refresh_from_db()
        self.assertEqual(config.access_token, 'act.nuevo')
        self.assertEqual((config.datos[co.MARCA_ENTORNO], config.datos[co.MARCA_CLAVE]), ('produccion', '9876'))
        self.assertIn(co.MARCA_RENOVACION, config.datos)
        par.update(entorno='')
        config.token_expira_en = timezone.now() - timedelta(minutes=1)
        config.save()
        with mock.patch('requests.request', side_effect=red):
            co.token_vigente(config)
        config.refresh_from_db()
        self.assertNotIn(co.MARCA_ENTORNO, config.datos)
        self.assertNotIn(co.MARCA_CLAVE, config.datos)
        self.assertNotIn('act.', json.dumps(config.datos))
        self.assertNotIn('rft.', json.dumps(config.datos))
        self.assertNotIn('secreto', json.dumps(config.datos))
        self.assertEqual(co.marcas_de_app({'client_id': 'corta', 'entorno': 'produccion'}), {})

    def test_un_error_de_la_base_al_leer_datos_no_impide_guardar_el_token(self):
        """Hallazgo N-1: en PostgreSQL un `DatabaseError` deja abortada la transacción de la petición
        (`ATOMIC_REQUESTS`). La lectura de `datos` al renovar va en su propio punto de guardado, así el token renovado se
        guarda igual. El error se imita con `transaction.set_rollback(True)`, que marca el bloque atómico más interno
        como lo haría PostgreSQL."""
        from datetime import timedelta
        from django.db import DatabaseError, transaction
        from django.utils import timezone
        from whatsapp.models import ConfigOAuthRed
        config = self._cuenta(self.dueno).config_oauth
        config.token_expira_en = timezone.now() - timedelta(minutes=1)
        config.save()
        niveles = []

        def lectura_rota(_config):
            niveles.append(len(transaction.get_connection().savepoint_ids))
            transaction.set_rollback(True)
            raise DatabaseError('la lectura falló')

        red = Red({('POST', 'https://oauth2.googleapis.com/token'): Respuesta(200, {'access_token': 'ya29.nuevo',
                                                                                    'expires_in': 3599})})
        with transaction.atomic():
            fuera = len(transaction.get_connection().savepoint_ids)
            with mock.patch.object(co, '_datos_guardados', side_effect=lectura_rota), \
                    mock.patch('requests.request', side_effect=red):
                self.assertEqual(co.token_vigente(config), 'ya29.nuevo')
            guardado = ConfigOAuthRed.objects.get(pk=config.pk)
        self.assertEqual(niveles, [fuera + 1])
        self.assertEqual(guardado.access_token, 'ya29.nuevo')
        self.assertNotIn(co.MARCA_RENOVACION, guardado.datos)

    def _vuelta_google(self, client, code=None, state=None):
        code = code or f'4/0{self._testMethodName}'
        respuesta = client.get('/youtube/oauth/inicio/')
        self.assertEqual(respuesta.status_code, 302)
        destino = respuesta['Location']
        self.assertTrue(destino.startswith('https://accounts.google.com/o/oauth2/v2/auth?'))
        from urllib.parse import parse_qs, urlsplit
        parametros = parse_qs(urlsplit(destino).query)
        self.assertEqual(parametros['redirect_uri'], ['https://mensajeria.ejemplo.com/youtube/oauth/callback/'])
        self.assertEqual(parametros['code_challenge_method'], ['S256'])
        self.assertEqual(parametros['access_type'], ['offline'])
        return client.get('/youtube/oauth/callback/', {'code': code, 'state': state or parametros['state'][0]})

    def _red_google(self, canal='UCcanal123'):
        return Red({
            ('POST', 'https://oauth2.googleapis.com/token'): Respuesta(200, {
                'access_token': 'ya29.flujo', 'refresh_token': '1//flujo', 'expires_in': 3599,
                'scope': 'https://www.googleapis.com/auth/youtube.force-ssl'}),
            ('GET', 'https://www.googleapis.com/youtube/v3/channels'): Respuesta(200, {'items': [{
                'id': canal, 'snippet': {'title': 'Canal Flujo', 'customUrl': '@flujo', 'thumbnails': {}},
                'contentDetails': {'relatedPlaylists': {'uploads': 'UU' + canal[2:]}}}]}),
        })

    def test_flujo_completo_conecta_y_no_deja_tokens_en_html_ni_registro(self):
        import logging
        from whatsapp.models import SesionWhatsApp
        self.client.force_login(self.dueno)
        red = self._red_google()
        with mock.patch('requests.request', side_effect=red), \
                self.assertLogs('whatsapp', level='DEBUG') as registro_whatsapp, \
                self.assertLogs('youtube', level='DEBUG') as registro_youtube:
            respuesta = self._vuelta_google(self.client, code='4/0code-1')
            logging.getLogger('whatsapp.cuentas_oauth').debug('marca')
            logging.getLogger('youtube.servicio').debug('marca')
        registro = SimpleNamespace(output=registro_whatsapp.output + registro_youtube.output)
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/whatsapp/sesiones/youtube/'))
        sesion = SesionWhatsApp.objects.get(session_id='youtube-UCcanal123')
        self.assertEqual(sesion.usuario_id, self.dueno.pk)
        canje = red.llamadas[0]
        self.assertEqual(canje['data']['grant_type'], 'authorization_code')
        self.assertTrue(canje['data']['code_verifier'])
        pagina = self.client.get('/whatsapp/sesiones/youtube/', follow=True)
        self.assertEqual(pagina.status_code, 200)
        html = pagina.content.decode()
        self.assertIn('Canal Flujo', html)
        for secreto in ('ya29.flujo', '1//flujo', 'secreto-abc-123', '4/0code-1'):
            self.assertNotIn(secreto, html)
            self.assertNotIn(secreto, '\n'.join(registro.output))

    def test_vuelta_con_state_invalido_no_llama_a_google(self):
        self.client.force_login(self.dueno)
        red = self._red_google()
        with mock.patch('requests.request', side_effect=red):
            respuesta = self._vuelta_google(self.client, state='manipulado')
        self.assertEqual(respuesta['Location'], '/whatsapp/sesiones/youtube/')
        self.assertEqual(red.llamadas, [])
        from whatsapp.models import SesionWhatsApp
        self.assertFalse(SesionWhatsApp.objects.filter(proveedor='youtube').exists())

    def test_code_reutilizado_no_se_canjea_dos_veces(self):
        self.client.force_login(self.dueno)
        red = self._red_google()
        with mock.patch('requests.request', side_effect=red):
            self._vuelta_google(self.client, code='4/0repetido')
            canjes = len([l for l in red.llamadas if l['url'].startswith('https://oauth2.googleapis.com/token')])
            self._vuelta_google(self.client, code='4/0repetido')
        self.assertEqual(canjes, 1)
        self.assertEqual(len([l for l in red.llamadas if l['url'].startswith('https://oauth2.googleapis.com/token')]), 1)

    def test_vuelta_con_cuenta_de_otro_equipo_se_rechaza(self):
        self._cuenta(self.dueno)
        self.client.force_login(self.otro)
        with mock.patch('requests.request', side_effect=self._red_google()):
            self._vuelta_google(self.client)
        from whatsapp.models import SesionWhatsApp
        sesion = SesionWhatsApp.objects.get(session_id='youtube-UCcanal123')
        self.assertEqual(sesion.usuario_id, self.dueno.pk)
        self.assertEqual(sesion.config_oauth.access_token, 'ya29.acceso-1')
        pagina = self.client.get('/whatsapp/sesiones/youtube/', follow=True).content.decode()
        self.assertNotIn('Canal A', pagina)
        self.assertIn('ya está conectada en otro equipo', pagina)

    def test_cuenta_dada_de_baja_de_otro_responsable_no_se_hereda(self):
        vieja = self._cuenta(self.dueno)
        with mock.patch('requests.request', side_effect=Red({('POST', 'https://oauth2.googleapis.com/revoke'): Respuesta(200)})):
            co.desconectar(self._request(self.dueno), vieja)
        nueva = self._cuenta(self.otro, tokens={'access_token': 'ya29.del-otro'})
        vieja.refresh_from_db()
        self.assertNotEqual(nueva.pk, vieja.pk)
        self.assertEqual((vieja.usuario_id, vieja.status), (self.dueno.pk, False))
        self.assertEqual(vieja.session_id, f'archivada-{vieja.pk}-youtube-UCcanal123')
        self.assertEqual((nueva.usuario_id, nueva.session_id, nueva.status), (self.otro.pk, 'youtube-UCcanal123', True))
        self.assertEqual(nueva.config_oauth.access_token, 'ya29.del-otro')
        self.assertEqual(vieja.config_oauth.access_token, '')

    def test_su_responsable_recupera_su_cuenta_dada_de_baja(self):
        vieja = self._cuenta(self.dueno)
        with mock.patch('requests.request', side_effect=Red({('POST', 'https://oauth2.googleapis.com/revoke'): Respuesta(200)})):
            co.desconectar(self._request(self.dueno), vieja)
        otra_vez = self._cuenta(self.dueno, tokens={'access_token': 'ya29.otra-vez'})
        self.assertEqual((otra_vez.pk, otra_vez.status, otra_vez.usuario_id), (vieja.pk, True, self.dueno.pk))

    def test_vistas_solo_muestran_y_operan_cuentas_del_equipo(self):
        sesion = self._cuenta(self.dueno)
        self.client.force_login(self.otro)
        self.assertNotIn('Canal A', self.client.get('/whatsapp/sesiones/youtube/', follow=True).content.decode())
        with mock.patch('requests.request', side_effect=AssertionError('no debe llamar')):
            self.client.post('/whatsapp/sesiones/youtube/', {'action': 'desconectar', 'cuenta': sesion.pk})
            comentarios = self.client.get('/comentarios/youtube/', {'cuenta': sesion.pk}).content.decode()
        sesion.refresh_from_db()
        self.assertTrue(sesion.status)
        self.assertNotIn('Canal A', comentarios)
        self.assertIn('Todavía no conectas ningún canal de YouTube.', comentarios)

    def test_sin_permiso_de_modulo_un_staff_no_entra_ni_inicia_oauth(self):
        from autenticacion.models import Usuario
        asesor = Usuario.objects.create_user(username='asesor', password='x', is_staff=True)
        self.client.force_login(asesor)
        for ruta in ('/whatsapp/sesiones/youtube/', '/youtube/oauth/inicio/', '/publicaciones/linkedin/nueva/', '/comentarios/linkedin/'):
            respuesta = self.client.get(ruta)
            self.assertEqual(respuesta.status_code, 403, ruta)
            self.assertNotIn('Location', respuesta, ruta)
            self.assertIn('Esta sección no está en tu perfil', respuesta.content.decode(), ruta)
        self.assertEqual(self.client.get('/linkedin/publicaciones/')['Location'], '/publicaciones/linkedin/nueva/')

    def test_enlaces_de_captacion_solo_del_usuario(self):
        from whatsapp.models import EnlaceCrecimiento, SesionWhatsApp
        propia = SesionWhatsApp.objects.create(nombre='WA A', numero='593991112222', session_id='wa-a', usuario=self.dueno)
        ajena = SesionWhatsApp.objects.create(nombre='WA B', numero='593993334444', session_id='wa-b', usuario=self.otro)
        mio = EnlaceCrecimiento.objects.create(nombre='Taller', sesion=propia, codigo='taller', texto_prellenado='Hola')
        EnlaceCrecimiento.objects.create(nombre='Ajeno', sesion=ajena, codigo='ajeno', texto_prellenado='Hola')
        enlaces = co.enlaces_de_captacion(self.dueno)
        self.assertEqual([(e['id'], e['nombre']) for e in enlaces], [(mio.pk, 'Taller')])
        self.assertTrue(enlaces[0]['url'].startswith('https://wa.me/593991112222?text='))
        self.assertIsNone(co.enlace_elegido(self.otro, mio.pk))
        self.assertEqual(co.enlace_elegido(self.dueno, str(mio.pk))['id'], mio.pk)

    def test_linkedin_sin_renovacion_muestra_vencimiento_y_reconectar(self):
        co.guardar_cuenta(self._request(self.dueno), 'linkedin',
                          {'id': 'urn:li:organization:55', 'nombre': 'Página A', 'usuario': 'pagina-a', 'datos': {}},
                          {'access_token': 'AQVacceso', 'expires_in': 3 * 24 * 3600})
        self.client.force_login(self.dueno)
        html = self.client.get('/whatsapp/sesiones/linkedin/', follow=True).content.decode()
        self.assertIn('LinkedIn da este acceso hasta el', html)
        self.assertIn('Reconectar', html)
        self.assertNotIn('AQVacceso', html)

    def test_segmento_que_la_red_no_tiene_redirige(self):
        self._cuenta(self.dueno)
        self.client.force_login(self.dueno)
        respuesta = self.client.get('/publicaciones/youtube/publicaciones/')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/publicaciones/youtube/videos/'))

    def test_sin_credenciales_el_inicio_no_sale_a_la_red(self):
        self.client.force_login(self.dueno)
        mock.patch('seguridad.conexiones.credenciales_de', return_value={'client_id': '', 'client_secret': ''}).start()
        respuesta = self.client.get('/linkedin/oauth/inicio/')
        self.assertEqual(respuesta['Location'], '/whatsapp/sesiones/linkedin/')


class MenuYCatalogo(SimpleTestCase):
    def test_redes_en_el_menu_por_redes_y_entradas_multirred(self):
        from seguridad import etapas
        self.assertEqual(etapas.red_de_url('/youtube/sesiones/'), 'youtube')
        self.assertEqual(etapas.red_de_url('/linkedin/comentarios/'), 'linkedin')
        self.assertTrue(etapas.entrada_visible('/publicaciones/', {'youtube'}))
        self.assertTrue(etapas.entrada_visible('/comentarios/', {'linkedin'}))
        self.assertFalse(etapas.entrada_visible('/publicaciones/', {'whatsapp'}))
        self.assertFalse(etapas.entrada_visible('/youtube/sesiones/', {'instagram'}))
        self.assertEqual(etapas.seccion_de_url('/youtube/sesiones/'), etapas.PLANIFICADOR)
        self.assertEqual(etapas.seccion_de_url('/linkedin/publicaciones/'), etapas.MENSAJES_Y_PUBLICACIONES)
        self.assertEqual(etapas.seccion_de_url('/youtube/comentarios/'), etapas.MENSAJES_Y_PUBLICACIONES)
        proveedores = {clave: propios for clave, _n, _i, propios, _p in etapas.REDES_MENU}
        self.assertEqual((proveedores['youtube'], proveedores['linkedin']), (('youtube',), ('linkedin',)))

    def test_seed_y_script_del_menu_listan_las_pantallas_nuevas(self):
        from scripts.agregar_menu_linkedin_youtube import ENTRADAS
        from seguridad.management.commands.seed_modulos import FUERA_DEL_MENU, SECCIONES
        en_secciones = {m[0] for s in SECCIONES for m in s['modulos']}
        fuera = {m[0] for m in FUERA_DEL_MENU}
        from whatsapp.bandeja import ruta_unificada
        from whatsapp.rutas_viejas import RUTA_NUEVA
        for url, _nombre, _orden, en_menu, _hermanas in ENTRADAS:
            if url in RUTA_NUEVA:
                self.assertIn('/whatsapp/sesiones/', en_secciones)
                continue
            self.assertIn(url if en_menu else ruta_unificada(url), en_secciones if en_menu else fuera)
        self.assertEqual({url for url, *_r in ENTRADAS if '/oauth/' in url}, set())

    def test_proveedores_y_capacidades(self):
        from whatsapp.capacidades import capacidades_de
        from whatsapp.models import PROVEEDORES_SESION, SesionWhatsApp
        self.assertIn(('youtube', 'YouTube'), PROVEEDORES_SESION)
        self.assertIn(('linkedin', 'LinkedIn (página)'), PROVEEDORES_SESION)
        for red in ('youtube', 'linkedin'):
            caps = capacidades_de(SimpleNamespace(proveedor=red))
            self.assertTrue(caps['comentarios'])
            self.assertFalse(caps['multimedia_entrante'] or caps['ventana_24h'] or caps['plantillas'])
        self.assertTrue(SesionWhatsApp(proveedor='youtube').es_youtube)
        self.assertTrue(SesionWhatsApp(proveedor='linkedin').es_linkedin)

    def test_reglas_del_repositorio_en_plantillas_css_y_js(self):
        import re
        from pathlib import Path
        raiz = Path(__file__).resolve().parent.parent
        plantillas = list((raiz / 'whatsapp/templates/whatsapp/cuentas_oauth').glob('*.html')) + [
            raiz / 'templates/youtube/publicar.html', raiz / 'templates/linkedin/publicar.html',
            raiz / 'templates/linkedin/elegir_pagina.html']
        for ruta in plantillas:
            contenido = ruta.read_text(encoding='utf-8')
            for prohibido in ('<style', 'style="', '{#', '<!--', '{% static', '|safe', 'tenés', 'podés', 'elegí ', 'conectá'):
                self.assertNotIn(prohibido, contenido, (ruta.name, prohibido))
            for enlace in re.findall(r'(?:href|src)="(/static/[^"]+)"', contenido):
                self.assertRegex(enlace, r'\?v\d', ruta.name)
            for externo in re.findall(r'<a [^>]*target="_blank"[^>]*>', contenido):
                self.assertIn('rel="noopener noreferrer"', externo)
        css = (raiz / 'static/css/whatsapp/cuentas_oauth.css').read_text(encoding='utf-8')
        js = (raiz / 'static/js/whatsapp/cuentas_oauth.js').read_text(encoding='utf-8')
        self.assertNotIn('/*', css)
        self.assertNotIn('!important', css)
        self.assertNotRegex(js, r'(^|[^:])//|/\*')
        self.assertNotIn('innerHTML', js)
        colores = re.findall(r'([\w-]+):\s*(#[0-9a-fA-F]{3,8})', css)
        self.assertEqual(colores, [('--cta-youtube', '#ff0000'), ('--cta-youtube-fondo', '#cc0000'),
                                   ('--cta-linkedin', '#0a66c2')])


class InicioMisCuentas(SimpleTestCase):
    def _preparado(self, sesiones=(), permitidas=('/whatsapp/sesiones/youtube/', '/whatsapp/sesiones/linkedin/'), superusuario=False):
        usuario = SimpleNamespace(pk=1, is_authenticated=True, is_active=True, is_superuser=superusuario,
                                  _fc_admin_plataforma=superusuario)
        return {'usuario': usuario, 'sesiones': list(sesiones), 'permitidas': set(permitidas)}

    def test_conectar_otra_red_ofrece_youtube_y_linkedin_con_o_sin_credenciales(self):
        from seguridad.redes_inicio import tarjeta_conectar_red
        confi = SimpleNamespace(canal_whatsapp_qr_activo=True, canal_whatsapp_api_activo=True, canal_instagram_activo=True,
                                canal_messenger_activo=True, canal_tiktok_activo=True)
        preparado = {**self._preparado(), 'redes': {'whatsapp'}, 'permitidas': {'/whatsapp/sesiones/'}}
        for disponible in (lambda red: red == 'youtube', lambda red: False, lambda red: True):
            with mock.patch('seguridad.conexiones.red_disponible', side_effect=disponible):
                tarjeta = tarjeta_conectar_red(preparado, confi)
            self.assertIn('youtube', [red['clave'] for red in tarjeta['faltan']])
            self.assertIn('linkedin', [red['clave'] for red in tarjeta['faltan']])
            self.assertEqual(tarjeta['proximas'], [])
            self.assertNotIn('Próximamente', tarjeta['etiqueta'])

    def test_cuentas_conectadas_del_equipo_y_mis_cuentas(self):
        from seguridad.redes_inicio import _cuenta, canales_de_la_fila
        canal = SimpleNamespace(pk=5, proveedor='youtube', activo=True, estado='conectado', nombre='Canal A',
                                numero='@canala', usuario_id=1, ultima_conexion=None)
        fila = [('whatsapp', 'WhatsApp', ('baileys', 'meta'), '', ''), ('youtube', 'YouTube', ('youtube',), '', '')]
        self.assertEqual([c[0] for c in canales_de_la_fila(fila, {'redes': {'youtube'}})], ['youtube'])
        fila = _cuenta(canal, self._preparado()['usuario'], {'/whatsapp/sesiones/youtube/', '/youtube/publicaciones/'})
        self.assertEqual((fila['red'], fila['red_texto'], fila['detalle']), ('youtube', 'YouTube', '@canala'))
        self.assertEqual(fila['boton']['url'], '/publicaciones/youtube/?cuenta=5')



class GuiasDeConexiones(SimpleTestCase):
    def _html(self, red):
        from django.template.loader import render_to_string
        from seguridad import conexiones as cx
        definicion = cx._DEFINICION[red]
        contexto = {'red': {'clave': red, 'datos': cx._datos(red, 'https://mensajeria.ejemplo.com'),
                            'revision': definicion['revision']}}
        return render_to_string(f'seguridad/conexiones/_guia_{red}.html', contexto), definicion

    def test_guias_con_urls_de_la_configuracion_textos_de_revision_y_pasos(self):
        for red in ('youtube', 'linkedin'):
            html, definicion = self._html(red)
            self.assertIn(f'https://mensajeria.ejemplo.com/{red}/oauth/callback/', html)
            self.assertIn(f'data-cx-copiar="https://mensajeria.ejemplo.com/{red}/oauth/callback/"', html)
            self.assertIn('https://mensajeria.ejemplo.com/privacidad/', html)
            self.assertIn(definicion['revision']['uso'][:40], html)
            from django.utils.html import escape
            for paso in definicion['revision']['video']:
                self.assertTrue(escape(paso) in html, paso[:40])
            self.assertIn('data-cx-sub="credenciales"', html)
            self.assertIn('data-cx-sub="estado"', html)
            self.assertIn('Nada se marca a mano', html)
            self.assertNotIn('Comprobación manual hecha', html)
            self.assertIn('enlace de captación', html)
        self.assertIn('youtube.force-ssl', self._html('youtube')[0])
        self.assertIn('Data Manager API', self._html('youtube')[0])
        self.assertIn('w_organization_social', self._html('linkedin')[0])
        self.assertIn('r_marketing_leadgen_automation', self._html('linkedin')[0])
        sin_base = __import__('django.template.loader', fromlist=['render_to_string']).render_to_string(
            'seguridad/conexiones/_guia_youtube.html', {'red': {'datos': [], 'revision': None}})
        self.assertNotIn('callback', sin_base)

    def test_tramites_que_marca_estado(self):
        from seguridad import conexiones as cx
        youtube = [t['clave'] for t in cx._DEFINICION['youtube']['tramites']]
        linkedin = [t['clave'] for t in cx._DEFINICION['linkedin']['tramites']]
        for clave in ('api_habilitada', 'marca', 'permiso_youtube', 'urls_registradas', 'usuarios_prueba',
                      'app_publicada', 'verificacion_app', 'auditoria_cuota'):
            self.assertIn(clave, youtube)
        for clave in ('urls_registradas', 'app_verificada', 'nivel_desarrollo', 'permisos_auth', 'nivel_estandar'):
            self.assertIn(clave, linkedin)
        self.assertNotIn('prueba_manual', youtube + linkedin)
        obligatorios = {t['clave'] for t in cx._DEFINICION['youtube']['tramites'] if t['obligatorio']}
        self.assertNotIn('usuarios_prueba', obligatorios)
        self.assertNotIn('verificacion_app', obligatorios)


class TextosDePublicaciones(SimpleTestCase):
    def test_avisos_con_el_nombre_de_cada_red_y_buena_gramatica(self):
        from whatsapp import publicaciones_unificadas as pub
        self.assertEqual(pub.sin_respuesta('youtube'), 'YouTube no respondió a tiempo. Vuelve a cargar en un momento.')
        self.assertEqual(pub.sin_respuesta('instagram'), pub.SIN_RESPUESTA)
        self.assertEqual(pub.error_desconocido('linkedin'), 'LinkedIn no entregó las publicaciones de esta cuenta')
        nota = pub.textos_segmento('reels', ['instagram', 'linkedin'], 1)['nota']
        self.assertEqual(nota, 'LinkedIn no tiene reels: aquí solo aparecen los de Instagram.')
        nota = pub.textos_segmento('publicaciones', ['instagram', 'youtube'], 2)['nota']
        self.assertEqual(nota, 'YouTube no tiene publicaciones: aquí solo aparecen las de Instagram.')
        nota = pub.textos_segmento('reels', ['instagram', 'facebook', 'linkedin'], 1)['nota']
        self.assertEqual(nota, 'LinkedIn no tiene reels: aquí solo aparecen los de Instagram y Facebook.')
        caja = pub.textos_segmento('reels', ['linkedin'], 0)['proximamente']
        self.assertEqual(caja['texto'], 'LinkedIn no tiene reels.')
