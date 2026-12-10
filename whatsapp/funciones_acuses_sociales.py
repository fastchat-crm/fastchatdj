"""Acuses de entrega y lectura de Instagram y Messenger sobre los mensajes salientes.

Meta los manda en `entry[].messaging[]` sin `message`:

- Messenger `message_deliveries`: `{"delivery": {"mids": [...], "watermark": <ms>}}`.
- Messenger `message_reads`: `{"read": {"watermark": <ms>}}`: el cliente leyó todo lo enviado hasta esa hora.
- Instagram `messaging_seen`: `{"read": {"mid": "..."}}`: el cliente vio ese mensaje y los anteriores.
  Instagram no manda acuse de entrega.

Los acuses solo avanzan el estado (enviado < entregado < leido); `fallido` y `pendiente` (envío incierto) no se tocan.
Al cambiar algo se avisa por `chat_<conversación>`, y `ChatConsumer` vuelve a pintar los mensajes con su icono.
"""
import logging
from datetime import datetime, timedelta, timezone as tz

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import MensajeWhatsApp

logger = logging.getLogger(__name__)

HOLGURA_MARCA = timedelta(seconds=3)
ANTES_DE_ENTREGADO = ('', 'enviado')
ANTES_DE_LEIDO = ('', 'enviado', 'entregado')


def es_acuse_social(m):
    """True si el item de `messaging` es un acuse (lectura o entrega) y no un mensaje."""
    return bool(isinstance(m, dict) and not m.get('message') and (m.get('read') or m.get('delivery')))


def _hora_de_marca(valor):
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return None
    if numero <= 0:
        return None
    if numero > 10 ** 11:
        numero = numero / 1000
    hora = datetime.fromtimestamp(numero, tz=tz.utc)
    return hora if settings.USE_TZ else timezone.make_naive(hora)


def _salientes_del_cliente(sesion, cliente_id):
    return MensajeWhatsApp.objects.filter(
        conversacion__contacto__sesion=sesion,
        conversacion__contacto__from_number=f'{cliente_id}@s.whatsapp.net',
        remitente=sesion.numero or '',
        status=True,
    )


def _avanzar(consulta, estados_previos, estado_nuevo):
    filas = list(consulta.filter(estado_envio__in=estados_previos).values_list('id', 'conversacion_id'))
    if not filas:
        return set()
    MensajeWhatsApp.objects.filter(id__in=[fila[0] for fila in filas]).update(estado_envio=estado_nuevo)
    return {fila[1] for fila in filas}


def _avisar_conversaciones(conversaciones, estado):
    def _enviar():
        capa = get_channel_layer()
        if not capa:
            return
        for conversacion_id in conversaciones:
            try:
                async_to_sync(capa.group_send)(f'chat_{conversacion_id}', {
                    'type': 'whatsapp_message',
                    'event': 'message_status',
                    'conversation_id': conversacion_id,
                    'estado_envio': estado,
                })
            except Exception:
                logger.exception('No se pudo avisar el acuse de la conversación %s', conversacion_id)

    transaction.on_commit(_enviar)


def aplicar_acuse_social(sesion, m, own_ids=None):
    """Aplica un acuse de Instagram o Messenger. Devuelve {'estado', 'conversaciones'} o None si no aplica."""
    if not es_acuse_social(m):
        return None
    cliente_id = str((m.get('sender') or {}).get('id') or '')
    if not cliente_id or (own_ids and cliente_id in own_ids):
        return None
    salientes = _salientes_del_cliente(sesion, cliente_id)
    lectura = m.get('read') if isinstance(m.get('read'), dict) else None
    entrega = m.get('delivery') if isinstance(m.get('delivery'), dict) else None

    if lectura is not None:
        estado, previos = 'leido', ANTES_DE_LEIDO
        limite = None
        mid = lectura.get('mid')
        if mid:
            leido = salientes.filter(mensaje_id_externo=mid).only('fecha').first()
            if leido:
                limite = leido.fecha
        if limite is None:
            marca = _hora_de_marca(lectura.get('watermark') or m.get('timestamp'))
            limite = marca + HOLGURA_MARCA if marca else None
        if limite is None:
            return None
        conversaciones = _avanzar(salientes.filter(fecha__lte=limite), previos, estado)
    elif entrega is not None:
        estado, previos = 'entregado', ANTES_DE_ENTREGADO
        conversaciones = set()
        mids = [str(x) for x in (entrega.get('mids') or []) if x]
        if mids:
            conversaciones |= _avanzar(salientes.filter(mensaje_id_externo__in=mids), previos, estado)
        marca = _hora_de_marca(entrega.get('watermark'))
        if marca:
            conversaciones |= _avanzar(salientes.filter(fecha__lte=marca + HOLGURA_MARCA), previos, estado)
    else:
        return None

    if conversaciones:
        _avisar_conversaciones(sorted(conversaciones), estado)
    return {'estado': estado, 'conversaciones': sorted(conversaciones)}
