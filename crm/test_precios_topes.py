"""Pruebas de precios por modelo y topes por cliente y por agente (IA-3): migración 0070, crm/costos_ia.py,
crm/topes_ia.py y crm/view_centro_ia_precios.py. Base SQLite en memoria (fastchatdj.ajustes_prueba_memoria)."""
import json
import os
from datetime import datetime, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.db import IntegrityError, connection, transaction  # noqa: E402
from django.db.migrations.autodetector import MigrationAutodetector  # noqa: E402
from django.db.migrations.loader import MigrationLoader  # noqa: E402
from django.db.migrations.recorder import MigrationRecorder  # noqa: E402
from django.db.migrations.state import ProjectState  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import Client, RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import costos_ia, topes_ia, view_centro_ia_precios as vista  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA, PrecioModeloIA, TopeConsumoIA  # noqa: E402
from seguridad.models import ParametroSistema  # noqa: E402

_entorno = {}
AHORA = datetime(2026, 11, 18, 15, 0, 0)


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def crear_usuario(nombre, **extra):
    return Usuario.objects.create(username=nombre, first_name=nombre.title(), email=f'{nombre}@secreto.com', **extra)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('jefe', is_superuser=True, is_staff=True)
        cls.comun = crear_usuario('comun', is_staff=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.admin, nombre_empresa='Empresa Demo')
        cls.otro = PerfilNegocioIA.objects.create(usuario=cls.comun, nombre_empresa='Otra Empresa')

    def setUp(self):
        cache.clear()

    def clave(self, alias, perfil=None):
        return ApiKeyIA.objects.create(perfil=perfil or self.perfil, descripcion=f'sk-{alias}', alias=alias, proveedor=3)

    def agente(self, nombre='Agente', perfil=None, *claves):
        agente = AgentesIA.objects.create(perfil=perfil or self.perfil, nombre=nombre)
        agente.apikey.set(claves)
        return agente

    def consumo(self, tokens, clave=None, agente=None, hace=timedelta(0)):
        c = ConsumoTokenIA.objects.create(apikey=clave or self.clave(f'k{ConsumoTokenIA.objects.count()}'), agente=agente,
                                          tokens_total=tokens)
        ConsumoTokenIA.objects.filter(pk=c.pk).update(fecha=AHORA - hace)

    def post(self, usuario, datos):
        peticion = RequestFactory().post('/crm/centro-ia/', datos)
        peticion._dont_enforce_csrf_checks = True
        peticion.user, peticion.session, peticion._messages = usuario, {}, mock.MagicMock()
        return peticion

    def llamar(self, funcion, datos, usuario=None):
        with mock.patch.object(vista, 'log'):
            respuesta = funcion(self.post(usuario or self.admin, datos))
        return respuesta.status_code, json.loads(respuesta.content)


class MigracionTest(Base):
    def test_0070_aplicada_y_sin_cambios_pendientes_en_los_modelos(self):
        self.assertIn(('crm', '0070_preciomodeloia_topeconsumoia'), MigrationRecorder(connection).applied_migrations())
        with connection.cursor() as cursor:
            tablas = set(connection.introspection.table_names(cursor))
        self.assertTrue({'crm_preciomodeloia', 'crm_topeconsumoia'} <= tablas)
        cargador = MigrationLoader(None, ignore_no_migrations=True)
        cambios = MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(django.apps.apps)).changes(
            graph=cargador.graph, trim_to_apps={'crm'})
        self.assertEqual(cambios, {}, 'La migración 0070 no coincide con los modelos')

    def test_restricciones_de_la_base(self):
        agente = self.agente()
        with self.assertRaises(IntegrityError), transaction.atomic():
            TopeConsumoIA.objects.create(perfil=self.perfil, agente=agente, tope_tokens=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TopeConsumoIA.objects.create(tope_tokens=1)
        TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=1, periodo='mes')
        with self.assertRaises(IntegrityError), transaction.atomic():
            TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=2, periodo='mes')
        TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=2, periodo='dia')
        with self.assertRaises(IntegrityError), transaction.atomic():
            PrecioModeloIA.objects.create(modelo='m', precio_entrada=-1)
        PrecioModeloIA.objects.create(modelo='m')
        with self.assertRaises(IntegrityError), transaction.atomic():
            PrecioModeloIA.objects.create(modelo='m')

    def test_un_tope_borrado_permite_crear_otro_igual(self):
        viejo = TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=1, periodo='mes')
        viejo.status = False
        viejo.save()
        TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=5, periodo='mes')


class PreciosTest(Base):
    def test_sin_fila_usa_la_tabla_fija(self):
        self.assertEqual(costos_ia.costo_usd('gpt-4o-mini', 1_000_000, 1_000_000), 0.15 + 0.60)

    def test_con_fila_usa_el_precio_editable(self):
        PrecioModeloIA.objects.create(modelo='gpt-4o-mini', precio_entrada=1, precio_salida=2)
        cache.clear()
        self.assertAlmostEqual(costos_ia.costo_usd('gpt-4o-mini', 1_000_000, 1_000_000), 3.0)
        self.assertAlmostEqual(costos_ia.costo_usd('GPT-4o-mini-2025-01-01', 1_000_000, 0), 1.0)
        self.assertAlmostEqual(costos_ia.costo_usd('gpt-4o', 1_000_000, 0), 2.50)

    def test_fila_de_suscripcion_cuenta_cero(self):
        PrecioModeloIA.objects.create(modelo='gpt-4o', precio_entrada=9, precio_salida=9, suscripcion=True)
        cache.clear()
        self.assertEqual(costos_ia.costo_usd('gpt-4o', 10 ** 6, 10 ** 6), 0)

    def test_si_la_lectura_falla_usa_la_tabla_fija(self):
        with mock.patch('crm.models.PrecioModeloIA.objects') as objetos:
            objetos.filter.side_effect = RuntimeError('tabla inexistente')
            self.assertEqual(costos_ia.costo_usd('gpt-4o-mini', 1_000_000, 1_000_000), 0.75)

    def test_la_fila_borrada_no_cuenta(self):
        fila = PrecioModeloIA.objects.create(modelo='gpt-4o-mini', precio_entrada=50)
        fila.status = False
        fila.save()
        cache.clear()
        self.assertEqual(costos_ia.costo_usd('gpt-4o-mini', 1_000_000, 0), 0.15)


class TopesAmbitoTest(Base):
    def setUp(self):
        super().setUp()
        parche = mock.patch.object(topes_ia, 'datetime')
        parche.start().now.return_value = AHORA
        self.addCleanup(parche.stop)

    def test_tope_de_agente(self):
        clave = self.clave('a')
        agente, otro = self.agente('A', None, clave), self.agente('B', None, clave)
        TopeConsumoIA.objects.create(agente=agente, tope_tokens=100, periodo='dia')
        self.consumo(60, clave, agente)
        self.assertFalse(topes_ia.evaluar_topes(agente, ahora=AHORA).cortar)
        cache.clear()
        self.consumo(60, clave, agente)
        resultado = topes_ia.evaluar_topes(agente, ahora=AHORA)
        self.assertEqual((resultado.cortar, resultado.codigo), (True, 'tope_agente'))
        self.assertIn('"A"', resultado.motivo)
        self.assertFalse(topes_ia.evaluar_topes(otro, ahora=AHORA).cortar)

    def test_tope_de_cliente_suma_sus_agentes_y_sus_keys(self):
        clave = self.clave('a')
        a1, a2 = self.agente('A1', None, clave), self.agente('A2', None, clave)
        ajeno = self.agente('X', self.otro, self.clave('x', self.otro))
        TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=300, periodo='mes')
        self.consumo(100, clave, a1)
        self.consumo(100, clave, a2)
        self.consumo(500, ajeno.apikey.first(), ajeno)
        self.assertFalse(topes_ia.evaluar_topes(a1, ahora=AHORA).cortar)
        cache.clear()
        self.consumo(100, clave, None)
        resultado = topes_ia.evaluar_topes(a1, ahora=AHORA)
        self.assertEqual((resultado.cortar, resultado.codigo), (True, 'tope_cliente'))
        self.assertIn('Empresa Demo', resultado.motivo)

    def test_tope_de_cliente_sin_agente_con_perfil_id(self):
        clave = self.clave('a')
        TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=300, periodo='mes')
        self.consumo(200, clave, None)
        self.assertFalse(topes_ia.evaluar_topes(perfil_id=self.perfil.id, ahora=AHORA).cortar)
        cache.clear()
        self.consumo(200, clave, None)
        resultado = topes_ia.evaluar_topes(perfil_id=self.perfil.id, ahora=AHORA)
        self.assertEqual((resultado.cortar, resultado.codigo), (True, 'tope_cliente'))
        self.assertIn('Empresa Demo', resultado.motivo)
        self.assertFalse(topes_ia.evaluar_topes(perfil_id=self.otro.id, ahora=AHORA).cortar)
        self.assertFalse(topes_ia.evaluar_topes(ahora=AHORA).cortar)

    def test_otro_cliente_no_se_ve_afectado(self):
        TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=1, periodo='mes')
        ajeno = self.agente('X', self.otro, self.clave('x', self.otro))
        self.consumo(100, ajeno.apikey.first(), ajeno)
        self.assertFalse(topes_ia.evaluar_topes(ajeno, ahora=AHORA).cortar)

    def test_inactivo_borrado_o_cero_no_cortan(self):
        clave = self.clave('a')
        agente = self.agente('A', None, clave)
        self.consumo(999, clave, agente)
        TopeConsumoIA.objects.create(agente=agente, tope_tokens=1, periodo='dia', activo=False)
        TopeConsumoIA.objects.create(agente=agente, tope_tokens=1, periodo='mes', status=False)
        TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=0, periodo='mes')
        self.assertFalse(topes_ia.evaluar_topes(agente, ahora=AHORA).cortar)

    def test_el_periodo_dia_solo_cuenta_hoy(self):
        clave = self.clave('a')
        agente = self.agente('A', None, clave)
        TopeConsumoIA.objects.create(agente=agente, tope_tokens=100, periodo='dia')
        self.consumo(500, clave, agente, hace=timedelta(days=1))
        self.assertFalse(topes_ia.evaluar_topes(agente, ahora=AHORA).cortar)

    def test_si_la_tabla_falla_no_se_corta(self):
        clave = self.clave('a')
        agente = self.agente('A', None, clave)
        with mock.patch.object(topes_ia, 'topes_de_ambito', side_effect=RuntimeError('x')), \
                self.assertLogs('crm.topes_ia', 'ERROR'):
            self.assertFalse(topes_ia.evaluar_topes(agente, ahora=AHORA).cortar)

    def test_corte_por_tope_de_agente_pasa_a_humano_con_un_solo_aviso(self):
        clave = self.clave('a')
        agente = self.agente('A', None, clave)
        TopeConsumoIA.objects.create(agente=agente, tope_tokens=10, periodo='mes')
        self.consumo(50, clave, agente)
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True) as avisar, \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value='asesor') as asignar:
            for _ in range(3):
                claves, corte = topes_ia.claves_o_corte(agente, mock.MagicMock(id=3, ai_activo=True))
                self.assertEqual((claves, corte.codigo), ([], 'tope_agente'))
        self.assertEqual((asignar.call_count, avisar.call_count), (3, 1))


class EsperaTest(Base):
    RESULTADO = topes_ia.ResultadoTopes(True, 'tope_agente', 'x', '5:20261101', 32 * 86400)

    def conversacion(self, pk=11):
        return mock.MagicMock(id=pk, ai_activo=True)

    def correr(self, asesor, conversacion, envio=None):
        servicio = mock.MagicMock()
        servicio.send_text_message.return_value = {'success': True} if envio is None else envio
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True), \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value=asesor), \
                mock.patch('whatsapp.services.get_whatsapp_service', return_value=servicio), \
                mock.patch('whatsapp.funcionesWhatsappConversacion.persistir_y_difundir_automatico') as persistir, \
                self.captureOnCommitCallbacks(execute=True):
            topes_ia.pasar_a_humano(self.RESULTADO, conversacion)
        return servicio, persistir

    def test_sin_asesor_envia_el_texto_de_espera_una_sola_vez(self):
        conversacion = self.conversacion()
        servicio, persistir = self.correr(None, conversacion)
        self.assertEqual(servicio.send_text_message.call_args[0][2], topes_ia.TEXTO_ESPERA)
        persistir.assert_called_once_with(conversacion, topes_ia.TEXTO_ESPERA)
        for _ in range(3):
            servicio, _p = self.correr(None, conversacion)
            servicio.send_text_message.assert_not_called()

    def test_otra_conversacion_o_periodo_si_recibe_el_texto(self):
        self.correr(None, self.conversacion(11))
        servicio, _ = self.correr(None, self.conversacion(12))
        servicio.send_text_message.assert_called_once()
        nuevo = self.RESULTADO._replace(periodo='5:20261201')
        servicio = mock.MagicMock()
        servicio.send_text_message.return_value = {'success': True}
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True), \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value=None), \
                mock.patch('whatsapp.services.get_whatsapp_service', return_value=servicio), \
                mock.patch('whatsapp.funcionesWhatsappConversacion.persistir_y_difundir_automatico'), \
                self.captureOnCommitCallbacks(execute=True):
            topes_ia.pasar_a_humano(nuevo, self.conversacion(11))
        servicio.send_text_message.assert_called_once()

    def test_con_asesor_no_se_envia_el_texto(self):
        servicio, _ = self.correr('asesor', self.conversacion())
        servicio.send_text_message.assert_not_called()

    def test_si_el_envio_falla_se_reintenta_en_el_siguiente_mensaje(self):
        conversacion = self.conversacion()
        self.correr(None, conversacion, envio={'success': False})
        servicio, _ = self.correr(None, conversacion)
        servicio.send_text_message.assert_called_once()

    def test_un_error_al_enviar_no_rompe_el_corte(self):
        conversacion = self.conversacion()
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True), \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value=None), \
                mock.patch('whatsapp.services.get_whatsapp_service', side_effect=RuntimeError('x')), \
                self.assertLogs('crm.topes_ia', 'ERROR'), self.captureOnCommitCallbacks(execute=True):
            self.assertIsNone(topes_ia.pasar_a_humano(self.RESULTADO, conversacion))
        self.assertFalse(conversacion.ai_activo)


    def test_el_texto_se_envia_despues_del_commit_y_no_antes(self):
        servicio = mock.MagicMock()
        servicio.send_text_message.return_value = {'success': True}
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True), \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value=None), \
                mock.patch('whatsapp.services.get_whatsapp_service', return_value=servicio), \
                mock.patch('whatsapp.funcionesWhatsappConversacion.persistir_y_difundir_automatico'), \
                self.captureOnCommitCallbacks(execute=False) as pendientes:
            topes_ia.pasar_a_humano(self.RESULTADO, self.conversacion())
            servicio.send_text_message.assert_not_called()
        self.assertEqual(len(pendientes), 1)
        with mock.patch('whatsapp.services.get_whatsapp_service', return_value=servicio), \
                mock.patch('whatsapp.funcionesWhatsappConversacion.persistir_y_difundir_automatico'):
            pendientes[0]()
        servicio.send_text_message.assert_called_once()


class TtlTest(Base):
    def test_segundos_hasta_el_fin_del_periodo(self):
        ahora = datetime(2026, 11, 18, 15, 30, 0)
        self.assertEqual(topes_ia.segundos_hasta_fin('dia', ahora), 8 * 3600 + 30 * 60)
        self.assertEqual(topes_ia.segundos_hasta_fin('hora', ahora), 30 * 60)
        self.assertEqual(topes_ia.segundos_hasta_fin('mes', ahora), 12 * 86400 + 8 * 3600 + 30 * 60)
        self.assertEqual(topes_ia.segundos_hasta_fin('mes', datetime(2026, 12, 31, 23, 59, 59)), 60)

    def test_los_resultados_llevan_el_ttl_de_su_periodo(self):
        clave = self.clave('a', )
        agente = self.agente('A', None, clave)
        with mock.patch.object(topes_ia, 'datetime') as reloj:
            reloj.now.return_value = AHORA
            ParametroSistema.objects.update_or_create(clave='tope_tokens_diario', defaults={
                'etiqueta': 'x', 'grupo': 'limites', 'tipo': 'entero', 'valor': '1', 'valor_default': '0'})
            cache.clear()
            self.consumo(50, clave, agente)
            diario = topes_ia.evaluar_topes(agente, ahora=AHORA)
            self.assertEqual((diario.codigo, diario.ttl), ('tope_diario', topes_ia.segundos_hasta_fin('dia', AHORA)))
            ParametroSistema.objects.filter(clave='tope_tokens_diario').update(valor='0')
            TopeConsumoIA.objects.create(agente=agente, tope_tokens=10, periodo='mes')
            cache.clear()
            mensual = topes_ia.evaluar_topes(agente, ahora=AHORA)
            self.assertEqual((mensual.codigo, mensual.ttl), ('tope_agente', topes_ia.segundos_hasta_fin('mes', AHORA)))
            TopeConsumoIA.objects.all().delete()
            ApiKeyIA.objects.filter(pk=clave.pk).update(tope_tokens=1, tope_periodo='dia')
            cache.clear()
            agotada = topes_ia.evaluar_topes(agente, ahora=AHORA)
            self.assertEqual((agotada.codigo, agotada.ttl), ('claves_agotadas', topes_ia.segundos_hasta_fin('dia', AHORA)))


class SavepointsTest(Base):
    """Cada lectura con fail-open va en su propio savepoint: así, en PostgreSQL con ATOMIC_REQUESTS, un error de base
    de datos tragado no deja abortada la transacción de la petición. SQLite no aborta la transacción, así que se
    comprueba que el código falla DENTRO de un savepoint y que la conexión sigue sirviendo."""

    def fallo_real(self, profundidades):
        def lanzar(*args, **kwargs):
            profundidades.append(len(connection.savepoint_ids))
            with connection.cursor() as cursor:
                cursor.execute('SELECT * FROM tabla_que_no_existe')
        return lanzar

    def comprobar(self, llamada, objetivo, atributo):
        antes = len(connection.savepoint_ids)
        profundidades = []
        with mock.patch.object(objetivo, atributo, side_effect=self.fallo_real(profundidades)):
            with self.assertLogs(level='ERROR') if atributo != 'valor_de' else self.assertLogs(level='WARNING'):
                llamada()
        self.assertTrue(profundidades and all(p > antes for p in profundidades), (atributo, profundidades, antes))
        self.assertFalse(connection.needs_rollback)
        self.assertEqual(len(connection.savepoint_ids), antes)
        self.assertTrue(ApiKeyIA.objects.exists())

    def test_evaluar_topes_claves_para_y_clave_disponible_fallan_dentro_de_un_savepoint(self):
        clave = self.clave('a')
        agente = self.agente('A', None, clave)
        self.comprobar(lambda: topes_ia.evaluar_topes(agente, ahora=AHORA), topes_ia, '_evaluar_topes')
        self.comprobar(lambda: topes_ia.claves_para(agente, AHORA), topes_ia, '_claves_para')
        self.comprobar(lambda: topes_ia.clave_disponible(clave, AHORA), topes_ia, '_usable')

    def test_las_lecturas_internas_fallan_dentro_de_un_savepoint(self):
        agente = self.agente('A', None, self.clave('a'))
        ParametroSistema.objects.update_or_create(clave='tope_tokens_diario', defaults={
            'etiqueta': 'x', 'grupo': 'limites', 'tipo': 'entero', 'valor': '5', 'valor_default': '0'})
        casos = (('consumo_de_plataforma', lambda: topes_ia.evaluar_topes(agente, ahora=AHORA)),
                 ('topes_de_ambito', lambda: topes_ia.evaluar_topes(agente, ahora=AHORA)))
        for nombre, llamada in casos:
            cache.clear()
            self.comprobar(llamada, topes_ia, nombre)

    def test_precios_en_base_y_parametro_fallan_dentro_de_un_savepoint(self):
        from seguridad.models import ParametroSistema
        antes = len(connection.savepoint_ids)
        profundidades = []
        with mock.patch('crm.models.PrecioModeloIA.objects') as objetos:
            objetos.filter.side_effect = self.fallo_real(profundidades)
            self.assertEqual(costos_ia.costo_usd('gpt-4o-mini', 1_000_000, 0), 0.15)
        self.assertTrue(profundidades and all(p > antes for p in profundidades), profundidades)
        profundidades = []
        with mock.patch.object(ParametroSistema, 'valor_de', side_effect=self.fallo_real(profundidades)), \
                self.assertLogs('crm.topes_ia', 'ERROR'):
            topes_ia.evaluar_topes(None, ahora=AHORA)
        self.assertTrue(profundidades and all(p > antes for p in profundidades), profundidades)
        self.assertFalse(connection.needs_rollback)
        self.assertTrue(PerfilNegocioIA.objects.exists())

    def test_el_fallo_de_los_topes_por_cliente_se_anota_y_no_se_repite(self):
        agente = self.agente('A', None, self.clave('a'))
        with mock.patch.object(topes_ia, 'topes_de_ambito', side_effect=RuntimeError('sin tabla')) as lectura, \
                self.assertLogs('crm.topes_ia', 'ERROR'):
            for _ in range(3):
                self.assertFalse(topes_ia.evaluar_topes(agente, ahora=AHORA).cortar)
        self.assertEqual(lectura.call_count, 1)

    def test_un_error_real_de_base_con_savepoint_deja_la_transaccion_sirviendo(self):
        from django.db import DatabaseError
        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute('SELECT * FROM tabla_que_no_existe')
        self.assertFalse(connection.needs_rollback)
        self.assertEqual(PerfilNegocioIA.objects.count(), 2)


class PreciosVistaTest(Base):
    def test_solo_administrador(self):
        for funcion in (vista.precios_topes, vista.guardar_precio, vista.eliminar_precio, vista.cargar_precios_base,
                        vista.buscar_ambito, vista.guardar_tope, vista.eliminar_tope):
            self.assertEqual(self.llamar(funcion, {}, self.comun)[0], 403, funcion.__name__)
        self.assertFalse(PrecioModeloIA.objects.exists())

    def test_guardar_precio_y_actualizar_sin_duplicar(self):
        self.assertFalse(self.llamar(vista.guardar_precio, {'modelo': 'Mi-Modelo', 'precio_entrada': '0.15',
                                                              'precio_salida': '0,6', 'suscripcion': 'on'})[1]['error'])
        fila = PrecioModeloIA.objects.get()
        self.assertEqual((float(fila.precio_entrada), float(fila.precio_salida), fila.suscripcion), (0.15, 0.6, True))
        self.llamar(vista.guardar_precio, {'modelo': 'mi-modelo', 'precio_entrada': '1', 'precio_salida': '2'})
        self.assertEqual(PrecioModeloIA.objects.filter(status=True).count(), 1)
        self.assertEqual(float(PrecioModeloIA.objects.get().precio_entrada), 1.0)
        self.assertFalse(PrecioModeloIA.objects.get().suscripcion)

    def test_el_precio_guardado_se_aplica_de_inmediato(self):
        costos_ia.costo_usd('modelo-propio', 1, 1)
        self.llamar(vista.guardar_precio, {'modelo': 'modelo-propio', 'precio_entrada': '4', 'precio_salida': '0'})
        self.assertAlmostEqual(costos_ia.costo_usd('modelo-propio', 1_000_000, 0), 4.0)

    def test_precios_invalidos(self):
        base = {'modelo': 'm', 'precio_entrada': '1', 'precio_salida': '1'}
        for cambio in ({'precio_entrada': '-1'}, {'precio_salida': 'abc'}, {'precio_entrada': '0.12345'},
                       {'precio_entrada': '10001'}, {'precio_salida': 'NaN'}, {'precio_salida': 'Infinity'},
                       {'modelo': ''}, {'modelo': '<script>'}, {'modelo': 'x' * 101}, {'notas': 'n' * 256}):
            self.assertTrue(self.llamar(vista.guardar_precio, {**base, **cambio})[1]['error'], cambio)
        self.assertFalse(PrecioModeloIA.objects.exists())

    def test_quitar_y_cargar_precios_actuales(self):
        self.llamar(vista.guardar_precio, {'modelo': 'gpt-4o-mini', 'precio_entrada': '9', 'precio_salida': '9'})
        codigo, cuerpo = self.llamar(vista.cargar_precios_base, {})
        self.assertFalse(cuerpo['error'])
        self.assertEqual(PrecioModeloIA.objects.filter(status=True).count(), len(costos_ia.PRECIOS_USD_POR_MILLON))
        self.assertEqual(float(PrecioModeloIA.objects.get(modelo='gpt-4o-mini').precio_entrada), 9.0)
        self.llamar(vista.cargar_precios_base, {})
        self.assertEqual(PrecioModeloIA.objects.filter(status=True).count(), len(costos_ia.PRECIOS_USD_POR_MILLON))
        pk = PrecioModeloIA.objects.get(modelo='gpt-4o-mini').pk
        self.assertFalse(self.llamar(vista.eliminar_precio, {'pk': str(pk)})[1]['error'])
        self.assertAlmostEqual(costos_ia.costo_usd('gpt-4o-mini', 1_000_000, 0), 0.15)
        self.assertTrue(self.llamar(vista.eliminar_precio, {'pk': 'abc'})[1]['error'])

    def test_buscar_expone_solo_id_y_nombre(self):
        self.agente('Ventas Quito')
        _, cuerpo = self.llamar(vista.buscar_ambito, {'tipo': 'agente', 'q': 'quito'})
        self.assertEqual([set(f) for f in cuerpo['resultados']], [{'id', 'nombre'}])
        _, cuerpo = self.llamar(vista.buscar_ambito, {'tipo': 'cliente', 'q': 'empresa'})
        self.assertEqual({f['nombre'] for f in cuerpo['resultados']}, {'Empresa Demo', 'Otra Empresa'})
        self.assertNotIn('secreto.com', json.dumps(cuerpo))
        for datos in ({'tipo': 'otro', 'q': 'ab'}, {'tipo': 'agente', 'q': 'a'}, {'tipo': 'agente'}):
            self.assertTrue(self.llamar(vista.buscar_ambito, datos)[1]['error'], datos)

    def test_guardar_tope_de_cliente_y_de_agente(self):
        agente = self.agente('A')
        self.assertFalse(self.llamar(vista.guardar_tope, {'tipo': 'cliente', 'objetivo': str(self.perfil.pk),
                                                           'tope_tokens': '1000', 'periodo': 'mes'})[1]['error'])
        self.assertFalse(self.llamar(vista.guardar_tope, {'tipo': 'agente', 'objetivo': str(agente.pk),
                                                           'tope_tokens': '50', 'periodo': 'dia'})[1]['error'])
        self.llamar(vista.guardar_tope, {'tipo': 'cliente', 'objetivo': str(self.perfil.pk), 'tope_tokens': '2000',
                                          'periodo': 'mes', 'activo': 'off'})
        topes = TopeConsumoIA.objects.filter(status=True)
        self.assertEqual(topes.count(), 2)
        cliente = topes.get(perfil=self.perfil)
        self.assertEqual((cliente.tope_tokens, cliente.activo), (2000, False))

    def test_topes_invalidos(self):
        base = {'tipo': 'cliente', 'objetivo': str(self.perfil.pk), 'tope_tokens': '10', 'periodo': 'mes'}
        for cambio in ({'tipo': 'otro'}, {'periodo': 'semana'}, {'tope_tokens': '0'}, {'tope_tokens': '-5'},
                       {'tope_tokens': 'diez'}, {'tope_tokens': '1.5'}, {'tope_tokens': str(10 ** 14)},
                       {'objetivo': '999999'}, {'objetivo': 'x'}, {'objetivo': ''}):
            self.assertTrue(self.llamar(vista.guardar_tope, {**base, **cambio})[1]['error'], cambio)
        self.assertFalse(TopeConsumoIA.objects.exists())

    def test_quitar_tope(self):
        tope = TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=5)
        self.assertFalse(self.llamar(vista.eliminar_tope, {'pk': str(tope.pk)})[1]['error'])
        tope.refresh_from_db()
        self.assertFalse(tope.status)
        self.assertTrue(self.llamar(vista.eliminar_tope, {'pk': str(tope.pk)})[1]['error'])

    def test_el_html_lleva_csrf_botones_rellenos_y_ningun_dato_sensible(self):
        self.agente('Ventas')
        PrecioModeloIA.objects.create(modelo='m1', precio_entrada=1)
        TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=5)
        peticion = self.post(self.admin, {})
        peticion.META['CSRF_COOKIE'] = 'x' * 64
        with mock.patch.object(vista, 'log'):
            html = json.loads(vista.precios_topes(peticion).content)['html']
        self.assertIn('name="csrfmiddlewaretoken"', html)
        self.assertNotIn('btn-outline', html)
        self.assertNotIn('secreto.com', html)
        self.assertIn('Empresa Demo', html)
        self.assertNotIn('<form class="cia-pt-form" method="post" id="ciaPr', html.split('<tbody>')[0])


class PantallaTest(Base):
    def cliente_http(self, usuario, perfil, **kwargs):
        cliente = Client(**kwargs)
        cliente.force_login(usuario)
        sesion = cliente.session
        sesion['perfil_activo'] = perfil
        sesion.save()
        return cliente

    def test_post_sin_csrf_se_rechaza(self):
        cliente = self.cliente_http(self.admin, 'administrativo', enforce_csrf_checks=True)
        respuesta = cliente.post('/crm/centro-ia/', {'action': 'guardar_precio', 'modelo': 'm'})
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(PrecioModeloIA.objects.exists())

    def test_perfil_normal_no_guarda(self):
        cliente = self.cliente_http(self.comun, 'cliente')
        for accion in vista_acciones():
            self.assertEqual(cliente.post('/crm/centro-ia/', {'action': accion, 'modelo': 'm'}).status_code, 403, accion)
        self.assertFalse(PrecioModeloIA.objects.exists())

    def test_administrador_guarda_por_la_pantalla(self):
        cliente = self.cliente_http(self.admin, 'administrativo')
        ok = cliente.post('/crm/centro-ia/', {'action': 'guardar_precio', 'modelo': 'm', 'precio_entrada': '1',
                                               'precio_salida': '2'}).json()
        self.assertFalse(ok['error'], ok)
        self.assertEqual(PrecioModeloIA.objects.get().modelo, 'm')
        parcial = cliente.post('/crm/centro-ia/', {'action': 'precios_topes'}).json()
        self.assertIn('Precios de modelos', parcial['html'])


def vista_acciones():
    from crm.view_centro_ia import ACCIONES_PRECIOS
    return ACCIONES_PRECIOS
