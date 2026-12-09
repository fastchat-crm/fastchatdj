"""Pruebas de los permisos uno por uno de TikTok, LinkedIn y YouTube (seguridad/permisos_redes.py), del traductor único
de errores de permisos y de «Fallos recientes por permisos» (seguridad/fallos_permisos.py).

Sin llamadas reales a las redes (`requests.request` simulado) ni Redis real. Las de la vista y las plantillas usan la
base cortada de seguridad/test_conexiones.py; las del registro, la SQLite en memoria. Uso (dentro del árbol):

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python correr_pruebas.py \
        seguridad.test_permisos_redes
"""
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase

from seguridad import conexiones as cx
from seguridad import fallos_permisos as fp
from seguridad import perfiles
from seguridad import permisos_redes as pr
from seguridad import test_conexiones as base
from whatsapp.cuentas_oauth import ErrorRed

BASE = Path(settings.BASE_DIR)
TOKEN = 'ya29.tokenDeCuentaDePrueba000000000000zQ'
YOUTUBE = 'https://www.googleapis.com/auth/youtube.force-ssl'


class Respuesta:
    def __init__(self, estado=200, cuerpo=None):
        self.status_code = estado
        self._cuerpo = cuerpo if cuerpo is not None else {}
        self.headers = {}

    def json(self):
        return self._cuerpo


def cuenta(red, scopes='', propia=True, nombre='Cuenta de prueba'):
    usuario = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=propia, pk=5)
    sesion = SimpleNamespace(usuario=usuario, usuario_id=5)
    return SimpleNamespace(red=red, access_token=TOKEN, refresh_token='', scopes=scopes, cuenta_nombre=nombre,
                           cuenta_usuario='', cuenta_id='urn:li:organization:123' if red == 'linkedin' else 'UC123',
                           sesion=sesion, sesion_id=44, datos={}, token_expira_en=None)


def solo_traducir(red, error=None, estado=None, permiso='', traduccion=None, **_extra):
    traduccion = traduccion or fp.traducir(red, error, estado, permiso)
    return traduccion if traduccion['es_permiso'] else None


class TraductorTest(SimpleTestCase):
    def setUp(self):
        self.filas = {}
        parche = mock.patch.object(cx, '_filas', side_effect=lambda: dict(self.filas))
        parche.start()
        self.addCleanup(parche.stop)

    def test_meta_200_dice_el_permiso_a_quien_le_toca_y_el_siguiente_paso(self):
        error = {'error': {'code': 200, 'error_subcode': 2069007, 'fbtrace_id': 'AtrazaSecreta',
                           'message': f'(#200) Requires pages_read_engagement permission access_token={TOKEN}'}}
        t = fp.traducir('meta', error)
        self.assertTrue(t['es_permiso'])
        self.assertEqual((t['permiso'], t['codigo'], t['quien']), ('pages_read_engagement', 'Graph 200/2069007',
                                                                   fp.PLATAFORMA))
        self.assertIn('App Review', t['siguiente'])
        self.assertIn('Requires pages_read_engagement permission', t['mensaje'])
        for prohibido in (TOKEN, 'AtrazaSecreta'):
            self.assertNotIn(prohibido, t['mensaje'])
        self.filas['conexion_meta_permisos'] = json.dumps({'app': {'pages_read_engagement': 'aprobado'}})
        self.assertEqual(fp.traducir('meta', error)['quien'], fp.CLIENTE)
        self.filas['conexion_meta_permisos'] = json.dumps({'app': {'pages_read_engagement': 'sin_aprobar'}})
        self.assertIn('Pide el Acceso avanzado', fp.traducir('meta', error)['siguiente'])

    def test_meta_10_190_y_lo_que_no_es_de_permisos(self):
        self.assertTrue(fp.traducir('meta', {'code': 10, 'message': 'Application does not have permission'})['es_permiso'])
        token = fp.traducir('meta', {'error': {'code': 190, 'error_subcode': 460}})
        self.assertEqual((token['quien'], token['codigo']), (fp.CLIENTE, 'Graph 190/460'))
        self.assertIn('contraseña', token['siguiente'])
        for otro in ({'code': 100}, {'code': 4}, {}, 'texto suelto', None):
            self.assertFalse(fp.traducir('meta', otro)['es_permiso'], otro)

    def test_tiktok(self):
        t = fp.traducir('tiktok', {'error': {'code': 'scope_not_authorized', 'message': 'no scope'}}, 401, 'video.list')
        self.assertEqual((t['quien'], t['codigo'], t['permiso']), (fp.CLIENTE, '401 scope_not_authorized', 'video.list'))
        self.assertIn('Reconectar', t['siguiente'])
        self.assertIn('video.list', t['siguiente'])
        self.assertTrue(fp.traducir('tiktok', {'error': {'code': 'access_token_invalid'}}, 401)['es_permiso'])
        self.assertTrue(fp.traducir('tiktok', {'error': {'code': 'scope_permission_missed'}}, 400)['es_permiso'])
        self.assertFalse(fp.traducir('tiktok', {'error': {'code': 'rate_limit_exceeded'}}, 429)['es_permiso'])

    def test_google(self):
        def cuerpo(motivo):
            return {'error': {'code': 403, 'message': 'Request had insufficient authentication scopes.',
                              'errors': [{'reason': motivo}]}}
        t = fp.traducir('youtube', cuerpo('insufficientPermissions'), 403, YOUTUBE)
        self.assertEqual((t['quien'], t['codigo']), (fp.CLIENTE, '403 insufficientPermissions'))
        self.assertEqual(t['mensaje'], 'Request had insufficient authentication scopes.')
        self.assertIn('casilla de YouTube', t['siguiente'])
        self.assertTrue(fp.traducir('youtube', cuerpo('forbidden'), 403)['es_permiso'])
        self.assertIn('Reconectar', fp.traducir('youtube', cuerpo('authError'), 401)['siguiente'])
        self.assertFalse(fp.traducir('youtube', cuerpo('quotaExceeded'), 403)['es_permiso'])

    def test_linkedin(self):
        cuerpo = {'status': 403, 'serviceErrorCode': 100, 'code': 'ACCESS_DENIED',
                  'message': 'Not enough permissions to access: partnerApiPostsExternal.CREATE.20261101'}
        t = fp.traducir('linkedin', cuerpo, 403, 'w_organization_social')
        self.assertEqual((t['quien'], t['codigo']), (fp.PLATAFORMA, '403 ACCESS_DENIED'))
        self.assertIn('Not enough permissions', t['mensaje'])
        self.filas['conexion_linkedin_permisos_revision'] = json.dumps({'w_organization_social': {'estado': 'aprobado'}})
        self.assertEqual(fp.traducir('linkedin', cuerpo, 403, 'w_organization_social')['quien'], fp.CLIENTE)
        self.assertEqual(fp.traducir('linkedin', {}, 401)['quien'], fp.CLIENTE)
        self.assertFalse(fp.traducir('linkedin', {}, 429)['es_permiso'])

    def test_linkedin_403_con_el_scope_en_el_token_le_toca_al_cliente(self):
        cuerpo = {'status': 403, 'code': 'ACCESS_DENIED', 'message': 'Not enough permissions to access: posts'}
        t = fp.traducir('linkedin', cuerpo, 403, 'r_organization_social', 'rw_organization_admin,r_organization_social')
        self.assertEqual(t['quien'], fp.CLIENTE)
        self.assertIn('ya no administra la página', t['siguiente'])
        self.assertEqual(fp.traducir('linkedin', cuerpo, 403, 'r_organization_social', 'rw_organization_admin')['quien'],
                         fp.PLATAFORMA)
        guardado = {'red': 'linkedin', 'codigo': '403 ACCESS_DENIED', 'permiso': 'r_organization_social'}
        self.assertEqual(fp.traducir_guardado({**guardado, 'quien': fp.CLIENTE})['quien'], fp.CLIENTE)
        self.assertEqual(fp.traducir_guardado({**guardado, 'quien': fp.PLATAFORMA})['quien'], fp.PLATAFORMA)

    def test_el_mensaje_queda_casi_exacto_sin_secretos_ni_datos_personales(self):
        self.assertEqual(fp._limpio('Error validating access token: The session has been invalidated.'),
                         'Error validating access token: The session has been invalidated.')
        texto = fp._limpio('{"message": "x", "fbtrace_id": "AbC-12_3"} User 100012345678901 has not authorized; '
                           f'mail ana.ruiz@ejemplo.com access_token={TOKEN} EAAB{"x" * 40} Bearer abc.def')
        for prohibido in ('AbC-12_3', '100012345678901', 'ana.ruiz@ejemplo.com', TOKEN, 'EAAB', 'abc.def'):
            self.assertNotIn(prohibido, texto)
        self.assertIn('"fbtrace_id": "***"', texto)
        self.assertIn('User *** has not authorized', texto)

    def test_clasificacion_ampliada(self):
        for subcodigo in fp.SUBCODIGOS_VENTANA_META:
            self.assertFalse(fp.traducir('meta', {'code': 10, 'error_subcode': subcodigo})['es_permiso'], subcodigo)
        self.assertTrue(fp.traducir('meta', {'code': 10, 'error_subcode': 2069007})['es_permiso'])
        auditoria = fp.traducir('tiktok', {'error': {'code': 'unaudited_client_can_only_post_to_private_accounts'}},
                                403, 'video.publish')
        self.assertEqual(auditoria['quien'], fp.PLATAFORMA)
        self.assertIn('auditoría', auditoria['siguiente'])
        prohibido = fp.traducir('youtube', {'error': {'errors': [{'reason': 'forbidden'}]}}, 403)
        self.assertIn('puede que el video no sea de este canal', prohibido['siguiente'])

    def test_lo_guardado_se_traduce_igual(self):
        for fila in ({'red': 'meta', 'codigo': 'Graph 200/2069007', 'permiso': 'pages_messaging'},
                     {'red': 'tiktok', 'codigo': '401 scope_not_authorized', 'permiso': 'video.list'},
                     {'red': 'youtube', 'codigo': '403 insufficientPermissions', 'permiso': 'youtube.force-ssl'},
                     {'red': 'linkedin', 'codigo': '401', 'permiso': ''},
                     {'red': 'youtube', 'codigo': fp.CODIGO_SIN_CONCEDER, 'permiso': 'youtube.force-ssl'}):
            traduccion = fp.traducir_guardado(fila)
            self.assertTrue(traduccion['es_permiso'], fila)
            self.assertTrue(traduccion['siguiente'], fila)


class EstadoTest(SimpleTestCase):
    def comprobacion(self, resultado, dias=0):
        return {'resultado': resultado, 'vigente': dias < pr.VIGENCIA_DIAS, 'quien': 'Ana', 'cuenta': '@sol',
                'fecha': datetime.now() - timedelta(days=dias)}

    def test_orden_de_las_fuentes(self):
        cuentas = [{'scopes': {'video.list'}, 'nombre': '@sol'}, {'scopes': {'user.info.basic'}, 'nombre': '@luna'}]
        estado, fuente = pr.estado_de(self.comprobacion(pr.CORRECTO), cuentas, 'video.publish', None, False)
        self.assertEqual(estado, pr.CONCEDIDO)
        self.assertIn('Comprobado con la red', fuente)
        self.assertIn('por Ana con @sol', fuente)
        estado, fuente = pr.estado_de(self.comprobacion(pr.CORRECTO, dias=40), cuentas, 'video.list', None, False)
        self.assertEqual(estado, pr.NO_CONCEDIDO)
        self.assertIn('Falta en 1 de 2 cuentas conectadas: @luna', fuente)
        self.assertEqual(pr.estado_de(None, cuentas[:1], 'video.list', None, False)[0], pr.CONCEDIDO)
        revision = {'estado': 'en_revision', 'texto': 'En revisión', 'fecha': date(2026, 12, 1), 'quien': 'Ana'}
        estado, fuente = pr.estado_de(None, [], 'video.list', revision, False)
        self.assertEqual(estado, pr.EN_REVISION)
        self.assertIn('marcada a mano', fuente)
        self.assertEqual(pr.estado_de(None, [], 'video.list', None, True)[0], pr.NO_APLICA)
        self.assertEqual(pr.estado_de(None, [{'scopes': set(), 'nombre': ''}], 'video.list', None, False)[0],
                         pr.DESCONOCIDO)

    def test_la_lista_sale_de_las_constantes_del_inicio_de_sesion(self):
        from linkedin.oauth import PERMISOS as LINKEDIN
        from tiktok.oauth import PERMISOS as TIKTOK
        from youtube.oauth import PERMISOS as GOOGLE
        self.assertEqual((pr.permisos_de('tiktok'), pr.permisos_de('linkedin'), pr.permisos_de('youtube')),
                         (TIKTOK, LINKEDIN, GOOGLE))
        for red in pr.REDES:
            for permiso in pr.permisos_de(red):
                self.assertTrue(pr.USO.get((red, permiso)), (red, permiso))
                self.assertRegex(pr.clave(permiso), r'^[a-z_]+$')
                self.assertEqual(pr.por_clave(red, pr.clave(permiso)), permiso)


class ConRed(base.SinBase):
    """Base cortada, una cuenta conectada simulada y la red simulada (solo lecturas permitidas)."""
    LECTURAS = ('GET https://oauth2.googleapis.com/tokeninfo', 'GET https://www.googleapis.com/youtube/v3/channels',
                'POST https://www.linkedin.com/oauth/v2/introspectToken',
                'GET https://api.linkedin.com/rest/organizationAcls', 'GET https://api.linkedin.com/rest/organizations',
                'GET https://api.linkedin.com/rest/posts', 'GET https://open.tiktokapis.com/v2/user/info/',
                'POST https://open.tiktokapis.com/v2/video/list/',
                'POST https://open.tiktokapis.com/v2/post/publish/creator_info/query/')

    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(pr, 'transaction', base.SIN_TRANSACCION))
        self.parchear(mock.patch.object(pr, 'freno', return_value=True))
        self.parchear(mock.patch('whatsapp.cuentas_oauth.token_vigente', side_effect=lambda c: c.access_token))
        self.parchear(mock.patch('whatsapp.cuentas_oauth.credenciales',
                                 return_value={'client_id': 'cliente-123', 'client_secret': 'secretoDeLaApp000'}))
        self.registrar = self.parchear(mock.patch.object(fp, 'registrar', side_effect=solo_traducir))
        self.cuenta = None
        self.parchear(mock.patch.object(pr, 'cuenta_para', side_effect=lambda red: self.cuenta))
        self.respuestas = {}
        self.llamadas = []
        self.parchear(mock.patch('requests.request', side_effect=self.red))

    def red(self, metodo, url, **opciones):
        self.llamadas.append((metodo, url, opciones))
        self.assertIs(opciones.get('allow_redirects'), False)
        self.assertTrue(any(f'{metodo} {url}'.startswith(lectura) for lectura in self.LECTURAS), f'{metodo} {url}')
        for prefijo, respuesta in self.respuestas.items():
            if f'{metodo} {url}'.startswith(prefijo):
                return respuesta
        return Respuesta(200, {})


class ComprobarTest(ConRed):
    def test_youtube_lee_los_scopes_y_el_canal_con_una_unidad(self):
        self.cuenta = cuenta('youtube')
        self.respuestas = {
            'GET https://oauth2.googleapis.com/tokeninfo': Respuesta(200, {'scope': YOUTUBE, 'expires_in': '3000'}),
            'GET https://www.googleapis.com/youtube/v3/channels': Respuesta(200, {'items': [{'id': 'UC123'}]}),
        }
        with mock.patch('youtube.cuota.reservar') as reservar:
            permiso, vista = pr.comprobar('youtube', 'youtube_force_ssl', SimpleNamespace(username='ana'))
        self.assertEqual((permiso, vista['resultado'], vista['quien']), (YOUTUBE, pr.CORRECTO, 'ana'))
        self.assertIn('YouTube respondió bien a leer el canal', vista['texto'])
        reservar.assert_called_once_with('channels.list')
        self.assertEqual([m for m, _u, _o in self.llamadas], ['GET', 'GET'])
        guardado = self.filas[pr.llave_comprobados('youtube')]
        self.assertNotIn(TOKEN, guardado)
        self.assertEqual(json.loads(guardado)[YOUTUBE]['resultado'], pr.CORRECTO)

    def test_youtube_sin_el_scope_no_llama_al_canal(self):
        self.cuenta = cuenta('youtube')
        self.respuestas = {'GET https://oauth2.googleapis.com/tokeninfo': Respuesta(200, {'scope': 'openid'})}
        _permiso, vista = pr.comprobar('youtube', 'youtube_force_ssl')
        self.assertEqual(vista['resultado'], pr.FALLA)
        self.assertIn('Google (tokeninfo), el token de Cuenta de prueba no tiene youtube.force-ssl', vista['texto'])
        self.assertIn('Le toca al cliente', vista['arregla'])
        self.assertEqual(len(self.llamadas), 1)

    def test_youtube_403_trae_codigo_mensaje_y_que_hacer(self):
        self.cuenta = cuenta('youtube')
        self.respuestas = {
            'GET https://oauth2.googleapis.com/tokeninfo': Respuesta(200, {'scope': YOUTUBE}),
            'GET https://www.googleapis.com/youtube/v3/channels': Respuesta(403, {'error': {
                'code': 403, 'message': 'Request had insufficient authentication scopes.',
                'errors': [{'reason': 'insufficientPermissions'}]}}),
        }
        with mock.patch('youtube.cuota.reservar'):
            _permiso, vista = pr.comprobar('youtube', 'youtube_force_ssl')
        self.assertEqual((vista['resultado'], vista['codigo']), (pr.FALLA, '403 insufficientPermissions'))
        self.assertEqual(vista['mensaje'], 'Request had insufficient authentication scopes.')
        self.assertTrue(vista['siguiente'])
        self.assertEqual(self.registrar.call_args[0][0], 'youtube')

    def test_youtube_tokeninfo_sin_respuesta_clara_no_culpa_al_cliente(self):
        self.cuenta = cuenta('youtube')
        for estado in (429, 500, 503):
            self.llamadas.clear()
            self.respuestas = {'GET https://oauth2.googleapis.com/tokeninfo': Respuesta(estado, {})}
            _permiso, vista = pr.comprobar('youtube', 'youtube_force_ssl')
            self.assertEqual((vista['resultado'], vista['arregla']), (pr.SIN_COMPROBAR, ''), estado)
            self.assertIn(f'HTTP {estado}', vista['texto'])
            self.assertEqual(len(self.llamadas), 1)
        self.assertEqual(pr.estado_de(vista, [], YOUTUBE, None, False)[0], pr.DESCONOCIDO)
        for estado in (400, 401):
            self.respuestas = {'GET https://oauth2.googleapis.com/tokeninfo': Respuesta(estado, {})}
            _permiso, vista = pr.comprobar('youtube', 'youtube_force_ssl')
            self.assertEqual(vista['resultado'], pr.FALLA, estado)
            self.assertIn('Google dice que el token de Cuenta de prueba no está activo', vista['texto'])
        with mock.patch('requests.request', side_effect=__import__('requests').Timeout()):
            _permiso, vista = pr.comprobar('youtube', 'youtube_force_ssl')
        self.assertEqual(vista['resultado'], pr.SIN_COMPROBAR)

    def test_linkedin_y_tiktok_sin_respuesta_clara(self):
        self.cuenta = cuenta('linkedin')
        self.respuestas = {'POST https://www.linkedin.com/oauth/v2/introspectToken': Respuesta(503, {})}
        _permiso, vista = pr.comprobar('linkedin', 'r_organization_social')
        self.assertEqual(vista['resultado'], pr.SIN_COMPROBAR)
        self.assertEqual(len(self.llamadas), 1)
        self.cuenta = cuenta('tiktok', scopes='user.info.basic,video.list')
        for estado, codigo in ((503, 'internal_error'), (429, 'rate_limit_exceeded')):
            self.respuestas = {'POST https://open.tiktokapis.com/v2/video/list/': Respuesta(estado, {'error': {
                'code': codigo, 'message': 'x'}})}
            _permiso, vista = pr.comprobar('tiktok', 'video_list')
            self.assertEqual((vista['resultado'], vista['arregla']), (pr.SIN_COMPROBAR, ''), codigo)

    def test_un_permiso_nuevo_sin_lectura_propia_usa_el_token(self):
        nuevos = ('rw_organization_admin', 'r_organization_social', 'w_organization_social',
                  'r_organization_social_feed', 'w_organization_social_feed')
        self.cuenta = cuenta('linkedin')
        self.respuestas = {'POST https://www.linkedin.com/oauth/v2/introspectToken': Respuesta(200, {
            'active': True, 'scope': ','.join(nuevos)})}
        with mock.patch('linkedin.oauth.PERMISOS', nuevos):
            self.assertEqual(len(pr.contexto('linkedin', {})['permisos']), 5)
            textos = {}
            for valor in ('r_organization_social_feed', 'w_organization_social_feed'):
                self.llamadas.clear()
                _permiso, vista = pr.comprobar('linkedin', valor)
                self.assertEqual((vista['resultado'], len(self.llamadas)), (pr.CORRECTO, 1), valor)
                textos[valor] = vista['texto']
        self.assertIn(pr.SIN_LECTURA, textos['r_organization_social_feed'])
        self.assertIn('no comenta nada', textos['w_organization_social_feed'])

    def test_linkedin_paginas_dice_probablemente(self):
        self.cuenta = cuenta('linkedin')
        self.respuestas = {'POST https://www.linkedin.com/oauth/v2/introspectToken': Respuesta(200, {
            'active': True, 'scope': 'rw_organization_admin'}),
            'GET https://api.linkedin.com/rest/organizationAcls': Respuesta(200, {'elements': []})}
        _permiso, vista = pr.comprobar('linkedin', 'rw_organization_admin')
        self.assertEqual(vista['resultado'], pr.CORRECTO)
        self.assertIn('probablemente es rw_organization_admin', vista['texto'])

    def test_linkedin_introspeccion_y_lectura(self):
        self.cuenta = cuenta('linkedin')
        self.respuestas = {
            'POST https://www.linkedin.com/oauth/v2/introspectToken': Respuesta(200, {
                'active': True, 'status': 'active',
                'scope': 'rw_organization_admin,r_organization_social,w_organization_social'}),
            'GET https://api.linkedin.com/rest/posts': Respuesta(200, {'elements': []}),
        }
        _permiso, vista = pr.comprobar('linkedin', 'r_organization_social')
        self.assertEqual(vista['resultado'], pr.CORRECTO, vista)
        metodo, url, opciones = self.llamadas[0]
        self.assertEqual((metodo, opciones['data']['token']), ('POST', TOKEN))
        self.assertNotIn(TOKEN, url)
        self.assertIn('q=author', self.llamadas[1][1])
        self.llamadas.clear()
        _permiso, vista = pr.comprobar('linkedin', 'w_organization_social')
        self.assertEqual(vista['resultado'], pr.CORRECTO)
        self.assertIn('no publica nada', vista['texto'])
        self.assertEqual(len(self.llamadas), 1)

    def test_linkedin_403_access_denied_le_toca_a_la_plataforma(self):
        self.cuenta = cuenta('linkedin')
        self.respuestas = {
            'POST https://www.linkedin.com/oauth/v2/introspectToken': Respuesta(200, {
                'active': True, 'scope': 'rw_organization_admin,r_organization_social,w_organization_social'}),
            'GET https://api.linkedin.com/rest/organizationAcls': Respuesta(403, {
                'status': 403, 'serviceErrorCode': 100, 'code': 'ACCESS_DENIED',
                'message': 'Not enough permissions to access: organizationAcls.FINDER-roleAssignee'}),
        }
        _permiso, vista = pr.comprobar('linkedin', 'rw_organization_admin')
        self.assertEqual((vista['resultado'], vista['codigo']), (pr.FALLA, '403 ACCESS_DENIED'))
        self.assertIn('Le toca a la plataforma', vista['arregla'])
        self.assertIn('Not enough permissions', vista['mensaje'])

    def test_linkedin_token_revocado(self):
        self.cuenta = cuenta('linkedin')
        self.respuestas = {'POST https://www.linkedin.com/oauth/v2/introspectToken': Respuesta(200, {
            'active': False, 'status': 'revoked'})}
        _permiso, vista = pr.comprobar('linkedin', 'rw_organization_admin')
        self.assertEqual(vista['resultado'], pr.FALLA)
        self.assertIn('no está activo', vista['texto'])

    def test_tiktok_cada_permiso_con_su_lectura(self):
        self.cuenta = cuenta('tiktok', scopes='user.info.basic,video.list,video.publish,video.upload')
        ok = {'error': {'code': 'ok'}, 'data': {}}
        self.respuestas = {'GET https://open.tiktokapis.com/v2/user/info/': Respuesta(200, {**ok, 'data': {'user': {}}}),
                           'POST https://open.tiktokapis.com/v2/video/list/': Respuesta(200, ok),
                           'POST https://open.tiktokapis.com/v2/post/publish/creator_info/query/': Respuesta(200, ok)}
        for valor, url in (('user_info_basic', '/v2/user/info/'), ('video_list', '/v2/video/list/'),
                           ('video_publish', '/v2/post/publish/creator_info/query/')):
            self.llamadas.clear()
            _permiso, vista = pr.comprobar('tiktok', valor)
            self.assertEqual(vista['resultado'], pr.CORRECTO, valor)
            self.assertEqual(len(self.llamadas), 1)
            self.assertIn(url, self.llamadas[0][1])
        self.llamadas.clear()
        _permiso, vista = pr.comprobar('tiktok', 'video_upload')
        self.assertEqual((vista['resultado'], self.llamadas), (pr.CORRECTO, []))
        self.assertIn('no envía nada', vista['texto'])

    def test_tiktok_scope_not_authorized(self):
        self.cuenta = cuenta('tiktok', scopes='user.info.basic,video.list,video.publish')
        self.respuestas = {'POST https://open.tiktokapis.com/v2/video/list/': Respuesta(401, {'error': {
            'code': 'scope_not_authorized', 'message': 'The user did not authorize the scope required.'}})}
        _permiso, vista = pr.comprobar('tiktok', 'video_list')
        self.assertEqual((vista['resultado'], vista['codigo']), (pr.FALLA, '401 scope_not_authorized'))
        self.assertEqual(vista['mensaje'], 'The user did not authorize the scope required.')
        self.assertEqual(self.registrar.call_args[0][:4][3], 'video.list')
        self.llamadas.clear()
        _permiso, vista = pr.comprobar('tiktok', 'video_upload')
        self.assertEqual((vista['resultado'], self.llamadas), (pr.FALLA, []))

    def test_sin_cuenta_conectada_lo_dice_y_no_llama(self):
        _permiso, vista = pr.comprobar('linkedin', 'rw_organization_admin')
        self.assertEqual(vista['resultado'], pr.SIN_COMPROBAR)
        self.assertIn('No hay ninguna cuenta de LinkedIn conectada', vista['texto'])
        self.assertEqual(self.llamadas, [])

    def test_permiso_o_red_desconocidos(self):
        for red, valor in (('tiktok', 'x_y'), ('meta', 'pages_messaging'), ('youtube', 'youtube')):
            with self.assertRaises(cx.ErrorDeValidacion):
                pr.comprobar(red, valor)


class VistaTest(ConRed):
    def setUp(self):
        super().setUp()
        self.cuenta = cuenta('tiktok', scopes='user.info.basic')
        self.respuestas = {'GET https://open.tiktokapis.com/v2/user/info/': Respuesta(200, {
            'error': {'code': 'ok'}, 'data': {'user': {}}})}

    def test_comprobar_un_permiso_responde_sin_repintar_y_con_quien(self):
        usuario = base.UsuarioFalso()
        usuario.username = 'ana'
        respuesta, cuerpo = self.responder({'action': 'comprobar_permiso', 'red': 'tiktok',
                                            'permiso': 'user_info_basic'}, usuario=usuario)
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.assertEqual((cuerpo['resultado'], cuerpo['titulo'], cuerpo['estado']),
                         (pr.CORRECTO, 'Correcto', pr.CONCEDIDO))
        self.assertNotIn('panel', cuerpo)
        self.assertRegex(cuerpo['fecha_texto'], r'^\d\d/\d\d/\d{4} a las \d\d:\d\d por ana$')
        self.assertNotIn(TOKEN, respuesta.content.decode())
        self.assertIn('comprobó el permiso user.info.basic de tiktok', self.log.call_args[0][0])
        self.cupo.assert_called_with('conexiones:prueba:1:permisos_tiktok', ttl=base.vista.VENTANA_PRUEBAS_SEG)

    def test_cupo_freno_y_datos_invalidos(self):
        respuesta, _cuerpo = self.responder({'action': 'comprobar_permiso', 'red': 'tiktok', 'permiso': 'x'})
        self.assertEqual(respuesta.status_code, 400)
        self.cupo.return_value = base.vista.COMPROBAR_PERMISOS_POR_VENTANA + 1
        respuesta, _cuerpo = self.responder({'action': 'comprobar_permiso', 'red': 'tiktok',
                                             'permiso': 'user_info_basic'})
        self.assertEqual(respuesta.status_code, 429)
        self.cupo.return_value = 1
        with mock.patch.object(pr, 'freno', return_value=False):
            respuesta, _cuerpo = self.responder({'action': 'comprobar_permiso', 'red': 'tiktok',
                                                 'permiso': 'user_info_basic'})
        self.assertEqual(respuesta.status_code, 429)
        self.assertEqual(self.llamadas, [])

    def test_el_perfil_cliente_no_llega(self):
        for datos in ({'action': 'comprobar_permiso', 'red': 'tiktok', 'permiso': 'user_info_basic'},
                      {'action': 'revision_permiso', 'red': 'tiktok', 'permiso': 'video_publish',
                       'estado': 'aprobado'}):
            for extra in ({'usuario': base.UsuarioFalso(superusuario=False)}, {'perfil': perfiles.CLIENTE}):
                respuesta, cuerpo = self.responder(datos, **extra)
                self.assertEqual(respuesta.status_code, 403, (datos, extra))
                self.assertTrue(cuerpo['error'])
            sin_csrf = base.vista.conexiones_view(self.peticion('post', datos, ajax=True, sin_csrf=False))
            self.assertEqual(sin_csrf.status_code, 403)
        pantalla = base.vista._exigir_administrador(self.peticion('get', {'red': 'fallos'}, perfil=perfiles.CLIENTE))
        self.assertEqual((pantalla.status_code, pantalla['Location']), (302, perfiles.INICIO))
        self.assertEqual(self.llamadas, [])
        self.assertEqual(self.filas, {})

    def test_marcar_la_revision_a_mano(self):
        respuesta, cuerpo = self.responder({'action': 'revision_permiso', 'red': 'tiktok', 'permiso': 'video_publish',
                                            'estado': 'en_revision', 'fecha': '2026-12-01',
                                            'nota': 'Enviada\ncon video'})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        guardado = json.loads(self.filas[pr.llave_revision('tiktok')])['video.publish']
        self.assertEqual((guardado['estado'], guardado['fecha'], guardado['nota']),
                         ('en_revision', '2026-12-01', 'Enviada con video'))
        self.assertIn('Revisión de la app: En revisión el 01/12/2026', cuerpo['panel'])
        manana = (date.today() + timedelta(days=1)).isoformat()
        for datos, campo in (({'estado': 'otro'}, 'estado'), ({'estado': 'aprobado', 'fecha': manana}, 'fecha'),
                             ({'estado': 'aprobado', 'fecha': 'ayer'}, 'fecha')):
            respuesta, cuerpo = self.responder({'action': 'revision_permiso', 'red': 'tiktok',
                                                'permiso': 'video_publish', **datos})
            self.assertEqual(respuesta.status_code, 400)
            self.assertIn(campo, cuerpo['campos'])

    def test_la_pantalla_abre_en_fallos(self):
        base.vista.conexiones_view(self.peticion('get', {'red': 'fallos'}))
        self.assertEqual(self.contexto()['activa'], 'fallos')


class PlantillasTest(base.SinBase):
    def pintar(self, clave, **extra):
        return render_to_string('seguridad/conexiones/_red.html', {
            'red': cx.red_para_pantalla(clave), 'ruta': base.RUTA, 'hoy': date.today().isoformat(),
            'largo_nota': cx.LARGO_NOTA, **extra})

    def test_cada_permiso_de_cada_red_con_su_fila(self):
        self.filas[pr.llave_comprobados('linkedin')] = json.dumps({'w_organization_social': {
            'resultado': pr.FALLA, 'texto': 'LinkedIn no dejó publicar.', 'fecha': '2026-12-05T10:30:00',
            'quien': 'Ana', 'codigo': '403 ACCESS_DENIED', 'mensaje': 'Not enough permissions',
            'arregla': 'Le toca a la plataforma: pedir el permiso en la revisión de la app', 'siguiente': 'Pídelo.'}})
        for red in pr.REDES:
            html = self.pintar(red)
            self.assertIn(f'id="cx-{red}-sub-permisos"', html)
            self.assertEqual(html.count('data-cx-comprobar-permiso='), len(pr.permisos_de(red)), red)
            self.assertIn('data-cx-comprobar-permisos', html)
            for permiso in pr.permisos_de(red):
                self.assertIn(f'id="cx-permiso-{red}-{pr.clave(permiso)}"', html)
                self.assertIn(f'data-cx-copiar="{permiso}"', html)
                self.assertIn(f'<code class="cx-permiso-nombre">{pr.corto(permiso)}</code>', html)
            self.assertIn('value="revision_permiso"', html)
            self.assertNotRegex(html, r'btn-outline|style=')
        html = self.pintar('linkedin')
        self.assertIn('Comprobado el 05/12/2026 a las 10:30 por Ana.', html)
        self.assertIn('<code>403 ACCESS_DENIED</code>', html)
        self.assertIn('Mensaje de la red: «Not enough permissions»', html)

    def test_sandbox_de_tiktok(self):
        self.filas['conexion_tiktok_entorno'] = cx.TIKTOK_SANDBOX
        html = self.pintar('tiktok')
        self.assertIn('No aplica en Sandbox', html)
        self.assertIn('Revisión de la app: no aplica en Sandbox', html)

    def test_fallos_recientes(self):
        fallos = {'dias': 7, 'total': 3, 'redes': [{'clave': 'youtube', 'nombre': 'YouTube', 'icono': 'fab fa-youtube',
                                                     'veces': 3, 'permisos': [{
                                                         'permiso': 'youtube.force-ssl', 'veces': 3, 'cuentas': 2,
                                                         'clientes': 1, 'nombres': ['Canal Sol'], 'codigo': '403 forbidden',
                                                         'mensaje': '<script>x</script>', 'fecha': datetime(2026, 12, 6, 9, 5),
                                                         'origen': 'Publicar', 'cliente': 'Ana', 'quien': fp.CLIENTE,
                                                         'quien_texto': fp.QUIEN_TEXTO[fp.CLIENTE], 'siguiente': 'Reconecta.',
                                                         'enlace': '/whatsapp/sesiones/youtube/', 'enlace_texto': 'Abrir la cuenta'}]}]}
        html = render_to_string('seguridad/conexiones/_fallos.html', {'fallos': fallos})
        self.assertIn('3 veces</b> · 2 cuentas (Canal Sol) · 1 cliente afectado.', html)
        self.assertIn('Última: 06/12/2026 a las 09:05, en publicar, cuenta de Ana.', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('href="/whatsapp/sesiones/youtube/"', html)
        self.assertIn('Le toca al cliente: reconectar su cuenta.', html)
        vacio = render_to_string('seguridad/conexiones/_fallos.html', {'fallos': {'redes': [], 'total': 0, 'dias': 7}})
        self.assertIn('Sin fallos por permisos en los últimos 7 días.', vacio)
        self.assertIn('No se pudieron leer los fallos', render_to_string('seguridad/conexiones/_fallos.html',
                                                                         {'fallos': None}))

    def test_reglas_de_plantillas_y_estaticos(self):
        for nombre in ('_permisos_red.html', '_permiso_red.html', '_fallos.html', '_pestanas.html', 'panel.html'):
            texto = (BASE / 'templates/seguridad/conexiones' / nombre).read_text(encoding='utf-8')
            self.assertNotRegex(texto, r'\{#|<!--|<style|style=|\|safe|btn-outline|\{% static')
        panel = (BASE / 'templates/seguridad/conexiones/panel.html').read_text(encoding='utf-8')
        self.assertIn('/static/js/seguridad/conexiones.js?v2.4"', panel)
        self.assertIn('/static/css/seguridad/conexiones.css?v2.4"', panel)
        css = (BASE / 'static/css/seguridad/conexiones.css').read_text(encoding='utf-8')
        self.assertNotIn('/*', css)
        self.assertNotRegex(css, r'#[0-9a-fA-F]{3,6}\b')
        js = (BASE / 'static/js/seguridad/conexiones.js').read_text(encoding='utf-8')
        self.assertIn("action: 'comprobar_permiso'", js)
        parte = js[js.index('function pintarDetalle'):js.index('function irAPermiso')]
        self.assertNotIn('innerHTML', parte)
        self.assertNotRegex(parte, r"textContent = '[A-Za-zÁ-ú]")


class RegistroTest(TestCase):
    @classmethod
    def setUpClass(cls):
        from whatsapp.test_cuentas_oauth import base_en_memoria
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.core.cache import cache

        from autenticacion.models import Usuario
        from whatsapp.models import SesionWhatsApp
        from whatsapp.test_cuentas_oauth import estado_en_memoria
        cache.clear()
        self.estado = estado_en_memoria(self)
        self.cliente = Usuario.objects.create_user(username='cliente_a', password='x', first_name='Clara',
                                                   last_name='Ruiz')
        self.otro = Usuario.objects.create_user(username='cliente_b', password='x')
        self.sesion = SesionWhatsApp.objects.create(session_id='youtube-UC1', proveedor='youtube', usuario=self.cliente,
                                                    nombre='Canal Sol', estado='conectado')
        self.sesion2 = SesionWhatsApp.objects.create(session_id='youtube-UC2', proveedor='youtube', usuario=self.otro,
                                                     nombre='Canal Luna', estado='conectado')

    def fallos(self):
        from seguridad.models import FalloPermisoRed
        return list(FalloPermisoRed.objects.order_by('id'))

    def test_youtube_linkedin_y_tiktok_registran_desde_donde_ya_capturan_el_error(self):
        from linkedin.servicio import ServicioLinkedIn
        from tiktok.api_contenido import ClienteTikTok
        from youtube.servicio import ServicioYouTube
        config = SimpleNamespace(access_token=TOKEN, sesion_id=self.sesion.pk, cuenta_id='UC1', datos={})
        with self.assertRaises(ErrorRed) as error:
            ServicioYouTube(config)._fallo(Respuesta(403, {'error': {
                'code': 403, 'message': f'Request had insufficient authentication scopes. {TOKEN}',
                'errors': [{'reason': 'insufficientPermissions'}]}}), 'videos.list')
        self.assertEqual(error.exception.traduccion['quien'], fp.CLIENTE)
        with self.assertRaises(ErrorRed):
            ServicioLinkedIn(SimpleNamespace(access_token=TOKEN, sesion_id=self.sesion2.pk))._fallo(
                Respuesta(403, {'code': 'ACCESS_DENIED', 'message': 'Not enough permissions'}), 'posts.create')
        with self.assertRaises(ErrorRed):
            ClienteTikTok(SimpleNamespace(access_token=TOKEN, sesion_id=None))._leer(
                Respuesta(401, {'error': {'code': 'scope_not_authorized', 'message': 'no'}}), 'video.publish')
        with self.assertRaises(ErrorRed):
            ServicioYouTube(config)._fallo(Respuesta(404, {}), 'videos.list')
        filas = self.fallos()
        self.assertEqual([(f.red, f.permiso, f.codigo) for f in filas], [
            ('youtube', YOUTUBE, '403 insufficientPermissions'), ('linkedin', 'w_organization_social', '403 ACCESS_DENIED'),
            ('tiktok', 'video.publish', '401 scope_not_authorized')])
        self.assertEqual((filas[0].sesion_id, filas[0].cliente_id, filas[0].cuenta, filas[0].canal),
                         (self.sesion.pk, self.cliente.pk, 'Canal Sol', 'youtube'))
        self.assertNotIn(TOKEN, filas[0].mensaje)
        self.assertIn('insufficient authentication scopes', filas[0].mensaje)

    def test_linkedin_403_con_el_scope_del_token_queda_del_cliente_y_lo_ignorado_no_se_registra(self):
        from linkedin.servicio import ServicioLinkedIn
        config = SimpleNamespace(access_token=TOKEN, sesion_id=self.sesion.pk, cuenta_id='urn:li:organization:1',
                                 scopes='rw_organization_admin r_organization_social w_organization_social')
        with self.assertRaises(ErrorRed) as error:
            ServicioLinkedIn(config)._fallo(Respuesta(403, {'code': 'ACCESS_DENIED', 'message': 'No'}), 'posts.create')
        self.assertEqual(error.exception.traduccion['quien'], fp.CLIENTE)
        self.assertEqual(self.fallos()[-1].quien, fp.CLIENTE)
        rutas = {'organizationAcls': Respuesta(200, {'elements': [{'organization': 'urn:li:organization:1'}]}),
                 'organizations': Respuesta(403, {'code': 'ACCESS_DENIED'}),
                 'socialMetadata': Respuesta(403, {'code': 'ACCESS_DENIED'})}

        def red(metodo, url, **_o):
            return next(r for clave, r in rutas.items() if f'/rest/{clave}' in url)
        with mock.patch('requests.request', side_effect=red):
            paginas = ServicioLinkedIn(config).paginas()
            self.assertEqual(ServicioLinkedIn(config)._metricas(['urn:li:share:1']), {})
        self.assertEqual(paginas[0]['id'], 'urn:li:organization:1')
        self.assertEqual(len(self.fallos()), 1)

    def test_registrar_no_aborta_la_transaccion_de_quien_llama(self):
        from django.db import DatabaseError, transaction

        from autenticacion.models import Usuario
        with transaction.atomic():
            with mock.patch('whatsapp.models.SesionWhatsApp.objects.filter', side_effect=DatabaseError('caída')), \
                    self.assertLogs('seguridad.fallos_permisos', 'WARNING'):
                traduccion = fp.registrar('meta', {'error': {'code': 10}}, sesion_id=self.sesion.pk)
            self.assertEqual(traduccion['quien'], fp.PLATAFORMA)
            self.assertEqual(Usuario.objects.filter(pk=self.cliente.pk).count(), 1)
        self.assertEqual(self.fallos(), [])

    def test_origen_y_lo_que_no_se_registra_en_tiktok(self):
        from tiktok.api_contenido import ClienteTikTok
        config = SimpleNamespace(access_token=TOKEN, sesion_id=self.sesion.pk)
        with fp.con_origen('publicar'), self.assertRaises(ErrorRed):
            ClienteTikTok(config)._leer(Respuesta(403, {'error': {
                'code': 'unaudited_client_can_only_post_to_private_accounts', 'message': 'x'}}), 'video.publish')
        self.assertEqual(getattr(fp.ORIGEN_ACTUAL, 'valor', ''), '')
        fila = self.fallos()[-1]
        self.assertEqual((fila.origen, fila.quien), ('publicar', fp.PLATAFORMA))
        with mock.patch('requests.request', return_value=Respuesta(401, {'error': {'code': 'access_token_invalid'}})), \
                self.assertRaises(ErrorRed):
            ClienteTikTok(config).estado_publicacion('v_pub_1')
        self.assertEqual(len(self.fallos()), 1)

    def test_la_vuelta_sin_conceder_y_meta(self):
        fp.registrar_no_concedido('youtube', [YOUTUBE], self.cliente.pk)
        fp.registrar('meta', {'error': {'code': 200, 'message': '(#200) Requires pages_manage_posts permission',
                                        'fbtrace_id': 'Atraza'}}, sesion_id=self.sesion.pk, origen='publicar')
        fp.registrar('meta', {'error': {'code': 100, 'message': 'Invalid parameter'}}, sesion_id=self.sesion.pk)
        filas = self.fallos()
        self.assertEqual([(f.red, f.permiso, f.origen) for f in filas], [
            ('youtube', 'youtube.force-ssl', 'conectar'), ('meta', 'pages_manage_posts', 'publicar')])
        self.assertEqual(filas[0].cliente_id, self.cliente.pk)
        self.assertNotIn('Atraza', filas[1].mensaje)

    def test_freno_de_repeticiones_y_limpieza(self):
        error = {'error': {'code': 10, 'message': 'Requires pages_messaging permission'}}
        for _vez in range(3):
            fp.registrar('meta', error, sesion_id=self.sesion.pk)
        fp.registrar('meta', error, sesion_id=self.sesion2.pk)
        self.assertEqual(len(self.fallos()), 2)
        from seguridad.models import FalloPermisoRed
        claves = sorted(self.estado.datos)
        self.assertEqual(len([c for c in claves if c.startswith('fallos_permisos:freno:')]), 2)
        self.assertIn('fallos_permisos:limpieza', claves)
        FalloPermisoRed.objects.create(red='meta', permiso='viejo', fecha=datetime.now() - timedelta(days=40))
        fp.registrar('tiktok', {'error': {'code': 'access_token_invalid'}}, 401)
        self.assertTrue(FalloPermisoRed.objects.filter(permiso='viejo').exists())
        self.estado.delete('fallos_permisos:limpieza')
        fp.registrar('youtube', {}, 401)
        self.assertFalse(FalloPermisoRed.objects.filter(permiso='viejo').exists())

    def test_fallos_recientes_agrupados_sin_n_mas_1_y_con_cache(self):
        from django.core.cache import cache

        from seguridad.models import FalloPermisoRed
        comun = {'red': 'youtube', 'permiso': YOUTUBE, 'codigo': '403 insufficientPermissions', 'canal': 'youtube'}
        FalloPermisoRed.objects.create(**comun, mensaje='viejo', sesion_id=self.sesion.pk, cliente_id=self.cliente.pk,
                                       cuenta='Canal Sol', fecha=datetime.now() - timedelta(days=2), origen='publicar')
        FalloPermisoRed.objects.create(**comun, mensaje='último', sesion_id=self.sesion2.pk, cliente_id=self.otro.pk,
                                       cuenta='Canal Luna', origen='comentarios')
        FalloPermisoRed.objects.create(**comun, mensaje='repetido', sesion_id=self.sesion.pk, cliente_id=self.cliente.pk,
                                       cuenta='Canal Sol', fecha=datetime.now() - timedelta(days=1))
        FalloPermisoRed.objects.create(red='linkedin', permiso='w_organization_social', codigo='403 ACCESS_DENIED',
                                       canal='linkedin', mensaje='Not enough permissions')
        FalloPermisoRed.objects.create(**comun, mensaje='fuera', fecha=datetime.now() - timedelta(days=8))
        for permiso, quien in (('pages_messaging', fp.CLIENTE), ('pages_read_engagement', fp.PLATAFORMA)):
            FalloPermisoRed.objects.create(red='meta', permiso=permiso, codigo='Graph 200', canal='messenger',
                                           quien=quien, cuenta='Página Sol')
        cache.clear()
        with self.assertNumQueries(4):
            datos = fp.recientes()
        with self.assertNumQueries(0):
            self.assertEqual(fp.recientes(), datos)
        self.assertEqual(datos['total'], 6)
        self.assertEqual([r['clave'] for r in datos['redes']], ['meta', 'linkedin', 'youtube'])
        meta = {p['permiso']: p for p in datos['redes'][0]['permisos']}
        self.assertEqual((meta['pages_messaging']['quien'], meta['pages_read_engagement']['quien']),
                         (fp.CLIENTE, fp.PLATAFORMA))
        self.assertIn('Meta ya aprobó pages_messaging', meta['pages_messaging']['siguiente'])
        youtube = datos['redes'][2]['permisos'][0]
        self.assertEqual((youtube['veces'], youtube['cuentas'], youtube['clientes'], youtube['mensaje']),
                         (3, 2, 2, 'último'))
        self.assertEqual((youtube['quien'], youtube['enlace'], youtube['origen']),
                         (fp.CLIENTE, '/whatsapp/sesiones/youtube/', 'Comentarios'))
        self.assertEqual(set(youtube['nombres']), {'Canal Sol', 'Canal Luna'})
        linkedin = datos['redes'][1]['permisos'][0]
        self.assertEqual((linkedin['quien'], linkedin['enlace']),
                         (fp.PLATAFORMA, '/seguridad/conexiones/?red=linkedin&sub=permisos'))

    def test_registrar_nunca_lanza(self):
        with mock.patch('seguridad.models.FalloPermisoRed.objects.create', side_effect=RuntimeError('caída')), \
                self.assertLogs('seguridad.fallos_permisos', 'WARNING'):
            self.assertEqual(fp.registrar('meta', {'error': {'code': 10}}, sesion_id=self.sesion.pk)['codigo'],
                             'Graph 10')
        self.assertEqual(self.fallos(), [])

    def test_las_cuentas_guardadas_y_la_cuenta_para_comprobar(self):
        from whatsapp.models import ConfigOAuthRed
        ConfigOAuthRed.objects.create(sesion=self.sesion, red='youtube', cuenta_id='UC1', cuenta_nombre='Canal Sol',
                                      scopes=YOUTUBE, access_token=TOKEN)
        ConfigOAuthRed.objects.create(sesion=self.sesion2, red='youtube', cuenta_id='UC2', cuenta_nombre='Canal Luna',
                                      scopes='openid', access_token=TOKEN)
        with self.assertNumQueries(1):
            cuentas = pr._cuentas_guardadas('youtube')
        self.assertEqual([c['nombre'] for c in cuentas], ['Canal Luna', 'Canal Sol'])
        self.assertEqual(pr.estado_de(None, cuentas, YOUTUBE, None, False)[0], pr.NO_CONCEDIDO)
        self.assertEqual(pr.cuenta_para('youtube').cuenta_nombre, 'Canal Luna')
        self.assertEqual(re.sub(r'\s+', ' ', pr.estado_de(None, cuentas, YOUTUBE, None, False)[1]),
                         'Falta en 1 de 2 cuentas conectadas: Canal Luna (permisos guardados al conectar).')
