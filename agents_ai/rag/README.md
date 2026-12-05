# agents_ai/rag — ingesta de documentos y vectorstores

Convierte los archivos/textos del entrenamiento en conocimiento consultable
(FAISS o contexto estático). Extraer texto NO gasta tokens LLM — el único
costo posterior es el embedding.

| Archivo | Para qué es |
|---|---|
| `tika_client.py` | Cliente HTTP de Apache Tika: `extraer_texto_tika` (PUT /tika con OCR `spa+eng`; reintento OCR automático para PDFs escaneados), `ping_tika` (badge de estado del panel Configuración), `extensiones_soportadas()` (la lista crece si Tika está activo). La URL y el switch viven en `seguridad.Configuracion.tika_url/tika_activo` (cacheados 60 s). |
| `extraccion.py` | Tubería única `extraer_texto_archivo`: txt/md directo → csv/json/xlsx con loader local (conserva estructura) y Tika de respaldo → todo lo demás (pdf, doc, docx, ppt, imágenes...) Tika primero y loader local de respaldo. |
| `vectorstore.py` | `VectorStoreManager`: chunking con la fragmentación única `dividir_documentos` (`TAMANO_FRAGMENTO` 700, `SOLAPE_FRAGMENTO` 100, separadores párrafo → línea → frase con el separador al final, descarta restos de menos de `MIN_CHARS_FRAGMENTO` 40 salvo que el texto entero sea así de corto; el presupuesto real de FAISS en modo FAISS es `_MAX_CONTEXT_CHARS` 2.500 menos `_MAX_STATIC_CHARS` 1.200 del contexto estático = 1.300: entra el mejor fragmento entero y parte del segundo, cuando con 2000/200 entraba el primero cortado; sin contexto estático caben los tres de k=3), embeddings del provider (con `base_url` opcional), construir/guardar/cargar FAISS (guardado atómico), `add_correction` (feedback humano al índice) y `_extract_raw_text` (delegado a la tubería de extracción). |
| `indice_atomico.py` | Guardado atómico y lectura consistente de FAISS. `guardar_faiss_atomico(vs, ruta)` escribe una versión completa en `.<nombre>.versiones/v_<ns>_<pid>_<hilo>` y publica cambiando el enlace simbólico `<nombre>` con `os.replace` (un directorio con contenido no se reemplaza de forma atómica). La primera vez, una carpeta real anterior pasa a ser una versión. Conserva la publicada, las 2 anteriores y las de menos de 60 s, con un tope duro de 5 además de la publicada (la memoria escribe en cada mensaje); un lector que pierde su versión por el tope reintenta con la publicada. Cada versión lleva `manifiesto.json` (dimensión, proveedor y key de embeddings; `leer_manifiesto`): `AgenteConsultor._embeddings_del_manifiesto` consulta con una key activa de ese proveedor si la key de chat es de otro. `cargar_faiss(ruta, embeddings)` resuelve el enlace una vez, carga de esa versión y reintenta si la identidad (`identidad_indice`: carpeta real + mtimes de .faiss y .pkl) cambió durante la carga. Lo usan `build_and_save`, `add_correction`, la memoria RAG y el retrieval. `colecciones.py` todavía guarda con `save_local` directo. |
| `reproceso.py` | `reprocesar_agente`: pipeline por etapas (extracción → chunking+embeddings → verificación → resumen precomputado del negocio con 1 llamada LLM) con traza de errores por fuente para la UI. Botón "Reprocesar" en la card del agente (acción `reprocesar_rag`). |
| `colecciones.py` | RAG por SESIÓN (fase 1, 2026-07): `indexar_coleccion(crm.RagColeccion)` extrae texto de fuentes enlace/archivo/texto (Tika/OCR vía tubería única), chunkea+embebe con `VectorStoreManager` y guarda FAISS en `media/vectorstores/rag_col_<id>/` (incremental por defecto, `solo_pendientes=False` = rebuild). `consultar_coleccion` = retrieve top-k con umbral relativo — lo consumirá el grafo de consulta (fase 2). UI en `/crm/rag/` (`crm/view_rag.py`); vínculo a sesión vía `SesionWhatsApp.rag_coleccion`. |

Rutas en disco: `media/vectorstores/agente_<id>/` (conocimiento),
`agente_api_<id>/` (fuentes API) y `agente_<id>_memoria/` (memoria RAG). Desde
el guardado atómico cada una es un enlace simbólico a su versión publicada en
`.<nombre>.versiones/`; para copiar o respaldar, seguir el enlace
(`shutil.copytree` lo sigue por defecto).

Reconstrucción del conocimiento del agente: `DetalleAgentesAI.reconstruir_conocimiento(agente, hubo_bajas)`
(`crm/models.py`) es la única función. La usan `DetalleAgentesAI.save()`, `guardar_detalles_agente` (UNA vez al
final, con los estados ya finales, así los detalles desactivados salen del contexto estático y de FAISS; va en un
`finally` para que un error a mitad no deje sin reconstruir lo ya guardado, y si hubo bajas reindexa Weaviate tras
el commit con `transaction.on_commit`) y la acción `procesaragente` (su mensaje avisa si FAISS no se pudo armar).
`DetalleAgentesAI.construir_indice` extrae y fragmenta una sola vez; si una key falla solo repite el embedding. Las keys salen de `_claves_para_embeddings`: la principal es la que usaría el consultor (la key
activa si su proveedor tiene embeddings, 2/3/8 como `AgenteConsultor._PROVEEDORES_CON_EMBEDDINGS`; si no, la primera
key activa del agente con embeddings) y los respaldos son solo keys activas (estado y status) del MISMO proveedor, con
aviso en el log cuando se usa uno: otro proveedor daría vectores de otra dimensión que el consultor no podría usar. `scripts/reconstruir_indices_rag.py` rehace los índices viejos
(vista previa por defecto; `--aplicar` respalda en `/home/fastchat/respaldos/rag/`).
