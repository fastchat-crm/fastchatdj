"""Pruebas de "Validar" permiso por permiso (seguridad/validar_permisos_meta.py) y de "Probar estas credenciales" por
bloque (seguridad/probar_credenciales.py) en Conexiones de la plataforma.

Sin base de datos ni llamadas reales: la base cortada de seguridad/test_conexiones.py y `requests` simulado. Uso
(dentro del árbol):

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python correr_pruebas.py \
        seguridad.test_validar_permisos_meta
"""
import json
import re
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase

from core.crypto import encrypt_text
from seguridad import conexiones as cx
from seguridad import estado_meta as em
from seguridad import perfiles
from seguridad import permisos_meta as pmeta
from seguridad import probar_credenciales as pc
from seguridad import test_conexiones as base
from seguridad import validar_permisos_meta as vpm

BASE = Path(settings.BASE_DIR)
TOKEN = 'tokenDeCuentaDePrueba0000000000zQ'
TEXTO_CRUDO = 'TEXTO-CRUDO-DE-META-que-no-debe-salir'
SECRETO_LINKEDIN = 'linkedinSecretoDePrueba00000W'
SECRETO_TIKTOK_DEV = 'tiktokDevSecretoDePrueba000Pq'
CUENTAS = {
    'whatsapp': {'nombre': '+593 99 000 0000', 'propia': True, 'token': TOKEN, 'waba_id': '11112222333'},
    'anuncios': {'nombre': '+593 99 000 0000', 'propia': True, 'token': TOKEN, 'ad_account_id': 'act_44445555'},
    'facebook': {'nombre': 'Página Sol', 'propia': False, 'token': TOKEN, 'page_id': '66667777888'},
    'instagram': {'nombre': '@sol', 'propia': True, 'token': TOKEN, 'ig_user_id': '17841400000', 'page_id': '6666777'},
    'sistema': {'nombre': 'Usuario del sistema', 'propia': True, 'token': TOKEN, 'business_id': '998877665544'},
    'negocio': {'nombre': 'Usuario del sistema', 'propia': True, 'token': TOKEN, 'business_id': '998877665544'},
}


def http(estado, cuerpo):
    return SimpleNamespace(status_code=estado, json=lambda: cuerpo)


class ValidarTest(base.SinBase):
    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(vpm, 'transaction', base.SIN_TRANSACCION))
        self.cuenta = self.parchear(mock.patch.object(vpm, 'cuenta_para', side_effect=lambda tipo: CUENTAS[tipo]))
        self.post = self.parchear(mock.patch('requests.post', side_effect=AssertionError('POST a Meta')))
        self.request = self.parchear(mock.patch('requests.request', side_effect=AssertionError('Escritura a Meta')))
        self.get.side_effect = self.graph
        self.error = None

    def graph(self, url, params=None, **opciones):
        self.assertIs(opciones.get('allow_redirects'), False)
        self.assertLessEqual(sum(opciones['timeout']), 10)
        self.assertTrue(url.startswith('https://graph.facebook.com/'), url)
        if self.error:
            return http(400, {'error': {**self.error, 'message': TEXTO_CRUDO, 'fbtrace_id': 'Atraza'}})
        if url.endswith('/posts') or url.endswith('/media'):
            return http(200, {'data': [{'id': '66667777888_123'}]})
        return http(200, {'data': [{'id': '1'}], 'id': '1'})

    def test_un_permiso_que_funciona_se_guarda_sin_secretos(self):
        resultado = vpm.validar('instagram_basic')
        self.assertEqual(resultado['resultado'], vpm.FUNCIONA)
        self.assertEqual(resultado['texto'], 'Meta respondió bien al leer el perfil de la cuenta de Instagram (@sol).')
        self.assertEqual(self.get.call_count, 1)
        url, = self.get.call_args[0]
        self.assertTrue(url.endswith('/17841400000'), url)
        guardado = self.filas[vpm.LLAVE]
        self.assertNotIn(TOKEN, guardado)
        self.assertEqual(json.loads(guardado)['instagram_basic']['resultado'], vpm.FUNCIONA)
        self.cuenta.assert_called_once_with('instagram')

    def test_error_de_meta_en_lenguaje_claro_con_codigo_y_subcodigo(self):
        self.error = {'code': 200, 'error_subcode': 2069}
        resultado = vpm.validar('pages_messaging')
        self.assertEqual(resultado['resultado'], vpm.ERROR)
        self.assertIn('Meta no dejó leer las conversaciones de Messenger de la página', resultado['texto'])
        self.assertIn('(código 200, subcódigo 2069)', resultado['texto'])
        self.assertIn('de un cliente', resultado['texto'])
        self.assertNotIn(TEXTO_CRUDO, json.dumps(self.filas))
        self.assertNotIn('Atraza', json.dumps(self.filas))
        self.error = {'code': 190, 'error_subcode': 460}
        self.assertIn('contraseña', vpm.validar('instagram_basic')['texto'])

    def test_sin_cuentas_para_probar_no_llama_a_meta(self):
        self.cuenta.side_effect = lambda tipo: None
        resultado = vpm.validar('pages_read_engagement')
        self.assertEqual(resultado['resultado'], vpm.NO_SE_PUDO)
        self.assertIn('no hay ninguna página de Facebook conectada', resultado['texto'])
        self.assertEqual(vpm.vista(resultado)['titulo'], 'No se pudo probar')
        self.get.assert_not_called()

    def test_lista_vacia_no_cuenta_como_prueba(self):
        original = self.graph
        self.get.side_effect = lambda url, *a, **k: http(200, {'data': []}) if url.endswith('/posts') else \
            original(url, *a, **k)
        resultado = vpm.validar('pages_read_user_content')
        self.assertEqual(resultado['resultado'], vpm.NO_SE_PUDO)
        self.assertIn('la página no tiene publicaciones', resultado['texto'])

    def test_validar_todos_los_permisos_nunca_escribe_en_meta(self):
        with mock.patch.object(em, 'evidencia_local', return_value={'avisos': {'whatsapp': None}}), \
                mock.patch.object(em, '_consulta', return_value=None):
            resultados = {nombre: vpm.validar(nombre) for nombre in pmeta.POR_NOMBRE}
        self.post.assert_not_called()
        self.request.assert_not_called()
        for llamada in self.get.call_args_list:
            self.assertNotIn('message', llamada.kwargs.get('params', {}))
        self.assertEqual(set(resultados), set(pmeta.POR_NOMBRE))
        for nombre in vpm.SOLO_ESCRIBIENDO_TEXTO:
            self.assertEqual(resultados[nombre]['resultado'], vpm.SOLO_ESCRIBIENDO)
            self.assertIn('no publica ni envía nada', resultados[nombre]['texto'])
            self.assertIn('cuenta de prueba', resultados[nombre]['texto'])
        self.assertEqual(resultados['ads_management']['resultado'], vpm.NO_SE_PRUEBA)
        probados = set(pmeta.POR_NOMBRE) - set(vpm.SOLO_ESCRIBIENDO_TEXTO) - set(vpm.NO_SE_PRUEBA_TEXTO)
        self.assertEqual(probados, set(vpm.PRUEBAS))
        self.assertTrue(all(resultados[n]['resultado'] == vpm.FUNCIONA for n in probados), resultados)
        self.assertNotIn(TOKEN, json.dumps(self.filas))

    def test_la_evidencia_de_lo_que_solo_se_prueba_escribiendo(self):
        momento = datetime(2026, 12, 3, 14, 5)
        with mock.patch.object(em, '_consulta', return_value=momento):
            texto = vpm.validar('pages_manage_posts')['texto']
        self.assertIn('MensajerIA vio la última publicación en una página de Facebook el 03/12/2026 a las 14:05.',
                      texto)
        self.get.assert_not_called()

    def test_un_permiso_que_no_esta_en_la_lista(self):
        with self.assertRaises(cx.ErrorDeValidacion):
            vpm.validar('publish_to_groups')
        self.get.assert_not_called()


class VistaValidarTest(base.SinBase):
    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(vpm, 'transaction', base.SIN_TRANSACCION))
        self.parchear(mock.patch.object(vpm, 'cuenta_para', side_effect=lambda tipo: CUENTAS[tipo]))
        self.parchear(mock.patch.object(vpm, 'freno', return_value=True))
        self.get.side_effect = lambda url, *a, **k: http(200, {'data': []})

    def test_valida_un_permiso_y_responde_sin_repintar(self):
        respuesta, cuerpo = self.responder({'action': 'validar_permiso_meta', 'red': 'meta',
                                            'permiso': 'whatsapp_business_management'})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.assertEqual((cuerpo['resultado'], cuerpo['titulo']), (vpm.FUNCIONA, 'Funciona'))
        self.assertNotIn('panel', cuerpo)
        self.assertRegex(cuerpo['fecha_texto'], r'^\d\d/\d\d/\d{4} a las \d\d:\d\d$')
        self.assertIn('validó el permiso whatsapp_business_management', self.log.call_args[0][0])
        self.assertNotIn(TOKEN, respuesta.content.decode())
        self.cupo.assert_called_with('conexiones:prueba:1:meta_validar', ttl=base.vista.VENTANA_PRUEBAS_SEG)

    def test_meta_se_consulta_fuera_de_la_transaccion(self):
        abierta, dentro = {'si': False}, []

        @contextmanager
        def atomic(*_a, **_k):
            abierta['si'] = True
            try:
                yield
            finally:
                abierta['si'] = False

        self.get.side_effect = lambda url, *a, **k: dentro.append(abierta['si']) or http(200, {'data': []})
        with mock.patch.object(base.vista, 'transaction', SimpleNamespace(atomic=atomic)), \
                mock.patch.object(vpm, 'transaction', SimpleNamespace(atomic=atomic)):
            respuesta, _cuerpo = self.responder({'action': 'validar_permiso_meta', 'red': 'meta',
                                                 'permiso': 'instagram_basic'})
        self.assertEqual((respuesta.status_code, dentro), (200, [False]))

    def test_permiso_desconocido_y_cupo(self):
        respuesta, _cuerpo = self.responder({'action': 'validar_permiso_meta', 'red': 'meta', 'permiso': 'x_y'})
        self.assertEqual(respuesta.status_code, 400)
        self.cupo.return_value = base.vista.VALIDAR_POR_VENTANA + 1
        respuesta, _cuerpo = self.responder({'action': 'validar_permiso_meta', 'red': 'meta',
                                             'permiso': 'instagram_basic'})
        self.assertEqual(respuesta.status_code, 429)
        self.get.assert_not_called()

    def test_quien_no_administra_la_plataforma_recibe_rechazo(self):
        for datos in ({'action': 'validar_permiso_meta', 'red': 'meta', 'permiso': 'instagram_basic'},
                      {'action': 'probar_credenciales', 'red': 'meta', 'bloque': 'principal'}):
            for extra in ({'usuario': base.UsuarioFalso(superusuario=False)}, {'perfil': perfiles.CLIENTE}):
                respuesta, cuerpo = self.responder(datos, **extra)
                self.assertEqual(respuesta.status_code, 403, (datos, extra))
                self.assertTrue(cuerpo['error'])
            sin_csrf = base.vista.conexiones_view(self.peticion('post', datos, ajax=True, sin_csrf=False))
            self.assertEqual(sin_csrf.status_code, 403)
        self.get.assert_not_called()
        self.assertEqual(self.filas, {})


class PantallaPermisosTest(SimpleTestCase):
    def pintar(self, app_id='1029384756102938', validaciones=None):
        catalogo = [{**p, 'estados': [], 'en_app': 'sin_aprobar', 'en_app_texto': 'Sin aprobar', 'falta': False,
                     'rechazado': [], 'sin_aprobar': True, 'pedir_acceso': False, 'reconectar_falta': [],
                     'funciones_texto': ', '.join(p['funciones'])} for p in pmeta.CATALOGO]
        pm = vpm.agregar({'catalogo': catalogo, 'consola': None, 'doc_revision': '', 'doc_niveles': '',
                          'doc_verificacion': ''},
                         {vpm.LLAVE: json.dumps(validaciones or {})}, app_id)
        return ''.join(render_to_string('seguridad/conexiones/_permiso_meta.html', {'permiso': p, 'pm': pm})
                       for p in pm['catalogo']), pm

    def test_cada_permiso_con_validar_ir_a_meta_y_copiar(self):
        html, pm = self.pintar(validaciones={'pages_messaging': {
            'resultado': vpm.ERROR, 'texto': 'Meta no dejó leer las conversaciones (código 10).',
            'fecha': '2026-12-05T10:30:00'}})
        self.assertEqual(pm['total_validables'], len(pmeta.CATALOGO))
        for permiso in pmeta.CATALOGO:
            self.assertIn(f'data-cx-validar="{permiso["nombre"]}"', html)
            self.assertIn(f'data-cx-copiar="{permiso["nombre"]}"', html)
            self.assertIn(f'id="cx-permiso-{permiso["nombre"]}"', html)
        self.assertIn('Validado el 05/12/2026 a las 10:30.', html)
        self.assertIn('cx-validar-resultado cx-validar-error', html)
        self.assertNotRegex(html, r'btn-outline|style=')

    def test_el_enlace_a_meta_lleva_el_id_de_la_app_y_ningun_secreto(self):
        html, pm = self.pintar()
        self.assertEqual(pm['url_meta'], 'https://developers.facebook.com/apps/1029384756102938/app-review/permissions/')
        enlaces = re.findall(r'<a [^>]*><i [^>]*></i>Ir a Meta', html)
        self.assertEqual(len(enlaces), len(pmeta.CATALOGO))
        for enlace in enlaces:
            self.assertIn('href="https://developers.facebook.com/apps/1029384756102938/app-review/permissions/"',
                          enlace)
            self.assertIn('target="_blank" rel="noopener noreferrer"', enlace)
        for secreto in (base.SECRETO_META, 'access_token', 'app_secret', '|'):
            self.assertNotIn(secreto, ' '.join(enlaces))
        sin_app, _pm = self.pintar(app_id='')
        self.assertNotIn('Ir a Meta', sin_app)
        self.assertEqual(vpm.url_meta('123|secreto'), '')

    def test_el_estado_muestra_todos_los_permisos_sin_resumir(self):
        from seguridad import test_estado_meta as tem
        sin_aprobar = em.PERMISOS['paginas']
        resultado = em.calcular(tem.filas(), tem.credenciales(), tem.prueba(),
                                tem.permisos(sin_aprobar=sin_aprobar), tem.local({'meta': 1}), tem.CONSOLAS)
        paginas = tem.capacidades(resultado)['paginas']
        self.assertEqual([e['codigo'] for e in paginas['evidencias'] if e['codigo']], list(sin_aprobar))
        html = render_to_string('seguridad/conexiones/_estado_meta.html', {
            'em': resultado, 'red': {'credenciales': {'completas': True}}, 'ruta': cx.URL_PANTALLA})
        self.assertNotIn('permisos más', html)
        self.assertIn('data-cx-sub="permisos" data-cx-permiso="pages_show_list"', html)
        self.assertIn('Validar los 6 permisos uno por uno', html)

    def test_reglas_de_plantillas_y_estaticos(self):
        for nombre in ('_permiso_meta.html', '_probar_bloque.html', '_estado_meta.html', '_red.html'):
            texto = (BASE / 'templates/seguridad/conexiones' / nombre).read_text(encoding='utf-8')
            self.assertNotRegex(texto, r'\{#|<!--|<style|style=|\|safe|btn-outline|\{% static')
        css = (BASE / 'static/css/seguridad/conexiones.css').read_text(encoding='utf-8')
        self.assertNotIn('/*', css)
        js = (BASE / 'static/js/seguridad/conexiones.js').read_text(encoding='utf-8')
        self.assertNotRegex(js, r'(^|\s)//|/\*')
        self.assertIn("action: 'validar_permiso_meta'", js)
        self.assertIn("action: 'probar_credenciales'", js)
        self.assertNotIn('innerHTML', js[js.index('function pintarResultado'):js.index('function modoMeta')])


class ProbarCredencialesTest(base.SinBase):
    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(pc, 'transaction', base.SIN_TRANSACCION))
        self.post = self.parchear(mock.patch('requests.post', side_effect=AssertionError('POST no esperado')))

    def cargar(self, red):
        valores = {'tiktok': {'client_key': 'awdemo7k2m9x4q1z8c', 'client_secret': encrypt_text(SECRETO_TIKTOK_DEV),
                              'business_app_id': '7300000000000000001',
                              'business_secret': encrypt_text(base.SECRETO_TIKTOK)},
                   'linkedin': {'client_id': '86abcdefgh1234', 'client_secret': encrypt_text(SECRETO_LINKEDIN)},
                   'youtube': {'client_id': '1234-abc.apps.googleusercontent.com',
                               'client_secret': encrypt_text(SECRETO_LINKEDIN)}}[red]
        self.filas.update({cx._clave(red, k): v for k, v in valores.items()})

    def probar(self, red, bloque):
        respuesta, cuerpo = self.responder({'action': 'probar_credenciales', 'red': red, 'bloque': bloque})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        for secreto in (base.SECRETO_META, base.SECRETO_TIKTOK, SECRETO_TIKTOK_DEV, SECRETO_LINKEDIN, TEXTO_CRUDO):
            self.assertNotIn(secreto, respuesta.content.decode())
            self.assertNotIn(secreto, json.dumps(self.filas.get(pc.llave(red), '')))
        self.assertEqual(json.loads(self.filas[pc.llave(red)])[bloque]['resultado'], cuerpo['resultado'])
        return cuerpo

    def test_meta_correcto_rechazado_y_sin_credenciales(self):
        self.get.side_effect = lambda url, *a, **k: http(200, {'data': []})
        cuerpo = self.probar('meta', 'principal')
        self.assertEqual((cuerpo['resultado'], cuerpo['titulo']), (pc.FUNCIONA, 'Funciona'))
        self.assertTrue(cuerpo['texto'].startswith('Meta aceptó el App ID y el App Secret guardados.'))
        self.assertIn('Webhook de WhatsApp', cuerpo['texto'])
        self.get.side_effect = lambda url, *a, **k: http(400, {'error': {'code': 190, 'message': TEXTO_CRUDO}})
        cuerpo = self.probar('meta', 'principal')
        self.assertEqual((cuerpo['resultado'], cuerpo['titulo']), (pc.FALLA, 'No funciona'))
        self.assertIn('error 190', cuerpo['texto'])
        self.get.reset_mock()
        self.meta = (self.fila_meta, '', '', 'pantalla')
        cuerpo = self.probar('meta', 'principal')
        self.assertEqual(cuerpo['resultado'], pc.FALLA)
        self.get.assert_not_called()

    def test_tiktok_for_developers(self):
        self.cargar('tiktok')
        self.post.side_effect = lambda url, **k: http(200, {'access_token': 'clt.nuevo', 'expires_in': 7200})
        cuerpo = self.probar('tiktok', 'principal')
        self.assertEqual(cuerpo['resultado'], pc.FUNCIONA)
        url, = self.post.call_args[0]
        self.assertEqual(url, 'https://open.tiktokapis.com/v2/oauth/token/')
        self.assertEqual(self.post.call_args.kwargs['data']['grant_type'], 'client_credentials')
        self.assertIs(self.post.call_args.kwargs['allow_redirects'], False)
        self.assertNotIn('clt.nuevo', json.dumps(self.filas))
        self.post.side_effect = lambda url, **k: http(401, {'error': 'invalid_client', 'error_description': TEXTO_CRUDO})
        self.assertEqual(self.probar('tiktok', 'principal')['resultado'], pc.FALLA)
        self.post.side_effect = lambda url, **k: http(500, {})
        self.assertEqual(self.probar('tiktok', 'principal')['resultado'], pc.SIN_COMPROBAR)

    def test_tiktok_api_for_business(self):
        self.cargar('tiktok')
        self.get.side_effect = lambda url, *a, **k: http(200, {'code': 0, 'data': {}})
        self.assertEqual(self.probar('tiktok', 'mensajeria')['resultado'], pc.FUNCIONA)
        self.get.side_effect = lambda url, *a, **k: http(200, {'code': 40001, 'message': TEXTO_CRUDO})
        cuerpo = self.probar('tiktok', 'mensajeria')
        self.assertEqual(cuerpo['resultado'], pc.FALLA)
        self.assertIn('código 40001', cuerpo['texto'])

    def test_tiktok_sin_credenciales_no_llama(self):
        self.assertEqual(self.probar('tiktok', 'principal')['resultado'], pc.FALLA)
        self.assertEqual(self.probar('tiktok', 'mensajeria')['resultado'], pc.FALLA)
        self.post.assert_not_called()
        self.get.assert_not_called()

    def test_linkedin_y_youtube(self):
        for red in ('linkedin', 'youtube'):
            self.assertEqual(self.probar(red, 'principal')['resultado'], pc.FALLA)
            self.post.assert_not_called()
            self.cargar(red)
            self.post.side_effect = lambda url, **k: http(400, {'error': 'invalid_grant'})
            cuerpo = self.probar(red, 'principal')
            self.assertEqual(cuerpo['resultado'], pc.FUNCIONA, cuerpo)
            self.assertEqual(self.post.call_args.kwargs['data']['code'], cx.CODIGO_INVENTADO)
            self.post.side_effect = lambda url, **k: http(401, {'error': 'invalid_client'})
            self.assertEqual(self.probar(red, 'principal')['resultado'], pc.FALLA)
            self.post.side_effect = lambda url, **k: http(400, {'error': 'otra_cosa'})
            cuerpo = self.probar(red, 'principal')
            self.assertEqual(cuerpo['resultado'], pc.SIN_COMPROBAR)
            self.assertIn('la clave secreta no se comprobó', cuerpo['texto'])
            self.post.reset_mock()
            self.post.side_effect = AssertionError('POST no esperado')

    def test_bloque_sin_prueba(self):
        respuesta, _cuerpo = self.responder({'action': 'probar_credenciales', 'red': 'youtube', 'bloque': 'proyecto'})
        self.assertEqual(respuesta.status_code, 400)
        respuesta, _cuerpo = self.responder({'action': 'probar_credenciales', 'red': 'otra', 'bloque': 'principal'})
        self.assertEqual(respuesta.status_code, 400)

    def test_la_pestana_muestra_el_boton_y_el_ultimo_resultado(self):
        self.cargar('tiktok')
        self.filas[pc.llave('tiktok')] = json.dumps({'principal': {
            'resultado': pc.FALLA, 'texto': 'TikTok no aceptó el Client key o el Client secret.',
            'fecha': '2026-12-05T09:15:00'}})
        self.parchear(mock.patch.object(cx, 'estado_baileys', return_value={}))
        base.vista.conexiones_view(self.peticion(datos={'red': 'tiktok'}))
        red = next(r for r in self.contexto()['redes'] if r['clave'] == 'tiktok')
        grupos = {g['clave']: g for g in red['credenciales']['grupos']}
        self.assertTrue(grupos['principal']['probable'] and grupos['mensajeria']['probable'])
        self.assertIsNone(grupos['mensajeria']['prueba'])
        html = render_to_string('seguridad/conexiones/_probar_bloque.html', {'grupo': grupos['principal'], 'red': red})
        self.assertIn('data-cx-probar-bloque="principal" data-cx-probar-red="tiktok"', html)
        self.assertIn('Probar estas credenciales', html)
        self.assertIn('<b data-cx-probar-titulo>No funciona:</b>', html)
        self.assertIn('Probado el 05/12/2026 a las 09:15.', html)
        self.assertIn('Guarda primero: se prueba lo guardado', html)
        youtube = next(r for r in self.contexto()['redes'] if r['clave'] == 'youtube')
        self.assertEqual([g['probable'] for g in youtube['credenciales']['grupos']], [True, False])

    def test_guardar_credenciales_borra_la_prueba_vieja(self):
        self.cargar('linkedin')
        self.filas[pc.llave('linkedin')] = json.dumps({'principal': {'resultado': pc.FUNCIONA, 'texto': 'x',
                                                                     'fecha': '2026-12-05T09:15:00'}})
        cx.guardar_credenciales('linkedin', {'client_id': '86otroid12345', 'client_secret': ''})
        self.assertEqual(self.filas[pc.llave('linkedin')], '')


class EntornoTikTokTest(base.SinBase):
    SANDBOX = 'sbawsandbox7k2m9x4'
    SECRETO_SANDBOX = 'sandboxSecretoDePrueba0000R4t'

    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(pc, 'transaction', base.SIN_TRANSACCION))
        self.post = self.parchear(mock.patch('requests.post', side_effect=AssertionError('POST no esperado')))
        self.filas.update({'conexion_tiktok_client_key': 'awdemo7k2m9x4q1z8c',
                           'conexion_tiktok_client_secret': encrypt_text(SECRETO_TIKTOK_DEV)})

    def cargar_sandbox(self):
        self.filas.update({'conexion_tiktok_sandbox_client_key': self.SANDBOX,
                           'conexion_tiktok_sandbox_client_secret': encrypt_text(self.SECRETO_SANDBOX)})

    def test_por_defecto_usa_produccion(self):
        from whatsapp import cuentas_oauth
        self.cargar_sandbox()
        self.assertEqual(cx.entorno_tiktok(self.filas), cx.TIKTOK_PRODUCCION)
        self.assertEqual(cuentas_oauth.credenciales('tiktok'),
                         {'client_id': 'awdemo7k2m9x4q1z8c', 'client_secret': SECRETO_TIKTOK_DEV,
                          'entorno': cx.TIKTOK_PRODUCCION})
        self.assertTrue(cx.red_disponible('tiktok'))

    def test_en_sandbox_el_oauth_usa_el_par_de_sandbox(self):
        from whatsapp import cuentas_oauth
        self.cargar_sandbox()
        self.filas['conexion_tiktok_entorno'] = 'sandbox'
        self.assertEqual(cuentas_oauth.credenciales('tiktok'),
                         {'client_id': self.SANDBOX, 'client_secret': self.SECRETO_SANDBOX,
                          'entorno': cx.TIKTOK_SANDBOX})
        del self.filas['conexion_tiktok_sandbox_client_secret']
        self.assertFalse(cx.red_disponible('tiktok'))
        with self.assertRaises(cuentas_oauth.ErrorRed):
            cuentas_oauth.credenciales('tiktok')

    def test_cambiar_de_entorno_desde_la_pantalla(self):
        respuesta, cuerpo = self.responder({'action': 'entorno_tiktok', 'red': 'tiktok', 'entorno': 'sandbox'})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('Sandbox', cuerpo['campos']['entorno'])
        self.assertNotIn('conexion_tiktok_entorno', self.filas)
        self.cargar_sandbox()
        respuesta, cuerpo = self.responder({'action': 'entorno_tiktok', 'red': 'tiktok', 'entorno': 'sandbox'})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.assertEqual(self.filas['conexion_tiktok_entorno'], 'sandbox')
        self.assertEqual(cuerpo['message'], 'Entorno de TikTok en uso: Sandbox.')
        self.assertIn('cambió el entorno de TikTok a Sandbox', self.log.call_args[0][0])
        self.assertIn('TikTok está en Sandbox.', cuerpo['panel'])
        self.assertIn('Si cambias a Producción, esto es lo que pasará:', cuerpo['panel'])
        for secreto in (self.SECRETO_SANDBOX, SECRETO_TIKTOK_DEV):
            self.assertNotIn(secreto, json.dumps(base.sin_panel(cuerpo), ensure_ascii=False))
            self.assertIn(f'value="{secreto}"', cuerpo['panel'])
        respuesta, _cuerpo = self.responder({'action': 'entorno_tiktok', 'red': 'tiktok', 'entorno': 'otro'})
        self.assertEqual(respuesta.status_code, 400)
        respuesta, _cuerpo = self.responder({'action': 'entorno_tiktok', 'red': 'meta', 'entorno': 'sandbox'})
        self.assertEqual(respuesta.status_code, 400)

    def test_quien_no_administra_no_cambia_el_entorno(self):
        self.cargar_sandbox()
        for extra in ({'usuario': base.UsuarioFalso(superusuario=False)}, {'perfil': perfiles.CLIENTE}):
            respuesta, _cuerpo = self.responder({'action': 'entorno_tiktok', 'red': 'tiktok', 'entorno': 'sandbox'},
                                                **extra)
            self.assertEqual(respuesta.status_code, 403)
        self.assertNotIn('conexion_tiktok_entorno', self.filas)

    def test_lo_que_pasara_y_el_aviso_antes_de_cambiar(self):
        self.cargar_sandbox()
        with mock.patch.object(cx, 'cuentas_tiktok_conectadas', return_value=3):
            contexto = cx.contexto_entorno_tiktok(self.filas)
        self.assertEqual((contexto['entorno'], contexto['otro']), (cx.TIKTOK_PRODUCCION, cx.TIKTOK_SANDBOX))
        texto = ' '.join(contexto['pasara'])
        self.assertIn('usará el Client key y el Client secret de Sandbox', texto)
        self.assertIn('Las 3 cuentas de TikTok conectadas ahora se conectaron con Producción: tendrán que volver a '
                      'conectarse.', texto)
        self.assertIn('Target users', texto)
        self.assertIn('no queda público', texto)
        red = {'clave': 'tiktok', 'tiktok_entorno': contexto}
        html = render_to_string('seguridad/conexiones/_entorno_tiktok.html', {'red': red, 'ruta': cx.URL_PANTALLA})
        self.assertIn('name="action" value="entorno_tiktok"', html)
        self.assertIn('name="entorno" value="sandbox"', html)
        self.assertIn('Cambiar a Sandbox', html)
        self.assertNotIn('TikTok está en Sandbox', render_to_string('seguridad/conexiones/_aviso_sandbox.html',
                                                                     {'red': red}))

    def test_guardar_solo_sandbox_cuando_el_entorno_es_sandbox(self):
        self.filas.pop('conexion_tiktok_client_key')
        self.filas.pop('conexion_tiktok_client_secret')
        with self.assertRaises(cx.ErrorDeValidacion):
            cx.guardar_credenciales('tiktok', {'sandbox_client_key': self.SANDBOX,
                                               'sandbox_client_secret': self.SECRETO_SANDBOX})
        self.filas['conexion_tiktok_entorno'] = 'sandbox'
        cambiados = cx.guardar_credenciales('tiktok', {'sandbox_client_key': self.SANDBOX,
                                                       'sandbox_client_secret': self.SECRETO_SANDBOX})
        self.assertEqual(cambiados, ['sandbox_client_key', 'sandbox_client_secret'])
        self.assertNotEqual(self.filas['conexion_tiktok_sandbox_client_secret'], self.SECRETO_SANDBOX)
        self.assertTrue(cx._credenciales_propias('tiktok', self.filas)['completas'])

    def test_probar_cada_juego_con_su_par(self):
        self.cargar_sandbox()
        enviados = []
        self.post.side_effect = lambda url, **k: enviados.append(k['data']['client_key']) or http(
            200, {'access_token': 'clt.x'})
        for bloque in ('principal', 'sandbox'):
            respuesta, cuerpo = self.responder({'action': 'probar_credenciales', 'red': 'tiktok', 'bloque': bloque})
            self.assertEqual((respuesta.status_code, cuerpo['resultado']), (200, pc.FUNCIONA))
            self.assertNotIn(self.SECRETO_SANDBOX, respuesta.content.decode())
        self.assertEqual(enviados, ['awdemo7k2m9x4q1z8c', self.SANDBOX])

