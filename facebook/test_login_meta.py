"""Pruebas de "Conectar con Facebook" (`facebook/login_meta.py` y `facebook/view_login_meta.py`), sin red.

`requests.request` está parcheado con respuestas de Meta inventadas y `whatsapp.estado_compartido` es un sustituto en
memoria (nunca el Redis real). Usan la base SQLite en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py facebook.test_login_meta
"""
import time
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.utils.html import escape

from facebook import login_meta as lm
from meta.urls import build_graph_url
from whatsapp.test_cuentas_oauth import Respuesta, base_en_memoria, estado_en_memoria

BASE = 'https://mensajeria.ejemplo.com'
TOKEN_CORTO = 'EAAGcorto-secreto-1'
TOKEN_LARGO = 'EAAGlargo-secreto-2'
TOKEN_PAGINA = 'EAAGpagina-secreto-3'
TOKEN_PAGINA_2 = 'EAAGpagina-secreto-4'


class RedMeta:
    """`requests.request` falso para Graph: responde por (método, ruta sin versión) y guarda cada llamada."""

    def __init__(self, canje=None, cuentas=None, anuncios=None, suscripcion=None):
        self.canje = canje or Respuesta(200, {'access_token': TOKEN_CORTO})
        self.cuentas = cuentas or Respuesta(200, {'data': [
            {'id': '111', 'name': 'Panadería Sol', 'access_token': TOKEN_PAGINA,
             'instagram_business_account': {'id': '17841', 'username': 'panaderiasol'}},
            {'id': '222', 'name': 'Taller Luna', 'access_token': TOKEN_PAGINA_2},
        ]})
        self.anuncios = anuncios or Respuesta(200, {'data': [
            {'id': 'act_9001', 'account_id': '9001', 'name': 'Campañas Sol', 'currency': 'USD'}]})
        self.suscripcion = suscripcion or Respuesta(200, {'success': True})
        self.llamadas = []

    def __call__(self, metodo, url, **opciones):
        self.llamadas.append({'metodo': metodo, 'url': url, **opciones})
        ruta = url.replace(build_graph_url('/'), '/')
        parametros = opciones.get('params') or {}
        if metodo == 'GET' and ruta == '/oauth/access_token':
            if parametros.get('grant_type') == 'fb_exchange_token':
                return Respuesta(200, {'access_token': TOKEN_LARGO, 'expires_in': 5183944})
            return self.canje
        if metodo == 'GET' and ruta == '/me/accounts':
            return self.cuentas
        if metodo == 'GET' and ruta == '/me/adaccounts':
            return self.anuncios
        if metodo == 'POST' and ruta.endswith('/subscribed_apps'):
            return self.suscripcion
        raise AssertionError(f'Llamada no esperada: {metodo} {url}')


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.core.cache import cache
        from autenticacion.models import Usuario
        from seguridad.conexiones import guardar_config_login_meta
        cache.clear()
        self.estado = estado_en_memoria(self)
        self.dueno = Usuario.objects.create_user(username='cliente_a', password='x', is_staff=True, is_superuser=True)
        self.otro = Usuario.objects.create_user(username='cliente_b', password='x', is_staff=True, is_superuser=True)
        self.log = mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        mock.patch('seguridad.conexiones.credenciales_de',
                   side_effect=lambda red, filas=None: {'app_id': '1234567', 'app_secret': 'secreto-de-app-1'}).start()
        mock.patch('seguridad.conexiones.base_publica', return_value=BASE).start()
        mock.patch('seguridad.conexiones.red_disponible', return_value=True).start()
        guardar_config_login_meta('555000111', '555000222')
        self.client.force_login(self.dueno)

    def iniciar(self, desde='facebook', **extra):
        respuesta = self.client.get('/facebook/oauth/inicio/', {'desde': desde, **extra})
        self.assertEqual(respuesta.status_code, 302, respuesta.content[:300])
        return parse_qs(urlsplit(respuesta['Location']).query)

    def volver(self, red, state, code='AQcode-de-prueba'):
        with mock.patch('requests.request', side_effect=red):
            return self.client.get('/facebook/oauth/callback/', {'code': code, 'state': state})

    def crudo(self, tabla, pk, campo='access_token'):
        with connection.cursor() as cursor:
            cursor.execute(f'select {campo} from {tabla} where id=%s', [pk])
            return cursor.fetchone()[0]


class State(Base):
    def test_el_dialogo_lleva_config_id_state_firmado_y_url_de_retorno_fija(self):
        parametros = self.iniciar()
        self.assertEqual(parametros['config_id'], ['555000111'])
        self.assertEqual(parametros['client_id'], ['1234567'])
        self.assertEqual(parametros['redirect_uri'], [BASE + '/facebook/oauth/callback/'])
        self.assertEqual(parametros['response_type'], ['code'])
        datos = lm.leer_state(parametros['state'][0])
        self.assertEqual((datos['u'], datos['d']), (self.dueno.pk, 'facebook'))
        self.assertEqual(self.client.session[lm.CLAVE_STATE]['nonce'], datos['n'])
        anuncios = self.client.get('/facebook/oauth/inicio/', {'desde': 'anuncios', 'cuenta': '999'})
        self.assertContains(anuncios, escape(lm.CUENTA_WHATSAPP))

    def test_state_alterado_se_rechaza_sin_llamar_a_meta(self):
        state = self.iniciar()['state'][0]
        red = RedMeta()
        respuesta = self.volver(red, state[:-2] + ('AA' if not state.endswith('AA') else 'BB'))
        self.assertContains(respuesta, escape(lm.VENCIDO))
        self.assertEqual(red.llamadas, [])
        self.assertNotIn(lm.CLAVE_STATE, self.client.session)

    def test_state_reutilizado_se_rechaza(self):
        state = self.iniciar()['state'][0]
        self.assertEqual(self.volver(RedMeta(), state).status_code, 302)
        red = RedMeta()
        respuesta = self.volver(red, state, code='AQotro-code')
        self.assertContains(respuesta, escape(lm.VENCIDO))
        self.assertEqual(red.llamadas, [])

    def test_code_reutilizado_se_rechaza(self):
        self.volver(RedMeta(), self.iniciar()['state'][0])
        red = RedMeta()
        self.assertContains(self.volver(red, self.iniciar()['state'][0]), escape(lm.CODE_USADO))
        self.assertEqual(red.llamadas, [])

    def test_state_de_otro_usuario_se_rechaza(self):
        state = self.iniciar()['state'][0]
        self.client.force_login(self.otro)
        red = RedMeta()
        respuesta = self.volver(red, state)
        self.assertContains(respuesta, escape(lm.VENCIDO))
        self.assertEqual(red.llamadas, [])

    def test_state_vencido_se_rechaza(self):
        state = self.iniciar()['state'][0]
        sesion = self.client.session
        sesion[lm.CLAVE_STATE] = {**sesion[lm.CLAVE_STATE], 'creado': int(time.time()) - lm.VIGENCIA_SEG - 5}
        sesion.save()
        self.assertContains(self.volver(RedMeta(), state), escape(lm.VENCIDO))


class Paginas(Base):
    def _hasta_elegir(self, desde='facebook', red=None):
        red = red or RedMeta()
        respuesta = self.volver(red, self.iniciar(desde)['state'][0])
        self.assertEqual(respuesta['Location'], '/facebook/oauth/elegir/')
        return red

    def test_flujo_feliz_paginas_e_instagram_con_tokens_cifrados(self):
        from whatsapp.models import ConfigInstagram, ConfigMessenger, SesionWhatsApp
        red = self._hasta_elegir()
        canje = red.llamadas[0]['params']
        self.assertEqual((canje['code'], canje['redirect_uri']), ('AQcode-de-prueba', BASE + '/facebook/oauth/callback/'))
        self.assertEqual(red.llamadas[2]['params']['access_token'], TOKEN_LARGO)
        guardado = str(self.estado.datos)
        for token in (TOKEN_CORTO, TOKEN_LARGO, TOKEN_PAGINA, TOKEN_PAGINA_2):
            self.assertNotIn(token, guardado)
        html = self.client.get('/facebook/oauth/elegir/').content.decode()
        for texto in ('Panadería Sol', '@panaderiasol', 'Taller Luna', 'Esto es lo que pasará', 'Conectar lo marcado'):
            self.assertIn(texto, html)
        for token in (TOKEN_PAGINA, TOKEN_PAGINA_2, TOKEN_LARGO):
            self.assertNotIn(token, html)
        self.assertEqual(SesionWhatsApp.objects.count(), 0)
        with mock.patch('requests.request', side_effect=red):
            respuesta = self.client.post('/facebook/oauth/elegir/', {'pagina': ['111'], 'instagram': ['17841']})
        self.assertEqual(respuesta['Location'], '/facebook/oauth/resultado/')
        pagina = SesionWhatsApp.objects.get(session_id='messenger-111')
        cuenta = SesionWhatsApp.objects.get(session_id='instagram-17841')
        self.assertEqual((pagina.proveedor, pagina.usuario_id, pagina.estado, pagina.nombre),
                         ('messenger', self.dueno.pk, 'conectado', 'Panadería Sol'))
        self.assertEqual((cuenta.proveedor, cuenta.usuario_id, cuenta.numero), ('instagram', self.dueno.pk, 'panaderiasol'))
        self.assertFalse(SesionWhatsApp.objects.filter(session_id='messenger-222').exists())
        fb = ConfigMessenger.objects.get(sesion=pagina)
        ig = ConfigInstagram.objects.get(sesion=cuenta)
        self.assertEqual((fb.page_id, fb.page_name, fb.access_token), ('111', 'Panadería Sol', TOKEN_PAGINA))
        self.assertEqual((ig.ig_user_id, ig.page_id, ig.username, ig.access_token),
                         ('17841', '111', 'panaderiasol', TOKEN_PAGINA))
        self.assertTrue(fb.webhook_verify_token)
        for tabla, pk in (('whatsapp_configmessenger', fb.pk), ('whatsapp_configinstagram', ig.pk)):
            crudo = self.crudo(tabla, pk)
            self.assertTrue(crudo.startswith('gAAAAA'))
            self.assertNotIn(TOKEN_PAGINA, crudo)
        suscripciones = [l for l in red.llamadas if l['metodo'] == 'POST']
        self.assertEqual(len(suscripciones), 1)
        self.assertTrue(suscripciones[0]['url'].endswith('/111/subscribed_apps'))
        self.assertEqual(suscripciones[0]['data']['subscribed_fields'], lm.CAMPOS_SUSCRIPCION)
        resultado = self.client.get('/facebook/oauth/resultado/').content.decode()
        self.assertIn('Listo', resultado)
        self.assertIn('@panaderiasol', resultado)
        self.assertNotIn(TOKEN_PAGINA, resultado)
        self.assertEqual(self.client.get('/facebook/oauth/resultado/')['Location'], '/whatsapp/sesiones/')
        self.assertIsNone(self.client.session.get(lm.CLAVE_PENDIENTE))

    def test_nada_se_crea_sin_aceptacion(self):
        from whatsapp.models import ConfigMessenger, SesionWhatsApp
        self._hasta_elegir()
        self.client.get('/facebook/oauth/elegir/')
        self.assertContains(self.client.post('/facebook/oauth/elegir/', {}), escape(lm.NADA_ELEGIDO))
        self.assertEqual((SesionWhatsApp.objects.count(), ConfigMessenger.objects.count()), (0, 0))
        self.client.force_login(self.otro)
        self.assertContains(self.client.post('/facebook/oauth/elegir/', {'pagina': ['111']}), escape(lm.VENCIDO))
        self.assertEqual(SesionWhatsApp.objects.count(), 0)

    def test_desde_instagram_marca_solo_instagram(self):
        self._hasta_elegir('instagram')
        html = self.client.get('/facebook/oauth/elegir/').content.decode()
        self.assertRegex(html, r'name="instagram" id="flm-ig-1" value="17841" checked')
        self.assertNotRegex(html, r'name="pagina" id="flm-fb-1" value="111" checked')

    def test_pagina_de_otro_cliente_no_se_toma(self):
        from whatsapp.models import ConfigMessenger, SesionWhatsApp
        ajena = SesionWhatsApp.objects.create(session_id='messenger-111', proveedor='messenger', usuario=self.otro,
                                              nombre='Panadería de B', estado='conectado')
        ConfigMessenger.objects.create(sesion=ajena, page_id='111', page_name='Panadería de B',
                                       access_token='EAAGtoken-de-b', webhook_verify_token='v' * 20)
        red = self._hasta_elegir()
        html = self.client.get('/facebook/oauth/elegir/').content.decode()
        self.assertIn('Conectada en otro equipo', html)
        self.assertRegex(html, r'name="pagina" id="flm-fb-1" value="111" disabled')
        with mock.patch('requests.request', side_effect=red):
            self.client.post('/facebook/oauth/elegir/', {'pagina': ['111', '222']})
        resultado = self.client.get('/facebook/oauth/resultado/').content.decode()
        self.assertIn(lm.OTRO_EQUIPO, resultado)
        ajena.refresh_from_db()
        self.assertEqual((ajena.usuario_id, ajena.config_messenger.access_token), (self.otro.pk, 'EAAGtoken-de-b'))
        self.assertEqual(SesionWhatsApp.objects.get(session_id='messenger-222').usuario_id, self.dueno.pk)
        self.assertFalse(any(l['url'].endswith('/111/subscribed_apps') for l in red.llamadas))

    def test_reconectar_la_propia_renueva_el_token_sin_cambiar_el_nombre(self):
        from whatsapp.models import ConfigMessenger, SesionWhatsApp
        propia = SesionWhatsApp.objects.create(session_id='messenger-111', proveedor='messenger', usuario=self.dueno,
                                               nombre='Mi panadería', estado='error')
        ConfigMessenger.objects.create(sesion=propia, page_id='111', access_token='viejo', webhook_verify_token='v' * 20)
        red = self._hasta_elegir()
        self.assertIn('Ya es tuya', self.client.get('/facebook/oauth/elegir/').content.decode())
        with mock.patch('requests.request', side_effect=red):
            self.client.post('/facebook/oauth/elegir/', {'pagina': ['111']})
        propia.refresh_from_db()
        self.assertEqual((propia.nombre, propia.estado, propia.config_messenger.access_token),
                         ('Mi panadería', 'conectado', TOKEN_PAGINA))
        self.assertIn('Acceso renovado', self.client.get('/facebook/oauth/resultado/').content.decode())

    def test_suscripcion_fallida_avisa_sin_deshacer_la_conexion(self):
        from whatsapp.models import SesionWhatsApp
        red = self._hasta_elegir(red=RedMeta(suscripcion=Respuesta(400, {'error': {'message': 'Invalid OAuth'}})))
        with mock.patch('requests.request', side_effect=red):
            self.client.post('/facebook/oauth/elegir/', {'pagina': ['111']})
        self.assertTrue(SesionWhatsApp.objects.filter(session_id='messenger-111', status=True).exists())
        self.assertIn('Meta no activó los avisos', self.client.get('/facebook/oauth/resultado/').content.decode())


class ErroresDeMeta(Base):
    def test_canje_rechazado_muestra_texto_llano_sin_la_respuesta_de_meta(self):
        from whatsapp.models import SesionWhatsApp
        crudo = {'error': {'message': 'Error validating verification code. access_token=EAAGfiltrado', 'code': 100}}
        respuesta = self.volver(RedMeta(canje=Respuesta(400, crudo)), self.iniciar()['state'][0])
        html = respuesta.content.decode()
        self.assertIn(escape(lm.CANJE_RECHAZADO), html)
        self.assertNotIn('EAAGfiltrado', html)
        self.assertNotIn('validating', html)
        self.assertEqual(SesionWhatsApp.objects.count(), 0)

    def test_listar_paginas_falla_o_vuelve_vacio(self):
        respuesta = self.volver(RedMeta(cuentas=Respuesta(500, {'error': {'message': 'boom'}})), self.iniciar()['state'][0])
        self.assertContains(respuesta, escape(lm.SIN_LECTURA))
        respuesta = self.volver(RedMeta(cuentas=Respuesta(200, {'data': []})), self.iniciar()['state'][0], code='AQdos')
        self.assertContains(respuesta, 'no administra ninguna página')

    def test_cancelar_en_meta(self):
        self.iniciar()
        respuesta = self.client.get('/facebook/oauth/callback/', {'error': 'access_denied', 'state': 'x'})
        self.assertContains(respuesta, escape(lm.CANCELADO))
        self.assertNotIn(lm.CLAVE_STATE, self.client.session)

    def test_sin_config_id_el_administrador_ve_ir_a_conexiones(self):
        from seguridad.conexiones import guardar_config_login_meta
        guardar_config_login_meta('', '')
        respuesta = self.client.get('/facebook/oauth/inicio/', {'desde': 'facebook'})
        self.assertContains(respuesta, escape(lm.SIN_CONFIGURAR))
        self.assertContains(respuesta, 'Ir a Conexiones')


class Anuncios(Base):
    def _cuenta_whatsapp(self, usuario):
        from whatsapp.models import ConfigMeta, SesionWhatsApp
        sesion = SesionWhatsApp.objects.create(session_id=f'wa-{usuario.pk}', proveedor='meta', usuario=usuario,
                                               nombre='Ventas', numero='593900000000', estado='conectado')
        ConfigMeta.objects.create(sesion=sesion, waba_id='1', phone_number_id=f'2{usuario.pk}',
                                  access_token='EAAGwhatsapp', webhook_verify_token='v' * 20)
        return sesion

    def test_flujo_feliz_guarda_cuenta_publicitaria_y_token_cifrado(self):
        from whatsapp.models import ConfigMeta
        sesion = self._cuenta_whatsapp(self.dueno)
        parametros = self.iniciar('anuncios', cuenta=sesion.pk)
        self.assertEqual(parametros['config_id'], ['555000222'])
        red = RedMeta()
        self.assertEqual(self.volver(red, parametros['state'][0])['Location'], '/facebook/oauth/elegir/')
        html = self.client.get('/facebook/oauth/elegir/').content.decode()
        self.assertIn('Campañas Sol', html)
        self.assertIn('ads_read', html)
        self.assertNotIn(TOKEN_LARGO, html)
        self.assertEqual(ConfigMeta.objects.get(sesion=sesion).ad_account_id, '')
        self.client.post('/facebook/oauth/elegir/', {'cuenta_publicitaria': 'act_9001'})
        config = ConfigMeta.objects.get(sesion=sesion)
        self.assertEqual((config.ad_account_id, config.ads_access_token), ('act_9001', TOKEN_LARGO))
        crudo = self.crudo('whatsapp_configmeta', config.pk, 'ads_access_token')
        self.assertTrue(crudo.startswith('gAAAAA'))
        self.assertNotIn(TOKEN_LARGO, crudo)
        self.assertIn('Campañas Sol', self.client.get('/facebook/oauth/resultado/').content.decode())

    def test_cuenta_de_whatsapp_de_otro_usuario_se_rechaza(self):
        ajena = self._cuenta_whatsapp(self.otro)
        respuesta = self.client.get('/facebook/oauth/inicio/', {'desde': 'anuncios', 'cuenta': ajena.pk})
        self.assertContains(respuesta, escape(lm.CUENTA_WHATSAPP))

    def test_cuenta_publicitaria_que_no_vino_de_meta_se_rechaza(self):
        from whatsapp.models import ConfigMeta
        sesion = self._cuenta_whatsapp(self.dueno)
        self.volver(RedMeta(), self.iniciar('anuncios', cuenta=sesion.pk)['state'][0])
        self.assertContains(self.client.post('/facebook/oauth/elegir/', {'cuenta_publicitaria': 'act_666'}),
                            lm.NADA_ELEGIDO)
        self.assertEqual(ConfigMeta.objects.get(sesion=sesion).ad_account_id, '')


class TokenManualYConfiguracion(Base):
    def test_token_manual_solo_para_la_administracion(self):
        from django.test import RequestFactory
        from autenticacion.models import Usuario
        from facebook import view_cuentas as fb
        from instagram import view_cuentas as ig
        cliente = Usuario.objects.create_user(username='cliente_c', password='x', is_staff=True)
        mock.patch('seguridad.conexiones.red_habilitada', return_value=True).start()
        for modulo in (fb, ig):
            for datos in ({'action': 'add', 'access_token': 'EAAGx'}, {'action': 'autodetectar', 'access_token': 'x'},
                          {'action': 'change', 'pk': '1', 'access_token': 'EAAGx'}):
                request = RequestFactory().post('/', datos)
                request.user = cliente
                respuesta = modulo._procesar_accion(request)
                self.assertIn('solo para la administración', respuesta.content.decode('unicode_escape'))

    def test_token_cifrado_tambien_en_la_conexion_manual_y_filas_viejas_se_leen(self):
        from whatsapp.models import ConfigInstagram, SesionWhatsApp
        sesion = SesionWhatsApp.objects.create(session_id='instagram-9', proveedor='instagram', usuario=self.dueno)
        config = ConfigInstagram.objects.create(sesion=sesion, ig_user_id='9', page_id='8', access_token='EAAGmanual',
                                                webhook_verify_token='v' * 20)
        self.assertEqual(config.access_token, 'EAAGmanual')
        self.assertTrue(self.crudo('whatsapp_configinstagram', config.pk).startswith('gAAAAA'))
        with connection.cursor() as cursor:
            cursor.execute('update whatsapp_configinstagram set access_token=%s where id=%s', ['EAAGviejo', config.pk])
        self.assertEqual(ConfigInstagram.objects.get(pk=config.pk).access_token, 'EAAGviejo')
        self.assertEqual(SesionWhatsApp.objects.get(pk=sesion.pk).config_instagram.access_token, 'EAAGviejo')

    def test_config_ids_en_credenciales_y_guia_en_conexiones(self):
        from seguridad import conexiones as cx
        from seguridad.forms import CredencialMetaAppForm
        self.assertEqual((cx.config_login_meta('paginas'), cx.config_login_meta('anuncios')), ('555000111', '555000222'))
        cx.guardar_config_login_meta('555000111', '')
        self.assertEqual(cx.config_login_meta('anuncios'), '555000111')
        with self.assertRaises(cx.ErrorDeValidacion):
            cx.guardar_config_login_meta('abc', '')
        form = CredencialMetaAppForm()
        self.assertEqual(form.initial['config_paginas'], '555000111')
        self.assertIn('config_anuncios', form.fields)
        pasos = ' '.join(cx.documentacion('meta', 'config_paginas')['pasos'])
        for permiso in cx.PERMISOS_LOGIN_PAGINAS + cx.PERMISOS_LOGIN_OPCIONALES:
            self.assertIn(permiso, pasos)
        self.assertIn('ads_read', ' '.join(cx.documentacion('meta', 'config_anuncios')['pasos']))
        datos = {d['clave']: d for d in cx._DEFINICION['meta']['datos']}
        self.assertEqual(datos['oauth_paginas']['ruta'], '/facebook/oauth/callback/')
        campos = {c['nombre']: c for c in cx._credenciales_meta((None, '1', 's', 'pantalla'))['grupos'][0]['campos']}
        self.assertEqual(campos['config_paginas']['valor'], '555000111')
        self.assertTrue(campos['config_paginas']['pasos'])


class Chequeos(TestCase):
    def test_run_checks_sin_errores(self):
        from django.core import checks
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])


class MigracionTokens(TransactionTestCase):
    """whatsapp 0083 con MigrationExecutor sobre la SQLite en memoria: ida, vuelta, idempotencia y parada sin cambios."""
    HOJA = ('whatsapp', '0083_tokens_paginas_cifrados')
    ANTERIOR = ('whatsapp', '0082_metricas_diarias')

    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def _migrar(self, destino):
        from django.db.migrations.executor import MigrationExecutor
        MigrationExecutor(connection).migrate([destino])

    def _crudo(self, tabla, pk):
        with connection.cursor() as cursor:
            cursor.execute(f'select access_token from {tabla} where id=%s', [pk])
            return cursor.fetchone()[0]

    def _poner(self, tabla, pk, valor):
        with connection.cursor() as cursor:
            cursor.execute(f'update {tabla} set access_token=%s where id=%s', [valor, pk])

    def _paso(self, funcion):
        import importlib
        from django.db.migrations.loader import MigrationLoader
        modulo = importlib.import_module('whatsapp.migrations.0083_tokens_paginas_cifrados')
        apps = MigrationLoader(connection).project_state(self.HOJA).apps
        with connection.schema_editor() as editor:
            getattr(modulo, funcion)(apps, editor)

    def test_ida_vuelta_idempotencia_y_token_ajeno(self):
        from cryptography.fernet import Fernet
        from core.crypto import decrypt_text
        from whatsapp.models import ConfigInstagram, ConfigMessenger, SesionWhatsApp
        fb_tabla, ig_tabla = ConfigMessenger._meta.db_table, ConfigInstagram._meta.db_table
        s1 = SesionWhatsApp.objects.create(session_id='messenger-m1', proveedor='messenger')
        s2 = SesionWhatsApp.objects.create(session_id='instagram-m2', proveedor='instagram')
        fb = ConfigMessenger.objects.create(sesion=s1, page_id='m1', access_token='EAAGuno', webhook_verify_token='v')
        ig = ConfigInstagram.objects.create(sesion=s2, ig_user_id='m2', page_id='m1', access_token='EAAGdos',
                                            webhook_verify_token='v')
        self.assertTrue(self._crudo(ig_tabla, ig.pk).startswith('gAAAAA'))
        self._poner(fb_tabla, fb.pk, 'EAAGviejo')
        self.assertEqual(ConfigMessenger.objects.get(pk=fb.pk).access_token, 'EAAGviejo')
        try:
            self._migrar(self.ANTERIOR)
            self.assertEqual((self._crudo(fb_tabla, fb.pk), self._crudo(ig_tabla, ig.pk)), ('EAAGviejo', 'EAAGdos'))
            self._migrar(self.HOJA)
            cifrados = (self._crudo(fb_tabla, fb.pk), self._crudo(ig_tabla, ig.pk))
            self.assertTrue(all(c.startswith('gAAAAA') for c in cifrados))
            self.assertEqual(tuple(decrypt_text(c) for c in cifrados), ('EAAGviejo', 'EAAGdos'))
            from django.db.migrations.loader import MigrationLoader
            historico = MigrationLoader(connection).project_state(self.HOJA).apps.get_model('whatsapp', 'ConfigInstagram')
            self.assertEqual(historico.objects.get(pk=ig.pk).access_token, 'EAAGdos')
            self._paso('cifrar')
            self.assertEqual((self._crudo(fb_tabla, fb.pk), self._crudo(ig_tabla, ig.pk)), cifrados)
            ajeno = Fernet(Fernet.generate_key()).encrypt(b'EAAGotra-clave').decode('ascii')
            self._poner(fb_tabla, fb.pk, ajeno)
            self._poner(ig_tabla, ig.pk, 'EAAGclaro')
            for funcion in ('cifrar', 'descifrar'):
                with self.assertRaises(RuntimeError) as error:
                    self._paso(funcion)
                self.assertNotIn('EAAG', str(error.exception))
                self.assertEqual((self._crudo(fb_tabla, fb.pk), self._crudo(ig_tabla, ig.pk)), (ajeno, 'EAAGclaro'))
            self._poner(fb_tabla, fb.pk, 'EAAGviejo')
            self._paso('cifrar')
            self._paso('descifrar')
            self.assertEqual((self._crudo(fb_tabla, fb.pk), self._crudo(ig_tabla, ig.pk)), ('EAAGviejo', 'EAAGclaro'))
        finally:
            from django.db.migrations.executor import MigrationExecutor
            ejecutor = MigrationExecutor(connection)
            ejecutor.migrate(ejecutor.loader.graph.leaf_nodes())

    def test_sin_migraciones_pendientes(self):
        from django.apps import apps
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ProjectState
        cargador = MigrationLoader(None, ignore_no_migrations=True)
        cambios = MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(apps)).changes(
            graph=cargador.graph, trim_to_apps={'whatsapp'})
        self.assertEqual(cambios, {})
        self.assertEqual(len(cargador.graph.leaf_nodes('whatsapp')), 1)
        self.assertIn(self.HOJA, cargador.graph.forwards_plan(cargador.graph.leaf_nodes('whatsapp')[0]))
