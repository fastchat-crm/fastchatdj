"""Retrieval — cache de FAISS en memoria, búsqueda híbrida BM25+MMR y recortes de contexto."""
import heapq
import logging
import math
import os
import re
import threading
import unicodedata

from ..rag.indice_atomico import cargar_faiss, identidad_indice

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# FAISS in-memory cache — keyed by path, invalidado cuando cambia la versión
# publicada del índice (carpeta real + mtimes, ver rag/indice_atomico.py)
# ---------------------------------------------------------------------------
_faiss_cache: dict[str, tuple[tuple, object]] = {}
_bm25_cache: dict[str, tuple[tuple, object]] = {}

# Constante de la fusión por rango recíproco (RRF). 60 es el valor del artículo
# original y el habitual: suaviza la diferencia entre los primeros puestos.
_RRF_K = 60

# Evidencia léxica mínima para que un acierto BM25 entre al contexto. BM25 no
# pasa por el umbral de distancia, así que una palabra suelta de una pregunta
# larga no basta. Un documento entra si:
# - coincide en al menos min(2, palabras de la pregunta) palabras distintas, o
#   cubre al menos `_BM25_COBERTURA` de las palabras de la pregunta; y
# - su puntaje es al menos `_BM25_PUNTAJE_RELATIVO` del mejor de la consulta.
# Si la búsqueda densa no devolvió nada (todo quedó lejos del umbral), BM25 va
# solo y exige las DOS condiciones de coincidencia (coincidencia fuerte): así no
# reemplaza al SIN_DATOS ni a la sección relevante del contexto estático.
_BM25_MIN_COINCIDENCIAS = 2
_BM25_COBERTURA = 0.5
_BM25_PUNTAJE_RELATIVO = 0.3
_cache_lock = threading.Lock()


def _ruta_vectorstore_permitida(path: str) -> bool:
    """FAISS.load_local deserializa pickle (ejecución de código si el índice es
    malicioso). Solo permitimos rutas DENTRO de las carpetas propias de la app
    (MEDIA_ROOT / BASE_DIR) para que no se cargue un índice colocado en otro
    lugar del disco."""
    try:
        from django.conf import settings
        real = os.path.realpath(path)
        permitidas = []
        for attr in ('MEDIA_ROOT', 'BASE_DIR'):
            base = getattr(settings, attr, None)
            if base:
                permitidas.append(os.path.realpath(str(base)))
        return any(real == b or real.startswith(b + os.sep) for b in permitidas)
    except Exception:
        return False


def _get_vectorstore_cached(path: str, embeddings) -> object | None:
    """Carga FAISS desde disco con cache basado en la versión publicada del índice.

    La carga resuelve el enlace de la versión una sola vez, así el .faiss y el
    .pkl salen siempre de la misma versión (nunca un estado mezclado).
    """
    if not _ruta_vectorstore_permitida(path):
        logger.error("Ruta de vectorstore fuera del área permitida, no se carga: %s", path)
        return None
    identidad = identidad_indice(path)
    if identidad is None:
        return None

    with _cache_lock:
        cached = _faiss_cache.get(path)
        if cached is not None and cached[0] == identidad:
            return cached[1]
        vs, identidad = cargar_faiss(path, embeddings)
        if vs is None:
            return None
        _faiss_cache[path] = (identidad, vs)
        return vs


def invalidate_vectorstore_cache(path: str) -> None:
    """Llamar después de reconstruir un vectorstore para forzar recarga."""
    with _cache_lock:
        _faiss_cache.pop(path, None)
        _bm25_cache.pop(path, None)


# ---------------------------------------------------------------------------
# Búsqueda híbrida
# ---------------------------------------------------------------------------

def _dedup_preservando_orden(docs) -> list:
    """Elimina chunks duplicados respetando el ranking MMR."""
    seen = set()
    result = []
    for d in docs:
        key = d.page_content
        if key not in seen:
            seen.add(key)
            result.append(d)
    return result


def preprocesar_bm25(texto: str) -> list:
    """Tokens para BM25, iguales al indexar y al consultar.

    Minúsculas, sin tildes, sin puntuación, sin palabras vacías
    (`_PALABRAS_VACIAS_BM25`) y con el plural reducido (`_singular`). Antes BM25 usaba
    `text.split()`: "Envío", "envio" y "envío?" eran tres palabras distintas.
    Los códigos con guion, punto o barra ("CAM-001") dan sus partes y también
    la forma unida ("cam001").
    """
    if not texto:
        return []
    texto = unicodedata.normalize('NFKD', str(texto).lower())
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    tokens = [_singular(t) for t in re.findall(r'\w+', texto) if t not in _PALABRAS_VACIAS_BM25]
    for compuesto in re.findall(r'\w+(?:[-./]\w+)+', texto):
        tokens.append(re.sub(r'[-./]', '', compuesto))
    return tokens


def _singular(token: str) -> str:
    """Plural español liviano, solo para BM25 y en palabras de más de 4 letras.

    Quita una "-s" final y después una "-e" final: así "-es" y "-s" se
    resuelven igual en singular y plural, sin tener que adivinar cuál era
    ("horarios" y "horario" → "horario"; "pasteles" y "pastel" → "pastel";
    "clientes" y "cliente" → "client"). Se aplica igual al indexar y al
    consultar, por eso la raíz no necesita ser una palabra real.
    """
    if len(token) <= 4 or token.isdigit():
        return token
    if token.endswith('s'):
        token = token[:-1]
    if token.endswith('e'):
        token = token[:-1]
    return token


def _vectorizador_bm25(corpus):
    """BM25Okapi con la IDF de Lucene: log(1 + (N - n + 0.5) / (n + 0.5)), siempre positiva.

    La IDF clásica de rank_bm25 vale 0 cuando la palabra está en la mitad de
    los documentos y es negativa (con un piso que también puede ser negativo)
    en corpus chicos. Con la de Lucene un puntaje > 0 significa exactamente
    que el documento comparte alguna palabra con la pregunta, que es lo que
    `_buscar_bm25` necesita para descartar los de puntaje 0.
    """
    from rank_bm25 import BM25Okapi

    class _BM25IdfPositiva(BM25Okapi):
        def _calc_idf(self, nd):
            for palabra, frecuencia in nd.items():
                self.idf[palabra] = math.log(1 + (self.corpus_size - frecuencia + 0.5) / (frecuencia + 0.5))
            self.average_idf = (sum(self.idf.values()) / len(self.idf)) if self.idf else 0.0

    return _BM25IdfPositiva(corpus)


def _build_bm25(vs, k: int = 5):
    """
    Construye un índice BM25 desde los documentos almacenados en el docstore FAISS.
    BM25 busca por keywords exactas; complementa la búsqueda semántica de FAISS.
    Devuelve None si rank_bm25 no está instalado o el vectorstore está vacío.
    """
    if not vs:
        return None
    try:
        from langchain_community.retrievers import BM25Retriever
        docs = [d for d in vs.docstore._dict.values() if getattr(d, 'page_content', '').strip()]
        if not docs:
            return None
        retriever = BM25Retriever(
            vectorizer=_vectorizador_bm25([preprocesar_bm25(d.page_content) for d in docs]),
            docs=docs,
            preprocess_func=preprocesar_bm25,
        )
        retriever.k = k
        return retriever
    except Exception as e:
        logger.debug("BM25 no disponible (rank_bm25 no instalado?): %s", e)
        return None


def _get_bm25_cached(path: str, vs, k: int = 5):
    """BM25 cacheado por path+mtime — evita re-tokenizar todo el docstore en cada mensaje.

    Tokenizar el corpus completo es O(N docs) y antes ocurría en cada construcción
    de AgenteConsultor (= cada mensaje entrante). Ahora se construye una vez por
    versión del índice y se invalida junto al cache FAISS.
    """
    if vs is None:
        return None
    if not path:
        return _build_bm25(vs, k)
    identidad = identidad_indice(path)
    if identidad is None:
        return _build_bm25(vs, k)

    with _cache_lock:
        cached = _bm25_cache.get(path)
        if cached is not None and cached[0] == identidad:
            return cached[1]

    retriever = _build_bm25(vs, k)
    with _cache_lock:
        _bm25_cache[path] = (identidad, retriever)
    return retriever


def _buscar_bm25(bm25, query: str, k: int, solo: bool = False) -> list:
    """Top-k de BM25 con evidencia léxica real (reglas junto a `_BM25_MIN_COINCIDENCIAS`).

    Descarta los documentos con puntaje <= 0 (`get_top_n` de rank_bm25 los
    devolvía aunque no compartieran ninguna palabra), los de coincidencia
    débil y los que no llegan a `_BM25_PUNTAJE_RELATIVO` del mejor puntaje.
    `solo=True` (la búsqueda densa no devolvió nada) exige coincidencia fuerte.
    """
    tokens = bm25.preprocess_func(query)
    distintos = set(tokens)
    if not distintos:
        return []
    puntajes = bm25.vectorizer.get_scores(tokens)
    frecuencias = getattr(bm25.vectorizer, 'doc_freqs', None)
    # Solo los mejores candidatos, no todo el corpus ordenado (holgura para los que se descarten por coincidencia débil).
    orden = heapq.nlargest(max(k * 10, 50), range(len(puntajes)), key=lambda i: puntajes[i])
    if not orden or puntajes[orden[0]] <= 0:
        return []
    piso = puntajes[orden[0]] * _BM25_PUNTAJE_RELATIVO
    minimo = min(_BM25_MIN_COINCIDENCIAS, len(distintos))
    resultado = []
    for i in orden:
        if len(resultado) >= k or puntajes[i] <= 0 or puntajes[i] < piso:
            break
        coincidencias = len(distintos & set(frecuencias[i])) if frecuencias is not None else len(distintos)
        suficientes = coincidencias >= minimo
        cubre = coincidencias >= _BM25_COBERTURA * len(distintos)
        if (suficientes and cubre) if solo else (suficientes or cubre):
            resultado.append(bm25.docs[i])
    return resultado


def _fusion_rrf(listas, k_rrf: int = _RRF_K) -> list:
    """Fusión por rango recíproco: puntaje = suma de 1 / (k_rrf + posición).

    Un chunk que aparece arriba en BM25 y en la búsqueda densa sube; uno que
    solo aparece en una lista conserva su lugar relativo. Deduplica por
    contenido; ante un empate gana el mejor puesto y después el orden de las
    listas (BM25 primero, como antes).
    """
    puntaje, mejor_puesto, primero, orden = {}, {}, {}, {}
    for lista in listas:
        vistos = set()
        for puesto, doc in enumerate(lista):
            clave = doc.page_content
            if clave in vistos:
                continue
            vistos.add(clave)
            puntaje[clave] = puntaje.get(clave, 0.0) + 1.0 / (k_rrf + puesto + 1)
            mejor_puesto[clave] = min(mejor_puesto.get(clave, puesto), puesto)
            if clave not in primero:
                primero[clave] = doc
                orden[clave] = len(orden)
    claves = sorted(puntaje, key=lambda c: (-puntaje[c], mejor_puesto[c], orden[c]))
    return [primero[c] for c in claves]


def _filtrar_por_umbral(vs, query_vector, docs_sem: list, fetch_k: int, umbral_distancia: float) -> list:
    """Descarta chunks semánticos cuya distancia L2² al query supera el umbral.

    FAISS con embeddings normalizados: distancia² = 2·(1 - coseno), o sea
    umbral 1.4 ≈ coseno 0.3. Chunks por encima del umbral son ruido que
    gasta tokens y empuja al modelo a alucinar. Los resultados BM25 no se
    filtran (keyword exacta = señal fuerte por sí sola).
    """
    if not docs_sem or query_vector is None or umbral_distancia is None:
        return docs_sem
    try:
        scored = vs.similarity_search_with_score_by_vector(query_vector, k=fetch_k)
    except Exception as e:
        logger.debug("Score filter error: %s", e)
        return docs_sem
    permitidos = {doc.page_content for doc, score in scored if score <= umbral_distancia}
    filtrados = [d for d in docs_sem if d.page_content in permitidos]
    if len(filtrados) < len(docs_sem):
        logger.debug(
            "Umbral %.2f descartó %d/%d chunks semánticos",
            umbral_distancia, len(docs_sem) - len(filtrados), len(docs_sem),
        )
    return filtrados


def _hybrid_search(vs, bm25, query: str, k: int, lambda_mult: float, query_vector=None,
                   umbral_distancia: float = None, fetch_k: int = None) -> list:
    """
    Búsqueda híbrida BM25 + FAISS MMR.
    - BM25 : recupera por keywords exactas (nombres de productos, términos específicos);
             los documentos con puntaje 0 se descartan.
    - FAISS: recupera por similitud semántica
    Las dos listas se combinan con fusión por rango recíproco (`_fusion_rrf`).
    Duplicados eliminados por contenido.

    `fetch_k`: candidatos previos al MMR (`cfg_faiss_fetch_k` del agente).
    Sin valor se usa k*3, como antes. Nunca baja de k.

    `query_vector`: embedding pre-calculado del query. Cuando se pasa, la
    búsqueda usa *_by_vector y NO re-embebe — permite compartir UNA sola
    llamada de embedding entre documentos, enlaces y memoria.

    `umbral_distancia`: si se pasa junto con `query_vector`, los chunks
    semánticos con distancia mayor al umbral se descartan (ver
    _filtrar_por_umbral). None = sin filtro (comportamiento previo).
    """
    docs_kw  = []
    docs_sem = []
    try:
        fetch_k = max(int(fetch_k), k) if fetch_k else k * 3
    except (TypeError, ValueError):
        fetch_k = k * 3

    if vs:
        try:
            if query_vector is not None:
                docs_sem = vs.max_marginal_relevance_search_by_vector(
                    query_vector, k=k, fetch_k=fetch_k, lambda_mult=lambda_mult
                )
                docs_sem = _filtrar_por_umbral(vs, query_vector, docs_sem, fetch_k, umbral_distancia)
            else:
                docs_sem = vs.max_marginal_relevance_search(
                    query, k=k, fetch_k=fetch_k, lambda_mult=lambda_mult
                )
        except Exception as e:
            logger.debug("FAISS MMR search error: %s", e)

    if bm25:
        try:
            bm25.k = k
            # Sin resultados densos, BM25 solo entra con coincidencia fuerte.
            docs_kw = _buscar_bm25(bm25, query, k, solo=bool(vs) and not docs_sem)
        except Exception as e:
            logger.debug("BM25 search error: %s", e)

    return _fusion_rrf([_dedup_preservando_orden(docs_kw), _dedup_preservando_orden(docs_sem)])


def _trim_contexto(docs, max_chars: int = 4_000) -> str:
    """Une los chunks más relevantes hasta el techo de caracteres."""
    partes = []
    total = 0
    for d in docs:
        chunk = d.page_content.strip()
        if not chunk:
            continue
        if total + len(chunk) > max_chars:
            restante = max_chars - total
            if restante > 200:
                partes.append(chunk[:restante])
            break
        partes.append(chunk)
        total += len(chunk)
    return "\n\n".join(partes)


# ---------------------------------------------------------------------------
# Extracción de sección relevante (Modo A — contexto estático sin FAISS)
# ---------------------------------------------------------------------------

_STOP_WORDS_ES = frozenset({
    'dame', 'quiero', 'tienes', 'tiene', 'puedo', 'como', 'para', 'cual',
    'que', 'del', 'los', 'las', 'una', 'uno', 'con', 'sin', 'por', 'pero',
    'hay', 'hay', 'este', 'esta', 'ese', 'esa', 'algo', 'todo',
})

# BM25 descarta además artículos y preposiciones cortos, saludos y verbos de
# pedido comunes: con la IDF positiva "de", "la" o "tienen" sumaban puntaje en
# fragmentos sin relación ("¿tienen estacionamiento?" traía el catálogo de quesos
# porque decía "tienen"). Solo afecta a BM25; `_extraer_seccion_relevante` sigue
# con `_STOP_WORDS_ES`. Sin tildes: se compara después de quitarlas.
_PALABRAS_VACIAS_BM25 = _STOP_WORDS_ES | frozenset({
    'a', 'al', 'de', 'el', 'en', 'es', 'la', 'le', 'lo', 'me', 'mi', 'o', 'se', 'su', 'te', 'tu', 'un', 'y',
    'unos', 'unas', 'les', 'sus', 'mis', 'nos', 'yo', 'usted', 'ustedes',
    'hola', 'buenas', 'buenos', 'gracias', 'favor', 'porfa', 'porfavor',
    'tienen', 'tengo', 'tenemos', 'hacen', 'hace', 'hago', 'venden', 'vende', 'vendes', 'necesito', 'necesita',
    'quisiera', 'queria', 'saber', 'pueden', 'puede', 'puedes', 'podria', 'podrian', 'ofrecen', 'ofrece',
    'manejan', 'cuentan', 'existe', 'existen', 'son', 'estan', 'esta', 'dan', 'dar', 'sirve', 'hay',
    'informacion', 'info', 'algun', 'alguna', 'alguno',
})


def _extraer_seccion_relevante(texto: str, query: str, max_chars: int) -> str:
    """
    Mode A (sin FAISS): extrae la sección del documento más relevante al query.
    Busca keywords del query en el texto, retrocede al encabezado de sección más
    cercano (===, ---, ###) e incluye prefijo del documento + sección encontrada.
    Si no hay match, devuelve los primeros max_chars.
    """
    palabras = [
        w for w in re.findall(r'\w+', query.lower())
        if len(w) > 3 and w not in _STOP_WORDS_ES
    ]
    if not palabras:
        return texto[:max_chars]

    # Posición del primer keyword encontrado en el documento
    mejor_pos = len(texto)
    for palabra in palabras:
        pos = texto.lower().find(palabra)
        if 0 <= pos < mejor_pos:
            mejor_pos = pos

    if mejor_pos == len(texto):
        return texto[:max_chars]

    # Retroceder al inicio de sección más cercano (=== o ---) antes del match
    _SEPARADORES = re.compile(r'(?m)^(?:===|---|###|\*\*\*)')
    seccion_inicio = 0
    for m in _SEPARADORES.finditer(texto):
        if m.start() <= mejor_pos:
            seccion_inicio = m.start()
        else:
            break

    # Prefijo del documento (primeras líneas con el nombre/encabezado)
    prefijo_fin = min(300, seccion_inicio)
    prefijo = texto[:prefijo_fin].strip()
    presupuesto_seccion = max_chars - len(prefijo) - 10  # margen para "\n...\n"
    seccion = texto[seccion_inicio: seccion_inicio + presupuesto_seccion]

    if prefijo and not seccion.startswith(prefijo):
        return f"{prefijo}\n...\n{seccion}"
    return seccion
