"""Pruebas de «Conectar con Instagram» (Instagram Login directo, lote 2): `instagram/login_instagram.py` y sus vistas.

Sin red: `requests.request` está parcheado con respuestas de Instagram inventadas y `whatsapp.estado_compartido` es un
sustituto en memoria (nunca el Redis real). Usan la base SQLite en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py instagram.test_login_instagram
"""
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.contrib.messages import get_messages
from django.db import connection
from django.template.loader import render_to_string
from django.test import TestCase
from django.utils import timezone

from instagram import login_instagram as li
from meta.urls import GRAPH_API_VERSION
from whatsapp import cuentas_oauth as co
from whatsapp.test_cuentas_oauth import Respuesta, base_en_memoria, estado_en_memoria

BASE = 'https://mensajeria.ejemplo.com'
APP_ID = '1122334455667788'
SECRETO = 'instagramSecretoDePrueba00000a7c1'
TOKEN_CORTO = 'IGAAcorto-secreto-1'
TOKEN_LARGO = 'IGAAlargo-secreto-2'
IG_USER_ID = '17841400000000001'
ID_DE_APP = '9988776655'
PERMISOS = ['instagram_business_basic', 'instagram_business_manage_messages', 'instagram_business_manage_comments']


class RedInstagram:
    """`requests.request` falso para Instagram: responde por (método, URL sin consulta) y guarda cada llamada."""

    def __init__(self, canje=None, largo=None, perfil=None, suscripcion=None):
        self.canje = canje or Respuesta(200, {'access_token': TOKEN_CORTO, 'user_id': IG_USER_ID,
                                              'permissions': PERMISOS})
        self.largo = largo or Respuesta(200, {'access_token': TOKEN_LARGO, 'token_type': 'bearer',
                                              'expires_in': 5183944})
        self.perfil = perfil or Respuesta(200, {'id': ID_DE_APP, 'user_id': IG_USER_ID, 'username': 'panaderiasol',
                                                'account_type': 'BUSINESS'})
        self.suscripcion = suscripcion or Respuesta(200, {'success': True})
        self.llamadas = []

    def __call__(self, metodo, url, **opciones):
        self.llamadas.append({'metodo': metodo, 'url': url, **opciones})
        assert opciones.get('timeout'), 'Toda llamada lleva tiempo máximo'
        if (metodo, url) == ('POST', 'https://api.instagram.com/oauth/access_token'):
            return self.canje
        if (metodo, url) == ('GET', 'https://graph.instagram.com/access_token'):
            return self.largo
        if (metodo, url) == ('GET', f'https://graph.instagram.com/{GRAPH_API_VERSION}/me'):
            return self.perfil
        if (metodo, url) == ('POST', f'https://graph.instagram.com/{GRAPH_API_VERSION}/me/subscribed_apps'):
            return self.suscripcion
        raise AssertionError(f'Llamada no esperada: {metodo} {url}')


def credenciales_falsas(red, filas=None):
    if red == 'instagram':
        return {'client_id': APP_ID, 'client_secret': SECRETO}
    return {'app_id': '1234567', 'app_secret': 'secreto-de-app-1'}


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.core.cache import cache
        from autenticacion.models import Usuario
        cache.clear()
        self.estado = estado_en_memoria(self)
        self.dueno = Usuario.objects.create_user(username='cliente_a', password='x', is_staff=True, is_superuser=True)
        self.otro = Usuario.objects.create_user(username='cliente_b', password='x', is_staff=True, is_superuser=True)
        self.log = mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        mock.patch('seguridad.conexiones.credenciales_de', side_effect=credenciales_falsas).start()
        mock.patch('seguridad.conexiones.base_publica', return_value=BASE).start()
        mock.patch('seguridad.conexiones.red_disponible', return_value=True).start()
        self.client.force_login(self.dueno)

    def iniciar(self, **extra):
        respuesta = self.client.get('/instagram/oauth/inicio/', extra)
        self.assertEqual(respuesta.status_code, 302, respuesta.content[:300])
        partes = urlsplit(respuesta['Location'])
        return partes, parse_qs(partes.query)

    def volver(self, red, state, code='AQcode-de-prueba#_'):
        with mock.patch('requests.request', side_effect=red):
            return self.client.get('/instagram/oauth/callback/', {'code': code, 'state': state})

    def conectar(self, red=None, code='AQcode-de-prueba#_'):
        red = red or RedInstagram()
        respuesta = self.volver(red, self.iniciar()[1]['state'][0], code)
        return red, respuesta

    def avisos(self, respuesta):
        return [str(m) for m in get_messages(respuesta.wsgi_request)]

    def crudo(self, pk):
        with connection.cursor() as cursor:
            cursor.execute('select access_token from whatsapp_configinstagram where id=%s', [pk])
            return cursor.fetchone()[0]

    def sin_tokens_en_registros(self):
        registrado = str(self.log.call_args_list)
        for secreto in (TOKEN_CORTO, TOKEN_LARGO, SECRETO):
            self.assertNotIn(secreto, registrado)


class Autorizar(Base):
    def test_la_ventana_de_instagram_lleva_los_parametros_exactos(self):
        partes, parametros = self.iniciar()
        self.assertEqual((partes.scheme, partes.netloc, partes.path), ('https', 'www.instagram.com', '/oauth/authorize'))
        self.assertEqual(parametros['client_id'], [APP_ID])
        self.assertEqual(parametros['redirect_uri'], [BASE + '/instagram/oauth/callback/'])
        self.assertEqual(parametros['response_type'], ['code'])
        self.assertEqual(parametros['scope'], ['instagram_business_basic,instagram_business_manage_messages,'
                                               'instagram_business_manage_comments,instagram_business_content_publish,'
                                               'instagram_business_manage_insights'])
        self.assertEqual(self.client.session['oauth_red_instagram']['state'], parametros['state'][0])
        self.assertNotIn(SECRETO, partes.geturl())

    def test_sin_credenciales_vuelve_al_tablero_con_el_aviso(self):
        mock.patch('seguridad.conexiones.credenciales_de', return_value={'client_id': '', 'client_secret': ''}).start()
        respuesta = self.client.get('/instagram/oauth/inicio/')
        self.assertEqual(respuesta['Location'], li.URL_TABLERO)
        self.assertIn(co.SIN_CREDENCIALES, self.avisos(respuesta))

    def test_quien_no_es_superusuario_no_la_puede_iniciar(self):
        from autenticacion.models import Usuario
        cliente = Usuario.objects.create_user(username='cliente_c', password='x', is_staff=True)
        self.assertFalse(li.disponible_para(cliente))
        self.assertTrue(li.disponible_para(self.dueno))
        with mock.patch('seguridad.conexiones.red_disponible', return_value=False):
            self.assertFalse(li.disponible_para(self.dueno))
        with mock.patch('instagram.view_login_inicio.aviso_red_no_habilitada', return_value=''), \
                mock.patch('whatsapp.bandeja.con_guardia', side_effect=lambda request, ruta, vista: vista(request)):
            self.client.force_login(cliente)
            respuesta = self.client.get('/instagram/oauth/inicio/')
        self.assertEqual(respuesta['Location'], li.URL_TABLERO)
        self.assertIn(li.SOLO_SUPERUSUARIO, self.avisos(respuesta))
        self.assertNotIn('oauth_red_instagram', self.client.session)


class Vuelta(Base):
    def test_state_distinto_se_rechaza_sin_llamar_a_instagram(self):
        from whatsapp.models import SesionWhatsApp
        self.iniciar()
        red = RedInstagram()
        respuesta = self.volver(red, 'otro-state')
        self.assertEqual(respuesta['Location'], li.URL_TABLERO)
        self.assertIn(co.VUELTA_INVALIDA, self.avisos(respuesta))
        self.assertEqual(red.llamadas, [])
        self.assertNotIn('oauth_red_instagram', self.client.session)
        self.assertEqual(SesionWhatsApp.objects.count(), 0)

    def test_state_de_otro_usuario_se_rechaza(self):
        state = self.iniciar()[1]['state'][0]
        self.client.force_login(self.otro)
        red = RedInstagram()
        self.assertIn(co.VUELTA_INVALIDA, self.avisos(self.volver(red, state)))
        self.assertEqual(red.llamadas, [])

    def test_el_code_se_usa_una_sola_vez(self):
        _red, respuesta = self.conectar()
        self.assertEqual(respuesta['Location'], li.URL_RESULTADO)
        red, respuesta = self.conectar()
        self.assertIn(co.CODE_USADO, self.avisos(respuesta))
        self.assertEqual(red.llamadas, [])

    def test_se_quita_el_numeral_final_del_code(self):
        self.assertEqual(li.limpiar_code('AQabc#_'), 'AQabc')
        self.assertEqual(li.limpiar_code(' AQabc '), 'AQabc')
        red, _respuesta = self.conectar(code='AQcon-numeral#_')
        self.assertEqual(red.llamadas[0]['data']['code'], 'AQcon-numeral')

    def test_cancelar_en_instagram(self):
        self.iniciar()
        respuesta = self.client.get('/instagram/oauth/callback/', {
            'error': 'access_denied', 'error_reason': 'user_denied', 'state': 'x'})
        self.assertEqual(respuesta['Location'], li.URL_TABLERO)
        self.assertIn(li.CANCELADO_TEXTO, self.avisos(respuesta))
        self.assertNotIn('oauth_red_instagram', self.client.session)

    def test_otro_error_de_instagram(self):
        self.iniciar()
        respuesta = self.client.get('/instagram/oauth/callback/', {'error': 'server_error', 'state': 'x'})
        self.assertIn(li.NO_AUTORIZADO, self.avisos(respuesta))

    def test_en_ventana_emergente_la_vuelta_la_cierra_y_lleva_al_resultado(self):
        state = self.iniciar(ventana='abc123def456')[1]['state'][0]
        respuesta = self.volver(RedInstagram(), state)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('data-destino="/instagram/oauth/resultado/"', respuesta.content.decode())


class Guardar(Base):
    def test_flujo_feliz_canjea_lee_el_perfil_y_guarda_la_cuenta(self):
        from whatsapp.models import ConfigInstagram, SesionWhatsApp
        antes = timezone.now()
        red, respuesta = self.conectar()
        self.assertEqual(respuesta['Location'], li.URL_RESULTADO)
        canje, largo, perfil, suscripcion = red.llamadas
        self.assertEqual(canje['data'], {'client_id': APP_ID, 'client_secret': SECRETO,
                                         'grant_type': 'authorization_code',
                                         'redirect_uri': BASE + '/instagram/oauth/callback/', 'code': 'AQcode-de-prueba'})
        self.assertEqual(largo['params'], {'grant_type': 'ig_exchange_token', 'client_secret': SECRETO,
                                           'access_token': TOKEN_CORTO})
        self.assertEqual(perfil['params'], {'fields': 'user_id,username,account_type,profile_picture_url',
                                            'access_token': TOKEN_LARGO})
        self.assertEqual(suscripcion['params'], {'subscribed_fields': 'messages,messaging_postbacks,'
                                                                      'message_reactions,messaging_seen,comments'})
        self.assertEqual(suscripcion['data'], {'access_token': TOKEN_LARGO})
        self.assertTrue(all(l['allow_redirects'] is False for l in red.llamadas))
        sesion = SesionWhatsApp.objects.get(session_id=f'instagram-{IG_USER_ID}')
        self.assertEqual((sesion.proveedor, sesion.usuario_id, sesion.estado, sesion.nombre, sesion.numero),
                         ('instagram', self.dueno.pk, 'conectado', '@panaderiasol', 'panaderiasol'))
        config = ConfigInstagram.objects.get(sesion=sesion)
        self.assertEqual((config.via, config.ig_user_id, config.page_id, config.username, config.access_token,
                          config.ultimo_error),
                         ('instagram', IG_USER_ID, '', 'panaderiasol', TOKEN_LARGO, ''))
        self.assertEqual(config.permisos, ','.join(PERMISOS))
        self.assertTrue(config.webhook_verify_token)
        esperado = antes + timedelta(seconds=5183944)
        self.assertLess(abs((config.token_expira_en - esperado).total_seconds()), 60)
        crudo = self.crudo(config.pk)
        self.assertTrue(crudo.startswith('gAAAAA'))
        self.assertNotIn(TOKEN_LARGO, crudo)
        self.assertFalse(SesionWhatsApp.objects.filter(session_id=f'instagram-{ID_DE_APP}').exists())
        resultado = self.client.get(li.URL_RESULTADO).content.decode()
        self.assertIn('Listo', resultado)
        self.assertIn('@panaderiasol', resultado)
        self.assertIn('/whatsapp/sesiones/?red=instagram', resultado)
        for secreto in (TOKEN_CORTO, TOKEN_LARGO, SECRETO):
            self.assertNotIn(secreto, resultado)
        self.assertEqual(self.client.get(li.URL_RESULTADO)['Location'], li.URL_TABLERO)
        self.sin_tokens_en_registros()

    def test_permisos_en_texto_y_respuesta_dentro_de_data(self):
        canje = Respuesta(200, {'data': [{'access_token': TOKEN_CORTO, 'user_id': IG_USER_ID,
                                          'permissions': 'instagram_business_basic, instagram_business_manage_comments'}]})
        from whatsapp.models import ConfigInstagram
        self.conectar(RedInstagram(canje=canje))
        config = ConfigInstagram.objects.get(ig_user_id=IG_USER_ID)
        self.assertEqual(config.permisos, 'instagram_business_basic,instagram_business_manage_comments')

    def test_cuenta_de_otro_equipo_no_se_toca(self):
        from whatsapp.models import ConfigInstagram, SesionWhatsApp
        ajena = SesionWhatsApp.objects.create(session_id=f'instagram-{IG_USER_ID}', proveedor='instagram',
                                              usuario=self.otro, nombre='Panadería de B', estado='conectado')
        ConfigInstagram.objects.create(sesion=ajena, ig_user_id=IG_USER_ID, page_id='111', access_token='EAAGtoken-de-b',
                                       webhook_verify_token='v' * 20)
        red, respuesta = self.conectar()
        self.assertEqual(respuesta['Location'], li.URL_RESULTADO)
        resultado = self.client.get(li.URL_RESULTADO).content.decode()
        self.assertIn('No se conectó nada', resultado)
        self.assertIn('Conectada en otro equipo', resultado)
        ajena.refresh_from_db()
        config = ajena.config_instagram
        self.assertEqual((ajena.usuario_id, config.access_token, config.via, config.page_id),
                         (self.otro.pk, 'EAAGtoken-de-b', 'facebook', '111'))
        self.assertFalse(any(l['url'].endswith('/subscribed_apps') for l in red.llamadas))

    def test_reconectar_la_propia_conectada_por_facebook_pasa_a_instagram(self):
        from whatsapp.models import ConfigInstagram, SesionWhatsApp
        propia = SesionWhatsApp.objects.create(session_id=f'instagram-{IG_USER_ID}', proveedor='instagram',
                                               usuario=self.dueno, nombre='Mi panadería', estado='error')
        ConfigInstagram.objects.create(sesion=propia, ig_user_id=IG_USER_ID, page_id='111', username='panaderiasol',
                                       access_token='EAAGpagina-vieja', webhook_verify_token='v' * 20)
        self.conectar()
        self.assertEqual(SesionWhatsApp.objects.filter(proveedor='instagram').count(), 1)
        propia.refresh_from_db()
        config = ConfigInstagram.objects.get(sesion=propia)
        self.assertEqual((propia.nombre, propia.estado), ('Mi panadería', 'conectado'))
        self.assertEqual((config.via, config.page_id, config.access_token, config.webhook_verify_token),
                         ('instagram', '', TOKEN_LARGO, 'v' * 20))
        self.assertIn('Acceso renovado', self.client.get(li.URL_RESULTADO).content.decode())

    def test_suscripcion_fallida_guarda_la_cuenta_y_el_error(self):
        from whatsapp.models import ConfigInstagram, SesionWhatsApp
        self.conectar(RedInstagram(suscripcion=Respuesta(400, {'error': {'message': 'Invalid OAuth access_token'}})))
        sesion = SesionWhatsApp.objects.get(session_id=f'instagram-{IG_USER_ID}', status=True)
        config = ConfigInstagram.objects.get(sesion=sesion)
        self.assertEqual((config.access_token, config.ultimo_error), (TOKEN_LARGO, li.SIN_SUSCRIPCION))
        resultado = self.client.get(li.URL_RESULTADO).content.decode()
        self.assertIn('Instagram no activó los avisos', resultado)
        self.assertNotIn('Invalid OAuth', resultado)

    def test_suscripcion_sin_respuesta_tambien_guarda(self):
        from whatsapp.models import ConfigInstagram
        red = RedInstagram()
        llamar = red.__call__

        def sin_respuesta(metodo, url, **opciones):
            import requests
            if url.endswith('/subscribed_apps'):
                raise requests.Timeout('lento')
            return llamar(metodo, url, **opciones)
        self.conectar(sin_respuesta)
        self.assertEqual(ConfigInstagram.objects.get(ig_user_id=IG_USER_ID).ultimo_error, li.SIN_SUSCRIPCION)


class Errores(Base):
    def test_canje_rechazado_no_muestra_la_respuesta_de_instagram(self):
        from whatsapp.models import SesionWhatsApp
        crudo = {'error_type': 'OAuthException', 'code': 400, 'error_message': 'Invalid code access_token=IGAAfiltrado'}
        red, respuesta = self.conectar(RedInstagram(canje=Respuesta(400, crudo)))
        avisos = self.avisos(respuesta)
        self.assertIn(li.CANJE_RECHAZADO, avisos)
        self.assertNotIn('IGAAfiltrado', str(avisos))
        self.assertEqual(len(red.llamadas), 1)
        self.assertEqual(SesionWhatsApp.objects.count(), 0)

    def test_sin_token_largo_no_guarda_el_corto(self):
        from whatsapp.models import SesionWhatsApp
        _red, respuesta = self.conectar(RedInstagram(largo=Respuesta(400, {'error': {'message': 'x'}})))
        self.assertIn(li.SIN_TOKEN_LARGO, self.avisos(respuesta))
        self.assertEqual(SesionWhatsApp.objects.count(), 0)

    def test_perfil_sin_user_id_o_personal(self):
        from whatsapp.models import SesionWhatsApp
        _red, respuesta = self.conectar(RedInstagram(perfil=Respuesta(200, {'id': ID_DE_APP, 'username': 'x'})))
        self.assertIn(li.SIN_PERFIL, self.avisos(respuesta))
        personal = Respuesta(200, {'user_id': IG_USER_ID, 'username': 'x', 'account_type': 'PERSONAL'})
        _red, respuesta = self.conectar(RedInstagram(perfil=personal), code='AQotro')
        self.assertIn(li.NO_PROFESIONAL, self.avisos(respuesta))
        self.assertEqual(SesionWhatsApp.objects.count(), 0)

    def test_instagram_no_responde(self):
        import requests

        def caida(metodo, url, **opciones):
            raise requests.ConnectionError('sin red')
        _red, respuesta = self.conectar(caida)
        self.assertIn(co.FALLO_DE_RED['red'], self.avisos(respuesta))


class Boton(Base):
    def pintar(self, **contexto):
        return render_to_string('whatsapp/sesiones/_pane_instagram.html', contexto)

    def test_con_instagram_login_va_primero_y_facebook_queda_secundario(self):
        html = self.pintar(instagram_login=True)
        self.assertIn('href="/instagram/oauth/inicio/" class="conex-btn conex-btn-primary" data-conectar-red', html)
        self.assertIn('href="/facebook/oauth/inicio/?desde=instagram" class="conex-btn conex-btn-light" '
                      'data-conectar-red', html)
        self.assertIn('Conectar con Instagram', html)
        self.assertIn('Con página de Facebook', html)
        self.assertLess(html.index('href="/facebook/oauth/inicio/'), html.index('href="/instagram/oauth/inicio/'))
        self.assertNotIn('outline', html)
        self.assertNotIn('style=', html)

    def test_sin_instagram_login_queda_como_antes(self):
        html = self.pintar(instagram_login=False)
        self.assertNotIn('/instagram/oauth/inicio/', html)
        self.assertIn('href="/facebook/oauth/inicio/?desde=instagram" class="conex-btn conex-btn-primary" '
                      'data-conectar-red', html)

    def test_el_tablero_lo_muestra_solo_al_superusuario_con_credenciales(self):
        self.assertTrue(self.client.get('/whatsapp/sesiones/').context['instagram_login'])
        with mock.patch('seguridad.conexiones.red_disponible', return_value=False):
            self.assertFalse(self.client.get('/whatsapp/sesiones/').context['instagram_login'])
