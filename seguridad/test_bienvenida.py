"""Pruebas de la bienvenida del primer ingreso y de las invitaciones del equipo, sin base de datos."""
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.http import Http404, HttpResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.template import Context, Engine
from django.test import RequestFactory, SimpleTestCase

from seguridad import bienvenida, invitaciones, view_bienvenida
from seguridad.redes import opciones_conectar

SESIONES = '/whatsapp/sesiones/'
DUENO = 'seguridad.bienvenida.es_dueno'


def usuario(**extra):
    datos = {'pk': 7, 'id': 7, 'is_authenticated': True, 'is_superuser': False, 'bienvenida_vista': False,
             'is_active': True, 'first_name': 'VALERIA', 'username': 'valeria', 'email': 'valeria@ejemplo.com',
             'password': 'pbkdf2_sha256$x$y$z', 'last_login': None, 'save': mock.Mock(),
             'get_email_field_name': lambda: 'email', 'get_full_name': lambda: 'Valeria Ruiz'}
    datos.update(extra)
    return SimpleNamespace(**datos)


class Sesion(dict):
    modified = False


def pedido(metodo, ruta, user, datos=None):
    fabrica = RequestFactory()
    request = fabrica.post(ruta, datos or {}) if metodo == 'post' else fabrica.get(ruta, datos or {})
    request.user, request.session = user, Sesion()
    return request


class QuienLaVeTest(SimpleTestCase):
    def test_el_dueno_nuevo_la_ve(self):
        with mock.patch(DUENO, return_value=True):
            self.assertTrue(bienvenida.debe_ver(usuario(), {SESIONES}))

    def test_quien_ya_la_vio_no(self):
        with mock.patch(DUENO, return_value=True):
            self.assertFalse(bienvenida.debe_ver(usuario(bienvenida_vista=True), {SESIONES}))

    def test_un_integrante_del_equipo_de_otro_no(self):
        with mock.patch(DUENO, return_value=False):
            self.assertFalse(bienvenida.debe_ver(usuario(), {SESIONES}))
            self.assertEqual(bienvenida.pasos_disponibles(usuario(), {SESIONES}), [])

    def test_el_superusuario_no_es_llevado_pero_puede_abrirla(self):
        admin = usuario(is_superuser=True)
        self.assertFalse(bienvenida.debe_ver(admin, set()))
        self.assertEqual(bienvenida.pasos_disponibles(admin, set()), ['redes', 'marca', 'asistente'])

    def test_el_superusuario_no_invita_desde_la_bienvenida(self):
        self.assertNotIn('equipo', bienvenida.pasos_disponibles(usuario(is_superuser=True), {SESIONES}))

    def test_un_anonimo_no_tiene_pasos(self):
        self.assertEqual(bienvenida.pasos_disponibles(SimpleNamespace(is_authenticated=False), {SESIONES}), [])

    def test_el_inicio_no_consulta_modulos_si_ya_la_vio(self):
        with mock.patch('seguridad.funciones_inicio.urls_permitidas') as urls:
            self.assertFalse(bienvenida.ir_a_bienvenida(usuario(bienvenida_vista=True), [1, 2]))
        urls.assert_not_called()

    def test_el_inicio_lleva_al_dueno_nuevo(self):
        with mock.patch('seguridad.funciones_inicio.urls_permitidas', return_value={SESIONES}), \
                mock.patch(DUENO, return_value=True):
            self.assertTrue(bienvenida.ir_a_bienvenida(usuario(), [1]))

    def test_el_inicio_redirige_antes_de_marcar_la_vieja_bienvenida(self):
        codigo = (Path(settings.BASE_DIR) / 'seguridad/view_index.py').read_text(encoding='utf-8')
        self.assertLess(codigo.index('ir_a_bienvenida(persona'), codigo.index("persona.bienvenida_vista = True"))


class PasosPorPermisoTest(SimpleTestCase):
    def pasos(self, permitidas):
        with mock.patch(DUENO, return_value=True):
            return bienvenida.pasos_disponibles(usuario(), permitidas)

    def test_sin_modulos_solo_la_marca(self):
        self.assertEqual(self.pasos(set()), ['marca'])

    def test_redes_y_equipo_piden_la_pantalla_de_sesiones(self):
        self.assertEqual(self.pasos({SESIONES}), ['redes', 'marca', 'equipo'])

    def test_el_asistente_pide_el_agente_o_los_flujos(self):
        self.assertIn('asistente', self.pasos({'/crm/entrenamiento/wizard/'}))
        self.assertIn('asistente', self.pasos({'/crm/departamentos_chatbots/'}))

    def test_siguiente_y_ultimo(self):
        self.assertEqual(bienvenida.siguiente(['redes', 'marca'], 'redes'), 'marca')
        self.assertEqual(bienvenida.siguiente(['redes', 'marca'], 'marca'), bienvenida.LISTO)


class VistaTest(SimpleTestCase):
    def llamar(self, request, paso, permitidas=frozenset({SESIONES}), dueno=True):
        with mock.patch.object(view_bienvenida, 'addData'), \
                mock.patch.object(view_bienvenida, 'urls_permitidas', return_value=set(permitidas)), \
                mock.patch(DUENO, return_value=dueno), \
                mock.patch.object(view_bienvenida, 'render', return_value=HttpResponse('ok')) as pintar, \
                mock.patch.object(view_bienvenida, '_contexto', return_value={}), \
                mock.patch.object(view_bienvenida, '_guardar_marca', return_value=True), \
                mock.patch.object(view_bienvenida, '_guardar_equipo'):
            return view_bienvenida.bienvenida_view(request, paso), pintar

    def test_sin_pasos_vuelve_al_inicio(self):
        respuesta, _ = self.llamar(pedido('get', '/bienvenida/', usuario()), '', dueno=False)
        self.assertEqual(respuesta.url, '/panel/')

    def test_la_raiz_lleva_al_primer_paso(self):
        respuesta, _ = self.llamar(pedido('get', '/bienvenida/', usuario()), '')
        self.assertEqual(respuesta.url, '/bienvenida/redes/')

    def test_un_paso_sin_permiso_no_existe(self):
        with self.assertRaises(Http404):
            self.llamar(pedido('get', '/bienvenida/equipo/', usuario()), 'equipo', permitidas=set())
        with self.assertRaises(Http404):
            self.llamar(pedido('get', '/bienvenida/otro/', usuario()), 'otro')

    def test_el_ultimo_paso_marca_vista_y_lleva_a_listo(self):
        persona = usuario()
        respuesta, _ = self.llamar(pedido('post', '/bienvenida/equipo/', persona), 'equipo')
        self.assertEqual(respuesta.url, '/bienvenida/listo/')
        self.assertTrue(persona.bienvenida_vista)
        persona.save.assert_called_once_with(update_fields=['bienvenida_vista'])

    def test_un_paso_intermedio_no_marca(self):
        persona = usuario()
        respuesta, _ = self.llamar(pedido('post', '/bienvenida/redes/', persona), 'redes')
        self.assertEqual(respuesta.url, '/bienvenida/marca/')
        self.assertFalse(persona.bienvenida_vista)

    def test_volver_al_paso_olvida_el_regreso_guardado(self):
        request = pedido('get', '/bienvenida/redes/', usuario())
        request.session[bienvenida.CLAVE_VOLVER] = '/bienvenida/redes/'
        self.llamar(request, 'redes')
        self.assertNotIn(bienvenida.CLAVE_VOLVER, request.session)

    def test_el_equipo_invita_a_nombre_de_quien_pide(self):
        persona = usuario()
        request = pedido('post', '/bienvenida/equipo/', persona,
                         {'correo': ['ana@ejemplo.com'], 'rol': ['supervisor'], 'dueno': '99'})
        with mock.patch.object(view_bienvenida, 'reservar_cupo', side_effect=lambda dueno, cantidad: cantidad), \
                mock.patch.object(view_bienvenida, 'invitar', return_value=(invitaciones.CREADA, usuario(pk=8))) as invitar, \
                mock.patch.object(view_bienvenida, 'enviar') as enviar, \
                mock.patch.object(view_bienvenida, '_perfil', return_value=None), \
                mock.patch.object(view_bienvenida, 'messages'):
            view_bienvenida._guardar_equipo(request)
        invitar.assert_called_once_with(persona, 'ana@ejemplo.com', 'supervisor')
        enviar.assert_called_once()
        self.assertEqual(request.session[bienvenida.CLAVE_INVITADOS], 1)

    def test_el_resultado_no_dice_que_correo_tenia_cuenta(self):
        request = pedido('post', '/bienvenida/equipo/', usuario(), {'correo': ['ana@ejemplo.com'], 'rol': ['asesor']})
        with mock.patch.object(view_bienvenida, 'reservar_cupo', side_effect=lambda dueno, cantidad: cantidad), \
                mock.patch.object(view_bienvenida, 'invitar', return_value=(invitaciones.EXISTE, None)), \
                mock.patch.object(view_bienvenida, 'enviar') as enviar, \
                mock.patch.object(view_bienvenida, '_perfil', return_value=None), \
                mock.patch.object(view_bienvenida, 'messages') as mensajes:
            view_bienvenida._guardar_equipo(request)
        enviar.assert_not_called()
        self.assertEqual(request.session[bienvenida.CLAVE_INVITADOS], 1)
        self.assertEqual(mensajes.success.call_count, 1)
        mensajes.info.assert_not_called()

    def test_sin_cupo_solo_invita_lo_que_cabe(self):
        persona = usuario()
        request = pedido('post', '/bienvenida/equipo/', persona,
                         {'correo': ['ana@ejemplo.com', 'luis@ejemplo.com'], 'rol': ['asesor', 'asesor']})
        with mock.patch.object(view_bienvenida, 'reservar_cupo', return_value=1) as cupo, \
                mock.patch.object(view_bienvenida, 'invitar', return_value=(invitaciones.CREADA, usuario(pk=8))) as invitar, \
                mock.patch.object(view_bienvenida, 'enviar'), \
                mock.patch.object(view_bienvenida, '_perfil', return_value=None), \
                mock.patch.object(view_bienvenida, 'messages') as mensajes:
            view_bienvenida._guardar_equipo(request)
        cupo.assert_called_once_with(7, 2)
        invitar.assert_called_once_with(persona, 'ana@ejemplo.com', 'asesor')
        mensajes.warning.assert_called_once()
        self.assertEqual(request.session[bienvenida.CLAVE_INVITADOS], 1)


class SaltarTest(SimpleTestCase):
    def test_saltar_marca_vista_y_vuelve_al_inicio(self):
        persona = usuario()
        request = pedido('post', '/bienvenida/saltar/', persona)
        request.session[bienvenida.CLAVE_VOLVER] = '/bienvenida/redes/'
        respuesta = view_bienvenida.saltar_view(request)
        self.assertEqual((respuesta.status_code, respuesta.url), (302, '/panel/'))
        self.assertTrue(persona.bienvenida_vista)
        self.assertNotIn(bienvenida.CLAVE_VOLVER, request.session)

    def test_saltar_solo_por_post(self):
        self.assertEqual(view_bienvenida.saltar_view(pedido('get', '/bienvenida/saltar/', usuario())).status_code, 405)

    def test_marcar_dos_veces_no_vuelve_a_guardar(self):
        persona = usuario(bienvenida_vista=True)
        bienvenida.marcar_vista(persona)
        persona.save.assert_not_called()


class CsrfTest(SimpleTestCase):
    VISTAS = (view_bienvenida.bienvenida_view, view_bienvenida.saltar_view, view_bienvenida.aceptar_invitacion_view)

    def test_ninguna_vista_se_salta_csrf(self):
        for vista in self.VISTAS:
            self.assertFalse(getattr(vista, 'csrf_exempt', False), vista.__name__)

    def test_un_post_sin_token_se_rechaza(self):
        middleware = CsrfViewMiddleware(lambda request: HttpResponse())
        for vista in self.VISTAS:
            request = RequestFactory().post('/bienvenida/marca/', {'nombre_empresa': 'x'})
            request.user, request.session = usuario(), Sesion()
            respuesta = middleware.process_view(request, vista, (), {})
            self.assertEqual(getattr(respuesta, 'status_code', None), 403, vista.__name__)

    def test_los_formularios_llevan_token(self):
        raiz = Path(settings.BASE_DIR) / 'templates/seguridad/bienvenida'
        self.assertEqual((raiz / 'pagina.html').read_text(encoding='utf-8').count('{% csrf_token %}'), 2)
        self.assertIn('{% csrf_token %}', (raiz / 'aceptar_invitacion.html').read_text(encoding='utf-8'))


class InvitarTest(SimpleTestCase):
    def setUp(self):
        from autenticacion.models import PerfilPersona, Usuario
        from django.contrib.auth.models import Group
        from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
        self.usuarios = mock.patch.object(Usuario, 'objects').start()
        self.perfiles = mock.patch.object(PerfilPersona, 'objects').start()
        self.grupos = mock.patch.object(Group, 'objects').start()
        self.sesiones = mock.patch.object(SesionWhatsApp, 'objects').start()
        self.miembros = mock.patch.object(PerfilSesionWhatsApp, 'objects').start()
        mock.patch.object(invitaciones, 'transaction').start()
        self.addCleanup(mock.patch.stopall)

    def test_un_correo_con_cuenta_no_se_toca(self):
        self.usuarios.filter.return_value.exists.return_value = True
        self.assertEqual(invitaciones.invitar(usuario(), 'ana@ejemplo.com', 'asesor'), (invitaciones.EXISTE, None))
        self.usuarios.create_user.assert_not_called()
        self.miembros.create.assert_not_called()

    def test_crea_sin_clave_y_solo_en_las_sesiones_del_dueno(self):
        self.usuarios.filter.return_value.exists.return_value = False
        nuevo = self.usuarios.create_user.return_value
        propias = [SimpleNamespace(pk=1), SimpleNamespace(pk=2)]
        self.sesiones.filter.return_value = propias
        estado, creado = invitaciones.invitar(usuario(pk=7), 'ana@ejemplo.com', 'supervisor')
        self.assertEqual((estado, creado), (invitaciones.CREADA, nuevo))
        self.usuarios.create_user.assert_called_once_with(
            username='ana@ejemplo.com', email='ana@ejemplo.com', password=None, is_active=True, is_staff=True,
            bienvenida_vista=True)
        self.sesiones.filter.assert_called_once_with(usuario_id=7, status=True)
        self.assertEqual([c.kwargs for c in self.miembros.create.call_args_list],
                         [{'sesion': s, 'usuario': nuevo, 'rol': 'supervisor'} for s in propias])

    def test_pedidas_limpia_repite_y_limita(self):
        roles = {'asesor': 'Agente', 'supervisor': 'Supervisor'}
        correos = [' Ana@Ejemplo.com ', 'ana@ejemplo.com', 'no-es-correo', 'luis@ejemplo.com']
        self.assertEqual(invitaciones.pedidas(correos, ['supervisor', 'asesor', 'asesor', 'jefe'], roles),
                         [('ana@ejemplo.com', 'supervisor'), ('luis@ejemplo.com', 'asesor')])
        muchos = [f'p{n}@ejemplo.com' for n in range(30)]
        self.assertEqual(len(invitaciones.pedidas(muchos, [], roles)), invitaciones.MAXIMO_POR_ENVIO)

    def test_el_enlace_usa_la_direccion_configurada(self):
        with self.settings(BASE_URL_PRODUCCION='https://app.ejemplo.com/'):
            enlace = invitaciones.enlace(usuario(pk=8))
        self.assertTrue(enlace.startswith('https://app.ejemplo.com/bienvenida/invitacion/'))


class CupoTest(SimpleTestCase):
    def test_a_lo_sumo_el_limite_por_hora_y_devuelve_el_exceso(self):
        contador = {'valor': 0}

        def incr(clave, ttl=None, timeout=None, cantidad=1):
            self.assertEqual((clave, ttl), ('invitaciones:dueno:7', 3600))
            contador['valor'] += cantidad
            return contador['valor']

        with mock.patch('whatsapp.estado_compartido.incr', side_effect=incr):
            self.assertEqual(invitaciones.reservar_cupo(7, 25), 25)
            self.assertEqual(invitaciones.reservar_cupo(7, 10), invitaciones.LIMITE_POR_HORA - 25)
            self.assertEqual(invitaciones.reservar_cupo(7, 3), 0)
            self.assertEqual(invitaciones.reservar_cupo(7, 0), 0)
        self.assertEqual(contador['valor'], invitaciones.LIMITE_POR_HORA)


class TokenTest(SimpleTestCase):
    def test_sirve_una_sola_vez(self):
        persona = usuario(password='!sin-clave')
        token = invitaciones.token_invitacion.make_token(persona)
        self.assertTrue(invitaciones.token_invitacion.check_token(persona, token))
        persona.password = 'pbkdf2_sha256$nueva'
        self.assertFalse(invitaciones.token_invitacion.check_token(persona, token))

    def test_vence(self):
        persona = usuario(password='!sin-clave')
        generador = invitaciones.TokenInvitacion()
        ahora = datetime(2026, 11, 27, 9, 0)
        with mock.patch.object(generador, '_now', return_value=ahora):
            token = generador.make_token(persona)
        horas = invitaciones.VIGENCIA_HORAS
        with self.settings(PASSWORD_RESET_TIMEOUT=30 * 24 * 3600):
            with mock.patch.object(generador, '_now', return_value=ahora + timedelta(hours=horas - 1)):
                self.assertTrue(generador.check_token(persona, token))
            with mock.patch.object(generador, '_now', return_value=ahora + timedelta(hours=horas, minutes=1)):
                self.assertFalse(generador.check_token(persona, token))

    def test_no_se_cruza_con_recuperar_clave(self):
        persona = usuario(password='!sin-clave')
        self.assertFalse(invitaciones.token_invitacion.check_token(persona, default_token_generator.make_token(persona)))
        self.assertFalse(default_token_generator.check_token(persona, invitaciones.token_invitacion.make_token(persona)))

    def test_basura_no_es_token(self):
        for token in ('', 'xx', 'zzzzzzzzzzzzzzzz-abc', None):
            self.assertFalse(invitaciones.token_invitacion.check_token(usuario(), token))

    def test_un_uid_invalido_no_tiene_usuario(self):
        self.assertIsNone(invitaciones.usuario_de_invitacion('%%%', 'x-y'))


class AceptarInvitacionTest(SimpleTestCase):
    def llamar(self, request, invitado):
        with mock.patch.object(view_bienvenida, 'usuario_de_invitacion', return_value=invitado), \
                mock.patch.object(view_bienvenida, 'addData'), \
                mock.patch.object(view_bienvenida, 'messages'), \
                mock.patch.object(view_bienvenida, 'render', return_value=HttpResponse('ok')) as pintar:
            return view_bienvenida.aceptar_invitacion_view(request, 'uid', 'token'), pintar

    def test_un_enlace_vencido_o_usado_no_cambia_nada(self):
        _respuesta, pintar = self.llamar(pedido('post', '/', usuario(), {'password1': 'a', 'password2': 'a'}), None)
        self.assertFalse(pintar.call_args.args[2]['token_valido'])

    def test_un_enlace_valido_crea_la_clave_y_va_al_login(self):
        invitado = usuario(set_password=mock.Mock(), username='ana@ejemplo.com')
        clave = 'Un4-clave-larga-y-rara'
        with mock.patch.object(view_bienvenida.password_validation, 'validate_password'):
            respuesta, _ = self.llamar(pedido('post', '/', None, {'password1': clave, 'password2': clave}), invitado)
        invitado.set_password.assert_called_once_with(clave)
        invitado.save.assert_called_once_with()
        self.assertEqual(respuesta.url, settings.LOGIN_URL)

    def test_si_no_coinciden_no_guarda(self):
        invitado = usuario(set_password=mock.Mock())
        self.llamar(pedido('post', '/', None, {'password1': 'uno-largo-1', 'password2': 'otro-largo-2'}), invitado)
        invitado.set_password.assert_not_called()


class ConectarYVolverTest(SimpleTestCase):
    def test_volver_solo_a_la_bienvenida(self):
        self.assertEqual(bienvenida.ruta_volver('/bienvenida/redes/'), '/bienvenida/redes/')
        for malo in ('//evil.com/', 'https://evil.com/bienvenida/', '/panel/', '/bienvenida/../admin/',
                     '/bienvenida/redes/?x=1', '/bienvenida/Redes/', None):
            self.assertEqual(bienvenida.ruta_volver(malo), '', malo)

    def test_conectar_solo_un_panel_permitido(self):
        self.assertEqual(bienvenida.flujo_pedido('baileys', {'baileys', 'facebook'}), 'baileys')
        self.assertEqual(bienvenida.flujo_pedido('tiktok', {'baileys'}), '')
        self.assertEqual(bienvenida.flujo_pedido('', {''}), '')

    def test_recordar_volver_lo_guarda_en_la_sesion(self):
        request = pedido('get', '/whatsapp/sesiones/', usuario(), {'volver': '/bienvenida/redes/'})
        self.assertEqual(bienvenida.recordar_volver(request), '/bienvenida/redes/')
        siguiente = pedido('get', '/whatsapp/sesiones/', usuario(), {'volver': 'https://evil.com/'})
        siguiente.session = request.session
        self.assertEqual(bienvenida.recordar_volver(siguiente), '/bienvenida/redes/')

    def test_la_vista_de_sesiones_usa_ambos(self):
        codigo = (Path(settings.BASE_DIR) / 'whatsapp/view_sesiones.py').read_text(encoding='utf-8')
        self.assertIn("flujo_pedido(request.GET.get('conectar'), data['flujos_conectar'])", codigo)
        self.assertIn('recordar_volver(request)', codigo)


class TarjetasDeRedesTest(SimpleTestCase):
    ACTIVOS = {'whatsapp_api': True, 'whatsapp_qr': True, 'messenger': True, 'instagram': True, 'tiktok': False}

    def tarjetas(self, conectadas=(), permitidas=None):
        permitidas = permitidas if permitidas is not None else {
            SESIONES, '/whatsapp/sesiones/facebook/', '/whatsapp/sesiones/instagram/', '/whatsapp/sesiones/tiktok/'}
        return {t['red']: t for t in bienvenida.tarjetas_de_redes(opciones_conectar(self.ACTIVOS, permitidas), conectadas)}

    def test_seis_tarjetas_y_whatsapp_junta_api_y_qr(self):
        tarjetas = self.tarjetas()
        self.assertEqual(list(tarjetas), ['whatsapp', 'facebook', 'instagram', 'tiktok', 'linkedin', 'youtube'])
        self.assertEqual([m['nombre'] for m in tarjetas['whatsapp']['metodos']], ['API oficial', 'QR (Baileys)'])

    def test_conectar_abre_su_panel_y_sabe_volver(self):
        url = self.tarjetas()['facebook']['accion']['url']
        self.assertTrue(url.startswith('/whatsapp/sesiones/?conectar=facebook&volver='), url)

    def test_estados(self):
        tarjetas = self.tarjetas(conectadas={'instagram'})
        self.assertEqual(tarjetas['instagram']['insignia']['texto'], 'Conectada')
        self.assertEqual(tarjetas['instagram']['accion']['texto'], 'Conectar otra cuenta')
        self.assertEqual(tarjetas['tiktok']['insignia']['texto'], 'Falta configurar')
        self.assertIsNone(tarjetas['tiktok']['accion'])
        self.assertEqual(tarjetas['youtube']['insignia']['texto'], 'Próximamente')

    def test_sin_permiso_no_hay_boton(self):
        tarjetas = self.tarjetas(permitidas=set())
        self.assertEqual(tarjetas['facebook']['insignia']['texto'], 'Sin permiso')
        self.assertIsNone(tarjetas['facebook']['accion'])
        self.assertEqual(tarjetas['whatsapp']['metodos'], [])

    def test_lista_con_e(self):
        self.assertEqual(bienvenida.en_lista(['Reels', 'Historias']), 'Reels e Historias')
        self.assertEqual(bienvenida.en_lista(['A', 'B', 'C']), 'A, B y C')


class PlantillasTest(SimpleTestCase):
    def pintar(self, nombre, **contexto):
        motor = Engine(dirs=[str(Path(settings.BASE_DIR) / 'templates')])
        return motor.get_template(f'seguridad/bienvenida/{nombre}').render(Context(contexto))

    def test_el_equipo_no_lleva_correos_de_otros(self):
        html = self.pintar('_equipo.html', roles=[{'clave': 'asesor', 'nombre': 'Agente', 'texto': 't'}],
                           maximo_invitaciones=10)
        self.assertIn('name="correo"', html)
        self.assertNotIn('@ejemplo.com', html)

    def test_la_guia_ofrece_volver_a_abrirla(self):
        guia = (Path(settings.BASE_DIR) / 'templates/seguridad/_guia_inicio.html').read_text(encoding='utf-8')
        self.assertIn('{% if url_bienvenida %}', guia)

    def test_sin_estilos_ni_comentarios_y_colores_por_variable(self):
        raiz = Path(settings.BASE_DIR)
        for ruta in sorted((raiz / 'templates/seguridad/bienvenida').glob('*.html')):
            texto = ruta.read_text(encoding='utf-8')
            self.assertNotIn('<style', texto, ruta.name)
            self.assertNotIn('{#', texto, ruta.name)
        css = (raiz / 'static/css/seguridad/bienvenida.css').read_text(encoding='utf-8')
        self.assertNotIn('/*', css)
        self.assertIn('color: var(--fc-marca-contraste, #1f2937);', css)
