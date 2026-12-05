# whatsapp/services.py
import requests
import json
from urllib.parse import quote
import base64
import os

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from whatsapp.transcribe_whatsapp_audio import convert_audio, transcribe_audio, extract_voiced_audio
from django.conf import settings

from core.decoradores import sync_to_async_function
from core.funciones_adicionales import get_image_as_base64
from . import estado_compartido
from .models import SesionWhatsApp, WhatsAppWebhook, Contacto, MensajeWhatsApp
from .servicio_canal_base import ServicioCanalBase


def clave_transcripcion(mensaje_id):
    """Candado anti doble clic de "Transcribir" (estado_compartido, 5 min). Lo toma la
    vista de conversaciones y lo suelta transcribe_audio si la transcripción falla."""
    return f'transcribiendo_{mensaje_id}'


class WhatsAppService(ServicioCanalBase):
    ENTREGA_NO_CONFIRMADA = (
        'Entrega no confirmada: el servicio de WhatsApp no respondió a tiempo y el mensaje pudo '
        'haber salido. No se reenvía automáticamente.'
    )

    def __init__(self):
        self.base_url = settings.WHATSAPP_API_URL
        self.headers = {
            'Content-Type': 'application/json',
            'X-API-Key': settings.NODE_SECRET_KEY
        }

    @staticmethod
    def _error_del_gateway(response, prefijo):
        """Convierte una respuesta de error del gateway Node en un dict legible.

        El gateway responde `{"error": "...", "codigo": "...", "bloqueadoPorAntiban": bool}`
        con mensajes ya redactados en español. Volcar `response.text` crudo dejaba
        al usuario leyendo el JSON entero — incluido el caso más frecuente, que es
        el anti-baneo rechazando un envío con una explicación perfectamente clara.

        `codigo` distingue el motivo (número inexistente, cuota diaria, sesión
        bloqueada…) para que la UI pueda reaccionar distinto según el caso.
        """
        detalle, codigo, antiban = '', None, False
        try:
            cuerpo = response.json()
            if isinstance(cuerpo, dict):
                detalle = (cuerpo.get('error') or cuerpo.get('message') or '').strip()
                codigo = cuerpo.get('codigo')
                antiban = bool(cuerpo.get('bloqueadoPorAntiban'))
        except ValueError:
            pass

        if not detalle:
            detalle = (response.text or '').strip()[:300] or f'HTTP {response.status_code}'
            return {'success': False, 'error': f'{prefijo}: {detalle}'}

        # Con un motivo concreto del gateway se muestra tal cual: agregarle
        # "Error al enviar mensaje: 400 - " adelante solo agrega ruido.
        return {
            'success': False,
            'error': detalle,
            'codigo': codigo,
            'bloqueado_por_antiban': antiban,
        }

    def create_session(self, session, webhook_url, relink=False):
        """
        Crea una nueva sesión de WhatsApp en el servidor Node.js

        Args:
            session: Objeto SesionWhatsApp
            relink: True solo cuando una persona pulsa Reconectar/Escanear QR
                sobre una sesión existente. Se conserva el mismo session_id para
                que Node no reinicie el calentamiento anti-ban; el cron de
                reconexión nunca lo manda.

        Returns:
            dict: Respuesta del servidor
        """

        # Crear los webhooks para todos los tipos de eventos
        webhooks = [
            {'url': webhook_url, 'type': 'qr_code'},
            {'url': webhook_url, 'type': 'ready'},
            {'url': webhook_url, 'type': 'authenticated'},
            {'url': webhook_url, 'type': 'auth_failure'},
            {'url': webhook_url, 'type': 'disconnected'},
            {'url': webhook_url, 'type': 'message'},
            {'url': webhook_url, 'type': 'message_sent'},
            {'url': webhook_url, 'type': 'profile_update'},
            {'url': webhook_url, 'type': 'contact_update'},
            {'url': webhook_url, 'type': 'message_deleted'},
            {'url': webhook_url, 'type': 'message_edited'},
            {'url': webhook_url, 'type': 'contacts_list'},
            {'url': webhook_url, 'type': 'banned'},
            {'url': webhook_url, 'type': 'envio_bloqueado'},
            {'url': webhook_url, 'type': 'rate_limited'},
            {'url': webhook_url, 'type': 'restringido'},
            {'url': webhook_url, 'type': 'qr_expired'},
            {'url': webhook_url, 'type': 'message_status'},
        ]

        # Datos para la solicitud
        data = {
            'sessionId': session.session_id,
            'webhooks': webhooks
        }
        if relink:
            data['relink'] = True

        try:
            response = requests.post(
                f"{self.base_url}/session",
                headers=self.headers,
                json=data,
                timeout=30,
            )

            if response.status_code == 201:
                result = response.json()

                # Actualizar la sesión con el código QR si está disponible
                if 'qrCode' in result:
                    from .models import ConfigBaileys
                    cb, _ = ConfigBaileys.objects.get_or_create(sesion=session)
                    cb.qr_code = result['qrCode']
                    cb.save(update_fields=['qr_code'])

                # Guardar los webhooks en la base de datos
                for webhook_data in webhooks:
                    WhatsAppWebhook.objects.get_or_create(
                        session=session,
                        url=webhook_data['url'],
                        type=webhook_data['type']
                    )

                return {
                    'success': True,
                    'qr_code': result.get('qrCode')
                }
            # Node responde 400 {"error", "codigo"}; con codigo='baneado' (sesión
            # baneada sin relink) el texto de Node se muestra tal cual al usuario.
            return self._error_del_gateway(response, f'Error al crear sesión: {response.status_code}')
        except Exception as e:
            error_msg = f"Error de conexión: {str(e)}"
            return {
                'success': False,
                'error': error_msg
            }

    def get_user_image(self, session_id, to):
        data = {
            'sessionId': session_id,
            'to': to
        }

        try:
            # Node lee ?sessionId&to (req.query): antes iba como cuerpo JSON de un GET.
            response = requests.get(
                f"{self.base_url}/getUserImage",
                headers=self.headers,
                params=data,
                timeout=15,
            )

            if response.status_code == 200:
                return response.json().get('userImage') or ''
            else:
                return ''
        except Exception as e:
            return ''

    def antiban_estado(self, session_id):
        """Cuota del día, calentamiento y consumo de una sesión Baileys (GET /antiban/<id>).

        Solo aplica al gateway no oficial: las sesiones Meta no pasan por el
        anti-ban. Devuelve `{'success': True, 'antiban': {...}}` o
        `{'success': False, 'error': ...}` — nunca lanza, porque se llama al
        pintar el tablero y un gateway caído no puede tumbar la pantalla.

        `antiban` trae diasVinculada, enCalentamiento, cuotaDiaria, enviadosHoy,
        restantesHoy, cuotaContactosFrios, contactosFrios,
        contactosFriosRestantes, bloqueo (None o {codigo, mensaje, hasta}) y
        reinicioCuota. Se acepta el resumen suelto o envuelto en `antiban`/`resumen`.
        """
        try:
            response = requests.get(
                f"{self.base_url}/antiban/{quote(str(session_id), safe='')}",
                headers=self.headers,
                timeout=15,
            )
            if response.status_code == 200:
                cuerpo = response.json()
                if not isinstance(cuerpo, dict):
                    cuerpo = {}
                resumen = cuerpo.get('antiban') or cuerpo.get('resumen') or cuerpo
                return {'success': True, 'antiban': resumen if isinstance(resumen, dict) else {}}
            return self._error_del_gateway(response, 'No se pudo leer el estado anti-baneo')
        except Exception as e:
            return {'success': False, 'error': f'No se pudo contactar al servicio: {e}'}

    get_antiban_estado = antiban_estado

    def verificar_numero(self, session_id, numero):
        """¿El número tiene cuenta de WhatsApp?

        Devuelve `existe`: True / False / None. **None significa indeterminado**
        (WhatsApp no respondió la consulta), no "no existe" — tratarlo como
        inexistente descartaría contactos buenos por un timeout.
        """
        try:
            response = requests.get(
                f"{self.base_url}/antiban/{session_id}/verificar",
                headers=self.headers,
                params={'numero': numero},
                timeout=15,
            )
            if response.status_code == 200:
                cuerpo = response.json()
                return {
                    'success': True,
                    'numero': cuerpo.get('numero'),
                    'existe': None if cuerpo.get('indeterminado') else cuerpo.get('existe'),
                    'indeterminado': bool(cuerpo.get('indeterminado')),
                }
            return self._error_del_gateway(response, 'No se pudo verificar el número')
        except Exception as e:
            return {'success': False, 'error': f'No se pudo contactar al servicio: {e}'}

    @sync_to_async_function
    def sync_contacts(self, session):
        from django.db import connection
        try:
            cb = getattr(session, 'config_baileys', None)
            contacts_list = json.loads((cb.contacts_list if cb else '[]') or '[]')
            for c in contacts_list:
                print(c)
                from_number = c.get('id') or ''
                if not from_number:
                    continue
                contacto_numero = "".join([x for x in from_number if x.isdigit()])
                photo = self.get_user_image(session.session_id, from_number)
                contacto = Contacto.objects.filter(
                    sesion=session, from_number=from_number,
                ).first() or Contacto(sesion=session, from_number=from_number)
                contacto.contacto_numero = contacto_numero
                contacto.contacto_nombre = c.get('name') or c.get('notify') or ''
                if photo:
                    contacto.contacto_foto = f'data:image/jpg;base64,{get_image_as_base64(photo)}'
                contacto.save()
        except Exception as ex:
            print(ex)
        finally:
            connection.close()

    @sync_to_async_function
    def transcribe_audio(self, message: MensajeWhatsApp, model_size="base" , lang='es'):
        from django.db import connection
        text = ''
        wav_file = ''
        voiced_wav = ''
        try:
            if not message.tipo == 'audio':
                return
            wav_file = convert_audio(message.get_archivo_path, f'{message.get_archivo_path}.wav')
            voiced_wav = extract_voiced_audio(wav_file, f"{wav_file}_voiced.wav")
            text = transcribe_audio(voiced_wav, model_size, lang)
            message.mensaje = text
            message.save()
        except Exception as ex:
            print(ex)
            # Falló: se suelta el candado para poder volver a pulsar "Transcribir" ya.
            estado_compartido.delete(clave_transcripcion(message.id))
        finally:
            voiced_wav and os.path.exists(voiced_wav) and os.remove(voiced_wav)
            wav_file and os.path.exists(wav_file) and os.remove(wav_file)
            channel_layer = get_channel_layer()
            async_to_sync(channel_layer.group_send)(
                f"chat_{message.conversacion.id}",
                {
                    'type': 'whatsapp_message',
                    'event': 'message_edited',
                    'conversation_id': message.conversacion.id,
                    'message_id': message.id,
                    'new_text': text,
                    'original_text': message.mensaje_original
                }
            )
            connection.close()

    def sync_transcribe_audio(self, message: MensajeWhatsApp, model_size="base", lang='es'):
        text = ''
        wav_file = ''
        voiced_wav = ''
        try:
            if not message.tipo == 'audio':
                return
            wav_file = convert_audio(message.get_archivo_path, f'{message.get_archivo_path}.wav')
            voiced_wav = extract_voiced_audio(wav_file, f"{wav_file}_voiced.wav")
            text = transcribe_audio(voiced_wav, model_size, lang)
            message.mensaje = text
            message.save()
        except Exception as ex:
            print(ex)
        finally:
            voiced_wav and os.path.exists(voiced_wav) and os.remove(voiced_wav)
            wav_file and os.path.exists(wav_file) and os.remove(wav_file)
            channel_layer = get_channel_layer()
            async_to_sync(channel_layer.group_send)(
                f"chat_{message.conversacion.id}",
                {
                    'type': 'whatsapp_message',
                    'event': 'message_edited',
                    'conversation_id': message.conversacion.id,
                    'message_id': message.id,
                    'new_text': text,
                    'original_text': message.mensaje_original
                }
            )
        return text

    def send_text_message(self, session_id, to, text, conversacion_id=None, simularEscritura=False):
        """
        Envía un mensaje de texto a través de WhatsApp

        Args:
            session_id: ID de la sesión
            to: Número de teléfono del destinatario (con formato: 123456789@s.whatsapp.net)
            text: Texto del mensaje

        Returns:
            dict: Respuesta del servidor
        """
        data = {
            'sessionId': session_id, "conversacion_id": conversacion_id,
            'to': to,
            'text': text, 'simularEscritura': simularEscritura
        }

        try:
            # 120 s: Node encola los envíos (anti-ban) y responde cuando sale el mensaje.
            response = requests.post(
                f"{self.base_url}/message/text",
                headers=self.headers,
                json=data,
                timeout=120,
            )

            if response.status_code == 200:
                return {
                    'success': True,
                    'message_id': response.json().get('messageId')
                }
            return self._error_del_gateway(response, 'Error al enviar mensaje')
        except requests.exceptions.ReadTimeout:
            # Node recibió el pedido pero no contestó: el mensaje pudo haber
            # salido. Mismo trato que el codigo 'envio_incierto' de Node: no se reenvía solo.
            return {'success': False, 'codigo': 'envio_incierto', 'error': self.ENTREGA_NO_CONFIRMADA}
        except Exception as e:
            return {
                'success': False,
                'error': f"Error de conexión: {str(e)}"
            }

    MENSAJES_EDICION = {
        'no_soportado': 'Este mensaje no se puede editar ni eliminar (solo texto propio).',
        'fuera_de_ventana': 'WhatsApp solo permite editar un mensaje durante los primeros 15 minutos.',
        'mensaje_no_encontrado': 'WhatsApp ya no tiene ese mensaje; no se puede modificar.',
        'envio_incierto': 'WhatsApp no confirmó el cambio a tiempo; revisa el chat en el teléfono antes de repetirlo.',
        'cola_llena': 'Hay muchos envíos en cola; intenta de nuevo en unos segundos.',
        'rate_limit': 'Demasiadas acciones seguidas; espera un momento y vuelve a intentarlo.',
        'baneado': 'WhatsApp bloqueó este número: no se pueden editar ni eliminar mensajes.',
        'restringido': 'WhatsApp restringió temporalmente este número: espera a que termine la restricción.',
    }

    def _accion_mensaje(self, ruta, data, prefijo):
        """POST /message/edit|delete; traduce el `codigo` de Node a un mensaje claro."""
        try:
            response = requests.post(f"{self.base_url}{ruta}", headers=self.headers, json=data, timeout=30)
            if response.status_code == 200:
                return {'success': True}
            resultado = self._error_del_gateway(response, prefijo)
            if resultado.get('codigo') in self.MENSAJES_EDICION:
                resultado['error'] = self.MENSAJES_EDICION[resultado['codigo']]
            return resultado
        except requests.exceptions.ReadTimeout:
            return {'success': False, 'codigo': 'envio_incierto', 'error': self.MENSAJES_EDICION['envio_incierto']}
        except Exception as e:
            return {'success': False, 'error': f"Error de conexión: {str(e)}"}

    def edit_message(self, session_id, to, message_id, new_text):
        """Edita un mensaje propio de texto (solo Baileys, 15 min). POST /message/edit."""
        return self._accion_mensaje(
            '/message/edit', {'sessionId': session_id, 'to': to, 'messageId': message_id, 'text': new_text},
            'Error al editar',
        )

    def delete_message(self, session_id, to, message_id):
        """Elimina para todos un mensaje propio (solo Baileys). POST /message/delete."""
        return self._accion_mensaje(
            '/message/delete', {'sessionId': session_id, 'to': to, 'messageId': message_id}, 'Error al eliminar',
        )

    def send_presence_update(self, session_id, to):
        """
        Envía un mensaje de texto a través de WhatsApp

        Args:
            session_id: ID de la sesión
            to: Número de teléfono del destinatario (con formato: 123456789@s.whatsapp.net)
            text: Texto del mensaje

        Returns:
            dict: Respuesta del servidor
        """
        data = {
            'sessionId': session_id,
            'to': to
        }

        try:
            response = requests.post(
                f"{self.base_url}/message/sendPresenceUpdate",
                headers=self.headers,
                json=data,
                timeout=15,
            )

            if response.status_code == 200:
                return {
                    'success': True
                }
            return self._error_del_gateway(response, 'Error al actualizar el indicador de escritura')
        except Exception as e:
            return {
                'success': False,
                'error': f"Error de conexión: {str(e)}"
            }

    def quit_presence_update(self, session_id, to):
        """
        Envía un mensaje de texto a través de WhatsApp

        Args:
            session_id: ID de la sesión
            to: Número de teléfono del destinatario (con formato: 123456789@s.whatsapp.net)
            text: Texto del mensaje

        Returns:
            dict: Respuesta del servidor
        """
        data = {
            'sessionId': session_id,
            'to': to
        }

        try:
            response = requests.post(
                f"{self.base_url}/message/quitPresenceUpdate",
                headers=self.headers,
                json=data,
                timeout=15,
            )

            if response.status_code == 200:
                return {
                    'success': True
                }
            return self._error_del_gateway(response, 'Error al actualizar el indicador de escritura')
        except Exception as e:
            return {
                'success': False,
                'error': f"Error de conexión: {str(e)}"
            }

    def send_media_message(self, session_id, to, file_path=None, file_content=None, caption=None, filename=None,
                           media_type=None, conversacion_id=None):
        """
        Envía un mensaje con archivo multimedia a través de WhatsApp, detectando automáticamente el tipo de medio

        Args:
            session_id: ID de la sesión
            to: Número de teléfono del destinatario (con formato: 123456789@s.whatsapp.net)
            file_path: Ruta al archivo (opcional)
            file_content: Contenido del archivo en bytes (opcional)
            caption: Texto que acompaña al archivo (opcional)
            filename: Nombre del archivo (opcional)
            media_type: Tipo de archivo ('image', 'video', 'audio', 'document') (opcional, se detecta automáticamente si no se proporciona)

        Returns:
            dict: Respuesta del servidor
        """
        # Mapeo de extensiones a tipos de medio
        extension_to_media_type = {
            # Imágenes
            'jpg': 'image', 'jpeg': 'image', 'png': 'image', 'gif': 'image', 'webp': 'image', 'bmp': 'image',
            # Videos
            'mp4': 'video', 'mov': 'video', 'avi': 'video', 'mkv': 'video', 'webm': 'video', '3gp': 'video',
            # Audio
            'mp3': 'audio', 'ogg': 'audio', 'wav': 'audio', 'm4a': 'audio', 'aac': 'audio', 'flac': 'audio',
            # Documentos
            'pdf': 'document', 'doc': 'document', 'docx': 'document', 'xls': 'document', 'xlsx': 'document',
            'ppt': 'document', 'pptx': 'document', 'txt': 'document', 'csv': 'document', 'rtf': 'document',
            'zip': 'document', 'rar': 'document', '7z': 'document'
        }

        # Mapeo de tipos MIME a tipos de medio
        mime_to_media_type = {
            'image/': 'image',
            'video/': 'video',
            'audio/': 'audio',
            'application/pdf': 'document',
            'application/msword': 'document',
            'application/vnd.openxmlformats-officedocument': 'document',
            'application/vnd.ms-': 'document',
            'text/': 'document',
            'application/zip': 'document',
            'application/x-rar': 'document',
            'application/x-7z-compressed': 'document'
        }

        # Determinar el tipo MIME según la extensión
        mime_types = {
            'image': {
                'jpg': 'image/jpeg',
                'jpeg': 'image/jpeg',
                'png': 'image/png',
                'gif': 'image/gif',
                'webp': 'image/webp',
                'bmp': 'image/bmp'
            },
            'video': {
                'mp4': 'video/mp4',
                'mov': 'video/quicktime',
                'avi': 'video/x-msvideo',
                'mkv': 'video/x-matroska',
                'webm': 'video/webm',
                '3gp': 'video/3gpp'
            },
            'audio': {
                'mp3': 'audio/mpeg',
                'ogg': 'audio/ogg',
                'wav': 'audio/wav',
                'm4a': 'audio/mp4',
                'aac': 'audio/aac',
                'flac': 'audio/flac'
            },
            'document': {
                'pdf': 'application/pdf',
                'doc': 'application/msword',
                'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                'xls': 'application/vnd.ms-excel',
                'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                'ppt': 'application/vnd.ms-powerpoint',
                'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
                'txt': 'text/plain',
                'csv': 'text/csv',
                'rtf': 'application/rtf',
                'zip': 'application/zip',
                'rar': 'application/x-rar-compressed',
                '7z': 'application/x-7z-compressed'
            }
        }

        # Obtener el contenido del archivo
        if file_path and not file_content:
            with open(file_path, 'rb') as f:
                file_content = f.read()
                if not filename:
                    filename = os.path.basename(file_path)

        if not file_content:
            return {
                'success': False,
                'error': 'No se proporcionó contenido de archivo'
            }

        # Determinar el tipo de medio automáticamente si no se proporciona
        if not media_type:
            # Primero intentar por el nombre del archivo
            if filename:
                ext = filename.split('.')[-1].lower()
                if ext in extension_to_media_type:
                    media_type = extension_to_media_type[ext]

            # Si aún no se ha determinado, intentar con python-magic
            if not media_type:
                try:
                    import magic
                    mime = magic.Magic(mime=True)
                    detected_mime = mime.from_buffer(file_content)

                    # Buscar coincidencia en el mapeo de MIME a tipo de medio
                    for mime_prefix, media in mime_to_media_type.items():
                        if detected_mime.startswith(mime_prefix):
                            media_type = media
                            break
                except ImportError:
                    # Si python-magic no está disponible, usar un enfoque básico
                    # Verificar los primeros bytes para detectar tipos comunes
                    if file_content.startswith(b'\xff\xd8\xff'):  # JPEG
                        media_type = 'image'
                    elif file_content.startswith(b'\x89PNG\r\n\x1a\n'):  # PNG
                        media_type = 'image'
                    elif file_content.startswith(b'GIF87a') or file_content.startswith(b'GIF89a'):  # GIF
                        media_type = 'image'
                    elif file_content.startswith(b'%PDF'):  # PDF
                        media_type = 'document'
                    elif file_content.startswith(b'PK\x03\x04'):  # ZIP, DOCX, XLSX, etc.
                        media_type = 'document'
                    else:
                        # Si no se puede determinar, usar documento como predeterminado
                        media_type = 'document'

        # Si aún no se ha determinado, usar documento como predeterminado
        if not media_type:
            media_type = 'document'

        # Convertir a base64
        media_base64 = base64.b64encode(file_content).decode('utf-8')

        # Determinar el tipo MIME
        mimetype = None
        if filename:
            ext = filename.split('.')[-1].lower()
            if media_type in mime_types and ext in mime_types[media_type]:
                mimetype = mime_types[media_type][ext]

        # Si no se pudo determinar el MIME por extensión, usar un valor predeterminado según el tipo de medio
        if not mimetype:
            default_mimes = {
                'image': 'image/jpeg',
                'video': 'video/mp4',
                'audio': 'audio/mpeg',
                'document': 'application/octet-stream'
            }
            mimetype = default_mimes.get(media_type, 'application/octet-stream')

        # Datos para la solicitud
        data = {
            'sessionId': session_id,
            'to': to,
            'caption': caption or '',
            'media': media_base64,
            'type': media_type,
            'filename': filename,
            'mimetype': mimetype, "conversacion_id": conversacion_id
        }

        try:
            # 120 s: igual que el texto, Node encola el envío antes de responder.
            response = requests.post(
                f"{self.base_url}/message/media",
                headers=self.headers,
                json=data,
                timeout=120,
            )

            if response.status_code == 200:
                return {
                    'success': True,
                    'message_id': response.json().get('messageId')
                }
            return self._error_del_gateway(response, 'Error al enviar archivo')
        except requests.exceptions.ReadTimeout:
            return {'success': False, 'codigo': 'envio_incierto', 'error': self.ENTREGA_NO_CONFIRMADA}
        except Exception as e:
            return {
                'success': False,
                'error': f"Error de conexión: {str(e)}"
            }

    def check_session_status(self, session_id):
        """
        Consulta al servidor Node el estado real de la sesión.
        `connected` refleja el estado del socket en memoria (conexión viva con WhatsApp),
        `isActive` es la bandera persistida en BD del lado Node.
        """
        try:
            response = requests.get(
                f"{self.base_url}/session/{session_id}",
                headers=self.headers,
                timeout=15,
            )
            if response.status_code == 200:
                data = response.json()
                return {
                    'success': True,
                    'is_active': bool(data.get('isActive')),
                    'connected': bool(data.get('connected')),
                    'last_activity': data.get('lastActivity'),
                    'qr_code': data.get('qrCode'),
                }
            if response.status_code == 404:
                return {'success': False, 'not_found': True, 'error': 'Sesión no encontrada en el servidor de WhatsApp'}
            return {'success': False, 'error': f"Error {response.status_code}: {response.text}"}
        except requests.exceptions.Timeout:
            return {'success': False, 'error': 'Timeout al consultar el servidor de WhatsApp'}
        except Exception as e:
            return {'success': False, 'error': f"Error de conexión: {str(e)}"}

    def close_session(self, session_id):
        """
        Cierra una sesión de WhatsApp

        Args:
            session_id: ID de la sesión

        Returns:
            dict: Respuesta del servidor
        """
        try:
            # quote(..., safe=''): el id va como un solo segmento de la URL,
            # nunca como '../' (Node además rechaza ids fuera de [A-Za-z0-9_-]).
            response = requests.delete(
                f"{self.base_url}/session/{quote(str(session_id), safe='')}",
                headers=self.headers,
                timeout=15,
            )

            if response.status_code == 200:
                return {
                    'success': True
                }
            else:
                return {
                    'success': False,
                    'error': f"Error al cerrar sesión: {response.status_code} - {response.text}"
                }
        except Exception as e:
            return {
                'success': False,
                'error': f"Error de conexión: {str(e)}"
            }

    def format_phone_number(self, phone):
        """
        Formatea un número de teléfono para WhatsApp

        Args:
            phone: Número de teléfono (puede tener o no el prefijo '+')

        Returns:
            str: Número formateado para WhatsApp
        """
        # Eliminar caracteres no numéricos
        clean_number = ''.join(filter(str.isdigit, phone))

        # Asegurarse de que tenga el formato correcto para WhatsApp
        return f"{clean_number}@s.whatsapp.net"


def get_whatsapp_service(sesion=None, proveedor: str | None = None):
    """Dispatcher agnostico al transporte.

    Devuelve el servicio correspondiente segun `sesion.proveedor` o el argumento
    `proveedor` explicito. Asi el resto del codigo escribe:

        service = get_whatsapp_service(sesion)
        service.send_text_message(sesion.session_id, to, text)

    ...y no se entera si por debajo habla con Node/Baileys o con Meta Graph API.
    """
    prov = proveedor
    if prov is None and sesion is not None:
        prov = getattr(sesion, 'proveedor', 'baileys')
    prov = (prov or 'baileys').lower()

    if prov == 'meta':
        from .services_meta import MetaWhatsAppService
        return MetaWhatsAppService()
    if prov == 'instagram':
        from .services_instagram import InstagramService
        return InstagramService()
    if prov == 'messenger':
        from .services_instagram import MessengerService
        return MessengerService()
    if prov == 'tiktok':
        from tiktok.servicio import TikTokService
        return TikTokService()
    return WhatsAppService()
