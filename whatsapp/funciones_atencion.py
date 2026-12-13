"""Quién atiende cuando el asesor contesta fuera de la plataforma (lote QR-1 del Asistente, 11-dic-2026).

Con WhatsApp por QR (Baileys) lo normal es que el asesor conteste desde su celular; con WhatsApp Meta pasa lo mismo en
modo coexistencia (app de WhatsApp Business). Ese mensaje llega como saliente y antes solo se guardaba: el bot seguía
hablando encima del asesor. `pausar_por_respuesta_del_telefono` lo pausa igual que cuando el asesor contesta desde la
bandeja (`ai_activo=False`) y, si hay un menú del chat en curso, lo marca en manos de un humano (`en_handoff=True`)
para que al volver el bot el menú empiece de nuevo (`liberar_handoff`). Lo devuelven al bot lo de siempre: el botón Bot,
la reapertura de una «resuelta» o `horas_reactivar_bot` sin mensajes.

Solo se llama con un saliente que escribió una persona: en QR, el evento de Node con `origen='telefono'` (un Node sin
ese campo no pausa nada); en Meta, el eco `smb_message_echoes`, que solo trae lo enviado desde la app.
"""
from django.db import transaction

MOTIVO_TELEFONO = 'El asesor contestó desde el teléfono'
ORIGEN_TELEFONO = 'telefono'


def pausar_por_respuesta_del_telefono(conversacion, sesion, mensaje=None):
    """Pausa el bot de `conversacion` y deja la traza con el motivo. Devuelve True si estaba activo y se pausó (si ya
    estaba pausado no escribe nada ni repite la traza)."""
    from crm.funciones_asistente import es_sugerir
    from crm.models import EstadoFlujoChatbot
    from .models import ConversacionWhatsApp
    from .trazas import registrar
    if es_sugerir(sesion):
        # En «Sugerir» el asistente no le escribe al cliente: no hay nada que pausar y siguen los borradores.
        return False
    with transaction.atomic():
        pausada = ConversacionWhatsApp.objects.filter(pk=conversacion.pk, ai_activo=True).update(ai_activo=False)
        if pausada:
            EstadoFlujoChatbot.objects.filter(conversacion_id=conversacion.pk, en_handoff=False,
                                              finalizado=False).update(en_handoff=True)
    conversacion.ai_activo = False
    if pausada:
        registrar(etapa='motor_flujo_pausado', sesion=sesion, conversacion=conversacion, mensaje=mensaje,
                  numero=getattr(getattr(conversacion, 'contacto', None), 'from_number', None), nivel='info',
                  detalle={'accion': 'bot_pausado_por_telefono', 'motivo': MOTIVO_TELEFONO})
    return bool(pausada)


class EnvioEnBorrador:
    """Servicio de envío del modo «Sugerir» (lote 3 del Asistente): nada sale al cliente. Los textos, las fotos y el
    «escribiendo…» se descartan y el resto (transcribir un audio, por ejemplo) va al servicio real. Lo usa
    `procesar_mensaje` mientras el asistente prepara el borrador, igual con QR (Baileys) que con Meta."""

    def __init__(self, servicio):
        self._servicio = servicio

    def send_text_message(self, *args, **kwargs):
        return {'success': True, 'message_id': None, 'borrador': True}

    def send_media_message(self, *args, **kwargs):
        return {'success': True, 'message_id': None, 'borrador': True}

    def send_presence_update(self, *args, **kwargs):
        return None

    def quit_presence_update(self, *args, **kwargs):
        return None

    def __getattr__(self, nombre):
        return getattr(self._servicio, nombre)


# Borrador del asistente en modo «Sugerir»: se guarda sin migración como traza de la conversación
# (`borrador_sugerido`, con el texto). Vale el último mientras nadie del negocio haya escrito después (desde la bandeja,
# el teléfono o la app) y no se haya descartado (`borrador_descartado`).
ETAPA_BORRADOR = 'borrador_sugerido'
ETAPA_BORRADOR_DESCARTADO = 'borrador_descartado'
MAX_BORRADOR = 4000


def guardar_borrador_asistente(conversacion, sesion, texto, mensaje=None):
    """Deja la respuesta del asistente como borrador para el asesor. No envía nada."""
    from .trazas import registrar
    texto = (texto or '').strip()[:MAX_BORRADOR]
    if not texto:
        return False
    registrar(etapa=ETAPA_BORRADOR, sesion=sesion, conversacion=conversacion, mensaje=mensaje,
              numero=getattr(getattr(conversacion, 'contacto', None), 'from_number', None), nivel='success',
              detalle={'texto': texto})
    return True


def borrador_asistente(conversacion):
    """Texto del borrador vigente de la conversación, o ''."""
    import json
    from .models import MensajeWhatsApp, TrazaMensajeIA
    traza = (TrazaMensajeIA.objects.filter(conversacion=conversacion,
                                           etapa__in=(ETAPA_BORRADOR, ETAPA_BORRADOR_DESCARTADO))
             .order_by('-fecha', '-id').first())
    if traza is None or traza.etapa != ETAPA_BORRADOR:
        return ''
    cliente = getattr(conversacion.contacto, 'from_number', None)
    if MensajeWhatsApp.objects.filter(conversacion=conversacion, fecha__gt=traza.fecha).exclude(remitente=cliente).exists():
        return ''
    try:
        return (json.loads(traza.detalle or '{}') or {}).get('texto', '')
    except (ValueError, AttributeError):
        return ''


def descartar_borrador_asistente(conversacion):
    """El asesor descartó el borrador o lo reemplazó con su propio mensaje. Devuelve True si había uno."""
    from .trazas import registrar
    if not borrador_asistente(conversacion):
        return False
    registrar(etapa=ETAPA_BORRADOR_DESCARTADO, sesion=conversacion.contacto.sesion, conversacion=conversacion,
              numero=getattr(conversacion.contacto, 'from_number', None), nivel='info',
              detalle={'accion': 'borrador_descartado'})
    return True
