"""Guarda de la cuota diaria de YouTube Data API, compartida por todos los clientes de la plataforma.

La cuota es del proyecto de Google Cloud (una sola app para todos): 10.000 unidades al día para casi todo y
un cubo aparte de 100 llamadas a `videos.insert`; se reinicia a medianoche del Pacífico
(`.ai/docs/estudio_youtube_automatizacion.md` §5). El contador vive en Redis (`whatsapp/estado_compartido`)
para que lo vean todos los procesos, con una clave por cubo y día del Pacífico.

`reservar(operacion, cuenta)` suma el costo ANTES de llamar a YouTube y, si con eso se pasaría del tope de
seguridad (`PROPORCION_TOPE` del límite), lo devuelve y lanza `CuotaAgotada` sin llamar: así avisa antes de
pasarse. Además cada cuenta tiene un tope diario de subidas y de respuestas, para que una sola no agote la
cuota de todas. Si YouTube responde `quotaExceeded` o `uploadLimitExceeded`, `marcar_agotada` cierra el cubo
hasta el día siguiente. Los límites se ajustan con `settings.YOUTUBE_CUOTA_DIARIA`,
`YOUTUBE_SUBIDAS_DIARIAS`, `YOUTUBE_SUBIDAS_POR_CUENTA` y `YOUTUBE_RESPUESTAS_POR_CUENTA` (sin tocar código)
cuando Google amplíe la cuota.
"""
from datetime import datetime, timezone as tz

from django.conf import settings

from whatsapp import estado_compartido

GENERAL, SUBIDAS = 'general', 'subidas'
COSTOS = {
    'channels.list': (GENERAL, 1),
    'playlistItems.list': (GENERAL, 1),
    'videos.list': (GENERAL, 1),
    'commentThreads.list': (GENERAL, 1),
    'comments.insert': (GENERAL, 50),
    'videos.insert': (SUBIDAS, 1),
}
TOPES_POR_CUENTA = {'videos.insert': 'YOUTUBE_SUBIDAS_POR_CUENTA', 'comments.insert': 'YOUTUBE_RESPUESTAS_POR_CUENTA'}
DEFECTOS = {'YOUTUBE_CUOTA_DIARIA': 10000, 'YOUTUBE_SUBIDAS_DIARIAS': 100, 'YOUTUBE_SUBIDAS_POR_CUENTA': 10,
            'YOUTUBE_RESPUESTAS_POR_CUENTA': 40}
PROPORCION_TOPE = 0.95
PROPORCION_AVISO = 0.8
TTL_SEG = 2 * 24 * 3600
ZONA_PACIFICO = 'America/Los_Angeles'
MENSAJE_AGOTADA = ('La cuota diaria de YouTube que comparte la plataforma está por agotarse. Se renueva a la '
                   'medianoche del Pacífico; vuelve a intentarlo después.')
MENSAJE_TOPE_CUENTA = {
    'videos.insert': 'Esta cuenta ya usó sus subidas a YouTube de hoy. Vuelve a intentarlo mañana.',
    'comments.insert': 'Esta cuenta ya usó sus respuestas a comentarios de YouTube de hoy. Vuelve a intentarlo mañana.',
}


class CuotaAgotada(Exception):
    def __init__(self, mensaje):
        super().__init__(mensaje)
        self.mensaje = mensaje


def _ajuste(nombre):
    try:
        return max(0, int(getattr(settings, nombre, DEFECTOS[nombre])))
    except (TypeError, ValueError):
        return DEFECTOS[nombre]


def limite(cubo):
    return _ajuste('YOUTUBE_CUOTA_DIARIA') if cubo == GENERAL else _ajuste('YOUTUBE_SUBIDAS_DIARIAS')


def dia_pacifico(ahora=None):
    """Fecha (AAAA-MM-DD) del Pacífico: el día de cuota de Google."""
    from zoneinfo import ZoneInfo
    ahora = ahora or datetime.now(tz.utc)
    return ahora.astimezone(ZoneInfo(ZONA_PACIFICO)).date().isoformat()


def _clave(cubo, dia):
    return f'youtube:cuota:{cubo}:{dia}'


def _clave_cuenta(operacion, cuenta_id, dia):
    return f'youtube:cuota:cuenta:{cuenta_id}:{operacion}:{dia}'


def _clave_agotada(cubo, dia):
    return f'youtube:cuota:agotada:{cubo}:{dia}'


def reservar(operacion, cuenta_id=None):
    """Suma el costo de `operacion` antes de llamar. Lanza `CuotaAgotada` (y no suma nada) si se pasaría."""
    cubo, costo = COSTOS[operacion]
    dia = dia_pacifico()
    if estado_compartido.get(_clave_agotada(cubo, dia)):
        raise CuotaAgotada(MENSAJE_AGOTADA)
    tope = limite(cubo) * PROPORCION_TOPE
    total = estado_compartido.incr(_clave(cubo, dia), ttl=TTL_SEG, cantidad=costo)
    if total > tope:
        estado_compartido.incr(_clave(cubo, dia), ttl=TTL_SEG, cantidad=-costo)
        raise CuotaAgotada(MENSAJE_AGOTADA)
    ajuste = TOPES_POR_CUENTA.get(operacion)
    if ajuste and cuenta_id:
        usadas = estado_compartido.incr(_clave_cuenta(operacion, cuenta_id, dia), ttl=TTL_SEG)
        if usadas > _ajuste(ajuste):
            estado_compartido.incr(_clave_cuenta(operacion, cuenta_id, dia), ttl=TTL_SEG, cantidad=-1)
            estado_compartido.incr(_clave(cubo, dia), ttl=TTL_SEG, cantidad=-costo)
            raise CuotaAgotada(MENSAJE_TOPE_CUENTA[operacion])
    return total


def marcar_agotada(operacion):
    """YouTube respondió que se agotó la cuota: nadie vuelve a llamar con ese cubo hasta el día siguiente."""
    cubo = COSTOS[operacion][0]
    estado_compartido.set(_clave_agotada(cubo, dia_pacifico()), 1, TTL_SEG)


def uso(cubo=GENERAL):
    """{'usado', 'limite', 'porcentaje', 'nivel': 'ok' | 'aviso' | 'agotada'} del día del Pacífico."""
    dia = dia_pacifico()
    usado = int(estado_compartido.get(_clave(cubo, dia)) or 0)
    total = limite(cubo)
    porcentaje = round(100 * usado / total) if total else 100
    if estado_compartido.get(_clave_agotada(cubo, dia)) or usado >= total * PROPORCION_TOPE:
        nivel = 'agotada'
    elif usado >= total * PROPORCION_AVISO:
        nivel = 'aviso'
    else:
        nivel = 'ok'
    return {'usado': usado, 'limite': total, 'porcentaje': min(porcentaje, 100), 'nivel': nivel}
