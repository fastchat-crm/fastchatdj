import json
from pathlib import Path
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.conf import settings
from django.template import Context, Template
from django.template.loader import render_to_string
from .models import ConversacionWhatsApp, MensajeWhatsApp, SesionWhatsApp
from .permisos_sesion import marcar_perfil_de_sesion, puede_ver_conversacion, rol_en_sesion
from .services import WhatsAppService, get_whatsapp_service


def _render_partial_fresh(template_relpath, context):
    template_path = Path(settings.BASE_DIR) / template_relpath
    template_src = template_path.read_text(encoding='utf-8')
    return Template(template_src).render(Context(context))


class ChatConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.conversacion_id = self.scope['url_route']['kwargs']['conversacion_id']
        self.user = self.scope.get('user')
        self.room_group_name = f'chat_{self.conversacion_id}'

        # Autorización: solo usuarios que pueden ver la conversación se unen al
        # grupo. Sin esto, un anónimo/otro tenant recibía la presencia y los
        # nombres de los agentes de una conversación ajena.
        if not await self._puede_ver_conversacion():
            await self.close()
            return

        # Unirse al grupo de la conversación
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)

        await self.accept()

    @database_sync_to_async
    def _puede_ver_conversacion(self):
        u = self.user
        if not u or not getattr(u, 'id', None):
            return False
        marcar_perfil_de_sesion(u, self.scope.get('session'))
        conv = ConversacionWhatsApp.objects.filter(
            id=self.conversacion_id
        ).select_related('contacto__sesion').first()
        if not conv:
            return False
        return puede_ver_conversacion(u, conv)

    async def disconnect(self, close_code):
        # Abandonar el grupo de la conversación
        await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    # Recibir mensaje del grupo de la conversación
    async def whatsapp_message(self, event):
        html = await self.get_messages_html(self.conversacion_id)

        # Enviar mensajes al WebSocket
        await self.send(text_data=json.dumps({
            'type': 'messages_update',
            'html': html
        }))

    async def receive(self, text_data=None, bytes_data=None):
        text_data_json = json.loads(text_data)
        message_type = text_data_json.get('event')
        if message_type == 'sendPresenceUpdate':
            await self.send_presence_update(self.conversacion_id)
        elif message_type == 'quitPresenceUpdate':
            await self.quit_presence_update(self.conversacion_id)
        elif message_type == 'agenteEscribiendo':
            await self.broadcast_presencia(True)
        elif message_type == 'agenteDejoEscribir':
            await self.broadcast_presencia(False)

    async def broadcast_presencia(self, activo):
        """Avisa a los OTROS agentes en esta conversación que alguien está
        respondiendo (detección de colisión). Efímero: no toca BD."""
        u = self.user
        if not u or not getattr(u, 'id', None):
            return
        nombre = ((getattr(u, 'first_name', '') or '') + ' ' + (getattr(u, 'last_name', '') or '')).strip()
        nombre = nombre or getattr(u, 'username', 'Agente')
        await self.channel_layer.group_send(self.room_group_name, {
            'type': 'presencia_agente',
            'usuario_id': u.id,
            'nombre': nombre,
            'activo': bool(activo),
        })

    async def presencia_agente(self, event):
        # No mostrarse a uno mismo: solo se notifica a los demás agentes.
        if event.get('usuario_id') == getattr(self.user, 'id', None):
            return
        await self.send(text_data=json.dumps({
            'type': 'presencia_agente',
            'usuario_id': event.get('usuario_id'),
            'nombre': event.get('nombre'),
            'activo': event.get('activo'),
        }))


    @database_sync_to_async
    def send_presence_update(self, conversacion_id):
        conversacion = ConversacionWhatsApp.objects.filter(
            id=conversacion_id
        ).select_related('contacto__sesion').first()
        if not conversacion or not puede_ver_conversacion(self.user, conversacion):
            return
        whatsapp_service = get_whatsapp_service(conversacion.sesion)
        whatsapp_service.send_presence_update(conversacion.sesion.session_id, conversacion.from_number)

    @database_sync_to_async
    def quit_presence_update(self, conversacion_id):
        conversacion = ConversacionWhatsApp.objects.filter(
            id=conversacion_id
        ).select_related('contacto__sesion').first()
        if not conversacion or not puede_ver_conversacion(self.user, conversacion):
            return
        whatsapp_service = get_whatsapp_service(conversacion.sesion)
        whatsapp_service.quit_presence_update(conversacion.sesion.session_id, conversacion.from_number)

    @database_sync_to_async
    def get_messages_html(self, conversacion_id):
        try:
            conversacion = ConversacionWhatsApp.objects.filter(
                id=conversacion_id
            ).select_related('contacto__sesion').first()
            if not conversacion or not puede_ver_conversacion(self.user, conversacion):
                return ""
            mensajes = MensajeWhatsApp.objects.filter(
                conversacion=conversacion
            ).select_related('interaccion_historia').order_by('fecha')

            return _render_partial_fresh(
                'whatsapp/templates/whatsapp/conversaciones/mensajes_partial.html',
                {'mensajes': mensajes, 'conversacion': conversacion},
            )
        except ConversacionWhatsApp.DoesNotExist:
            return ""


class SessionConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.session_id = self.scope['url_route']['kwargs']['session_id']
        self.room_group_name = f'whatsapp_session_{self.session_id}'
        self.user = self.scope.get('user')

        # Autorización: este canal difunde el QR de vinculación de Baileys. Sin
        # validar propiedad de la sesión, un anónimo/otro tenant podía escuchar
        # el QR y secuestrar el número. Solo dueño/participante/superuser entran.
        if not await self._puede_ver_sesion():
            await self.close()
            return

        # Unirse al grupo de la conversación
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        await self.accept()

    @database_sync_to_async
    def _puede_ver_sesion(self):
        u = self.user
        if not u or not getattr(u, 'id', None):
            return False
        marcar_perfil_de_sesion(u, self.scope.get('session'))
        sesion = SesionWhatsApp.objects.filter(id=self.session_id).first()
        if not sesion:
            return False
        return rol_en_sesion(u, sesion) is not None

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )

    async def receive(self, text_data=None, bytes_data=None):
        text_data_json = json.loads(text_data)
        message_type = text_data_json.get('event')

        if message_type == 'update_session':
            await self.send(text_data=json.dumps({}))
        elif message_type == 'qr_code':
            await self.send(text_data=json.dumps({
                'type': 'qr_code', "qr_code": text_data_json["qr_code"]
            }))
        elif message_type == 'error':
            await self.send(text_data=json.dumps({
                'type': 'error', "msgerror": text_data_json["msgerror"]
            }))

    async def whatsapp_event(self, event):
        message = event

        # Enviar mensaje al WebSocket
        await self.send(text_data=json.dumps(message))


class SessionRoomConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.session_id = self.scope['url_route']['kwargs']['session_id']
        self.room_group_name = f'whatsapp_sessionroom_{self.session_id}'
        self.user = self.scope.get('user')

        # Autorización: solo quien puede ver la sesión se une a su sala de
        # notificaciones (evita fuga de previews/nombres entre tenants).
        if not await self._puede_ver_sesion():
            await self.close()
            return

        # Unirse al grupo de la conversación
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        await self.accept()

    @database_sync_to_async
    def _puede_ver_sesion(self):
        u = self.user
        if not u or not getattr(u, 'id', None):
            return False
        marcar_perfil_de_sesion(u, self.scope.get('session'))
        sesion = SesionWhatsApp.objects.filter(id=self.session_id).first()
        if not sesion:
            return False
        return rol_en_sesion(u, sesion) is not None

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )

    @database_sync_to_async
    def get_conversacion_data(self, conversacion_id):
        try:
            conversacion = ConversacionWhatsApp.objects.filter(
                id=conversacion_id
            ).select_related('contacto', 'contacto__sesion').first()
            if not conversacion:
                return {'html': '', 'nombre': '', 'preview': ''}
            # Respeta el filtro por rol: un asesor solo ve conversaciones
            # asignadas a él o sin asignar (puede_ver_conversacion), no las de
            # otros asesores de la misma sesión.
            if not puede_ver_conversacion(self.user, conversacion):
                return {'html': '', 'nombre': '', 'preview': ''}
            from datetime import timedelta as _td
            from django.utils import timezone as _tz
            conversacion.vence_meta_en = None
            conversacion.vence_meta_expirada = False
            if getattr(conversacion, 'atendida_por_meta', False):
                ultimo_ent = (
                    conversacion.mensajes
                    .exclude(remitente=conversacion.sesion.numero)
                    .order_by('-fecha')
                    .values_list('fecha', flat=True)
                    .first()
                )
                if ultimo_ent:
                    conversacion.vence_meta_en = ultimo_ent + _td(hours=24)
                    conversacion.vence_meta_expirada = conversacion.vence_meta_en <= _tz.now()
            html = _render_partial_fresh(
                'whatsapp/templates/whatsapp/conversaciones/conversacion_item.html',
                {
                    'conversacion': conversacion,
                    'show_date': bool(conversacion.fecha_fin_conversacion),
                },
            )
            nombre = (
                conversacion.contacto.contacto_nombre
                or conversacion.contacto.from_number
                or 'Contacto'
            )
            # Preview del último mensaje entrante (para notif nativa).
            # Solo lo necesitamos para mostrar en el body de la Notification,
            # así que truncamos ya acá para no mandar payload grande por WS.
            ultimo = (
                conversacion.mensajes
                .exclude(remitente=conversacion.sesion.numero)
                .order_by('-fecha')
                .values_list('mensaje', flat=True)
                .first()
            )
            preview = (ultimo or '')[:140]
            return {'html': html, 'nombre': nombre, 'preview': preview}
        except Exception:
            return {'html': '', 'nombre': '', 'preview': ''}

    async def whatsapp_event(self, event):
        conversacion_id = event['conversation_id']
        from_me = event.get('from_me', False)

        data = await self.get_conversacion_data(conversacion_id)

        await self.send(text_data=json.dumps({
            'type': 'messages_update',
            'html': data['html'],
            'conversacion_id': conversacion_id,
            'from_me': from_me,
            'contacto_nombre': data['nombre'],
            'preview': data['preview'],
        }))