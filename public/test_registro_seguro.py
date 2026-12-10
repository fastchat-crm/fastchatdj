"""Registro público seguro: contraseña propia, correo confirmado, límites, trampa, interruptor y cambio obligatorio
cuando la clave es el documento. Desde el registro simple (2026-12-09) el alta entra al momento y las cuentas
inactivas del flujo anterior se prueban creándolas a mano (`pendiente_vieja`); el resto del registro simple está en
public.test_registro_simple. Sin Redis real (`_conexion` falla y se usa la caché local) ni
correos reales (`send_html_mail` simulado).

    correr_pruebas.py public.test_registro_seguro
"""
import json
import time
from unittest import mock

from django.contrib.auth.models import Group
from django.core import signing
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, override_settings

from public import registro_seguro as rs

_entorno = {}
CLAVE = 'Girasol-Lunar-42'


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def marca_vieja(segundos=10):
    return signing.dumps(int(time.time()) - segundos, salt=rs.SAL_TIEMPO)


@override_settings(BASE_URL_PRODUCCION='https://plataforma.ejemplo.test')
class BaseRegistro(TestCase):
    def setUp(self):
        from area_geografica.models import Ciudad, Pais, Provincia
        from fastchatdj.settings import ID_GRUPO_CLIENTE
        cache.clear()
        sin_redis = mock.patch('whatsapp.estado_compartido._conexion', side_effect=ConnectionError('sin redis'))
        sin_redis.start()
        self.addCleanup(sin_redis.stop)
        correo = mock.patch('core.email_config.send_html_mail')
        self.correo = correo.start()
        self.addCleanup(correo.stop)
        con_correo = mock.patch('public.registro_seguro.correo_disponible', return_value=True)
        con_correo.start()
        self.addCleanup(con_correo.stop)
        Group.objects.get_or_create(pk=ID_GRUPO_CLIENTE, defaults={'name': 'Cliente'})
        pais = Pais.objects.create(nombre='Ecuador')
        provincia = Provincia.objects.create(nombre='Guayas', pais=pais)
        self.ciudad = Ciudad.objects.create(nombre='Guayaquil', provincia=provincia)
        self.cliente = Client(REMOTE_ADDR='198.51.100.10')

    def datos(self, **cambios):
        datos = {'email': 'ana@ejemplo.test', 'documento': '0912345678', 'first_name': 'Ana', 'last_name': 'Prueba',
                 'ciudad': str(self.ciudad.pk), 'telefono': '0991234567', 'terminoscondiciones': 'on',
                 'password1': CLAVE, 'password2': CLAVE, rs.CAMPO_TIEMPO: marca_vieja(), rs.CAMPO_TRAMPA: ''}
        datos.update(cambios)
        return datos

    def registrar(self, cliente=None, **cambios):
        respuesta = (cliente or self.cliente).post('/register/', self.datos(**cambios))
        self.assertEqual(respuesta.status_code, 200)
        return json.loads(respuesta.content)

    def usuario(self, **filtro):
        from autenticacion.models import Usuario
        return Usuario.objects.filter(**filtro).first()

    def enlace(self):
        llamada = self.correo.call_args
        self.assertEqual(llamada.args[1], 'email/registro_usuario.html')
        return llamada.args[2]['enlace'].replace('https://plataforma.ejemplo.test', '')

    def pendiente_vieja(self, correo='ana@ejemplo.test'):
        """Cuenta del flujo anterior: inactiva hasta abrir el enlace y sin ningún ingreso."""
        from autenticacion.models import Usuario
        usuario = Usuario.objects.create_user(username='ana.vieja', email=correo, password=CLAVE, is_active=False,
                                              correo_pendiente=True)
        rs.enviar_verificacion(usuario)
        return usuario


class AltaTest(BaseRegistro):
    def test_alta_con_contrasena_propia_entra_con_el_correo_por_confirmar(self):
        cuerpo = self.registrar()
        self.assertEqual(cuerpo, {'respuesta': True, 'to': '/panel/'})
        usuario = self.usuario(email='ana@ejemplo.test')
        self.assertTrue(usuario.is_active)
        self.assertTrue(usuario.correo_pendiente)
        self.assertTrue(usuario.check_password(CLAVE))
        self.assertIsNone(usuario.documento)
        self.assertTrue(usuario.groups.exists())
        self.assertIn('_auth_user_id', self.cliente.session)

    def test_el_correo_lleva_enlace_y_usuario_sin_contrasena(self):
        from django.template.loader import render_to_string
        self.registrar()
        datos = self.correo.call_args.args[2]
        self.assertTrue(datos['enlace'].startswith('https://plataforma.ejemplo.test/register/verificar/'))
        html = render_to_string('email/registro_usuario.html', datos)
        self.assertIn(datos['instancia'].username, html)
        self.assertNotIn(CLAVE, html)
        self.assertNotIn('0912345678', html)

    def test_documento_como_contrasena_rechazado(self):
        cuerpo = self.registrar(password1='0912345678')
        self.assertFalse(cuerpo['respuesta'])
        self.assertEqual(cuerpo['campo'], 'id_password1')
        self.assertIsNone(self.usuario(email='ana@ejemplo.test'))

    def test_contrasena_corta_o_correo_rechazadas(self):
        self.assertEqual(self.registrar(password1='Ab1')['campo'], 'id_password1')
        self.assertEqual(self.registrar(password1='ana@ejemplo.test')['campo'], 'id_password1')
        self.assertIsNone(self.usuario(email='ana@ejemplo.test'))

    def test_validacion_en_servidor_sin_excepciones(self):
        casos = (({'email': 'no-es-correo'}, 'id_email'), ({'telefono': ''}, 'id_telefono'),
                 ({'first_name': '  '}, 'id_nombres'))
        for cambio, campo in casos:
            cuerpo = self.registrar(**cambio)
            self.assertFalse(cuerpo['respuesta'], cambio)
            self.assertEqual(cuerpo['campo'], campo, cambio)
        sin_terminos = self.datos()
        sin_terminos.pop('terminoscondiciones')
        cuerpo = json.loads(self.cliente.post('/register/', sin_terminos).content)
        self.assertIn('términos y condiciones', cuerpo['mensaje'])

    def test_error_interno_sin_texto_crudo(self):
        with mock.patch('public.view_registro._crear', side_effect=RuntimeError('detalle-secreto ana@ejemplo.test')), \
                self.assertLogs('public.view_registro', level='ERROR') as registro:
            cuerpo = self.registrar()
        self.assertEqual(cuerpo, {'respuesta': False, 'mensaje': 'No pudimos crear tu cuenta. Inténtalo de nuevo en unos minutos.'})
        self.assertNotIn('detalle-secreto', ' '.join(registro.output))
        self.assertNotIn('ana@ejemplo.test', ' '.join(registro.output))


class NeutralTest(BaseRegistro):
    def test_correo_existente_lo_dice_y_avisa_al_dueno(self):
        from autenticacion.models import Usuario
        dueno = Usuario.objects.create_user(username='dueno', email='ana@ejemplo.test', password='x', documento='1111111111')
        cuerpo = self.registrar()
        self.assertFalse(cuerpo['respuesta'])
        self.assertEqual(cuerpo['campo'], 'id_email')
        self.assertEqual(self.correo.call_args.args[1], 'email/registro_cuenta_existente.html')
        self.assertEqual(self.correo.call_args.args[3], [dueno.email])
        self.assertEqual(Usuario.objects.filter(email='ana@ejemplo.test').count(), 1)
        otro = Client(REMOTE_ADDR='198.51.100.11')
        self.assertTrue(self.registrar(cliente=otro, email='luis@ejemplo.test', documento='1111111111')['respuesta'])

    def test_registro_repetido_de_cuenta_pendiente_reenvia_el_enlace(self):
        self.pendiente_vieja()
        self.registrar(cliente=Client(REMOTE_ADDR='198.51.100.12'))
        self.assertEqual(self.correo.call_count, 2)
        self.assertEqual(self.correo.call_args.args[1], 'email/registro_usuario.html')

    def test_la_consulta_de_correo_duplicado_exige_sesion(self):
        self.assertEqual(self.cliente.get('/ajaxrequest/duplicado-mail', {'mail': 'ana@ejemplo.test'}).status_code, 403)


class AntiAbusoTest(BaseRegistro):
    def test_trampa_llena_finge_exito_sin_crear(self):
        cuerpo = self.registrar(**{rs.CAMPO_TRAMPA: 'https://spam.example'})
        self.assertEqual(cuerpo, {'respuesta': True, 'to': '/panel/'})
        self.assertIsNone(self.usuario(email='ana@ejemplo.test'))
        self.correo.assert_not_called()

    def test_envio_demasiado_rapido_finge_exito_sin_crear(self):
        cuerpo = self.registrar(**{rs.CAMPO_TIEMPO: rs.marca_tiempo()})
        self.assertTrue(cuerpo['respuesta'])
        self.assertIsNone(self.usuario(email='ana@ejemplo.test'))

    def test_sin_marca_de_tiempo_o_alterada_pide_recargar(self):
        for marca in ('', 'alterada:123', marca_vieja(2 * 24 * 3600)):
            cuerpo = self.registrar(**{rs.CAMPO_TIEMPO: marca})
            self.assertEqual(cuerpo['mensaje'], 'Recarga la página e inténtalo de nuevo.')
        self.assertIsNone(self.usuario(email='ana@ejemplo.test'))

    def test_limite_de_altas_por_ip_y_dia(self):
        for numero in range(rs.ALTAS_POR_IP_DIA):
            self.assertTrue(self.registrar(cliente=Client(REMOTE_ADDR='198.51.100.10'), email=f'p{numero}@ejemplo.test',
                                           documento=f'09000000{numero:02d}')['respuesta'])
        cuerpo = self.registrar(email='sobra@ejemplo.test', documento='0900000099')
        self.assertFalse(cuerpo['respuesta'])
        self.assertNotIn('visible', cuerpo)
        self.assertIsNone(self.usuario(email='sobra@ejemplo.test'))
        self.assertTrue(self.registrar(cliente=Client(REMOTE_ADDR='198.51.100.99'), email='sobra@ejemplo.test',
                                       documento='0900000099')['respuesta'])

    def test_reenvio_con_limite_y_mensaje_neutro(self):
        self.pendiente_vieja()
        self.correo.reset_mock()
        for _ in range(rs.REENVIOS_POR_CORREO_HORA + 2):
            respuesta = self.cliente.post(rs.URL_REVISA_CORREO, {'email': 'ana@ejemplo.test'})
            self.assertRedirects(respuesta, rs.URL_REVISA_CORREO, fetch_redirect_response=False)
        self.assertEqual(self.correo.call_count, rs.REENVIOS_POR_CORREO_HORA)
        self.correo.reset_mock()
        respuesta = self.cliente.post(rs.URL_REVISA_CORREO, {'email': 'nadie@ejemplo.test'}, follow=True)
        self.assertContains(respuesta, 'Si hay una cuenta esperando confirmación con ese correo')
        self.correo.assert_not_called()

    def test_revisa_tu_correo_muestra_el_correo_y_reenviar(self):
        usuario = self.pendiente_vieja()
        self.cliente.post('/login/', {'usuario': usuario.username, 'password': CLAVE})
        html = self.cliente.get(rs.URL_REVISA_CORREO).content.decode()
        for pieza in ('Revisa tu <em>correo</em>', 'ana@ejemplo.test', 'Reenviar el enlace', 'data-acceso="nativo"'):
            self.assertIn(pieza, html)


class VerificacionTest(BaseRegistro):
    def test_token_valido_activa_una_sola_vez(self):
        self.pendiente_vieja()
        enlace = self.enlace()
        self.assertContains(self.cliente.get(enlace), 'Activar mi cuenta')
        self.assertFalse(self.usuario(email='ana@ejemplo.test').is_active)
        respuesta = self.cliente.post(enlace)
        self.assertRedirects(respuesta, '/login/', fetch_redirect_response=False)
        usuario = self.usuario(email='ana@ejemplo.test')
        self.assertTrue(usuario.is_active)
        self.assertFalse(usuario.correo_pendiente)
        self.assertContains(self.cliente.get(enlace), 'Pide un enlace <em>nuevo</em>')
        self.cliente.post(enlace)
        self.assertTrue(self.usuario(email='ana@ejemplo.test').is_active)

    def test_token_caducado_o_ajeno_no_activa(self):
        self.pendiente_vieja()
        enlace = self.enlace()
        ahora = rs.token_verificacion._now()
        from datetime import timedelta
        with mock.patch.object(rs.TokenVerificacion, '_now', return_value=ahora + timedelta(hours=rs.VIGENCIA_HORAS + 1)):
            self.assertContains(self.cliente.post(enlace), 'Pide un enlace <em>nuevo</em>')
        self.assertFalse(self.usuario(email='ana@ejemplo.test').is_active)
        partes = enlace.strip('/').split('/')
        self.assertContains(self.cliente.post('/register/verificar/{}/1-abc/'.format(partes[2])), 'Pide un enlace')

    def test_cuenta_desactivada_por_el_administrador_no_se_reactiva(self):
        from autenticacion.models import Usuario
        apagado = Usuario.objects.create_user(username='apagado', email='apagado@ejemplo.test', password=CLAVE,
                                              is_active=False)
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        uid = urlsafe_base64_encode(force_bytes(apagado.pk))
        self.cliente.post(f'/register/verificar/{uid}/{rs.token_verificacion.make_token(apagado)}/')
        self.assertFalse(self.usuario(pk=apagado.pk).is_active)

    def test_login_de_cuenta_pendiente_lleva_a_revisa_tu_correo(self):
        usuario = self.pendiente_vieja()
        cliente = Client()
        cuerpo = json.loads(cliente.post('/login/', {'usuario': usuario.username, 'password': CLAVE}).content)
        self.assertEqual(cuerpo, {'resp': False, 'error': 'Correo sin confirmar', 'pendiente': rs.URL_REVISA_CORREO})
        mala = json.loads(cliente.post('/login/', {'usuario': usuario.username, 'password': 'otra-cosa-1'}).content)
        self.assertEqual(mala, {'resp': False, 'error': 'Usuario o clave incorrectos'})
        self.cliente.post(self.enlace())
        bien = json.loads(cliente.post('/login/', {'usuario': usuario.username, 'password': CLAVE}).content)
        self.assertTrue(bien['resp'])
        self.assertFalse(self.usuario(pk=usuario.pk).cambio_clave)


class ClaveDocumentoTest(BaseRegistro):
    def crear(self, clave):
        from autenticacion.models import Usuario
        return Usuario.objects.create_user(username='viejo', email='viejo@ejemplo.test', password=clave,
                                           documento='0102030405', is_active=True)

    def test_entrar_con_el_documento_obliga_a_cambiarla(self):
        usuario = self.crear('0102030405')
        cuerpo = json.loads(self.cliente.post('/login/', {'usuario': 'viejo', 'password': '0102030405'}).content)
        self.assertTrue(cuerpo['resp'])
        self.assertTrue(self.usuario(pk=usuario.pk).cambio_clave)
        self.assertRedirects(self.cliente.get('/panel/'), '/changepass/', fetch_redirect_response=False)
        html = self.cliente.get('/changepass/').content.decode()
        self.assertIn('Tu contraseña actual es tu número de documento', html)
        self.assertIn('name="passNew2"', html)
        repetida = json.loads(self.cliente.post('/changepass/', {'passNew': '0102030405', 'passNew2': '0102030405'}).content)
        self.assertEqual(repetida['campo'], 'passNew')
        distinta = json.loads(self.cliente.post('/changepass/', {'passNew': CLAVE, 'passNew2': 'Otra-99-Clave'}).content)
        self.assertEqual(distinta['campo'], 'passNew2')
        self.assertTrue(self.usuario(pk=usuario.pk).cambio_clave)
        hecho = json.loads(self.cliente.post('/changepass/', {'passNew': CLAVE, 'passNew2': CLAVE}).content)
        self.assertTrue(hecho['resp'])
        usuario = self.usuario(pk=usuario.pk)
        self.assertFalse(usuario.cambio_clave)
        self.assertTrue(usuario.check_password(CLAVE))
        self.assertNotIn(rs.SESION_CLAVE_DOCUMENTO, self.cliente.session)

    def test_clave_propia_no_marca_nada(self):
        usuario = self.crear(CLAVE)
        self.assertTrue(json.loads(self.cliente.post('/login/', {'usuario': 'viejo', 'password': CLAVE}).content)['resp'])
        self.assertFalse(self.usuario(pk=usuario.pk).cambio_clave)


class InterruptorTest(BaseRegistro):
    def test_sin_fila_esta_abierto(self):
        self.assertTrue(rs.registro_abierto())
        self.assertContains(self.cliente.get('/register/'), 'name="password1"')

    def test_cerrado_explica_y_no_crea(self):
        rs.guardar_registro_abierto(False)
        html = self.cliente.get('/register/').content.decode()
        self.assertIn('Por ahora no abrimos cuentas nuevas', html)
        self.assertIn('Si quieres una cuenta, escríbenos', html)
        self.assertNotIn('name="password1"', html)
        cuerpo = self.registrar()
        self.assertFalse(cuerpo['respuesta'])
        self.assertIsNone(self.usuario(email='ana@ejemplo.test'))
        rs.guardar_registro_abierto(True)
        self.assertTrue(self.registrar()['respuesta'])

    def test_la_fila_no_la_toca_el_editor_generico(self):
        from seguridad.models import ParametroSistema
        rs.guardar_registro_abierto(False)
        fila = ParametroSistema.objects.get(clave=rs.CLAVE_PARAMETRO)
        self.assertFalse(fila.editable)
        self.assertEqual((fila.grupo, fila.tipo, fila.valor), ('general', 'booleano', '0'))

    def test_pestana_acceso_en_configuracion(self):
        from django.test import RequestFactory
        from seguridad import view_configuracion as vc
        from seguridad.forms import PESTANAS_CONFIGURACION_POR_ID
        self.assertEqual(PESTANAS_CONFIGURACION_POR_ID['acceso']['campos'], ())
        peticion = RequestFactory().post('/seguridad/configuracion/', {'action': 'registro_guardar'})
        with mock.patch.object(vc, 'log') as log:
            cuerpo = json.loads(vc._accion_registro(peticion).content)
        self.assertFalse(cuerpo['error'])
        self.assertIn('quedó cerrado', cuerpo['message'])
        self.assertIn('Esto es lo que pasará si lo cierras', cuerpo['html'])
        self.assertFalse(rs.registro_abierto())
        log.assert_called_once()
        peticion = RequestFactory().post('/seguridad/configuracion/', {'action': 'registro_guardar', 'registro_abierto': 'on'})
        with mock.patch.object(vc, 'log'):
            self.assertIn('quedó abierto', json.loads(vc._accion_registro(peticion).content)['message'])
        self.assertTrue(rs.registro_abierto())


class ClaveTemporalTest(SimpleTestCase):
    def test_la_clave_temporal_puede_parecerse_al_usuario_pero_no_ser_corta_ni_comun(self):
        from autenticacion.models import Usuario
        from public import registro_seguro as rs
        persona = Usuario(username='cexducere', first_name='Comunicacion', last_name='Exducere',
                          email='comunicacion@exducereonline.com')
        self.assertEqual(rs.error_de_clave('cexducere123', persona, temporal=True), '')
        self.assertNotEqual(rs.error_de_clave('cexducere123', persona), '')
        self.assertNotEqual(rs.error_de_clave('corta1', persona, temporal=True), '')
        self.assertNotEqual(rs.error_de_clave('12345678901', persona, temporal=True), '')
