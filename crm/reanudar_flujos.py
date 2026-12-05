"""Reanuda los flujos del chatbot tradicional que quedaron en una espera entre mensajes (`EstadoFlujoChatbot.reanudar_en`).

El motor nunca duerme dentro del webhook: programa el siguiente paso y termina el turno. Esta función lo retoma cuando
vence. La corre el servicio `reanudar_flujos` (bucle de 1 s, `cron_jobs/reanudar_flujos.py`) y, de respaldo, el mismo
script con `--una-vez` desde el cron de cada minuto. Cada espera la toma un solo proceso (`reclamar_espera`), así que el
servicio, el cron y el webhook (cuando el cliente escribe antes de que venza) no envían dos veces. Además se toma el
candado corto de la conversación (`candado_conversacion`) ANTES de reclamar: si el webhook la está procesando, la
espera queda intacta para la próxima vuelta.
"""
import logging

from django.db import close_old_connections
from django.utils import timezone

from .models import EstadoFlujoChatbot
from .motor_flujo_chatbot import candado_conversacion, reanudar_flujo_tradicional, reclamar_espera

logger = logging.getLogger(__name__)

LOTE = 50


def reanudar_vencidos(ahora=None, lote=LOTE) -> int:
    """Retoma hasta `lote` esperas vencidas. Devuelve cuántas reanudó."""
    ahora = ahora or timezone.now()
    ids = list(
        EstadoFlujoChatbot.objects.filter(status=True, reanudar_en__isnull=False, reanudar_en__lte=ahora)
        .order_by('reanudar_en').values_list('id', flat=True)[:lote]
    )
    hechas = 0
    for estado_id in ids:
        estado = EstadoFlujoChatbot.objects.filter(pk=estado_id).select_related(
            'conversacion__contacto__sesion', 'nodo_actual', 'departamento').first()
        if not estado:
            continue
        with candado_conversacion(estado.conversacion_id) as tomado:
            if not tomado or not reclamar_espera(estado):
                continue
            try:
                reanudar_flujo_tradicional(estado)
                hechas += 1
            except Exception:
                logger.exception('No se pudo reanudar el flujo del estado %s', estado_id)
    return hechas


def bucle(pausa=1.0, detener=lambda: False):
    import time
    while not detener():
        close_old_connections()
        try:
            hechas = reanudar_vencidos()
        except Exception:
            logger.exception('Falló una vuelta de reanudar_flujos')
            hechas = 0
        if not hechas:
            time.sleep(pausa)
