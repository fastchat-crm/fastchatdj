"""Estado compartido entre procesos (workers web, daphne y crons) guardado en Redis.

La caché por defecto del proyecto es LocMemCache: memoria de cada proceso. No
sirve para estado que un proceso escribe y otro lee (deduplicación de alertas,
pausas de campañas, inicio de caídas, latido de Node). Este módulo usa el mismo
Redis del channel layer (`CHANNEL_LAYERS['default']['CONFIG']['hosts']`, por
defecto 127.0.0.1:6379) vía redis-py, con prefijo `fastchatdj:estado:` y
valores JSON. Si Redis falla, avisa una vez en el log y cae a la caché de
Django para que nada se rompa (en ese caso el estado vuelve a ser por proceso).
Con `ESTADO_COMPARTIDO_SOLO_LOCAL = True` (los ajustes de pruebas) no se crea
ningún cliente de Redis: todo va directo a la caché local.

API: get(clave, default=None), set(clave, valor, ttl), add(clave, valor, ttl)
(SET NX EX atómico), delete(clave), delete_many(claves), incr(clave, ttl, cantidad=1) y un conjunto de textos
(SADD/SREM/SMEMBERS): sumar_a_conjunto(clave, miembro, ttl), quitar_de_conjunto(clave, miembro), miembros(clave).
`timeout=` se acepta como alias de `ttl`.
"""
import json
import logging

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

PREFIJO = 'fastchatdj:estado:'
TIMEOUT_SOCKET_SEG = 0.5

_cliente = None
_aviso_fallo = []


class SoloLocal(ConnectionError):
    """`ESTADO_COMPARTIDO_SOLO_LOCAL`: sin Redis, todo va a la caché local."""


def _conexion():
    global _cliente
    if getattr(settings, 'ESTADO_COMPARTIDO_SOLO_LOCAL', False):
        raise SoloLocal('estado_compartido en modo solo local')
    if _cliente is None:
        import redis

        opciones = {'socket_timeout': TIMEOUT_SOCKET_SEG, 'socket_connect_timeout': TIMEOUT_SOCKET_SEG}
        host, puerto = '127.0.0.1', 6379
        try:
            primero = settings.CHANNEL_LAYERS['default']['CONFIG']['hosts'][0]
        except Exception:
            primero = None
        if isinstance(primero, dict):
            primero = primero.get('address') or primero.get('host') or None
        if isinstance(primero, str) and primero.startswith(('redis://', 'rediss://', 'unix://')):
            _cliente = redis.Redis.from_url(primero, **opciones)
            return _cliente
        if isinstance(primero, (list, tuple)) and len(primero) >= 2:
            host, puerto = primero[0], int(primero[1])
        elif isinstance(primero, str) and primero:
            host = primero
        _cliente = redis.Redis(host=host, port=puerto, **opciones)
    return _cliente


def _fallo(ex):
    if isinstance(ex, SoloLocal):
        return
    if not _aviso_fallo:
        _aviso_fallo.append(True)
        logger.error('estado_compartido: Redis no disponible (%s); se usa la caché local del proceso.', ex)


def _segundos(ttl, timeout):
    valor = ttl if ttl is not None else timeout
    return max(1, int(valor or 1))


def get(clave, default=None):
    try:
        crudo = _conexion().get(PREFIJO + clave)
        return default if crudo is None else json.loads(crudo)
    except Exception as ex:
        _fallo(ex)
        valor = cache.get(PREFIJO + clave)
        return default if valor is None else valor


def set(clave, valor, ttl=None, timeout=None):
    segundos = _segundos(ttl, timeout)
    try:
        _conexion().set(PREFIJO + clave, json.dumps(valor), ex=segundos)
    except Exception as ex:
        _fallo(ex)
        cache.set(PREFIJO + clave, valor, timeout=segundos)


def add(clave, valor, ttl=None, timeout=None):
    """True si la clave no existía y quedó creada (SET NX EX, atómico entre procesos)."""
    segundos = _segundos(ttl, timeout)
    try:
        return bool(_conexion().set(PREFIJO + clave, json.dumps(valor), ex=segundos, nx=True))
    except Exception as ex:
        _fallo(ex)
        return bool(cache.add(PREFIJO + clave, valor, timeout=segundos))


def delete(clave):
    delete_many([clave])


def delete_many(claves):
    claves = [PREFIJO + c for c in claves]
    if not claves:
        return
    try:
        _conexion().delete(*claves)
    except Exception as ex:
        _fallo(ex)
        cache.delete_many(claves)


def incr(clave, ttl=None, timeout=None, cantidad=1):
    """Suma `cantidad` (1 por defecto; negativa para devolver) y devuelve el valor; el TTL se fija al crear la clave."""
    segundos = _segundos(ttl, timeout)
    try:
        conexion = _conexion()
        valor = int(conexion.incrby(PREFIJO + clave, cantidad))
        if conexion.ttl(PREFIJO + clave) < 0:
            conexion.expire(PREFIJO + clave, segundos)
        return valor
    except Exception as ex:
        _fallo(ex)
        cache.add(PREFIJO + clave, 0, timeout=segundos)
        try:
            return int(cache.incr(PREFIJO + clave, cantidad))
        except ValueError:
            cache.set(PREFIJO + clave, cantidad, timeout=segundos)
            return cantidad


def sumar_a_conjunto(clave, miembro, ttl=None, timeout=None):
    """Suma el texto `miembro` al conjunto `clave` (SADD) y renueva su vencimiento."""
    segundos = _segundos(ttl, timeout)
    try:
        conexion = _conexion()
        conexion.sadd(PREFIJO + clave, str(miembro))
        conexion.expire(PREFIJO + clave, segundos)
    except Exception as ex:
        _fallo(ex)
        actuales = cache.get(PREFIJO + clave) or []
        if str(miembro) not in actuales:
            actuales = list(actuales) + [str(miembro)]
        cache.set(PREFIJO + clave, actuales, timeout=segundos)


def quitar_de_conjunto(clave, miembro):
    """Quita `miembro` del conjunto `clave` (SREM)."""
    try:
        _conexion().srem(PREFIJO + clave, str(miembro))
    except Exception as ex:
        _fallo(ex)
        actuales = cache.get(PREFIJO + clave)
        if actuales and str(miembro) in actuales:
            cache.set(PREFIJO + clave, [m for m in actuales if m != str(miembro)])


def miembros(clave):
    """Los textos del conjunto `clave` (SMEMBERS), ordenados; [] si no existe."""
    try:
        crudos = _conexion().smembers(PREFIJO + clave) or ()
        return sorted(m.decode('utf-8') if isinstance(m, bytes) else str(m) for m in crudos)
    except Exception as ex:
        _fallo(ex)
        return sorted(cache.get(PREFIJO + clave) or [])
