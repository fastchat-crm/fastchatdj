"""Botón de cada paso de la pestaña Estado de TikTok, LinkedIn y YouTube (`seguridad/comprobar_pasos.py`).

Sin base de datos ni red: reutiliza la base de `test_conexiones` (filas en memoria, `requests.get` prohibido salvo
donde se simula la respuesta).
"""
import json
import os
import re
import tempfile
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

from django.template.loader import render_to_string
from django.test import override_settings

from core.crypto import encrypt_text
from seguridad import comprobar_pasos as cp
from seguridad import conexiones as cx
from seguridad.test_conexiones import BASE, SIN_TRANSACCION, SinBase, UsuarioFalso, perfiles, tramite, vista
from whatsapp.cuentas_oauth import ErrorRed


def http(estado, texto='', ubicacion='', contenido=None):
    return SimpleNamespace(status_code=estado, text=texto, headers={'Location': ubicacion} if ubicacion else {},
                           content=contenido if contenido is not None else texto.encode())


class ComprobarPasosTest(SinBase):
    def setUp(self):
        super().setUp()
        self.filas.update({'conexion_youtube_client_id': '123-abc.apps.googleusercontent.com',
                           'conexion_youtube_client_secret': encrypt_text('GOCSPX-secretoDePrueba0000'),
                           'conexion_linkedin_client_id': '77abcdefghijkl',
                           'conexion_linkedin_client_secret': encrypt_text('WPL_AP1.secretoDePrueba00')})
        self.parchear(mock.patch.object(cp, 'transaction', SIN_TRANSACCION))
        self.cuenta = self.parchear(mock.patch.object(cp, '_ultima_cuenta', return_value=None))

    def comprobar(self, red, paso):
        respuesta, cuerpo = self.responder({'action': 'comprobar_paso', 'red': red, 'paso': paso})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        return cuerpo

    def item(self, red, paso):
        items = cx._red(red, cx._filas(), self.meta, BASE, completa=True)['comprobacion']
        return next(i for i in items if i['paso'] == paso)

    def test_cada_paso_es_automatico_o_manual(self):
        automaticos = {'youtube': {'credenciales', 'api_habilitada', 'marca', 'permiso_youtube', 'urls_registradas',
                                   'usuarios_prueba', 'app_publicada', 'verificacion_app', 'auditoria_cuota', 'prueba'},
                       'linkedin': {'credenciales', 'urls_registradas', 'app_verificada', 'nivel_desarrollo',
                                    'permisos_auth', 'nivel_estandar', 'prueba'},
                       'tiktok': {'credenciales', 'urls_registradas', 'revision_app', 'auditoria_publicacion',
                                  'mensajeria_beta', 'prueba'}}
        for red, esperados in automaticos.items():
            items = cx._red(red, cx._filas(), self.meta, BASE, completa=True)['comprobacion']
            self.assertEqual({i['paso'] for i in items if i['comprobable']}, esperados, red)
            for item in items:
                self.assertNotEqual(item['comprobable'], item['marcable'], (red, item['paso']))

    def test_api_sin_cuenta_conectada_lo_dice(self):
        cuerpo = self.comprobar('youtube', 'api_habilitada')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('Nadie ha conectado todavía', cuerpo['texto'])

    def test_api_no_habilitada(self):
        self.cuenta.return_value = SimpleNamespace(scopes='')
        with mock.patch('whatsapp.cuentas_oauth.token_vigente'), \
                mock.patch('youtube.servicio.ServicioYouTube.canal',
                           side_effect=ErrorRed('x', estado=403, motivo='accessNotConfigured')):
            cuerpo = self.comprobar('youtube', 'api_habilitada')
        self.assertEqual(cuerpo['resultado'], cp.NO_LISTO)
        self.assertIn('accessNotConfigured', cuerpo['texto'])
        self.assertEqual(self.item('youtube', 'api_habilitada')['estado'], 'falta')

    def test_api_habilitada_deja_el_paso_listo_comprobado_por_el_sistema(self):
        self.cuenta.return_value = SimpleNamespace(scopes='')
        with mock.patch('whatsapp.cuentas_oauth.token_vigente'), \
                mock.patch('youtube.servicio.ServicioYouTube.canal', return_value={'id': 'UC1'}):
            cuerpo = self.comprobar('youtube', 'api_habilitada')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        item = self.item('youtube', 'api_habilitada')
        self.assertEqual((item['estado'], item['verificado']), ('ok', 'sistema'))
        self.assertNotIn('token', json.dumps(json.loads(self.filas[cp.llave('youtube')])).lower())

    def test_permiso_segun_los_scopes_guardados(self):
        fecha = datetime(2026, 12, 1, 10, 0)
        self.cuenta.return_value = SimpleNamespace(scopes='openid', fecha_modificacion=fecha, fecha_registro=fecha)
        self.assertEqual(self.comprobar('youtube', 'permiso_youtube')['resultado'], cp.NO_LISTO)
        self.cuenta.return_value.scopes = 'https://www.googleapis.com/auth/youtube.force-ssl'
        cuerpo = self.comprobar('youtube', 'permiso_youtube')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO)
        self.assertIn('youtube.force-ssl', cuerpo['texto'])

    def test_redirect_no_registrado_y_registrado(self):
        carpeta = tempfile.mkdtemp()
        with open(os.path.join(carpeta, 'google123.html'), 'w') as archivo:
            archivo.write('google-site-verification: google123.html')
        self.get.side_effect = [http(400, 'Error 400: redirect_uri_mismatch')]
        with override_settings(VERIFICACION_DOMINIO_DIR=carpeta):
            cuerpo = self.comprobar('youtube', 'urls_registradas')
            self.assertEqual(cuerpo['resultado'], cp.NO_LISTO)
            self.assertIn(f'{BASE}/youtube/oauth/callback/', cuerpo['texto'])
            self.get.side_effect = [http(302, ubicacion='https://accounts.google.com/v3/signin/identifier'),
                                    http(200, 'google-site-verification: google123.html')]
            cuerpo = self.comprobar('youtube', 'urls_registradas')
        self.assertEqual(cuerpo['resultado'], cp.COMPROBADO, cuerpo)
        self.assertEqual(self.get.call_args_list[-1][0][0], f'{BASE}/google123.html')
        self.assertFalse(self.get.call_args_list[0][1]['allow_redirects'])

    def test_linkedin_error_de_redirect(self):
        self.get.side_effect = [http(200, '<p>The redirect_uri does not match the registered value</p>')]
        self.assertEqual(self.comprobar('linkedin', 'urls_registradas')['resultado'], cp.NO_LISTO)

    def test_dominio_tiktok_sin_archivo(self):
        with override_settings(VERIFICACION_DOMINIO_DIR=tempfile.mkdtemp()):
            cuerpo = self.comprobar('tiktok', 'urls_registradas')
        self.assertEqual(cuerpo['resultado'], cp.NO_LISTO)
        self.get.assert_not_called()

    def test_red_caida_no_se_pudo_comprobar(self):
        import requests
        self.get.side_effect = requests.Timeout()
        self.assertEqual(self.comprobar('linkedin', 'urls_registradas')['resultado'], cp.SIN_COMPROBAR)

    def test_ningun_paso_se_marca_a_mano(self):
        usuario = UsuarioFalso()
        usuario.username = 'dueno'
        for red, paso in (('tiktok', 'revision_app'), ('tiktok', 'auditoria_publicacion'),
                          ('meta', 'app_publicada'), ('meta', 'verificacion_negocio')):
            respuesta, cuerpo = self.responder({'action': 'marcar_paso', 'red': red, 'paso': paso, 'hecho': '1'},
                                               usuario=usuario)
            self.assertEqual(respuesta.status_code, 400, (red, paso, cuerpo))
        self.assertEqual(self.filas.get('conexion_tiktok_tramite_revision_app'), None)
        item = self.item('tiktok', 'revision_app')
        self.assertEqual((item['comprobable'], item['marcable'], item['confirmado']), (True, False, None))
        html = render_to_string('seguridad/conexiones/_paso_comprobar.html',
                                {'item': item, 'red': {'clave': 'tiktok', 'nombre': 'TikTok'}})
        self.assertIn('data-cx-comprobar-paso="revision_app"', html)
        self.assertNotIn('Marcar como hecho', html)

    def test_rechazos(self):
        casos = ({'action': 'marcar_paso', 'red': 'youtube', 'paso': 'api_habilitada', 'hecho': '1'},
                 {'action': 'marcar_paso', 'red': 'youtube', 'paso': 'marca', 'hecho': '1'},
                 {'action': 'marcar_paso', 'red': 'linkedin', 'paso': 'nivel_estandar', 'hecho': '1'},
                 {'action': 'comprobar_paso', 'red': 'youtube', 'paso': 'inventado'},
                 {'action': 'comprobar_paso', 'red': 'meta', 'paso': 'credenciales'})
        for datos in casos:
            respuesta, _cuerpo = self.responder(datos)
            self.assertEqual(respuesta.status_code, 400, datos)
        self.get.assert_not_called()

    def test_cliente_no_comprueba(self):
        respuesta, _cuerpo = self.responder({'action': 'comprobar_paso', 'red': 'youtube', 'paso': 'credenciales'},
                                            perfil=perfiles.CLIENTE)
        self.assertEqual(respuesta.status_code, 403)

    def test_resumen_distingue_sistema_y_mano(self):
        self.filas['conexion_tiktok_tramite_revision_app'] = tramite(cx.APROBADO)
        verificados = cx._red('tiktok', cx._filas(), self.meta, BASE, completa=True)['verificados']
        self.assertEqual((verificados['mano'], verificados['sin']), (0, 0))
        self.assertEqual(self.item('tiktok', 'revision_app')['estado_texto'], cp.MANO_ANTES)
        red = cx._red('youtube', cx._filas(), self.meta, BASE, completa=True)
        html = render_to_string('seguridad/conexiones/_paso_comprobar.html',
                                {'item': self.item('youtube', 'api_habilitada'), 'red': red})
        self.assertIn('data-cx-comprobar-paso="api_habilitada"', html)
        self.assertIn('Sin comprobar todavía', html)
        self.assertIsNone(re.search(r'style=', html))
