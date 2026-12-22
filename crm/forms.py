import json

from django import forms
from django.db import models
from django.db.models import Q

from autenticacion.models import Usuario
from core.custom_forms import FormModeloBase
from core.custom_models import ModelFormBase
from core.validadores import es_color_hex
from crm.models import PerfilNegocioIA, ActividadEconomica, Industria, ProductoIA, ServicioIA, RespuestaEntrenadaIA, \
    DepartamentoChatBot, AgentesIA, ApiKeyIA, HerramientaAgente, FaqAgente, \
    EndpointApiChatbot, CredencialApiChatbot, Cliente


class PerfilNegocioIAForm(ModelFormBase):
    class Meta:
        model = PerfilNegocioIA
        fields = (
            'industria', 'actividad', 'nombre_empresa', 'sitio_web', 'localidad',
            'publico_objetivo', 'descripcion_empresa',
        )

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        super().__init__(*args, **kwargs)
        self.fields['industria'].queryset = Industria.objects.filter(status=True)
        self.fields['industria'].widget.attrs['data-urladd'] = "/crm/entrenamiento/?action=add_new_industria"
        self.fields['actividad'].queryset = ActividadEconomica.objects.filter(status=True)
        self.fields['actividad'].widget.attrs['data-urladd'] = "/crm/entrenamiento/?action=add_new_actividad"
        for k, v in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            self.fields[k].required = True
            if k in ('descripcion_empresa', 'publico_objetivo'):
                self.fields[k].widget.attrs['rows'] = 3
            if k in ('industria', 'actividad'):
                self.fields[k].widget.attrs['class'] = 'form-control select2'
            if k in ('industria', 'actividad', 'nombre_empresa', 'sitio_web', 'localidad'):
                self.fields[k].widget.attrs['col'] = '6'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'


class MarcaForm(ModelFormBase):
    """«Tu marca · Solo una vez»: nombre y a qué se dedica. El logo y los colores los guarda la vista."""
    class Meta:
        model = PerfilNegocioIA
        fields = ('nombre_empresa', 'descripcion_empresa')
        labels = {'nombre_empresa': 'Nombre de la empresa', 'descripcion_empresa': '¿A qué se dedica?'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre, campo in self.fields.items():
            campo.required = True
            campo.widget.attrs['class'] = 'form-control'
        self.fields['nombre_empresa'].widget.attrs['maxlength'] = '200'
        self.fields['descripcion_empresa'].widget.attrs.update({'rows': 3, 'placeholder': 'Ej.: servicios de software para universidades'})


class MaterialMarcaForm(ModelFormBase):
    """«Material de la empresa · Tono y contacto»: datos del negocio en `PerfilNegocioIA` (la voz va en `MarcaEquipo`)."""
    class Meta:
        model = PerfilNegocioIA
        fields = ('industria', 'actividad', 'publico_objetivo', 'sitio_web', 'localidad')
        labels = {'industria': 'Industria', 'actividad': 'Actividad económica', 'publico_objetivo': 'Público objetivo',
                  'sitio_web': 'Sitio web', 'localidad': 'Ciudad o zona'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre, campo in self.fields.items():
            campo.required = False
            campo.widget.attrs['class'] = 'form-control'
        for nombre in ('industria', 'actividad'):
            if nombre in self.fields:
                modelo = Industria if nombre == 'industria' else ActividadEconomica
                self.fields[nombre].queryset = modelo.objects.filter(status=True)
                self.fields[nombre].widget.attrs['class'] = 'form-select'
        self.fields['publico_objetivo'].widget.attrs.update({'rows': 2, 'placeholder': 'Ej.: universidades y colegios de Ecuador'})


class IndustriaForm(ModelFormBase):
    class Meta:
        model = Industria
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'fecha_registro', 'status')

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        super(IndustriaForm, self).__init__(*args, **kwargs)
        for k, v in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'


class ActividadEconomicaForm(ModelFormBase):
    class Meta:
        model = ActividadEconomica
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'fecha_registro', 'status')

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        super(ActividadEconomicaForm, self).__init__(*args, **kwargs)
        for k, v in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'


class ProductoIAForm(ModelFormBase):
    para_todas = forms.BooleanField(required=False, label='Para todas mis marcas')

    class Meta:
        model = ProductoIA
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'fecha_registro', 'status', 'perfil', 'marca')

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        varias = kwargs.pop('varias_marcas', False)
        super(ProductoIAForm, self).__init__(*args, **kwargs)
        for k, v in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'
        if varias:
            self.fields['para_todas'].widget.attrs['class'] = 'form-check-input'
            self.fields['para_todas'].initial = bool(self.instance.pk) and self.instance.marca_id is None
        else:
            del self.fields['para_todas']


class ServicioIAForm(ModelFormBase):
    para_todas = forms.BooleanField(required=False, label='Para todas mis marcas')

    class Meta:
        model = ServicioIA
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'fecha_registro', 'status', 'perfil', 'marca')

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        varias = kwargs.pop('varias_marcas', False)
        super(ServicioIAForm, self).__init__(*args, **kwargs)
        for k, v in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'
        if varias:
            self.fields['para_todas'].widget.attrs['class'] = 'form-check-input'
            self.fields['para_todas'].initial = bool(self.instance.pk) and self.instance.marca_id is None
        else:
            del self.fields['para_todas']


class RespuestaEntrenadaIAForm(ModelFormBase):
    class Meta:
        model = RespuestaEntrenadaIA
        exclude = ('usuario_modificacion', 'fecha_modificacion', 'usuario_creacion', 'fecha_registro', 'status', 'perfil', 'marca')

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        super(RespuestaEntrenadaIAForm, self).__init__(*args, **kwargs)
        for k, v in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'



class DepartamentoChatBotForm(ModelFormBase):
    # Campo virtual: el operador edita una línea por trigger (más cómodo que
    # un JSON crudo). Se serializa a lista al guardar.
    reset_triggers_lineas = forms.CharField(
        required=False,
        label='Triggers de reset',
        help_text='Una palabra/frase por línea. Si el cliente envía cualquiera, '
                  'el flujo se reinicia desde el saludo. Aplica a este depto solamente.',
        widget=forms.Textarea(attrs={
            'rows': 4, 'col': '12',
            'placeholder': 'reiniciar\ncancelar\nvolver al inicio\notra placa',
        }),
    )

    class Meta:
        model = DepartamentoChatBot
        fields = ('nombre', 'color', 'mensaje_saludo',
                  'palabras_clave', 'es_default', 'activo_tradicional',
                  'mensaje_reset')

    def clean_color(self):
        color = (self.cleaned_data.get('color') or '').strip()
        if color and not es_color_hex(color):
            raise forms.ValidationError('El color debe tener el formato #RRGGBB.')
        return color

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        super(DepartamentoChatBotForm, self).__init__(*args, **kwargs)
        # Pre-cargar triggers existentes en formato textarea.
        if self.instance and self.instance.pk:
            triggers = self.instance.reset_triggers or []
            if isinstance(triggers, list):
                self.fields['reset_triggers_lineas'].initial = '\n'.join(
                    str(t) for t in triggers if str(t or '').strip()
                )
        for k, v in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            if k in ('nombre',):
                self.fields[k].widget.attrs['col'] = '8'
                self.fields[k].widget.attrs['placeholder'] = 'Ej: Matrículas y cobranzas'
            elif k in ('color',):
                self.fields[k].widget.attrs['col'] = '4'
                self.fields[k].widget = forms.TextInput(attrs={
                    'type': 'color', 'class': 'form-control', 'col': '4',
                })
            elif k == 'mensaje_saludo':
                self.fields[k].widget.attrs['rows'] = 3
                self.fields[k].widget.attrs['col'] = '12'
                self.fields[k].widget.attrs['placeholder'] = (
                    '🎓 Hola {{contacto.nombre}}, bienvenido al Centro de Atención. '
                    '¿En qué te ayudo hoy?'
                )
                self.fields[k].required = False
            elif k == 'palabras_clave':
                self.fields[k].widget.attrs['rows'] = 4
                self.fields[k].widget.attrs['col'] = '12'
                self.fields[k].widget.attrs['placeholder'] = (
                    'matricula\nmatrícula\ninscripción\npago\nsaldo'
                )
                self.fields[k].required = False
            elif k == 'mensaje_reset':
                self.fields[k].widget.attrs['rows'] = 2
                self.fields[k].widget.attrs['col'] = '12'
                self.fields[k].widget.attrs['placeholder'] = (
                    '🔄 Empezamos de nuevo. ¿En qué te ayudo?'
                )
                self.fields[k].required = False
            elif k in ('es_default', 'activo_tradicional'):
                self.fields[k].widget.attrs['class'] = 'form-check-input'
                self.fields[k].widget.attrs['col'] = '6'
                self.fields[k].required = False

            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'

    def save(self, commit=True):
        instance = super().save(commit=False)
        raw = self.cleaned_data.get('reset_triggers_lineas') or ''
        instance.reset_triggers = [
            line.strip().lower() for line in raw.splitlines() if line.strip()
        ]
        if commit:
            instance.save()
        return instance


_CFG_RANGES = {
    'cfg_faiss_k':            (1, 20),
    'cfg_faiss_fetch_k':      (5, 80),
    'cfg_max_context_chars':  (500, 16000),
    'cfg_max_static_chars':   (500, 10000),
    'cfg_history_turns':      (1, 30),
    'cfg_user_snippet':       (50, 1500),
    'cfg_ai_snippet':         (50, 4000),
    'cfg_max_output_tokens':  (200, 8000),
    'cfg_topic_anchor_chars': (50, 800),
    # Humanizacion — rangos que <input type=number> enforza en el browser
    'humaniz_chars_burbuja_ideal': (80,  400),
    'humaniz_chars_burbuja_max':   (150, 600),
    'humaniz_max_burbujas':        (1,   8),
    'humaniz_lectura_cps':         (30,  200),
    'humaniz_escritura_cps':       (10,  60),
}

_CFG_RANGES_FLOAT = {
    'temperature':                 (0.0,  1.0, 0.05),
    'humaniz_lectura_max_seg':     (1.0,  10.0, 0.5),
    'humaniz_escritura_min_seg':   (0.0,  3.0, 0.1),
    'humaniz_escritura_max_seg':   (2.0,  15.0, 0.5),
}

_SWITCH_FIELDS = ('anotar_listas', 'humanizar_timing', 'memoria_rag_activa')


def claves_asignables(usuario):
    """API keys que `usuario` puede asignar a sus agentes, editar o borrar por id: las de su perfil; el superusuario,
    todas. Las globales no se eligen a mano; solo el Administrador las pone como respaldo, y en la cadena de una key de un
    cliente entran solo si ese cliente puede usar la IA de la plataforma (`crm/topes_ia._cadena_permitida`)."""
    from whatsapp.permisos_sesion import ve_todo
    consulta = ApiKeyIA.objects.filter(status=True)
    if ve_todo(usuario):
        return consulta
    if not getattr(usuario, 'is_authenticated', False):
        return consulta.none()
    return consulta.filter(perfil__usuario=usuario)


class AgentesIAForm(ModelFormBase):
    class Meta:
        model = AgentesIA
        # NOTA: `modelo` ya NO está aquí — ahora vive en ApiKeyIA (diferentes
        # providers por key, cada uno con sus propios modelos).
        fields = (
            'nombre', 'descripcion', 'apikey', 'prompt_template', 'anotar_listas',
            'cfg_faiss_k', 'cfg_faiss_fetch_k', 'cfg_max_context_chars', 'cfg_max_static_chars',
            'cfg_history_turns', 'cfg_user_snippet', 'cfg_ai_snippet',
            'cfg_max_output_tokens', 'cfg_topic_anchor_chars', 'memoria_rag_activa',
            # Humanizacion (preset + persona + estilo + timing)
            'personalidad_preset',
            'nombre_bot', 'mensaje_bienvenida', 'personalidad', 'tono', 'estilo_escritura', 'temperature',
            'humanizar_timing',
            'humaniz_chars_burbuja_ideal', 'humaniz_chars_burbuja_max', 'humaniz_max_burbujas',
            'humaniz_lectura_cps', 'humaniz_escritura_cps',
            'humaniz_lectura_max_seg', 'humaniz_escritura_min_seg', 'humaniz_escritura_max_seg',
        )

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        super().__init__(*args, **kwargs)
        from agents_ai.providers.capacidades import solo_chat
        # Las keys de imágenes no responden chats: no se ofrecen (ni se aceptan) para un agente.
        self.fields['apikey'].queryset = solo_chat(claves_asignables(getattr(self.request, 'user', None)))

        # Si es un agente nuevo (sin pk), forzamos que cada input arranque con
        # el default del modelo como valor inicial. Django ModelForm ya lo hace
        # para algunos casos pero con defaults que son callables o Decimal/enum
        # a veces queda en blanco; esto normaliza el comportamiento asi el
        # usuario ve los valores recomendados listos para aceptar o ajustar.
        if not (self.instance and self.instance.pk):
            for name, f in self.fields.items():
                try:
                    model_field = AgentesIA._meta.get_field(name)
                except Exception:
                    continue
                if f.initial in (None, ''):
                    default = getattr(model_field, 'default', None)
                    # NOT_PROVIDED es la clase sentinel cuando el field no tiene
                    # default. Es callable (cualquier clase lo es), asi que hay
                    # que descartarla antes de invocar default().
                    if default is models.NOT_PROVIDED:
                        continue
                    if callable(default):
                        try:
                            default = default()
                        except Exception:
                            default = None
                    if default is not None:
                        f.initial = default
        # Parámetros heredados del Centro de IA: se muestran como placeholder en
        # los campos vacíos, para que el usuario vea qué valor va a regir si no
        # escribe nada. Dejar el campo en blanco = heredar.
        from crm.ia_config import CAMPOS_HEREDABLES, parametros_efectivos
        try:
            _heredados = parametros_efectivos(
                agente=self.instance if (self.instance and self.instance.pk) else None,
                perfil_id=getattr(self.instance, 'perfil_id', None),
            )
        except Exception:
            _heredados = {}

        # memoria_rag_activa es nullable en el modelo (NULL = heredar), pero el
        # switch de la UI es binario. Se le da el valor efectivo como initial:
        # guardar desde este form fija un valor explícito para ese agente.
        if 'memoria_rag_activa' in self.fields and _heredados.get('memoria_rag_activa') is not None:
            self.fields['memoria_rag_activa'].required = False
            if self.fields['memoria_rag_activa'].initial is None:
                self.fields['memoria_rag_activa'].initial = _heredados['memoria_rag_activa']

        for k, v in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            self.fields[k].widget.attrs['col'] = '12'
            if k in CAMPOS_HEREDABLES and k not in _SWITCH_FIELDS:
                self.fields[k].required = False
                heredado = _heredados.get(k)
                if heredado is not None:
                    self.fields[k].widget.attrs['placeholder'] = f'Hereda: {heredado}'
            if k in ('apikey', 'tono'):
                self.fields[k].widget.attrs['class'] = 'select2'
            if k in _SWITCH_FIELDS:
                self.fields[k].widget.attrs['class'] = "js-switch"
                self.fields[k].widget.attrs['data-render'] = "switchery"
                self.fields[k].widget.attrs['data-theme'] = "default"
                self.fields[k].widget.attrs['col'] = '12'
            if k in _CFG_RANGES:
                lo, hi = _CFG_RANGES[k]
                self.fields[k].widget.attrs['class'] = 'form-control form-control-sm'
                self.fields[k].widget.attrs['col'] = '6'
                self.fields[k].widget.attrs['min'] = str(lo)
                self.fields[k].widget.attrs['max'] = str(hi)
                self.fields[k].widget.input_type = 'number'
            if k in _CFG_RANGES_FLOAT:
                lo, hi, step = _CFG_RANGES_FLOAT[k]
                self.fields[k].widget.attrs['class'] = 'form-control form-control-sm'
                self.fields[k].widget.attrs['col'] = '6'
                self.fields[k].widget.attrs['min']  = str(lo)
                self.fields[k].widget.attrs['max']  = str(hi)
                self.fields[k].widget.attrs['step'] = str(step)
                self.fields[k].widget.input_type = 'number'
            if k in ('personalidad', 'estilo_escritura'):
                self.fields[k].widget.attrs['rows'] = '3'
                self.fields[k].widget.attrs['col']  = '12'
            if k == 'mensaje_bienvenida':
                self.fields[k].widget.attrs['rows'] = '3'
                self.fields[k].widget.attrs['col']  = '12'
                self.fields[k].widget.attrs['placeholder'] = (
                    'Ej: ¡Hola! 👋 Soy Sofía. Te ayudo con tu plan de salud. '
                    '¿Me das tu cédula (10 dígitos) para empezar?'
                )
            if k in ('nombre_bot',):
                self.fields[k].widget.attrs['col'] = '6'
            if k == 'nombre':
                self.fields[k].label = 'Nombre del asistente'
            if k == 'descripcion':
                # Objetivo del asistente (lote 2): el prompt lo usa como {descripcion_agente}.
                self.fields[k].label = 'Objetivo del asistente'
                self.fields[k].widget.attrs['rows'] = '3'
                self.fields[k].widget.attrs['placeholder'] = (
                    'Ej: Atender consultas de lentes y armazones, dar precios y agendar la prueba de vista.')
            if k == 'personalidad_preset':
                # El preset se elige clickeando una card visual; el <select>
                # lo dejamos visible como fallback accesible y para form post.
                self.fields[k].widget.attrs['class'] = 'form-select form-select-sm personalidad-preset-select'
                self.fields[k].widget.attrs['col'] = '12'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'

    def clean_apikey(self):
        """Las keys elegidas ya pasaron por `claves_asignables`. Al editar se conservan las que el agente ya tenía y
        este usuario no puede elegir (p. ej. una global que puso un superusuario): no se quitan sin que se vean."""
        elegidas = self.cleaned_data.get('apikey')
        if not (self.instance and self.instance.pk):
            return elegidas
        ocultas = set(self.instance.apikey.exclude(pk__in=self.fields['apikey'].queryset.values('pk'))
                      .values_list('pk', flat=True))
        if not ocultas:
            return elegidas
        return ApiKeyIA.objects.filter(pk__in=set(elegidas.values_list('pk', flat=True)) | ocultas)


class HerramientaAgenteForm(ModelFormBase):
    class Meta:
        model = HerramientaAgente
        fields = (
            'nombre_amigable', 'nombre', 'descripcion', 'metodo', 'url',
            'ubicacion_params', 'timeout', 'plantilla_respuesta', 'activo',
        )

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        super().__init__(*args, **kwargs)
        for k, v in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control form-control-sm'
            self.fields[k].widget.attrs['col'] = '12'
            if k in ('metodo', 'ubicacion_params'):
                self.fields[k].widget.attrs['class'] = 'form-select form-select-sm'
                self.fields[k].widget.attrs['col'] = '6'
            if k == 'timeout':
                self.fields[k].widget.attrs['col'] = '6'
                self.fields[k].widget.attrs['min'] = '1'
                self.fields[k].widget.attrs['max'] = '30'
            if k == 'activo':
                self.fields[k].widget.attrs['class'] = "js-switch"
                self.fields[k].widget.attrs['data-render'] = "switchery"
                self.fields[k].widget.attrs['data-theme'] = "default"
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'


class FaqAgenteForm(ModelFormBase):
    class Meta:
        model = FaqAgente
        fields = ('pregunta', 'respuesta', 'prioridad', 'estado')

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        super().__init__(*args, **kwargs)
        for k, v in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control form-control-sm'
            self.fields[k].widget.attrs['col'] = '12'
            if k == 'prioridad':
                self.fields[k].widget.attrs['col'] = '6'
                self.fields[k].widget.attrs['min'] = '0'
                self.fields[k].widget.attrs['max'] = '100'
            if k == 'estado':
                self.fields[k].widget.attrs['class'] = 'form-select form-select-sm'
                self.fields[k].widget.attrs['col'] = '6'
            if k in ('pregunta', 'respuesta'):
                self.fields[k].widget.attrs['rows'] = '2' if k == 'pregunta' else '3'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'


_PREFIJO_MODELO_POR_PROVEEDOR = {2: 'gemini-', 3: 'gpt-', 4: 'claude-', 6: 'deepseek-', 10: 'magnific-'}
_NOMBRE_PROVEEDOR = {2: 'Gemini', 3: 'OpenAI', 4: 'Claude', 5: 'Ollama', 6: 'DeepSeek', 7: 'Huawei MaaS', 8: 'Ollama Local', 9: 'MiniMax', 10: 'Magnific'}
_PROVEEDORES_REQUIEREN_BASE_URL = (7,)


_ETIQUETAS_API_KEY = {
    'alias': ('Alias', ''),
    'proveedor': ('Proveedor', ''),
    'modelo': ('Código del modelo', 'Es el código que se envía al proveedor. Se llena al elegir un modelo; edítalo si el '
                                    'proveedor lo renombra o no está en la lista. Vacío = el modelo por defecto del '
                                    'proveedor.'),
    'descripcion': ('Clave API', ''),
    'base_url': ('Base URL', 'Obligatoria en Huawei MaaS. En los demás, solo si usas un servidor propio.'),
    'usuario': ('Usuario', ''),
    'contrasena': ('Contraseña', ''),
    'estado': ('Activa', ''),
    'tope_tokens': ('Tope de tokens', 'Vacío o 0: sin tope.'),
    'tope_periodo': ('Período del tope', ''),
    'clave_respaldo': ('Clave de respaldo', 'Responde si esta llega al tope o falla.'),
}


class ApiKeyIAForm(ModelFormBase):
    class Meta:
        model = ApiKeyIA
        fields = ('alias', 'proveedor', 'modelo', 'descripcion', 'base_url', 'usuario', 'contrasena', 'estado',
                  'tope_tokens', 'tope_periodo', 'clave_respaldo')
        widgets = {'descripcion': forms.TextInput, 'contrasena': forms.TextInput}

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        super().__init__(*args, **kwargs)
        self._limitar_respaldos()
        self._modelo_a_mano()
        self._video_solo_administrador()
        for campo, (etiqueta, ayuda) in _ETIQUETAS_API_KEY.items():
            self.fields[campo].label, self.fields[campo].help_text = etiqueta, ayuda
        for k, v in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            self.fields[k].widget.attrs['col'] = '6'
            if k in ('estado'):
                self.fields[k].widget.attrs['class'] = "js-switch"
                self.fields[k].widget.attrs['data-render'] = "switchery"
                self.fields[k].widget.attrs['data-theme'] = "default"
                self.fields[k].widget.attrs['col'] = '3'
            if k in ('descripcion',):
                self.fields[k].widget.attrs['col'] = '12'
            if k in ('base_url',):
                self.fields[k].required = False
                self.fields[k].widget.attrs['col'] = '12'
                self.fields[k].widget.attrs['placeholder'] = 'https://… (vacío: la del proveedor)'
            if k in ('proveedor',):
                self.fields[k].widget.attrs['class'] = "form-control jselect"
                self.fields[k].widget.attrs['col'] = '6'
            if k == 'tope_tokens':
                self.fields[k].widget.attrs.update({'col': '4', 'min': '0', 'inputmode': 'numeric'})
            if k in ('tope_periodo', 'clave_respaldo'):
                self.fields[k].widget.attrs['col'] = '4'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'
        self.fields['modelo_lista'].widget.attrs.update({'class': 'form-select', 'data-cia-modelo-lista': ''})
        self.fields['modelo'].widget.attrs.update({'data-cia-modelo-codigo': '', 'autocomplete': 'off',
                                                   'spellcheck': 'false', 'placeholder': 'Ej.: deepseek-v4.1-flash-1017'})

    def _modelo_a_mano(self):
        """«Modelo» es una lista de ayuda (catálogo del código y modelos con precio en Modelos y precios) y «Código del
        modelo» es lo que se guarda: se llena al elegir de la lista y se puede escribir a mano si el proveedor publica un
        modelo que la lista no tiene (pedido del dueño, 2026-12-10). El código se valida con `clean_modelo`, no contra
        la lista."""
        from crm.models import PrecioModeloIA
        catalogo = list(ApiKeyIA._meta.get_field('modelo').choices)
        conocidos = {valor for valor, _texto in catalogo}
        try:
            con_precio = sorted({m.strip() for m in PrecioModeloIA.objects.filter(status=True).values_list('modelo', flat=True)
                                 if m and m.strip() not in conocidos})
        except Exception:
            con_precio = []
        catalogo += [(m, f'{m} (de Modelos y precios)') for m in con_precio]
        actual = (self.instance.modelo or '').strip() if self.instance.pk else ''
        self.fields['modelo'] = forms.CharField(required=False, max_length=100, widget=forms.TextInput)
        self.fields['modelo_lista'] = forms.ChoiceField(
            required=False, label='Modelo', help_text='Elige uno de la lista o escribe el código abajo.',
            choices=[('', 'Elige de la lista o escribe el código abajo')] + catalogo,
            initial=actual if actual in {v for v, _t in catalogo} else '')

    def clean_modelo(self):
        from crm.view_centro_ia_precios import NOMBRE_MODELO
        modelo = (self.cleaned_data.get('modelo') or '').strip()
        if modelo and not NOMBRE_MODELO.match(modelo):
            raise forms.ValidationError('Escribe el código tal como lo da el proveedor: letras, números, puntos, '
                                        'guiones, dos puntos o barras, hasta 100 caracteres.')
        return modelo

    def _es_administrador(self):
        from seguridad.perfiles import es_administrador_plataforma
        return es_administrador_plataforma(getattr(self.request, 'user', None))

    def _video_solo_administrador(self):
        """Los modelos de video solo los asigna el administrador de la plataforma, en claves de la plataforma."""
        if self._es_administrador():
            return
        from agents_ai.providers.capacidades import es_modelo_video
        campo = self.fields['modelo_lista']
        campo.choices = [(valor, texto) for valor, texto in campo.choices if not es_modelo_video(valor)]

    def _get_validation_exclusions(self):
        excluidos = super()._get_validation_exclusions()
        excluidos.add('modelo')
        return excluidos

    def _limitar_respaldos(self):
        """Respaldos que se pueden elegir: las claves activas de la organización y, solo para el Administrador de la
        plataforma, las globales. Un cliente nunca pone una clave de la plataforma como respaldo de la suya (lo que
        llegue por otro camino lo filtra `crm.topes_ia._cadena_permitida`)."""
        from django.db.models import Q
        campo = self.fields['clave_respaldo']
        perfil = PerfilNegocioIA.objects.filter(usuario=self.request.user).first() if getattr(self, 'request', None) else None
        propias = Q(perfil=perfil) if perfil else Q(pk__in=[])
        filtro = (Q(es_global=True) | propias) if self._es_administrador() else propias
        consulta = ApiKeyIA.objects.filter(status=True, estado=True).filter(filtro)
        if self.instance.pk:
            consulta = consulta.exclude(pk=self.instance.pk)
        campo.queryset = consulta.order_by('proveedor', 'id')
        campo.label_from_instance = lambda k: f'{k.alias or k.get_proveedor_display()} (#{k.id})'
        campo.empty_label = 'Sin respaldo'
        self.fields['tope_tokens'].required = False

    def clean(self):
        cleaned = super().clean()
        if 'clave_respaldo' in cleaned:
            if 'modelo' in cleaned:
                self.instance.modelo = (cleaned.get('modelo') or '').strip()
            self.instance.clave_respaldo = cleaned.get('clave_respaldo')
            problema = self.instance.problema_respaldo()
            if problema:
                self.add_error('clave_respaldo', problema)
        proveedor = cleaned.get('proveedor')
        modelo = (cleaned.get('modelo') or '').strip()
        base_url = (cleaned.get('base_url') or '').strip()
        if proveedor and modelo:
            prefijo = _PREFIJO_MODELO_POR_PROVEEDOR.get(proveedor)
            if prefijo and not modelo.startswith(prefijo):
                nombre = _NOMBRE_PROVEEDOR.get(proveedor, 'el proveedor seleccionado')
                self.add_error('modelo', f'El modelo seleccionado no es compatible con {nombre}. Elige un modelo que empiece con "{prefijo}" o déjalo vacío para usar el default.')
        if proveedor == 10 and not modelo:
            self.add_error('modelo', 'Elige el modelo de Magnific: FLUX.2 Pro (imágenes) o Kling 2.6 Pro (video).')
        if proveedor == 10 and base_url:
            self.add_error('base_url', 'Magnific no usa Base URL: deja el campo vacío.')
        elif proveedor == 9 and base_url:
            from agents_ai.providers.minimax import base_permitida
            if not base_permitida(base_url):
                self.add_error('base_url', 'La Base URL de MiniMax debe ser https y de un host oficial (api.minimax.io).')
        elif base_url and not (proveedor == 8 and self._es_administrador()):
            from core.red_segura import DestinoBloqueado, resolver_destino_seguro
            if not base_url.lower().startswith('https://'):
                self.add_error('base_url', 'La Base URL debe empezar con https://.')
            else:
                try:
                    resolver_destino_seguro(base_url, permitir_sin_resolver=True)
                except DestinoBloqueado as ex:
                    self.add_error('base_url', f'La Base URL no está permitida: {ex}')
        if modelo and proveedor:
            from agents_ai.providers.capacidades import es_modelo_imagen, es_modelo_video
            from agents_ai.providers.minimax import MODELOS_IMAGEN_MINIMAX, modelo_compatible
            if es_modelo_video(modelo) and not self._es_administrador():
                self.add_error('modelo', 'Los modelos de video solo los asigna el administrador de la plataforma.')
            elif es_modelo_video(modelo) and proveedor in (9, 10) and self.instance.pk and (
                    self.instance.agentesia_set.filter(status=True).exists()
                    or self.instance.configuraciones_que_usan.exists()):
                self.add_error('modelo', 'Esta key responde chats (asistentes o la key de IA del sistema) y una key de '
                                         'video no responde chats. Quítala de allí antes de cambiarla a un modelo de video.')
            elif proveedor != 10 and modelo.startswith('magnific-'):
                self.add_error('modelo', f'El modelo {modelo} solo se usa con Magnific.')
            elif proveedor not in (9, 10) and es_modelo_video(modelo):
                self.add_error('modelo', f'El modelo {modelo} solo se usa con MiniMax.')
            elif proveedor == 9 and not modelo_compatible(modelo):
                self.add_error('modelo', 'El modelo seleccionado no es compatible con MiniMax. Elige un modelo que empiece con "MiniMax-", image-01 o déjalo vacío para usar el default.')
            elif proveedor != 9 and modelo in MODELOS_IMAGEN_MINIMAX:
                self.add_error('modelo', f'El modelo {modelo} solo se usa con MiniMax.')
            elif es_modelo_imagen(modelo) and self.instance.pk and self.instance.agentesia_set.filter(status=True).exists():
                self.add_error('modelo', 'Esta key está asignada a uno o más agentes y una key de imágenes no responde chats. Quítala de los agentes antes de cambiarla a un modelo de imágenes.')
            elif es_modelo_imagen(modelo) and self.instance.pk and self.instance.configuraciones_que_usan.exists():
                self.add_error('modelo', 'Esta key es la API key de IA del sistema y una key de imágenes no responde chats. Elige otra en Configuración antes de cambiarla a un modelo de imágenes.')
        if self.instance.pk and 'modelo' in cleaned and 'modelo' not in self.errors:
            problema = self.instance.problema_como_respaldo(modelo)
            if problema:
                self.add_error('modelo', problema)
        if proveedor in _PROVEEDORES_REQUIEREN_BASE_URL and not base_url:
            nombre = _NOMBRE_PROVEEDOR.get(proveedor, 'este proveedor')
            self.add_error('base_url', f'{nombre} requiere la Base URL del despliegue.')
        if proveedor in (2, 3, 4, 5) and base_url:
            cleaned['base_url'] = ''
        return cleaned


def _ultimos_secretos(secretos):
    """'guardado ···xxxx' con los 4 últimos caracteres del secreto principal, o '' si no hay nada guardado."""
    if not isinstance(secretos, dict) or not secretos:
        return ''
    valores = [secretos.get(k) for k in ('token', 'password', 'valor')]
    valores += [v for v in (secretos.get('headers') or {}).values()] if isinstance(secretos.get('headers'), dict) else []
    valores += list(secretos.values())
    texto = next((v for v in valores if isinstance(v, str) and v), '')
    return f'guardado ···{texto[-4:]}' if len(texto) >= 8 else 'guardado ···'


class CredencialApiChatbotForm(ModelFormBase):
    """Form de credenciales API (Bearer / Basic / ApiKey / Custom).
    `secretos` es un JSON libre — el contenido depende de `tipo`. Se guardan cifrados y se muestran completos a quien
    puede editar la credencial (decisión del dueño, 2026-12-07); al editar, vacío conserva los secretos guardados.
    """
    class Meta:
        model = CredencialApiChatbot
        fields = ('nombre', 'tipo', 'secretos', 'descripcion')

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        super().__init__(*args, **kwargs)
        for k, _ in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            self.fields[k].widget.attrs['col'] = '12'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'
        self.fields['nombre'].widget.attrs['col'] = '6'
        self.fields['tipo'].widget.attrs['col'] = '6'
        self.fields['tipo'].widget.attrs['class'] = 'form-control jselect'
        self.guardado = _ultimos_secretos(self.instance.secretos) if self.instance.pk else ''
        self.fields['secretos'] = forms.CharField(
            required=False, label=self.fields['secretos'].label, help_text=self.fields['secretos'].help_text,
            widget=forms.Textarea(attrs={
                'class': 'form-control font-monospace', 'rows': 4, 'col': '12', 'autocomplete': 'off',
                'placeholder': ('Déjalo vacío para conservar los secretos guardados.' if self.guardado else
                                'Bearer: {"token": "..."} · Basic: {"usuario": "...", "password": "..."} · '
                                'ApiKey header: {"nombre_header": "X-API-Key", "valor": "..."}'),
            }),
        )
        guardados = self.instance.secretos if self.instance.pk else None
        self.initial['secretos'] = (json.dumps(guardados, ensure_ascii=False, indent=2)
                                    if isinstance(guardados, dict) and guardados else '')
        self.fields['descripcion'].widget = forms.Textarea(attrs={
            'class': 'form-control', 'rows': 2, 'col': '12',
        })

    def clean_secretos(self):
        texto = (self.cleaned_data.get('secretos') or '').strip()
        if not texto:
            return self.instance.secretos if self.instance.pk and isinstance(self.instance.secretos, dict) else {}
        try:
            valor = json.loads(texto)
        except ValueError:
            raise forms.ValidationError('Escribe los secretos como JSON, por ejemplo {"token": "..."}.')
        if not isinstance(valor, dict):
            raise forms.ValidationError('Los secretos deben ser un objeto JSON, por ejemplo {"token": "..."}.')
        return valor


class EndpointApiChatbotForm(ModelFormBase):
    """Form de endpoints API reutilizables (host + auth + headers default)."""
    class Meta:
        model = EndpointApiChatbot
        fields = ('nombre', 'base_url', 'credencial', 'headers_default',
                  'timeout_seg', 'descripcion')

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        self.dueno_id = kwargs.pop('dueno_id', None)
        super().__init__(*args, **kwargs)
        # Solo credenciales del mismo dueño que el endpoint; la que ya tiene se conserva (ver `clean`).
        del_dueno = Q(usuario_id=self.dueno_id) if self.dueno_id else Q(usuario__isnull=True)
        actual = Q(pk=self.instance.credencial_id) if self.instance.credencial_id else Q(pk__in=[])
        self.fields['credencial'].queryset = CredencialApiChatbot.objects.filter(
            (Q(status=True) & del_dueno) | actual,
        ).order_by('nombre')
        self.fields['credencial'].required = False
        self.fields['credencial'].empty_label = '— Sin credencial (público) —'
        for k, _ in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            self.fields[k].widget.attrs['col'] = '12'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'
        self.fields['nombre'].widget.attrs['col'] = '6'
        self.fields['timeout_seg'].widget.attrs['col'] = '6'
        self.fields['base_url'].widget.attrs['col'] = '12'
        self.fields['base_url'].widget.attrs['placeholder'] = 'https://api.miservicio.com'
        self.fields['credencial'].widget.attrs['col'] = '12'
        self.fields['credencial'].widget.attrs['class'] = 'form-control jselect'
        self.fields['headers_default'].widget = forms.Textarea(attrs={
            'class': 'form-control font-monospace', 'rows': 3, 'col': '12',
            'placeholder': '{"Accept": "application/json", "Content-Type": "application/json"}',
        })
        self.fields['descripcion'].widget = forms.Textarea(attrs={
            'class': 'form-control', 'rows': 2, 'col': '12',
        })

    def clean(self):
        cleaned = super().clean()
        credencial = cleaned.get('credencial')
        if credencial is not None and credencial.usuario_id != self.dueno_id and 'base_url' in self.changed_data:
            self.add_error('credencial', 'Para cambiar la Base URL elige una credencial de tu organización: '
                                         'esta no es tuya y no puede viajar a otra dirección.')
        return cleaned

    def clean_base_url(self):
        from core.red_segura import DestinoBloqueado, resolver_destino_seguro
        url = (self.cleaned_data.get('base_url') or '').strip()
        try:
            resolver_destino_seguro(url, permitir_sin_resolver=True)
        except DestinoBloqueado as ex:
            raise forms.ValidationError(f'Esta dirección no se puede usar: {ex}')
        return url


class ClienteForm(ModelFormBase):
    class Meta:
        model = Cliente
        fields = (
            'cedula', 'nombres', 'apellidos', 'email', 'telefono', 'ciudad',
            'edad', 'fecha_nacimiento', 'sexo', 'canal_origen',
            'contacto_origen', 'conversacion_origen', 'sesion_origen',
            'departamento_origen', 'notas',
        )

    def __init__(self, *args, **kwargs):
        ver = kwargs.pop('ver') if 'ver' in kwargs else False
        super().__init__(*args, **kwargs)
        for k, _ in self.fields.items():
            self.fields[k].widget.attrs['class'] = 'form-control'
            self.fields[k].widget.attrs['col'] = '6'
            if ver:
                self.fields[k].widget.attrs['readonly'] = 'readonly'
        self.fields['notas'].widget = forms.Textarea(attrs={
            'class': 'form-control', 'rows': 3, 'col': '12',
        })
        for fk in ('contacto_origen', 'conversacion_origen',
                   'sesion_origen', 'departamento_origen'):
            self.fields[fk].widget.attrs['class'] = 'form-control select2'
            self.fields[fk].required = False



