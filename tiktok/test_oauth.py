"""Pruebas de la conexión de TikTok por OAuth (tiktok/oauth.py, api_contenido.py, servicio.py y las vistas). Sin red ni
base de datos: `pedir` está simulado y la sesión de Django es un diccionario."""
import os
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import RequestFactory, SimpleTestCase  # noqa: E402

from tiktok import api_contenido, oauth, servicio, views_oauth  # noqa: E402
from whatsapp import cuentas_oauth as co  # noqa: E402
from whatsapp import view_cuentas_oauth as comunes  # noqa: E402

CREDENCIALES = {'client_id': 'ck_prueba', 'client_secret': 'cs_prueba_secreto'}
BASE = 'https://mensajeria.ejemplo.com'
TOKEN = 'act.token-de-prueba-123456'


def respuesta(estado=200, cuerpo=None):
    return SimpleNamespace(status_code=estado, json=lambda: cuerpo if cuerpo is not None else {})


class Sesion(dict):
    modified = False


def usuario(pk=7, superusuario=False):
    return SimpleNamespace(pk=pk, id=pk, is_authenticated=True, is_active=True, is_superuser=superusuario, is_staff=True)


def peticion(ruta='/tiktok/oauth/callback/', consulta=None, sesion=None, quien=None):
    req = RequestFactory().get(ruta, consulta or {})
    req.user = quien or usuario()
    req.session = sesion if sesion is not None else Sesion()
    req._messages = mock.MagicMock()
    return req



class AutorizacionTest(SimpleTestCase):
    def test_url_con_client_key_permisos_con_comas_y_state(self):
        url = oauth.url_autorizacion(CREDENCIALES, f'{BASE}/tiktok/oauth/callback/', 'estado123')
        partes = urlsplit(url)
        self.assertEqual((partes.scheme, partes.hostname, partes.path), ('https', 'www.tiktok.com', '/v2/auth/authorize/'))
        consulta = {k: v[0] for k, v in parse_qs(partes.query).items()}
        self.assertEqual(consulta['client_key'], 'ck_prueba')
        self.assertEqual(consulta['scope'], 'user.info.basic,video.list,video.publish,video.upload')
        self.assertEqual((consulta['state'], consulta['response_type']), ('estado123', 'code'))
        self.assertEqual(consulta['redirect_uri'], f'{BASE}/tiktok/oauth/callback/')
        self.assertNotIn('client_secret', url)
        self.assertNotIn('code_challenge', consulta)

    def test_si_se_pide_pkce_va_el_reto_s256(self):
        consulta = parse_qs(urlsplit(oauth.url_autorizacion(CREDENCIALES, BASE, 's', 'reto')).query)
        self.assertEqual((consulta['code_challenge'], consulta['code_challenge_method']), (['reto'], ['S256']))

    def test_pkce_apagado_por_defecto_y_el_reto_se_calcula_si_se_enciende(self):
        self.assertFalse(oauth.usar_pkce())
        req = peticion()
        state, reto = co.iniciar(req, 'tiktok', True)
        self.assertTrue(reto and state)
        self.assertEqual(req.session['oauth_red_tiktok']['usuario'], 7)

    def test_la_red_tiktok_esta_registrada(self):
        self.assertIn('tiktok', co.REDES)
        self.assertEqual((co.NOMBRE_RED['tiktok'], co.ICONO_RED['tiktok']), ('TikTok', 'fab fa-tiktok'))


class CanjeTest(SimpleTestCase):
    def test_canje_normaliza_los_tokens(self):
        cuerpo = {'access_token': TOKEN, 'refresh_token': 'rft.abc', 'expires_in': 86400, 'refresh_expires_in': 31536000,
                  'open_id': 'abc123', 'scope': 'user.info.basic,video.list', 'token_type': 'Bearer'}
        with mock.patch('tiktok.oauth.pedir', return_value=respuesta(200, cuerpo)) as llamada:
            tokens = oauth.canjear(CREDENCIALES, 'codigo', '', f'{BASE}/tiktok/oauth/callback/')
        self.assertEqual((tokens['refresh_token_expires_in'], tokens['open_id']), (31536000, 'abc123'))
        datos = llamada.call_args[1]['data']
        self.assertEqual((datos['client_key'], datos['grant_type'], datos['code']), ('ck_prueba', 'authorization_code', 'codigo'))
        self.assertNotIn('code_verifier', datos)

    def test_canje_con_pkce_envia_el_verificador(self):
        with mock.patch('tiktok.oauth.pedir', return_value=respuesta(200, {'access_token': TOKEN})) as llamada:
            oauth.canjear(CREDENCIALES, 'c', 'verificador', BASE)
        self.assertEqual(llamada.call_args[1]['data']['code_verifier'], 'verificador')

    def test_errores_con_texto_propio_y_sin_la_respuesta_cruda(self):
        casos = (({'error': 'invalid_client', 'error_description': 'secreto-que-no-debe-salir'}, 400, oauth.RECHAZO_CREDENCIALES, False),
                 ({'error': 'invalid_grant'}, 400, oauth.RECHAZO_CANJE, True), ({}, 500, oauth.RECHAZO_CANJE, False))
        for cuerpo, estado, texto, reconectar in casos:
            with mock.patch('tiktok.oauth.pedir', return_value=respuesta(estado, cuerpo)):
                with self.assertRaises(co.ErrorRed) as ctx:
                    oauth.canjear(CREDENCIALES, 'c', '', BASE)
            self.assertEqual((ctx.exception.mensaje, ctx.exception.reconectar), (texto, reconectar))
            self.assertNotIn('secreto-que-no-debe-salir', ctx.exception.mensaje)

    def test_renovar_pide_reconectar_si_el_refresh_ya_no_sirve(self):
        with mock.patch('tiktok.oauth.pedir', return_value=respuesta(400, {'error': 'invalid_grant'})):
            with self.assertRaises(co.ErrorRed) as ctx:
                oauth.renovar(CREDENCIALES, 'rft')
        self.assertEqual((ctx.exception.mensaje, ctx.exception.reconectar), (co.RECONECTAR, True))

    def test_revocar(self):
        with mock.patch('tiktok.oauth.pedir', return_value=respuesta(200, {})) as llamada:
            self.assertTrue(oauth.revocar(CREDENCIALES, TOKEN))
        self.assertEqual(llamada.call_args[0][1], oauth.URL_REVOCAR)
        with mock.patch('tiktok.oauth.pedir', return_value=respuesta(400, {'error': 'x'})):
            self.assertFalse(oauth.revocar(CREDENCIALES, TOKEN))

    def test_hosts_fijos(self):
        with self.assertRaises(co.ErrorRed):
            co.pedir('POST', 'https://malo.example/v2/oauth/token/', oauth.HOSTS)
        with self.assertRaises(co.ErrorRed):
            co.pedir('POST', 'http://open.tiktokapis.com/v2/oauth/token/', oauth.HOSTS)


class VueltaTest(SimpleTestCase):
    def preparar(self):
        req = peticion()
        state, _ = co.iniciar(req, 'tiktok', False)
        return req, state

    def volver(self, req, consulta):
        req.GET = consulta
        with mock.patch.object(co, 'credenciales', return_value=CREDENCIALES), \
                mock.patch.object(co, 'url_retorno', return_value=f'{BASE}/tiktok/oauth/callback/'), \
                mock.patch.object(co, 'marcar_code', return_value=True), \
                mock.patch('tiktok.servicio.conectar', return_value='conectada') as conectar, \
                mock.patch('tiktok.oauth.pedir', return_value=respuesta(200, {'access_token': TOKEN, 'open_id': 'o'})):
            return comunes.oauth_callback(req, 'tiktok'), conectar

    def test_el_state_es_de_un_solo_uso(self):
        req, state = self.preparar()
        resultado, conectar = self.volver(req, {'code': 'c1', 'state': state})
        self.assertEqual(resultado, 'conectada')
        self.assertNotIn('oauth_red_tiktok', req.session)
        resultado, conectar = self.volver(req, {'code': 'c2', 'state': state})
        conectar.assert_not_called()
        self.assertEqual(resultado.status_code, 302)

    def test_state_ajeno_o_de_otro_usuario_se_rechaza(self):
        req, state = self.preparar()
        _, conectar = self.volver(req, {'code': 'c', 'state': 'otro'})
        conectar.assert_not_called()
        req, state = self.preparar()
        req.user = usuario(pk=99)
        _, conectar = self.volver(req, {'code': 'c', 'state': state})
        conectar.assert_not_called()

    def test_un_code_ya_usado_se_rechaza(self):
        req, state = self.preparar()
        req.GET = {'code': 'repetido', 'state': state}
        with mock.patch.object(co, 'marcar_code', return_value=False), mock.patch('tiktok.servicio.conectar') as conectar:
            comunes.oauth_callback(req, 'tiktok')
        conectar.assert_not_called()

    def test_si_el_usuario_cancela_no_se_guarda_nada(self):
        req, state = self.preparar()
        req.GET = {'error': 'access_denied', 'state': state}
        with mock.patch('tiktok.servicio.conectar') as conectar:
            resultado = comunes.oauth_callback(req, 'tiktok')
        conectar.assert_not_called()
        self.assertEqual(resultado['Location'], '/tiktok/conectar/')
        self.assertNotIn('oauth_red_tiktok', req.session)


class SinCredencialesTest(SimpleTestCase):
    def test_al_pulsar_conectar_sin_credenciales_hay_mensaje_y_no_un_500(self):
        req = peticion('/tiktok/oauth/inicio/')
        with mock.patch('seguridad.conexiones.credenciales_de', return_value={}), \
                mock.patch('seguridad.conexiones._filas', return_value={}):
            resultado = comunes.oauth_inicio(req, 'tiktok')
        self.assertEqual((resultado.status_code, resultado['Location']), (302, '/tiktok/conectar/'))
        req._messages.add.assert_called()
        self.assertIn('todavía no tiene configurada', req._messages.add.call_args[0][1])

    def test_con_credenciales_redirige_a_tiktok_y_guarda_el_state(self):
        req = peticion('/tiktok/oauth/inicio/')
        with mock.patch('seguridad.conexiones.credenciales_de', return_value={'client_key': 'ck', 'client_secret': 'cs'}), \
                mock.patch('seguridad.conexiones._filas', return_value={}), \
                mock.patch('seguridad.conexiones.base_publica', return_value=BASE), \
                mock.patch('seguridad.conexiones.red_habilitada', return_value=True):
            resultado = comunes.oauth_inicio(req, 'tiktok')
        self.assertTrue(resultado['Location'].startswith('https://www.tiktok.com/v2/auth/authorize/?'))
        self.assertIn('client_key=ck', resultado['Location'])
        self.assertNotIn('cs', parse_qs(urlsplit(resultado['Location']).query).get('client_secret', []))
        self.assertIn('oauth_red_tiktok', req.session)

    def test_el_boton_depende_de_quien_mira(self):
        with mock.patch('seguridad.conexiones.red_disponible', return_value=False), \
                mock.patch('seguridad.perfiles.es_administrador_plataforma', side_effect=lambda u: u.is_superuser), \
                mock.patch('whatsapp.bandeja.puede_abrir', return_value=True):
            admin = co.estado_conexion('tiktok', usuario(1, True), set())
            normal = co.estado_conexion('tiktok', usuario(2), set())
        self.assertEqual((admin['accion'], admin['texto']), ('falta_configurar', 'Falta configurar'))
        self.assertIn('red=tiktok', admin['url'])
        self.assertEqual((normal['accion'], normal['texto'], normal['url']), ('conectar', 'Conectar', '/tiktok/oauth/inicio/'))


class DesconectarTest(SimpleTestCase):
    def test_tiktok_revoca_con_el_access_token(self):
        config = SimpleNamespace(red='tiktok', access_token=TOKEN, refresh_token='rft.renovacion', token_expira_en=None,
                                 refresh_expira_en=None, scopes='', datos={}, ultimo_error='', save=mock.MagicMock())
        sesion = SimpleNamespace(config_oauth=config, proveedor='tiktok', id=3, save=mock.MagicMock(), estado='', activo=True,
                                 status=True)
        with mock.patch('tiktok.oauth.pedir', return_value=respuesta(200, {})) as llamada, \
                mock.patch.object(co, 'credenciales', return_value=CREDENCIALES), mock.patch('core.funciones.log'):
            self.assertTrue(co.desconectar(peticion(), sesion))
        self.assertEqual(llamada.call_args[1]['data']['token'], TOKEN)
        self.assertEqual(config.access_token, '')

    def test_las_otras_redes_siguen_revocando_con_el_refresh_token(self):
        config = SimpleNamespace(red='youtube', access_token='acceso', refresh_token='renovacion', token_expira_en=None,
                                 refresh_expira_en=None, scopes='', datos={}, ultimo_error='', save=mock.MagicMock())
        sesion = SimpleNamespace(config_oauth=config, proveedor='youtube', id=4, save=mock.MagicMock(), estado='', activo=True,
                                 status=True)
        with mock.patch('youtube.oauth.revocar', return_value=True) as revocar, \
                mock.patch.object(co, 'credenciales', return_value=CREDENCIALES), mock.patch('core.funciones.log'):
            co.desconectar(peticion(), sesion)
        self.assertEqual(revocar.call_args[0][1], 'renovacion')


class ConectarTest(SimpleTestCase):
    def test_guarda_la_cuenta_con_el_perfil(self):
        req = peticion()
        perfil = {'id': 'open123', 'nombre': 'Marca Demo', 'avatar': 'https://x/a.jpg'}
        with mock.patch('tiktok.api_contenido.ClienteTikTok.perfil', return_value=perfil), \
                mock.patch('whatsapp.view_cuentas_oauth.guardar_y_volver', return_value='ok') as guardar:
            servicio.conectar(req, {'access_token': TOKEN, 'scope': 'user.info.basic,video.list'})
        red, cuenta = guardar.call_args[0][1], guardar.call_args[0][2]
        self.assertEqual((red, cuenta['id'], cuenta['nombre']), ('tiktok', 'open123', 'Marca Demo'))

    def test_sin_el_permiso_del_perfil_se_rechaza(self):
        with self.assertRaises(co.ErrorRed):
            servicio.conectar(peticion(), {'access_token': TOKEN, 'scope': 'video.list'})

    def test_otra_cuenta_pide_reconectar(self):
        config = SimpleNamespace(access_token=TOKEN, cuenta_id='viejo')
        with mock.patch('tiktok.api_contenido.ClienteTikTok.perfil', return_value={'id': 'nuevo', 'nombre': 'x', 'avatar': ''}):
            with self.assertRaises(co.ErrorRed) as ctx:
                servicio.Servicio(config).comprobar()
        self.assertTrue(ctx.exception.reconectar)


class ClienteTest(SimpleTestCase):
    def cliente(self):
        return api_contenido.ClienteTikTok(SimpleNamespace(access_token=TOKEN))

    def ok(self, datos):
        return respuesta(200, {'data': datos, 'error': {'code': 'ok', 'message': '', 'log_id': 'x'}})

    def test_perfil(self):
        with mock.patch('tiktok.api_contenido.pedir', return_value=self.ok(
                {'user': {'open_id': 'o1', 'display_name': 'Marca', 'avatar_url': 'https://x/a.jpg'}})) as llamada:
            self.assertEqual(self.cliente().perfil(), {'id': 'o1', 'nombre': 'Marca', 'avatar': 'https://x/a.jpg'})
        self.assertEqual(llamada.call_args[1]['headers']['Authorization'], f'Bearer {TOKEN}')

    def test_lista_de_videos_con_cursor(self):
        datos = {'videos': [{'id': 'v1', 'title': 'Hola', 'share_url': 'https://tiktok.com/v1', 'view_count': 10}],
                 'cursor': 123, 'has_more': True}
        with mock.patch('tiktok.api_contenido.pedir', return_value=self.ok(datos)) as llamada:
            lista = self.cliente().videos(cursor=5, cuantos=500)
        self.assertEqual((lista['videos'][0]['id'], lista['videos'][0]['vistas'], lista['cursor'], lista['hay_mas']), ('v1', 10, 123, True))
        self.assertEqual(llamada.call_args[1]['json'], {'max_count': 20, 'cursor': 5})

    def test_publicar_video_inicia_sube_y_devuelve_el_id(self):
        llamadas = []

        def falso(metodo, url, hosts, **opciones):
            llamadas.append((metodo, url, hosts))
            if url.endswith('/creator_info/query/'):
                return self.ok({'privacy_level_options': ['SELF_ONLY', 'PUBLIC_TO_EVERYONE'], 'creator_nickname': 'Marca'})
            if url.endswith('/video/init/'):
                return self.ok({'publish_id': 'p1', 'upload_url': 'https://open-upload.tiktokapis.com/video/?x=1'})
            return respuesta(200, {})
        contenido = b'0' * 1024
        with mock.patch('tiktok.api_contenido.pedir', side_effect=falso):
            resultado = self.cliente().publicar_video('Mi video', contenido, len(contenido), 'PUBLIC_TO_EVERYONE')
        self.assertEqual(resultado, {'publish_id': 'p1', 'privacidad': 'PUBLIC_TO_EVERYONE'})
        self.assertEqual(llamadas[-1][0], 'PUT')
        self.assertEqual(llamadas[-1][2], ('open-upload.tiktokapis.com',))

    def test_privacidad_no_permitida_o_sin_elegir_no_publica(self):
        enviados = {}

        def falso(metodo, url, hosts, **opciones):
            if url.endswith('/creator_info/query/'):
                return self.ok({'privacy_level_options': ['SELF_ONLY']})
            if url.endswith('/video/init/'):
                enviados.update(opciones['json'])
                return self.ok({'publish_id': 'p', 'upload_url': 'https://open-upload.tiktokapis.com/v'})
            return respuesta(200, {})
        with mock.patch('tiktok.api_contenido.pedir', side_effect=falso):
            for privacidad in ('PUBLIC_TO_EVERYONE', None):
                with self.assertRaises(co.ErrorRed) as ctx:
                    self.cliente().publicar_video('t', b'12', 2, privacidad)
                self.assertEqual(ctx.exception.mensaje, api_contenido.TEXTO_PRIVACIDAD_NO_DISPONIBLE)
            self.assertEqual(self.cliente().publicar_video('t', b'12', 2, 'SELF_ONLY')['privacidad'], 'SELF_ONLY')
        self.assertEqual(enviados['post_info']['privacy_level'], 'SELF_ONLY')
        self.assertEqual(enviados['post_info']['disable_comment'], True)

    def test_el_host_de_subida_debe_ser_de_tiktok(self):
        def falso(metodo, url, hosts, **opciones):
            if url.endswith('/creator_info/query/'):
                return self.ok({'privacy_level_options': ['SELF_ONLY']})
            return self.ok({'publish_id': 'p', 'upload_url': 'https://malo.example/subir'})
        with mock.patch('tiktok.api_contenido.pedir', side_effect=falso):
            with self.assertRaises(co.ErrorRed) as ctx:
                self.cliente().publicar_video('t', b'12', 2, 'SELF_ONLY')
        self.assertEqual(ctx.exception.motivo, 'subida')

    def test_video_vacio_o_enorme_se_rechaza_sin_llamar_a_tiktok(self):
        with mock.patch('tiktok.api_contenido.pedir') as llamada:
            for contenido, tamano in ((b'', 0), (b'12', 3), (b'1', api_contenido.MAXIMO_VIDEO + 1)):
                with self.assertRaises(co.ErrorRed):
                    self.cliente().publicar_video('t', contenido, tamano)
        llamada.assert_not_called()

    def test_estado_de_la_publicacion(self):
        with mock.patch('tiktok.api_contenido.pedir', return_value=self.ok({'status': 'PUBLISH_COMPLETE'})):
            self.assertEqual(self.cliente().estado_publicacion('p1'), {'estado': 'PUBLISH_COMPLETE', 'motivo': '', 'id_post': ''})

    def test_errores_de_tiktok_salen_con_texto_propio_y_sin_tokens(self):
        casos = (('access_token_invalid', 401, co.RECONECTAR, True), ('scope_not_authorized', 403, None, True),
                 ('rate_limit_exceeded', 429, None, False), ('algo_raro', 500, api_contenido.GENERICO, False))
        for codigo, estado, texto, reconectar in casos:
            cuerpo = {'data': {}, 'error': {'code': codigo, 'message': f'detalle con {TOKEN}', 'log_id': 'x'}}
            with mock.patch('tiktok.api_contenido.pedir', return_value=respuesta(estado, cuerpo)):
                with self.assertRaises(co.ErrorRed) as ctx:
                    self.cliente().perfil()
            self.assertEqual(ctx.exception.reconectar, reconectar, codigo)
            if texto:
                self.assertEqual(ctx.exception.mensaje, texto)
            self.assertNotIn(TOKEN, ctx.exception.mensaje)
            self.assertNotIn('detalle con', ctx.exception.mensaje)


class PermisosTest(SimpleTestCase):
    def test_las_vistas_exigen_sesion_iniciada(self):
        for vista in (views_oauth.conectarView, views_oauth.oauthInicioView, views_oauth.oauthCallbackView):
            req = RequestFactory().get('/tiktok/oauth/inicio/')
            req.user = SimpleNamespace(is_authenticated=False)
            respuesta_http = vista(req)
            self.assertEqual(respuesta_http.status_code, 302)
            self.assertIn('login', respuesta_http['Location'])

    def test_las_vistas_pasan_por_el_permiso_de_sesiones(self):
        req = peticion('/tiktok/conectar/')
        from django.http import HttpResponse
        with mock.patch('whatsapp.bandeja.con_guardia', return_value=HttpResponse('ok')) as guardia:
            self.assertEqual(views_oauth.conectarView(req).content, b'ok')
        self.assertEqual(guardia.call_args[0][1], '/whatsapp/sesiones/tiktok/')

    def test_mensajeria_apagada_sin_bandera_o_sin_credenciales(self):
        with mock.patch('seguridad.conexiones.credenciales_de', return_value={'business_app_id': 'a', 'business_secret': 's'}), \
                mock.patch('seguridad.models.Configuracion.get_instancia', return_value=SimpleNamespace(canal_tiktok_activo=False)):
            self.assertFalse(servicio.mensajeria_activa())
        with mock.patch('seguridad.conexiones.credenciales_de', return_value={'business_app_id': 'a', 'business_secret': 's'}), \
                mock.patch('seguridad.models.Configuracion.get_instancia', return_value=SimpleNamespace(canal_tiktok_activo=True)):
            self.assertTrue(servicio.mensajeria_activa())
        with mock.patch('seguridad.conexiones.credenciales_de', return_value={}), \
                mock.patch('seguridad.models.Configuracion.get_instancia', return_value=SimpleNamespace(canal_tiktok_activo=True)):
            self.assertFalse(servicio.mensajeria_activa())
