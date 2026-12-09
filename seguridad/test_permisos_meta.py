"""Pestaña "Permisos" de Meta en Conexiones de la plataforma: catálogo sacado del código, "Probar permisos" con
debug_token y /me/permissions (simulados) y "Dónde autorizar". Sin llamar a Meta:
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_permisos_meta
"""
import json
import re
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import SimpleTestCase, TestCase  # noqa: E402

from seguridad import conexiones as cx, permisos_meta as pmeta  # noqa: E402

BASE = Path(settings.BASE_DIR)
TOKENS = {'whatsapp': 'EAAWHATSAPPFICTICIO1', 'facebook': 'EAAPAGINAFICTICIA22', 'instagram': 'EAAINSTAFICTICIO333',
          'sistema': 'EAASISTEMAFICTICIO44'}
SECRETO = 'secreto-ficticio-de-app'
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def respuesta(cuerpo):
    return SimpleNamespace(status_code=200, json=lambda: cuerpo)


APP_PERMISOS = [{'permission': 'whatsapp_business_messaging', 'status': 'live'},
                {'permission': 'pages_manage_posts', 'status': 'unapproved'},
                {'permission': 'instagram_basic', 'status': 'live'}]


def graph_falso(concedidos, tipos=None, rechazados=None, app=None):
    """requests.get simulado: /{app-id}/permissions, debug_token por token y /me/permissions."""
    def llamar(url, params=None, **_k):
        params = params or {}
        if url.endswith('/123456789012345/permissions'):
            assert params['access_token'] == f'123456789012345|{SECRETO}'
            return respuesta({'data': APP_PERMISOS if app is None else app})
        if url.endswith('/debug_token'):
            token = params['input_token']
            tipo = next(t for t, v in TOKENS.items() if v == token)
            return respuesta({'data': {'is_valid': True, 'type': (tipos or {}).get(tipo, 'PAGE'),
                                       'scopes': concedidos.get(tipo, [])}})
        if url.endswith('/me/permissions'):
            token = params['access_token']
            tipo = next(t for t, v in TOKENS.items() if v == token)
            if (tipos or {}).get(tipo, 'PAGE') == 'PAGE':
                return respuesta({'error': {'code': 100, 'message': 'Tried accessing nonexisting field (permissions)'}})
            return respuesta({'data': [{'permission': p, 'status': 'declined'} for p in (rechazados or {}).get(tipo, [])]})
        raise AssertionError(url)
    return llamar


class CatalogoTest(SimpleTestCase):
    def test_el_catalogo_sale_del_codigo_y_pide_acceso_avanzado(self):
        nombres = [p['nombre'] for p in pmeta.CATALOGO]
        self.assertEqual(len(nombres), len(set(nombres)))
        for permiso in pmeta.CATALOGO:
            self.assertEqual(permiso['nivel'], 'Avanzado')
            self.assertTrue(permiso['uso'].endswith('.') and permiso['funciones'], permiso['nombre'])
            usos = subprocess.run(
                ['grep', '-rl', '--include=*.py', '--include=listado.html', '--exclude=permisos_meta.py',
                 '--exclude=test_*.py', permiso['nombre'],
                 str(BASE / 'meta'), str(BASE / 'whatsapp'), str(BASE / 'facebook'), str(BASE / 'instagram'),
                 str(BASE / 'seguridad')], capture_output=True, text=True).stdout
            self.assertTrue(usos.strip(), f"{permiso['nombre']} no aparece en el código")
        self.assertTrue({'instagram_content_publish', 'pages_manage_posts', 'whatsapp_business_messaging',
                         'business_management', 'ads_read'} <= set(nombres))

    def test_las_urls_de_documentacion_viven_en_conexiones(self):
        fuente = (BASE / 'seguridad/permisos_meta.py').read_text()
        codigo = fuente.split('"""', 2)[2]
        self.assertNotIn('https://', codigo)
        for llave in (('meta', 'permiso', 'app_review'), ('meta', 'permiso', 'niveles')):
            self.assertTrue(cx.DOCUMENTACION[llave]['doc_url'].startswith('https://developers.facebook.com/docs/'))
            self.assertTrue(3 <= len(cx.DOCUMENTACION[llave]['pasos']) <= 6)

    def test_freno_de_15_segundos(self):
        cache.clear()
        self.assertTrue(pmeta.freno())
        self.assertFalse(pmeta.freno())
        self.assertEqual(pmeta.FRENO_SEG, 15)

    def test_inspeccion_con_debug_token_y_me_permissions(self):
        cuerpo_debug = {'data': {'is_valid': True, 'type': 'USER', 'scopes': ['pages_show_list']}}
        cuerpo_permisos = {'data': [{'permission': 'pages_messaging', 'status': 'declined'},
                                    {'permission': 'pages_read_engagement', 'status': 'granted'}]}
        with mock.patch('requests.get', side_effect=[respuesta(cuerpo_debug), respuesta(cuerpo_permisos)]) as get:
            concedidos, rechazados, motivo = pmeta._inspeccionar(TOKENS['facebook'], f'123|{SECRETO}')
        self.assertEqual((concedidos, rechazados, motivo),
                         ({'pages_show_list', 'pages_read_engagement'}, {'pages_messaging'}, ''))
        self.assertTrue(get.call_args_list[0][0][0].endswith('/debug_token'))
        with mock.patch('requests.get', return_value=respuesta({'data': {'is_valid': False}})):
            self.assertEqual(pmeta._inspeccionar(TOKENS['facebook'], 'x'), (None, None, pmeta.TOKEN_INVALIDO))
        import requests
        with mock.patch('requests.get', side_effect=requests.ConnectionError(f'url?input_token={TOKENS["facebook"]}')):
            self.assertEqual(pmeta._inspeccionar(TOKENS['facebook'], 'x'), (None, None, pmeta.SIN_RESPUESTA))
        pagina = [respuesta({'data': {'is_valid': True, 'scopes': ['pages_messaging'],
                                      'granular_scopes': [{'scope': 'pages_show_list', 'target_ids': ['1']}]}}),
                  respuesta({'error': {'code': 100}})]
        with mock.patch('requests.get', side_effect=pagina):
            self.assertEqual(pmeta._inspeccionar(TOKENS['facebook'], 'x'),
                             ({'pages_messaging', 'pages_show_list'}, set(), ''))

    def test_estado_de_revision_en_la_app(self):
        cuerpo = {'data': [{'permission': 'instagram_basic', 'status': 'live'},
                           {'permission': 'pages_manage_posts', 'status': 'unapproved'}]}
        with mock.patch('requests.get', return_value=respuesta(cuerpo)) as get:
            estados, motivo = pmeta._permisos_de_la_app('123', '123|x')
        self.assertTrue(get.call_args[0][0].endswith('/123/permissions'))
        self.assertEqual((estados['instagram_basic'], estados['pages_manage_posts'], estados['pages_messaging'], motivo),
                         (pmeta.APROBADO, pmeta.SIN_APROBAR, pmeta.SIN_APROBAR, ''))
        import requests
        with mock.patch('requests.get', side_effect=requests.ConnectionError('url?access_token=123|x')):
            self.assertEqual(pmeta._permisos_de_la_app('123', '123|x'), ({}, pmeta.SIN_RESPUESTA))


class ProbarTest(TestCase):
    def setUp(self):
        from core import crypto
        cache.clear()
        original = getattr(settings._wrapped, 'SECRET_KEY', '')
        settings.SECRET_KEY = original or 'clave-ficticia-de-pruebas'
        crypto._FERNET = None

        def restaurar():
            settings.SECRET_KEY = original
            crypto._FERNET = None
        self.addCleanup(restaurar)
        self.guardado = {}
        fila = SimpleNamespace(app_id='123456789012345', app_secret=SECRETO, system_user_token=TOKENS['sistema'],
                               config_id='', business_id='', system_user_id='', es_tech_provider=False,
                               fecha_modificacion=datetime.now() - timedelta(days=3), fecha_registro=datetime.now())
        for objetivo in (mock.patch.object(cx, '_meta_actual', return_value=(fila, fila.app_id, SECRETO, 'pantalla')),
                         mock.patch.object(cx, '_guardar_fila',
                                           side_effect=lambda c, v, e: self.guardado.update({c: v}))):
            objetivo.start()
            self.addCleanup(objetivo.stop)

    def cuentas(self):
        from whatsapp.models import ConfigInstagram, ConfigMessenger, ConfigMeta, SesionWhatsApp
        wa = SesionWhatsApp.objects.create(nombre='Tienda Demo', session_id='wa-demo', proveedor='meta',
                                           estado='conectado', activo=True)
        ConfigMeta.objects.create(sesion=wa, access_token=TOKENS['whatsapp'], phone_number_id='1', waba_id='2',
                                  display_phone_number='+593 99 000 0000')
        fb = SesionWhatsApp.objects.create(nombre='Página Demo', session_id='fb-demo', proveedor='messenger',
                                           estado='conectado', activo=True)
        ConfigMessenger.objects.create(sesion=fb, page_id='101', page_name='Café Demo', access_token=TOKENS['facebook'],
                                       webhook_verify_token='v')
        ig = SesionWhatsApp.objects.create(nombre='IG Demo', session_id='ig-demo', proveedor='instagram',
                                           estado='conectado', activo=True)
        ConfigInstagram.objects.create(sesion=ig, ig_user_id='1784', page_id='101', username='cafedemo',
                                       access_token=TOKENS['instagram'], webhook_verify_token='v')

    def test_prueba_por_cuenta_sin_tokens_y_con_rechazados(self):
        self.cuentas()
        concedidos = {'whatsapp': ['whatsapp_business_messaging'],
                      'facebook': ['pages_show_list', 'pages_messaging', 'pages_read_engagement', 'pages_manage_posts'],
                      'instagram': ['instagram_basic', 'instagram_manage_comments'],
                      'sistema': ['business_management', 'whatsapp_business_management', 'whatsapp_business_messaging']}
        with mock.patch('requests.get', side_effect=graph_falso(concedidos, {'sistema': 'SYSTEM_USER'},
                                                                {'sistema': ['ads_read']})):
            resultado = pmeta.probar_permisos()
        guardado = self.guardado[pmeta.LLAVE]
        for token in list(TOKENS.values()) + [SECRETO]:
            self.assertNotIn(token, guardado)
        por_tipo = {c['tipo']: c for c in resultado['cuentas']}
        self.assertEqual(set(por_tipo), {'whatsapp', 'facebook', 'instagram', 'sistema'})
        self.assertEqual(por_tipo['facebook']['nombre'], 'Café Demo')
        self.assertEqual(por_tipo['instagram']['nombre'], '@cafedemo')
        self.assertEqual(por_tipo['whatsapp']['permisos']['whatsapp_business_management'], pmeta.FALTA)
        self.assertEqual(por_tipo['whatsapp']['permisos']['ads_read'], pmeta.NO_APLICA)
        self.assertEqual(por_tipo['instagram']['permisos']['instagram_content_publish'], pmeta.FALTA)
        self.assertEqual(por_tipo['facebook']['permisos']['instagram_basic'], pmeta.NO_APLICA)
        self.assertEqual(por_tipo['sistema']['permisos']['business_management'], pmeta.CONCEDIDO)
        contexto = pmeta.contexto(self.guardado, '123456789012345')
        filas = {p['nombre']: p for p in contexto['catalogo']}
        self.assertTrue(filas['instagram_content_publish']['falta'])
        self.assertEqual([e['estado_texto'] for e in filas['business_management']['estados']], ['Concedido'])
        self.assertEqual(contexto['consola']['url'], 'https://developers.facebook.com/apps/123456789012345/')
        self.assertEqual(filas['whatsapp_business_messaging']['en_app_texto'], 'Aprobado por Meta')
        self.assertEqual(filas['pages_manage_posts']['en_app_texto'], 'Sin aprobar')
        self.assertEqual(filas['instagram_manage_messages']['en_app_texto'], 'Sin aprobar')
        self.assertFalse(filas['instagram_basic']['pedir_acceso'])
        self.assertTrue(filas['instagram_content_publish']['pedir_acceso'])
        self.assertEqual([e['cuenta'] for e in filas['whatsapp_business_management']['reconectar_falta']], [])
        aprobada = dict(self.guardado)
        datos = json.loads(aprobada[pmeta.LLAVE])
        datos['app']['instagram_content_publish'] = pmeta.APROBADO
        aprobada[pmeta.LLAVE] = json.dumps(datos)
        fila = next(p for p in pmeta.contexto(aprobada, '123')['catalogo'] if p['nombre'] == 'instagram_content_publish')
        self.assertEqual((fila['pedir_acceso'], [e['cuenta'] for e in fila['reconectar_falta']]), (False, ['@cafedemo']))
        self.assertGreater(contexto['pendientes'], 0)

    def test_rechazado_por_el_usuario_lleva_a_reconectar(self):
        self.cuentas()
        with mock.patch('requests.get', side_effect=graph_falso({'facebook': ['pages_show_list']},
                                                                {'facebook': 'USER'},
                                                                {'facebook': ['pages_manage_posts']})):
            pmeta.probar_permisos()
        contexto = pmeta.contexto(self.guardado, '123456789012345')
        fila = next(p for p in contexto['catalogo'] if p['nombre'] == 'pages_manage_posts')
        self.assertEqual(fila['rechazado'][0]['estado_texto'], 'Rechazado por el usuario')
        self.assertEqual(fila['rechazado'][0]['reconectar'], '/whatsapp/sesiones/facebook/')

    def test_sin_cuentas_ni_usuario_del_sistema_igual_lee_la_app(self):
        cx._meta_actual.return_value = (None, '123456789012345', SECRETO, 'pantalla')
        with mock.patch('requests.get', side_effect=graph_falso({})):
            resultado = pmeta.probar_permisos()
        self.assertEqual((resultado['cuentas'], resultado['motivo']), ([], pmeta.SIN_CUENTAS))
        self.assertEqual(resultado['app']['whatsapp_business_messaging'], pmeta.APROBADO)
        self.assertIn('sí se lee con el App Token', pmeta.SIN_CUENTAS)
        self.assertNotIn('no se puede leer por la API', pmeta.SIN_CUENTAS)
        contexto = pmeta.contexto(self.guardado, '123456789012345')
        fila = next(p for p in contexto['catalogo'] if p['nombre'] == 'pages_manage_posts')
        self.assertEqual((fila['en_app_texto'], fila['pedir_acceso']), ('Sin aprobar', True))

    def test_sin_pendientes_no_pinta_una_lista_vacia(self):
        self.cuentas()
        obligatorios = [p['nombre'] for p in pmeta.CATALOGO if not p['opcional']]
        app = [{'permission': p, 'status': 'live'} for p in obligatorios]
        concedidos = {t: obligatorios for t in ('whatsapp', 'sistema', 'facebook', 'instagram')}
        with mock.patch('requests.get', side_effect=graph_falso(concedidos, app=app)):
            pmeta.probar_permisos()
        red = cx._red('meta', self.guardado, cx._meta_actual(), 'https://ejemplo.invalid', completa=True)
        self.assertEqual(red['permisos']['por_revisar'], [])
        html = render_to_string('seguridad/conexiones/_red.html', {'red': red, 'redes': [red], 'activa': 'meta'})
        self.assertNotRegex(html, r'<ul class="list-group list-group-flush cx-permisos">\s*</ul>')
        self.assertIn('Concedidos y aprobados por Meta (', html)
        self.assertIn('Permisos opcionales (', html)

    def test_sin_app_no_se_puede_comprobar(self):
        self.cuentas()
        cx._meta_actual.return_value = (None, '', '', 'servidor')
        with mock.patch('requests.get', side_effect=AssertionError('no llama a Meta')):
            self.assertEqual(pmeta.probar_permisos()['motivo'], pmeta.SIN_APP)

    def test_meta_no_responde_da_no_se_pudo_comprobar(self):
        self.cuentas()
        import requests
        with mock.patch('requests.get', side_effect=requests.Timeout('lento')):
            resultado = pmeta.probar_permisos()
        estados = {e for c in resultado['cuentas'] for e in c['permisos'].values()}
        self.assertEqual(estados - {pmeta.NO_APLICA}, {pmeta.SIN_COMPROBAR})

    def test_pestana_en_meta_con_dar_permisos_y_donde_autorizar(self):
        self.cuentas()
        app = APP_PERMISOS + [{'permission': 'pages_messaging', 'status': 'live'}]
        with mock.patch('requests.get', side_effect=graph_falso({'facebook': ['pages_show_list', 'pages_messaging']},
                                                                app=app)):
            pmeta.probar_permisos()
        fila, _a, _s, _o = cx._meta_actual()
        red = cx._red('meta', self.guardado, cx._meta_actual(), 'https://ejemplo.invalid', completa=True)
        self.assertIn(('permisos', 'Permisos'), red['subpestanas'])
        html = render_to_string('seguridad/conexiones/_red.html', {'red': red, 'redes': [red], 'activa': 'meta'})
        for texto in ('Probar permisos', 'Dónde autorizar', 'cx-chip cx-chip-falta', 'cx-chip cx-chip-concedido',
                      'Falta · Café Demo', 'Acceso avanzado', 'Lo usan: Planificador',
                      'En la app: Aprobado por Meta', 'cx-chip cx-chip-app-sin_aprobar',
                      'sin grabación, Meta no aprueba el permiso', 'Guía de App Review (documentación oficial)',
                      'href="https://developers.facebook.com/apps/123456789012345/"'):
            self.assertIn(texto, html, texto)
        self.assertNotRegex(html, r'btn-outline|00cdff|bg-info')
        self.assertIn('<button type="submit" class="btn btn-primary"><i class="fa fa-key me-1"', html)
        self.assertIn('<i class="fa fa-arrows-rotate me-1" aria-hidden="true"></i><span data-cx-rotulo>Comprobar todo ahora', html)
        self.assertIn('Concedidos y aprobados por Meta (', html)
        contexto = red['permisos']
        self.assertTrue(contexto['listos'] and contexto['por_revisar'])
        self.assertTrue(all(p['en_app'] == pmeta.APROBADO for p in contexto['listos']))
        self.assertFalse(any(p['listo'] for p in contexto['por_revisar']))
        self.assertFalse(any(p['opcional'] for p in contexto['por_revisar']))
        self.assertTrue(contexto['opcionales'] and all(p['opcional'] and not p['listo'] for p in contexto['opcionales']))
        self.assertEqual(len(contexto['listos']) + len(contexto['por_revisar']) + len(contexto['opcionales']),
                         len(contexto['catalogo']))
        self.assertIn(f'<summary>Permisos opcionales ({len(contexto["opcionales"])})</summary>', html)
        plegados = html.split('cx-permisos-opcionales', 1)[1].split('cx-permisos-listos', 1)[0]
        for permiso in contexto['opcionales']:
            self.assertIn(f'<code class="cx-permiso-nombre">{permiso["nombre"]}</code>', plegados)
        visibles = html.split('cx-permisos-opcionales', 1)[0]
        for permiso in contexto['opcionales']:
            self.assertNotIn(f'<code class="cx-permiso-nombre">{permiso["nombre"]}</code>', visibles)
        self.assertLess(html.index('pages_manage_posts'), html.index('Concedidos y aprobados por Meta ('))
        for tipo, token in TOKENS.items():
            if tipo == 'sistema':
                fuera = re.sub(r'value="[^"]*"|<code class="cx-valor">[^<]*</code>|data-cx-copiar="[^"]*"', '', html)
                self.assertNotIn(token, fuera)
            else:
                self.assertNotIn(token, html)
        otra = cx._red('linkedin', {}, cx._meta_actual(), 'https://ejemplo.invalid', completa=True)
        self.assertIsNone(otra['permisos'])
        self.assertEqual([p['corto'] for p in otra['permisos_red']['permisos']],
                         ['rw_organization_admin', 'r_organization_social', 'w_organization_social'])

    def test_chequeos_de_django(self):
        from django.core.checks import run_checks
        from django.core.management.base import SystemCheckError
        errores = [m for m in run_checks() if m.is_serious()]
        if errores:
            raise SystemCheckError(errores)
