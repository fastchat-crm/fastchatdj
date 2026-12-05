"""Provider de texto para MiniMax (API compatible con OpenAI en https://api.minimax.io/v1).

La base sale de la key (`ApiKeyIA.base_url`) y, si está vacía, es la oficial. La clave viaja a esa base, así que solo
se aceptan https y los hosts oficiales de `HOSTS_MINIMAX`: una key de cliente no puede mandar la clave a otro servidor.
Las imágenes no pasan por aquí: ver `agents_ai/generacion_imagen.py`.
"""
from urllib.parse import urlsplit

from .base import LLM_TIMEOUT_SEGUNDOS
from .openai_compat import OpenAICompatProvider

HOSTS_MINIMAX = ('api.minimax.io', 'api.minimaxi.com')
MODELOS_IMAGEN_MINIMAX = ('image-01', 'image-01-live')


def modelo_compatible(modelo):
    """True si `modelo` es de MiniMax: los de texto empiezan con 'MiniMax-' y los de imágenes son image-01 e
    image-01-live."""
    modelo = (modelo or '').strip()
    return modelo.startswith('MiniMax-') or modelo in MODELOS_IMAGEN_MINIMAX


def base_permitida(url):
    """True si `url` es https y su host es uno oficial de MiniMax (sin usuario ni puerto raro)."""
    try:
        partes = urlsplit((url or '').strip())
        return (partes.scheme == 'https' and (partes.hostname or '').lower() in HOSTS_MINIMAX
                and partes.username is None and partes.port in (None, 443))
    except ValueError:
        return False


class MiniMaxProvider(OpenAICompatProvider):
    name = "minimax"
    default_base_url = "https://api.minimax.io/v1"
    timeout_segundos = LLM_TIMEOUT_SEGUNDOS

    def default_model(self) -> str:
        return "MiniMax-M2"

    def _resolver_base_url(self, base_url) -> str:
        if (base_url or '').strip() and not base_permitida(base_url):
            raise ValueError("La Base URL de MiniMax debe ser https y de un host oficial (api.minimax.io).")
        return super()._resolver_base_url(base_url)

    def get_embeddings(self, apikey, base_url=None):
        raise NotImplementedError(
            "MiniMax no se usa para embeddings aquí. "
            "Configura una API Key adicional con Gemini u OpenAI para el vectorstore."
        )
