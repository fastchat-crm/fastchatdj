"""Verificar ahora para WhatsApp API, WhatsApp QR, TikTok, LinkedIn y YouTube: "Funciona: Sí / No / No se pudo comprobar"
por cuenta. Todas las redes y el servicio de WhatsApp QR van simulados:
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_verificar_cuenta
"""
import json
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import SimpleTestCase, TestCase  # noqa: E402
from django.utils import timezone  # noqa: E402

from whatsapp import cuentas_oauth as co  # noqa: E402
from whatsapp import verificar_cuenta as vc  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN = 'EAAPRUEBASECRETO999'
TOKEN_OAUTH = 'ya29.TOKENSECRETO777'
GRAPH = 'whatsapp.verificar_cuenta._graph'
NODE = 'whatsapp.services.WhatsAppService.check_session_status'
VIGENTE = 'whatsapp.cuentas_oauth.token_vigente'
MODULO = 'whatsapp.cuentas_oauth.modulo'
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def leer(relativa):
    with open(os.path.join(RAIZ, relativa), encoding='utf-8') as archivo:
        return archivo.read()


def respuesta(estado=200, cuerpo=None):
    return SimpleNamespace(status_code=estado, json=lambda: cuerpo if cuerpo is not None else {})


def numero(status='CONNECTED', envio='AVAILABLE', calidad='GREEN'):
    return respuesta(200, {'id': '1906385232743451', 'verified_name': 'Tienda Demo', 'display_phone_number': '+593 99',
                           'quality_rating': calidad, 'code_verification_status': 'VERIFIED', 'status': status,
                           'health_status': {'can_send_message': envio, 'entities': []}})


def graph(num=None, cuenta=None, plantillas=None):
    def falso(ruta, token, parametros):
        if ruta.endswith('/message_templates'):
            return plantillas or respuesta(200, {'data': [{'id': '1'}, {'id': '2'}], 'paging': {}})
        if ruta == '/102290129340398':
            return cuenta or respuesta(200, {'account_review_status': 'APPROVED', 'id': '102290129340398'})
        return num or numero()
    return falso


def meta(pk=11, activo=True, token=TOKEN):
    config = SimpleNamespace(access_token=token, phone_number_id='1906385232743451', waba_id='102290129340398')
    return SimpleNamespace(pk=pk, proveedor='meta', activo=activo, session_id='1906385232743451', config_meta=config)


def baileys(pk=12, activo=True):
    return SimpleNamespace(pk=pk, proveedor='baileys', activo=activo, session_id='uuid-qr-demo')


def oauth(red='youtube', pk=13, scopes='https://www.googleapis.com/auth/youtube.force-ssl', activo=True, config=True):
    datos = SimpleNamespace(access_token=TOKEN_OAUTH, refresh_token='1//renovar', scopes=scopes, red=red) if config else None
    return SimpleNamespace(pk=pk, proveedor=red, activo=activo, session_id=f'{red}-x', config_oauth=datos)


def servicio(comprobar=None, error=None):
    instancia = mock.Mock()
    if error is not None:
        instancia.comprobar.side_effect = error
    else:
        instancia.comprobar.return_value = comprobar or {'nombre': 'Cuenta'}
    modulo = mock.Mock()
    modulo.Servicio.return_value = instancia
    return modulo


def estados(resultado):
    return {f['clave']: f['estado'] for f in resultado['funciones']}


class WhatsAppApiTest(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_numero_conectado_con_plantillas_funciona_si(self):
        with mock.patch(GRAPH, side_effect=graph()) as llamada:
            r = vc.verificacion_de_cuenta(meta(), forzar=True)
        self.assertEqual(r['funciona'], vc.SI)
        self.assertEqual(estados(r), {'mensajes': 'listo', 'plantillas': 'listo', 'calidad': 'listo'})
        self.assertEqual(r['funciones'][1]['texto'], 'Listo: 2 plantillas aprobadas')
        self.assertEqual(r['detalle'], 'Nombre verificado: Tienda Demo')
        rutas = [c.args[0] for c in llamada.call_args_list]
        self.assertEqual(rutas, ['/1906385232743451', '/102290129340398', '/102290129340398/message_templates'])
        campos = llamada.call_args_list[0].args[2]['fields'].split(',')
        self.assertEqual(set(campos), {'verified_name', 'display_phone_number', 'quality_rating',
                                       'code_verification_status', 'status', 'health_status'})
        self.assertNotIn('messaging_limit_tier', campos)
        self.assertEqual(llamada.call_args_list[2].args[2], {'status': 'APPROVED', 'fields': 'id', 'limit': 100})

    def test_bloqueado_desconectado_o_sin_plantillas_funciona_no(self):
        casos = (
            (graph(num=numero(envio='BLOCKED')), 'mensajes', 'Meta bloqueó el envío de este número'),
            (graph(num=numero(status='FLAGGED', envio='')), 'mensajes', 'El número no está conectado en Meta (estado FLAGGED)'),
            (graph(cuenta=respuesta(200, {'account_review_status': 'REJECTED'})), 'mensajes',
             'Meta rechazó la cuenta de WhatsApp Business.'),
            (graph(plantillas=respuesta(200, {'data': []})), 'plantillas', 'No tiene plantillas aprobadas'),
            (graph(num=numero(calidad='RED')), 'calidad', 'Baja: Meta puede limitar el número'),
        )
        for falso, clave, texto in casos:
            cache.clear()
            with self.subTest(texto=texto), mock.patch(GRAPH, side_effect=falso):
                r = vc.verificacion_de_cuenta(meta(), forzar=True)
                funcion = next(f for f in r['funciones'] if f['clave'] == clave)
                self.assertEqual((r['funciona'], funcion['estado'], funcion['texto']), (vc.NO, 'falta', texto))

    def test_status_malos_dan_no_y_desconocidos_dan_aviso(self):
        for estado in vc.ESTADOS_MALOS:
            cache.clear()
            with self.subTest(estado=estado), mock.patch(GRAPH, side_effect=graph(num=numero(status=estado))):
                r = vc.verificacion_de_cuenta(meta(), forzar=True)
                self.assertEqual((r['funciona'], estados(r)['mensajes']), (vc.NO, 'falta'))
                self.assertEqual(r['funciones'][0]['texto'], f'El número no está conectado en Meta (estado {estado})')
        for estado in ('XYZ', 'PENDING', 'RATE_LIMITED', 'MESSAGING_LIMIT_TIER_2', 'ALGO_NUEVO'):
            cache.clear()
            with self.subTest(estado=estado), mock.patch(GRAPH, side_effect=graph(num=numero(status=estado))):
                r = vc.verificacion_de_cuenta(meta(), forzar=True)
                self.assertEqual((r['funciona'], estados(r)['mensajes']), (vc.SI, 'aviso'))
                self.assertEqual(r['funciones'][0]['texto'], f'Estado desconocido en Meta ({estado})')

    def test_bloqueado_le_gana_a_cualquier_status(self):
        for estado in ('CONNECTED', 'XYZ', 'FLAGGED'):
            cache.clear()
            with self.subTest(estado=estado), mock.patch(GRAPH, side_effect=graph(num=numero(status=estado,
                                                                                          envio='BLOCKED'))):
                r = vc.verificacion_de_cuenta(meta(), forzar=True)
                self.assertEqual((r['funciona'], estados(r)['mensajes'], r['funciones'][0]['texto']),
                                 (vc.NO, 'falta', 'Meta bloqueó el envío de este número'))

    def test_sin_datos_de_envio_ni_status_no_se_pudo_comprobar(self):
        with mock.patch(GRAPH, side_effect=graph(num=numero(status='', envio=''))):
            r = vc.verificacion_de_cuenta(meta(), forzar=True)
        self.assertTrue(r['verificado'])
        self.assertEqual((r['funciona'], estados(r)['mensajes']), (vc.SIN_COMPROBAR, 'sin_verificar'))

    def test_calidad_media_y_envio_limitado_son_avisos_y_sigue_funcionando(self):
        with mock.patch(GRAPH, side_effect=graph(num=numero(envio='LIMITED', calidad='YELLOW'))):
            r = vc.verificacion_de_cuenta(meta(), forzar=True)
        self.assertEqual(r['funciona'], vc.SI)
        self.assertEqual(estados(r), {'mensajes': 'aviso', 'plantillas': 'listo', 'calidad': 'aviso'})

    def test_mas_de_cien_plantillas_y_lista_que_falla(self):
        lleno = respuesta(200, {'data': [{'id': str(i)} for i in range(100)], 'paging': {'next': 'https://x'}})
        with mock.patch(GRAPH, side_effect=graph(plantillas=lleno)):
            r = vc.verificacion_de_cuenta(meta(), forzar=True)
        self.assertEqual(r['funciones'][1]['texto'], 'Listo: 100 o más plantillas aprobadas')
        cache.clear()
        with mock.patch(GRAPH, side_effect=graph(plantillas=respuesta(500))):
            r = vc.verificacion_de_cuenta(meta(), forzar=True)
        self.assertEqual((r['funciona'], estados(r)['plantillas']), (vc.SI, 'sin_verificar'))

    def test_token_rechazado_y_red_caida_con_texto_fijo(self):
        cuerpo = {'error': {'message': f'Invalid OAuth access token {TOKEN}', 'code': 190}}
        with mock.patch(GRAPH, return_value=respuesta(401, cuerpo)):
            r = vc.verificacion_de_cuenta(meta(), forzar=True)
        self.assertEqual((r['funciona'], r['fallo'], r['reconectar']), (vc.NO, vc.TOKEN_META, ''))
        self.assertEqual(set(estados(r).values()), {'sin_verificar'})
        cache.clear()
        with mock.patch(GRAPH, side_effect=co.ErrorRed(co.FALLO_DE_RED['tiempo'], motivo='tiempo')):
            r = vc.verificacion_de_cuenta(meta(), forzar=True)
        self.assertEqual((r['funciona'], r['fallo']), (vc.SIN_COMPROBAR, vc.SIN_RESPUESTA))
        cache.clear()
        with mock.patch(GRAPH, return_value=respuesta(403, {'error': {'code': 200}})):
            self.assertEqual(vc.verificacion_de_cuenta(meta(), forzar=True)['fallo'], vc.PERMISO_META)
        self.assertNotIn(TOKEN, json.dumps(r, default=str))

    def test_sin_token_o_id_raro_no_llama(self):
        sesion = meta(token='')
        rara = meta(pk=21)
        rara.config_meta.phone_number_id = '../me'
        with mock.patch(GRAPH) as llamada:
            self.assertEqual(vc.verificacion_de_cuenta(sesion, forzar=True)['fallo'], vc.SIN_DATOS_META)
            self.assertEqual(vc.verificacion_de_cuenta(rara, forzar=True)['fallo'], vc.SIN_DATOS_META)
        llamada.assert_not_called()

    def test_graph_usa_host_fijo_y_token_en_cabecera(self):
        with mock.patch('whatsapp.cuentas_oauth.pedir', return_value=respuesta()) as pedir:
            vc._graph('/123', TOKEN, {'fields': 'status'})
        metodo, url, hosts = pedir.call_args.args
        self.assertEqual((metodo, hosts), ('GET', ('graph.facebook.com',)))
        self.assertTrue(url.startswith('https://graph.facebook.com/v') and url.endswith('/123'))
        self.assertNotIn(TOKEN, url)
        self.assertEqual(pedir.call_args.kwargs['headers'], {'Authorization': f'Bearer {TOKEN}'})


class WhatsAppQrTest(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_enlazado_no_enlazado_y_servicio_caido(self):
        casos = (
            ({'success': True, 'connected': True, 'is_active': True}, vc.SI, 'listo'),
            ({'success': True, 'connected': False, 'is_active': True}, vc.NO, 'falta'),
            ({'success': False, 'not_found': True, 'error': 'x'}, vc.NO, 'falta'),
            ({'success': False, 'error': 'Error de conexión: http://node/session?token=abc'}, vc.SIN_COMPROBAR,
             'sin_verificar'),
        )
        for devuelve, funciona, numero_estado in casos:
            cache.clear()
            with self.subTest(devuelve=devuelve), mock.patch(NODE, return_value=devuelve) as consulta:
                r = vc.verificacion_de_cuenta(baileys(), forzar=True)
                self.assertEqual((r['funciona'], estados(r)['numero']), (funciona, numero_estado))
                consulta.assert_called_once_with('uuid-qr-demo')
                self.assertNotIn('token=abc', json.dumps(r, default=str))

    def test_la_comprobacion_no_cambia_el_estado_de_la_cuenta(self):
        sesion = baileys()
        sesion.save = mock.Mock()
        with mock.patch(NODE, return_value={'success': True, 'connected': False, 'is_active': False}):
            vc.verificacion_de_cuenta(sesion, forzar=True)
        sesion.save.assert_not_called()


class RedesOAuthTest(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_youtube_con_permiso_funciona_si(self):
        modulo = servicio()
        with mock.patch(VIGENTE) as vigente, mock.patch(MODULO, return_value=modulo) as cargar:
            r = vc.verificacion_de_cuenta(oauth(), forzar=True)
        vigente.assert_called_once()
        cargar.assert_called_once_with('youtube', 'servicio')
        modulo.Servicio.return_value.comprobar.assert_called_once_with()
        self.assertEqual(r['funciona'], vc.SI)
        self.assertEqual(estados(r), {'canal': 'listo', 'publicar': 'listo', 'comentarios': 'listo'})

    def test_permisos_que_faltan_por_red(self):
        casos = (
            ('tiktok', 'user.info.basic,video.list', {'publicar': ['video.publish']}),
            ('linkedin', 'rw_organization_admin r_organization_social',
             {'publicar': ['w_organization_social'], 'comentarios': ['w_organization_social']}),
            ('youtube', 'https://www.googleapis.com/auth/youtube.upload', {'comentarios': ['youtube.force-ssl']}),
        )
        for red, scopes, faltan in casos:
            cache.clear()
            with self.subTest(red=red), mock.patch(VIGENTE), mock.patch(MODULO, return_value=servicio()):
                r = vc.verificacion_de_cuenta(oauth(red, scopes=scopes), forzar=True)
                self.assertEqual(r['funciona'], vc.NO)
                self.assertEqual({f['clave']: f['faltan'] for f in r['funciones'] if f['faltan']}, faltan)
                self.assertTrue(all(f['texto'] == 'Falta activar: ' for f in r['funciones'] if f['faltan']))

    def test_linkedin_acepta_los_permisos_feed(self):
        scopes = 'r_organization_admin w_organization_social_feed r_organization_social_feed'
        with mock.patch(VIGENTE), mock.patch(MODULO, return_value=servicio()):
            self.assertEqual(vc.verificacion_de_cuenta(oauth('linkedin', scopes=scopes), forzar=True)['funciona'], vc.SI)

    def test_token_vencido_pide_volver_a_conectar(self):
        with mock.patch(VIGENTE, side_effect=co.ErrorRed(co.RECONECTAR, motivo='sin_refresh', reconectar=True)), \
                mock.patch(MODULO) as cargar:
            r = vc.verificacion_de_cuenta(oauth('tiktok', scopes='user.info.basic'), forzar=True)
        cargar.assert_not_called()
        self.assertEqual((r['funciona'], r['reconectar'], r['fallo']), (vc.NO, '/tiktok/oauth/inicio/', vc.VENCIDO))
        cache.clear()
        error = co.ErrorRed('Tu usuario de LinkedIn ya no administra esta página. Vuelve a conectarla.',
                            motivo='sin_pagina', reconectar=True)
        with mock.patch(VIGENTE), mock.patch(MODULO, return_value=servicio(error=error)):
            r = vc.verificacion_de_cuenta(oauth('linkedin'), forzar=True)
        self.assertEqual((r['funciona'], r['reconectar'], r['fallo']), (vc.NO, '/linkedin/oauth/inicio/', error.mensaje))
        cache.clear()
        self.assertEqual(vc.verificacion_de_cuenta(oauth('youtube', config=False), forzar=True)['reconectar'],
                         '/youtube/oauth/inicio/')

    def test_fallo_de_red_o_inesperado_no_se_pudo_comprobar(self):
        with mock.patch(VIGENTE), mock.patch(MODULO, return_value=servicio(
                error=co.ErrorRed(co.FALLO_DE_RED['red'], motivo='red'))):
            r = vc.verificacion_de_cuenta(oauth(), forzar=True)
        self.assertEqual((r['funciona'], r['reconectar']), (vc.SIN_COMPROBAR, ''))
        self.assertEqual(r['fallo'], 'No se pudo comprobar. ' + co.FALLO_DE_RED['red'])
        cache.clear()
        with mock.patch(VIGENTE), mock.patch(MODULO, return_value=servicio(error=ValueError(TOKEN_OAUTH))):
            r = vc.verificacion_de_cuenta(oauth(), forzar=True)
        self.assertEqual((r['funciona'], r['fallo']), (vc.SIN_COMPROBAR, vc.GENERAL))
        self.assertNotIn(TOKEN_OAUTH, json.dumps(r, default=str))

    def test_sin_scopes_guardados_y_tiktok_de_mensajes(self):
        with mock.patch(VIGENTE), mock.patch(MODULO, return_value=servicio()):
            r = vc.verificacion_de_cuenta(oauth('tiktok', scopes=''), forzar=True)
        self.assertEqual(r['funciona'], vc.SIN_COMPROBAR)
        self.assertEqual(set(estados(r).values()), {'sin_verificar'})
        for red in ('linkedin', 'youtube'):
            cache.clear()
            with self.subTest(red=red), mock.patch(VIGENTE), mock.patch(MODULO, return_value=servicio()):
                r = vc.verificacion_de_cuenta(oauth(red, scopes=''), forzar=True)
                self.assertTrue(r['verificado'])
                self.assertEqual((r['funciona'], estados(r)['publicar']), (vc.SIN_COMPROBAR, 'sin_verificar'))
        cache.clear()
        mensajes = SimpleNamespace(pk=30, proveedor='tiktok', activo=True, session_id='tt', config_tiktok=object())
        with mock.patch(VIGENTE) as vigente:
            r = vc.verificacion_de_cuenta(mensajes, forzar=True)
        vigente.assert_not_called()
        self.assertEqual((r['funciona'], r['fallo']), (vc.SIN_COMPROBAR, vc.TIKTOK_MENSAJES))


class CacheYPausaTest(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_pausada_no_llama_a_ninguna_red(self):
        with mock.patch(GRAPH) as g, mock.patch(NODE) as n, mock.patch(VIGENTE) as v:
            for sesion in (meta(activo=False), baileys(activo=False), oauth(activo=False)):
                r = vc.verificacion_de_cuenta(sesion, forzar=True)
                self.assertEqual((r['funciona'], r['pausada'], r['fallo']), (vc.SIN_COMPROBAR, True, vc.PAUSADA))
                self.assertEqual(vc.verificacion_en_cache(sesion)['pausada'], True)
        g.assert_not_called()
        n.assert_not_called()
        v.assert_not_called()

    def test_cache_freno_y_huella(self):
        sesion = meta()
        self.assertIsNone(vc.verificacion_en_cache(sesion))
        with mock.patch(GRAPH, side_effect=graph()) as llamada:
            vc.verificacion_de_cuenta(sesion, forzar=True)
            self.assertEqual(vc.verificacion_en_cache(sesion)['funciona'], vc.SI)
            vc.verificacion_de_cuenta(sesion, forzar=True)
            self.assertEqual(llamada.call_count, 3)
            vc.verificacion_de_cuenta(sesion)
            self.assertEqual(llamada.call_count, 3)
            otra = meta(token='EAAOTROTOKEN')
            self.assertIsNone(vc.verificacion_en_cache(otra))
        self.assertFalse(cache.add(f'verificar_cuenta:freno:{sesion.pk}', 1, 5))
        guardado = cache.get(vc._llave(sesion, 'meta'))
        self.assertNotIn(TOKEN, json.dumps(guardado, default=str))
        self.assertEqual(guardado['resultados']['mensajes'][0], 'listo')

    def test_cache_caida_no_rompe(self):
        with mock.patch('whatsapp.verificar_cuenta.cache') as falsa, mock.patch(GRAPH, side_effect=graph()):
            falsa.get.side_effect = falsa.set.side_effect = falsa.add.side_effect = RuntimeError('redis')
            self.assertEqual(vc.verificacion_de_cuenta(meta(), forzar=True)['funciona'], vc.SI)
            self.assertIsNone(vc.verificacion_en_cache(meta()))

    def test_redes_que_no_aplican(self):
        for proveedor in ('messenger', 'instagram', 'otra'):
            sesion = SimpleNamespace(pk=1, proveedor=proveedor, activo=True)
            self.assertIsNone(vc.verificacion_de_cuenta(sesion, forzar=True))
            self.assertIsNone(vc.verificacion_en_cache(sesion))


class EstaticosTest(SimpleTestCase):
    def test_plantillas_y_estaticos_sin_comentarios_ni_estilos(self):
        for ruta in ('whatsapp/templates/whatsapp/sesiones/_verificar_cuenta.html',
                     'whatsapp/templates/whatsapp/sesiones/_funciona_cuenta.html',
                     'whatsapp/templates/whatsapp/sesiones/_permisos_cuenta.html',
                     'static/js/whatsapp/permisos_cuenta.js', 'static/css/whatsapp/permisos_cuenta.css'):
            texto = leer(ruta)
            for marca in ('<!--', '{#', '/*', '<style', '#00cdff', 'outline', 'bg-info', 'btn-info', '.innerHTML = datos', 'molde.innerHTML'):
                self.assertNotIn(marca, texto, (ruta, marca))
        plantilla = leer('whatsapp/templates/whatsapp/sesiones/_verificar_cuenta.html')
        self.assertNotIn('|safe', plantilla)
        for clase in ('btn btn-primary', 'btn btn-danger'):
            self.assertIn(clase, plantilla)
        js = leer('static/js/whatsapp/permisos_cuenta.js')
        self.assertIn("cuenta ? 'verificar_cuenta' : 'verificar_permisos'", js)
        self.assertIn("new DOMParser().parseFromString(String(datos.html), 'text/html')", js)
        self.assertIn('nuevo = limpiar(document.adoptNode(nuevo));', js)
        self.assertIn("querySelectorAll('script, iframe, object, embed')", js)
        self.assertIn("nombre.indexOf('on') === 0", js)
        self.assertIn('javascript:', js)
        self.assertNotIn('//', js.replace('://', ''))


class TarjetaTest(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigMeta, ConfigOAuthRed, SesionWhatsApp
        from django.conf import settings
        cache.clear()
        clave = mock.patch.object(settings._wrapped, 'SECRET_KEY', 'clave-ficticia-de-pruebas')
        clave.start()
        settings.__dict__.pop('SECRET_KEY', None)
        self.addCleanup(settings.__dict__.pop, 'SECRET_KEY', None)
        self.addCleanup(clave.stop)
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True, is_superuser=True)
        otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True, is_superuser=True)
        self.wa_api = SesionWhatsApp.objects.create(nombre='WA API', session_id='1906385232743451', proveedor='meta',
                                                    usuario=self.yo, estado='conectado')
        ConfigMeta.objects.create(sesion=self.wa_api, waba_id='102290129340398', phone_number_id='1906385232743451',
                                  access_token=TOKEN, webhook_verify_token='v')
        self.qr = SesionWhatsApp.objects.create(nombre='WA QR', session_id='uuid-qr-demo', proveedor='baileys',
                                                usuario=self.yo, estado='conectado')
        self.cuentas = {}
        for red, scopes in (('tiktok', 'user.info.basic,video.list,video.publish'),
                            ('linkedin', 'rw_organization_admin r_organization_social w_organization_social'),
                            ('youtube', 'https://www.googleapis.com/auth/youtube.force-ssl')):
            sesion = SesionWhatsApp.objects.create(nombre=f'{red} demo', session_id=f'{red}-demo', proveedor=red,
                                                   usuario=self.yo, estado='conectado')
            ConfigOAuthRed.objects.create(sesion=sesion, red=red, cuenta_id=f'id-{red}', access_token=TOKEN_OAUTH,
                                          refresh_token='1//renovar', scopes=scopes,
                                          token_expira_en=timezone.now() + timedelta(hours=5))
            self.cuentas[red] = sesion
        self.ajena = SesionWhatsApp.objects.create(nombre='Ajena', session_id='uuid-ajena', proveedor='baileys',
                                                   usuario=otro, estado='conectado')
        self.pausada = SesionWhatsApp.objects.create(nombre='Pausada', session_id='uuid-pausada', proveedor='baileys',
                                                     usuario=self.yo, estado='conectado', activo=False)
        self.client.force_login(self.yo)
        objetivo = mock.patch('core.funciones.log')
        objetivo.start()
        self.addCleanup(objetivo.stop)

    def verificar(self, pk):
        return json.loads(self.client.post('/whatsapp/sesiones/', {'action': 'verificar_cuenta', 'id': pk}).content)

    def test_la_pagina_no_llama_a_ninguna_red_y_ofrece_verificar_en_cada_cuenta(self):
        with mock.patch(GRAPH) as g, mock.patch(NODE) as n, mock.patch(VIGENTE) as v:
            html = self.client.get('/whatsapp/sesiones/').content.decode()
        for falso in (g, n, v):
            falso.assert_not_called()
        for sesion in (self.wa_api, self.qr, *self.cuentas.values()):
            self.assertIn(f'data-verificar-cuenta="{sesion.pk}"', html)
        self.assertNotIn(f'data-verificar-cuenta="{self.pausada.pk}"', html)
        self.assertIn(vc.PAUSADA, html)
        self.assertIn('Sin comprobar todavía', html)
        self.assertNotIn(TOKEN, html)
        self.assertNotIn(TOKEN_OAUTH, html)

    def test_verificar_ahora_pinta_funciona_y_la_carga_siguiente_lo_lee_de_la_cache(self):
        with mock.patch(GRAPH, side_effect=graph()) as g:
            datos = self.verificar(self.wa_api.pk)
            pagina = self.client.get('/whatsapp/sesiones/').content.decode()
        self.assertEqual(g.call_count, 3)
        self.assertFalse(datos['error'])
        self.assertIn('Funciona:', datos['html'])
        self.assertIn('<strong>Sí</strong>', datos['html'])
        self.assertIn('Listo: 2 plantillas aprobadas', datos['html'])
        self.assertIn('Listo: 2 plantillas aprobadas', pagina)
        self.assertNotIn(TOKEN, datos['html'])
        with mock.patch(NODE, return_value={'success': True, 'connected': False, 'is_active': False}):
            datos = self.verificar(self.qr.pk)
        self.assertIn('<strong>No</strong>', datos['html'])
        self.assertIn('vuelve a escanear el código QR', datos['html'])

    def test_redes_oauth_y_volver_a_conectar(self):
        with mock.patch(MODULO, return_value=servicio()):
            datos = self.verificar(self.cuentas['youtube'].pk)
        self.assertIn('<strong>Sí</strong>', datos['html'])
        error = co.ErrorRed(co.RECONECTAR, estado=401, motivo='no_autorizado', reconectar=True)
        cache.clear()
        with mock.patch(MODULO, return_value=servicio(error=error)):
            datos = self.verificar(self.cuentas['linkedin'].pk)
        self.assertIn('<strong>No</strong>', datos['html'])
        self.assertIn('href="/linkedin/oauth/inicio/"', datos['html'])
        self.assertIn('Vuelve a conectar la cuenta', datos['html'])
        self.assertNotIn(TOKEN_OAUTH, datos['html'])

    def test_cuenta_ajena_pausada_o_de_otra_red(self):
        from whatsapp.models import SesionWhatsApp
        fb = SesionWhatsApp.objects.create(nombre='FB', session_id='fb-x', proveedor='messenger', usuario=self.yo)
        with mock.patch(NODE) as n:
            for pk in (self.ajena.pk, fb.pk, 'x', ''):
                self.assertEqual(self.verificar(pk), {'error': True, 'message': 'Cuenta no encontrada.'})
            datos = self.verificar(self.pausada.pk)
        n.assert_not_called()
        self.assertIn(vc.PAUSADA, datos['html'])
        self.assertNotIn('data-verificar-cuenta', datos['html'])
