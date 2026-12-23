import json
import logging
import os
from email.policy import default
from functools import cached_property

from dateutil.relativedelta import relativedelta
from django.conf.global_settings import LANGUAGES
from django.contrib.contenttypes.fields import GenericForeignKey
from django.core.files.base import ContentFile
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from agents_ai.agente_resumidor import AgenteResumidor
from core.crypto import EncryptedTextField
from core.custom_models import ModeloBase
from autenticacion.models import Usuario
from core.funciones import default_expira_10_min, get_encrypt
from core.funciones_adicionales import remover_espacios_de_mas, foto_inicial_gris
from core.validadores import validate_file_size_100mb, validate_file_size_15mb, validate_file_size_20mb, validate_file_size_3mb
from fastchatdj.settings import MEDIA_ROOT
from whatsapp.models_querysetmanagers import ContactoManager, ConversacionWhatsAppManager

logger = logging.getLogger(__name__)

ESTADOS_SESION = (
    ('pendiente', 'Pendiente'),
    ('conectado', 'Conectado'),
    ('desconectado', 'Desconectado'),
    ('error', 'Error'),
)

PROVEEDORES_SESION = (
    ('baileys',   'Baileys (WhatsApp Web)'),
    ('meta',      'Meta Cloud API'),
    ('instagram', 'Instagram DM'),
    ('messenger', 'Facebook Messenger'),
    ('tiktok',    'TikTok Business'),
    ('youtube',   'YouTube'),
    ('linkedin',  'LinkedIn (página)'),
)

CANALES_ORIGEN = (
    ('whatsapp',  'WhatsApp'),
    ('instagram', 'Instagram'),
    ('messenger', 'Messenger'),
    ('tiktok',    'TikTok'),
    ('otro',      'Otro'),
)

FUENTES_REFERRAL = (
    ('AD',         'Anuncio (CTWA/CTIG)'),
    ('POST',       'Post orgánico'),
    ('PAGE',       'Página'),
    ('BUSINESS',   'Catálogo/Business'),
    ('ORGANIC',    'Orgánico'),
    ('UNKNOWN',    'Desconocido'),
)

MODOS_BOT = (
    ('ninguno',     'Sin bot (sólo humanos)'),
    ('tradicional', 'Chatbot tradicional (flujo/menús/APIs)'),
    ('ia',          'Agente IA'),
    ('hibrido',     'Híbrido (flujo primero, IA si no hay match)'),
)


class SesionWhatsApp(ModeloBase):
    nombre = models.CharField(max_length=150, blank=True, null=True, verbose_name='Nombre')
    numero = models.CharField(max_length=50, verbose_name='Número WhatsApp', default='')
    estado = models.CharField(max_length=20, choices=ESTADOS_SESION, default='pendiente')
    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT, null=True, blank=True, verbose_name='Asesor asignado')
    ultima_conexion = models.DateTimeField(blank=True, null=True, verbose_name='Última conexión')
    observacion = models.TextField(blank=True, null=True, verbose_name='Observaciones')
    session_id = models.CharField(max_length=255, unique=True, verbose_name='ID externo del proveedor',
                                  help_text='ID externo de la sesión: UUID del proceso Node (Baileys) o sinónimo del phone_number_id (Meta).')
    # Campos para la gestión de mensajes
    mensaje_bienvenida = models.TextField(blank=True, null=True, verbose_name='Mensaje de bienvenida')
    mensaje_despedida = models.TextField(blank=True, null=True, verbose_name='Mensaje de despedida')
    mensaje_handoff = models.TextField(blank=True, null=True, verbose_name='Mensaje de transferencia a agente',
                                       help_text='Se envía al cliente cuando la IA transfiere a un agente humano')
    reconexion_activa = models.BooleanField(
        'Enviar mensajes de reconexión', default=False,
        help_text='Si está activo, un cron horario envía el mensaje de reconexión a las '
                  'conversaciones abiertas en silencio (dentro de la ventana de 24h).')
    mensaje_reconexion = models.TextField(
        blank=True, null=True, verbose_name='Mensaje de reconexión',
        help_text='Se envía automáticamente (cron horario) a las conversaciones abiertas '
                  'cuyo último mensaje es nuestro y llevan más de 1 hora sin respuesta del '
                  'cliente, siempre dentro de la ventana de 24h. Requiere el check activo.')
    min_sesion = models.IntegerField(
        default=0, verbose_name='Minutos de sesión',
        help_text='0 = la conversación NO se cierra sola (solo cierre manual del asesor). '
                  'Mayor a 0 = minutos de inactividad antes del cierre automático con despedida.',
    )
    departamentos = models.ManyToManyField('crm.DepartamentoChatBot', verbose_name='Departamentos', blank=True)
    modo_bot = models.CharField(
        max_length=15, choices=MODOS_BOT, default='ia',
        verbose_name='Modo del bot',
        help_text='Define si la sesión responde con flujo tradicional, agente IA, híbrido o sólo humanos.'
    )
    departamento_default = models.ForeignKey(
        'crm.DepartamentoChatBot', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='sesiones_default',
        verbose_name='Departamento de entrada (tradicional)',
        help_text='Flujo que se ejecuta cuando llega un mensaje y no hay match por palabras clave.'
    )
    #IDIOMA
    language = models.CharField('Idioma', max_length=50, choices=LANGUAGES, default='es')
    agente_ia = models.ForeignKey('crm.AgentesIA', on_delete=models.PROTECT, null=True, blank=True)
    rag_coleccion = models.ForeignKey(
        'crm.RagColeccion', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='sesiones', verbose_name='Colección RAG',
        help_text='Conocimiento RAG propio de esta sesión/número (independiente del agente).',
    )
    marca = models.ForeignKey(
        'crm.Marca', on_delete=models.SET_NULL, null=True, blank=True, related_name='cuentas', verbose_name='Marca',
        help_text='La marca de esta cuenta. Vacío: la marca por defecto del dueño.',
    )
    proveedor = models.CharField(
        max_length=20, choices=PROVEEDORES_SESION, default='baileys',
        verbose_name='Proveedor WhatsApp',
        help_text='Define el transporte: Baileys (no oficial, vía Node) o Meta Cloud API (oficial).'
    )
    mensaje_fuera_horario = models.TextField(
        blank=True, null=True, verbose_name='Mensaje fuera de horario',
        help_text='Se envía al contacto cuando escribe fuera del horario de atención configurado.'
    )
    zona_horaria = models.CharField(
        max_length=50, default='America/Guayaquil',
        verbose_name='Zona horaria',
        help_text='TZ database name, ej. America/Guayaquil, America/Bogota, UTC.'
    )
    auto_asignar_round_robin = models.BooleanField(
        'Asignar asesor apenas llega la conversación (round-robin)', default=False,
        help_text='Al entrar una conversación nueva se asigna al próximo asesor disponible sin esperar al handoff. '
                  'No pausa el bot ni avisa todavía al cliente: cuando el flujo llegue a "hablar con un asesor" no '
                  'vuelve a repartirla, solo notifica al asesor que ya la tiene.'
    )
    horas_aviso_por_caducar = models.PositiveSmallIntegerField(
        'Aviso de ventana por caducar (horas)', default=6,
        help_text='Cuántas horas antes de que se cierre la ventana de 24h de Meta se avisa en el panel '
                  'y se marca la conversación como "por caducar" en el inbox. Rango de 1 a 23.'
    )
    horas_reactivar_bot = models.PositiveSmallIntegerField(
        'Reactivar el bot tras inactividad (horas)', default=12,
        help_text='Si el cliente vuelve a escribir después de este tiempo de silencio y el bot estaba '
                  'apagado (porque un asesor lo pausó al atenderlo), se vuelve a encender solo. '
                  'Evita que un cliente que reaparece días después quede sin respuesta esperando a un '
                  'asesor que ya cerró el caso. 0 = nunca reactivar automáticamente.'
    )
    cerrar_al_agradecer = models.BooleanField(
        'Cerrar automáticamente las conversaciones en las que el cliente solo agradece', default=False,
        help_text='Apagado, la bandeja solo sugiere cerrarlas y una persona decide. Encendido, se cierran solas tras '
                  'el margen sin mensajes nuevos y queda el rastro "Cerrada automáticamente: el cliente agradeció".'
    )
    horas_cierre_agradecimiento = models.PositiveSmallIntegerField(
        'Margen antes de cerrar (horas)', default=2,
        help_text='Horas sin mensajes nuevos antes del cierre automático por agradecimiento. Rango de 1 a 72.'
    )
    pixel_meta = models.ForeignKey(
        'whatsapp.PixelMeta', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='sesiones_vinculadas', verbose_name='Pixel Meta (CAPI)',
        help_text='Pixel al que se reportan conversiones de esta sesión.'
    )
    activo = models.BooleanField(
        'Sesión activa', default=True, db_index=True,
        help_text='Si está apagada, la sesión no procesa mensajes entrantes ni envía respuestas (corta consumo de API y costos del modelo IA). Útil para suspender el servicio de un cliente sin eliminar la sesión.'
    )
    grupo_agenda = models.ForeignKey(
        'agenda.GrupoAgenda', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='sesiones',
        verbose_name='Agenda group',
        help_text='Agenda configuration (resources, services, schedules) available for appointment booking on this session.'
    )
    avisar_asesor_llegada = models.BooleanField(
        'Avisar al asesor cuando se le asigna una conversación', default=True,
        help_text='Envía el aviso al asesor cuando el flujo/automático le asigna una conversación (handoff, fin de flujo, reparto masivo).'
    )
    avisar_asesor_reasignacion = models.BooleanField(
        'Avisar al asesor cuando se le reasigna manualmente', default=True,
        help_text='Envía el aviso cuando un supervisor reasigna manualmente una conversación a un asesor.'
    )
    avisar_asesor_por_correo = models.BooleanField(
        'Enviar el aviso por correo', default=True,
        help_text='Canal correo para los avisos de asignación/reasignación al asesor. La notificación interna (campanita) siempre se envía.'
    )
    avisar_asesor_por_whatsapp = models.BooleanField(
        'Enviar el aviso por WhatsApp', default=True,
        help_text='Canal WhatsApp (al teléfono del asesor) para los avisos de asignación/reasignación.'
    )

    @property
    def es_meta(self):
        return self.proveedor == 'meta'

    @property
    def es_baileys(self):
        return self.proveedor == 'baileys'

    def modo_del_asistente(self):
        """«Responder solo», «Sugerir» o «Apagado»: lo que hace el asistente en la cuenta (Asistente › Canales y
        horario, lote 3). Para la tarjeta de Conexión de redes sociales."""
        from crm.funciones_asistente import NOMBRE_MODO, modo_de_cuenta
        return NOMBRE_MODO[modo_de_cuenta(self)]

    @property
    def es_instagram(self):
        return self.proveedor == 'instagram'

    @property
    def es_messenger(self):
        return self.proveedor == 'messenger'

    @property
    def es_tiktok(self):
        return self.proveedor == 'tiktok'

    @property
    def es_youtube(self):
        return self.proveedor == 'youtube'

    @property
    def es_linkedin(self):
        return self.proveedor == 'linkedin'

    def is_connected(self):
        return self.estado == 'conectado'

    def convs_del_mes(self):
        mes_ini = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return ConversacionWhatsApp.objects.filter(
            status=True,
            contacto__sesion=self,
            fecha_registro__gte=mes_ini,
        ).count()

    class Meta:
        verbose_name = 'Sesión WhatsApp'
        verbose_name_plural = 'Sesiones WhatsApp'

    def __str__(self):
        return f"{self.numero} - {self.nombre} | {self.estado}"

    def obtener_perfiles(self):
        return self.perfilsesionwhatsapp_set.filter(status=True).order_by('usuario__first_name')

    def usuarios_asignados(self):
        perfiles = [p for p in self.perfilsesionwhatsapp_set.all() if p.status]
        supervisores = [p for p in perfiles if p.rol == 'supervisor']
        agentes = [p for p in perfiles if p.rol == 'asesor']
        ordenados = supervisores + agentes
        limite = 4
        visibles = ordenados[:limite]
        restantes = ordenados[limite:]

        def _nombre(perfil):
            nombre = getattr(perfil.usuario, 'full_name', '') or ''
            if callable(nombre):
                nombre = nombre()
            return (nombre or '').strip() or perfil.usuario.username

        return {
            'supervisores': supervisores,
            'agentes': agentes,
            'total': len(perfiles),
            'visibles': visibles,
            'extra': len(restantes),
            'extra_titulo': ', '.join(_nombre(p) for p in restantes),
        }

    def rol_de_usuario(self, usuario):
        if not usuario or not getattr(usuario, 'id', None):
            return None
        if self.usuario_id == usuario.id:
            return 'supervisor'
        perfil = self.perfilsesionwhatsapp_set.filter(usuario_id=usuario.id, status=True).first()
        return perfil.rol if perfil else None

    def es_supervisor(self, usuario):
        return self.rol_de_usuario(usuario) == 'supervisor'

    def es_asesor(self, usuario):
        return self.rol_de_usuario(usuario) == 'asesor'

    def es_participante(self, usuario):
        return self.rol_de_usuario(usuario) is not None

    def is_empty_session(self):
        from django.utils import timezone
        cb = getattr(self, 'config_baileys', None)
        contacts_length = cb.contacts_length if cb else 0
        if not self.numero and contacts_length == 0:
            tiempo_transcurrido = timezone.now() - self.fecha_registro
            return tiempo_transcurrido.total_seconds() > 900  # 15 minutos
        return False

    def save(self, *args, **kwargs):
        if self.estado == 'conectado':
            self.ultima_conexion = timezone.now()
        else:
            self.ultima_conexion = None
        if self.min_sesion and self.min_sesion > 1440:
            raise ValueError("El tiempo de sesión no puede superar las 24 horas (1440 minutos).")
        if not self.min_sesion:
            self.min_sesion = 60
        # Limpiar espacios en blanco de los mensajes
        self.mensaje_bienvenida = remover_espacios_de_mas(self.mensaje_bienvenida)
        self.mensaje_despedida = remover_espacios_de_mas(self.mensaje_despedida)
        self.mensaje_handoff = remover_espacios_de_mas(self.mensaje_handoff)
        self.mensaje_reconexion = remover_espacios_de_mas(self.mensaje_reconexion)
        super().save(*args, **kwargs)


class WhatsAppWebhook(models.Model):
    WEBHOOK_TYPES = [
        ('qr_code', 'Código QR'),
        ('ready', 'Sesión Lista'),
        ('authenticated', 'Autenticado'),
        ('auth_failure', 'Fallo de Autenticación'),
        ('disconnected', 'Desconectado'),
        ('message', 'Mensaje Recibido'),
        ('message_sent', 'Mensaje Enviado'),
    ]

    session = models.ForeignKey(SesionWhatsApp, on_delete=models.CASCADE, related_name='webhooks')
    url = models.URLField()
    type = models.CharField(max_length=50, choices=WEBHOOK_TYPES)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('session', 'url', 'type')

    def __str__(self):
        return f"{self.get_type_display()} - {self.url}"


class Contacto(ModeloBase):
    objects = ContactoManager()
    sesion = models.ForeignKey(SesionWhatsApp, on_delete=models.CASCADE)
    from_number = models.CharField(max_length=255, blank=True, null=True, default='', editable=False)
    contacto_numero = models.CharField(max_length=50, verbose_name='Número del contacto', editable=False)
    contacto_nombre = models.CharField(max_length=255, blank=True, null=True)
    contacto_foto = models.TextField(blank=True, null=True)
    numero_telefono = models.CharField(max_length=50, verbose_name='Número de teléfono', default='')
    estado = models.CharField(max_length=20, choices=(('activo', 'Activo'), ('cerrado', 'Cerrado')), default='activo')
    ultimo_mensaje = models.TextField(blank=True, null=True)
    fecha_ultimo_mensaje = models.DateTimeField(blank=True, null=True)
    # Etiquetas libres (tags) y canal de origen
    etiquetas = models.ManyToManyField(
        'whatsapp.EtiquetaContacto', blank=True, related_name='contactos',
        verbose_name='Etiquetas',
    )
    canal = models.CharField(
        max_length=20, choices=CANALES_ORIGEN, default='whatsapp',
        verbose_name='Canal', db_index=True,
        help_text='Canal por el que entró el contacto: whatsapp/instagram/messenger.'
    )
    # Identidad externa multi-canal: permite deduplicar el mismo usuario que
    # contacta por IG + WhatsApp. Lo llena el webhook respectivo.
    external_id = models.CharField(
        max_length=120, blank=True, null=True, db_index=True,
        verbose_name='ID externo',
        help_text='IGSID / PSID / wa_id según canal.'
    )
    # Identidad cross-app de Meta (formato "EC.xxxxx"). Meta lo manda en
    # contacts[].user_id en algunos eventos. A diferencia de wa_id (que es
    # el número), este ID es el mismo si el usuario contacta por WA + IG +
    # Messenger desde la misma cuenta. Útil para deduplicación y atribución
    # CAPI. Solo aplica a sesiones Meta Cloud API.
    meta_user_id = models.CharField(
        max_length=80, blank=True, null=True, db_index=True,
        verbose_name='Meta User ID',
        help_text='Identidad cross-app del usuario en Meta (EC.xxx). Solo Meta Cloud.'
    )
    # Referral de Click-to-WhatsApp ads. Meta lo manda cuando el contacto
    # entra por primera vez desde un anuncio. Estructura típica:
    #   {source_id, source_url, source_type, headline, body,
    #    media_type, media_url, ctwa_clid, thumbnail_url}
    # Lo guardamos completo en JSON para reportes de atribución posteriores.
    referral_meta = models.JSONField(
        blank=True, null=True,
        verbose_name='Referral Meta (CTWA)',
        help_text='Datos del Click-to-WhatsApp ad por el que entró el contacto.'
    )
    # Protección del número — opt-out y números inválidos quedan fuera de
    # campañas/masivos automáticamente (calidad Meta).
    opt_out = models.BooleanField(
        default=False, db_index=True, verbose_name='Baja de mensajes masivos (opt-out)',
        help_text='El contacto pidió no recibir más mensajes masivos (escribió BAJA/STOP '
                  'o Meta reportó que bloqueó marketing). Se excluye de campañas.'
    )
    fecha_opt_out = models.DateTimeField(
        blank=True, null=True, verbose_name='Fecha de baja'
    )
    motivo_opt_out = models.CharField(
        max_length=30, blank=True, default='', verbose_name='Motivo de baja',
        help_text='keyword (escribió baja/stop) o meta_131050 (Meta reportó bloqueo de marketing).'
    )
    whatsapp_invalido = models.BooleanField(
        default=False, db_index=True, verbose_name='Número inválido en WhatsApp',
        help_text='Marcado automáticamente cuando Meta responde que el número no existe '
                  'en WhatsApp (error 131030). Se excluye de campañas.'
    )
    telefono_contacto = models.CharField(
        'Teléfono escrito a mano', max_length=30, blank=True, default='',
        help_text='Teléfono de un contacto de red social. No es el identificador de mensajería: Contacto.save no lo usa.'
    )

    def get_foto_gris(self):
        try:
            if not self.contacto_foto:
                return foto_inicial_gris(self.contacto_nombre)
            return self.contacto_foto
        except Exception:
            return "/static/foto_defaultd.png"

    def get_estado_color(self):
        if self.estado == 'activo':
            return 'success'
        elif self.estado == 'cerrado':
            return 'danger'
        return 'default'  # Por si acaso hay otro valor inesperado

    def __str__(self):
        return f"{self.contacto_numero} ({self.sesion.numero})"

    def get_mensajes_programados(self):
        return self.mensajes_programados.filter(status=True, enviado=False)

    class Meta:
        verbose_name = 'Contacto WhatsApp'
        verbose_name_plural = 'Contactos WhatsApp'
        ordering = ['contacto_nombre']
        constraints = [
            models.UniqueConstraint(
                fields=['sesion', 'from_number'], name='whatsapp_contacto_sesion_from_number_unique'
            )
        ]

    def save(self, *args, **kwargs):
        if not self.numero_telefono:
            self.numero_telefono = self.contacto_numero
        elif (self.canal or 'whatsapp') == 'whatsapp':
            self.contacto_numero = "".join([x for x in self.numero_telefono if x.isdigit()])
            self.from_number = f"{self.contacto_numero}@s.whatsapp.net"
        super().save(*args, **kwargs)


class PerfilContacto(ModeloBase):
    """Memoria persistente cruzada entre conversaciones para un Contacto.

    Se construye/actualiza cuando se cierra una conversación (cron
    `aprender_conversaciones`). Se inyecta como contexto extra en futuras
    conversaciones vía la variable `{historial_contacto}` del prompt, para que
    el bot reconozca al cliente recurrente sin tener que releer todo el historial.
    """
    contacto = models.OneToOneField(
        Contacto, on_delete=models.CASCADE, related_name='perfil_persistente',
        verbose_name='Contacto',
    )
    resumen = models.TextField(
        blank=True, default='',
        verbose_name='Resumen persistente',
        help_text='Ventana rodante del historial del cliente: últimos N resúmenes de conversaciones cerradas.'
    )
    intereses_json = models.JSONField(
        default=dict, blank=True,
        verbose_name='Intereses y patrones',
        help_text='Estructura libre. Ej: {"productos_favoritos": ["pizza napolitana"], "horario_comun": "noche"}.'
    )
    total_conversaciones = models.PositiveIntegerField(
        default=0, verbose_name='Total conversaciones procesadas',
    )
    ultima_interaccion = models.DateTimeField(
        null=True, blank=True, verbose_name='Última interacción'
    )
    fecha_ultimo_resumen = models.DateTimeField(
        null=True, blank=True, verbose_name='Fecha del último resumen',
    )

    # Cap de la ventana rodante — chars. Más de esto trunca desde el inicio.
    VENTANA_CHARS = 3000

    class Meta:
        verbose_name = 'Perfil persistente de contacto'
        verbose_name_plural = 'Perfiles persistentes de contactos'

    def __str__(self):
        return f"Perfil {self.contacto_id} ({self.total_conversaciones} conv)"

    def agregar_resumen(self, texto_resumen: str, fecha=None) -> None:
        """Anexa un resumen nuevo a la ventana rodante, trunca desde el inicio
        si excede VENTANA_CHARS. Pensado para correr al cierre de conversación.
        """
        texto_resumen = (texto_resumen or '').strip()
        if not texto_resumen:
            return
        fecha = fecha or timezone.now()
        entrada = f"[{fecha.strftime('%Y-%m-%d')}] {texto_resumen}".strip()
        base = (self.resumen or '').strip()
        nuevo = f"{base}\n{entrada}".strip() if base else entrada
        # Rolling window: si excede, tirar desde el inicio hasta caber.
        if len(nuevo) > self.VENTANA_CHARS:
            exceso = len(nuevo) - self.VENTANA_CHARS
            nuevo = nuevo[exceso:].lstrip('\n')
            # Asegurar que arranque en una línea completa
            if '\n' in nuevo:
                nuevo = nuevo[nuevo.find('\n') + 1:]
        self.resumen = nuevo
        self.total_conversaciones = (self.total_conversaciones or 0) + 1
        self.ultima_interaccion = fecha
        self.fecha_ultimo_resumen = fecha
        self.save(update_fields=[
            'resumen', 'total_conversaciones', 'ultima_interaccion',
            'fecha_ultimo_resumen', 'fecha_modificacion',
        ])


ESTADOS_CLASIFICACION = (
    (0, 'Sin Clasificar'),
    (1, 'Lead'),
    (2, 'Prospecto'),
    (3, 'Oportunidad'),
    (4, 'Cliente'),
    (5, 'No Interesado')
)

ESTADOS_CONVERSACION = (
    (0, 'Activo'),
    (1, 'Cerrado'),
)

ESTADOS_ATENCION = (
    ('abierta', 'Abierta'),
    ('pendiente', 'Pendiente'),
    ('resuelta', 'Resuelta'),
)

ESTADO_MENSAJE_CHOICES = (
    ("MENU_DEPARTAMENTOS", "Menú Departamentos"),
    ("DEPARTAMENTO_ESCOGIDO", "Departamento Escogido"),
    ("OPCION_ESCOGIDA", "Opción Escogida"),
)

SENTIMIENTO_CHOICES = (
    ('muy_positiva', 'Muy positiva'),
    ('positiva', 'Positiva'),
    ('neutral', 'Neutral'),
    ('tibia', 'Tibia'),
    ('pasiva', 'Pasiva'),
    ('negativa', 'Negativa'),
    ('agresiva', 'Agresiva'),
)

SENTIMIENTO_EMOJI = {
    'muy_positiva': '😊', 'positiva': '🙂', 'neutral': '😐',
    'tibia': '😑', 'pasiva': '😶', 'negativa': '😕', 'agresiva': '😠',
}

SENTIMIENTO_COLOR = {
    'muy_positiva': 'success', 'positiva': 'success', 'neutral': 'secondary',
    'tibia': 'warning', 'pasiva': 'warning', 'negativa': 'danger', 'agresiva': 'danger',
}


class ConversacionWhatsApp(ModeloBase):
    objects = ConversacionWhatsAppManager()
    hashed_id = models.TextField(default='', verbose_name='ID encriptado', blank=True, null=True)
    contacto = models.ForeignKey(Contacto, on_delete=models.CASCADE, verbose_name='Contacto', related_name='conversaciones')
    order = models.PositiveIntegerField(default=0, verbose_name='Orden')
    bienvenida_enviado = models.BooleanField('Bienvenida Enviado', default=False)
    despedida_enviado = models.BooleanField('Despedida Enviado', default=False)
    # Campos para la gestión de la conversación
    clasificacion = models.IntegerField(choices=ESTADOS_CLASIFICACION, default=0, verbose_name='Clasificación')
    estado_conversacion = models.IntegerField(choices=ESTADOS_CONVERSACION, default=0, verbose_name='Estado de la conversación')
    # Campos para la gestión de mensajes
    conversacion_finalizada = models.BooleanField('Conversación finalizada', default=False)
    fecha_hora_expira = models.DateTimeField(
        'Fecha y Hora que expira la conversación', blank=True, null=True,
        help_text='NULL = sin cierre automático (min_sesion=0 o canales Messenger/TikTok).'
    )
    fecha_fin_conversacion = models.DateTimeField('Fecha y Hora de cierre de la conversación', blank=True, null=True)
    duracion_conversacion = models.DurationField('Duración de la conversación', blank=True, null=True)
    estado_mensaje = models.CharField(
        'Estado actual del Mensaje', max_length=100, choices=ESTADO_MENSAJE_CHOICES, default="MENU_DEPARTAMENTOS"
    )
    memoria_archivo = models.FileField(upload_to='memorias/', blank=True, null=True)
    resumen_conversacion = models.TextField('Resumen de la conversación', blank=True, default='')
    # GenericForeignKey
    content_type = models.ForeignKey("contenttypes.ContentType", on_delete=models.SET_NULL, null=True, blank=True)
    object_id = models.PositiveIntegerField(null=True, blank=True)
    modelo = GenericForeignKey('content_type', 'object_id')
    # ----------------------------------------------------------------
    fromMe = models.BooleanField('¿From Me?', default=False)
    # IA y asignación
    ai_activo = models.BooleanField('Bot activo', default=True)
    asignado_a = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='conversaciones_asignadas', verbose_name='Asignado a'
    )
    fecha_asignacion = models.DateTimeField('Fecha de asignación', null=True, blank=True)
    estado_atencion = models.CharField(
        'Estado de atención', max_length=12, choices=ESTADOS_ATENCION, default='abierta',
        help_text='Flujo de inbox: abierta → pendiente (esperando) → resuelta. Independiente del cierre técnico.'
    )
    snooze_hasta = models.DateTimeField(
        'Pospuesta hasta', null=True, blank=True,
        help_text='Si está en el futuro, la conversación se oculta del inbox hasta esa fecha (un cron la reabre).'
    )
    nota_interna = models.TextField('Nota interna', blank=True, default='')
    primer_agente = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='conversaciones_iniciadas', verbose_name='Primer agente en responder',
    )
    aprendizaje_procesado = models.BooleanField(
        default=False, verbose_name='Aprendizaje procesado',
        help_text='True cuando el cron ya extrajo pares Q&A de esta conversación para el vectorstore.'
    )
    bloquear_cierre = models.BooleanField(
        'Bloquear cierre automático', default=False,
        help_text='Si está activo, el cron no cerrará esta conversación aunque expire. '
                  'Se ignora cuando el bot IA está activo y la sesión supera su tiempo configurado.'
    )
    # Análisis de sentimiento (calculado al cerrar)
    sentimiento = models.CharField('Sentimiento', max_length=20, choices=SENTIMIENTO_CHOICES, blank=True, default='')
    puntuacion_sentimiento = models.IntegerField('Puntuación (1-10)', null=True, blank=True)

    # Atribución de campaña (Click-to-WhatsApp / Click-to-Instagram ads).
    # Se llena al recibir el primer mensaje de una conversación si el payload
    # Meta trae bloque `referral` (o el homólogo en Instagram Graph API).
    origen_canal = models.CharField(
        'Canal de origen', max_length=20, choices=CANALES_ORIGEN,
        default='whatsapp', db_index=True,
    )
    referral_source_type = models.CharField(
        'Tipo de fuente referral', max_length=20, choices=FUENTES_REFERRAL,
        blank=True, default='', db_index=True,
    )
    ctwa_clid = models.CharField(
        'CTWA click ID', max_length=300, blank=True, null=True, db_index=True,
        help_text='Click-to-WhatsApp/IG click ID que envía Meta. Usar como event_id en CAPI.'
    )
    ad_id = models.CharField('Ad ID', max_length=100, blank=True, null=True, db_index=True)
    adset_id = models.CharField('Adset ID', max_length=100, blank=True, null=True, db_index=True)
    campaign_id = models.CharField('Campaign ID', max_length=100, blank=True, null=True, db_index=True)
    referral_source_url = models.URLField('URL fuente', max_length=1000, blank=True, null=True)
    referral_headline = models.CharField('Titular referral', max_length=500, blank=True, null=True)
    referral_body = models.TextField('Cuerpo referral', blank=True, null=True)
    referral_medium = models.CharField('Media type referral', max_length=20, blank=True, null=True)
    referral_payload_json = models.JSONField('Payload referral crudo', null=True, blank=True)
    # Fuente de campaña interna (broadcast desde el propio CRM). Enlaza con EnvioCampana
    campana_origen = models.ForeignKey(
        'whatsapp.Campana', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='conversaciones_generadas', verbose_name='Campaña origen',
    )
    # CAPI: marca si ya se envió el evento Lead/Purchase al pixel
    capi_lead_enviado = models.BooleanField('Lead reportado a CAPI', default=False)
    capi_purchase_enviado = models.BooleanField('Purchase reportado a CAPI', default=False)

    # Snapshot del proveedor al momento de atender la conversacion. Se congela
    # porque la sesion puede migrar de proveedor luego (ej. Baileys -> Meta) y
    # el historial debe reflejar con que servicio se atendio originalmente.
    proveedor_atencion = models.CharField(
        'Proveedor de atencion', max_length=20, choices=PROVEEDORES_SESION,
        blank=True, default='', db_index=True,
        help_text='Servicio con el que se atendio esta conversacion (baileys/meta/etc). Se congela al crearla.'
    )

    # Reconexión por plantilla. Cuando un agente envía una plantilla Meta a una
    # conversación finalizada, esta NO se reactiva de inmediato: queda en estado 1
    # marcada como sonda (pendiente_reconexion=True) hasta que el cliente responda.
    # Al responder, el webhook REABRE esta misma conversación (ver
    # obtener_o_crear_activa) y la marca reconectada=True — así el historial
    # conserva las plantillas enviadas y el asesor asignado. Los campos
    # iniciada_por_plantilla/conv_origen quedan para datos históricos del flujo
    # anterior (que creaba una conversación nueva enlazada).
    pendiente_reconexion = models.BooleanField('Pendiente de reconexión', default=False, db_index=True)
    reconectada = models.BooleanField('Reconectada', default=False)
    iniciada_por_plantilla = models.BooleanField('Iniciada por plantilla', default=False)
    # Nudge de reconexión en conversaciones ABIERTAS (texto libre, distinto de la
    # sonda por plantilla de arriba). El cron horario lo pone en True al enviar el
    # mensaje_reconexion de la sesión; se resetea a False cuando el cliente vuelve
    # a escribir (procesar_mensaje), de modo que solo se envía un nudge por silencio.
    reconexion_enviada = models.BooleanField('Reconexión enviada', default=False, db_index=True)
    # Sesiones con bot tradicional/híbrido: el agente envió una plantilla Meta a
    # una conversación CADUCADA (ventana 24h vencida) para reengancharla. Se marca
    # True al enviar la plantilla; cuando el cliente responde, el webhook
    # (procesar_mensaje) reinicia el flujo del bot desde nodo_inicio y limpia el
    # flag. Distingue este caso del bot pausado a mano por un asesor humano.
    reiniciar_flujo_al_responder = models.BooleanField('Reiniciar flujo al responder', default=False, db_index=True)
    conv_origen = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reconexiones', verbose_name='Conversación de origen',
    )
    agradece_mensaje_id = models.BigIntegerField(
        'Mensaje del cliente clasificado (cierre por agradecimiento)', null=True, blank=True,
        help_text='Id del último mensaje del cliente que ya clasificó la IA; nunca se vuelve a clasificar.'
    )
    agradece_veredicto = models.CharField(
        'Veredicto del cierre por agradecimiento', max_length=10, blank=True, default='',
        help_text='agradece, no, sin_ia o fallo, para el mensaje de agradece_mensaje_id.'
    )
    agradece_mantener_id = models.BigIntegerField(
        'Mantener abierta hasta otro mensaje', null=True, blank=True,
        help_text='Id del mensaje del cliente por el que alguien pidió mantenerla abierta.'
    )
    agradece_cierre_en = models.DateTimeField(
        'Cierre automático por agradecimiento iniciado', null=True, blank=True,
        help_text='Se marca bajo bloqueo antes de cerrar; si ya estaba marcada, el reintento no reenvía la despedida.'
    )
    agradece_reintentar_en = models.DateTimeField(
        'Reintentar la clasificación desde', null=True, blank=True,
        help_text='Si la IA no pudo clasificar el mensaje (veredicto fallo), no se vuelve a intentar antes de esta hora.'
    )

    class Meta:
        verbose_name = 'Conversación WhatsApp'
        verbose_name_plural = 'Conversaciones WhatsApp'
        ordering = ['-order']

    def get_estado_color(self):
        if self.estado == 0:
            return 'success'
        elif self.estado == 1:
            return 'danger'
        return 'default'

    def get_estado_color_conversacion(self):
        if self.conversacion_finalizada:
            return 'danger'
        return 'success'

    def get_sentimiento_emoji(self):
        return SENTIMIENTO_EMOJI.get(self.sentimiento, '')

    def get_sentimiento_color(self):
        return SENTIMIENTO_COLOR.get(self.sentimiento, 'secondary')

    def get_sentimiento_display_full(self):
        emoji = self.get_sentimiento_emoji()
        label = dict(SENTIMIENTO_CHOICES).get(self.sentimiento, '')
        score = f' ({self.puntuacion_sentimiento}/10)' if self.puntuacion_sentimiento else ''
        return f'{emoji} {label}{score}' if label else '—'

    def get_estado_color_clasificacion(self):
        if self.clasificacion == 0:
            return 'secondary'
        elif self.clasificacion == 1:
            return 'info'
        elif self.clasificacion == 2:
            return 'warning'
        elif self.clasificacion == 3:
            return 'primary'
        elif self.clasificacion == 4:
            return 'success'
        elif self.clasificacion == 5:
            return 'danger'
        return 'secondary'

    def traer_ultimo_mensaje(self):
        return self.mensajes.last()

    # Por debajo de esto no hay conversación que resumir: un "hola" suelto o un
    # mensaje que nadie contestó. Resumirlos gastaba tokens para producir una
    # línea sin valor, y esas líneas después ensucian el RAG del agente.
    MIN_MENSAJES_PARA_RESUMIR = 3

    # Marca de "no hay nada que resumir acá". A diferencia de un fallo, esto no
    # se reintenta: la conversación no va a crecer.
    SIN_CONTENIDO = 'CONVERSACION SIN CONTENIDO'

    def resumir_conversacion(self):
        """Corre `_resumir_conversacion` con el permiso de la IA de la plataforma de la cuenta del agente
        (`ia_disponible.autorizar`, canal de mensajes): se llama al cerrar la conversación desde una vista, un webhook o
        el cron, y en ningún caso usa la clave de la plataforma sin pasar por el control único."""
        from crm import ia_disponible
        agente = getattr(getattr(getattr(self, 'contacto', None), 'sesion', None), 'agente_ia', None)
        with ia_disponible.autorizar(getattr(agente, 'perfil_id', None), canal=ia_disponible.CANAL_MENSAJES):
            return self._resumir_conversacion()

    def _resumir_conversacion(self):
        """Genera sentimiento + resumen de la conversación cerrada.

        Idempotente: si ya hay resumen no hace nada.

        **Un fallo NO deja marca.** Antes se escribía 'SIN RESUMEN' cuando algo
        salía mal, y como el guard de entrada es `if not self.resumen_conversacion`,
        esa marca volvía la conversación imposible de resumir para siempre. Un
        error transitorio de la API la mataba definitivamente: 395 de 951
        conversaciones cerradas quedaron así, y el cron que alimenta el RAG se
        quedó sin material del que aprender. Ahora un fallo deja el campo vacío
        y queda elegible para el próximo intento.
        """
        session = self.contacto.sesion
        if self.resumen_conversacion or not session.agente_ia:
            return

        agente = session.agente_ia
        # Solo keys activas. `apikey.all()` incluía las dadas de baja y las
        # borradas, así que el primer intento se gastaba en una key muerta.
        from agents_ai.providers.capacidades import solo_chat
        keys = list(solo_chat(agente.apikey.filter(estado=True, status=True)).order_by('-es_default', 'id'))
        if not keys:
            logger.info('Conversación %s sin resumen: el agente "%s" no tiene key activa.',
                        self.id, agente.nombre)
            return

        if self.mensajes.count() < self.MIN_MENSAJES_PARA_RESUMIR:
            self.resumen_conversacion = self.SIN_CONTENIDO
            super().save()
            return

        if True:
            for apikey in keys:
                try:
                    consultor = AgenteResumidor(
                        provider=apikey.proveedor, apikey=apikey.descripcion, conversacion=self,
                        apikey_obj=apikey, agente_obj=agente,
                    )
                    analisis = consultor.analizar_sentimiento()
                    # Guardar sentimiento
                    if analisis.get('sentimiento'):
                        self.sentimiento = analisis['sentimiento']
                        self.puntuacion_sentimiento = analisis.get('puntuacion')
                    # Usar el resumen extendido del análisis si lo tiene, o pedir uno aparte
                    resumen_analisis = analisis.get('resumen', '')
                    if resumen_analisis:
                        self.resumen_conversacion = resumen_analisis
                    else:
                        self.resumen_conversacion = consultor.resumir()
                    # Consolidar aprendizaje: el resumen de la conversación cerrada
                    # se indexa en la memoria RAG del agente — reutiliza el resumen
                    # ya generado, solo cuesta 1 embedding (cero tokens LLM extra).
                    try:
                        # memoria_rag_activa puede venir en NULL = "heredar del
                        # Centro de IA"; resolver la cascada en vez de leer el
                        # campo, que en NULL sería falsy y apagaría la memoria.
                        from crm.ia_config import parametro as _parametro_ia
                        if self.resumen_conversacion and _parametro_ia('memoria_rag_activa', agente=agente):
                            from agents_ai.providers import get_provider
                            from agents_ai.memoria.rag_conversaciones import guardar_conocimiento
                            _emb = get_provider(apikey.proveedor).get_embeddings(
                                apikey.descripcion,
                                base_url=(getattr(apikey, 'base_url', '') or None),
                            )
                            guardar_conocimiento(
                                agente.id, _emb, self.resumen_conversacion,
                                origen='resumen_conversacion', conversacion_id=str(self.id),
                            )
                    except Exception:
                        pass
                except Exception as ex:
                    # Antes esto se tragaba en silencio y el motivo se perdía.
                    logger.warning(
                        'No se pudo resumir la conversación %s con la key %s (%s): %s',
                        self.id, apikey.id, apikey.get_proveedor_display(), ex,
                    )
                    continue
                break
            if not self.resumen_conversacion:
                # Se deja vacío a propósito para poder reintentar más adelante.
                logger.warning('Conversación %s quedó sin resumen: fallaron las %d key(s) activas.',
                               self.id, len(keys))
                return
            super().save()

    def get_foto_gris(self):
        try:
            if not self.contacto.contacto_foto:
                return foto_inicial_gris(self.contacto.contacto_nombre)
            return self.contacto.contacto_foto
        except Exception:
            return "/static/foto_defaultd.png"

    def get_estado_color(self):
        if self.contacto.estado == 'activo':
            return 'success'
        elif self.contacto.estado == 'cerrado':
            return 'danger'
        return 'default'

    def get_estado_color_conversacion(self):
        if self.estado == 'activo':
            return 'success'
        elif self.estado == 'cerrado':
            return 'danger'
        return 'default'

    def numero_telefono(self):
        return self.contacto.numero_telefono

    def num_mensajes(self):
        return self.mensajes.count()

    @cached_property
    def mensajes_no_leidos(self):
        # Mensajes entrantes del contacto aun sin marcar como leidos. Se usa
        # en el listado solo para conversaciones abiertas; las finalizadas
        # no muestran badge (no hay "pendiente" que atender).
        # Si el queryset del listado ya anotó `_no_leidos_ann` (Count por SQL),
        # lo usamos y evitamos una query COUNT por cada tarjeta (N+1 en el inbox).
        ann = getattr(self, '_no_leidos_ann', None)
        if ann is not None:
            return ann
        return self.mensajes.filter(leido=False, remitente=self.contacto_numero).count()

    @cached_property
    def sesion(self):
        return self.contacto.sesion

    @cached_property
    def sesion_id(self):
        return self.contacto.sesion_id

    @cached_property
    def proveedor_efectivo(self):
        """Proveedor con el que se atendio la conversacion.
        Usa el snapshot `proveedor_atencion` si esta seteado (conversaciones
        nuevas); si no, cae al proveedor actual de la sesion (conversaciones
        anteriores a la migracion). Siempre preferir este helper sobre
        `sesion.proveedor` para renderizar badges — no cambia aunque la
        sesion migre de transporte despues."""
        return self.proveedor_atencion or getattr(self.sesion, 'proveedor', '') or ''

    @property
    def atendida_por_meta(self):
        return self.proveedor_efectivo == 'meta'

    @property
    def atendida_por_baileys(self):
        return self.proveedor_efectivo == 'baileys'

    @property
    def atendida_por_instagram(self):
        return self.proveedor_efectivo == 'instagram'

    @property
    def atendida_por_messenger(self):
        return self.proveedor_efectivo == 'messenger'

    @property
    def atendida_por_tiktok(self):
        return self.proveedor_efectivo == 'tiktok'

    @cached_property
    def vence_meta_en(self):
        if not self.atendida_por_meta:
            return None
        sesion = getattr(self, 'sesion', None)
        if not sesion:
            return None
        ultimo_entrante = (
            self.mensajes
            .exclude(remitente=sesion.numero)
            .order_by('-fecha')
            .first()
        )
        if not ultimo_entrante or not ultimo_entrante.fecha:
            return None
        return ultimo_entrante.fecha + relativedelta(hours=24)

    @cached_property
    def vence_meta_expirada(self):
        vence = self.vence_meta_en
        return bool(vence and timezone.now() > vence)

    @cached_property
    def from_number(self):
        return self.contacto.from_number

    @cached_property
    def contacto_numero(self):
        return self.contacto.contacto_numero

    @cached_property
    def contacto_nombre(self):
        return self.contacto.contacto_nombre

    @cached_property
    def contacto_foto(self):
        return self.contacto.contacto_foto

    @cached_property
    def estado(self):
        return self.contacto.estado

    @cached_property
    def ultimo_mensaje(self):
        return self.contacto.ultimo_mensaje

    @cached_property
    def fecha_ultimo_mensaje(self):
        return self.contacto.fecha_ultimo_mensaje

    def __str__(self):
        return f"Conversación con {self.contacto}"

    def save(self, *args, **kwargs):
        if self.contacto.fecha_ultimo_mensaje:
            self.order = int(round(self.contacto.fecha_ultimo_mensaje.timestamp(), 0))
        if not self.fecha_hora_expira:
            # min_sesion=0 o canal social (Messenger/TikTok) → sin cierre
            # automático: se respeta el NULL. El backfill incondicional anterior
            # ponía now()+0min = ya expirada — la conversación nacía invisible
            # para el inbox (sin_expirar) sin estar cerrada.
            _min_sesion = int(getattr(self.contacto.sesion, 'min_sesion', None) or 0)
            _proveedor = getattr(self.contacto.sesion, 'proveedor', '') or ''
            if _min_sesion > 0 and _proveedor not in ('messenger', 'tiktok'):
                self.fecha_hora_expira = timezone.now() + relativedelta(minutes=_min_sesion)
        if not self.hashed_id:
            self.hashed_id = get_encrypt(self.id)[1]
        super().save(*args, **kwargs)

    def cerrar(self, *, enviar_despedida=True, respetar_asignacion_humana=False,
               respetar_bloqueo_cierre=False):
        """
        Cierra la conversación de forma unificada (manual y cronjob).

        Pasos:
          1. resumir_conversacion() — sentimiento + resumen vía IA (idempotente).
          2. Registra fecha_fin_conversacion y duracion_conversacion.
          3. Si enviar_despedida: ejecuta ReglaFinConversacion o, en su defecto,
             envía el mensaje_despedida clásico de la sesión. Crea
             MensajeWhatsApp local + TrazaMensajeIA para que el envío quede
             en el historial de la conversación y en /whatsapp/trazas/.
          4. Marca despedida_enviado=True (si se envió algo),
             conversacion_finalizada=True y estado_conversacion=1.
          5. Siempre deja una traza 'fin_conversacion' indicando qué pasó
             con la despedida (enviada / fallida / omitida).

        Comportamiento ante fallo de envío: NO bloquea el cierre. Logueamos
        la falla y cerramos igual — la conversación queda cerrada, y el
        operador puede ver en las trazas por qué la despedida no llegó.

        Flags:
          enviar_despedida: si False, no envía mensaje al cliente.
          respetar_asignacion_humana: si True y hay asignado_a, no cierra.
          respetar_bloqueo_cierre: si True y bloquear_cierre=True con ai_activo=False,
                                   no cierra.

        Return: True si se cerró, False si fue saltado o ya estaba cerrada.
        """
        import logging as _logging
        from crm.acciones_fin import ejecutar_acciones_fin
        from crm.models import ReglaFinConversacion
        from whatsapp.services import get_whatsapp_service

        _log = _logging.getLogger(__name__)

        if self.conversacion_finalizada:
            return False
        if respetar_asignacion_humana and self.asignado_a_id:
            return False
        if respetar_bloqueo_cierre and self.bloquear_cierre and not self.ai_activo:
            return False

        sesion = self.contacto.sesion

        self.resumir_conversacion()

        ahora = timezone.now()
        self.fecha_fin_conversacion = ahora
        if self.fecha_registro:
            self.duracion_conversacion = ahora - self.fecha_registro

        # Estado del flujo de despedida (para la traza final).
        despedida_estado = 'omitida'   # omitida | enviada | fallida
        despedida_detalle = ''
        despedida_error = ''

        if enviar_despedida:
            regla = ReglaFinConversacion.para_sesion(sesion)
            if regla:
                agente_ia = getattr(sesion, 'agente_ia', None)
                contexto = {
                    'nombre_contacto': self.contacto.contacto_nombre or self.contacto.from_number,
                    'numero': self.contacto.from_number,
                    'sesion': getattr(sesion, 'nombre', str(sesion)),
                    'sesion_id': sesion.session_id,
                    'resumen': self.resumen_conversacion or '',
                    'agente': agente_ia.nombre if agente_ia else '',
                }
                try:
                    ejecutar_acciones_fin(regla, contexto)
                    self.despedida_enviado = True
                    type(self).objects.filter(pk=self.pk).update(despedida_enviado=True)
                    despedida_estado = 'enviada'
                    despedida_detalle = f'regla_id={regla.id} acciones_ejecutadas'
                except Exception as ex:
                    _log.exception("ReglaFinConversacion fallo en cerrar()")
                    despedida_estado = 'fallida'
                    despedida_error = f'regla_id={regla.id}: {ex}'

            elif getattr(sesion, 'mensaje_despedida', None):
                texto_despedida = sesion.mensaje_despedida
                try:
                    resultado = get_whatsapp_service(sesion).send_text_message(
                        sesion.session_id,
                        self.contacto.from_number,
                        texto_despedida,
                        conversacion_id=self.id,
                        simularEscritura=True,
                    )
                except Exception as ex:
                    resultado = {'success': False, 'error': str(ex)}

                if resultado.get('success'):
                    self.despedida_enviado = True
                    type(self).objects.filter(pk=self.pk).update(despedida_enviado=True)
                    despedida_estado = 'enviada'
                    despedida_detalle = f"message_id={resultado.get('message_id', '')}"
                    # Crear MensajeWhatsApp local para que aparezca en el
                    # historial de la conversación. Para Meta es la única
                    # vía (no hay webhook que lo cree). Para Baileys, Node
                    # podría emitir message_sent — usamos
                    # mensaje_id_externo único para que el handler ignore
                    # el duplicado si llega después.
                    try:
                        msg_id_ext = resultado.get('message_id') or ''
                        ya_existe = (
                            msg_id_ext
                            and MensajeWhatsApp.objects
                                .filter(conversacion=self, mensaje_id_externo=msg_id_ext)
                                .exists()
                        )
                        if not ya_existe:
                            MensajeWhatsApp.objects.create(
                                conversacion=self,
                                remitente=sesion.numero or '',
                                mensaje=texto_despedida,
                                tipo='texto',
                                fecha=timezone.now(),
                                leido=True,
                                fecha_leido=timezone.now(),
                                es_automatico=True,
                                ia_generado=False,
                                mensaje_id_externo=msg_id_ext,
                                estado_envio='enviado',
                            )
                    except Exception:
                        _log.exception("No pude persistir MensajeWhatsApp de despedida")
                else:
                    despedida_estado = 'fallida'
                    despedida_error = str(resultado.get('error', 'Error desconocido'))[:500]
                    _log.warning(
                        "Despedida no enviada para conv=%s sesion=%s: %s",
                        self.id, sesion.session_id, despedida_error,
                    )
            else:
                despedida_detalle = 'sin regla y sin mensaje_despedida configurado'

        # Cerrar SIEMPRE — no bloqueamos por fallo de envío. La traza
        # registra qué pasó para que el operador pueda revisar.
        self.conversacion_finalizada = True
        self.estado_conversacion = 1
        # El handoff del flujo termina con la conversación (Messenger y TikTok
        # reabren esta misma conversación y la heredarían muda).
        try:
            from crm.motor_flujo_chatbot import liberar_handoff
            liberar_handoff(self)
        except Exception:
            _log.exception("No pude liberar el handoff del flujo conv=%s", self.id)

        self.save(update_fields=[
            'despedida_enviado',
            'conversacion_finalizada',
            'estado_conversacion',
            'fecha_fin_conversacion',
            'duracion_conversacion',
        ])

        # Traza final — visible en /whatsapp/trazas/ filtrando por
        # etapa=fin_conversacion. Imprescindible para que el operador
        # pueda diagnosticar por qué un cliente no recibió despedida.
        try:
            partes = [f'estado_despedida={despedida_estado}']
            if not enviar_despedida:
                partes.append('flag_enviar_despedida=False')
            if despedida_detalle:
                partes.append(despedida_detalle)
            if despedida_error:
                partes.append(f'error={despedida_error}')
            partes.append(f'transporte={getattr(sesion, "proveedor", "?")}')
            nivel = 'error' if despedida_estado == 'fallida' else (
                'success' if despedida_estado == 'enviada' else 'info'
            )
            TrazaMensajeIA.objects.create(
                sesion=sesion,
                conversacion=self,
                numero=self.contacto.from_number or '',
                etapa='fin_conversacion',
                nivel=nivel,
                detalle=' | '.join(partes)[:4000],
            )
        except Exception:
            _log.exception("No pude registrar traza fin_conversacion")

        # Automatizaciones: cerrar una conversación es el gancho natural para
        # encuestas de satisfacción o pedidos de reseña. `disparar` solo encola;
        # el cron ejecuta, así que un fallo acá no puede impedir el cierre.
        try:
            from automatizacion.motor import disparar
            from automatizacion.models import EVENTO_CONVERSACION_FINALIZADA
            disparar(EVENTO_CONVERSACION_FINALIZADA, {
                'conversacion_id': self.id,
                'contacto_id': self.contacto_id,
                'contacto_nombre': getattr(self.contacto, 'contacto_nombre', '') or '',
                'numero': getattr(self.contacto, 'contacto_numero', '') or '',
                'sesion_id': getattr(sesion, 'id', None),
                'clasificacion': self.clasificacion,
                'estado_atencion': self.estado_atencion,
            }, usuario=getattr(sesion, 'usuario_id', None))
        except Exception:
            _log.exception("No pude disparar las automatizaciones de fin_conversacion")

        return True

    @classmethod
    def obtener_o_crear_activa(cls, contacto):
        """
        Devuelve (conversacion, created). Busca una conversación activa del
        contacto (no expirada, no finalizada, estado 0); si no existe, crea
        una nueva con fecha_hora_expira según session.min_sesion.

        Concurrencia: dos mensajes del mismo contacto llegando en paralelo
        (ráfaga del cliente, reintento del webhook) pasaban ambos el filter()
        y creaban DOS conversaciones. Se serializa con select_for_update
        sobre la fila del Contacto — el segundo request espera al primero y
        ya encuentra la conversación creada.
        """
        from django.db import transaction

        with transaction.atomic():
            contacto_bloqueado = (
                type(contacto).objects.select_for_update().filter(pk=contacto.pk).first()
            )
            if contacto_bloqueado is None:
                contacto_bloqueado = contacto
            conv = cls.objects.sin_expirar.filter(contacto=contacto).first()
            if conv:
                return conv, False
            # min_sesion == 0 → SIN cierre automático: la conversación solo la
            # termina el usuario (fecha_hora_expira=None nunca matchea el cron
            # de cierre ni la anotación `expirado`). min_sesion > 0 mantiene la
            # ventana de inactividad clásica.
            min_sesion = int(getattr(contacto.sesion, 'min_sesion', None) or 0)
            # Messenger/TikTok: el asesor finaliza a mano (ver reopen abajo) —
            # nunca expiran por inactividad aunque la sesión tenga min_sesion.
            # Con expira seteada quedaban en limbo: `sin_expirar` las oculta
            # del inbox pero siguen abiertas (badge N, lista vacía).
            if (getattr(contacto.sesion, 'proveedor', '') or '') in ('messenger', 'tiktok'):
                min_sesion = 0
            expira = (timezone.now() + relativedelta(minutes=min_sesion)) if min_sesion > 0 else None
            # Conversación abierta pero con la ventana vencida y que el cron
            # AÚN no cerró: el cliente volvió a escribir antes de la despedida
            # → es la misma conversación. Se reusa y se renueva la ventana en
            # vez de abrir una duplicada (quedaban dos abiertas en el inbox).
            conv = (
                cls.objects
                .filter(contacto=contacto, estado_conversacion=0,
                        conversacion_finalizada=False, status=True)
                .order_by('-id')
                .first()
            )
            if conv:
                conv.fecha_hora_expira = expira
                conv.save(update_fields=['fecha_hora_expira'])
                return conv, False
            proveedor_snapshot = getattr(contacto.sesion, 'proveedor', '') or ''
            # Si el contacto tiene una sonda de reconexión pendiente (plantilla
            # enviada a una conversación finalizada), NO se crea una conversación
            # nueva: se REABRE esa misma conversación para conservar el historial
            # (incluida la plantilla enviada) y al asesor que la atendía.
            pendiente = (
                cls.objects
                .filter(contacto=contacto, estado_conversacion=1,
                        pendiente_reconexion=True, reconectada=False)
                .order_by('-fecha_fin_conversacion', '-id')
                .first()
            )
            if pendiente:
                pendiente.estado_conversacion = 0
                pendiente.conversacion_finalizada = False
                pendiente.fecha_fin_conversacion = None
                pendiente.despedida_enviado = False
                pendiente.duracion_conversacion = None
                pendiente.fecha_hora_expira = expira
                pendiente.pendiente_reconexion = False
                pendiente.reconectada = True
                pendiente.save(update_fields=[
                    'estado_conversacion', 'conversacion_finalizada',
                    'fecha_fin_conversacion', 'despedida_enviado',
                    'duracion_conversacion', 'fecha_hora_expira',
                    'pendiente_reconexion', 'reconectada',
                ])
                return pendiente, False
            # Messenger y TikTok no manejan "pendientes de reconexión": el
            # asesor finaliza a mano y, si el cliente vuelve a escribir, se
            # REABRE la última conversación finalizada (un solo hilo por
            # contacto, como en la app nativa) en vez de crear una nueva.
            if proveedor_snapshot in ('messenger', 'tiktok'):
                finalizada = (
                    cls.objects
                    .filter(contacto=contacto, estado_conversacion=1, status=True)
                    .order_by('-fecha_fin_conversacion', '-id')
                    .first()
                )
                if finalizada:
                    finalizada.estado_conversacion = 0
                    finalizada.conversacion_finalizada = False
                    finalizada.fecha_fin_conversacion = None
                    finalizada.despedida_enviado = False
                    finalizada.duracion_conversacion = None
                    finalizada.fecha_hora_expira = expira
                    finalizada.save(update_fields=[
                        'estado_conversacion', 'conversacion_finalizada',
                        'fecha_fin_conversacion', 'despedida_enviado',
                        'duracion_conversacion', 'fecha_hora_expira',
                    ])
                    return finalizada, False
            conv = cls.objects.create(
                contacto=contacto,
                fecha_hora_expira=expira,
                proveedor_atencion=proveedor_snapshot,
            )
            return conv, True


TIPO_MENSAJE_CHOICES = (
    ('texto', 'Texto'),
    ('imagen', 'Imagen'),
    ('audio', 'Audio'),
    ('video', 'Video'),
    ('documento', 'Documento'),
    ('ubicacion', 'Ubicación'),
    ('contacto', 'Contacto'),
    ('sticker', 'Sticker'),
    ('archivo', 'Archivo')
)


class MensajeWhatsApp(ModeloBase):
    conversacion = models.ForeignKey(ConversacionWhatsApp, on_delete=models.CASCADE, related_name='mensajes')
    remitente = models.CharField(max_length=50)  # Número de teléfono del remitente
    mensaje = models.TextField()
    mensaje_original = models.TextField(blank=True, null=True)  # Para guardar el mensaje original en caso de edición
    tipo = models.CharField(max_length=20, choices=TIPO_MENSAJE_CHOICES, default='texto')
    archivo_url = models.URLField(blank=True, null=True)
    archivo = models.FileField('Archivo', upload_to='whatsapp_media/', blank=True, null=True, max_length=10000)
    fecha = models.DateTimeField()
    leido = models.BooleanField(default=False)
    fecha_leido = models.DateTimeField(blank=True, null=True)

    # Campos para mensajes eliminados
    eliminado = models.BooleanField(default=False)
    fecha_eliminacion = models.DateTimeField(blank=True, null=True)

    # Campos para mensajes editados
    editado = models.BooleanField(default=False)
    fecha_edicion = models.DateTimeField(blank=True, null=True)

    # Para mensajes enviados por el sistema
    es_automatico = models.BooleanField(default=False, verbose_name='¿Enviado automáticamente?')
    ia_generado = models.BooleanField(default=False, verbose_name='¿Generado por IA?')
    agente = models.ForeignKey(
        'autenticacion.Usuario', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='mensajes_enviados', verbose_name='Agente que respondió'
    )

    # ID externo del mensaje (para poder identificarlo cuando se elimina o edita)
    mensaje_id_externo = models.CharField(max_length=255, blank=True, null=True)

    # Estado de envío (salientes). Meta lo actualiza via ACK webhook;
    # Baileys puede hacerlo si alguna vez exponemos message_ack del Node.
    # Vacío '' = no aplica (mensaje entrante del cliente).
    ESTADO_ENVIO_CHOICES = (
        ('pendiente', 'Pendiente'),
        ('enviado',   'Enviado'),
        ('entregado', 'Entregado'),
        ('leido',     'Leído'),
        ('fallido',   'Fallido'),
    )
    estado_envio = models.CharField(
        max_length=15, choices=ESTADO_ENVIO_CHOICES, default='', blank=True,
    )
    error_envio = models.TextField(blank=True, null=True)
    #IDIOMA
    language = models.CharField('Language', max_length=255, default='')

    @cached_property
    def get_archivo_url(self):
        return self.archivo and self.archivo.url or self.archivo_url or ''

    @cached_property
    def get_archivo_path(self):
        return self.archivo and self.archivo.path or os.path.join(MEDIA_ROOT, self.archivo_url) or ''

    class Meta:
        verbose_name = "Mensaje WhatsApp"
        verbose_name_plural = "Mensajes WhatsApp"
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.remitente}: {self.mensaje[:30]}"


class EstadisticasConversacion(ModeloBase):
    conversacion = models.OneToOneField(ConversacionWhatsApp, on_delete=models.CASCADE, related_name='estadisticas')
    total_mensajes = models.IntegerField(default=0)
    mensajes_cliente = models.IntegerField(default=0)
    mensajes_asesor = models.IntegerField(default=0)
    mensajes_automaticos = models.IntegerField(default=0)
    mensajes_ia = models.IntegerField(default=0)
    tiempo_primera_respuesta = models.DurationField(null=True, blank=True)
    tiempo_respuesta_promedio = models.DurationField(null=True, blank=True)
    ultima_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Estadísticas de conversación'
        verbose_name_plural = 'Estadísticas de conversaciones'

    def __str__(self):
        return f"Estadísticas: {self.conversacion}"


class HistorialAsignacion(models.Model):
    """Registro de cada vez que una conversación fue asignada a un agente."""
    conversacion = models.ForeignKey(
        ConversacionWhatsApp, on_delete=models.CASCADE, related_name='historial_asignaciones'
    )
    asignado_a = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='asignaciones_recibidas', verbose_name='Asignado a'
    )
    asignado_por = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='asignaciones_realizadas', verbose_name='Asignado por'
    )
    fecha = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de asignación')
    nota = models.TextField(blank=True, default='', verbose_name='Nota')

    class Meta:
        verbose_name = 'Historial de asignación'
        verbose_name_plural = 'Historial de asignaciones'
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.conversacion_id} → {self.asignado_a} ({self.fecha:%d/%m/%Y %H:%M})"


class MenuRapidoSesion(ModeloBase):
    """Menú de respuesta rápida configurable por sesión.

    El operador define menús reutilizables (ej. "Catálogo", "Horarios",
    "Pago"). Cuando está atendiendo una conversación, hace click en el chip
    del menú y se envía como Meta interactive button-list (≤3 botones) o
    interactive list (≤10 ítems). En Baileys cae a texto numerado.

    Cada `MenuRapidoSesion.opciones` es una lista de dicts:
        [{"etiqueta": "Ver precios", "valor": "ver_precios"}, ...]
    El `valor` es lo que llega como `button_reply.id` cuando el cliente toca.
    """
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='menus_rapidos', verbose_name='Sesión',
    )
    nombre = models.CharField('Nombre del menú', max_length=80,
                              help_text='Etiqueta del chip que ve el operador (ej. Catálogo, Horarios).')
    color = models.CharField('Color del chip', max_length=20, default='#16a34a',
                             help_text='Hex del badge en la barra (ej. #16a34a).')
    cuerpo = models.TextField('Cuerpo del mensaje', default='',
                              help_text='Texto que acompaña los botones (≤1024 chars en Meta).')
    header = models.CharField('Header (opcional)', max_length=60, blank=True, default='',
                              help_text='Línea superior del menú interactivo (≤60 chars Meta).')
    footer = models.CharField('Footer (opcional)', max_length=60, blank=True, default='',
                              help_text='Línea inferior del menú interactivo (≤60 chars Meta).')
    opciones = models.JSONField('Opciones (lista de botones)', default=list, blank=True,
                                help_text='[{"etiqueta": "Texto botón", "valor": "id_opt"}, ...]. Máx 10.')

    class Meta:
        verbose_name = 'Menú rápido de sesión'
        verbose_name_plural = 'Menús rápidos de sesión'
        ordering = ['nombre']

    def __str__(self):
        return f'{self.sesion_id} · {self.nombre}'


class RespuestaRapidaSesion(ModeloBase):
    """Mensaje de texto guardado y reutilizable por sesión.

    El operador registra respuestas frecuentes (ej. "Saludo inicial",
    "Datos de pago", "Horario de atención"). Mientras atiende una
    conversación, abre el panel de respuestas rápidas en el composer,
    elige una y su texto se carga en la caja de mensaje para editarlo
    antes de enviar. No se envía automáticamente.
    """
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='respuestas_rapidas', verbose_name='Sesión',
    )
    titulo = models.CharField('Título', max_length=80,
                              help_text='Nombre corto para identificar la respuesta (ej. Saludo inicial).')
    cuerpo = models.TextField('Mensaje', default='',
                              help_text='Texto que se cargará en la caja de mensaje para editar y enviar.')

    class Meta:
        verbose_name = 'Respuesta rápida de sesión'
        verbose_name_plural = 'Respuestas rápidas de sesión'
        ordering = ['titulo']

    def __str__(self):
        return f'{self.sesion_id} · {self.titulo}'


class RespuestaRapidaGlobal(ModeloBase):
    """Respuesta rápida reutilizable en TODAS las sesiones, invocable por /atajo.

    A diferencia de `RespuestaRapidaSesion` (atada a una sesión), estas viven
    a nivel plataforma. El operador escribe `/atajo ` en la caja de mensaje y
    el texto se expande para editarlo antes de enviar. No se envía solo.
    """
    atajo = models.CharField(
        'Atajo', max_length=40,
        help_text="Se invoca escribiendo /atajo en el chat (sin la barra). Ej: saludo, pago, horario."
    )
    titulo = models.CharField('Título', max_length=80,
                              help_text='Nombre corto para identificar la respuesta.')
    cuerpo = models.TextField('Mensaje', default='',
                              help_text='Texto que reemplaza al /atajo en la caja de mensaje.')

    class Meta:
        verbose_name = 'Respuesta rápida global'
        verbose_name_plural = 'Respuestas rápidas globales'
        ordering = ['atajo']

    def __str__(self):
        return f'/{self.atajo} — {self.titulo}'


class CampoPersonalizadoContacto(ModeloBase):
    """Definición de un campo personalizado para contactos (a nivel plataforma).

    Permite extender la ficha del contacto sin tocar el modelo. Cada definición
    genera un input en el formulario de contacto; el valor por contacto vive en
    `ValorCampoContacto`.
    """
    TIPOS = (
        ('texto', 'Texto'),
        ('numero', 'Número'),
        ('fecha', 'Fecha'),
        ('booleano', 'Sí / No'),
        ('opciones', 'Lista de opciones'),
    )
    nombre = models.CharField('Nombre / etiqueta', max_length=80)
    clave = models.SlugField('Clave interna', max_length=60, unique=True,
                             help_text='Identificador sin espacios (ej. cumpleanos, nivel_membresia).')
    tipo = models.CharField('Tipo', max_length=12, choices=TIPOS, default='texto')
    opciones = models.JSONField('Opciones', default=list, blank=True,
                                help_text='Solo para tipo "Lista de opciones": ["A","B","C"].')
    orden = models.PositiveSmallIntegerField('Orden', default=0)

    class Meta:
        verbose_name = 'Campo personalizado de contacto'
        verbose_name_plural = 'Campos personalizados de contacto'
        ordering = ['orden', 'nombre']

    def __str__(self):
        return f'{self.nombre} ({self.tipo})'


class ValorCampoContacto(ModeloBase):
    """Valor de un campo personalizado para un contacto concreto."""
    campo = models.ForeignKey(
        CampoPersonalizadoContacto, on_delete=models.CASCADE,
        related_name='valores', verbose_name='Campo',
    )
    contacto = models.ForeignKey(
        Contacto, on_delete=models.CASCADE,
        related_name='valores_personalizados', verbose_name='Contacto',
    )
    valor = models.TextField('Valor', blank=True, default='')

    class Meta:
        verbose_name = 'Valor de campo personalizado'
        verbose_name_plural = 'Valores de campos personalizados'

    def __str__(self):
        return f'{self.contacto_id} · {self.campo_id} = {self.valor[:30]}'


class MensajeWhatsAppProgramado(ModeloBase):
    contacto = models.ForeignKey(Contacto, on_delete=models.CASCADE, related_name='mensajes_programados')
    fecha = models.DateField(verbose_name='Fecha de envío programado', blank=True, null=True)
    hora = models.TimeField(verbose_name='Hora de envío programado', blank=True, null=True)
    mensaje = models.TextField(verbose_name='Mensaje a enviar', default='')
    archivo = models.FileField(upload_to='whatsapp_programados/', blank=True, null=True, verbose_name='Archivo adjunto')
    enviado = models.BooleanField(default=False, verbose_name='¿Enviado?')
    fecha_envio = models.DateTimeField(blank=True, null=True, verbose_name='Fecha y hora de envío')
    intentos = models.PositiveSmallIntegerField(
        default=0, verbose_name='Intentos de envío',
        help_text='Cantidad de envíos fallidos; al llegar al tope el cron deja de reintentar.'
    )
    enviado_por = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Enviado por'
    )

    @cached_property
    def sesion(self):
        return self.contacto.sesion

    @cached_property
    def from_number(self):
        return self.contacto.from_number

    def get_enviado(self):
        return 'text-success fa fa-circle-check' if self.enviado else 'text-danger fa fa-times-circle'

    def __str__(self):
        return f"Mensaje programado para {self.contacto.contacto_nombre} el {self.fecha} a las {self.hora}"

    class Meta:
        verbose_name = 'Mensaje WhatsApp Programado'
        verbose_name_plural = 'Mensajes WhatsApp Programados'


ETAPAS_TRAZA = (
    # Eventos del lado Django (pipeline IA)
    ('webhook_recibido',    'Webhook recibido'),
    ('mensaje_guardado',    'Mensaje guardado en BD'),
    ('ia_desactivada',      'IA desactivada (sin agente o sin API Keys)'),
    ('agente_asignado',     'Agente IA asignado'),
    ('llm_invocado',        'LLM invocado'),
    ('llm_respondio',       'LLM devolvio respuesta'),
    ('llm_error',           'Error invocando LLM'),
    ('mensaje_enviado',     'Respuesta enviada a WhatsApp'),
    ('envio_fallido',       'Envio a WhatsApp fallo'),
    ('sin_respuesta',       'Ningun API Key logro responder'),
    ('error_general',       'Error inesperado en el pipeline'),
    ('fin_conversacion',    'Fin de conversacion detectado'),
    # Eventos del lado Node.js (servicio WhatsApp)
    ('node_mensaje_entrante',  '[Node] Mensaje entrante de WhatsApp'),
    ('node_webhook_disparado', '[Node] Webhook disparado a Django'),
    ('node_envio_intento',     '[Node] Intento de envio a baileys'),
    ('node_envio_exito',       '[Node] Baileys confirmo el envio'),
    ('node_envio_error',       '[Node] Error en baileys al enviar'),
    ('node_ack_recibido',      '[Node] ACK de WhatsApp recibido'),
    ('node_socket_caido',      '[Node] Socket de sesion caido'),
    ('node_reconectando',      '[Node] Reconectando sesion'),
    ('node_rate_limited',      '[Node] Rate limit alcanzado'),
    # Eventos del webservice externo (/api/ia/consultar/)
    ('ws_request',      '[WS] Solicitud recibida'),
    ('ws_respuesta',    '[WS] Respuesta entregada'),
    ('ws_sin_agente',   '[WS] Agente no encontrado'),
    ('ws_error',        '[WS] Error procesando solicitud'),
    # Eventos del chatbot tradicional (motor de flujo)
    ('chatbot_ruteo',   '[Chatbot] Ruteo a departamento'),
    ('chatbot_http',    '[Chatbot] Llamada HTTP del flujo'),
    ('chatbot_funcion', '[Chatbot] Función del flujo'),
    ('chatbot_nodo',    '[Chatbot] Transición de nodo'),
    ('chatbot_error',   '[Chatbot] Error en el flujo'),
)

NIVELES_TRAZA = (
    ('info',    'Info'),
    ('warning', 'Advertencia'),
    ('error',   'Error'),
    ('success', 'Exito'),
)


class TrazaMensajeIA(models.Model):
    """Registro cronologico de cada paso del pipeline de respuesta IA, para diagnosticar
    por que un mensaje no genero respuesta del bot."""
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='trazas', verbose_name='Sesion'
    )
    apikey = models.ForeignKey(
        'crm.ApiKeyIA', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='trazas', verbose_name='Api Key / Token WS',
        help_text='Solo lo llena el pipeline del webservice externo.'
    )
    conversacion = models.ForeignKey(
        'whatsapp.ConversacionWhatsApp', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='trazas', verbose_name='Conversacion'
    )
    mensaje = models.ForeignKey(
        'whatsapp.MensajeWhatsApp', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='trazas', verbose_name='Mensaje'
    )
    numero = models.CharField(max_length=80, blank=True, null=True, db_index=True, verbose_name='Numero')
    etapa = models.CharField(max_length=30, choices=ETAPAS_TRAZA, db_index=True)
    nivel = models.CharField(max_length=10, choices=NIVELES_TRAZA, default='info', db_index=True)
    detalle = models.TextField(blank=True, null=True, verbose_name='Detalle / payload / error')
    latencia_ms = models.PositiveIntegerField(blank=True, null=True, verbose_name='Latencia (ms)')
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Traza de mensaje IA'
        verbose_name_plural = 'Trazas de mensajes IA'
        ordering = ['-fecha', '-id']
        indexes = [
            models.Index(fields=['numero', '-fecha']),
            models.Index(fields=['sesion', '-fecha']),
            models.Index(fields=['conversacion', '-fecha']),
            models.Index(fields=['apikey', '-fecha']),
        ]

    def __str__(self):
        return f"[{self.fecha:%Y-%m-%d %H:%M:%S}] {self.get_etapa_display()} ({self.nivel})"

    @property
    def icono(self):
        return {
            'webhook_recibido':  'fa-inbox',
            'mensaje_guardado':  'fa-database',
            'ia_desactivada':    'fa-robot',
            'agente_asignado':   'fa-user-gear',
            'llm_invocado':      'fa-microchip',
            'llm_respondio':     'fa-comment-dots',
            'llm_error':         'fa-triangle-exclamation',
            'mensaje_enviado':   'fa-paper-plane',
            'envio_fallido':     'fa-xmark',
            'sin_respuesta':     'fa-ban',
            'error_general':     'fa-bug',
            'fin_conversacion':  'fa-flag-checkered',
            'ws_request':        'fa-cloud-arrow-down',
            'ws_respuesta':      'fa-cloud-arrow-up',
            'ws_sin_agente':     'fa-user-slash',
            'ws_error':          'fa-plug-circle-xmark',
        }.get(self.etapa, 'fa-circle-info')

    @property
    def color(self):
        return {
            'info':    'primary',
            'success': 'success',
            'warning': 'warning',
            'error':   'danger',
        }.get(self.nivel, 'secondary')


# ============================================================================
# Modelos especificos de Baileys (WhatsApp Web)
# ============================================================================


class ConfigBaileys(ModeloBase):
    """Configuracion y estado runtime de una sesion Baileys (via Node.js).

    Existe solo cuando la sesion tiene proveedor='baileys'. Contiene los
    campos que antes vivian en SesionWhatsApp pero solo aplicaban al
    transporte Baileys."""
    sesion = models.OneToOneField(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='config_baileys', verbose_name='Sesión'
    )
    qr_code = models.TextField(
        blank=True, null=True, verbose_name='Código QR actual (Base64)'
    )
    whatsapp_id = models.CharField(
        max_length=250, default='', blank=True, verbose_name='WhatsApp ID'
    )
    desconectado_manualmente = models.BooleanField(
        default=False, verbose_name='Desconectado manualmente',
        help_text='True cuando el usuario desconectó la sesión a propósito. El cron no intentará reconectarla.'
    )
    contacts_list = models.TextField(
        default='[]', verbose_name='Lista de Contactos'
    )
    contacts_length = models.PositiveIntegerField(
        default=0, verbose_name='Cantidad de contactos'
    )
    foto = models.TextField(
        blank=True, null=True, verbose_name='Foto'
    )
    fecha_expira_inactivo = models.DateTimeField(
        default=default_expira_10_min, verbose_name='Fecha de expiración por inactividad'
    )
    error_mensaje = models.TextField(
        blank=True, null=True, verbose_name='Último error'
    )

    class Meta:
        verbose_name = 'Configuración Baileys'
        verbose_name_plural = 'Configuraciones Baileys'

    def __str__(self):
        return f"Baileys · {self.sesion.numero or self.sesion.session_id}"


# ============================================================================
# Modelos especificos de Meta Cloud API
# ============================================================================

QUALITY_RATING_META = (
    ('GREEN',   'Alta'),
    ('YELLOW',  'Media'),
    ('RED',     'Baja'),
    ('UNKNOWN', 'Desconocida'),
)

MESSAGING_LIMIT_TIER = (
    ('TIER_50',        '50 conversaciones/día'),
    ('TIER_250',       '250 conversaciones/día'),
    ('TIER_1K',        '1.000 conversaciones/día'),
    ('TIER_10K',       '10.000 conversaciones/día'),
    ('TIER_100K',      '100.000 conversaciones/día'),
    ('TIER_UNLIMITED', 'Ilimitado'),
)

ESTADO_CUENTA_META = (
    ('ACTIVE',      'Activa'),
    ('RESTRICTED',  'Restringida'),
    ('FLAGGED',     'Marcada'),
    ('DISABLED',    'Deshabilitada'),
    ('PENDING',     'Pendiente de revisión'),
)


class ConfigMeta(ModeloBase):
    """Configuracion Meta Cloud API por sesion. OneToOne con SesionWhatsApp.

    Existe solo cuando la sesion tiene proveedor='meta'. Contiene credenciales
    y metadata que solo aplica a este transporte."""
    sesion = models.OneToOneField(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='config_meta', verbose_name='Sesion'
    )

    # Identificadores Meta
    waba_id = models.CharField(
        max_length=100, db_index=True,
        verbose_name='WhatsApp Business Account ID',
        help_text='ID de la cuenta WABA en Meta. Una WABA puede contener varios numeros.'
    )
    phone_number_id = models.CharField(
        max_length=100, unique=True,
        verbose_name='Phone Number ID',
        help_text='ID del numero especifico en Meta. Usado como routing ID para enviar mensajes.'
    )
    business_account_id = models.CharField(
        max_length=100, blank=True, null=True,
        verbose_name='Business Account ID (opcional)'
    )
    display_phone_number = models.CharField(
        max_length=30, blank=True, null=True,
        verbose_name='Numero visible',
        help_text='Numero formateado tal como Meta lo muestra (+593 99 999 9999).'
    )
    verified_name = models.CharField(
        max_length=100, blank=True, null=True,
        verbose_name='Nombre verificado',
        help_text='Nombre del negocio verificado por Meta. Se sincroniza desde Graph.'
    )

    # Credenciales (cifradas en BD via Fernet — transparente en Python).
    # Las credenciales App-level (app_id, app_secret) viven en
    # seguridad.CredencialMetaApp (singleton por organizacion).
    access_token = EncryptedTextField(
        verbose_name='System User Access Token',
        help_text='Token long-lived emitido por Meta. Se guarda cifrado.'
    )

    # Webhook
    webhook_verify_token = models.CharField(
        max_length=60,
        verbose_name='Verify token del webhook',
        help_text='Token auto-generado que el cliente copia al configurar el webhook en Meta.'
    )
    webhook_verificado_en = models.DateTimeField(
        null=True, blank=True,
        verbose_name='Webhook verificado en'
    )

    # Estado reportado por Meta
    quality_rating = models.CharField(
        max_length=20, choices=QUALITY_RATING_META, default='UNKNOWN',
        verbose_name='Quality rating'
    )
    messaging_limit_tier = models.CharField(
        max_length=30, choices=MESSAGING_LIMIT_TIER, blank=True, null=True,
        verbose_name='Limite de mensajeria'
    )
    business_verification_status = models.CharField(
        max_length=30, blank=True, null=True,
        verbose_name='Estado de verificacion del negocio'
    )
    account_status = models.CharField(
        max_length=20, choices=ESTADO_CUENTA_META, default='ACTIVE',
        verbose_name='Estado de la cuenta',
        help_text='Reportado por los webhooks account_update / account_alerts. '
                  'ACTIVE mientras Meta no notifique restricción, marca o baneo.'
    )
    account_status_detalle = models.TextField(
        blank=True, null=True,
        verbose_name='Detalle del estado de la cuenta',
        help_text='Motivo/descripción que acompaña la última alerta o cambio de estado de la cuenta.'
    )
    quality_actualizada_en = models.DateTimeField(
        null=True, blank=True,
        verbose_name='Calidad actualizada en',
        help_text='Marca de tiempo de la última actualización de calidad recibida por webhook.'
    )

    # Foto de perfil (cache local). Meta no devuelve la foto en consultas
    # normales — la obtenemos solo cuando el operador la sube desde el panel.
    # Guardamos data: URL base64 para mostrarla en el avatar del card sin
    # depender de URLs de Meta (que pueden expirar). Mismo nombre `foto` que
    # ConfigBaileys.foto para mantener convención cross-transporte.
    foto = models.TextField(
        blank=True, null=True, verbose_name='Foto de perfil',
        help_text='Cache local (data URL base64) de la última foto subida. Vacío hasta que el operador suba una.'
    )

    # Auditoria
    ultima_sincronizacion = models.DateTimeField(null=True, blank=True)
    alta_manual = models.BooleanField(
        default=False,
        verbose_name='¿Alta manual (sin Embedded Signup)?',
        help_text='True si la sesión se conectó cargando los IDs a mano '
                  '(modo previo a Tech Provider). False si pasó por el popup OAuth.'
    )

    # Marketing API (anuncios Click-to-WhatsApp)
    ad_account_id = models.CharField(
        'Cuenta publicitaria (act_XXXX)', max_length=64, blank=True, default='',
        help_text='ID de la cuenta de anuncios de Meta (formato act_XXXXXXXX). '
                  'Necesario para traer nombres de campaña/anuncio y gasto vía Marketing API.'
    )
    ads_access_token = EncryptedTextField(
        'Token de anuncios (opcional)', blank=True, default='',
        help_text='Token con scope ads_read. Si se deja vacío se usa access_token '
                  '(siempre que ese token tenga permiso de anuncios).'
    )
    ads_ultima_sincronizacion = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Configuracion Meta'
        verbose_name_plural = 'Configuraciones Meta'

    def __str__(self):
        return f"Meta · WABA {self.waba_id} · {self.display_phone_number or self.phone_number_id}"


class AnuncioMetaCache(ModeloBase):
    """Caché de nombres de anuncio/campaña resueltos vía Marketing API.

    Evita pegarle a la Graph API en cada apertura de conversación o cada carga
    de Analytics: una vez resuelto un `ad_id`, guardamos sus nombres legibles y
    los reusamos hasta que se vuelvan a refrescar.
    """
    ad_id = models.CharField('Ad ID', max_length=100, unique=True, db_index=True)
    ad_name = models.CharField('Nombre del anuncio', max_length=300, blank=True, default='')
    adset_id = models.CharField('Adset ID', max_length=100, blank=True, default='')
    adset_name = models.CharField('Nombre del adset', max_length=300, blank=True, default='')
    campaign_id = models.CharField('Campaign ID', max_length=100, blank=True, default='', db_index=True)
    campaign_name = models.CharField('Nombre de la campaña', max_length=300, blank=True, default='')
    effective_status = models.CharField('Estado del anuncio', max_length=40, blank=True, default='')
    ultima_sync = models.DateTimeField('Última sincronización', null=True, blank=True)

    class Meta:
        verbose_name = 'Caché de anuncio Meta'
        verbose_name_plural = 'Caché de anuncios Meta'

    def __str__(self):
        return f'{self.ad_id} · {self.campaign_name or self.ad_name or "—"}'


CATEGORIAS_PLANTILLA = (
    ('UTILITY',        'Utilidad'),
    ('MARKETING',      'Marketing'),
    ('AUTHENTICATION', 'Autenticacion'),
)

ESTADOS_PLANTILLA_META = (
    ('BORRADOR',  'Borrador (no enviada a Meta)'),
    ('PENDING',   'Pendiente de aprobacion'),
    ('APPROVED',  'Aprobada'),
    ('REJECTED',  'Rechazada'),
    ('PAUSED',    'Pausada'),
    ('DISABLED',  'Deshabilitada'),
)

HEADER_TIPOS_PLANTILLA = (
    ('NONE',     'Sin encabezado'),
    ('TEXT',     'Texto'),
    ('IMAGE',    'Imagen'),
    ('VIDEO',    'Video'),
    ('DOCUMENT', 'Documento'),
)


class PlantillaWhatsApp(ModeloBase):
    """Plantilla de mensaje pre-aprobada por Meta.

    Necesaria para iniciar conversaciones fuera de la ventana de 24h o para
    enviar contenido promocional. Se administra via API de Meta y su estado
    se sincroniza con esta tabla."""
    config_meta = models.ForeignKey(
        ConfigMeta, on_delete=models.CASCADE,
        related_name='plantillas', verbose_name='Configuracion Meta'
    )

    # Identidad
    nombre = models.CharField(
        max_length=512,
        verbose_name='Nombre',
        help_text='Slug en minusculas con guiones bajos. Ej: confirmacion_cita.'
    )
    idioma = models.CharField(
        max_length=10, default='es',
        verbose_name='Idioma',
        help_text='Codigo ISO que espera Meta. Ej: es, es_MX, en_US.'
    )
    categoria = models.CharField(
        max_length=20, choices=CATEGORIAS_PLANTILLA,
        verbose_name='Categoria Meta'
    )

    # Contenido
    header_tipo = models.CharField(
        max_length=20, choices=HEADER_TIPOS_PLANTILLA, default='NONE',
        verbose_name='Tipo de encabezado'
    )
    header_contenido = models.TextField(
        blank=True, null=True,
        verbose_name='Contenido del encabezado',
        help_text='Texto con {{1}}, o URL de imagen/video/documento segun tipo.'
    )
    cuerpo = models.TextField(
        verbose_name='Cuerpo',
        help_text='Texto principal. Usa {{1}}, {{2}} para variables.'
    )
    footer = models.CharField(
        max_length=60, blank=True, null=True,
        verbose_name='Pie (opcional)'
    )
    botones_json = models.JSONField(
        default=list, blank=True,
        verbose_name='Botones',
        help_text='Lista de botones. Cada uno: {"type": "URL|QUICK_REPLY|PHONE_NUMBER", "text": "...", "url": "..."}'
    )
    variables_json = models.JSONField(
        default=list, blank=True,
        verbose_name='Variables',
        help_text='Metadata de cada placeholder. Ej: [{"nombre": "cliente", "ejemplo": "Hector"}]'
    )

    # Estado Meta
    id_meta = models.CharField(
        max_length=100, blank=True, null=True,
        verbose_name='ID en Meta',
        help_text='ID que devuelve Meta al crear la plantilla.'
    )
    estado_meta = models.CharField(
        max_length=20, choices=ESTADOS_PLANTILLA_META, default='BORRADOR',
        verbose_name='Estado en Meta'
    )
    motivo_rechazo = models.TextField(blank=True, null=True, verbose_name='Motivo de rechazo')
    fecha_aprobacion = models.DateTimeField(null=True, blank=True)
    ultima_sincronizacion = models.DateTimeField(null=True, blank=True)
    quality_score = models.CharField(
        max_length=20, choices=QUALITY_RATING_META, default='UNKNOWN',
        verbose_name='Calidad de la plantilla',
        help_text='Puntaje de calidad reportado por el webhook message_template_quality_update.'
    )

    # Uso
    veces_enviada = models.PositiveIntegerField(default=0, verbose_name='Veces enviada')
    ultimo_envio = models.DateTimeField(null=True, blank=True, verbose_name='Ultimo envio')

    class Meta:
        verbose_name = 'Plantilla WhatsApp'
        verbose_name_plural = 'Plantillas WhatsApp'
        unique_together = [('config_meta', 'nombre', 'idioma')]
        ordering = ['-fecha_modificacion', 'nombre']

    def __str__(self):
        return f"{self.nombre} ({self.idioma}) · {self.get_estado_meta_display()}"

    def save(self, *args, **kwargs):
        # Regla dura de Meta (error 2388299): el cuerpo no puede empezar ni
        # terminar con una variable {{N}}. Se corrige acá para que TODOS los
        # caminos (form manual, generador IA, editar con IA, confirmar lote)
        # queden cubiertos sin repetir la lógica.
        try:
            from agents_ai.ai_actions.plantillas_wa import ajustar_variables_extremos
            self.cuerpo = ajustar_variables_extremos(self.cuerpo or '')[:1024]
        except Exception:
            pass
        super().save(*args, **kwargs)

    @property
    def aprobada(self):
        return self.estado_meta == 'APPROVED'

    @property
    def color_estado(self):
        return {
            'BORRADOR': 'secondary',
            'PENDING':  'warning',
            'APPROVED': 'success',
            'REJECTED': 'danger',
            'PAUSED':   'info',
            'DISABLED': 'dark',
        }.get(self.estado_meta, 'secondary')


class TarifaPlantillaMeta(ModeloBase):
    pais = models.CharField(
        max_length=2, default='EC',
        verbose_name='Pais (ISO-3166 alpha-2)',
        help_text='Codigo ISO de 2 letras. Ej: EC, MX, CO, PE, US.'
    )
    categoria = models.CharField(
        max_length=20, choices=CATEGORIAS_PLANTILLA,
        verbose_name='Categoria Meta'
    )
    precio = models.DecimalField(
        max_digits=10, decimal_places=6,
        verbose_name='Precio por mensaje',
        help_text='Costo unitario por mensaje de plantilla. Ej: 0.0626 para Marketing en Ecuador.'
    )
    moneda = models.CharField(
        max_length=3, default='USD',
        verbose_name='Moneda',
        help_text='ISO-4217. Por defecto USD (Meta factura en USD).'
    )
    vigencia_desde = models.DateField(
        verbose_name='Vigente desde',
        help_text='Fecha desde la cual aplica este precio.'
    )
    vigencia_hasta = models.DateField(
        null=True, blank=True,
        verbose_name='Vigente hasta',
        help_text='Vacio = vigente indefinidamente. Se llena cuando Meta cambia precios.'
    )
    notas = models.TextField(
        blank=True, null=True,
        verbose_name='Notas',
        help_text='Observaciones internas sobre esta tarifa.'
    )

    class Meta:
        verbose_name = 'Tarifa Plantilla Meta'
        verbose_name_plural = 'Tarifas Plantillas Meta'
        ordering = ['pais', 'categoria', '-vigencia_desde']
        indexes = [
            models.Index(fields=['pais', 'categoria', 'vigencia_desde']),
        ]

    def __str__(self):
        return f"{self.pais} · {self.get_categoria_display()} · {self.precio} {self.moneda}"

    @staticmethod
    def vigente(pais, categoria, fecha=None):
        from datetime import date
        f = fecha or date.today()
        qs = TarifaPlantillaMeta.objects.filter(
            status=True, pais=pais, categoria=categoria,
            vigencia_desde__lte=f,
        ).filter(
            Q(vigencia_hasta__isnull=True) | Q(vigencia_hasta__gte=f)
        ).order_by('-vigencia_desde')
        return qs.first()


class EnvioPlantillaMeta(ModeloBase):
    """Registro de cada envío individual de una plantilla Meta.

    Permite trazabilidad (qué plantilla, a qué conversación, quién la envió)
    y control de consumo: `costo_estimado` se congela al momento del envío con
    la `TarifaPlantillaMeta` vigente para el país del destinatario, de modo que
    el gasto acumulado (p. ej. en reconexiones) se pueda sumar aunque las
    tarifas cambien después.
    """
    ORIGENES = (
        ('reconexion', 'Reconexión de finalizada'),
        ('chat', 'Chat abierto'),
        ('campana', 'Campaña'),
    )
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='envios_plantilla', verbose_name='Sesión',
    )
    conversacion = models.ForeignKey(
        ConversacionWhatsApp, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='envios_plantilla', verbose_name='Conversación',
    )
    plantilla = models.ForeignKey(
        PlantillaWhatsApp, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='envios', verbose_name='Plantilla',
    )
    mensaje = models.ForeignKey(
        MensajeWhatsApp, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='envios_plantilla', verbose_name='Mensaje',
    )
    agente = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='envios_plantilla', verbose_name='Agente',
    )
    plantilla_nombre = models.CharField('Nombre de plantilla', max_length=512, default='')
    categoria = models.CharField(
        'Categoría', max_length=20, choices=CATEGORIAS_PLANTILLA, default='MARKETING',
    )
    pais = models.CharField('País destino (ISO-2)', max_length=2, default='EC')
    costo_estimado = models.DecimalField(
        'Costo estimado', max_digits=10, decimal_places=6, null=True, blank=True,
        help_text='Tarifa vigente al momento del envío. Vacío si no había tarifa configurada.',
    )
    moneda = models.CharField('Moneda', max_length=3, default='USD')
    origen = models.CharField('Origen', max_length=15, choices=ORIGENES, default='reconexion', db_index=True)

    class Meta:
        verbose_name = 'Envío de plantilla Meta'
        verbose_name_plural = 'Envíos de plantillas Meta'
        ordering = ['-fecha_registro']

    def __str__(self):
        return f'{self.plantilla_nombre} → conv {self.conversacion_id} ({self.origen})'


class EventoReconexionSesion(ModeloBase):
    """Registra cada intento de reconexión automática de una sesión Baileys
    (cron `reconectar_sesiones.py`).

    Permite medir cuántas veces se cae y se reconecta la sesión de cada cliente
    — insumo para un SLA de estabilidad y, si se decide, para tarifar la
    reconexión del canal NO oficial (Baileys). Meta Cloud API no reconecta (no
    tiene socket persistente con Node), por eso este evento solo aplica a
    sesiones `proveedor='baileys'`.
    """
    RESULTADOS = (
        ('exito', 'Reenviada al servidor Node'),
        ('fallo', 'Falló la reconexión'),
    )
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='eventos_reconexion', verbose_name='Sesión',
    )
    resultado = models.CharField(
        'Resultado', max_length=10, choices=RESULTADOS, default='exito', db_index=True,
    )
    estado_previo = models.CharField('Estado previo', max_length=20, default='')
    requiere_qr = models.BooleanField('Requiere escaneo de QR', default=False)
    detalle = models.CharField('Detalle', max_length=500, default='', blank=True)

    class Meta:
        verbose_name = 'Evento de reconexión de sesión'
        verbose_name_plural = 'Eventos de reconexión de sesión'
        ordering = ['-fecha_registro']

    def __str__(self):
        return f'Reconexión sesión {self.sesion_id} ({self.resultado})'


class MetaWebhookHit(models.Model):
    """Auditoria de bajo nivel: cada request HTTP que toca /whatsapp/meta_webhook/.

    Diferencia con `EventoMetaRecibido`: este modelo guarda TODO hit (GET
    handshake, POST con JSON invalido, 401/403/404, etc.) ANTES de cualquier
    validacion. Sirve para diagnosticar por que Meta dice "Recent Activity OK"
    pero `EventoMetaRecibido` esta vacio (firma invalida, JSON malformado,
    etc.) o el inverso (Django nunca recibio porque proxy bloqueo).
    """
    DIRECCIONES = (('in', 'Entrante (Meta→nosotros)'), ('out', 'Saliente (nosotros→Meta)'))

    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    direccion = models.CharField(max_length=4, choices=DIRECCIONES, default='in', db_index=True)
    method = models.CharField(max_length=10, db_index=True)
    url = models.CharField(
        max_length=500, blank=True, default='',
        help_text='Solo outbound: URL Graph API contra la que pegamos.'
    )
    status_code = models.PositiveSmallIntegerField(default=0, db_index=True)
    ip = models.CharField(max_length=64, blank=True, default='')
    user_agent = models.CharField(max_length=256, blank=True, default='')
    query_string = models.CharField(max_length=512, blank=True, default='')
    signature_presente = models.BooleanField(default=False)
    body_length = models.PositiveIntegerField(default=0)
    body_preview = models.CharField(
        max_length=600, blank=True, default='',
        help_text='Primeros ~600 chars del body request.'
    )
    response_preview = models.CharField(
        max_length=600, blank=True, default='',
        help_text='Solo outbound: primeros ~600 chars de la respuesta de Meta.'
    )
    latencia_ms = models.PositiveIntegerField(
        null=True, blank=True,
        help_text='Solo outbound: ms hasta recibir respuesta de Meta.'
    )
    nota = models.CharField(
        max_length=200, blank=True, default='',
        help_text='Tipo de operacion (send_text, handshake, etc.).'
    )

    class Meta:
        verbose_name = 'Hit HTTP webhook Meta'
        verbose_name_plural = 'Hits HTTP webhook Meta'
        ordering = ['-fecha', '-id']
        indexes = [
            models.Index(fields=['direccion', '-fecha']),
            models.Index(fields=['method', '-fecha']),
            models.Index(fields=['status_code', '-fecha']),
        ]

    def __str__(self):
        return f"[{self.fecha:%Y-%m-%d %H:%M:%S}] {self.method} {self.status_code} {self.ip}"


class EventoMetaRecibido(ModeloBase):
    """Auditoria cruda de cada webhook que Meta envia a Django.

    Se guarda el payload completo para poder reprocesar o diagnosticar. Es el
    equivalente Meta de las trazas Baileys — pero del lado de la recepcion, no
    del pipeline IA."""
    config_meta = models.ForeignKey(
        ConfigMeta, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='eventos_recibidos',
        verbose_name='Configuracion Meta'
    )
    tipo_evento = models.CharField(
        max_length=50, db_index=True,
        verbose_name='Tipo de evento',
        help_text='Ej: messages, statuses, message_template_status_update.'
    )
    payload_json = models.JSONField(verbose_name='Payload crudo')
    firma_valida = models.BooleanField(
        default=False,
        verbose_name='Firma HMAC valida',
        help_text='True si X-Hub-Signature-256 coincide con app_secret.'
    )
    procesado = models.BooleanField(default=False, verbose_name='Procesado')
    error_procesamiento = models.TextField(blank=True, null=True)
    recibido_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Evento Meta recibido'
        verbose_name_plural = 'Eventos Meta recibidos'
        ordering = ['-recibido_en', '-id']
        indexes = [
            models.Index(fields=['tipo_evento', '-recibido_en']),
            models.Index(fields=['procesado', '-recibido_en']),
        ]

    def __str__(self):
        return f"[{self.recibido_en:%Y-%m-%d %H:%M:%S}] {self.tipo_evento}"


# ============================================================================
# CRM: Etiquetas (tags), Pipeline (Kanban), Horarios, Campañas
# ============================================================================

class EtiquetaContacto(ModeloBase):
    """Etiquetas libres aplicables a contactos para segmentación."""
    nombre = models.CharField('Nombre', max_length=80)
    color = models.CharField(
        'Color', max_length=20, default='#0d6efd',
        help_text='Color HEX para badge. Ej: #0d6efd'
    )
    descripcion = models.CharField('Descripción', max_length=255, blank=True, default='')

    class Meta:
        verbose_name = 'Etiqueta'
        verbose_name_plural = 'Etiquetas'
        ordering = ['nombre']
        constraints = [
            models.UniqueConstraint(
                fields=['usuario_creacion', 'nombre'],
                name='whatsapp_etiqueta_unica_por_usuario',
            )
        ]

    def __str__(self):
        return self.nombre


class PipelineVenta(ModeloBase):
    """Pipeline/tablero Kanban de ventas. Puede haber varios (ej: Ventas, Soporte)."""
    nombre = models.CharField('Nombre', max_length=120)
    descripcion = models.CharField('Descripción', max_length=255, blank=True, default='')
    es_default = models.BooleanField('Pipeline por defecto', default=False)

    class Meta:
        verbose_name = 'Pipeline de ventas'
        verbose_name_plural = 'Pipelines de ventas'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class EtapaPipeline(ModeloBase):
    """Columna del Kanban. Orden determina posición izquierda→derecha."""
    pipeline = models.ForeignKey(
        PipelineVenta, on_delete=models.CASCADE, related_name='etapas'
    )
    nombre = models.CharField('Nombre', max_length=80)
    orden = models.PositiveIntegerField('Orden', default=0, db_index=True)
    color = models.CharField('Color', max_length=20, default='#6c757d')
    probabilidad_cierre = models.PositiveIntegerField(
        'Probabilidad cierre (%)', default=0,
        help_text='0-100. Usado para forecast ponderado.'
    )
    es_ganado = models.BooleanField('Estado ganado (cerrado con éxito)', default=False)
    es_perdido = models.BooleanField('Estado perdido', default=False)

    class Meta:
        verbose_name = 'Etapa de pipeline'
        verbose_name_plural = 'Etapas de pipeline'
        ordering = ['pipeline', 'orden']

    def __str__(self):
        return f"{self.pipeline.nombre} · {self.nombre}"


class ConversacionEnPipeline(ModeloBase):
    """Posición de una conversación dentro de un pipeline (card en Kanban)."""
    conversacion = models.ForeignKey(
        ConversacionWhatsApp, on_delete=models.CASCADE,
        related_name='pipelines', verbose_name='Conversación',
    )
    etapa = models.ForeignKey(
        EtapaPipeline, on_delete=models.PROTECT, related_name='cards',
        verbose_name='Etapa actual',
    )
    valor_estimado = models.DecimalField(
        'Valor estimado', max_digits=14, decimal_places=2, default=0,
        help_text='Monto potencial del negocio. Usado para forecast.',
    )
    moneda = models.CharField('Moneda', max_length=8, default='USD')
    orden_en_etapa = models.PositiveIntegerField('Orden en etapa', default=0)
    fecha_cambio_etapa = models.DateTimeField(auto_now=True)
    fecha_cierre_esperado = models.DateField('Cierre esperado', null=True, blank=True)
    nota = models.TextField('Nota', blank=True, default='')

    class Meta:
        verbose_name = 'Card en pipeline'
        verbose_name_plural = 'Cards en pipeline'
        ordering = ['etapa__orden', 'orden_en_etapa']
        constraints = [
            models.UniqueConstraint(
                fields=['conversacion', 'etapa'],
                name='whatsapp_card_unica_conversacion_etapa',
            )
        ]

    def __str__(self):
        return f"{self.conversacion_id} en {self.etapa}"


class ComentarioCardPipeline(ModeloBase):
    """Comentario/observación libre asociado a una card del Kanban.

    Cada comentario guarda la `etapa` en la que estaba la card al momento de
    escribirlo — así el modal "Ver" puede mostrar un timeline agrupado por
    etapa con las observaciones acumuladas por los agentes.
    """
    card = models.ForeignKey(
        ConversacionEnPipeline, on_delete=models.CASCADE,
        related_name='comentarios', verbose_name='Card',
    )
    etapa = models.ForeignKey(
        EtapaPipeline, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Etapa al momento del comentario',
    )
    texto = models.TextField('Comentario', max_length=2000)

    class Meta:
        verbose_name = 'Comentario de card'
        verbose_name_plural = 'Comentarios de cards'
        ordering = ['-fecha_registro']

    def __str__(self):
        return f'Comentario #{self.id} en card {self.card_id}'


class HistorialEtapaPipeline(models.Model):
    """Traza de cambios de etapa para una conversación (para análisis de funnel)."""
    card = models.ForeignKey(
        ConversacionEnPipeline, on_delete=models.CASCADE,
        related_name='historial',
    )
    etapa_anterior = models.ForeignKey(
        EtapaPipeline, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+',
    )
    etapa_nueva = models.ForeignKey(
        EtapaPipeline, on_delete=models.CASCADE,
        related_name='+',
    )
    usuario = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
    )
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    motivo = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        verbose_name = 'Historial de etapa'
        verbose_name_plural = 'Historial de etapas'
        ordering = ['-fecha']


# ----------------------------------------------------------------------------
# Horarios de atención (business hours)
# ----------------------------------------------------------------------------

DIAS_SEMANA = (
    (0, 'Lunes'),
    (1, 'Martes'),
    (2, 'Miércoles'),
    (3, 'Jueves'),
    (4, 'Viernes'),
    (5, 'Sábado'),
    (6, 'Domingo'),
)


class HorarioAtencion(ModeloBase):
    """Horario de atención por sesión. Fuera de horario, el bot responde con
    `mensaje_fuera_horario` y/o no enruta a agentes humanos."""
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='horarios', verbose_name='Sesión',
    )
    dia_semana = models.IntegerField('Día de la semana', choices=DIAS_SEMANA, db_index=True)
    hora_inicio = models.TimeField('Hora inicio')
    hora_fin = models.TimeField('Hora fin')
    activo = models.BooleanField('Activo', default=True)

    class Meta:
        verbose_name = 'Horario de atención'
        verbose_name_plural = 'Horarios de atención'
        ordering = ['sesion', 'dia_semana', 'hora_inicio']

    def __str__(self):
        return f"{self.get_dia_semana_display()} {self.hora_inicio:%H:%M}–{self.hora_fin:%H:%M}"


class ExcepcionHorario(ModeloBase):
    """Feriados u otras fechas cerradas/abiertas que sobrescriben el horario semanal."""
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='excepciones_horario', verbose_name='Sesión',
    )
    fecha = models.DateField('Fecha')
    abierto = models.BooleanField('¿Abierto este día?', default=False)
    hora_inicio = models.TimeField('Hora inicio', null=True, blank=True)
    hora_fin = models.TimeField('Hora fin', null=True, blank=True)
    motivo = models.CharField('Motivo', max_length=200, blank=True, default='')

    class Meta:
        verbose_name = 'Excepción de horario'
        verbose_name_plural = 'Excepciones de horario'
        ordering = ['sesion', 'fecha']
        constraints = [
            models.UniqueConstraint(
                fields=['sesion', 'fecha'],
                name='whatsapp_excepcion_horario_unica_por_sesion',
            )
        ]

    def __str__(self):
        return f"{self.sesion} · {self.fecha} · {'abierto' if self.abierto else 'cerrado'}"


# Campos adicionales para mensaje fuera de horario viven en SesionWhatsApp, añadidos via migración.


# ----------------------------------------------------------------------------
# Campañas masivas
# ----------------------------------------------------------------------------

TIPOS_CAMPANA = (
    ('texto',     'Texto plano'),
    ('plantilla', 'Plantilla Meta'),
    ('media',     'Media con caption'),
)

ESTADOS_CAMPANA = (
    ('borrador',   'Borrador'),
    ('programada', 'Programada'),
    ('enviando',   'Enviando'),
    ('completada', 'Completada'),
    ('pausada',    'Pausada'),
    ('cancelada',  'Cancelada'),
    ('error',      'Con errores'),
)


class Campana(ModeloBase):
    """Campaña de mensajería masiva (broadcast). Define audiencia + contenido + cronograma."""
    nombre = models.CharField('Nombre', max_length=150)
    descripcion = models.TextField('Descripción', blank=True, default='')
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.PROTECT,
        related_name='campanas', verbose_name='Sesión emisora',
    )
    tipo = models.CharField('Tipo', max_length=20, choices=TIPOS_CAMPANA, default='texto')
    estado = models.CharField('Estado', max_length=20, choices=ESTADOS_CAMPANA, default='borrador', db_index=True)

    # Contenido según tipo
    mensaje_texto = models.TextField('Mensaje', blank=True, default='')
    archivo = models.FileField(upload_to='campanas/', blank=True, null=True)
    plantilla = models.ForeignKey(
        PlantillaWhatsApp, on_delete=models.PROTECT, null=True, blank=True,
        related_name='campanas', verbose_name='Plantilla Meta',
    )
    plantilla_variables = models.JSONField(
        'Variables plantilla', default=dict, blank=True,
        help_text='{"nombre": "contacto_nombre"} mapea placeholder→campo del contacto.'
    )

    # Audiencia: filtros declarativos sobre contactos
    segmento = models.ForeignKey(
        'whatsapp.SegmentoContacto', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='campanas', verbose_name='Segmento guardado',
        help_text='Si se elige un segmento, la audiencia sale de sus condiciones y se ignoran las etiquetas de abajo.',
    )
    etiquetas_incluir = models.ManyToManyField(
        EtiquetaContacto, blank=True, related_name='campanas_incluir',
        verbose_name='Etiquetas a incluir',
    )
    etiquetas_excluir = models.ManyToManyField(
        EtiquetaContacto, blank=True, related_name='campanas_excluir',
        verbose_name='Etiquetas a excluir',
    )
    canales = models.JSONField(
        'Canales permitidos', default=list, blank=True,
        help_text='Lista de canales: ["whatsapp","instagram","messenger"]. Vacío = todos.'
    )
    filtro_clasificacion = models.JSONField(
        'Clasificaciones', default=list, blank=True,
        help_text='Lista de integers 0-5 (Sin Clasificar..No Interesado). Vacío = todas.'
    )
    filtro_json = models.JSONField(
        'Filtros adicionales', default=dict, blank=True,
        help_text='Reservado para filtros futuros (rango fechas, min_mensajes, etc.)'
    )

    # Cronograma
    programada_para = models.DateTimeField('Programada para', null=True, blank=True, db_index=True)
    ventana_inicio = models.TimeField('Ventana inicio', null=True, blank=True,
                                      help_text='Solo enviar dentro de este rango horario.')
    ventana_fin = models.TimeField('Ventana fin', null=True, blank=True)
    throttle_por_minuto = models.PositiveIntegerField(
        'Throttle (msg/min)', default=20,
        help_text='Tope de envíos por minuto para no gatillar rate limits.'
    )
    limite_diario = models.PositiveIntegerField(
        'Límite diario de envíos', default=0,
        help_text='Tope de mensajes por día para esta sesión (todas sus campañas). '
                  '0 = automático: en Meta usa el tier del número (50/250/1K/…), '
                  'en QR sin límite.'
    )

    # Ejecución
    fecha_inicio_real = models.DateTimeField('Inicio real', null=True, blank=True)
    fecha_fin_real = models.DateTimeField('Fin real', null=True, blank=True)
    total_objetivo = models.PositiveIntegerField('Total objetivo', default=0)
    total_enviados = models.PositiveIntegerField('Enviados', default=0)
    total_fallidos = models.PositiveIntegerField('Fallidos', default=0)
    total_respondidos = models.PositiveIntegerField('Respondidos', default=0)
    error_detalle = models.TextField('Detalle de error', blank=True, default='')

    class Meta:
        verbose_name = 'Campaña'
        verbose_name_plural = 'Campañas'
        ordering = ['-fecha_registro']
        indexes = [
            models.Index(fields=['estado', '-fecha_registro']),
            models.Index(fields=['sesion', '-fecha_registro']),
        ]

    def __str__(self):
        return f"{self.nombre} · {self.get_estado_display()}"

    @property
    def progreso_pct(self):
        if not self.total_objetivo:
            return 0
        return int(round(100 * (self.total_enviados + self.total_fallidos) / self.total_objetivo))

    @property
    def tasa_respuesta_pct(self):
        if not self.total_enviados:
            return 0
        return int(round(100 * self.total_respondidos / self.total_enviados))


ESTADOS_ENVIO_CAMPANA = (
    ('pendiente', 'Pendiente'),
    ('enviando',  'Enviando'),
    ('enviado',   'Enviado'),
    ('fallido',   'Fallido'),
    ('respondido','Respondido'),
    ('saltado',   'Saltado'),
)


class EnvioCampana(ModeloBase):
    """Registro por-contacto de una campaña. Uno por contacto objetivo."""
    campana = models.ForeignKey(
        Campana, on_delete=models.CASCADE, related_name='envios',
    )
    contacto = models.ForeignKey(
        Contacto, on_delete=models.CASCADE, related_name='envios_campana',
    )
    estado = models.CharField(
        max_length=20, choices=ESTADOS_ENVIO_CAMPANA, default='pendiente', db_index=True
    )
    mensaje_enviado = models.TextField('Mensaje enviado', blank=True, default='')
    mensaje_id_externo = models.CharField(max_length=120, blank=True, default='')
    intentos = models.PositiveSmallIntegerField('Intentos', default=0)
    fecha_envio = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True, default='')
    respondio = models.BooleanField('Respondió', default=False)
    fecha_respuesta = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Envío de campaña'
        verbose_name_plural = 'Envíos de campaña'
        ordering = ['campana', 'contacto']
        constraints = [
            models.UniqueConstraint(
                fields=['campana', 'contacto'],
                name='whatsapp_envio_campana_unique',
            )
        ]
        indexes = [
            models.Index(fields=['estado', 'campana']),
        ]


# ----------------------------------------------------------------------------
# Meta Conversions API (CAPI / Pixel)
# ----------------------------------------------------------------------------

class PixelMeta(ModeloBase):
    """Configuración del Pixel/Dataset de Meta para reportar conversiones vía CAPI.

    Un pixel puede estar asociado a una sesión o ser compartido entre varias
    (por eso es ForeignKey opcional + flag `compartido`). Cuando una conversación
    cambia a Lead/Cliente, el servicio CAPI envía un evento al pixel.
    """
    nombre = models.CharField('Nombre', max_length=120)
    pixel_id = models.CharField('Pixel ID / Dataset ID', max_length=50, db_index=True)
    access_token = models.TextField(
        'CAPI Access Token',
        help_text='System User token con permiso ads_management sobre este pixel.'
    )
    test_event_code = models.CharField(
        'Test event code', max_length=50, blank=True, default='',
        help_text='Si está lleno, los eventos salen en modo test (solo visibles en Test Events).'
    )
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='pixels', verbose_name='Sesión (opcional)',
    )
    activo = models.BooleanField('Activo', default=True)
    evento_lead_nombre = models.CharField(
        'Nombre evento Lead', max_length=50, default='Lead',
        help_text='Nombre del evento estándar Meta que se dispara al clasificar como Lead.'
    )
    evento_purchase_nombre = models.CharField(
        'Nombre evento Purchase', max_length=50, default='Purchase'
    )

    class Meta:
        verbose_name = 'Pixel Meta (CAPI)'
        verbose_name_plural = 'Pixels Meta (CAPI)'

    def __str__(self):
        return f"{self.nombre} · {self.pixel_id}"


class EventoCAPI(ModeloBase):
    """Log de cada evento enviado a Meta CAPI — para auditoría y reintentos."""
    pixel = models.ForeignKey(
        PixelMeta, on_delete=models.CASCADE, related_name='eventos_enviados'
    )
    conversacion = models.ForeignKey(
        ConversacionWhatsApp, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='eventos_capi'
    )
    event_name = models.CharField('Nombre evento', max_length=50, db_index=True)
    event_id = models.CharField('Event ID (dedup)', max_length=200, db_index=True)
    event_time = models.DateTimeField('Event time', db_index=True)
    valor = models.DecimalField('Valor', max_digits=12, decimal_places=2, default=0)
    moneda = models.CharField('Moneda', max_length=8, default='USD')
    ctwa_clid = models.CharField(max_length=300, blank=True, null=True)
    payload_json = models.JSONField('Payload enviado', default=dict, blank=True)
    response_status = models.PositiveSmallIntegerField('HTTP status', null=True, blank=True)
    response_body = models.TextField('Respuesta Meta', blank=True, default='')
    exitoso = models.BooleanField('Éxito', default=False, db_index=True)
    error = models.TextField(blank=True, default='')

    class Meta:
        verbose_name = 'Evento CAPI'
        verbose_name_plural = 'Eventos CAPI'
        ordering = ['-event_time']
        indexes = [
            models.Index(fields=['-event_time', 'event_name']),
            models.Index(fields=['exitoso', '-event_time']),
        ]

    def __str__(self):
        return f"{self.event_name} · {self.event_time:%Y-%m-%d %H:%M}"


# ----------------------------------------------------------------------------
# Instagram + Messenger configs (paralelo a ConfigMeta)
# ----------------------------------------------------------------------------

VIAS_INSTAGRAM = (
    ('facebook', 'Página de Facebook'),
    ('instagram', 'Inicio de sesión de Instagram'),
    ('unificado', 'Inicio de sesión unificado'),
)


class ConfigInstagram(ModeloBase):
    """Configuración Instagram Graph API (DMs) por sesión. OneToOne con sesión
    de proveedor='instagram'. `via` dice cómo se conectó: con la página de Facebook (token de página, graph.facebook.com),
    con el inicio de sesión de Instagram (token de Instagram de 60 días, graph.instagram.com, sin página) o con el inicio
    de sesión unificado de Meta (token de la configuración de Facebook Login for Business, graph.facebook.com con el
    `ig_user_id`, sin página; `client_business_id` es el negocio del cliente en Meta)."""
    sesion = models.OneToOneField(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='config_instagram', verbose_name='Sesión'
    )
    ig_user_id = models.CharField('Instagram User ID', max_length=100, db_index=True,
                                  help_text='IG Business Account ID (17..).')
    page_id = models.CharField('Facebook Page ID', max_length=100, db_index=True, blank=True, default='',
                               help_text='Página FB linkeada al IG Business. Vacía si se conectó con Instagram.')
    username = models.CharField('@username', max_length=120, blank=True, default='')
    access_token = EncryptedTextField('Access Token (Page)',
                                      help_text='Token de página (vía Facebook) o token de Instagram (vía Instagram). '
                                                'Se guarda cifrado.')
    via = models.CharField('Vía de conexión', max_length=20, choices=VIAS_INSTAGRAM, default='facebook')
    client_business_id = models.CharField('Negocio del cliente en Meta', max_length=100, blank=True, default='')
    token_expira_en = models.DateTimeField('Token expira en', null=True, blank=True)
    permisos = models.TextField('Permisos concedidos', blank=True, default='')
    ultimo_error = models.TextField('Último error', blank=True, default='')
    webhook_verify_token = models.CharField(max_length=60)
    webhook_verificado_en = models.DateTimeField(null=True, blank=True)
    ultima_sincronizacion = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Configuración Instagram'
        verbose_name_plural = 'Configuraciones Instagram'

    def __str__(self):
        return f"IG · {self.username or self.ig_user_id}"


class ConfigTikTok(ModeloBase):
    """Configuración TikTok Business Messaging por sesión. OneToOne con sesión
    de proveedor='tiktok'. Los tokens llegan por OAuth de la cuenta Business."""
    sesion = models.OneToOneField(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='config_tiktok', verbose_name='Sesión'
    )
    business_id = models.CharField('Business Account ID', max_length=120, db_index=True,
                                   blank=True, default='')
    open_id = models.CharField('Open ID', max_length=120, blank=True, default='',
                               help_text='Identificador de la cuenta autorizada vía OAuth.')
    username = models.CharField('@username', max_length=150, blank=True, default='')
    access_token = models.TextField('Access Token', blank=True, default='')
    refresh_token = models.TextField('Refresh Token', blank=True, default='')
    token_expira_en = models.DateTimeField('Token expira en', null=True, blank=True)
    webhook_verify_token = models.CharField(max_length=60, blank=True, default='')
    client_secret = models.CharField(
        'Client Secret (firma webhook)', max_length=255, blank=True, default='',
        help_text='Secreto de la app TikTok. Se usa para validar la firma HMAC de los webhooks entrantes.'
    )
    webhook_verificado_en = models.DateTimeField(null=True, blank=True)
    ultima_sincronizacion = models.DateTimeField(null=True, blank=True)
    error_mensaje = models.TextField('Último error', blank=True, default='')

    class Meta:
        verbose_name = 'Configuración TikTok'
        verbose_name_plural = 'Configuraciones TikTok'

    def __str__(self):
        return f"TikTok · {self.username or self.business_id or self.sesion_id}"


class ConfigMessenger(ModeloBase):
    """Configuración Messenger Platform (Facebook Page) por sesión."""
    sesion = models.OneToOneField(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='config_messenger', verbose_name='Sesión'
    )
    page_id = models.CharField('Facebook Page ID', max_length=100, db_index=True)
    page_name = models.CharField('Page Name', max_length=200, blank=True, default='')
    access_token = EncryptedTextField('Page access token',
                                      help_text='Token con pages_messaging. Se guarda cifrado.')
    webhook_verify_token = models.CharField(max_length=60)
    webhook_verificado_en = models.DateTimeField(null=True, blank=True)
    ultima_sincronizacion = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Configuración Messenger'
        verbose_name_plural = 'Configuraciones Messenger'

    def __str__(self):
        return f"Messenger · {self.page_name or self.page_id}"


REDES_OAUTH = (
    ('youtube', 'YouTube'),
    ('linkedin', 'LinkedIn'),
    ('tiktok', 'TikTok'),
)


class ConfigOAuthRed(ModeloBase):
    """Cuenta de YouTube o LinkedIn conectada por OAuth: una por sesión (`proveedor` 'youtube' o 'linkedin').

    La crea o actualiza `whatsapp/cuentas_oauth.py` al volver del inicio de sesión de la red. Los tokens van
    cifrados (Fernet de `core/crypto.py`) y nunca salen a plantillas, respuestas ni registros. `datos` guarda
    solo información pública de la cuenta (lista de subidas del canal, URN de la página). Documentación:
    .ai/docs/linkedin_youtube.md."""
    sesion = models.OneToOneField(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='config_oauth', verbose_name='Sesión'
    )
    red = models.CharField('Red', max_length=20, choices=REDES_OAUTH, db_index=True)
    cuenta_id = models.CharField(
        'ID de la cuenta en la red', max_length=150, db_index=True,
        help_text='Canal de YouTube (UC...) o página de LinkedIn (urn:li:organization:...).'
    )
    cuenta_nombre = models.CharField('Nombre de la cuenta en la red', max_length=200, blank=True, default='')
    cuenta_usuario = models.CharField('Usuario o dirección corta', max_length=150, blank=True, default='')
    access_token = EncryptedTextField('Token de acceso', blank=True, default='')
    refresh_token = EncryptedTextField('Token de renovación', blank=True, default='')
    token_expira_en = models.DateTimeField('El token de acceso vence', null=True, blank=True)
    refresh_expira_en = models.DateTimeField('El token de renovación vence', null=True, blank=True)
    scopes = models.TextField('Permisos concedidos', blank=True, default='')
    datos = models.JSONField('Datos públicos de la cuenta', default=dict, blank=True)
    ultimo_error = models.CharField('Último error', max_length=300, blank=True, default='')
    ultima_sincronizacion = models.DateTimeField('Última sincronización', null=True, blank=True)

    class Meta:
        verbose_name = 'Cuenta conectada por OAuth'
        verbose_name_plural = 'Cuentas conectadas por OAuth'

    def __str__(self):
        return f"{self.get_red_display()} · {self.cuenta_nombre or self.cuenta_id}"

    @property
    def faltan_permisos_comentarios(self):
        """LinkedIn: permisos de comentarios que no trae el token guardado (la página se conectó antes de pedirlos y hay
        que reconectarla). Vacío en las otras redes, sin token o sin permisos guardados."""
        if self.red != 'linkedin' or not self.access_token:
            return []
        from linkedin.oauth import faltan_permisos_comentarios
        return faltan_permisos_comentarios(self.scopes)


# ----------------------------------------------------------------------------
# Round-robin: disponibilidad de agentes
# ----------------------------------------------------------------------------

class DisponibilidadAgente(ModeloBase):
    """Estado de disponibilidad por agente. El enrutador round-robin solo asigna
    conversaciones a agentes con `disponible=True`."""
    usuario = models.OneToOneField(
        Usuario, on_delete=models.CASCADE,
        related_name='disponibilidad', verbose_name='Agente',
    )
    disponible = models.BooleanField('Disponible', default=True, db_index=True)
    max_conversaciones = models.PositiveIntegerField(
        'Máx. conversaciones simultáneas', default=20,
        help_text='Round-robin no asigna más allá de este tope.'
    )
    sesiones = models.ManyToManyField(
        SesionWhatsApp, blank=True, related_name='agentes_disponibles',
        verbose_name='Sesiones que atiende',
        help_text='Sesiones cuyas conversaciones pueden asignarse a este agente. Vacío = todas.'
    )
    departamentos = models.ManyToManyField(
        'crm.DepartamentoChatBot', blank=True, related_name='agentes_disponibles',
        verbose_name='Departamentos',
    )
    auto_respuesta_fuera_linea = models.TextField(
        'Auto-respuesta fuera de línea', blank=True, default='',
    )
    ultimo_asignado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Disponibilidad de agente'
        verbose_name_plural = 'Disponibilidades de agentes'
        ordering = ['usuario']

    def __str__(self):
        return f"{self.usuario} · {'disponible' if self.disponible else 'offline'}"


class AsignacionAutomatica(models.Model):
    """Traza de cada asignación automática hecha por el round-robin."""
    conversacion = models.ForeignKey(
        ConversacionWhatsApp, on_delete=models.CASCADE,
        related_name='asignaciones_auto',
    )
    agente = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='asignaciones_recibidas_auto',
    )
    estrategia = models.CharField(
        max_length=30, default='round_robin',
        help_text='round_robin | least_loaded | manual',
    )
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    motivo = models.CharField(max_length=200, blank=True, default='')

    class Meta:
        verbose_name = 'Asignación automática'
        verbose_name_plural = 'Asignaciones automáticas'
        ordering = ['-fecha']


# ----------------------------------------------------------------------------
# Webhooks salientes (outbound integrations estilo Zapier)
# ----------------------------------------------------------------------------

EVENTOS_INTEGRACION = (
    ('conversacion.nueva',        'Conversación nueva'),
    ('conversacion.cerrada',      'Conversación cerrada'),
    ('conversacion.clasificada',  'Conversación reclasificada'),
    ('conversacion.etiquetada',   'Etiqueta agregada'),
    ('conversacion.etapa',        'Cambio de etapa pipeline'),
    ('contacto.nuevo',            'Contacto nuevo'),
    ('mensaje.entrante',          'Mensaje entrante'),
    ('mensaje.saliente',          'Mensaje saliente'),
    ('campana.completada',        'Campaña completada'),
)


class WebhookSaliente(ModeloBase):
    """Webhook configurable que dispara POST a una URL externa ante eventos del
    CRM. Permite integración estilo Zapier/Make sin dependencia directa."""
    nombre = models.CharField('Nombre', max_length=120)
    url = models.URLField('URL destino', max_length=500)
    eventos = models.JSONField(
        'Eventos suscritos', default=list,
        help_text='Lista de eventos. Ej: ["conversacion.nueva","mensaje.entrante"]'
    )
    secret = models.CharField(
        'Secret HMAC', max_length=100, blank=True, default='',
        help_text='Si se define, firma el body con HMAC-SHA256 en header X-FC-Signature.'
    )
    activo = models.BooleanField('Activo', default=True)
    headers_extra = models.JSONField('Headers extra', default=dict, blank=True)
    fallos_consecutivos = models.PositiveIntegerField('Fallos consecutivos', default=0)
    ultimo_error = models.TextField(blank=True, default='')
    ultima_entrega = models.DateTimeField(null=True, blank=True)
    proximo_intento = models.DateTimeField(
        'Próximo intento permitido', null=True, blank=True,
        help_text='Backoff exponencial: hasta esta fecha no se reintenta tras fallos consecutivos.'
    )

    class Meta:
        verbose_name = 'Webhook saliente'
        verbose_name_plural = 'Webhooks salientes'
        ordering = ['nombre']

    def __str__(self):
        return f"{self.nombre} → {self.url}"


class EntregaWebhookSaliente(models.Model):
    """Log de cada entrega (attempt) de webhook saliente."""
    webhook = models.ForeignKey(
        WebhookSaliente, on_delete=models.CASCADE, related_name='entregas'
    )
    evento = models.CharField(max_length=50, db_index=True)
    payload = models.JSONField()
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    respuesta = models.TextField(blank=True, default='')
    exitoso = models.BooleanField(default=False, db_index=True)
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    latencia_ms = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        verbose_name = 'Entrega webhook'
        verbose_name_plural = 'Entregas webhook'
        ordering = ['-fecha']


ROLES_SESION = (
    ('asesor', 'Agente'),
    ('supervisor', 'Supervisor'),
)


class PerfilSesionWhatsApp(ModeloBase):
    sesion = models.ForeignKey(SesionWhatsApp, on_delete=models.CASCADE, null=True, blank=True, verbose_name='Sesión WhatsApp')
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, verbose_name='Usuario')
    rol = models.CharField(max_length=20, choices=ROLES_SESION, default='asesor', verbose_name='Role')
    # Permiso por sesión: habilita el botón "Asignación automática" del inbox,
    # que reparte de golpe todas las conversaciones abiertas sin asesor.
    puede_asignar_masivo_asesores = models.BooleanField(
        'Puede asignar asesores masivamente', default=False,
    )

    class Meta:
        verbose_name = 'Perfil Sesión WhatsApp'
        verbose_name_plural = 'Perfiles Sesiones WhatsApp'

    def __str__(self):
        return f"{self.usuario.get_full_name()} - {self.sesion.nombre if self.sesion else 'Sin sesión'}"


# ----------------------------------------------------------------------------
# Comentarios de redes sociales (Instagram y Facebook hoy; TikTok cuando se integre)
# ----------------------------------------------------------------------------

CANALES_COMENTARIO = (
    ('instagram', 'Instagram'),
    ('facebook', 'Facebook'),
    ('tiktok', 'TikTok'),
)

PROVEEDOR_POR_CANAL = {
    'instagram': 'instagram',
    'facebook': 'messenger',
    'tiktok': 'tiktok',
}

CANALES_CON_ACCIONES = ('instagram', 'facebook')

ESTADOS_COMENTARIO = (
    ('nuevo', 'Nuevo'),
    ('respondido', 'Respondido'),
    ('oculto', 'Oculto'),
)

VIAS_REGLA = (
    ('palabra', 'Palabra clave'),
    ('ia', 'Intención (IA)'),
    ('todos', 'Todos los comentarios'),
)


class ComentarioSocial(ModeloBase):
    """Comentario recibido en una publicación de un canal social. Inbox de
    moderación: responder públicamente, ocultar, o pasar al autor a DM para
    convertirlo en conversación (lead) del pipeline normal."""
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='comentarios_sociales', verbose_name='Sesión'
    )
    canal = models.CharField(
        'Canal', max_length=20, choices=CANALES_COMENTARIO,
        default='instagram', db_index=True
    )
    comment_id = models.CharField('ID externo del comentario', max_length=120, unique=True)
    parent_id = models.CharField('ID comentario padre', max_length=120, blank=True, default='')
    media_id = models.CharField('ID de la publicación', max_length=120, blank=True, default='', db_index=True)
    autor_external_id = models.CharField('ID externo del autor', max_length=120, blank=True, default='')
    autor_username = models.CharField('Usuario autor', max_length=150, blank=True, default='')
    texto = models.TextField('Comentario', blank=True, default='')
    fecha_comentario = models.DateTimeField('Fecha del comentario', null=True, blank=True, db_index=True)
    estado = models.CharField(
        'Estado', max_length=20, choices=ESTADOS_COMENTARIO,
        default='nuevo', db_index=True
    )
    respuesta_texto = models.TextField('Respuesta pública', blank=True, default='')
    respondido_por = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='comentarios_respondidos', verbose_name='Respondido por'
    )
    respondido_en = models.DateTimeField('Respondido en', null=True, blank=True)
    dm_enviado = models.BooleanField('DM enviado', default=False)
    # Con mensaje de apertura (botón), el DM final sale recién cuando el autor
    # toca el botón. Este sello es el claim anti-doble-envío de ese postback.
    dm_entregado_en = models.DateTimeField('DM final entregado en', null=True, blank=True)
    regla = models.ForeignKey(
        'ReglaComentario', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='comentarios', verbose_name='Regla aplicada',
    )
    via_regla = models.CharField(
        'Cómo coincidió', max_length=10, choices=VIAS_REGLA, blank=True, default='',
    )
    destinatario_dm = models.CharField(
        'ID de mensajería del autor', max_length=120, blank=True, default='',
        help_text='IGSID / PSID que llega al tocar el botón. En Facebook difiere del ID del comentario.',
    )
    seguimiento_en = models.DateTimeField('Seguimiento programado para', null=True, blank=True, db_index=True)
    seguimiento_enviado_en = models.DateTimeField('Seguimiento enviado en', null=True, blank=True)
    conversacion = models.ForeignKey(
        ConversacionWhatsApp, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='comentarios_origen', verbose_name='Conversación generada'
    )
    payload_json = models.JSONField('Payload original', default=dict, blank=True)

    class Meta:
        verbose_name = 'Comentario social'
        verbose_name_plural = 'Comentarios sociales'
        ordering = ['-fecha_comentario', '-id']
        indexes = [
            models.Index(fields=['canal', 'estado', '-fecha_comentario']),
        ]

    def __str__(self):
        autor = self.autor_username or self.autor_external_id
        return f"{self.get_canal_display()} · @{autor}: {(self.texto or '')[:40]}"


class ReglaComentario(ModeloBase):
    """Regla comentario→DM (estilo ManyChat): cuando llega un comentario que
    matchea las keywords, responde público y/o manda private reply (DM) al
    autor, y si el autor ya es contacto le aplica una etiqueta.

    Procesada en `funciones_comentarios.procesar_reglas_comentario` al ingresar
    cada comentario por webhook. La primera regla que matchea gana.
    """
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='reglas_comentario', verbose_name='Sesión',
    )
    canal = models.CharField(
        'Canal', max_length=20, choices=CANALES_COMENTARIO,
        default='instagram', db_index=True,
    )
    nombre = models.CharField('Nombre', max_length=120)
    keywords = models.TextField(
        'Palabras clave', blank=True, default='',
        help_text='Separadas por coma (ej: precio, info, quiero). Vacío = todos los comentarios.',
    )
    media_id = models.CharField(
        'ID de publicación', max_length=120, blank=True, default='',
        help_text='Opcional: aplicar solo a los comentarios de esta publicación.',
    )
    respuesta_publica = models.TextField(
        'Respuesta pública', blank=True, default='',
        help_text='Se responde el comentario a la vista de todos. Vacío = no responder público.',
    )
    respuestas_publicas_extra = models.TextField(
        'Variantes de respuesta pública', blank=True, default='',
        help_text='Una por línea. Se elige una al azar junto con la principal: '
                  'repetir siempre el mismo texto hace que Meta lo marque como spam.',
    )
    mensaje_dm = models.TextField(
        'Mensaje DM (private reply)', blank=True, default='',
        help_text='Se envía por DM al autor del comentario. Vacío = no enviar DM.',
    )
    mensaje_apertura = models.TextField(
        'Mensaje de apertura', blank=True, default='',
        help_text='Opcional. Primero se envía este DM con un botón; el Mensaje DM '
                  'sale cuando la persona toca el botón (se entrega mejor y abre la ventana de 24h).',
    )
    boton_apertura = models.CharField(
        'Texto del botón', max_length=20, blank=True, default='',
        help_text='Máximo 20 caracteres (límite de Meta). Ej: Enviar info',
    )
    disparar_por_dm = models.BooleanField(
        'También por DM y respuestas a historias', default=False,
        help_text='Si alguien escribe la palabra clave por DM o responde una historia, '
                  'recibe el Mensaje DM. Requiere palabras clave.',
    )
    disparar_por_mencion = models.BooleanField(
        'También cuando mencionen la cuenta en una historia', default=False,
        help_text='Solo Instagram. Quien mencione la cuenta en su historia recibe el Mensaje DM (una vez al día por persona).',
    )
    tambien_en_vivo = models.BooleanField(
        'También en los Live', default=False,
        help_text='Solo Instagram. La regla también responde a quien comenta durante una transmisión en vivo. Necesita el permiso de Meta aprobado.',
    )
    tarjeta_imagen = models.ImageField(
        'Imagen de la tarjeta', upload_to='reglas_tarjetas/', blank=True, default='',
        validators=[FileExtensionValidator(['jpg', 'jpeg', 'png']), validate_file_size_3mb],
        help_text='JPG o PNG de hasta 3 MB. Va arriba de la tarjeta del mensaje privado.',
    )
    tarjeta_titulo = models.CharField(
        'Título de la tarjeta', max_length=80, blank=True, default='',
        help_text='Hasta 80 caracteres. Si hay tarjeta, es obligatorio.',
    )
    tarjeta_subtitulo = models.CharField(
        'Subtítulo de la tarjeta', max_length=80, blank=True, default='',
        help_text='Opcional. Hasta 80 caracteres.',
    )
    intencion = models.TextField(
        'Intención (IA)', blank=True, default='',
        help_text='Describe en palabras qué quiere decir el comentario (ej: pregunta cuánto cuesta). '
                  'Si ninguna palabra clave coincide, la IA elige la regla por intención.',
    )
    exigir_seguir = models.BooleanField(
        'Exigir que sigan la cuenta', default=False,
        help_text='Solo Instagram. El mensaje DM se entrega cuando la persona sigue la cuenta y toca el botón.',
    )
    mensaje_no_sigue = models.TextField(
        'Mensaje si todavía no sigue', blank=True, default='',
    )
    mensaje_seguimiento = models.TextField(
        'Mensaje de seguimiento', blank=True, default='',
        help_text='Se envía unos minutos después de entregar el DM si la persona no escribió. '
                  'Requiere DM con botón (Meta solo permite escribir después de una interacción).',
    )
    minutos_seguimiento = models.PositiveIntegerField('Minutos hasta el seguimiento', default=60)
    etiqueta = models.ForeignKey(
        EtiquetaContacto, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reglas_comentario', verbose_name='Etiqueta a aplicar',
        help_text='Solo se aplica si el autor ya existe como contacto (o cuando responda el DM).',
    )
    activa = models.BooleanField('Activa', default=True, db_index=True)
    orden = models.PositiveSmallIntegerField('Orden', default=1)
    usos = models.PositiveIntegerField('Usos totales', default=0)
    ultimo_uso = models.DateTimeField('Último uso', null=True, blank=True)

    class Meta:
        verbose_name = 'Regla de comentarios'
        verbose_name_plural = 'Reglas de comentarios'
        ordering = ['sesion', 'orden', 'id']

    def __str__(self):
        return f'{self.nombre} ({self.get_canal_display()})'

    def lista_keywords(self):
        return [k.strip().lower() for k in (self.keywords or '').split(',') if k.strip()]

    def lista_respuestas_publicas(self):
        extras = [l.strip() for l in (self.respuestas_publicas_extra or '').splitlines() if l.strip()]
        principal = (self.respuesta_publica or '').strip()
        return ([principal] if principal else []) + extras

    def usa_apertura(self):
        return bool(self.mensaje_apertura and self.boton_apertura and self.mensaje_dm)

    def tiene_tarjeta(self):
        return bool((self.tarjeta_titulo or '').strip())

    def enlaces_activos(self):
        return [e for e in self.enlaces.all() if e.status][:2]


class EnlaceRastreado(ModeloBase):
    """Botón con link del Mensaje DM de una regla. El botón apunta a
    `/r/<codigo>/` (`view_enlaces_rastreados`), que cuenta el clic y redirige
    a `url_destino`. Máximo 2 por regla (Meta admite 3 botones por plantilla)."""
    regla = models.ForeignKey(
        ReglaComentario, on_delete=models.CASCADE,
        related_name='enlaces', verbose_name='Regla',
    )
    codigo = models.SlugField('Código', max_length=16, unique=True)
    titulo = models.CharField('Texto del botón', max_length=20)
    url_destino = models.URLField('URL de destino', max_length=500)
    orden = models.PositiveSmallIntegerField('Orden', default=1)
    clics = models.PositiveIntegerField('Clics', default=0)
    ultimo_clic = models.DateTimeField('Último clic', null=True, blank=True)

    class Meta:
        verbose_name = 'Enlace rastreado'
        verbose_name_plural = 'Enlaces rastreados'
        ordering = ['regla', 'orden', 'id']

    def __str__(self):
        return f'{self.titulo} → {self.url_destino}'


class ClicEnlaceRastreado(models.Model):
    """Un clic en un enlace rastreado. `comentario`/`contacto` identifican a
    quién se le mandó el botón, para contar clics únicos por persona."""
    enlace = models.ForeignKey(
        EnlaceRastreado, on_delete=models.CASCADE,
        related_name='registro_clics', verbose_name='Enlace',
    )
    comentario = models.ForeignKey(
        ComentarioSocial, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='clics_enlaces', verbose_name='Comentario',
    )
    contacto = models.ForeignKey(
        Contacto, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='clics_enlaces', verbose_name='Contacto',
    )
    fecha = models.DateTimeField('Fecha', auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Clic en enlace rastreado'
        verbose_name_plural = 'Clics en enlaces rastreados'
        ordering = ['-fecha']


class EnlaceCrecimiento(ModeloBase):
    """Growth link (estilo ManyChat): link wa.me con texto prellenado que trae
    un marcador `(ref: <codigo>)`. Cuando el contacto envía ese primer mensaje,
    `funciones_growth.procesar_growth_link` lo detecta y ejecuta las acciones
    configuradas: aplicar etiqueta (que a su vez puede disparar una secuencia),
    inscribir en secuencia directa y/o responder un mensaje fijo.

    Sirve para medir y automatizar cada canal de captación: bio de Instagram,
    QR en el local, volante, firma de correo — cada uno con su propio enlace.
    """
    nombre = models.CharField('Nombre', max_length=120)
    descripcion = models.TextField('Descripción', blank=True, default='')
    sesion = models.ForeignKey(
        SesionWhatsApp, on_delete=models.CASCADE,
        related_name='enlaces_crecimiento', verbose_name='Sesión destino',
    )
    codigo = models.SlugField(
        'Código', max_length=40, unique=True,
        help_text='Identificador del enlace; viaja en el texto prellenado como (ref: codigo).',
    )
    texto_prellenado = models.TextField(
        'Texto prellenado', default='¡Hola! Quiero más información.',
        help_text='Mensaje que el cliente enviará al abrir el link. El marcador (ref: codigo) se agrega solo.',
    )
    activo = models.BooleanField('Activo', default=True, db_index=True)
    etiqueta = models.ForeignKey(
        EtiquetaContacto, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='enlaces_crecimiento', verbose_name='Etiqueta a aplicar',
    )
    secuencia = models.ForeignKey(
        'whatsapp.SecuenciaWhatsApp', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='enlaces_crecimiento', verbose_name='Secuencia a inscribir',
    )
    mensaje_respuesta = models.TextField(
        'Respuesta automática', blank=True, default='',
        help_text='Si se define, se responde este texto y el mensaje no pasa al bot/IA.',
    )
    usos = models.PositiveIntegerField('Usos totales', default=0)
    ultimo_uso = models.DateTimeField('Último uso', null=True, blank=True)

    class Meta:
        verbose_name = 'Enlace de captación'
        verbose_name_plural = 'Enlaces de captación'
        ordering = ['nombre']

    def __str__(self):
        return f'{self.nombre} ({self.codigo})'

    def texto_completo(self):
        return f'{(self.texto_prellenado or "").strip()} (ref: {self.codigo})'

    def url_whatsapp(self):
        numero = ''.join(ch for ch in (self.sesion.numero or '') if ch.isdigit())
        from urllib.parse import quote
        return f'https://wa.me/{numero}?text={quote(self.texto_completo())}'


class UsoEnlaceCrecimiento(ModeloBase):
    """Primer uso de un enlace por contacto — evita re-disparar acciones y da
    la métrica de leads captados por enlace."""
    enlace = models.ForeignKey(
        EnlaceCrecimiento, on_delete=models.CASCADE,
        related_name='usos_detalle', verbose_name='Enlace',
    )
    contacto = models.ForeignKey(
        Contacto, on_delete=models.CASCADE,
        related_name='usos_enlaces', verbose_name='Contacto',
    )

    class Meta:
        verbose_name = 'Uso de enlace de captación'
        verbose_name_plural = 'Usos de enlaces de captación'
        constraints = [
            models.UniqueConstraint(fields=['enlace', 'contacto'], name='uq_uso_enlace_contacto'),
        ]

    def __str__(self):
        return f'{self.contacto} vía {self.enlace.codigo}'


class SegmentoContacto(ModeloBase):
    """Segmento guardado: filtro reutilizable de contactos (estilo ManyChat).

    Las condiciones viven en JSON y se evalúan a queryset en
    `funciones_segmentos.queryset_segmento`. Estructura de `condiciones`:
      {
        "etiquetas_incluir": [ids], "modo_etiquetas": "any"|"all",
        "etiquetas_excluir": [ids],
        "canales": ["whatsapp", "instagram", "messenger"],
        "campos": [{"campo_id": int, "operador": "igual|contiene|vacio|no_vacio", "valor": "..."}],
        "actividad": {"tipo": "con_actividad"|"sin_actividad", "dias": int}
      }
    Todas las claves son opcionales; siempre se excluyen opt-out y números inválidos.
    """
    nombre = models.CharField('Nombre', max_length=120)
    descripcion = models.TextField('Descripción', blank=True, default='')
    condiciones = models.JSONField('Condiciones', default=dict, blank=True)

    class Meta:
        verbose_name = 'Segmento de contactos'
        verbose_name_plural = 'Segmentos de contactos'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


ESTADOS_INSCRIPCION_SECUENCIA = (
    ('activa', 'Activa'),
    ('completada', 'Completada'),
    ('cancelada_respuesta', 'Cancelada por respuesta del contacto'),
    ('cancelada_manual', 'Cancelada manualmente'),
    ('error', 'Error'),
)


class SecuenciaWhatsApp(ModeloBase):
    """Secuencia drip: serie de mensajes con esperas entre pasos (estilo ManyChat).

    El contacto se inscribe manualmente, al asignársele la etiqueta disparadora,
    o vía API. El cron `ejecutar_secuencias.py` despacha los pasos vencidos.
    Con `salir_al_responder=True`, cualquier mensaje entrante del contacto
    cancela sus inscripciones activas (el objetivo del drip ya se cumplió).
    """
    nombre = models.CharField('Nombre', max_length=120)
    descripcion = models.TextField('Descripción', blank=True, default='')
    activa = models.BooleanField('Activa', default=True, db_index=True)
    etiqueta_disparadora = models.ForeignKey(
        EtiquetaContacto, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='secuencias', verbose_name='Etiqueta disparadora',
        help_text='Al asignar esta etiqueta a un contacto, se inscribe automáticamente.',
    )
    salir_al_responder = models.BooleanField(
        'Salir al responder', default=True,
        help_text='Si el contacto escribe, se cancela su inscripción y no recibe más pasos.',
    )

    class Meta:
        verbose_name = 'Secuencia de mensajes'
        verbose_name_plural = 'Secuencias de mensajes'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

    def pasos_activos(self):
        return self.pasos.filter(status=True).order_by('orden')


class PasoSecuencia(ModeloBase):
    """Un mensaje de la secuencia, con la espera desde el paso anterior."""
    secuencia = models.ForeignKey(
        SecuenciaWhatsApp, on_delete=models.CASCADE,
        related_name='pasos', verbose_name='Secuencia',
    )
    orden = models.PositiveSmallIntegerField('Orden', default=1)
    espera_horas = models.PositiveIntegerField(
        'Espera (horas)', default=24,
        help_text='Horas desde la inscripción (paso 1) o desde el paso anterior.',
    )
    mensaje = models.TextField('Mensaje')

    class Meta:
        verbose_name = 'Paso de secuencia'
        verbose_name_plural = 'Pasos de secuencia'
        ordering = ['secuencia', 'orden']

    def __str__(self):
        return f'{self.secuencia.nombre} · paso {self.orden}'


class InscripcionSecuencia(ModeloBase):
    """Estado de un contacto dentro de una secuencia."""
    secuencia = models.ForeignKey(
        SecuenciaWhatsApp, on_delete=models.CASCADE,
        related_name='inscripciones', verbose_name='Secuencia',
    )
    contacto = models.ForeignKey(
        Contacto, on_delete=models.CASCADE,
        related_name='inscripciones_secuencia', verbose_name='Contacto',
    )
    estado = models.CharField(
        'Estado', max_length=25, choices=ESTADOS_INSCRIPCION_SECUENCIA,
        default='activa', db_index=True,
    )
    paso_actual = models.PositiveSmallIntegerField(
        'Pasos completados', default=0,
        help_text='Cantidad de pasos ya enviados; el próximo envío corresponde al paso siguiente.',
    )
    proximo_envio = models.DateTimeField('Próximo envío', null=True, blank=True, db_index=True)
    intentos = models.PositiveSmallIntegerField(
        'Intentos de envío', default=0,
        help_text='Fallos del paso pendiente; al llegar al tope el cron marca la inscripción en error.',
    )
    finalizada_en = models.DateTimeField('Finalizada en', null=True, blank=True)

    class Meta:
        verbose_name = 'Inscripción en secuencia'
        verbose_name_plural = 'Inscripciones en secuencias'
        ordering = ['-id']
        indexes = [
            models.Index(fields=['estado', 'proximo_envio']),
        ]

    def __str__(self):
        return f'{self.contacto} en {self.secuencia.nombre} ({self.get_estado_display()})'

# ----------------------------------------------------------------------------
# Origen de campaña: cada toque medible por el que un contacto llega o vuelve
# ----------------------------------------------------------------------------

REDES_TOQUE = (
    ('whatsapp', 'WhatsApp'),
    ('instagram', 'Instagram'),
    ('facebook', 'Facebook'),
    ('tiktok', 'TikTok'),
    ('linkedin', 'LinkedIn'),
    ('youtube', 'YouTube'),
    ('google', 'Google'),
    ('web', 'Web'),
    ('otro', 'Otro'),
)

TIPOS_TOQUE = (
    ('anuncio', 'Anuncio'),
    ('formulario', 'Formulario'),
    ('enlace_captacion', 'Enlace de captación'),
    ('enlace_rastreado', 'Enlace rastreado'),
    ('publicacion', 'Publicación'),
    ('campana_propia', 'Campaña propia'),
    ('organico', 'Orgánico'),
)

TIPOS_CLIC = (
    ('ctwa_clid', 'ctwa_clid'),
    ('gclid', 'gclid'),
    ('gbraid', 'gbraid'),
    ('wbraid', 'wbraid'),
    ('fbclid', 'fbclid'),
    ('ttclid', 'ttclid'),
    ('li_fat_id', 'li_fat_id'),
)


class ToqueCampana(ModeloBase):
    """Un toque de campaña: una vez que el contacto llegó o volvió por un anuncio, un formulario, un enlace de
    captación, una publicación o una campaña propia. El primer y el último toque se calculan por fecha.

    Lo llena `whatsapp/origen_campana.py` (nunca lanza) desde el referral de Meta, los enlaces de captación, el paso
    de comentario a mensaje y la campaña de origen; la carga inicial es `scripts/cargar_origen_campana.py`. Se borra
    con el contacto. Diseño: .ai/docs/origen_campana.md."""
    contacto = models.ForeignKey(
        'whatsapp.Contacto', on_delete=models.CASCADE,
        related_name='toques_campana', verbose_name='Contacto'
    )
    sesion = models.ForeignKey(
        'whatsapp.SesionWhatsApp', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='toques_campana', verbose_name='Cuenta'
    )
    conversacion = models.ForeignKey(
        'whatsapp.ConversacionWhatsApp', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='toques_campana', verbose_name='Conversación'
    )
    red = models.CharField('Red', max_length=20, choices=REDES_TOQUE)
    tipo = models.CharField('Tipo', max_length=20, choices=TIPOS_TOQUE)
    campana_id = models.CharField('ID de la campaña', max_length=100, blank=True, default='')
    campana_nombre = models.CharField('Campaña', max_length=300, blank=True, default='')
    conjunto_id = models.CharField('ID del conjunto', max_length=100, blank=True, default='')
    conjunto_nombre = models.CharField('Conjunto de anuncios', max_length=300, blank=True, default='')
    anuncio_id = models.CharField('ID del anuncio', max_length=100, blank=True, default='')
    anuncio_nombre = models.CharField('Anuncio', max_length=300, blank=True, default='')
    publicacion_id = models.CharField('ID de la publicación', max_length=150, blank=True, default='')
    enlace_captacion = models.ForeignKey(
        'whatsapp.EnlaceCrecimiento', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='toques_campana', verbose_name='Enlace de captación'
    )
    enlace_rastreado = models.ForeignKey(
        'whatsapp.EnlaceRastreado', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='toques_campana', verbose_name='Enlace rastreado'
    )
    campana_propia = models.ForeignKey(
        'whatsapp.Campana', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='toques_campana', verbose_name='Campaña propia'
    )
    utm_source = models.CharField('utm_source', max_length=150, blank=True, default='')
    utm_medium = models.CharField('utm_medium', max_length=150, blank=True, default='')
    utm_campaign = models.CharField('utm_campaign', max_length=150, blank=True, default='')
    utm_content = models.CharField('utm_content', max_length=150, blank=True, default='')
    utm_term = models.CharField('utm_term', max_length=150, blank=True, default='')
    id_clic = models.CharField('ID de clic', max_length=300, blank=True, default='')
    tipo_clic = models.CharField('Tipo de ID de clic', max_length=20, choices=TIPOS_CLIC, blank=True, default='')
    url = models.CharField('URL de origen', max_length=500, blank=True, default='')
    titular = models.CharField('Titular', max_length=300, blank=True, default='')
    fecha = models.DateTimeField('Fecha del toque')
    datos = models.JSONField('Datos de la red (filtrados)', default=dict, blank=True)

    class Meta:
        verbose_name = 'Toque de campaña'
        verbose_name_plural = 'Toques de campaña'
        ordering = ['-fecha', '-id']
        indexes = [
            models.Index(fields=['contacto', 'fecha'], name='whatsapp_toque_contacto_fecha'),
            models.Index(fields=['red', 'campana_id'], name='whatsapp_toque_red_campana'),
            models.Index(fields=['id_clic'], name='whatsapp_toque_id_clic'),
        ]

    def __str__(self):
        return f"{self.get_red_display()} · {self.get_tipo_display()} · {self.fecha:%Y-%m-%d}"


REDES_METRICA = (
    ('instagram', 'Instagram'),
    ('facebook', 'Facebook'),
    ('tiktok', 'TikTok'),
    ('youtube', 'YouTube'),
    ('linkedin', 'LinkedIn'),
    ('meta', 'Anuncios de Meta'),
)

FUENTES_METRICA = (
    ('organico', 'Orgánico'),
    ('pauta', 'Pauta'),
)

ESTADOS_COLECTA = (
    ('completo', 'Completo'),
    ('parcial', 'Parcial'),
    ('sin_permiso', 'Falta un permiso'),
    ('sin_conexion', 'Sin conexión'),
    ('error', 'Error'),
)

ORIGENES_METRICA = (
    ('foto', 'Diferencia entre fotos'),
    ('diario', 'Dato diario de la red'),
)


class MetricaPublicacionDia(ModeloBase):
    """Foto diaria de una publicación: sus totales ACUMULADOS ese día (me gusta, comentarios, vistas...).

    Instagram, Facebook y TikTok solo entregan totales; lo que sumó un día sale de la diferencia con la foto
    anterior (`whatsapp/metricas_diarias.diferencias`). None = la red no lo da o falta el permiso (nunca 0); las
    métricas que faltaron por permiso van en `faltan`. Se guardan 13 meses (`RETENCION_FOTOS_MESES`). Diseño:
    staging_diseno/propuestas/reportes_y_pauta.md § 3."""
    sesion = models.ForeignKey(
        'whatsapp.SesionWhatsApp', on_delete=models.CASCADE,
        related_name='metricas_publicacion', verbose_name='Cuenta'
    )
    red = models.CharField('Red', max_length=20, choices=REDES_METRICA)
    publicacion_id = models.CharField('ID de la publicación', max_length=150)
    fecha = models.DateField('Día de la foto')
    tipo = models.CharField('Tipo', max_length=20, blank=True, default='')
    publicada_en = models.DateTimeField('Publicada el', null=True, blank=True)
    texto_corto = models.CharField('Texto', max_length=200, blank=True, default='')
    enlace = models.CharField('Enlace', max_length=500, blank=True, default='')
    miniatura = models.CharField('Miniatura', max_length=500, blank=True, default='')
    me_gusta = models.PositiveBigIntegerField('Me gusta', null=True, blank=True)
    comentarios = models.PositiveBigIntegerField('Comentarios', null=True, blank=True)
    compartidos = models.PositiveBigIntegerField('Compartidos', null=True, blank=True)
    guardados = models.PositiveBigIntegerField('Guardados', null=True, blank=True)
    vistas = models.PositiveBigIntegerField('Vistas', null=True, blank=True)
    alcance = models.PositiveBigIntegerField('Alcance', null=True, blank=True)
    faltan = models.JSONField('Métricas que faltaron por permiso', default=list, blank=True)

    class Meta:
        verbose_name = 'Métrica diaria de publicación'
        verbose_name_plural = 'Métricas diarias de publicaciones'
        ordering = ['-fecha', 'id']
        indexes = [
            models.Index(fields=['sesion', 'fecha'], name='whatsapp_metpub_sesion_fecha'),
            models.Index(fields=['red', 'fecha'], name='whatsapp_metpub_red_fecha'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['sesion', 'red', 'publicacion_id', 'fecha'], name='whatsapp_metpub_unica'),
        ]

    def __str__(self):
        return f"{self.get_red_display()} · {self.publicacion_id} · {self.fecha:%Y-%m-%d}"


class MetricaCuentaDia(ModeloBase):
    """Un día de una cuenta: lo SUMADO ese día (no acumulado), orgánico o de pauta, y cómo salió la colecta.

    Alimenta los totales, el gráfico diario y los avisos de "Falta permiso" sin sumar fotos en cada visita.
    `origen` dice si el día salió de la diferencia entre fotos o si la red lo dio por día (YouTube, LinkedIn,
    pauta). `motivo` es un texto fijo para la persona: nunca el error crudo ni un token. Se guarda 37 meses."""
    sesion = models.ForeignKey(
        'whatsapp.SesionWhatsApp', on_delete=models.CASCADE,
        related_name='metricas_cuenta', verbose_name='Cuenta'
    )
    fuente = models.CharField('Fuente', max_length=10, choices=FUENTES_METRICA)
    red = models.CharField('Red', max_length=20, choices=REDES_METRICA)
    fecha = models.DateField('Día')
    me_gusta = models.BigIntegerField('Me gusta', null=True, blank=True)
    comentarios = models.BigIntegerField('Comentarios', null=True, blank=True)
    compartidos = models.BigIntegerField('Compartidos', null=True, blank=True)
    vistas = models.BigIntegerField('Vistas', null=True, blank=True)
    alcance = models.BigIntegerField('Alcance', null=True, blank=True)
    seguidores = models.BigIntegerField('Seguidores', null=True, blank=True)
    gasto = models.DecimalField('Gasto', max_digits=14, decimal_places=2, null=True, blank=True)
    moneda = models.CharField('Moneda', max_length=8, blank=True, default='')
    estado = models.CharField('Estado de la colecta', max_length=20, choices=ESTADOS_COLECTA, default='completo')
    motivo = models.CharField('Motivo', max_length=300, blank=True, default='')
    llamadas = models.PositiveSmallIntegerField('Llamadas a la red', default=0)
    origen = models.CharField('Origen del dato', max_length=10, choices=ORIGENES_METRICA, default='foto')
    capturado_en = models.DateTimeField('Capturado el', null=True, blank=True)

    class Meta:
        verbose_name = 'Métrica diaria de cuenta'
        verbose_name_plural = 'Métricas diarias de cuentas'
        ordering = ['-fecha', 'id']
        indexes = [
            models.Index(fields=['fuente', 'fecha'], name='whatsapp_metcta_fuente_fecha'),
            models.Index(fields=['red', 'fecha'], name='whatsapp_metcta_red_fecha'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['sesion', 'fuente', 'fecha'], name='whatsapp_metcuenta_unica'),
        ]

    def __str__(self):
        return f"{self.get_fuente_display()} · cuenta {self.sesion_id} · {self.fecha:%Y-%m-%d}"


class MetricaAnuncioDia(ModeloBase):
    """Un día de un anuncio de Meta según la Marketing API (`ads_read`): gasto, impresiones, alcance, clics y lo que
    Meta cuenta como chats y compras. Solo cifras agregadas, sin datos de personas. Se une con `ToqueCampana` por
    `anuncio_id` para el costo por chat y por venta (`whatsapp/metricas_diarias.py`). Se guarda 37 meses."""
    sesion = models.ForeignKey(
        'whatsapp.SesionWhatsApp', on_delete=models.CASCADE,
        related_name='metricas_anuncio', verbose_name='Cuenta'
    )
    cuenta_publicitaria = models.CharField('Cuenta publicitaria', max_length=40)
    fecha = models.DateField('Día')
    campana_id = models.CharField('ID de la campaña', max_length=100, blank=True, default='')
    campana_nombre = models.CharField('Campaña', max_length=300, blank=True, default='')
    conjunto_id = models.CharField('ID del conjunto', max_length=100, blank=True, default='')
    conjunto_nombre = models.CharField('Conjunto de anuncios', max_length=300, blank=True, default='')
    anuncio_id = models.CharField('ID del anuncio', max_length=100)
    anuncio_nombre = models.CharField('Anuncio', max_length=300, blank=True, default='')
    moneda = models.CharField('Moneda', max_length=8, blank=True, default='')
    gasto = models.DecimalField('Gasto', max_digits=14, decimal_places=2, default=0)
    impresiones = models.BigIntegerField('Impresiones', null=True, blank=True)
    alcance = models.BigIntegerField('Alcance', null=True, blank=True)
    clics = models.BigIntegerField('Clics', null=True, blank=True)
    frecuencia = models.DecimalField('Frecuencia', max_digits=8, decimal_places=4, null=True, blank=True)
    chats_meta = models.IntegerField('Chats según Meta', null=True, blank=True)
    valor_compras_meta = models.DecimalField('Valor de compras según Meta', max_digits=14, decimal_places=2,
                                             null=True, blank=True)
    acciones = models.JSONField('Acciones (lista blanca)', default=dict, blank=True)
    atribucion = models.CharField('Atribución', max_length=40, blank=True, default='')
    capturado_en = models.DateTimeField('Capturado el', null=True, blank=True)

    class Meta:
        verbose_name = 'Métrica diaria de anuncio'
        verbose_name_plural = 'Métricas diarias de anuncios'
        ordering = ['-fecha', 'id']
        indexes = [
            models.Index(fields=['sesion', 'fecha'], name='whatsapp_metanu_sesion_fecha'),
            models.Index(fields=['campana_id', 'fecha'], name='whatsapp_metanu_campana_fecha'),
            models.Index(fields=['anuncio_id'], name='whatsapp_metanu_anuncio'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['cuenta_publicitaria', 'anuncio_id', 'fecha'],
                                    name='whatsapp_metanuncio_unica'),
        ]

    def __str__(self):
        return f"{self.anuncio_nombre or self.anuncio_id} · {self.fecha:%Y-%m-%d}"


TIPOS_HALLAZGO_PAUTA = (
    ('costo_chat_sube', 'Costo por chat sube'),
    ('gasta_sin_chats', 'Gasta sin chats'),
    ('cansancio', 'Cansancio del anuncio'),
    ('mejor_creativo', 'Mejor creativo'),
    ('datos_incompletos', 'Datos incompletos'),
    ('propuesta', 'Propuesta de cambio'),
)
NIVELES_HALLAZGO_PAUTA = (
    ('alerta', 'Alerta'),
    ('oportunidad', 'Oportunidad'),
    ('aviso', 'Aviso'),
)
ESTADOS_HALLAZGO_PAUTA = (
    ('nuevo', 'Nueva'),
    ('lo_hare', 'Lo haré'),
    ('descartado', 'Descartada'),
    ('aplicado', 'Aplicada'),
    ('anulado', 'Anulada'),
)


class HallazgoPauta(ModeloBase):
    """Una alerta, oportunidad o aviso de "Pauta con IA" (lote P2a) sobre un anuncio o una cuenta publicitaria.

    Lo calcula `whatsapp/pauta_monitor.py` con reglas fijas a partir de `MetricaAnuncioDia`, `ToqueCampana` y
    `MetricaCuentaDia`, al final del colector `--pauta`; nunca llama a Meta. `evidencia` guarda los números y fechas en
    que se basa. `texto_ia` es la explicación de la IA, solo si cada número que cita está en la evidencia. `accion` y
    `efecto` quedan para P2c. Diseño: staging_diseno/propuestas/pauta_con_ia.md § 3 y A.3."""
    sesion = models.ForeignKey(
        'whatsapp.SesionWhatsApp', on_delete=models.CASCADE,
        related_name='hallazgos_pauta', verbose_name='Cuenta'
    )
    cuenta_publicitaria = models.CharField('Cuenta publicitaria', max_length=40)
    tipo = models.CharField('Tipo', max_length=20, choices=TIPOS_HALLAZGO_PAUTA)
    nivel = models.CharField('Nivel', max_length=12, choices=NIVELES_HALLAZGO_PAUTA)
    campana_id = models.CharField('ID de la campaña', max_length=100, blank=True, default='')
    campana_nombre = models.CharField('Campaña', max_length=300, blank=True, default='')
    conjunto_id = models.CharField('ID del conjunto', max_length=100, blank=True, default='')
    conjunto_nombre = models.CharField('Conjunto de anuncios', max_length=300, blank=True, default='')
    anuncio_id = models.CharField('ID del anuncio', max_length=100, blank=True, default='')
    anuncio_nombre = models.CharField('Anuncio', max_length=300, blank=True, default='')
    desde = models.DateField('Desde')
    hasta = models.DateField('Hasta')
    evidencia = models.JSONField('Evidencia', default=dict, blank=True)
    texto_ia = models.TextField('Explicación de la IA', blank=True, default='')
    ia_leido_en = models.DateTimeField('Leído con IA el', null=True, blank=True)
    accion = models.JSONField('Acción propuesta', default=dict, blank=True)
    efecto = models.JSONField('Efecto esperado', default=dict, blank=True)
    estado = models.CharField('Estado', max_length=15, choices=ESTADOS_HALLAZGO_PAUTA, default='nuevo')
    decidido_por = models.ForeignKey(
        'autenticacion.Usuario', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Decidido por'
    )
    decidido_en = models.DateTimeField('Decidido el', null=True, blank=True)

    class Meta:
        verbose_name = 'Hallazgo de pauta'
        verbose_name_plural = 'Hallazgos de pauta'
        ordering = ['-hasta', 'id']
        indexes = [
            models.Index(fields=['sesion', 'estado'], name='whatsapp_hallpauta_ses_est'),
            models.Index(fields=['anuncio_id', 'tipo'], name='whatsapp_hallpauta_anu_tipo'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['cuenta_publicitaria', 'anuncio_id', 'tipo', 'desde'],
                                    condition=models.Q(status=True), name='whatsapp_hallpauta_unico'),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.anuncio_nombre or self.cuenta_publicitaria} · {self.hasta:%Y-%m-%d}"


class HistoriaSocial(ModeloBase):
    """Historia de Instagram o Facebook copiada mientras estaba activa (Graph solo las entrega 24 horas).

    Las llena `whatsapp/historias_sociales.py` desde `cron_jobs/capturar_historias.py`; la pestaña Historias de
    Publicaciones lee de aquí y nunca llama a Graph. Una por red e id externo."""
    RED_CHOICES = (('instagram', 'Instagram'), ('facebook', 'Facebook'))
    TIPO_CHOICES = (('IMAGE', 'Imagen'), ('VIDEO', 'Video'))

    sesion = models.ForeignKey(SesionWhatsApp, on_delete=models.CASCADE, related_name='historias_sociales',
                               verbose_name='Cuenta')
    red = models.CharField('Red', max_length=20, choices=RED_CHOICES)
    id_externo = models.CharField('ID de la historia', max_length=150)
    tipo = models.CharField('Tipo', max_length=10, choices=TIPO_CHOICES, default='IMAGE')
    imagen_url = models.TextField('Imagen o miniatura', blank=True, default='')
    permalink = models.TextField('Enlace', blank=True, default='')
    fecha_publicacion = models.DateTimeField('Publicada')
    fecha_vencimiento = models.DateTimeField('Vence')
    visto_en = models.DateTimeField('Vista activa por última vez', null=True, blank=True)
    metricas = models.JSONField('Métricas', default=dict, blank=True)

    class Meta:
        verbose_name = 'Historia social'
        verbose_name_plural = 'Historias sociales'
        ordering = ['-fecha_publicacion', '-id']
        constraints = [models.UniqueConstraint(fields=['red', 'id_externo'], name='whatsapp_historia_red_externo_uniq')]
        indexes = [models.Index(fields=['sesion', 'fecha_publicacion'], name='whatsapp_historia_sesion_fecha')]

    def __str__(self):
        return f"{self.get_red_display()} · {self.id_externo}"


class FichaTecnica(ModeloBase):
    """Reglas técnicas de una red y un tipo de pieza (medidas, límites de texto, video): la única fuente que usan la IA al
    crear contenido y la revisión antes de aprobar (`whatsapp/fichas_tecnicas.py`). Las edita solo el administrador
    de la plataforma y valen para todas las marcas (decisión del dueño del 2026-12-05)."""
    RED_CHOICES = (('instagram', 'Instagram'), ('facebook', 'Facebook'), ('tiktok', 'TikTok'), ('linkedin', 'LinkedIn'),
                   ('youtube', 'YouTube'))
    TIPO_CHOICES = (('publicacion', 'Publicación'), ('historia', 'Historia'), ('carrusel', 'Carrusel'), ('reel', 'Reel'))

    red = models.CharField('Red', max_length=12, choices=RED_CHOICES)
    tipo = models.CharField('Tipo de pieza', max_length=12, choices=TIPO_CHOICES)
    ancho = models.PositiveIntegerField('Ancho recomendado (px)', default=1080)
    alto = models.PositiveIntegerField('Alto recomendado (px)', default=1350)
    ancho_minimo = models.PositiveIntegerField('Ancho mínimo (px)', default=320)
    proporcion_min = models.DecimalField('Proporción mínima (ancho/alto)', max_digits=5, decimal_places=3, default=0.8)
    proporcion_max = models.DecimalField('Proporción máxima (ancho/alto)', max_digits=5, decimal_places=3, default=1.91)
    peso_max_mb = models.PositiveSmallIntegerField('Peso máximo (MB)', default=8)
    formatos = models.CharField('Formatos aceptados', max_length=60, blank=True, default='JPEG')
    limite_texto = models.PositiveIntegerField('Límite de caracteres', default=2200)
    limite_hashtags = models.PositiveSmallIntegerField('Límite de hashtags', default=30)
    publica_texto = models.BooleanField('El texto se publica', default=True)
    enlaces_funcionan = models.BooleanField('Los enlaces se pueden tocar', default=False)
    imagenes_min = models.PositiveSmallIntegerField('Imágenes mínimas', default=1)
    imagenes_max = models.PositiveSmallIntegerField('Imágenes máximas', default=1)
    duracion_min = models.PositiveSmallIntegerField('Duración mínima (s)', null=True, blank=True)
    duracion_max = models.PositiveSmallIntegerField('Duración máxima (s)', null=True, blank=True)
    buenas_practicas = models.TextField('Buenas prácticas para la IA', blank=True, default='')

    class Meta:
        verbose_name = 'Ficha técnica'
        verbose_name_plural = 'Fichas técnicas'
        ordering = ['red', 'tipo']
        constraints = [models.UniqueConstraint(fields=['red', 'tipo'], condition=Q(status=True),
                                               name='whatsapp_ficha_red_tipo_uniq')]

    def __str__(self):
        return f"{self.get_red_display()} · {self.get_tipo_display()}"


TIPO_INTERACCION_HISTORIA_CHOICES = (('respuesta', 'Respondió a tu historia'), ('mencion', 'Te mencionó en su historia'))


class InteraccionHistoria(ModeloBase):
    """Mensaje directo que llegó respondiendo a una historia o mencionando a la cuenta en la suya.

    Lo crea `procesar_mensaje` con `_story_id` / `_mencion_historia` del webhook de Instagram y Messenger. El chat lo
    pinta como «Respondió a tu historia» con su miniatura y la pestaña Historias de Publicaciones cuenta las respuestas
    por `id_historia` (el `id_externo` de `HistoriaSocial`)."""
    mensaje = models.OneToOneField(MensajeWhatsApp, on_delete=models.CASCADE, related_name='interaccion_historia',
                                   verbose_name='Mensaje')
    tipo = models.CharField('Tipo', max_length=10, choices=TIPO_INTERACCION_HISTORIA_CHOICES, default='respuesta')
    id_historia = models.CharField('ID de la historia', max_length=150, blank=True, default='', db_index=True)
    imagen_url = models.TextField('Imagen que entregó Meta', blank=True, default='')
    creado = models.DateTimeField('Creado', auto_now_add=True)

    class Meta:
        verbose_name = 'Interacción con historia'
        verbose_name_plural = 'Interacciones con historias'

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.id_historia or '-'}"

    @cached_property
    def historia(self):
        if not self.id_historia:
            return None
        return HistoriaSocial.objects.filter(id_externo=self.id_historia, status=True).first()

    @cached_property
    def miniatura(self):
        historia = self.historia
        return (historia.imagen_url if historia and historia.imagen_url else '') or self.imagen_url or ''


# ----------------------------------------------------------------------------
# Planificador de contenido (Contenido › Planificador, /publicaciones/planificador/)
# ----------------------------------------------------------------------------

TONOS_CONTENIDO = (
    ('cercano', 'Cercano'),
    ('formal', 'Formal'),
    ('amigable', 'Amigable'),
    ('vendedor', 'Vendedor'),
    ('profesional', 'Profesional'),
)


def ruta_medio_planificador(instancia, nombre):
    """`planificador/u<usuario>/<aaaa>/<mm>/<uuid4>.jpg`. Meta descarga la imagen por URL pública: el nombre no se
    puede adivinar y la carpeta no se lista. El archivo siempre se guarda como JPEG (`whatsapp/planificador.py`)."""
    import uuid
    ahora = timezone.now()
    return f'planificador/u{instancia.usuario_creacion_id or 0}/{ahora:%Y}/{ahora:%m}/{uuid.uuid4().hex}.jpg'


def ruta_video_planificador(instancia, nombre):
    """`planificador/u<usuario>/<aaaa>/<mm>/<uuid4>.mp4`: el MP4 que arma la cola de reels (`whatsapp/reel_cola.py`)."""
    import uuid
    ahora = timezone.now()
    return f'planificador/u{instancia.usuario_creacion_id or 0}/{ahora:%Y}/{ahora:%m}/{uuid.uuid4().hex}.mp4'


EXTENSIONES_VIDEO_SUBIDO = ('mp4', 'mov', 'webm')


def ruta_video_subido(instancia, nombre):
    """`planificador/u<usuario>/<aaaa>/<mm>/<uuid4>.<mp4|mov|webm>`: el video que sube la persona para su pieza."""
    import uuid
    extension = str(nombre or '').rsplit('.', 1)[-1].lower()
    extension = extension if extension in EXTENSIONES_VIDEO_SUBIDO else 'mp4'
    ahora = timezone.now()
    return f'planificador/u{instancia.usuario_creacion_id or 0}/{ahora:%Y}/{ahora:%m}/{uuid.uuid4().hex}.{extension}'


def ruta_musica_planificador(instancia, nombre):
    """`planificador/u<usuario>/<aaaa>/<mm>/<uuid4>.mp3` (o `.m4a`): la música que sube el cliente para su reel."""
    import uuid
    ahora = timezone.now()
    extension = 'm4a' if str(nombre or '').lower().endswith('.m4a') else 'mp3'
    return f'planificador/u{instancia.usuario_creacion_id or 0}/{ahora:%Y}/{ahora:%m}/{uuid.uuid4().hex}.{extension}'


class PlanContenido(ModeloBase):
    """Plan de contenido: periodo, cuentas y preferencias con las que la IA propone piezas (lote 3). En el lote 1
    solo existe la tabla; las piezas se crean a mano y quedan sin plan. Ver .ai/docs/planificador_contenido.md."""
    IMAGENES_CHOICES = (('ia', 'Generarlas con IA'), ('propias', 'Fotos propias'), ('ideas', 'Solo ideas de imagen'))
    ESTADO_CHOICES = (('generando', 'Generando'), ('propuesto', 'Propuesto'), ('activo', 'Activo'),
                      ('cerrado', 'Cerrado'), ('error', 'Error'))

    nombre = models.CharField('Nombre', max_length=120)
    objetivo = models.TextField('Objetivo', blank=True, default='')
    fecha_inicio = models.DateField('Desde')
    fecha_fin = models.DateField('Hasta')
    cuentas = models.ManyToManyField(SesionWhatsApp, blank=True, related_name='planes_contenido', verbose_name='Cuentas')
    piezas_por_semana = models.PositiveSmallIntegerField('Piezas por semana', default=3)
    tipos = models.JSONField('Tipos de pieza', default=list, blank=True)
    tono = models.CharField('Tono', max_length=20, choices=TONOS_CONTENIDO, default='cercano')
    imagenes = models.CharField('Imágenes', max_length=10, choices=IMAGENES_CHOICES, default='propias')
    estado = models.CharField('Estado', max_length=12, choices=ESTADO_CHOICES, default='propuesto')
    modelo_ia = models.CharField('Modelo de IA', max_length=80, blank=True, default='')
    costo_estimado_usd = models.DecimalField('Costo estimado (USD)', max_digits=10, decimal_places=4, default=0)
    error_generacion = models.CharField('Error al generar', max_length=300, blank=True, default='')

    class Meta:
        verbose_name = 'Plan de contenido'
        verbose_name_plural = 'Planes de contenido'

    def __str__(self):
        return self.nombre


class PublicacionProgramada(ModeloBase):
    """Pieza del planificador: texto, imagen y hora. Sale sola por `cron_jobs/publicar_programadas.py` solo si está
    aprobada y su contenido coincide con `huella_aprobada`. Una fila de `DestinoPublicacion` por cuenta destino.

    `video_subido` es el video que sube la persona (no el que arma la cola de reels, `video`): hoy lo usa el tipo
    `video` en TikTok y sirve para publicación, historia o reel en otras redes. `opciones_red` guarda por red lo que
    eligió la persona (en TikTok, privacidad, interacciones y contenido comercial) y, en `video`, las medidas del video
    subido. Ver .ai/docs/planificador_contenido.md § Video propio en TikTok."""
    TIPO_CHOICES = (('publicacion', 'Publicación'), ('historia', 'Historia'), ('reel', 'Reel'), ('carrusel', 'Carrusel'),
                    ('video', 'Video'))
    ESTADO_CHOICES = (('borrador', 'Borrador'), ('programada', 'Programada'), ('publicando', 'Publicando'),
                      ('publicada', 'Publicada'), ('error', 'Error'))
    EXTENSIONES_IMAGEN = ('jpg', 'jpeg', 'png', 'webp')
    FORMATO_CHOICES = (('vertical', 'Vertical'), ('horizontal', 'Horizontal'))

    plan = models.ForeignKey(PlanContenido, on_delete=models.SET_NULL, null=True, blank=True, related_name='piezas',
                             verbose_name='Plan')
    marca = models.ForeignKey('crm.Marca', on_delete=models.SET_NULL, null=True, blank=True, related_name='piezas',
                              verbose_name='Marca')
    tipo = models.CharField('Tipo', max_length=12, choices=TIPO_CHOICES, default='publicacion')
    titulo = models.CharField('Título', max_length=120)
    texto = models.TextField('Texto', blank=True, default='')
    enlace = models.URLField('Enlace', max_length=500, blank=True, default='')
    imagen = models.ImageField('Imagen', upload_to=ruta_medio_planificador, max_length=200, blank=True,
                               validators=[FileExtensionValidator(list(EXTENSIONES_IMAGEN)), validate_file_size_20mb])
    idea_imagen = models.TextField('Idea de imagen', blank=True, default='')
    datos_ia = models.JSONField('Datos de la IA', default=dict, blank=True)
    generado_con_ia = models.BooleanField('Hecha con IA', default=False)
    estado = models.CharField('Estado', max_length=12, choices=ESTADO_CHOICES, default='borrador')
    programada_para = models.DateTimeField('Programada para')
    aprobada_por = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                     verbose_name='Aprobada por')
    aprobada_en = models.DateTimeField('Aprobada el', null=True, blank=True)
    huella_aprobada = models.CharField('Huella de lo aprobado', max_length=64, blank=True, default='')
    motivo_error = models.CharField('Motivo del error', max_length=500, blank=True, default='')
    video = models.FileField('Video', upload_to=ruta_video_planificador, max_length=200, blank=True,
                             validators=[FileExtensionValidator(['mp4', 'mov']), validate_file_size_100mb])
    duracion_seg = models.PositiveSmallIntegerField('Duración (segundos)', null=True, blank=True)
    formato = models.CharField('Formato del video', max_length=12, choices=FORMATO_CHOICES, blank=True, default='')
    guion = models.JSONField('Guion del reel', default=dict, blank=True)
    musica = models.FileField('Música', upload_to=ruta_musica_planificador, max_length=200, blank=True,
                              validators=[FileExtensionValidator(['mp3', 'm4a']), validate_file_size_15mb])
    video_subido = models.FileField('Video subido', upload_to=ruta_video_subido, max_length=200, blank=True,
                                    validators=[FileExtensionValidator(list(EXTENSIONES_VIDEO_SUBIDO)),
                                                validate_file_size_100mb])
    opciones_red = models.JSONField('Opciones por red', default=dict, blank=True)

    class Meta:
        verbose_name = 'Publicación programada'
        verbose_name_plural = 'Publicaciones programadas'
        ordering = ['programada_para', 'id']
        indexes = [models.Index(fields=['estado', 'programada_para'], name='whatsapp_pubprog_estado_fecha')]

    def __str__(self):
        return self.titulo


class DestinoPublicacion(ModeloBase):
    """Una red y cuenta de una pieza, con su propio estado, reintentos, reserva (lease) e ids de Graph."""
    RED_CHOICES = (('instagram', 'Instagram'), ('facebook', 'Facebook'), ('tiktok', 'TikTok'), ('linkedin', 'LinkedIn'),
                   ('youtube', 'YouTube'))
    ESTADO_CHOICES = (('pendiente', 'Pendiente'), ('publicando', 'Publicando'), ('publicada', 'Publicada'),
                      ('error', 'Error'), ('revisar', 'Revisar'), ('enviada', 'Enviada como borrador'))

    publicacion = models.ForeignKey(PublicacionProgramada, on_delete=models.CASCADE, related_name='destinos',
                                    verbose_name='Pieza')
    sesion = models.ForeignKey(SesionWhatsApp, on_delete=models.CASCADE, related_name='destinos_programados',
                               verbose_name='Cuenta')
    red = models.CharField('Red', max_length=20, choices=RED_CHOICES)
    estado = models.CharField('Estado', max_length=12, choices=ESTADO_CHOICES, default='pendiente')
    proximo_intento = models.DateTimeField('Próximo intento', null=True, blank=True)
    intentos = models.PositiveSmallIntegerField('Intentos fallidos', default=0)
    max_intentos = models.PositiveSmallIntegerField('Máximo de intentos', default=3)
    bloqueado_hasta = models.DateTimeField('Reservado hasta', null=True, blank=True)
    bloqueado_por = models.CharField('Reservado por', max_length=60, blank=True, default='')
    id_contenedor = models.CharField('ID del contenedor', max_length=100, blank=True, default='')
    id_externo = models.CharField('ID en la red', max_length=150, blank=True, default='')
    enlace_publicado = models.TextField('Enlace publicado', blank=True, default='')
    publicada_en = models.DateTimeField('Publicada el', null=True, blank=True)
    ultimo_intento = models.DateTimeField('Último intento', null=True, blank=True)
    error_codigo = models.CharField('Código de error', max_length=40, blank=True, default='')
    error_detalle = models.CharField('Detalle del error', max_length=500, blank=True, default='')

    class Meta:
        verbose_name = 'Destino de publicación'
        verbose_name_plural = 'Destinos de publicación'
        ordering = ['id']
        indexes = [models.Index(fields=['estado', 'proximo_intento'], condition=Q(status=True),
                                name='whatsapp_destino_cola')]
        constraints = [
            models.UniqueConstraint(fields=['publicacion', 'sesion'], condition=Q(status=True),
                                    name='whatsapp_destino_pub_sesion_uniq'),
            models.UniqueConstraint(fields=['red', 'id_externo'], condition=~Q(id_externo=''),
                                    name='whatsapp_destino_red_externo_uniq'),
        ]

    def __str__(self):
        return f"{self.get_red_display()} · {self.publicacion_id}"


class MedioPublicacion(ModeloBase):
    """Una imagen de un carrusel (de 2 a 10), en su orden. Se guarda como JPEG con la misma ruta que la imagen de la pieza
    (`ruta_medio_planificador`): Meta la descarga por URL pública. Ver .ai/docs/planificador_contenido.md § Carruseles."""
    EXTENSIONES_IMAGEN = ('jpg', 'jpeg', 'png')

    publicacion = models.ForeignKey(PublicacionProgramada, on_delete=models.CASCADE, related_name='medios',
                                    verbose_name='Pieza')
    imagen = models.ImageField('Imagen', upload_to=ruta_medio_planificador, max_length=200, blank=True,
                               validators=[FileExtensionValidator(list(EXTENSIONES_IMAGEN)), validate_file_size_20mb])
    orden = models.PositiveSmallIntegerField('Orden', default=0)
    texto_alternativo = models.CharField('Texto alternativo', max_length=300, blank=True, default='')

    class Meta:
        verbose_name = 'Imagen de carrusel'
        verbose_name_plural = 'Imágenes de carrusel'
        ordering = ['orden', 'id']
        indexes = [models.Index(fields=['publicacion', 'orden'], name='whatsapp_medio_pub_orden')]

    def __str__(self):
        return f'Imagen {self.orden + 1} de la pieza {self.publicacion_id}'


class TrabajoVideo(ModeloBase):
    """Un armado de reel en la cola (`whatsapp/reel_cola.py`, cron cada minuto): uno a la vez en todo el servidor. `guion`
    guarda lo que se arma (imágenes, textos, música y marca) tal como estaba al ponerlo en cola. `cliente` es el dueño de
    las cuentas de la pieza: sobre él se cuenta el tope de reels del mes. Ver .ai/docs/planificador_contenido.md § Reels."""
    ESTADO_CHOICES = (('pendiente', 'Pendiente'), ('procesando', 'Procesando'), ('listo', 'Listo'), ('error', 'Error'))

    publicacion = models.ForeignKey(PublicacionProgramada, on_delete=models.CASCADE, related_name='trabajos_video',
                                    verbose_name='Pieza')
    cliente = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                verbose_name='Cliente')
    estado = models.CharField('Estado', max_length=12, choices=ESTADO_CHOICES, default='pendiente')
    guion = models.JSONField('Guion', default=dict, blank=True)
    intentos = models.PositiveSmallIntegerField('Intentos', default=0)
    bloqueado_hasta = models.DateTimeField('Reservado hasta', null=True, blank=True)
    bloqueado_por = models.CharField('Reservado por', max_length=60, blank=True, default='')
    segundos_render = models.FloatField('Segundos de armado', null=True, blank=True)
    motivo_error = models.CharField('Motivo del error', max_length=300, blank=True, default='')

    class Meta:
        verbose_name = 'Armado de video'
        verbose_name_plural = 'Armados de video'
        ordering = ['id']
        indexes = [models.Index(fields=['estado', 'fecha_registro'], condition=Q(status=True),
                                name='whatsapp_trabvideo_cola'),
                   models.Index(fields=['cliente', 'fecha_registro'], name='whatsapp_trabvideo_cliente')]

    def __str__(self):
        return f'Video de la pieza {self.publicacion_id} ({self.get_estado_display()})'


TIPO_BORRADOR_IA_CHOICES = (('publicacion', 'Publicación'), ('historia', 'Historia'), ('video', 'Video'))


class BorradorCrearIA(ModeloBase):
    """Lo que alguien deja a medias en «Crear con IA» (`whatsapp/funciones_borradores_ia.py`): se guarda solo tras cada
    generación o cambio, para que recargar no pierda lo pagado. `datos` es el estado de la pantalla (idea, textos, diseño,
    copy, redes y paso); `imagenes`, las imágenes ya pasadas a disco con su token. Al enviar a publicación queda enlazado
    a la pieza y sale de la lista. Sin actividad en 30 días se da de baja con sus archivos. Ver
    .ai/docs/planificador_contenido.md § Borradores de Crear con IA."""
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='borradores_crear_ia',
                                verbose_name='Usuario')
    perfil = models.ForeignKey('crm.PerfilNegocioIA', on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='+', verbose_name='Cliente')
    marca = models.ForeignKey('crm.Marca', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                              verbose_name='Marca')
    tipo = models.CharField('Tipo', max_length=12, choices=TIPO_BORRADOR_IA_CHOICES, default='publicacion')
    titulo = models.CharField('Título', max_length=120, blank=True, default='')
    datos = models.JSONField('Estado de la pantalla', default=dict, blank=True)
    imagenes = models.JSONField('Imágenes guardadas', default=list, blank=True)
    miniatura = models.ImageField('Miniatura', upload_to='crear_ia/miniaturas/%Y/%m', blank=True, null=True,
                                  validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp']),
                                              validate_file_size_3mb])
    pieza = models.ForeignKey(PublicacionProgramada, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='+', verbose_name='Pieza enviada')
    fecha_actividad = models.DateTimeField('Última actividad', default=timezone.now)

    class Meta:
        verbose_name = 'Borrador de Crear con IA'
        verbose_name_plural = 'Borradores de Crear con IA'
        ordering = ['-fecha_actividad']
        indexes = [models.Index(fields=['usuario', 'fecha_actividad'], name='whatsapp_borradoria_usuario')]

    def __str__(self):
        return self.titulo or f'Borrador {self.pk}'


class NotaInterna(ModeloBase):
    """Nota del equipo dentro de una conversación, con @menciones. Nunca se envía al cliente: vive en su propia tabla,
    no en `MensajeWhatsApp`, así ningún camino de envío (webhooks, API, campañas, IA) puede tomarla por un mensaje."""
    conversacion = models.ForeignKey(ConversacionWhatsApp, on_delete=models.CASCADE, related_name='notas_internas',
                                     verbose_name='Conversación')
    contacto = models.ForeignKey(Contacto, on_delete=models.CASCADE, related_name='notas_internas', verbose_name='Contacto')
    texto = models.TextField('Nota', max_length=2000)
    menciones = models.ManyToManyField(Usuario, blank=True, related_name='notas_donde_me_mencionan', verbose_name='Menciones')

    class Meta:
        verbose_name = 'Nota interna'
        verbose_name_plural = 'Notas internas'
        ordering = ['fecha_registro', 'id']
        indexes = [
            models.Index(fields=['conversacion', 'fecha_registro'], name='whatsapp_nota_conv_fecha'),
            models.Index(fields=['contacto', 'fecha_registro'], name='whatsapp_nota_contacto_fecha'),
        ]

    def __str__(self):
        return f"Nota {self.pk} · conversación {self.conversacion_id}"


class ActividadPipeline(ModeloBase):
    """Próximo paso de una oportunidad: llamar, escribir, reunión o tarea, con vencimiento y responsable."""
    TIPOS = (('llamar', 'Llamar'), ('escribir', 'Escribir'), ('reunion', 'Reunión'), ('tarea', 'Tarea'))

    card = models.ForeignKey(ConversacionEnPipeline, on_delete=models.CASCADE, related_name='actividades',
                             verbose_name='Oportunidad')
    tipo = models.CharField('Tipo', max_length=12, choices=TIPOS)
    titulo = models.CharField('Título', max_length=200, blank=True, default='')
    vence_en = models.DateTimeField('Vence', db_index=True)
    responsable = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='actividades_pipeline', verbose_name='Responsable')
    hecha = models.BooleanField('Hecha', default=False)
    fecha_hecha = models.DateTimeField('Fecha en que se hizo', null=True, blank=True)
    hecha_por = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                  verbose_name='Hecha por')
    turno = models.ForeignKey('agenda.Turno', on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='actividades', verbose_name='Cita ligada')

    class Meta:
        verbose_name = 'Actividad de pipeline'
        verbose_name_plural = 'Actividades de pipeline'
        ordering = ['vence_en', 'id']
        indexes = [
            models.Index(fields=['card', 'hecha', 'vence_en'], name='whatsapp_actividad_card_pend'),
            models.Index(fields=['responsable', 'vence_en'], name='whatsapp_actividad_resp_pend',
                         condition=models.Q(hecha=False)),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.vence_en:%Y-%m-%d %H:%M}"


class MenuBienvenidaSocial(ModeloBase):
    """Preguntas de arranque y menú fijo de una cuenta de Instagram. `preguntas` y `menu` son el borrador; `huella_publicada` es el
    resumen de lo último que Meta aceptó (si coincide con el borrador no se vuelve a publicar) y `publicado` guarda esa copia, la única
    que se usa para responder a los toques. Lógica en `menu_bienvenida.py`."""
    sesion = models.OneToOneField(SesionWhatsApp, on_delete=models.CASCADE, related_name='menu_bienvenida', verbose_name='Cuenta')
    preguntas = models.JSONField('Preguntas de arranque', default=list, blank=True)
    menu = models.JSONField('Menú fijo', default=list, blank=True)
    huella_publicada = models.CharField('Huella de lo publicado', max_length=64, blank=True, default='')
    publicado = models.JSONField('Copia de lo publicado', default=dict, blank=True)
    publicado_en = models.DateTimeField('Publicado en', null=True, blank=True)
    error_publicacion = models.CharField('Último error al publicar', max_length=200, blank=True, default='')

    class Meta:
        verbose_name = 'Menú de bienvenida'
        verbose_name_plural = 'Menús de bienvenida'

    def __str__(self):
        return f'Menú de bienvenida de la cuenta {self.sesion_id}'


RANGOS_HISTORIAL = (
    ('90d', 'Últimos 90 días'),
    ('1a', 'Último año'),
    ('todo', 'Todo lo disponible'),
    ('fechas', 'Entre dos fechas'),
)

ESTADOS_HISTORIAL = (
    ('en_cola', 'En cola'),
    ('corriendo', 'Trayendo'),
    ('pausa_cupo', 'En pausa por cupo'),
    ('terminado', 'Terminado'),
    ('error', 'Con error'),
)

ESTADOS_HISTORIAL_ACTIVOS = ('en_cola', 'corriendo', 'pausa_cupo')

FASES_HISTORIAL = (
    ('publicaciones', 'Publicaciones'),
    ('series', 'Cifras diarias de la cuenta'),
    ('fin', 'Fin'),
)


class PublicacionImportada(ModeloBase):
    """Una publicación de una cuenta conectada, guardada para siempre: la trae la importación del historial
    (`whatsapp/historial_publicaciones.py`) y la mantienen al día el colector nocturno (las de los últimos 90 días, cada
    noche) y el refresco semanal de las más viejas (`refrescar_importadas`). Las cifras son los totales de la última
    lectura (`cifras_leidas_en`), no una evolución: la evolución diaria está en `MetricaPublicacionDia` (13 meses).
    None = la red no lo da o falta el permiso (nunca 0); las que faltaron por permiso van en `faltan`. La retención del
    colector no la toca. Diseño: .ai/docs/historial_publicaciones.md."""
    sesion = models.ForeignKey(
        'whatsapp.SesionWhatsApp', on_delete=models.CASCADE,
        related_name='publicaciones_importadas', verbose_name='Cuenta'
    )
    red = models.CharField('Red', max_length=20, choices=REDES_METRICA)
    publicacion_id = models.CharField('ID de la publicación', max_length=150)
    tipo = models.CharField('Tipo', max_length=20, blank=True, default='')
    publicada_en = models.DateTimeField('Publicada el', null=True, blank=True)
    texto = models.TextField('Texto', blank=True, default='')
    enlace = models.CharField('Enlace', max_length=500, blank=True, default='')
    miniatura = models.TextField('Miniatura', blank=True, default='')
    miniatura_leida_en = models.DateTimeField('Miniatura leída el', null=True, blank=True)
    me_gusta = models.PositiveBigIntegerField('Me gusta o reacciones', null=True, blank=True)
    comentarios = models.PositiveBigIntegerField('Comentarios', null=True, blank=True)
    compartidos = models.PositiveBigIntegerField('Compartidos', null=True, blank=True)
    guardados = models.PositiveBigIntegerField('Guardados', null=True, blank=True)
    vistas = models.PositiveBigIntegerField('Vistas', null=True, blank=True)
    alcance = models.PositiveBigIntegerField('Alcance', null=True, blank=True)
    faltan = models.JSONField('Métricas que faltaron por permiso', default=list, blank=True)
    cifras_leidas_en = models.DateTimeField('Cifras leídas el', null=True, blank=True)
    oculta = models.BooleanField('Oculta en la red', default=False)
    eliminada_en = models.DateTimeField('Eliminada de la red el', null=True, blank=True)
    eliminada_por = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                      verbose_name='Eliminada de la red por')
    eliminada_nota = models.CharField('Nota de la eliminación', max_length=120, blank=True, default='')
    privacidad_anterior = models.CharField('Privacidad antes de ocultarla', max_length=12, blank=True, default='')

    class Meta:
        verbose_name = 'Publicación importada'
        verbose_name_plural = 'Publicaciones importadas'
        ordering = ['-publicada_en', 'id']
        indexes = [
            models.Index(fields=['sesion', 'publicada_en'], name='whatsapp_pubimp_sesion_fecha'),
            models.Index(fields=['red', 'publicada_en'], name='whatsapp_pubimp_red_fecha'),
            models.Index(fields=['sesion', 'cifras_leidas_en'], name='whatsapp_pubimp_sesion_leidas'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['sesion', 'red', 'publicacion_id'], name='whatsapp_pubimp_unica'),
        ]

    def __str__(self):
        return f"{self.get_red_display()} · {self.publicacion_id}"


class SerieCuentaDia(ModeloBase):
    """Una cifra diaria de una cuenta tal como la entrega la red hacia atrás (insights de la cuenta de Instagram, de la
    página de Facebook, estadísticas de la página de LinkedIn). Distinta de `MetricaCuentaDia`, que es la suma de lo
    que sumó cada publicación entre fotos: mezclarlas cambiaría las comparaciones de "Resultados por red". `metrica`
    usa los nombres de `historial_publicaciones.METRICAS_SERIE`. Se guarda para siempre (sin retención)."""
    sesion = models.ForeignKey(
        'whatsapp.SesionWhatsApp', on_delete=models.CASCADE,
        related_name='series_cuenta', verbose_name='Cuenta'
    )
    red = models.CharField('Red', max_length=20, choices=REDES_METRICA)
    metrica = models.CharField('Métrica', max_length=40)
    fecha = models.DateField('Día')
    valor = models.BigIntegerField('Valor', null=True, blank=True)

    class Meta:
        verbose_name = 'Serie diaria de cuenta'
        verbose_name_plural = 'Series diarias de cuentas'
        ordering = ['-fecha', 'id']
        indexes = [
            models.Index(fields=['sesion', 'fecha'], name='whatsapp_serie_sesion_fecha'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['sesion', 'metrica', 'fecha'], name='whatsapp_serie_unica'),
        ]

    def __str__(self):
        return f"{self.metrica} · cuenta {self.sesion_id} · {self.fecha:%Y-%m-%d}"


class ImportacionHistorial(ModeloBase):
    """Trabajo de importación del historial de publicaciones de una cuenta, persistido para reanudarse solo.

    Lo procesa `cron_jobs/importar_historial.py` (cada minuto) en tandas de pocas páginas: `fase` y `cursor` dicen dónde
    va; `proxima_en` cuándo puede seguir (en pausa por cupo, la hora de reanudación). Una sola importación activa por
    cuenta (restricción parcial). `motivo` es un texto fijo para la persona, sin tokens ni respuestas crudas.
    `desde` y `hasta` acotan las fechas de publicación (rango 'fechas', el del botón); `hasta` vacío = sin límite (las
    automáticas y las anteriores a la migración 0093)."""
    sesion = models.ForeignKey(
        'whatsapp.SesionWhatsApp', on_delete=models.CASCADE,
        related_name='importaciones_historial', verbose_name='Cuenta'
    )
    red = models.CharField('Red', max_length=20, choices=REDES_METRICA)
    rango = models.CharField('Rango', max_length=10, choices=RANGOS_HISTORIAL, default='1a')
    desde = models.DateTimeField('Desde', null=True, blank=True)
    hasta = models.DateTimeField('Hasta', null=True, blank=True)
    estado = models.CharField('Estado', max_length=20, choices=ESTADOS_HISTORIAL, default='en_cola')
    fase = models.CharField('Fase', max_length=20, choices=FASES_HISTORIAL, default='publicaciones')
    cursor = models.TextField('Cursor', blank=True, default='')
    datos = models.JSONField('Datos de la red', default=dict, blank=True)
    total_estimado = models.PositiveIntegerField('Total estimado', null=True, blank=True)
    procesadas = models.PositiveIntegerField('Publicaciones leídas', default=0)
    nuevas = models.PositiveIntegerField('Publicaciones nuevas', default=0)
    actualizadas = models.PositiveIntegerField('Publicaciones actualizadas', default=0)
    dias_serie = models.PositiveIntegerField('Días de cifras de la cuenta', default=0)
    llamadas = models.PositiveIntegerField('Llamadas a la red', default=0)
    tandas = models.PositiveIntegerField('Tandas', default=0)
    reintentos = models.PositiveSmallIntegerField('Reintentos seguidos', default=0)
    mas_vieja_en = models.DateTimeField('Publicación más vieja leída', null=True, blank=True)
    proxima_en = models.DateTimeField('Próxima tanda', null=True, blank=True)
    motivo = models.CharField('Motivo', max_length=300, blank=True, default='')
    automatica = models.BooleanField('Encolada al conectar', default=False)
    pedido_por = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                   verbose_name='Pedida por')
    iniciada_en = models.DateTimeField('Iniciada el', null=True, blank=True)
    terminada_en = models.DateTimeField('Terminada el', null=True, blank=True)

    class Meta:
        verbose_name = 'Importación del historial'
        verbose_name_plural = 'Importaciones del historial'
        ordering = ['-id']
        indexes = [
            models.Index(fields=['estado', 'proxima_en'], name='whatsapp_imphist_estado_prox'),
            models.Index(fields=['sesion', 'estado'], name='whatsapp_imphist_sesion_estado'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['sesion'], name='whatsapp_imphist_una_activa',
                                    condition=Q(status=True, estado__in=list(ESTADOS_HISTORIAL_ACTIVOS))),
        ]

    def __str__(self):
        return f"Historial de la cuenta {self.sesion_id} · {self.get_estado_display()}"
