"""Pruebas de /restorepass/, /restoreusername/, /autenticacion/recuperar/ y del login público
(docs/SEGURIDAD.md, 2.16).

Sin base de datos (la del servidor es la de producción): se sustituyen las consultas, el
envío de correos y el contador de intentos, y cualquier intento de abrir la base hace
fallar la prueba. Con el Python del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest public.test_recuperacion_cuenta -v
"""
import hashlib
import json
import os
import unittest
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

from django.contrib.auth.hashers import get_hasher, make_password
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.storage.cookie import CookieStorage
from django.db.backends.base.base import BaseDatabaseWrapper
from django.http import HttpResponseRedirect
from django.test import RequestFactory

from autenticacion import recuperar_clave
from autenticacion.models import Usuario
from public import view_login, view_recordarusername, view_restaurar

URL_FLUJO_SEGURO = '/autenticacion/recuperar/'
CORREO_REGISTRADO = 'cliente@ejemplo.test'
CORREO_INACTIVO = 'baja@ejemplo.test'
CORREO_INEXISTENTE = 'nadie@ejemplo.test'
ERROR_LOGIN = {'resp': False, 'error': 'Usuario o clave incorrectos'}


class ConsultaEnMemoria:
    def __init__(self, filas):
        self.filas = filas

    def first(self):
        return self.filas[0] if self.filas else None

    def exists(self):
        return bool(self.filas)

    def __getitem__(self, corte):
        return self.filas[corte]

    def __iter__(self):
        return iter(self.filas)


class ManagerEnMemoria:
    """Sustituye `Usuario.objects`: filter() compara atributos por igualdad y anota cada consulta."""

    def __init__(self, usuarios):
        self.usuarios = usuarios
        self.consultas = []

    def filter(self, *condiciones, **campos):
        self.consultas.append(campos)
        return ConsultaEnMemoria([u for u in self.usuarios if all(_coincide(u, k, v) for k, v in campos.items())])


def _coincide(usuario, campo, valor):
    if campo.endswith('__iexact'):
        return (getattr(usuario, campo[:-len('__iexact')]) or '').lower() == (valor or '').lower()
    return getattr(usuario, campo) == valor


class SinBaseDeDatos(unittest.TestCase):
    """Anota y corta todo intento de abrir la base. Se anota además de lanzar el error
    porque las vistas capturan `Exception` y lo esconderían."""

    def setUp(self):
        self.accesos_a_la_base = []

        def bloquear(conexion):
            self.accesos_a_la_base.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear))
        self.fabrica = RequestFactory(SERVER_NAME='127.0.0.1')

    def tearDown(self):
        self.assertEqual(self.accesos_a_la_base, [], 'La vista intentó usar la base de datos')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def peticion(self, metodo, ruta, datos=None, **extra):
        request = getattr(self.fabrica, metodo)(ruta, data=datos or {}, **extra)
        request.user = AnonymousUser()
        request.session = {}
        request._messages = CookieStorage(request)
        return request

    @staticmethod
    def mensajes(request):
        return [str(m) for m in request._messages._queued_messages]


class GuardiaDeBaseTest(SinBaseDeDatos):
    def test_la_guardia_corta_y_anota_las_consultas(self):
        with self.assertRaises(AssertionError):
            Usuario.objects.filter(username='cualquiera').exists()
        self.assertEqual(self.accesos_a_la_base, ['default'])
        self.accesos_a_la_base.clear()


class RestaurarClaveTest(SinBaseDeDatos):
    """/restorepass/ (public/view_restaurar.py)."""

    def setUp(self):
        super().setUp()
        self.reverse = self.parchear(mock.patch.object(view_restaurar, 'reverse', return_value=URL_FLUJO_SEGURO))
        self.manager = ManagerEnMemoria([Usuario(username='cliente', email=CORREO_REGISTRADO, is_active=True)])
        self.parchear(mock.patch.object(Usuario, 'objects', self.manager))
        self.set_password = self.parchear(mock.patch.object(Usuario, 'set_password', autospec=True))
        self.save = self.parchear(mock.patch.object(Usuario, 'save', autospec=True))

    def enviar(self, correo):
        return view_restaurar.restaurar(self.peticion('post', '/restorepass/', {'email': correo}))

    def test_get_redirige_al_flujo_seguro(self):
        respuesta = view_restaurar.restaurar(self.peticion('get', '/restorepass/'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], URL_FLUJO_SEGURO)
        self.reverse.assert_called_with('auth_recuperar')

    def test_post_nunca_cambia_la_clave_ni_busca_el_correo(self):
        for correo in (CORREO_REGISTRADO, CORREO_INEXISTENTE, ''):
            self.enviar(correo)
        self.set_password.assert_not_called()
        self.save.assert_not_called()
        self.assertEqual(self.manager.consultas, [])

    def test_post_misma_respuesta_exista_o_no_el_correo(self):
        registrado, inexistente = self.enviar(CORREO_REGISTRADO), self.enviar(CORREO_INEXISTENTE)
        self.assertEqual(registrado.status_code, 200)
        self.assertEqual(inexistente.status_code, 200)
        self.assertEqual(registrado.content, inexistente.content)
        cuerpo = json.loads(registrado.content)
        self.assertIs(cuerpo['resp'], False)
        self.assertEqual(cuerpo['url'], URL_FLUJO_SEGURO)
        self.assertIn(f'href="{URL_FLUJO_SEGURO}"', cuerpo['error'])


class RecordarUsuarioTest(SinBaseDeDatos):
    """/restoreusername/ (public/view_recordarusername.py)."""

    def setUp(self):
        super().setUp()
        self.activo = Usuario(pk=31, username='cliente', email=CORREO_REGISTRADO, is_active=True)
        self.manager = ManagerEnMemoria(
            [self.activo, Usuario(pk=32, username='baja', email=CORREO_INACTIVO, is_active=False)])
        self.parchear(mock.patch.object(Usuario, 'objects', self.manager))
        confi = mock.Mock(nombre_empresa='Empresa de prueba')
        self.parchear(mock.patch.object(view_recordarusername.Configuracion, 'objects', mock.Mock(**{'first.return_value': confi})))
        self.envios = self.parchear(mock.patch.object(view_recordarusername, 'send_html_mail'))
        self.contador = {}
        self.enviados = set()
        self.parchear(mock.patch.object(view_recordarusername.estado_compartido, 'incr', side_effect=self._incr))
        self.parchear(mock.patch.object(view_recordarusername.estado_compartido, 'add', side_effect=self._add))

    def _incr(self, clave, ttl=None, timeout=None):
        self.contador[clave] = self.contador.get(clave, 0) + 1
        return self.contador[clave]

    def _add(self, clave, valor, ttl=None, timeout=None):
        if clave in self.enviados:
            return False
        self.enviados.add(clave)
        return True

    def enviar(self, correo, **extra):
        extra.setdefault('REMOTE_ADDR', '203.0.113.7')
        request = self.peticion('post', '/restoreusername/', {'email': correo}, **extra)
        return view_recordarusername.recordarusername(request), self.mensajes(request)

    def test_misma_respuesta_exista_o_no_el_correo(self):
        resultados = [self.enviar(c) for c in (CORREO_REGISTRADO, CORREO_INEXISTENTE, CORREO_INACTIVO, '')]
        for respuesta, mensajes in resultados:
            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(respuesta.content, resultados[0][0].content)
            self.assertEqual(mensajes, ['Si el correo está registrado, te enviamos tu usuario.'])
        self.assertEqual(json.loads(resultados[0][0].content), {
            'resp': True, 'url': '/', 'mensaje': 'Si el correo está registrado, te enviamos tu usuario.'})

    def test_envia_el_usuario_solo_a_cuentas_activas(self):
        for correo in (CORREO_REGISTRADO, CORREO_INEXISTENTE, CORREO_INACTIVO):
            self.enviar(correo)
        self.envios.assert_called_once()
        asunto, plantilla, datos, destinatarios = self.envios.call_args.args[:4]
        self.assertEqual(plantilla, 'email/restaurar.html')
        self.assertEqual(destinatarios, [CORREO_REGISTRADO])
        self.assertIs(datos['usuario'], self.activo)

    def test_un_correo_por_cuenta_cada_15_minutos_sin_cambiar_la_respuesta(self):
        respuestas = [self.enviar(CORREO_REGISTRADO, REMOTE_ADDR=f'203.0.113.{n}')[0] for n in range(3)]
        self.envios.assert_called_once()
        self.assertEqual(len({r.content for r in respuestas}), 1)

    def test_limite_por_correo(self):
        for n in range(7):
            self.enviar(CORREO_REGISTRADO, REMOTE_ADDR=f'203.0.113.{n}')
        self.assertEqual(len(self.manager.consultas), view_recordarusername.MAX_INTENTOS)

    def test_limite_por_ip_contado_primero(self):
        for n in range(7):
            self.enviar(f'persona{n}@ejemplo.test')
        self.assertEqual(len(self.manager.consultas), view_recordarusername.MAX_INTENTOS)
        por_correo = [c for c in self.contador if c.startswith('recordar_usuario_email_')]
        self.assertEqual(len(por_correo), view_recordarusername.MAX_INTENTOS)

    def test_contador_del_correo_con_su_hash_sha256(self):
        self.enviar('Cliente@Ejemplo.TEST')
        huella = hashlib.sha256(b'cliente@ejemplo.test').hexdigest()
        self.assertIn(f'recordar_usuario_email_{huella}', self.contador)
        self.assertFalse(any('@' in clave for clave in self.contador))

    def test_otros_metodos_405_sin_consultar(self):
        for metodo in ('head', 'options', 'put', 'delete'):
            respuesta = view_recordarusername.recordarusername(self.peticion(metodo, '/restoreusername/'))
            self.assertEqual(respuesta.status_code, 405, metodo)
        self.assertEqual(self.manager.consultas, [])

    def test_ip_inventada_en_x_forwarded_for_no_evita_el_limite(self):
        for n in range(7):
            self.enviar(f'persona{n}@ejemplo.test', HTTP_X_FORWARDED_FOR=f'10.0.0.{n}, 198.51.100.9')
        self.assertEqual(len(self.manager.consultas), view_recordarusername.MAX_INTENTOS)

    def test_error_interno_misma_respuesta_sin_detalles(self):
        normal = self.enviar(CORREO_INEXISTENTE)[0]
        with mock.patch.object(self.manager, 'filter', side_effect=RuntimeError('detalle interno')):
            with self.assertLogs(view_recordarusername.logger, 'ERROR'):
                con_error = self.enviar(CORREO_REGISTRADO)[0]
        self.assertEqual(con_error.content, normal.content)


class RecuperarClaveTest(SinBaseDeDatos):
    """/autenticacion/recuperar/ (autenticacion/recuperar_clave.py): límite en Redis con la IP real
    contada primero, y enlace con la dirección base configurada aunque llegue otro Host."""

    def setUp(self):
        super().setUp()
        self.usuario = Usuario(pk=41, username='cliente', email=CORREO_REGISTRADO, is_active=True)
        self.manager = ManagerEnMemoria([self.usuario])
        self.parchear(mock.patch.object(Usuario, 'objects', self.manager))
        confi = mock.Mock(nombre_empresa='Empresa de prueba')
        self.parchear(mock.patch.object(recuperar_clave.Configuracion, 'objects', mock.Mock(**{'first.return_value': confi})))
        self.parchear(mock.patch.object(recuperar_clave, 'addData'))
        self.parchear(mock.patch.object(recuperar_clave, 'reverse', side_effect=lambda nombre, kwargs: (
            f"/autenticacion/recuperar/reset/{kwargs['uidb64']}/{kwargs['token']}/")))
        self.parchear(mock.patch.object(recuperar_clave, 'redirect', side_effect=HttpResponseRedirect))
        self.plantilla = self.parchear(mock.patch.object(recuperar_clave, 'render_to_string', return_value='<p>enlace</p>'))
        self.envios = self.parchear(mock.patch.object(recuperar_clave, 'enviar_correo_html'))
        self.set_password = self.parchear(mock.patch.object(Usuario, 'set_password', autospec=True))
        self.save = self.parchear(mock.patch.object(Usuario, 'save', autospec=True))
        self.contador = {}
        self.parchear(mock.patch.object(recuperar_clave.estado_compartido, 'incr', side_effect=self._incr))

    def _incr(self, clave, ttl=None, timeout=None):
        self.contador[clave] = self.contador.get(clave, 0) + 1
        return self.contador[clave]

    def enviar(self, usuario, **extra):
        extra.setdefault('REMOTE_ADDR', '203.0.113.7')
        datos = {'usuario': usuario, 'email': CORREO_REGISTRADO}
        request = self.peticion('post', '/autenticacion/recuperar/', datos, **extra)
        return recuperar_clave.recuperar(request), self.mensajes(request)

    def test_enlace_con_la_direccion_base_configurada_aunque_llegue_otro_host(self):
        self.enviar('cliente', HTTP_HOST='atacante.test')
        self.envios.assert_called_once()
        enlace = self.plantilla.call_args.args[1]['reset_url']
        base = recuperar_clave.settings.BASE_URL_PRODUCCION.rstrip('/')
        self.assertTrue(enlace.startswith(f'{base}/autenticacion/recuperar/reset/'), enlace)
        self.assertNotIn('atacante', enlace)

    def test_pedir_el_enlace_no_cambia_la_clave(self):
        self.enviar('cliente')
        self.envios.assert_called_once()
        self.set_password.assert_not_called()
        self.save.assert_not_called()

    def test_misma_respuesta_exista_o_no_el_usuario(self):
        existe, mensajes_existe = self.enviar('cliente')
        no_existe, mensajes_no_existe = self.enviar('nadie')
        self.assertEqual((existe.status_code, existe['Location']), (no_existe.status_code, no_existe['Location']))
        self.assertEqual(mensajes_existe, mensajes_no_existe)

    def test_limite_por_ip_real_contada_primero(self):
        for n in range(7):
            self.enviar(f'persona{n}', HTTP_X_FORWARDED_FOR=f'10.0.0.{n}, 198.51.100.9')
        self.assertEqual(len(self.manager.consultas), recuperar_clave.MAX_INTENTOS)
        por_usuario = [c for c in self.contador if c.startswith('recuperar_usuario_')]
        self.assertEqual(len(por_usuario), recuperar_clave.MAX_INTENTOS)

    def test_limite_por_usuario_con_su_hash(self):
        for n in range(7):
            self.enviar('cliente', REMOTE_ADDR=f'203.0.113.{n}')
        self.assertEqual(self.envios.call_count, recuperar_clave.MAX_INTENTOS)
        self.enviar('CLIENTE', REMOTE_ADDR='203.0.113.99')
        huella = hashlib.sha256(b'cliente').hexdigest()
        self.assertEqual(self.contador[f'recuperar_usuario_{huella}'], 8)
        self.assertFalse(any('cliente' in clave.lower() for clave in self.contador))


class LoginTest(SinBaseDeDatos):
    """Login público (public/view_login.py), con el ModelBackend real y usuarios en memoria."""

    CLAVE = 'Clave-de-prueba-2026'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.hash_clave = make_password(cls.CLAVE)

    def setUp(self):
        super().setUp()
        self.usuarios = {
            'existente': Usuario(username='existente', password=self.hash_clave, is_active=True),
            'inactivo': Usuario(username='inactivo', password=self.hash_clave, is_active=False),
        }
        self.parchear(mock.patch.object(Usuario._default_manager, 'get_by_natural_key', side_effect=self._buscar))
        self.parchear(mock.patch.object(view_login, 'addData'))
        self.parchear(mock.patch.object(view_login, 'Empresa'))
        self.parchear(mock.patch.object(view_login, 'log'))
        self.login = self.parchear(mock.patch.object(view_login, 'login'))
        self.save = self.parchear(mock.patch.object(Usuario, 'save', autospec=True))

    def _buscar(self, username):
        if username in self.usuarios:
            return self.usuarios[username]
        raise Usuario.DoesNotExist

    def entrar(self, usuario, clave, **datos):
        return view_login.login_tienda(self.peticion('post', '/login/', {'usuario': usuario, 'password': clave, **datos}))

    def test_mismo_mensaje_usuario_inexistente_y_clave_incorrecta(self):
        inexistente = self.entrar('no-existe', 'cualquiera')
        clave_mala = self.entrar('existente', 'clave-incorrecta')
        self.assertEqual(inexistente.status_code, 200)
        self.assertEqual(inexistente.content, clave_mala.content)
        self.assertEqual(json.loads(inexistente.content), ERROR_LOGIN)
        self.login.assert_not_called()

    def test_cuenta_inactiva_con_clave_correcta_mismo_mensaje(self):
        self.assertEqual(json.loads(self.entrar('inactivo', self.CLAVE).content), ERROR_LOGIN)
        self.login.assert_not_called()

    def test_el_hash_se_calcula_tambien_para_usuarios_inexistentes(self):
        hasher = type(get_hasher())
        with mock.patch.object(hasher, 'encode', autospec=True, side_effect=hasher.encode) as encode:
            self.entrar('no-existe', 'cualquiera')
            para_inexistente = encode.call_count
            self.entrar('existente', 'clave-incorrecta')
        self.assertEqual(para_inexistente, 1)
        self.assertEqual(encode.call_count, 2)

    def test_error_interno_mismo_mensaje(self):
        respuesta = view_login.login_tienda(self.peticion('post', '/login/', {'usuario': 'existente'}))
        self.assertEqual(json.loads(respuesta.content), ERROR_LOGIN)

    def test_login_correcto_y_next_sin_cambios(self):
        respuesta = self.entrar('existente', self.CLAVE, next='/panel/')
        self.assertEqual(json.loads(respuesta.content), {'resp': True, 'redirect': '/panel/'})
        self.login.assert_called_once()
        self.save.assert_not_called()


if __name__ == '__main__':
    unittest.main()
