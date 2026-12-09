"""
Interfaz abstracta para providers de LLM.

Cada provider concreto (Gemini, OpenAI, Claude, etc.) implementa esta clase y se
registra en `agents_ai/providers/__init__.py`. El resto del código consume providers
exclusivamente a través de esta interfaz — no importa proveedores concretos.

Para agregar un proveedor nuevo:
  1. Crear `agents_ai/providers/<nombre>.py` con una clase `<Nombre>Provider(BaseProvider)`
  2. Agregar el `(id, 'NOMBRE')` correspondiente a `crm.models.PROVEEDOR_CHOICES`
  3. Registrarlo en `PROVIDERS` y `PROVEEDOR_ID_TO_NAME` en `providers/__init__.py`
"""
import functools
from abc import ABC, abstractmethod

# Presupuestos de red compartidos por todos los providers. Sin timeout explícito
# los SDKs cuelgan el hilo del webhook minutos enteros (Gemini reintenta 6 veces
# con backoff exponencial por defecto) antes de pasar a la siguiente API Key.
LLM_TIMEOUT_SEGUNDOS = 60
LLM_TIMEOUT_LOCAL_SEGUNDOS = 120  # modelos auto-hospedados (Ollama) generan más lento
LLM_MAX_RETRIES = 1
EMBEDDINGS_TIMEOUT_SEGUNDOS = 30
EMBEDDINGS_MAX_RETRIES = 1


def _con_guardia_de_chat(get_llm):
    """Envuelve el `get_llm` de un provider: si el modelo es de imágenes lanza `ModeloDeImagenEnChat` antes de
    construir el cliente, sin llamar al proveedor."""
    @functools.wraps(get_llm)
    def con_guardia(self, *args, **kwargs):
        from .capacidades import exigir_modelo_de_chat
        exigir_modelo_de_chat(kwargs['model_name'] if 'model_name' in kwargs else (args[1] if len(args) > 1 else None))
        return get_llm(self, *args, **kwargs)
    return con_guardia


def _ollama_local_del_administrador(base_url) -> bool:
    """La única excepción al control de destino: una clave de OLLAMA LOCAL (proveedor 8) con esa base_url creada por
    un Administrador de la plataforma."""
    from crm.models import ApiKeyIA
    from seguridad.perfiles import es_administrador_plataforma
    claves = ApiKeyIA.objects.filter(proveedor=8, base_url=base_url, status=True).select_related('usuario_creacion')
    return any(es_administrador_plataforma(c.usuario_creacion) for c in claves if c.usuario_creacion_id)


def validar_base_url_en_uso(proveedor, base_url):
    """Se llama en CADA construcción del cliente (get_llm y get_embeddings), no solo al guardar: si el DNS de la
    base_url cambió después de guardarla y ahora resuelve a una dirección interna, se corta aquí. Lanza
    `core.red_segura.DestinoBloqueado` (un ValueError). Limitación: valida pero no fija la IP dentro del SDK del
    proveedor (langchain/openai/google crean su propio cliente HTTP)."""
    if not base_url:
        return
    if getattr(proveedor, 'name', '') == 'ollama_local' and _ollama_local_del_administrador(base_url):
        return
    from core.red_segura import resolver_destino_seguro
    resolver_destino_seguro(base_url, permitir_sin_resolver=True)


def _con_base_url_segura(metodo, posicion):
    @functools.wraps(metodo)
    def envoltura(self, *args, **kwargs):
        base_url = kwargs.get('base_url', args[posicion - 1] if len(args) >= posicion else None)
        validar_base_url_en_uso(self, base_url)
        return metodo(self, *args, **kwargs)
    return envoltura


def _con_clave_descifrada(metodo, nombre='apikey', uso='chat'):
    """Envuelve `get_llm`, `get_embeddings` y `list_models`: pasa la clave por el control único
    (`autorizacion.exigir_clave`): si sigue cifrada lanza `ClaveNoDescifrada` y si es de la plataforma sin permiso
    vigente, `SinPermisoDePlataforma`, sin construir el cliente ni llamar al proveedor. Los embeddings de una clave de
    la plataforma salen vigilados (`autorizacion.vigilar_embeddings`: indexar cuenta fragmentos)."""
    @functools.wraps(metodo)
    def con_guardia(self, *args, **kwargs):
        from .autorizacion import exigir_clave, vigilar_embeddings
        clave = kwargs[nombre] if nombre in kwargs else (args[0] if args else None)
        exigir_clave(clave, uso=uso)
        resultado = metodo(self, *args, **kwargs)
        return vigilar_embeddings(resultado, clave) if uso == 'embeddings' else resultado
    return con_guardia


class BaseProvider(ABC):
    """Interfaz que cada proveedor de LLM debe implementar."""

    name: str = ""  # identificador interno: 'gemini', 'openai', 'claude', etc.

    def __init_subclass__(cls, **kwargs):
        """Todo `get_llm` concreto pasa por la guardia de chat (`capacidades.exigir_modelo_de_chat`). Los pocos sitios
        que construyen el cliente a mano la llaman también (ver `capacidades.exigir_modelo_de_chat`). `get_llm`,
        `get_embeddings` y `list_models` pasan además por el control único de las claves de la plataforma
        (`autorizacion.exigir_clave`)."""
        super().__init_subclass__(**kwargs)
        propio = cls.__dict__.get('get_llm')
        if propio is not None and not getattr(propio, '__isabstractmethod__', False):
            cls.get_llm = _con_base_url_segura(_con_clave_descifrada(_con_guardia_de_chat(propio)), 5)
        embeddings = cls.__dict__.get('get_embeddings')
        if embeddings is not None and not getattr(embeddings, '__isabstractmethod__', False):
            cls.get_embeddings = _con_base_url_segura(_con_clave_descifrada(embeddings, uso='embeddings'), 2)
        modelos = cls.__dict__.get('list_models')
        if modelos is not None and not getattr(modelos, '__isabstractmethod__', False):
            cls.list_models = _con_clave_descifrada(modelos, 'api_key', 'modelos')

    @abstractmethod
    def default_model(self) -> str:
        """Modelo por defecto cuando no se especifica uno."""
        ...

    @abstractmethod
    def get_llm(self, apikey: str, model_name: str, max_output_tokens: int, temperature: float = 0.1,
                base_url: str | None = None, razonamiento: bool = True):
        """Devuelve una instancia LangChain del LLM.

        `base_url` — endpoint alternativo para providers auto-hospedados u
        OpenAI-compatibles (Ollama, Huawei MaaS). Los providers cloud lo ignoran.

        `razonamiento=False` apaga el pensamiento extendido en los modelos que lo
        traen encendido de fábrica. No es un detalle de calidad sino de costo:
        los tokens de razonamiento **se facturan como salida**. Medido en
        producción, el análisis de sentimiento gastaba ~1.900 tokens de salida
        para devolver un JSON de tres campos sobre un texto de 350. Usalo en
        tareas de clasificación y extracción, donde el modelo no tiene nada que
        deliberar. Los providers que no lo soportan ignoran el parámetro.
        """
        ...

    @abstractmethod
    def get_embeddings(self, apikey: str, base_url: str | None = None):
        """Devuelve una instancia LangChain de embeddings para FAISS."""
        ...

    @abstractmethod
    def extract_tokens(self, ai_message) -> tuple[int, int]:
        """Extrae (tokens_input, tokens_output) de un AIMessage."""
        ...
