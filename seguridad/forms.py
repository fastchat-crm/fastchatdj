from django import forms
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db.models import Value
from django.db.models.functions import Concat

from autenticacion.models import Usuario
from core.custom_models import ModelFormBase, FormBase
from core.funciones import generar_nombre
from seguridad.models import Configuracion, Modulo, ModuloGrupo, GroupModulo, Empresa, CredencialMetaApp, CabMarketingMailing, TaskMarketingMail


PESTANAS_CONFIGURACION = (
    {'id': 'general', 'nombre': 'General', 'descripcion': 'Cómo se llama y se presenta la plataforma.',
     'campos': ('nombre_empresa', 'alias', 'titulo', 'descripcion')},
    {'id': 'marca', 'nombre': 'Marca', 'descripcion': 'Logos e imágenes del panel y de las pantallas de acceso.',
     'campos': ('logo_sistema', 'logo_sistema_white', 'ico', 'fondoprincipal', 'imagenprincipal', 'imagen_landing')},
    {'id': 'colores', 'nombre': 'Colores', 'descripcion': 'Primario y secundario de toda la plataforma.', 'campos': ()},
    {'id': 'contacto', 'nombre': 'Contacto', 'descripcion': 'Datos para que te escriban o te llamen.',
     'campos': ('telefono', 'email', 'web', 'direccion', 'email_notificacion')},
    {'id': 'landing', 'nombre': 'Landing', 'descripcion': 'Fotos, botón de demo, canales y testimonios de la página pública.',
     'campos': ()},
    {'id': 'acceso', 'nombre': 'Acceso', 'descripcion': 'Quién puede crear una cuenta desde la página pública.',
     'campos': ()},
    {'id': 'canales', 'nombre': 'Canales', 'descripcion': 'Canales que se pueden conectar en la plataforma.',
     'campos': ('canal_whatsapp_qr_activo', 'canal_whatsapp_api_activo', 'canal_instagram_activo',
                'canal_messenger_activo', 'canal_tiktok_activo', 'canal_linkedin_activo', 'canal_youtube_activo')},
    {'id': 'ia', 'nombre': 'IA', 'descripcion': 'Clave y servicios que usan las funciones de IA del sistema.',
     'campos': ('token_ia', 'ia_features_activas', 'tika_activo', 'tika_url')},
    {'id': 'legal', 'nombre': 'Legal', 'descripcion': 'Términos y condiciones y política de privacidad.', 'campos': ()},
    {'id': 'avanzado', 'nombre': 'Avanzado', 'descripcion': 'Ajustes de funcionamiento. Cámbialos solo si conoces su efecto.',
     'campos': ('dias_cierre_higienico', 'dias_nuevo')},
)
PESTANAS_CONFIGURACION_POR_ID = {pestana['id']: pestana for pestana in PESTANAS_CONFIGURACION}

ETIQUETAS_CONFIGURACION = {
    'nombre_empresa': ('Nombre de la empresa', 'Aparece en el título del navegador y en los avisos del panel.'),
    'alias': ('Nombre corto', 'Se muestra junto al logo en el menú y en las pantallas de acceso.'),
    'titulo': ('Título web', ''),
    'descripcion': ('Descripción web', 'Resumen de una o dos frases que leen los buscadores en las páginas del panel.'),
    'logo_sistema': ('Logo', 'Se ve en el menú del panel y en los correos.'),
    'logo_sistema_white': ('Logo en blanco', 'Versión clara del logo para fondos oscuros.'),
    'ico': ('Favicon', 'Ícono de la pestaña del navegador. Cuadrado, de 64 × 64 px o más.'),
    'fondoprincipal': ('Fondo principal', ''),
    'imagenprincipal': ('Imagen «Sobre nosotros»', 'La usaba el inicio anterior del panel.'),
    'imagen_landing': ('Imagen del landing anterior', 'No cambia el landing actual: sus fotos están en la pestaña Landing.'),
    'telefono': ('Teléfono de la empresa', 'Número de Ecuador, con o sin 0 o +593 (por ejemplo 099 123 4567). Se guarda con el 0 (0991234567) y el botón «Hablar por WhatsApp» del landing agrega el 593.'),
    'email': ('Correo de la empresa', 'Se muestra en la página de contacto y a las cuentas que aún no tienen acceso.'),
    'web': ('Sitio web', ''),
    'direccion': ('Dirección', ''),
    'email_notificacion': ('Correo para notificaciones', ''),
    'canal_whatsapp_qr_activo': ('WhatsApp por QR (Baileys)', 'Si lo apagas, «QR Code» deja de aparecer al agregar una conexión.'),
    'canal_whatsapp_api_activo': ('WhatsApp Business API (Meta)', 'Necesita las credenciales de la Meta App.'),
    'canal_instagram_activo': ('Instagram Direct', ''),
    'canal_messenger_activo': ('Facebook Messenger', ''),
    'canal_tiktok_activo': ('TikTok', ''),
    'canal_linkedin_activo': ('LinkedIn', 'Necesita las credenciales de la app de LinkedIn en Conexiones de la plataforma.'),
    'canal_youtube_activo': ('YouTube', 'Necesita las credenciales de la app de Google en Conexiones de la plataforma.'),
    'token_ia': ('API key de IA del sistema', 'La usan las opciones «Crear con IA» del CRM. Sin key, esas opciones quedan desactivadas.'),
    'ia_features_activas': ('Funciones de IA del sistema', 'Interruptor general: apagado, «Crear con IA» no aparece aunque haya key.'),
    'tika_activo': ('Lectura de documentos con Apache Tika', 'Saca el texto de PDF, Word, PowerPoint e imágenes para entrenar a los agentes sin gastar tokens.'),
    'tika_url': ('URL del servicio Tika', 'Ejemplo: http://host:9998. Para leer PDF escaneados, el servidor necesita Tesseract.'),
    'dias_cierre_higienico': ('Cierre por inactividad (días)', 'Cierra sin despedida las conversaciones de sesiones sin cierre automático tras estos días sin mensajes. 0 = nunca.'),
    'dias_nuevo': ('Días para marcar un producto como nuevo', ''),
}

CAMPOS_ARCHIVO_CONFIGURACION = ('ico', 'logo_sistema', 'logo_sistema_white', 'fondo_perfil', 'banner_login',
                                'fondoprincipal', 'imagenprincipal', 'imagen_landing')
CAMPOS_IMAGEN_MARCA = ('ico', 'logo_sistema', 'logo_sistema_white', 'fondoprincipal', 'imagenprincipal', 'imagen_landing')
FORMATOS_IMAGEN_SITIO = {'PNG': ('png',), 'JPEG': ('jpg', 'jpeg'), 'WEBP': ('webp',), 'ICO': ('ico',)}
ACEPTA_IMAGEN_SITIO = '.png,.jpg,.jpeg,.webp,.ico,image/png,image/jpeg,image/webp,image/x-icon,image/vnd.microsoft.icon'
LIMITE_IMAGEN_SITIO_MB = 2


def _formato_por_cabecera(cabecera):
    if cabecera.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'PNG'
    if cabecera.startswith(b'\xff\xd8\xff'):
        return 'JPEG'
    if cabecera[:4] == b'RIFF' and cabecera[8:12] == b'WEBP':
        return 'WEBP'
    if cabecera.startswith(b'\x00\x00\x01\x00'):
        return 'ICO'
    return None


def validar_imagen_sitio(archivo):
    """Logo, ícono e imágenes del sitio: solo PNG, JPG, WebP o ICO, comprobado por la cabecera y con
    Pillow, nunca SVG (puede llevar código). Lanza ValidationError con el motivo en español."""
    from PIL import Image
    nombre = str(getattr(archivo, 'name', '') or '').lower()
    extension = nombre.rsplit('.', 1)[-1] if '.' in nombre else ''
    if extension in ('svg', 'svgz'):
        raise ValidationError('No se aceptan archivos SVG porque pueden llevar código. Sube la imagen en PNG, JPG, WebP o ICO.')
    extensiones = [e for grupo in FORMATOS_IMAGEN_SITIO.values() for e in grupo]
    if extension not in extensiones:
        raise ValidationError('Formato no permitido. Sube la imagen en PNG, JPG, WebP o ICO.')
    peso = getattr(archivo, 'size', 0) or 0
    if peso > LIMITE_IMAGEN_SITIO_MB * 1024 * 1024:
        raise ValidationError('El archivo pesa {:.1f} MB y el máximo es {} MB.'.format(peso / 1048576, LIMITE_IMAGEN_SITIO_MB))
    archivo.seek(0)
    cabecera = archivo.read(16)
    archivo.seek(0)
    formato = _formato_por_cabecera(cabecera)
    if formato is None:
        if cabecera.lstrip()[:1] == b'<':
            raise ValidationError('El archivo es un SVG o un documento de texto con otra extensión. Sube la imagen en PNG, JPG, WebP o ICO.')
        raise ValidationError('El archivo no es una imagen PNG, JPG, WebP o ICO válida.')
    if extension not in FORMATOS_IMAGEN_SITIO[formato]:
        raise ValidationError('El archivo dice .{} pero es un {}. Guárdalo con la extensión correcta y súbelo de nuevo.'.format(
            extension, 'JPG' if formato == 'JPEG' else formato))
    from seguridad.landing_config import MAX_PIXELES
    try:
        with Image.open(archivo) as imagen:
            reconocido = imagen.format
            ancho, alto = imagen.size
            if ancho * alto <= MAX_PIXELES:
                imagen.verify()
    except Exception:
        raise ValidationError('El archivo está dañado o no es una imagen válida.')
    finally:
        archivo.seek(0)
    if ancho * alto > MAX_PIXELES:
        raise ValidationError('La imagen mide {} × {} px: es demasiado grande. Redúcela a menos de {} megapíxeles.'.format(
            ancho, alto, MAX_PIXELES // 1000000))
    if reconocido != formato:
        raise ValidationError('El archivo no es una imagen PNG, JPG, WebP o ICO válida.')
    return archivo


class ConfiguracionForm(ModelFormBase):
    class Meta:
        model = Configuracion
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion',  'fondo_perfil', 'banner_login','terminosycondiciones',)

    def __init__(self, *args, **kwargs):
        super(ConfiguracionForm, self).__init__(*args, **kwargs)
        for k, campo in self.fields.items():
            etiqueta, ayuda = ETIQUETAS_CONFIGURACION.get(k, (None, ''))
            if etiqueta:
                campo.label = etiqueta
            campo.help_text = ayuda
            atributos = campo.widget.attrs
            atributos.pop('col', None)
            if k in CAMPOS_IMAGEN_MARCA:
                ayuda = ' '.join(filter(None, (ayuda, 'PNG, JPG, WebP o ICO de hasta {} MB; no se aceptan SVG.'.format(LIMITE_IMAGEN_SITIO_MB))))
                campo.help_text = ayuda
                atributos['accept'] = ACEPTA_IMAGEN_SITIO
                atributos.pop('data-allowed-file-extensions', None)
            if ayuda:
                atributos['aria-describedby'] = 'id_{}-ayuda'.format(k)
            if isinstance(campo, forms.BooleanField):
                campo.required = False
                atributos.pop('data-render', None)
                atributos.pop('data-theme', None)
                atributos.update({'class': 'form-check-input', 'role': 'switch'})
            if k == 'telefono':
                atributos.update({'inputmode': 'tel', 'autocomplete': 'tel', 'placeholder': '099 123 4567'})
            if k in ('email', 'email_notificacion'):
                atributos.update({'inputmode': 'email', 'autocomplete': 'email'})
            if k == 'web':
                atributos.update({'inputmode': 'url', 'autocomplete': 'url'})
            if k == 'nombre_empresa':
                atributos['autocomplete'] = 'organization'
            if k in ('dias_cierre_higienico', 'dias_nuevo'):
                atributos.update({'min': '0', 'inputmode': 'numeric'})
            if k == 'tika_url':
                campo.required = False
                atributos.update({'inputmode': 'url', 'spellcheck': 'false'})
            if k == 'token_ia':
                campo.required = False
                atributos['class'] = 'form-select'
                from agents_ai.providers.capacidades import solo_chat
                from crm.models import ApiKeyIA
                campo.queryset = solo_chat(ApiKeyIA.objects.filter(estado=True, status=True)).order_by('-id')
                campo.empty_label = '— Sin API key (funciones de IA del sistema desactivadas) —'

    def _get_validation_exclusions(self):
        exclusiones = super()._get_validation_exclusions()
        exclusiones.update(c for c in CAMPOS_IMAGEN_MARCA if c in self.fields)
        return exclusiones

    def _limpiar_imagen(self, campo):
        valor = self.cleaned_data.get(campo)
        if isinstance(valor, UploadedFile):
            validar_imagen_sitio(valor)
        return valor

    def clean_ico(self):
        return self._limpiar_imagen('ico')

    def clean_logo_sistema(self):
        return self._limpiar_imagen('logo_sistema')

    def clean_logo_sistema_white(self):
        return self._limpiar_imagen('logo_sistema_white')

    def clean_fondoprincipal(self):
        return self._limpiar_imagen('fondoprincipal')

    def clean_imagenprincipal(self):
        return self._limpiar_imagen('imagenprincipal')

    def clean_imagen_landing(self):
        return self._limpiar_imagen('imagen_landing')

    def clean_telefono(self):
        from seguridad.landing_config import normalizar_telefono
        valor = (self.cleaned_data.get('telefono') or '').strip()
        if valor == (self.instance.telefono or '').strip():
            return self.instance.telefono
        try:
            return normalizar_telefono(valor)
        except ValueError as ex:
            raise ValidationError(str(ex))


class CredencialMetaAppForm(ModelFormBase):
    """Credenciales de la Meta App. Lo usa la pestaña Meta de Conexiones de la plataforma (`view_conexiones`). Los
    secretos se pintan en claro en su campo (decisión del dueño, 2026-12-06: "quiero ver directo"; la pantalla es solo del
    superusuario en perfil Administrador). El mismo valor o vacío conserva el guardado; los opcionales se quitan con su
    casilla."""
    SECRETOS = ('app_secret', 'system_user_token', 'app_secrets_extra')
    QUITABLES = ('system_user_token', 'app_secrets_extra')
    ATRIBUTOS_FUERA = ('cols', 'rows', 'data-parsley-required', 'data-parsley-required-message')
    QUITAR_Y_NUEVO = 'Pega uno nuevo o marca "Quitar", no las dos cosas.'
    MARCA_OBLIGATORIO = '<span style="color:red;margin-left:2px;"><strong>*</strong></span>'
    AYUDAS = {
        'app_id': 'App settings > Basic, en la app de Meta for Developers.',
        'app_secret': 'App settings > Basic > App secret. Se guarda cifrado.',
        'app_secrets_extra': 'Solo si usas más de una Meta App: un secreto por línea. Las firmas de los webhooks se '
                             'validan contra el principal y contra estos. Se guardan cifrados.',
        'config_id': 'Configuration ID de WhatsApp Embedded Signup (Facebook Login for Business > Configurations).',
        'business_id': 'Configuración del negocio > Información del negocio (opcional).',
        'system_user_id': 'Configuración del negocio > Usuarios del sistema (opcional).',
        'system_user_token': 'Token sin vencimiento del usuario del sistema (opcional). Se guarda cifrado.',
        'es_tech_provider': 'Enciéndela cuando Meta apruebe el acceso avanzado: ahí se habilita la conexión de un clic. '
                            'Mientras esté apagada, cada número se conecta a mano con WABA ID, Phone Number ID y token.',
    }
    config_paginas = forms.CharField(
        required=False, max_length=25, label='Config ID de páginas e Instagram',
        help_text='Configuración de Facebook Login for Business del botón "Conectar con Facebook" (páginas e '
                  'Instagram). Es otra, aparte de la de WhatsApp.')
    config_anuncios = forms.CharField(
        required=False, max_length=25, label='Config ID de anuncios (opcional)',
        help_text='Configuración con ads_read del botón "Conectar cuenta publicitaria". Vacío: usa la de páginas.')
    quitar_system_user_token = forms.BooleanField(required=False, label='Quitar el token guardado')
    quitar_app_secrets_extra = forms.BooleanField(required=False, label='Quitar los secretos adicionales')

    class Meta:
        model = CredencialMetaApp
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion',
                   'fecha_registro', 'status', 'configuracion', 'ultima_sincronizacion')
        labels = {'app_id': 'App ID', 'app_secret': 'App Secret', 'es_tech_provider': 'Conexión guiada activada (Tech Provider)'}

    def __init__(self, *args, **kwargs):
        super(CredencialMetaAppForm, self).__init__(*args, **kwargs)
        from seguridad.conexiones import configs_login_meta
        self.initial.update(configs_login_meta())
        self._secretos_guardados = {campo: (getattr(self.instance, campo, '') or '') if self.instance.pk else ''
                                    for campo in self.SECRETOS}
        for campo in self.SECRETOS:
            self.initial[campo] = self._secretos_guardados[campo]
            attrs = {k: v for k, v in self.fields[campo].widget.attrs.items() if k not in self.ATRIBUTOS_FUERA}
            attrs['placeholder'] = 'Vacío conserva el guardado' if self._guardado(campo) else 'Pega el secreto'
            attrs['autocomplete'] = 'off'
            attrs['spellcheck'] = 'false'
            if campo == 'app_secrets_extra':
                attrs['rows'] = 2
                self.fields[campo].widget = forms.Textarea(attrs=attrs)
            else:
                self.fields[campo].widget = forms.TextInput(attrs=attrs)
            self.fields[campo].required = False
            if campo != 'app_secret' or self._guardado(campo):
                self.fields[campo].label = str(self.fields[campo].label).replace(self.MARCA_OBLIGATORIO, '')
        from seguridad.conexiones import _ultimos
        self.estado_secretos = {}
        for campo in self.SECRETOS:
            self.estado_secretos[campo] = self._guardado(campo)
            self.estado_secretos[f'{campo}_ultimos'] = _ultimos(self._secretos_guardados[campo]) \
                if campo != 'app_secrets_extra' and self._guardado(campo) else ''
        for nombre, ayuda in self.AYUDAS.items():
            self.fields[nombre].help_text = ayuda
        for k in self.fields:
            if k == 'es_tech_provider' or k.startswith('quitar_'):
                self.fields[k].widget.attrs['class'] = 'form-check-input'
            else:
                self.fields[k].widget.attrs.setdefault('class', 'form-control')
            if isinstance(self.auto_id, str) and '%s' in self.auto_id and not k.startswith('quitar_'):
                self.fields[k].widget.attrs['aria-describedby'] = (self.auto_id % k) + '-ayuda'
            if k in ('app_id', 'app_secret', 'business_id', 'system_user_id', 'config_paginas', 'config_anuncios'):
                self.fields[k].widget.attrs['col'] = "6"
            if k in ('system_user_token', 'app_secrets_extra', 'es_tech_provider'):
                self.fields[k].widget.attrs['col'] = "12"
            if k == 'es_tech_provider':
                self.fields[k].required = False
            self.fields[k].widget.attrs.setdefault('autocomplete', 'off')

    def _guardado(self, campo):
        return bool(self._secretos_guardados[campo].strip())

    def clean(self):
        datos = super(CredencialMetaAppForm, self).clean()
        for campo in self.SECRETOS:
            valor = (datos.get(campo) or '').strip()
            if valor and valor == self._secretos_guardados[campo].strip():
                valor = ''
            if campo in self.QUITABLES and datos.get(f'quitar_{campo}') and valor:
                self.add_error(campo, self.QUITAR_Y_NUEVO)
            elif campo in self.QUITABLES and datos.get(f'quitar_{campo}'):
                datos[campo] = ''
            elif valor:
                datos[campo] = valor
            elif self._guardado(campo):
                datos[campo] = self._secretos_guardados[campo]
            elif campo == 'app_secret':
                self.add_error(campo, 'Pega el App Secret de la app.')
            else:
                datos[campo] = ''
        return datos

    def cambios(self):
        """Campos que de verdad cambian respecto de lo guardado (sin valores). Los Config ID de login se comparan con
        `configs_login_meta()`; un secreto cuenta solo si es distinto del guardado y "Quitar" solo si había uno."""
        salida = []
        for nombre in self.changed_data:
            if nombre.startswith('quitar_'):
                base = nombre[len('quitar_'):]
                if self.cleaned_data.get(nombre) and self._guardado(base):
                    salida.append(base)
            elif nombre in self.SECRETOS:
                if (self.cleaned_data.get(nombre) or '') != self._secretos_guardados[nombre]:
                    salida.append(nombre)
            else:
                salida.append(nombre)
        return sorted(set(salida))

    def _config_login(self, campo):
        from seguridad.conexiones import FORMATO_CONFIG_ID, config_id_valido
        valor = (self.cleaned_data.get(campo) or '').strip()
        if not config_id_valido(valor):
            raise ValidationError(FORMATO_CONFIG_ID)
        return valor

    def clean_config_paginas(self):
        return self._config_login('config_paginas')

    def clean_config_anuncios(self):
        return self._config_login('config_anuncios')

    def save(self, commit=True):
        obj = super(CredencialMetaAppForm, self).save(commit=commit)
        if commit:
            from seguridad.conexiones import guardar_config_login_meta
            guardar_config_login_meta(self.cleaned_data.get('config_paginas'), self.cleaned_data.get('config_anuncios'))
        return obj


class ConfiguracionTerminosForm(ModelFormBase):
    politica_privacidad = forms.CharField(required=False, widget=forms.Textarea, label='Política de privacidad')

    class Meta:
        model = Configuracion
        fields = ('terminosycondiciones',)

    def __init__(self, *args, **kwargs):
        super(ConfiguracionTerminosForm, self).__init__(*args, **kwargs)

    def clean_terminosycondiciones(self):
        from seguridad.html_seguro import sanear_html
        return sanear_html(self.cleaned_data.get('terminosycondiciones'))

    def clean_politica_privacidad(self):
        from seguridad.html_seguro import sanear_html
        return sanear_html(self.cleaned_data.get('politica_privacidad'))


class ModuloForm(ModelFormBase):
    class Meta:
        model = Modulo
        exclude = ( 'usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'fecha_registro', 'status')


class GroupForm(ModelFormBase):
    class Meta:
        model = Group
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super(GroupForm, self).__init__(*args, **kwargs)
        self.fields['permissions'].queryset = self.fields['permissions'].queryset.\
            annotate(full_name_db=Concat('content_type__app_label', Value('__'), 'content_type__model')).\
            exclude(full_name_db__in=['sessions__session', 'auth__permission', 'contenttypes__contenttype',
                                     'admin__logentry', 'authtoken__token', 'seguridad__usuarioconectado', 'seguridad__carousel', 'seguridad__redsocial', 'seguridad__errorlog', 'seguridad__audiusuariotabla',
                                     'background_task__completedtask', 'background_task__task', 'webpush__subscriptioninfo',
                                      'webpush__pushinformation', 'webpush__group', 'authtoken__tokenproxy', 'ventas__pedidodetalle',
                                      'autenticacion__codigo', 'seguridad__usuarionotificacion', 'seguridad__sessionuser']).\
            exclude(content_type__app_label__in=("dobra", "reportes"))

        for k, v in self.fields.items():
            self.fields[k].widget.attrs['col'] = "12"

class ModuloGrupoForm(ModelFormBase):
    class Meta:
        model = ModuloGrupo
        exclude = ( 'usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'fecha_registro', 'status')

    def __init__(self, *args, **kwargs):
        kwargs["no_requeridos"] = ["modulos", "perfil"]
        super(ModuloGrupoForm, self).__init__(*args, **kwargs)
        self.fields['modulos'].queryset = self.fields['modulos'].queryset.order_by('orden')
        self.fields['modulos'].widget = forms.HiddenInput()
        self.initial["modulos"] = ""
        self.fields['perfil'].widget.attrs['class'] = 'form-select'
        self.fields['perfil'].help_text = ('Administrador: la sección sale en el menú del perfil Administrador y sus '
                                           'pantallas son solo de administración.')

    def clean_perfil(self):
        """Si el pedido no trae el perfil (un formulario viejo), se conserva el de la sección; en una nueva, Cliente."""
        return self.cleaned_data.get('perfil') or getattr(self.instance, 'perfil', None) or 'cliente'


class GroupModuloForm(ModelFormBase):
    class Meta:
        model = GroupModulo
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'fecha_registro', 'status')

    def __init__(self, *args, **kwargs):
        kwargs["no_requeridos"] = ["modulos", "group"]
        super(GroupModuloForm, self).__init__(*args, **kwargs)
        self.fields['modulos'].queryset = self.fields['modulos'].queryset.order_by('orden')
        self.fields["group"].widget = forms.HiddenInput()
        self.fields["group"].required = False  # ✅ también puedes ponerlo explícito por si acaso


class EmpresaForm(FormBase):
    nombre = forms.CharField(label='Nombre', max_length=100, required=True)
    responsables = forms.ModelMultipleChoiceField(label='Responsables',queryset=Usuario.objects.filter(status=True))
    logo = forms.ImageField(label='Logo', required=False)

    def clean(self):
        cleaned_data = super().clean()
        archivo = cleaned_data.get('logo', None)
        if archivo:
            # Validar tamaño del archivo (máximo 4 MB)
            if archivo.size > 4 * 1024 * 1024:
                self.add_error('logo', "El archivo no debe exceder los 4 MB.")
        return cleaned_data

    def save(self, commit=True, request=None):
        cleaned_data = self.cleaned_data
        archivo = cleaned_data.get('logo', None)
        empresa = self.instance if self.instance else Empresa()
        if archivo:
            extension = archivo.name.split('.')[-1]
            archivo._name = generar_nombre(f'logo_{empresa.id}', f'archivo.{extension}')
            empresa.logo = archivo
        empresa.nombre = cleaned_data.get('nombre', '')
        if commit:
            empresa.save(request)
            responsables = cleaned_data.get('responsables', None)
            if responsables:
                empresa.responsables.set(responsables)
            else:
                empresa.responsables.clear()
        return empresa


class CabMarketingMailingForm(ModelFormBase):
    class Meta:
        model = CabMarketingMailing
        fields = ('name', 'file')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['file'].widget = forms.FileInput(attrs={'class': 'dropify', 'col': '12'})
        self.fields['file'].required = True
        self.fields['file'].help_text = u'Max size 10MB, .xls or .xlsx format'


class MarketingMailSendForm(ModelFormBase):
    class Meta:
        model = TaskMarketingMail
        fields = ('cab', 'title', 'body', 'envia_copia', 'correo_copia', 'image')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['cab'].widget.attrs['class'] = 'jselect2'
        self.fields['cab'].queryset = CabMarketingMailing.objects.filter(status=True)
        self.fields['body'].widget = forms.Textarea(attrs={'rows': '5', 'class': 'summernote'})
        self.fields['image'].widget = forms.FileInput(attrs={'class': 'dropify', 'col': '12'})
        self.fields['correo_copia'].widget.attrs['placeholder'] = 'Enter the CC email address'
        self.fields['title'].widget.attrs['placeholder'] = 'Enter the email subject'


class SendMailingForm(ModelFormBase):
    class Meta:
        model = TaskMarketingMail
        fields = ()
