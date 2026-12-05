"""Pruebas de los topes de IA por clave y globales (crm/topes_ia.py, ApiKeyIA y el formulario de keys).
Base SQLite en memoria (fastchatdj.ajustes_prueba_memoria): aplica la migración 0069."""
import os
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.exceptions import ValidationError  # noqa: E402
from django.db import connection  # noqa: E402
from django.db.migrations.recorder import MigrationRecorder  # noqa: E402
from django.test import Client, RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import topes_ia  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA  # noqa: E402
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
    return Usuario.objects.create(username=nombre, first_name=nombre.title(), email=f'{nombre}@ejemplo.com', **extra)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('jefe', is_superuser=True, is_staff=True)
        cls.cliente = crear_usuario('cliente', is_staff=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.admin)
        cls.otro_perfil = PerfilNegocioIA.objects.create(usuario=cls.cliente)

    def setUp(self):
        cache.clear()

    def clave(self, alias, perfil=None, **extra):
        return ApiKeyIA.objects.create(perfil=perfil or self.perfil, descripcion=f'sk-{alias}', alias=alias, proveedor=3,
                                       **extra)

    def consumo(self, clave, tokens, hace=timedelta(0), conversacion=None):
        c = ConsumoTokenIA.objects.create(apikey=clave, tokens_total=tokens, conversacion=conversacion)
        ConsumoTokenIA.objects.filter(pk=c.pk).update(fecha=AHORA - hace)

    def agente(self, *claves):
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Agente de prueba')
        agente.apikey.set(claves)
        return agente

    def parametro(self, clave, valor):
        ParametroSistema.objects.update_or_create(clave=clave, defaults={
            'etiqueta': clave, 'grupo': 'limites', 'tipo': 'entero', 'valor': str(valor), 'valor_default': '0'})
        cache.clear()


class MigracionTest(Base):
    def test_0069_aplicada_con_las_tres_columnas(self):
        self.assertIn(('crm', '0069_apikeyia_tope_respaldo'), MigrationRecorder(connection).applied_migrations())
        with connection.cursor() as cursor:
            columnas = {c.name: c for c in connection.introspection.get_table_description(cursor, 'crm_apikeyia')}
        for nombre in ('tope_tokens', 'tope_periodo', 'clave_respaldo_id'):
            self.assertIn(nombre, columnas)
        self.assertTrue(columnas['tope_tokens'].null_ok)
        self.assertTrue(columnas['clave_respaldo_id'].null_ok)

    def test_valores_por_defecto_no_cambian_el_comportamiento(self):
        clave = self.clave('a')
        self.assertIsNone(clave.tope_tokens)
        self.assertEqual(clave.tope_periodo, 'mes')
        self.assertIsNone(clave.clave_respaldo)
        self.assertFalse(topes_ia.clave_agotada(clave, AHORA))


class TopesPorClaveTest(Base):
    def test_tope_por_dia_solo_cuenta_hoy(self):
        clave = self.clave('a', tope_tokens=1000, tope_periodo='dia')
        self.consumo(clave, 900, hace=timedelta(days=1))
        self.consumo(clave, 400)
        self.assertFalse(topes_ia.clave_agotada(clave, AHORA))
        cache.clear()
        self.consumo(clave, 600)
        self.assertTrue(topes_ia.clave_agotada(clave, AHORA))

    def test_tope_por_mes_cuenta_desde_el_dia_uno(self):
        clave = self.clave('a', tope_tokens=1000, tope_periodo='mes')
        self.consumo(clave, 700, hace=timedelta(days=10))
        self.consumo(clave, 400, hace=timedelta(days=30))
        self.assertFalse(topes_ia.clave_agotada(clave, AHORA))
        cache.clear()
        self.consumo(clave, 300, hace=timedelta(days=5))
        self.assertTrue(topes_ia.clave_agotada(clave, AHORA))

    def test_sin_tope_o_tope_cero_nunca_se_agota(self):
        for tope in (None, 0):
            clave = self.clave(f'a{tope}', tope_tokens=tope)
            self.consumo(clave, 10 ** 9)
            self.assertFalse(topes_ia.clave_agotada(clave, AHORA))

    def test_el_consumo_se_guarda_en_cache_corta(self):
        clave = self.clave('a', tope_tokens=100)
        self.consumo(clave, 50)
        self.assertEqual(topes_ia.consumo_de_clave(clave, AHORA), 50)
        self.consumo(clave, 80)
        self.assertEqual(topes_ia.consumo_de_clave(clave, AHORA), 50)
        cache.clear()
        self.assertEqual(topes_ia.consumo_de_clave(clave, AHORA), 130)


class _RelojEnAhora(datetime):
    """`datetime.now()` de `crm.topes_ia` fijo en AHORA: `apikey_activa()` no recibe la hora y los consumos de la
    prueba están en AHORA; con el reloj real, al cambiar de día o de mes dejan de contar."""

    @classmethod
    def now(cls, tz=None):
        return AHORA


def reloj_en_ahora():
    return mock.patch('crm.topes_ia.datetime', _RelojEnAhora)


class ClavesParaTest(Base):
    def test_orden_por_defecto_primero_y_luego_la_mas_vieja(self):
        a, b, c = self.clave('a'), self.clave('b'), self.clave('c', es_default=True)
        self.assertEqual([k.alias for k in topes_ia.claves_para(self.agente(a, b, c), AHORA)], ['c', 'a', 'b'])

    def test_salta_la_agotada_y_entra_su_respaldo(self):
        respaldo = self.clave('respaldo')
        principal = self.clave('principal', tope_tokens=100, clave_respaldo=respaldo)
        self.consumo(principal, 500)
        agente = self.agente(principal)
        self.assertEqual([k.alias for k in topes_ia.claves_para(agente, AHORA)], ['respaldo'])
        with reloj_en_ahora():
            self.assertEqual(agente.apikey_activa().alias, 'respaldo')

    def test_con_cupo_el_respaldo_va_despues_de_la_principal(self):
        respaldo = self.clave('respaldo')
        principal = self.clave('principal', tope_tokens=100, clave_respaldo=respaldo)
        self.assertEqual([k.alias for k in topes_ia.claves_para(self.agente(principal), AHORA)], ['principal', 'respaldo'])

    def test_cadena_de_respaldos_y_agotada_sin_salida(self):
        c = self.clave('c')
        b = self.clave('b', tope_tokens=10, clave_respaldo=c)
        a = self.clave('a', tope_tokens=10, clave_respaldo=b)
        for clave in (a, b):
            self.consumo(clave, 50)
        self.assertEqual([k.alias for k in topes_ia.claves_para(self.agente(a), AHORA)], ['c'])
        self.consumo(c, 1)
        solo = self.clave('solo', tope_tokens=5)
        self.consumo(solo, 9)
        agente = self.agente(solo)
        self.assertEqual(topes_ia.claves_para(agente, AHORA), [])
        with reloj_en_ahora():
            self.assertIsNone(agente.apikey_activa())

    def test_un_ciclo_guardado_a_mano_no_cuelga_ni_repite(self):
        a, b = self.clave('a'), self.clave('b')
        ApiKeyIA.objects.filter(pk=a.pk).update(clave_respaldo=b)
        ApiKeyIA.objects.filter(pk=b.pk).update(clave_respaldo=a)
        self.assertEqual(sorted(k.alias for k in topes_ia.claves_para(self.agente(a), AHORA)), ['a', 'b'])

    def test_respaldo_inactivo_no_responde(self):
        respaldo = self.clave('respaldo', estado=False)
        principal = self.clave('principal', tope_tokens=1, clave_respaldo=respaldo)
        self.consumo(principal, 10)
        self.assertEqual(topes_ia.claves_para(self.agente(principal), AHORA), [])

    def test_clave_disponible_para_el_servicio_web(self):
        respaldo = self.clave('respaldo')
        principal = self.clave('principal', tope_tokens=1, clave_respaldo=respaldo)
        self.assertEqual(topes_ia.clave_disponible(principal, AHORA), principal)
        self.consumo(principal, 10)
        cache.clear()
        self.assertEqual(topes_ia.clave_disponible(principal, AHORA), respaldo)


class ValidacionRespaldoTest(Base):
    def problema(self, clave, respaldo):
        clave.clave_respaldo = respaldo
        return clave.problema_respaldo()

    def test_reglas(self):
        a, b, c, d, e = (self.clave(x) for x in 'abcde')
        self.assertIn('propio respaldo', self.problema(a, a))
        b.clave_respaldo = a
        b.save()
        self.assertIn('ciclo', self.problema(a, b))
        a.refresh_from_db()
        self.assertEqual(self.problema(c, a), '')
        c.clave_respaldo = a
        c.save()
        d.clave_respaldo = c
        d.save()
        a.clave_respaldo = self.clave('x')
        a.save()
        self.assertIn('máximo', self.problema(e, d))
        ajena = self.clave('ajena', perfil=self.otro_perfil)
        self.assertIn('misma organización', self.problema(self.clave('f'), ajena))
        global_ = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-g', alias='g', proveedor=3)
        self.assertEqual(self.problema(self.clave('h'), global_), '')
        self.assertIn('activa', self.problema(self.clave('i'), self.clave('inactiva', estado=False)))

    def test_clean_del_modelo_rechaza_el_ciclo(self):
        a = self.clave('a')
        b = self.clave('b', clave_respaldo=a)
        a.clave_respaldo = b
        with self.assertRaises(ValidationError):
            a.clean()


class TopesGlobalesTest(Base):
    def test_cero_es_sin_limite(self):
        clave = self.clave('a')
        self.consumo(clave, 10 ** 9)
        self.assertFalse(topes_ia.evaluar_topes(self.agente(clave), ahora=AHORA).cortar)

    def test_corta_por_tope_diario_y_mensual(self):
        clave = self.clave('a')
        agente = self.agente(clave)
        self.consumo(clave, 500)
        self.parametro('tope_tokens_diario', 500)
        resultado = topes_ia.evaluar_topes(agente, ahora=AHORA)
        self.assertEqual((resultado.cortar, resultado.codigo), (True, 'tope_diario'))
        self.parametro('tope_tokens_diario', 0)
        self.parametro('tope_tokens_mensual', 400)
        self.assertEqual(topes_ia.evaluar_topes(agente, ahora=AHORA).codigo, 'tope_mensual')
        self.parametro('tope_tokens_mensual', 501)
        self.assertFalse(topes_ia.evaluar_topes(agente, ahora=AHORA).cortar)

    def test_anti_rafaga_por_conversacion(self):
        clave = self.clave('a')
        conversacion = SimpleNamespace(id=None)
        with mock.patch('crm.models.ConsumoTokenIA.objects') as objetos:
            objetos.filter.return_value.count.return_value = 3
            self.parametro('anti_rafaga_mensajes_minuto', 3)
            conversacion = SimpleNamespace(id=7)
            self.assertEqual(topes_ia.evaluar_topes(self.agente(clave), conversacion, AHORA).codigo, 'anti_rafaga')
            objetos.filter.return_value.count.return_value = 2
            self.assertFalse(topes_ia.evaluar_topes(self.agente(clave), conversacion, AHORA).cortar)

    def test_aviso_de_consumo_alto_no_corta_y_avisa_una_vez(self):
        clave = self.clave('a')
        self.consumo(clave, 900)
        self.parametro('alerta_saldo_bajo_tokens', 500)
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True) as avisar:
            for _ in range(3):
                self.assertFalse(topes_ia.evaluar_topes(self.agente(clave), ahora=AHORA).cortar)
        self.assertEqual(avisar.call_count, 1)

    def test_corta_si_todas_las_claves_del_agente_estan_agotadas(self):
        clave = self.clave('a', tope_tokens=10)
        self.consumo(clave, 99)
        self.assertEqual(topes_ia.evaluar_topes(self.agente(clave), ahora=AHORA).codigo, 'claves_agotadas')

    def test_agente_sin_claves_no_es_un_corte_por_tope(self):
        self.assertFalse(topes_ia.evaluar_topes(self.agente(), ahora=AHORA).cortar)


class CorteTest(Base):
    def conversacion(self):
        return mock.MagicMock(id=5, ai_activo=True)

    def test_pasa_a_humano_pausa_la_ia_y_avisa_una_sola_vez(self):
        resultado = topes_ia.ResultadoTopes(True, 'tope_diario', 'Tope.', '20261118')
        conversacion = self.conversacion()
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True) as avisar, \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value='asesor') as asignar:
            self.assertEqual(topes_ia.pasar_a_humano(resultado, conversacion), 'asesor')
            topes_ia.pasar_a_humano(resultado, self.conversacion())
        self.assertEqual(asignar.call_count, 2)
        asignar.assert_called_with(mock.ANY, motivo='tope_ia', pausar_ia=True)
        self.assertEqual(avisar.call_count, 1)
        self.assertFalse(conversacion.ai_activo)
        conversacion.save.assert_called_with(update_fields=['ai_activo'])

    def test_un_periodo_nuevo_vuelve_a_avisar(self):
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True) as avisar, \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value=None):
            topes_ia.pasar_a_humano(topes_ia.ResultadoTopes(True, 'tope_diario', 'x', '20261118'), self.conversacion())
            topes_ia.pasar_a_humano(topes_ia.ResultadoTopes(True, 'tope_diario', 'x', '20261119'), self.conversacion())
        self.assertEqual(avisar.call_count, 2)

    def test_sin_corte_no_hace_nada(self):
        with mock.patch('crm.helpers_asignacion.auto_asignar_agente') as asignar:
            self.assertIsNone(topes_ia.pasar_a_humano(topes_ia.SIN_CORTE, self.conversacion()))
        asignar.assert_not_called()


class FallosTest(Base):
    def test_parametro_no_numerico_o_negativo_es_cero(self):
        self.parametro('tope_tokens_diario', 'abc')
        self.assertEqual(topes_ia._parametro('tope_tokens_diario'), 0)
        self.parametro('tope_tokens_diario', -5)
        self.assertEqual(topes_ia._parametro('tope_tokens_diario'), 0)
        clave = self.clave('a')
        self.consumo(clave, 10 ** 6)
        self.assertFalse(topes_ia.evaluar_topes(self.agente(clave), ahora=AHORA).cortar)

    def test_si_la_base_falla_no_se_corta(self):
        clave = self.clave('a')
        self.consumo(clave, 500)
        self.parametro('tope_tokens_diario', 100)
        with mock.patch.object(topes_ia, 'consumo_de_plataforma', side_effect=RuntimeError('base caída')), \
                self.assertLogs('crm.topes_ia', 'ERROR'):
            resultado = topes_ia.evaluar_topes(self.agente(clave), ahora=AHORA)
        self.assertEqual(resultado, topes_ia.SIN_CORTE)

    def test_si_la_cache_falla_las_claves_siguen_como_antes(self):
        a, b = self.clave('a'), self.clave('b', es_default=True, tope_tokens=1)
        agente = self.agente(a, b)
        with mock.patch.object(topes_ia.cache, 'get', side_effect=RuntimeError('caché caída')), \
                self.assertLogs('crm.topes_ia', 'ERROR'):
            claves = topes_ia.claves_para(agente, AHORA)
            self.assertEqual([k.alias for k in claves], ['b', 'a'])
            self.assertEqual(agente.apikey_activa().alias, 'b')
            self.assertFalse(topes_ia.evaluar_topes(agente, ahora=AHORA).cortar)

    def test_clave_disponible_falla_abierto(self):
        clave = self.clave('a', tope_tokens=1)
        with mock.patch.object(topes_ia, '_usable', side_effect=RuntimeError('x')), self.assertLogs('crm.topes_ia', 'ERROR'):
            self.assertEqual(topes_ia.clave_disponible(clave, AHORA), clave)

    def test_evaluar_reutiliza_las_claves_recibidas(self):
        clave = self.clave('a')
        agente = self.agente(clave)
        with mock.patch.object(topes_ia, 'claves_para') as calculo:
            self.assertFalse(topes_ia.evaluar_topes(agente, ahora=AHORA, claves=[clave]).cortar)
            self.assertTrue(topes_ia.evaluar_topes(agente, ahora=AHORA, claves=[]).cortar)
        calculo.assert_not_called()

    def test_aviso_fallido_no_queda_marcado_y_el_exitoso_si(self):
        resultado = topes_ia.ResultadoTopes(True, 'tope_diario', 'x', '20261118')
        with mock.patch('whatsapp.trazas.notificar_superusers_error', side_effect=[False, True, True]) as avisar, \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value=None):
            for _ in range(3):
                topes_ia.pasar_a_humano(resultado, mock.MagicMock(id=1, ai_activo=True))
        self.assertEqual(avisar.call_count, 2)


class FlujoWhatsAppTest(Base):
    def setUp(self):
        super().setUp()
        parche = mock.patch.object(topes_ia, 'datetime')
        parche.start().now.return_value = AHORA
        self.addCleanup(parche.stop)

    def conversacion(self):
        return mock.MagicMock(id=9, ai_activo=True)

    def test_sin_topes_devuelve_las_claves_y_no_corta(self):
        a, b = self.clave('a'), self.clave('b')
        claves, corte = topes_ia.claves_o_corte(self.agente(a, b), self.conversacion())
        self.assertEqual(([k.alias for k in claves], corte.cortar), (['a', 'b'], False))

    def test_corte_por_tope_global_pasa_a_humano_y_no_hay_claves(self):
        clave = self.clave('a')
        self.consumo(clave, 900)
        self.parametro('tope_tokens_diario', 100)
        conversacion = self.conversacion()
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True) as avisar, \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value='asesor') as asignar:
            claves, corte = topes_ia.claves_o_corte(self.agente(clave), conversacion)
        self.assertEqual((claves, corte.cortar, corte.codigo), ([], True, 'tope_diario'))
        asignar.assert_called_once_with(conversacion, motivo='tope_ia', pausar_ia=True)
        avisar.assert_called_once()
        self.assertFalse(conversacion.ai_activo)

    def test_principal_agotada_usa_el_respaldo(self):
        respaldo = self.clave('respaldo')
        principal = self.clave('principal', tope_tokens=100, clave_respaldo=respaldo)
        self.consumo(principal, 500)
        claves, corte = topes_ia.claves_o_corte(self.agente(principal), self.conversacion())
        self.assertEqual(([k.alias for k in claves], corte.cortar), (['respaldo'], False))

    def test_todas_agotadas_corta_con_claves_agotadas(self):
        clave = self.clave('solo', tope_tokens=5)
        self.consumo(clave, 50)
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True), \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value=None):
            claves, corte = topes_ia.claves_o_corte(self.agente(clave), self.conversacion())
        self.assertEqual((claves, corte.codigo), ([], 'claves_agotadas'))

    def test_un_fallo_del_calculo_no_corta_y_devuelve_las_claves_activas(self):
        a, b = self.clave('a'), self.clave('b', es_default=True)
        with mock.patch.object(topes_ia, 'claves_para', side_effect=RuntimeError('x')), \
                self.assertLogs('crm.topes_ia', 'ERROR'):
            claves, corte = topes_ia.claves_o_corte(self.agente(a, b), self.conversacion())
        self.assertEqual(([k.alias for k in claves], corte.cortar), (['b', 'a'], False))

    def test_un_fallo_en_el_paso_a_humano_igual_corta(self):
        clave = self.clave('a')
        self.consumo(clave, 900)
        self.parametro('tope_tokens_diario', 100)
        with mock.patch.object(topes_ia, 'pasar_a_humano', side_effect=RuntimeError('x')), \
                self.assertLogs('crm.topes_ia', 'ERROR'):
            claves, corte = topes_ia.claves_o_corte(self.agente(clave), self.conversacion())
        self.assertEqual((claves, corte.cortar), ([], True))

    def test_procesar_mensaje_usa_la_integracion_y_no_envia_el_aviso_de_sin_keys_en_un_corte(self):
        import inspect
        from whatsapp import procesar_mensaje
        fuente = inspect.getsource(procesar_mensaje)
        self.assertIn('_keys_activas_qs, _corte_tope = claves_o_corte(agente, conversation)', fuente)
        self.assertIn('if not _keys_activas_qs and not _corte_tope.cortar:', fuente)
        self.assertNotIn('agente.apikey.filter(estado=True, status=True)\n                if not _keys_activas_qs.exists()', fuente)


class FormularioTest(Base):
    DATOS = {'alias': 'Nueva', 'proveedor': '3', 'modelo': '', 'descripcion': 'sk-nueva', 'estado': 'on',
             'tope_tokens': '5000', 'tope_periodo': 'dia', 'base_url': ''}

    def formulario(self, datos=None, **extra):
        from crm.forms import ApiKeyIAForm
        peticion = RequestFactory().post('/crm/centro-ia/')
        peticion.user = self.admin
        form = ApiKeyIAForm({**self.DATOS, **(datos or {})}, request=peticion, **extra)
        form.instance.perfil = self.perfil
        return form

    def test_guarda_tope_periodo_y_respaldo(self):
        respaldo = self.clave('respaldo')
        form = self.formulario({'clave_respaldo': str(respaldo.pk)})
        self.assertTrue(form.is_valid(), form.errors)
        clave = form.save()
        self.assertEqual((clave.tope_tokens, clave.tope_periodo, clave.clave_respaldo), (5000, 'dia', respaldo))

    def test_tope_vacio_significa_sin_tope(self):
        form = self.formulario({'tope_tokens': ''})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.save().tope_tokens)

    def test_valores_invalidos(self):
        for campo, valor in (('tope_tokens', '-1'), ('tope_tokens', 'abc'), ('tope_periodo', 'semana')):
            self.assertIn(campo, self.formulario({campo: valor}).errors, (campo, valor))

    def test_respaldo_de_otra_organizacion_no_es_elegible(self):
        ajena = self.clave('ajena', perfil=self.otro_perfil)
        self.assertIn('clave_respaldo', self.formulario({'clave_respaldo': str(ajena.pk)}).errors)

    def test_respaldo_con_ciclo_se_rechaza(self):
        a = self.clave('a')
        b = self.clave('b', clave_respaldo=a)
        from crm.forms import ApiKeyIAForm
        peticion = RequestFactory().post('/crm/centro-ia/')
        peticion.user = self.admin
        form = ApiKeyIAForm({**self.DATOS, 'alias': 'a', 'descripcion': a.descripcion, 'clave_respaldo': str(b.pk)},
                            instance=a, request=peticion)
        form.instance.perfil = self.perfil
        self.assertIn('ciclo', ' '.join(form.errors.get('clave_respaldo', [])))

    def test_el_selector_no_ofrece_la_propia_clave_ni_claves_ajenas(self):
        propia = self.clave('propia')
        self.clave('ajena', perfil=self.otro_perfil)
        from crm.forms import ApiKeyIAForm
        peticion = RequestFactory().post('/crm/centro-ia/')
        peticion.user = self.admin
        form = ApiKeyIAForm(instance=propia, request=peticion)
        self.assertEqual(list(form.fields['clave_respaldo'].queryset), [])
        self.assertNotIn('sk-', ' '.join(form.fields['clave_respaldo'].label_from_instance(k) for k in ApiKeyIA.objects.all()))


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
        respuesta = cliente.post('/crm/centro-ia/', {'action': 'guardar_key', **FormularioTest.DATOS})
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(ApiKeyIA.objects.filter(alias='Nueva').exists())

    def test_perfil_normal_no_guarda_keys(self):
        cliente = self.cliente_http(self.cliente, 'cliente')
        respuesta = cliente.post('/crm/centro-ia/', {'action': 'guardar_key', **FormularioTest.DATOS})
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(ApiKeyIA.objects.filter(alias='Nueva').exists())

    def test_administrador_guarda_y_la_validacion_devuelve_errores_por_campo(self):
        cliente = self.cliente_http(self.admin, 'administrativo')
        ok = cliente.post('/crm/centro-ia/', {'action': 'guardar_key', **FormularioTest.DATOS}).json()
        self.assertFalse(ok['error'], ok)
        self.assertEqual(ApiKeyIA.objects.get(alias='Nueva').tope_tokens, 5000)
        mal = cliente.post('/crm/centro-ia/', {'action': 'guardar_key', **FormularioTest.DATOS, 'tope_tokens': '-5',
                                                'alias': 'Otra', 'descripcion': 'sk-otra'}).json()
        self.assertTrue(mal['error'])
        self.assertIn('tope_tokens', mal['form'][0])
