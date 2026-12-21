"""Pruebas de «Instagram Login directo», lote 3: una cuenta con `ConfigInstagram.via='instagram'` funciona para mensajes,
comentarios y publicaciones, y sus avisos (webhooks) se aceptan. La vía de Facebook sigue igual.

Cubre `meta/instagram.py` (host y token por vía, `GET /?ids=...` por id), `meta/perfiles.py`, el webhook compartido
(`whatsapp/meta_social_webhook_view.py`: firma con el Instagram app secret, `entry.field`/`entry.value`, ecos),
permisos sin `debug_token` (`whatsapp/diagnostico_social.py`, `whatsapp/permisos_cuenta.py`,
`seguridad/permisos_meta.py`, `seguridad/validar_permisos_meta.py`), el historial, la renovación de tokens
(`instagram/login_instagram.renovar_tokens`) y «Volver a conectar» (`meta/errores_token.url_reconectar`).

Sin red: `requests` está parcheado; `whatsapp.estado_compartido` es un sustituto en memoria (nunca el Redis real).
Base SQLite en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py meta.test_instagram_login_servicio
"""
import hashlib
import hmac
import json
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import requests
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from meta.instagram import InstagramService, MessengerService
from meta.urls import GRAPH_API_VERSION
from whatsapp.test_cuentas_oauth import Respuesta, base_en_memoria, estado_en_memoria

IG = f'https://graph.instagram.com/{GRAPH_API_VERSION}'
FB = f'https://graph.facebook.com/{GRAPH_API_VERSION}'
TOKEN_IG = 'IGAAtoken-de-instagram-1'
TOKEN_FB = 'EAAGtoken-de-pagina-1'
TOKEN_NUEVO = 'IGAAtoken-renovado-2'
IG_USER_ID = '17841400000000009'
PAGE_ID = '101000000000001'
SECRETO_IG = 'instagramSecretoDePrueba00000b8d2'
SECRETO_META = 'metaSecretoDePrueba000000000c9e3'
CLIENTE = '1876000000000077'
PERMISOS_IG = ('instagram_business_basic,instagram_business_manage_messages,instagram_business_manage_comments,'
               'instagram_business_content_publish')


class RespuestaGraph:
    """Respuesta de `requests.request` para `meta/instagram.py` (JSON con content-type)."""

    def __init__(self, estado=200, cuerpo=None):
        self.status_code = estado
        self._cuerpo = cuerpo if cuerpo is not None else {}
        self.headers = {'content-type': 'application/json; charset=UTF-8'}
        self.text = json.dumps(self._cuerpo)

    def json(self):
        return self._cuerpo


class RedGraph:
    """`requests.request` falso: responde por (método, URL) o con `por_defecto`, y guarda cada llamada."""

    def __init__(self, rutas=None, por_defecto=None):
        self.rutas = rutas or {}
        self.por_defecto = por_defecto or RespuestaGraph(200, {'id': 'creado-1', 'message_id': 'mid.1'})
        self.llamadas = []

    def __call__(self, metodo, url, **opciones):
        self.llamadas.append({'metodo': metodo, 'url': url, **opciones})
        assert opciones.get('timeout'), 'Toda llamada lleva tiempo máximo'
        return self.rutas.get((metodo, url), self.por_defecto)

    @property
    def ultima(self):
        return self.llamadas[-1]


def config_ig(**extra):
    return SimpleNamespace(**{'via': 'instagram', 'ig_user_id': IG_USER_ID, 'page_id': '', 'access_token': TOKEN_IG,
                              'permisos': PERMISOS_IG, **extra})


def config_fb(**extra):
    return SimpleNamespace(via='facebook', ig_user_id=IG_USER_ID, page_id=PAGE_ID, access_token=TOKEN_FB, **extra)


class ConServicio(SimpleTestCase):
    def servicio(self, config, clase=InstagramService):
        servicio = clase()
        servicio._config = lambda _session_id: config
        return servicio

    def con_red(self, red):
        parche = mock.patch('meta.instagram.requests.request', side_effect=red)
        parche.start()
        self.addCleanup(parche.stop)
        return red


class HostYToken(ConServicio):
    def test_instagram_login_va_a_graph_instagram_con_bearer_y_sin_token_en_la_consulta(self):
        red = self.con_red(RedGraph())
        self.servicio(config_ig()).obtener_perfil('s')
        llamada = red.ultima
        self.assertEqual(llamada['url'], f'{IG}/{IG_USER_ID}')
        self.assertEqual(llamada['headers'], {'Authorization': f'Bearer {TOKEN_IG}'})
        self.assertNotIn('access_token', llamada['params'])

    def test_facebook_sigue_en_graph_facebook_con_access_token_y_sin_encabezado(self):
        red = self.con_red(RedGraph())
        self.servicio(config_fb()).obtener_perfil('s')
        llamada = red.ultima
        self.assertEqual(llamada['url'], f'{FB}/{IG_USER_ID}')
        self.assertEqual(llamada['params']['access_token'], TOKEN_FB)
        self.assertNotIn('headers', llamada)

    def test_messenger_no_tiene_via_y_sigue_en_facebook(self):
        red = self.con_red(RedGraph())
        config = SimpleNamespace(page_id=PAGE_ID, access_token=TOKEN_FB)
        self.servicio(config, MessengerService).send_text_message('s', CLIENTE, 'Hola')
        self.assertEqual(red.ultima['url'], f'{FB}/{PAGE_ID}/messages')

    def test_un_error_de_red_no_deja_el_token_en_el_texto(self):
        def falla(*_a, **_k):
            raise requests.ConnectionError(f'{IG}/me?access_token={TOKEN_IG}')
        self.con_red(falla)
        res = self.servicio(config_ig()).obtener_perfil('s')
        self.assertFalse(res['success'])
        self.assertNotIn(TOKEN_IG, str(res))


class Mensajes(ConServicio):
    def test_texto_multimedia_y_respuesta_privada_van_a_la_cuenta_sin_pagina(self):
        red = self.con_red(RedGraph())
        servicio = self.servicio(config_ig())
        self.assertTrue(servicio.send_text_message('s', f'{CLIENTE}@s.whatsapp.net', 'Hola')['success'])
        self.assertEqual(red.ultima['url'], f'{IG}/{IG_USER_ID}/messages')
        self.assertEqual(red.ultima['json']['recipient'], {'id': CLIENTE})
        servicio.send_media_message('s', CLIENTE, media_url='https://ejemplo.com/a.jpg', media_type='image')
        self.assertEqual(red.ultima['url'], f'{IG}/{IG_USER_ID}/messages')
        self.assertEqual(red.ultima['json']['message']['attachment']['payload']['url'], 'https://ejemplo.com/a.jpg')
        servicio.enviar_dm_desde_comentario('s', 'comentario-1', 'Te escribimos')
        self.assertEqual(red.ultima['url'], f'{IG}/{IG_USER_ID}/messages')
        self.assertEqual(red.ultima['json']['recipient'], {'comment_id': 'comentario-1'})
        servicio.enviar_botones('s', CLIENTE, 'Elige', [{'tipo': 'postback', 'titulo': 'Sí', 'payload': 'SI'}])
        servicio.enviar_tarjeta_desde_comentario('s', 'comentario-2', 'Título', '', '', [])
        self.assertTrue(all(ll['url'] == f'{IG}/{IG_USER_ID}/messages' for ll in red.llamadas))
        self.assertTrue(all('/None/' not in ll['url'] and '//messages' not in ll['url'] for ll in red.llamadas))

    def test_por_facebook_los_mensajes_siguen_saliendo_de_la_pagina(self):
        red = self.con_red(RedGraph())
        servicio = self.servicio(config_fb())
        servicio.send_text_message('s', CLIENTE, 'Hola')
        servicio.enviar_dm_desde_comentario('s', 'comentario-1', 'Te escribimos')
        self.assertEqual([ll['url'] for ll in red.llamadas], [f'{FB}/{PAGE_ID}/messages'] * 2)

    def test_bienvenida_usa_me_messenger_profile_con_instagram_login(self):
        red = self.con_red(RedGraph(por_defecto=RespuestaGraph(200, {'result': 'success'})))
        res = self.servicio(config_ig()).publicar_bienvenida('s', [{'question': 'Hola'}], [])
        self.assertTrue(res['success'])
        self.assertEqual([(ll['metodo'], ll['url']) for ll in red.llamadas],
                         [('post', f'{IG}/me/messenger_profile'), ('delete', f'{IG}/me/messenger_profile')])

    def test_bienvenida_rechazada_vuelve_como_error_sin_lanzar(self):
        error = {'error': {'code': 100, 'message': 'Unsupported request'}}
        self.con_red(RedGraph(por_defecto=RespuestaGraph(400, error)))
        res = self.servicio(config_ig()).publicar_bienvenida('s', [{'question': 'Hola'}], [{'type': 'postback'}])
        self.assertFalse(res['success'])
        self.assertEqual(res['error']['code'], 100)


class ComentariosYPublicar(ConServicio):
    def test_responder_ocultar_y_listar_comentarios(self):
        red = self.con_red(RedGraph())
        servicio = self.servicio(config_ig())
        servicio.responder_comentario('s', 'c1', 'Gracias')
        self.assertEqual((red.ultima['metodo'], red.ultima['url'], red.ultima['json']),
                         ('post', f'{IG}/c1/replies', {'message': 'Gracias'}))
        servicio.ocultar_comentario('s', 'c1', True)
        self.assertEqual((red.ultima['url'], red.ultima['json']), (f'{IG}/c1', {'hide': True}))
        servicio.listar_comentarios_publicacion('s', 'm1')
        self.assertEqual(red.ultima['url'], f'{IG}/m1/comments')

    def test_publicar_feed_carrusel_reel_historia_y_cupo_sin_pagina(self):
        red = self.con_red(RedGraph())
        servicio = self.servicio(config_ig())
        self.assertTrue(servicio.publicar_post('s', 'Texto', foto_url='https://ejemplo.com/a.jpg')['success'])
        self.assertEqual([ll['url'] for ll in red.llamadas], [f'{IG}/{IG_USER_ID}/media', f'{IG}/{IG_USER_ID}/media_publish'])
        self.assertEqual(red.llamadas[1]['json'], {'creation_id': 'creado-1'})
        servicio.crear_contenedor_carrusel('s', ['https://ejemplo.com/1.jpg', 'https://ejemplo.com/2.jpg'], 'Hola')
        self.assertEqual(red.ultima['json']['media_type'], 'CAROUSEL')
        servicio.crear_contenedor_reel('s', 'https://ejemplo.com/v.mp4', 'Reel')
        self.assertEqual((red.ultima['url'], red.ultima['json']['media_type']), (f'{IG}/{IG_USER_ID}/media', 'REELS'))
        servicio.crear_contenedor_historia('s', 'https://ejemplo.com/h.jpg')
        self.assertEqual(red.ultima['json'], {'image_url': 'https://ejemplo.com/h.jpg', 'media_type': 'STORIES'})
        servicio.estado_contenedor('s', 'creado-1')
        self.assertEqual((red.ultima['url'], red.ultima['params']), (f'{IG}/creado-1', {'fields': 'status_code,status'}))
        servicio.cupo_publicacion('s')
        self.assertEqual(red.ultima['url'], f'{IG}/{IG_USER_ID}/content_publishing_limit')
        servicio.enlace_media('s', 'media-9')
        self.assertEqual(red.ultima['url'], f'{IG}/media-9')
        self.assertTrue(all(ll['url'].startswith(IG) and 'access_token' not in ll.get('params', {})
                            for ll in red.llamadas))


class LotePorId(ConServicio):
    def test_insights_por_id_arma_la_misma_respuesta_que_el_lote(self):
        cuerpo = {'data': [{'name': 'reach', 'values': [{'value': 12}]}, {'name': 'views', 'total_value': {'value': 40}}]}
        red = self.con_red(RedGraph(por_defecto=RespuestaGraph(200, cuerpo)))
        res = self.servicio(config_ig())._graph_request('get', '', config_ig(), params={
            'ids': 'm1,m2', 'fields': 'insights.metric(views,reach){name,values}'})
        self.assertTrue(res['success'])
        self.assertEqual([(ll['url'], ll['params']) for ll in red.llamadas],
                         [(f'{IG}/m1/insights', {'metric': 'views,reach'}), (f'{IG}/m2/insights', {'metric': 'views,reach'})])
        self.assertEqual(MessengerService._metricas_de(res['data']['m1']), {'reach': 12, 'views': 40})

    def test_campos_por_id_y_un_100_salta_solo_esa_publicacion(self):
        rutas = {('get', f'{IG}/m1'): RespuestaGraph(400, {'error': {'code': 100}}),
                 ('get', f'{IG}/m2'): RespuestaGraph(200, {'id': 'm2', 'like_count': 3})}
        self.con_red(RedGraph(rutas))
        res = self.servicio(config_ig())._graph_request('get', '', config_ig(), params={
            'ids': 'm1,m2', 'fields': 'id,like_count'})
        self.assertEqual(res['data'], {'m2': {'id': 'm2', 'like_count': 3}})

    def test_sin_permiso_corta_y_devuelve_el_error(self):
        self.con_red(RedGraph(por_defecto=RespuestaGraph(403, {'error': {'code': 10}})))
        res = self.servicio(config_ig())._graph_request('get', '', config_ig(), params={
            'ids': 'm1,m2', 'fields': 'insights.metric(reach){name,values}'})
        self.assertFalse(res['success'])
        self.assertEqual((res['error']['code'], res['data']), (10, {}))

    def test_facebook_sigue_pidiendo_el_lote_en_una_llamada(self):
        red = self.con_red(RedGraph())
        self.servicio(config_fb())._graph_request('get', '', config_fb(), params={'ids': 'p1,p2', 'fields': 'id'})
        self.assertEqual(len(red.llamadas), 1)
        self.assertEqual((red.ultima['url'], red.ultima['params']['ids']), (f'{FB}/', 'p1,p2'))

    def test_historial_lee_insights_con_instagram_login(self):
        from whatsapp import historial_publicaciones as hp
        red = self.con_red(RedGraph(por_defecto=RespuestaGraph(200, {'data': [{'name': 'reach', 'values': [{'value': 5}]}]})))
        config = config_ig()
        contexto = hp.Contexto(None, 'instagram', self.servicio(config), config)
        datos, faltan = hp._insights_por_id(contexto, ['m1'], hp.METRICAS_IG_PUBLICACION)
        self.assertEqual((datos, faltan), ({'m1': {'reach': 5}}, []))
        self.assertEqual(red.ultima['url'], f'{IG}/m1/insights')


class Perfiles(SimpleTestCase):
    def test_perfil_del_cliente_y_validar_cuenta_van_a_graph_instagram(self):
        from meta import perfiles
        with mock.patch('meta.perfiles.requests.get', return_value=Respuesta(200, {'name': 'Ana', 'username': 'ana'})) as get:
            res = perfiles.obtener_perfil_usuario_instagram(config_ig(), CLIENTE)
        self.assertEqual(res['nombre'], 'Ana (@ana)')
        self.assertEqual(get.call_args.args[0], f'{IG}/{CLIENTE}')
        self.assertEqual(get.call_args.kwargs['headers'], {'Authorization': f'Bearer {TOKEN_IG}'})
        self.assertNotIn('access_token', get.call_args.kwargs['params'])
        with mock.patch('meta.perfiles.requests.get', return_value=Respuesta(200, {'user_id': IG_USER_ID, 'username': 'sol'})) as get:
            self.assertIn('@sol', perfiles.diagnosticar_token(TOKEN_IG, via='instagram'))
        self.assertEqual(get.call_args.args[0], f'{IG}/me')

    def test_por_facebook_el_perfil_sigue_en_graph_facebook(self):
        from meta import perfiles
        with mock.patch('meta.perfiles.requests.get', return_value=Respuesta(200, {'name': 'Ana'})) as get:
            perfiles.obtener_perfil_usuario_instagram(config_fb(), CLIENTE)
        self.assertEqual(get.call_args.args[0], f'{FB}/{CLIENTE}')
        self.assertEqual(get.call_args.kwargs['params']['access_token'], TOKEN_FB)


class PermisosSinDebugToken(SimpleTestCase):
    def setUp(self):
        parche = mock.patch('requests.get', side_effect=AssertionError('debug_token no se llama con Instagram Login'))
        parche.start()
        self.addCleanup(parche.stop)

    def test_diagnostico_usa_los_permisos_guardados(self):
        from whatsapp import diagnostico_social as ds
        pasos = ds._pasos_permisos('instagram', TOKEN_IG, config_ig())
        self.assertEqual([p['ok'] for p in pasos], [True, True, True, True])
        faltan = ds._pasos_permisos('instagram', TOKEN_IG, config_ig(permisos=''))
        self.assertEqual((len(faltan), faltan[0]['ok']), (1, False))
        self.assertIn('Conectar con Instagram', faltan[0]['solucion'])

    def test_conexion_verificada_usa_los_permisos_guardados(self):
        from whatsapp import permisos_cuenta as pc
        permisos, fallo = pc._consultar(TOKEN_IG, config_ig(permisos='instagram_business_basic'))
        self.assertEqual((permisos, fallo), (['instagram_business_basic'], ''))
        presentado = pc._presentar('instagram', {'permisos': permisos}, 'instagram_login')
        self.assertEqual([f['estado'] for f in presentado['funciones']], [pc.FALTA, pc.FALTA, pc.FALTA, pc.FALTA])
        self.assertIsNone(presentado['enlace'])
        self.assertIn('Conectar con Instagram', presentado['como_activar'])
        self.assertEqual(pc._consultar(TOKEN_IG, config_ig(permisos=''))[1], pc.SIN_PERMISOS_INSTAGRAM)

    def test_validar_permisos_de_la_meta_app_no_usa_cuentas_de_instagram_login(self):
        from seguridad import validar_permisos_meta as vpm
        sesion = SimpleNamespace(proveedor='instagram', config_instagram=config_ig())
        self.assertIsNone(vpm._datos_cuenta(sesion, 'instagram'))
        sesion_fb = SimpleNamespace(proveedor='instagram', config_instagram=config_fb())
        self.assertEqual(vpm._datos_cuenta(sesion_fb, 'instagram')['page_id'], PAGE_ID)


class ReconectarPorVia(SimpleTestCase):
    def test_url_de_volver_a_conectar(self):
        from meta import errores_token as et
        ig = SimpleNamespace(proveedor='instagram', config_instagram=config_ig())
        fb = SimpleNamespace(proveedor='instagram', config_instagram=config_fb())
        with mock.patch('instagram.login_instagram.disponible_para', side_effect=lambda u: u == 'super'):
            self.assertEqual(et.url_reconectar(ig, 'super'), '/instagram/oauth/inicio/')
            self.assertEqual(et.url_reconectar(ig, 'cliente'), '/facebook/oauth/inicio/?desde=instagram')
            self.assertEqual(et.url_reconectar(ig), '/facebook/oauth/inicio/?desde=instagram')
            self.assertEqual(et.url_reconectar(fb, 'super'), '/facebook/oauth/inicio/?desde=instagram')
            self.assertEqual(et.url_reconectar(SimpleNamespace(proveedor='messenger'), 'super'),
                             '/facebook/oauth/inicio/?desde=facebook')


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.estado = estado_en_memoria(self)
        self.addCleanup(mock.patch.stopall)

    def cuenta(self, ig_user_id=IG_USER_ID, via='instagram', vence_en=None, token=TOKEN_IG, estado='conectado'):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigInstagram, SesionWhatsApp
        usuario = Usuario.objects.create_user(username=f'u{ig_user_id}', password='x')
        sesion = SesionWhatsApp.objects.create(nombre='Cuenta', numero=f'@c{ig_user_id[-4:]}', proveedor='instagram',
                                               usuario=usuario, estado=estado, activo=True,
                                               session_id=f'instagram-{ig_user_id}')
        return ConfigInstagram.objects.create(
            sesion=sesion, ig_user_id=ig_user_id, page_id='' if via == 'instagram' else PAGE_ID, access_token=token,
            via=via, permisos=PERMISOS_IG, webhook_verify_token='v' * 20,
            token_expira_en=timezone.now() + vence_en if vence_en is not None else None)


def firma(cuerpo, secreto):
    return 'sha256=' + hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()


class Webhook(ConBase):
    def setUp(self):
        super().setUp()
        self.config = self.cuenta()
        mock.patch('meta.credenciales.get_meta_app_secrets', return_value=[SECRETO_META]).start()
        mock.patch('seguridad.conexiones.credenciales_de',
                   side_effect=lambda red, filas=None: {'client_id': '1122334455', 'client_secret': SECRETO_IG}
                   if red == 'instagram' else {}).start()
        mock.patch('whatsapp.meta_social_webhook_view.get_channel_layer').start()
        mock.patch('whatsapp.meta_social_webhook_view._enriquecer_perfil_social').start()
        self.procesar = mock.patch('whatsapp.meta_social_webhook_view.process_incoming_message').start()
        self.comentario = mock.patch('whatsapp.meta_social_webhook_view.guardar_comentario_instagram').start()

    def enviar(self, payload, secreto, ruta='/instagram/webhook/'):
        cuerpo = json.dumps(payload).encode()
        return self.client.post(ruta, cuerpo, content_type='application/json',
                                HTTP_X_HUB_SIGNATURE_256=firma(cuerpo, secreto))

    def mensaje(self, remitente):
        return {'object': 'instagram', 'entry': [{'id': IG_USER_ID, 'time': 1, 'messaging': [{
            'sender': {'id': remitente}, 'recipient': {'id': IG_USER_ID}, 'timestamp': 1700000000000,
            'message': {'mid': f'mid.{remitente}', 'text': 'Hola'}}]}]}

    def test_firma_con_el_secreto_de_instagram_se_acepta_en_su_ruta(self):
        respuesta = self.enviar(self.mensaje(CLIENTE), SECRETO_IG)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(self.procesar.call_count, 1)
        self.assertEqual(self.procesar.call_args.args[0].pk, self.config.sesion_id)

    def test_firma_con_el_secreto_de_meta_sigue_valiendo(self):
        self.assertEqual(self.enviar(self.mensaje(CLIENTE), SECRETO_META).status_code, 200)

    def test_firma_con_otro_secreto_se_rechaza(self):
        respuesta = self.enviar(self.mensaje(CLIENTE), 'otroSecretoQueNoEs000000000000000')
        self.assertEqual(respuesta.status_code, 401)
        self.procesar.assert_not_called()

    def test_el_secreto_de_instagram_no_vale_en_el_webhook_de_messenger(self):
        payload = {'object': 'page', 'entry': [{'id': PAGE_ID, 'messaging': []}]}
        self.assertEqual(self.enviar(payload, SECRETO_IG, '/facebook/webhook/').status_code, 401)

    def test_eco_de_la_propia_cuenta_no_entra_como_mensaje(self):
        self.assertEqual(self.enviar(self.mensaje(IG_USER_ID), SECRETO_IG).status_code, 200)
        self.procesar.assert_not_called()

    def test_comentario_en_forma_field_value_y_en_changes(self):
        valor = {'id': 'c-1', 'text': 'Precio?', 'from': {'id': CLIENTE, 'username': 'ana'}, 'media': {'id': 'm-1'}}
        self.enviar({'object': 'instagram', 'entry': [{'id': IG_USER_ID, 'field': 'comments', 'value': valor}]},
                    SECRETO_IG)
        self.enviar({'object': 'instagram', 'entry': [{'id': IG_USER_ID, 'changes': [{'field': 'comments',
                                                                                    'value': valor}]}]}, SECRETO_IG)
        self.assertEqual(self.comentario.call_count, 2)
        for llamada in self.comentario.call_args_list:
            self.assertEqual((llamada.args[1].pk, llamada.args[2]), (self.config.pk, valor))


class Renovar(ConBase):
    def red(self, respuesta):
        llamadas = []

        def pedir(metodo, url, **opciones):
            llamadas.append({'metodo': metodo, 'url': url, **opciones})
            if isinstance(respuesta, Exception):
                raise respuesta
            return respuesta
        mock.patch('requests.request', side_effect=pedir).start()
        return llamadas

    def test_solo_las_de_instagram_login_que_vencen_pronto(self):
        from instagram import login_instagram as li
        pronto = self.cuenta('17841400000000101', vence_en=timedelta(days=10))
        self.cuenta('17841400000000102', vence_en=timedelta(days=40))
        self.cuenta('17841400000000103', vence_en=timedelta(days=59, hours=12))
        self.cuenta('17841400000000104', via='facebook', vence_en=timedelta(days=5))
        self.cuenta('17841400000000105', vence_en=None)
        self.assertEqual([c.pk for c in li.cuentas_por_renovar()], [pronto.pk])

    def test_renueva_el_token_y_el_vencimiento(self):
        from instagram import login_instagram as li
        from whatsapp.models import ConfigInstagram
        config = self.cuenta(vence_en=timedelta(days=3))
        llamadas = self.red(Respuesta(200, {'access_token': TOKEN_NUEVO, 'token_type': 'bearer', 'expires_in': 5184000}))
        self.assertEqual(li.renovar_tokens()['renovado'], 1)
        self.assertEqual(llamadas[0]['url'], 'https://graph.instagram.com/refresh_access_token')
        self.assertEqual(llamadas[0]['params'], {'grant_type': 'ig_refresh_token', 'access_token': TOKEN_IG})
        config = ConfigInstagram.objects.get(pk=config.pk)
        self.assertEqual((config.access_token, config.ultimo_error), (TOKEN_NUEVO, ''))
        self.assertGreater(config.token_expira_en, timezone.now() + timedelta(days=59))

    def test_token_rechazado_deja_el_aviso_y_pide_volver_a_conectar(self):
        from instagram import login_instagram as li
        from whatsapp.models import ConfigInstagram
        config = self.cuenta(vence_en=timedelta(days=1))
        self.red(Respuesta(400, {'error': {'type': 'OAuthException', 'code': 190, 'message': 'Invalid token'}}))
        self.assertEqual(li.renovar_tokens()['rechazado'], 1)
        config = ConfigInstagram.objects.select_related('sesion').get(pk=config.pk)
        self.assertEqual((config.access_token, config.ultimo_error), (TOKEN_IG, li.FALLO_RENOVAR))
        self.assertEqual(config.sesion.estado, 'desconectado')
        self.assertNotIn(TOKEN_IG, config.ultimo_error)

    def test_sin_respuesta_de_instagram_no_desconecta(self):
        from instagram import login_instagram as li
        from whatsapp.models import ConfigInstagram
        config = self.cuenta(vence_en=timedelta(days=1))
        self.red(requests.ConnectionError('sin red'))
        self.assertEqual(li.renovar_tokens()['red'], 1)
        config = ConfigInstagram.objects.select_related('sesion').get(pk=config.pk)
        self.assertEqual((config.ultimo_error, config.sesion.estado), (li.FALLO_RENOVAR_RED, 'conectado'))


class PermisosDeLaMetaApp(ConBase):
    def test_probar_permisos_no_toma_cuentas_de_instagram_login(self):
        from seguridad import permisos_meta as pm
        self.cuenta('17841400000000201', via='instagram')
        por_facebook = self.cuenta('17841400000000202', via='facebook')
        mock.patch('seguridad.conexiones._meta_actual', return_value=(None, '', '', '')).start()
        cuentas = pm.cuentas_a_probar()
        self.assertEqual([c['token'] for c in cuentas if c['tipo'] == 'instagram'], [por_facebook.access_token])


class HistorialAlConectar(ConBase):
    def test_conectar_con_instagram_encola_el_historial(self):
        from instagram import login_instagram as li
        sesion = SimpleNamespace(config_instagram=SimpleNamespace())
        mock.patch('instagram.login_instagram.canjear', return_value={'access_token': TOKEN_IG, 'expires_in': 5184000,
                                                                     'permisos': PERMISOS_IG}).start()
        mock.patch('instagram.login_instagram.perfil', return_value={'id': IG_USER_ID, 'usuario': 'sol'}).start()
        mock.patch('instagram.login_instagram.suscribir', return_value=True).start()
        guardar = mock.patch('facebook.login_meta.guardar_cuenta', return_value=(sesion, 'conectada')).start()
        li.conectar(SimpleNamespace(), 'code')
        self.assertNotIn('historial', guardar.call_args.kwargs)
