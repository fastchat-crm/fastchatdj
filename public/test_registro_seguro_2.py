"""Registro seguro, segunda parte: alta del Administrador sin clave = documento (enlace de un solo uso), clave actual en
/changepass/, tope de avisos por destinatario, relleno de tiempo y conteo de solo lectura. Sin Redis real ni correos.

    correr_pruebas.py public.test_registro_seguro_2
"""
import importlib.util
import json
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.test import Client, override_settings

from public import registro_seguro as rs
from public.test_registro_seguro import BaseRegistro, CLAVE, setUpModule, tearDownModule  # noqa: F401

SCRIPT = '/home/fastchat/staging_diseno/contar_claves_documento.py'


def _jefe():
    from autenticacion.models import Usuario
    return Usuario.objects.create_user(username='jefe', email='jefe@ejemplo.test', password=CLAVE, is_superuser=True,
                                       is_staff=True, bienvenida_vista=True)


@override_settings(BASE_URL_PRODUCCION='https://plataforma.ejemplo.test')
class AltaAdministradorTest(BaseRegistro):
    def setUp(self):
        super().setUp()
        self.admin = Client()
        self.admin.force_login(_jefe())

    def test_alta_de_cliente_sin_clave_y_con_enlace(self):
        from autenticacion.models import Usuario
        usuario = Usuario.objects.create_user(username='lcliente', email='luis@ejemplo.test', password=None,
                                              documento='0923456789')
        self.assertFalse(usuario.has_usable_password())
        cliente = Client()
        cuerpo = json.loads(cliente.post('/login/', {'usuario': 'lcliente', 'password': '0923456789'}).content)
        self.assertEqual(cuerpo['error'], 'Usuario o clave incorrectos')
        respuesta = self.admin.post('/autenticacion/personas/', {'action': 'enlace_clave', 'pk': usuario.pk})
        datos = json.loads(respuesta.content)
        self.assertFalse(datos['error'])
        self.assertEqual(datos['message'], 'Se envió el enlace para crear la contraseña a luis@ejemplo.test.')
        self.assertTrue(datos['enlace'].startswith('https://plataforma.ejemplo.test/autenticacion/recuperar/reset/'))
        self.assertEqual(self.correo.call_args.args[1], 'email/clave_inicial.html')
        self.assertEqual(self.correo.call_args.args[3], ['luis@ejemplo.test'])
        enlace = datos['enlace'].replace('https://plataforma.ejemplo.test', '')
        cliente.post(enlace, {'password1': '0923456789', 'password2': '0923456789'})
        self.assertFalse(Usuario.objects.get(pk=usuario.pk).has_usable_password())
        cliente.post(enlace, {'password1': CLAVE, 'password2': CLAVE})
        self.assertTrue(Usuario.objects.get(pk=usuario.pk).check_password(CLAVE))
        self.assertContains(cliente.get(enlace), 'Pide un enlace <em>nuevo</em>')
        self.assertTrue(json.loads(self.admin.post('/autenticacion/personas/', {'action': 'enlace_clave', 'pk': usuario.pk}).content)['error'])

    def test_las_vistas_de_alta_ya_no_usan_el_documento(self):
        import inspect
        from autenticacion import view_persona, view_usuario
        from public import forms
        for modulo in (view_persona, view_usuario, forms):
            fuente = inspect.getsource(modulo)
            self.assertNotIn('set_password(request.POST["documento"])', fuente)
            self.assertNotIn('password=cedula', fuente)
            self.assertNotIn('set_password(self.cleaned_data["documento"])', fuente)
        self.assertIn('set_unusable_password()', inspect.getsource(view_persona))
        self.assertIn('set_unusable_password()', inspect.getsource(view_usuario))

    def test_alta_por_la_vista_de_usuarios_administrativos(self):
        from autenticacion import view_usuario
        from autenticacion.models import Usuario
        usuario = Usuario(username='nuevo', email='nuevo@ejemplo.test', documento='0934567890', first_name='Nuevo',
                          last_name='Admin', direccion='x')
        usuario.set_unusable_password()
        usuario.save()
        peticion = SimpleNamespace(user=Usuario.objects.get(username='jefe'))
        with mock.patch.object(view_usuario, 'log'):
            datos = json.loads(view_usuario._accion_enlace_clave(peticion, usuario).content)
        self.assertEqual(datos['message'], 'Se envió el enlace para crear la contraseña a nuevo@ejemplo.test.')
        peticion.user.is_superuser = False
        with mock.patch.object(view_usuario, 'log'):
            self.assertEqual(json.loads(view_usuario._accion_enlace_clave(peticion, usuario).content)['enlace'], '')

    def test_sin_correo_avisa_que_copie_el_enlace(self):
        from autenticacion.models import Usuario
        usuario = Usuario.objects.create_user(username='sincorreo', email='', password=None)
        enlace, enviado = rs.enviar_clave_inicial(usuario)
        self.assertFalse(enviado)
        self.assertIn('/autenticacion/recuperar/reset/', enlace)
        self.correo.assert_not_called()


class ClaveActualTest(BaseRegistro):
    def entrar(self, clave):
        return json.loads(self.cliente.post('/login/', {'usuario': 'mia', 'password': clave}).content)

    def test_fuera_del_cambio_obligatorio_pide_la_clave_actual(self):
        from autenticacion.models import Usuario
        Usuario.objects.create_user(username='mia', email='mia@ejemplo.test', password=CLAVE, documento='0102030405')
        self.assertTrue(self.entrar(CLAVE)['resp'])
        self.assertIn('name="passActual"', self.cliente.get('/changepass/').content.decode())
        sin = json.loads(self.cliente.post('/changepass/', {'passNew': 'Nueva-Clave-77', 'passNew2': 'Nueva-Clave-77'}).content)
        self.assertEqual(sin['campo'], 'passActual')
        mala = json.loads(self.cliente.post('/changepass/', {'passActual': 'otra', 'passNew': 'Nueva-Clave-77',
                                                             'passNew2': 'Nueva-Clave-77'}).content)
        self.assertEqual(mala['campo'], 'passActual')
        bien = json.loads(self.cliente.post('/changepass/', {'passActual': CLAVE, 'passNew': 'Nueva-Clave-77',
                                                             'passNew2': 'Nueva-Clave-77'}).content)
        self.assertTrue(bien['resp'])

    def test_cambio_obligatorio_recien_autenticado_no_la_pide(self):
        from autenticacion.models import Usuario
        Usuario.objects.create_user(username='mia', email='mia@ejemplo.test', password='0102030405', documento='0102030405')
        self.assertTrue(self.entrar('0102030405')['resp'])
        self.assertNotIn('name="passActual"', self.cliente.get('/changepass/').content.decode())
        hecho = json.loads(self.cliente.post('/changepass/', {'passNew': CLAVE, 'passNew2': CLAVE}).content)
        self.assertTrue(hecho['resp'])
        self.assertNotIn(rs.SESION_CAMBIO_SIN_ACTUAL, self.cliente.session)
        self.assertIn('name="passActual"', self.cliente.get('/changepass/').content.decode())

    def test_cambio_obligatorio_sin_login_reciente_si_la_pide(self):
        from autenticacion.models import Usuario
        usuario = Usuario.objects.create_user(username='mia', email='mia@ejemplo.test', password=CLAVE, cambio_clave=True)
        self.cliente.force_login(usuario)
        self.assertIn('name="passActual"', self.cliente.get('/changepass/').content.decode())


class RegistroRepetidoTest(BaseRegistro):
    def test_avisos_a_un_mismo_correo_con_tope_aunque_cambie_la_ip(self):
        from autenticacion.models import Usuario
        Usuario.objects.create_user(username='duena', email='ana@ejemplo.test', password='x', documento='1111111111')
        for numero in range(rs.AVISOS_POR_CORREO_HORA + 3):
            cuerpo = self.registrar(cliente=Client(REMOTE_ADDR=f'203.0.113.{numero + 1}'))
            self.assertEqual(cuerpo['campo'], 'id_email')
        self.assertEqual(self.correo.call_count, rs.AVISOS_POR_CORREO_HORA)

    def test_correo_existente_calcula_un_hash_de_relleno(self):
        from autenticacion.models import Usuario
        Usuario.objects.create_user(username='duena', email='ana@ejemplo.test', password='x', documento='1111111111')
        with mock.patch('public.view_registro.make_password', side_effect=make_password) as relleno:
            self.registrar()
        relleno.assert_called_once_with(CLAVE)


class ConteoSoloLecturaTest(BaseRegistro):
    def modulo(self):
        spec = importlib.util.spec_from_file_location('contar_claves_documento', SCRIPT)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        return modulo

    def test_cuenta_con_el_hash_sin_guardar(self):
        modulo = self.modulo()
        usuarios = [SimpleNamespace(documento='123', password=make_password('123'), nombres_grupos=['Cliente']),
                    SimpleNamespace(documento='456', password=make_password('otra'), nombres_grupos=['Cliente']),
                    SimpleNamespace(documento='789', password=make_password('789'), nombres_grupos=[])]
        revisados, coinciden, por_grupo, cortado = modulo.contar(usuarios, 600)
        self.assertEqual((revisados, coinciden, cortado), (3, 2, False))
        self.assertEqual(dict(por_grupo), {'Cliente': 1, modulo.SIN_GRUPO: 1})

    def test_modo_solo_sin_ingreso_filtra_last_login(self):
        from django.utils import timezone
        from autenticacion.models import Usuario
        Usuario.objects.create_user(username='nunca', email='n@ejemplo.test', password='0102030405', documento='0102030405')
        entro = Usuario.objects.create_user(username='entro', email='e@ejemplo.test', password='0203040506',
                                            documento='0203040506')
        Usuario.objects.filter(pk=entro.pk).update(last_login=timezone.now())
        modulo = self.modulo()
        self.assertEqual(modulo.contar(modulo._usuarios(False), 600)[1], 2)
        self.assertEqual(modulo.contar(modulo._usuarios(True), 600)[1], 1)
        cache.clear()
