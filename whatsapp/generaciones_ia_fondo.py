"""Generaciones de «Generar con IA» que terminan en segundo plano (pedido del dueño 2026-12-10: «si recargo o me voy, el
video se pierde y nadie me avisa»). Lo llama `cron_jobs/sondear_generaciones_ia.py` cada minuto; sin Celery.

`sondear_pendientes` recorre el índice de tareas de video con IA en curso (`cambio_video_ia.LLAVE_PENDIENTES`, un
conjunto en el estado compartido que llenan `cambio_video_ia.registrar` y vacía `cambio_video_ia._cerrar`) y avanza
cada una con `cambio_video_ia.avanzar`, lo mismo que hace la pregunta del navegador. Quien llega primero la cierra: el
consumo se registra una vez, el MP4 se descarga a disco y el clip queda en el borrador de la tarea
(`funciones_borradores_ia.unir_video`). Si fue este cron quien la cerró y la pantalla no está preguntando por ella
(`cambio_video_ia.mirando`), avisa a la persona con una `seguridad.Notificacion` (la campana) y un push: «Tu video está
listo» o «No se pudo generar tu video» con el motivo, y el enlace al borrador. La espera máxima (20 min) cierra la tarea
con error y también avisa. La música con IA se crea en la misma petición (no hay tarea que esperar).
Ver .ai/docs/planificador_contenido.md § Generaciones en segundo plano.
"""
import logging

from django.utils.html import escape

from . import cambio_video_ia, consumos_crear_ia, estado_compartido

logger = logging.getLogger(__name__)

TITULO_LISTO = 'Tu video está listo'
TITULO_ERROR = 'No se pudo generar tu video'
CUERPO_LISTO = 'Tu video con IA terminó de generarse. Ábrelo en Generar con IA para revisarlo y usarlo.'
TIPO_LISTO, TIPO_ERROR = 3, 4
PRIORIDAD = 2


def url_de(cambio):
    """Dónde se ve el resultado: el borrador, la pieza reabierta o la pantalla."""
    from .funciones_crear_ia import URL_CREAR
    if cambio.get('borrador'):
        return f'{URL_CREAR}?borrador={int(cambio["borrador"])}'
    if cambio.get('pieza'):
        return f'{URL_CREAR}?pieza={int(cambio["pieza"])}'
    return URL_CREAR


def avisar(usuario, cambio):
    """Notificación de la campana y push con el resultado de la tarea. Nunca lanza."""
    from seguridad.models import Notificacion
    listo = cambio.get('estado') == cambio_video_ia.LISTO
    titulo = TITULO_LISTO if listo else TITULO_ERROR
    cuerpo = CUERPO_LISTO if listo else (cambio.get('motivo') or cambio_video_ia.TEXTO_FALLO)
    url = url_de(cambio)
    try:
        Notificacion.objects.create(destinatario=usuario, titulo=titulo, cuerpo=escape(cuerpo), url=url,
                                    tipo=TIPO_LISTO if listo else TIPO_ERROR, prioridad=PRIORIDAD)
    except Exception:
        logger.exception('Generar con IA: no se pudo crear el aviso del video %s', cambio.get('id'))
        return False
    try:
        from core.notificacion_config import enviar_not_push
        enviar_not_push(usuario, titulo, cuerpo, url)
    except Exception:
        logger.warning('Generar con IA: no se pudo mandar el push del video %s', cambio.get('id'))
    return True


def _usuario(usuario_id):
    from autenticacion.models import Usuario
    if not str(usuario_id).isdigit():
        return None
    return Usuario.objects.filter(pk=int(usuario_id), is_active=True).first()


def sondear_pendientes(ahora=None, **opciones):
    """Una corrida sobre las tareas en curso. Devuelve {listos, errores, en_curso, avisos}."""
    resumen = {'listos': 0, 'errores': 0, 'en_curso': 0, 'avisos': 0}
    for miembro in estado_compartido.miembros(cambio_video_ia.LLAVE_PENDIENTES):
        usuario_id, _sep, id_cambio = miembro.partition(':')
        usuario = _usuario(usuario_id)
        if usuario is None or not id_cambio.isalnum() or len(id_cambio) > 32:
            estado_compartido.quitar_de_conjunto(cambio_video_ia.LLAVE_PENDIENTES, miembro)
            continue
        ficha = consumos_crear_ia.empezar()
        try:
            cambio, cerrada = cambio_video_ia.avanzar(usuario, id_cambio, ahora=ahora, **opciones)
        except Exception as ex:
            logger.error('Generar con IA: la tarea de video %s falló al revisarla (%s)', id_cambio, type(ex).__name__)
            continue
        finally:
            consumos_crear_ia.terminar(ficha)
        if cambio is None or cambio.get('estado') != cambio_video_ia.GENERANDO:
            estado_compartido.quitar_de_conjunto(cambio_video_ia.LLAVE_PENDIENTES, miembro)
        if cambio is None or not cerrada:
            if cambio is not None and cambio.get('estado') == cambio_video_ia.GENERANDO:
                resumen['en_curso'] += 1
            continue
        resumen['listos' if cambio['estado'] == cambio_video_ia.LISTO else 'errores'] += 1
        if not cambio_video_ia.mirando(usuario, id_cambio) and avisar(usuario, cambio):
            resumen['avisos'] += 1
    return resumen
