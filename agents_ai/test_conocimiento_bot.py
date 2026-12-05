"""Pruebas del lote de conocimiento del bot: tokenizador BM25, descarte de puntaje 0, fusión RRF, uso de fetch_k,
fragmentación única, guardado atómico de FAISS sin estados mezclados y candado de memoria con falla abierta. Sin base
de datos ni red: embeddings falsos y deterministas, índices en carpetas temporales.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py agents_ai.test_conocimiento_bot
"""
import hashlib
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import override_settings  # noqa: E402
from langchain_community.vectorstores import FAISS  # noqa: E402
from langchain_core.documents import Document  # noqa: E402
from langchain_core.embeddings import Embeddings  # noqa: E402

from agents_ai.consultor import retrieval  # noqa: E402
from agents_ai.memoria import rag_conversaciones  # noqa: E402
from agents_ai.rag import indice_atomico, vectorstore  # noqa: E402


class EmbeddingsFalsos(Embeddings):
    """Bolsa de palabras con hash, normalizada: determinista y sin red."""

    def __init__(self, dimension=64):
        self.dimension = dimension

    def _vector(self, texto):
        v = [0.0] * self.dimension
        for palabra in retrieval.preprocesar_bm25(texto):
            v[int(hashlib.md5(palabra.encode()).hexdigest(), 16) % self.dimension] += 1.0
        norma = sum(x * x for x in v) ** 0.5 or 1.0
        return [x / norma for x in v]

    def embed_documents(self, textos):
        return [self._vector(t) for t in textos]

    def embed_query(self, texto):
        return self._vector(texto)


def doc(texto, **meta):
    return Document(page_content=texto, metadata=meta)


class TokenizadorTest(unittest.TestCase):
    def test_minusculas_sin_tildes_sin_puntuacion_y_sin_palabras_vacias(self):
        # "cual" y "para" están en _STOP_WORDS_ES; "es" y "el", en las cortas de BM25
        self.assertEqual(retrieval.preprocesar_bm25('¿Cuál es el ENVÍO, para Quito?'), ['envio', 'quito'])
        self.assertTrue(retrieval._STOP_WORDS_ES <= retrieval._PALABRAS_VACIAS_BM25)

    def test_misma_forma_al_indexar_y_al_consultar(self):
        self.assertEqual(retrieval.preprocesar_bm25('envío'), retrieval.preprocesar_bm25('ENVIO!'))
        self.assertEqual(retrieval.preprocesar_bm25('Envíos.'), ['envio'])

    def test_plural_liviano_en_los_dos_lados(self):
        self.assertEqual(retrieval.preprocesar_bm25('HORARIOS'), retrieval.preprocesar_bm25('horario'))
        self.assertEqual(retrieval.preprocesar_bm25('pasteles'), ['pastel'])
        self.assertEqual(retrieval.preprocesar_bm25('clientes cliente'), ['client', 'client'])
        self.assertEqual(retrieval.preprocesar_bm25('pastel'), ['pastel'])
        self.assertEqual(retrieval.preprocesar_bm25('mes dias 12345'), ['mes', 'dias', '12345'])
        vs = FAISS.from_documents([doc('HORARIOS Y SUCURSALES: domingo de 12 a 21'), doc('Pastel de chocolate')],
                                  EmbeddingsFalsos())
        bm25 = retrieval._build_bm25(vs, k=2)
        r = retrieval._buscar_bm25(bm25, 'horario del domingo', 2, solo=True)
        self.assertEqual([d.page_content for d in r], ['HORARIOS Y SUCURSALES: domingo de 12 a 21'])

    def test_codigos_con_guion_dan_partes_y_forma_unida(self):
        tokens = retrieval.preprocesar_bm25('SKU CAM-001')
        self.assertIn('cam', tokens)
        self.assertIn('001', tokens)
        self.assertIn('cam001', tokens)
        self.assertIn('cam001', retrieval.preprocesar_bm25('cam001'))

    def test_texto_vacio(self):
        self.assertEqual(retrieval.preprocesar_bm25(''), [])
        self.assertEqual(retrieval.preprocesar_bm25(None), [])

    def test_bm25_construido_usa_el_tokenizador(self):
        vs = FAISS.from_documents([doc('Envío gratis a Quito'), doc('Horario de atención')], EmbeddingsFalsos())
        bm25 = retrieval._build_bm25(vs, k=2)
        self.assertIs(bm25.preprocess_func, retrieval.preprocesar_bm25)
        self.assertEqual([d.page_content for d in retrieval._buscar_bm25(bm25, 'ENVIO', 2)],
                         ['Envío gratis a Quito'])

    def test_idf_positiva_aun_en_corpus_chico(self):
        # Con la IDF de rank_bm25 una palabra presente en 1 de 2 documentos daba puntaje 0 y se perdía.
        unico = retrieval._vectorizador_bm25([['envio', 'gratis']])
        self.assertGreater(unico.get_scores(['envio'])[0], 0)
        dos = retrieval._vectorizador_bm25([['envio'], ['horario']])
        self.assertGreater(dos.get_scores(['envio'])[0], 0)
        self.assertEqual(dos.get_scores(['envio'])[1], 0)


class PuntajeCeroTest(unittest.TestCase):
    def setUp(self):
        textos = ['Pizza margarita 8 dólares', 'Envío gratis desde 30 dólares', 'Horario lunes a viernes',
                  'Pago con tarjeta o transferencia', 'Devoluciones en 15 días']
        vs = FAISS.from_documents([doc(t) for t in textos], EmbeddingsFalsos())
        self.bm25 = retrieval._build_bm25(vs, k=5)

    def test_sin_palabras_en_comun_no_devuelve_nada(self):
        # get_top_n de rank_bm25 devolvería 3 documentos con puntaje 0.
        self.assertEqual(len(self.bm25.vectorizer.get_top_n(['zzz'], self.bm25.docs, n=3)), 3)
        self.assertEqual(retrieval._buscar_bm25(self.bm25, 'zzz qqq', 3), [])

    def test_solo_entran_los_de_puntaje_positivo(self):
        encontrados = retrieval._buscar_bm25(self.bm25, 'pizza', 3)
        self.assertEqual([d.page_content for d in encontrados], ['Pizza margarita 8 dólares'])

    def test_hybrid_sin_vectorstore_no_rellena_con_ceros(self):
        self.assertEqual(retrieval._hybrid_search(None, self.bm25, 'zzz', 3, 0.5), [])


class EvidenciaLexicaTest(unittest.TestCase):
    """BM25 no pasa por el umbral de distancia: solo entra con evidencia léxica real."""

    def setUp(self):
        textos = ['Queso de cabra para untar. Tienen 200 g por frasco.',
                  'Horario: domingo de 12:00 a 21:00, sucursal norte.',
                  'Envío a domicilio en Cumbayá: 3,50 dólares.',
                  'Pizza margarita familiar: 12,50 dólares.',
                  'Pizza vegana mediana con queso de almendra.',
                  'Devoluciones dentro de 7 días con factura.']
        self.vs = FAISS.from_documents([doc(t) for t in textos], EmbeddingsFalsos())
        self.bm25 = retrieval._build_bm25(self.vs, k=3)

    def test_verbos_comunes_no_traen_fragmentos(self):
        self.assertEqual(retrieval.preprocesar_bm25('¿Tienen estacionamiento?'), ['estacionamiento'])
        self.assertEqual(retrieval._buscar_bm25(self.bm25, '¿tienen estacionamiento?', 3), [])
        for palabra in ('tienen', 'hacen', 'quiero', 'puedo', 'necesito', 'hay', 'venden', 'hola'):
            self.assertIn(palabra, retrieval._PALABRAS_VACIAS_BM25)

    def test_una_palabra_suelta_de_una_pregunta_larga_no_basta(self):
        # 1 de 3 palabras: ni 2 coincidencias ni la mitad de la pregunta.
        self.assertEqual(retrieval._buscar_bm25(self.bm25, 'queso azul importado', 3), [])
        # 1 de 2 palabras sí cubre la mitad (sin búsqueda densa vacía).
        self.assertEqual(len(retrieval._buscar_bm25(self.bm25, 'domingo abierto', 3)), 1)
        r = retrieval._buscar_bm25(self.bm25, 'pizza margarita', 3)
        self.assertEqual(r[0].page_content, 'Pizza margarita familiar: 12,50 dólares.')

    def test_una_palabra_basta_si_la_pregunta_tiene_una(self):
        r = retrieval._buscar_bm25(self.bm25, 'cumbaya', 3)
        self.assertEqual([d.page_content for d in r], ['Envío a domicilio en Cumbayá: 3,50 dólares.'])

    def test_piso_relativo_al_mejor_puntaje(self):
        with mock.patch.object(retrieval, '_BM25_PUNTAJE_RELATIVO', 0.99):
            r = retrieval._buscar_bm25(self.bm25, 'pizza vegana queso almendra', 3)
        self.assertEqual(len(r), 1)

    def test_sin_resultados_densos_bm25_solo_entra_con_coincidencia_fuerte(self):
        # 2 de 5 palabras: pasa la regla normal, no la fuerte cuando BM25 va solo.
        pregunta = 'queso cabra precio envio sabado'
        self.assertEqual(len(retrieval._buscar_bm25(self.bm25, pregunta, 3)), 1)
        self.assertEqual(retrieval._buscar_bm25(self.bm25, pregunta, 3, solo=True), [])
        self.assertEqual(retrieval._buscar_bm25(self.bm25, 'domingo abierto', 3, solo=True), [])
        vs = mock.Mock()
        vs.max_marginal_relevance_search_by_vector.return_value = []
        vs.similarity_search_with_score_by_vector.return_value = []
        self.assertEqual(retrieval._hybrid_search(vs, self.bm25, pregunta, 3, 0.65, query_vector=[0.1],
                                                  umbral_distancia=1.4, fetch_k=20), [])
        fuerte = retrieval._hybrid_search(vs, self.bm25, 'horario domingo', 3, 0.65, query_vector=[0.1],
                                          umbral_distancia=1.4, fetch_k=20)
        self.assertEqual(len(fuerte), 1)

    def test_corpus_grande_usa_solo_los_mejores_candidatos(self):
        textos = [f'Producto genérico número {i} del catálogo.' for i in range(200)]
        textos[137] = 'Lámpara de mesa vintage, código LM-900.'
        vs = FAISS.from_documents([doc(t) for t in textos], EmbeddingsFalsos())
        bm25 = retrieval._build_bm25(vs, k=3)
        r = retrieval._buscar_bm25(bm25, 'lampara vintage', 3)
        self.assertEqual([d.page_content for d in r], ['Lámpara de mesa vintage, código LM-900.'])

    def test_preguntas_sin_respuesta_no_traen_contexto(self):
        emb = EmbeddingsFalsos()
        for pregunta in ('¿Tienen estacionamiento?', '¿Venden sushi?', '¿Hacen pasteles de boda?'):
            docs = retrieval._hybrid_search(self.vs, self.bm25, pregunta, 3, 0.65,
                                            query_vector=emb.embed_query(pregunta), umbral_distancia=1.4,
                                            fetch_k=20)
            self.assertEqual(retrieval._trim_contexto(docs, 2500), '', pregunta)


class FusionRRFTest(unittest.TestCase):
    def test_un_chunk_presente_en_las_dos_listas_sube(self):
        a, b, c, d = doc('a'), doc('b'), doc('c'), doc('d')
        fusion = retrieval._fusion_rrf([[a, b, c], [d, c, a]])
        # a: 1/61 + 1/63; c: 1/63 + 1/62; d: 1/61; b: 1/62
        self.assertEqual([x.page_content for x in fusion], ['a', 'c', 'd', 'b'])

    def test_empate_gana_mejor_puesto_y_luego_bm25(self):
        fusion = retrieval._fusion_rrf([[doc('kw1'), doc('kw2')], [doc('den1'), doc('den2')]])
        self.assertEqual([x.page_content for x in fusion], ['kw1', 'den1', 'kw2', 'den2'])

    def test_deduplica_por_contenido(self):
        fusion = retrieval._fusion_rrf([[doc('x'), doc('x')], [doc('x', origen='otro')]])
        self.assertEqual(len(fusion), 1)

    def test_hybrid_ya_no_pone_siempre_bm25_primero(self):
        bm25 = mock.Mock(preprocess_func=retrieval.preprocesar_bm25)
        bm25.docs = [doc('solo bm25'), doc('compartido')]
        bm25.vectorizer.get_scores.return_value = [2.0, 1.0]
        bm25.vectorizer.doc_freqs = [{'pizza': 2}, {'pizza': 1}]
        vs = mock.Mock()
        vs.max_marginal_relevance_search.return_value = [doc('compartido'), doc('solo denso')]
        resultado = retrieval._hybrid_search(vs, bm25, 'pizza', 2, 0.5)
        self.assertEqual([d.page_content for d in resultado], ['compartido', 'solo bm25', 'solo denso'])


class FetchKTest(unittest.TestCase):
    def _vs(self):
        vs = mock.Mock()
        vs.max_marginal_relevance_search_by_vector.return_value = [doc('uno')]
        vs.max_marginal_relevance_search.return_value = [doc('uno')]
        vs.similarity_search_with_score_by_vector.return_value = [(doc('uno'), 0.1)]
        return vs

    def test_usa_fetch_k_del_agente(self):
        vs = self._vs()
        retrieval._hybrid_search(vs, None, 'q', 3, 0.5, query_vector=[0.1], umbral_distancia=1.4, fetch_k=20)
        self.assertEqual(vs.max_marginal_relevance_search_by_vector.call_args.kwargs['fetch_k'], 20)
        self.assertEqual(vs.similarity_search_with_score_by_vector.call_args.kwargs['k'], 20)

    def test_sin_fetch_k_usa_k_por_3_y_nunca_baja_de_k(self):
        vs = self._vs()
        retrieval._hybrid_search(vs, None, 'q', 4, 0.5)
        self.assertEqual(vs.max_marginal_relevance_search.call_args.kwargs['fetch_k'], 12)
        retrieval._hybrid_search(vs, None, 'q', 12, 0.0, fetch_k=5)
        self.assertEqual(vs.max_marginal_relevance_search.call_args.kwargs['fetch_k'], 12)

    def test_el_consultor_pasa_cfg_faiss_fetch_k(self):
        import inspect

        from agents_ai import agente_consultor
        fuente = inspect.getsource(agente_consultor.AgenteConsultor)
        self.assertEqual(fuente.count('fetch_k=self.cfg_faiss_fetch_k'), 2)

    def test_umbral_se_mantiene(self):
        vs = self._vs()
        vs.max_marginal_relevance_search_by_vector.return_value = [doc('cerca'), doc('lejos')]
        vs.similarity_search_with_score_by_vector.return_value = [(doc('cerca'), 0.2), (doc('lejos'), 1.9)]
        r = retrieval._hybrid_search(vs, None, 'q', 2, 0.5, query_vector=[0.1], umbral_distancia=1.4, fetch_k=8)
        self.assertEqual([d.page_content for d in r], ['cerca'])


class FragmentacionTest(unittest.TestCase):
    def test_constante_unica_y_coherente_con_el_presupuesto(self):
        from agents_ai import agente_consultor
        self.assertEqual((vectorstore.TAMANO_FRAGMENTO, vectorstore.SOLAPE_FRAGMENTO), (700, 100))
        k, presupuesto = agente_consultor._FAISS_K, agente_consultor._MAX_CONTEXT_CHARS
        # Sin contexto estático caben los k fragmentos.
        self.assertLessEqual(k * vectorstore.TAMANO_FRAGMENTO + 2 * (k - 1), presupuesto)
        # Con contexto estático (siempre en modo FAISS) quedan 1.300: el mejor fragmento entra entero.
        para_faiss = presupuesto - agente_consultor._MAX_STATIC_CHARS
        self.assertEqual(para_faiss, 1300)
        self.assertLessEqual(vectorstore.TAMANO_FRAGMENTO, para_faiss)
        import inspect
        self.assertNotIn('chunk_size=2000', inspect.getsource(vectorstore))

    def test_parrafos_y_frases_sin_restos_cortos(self):
        parrafo = ('El envío a Quito cuesta 3 dólares y llega en 24 horas. ' * 8).strip()
        texto = parrafo + '\n\n' + parrafo + '\n\nGracias.'
        partes = vectorstore.dividir_documentos([doc(texto, detalle_id=1)])
        self.assertTrue(all(len(p.page_content) <= 700 for p in partes))
        self.assertTrue(all(len(p.page_content.strip()) >= vectorstore.MIN_CHARS_FRAGMENTO for p in partes))
        self.assertFalse(any(p.page_content.startswith('. ') for p in partes))
        self.assertTrue(all(p.metadata == {'detalle_id': 1} for p in partes))

    def test_texto_corto_no_se_pierde(self):
        self.assertEqual([p.page_content for p in vectorstore.dividir_documentos([doc('Abrimos 9-18')])],
                         ['Abrimos 9-18'])

    def test_build_from_string_y_correccion_usan_la_misma_fragmentacion(self):
        manager = vectorstore.VectorStoreManager.__new__(vectorstore.VectorStoreManager)
        partes = manager.build_from_string('palabra ' * 400)
        self.assertGreater(len(partes), 3)
        self.assertTrue(all(len(p.page_content) <= 700 for p in partes))


def _vs_con(n, prefijo):
    return FAISS.from_documents([doc(f'{prefijo} documento {i} con texto') for i in range(n)], EmbeddingsFalsos())


def _versiones(ruta):
    return [n for n in os.listdir(indice_atomico.carpeta_versiones(ruta)) if n.startswith('v_')]


class GuardadoAtomicoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='indice_atomico_')
        self.ruta = os.path.join(self.tmp, 'vectorstores', 'agente_7')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_publica_enlace_a_version_completa(self):
        indice_atomico.guardar_faiss_atomico(_vs_con(3, 'a'), self.ruta)
        self.assertTrue(os.path.islink(self.ruta))
        real = os.path.realpath(self.ruta)
        self.assertTrue(real.startswith(indice_atomico.carpeta_versiones(self.ruta)))
        self.assertEqual(sorted(os.listdir(real)), ['index.faiss', 'index.pkl', 'manifiesto.json'])
        vs, ident = indice_atomico.cargar_faiss(self.ruta, EmbeddingsFalsos())
        self.assertEqual(len(vs.docstore._dict), 3)
        self.assertEqual(ident[0], real)

    def test_migra_una_carpeta_real_anterior(self):
        _vs_con(2, 'viejo').save_local(self.ruta)
        self.assertFalse(os.path.islink(self.ruta))
        indice_atomico.guardar_faiss_atomico(_vs_con(4, 'nuevo'), self.ruta)
        self.assertTrue(os.path.islink(self.ruta))
        vs, _ = indice_atomico.cargar_faiss(self.ruta, EmbeddingsFalsos())
        self.assertEqual(len(vs.docstore._dict), 4)
        versiones = _versiones(self.ruta)
        self.assertTrue(any(v.endswith('_migrada') for v in versiones))
        self.assertFalse(any(n.startswith('agente_7.enlace_') for n in os.listdir(os.path.dirname(self.ruta))))

    def test_limpia_versiones_viejas_fuera_de_gracia(self):
        with mock.patch.object(indice_atomico, '_GRACIA_SEG', 0):
            for i in range(6):
                indice_atomico.guardar_faiss_atomico(_vs_con(1, f'v{i}'), self.ruta)
        versiones = _versiones(self.ruta)
        self.assertEqual(len(versiones), 1 + indice_atomico._VERSIONES_A_CONSERVAR)
        self.assertIn(os.path.basename(os.path.realpath(self.ruta)), versiones)

    def test_tope_duro_de_versiones_aunque_esten_en_gracia(self):
        with mock.patch.object(indice_atomico, '_GRACIA_SEG', 3600):
            for i in range(12):
                indice_atomico.guardar_faiss_atomico(_vs_con(1, f'v{i}'), self.ruta)
        versiones = _versiones(self.ruta)
        self.assertEqual(len(versiones), 1 + indice_atomico._TOPE_VERSIONES)
        self.assertIn(os.path.basename(os.path.realpath(self.ruta)), versiones)
        self.assertLessEqual(indice_atomico._GRACIA_SEG, 60)

    def test_escritor_lento_publicado_no_se_borra(self):
        """W1 empieza a escribir primero (sello viejo); W2 publica muchas veces; W1 publica tarde; W2 limpia después."""
        versiones = indice_atomico.carpeta_versiones(self.ruta)
        with mock.patch.object(indice_atomico, '_GRACIA_SEG', 0):
            indice_atomico.guardar_faiss_atomico(_vs_con(1, 'base'), self.ruta)
            # Escritura de W1 en curso: un .tmp con el sello más viejo.
            temporal_w1 = os.path.join(versiones, 'v_0000000000000000001_1_1.tmp')
            _vs_con(7, 'lento').save_local(temporal_w1)
            os.utime(temporal_w1, (1, 1))
            with mock.patch.object(indice_atomico, '_GRACIA_TMP_SEG', 10 ** 12):
                for i in range(indice_atomico._TOPE_VERSIONES + 2):
                    indice_atomico.guardar_faiss_atomico(_vs_con(1, f'w2_{i}'), self.ruta)
                self.assertTrue(os.path.isdir(temporal_w1), 'la limpieza no toca una escritura en curso')
                # W1 publica tarde (su versión es la más vieja por nombre y por fecha)...
                indice_atomico._publicar_version(self.ruta, temporal_w1)
                lenta = temporal_w1[:-len('.tmp')]
                os.utime(lenta, (1, 1))
                # ...y una limpieza posterior de W2 (con su propia versión como "actual") no la borra.
                ultima_w2 = max((os.path.join(versiones, n) for n in _versiones(self.ruta)
                                 if os.path.join(versiones, n) != lenta), key=os.path.getmtime)
                indice_atomico._limpiar_versiones(versiones, ultima_w2, self.ruta)
        self.assertEqual(os.path.realpath(self.ruta), os.path.realpath(lenta))
        self.assertTrue(os.path.isdir(lenta))
        vs, _ = indice_atomico.cargar_faiss(self.ruta, EmbeddingsFalsos())
        self.assertIsNotNone(vs)
        self.assertEqual(len(vs.docstore._dict), 7)

    def test_publicar_y_limpiar_van_bajo_flock(self):
        import fcntl
        llamadas = []
        original_limpiar = indice_atomico._limpiar_versiones

        def _flock(descriptor, operacion):
            llamadas.append(operacion)

        def _limpiar(*args, **kwargs):
            llamadas.append('limpiar')
            return original_limpiar(*args, **kwargs)

        with mock.patch.object(fcntl, 'flock', side_effect=_flock), \
                mock.patch.object(indice_atomico, '_limpiar_versiones', side_effect=_limpiar):
            indice_atomico.guardar_faiss_atomico(_vs_con(1, 'a'), self.ruta)
        self.assertEqual(llamadas, [fcntl.LOCK_EX, 'limpiar', fcntl.LOCK_UN])
        self.assertTrue(os.path.exists(os.path.join(indice_atomico.carpeta_versiones(self.ruta),
                                                    indice_atomico.CANDADO)))

    def test_escritores_concurrentes_sin_candado_redis_nunca_rompen_el_enlace(self):
        indice_atomico.guardar_faiss_atomico(_vs_con(1, 'base'), self.ruta)
        errores, fin = [], threading.Event()

        def escribir(n):
            try:
                for i in range(15):
                    indice_atomico.guardar_faiss_atomico(_vs_con(1 + (i % 3), f'{n}_{i}'), self.ruta)
            except Exception as exc:
                errores.append(exc)

        hilos = [threading.Thread(target=escribir, args=(n,)) for n in range(4)]
        with mock.patch.object(indice_atomico, '_GRACIA_SEG', 0):
            for h in hilos:
                h.start()
            nulos = lecturas = 0
            while any(h.is_alive() for h in hilos):
                vs, _ = indice_atomico.cargar_faiss(self.ruta, EmbeddingsFalsos())
                lecturas += 1
                nulos += vs is None
            for h in hilos:
                h.join()
        self.assertEqual(errores, [])
        self.assertEqual(nulos, 0, f'{nulos} de {lecturas} lecturas sin índice')
        self.assertIsNotNone(indice_atomico.cargar_faiss(self.ruta, EmbeddingsFalsos())[0])

    def test_lector_reintenta_si_su_version_se_borra(self):
        indice_atomico.guardar_faiss_atomico(_vs_con(2, 'a'), self.ruta)
        original = FAISS.load_local
        llamadas = []

        def _carga(carpeta, *args, **kwargs):
            llamadas.append(carpeta)
            if len(llamadas) == 1:
                # Otro escritor publica una versión nueva y el tope borra la que se estaba leyendo.
                indice_atomico.guardar_faiss_atomico(_vs_con(4, 'b'), self.ruta)
                shutil.rmtree(carpeta)
                raise RuntimeError('could not open index.faiss')
            return original(carpeta, *args, **kwargs)

        with mock.patch.object(FAISS, 'load_local', side_effect=_carga):
            vs, _ = indice_atomico.cargar_faiss(self.ruta, EmbeddingsFalsos())
        self.assertEqual(len(vs.docstore._dict), 4)
        self.assertEqual(len(llamadas), 2)

    def test_error_real_de_lectura_no_se_oculta(self):
        indice_atomico.guardar_faiss_atomico(_vs_con(1, 'a'), self.ruta)
        with mock.patch.object(FAISS, 'load_local', side_effect=ValueError('pickle dañado')):
            with self.assertRaises(ValueError):
                indice_atomico.cargar_faiss(self.ruta, EmbeddingsFalsos())

    def test_manifiesto_con_dimension(self):
        indice_atomico.guardar_faiss_atomico(_vs_con(1, 'a'), self.ruta, manifiesto={'proveedor': 2})
        self.assertEqual(indice_atomico.leer_manifiesto(self.ruta), {'proveedor': 2, 'dimension': 64})
        self.assertEqual(indice_atomico.leer_manifiesto(os.path.join(self.tmp, 'no_existe')), {})

    def test_lector_nunca_ve_faiss_y_pkl_mezclados(self):
        """Un escritor alterna índices de 3 y 9 documentos; el lector siempre ve ntotal == docstore."""
        chico, grande = _vs_con(3, 'chico'), _vs_con(9, 'grande')
        indice_atomico.guardar_faiss_atomico(chico, self.ruta)
        fin = threading.Event()
        errores = []

        def escribir():
            try:
                for i in range(40):
                    indice_atomico.guardar_faiss_atomico(grande if i % 2 else chico, self.ruta)
            except Exception as exc:
                errores.append(exc)
            finally:
                fin.set()

        hilo = threading.Thread(target=escribir)
        hilo.start()
        lecturas = 0
        while not fin.is_set() or lecturas < 5:
            vs, _ = indice_atomico.cargar_faiss(self.ruta, EmbeddingsFalsos())
            self.assertIsNotNone(vs)
            self.assertEqual(vs.index.ntotal, len(vs.docstore._dict))
            self.assertEqual(len(vs.index_to_docstore_id), vs.index.ntotal)
            self.assertIn(vs.index.ntotal, (3, 9))
            lecturas += 1
        hilo.join()
        self.assertEqual(errores, [])

    def test_build_and_save_y_add_correction_son_atomicos(self):
        manager = vectorstore.VectorStoreManager.__new__(vectorstore.VectorStoreManager)
        manager.embeddings = EmbeddingsFalsos()
        manager.storage_dir = os.path.join(self.tmp, 'vectorstores')
        manager._proveedor_original, manager.provider = 2, 'gemini'
        ruta = manager.build_and_save([doc('menú del día con precio')], 'agente_7', manifiesto={'apikey_id': 5})
        self.assertTrue(os.path.islink(ruta))
        primera = os.path.realpath(ruta)
        manager.add_correction(ruta, '¿Abren domingo?', 'Sí, de 9 a 13.')
        self.assertNotEqual(os.path.realpath(ruta), primera)
        vs, _ = indice_atomico.cargar_faiss(ruta, EmbeddingsFalsos())
        self.assertEqual(len(vs.docstore._dict), 2)
        self.assertEqual(indice_atomico.leer_manifiesto(ruta),
                         {'proveedor': 2, 'proveedor_nombre': 'gemini', 'apikey_id': 5, 'dimension': 64})

    def test_cache_del_retrieval_recarga_con_la_version_nueva(self):
        with override_settings(MEDIA_ROOT=self.tmp):
            indice_atomico.guardar_faiss_atomico(_vs_con(2, 'a'), self.ruta)
            primero = retrieval._get_vectorstore_cached(self.ruta, EmbeddingsFalsos())
            self.assertIs(retrieval._get_vectorstore_cached(self.ruta, EmbeddingsFalsos()), primero)
            indice_atomico.guardar_faiss_atomico(_vs_con(5, 'b'), self.ruta)
            segundo = retrieval._get_vectorstore_cached(self.ruta, EmbeddingsFalsos())
            self.assertEqual(len(segundo.docstore._dict), 5)

    def test_lista_blanca_de_rutas_intacta(self):
        indice_atomico.guardar_faiss_atomico(_vs_con(1, 'a'), self.ruta)
        with override_settings(MEDIA_ROOT='/nada/que/ver', BASE_DIR='/nada/tampoco'):
            self.assertIsNone(retrieval._get_vectorstore_cached(self.ruta, EmbeddingsFalsos()))


class CandadoMemoriaTest(unittest.TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.tmp = tempfile.mkdtemp(prefix='memoria_')
        self.ajustes = override_settings(MEDIA_ROOT=self.tmp)
        self.ajustes.enable()

    def tearDown(self):
        self.ajustes.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _guardar(self, texto='Cliente: ¿precio?\nAsistente: 8 dólares la pizza margarita.'):
        return rag_conversaciones._indexar_texto(41, EmbeddingsFalsos(), texto, {'origen': 'prueba'})

    def test_escribe_y_libera_el_candado(self):
        from whatsapp import estado_compartido
        with mock.patch.object(estado_compartido, 'delete', wraps=estado_compartido.delete) as liberar:
            self.assertTrue(self._guardar())
        liberar.assert_called_once_with('memoria_rag_indice_41')
        self.assertTrue(os.path.islink(rag_conversaciones.ruta_memoria_agente(41)))

    def test_falla_abierta_si_el_candado_lanza(self):
        from whatsapp import estado_compartido
        with mock.patch.object(estado_compartido, 'add', side_effect=RuntimeError('redis caído')), \
                self.assertLogs('agents_ai.memoria.rag_conversaciones', level='WARNING') as registro:
            self.assertTrue(self._guardar())
        self.assertIn('sin candado', registro.output[0])

    def test_falla_abierta_si_redis_no_responde(self):
        from whatsapp import estado_compartido
        with mock.patch.object(estado_compartido, '_conexion', side_effect=ConnectionError('sin redis')):
            self.assertTrue(self._guardar())

    def test_candado_ocupado_omite_el_recuerdo_sin_escribir(self):
        from whatsapp import estado_compartido
        with mock.patch.object(estado_compartido, 'add', return_value=False), \
                mock.patch.object(rag_conversaciones, '_CANDADO_ESPERA_SEG', 0), \
                mock.patch.object(estado_compartido, 'delete') as liberar:
            self.assertFalse(self._guardar())
        liberar.assert_not_called()
        self.assertFalse(os.path.lexists(rag_conversaciones.ruta_memoria_agente(41)))

    def test_el_candado_es_por_agente(self):
        from whatsapp import estado_compartido
        with mock.patch.object(estado_compartido, 'add', return_value=True) as tomar, \
                mock.patch.object(estado_compartido, 'delete'):
            self._guardar()
        self.assertEqual(tomar.call_args.args[0], 'memoria_rag_indice_41')

    def test_no_borra_el_candado_de_otro_proceso(self):
        from whatsapp import estado_compartido
        # El TTL venció a mitad de la escritura y otro proceso tomó el candado con su token.
        with mock.patch.object(estado_compartido, 'get', return_value='token-de-otro-proceso'), \
                mock.patch.object(estado_compartido, 'delete') as liberar, \
                self.assertLogs('agents_ai.memoria.rag_conversaciones', level='WARNING'):
            self.assertTrue(self._guardar())
        liberar.assert_not_called()

    def test_con_redis_libera_con_del_condicional_en_lua(self):
        import json as _json
        from whatsapp import estado_compartido
        conexion = mock.Mock()
        with mock.patch.object(estado_compartido, '_conexion', return_value=conexion), \
                mock.patch.object(estado_compartido, 'add', return_value=True) as tomar, \
                mock.patch.object(estado_compartido, 'delete') as borrar_sin_condicion:
            self.assertTrue(self._guardar())
        token = tomar.call_args.args[1]
        script, n_claves, clave, valor = conexion.eval.call_args.args
        self.assertIn("redis.call('get', KEYS[1]) == ARGV[1]", script)
        self.assertEqual((n_claves, clave, valor),
                         (1, estado_compartido.PREFIJO + 'memoria_rag_indice_41', _json.dumps(token)))
        borrar_sin_condicion.assert_not_called()

    def test_guardar_conocimiento_espera_poco(self):
        with mock.patch.object(rag_conversaciones, '_indexar_texto', return_value=True) as indexar:
            rag_conversaciones.guardar_conocimiento(41, EmbeddingsFalsos(), 'Resumen de una conversación cerrada.')
        self.assertEqual(indexar.call_args.kwargs['espera_candado'], rag_conversaciones._CANDADO_ESPERA_CORTA_SEG)
        self.assertLessEqual(rag_conversaciones._CANDADO_ESPERA_CORTA_SEG, 1)

    def test_espera_corta_se_respeta(self):
        import time as _time
        from whatsapp import estado_compartido
        with mock.patch.object(estado_compartido, 'add', return_value=False), \
                mock.patch.object(rag_conversaciones, '_CANDADO_ESPERA_CORTA_SEG', 0.2):
            inicio = _time.monotonic()
            self.assertFalse(rag_conversaciones.guardar_conocimiento(41, EmbeddingsFalsos(),
                                                                     'Resumen de una conversación cerrada.'))
        self.assertLess(_time.monotonic() - inicio, 2)

    def test_memoria_se_lee_despues_de_guardar(self):
        self._guardar()
        bloque = rag_conversaciones.recuperar_memoria(41, EmbeddingsFalsos(), 'precio pizza margarita')
        self.assertIn('8 dólares', bloque)


class ChequeosDjangoTest(unittest.TestCase):
    def test_run_checks_sin_errores(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])
