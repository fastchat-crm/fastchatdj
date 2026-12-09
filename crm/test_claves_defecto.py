"""Pruebas de las claves de IA por defecto (crm/claves_defecto.py, crm/view_centro_ia_claves.py, crm/topes_ia.py,
crm/ia_config.resolver_key_default). Base SQLite en memoria (fastchatdj.ajustes_prueba_memoria). Las claves son falsas."""
import json
import logging
import os
import time
from datetime import datetime
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.admin.models import LogEntry  # noqa: E402
from django.core import checks  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import Client, RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import claves_defecto, topes_ia, view_centro_ia_claves as vista  # noqa: E402
from crm.ia_config import resolver_key_default  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA, TopeConsumoIA  # noqa: E402
from seguridad import perfiles  # noqa: E402
from seguridad.models import ParametroSistema  # noqa: E402

_entorno = {}
AHORA = datetime(2026, 11, 18, 15, 0, 0)
SECRETO = 'sk-PRUEBA-FALSA-NO-ES-REAL-0000-wxyz'
SECRETO_IMAGEN = 'sk-PRUEBA-FALSA-IMAGEN-NO-REAL-9999-qrst'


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
        cls.admin = crear_usuario('jefe_cd', is_superuser=True, is_staff=True)
        cls.comun = crear_usuario('comun_cd', is_staff=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.comun, nombre_empresa='Cliente Demo')
        cls.perfil_admin = PerfilNegocioIA.objects.create(usuario=cls.admin, nombre_empresa='Plataforma')

    def setUp(self):
        cache.clear()
        claves_defecto.fijar_corte()

    def global_(self, alias='Plataforma', descripcion=SECRETO, proveedor=7, modelo='deepseek-v4.1-flash', **extra):
        return ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=descripcion, alias=alias,
                                       proveedor=proveedor, modelo=modelo, **extra)

    def propia(self, alias, perfil=None, **extra):
        return ApiKeyIA.objects.create(perfil=perfil or self.perfil, descripcion=f'sk-falsa-{alias}', alias=alias,
                                       proveedor=3, **extra)

    def agente(self, *claves, perfil=None, nombre='Asistente'):
        agente = AgentesIA.objects.create(perfil=perfil or self.perfil, nombre=nombre)
        agente.apikey.set(claves)
        return agente

    def elegir(self, funcion, clave):
        claves_defecto.guardar(funcion, str(clave.pk) if clave is not None else '')
        cache.clear()

    def nivel(self, nivel, perfil=None):
        claves_defecto.guardar('cliente', nivel, (perfil or self.perfil).pk)
        cache.clear()

    def tope_mes(self, perfil=None, tokens=2_000_000):
        return TopeConsumoIA.objects.create(perfil=perfil or self.perfil, tope_tokens=tokens, periodo='mes')

    def consumo(self, clave, tokens, agente=None):
        c = ConsumoTokenIA.objects.create(apikey=clave, agente=agente, tokens_total=tokens)
        ConsumoTokenIA.objects.filter(pk=c.pk).update(fecha=AHORA)

    def post(self, usuario, datos, sesion=None):
        peticion = RequestFactory().post('/crm/centro-ia/', datos)
        peticion._dont_enforce_csrf_checks = True
        peticion.user, peticion.session, peticion._messages = usuario, sesion if sesion is not None else {}, mock.MagicMock()
        return peticion

    def llamar(self, funcion, datos, usuario=None, sesion=None):
        respuesta = funcion(self.post(usuario or self.admin, datos, sesion))
        return respuesta.status_code, json.loads(respuesta.content)


class ResolucionTest(Base):
    def test_sin_parametro_es_lo_de_siempre(self):
        vieja = self.global_('vieja', descripcion='sk-falsa-vieja-000000')
        nueva = self.global_('nueva', descripcion='sk-falsa-nueva-000000')
        self.assertEqual(claves_defecto.clave_por_defecto('general'), resolver_key_default(None))
        self.assertEqual(claves_defecto.clave_por_defecto('general'), nueva)
        self.assertIsNone(claves_defecto.clave_por_defecto('imagenes'))
        self.assertNotEqual(vieja, nueva)

    def test_parametro_valido_gana_a_la_regla_de_siempre(self):
        elegida = self.global_('elegida', descripcion='sk-falsa-elegida-0000')
        self.global_('por_defecto', descripcion='sk-falsa-defecto-0000', es_default=True)
        self.elegir('general', elegida)
        self.assertEqual(claves_defecto.clave_por_defecto('general'), elegida)
        self.assertEqual(claves_defecto.clave_por_defecto(), elegida)
        self.assertEqual(resolver_key_default(None), elegida)

    def test_parametro_invalido_cae_a_la_regla_de_siempre(self):
        respaldo = self.global_('siempre', descripcion='sk-falsa-siempre-0000')
        desactivada = self.global_('desactivada', descripcion='sk-falsa-desact-0000', estado=False)
        borrada = self.global_('borrada', descripcion='sk-falsa-borrada-0000')
        ApiKeyIA.objects.filter(pk=borrada.pk).update(status=False)
        de_cliente = self.propia('de_cliente')
        imagen = self.global_('imagen', descripcion=SECRETO_IMAGEN, proveedor=2, modelo='gemini-2.5-flash-image')
        for elegida in (desactivada, borrada, de_cliente, imagen):
            self.elegir('general', elegida)
            self.assertEqual(claves_defecto.clave_por_defecto('general'), respaldo, elegida.alias)
        for basura in ('999999', 'abc', '-3', ' '):
            ParametroSistema.objects.filter(clave=claves_defecto.PARAMETRO['general']).update(valor=basura)
            cache.clear()
            self.assertEqual(claves_defecto.clave_por_defecto('general'), respaldo, basura)

    def test_clave_eliminada_despues_de_elegirla(self):
        siempre = self.global_('siempre', descripcion='sk-falsa-siempre-0000')
        elegida = self.global_('elegida', descripcion='sk-falsa-elegida-0000')
        self.elegir('general', elegida)
        self.assertEqual(claves_defecto.clave_por_defecto('general'), elegida)
        elegida.delete()
        self.assertEqual(claves_defecto.clave_por_defecto('general'), siempre)

    def test_la_regla_de_siempre_nunca_devuelve_una_clave_de_imagenes(self):
        texto = self.global_('texto', descripcion='sk-falsa-texto-000000')
        self.global_('imagen', descripcion=SECRETO_IMAGEN, proveedor=2, modelo='gemini-2.5-flash-image', es_default=True)
        self.assertEqual(claves_defecto.clave_por_defecto('general'), texto)
        self.assertEqual(resolver_key_default(self.perfil.id), texto)

    def test_el_perfil_con_clave_propia_la_sigue_usando(self):
        propia = self.propia('propia')
        elegida = self.global_('elegida')
        self.elegir('general', elegida)
        self.assertEqual(resolver_key_default(self.perfil.id), propia)
        self.assertEqual(resolver_key_default(self.perfil_admin.id), elegida)
        self.assertEqual(resolver_key_default(self.perfil_admin.id, proveedor=7), elegida)
        otra = self.global_('otra_proveedor', descripcion='sk-falsa-otra-000000', proveedor=2, modelo='gemini-2.5-flash')
        self.assertEqual(resolver_key_default(self.perfil_admin.id, proveedor=2), otra)

    def test_imagenes_solo_con_un_modelo_que_genera_imagenes(self):
        chat = self.global_('chat')
        self.elegir('imagenes', chat)
        self.assertIsNone(claves_defecto.clave_por_defecto('imagenes'))
        imagen = self.global_('imagen', descripcion=SECRETO_IMAGEN, proveedor=2, modelo='gemini-2.5-flash-image')
        self.elegir('imagenes', imagen)
        self.assertEqual(claves_defecto.clave_por_defecto('imagenes'), imagen)
        self.assertEqual(claves_defecto.clave_por_defecto('general'), chat)

    def test_funcion_desconocida(self):
        with self.assertRaises(ValueError):
            claves_defecto.clave_por_defecto('audio')


class FallaAbiertoTest(Base):
    """Un error real de base de datos dentro de la resolución se queda en su propio punto de guardado: la conexión sigue
    sirviendo y se usa la regla de siempre (con el interruptor, «apagado»)."""

    def fallo_real(self, profundidades):
        def lanzar(*args, **kwargs):
            profundidades.append(len(connection.savepoint_ids))
            with connection.cursor() as cursor:
                cursor.execute('SELECT * FROM tabla_que_no_existe')
        return lanzar

    def test_lectura_del_parametro_falla_dentro_de_un_savepoint(self):
        siempre = self.global_('siempre')
        antes = len(connection.savepoint_ids)
        profundidades = []
        with mock.patch.object(ParametroSistema, 'valor_de', side_effect=self.fallo_real(profundidades)), \
                self.assertLogs('crm.claves_defecto', 'ERROR'):
            self.assertEqual(claves_defecto.clave_por_defecto('general'), siempre)
            self.assertEqual(claves_defecto.nivel_cliente(self.perfil.pk), 'apagada')
            self.assertIsNone(claves_defecto.clave_general_para_agente(self.agente(nombre='X')))
        self.assertTrue(profundidades and all(p > antes for p in profundidades), (profundidades, antes))
        self.assertFalse(connection.needs_rollback)
        self.assertEqual(len(connection.savepoint_ids), antes)
        self.assertTrue(ApiKeyIA.objects.exists())

    def test_lectura_de_la_clave_falla_dentro_de_un_savepoint(self):
        siempre = self.global_('siempre')
        self.elegir('general', siempre)
        antes = len(connection.savepoint_ids)
        profundidades = []
        real = ApiKeyIA.objects.filter

        def filtro(*args, **kwargs):
            if kwargs.get('pk') == siempre.pk:
                return self.fallo_real(profundidades)()
            return real(*args, **kwargs)
        with mock.patch.object(ApiKeyIA.objects, 'filter', side_effect=filtro), \
                self.assertLogs('crm.claves_defecto', 'ERROR'):
            self.assertIsNone(claves_defecto.clave_elegida('general'))
        self.assertTrue(profundidades and all(p > antes for p in profundidades), (profundidades, antes))
        self.assertFalse(connection.needs_rollback)
        self.assertTrue(ApiKeyIA.objects.filter(pk=siempre.pk).exists())

    def test_ia_del_cliente_ilegible_mantiene_a_los_agentes_como_hoy(self):
        propia = self.propia('propia')
        self.elegir('general', self.global_('general'))
        self.nivel('texto')
        with mock.patch.object(claves_defecto, '_parametro', side_effect=RuntimeError('caché caída')), \
                self.assertLogs('crm.claves_defecto', 'ERROR'):
            self.assertEqual(topes_ia.claves_para(self.agente(propia), AHORA), [propia])
            self.assertEqual(topes_ia.claves_para(self.agente(nombre='Sin clave'), AHORA), [])


class CapacidadesTest(Base):
    def test_diccionario_de_capacidades(self):
        for modelo in ('gemini-2.5-flash-image', 'gemini-2.5-flash-image-preview', 'image-01', 'image-01-live'):
            self.assertIn('imagenes', claves_defecto.capacidades(modelo), modelo)
        for modelo in ('gemini-2.5-flash', 'deepseek-v4.1-flash', 'gpt-4o-mini', '', None):
            self.assertEqual(claves_defecto.capacidades(modelo), frozenset(), modelo)
        self.assertIn('edita', claves_defecto.capacidades('gemini-2.5-flash-image'))
        self.assertNotIn('edita', claves_defecto.capacidades('image-01'))

    def test_validacion_por_funcion(self):
        chat, imagen = self.global_('chat'), self.global_('img', descripcion=SECRETO_IMAGEN, modelo='image-01')
        self.assertEqual(claves_defecto.problema(chat, 'general'), '')
        self.assertIn('no genera imágenes', claves_defecto.problema(chat, 'imagenes'))
        self.assertEqual(claves_defecto.problema(imagen, 'imagenes'), '')
        self.assertIn('es de imágenes', claves_defecto.problema(imagen, 'general'))
        self.assertIn('global', claves_defecto.problema(self.propia('p'), 'general'))
        self.assertIn('desactivada', claves_defecto.problema(self.global_('off', estado=False), 'general'))
        self.assertIn('no existe', claves_defecto.problema(None, 'general'))

    def test_ultimos_cuatro_y_nunca_la_clave(self):
        clave = self.global_('chat')
        descripcion = claves_defecto.describir(clave)
        self.assertEqual(descripcion['ultimos'], 'wxyz')
        self.assertNotIn(SECRETO, json.dumps(descripcion))
        corta = self.global_('corta', descripcion='sk-1234')
        self.assertEqual(claves_defecto.describir(corta)['ultimos'], '')


class ClienteTest(Base):
    def setUp(self):
        super().setUp()
        self.general = self.global_('general')
        self.elegir('general', self.general)
        self.tope = self.tope_mes()

    def test_sin_tope_propio_aplica_el_tope_por_defecto(self):
        """Regla nueva (2026-12-07): sin tope propio ya no se corta la clave general; aplica el tope por defecto, que
        cuenta solo lo gastado con las claves de la plataforma. El tope propio manda sobre el por defecto."""
        sin_clave = self.agente(nombre='Sin clave')
        TopeConsumoIA.objects.filter(pk=self.tope.pk).update(status=False)
        self.assertEqual(claves_defecto.tope_del_cliente(self.perfil.pk), (claves_defecto.TOPE_SUGERIDO, 'por_defecto'))
        self.assertEqual(topes_ia.claves_para(sin_clave, AHORA), [self.general])
        self.assertTrue(topes_ia.tiene_claves(sin_clave))
        claves_defecto.guardar('tope', '1000')
        self.consumo(self.general, 400, agente=sin_clave)
        self.consumo(self.propia('propia'), 5000, agente=sin_clave)
        cache.clear()
        with mock.patch.object(topes_ia, 'datetime') as reloj:
            reloj.now.return_value = AHORA
            self.assertEqual(claves_defecto.clave_general_para_agente(sin_clave), self.general)
            self.consumo(self.general, 700, agente=sin_clave)
            cache.clear()
            self.assertIsNone(claves_defecto.clave_general_para_agente(sin_clave))
            self.assertFalse(topes_ia.tiene_claves(sin_clave))
            TopeConsumoIA.objects.filter(pk=self.tope.pk).update(status=True)
            self.assertEqual(claves_defecto.clave_general_para_agente(sin_clave), self.general)
            TopeConsumoIA.objects.filter(pk=self.tope.pk).update(status=False)
            claves_defecto.guardar('tope', '0')
            self.assertEqual(claves_defecto.clave_general_para_agente(sin_clave), self.general)
        with mock.patch.object(claves_defecto, 'tope_mensual', side_effect=RuntimeError('x')), \
                self.assertLogs('crm.claves_defecto', 'ERROR'):
            self.assertIsNone(claves_defecto.clave_general_para_agente(sin_clave))

    def test_cliente_inactivo_o_sin_perfil_nunca_usa_la_clave_de_la_plataforma(self):
        sin_clave = self.agente(nombre='Sin clave')
        self.assertEqual(claves_defecto.clave_general_para_agente(sin_clave), self.general)
        self.assertIsNone(claves_defecto.clave_general_para_agente(mock.MagicMock(perfil_id=None)))
        PerfilNegocioIA.objects.filter(pk=self.perfil.pk).update(status=False)
        cache.clear()
        self.assertIsNone(claves_defecto.clave_general_para_agente(sin_clave))
        PerfilNegocioIA.objects.filter(pk=self.perfil.pk).update(status=True)
        Usuario.objects.filter(pk=self.comun.pk).update(is_active=False)
        cache.clear()
        self.assertIsNone(claves_defecto.clave_general_para_agente(sin_clave))
        Usuario.objects.filter(pk=self.comun.pk).update(is_active=True)
        from django.contrib.auth.models import Group
        from seguridad.invitaciones import GRUPO_INVITADOS
        Group.objects.get_or_create(name=GRUPO_INVITADOS)[0].user_set.add(self.comun)
        cache.clear()
        self.assertIsNone(claves_defecto.clave_general_para_agente(sin_clave))
        self.assertNotIn(self.perfil.pk, claves_defecto.perfiles_encendidos())

    def test_sin_fila_encendida_y_solo_la_fila_apagada_apaga(self):
        """Regla nueva (2026-12-07): sin fila, encendida por defecto (antes: apagada)."""
        sin_fila = self.agente(nombre='Sin fila')
        self.assertEqual(claves_defecto.nivel_cliente(self.perfil.pk), 'completa')
        self.assertIsNone(claves_defecto.nivel_guardado(self.perfil.pk))
        self.assertEqual(topes_ia.claves_para(sin_fila, AHORA), [self.general])
        self.assertTrue(topes_ia.tiene_claves(sin_fila))
        for nivel in ('apagada', 'otra-cosa'):
            self.nivel(nivel)
            propia = self.propia(f'propia{nivel}')
            con_clave, sin_clave = self.agente(propia), self.agente(nombre=f'Sin clave {nivel}')
            self.assertEqual(claves_defecto.nivel_cliente(self.perfil.pk), 'apagada')
            self.assertEqual(topes_ia.claves_para(con_clave, AHORA), [propia])
            self.assertEqual(topes_ia.claves_para(sin_clave, AHORA), [])
            self.assertIsNone(sin_clave.apikey_activa())
            self.assertFalse(topes_ia.tiene_claves(sin_clave))
            self.assertFalse(topes_ia.evaluar_topes(sin_clave, ahora=AHORA).cortar)
            self.assertEqual(topes_ia._claves_activas(sin_clave), [])

    def test_texto_y_completa_suman_la_clave_general_solo_a_ese_cliente(self):
        otro = PerfilNegocioIA.objects.create(usuario=crear_usuario('otro_cl', is_staff=True), nombre_empresa='Otro')
        ajeno = self.agente(perfil=otro, nombre='Ajeno')
        self.nivel('apagada', otro)
        for nivel in ('texto', 'completa'):
            self.nivel(nivel)
            a, b = self.propia(f'a{nivel}'), self.propia(f'b{nivel}', es_default=True)
            self.assertEqual(topes_ia.claves_para(self.agente(a, b), AHORA), [b, a, self.general])
            sin_clave = self.agente(nombre='Sin clave')
            self.assertEqual(topes_ia.claves_para(sin_clave, AHORA), [self.general])
            self.assertEqual(sin_clave.apikey_activa(), self.general)
            self.assertTrue(topes_ia.tiene_claves(sin_clave))
            self.assertEqual(topes_ia.claves_para(ajeno, AHORA), [])
            self.assertEqual(topes_ia.claves_para(self.agente(self.general), AHORA), [self.general])

    def test_encendida_sin_clave_general_elegida_no_cambia_nada(self):
        self.elegir('general', None)
        self.nivel('texto')
        sin_clave = self.agente(nombre='Sin clave')
        self.assertEqual(topes_ia.claves_para(sin_clave, AHORA), [])
        self.assertFalse(topes_ia.tiene_claves(sin_clave))
        self.assertFalse(topes_ia.evaluar_topes(sin_clave, ahora=AHORA).cortar)

    def test_la_clave_general_agotada_pasa_a_su_respaldo_o_corta(self):
        self.nivel('texto')
        ApiKeyIA.objects.filter(pk=self.general.pk).update(tope_tokens=100)
        self.consumo(self.general, 500)
        sin_clave = self.agente(nombre='Sin clave')
        self.assertEqual(topes_ia.claves_para(sin_clave, AHORA), [])
        resultado = topes_ia.evaluar_topes(sin_clave, ahora=AHORA)
        self.assertEqual((resultado.cortar, resultado.codigo), (True, 'claves_agotadas'))
        with mock.patch.object(topes_ia, 'datetime') as reloj, \
                mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True), \
                mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value='asesor') as asignar:
            reloj.now.return_value = AHORA
            conversacion = mock.MagicMock(id=3, ai_activo=True)
            claves, corte = topes_ia.claves_o_corte(sin_clave, conversacion)
        self.assertEqual((claves, corte.codigo), ([], 'claves_agotadas'))
        asignar.assert_called_once_with(conversacion, motivo='tope_ia', pausar_ia=True)
        respaldo = self.global_('respaldo', descripcion='sk-falsa-respaldo-0000')
        ApiKeyIA.objects.filter(pk=self.general.pk).update(clave_respaldo=respaldo)
        cache.clear()
        self.assertEqual(topes_ia.claves_para(sin_clave, AHORA), [respaldo])

    def test_los_topes_por_cliente_y_por_agente_siguen_cortando(self):
        self.nivel('completa')
        sin_clave = self.agente(nombre='Sin clave')
        self.consumo(self.general, 800, agente=sin_clave)
        TopeConsumoIA.objects.filter(pk=self.tope.pk).update(tope_tokens=500)
        resultado = topes_ia.evaluar_topes(sin_clave, ahora=AHORA)
        self.assertEqual((resultado.cortar, resultado.codigo), (True, 'tope_cliente'))
        TopeConsumoIA.objects.filter(perfil=self.perfil).update(tope_tokens=10 ** 9)
        TopeConsumoIA.objects.create(agente=sin_clave, tope_tokens=700, periodo='dia')
        cache.clear()
        self.assertEqual(topes_ia.evaluar_topes(sin_clave, ahora=AHORA).codigo, 'tope_agente')

    def test_si_el_calculo_falla_tambien_entra_la_clave_general(self):
        self.nivel('texto')
        propia = self.propia('propia')
        with mock.patch.object(topes_ia, '_claves_para', side_effect=RuntimeError('x')), \
                self.assertLogs('crm.topes_ia', 'ERROR'):
            self.assertEqual(topes_ia.claves_para(self.agente(propia), AHORA), [propia, self.general])
            self.assertEqual(topes_ia.claves_para(self.agente(nombre='Sin clave'), AHORA), [self.general])

    def test_la_clave_general_desactivada_deja_de_usarse(self):
        self.nivel('texto')
        sin_clave = self.agente(nombre='Sin clave')
        ApiKeyIA.objects.filter(pk=self.general.pk).update(estado=False)
        self.assertEqual(topes_ia.claves_para(sin_clave, AHORA), [])
        self.assertFalse(topes_ia.tiene_claves(sin_clave))

    def test_procesar_mensaje_usa_la_misma_puerta(self):
        import inspect
        from whatsapp import procesar_mensaje
        fuente = inspect.getsource(procesar_mensaje)
        self.assertIn('_ia_activa = bool(session.agente_ia and tiene_claves(session.agente_ia))', fuente)


class ContenidoTest(Base):
    def test_clave_para_contenido_encendida_por_defecto_y_con_el_tope_del_cliente(self):
        """Regla nueva (2026-12-07): sin fila ni tope propio, el contenido usa la clave general (antes: None); la fila
        «apagada» lo corta."""
        self.assertIsNone(claves_defecto.clave_general_para_contenido(self.perfil.pk))
        general = self.global_('general')
        self.elegir('general', general)
        self.assertEqual(claves_defecto.nivel_cliente(self.perfil.pk), 'completa')
        self.assertEqual(claves_defecto.clave_general_para_contenido(self.perfil.pk), general)
        self.nivel('apagada')
        self.assertIsNone(claves_defecto.clave_general_para_contenido(self.perfil.pk))
        self.nivel('texto')
        tope = self.tope_mes()
        self.assertEqual(claves_defecto.clave_general_para_contenido(self.perfil.pk), general)
        self.consumo(general, 900, agente=self.agente(nombre='Contenido'))
        TopeConsumoIA.objects.filter(pk=tope.pk).update(tope_tokens=500)
        cache.clear()
        with mock.patch.object(topes_ia, 'datetime') as reloj:
            reloj.now.return_value = AHORA
            self.assertIsNone(claves_defecto.clave_general_para_contenido(self.perfil.pk))
        ApiKeyIA.objects.filter(pk=general.pk).update(tope_tokens=100)
        TopeConsumoIA.objects.filter(perfil=self.perfil).update(tope_tokens=10 ** 9)
        respaldo = self.global_('respaldo', descripcion='sk-falsa-respaldo-0000')
        ApiKeyIA.objects.filter(pk=general.pk).update(clave_respaldo=respaldo)
        cache.clear()
        with mock.patch.object(topes_ia, 'datetime') as reloj:
            reloj.now.return_value = AHORA
            self.assertEqual(claves_defecto.clave_general_para_contenido(self.perfil.pk), respaldo)


class SinCupoTest(Base):
    def setUp(self):
        super().setUp()
        self.general = self.global_('Plataforma principal')
        self.elegir('general', self.general)
        self.tope_mes()
        self.nivel('texto')

    def test_un_429_dentro_de_un_id_no_es_falta_de_cupo(self):
        class ConCodigo(Exception):
            status_code = 429
        from crm import errores_ia
        for limite_de_ritmo in (ConCodigo('Too Many'), Exception('Error code: 429 - limit')):
            self.assertFalse(topes_ia.es_error_de_cupo(limite_de_ritmo))
            self.assertEqual(errores_ia.clasificar(limite_de_ritmo).clase, errores_ia.RITMO)
        self.assertTrue(topes_ia.es_error_de_cupo(Exception('insufficient_quota')))
        for texto in ('Unexpected response, trace id req_7f429c1', 'request 104291 failed', 'modelo m-a429b no existe'):
            self.assertFalse(topes_ia.es_error_de_cupo(Exception(texto)), texto)
        from crm.view_chat_agente import _clasificar_error_llm
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True) as avisar:
            mensaje, activo, _ = _clasificar_error_llm(Exception('Unexpected response, trace id req_7f429c1'),
                                                       apikey_obj=self.general, modelo_str=self.general.modelo)
        self.assertTrue(activo)
        avisar.assert_not_called()
        self.general.refresh_from_db()
        self.assertTrue(self.general.estado)
        self.assertFalse(topes_ia.sin_cupo(self.general))
        self.assertNotIn('Plataforma principal', mensaje)

    def test_sin_cupo_la_global_no_se_desactiva_queda_en_pausa_y_avisa_solo_al_administrador(self):
        respaldo = self.global_('respaldo', descripcion='sk-falsa-respaldo-0000')
        ApiKeyIA.objects.filter(pk=self.general.pk).update(clave_respaldo=respaldo)
        self.general.refresh_from_db()
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True) as avisar:
            for _ in range(2):
                self.assertEqual(topes_ia.error_de_clave_global(self.general, Exception('429 quota exceeded'), ahora=AHORA),
                                 'sin_cupo')
        self.assertEqual(avisar.call_count, 1)
        self.general.refresh_from_db()
        self.assertTrue(self.general.estado)
        self.assertTrue(topes_ia.sin_cupo(self.general))
        self.assertEqual(topes_ia.claves_para(self.agente(nombre='Sin clave'), AHORA), [respaldo])
        topes_ia.reactivar_clave_global(self.general)
        self.assertFalse(topes_ia.sin_cupo(self.general))

    def test_credencial_rechazada_desactiva_la_global_y_las_de_cliente_siguen_como_hoy(self):
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True):
            self.assertEqual(topes_ia.error_de_clave_global(self.general, Exception('401 invalid api key'), ahora=AHORA),
                             'desactivada')
        self.general.refresh_from_db()
        self.assertFalse(self.general.estado)
        propia = self.propia('propia')
        self.assertFalse(topes_ia.sin_cupo(propia))

    def test_el_chat_de_prueba_no_muestra_proveedor_ni_modelo_de_la_global(self):
        from crm.view_chat_agente import _clasificar_error_llm
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True):
            mensaje, activo, banderas = _clasificar_error_llm(Exception('429 Resource has been exhausted (quota)'),
                                                              apikey_obj=self.general, modelo_str=self.general.modelo)
        texto = json.dumps([mensaje, banderas], ensure_ascii=False)
        for dato in ('Plataforma principal', 'HUAWEI', 'Huawei', 'deepseek', self.general.get_proveedor_display()):
            self.assertNotIn(dato, texto)
        self.assertTrue(activo)
        self.general.refresh_from_db()
        self.assertTrue(self.general.estado)
        propia = self.propia('propia')
        mensaje, activo, _ = _clasificar_error_llm(Exception('429 quota'), apikey_obj=propia, modelo_str='gpt-4o-mini')
        self.assertFalse(activo)

    def test_whatsapp_pasa_las_globales_por_la_pausa_y_el_cliente_recibe_el_texto_generico(self):
        import inspect
        from whatsapp import procesar_mensaje
        fuente = inspect.getsource(procesar_mensaje)
        self.assertIn("registrar_error_de_clave(apikey, ex, origen='whatsapp')", fuente)
        self.assertNotIn('apikey.estado = False', fuente)
        self.assertNotIn('_es_error_api', fuente)
        self.assertNotIn('Error en API Key', fuente)
        generico = "'Lo siento, en este momento no puedo procesar tu consulta. Por favor escribe *reintentar*"
        self.assertIn(generico, fuente)

    def test_reactivar_solo_administrador(self):
        with mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True):
            topes_ia.error_de_clave_global(self.general, Exception('quota'), ahora=AHORA)
        self.assertEqual(self.llamar(vista.reactivar_clave_global, {'pk': str(self.general.pk)}, self.comun)[0], 403)
        self.assertTrue(topes_ia.sin_cupo(self.general))
        with mock.patch.object(vista, 'log') as auditoria:
            estado, r = self.llamar(vista.reactivar_clave_global, {'pk': str(self.general.pk)})
        self.assertFalse(r['error'])
        self.assertFalse(topes_ia.sin_cupo(self.general))
        self.assertNotIn(SECRETO, auditoria.call_args[0][0])


class PreciosFaltantesTest(Base):
    def test_avisa_solo_los_modelos_que_cuentan_cero_sin_fila_de_precio(self):
        from crm.models import PrecioModeloIA
        huawei = self.global_('huawei')
        ollama = self.global_('ollama', descripcion='sk-falsa-ollama-00000', proveedor=5, modelo='qwen3:8b')
        openai = self.propia('openai')
        for clave, modelo in ((huawei, 'deepseek-v4.1-flash'), (ollama, 'deepseek-v3.2'), (openai, 'gpt-4o-mini'),
                              (huawei, 'qwen3-con-precio')):
            ConsumoTokenIA.objects.create(apikey=clave, modelo=modelo, tokens_total=1000)
        PrecioModeloIA.objects.create(modelo='qwen3-con-precio', precio_entrada=0, precio_salida=0, suscripcion=True)
        self.assertEqual([f['modelo'] for f in vista.modelos_sin_precio()], ['deepseek-v4.1-flash'])
        from django.http import JsonResponse
        base = JsonResponse({'error': False, 'html': '<p>precios</p>'})
        con = vista.con_precios_faltantes(self.post(self.admin, {'action': 'precios_topes'}), 'precios_topes', base)
        html = json.loads(con.content)['html']
        self.assertIn('Falta el precio de este modelo', html)
        self.assertIn('value="deepseek-v4.1-flash"', html)
        self.assertNotIn('btn-outline', html)
        self.assertTrue(html.endswith('<p>precios</p>'))
        solo_topes = vista.con_precios_faltantes(self.post(self.admin, {'parte': 'topes'}), 'precios_topes', base)
        self.assertIs(solo_topes, base)
        with mock.patch.object(vista, 'modelos_sin_precio', side_effect=RuntimeError('x')), \
                self.assertLogs('crm.view_centro_ia_claves', 'ERROR'):
            self.assertIs(vista.con_precios_faltantes(self.post(self.admin, {}), 'precios_topes', base), base)


class ImpactoTest(Base):
    def test_conteos_agregados_sin_n_mas_1(self):
        from whatsapp.models import SesionWhatsApp
        otro = PerfilNegocioIA.objects.create(usuario=crear_usuario('otro_cd', is_staff=True), nombre_empresa='Otro')
        a1, a2 = self.agente(nombre='A1'), self.agente(nombre='A2')
        a3 = self.agente(perfil=otro, nombre='A3')
        self.agente(self.propia('viva'), nombre='Con clave')
        self.agente(self.propia('muerta', estado=False), nombre='Con clave muerta')
        AgentesIA.objects.create(perfil=self.perfil, nombre='Borrado', status=False)
        for i, (agente, modo, estado) in enumerate(((a1, 'ia', 'conectado'), (a2, 'hibrido', 'desconectado'),
                                                    (a3, 'ia', 'conectado'), (a1, 'ninguno', 'conectado'))):
            SesionWhatsApp.objects.create(nombre=f'S{i}', session_id=f'sim-{i}', proveedor='meta', agente_ia=agente,
                                          modo_bot=modo, estado=estado)
        with self.assertNumQueries(3):
            impacto = claves_defecto.impacto_en_clientes()
        self.assertEqual(impacto, {'sin_clave': 4, 'con_clave': 1, 'cuentas': 3, 'conectadas': 2, 'clientes': 2})


class VistaTest(Base):
    def setUp(self):
        super().setUp()
        self.general = self.global_('general')
        self.otra = self.global_('otra', descripcion='sk-falsa-otra-clave-1111')
        self.sesion = {}

    def simular(self, cambio, valor, usuario=None, perfil=None):
        datos = {'cambio': cambio, 'valor': valor, 'perfil': str(perfil.pk) if perfil else ''}
        return self.llamar(vista.simular_clave_defecto, datos, usuario, self.sesion)

    def confirmar(self, huella, usuario=None):
        return self.llamar(vista.confirmar_clave_defecto, {'huella': huella}, usuario, self.sesion)

    def test_simular_no_cambia_nada_y_confirmar_aplica_una_sola_vez(self):
        estado, r = self.simular('general', str(self.general.pk))
        self.assertEqual(estado, 200)
        self.assertFalse(r['error'])
        self.assertIn('Esto es lo que va a pasar', r['html'])
        self.assertIsNone(claves_defecto.clave_elegida('general'))
        self.assertFalse(ParametroSistema.objects.filter(clave=claves_defecto.PARAMETRO['general']).exists())
        huella = r['huella']
        self.assertEqual(self.confirmar('otra-huella')[1]['error'], True)
        self.assertIsNone(claves_defecto.clave_elegida('general'))
        estado, r = self.simular('general', str(self.general.pk))
        huella = r['huella']
        with mock.patch.object(vista, 'log') as auditoria:
            estado, r = self.confirmar(huella)
        self.assertEqual((estado, r['error']), (200, False))
        cache.clear()
        self.assertEqual(claves_defecto.clave_elegida('general'), self.general)
        auditoria.assert_called_once()
        self.assertIn('de sin elegir a #', auditoria.call_args[0][0])
        fila = ParametroSistema.objects.get(clave=claves_defecto.PARAMETRO['general'])
        self.assertEqual((fila.grupo, fila.editable, fila.tipo), ('general', False, 'entero'))
        self.assertTrue(self.confirmar(huella)[1]['error'])

    def test_la_huella_vence_y_no_sirve_a_otro_usuario(self):
        otro_admin = crear_usuario('otro_admin_cd', is_superuser=True, is_staff=True)
        huella = self.simular('general', str(self.general.pk))[1]['huella']
        self.assertTrue(self.confirmar(huella, otro_admin)[1]['error'])
        huella = self.simular('general', str(self.general.pk))[1]['huella']
        self.sesion[vista.CLAVE_SESION]['expira'] = time.time() - 1
        self.assertIn('venció', self.confirmar(huella)[1]['message'])
        self.assertIsNone(claves_defecto.clave_elegida('general'))

    def test_si_la_configuracion_cambia_entre_simular_y_confirmar_no_aplica(self):
        huella = self.simular('general', str(self.general.pk))[1]['huella']
        self.elegir('general', self.otra)
        self.assertIn('cambió', self.confirmar(huella)[1]['message'])
        cache.clear()
        self.assertEqual(claves_defecto.clave_elegida('general'), self.otra)

    def test_si_la_clave_se_desactiva_antes_de_confirmar_no_aplica(self):
        huella = self.simular('general', str(self.general.pk))[1]['huella']
        ApiKeyIA.objects.filter(pk=self.general.pk).update(estado=False)
        self.assertIn('desactivada', self.confirmar(huella)[1]['message'])
        self.assertFalse(ParametroSistema.objects.filter(clave=claves_defecto.PARAMETRO['general']).exists())

    def test_validaciones(self):
        imagen = self.global_('imagen', descripcion=SECRETO_IMAGEN, proveedor=2, modelo='gemini-2.5-flash-image')
        casos = (('general', str(self.propia('p').pk), 'global'),
                 ('general', str(self.global_('off', descripcion='sk-falsa-off-000000', estado=False).pk), 'desactivada'),
                 ('general', str(imagen.pk), 'es de imágenes'),
                 ('imagenes', str(self.general.pk), 'no genera imágenes'),
                 ('general', 'x1', 'lista'), ('audio', '1', 'no reconocido'),
                 ('cliente', 'si', 'no válido'), ('tope', 'mucho', 'solo números'), ('tope', '-5', 'solo números'),
                 ('tope', '2.000.000', 'nada que cambiar'), ('general', '', 'nada que cambiar'),
                 ('cliente', 'completa', 'nada que cambiar'))
        for cambio, valor, motivo in casos:
            estado, r = self.simular(cambio, valor, perfil=self.perfil)
            self.assertTrue(r['error'], (cambio, valor))
            self.assertIn(motivo, r['message'], (cambio, valor))
        self.assertNotIn(vista.CLAVE_SESION, self.sesion)
        self.assertFalse(r.get('huella'))

    def test_ia_del_cliente_ya_no_exige_tope_y_simula_solo_ese_cliente(self):
        """Regla nueva (2026-12-07): encender o apagar a un cliente ya no exige tope propio ni clave elegida."""
        from whatsapp.models import SesionWhatsApp
        self.elegir('general', self.general)
        otro = PerfilNegocioIA.objects.create(usuario=crear_usuario('otro_vt', is_staff=True), nombre_empresa='Otro')
        for i, perfil in enumerate((self.perfil, self.perfil, otro)):
            agente = self.agente(perfil=perfil, nombre=f'A{i}')
            SesionWhatsApp.objects.create(nombre=f'S{i}', session_id=f'vt-{i}', proveedor='meta', agente_ia=agente,
                                          modo_bot='ia', estado='conectado')
        self.assertEqual(self.simular('cliente', 'texto')[1]['message'], 'No se encontró ese cliente.')
        estado, r = self.simular('cliente', 'texto', perfil=self.perfil)
        self.assertFalse(r['error'], r)
        self.assertIn('Cliente Demo', r['titulo'])
        self.assertRegex(r['html'], r'Asistentes activos sin clave propia</th><td><strong>2</strong>')
        self.assertRegex(r['html'], r'Cuentas con IA donde responden</th><td><strong>2</strong>')
        self.assertIn('Encendida (por defecto) → <strong>Solo texto', r['html'])
        self.assertIn('el tope por defecto', r['html'])
        self.assertIsNone(claves_defecto.nivel_guardado(self.perfil.pk))
        with mock.patch.object(vista, 'log') as auditoria:
            self.assertFalse(self.confirmar(r['huella'])[1]['error'])
        cache.clear()
        self.assertEqual(claves_defecto.nivel_cliente(self.perfil.pk), 'texto')
        self.assertEqual(claves_defecto.nivel_cliente(otro.pk), 'completa')
        self.assertIn('de completa a solo texto', auditoria.call_args[0][0])
        fila = ParametroSistema.objects.get(clave=f'ia_plataforma_perfil_{self.perfil.pk}')
        self.assertEqual((fila.grupo, fila.editable, fila.valor), ('general', False, 'texto'))
        estado, r = self.simular('cliente', 'apagada', perfil=self.perfil)
        self.assertFalse(r['error'])
        self.assertIn('El administrador desactivó la IA de la plataforma para esta cuenta.', r['html'])
        estado, r = self.simular('general', str(self.otra.pk))
        self.assertIn('Clientes con la IA de la plataforma', r['html'])

    def test_clave_de_imagenes(self):
        imagen = self.global_('imagen', descripcion=SECRETO_IMAGEN, proveedor=2, modelo='image-01')
        estado, r = self.simular('imagenes', str(imagen.pk))
        self.assertIn('ninguna función genera imágenes', r['html'])
        with mock.patch.object(vista, 'log'):
            self.assertFalse(self.confirmar(r['huella'])[1]['error'])
        cache.clear()
        self.assertEqual(claves_defecto.clave_por_defecto('imagenes'), imagen)

    def test_solo_administrador(self):
        for funcion, datos in ((vista.simular_clave_defecto, {'cambio': 'general', 'valor': str(self.general.pk)}),
                               (vista.confirmar_clave_defecto, {'huella': 'x'})):
            estado, r = self.llamar(funcion, datos, self.comun, self.sesion)
            self.assertEqual(estado, 403, funcion.__name__)
        self.assertEqual(self.sesion, {})
        huella = self.simular('general', str(self.general.pk))[1]['huella']
        self.assertEqual(self.confirmar(huella, self.comun)[0], 403)
        self.assertIn(vista.CLAVE_SESION, self.sesion)
        self.assertFalse(ParametroSistema.objects.filter(clave=claves_defecto.PARAMETRO['general']).exists())


def _cliente_http(usuario, **kwargs):
    cliente = Client(**kwargs)
    cliente.force_login(usuario)
    sesion = cliente.session
    sesion[perfiles.CLAVE_SESION] = perfiles.ADMINISTRATIVO
    sesion.save()
    return cliente


class PantallaTest(Base):
    def setUp(self):
        super().setUp()
        self.general = self.global_('Plataforma principal')

    def test_csrf_obligatorio(self):
        cliente = _cliente_http(self.admin, enforce_csrf_checks=True)
        for datos in ({'action': 'simular_clave_defecto', 'cambio': 'general', 'valor': str(self.general.pk)},
                      {'action': 'confirmar_clave_defecto', 'huella': 'x'}):
            self.assertEqual(cliente.post('/crm/centro-ia/', datos).status_code, 403)
        self.assertFalse(ParametroSistema.objects.filter(clave=claves_defecto.PARAMETRO['general']).exists())

    def test_flujo_completo_por_la_vista_y_ninguna_respuesta_ni_registro_lleva_la_clave(self):
        cliente = _cliente_http(self.admin)
        capturados = []

        class Captura(logging.Handler):
            def emit(self, registro):
                capturados.append(self.format(registro))
        manejador = Captura(level=logging.DEBUG)
        raiz = logging.getLogger()
        nivel = raiz.level
        raiz.addHandler(manejador)
        raiz.setLevel(logging.DEBUG)
        try:
            pagina = cliente.get('/crm/centro-ia/')
            simulada = cliente.post('/crm/centro-ia/', {'action': 'simular_clave_defecto', 'cambio': 'general',
                                                        'valor': str(self.general.pk)})
            huella = simulada.json()['huella']
            confirmada = cliente.post('/crm/centro-ia/', {'action': 'confirmar_clave_defecto', 'huella': huella})
            cache.clear()
            despues = cliente.get('/crm/centro-ia/')
            self.tope_mes()
            interruptor = cliente.post('/crm/centro-ia/', {'action': 'simular_clave_defecto', 'cambio': 'cliente',
                                                           'valor': 'texto', 'perfil': str(self.perfil.pk)})
        finally:
            raiz.removeHandler(manejador)
            raiz.setLevel(nivel)
        self.assertEqual(pagina.status_code, 200)
        self.assertFalse(confirmada.json()['error'], confirmada.json())
        html = pagina.content.decode()
        self.assertIn('Claves por defecto', html)
        self.assertIn('Claves de la plataforma', html)
        self.assertIn('…wxyz', html)
        self.assertIn('Aún no hay una clave de imágenes', html)
        self.assertIn('/static/js/crm/centro_ia_claves_defecto.js?v1.2', html)
        self.assertNotIn('btn-outline', html)
        self.assertIn('Uso general', despues.content.decode())
        self.assertEqual(claves_defecto.clave_elegida('general'), self.general)
        textos = [html, despues.content.decode(), simulada.content.decode(), confirmada.content.decode(),
                  interruptor.content.decode(), *capturados,
                  *LogEntry.objects.values_list('change_message', flat=True)]
        self.assertTrue(LogEntry.objects.filter(change_message__contains='clave de uso general').exists())
        clave = ApiKeyIA.objects.get(pk=self.general.pk)
        for texto in textos:
            self.assertNotIn(SECRETO, texto)
            self.assertNotIn(SECRETO[:-4], texto)
            self.assertNotIn(clave.webservice_token, texto)

    def test_la_ficha_del_cliente_trae_su_ia_de_la_plataforma(self):
        from autenticacion.models import PerfilPersona
        PerfilPersona.objects.create(usuario=self.comun)
        respuesta = _cliente_http(self.admin).get(f'/autenticacion/personas/?action=ficha&pk={self.comun.pk}')
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertIn('id="ciaIaClienteNivel"', html)
        self.assertIn(f'data-perfil="{self.perfil.pk}"', html)
        self.assertIn('data-cia-def-url="/crm/centro-ia/parametros/"', html)
        self.assertIn('centro_ia_claves_defecto.js?v1.2', html)
        self.assertIn('Encendida (por defecto)', html)
        self.assertIn('el tope por defecto de la plataforma', html)
        self.assertNotIn(SECRETO, html)
        self.assertNotIn('btn-outline', html)

    def test_la_pantalla_sin_administrador_no_muestra_el_bloque(self):
        from types import SimpleNamespace
        ruta = '/crm/centro-ia/'
        base = {
            'request': SimpleNamespace(user=self.admin, path=ruta, get_full_path=lambda: ruta, session={}),
            'grupos': [], 'modulos_id': [], 'ruta_val': ruta, 'group': '', 'fecha_session_expira': 3600,
            'csrf_token': 'prueba', 'keys': [], 'agentes': [], 'agentes_vectorizables': [], 'parametros': [],
            'plataforma_comportamiento': [], 'plataforma_limites': [], 'pestanas': ('claves', 'params'), 'tab': 'claves',
        }
        sin = render_to_string('crm/centro_ia/index.html', {**base, 'es_admin_ia': False})
        con = render_to_string('crm/centro_ia/index.html', {**base, 'es_admin_ia': True, **vista.contexto()})
        for marca in ('id="ciaClavesDefecto"', 'id="ciaClavesPlataforma"', 'cia-def-usar'):
            self.assertNotIn(marca, sin, marca)
            self.assertIn(marca, con, marca)
        self.assertNotIn(SECRETO, con)

    def test_con_una_clave_de_imagenes_aparece_su_selector_y_su_etiqueta(self):
        imagen = self.global_('Imágenes Gemini', descripcion=SECRETO_IMAGEN, proveedor=2, modelo='gemini-2.5-flash-image')
        self.elegir('imagenes', imagen)
        html = render_to_string('crm/centro_ia/_claves_defecto.html', {**vista.contexto(), 'csrf_token': 'x'})
        self.assertIn('id="ciaDefImagenes"', html)
        self.assertNotIn('Aún no hay una clave de imágenes', html)
        tabla = render_to_string('crm/centro_ia/_claves_plataforma.html', vista.contexto())
        self.assertIn('Imágenes</span>', tabla)
        self.assertIn('Usar para todo', tabla)
        self.assertNotIn(SECRETO_IMAGEN, html + tabla)


class ChecksTest(TestCase):
    def test_run_checks_sin_errores(self):
        errores = [m for m in checks.run_checks() if m.level >= checks.ERROR]
        self.assertEqual(errores, [])
