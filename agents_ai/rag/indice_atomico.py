"""Guardado atómico y lectura consistente de índices FAISS.

`FAISS.save_local` escribe `index.faiss` y luego `index.pkl` dentro de la
carpeta viva: un lector que recarga en ese instante puede quedarse con el
`.faiss` nuevo y el `.pkl` viejo. Aquí cada guardado escribe una VERSIÓN
completa en una carpeta hermana oculta y la publica cambiando un enlace
simbólico con `os.replace` (atómico en POSIX):

    vectorstores/agente_5                    -> .agente_5.versiones/v_<ns>_<pid>_<hilo>
    vectorstores/.agente_5.versiones/v_...   (carpetas completas e inmutables)

Un directorio con contenido no se puede reemplazar de forma atómica
(`rename` falla con ENOTEMPTY), por eso se usa el enlace. Los lectores
resuelven el enlace una vez (`os.path.realpath`) y cargan los dos archivos de
la misma versión, que nunca se modifica. Las versiones viejas se borran
después de un periodo de gracia para no romper una lectura en curso.

La primera vez que se guarda sobre una carpeta real (índices anteriores a
este cambio), la carpeta pasa a ser una versión más y en su lugar queda el
enlace. Entre los dos pasos la ruta no existe durante microsegundos; el
lector lo detecta al comparar la identidad antes y después de cargar y
reintenta.

Cada versión lleva `manifiesto.json` (dimensión de los vectores, proveedor y
key de embeddings con que se armó). `AgenteConsultor` lo lee para consultar
con los mismos embeddings.
"""
import fcntl
import json
import logging
import os
import shutil
import threading
import time
from contextlib import contextmanager

logger = logging.getLogger(__name__)

SUFIJO_VERSIONES = '.versiones'
MANIFIESTO = 'manifiesto.json'
CANDADO = '.candado'  # archivo de candado (flock) dentro de .versiones; no es una versión
_VERSIONES_A_CONSERVAR = 2   # además de la publicada, siempre
_GRACIA_SEG = 60             # una versión más nueva que esto se conserva (lectura en curso)...
_TOPE_VERSIONES = 5          # ...pero nunca más de este total además de la publicada: la memoria
                             # escribe en cada mensaje y sin tope apilaba copias completas en disco
_GRACIA_TMP_SEG = 600        # una escritura en curso (.tmp) solo se borra si quedó abandonada
_REINTENTOS_LECTURA = 5


def carpeta_versiones(ruta: str) -> str:
    """Carpeta hermana oculta donde viven las versiones del índice `ruta`."""
    padre, nombre = os.path.split(os.path.abspath(ruta).rstrip(os.sep))
    return os.path.join(padre, f'.{nombre}{SUFIJO_VERSIONES}')


def _sello() -> str:
    return f'{time.time_ns()}_{os.getpid()}_{threading.get_ident()}'


def identidad_indice(ruta: str):
    """(carpeta real, mtime de index.faiss, mtime de index.pkl) o None si no hay índice completo.

    Si la ruta es un enlace y su versión desapareció entre resolverlo y leerla
    (la borró el tope de versiones tras publicar otra), vuelve a resolverlo.
    """
    for _ in range(_REINTENTOS_LECTURA):
        real = os.path.realpath(ruta)
        try:
            return (
                real,
                os.path.getmtime(os.path.join(real, 'index.faiss')),
                os.path.getmtime(os.path.join(real, 'index.pkl')),
            )
        except OSError:
            if not (os.path.islink(ruta) and os.path.realpath(ruta) != real):
                return None
    return None


def cargar_faiss(ruta: str, embeddings):
    """Carga el índice de una sola versión. Devuelve (vectorstore, identidad) o (None, None).

    Carga desde la carpeta real ya resuelta y comprueba que la identidad no
    cambió durante la carga; si cambió (migración de una carpeta vieja o un
    escritor sin este módulo), reintenta.
    """
    from langchain_community.vectorstores import FAISS

    vs = ident = None
    for intento in range(_REINTENTOS_LECTURA):
        ident = identidad_indice(ruta)
        if ident is None:
            return None, None
        try:
            vs = FAISS.load_local(ident[0], embeddings, allow_dangerous_deserialization=True)
        except Exception:
            # Si mientras se leía se publicó otra versión, la leída pudo borrarse a medias (tope de versiones;
            # faiss avisa con RuntimeError y pickle con FileNotFoundError): se lee la publicada ahora. Si la
            # publicada sigue siendo la misma, el error es real y se propaga.
            if identidad_indice(ruta) == ident or intento == _REINTENTOS_LECTURA - 1:
                raise
            continue
        if identidad_indice(ruta) == ident:
            return vs, ident
    logger.warning('El índice %s cambió durante %d lecturas seguidas; se usa la última carga.',
                   ruta, _REINTENTOS_LECTURA)
    return vs, ident


def leer_manifiesto(ruta: str) -> dict:
    """Manifiesto de la versión publicada ({'dimension', 'proveedor', 'apikey_id'...}) o {} si no hay."""
    try:
        with open(os.path.join(os.path.realpath(ruta), MANIFIESTO), encoding='utf-8') as archivo:
            datos = json.load(archivo)
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def guardar_faiss_atomico(vs, ruta: str, manifiesto: dict = None) -> str:
    """Guarda `vs` como versión nueva de `ruta` y la publica de forma atómica.

    Junto al índice queda `manifiesto.json` con la dimensión de los vectores y
    lo que pase el que guarda (proveedor y key de embeddings), para que quien
    consulta use los mismos embeddings con que se armó.
    """
    ruta = os.path.abspath(ruta).rstrip(os.sep)
    padre = os.path.dirname(ruta)
    versiones = carpeta_versiones(ruta)
    os.makedirs(versiones, exist_ok=True)

    sello = _sello()
    version = os.path.join(versiones, f'v_{sello}')
    temporal = version + '.tmp'
    vs.save_local(temporal)
    datos = dict(manifiesto or {})
    datos['dimension'] = int(getattr(getattr(vs, 'index', None), 'd', 0) or 0)
    with open(os.path.join(temporal, MANIFIESTO), 'w', encoding='utf-8') as archivo:
        json.dump(datos, archivo)
    _publicar_version(ruta, temporal)
    return ruta


def _publicar_version(ruta: str, temporal: str) -> None:
    """Convierte la escritura `temporal` (.tmp) en versión, la publica y limpia, todo con el candado tomado.

    En exclusión mutua entre procesos: sin esto un escritor lento podía publicar
    una versión que otro escritor, en su limpieza, ya consideraba vieja y
    borraba, dejando el enlace roto. Como la versión nace y se publica dentro
    de la misma sección, nunca existe una versión sin publicar que la limpieza
    pueda tomar por vieja; la escritura en curso es un .tmp con su propia gracia.
    """
    versiones = os.path.dirname(temporal)
    version = temporal[:-len('.tmp')]
    sello = os.path.basename(version)[len('v_'):]
    with _candado_versiones(versiones):
        os.rename(temporal, version)
        _publicar(ruta, os.path.dirname(ruta), version, sello)
        _limpiar_versiones(versiones, version, ruta)


@contextmanager
def _candado_versiones(versiones: str):
    """flock exclusivo sobre `.versiones/.candado` (entre procesos y entre hilos, cada uno con su descriptor)."""
    descriptor = os.open(os.path.join(versiones, CANDADO), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


def _publicar(ruta: str, padre: str, version: str, sello: str) -> None:
    enlace_temporal = f'{ruta}.enlace_{sello}'
    os.symlink(os.path.relpath(version, padre), enlace_temporal)
    try:
        for _ in range(3):
            if os.path.isdir(ruta) and not os.path.islink(ruta):
                # Migración única: la carpeta real (índice anterior a este cambio) pasa a ser una versión.
                try:
                    os.rename(ruta, os.path.join(os.path.dirname(version), f'v_{sello}_migrada'))
                except FileNotFoundError:
                    pass
            try:
                os.replace(enlace_temporal, ruta)
                return
            except IsADirectoryError:
                continue
        raise OSError(f'No se pudo publicar la versión nueva del índice {ruta}')
    finally:
        if os.path.lexists(enlace_temporal):
            os.unlink(enlace_temporal)


def _limpiar_versiones(versiones: str, actual: str, ruta_indice: str = None) -> None:
    """Borra versiones viejas.

    Además de la publicada conserva siempre las `_VERSIONES_A_CONSERVAR` más
    recientes (por fecha de escritura) y las que tienen menos de `_GRACIA_SEG`,
    con un tope duro de `_TOPE_VERSIONES` en total. Nunca borra la versión a la
    que apunta el enlace `ruta_indice`, leída justo antes de cada borrado. Un
    lector que pierda su versión por el tope reintenta con la publicada
    (`cargar_faiss`). Las escrituras en curso (.tmp) solo se borran si quedaron
    abandonadas (`_GRACIA_TMP_SEG`). Se llama con `_candado_versiones` tomado.
    """
    try:
        entradas = []
        for nombre in os.listdir(versiones):
            if not nombre.startswith('v_'):
                continue  # el archivo de candado u otros
            ruta = os.path.join(versiones, nombre)
            try:
                entradas.append((os.path.getmtime(ruta), nombre, ruta))
            except OSError:
                continue
    except OSError:
        return
    entradas.sort(reverse=True)
    ahora = time.time()
    conservadas = 0

    def _borrar(ruta):
        if ruta_indice and os.path.realpath(ruta_indice) == os.path.realpath(ruta):
            return  # es la publicada: nunca se borra
        shutil.rmtree(ruta, ignore_errors=True)

    for mtime, nombre, ruta in entradas:
        if ruta == actual or (ruta_indice and os.path.realpath(ruta_indice) == os.path.realpath(ruta)):
            continue
        if nombre.endswith('.tmp'):
            if ahora - mtime >= _GRACIA_TMP_SEG:
                _borrar(ruta)  # escritura abandonada (proceso caído)
            continue
        reciente = ahora - mtime < _GRACIA_SEG
        if conservadas < _VERSIONES_A_CONSERVAR or (reciente and conservadas < _TOPE_VERSIONES):
            conservadas += 1
            continue
        _borrar(ruta)
