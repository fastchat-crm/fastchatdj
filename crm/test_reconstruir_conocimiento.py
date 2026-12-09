"""Reconstrucción del conocimiento del agente: UNA sola reconstrucción por guardado de detalles, los detalles
desactivados salen del contexto estático y de FAISS, una key sin embeddings o que falla no corta (se prueba la
siguiente) y la acción `procesaragente` usa la misma función. Base SQLite en memoria, MEDIA_ROOT temporal, keys
falsas y embeddings falsos (sin red):

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_reconstruir_conocimiento
"""
import hashlib
import json
import os
import shutil
import tempfile
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import RequestFactory, TestCase, override_settings  # noqa: E402
from langchain_core.embeddings import Embeddings  # noqa: E402

from agents_ai.rag import indice_atomico  # noqa: E402
from autenticacion.models import Usuario  # noqa: E402
from crm import models as crm_models  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, DetalleAgentesAI, PerfilNegocioIA  # noqa: E402
from crm.view_mientrenamiento import guardar_detalles_agente  # noqa: E402

_entorno = {}
SECRETO = 'sk-prueba-falsa-conocimiento-0000'


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class EmbeddingsFalsos(Embeddings):
    def _vector(self, texto):
        v = [0.0] * 32
        for palabra in texto.lower().split():
            v[int(hashlib.md5(palabra.encode()).hexdigest(), 16) % 32] += 1.0
        norma = sum(x * x for x in v) ** 0.5 or 1.0
        return [x / norma for x in v]

    def embed_documents(self, textos):
        return [self._vector(t) for t in textos]

    def embed_query(self, texto):
        return self._vector(texto)


def proveedor_falso(fallan=()):
    """Sustituto de get_provider: embeddings falsos; los proveedores en `fallan` lanzan al embeber."""
    def _get(proveedor):
        def _emb(apikey, base_url=None):
            if proveedor in fallan:
                raise RuntimeError(f'embeddings rechazados por el proveedor {proveedor}')
            return EmbeddingsFalsos()
        return SimpleNamespace(name=str(proveedor), get_embeddings=_emb)
    return _get


def texto_grande(marca, veces=1700):
    """Más de 40 000 caracteres: obliga a FAISS. Cada fragmento lleva la marca."""
    return ' '.join(f'{marca} línea {i} del catálogo.' for i in range(veces))


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = Usuario.objects.create(username='dueno_rc', email='rc@ejemplo.com', is_staff=True,
                                             is_superuser=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.usuario, nombre_empresa='Pizzería Inventada')

    def setUp(self):
        cache.clear()
        self.media = tempfile.mkdtemp(prefix='media_rc_')
        self.ajustes = override_settings(MEDIA_ROOT=self.media)
        self.ajustes.enable()
        # crm/models.py importa `fastchatdj.settings` directo (no django.conf): override_settings no lo alcanza.
        self.media_modelos = mock.patch.object(crm_models.settings, 'MEDIA_ROOT', self.media)
        self.media_modelos.start()
        self.proveedor = mock.patch('agents_ai.rag.vectorstore.get_provider', side_effect=proveedor_falso())
        self.proveedor.start()
        self.agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Agente RC')
        self.clave = ApiKeyIA.objects.create(perfil=self.perfil, descripcion=SECRETO, alias='Gemini', proveedor=2,
                                             modelo='gemini-2.0-flash')
        self.agente.apikey.set([self.clave])

    def tearDown(self):
        self.proveedor.stop()
        self.media_modelos.stop()
        self.ajustes.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def textos_del_indice(self):
        self.agente.refresh_from_db()
        ruta = os.path.join(self.media, self.agente.vectorstore_path)
        vs, _ = indice_atomico.cargar_faiss(ruta, EmbeddingsFalsos())
        return ' '.join(d.page_content for d in vs.docstore._dict.values())


class UnaReconstruccionTest(Base):
    def test_guardar_varios_detalles_reconstruye_una_sola_vez(self):
        datos = [{'tipo': 3, 'descripcion': f'Texto {i} del menú'} for i in range(4)]
        with mock.patch.object(DetalleAgentesAI, 'reconstruir_conocimiento',
                               wraps=DetalleAgentesAI.reconstruir_conocimiento) as reconstruir:
            self.assertTrue(guardar_detalles_agente(self.agente, datos, {}))
        self.assertEqual(reconstruir.call_count, 1)
        self.agente.refresh_from_db()
        for i in range(4):
            self.assertIn(f'Texto {i} del menú', self.agente.contexto_estatico)

    def test_una_sola_extraccion_y_un_solo_indice(self):
        datos = [{'tipo': 3, 'descripcion': texto_grande(f'M{i}', 700)} for i in range(3)]
        original = crm_models.VectorStoreManager.build_and_save
        with mock.patch.object(crm_models.VectorStoreManager, 'build_and_save', autospec=True,
                               side_effect=original) as armar:
            guardar_detalles_agente(self.agente, datos, {})
        self.assertEqual(armar.call_count, 1)
        self.agente.refresh_from_db()
        self.assertTrue(self.agente.vectorstore_path)

    def test_solo_enlaces_no_reconstruye(self):
        datos = [{'tipo': 1, 'enlace': 'https://ejemplo.com/api', 'descripcion': 'catálogo'}]
        with mock.patch.object(DetalleAgentesAI, 'reconstruir_conocimiento') as reconstruir:
            guardar_detalles_agente(self.agente, datos, {})
        reconstruir.assert_not_called()

    def test_save_suelto_sigue_reconstruyendo(self):
        with mock.patch.object(DetalleAgentesAI, 'reconstruir_conocimiento') as reconstruir:
            DetalleAgentesAI.objects.create(agente=self.agente, tipo=3, descripcion='Horario 9 a 18')
        reconstruir.assert_called_once_with(self.agente)


class DetalleDesactivadoTest(Base):
    def test_sale_del_contexto_estatico(self):
        guardar_detalles_agente(self.agente, [{'tipo': 3, 'descripcion': 'PROMO-VIGENTE'},
                                              {'tipo': 3, 'descripcion': 'PROMO-VENCIDA'}], {})
        vigente = DetalleAgentesAI.objects.get(descripcion='PROMO-VIGENTE')
        guardar_detalles_agente(self.agente, [{'id': vigente.id, 'tipo': 3, 'descripcion': 'PROMO-VIGENTE'}], {})
        self.agente.refresh_from_db()
        self.assertIn('PROMO-VIGENTE', self.agente.contexto_estatico)
        self.assertNotIn('PROMO-VENCIDA', self.agente.contexto_estatico)
        self.assertFalse(DetalleAgentesAI.objects.get(descripcion='PROMO-VENCIDA').status)

    def test_sale_del_indice_faiss_y_del_contexto(self):
        guardar_detalles_agente(self.agente, [{'tipo': 3, 'descripcion': texto_grande('QUEDA')},
                                              {'tipo': 3, 'descripcion': texto_grande('BORRADO')}], {})
        self.assertIn('BORRADO', self.textos_del_indice())
        queda = DetalleAgentesAI.objects.filter(descripcion__startswith='QUEDA').get()
        guardar_detalles_agente(self.agente, [{'id': queda.id, 'tipo': 3, 'descripcion': queda.descripcion}], {})
        textos = self.textos_del_indice()
        self.assertIn('QUEDA', textos)
        self.assertNotIn('BORRADO', textos)
        self.assertNotIn('BORRADO', self.agente.contexto_estatico)

    def test_quitar_todo_vacia_contexto_e_indice(self):
        guardar_detalles_agente(self.agente, [{'tipo': 3, 'descripcion': 'Único texto'}], {})
        enlace = [{'tipo': 1, 'enlace': 'https://ejemplo.com/api', 'descripcion': 'api'}]
        guardar_detalles_agente(self.agente, enlace, {})
        self.agente.refresh_from_db()
        self.assertIsNone(self.agente.contexto_estatico)
        self.assertIsNone(self.agente.vectorstore_path)

    def test_si_faiss_falla_tras_una_baja_no_se_sirve_el_indice_viejo(self):
        guardar_detalles_agente(self.agente, [{'tipo': 3, 'descripcion': texto_grande('QUEDA')},
                                              {'tipo': 3, 'descripcion': texto_grande('BORRADO')}], {})
        queda = DetalleAgentesAI.objects.filter(descripcion__startswith='QUEDA').get()
        with mock.patch('agents_ai.rag.vectorstore.get_provider', side_effect=proveedor_falso(fallan=(2,))):
            guardar_detalles_agente(self.agente, [{'id': queda.id, 'tipo': 3, 'descripcion': queda.descripcion}], {})
        self.agente.refresh_from_db()
        self.assertIsNone(self.agente.vectorstore_path)
        self.assertNotIn('BORRADO', self.agente.contexto_estatico)

    def test_texto_que_pasa_a_enlace_sale_del_conocimiento(self):
        guardar_detalles_agente(self.agente, [{'tipo': 3, 'descripcion': 'TEXTO-QUE-CAMBIA'},
                                              {'tipo': 3, 'descripcion': 'OTRO'}], {})
        cambia = DetalleAgentesAI.objects.get(descripcion='TEXTO-QUE-CAMBIA')
        otro = DetalleAgentesAI.objects.get(descripcion='OTRO')
        guardar_detalles_agente(self.agente, [
            {'id': cambia.id, 'tipo': 1, 'enlace': 'https://ejemplo.com/x', 'descripcion': 'api'},
            {'id': otro.id, 'tipo': 3, 'descripcion': 'OTRO'}], {})
        self.agente.refresh_from_db()
        self.assertNotIn('TEXTO-QUE-CAMBIA', self.agente.contexto_estatico)

    def test_error_a_mitad_igual_reconstruye_lo_guardado(self):
        ajeno = AgentesIA.objects.create(perfil=self.perfil, nombre='Ajeno 2')
        det = DetalleAgentesAI.objects.create(agente=ajeno, tipo=3, descripcion='DEL AJENO')
        datos = [{'tipo': 3, 'descripcion': 'GUARDADO-ANTES-DEL-ERROR'},
                 {'id': det.id, 'tipo': 3, 'descripcion': 'intento'}]
        self.assertFalse(guardar_detalles_agente(self.agente, datos, {}))
        self.agente.refresh_from_db()
        self.assertIn('GUARDADO-ANTES-DEL-ERROR', self.agente.contexto_estatico)

    def test_bajas_reindexan_weaviate_tras_el_commit(self):
        guardar_detalles_agente(self.agente, [{'tipo': 3, 'descripcion': 'A'}, {'tipo': 3, 'descripcion': 'B'}], {})
        a = DetalleAgentesAI.objects.get(descripcion='A')
        with mock.patch('agents_ai.indexador_conocimiento.reindexar_agente') as reindexar:
            with self.captureOnCommitCallbacks(execute=True):
                guardar_detalles_agente(self.agente, [{'id': a.id, 'tipo': 3, 'descripcion': 'A'}], {})
        reindexar.assert_called_once_with(self.agente)

    def test_sin_bajas_no_reindexa_weaviate(self):
        with mock.patch('agents_ai.indexador_conocimiento.reindexar_agente') as reindexar:
            with self.captureOnCommitCallbacks(execute=True):
                guardar_detalles_agente(self.agente, [{'tipo': 3, 'descripcion': 'Nuevo'}], {})
        reindexar.assert_not_called()

    def test_detalle_de_otro_agente_no_se_toca(self):
        ajeno = AgentesIA.objects.create(perfil=self.perfil, nombre='Ajeno')
        det = DetalleAgentesAI.objects.create(agente=ajeno, tipo=3, descripcion='DEL AJENO')
        guardar_detalles_agente(self.agente, [{'id': det.id, 'tipo': 3, 'descripcion': 'intento'}], {})
        det.refresh_from_db()
        self.assertEqual((det.descripcion, det.status), ('DEL AJENO', True))


class ClavesTest(Base):
    def _keys(self):
        self.sin_emb = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-claude', alias='Claude',
                                               proveedor=4, modelo='claude-x', es_default=True)
        self.mala = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-gemini-mala', alias='Mala',
                                            proveedor=2, modelo='gemini-2.0-flash')
        self.buena = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-gemini-buena', alias='Buena',
                                             proveedor=2, modelo='gemini-2.0-flash')
        self.otra = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-openai', alias='OpenAI',
                                            proveedor=3, modelo='gpt-4o-mini')
        self.apagada = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-apagada', alias='Apagada',
                                               proveedor=2, modelo='gemini-2.0-flash', estado=False)
        self.agente.apikey.set([self.sin_emb, self.mala, self.buena, self.otra, self.apagada])

    def test_candidatas_solo_activas_y_del_mismo_proveedor(self):
        self._keys()
        candidatas = crm_models._claves_para_embeddings(self.agente)
        self.assertEqual([c.alias for c in candidatas], ['Mala', 'Buena'])
        self.assertEqual(crm_models._PROVEEDORES_EMBEDDINGS_CONSULTOR, (2, 3, 8))
        from agents_ai.agente_consultor import AgenteConsultor
        self.assertEqual(AgenteConsultor._PROVEEDORES_CON_EMBEDDINGS, crm_models._PROVEEDORES_EMBEDDINGS_CONSULTOR)

    def test_principal_es_la_key_activa_si_tiene_embeddings(self):
        self._keys()
        with mock.patch.object(AgentesIA, 'apikey_activa', return_value=self.otra):
            self.assertEqual([c.alias for c in crm_models._claves_para_embeddings(self.agente)], ['OpenAI'])

    def test_si_una_key_falla_usa_el_respaldo_del_mismo_proveedor_y_avisa(self):
        self._keys()
        DetalleAgentesAI(agente=self.agente, tipo=3, descripcion=texto_grande('X')).save(reconstruir=False)
        llamadas = []

        def _get(proveedor):
            def _emb(apikey, base_url=None):
                llamadas.append(apikey)
                if apikey == 'sk-falsa-gemini-mala':
                    raise RuntimeError('clave rechazada')
                return EmbeddingsFalsos()
            return SimpleNamespace(name=str(proveedor), get_embeddings=_emb)

        with mock.patch('agents_ai.rag.vectorstore.get_provider', side_effect=_get), \
                self.assertLogs('crm.models', level='WARNING') as registro:
            resultado = DetalleAgentesAI.reconstruir_conocimiento(self.agente)
        self.assertEqual((resultado['modo'], resultado['faiss_ok']), ('faiss', True))
        self.assertEqual(llamadas, ['sk-falsa-gemini-mala', 'sk-falsa-gemini-buena'])
        self.assertTrue(any(f'respaldo #{self.buena.id}' in r for r in registro.output))
        self.assertFalse(any('sk-falsa' in r for r in registro.output))
        manifiesto = indice_atomico.leer_manifiesto(os.path.join(self.media, self.agente.vectorstore_path))
        self.assertEqual((manifiesto['proveedor'], manifiesto['apikey_id']), (2, self.buena.id))
        self.assertEqual(manifiesto['dimension'], 32)
        errores = cache.get(f'entrenamiento_errores_{self.agente.id}') or []
        self.assertTrue(any(f'#{self.mala.id}' in e for e in errores))
        self.assertFalse(any('sk-falsa' in e for e in errores))

    def test_extrae_una_sola_vez_aunque_falle_una_key(self):
        self._keys()
        DetalleAgentesAI(agente=self.agente, tipo=3, descripcion=texto_grande('X')).save(reconstruir=False)
        original_guardar = crm_models.VectorStoreManager.build_and_save
        intentos = []

        def _guardar(vsm, docs, nombre, manifiesto=None):
            intentos.append(manifiesto['apikey_id'])
            if len(intentos) == 1:
                raise RuntimeError('cuota agotada')
            return original_guardar(vsm, docs, nombre, manifiesto=manifiesto)

        original_fragmentar = crm_models.VectorStoreManager.build_from_string
        with mock.patch.object(crm_models.VectorStoreManager, 'build_and_save', autospec=True,
                               side_effect=_guardar), \
                mock.patch.object(crm_models.VectorStoreManager, 'build_from_string', autospec=True,
                                  side_effect=original_fragmentar) as fragmentar:
            resultado = DetalleAgentesAI.reconstruir_conocimiento(self.agente)
        self.assertTrue(resultado['faiss_ok'])
        self.assertEqual(intentos, [self.mala.id, self.buena.id])
        self.assertEqual(fragmentar.call_count, 1)

    def test_sin_keys_validas_no_arma_indice(self):
        self.agente.apikey.set([ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-claude-2',
                                                        alias='Solo Claude', proveedor=4, modelo='claude-x')])
        with mock.patch.object(AgentesIA, 'apikey_activa', return_value=None):
            self.assertEqual(crm_models._claves_para_embeddings(self.agente), [])


class ConsultorManifiestoTest(Base):
    """El consultor consulta con el proveedor de embeddings con que se armó el índice."""

    def _consultor(self, proveedor_chat):
        from agents_ai.agente_consultor import AgenteConsultor
        c = AgenteConsultor.__new__(AgenteConsultor)
        c._provider_obj = SimpleNamespace(name=str(proveedor_chat))
        c.agente = self.agente
        c.vectorstore_path = os.path.join(self.media, 'vectorstores', f'agente_{self.agente.id}')
        return c

    def _indice(self, proveedor, apikey_id):
        from langchain_community.vectorstores import FAISS
        from langchain_core.documents import Document
        vs = FAISS.from_documents([Document(page_content='menú')], EmbeddingsFalsos())
        indice_atomico.guardar_faiss_atomico(vs, os.path.join(self.media, 'vectorstores', f'agente_{self.agente.id}'),
                                             manifiesto={'proveedor': proveedor, 'apikey_id': apikey_id})

    def test_usa_la_key_del_proveedor_del_indice(self):
        openai = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-falsa-openai-2', alias='OpenAI',
                                         proveedor=3, modelo='gpt-4o-mini')
        self.agente.apikey.add(openai)
        self._indice(3, openai.id)
        usados = []
        with mock.patch('agents_ai.agente_consultor.get_provider',
                        side_effect=lambda p: SimpleNamespace(name=str(p))), \
                mock.patch('agents_ai.agente_consultor.get_embeddings_cached',
                           side_effect=lambda prov, clave, base_url=None: usados.append(clave) or 'emb'):
            self.assertEqual(self._consultor(2)._embeddings_del_manifiesto(), 'emb')
        self.assertEqual(usados, ['sk-falsa-openai-2'])

    def test_mismo_proveedor_no_cambia_nada(self):
        self._indice(2, self.clave.id)
        with mock.patch('agents_ai.agente_consultor.get_provider',
                        side_effect=lambda p: SimpleNamespace(name=str(p))):
            self.assertIsNone(self._consultor(2)._embeddings_del_manifiesto())

    def test_avisa_si_la_dimension_de_la_consulta_no_coincide(self):
        self._indice(2, self.clave.id)
        consultor = self._consultor(2)
        with mock.patch('agents_ai.agente_consultor.get_provider',
                        side_effect=lambda p: SimpleNamespace(name=str(p))):
            consultor._embeddings_del_manifiesto()
        self.assertEqual(consultor._manifiesto_indice['dimension'], 32)
        with self.assertLogs('agents_ai.agente_consultor', level='WARNING') as registro:
            consultor._avisar_dimension_distinta([0.1] * 768)
        self.assertIn('768', registro.output[0])
        with self.assertRaises(AssertionError), self.assertLogs('agents_ai.agente_consultor', level='WARNING'):
            consultor._avisar_dimension_distinta([0.1] * 32)

    def test_sin_key_del_proveedor_avisa_y_sigue(self):
        self._indice(3, 999)
        with mock.patch('agents_ai.agente_consultor.get_provider',
                        side_effect=lambda p: SimpleNamespace(name=str(p))), \
                self.assertLogs('agents_ai.agente_consultor', level='WARNING'):
            self.assertIsNone(self._consultor(2)._embeddings_del_manifiesto())


class ProcesarAgenteTest(Base):
    def vista(self, datos):
        from crm.view_mientrenamiento import entrenamiento_ia_view
        peticion = RequestFactory().post('/crm/entrenamiento/', datos)
        peticion.user = self.usuario
        with mock.patch('seguridad.perfiles.respuesta_por_perfil', return_value=None), \
                mock.patch('crm.view_mientrenamiento.addData'), \
                mock.patch('agents_ai.indexador_conocimiento.reindexar_agente',
                           return_value={'ok': True, 'indexados': 0}) as reindexar:
            respuesta = entrenamiento_ia_view(peticion)
        return json.loads(respuesta.content), reindexar

    def test_sin_documentos_avisa_y_no_reindexa(self):
        dato, reindexar = self.vista({'action': 'procesaragente', 'id': self.agente.id})
        self.assertEqual(dato, {'error': True, 'message': 'No hay archivos ni textos cargados en este agente.'})
        reindexar.assert_not_called()

    def test_contexto_estatico_con_la_funcion_compartida(self):
        DetalleAgentesAI(agente=self.agente, tipo=3, descripcion='Menú corto').save(reconstruir=False)
        with mock.patch.object(DetalleAgentesAI, 'reconstruir_conocimiento',
                               wraps=DetalleAgentesAI.reconstruir_conocimiento) as reconstruir:
            dato, reindexar = self.vista({'action': 'procesaragente', 'id': self.agente.id})
        reconstruir.assert_called_once()
        self.assertFalse(dato['error'])
        self.assertIn('Contexto estático listo (sin FAISS)', dato['message'])
        reindexar.assert_called_once()
        self.agente.refresh_from_db()
        self.assertEqual(self.agente.contexto_estatico, 'Menú corto')

    def test_documento_grande_arma_faiss(self):
        DetalleAgentesAI(agente=self.agente, tipo=3, descripcion=texto_grande('G')).save(reconstruir=False)
        dato, _ = self.vista({'action': 'procesaragente', 'id': self.agente.id})
        self.assertIn('Documento grande → FAISS + contexto estático', dato['message'])
        self.assertIn('G línea', self.textos_del_indice())

    def test_si_faiss_falla_el_mensaje_lo_dice(self):
        DetalleAgentesAI(agente=self.agente, tipo=3, descripcion=texto_grande('G')).save(reconstruir=False)
        with mock.patch('agents_ai.rag.vectorstore.get_provider', side_effect=proveedor_falso(fallan=(2,))):
            dato, _ = self.vista({'action': 'procesaragente', 'id': self.agente.id})
        self.assertNotIn('Documento grande → FAISS', dato['message'])
        self.assertIn('no se pudo armar FAISS', dato['message'])

    def test_si_se_corto_la_indexacion_dice_el_texto_propio(self):
        """Revisión 2026-12-08 (lote 3): si FAISS no se armó porque se cortó la indexación con la IA de la plataforma, la
        pantalla dice el texto propio del corte (reintenta mañana o pide al administrador), no el genérico."""
        from crm import ia_disponible
        DetalleAgentesAI(agente=self.agente, tipo=3, descripcion=texto_grande('G')).save(reconstruir=False)
        with mock.patch('agents_ai.rag.vectorstore.get_provider', side_effect=proveedor_falso(fallan=(2,))), \
                mock.patch.object(ia_disponible, 'ultimo_corte_de_indexacion',
                                  return_value=ia_disponible.TEXTO_INDEXACION_DIA) as corte:
            dato, _ = self.vista({'action': 'procesaragente', 'id': self.agente.id})
        corte.assert_called_once_with(self.perfil.pk)
        self.assertIn('no se pudo armar FAISS. ' + ia_disponible.TEXTO_INDEXACION_DIA, dato['message'])
        self.assertNotIn('Revisa las API Keys', dato['message'])

    def test_agente_de_otro_perfil_no_se_procesa(self):
        otro = Usuario.objects.create(username='otro_rc', email='otro_rc@ejemplo.com', is_staff=True)
        perfil_otro = PerfilNegocioIA.objects.create(usuario=otro, nombre_empresa='Otra')
        ajeno = AgentesIA.objects.create(perfil=perfil_otro, nombre='Ajeno')
        DetalleAgentesAI(agente=ajeno, tipo=3, descripcion='secreto ajeno').save(reconstruir=False)
        with mock.patch.object(DetalleAgentesAI, 'reconstruir_conocimiento') as reconstruir:
            dato, _ = self.vista({'action': 'procesaragente', 'id': ajeno.id})
        reconstruir.assert_not_called()
        self.assertTrue(dato[0]['error'])
