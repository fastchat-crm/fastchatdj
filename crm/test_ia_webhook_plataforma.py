"""Pruebas de la cuarta revisión del lote de la IA por defecto (2026-12-08, ronda 5) en el camino de los mensajes
entrantes (`whatsapp.procesar_mensaje.process_incoming_message`) y alrededor:

- I-a: un agente con cuenta aprobada y la clave de la plataforma asignada a mano sigue respondiendo; un agente sin
  cuenta responde con el presupuesto «sin cuenta» (reserva atómica, falla cerrado con paso a un asesor).
- I-b: un corte del control único a mitad del mensaje es un corte por tope (paso a un asesor), no un «Bug».
- I-c: los embeddings de la plataforma solo los cortan la cuenta, los topes globales y su presupuesto propio, con aviso.
- B, C, D: claves sin perfil, voz por turno y con la clave de su cuenta, memoria corta y consultas por mensaje.

Base SQLite en memoria (fastchatdj.ajustes_prueba_memoria); claves falsas; proveedor y Redis falsos."""
import os
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import SimpleTestCase, TestCase  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402
from django.utils import timezone  # noqa: E402

from agents_ai.agente_consultor import AgenteConsultor, ConsultaResultado  # noqa: E402
from agents_ai.providers import autorizacion, get_embeddings_cached, get_llm_cached  # noqa: E402
from agents_ai.providers.base import BaseProvider  # noqa: E402
from autenticacion.models import Usuario  # noqa: E402
from crm import claves_defecto, ia_disponible, topes_ia  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, PerfilNegocioIA  # noqa: E402
from seguridad.models import ParametroSistema  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp import procesar_mensaje as pm  # noqa: E402
from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

NUMERO = '593990000999@s.whatsapp.net'
SECRETO = 'sk-PRUEBA-FALSA-WEBHOOK-0000-abcd'
RESPUESTA = 'Hola, te ayudo.'
CONSULTAS_BASE_SIN_LOTE = 56
CONSULTAS_BASE_SIN_LOTE_SIN_PUNTOS = 36
CONSULTAS_AGREGADAS_MAXIMO = 4


class TuboFalso:
    def __init__(self, redis):
        self.redis, self.ordenes = redis, []

    def set(self, *args, **kwargs):
        self.ordenes.append((args, kwargs))

    def execute(self):
        return [self.redis.set(*args, **kwargs) for args, kwargs in self.ordenes]


class RedisFalso:
    def __init__(self):
        self.datos = {}
        self.tubos = 0

    def pipeline(self, transaction=True):
        self.tubos += 1
        return TuboFalso(self)

    def ping(self):
        return True

    def get(self, clave):
        return self.datos.get(clave)

    def set(self, clave, valor, ex=None, nx=False):
        if nx and clave in self.datos:
            return None
        self.datos[clave] = valor
        return True

    def delete(self, *claves):
        return sum(self.datos.pop(clave, None) is not None for clave in claves)

    def incrby(self, clave, cantidad):
        self.datos[clave] = int(self.datos.get(clave) or 0) + cantidad
        return self.datos[clave]

    def ttl(self, clave):
        return 100

    def expire(self, clave, segundos):
        return True

    def eval(self, script, n, clave, valor):
        if self.datos.get(clave) == valor:
            self.datos.pop(clave)
            return 1
        return 0

    def valor(self, clave):
        return self.datos.get(estado_compartido.PREFIJO + clave)


class Servicio:
    def __init__(self):
        self.enviados = []

    def send_text_message(self, session_id, to, texto, *args, **kwargs):
        self.enviados.append(texto)
        return {'success': True, 'message_id': f'out-{len(self.enviados)}'}

    def __getattr__(self, nombre):
        return lambda *a, **k: {'success': True}


class ProveedorFalso(BaseProvider):
    name = 'falso'

    def default_model(self):
        return 'falso'

    def get_llm(self, apikey, model_name, max_output_tokens, temperature=0.1, base_url=None, razonamiento=True):
        return object()

    def get_embeddings(self, apikey, base_url=None):
        return object()

    def extract_tokens(self, ai_message):
        return 0, 0


class ConsultorFalso:
    """Lo que hace el consultor real con la clave: construye el LLM y los embeddings (los dos pasan por el control)."""
    error = None

    def __init__(self, *args, apikey=None, model_name=None, **kwargs):
        self.model_name = model_name or 'falso'
        get_llm_cached(ProveedorFalso(), apikey, self.model_name, 512)
        get_embeddings_cached(ProveedorFalso(), apikey)

    def consultar(self, *args, **kwargs):
        if ConsultorFalso.error is not None:
            raise ConsultorFalso.error
        return ConsultaResultado(RESPUESTA, tokens_entrada=60, tokens_salida=40, tokens_total=100)

    consultar_con_listas = consultar


def olvidar_memorias():
    ia_disponible.olvidar()
    autorizacion.olvidar_huellas()


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create_user(username='jefe_wh', password='x', is_staff=True, is_superuser=True)
        cls.dueno = Usuario.objects.create_user(username='dueno_wh', password='x', is_staff=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.dueno, nombre_empresa='Cuenta Vieja')
        cls.plataforma = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=SECRETO, alias='Plataforma',
                                                 proveedor=7, modelo='deepseek-v4.1-flash')

    def setUp(self):
        cache.clear()
        olvidar_memorias()
        ConsultorFalso.error = None
        claves_defecto.fijar_corte(timezone.now() + timedelta(days=1))
        self.redis = RedisFalso()
        self.servicio = Servicio()
        self.avisos = mock.Mock(return_value=True)
        for parche in (mock.patch.object(estado_compartido, '_conexion', return_value=self.redis),
                       mock.patch('whatsapp.services.get_whatsapp_service', return_value=self.servicio),
                       mock.patch.object(pm, 'get_whatsapp_service', return_value=self.servicio),
                       mock.patch('agents_ai.agente_consultor.AgenteConsultor', ConsultorFalso),
                       mock.patch('crm.helpers_asignacion.notificar_agente_asignado'),
                       mock.patch.object(pm, 'notificar_superusers_error', self.avisos),
                       mock.patch('whatsapp.trazas.notificar_superusers_error', self.avisos)):
            parche.start()
            self.addCleanup(parche.stop)

    def agente(self, *claves, perfil=None, nombre='Asistente'):
        agente = AgentesIA.objects.create(perfil=perfil, nombre=nombre)
        agente.apikey.set(claves)
        self.sesion = SesionWhatsApp.objects.create(nombre=nombre, numero='593990000002', session_id=f'uuid-{nombre}',
                                                    proveedor='baileys', usuario=self.dueno, estado='conectado',
                                                    modo_bot='ia', agente_ia=agente)
        return agente

    def entrante(self, texto='Hola', mid='mid-1'):
        sesion = SesionWhatsApp.objects.get(pk=self.sesion.pk)
        evento = {'id': mid, 'from': NUMERO, 'pushName': 'Cliente', 'message': {'conversation': texto}}
        return pm.process_incoming_message(sesion, evento, mock.Mock())

    def conversacion(self):
        return ConversacionWhatsApp.objects.filter(contacto__sesion=self.sesion).order_by('-id').first()

    def titulos(self):
        return [llamada.kwargs.get('titulo') or (llamada.args[0] if llamada.args else '')
                for llamada in self.avisos.call_args_list]

    def parametro(self, clave, valor):
        ParametroSistema.objects.update_or_create(clave=clave, defaults={'valor': str(valor), 'status': True,
                                                                         'tipo': 'entero', 'etiqueta': clave,
                                                                         'grupo': 'limites'})
        cache.clear()
        olvidar_memorias()

    def cuerpo(self, titulo):
        for llamada in self.avisos.call_args_list:
            if (llamada.kwargs.get('titulo') or llamada.args[0]) == titulo:
                return llamada.kwargs.get('cuerpo') or llamada.args[1]
        return None


class CuentaConClaveDeLaPlataformaTest(Base):
    def test_cuenta_aprobada_por_el_corte_sigue_respondiendo_con_la_clave_asignada(self):
        """I-a (1): la cuenta existía antes del corte (aprobada) y su agente tiene la clave de la plataforma asignada a
        mano: sigue respondiendo bajo el tope de su cuenta, sin avisos."""
        self.agente(self.plataforma, perfil=self.perfil)
        self.entrante()
        self.assertIn(RESPUESTA, self.servicio.enviados)
        self.assertEqual(self.titulos(), [])
        self.assertTrue(self.conversacion().ai_activo)

    def test_pasado_su_tope_por_defecto_pasa_a_un_asesor(self):
        """I-a (1): pasado el tope por defecto de su cuenta, la clave asignada ya no entra y la conversación pasa a un
        asesor (corte `claves_agotadas`), con aviso al administrador; no queda muda sin aviso."""
        agente = self.agente(self.plataforma, perfil=self.perfil)
        self.parametro(claves_defecto.PARAMETRO_TOPE, 50)
        from crm.models import ConsumoTokenIA
        ConsumoTokenIA.objects.create(apikey=self.plataforma, agente=agente, tokens_total=60)
        self.entrante()
        self.assertNotIn(RESPUESTA, self.servicio.enviados)
        self.assertFalse(self.conversacion().ai_activo)
        self.assertIn('La IA se cortó por un tope de consumo', self.titulos())


class SinCuentaTest(Base):
    def test_agente_sin_cuenta_responde_con_su_presupuesto_y_se_cobra_lo_real(self):
        """I-a (2): un agente sin cuenta con la clave de la plataforma asignada responde; la reserva se cobra con los
        tokens reales al terminar el mensaje."""
        self.agente(self.plataforma, nombre='Interno')
        self.entrante()
        self.assertIn(RESPUESTA, self.servicio.enviados)
        self.assertEqual(self.redis.valor(f'ia_sin_cuenta:{datetime.now():%Y%m%d}'), 100)
        self.assertEqual(self.titulos(), [])
        self.assertIsNone(autorizacion.permiso_actual())

    def test_sin_presupuesto_pasa_a_un_asesor_sin_aviso_de_bug(self):
        """I-a (2): con el presupuesto «sin cuenta» agotado, la conversación pasa a un asesor (IA pausada y aviso de
        corte al administrador), nunca un «Bug en pipeline IA» ni un silencio."""
        self.agente(self.plataforma, nombre='Interno')
        self.parametro(ia_disponible.PARAMETRO_SIN_CUENTA, 10)
        self.entrante()
        self.assertNotIn(RESPUESTA, self.servicio.enviados)
        self.assertFalse(self.conversacion().ai_activo)
        self.assertIn('La IA se cortó por un tope de consumo', self.titulos())
        self.assertFalse(any('Bug' in t for t in self.titulos()))
        self.assertEqual(self.redis.valor(f'ia_sin_cuenta:{datetime.now():%Y%m%d}') or 0, 0)

    def test_sin_redis_falla_cerrado_con_paso_a_un_asesor(self):
        """I-a (2): sin el estado compartido no se reserva: falla cerrado y pasa a un asesor."""
        self.agente(self.plataforma, nombre='Interno')
        with mock.patch.object(ia_disponible, '_redis_ok', return_value=False):
            self.entrante()
        self.assertNotIn(RESPUESTA, self.servicio.enviados)
        self.assertFalse(self.conversacion().ai_activo)

    def test_sin_cuenta_con_clave_de_un_cliente_no_reserva(self):
        """I-a (2): un agente sin cuenta con una clave que tiene perfil no usa la plataforma: no reserva nada."""
        propia = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-propia-wh', proveedor=7,
                                         modelo='deepseek-v4.1-flash')
        self.agente(propia, nombre='Interno')
        self.entrante()
        self.assertIn(RESPUESTA, self.servicio.enviados)
        self.assertIsNone(self.redis.valor(f'ia_sin_cuenta:{datetime.now():%Y%m%d}'))

    def test_los_ids_del_cuadro_del_panel(self):
        """I-a (2): el cuadro del panel cuenta los agentes activos sin cuenta con una clave sin perfil activa."""
        suelta = ApiKeyIA.objects.create(perfil=None, es_global=False, descripcion='sk-falsa-suelta-wh', proveedor=7)
        uno = self.agente(self.plataforma, nombre='Uno')
        dos = AgentesIA.objects.create(nombre='Dos')
        dos.apikey.set([suelta])
        AgentesIA.objects.create(nombre='Con cuenta', perfil=self.perfil).apikey.set([self.plataforma])
        AgentesIA.objects.create(nombre='Inactivo', status=False).apikey.set([self.plataforma])
        self.assertEqual(ia_disponible.agentes_sin_cuenta_con_plataforma(), [uno.pk, dos.pk])


class CorteDelControlTest(Base):
    def test_corte_a_mitad_del_mensaje_pasa_a_un_asesor_sin_bug(self):
        """I-b: `claves_o_corte` deja pasar la clave y el control la corta a mitad del mensaje (tope de la cuenta): sin
        «Bug en pipeline IA»; la conversación pasa a un asesor como un corte por tope, con el texto del administrador."""
        self.agente(self.plataforma, perfil=self.perfil)
        corte = ia_disponible.Estado(ia_disponible.TOPE_CLIENTE, 'general', 'mes', None, claves_defecto.PRUEBA)
        ConsultorFalso.error = autorizacion.SinPermisoDePlataforma('verificación: tope_cliente', corte)
        self.entrante()
        self.assertNotIn(RESPUESTA, self.servicio.enviados)
        self.assertFalse(any('Bug' in t or 'Ninguna API Key' in t for t in self.titulos()))
        self.assertIn('La IA se cortó por un tope de consumo', self.titulos())
        self.assertIn('Apruébala en', self.cuerpo('La IA se cortó por un tope de consumo'))
        self.assertFalse(self.conversacion().ai_activo)

    def test_la_clasificacion_ya_no_es_desconocido(self):
        """I-b: `registrar_error_de_clave` devuelve la clase `CORTE_PLATAFORMA` (no DESCONOCIDO) y el texto de siempre."""
        resultado = topes_ia.registrar_error_de_clave(self.plataforma, autorizacion.SinPermisoDePlataforma())
        self.assertEqual((resultado.clase, resultado.efecto), (topes_ia.CORTE_PLATAFORMA, topes_ia.EFECTO_SIN_CAMBIO))
        self.assertEqual(topes_ia.texto_de_error(resultado), topes_ia.MENSAJE_PLATAFORMA)
        self.assertEqual(topes_ia.titulo_de_error(resultado), topes_ia.TITULO_CORTE)


class EmbeddingsTest(Base):
    def setUp(self):
        super().setUp()
        self.duenio = mock.patch.object(topes_ia, '_avisar_duenio', return_value=True)
        self.admin_ = mock.patch.object(topes_ia, '_avisar_admin', return_value=True)
        self.aviso_duenio, self.aviso_admin = self.duenio.start(), self.admin_.start()
        self.addCleanup(self.duenio.stop)
        self.addCleanup(self.admin_.stop)

    def test_ni_el_tope_de_prueba_ni_el_por_defecto_cortan_los_embeddings(self):
        """I-c: una cuenta por aprobar con el tope de prueba en 0 (sin IA de chat de la plataforma) sigue buscando en su
        conocimiento con los embeddings de la plataforma."""
        ParametroSistema.objects.filter(clave=claves_defecto.PARAMETRO_CORTE).update(
            valor=(datetime.now() - timedelta(days=10)).isoformat())
        self.parametro(claves_defecto.PARAMETRO_TOPE_PRUEBA, 0)
        self.assertIsNotNone(ia_disponible.causa_del_cliente(self.perfil.pk))
        with ia_disponible.autorizar(self.perfil.pk):
            self.assertEqual(autorizacion.exigir_clave(SECRETO, uso='embeddings'), SECRETO)
        self.aviso_duenio.assert_not_called()

    def test_apagada_corta_y_avisa_una_vez_al_dia(self):
        """I-c: con la IA apagada por el administrador los embeddings se cortan, queda en el registro y se avisa al dueño
        y al administrador una sola vez al día."""
        claves_defecto.guardar('cliente', claves_defecto.APAGADA, self.perfil.pk)
        cache.clear()
        with ia_disponible.autorizar(self.perfil.pk), self.assertLogs('crm.ia_disponible', 'WARNING'):
            for _ in range(2):
                olvidar_memorias()
                with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                    autorizacion.exigir_clave(SECRETO, uso='embeddings')
        self.assertEqual((self.aviso_duenio.call_count, self.aviso_admin.call_count), (1, 1))

    def test_presupuesto_propio_de_embeddings(self):
        """I-c: el presupuesto barato de embeddings (`ia_embeddings_diarios_por_cuenta`) corta pasado su número."""
        self.parametro(ia_disponible.PARAMETRO_EMBEDDINGS, 2)
        resultados = [ia_disponible.causa_de_embeddings(self.perfil.pk) for _ in range(3)]
        self.assertEqual(resultados[:2], [None, None])
        self.assertEqual((resultados[2].causa, resultados[2].origen),
                         (ia_disponible.TOPE_CLIENTE, ia_disponible.ORIGEN_EMBEDDINGS))

    def test_el_consultor_registra_el_corte_y_responde_sin_contexto(self):
        """I-c: si se cortan, el consultor no lo calla: lo registra y sigue sin el contexto del conocimiento."""
        consultor = SimpleNamespace(agente_tenant_id=7, embed_key=SECRETO, cfg_faiss_k=3, agente=SimpleNamespace(id=7))
        with mock.patch('agents_ai.weaviate_rag.buscar', side_effect=autorizacion.SinPermisoDePlataforma()), \
                self.assertLogs('agents_ai.agente_consultor', 'WARNING') as registro:
            self.assertEqual(AgenteConsultor._contexto_weaviate(consultor, 'pregunta'), '')
        self.assertIn('sin el contexto de su conocimiento', registro.output[0])


class ClavesSinPerfilTest(Base):
    def test_una_clave_sin_perfil_y_sin_global_es_de_la_plataforma(self):
        """B: sin perfil es de la plataforma aunque no sea global, por objeto y por texto."""
        suelta = ApiKeyIA.objects.create(perfil=None, es_global=False, descripcion='sk-falsa-suelta-b', proveedor=7)
        propia = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-propia-b', proveedor=7)
        self.assertTrue(autorizacion.es_de_plataforma(None, suelta))
        self.assertTrue(autorizacion.es_de_plataforma('sk-falsa-suelta-b'))
        self.assertFalse(autorizacion.es_de_plataforma('sk-falsa-propia-b'))
        self.assertTrue(topes_ia.es_de_la_plataforma(suelta))
        self.assertFalse(topes_ia.es_de_la_plataforma(propia))
        with self.assertRaises(autorizacion.SinPermisoDePlataforma):
            autorizacion.exigir_clave('sk-falsa-suelta-b', suelta)


class MemoriaCortaTest(Base):
    def test_la_huella_se_recuerda_y_se_olvida_al_guardar(self):
        """D: la segunda comprobación del mismo texto no consulta la base; guardar una clave lo olvida."""
        self.assertTrue(autorizacion.es_de_plataforma(SECRETO))
        with self.assertNumQueries(0):
            self.assertTrue(autorizacion.es_de_plataforma(SECRETO))
        self.plataforma.perfil = self.perfil
        self.plataforma.save()
        self.assertFalse(autorizacion.es_de_plataforma(SECRETO))

    def test_verificar_se_memoriza_por_cuenta_funcion_y_canal(self):
        """D: los usos de un mismo permiso (un mensaje) verifican la cuenta una vez; un cambio del administrador
        (`olvidar`) o pasado `MEMO_SEG`, otra vez; un permiso nuevo no hereda lo guardado por otro."""
        with mock.patch.object(ia_disponible, 'causa_del_cliente', return_value=None) as causa, \
                ia_disponible.autorizar(self.perfil.pk):
            for _ in range(3):
                autorizacion.exigir_clave(SECRETO)
            self.assertEqual(causa.call_count, 1)
            with mock.patch.object(ia_disponible, 'MEMO_SEG', 0):
                ia_disponible.olvidar()
                autorizacion.exigir_clave(SECRETO)
                autorizacion.exigir_clave(SECRETO)
            self.assertEqual(causa.call_count, 3)
        with mock.patch.object(ia_disponible, 'causa_del_cliente', return_value=None) as causa, \
                ia_disponible.autorizar(self.perfil.pk):
            autorizacion.exigir_clave(SECRETO)
        self.assertEqual(causa.call_count, 1)


class ConsultasPorMensajeTest(Base):
    def test_consultas_por_mensaje_con_la_clave_de_la_plataforma(self):
        """D: consultas a la base (con los puntos de guardado) de un mensaje entrante con la clave de la plataforma,
        con la memoria corta vacía en cada mensaje (el peor caso). La misma medición en el árbol sin el lote da
        `CONSULTAS_BASE_SIN_LOTE` (`CONSULTAS_BASE_SIN_LOTE_SIN_PUNTOS` sin contar SAVEPOINT y RELEASE); el lote agrega
        como mucho `CONSULTAS_AGREGADAS_MAXIMO` en las dos cuentas."""
        self.agente(self.plataforma, perfil=self.perfil)
        self.entrante('Hola', 'mid-1')
        cuentas, sin_puntos = [], []
        for i in range(2, 5):
            olvidar_memorias()
            with CaptureQueriesContext(connection) as capturadas:
                self.entrante(f'Pregunta {i}', f'mid-{i}')
            cuentas.append(len(capturadas))
            sin_puntos.append(len([c for c in capturadas.captured_queries if 'SAVEPOINT' not in c['sql']]))
        self.assertEqual(self.servicio.enviados.count(RESPUESTA), 4)
        self.assertLessEqual(max(cuentas), CONSULTAS_BASE_SIN_LOTE + CONSULTAS_AGREGADAS_MAXIMO, cuentas)
        self.assertLessEqual(max(sin_puntos), CONSULTAS_BASE_SIN_LOTE_SIN_PUNTOS + CONSULTAS_AGREGADAS_MAXIMO, sin_puntos)


class VozTest(Base):
    def setUp(self):
        super().setUp()
        import sys
        self.genai = mock.Mock()
        parche = mock.patch.dict(sys.modules, {'google': mock.Mock(generativeai=self.genai),
                                               'google.generativeai': self.genai})
        parche.start()
        self.addCleanup(parche.stop)
        from voz import services
        self.services = services
        for nombre in ('_llm', '_llm_clave'):
            p = mock.patch.object(services, nombre, None)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {'VOZ_APIKEY_ALIAS': ''})
        p.start()
        self.addCleanup(p.stop)

    def gemini(self, perfil, alias):
        return ApiKeyIA.objects.create(perfil=perfil, es_global=perfil is None, descripcion=f'sk-falsa-voz-{alias}',
                                       alias=alias, proveedor=2, modelo='gemini-2.5-flash')

    def test_la_voz_usa_la_clave_de_su_cuenta_y_nunca_la_de_otra(self):
        """C: con cuenta, su clave Gemini propia; sin propia, la de la plataforma (con permiso); nunca la de otra
        cuenta aunque sea la más nueva."""
        otro = PerfilNegocioIA.objects.create(usuario=Usuario.objects.create_user(username='otro_wh', password='x'))
        plataforma = self.gemini(None, 'plataforma')
        propia = self.gemini(self.perfil, 'propia')
        self.gemini(otro, 'ajena')
        self.services._cargar_llm(self.perfil.pk)
        self.assertEqual(self.services._llm_clave.pk, propia.pk)
        propia.delete()
        with ia_disponible.autorizar(self.perfil.pk):
            self.services._cargar_llm(self.perfil.pk)
        self.assertEqual(self.services._llm_clave.pk, plataforma.pk)
        with self.assertRaises(autorizacion.SinPermisoDePlataforma):
            self.services._cargar_llm(None)

    def test_la_voz_web_comprueba_el_permiso_en_cada_turno(self):
        """C: el consultor se construye una vez, pero cada turno vuelve a pasar la clave de la plataforma por el
        control con el permiso de la cuenta: si a mitad de la llamada la cuenta llega a su tope, ese turno no usa el
        consultor."""
        from voz.consumers import VozWebConsumer
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Voz')
        consumidor = VozWebConsumer.__new__(VozWebConsumer)
        consumidor.agente_id, consumidor.historial, consumidor._consultor = agente.pk, [], None
        consultor = mock.Mock()
        consultor.consultar.return_value = ConsultaResultado('Respuesta de voz')
        corte = ia_disponible.Estado(ia_disponible.TOPE_CLIENTE, 'general', 'mes')
        with mock.patch.object(VozWebConsumer, '_build_consultor',
                               return_value=(consultor, '', self.perfil.pk, self.plataforma)) as construir, \
                mock.patch.object(self.services, 'pensar', return_value='Respaldo') as pensar:
            self.assertEqual(consumidor._responder_con_agente('uno'), 'Respuesta de voz')
            olvidar_memorias()
            with mock.patch.object(ia_disponible, 'causa_del_cliente', return_value=corte):
                self.assertEqual(consumidor._responder_con_agente('dos'), 'Respaldo')
        self.assertEqual(construir.call_count, 1)
        self.assertEqual(consultor.consultar.call_count, 1)
        pensar.assert_called_once_with('dos', [], self.perfil.pk)


class EmbeddingsFalsos:
    def embed_documents(self, textos):
        return [[0.1, 0.2] for _ in textos]

    def embed_query(self, texto):
        return [0.1, 0.2]


class ProveedorConEmbeddings(ProveedorFalso):
    name = 'falso_emb'

    def get_embeddings(self, apikey, base_url=None):
        return EmbeddingsFalsos()


class RondaFinalBase(Base):
    def por_aprobar(self):
        ParametroSistema.objects.filter(clave=claves_defecto.PARAMETRO_CORTE).update(
            valor=(datetime.now() - timedelta(days=10)).isoformat())
        cache.clear()
        olvidar_memorias()


class ConsumoDeClavesSinPerfilTest(RondaFinalBase):
    """Revisión 2026-12-08 (ronda final), importante 1: el gasto con una clave sin perfil y no global cuenta para los
    topes de prueba y por defecto (`topes_ia.filtro_de_plataforma` en `claves_defecto._filtro_consumo`)."""

    def gastar(self, tokens):
        from crm.models import ConsumoTokenIA
        suelta = ApiKeyIA.objects.create(perfil=None, es_global=False, descripcion='sk-falsa-suelta-consumo',
                                         proveedor=7, modelo='deepseek-v4.1-flash')
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Gasta')
        agente.apikey.set([suelta])
        ConsumoTokenIA.objects.create(apikey=suelta, agente=agente, tokens_total=tokens)
        cache.clear()

    def test_llega_a_su_tope_de_prueba(self):
        self.por_aprobar()
        self.parametro(claves_defecto.PARAMETRO_TOPE_PRUEBA, 50)
        self.parametro(claves_defecto.PARAMETRO_TOPE_DIA_PRUEBA, 0)
        self.gastar(60)
        self.assertEqual(claves_defecto.consumo_plataforma_del_mes(self.perfil.pk), 60)
        self.assertEqual(claves_defecto.motivo_tope(self.perfil.pk), (claves_defecto.PRUEBA, 'mes'))

    def test_llega_a_su_tope_por_defecto(self):
        self.parametro(claves_defecto.PARAMETRO_TOPE, 50)
        self.gastar(60)
        self.assertEqual(claves_defecto.motivo_tope(self.perfil.pk), (claves_defecto.POR_DEFECTO, 'mes'))
        self.assertFalse(claves_defecto.puede_usar_plataforma(self.perfil.pk))


class IndexacionTest(RondaFinalBase):
    """Revisión 2026-12-08 (ronda final), menor 2: indexar con los embeddings de la plataforma cuenta fragmentos y, en
    una cuenta por aprobar, lo limita su tope de prueba; buscar no."""

    def embeddings(self):
        return get_embeddings_cached(ProveedorConEmbeddings(), SECRETO)

    def test_cuenta_por_aprobar_busca_pero_no_indexa_pasado_su_tope_de_prueba(self):
        self.por_aprobar()
        self.parametro(claves_defecto.PARAMETRO_TOPE_PRUEBA, 0)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            self.assertEqual(emb.embed_query('¿horario?'), [0.1, 0.2])
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_documents(['un fragmento'])
        self.assertEqual(error.exception.estado.origen, claves_defecto.PRUEBA)

    def test_presupuesto_de_fragmentos_por_cuenta(self):
        """Revisión 2026-12-08 (lote 2, ronda 2): el contador de fragmentos nuevos es `ia_indexacion:nuevos:…`."""
        self.parametro(ia_disponible.PARAMETRO_INDEXACION, 3)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            self.assertEqual(len(emb.embed_documents(['a', 'b'])), 2)
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_documents(['c', 'd'])
            self.assertEqual(len(emb.embed_documents(['e'])), 1)
        self.assertEqual(error.exception.estado.origen, ia_disponible.ORIGEN_INDEXACION)
        self.assertEqual(self.redis.valor(f'ia_indexacion:nuevos:{self.perfil.pk}:{datetime.now():%Y%m%d}'), 3)

    def test_un_hilo_sin_contexto_usa_el_permiso_de_quien_lo_construyo(self):
        import threading
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_MENSAJES):
            emb = self.embeddings()
        resultado = []
        hilo = threading.Thread(target=lambda: resultado.append(emb.embed_documents(['recuerdo'])))
        with mock.patch.object(ia_disponible, 'causa_de_indexacion', return_value=None):
            hilo.start()
            hilo.join()
        self.assertEqual(resultado, [[[0.1, 0.2]]])
        with self.assertRaises(autorizacion.SinPermisoDePlataforma):
            autorizacion.vigilar_embeddings(EmbeddingsFalsos(), SECRETO).embed_documents(['x'])

    def test_una_clave_propia_no_se_vigila(self):
        propia = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-propia-emb', proveedor=7)
        crudo = EmbeddingsFalsos()
        self.assertIs(autorizacion.vigilar_embeddings(crudo, propia.descripcion), crudo)


class SinCuentaEnOtrosCanalesTest(RondaFinalBase):
    """Revisión 2026-12-08 (ronda final), menor 1: un agente sin cuenta con la clave de la plataforma responde en los
    mensajes entrantes con su presupuesto; en el chat web y el servicio web da un mensaje neutro (decisión: el chat web
    es público y podría vaciar el presupuesto compartido de los agentes sin cuenta)."""

    def test_chat_web_mensaje_neutro(self):
        import json
        from django.test import RequestFactory
        from crm import chat_widget
        agente = self.agente(self.plataforma, nombre='Interno')
        peticion = RequestFactory().post('/chat-widget/api/mensaje/', json.dumps(
            {'embed_key': 'clave-de-insercion', 'mensaje': 'hola', 'session_id': 's1'}), content_type='application/json')
        with mock.patch.object(chat_widget, '_resolver_embed_key', return_value={'a': agente.pk}), \
                mock.patch.object(chat_widget, '_origen_permitido', return_value=True), \
                mock.patch('crm.api_ia._procesar_texto') as procesar:
            respuesta = chat_widget.widget_mensaje_view(peticion)
        datos = json.loads(respuesta.content)
        self.assertEqual((respuesta.status_code, datos['ok'], datos['sin_ia']), (200, True, True))
        self.assertEqual(datos['respuesta'], ia_disponible.TEXTO_CANAL[ia_disponible.CANAL_WIDGET])
        procesar.assert_not_called()
        self.assertEqual(self.titulos(), [])

    def test_servicio_web_mensaje_neutro(self):
        import json
        from django.test import RequestFactory
        from crm import api_ia
        self.agente(self.plataforma, nombre='Interno')
        peticion = RequestFactory().post('/api/ia/consultar/', {'mensaje': 'hola'},
                                         HTTP_AUTHORIZATION=f'Bearer {self.plataforma.webservice_token}')
        with mock.patch.object(api_ia, 'registrar_traza'), mock.patch.object(api_ia, '_procesar_texto') as procesar:
            respuesta = api_ia.consultar_ia_view(peticion)
        self.assertEqual((respuesta.status_code, json.loads(respuesta.content)['code']), (503, 'NO_DISPONIBLE'))
        procesar.assert_not_called()
        self.assertEqual(self.titulos(), [])


class VozSimultaneaTest(SimpleTestCase):
    """Revisión 2026-12-08 (ronda final), menor 3: dos llamadas de voz a la vez de cuentas distintas no se cruzan la
    clave: configurar (global al proceso) y generar van bajo el mismo candado."""

    def test_dos_hilos_cada_uno_con_su_clave(self):
        """Revisión 2026-12-08 (lote 2): la llamada al proveedor lleva su tiempo máximo (`request_options`).
        Revisión 2026-12-08 (lote 3): la clave se elige fuera del candado (`_elegir_clave`) y dentro solo se configura
        (`_configurar`) y se genera."""
        import threading
        import time as reloj
        from voz import services
        global_ = {'clave': None}

        class Modelo:
            def generate_content(self, prompt, request_options=None):
                assert request_options == {'timeout': services.TIEMPO_MAXIMO_LLM_SEG}
                reloj.sleep(0.02)
                return SimpleNamespace(text=global_['clave'])

        def configurar(clave):
            global_['clave'] = f'clave-{clave.pk}'
            return Modelo(), 'gemini'
        barrera, resultados = threading.Barrier(2), {}

        def llamada(perfil_id):
            barrera.wait()
            resultados[perfil_id] = [services.pensar('hola', [], perfil_id) for _ in range(5)]
        with mock.patch.object(services, '_elegir_clave', side_effect=lambda perfil_id: SimpleNamespace(pk=perfil_id)), \
                mock.patch.object(services, '_configurar', side_effect=configurar):
            hilos = [threading.Thread(target=llamada, args=(p,)) for p in (1, 2)]
            for hilo in hilos:
                hilo.start()
            for hilo in hilos:
                hilo.join()
        self.assertEqual(resultados, {1: ['clave-1'] * 5, 2: ['clave-2'] * 5})

    def test_no_espera_el_candado_mas_del_tiempo_maximo(self):
        """Revisión 2026-12-08 (lote 2): si otra llamada tiene tomado el candado (un proveedor colgado), esta no espera
        más de `ESPERA_CANDADO_SEG`: responde la frase neutra sin llamar al modelo. Revisión 2026-12-08 (lote 3): la
        clave se elige antes, fuera del candado; lo que no se llama es `_configurar`."""
        from voz import services
        services._CANDADO_LLM.acquire()
        try:
            with mock.patch.object(services, 'ESPERA_CANDADO_SEG', 0.05), \
                    mock.patch.object(services, '_elegir_clave', return_value=SimpleNamespace(pk=1)), \
                    mock.patch.object(services, '_configurar') as configurar:
                respuesta = services.pensar('hola', [], 1)
        finally:
            services._CANDADO_LLM.release()
        self.assertEqual(respuesta, 'Disculpa, no puedo procesar tu consulta ahora. Gracias por llamar.')
        configurar.assert_not_called()

    def test_elegir_la_clave_va_fuera_del_candado(self):
        """Revisión 2026-12-08 (lote 3): `_elegir_clave` (base y verificación) corre sin el candado tomado; dentro solo
        `_configurar` y la generación."""
        from voz import services
        vistos = []

        def elegir(perfil_id):
            libre = services._CANDADO_LLM.acquire(blocking=False)
            if libre:
                services._CANDADO_LLM.release()
            vistos.append(libre)
            return SimpleNamespace(pk=perfil_id)
        modelo = mock.Mock()
        modelo.generate_content.return_value = SimpleNamespace(text='Hola')
        with mock.patch.object(services, '_elegir_clave', side_effect=elegir), \
                mock.patch.object(services, '_configurar', return_value=(modelo, 'gemini')):
            self.assertEqual(services.pensar('hola', [], 3), 'Hola')
        self.assertEqual(vistos, [True])


class IndexacionLote2Test(RondaFinalBase):
    """Revisión 2026-12-08 (lote 2): el presupuesto de indexación cuenta solo los fragmentos nuevos de la cuenta, un
    lote más grande que el tope se dice como tal y el aviso tiene su propio texto de indexación."""

    def setUp(self):
        super().setUp()
        parche = mock.patch.object(topes_ia, '_avisar_duenio', return_value=True)
        self.aviso_duenio = parche.start()
        self.addCleanup(parche.stop)

    def test_volver_a_indexar_lo_mismo_no_gasta(self):
        """Revisión 2026-12-08 (lote 2, ronda 2): lo ya visto no gasta el tope de nuevos (cuenta en el de re-embebido)
        y las marcas van en un pipeline por lote. Revisión 2026-12-08 (lote 3): el texto propio dice «reintenta
        mañana»."""
        self.parametro(ia_disponible.PARAMETRO_INDEXACION, 3)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = get_embeddings_cached(ProveedorConEmbeddings(), SECRETO)
            emb.embed_documents(['a', 'b'])
            emb.embed_documents(['a', 'b', 'c'])
            emb.embed_documents(['a', 'b', 'c'])
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_documents(['a', 'd'])
        self.assertEqual(self.redis.tubos, 4)
        self.assertEqual(self.redis.valor(f'ia_indexacion:vistos:{self.perfil.pk}:{datetime.now():%Y%m%d}'), 5)
        self.assertEqual(self.redis.valor(f'ia_indexacion:nuevos:{self.perfil.pk}:{datetime.now():%Y%m%d}'), 3)
        self.assertEqual((error.exception.estado.detalle, error.exception.estado.nuevos), ('dia', 1))
        cuerpo = self.aviso_duenio.call_args.args[5]
        self.assertIn('límite diario de indexación', cuerpo)
        self.assertIn('reintenta mañana', cuerpo)

    def test_un_lote_mas_grande_que_el_tope_no_ofrece_reintentar(self):
        """Revisión 2026-12-08 (lote 2, ronda 2): el texto del lote habla de fragmentos para embeber. Revisión 2026-12-08
        (lote 3): «reintentar no sirve» va después de los dos puntos, en minúscula."""
        self.parametro(ia_disponible.PARAMETRO_INDEXACION, 3)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = get_embeddings_cached(ProveedorConEmbeddings(), SECRETO)
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_documents(['a', 'b', 'c', 'd'])
            self.assertEqual(len(emb.embed_documents(['a', 'b'])), 2)
        self.assertEqual((error.exception.estado.detalle, error.exception.estado.nuevos), ('lote', 4))
        cuerpo = self.aviso_duenio.call_args_list[0].args[5]
        self.assertIn('tiene 4 fragmentos para embeber y el límite diario de indexación es 3', cuerpo)
        self.assertIn('reintentar no sirve', cuerpo)

    def test_reprocesar_en_bucle_se_corta(self):
        """Lote 2, ronda 2 (I1): volver a embeber lo ya visto (reconstruir el índice) tiene su propio tope diario
        (`ia_fragmentos_reindexacion_diarios_por_cuenta`; sin fila, 5 × el de nuevos): un reproceso en bucle se corta,
        con el aviso propio de indexación."""
        self.parametro(ia_disponible.PARAMETRO_INDEXACION, 3)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = get_embeddings_cached(ProveedorConEmbeddings(), SECRETO)
            pasadas = 0
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                for _ in range(20):
                    emb.embed_documents(['a', 'b', 'c'])
                    pasadas += 1
        self.assertEqual(pasadas, 6)
        self.assertEqual((error.exception.estado.origen, error.exception.estado.tope),
                         (ia_disponible.ORIGEN_INDEXACION, 15))
        self.assertIn('límite diario de indexación', self.aviso_duenio.call_args.args[5])

    def test_reindexar_con_su_propio_parametro(self):
        """Lote 2, ronda 2 (I1): el tope de lo ya visto se cambia con su parámetro."""
        self.parametro(ia_disponible.PARAMETRO_INDEXACION, 3)
        self.parametro(ia_disponible.PARAMETRO_REINDEXACION, 2)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = get_embeddings_cached(ProveedorConEmbeddings(), SECRETO)
            emb.embed_documents(['a', 'b'])
            emb.embed_documents(['a', 'b'])
            with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                emb.embed_documents(['a'])

    def test_cuenta_por_aprobar_cuenta_todo_como_nuevo(self):
        """Lote 2, ronda 2 (I1): en una cuenta por aprobar volver a embeber lo mismo gasta el tope de nuevos (y sigue el
        tope de prueba)."""
        self.por_aprobar()
        self.parametro(claves_defecto.PARAMETRO_TOPE_PRUEBA, 50_000)
        self.parametro(ia_disponible.PARAMETRO_INDEXACION, 3)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = get_embeddings_cached(ProveedorConEmbeddings(), SECRETO)
            emb.embed_documents(['a', 'b'])
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_documents(['a', 'b'])
        self.assertEqual((error.exception.estado.detalle, error.exception.estado.nuevos), ('dia', 2))


class Lote3Test(RondaFinalBase):
    """Lote 3 (2026-12-08): consumo de embeddings en `ConsumoTokenIA`, Redis caído al indexar, el 0 de los topes de
    indexación y el texto propio de un corte de indexación."""

    def setUp(self):
        super().setUp()
        from crm.models import ConsumoTokenIA
        self.consumos = ConsumoTokenIA.objects
        ia_disponible.registrar_embeddings_pendientes()
        self.consumos.all().delete()
        parche = mock.patch.object(topes_ia, '_avisar_duenio', return_value=True)
        parche.start()
        self.addCleanup(parche.stop)

    def embeddings(self):
        return get_embeddings_cached(ProveedorConEmbeddings(), SECRETO)

    def test_el_consumo_de_embeddings_se_registra_en_lote(self):
        """Revisión 2026-12-08 (lote 3, ronda 2): la indexación se registra de inmediato; la búsqueda, en lote."""
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            emb.embed_documents(['x' * 30])
            self.assertEqual(list(self.consumos.values_list('origen', flat=True)), ['indexacion'])
            with self.assertNumQueries(0):
                emb.embed_query('y' * 9)
        self.assertEqual(self.consumos.count(), 1)
        self.assertEqual(ia_disponible.registrar_embeddings_pendientes(), 1)
        filas = {f.origen: f for f in self.consumos.all()}
        self.assertEqual((filas['indexacion'].tokens_total, filas['busqueda'].tokens_total), (10, 3))
        self.assertEqual({(f.perfil_id, f.apikey_id) for f in filas.values()}, {(self.perfil.pk, self.plataforma.pk)})
        cache.clear()
        self.assertEqual(claves_defecto.consumo_plataforma_del_mes(self.perfil.pk), 10)

    def test_el_tope_de_prueba_corta_la_indexacion_y_no_la_busqueda(self):
        """Revisión 2026-12-08 (lote 3, ronda 3): el lote se corta antes de mandarlo si sus tokens estimados pasan lo que
        queda del tope de prueba (10 usados + 15 > 20)."""
        self.por_aprobar()
        self.parametro(claves_defecto.PARAMETRO_TOPE_PRUEBA, 20)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            emb.embed_documents(['a' * 30])
            ia_disponible.registrar_embeddings_pendientes()
            olvidar_memorias()
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_documents(['b' * 45])
            self.assertEqual(emb.embed_query('¿horario?'), [0.1, 0.2])
        self.assertEqual(error.exception.estado.origen, claves_defecto.PRUEBA)
        self.assertEqual(str(error.exception), ia_disponible.TEXTO_INDEXACION_PRUEBA)

    def test_sin_redis_la_indexacion_falla_cerrado_y_la_busqueda_sigue(self):
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            with mock.patch.object(ia_disponible, '_redis_ok', return_value=False):
                with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                    emb.embed_documents(['a'])
                self.assertEqual(emb.embed_query('¿horario?'), [0.1, 0.2])
        self.assertEqual(error.exception.estado.detalle, 'redis')
        self.assertIn('reintenta en unos minutos', str(error.exception))
        self.assertEqual(ia_disponible.ultimo_corte_de_indexacion(self.perfil.pk), ia_disponible.TEXTO_INDEXACION_REDIS)

    def test_el_cero_del_tope_de_nuevos_no_deja_sin_tope_a_los_ya_vistos(self):
        self.assertEqual(ia_disponible.topes_de_indexacion(), (20_000, 100_000))
        self.parametro(ia_disponible.PARAMETRO_INDEXACION, 0)
        self.assertEqual(ia_disponible.topes_de_indexacion(), (0, ia_disponible.REINDEXACION_SIN_TOPE_DE_NUEVOS))
        with mock.patch.object(ia_disponible, 'REINDEXACION_SIN_TOPE_DE_NUEVOS', 4), \
                ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            for _ in range(3):
                emb.embed_documents(['a', 'b'])
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_documents(['a', 'b'])
        self.assertEqual(error.exception.estado.tope, 4)

    def test_las_filas_de_parametros_explican_el_cero(self):
        """Revisión 2026-12-08 (lote 3, ronda 3): ahora se crean cinco filas; aquí se miran las dos primeras."""
        filas = ia_disponible.crear_parametros_de_indexacion()[:2]
        self.assertEqual([(f.clave, f.valor) for f in filas],
                         [(ia_disponible.PARAMETRO_INDEXACION, '20000'), (ia_disponible.PARAMETRO_REINDEXACION, '100000')])
        for fila in filas:
            self.assertIn('sin tope de indexación: no recomendado', fila.etiqueta)
        ParametroSistema.objects.filter(clave=ia_disponible.PARAMETRO_INDEXACION).update(valor='7')
        self.assertEqual(ia_disponible.crear_parametros_de_indexacion()[0].valor, '7')

    def test_el_corte_de_indexacion_trae_su_texto(self):
        self.parametro(ia_disponible.PARAMETRO_INDEXACION, 1)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            emb.embed_documents(['a'])
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_documents(['b'])
        self.assertEqual(str(error.exception), ia_disponible.TEXTO_INDEXACION_DIA)
        self.assertEqual(ia_disponible.ultimo_corte_de_indexacion(self.perfil.pk), ia_disponible.TEXTO_INDEXACION_DIA)


class Lote3Ronda2Test(RondaFinalBase):
    """Lote 3, ronda 2 (2026-12-08): los embeddings fuera de los topes globales, el volcado por tiempo y el reintento,
    la memoria sin marcas, el aviso a las cuentas con clave de chat propia y el último corte en el estado compartido."""

    def setUp(self):
        super().setUp()
        from crm.models import ConsumoTokenIA
        self.consumos = ConsumoTokenIA.objects
        ia_disponible.registrar_embeddings_pendientes()
        self.consumos.all().delete()
        parche = mock.patch.object(topes_ia, '_avisar_duenio', return_value=True)
        self.aviso_duenio = parche.start()
        self.addCleanup(parche.stop)

    def embeddings(self):
        return get_embeddings_cached(ProveedorConEmbeddings(), SECRETO)

    def test_una_indexacion_grande_no_mueve_el_consumo_global_ni_corta_a_otra_cuenta(self):
        self.parametro('tope_tokens_diario', 100)
        otra = PerfilNegocioIA.objects.create(usuario=Usuario.objects.create_user(username='otra_l3', password='x'))
        self.consumos.create(apikey=self.plataforma, perfil=otra, tokens_total=1_000_000, origen='indexacion')
        self.consumos.create(apikey=self.plataforma, perfil=otra, tokens_total=500, origen='busqueda')
        cache.clear()
        self.assertEqual(topes_ia.consumo_de_plataforma('dia'), 0)
        self.assertEqual(topes_ia.consumo_de_clave(self.plataforma), 0)
        self.assertFalse(topes_ia.evaluar_topes().cortar)
        self.agente(self.plataforma, perfil=self.perfil)
        self.entrante()
        self.assertIn(RESPUESTA, self.servicio.enviados)
        from seguridad import panel_admin
        nombres = [f['nombre'] for f in panel_admin.datos_ia(datetime.now())['funciones']]
        self.assertIn('Indexación de documentos', nombres)
        self.assertIn('Búsqueda en el conocimiento', nombres)

    def test_el_temporizador_vuelca_solo(self):
        """Revisión 2026-12-08 (lote 3, ronda 3): con un intervalo corto, el `threading.Timer` real vuelca en su propio
        hilo lo anotado, cierra su conexión a la base y termina (sin Redis real ni hilos colgados)."""
        import threading
        volcado, cerrado, hilos = threading.Event(), threading.Event(), []

        def volcar():
            hilos.append(threading.current_thread())
            pendientes = dict(ia_disponible._PENDIENTES)
            ia_disponible._PENDIENTES.clear()
            volcado.set()
            return len(pendientes)
        with mock.patch.object(ia_disponible, '_volcado_en_segundo_plano', return_value=True), \
                mock.patch.object(ia_disponible, 'LOTE_CONSUMO_SEG', 0.05), \
                mock.patch.object(ia_disponible, 'registrar_embeddings_pendientes', side_effect=volcar), \
                mock.patch('django.db.close_old_connections', side_effect=cerrado.set):
            ia_disponible.anotar_embeddings(None, 'huella', 'modelo', 'busqueda', 30)
            temporizador = ia_disponible._TEMPORIZADOR[0]
            self.assertIsInstance(temporizador, threading.Timer)
            self.assertTrue(volcado.wait(3))
            self.assertTrue(cerrado.wait(3))
            temporizador.join(3)
        self.assertFalse(temporizador.is_alive())
        self.assertIsNot(hilos[0], threading.main_thread())
        self.assertIsNone(ia_disponible._TEMPORIZADOR[0])

    def test_si_falla_la_base_reencola_una_vez(self):
        from crm.models import ConsumoTokenIA
        huella = autorizacion._huella(SECRETO)
        ia_disponible.anotar_embeddings(None, huella, 'modelo', 'busqueda', 30)
        with mock.patch.object(ConsumoTokenIA.objects, 'bulk_create', side_effect=RuntimeError('base caída')):
            self.assertEqual(ia_disponible.registrar_embeddings_pendientes(), 0)
        self.assertEqual(ia_disponible.registrar_embeddings_pendientes(), 1)
        self.assertEqual(self.consumos.get().tokens_total, 10)
        ia_disponible.anotar_embeddings(None, huella, 'modelo', 'busqueda', 30)
        with mock.patch.object(ConsumoTokenIA.objects, 'bulk_create', side_effect=RuntimeError('base caída')):
            ia_disponible.registrar_embeddings_pendientes()
            ia_disponible.registrar_embeddings_pendientes()
        self.assertEqual(ia_disponible._PENDIENTES, {})

    def test_la_memoria_no_deja_marcas_y_cuenta_como_nuevo(self):
        """Revisión 2026-12-08 (lote 3, ronda 3): la memoria tiene su propio tope (`ia_intercambios_memoria_diarios_por_
        cuenta`)."""
        self.parametro(ia_disponible.PARAMETRO_MEMORIA, 1)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_MENSAJES):
            emb = self.embeddings()
            with autorizacion.indexacion_sin_marcas():
                emb.embed_documents(['recuerdo'])
                with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                    emb.embed_documents(['recuerdo'])
        self.assertEqual(self.redis.tubos, 0)
        self.assertFalse(any(':visto:' in clave for clave in self.redis.datos))

    def test_aviso_del_umbral_a_una_cuenta_con_clave_de_chat_propia(self):
        claves_defecto.avisar_umbral(self.perfil.pk, 90, 100, claves_defecto.POR_DEFECTO)
        self.assertIn('dejarán de responder', self.aviso_duenio.call_args.args[5])
        ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-propia-umbral', proveedor=7,
                                modelo='deepseek-v4.1-flash')
        self.redis.datos.clear()
        claves_defecto.avisar_umbral(self.perfil.pk, 90, 100, claves_defecto.POR_DEFECTO)
        cuerpo = self.aviso_duenio.call_args.args[5]
        self.assertIn('la indexación de documentos se detendrá', cuerpo)
        self.assertIn('tus asistentes siguen respondiendo', cuerpo)
        self.assertNotIn('dejarán de responder', cuerpo)

    def test_el_ultimo_corte_vive_en_el_estado_compartido(self):
        self.parametro(ia_disponible.PARAMETRO_INDEXACION, 1)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            emb.embed_documents(['a'])
            with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                emb.embed_documents(['b'])
        import json
        self.assertEqual(json.loads(self.redis.valor(f'ia_indexacion:corte:{self.perfil.pk}')),
                         ia_disponible.TEXTO_INDEXACION_DIA)
        cache.clear()
        self.assertEqual(ia_disponible.ultimo_corte_de_indexacion(self.perfil.pk), ia_disponible.TEXTO_INDEXACION_DIA)


class Lote3Ronda3Test(RondaFinalBase):
    """Lote 3, ronda 3 (2026-12-08): techo de embeddings de las cuentas por aprobar (tope diario de fragmentos propio,
    lote que no cabe en lo que queda de la prueba y techo conjunto de tokens), contador propio de la memoria y la
    conexión del hilo de la memoria."""

    def setUp(self):
        super().setUp()
        from crm.models import ConsumoTokenIA
        self.consumos = ConsumoTokenIA.objects
        ia_disponible.registrar_embeddings_pendientes()
        self.consumos.all().delete()
        parche = mock.patch.object(topes_ia, '_avisar_duenio', return_value=True)
        parche.start()
        self.addCleanup(parche.stop)
        self.mandados = []
        original = EmbeddingsFalsos.embed_documents
        parche = mock.patch.object(EmbeddingsFalsos, 'embed_documents', autospec=True,
                                   side_effect=lambda yo, textos: self.mandados.append(len(textos)) or original(yo, textos))
        parche.start()
        self.addCleanup(parche.stop)

    def embeddings(self):
        return get_embeddings_cached(ProveedorConEmbeddings(), SECRETO)

    def por_aprobar_con_prueba(self, prueba=10_000_000):
        self.por_aprobar()
        self.parametro(claves_defecto.PARAMETRO_TOPE_PRUEBA, prueba)
        self.parametro(claves_defecto.PARAMETRO_TOPE_DIA_PRUEBA, 0)

    def test_tope_de_fragmentos_por_aprobar_antes_de_mandar(self):
        self.por_aprobar_con_prueba()
        self.parametro(ia_disponible.PARAMETRO_POR_APROBAR, 3)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_documents(['a', 'b', 'c', 'd'])
            emb.embed_documents(['a', 'b', 'c'])
        self.assertEqual((error.exception.estado.detalle, error.exception.estado.tope), ('lote', 3))
        self.assertEqual(self.mandados, [3])
        self.assertEqual(ia_disponible.topes_de_indexacion()[0], 20_000)

    def test_sin_fila_el_tope_por_aprobar_es_200(self):
        self.por_aprobar_con_prueba()
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_documents([f'f{i}' for i in range(201)])
        self.assertEqual(error.exception.estado.tope, 200)
        self.assertEqual(self.mandados, [])

    def test_techo_conjunto_de_las_cuentas_por_aprobar(self):
        self.por_aprobar_con_prueba()
        llave = f'ia_embeddings_por_aprobar:{datetime.now():%Y%m%d}'
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            base = self.redis.valor(llave) or 0
            self.parametro(ia_disponible.PARAMETRO_TECHO_POR_APROBAR, base + 10)
            emb.embed_documents(['a' * 30])
            self.assertEqual(self.redis.valor(llave), base + 10)
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_documents(['b' * 3])
        self.assertEqual(error.exception.estado.detalle, 'techo')
        self.assertEqual(str(error.exception), ia_disponible.TEXTO_INDEXACION_TECHO)
        self.assertEqual(self.redis.valor(llave), base + 10)
        self.assertEqual(self.mandados, [1])

    def test_el_techo_se_devuelve_si_falla_el_proveedor(self):
        self.por_aprobar_con_prueba()
        llave = f'ia_embeddings_por_aprobar:{datetime.now():%Y%m%d}'
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            base = self.redis.valor(llave) or 0
            with mock.patch.object(EmbeddingsFalsos, 'embed_documents', side_effect=RuntimeError('proveedor')):
                with self.assertRaises(RuntimeError):
                    emb.embed_documents(['a' * 30])
        self.assertEqual(self.redis.valor(llave), base)

    def test_sin_redis_el_techo_falla_cerrado(self):
        self.por_aprobar_con_prueba()
        self.parametro(ia_disponible.PARAMETRO_INDEXACION, 0)
        self.parametro(ia_disponible.PARAMETRO_REINDEXACION, 0)
        self.parametro(ia_disponible.PARAMETRO_POR_APROBAR, 0)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            with mock.patch.object(ia_disponible, '_redis_ok', return_value=False):
                with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                    emb.embed_documents(['a'])
        self.assertEqual(error.exception.estado.detalle, 'redis')
        self.assertEqual(self.mandados, [])

    def test_la_busqueda_de_las_cuentas_por_aprobar_tambien_entra_en_el_techo(self):
        """Revisión 2026-12-08 (lote 4): la búsqueda reserva al embeber cada consulta (no al construir el cliente) en su
        propio techo, `ia_tokens_busqueda_diarios_por_aprobar`."""
        self.por_aprobar_con_prueba()
        self.parametro(ia_disponible.PARAMETRO_TECHO_BUSQUEDA_POR_APROBAR, ia_disponible.TOKENS_POR_BUSQUEDA_ESTIMADOS + 10)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_MENSAJES):
            emb = self.embeddings()
            emb.embed_query('hola')
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                emb.embed_query('hola')
        self.assertEqual(error.exception.estado.origen, ia_disponible.ORIGEN_EMBEDDINGS)

    def test_la_memoria_tiene_su_propio_contador(self):
        self.parametro(ia_disponible.PARAMETRO_INDEXACION, 1)
        self.parametro(ia_disponible.PARAMETRO_MEMORIA, 2)
        dia = f'{datetime.now():%Y%m%d}'
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_MENSAJES):
            emb = self.embeddings()
            with autorizacion.indexacion_sin_marcas():
                emb.embed_documents(['uno'])
                emb.embed_documents(['dos'])
            emb.embed_documents(['documento'])
            with autorizacion.indexacion_sin_marcas():
                with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                    emb.embed_documents(['tres'])
        self.assertEqual(self.redis.valor(f'ia_indexacion:memoria:{self.perfil.pk}:{dia}'), 2)
        self.assertEqual(self.redis.valor(f'ia_indexacion:nuevos:{self.perfil.pk}:{dia}'), 1)

    def test_las_filas_nuevas_de_parametros(self):
        """Revisión 2026-12-08 (lote 4): el lote 4 agrega dos filas más al final; aquí se miran las de la ronda 3."""
        claves = [fila.clave for fila in ia_disponible.crear_parametros_de_indexacion()]
        self.assertEqual(claves[2:5], [ia_disponible.PARAMETRO_POR_APROBAR, ia_disponible.PARAMETRO_TECHO_POR_APROBAR,
                                      ia_disponible.PARAMETRO_MEMORIA])
        self.assertEqual(ParametroSistema.objects.get(clave=ia_disponible.PARAMETRO_POR_APROBAR).valor, '200')
        self.assertEqual(ParametroSistema.objects.get(clave=ia_disponible.PARAMETRO_TECHO_POR_APROBAR).valor, '500000')

    def test_el_hilo_de_la_memoria_cierra_su_conexion(self):
        import threading
        from agents_ai.memoria import rag_conversaciones
        cerrado = threading.Event()
        with mock.patch.object(rag_conversaciones, 'guardar_interaccion', side_effect=RuntimeError('falla')), \
                mock.patch('django.db.close_old_connections', side_effect=cerrado.set):
            rag_conversaciones.guardar_interaccion_async(1, object(), 'p', 'r')
            self.assertTrue(cerrado.wait(3))


class Lote4Test(RondaFinalBase):
    """Lote 4 (2026-12-08): la búsqueda de una cuenta por aprobar reserva por su tamaño, tiene su propio tope diario y
    su propio techo conjunto (aparte de la indexación), y la memoria de conversación tiene su propio texto y no avisa
    al dueño cada día."""

    def setUp(self):
        super().setUp()
        parche = mock.patch.object(topes_ia, '_avisar_duenio', return_value=True)
        self.aviso_duenio = parche.start()
        self.addCleanup(parche.stop)
        self.dia = f'{datetime.now():%Y%m%d}'

    def embeddings(self):
        return get_embeddings_cached(ProveedorConEmbeddings(), SECRETO)

    def por_aprobar_con_prueba(self):
        self.por_aprobar()
        self.parametro(claves_defecto.PARAMETRO_TOPE_PRUEBA, 10_000_000)
        self.parametro(claves_defecto.PARAMETRO_TOPE_DIA_PRUEBA, 0)

    def test_la_busqueda_reserva_por_su_tamano_con_un_minimo_y_devuelve_si_falla(self):
        self.por_aprobar_con_prueba()
        llave = f'ia_busqueda_por_aprobar:{self.dia}'
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_MENSAJES):
            emb = self.embeddings()
            emb.embed_query('x' * 300)
            self.assertEqual(self.redis.valor(llave), 100)
            emb.embed_query('y')
            self.assertEqual(self.redis.valor(llave), 150)
            with mock.patch.object(EmbeddingsFalsos, 'embed_query', side_effect=RuntimeError('proveedor')):
                with self.assertRaises(RuntimeError):
                    emb.embed_query('z' * 600)
        self.assertEqual(self.redis.valor(llave), 150)
        self.assertIsNone(self.redis.valor(f'ia_embeddings_por_aprobar:{self.dia}'))

    def test_tope_diario_de_busquedas_por_aprobar(self):
        self.por_aprobar_con_prueba()
        self.parametro(ia_disponible.PARAMETRO_BUSQUEDAS_POR_APROBAR, 2)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_MENSAJES):
            emb = self.embeddings()
            emb.embed_query('uno')
            emb.embed_query('dos')
            with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                emb.embed_query('tres')
        self.assertEqual(self.redis.valor(f'ia_busquedas_por_aprobar:{self.perfil.pk}:{self.dia}'), 2)

    def test_agotar_un_techo_no_corta_el_otro(self):
        self.por_aprobar_con_prueba()
        self.parametro(ia_disponible.PARAMETRO_TECHO_POR_APROBAR, 1)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                emb.embed_documents(['a' * 30])
            self.assertEqual(emb.embed_query('¿horario?'), [0.1, 0.2])
        self.parametro(ia_disponible.PARAMETRO_TECHO_POR_APROBAR, 500_000)
        self.parametro(ia_disponible.PARAMETRO_TECHO_BUSQUEDA_POR_APROBAR, 1)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_VECTORIZAR):
            emb = self.embeddings()
            with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                emb.embed_query('¿horario?')
            self.assertEqual(len(emb.embed_documents(['a' * 30])), 1)

    def test_una_cuenta_aprobada_no_cuenta_busquedas_por_aprobar(self):
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_MENSAJES):
            emb = self.embeddings()
            emb.embed_query('hola')
        self.assertFalse(any('por_aprobar' in clave for clave in self.redis.datos))

    def test_la_memoria_tiene_su_texto_y_no_avisa_al_dueno(self):
        self.parametro(ia_disponible.PARAMETRO_MEMORIA, 1)
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_MENSAJES):
            emb = self.embeddings()
            with autorizacion.indexacion_sin_marcas():
                emb.embed_documents(['uno'])
                for texto in ('dos', 'tres'):
                    with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                        emb.embed_documents([texto])
        self.assertEqual(error.exception.estado.origen, ia_disponible.ORIGEN_MEMORIA)
        self.assertEqual(str(error.exception), ia_disponible.TEXTO_MEMORIA)
        self.assertNotIn('documento', ia_disponible.TEXTO_MEMORIA)
        self.aviso_duenio.assert_not_called()
        self.assertFalse(any('Bug' in t for t in self.titulos()))
        self.assertEqual(ia_disponible.cuentas_sin_memoria_hoy(), 1)

    def test_las_filas_nuevas_de_parametros(self):
        claves = [fila.clave for fila in ia_disponible.crear_parametros_de_indexacion()]
        self.assertEqual(claves[5:], [ia_disponible.PARAMETRO_BUSQUEDAS_POR_APROBAR,
                                      ia_disponible.PARAMETRO_TECHO_BUSQUEDA_POR_APROBAR])
        self.assertEqual(ParametroSistema.objects.get(clave=ia_disponible.PARAMETRO_BUSQUEDAS_POR_APROBAR).valor, '200')
