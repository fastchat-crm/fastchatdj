"""Pruebas de «Conectar con Instagram» con el inicio de sesión unificado (`instagram/funciones_unificado.py`, sus vistas,
la vía `unificado` de `meta/instagram.py`, la baja con `DELETE subscribed_apps` y los repetidos del webhook).

Sin red: `requests.request` está parcheado con respuestas de Meta inventadas y `whatsapp.estado_compartido` es un
sustituto en memoria (nunca el Redis real). Base SQLite en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py instagram.test_login_unificado
"""
import hashlib
import hmac
import json
import logging
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.contrib.messages import get_messages
from django.db import connection
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase

from instagram import funciones_unificado as fu
from meta.instagram import InstagramService
from meta.urls import GRAPH_API_VERSION
from seguridad import conexiones as cx
from whatsapp.test_cuentas_oauth import Respuesta, base_en_memoria, estado_en_memoria

BASE = 'https://mensajeria.ejemplo.com'
FB = f'https://graph.facebook.com/{GRAPH_API_VERSION}'
APP_ID = '1038170278727477'
SECRETO_APP = 'metaSecretoDeAppDePrueba0000000d4e5'
CONFIG_ID = '1643169974164325'
TOKEN = 'EAAGtoken-unificado-secreto-7'
NEGOCIO = '555000111222333'
IG1, IG2, IG3 = '17841400000000011', '17841400000000012', '17841400000000013'
SIGUIENTE = f'{FB}/me/assigned_instagram_accounts?after=cursor2&limit=100'
MENSAJE_META = 'Mensaje crudo de Meta que no debe verse 42'


def pagina(cuentas, siguiente=''):
    cuerpo = {'data': [{'id': i, 'username': u} for i, u in cuentas]}
    if siguiente:
        cuerpo['paging'] = {'cursors': {'after': 'cursor2'}, 'next': siguiente}
    return Respuesta(200, cuerpo)


class RedMeta:
    """`requests.request` falso para graph.facebook.com: responde por (método, ruta) y guarda cada llamada."""

    def __init__(self, paginas=None, canje=None, negocio=None, suscripcion=None, baja=None):
        self.paginas = paginas or [pagina([(IG1, 'panaderiasol')])]
        self.canje = canje or Respuesta(200, {'access_token': TOKEN, 'token_type': 'bearer'})
        self.negocio = negocio or Respuesta(200, {'client_business_id': NEGOCIO, 'id': '99'})
        self.suscripcion = suscripcion or {}
        self.baja = baja or Respuesta(200, {'success': True})
        self.llamadas = []

    def __call__(self, metodo, url, **opciones):
        self.llamadas.append({'metodo': metodo, 'url': url, **opciones})
        assert opciones.get('timeout'), 'Toda llamada lleva tiempo máximo'
        assert opciones.get('allow_redirects') is False
        assert urlsplit(url).netloc == 'graph.facebook.com', url
        ruta = url.split('?')[0]
        if (metodo, ruta) == ('GET', f'{FB}/oauth/access_token'):
            return self.canje
        if (metodo, ruta) == ('GET', f'{FB}/me'):
            return self.negocio
        if (metodo, url) == ('GET', SIGUIENTE):
            return self.paginas[1]
        if (metodo, ruta) == ('GET', f'{FB}/me/assigned_instagram_accounts'):
            return self.paginas[0]
        if ruta.endswith('/subscribed_apps') and metodo == 'POST':
            ident = ruta.split('/')[-2]
            respuesta = self.suscripcion.get(ident, Respuesta(200, {'success': True}))
            if isinstance(respuesta, Exception):
                raise respuesta
            return respuesta
        if ruta.endswith('/subscribed_apps') and metodo == 'DELETE':
            return self.baja
        raise AssertionError(f'Llamada no esperada: {metodo} {url}')

    def suscritas(self):
        return [c['url'].split('?')[0].split('/')[-2] for c in self.llamadas
                if c['metodo'] == 'POST' and c['url'].endswith('/subscribed_apps')]


class Registros(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.textos = []

    def emit(self, record):
        self.textos.append(self.format(record))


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
        self.dueno = Usuario.objects.create_user(username='admin_a', password='x', is_staff=True, is_superuser=True)
        self.otro = Usuario.objects.create_user(username='cliente_b', password='x', is_staff=True)
        self.log = mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        mock.patch('seguridad.conexiones._meta_actual',
                   return_value=(None, APP_ID, SECRETO_APP, 'pantalla')).start()
        mock.patch('seguridad.conexiones.base_publica', return_value=BASE).start()
        mock.patch('whatsapp.historial_publicaciones.cuenta_conectada').start()
        cx._guardar_fila(cx._clave('instagram', 'config_id'), CONFIG_ID, 'Conexión Instagram: Config ID')
        self.registros = Registros()
        raiz = logging.getLogger()
        nivel = raiz.level
        raiz.addHandler(self.registros)
        raiz.setLevel(logging.DEBUG)
        self.addCleanup(raiz.removeHandler, self.registros)
        self.addCleanup(raiz.setLevel, nivel)
        self.respuestas = []
        self.client.force_login(self.dueno)

    def pedir(self, metodo, ruta, datos=None, red=None):
        red = red or RedMeta()
        with mock.patch('requests.request', side_effect=red):
            respuesta = getattr(self.client, metodo)(ruta, datos or {})
        self.respuestas.append(respuesta)
        return respuesta

    def iniciar(self):
        respuesta = self.pedir('get', fu.URL_INICIO)
        self.assertEqual(respuesta.status_code, 302, respuesta.content[:300])
        partes = urlsplit(respuesta['Location'])
        return partes, parse_qs(partes.query)

    def volver(self, red, state=None, **extra):
        state = self.iniciar()[1]['state'][0] if state is None else state
        datos = {'code': 'AQcodigo-de-prueba-unificado', 'state': state, **extra}
        return self.pedir('get', '/instagram/unificado/oauth/callback/', datos, red)

    def avisos(self, respuesta):
        return [str(m) for m in get_messages(respuesta.wsgi_request)]

    def configs(self):
        from whatsapp.models import ConfigInstagram
        return ConfigInstagram.objects.filter(status=True).select_related('sesion')

    def crudo(self, pk):
        with connection.cursor() as cursor:
            cursor.execute('select access_token from whatsapp_configinstagram where id=%s', [pk])
            return cursor.fetchone()[0]

    def resultado(self, red=None):
        respuesta = self.pedir('get', fu.URL_RESULTADO, red=red)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.content.decode()

    def sin_token_en_ninguna_parte(self):
        textos = [str(self.log.call_args_list), ' '.join(self.registros.textos), json.dumps(self.estado.datos,
                                                                                            default=str)]
        textos += [r.content.decode(errors='replace') + str(r.get('Location', '')) for r in self.respuestas]
        textos += [m for r in self.respuestas if hasattr(r, 'wsgi_request') for m in self.avisos(r)]
        for texto in textos:
            self.assertNotIn(TOKEN, texto)
            self.assertNotIn(SECRETO_APP, texto)


class Iniciar(Base):
    def test_el_dialogo_de_meta_lleva_config_id_redirect_uri_y_state(self):
        partes, parametros = self.iniciar()
        self.assertEqual((partes.scheme, partes.netloc, partes.path),
                         ('https', 'www.facebook.com', f'/{GRAPH_API_VERSION}/dialog/oauth'))
        self.assertEqual(parametros['client_id'], [APP_ID])
        self.assertEqual(parametros['config_id'], [CONFIG_ID])
        self.assertEqual(parametros['redirect_uri'], [BASE + '/instagram/unificado/oauth/callback/'])
        self.assertEqual((parametros['response_type'], parametros['display'], parametros['prompt']),
                         (['code'], ['popup'], ['login']))
        self.assertEqual(self.client.session['oauth_red_instagram_unificado']['state'], parametros['state'][0])
        self.assertNotIn(SECRETO_APP, partes.geturl())

    def test_sin_config_id_vuelve_al_tablero_con_el_aviso(self):
        cx._guardar_fila(cx._clave('instagram', 'config_id'), '', 'Conexión Instagram: Config ID')
        respuesta = self.pedir('get', fu.URL_INICIO)
        self.assertEqual(respuesta['Location'], fu.URL_TABLERO)
        self.assertIn(fu.EN_PRUEBA, self.avisos(respuesta))

    def test_disponible_para_el_superusuario_y_para_los_clientes_con_una_cuenta_lista(self):
        self.assertTrue(fu.disponible_para(self.dueno))
        self.assertFalse(fu.disponible_para(self.otro))
        self.volver(RedMeta())
        self.assertTrue(fu.disponible_para(self.otro))
        cx._guardar_fila(cx._clave('instagram', 'config_id'), '', 'Conexión Instagram: Config ID')
        self.assertFalse(fu.disponible_para(self.dueno))

    def test_el_panel_de_instagram_muestra_el_boton_del_inicio_unificado(self):
        html = render_to_string('whatsapp/sesiones/_pane_instagram.html', {'instagram_unificado': True})
        self.assertIn('href="/instagram/unificado/oauth/inicio/"', html)
        self.assertIn('href="/facebook/oauth/inicio/?desde=instagram"', html)
        self.assertNotIn('href="/instagram/oauth/inicio/"', html)
        viejo = render_to_string('whatsapp/sesiones/_pane_instagram.html', {'instagram_login': True})
        self.assertNotIn('/instagram/unificado/', viejo)
        self.assertIn('href="/instagram/oauth/inicio/"', viejo)


class State(Base):
    def test_un_state_ajeno_se_rechaza_sin_llamar_a_meta_ni_guardar(self):
        red = RedMeta()
        respuesta = self.volver(red, state='state-inventado')
        self.assertEqual(respuesta['Location'], fu.URL_TABLERO)
        self.assertIn(fu.VENCIDO, self.avisos(respuesta))
        self.assertEqual(red.llamadas, [])
        self.assertFalse(self.configs().exists())
        self.assertNotIn('oauth_red_instagram_unificado', self.client.session)

    def test_sin_inicio_previo_se_rechaza(self):
        red = RedMeta()
        respuesta = self.pedir('get', '/instagram/unificado/oauth/callback/', {'code': 'AQx', 'state': 'abc'}, red)
        self.assertIn(fu.VENCIDO, self.avisos(respuesta))
        self.assertEqual(red.llamadas, [])

    def test_el_state_es_de_un_solo_uso_y_el_code_tambien(self):
        state = self.iniciar()[1]['state'][0]
        self.volver(RedMeta(), state=state)
        red = RedMeta()
        respuesta = self.volver(red, state=state)
        self.assertIn(fu.VENCIDO, self.avisos(respuesta))
        self.assertEqual(red.llamadas, [])
        red = RedMeta()
        respuesta = self.volver(red)
        self.assertIn(fu.CODE_USADO, self.avisos(respuesta))
        self.assertEqual(red.llamadas, [])


class Cancelar(Base):
    def test_cancelar_en_meta_no_guarda_nada_y_consume_el_state(self):
        state = self.iniciar()[1]['state'][0]
        red = RedMeta()
        respuesta = self.pedir('get', '/instagram/unificado/oauth/callback/',
                               {'error': 'access_denied', 'error_reason': 'user_denied', 'state': state}, red)
        self.assertEqual(respuesta['Location'], fu.URL_TABLERO)
        self.assertIn(fu.CANCELADO_TEXTO, self.avisos(respuesta))
        self.assertEqual(red.llamadas, [])
        self.assertFalse(self.configs().exists())
        self.assertNotIn('oauth_red_instagram_unificado', self.client.session)
        self.log.assert_not_called()

    def test_cancelar_en_elegir_no_guarda_nada(self):
        red = RedMeta(paginas=[pagina([(IG1, 'uno'), (IG2, 'dos')])])
        self.assertEqual(self.volver(red)['Location'], fu.URL_ELEGIR)
        respuesta = self.pedir('post', fu.URL_ELEGIR, {'action': 'cancelar'})
        self.assertEqual(respuesta['Location'], fu.URL_TABLERO)
        self.assertIn(fu.CANCELADO_TEXTO, self.avisos(respuesta))
        self.assertFalse(self.configs().exists())
        self.assertEqual(red.suscritas(), [])
        self.assertIsNone(self.client.session.get(fu.CLAVE_PENDIENTE))
        self.assertFalse([c for c in self.estado.datos if c.startswith(fu.CLAVE_PENDIENTE)])

    def test_sin_cuentas_asignadas_avisa_y_no_guarda(self):
        respuesta = self.volver(RedMeta(paginas=[pagina([])]))
        self.assertIn(fu.SIN_CUENTAS, self.avisos(respuesta))
        self.assertFalse(self.configs().exists())


class UnaCuenta(Base):
    def test_una_cuenta_se_conecta_suscrita_y_lista(self):
        red = RedMeta()
        respuesta = self.volver(red)
        self.assertEqual(respuesta['Location'], fu.URL_RESULTADO)
        canje = red.llamadas[0]
        self.assertEqual(canje['params'], {'client_id': APP_ID, 'client_secret': SECRETO_APP, 'code':
                                           'AQcodigo-de-prueba-unificado',
                                           'redirect_uri': BASE + '/instagram/unificado/oauth/callback/'})
        self.assertEqual(red.llamadas[1]['params']['fields'], 'client_business_id')
        self.assertEqual(red.llamadas[2]['params']['fields'], 'id,username')
        suscripcion = red.llamadas[3]
        self.assertEqual(suscripcion['url'], f'{FB}/{IG1}/subscribed_apps')
        self.assertEqual(suscripcion['params']['subscribed_fields'],
                         'messages,messaging_postbacks,message_reactions,messaging_seen,comments,mentions')
        self.assertEqual(suscripcion['data'], {'access_token': TOKEN})
        config = self.configs().get()
        self.assertEqual((config.ig_user_id, config.username, config.via, config.client_business_id, config.page_id),
                         (IG1, 'panaderiasol', 'unificado', NEGOCIO, ''))
        self.assertEqual(config.access_token, TOKEN)
        self.assertNotIn(TOKEN, self.crudo(config.pk))
        self.assertEqual((config.sesion.session_id, config.sesion.estado, config.sesion.usuario_id),
                         (f'instagram-{IG1}', 'conectado', self.dueno.pk))
        self.assertEqual(config.ultimo_error, '')
        html = self.resultado()
        self.assertIn('@panaderiasol', html)
        self.assertIn('Listo', html)
        self.assertNotIn('Reintentar', html)
        self.sin_token_en_ninguna_parte()

    def test_la_primera_cuenta_deja_lista_la_pestana_de_conexiones(self):
        self.assertNotEqual(cx.red_para_pantalla('instagram')['estado'], cx.LISTA)
        self.volver(RedMeta())
        red = cx.red_para_pantalla('instagram')
        pasos = {i['paso']: i for i in red['comprobacion']}
        self.assertEqual((pasos['credenciales']['estado'], pasos['cuenta_conectada']['estado']), ('ok', 'ok'))
        self.assertEqual(red['estado'], cx.LISTA)

    def test_reconectar_la_misma_cuenta_renueva_el_acceso(self):
        self.volver(RedMeta())
        self.resultado()
        self.volver(RedMeta(canje=Respuesta(200, {'access_token': TOKEN + 'b'})), code='AQsegundo-codigo')
        self.assertIn('Acceso renovado', self.resultado())
        self.assertEqual(self.configs().count(), 1)
        self.assertEqual(self.configs().get().access_token, TOKEN + 'b')


class VariasCuentas(Base):
    def red(self):
        return RedMeta(paginas=[pagina([(IG1, 'uno'), (IG2, 'dos')], SIGUIENTE), pagina([(IG3, 'tres')])])

    def test_varias_cuentas_paginadas_esperan_la_eleccion_sin_guardar(self):
        red = self.red()
        self.assertEqual(self.volver(red)['Location'], fu.URL_ELEGIR)
        self.assertFalse(self.configs().exists())
        self.assertEqual(red.suscritas(), [])
        guardado = next(v for c, v in self.estado.datos.items() if c.startswith(fu.CLAVE_PENDIENTE))
        self.assertNotEqual(guardado['token'], TOKEN)
        pantalla = self.pedir('get', fu.URL_ELEGIR).content.decode()
        for usuario in ('@uno', '@dos', '@tres'):
            self.assertIn(usuario, pantalla)
        self.assertIn('Esto es lo que pasará', pantalla)
        self.sin_token_en_ninguna_parte()

    def test_conecta_solo_las_elegidas(self):
        red = self.red()
        self.volver(red)
        respuesta = self.pedir('post', fu.URL_ELEGIR, {'action': 'conectar', 'cuenta': [IG1, IG3, '999']}, red)
        self.assertEqual(respuesta['Location'], fu.URL_RESULTADO)
        self.assertEqual(sorted(self.configs().values_list('ig_user_id', flat=True)), [IG1, IG3])
        self.assertEqual(red.suscritas(), [IG1, IG3])
        self.assertTrue(all(c.client_business_id == NEGOCIO for c in self.configs()))
        html = self.resultado()
        self.assertIn('@uno', html)
        self.assertIn('@tres', html)
        self.assertNotIn('@dos', html)
        self.assertIsNone(self.client.session.get(fu.CLAVE_PENDIENTE))
        self.sin_token_en_ninguna_parte()

    def test_sin_marcar_ninguna_avisa_y_sigue_esperando(self):
        self.volver(self.red())
        respuesta = self.pedir('post', fu.URL_ELEGIR, {'action': 'conectar'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(fu.NADA_ELEGIDO, respuesta.content.decode())
        self.assertFalse(self.configs().exists())
        self.assertEqual(self.pedir('get', fu.URL_ELEGIR).status_code, 200)

    def test_la_de_otro_equipo_no_se_puede_elegir_ni_se_suscribe(self):
        from whatsapp.models import ConfigInstagram, SesionWhatsApp
        sesion = SesionWhatsApp.objects.create(nombre='Ajena', proveedor='instagram', usuario=self.otro,
                                               session_id=f'instagram-{IG3}', estado='conectado')
        ConfigInstagram.objects.create(sesion=sesion, ig_user_id=IG3, access_token='otro', webhook_verify_token='v')
        red = self.red()
        self.volver(red)
        pantalla = self.pedir('get', fu.URL_ELEGIR).content.decode()
        self.assertIn('Conectada en otro equipo', pantalla)
        self.pedir('post', fu.URL_ELEGIR, {'action': 'conectar', 'cuenta': [IG2, IG3]}, red)
        self.assertEqual(red.suscritas(), [IG2])
        self.assertEqual(ConfigInstagram.objects.get(ig_user_id=IG3).access_token, 'otro')
        self.assertIn('No se conectó', self.resultado())


class Suscripcion(Base):
    def test_si_meta_no_suscribe_la_cuenta_queda_guardada_pero_no_lista(self):
        error = Respuesta(400, {'error': {'code': 200, 'message': MENSAJE_META + ' messaging disabled'}})
        self.volver(RedMeta(suscripcion={IG1: error}))
        config = self.configs().get()
        self.assertEqual(config.sesion.estado, 'pendiente')
        self.assertEqual(config.ultimo_error, fu.MENSAJES_DESACTIVADOS)
        html = self.resultado()
        self.assertIn('Reintentar', html)
        self.assertIn(f'href="{fu.URL_INICIO}"', html)
        self.assertIn('Falta un paso', html)
        self.assertNotIn(MENSAJE_META, html)
        self.assertNotIn(MENSAJE_META, ' '.join(self.registros.textos))
        self.assertFalse(fu.hay_cuenta_lista())
        self.assertNotEqual(cx.red_para_pantalla('instagram')['estado'], cx.LISTA)
        self.sin_token_en_ninguna_parte()

    def test_si_meta_no_responde_al_suscribir_tambien_queda_no_lista(self):
        import requests
        self.volver(RedMeta(suscripcion={IG1: requests.Timeout('sin respuesta ' + TOKEN)}))
        config = self.configs().get()
        self.assertEqual((config.sesion.estado, config.ultimo_error), ('pendiente', fu.SIN_SUSCRIPCION))
        self.sin_token_en_ninguna_parte()

    def test_reintentar_con_la_suscripcion_correcta_la_deja_lista(self):
        self.volver(RedMeta(suscripcion={IG1: Respuesta(500, {})}))
        self.resultado()
        self.volver(RedMeta(), code='AQsegundo-codigo')
        config = self.configs().get()
        self.assertEqual((config.sesion.estado, config.ultimo_error), ('conectado', ''))


class Errores(SimpleTestCase):
    def test_cada_error_de_meta_tiene_su_texto_sin_el_mensaje_crudo(self):
        casos = (
            ({'error': {'code': 190, 'error_subcode': 463, 'message': MENSAJE_META}}, (fu.TOKEN_INVALIDO, True)),
            ({'code': 10, 'message': 'The user is not an Instagram Business or professional account'},
             (fu.NO_PROFESIONAL, False)),
            ({'code': 10, 'message': 'Application does not have permission for this action'},
             (fu.FALTA_PERMISO, False)),
            ({'code': 200, 'message': 'Requires instagram_manage_messages permission'}, (fu.FALTA_PERMISO, False)),
            ({'code': 200, 'message': 'Access to messages is disabled'}, (fu.MENSAJES_DESACTIVADOS, False)),
            ({'code': 2, 'message': MENSAJE_META}, (fu.SIN_SUSCRIPCION, False)),
            ('no es json', (fu.SIN_SUSCRIPCION, False)),
        )
        for error, esperado in casos:
            self.assertEqual(fu.explicar_error(error), esperado, error)
            self.assertNotIn(MENSAJE_META, esperado[0])


class Desconectar(Base):
    def test_eliminar_la_cuenta_quita_la_suscripcion_en_meta(self):
        self.volver(RedMeta())
        config = self.configs().get()
        red = RedMeta()
        with mock.patch('instagram.view_cuentas.log'):
            respuesta = self.pedir('post', '/whatsapp/sesiones/instagram/', {'action': 'delete', 'pk': config.sesion_id},
                                   red)
        self.assertFalse(json.loads(respuesta.content)['error'])
        self.assertEqual([(c['metodo'], c['url']) for c in red.llamadas], [('DELETE', f'{FB}/{IG1}/subscribed_apps')])
        self.assertEqual(red.llamadas[0]['params'], {'access_token': TOKEN})
        config.sesion.refresh_from_db()
        self.assertFalse(config.sesion.status)
        self.sin_token_en_ninguna_parte()

    def test_una_cuenta_por_pagina_no_llama_a_meta_al_eliminarla(self):
        config = SimpleNamespace(via='facebook', ig_user_id=IG1, access_token=TOKEN)
        with mock.patch('requests.request', side_effect=AssertionError('sin red')):
            self.assertFalse(fu.desuscribir(config))


def config_unificada(**extra):
    return SimpleNamespace(**{'via': 'unificado', 'ig_user_id': IG1, 'page_id': '', 'access_token': TOKEN,
                              'permisos': '', **extra})


class Servicio(SimpleTestCase):
    def llamar(self, metodo, *args):
        respuesta = mock.Mock(status_code=200, headers={'content-type': 'application/json'},
                              json=lambda: {'message_id': 'mid.1', 'success': True})
        servicio = InstagramService()
        servicio._config = lambda _s: config_unificada(page_id='101000000000001')
        with mock.patch('meta.instagram.requests.request', return_value=respuesta) as pedido:
            getattr(servicio, metodo)(*args)
        return pedido.call_args_list

    def test_mensajes_y_bienvenida_van_al_ig_user_id_en_graph_facebook_nunca_a_me(self):
        for metodo, args, ruta in (
                ('send_text_message', ('s', '123@s.whatsapp.net', 'Hola'), f'{FB}/{IG1}/messages'),
                ('send_media_message', ('s', '123', None, None, None, None, 'https://x.test/a.jpg'),
                 f'{FB}/{IG1}/messages'),
                ('enviar_dm_desde_comentario', ('s', 'c-1', 'Hola'), f'{FB}/{IG1}/messages'),
                ('publicar_bienvenida', ('s', [{'question': 'Hola', 'payload': 'p'}], []),
                 f'{FB}/{IG1}/messenger_profile')):
            llamadas = self.llamar(metodo, *args)
            self.assertEqual(llamadas[0].args[1], ruta, metodo)
            self.assertEqual(llamadas[0].kwargs['params']['access_token'], TOKEN)
            self.assertNotIn('Authorization', llamadas[0].kwargs.get('headers') or {})
            self.assertTrue(all('/me/' not in c.args[1] for c in llamadas))

    def test_volver_a_conectar_lleva_al_inicio_unificado(self):
        from meta.errores_token import url_reconectar
        sesion = SimpleNamespace(proveedor='instagram', config_instagram=config_unificada())
        with mock.patch('instagram.funciones_unificado.disponible_para', side_effect=lambda u: u == 'super'):
            self.assertEqual(url_reconectar(sesion, 'super'), fu.URL_INICIO)
            self.assertEqual(url_reconectar(sesion, 'cliente'), '/facebook/oauth/inicio/?desde=instagram')


def firma(cuerpo, secreto):
    return 'sha256=' + hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()


class Webhook(Base):
    def setUp(self):
        super().setUp()
        self.volver(RedMeta())
        self.config = self.configs().get()
        self.config.page_id = '101000000000001'
        self.config.save()
        mock.patch('meta.credenciales.get_meta_app_secrets', return_value=[SECRETO_APP]).start()
        mock.patch('meta.credenciales.get_instagram_app_secret', return_value='').start()
        mock.patch('whatsapp.meta_social_webhook_view.get_channel_layer').start()
        mock.patch('whatsapp.meta_social_webhook_view._enriquecer_perfil_social').start()
        self.procesar = mock.patch('whatsapp.meta_social_webhook_view.process_incoming_message').start()
        self.regla = mock.patch('whatsapp.meta_social_webhook_view.procesar_postback_regla', return_value=True).start()

    def enviar(self, payload, secreto=SECRETO_APP):
        cuerpo = json.dumps(payload).encode()
        return self.client.post('/instagram/webhook/', cuerpo, content_type='application/json',
                                HTTP_X_HUB_SIGNATURE_256=firma(cuerpo, secreto))

    def mensaje(self, entrada, mid):
        return {'object': 'instagram', 'entry': [{'id': entrada, 'time': 1, 'messaging': [{
            'sender': {'id': '1876000000000077'}, 'recipient': {'id': IG1}, 'timestamp': 1700000000000,
            'message': {'mid': mid, 'text': 'Hola'}}]}]}

    def test_la_firma_con_el_app_secret_de_meta_se_acepta_y_otra_se_rechaza(self):
        self.assertEqual(self.enviar(self.mensaje(IG1, 'mid.a')).status_code, 200)
        self.assertEqual(self.procesar.call_args.args[0].pk, self.config.sesion_id)
        self.assertEqual(self.enviar(self.mensaje(IG1, 'mid.b'), 'otroSecretoQueNoEs00000000000').status_code, 401)
        self.assertEqual(self.procesar.call_count, 1)

    def test_el_mismo_mensaje_por_la_cuenta_y_por_la_pagina_entra_una_sola_vez(self):
        self.enviar(self.mensaje(IG1, 'mid.repetido'))
        self.enviar(self.mensaje(self.config.page_id, 'mid.repetido'))
        self.enviar(self.mensaje(IG1, 'mid.repetido'))
        self.assertEqual(self.procesar.call_count, 1)
        self.enviar(self.mensaje(IG1, 'mid.otro'))
        self.assertEqual(self.procesar.call_count, 2)

    def test_el_mismo_postback_corre_su_regla_una_sola_vez(self):
        postback = {'object': 'instagram', 'entry': [{'id': IG1, 'messaging': [{
            'sender': {'id': '1876000000000077'}, 'recipient': {'id': IG1}, 'timestamp': 1700000000000,
            'postback': {'mid': 'mid.pb', 'title': 'Sí', 'payload': 'p'}}]}]}
        self.enviar(postback)
        self.enviar(postback)
        self.assertEqual(self.regla.call_count, 1)

    def test_la_version_nueva_de_mensajes_tambien_se_deduplica(self):
        payload = {'object': 'instagram', 'entry': [{'id': IG1, 'messages': [{
            'id': 'mid.v2', 'from': {'id': '1876000000000077'}, 'text': {'body': 'Hola'}, 'timestamp': 1700000000}]}]}
        self.enviar(payload)
        self.enviar(payload)
        self.assertEqual(self.procesar.call_count, 1)
