"""Pruebas de Conexiones de la plataforma (seguridad/conexiones.py y seguridad/view_conexiones.py).

Sin base de datos ni red: cualquier intento de abrir la base hace fallar la prueba, las filas
`conexion_*` de ParametroSistema viven en un diccionario, la Meta App es un objeto simulado,
`requests.get` está parcheado y `urlpatterns` de este módulo reemplaza a `fastchatdj/urls.py`
(que al cargarse consulta la base). Desde /home/fastchat/fastchatdj:

    set -a && . /etc/fastchatdj.env && set +a && PYTHONDONTWRITEBYTECODE=1 \\
    DJANGO_SETTINGS_MODULE=previa_settings PYTHONPATH=/home/fastchat/staging_diseno/previa \\
    venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_conexiones
"""
import importlib.util
import json
import os
import re
import tempfile
import unittest
from contextlib import nullcontext
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

import requests  # noqa: E402
from django.conf import settings  # noqa: E402
from django.contrib.auth.models import AnonymousUser  # noqa: E402
from django.db.backends.base.base import BaseDatabaseWrapper  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.template.loader import get_template, render_to_string  # noqa: E402
from django.test import RequestFactory, override_settings  # noqa: E402
from django.urls import Resolver404, path  # noqa: E402

import whatsapp.estado_compartido  # noqa: E402,F401
from core.crypto import encrypt_text  # noqa: E402
from meta.urls import build_graph_url  # noqa: E402,F401
from seguridad import conexiones as cx  # noqa: E402
from seguridad import perfiles  # noqa: E402
from seguridad import view_conexiones as vista  # noqa: E402

RUTA = '/seguridad/conexiones/'
BASE = 'https://mensajeria.ejemplo.com'
SECRETO_META = 'metaSecretoDePrueba000000009f3c'
SECRETO_TIKTOK = 'tiktokSecretoDePrueba0000Q7xz'
SECRETO_NEGOCIO = 'negocioSecretoDePrueba000K2mw'
RUTAS_ACTIVAS = {'/', '/privacidad/', '/terminosycondiciones/', '/whatsapp/meta/oauth/callback/',
                 '/whatsapp/meta_webhook/', '/instagram/webhook/', '/facebook/webhook/', '/tiktok/webhook/'}
PLANTILLAS = Path(settings.BASE_DIR) / 'templates' / 'seguridad' / 'conexiones'
SCRIPT_MENU = Path(settings.BASE_DIR) / 'scripts' / 'agregar_menu_conexiones.py'
RUTA_ACTIVA_REAL = cx._ruta_activa
SIN_TRANSACCION = SimpleNamespace(atomic=lambda *a, **k: nullcontext())
ESTATICOS = Path(settings.BASE_DIR) / 'static'

urlpatterns = [
    path('seguridad/conexiones/', vista.conexiones_view),
    path('login/', lambda request: HttpResponse('login'), name='login'),
    path('logout/', lambda request: HttpResponse('logout'), name='logout_url'),
]


class UsuarioFalso:
    def __init__(self, pk=1, superusuario=True, grupos=(), staff=True, activo=True):
        self.pk = self.id = pk
        self.is_superuser = superusuario
        self.is_staff = staff
        self.is_active = activo
        self.is_authenticated = True
        self._grupos = set(grupos)
        self.groups = self

    def filter(self, name=None):
        return mock.Mock(exists=mock.Mock(return_value=name in self._grupos))

    def all(self):
        return []


def tramite(estado, dias=1, nota=''):
    fecha = '' if estado == cx.PENDIENTE else (date.today() - timedelta(days=dias)).isoformat()
    return json.dumps({'estado': estado, 'fecha': fecha, 'nota': nota,
                       'actualizado': datetime.now().isoformat(timespec='seconds')})


def sin_panel(cuerpo):
    """La respuesta de una acción sin el HTML repintado: desde el 2026-12-06 la pestaña Credenciales muestra los secretos
    al administrador (decisión del dueño), así que el panel los trae; el resto de la respuesta nunca."""
    return {clave: valor for clave, valor in cuerpo.items() if clave not in ('panel', 'general', 'pestanas')}


def respuesta_http(estado, cuerpo):
    return SimpleNamespace(status_code=estado, json=lambda: cuerpo)


class SinBase(unittest.TestCase):
    """Base cortada, filas en memoria, transacción simulada y URLs del sitio fijas."""

    def setUp(self):
        self.accesos_a_la_base = []

        def bloquear(conexion):
            self.accesos_a_la_base.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear))
        for ajuste in (override_settings(ROOT_URLCONF=__name__, URL_GENERAL=BASE, BASE_URL_PRODUCCION=BASE),):
            ajuste.enable()
            self.addCleanup(ajuste.disable)
        self.filas = {}
        self.etiquetas = {}
        self.fila_meta = SimpleNamespace(
            app_id='1029384756102938', app_secret=SECRETO_META, config_id='887766554433221', business_id='',
            system_user_id='', system_user_token='', es_tech_provider=True,
            fecha_modificacion=datetime.now() - timedelta(days=30), fecha_registro=datetime.now() - timedelta(days=90))
        self.meta = (self.fila_meta, self.fila_meta.app_id, SECRETO_META, 'pantalla')
        self.parchear(mock.patch.object(cx, '_filas', side_effect=lambda: dict(self.filas)))
        self.parchear(mock.patch.object(cx, '_guardar_fila', side_effect=self._guardar_fila))
        self.parchear(mock.patch.object(cx, '_meta_actual', side_effect=lambda: self.meta))
        self.parchear(mock.patch.object(cx, '_ruta_activa', side_effect=lambda ruta: ruta in RUTAS_ACTIVAS))
        self.parchear(mock.patch.object(cx, 'cuentas_activas_meta', return_value={}))
        self.parchear(mock.patch.object(cx, 'cuentas_tiktok_conectadas', return_value=0))
        self.parchear(mock.patch('seguridad.permisos_redes._cuentas_guardadas', return_value=[]))
        self.parchear(mock.patch.object(cx, '_fallos_recientes', return_value={'redes': [], 'total': 0, 'dias': 7}))
        self.parchear(mock.patch('seguridad.estado_meta.evidencia_local', return_value={}))
        self.parchear(mock.patch.object(cx, 'freno_de_prueba', return_value=True))
        self.parchear(mock.patch.object(cx, '_numeros_baileys', return_value=0))
        self.parchear(mock.patch.object(cx, 'transaction', SIN_TRANSACCION))
        self.parchear(mock.patch.object(vista, 'transaction', SIN_TRANSACCION))
        self.parchear(mock.patch.object(perfiles, 'rutas_administrativas',
                                        return_value=perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS))
        self.parchear(mock.patch.object(vista, 'addData'))
        self.parchear(mock.patch.object(vista, '_form_meta', return_value=None))
        self.log = self.parchear(mock.patch.object(vista, 'log'))
        self.render = self.parchear(mock.patch.object(vista, 'render', return_value=HttpResponse('pantalla')))
        self.cupo = self.parchear(mock.patch('whatsapp.estado_compartido.incr', return_value=1))
        self.get = self.parchear(mock.patch('requests.get', side_effect=AssertionError('Llamada de red no esperada')))
        self.fabrica = RequestFactory(SERVER_NAME='127.0.0.1')

    def tearDown(self):
        self.assertEqual(self.accesos_a_la_base, [], 'Se intentó usar la base de datos')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def _guardar_fila(self, clave, valor, etiqueta):
        self.assertTrue(clave.startswith(cx.PREFIJO), clave)
        self.filas[clave] = valor
        self.etiquetas[clave] = etiqueta

    def peticion(self, metodo='get', datos=None, usuario=None, perfil=perfiles.ADMINISTRATIVO, ajax=False,
                 sin_csrf=True, **extra):
        if ajax:
            extra['HTTP_X_REQUESTED_WITH'] = 'XMLHttpRequest'
        request = getattr(self.fabrica, metodo)(RUTA, data=datos or {}, **extra)
        request.user = usuario or UsuarioFalso()
        request.session = {perfiles.CLAVE_SESION: perfil}
        request.is_ajax = ajax
        request._messages = mock.MagicMock()
        if sin_csrf:
            request._dont_enforce_csrf_checks = True
        return request

    def responder(self, datos, **kwargs):
        respuesta = vista.conexiones_view(self.peticion('post', datos, ajax=True, **kwargs))
        return respuesta, json.loads(respuesta.content)

    def contexto(self):
        return self.render.call_args[0][2]

    def cargar_tiktok(self):
        self.filas.update({
            'conexion_tiktok_client_key': 'awdemo7k2m9x4q1z8c',
            'conexion_tiktok_client_secret': encrypt_text(SECRETO_TIKTOK),
        })


class AccesoTest(SinBase):
    def test_superusuario_administrativo_ve_la_pantalla(self):
        respuesta = vista.conexiones_view(self.peticion())
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(self.render.call_args[0][1], 'seguridad/conexiones/panel.html')
        datos = self.contexto()
        self.assertEqual([red['clave'] for red in datos['redes']], list(cx.REDES))
        self.assertEqual((datos['activa'], datos['base_publica']), ('meta', BASE))
        self.assertEqual(datos['titulo'], vista.TITULO)
        self.assertEqual(datos['descripcion'], vista.DESCRIPCION)
        self.assertIn('no-cache', respuesta['Cache-Control'])

    def test_la_pestana_pedida_se_abre_y_lo_desconocido_cae_en_meta(self):
        for pedida, esperada in (('linkedin', 'linkedin'), ('guia', 'guia'), ('otra', 'meta'), ('', 'meta')):
            vista.conexiones_view(self.peticion(datos={'red': pedida}))
            self.assertEqual(self.contexto()['activa'], esperada, pedida)

    def test_superusuario_en_perfil_cliente_no_entra_aunque_la_ruta_no_este_en_la_lista(self):
        with mock.patch.object(perfiles, 'rutas_administrativas', return_value=()), \
                mock.patch.object(cx, 'guardar_credenciales') as guardar:
            respuesta = vista.conexiones_view(self.peticion(perfil=perfiles.CLIENTE))
            self.assertEqual((respuesta.status_code, respuesta['Location']), (302, perfiles.INICIO))
            respuesta, cuerpo = self.responder({'action': 'guardar_credenciales', 'red': 'tiktok'},
                                               perfil=perfiles.CLIENTE)
        self.assertEqual(respuesta.status_code, 403)
        self.assertTrue(cuerpo['error'])
        guardar.assert_not_called()
        self.render.assert_not_called()

    def test_con_la_ruta_en_la_lista_administrativa_el_bloqueo_llega_antes(self):
        rutas = perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS + (RUTA,)
        with mock.patch.object(perfiles, 'rutas_administrativas', return_value=rutas), \
                mock.patch.object(vista, '_accion', side_effect=AssertionError('no debía llegar')):
            respuesta, cuerpo = self.responder({'action': 'probar', 'red': 'meta'}, perfil=perfiles.CLIENTE)
        self.assertEqual(respuesta.status_code, 403)
        self.assertIn('perfil administrativo', cuerpo['message'])

    def test_administrador_sin_superusuario_no_entra_ni_por_ajax(self):
        usuario = UsuarioFalso(superusuario=False, grupos=(perfiles.GRUPO_ADMINISTRACION,))
        with mock.patch('core.funciones_menu.modulos_del_rol', return_value=[]), \
                mock.patch('django.shortcuts.render', return_value=HttpResponse('sin seccion', status=403)) as pantalla, \
                mock.patch('core.funciones.addData'), mock.patch.object(cx, 'guardar_tramite') as guardar:
            respuesta = vista.conexiones_view(self.peticion(usuario=usuario))
            self.assertEqual(respuesta.status_code, 403)
            self.assertEqual(pantalla.call_args.args[1], 'seguridad/sin_seccion.html')
            respuesta = vista.conexiones_view(self.peticion(usuario=usuario, ajax=True))
            self.assertEqual(respuesta.status_code, 403)
            respuesta, cuerpo = self.responder({'action': 'guardar_tramite', 'red': 'meta'}, usuario=usuario)
            self.assertEqual(respuesta.status_code, 403)
        guardar.assert_not_called()
        self.render.assert_not_called()

    def test_sin_sesion_va_al_login(self):
        request = self.peticion()
        request.user = AnonymousUser()
        respuesta = vista.conexiones_view(request)
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(respuesta['Location'].startswith('/login/'))

    def test_post_sin_token_csrf_se_rechaza(self):
        request = self.peticion('post', {'action': 'guardar_credenciales', 'red': 'tiktok',
                                         'client_key': 'awdemo7k2m9x4q1z8c', 'client_secret': SECRETO_TIKTOK},
                                sin_csrf=False)
        respuesta = vista.conexiones_view(request)
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.filas, {})

    def test_solo_get_y_post(self):
        self.assertEqual(vista.conexiones_view(self.peticion('put')).status_code, 405)

    def test_accion_o_red_desconocida(self):
        for datos in ({'action': 'borrar', 'red': 'meta'}, {'action': 'probar', 'red': 'x'}, {}):
            respuesta, cuerpo = self.responder(datos)
            self.assertEqual(respuesta.status_code, 400)
            self.assertEqual(cuerpo['message'], 'No se reconoce la acción.')


class CredencialesTest(SinBase):
    def test_guardar_cifra_el_secreto_y_nunca_lo_devuelve(self):
        respuesta, cuerpo = self.responder({'action': 'guardar_credenciales', 'red': 'tiktok',
                                            'client_key': 'awdemo7k2m9x4q1z8c', 'client_secret': SECRETO_TIKTOK})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.assertFalse(cuerpo['error'])
        guardado = self.filas['conexion_tiktok_client_secret']
        self.assertTrue(guardado.startswith('gAAAAA'))
        self.assertNotIn(SECRETO_TIKTOK, guardado)
        self.assertEqual(self.filas['conexion_tiktok_client_key'], 'awdemo7k2m9x4q1z8c')
        texto = json.dumps(sin_panel(cuerpo), ensure_ascii=False)
        self.assertNotIn(SECRETO_TIKTOK, texto)
        self.assertNotIn(guardado, json.dumps(cuerpo, ensure_ascii=False))
        self.assertIn(f'value="{SECRETO_TIKTOK}"', cuerpo['panel'])
        self.assertIn('name="csrfmiddlewaretoken"', cuerpo['panel'])
        for parcial in ('pestanas', 'panel', 'general'):
            self.assertIn(parcial, cuerpo)
        mensaje = self.log.call_args[0][0]
        self.assertIn('client_secret', mensaje)
        self.assertNotIn(SECRETO_TIKTOK, mensaje)

    def test_secreto_vacio_conserva_el_guardado(self):
        self.cargar_tiktok()
        anterior = self.filas['conexion_tiktok_client_secret']
        self.assertEqual(cx.guardar_credenciales('tiktok', {'client_key': 'otraclave1234', 'client_secret': ''}),
                         ['client_key'])
        self.assertEqual(self.filas['conexion_tiktok_client_secret'], anterior)
        self.assertEqual(cx.guardar_credenciales('tiktok', {'client_key': 'otraclave1234'}), [])

    def test_errores_por_campo_sin_eco_del_valor(self):
        casos = (
            ({'client_key': '', 'client_secret': ''}, {'client_key', 'client_secret'}),
            ({'client_key': 'con espacios', 'client_secret': 'corto'}, {'client_key', 'client_secret'}),
            ({'client_key': 'awdemo7k2m9x4q1z8c', 'client_secret': 'tiene un espacio 123'}, {'client_secret'}),
            ({'client_key': 'awdemo7k2m9x4q1z8c', 'client_secret': encrypt_text('ya-cifrado-12345')},
             {'client_secret'}),
        )
        for datos, campos in casos:
            respuesta, cuerpo = self.responder({'action': 'guardar_credenciales', 'red': 'tiktok', **datos})
            self.assertEqual(respuesta.status_code, 400, datos)
            self.assertEqual(set(cuerpo['campos']), campos, datos)
            self.assertEqual(cuerpo['message'], 'Revisa los datos marcados.')
            for valor in datos.values():
                if valor:
                    self.assertNotIn(valor, json.dumps(cuerpo, ensure_ascii=False))
        self.assertEqual(self.filas, {})

    def test_grupo_opcional_solo_se_valida_si_se_llena(self):
        datos = {'client_key': 'awdemo7k2m9x4q1z8c', 'client_secret': SECRETO_TIKTOK}
        self.assertEqual(cx.guardar_credenciales('tiktok', datos), ['client_key', 'client_secret'])
        with self.assertRaises(cx.ErrorDeValidacion) as error:
            cx.guardar_credenciales('tiktok', {**datos, 'business_app_id': '7123456789'})
        self.assertEqual(set(error.exception.errores), {'business_secret'})
        cambiados = cx.guardar_credenciales('tiktok', {'client_key': 'awdemo7k2m9x4q1z8c',
                                                       'business_app_id': '7123456789',
                                                       'business_secret': SECRETO_NEGOCIO})
        self.assertEqual(cambiados, ['business_app_id', 'business_secret'])

    def test_secreto_que_ya_no_se_descifra(self):
        self.filas.update({'conexion_tiktok_client_key': 'awdemo7k2m9x4q1z8c',
                           'conexion_tiktok_client_secret': 'gAAAAA' + 'x' * 80})
        red = cx.red_para_pantalla('tiktok')
        self.assertTrue(red['credenciales']['ilegible'])
        self.assertIn('ya no se puede leer', render_to_string('seguridad/conexiones/_red.html',
                                                              {'red': red, 'ruta': RUTA}))
        with self.assertRaises(cx.ErrorDeValidacion) as error:
            cx.guardar_credenciales('tiktok', {'client_key': 'awdemo7k2m9x4q1z8c'})
        self.assertEqual(set(error.exception.errores), {'client_secret'})

    def test_meta_no_se_guarda_aqui(self):
        respuesta, cuerpo = self.responder({'action': 'guardar_credenciales', 'red': 'meta', 'app_id': '1'})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('red', cuerpo['campos'])

    def test_cambiar_credenciales_invalida_la_ultima_prueba(self):
        self.cargar_tiktok()
        self.filas['conexion_tiktok_prueba'] = json.dumps({'ok': True, 'fecha': datetime.now().isoformat(),
                                                           'pasos': []})
        cx.guardar_credenciales('tiktok', {'client_key': 'otraclave1234'})
        self.assertEqual(self.filas['conexion_tiktok_prueba'], '')


class TramitesTest(SinBase):
    def test_ningun_tramite_se_guarda_a_mano(self):
        ayer = (date.today() - timedelta(days=1)).isoformat()
        for red, definicion in cx._DEFINICION.items():
            for definido in definicion['tramites']:
                respuesta, cuerpo = self.responder({'action': 'guardar_tramite', 'red': red,
                                                    'tramite': definido['clave'], 'estado': cx.APROBADO,
                                                    'fecha': ayer, 'nota': 'hecho'})
                self.assertEqual(respuesta.status_code, 400, (red, definido['clave']))
                self.assertEqual(cuerpo['campos'], {'tramite': 'Este trámite se comprueba con el botón «Comprobar» de '
                                                               'Estado.'})
        self.assertEqual(self.filas, {})

    def manual(self):
        """Las validaciones de `guardar_tramite` para un trámite que no tuviera «Comprobar» (hoy no queda ninguno)."""
        self.parchear(mock.patch('seguridad.comprobar_pasos.funcion', return_value=None))

    def test_guardar_tramite_con_fecha_y_nota_limpia(self):
        self.manual()
        ayer = (date.today() - timedelta(days=1)).isoformat()
        respuesta, cuerpo = self.responder({'action': 'guardar_tramite', 'red': 'meta',
                                            'tramite': 'verificacion_negocio',
                                            'estado': cx.APROBADO, 'fecha': ayer, 'nota': ' Caso\x00 1845\n  ok '})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        dato = json.loads(self.filas['conexion_meta_tramite_verificacion_negocio'])
        self.assertEqual((dato['estado'], dato['fecha'], dato['nota']), (cx.APROBADO, ayer, 'Caso 1845 ok'))
        self.assertIn('Verificación del negocio aprobada', self.log.call_args[0][0])

    def test_validaciones(self):
        self.manual()
        manana = (date.today() + timedelta(days=1)).isoformat()
        casos = (
            ({'tramite': 'otro', 'estado': cx.APROBADO}, {'tramite'}),
            ({'tramite': 'app_publicada', 'estado': cx.EN_REVISION}, {'estado'}),
            ({'tramite': 'verificacion_negocio', 'estado': cx.APROBADO, 'fecha': manana}, {'fecha'}),
            ({'tramite': 'verificacion_negocio', 'estado': cx.APROBADO, 'fecha': '31/12/2025'}, {'fecha'}),
            ({'tramite': 'verificacion_negocio', 'estado': cx.APROBADO, 'nota': 'x' * (cx.LARGO_NOTA + 1)}, {'nota'}),
        )
        for datos, campos in casos:
            respuesta, cuerpo = self.responder({'action': 'guardar_tramite', 'red': 'meta', **datos})
            self.assertEqual(respuesta.status_code, 400, datos)
            self.assertEqual(set(cuerpo['campos']), campos, datos)
        self.assertEqual(self.filas, {})

    def test_pendiente_borra_la_fecha_y_aprobado_sin_fecha_usa_hoy(self):
        with mock.patch('seguridad.comprobar_pasos.funcion', return_value=None):
            cx.guardar_tramite('tiktok', 'revision_app', cx.APROBADO, '', '')
            self.assertEqual(json.loads(self.filas['conexion_tiktok_tramite_revision_app'])['fecha'],
                             date.today().isoformat())
            cx.guardar_tramite('tiktok', 'revision_app', cx.PENDIENTE, '2025-01-01', '')
            self.assertEqual(json.loads(self.filas['conexion_tiktok_tramite_revision_app'])['fecha'], '')
        for red, tramite in (('youtube', 'api_habilitada'), ('linkedin', 'nivel_estandar'), ('tiktok', 'urls_registradas'),
                             ('tiktok', 'auditoria_publicacion'), ('meta', 'acceso_avanzado')):
            with self.assertRaises(cx.ErrorDeValidacion):
                cx.guardar_tramite(red, tramite, cx.APROBADO, '', '')
            self.assertNotIn(f'conexion_{red}_tramite_{tramite}', self.filas)


class UrlsTest(SinBase):
    def test_urls_de_la_configuracion_y_no_del_host(self):
        vista.conexiones_view(self.peticion(HTTP_HOST='atacante.example'))
        meta = next(red for red in self.contexto()['redes'] if red['clave'] == 'meta')
        valores = {dato['clave']: dato['valor'] for dato in meta['datos']}
        self.assertEqual(valores['webhook_whatsapp'], BASE + '/whatsapp/meta_webhook/')
        self.assertEqual(valores['dominio'], 'mensajeria.ejemplo.com')
        html = render_to_string('seguridad/conexiones/_red.html', {'red': meta, 'ruta': RUTA})
        self.assertIn(BASE + '/whatsapp/meta/oauth/callback/', html)
        self.assertNotIn('atacante', html)

    def test_base_publica_solo_https_sin_ruta_ni_credenciales(self):
        for general, produccion, esperada in (
                ('https://a.ejemplo.com/', '', 'https://a.ejemplo.com'),
                ('http://a.ejemplo.com', 'https://b.ejemplo.com', 'https://b.ejemplo.com'),
                ('https://a.ejemplo.com/panel', '', ''),
                ('https://usuario@a.ejemplo.com', '', ''),
                ('https://a.ejemplo.com?x=1', '', ''),
                ('', '', '')):
            with override_settings(URL_GENERAL=general, BASE_URL_PRODUCCION=produccion):
                self.assertEqual(cx.base_publica(), esperada, general)

    def test_sin_base_publica_no_hay_nada_que_copiar(self):
        with override_settings(URL_GENERAL='', BASE_URL_PRODUCCION=''):
            red = cx.red_para_pantalla('tiktok')
        self.assertFalse(any(dato['copiable'] for dato in red['datos']))
        self.assertIn('No disponible', render_to_string('seguridad/conexiones/_red.html', {'red': red, 'ruta': RUTA}))

    def test_rutas_reservadas_se_marcan(self):
        red = cx.red_para_pantalla('linkedin')
        oauth = next(dato for dato in red['datos'] if dato['clave'] == 'oauth')
        self.assertIs(oauth['activa'], False)
        self.assertFalse(red['flujo_activo'])
        self.assertIn('Reservada', render_to_string('seguridad/conexiones/_red.html', {'red': red, 'ruta': RUTA}))

    def test_ruta_activa_usa_el_resolvedor(self):
        with mock.patch.object(cx, 'resolve', side_effect=Resolver404):
            self.assertFalse(RUTA_ACTIVA_REAL('/linkedin/oauth/callback/'))
        with mock.patch.object(cx, 'resolve', return_value=object()):
            self.assertTrue(RUTA_ACTIVA_REAL('/whatsapp/meta_webhook/'))


class ProbarTest(SinBase):
    def probar(self, red):
        return self.responder({'action': 'probar', 'red': red})

    def test_meta_lee_los_webhooks_sin_guardar_el_secreto(self):
        self.get.side_effect = None
        self.get.return_value = respuesta_http(200, {'data': [
            {'object': 'whatsapp_business_account', 'callback_url': BASE + '/whatsapp/meta_webhook/', 'active': True,
             'fields': [{'name': 'messages'}]},
            {'object': 'instagram', 'callback_url': BASE + '/whatsapp/instagram_webhook/', 'active': True},
        ]})
        respuesta, cuerpo = self.probar('meta')
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        url, = self.get.call_args[0]
        self.assertRegex(url, r'^https://graph\.facebook\.com/v[0-9.]+/1029384756102938/subscriptions$')
        conexion, lectura = self.get.call_args[1]['timeout']
        self.assertLessEqual(conexion + lectura, 10)
        self.assertIs(self.get.call_args[1]['allow_redirects'], False)
        guardado = self.filas['conexion_meta_prueba']
        self.assertNotIn(SECRETO_META, guardado)
        resultado = json.loads(guardado)
        self.assertTrue(resultado['ok'])
        self.assertEqual([paso['estado'] for paso in resultado['pasos']], ['ok', 'ok', 'ok', 'aviso'])
        self.assertIn('ruta anterior', resultado['pasos'][2]['detalle'])
        self.assertNotIn(SECRETO_META, json.dumps(sin_panel(cuerpo), ensure_ascii=False))
        self.assertIn('data-cx-capacidad="whatsapp"', cuerpo['panel'])
        self.assertIn('Meta acepta la app y el webhook apunta a este sitio.', cuerpo['panel'])

    def test_meta_errores_en_espanol_sin_texto_de_la_excepcion(self):
        casos = (
            (respuesta_http(400, {'error': {'code': 190, 'message': 'Invalid OAuth'}}), 'error 190'),
            (requests.Timeout(f'access_token=1|{SECRETO_META}'), 'no respondió a tiempo'),
            (requests.ConnectionError(f'access_token=1|{SECRETO_META}'), 'No se pudo conectar'),
            (respuesta_http(403, None), 'estado HTTP 403'),
            (respuesta_http(500, None), 'fallo temporal'),
        )
        for respuesta, texto in casos:
            self.get.side_effect = respuesta if isinstance(respuesta, Exception) else None
            self.get.return_value = respuesta
            _respuesta, cuerpo = self.probar('meta')
            self.assertEqual(cuerpo['tono'], 'aviso')
            resultado = json.loads(self.filas['conexion_meta_prueba'])
            self.assertFalse(resultado['ok'])
            self.assertIn(texto, resultado['pasos'][0]['detalle'])
            self.assertNotIn(SECRETO_META, self.filas['conexion_meta_prueba'] + json.dumps(sin_panel(cuerpo)))

    def test_tiktok_prueba_la_app_principal_y_no_la_de_mensajeria(self):
        self.filas.update({'conexion_tiktok_business_app_id': '7123456789',
                           'conexion_tiktok_business_secret': encrypt_text(SECRETO_NEGOCIO)})
        _respuesta, cuerpo = self.probar('tiktok')
        resultado = json.loads(self.filas['conexion_tiktok_prueba'])
        self.assertEqual(resultado['resultado'], cx.NO)
        self.assertIn('Client key y el Client secret de Producción', resultado['pasos'][0]['detalle'])
        self.get.assert_not_called()
        self.assertNotIn(SECRETO_NEGOCIO, self.filas['conexion_tiktok_prueba'] + json.dumps(sin_panel(cuerpo)))

    def test_linkedin_y_youtube_sin_credenciales_dicen_que_no_funciona_sin_llamar_a_la_red(self):
        for red in ('linkedin', 'youtube'):
            respuesta, cuerpo = self.probar(red)
            self.assertEqual(respuesta.status_code, 200, cuerpo)
            self.assertIn('Funciona: No', cuerpo['panel'])
        self.get.assert_not_called()

    def test_limite_de_pruebas_compartido(self):
        self.cupo.return_value = vista.PRUEBAS_POR_VENTANA + 1
        respuesta, cuerpo = self.probar('meta')
        self.assertEqual(respuesta.status_code, 429)
        self.assertEqual(self.cupo.call_args[0][0], 'conexiones:prueba:1:meta')
        self.assertEqual(self.cupo.call_args[1]['ttl'], vista.VENTANA_PRUEBAS_SEG)
        self.cupo.side_effect = ConnectionError('redis caído')
        with self.assertLogs('seguridad.view_conexiones', level='ERROR'):
            respuesta, cuerpo = self.probar('meta')
        self.assertEqual(respuesta.status_code, 429)
        self.get.assert_not_called()
        self.assertNotIn('conexion_meta_prueba', self.filas)

    def test_fallo_inesperado_responde_generico(self):
        with mock.patch.object(cx, 'probar_conexion', side_effect=RuntimeError(f'detalle {SECRETO_META}')), \
                self.assertLogs('seguridad.view_conexiones', level='ERROR') as registro:
            respuesta, cuerpo = self.probar('meta')
        self.assertEqual(respuesta.status_code, 500)
        self.assertEqual(cuerpo['message'], 'No se pudo completar la acción. Vuelve a intentarlo.')
        self.assertNotIn(SECRETO_META, ' '.join(registro.output))


class ResumenTest(SinBase):
    def test_estados_por_red(self):
        self.cargar_tiktok()
        self.filas['conexion_tiktok_tramite_revision_app'] = tramite(cx.EN_REVISION)
        for clave in ('urls_registradas', 'verificacion_negocio', 'acceso_avanzado', 'app_publicada'):
            self.filas['conexion_meta_tramite_' + clave] = tramite(cx.APROBADO)
        self.filas['conexion_meta_prueba'] = json.dumps({'ok': True, 'fecha': datetime.now().isoformat(), 'pasos': [
            {'texto': 'Identificador y secreto de la app', 'estado': 'ok'},
            {'texto': 'Webhook de WhatsApp', 'estado': 'ok'}]})
        resumen = cx.resumen_conexiones()
        self.assertEqual([fila['clave'] for fila in resumen], list(cx.REDES))
        estados = {fila['clave']: fila['estado'] for fila in resumen}
        self.assertEqual(estados, {'meta': cx.FUNCIONA_MANUAL, 'instagram': cx.SIN_CONFIGURAR, 'tiktok': cx.INCOMPLETA,
                                   'linkedin': cx.SIN_CONFIGURAR, 'youtube': cx.SIN_CONFIGURAR})
        for fila in resumen:
            self.assertEqual(set(fila), {'clave', 'nombre', 'estado', 'detalle', 'url'})
            self.assertEqual(fila['url'], f"{RUTA}?red={fila['clave']}")
        self.assertNotIn(SECRETO_TIKTOK, json.dumps(resumen))

    def test_no_lanza_si_no_se_puede_leer(self):
        with mock.patch.object(cx, '_leer', side_effect=RuntimeError('caída')), self.assertLogs('seguridad.conexiones'):
            resumen = cx.resumen_conexiones()
        self.assertEqual({fila['estado'] for fila in resumen}, {cx.INCOMPLETA})
        self.assertEqual(len(resumen), len(cx.REDES))

    def test_red_disponible(self):
        self.assertTrue(cx.red_disponible('meta'))
        self.assertFalse(cx.red_disponible('tiktok'))
        self.filas.update({'conexion_tiktok_business_app_id': '7123456789',
                           'conexion_tiktok_business_secret': encrypt_text(SECRETO_NEGOCIO)})
        self.assertFalse(cx.red_disponible('tiktok'))
        self.cargar_tiktok()
        self.assertTrue(cx.red_disponible('tiktok'))
        self.assertFalse(cx.red_disponible('otra'))
        self.meta = (None, '', '', 'servidor')
        self.assertFalse(cx.red_disponible('meta'))
        with mock.patch.object(cx, 'credenciales_de', side_effect=RuntimeError), \
                self.assertLogs('seguridad.conexiones'):
            self.assertFalse(cx.red_disponible('youtube'))


class PlantillasTest(SinBase):
    def contexto_base(self):
        usuario = SimpleNamespace(is_authenticated=True, is_superuser=True, is_staff=True, pk=1, id=1,
                                  first_name='Admin', username='admin', get_full_name='Admin',
                                  groups_str='Administrador', get_foto_gris='')
        request = SimpleNamespace(user=usuario, path=RUTA, get_full_path=RUTA, GET={}, session={})
        return {'request': request, 'titulo': vista.TITULO, 'descripcion': vista.DESCRIPCION, 'nombreempresa': 'X',
                'perfil_activo': perfiles.ADMINISTRATIVO, 'csrf_token': 'token-de-prueba',
                'ruta_lista': [['/panel/', 'Inicio']], 'grupos': [], 'modulos_id': []}

    def test_pagina_completa(self):
        self.cargar_tiktok()
        html = render_to_string('seguridad/conexiones/panel.html',
                                {**self.contexto_base(), **cx.contexto_pantalla('tiktok')})
        self.assertEqual(len(re.findall(r'data-cx-red="', html)), len(cx.REDES) + 3)
        self.assertIn('id="cx-panel-fallos"', html)
        self.assertRegex(html, r'class="nav-link[^"]*\bactive" id="cx-pestana-tiktok"')
        self.assertNotRegex(html, r'class="nav-link[^"]*\bactive" id="cx-pestana-meta"')
        self.assertRegex(html, r'class="tab-pane fade show active" id="cx-panel-tiktok"')
        self.assertIn('/static/js/seguridad/conexiones.js', html)
        self.assertIn('/static/css/seguridad/conexiones.css', html)
        self.assertIn(f'value="{SECRETO_TIKTOK}"', html)
        self.assertNotIn(self.filas['conexion_tiktok_client_secret'], html)

    def test_fallo_de_lectura_muestra_aviso(self):
        html = render_to_string('seguridad/conexiones/panel.html', {**self.contexto_base(), 'fallo_lectura': True,
                                                                     'ruta': RUTA})
        self.assertIn('No se pudo leer el estado de las conexiones', html)
        self.assertNotIn('data-cx-red="', html)

    def test_datos_guardados_se_escapan(self):
        self.filas['conexion_linkedin_tramite_app_verificada'] = tramite(cx.EN_REVISION,
                                                                         nota='<script>alert(1)</script>')
        html = render_to_string('seguridad/conexiones/_red.html',
                                {'red': cx.red_para_pantalla('linkedin'), 'ruta': RUTA})
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)

    def test_reglas_de_las_plantillas_y_estaticos(self):
        for archivo in sorted(PLANTILLAS.glob('*.html')):
            texto = archivo.read_text(encoding='utf-8')
            get_template(f'seguridad/conexiones/{archivo.name}')
            for prohibido in ('|safe', '{#', '<!--', '<style', 'style="', '{% static', 'autoescape off'):
                self.assertNotIn(prohibido, texto, archivo.name)
            for etiqueta in re.findall(r'<a [^>]*target="_blank"[^>]*>', texto):
                self.assertIn('rel="noopener noreferrer"', etiqueta, archivo.name)
                self.assertRegex(etiqueta, r'href="(https://|\{\{ (red\.consola|item\.consola\.url|doc\.doc_url|ultima\.doc_url|pm\.consola\.url|pm\.doc_verificacion|pm\.doc_niveles|pm\.doc_revision|pm\.url_meta|red\.permisos\.url_meta|enlace\.url) \}\}")',
                                 archivo.name)
        self.assertTrue(all(red['consola'].startswith('https://') for red in cx._DEFINICION.values()))
        css = (ESTATICOS / 'css' / 'seguridad' / 'conexiones.css').read_text(encoding='utf-8')
        self.assertNotIn('/*', css)
        self.assertIsNone(re.search(r'#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(', css), 'colores fijos en el CSS')
        self.assertIn('var(--bs-primary)', css)
        estado = (ESTATICOS / 'css' / 'seguridad' / 'estado_meta.css').read_text(encoding='utf-8')
        self.assertNotIn('/*', estado)
        self.assertIsNone(re.search(r'#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(', estado), 'colores fijos en el CSS')
        js = (ESTATICOS / 'js' / 'seguridad' / 'conexiones.js').read_text(encoding='utf-8')
        self.assertNotIn('/*', js)
        self.assertFalse([linea for linea in js.splitlines() if linea.strip().startswith('//')])
        self.assertNotIn('innerHTML = respuesta.message', js)

    def test_insignias_de_bootstrap(self):
        for clase in (*cx.INSIGNIA_ESTADO.values(), *cx.INSIGNIA_PASO.values()):
            self.assertRegex(clase, r'^bg-(success|warning|secondary|info|danger)( text-dark)?$')
        self.assertEqual(set(cx.INSIGNIA_PASO), set(cx.TEXTO_PASO))
        self.assertEqual(set(cx.INSIGNIA_ESTADO), set(cx.TEXTO_ESTADO))


class PestanasInternasTest(SinBase):
    def pintar(self, clave):
        return render_to_string('seguridad/conexiones/_red.html',
                                {'red': cx.red_para_pantalla(clave), 'ruta': RUTA, 'hoy': date.today().isoformat()})

    def test_cada_red_tiene_sus_pestanas_y_empieza_en_estado(self):
        claves = [clave for clave, _nombre in cx.SUBPESTANAS]
        self.assertEqual(claves, ['estado', 'datos', 'credenciales', 'permisos', 'tramites', 'prueba', 'guia'])
        self.assertEqual([c for c, _n in cx.SUBPESTANAS_META], ['estado', 'credenciales', 'permisos', 'datos', 'guia'])
        for red in cx.REDES:
            html = self.pintar(red)
            propias = [c for c, _n in cx.SUBPESTANAS_DE_RED.get(red, cx.SUBPESTANAS)]
            self.assertEqual(re.findall(r'data-cx-subpestana="([a-z]+)"', html), propias, red)
            for clave in propias:
                self.assertIn(f'aria-controls="cx-{red}-sub-{clave}"', html)
                self.assertEqual(html.count(f'id="cx-{red}-sub-{clave}"'), 1, (red, clave))
            self.assertEqual(len(re.findall(r'class="nav-link text-nowrap active"', html)), 1, red)
            self.assertIn(f'class="tab-pane fade show active" id="cx-{red}-sub-estado"', html)

    def test_lo_pendiente_enlaza_a_la_pestana_donde_se_resuelve(self):
        self.cargar_tiktok()
        self.filas['conexion_tiktok_tramite_revision_app'] = tramite(cx.EN_REVISION)
        red = cx.red_para_pantalla('tiktok')
        destinos = {item['texto']: item['destino'] for item in red['comprobacion']}
        self.assertEqual(destinos['Credenciales cargadas'], 'credenciales')
        self.assertEqual(destinos['Redirect URI y propiedades de URL registrados'], 'datos')
        self.assertEqual(destinos['Revisión de la app aprobada'], 'tramites')
        self.assertNotIn('Comprobación manual hecha', destinos)
        self.assertEqual(destinos['Acceso a Business Messaging API aprobado'], 'credenciales')
        self.assertEqual(destinos['Última comprobación correcta'], 'prueba')
        html = self.pintar('tiktok')
        pendientes = [item for item in red['comprobacion'] if item['estado'] != 'ok']
        self.assertEqual(len(re.findall(r'aria-label="[^"]*: ir a [^"]*"', html)), len(pendientes))
        for item in pendientes:
            self.assertIn(f'aria-label="{item["texto"]}: ir a {item["destino_texto"]}"', html)
            self.assertIn(f'id="cx-tiktok-sub-{item["destino"]}"', html)
            if item['tramite'] and not item['comprobable']:
                self.assertIn(f'id="cx-tramite-tiktok-{item["tramite"]}"', html)

    def test_todos_los_destinos_existen(self):
        validas = {clave for clave, _nombre in cx.SUBPESTANAS}
        for red in cx.REDES:
            for item in cx.red_para_pantalla(red)['comprobacion']:
                self.assertIn(item['destino'], validas, (red, item['texto']))

    def test_ids_unicos_en_toda_la_pagina(self):
        self.cargar_tiktok()
        contexto = {'request': SimpleNamespace(user=UsuarioFalso(), path=RUTA, get_full_path=RUTA, GET={}, session={}),
                    'csrf_token': 'token-de-prueba', 'ruta_lista': [], 'grupos': [], 'modulos_id': [],
                    **cx.contexto_pantalla('meta')}
        html = render_to_string('seguridad/conexiones/panel.html', contexto)
        inicio = html.index('id="cx"')
        ids = re.findall(r'\sid="([^"]+)"', html[inicio:])
        repetidos = sorted({valor for valor in ids if ids.count(valor) > 1})
        self.assertEqual(repetidos, [])
        self.assertIn('class="tab-content" id="cx-contenido"', html)
        self.assertIn('class="cx-desplazable" id="cx-pestanas"', html)


class ScriptMenuTest(SinBase):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location('agregar_menu_conexiones', SCRIPT_MENU)
        self.menu = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.menu)
        self.carpeta = tempfile.mkdtemp(prefix='menu_conexiones_')
        self.addCleanup(lambda: __import__('shutil').rmtree(self.carpeta, True))

    def test_respaldo_en_la_carpeta_de_respaldos_que_se_crea_si_falta(self):
        self.assertEqual(self.menu.DIRECTORIO_RESPALDO, '/home/fastchat/respaldos/menu')
        destino = os.path.join(self.carpeta, 'respaldos', 'menu')
        ruta = self.menu.ruta_respaldo(destino)
        self.assertTrue(os.path.isdir(destino))
        self.assertEqual(os.path.dirname(ruta), destino)
        self.assertRegex(os.path.basename(ruta), r'^menu_conexiones_respaldo_\d{8}_\d{6}\.json$')

    def test_aplicar_respalda_antes_y_marca_aplicado_al_terminar(self):
        seccion, rol = mock.MagicMock(pk=1), mock.MagicMock()
        destino = {'modulo': None, 'seccion': seccion, 'roles': [rol], 'rol_por_defecto': None}
        with mock.patch('seguridad.models.Modulo') as modulo, mock.patch('seguridad.models.GroupModulo'), \
                mock.patch('django.db.transaction.atomic', side_effect=lambda *a, **k: nullcontext()):
            modulo.return_value.id = 77
            modulo.return_value.modulogrupo_set.exclude.return_value = []
            ruta = self.menu.aplicar(destino, os.path.join(self.carpeta, 'nueva'))
        respaldo = json.loads(Path(ruta).read_text(encoding='utf-8'))
        self.assertEqual((respaldo['aplicado'], respaldo['modulo'], respaldo['modulo_id']), (True, None, 77))
        seccion.modulos.add.assert_called_once_with(modulo.return_value)
        rol.modulos.add.assert_called_once_with(modulo.return_value)

    def test_un_respaldo_que_no_llego_a_aplicarse_no_se_revierte(self):
        ruta = os.path.join(self.carpeta, 'sin_aplicar.json')
        Path(ruta).write_text(json.dumps({'aplicado': False, 'modulo': None, 'secciones': [], 'roles': []}),
                              encoding='utf-8')
        with mock.patch('seguridad.models.Modulo') as modulo:
            self.assertFalse(self.menu.revertir(ruta))
        modulo.objects.get.assert_not_called()


if __name__ == '__main__':
    unittest.main()
