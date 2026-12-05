import os
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
from langchain_community.document_loaders import (
    PyPDFLoader, CSVLoader, JSONLoader, UnstructuredExcelLoader
)
from langchain.docstore.document import Document

from ..providers import get_provider
from .extraccion import extraer_texto_archivo
from .indice_atomico import cargar_faiss, guardar_faiss_atomico, leer_manifiesto

# Fragmentación única para todos los índices (archivos, textos y correcciones).
# Presupuesto en agente_consultor.py: _MAX_CONTEXT_CHARS 2.500 menos
# _MAX_STATIC_CHARS 1.200 del contexto estático (en modo FAISS siempre lo hay)
# deja 1.300 caracteres a FAISS: con 700 entra el mejor fragmento entero y parte
# del segundo; con el tamaño anterior (2.000/200) entraban 1.300 caracteres del
# primero, cortado. Sin contexto estático caben los 3 fragmentos de k=3.
TAMANO_FRAGMENTO = 700
SOLAPE_FRAGMENTO = 100
# Primero párrafos, luego líneas y luego frases; el separador queda al final
# del fragmento para no empezar un fragmento con ". ".
SEPARADORES_FRAGMENTO = ["\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ", ""]
# Fragmentos más cortos que esto (restos sueltos como "Gracias.") se descartan,
# salvo que el texto completo sea así de corto.
MIN_CHARS_FRAGMENTO = 40


def dividir_documentos(docs):
    """Divide documentos con la fragmentación única del proyecto."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=TAMANO_FRAGMENTO,
        chunk_overlap=SOLAPE_FRAGMENTO,
        separators=SEPARADORES_FRAGMENTO,
        keep_separator='end',
    )
    partes = [d for d in splitter.split_documents(docs) if (d.page_content or '').strip()]
    utiles = [d for d in partes if len(d.page_content.strip()) >= MIN_CHARS_FRAGMENTO]
    return utiles or partes


class VectorStoreManager:
    def __init__(self, storage_dir, provider: str, apikey: str, base_url: str = None):
        self.storage_dir = storage_dir
        # Provider: acepta string ('gemini', 'openai') o int — ver providers/__init__.py
        self._provider_obj = get_provider(provider)
        self.provider = self._provider_obj.name
        self._proveedor_original = provider
        self.apikey = apikey
        self.base_url = (base_url or '').strip() or None
        self.embeddings = self._provider_obj.get_embeddings(self.apikey, base_url=self.base_url)
        os.makedirs(self.storage_dir, exist_ok=True)

    def get_loader(self, file_path):
        if file_path.endswith('.pdf'):
            return PyPDFLoader(file_path)
        elif file_path.endswith('.csv'):
            return CSVLoader(file_path)
        elif file_path.endswith('.json'):
            return JSONLoader(file_path)
        elif file_path.endswith('.xlsx'):
            return UnstructuredExcelLoader(file_path)
        else:
            raise ValueError("Formato de archivo no soportado")

    @staticmethod
    def _extract_raw_text(file_path: str) -> str:
        """Extrae el texto completo de un archivo sin fragmentarlo ni embedear.

        Delegado a la tubería única (Tika primero, loaders locales de respaldo).
        """
        return extraer_texto_archivo(file_path)

    def build_from_string(self, text: str, metadata: dict = None):
        metadata = metadata or {}
        doc = Document(page_content=text, metadata=metadata)
        return dividir_documentos([doc])

    def load_and_split(self, file_path, metadata=None):
        try:
            loader = self.get_loader(file_path)
            docs = loader.load()
        except Exception:
            # Formatos sin loader local (docx, ppt, imágenes, ...) — vía Tika
            texto = extraer_texto_archivo(file_path)
            if not texto:
                raise ValueError("Formato de archivo no soportado o sin texto legible")
            return self.build_from_string(texto, metadata)

        if not any((d.page_content or '').strip() for d in docs):
            # PDF escaneado u otro archivo sin texto embebido — reintento vía Tika (OCR)
            texto = extraer_texto_archivo(file_path)
            if texto:
                return self.build_from_string(texto, metadata)

        for d in docs:
            d.metadata.update(metadata or {})

        return dividir_documentos(docs)

    def _manifiesto(self, extra=None) -> dict:
        """Con qué embeddings se arma el índice: AgenteConsultor consulta con el mismo proveedor."""
        datos = {'proveedor': self._proveedor_original, 'proveedor_nombre': self.provider}
        datos.update(extra or {})
        return datos

    def build_and_save(self, docs, nombre_directorio, manifiesto=None):
        vs = FAISS.from_documents(docs, self.embeddings)
        vector_path = os.path.join(self.storage_dir, nombre_directorio)
        # Versión nueva completa + cambio atómico: un lector nunca ve .faiss y .pkl mezclados.
        guardar_faiss_atomico(vs, vector_path, manifiesto=self._manifiesto(manifiesto))
        return vector_path

    def vectorstore_exists(self, nombre_directorio):
        faiss_path = os.path.join(self.storage_dir, nombre_directorio)
        return os.path.exists(os.path.join(faiss_path, "index.faiss"))

    def cargar_vectorstore(self, nombre_directorio):
        path = os.path.join(self.storage_dir, nombre_directorio)
        return FAISS.load_local(path, self.embeddings)

    def add_correction(self, vectorstore_path: str, pregunta: str, respuesta_correcta: str) -> bool:
        """
        Agrega un par pregunta→respuesta correcta al FAISS existente como nuevo documento.
        Si el índice no existe aún, lo crea desde cero.

        Returns True si se guardó correctamente.
        """
        text = (
            f"Pregunta: {pregunta.strip()}\n"
            f"Respuesta correcta: {respuesta_correcta.strip()}"
        )
        doc = Document(
            page_content=text,
            metadata={"source": "feedback_humano", "tipo": "correccion"}
        )
        docs = dividir_documentos([doc])

        vs, _ = cargar_faiss(vectorstore_path, self.embeddings)
        anterior = {}
        if vs is not None:
            anterior = leer_manifiesto(vectorstore_path)
            vs.add_documents(docs)
        else:
            vs = FAISS.from_documents(docs, self.embeddings)

        # Conserva la key con que se armó el índice; el proveedor es el de estos embeddings.
        extra = {'apikey_id': anterior['apikey_id']} if anterior.get('apikey_id') else None
        guardar_faiss_atomico(vs, vectorstore_path, manifiesto=self._manifiesto(extra))
        return True
