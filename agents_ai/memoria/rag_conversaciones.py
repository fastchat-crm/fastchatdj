"""Memoria RAG por agente — el agente aprende de sus conversaciones.

Cada agente tiene un FAISS de memoria separado del de entrenamiento
({MEDIA_ROOT}/vectorstores/agente_<id>_memoria/). Se alimenta de dos vías:

  1. En vivo: cada par pregunta→respuesta válido se indexa en background
     (guardar_interaccion_async — con debounce en el caller).
  2. Al cierre: el resumen de la conversación terminada se indexa como
     conocimiento consolidado (guardar_conocimiento), reutilizando el resumen
     que el sistema ya genera — cero tokens LLM extra.

Costo por escritura: UNA llamada de embedding (el mismo vector sirve para el
chequeo de duplicados y para indexar). Lectura: si el caller pasa
`query_vector` no se re-embebe nada.
"""
import logging
import os
import threading
import time
import uuid
from contextlib import contextmanager

from langchain_community.vectorstores import FAISS

from ..rag.indice_atomico import cargar_faiss, guardar_faiss_atomico

logger = logging.getLogger(__name__)

_MAX_PREGUNTA_CHARS = 400
_MAX_RESPUESTA_CHARS = 1200
_MIN_RESPUESTA_CHARS = 20
_MAX_DOCS_MEMORIA = 4000
_UMBRAL_DUPLICADO = 0.05
_UMBRAL_RELEVANCIA = 1.4
_MEMORIA_K = 3
_MAX_CHARS_BLOQUE = 900

_lock = threading.Lock()

# Candado por agente en Redis alrededor de cargar+agregar+guardar. `_lock` solo
# protege dentro de un proceso y producción corre varios workers con hilos: sin
# esto dos procesos cargaban la misma versión y el segundo guardado borraba lo
# que había agregado el primero.
_CANDADO_TTL_SEG = 120
_CANDADO_ESPERA_SEG = 15        # en el hilo de fondo de cada mensaje (guardar_interaccion_async)
_CANDADO_ESPERA_CORTA_SEG = 1   # en caminos síncronos (guardar_conocimiento al cerrar una conversación)
_CANDADO_PAUSA_SEG = 0.1
# DEL condicional atómico en Redis: borra la clave solo si todavía guarda nuestro token.
_LUA_LIBERAR = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"


def _liberar_candado(estado_compartido, clave, token, agente_id):
    """Libera el candado solo si sigue siendo nuestro.

    En Redis es un DEL condicional en Lua (atómico). Si Redis no responde, el
    candado vive en la caché local del proceso (`estado_compartido` cae ahí) y
    se compara y borra con la API de siempre.
    """
    import json
    try:
        estado_compartido._conexion().eval(_LUA_LIBERAR, 1, estado_compartido.PREFIJO + clave, json.dumps(token))
        return
    except Exception:
        pass
    if estado_compartido.get(clave) == token:
        estado_compartido.delete(clave)
    else:
        logger.warning("El candado de memoria del agente %s venció antes de terminar; no se libera.", agente_id)


@contextmanager
def _candado_memoria_agente(agente_id, espera_seg=None):
    """Candado entre procesos para escribir la memoria de un agente.

    Entrega True si se puede escribir y False si otro proceso tuvo el candado
    más de `espera_seg` (por defecto `_CANDADO_ESPERA_SEG`; el recuerdo se
    omite, la memoria es de mejor esfuerzo). El valor es un token propio y al
    liberar solo se borra si sigue siendo el nuestro (si venció el TTL y lo
    tomó otro proceso, no se le borra). Si Redis no responde,
    `estado_compartido` cae a la caché del proceso; si el candado mismo falla,
    se sigue sin candado y queda en el log (falla abierta).
    """
    clave = f'memoria_rag_indice_{agente_id}'
    token = uuid.uuid4().hex
    espera = _CANDADO_ESPERA_SEG if espera_seg is None else espera_seg
    obtenido = False
    try:
        from whatsapp import estado_compartido
        limite = time.monotonic() + espera
        while not obtenido:
            obtenido = estado_compartido.add(clave, token, _CANDADO_TTL_SEG)
            if obtenido or time.monotonic() >= limite:
                break
            time.sleep(_CANDADO_PAUSA_SEG)
        falla = None
    except Exception as exc:
        falla = exc
    if falla is not None:
        logger.warning("Candado de memoria no disponible para el agente %s (%s); se escribe sin candado.",
                       agente_id, falla)
        yield True
        return
    if not obtenido:
        logger.info("Memoria del agente %s ocupada por otro proceso; se omite este recuerdo.", agente_id)
        yield False
        return
    try:
        yield True
    finally:
        try:
            _liberar_candado(estado_compartido, clave, token, agente_id)
        except Exception as exc:
            logger.warning("No se pudo liberar el candado de memoria del agente %s: %s", agente_id, exc)


def ruta_memoria_agente(agente_id) -> str:
    from django.conf import settings
    return os.path.join(settings.MEDIA_ROOT, 'vectorstores', f'agente_{agente_id}_memoria')


def memoria_existe(agente_id) -> bool:
    return os.path.exists(os.path.join(ruta_memoria_agente(agente_id), 'index.faiss'))


def _indexar_texto(agente_id, embeddings, texto: str, metadata: dict, espera_candado=None) -> bool:
    """Indexa un texto en la memoria del agente con UNA sola llamada de embedding."""
    if embeddings is None or not (texto or '').strip():
        return False
    try:
        from agents_ai.providers.autorizacion import indexacion_sin_marcas
        with indexacion_sin_marcas():
            vector = embeddings.embed_documents([texto])[0]
    except Exception as exc:
        logger.warning("Embedding de memoria falló para el agente %s: %s", agente_id, exc)
        return False

    path = ruta_memoria_agente(agente_id)
    try:
        with _candado_memoria_agente(agente_id, espera_candado) as puede_escribir, _lock:
            if not puede_escribir:
                return False
            vs, _ = cargar_faiss(path, embeddings)
            if vs is not None:
                try:
                    if len(vs.docstore._dict) >= _MAX_DOCS_MEMORIA:
                        logger.debug("Memoria del agente %s llena (%d docs)", agente_id, _MAX_DOCS_MEMORIA)
                        return False
                    similares = vs.similarity_search_with_score_by_vector(vector, k=1)
                    if similares and similares[0][1] <= _UMBRAL_DUPLICADO:
                        return False
                except Exception:
                    pass
                vs.add_embeddings([(texto, vector)], metadatas=[metadata])
            else:
                vs = FAISS.from_embeddings(
                    text_embeddings=[(texto, vector)],
                    embedding=embeddings,
                    metadatas=[metadata],
                )
            guardar_faiss_atomico(vs, path)
        from ..consultor.retrieval import invalidate_vectorstore_cache
        invalidate_vectorstore_cache(path)
        return True
    except Exception as exc:
        logger.warning("No se pudo guardar memoria del agente %s: %s", agente_id, exc)
        return False


def guardar_interaccion(agente_id, embeddings, pregunta: str, respuesta: str,
                        conversacion_id: str = None) -> bool:
    """Indexa un par pregunta→respuesta en la memoria del agente."""
    pregunta = (pregunta or '').strip()
    respuesta = (respuesta or '').strip()
    if not pregunta or len(respuesta) < _MIN_RESPUESTA_CHARS:
        return False
    texto = (
        f"Cliente: {pregunta[:_MAX_PREGUNTA_CHARS]}\n"
        f"Asistente: {respuesta[:_MAX_RESPUESTA_CHARS]}"
    )
    return _indexar_texto(
        agente_id, embeddings, texto,
        {'origen': 'memoria_conversacion', 'conversacion_id': conversacion_id or ''},
    )


def _guardar_interaccion_en_hilo(*args, **kwargs):
    """`guardar_interaccion` en el hilo de fondo; al terminar cierra la conexión a la base que abrió ese hilo (la
    verificación y el registro del consumo escriben en la base). Revisión 2026-12-08 (lote 3, ronda 3)."""
    from django.db import close_old_connections
    try:
        return guardar_interaccion(*args, **kwargs)
    finally:
        close_old_connections()


def guardar_interaccion_async(agente_id, embeddings, pregunta: str, respuesta: str,
                              conversacion_id: str = None) -> None:
    """Versión en background — no agrega latencia a la respuesta del chat."""
    hilo = threading.Thread(
        target=_guardar_interaccion_en_hilo,
        args=(agente_id, embeddings, pregunta, respuesta),
        kwargs={'conversacion_id': conversacion_id},
        daemon=True,
    )
    hilo.start()


def guardar_conocimiento(agente_id, embeddings, texto: str, origen: str = 'resumen_conversacion',
                         conversacion_id: str = None) -> bool:
    """Indexa conocimiento consolidado (ej. el resumen de una conversación cerrada)."""
    texto = (texto or '').strip()
    if len(texto) < _MIN_RESPUESTA_CHARS:
        return False
    return _indexar_texto(
        agente_id, embeddings, texto[:2000],
        {'origen': origen, 'conversacion_id': conversacion_id or ''},
        espera_candado=_CANDADO_ESPERA_CORTA_SEG,  # corre en el hilo de quien cierra la conversación
    )


def recuperar_memoria(agente_id, embeddings, query: str, k: int = _MEMORIA_K,
                      max_chars: int = _MAX_CHARS_BLOQUE,
                      excluir_conversacion: str = None,
                      query_vector=None,
                      umbral_distancia: float = _UMBRAL_RELEVANCIA) -> str:
    """Recupera los aprendizajes más afines como bloque compacto de contexto.

    Con `query_vector` no se re-embebe el query (el caller ya lo calculó para
    la búsqueda principal). Excluye lo aprendido en la conversación actual y
    corta al presupuesto de chars. Devuelve '' si no hay nada relevante.

    `umbral_distancia`: distancia L2² máxima para considerar un recuerdo
    relevante (embeddings normalizados: 1.4 ≈ coseno 0.3). Recuerdos más
    lejanos se descartan — antes se inyectaba el top-k aunque no tuviera
    relación con la pregunta, gastando tokens. None = sin filtro.
    """
    if embeddings is None or not (query or '').strip():
        return ''
    path = ruta_memoria_agente(agente_id)
    if not os.path.exists(os.path.join(path, 'index.faiss')):
        return ''
    try:
        from ..consultor.retrieval import _get_vectorstore_cached
        vs = _get_vectorstore_cached(path, embeddings)
        if vs is None:
            return ''
        if query_vector is not None:
            docs_scored = vs.similarity_search_with_score_by_vector(query_vector, k=max(k * 2, k))
        else:
            docs_scored = vs.similarity_search_with_score(query, k=max(k * 2, k))
        if umbral_distancia is not None:
            docs = [d for d, score in docs_scored if score <= umbral_distancia]
        else:
            docs = [d for d, _ in docs_scored]
    except Exception as exc:
        logger.debug("Memoria RAG del agente %s no disponible: %s", agente_id, exc)
        return ''

    partes, total, usados = [], 0, 0
    for d in docs:
        if usados >= k:
            break
        if excluir_conversacion and d.metadata.get('conversacion_id') == excluir_conversacion:
            continue
        contenido = (d.page_content or '').strip()
        if not contenido or contenido in partes:
            continue
        if total + len(contenido) > max_chars:
            continue
        partes.append(contenido)
        total += len(contenido)
        usados += 1

    if not partes:
        return ''
    return (
        "## Memoria de conversaciones previas (respuestas que ya diste a otros clientes) ##\n"
        + "\n---\n".join(partes)
        + "\n## fin memoria ##"
    )
