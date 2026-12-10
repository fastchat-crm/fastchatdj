"""Pruebas de las comprobaciones de TikTok y Meta en Conexiones de la plataforma (lote tiktok_meta_comprobaciones).

Llaman a la vista real (`view_conexiones.conexiones_view`, acciones `comprobar_paso`, `marcar_paso`, `guardar_tramite` y
`probar`) con la base cortada, las filas `conexion_*` en memoria (`test_conexiones.SinBase`), la red simulada
(`requests.get` y `requests.request` parcheados: nunca se llama a TikTok ni a Meta) y Redis falso
(`estado_compartido._conexion` devuelve un Redis en memoria y `redis.Redis.execute_command` está prohibido). La evidencia
de la auditoría de TikTok se prueba además con la base SQLite en memoria. Desde la raíz del árbol:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_tiktok_meta_comprobaciones
"""
import json
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlsplit

import redis
import requests
from django.core.cache import cache
from django.template.loader import render_to_string
from django.test import TestCase
from django.utils import timezone

from core.crypto import encrypt_text
from seguridad import comprobar_pasos as cp
from seguridad import conexiones as cx
from seguridad import estado_meta as em
from seguridad import permisos_meta as pm
from seguridad import view_conexiones as vista
from seguridad.test_conexiones import RUTA, SECRETO_META, SIN_TRANSACCION, SinBase, perfiles, respuesta_http
from whatsapp import cuentas_oauth as co

APP_ID = '1029384756102938'
TOKEN_CUENTA = 'act.tokenDeLaCuentaDePrueba0000000000'
TOKEN_PAGINA = 'EAAtokenDeLaPaginaDePrueba000000000'
TOKEN_SISTEMA = 'EAAtokenDelUsuarioDelSistema00000000'
SECRETO_TIKTOK = 'produccionSecretoDePrueba00Q7xz'
URL_PERFIL = 'https://open.tiktokapis.com/v2/user/info/'
PERFIL = {'data': {'user': {'open_id': 'abc', 'display_name': 'Marca'}}, 'error': {'code': 'ok', 'message': ''}}
SECRETOS = (TOKEN_CUENTA, TOKEN_PAGINA, TOKEN_SISTEMA, SECRETO_TIKTOK, SECRETO_META, 'EAAtokenDeLaPaginaDeLaAdmin')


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


CLAVE_PRODUCCION = 'awprod7k2m9x4q1z8c'


def cuenta_tiktok(entorno=cx.TIKTOK_PRODUCCION, nombre='Marca Demo', clave=CLAVE_PRODUCCION[-4:]):
    datos = {co.MARCA_ENTORNO: entorno, co.MARCA_CLAVE: clave} if entorno else {}
    return SimpleNamespace(red='tiktok', scopes='user.info.basic', datos=datos, access_token=TOKEN_CUENTA,
                           refresh_token='', token_expira_en=timezone.now() + timedelta(hours=20),
                           refresh_expira_en=None, cuenta_nombre=nombre, cuenta_id='123', cuenta_usuario='', pk=31,
                           sesion_id=8, ultimo_error='',
                           sesion=SimpleNamespace(usuario=None, nombre=nombre, estado='conectado', save=mock.MagicMock()),
                           save=mock.MagicMock())


TOKEN_ADMIN = 'EAAtokenDeLaPaginaDeLaAdministracion00'


def cuenta_meta(tipo='facebook', propia=False, token=TOKEN_PAGINA, manual=False, nombre='Página Demo'):
    return {'tipo': tipo, 'nombre': nombre, 'propia': propia, 'token': token, 'publicitaria': False,
            'manual': manual}


def depurado(user_id, tipo='USER', app_id=APP_ID, valido=True):
    return respuesta_http(200, {'data': {'is_valid': valido, 'app_id': app_id, 'user_id': user_id, 'type': tipo}})


class Base(SinBase):
    def setUp(self):
        self.redis = RedisFalso()
        self.parchear(mock.patch('whatsapp.estado_compartido._conexion', return_value=self.redis))
        self.parchear(mock.patch.object(redis.Redis, 'execute_command',
                                        side_effect=AssertionError('La prueba intentó hablar con Redis')))
        super().setUp()
        self.parchear(mock.patch.object(cp, 'transaction', SIN_TRANSACCION))
        self.parchear(mock.patch.object(co, 'transaction', SIN_TRANSACCION))
        self.parchear(mock.patch('seguridad.probar_credenciales.transaction', SIN_TRANSACCION))
        self.registrar = self.parchear(mock.patch('seguridad.fallos_permisos.registrar', return_value=None))
        self.request = self.parchear(mock.patch('requests.request', side_effect=self._request))
        self.get.side_effect = self._get
        self.cuentas_tiktok = self.parchear(mock.patch.object(cp, '_cuentas_conectadas', return_value=[]))
        self.cuentas_meta = self.parchear(mock.patch.object(pm, 'cuentas_a_probar', return_value=[]))
        cache.clear()
        self.addCleanup(cache.clear)
        self.perfil = respuesta_http(200, PERFIL)
        self.graph = {}
        self.depuraciones = {}
        self.llamadas = []

    def _request(self, metodo, url, **opciones):
        self.assertFalse(opciones['allow_redirects'])
        self.assertEqual((metodo, url.split('?', 1)[0]), ('GET', URL_PERFIL))
        self.assertEqual(opciones['headers']['Authorization'], f'Bearer {TOKEN_CUENTA}')
        self.llamadas.append(('tiktok', 'perfil'))
        if isinstance(self.perfil, Exception):
            raise self.perfil
        return self.perfil

    def _get(self, url, **opciones):
        self.assertFalse(opciones['allow_redirects'])
        self.assertEqual(opciones['timeout'], cx.TIEMPO_MAXIMO)
        partes = urlsplit(url)
        self.assertEqual((partes.scheme, partes.hostname), ('https', 'graph.facebook.com'))
        ruta = '/' + partes.path.split('/', 2)[2]
        self.llamadas.append(('meta', ruta))
        if ruta == '/debug_token' and opciones['params']['input_token'] in self.depuraciones:
            return self.depuraciones[opciones['params']['input_token']]
        respuesta = self.graph.get(ruta)
        if respuesta is None:
            raise AssertionError(f'GET no esperado: {ruta}')
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    def comprobar(self, red, paso, estado=200):
        respuesta, cuerpo = self.responder({'action': 'comprobar_paso', 'red': red, 'paso': paso})
        self.assertEqual(respuesta.status_code, estado, cuerpo)
        self.sin_secretos(json.dumps(cuerpo, ensure_ascii=False), self.filas.get(cp.llave(red), ''))
        return cuerpo

    def sin_secretos(self, *textos):
        junto = ' '.join(textos)
        for secreto in SECRETOS:
            self.assertNotIn(secreto, junto)

    def cargar_tiktok(self):
        self.filas.update({'conexion_tiktok_client_key': CLAVE_PRODUCCION,
                           'conexion_tiktok_client_secret': encrypt_text(SECRETO_TIKTOK)})


class TikTokLiveTest(Base):
    def test_deducido_con_una_cuenta_conectada_con_produccion(self):
        self.cargar_tiktok()
        self.cuentas_tiktok.return_value = [cuenta_tiktok(cx.TIKTOK_SANDBOX, 'Vieja'), cuenta_tiktok()]
        cuerpo = self.comprobar('tiktok', 'revision_app')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        self.assertTrue(cuerpo['texto'].startswith('Deducción: el acceso de «Marca Demo» (de un cliente) es del Client key '
                                                   'de Producción cargado ahora'), cuerpo['texto'])
        self.assertIn('TikTok no da acceso a sus APIs hasta aprobar la app', cuerpo['texto'])
        self.assertEqual(self.llamadas, [('tiktok', 'perfil')])
        guardado = json.loads(self.filas[cp.llave('tiktok')])['revision_app']
        self.assertEqual(guardado['resultado'], cp.COMPROBADO)

    def test_sandbox_sin_marca_o_sin_cuenta_no_llaman_a_tiktok(self):
        self.cargar_tiktok()
        self.assertEqual(self.comprobar('tiktok', 'revision_app')['resultado'], cp.SIN_COMPROBAR)
        cache.clear()
        self.cuentas_tiktok.return_value = [cuenta_tiktok(entorno='')]
        cuerpo = self.comprobar('tiktok', 'revision_app')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('se anota al conectarla y cada vez que TikTok renueva su acceso', cuerpo['texto'])
        cache.clear()
        self.cuentas_tiktok.return_value = [cuenta_tiktok()]
        self.filas['conexion_tiktok_entorno'] = cx.TIKTOK_SANDBOX
        cuerpo = self.comprobar('tiktok', 'revision_app')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('El entorno en uso es Sandbox', cuerpo['texto'])
        self.assertEqual(self.llamadas, [])

    def test_client_key_de_sandbox_en_produccion_no_se_deduce(self):
        self.cargar_tiktok()
        self.filas.update({'conexion_tiktok_sandbox_client_key': CLAVE_PRODUCCION})
        self.cuentas_tiktok.return_value = [cuenta_tiktok()]
        cuerpo = self.comprobar('tiktok', 'revision_app')
        self.assertEqual((cuerpo['resultado'], cuerpo['texto']), (cp.SIN_COMPROBAR, cx.CLAVE_DE_SANDBOX))
        self.assertEqual(self.llamadas, [])

    def test_otro_client_key_o_sin_clave_no_se_deduce(self):
        self.cargar_tiktok()
        for otra in (cuenta_tiktok(clave='zzzz'), cuenta_tiktok(clave='')):
            cache.clear()
            self.cuentas_tiktok.return_value = [otra]
            cuerpo = self.comprobar('tiktok', 'revision_app')
            self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
            self.assertIn('Client key de Producción que está cargado ahora', cuerpo['texto'])
        self.assertEqual(self.llamadas, [])

    def test_si_la_renovacion_cambia_las_marcas_no_se_deduce(self):
        self.cargar_tiktok()
        config = cuenta_tiktok()
        self.cuentas_tiktok.return_value = [config]

        def renovado(cuenta):
            cuenta.datos = {}
            return TOKEN_CUENTA

        with mock.patch('whatsapp.cuentas_oauth.token_vigente', side_effect=renovado):
            cuerpo = self.comprobar('tiktok', 'revision_app')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('ya no consta', cuerpo['texto'])

    def test_tiktok_rechaza_o_no_responde(self):
        self.cargar_tiktok()
        self.cuentas_tiktok.return_value = [cuenta_tiktok()]
        self.perfil = respuesta_http(401, {'error': {'code': 'access_token_invalid', 'message': TOKEN_CUENTA}})
        cuerpo = self.comprobar('tiktok', 'revision_app')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('sin una lectura que funcione no se puede deducir', cuerpo['texto'])
        cache.clear()
        self.perfil = requests.Timeout(f'token {TOKEN_CUENTA}')
        self.assertEqual(self.comprobar('tiktok', 'revision_app')['resultado'], cp.SIN_COMPROBAR)

    def test_si_el_cupo_rechaza_el_freno_no_se_gasta(self):
        self.cargar_tiktok()
        self.cuentas_tiktok.return_value = [cuenta_tiktok()]
        self.cupo.return_value = 999
        self.comprobar('tiktok', 'revision_app', estado=429)
        self.cupo.return_value = 1
        self.assertEqual(self.comprobar('tiktok', 'revision_app')['resultado'], cp.COMPROBADO)

    def test_freno_por_red_y_paso_antes_del_cupo(self):
        self.cargar_tiktok()
        self.cuentas_tiktok.return_value = [cuenta_tiktok()]
        self.comprobar('tiktok', 'revision_app')
        cupos = self.cupo.call_count
        cuerpo = self.comprobar('tiktok', 'revision_app', estado=429)
        self.assertEqual(cuerpo['message'], 'Acabas de comprobar este paso. Espera unos segundos antes de volver a '
                                            'comprobar.')
        self.assertEqual((self.cupo.call_count, len(self.llamadas)), (cupos, 1))
        with mock.patch.object(cp, '_evidencia_auditoria', return_value=(None, None, 0)):
            self.assertEqual(self.comprobar('tiktok', 'auditoria_publicacion')['resultado'], cp.SIN_COMPROBAR)

    def test_probar_conexion_muestra_el_ultimo_comprobar_sin_llamar_otra_vez(self):
        self.cargar_tiktok()
        self.filas[cp.llave('tiktok')] = json.dumps({'revision_app': {
            'resultado': cp.COMPROBADO, 'texto': 'Deducción: la app está aprobada.',
            'fecha': datetime.now().isoformat(timespec='seconds')}})
        paso = cx._paso_live_tiktok(dict(self.filas), cx.TIKTOK_PRODUCCION)
        self.assertEqual((paso['texto'], paso['estado']), ('Estado Live de la app (deducción)', 'ok'))
        self.assertIn('Deducción: la app está aprobada.', paso['detalle'])
        del self.filas[cp.llave('tiktok')]
        paso = cx._paso_live_tiktok(dict(self.filas), cx.TIKTOK_PRODUCCION)
        self.assertEqual(paso['estado'], 'aviso')
        self.assertIn('pulsa «Comprobar» en Estado', paso['detalle'])
        self.assertNotIn('márcalo', paso['detalle'])
        self.filas['conexion_tiktok_tramite_revision_app'] = json.dumps({'estado': cx.APROBADO, 'fecha': '2026-11-02'})
        paso = cx._paso_live_tiktok(dict(self.filas), cx.TIKTOK_PRODUCCION)
        self.assertEqual(paso['estado'], 'aviso')
        self.assertIn('Confirmado a mano antes el 02/11/2026, sin comprobar', paso['detalle'])
        self.filas[cp.llave('tiktok')] = json.dumps({'revision_app': {
            'resultado': cp.SIN_COMPROBAR, 'texto': 'TikTok no respondió.',
            'fecha': datetime.now().isoformat(timespec='seconds')}})
        paso = cx._paso_live_tiktok(dict(self.filas), cx.TIKTOK_PRODUCCION)
        self.assertEqual(paso['estado'], 'aviso')
        self.assertIn('TikTok no respondió. (Consultado el', paso['detalle'])
        self.assertNotIn('a mano', paso['detalle'])
        self.assertEqual(self.llamadas, [])

    def test_una_marca_a_mano_vieja_queda_gris_y_no_cuenta(self):
        self.cargar_tiktok()
        self.filas['conexion_tiktok_tramite_revision_app'] = json.dumps({'estado': cx.APROBADO, 'fecha': '2026-11-02'})
        red = cx.red_para_pantalla('tiktok')
        item = next(i for i in red['comprobacion'] if i['paso'] == 'revision_app')
        self.assertEqual((item['estado'], item['estado_texto'], item['insignia']),
                         ('aviso', 'Sin comprobar', 'bg-secondary'))
        self.assertNotIn('a mano', item['detalle'])
        self.assertTrue(item['mano_antes'].startswith('Confirmado a mano antes, sin comprobar: pulsa «Comprobar».'))
        self.assertIn('No cuenta como listo', item['mano_antes'])
        html = render_to_string('seguridad/conexiones/_paso_comprobar.html', {'item': item, 'red': {'clave': 'tiktok'}})
        self.assertIn('<span data-cx-paso-texto>Confirmado a mano antes, sin comprobar', html)
        self.assertNotIn('Sin comprobar todavía', html)
        self.filas[cp.llave('tiktok')] = json.dumps({'revision_app': {
            'resultado': cp.COMPROBADO, 'texto': 'ok', 'fecha': datetime.now().isoformat(timespec='seconds')}})
        item = next(i for i in cx.red_para_pantalla('tiktok')['comprobacion'] if i['paso'] == 'revision_app')
        self.assertEqual((item['estado'], item['verificado']), ('ok', 'sistema'))

    def test_no_se_pudo_comprobar_nunca_es_listo(self):
        self.cargar_tiktok()
        ahora = datetime.now().isoformat(timespec='seconds')
        for red, paso in (('tiktok', 'revision_app'), ('youtube', 'verificacion_app'), ('linkedin', 'nivel_estandar')):
            for marca in (cx.APROBADO, cx.EN_REVISION, None):
                esperado = ('aviso', 'No se pudo comprobar', 'bg-warning text-dark')
                self.filas.pop(f'conexion_{red}_tramite_{paso}', None)
                if marca:
                    self.filas[f'conexion_{red}_tramite_{paso}'] = json.dumps({'estado': marca, 'fecha': '2026-11-02'})
                self.filas[cp.llave(red)] = json.dumps({paso: {'resultado': cp.SIN_COMPROBAR, 'texto': 'Sin red.',
                                                               'fecha': ahora}})
                red_pantalla = cx.red_para_pantalla(red)
                item = next(i for i in red_pantalla['comprobacion'] if i['paso'] == paso)
                self.assertEqual((item['estado'], item['estado_texto'], item['insignia']), esperado, (red, marca))
                self.assertEqual(item['verificado'], '', (red, marca))
                html = render_to_string('seguridad/conexiones/_paso_comprobar.html', {'item': item, 'red': red_pantalla})
                self.assertIn('Consultado por el sistema el', html)
                self.assertNotIn('Comprobado por el sistema', html)
                self.assertNotIn('a mano', html + item['detalle'], (red, marca))
                self.assertEqual(html.count('No se pudo comprobar'), 0, (red, marca))
                self.assertIn('<b data-cx-paso-titulo></b> <span data-cx-paso-texto>Sin red.</span>', html)


class TikTokAuditoriaTest(Base):
    def evidencia(self, publica=None, rechazo=None, privadas=0):
        return mock.patch.object(cp, '_evidencia_auditoria', return_value=(publica, rechazo, privadas))

    def test_lo_mas_reciente_manda_y_no_llama_a_tiktok(self):
        antes, despues = datetime(2026, 12, 1, 10), datetime(2026, 12, 5, 9)
        with self.evidencia(publica=despues, rechazo=antes):
            cuerpo = self.comprobar('tiktok', 'auditoria_publicacion')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        self.assertIn('la publicación del 05/12/2026 salió pública', cuerpo['texto'])
        cache.clear()
        with self.evidencia(publica=antes, rechazo=despues):
            cuerpo = self.comprobar('tiktok', 'auditoria_publicacion')
        self.assertEqual(cuerpo['resultado'], cp.NO_LISTO)
        self.assertIn('unaudited_client_can_only_post_to_private_accounts el 05/12/2026', cuerpo['texto'])
        with self.evidencia(privadas=2):
            cuerpo = self.comprobar('tiktok', 'auditoria_publicacion')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('2 publicaciones con «Todo el mundo» salieron sin id público', cuerpo['texto'])
        self.assertEqual(self.llamadas, [])
        self.get.assert_not_called()
        self.request.assert_not_called()

    def test_un_fallo_de_la_base_queda_sin_comprobar(self):
        with mock.patch.object(cp, '_evidencia_auditoria', side_effect=RuntimeError('x')):
            cuerpo = self.comprobar('tiktok', 'auditoria_publicacion')
        self.assertEqual((cuerpo['resultado'], cuerpo['texto']),
                         (cp.SIN_COMPROBAR, 'Falló la consulta en el servidor. Vuelve a intentarlo.'))


class MetaTest(Base):
    def setUp(self):
        super().setUp()
        self.fila_meta.business_id = '998877665544332'
        self.fila_meta.system_user_token = TOKEN_SISTEMA
        self.graph = {
            '/998877665544332': respuesta_http(200, {'verification_status': 'verified', 'id': '998877665544332'}),
            f'/{APP_ID}/permissions': respuesta_http(200, {'data': [
                {'permission': p['nombre'], 'status': 'live'} for p in pm.CATALOGO]}),
            f'/{APP_ID}/roles': respuesta_http(200, {'data': [{'app_id': APP_ID, 'user': '111', 'role': 'administrators'}]}),
            f'/{APP_ID}/accounts': respuesta_http(200, {'data': [{'id': '333'}]}),
        }
        self.depuraciones = {TOKEN_ADMIN: depurado('111', 'PAGE'), TOKEN_PAGINA: depurado('222')}
        self.admin = cuenta_meta(propia=True, token=TOKEN_ADMIN, nombre='Página Admin')

    def test_verificacion_del_negocio_directa(self):
        cuerpo = self.comprobar('meta', 'verificacion_negocio')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        self.assertIn('verification_status: verified', cuerpo['texto'])
        self.assertEqual(self.llamadas, [('meta', '/998877665544332')])
        self.assertEqual(self.get.call_args[1]['params']['fields'], 'verification_status')
        cache.clear()
        self.graph['/998877665544332'] = respuesta_http(200, {'verification_status': 'pending'})
        self.assertEqual(self.comprobar('meta', 'verificacion_negocio')['resultado'], cp.NO_LISTO)
        cache.clear()
        self.fila_meta.system_user_token = ''
        self.llamadas.clear()
        cuerpo = self.comprobar('meta', 'verificacion_negocio')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('hace falta el System User Token en Credenciales', cuerpo['texto'])
        self.assertEqual(self.llamadas, [])

    def test_acceso_avanzado_directo(self):
        cuerpo = self.comprobar('meta', 'acceso_avanzado')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        requeridos = [p['nombre'] for p in pm.CATALOGO if not p['opcional']]
        self.assertIn(f'los {len(requeridos)} permisos que usan tus clientes están aprobados', cuerpo['texto'])
        self.assertEqual(self.get.call_args[1]['params']['access_token'], f'{APP_ID}|{SECRETO_META}')
        cache.clear()
        self.graph[f'/{APP_ID}/permissions'] = respuesta_http(200, {'data': [
            {'permission': p, 'status': 'unapproved' if p == 'pages_messaging' else 'live'} for p in requeridos]})
        cuerpo = self.comprobar('meta', 'acceso_avanzado')
        self.assertEqual(cuerpo['resultado'], cp.NO_LISTO)
        self.assertIn(f'1 de {len(requeridos)} permisos', cuerpo['texto'])
        self.assertEqual(cuerpo['lista'], ['pages_messaging'])
        self.assertEqual(json.loads(self.filas[cp.llave('meta')])['acceso_avanzado']['lista'], ['pages_messaging'])
        cache.clear()
        self.graph[f'/{APP_ID}/permissions'] = requests.Timeout('x')
        self.assertEqual(self.comprobar('meta', 'acceso_avanzado')['resultado'], cp.SIN_COMPROBAR)

    def test_modo_live_deducido_de_alguien_sin_rol(self):
        self.cuentas_meta.return_value = [cuenta_meta('sistema', True, TOKEN_SISTEMA), self.admin, cuenta_meta()]
        cuerpo = self.comprobar('meta', 'app_publicada')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        self.assertIn('la cuenta «Página Demo» de un cliente la autorizó una persona sin rol', cuerpo['texto'])
        self.assertIn('si a esa persona le quitaron el rol después de conectar, esto no vale', cuerpo['texto'])
        self.assertEqual(self.llamadas, [('meta', f'/{APP_ID}/roles'), ('meta', f'/{APP_ID}/accounts'),
                                         ('meta', '/debug_token'), ('meta', '/debug_token')])
        self.assertNotIn(TOKEN_SISTEMA, json.dumps([c[1] for c in self.get.call_args_list]))
        self.assertEqual(self.get.call_args_list[1][1]['params']['fields'], 'id')

    def test_tokens_del_sistema_o_manuales_no_prueban_nada(self):
        self.depuraciones[TOKEN_PAGINA] = depurado('222', 'SYSTEM_USER')
        self.cuentas_meta.return_value = [self.admin, cuenta_meta('whatsapp')]
        self.assertEqual(self.comprobar('meta', 'app_publicada')['resultado'], cp.SIN_COMPROBAR)
        for tipo in ('APP', ''):
            cache.clear()
            self.depuraciones[TOKEN_PAGINA] = depurado('222', tipo)
            self.assertEqual(self.comprobar('meta', 'app_publicada')['resultado'], cp.SIN_COMPROBAR, tipo)
        cache.clear()
        self.depuraciones[TOKEN_PAGINA] = depurado('222')
        self.cuentas_meta.return_value = [self.admin, cuenta_meta('whatsapp', manual=True)]
        self.llamadas.clear()
        cuerpo = self.comprobar('meta', 'app_publicada')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('solo una cuenta de un cliente puede probar el modo Live', cuerpo['texto'])
        self.assertEqual(self.llamadas, [])

    def test_una_cuenta_de_la_administracion_nunca_prueba_el_modo_live(self):
        pegada = cuenta_meta(propia=True, token=TOKEN_PAGINA, nombre='Página pegada a mano')
        self.depuraciones[TOKEN_PAGINA] = depurado('777', 'PAGE')
        for cuentas in ([pegada], [self.admin, pegada], [self.admin, pegada, cuenta_meta(token=TOKEN_SISTEMA)]):
            cache.clear()
            self.depuraciones[TOKEN_SISTEMA] = depurado('111')
            self.cuentas_meta.return_value = cuentas
            cuerpo = self.comprobar('meta', 'app_publicada')
            self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR, [c['nombre'] for c in cuentas])
            self.assertNotIn('Página pegada a mano', cuerpo['texto'])

    def test_no_empieza_lecturas_despues_del_plazo(self):
        self.cuentas_meta.return_value = [self.admin, cuenta_meta()]
        relojes = iter([0, 0, cp.PLAZO_META_LIVE_SEG + 1])
        with mock.patch('time.monotonic', side_effect=lambda: next(relojes, 99)):
            cuerpo = self.comprobar('meta', 'app_publicada')
        self.assertEqual((cuerpo['resultado'], cuerpo['texto']),
                         (cp.SIN_COMPROBAR, 'Meta tardó demasiado en responder. Vuelve a intentarlo en unos minutos.'))
        self.assertNotIn(('meta', '/debug_token'), self.llamadas)
        self.assertLess(cp.PLAZO_META_LIVE_SEG + sum(cx.TIEMPO_MAXIMO), 20)

    def test_sin_prueba_de_que_los_ids_son_comparables_no_se_deduce(self):
        for admin in (None, depurado('999', 'PAGE'), depurado('111', 'SYSTEM_USER')):
            cache.clear()
            if admin is None:
                self.cuentas_meta.return_value = [cuenta_meta()]
            else:
                self.depuraciones[TOKEN_ADMIN] = admin
                self.cuentas_meta.return_value = [self.admin, cuenta_meta()]
            cuerpo = self.comprobar('meta', 'app_publicada')
            self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR, admin)
            self.assertIn('Meta da el mismo id en /roles y en debug_token', cuerpo['texto'])

    def test_un_usuario_de_prueba_no_prueba_el_modo_live(self):
        self.depuraciones[TOKEN_PAGINA] = depurado('333')
        self.cuentas_meta.return_value = [self.admin, cuenta_meta()]
        cuerpo = self.comprobar('meta', 'app_publicada')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('usuarios de prueba', cuerpo['texto'])

    def test_modo_live_sin_evidencia_no_se_afirma(self):
        casos = (
            ('/debug_token', depurado('111')),
            ('/debug_token', depurado('222', app_id='555')),
            ('/debug_token', depurado('222', valido=False)),
            (f'/{APP_ID}/roles', respuesta_http(200, {'data': [{'user': '111'}], 'paging': {'next': 'https://x'}})),
            (f'/{APP_ID}/roles', respuesta_http(400, {'error': {'message': TOKEN_PAGINA}})),
            (f'/{APP_ID}/accounts', respuesta_http(400, {'error': {'message': 'x'}})),
        )
        self.cuentas_meta.return_value = [self.admin, cuenta_meta()]
        for ruta, respuesta in casos:
            cache.clear()
            if ruta == '/debug_token':
                original = self.depuraciones[TOKEN_PAGINA]
                self.depuraciones[TOKEN_PAGINA] = respuesta
            else:
                original = self.graph[ruta]
                self.graph[ruta] = respuesta
            self.assertEqual(self.comprobar('meta', 'app_publicada')['resultado'], cp.SIN_COMPROBAR, ruta)
            if ruta == '/debug_token':
                self.depuraciones[TOKEN_PAGINA] = original
            else:
                self.graph[ruta] = original
        cache.clear()
        self.cuentas_meta.return_value = []
        self.llamadas.clear()
        cuerpo = self.comprobar('meta', 'app_publicada')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertEqual(self.llamadas, [])

    def test_url_de_retorno_deducida_sin_llamar_a_meta(self):
        self.filas[em.LLAVE_UN_CLIC] = '2026-11-28T10:00:00'
        cuerpo = self.comprobar('meta', 'urls_registradas')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        self.assertIn('la URL de retorno /whatsapp/meta/oauth/callback/ (la conexión de un clic de WhatsApp, 28/11/2026)',
                      cuerpo['texto'])
        self.assertIn('no prueba los «Allowed domains»', cuerpo['texto'])
        self.filas['conexion_meta_config_paginas'] = '123456789012'
        cuerpo = self.comprobar('meta', 'urls_registradas')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn(f'Sin confirmar todavía: {cx.RUTA_RETORNO_PAGINAS} (Facebook e Instagram)', cuerpo['texto'])
        self.fila_meta.config_id = ''
        del self.filas['conexion_meta_config_paginas']
        self.assertIn('Todavía no hay un Config ID cargado', self.comprobar('meta', 'urls_registradas')['texto'])
        self.assertEqual(self.llamadas, [])

    def test_sin_app_no_pregunta(self):
        self.meta = (self.fila_meta, '', '', 'pantalla')
        for paso in ('acceso_avanzado', 'app_publicada'):
            cuerpo = self.comprobar('meta', paso)
            self.assertEqual((cuerpo['resultado'], cuerpo['texto']), (cp.SIN_COMPROBAR, cp.SIN_APP_META), paso)
        self.assertEqual(self.llamadas, [])

    def test_comprobar_corre_fuera_de_la_transaccion(self):
        abierta = {'si': False}
        dentro = []

        @contextmanager
        def atomic(*_a, **_k):
            abierta['si'] = True
            try:
                yield
            finally:
                abierta['si'] = False

        anterior = self.get.side_effect
        self.get.side_effect = lambda url, **o: dentro.append(abierta['si']) or anterior(url, **o)
        with mock.patch.object(vista, 'transaction', SimpleNamespace(atomic=atomic)), \
                mock.patch.object(cp, 'transaction', SimpleNamespace(atomic=atomic)):
            self.comprobar('meta', 'acceso_avanzado')
        self.assertEqual(dentro, [False])

    def test_fallo_al_guardar_responde_500_generico(self):
        with mock.patch.object(cx, '_guardar_fila', side_effect=RuntimeError(TOKEN_SISTEMA)):
            cuerpo = self.comprobar('meta', 'verificacion_negocio', estado=500)
        self.assertEqual(cuerpo['message'], 'No se pudo completar la prueba. Vuelve a intentarlo.')

    def test_ningun_tramite_de_meta_ni_de_tiktok_se_marca(self):
        for red in ('meta', 'tiktok'):
            for definido in cx._DEFINICION[red]['tramites']:
                for datos in ({'action': 'marcar_paso', 'paso': definido['clave'], 'hecho': '1'},
                              {'action': 'guardar_tramite', 'tramite': definido['clave'], 'estado': cx.APROBADO}):
                    respuesta, cuerpo = self.responder({**datos, 'red': red})
                    self.assertEqual(respuesta.status_code, 400, (red, datos, cuerpo))
        self.assertEqual(self.filas, {})
        self.assertEqual(self.llamadas, [])

    def test_cliente_no_comprueba(self):
        respuesta, _cuerpo = self.responder({'action': 'comprobar_paso', 'red': 'meta', 'paso': 'acceso_avanzado'},
                                            perfil=perfiles.CLIENTE)
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.llamadas, [])

    def test_app_review_pinta_todos_los_permisos_sin_cortar(self):
        requeridos = [p['nombre'] for p in pm.CATALOGO if not p['opcional']]
        self.graph[f'/{APP_ID}/permissions'] = respuesta_http(200, {'data': [
            {'permission': p, 'status': 'unapproved'} for p in requeridos]})
        cuerpo = self.comprobar('meta', 'acceso_avanzado')
        self.assertEqual(cuerpo['lista'], requeridos)
        self.assertLessEqual(len(cuerpo['texto']), cp.LARGO_RESULTADO)
        red = cx.red_para_pantalla('meta')
        html = render_to_string('seguridad/conexiones/_red.html',
                                {'red': red, 'ruta': RUTA, 'hoy': date.today().isoformat()})
        for nombre in requeridos:
            self.assertIn(f'<span class="cx-chip cx-chip-falta">{nombre}</span>', html)
        self.assertIn('Sin aprobar, en la práctica: mientras la app esté en modo Development solo se conectan las '
                      'personas con un rol en la app', html)
        self.assertEqual(html.count('cx-practica'), 1)

    def test_un_texto_viejo_cortado_no_parte_una_palabra(self):
        viejo = ('Meta dice que 9 de 12 permisos no están aprobados: ' + ', '.join(['instagram_manage_messages'] * 20))
        self.filas[cp.llave('meta')] = json.dumps({'acceso_avanzado': {
            'resultado': cp.NO_LISTO, 'texto': viejo[:cp.LARGO_ANTERIOR],
            'fecha': datetime.now().isoformat(timespec='seconds')}})
        avanzado = next(t for t in cx.red_para_pantalla('meta')['tramites_meta'] if t['paso'] == 'acceso_avanzado')
        texto = avanzado['resultado']['texto']
        self.assertTrue(texto.endswith('instagram_manage_messages…'), texto)
        self.assertEqual(cp._corto('uno dos tres', 7), 'uno dos…')
        self.assertEqual(cp._corto('uno dos', 20), 'uno dos')
        self.assertEqual(cp._lista(['a', 3, '', 'b']), ['a', 'b'])
        self.assertEqual(cp._lista('a,b'), [])

    def test_con_un_resultado_la_marca_a_mano_de_antes_no_se_menciona(self):
        self.filas['conexion_meta_tramite_verificacion_negocio'] = json.dumps({'estado': cx.APROBADO,
                                                                                'fecha': '2026-11-02'})
        item = next(t for t in cx.red_para_pantalla('meta')['tramites_meta'] if t['paso'] == 'verificacion_negocio')
        self.assertEqual((item['estado_texto'], item['mano_antes'][:24]), (cp.MANO_ANTES, 'Confirmado a mano antes,'))
        cuerpo = self.comprobar('meta', 'verificacion_negocio')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        red = cx.red_para_pantalla('meta')
        item = next(t for t in red['tramites_meta'] if t['paso'] == 'verificacion_negocio')
        html = render_to_string('seguridad/conexiones/_red.html',
                                {'red': red, 'ruta': RUTA, 'hoy': date.today().isoformat()})
        self.assertEqual((item['estado_texto'], item['mano_antes']), ('Listo', ''))
        self.assertNotIn('Confirmado a mano antes', html)
        self.assertIn('<b data-cx-paso-titulo>Comprobado:</b>', html)

    def test_la_pestana_estado_de_meta_tiene_comprobar_y_no_casillas(self):
        self.filas[cp.llave('meta')] = json.dumps({'acceso_avanzado': {
            'resultado': cp.NO_LISTO, 'texto': 'Meta dice que 1 de 9 permisos no están aprobados.',
            'fecha': datetime.now().isoformat(timespec='seconds')}})
        red = cx.red_para_pantalla('meta')
        html = render_to_string('seguridad/conexiones/_red.html',
                                {'red': red, 'ruta': RUTA, 'hoy': date.today().isoformat()})
        self.assertEqual(html.count('data-cx-paso-red="meta"'), 4)
        for paso in ('urls_registradas', 'verificacion_negocio', 'acceso_avanzado', 'app_publicada'):
            self.assertIn(f'data-cx-comprobar-paso="{paso}"', html)
        self.assertIn('Comprobar los 4 trámites', html)
        self.assertEqual(html.count('<div class="col-12 col-sm-auto order-first order-sm-last">\n'
                                    '                            <span class="badge'), 4)
        self.assertEqual(html.count('data-cx-insignia>'), 4)
        self.assertIn('Permisos aprobados en App Review', html)
        self.assertNotIn('Acceso avanzado aprobado', html)
        self.assertIn('Meta dice que 1 de 9 permisos no están aprobados.', html)
        avanzado = next(t for t in red['tramites_meta'] if t['paso'] == 'acceso_avanzado')
        self.assertEqual((avanzado['estado'], avanzado['verificado']), ('falta', ''))
        for prohibido in ('Marcar como hecho', 'guardar_tramite', 'cx-casilla', 'btn-outline', 'style='):
            self.assertNotIn(prohibido, html)
        self.assertEqual(self.llamadas, [])


class EvidenciaAuditoriaConBaseTest(TestCase):
    """`_evidencia_auditoria` con la base SQLite en memoria: solo `FalloPermisoRed` (los destinos del Planificador
    necesitan `SesionWhatsApp`, cuya tabla no se puede crear en esta base: falta la columna `cerrar_al_agradecer`)."""

    @classmethod
    def setUpClass(cls):
        from whatsapp.test_cuentas_oauth import base_en_memoria
        base_en_memoria()
        super().setUpClass()

    def test_el_rechazo_sale_de_los_fallos_registrados(self):
        from seguridad.models import FalloPermisoRed
        self.assertEqual(cp._evidencia_auditoria(), (None, None, 0))
        FalloPermisoRed.objects.create(red='tiktok', codigo=f'403 {cp.CODIGO_SIN_AUDITAR}', fecha=datetime(2026, 12, 3, 8))
        FalloPermisoRed.objects.create(red='tiktok', codigo='scope_not_authorized', fecha=datetime(2026, 12, 6, 8))
        FalloPermisoRed.objects.create(red='linkedin', codigo=cp.CODIGO_SIN_AUDITAR, fecha=datetime(2026, 12, 7, 8))
        self.assertEqual(cp._evidencia_auditoria(), (None, datetime(2026, 12, 3, 8), 0))
        estado, texto = cp._tiktok_auditoria('tiktok', {})
        self.assertEqual(estado, cp.NO_LISTO)
        self.assertIn('el 03/12/2026', texto)
