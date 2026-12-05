# agents_ai/consultor — piezas del motor conversacional

La clase `AgenteConsultor` vive en `agents_ai/agente_consultor.py`; este paquete
contiene sus piezas reutilizables.

| Archivo | Para qué es |
|---|---|
| `clasificacion.py` | Clasificación liviana del mensaje entrante SIN llamar al LLM: ¿es un saludo? (`_es_saludo`), ¿una confirmación breve o smalltalk tipo "ok/gracias/hasta luego/jaja"? (`_es_ack_simple` — se salta FAISS y memoria; cubre acks, agradecimientos, despedidas, risas y emojis sueltos), ¿una consulta amplia tipo "el menú completo"? (`_es_consulta_amplia` — amplía el retrieval). También `normalizar_texto` y las listas de palabras (`_GREETING_WORDS`). |
| `retrieval.py` | Todo el retrieval: cache de índices FAISS en RAM por versión publicada (carpeta real + mtimes, `_get_vectorstore_cached` / `invalidate_vectorstore_cache`; carga con `rag/indice_atomico.cargar_faiss`, así el .faiss y el .pkl salen de la misma versión), búsqueda híbrida BM25 + FAISS MMR (`_hybrid_search`, acepta `query_vector` pre-calculado para no re-embeder, `umbral_distancia` para descartar chunks irrelevantes y `fetch_k` = `cfg_faiss_fetch_k` del agente — sin valor, k*3; nunca baja de k — ver abajo), filtro de relevancia (`_filtrar_por_umbral` — descarta chunks semánticos con distancia L2² > umbral; con embeddings normalizados 1.4 ≈ coseno 0.3; BM25 no pasa por este umbral, por eso exige evidencia léxica — ver abajo), índice BM25 (`_build_bm25`, tokeniza con `preprocesar_bm25`: minúsculas, sin tildes, sin puntuación, sin `_STOP_WORDS_ES` ni artículos, preposiciones, saludos y verbos de pedido comunes como "tienen", "hacen" o "venden" (`_PALABRAS_VACIAS_BM25`, solo BM25), plural liviano en palabras de más de 4 letras (`_singular`: quita una "-s" y después una "-e" finales en los dos lados, "horarios" = "horario", "pasteles" = "pastel"), y los códigos con guion también unidos — "CAM-001" da `cam`, `001` y `cam001`; la misma función al indexar y al consultar; IDF de Lucene, siempre positiva, para que puntaje 0 signifique "ninguna palabra en común" — la de rank_bm25 vale 0 o menos en corpus chicos) con cache por path+mtime (`_get_bm25_cached` — antes se re-tokenizaba todo el docstore en cada mensaje; se invalida junto al cache FAISS en `invalidate_vectorstore_cache`), recorte de contexto al presupuesto de chars (`_trim_contexto`) y extracción de la sección relevante del contexto estático en Modo A (`_extraer_seccion_relevante`). |

Fusión: `_hybrid_search` ya no pone BM25 siempre primero. Toma el top-k de BM25
con evidencia léxica (`_buscar_bm25`) y el top-k denso/MMR filtrado por umbral, y los combina con fusión por rango recíproco (`_fusion_rrf`,
puntaje = suma de 1/(60 + puesto), deduplicado por contenido; empate: mejor
puesto y luego BM25). BM25 se consulta directo con `vectorizer.get_scores`:
antes se llamaba `bm25.get_relevant_documents`, que ya no existe en
langchain_core 1.x; el `except` lo tragaba en nivel debug y BM25 no aportaba
nada.

Evidencia léxica de BM25 (`_buscar_bm25`): fuera los de puntaje 0
(`get_top_n` de rank_bm25 los devolvía aunque no compartieran ninguna palabra);
un documento entra si coincide en min(2, palabras de la pregunta) palabras
distintas o cubre la mitad de la pregunta (`_BM25_MIN_COINCIDENCIAS`,
`_BM25_COBERTURA`), y con puntaje de al menos 0,3 del mejor
(`_BM25_PUNTAJE_RELATIVO`). Si la búsqueda densa no devolvió nada, BM25 va solo
y exige las dos condiciones: un acierto débil ya no tapa el SIN_DATOS ni la
sección relevante del contexto estático ("¿tienen estacionamiento?" traía el
catálogo de quesos por "tienen"). La medición offline (datos inventados) está en
`/home/fastchat/staging_diseno/evaluaciones/conocimiento_bot_1/`.

Regla de oro: el query se embebe UNA sola vez por mensaje (en
`AgenteConsultor._construir_contexto`) y el mismo vector se comparte entre
documentos, enlaces y memoria vía `query_vector`.

Umbral de relevancia: en consultas específicas los chunks con distancia mayor a
`cfg_umbral_distancia` (default 1.4, constante `_UMBRAL_DISTANCIA` en
`agente_consultor.py`) se descartan en vez de inyectarse al prompt — menos tokens
y menos alucinación. En consultas amplias (menú/catálogo) el umbral se desactiva
porque ahí se quiere todo el corpus.

Umbral y fragmentos de 700 (pendiente de medir con embeddings reales): un
fragmento más corto tiene un vector menos diluido, así que con la misma pregunta
su distancia suele ser menor que la de uno de 2.000, y más fragmentos pasan el
umbral 1.4. En la evaluación offline, con embeddings falsos, el contexto falso en
preguntas sin respuesta subió de 0,25 a 0,38, todo desde la parte densa (BM25 no
aportó ninguno). Esos embeddings no sirven para recalibrar: el umbral se deja en
1.4 hasta medirlo con el modelo real de cada proveedor (sigue configurable por
agente con `cfg_umbral_distancia`).
