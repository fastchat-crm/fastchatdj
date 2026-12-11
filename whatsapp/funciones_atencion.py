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
    from crm.models import EstadoFlujoChatbot
    from .models import ConversacionWhatsApp
    from .trazas import registrar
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
