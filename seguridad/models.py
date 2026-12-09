from datetime import datetime
from decimal import Decimal

from django.contrib.auth.models import Group
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.postgres.fields import ArrayField
from django.core.validators import MinValueValidator, MaxValueValidator, FileExtensionValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.safestring import mark_safe

from area_geografica.models import Ciudad
from autenticacion.models import Usuario
from core.crypto import EncryptedTextField
from core.custom_models import ModeloBase, NormalModel
from core.models_utils import FileNameUploadToPath
from core.validadores import solo_numeros, FileMaxSizeInMbValidator
from fastchatdj.settings import AUTH_USER_MODEL


class ErrorLog(models.Model):
    usuario = models.ForeignKey(AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name='Usuario', blank=True, null=True)
    archivo = models.TextField(verbose_name='Archivo', blank=True, null=True)
    metodo = models.CharField(max_length=100, verbose_name='Metodo', blank=True, null=True)
    accion = models.CharField(max_length=100, verbose_name='Acción', blank=True, null=True)
    tipo = models.CharField(max_length=100, verbose_name='Tipo Error', blank=True, null=True)
    linea = models.CharField(max_length=100, verbose_name='Linea', blank=True, null=True)
    descripcion = models.TextField(verbose_name='Descripción', blank=True, null=True)
    corregido = models.BooleanField(default=False, verbose_name="¿Error Corregido?")
    fecha = models.DateTimeField(verbose_name='Fecha', auto_now_add=True)

    def save(self, force_insert=False, force_update=False, using=None, **kwargs):
        self.accion = self.accion.upper()
        super(ErrorLog, self).save(force_insert, force_update, using)

    def __str__(self):
        return "{} - {} - {} [{}]".format(self.tipo, self.linea, self.descripcion, self.accion)

    class Meta:
        verbose_name = 'ErrorLog'
        verbose_name_plural = 'ErrorLogs'
        ordering = ('-fecha', 'pk')


class UsuarioConectado(models.Model):
    user = models.ForeignKey(AUTH_USER_MODEL, on_delete=models.CASCADE, blank=True, null=True)
    sesion = models.ForeignKey("sessions.Session", on_delete=models.CASCADE, blank=True, null=True)
    dispositivo = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Dispositivo')
    ip = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Ip')
    fecha_conexion = models.DateTimeField(blank=True, null=True)

    def ultima_vez(self):
        fechaactual = timezone.now()
        tiempo = fechaactual - self.fecha_conexion
        return 'Hace {}'.format(str(tiempo).replace('day', 'dia').split('.')[0])

    def is_not_expired(self):
        from datetime import datetime
        return self.sesion.expire_date > datetime.now()


class AudiUsuarioTabla(models.Model):
    usuario = models.ForeignKey(AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name='Usuario', editable=False)
    usuario_admin = models.ForeignKey(AUTH_USER_MODEL, editable=False, on_delete=models.PROTECT,
                                      verbose_name='Usuario Administrador', blank=True, null=True,
                                      related_name="fk_usuario_admin")
    # GenericForeignKey
    content_type = models.ForeignKey("contenttypes.ContentType", on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    modelo = GenericForeignKey('content_type', 'object_id')
    # ----------------------------------------------------------------
    registroname = models.CharField(max_length=1000, editable=False, verbose_name='Registro Name')
    accion = models.CharField(max_length=100, verbose_name='Acción', editable=False)
    fecha = models.DateTimeField(verbose_name='Fecha', auto_now_add=True)
    datos_json = models.TextField(verbose_name="Datos en formato json", null=True, blank=True, editable=False)
    ip = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Ip')

    def save(self, force_insert=False, force_update=False, using=None, **kwargs):
        self.registroname = str(self.registroname).upper()
        self.accion = self.accion.upper()
        super(AudiUsuarioTabla, self).save(force_insert, force_update, using)

    def get_model_name(self):
        return self.modelo.__class__.__name__ if self.modelo else ''

    def __str__(self):
        return "{} - {} - {} [{}]".format(self.usuario.username, self.modelo.__class__.__name__ if self.modelo else '', self.registroname, self.accion)

    class Meta:
        verbose_name = 'Auditoría Usuario'
        verbose_name_plural = 'Auditorías Usuarios'
        ordering = ('-fecha', 'pk')


PRIORIDAD_NOTIFICACION = (
    (1, u'Alta'),
    (2, u'Media'),
    (3, u'Baja')
)

TIPO_NOTIFICACION = (
    (1, u'Mensaje'),
    (2, u'Proceso'),
    (3, u'Información'),
    (4, u'Error')
)


class Notificacion(ModeloBase):
    titulo = models.CharField(verbose_name=u'Titulo de la Notificación', max_length=300, null=True, blank=True)
    cuerpo = models.TextField(verbose_name=u'Cuerpo de la Notificación', null=True, blank=True)
    destinatario = models.ForeignKey('autenticacion.Usuario', verbose_name=u'Destinatario', on_delete=models.CASCADE)
    url = models.CharField(verbose_name=u'URL de enlace directo', max_length=300, null=True, blank=True)
    leido = models.BooleanField(default=False, verbose_name=u'Leído')
    fecha_hora_leido = models.DateTimeField(blank=True, null=True, verbose_name=u'Fecha y hora de leido')
    fecha_hora_visible = models.DateTimeField(blank=True, null=True, verbose_name=u'Fecha y hora visible')
    prioridad = models.IntegerField(choices=PRIORIDAD_NOTIFICACION, null=True, blank=True, verbose_name=u'Prioridad')
    tipo = models.IntegerField(choices=TIPO_NOTIFICACION, default=1, verbose_name=u'Tipo Notificación')
    en_proceso = models.BooleanField(default=False, verbose_name='En Proceso')
    error = models.BooleanField(default=False, verbose_name='Error al ejecutar el reporte')

    def color_str(self):
        color = 'text-black'
        if self.tipo == 1:
            color = 'text-info'
        elif self.tipo == 2:
            color = 'text-primary'
        elif self.tipo == 3:
            color = 'text-success'
        elif self.tipo == 4:
            color = 'text-danger'
        return color

    def __str__(self):
        return u'Notificación: %s - Para: %s' % (self.titulo, self.destinatario)

    def diasingresado(self):
        # fecha_registro es DateTimeField (ver ModeloBase). Antes se intentaba combinar
        # con self.hora_registro, que no existe como campo → AttributeError.
        fh = self.fecha_registro
        if fh is None:
            return ''
        if isinstance(fh, datetime):
            fecha_hora_registro = fh
        else:
            # En caso extremo de que sea un date, asume medianoche
            fecha_hora_registro = datetime.combine(fh, datetime.min.time())
        # Normalizar timezone para la resta
        tiempo_actual = timezone.now()
        if timezone.is_aware(tiempo_actual) and timezone.is_naive(fecha_hora_registro):
            fecha_hora_registro = timezone.make_aware(fecha_hora_registro, timezone.get_current_timezone())
        elif timezone.is_naive(tiempo_actual) and timezone.is_aware(fecha_hora_registro):
            tiempo_actual = timezone.make_aware(tiempo_actual, timezone.get_current_timezone())
        tiempo_transcurrido = tiempo_actual - fecha_hora_registro
        dias = tiempo_transcurrido.days
        segundos = tiempo_transcurrido.seconds
        horas = segundos // 3600
        minutos = (segundos // 60) % 60
        segundos = segundos % 60
        return f"{dias} días, {horas} horas, {minutos} minutos, {segundos} segundos"

    def save(self, *args, **kwargs):
        es_nuevo = self._state.adding
        super(Notificacion, self).save(*args, **kwargs)
        if es_nuevo and self.destinatario_id:
            self._disparar_webpush()

    def _disparar_webpush(self):
        try:
            from pwa.notificaciones import enviar_push_usuario
        except ImportError:
            return
        try:
            head = (self.titulo or 'Nueva notificación').strip()[:120] or 'Nueva notificación'
            import html
            from django.utils.html import strip_tags
            body = html.unescape(strip_tags(self.cuerpo or '')).strip()[:200]
            enviar_push_usuario(
                self.destinatario,
                head=head,
                body=body,
                url=(self.url or None),
                tag=f'notif-{self.pk}',
                require_interaction=(self.prioridad == 1),
                extra={'tipo': self.tipo, 'prioridad': self.prioridad, 'notif_id': self.pk},
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                'No se pudo disparar webpush para Notificacion %s', self.pk,
            )

    class Meta:
        verbose_name = u"Notificación"
        verbose_name_plural = u"Notificaciones"
        ordering = ['destinatario', 'fecha_registro', ]


TIPO_ENTORNO = ((True, "Producción"), (False, "Test"),)


TIPO_AMBIENTE_SRI = (
    (1, u'PRUEBAS'),
    (2, u'PRODUCCIÓN'),
)


class Configuracion(ModeloBase):
    nombre_empresa = models.CharField(max_length=1000, verbose_name='Nombre de la Empresa')
    alias = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Alias')
    titulo = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Título Web')
    descripcion = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Descripción Web')
    telefono = models.CharField(max_length=20, blank=True, null=True, verbose_name='Teléfono Empresa')
    email = models.CharField(max_length=100, blank=True, null=True, verbose_name='Email Empresa')
    web = models.CharField(max_length=100, blank=True, null=True, verbose_name='Web')
    email_notificacion = models.CharField(max_length=100, blank=True, null=True, verbose_name='Email Notificaciones')
    direccion = models.CharField(max_length=5000, blank=True, null=True, verbose_name='Dirección Empresa')
    terminosycondiciones = models.TextField(blank=True, null=True, verbose_name='Terminos y Condiciones')
    # DASHBOARDS
    dias_nuevo = models.PositiveIntegerField(default=30, verbose_name='Días para considerar un producto como nuevo')
    # DATOS LOGOS/FONDOS
    ico = models.FileField(upload_to='configuracion/', max_length=600, blank=True, null=True, verbose_name='Favicon', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'svg', "jfif"])])
    logo_sistema = models.FileField(upload_to='configuracion/', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'svg', "jfif"])], max_length=600, blank=True, null=True, verbose_name='Logo')
    logo_sistema_white = models.FileField(upload_to='configuracion/', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'svg', "jfif"])], max_length=600, blank=True, null=True, verbose_name='Logo Blanco')
    fondo_perfil = models.FileField(upload_to='configuracion/fondo_perfil/', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'svg', "jfif"])], blank=True, null=True, verbose_name='Fondo de perfil de usuario', help_text='Se recomienda que la imagen tenga un tamaño de 500x281')
    banner_login = models.FileField(upload_to='configuracion/', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'svg', "jfif"])], blank=True, null=True, verbose_name='Fondo Login')
    fondoprincipal = models.FileField(upload_to='configuracion/', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'svg', "jfif"])], blank=True, null=True, verbose_name='Fondo Principal')
    imagenprincipal = models.FileField(upload_to='configuracion/', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'svg', "jfif"])], blank=True, null=True, verbose_name='Imagen Sobre Nosotros')
    imagen_landing = models.FileField(upload_to='configuracion/', validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'svg', "jfif"])], blank=True, null=True, verbose_name='Imagen Landing')

    # CANALES DE MENSAJERIA — activar/desactivar cada transporte desde la UI.
    canal_whatsapp_qr_activo = models.BooleanField(
        default=True, verbose_name='Canal WhatsApp (QR / Baileys) activo',
        help_text='Si está OFF, la opción "QR Code" no aparece al agregar una nueva conexión.'
    )
    canal_whatsapp_api_activo = models.BooleanField(
        default=True, verbose_name='Canal WhatsApp Business API (Meta) activo',
        help_text='Requiere credenciales Meta App registradas.'
    )
    canal_instagram_activo = models.BooleanField(
        default=False, verbose_name='Canal Instagram Direct activo'
    )
    canal_messenger_activo = models.BooleanField(
        default=False, verbose_name='Canal Facebook Messenger activo'
    )
    canal_tiktok_activo = models.BooleanField(
        default=False, verbose_name='Canal TikTok activo'
    )
    canal_linkedin_activo = models.BooleanField(
        default=True, verbose_name='Canal LinkedIn activo',
        help_text='Si está OFF, LinkedIn sale "No disponible" al conectar una red.'
    )
    canal_youtube_activo = models.BooleanField(
        default=True, verbose_name='Canal YouTube activo',
        help_text='Si está OFF, YouTube sale "No disponible" al conectar una red.'
    )

    # ── IA del sistema (sirve para features tipo "Crear con IA" globales) ──
    token_ia = models.ForeignKey(
        'crm.ApiKeyIA', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='configuraciones_que_usan',
        verbose_name='API Key IA del sistema',
        help_text='Key que usan las features globales de IA del CRM (ej: "Crear con IA" '
                  'en Departamentos Chatbot). Si está vacío, esas opciones quedan deshabilitadas.'
    )
    ia_features_activas = models.BooleanField(
        default=False, verbose_name='Features de IA del sistema activas',
        help_text='Switch maestro. Aunque haya token cargado, si esto está OFF las '
                  'opciones "Crear con IA" no aparecen.'
    )

    # ── Apache Tika (extracción de texto para el entrenamiento IA) ──
    tika_activo = models.BooleanField(
        default=True, verbose_name='Servicio Apache Tika activo',
        help_text='Extrae texto de PDF/Word/PowerPoint/imágenes (OCR) para entrenar agentes IA '
                  'sin gastar tokens LLM. Si está OFF se usan solo los extractores locales '
                  '(pdf, csv, json, xlsx, txt).'
    )
    tika_url = models.CharField(
        max_length=300, blank=True, default='https://tika.exducereonline.com',
        verbose_name='URL servicio Apache Tika',
        help_text='Endpoint HTTP del servidor Tika (ej: http://host:9998). Para OCR de PDFs '
                  'escaneados el servidor debe tener Tesseract (imagen docker -full).'
    )

    # ── Cierre higiénico de conversaciones (min_sesion=0) ──
    dias_cierre_higienico = models.PositiveSmallIntegerField(
        default=3, verbose_name='Días de inactividad para cierre higiénico',
        help_text='Conversaciones de sesiones SIN cierre automático (min_sesion=0) se cierran '
                  'sin despedida tras estos días sin mensajes — así corren el resumen, el '
                  'sentimiento y las reglas de fin, y el inbox no acumula zombies. '
                  '0 = nunca cerrar automáticamente.',
    )

    @staticmethod
    def get_instancia():
        from core.funciones import db_table_exists
        try:
            # confi = Configuracion.objects.first()
            confi = Configuracion.objects.first() if db_table_exists(
                Configuracion._meta.db_table) and Configuracion.objects.count() > 0 else Configuracion()
        except Exception as ex:
            confi = Configuracion()
        return confi

    class Meta:
        verbose_name = 'Configuración'
        verbose_name_plural = 'Configuración'
        permissions = (
            ("can_view_auditoria", "Puede ver auditorías"),
        )


class CredencialMetaApp(ModeloBase):
    """Credenciales de la Meta App (nivel organizacion).

    Una misma Meta App puede administrar varias WABAs / IG Business / Pages.
    Por eso `app_id` y `app_secret` viven aca (singleton via OneToOne con
    Configuracion) y NO duplicados en cada ConfigMeta/ConfigInstagram/ConfigMessenger.
    """
    configuracion = models.OneToOneField(
        Configuracion, on_delete=models.CASCADE,
        related_name='credencial_meta', verbose_name='Configuración'
    )
    app_id = models.CharField(
        max_length=50, verbose_name='Meta App ID',
        help_text='ID de la aplicacion creada en Meta for Developers.'
    )
    app_secret = EncryptedTextField(
        verbose_name='Meta App Secret',
        help_text='Secret de la App. Se guarda cifrado.'
    )
    app_secrets_extra = EncryptedTextField(
        blank=True, null=True,
        verbose_name='App Secrets adicionales',
        help_text='Un app_secret por línea. Solo si usás más de una Meta App '
                  '(ej. una app para WhatsApp Cloud y otra para Messenger/Instagram): '
                  'las firmas de los webhooks se validan contra el secret principal '
                  'y contra estos. Se guarda cifrado.'
    )
    config_id = models.CharField(
        max_length=50, blank=True, default='',
        verbose_name='Embedded Signup Config ID',
        help_text='Configuration ID del Embedded Signup de WhatsApp Business '
                  '(Meta for Developers → Whatsapp → Configuration). Necesario '
                  'para el flow de conexion guiada.'
    )
    business_id = models.CharField(
        max_length=50, blank=True, default='',
        verbose_name='Business Manager ID',
        help_text='ID del Business Manager dueño de la App (opcional).'
    )
    system_user_id = models.CharField(
        max_length=50, blank=True, default='',
        verbose_name='System User ID',
        help_text='ID del System User usado para emitir tokens long-lived.'
    )
    system_user_token = EncryptedTextField(
        blank=True, null=True,
        verbose_name='System User Token',
        help_text='Token long-lived del System User. Se guarda cifrado.'
    )
    es_tech_provider = models.BooleanField(
        default=False,
        verbose_name='¿Aprobado como Tech Provider por Meta?',
        help_text='Mientras esté en NO, las sesiones se conectan cargando '
                  'WABA ID + Phone Number ID + access token a mano (modo manual). '
                  'Activá esta opción cuando Meta apruebe tu acceso avanzado: '
                  'recién ahí se habilita el popup Embedded Signup de un solo clic.'
    )
    ultima_sincronizacion = models.DateTimeField(
        null=True, blank=True,
        verbose_name='Última sincronización'
    )

    class Meta:
        verbose_name = 'Credencial Meta App'
        verbose_name_plural = 'Credenciales Meta App'

    def __str__(self):
        return f"Meta App {self.app_id}"


PERFILES_MODULO = (('cliente', 'Cliente'), ('administrativo', 'Administrador'), ('ambos', 'Ambos'))


class Modulo(ModeloBase):
    url = models.CharField(max_length=100)
    nombre = models.CharField(max_length=100)
    orden = models.IntegerField(default=0)
    perfil = models.CharField('Perfil', max_length=20, choices=PERFILES_MODULO, default='ambos', db_index=True,
                              help_text='En qué menú aparece esta pantalla: Cliente, Administrador o Ambos.')

    def __str__(self):
        return '{} ({})'.format(self.nombre, self.url)

    class Meta:
        verbose_name = 'URL del Sidebar'
        verbose_name_plural = 'URLs del Sidebar'
        ordering = ['nombre']


class GroupModulo(ModeloBase):
    group = models.OneToOneField(Group, on_delete=models.CASCADE)
    modulos = models.ManyToManyField(Modulo)

    def __str__(self):
        return '{}'.format(self.group.name)

    class Meta:
        verbose_name = 'Asignar Urls a cada rol de usuario'
        verbose_name_plural = 'Asignar Urls a cada rol de usuario'
        ordering = ('pk',)


PERFILES_SECCION = PERFILES_MODULO


class ModuloGrupo(ModeloBase):
    nombre = models.CharField(max_length=100)
    icono = models.CharField(max_length=100)
    modulos = models.ManyToManyField(Modulo)
    prioridad = models.IntegerField(null=True, blank=True)
    perfil = models.CharField('Perfil', max_length=20, choices=PERFILES_SECCION, default='cliente', db_index=True)

    def __str__(self):
        return '{} {}'.format(self.nombre, self.prioridad)

    class Meta:
        verbose_name = 'Grupo de URLs del Sidebar'
        verbose_name_plural = 'Grupos de URLs del Sidebar'
        ordering = ('prioridad', 'nombre')
        # permissions = (
        #     ('')
        # )

    def modulos_ordenados(self):
        return self.modulos.all().order_by('orden')

    def modulos_activos(self):
        return self.modulos.filter(status=True).order_by('orden')

def slug_name(self):
    from django.utils.text import slugify
    return slugify(self.name)


Group.add_to_class("slug_name", slug_name)


class SessionUser(NormalModel):
    user = models.ForeignKey(AUTH_USER_MODEL, on_delete=models.CASCADE)
    session = models.OneToOneField("sessions.Session", on_delete=models.CASCADE)
    dispositivo = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Dispositivo')
    ip = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Ip')
    codigounico = models.TextField("Código Único de navegador")
    fecha_conexion = models.DateTimeField(auto_now_add=True)
    areageografica = models.CharField("Área Geográfica", max_length=500, null=True, blank=True)

    @staticmethod
    def nuevo(request):
        from core.funciones import get_client_ip
        from django.contrib.sessions.models import Session
        ucc = SessionUser.objects.get_or_create(session_id=Session.objects.get(session_key=request.session.session_key).pk,
                                                   user_id=request.user.pk, codigounico=request.COOKIES.get('SISTEMA_DEVICE_ID') or 'SINCODIGO')[0]
        ucc.fecha_conexion = datetime.now()
        ucc.ip = get_client_ip(request)
        ucc.save()
        return ucc

    def ultima_vez(self):
        fechaactual = datetime.now()
        tiempo = fechaactual - self.fecha_conexion.astimezone(timezone.get_current_timezone()).replace(tzinfo=None)
        return 'Hace {}'.format(str(tiempo).replace('day', 'dia').split('.')[0])

    def is_not_expired(self):
        from datetime import datetime
        return self.session.expire_date > datetime.now()


class Empresa(ModeloBase):
    responsables = models.ManyToManyField('autenticacion.Usuario', verbose_name='Responsables')
    nombre = models.CharField(max_length=100, verbose_name='Nombre')
    logo = models.FileField(upload_to='empresa/logo/',validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'tiff', 'svg', "jfif"])],blank=True, null=True, verbose_name='Logo')

    def __str__(self):
        return self.nombre

    class Meta:
        verbose_name = 'Empresa'
        verbose_name_plural = 'Empresas'

class IntegranteEmpresa(ModeloBase):
    empresa = models.ForeignKey(Empresa, on_delete=models.CASCADE, verbose_name='Empresa')
    usuario = models.ForeignKey("autenticacion.Usuario", on_delete=models.CASCADE, verbose_name='Usuario')


    def __str__(self):
        return f"{self.usuario} - {self.empresa}"

    class Meta:
        verbose_name = 'Integrante de Empresa'
        verbose_name_plural = 'Integrantes de Empresas'
        unique_together = ('empresa', 'usuario')

class CronLogEjecucion(models.Model):
    proceso = models.TextField(verbose_name='Proceso', blank=True, null=True)
    detalle = models.TextField(verbose_name='Detalle de Ejecución', blank=True, null=True)
    fecha = models.DateField(verbose_name='Fecha', auto_now_add=True)
    hora = models.TimeField(verbose_name='Hora', auto_now_add=True)
    conexito = models.BooleanField(default=True, verbose_name='Con Exito')

    def save(self, force_insert=False, force_update=False, using=None, **kwargs):
        super(CronLogEjecucion, self).save(force_insert, force_update, using)

    def __str__(self):
        return f"{self.fecha} {self.hora} - {self.proceso} - {self.detalle}"

    class Meta:
        verbose_name = 'Log de Ejecución'
        verbose_name_plural = 'Log de Ejecución'
        ordering = ('-fecha', 'pk')


class CabMarketingMailing(ModeloBase):
    name = models.CharField(null=True, blank=True, max_length=255, verbose_name=u'Name')
    file = models.FileField(upload_to='marketingmailing/files/', blank=True, null=True, verbose_name=u'File',
                            validators=[FileExtensionValidator(['xls', 'xlsx']), FileMaxSizeInMbValidator(10)])

    def list_details(self):
        return self.detailmarketingmailing_set.filter(status=True)

    def __str__(self):
        return f'{self.name}'

    class Meta:
        verbose_name = u"Mailing List"
        verbose_name_plural = u"Mailing Lists"


class DetailMarketingMailing(ModeloBase):
    cab = models.ForeignKey(CabMarketingMailing, on_delete=models.PROTECT, verbose_name=u'Mailing List')
    document = models.CharField(null=True, blank=True, max_length=100, verbose_name=u'Document')
    first_name = models.CharField(null=True, blank=True, max_length=100, verbose_name=u'First Name')
    last_name = models.CharField(null=True, blank=True, max_length=100, verbose_name=u'Last Name')
    email = models.CharField(null=True, blank=True, max_length=100, verbose_name=u'Email')
    emailinst = models.CharField(null=True, blank=True, max_length=100, verbose_name=u'Institutional Email')
    correo_copia = models.CharField(null=True, blank=True, max_length=100, verbose_name=u'CC Email')
    notified = models.BooleanField(default=False, verbose_name=u'Notified?')
    date_notified = models.DateTimeField(blank=True, null=True, verbose_name='Notification Date')
    user_notified = models.ForeignKey('autenticacion.Usuario', on_delete=models.PROTECT, verbose_name=u'Notified By', blank=True, null=True)

    def get_notified(self):
        return 'text-success fa fa-check-circle' if self.notified else 'text-danger fa fa-times-circle'

    def email_list(self):
        return [email for email in [self.email, self.emailinst] if email]

    def datos(self):
        return f'{self.last_name.upper()} {self.first_name.upper()}'

    def __str__(self):
        return f'{self.document} {self.email}'

    class Meta:
        verbose_name = u"Mailing List Detail"
        verbose_name_plural = u"Mailing List Details"


class TaskMarketingMail(ModeloBase):
    cab = models.ForeignKey(CabMarketingMailing, on_delete=models.PROTECT, verbose_name=u'Mailing List')
    title = models.CharField(null=True, blank=True, max_length=255, verbose_name=u'Email Subject')
    body = models.TextField(verbose_name=u'Email Body', blank=True, null=True)
    upload_image = models.BooleanField(default=False, verbose_name=u'Has Image?')
    image = models.FileField(upload_to='marketingmailing/task/image', blank=True, null=True, verbose_name=u'Attached Image',
                             validators=[FileExtensionValidator(['jpg', 'png', 'jpeg']), FileMaxSizeInMbValidator(4)])
    envia_copia = models.BooleanField(default=False, verbose_name=u'Send CC?')
    correo_copia = models.EmailField(null=True, blank=True, max_length=100, verbose_name=u'CC Email')
    sent_status = models.BooleanField(default=False, verbose_name=u'Sent?')
    sent_date = models.DateTimeField(blank=True, null=True, verbose_name=u'Sent Date')
    sent_user = models.ForeignKey('autenticacion.Usuario', on_delete=models.PROTECT, verbose_name=u'Sent By', blank=True, null=True)

    def get_status(self):
        return 'text-success fa fa-check-circle' if self.sent_status else 'text-danger fa fa-times-circle'

    def get_copia(self):
        return 'text-success fa fa-check-circle' if self.envia_copia else 'text-danger fa fa-times-circle'

    def list_details(self):
        return self.detailtaskmarketingmail_set.filter(status=True)

    def __str__(self):
        return f'send task {self.cab.__str__()}'

    class Meta:
        verbose_name = u"Mail Send Task"
        verbose_name_plural = u"Mail Send Tasks"


class DetailTaskMarketingMail(ModeloBase):
    task = models.ForeignKey(TaskMarketingMail, on_delete=models.PROTECT, verbose_name=u'Send Task')
    detail = models.ForeignKey(DetailMarketingMailing, on_delete=models.PROTECT, verbose_name=u'Detail')
    document = models.CharField(null=True, blank=True, max_length=100, verbose_name=u'Document')
    first_name = models.CharField(null=True, blank=True, max_length=100, verbose_name=u'First Name')
    last_name = models.CharField(null=True, blank=True, max_length=100, verbose_name=u'Last Name')
    email = models.CharField(null=True, blank=True, max_length=100, verbose_name=u'Email')
    emailinst = models.CharField(null=True, blank=True, max_length=100, verbose_name=u'Institutional Email')
    notified = models.BooleanField(default=False, verbose_name=u'Notified?')

    def get_notified(self):
        return 'text-success fa fa-check-circle' if self.notified else 'text-danger fa fa-times-circle'

    def datos(self):
        return f'{self.last_name.upper() if self.last_name else ""} {self.first_name.upper() if self.first_name else ""}'

    def __str__(self):
        return f'{self.task.__str__()} {self.detail.__str__()}'

    class Meta:
        verbose_name = u"Mail Send Task Detail"
        verbose_name_plural = u"Mail Send Task Details"


class ParametroSistema(ModeloBase):
    GRUPO_CHOICES = (
        ('comportamiento_ia', 'Comportamiento IA'),
        ('limites', 'Límites y gasto'),
        ('general', 'General'),
    )
    TIPO_CHOICES = (
        ('entero', 'Entero'),
        ('decimal', 'Decimal'),
        ('texto', 'Texto'),
        ('booleano', 'Booleano'),
    )

    clave = models.CharField(max_length=100, unique=True, verbose_name='Clave')
    etiqueta = models.CharField(max_length=150, verbose_name='Etiqueta')
    descripcion = models.TextField(blank=True, null=True, verbose_name='Descripción')
    grupo = models.CharField(max_length=30, choices=GRUPO_CHOICES, default='general', verbose_name='Grupo')
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default='texto', verbose_name='Tipo')
    valor = models.TextField(blank=True, null=True, verbose_name='Valor')
    valor_default = models.TextField(blank=True, null=True, verbose_name='Valor por defecto')
    unidad = models.CharField(max_length=30, blank=True, null=True, verbose_name='Unidad')
    orden = models.IntegerField(default=0, verbose_name='Orden')
    editable = models.BooleanField(default=True, verbose_name='Editable')

    _CACHE_PREFIX = 'parametro_ia__'
    _CACHE_TTL = 60
    _CACHE_NONE = '__none__'

    def _castear(self, raw):
        if raw is None or raw == '':
            return None
        if self.tipo == 'entero':
            try:
                return int(str(raw).strip())
            except (TypeError, ValueError):
                return None
        if self.tipo == 'decimal':
            try:
                return float(str(raw).replace(',', '.').strip())
            except (TypeError, ValueError):
                return None
        if self.tipo == 'booleano':
            return str(raw).strip().lower() in ('1', 'true', 't', 'si', 'sí', 'yes', 'on')
        return str(raw)

    def valor_actual(self):
        crudo = self.valor if self.valor not in (None, '') else self.valor_default
        return self._castear(crudo)

    @classmethod
    def valor_de(cls, clave, default=None):
        from django.core.cache import cache
        ck = cls._CACHE_PREFIX + clave
        cacheado = cache.get(ck)
        if cacheado is not None:
            return default if cacheado == cls._CACHE_NONE else cacheado
        try:
            fila = cls.objects.filter(clave=clave, status=True).first()
        except Exception:
            return default
        if not fila:
            cache.set(ck, cls._CACHE_NONE, cls._CACHE_TTL)
            return default
        valor = fila.valor_actual()
        cache.set(ck, cls._CACHE_NONE if valor is None else valor, cls._CACHE_TTL)
        return default if valor is None else valor

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        try:
            from django.core.cache import cache
            cache.delete(self._CACHE_PREFIX + self.clave)
        except Exception:
            pass

    def __str__(self):
        return '{} = {}'.format(self.clave, self.valor)

    class Meta:
        verbose_name = 'Parámetro IA'
        verbose_name_plural = 'Parámetros IA'
        ordering = ['grupo', 'orden', 'clave']

CARPETA_VIDEOS_AUTORIZACION = 'videos_autorizacion'
EXTENSIONES_VIDEO_AUTORIZACION = ('mp4', 'mov', 'webm')
MAXIMO_MB_VIDEO_AUTORIZACION = 80


def ruta_video_autorizacion(instancia, nombre):
    """videos_autorizacion/<32 hex al azar>/<nombre saneado>: el enlace se comparte sin sesión, así que la carpeta
    no se puede adivinar ni enumerar (nginx sirve /media/ sin índice)."""
    import os
    import secrets
    import unicodedata
    from django.utils.text import slugify
    base, extension = os.path.splitext(os.path.basename(nombre or ''))
    base = unicodedata.normalize('NFKD', base).encode('ascii', 'ignore').decode('ascii')
    base = (slugify(base).replace('-', '_') or 'video')[:80]
    extension = extension.lower().lstrip('.')
    if extension not in EXTENSIONES_VIDEO_AUTORIZACION:
        extension = 'mp4'
    return f'{CARPETA_VIDEOS_AUTORIZACION}/{secrets.token_hex(16)}/{base}.{extension}'


class VideoAutorizacion(ModeloBase):
    """Video demo o evidencia para la revisión de una red (Meta, TikTok, LinkedIn, YouTube). Ver
    .ai/docs/bodega_videos.md."""
    REDES = (('meta', 'Meta'), ('tiktok', 'TikTok'), ('linkedin', 'LinkedIn'), ('youtube', 'YouTube'),
             ('otro', 'Otro'))
    ESTADOS = (('ensayo', 'Ensayo'), ('listo', 'Listo para enviar'), ('enviado', 'Enviado'),
               ('aprobado', 'Aprobado'), ('rechazado', 'Rechazado'), ('reemplazado', 'Reemplazado'))
    titulo = models.CharField(max_length=200, verbose_name='Título')
    red = models.CharField(max_length=20, choices=REDES, default='meta', verbose_name='Red')
    permisos = models.CharField(max_length=500, blank=True, default='', verbose_name='Permisos o producto')
    descripcion = models.TextField(verbose_name='Para qué sirve')
    estado = models.CharField(max_length=20, choices=ESTADOS, default='ensayo', verbose_name='Estado')
    donde_se_usa = models.CharField(max_length=300, blank=True, default='', verbose_name='Dónde se usa')
    guion = models.TextField(blank=True, default='', verbose_name='Guion')
    notas_revisor = models.TextField(blank=True, default='', verbose_name='Notas del revisor')
    archivo = models.FileField(upload_to=ruta_video_autorizacion, max_length=500, verbose_name='Archivo',
                               validators=[FileExtensionValidator(list(EXTENSIONES_VIDEO_AUTORIZACION)),
                                           FileMaxSizeInMbValidator(MAXIMO_MB_VIDEO_AUTORIZACION)])
    nombre_original = models.CharField(max_length=255, blank=True, default='', verbose_name='Nombre original')
    peso_bytes = models.BigIntegerField(blank=True, null=True, verbose_name='Peso (bytes)')
    duracion_seg = models.PositiveIntegerField(blank=True, null=True, verbose_name='Duración (segundos)')

    def __str__(self):
        return self.titulo

    class Meta:
        verbose_name = 'Video de autorización'
        verbose_name_plural = 'Videos de autorización'
        ordering = ['-fecha_registro', '-id']


class FalloPermisoRed(models.Model):
    """Un fallo real de una red por un permiso (Graph 10, 190 y 200–299; scope de TikTok; 401/403 de Google y
    LinkedIn), para «Fallos recientes por permisos» de Conexiones de la plataforma. Lo escribe
    `seguridad/fallos_permisos.registrar` desde donde ya se capturan esos errores; el mensaje va sin tokens. Ver
    .ai/docs/conexiones_plataforma.md § 10 duodecies."""
    fecha = models.DateTimeField(default=datetime.now, db_index=True, verbose_name='Fecha')
    red = models.CharField(max_length=20, verbose_name='Red')
    canal = models.CharField(max_length=20, blank=True, default='', verbose_name='Canal de la cuenta')
    permiso = models.CharField(max_length=120, blank=True, default='', verbose_name='Permiso')
    codigo = models.CharField(max_length=60, blank=True, default='', verbose_name='Código de la red')
    mensaje = models.CharField(max_length=300, blank=True, default='', verbose_name='Mensaje de la red')
    origen = models.CharField(max_length=40, blank=True, default='', verbose_name='Dónde pasó')
    sesion_id = models.PositiveIntegerField(blank=True, null=True, verbose_name='Cuenta (id de la sesión)')
    cuenta = models.CharField(max_length=150, blank=True, default='', verbose_name='Nombre de la cuenta')
    cliente_id = models.PositiveIntegerField(blank=True, null=True, verbose_name='Cliente (id del usuario)')
    quien = models.CharField(max_length=20, blank=True, default='', verbose_name='A quién le toca arreglarlo')

    def __str__(self):
        return f'{self.red} · {self.permiso or "sin permiso"} · {self.fecha:%d/%m/%Y %H:%M}'

    class Meta:
        verbose_name = 'Fallo de una red por permisos'
        verbose_name_plural = 'Fallos de las redes por permisos'
        ordering = ['-fecha', '-id']
        indexes = [models.Index(fields=['red', 'fecha'], name='seguridad_fallo_red_fecha')]
