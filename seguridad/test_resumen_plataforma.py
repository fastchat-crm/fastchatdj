"""Pruebas del Resumen de la plataforma (seguridad/resumen_plataforma.py y seguridad/view_resumen_plataforma.py).

Usan la base SQLite en memoria de `fastchatdj.ajustes_prueba_memoria`; nunca tocan la base ni el Redis reales.
"""
import os
from datetime import datetime, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.auth.models import Group  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.db import connection  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from seguridad import etapas, perfiles, resumen_plataforma as rp  # noqa: E402
from seguridad import view_resumen_plataforma as vista  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp.models import Contacto, ConversacionWhatsApp, MensajeWhatsApp, SesionWhatsApp  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


RUTA = '/seguridad/resumen-plataforma/'
SECRETO = 'TEXTO-PRIVADO-DEL-CLIENTE-7741'
PARCIALES = ('_resumen', '_usuarios', '_cuentas', '_redes')


def usuario(nombre, **extra):
    return Usuario.objects.create(username=nombre, first_name=nombre.title(), email=f'{nombre}@ejemplo.com', **extra)


class BaseResumen(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ahora = datetime.now()
        cls.admin_grupo = Group.objects.create(name=perfiles.GRUPO_ADMINISTRACION)
        cls.super = usuario('jefe', is_superuser=True, is_staff=True, last_login=cls.ahora - timedelta(days=1))
        cls.gerente = usuario('gerente', is_staff=True, last_login=cls.ahora - timedelta(days=30))
        cls.gerente.groups.add(cls.admin_grupo)
        cls.ana = usuario('ana', is_staff=True, last_login=cls.ahora - timedelta(days=2))
        cls.beto = usuario('beto', is_staff=True)
        cls.s_wa = cls.sesion(cls.ana, 'baileys', 'conectado', True, 'Ventas')
        cls.s_meta = cls.sesion(cls.ana, 'meta', 'conectado', False, 'Pausada Meta')
        cls.s_ig = cls.sesion(cls.beto, 'instagram', 'error', True, 'Insta')
        cls.s_fb = cls.sesion(cls.beto, 'messenger', 'pendiente', True, 'Face')
        cls.conv = cls.conversacion(cls.s_wa)
        cls.mensaje(cls.conv, cls.ahora - timedelta(hours=2), SECRETO)
        cls.mensaje(cls.conv, cls.ahora - timedelta(days=3), 'hola')
        cls.mensaje(cls.conv, cls.ahora - timedelta(days=20), 'otro', estado_envio='fallido')
        cls.mensaje(cls.conv, cls.ahora - timedelta(days=60), 'viejo')
        cls.mensaje(cls.conversacion(cls.s_ig), cls.ahora - timedelta(hours=1), 'ig')

    @staticmethod
    def sesion(dueno, proveedor, estado, activo, nombre):
        return SesionWhatsApp.objects.create(usuario=dueno, proveedor=proveedor, estado=estado, activo=activo,
                                             nombre=nombre, session_id=f'{nombre}-{proveedor}')

    @staticmethod
    def conversacion(sesion):
        contacto = Contacto.objects.create(sesion=sesion, contacto_numero=f'593{sesion.pk:08d}',
                                           fecha_ultimo_mensaje=datetime.now())
        return ConversacionWhatsApp.objects.create(contacto=contacto)

    @staticmethod
    def mensaje(conversacion, fecha, texto, estado_envio=''):
        return MensajeWhatsApp.objects.create(conversacion=conversacion, remitente='x', mensaje=texto, fecha=fecha,
                                              estado_envio=estado_envio)


class ConteosTest(BaseResumen):
    def setUp(self):
        self.contexto = rp.resumen(self.ahora)

    def test_estado_de_cuenta_pausada_no_es_conectada(self):
        self.assertEqual(rp.estado_de_cuenta('conectado', False), 'pausada')
        self.assertEqual(rp.estado_de_cuenta('error', False), 'pausada')
        self.assertEqual(rp.estado_de_cuenta('conectado', True), 'conectada')
        for estado in rp.ESTADOS_CAIDA:
            self.assertEqual(rp.estado_de_cuenta(estado, True), 'caida')

    def test_cuentas_por_estado(self):
        totales = self.contexto['cuentas_totales']
        self.assertEqual((totales['total'], totales['conectada'], totales['pausada'], totales['caida']), (4, 1, 1, 2))

    def test_cuentas_por_red_agrupan_baileys_y_meta_en_whatsapp(self):
        redes = {fila['clave']: fila for fila in self.contexto['por_red']}
        self.assertEqual([redes['whatsapp'][k] for k in ('cuentas', 'conectada', 'pausada', 'caida')], [2, 1, 1, 0])
        self.assertEqual(redes['instagram']['caida'], 1)
        self.assertEqual(redes['facebook']['caida'], 1)
        self.assertEqual(redes['whatsapp']['mensajes_30d'], 3)
        self.assertEqual(redes['tiktok']['cuentas'], 0)

    def test_usuarios(self):
        usuarios = self.contexto['usuarios']
        self.assertEqual(usuarios['administrativos'], 2)
        self.assertEqual(usuarios['clientes'], 2)
        self.assertEqual(usuarios['administrativos_7d'], 1)
        self.assertEqual(usuarios['clientes_7d'], 1)

    def test_mensajes_y_conversaciones(self):
        datos = self.contexto['datos']
        self.assertEqual((datos['mensajes_24h'], datos['mensajes_7d'], datos['mensajes_30d']), (2, 3, 4))
        self.assertEqual(datos['mensajes_fallidos_24h'], 0)
        self.assertEqual(datos['conversaciones_abiertas'], 2)
        self.assertEqual(self.contexto['contactos'], 2)

    def test_por_usuario_y_por_cuenta(self):
        filas = {fila['usuario']: fila for fila in self.contexto['por_usuario']}
        self.assertEqual((filas['ana']['cuentas'], filas['ana']['mensajes_30d'], filas['ana']['perfil']),
                         (2, 3, perfiles.CLIENTE))
        self.assertEqual(filas['beto']['mensajes_30d'], 1)
        cuentas = {fila['nombre']: fila for fila in self.contexto['cuentas']}
        self.assertEqual(cuentas['Pausada Meta']['estado'], 'pausada')
        self.assertEqual(cuentas['Ventas']['dueno'], 'Ana')
        self.assertIsNotNone(cuentas['Ventas']['ultima_actividad'])

    def test_errores_incluyen_cuentas_caidas(self):
        self.assertEqual(self.contexto['errores']['cuentas_caidas'], 2)

    def test_limite_de_filas_avisa_cuantas_quedan_fuera(self):
        with mock.patch.object(rp, 'LIMITE_FILAS', 1):
            contexto = rp.resumen(self.ahora)
        self.assertEqual(len(contexto['cuentas']), 1)
        self.assertEqual(contexto['cuentas_mas'], 3)
        self.assertEqual(contexto['usuarios_mas'], 1)

    def test_sin_consulta_por_fila(self):
        with CaptureQueriesContext(connection) as consultas:
            rp.resumen(self.ahora)
        self.assertLess(len(consultas), 20)


class SinContenidoTest(BaseResumen):
    def test_ninguna_consulta_trae_el_texto_de_los_mensajes(self):
        with CaptureQueriesContext(connection) as consultas:
            rp.resumen(self.ahora)
        for consulta in consultas:
            self.assertNotIn('."mensaje"', consulta['sql'])
            self.assertNotIn('."texto"', consulta['sql'])
            self.assertNotIn('body_preview', consulta['sql'])

    def test_el_html_no_muestra_texto_de_mensajes(self):
        contexto = rp.resumen(self.ahora)
        contexto.update(puede_suplantar=True, ruta=RUTA, activa='resumen')
        for parcial in PARCIALES:
            html = render_to_string(f'seguridad/resumen_plataforma/{parcial}.html', contexto)
            self.assertNotIn(SECRETO, html, parcial)
            self.assertNotIn('hola', html.lower().replace('holaaa', ''), parcial)


class EntrarComoTest(BaseResumen):
    def _html(self, puede):
        contexto = rp.resumen(self.ahora)
        contexto.update(puede_suplantar=puede, ruta=RUTA)
        return render_to_string('seguridad/resumen_plataforma/_usuarios.html', contexto)

    def test_superusuario_ve_entrar_como_con_la_vista_de_suplantacion(self):
        html = self._html(True)
        self.assertIn('Entrar como', html)
        self.assertIn('<form method="post" action="/seguridad/cambiar-sesion/"', html)
        self.assertIn(f'name="pk" value="{self.ana.pk}"', html)
        self.assertNotIn('cambiar-sesion/?', html)

    def test_administrativo_no_superusuario_no_lo_ve(self):
        self.assertNotIn('Entrar como', self._html(False))

    def test_la_vista_decide_por_is_superuser(self):
        modulo = Modulo.objects.create(url=RUTA, nombre='Resumen de la plataforma')
        GroupModulo.objects.get_or_create(group=self.admin_grupo)[0].modulos.add(modulo)
        for usuario_, esperado in ((self.super, True), (self.gerente, False)):
            peticion = RequestFactory().get(RUTA)
            peticion.user, peticion.session = usuario_, {perfiles.CLAVE_SESION: perfiles.ADMINISTRATIVO}
            peticion._messages = mock.MagicMock()
            with mock.patch.object(vista, 'addData'), mock.patch.object(vista, 'render', return_value=HttpResponse('ok')) as pintar, \
                    mock.patch.object(perfiles, '_pantalla_cambio_de_perfil', return_value=HttpResponse('cambio')):
                vista.resumen_plataforma_view(peticion)
            self.assertEqual(pintar.call_args[0][2]['puede_suplantar'], esperado)


class AccesoTest(BaseResumen):
    def setUp(self):
        cache.clear()

    def _abrir(self, usuario_, perfil):
        peticion = RequestFactory().get(RUTA)
        peticion.user, peticion.session, peticion._messages = usuario_, {perfiles.CLAVE_SESION: perfil}, mock.MagicMock()
        with mock.patch.object(vista, 'addData'), mock.patch.object(vista, 'render', return_value=HttpResponse('ok')) as pintar, \
                    mock.patch.object(perfiles, '_pantalla_cambio_de_perfil', return_value=HttpResponse('cambio')):
            respuesta = vista.resumen_plataforma_view(peticion)
        return respuesta, pintar

    def test_la_ruta_es_solo_administrativa(self):
        self.assertTrue(perfiles.es_ruta_administrativa(RUTA))
        self.assertIn(RUTA, perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS)

    def test_perfil_normal_no_abre_la_pantalla(self):
        respuesta, pintar = self._abrir(self.ana, perfiles.CLIENTE)
        pintar.assert_not_called()
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], perfiles.INICIO)

    def test_administrador_en_perfil_normal_tampoco(self):
        _respuesta, pintar = self._abrir(self.super, perfiles.CLIENTE)
        pintar.assert_not_called()

    def test_administrador_en_perfil_administrativo_la_abre(self):
        _respuesta, pintar = self._abrir(self.super, perfiles.ADMINISTRATIVO)
        pintar.assert_called_once()
        self.assertEqual(pintar.call_args[0][1], 'seguridad/resumen_plataforma/panel.html')


class MenuTest(TestCase):
    def test_resumen_es_la_primera_seccion_del_administrador(self):
        from seguridad.management.commands.seed_modulos import SECCIONES, seccion_de_semilla
        admin = [s for s in SECCIONES if s.get('perfil') == perfiles.ADMINISTRATIVO]
        self.assertEqual(admin[0]['nombre'], 'Resumen')
        self.assertEqual(seccion_de_semilla(RUTA)['nombre'], 'Resumen')
        self.assertEqual(seccion_de_semilla('/seguridad/conexiones/'), admin[2])

    def test_el_script_del_menu_es_solo_vista_previa_sin_aplicar(self):
        import importlib.util
        ruta = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts',
                            'agregar_menu_resumen_plataforma.py')
        especificacion = importlib.util.spec_from_file_location('agregar_menu_resumen', ruta)
        modulo = importlib.util.module_from_spec(especificacion)
        especificacion.loader.exec_module(modulo)
        self.assertEqual(modulo.URL, RUTA)
        with mock.patch.object(modulo, 'preparar_django'), mock.patch.object(modulo, 'aplicar') as aplicar, \
                mock.patch.object(modulo, 'plan', return_value={'modulo': None, 'seccion': None, 'grupo': None}), \
                mock.patch('sys.argv', ['x']):
            modulo.main()
        aplicar.assert_not_called()
