"""Panel del perfil Administrador (`seguridad/panel_admin.py`, `templates/seguridad/panel_admin/`). Base en memoria, sin
red ni Redis real (`estado_compartido._conexion` va parcheado con un Redis falso):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_panel_admin
"""
import json
import os
import re
import tempfile
from datetime import timedelta
from decimal import Decimal
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase, override_settings  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402
from django.utils import timezone  # noqa: E402

from seguridad import panel_admin as pa  # noqa: E402
from seguridad import perfiles  # noqa: E402
from seguridad.puesta_en_marcha import calcular as CALCULAR_REAL  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARTES = ('templates/seguridad/panel_admin/inicio.html', 'templates/seguridad/panel_admin/_ahora.html',
          'templates/seguridad/panel_admin/_clientes.html', 'templates/seguridad/panel_admin/_accesos.html',
          'templates/seguridad/panel_admin/_salud.html', 'templates/seguridad/panel_admin/_ia.html',
          'templates/seguridad/panel_admin/_costos.html', 'templates/seguridad/panel_admin/_redes.html',
          'templates/seguridad/panel_admin/_sin_bloque.html')
SOLO_DEL_CLIENTE = ('Crear publicación', 'Primeros pasos', 'Te escribieron', 'Tus últimas publicaciones',
                    'La IA te propone')


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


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


class TextosTest(SimpleTestCase):
    def test_dinero_y_barras(self):
        self.assertEqual(pa.dinero(Decimal('1234.5')), 'US$ 1.234,50')
        self.assertEqual(pa.dinero(0), 'US$ 0,00')
        self.assertEqual(pa.dinero(Decimal('0.004')), 'US$ 0,004')
        self.assertEqual([pa.ancho(v, 10) for v in (0, 0.01, 5, 10, 20)], [0, 1, 10, 20, 20])
        self.assertEqual(pa.ancho(3, 0), 0)

    def test_nombres_sin_correos(self):
        self.assertEqual(pa._nombre_de({'id': 7, 'first_name': '', 'last_name': '', 'username': 'ana@correo.com'}, {}),
                         'Cliente 7')
        self.assertEqual(pa._nombre_de({'id': 7, 'first_name': 'Ana', 'last_name': 'Ruiz', 'username': 'x@y.com'}, {}),
                         'Ana Ruiz')
        self.assertEqual(pa._nombre_de({'id': 7, 'first_name': '', 'last_name': '', 'username': 'ana'}, {7: 'Café'}),
                         'Café')

    def test_frase_segun_lo_mas_urgente(self):
        self.assertIsNone(pa._frase([]))
        self.assertEqual(pa._frase([{'clave': 'cuentas', 'total': 1}]), ('1 cuenta de cliente', ' necesita reconectarse'))
        self.assertEqual(pa._frase([{'clave': 'fallidas', 'total': 3}]),
                         ('3 publicaciones', ' fallaron en las últimas 24 h'))

    def test_reglas_del_proyecto_en_plantillas_y_hoja(self):
        hoja = leer('static/css/seguridad/panel_admin.css')
        self.assertNotIn('/*', hoja)
        self.assertNotRegex(hoja, r'btn-outline|#00cdff')
        for ruta in PARTES:
            texto = leer(ruta)
            self.assertNotRegex(texto, r'\{#|<!--|<style|\{% static|style=', ruta)
            self.assertNotRegex(texto, r'btn-outline|\b(vos|tenés|podés|querés|conectá|creá|revisá)\b', ruta)
        inicio = leer('templates/seguridad/panel_admin/inicio.html')
        self.assertIn('/static/css/seguridad/panel_admin.css?v1.4', inicio)
        self.assertIn('/static/css/seguridad/panel_social.css?v1.6', inicio)
        for clase in re.findall(r'pa-ancho-\{\{ [a-z.]+ \}\}', ''.join(leer(r) for r in PARTES)):
            self.assertTrue(clase)
        for n in range(21):
            self.assertIn(f'.pa-ancho-{n} ', hoja)

    def test_el_panel_no_trae_lo_del_cliente(self):
        texto = ''.join(leer(r) for r in PARTES)
        for frase in SOLO_DEL_CLIENTE:
            self.assertNotIn(frase, texto)

    def test_los_datos_de_ejemplo_no_van_a_produccion(self):
        for ruta in PARTES + ('static/css/seguridad/panel_admin.css', 'seguridad/panel_admin.py'):
            self.assertNotRegex(leer(ruta), r'Café Aurora|Inmobiliaria Andes|ejemplo\.com', ruta)


class RespaldoTest(SimpleTestCase):
    def test_lee_el_ultimo_de_la_carpeta(self):
        with tempfile.TemporaryDirectory() as carpeta:
            for nombre in ('mensajeria_20261205_0230.dump', 'mensajeria_20261206_0230.dump', 'otro.dump'):
                with open(os.path.join(carpeta, nombre), 'wb') as archivo:
                    archivo.write(b'0' * 3000)
            reciente = os.path.join(carpeta, 'mensajeria_20261206_0230.dump')
            os.utime(reciente, (timezone.now().timestamp(), timezone.now().timestamp()))
            os.utime(os.path.join(carpeta, 'mensajeria_20261205_0230.dump'), (1, 1))
            datos = pa.respaldo(carpeta, os.path.join(carpeta, 'no-existe.log'))
        self.assertTrue(datos['leido'])
        self.assertEqual(datos['tamano'], '2,9 KB')
        self.assertTrue(pa._respaldo_reciente(datos, timezone.now()))

    def test_sin_permiso_en_la_carpeta_usa_el_registro(self):
        with tempfile.TemporaryDirectory() as carpeta:
            registro = os.path.join(carpeta, 'respaldo.log')
            with open(registro, 'w') as archivo:
                archivo.write('2026-12-06T02:30:10-05:00 respaldo listo: /x/mensajeria_20261206_0230.dump (60M); guardados: 1\n'
                              '2026-12-07T02:30:35-05:00 respaldo listo: /home/x/mensajeria_20261207_0230.dump (62M); '
                              'guardados: 2\n'
                              '2026-12-07T03:00:00-05:00 otra cosa\n')
            with mock.patch.object(pa, '_respaldo_de_carpeta', side_effect=PermissionError):
                datos = pa.respaldo(carpeta, registro)
        self.assertEqual((datos['leido'], datos['tamano']), (True, '62M'))
        self.assertEqual((datos['fecha'].day, datos['fecha'].hour, datos['fecha'].minute), (7, 2, 30))

    def test_si_no_se_puede_leer_nada_no_dice_que_falta(self):
        datos = pa.respaldo('/no/existe', '/no/existe.log')
        self.assertEqual(datos, {'leido': False, 'fecha': None, 'tamano': ''})
        cuadros = pa._cuadros(None, None, None, {'respaldo': datos, 'importaciones_error': 0},
                              lambda url: True, timezone.now())
        self.assertEqual(cuadros, [])

    def test_sin_respaldo_reciente_en_el_registro(self):
        cuadros = pa._cuadros(None, None, None, {'respaldo': {'leido': True, 'fecha': None, 'tamano': ''},
                                                 'importaciones_error': 0}, lambda url: True, timezone.now())
        self.assertEqual(cuadros[0]['nota'], 'No se encontró un respaldo reciente')

    def test_respaldo_viejo_pide_atencion(self):
        viejo = {'leido': True, 'fecha': timezone.now() - timedelta(hours=40), 'tamano': '60M'}
        cuadros = pa._cuadros(None, None, None, {'respaldo': viejo, 'importaciones_error': 0}, lambda url: True,
                              timezone.now())
        self.assertEqual([c['clave'] for c in cuadros], ['respaldo'])
        self.assertEqual(cuadros[0]['url'], pa.URL_RESPALDOS)


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        self.redis = RedisFalso()
        parche = mock.patch.object(estado_compartido, '_conexion', return_value=self.redis)
        parche.start()
        self.addCleanup(parche.stop)
        self.carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(self.carpeta.cleanup)
        for parche in (override_settings(MEDIA_ROOT=self.carpeta.name),
                       mock.patch.object(pa, 'REGISTRO_RESPALDOS', os.path.join(self.carpeta.name, 'no.log'))):
            parche.enable() if hasattr(parche, 'enable') else parche.start()
            self.addCleanup(parche.disable if hasattr(parche, 'disable') else parche.stop)
        self.marcha = mock.patch('seguridad.puesta_en_marcha.calcular', side_effect=self.marcha_lista)
        self.marcha.start()
        self.addCleanup(self.marcha.stop)
        claves_ia = mock.patch('crm.ia_disponible.funciones_sin_clave', return_value=[])
        claves_ia.start()
        self.addCleanup(claves_ia.stop)
        lista_ia = mock.patch('crm.claves_defecto.clientes_ia', return_value={'error': False, 'filas': [], 'por_aprobar': 0})
        lista_ia.start()
        self.addCleanup(lista_ia.stop)
        corte_ia = mock.patch('crm.claves_defecto.falta_corte', return_value=False)
        corte_ia.start()
        self.addCleanup(corte_ia.stop)
        sin_cuenta_ia = mock.patch('crm.ia_disponible.agentes_sin_cuenta_con_plataforma', return_value=[])
        sin_cuenta_ia.start()
        self.addCleanup(sin_cuenta_ia.stop)
        super().setUp()
        cache.clear()
        self.ahora = timezone.now()
        self.n = 0

    @staticmethod
    def marcha_lista(*_args, **_kwargs):
        """La Puesta en marcha con todo listo: la base en memoria no tiene credenciales de las apps."""
        from seguridad import puesta_en_marcha as pm
        filas = [pm._fila(d[0], d[1], d[2], d[3], [], '/seguridad/conexiones/') for d in pm.REDES]
        filas += [pm._fila(clave, clave, 'fa fa-robot', '', [], '') for clave in ('ia_general', 'ia_imagenes', 'precios')]
        return pm.resumen(filas)

    def usuario(self, nombre, superusuario=False, grupo=None, empresa='', persona=True, **campos):
        """Un usuario del panel; `persona`: con `PerfilPersona`, como los que lista Clientes de la plataforma."""
        from django.contrib.auth.models import Group
        from autenticacion.models import PerfilAdministrativo, PerfilPersona, Usuario
        from crm.models import PerfilNegocioIA
        campos.setdefault('is_staff', True)
        u = Usuario.objects.create(username=nombre, is_superuser=superusuario, bienvenida_vista=True, **campos)
        PerfilAdministrativo.objects.create(usuario=u)
        if persona and not superusuario:
            PerfilPersona.objects.create(usuario=u)
        if grupo:
            u.groups.add(Group.objects.get_or_create(name=grupo)[0])
        if empresa:
            PerfilNegocioIA.objects.create(usuario=u, nombre_empresa=empresa)
        return u

    def sesion(self, u, proveedor='instagram', estado='conectado', activo=True):
        from whatsapp.models import SesionWhatsApp
        self.n += 1
        return SesionWhatsApp.objects.create(nombre=f'{proveedor} {self.n}', numero=f'n{self.n}', session_id=f's{self.n}',
                                             proveedor=proveedor, usuario=u, estado=estado, activo=activo)

    def actividad(self, sesion, horas=1):
        """Una pieza publicada en la cuenta hace `horas`: actividad del cliente."""
        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        pieza = PublicacionProgramada.objects.create(titulo='Publicada', estado='publicada',
                                                     programada_para=self.ahora - timedelta(hours=horas))
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion, red='instagram', estado='publicada')

    def mensaje_recibido(self, sesion):
        from whatsapp.models import Contacto
        self.n += 1
        Contacto.objects.create(sesion=sesion, contacto_numero=f'c{self.n}', from_number=f'c{self.n}@s',
                                fecha_ultimo_mensaje=self.ahora)

    def fallida(self, sesion):
        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        pieza = PublicacionProgramada.objects.create(titulo='Pieza', estado='error',
                                                     programada_para=self.ahora - timedelta(hours=2))
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion, red='instagram', estado='error',
                                          ultimo_intento=self.ahora - timedelta(hours=2))

    def cliente_http(self, usuario, perfil):
        cliente = Client()
        cliente.force_login(usuario)
        sesion = cliente.session
        sesion[perfiles.CLAVE_SESION] = perfil
        sesion.save()
        return cliente

    def plantillas(self, respuesta):
        return [t.name for t in respuesta.templates]


class PanelPorPerfilTest(Base):
    def setUp(self):
        super().setUp()
        self.admin = self.usuario('jefe', superusuario=True, first_name='Jefa')
        self.ana = self.usuario('ana@cliente.com', empresa='Panadería Luna')
        self.beto = self.usuario('beto', empresa='Taller Beto', first_name='Beto')
        self.sesion(self.ana, 'instagram', 'desconectado')
        self.fallida(self.sesion(self.beto, 'instagram'))

    def test_el_administrador_ve_el_panel_de_la_plataforma(self):
        respuesta = self.cliente_http(self.admin, perfiles.ADMINISTRATIVO).get('/panel/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('seguridad/panel_admin/inicio.html', self.plantillas(respuesta))
        html = respuesta.content.decode()
        self.assertIn('Ahora en la plataforma', html)
        self.assertIn('Panadería Luna', html)
        self.assertIn('Taller Beto', html)
        self.assertIn('Entrar como', html)
        for frase in SOLO_DEL_CLIENTE:
            self.assertNotIn(frase, html)
        self.assertNotIn('ana@cliente.com', html)
        self.assertEqual(self.cliente_http(self.admin, perfiles.ADMINISTRATIVO).get('/').status_code, 200)

    def test_el_mismo_administrador_en_perfil_normal_ve_el_panel_social(self):
        respuesta = self.cliente_http(self.admin, perfiles.CLIENTE).get('/panel/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('seguridad/index.html', self.plantillas(respuesta))
        self.assertNotIn('seguridad/panel_admin/inicio.html', self.plantillas(respuesta))
        self.assertNotIn('panel_admin', respuesta.context)
        html = respuesta.content.decode()
        self.assertNotIn('Panadería Luna', html)
        self.assertNotIn('Taller Beto', html)

    def test_un_cliente_no_ve_cifras_de_otros_aunque_fuerce_el_perfil(self):
        with mock.patch.object(pa, 'panel') as panel:
            respuesta = self.cliente_http(self.beto, perfiles.ADMINISTRATIVO).get('/panel/')
        panel.assert_not_called()
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn('seguridad/panel_admin/inicio.html', self.plantillas(respuesta))
        html = respuesta.content.decode()
        self.assertNotIn('Panadería Luna', html)
        self.assertNotIn('Ahora en la plataforma', html)
        self.assertNotIn('panel_admin', respuesta.context)

    def test_al_cambiar_de_perfil_el_inicio_muestra_el_panel_que_corresponde(self):
        cliente = self.cliente_http(self.admin, perfiles.CLIENTE)
        with mock.patch('seguridad.view_perfil_activo.log'):
            respuesta = cliente.post('/seguridad/perfil-activo/', {'perfil': perfiles.ADMINISTRATIVO})
        self.assertEqual(respuesta['Location'], '/panel/')
        self.assertIn('seguridad/panel_admin/inicio.html', self.plantillas(cliente.get('/panel/')))
        with mock.patch('seguridad.view_perfil_activo.log'):
            cliente.post('/seguridad/perfil-activo/', {'perfil': perfiles.CLIENTE})
        self.assertIn('seguridad/index.html', self.plantillas(cliente.get('/panel/')))

    def test_grupo_administrador_sin_superusuario(self):
        from seguridad.models import GroupModulo, Modulo
        from django.contrib.auth.models import Group
        miembro = self.usuario('miembro', grupo=perfiles.GRUPO_ADMINISTRACION, first_name='Mia')
        grupo = Group.objects.get(name=perfiles.GRUPO_ADMINISTRACION)
        modulos = GroupModulo.objects.get_or_create(group=grupo)[0].modulos
        for url, nombre in ((pa.URL_RESUMEN, 'Resumen de la plataforma'), (pa.URL_CONEXIONES, 'Conexiones'),
                            (pa.URL_COSTOS, 'Costos por cliente')):
            modulos.add(Modulo.objects.create(url=url, nombre=nombre))
        respuesta = self.cliente_http(miembro, perfiles.ADMINISTRATIVO).get('/panel/')
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.context['panel_admin']
        self.assertEqual([a['url'] for a in datos['accesos']], [pa.URL_RESUMEN, pa.URL_COSTOS])
        html = respuesta.content.decode()
        self.assertNotIn('/seguridad/cambiar-sesion/', html)
        self.assertEqual(datos['redes']['url'], pa.URL_PUESTA_EN_MARCHA)
        self.assertEqual(datos['redes']['url_bodega'], '')
        self.assertIn(pa.URL_USUARIOS, html)
        self.assertEqual(datos['costos']['url'], pa.URL_COSTOS)
        self.assertFalse(datos['ver']['ia'])
        self.assertIsNone(datos['ia'])
        self.assertNotIn('Consumo de IA', html)

    def test_cada_bloque_solo_con_el_permiso_de_su_pantalla(self):
        from seguridad.models import GroupModulo, Modulo
        from django.contrib.auth.models import Group
        miembro = self.usuario('solo_resumen', grupo=perfiles.GRUPO_ADMINISTRACION, persona=False)
        grupo = Group.objects.get(name=perfiles.GRUPO_ADMINISTRACION)
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(
            Modulo.objects.create(url=pa.URL_RESUMEN, nombre='Resumen'))
        datos = pa.panel(miembro, ('/seguridad/resumen-plataforma/',))
        self.assertEqual({k for k, v in datos['ver'].items() if v}, {'clientes', 'redes', 'salud'})
        self.assertIsNone(datos['costos'])
        self.assertIsNone(datos['ia'])
        self.assertIsNotNone(datos['clientes'])
        sin_nada = pa.panel(miembro, ())
        self.assertIsNone(sin_nada['ahora'])
        self.assertEqual((sin_nada['clientes'], sin_nada['redes'], sin_nada['salud']), (None, None, None))

    def test_entrar_como_vuelve_al_panel_del_administrador(self):
        cliente = self.cliente_http(self.admin, perfiles.ADMINISTRATIVO)
        html = cliente.get('/panel/').content.decode()
        formulario = re.search(r'<form method="post" action="/seguridad/cambiar-sesion/"[^>]*>(.*?)</form>', html, re.S)
        campos = dict(re.findall(r'name="(pk|path)" value="([^"]*)"', formulario.group(1)))
        self.assertEqual(campos['path'], '/panel/')
        self.assertNotIn(perfiles.COOKIE, cliente.cookies)
        with mock.patch('seguridad.cambiar_sesion_view.log'):
            respuesta = cliente.post('/seguridad/cambiar-sesion/', campos)
            self.assertEqual(respuesta['Location'], '/panel/')
            self.assertEqual(cliente.session['url'], '/panel/')
            self.assertEqual(str(cliente.session['_auth_user_id']), campos['pk'])
            respuesta = cliente.get('/seguridad/regresar-sesion/')
        self.assertEqual(respuesta['Location'], '/panel/')
        self.assertEqual(str(cliente.session['_auth_user_id']), str(self.admin.pk))
        self.assertEqual(cliente.session[perfiles.CLAVE_SESION], perfiles.ADMINISTRATIVO)
        self.assertIn('seguridad/panel_admin/inicio.html', self.plantillas(cliente.get('/panel/')))

    def test_entrar_como_desde_el_perfil_normal_vuelve_en_normal(self):
        cliente = self.cliente_http(self.admin, perfiles.CLIENTE)
        with mock.patch('seguridad.cambiar_sesion_view.log'):
            cliente.post('/seguridad/cambiar-sesion/', {'pk': self.beto.pk, 'path': '/panel/'})
            self.assertEqual(cliente.session['perfil_anterior'], perfiles.CLIENTE)
            cliente.get('/seguridad/regresar-sesion/')
        self.assertEqual(cliente.session[perfiles.CLAVE_SESION], perfiles.CLIENTE)

    def test_sin_pantallas_administrativas_lo_dice(self):
        miembro = self.usuario('sin_pantallas', grupo=perfiles.GRUPO_ADMINISTRACION, persona=False)
        respuesta = self.cliente_http(miembro, perfiles.ADMINISTRATIVO).get('/panel/')
        self.assertContains(respuesta, 'Tu usuario no tiene pantallas administrativas asignadas')
        self.assertNotContains(respuesta, 'Ahora en la plataforma')

    def test_la_cifra_dice_lo_que_cuenta(self):
        html = self.cliente_http(self.admin, perfiles.ADMINISTRATIVO).get('/panel/').content.decode()
        self.assertIn('dueños de cuenta activos', html)
        self.assertIn('publicaron o usaron la IA en 7 días', html)
        self.assertIn('Ir a Clientes de la plataforma', html)

    def test_post_y_ajax_al_inicio_en_perfil_administrador(self):
        cliente = self.cliente_http(self.admin, perfiles.ADMINISTRATIVO)
        respuesta = cliente.post('/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn('seguridad/panel_admin/inicio.html', self.plantillas(respuesta))
        respuesta = cliente.get('/', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(cliente.session[perfiles.CLAVE_SESION], perfiles.ADMINISTRATIVO)

    def test_asesor_invitado_y_sin_staff_nunca_reciben_el_panel(self):
        from seguridad.invitaciones import GRUPO_INVITADOS
        from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
        asesor = self.usuario('asesor', grupo=GRUPO_INVITADOS)
        PerfilSesionWhatsApp.objects.create(sesion=SesionWhatsApp.objects.filter(usuario=self.beto).first(),
                                            usuario=asesor)
        sin_staff = self.usuario('publico', is_staff=False)
        with mock.patch.object(pa, 'panel') as panel:
            respuesta = self.cliente_http(asesor, perfiles.ADMINISTRATIVO).get('/panel/')
            self.assertEqual(respuesta.status_code, 200)
            self.assertNotIn('Panadería Luna', respuesta.content.decode())
            self.assertEqual(self.cliente_http(sin_staff, perfiles.ADMINISTRATIVO).get('/panel/').status_code, 403)
        panel.assert_not_called()

    def test_la_bienvenida_del_cliente_sigue_igual(self):
        from seguridad.bienvenida import URL_BIENVENIDA
        with mock.patch('seguridad.view_index.ir_a_bienvenida', return_value=True) as ir:
            respuesta = self.cliente_http(self.beto, perfiles.CLIENTE).get('/panel/')
            self.assertEqual((respuesta.status_code, respuesta['Location']), (302, URL_BIENVENIDA))
            ir.reset_mock()
            respuesta = self.cliente_http(self.admin, perfiles.ADMINISTRATIVO).get('/panel/')
        self.assertEqual(respuesta.status_code, 200)
        ir.assert_not_called()

    def test_si_falla_todo_el_panel_sale_el_minimo(self):
        with mock.patch.object(pa.ps, 'saludo', side_effect=RuntimeError('caída')), \
                self.assertLogs('seguridad.panel_admin', 'ERROR'):
            respuesta = self.cliente_http(self.admin, perfiles.ADMINISTRATIVO).get('/panel/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'No se pudo comprobar todo')
        self.assertNotContains(respuesta, 'Todo en orden')

    def test_sin_secretos_ni_correos(self):
        from crm.models import ApiKeyIA
        clave = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-secreto-de-prueba-123456',
                                        alias='Global')
        ApiKeyIA.objects.filter(pk=clave.pk).update(estado=False, msgerror='401 invalid api key sk-secreto')
        html = self.cliente_http(self.admin, perfiles.ADMINISTRATIVO).get('/panel/').content.decode()
        self.assertIn('Claves de IA con error', html)
        self.assertNotIn('sk-secreto', html)
        self.assertNotIn('invalid api key', html)
        self.assertNotIn('@cliente.com', html)


class DatosTest(Base):
    def setUp(self):
        super().setUp()
        self.admin = self.usuario('jefe', superusuario=True)

    def panel(self, usuario=None, rutas=None):
        return pa.panel(usuario or self.admin, rutas, ahora=self.ahora)

    def test_todo_en_orden(self):
        u = self.usuario('ok', empresa='Todo Bien')
        self.actividad(self.sesion(u))
        datos = self.panel()
        self.assertEqual(datos['ahora']['cuadros'], [])
        self.assertTrue(datos['ahora']['tranquilo'])
        self.assertFalse(datos['ahora']['incompleto'])
        self.assertEqual((datos['clientes']['total'], datos['clientes']['nuevos'], datos['clientes']['activos']), (1, 1, 1))
        self.assertEqual(datos['clientes']['atencion'], [])

    def test_lo_que_exige_accion_y_su_orden(self):
        from whatsapp.models import ImportacionHistorial, MetricaCuentaDia
        u = self.usuario('uno', empresa='Uno')
        self.sesion(u, 'baileys', 'error')
        vencida = self.sesion(u, 'instagram')
        MetricaCuentaDia.objects.create(sesion=vencida, fuente='organico', red='instagram', fecha=self.ahora.date(),
                                        estado='sin_conexion')
        self.fallida(vencida)
        ImportacionHistorial.objects.create(sesion=vencida, red='instagram', estado='error',
                                            terminada_en=self.ahora - timedelta(hours=1))
        propia = self.sesion(self.admin, 'baileys', 'desconectado')
        self.fallida(propia)
        datos = self.panel()
        cuadros = {c['clave']: c for c in datos['ahora']['cuadros']}
        self.assertEqual(list(cuadros)[:2], ['cuentas', 'fallidas'])
        self.assertEqual(cuadros['cuentas']['total'], 2)
        self.assertEqual(cuadros['cuentas']['nota'], '1 desconectada · 1 con acceso vencido')
        self.assertEqual(cuadros['fallidas']['total'], 1)
        self.assertEqual(cuadros['importaciones']['total'], 1)
        self.assertEqual(datos['ahora']['frase'], ('2 cuentas de clientes', ' necesitan reconectarse'))
        fila = datos['clientes']['atencion'][0]
        self.assertEqual([m['clave'] for m in fila['motivos']], ['caidas', 'vencidas', 'fallidas'])
        self.assertEqual(fila['entrar'], {'pk': u.pk, 'path': '/panel/'})

    def test_una_importacion_que_despues_salio_bien_no_cuenta(self):
        from whatsapp.models import ImportacionHistorial
        u = self.usuario('uno', empresa='Uno')
        cuenta = self.sesion(u)
        ImportacionHistorial.objects.create(sesion=cuenta, red='instagram', estado='error', terminada_en=self.ahora)
        ImportacionHistorial.objects.create(sesion=cuenta, red='instagram', estado='terminado', terminada_en=self.ahora)
        self.assertEqual(pa.datos_salud(self.ahora)['importaciones_error'], 0)

    def test_quien_es_cliente_y_su_actividad_real(self):
        from crm.models import ApiKeyIA, ConsumoTokenIA
        from seguridad.invitaciones import GRUPO_INVITADOS
        from whatsapp.models import PerfilSesionWhatsApp
        hace_60 = self.ahora - timedelta(days=60)
        duena = self.usuario('duena', empresa='Floristería', date_joined=hace_60, last_login=hace_60)
        cuenta = self.sesion(duena)
        asesor = self.usuario('asesor', grupo=GRUPO_INVITADOS)
        PerfilSesionWhatsApp.objects.create(sesion=cuenta, usuario=asesor)
        clave = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='x' * 20)
        ConsumoTokenIA.objects.create(apikey=clave, usuario=asesor, tokens_total=5, modelo='m')
        self.usuario('invitada_sin_cuentas', grupo=GRUPO_INVITADOS, date_joined=hace_60)
        self.usuario('otro_admin', grupo=perfiles.GRUPO_ADMINISTRACION)
        self.usuario('sin_perfil_de_cliente', persona=False, date_joined=hace_60)
        dormido = self.usuario('dormido', empresa='Dormido', date_joined=hace_60, last_login=self.ahora)
        self.mensaje_recibido(self.sesion(dormido))
        mensajes = self.usuario('mensajes', empresa='Con mensajes', date_joined=hace_60)
        self.actividad(self.sesion(mensajes), horas=24 * 10)
        datos = pa.datos_clientes(self.ahora)
        self.assertEqual(datos['total'], 3)
        self.assertEqual(datos['activos'], 1)
        self.assertEqual([(f['nombre'], [m['texto'] for m in f['motivos']]) for f in datos['atencion']],
                         [('Dormido', ['Sin publicar ni usar la IA en 14 días'])])
        with CaptureQueriesContext(connection) as consultas:
            actividad = pa._actividad(self.ahora)
        self.assertEqual(actividad.get(duena.pk).date(), self.ahora.date())
        self.assertNotIn(dormido.pk, actividad)
        sql = ' '.join(q['sql'] for q in consultas.captured_queries)
        self.assertNotIn('whatsapp_contacto', sql)
        self.assertNotIn('fecha_registro', sql)
        self.assertLessEqual(len(consultas), 4)

    def test_la_actividad_se_guarda_quince_minutos(self):
        self.actividad(self.sesion(self.usuario('uno', empresa='Uno')))
        with mock.patch.object(pa, '_actividad', wraps=pa._actividad) as actividad:
            pa.datos_clientes(self.ahora)
            cache.delete(pa.PREFIJO_CACHE + 'clientes')
            pa.datos_clientes(self.ahora)
        self.assertEqual(actividad.call_count, 1)
        self.assertEqual(pa.TTL_ACTIVIDAD, 900)

    def test_tope_de_ia_del_cliente_con_la_suma_de_topes_ia(self):
        from crm.models import ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA, TopeConsumoIA
        from crm.topes_ia import consumo_de_tope
        u = self.usuario('ia', empresa='Con IA', last_login=self.ahora)
        self.sesion(u)
        perfil = PerfilNegocioIA.objects.get(usuario=u)
        tope = TopeConsumoIA.objects.create(perfil=perfil, tope_tokens=1000, periodo='mes')
        clave = ApiKeyIA.objects.create(perfil=perfil, descripcion='x' * 20)
        ConsumoTokenIA.objects.create(apikey=clave, tokens_total=600, modelo='m')
        ConsumoTokenIA.objects.create(apikey=clave, perfil=perfil, tokens_total=300, modelo='m')
        self.assertEqual(consumo_de_tope(tope), 900)
        cache.clear()
        datos = self.panel()
        self.assertEqual(datos['clientes']['atencion'][0]['motivos'], [{'clave': 'tope',
                                                                        'texto': 'Usó el 90 % de su tope de IA del mes'}])
        self.assertEqual([c['clave'] for c in datos['ahora']['cuadros']], ['topes'])

    def test_costos_e_ia_del_mes(self):
        from crm.models import ApiKeyIA, ConsumoTokenIA
        from whatsapp.models import EnvioPlantillaMeta
        u = self.usuario('gasta', empresa='Gasta Mucho', last_login=self.ahora)
        cuenta = self.sesion(u, 'meta')
        for costo in ('2.50', '1.25'):
            EnvioPlantillaMeta.objects.create(sesion=cuenta, categoria='MARKETING', origen='campana', pais='EC',
                                              costo_estimado=Decimal(costo), plantilla_nombre='p')
        clave = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='x' * 20)
        ConsumoTokenIA.objects.create(apikey=clave, usuario=u, tokens_total=10, modelo='m', origen='contenido',
                                      costo_usd=Decimal('0.40'))
        datos = self.panel()
        self.assertEqual(datos['costos']['total_wa'], 'US$ 3,75')
        self.assertEqual(datos['costos']['top'][0]['nombre'], 'Gasta Mucho')
        self.assertEqual((datos['ia']['hoy'], datos['ia']['mes']), ('US$ 0,40', 'US$ 0,40'))
        self.assertEqual(datos['ia']['top'][0]['nombre'], 'Gasta Mucho')
        self.assertEqual(datos['ia']['funciones'][0]['nombre'], 'Contenido de un equipo de marca')

    def test_errores_del_proveedor_solo_de_claves_de_la_plataforma(self):
        from crm.models import ApiKeyIA
        caida = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='x' * 20, alias='Principal')
        ApiKeyIA.objects.filter(pk=caida.pk).update(estado=False, msgerror='401')
        ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='y' * 20, alias='Apagada a mano', estado=False)
        sin_cupo = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='z' * 20, alias='Sin cupo')
        self.redis.set(estado_compartido.PREFIJO + f'topes_ia:sin_cupo:{sin_cupo.pk}', json.dumps(True))
        datos = pa.datos_ia(self.ahora)
        self.assertEqual([e['nombre'] for e in datos['errores']], ['Principal', 'Sin cupo'])

    def test_si_falla_la_franja_o_los_topes_no_dice_todo_en_orden(self):
        u = self.usuario('ok', empresa='Todo Bien')
        self.actividad(self.sesion(u))
        with mock.patch.object(pa, '_cuadros', side_effect=RuntimeError('caída')), \
                self.assertLogs('seguridad.panel_admin', 'ERROR'):
            datos = self.panel()
        self.assertEqual((datos['ahora']['incompleto'], datos['ahora']['tranquilo']), (True, False))
        cache.clear()
        with mock.patch.object(pa, '_topes_de_clientes', side_effect=RuntimeError('caída')), \
                self.assertLogs('seguridad.panel_admin', 'ERROR'):
            datos = self.panel()
        self.assertEqual((datos['ahora']['incompleto'], datos['ahora']['tranquilo']), (True, False))

    def test_el_top_de_ia_no_lista_sistema_ni_administradores(self):
        from crm.models import ApiKeyIA, ConsumoTokenIA
        u = self.usuario('cliente_ia', empresa='Cliente IA')
        self.sesion(u)
        self.sesion(self.admin)
        clave = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='x' * 20)
        for usuario, costo in ((u, '0.10'), (self.admin, '5.00'), (None, '9.00')):
            ConsumoTokenIA.objects.create(apikey=clave, usuario=usuario, tokens_total=1, modelo='m',
                                          costo_usd=Decimal(costo))
        datos = self.panel()
        self.assertEqual([f['nombre'] for f in datos['ia']['top']], ['Cliente IA'])
        self.assertEqual(datos['ia']['mes'], 'US$ 14,10')

    def test_informe_sin_periodo_anterior(self):
        from whatsapp import costos_clientes as costos
        hoy = self.ahora.date()
        with CaptureQueriesContext(connection) as con:
            completo = costos.informe(hoy.replace(day=1), hoy)
        with CaptureQueriesContext(connection) as sin:
            corto = costos.informe(hoy.replace(day=1), hoy, anterior=False)
        self.assertLess(len(sin), len(con))
        self.assertEqual(completo['totales']['total'], corto['totales']['total'])
        self.assertIsNone(corto['totales']['tendencia'])

    def test_un_bloque_que_falla_no_se_recalcula_en_cada_peticion(self):
        with mock.patch.object(pa, 'datos_salud', side_effect=RuntimeError('caída')) as salud, \
                self.assertLogs('seguridad.panel_admin', 'ERROR'):
            self.panel()
            self.panel()
        self.assertEqual(salud.call_count, 1)
        self.assertTrue(self.panel()['ahora']['incompleto'])

    def test_mientras_otro_calcula_espera_su_resultado(self):
        llave = pa.PREFIJO_CACHE + 'prueba'
        cache.set(llave + ':calculando', 1, 30)
        funcion = mock.Mock(return_value={'calculado': True})

        def dormir(_segundos):
            cache.set(llave, {'de_otro': True}, 30)
        with mock.patch.object(pa, 'sleep', side_effect=dormir):
            self.assertEqual(pa._en_cache('prueba', 'prueba', funcion), {'de_otro': True})
        funcion.assert_not_called()

    def test_los_enlaces_de_las_redes_se_filtran_con_el_permiso_de_quien_mira(self):
        from seguridad import puesta_en_marcha as pm
        from seguridad.models import GroupModulo, Modulo
        from django.contrib.auth.models import Group

        def marcha(*_a, **_k):
            filas = [pm._fila(d[0], d[1], d[2], d[3], [pm._problema(pm.FALTA, 'Falta algo.', '/seguridad/conexiones/?red=x',
                                                                   pm.VER_PASOS)], '') for d in pm.REDES]
            return pm.resumen(filas)
        miembro = self.usuario('miembro', grupo=perfiles.GRUPO_ADMINISTRACION, persona=False)
        grupo = Group.objects.get(name=perfiles.GRUPO_ADMINISTRACION)
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(
            Modulo.objects.create(url=pa.URL_RESUMEN, nombre='Resumen'))
        with mock.patch('seguridad.puesta_en_marcha.calcular', side_effect=marcha):
            datos = pa.panel(miembro, ('/seguridad/resumen-plataforma/',), ahora=self.ahora)
        self.assertTrue(all(c['url'] == '' for r in datos['redes']['redes'] for c in r['capacidades']))

    def test_cuentas_sin_memoria_de_conversacion_hoy(self):
        """Lote 4 (2026-12-08): un corte de la memoria de conversación no avisa al dueño cada día; el panel lo muestra en
        el cuadro «N cuentas se quedaron hoy sin memoria de conversación»; con 0 no sale."""
        with mock.patch('crm.ia_disponible.cuentas_sin_memoria_hoy', return_value=3):
            datos = self.panel()
        cuadro = next(c for c in datos['ahora']['cuadros'] if c['clave'] == 'ia_sin_memoria')
        self.assertEqual((cuadro['total'], cuadro['titulo']), (3, '3 cuentas se quedaron hoy sin memoria de conversación'))
        self.assertEqual(pa._frase([cuadro]), ('3 cuentas', ' se quedaron hoy sin memoria de conversación'))
        cache.clear()
        self.assertNotIn('ia_sin_memoria', [c['clave'] for c in self.panel()['ahora']['cuadros']])

    def test_agentes_sin_cuenta_con_la_ia_de_la_plataforma(self):
        """Revisión 2026-12-08 (ronda 5): el cuadro «N agentes sin cuenta usan la IA de la plataforma» sale con el número
        de `ia_disponible.agentes_sin_cuenta_con_plataforma` y lleva a Parámetros y límites; con 0 no sale."""
        with mock.patch('crm.ia_disponible.agentes_sin_cuenta_con_plataforma', return_value=[4, 9]):
            datos = self.panel()
        cuadro = next(c for c in datos['ahora']['cuadros'] if c['clave'] == 'ia_sin_cuenta')
        self.assertEqual((cuadro['total'], cuadro['titulo'], cuadro['url']),
                         (2, '2 agentes sin cuenta usan la IA de la plataforma', pa.URL_LIMITES_IA))
        self.assertEqual(pa._frase([cuadro]), ('2 agentes sin cuenta', ' usan la IA de la plataforma'))
        cache.clear()
        self.assertNotIn('ia_sin_cuenta', [c['clave'] for c in self.panel()['ahora']['cuadros']])

    def test_fallos_de_la_ia_en_24_horas_sin_leer_el_detalle(self):
        from crm.models import ApiKeyIA
        from whatsapp.models import TrazaMensajeIA
        for horas in (1, 5, 30):
            traza = TrazaMensajeIA.objects.create(etapa='llm_error', nivel='error', detalle='401 sk-secreto')
            TrazaMensajeIA.objects.filter(pk=traza.pk).update(fecha=self.ahora - timedelta(hours=horas))
        TrazaMensajeIA.objects.create(etapa='llm_respondio')
        datos = self.panel()
        cuadro = next(c for c in datos['ahora']['cuadros'] if c['clave'] == 'ia_fallos')
        self.assertEqual((cuadro['total'], cuadro['url']), (2, pa.URL_TRAZAS_ERROR))
        self.assertEqual(datos['ia']['fallos'], 2)
        caida = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='x' * 20, alias='Principal')
        ApiKeyIA.objects.filter(pk=caida.pk).update(estado=False, msgerror='401')
        cache.clear()
        claves = [c['clave'] for c in self.panel()['ahora']['cuadros']]
        self.assertIn('ia_errores', claves)
        self.assertNotIn('ia_fallos', claves)

    def test_las_seis_redes_en_el_orden_de_la_lista_unica(self):
        from seguridad.redes import REDES
        u = self.usuario('redes', last_login=self.ahora)
        self.sesion(u, 'baileys')
        self.sesion(u, 'meta', 'error')
        self.sesion(u, 'messenger')
        with mock.patch('seguridad.puesta_en_marcha.calcular', CALCULAR_REAL):
            red = pa.datos_redes(None, True)
        orden = list(dict.fromkeys(entrada['red'] for entrada in REDES))
        self.assertEqual([r['clave'] for r in red['redes']], orden)
        por_clave = {r['clave']: r for r in red['redes']}
        self.assertEqual(por_clave['whatsapp']['cuentas'], {'total': 2, 'conectadas': 1, 'problemas': 1, 'pausadas': 0})
        self.assertEqual(por_clave['facebook']['cuentas']['conectadas'], 1)
        self.assertEqual({c['clave'] for c in por_clave['whatsapp']['capacidades']}, {'whatsapp_api', 'whatsapp_qr'})
        self.assertEqual({c['clave'] for c in red['otras']}, {'ia_general', 'ia_imagenes', 'precios'})
        self.assertIn(por_clave['tiktok']['modo'], ('Producción', 'Sandbox'))

    def test_un_bloque_que_falla_no_tumba_el_panel(self):
        with mock.patch.object(pa, 'datos_ia', side_effect=RuntimeError('caída')), \
                self.assertLogs('seguridad.panel_admin', 'ERROR'):
            datos = self.panel()
        self.assertTrue(datos['ahora']['incompleto'])
        self.assertIsNotNone(datos['clientes'])
        self.assertIsNotNone(datos['ia'])
        self.assertEqual(datos['ia']['funciones'], [])
        with mock.patch.object(pa, 'datos_clientes', side_effect=RuntimeError('caída')), \
                mock.patch.object(pa, 'datos_dinero', side_effect=RuntimeError('caída')), \
                self.assertLogs('seguridad.panel_admin', 'ERROR'):
            cache.clear()
            datos = self.panel()
        self.assertIsNone(datos['clientes'])
        self.assertIsNone(datos['costos'])
        cliente = self.cliente_http(self.admin, perfiles.ADMINISTRATIVO)
        with mock.patch.object(pa, 'datos_clientes', side_effect=RuntimeError('caída')), \
                self.assertLogs('seguridad.panel_admin', 'ERROR'):
            cache.clear()
            respuesta = cliente.get('/panel/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'No se pudo leer este bloque ahora')

    def test_consultas_acotadas_y_cache(self):
        def contar():
            cache.clear()
            with CaptureQueriesContext(connection) as frio:
                self.panel()
            with CaptureQueriesContext(connection) as caliente:
                self.panel()
            return len(frio), len(caliente)
        for i in range(3):
            u = self.usuario(f'c{i}', empresa=f'Cliente {i}')
            self.fallida(self.sesion(u, 'instagram', 'desconectado'))
        pocos = contar()
        for i in range(3, 9):
            u = self.usuario(f'c{i}', empresa=f'Cliente {i}')
            self.fallida(self.sesion(u, 'instagram', 'desconectado'))
            self.sesion(u, 'baileys')
        muchos = contar()
        self.assertEqual(pocos, muchos)
        self.assertLessEqual(muchos[1], 7)
