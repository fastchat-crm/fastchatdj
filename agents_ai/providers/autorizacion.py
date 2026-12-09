"""Control único de las claves de la plataforma: ninguna llamada a un proveedor de IA sale con una clave de la plataforma
(`ApiKeyIA` sin perfil, global o no) sin un permiso vigente de `crm.ia_disponible`.

- `exigir_clave(valor, clave=None)`: la llaman TODOS los sitios que mandan una clave a un proveedor, justo antes de
  construir el cliente o de hacer la petición (`BaseProvider.get_llm`, `get_embeddings` y `list_models` por la
  envoltura de `base.py`; `get_llm_cached` y `get_embeddings_cached` antes de su caché; `ai_actions.base.build_llm`;
  `agentes.auditor`; el análisis de imágenes de `crm.api_ia` y `crm.view_chat_agente`; `voz.services`;
  `generacion_imagen.solicitar_imagenes` y `generacion_video._pedir`). Exige que la clave esté descifrada y, si es de
  la plataforma, que haya un permiso vigente en el contexto y que su verificación pase en ese momento. Si no, registra
  el intento (sin la clave) y lanza `SinPermisoDePlataforma`, que no cambia el estado de la clave. Las claves propias
  de un cliente pasan sin más.
- Los permisos los da solo `crm.ia_disponible` (`autorizar`, `autorizar_administrador`, `autorizar_sistema`): llevan el
  cliente, la función y el canal, vencen a los `VIGENCIA_SEG` y se verifican en cada uso (aprobación, IA apagada,
  topes de prueba, por defecto, propio y diario conjunto, topes de la plataforma y, en el chat web y el chat de prueba,
  la reserva del canal). La prueba `crm.test_control_ia_plataforma` enumera todos los sitios que llaman a un
  proveedor y falla si uno nuevo no pasa por `exigir_clave`, o si alguien fuera de `crm.ia_disponible` da permisos.

Un permiso se guarda en un `ContextVar`: pasa a las corrutinas y a `sync_to_async`, pero no a un `threading.Thread`
nuevo; quien llama a la IA en un hilo aparte copia el contexto (`contextvars.copy_context().run`).
Saber si un texto es de la plataforma cuesta una consulta: la respuesta se guarda `TTL_HUELLA_SEG` por huella en este
proceso y se olvida al guardar o borrar una `ApiKeyIA` (`olvidar_huellas`).
Documentación: .ai/docs/claves_por_defecto.md § Tercera y Cuarta revisión."""
import contextlib
import contextvars
import logging
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)

VIGENCIA_SEG = 900
TTL_HUELLA_SEG = 30
_HUELLAS = {}
_PERMISO = contextvars.ContextVar('ia_permiso_plataforma', default=None)


class SinPermisoDePlataforma(Exception):
    """Se iba a llamar a un proveedor con una clave de la plataforma sin permiso vigente o con un permiso que ya no
    pasa su verificación. No es un fallo del proveedor: no se llamó y la clave no se toca. `estado` es el
    `ia_disponible.Estado` que lo cortó, si lo hay, para mostrar el mensaje de siempre."""

    def __init__(self, motivo='sin_permiso', estado=None, texto=''):
        self.motivo = motivo
        self.estado = estado
        super().__init__(texto or 'La IA de la plataforma no está disponible para esta petición; no se llamó al '
                                  'proveedor.')


@dataclass(frozen=True)
class Permiso:
    perfil_id: object
    funcion: str
    canal: str
    verificar: object
    vence: float


def permiso_actual():
    """El permiso vigente del contexto, o None."""
    permiso = _PERMISO.get()
    if permiso is None or permiso.vence < time.monotonic():
        return None
    return permiso


@contextlib.contextmanager
def conceder(permiso):
    """Solo para `crm.ia_disponible`: deja `permiso` en el contexto mientras dura el bloque."""
    marca = _PERMISO.set(permiso)
    try:
        yield permiso
    finally:
        _PERMISO.reset(marca)


def fijar(permiso):
    """Solo para `crm.ia_disponible.abrir_canal`: deja `permiso` en el contexto actual sin bloque `with`. Solo se usa
    dentro de una copia del contexto que se descarta al terminar (`ia_disponible.con_canal`)."""
    _PERMISO.set(permiso)


def _huella(texto):
    from core.crypto import huella_apikey
    return huella_apikey(texto)


def olvidar_huellas(*_args, **_kwargs):
    """Descarta lo que este proceso recuerda de qué textos son de la plataforma. Corre al guardar o borrar una `ApiKeyIA`
    (señales que conecta `_conectar_olvido` la primera vez); un `update()` en bloque lo deja para el `TTL_HUELLA_SEG`."""
    _HUELLAS.clear()


def _conectar_olvido():
    from django.db.models.signals import post_delete, post_save
    from crm.models import ApiKeyIA
    post_save.connect(olvidar_huellas, sender=ApiKeyIA, weak=False, dispatch_uid='autorizacion_olvidar_huellas_guardar')
    post_delete.connect(olvidar_huellas, sender=ApiKeyIA, weak=False, dispatch_uid='autorizacion_olvidar_huellas_borrar')


def _es_texto_de_plataforma(texto):
    """Si `texto` es el secreto de una clave de la plataforma (sin perfil): por su huella y, para filas viejas sin huella,
    comparando el texto descifrado. Lo recuerda `TTL_HUELLA_SEG` por huella. Lanza si la base falla (quien llama falla
    cerrado)."""
    from crm.models import ApiKeyIA
    from crm.topes_ia import filtro_de_plataforma
    _conectar_olvido()
    huella = _huella(texto)
    ahora = time.monotonic()
    guardado = _HUELLAS.get(huella)
    if guardado is not None and guardado[0] > ahora:
        return guardado[1]
    plataforma = ApiKeyIA.objects.filter(filtro_de_plataforma())
    if plataforma.filter(descripcion_huella=huella).exists():
        resultado = True
    else:
        sin_huella = plataforma.filter(descripcion_huella__in=('', None)).only('id', 'descripcion')
        resultado = any(fila.descripcion == texto for fila in sin_huella)
    if len(_HUELLAS) > 1000:
        _HUELLAS.clear()
    _HUELLAS[huella] = (ahora + TTL_HUELLA_SEG, resultado)
    return resultado


def es_de_plataforma(valor, clave=None):
    """Si la clave es de la plataforma: sin perfil (global o no; Revisión 2026-12-08, ronda 5). Con el objeto `ApiKeyIA`
    se mira la fila; con solo el texto, su huella. Ante un error de lectura, True: falla cerrado."""
    if clave is not None and hasattr(clave, 'es_global'):
        return not getattr(clave, 'perfil_id', None)
    if not valor:
        return False
    try:
        return _es_texto_de_plataforma(str(valor))
    except Exception:
        logger.exception('IA: no se pudo comprobar si una clave es de la plataforma; se trata como de la plataforma')
        return True


def _cortar(motivo, clave, permiso, estado=None, texto=''):
    logger.warning('IA: se cortó una llamada con la clave de la plataforma %s (%s; cliente %s, función %s, canal %s); '
                   'no se llamó al proveedor', getattr(clave, 'id', '?'), motivo,
                   getattr(permiso, 'perfil_id', None), getattr(permiso, 'funcion', '-'), getattr(permiso, 'canal', '-'))
    raise SinPermisoDePlataforma(motivo, estado, texto)


USOS = ('chat', 'embeddings', 'imagenes', 'video', 'modelos', 'consulta')


def exigir_clave(valor, clave=None, uso='chat'):
    """Devuelve `valor` (el secreto que va al proveedor) o lanza: `core.crypto.ClaveNoDescifrada` si no se descifró;
    `SinPermisoDePlataforma` si es una clave de la plataforma sin permiso vigente o cuyo permiso ya no pasa. `uso`
    (uno de `USOS`) llega a la verificación del permiso: los embeddings de la plataforma no gastan el presupuesto de un
    canal y una `consulta` (el estado de una tarea ya pagada) solo exige que la cuenta siga válida y encendida."""
    if uso not in USOS:
        raise ValueError(f'Uso de clave desconocido: {uso}')
    from core.crypto import exigir_descifrada
    exigir_descifrada(valor)
    if not es_de_plataforma(valor, clave):
        return valor
    permiso = permiso_actual()
    if permiso is None:
        _cortar('sin permiso', clave, _PERMISO.get())
    try:
        estado = permiso.verificar(uso)
    except Exception:
        logger.exception('IA: no se pudo verificar el permiso de la plataforma; no se usa')
        _cortar('verificación con error', clave, permiso)
    if estado is not None:
        _cortar(f'verificación: {getattr(estado, "causa", estado)}', clave, permiso, estado)
    return valor


_SIN_MARCAS = contextvars.ContextVar('ia_indexar_sin_marcas', default=False)


@contextlib.contextmanager
def indexacion_sin_marcas():
    """Mientras dura el bloque, indexar no deja marcas de «ya visto» de 30 días: cada fragmento cuenta como nuevo contra
    el tope diario. Lo usa la memoria de conversaciones (un texto distinto por intercambio): no llena Redis de marcas y
    no abre una vía para re-embeber sin tope. Revisión 2026-12-08 (lote 3, ronda 2)."""
    marca = _SIN_MARCAS.set(True)
    try:
        yield
    finally:
        _SIN_MARCAS.reset(marca)


def exigir_indexacion(textos, respaldo=None):
    """Antes de embeber `textos` (fragmentos) para GUARDARLOS en un conocimiento (indexar) con una clave de la
    plataforma: el permiso del contexto (o, en un hilo sin contexto, `respaldo`, el de quien construyó el cliente) los
    verifica con `verificar('indexar', huellas)`, una huella por fragmento (Revisión 2026-12-08, lote 2: el presupuesto
    diario cuenta solo los fragmentos nuevos de la cuenta) y, en una cuenta por aprobar, su tope de prueba. Buscar
    (`embed_query`) no pasa por aquí. Si no, `SinPermisoDePlataforma`."""
    import hashlib
    permiso = permiso_actual()
    if permiso is None and respaldo is not None and respaldo.vence >= time.monotonic():
        permiso = respaldo
    if permiso is None:
        _cortar('sin permiso para indexar', None, _PERMISO.get())
    huellas = [hashlib.sha256(str(texto).encode('utf-8')).hexdigest()[:32] for texto in textos]
    try:
        estado = permiso.verificar('indexar_memoria' if _SIN_MARCAS.get() else 'indexar', huellas,
                                   sum(len(str(texto or '')) for texto in textos))
    except Exception:
        logger.exception('IA: no se pudo verificar el permiso para indexar con la plataforma; no se usa')
        _cortar('verificación con error al indexar', None, permiso)
    if estado is not None:
        from crm.ia_disponible import texto_de_indexacion
        _cortar(f'indexar: {getattr(estado, "causa", estado)}', None, permiso, estado, texto_de_indexacion(estado))


def exigir_busqueda(texto, respaldo=None):
    """Antes de embeber UNA búsqueda (`embed_query`) con una clave de la plataforma (Revisión 2026-12-08, lote 4): el
    permiso del contexto (o `respaldo`, el de quien construyó el cliente) la verifica con `verificar('buscar', (),
    caracteres)`: en una cuenta por aprobar, su tope de búsquedas del día y el techo de búsqueda de las cuentas por
    aprobar. Sin ningún permiso no se corta: el cliente ya pasó el control al construirse."""
    permiso = permiso_actual()
    if permiso is None and respaldo is not None and respaldo.vence >= time.monotonic():
        permiso = respaldo
    if permiso is None:
        return
    try:
        estado = permiso.verificar('buscar', (), len(str(texto or '')))
    except Exception:
        logger.exception('IA: no se pudo verificar el permiso para buscar con la plataforma; no se usa')
        _cortar('verificación con error al buscar', None, permiso)
    if estado is not None:
        _cortar(f'buscar: {getattr(estado, "causa", estado)}', None, permiso, estado)


def vigilar_embeddings(embeddings, apikey):
    """`embeddings` tal cual con una clave propia; con una de la plataforma, envuelto en `EmbeddingsVigilados`: cada
    `embed_documents` (indexar) pasa por `exigir_indexacion` con el número de fragmentos."""
    if embeddings is None or isinstance(embeddings, EmbeddingsVigilados) or not es_de_plataforma(apikey):
        return embeddings
    return EmbeddingsVigilados(embeddings, apikey)


def _clase_embeddings():
    try:
        from langchain_core.embeddings import Embeddings
        return Embeddings
    except ImportError:
        return object


class EmbeddingsVigilados(_clase_embeddings()):
    """Cliente de embeddings de una clave de la plataforma: buscar (`embed_query`) pasa directo; indexar
    (`embed_documents`) cuenta sus fragmentos con `exigir_indexacion`. Guarda el permiso de quien lo construyó para
    los hilos de memoria que lo usan sin contexto. Revisión 2026-12-08 (lote 3): lo que embebe se anota como consumo
    (`ia_disponible.anotar_embeddings`, origen `busqueda` o `indexacion`), que se registra en lote en `ConsumoTokenIA`.
    Lo demás lo responde el cliente envuelto."""

    def __init__(self, interno, apikey=''):
        self._interno = interno
        self._permiso = permiso_actual()
        self._huella = _huella(str(apikey)) if apikey else ''

    def _anotar(self, textos, origen):
        try:
            from crm.ia_disponible import anotar_embeddings
            modelo = getattr(self._interno, 'model', '') or getattr(self._interno, 'model_name', '') or ''
            anotar_embeddings(permiso_actual() or self._permiso, self._huella, str(modelo), origen,
                              sum(len(str(texto or '')) for texto in textos))
        except Exception:
            logger.exception('IA: no se pudo anotar el consumo de embeddings')

    def embed_documents(self, textos):
        exigir_indexacion(textos, self._permiso)
        from crm.ia_disponible import CARACTERES_POR_TOKEN, ajustar_reserva_de_embeddings
        try:
            vectores = self._interno.embed_documents(textos)
        except Exception:
            ajustar_reserva_de_embeddings(0)
            raise
        ajustar_reserva_de_embeddings(max(1, sum(len(str(texto or '')) for texto in textos) // CARACTERES_POR_TOKEN))
        self._anotar(textos, 'indexacion')
        return vectores

    def embed_query(self, texto):
        exigir_busqueda(texto, self._permiso)
        from crm.ia_disponible import CARACTERES_POR_TOKEN, TOKENS_POR_BUSQUEDA_ESTIMADOS, ajustar_reserva_de_busqueda
        try:
            vector = self._interno.embed_query(texto)
        except Exception:
            ajustar_reserva_de_busqueda(0)
            raise
        ajustar_reserva_de_busqueda(max(TOKENS_POR_BUSQUEDA_ESTIMADOS, len(str(texto or '')) // CARACTERES_POR_TOKEN))
        self._anotar([texto], 'busqueda')
        return vector

    def __getattr__(self, nombre):
        if nombre.startswith('__') or nombre in ('_interno', '_permiso', '_huella'):
            raise AttributeError(nombre)
        return getattr(self._interno, nombre)
