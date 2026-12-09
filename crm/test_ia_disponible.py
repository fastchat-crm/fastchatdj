"""Pruebas de la IA de la plataforma encendida por defecto (crm/ia_disponible.py, crm/claves_defecto.py): causa y mensaje
por función, cliente y administrador, tope mensual por defecto, caché corta, la lista por cliente, el aviso del panel del
Administrador y la opción de video del Planificador. Base SQLite en memoria; claves falsas; nunca un proveedor real."""
import json
import os
from datetime import date, datetime
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import claves_defecto, ia_disponible, topes_ia, view_centro_ia_claves as vista  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA, TopeConsumoIA  # noqa: E402
from seguridad.models import ParametroSistema  # noqa: E402

_entorno = {}
AHORA = datetime(2026, 11, 18, 15, 0, 0)
SECRETO = 'sk-PRUEBA-FALSA-DISPONIBLE-0000-abcd'


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def crear_usuario(nombre, **extra):
    return Usuario.objects.create(username=nombre, first_name=nombre.title(), email=f'{nombre}@ejemplo.com', **extra)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('jefe_id', is_superuser=True, is_staff=True)
        cls.comun = crear_usuario('comun_id', is_staff=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.comun, nombre_empresa='Cliente Uno')

    def setUp(self):
        cache.clear()
        claves_defecto.fijar_corte()

    def global_(self, alias, modelo='deepseek-v4.1-flash', proveedor=7, **extra):
        return ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=f'{SECRETO}-{alias}', alias=alias,
                                       proveedor=proveedor, modelo=modelo, **extra)

    def elegir(self, funcion, clave):
        claves_defecto.guardar(funcion, str(clave.pk) if clave is not None else '')
        cache.clear()

    def consumo(self, clave, tokens, perfil=None, agente=None):
        c = ConsumoTokenIA.objects.create(apikey=clave, perfil=perfil, agente=agente, tokens_total=tokens)
        ConsumoTokenIA.objects.filter(pk=c.pk).update(fecha=AHORA)

    def estado(self, funcion='general', perfil=None):
        with mock.patch.object(topes_ia, 'datetime') as reloj:
            reloj.now.return_value = AHORA
            return ia_disponible.estado((perfil or self.perfil).pk, funcion, fresco=True)


class MensajesTest(TestCase):
    def test_cada_causa_tiene_su_texto_para_el_cliente_y_para_el_administrador(self):
        E = ia_disponible.Estado
        casos = {
            E(ia_disponible.SIN_CLAVE, 'video'): ('La plataforma todavía no tiene una clave de IA para video. Avisa al '
                                                  'administrador de la plataforma.',
                                                  'La plataforma todavía no tiene una clave de IA para video. Configúrala '
                                                  'en IA · Configuración › Claves y proveedores.'),
            E(ia_disponible.SIN_CLAVE, 'imagenes'): ('La plataforma todavía no tiene una clave de IA para imágenes. Avisa '
                                                     'al administrador de la plataforma.', None),
            E(ia_disponible.SIN_CLAVE, 'general'): ('La plataforma todavía no tiene una clave de IA para uso general. '
                                                    'Avisa al administrador de la plataforma.', None),
            E(ia_disponible.APAGADA, 'general'): ('El administrador desactivó la IA de la plataforma para esta cuenta.',
                                                  ia_disponible.TEXTO_APAGADA_ADMIN),
            E(ia_disponible.SIN_CUPO, 'imagenes'): ('La IA de la plataforma para imágenes se quedó sin saldo por ahora. '
                                                    'Avisa al administrador de la plataforma.', None),
            E(ia_disponible.CLAVE_NO_SIRVE, 'video', 'El modelo de esta clave no genera video en la plataforma.'): (
                'La IA de la plataforma para video no está disponible ahora. Avisa al administrador de la plataforma '
                'para que la revise.',
                'La IA de la plataforma para video no está disponible ahora. El modelo de esta clave no genera video en '
                'la plataforma. Revísala en IA · Configuración › Claves y proveedores.'),
            E(ia_disponible.TOPE_CLIENTE, 'general', 'mes', date(2027, 1, 1), 'por_defecto'): (
                'Tu cuenta llegó a su límite de uso de IA de este mes. Se reinicia el 1 de enero. Si necesitas más, '
                'avisa al administrador de la plataforma.',
                'Esta cuenta llegó a su tope por defecto de IA de este mes. Se reinicia el 1 de enero. Cámbialo en IA · '
                'Configuración › Parámetros y límites.'),
            E(ia_disponible.LECTURA, 'general'): (ia_disponible.TEXTO_LECTURA, ia_disponible.TEXTO_LECTURA),
        }
        with mock.patch.object(ia_disponible, 'date', wraps=date) as dia:
            dia.today.return_value = date(2026, 12, 7)
            for estado, (cliente, admin) in casos.items():
                with self.subTest(causa=estado.causa, funcion=estado.funcion):
                    self.assertEqual(ia_disponible.texto(estado), cliente)
                    if admin:
                        self.assertEqual(ia_disponible.texto(estado, admin=True), admin)
                    texto_admin = ia_disponible.texto(estado, admin=True)
                    self.assertNotIn('Avisa al administrador', texto_admin)
                    for texto in (cliente, texto_admin):
                        self.assertNotIn('Pide a tu administrador', texto)
                        self.assertNotIn('activar la IA', texto)
        self.assertEqual(ia_disponible.aviso(E(ia_disponible.SIN_CLAVE, 'video'))['enlace'], '')
        self.assertEqual(ia_disponible.aviso(E(ia_disponible.SIN_CLAVE, 'video'), admin=True)['enlace'],
                         '/crm/centro-ia/claves/')
        self.assertEqual(ia_disponible.texto(E('', 'general')), '')

    def test_el_tope_propio_diario_se_reinicia_manana(self):
        estado = ia_disponible.estado_de_corte(topes_ia.ResultadoTopes(
            True, 'tope_cliente', 'Se superó el tope de tokens por día de el cliente "X".', 'x', 60), ahora=AHORA)
        self.assertEqual((estado.causa, estado.detalle, estado.reinicio, estado.origen),
                         (ia_disponible.TOPE_CLIENTE, 'dia', date(2026, 11, 19), 'propio'))
        self.assertIn('de este día', ia_disponible.texto(estado))
        plataforma = ia_disponible.estado_de_corte(topes_ia.ResultadoTopes(True, 'tope_mensual', 'x', 'x', 60))
        self.assertEqual(ia_disponible.texto(plataforma), 'La IA de la plataforma llegó a su límite de uso de este mes. '
                                                          'Avisa al administrador de la plataforma.')


class EstadoTest(Base):
    def test_sin_fila_esta_encendida_y_cada_funcion_pide_su_clave(self):
        general = self.global_('general')
        self.elegir('general', general)
        ok = self.estado('general')
        self.assertTrue(ok.ok)
        self.assertEqual(ok.clave, general)
        self.assertEqual(self.estado('imagenes').causa, ia_disponible.SIN_CLAVE)
        self.assertEqual(self.estado('video').causa, ia_disponible.SIN_CLAVE)
        hailuo = self.global_('hailuo', modelo='MiniMax-Hailuo', proveedor=9)
        self.elegir('video', hailuo)
        estado = self.estado('video')
        self.assertEqual((estado.causa, estado.detalle),
                         (ia_disponible.CLAVE_NO_SIRVE, 'El modelo de esta clave no genera video en la plataforma.'))
        self.elegir('video', self.global_('h3', modelo='MiniMax-H3', proveedor=9))
        self.assertTrue(self.estado('video').ok)
        imagen = self.global_('imagen', modelo='image-01', proveedor=9)
        self.elegir('imagenes', imagen)
        self.assertTrue(self.estado('imagenes').ok)
        ApiKeyIA.objects.filter(pk=imagen.pk).update(estado=False)
        estado = self.estado('imagenes')
        self.assertEqual((estado.causa, estado.detalle), (ia_disponible.CLAVE_NO_SIRVE, 'La clave está desactivada.'))

    def test_apagada_por_el_administrador_corta_todas_las_funciones(self):
        self.elegir('general', self.global_('general'))
        self.elegir('imagenes', self.global_('imagen', modelo='image-01', proveedor=9))
        claves_defecto.guardar('cliente', 'apagada', self.perfil.pk)
        for funcion in claves_defecto.FUNCIONES:
            self.assertEqual(self.estado(funcion).causa, ia_disponible.APAGADA, funcion)
        claves_defecto.guardar('cliente', 'texto', self.perfil.pk)
        self.assertTrue(self.estado('general').ok)

    def test_cliente_no_valido_y_error_de_lectura_fallan_cerrado(self):
        self.elegir('general', self.global_('general'))
        self.assertEqual(ia_disponible.estado(None, 'general', fresco=True).causa, ia_disponible.SIN_CUENTA)
        self.assertEqual(ia_disponible.estado(10 ** 9, 'general', fresco=True).causa, ia_disponible.SIN_CUENTA)
        Usuario.objects.filter(pk=self.comun.pk).update(is_active=False)
        cache.clear()
        self.assertEqual(self.estado().causa, ia_disponible.SIN_CUENTA)
        Usuario.objects.filter(pk=self.comun.pk).update(is_active=True)
        cache.clear()
        with mock.patch.object(claves_defecto, '_parametro', side_effect=RuntimeError('base caída')), \
                self.assertLogs('crm.ia_disponible', 'ERROR'):
            self.assertEqual(self.estado().causa, ia_disponible.LECTURA)
        with mock.patch.object(claves_defecto, 'tope_mensual', side_effect=RuntimeError('base caída')), \
                self.assertLogs('crm.ia_disponible', 'ERROR'):
            self.assertEqual(self.estado().causa, ia_disponible.LECTURA)

    def test_sin_saldo_y_tope_de_la_clave(self):
        general = self.global_('general', tope_tokens=100)
        self.elegir('general', general)
        with mock.patch.object(topes_ia, 'sin_cupo', return_value=True):
            self.assertEqual(self.estado().causa, ia_disponible.SIN_CUPO)
        self.consumo(general, 500)
        self.assertEqual(self.estado().causa, ia_disponible.TOPE_CLAVE)

    def test_tope_por_defecto_cuenta_solo_las_claves_de_la_plataforma_y_el_propio_manda(self):
        general = self.global_('general')
        self.elegir('general', general)
        claves_defecto.guardar('tope', '1000')
        propia = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-propia', alias='propia', proveedor=3)
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Asistente')
        self.consumo(propia, 50_000, perfil=self.perfil)
        self.consumo(general, 600, perfil=self.perfil)
        self.assertTrue(self.estado().ok)
        self.consumo(general, 500, agente=agente)
        cache.clear()
        estado = self.estado()
        self.assertEqual((estado.causa, estado.origen, estado.reinicio),
                         (ia_disponible.TOPE_CLIENTE, 'por_defecto', date(2026, 12, 1)))
        tope = TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=10 ** 9, periodo='mes')
        cache.clear()
        self.assertTrue(self.estado().ok)
        TopeConsumoIA.objects.filter(pk=tope.pk).update(tope_tokens=100)
        cache.clear()
        estado = self.estado()
        self.assertEqual((estado.causa, estado.origen), (ia_disponible.TOPE_CLIENTE, 'propio'))
        TopeConsumoIA.objects.filter(pk=tope.pk).update(status=False)
        claves_defecto.guardar('tope', '0')
        cache.clear()
        self.assertTrue(self.estado().ok)

    def test_la_cache_corta_evita_consultas_y_se_renueva_al_guardar(self):
        self.elegir('general', self.global_('general'))
        primero = ia_disponible.estado(self.perfil.pk, 'general')
        self.assertTrue(primero.ok)
        self.assertIsNone(primero.clave)
        with CaptureQueriesContext(connection) as consultas:
            self.assertTrue(ia_disponible.estado(self.perfil.pk, 'general').ok)
        self.assertEqual(len(consultas), 0)
        claves_defecto.guardar('cliente', 'apagada', self.perfil.pk)
        self.assertEqual(ia_disponible.estado(self.perfil.pk, 'general').causa, ia_disponible.APAGADA)

    def test_es_admin_tambien_cuando_entro_como_el_cliente(self):
        peticion = RequestFactory().get('/')
        peticion.session = {}
        self.assertTrue(ia_disponible.es_admin(self.admin, peticion))
        self.assertFalse(ia_disponible.es_admin(self.comun, peticion))
        peticion.session = {'user_anterior': self.admin.pk}
        self.assertTrue(ia_disponible.es_admin(self.comun, peticion))
        peticion.session = {'user_anterior': self.comun.pk}
        self.assertFalse(ia_disponible.es_admin(self.comun, peticion))


class AdministradorTest(Base):
    def llamar(self, funcion, datos, sesion):
        peticion = RequestFactory().post('/crm/centro-ia/parametros/', datos)
        peticion._dont_enforce_csrf_checks = True
        peticion.user, peticion.session, peticion._messages = self.admin, sesion, mock.MagicMock()
        return json.loads(funcion(peticion).content)

    def test_el_tope_por_defecto_se_simula_y_se_confirma(self):
        general = self.global_('general')
        self.elegir('general', general)
        otro = PerfilNegocioIA.objects.create(usuario=crear_usuario('otro_id'), nombre_empresa='Cliente Dos')
        TopeConsumoIA.objects.create(perfil=otro, tope_tokens=5000, periodo='mes')
        self.consumo(general, 1500, perfil=self.perfil)
        sesion = {}
        with mock.patch.object(topes_ia, 'datetime') as reloj:
            reloj.now.return_value = AHORA
            r = self.llamar(vista.simular_clave_defecto, {'cambio': 'tope', 'valor': '1.000'}, sesion)
        self.assertFalse(r['error'], r)
        self.assertEqual(r['titulo'], 'Tope mensual por defecto: 1.000 tokens')
        self.assertRegex(r['html'], r'Clientes con el tope por defecto</th><td><strong>1</strong>')
        self.assertRegex(r['html'], r'Hoy <strong>0</strong> · con el cambio <strong>1</strong>')
        self.assertRegex(r['html'], r'Clientes con tope propio</th><td><strong>1</strong>')
        self.assertEqual(claves_defecto.tope_por_defecto(), claves_defecto.TOPE_SUGERIDO)
        with mock.patch.object(vista, 'log') as auditoria:
            confirmado = self.llamar(vista.confirmar_clave_defecto, {'huella': r['huella']}, sesion)
        self.assertFalse(confirmado['error'], confirmado)
        self.assertEqual(claves_defecto.tope_por_defecto(), 1000)
        self.assertIn('de 2.000.000 tokens a 1.000 tokens', auditoria.call_args[0][0])
        fila = ParametroSistema.objects.get(clave=claves_defecto.PARAMETRO_TOPE)
        self.assertEqual((fila.editable, fila.tipo, fila.valor), (False, 'entero', '1000'))

    def test_la_lista_por_cliente_y_los_conteos(self):
        general = self.global_('general')
        self.elegir('general', general)
        dos = PerfilNegocioIA.objects.create(usuario=crear_usuario('dos_id'), nombre_empresa='Dos')
        tres = PerfilNegocioIA.objects.create(usuario=crear_usuario('tres_id'), nombre_empresa='Tres')
        claves_defecto.guardar('cliente', 'apagada', dos.pk)
        claves_defecto.guardar('cliente', 'texto', tres.pk)
        TopeConsumoIA.objects.create(perfil=tres, tope_tokens=9000, periodo='mes')
        self.consumo(general, 700, perfil=self.perfil)
        with mock.patch.object(topes_ia, 'datetime') as reloj, CaptureQueriesContext(connection) as consultas:
            reloj.now.return_value = AHORA
            lista = claves_defecto.clientes_ia()
        self.assertLessEqual(sum(1 for q in consultas.captured_queries if q['sql'].lstrip().upper().startswith('SELECT')), 12)
        self.assertEqual((lista['por_defecto'], lista['encendidas'], lista['apagadas']), (1, 1, 1))
        filas = {f['nombre']: f for f in lista['filas']}
        self.assertEqual(filas['Cliente Uno']['estado'], 'Encendida (por defecto)')
        self.assertEqual((filas['Cliente Uno']['tope'], filas['Cliente Uno']['tope_origen'], filas['Cliente Uno']['usado']),
                         (claves_defecto.TOPE_SUGERIDO, 'por_defecto', 700))
        self.assertEqual(filas['Dos']['estado'], 'Apagada por el administrador')
        self.assertEqual((filas['Tres']['estado'], filas['Tres']['tope'], filas['Tres']['tope_origen']),
                         ('Encendida', 9000, 'propio'))
        self.assertEqual(lista['filas'][0]['nombre'], 'Dos')
        self.assertEqual(sorted(claves_defecto.perfiles_encendidos()), sorted([self.perfil.pk, tres.pk]))

    def test_sin_clave_la_pantalla_dice_lo_que_veran_los_clientes(self):
        from django.template.loader import render_to_string
        self.elegir('general', self.global_('general'))
        html = render_to_string('crm/centro_ia/_claves_plataforma.html', vista.contexto())
        self.assertIn('Los clientes verán: «La plataforma todavía no tiene una clave de IA para video. Avisa al '
                      'administrador de la plataforma.»', html)
        self.assertIn('Los clientes verán: «La plataforma todavía no tiene una clave de IA para imágenes.', html)
        self.assertNotIn('para uso general. Avisa', html)
        self.assertNotIn(SECRETO, html)
        parametros = render_to_string('crm/centro_ia/_claves_defecto.html', {**vista.contexto(), 'csrf_token': 'x'})
        self.assertIn('id="ciaTopeDefectoValor"', parametros)
        self.assertIn('value="2000000"', parametros)
        self.assertIn('Encendida (por defecto)', parametros)
        self.assertNotIn('btn-outline', parametros + html)

    def test_el_panel_del_administrador_avisa_la_clave_que_falta(self):
        from seguridad import panel_admin
        self.elegir('general', self.global_('general'))
        ia = panel_admin.datos_ia(datetime.now())
        self.assertEqual(ia['sin_clave'], ['imágenes', 'video'])
        cuadros = panel_admin._cuadros(None, None, ia, None, lambda url: True, datetime.now())
        cuadro = next(c for c in cuadros if c['clave'] == 'ia_sin_clave')
        self.assertEqual((cuadro['titulo'], cuadro['url']), ('Falta la clave de IA para imágenes y video',
                                                             '/crm/centro-ia/claves/'))
        self.assertEqual(panel_admin._frase([cuadro]), ('Falta la clave de IA', ' para imágenes y video'))
        self.elegir('imagenes', self.global_('imagen', modelo='image-01', proveedor=9))
        self.elegir('video', self.global_('video', modelo='MiniMax-H3', proveedor=9))
        ia = panel_admin.datos_ia(datetime.now())
        self.assertEqual(ia['sin_clave'], [])
        self.assertFalse([c for c in panel_admin._cuadros(None, None, ia, None, lambda url: True, datetime.now())
                          if c['clave'] == 'ia_sin_clave'])


class PlanificadorTest(Base):
    def test_la_opcion_de_video_sale_deshabilitada_con_la_razon_exacta(self):
        from whatsapp import crear_con_ia, view_planificador
        self.elegir('general', self.global_('general'))
        with mock.patch('crm.equipos_marca.marca_del_usuario', return_value=(self.perfil, 'dueno')):
            reel = {v.tipo: v for v in view_planificador._video_ia(self.comun)}['reel']
            self.assertFalse(reel.habilitada)
            self.assertEqual(reel.nota, 'La plataforma todavía no tiene una clave de IA para video. Avisa al '
                                        'administrador de la plataforma.')
            self.assertEqual(reel.enlace, '')
            admin = {v.tipo: v for v in view_planificador._video_ia(self.comun, admin=True)}['reel']
            self.assertIn('Configúrala en IA · Configuración › Claves y proveedores', admin.nota)
            self.assertEqual(admin.enlace, '/crm/centro-ia/claves/')
            self.assertEqual(crear_con_ia.aviso_texto(self.comun), '')
            self.assertIn('IA para imágenes', crear_con_ia.aviso_imagen(self.comun))
            claves_defecto.guardar('cliente', 'apagada', self.perfil.pk)
            self.assertEqual(crear_con_ia.aviso_texto(self.comun), ia_disponible.TEXTO_APAGADA)
            self.elegir('video', self.global_('video', modelo='MiniMax-H3', proveedor=9))
            claves_defecto.guardar('cliente', 'completa', self.perfil.pk)
            reel = {v.tipo: v for v in view_planificador._video_ia(self.comun)}['reel']
            self.assertTrue(reel.habilitada)


class AprobacionTest(Base):
    """Revisión 2026-12-07 (B1): las cuentas nuevas nacen «por aprobar» con un tope de prueba pequeño."""

    def nueva(self, nombre='nueva_id', empresa='Cuenta Nueva'):
        from datetime import timedelta
        from django.utils import timezone
        u = crear_usuario(nombre)
        Usuario.objects.filter(pk=u.pk).update(date_joined=timezone.now() + timedelta(seconds=5))
        return PerfilNegocioIA.objects.create(usuario=u, nombre_empresa=empresa)

    def test_las_cuentas_anteriores_al_corte_quedan_aprobadas_y_las_nuevas_en_prueba(self):
        self.elegir('general', self.global_('general'))
        self.assertTrue(claves_defecto.aprobada(self.perfil.pk))
        nueva = self.nueva()
        self.assertFalse(claves_defecto.aprobada(nueva.pk))
        self.assertEqual(claves_defecto.tope_del_cliente(nueva.pk), (claves_defecto.TOPE_PRUEBA_SUGERIDO, 'prueba'))
        self.assertTrue(self.estado(perfil=nueva).ok)
        fila = ParametroSistema.objects.get(clave=claves_defecto.PARAMETRO_CORTE)
        self.assertEqual((fila.editable, fila.tipo), (False, 'texto'))

    def test_el_tope_de_prueba_corta_y_dice_que_falta_aprobar(self):
        general = self.global_('general')
        self.elegir('general', general)
        nueva = self.nueva()
        self.consumo(general, 60_000, perfil=nueva)
        estado = self.estado(perfil=nueva)
        self.assertEqual((estado.causa, estado.origen), (ia_disponible.TOPE_CLIENTE, 'prueba'))
        self.assertIn('Tu cuenta es nueva y llegó al límite de IA de prueba de este mes', ia_disponible.texto(estado))
        self.assertIn('Apruébala en IA · Configuración › Parámetros y límites', ia_disponible.texto(estado, admin=True))
        with mock.patch.object(topes_ia, 'datetime') as reloj:
            reloj.now.return_value = AHORA
            self.assertIsNone(claves_defecto.clave_general_para_agente(AgentesIA.objects.create(perfil=nueva, nombre='A')))
        claves_defecto.guardar('tope_prueba', '0')
        cache.clear()
        self.assertEqual(ia_disponible.texto(self.estado(perfil=nueva)), ia_disponible.TEXTO_PRUEBA)

    def test_el_tope_diario_suma_todas_las_cuentas_por_aprobar(self):
        general = self.global_('general')
        self.elegir('general', general)
        claves_defecto.guardar('tope_dia_prueba', '1000')
        una, otra = self.nueva('una_id', 'Una'), self.nueva('otra_id', 'Otra')
        self.consumo(general, 600, perfil=una)
        self.consumo(general, 600, perfil=otra)
        self.consumo(general, 90_000, perfil=self.perfil)
        with mock.patch.object(topes_ia, 'datetime') as reloj:
            reloj.now.return_value = AHORA
            self.assertEqual(claves_defecto.consumo_sin_aprobar_de_hoy(), 1200)
        estado = self.estado(perfil=una)
        self.assertEqual((estado.causa, estado.detalle, estado.origen), (ia_disponible.TOPE_CLIENTE, 'dia', 'prueba'))
        self.assertTrue(self.estado().ok)

    def test_aprobar_desde_la_lista_con_simulacion(self):
        from crm import view_centro_ia_claves as vista_claves
        self.elegir('general', self.global_('general'))
        una, otra = self.nueva('una_ap', 'Una'), self.nueva('otra_ap', 'Otra')
        lista = claves_defecto.clientes_ia()
        self.assertEqual(lista['por_aprobar'], 2)
        self.assertEqual({f['nombre']: f['estado'] for f in lista['filas']}['Una'], 'Por aprobar')
        sesion = {}
        r = AdministradorTest.llamar(self, vista_claves.simular_clave_defecto,
                                     {'cambio': 'aprobar', 'valor': f'{una.pk},{otra.pk},{self.perfil.pk},x'}, sesion)
        self.assertFalse(r['error'], r)
        self.assertEqual(r['titulo'], 'Aprobar 2 cuentas para la IA de la plataforma')
        self.assertIn('(de prueba) → <strong>', r['html'])
        with mock.patch.object(vista_claves, 'log'):
            self.assertFalse(AdministradorTest.llamar(self, vista_claves.confirmar_clave_defecto,
                                                      {'huella': r['huella']}, sesion)['error'])
        self.assertTrue(claves_defecto.aprobada(una.pk))
        self.assertEqual(claves_defecto.tope_del_cliente(otra.pk)[1], 'por_defecto')
        self.assertEqual(claves_defecto.clientes_ia()['por_aprobar'], 0)
        r = AdministradorTest.llamar(self, vista_claves.simular_clave_defecto, {'cambio': 'aprobar', 'valor': str(una.pk)},
                                     sesion)
        self.assertIn('Elige al menos una cuenta por aprobar', r['message'])

    def test_el_panel_del_administrador_cuenta_las_cuentas_por_aprobar(self):
        from seguridad import panel_admin
        self.elegir('general', self.global_('general'))
        self.nueva()
        ia = panel_admin.datos_ia(datetime.now())
        self.assertEqual(ia['por_aprobar'], 1)
        cuadro = next(c for c in panel_admin._cuadros(None, None, ia, None, lambda url: True, datetime.now())
                      if c['clave'] == 'ia_por_aprobar')
        self.assertEqual((cuadro['titulo'], cuadro['url']), ('Cuenta nueva por aprobar para IA', '/crm/centro-ia/parametros/'))
        self.assertEqual(panel_admin._frase([cuadro]), ('1 cuenta nueva', ' por aprobar para IA'))


class CanalesTest(Base):
    """Revisión 2026-12-07 (I1): el chat web y el chat de prueba tienen presupuesto propio y no cortan los demás canales."""

    def test_reserva_atomica_por_agente_por_cuenta_y_por_visitante(self):
        """Revisión 2 (N1): el presupuesto se reserva antes de llamar al modelo, suma todos los agentes de la cuenta y se
        ajusta con lo real.

        Revisión 2026-12-08: la reserva ya no es fija (4.000) sino estimada (`reserva_estimada`); aquí se pasa 4.000 a
        mano para seguir probando la suma atómica con los mismos números."""
        canal = ia_disponible.CANAL_WIDGET
        uno, dos = (AgentesIA.objects.create(perfil=self.perfil, nombre=n) for n in ('Uno', 'Dos'))
        ParametroSistema.objects.create(clave='ia_tope_diario_widget_cuenta', etiqueta='x', valor='10000')
        texto, reserva = ia_disponible.reservar_canal(uno, canal, '1.1.1.1', AHORA, tokens=4000)
        self.assertEqual((texto, reserva['reservado']), ('', 4000))
        ia_disponible.ajustar_canal(reserva, 5000)
        self.assertEqual(ia_disponible.reservar_canal(dos, canal, '2.2.2.2', AHORA, tokens=4000)[0], '')
        texto, reserva = ia_disponible.reservar_canal(dos, canal, '3.3.3.3', AHORA, tokens=4000)
        self.assertEqual((texto, reserva), (ia_disponible.TEXTO_CANAL[canal], None))
        from whatsapp import estado_compartido
        self.assertEqual(estado_compartido.get(f'ia_canal:{canal}:cuenta:{self.perfil.pk}:{AHORA:%Y%m%d}'), 9000)
        otro = AgentesIA.objects.create(perfil=PerfilNegocioIA.objects.create(
            usuario=crear_usuario('otra_cuenta_id'), nombre_empresa='Otra'), nombre='Tres')
        with mock.patch.object(claves_defecto, 'aprobada', return_value=True):
            for _vez in range(ia_disponible.RESPUESTAS_HORA_SUGERIDAS[canal]):
                ia_disponible.ajustar_canal(ia_disponible.reservar_canal(otro, canal, '5.5.5.5', AHORA, tokens=4000)[1], 0)
            self.assertEqual(ia_disponible.reservar_canal(otro, canal, '5.5.5.5', AHORA, tokens=4000)[0],
                             ia_disponible.TEXTO_CANAL[canal])

    def test_cuenta_por_aprobar_y_sin_redis_no_usan_la_plataforma(self):
        canal = ia_disponible.CANAL_WIDGET
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Web')
        with mock.patch.object(claves_defecto, 'aprobada', return_value=False):
            self.assertEqual(ia_disponible.reservar_canal(agente, canal, 'x', AHORA), (ia_disponible.TEXTO_CANAL[canal], None))
            self.assertEqual(ia_disponible.reservar_canal(agente, ia_disponible.CANAL_PRUEBA, 'x', AHORA)[0],
                             ia_disponible.TEXTO_PRUEBA)
        with mock.patch.object(ia_disponible, '_redis_ok', return_value=False):
            self.assertEqual(ia_disponible.reservar_canal(agente, canal, 'x', AHORA), (ia_disponible.TEXTO_CANAL[canal], None))

    def test_el_consumo_del_chat_web_y_del_chat_de_prueba_no_cuenta_para_el_tope_por_defecto(self):
        general = self.global_('general')
        self.elegir('general', general)
        claves_defecto.guardar('tope', '1000')
        for origen in ('widget', 'chat_crm'):
            c = ConsumoTokenIA.objects.create(apikey=general, perfil=self.perfil, tokens_total=5000, origen=origen)
            ConsumoTokenIA.objects.filter(pk=c.pk).update(fecha=AHORA)
        self.assertTrue(self.estado().ok)
        self.assertEqual(claves_defecto.clave_general_para_agente(AgentesIA.objects.create(perfil=self.perfil, nombre='B')),
                         general)

    def test_el_chat_web_agotado_responde_sin_ia_y_no_llama_al_modelo(self):
        from crm import chat_widget
        general = self.global_('general')
        self.elegir('general', general)
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Web')
        cuerpo = json.dumps({'embed_key': 'x', 'mensaje': 'Hola', 'session_id': 's1'})
        with mock.patch.object(chat_widget, '_resolver_embed_key', return_value={'a': agente.pk}), \
                mock.patch.object(chat_widget, '_origen_permitido', return_value=True), \
                mock.patch('crm.ia_disponible.reservar_canal', return_value=(ia_disponible.TEXTO_CANAL['widget'], None)), \
                mock.patch('crm.api_ia._procesar_texto') as procesar:
            respuesta = chat_widget.widget_mensaje_view(RequestFactory().post(
                '/', cuerpo, content_type='application/json', REMOTE_ADDR='1.2.3.4'))
        datos = json.loads(respuesta.content)
        self.assertEqual((datos['ok'], datos['respuesta'], datos['sin_ia']), (True, ia_disponible.TEXTO_CANAL['widget'], True))
        procesar.assert_not_called()


class UmbralesTest(Base):
    """Revisión 2026-12-07 (I2): avisos al 80 % y al 100 % del tope por defecto o de prueba."""

    def test_avisa_una_vez_al_dueno_y_al_administrador_y_el_panel_del_cliente_lo_dice(self):
        general = self.global_('general')
        self.elegir('general', general)
        claves_defecto.guardar('tope', '1000')
        self.consumo(general, 850, perfil=self.perfil)
        with mock.patch.object(topes_ia, '_avisar_duenio', return_value=True) as duenio, \
                mock.patch.object(topes_ia, '_avisar_admin', return_value=True) as admin, \
                mock.patch.object(topes_ia, 'datetime') as reloj:
            reloj.now.return_value = AHORA
            self.assertTrue(self.estado().ok)
        self.assertEqual(duenio.call_args[0][1], f'ia_cliente_{self.perfil.pk}_80')
        self.assertEqual(duenio.call_args[0][4], 'Tu cuenta usó el 80 % de su IA de este mes')
        self.assertIn('80 %', admin.call_args[0][3])
        for texto in (duenio.call_args[0][5], admin.call_args[0][4]):
            self.assertNotIn('USD', texto)
        with mock.patch.object(topes_ia, 'datetime') as reloj:
            reloj.now.return_value = AHORA
            aviso = ia_disponible.aviso_de_consumo(self.comun)
            self.assertEqual((aviso['tono'], aviso['texto']), ('aviso', 'Tu cuenta usó el 80 % de su IA de este mes.'))
            self.consumo(general, 200, perfil=self.perfil)
            cache.clear()
            aviso = ia_disponible.aviso_de_consumo(self.comun)
        self.assertEqual(aviso['tono'], 'peligro')
        self.assertIn('tus asistentes no responderán hasta el día 1', aviso['texto'])

    def test_el_panel_del_administrador_incluye_el_tope_por_defecto(self):
        from seguridad import panel_admin
        general = self.global_('general')
        self.elegir('general', general)
        claves_defecto.guardar('tope', '1000')
        self.consumo(general, 900, perfil=self.perfil)
        with mock.patch.object(topes_ia, 'datetime') as reloj:
            reloj.now.return_value = AHORA
            topes = panel_admin._topes_de_clientes(AHORA)
        self.assertEqual(topes[self.comun.pk], (90, 1000, 'mes'))


class CorteYSeguridadTest(Base):
    """Revisión 2: sin fecha de corte falla cerrado; «Aprobar» exige POST con CSRF y administrador; equivalencias."""

    def test_sin_fecha_de_corte_todas_sin_eleccion_estan_por_aprobar_y_el_panel_lo_avisa(self):
        from seguridad import panel_admin
        ParametroSistema.objects.filter(clave=claves_defecto.PARAMETRO_CORTE).delete()
        cache.clear()
        self.assertIsNone(claves_defecto.fecha_corte())
        self.assertFalse(claves_defecto.aprobada(self.perfil.pk))
        self.assertFalse(ParametroSistema.objects.filter(clave=claves_defecto.PARAMETRO_CORTE).exists())
        claves_defecto.guardar('cliente', 'texto', self.perfil.pk)
        self.assertTrue(claves_defecto.aprobada(self.perfil.pk))
        ia = panel_admin.datos_ia(datetime.now())
        cuadro = next(c for c in panel_admin._cuadros(None, None, ia, None, lambda url: True, datetime.now())
                      if c['clave'] == 'ia_sin_corte')
        self.assertEqual(cuadro['titulo'], 'Falta la fecha de corte de aprobación de IA')

    def test_aprobar_exige_post_con_csrf_y_administrador(self):
        from django.test import Client
        from seguridad import perfiles
        nueva = AprobacionTest.nueva(self, 'csrf_id', 'Csrf')
        datos = {'action': 'simular_clave_defecto', 'cambio': 'aprobar', 'valor': str(nueva.pk)}
        for usuario, csrf, esperado in ((self.admin, True, 403), (self.comun, False, 403)):
            cliente = Client(enforce_csrf_checks=csrf)
            cliente.force_login(usuario)
            sesion = cliente.session
            sesion[perfiles.CLAVE_SESION] = perfiles.ADMINISTRATIVO
            sesion.save()
            respuesta = cliente.post('/crm/centro-ia/parametros/', datos)
            self.assertIn(respuesta.status_code, (esperado, 302), usuario.username)
            self.assertFalse(claves_defecto.aprobada(nueva.pk))
        self.assertEqual(Client().get('/crm/centro-ia/parametros/').status_code, 302)

    def test_equivalencia_de_imagenes_y_video_en_tokens_es_parametro(self):
        from agents_ai import generacion_imagen, generacion_video
        self.assertEqual((generacion_imagen.tokens_por_imagen(), generacion_video.tokens_de_video(4)), (1000, 4000))
        ParametroSistema.objects.create(clave='ia_tokens_por_imagen', etiqueta='x', valor='2500', tipo='entero')
        ParametroSistema.objects.create(clave='ia_tokens_por_segundo_video', etiqueta='x', valor='3000', tipo='entero')
        cache.clear()
        self.assertEqual((generacion_imagen.tokens_por_imagen(), generacion_video.tokens_de_video(4)), (2500, 12000))
