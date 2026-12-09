"""Pruebas de las comprobaciones automáticas de TikTok en Conexiones de la plataforma (lote tiktok_comprobaciones).

Llaman a la vista real (`view_conexiones.conexiones_view`, acciones `probar`, `comprobar_paso` y `probar_credenciales`)
con la base cortada, las filas `conexion_*` en memoria (`test_conexiones.SinBase`), la red simulada (`requests.post`,
`requests.get` y `requests.request` parcheados: nunca se llama a TikTok) y Redis falso (`estado_compartido._conexion`
reemplazado y `redis.Redis.execute_command` prohibido). Desde la raíz del árbol:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_tiktok_comprobaciones
"""
import json
import os
import tempfile
from datetime import date, datetime
from types import SimpleNamespace
from unittest import mock

import redis
import requests
from django.template.loader import render_to_string
from django.test import override_settings

from core.crypto import encrypt_text
from seguridad import conexiones as cx
from seguridad import probar_credenciales as pc
from seguridad import view_conexiones as vista
from seguridad.test_conexiones import BASE, RUTA, SIN_TRANSACCION, SinBase, UsuarioFalso, respuesta_http, sin_panel

SECRETO_PRODUCCION = 'produccionSecretoDePrueba00Q7xz'
SECRETO_SANDBOX = 'sandboxSecretoDePrueba000K2mw9'
SECRETO_NEGOCIO = 'negocioSecretoDePrueba000K2mw'
TOKEN_CUENTA = 'act.tokenDeLaCuentaDePrueba0000000000'
TOKEN_APP = 'clt.accesoDeAppQueNoSeGuarda00000'
CLAVE_PRODUCCION = 'awprod7k2m9x4q1z8c'
CLAVE_SANDBOX = 'sbawsand3n8v5r2y6t'
URL_TOKEN = 'https://open.tiktokapis.com/v2/oauth/token/'
URL_CREATOR_INFO = 'https://open.tiktokapis.com/v2/post/publish/creator_info/query/'
TODOS = 'user.info.basic,video.list,video.publish,video.upload'
CREATOR_INFO = {'data': {'privacy_level_options': ['SELF_ONLY', 'PUBLIC_TO_EVERYONE'], 'creator_nickname': 'Marca',
                         'comment_disabled': False, 'duet_disabled': False, 'stitch_disabled': False,
                         'max_video_post_duration_sec': 300},
                'error': {'code': 'ok', 'message': '', 'log_id': 'x'}}


class RedisProhibido:
    def __getattr__(self, nombre):
        raise AssertionError(f'La prueba intentó usar Redis ({nombre})')


def cuenta(scopes=TODOS, nombre='Marca Demo'):
    return SimpleNamespace(scopes=scopes, access_token=TOKEN_CUENTA, token_expira_en=None, refresh_token='',
                           cuenta_nombre=nombre, cuenta_usuario='', cuenta_id='123', sesion_id=7,
                           sesion=SimpleNamespace(usuario=None, nombre=nombre))


class Base(SinBase):
    def setUp(self):
        self.clientes_redis = []
        self.parchear(mock.patch('whatsapp.estado_compartido._conexion', return_value=RedisProhibido()))
        self.parchear(mock.patch.object(redis.Redis, 'execute_command',
                                        side_effect=AssertionError('La prueba intentó hablar con Redis')))
        super().setUp()
        self.parchear(mock.patch('seguridad.probar_credenciales.transaction', SIN_TRANSACCION))
        self.parchear(mock.patch('seguridad.comprobar_pasos.transaction', SIN_TRANSACCION))
        self.post = self.parchear(mock.patch('requests.post', side_effect=self._post))
        self.request = self.parchear(mock.patch('requests.request', side_effect=self._request))
        self.get.side_effect = self._get
        self.cuenta = self.parchear(mock.patch('seguridad.permisos_redes.cuenta_para', return_value=None))
        self.registrar = self.parchear(mock.patch('seguridad.fallos_permisos.registrar', return_value=None))
        self.carpeta = tempfile.mkdtemp()
        ajuste = override_settings(VERIFICACION_DOMINIO_DIR=self.carpeta)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        self.tokens = {CLAVE_PRODUCCION: respuesta_http(200, {'access_token': TOKEN_APP, 'expires_in': 7200,
                                                              'token_type': 'Bearer'}),
                       CLAVE_SANDBOX: respuesta_http(200, {'access_token': TOKEN_APP, 'expires_in': 7200,
                                                           'token_type': 'Bearer'})}
        self.paginas = {}
        self.webhook = respuesta_http(200, {'code': 0, 'data': {'callback_url': BASE + '/tiktok/webhook/'}})
        self.creator_info = respuesta_http(200, CREATOR_INFO)

    def _post(self, url, **opciones):
        self.assertEqual(url, URL_TOKEN)
        self.assertFalse(opciones['allow_redirects'])
        self.assertEqual(opciones['timeout'], cx.TIEMPO_MAXIMO)
        datos = opciones['data']
        self.assertEqual(datos['grant_type'], 'client_credentials')
        respuesta = self.tokens[datos['client_key']]
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    def _get(self, url, **opciones):
        self.assertFalse(opciones.get('allow_redirects', True))
        if url == cx.URL_TIKTOK_WEBHOOK:
            return self.webhook
        if url in self.paginas:
            return self.paginas[url]
        raise AssertionError(f'GET no esperado: {url}')

    def _request(self, metodo, url, **opciones):
        self.assertEqual((metodo, url), ('POST', URL_CREATOR_INFO))
        self.assertEqual(opciones['headers']['Authorization'], f'Bearer {TOKEN_CUENTA}')
        respuesta = self.creator_info
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    def cargar(self, produccion=True, sandbox=False, negocio=False):
        if produccion:
            self.filas.update({'conexion_tiktok_client_key': CLAVE_PRODUCCION,
                               'conexion_tiktok_client_secret': encrypt_text(SECRETO_PRODUCCION)})
        if sandbox:
            self.filas.update({'conexion_tiktok_sandbox_client_key': CLAVE_SANDBOX,
                               'conexion_tiktok_sandbox_client_secret': encrypt_text(SECRETO_SANDBOX)})
        if negocio:
            self.filas.update({'conexion_tiktok_business_app_id': '7123456789',
                               'conexion_tiktok_business_secret': encrypt_text(SECRETO_NEGOCIO)})

    def publicar_archivo(self, servido=True):
        nombre = 'tiktokZ0IcPrueba.txt'
        with open(os.path.join(self.carpeta, nombre), 'w') as archivo:
            archivo.write('tiktok-developers-site-verification=prueba')
        contenido = b'tiktok-developers-site-verification=prueba' if servido else b'<html>404</html>'
        self.paginas[f'{BASE}/{nombre}'] = SimpleNamespace(status_code=200 if servido else 404, content=contenido)

    def probar(self):
        respuesta, cuerpo = self.responder({'action': 'probar', 'red': 'tiktok'})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        guardado = self.filas['conexion_tiktok_prueba']
        for secreto in (SECRETO_PRODUCCION, SECRETO_SANDBOX, SECRETO_NEGOCIO, TOKEN_CUENTA, TOKEN_APP):
            self.assertNotIn(secreto, guardado)
            self.assertNotIn(secreto, json.dumps(sin_panel(cuerpo), ensure_ascii=False))
        for token in (TOKEN_CUENTA, TOKEN_APP):
            self.assertNotIn(token, cuerpo.get('panel', ''))
        return json.loads(guardado), cuerpo

    def estados(self, resultado):
        return {paso['texto']: paso['estado'] for paso in resultado['pasos']}


class ProbarConexionTest(Base):
    def test_listo_con_la_app_principal_aunque_la_de_mensajes_este_vacia(self):
        self.cargar()
        resultado, cuerpo = self.probar()
        self.assertEqual((resultado['resultado'], resultado['ok']), (cx.SI, True))
        self.assertEqual(cuerpo['message'], 'Funciona: la conexión está comprobada.')
        self.assertEqual(self.estados(resultado), {
            'Client key y Client secret de Producción': 'ok',
            'Permisos concedidos a la cuenta conectada': 'aviso',
            'Puede publicar (opciones de publicación de la cuenta)': 'aviso',
            'Client key y Client secret de Sandbox (no está en uso)': 'opcional',
            'Dominio verificado en URL properties (comprobación parcial)': 'aviso',
            'App de mensajes de TikTok API for Business (opcional)': 'opcional',
            'Estado Live de la app (deducción)': 'aviso'})
        self.assertEqual(self.post.call_count, 1)
        self.request.assert_not_called()
        self.assertNotIn(cx.URL_TIKTOK_WEBHOOK, [llamada[0][0] for llamada in self.get.call_args_list])
        textos = ' '.join(p['detalle'] for p in resultado['pasos'])
        self.assertIn(cx.SIN_CUENTA, textos)
        self.assertIn('Comprobación parcial', textos)
        self.assertIn('Funciona: Sí', cuerpo['panel'])
        self.assertIn('Opcional', cuerpo['panel'])

    def test_todo_listo_con_cuenta_dominio_sandbox_y_mensajes(self):
        self.cargar(sandbox=True, negocio=True)
        self.publicar_archivo()
        self.cuenta.return_value = cuenta()
        self.filas['conexion_tiktok_comprobacion_pasos'] = json.dumps({'revision_app': {
            'resultado': 'comprobado', 'texto': 'Deducción.', 'fecha': datetime.now().isoformat(timespec='seconds')}})
        resultado, _cuerpo = self.probar()
        self.assertEqual(resultado['resultado'], cx.SI)
        self.assertTrue(all(paso['estado'] == 'ok' for paso in resultado['pasos']), resultado['pasos'])
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(self.request.call_count, 1)
        detalle = ' '.join(p['detalle'] for p in resultado['pasos'])
        self.assertIn('user.info.basic, video.list, video.publish, video.upload', detalle)
        self.assertIn('Solo yo, Todo el mundo', detalle)
        self.assertIn('No se publicó nada', detalle)
        self.assertIn('«Marca Demo», de un cliente', detalle)
        self.assertIn('App ID y Secret de TikTok API for Business (opcional)', self.estados(resultado))

    def test_secreto_rechazado_no_funciona_y_dice_que_falta(self):
        self.cargar()
        self.tokens[CLAVE_PRODUCCION] = respuesta_http(401, {'error': 'invalid_client',
                                                             'error_description': f'bad {SECRETO_PRODUCCION}',
                                                             'log_id': '1'})
        resultado, cuerpo = self.probar()
        self.assertEqual(resultado['resultado'], cx.NO)
        self.assertEqual(cuerpo['message'], 'No funciona: revisa qué falta en el resultado.')
        self.assertIn('TikTok no aceptó el Client key o el Client secret', resultado['pasos'][0]['detalle'])
        self.assertIn('Qué falta:', cuerpo['panel'])

    def test_tiktok_sin_responder_no_se_pudo_comprobar(self):
        self.cargar()
        self.tokens[CLAVE_PRODUCCION] = requests.Timeout(f'client_secret={SECRETO_PRODUCCION}')
        resultado, cuerpo = self.probar()
        self.assertEqual(resultado['resultado'], cx.SIN_COMPROBAR)
        self.assertEqual(resultado['pasos'][0]['detalle'], cx.FALLO_DE_RED['tiempo'])
        self.assertEqual(cuerpo['message'], 'No se pudo comprobar: revisa el resultado.')

    def test_respuesta_sin_resultado_claro_no_se_pudo_comprobar(self):
        self.cargar()
        self.tokens[CLAVE_PRODUCCION] = respuesta_http(500, None)
        resultado, _cuerpo = self.probar()
        self.assertEqual((resultado['resultado'], resultado['pasos'][0]['estado']), (cx.SIN_COMPROBAR, 'aviso'))

    def test_sin_el_par_en_uso_no_llama_a_la_red(self):
        self.cargar(produccion=False, sandbox=True, negocio=True)
        resultado, _cuerpo = self.probar()
        self.assertEqual(resultado['resultado'], cx.NO)
        self.assertEqual(len(resultado['pasos']), 1)
        self.assertIn('es el entorno en uso', resultado['pasos'][0]['detalle'])
        self.post.assert_not_called()
        self.get.assert_not_called()

    def test_permisos_que_faltan_y_cuenta_sin_permiso_de_publicar(self):
        self.cargar()
        self.cuenta.return_value = cuenta(scopes='user.info.basic,video.list')
        self.creator_info = respuesta_http(401, {'error': {'code': 'scope_not_authorized', 'message': 'x'}})
        resultado, _cuerpo = self.probar()
        self.assertEqual(resultado['resultado'], cx.NO)
        estados = self.estados(resultado)
        self.assertEqual(estados['Permisos concedidos a la cuenta conectada'], 'falta')
        self.assertEqual(estados['Puede publicar (opciones de publicación de la cuenta)'], 'falta')
        self.assertIn('video.publish, video.upload', resultado['pasos'][1]['detalle'])
        self.assertIn('Falta un permiso de TikTok', resultado['pasos'][2]['detalle'])
        self.registrar.assert_called_once()

    def test_cuenta_sin_permisos_guardados_y_tiktok_caido_son_avisos(self):
        self.cargar()
        self.cuenta.return_value = cuenta(scopes='')
        self.creator_info = requests.ConnectionError(f'Bearer {TOKEN_CUENTA}')
        resultado, _cuerpo = self.probar()
        self.assertEqual(resultado['resultado'], cx.SI)
        estados = self.estados(resultado)
        self.assertEqual(estados['Permisos concedidos a la cuenta conectada'], 'aviso')
        self.assertEqual(estados['Puede publicar (opciones de publicación de la cuenta)'], 'aviso')

    def test_fallo_inesperado_al_leer_la_cuenta_es_aviso(self):
        self.cargar()
        self.cuenta.return_value = cuenta()
        self.creator_info = RuntimeError(f'Bearer {TOKEN_CUENTA}')
        with self.assertLogs('seguridad.conexiones', level='WARNING') as registro:
            resultado, _cuerpo = self.probar()
        self.assertEqual(resultado['resultado'], cx.SI)
        self.assertIn('No se pudo completar la consulta', resultado['pasos'][2]['detalle'])
        self.assertNotIn(TOKEN_CUENTA, ' '.join(registro.output))

    def test_mensajes_rechazados_no_hacen_fallar_la_prueba(self):
        self.cargar(negocio=True)
        self.webhook = respuesta_http(200, {'code': 40001, 'message': 'bad secret'})
        resultado, _cuerpo = self.probar()
        self.assertEqual(resultado['resultado'], cx.SI)
        estados = self.estados(resultado)
        self.assertEqual(estados['App ID y Secret de TikTok API for Business (opcional)'], 'falta')
        self.assertEqual(self.get.call_args_list[-1][1]['params']['secret'], SECRETO_NEGOCIO)

    def test_dominio_publicado_mal_es_aviso_parcial(self):
        self.cargar()
        self.publicar_archivo(servido=False)
        resultado, _cuerpo = self.probar()
        self.assertEqual(resultado['resultado'], cx.SI)
        paso = resultado['pasos'][4]
        self.assertEqual((paso['texto'], paso['estado']),
                         ('Dominio verificado en URL properties (comprobación parcial)', 'aviso'))
        self.assertIn('no devuelve el archivo de verificación', paso['detalle'])

    def test_en_sandbox_prueba_ese_par_y_el_estado_live_no_aplica(self):
        self.cargar(produccion=False, sandbox=True)
        self.filas['conexion_tiktok_entorno'] = cx.TIKTOK_SANDBOX
        resultado, _cuerpo = self.probar()
        self.assertEqual(resultado['resultado'], cx.SI)
        estados = self.estados(resultado)
        self.assertEqual(estados['Client key y Client secret de Sandbox'], 'ok')
        self.assertEqual(estados['Client key y Client secret de Producción (no está en uso)'], 'opcional')
        self.assertEqual(estados['Estado Live de la app (deducción)'], 'opcional')

    def test_client_key_de_produccion_igual_al_de_sandbox(self):
        self.cargar(sandbox=True)
        self.filas['conexion_tiktok_client_key'] = CLAVE_SANDBOX
        resultado, cuerpo = self.probar()
        self.assertEqual(resultado['resultado'], cx.NO)
        self.assertEqual(resultado['pasos'][0]['detalle'], cx.CLAVE_DE_SANDBOX)
        self.assertEqual(self.post.call_count, 1)
        self.assertEqual(self.post.call_args[1]['data']['client_key'], CLAVE_SANDBOX)
        self.assertEqual(cuerpo['panel'].count('data-cx-aviso-clave'), 1)
        self.assertIn('parece de Sandbox: copia el de Production', cuerpo['panel'])

    def test_la_prueba_corre_fuera_de_transaccion(self):
        self.cargar()
        abiertas = []
        self.parchear(mock.patch.object(vista, 'transaction', SimpleNamespace(atomic=lambda *a, **k: abiertas.append(1))))
        self.probar()
        self.assertEqual(abiertas, [])
        self.assertIn('probar', vista.FUERA_DE_TRANSACCION)

    def test_el_boton_se_habilita_con_el_par_en_uso(self):
        self.cargar()
        html = render_to_string('seguridad/conexiones/_red.html',
                                {'red': cx.red_para_pantalla('tiktok'), 'ruta': RUTA, 'hoy': date.today().isoformat()})
        inicio = html.index('id="cx-tiktok-sub-prueba"')
        prueba = html[inicio:html.index('id="cx-tiktok-sub-guia"')]
        self.assertRegex(prueba, r'<button type="submit" class="btn btn-primary"><i class="fa fa-plug')
        self.assertNotIn('App ID y el Secret de la app de TikTok API for Business', prueba)
        self.assertNotIn('márcalo en <button', prueba)


class PasosYTramitesTest(Base):
    def comprobar(self, paso):
        respuesta, cuerpo = self.responder({'action': 'comprobar_paso', 'red': 'tiktok', 'paso': paso})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        return cuerpo

    def test_mensajeria_sin_configurar_y_aceptada(self):
        self.cargar()
        cuerpo = self.comprobar('mensajeria_beta')
        self.assertEqual(cuerpo['resultado'], 'sin_comprobar')
        self.assertIn('Sin configurar: es opcional', cuerpo['texto'])
        self.get.assert_not_called()
        self.cargar(negocio=True)
        cuerpo = self.comprobar('mensajeria_beta')
        self.assertEqual(cuerpo['resultado'], 'comprobado')
        self.assertNotIn(SECRETO_NEGOCIO, json.dumps(cuerpo) + self.filas['conexion_tiktok_comprobacion_pasos'])
        self.webhook = respuesta_http(200, {'code': 40001, 'message': 'bad secret'})
        self.assertEqual(self.comprobar('mensajeria_beta')['resultado'], 'no_listo')
        self.get.side_effect = requests.Timeout('x')
        self.assertEqual(self.comprobar('mensajeria_beta')['resultado'], 'sin_comprobar')

    def test_ya_no_se_marcan_a_mano(self):
        self.cargar()
        for paso in ('mensajeria_beta', 'urls_registradas', 'prueba_manual'):
            respuesta, cuerpo = self.responder({'action': 'marcar_paso', 'red': 'tiktok', 'paso': paso, 'hecho': '1'})
            self.assertEqual(respuesta.status_code, 400, (paso, cuerpo))
        self.assertNotIn('conexion_tiktok_tramite_mensajeria_beta', self.filas)
        red = cx.red_para_pantalla('tiktok')
        manuales = {i['paso'] for i in red['comprobacion'] if i['marcable']}
        self.assertEqual(manuales, set())
        self.assertEqual([t['clave'] for t in red['tramites'] if t['automatico']],
                         ['urls_registradas', 'revision_app', 'auditoria_publicacion', 'mensajeria_beta'])
        prueba = next(i for i in red['comprobacion'] if i['texto'] == 'Última comprobación correcta')
        self.assertTrue(prueba['obligatorio'])

    def test_tramites_automaticos_sin_formulario(self):
        self.cargar()
        html = render_to_string('seguridad/conexiones/_red.html',
                                {'red': cx.red_para_pantalla('tiktok'), 'ruta': RUTA, 'hoy': date.today().isoformat()})
        for clave in ('urls_registradas', 'mensajeria_beta', 'prueba_manual'):
            self.assertNotIn(f'id="cx-tramite-tiktok-{clave}"', html)
        for clave in ('revision_app', 'auditoria_publicacion'):
            self.assertNotIn(f'id="cx-tramite-tiktok-{clave}"', html)
        self.assertEqual(html.count('No hace falta marcarlo: se comprueba solo con «Comprobar»'), 4)
        self.assertNotIn('Marcar como hecho', html)
        self.assertIn('Ninguno se marca a mano', html)
        self.assertIn('Es una comprobación parcial', html)
        self.assertNotIn('márcalo en <button type="button" class="btn btn-link btn-sm p-0 align-baseline" '
                         'data-cx-sub="tramites" data-cx-tramite="urls_registradas"', html)
        linkedin = render_to_string('seguridad/conexiones/_red.html',
                                    {'red': cx.red_para_pantalla('linkedin'), 'ruta': RUTA,
                                     'hoy': date.today().isoformat()})
        self.assertNotIn('id="cx-tramite-linkedin-urls_registradas"', linkedin)
        self.assertIn('No hace falta marcarlo: «Comprobar» en', linkedin)


class CredencialesTest(Base):
    def test_probar_el_bloque_de_produccion_con_la_clave_de_sandbox(self):
        self.cargar(sandbox=True)
        self.filas['conexion_tiktok_client_key'] = CLAVE_SANDBOX
        respuesta, cuerpo = self.responder({'action': 'probar_credenciales', 'red': 'tiktok', 'bloque': 'principal'})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.assertEqual((cuerpo['resultado'], cuerpo['texto']), (pc.FALLA, cx.CLAVE_DE_SANDBOX))
        self.post.assert_not_called()
        respuesta, cuerpo = self.responder({'action': 'probar_credenciales', 'red': 'tiktok', 'bloque': 'sandbox'})
        self.assertEqual(cuerpo['resultado'], pc.FUNCIONA)
        self.assertNotIn(SECRETO_SANDBOX, json.dumps(cuerpo))

    def test_aviso_solo_si_son_iguales(self):
        self.cargar(sandbox=True)
        grupos = cx.red_para_pantalla('tiktok')['credenciales']['grupos']
        self.assertEqual([g['aviso'] for g in grupos], ['', '', ''])
        self.filas['conexion_tiktok_client_key'] = CLAVE_SANDBOX
        grupos = cx.red_para_pantalla('tiktok')['credenciales']['grupos']
        self.assertEqual([g['aviso'] for g in grupos], [cx.CLAVE_DE_SANDBOX, '', ''])
        self.assertNotIn(SECRETO_SANDBOX, cx.CLAVE_DE_SANDBOX + CLAVE_SANDBOX)

    def test_bloque_de_mensajes_sigue_probando_su_app(self):
        self.cargar(negocio=True)
        respuesta, cuerpo = self.responder({'action': 'probar_credenciales', 'red': 'tiktok', 'bloque': 'mensajeria'})
        self.assertEqual(cuerpo['resultado'], pc.FUNCIONA)
        self.assertEqual(self.get.call_args[0][0], cx.URL_TIKTOK_WEBHOOK)
        self.post.assert_not_called()
        self.filas.pop('conexion_tiktok_business_secret')
        respuesta, cuerpo = self.responder({'action': 'probar_credenciales', 'red': 'tiktok', 'bloque': 'mensajeria'})
        self.assertEqual(cuerpo['resultado'], pc.FALLA)
        self.assertIn('App ID y el Secret', cuerpo['texto'])

    def test_quien_no_administra_no_prueba(self):
        self.cargar()
        respuesta, _cuerpo = self.responder({'action': 'probar', 'red': 'tiktok'},
                                            usuario=UsuarioFalso(superusuario=False))
        self.assertEqual(respuesta.status_code, 403)
        self.post.assert_not_called()
        self.assertNotIn('conexion_tiktok_prueba', self.filas)


class EntornoTextoTest(Base):
    def test_singular_plural_y_ninguna(self):
        self.cargar(sandbox=True)
        casos = {1: 'La cuenta de TikTok conectada ahora se conectó con Producción: tendrá que volver a conectarse.',
                 2: 'Las 2 cuentas de TikTok conectadas ahora se conectaron con Producción: tendrán que volver a '
                    'conectarse.',
                 0: 'Hoy no hay cuentas de TikTok conectadas.'}
        for conectadas, esperado in casos.items():
            with mock.patch.object(cx, 'cuentas_tiktok_conectadas', return_value=conectadas):
                pasara = cx.contexto_entorno_tiktok(self.filas)['pasara']
            self.assertIn(esperado, pasara, conectadas)
            self.assertNotIn('se conectaron con Producción: tendrán' if conectadas == 1 else 'se conectó con',
                             ' '.join(pasara))
