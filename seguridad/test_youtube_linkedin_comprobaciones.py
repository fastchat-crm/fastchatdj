"""Pruebas de las comprobaciones de YouTube y LinkedIn en Conexiones de la plataforma (lote
youtube_linkedin_comprobaciones).

Llaman a la vista real (`view_conexiones.conexiones_view`, acciones `probar`, `comprobar_paso`, `marcar_paso` y
`guardar_tramite`) con la base cortada, las filas `conexion_*` en memoria (`test_conexiones.SinBase`), la red simulada
(`requests.post`, `requests.get` y `requests.request` parcheados: nunca se llama a Google ni a LinkedIn) y Redis falso
(`estado_compartido._conexion` devuelve un Redis en memoria y `redis.Redis.execute_command` está prohibido). Desde la
raíz del árbol:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_youtube_linkedin_comprobaciones
"""
import json
import os
import tempfile
from datetime import date, timedelta
from types import SimpleNamespace
from unittest import mock

import redis
import requests
from django.core.cache import cache
from django.template.loader import render_to_string
from django.test import override_settings
from django.utils import timezone

from core.crypto import encrypt_text
from seguridad import comprobar_pasos as cp
from seguridad import conexiones as cx
from seguridad import view_conexiones as vista
from seguridad.test_conexiones import BASE, RUTA, SIN_TRANSACCION, SinBase, UsuarioFalso, respuesta_http, sin_panel
from whatsapp import cuentas_oauth as co
from youtube import cuota

SECRETO_GOOGLE = 'GOCSPX-secretoDePruebaGoogle00'
SECRETO_LINKEDIN = 'WPL_AP1.secretoDePruebaLinkedIn0'
TOKEN_CUENTA = 'ya29.tokenDeLaCuentaDePrueba000000'
TOKEN_NUEVO = 'ya29.tokenRenovadoDePrueba0000000'
REFRESH = '1//refreshDePrueba000000000000'
URL_TOKEN_GOOGLE = 'https://oauth2.googleapis.com/token'
URL_CANALES = 'https://www.googleapis.com/youtube/v3/channels'
URL_ACLS = 'https://api.linkedin.com/rest/organizationAcls'
URL_ORGANIZACIONES = 'https://api.linkedin.com/rest/organizations'
PERMISO_YOUTUBE = 'https://www.googleapis.com/auth/youtube.force-ssl'
PERMISOS_LINKEDIN = 'rw_organization_admin r_organization_social w_organization_social'
CON = 'Se probó con la cuenta «Cuenta Demo» de la administración.'
SECRETOS = (SECRETO_GOOGLE, SECRETO_LINKEDIN, TOKEN_CUENTA, TOKEN_NUEVO, REFRESH)
CUENTAS_CONECTADAS = cp._cuentas_conectadas
CUANTAS_CONECTADAS = cp._cuantas_conectadas


class RedisFalso:
    def __init__(self):
        self.datos = {}

    def get(self, clave):
        return self.datos.get(clave)

    def set(self, clave, valor, ex=None, nx=False):
        if nx and clave in self.datos:
            return None
        self.datos[clave] = valor
        return True

    def delete(self, *claves):
        for clave in claves:
            self.datos.pop(clave, None)


def http(estado, texto='', ubicacion='', contenido=None):
    return SimpleNamespace(status_code=estado, text=texto, headers={'Location': ubicacion} if ubicacion else {},
                           content=contenido if contenido is not None else texto.encode())


def hace(dias):
    return (timezone.now() - timedelta(days=dias)).isoformat(timespec='seconds')


def cuenta(red='youtube', scopes=None, datos=None, vencida=False, nombre='Cuenta Demo', refresh=REFRESH):
    cuenta_id = 'UCcanal123' if red == 'youtube' else 'urn:li:organization:12345'
    return SimpleNamespace(
        red=red, scopes=PERMISO_YOUTUBE if scopes is None and red == 'youtube' else
        (PERMISOS_LINKEDIN if scopes is None else scopes), datos=dict(datos or {}), access_token=TOKEN_CUENTA,
        refresh_token=refresh, token_expira_en=timezone.now() + timedelta(minutes=-5 if vencida else 50),
        refresh_expira_en=None, cuenta_nombre=nombre, cuenta_id=cuenta_id, cuenta_usuario='', ultimo_error='', pk=11,
        sesion_id=7, sesion=SimpleNamespace(usuario=None, nombre=nombre, estado='conectado', save=mock.MagicMock()),
        save=mock.MagicMock())


class Base(SinBase):
    def setUp(self):
        self.redis = RedisFalso()
        self.parchear(mock.patch('whatsapp.estado_compartido._conexion', return_value=self.redis))
        self.parchear(mock.patch.object(redis.Redis, 'execute_command',
                                        side_effect=AssertionError('La prueba intentó hablar con Redis')))
        super().setUp()
        self.parchear(mock.patch('seguridad.probar_credenciales.transaction', SIN_TRANSACCION))
        self.parchear(mock.patch.object(cp, 'transaction', SIN_TRANSACCION))
        self.post = self.parchear(mock.patch('requests.post', side_effect=self._post))
        self.request = self.parchear(mock.patch('requests.request', side_effect=self._request))
        self.get.side_effect = self._get
        self.elegida = self.parchear(mock.patch.object(cx, 'cuenta_oauth_para_probar', return_value=(None, '')))
        self.cuentas = self.parchear(mock.patch.object(cp, '_cuentas_conectadas', return_value=[]))
        self.cuantas = self.parchear(mock.patch.object(cp, '_cuantas_conectadas', return_value=0))
        self.registrar = self.parchear(mock.patch('seguridad.fallos_permisos.registrar', return_value=None))
        self.guardados = self.parchear(mock.patch.object(co, '_datos_guardados', return_value=None))
        self.parchear(mock.patch.object(co, 'transaction', SIN_TRANSACCION))
        self.administradores = set()
        self.parchear(mock.patch.object(cp, '_de_la_administracion',
                                        side_effect=lambda config: config.sesion.usuario in self.administradores))
        cache.clear()
        self.addCleanup(cache.clear)
        self.carpeta = tempfile.mkdtemp()
        ajuste = override_settings(VERIFICACION_DOMINIO_DIR=self.carpeta)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        self.token = {'youtube': respuesta_http(400, {'error': 'invalid_grant'}),
                      'linkedin': respuesta_http(400, {'error': 'invalid_grant'})}
        self.autorizacion = {'youtube': http(302, ubicacion='https://accounts.google.com/v3/signin/identifier'),
                             'linkedin': http(303, ubicacion='https://www.linkedin.com/uas/login')}
        self.paginas = {}
        self.respuestas = {
            ('POST', URL_TOKEN_GOOGLE): respuesta_http(200, {'access_token': TOKEN_NUEVO, 'expires_in': 3599}),
            ('GET', URL_CANALES): respuesta_http(200, {'items': [{'id': 'UCcanal123', 'snippet': {'title': 'Canal Demo'},
                                                                 'contentDetails': {}}]}),
            ('GET', URL_ACLS): respuesta_http(200, {'elements': [{'organization': 'urn:li:organization:12345'}]}),
            ('GET', URL_ORGANIZACIONES): respuesta_http(200, {'results': {'12345': {'localizedName': 'Página Demo'}}}),
        }

    def _post(self, url, **opciones):
        self.assertFalse(opciones['allow_redirects'])
        self.assertEqual(opciones['timeout'], cx.TIEMPO_MAXIMO)
        red = {cx.URL_TOKEN['youtube']: 'youtube', cx.URL_TOKEN['linkedin']: 'linkedin'}[url]
        self.assertEqual(opciones['data']['code'], cx.CODIGO_INVENTADO)
        respuesta = self.token[red]
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    def _get(self, url, **opciones):
        self.assertFalse(opciones.get('allow_redirects', True))
        if url.startswith('https://accounts.google.com/o/oauth2/v2/auth?'):
            respuesta = self.autorizacion['youtube']
        elif url.startswith('https://www.linkedin.com/oauth/v2/authorization?'):
            respuesta = self.autorizacion['linkedin']
        elif url in self.paginas:
            respuesta = self.paginas[url]
        else:
            raise AssertionError(f'GET no esperado: {url}')
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    def _request(self, metodo, url, **opciones):
        self.assertFalse(opciones['allow_redirects'])
        clave = (metodo, url.split('?', 1)[0])
        self.assertIn(clave, self.respuestas, f'Llamada no esperada: {clave}')
        respuesta = self.respuestas[clave]
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    def cargar(self, red):
        if red == 'youtube':
            self.filas.update({'conexion_youtube_client_id': '123-abc.apps.googleusercontent.com',
                               'conexion_youtube_client_secret': encrypt_text(SECRETO_GOOGLE)})
        else:
            self.filas.update({'conexion_linkedin_client_id': '77abcdefghijkl',
                               'conexion_linkedin_client_secret': encrypt_text(SECRETO_LINKEDIN)})

    def conectar(self, config):
        self.elegida.return_value = (config, CON)
        self.cuentas.return_value = [config]
        self.cuantas.return_value = 1
        return config

    def publicar_archivo(self):
        with open(os.path.join(self.carpeta, 'google123abc.html'), 'w') as archivo:
            archivo.write('google-site-verification: google123abc.html')
        self.paginas[f'{BASE}/google123abc.html'] = http(200, 'google-site-verification: google123abc.html')

    def sin_secretos(self, *textos):
        junto = ' '.join(textos)
        for secreto in SECRETOS:
            self.assertNotIn(secreto, junto)

    def probar(self, red):
        respuesta, cuerpo = self.responder({'action': 'probar', 'red': red})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        guardado = self.filas[f'conexion_{red}_prueba']
        self.sin_secretos(guardado, json.dumps(sin_panel(cuerpo), ensure_ascii=False))
        for token in (TOKEN_CUENTA, TOKEN_NUEVO, REFRESH):
            self.assertNotIn(token, cuerpo.get('panel', ''))
        return json.loads(guardado), cuerpo

    def comprobar(self, red, paso):
        respuesta, cuerpo = self.responder({'action': 'comprobar_paso', 'red': red, 'paso': paso})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.sin_secretos(json.dumps(cuerpo, ensure_ascii=False), self.filas.get(cp.llave(red), ''))
        return cuerpo

    def estados(self, resultado):
        return {paso['texto']: paso['estado'] for paso in resultado['pasos']}

    def pintar(self, red):
        return render_to_string('seguridad/conexiones/_red.html',
                                {'red': cx.red_para_pantalla(red), 'ruta': RUTA, 'hoy': date.today().isoformat()})


class ProbarConexionTest(Base):
    def test_youtube_todo_listo(self):
        self.cargar('youtube')
        self.publicar_archivo()
        self.conectar(cuenta())
        resultado, cuerpo = self.probar('youtube')
        self.assertEqual((resultado['resultado'], resultado['secreto_comprobado']), (cx.SI, True))
        self.assertEqual(cuerpo['message'], 'Funciona: la conexión está comprobada.')
        self.assertEqual(self.estados(resultado), {
            'Client ID y secreto de la app': 'ok',
            'Client ID y secreto aceptados por Google (comprobación indirecta)': 'ok',
            'URL de retorno registrada': 'ok',
            'Dominio autorizado (comprobación parcial)': 'ok',
            'Consulta de solo lectura con una cuenta conectada': 'ok',
            'Permisos concedidos a la cuenta conectada': 'ok'})
        self.assertEqual([llamada[0] for llamada in self.request.call_args_list], [('GET', mock.ANY)])
        self.assertTrue(self.request.call_args[0][1].startswith(URL_CANALES + '?'))
        self.assertIn('youtube.force-ssl', ' '.join(p['detalle'] for p in resultado['pasos']))

    def test_sin_cuenta_no_se_puede_afirmar_que_funciona(self):
        for red, que in (('youtube', 'Conecta un canal de YouTube'), ('linkedin', 'Conecta una página de LinkedIn')):
            self.cargar(red)
            resultado, cuerpo = self.probar(red)
            self.assertEqual((resultado['resultado'], resultado['ok']), (cx.SIN_COMPROBAR, False), red)
            self.assertEqual(cuerpo['message'], 'No se pudo comprobar: revisa el resultado.')
            estados = self.estados(resultado)
            self.assertEqual(estados['Consulta de solo lectura con una cuenta conectada'], 'aviso')
            self.assertEqual(estados['Client ID y secreto de la app'], 'ok')
            self.assertIn(f'{que} para terminar la comprobación', cuerpo['panel'])
            self.assertNotIn('Funciona: Sí', cuerpo['panel'])
        self.request.assert_not_called()

    def test_secreto_sin_comprobar_no_basta_aunque_la_cuenta_responda(self):
        self.cargar('youtube')
        self.conectar(cuenta())
        self.token['youtube'] = respuesta_http(500, None)
        resultado, _cuerpo = self.probar('youtube')
        self.assertEqual((resultado['resultado'], resultado['secreto_comprobado']), (cx.SIN_COMPROBAR, False))

    def test_url_de_retorno_sin_respuesta_no_basta(self):
        self.cargar('linkedin')
        self.conectar(cuenta('linkedin'))
        self.autorizacion['linkedin'] = requests.Timeout('x')
        resultado, _cuerpo = self.probar('linkedin')
        self.assertEqual(resultado['resultado'], cx.SIN_COMPROBAR)

    def test_url_de_retorno_no_registrada_no_funciona(self):
        self.cargar('youtube')
        self.autorizacion['youtube'] = http(400, 'Error 400: redirect_uri_mismatch')
        resultado, cuerpo = self.probar('youtube')
        self.assertEqual(resultado['resultado'], cx.NO)
        self.assertEqual(self.estados(resultado)['URL de retorno registrada'], 'falta')
        self.assertIn(f'{BASE}/youtube/oauth/callback/', cuerpo['panel'])
        self.assertIn('Qué falta:', cuerpo['panel'])

    def test_secreto_rechazado_no_funciona(self):
        self.cargar('linkedin')
        self.token['linkedin'] = respuesta_http(401, {'error': 'invalid_client', 'error_description': SECRETO_LINKEDIN})
        resultado, _cuerpo = self.probar('linkedin')
        self.assertEqual(resultado['resultado'], cx.NO)
        self.assertIn('no aceptó el Client ID o el secreto', resultado['pasos'][1]['detalle'])

    def test_linkedin_todo_listo_y_sin_dominio(self):
        self.cargar('linkedin')
        self.conectar(cuenta('linkedin'))
        resultado, _cuerpo = self.probar('linkedin')
        self.assertEqual(resultado['resultado'], cx.SI)
        self.assertTrue(all(p['estado'] == 'ok' for p in resultado['pasos']), resultado['pasos'])
        self.assertNotIn('Dominio autorizado (comprobación parcial)', self.estados(resultado))
        self.assertIn('«Página Demo»', resultado['pasos'][3]['detalle'])

    def test_linkedin_permisos_que_faltan(self):
        self.cargar('linkedin')
        self.conectar(cuenta('linkedin', scopes='rw_organization_admin r_organization_social'))
        resultado, _cuerpo = self.probar('linkedin')
        self.assertEqual(resultado['resultado'], cx.NO)
        self.assertEqual(self.estados(resultado)['Permisos concedidos a la cuenta conectada'], 'falta')
        self.assertIn('w_organization_social', resultado['pasos'][-1]['detalle'])

    def test_cuenta_sin_permisos_guardados_es_aviso(self):
        self.cargar('youtube')
        self.conectar(cuenta(scopes=''))
        resultado, _cuerpo = self.probar('youtube')
        self.assertEqual(resultado['resultado'], cx.SI)
        self.assertEqual(self.estados(resultado)['Permisos concedidos a la cuenta conectada'], 'aviso')

    def test_linkedin_cuenta_rechazada_pide_reconectar(self):
        self.cargar('linkedin')
        self.conectar(cuenta('linkedin'))
        self.respuestas[('GET', URL_ACLS)] = respuesta_http(401, {'message': f'Bearer {TOKEN_CUENTA}'})
        resultado, _cuerpo = self.probar('linkedin')
        self.assertEqual(resultado['resultado'], cx.NO)
        self.assertEqual(self.estados(resultado)['Consulta de solo lectura con una cuenta conectada'], 'falta')
        self.registrar.assert_called_once()

    def test_red_caida_no_se_pudo_comprobar(self):
        self.cargar('youtube')
        self.token['youtube'] = requests.Timeout(f'client_secret={SECRETO_GOOGLE}')
        self.autorizacion['youtube'] = requests.ConnectionError('x')
        resultado, cuerpo = self.probar('youtube')
        self.assertEqual(resultado['resultado'], cx.SIN_COMPROBAR)
        self.assertEqual(cuerpo['message'], 'No se pudo comprobar: revisa el resultado.')
        self.assertEqual(self.estados(resultado)['URL de retorno registrada'], 'aviso')

    def test_sin_credenciales_no_llama_a_la_red(self):
        resultado, _cuerpo = self.probar('linkedin')
        self.assertEqual((resultado['resultado'], len(resultado['pasos'])), (cx.NO, 1))
        self.post.assert_not_called()
        self.get.assert_not_called()

    def test_fuera_de_transaccion_y_ultima_comprobacion_obligatoria(self):
        self.cargar('youtube')
        abiertas = []
        self.parchear(mock.patch.object(vista, 'transaction', SimpleNamespace(atomic=lambda *a, **k: abiertas.append(1))))
        self.probar('youtube')
        self.assertEqual(abiertas, [])
        for red in ('youtube', 'linkedin'):
            prueba = next(i for i in cx.red_para_pantalla(red)['comprobacion']
                          if i['texto'] == 'Última comprobación correcta')
            self.assertTrue(prueba['obligatorio'], red)

    def test_quien_no_administra_no_prueba(self):
        self.cargar('youtube')
        respuesta, _cuerpo = self.responder({'action': 'probar', 'red': 'youtube'},
                                            usuario=UsuarioFalso(superusuario=False))
        self.assertEqual(respuesta.status_code, 403)
        self.post.assert_not_called()
        self.assertNotIn('conexion_youtube_prueba', self.filas)


class SinMarcarAManoTest(Base):
    def test_todos_los_tramites_tienen_comprobar_y_ninguno_se_marca(self):
        for red in ('youtube', 'linkedin'):
            self.cargar(red)
            pantalla = cx.red_para_pantalla(red)
            self.assertTrue(all(t['automatico'] for t in pantalla['tramites']), red)
            self.assertNotIn('prueba_manual', [t['clave'] for t in pantalla['tramites']])
            tramites = [i for i in pantalla['comprobacion'] if i['tramite']]
            self.assertTrue(all(i['comprobable'] and not i['marcable'] for i in tramites), red)
            html = self.pintar(red)
            self.assertNotIn(f'id="cx-tramite-{red}-', html)
            self.assertNotIn('Marcar como hecho', html)
            self.assertNotIn('Comprobación manual hecha', html)
            self.assertNotIn('data-cx-tramite="urls_registradas">Trámites', html)
            for item in tramites:
                self.assertIn(f'data-cx-comprobar-paso="{item["paso"]}"', html)
                respuesta, cuerpo = self.responder({'action': 'marcar_paso', 'red': red, 'paso': item['paso'],
                                                    'hecho': '1'})
                self.assertEqual(respuesta.status_code, 400, (red, item['paso'], cuerpo))
                respuesta, _cuerpo = self.responder({'action': 'guardar_tramite', 'red': red,
                                                     'tramite': item['paso'], 'estado': cx.APROBADO})
                self.assertEqual(respuesta.status_code, 400, (red, item['paso']))
            self.assertFalse([clave for clave in self.filas if clave.startswith(f'conexion_{red}_tramite_')])

    def test_los_que_no_se_pueden_leer_no_cuentan_para_lista(self):
        obligatorios = {(red, t['clave']) for red in ('youtube', 'linkedin') for t in cx._DEFINICION[red]['tramites']
                        if t['obligatorio']}
        self.assertNotIn(('youtube', 'verificacion_app'), obligatorios)
        self.assertNotIn(('linkedin', 'nivel_estandar'), obligatorios)
        self.assertIn(('youtube', 'app_publicada'), obligatorios)
        self.assertIn(('linkedin', 'nivel_desarrollo'), obligatorios)

    def test_marca_manual_guardada_antes_queda_gris_hasta_que_comprobar_diga_otra_cosa(self):
        self.filas['conexion_youtube_tramite_marca'] = json.dumps({'estado': cx.APROBADO, 'fecha': '2026-12-01'})
        item = next(i for i in cx.red_para_pantalla('youtube')['comprobacion'] if i['paso'] == 'marca')
        self.assertEqual((item['estado'], item['estado_texto'], item['insignia']),
                         ('aviso', cp.MANO_ANTES, 'bg-secondary'))
        self.paginas[f'{BASE}/privacidad/'] = http(404)
        self.paginas[f'{BASE}/'] = http(200)
        self.comprobar('youtube', 'marca')
        item = next(i for i in cx.red_para_pantalla('youtube')['comprobacion'] if i['paso'] == 'marca')
        self.assertEqual((item['estado'], item['resultado']['resultado']), ('falta', cp.NO_LISTO))


class YouTubePasosTest(Base):
    def setUp(self):
        super().setUp()
        self.cargar('youtube')

    def test_marca_comprobacion_parcial(self):
        for ruta in ('/', '/privacidad/', '/terminosycondiciones/'):
            self.paginas[BASE + ruta] = http(200)
        cuerpo = self.comprobar('youtube', 'marca')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        self.assertIn('Comprobación parcial', cuerpo['texto'])
        self.assertIn('Google no deja leer Branding', cuerpo['texto'])
        self.paginas[f'{BASE}/terminosycondiciones/'] = http(302, ubicacion=f'{BASE}/login/')
        cuerpo = self.comprobar('youtube', 'marca')
        self.assertEqual(cuerpo['resultado'], cp.NO_LISTO)
        self.assertIn('URL de las condiciones del servicio', cuerpo['texto'])
        self.paginas[f'{BASE}/'] = requests.Timeout('x')
        self.assertEqual(self.comprobar('youtube', 'marca')['resultado'], cp.SIN_COMPROBAR)

    def test_usuarios_de_prueba_deducidos_sin_gastar_cuota(self):
        cuerpo = self.comprobar('youtube', 'usuarios_prueba')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('Nadie ha conectado todavía', cuerpo['texto'])
        self.conectar(cuenta())
        cuerpo = self.comprobar('youtube', 'usuarios_prueba')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        self.assertTrue(cuerpo['texto'].startswith('Deducción:'))
        self.request.assert_not_called()
        self.conectar(cuenta(vencida=True))
        self.respuestas[('POST', URL_TOKEN_GOOGLE)] = respuesta_http(400, {'error': 'invalid_grant'})
        cuerpo = self.comprobar('youtube', 'usuarios_prueba')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('no se puede deducir', cuerpo['texto'])

    def test_app_publicada_sin_fechas_o_con_menos_de_7_dias(self):
        self.assertIn('Nadie ha conectado', self.comprobar('youtube', 'app_publicada')['texto'])
        self.conectar(cuenta())
        cuerpo = self.comprobar('youtube', 'app_publicada')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('antes de que se guardara la fecha de conexión', cuerpo['texto'])
        self.conectar(cuenta(datos={co.MARCA_CONSENTIMIENTO: hace(3)}))
        cuerpo = self.comprobar('youtube', 'app_publicada')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('Todavía no hay evidencia', cuerpo['texto'])
        self.request.assert_not_called()

    def test_app_publicada_deducida_al_renovar_un_acceso_de_mas_de_7_dias(self):
        config = self.conectar(cuenta(vencida=True, datos={co.MARCA_CONSENTIMIENTO: hace(10), 'subidas': 'UUx'}))
        cuerpo = self.comprobar('youtube', 'app_publicada')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO, cuerpo)
        self.assertTrue(cuerpo['texto'].startswith('Deducción: Google renovó'))
        self.assertIn('En «Testing» esa autorización vence a los 7 días', cuerpo['texto'])
        self.assertEqual(self.request.call_args[0][:2], ('POST', URL_TOKEN_GOOGLE))
        self.assertEqual(self.request.call_args[1]['data']['grant_type'], 'refresh_token')
        self.assertEqual(config.access_token, TOKEN_NUEVO)
        self.assertEqual(set(config.datos), {co.MARCA_CONSENTIMIENTO, co.MARCA_RENOVACION, 'subidas'})
        config.save.assert_called()
        self.request.reset_mock()
        self.assertEqual(self.comprobar('youtube', 'app_publicada')['resultado'], cp.COMPROBADO)
        self.request.assert_not_called()
        item = next(i for i in cx.red_para_pantalla('youtube')['comprobacion'] if i['paso'] == 'app_publicada')
        self.assertEqual((item['estado'], item['verificado']), ('ok', 'sistema'))

    def test_app_publicada_renovacion_rechazada_no_se_afirma(self):
        config = self.conectar(cuenta(vencida=True, datos={co.MARCA_CONSENTIMIENTO: hace(9)}))
        self.respuestas[('POST', URL_TOKEN_GOOGLE)] = respuesta_http(400, {'error': 'invalid_grant'})
        cuerpo = self.comprobar('youtube', 'app_publicada')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('Pasa en «Testing» a los 7 días, pero también si la persona quitó el acceso', cuerpo['texto'])
        self.assertEqual(config.sesion.estado, 'desconectado')
        self.respuestas[('POST', URL_TOKEN_GOOGLE)] = requests.Timeout('x')
        self.conectar(cuenta(vencida=True, datos={co.MARCA_CONSENTIMIENTO: hace(9)}))
        cuerpo = self.comprobar('youtube', 'app_publicada')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)

    def test_app_publicada_con_acceso_vigente_espera_la_renovacion(self):
        self.conectar(cuenta(datos={co.MARCA_CONSENTIMIENTO: hace(8)}))
        cuerpo = self.comprobar('youtube', 'app_publicada')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('vuelve a comprobar cuando venza', cuerpo['texto'])
        self.request.assert_not_called()

    def test_verificacion_de_google_no_se_puede_leer_y_lo_explica(self):
        self.cuantas.return_value = 3
        cuerpo = self.comprobar('youtube', 'verificacion_app')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('no hay una API para eso', cuerpo['texto'])
        self.assertIn('3 canales conectados', cuerpo['texto'])
        self.get.assert_not_called()
        self.request.assert_not_called()

    def test_ampliacion_de_cuota_deducida_del_contador(self):
        dia = cuota.dia_pacifico()
        clave = 'fastchatdj:estado:' + cuota._clave(cuota.GENERAL, dia)
        self.redis.datos[clave] = '480'
        cuerpo = self.comprobar('youtube', 'auditoria_cuota')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('Hoy van 480 de', cuerpo['texto'])
        self.redis.datos[clave] = '12500'
        with override_settings(YOUTUBE_CUOTA_DIARIA=50000):
            cuerpo = self.comprobar('youtube', 'auditoria_cuota')
            self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
            self.assertIn('hoy el contador propio reservó 12500 unidades sin que YouTube respondiera', cuerpo['texto'])
            self.redis.datos['fastchatdj:estado:' + cuota._clave_agotada(cuota.GENERAL, dia)] = '1'
            self.assertEqual(self.comprobar('youtube', 'auditoria_cuota')['resultado'], cp.SIN_COMPROBAR)
        self.get.assert_not_called()


class LinkedInPasosTest(Base):
    def setUp(self):
        super().setUp()
        self.cargar('linkedin')
        self.cargar('youtube')

    def test_nivel_development_y_app_verificada_deducidos(self):
        for paso in ('nivel_desarrollo', 'app_verificada'):
            self.assertIn('Nadie ha conectado', self.comprobar('linkedin', paso)['texto'])
        cache.clear()
        self.conectar(cuenta('linkedin'))
        nivel = self.comprobar('linkedin', 'nivel_desarrollo')
        verificada = self.comprobar('linkedin', 'app_verificada')
        self.assertEqual((nivel['resultado'], verificada['resultado']), (cp.COMPROBADO, cp.COMPROBADO))
        self.assertIn('Community Management API u otro', nivel['texto'])
        self.assertIn('exige que la Página verifique la app', verificada['texto'])
        for cuerpo in (nivel, verificada):
            self.assertTrue(cuerpo['texto'].startswith('Deducción:'))

    def test_sin_permisos_o_sin_respuesta_no_se_deduce(self):
        self.conectar(cuenta('linkedin', scopes='rw_organization_admin'))
        cuerpo = self.comprobar('linkedin', 'nivel_desarrollo')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('r_organization_social, w_organization_social', cuerpo['texto'])
        cache.clear()
        self.conectar(cuenta('linkedin'))
        self.respuestas[('GET', URL_ACLS)] = requests.ConnectionError(f'Bearer {TOKEN_CUENTA}')
        cuerpo = self.comprobar('linkedin', 'app_verificada')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('No se pudo leer la página conectada', cuerpo['texto'])

    def test_nivel_standard_no_se_puede_leer_y_lo_explica(self):
        self.cuantas.return_value = 1
        cuerpo = self.comprobar('linkedin', 'nivel_estandar')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('ni publica los límites de Standard', cuerpo['texto'])
        self.assertIn('1 página conectada', cuerpo['texto'])
        self.request.assert_not_called()

    def test_los_textos_no_se_recortan_con_nombres_largos(self):
        largo = 'N' * 80
        self.conectar(cuenta('linkedin', nombre=largo))
        self.elegida.return_value = (self.elegida.return_value[0],
                                     f'Se probó con la cuenta «{largo}» de la administración.')
        for paso in ('nivel_desarrollo', 'app_verificada', 'nivel_estandar'):
            estado, texto = cp.funcion('linkedin', paso)('linkedin', {})
            self.assertLessEqual(len(texto), 400, paso)
        self.conectar(cuenta(nombre=largo, vencida=True, datos={co.MARCA_CONSENTIMIENTO: hace(10)}))
        for paso in ('usuarios_prueba', 'app_publicada', 'verificacion_app', 'auditoria_cuota'):
            self.elegida.return_value = (self.cuentas.return_value[0], f'Se probó con la cuenta «{largo}».')
            estado, texto = cp.funcion('youtube', paso)('youtube', {})
            self.assertLessEqual(len(texto), 400, paso)


class UltimaComprobacionTest(Base):
    def test_comprobar_en_la_fila_corre_la_prueba_y_la_deja_lista(self):
        self.cargar('youtube')
        cuerpo = self.comprobar('youtube', 'prueba')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('No se pudo comprobar ahora (3 de 6 puntos listos): Conecta un canal de YouTube', cuerpo['texto'])
        self.conectar(cuenta())
        cuerpo = self.comprobar('youtube', 'prueba')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        self.assertIn('La prueba de conexión pasó ahora: 5 de 6 puntos listos; 1 para revisar', cuerpo['texto'])
        guardada = json.loads(self.filas['conexion_youtube_prueba'])
        self.assertEqual(guardada['resultado'], cx.SI)
        item = next(i for i in cx.red_para_pantalla('youtube')['comprobacion']
                    if i['texto'] == 'Última comprobación correcta')
        self.assertEqual((item['estado'], item['obligatorio'], item['comprobable']), ('ok', True, True))
        self.assertIn('data-cx-comprobar-paso="prueba"', self.pintar('youtube'))

    def test_si_falla_lo_dice_en_la_fila(self):
        self.cargar('linkedin')
        self.token['linkedin'] = respuesta_http(401, {'error': 'invalid_client'})
        cuerpo = self.comprobar('linkedin', 'prueba')
        self.assertEqual(cuerpo['resultado'], cp.NO_LISTO)
        self.assertIn('La prueba de conexión falló ahora (2 de 5 puntos listos): LinkedIn no aceptó', cuerpo['texto'])
        self.token['linkedin'] = requests.Timeout('x')
        self.autorizacion['linkedin'] = requests.Timeout('x')
        cuerpo = self.comprobar('linkedin', 'prueba')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertTrue(cuerpo['texto'].startswith('No se pudo comprobar ahora'))

    def test_mismo_freno_por_red_y_por_usuario_que_probar(self):
        self.cargar('youtube')
        for red in ('youtube', 'linkedin', 'tiktok'):
            with mock.patch.object(cx, 'freno_de_prueba', return_value=False):
                respuesta, cuerpo = self.responder({'action': 'comprobar_paso', 'red': red, 'paso': 'prueba'})
            self.assertEqual(respuesta.status_code, 429, red)
            self.assertIn('Acabas de probar esta red', cuerpo['message'])
        self.cupo.side_effect = lambda clave, **_opciones: 99 if clave.endswith(':youtube') else 1
        respuesta, cuerpo = self.responder({'action': 'comprobar_paso', 'red': 'youtube', 'paso': 'prueba'})
        self.assertEqual(respuesta.status_code, 429)
        self.assertIn('Hiciste varias pruebas seguidas', cuerpo['message'])
        self.post.assert_not_called()
        self.get.assert_not_called()
        self.assertNotIn('conexion_youtube_prueba', self.filas)
        respuesta, _cuerpo = self.responder({'action': 'comprobar_paso', 'red': 'youtube', 'paso': 'marca'})
        self.assertNotEqual(respuesta.status_code, 429)

    def test_la_prueba_de_la_fila_corre_fuera_de_transaccion(self):
        self.cargar('youtube')
        abiertas = []
        self.parchear(mock.patch.object(vista, 'transaction', SimpleNamespace(atomic=lambda *a, **k: abiertas.append(1))))
        self.comprobar('youtube', 'prueba')
        self.assertEqual(abiertas, [])


class CorreccionesV2Test(Base):
    def test_la_fecha_de_renovacion_nunca_impide_guardar_el_token(self):
        self.cargar('youtube')
        for datos, guardados in ((None, None), ('no es un diccionario', None), ({}, RuntimeError('base caida'))):
            config = cuenta(vencida=True)
            config.datos = datos
            self.guardados.side_effect = guardados
            self.assertEqual(co.token_vigente(config), TOKEN_NUEVO)
            self.assertEqual(config.access_token, TOKEN_NUEVO)
            config.save.assert_called()
            if guardados is None:
                self.assertEqual(set(config.datos), {co.MARCA_RENOVACION})
        self.guardados.side_effect = None

    def test_la_renovacion_une_lo_que_otro_proceso_guardo(self):
        self.cargar('youtube')
        config = cuenta(vencida=True, datos={co.MARCA_CONSENTIMIENTO: hace(2)})
        self.guardados.return_value = {co.MARCA_CONSENTIMIENTO: hace(2), 'retencion_desde': '2026-12-01'}
        co.token_vigente(config)
        self.assertEqual(set(config.datos), {co.MARCA_CONSENTIMIENTO, co.MARCA_RENOVACION, 'retencion_desde'})

    def test_app_publicada_prioriza_la_administracion_y_dice_de_quien_es(self):
        self.cargar('youtube')
        cliente = cuenta(nombre='Canal Cliente', datos={co.MARCA_CONSENTIMIENTO: hace(20),
                                                       co.MARCA_RENOVACION: hace(1)})
        propia = cuenta(nombre='Canal Propio', datos={co.MARCA_CONSENTIMIENTO: hace(15),
                                                     co.MARCA_RENOVACION: hace(1)})
        propia.sesion = SimpleNamespace(usuario='jefe', nombre='Canal Propio', estado='conectado',
                                        save=mock.MagicMock())
        self.administradores.add('jefe')
        self.cuentas.return_value = [cliente, propia]
        cuerpo = self.comprobar('youtube', 'app_publicada')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        self.assertIn('«Canal Propio» (de la administración)', cuerpo['texto'])
        self.cuentas.return_value = [cliente]
        self.assertIn('«Canal Cliente» (de un cliente)', self.comprobar('youtube', 'app_publicada')['texto'])

    def test_solo_cuentas_activas(self):
        with mock.patch('whatsapp.models.ConfigOAuthRed.objects') as objetos:
            self.assertEqual(CUENTAS_CONECTADAS('youtube'), [])
            CUANTAS_CONECTADAS('linkedin')
        filtros = [llamada[1] for llamada in objetos.filter.call_args_list]
        self.assertEqual(filtros, [{'red': 'youtube', 'status': True, 'sesion__status': True, 'sesion__activo': True},
                                   {'red': 'linkedin', 'status': True, 'sesion__status': True, 'sesion__activo': True}])

    def test_deducciones_de_linkedin_con_freno_por_red(self):
        self.cargar('linkedin')
        self.conectar(cuenta('linkedin'))
        self.assertEqual(self.comprobar('linkedin', 'nivel_desarrollo')['resultado'], cp.COMPROBADO)
        self.assertEqual(self.comprobar('linkedin', 'app_verificada')['resultado'], cp.COMPROBADO)
        acls = [llamada for llamada in self.request.call_args_list if llamada[0][1].startswith(URL_ACLS)]
        self.assertEqual(len(acls), 1)
        cache.clear()
        cache.add('conexiones:freno:evidencia:linkedin:candado', 1, 15)
        cuerpo = self.comprobar('linkedin', 'nivel_desarrollo')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('Otra comprobación está leyendo LinkedIn', cuerpo['texto'])
        self.assertEqual(len([ll for ll in self.request.call_args_list if ll[0][1].startswith(URL_ACLS)]), 1)
