"""Ventana con el resultado de "Probar permisos" en Conexiones de la plataforma (pestaña Meta > Permisos).

Sin base de datos ni red (la base `SinBase` de seguridad.test_conexiones): las cuentas probadas y las respuestas de Meta
son simuladas. Desde una copia del árbol:
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_modal_permisos
"""
import re
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.core.cache import cache

from seguridad import permisos_meta as pmeta
from seguridad.test_conexiones import SECRETO_META, SinBase

BASE_DIR = Path(settings.BASE_DIR)
TOKEN_FB = 'EAAPAGINAFICTICIAMODAL01'
TOKEN_IG = 'EAAINSTAFICTICIAMODAL02'
APP_LIVE = ('pages_show_list', 'pages_messaging', 'instagram_basic', 'instagram_manage_comments')
CUENTAS = [
    {'tipo': 'facebook', 'nombre': 'Café Demo', 'propia': True, 'token': TOKEN_FB, 'publicitaria': False},
    {'tipo': 'instagram', 'nombre': '@tienda_cliente', 'propia': False, 'token': TOKEN_IG, 'publicitaria': False},
]


def _http(cuerpo):
    return SimpleNamespace(status_code=200, json=lambda: cuerpo)


def graph(url, params=None, **_k):
    params = params or {}
    if url.endswith('/1029384756102938/permissions'):
        return _http({'data': [{'permission': p, 'status': 'live'} for p in APP_LIVE]
                      + [{'permission': 'pages_manage_posts', 'status': 'unapproved'}]})
    if url.endswith('/debug_token'):
        concedidos = {TOKEN_FB: ['pages_show_list', 'pages_messaging'], TOKEN_IG: ['instagram_basic']}
        return _http({'data': {'is_valid': True, 'scopes': concedidos[params['input_token']]}})
    if url.endswith('/me/permissions'):
        if params['access_token'] == TOKEN_FB:
            return _http({'data': [{'permission': 'pages_manage_posts', 'status': 'declined'}]})
        return _http({'error': {'code': 100}})
    raise AssertionError('llamada no esperada')


class ModalPermisosTest(SinBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.get.side_effect = graph
        self.parchear(mock.patch.object(pmeta, 'cuentas_a_probar', side_effect=lambda *_: [dict(c) for c in CUENTAS]))

    def probar(self):
        respuesta, cuerpo = self.responder({'action': 'probar_permisos', 'red': 'meta'})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        return cuerpo

    def test_resumen_pendientes_y_botones(self):
        cuerpo = self.probar()
        html = cuerpo['modal']
        requeridos = sum(1 for p in pmeta.CATALOGO if not p['opcional'])
        self.assertEqual(requeridos, 14)
        self.assertIn('Aprobados por Meta para la app: <b>4 de 14</b> permisos necesarios', html)
        self.assertIn('Sin aprobar: <b>10</b>', html)
        self.assertIn('Cuentas probadas: <b>2</b>', html)
        self.assertIn('<li><b>Café Demo</b> (Página de Facebook)</li>', html)
        self.assertIn('<li><b>@tienda_cliente</b> (Cuenta de Instagram, de un cliente)</li>', html)
        self.assertRegex(html, r'Quedan \d+ permisos por resolver')
        self.assertIn(pmeta.POR_NOMBRE['pages_manage_posts']['uso'], html)
        self.assertIn(pmeta.POR_NOMBRE['instagram_manage_comments']['uso'], html)
        self.assertIn('Pide el Acceso avanzado en App Review &gt; Permissions and Features.', html)
        self.assertIn('Meta ya lo aprobó, pero @tienda_cliente no lo tiene: '
                      '<a href="/whatsapp/sesiones/instagram/">reconecta la cuenta</a> y acepta el permiso.', html)
        self.assertIn('Café Demo no lo aceptó al conectar: <a href="/whatsapp/sesiones/facebook/">reconecta la cuenta</a> '
                      'y acéptalo.', html)
        bloque = html.split('<code class="cx-permiso-nombre">pages_messaging</code>')
        self.assertEqual(len(bloque), 1, 'un permiso listo no sale como pendiente')
        self.assertIn('<button type="button" class="btn btn-secondary" data-cx-ver-permisos>Ver detalle</button>', html)
        self.assertIn('<a class="btn btn-primary" href="https://developers.facebook.com/apps/1029384756102938/" '
                      'target="_blank" rel="noopener noreferrer">', html)
        self.assertIn('Abrir App Review en Meta', html)
        self.assertNotRegex(html, r'btn-outline|00cdff|bg-info|btn-info|<style|<!--|\{#')
        for secreto in (TOKEN_FB, TOKEN_IG, SECRETO_META, '1029384756102938|'):
            self.assertNotIn(secreto, html)
        for secreto in (TOKEN_FB, TOKEN_IG, '1029384756102938|'):
            self.assertNotIn(secreto, cuerpo['panel'])
        self.assertIn('data-cx-resultado', cuerpo['panel'])

    def test_motivo_se_muestra_en_lugar_del_resumen(self):
        self.meta = (None, '', '', 'servidor')
        html = self.probar()['modal']
        self.assertIn(pmeta.SIN_APP, html)
        self.assertEqual(html.count(pmeta.SIN_APP), 1)
        self.assertIn('role="alert"', html)
        self.assertNotIn('Aprobados por Meta para la app', html)
        self.assertNotIn('Permisos pendientes y qué hacer', html)
        self.assertIn('<a class="btn btn-primary" href="https://developers.facebook.com/apps/" target="_blank"', html)
        self.assertIn('Ver detalle', html)

    def test_app_motivo_sigue_mostrando_las_cuentas(self):
        def sin_app(url, params=None, **_k):
            if url.endswith('/1029384756102938/permissions'):
                return _http({'error': {'code': 1}})
            return graph(url, params)
        self.get.side_effect = sin_app
        cuentas = CUENTAS + [{'tipo': 'facebook', 'nombre': 'Tienda Luna', 'propia': False, 'token': '',
                              'publicitaria': False}]
        pmeta.cuentas_a_probar.side_effect = lambda *_: [dict(c) for c in cuentas]
        html = self.probar()['modal']
        self.assertIn('No se pudo leer el estado de los permisos en la app', html)
        self.assertEqual(html.count(pmeta.SIN_RESPUESTA), 1)
        self.assertNotIn('No se pudo completar la prueba', html)
        self.assertIn('Cuentas probadas: <b>3</b>', html)
        self.assertIn('<li><b>Café Demo</b> (Página de Facebook)</li>', html)
        self.assertIn('<li><b>@tienda_cliente</b> (Cuenta de Instagram, de un cliente)</li>', html)
        self.assertIn(f'<li><b>Tienda Luna</b> (Página de Facebook, de un cliente): {pmeta.SIN_TOKEN}</li>', html)
        self.assertIn('cx-funciona-sin_comprobar', html)
        self.assertNotIn('Aprobados por Meta para la app', html)
        self.assertNotIn('por resolver', html)
        self.assertNotIn('Permisos pendientes y qué hacer', html)
        self.assertLess(html.index('No se pudo leer el estado'), html.index('Cuentas probadas'))

    def test_sin_cuentas_muestra_el_motivo_y_lo_que_falta_en_la_app(self):
        pmeta.cuentas_a_probar.side_effect = lambda *_: []
        html = self.probar()['modal']
        self.assertIn('No se pudo completar la prueba', html)
        self.assertIn('No hay cuentas de Facebook, Instagram o WhatsApp API conectadas', html)
        self.assertNotIn('Aprobados por Meta para la app', html)
        self.assertIn('Permisos pendientes y qué hacer', html)
        self.assertIn('Pide el Acceso avanzado', html)
        self.assertIn('Ninguna cuenta conectada lo usa todavía', html)

    def test_sin_pendientes_dice_que_esta_todo_listo(self):
        requeridos = [p['nombre'] for p in pmeta.CATALOGO if not p['opcional']]

        def todo(url, params=None, **_k):
            if url.endswith('/permissions') and 'access_token' in (params or {}) and '|' in params['access_token']:
                return _http({'data': [{'permission': p, 'status': 'live'} for p in requeridos]})
            if url.endswith('/debug_token'):
                return _http({'data': {'is_valid': True, 'scopes': requeridos}})
            return _http({'data': []})
        self.get.side_effect = todo
        pmeta.cuentas_a_probar.side_effect = lambda *_: [
            {'tipo': t, 'nombre': f'Cuenta {t}', 'propia': True, 'token': f'EAAFICTICIO{t}', 'publicitaria': False}
            for t in ('whatsapp', 'facebook', 'instagram', 'sistema')]
        html = self.probar()['modal']
        self.assertIn('Todos los permisos necesarios están listos', html)
        self.assertIn('Aprobados por Meta para la app: <b>14 de 14</b>', html)
        self.assertIn('Sin aprobar: <b>0</b>', html)
        self.assertNotIn('Permisos pendientes y qué hacer', html)

    def test_cuenta_con_motivo_y_permiso_sin_comprobar(self):
        cuentas = CUENTAS + [{'tipo': 'facebook', 'nombre': 'Tienda Luna', 'propia': False, 'token': '',
                              'publicitaria': False}]
        pmeta.cuentas_a_probar.side_effect = lambda *_: [dict(c) for c in cuentas]
        html = self.probar()['modal']
        self.assertIn(f'<li><b>Tienda Luna</b> (Página de Facebook, de un cliente): {pmeta.SIN_TOKEN}</li>', html)
        self.assertNotIn('..', html)
        self.assertIn('No se pudo comprobar en Tienda Luna: revisa su aviso, '
                      '<a href="/whatsapp/sesiones/facebook/">reconecta la cuenta</a> si hace falta y vuelve a probar.', html)

    def test_errores_y_429_siguen_sin_ventana(self):
        self.probar()
        respuesta, cuerpo = self.responder({'action': 'probar_permisos', 'red': 'meta'})
        self.assertEqual(respuesta.status_code, 429)
        self.assertNotIn('modal', cuerpo)
        cache.clear()
        respuesta, cuerpo = self.responder({'action': 'probar_permisos', 'red': 'tiktok'})
        self.assertEqual(respuesta.status_code, 400)
        self.assertNotIn('modal', cuerpo)

    def test_otras_acciones_no_traen_ventana(self):
        self.get.side_effect = lambda *a, **k: _http({'data': []})
        respuesta, cuerpo = self.responder({'action': 'probar', 'red': 'meta'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn('modal', cuerpo)


class EstaticosModalTest(SinBase):
    def test_panel_carga_la_ventana_y_el_js_nuevo(self):
        panel = (BASE_DIR / 'templates/seguridad/conexiones/panel.html').read_text(encoding='utf-8')
        self.assertIn('id="cx-modal-permisos"', panel)
        self.assertIn('/static/js/seguridad/conexiones.js?v2.5"', panel)
        js = (BASE_DIR / 'static/js/seguridad/conexiones.js').read_text(encoding='utf-8')
        self.assertIn("typeof respuesta.modal === 'string'", js)
        self.assertIn('bootstrap.Modal', js)
        self.assertIn('data-cx-ver-permisos', js)
        self.assertIn("querySelector('[data-cx-resultado] ~ .cx-permisos') || panel.querySelector('[data-cx-resultado]')", js)
        self.assertIn("destino.removeAttribute('tabindex')", js)
        css = (BASE_DIR / 'static/css/seguridad/conexiones.css').read_text(encoding='utf-8')
        self.assertRegex(css, r'#cx \.cx-modal-pie \{\s+display: grid;')
        self.assertRegex(css, r'#cx \.cx-modal-pie > \.btn \{[^}]*width: 100%;[^}]*min-height: var\(--fc-tactil\);')
        self.assertIn('/static/css/seguridad/conexiones.css?v2.5"', panel)
        sin_urls = re.sub(r'https?://\S+', '', js)
        self.assertNotRegex(sin_urls, r'(^|\s)//|/\*')
        plantilla = (BASE_DIR / 'templates/seguridad/conexiones/_modal_permisos.html').read_text(encoding='utf-8')
        self.assertNotRegex(plantilla, r'<!--|\{#|<style|style=|btn-outline')
        self.assertIn('<div class="modal-footer py-2 cx-modal-pie">', plantilla)
