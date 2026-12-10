"""Capacidades por modelo, sin columnas ni migraciones. La fuente única es `crm/claves_defecto.CAPACIDADES_MODELO`
(la usa también "Claves por defecto"): una key es "solo imágenes" si su modelo genera imágenes. Agregar un modelo es
agregar una línea allí."""
import contextlib
import contextvars

_PERMITIR_MODELO_DE_IMAGEN = contextvars.ContextVar('permitir_modelo_de_imagen', default=False)


class ModeloDeImagenEnChat(Exception):
    """Se pidió un chat con un modelo de imágenes. Lo lanza `exigir_modelo_de_chat` antes de construir el
    cliente: no es un fallo del proveedor y no cambia el estado de la clave (`crm.topes_ia.registrar_error_de_clave`)."""

    def __init__(self, modelo, tipo='imágenes'):
        self.modelo = modelo
        super().__init__(f'El modelo {modelo} es de {tipo} y no responde chats; no se llamó al proveedor.')


def _defecto():
    from crm import claves_defecto
    return claves_defecto


def capacidades(modelo):
    return _defecto().capacidades(modelo)


def modelos_de_imagen():
    return _defecto().MODELOS_IMAGEN


def es_modelo_imagen(modelo):
    return 'imagenes' in capacidades(modelo)


def es_modelo_video(modelo):
    return 'video' in capacidades(modelo)


def modelos_de_video():
    return _defecto().MODELOS_VIDEO


def tipo_de_modelo(modelo):
    """'imagenes', 'video' o 'chat': para qué sirve una key según su modelo."""
    if es_modelo_video(modelo):
        return 'video'
    return 'imagenes' if es_modelo_imagen(modelo) else 'chat'


def no_responde_chat(modelo):
    """True si el modelo es de imágenes o de video: nunca responde un chat, ni como respaldo."""
    return tipo_de_modelo(modelo) != 'chat'


def modelos_sin_chat():
    return modelos_de_imagen() + modelos_de_video()


def permite_editar(modelo):
    return 'edita' in capacidades(modelo)


def video_desde_imagen(modelo):
    """True si el modelo de video arma un clip a partir de una imagen inicial y un texto (MiniMax H3 con `first_frame`,
    Kling 2.6 Pro de Magnific con `image`)."""
    return 'video_desde_imagen' in capacidades(modelo)


def edita_video(modelo):
    """True si el modelo de video edita un video existente (video a video). Ningún modelo integrado lo hace hoy: se
    marca con 'edita_video' en `crm/claves_defecto.CAPACIDADES_MODELO` cuando se integre uno."""
    return 'edita_video' in capacidades(modelo)


def etiqueta_capacidad(modelo):
    """Texto corto para las pantallas: 'Solo imágenes', 'Solo imágenes · permite editar', 'Solo video' o ''."""
    if es_modelo_video(modelo):
        return 'Solo video'
    if not es_modelo_imagen(modelo):
        return ''
    return 'Solo imágenes · permite editar' if permite_editar(modelo) else 'Solo imágenes'


def solo_chat(consulta):
    """Quita de un queryset de `ApiKeyIA` las keys de imágenes y de video: no deben responder chats, el WebService ni
    la clasificación de comentarios."""
    return consulta.exclude(modelo__in=modelos_sin_chat())


def token_sistema_chat(confi):
    """La key de IA del sistema (`Configuracion.token_ia`) si puede responder chats; None si no hay o es de imágenes."""
    token = getattr(confi, 'token_ia', None) if confi is not None else None
    if token is None or es_modelo_imagen(token.modelo) or es_modelo_video(token.modelo):
        return None
    return token


def exigir_modelo_de_chat(modelo):
    """Guardia central que falla cerrado: lanza `ModeloDeImagenEnChat` si `modelo` es de imágenes. La llaman todos
    los sitios que construyen un cliente de chat: `BaseProvider.get_llm` en todos los providers,
    `ai_actions.base.build_llm` (también con JSON forzado, la fábrica de `invocar_json`), `agentes.auditor._invocar_llm`
    y el análisis de imágenes de `crm.api_ia` y `crm.view_chat_agente`. Así ningún camino de texto manda un chat con una
    key de imágenes aunque se haya escapado de los filtros de antes. Quien construya un cliente de chat nuevo debe
    llamarla."""
    if es_modelo_video(modelo):
        raise ModeloDeImagenEnChat(modelo, 'video')
    if es_modelo_imagen(modelo) and not _PERMITIR_MODELO_DE_IMAGEN.get():
        raise ModeloDeImagenEnChat(modelo)


@contextlib.contextmanager
def permitir_modelo_de_imagen():
    """Única excepción a la guardia: «Probar» de una key de imágenes de otro proveedor (Gemini), que acepta un
    mensaje corto de texto. Las keys de imágenes de MiniMax se prueban con una generación, nunca con un chat."""
    marca = _PERMITIR_MODELO_DE_IMAGEN.set(True)
    try:
        yield
    finally:
        _PERMITIR_MODELO_DE_IMAGEN.reset(marca)
