"""Registro simple (2026-12-09): cuatro campos, `username` = correo, cuenta activa con sesión, rol «Cliente» y
perfil Normal desde el primer momento; conectar redes e invitar esperan a que se confirme el correo. Sin Redis real
(`_conexion` falla y se usa la caché local) ni correos reales (`send_html_mail` simulado).

    correr_pruebas.py public.test_registro_simple
"""
import json
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import Group
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.http import HttpResponse
from django.test import Client, RequestFactory, SimpleTestCase, override_settings
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from public import registro_seguro as rs
from public.test_registro_seguro import BaseRegistro, CLAVE, marca_vieja, setUpModule, tearDownModule  # noqa: F401

CORREO = 'ana.prueba@ejemplo.test'


class BaseSimple(BaseRegistro):
    def setUp(self):
        super().setUp()
        from area_geografica.models import Pais
        Pais.objects.update(codigotelefono='593')
        Pais.objects.create(nombre='Colombia', codigotelefono='+57')

    def datos(self, **cambios):
        datos = {'email': CORREO, 'first_name': 'Ana María Prueba', 'prefijo': '593', 'telefono': '0991234567',
                 'password1': CLAVE, 'terminoscondiciones': 'aceptados', rs.CAMPO_TIEMPO: marca_vieja(),
                 rs.CAMPO_TRAMPA: ''}
        datos.update(cambios)
        return datos

    def nuevo(self):
        return self.usuario(email=CORREO)


class AltaSimpleTest(BaseSimple):
    def test_formulario_con_cuatro_campos_y_aviso_de_terminos(self):
        html = self.cliente.get('/register/').content.decode()
        for nombre in ('name="email"', 'name="first_name"', 'name="prefijo"', 'name="telefono"', 'name="password1"',
                       'Al crear tu cuenta aceptas', 'href="/terminosycondiciones/"', 'href="/privacidad/"',
                       'name="terminoscondiciones" value="aceptados"', 'Colombia +57', 'value="593" selected',
                       'name="sitio_web"', 'name="marca_tiempo"', 'csrfmiddlewaretoken', 'data-ver-clave'):
            self.assertIn(nombre, html)
        for quitado in ('name="documento"', 'name="last_name"', 'name="ciudad"', 'name="password2"', 'select2',
                        'type="checkbox"'):
            self.assertNotIn(quitado, html)

    def test_alta_con_cuatro_campos_entra_al_momento(self):
        cuerpo = self.registrar()
        self.assertEqual(cuerpo, {'respuesta': True, 'to': '/panel/'})
        usuario = self.nuevo()
        self.assertEqual(usuario.username, CORREO)
        self.assertTrue(usuario.is_active)
        self.assertTrue(usuario.is_staff)
        self.assertFalse(usuario.is_superuser)
        self.assertTrue(usuario.correo_pendiente)
        self.assertTrue(usuario.check_password(CLAVE))
        self.assertEqual((usuario.first_name, usuario.last_name), ('Ana', 'María Prueba'))
        self.assertIsNone(usuario.documento)
        self.assertIsNone(usuario.ciudad_id)
        self.assertEqual((usuario.prefijo_telefono, usuario.telefono), ('593', '0991234567'))
        self.assertEqual(usuario.telefono_formateado(), '+593 0991234567')
        self.assertEqual(str(usuario), 'María Prueba Ana')
        self.assertEqual(list(usuario.groups.values_list('name', flat=True)), ['Cliente'])
        self.assertTrue(usuario.es_administrativo())
        self.assertTrue(usuario.es_persona())
        self.assertEqual(int(self.cliente.session['_auth_user_id']), usuario.pk)
        self.assertEqual(self.correo.call_args.args[0], 'Confirma tu correo')
        self.assertEqual(self.correo.call_args.args[1], 'email/registro_usuario.html')
        self.assertEqual(self.correo.call_args.args[3], [CORREO])

    def test_correo_con_mayusculas_queda_en_minusculas_y_entra_escrito_de_cualquier_forma(self):
        self.registrar(email='  Ana.Prueba@Ejemplo.TEST ')
        self.assertEqual(self.nuevo().username, CORREO)
        for escrito in (CORREO, 'Ana.Prueba@Ejemplo.TEST', ' ana.prueba@ejemplo.test '):
            cuerpo = json.loads(Client().post('/login/', {'usuario': escrito, 'password': CLAVE}).content)
            self.assertTrue(cuerpo['resp'], escrito)
        mala = json.loads(Client().post('/login/', {'usuario': CORREO, 'password': 'Otra-Clave-77'}).content)
        self.assertEqual(mala, {'resp': False, 'error': 'Usuario o clave incorrectos'})

    def test_next_local_se_respeta_y_externo_no(self):
        self.assertEqual(self.registrar(next='/publicaciones/')['to'], '/publicaciones/')
        otro = Client(REMOTE_ADDR='198.51.100.20')
        self.assertEqual(self.registrar(cliente=otro, email='b@ejemplo.test', next='//malo.example/')['to'], '/panel/')

    def test_nombre_en_un_campo(self):
        from public.view_registro import separar_nombre
        self.assertEqual(separar_nombre('Ana'), ('Ana', ''))
        self.assertEqual(separar_nombre('Ana Prueba'), ('Ana', 'Prueba'))
        self.assertEqual(separar_nombre('Juan Pérez Gómez'), ('Juan', 'Pérez Gómez'))
        self.assertEqual(separar_nombre('Ana María Pérez Gómez'), ('Ana María', 'Pérez Gómez'))
        self.registrar(first_name='  Ana  ')
        usuario = self.nuevo()
        self.assertEqual((usuario.first_name, usuario.last_name), ('Ana', ''))
        self.assertEqual(usuario.nombre_corto(), 'Ana ')

    def test_validacion_en_servidor(self):
        casos = (({'email': 'no-es-correo'}, 'id_email'), ({'email': 'a' * 140 + '@ejemplo.test'}, 'id_email'),
                 ({'email': "o'brien@ejemplo.test"}, 'id_email'), ({'first_name': '   '}, 'id_nombres'),
                 ({'first_name': 'x' * 151}, 'id_nombres'), ({'prefijo': '999'}, 'id_prefijo'),
                 ({'prefijo': ''}, 'id_prefijo'), ({'telefono': '12a456'}, 'id_telefono'),
                 ({'telefono': '123'}, 'id_telefono'), ({'password1': ''}, 'id_password1'),
                 ({'password1': 'Ab1'}, 'id_password1'), ({'password1': CORREO}, 'id_password1'),
                 ({'password1': '12345678901'}, 'id_password1'), ({'password1': 'password123'}, 'id_password1'))
        for cambio, campo in casos:
            cuerpo = self.registrar(**cambio)
            self.assertFalse(cuerpo['respuesta'], cambio)
            self.assertEqual(cuerpo['campo'], campo, cambio)
            self.assertTrue(cuerpo['visible'], cambio)
        sin_terminos = self.datos()
        sin_terminos.pop('terminoscondiciones')
        cuerpo = json.loads(self.cliente.post('/register/', sin_terminos).content)
        self.assertFalse(cuerpo['respuesta'])
        self.assertIn('términos y condiciones', cuerpo['mensaje'])
        self.assertIsNone(self.nuevo())
        self.assertNotIn('_auth_user_id', self.cliente.session)

    def test_sin_paises_con_codigo_no_pide_prefijo(self):
        from area_geografica.models import Pais
        Pais.objects.update(codigotelefono='')
        self.assertTrue(self.registrar(prefijo='')['respuesta'])
        self.assertIsNone(self.nuevo().prefijo_telefono)

    def test_campos_viejos_se_ignoran(self):
        self.assertTrue(self.registrar(documento='0912345678', last_name='Otra', ciudad='1', password2='x')['respuesta'])
        usuario = self.nuevo()
        self.assertIsNone(usuario.documento)
        self.assertEqual(usuario.last_name, 'María Prueba')

    def test_error_interno_sin_texto_crudo_ni_sesion(self):
        with mock.patch('public.view_registro._crear', side_effect=RuntimeError('detalle-secreto ' + CORREO)), \
                self.assertLogs('public.view_registro', level='ERROR') as registro:
            cuerpo = self.registrar()
        self.assertEqual(cuerpo, {'respuesta': False, 'mensaje': 'No pudimos crear tu cuenta. Inténtalo de nuevo en unos minutos.'})
        self.assertNotIn('detalle-secreto', ' '.join(registro.output))
        self.assertNotIn('_auth_user_id', self.cliente.session)


class RolDelRegistroTest(BaseSimple):
    def test_sin_grupo_cliente_no_crea_nada_y_lo_dice_en_el_log(self):
        Group.objects.filter(name='Cliente').delete()
        with self.assertLogs('public.registro_seguro', level='ERROR') as registro:
            cuerpo = self.registrar()
        self.assertFalse(cuerpo['respuesta'])
        self.assertIn('no existe el grupo «Cliente»', ' '.join(registro.output))
        self.assertIsNone(self.nuevo())
        self.assertNotIn('_auth_user_id', self.cliente.session)
        self.correo.assert_not_called()

    def test_el_grupo_se_busca_por_nombre_y_nunca_el_de_administracion(self):
        Group.objects.filter(name='Cliente').update(name='Cliente viejo')
        Group.objects.create(name='Clientes web')
        with override_settings(GRUPO_REGISTRO_PUBLICO='Clientes web'):
            self.assertTrue(self.registrar()['respuesta'])
        self.assertEqual(list(self.nuevo().groups.values_list('name', flat=True)), ['Clientes web'])
        Group.objects.create(name='Administrador')
        with override_settings(GRUPO_REGISTRO_PUBLICO='Administrador'), self.assertLogs('public.registro_seguro', 'ERROR'):
            cuerpo = self.registrar(cliente=Client(REMOTE_ADDR='198.51.100.30'), email='otra@ejemplo.test')
        self.assertFalse(cuerpo['respuesta'])
        self.assertIsNone(self.usuario(email='otra@ejemplo.test'))


class PanelDelClienteTest(BaseSimple):
    PANTALLAS_CLIENTE = ('/publicaciones/', '/conversaciones/', '/whatsapp/sesiones/')

    def setUp(self):
        super().setUp()
        from seguridad.models import GroupModulo, Modulo
        rol, _creado = GroupModulo.objects.get_or_create(group=Group.objects.get(name='Cliente'))
        for orden, ruta in enumerate(self.PANTALLAS_CLIENTE):
            rol.modulos.add(Modulo.objects.create(url=ruta, nombre=ruta, orden=orden))
        administracion, _creado = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Administrador'))
        administracion.modulos.add(Modulo.objects.create(url='/autenticacion/usuario/', nombre='Usuarios', orden=9))
        self.registrar()
        self.persona = self.nuevo()

    def peticion(self, ruta):
        from django.contrib.sessions.backends.db import SessionStore
        peticion = RequestFactory().get(ruta)
        peticion.user = self.persona
        peticion.session = SessionStore()
        peticion.is_ajax = False
        peticion.COOKIES = {}
        return peticion

    def test_entra_al_panel_sin_pantalla_de_sin_acceso(self):
        respuesta = self.cliente.get('/panel/')
        self.assertIn(respuesta.status_code, (200, 302))
        if respuesta.status_code == 302:
            self.assertTrue(respuesta['Location'].startswith('/bienvenida/'), respuesta['Location'])
            respuesta = self.cliente.get(respuesta['Location'], follow=True)
            self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertNotIn('Tu usuario todavía no tiene acceso al panel', html)
        self.assertNotIn('Esta sección no está en tu perfil', html)
        self.assertIn('Reenviar enlace', html)
        self.assertIn(CORREO, html)

    def test_ve_las_pantallas_del_rol_cliente_y_ninguna_administrativa(self):
        from core.funciones import secure_module
        from seguridad.perfiles import PANTALLAS_SOLO_ADMINISTRATIVAS, es_administrador_plataforma, perfiles_de
        self.assertFalse(es_administrador_plataforma(self.persona))
        self.assertEqual(perfiles_de(self.persona), ('cliente',))
        vista = secure_module(lambda request: HttpResponse('pantalla'))
        for ruta in self.PANTALLAS_CLIENTE:
            self.assertEqual(vista(self.peticion(ruta)).content, b'pantalla', ruta)
        for ruta in PANTALLAS_SOLO_ADMINISTRATIVAS:
            self.assertNotEqual(vista(self.peticion(ruta)).content, b'pantalla', ruta)
        self.assertNotEqual(self.cliente.get('/admin/').status_code, 200)


class DuplicadoTest(BaseSimple):
    def test_correo_existente_lo_dice_sin_sesion_y_avisa_al_dueno(self):
        from autenticacion.models import Usuario
        dueno = Usuario.objects.create_user(username='dueno', email=CORREO, password='x', is_active=True)
        with mock.patch('public.view_registro.make_password') as relleno:
            cuerpo = self.registrar(email=CORREO.upper())
        relleno.assert_called_once_with(CLAVE)
        self.assertEqual(cuerpo['campo'], 'id_email')
        self.assertTrue(cuerpo['visible'])
        self.assertIn('Ya hay una cuenta con ese correo', cuerpo['mensaje'])
        self.assertNotIn('_auth_user_id', self.cliente.session)
        self.assertEqual(Usuario.objects.filter(email__iexact=CORREO).count(), 1)
        self.assertEqual(self.correo.call_args.args[1], 'email/registro_cuenta_existente.html')
        self.assertEqual(self.correo.call_args.args[3], [dueno.email])

    def test_correo_usado_como_usuario_de_una_cuenta_dada_de_baja(self):
        from autenticacion.models import Usuario
        Usuario.objects.create_user(username=CORREO, email='otro@ejemplo.test', password='x', is_active=False,
                                    status=False)
        cuerpo = self.registrar()
        self.assertFalse(cuerpo['respuesta'])
        self.assertEqual(cuerpo['campo'], 'id_email')
        self.assertEqual(Usuario.objects.filter(username=CORREO).count(), 1)

    def test_cuenta_pendiente_del_flujo_anterior_recibe_su_enlace(self):
        from autenticacion.models import Usuario
        Usuario.objects.create_user(username='vieja', email=CORREO, password=CLAVE, is_active=False,
                                    correo_pendiente=True)
        self.assertFalse(self.registrar()['respuesta'])
        self.assertEqual(self.correo.call_args.args[1], 'email/registro_usuario.html')

    def test_avisos_con_tope_y_limite_por_ip_frena_la_enumeracion(self):
        from autenticacion.models import Usuario
        Usuario.objects.create_user(username='duena', email=CORREO, password='x', is_active=True)
        for numero in range(rs.AVISOS_POR_CORREO_HORA + 2):
            self.registrar(cliente=Client(REMOTE_ADDR=f'203.0.113.{numero + 1}'))
        self.assertEqual(self.correo.call_count, rs.AVISOS_POR_CORREO_HORA)
        for _ in range(rs.ALTAS_POR_IP_DIA):
            self.assertIn('Ya hay una cuenta', self.registrar(cliente=Client(REMOTE_ADDR='198.51.100.50'))['mensaje'])
        cuerpo = self.registrar(cliente=Client(REMOTE_ADDR='198.51.100.50'), email='sobra@ejemplo.test')
        self.assertEqual(cuerpo, {'respuesta': False, 'mensaje': 'Demasiadas cuentas nuevas desde esta conexión.'})


class AntiAbusoSimpleTest(BaseSimple):
    def test_trampa_y_envio_rapido_fingen_exito_sin_crear_ni_sesion(self):
        for cambio in ({rs.CAMPO_TRAMPA: 'https://spam.example'}, {rs.CAMPO_TIEMPO: rs.marca_tiempo()}):
            cuerpo = self.registrar(**cambio)
            self.assertEqual(cuerpo, {'respuesta': True, 'to': '/panel/'})
            self.assertIsNone(self.nuevo())
            self.assertNotIn('_auth_user_id', self.cliente.session)
        self.correo.assert_not_called()

    def test_marca_de_tiempo_y_limite_por_ip(self):
        self.assertEqual(self.registrar(**{rs.CAMPO_TIEMPO: ''})['mensaje'], 'Recarga la página e inténtalo de nuevo.')
        for numero in range(rs.ALTAS_POR_IP_DIA):
            self.assertTrue(self.registrar(cliente=Client(REMOTE_ADDR='198.51.100.40'),
                                           email=f'p{numero}@ejemplo.test')['respuesta'])
        cuerpo = self.registrar(cliente=Client(REMOTE_ADDR='198.51.100.40'), email='sobra@ejemplo.test')
        self.assertFalse(cuerpo['respuesta'])
        self.assertIsNone(self.usuario(email='sobra@ejemplo.test'))

    def test_sin_csrf_no_entra(self):
        cliente = Client(enforce_csrf_checks=True, REMOTE_ADDR='198.51.100.41')
        self.assertEqual(cliente.post('/register/', self.datos()).status_code, 403)
        self.assertIsNone(self.nuevo())

    def test_con_sesion_no_registra_otra_cuenta(self):
        self.registrar()
        cuerpo = self.registrar(email='segunda@ejemplo.test')
        self.assertFalse(cuerpo['respuesta'])
        self.assertIsNone(self.usuario(email='segunda@ejemplo.test'))


class AccionesSensiblesTest(BaseSimple):
    def setUp(self):
        super().setUp()
        self.registrar()
        self.persona = self.nuevo()

    def confirmar(self):
        enlace = self.correo.call_args.args[2]['enlace'].replace('https://plataforma.ejemplo.test', '')
        return self.cliente.post(enlace)

    def test_conectar_redes_bloqueado_hasta_confirmar(self):
        from seguridad.conexiones import aviso_red_no_habilitada
        for red in ('whatsapp_qr', 'whatsapp_api', 'facebook', 'instagram', 'tiktok', 'linkedin', 'youtube'):
            self.assertEqual(aviso_red_no_habilitada(self.persona, red), rs.aviso_confirmar(rs.PARA_CONECTAR), red)
        self.confirmar()
        self.persona.refresh_from_db()
        with mock.patch('seguridad.conexiones.red_habilitada', return_value=True):
            self.assertEqual(aviso_red_no_habilitada(self.persona, 'tiktok'), '')

    def test_conectar_por_la_vista_muestra_el_aviso(self):
        from whatsapp import view_sesiones
        peticion = RequestFactory().post('/whatsapp/sesiones/', {'action': 'baileys_start'})
        peticion.user = self.persona
        cuerpo = json.loads(view_sesiones._accion_baileys_start(peticion).content)
        self.assertEqual(cuerpo, {'error': True, 'message': rs.aviso_confirmar(rs.PARA_CONECTAR)})

    def test_superusuario_y_cuenta_confirmada_no_se_frenan(self):
        from autenticacion.models import Usuario
        jefe = Usuario(username='jefe', is_superuser=True, is_active=True, correo_pendiente=True)
        self.assertFalse(rs.correo_sin_confirmar(jefe))
        self.assertTrue(rs.correo_sin_confirmar(self.persona))
        self.confirmar()
        self.assertFalse(rs.correo_sin_confirmar(Usuario.objects.get(pk=self.persona.pk)))

    def test_invitar_equipo_bloqueado_hasta_confirmar(self):
        from autenticacion.models import Usuario
        with mock.patch('seguridad.view_bienvenida.pasos_disponibles', return_value=['marca', 'equipo', 'asistente']), \
                mock.patch('seguridad.view_bienvenida.enviar') as enviar:
            respuesta = self.cliente.post('/bienvenida/equipo/', {'correo': ['equipo@ejemplo.test'], 'rol': ['asesor']})
            self.assertRedirects(respuesta, '/bienvenida/equipo/', fetch_redirect_response=False)
            self.assertFalse(Usuario.objects.filter(email='equipo@ejemplo.test').exists())
            enviar.assert_not_called()
            pagina = self.cliente.get('/bienvenida/equipo/').content.decode()
            self.assertIn('Confirma tu correo para invitar a tu equipo', pagina)
            self.assertIn('Reenviar enlace', pagina)
            vacio = self.cliente.post('/bienvenida/equipo/', {'correo': [''], 'rol': ['asesor']})
            self.assertRedirects(vacio, '/bienvenida/asistente/', fetch_redirect_response=False)
            self.confirmar()
            respuesta = self.cliente.post('/bienvenida/equipo/', {'correo': ['equipo@ejemplo.test'], 'rol': ['asesor']})
            self.assertRedirects(respuesta, '/bienvenida/asistente/', fetch_redirect_response=False)
            self.assertTrue(Usuario.objects.filter(email='equipo@ejemplo.test').exists())
            enviar.assert_called_once()


class ConfirmarCorreoTest(BaseSimple):
    def setUp(self):
        super().setUp()
        self.registrar()
        self.persona = self.nuevo()
        self.enlace = self.correo.call_args.args[2]['enlace'].replace('https://plataforma.ejemplo.test', '')

    def test_el_enlace_sobrevive_a_nuevos_ingresos_y_sirve_una_vez(self):
        otro = Client()
        self.assertTrue(json.loads(otro.post('/login/', {'usuario': CORREO, 'password': CLAVE}).content)['resp'])
        self.assertContains(otro.get(self.enlace), 'Confirmar mi correo')
        respuesta = self.cliente.post(self.enlace)
        self.assertRedirects(respuesta, '/panel/', fetch_redirect_response=False)
        usuario = self.nuevo()
        self.assertTrue(usuario.is_active)
        self.assertFalse(usuario.correo_pendiente)
        self.assertContains(self.cliente.get(self.enlace), 'Pide un enlace <em>nuevo</em>')
        self.assertNotContains(self.cliente.get('/bienvenida/', follow=True), 'Reenviar enlace')

    def test_sin_sesion_pide_iniciar_sesion_y_no_confirma(self):
        anonimo = Client()
        pagina = anonimo.get(self.enlace)
        self.assertContains(pagina, 'Iniciar sesión para confirmar')
        self.assertContains(pagina, rs.URL_NO_FUI_YO)
        self.assertNotContains(pagina, 'Confirmar mi correo')
        anonimo.post(self.enlace)
        self.assertTrue(self.nuevo().correo_pendiente)
        self.assertTrue(json.loads(anonimo.post('/login/', {'usuario': CORREO, 'password': CLAVE}).content)['resp'])
        self.assertRedirects(anonimo.post(self.enlace), '/panel/', fetch_redirect_response=False)
        self.assertFalse(self.nuevo().correo_pendiente)

    def test_con_la_sesion_de_otra_cuenta_no_confirma(self):
        from autenticacion.models import Usuario
        Usuario.objects.create_user(username='intruso@ejemplo.test', email='intruso@ejemplo.test', password=CLAVE,
                                    is_active=True, is_staff=True)
        intruso = Client()
        self.assertTrue(json.loads(intruso.post('/login/', {'usuario': 'intruso@ejemplo.test',
                                                            'password': CLAVE}).content)['resp'])
        self.assertContains(intruso.get(self.enlace), 'Este enlace es de otra cuenta')
        intruso.post(self.enlace)
        self.assertTrue(self.nuevo().correo_pendiente)

    def test_cuenta_activa_desactivada_por_el_administrador_no_se_reactiva(self):
        from autenticacion.models import Usuario
        Usuario.objects.filter(pk=self.persona.pk).update(is_active=False)
        persona = self.nuevo()
        token = rs.token_verificacion.make_token(persona)
        uid = urlsafe_base64_encode(force_bytes(persona.pk))
        Client().post(f'/register/verificar/{uid}/{token}/')
        self.assertFalse(self.nuevo().is_active)

    def test_enlace_viejo_de_cuenta_inactiva_sigue_sirviendo(self):
        from autenticacion.models import Usuario
        vieja = Usuario.objects.create_user(username='vieja', email='vieja@ejemplo.test', password=CLAVE,
                                           is_active=False, correo_pendiente=True)

        class TokenAnterior(PasswordResetTokenGenerator):
            key_salt = rs.TokenVerificacion.key_salt

            def _make_hash_value(self, user, timestamp):
                return f'{super()._make_hash_value(user, timestamp)}{user.is_active}{user.correo_pendiente}'

        token = TokenAnterior().make_token(vieja)
        self.assertTrue(rs.token_verificacion.check_token(vieja, token))
        uid = urlsafe_base64_encode(force_bytes(vieja.pk))
        cliente = Client()
        self.assertContains(cliente.get(f'/register/verificar/{uid}/{token}/'), 'Activar mi cuenta')
        self.assertRedirects(cliente.post(f'/register/verificar/{uid}/{token}/'), '/login/', fetch_redirect_response=False)
        vieja.refresh_from_db()
        self.assertTrue(vieja.is_active)
        self.assertFalse(vieja.correo_pendiente)

    def test_enlace_vencido_no_confirma(self):
        ahora = rs.token_verificacion._now()
        with mock.patch.object(rs.TokenVerificacion, '_now', return_value=ahora + timedelta(hours=rs.VIGENCIA_HORAS + 1)):
            self.assertContains(self.cliente.post(self.enlace), 'Pide un enlace <em>nuevo</em>')
        self.assertTrue(self.nuevo().correo_pendiente)


class ReenviarEnlaceTest(BaseSimple):
    def test_reenviar_con_limite_y_vuelta_segura(self):
        self.registrar()
        self.correo.reset_mock()
        for _ in range(rs.REENVIOS_POR_CORREO_HORA + 2):
            respuesta = self.cliente.post(rs.URL_REENVIAR, {'volver': '/publicaciones/?x=1'})
            self.assertRedirects(respuesta, '/publicaciones/?x=1', fetch_redirect_response=False)
        self.assertEqual(self.correo.call_count, rs.REENVIOS_POR_CORREO_HORA)
        self.assertEqual(self.correo.call_args.args[3], [CORREO])
        externo = self.cliente.post(rs.URL_REENVIAR, {'volver': 'https://malo.example/'})
        self.assertRedirects(externo, '/panel/', fetch_redirect_response=False)

    def test_solo_post_con_sesion_y_con_csrf(self):
        self.assertEqual(self.cliente.get(rs.URL_REENVIAR).status_code, 405)
        self.assertRedirects(self.cliente.post(rs.URL_REENVIAR), '/login/', fetch_redirect_response=False)
        self.registrar()
        self.correo.reset_mock()
        estricto = Client(enforce_csrf_checks=True)
        estricto.cookies = self.cliente.cookies
        self.assertEqual(estricto.post(rs.URL_REENVIAR).status_code, 403)
        self.correo.assert_not_called()

    def test_confirmado_no_reenvia(self):
        from autenticacion.models import Usuario
        self.registrar()
        Usuario.objects.filter(email=CORREO).update(correo_pendiente=False)
        self.correo.reset_mock()
        self.cliente.post(rs.URL_REENVIAR)
        self.correo.assert_not_called()

    def test_fallo_del_correo_sin_texto_crudo(self):
        self.registrar()
        with mock.patch.object(rs, 'enviar_verificacion', side_effect=RuntimeError('secreto')), \
                self.assertLogs('public.view_registro', level='ERROR') as registro:
            respuesta = self.cliente.post(rs.URL_REENVIAR, follow=True)
        self.assertNotIn('secreto', ' '.join(registro.output))
        self.assertNotIn('secreto', respuesta.content.decode())


class CuentaExistenteSinTocarTest(BaseSimple):
    def test_cuentas_viejas_conservan_su_usuario_y_entran_igual(self):
        from autenticacion.models import Usuario
        Usuario.objects.create_user(username='aperez', email='a@ejemplo.test', password=CLAVE, is_active=True,
                                    last_login=timezone.now())
        cuerpo = json.loads(Client().post('/login/', {'usuario': 'aperez', 'password': CLAVE}).content)
        self.assertTrue(cuerpo['resp'])
        self.assertEqual(Usuario.objects.get(email='a@ejemplo.test').username, 'aperez')


class SinCorreoTest(BaseSimple):
    def setUp(self):
        super().setUp()
        sin_correo = mock.patch('public.registro_seguro.correo_disponible', return_value=False)
        sin_correo.start()
        self.addCleanup(sin_correo.stop)
        contacto = mock.patch('public.registro_seguro.contacto_soporte', return_value='soporte@ejemplo.test')
        contacto.start()
        self.addCleanup(contacto.stop)

    def test_alta_entra_sin_enviar_ni_decir_que_envio(self):
        cuerpo = self.registrar()
        self.assertTrue(cuerpo['respuesta'])
        self.assertIsNotNone(self.nuevo())
        self.correo.assert_not_called()

    def test_aviso_amarillo_dice_a_quien_escribir_y_no_ofrece_reenviar(self):
        self.registrar()
        pagina = self.cliente.get('/bienvenida/', follow=True).content.decode()
        self.assertIn('Ahora no podemos enviar correos. Escríbenos a soporte@ejemplo.test', pagina)
        self.assertNotIn('Reenviar enlace', pagina)
        self.assertNotIn('con el enlace que te enviamos', pagina)

    def test_reenviar_no_envia_y_lo_dice(self):
        self.registrar()
        respuesta = self.cliente.post(rs.URL_REENVIAR, {'volver': '/panel/'}, follow=True)
        self.correo.assert_not_called()
        self.assertContains(respuesta, 'Ahora no podemos enviar correos')
        self.assertNotContains(respuesta, 'Te enviamos un enlace nuevo')

    def test_bloqueo_de_acciones_dice_a_quien_escribir(self):
        self.assertIn('soporte@ejemplo.test', rs.aviso_confirmar(rs.PARA_CONECTAR))
        self.assertNotIn('Reenviar enlace', rs.aviso_confirmar(rs.PARA_CONECTAR))

    def test_revisa_tu_correo_no_dice_que_envio(self):
        pagina = self.cliente.get(rs.URL_REVISA_CORREO).content.decode()
        self.assertIn('Ahora no podemos enviar correos. Escríbenos a soporte@ejemplo.test', pagina)
        self.assertNotIn('Te enviamos un enlace', pagina)
        self.assertNotIn('Reenviar el enlace', pagina)

    def test_sin_correo_de_contacto_pide_a_la_administracion(self):
        with mock.patch('public.registro_seguro.contacto_soporte', return_value=''):
            self.assertIn('administración de la plataforma', rs.aviso_sin_correo())


class CorreoDisponibleTest(SimpleTestCase):
    def test_lee_la_configuracion_del_correo(self):
        with mock.patch('core.email_config._configuracion_incompleta', return_value='falta EMAIL_HOST'):
            self.assertFalse(rs.correo_disponible())
        with mock.patch('core.email_config._configuracion_incompleta', return_value=''):
            self.assertTrue(rs.correo_disponible())
        with mock.patch('core.email_config._configuracion_incompleta', side_effect=RuntimeError('x')), \
                self.assertLogs('public.registro_seguro', level='ERROR'):
            self.assertFalse(rs.correo_disponible())


class LimitesV2Test(BaseSimple):
    def test_prefijo_solo_digitos_aunque_no_haya_paises_con_codigo(self):
        from area_geografica.models import Pais
        Pais.objects.update(codigotelefono='')
        for malo in ('abc', '59a', '+593', '1234567'):
            cuerpo = self.registrar(prefijo=malo)
            self.assertFalse(cuerpo['respuesta'], malo)
        self.assertIsNone(self.nuevo())

    def test_ipv6_de_una_misma_red_comparte_el_limite(self):
        self.assertEqual(rs.ip_agrupada('2001:db8:1:2:aaaa::1'), rs.ip_agrupada('2001:db8:1:2:bbbb::9'))
        self.assertNotEqual(rs.ip_agrupada('2001:db8:1:2::1'), rs.ip_agrupada('2001:db8:1:3::1'))
        self.assertEqual(rs.ip_agrupada('::ffff:198.51.100.7'), '198.51.100.7')
        self.assertEqual(rs.ip_agrupada('198.51.100.7'), '198.51.100.7')
        self.assertEqual(rs.ip_agrupada('no-es-ip'), 'no-es-ip')

    def test_tope_global_de_altas_por_dia(self):
        from autenticacion.models import Usuario
        with mock.patch('public.registro_seguro.altas_por_dia_global', return_value=1):
            self.assertTrue(self.registrar()['respuesta'])
            otro = Client(REMOTE_ADDR='203.0.113.50')
            cuerpo = self.registrar(cliente=otro, email='otra.persona@ejemplo.test')
        self.assertFalse(cuerpo['respuesta'])
        self.assertEqual(cuerpo['mensaje'], 'Hoy ya abrimos todas las cuentas nuevas que podemos. Inténtalo mañana.')
        self.assertFalse(Usuario.objects.filter(email='otra.persona@ejemplo.test').exists())

    @override_settings(REGISTRO_ALTAS_POR_DIA=7)
    def test_tope_global_configurable(self):
        self.assertEqual(rs.altas_por_dia_global(), 7)


class ConstructorPideCorreoTest(BaseSimple):
    def peticion(self, usuario):
        from django.contrib.messages.storage.fallback import FallbackStorage
        peticion = RequestFactory().post('/crm/constructor/', {'action': 'preparar', 'pestana': 'negocio'})
        peticion.user = usuario
        peticion.session = {}
        peticion._messages = FallbackStorage(peticion)
        return peticion

    def test_sin_confirmar_no_prepara_y_con_confirmar_si(self):
        from crm import view_constructor
        self.registrar()
        persona = self.nuevo()
        with mock.patch.object(view_constructor, 'acceso', return_value={'puede_cambiar': True}), \
                mock.patch.object(view_constructor, '_preparar', return_value=HttpResponse('preparado')) as preparar:
            peticion = self.peticion(persona)
            respuesta = view_constructor._post(peticion)
            self.assertEqual(respuesta.status_code, 302)
            preparar.assert_not_called()
            textos = [str(m) for m in peticion._messages]
            self.assertTrue(any('Confirma tu correo para usar el Constructor con IA' in t for t in textos))
            persona.correo_pendiente = False
            self.assertEqual(view_constructor._post(self.peticion(persona)).content, b'preparado')
            preparar.assert_called_once()


class RecuperarSinMayusculasTest(BaseSimple):
    def setUp(self):
        super().setUp()
        enviar = mock.patch('autenticacion.recuperar_clave.enviar_correo_html')
        self.enviar = enviar.start()
        self.addCleanup(enviar.stop)

    def test_usuario_y_correo_escritos_con_mayusculas(self):
        self.registrar()
        self.cliente.post('/autenticacion/recuperar/', {'usuario': 'Ana.Prueba@Ejemplo.TEST',
                                                        'email': 'ANA.PRUEBA@ejemplo.test'})
        self.enviar.assert_called_once()
        self.assertEqual(self.enviar.call_args.args[0]['to'], [CORREO])

    def test_dos_cuentas_que_solo_cambian_mayusculas_no_reciben_nada(self):
        from autenticacion.models import Usuario
        Usuario.objects.create_user(username='Pepe', email='pepe@ejemplo.test', password=CLAVE, is_active=True)
        Usuario.objects.create_user(username='pepe', email='pepe@ejemplo.test', password=CLAVE, is_active=True)
        Client().post('/autenticacion/recuperar/', {'usuario': 'PEPE', 'email': 'pepe@ejemplo.test'})
        self.enviar.assert_not_called()
        Client().post('/autenticacion/recuperar/', {'usuario': 'pepe', 'email': 'pepe@ejemplo.test'})
        self.enviar.assert_called_once()


class ScriptConfirmarCorreoTest(BaseSimple):
    def test_vista_previa_confirmar_y_revertir(self):
        import tempfile
        from scripts import confirmar_correo as script
        self.registrar()
        persona = self.nuevo()
        encontrada, error = script.buscar(correo=CORREO.upper())
        self.assertEqual((encontrada.pk, error), (persona.pk, ''))
        self.assertEqual(script.motivo_para_no_tocar(persona), '')
        with tempfile.TemporaryDirectory() as carpeta:
            ruta, cambiadas = script.confirmar(persona, carpeta)
            self.assertEqual(cambiadas, 1)
            self.assertFalse(self.nuevo().correo_pendiente)
            self.assertIn('ya tiene el correo confirmado', script.motivo_para_no_tocar(self.nuevo()))
            self.assertEqual(script.revertir(ruta), 1)
        self.assertTrue(self.nuevo().correo_pendiente)

    def test_no_toca_cuentas_inactivas_ni_correos_repetidos(self):
        from autenticacion.models import Usuario
        from scripts import confirmar_correo as script
        inactiva = Usuario.objects.create_user(username='inactiva', email='i@ejemplo.test', password=CLAVE,
                                               is_active=False, correo_pendiente=True)
        self.assertIn('no está activa', script.motivo_para_no_tocar(inactiva))
        self.assertIn('No encontré', script.motivo_para_no_tocar(None))
        Usuario.objects.create_user(username='r1', email='rep@ejemplo.test', password=CLAVE)
        Usuario.objects.create_user(username='r2', email='rep@ejemplo.test', password=CLAVE)
        self.assertEqual(script.buscar(correo='rep@ejemplo.test'), (None, 'Hay más de una cuenta con ese correo: usa --id.'))

    def test_id_debe_ser_numero(self):
        from scripts import confirmar_correo as script
        for malo in (['--id', ' 5'], ['--id', '+5'], ['--id', '５'], ['--id']):
            with self.assertRaises(SystemExit):
                script.leer_argumentos(malo)
        self.assertEqual(script.leer_argumentos(['--id', '25', '--aplicar'])['id'], 25)
