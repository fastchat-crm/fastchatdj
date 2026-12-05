"""Conexión verificada: permisos por función de las cuentas de Facebook e Instagram, la tarjeta de Conectar redes, las
guías y el motivo del Planificador cuando Meta rechaza por permisos. Meta siempre simulado:
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_permisos_cuenta
"""
import json
import os
import shutil
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import SimpleTestCase, TestCase  # noqa: E402
from django.utils import timezone  # noqa: E402

from whatsapp import permisos_cuenta as pc  # noqa: E402
from whatsapp import test_planificador_historias as th  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN = 'EAAPRUEBASECRETO999'
LEER = 'whatsapp.diagnostico_social.scopes_del_token'
APP = 'meta.credenciales.get_meta_app_credentials'
TODOS_FB = ['pages_messaging', 'pages_read_user_content', 'pages_manage_engagement', 'pages_manage_posts',
            'pages_read_engagement', 'pages_show_list']
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(th.MEDIOS, ignore_errors=True)


def leer(relativa):
    with open(os.path.join(RAIZ, relativa), encoding='utf-8') as archivo:
        return archivo.read()


def cuenta(proveedor='messenger', token=TOKEN, pk=7):
    config = SimpleNamespace(access_token=token)
    return SimpleNamespace(pk=pk, proveedor=proveedor, config_messenger=config, config_instagram=config)


def estados(resultado):
    return {f['clave']: (f['estado'], f['faltan']) for f in resultado['funciones']}


class PermisosTest(SimpleTestCase):
    def setUp(self):
        cache.clear()
        app = mock.patch(APP, return_value=('123456789012', 'secreto-de-app'))
        app.start()
        self.addCleanup(app.stop)

    def test_facebook_sin_permiso_de_publicar_dice_cual_falta_y_enlaza_a_meta(self):
        permisos = ['pages_messaging', 'pages_read_user_content', 'pages_manage_engagement', 'pages_read_engagement']
        with mock.patch(LEER, return_value=(permisos, '')) as consulta:
            resultado = pc.permisos_de_cuenta(cuenta())
        consulta.assert_called_once_with(TOKEN)
        self.assertEqual(estados(resultado), {
            'mensajes': ('listo', []), 'comentarios': ('listo', []), 'publicar': ('falta', ['pages_manage_posts']),
            'historias': ('falta', ['pages_manage_posts', 'pages_show_list'])})
        self.assertEqual([f['etiqueta'] for f in resultado['funciones']],
                         ['Responder mensajes', 'Comentarios', 'Publicar', 'Historias'])
        self.assertEqual(resultado['funciones'][2]['texto'], 'Falta activar: pages_manage_posts')
        self.assertTrue(resultado['verificado'])
        self.assertEqual(resultado['enlace']['url'], 'https://developers.facebook.com/apps/123456789012/')
        self.assertEqual(resultado['enlace']['proveedor'], 'Meta')
        self.assertIn('genera un token nuevo', resultado['como_activar'])

    def test_instagram_sin_publicar_y_con_todo_listo(self):
        with mock.patch(LEER, return_value=(['instagram_basic', 'instagram_manage_messages', 'instagram_manage_comments'], '')):
            resultado = pc.permisos_de_cuenta(cuenta('instagram'))
        self.assertEqual(estados(resultado)['publicar'], ('falta', ['instagram_content_publish']))
        self.assertEqual(estados(resultado)['historias'], ('falta', ['instagram_content_publish']))
        cache.clear()
        with mock.patch(LEER, return_value=(TODOS_FB, '')):
            resultado = pc.permisos_de_cuenta(cuenta())
        self.assertEqual({f['estado'] for f in resultado['funciones']}, {'listo'})
        self.assertIsNone(resultado['enlace'])
        self.assertEqual(resultado['como_activar'], '')

    def test_si_meta_no_responde_nunca_dice_listo_ni_muestra_el_error_crudo(self):
        crudo = f'No se pudo consultar los permisos del token: HTTPSConnectionPool url: /debug_token?input_token={TOKEN}'
        for respuesta in ([], crudo), ([], ''), ([], 'Faltan App ID / App Secret de la Meta App para inspeccionar el token.'):
            cache.clear()
            with mock.patch(LEER, return_value=respuesta):
                resultado = pc.permisos_de_cuenta(cuenta())
            self.assertFalse(resultado['verificado'])
            self.assertEqual({f['estado'] for f in resultado['funciones']}, {'sin_verificar'})
            self.assertEqual({f['texto'] for f in resultado['funciones']}, {'No se pudo verificar'})
            self.assertTrue(resultado['fallo'].startswith('No se pudo verificar'))
            self.assertNotIn(TOKEN, json.dumps(resultado, default=str))
        cache.clear()
        with mock.patch(LEER, side_effect=RuntimeError(TOKEN)):
            resultado = pc.permisos_de_cuenta(cuenta())
        self.assertEqual(resultado['fallo'], pc.SIN_RESPUESTA)
        self.assertNotIn(TOKEN, json.dumps(resultado, default=str))
        cache.clear()
        with mock.patch(LEER) as consulta:
            resultado = pc.permisos_de_cuenta(cuenta(token=''))
        consulta.assert_not_called()
        self.assertEqual(resultado['fallo'], pc.SIN_TOKEN)

    def test_cache_corta_sin_token_y_verificar_ahora_con_espera_minima(self):
        sesion = cuenta()
        self.assertIsNone(pc.permisos_en_cache(sesion))
        with mock.patch(LEER, return_value=(TODOS_FB, '')) as consulta:
            pc.permisos_de_cuenta(sesion)
            pc.permisos_de_cuenta(sesion)
            pc.permisos_de_cuenta(sesion, forzar=True)
            self.assertEqual(consulta.call_count, 1)
            self.assertEqual(pc.permisos_en_cache(sesion)['verificado'], True)
            guardado = cache.get(pc._llave(sesion, TOKEN))
            self.assertNotIn(TOKEN, repr(guardado))
            self.assertNotIn(TOKEN, pc._llave(sesion, TOKEN))
            cache.delete(f'permisos_cuenta:freno:{sesion.pk}')
            pc.permisos_de_cuenta(sesion, forzar=True)
            self.assertEqual(consulta.call_count, 2)
            otra = cuenta(token='EAAOTROTOKEN')
            self.assertIsNone(pc.permisos_en_cache(otra))
            pc.permisos_de_cuenta(otra)
            self.assertEqual(consulta.call_count, 3)
        with mock.patch('whatsapp.permisos_cuenta.cache') as falsa:
            falsa.set.side_effect = falsa.get.side_effect = RuntimeError('caché caída')
            with mock.patch(LEER, return_value=(TODOS_FB, '')):
                self.assertTrue(pc.permisos_de_cuenta(cuenta(pk=8))['verificado'])
            self.assertIsNone(pc.permisos_en_cache(cuenta(pk=8)))

    def test_el_freno_es_un_cerrojo_propio_por_cuenta_y_no_depende_de_la_entrada_de_permisos(self):
        sesion = cuenta()
        with mock.patch(LEER, return_value=(TODOS_FB, '')) as consulta:
            pc.permisos_de_cuenta(sesion, forzar=True)
            cache.set(pc._llave(sesion, TOKEN), {'permisos': TODOS_FB, 'fallo': '',
                                                 'en': timezone.now() - timedelta(hours=1)}, pc.CACHE_SEGUNDOS)
            pc.permisos_de_cuenta(sesion, forzar=True)
            self.assertEqual(consulta.call_count, 1)
            self.assertFalse(cache.add(f'permisos_cuenta:freno:{sesion.pk}', 1, 5))
            pc.permisos_de_cuenta(cuenta(pk=9), forzar=True)
            self.assertEqual(consulta.call_count, 2)
            cache.delete(pc._llave(sesion, TOKEN))
            pc.permisos_de_cuenta(sesion, forzar=True)
            self.assertEqual(consulta.call_count, 3)

    def test_solo_facebook_e_instagram(self):
        with mock.patch(LEER) as consulta:
            self.assertIsNone(pc.permisos_de_cuenta(cuenta('baileys')))
            self.assertIsNone(pc.permisos_en_cache(cuenta('tiktok')))
        consulta.assert_not_called()

    def test_permisos_para_el_planificador(self):
        with mock.patch(LEER, return_value=(['pages_read_engagement'], '')):
            self.assertEqual(pc.permisos_para(cuenta(), 'publicar'), (['pages_manage_posts'], True))
        cache.clear()
        with mock.patch(LEER, return_value=([], 'red caída')):
            self.assertEqual(pc.permisos_para(cuenta('instagram'), 'historias'),
                             (['instagram_basic', 'instagram_content_publish'], False))
        cache.clear()
        with mock.patch(LEER, return_value=(TODOS_FB, '')):
            self.assertEqual(pc.permisos_para(cuenta(), 'historias'),
                             (['pages_manage_posts', 'pages_read_engagement', 'pages_show_list'], False))


class GuiasTest(SimpleTestCase):
    def test_las_guias_de_facebook_e_instagram_piden_los_permisos_de_publicar(self):
        for ruta, permiso in (('whatsapp/templates/whatsapp/sesiones/_pane_facebook.html', 'pages_manage_posts'),
                              ('facebook/templates/facebook/cuentas/listado.html', 'pages_manage_posts'),
                              ('whatsapp/templates/whatsapp/sesiones/_pane_instagram.html', 'instagram_content_publish'),
                              ('instagram/templates/instagram/cuentas/listado.html', 'instagram_content_publish')):
            self.assertIn(permiso, leer(ruta), ruta)
        self.assertEqual(leer('facebook/templates/facebook/cuentas/listado.html').count('pages_manage_posts'), 2)
        self.assertEqual(leer('instagram/templates/instagram/cuentas/listado.html').count('instagram_content_publish'), 2)

    def test_plantillas_y_estaticos_sin_comentarios_ni_estilos_y_con_version(self):
        for ruta in ('whatsapp/templates/whatsapp/sesiones/_permisos_cuenta.html', 'static/js/whatsapp/permisos_cuenta.js',
                     'static/css/whatsapp/permisos_cuenta.css'):
            texto = leer(ruta)
            for marca in ('<!--', '{#', '/*', '<style', '#00cdff', 'outline', 'bg-info'):
                self.assertNotIn(marca, texto, (ruta, marca))
        js = leer('static/js/whatsapp/permisos_cuenta.js')
        self.assertNotIn('//', js.replace('://', ''))
        self.assertIn("var GENERAL = 'No se pudo verificar la cuenta.';", js)
        self.assertIn("if (!r.ok || tipo.indexOf('application/json') === -1) return null;", js)
        self.assertIn('error.propio ? error.message : GENERAL', js)
        tablero = leer('whatsapp/templates/whatsapp/sesiones/tablero.html')
        self.assertIn('/static/css/whatsapp/permisos_cuenta.css?v1.3', tablero)
        self.assertIn('/static/js/whatsapp/permisos_cuenta.js?v1.3', tablero)

    def test_chequeos_de_django(self):
        from django.core.management.base import SystemCheckError
        from django.core.checks import run_checks
        errores = [m for m in run_checks() if m.is_serious()]
        if errores:
            raise SystemCheckError(errores)


class TarjetaTest(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigInstagram, ConfigMessenger, SesionWhatsApp
        cache.clear()
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True, is_superuser=True)
        otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True, is_superuser=True)
        self.fb = SesionWhatsApp.objects.create(nombre='Página Demo', session_id='fb-demo', proveedor='messenger',
                                                usuario=self.yo, estado='conectado')
        ConfigMessenger.objects.create(sesion=self.fb, page_id='101', access_token=TOKEN, webhook_verify_token='v')
        self.ig = SesionWhatsApp.objects.create(nombre='IG Demo', session_id='ig-demo', proveedor='instagram',
                                                usuario=self.yo, estado='conectado')
        ConfigInstagram.objects.create(sesion=self.ig, ig_user_id='1784', page_id='101', access_token=TOKEN,
                                       webhook_verify_token='v')
        self.wa = SesionWhatsApp.objects.create(nombre='WA Demo', session_id='wa-demo', proveedor='baileys',
                                                usuario=self.yo, estado='conectado')
        self.ajena = SesionWhatsApp.objects.create(nombre='Ajena', session_id='fb-ajena', proveedor='messenger',
                                                   usuario=otro, estado='conectado')
        ConfigMessenger.objects.create(sesion=self.ajena, page_id='102', access_token='EAAAJENO', webhook_verify_token='v')
        from django.conf import settings
        clave = mock.patch.object(settings._wrapped, 'SECRET_KEY', 'clave-ficticia-de-pruebas')
        clave.start()
        settings.__dict__.pop('SECRET_KEY', None)
        self.addCleanup(settings.__dict__.pop, 'SECRET_KEY', None)
        self.addCleanup(clave.stop)
        self.client.force_login(self.yo)
        for objetivo in (mock.patch('core.funciones.log'), mock.patch(APP, return_value=('123456789012', 'x'))):
            objetivo.start()
            self.addCleanup(objetivo.stop)

    def verificar(self, pk):
        return json.loads(self.client.post('/whatsapp/sesiones/', {'action': 'verificar_permisos', 'id': pk}).content)

    def test_la_pagina_no_llama_a_meta_y_ofrece_verificar_solo_en_facebook_e_instagram(self):
        with mock.patch(LEER) as consulta:
            respuesta = self.client.get('/whatsapp/sesiones/')
            tarjeta = json.loads(self.client.get('/whatsapp/sesiones/', {'partial': 'card', 'id': self.fb.pk}).content)
        consulta.assert_not_called()
        html = respuesta.content.decode()
        self.assertEqual(html.count('data-verificar-permisos='), 2)
        self.assertIn(f'data-verificar-permisos="{self.fb.pk}"', html)
        self.assertIn(f'data-verificar-permisos="{self.ig.pk}"', html)
        self.assertNotIn(f'data-verificar-permisos="{self.wa.pk}"', html)
        self.assertIn('Aún no se verificó', html)
        self.assertIn('Verificar ahora', tarjeta['html'])
        self.assertNotIn(TOKEN, html)

    def test_verificar_ahora_pinta_lo_que_falta_y_la_carga_siguiente_lo_lee_de_la_cache(self):
        with mock.patch(LEER, return_value=(['pages_messaging', 'pages_read_user_content', 'pages_manage_engagement',
                                              'pages_read_engagement'], '')) as consulta:
            datos = self.verificar(self.fb.pk)
            pagina = self.client.get('/whatsapp/sesiones/').content.decode()
        self.assertEqual(consulta.call_count, 1)
        self.assertFalse(datos['error'])
        for texto in ('Responder mensajes', 'Comentarios', 'Publicar', 'Historias', 'Listo',
                      'Falta activar: <code>pages_manage_posts</code>', 'Abrir en Meta',
                      'href="https://developers.facebook.com/apps/123456789012/"', 'Verificar ahora', 'Verificado a las'):
            self.assertIn(texto, datos['html'], texto)
        self.assertNotIn(TOKEN, datos['html'])
        self.assertIn('Falta activar: <code>pages_manage_posts</code>', pagina)

    def test_si_meta_no_responde_la_tarjeta_dice_no_se_pudo_verificar(self):
        with mock.patch(LEER, return_value=([], f'error con input_token={TOKEN}')):
            datos = self.verificar(self.ig.pk)
        self.assertIn('No se pudo verificar', datos['html'])
        self.assertNotIn('Listo', datos['html'])
        self.assertNotIn('Abrir en Meta', datos['html'])
        self.assertIn('Verificar ahora', datos['html'])
        self.assertNotIn(TOKEN, datos['html'])

    def test_abrir_en_meta_solo_para_el_administrador_o_el_superusuario(self):
        from django.contrib.auth.models import Group
        from django.test import RequestFactory
        from autenticacion.models import Usuario
        from seguridad.perfiles import GRUPO_ADMINISTRACION
        from whatsapp import view_sesiones
        from whatsapp.models import SesionWhatsApp
        cliente = Usuario.objects.create_user(username='cliente', password='x')
        administrador = Usuario.objects.create_user(username='administrador', password='x', is_staff=True)
        administrador.groups.add(Group.objects.get_or_create(name=GRUPO_ADMINISTRACION)[0])
        faltan = (['pages_messaging', 'pages_read_user_content', 'pages_manage_engagement', 'pages_read_engagement'], '')
        vistos = {}
        for usuario in (cliente, administrador, self.yo):
            SesionWhatsApp.objects.filter(pk=self.fb.pk).update(usuario=usuario)
            cache.clear()
            pedido = RequestFactory().post('/whatsapp/sesiones/', {'action': 'verificar_permisos', 'id': self.fb.pk})
            pedido.user = Usuario.objects.get(pk=usuario.pk)
            pedido.session = self.client.session
            with mock.patch(LEER, return_value=faltan):
                html = json.loads(view_sesiones._accion_verificar_permisos(pedido).content)['html']
            self.assertIn('Falta activar: <code>pages_manage_posts</code>', html)
            self.assertIn('genera un token nuevo y pégalo en la cuenta desde Gestionar', html)
            vistos[usuario.username] = 'Abrir en Meta' in html
        self.assertEqual(vistos, {'cliente': False, 'administrador': True, 'yo': True})
        with mock.patch(LEER, return_value=faltan):
            self.verificar(self.fb.pk)
        self.assertTrue(self.client.get('/whatsapp/sesiones/').context['ver_meta'])
        tarjeta = json.loads(self.client.get('/whatsapp/sesiones/', {'partial': 'card', 'id': self.fb.pk}).content)
        self.assertIn('Abrir en Meta', tarjeta['html'])

    def test_solo_cuentas_propias_de_facebook_o_instagram(self):
        with mock.patch(LEER) as consulta:
            for pk in (self.ajena.pk, self.wa.pk, 0, 'x'):
                self.assertEqual(self.verificar(pk), {'error': True, 'message': 'Cuenta no encontrada.'}, pk)
        consulta.assert_not_called()


class PlanificadorPermisoTest(th.Base):
    def lista(self, sesion, tipo='historia', imagen=th.VERTICAL):
        return self.pieza(sesion, estado='programada', cuando=th.AHORA - timedelta(minutes=1), tipo=tipo, imagen=imagen)

    def test_el_error_de_permiso_dice_cual_falta(self):
        pieza = self.lista(self.fb)
        with mock.patch(LEER, return_value=(['pages_messaging', 'pages_read_engagement', 'pages_show_list'], '')):
            self.correr(graph_fb=th.Graph(publicar_historia=th.fallo(200)))
        destino = self.destino(pieza)
        self.assertEqual((destino.estado, destino.error_codigo), ('error', 'permiso'))
        self.assertEqual(destino.error_detalle, 'Falta activar en Meta: pages_manage_posts')
        self.assertEqual(self.recargar(pieza).motivo_error, 'Facebook (Café Aurora): falta activar un permiso de Meta.')
        pieza = self.lista(self.ig)
        with mock.patch(LEER, return_value=(['instagram_basic'], '')):
            self.correr(graph_ig=th.Graph(crear_contenedor_historia=th.fallo(10)))
        self.assertEqual(self.destino(pieza).error_detalle, 'Falta activar en Meta: instagram_content_publish')

    def test_el_resumen_de_la_pieza_es_una_linea_por_cuenta_y_el_detalle_util_se_conserva(self):
        pieza = self.pieza(self.fb, self.ig, estado='programada', cuando=th.AHORA - timedelta(minutes=1))
        with mock.patch(LEER, side_effect=[(['pages_messaging'], ''), (['instagram_basic'], '')]):
            self.correr(graph_fb=th.Graph(publicar_historia=th.fallo(200, mensaje='(#200) Missing Permissions')),
                        graph_ig=th.Graph(crear_contenedor_historia=th.fallo(10)))
        self.assertEqual(self.recargar(pieza).motivo_error.split('\n'), [
            'Facebook (Café Aurora): falta activar un permiso de Meta.',
            'Instagram (Café Aurora IG): falta activar un permiso de Meta.'])
        self.assertEqual(self.destino(pieza, 'facebook').error_detalle,
                         'Falta activar en Meta: pages_manage_posts, pages_read_engagement, pages_show_list')
        otra = self.lista(self.ig)
        self.correr(graph_ig=th.Graph(crear_contenedor_historia=th.fallo(36003, mensaje='The aspect ratio is not supported.')))
        detalle = self.destino(otra).error_detalle
        self.assertTrue(detalle.endswith('Detalle de Meta: The aspect ratio is not supported.'), detalle)
        self.assertEqual(self.recargar(otra).motivo_error,
                         'Instagram (Café Aurora IG): Instagram rechazó la imagen de la historia (código 36003): revisa el formato.')
        generica = self.lista(self.fb)
        self.correr(graph_fb=th.Graph(publicar_historia=th.fallo(368)))
        self.assertNotIn('Detalle de Meta', self.destino(generica).error_detalle)
        from whatsapp.planificador_publicar import con_detalle
        for texto in ('Error de Meta', '(#10) Permissions error', 'An unknown error has occurred.',
                      "(#200) The user hasn't authorized the application to perform this action"):
            self.assertEqual(con_detalle('Motivo.', texto), 'Motivo.', texto)
        self.assertEqual(con_detalle('Motivo', 'Media ID is not available'), 'Motivo. Detalle de Meta: Media ID is not available')

    def test_si_meta_no_confirma_nombra_los_que_pide_la_funcion(self):
        pieza = self.lista(self.fb)
        with mock.patch(LEER, return_value=([], f'red caída {th.TOKEN_FB}')):
            self.correr(graph_fb=th.Graph(publicar_historia=th.fallo(200)))
        detalle = self.destino(pieza).error_detalle
        self.assertEqual(detalle, 'Falta un permiso de Meta: revisa pages_manage_posts, pages_read_engagement y '
                                  'pages_show_list')
        self.assertNotIn(th.TOKEN_FB, detalle)

    def test_el_panel_enlaza_a_conectar_redes_solo_en_errores_de_permiso(self):
        from whatsapp import view_planificador
        pieza = self.lista(self.fb)
        with mock.patch(LEER, return_value=([], 'red caída')):
            self.correr(graph_fb=th.Graph(publicar_historia=th.fallo(200)))
        self.assertEqual(view_planificador._destino(self.destino(pieza), pieza).conectar,
                         f'/whatsapp/sesiones/?revisar={self.fb.pk}#cuenta-{self.fb.pk}')
        tarjeta = leer('whatsapp/templates/whatsapp/sesiones/_card.html')
        self.assertIn('id="cuenta-{{ sesion.id }}"', tarjeta)
        otra = self.lista(self.fb)
        self.correr(graph_fb=th.Graph(publicar_historia=th.fallo(100)))
        self.assertEqual(self.destino(otra).error_codigo, 'formato')
        self.assertEqual(view_planificador._destino(self.destino(otra), otra).conectar, '')
        panel = leer('templates/whatsapp/planificador/_panel.html')
        self.assertIn('{% if d.conectar %}', panel)
        self.assertIn('Abrir Conectar redes', panel)
        self.assertIn('{{ s.frase|linebreaksbr }}', panel)
