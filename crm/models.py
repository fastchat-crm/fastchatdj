import contextlib
import contextvars
import json
import logging
import os
from datetime import timedelta
from decimal import Decimal

import requests
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone

from core.crypto import EncryptedJSONField, EncryptedTextField, descifrado_fallido, huella_apikey as huella_clave
from core.constantes import PROMPT_TEMPLATES, PERSONALIDAD_PRESETS, PERSONALIDAD_PRESET_CHOICES
from core.custom_models import ModeloBase
from autenticacion.models import Usuario
from core.validadores import FileMaxSizeInMbValidator, validate_file_size_2mb
from whatsapp.models import ConversacionWhatsApp
from fastchatdj import settings
from agents_ai.vectorstore_manager import VectorStoreManager
from agents_ai.providers import MODELOS_DISPONIBLES

logger = logging.getLogger(__name__)

# Representa las industrias generales a las que puede pertenecer un negocio
class Industria(ModeloBase):
    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.nombre

    class Meta:
        verbose_name = 'Industria'
        verbose_name_plural = 'Industrias'


# Permite especificar con más detalle a qué se dedica una empresa dentro de una industria
class ActividadEconomica(ModeloBase):
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name = 'Actividad Económica'
        verbose_name_plural = 'Actividades Económicas'

    def __str__(self):
        return f"{self.nombre}"


# Etapas de venta configurables por industria (embudo personalizado)
class EtapaVenta(ModeloBase):
    nombre = models.CharField(max_length=100)
    orden = models.PositiveSmallIntegerField(default=0)
    industria = models.ForeignKey(Industria, on_delete=models.CASCADE, related_name='etapas')
    duracion_estimada = models.PositiveIntegerField(help_text="Duración estimada en días", default=1)
    descripcion = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ['orden']
        verbose_name = 'Etapa de venta'
        verbose_name_plural = 'Etapas de venta'

    def __str__(self):
        return f"{self.nombre} - {self.industria}"


# Perfil de IA para el usuario autenticado (asesor/cliente)
LETRAS_MARCA = (
    ('moderna', 'Moderna'),
    ('impacto', 'Impacto'),
    ('elegante', 'Elegante'),
    ('juvenil', 'Juvenil'),
    ('corporativa', 'Corporativa'),
    ('editorial', 'Editorial'),
    ('fuerte', 'Fuerte'),
    ('manuscrita', 'Manuscrita'),
)


class PerfilNegocioIA(ModeloBase):
    usuario = models.OneToOneField(Usuario, on_delete=models.CASCADE, related_name='perfil_ia')
    industria = models.ForeignKey(Industria, on_delete=models.SET_NULL, null=True, blank=True)
    actividad = models.ForeignKey(ActividadEconomica, on_delete=models.SET_NULL, null=True, blank=True)
    nombre_empresa = models.CharField(max_length=200, blank=True, null=True)
    descripcion_empresa = models.TextField(blank=True, null=True)
    sitio_web = models.URLField(blank=True, null=True)
    localidad = models.CharField(max_length=100, blank=True, null=True)
    publico_objetivo = models.TextField(blank=True, null=True)
    tema = models.JSONField(default=dict, blank=True, null=True, verbose_name='Tema de la organización')
    tipografia = models.CharField(max_length=20, choices=LETRAS_MARCA, blank=True, default='',
                                  verbose_name='Letra de la marca')

    class Meta:
        verbose_name = "Perfil de Negocio IA"
        verbose_name_plural = "Perfiles de Negocio IA"

    def __str__(self):
        return f"{self.usuario.get_full_name()} - {self.industria.nombre if self.industria else 'Sin industria'}"

    # MÉTODOS ÚTILES

    def tiene_datos_basicos(self):
        if self.get_agentes():
            return True
        else:
            return False
        # return all([self.nombre_empresa, self.descripcion_empresa, self.industria, self.actividad])

    def resumen_contexto_ia(self):
        productos = self.productos.all()
        servicios = self.servicios.all()
        lista_productos = ", ".join([f"{p.nombre} (${p.precio})" for p in productos]) or "N/A"
        lista_servicios = ", ".join([f"{s.nombre}" for s in servicios]) or "N/A"

        return f"""Empresa: {self.nombre_empresa or 'No definido'}
            Industria: {self.industria.nombre if self.industria else 'No definida'}
            Actividad económica: {self.actividad.nombre if self.actividad else 'No definida'}
            Ubicación: {self.localidad or 'No definida'}
            Descripción: {self.descripcion_empresa or 'No definida'}
            Público objetivo: {self.publico_objetivo or 'No definido'}
            Productos ofrecidos: {lista_productos}
            Servicios ofrecidos: {lista_servicios}
            """.strip()

    def total_productos(self):
        return self.productos.count()

    def total_servicios(self):
        return self.servicios.count()

    def get_productos(self):
        return self.productos.filter(status=True).order_by('-id')

    def get_servicios(self):
        return self.servicios.filter(status=True).order_by('-id')

    def get_respuestas(self):
        return self.respuestas_ia.filter(status=True).order_by('-id')

    def get_agentes(self):
        return self.agentesia_set.filter(status=True).order_by('nombre')

    def get_apis(self):
        return self.apikeyia_set.filter(status=True).order_by('-id')

class Marca(ModeloBase):
    """Una marca de un cliente (lote 1 de «varias marcas por cliente», estudio en
    `staging_diseno/propuestas/estudio_varias_marcas_2026-12-21.md`). El cliente sigue siendo `PerfilNegocioIA`
    (claves, topes, consumo, agentes); cada marca guarda su identidad y una es la marca por defecto. Las cuentas,
    productos, servicios, voz, borradores y piezas pueden apuntar a una marca; sin marca, usan la de por defecto. Toda
    la app pide la marca a `crm/marcas.py`."""
    perfil = models.ForeignKey(PerfilNegocioIA, on_delete=models.CASCADE, related_name='marcas', verbose_name='Cliente')
    nombre = models.CharField('Nombre', max_length=200)
    descripcion = models.TextField('A qué se dedica', blank=True, default='')
    publico_objetivo = models.TextField('Público objetivo', blank=True, default='')
    sitio_web = models.URLField('Sitio web', blank=True, default='')
    localidad = models.CharField('Localidad', max_length=100, blank=True, default='')
    industria = models.ForeignKey(Industria, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                  verbose_name='Industria')
    actividad = models.ForeignKey(ActividadEconomica, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                  verbose_name='Actividad económica')
    colores = models.JSONField('Colores', default=dict, blank=True,
                               help_text='Principal y secundario de la marca: {"primario": "#RRGGBB", "secundario": "#RRGGBB"}.')
    tipografia = models.CharField('Letra de la marca', max_length=20, choices=LETRAS_MARCA, blank=True, default='')
    logo = models.FileField('Logo', upload_to='marca/logos/', max_length=600, blank=True, null=True,
                            validators=[FileExtensionValidator(['png', 'jpg', 'jpeg', 'webp']),
                                        FileMaxSizeInMbValidator(10)])
    por_defecto = models.BooleanField('Marca por defecto', default=False)

    class Meta:
        verbose_name = 'Marca'
        verbose_name_plural = 'Marcas'
        ordering = ['-por_defecto', 'nombre', 'id']
        constraints = [
            models.UniqueConstraint(fields=['perfil'], condition=models.Q(por_defecto=True, status=True),
                                    name='marca_una_por_defecto'),
        ]

    def __str__(self):
        return self.nombre


REDES_REFERENCIA = (
    ('general', 'Cualquier red'),
    ('instagram', 'Instagram'),
    ('facebook', 'Facebook'),
    ('tiktok', 'TikTok'),
    ('linkedin', 'LinkedIn'),
    ('youtube', 'YouTube'),
)
ORIGENES_REFERENCIA = (
    ('pegada', 'Pegada por la persona'),
    ('historial', 'De una cuenta conectada'),
)


class PublicacionReferencia(ModeloBase):
    """Una publicación que le gusta a la marca para que la IA imite su estilo (lote A de aprendizaje de marca, estudio en
    `staging_diseno/propuestas/estudio_aprendizaje_marca_2026-12-22.md`). La pega la persona o la elige del historial de
    las cuentas de esa marca (`whatsapp.PublicacionImportada`). Hasta `crm/funciones_referencias.MAXIMO` por marca."""
    marca = models.ForeignKey(Marca, on_delete=models.CASCADE, related_name='referencias', verbose_name='Marca')
    red = models.CharField('Red', max_length=20, choices=REDES_REFERENCIA, default='general')
    texto = models.TextField('Texto de la publicación')
    nota = models.CharField('Por qué me gusta', max_length=200, blank=True, default='')
    origen = models.CharField('Origen', max_length=12, choices=ORIGENES_REFERENCIA, default='pegada')
    importada = models.ForeignKey('whatsapp.PublicacionImportada', on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name='+', verbose_name='Publicación del historial')
    orden = models.PositiveSmallIntegerField('Orden', default=0)

    class Meta:
        verbose_name = 'Publicación de referencia'
        verbose_name_plural = 'Publicaciones de referencia'
        ordering = ['orden', 'id']

    def __str__(self):
        return f'{self.marca_id} · {self.get_red_display()} · {self.texto[:40]}'


# Productos personalizados del perfil IA
class ProductoIA(ModeloBase):
    perfil = models.ForeignKey(PerfilNegocioIA, on_delete=models.CASCADE, related_name='productos')
    marca = models.ForeignKey(Marca, on_delete=models.SET_NULL, null=True, blank=True, related_name='productos',
                              verbose_name='Marca', help_text='Vacío: lo ven todas las marcas del cliente.')
    nombre = models.CharField(max_length=200)
    descripcion = models.TextField(blank=True, null=True)
    precio = models.DecimalField(max_digits=10, decimal_places=2)
    foto = models.FileField(upload_to='marca/productos/', max_length=600, blank=True, null=True, verbose_name='Foto',
                            validators=[FileExtensionValidator(['png', 'jpg', 'jpeg', 'webp']), validate_file_size_2mb])

    class Meta:
        verbose_name = "Producto IA"
        verbose_name_plural = "Productos IA"

    def __str__(self):
        return f"{self.nombre} - ${self.precio}"


# Servicios personalizados del perfil IA
class ServicioIA(ModeloBase):
    perfil = models.ForeignKey(PerfilNegocioIA, on_delete=models.CASCADE, related_name='servicios')
    marca = models.ForeignKey(Marca, on_delete=models.SET_NULL, null=True, blank=True, related_name='servicios',
                              verbose_name='Marca', help_text='Vacío: lo ven todas las marcas del cliente.')
    nombre = models.CharField(max_length=200)
    descripcion = models.TextField(blank=True, null=True)
    precio_referencial = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    foto = models.FileField(upload_to='marca/servicios/', max_length=600, blank=True, null=True, verbose_name='Foto',
                            validators=[FileExtensionValidator(['png', 'jpg', 'jpeg', 'webp']), validate_file_size_2mb])

    class Meta:
        verbose_name = "Servicio IA"
        verbose_name_plural = "Servicios IA"

    def __str__(self):
        return f"{self.nombre} - ${self.precio_referencial or 0}"


# Preguntas y respuestas predefinidas para que la IA sepa cómo responder ante ciertos temas o comportamientos definidos por el usuario
class RespuestaEntrenadaIA(ModeloBase):
    perfil = models.ForeignKey(PerfilNegocioIA, on_delete=models.CASCADE, related_name='respuestas_ia')
    pregunta_clave = models.CharField(max_length=255, help_text="Palabra o frase que activa esta respuesta")
    respuesta_configurada = models.TextField(help_text="Respuesta sugerida por el usuario")
    tono = models.CharField(max_length=100, choices=[
        ('formal', 'Formal'),
        ('informal', 'Informal'),
        ('empatico', 'Empático'),
        ('directo', 'Directo'),
        ('humilde', 'Humilde'),
        ('seguro', 'Seguro'),
    ], default='formal', help_text="Tono sugerido para esta respuesta")

    class Meta:
        verbose_name = 'Respuesta Entrenada IA'
        verbose_name_plural = 'Respuestas Entrenadas IA'

    def __str__(self):
        return f"{self.pregunta_clave} → {self.tono}"


class AgentesIA(ModeloBase):
    perfil = models.ForeignKey(PerfilNegocioIA, on_delete=models.CASCADE, blank=True, null=True, verbose_name='Perfil Negocio IA')
    apikey = models.ManyToManyField('ApiKeyIA', blank=True, verbose_name='Api Keys IA')
    nombre = models.CharField(max_length=255, verbose_name="Nombre de agente")
    # `descripcion` quedó deprecado al introducir `personalidad_preset`: la
    # personalidad cubre cómo escribe y el contexto_estatico cubre qué sabe.
    # Se conserva null/blank para no romper registros viejos; el agente lo
    # autocompleta a partir del nombre cuando hace falta (ver agente_consultor).
    descripcion = models.TextField(blank=True, null=True, verbose_name="Descripcion del agente (deprecado)")
    vectorstore_path = models.CharField(
        max_length=1000, blank=True, null=True, verbose_name="Ruta del vector store generado"
    )
    prompt_template = models.TextField(verbose_name="Promp Template", default=PROMPT_TEMPLATES.get('es') or '')
    anotar_listas = models.BooleanField(
        default=False, verbose_name="Anotar listas de productos/servicios en memoria",
        help_text="Si se activa, el agente guardará las listas de productos/servicios en la memoria"
    )
    faqs_en_prompt = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Cantidad de FAQs en prompt',
        help_text='Top N FAQs aprobadas (por prioridad) inyectadas literal en el prompt. '
                  'Las demás quedan disponibles vía RAG. Vacío = hereda del Centro de IA.'
    )
    vectorstore_enlaces_path = models.CharField(
        max_length=1000, blank=True, null=True, verbose_name="Ruta del vector store de Apis y Enlaces"
    )
    vectorstore_enlaces_expira = models.DateTimeField(blank=True, null=True, verbose_name="Fecha de expiración del vector store")
    # Texto completo extraído de archivos/textos — se inyecta directamente en el prompt
    # sin llamadas de embedding. Ideal para documentos pequeños (menús, FAQ, etc.)
    contexto_estatico = models.TextField(
        blank=True, null=True,
        verbose_name="Contexto estático (texto completo para inyección directa en prompt)"
    )

    # ── Configuración avanzada de comportamiento IA (override por agente) ────
    # Todos NULL por default: el agente hereda el valor del Centro de IA
    # (ConfiguracionIA del perfil, o la fila global de plataforma). Solo se
    # guarda valor propio cuando el usuario lo sobreescribe a mano.
    # Resolver siempre con crm.ia_config.parametros_efectivos(agente).
    cfg_faiss_k = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Fragmentos relevantes por respuesta',
        help_text='Cuántos pedacitos del entrenamiento (PDF/CSV/etc.) le pasamos al bot por cada pregunta. '
                  'Más = más contexto pero respuestas más lentas y caras. Rango: 3–10. '
                  'Vacío = hereda del Centro de IA.'
    )
    cfg_faiss_fetch_k = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Candidatos antes de elegir',
        help_text='Cuántos fragmentos consideramos antes de quedarnos con los mejores. '
                  'Mayor = selección de mejor calidad pero un poco más lenta. Rango: 10–40. '
                  'Vacío = hereda del Centro de IA.'
    )
    cfg_max_context_chars = models.PositiveIntegerField(
        blank=True, null=True, default=None, verbose_name='Máx caracteres de contexto del entrenamiento',
        help_text='Tope total de información del entrenamiento que cabe en una respuesta. '
                  'Si el bot da respuestas cortadas/incompletas, subilo. Rango: 2000–8000. '
                  'Vacío = hereda del Centro de IA.'
    )
    cfg_max_static_chars = models.PositiveIntegerField(
        blank=True, null=True, default=None, verbose_name='Máx caracteres del texto fijo (cuando complementa)',
        help_text='Cuando hay entrenamiento Y texto fijo (FAQ/menú), cuánto texto fijo se incluye. '
                  'Rango: 800–5000. Vacío = hereda del Centro de IA.'
    )
    cfg_history_turns = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Mensajes previos que recuerda',
        help_text='Cuántos turnos de conversación recuerda el bot (1 turno = 1 mensaje del cliente + 1 respuesta). '
                  'Subilo si el bot olvida pedidos en conversaciones largas. Rango: 3–20. '
                  'Vacío = hereda del Centro de IA.'
    )
    cfg_user_snippet = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Máx caracteres por mensaje del cliente recordado',
        help_text='Si el cliente escribe un mensaje muy largo, lo truncamos a esta cantidad para no gastar tokens. '
                  'Rango: 100–600. Vacío = hereda del Centro de IA.'
    )
    cfg_ai_snippet = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Máx caracteres por respuesta del bot recordada',
        help_text='Crítico cuando el bot envía menús/listas largas. Si está muy bajo, el bot olvida lo que ya mostró '
                  'y se contradice. Rango: 300–2000. Vacío = hereda del Centro de IA.'
    )
    cfg_max_output_tokens = models.PositiveIntegerField(
        blank=True, null=True, default=None, verbose_name='Máx longitud de la respuesta del bot',
        help_text='Límite de tokens (≈palabras) que el bot puede generar en una sola respuesta. '
                  'Si las respuestas se cortan a la mitad, subilo. Rango: 500–4000. '
                  'Vacío = hereda del Centro de IA.'
    )
    cfg_topic_anchor_chars = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Chars del tema inicial conservado',
        help_text='Cuando la conversación se hace larga, se conserva el primer mensaje sustantivo del cliente '
                  'como "ancla" para mantener el bot enfocado en el tema original. Rango: 100–400. '
                  'Vacío = hereda del Centro de IA.'
    )
    memoria_rag_activa = models.BooleanField(
        blank=True, null=True, default=None, verbose_name='Memoria de conversaciones previas (RAG)',
        help_text='El agente indexa cada pregunta→respuesta válida en un FAISS de memoria propio y '
                  'reutiliza en consultas futuras lo ya respondido a otros clientes. Aprende y mejora '
                  'entre conversaciones sin gastar tokens LLM (solo embeddings). '
                  'Vacío = hereda del Centro de IA.'
    )

    # ── Persona del bot (humanización) ─────────────────────────────────────
    # Preset que rellena de un click los 5 campos siguientes. Si el usuario
    # quiere control total elige 'personalizado' y los edita a mano.
    personalidad_preset = models.CharField(
        max_length=30, choices=PERSONALIDAD_PRESET_CHOICES, default='amable',
        verbose_name='Personalidad del bot',
        help_text='Elegí un preset y se autocompletan nombre, personalidad, tono, '
                  'estilo y creatividad. Para control total elegí "Personalizado".'
    )
    nombre_bot = models.CharField(
        max_length=80, default='Asistente', verbose_name='Nombre del bot',
        help_text='Nombre con el que se presenta el bot. Ej: "Cami", "Mateo", "Sofía".'
    )
    mensaje_bienvenida = models.TextField(
        blank=True, default='', verbose_name='Mensaje de bienvenida (estático, sin LLM)',
        help_text='Si se llena, este texto se envía LITERAL como primera respuesta cuando '
                  'el cliente saluda al inicio. NO consume tokens del LLM. Tiene prioridad '
                  'sobre el de la sesión. Dejá vacío para que el bot improvise un saludo '
                  'humanizado o use el de la sesión.'
    )
    personalidad = models.TextField(
        blank=True, default='', verbose_name='Personalidad',
        help_text='Rasgos humanos del bot. Ej: "Soy Cami, 28 años, extrovertida, uso emojis con mesura, '
                  'soy paciente con clientes nuevos".'
    )
    TONO_CHOICES = (
        ('cercano', 'Cercano'),
        ('formal', 'Formal'),
        ('amigable', 'Amigable'),
        ('vendedor', 'Vendedor'),
        ('profesional', 'Profesional'),
    )
    tono = models.CharField(
        max_length=20, choices=TONO_CHOICES, default='amigable', verbose_name='Tono',
        help_text='Registro general del bot al escribir.'
    )
    estilo_escritura = models.TextField(
        blank=True, default='', verbose_name='Estilo de escritura',
        help_text='Indicaciones de forma. Ej: "mensajes cortos, 2-3 líneas, admite muletillas (dale, mm), '
                  'no abrir signos de interrogación, emojis 0-2 por mensaje".'
    )
    temperature = models.DecimalField(
        max_digits=3, decimal_places=2, default=Decimal('0.60'),
        verbose_name='Temperatura (creatividad)',
        help_text='0.0 = literal/robótico, 1.0 = creativo/variado. 0.6 da variación natural sin inventar datos.'
    )
    humanizar_timing = models.BooleanField(
        default=True, verbose_name='Humanizar timing y burbujas',
        help_text='Si está activo, la respuesta se divide en varias burbujas con delays de lectura y escritura '
                  'proporcionales (típeo humano). Desactivalo para un envío único e instantáneo.'
    )
    # ── Parámetros finos de humanización (solo aplican si humanizar_timing=True) ──
    humaniz_chars_burbuja_ideal = models.PositiveSmallIntegerField(
        default=180, verbose_name='Chars ideales por burbuja',
        help_text='Tamaño objetivo de cada burbuja. Al superar este valor, el splitter intenta cerrar burbuja. '
                  'Rango recomendado: 120–240. Default: 180.'
    )
    humaniz_chars_burbuja_max = models.PositiveSmallIntegerField(
        default=320, verbose_name='Chars máximos por burbuja',
        help_text='Tope duro por burbuja. Si agregar una oración excede esto, se cierra burbuja obligado. '
                  'Rango recomendado: 240–500. Default: 320.'
    )
    humaniz_max_burbujas = models.PositiveSmallIntegerField(
        default=4, verbose_name='Máximo de burbujas',
        help_text='Cuántas burbujas como mucho puede mandar el bot por respuesta. '
                  'Rango recomendado: 2–6. Default: 4.'
    )
    humaniz_lectura_cps = models.PositiveSmallIntegerField(
        default=70, verbose_name='Chars/seg al leer',
        help_text='Velocidad de lectura simulada antes de responder. Más alto = pausa más corta antes de escribir. '
                  'Rango recomendado: 50–120. Default: 70.'
    )
    humaniz_escritura_cps = models.PositiveSmallIntegerField(
        default=25, verbose_name='Chars/seg al escribir',
        help_text='Velocidad de tipeo simulada. Más bajo = se siente más humano/lento. '
                  'Rango recomendado: 15–40. Default: 25.'
    )
    humaniz_lectura_max_seg = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal('2.50'),
        verbose_name='Máx segundos de lectura',
        help_text='Tope de pausa de "lectura" entre burbujas. Evita esperas eternas con textos largos. '
                  'Rango recomendado: 1.5–5.0. Default: 2.5.'
    )
    humaniz_escritura_min_seg = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal('0.60'),
        verbose_name='Mín segundos de escritura',
        help_text='Piso de "tipeo" por burbuja. Evita envíos instantáneos en burbujas muy cortas. '
                  'Rango recomendado: 0.3–1.5. Default: 0.6.'
    )
    humaniz_escritura_max_seg = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal('6.00'),
        verbose_name='Máx segundos de escritura',
        help_text='Tope de "tipeo" por burbuja para que ningún mensaje tarde eternidades. '
                  'Rango recomendado: 4–12. Default: 6.0.'
    )

    class Meta:
        verbose_name = 'Respuesta Entrenada IA'
        verbose_name_plural = 'Respuestas Entrenadas IA'

    def aplicar_preset_personalidad(self, forzar: bool = False) -> bool:
        """Si `personalidad_preset` no es 'personalizado', autocompleta los
        5 campos de persona desde `PERSONALIDAD_PRESETS`.

        - `forzar=False` (default): sólo rellena lo que esté vacío. Así un
          usuario que ya tipeó algo manualmente no pierde su trabajo.
        - `forzar=True`: pisa los 5 campos con los del preset (útil cuando
          el usuario cambia explícitamente de preset y quiere reset).

        Retorna True si modificó algo, False si no.
        """
        preset_key = self.personalidad_preset or 'personalizado'
        if preset_key == 'personalizado':
            return False
        preset = PERSONALIDAD_PRESETS.get(preset_key)
        if not preset:
            return False
        cambio = False
        mapeo = (
            ('nombre_bot', preset.get('nombre_bot')),
            ('personalidad', preset.get('personalidad')),
            ('tono', preset.get('tono')),
            ('estilo_escritura', preset.get('estilo_escritura')),
        )
        for campo, valor_preset in mapeo:
            if valor_preset is None:
                continue
            actual = getattr(self, campo, None)
            if forzar or not actual or (isinstance(actual, str) and not actual.strip()):
                setattr(self, campo, valor_preset)
                cambio = True
        # temperature es DecimalField — convertir desde string del preset
        temp_preset = preset.get('temperature')
        if temp_preset is not None:
            try:
                nuevo = Decimal(str(temp_preset))
                if forzar or self.temperature in (None, Decimal('0'), Decimal('0.00')):
                    if self.temperature != nuevo:
                        self.temperature = nuevo
                        cambio = True
            except Exception:
                pass
        return cambio

    def save(self, *args, **kwargs):
        # Detectar cambio de preset para forzar reset de los 5 campos.
        forzar_reset = False
        if self.pk:
            try:
                anterior = AgentesIA.objects.only('personalidad_preset').get(pk=self.pk)
                if anterior.personalidad_preset != self.personalidad_preset:
                    forzar_reset = True
            except AgentesIA.DoesNotExist:
                forzar_reset = True
        else:
            forzar_reset = True
        self.aplicar_preset_personalidad(forzar=forzar_reset)
        # `descripcion` quedó deprecado (UI lo sacó), pero el prompt aún la
        # referencia como `{descripcion_agente}`. Si quedó vacía, autorrelleno
        # desde el nombre para que el LLM tenga algo coherente que decir.
        if not (self.descripcion or '').strip():
            self.descripcion = f'Agente {self.nombre or ""} listo para atender clientes por WhatsApp.'.strip()
        super().save(*args, **kwargs)

    def requiere_tools(self) -> bool:
        """True si el agente necesita el loop tool-calling del consultor.

        Se activa cuando tiene `anotar_listas=True` (pedidos en memoria) o
        tiene al menos una HerramientaAgente activa configurada.
        """
        if self.anotar_listas:
            return True
        try:
            return self.herramientas.filter(activo=True, status=True).exists()
        except Exception:
            return False

    def obtener_detalles_agente(self):
        """
        Función para obtener los detalles existentes de un agente
        """
        detalles = self.detalleagentesai_set.filter(status=True).order_by('id')
        detalles_json = []

        logger.debug("Agente %s tiene %s detalles activos", self.id, detalles.count())

        for detalle in detalles:
            detalle_data = {
                'id': detalle.id,
                'tipo': detalle.tipo,
                'enlace': detalle.enlace or '',
                'tipo_dato_enlace': detalle.tipo_dato_enlace,
                'archivo_url': detalle.archivo.url if detalle.archivo else '',
                'descripcion': detalle.descripcion if detalle.descripcion else '',
                'requiere_token': detalle.requiere_token,
                'token_autorizacion': detalle.token_autorizacion or '',
                'usar_cache': detalle.usar_cache,
                'tiempo_cache_horas': detalle.tiempo_cache_horas
            }
            detalles_json.append(detalle_data)

        logger.debug("JSON generado con %s detalles", len(detalles_json))
        return json.dumps(detalles_json)

    def apikey_activa(self):
        """La API key con la que responde este agente. None si no tiene ninguna.

        Existe porque `apikey.filter(estado=True, status=True).first()` sobre un
        queryset **sin orden** devuelve lo que la base quiera: con dos keys
        activas, qué modelo le contesta al cliente dependía del orden de filas.
        No es teórico — EPUNEMI VENDEDOR y Vida Buena Asesor IA tienen consumo
        registrado con dos modelos distintos cada uno.

        El orden es: primero la marcada por defecto en el Centro de IA, después
        la más vieja. Determinista y con una intención detrás, en vez de azar.
        Salta las keys que superaron su tope del período y sigue con su respaldo
        (`crm/topes_ia.py`).
        """
        from crm.topes_ia import claves_para
        claves = claves_para(self)
        return claves[0] if claves else None

    def fetch_contexto_apis(self, forzar_refresco: bool = False) -> str:
        """
        Descarga todas las fuentes tipo=1 (enlaces API) y devuelve su
        contenido formateado como texto plano listo para inyectar al prompt.

        Sin embeddings, sin FAISS — solo HTTP + cache en memoria Django.
        Respeta `usar_cache` y `tiempo_cache_horas` de cada fuente.

        El texto incluye la "observación" de cada fuente como prefijo
        [FUENTE ... — CUÁNDO USAR: ...], para que el LLM sepa en qué
        momento le conviene mirar esa data.
        """
        from django.core.cache import cache

        detalles = self.detalleagentesai_set.filter(status=True, tipo=1, enlace__isnull=False)
        if not detalles.exists():
            return ''

        def _money_map_to_str(m):
            if not m:
                return ''
            try:
                items = sorted(m.items(), key=lambda kv: int(kv[0]))
            except Exception:
                items = list(m.items())
            return ', '.join(f'{k}: {v}' for k, v in items if v is not None and str(v).strip() != '')

        def _json_to_text(obj, nivel=0) -> str:
            indent = '  ' * nivel
            if isinstance(obj, list):
                return '\n\n'.join(f'{indent}[{i + 1}]\n{_json_to_text(it, nivel + 1)}'
                                   for i, it in enumerate(obj))
            if isinstance(obj, dict):
                out = []
                for k, v in obj.items():
                    if v is None or str(v).strip() == '':
                        continue
                    if isinstance(v, (dict, list)):
                        sub = _json_to_text(v, nivel + 1)
                        if sub.strip():
                            out.append(f'{indent}{k}:\n{sub}')
                    else:
                        out.append(f'{indent}{k}: {v}')
                return '\n'.join(out)
            return f'{indent}{obj}'

        bloques = []
        for d in detalles:
            cache_key = f'agente_api_{self.id}_detalle_{d.id}'
            texto = None
            if d.usar_cache and not forzar_refresco:
                texto = cache.get(cache_key)

            if texto is None:
                try:
                    headers = {'Accept': 'application/json, text/plain, */*'}
                    if d.requiere_token and d.token_autorizacion:
                        headers['Authorization'] = f'Bearer {d.token_autorizacion}'
                    from core.red_segura import peticion_segura
                    resp = peticion_segura('GET', d.enlace, headers=headers, timeout=30)
                    if resp.status_code != 200:
                        texto = f'[ERROR HTTP {resp.status_code} al consultar {d.enlace}]'
                    else:
                        tipo_dato = d.tipo_dato_enlace  # 1=TEXT, 2=HTML, 3=JSON, 4=EXCEL, 5=CSV
                        if tipo_dato == 2:
                            try:
                                from bs4 import BeautifulSoup
                                texto = BeautifulSoup(resp.text, 'html.parser').get_text(separator='\n', strip=True)
                            except Exception:
                                texto = resp.text
                        elif tipo_dato == 3:
                            try:
                                data = resp.json()
                            except Exception as je:
                                texto = f'[JSON inválido: {je}]\n{resp.text[:2000]}'
                                data = None
                            if data is not None:
                                if isinstance(data, dict) and data.get('listCatalogo'):
                                    lineas = []
                                    for c in data['listCatalogo']:
                                        precio = (c.get('precio') or {}).get('real') or ''
                                        carnada = (c.get('precio') or {}).get('carnada') or ''
                                        horas = (c.get('horas') or {}).get('total') or ''
                                        lineas.append(
                                            f"— {c.get('nombre') or '(sin nombre)'} "
                                            f"| Categoría: {(c.get('categoria') or {}).get('descripcion') or '—'} "
                                            f"| Unidad: {c.get('unidad_negocio') or '—'} "
                                            f"| Precio: ${precio or '—'}"
                                            + (f" (antes ${carnada})" if carnada and carnada != precio else '')
                                            + (f" | {horas}h" if horas else '')
                                            + (f" | Activo: {c.get('activo')}" if c.get('activo') is not None else '')
                                            + (f" | Fechas: {c.get('fechainicio') or '—'} a {c.get('fechafin') or '—'}"
                                               if c.get('fechainicio') or c.get('fechafin') else '')
                                            + (f"\n   Descripción: {(c.get('descripcion') or '')[:500]}"
                                               if c.get('descripcion') else '')
                                        )
                                    texto = f"Total: {len(data['listCatalogo'])} items.\n" + '\n'.join(lineas)
                                elif isinstance(data, dict) and data.get('data'):
                                    lineas = []
                                    for it in data['data']:
                                        costos = it.get('costos', {}) or {}
                                        lineas.append(
                                            f"— {it.get('nombre') or '(sin nombre)'} "
                                            f"| Periodo: {it.get('periodo') or '—'} "
                                            f"| Cupo: {it.get('tiene_cupo')} "
                                            f"| Fechas: {it.get('fechainicio') or '—'} a {it.get('fechafin') or '—'}"
                                            + (f"\n   Inscripción: {_money_map_to_str(costos.get('inscripcion')) or 'N/D'}"
                                               f"; Matrícula: {_money_map_to_str(costos.get('matricula')) or 'N/D'}")
                                            + (f"\n   Requisitos: {(it.get('requisitos') or '')[:300]}"
                                               if it.get('requisitos') else '')
                                        )
                                    texto = f"Total: {len(data['data'])} items.\n" + '\n'.join(lineas)
                                else:
                                    texto = _json_to_text(data)
                        else:
                            texto = resp.text

                    if d.usar_cache and d.tiempo_cache_horas:
                        cache.set(cache_key, texto, timeout=d.tiempo_cache_horas * 3600)
                    elif d.usar_cache:
                        cache.set(cache_key, texto, timeout=600)  # 10 min por default

                except requests.Timeout:
                    texto = f'[Timeout (30s) consultando {d.enlace}]'
                except Exception as e:
                    texto = f'[Error consultando {d.enlace}: {e}]'

            observacion = (d.descripcion or '').strip()
            tipo_nombre = d.get_tipo_dato_enlace_display() if hasattr(d, 'get_tipo_dato_enlace_display') else 'datos'
            encabezado = f'## FUENTE API: {tipo_nombre}'
            if observacion:
                encabezado += f'\n## CUÁNDO USARLA: {observacion}'
            bloques.append(f'{encabezado}\n{texto or "(sin contenido)"}\n## fin fuente ##')

        return '\n\n'.join(bloques)

    def build_enlaces_vectorstore(self):
        detalles = self.detalleagentesai_set.filter(status=True, tipo=1, enlace__isnull=False)
        if not detalles.exists():
            return
        tiempo_cache_horas = detalles.filter(usar_cache=True).order_by('-tiempo_cache_horas').first()
        tiempo_cache_horas = tiempo_cache_horas and tiempo_cache_horas.tiempo_cache_horas or 0
        base_dir = os.path.join(settings.MEDIA_ROOT, 'vectorstores')
        nombre_vs = f"agente_api_{self.id}"
        apikeys = self.apikey.all()
        if not apikeys.exists():
            return
        if self.vectorstore_enlaces_expira and self.vectorstore_enlaces_expira > timezone.now():
            return

        agente = self
        agente.vectorstore_enlaces_path = None

        def _money_map_to_str(m):
            if not m:
                return ""
            try:
                items = sorted(m.items(), key=lambda kv: int(kv[0]))
            except Exception:
                items = list(m.items())
            return ", ".join(f"{k}: {v}" for k, v in items if v is not None and str(v).strip() != "")

        def _json_to_text(obj, nivel=0) -> str:
            """Convierte recursivamente cualquier JSON en texto legible para FAISS."""
            indent = "  " * nivel
            if isinstance(obj, list):
                partes = []
                for i, item in enumerate(obj):
                    partes.append(f"{indent}[{i + 1}]\n{_json_to_text(item, nivel + 1)}")
                return "\n\n".join(partes)
            elif isinstance(obj, dict):
                lineas = []
                for k, v in obj.items():
                    if v is None or str(v).strip() == "":
                        continue
                    if isinstance(v, (dict, list)):
                        sub = _json_to_text(v, nivel + 1)
                        if sub.strip():
                            lineas.append(f"{indent}{k}:\n{sub}")
                    else:
                        lineas.append(f"{indent}{k}: {v}")
                return "\n".join(lineas)
            else:
                return f"{indent}{obj}"

        last_error = None
        for apikeyobj in apikeys:
            if not apikeyobj.descripcion:
                continue
            vs_manager = VectorStoreManager(
                storage_dir=base_dir,
                provider=apikeyobj.proveedor,  # int — el provider registry lo resuelve
                apikey=apikeyobj.descripcion,
                base_url=(getattr(apikeyobj, 'base_url', '') or None)
            )
            documentos = []
            for detalle in detalles:
                try:
                    headers = {}
                    if detalle.requiere_token and detalle.token_autorizacion:
                        headers['Authorization'] = f'Bearer {detalle.token_autorizacion}'

                    from core.red_segura import peticion_segura
                    resp = peticion_segura('GET', detalle.enlace, headers=headers, timeout=30)
                    if resp.status_code != 200:
                        logger.warning("[build_enlaces] %s → HTTP %s: %s", detalle.enlace, resp.status_code, resp.text[:200])
                        continue

                    descripcion_detalle = (detalle.descripcion or '').strip()
                    # Prefijo "cuándo usar" — lo ve el LLM en cada chunk recuperado
                    # Así el agente sabe en qué contexto disparar esta fuente.
                    def _prefix(tipo_registro: str) -> str:
                        if not descripcion_detalle:
                            return ''
                        return f"[FUENTE: {tipo_registro} — CUÁNDO USAR: {descripcion_detalle}]\n"

                    tipo_dato = detalle.tipo_dato_enlace  # 1=TEXT, 2=HTML, 3=JSON, 4=EXCEL, 5=CSV

                    # ── TEXT o HTML ──────────────────────────────────────────
                    if tipo_dato in (1, 2):
                        texto = resp.text
                        if tipo_dato == 2:
                            try:
                                from bs4 import BeautifulSoup
                                soup = BeautifulSoup(texto, 'html.parser')
                                texto = soup.get_text(separator='\n', strip=True)
                            except Exception:
                                pass
                        texto = _prefix('texto') + texto
                        docs = vs_manager.build_from_string(texto, metadata={"tipo": "texto", "detalle_id": detalle.id, "observacion": descripcion_detalle})
                        documentos.extend(docs)
                        continue

                    # ── JSON ─────────────────────────────────────────────────
                    data = resp.json()

                    # Estructura conocida: listCatalogo
                    if isinstance(data, dict) and data.get("listCatalogo"):
                        for c in data["listCatalogo"]:
                            page_content = (
                                f"{_prefix('catálogo de cursos')}"
                                f"Curso: {c.get('nombre') or ''}\n"
                                f"Categoría: {(c.get('categoria') or {}).get('descripcion') or ''}\n"
                                f"Unidad de negocio: {c.get('unidad_negocio') or ''}\n"
                                f"Descripción: {c.get('descripcion') or ''}\n"
                                f"Precio total (USD): {(c.get('precio') or {}).get('real') or ''}\n"
                                f"Fechas: {c.get('fechainicio') or ''} a {c.get('fechafin') or ''}\n"
                                f"Horas: {(c.get('horas') or {}).get('total') or ''}\n"
                                f"Activo: {c.get('activo')}\n"
                            )
                            metadata = {
                                "tipo": "listCatalogo", "detalle_id": detalle.id,
                                "id": c.get("id"), "slug": c.get("slug"),
                                "observacion": descripcion_detalle,
                            }
                            docs = vs_manager.build_from_string(page_content, metadata=metadata)
                            documentos.extend(docs)

                    # Estructura conocida: data (oferta por periodo)
                    elif isinstance(data, dict) and data.get("data"):
                        for item in data["data"]:
                            costos = item.get("costos", {}) or {}
                            page_content = (
                                f"{_prefix('oferta por periodo')}"
                                f"Curso: {item.get('nombre') or ''}\n"
                                f"Periodo: {item.get('periodo') or ''}\n"
                                f"Centro de costo: {item.get('centro_costo') or ''}\n"
                                f"Fechas: {item.get('fechainicio') or ''} a {item.get('fechafin') or ''}\n"
                                f"Cupos disponibles: {item.get('tiene_cupo')}\n"
                                f"Requisitos: {(item.get('requisitos') or '').strip()}\n"
                                f"Descripción: {(item.get('descripcion') or '').strip()}\n"
                                f"Costos - Inscripción: {_money_map_to_str(costos.get('inscripcion')) or 'N/D'}\n"
                                f"Costos - Matrícula: {_money_map_to_str(costos.get('matricula')) or 'N/D'}\n"
                                f"Contexto: {(item.get('contexto') or '').strip()}\n"
                            )
                            metadata = {
                                "tipo": "oferta_periodo", "detalle_id": detalle.id,
                                "id": item.get("id"), "nombre": item.get("nombre"),
                                "observacion": descripcion_detalle,
                            }
                            docs = vs_manager.build_from_string(page_content, metadata=metadata)
                            documentos.extend(docs)

                    # ── GENÉRICO: cualquier otra estructura JSON ──────────────
                    else:
                        texto = _json_to_text(data)
                        texto = _prefix('json') + texto
                        docs = vs_manager.build_from_string(texto, metadata={"tipo": "json_generico", "detalle_id": detalle.id, "observacion": descripcion_detalle})
                        documentos.extend(docs)

                except Exception as e:
                    logger.exception("[build_enlaces] Error procesando %s", detalle.enlace)
                    continue

            if documentos:
                try:
                    vs_path = vs_manager.build_and_save(documentos, nombre_vs)
                except Exception as emb_err:
                    # Error típico: embedding con API key inválida.
                    last_error = emb_err
                    from crm import errores_ia
                    from crm.topes_ia import registrar_error_de_clave
                    if errores_ia.clasificar(emb_err).clase == errores_ia.CREDENCIAL:
                        # Credencial rechazada: el clasificador único desactiva la key y avisa al administrador.
                        registrar_error_de_clave(apikeyobj, emb_err, origen='entrenamiento')
                        logger.warning("[build_enlaces] API Key #%s marcada inactiva por embedding inválido", apikeyobj.id)
                        continue  # intentar con la siguiente apikey
                    # Otro error inesperado — propagar
                    raise
                agente.vectorstore_enlaces_path = os.path.relpath(vs_path, settings.MEDIA_ROOT)
                agente.vectorstore_enlaces_expira = timezone.now() + timedelta(
                    hours=tiempo_cache_horas if tiempo_cache_horas else 0,
                    minutes=0 if tiempo_cache_horas else 10,
                )
                agente.save()
                AgentesIA.objects.bulk_update([agente], ['vectorstore_enlaces_path', 'vectorstore_enlaces_expira'])
                return  # éxito — salir
            # Si no hay documentos y no hay apikeys más, no hay nada que indexar
        # Ninguna apikey funcionó (o ningún doc se pudo crear)
        if last_error is not None:
            raise last_error

    def __str__(self):
        return f"{self.nombre}"


TIPO_DETALLE_AGENTE_AI = (
    (1, 'ENLACE'),
    (2, 'ARCHIVO'),
    (3, 'TEXTO'),
)

TIPO_DATO_ENLACE = (
    (1, 'TEXT'),
    (2, 'HTML'),
    (3, 'JSON'),
    (4, 'EXCEL'),
    (5, 'CSV'),
)

def _registrar_error_entrenamiento(agente_id, mensaje):
    """Guarda el error de entrenamiento donde la UI pueda mostrarlo (cache 1h).

    Reemplaza a los viejos `print()` silenciosos — el inspector RAG y el
    reproceso leen esta clave para avisarle al usuario qué fuente falló.
    """
    import logging
    logging.getLogger(__name__).warning("Entrenamiento agente %s: %s", agente_id, mensaje)
    try:
        from django.core.cache import cache
        clave = f'entrenamiento_errores_{agente_id}'
        errores = cache.get(clave) or []
        errores.append(str(mensaje)[:300])
        cache.set(clave, errores[-10:], 3600)
    except Exception:
        pass


class DetalleAgentesAI(ModeloBase):
    agente = models.ForeignKey(AgentesIA, on_delete=models.CASCADE, blank=True, null=True, verbose_name='Agente')
    tipo = models.PositiveSmallIntegerField(choices=TIPO_DETALLE_AGENTE_AI, default=1, verbose_name='Tipo de detalle')
    enlace = models.URLField(blank=True, null=True, verbose_name='Enlace')
    tipo_dato_enlace = models.PositiveSmallIntegerField(choices=TIPO_DATO_ENLACE, default=1, verbose_name='Tipo de dato retorna')
    archivo = models.FileField(
        upload_to='detalles_agentes/', blank=True, null=True, verbose_name='Archivo adjunto',
        validators=[FileExtensionValidator([
            'pdf', 'csv', 'json', 'xlsx', 'txt', 'md',
            'doc', 'docx', 'ppt', 'pptx', 'odt', 'odp', 'ods', 'rtf', 'epub', 'html', 'htm',
            'png', 'jpg', 'jpeg', 'tif', 'tiff', 'bmp', 'webp',
        ]), FileMaxSizeInMbValidator(10)]
    )
    descripcion = models.TextField(blank=True, null=True, verbose_name='Descripción del detalle')

    # Campos específicos para tipo ENLACE
    requiere_token = models.BooleanField(default=False, verbose_name='Requiere token de autorización')
    token_autorizacion = models.CharField(max_length=500, blank=True, null=True, verbose_name='Token de autorización')
    usar_cache = models.BooleanField(default=False, verbose_name='Usar caché para consultas')
    tiempo_cache_horas = models.PositiveIntegerField(default=1, verbose_name='Tiempo de caché en horas')

    class Meta:
        verbose_name = 'Respuesta Entrenada IA'
        verbose_name_plural = 'Respuestas Entrenadas IA'

    def save(self, *args, reconstruir=True, **kwargs):
        """`reconstruir=False` guarda sin rehacer el conocimiento del agente: quien guarda varios detalles
        seguidos (guardar_detalles_agente) reconstruye UNA vez al final con `reconstruir_conocimiento`."""
        super().save(*args, **kwargs)
        if not reconstruir or self.tipo not in (2, 3):
            return  # ENLACE → no afecta vectorstore de archivos
        if self.agente:
            DetalleAgentesAI.reconstruir_conocimiento(self.agente)

    @staticmethod
    def reconstruir_conocimiento(agente, hubo_bajas=False):
        """Reconstruye UNA vez el conocimiento del agente desde sus detalles activos de archivo (2) y texto (3).

        Hasta 40 000 caracteres queda solo el contexto estático; si es más, se arma además FAISS con la primera
        key que logre embeber (si una falla o su proveedor no tiene embeddings, se prueba la siguiente). Los
        detalles desactivados no entran. Lo usan este save(), guardar_detalles_agente y la acción procesaragente.

        `hubo_bajas=True` (se desactivaron detalles de archivo o texto): si ya no queda texto se vacían el
        contexto estático y el índice, y si FAISS no se pudo rehacer se deja de usar el índice anterior para no
        servir un documento eliminado. Sin bajas y sin texto no se toca nada, como antes.

        Devuelve {'modo': 'vacio' | 'estatico' | 'faiss', 'chars': int, 'faiss_ok': bool}.
        """
        resultado = {'modo': 'vacio', 'chars': 0, 'faiss_ok': False}

        # ── Recopilar todo el texto de los detalles activos ──────────────
        # Extraer texto raw de archivos (tipo 2) y textos directos (tipo 3)
        textos_raw = []
        detalles_archivo = agente.detalleagentesai_set.filter(
            status=True, tipo=2, archivo__isnull=False
        )
        detalles_texto = agente.detalleagentesai_set.filter(
            status=True, tipo=3
        ).exclude(descripcion__isnull=True).exclude(descripcion='')

        for detalle in detalles_archivo:
            try:
                from agents_ai.vectorstore_manager import VectorStoreManager as _VM
                raw_docs = _VM._extract_raw_text(detalle.archivo.path)
                if raw_docs:
                    textos_raw.append(raw_docs)
                else:
                    _registrar_error_entrenamiento(
                        agente.id,
                        f"'{os.path.basename(detalle.archivo.name)}' sin texto legible — "
                        f"¿PDF escaneado sin OCR o formato sin soporte (Tika apagado)?"
                    )
            except Exception as e:
                _registrar_error_entrenamiento(
                    agente.id, f"Error extrayendo texto de '{os.path.basename(detalle.archivo.name)}': {e}"
                )

        for detalle in detalles_texto:
            if detalle.descripcion:
                textos_raw.append(detalle.descripcion.strip())

        if not textos_raw:
            if hubo_bajas:
                agente.contexto_estatico = None
                agente.vectorstore_path = None
                agente.save()
            return resultado

        texto_completo = "\n\n".join(textos_raw)
        resultado['chars'] = len(texto_completo)

        # ── Decisión: contexto estático vs FAISS ─────────────────────────
        # Si el texto cabe en un prompt (≤ 40 000 chars), lo inyectamos
        # directamente → cero llamadas de embedding por mensaje.
        # Para documentos grandes usamos FAISS como antes.
        _UMBRAL_ESTATICO = 40_000

        agente.contexto_estatico = texto_completo[:_UMBRAL_ESTATICO]

        if len(texto_completo) <= _UMBRAL_ESTATICO:
            # Documento pequeño → solo contexto estático, limpiar FAISS
            agente.vectorstore_path = None
            agente.save()
            resultado['modo'] = 'estatico'
            return resultado

        # Documento grande → construir FAISS (y también guardar contexto estático
        # con los primeros 40k chars como respaldo)
        resultado['modo'] = 'faiss'
        vs_path = DetalleAgentesAI.construir_indice(agente, detalles_archivo, detalles_texto)
        if vs_path:
            agente.vectorstore_path = os.path.relpath(vs_path, settings.MEDIA_ROOT)
            resultado['faiss_ok'] = True
        elif hubo_bajas:
            agente.vectorstore_path = None
        agente.save()
        return resultado

    @staticmethod
    def construir_indice(agente, detalles_archivo, detalles_texto, extras=None):
        """Arma y publica (cambio atómico) el FAISS del agente con la primera key que logre embeber.

        `extras`: documentos ya armados que se agregan tal cual (el script de reconstrucción conserva así las
        correcciones humanas). Devuelve la ruta absoluta del índice o None si ninguna key pudo. No guarda el agente.
        """
        base_dir = os.path.join(settings.MEDIA_ROOT, 'vectorstores')
        nombre_vs = f"agente_{agente.id}"
        documentos = None  # se extraen y fragmentan UNA vez; si una key falla solo se repite el embedding
        for posicion, apikeyobj in enumerate(_claves_para_embeddings(agente)):
            if posicion:
                logger.warning("Índice del agente %s: se usa la key de respaldo #%s (mismo proveedor %s) para los "
                               "embeddings.", agente.id, apikeyobj.id, apikeyobj.proveedor)
            try:
                vs_manager = VectorStoreManager(
                    storage_dir=base_dir,
                    provider=apikeyobj.proveedor,  # int — el provider registry lo resuelve
                    apikey=apikeyobj.descripcion,
                    base_url=(getattr(apikeyobj, 'base_url', '') or None)
                )
            except Exception as e:
                _registrar_error_entrenamiento(agente.id, f"La key #{apikeyobj.id} no da embeddings: {e}")
                continue
            if documentos is None:
                try:
                    documentos = []
                    for detalle in detalles_archivo:
                        docs = vs_manager.load_and_split(
                            detalle.archivo.path,
                            metadata={"detalle_id": detalle.id}
                        )
                        documentos.extend(docs)
                    for detalle in detalles_texto:
                        if detalle.descripcion:
                            docs = vs_manager.build_from_string(
                                detalle.descripcion,
                                metadata={"detalle_id": detalle.id}
                            )
                            documentos.extend(docs)
                except Exception as e:
                    # Error de extracción o fragmentación: otra key no lo arregla.
                    _registrar_error_entrenamiento(agente.id, f"Error preparando los fragmentos del índice FAISS: {e}")
                    return None
                if not documentos:
                    return None
                documentos.extend(extras or [])
            try:
                vs_path = vs_manager.build_and_save(documentos, nombre_vs, manifiesto={'apikey_id': apikeyobj.id})
                try:
                    from agents_ai.consultor.retrieval import invalidate_vectorstore_cache
                    invalidate_vectorstore_cache(vs_path)
                except Exception:
                    pass
                return vs_path
            except Exception as e:
                _registrar_error_entrenamiento(
                    agente.id, f"Error construyendo el índice FAISS con la key #{apikeyobj.id}: {e}"
                )
        return None


# Los mismos proveedores con los que AgenteConsultor embebe la consulta
# (`AgenteConsultor._PROVEEDORES_CON_EMBEDDINGS`).
_PROVEEDORES_EMBEDDINGS_CONSULTOR = (2, 3, 8)


def _claves_para_embeddings(agente):
    """Keys para armar el índice, con los mismos embeddings con que consultará AgenteConsultor.

    La principal es la que usaría el consultor: la key activa del agente si su proveedor tiene embeddings, o si no
    la primera key activa del agente con embeddings (mismo orden que `AgenteConsultor._get_embeddings`). Los
    respaldos son solo keys activas del MISMO proveedor (mismo modelo de embeddings y misma dimensión): un índice
    armado con otro proveedor no se podría consultar. El proveedor y la key quedan en el manifiesto del índice.
    """
    try:
        activa = agente.apikey_activa()
    except Exception:
        activa = None
    activas = list(
        agente.apikey.filter(estado=True, status=True, proveedor__in=_PROVEEDORES_EMBEDDINGS_CONSULTOR)
        .exclude(descripcion='').exclude(descripcion__isnull=True).order_by('-es_default', 'id')
    )
    if activa is not None and activa.descripcion and activa.proveedor in _PROVEEDORES_EMBEDDINGS_CONSULTOR:
        principal = activa
    elif activas:
        principal = activas[0]
    else:
        return []
    return [principal] + [c for c in activas if c.id != principal.id and c.proveedor == principal.proveedor]


# Proveedores que hoy exponen un modelo de embeddings utilizable para vectorizar.
# Se usa para validar que la key marcada como `usar_para_embeddings` sirva.
PROVEEDORES_CON_EMBEDDINGS = (2, 3)

PROVEEDOR_CHOICES = (
    (2, 'GEMINI'),
    (3, 'OPEN IA'),
    (4, 'CLAUDE'),
    (5, 'OLLAMA'),
    (6, 'DEEPSEEK'),
    (7, 'HUAWEI MAAS'),
    (8, 'OLLAMA LOCAL'),
    (9, 'MINIMAX'),
    (10, 'MAGNIFIC'),
)

class ApiKeyIAQuerySet(models.QuerySet):
    """`descripcion_huella` sigue a `descripcion` también en `update`, `bulk_update` y `bulk_create`, que no pasan por
    `ApiKeyIA.save()`. Un `update(descripcion=F(...))` u otra expresión sin `descripcion_huella` no se admite: la huella
    necesita el texto (`bulk_update` pasa las dos). Una clave que sigue cifrada (no se descifró) no cambia la huella."""

    def update(self, **kwargs):
        if 'descripcion' in kwargs and 'descripcion_huella' not in kwargs:
            texto = kwargs['descripcion']
            if texto is not None and not isinstance(texto, str):
                raise TypeError('ApiKeyIA.descripcion solo se actualiza con un texto: la huella se calcula con él.')
            if not descifrado_fallido(texto):
                kwargs['descripcion_huella'] = huella_clave(texto)
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        objs, fields = list(objs), list(fields)
        if 'descripcion' in fields:
            for obj in objs:
                if not descifrado_fallido(obj.descripcion):
                    obj.descripcion_huella = huella_clave(obj.descripcion)
            if 'descripcion_huella' not in fields:
                fields.append('descripcion_huella')
        return super().bulk_update(objs, fields, batch_size=batch_size)

    def bulk_create(self, objs, *args, **kwargs):
        objs = list(objs)
        for obj in objs:
            if not descifrado_fallido(obj.descripcion):
                obj.descripcion_huella = huella_clave(obj.descripcion)
        return super().bulk_create(objs, *args, **kwargs)


def claves_sin_descifrar():
    """Chequeo de solo lectura de las `ApiKeyIA`, sin mostrar valores: {'filas', 'no_se_descifran' (token de otra
    SECRET_KEY o valor dañado), 'en_claro' (falta cifrar), 'huella_distinta' (huella que no corresponde)}."""
    from django.db import connection
    from core.crypto import _es_token_valido, _looks_fernet, decrypt_text
    qn = connection.ops.quote_name
    cuenta = {'filas': 0, 'no_se_descifran': 0, 'en_claro': 0, 'huella_distinta': 0}
    with connection.cursor() as cursor:
        cursor.execute(f'SELECT {qn("descripcion")}, {qn("contrasena")}, {qn("descripcion_huella")} '
                       f'FROM {qn(ApiKeyIA._meta.db_table)}')
        for descripcion, contrasena, huella in cursor.fetchall():
            cuenta['filas'] += 1
            valores = [v for v in (descripcion, contrasena) if v not in (None, '')]
            if any(_looks_fernet(v) and not _es_token_valido(v) for v in valores):
                cuenta['no_se_descifran'] += 1
            elif any(not _looks_fernet(v) for v in valores):
                cuenta['en_claro'] += 1
            if not (descripcion and _looks_fernet(descripcion) and not _es_token_valido(descripcion)):
                if (huella or '') != huella_clave(decrypt_text(descripcion) if descripcion else ''):
                    cuenta['huella_distinta'] += 1
    return cuenta


class ApiKeyIA(ModeloBase):
    perfil = models.ForeignKey(PerfilNegocioIA, on_delete=models.CASCADE, blank=True, null=True, verbose_name='Perfil Negocio IA')
    descripcion = EncryptedTextField(max_length=255, verbose_name="Api Key")
    descripcion_huella = models.CharField(max_length=64, blank=True, default='', db_index=True, editable=False,
                                          verbose_name='Huella de la Api Key')
    proveedor = models.IntegerField(choices=PROVEEDOR_CHOICES, default=1, verbose_name='Proveedor')
    modelo = models.CharField(
        max_length=100, blank=True, default='', choices=MODELOS_DISPONIBLES,
        verbose_name='Modelo LLM',
        help_text='Modelo concreto a usar con esta API Key. Debe ser compatible con el proveedor '
                  '(Gemini con keys Gemini, GPT con OpenAI, Claude con Anthropic). Vacío = usa el default del provider.'
    )
    base_url = models.CharField(
        max_length=300, blank=True, default='', verbose_name='Base URL',
        help_text='Endpoint del proveedor para servicios auto-hospedados u OpenAI-compatibles '
                  '(Ollama: http://host:11434, Huawei MaaS: URL del despliegue). '
                  'Vacío = URL por defecto del proveedor.'
    )
    usuario = models.CharField(max_length=100, blank=True, null=True, verbose_name='Usuario')
    contrasena = EncryptedTextField(max_length=100, blank=True, null=True, verbose_name='Contraseña')
    msgerror = models.TextField(blank=True, null=True, verbose_name='Mensaje de error', editable=False)
    estado = models.BooleanField(default=True, verbose_name='Estado')
    alias = models.CharField(max_length=100, blank=True, null=True, verbose_name='Alias')
    webservice_token = models.CharField(
        max_length=64, blank=True, null=True, unique=True,
        verbose_name='Token WebService',
        help_text='Token para autenticar llamadas al endpoint /api/ia/consultar/. Se genera automaticamente.',
    )
    es_default = models.BooleanField(
        default=False, verbose_name='Key por defecto del proveedor',
        help_text='Los agentes que no tengan una key propia asignada usarán esta. '
                  'Solo puede haber una por proveedor dentro del mismo perfil.'
    )
    usar_para_embeddings = models.BooleanField(
        default=False, verbose_name='Usar esta key para vectorizar',
        help_text='Esta es la key con la que se generan los embeddings al indexar el conocimiento '
                  'de los agentes. Solo puede haber una por perfil. Si no marcás ninguna, se usa la '
                  'key por defecto de un proveedor con embeddings.'
    )
    es_global = models.BooleanField(
        default=False, verbose_name='Key global de la plataforma',
        help_text='Key de la plataforma, disponible para los perfiles que no tengan una key propia. '
                  'Solo la configura un superusuario y no se asocia a ningún perfil.'
    )
    PERIODO_TOPE_CHOICES = (('dia', 'Día'), ('mes', 'Mes'))
    MAX_SALTOS_RESPALDO = 3
    tope_tokens = models.PositiveBigIntegerField(
        null=True, blank=True, verbose_name='Tope de tokens',
        help_text='Máximo de tokens que esta key puede gastar en el período. Vacío o 0 = sin tope. '
                  'Al superarlo, el sistema pasa a su key de respaldo.'
    )
    tope_periodo = models.CharField(
        max_length=5, choices=PERIODO_TOPE_CHOICES, default='mes', verbose_name='Período del tope',
    )
    clave_respaldo = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='respaldo_de',
        verbose_name='Key de respaldo',
        help_text='Key que responde cuando esta llega a su tope o falla. Debe ser de la misma organización '
                  'o una key global, sin ciclos.'
    )

    objects = ApiKeyIAQuerySet.as_manager()

    class Meta:
        verbose_name = 'Api Keys IA'
        verbose_name_plural = 'Apis Keys IA'

    def __str__(self):
        prov = self.get_proveedor_display()
        return f"{prov} · {self.modelo}" if self.modelo else prov

    def clean(self):
        """Invariantes de la key.

        Los errores van a `NON_FIELD_ERRORS`, no a la clave del campo: ninguno de
        los tres (`perfil`, `es_global`, `usar_para_embeddings`) está en
        `ApiKeyIAForm`, y Django revienta con
        `ValueError: 'ApiKeyIAForm' has no field named 'perfil'` al intentar
        adjuntar un error a un campo que el form no expone. Con `__all__` el
        mensaje se muestra igual y cualquier formulario puede renderizarlo.
        """
        from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
        errores = []

        if self.usar_para_embeddings and self.proveedor not in PROVEEDORES_CON_EMBEDDINGS:
            errores.append(
                f'El proveedor {self.get_proveedor_display()} no ofrece un modelo de embeddings. '
                f'Elegí una key de Gemini u OpenAI para vectorizar.'
            )

        if self.es_global and self.perfil_id:
            errores.append('Una key global no puede estar asociada a un perfil de negocio.')

        problema = self.problema_respaldo()
        if problema:
            errores.append(problema)

        if errores:
            raise ValidationError({NON_FIELD_ERRORS: errores})

    @property
    def etiqueta_capacidad(self):
        """'Solo imágenes' (y 'permite editar') según el modelo de la key; '' si responde chats."""
        from agents_ai.providers.capacidades import etiqueta_capacidad
        return etiqueta_capacidad(self.modelo)

    def problema_respaldo(self):
        """Texto del problema de la key de respaldo elegida, o '' si es válida.

        Sin ciclos (A respalda a B y B a A), a lo sumo `MAX_SALTOS_RESPALDO` saltos y de la misma
        organización o global.
        """
        respaldo = self.clave_respaldo
        if respaldo is None:
            return ''
        if self.pk and respaldo.pk == self.pk:
            return 'Una key no puede ser su propio respaldo.'
        if not respaldo.status or not respaldo.estado:
            return 'La key de respaldo debe estar activa.'
        if not (respaldo.es_global or (self.perfil_id and respaldo.perfil_id == self.perfil_id)):
            return 'La key de respaldo debe ser de la misma organización o una key global.'
        from agents_ai.providers.capacidades import tipo_de_modelo
        if tipo_de_modelo(self.modelo) != tipo_de_modelo(respaldo.modelo):
            return ('La key de respaldo debe servir para lo mismo: una key de imágenes con otra de imágenes, una de '
                    'video con otra de video y una de texto con otra de texto.')
        saltos, actual, vistos = 1, respaldo, {self.pk} if self.pk else set()
        while actual is not None:
            if actual.pk in vistos:
                return 'El respaldo forma un ciclo: una key volvería a ser su propio respaldo.'
            vistos.add(actual.pk)
            actual = actual.clave_respaldo
            if actual is not None:
                saltos += 1
            if saltos > self.MAX_SALTOS_RESPALDO:
                return f'La cadena puede tener como máximo {self.MAX_SALTOS_RESPALDO} respaldos seguidos.'
        return ''

    def problema_como_respaldo(self, modelo):
        """Texto del problema si esta key no puede pasar a `modelo` porque es respaldo de otra key activa que sirve
        para otra cosa (texto, imágenes o video), o '' si puede. Lo usan el formulario de claves y el script de registro."""
        if not self.pk:
            return ''
        from agents_ai.providers.capacidades import tipo_de_modelo
        tipo = tipo_de_modelo(modelo)
        imagen = tipo == 'imagenes'
        respaldadas = (type(self).objects.filter(clave_respaldo_id=self.pk, status=True).exclude(pk=self.pk)
                       .values_list('modelo', flat=True))
        if not any(tipo_de_modelo(otro) != tipo for otro in respaldadas):
            return ''
        if tipo == 'video':
            return ('Esta key es respaldo de otra que no es de video y una key de video no responde chats. Quítala como '
                    'respaldo antes de cambiarla a un modelo de video.')
        if imagen:
            return ('Esta key es respaldo de otra de texto y una key de imágenes no responde chats. Quítala como '
                    'respaldo antes de cambiarla a un modelo de imágenes.')
        return ('Esta key es respaldo de otra de imágenes o de video. Quítala como respaldo antes de cambiarla a un '
                'modelo de texto.')

    def save(self, *args, **kwargs):
        if not self.webservice_token:
            import secrets
            self.webservice_token = secrets.token_urlsafe(48)
        if self.es_default and self.etiqueta_capacidad:
            self.es_default = False  # una key de imágenes no responde chats: nunca es la predeterminada
        if not descifrado_fallido(self.descripcion):  # con otra SECRET_KEY la huella saldría del token: se conserva
            self.descripcion_huella = huella_clave(self.descripcion)
            campos = kwargs.get('update_fields')
            if campos is not None and 'descripcion' in campos:
                kwargs['update_fields'] = [*campos, 'descripcion_huella']
        super().save(*args, **kwargs)
        # Los flags son excluyentes dentro de su ámbito: al marcar esta key se
        # desmarcan las demás en vez de rechazar el guardado. Va después del
        # super().save() para que un alta nueva ya tenga pk y no se excluya mal.
        self._desmarcar_otras()

    def _desmarcar_otras(self):
        hermanas = ApiKeyIA.objects.filter(perfil_id=self.perfil_id).exclude(pk=self.pk)
        if self.es_default:
            hermanas.filter(proveedor=self.proveedor, es_default=True).update(es_default=False)
        if self.usar_para_embeddings:
            hermanas.filter(usar_para_embeddings=True).update(usar_para_embeddings=False)

    def regenerar_webservice_token(self):
        import secrets
        self.webservice_token = secrets.token_urlsafe(48)
        self.save(update_fields=['webservice_token'])


class PrecioModeloIA(ModeloBase):
    """Precio por modelo de IA (USD por millón de tokens), editable por el administrador.

    `crm/costos_ia.py` lo usa cuando existe y, si no, cae a su tabla fija."""
    modelo = models.CharField(max_length=100, verbose_name='Modelo')
    precio_entrada = models.DecimalField(
        max_digits=10, decimal_places=4, default=0, verbose_name='Precio de entrada (USD por millón)')
    precio_salida = models.DecimalField(
        max_digits=10, decimal_places=4, default=0, verbose_name='Precio de salida (USD por millón)')
    suscripcion = models.BooleanField(
        default=False, verbose_name='Bajo suscripción fija',
        help_text='El costo por token es 0: se paga una tarifa fija mensual.')
    notas = models.CharField(max_length=255, blank=True, default='', verbose_name='Notas')

    class Meta:
        verbose_name = 'Precio de modelo IA'
        verbose_name_plural = 'Precios de modelos IA'
        constraints = [
            models.UniqueConstraint(fields=['modelo'], condition=models.Q(status=True), name='precio_modelo_ia_unico'),
            models.CheckConstraint(
                check=models.Q(precio_entrada__gte=0) & models.Q(precio_salida__gte=0),
                name='precio_modelo_ia_no_negativo'),
        ]

    def __str__(self):
        return self.modelo


class TopeConsumoIA(ModeloBase):
    """Tope de tokens por cliente (dueño del perfil) o por agente, por día o por mes."""
    PERIODO_CHOICES = (('dia', 'Día'), ('mes', 'Mes'))
    perfil = models.ForeignKey(
        'PerfilNegocioIA', on_delete=models.CASCADE, null=True, blank=True, related_name='topes_consumo',
        verbose_name='Cliente')
    agente = models.ForeignKey(
        'AgentesIA', on_delete=models.CASCADE, null=True, blank=True, related_name='topes_consumo',
        verbose_name='Agente')
    tope_tokens = models.PositiveBigIntegerField(verbose_name='Tope de tokens')
    periodo = models.CharField(max_length=5, choices=PERIODO_CHOICES, default='mes', verbose_name='Período')
    activo = models.BooleanField(default=True, verbose_name='Activo')

    class Meta:
        verbose_name = 'Tope de consumo IA'
        verbose_name_plural = 'Topes de consumo IA'
        constraints = [
            models.CheckConstraint(
                check=(models.Q(perfil__isnull=False) & models.Q(agente__isnull=True))
                | (models.Q(perfil__isnull=True) & models.Q(agente__isnull=False)),
                name='tope_ia_un_ambito'),
            models.UniqueConstraint(
                fields=['perfil', 'periodo'], condition=models.Q(perfil__isnull=False, status=True),
                name='tope_ia_unico_perfil'),
            models.UniqueConstraint(
                fields=['agente', 'periodo'], condition=models.Q(agente__isnull=False, status=True),
                name='tope_ia_unico_agente'),
        ]

    def __str__(self):
        return f'{self.agente or self.perfil}: {self.tope_tokens} tokens por {self.get_periodo_display().lower()}'


# Valores base de los parámetros de comportamiento IA. Son la última red de la
# cascada agente → perfil → plataforma y coinciden con las constantes históricas
# de agents_ai/agente_consultor.py.
PARAMETROS_IA_DEFAULT = {
    'faqs_en_prompt': 5,
    'cfg_faiss_k': 5,
    'cfg_faiss_fetch_k': 20,
    'cfg_max_context_chars': 4000,
    'cfg_max_static_chars': 1200,
    'cfg_history_turns': 5,
    'cfg_user_snippet': 150,
    'cfg_ai_snippet': 400,
    'cfg_max_output_tokens': 3000,
    'cfg_topic_anchor_chars': 180,
    'cfg_umbral_distancia': 1.4,
    'cfg_max_static_amplia': 12000,
    'cfg_max_api_chars': 12000,
    'memoria_rag_activa': True,
}


class ConfiguracionIA(ModeloBase):
    """Parámetros generales de IA — el "centro de IA".

    Existe una fila por perfil de negocio y, opcionalmente, una fila con
    `perfil=None` que actúa como default de toda la plataforma. Los agentes
    dejan sus campos en NULL para heredar de aquí; solo guardan valor propio
    cuando el usuario los sobreescribe a mano.

    La resolución de la cascada vive en `crm/ia_config.py` — no leer estos
    campos directamente desde las vistas.
    """
    perfil = models.OneToOneField(
        PerfilNegocioIA, on_delete=models.CASCADE, blank=True, null=True, unique=True,
        related_name='configuracion_ia', verbose_name='Perfil Negocio IA',
        help_text='Vacío = configuración por defecto de toda la plataforma.'
    )

    faqs_en_prompt = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Cantidad de FAQs en prompt',
        help_text='Top N FAQs aprobadas (por prioridad) inyectadas literal en el prompt. '
                  'Las demás quedan disponibles vía RAG.'
    )
    cfg_faiss_k = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Fragmentos relevantes por respuesta',
        help_text='Cuántos pedacitos del entrenamiento le pasamos al bot por cada pregunta. '
                  'Más = más contexto pero respuestas más lentas y caras. Rango: 3–10.'
    )
    cfg_faiss_fetch_k = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Candidatos antes de elegir',
        help_text='Cuántos fragmentos consideramos antes de quedarnos con los mejores. Rango: 10–40.'
    )
    cfg_max_context_chars = models.PositiveIntegerField(
        blank=True, null=True, default=None, verbose_name='Máx caracteres de contexto del entrenamiento',
        help_text='Tope total de información del entrenamiento que cabe en una respuesta. Rango: 2000–8000.'
    )
    cfg_max_static_chars = models.PositiveIntegerField(
        blank=True, null=True, default=None, verbose_name='Máx caracteres del texto fijo (cuando complementa)',
        help_text='Cuando hay entrenamiento Y texto fijo (FAQ/menú), cuánto texto fijo se incluye. Rango: 800–5000.'
    )
    cfg_history_turns = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Mensajes previos que recuerda',
        help_text='Cuántos turnos de conversación recuerda el bot (1 turno = cliente + respuesta). Rango: 3–20.'
    )
    cfg_user_snippet = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Máx caracteres por mensaje del cliente recordado',
        help_text='Trunca los mensajes largos del cliente para no gastar tokens. Rango: 100–600.'
    )
    cfg_ai_snippet = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Máx caracteres por respuesta del bot recordada',
        help_text='Crítico cuando el bot envía menús largos: si está muy bajo, olvida lo que ya mostró. Rango: 300–2000.'
    )
    cfg_max_output_tokens = models.PositiveIntegerField(
        blank=True, null=True, default=None, verbose_name='Máx longitud de la respuesta del bot',
        help_text='Límite de tokens que el bot puede generar en una sola respuesta. Rango: 500–4000.'
    )
    cfg_topic_anchor_chars = models.PositiveSmallIntegerField(
        blank=True, null=True, default=None, verbose_name='Chars del tema inicial conservado',
        help_text='Ancla del primer mensaje sustantivo del cliente para mantener el foco. Rango: 100–400.'
    )
    cfg_umbral_distancia = models.FloatField(
        blank=True, null=True, default=None, verbose_name='Umbral de distancia de relevancia',
        help_text='Distancia máxima para considerar relevante un fragmento recuperado. '
                  'Más bajo = más estricto (descarta más). Rango: 0.8–2.0.'
    )
    cfg_max_static_amplia = models.PositiveIntegerField(
        blank=True, null=True, default=None, verbose_name='Máx caracteres del texto fijo en consultas amplias',
        help_text='Techo del contexto estático completo cuando la pregunta es general ("¿qué venden?"). '
                  'Rango: 4000–20000.'
    )
    memoria_rag_activa = models.BooleanField(
        blank=True, null=True, default=None, verbose_name='Memoria de conversaciones previas (RAG)',
        help_text='El agente indexa cada pregunta→respuesta válida y reutiliza lo ya respondido a '
                  'otros clientes. Aprende entre conversaciones sin gastar tokens LLM.'
    )

    class Meta:
        verbose_name = 'Configuración IA'
        verbose_name_plural = 'Configuraciones IA'

    def __str__(self):
        if self.perfil_id:
            return f'Configuración IA · {self.perfil}'
        return 'Configuración IA · plataforma'


class ConsumoTokenIA(models.Model):
    """Registro de consumo de tokens por llamada al LLM."""
    apikey = models.ForeignKey(
        'ApiKeyIA', on_delete=models.CASCADE,
        related_name='consumos', verbose_name='API Key',
    )
    agente = models.ForeignKey(
        'AgentesIA', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='consumos', verbose_name='Agente',
    )
    conversacion = models.ForeignKey(
        'whatsapp.ConversacionWhatsApp', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='consumos_token', verbose_name='Conversación',
    )
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    tokens_entrada = models.IntegerField(default=0, verbose_name='Tokens entrada (prompt)')
    tokens_salida = models.IntegerField(default=0, verbose_name='Tokens salida (respuesta)')
    tokens_total = models.IntegerField(default=0, verbose_name='Tokens total')
    modelo = models.CharField(max_length=100, blank=True, default='', verbose_name='Modelo')
    origen = models.CharField(
        max_length=30, blank=True, default='', db_index=True,
        verbose_name='Origen',
        choices=[
            ('whatsapp',    'WhatsApp (mensaje entrante)'),
            ('chat_crm',    'Chat de prueba CRM'),
            ('webservice',  'WebService API externa'),
            ('resumidor',   'Resumen de conversacion'),
            ('sentimiento', 'Analisis de sentimiento'),
            ('auditor',     'Auditoria de agente'),
            ('plantilla',   'Generacion de plantilla'),
            ('herramienta', 'Generacion de herramienta'),
            ('imagen',      'Analisis de imagen'),
            ('comentario',  'Clasificacion de comentario social'),
            ('contenido',   'Contenido de un equipo de marca'),
            ('contenido_imagen', 'Imagen de un equipo de marca'),
            ('constructor', 'Constructor con IA'),
            ('otro',        'Otro'),
        ],
    )
    rol_experto = models.CharField(
        max_length=40, blank=True, default='', db_index=True, verbose_name='Especialista',
        help_text='Rol del especialista de un equipo de marca que gastó estos tokens.')
    perfil = models.ForeignKey(
        'PerfilNegocioIA', on_delete=models.SET_NULL, null=True, blank=True, related_name='consumos_ia',
        verbose_name='Marca', help_text='Marca a la que se le cuenta el consumo cuando se usa una clave de la plataforma.')
    prompt_preview = models.CharField(
        max_length=300, blank=True, default='',
        verbose_name='Preview del prompt',
        help_text='Primeros 300 chars del mensaje/pregunta enviada al LLM.',
    )
    prompt_full = models.TextField(
        blank=True, default='', verbose_name='Prompt completo enviado al LLM',
        help_text='Prompt ensamblado real (system + RAG + historial + mensaje) enviado al modelo.',
    )
    respuesta_full = models.TextField(
        blank=True, default='', verbose_name='Respuesta completa del LLM',
        help_text='Texto completo devuelto por el modelo para este request.',
    )
    mensaje_usuario = models.TextField(
        blank=True, default='', verbose_name='Mensaje del usuario',
        help_text='Lo que el usuario/cliente envió (sin el andamiaje del prompt).',
    )
    usuario = models.ForeignKey(
        'autenticacion.Usuario', on_delete=models.SET_NULL, null=True, blank=True, db_index=True,
        related_name='consumos_ia', verbose_name='Usuario',
        help_text='Quien hizo la petición que gastó la IA. Vacío = sistema (tareas programadas, webhooks).')
    ventana = models.CharField(
        max_length=200, blank=True, default='', verbose_name='Ventana',
        help_text='Ruta de la pantalla o endpoint desde donde se pidió, sin parámetros.')
    accion = models.CharField(
        max_length=60, blank=True, default='', db_index=True, verbose_name='Acción',
        help_text='Código corto de lo que se hizo; si no se da, el origen.')
    costo_usd = models.DecimalField(
        max_digits=12, decimal_places=6, null=True, blank=True, verbose_name='Costo (US$)',
        help_text='Costo congelado al guardar con los precios de ese momento (crm/costos_ia.py).')
    unidades = models.DecimalField(
        max_digits=12, decimal_places=3, null=True, blank=True, verbose_name='Unidades',
        help_text='Cantidad de imágenes o segundos de video; vacío en las llamadas por tokens.')
    unidad = models.CharField(
        max_length=10, blank=True, default='tokens', verbose_name='Unidad',
        choices=[('tokens', 'Tokens'), ('imagen', 'Imagen'), ('segundo', 'Segundo de video')])

    class Meta:
        verbose_name = 'Consumo de Tokens IA'
        verbose_name_plural = 'Consumos de Tokens IA'
        indexes = [models.Index(fields=['apikey', 'fecha']),
                   models.Index(fields=['usuario', 'fecha'], name='crm_consumo_usuario_fecha_idx')]
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.apikey} — {self.tokens_total} tokens ({self.fecha:%Y-%m-%d})"

    def save(self, *args, **kwargs):
        if self._state.adding:
            self._completar_trazabilidad()
        super().save(*args, **kwargs)

    def _completar_trazabilidad(self):
        """Usuario y ventana de la petición en curso (`core.custom_middleware`), acción por defecto y costo congelado.
        Sin petición (cron, webhook, hilo aparte) el usuario queda vacío. Nunca lanza: el consumo se guarda igual."""
        try:
            if not self.accion:
                self.accion = (self.origen or 'otro')[:60]
            if self.usuario_id is None or not self.ventana:
                from core.custom_middleware import get_current_request
                request = get_current_request()
                if request is not None:
                    if not self.ventana:
                        self.ventana = (getattr(request, 'path', '') or '')[:200]
                    usuario = getattr(request, 'user', None)
                    if self.usuario_id is None and usuario is not None and usuario.is_authenticated:
                        self.usuario_id = usuario.pk
        except Exception:
            logger.exception('ConsumoTokenIA: no se pudo leer la petición en curso')
        try:
            from crm.trazas_consumo import limpiar_consumo
            limpiar_consumo(self)
        except Exception:
            logger.exception('ConsumoTokenIA: no se pudo limpiar la traza')
        try:
            if self.costo_usd is None:
                from crm import costos_ia
                self.costo_usd = Decimal(str(round(costos_ia.costo_desde_consumo(self), 6)))
        except Exception:
            logger.exception('ConsumoTokenIA: no se pudo calcular el costo')


class AlertaConsumoIA(models.Model):
    """Umbrales de alerta de consumo de tokens por API key."""
    apikey = models.OneToOneField(
        'ApiKeyIA', on_delete=models.CASCADE,
        related_name='alerta_consumo', verbose_name='API Key'
    )
    umbral_diario = models.IntegerField(
        'Umbral diario (tokens)', default=0,
        help_text='Notificar cuando el consumo diario supere este valor. 0 = sin límite'
    )
    umbral_mensual = models.IntegerField(
        'Umbral mensual (tokens)', default=0,
        help_text='Notificar cuando el consumo mensual supere este valor. 0 = sin límite'
    )
    notificar_a = models.ManyToManyField(
        'autenticacion.Usuario', blank=True,
        related_name='alertas_consumo_ia', verbose_name='Notificar a'
    )
    ultimo_aviso_diario = models.DateField('Último aviso diario', null=True, blank=True)
    ultimo_aviso_mensual = models.DateField('Último aviso mensual', null=True, blank=True)

    class Meta:
        verbose_name = 'Alerta de consumo IA'
        verbose_name_plural = 'Alertas de consumo IA'

    def __str__(self):
        return f"Alerta [{self.apikey}] — D:{self.umbral_diario} M:{self.umbral_mensual}"


class FeedbackMensajeBot(models.Model):
    """Feedback del agente humano sobre una respuesta generada por el bot."""
    mensaje = models.OneToOneField(
        'whatsapp.MensajeWhatsApp', on_delete=models.CASCADE,
        related_name='feedback', verbose_name='Mensaje'
    )
    es_correcto = models.BooleanField('¿Es correcto?')
    correccion = models.TextField('Respuesta correcta', blank=True, default='')
    pregunta_original = models.TextField('Pregunta que originó la respuesta', blank=True, default='')
    agente = models.ForeignKey(
        'AgentesIA', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='feedbacks', verbose_name='Agente'
    )
    usuario = models.ForeignKey(
        'autenticacion.Usuario', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='feedbacks_bot', verbose_name='Usuario que evaluó'
    )
    procesado_vectorstore = models.BooleanField('Agregado al vectorstore', default=False)
    fecha = models.DateTimeField('Fecha', auto_now_add=True)

    class Meta:
        verbose_name = 'Feedback mensaje bot'
        verbose_name_plural = 'Feedback mensajes bot'
        ordering = ['-fecha']

    def __str__(self):
        estado = '✓' if self.es_correcto else '✗'
        return f"{estado} Feedback msg#{self.mensaje_id}"


_incluir_borradores_flujo = contextvars.ContextVar('incluir_borradores_flujo', default=False)


@contextlib.contextmanager
def con_borradores():
    """Dentro de este bloque los gestores `objects` de departamentos, nodos y conexiones también devuelven las copias
    de borrador. Solo lo usan el editor visual y la publicación; el resto del sistema (motor, listados, cuentas,
    agentes, exportaciones) nunca ve las copias."""
    marca = _incluir_borradores_flujo.set(True)
    try:
        yield
    finally:
        _incluir_borradores_flujo.reset(marca)


class _GestorSinBorradores(models.Manager):
    filtro_reales = {}

    def get_queryset(self):
        qs = super().get_queryset()
        if _incluir_borradores_flujo.get():
            return qs
        return qs.filter(**self.filtro_reales)


class GestorDepartamentos(_GestorSinBorradores):
    filtro_reales = {'borrador_de__isnull': True}


class GestorNodos(_GestorSinBorradores):
    filtro_reales = {'departamento__borrador_de__isnull': True}


class GestorConexiones(_GestorSinBorradores):
    filtro_reales = {'nodo_origen__departamento__borrador_de__isnull': True}


class DepartamentoChatBot(ModeloBase):
    nombre = models.CharField(max_length=100, verbose_name="Nombre")
    color = models.CharField(max_length=100, verbose_name="Color", default='')
    mensaje_saludo = models.TextField(verbose_name="Mensaje de saludo", default='')
    palabras_clave = models.TextField(
        blank=True, default='',
        verbose_name='Palabras clave de entrada',
        help_text='Una por línea. Si el mensaje entrante contiene alguna, se enruta aquí. Vacío = sólo por elección explícita.'
    )
    es_default = models.BooleanField(
        default=False, verbose_name='Departamento por defecto',
        help_text='Se usa cuando no hay match de palabras clave ni selección previa.'
    )
    activo_tradicional = models.BooleanField(
        default=True, verbose_name='Flujo tradicional activo',
        help_text='Si está desactivado, el departamento no responde con flujo (sirve sólo para handoff humano).'
    )

    grupo_agenda = models.ForeignKey(
        'agenda.GrupoAgenda', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='departamentos_chatbot',
        verbose_name='Grupo de agenda',
        help_text='Opcional. Si está asignado, el flujo usa esta agenda '
                  '(servicios, recursos, disponibilidad) sin preguntar al cliente.',
    )

    # ── Reset genérico del flujo ──────────────────────────────────
    # Triggers: si el cliente escribe (o toca un botón cuyo `valor` matchee)
    # alguno de estos textos en CUALQUIER paso, el motor limpia las variables
    # y vuelve al nodo `es_inicio`. Funciona igual en cualquier depto/negocio:
    # cotizador, soporte, ventas — el comportamiento es siempre "reiniciar
    # todo". Lo único que cambia entre deptos es el label visible al cliente
    # (texto del botón) y los triggers configurados.
    reset_triggers = models.JSONField(
        default=list, blank=True,
        verbose_name='Triggers de reset',
        help_text='Lista de textos (case-insensitive). Si el cliente envía alguno, '
                  'el flujo se reinicia desde el nodo de inicio. Ej: '
                  '["reiniciar", "cancelar", "otra placa", "volver al inicio"].'
    )
    mensaje_reset = models.TextField(
        blank=True, default='',
        verbose_name='Mensaje al reiniciar',
        help_text='Texto que se envía al cliente cuando se dispara un reset. '
                  'Vacío = no envía mensaje, va directo al nodo de inicio.'
    )

    # ── Explicación del flujo generada por IA (cache) ────────────────
    # Se genera una sola vez con LLM y se guarda. Solo se regenera cuando
    # algún nodo del depto fue modificado después de `explicacion_ia_generada_en`
    # (el frontend muestra botón "Actualizar" si hay drift).
    explicacion_ia = models.TextField(
        blank=True, default='',
        verbose_name='Explicación del flujo (IA)',
        help_text='Resumen narrativo del flujo generado por LLM. Cacheado: solo se '
                  'regenera cuando algún nodo cambia después de la última generación.'
    )
    explicacion_ia_generada_en = models.DateTimeField(
        blank=True, null=True,
        verbose_name='Última generación de explicación IA',
    )

    borrador_de = models.ForeignKey(
        'self', on_delete=models.CASCADE, null=True, blank=True, related_name='borradores',
        verbose_name='Borrador de',
        help_text='Si tiene valor, este registro es la copia de borrador del flujo de ese departamento.',
    )
    version_flujo = models.PositiveIntegerField(
        default=0, verbose_name='Versión del flujo',
        help_text='En el real: versión publicada. En la copia: versión del real sobre la que se abrió el borrador.',
    )

    objects = GestorDepartamentos()
    todos = models.Manager()

    class Meta:
        verbose_name = 'Departamento ChatBot'
        verbose_name_plural = 'Departamentos ChatBot'

    def __str__(self):
        return self.nombre

    def obtener_arbol_opciones(self):
        todos = list(
            self.opciondepartamentochatbot_set
                .filter(status=True)
                .order_by('orden', 'id')
        )
        hijos_por_padre = {}
        for op in todos:
            hijos_por_padre.setdefault(op.opcion_padre_id, []).append(op)

        def construir(opciones):
            resultado = []
            for opcion in opciones:
                resultado.append({
                    'id': opcion.id,
                    'nombre': opcion.nombre,
                    'respuesta': opcion.respuesta,
                    'orden': opcion.orden,
                    'tipo_nodo': opcion.tipo_nodo,
                    'config': opcion.config or {},
                    'endpoint_id': opcion.endpoint_id,
                    'variable_destino': opcion.variable_destino or '',
                    'validacion_tipo': opcion.validacion_tipo or 'none',
                    'validacion_expresion': opcion.validacion_expresion or '',
                    'mensaje_error': opcion.mensaje_error or '',
                    'reintentos_max': opcion.reintentos_max or 3,
                    'es_inicio': bool(opcion.es_inicio),
                    'hijos': construir(hijos_por_padre.get(opcion.id, [])),
                })
            return resultado

        return construir(hijos_por_padre.get(None, []))

    def nodo_inicio(self):
        return self.opciondepartamentochatbot_set.filter(es_inicio=True, status=True).first() \
            or self.opciondepartamentochatbot_set.filter(opcion_padre__isnull=True, status=True).order_by('orden').first()

    def get_palabras_clave(self) -> list:
        return [p.strip().lower() for p in (self.palabras_clave or '').splitlines() if p.strip()]

    def get_reset_triggers(self) -> list:
        """Lista normalizada (lowercase, sin vacíos) de triggers para chequear matches."""
        triggers = self.reset_triggers if isinstance(self.reset_triggers, list) else []
        return [str(t).strip().lower() for t in triggers if str(t or '').strip()]

    def es_trigger_reset(self, texto: str) -> bool:
        """True si el texto matchea alguno de los triggers de reset del depto.
        Match exacto (case-insensitive). Si querés substring, cambialo aquí."""
        if not texto:
            return False
        t = texto.strip().lower()
        return t in self.get_reset_triggers()


class OpcionDepartamentoChatBot(ModeloBase):
    """
    Nodo de flujo estilo n8n. Cada nodo tiene:
      - `tipo_nodo`: qué hace (menu, pregunta, http, condicional, etc.)
      - `config` (JSON): parámetros tipados por tipo de nodo.
      - Conexiones salientes: vía `ConexionNodoChatbot` (DAG, con ramas etiquetadas).
        Se mantiene `opcion_padre` como fallback legacy (árbol simple de menús).

    Expresiones en `config`/strings: sintaxis `{{variables.x}}`, `{{contacto.numero}}`,
    `{{response.body.data[0].nombre}}`. El motor las resuelve al ejecutar.
    """
    TIPOS_NODO = [
        ('menu',         'Menú con botones'),
        ('respuesta',    'Respuesta de texto'),
        ('pregunta',     'Pregunta al usuario'),
        ('http',         'Llamada HTTP'),
        ('funcion',      'Función interna'),
        ('condicional',  'Condicional / If'),
        ('set_variable', 'Asignar variable'),
        ('cta_url',      'Botón con URL externa'),
        ('ubicacion',    'Ubicación / Mapa'),
        ('handoff',      'Transferir a humano'),
        ('horario',      'Horario de atención'),
        ('cola',         'Derivar a una cola'),
        ('agenda_turno', 'Agenda - Book/Cancel/Reschedule'),
        ('loop',         'Bucle / iteración'),
        ('fin',          'Fin de conversación'),
    ]
    VALIDACIONES = [
        ('none',   'Sin validación'),
        ('regex',  'Regex personalizada'),
        ('email',  'Email'),
        ('numero', 'Número'),
        ('cedula', 'Cédula (EC)'),
        ('ruc',    'RUC (EC)'),
        ('fecha',  'Fecha (YYYY-MM-DD)'),
        ('telefono', 'Teléfono'),
    ]

    departamento = models.ForeignKey(DepartamentoChatBot, on_delete=models.CASCADE, verbose_name="Departamento")
    orden = models.PositiveSmallIntegerField(default=0, verbose_name="Orden")
    nombre = models.CharField(max_length=100, verbose_name="Nombre")
    respuesta = models.TextField(verbose_name="Respuesta", default='', blank=True)
    opcion_padre = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='subopciones', verbose_name="Opción padre")
    boton_id = models.CharField(
        max_length=64, blank=True, default='',
        verbose_name='ID del botón Meta',
        help_text='Identificador único enviado al webhook cuando el cliente toca este botón en Meta Cloud API. Auto-generado si queda vacío. Máx 256 chars Meta.'
    )

    tipo_nodo = models.CharField(max_length=20, choices=TIPOS_NODO, default='respuesta', verbose_name='Tipo de nodo')
    es_inicio = models.BooleanField(default=False, verbose_name='Nodo de inicio del flujo')
    config = models.JSONField(
        default=dict, blank=True,
        verbose_name='Parámetros (JSON)',
        help_text='Parámetros específicos del tipo de nodo. Ver plantillas en la documentación.'
    )

    endpoint = models.ForeignKey(
        'EndpointApiChatbot', on_delete=models.PROTECT,
        null=True, blank=True, related_name='nodos',
        verbose_name='Endpoint API', help_text='Sólo para tipo HTTP.'
    )

    variable_destino = models.CharField(
        max_length=80, blank=True, default='',
        verbose_name='Variable destino',
        help_text='Nombre de la variable donde se guarda la entrada del usuario o la respuesta de la API.'
    )
    validacion_tipo = models.CharField(max_length=20, choices=VALIDACIONES, default='none', verbose_name='Validación')
    validacion_expresion = models.CharField(max_length=250, blank=True, default='', verbose_name='Regex de validación')
    mensaje_error = models.TextField(blank=True, default='', verbose_name='Mensaje si la validación falla')
    reintentos_max = models.PositiveSmallIntegerField(default=3, verbose_name='Reintentos máximos')

    posicion_x = models.FloatField(default=0, verbose_name='Posición X (editor)')
    posicion_y = models.FloatField(default=0, verbose_name='Posición Y (editor)')

    origen = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        verbose_name='Paso publicado de origen',
        help_text='Solo en las copias de borrador: el paso real que esta copia reemplaza al publicar.',
    )

    objects = GestorNodos()
    todos = models.Manager()

    class Meta:
        verbose_name = 'Nodo de Flujo ChatBot'
        verbose_name_plural = 'Nodos de Flujo ChatBot'
        ordering = ['departamento', 'orden', 'id']

    def __str__(self):
        return f"{self.departamento.nombre} · [{self.get_tipo_display()}] {self.nombre}"

    def siguientes(self, etiqueta: str = ''):
        """Devuelve nodos destino por etiqueta de salida (vacío = default)."""
        qs = self.salidas.filter(status=True).order_by('orden')
        if etiqueta:
            qs = qs.filter(etiqueta=etiqueta)
        return [c.nodo_destino for c in qs]

    def siguiente_default(self):
        conn = self.salidas.filter(status=True, etiqueta='').order_by('orden').first()
        if conn:
            return conn.nodo_destino
        hijo = self.subopciones.filter(status=True).order_by('orden').first()
        return hijo


class CredencialApiChatbot(ModeloBase):
    """
    Credencial reutilizable entre varios endpoints (estilo n8n Credentials).
    `secretos` se guarda cifrado (`EncryptedJSONField`) y nunca vuelve al navegador. `usuario` es el dueño de la
    organización (`crm.tema_resolucion.calcular_dueno`); vacío = de la plataforma.
    """
    TIPOS_AUTH = [
        ('none',          'Sin autenticación'),
        ('bearer',        'Bearer token'),
        ('basic',         'Basic auth (usuario/contraseña)'),
        ('apikey_header', 'API Key en header'),
        ('apikey_query',  'API Key en query string'),
        ('custom_header', 'Header(s) personalizado(s)'),
    ]
    nombre = models.CharField(max_length=100, verbose_name='Nombre')
    tipo = models.CharField(max_length=20, choices=TIPOS_AUTH, default='none', verbose_name='Tipo de autenticación')
    usuario = models.ForeignKey(
        Usuario, on_delete=models.PROTECT, null=True, blank=True, related_name='credenciales_api_chatbot',
        verbose_name='Dueño', help_text='Dueño de la organización. Vacío = de la plataforma.'
    )
    secretos = EncryptedJSONField(
        default=dict, blank=True,
        verbose_name='Secretos (JSON)',
        help_text='Ej Bearer: {"token": "..."}. Basic: {"usuario": "...", "password": "..."}. '
                  'ApiKey: {"nombre_header": "X-API-Key", "valor": "..."}. Custom: {"headers": {"H1": "v1"}}.'
    )
    descripcion = models.TextField(blank=True, default='', verbose_name='Descripción')

    class Meta:
        verbose_name = 'Credencial API ChatBot'
        verbose_name_plural = 'Credenciales API ChatBot'

    def __str__(self):
        return f"{self.nombre} ({self.get_tipo_display()})"


class EndpointApiChatbot(ModeloBase):
    """
    Endpoint HTTP reutilizable. Un nodo tipo `http` apunta a uno de estos
    y sólo sobre-escribe path/body/query en su `config`. `usuario` es el dueño de la organización; vacío = de la
    plataforma (solo el administrador los asigna; ver `crm.permisos_departamento.endpoints_visibles`).
    """
    usuario = models.ForeignKey(
        Usuario, on_delete=models.PROTECT, null=True, blank=True, related_name='endpoints_api_chatbot',
        verbose_name='Dueño', help_text='Dueño de la organización. Vacío = de la plataforma.'
    )
    nombre = models.CharField(max_length=120, verbose_name='Nombre')
    base_url = models.CharField(
        max_length=500, verbose_name='Base URL',
        help_text='Ej: https://api.miservicio.com. Sin slash final.'
    )
    credencial = models.ForeignKey(
        CredencialApiChatbot, on_delete=models.PROTECT,
        null=True, blank=True, related_name='endpoints',
        verbose_name='Credencial'
    )
    headers_default = models.JSONField(
        default=dict, blank=True,
        verbose_name='Headers por defecto (JSON)',
        help_text='Ej: {"Content-Type": "application/json", "Accept": "application/json"}'
    )
    timeout_seg = models.PositiveSmallIntegerField(default=15, verbose_name='Timeout (segundos)')
    descripcion = models.TextField(blank=True, default='', verbose_name='Descripción')

    class Meta:
        verbose_name = 'Endpoint API ChatBot'
        verbose_name_plural = 'Endpoints API ChatBot'

    def __str__(self):
        return f"{self.nombre} [{self.base_url}]"


class ConexionNodoChatbot(ModeloBase):
    """
    Arista del grafo entre nodos. Permite múltiples salidas por nodo,
    diferenciadas por `etiqueta`:
      - ''           → salida por defecto (flujo lineal)
      - 'true'/'false' → ramas de `condicional`
      - 'ok'/'error' → ramas de `http`
      - 'opcion_1'/'opcion_2'… → ramas de `menu`/`switch`
      - 'timeout'     → ramo cuando se agotan los reintentos de `pregunta`
    """
    nodo_origen = models.ForeignKey(
        OpcionDepartamentoChatBot, on_delete=models.CASCADE,
        related_name='salidas', verbose_name='Nodo origen'
    )
    nodo_destino = models.ForeignKey(
        OpcionDepartamentoChatBot, on_delete=models.CASCADE,
        related_name='entradas', verbose_name='Nodo destino'
    )
    etiqueta = models.CharField(max_length=60, blank=True, default='', verbose_name='Etiqueta de salida')
    orden = models.PositiveSmallIntegerField(default=0)
    descripcion = models.CharField(max_length=200, blank=True, default='')

    objects = GestorConexiones()
    todos = models.Manager()

    class Meta:
        verbose_name = 'Conexión entre nodos'
        verbose_name_plural = 'Conexiones entre nodos'
        ordering = ['nodo_origen', 'orden']
        constraints = [
            models.UniqueConstraint(
                fields=['nodo_origen', 'nodo_destino', 'etiqueta'],
                name='uniq_conexion_chatbot'
            ),
        ]
        indexes = [
            models.Index(
                fields=['nodo_origen', 'status'],
                name='idx_conex_origen_status',
            ),
        ]

    def __str__(self):
        etq = f"[{self.etiqueta}]" if self.etiqueta else ''
        return f"{self.nodo_origen_id} →{etq} {self.nodo_destino_id}"


class HistorialMovimientoNodo(ModeloBase):
    """
    Auditoría de cambios de orden / padre de nodos del editor de flujo.
    Una fila por cada drag-drop confirmado en la UI. `siblings_*_json`
    guarda el snapshot del listado de hermanos para reconstruir el
    estado antes/después sin tener que recorrer el árbol histórico.
    """
    departamento = models.ForeignKey(
        DepartamentoChatBot, on_delete=models.CASCADE,
        related_name='historial_movimientos', verbose_name='Departamento'
    )
    nodo = models.ForeignKey(
        OpcionDepartamentoChatBot, on_delete=models.CASCADE,
        related_name='historial_movimientos', verbose_name='Nodo movido'
    )
    padre_anterior = models.ForeignKey(
        OpcionDepartamentoChatBot, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='Padre anterior'
    )
    padre_nuevo = models.ForeignKey(
        OpcionDepartamentoChatBot, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='Padre nuevo'
    )
    orden_anterior = models.IntegerField(default=0, verbose_name='Orden anterior')
    orden_nuevo = models.IntegerField(default=0, verbose_name='Orden nuevo')
    siblings_anterior_json = models.JSONField(
        default=list, blank=True,
        verbose_name='Hermanos antes',
        help_text='[{id, nombre, orden}, ...] del grupo de hermanos antes del drop.'
    )
    siblings_nuevo_json = models.JSONField(
        default=list, blank=True,
        verbose_name='Hermanos después',
        help_text='[{id, nombre, orden}, ...] del grupo de hermanos después del drop.'
    )
    motivo = models.CharField(
        max_length=200, blank=True, default='',
        verbose_name='Motivo',
        help_text='Texto opcional ingresado por el operador en el modal de confirmación.'
    )

    class Meta:
        verbose_name = 'Historial de movimiento de nodo'
        verbose_name_plural = 'Historial de movimientos de nodos'
        ordering = ['-fecha_registro', '-id']

    def __str__(self):
        return f"#{self.id} · nodo {self.nodo_id} · {self.fecha_registro:%Y-%m-%d %H:%M}"


class VersionFlujoChatbot(ModeloBase):
    """Foto de cada publicación del flujo de un departamento (pasos y conexiones, sin secretos), con el resumen de
    cambios que se mostró en "Esto es lo que pasará". Sirve para auditar y para volver a una versión anterior."""
    departamento = models.ForeignKey(
        DepartamentoChatBot, on_delete=models.CASCADE, related_name='versiones_flujo', verbose_name='Departamento',
    )
    numero = models.PositiveIntegerField(verbose_name='Número de versión')
    grafo = models.JSONField(default=dict, blank=True, verbose_name='Pasos y conexiones publicados')
    resumen = models.JSONField(default=dict, blank=True, verbose_name='Resumen de cambios')

    class Meta:
        verbose_name = 'Versión publicada de flujo'
        verbose_name_plural = 'Versiones publicadas de flujos'
        ordering = ['departamento', '-numero']
        constraints = [
            models.UniqueConstraint(fields=['departamento', 'numero'], name='uniq_version_flujo_chatbot'),
        ]

    def __str__(self):
        return f"{self.departamento_id} · v{self.numero}"


class EstadoFlujoChatbot(ModeloBase):
    """
    Estado runtime del flujo para una conversación. Persiste en qué nodo
    quedó el contacto y qué variables ha capturado.
    """
    conversacion = models.OneToOneField(
        'whatsapp.ConversacionWhatsApp', on_delete=models.CASCADE,
        related_name='estado_flujo', verbose_name='Conversación'
    )
    departamento = models.ForeignKey(
        DepartamentoChatBot, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='estados_runtime',
        verbose_name='Departamento'
    )
    nodo_actual = models.ForeignKey(
        OpcionDepartamentoChatBot, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+',
        verbose_name='Nodo actual'
    )
    variables = models.JSONField(default=dict, blank=True, verbose_name='Variables capturadas')
    intentos = models.PositiveSmallIntegerField(default=0, verbose_name='Intentos en el nodo actual')
    finalizado = models.BooleanField(default=False, verbose_name='Flujo finalizado')
    reanudar_en = models.DateTimeField(
        null=True, blank=True, db_index=True, verbose_name='Reanudar el flujo en',
        help_text='Fin de una espera entre mensajes: a esta hora el servicio reanudar_flujos envía el siguiente paso.',
    )
    en_handoff = models.BooleanField(
        default=False, verbose_name='En handoff humano',
        help_text='True cuando la conversación fue transferida a un asesor. '
                  'El motor no responde mientras esté en true.'
    )
    actualizado = models.DateTimeField(auto_now=True, verbose_name='Última actualización')

    class Meta:
        verbose_name = 'Estado de Flujo ChatBot'
        verbose_name_plural = 'Estados de Flujo ChatBot'

    def __str__(self):
        dep = self.departamento.nombre if self.departamento else '—'
        nod = self.nodo_actual.nombre if self.nodo_actual else '—'
        return f"Conv#{self.conversacion_id} · {dep} · nodo: {nod}"

    def set_variable(self, nombre: str, valor):
        self.variables = {**(self.variables or {}), nombre: valor}

    def reset(self):
        self.nodo_actual = None
        self.variables = {}
        self.intentos = 0
        self.finalizado = False
        self.en_handoff = False
        self.reanudar_en = None


# ---------------------------------------------------------------------------
# Detección de fin de conversación + acciones automáticas
# ---------------------------------------------------------------------------

class ReglaFinConversacion(ModeloBase):
    """
    Detecta el cierre de una conversación y dispara acciones.

    Puede estar asociada a:
      - una SesionWhatsApp (config específica por número) — campo `sesion`
      - un AgentesIA (plantilla reutilizable)             — campo `agente`

    El webhook primero busca la regla de la sesión; si no existe, cae en
    la del agente como plantilla.
    """
    sesion = models.OneToOneField(
        'whatsapp.SesionWhatsApp', on_delete=models.CASCADE,
        related_name='regla_fin', verbose_name='Sesión WhatsApp',
        blank=True, null=True,
    )
    agente = models.OneToOneField(
        'AgentesIA', on_delete=models.CASCADE, related_name='regla_fin',
        verbose_name='Agente IA (plantilla)',
        blank=True, null=True,
    )
    activo = models.BooleanField(default=True, verbose_name='Activo')
    usar_senal_llm = models.BooleanField(
        default=True,
        verbose_name='Detección por LLM',
        help_text='El LLM emitirá [FIN_CONVERSACION] cuando detecte una despedida o cierre natural.'
    )
    frases_cierre = models.TextField(
        blank=True, null=True,
        verbose_name='Frases de cierre (una por línea)',
        help_text='El sistema detectará el fin si el usuario envía alguna de estas frases. Ej: gracias hasta luego'
    )

    class Meta:
        verbose_name = 'Regla de Fin de Conversación'
        verbose_name_plural = 'Reglas de Fin de Conversación'

    def __str__(self):
        if self.sesion_id:
            return f"ReglaFin → {self.sesion}"
        if self.agente_id:
            return f"ReglaFin (plantilla) → {self.agente.nombre}"
        return f"ReglaFin #{self.pk}"

    def get_frases(self) -> list:
        if not self.frases_cierre:
            return []
        return [f.strip().lower() for f in self.frases_cierre.splitlines() if f.strip()]

    def detectar_por_frase(self, texto: str) -> bool:
        texto_norm = texto.strip().lower()
        return any(frase in texto_norm for frase in self.get_frases())

    @classmethod
    def para_sesion(cls, session):
        """
        Retorna la ReglaFinConversacion efectiva para una sesión:
        primero la de la sesión, luego la del agente como plantilla.
        """
        regla = getattr(session, 'regla_fin', None)
        if regla and regla.activo:
            return regla
        agente = getattr(session, 'agente_ia', None)
        if agente:
            regla_agente = getattr(agente, 'regla_fin', None)
            if regla_agente and regla_agente.activo:
                return regla_agente
        return None


class AccionFinConversacion(ModeloBase):
    """
    Una acción a ejecutar cuando se detecta el fin de conversación.
    Puede haber múltiples acciones por regla (email + webhook, etc.).
    """
    TIPOS = [
        ('email',    'Enviar correo electrónico'),
        ('whatsapp', 'Enviar mensaje WhatsApp al supervisor'),
        ('webhook',  'Llamar URL externa (HTTP POST)'),
        ('ninguna',  'Solo marcar conversación como finalizada'),
    ]
    regla = models.ForeignKey(
        ReglaFinConversacion, on_delete=models.CASCADE,
        related_name='acciones', verbose_name='Regla'
    )
    tipo = models.CharField(max_length=20, choices=TIPOS, verbose_name='Tipo de acción')
    destino = models.CharField(
        max_length=500, blank=True, null=True,
        verbose_name='Destino',
        help_text='Email, número WhatsApp con código de país (ej: 593912345678) o URL según el tipo.'
    )
    plantilla_mensaje = models.TextField(
        blank=True, null=True,
        verbose_name='Plantilla de mensaje',
        help_text='Variables disponibles: {nombre_contacto}, {numero}, {sesion}, {resumen}, {agente}'
    )

    class Meta:
        verbose_name = 'Acción de Fin de Conversación'
        verbose_name_plural = 'Acciones de Fin de Conversación'

    def __str__(self):
        return f"{self.get_tipo_display()} → {self.destino or '(sin destino)'}"

    def render_mensaje(self, contexto: dict) -> str:
        if not self.plantilla_mensaje:
            return ''
        try:
            return self.plantilla_mensaje.format(**contexto)
        except (KeyError, ValueError):
            return self.plantilla_mensaje


class PreguntaEvaluacionAgente(ModeloBase):
    """Pregunta de prueba guardada por agente — la suite de evaluación las
    ejecuta en lote contra el agente real para medir qué responde bien."""
    agente = models.ForeignKey(
        AgentesIA, on_delete=models.CASCADE,
        related_name='preguntas_evaluacion', verbose_name='Agente'
    )
    pregunta = models.TextField(verbose_name='Pregunta de prueba')
    criterio = models.TextField(
        blank=True, default='', verbose_name='Criterio de éxito',
        help_text='Qué debería contener o cumplir la respuesta (opcional). '
                  'Ej: "debe mencionar el precio de la pizza familiar".'
    )

    class Meta:
        verbose_name = 'Pregunta de evaluación de agente'
        verbose_name_plural = 'Preguntas de evaluación de agente'
        ordering = ['id']

    def __str__(self):
        return f"[{self.agente_id}] {self.pregunta[:60]}"


class EvaluacionAgente(ModeloBase):
    """Corrida de la suite de evaluación: respuestas reales + veredicto del juez LLM."""
    agente = models.ForeignKey(
        AgentesIA, on_delete=models.CASCADE,
        related_name='evaluaciones', verbose_name='Agente'
    )
    score = models.DecimalField(
        max_digits=4, decimal_places=1, default=0,
        verbose_name='Score global (0-10)'
    )
    total_preguntas = models.PositiveSmallIntegerField(default=0, verbose_name='Preguntas evaluadas')
    aprobadas = models.PositiveSmallIntegerField(default=0, verbose_name='Preguntas aprobadas')
    resultados = models.JSONField(
        default=list, blank=True, verbose_name='Resultados por pregunta',
        help_text='[{pregunta, respuesta, uso_datos, inventa, cumple_criterio, score, comentario}]'
    )
    tokens_total = models.IntegerField(default=0, verbose_name='Tokens consumidos')

    class Meta:
        verbose_name = 'Evaluación de agente'
        verbose_name_plural = 'Evaluaciones de agente'
        ordering = ['-fecha_registro']

    def __str__(self):
        return f"Evaluación #{self.pk} de {self.agente} — {self.score}/10"


class AuditoriaAgenteIA(models.Model):
    """Analisis generado por IA sobre la configuracion de un agente.
    Guarda snapshot de la config, metricas, y sugerencias devueltas por el LLM.
    """
    ESTADO_CHOICES = (
        ('pendiente', 'Pendiente'),
        ('generado',  'Generado'),
        ('aplicado',  'Aplicado parcialmente'),
        ('cerrado',   'Aplicado completo'),
        ('error',     'Error'),
    )
    agente = models.ForeignKey(
        AgentesIA, on_delete=models.CASCADE, related_name='auditorias',
        verbose_name='Agente auditado',
    )
    usuario = models.ForeignKey(
        'autenticacion.Usuario', on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Usuario que solicito',
    )
    estado = models.CharField(max_length=15, choices=ESTADO_CHOICES, default='pendiente')
    # Snapshot de la config que se audito (para poder rollback)
    snapshot_prompt = models.TextField(blank=True, null=True)
    snapshot_contexto = models.TextField(blank=True, null=True)
    # Metricas calculadas al momento de la auditoria
    metricas = models.JSONField(default=dict, blank=True)
    # Respuesta del LLM (JSON estructurado con sugerencias)
    sugerencias = models.JSONField(default=dict, blank=True)
    # Log de aplicacion: {campo: {aplicado_en, usuario}}
    aplicaciones = models.JSONField(default=dict, blank=True)
    razonamiento = models.TextField(blank=True, null=True)
    error_mensaje = models.TextField(blank=True, null=True)
    respuesta_cruda = models.TextField(blank=True, null=True, verbose_name='Respuesta cruda del LLM (debug)')
    tokens_usados = models.PositiveIntegerField(default=0)
    modelo_usado = models.CharField(max_length=80, blank=True, null=True)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Auditoria de Agente IA'
        verbose_name_plural = 'Auditorias de Agentes IA'
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f"Auditoria #{self.id} — {self.agente.nombre} ({self.estado})"


# ─── Herramientas configurables por agente (tool-calling dinámico) ───────────

METODO_HTTP_CHOICES = (
    ('GET',  'GET'),
    ('POST', 'POST'),
)

UBICACION_PARAMS_CHOICES = (
    ('query', 'Query string (?param=valor)'),
    ('json',  'JSON body'),
    ('form',  'Form data (x-www-form-urlencoded)'),
    ('path',  'En la URL {param}'),
)

TIPO_PARAM_CHOICES = (
    ('string',  'Texto'),
    ('integer', 'Número entero'),
    ('number',  'Número decimal'),
    ('boolean', 'Sí/No'),
)


class HerramientaAgente(ModeloBase):
    """
    Herramienta (tool) que el LLM puede invocar vía function-calling para
    consultar una API externa. Cada AgentesIA puede tener múltiples herramientas
    configurables por el cliente final sin tocar código.

    El schema `parametros` describe los datos que el LLM debe recolectar del
    usuario antes de llamar la API. Cuando el agente responde, si detecta que
    el usuario quiere la información que esta tool ofrece, pedirá los datos
    faltantes de forma natural y luego ejecutará la llamada.
    """
    agente = models.ForeignKey(
        AgentesIA, on_delete=models.CASCADE, related_name='herramientas',
        verbose_name='Agente',
    )
    nombre = models.SlugField(
        max_length=64, verbose_name='Identificador (slug)',
        help_text='Identificador interno para el LLM, ej: consultar_saldo. Sin espacios.'
    )
    nombre_amigable = models.CharField(
        max_length=120, verbose_name='Nombre amigable',
        help_text='Nombre visible para el usuario administrador'
    )
    descripcion = models.TextField(
        verbose_name='Descripción (la ve el LLM)',
        help_text='Qué hace la herramienta y cuándo usarla. Esta descripción es la que '
                  'el modelo lee para decidir si llamarla.'
    )
    metodo = models.CharField(
        max_length=10, choices=METODO_HTTP_CHOICES, default='GET', verbose_name='Método HTTP'
    )
    url = models.URLField(
        max_length=500, verbose_name='URL',
        help_text='URL del endpoint. Puede incluir {param} para sustituir en el path.'
    )
    headers = models.JSONField(
        default=dict, blank=True, verbose_name='Headers estáticos',
        help_text='Ej: {"Authorization": "Bearer xxx", "Accept": "application/json"}'
    )
    parametros = models.JSONField(
        default=list, blank=True, verbose_name='Parámetros (schema para el LLM)',
        help_text='Lista de campos que el agente debe pedir al usuario. Cada item: '
                  '{"nombre": "cedula", "tipo": "string", "descripcion": "...", '
                  '"requerido": true, "pregunta_sugerida": "¿Me das tu cédula?"}'
    )
    ubicacion_params = models.CharField(
        max_length=10, choices=UBICACION_PARAMS_CHOICES, default='query',
        verbose_name='Ubicación de parámetros',
    )
    plantilla_respuesta = models.TextField(
        blank=True, default='', verbose_name='Plantilla Jinja de respuesta (opcional)',
        help_text='Si se define, el LLM verá el resultado formateado. Ej: '
                  '"Tu saldo es ${{monto}} al {{fecha}}". Vacío = el LLM recibe el JSON crudo.'
    )
    timeout = models.PositiveIntegerField(
        default=10, verbose_name='Timeout (segundos)',
        help_text='Tiempo máximo de espera. Máximo permitido: 30s.'
    )
    activo = models.BooleanField(default=True, verbose_name='Activa')
    funcion_codigo = models.CharField(
        max_length=64, blank=True, default='', verbose_name='Función interna',
        help_text='Si se llena, en vez de hacer HTTP la herramienta ejecuta la función '
                  'registrada en crm.funciones_chatbot.FUNCIONES_REGISTRADAS con ese '
                  'código (ej: "cotizar_am", "cotizar_aria"). El LLM le pasa los kwargs '
                  'como `variables`. URL/headers se ignoran. Equivale al nodo `llamada_funcion` '
                  'de los flujos tradicionales.'
    )

    class Meta:
        verbose_name = 'Herramienta de Agente'
        verbose_name_plural = 'Herramientas de Agentes'
        ordering = ['agente', 'nombre']
        constraints = [
            models.UniqueConstraint(fields=['agente', 'nombre'], name='uniq_herramienta_nombre_por_agente'),
        ]

    def __str__(self):
        return f"{self.agente.nombre} — {self.nombre}"

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.timeout and self.timeout > 30:
            raise ValidationError({'timeout': 'El timeout máximo permitido es 30 segundos.'})
        if not isinstance(self.parametros, list):
            raise ValidationError({'parametros': 'Debe ser una lista de objetos.'})
        for idx, p in enumerate(self.parametros):
            if not isinstance(p, dict):
                raise ValidationError({'parametros': f'El parámetro #{idx+1} debe ser un objeto.'})
            if not p.get('nombre'):
                raise ValidationError({'parametros': f'El parámetro #{idx+1} no tiene nombre.'})
            if p.get('tipo') not in dict(TIPO_PARAM_CHOICES):
                raise ValidationError({'parametros': f'Tipo inválido en parámetro "{p.get("nombre")}".'})


class LogHerramientaAgente(models.Model):
    """
    Auditoría de cada invocación de una HerramientaAgente — crítico para
    depurar cuando el cliente configura una URL/params mal.
    """
    herramienta = models.ForeignKey(
        HerramientaAgente, on_delete=models.CASCADE, related_name='logs',
        verbose_name='Herramienta',
    )
    conversacion = models.ForeignKey(
        'whatsapp.ConversacionWhatsApp', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='logs_herramienta', verbose_name='Conversación',
    )
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    request_url = models.TextField(blank=True, default='')
    request_params = models.JSONField(default=dict, blank=True)
    response_status = models.IntegerField(default=0, verbose_name='Código HTTP')
    response_body = models.TextField(blank=True, default='', verbose_name='Respuesta (truncada)')
    duracion_ms = models.PositiveIntegerField(default=0, verbose_name='Duración (ms)')
    exito = models.BooleanField(default=False)
    error_mensaje = models.TextField(blank=True, default='')

    class Meta:
        verbose_name = 'Log de herramienta'
        verbose_name_plural = 'Logs de herramientas'
        ordering = ['-fecha']
        indexes = [models.Index(fields=['herramienta', '-fecha'])]

    def __str__(self):
        estado = 'OK' if self.exito else 'ERR'
        return f"[{estado}] {self.herramienta.nombre} ({self.response_status}) @ {self.fecha:%Y-%m-%d %H:%M}"


# ─── Preguntas Frecuentes curables por agente ──────────────────────────────

FAQ_ORIGEN_CHOICES = (
    ('manual',       'Ingresada manualmente'),
    ('auditor',      'Sugerida por auditor IA'),
    ('conversacion', 'Aprendida de conversación'),
    ('feedback',     'Corrección de agente humano'),
)

FAQ_ESTADO_CHOICES = (
    ('pendiente',    'Pendiente de revisión'),
    ('aprobada',     'Aprobada (activa)'),
    ('desactivada',  'Desactivada'),
)


class FaqAgente(ModeloBase):
    """
    Pregunta/respuesta curada que complementa el entrenamiento del agente.

    Las top-N (por `prioridad`) en estado `aprobada` se inyectan literal en el
    prompt de cada respuesta. Las demás quedan disponibles vía búsqueda FAISS
    al agregarlas al vectorstore cuando se aprueban.
    """
    agente = models.ForeignKey(
        AgentesIA, on_delete=models.CASCADE, related_name='faqs',
        verbose_name='Agente',
    )
    pregunta = models.TextField('Pregunta')
    respuesta = models.TextField('Respuesta')
    origen = models.CharField(max_length=15, choices=FAQ_ORIGEN_CHOICES, default='manual')
    estado = models.CharField(max_length=15, choices=FAQ_ESTADO_CHOICES, default='pendiente')
    prioridad = models.PositiveSmallIntegerField(
        default=0, verbose_name='Prioridad',
        help_text='Mayor = aparece antes en el prompt. Solo afecta las top-N del prompt.'
    )
    hits = models.PositiveIntegerField(default=0, verbose_name='Veces usada')
    conversacion_origen = models.ForeignKey(
        'whatsapp.ConversacionWhatsApp', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='faqs_generadas',
        verbose_name='Conversación de origen',
    )
    mensaje_origen = models.ForeignKey(
        'whatsapp.MensajeWhatsApp', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='faqs_generadas',
        verbose_name='Mensaje de origen',
    )
    auditoria_origen = models.ForeignKey(
        AuditoriaAgenteIA, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='faqs_generadas',
        verbose_name='Auditoría de origen',
    )
    embebido_en_faiss = models.BooleanField(
        default=False,
        help_text='True si esta FAQ ya fue indexada en el vectorstore del agente.'
    )
    fecha_aprobacion = models.DateTimeField('Fecha de aprobación', null=True, blank=True)
    usuario_aprobacion = models.ForeignKey(
        'autenticacion.Usuario', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='faqs_aprobadas',
        verbose_name='Aprobada por',
    )

    class Meta:
        verbose_name = 'FAQ de Agente'
        verbose_name_plural = 'FAQs de Agentes'
        ordering = ['-prioridad', '-fecha_registro']
        indexes = [
            models.Index(fields=['agente', 'estado']),
            models.Index(fields=['agente', '-prioridad']),
        ]

    def __str__(self):
        return f"[{self.get_estado_display()}] {self.pregunta[:60]}"


CLIENTE_SEXO_CHOICES = (
    ('M', 'Masculino'),
    ('F', 'Femenino'),
    ('',  'No especificado'),
)


class Cliente(ModeloBase):
    cedula = models.CharField('Cédula / Identificación', max_length=20, unique=True)
    nombres = models.CharField('Nombres', max_length=150, blank=True, default='')
    apellidos = models.CharField('Apellidos', max_length=150, blank=True, default='')
    email = models.EmailField('Email', blank=True, default='')
    telefono = models.CharField('Teléfono', max_length=30, blank=True, default='')
    ciudad = models.CharField('Ciudad', max_length=120, blank=True, default='')
    edad = models.PositiveSmallIntegerField('Edad', null=True, blank=True)
    fecha_nacimiento = models.DateField('Fecha de nacimiento', null=True, blank=True)
    sexo = models.CharField('Sexo', max_length=1, choices=CLIENTE_SEXO_CHOICES, blank=True, default='')
    notas = models.TextField('Notas', blank=True, default='')

    contacto_origen = models.ForeignKey(
        'whatsapp.Contacto', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='clientes_originados',
        verbose_name='Contacto de origen',
    )
    conversacion_origen = models.ForeignKey(
        'whatsapp.ConversacionWhatsApp', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='clientes_originados',
        verbose_name='Conversación de origen',
    )
    sesion_origen = models.ForeignKey(
        'whatsapp.SesionWhatsApp', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='clientes_originados',
        verbose_name='Sesión de origen',
    )
    departamento_origen = models.ForeignKey(
        'crm.DepartamentoChatBot', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='clientes_originados',
        verbose_name='Departamento (chatbot) de origen',
    )
    canal_origen = models.CharField(
        'Canal de origen', max_length=30, blank=True, default='chatbot',
        help_text='chatbot · cotizador · agenda · manual',
    )

    fecha_ultima_interaccion = models.DateTimeField(
        'Última interacción', null=True, blank=True,
    )

    class Meta:
        verbose_name = 'Cliente'
        verbose_name_plural = 'Clientes'
        ordering = ['-fecha_registro']
        indexes = [
            models.Index(fields=['cedula']),
            models.Index(fields=['contacto_origen']),
            models.Index(fields=['departamento_origen']),
        ]

    def __str__(self):
        full = f'{self.nombres} {self.apellidos}'.strip()
        return f'{self.cedula} · {full}' if full else self.cedula

    @property
    def edad_actual(self):
        """Edad calculada en vivo a partir de la fecha de nacimiento. Si no hay
        fecha, cae al valor `edad` capturado. Es el valor que se muestra en
        listados/fichas (no envejece estancado)."""
        from datetime import date as _date
        if self.fecha_nacimiento:
            hoy = _date.today()
            fn = self.fecha_nacimiento
            return hoy.year - fn.year - ((hoy.month, hoy.day) < (fn.month, fn.day))
        return self.edad

    def save(self, *args, **kwargs):
        """Deriva `fecha_nacimiento` desde `edad` cuando solo viaja la edad
        (caso típico del chatbot/alta manual: pedimos edad, no fecha). Así la
        edad mostrada queda siempre calculada desde una fecha real."""
        from datetime import date as _date, timedelta as _timedelta
        if not self.fecha_nacimiento and self.edad is not None and int(self.edad) >= 0:
            hoy = _date.today()
            try:
                self.fecha_nacimiento = hoy.replace(year=hoy.year - int(self.edad))
            except ValueError:
                self.fecha_nacimiento = hoy - _timedelta(days=int(self.edad) * 365)
            uf = kwargs.get('update_fields')
            if uf is not None and 'fecha_nacimiento' not in uf:
                kwargs['update_fields'] = list(uf) + ['fecha_nacimiento']
        super().save(*args, **kwargs)


class ClienteOrigen(ModeloBase):
    """Cada CONVERSACIÓN distinta desde la que se registró/atendió a un Cliente.

    Un mismo cliente (cédula) puede originarse de varias conversaciones (4-5),
    posiblemente desde distintos números/sesiones. Guardamos 1 fila por
    (cliente, conversación) — así se ven TODAS las conversaciones de origen, cada
    una con su número/sesión. Si la misma conversación vuelve a registrarlo, se
    incrementa `veces`.
    """
    cliente = models.ForeignKey(
        Cliente, on_delete=models.CASCADE, related_name='origenes',
        verbose_name='Cliente',
    )
    numero = models.CharField('Número de origen', max_length=50, blank=True, default='')
    contacto = models.ForeignKey(
        'whatsapp.Contacto', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='Contacto',
    )
    conversacion = models.ForeignKey(
        'whatsapp.ConversacionWhatsApp', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='Conversación',
    )
    sesion = models.ForeignKey(
        'whatsapp.SesionWhatsApp', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='Sesión',
    )
    departamento = models.ForeignKey(
        'crm.DepartamentoChatBot', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='Departamento',
    )
    canal = models.CharField('Canal', max_length=30, blank=True, default='chatbot')
    veces = models.PositiveIntegerField('Veces que escribió', default=1)
    fecha_ultima = models.DateTimeField('Última vez', null=True, blank=True)

    class Meta:
        verbose_name = 'Origen de cliente'
        verbose_name_plural = 'Orígenes de cliente'
        ordering = ['-fecha_ultima']
        constraints = [
            models.UniqueConstraint(
                fields=['cliente', 'conversacion'],
                name='uniq_cliente_origen_conv',
            ),
        ]

    def __str__(self):
        return f'{self.cliente_id} · {self.numero or "?"}'


CANALES_NOTIF_ASIGNACION = (
    ('interna', 'Notificación interna'),
    ('correo', 'Correo'),
    ('whatsapp', 'WhatsApp'),
)


class LogNotificacionAsignacion(ModeloBase):
    """Trazabilidad de cada aviso enviado al asesor cuando se le asigna una
    conversación (interna/correo/WhatsApp). Un registro por canal e intento,
    con éxito o detalle del fallo — permite auditar si el asesor fue avisado."""
    conversacion = models.ForeignKey(
        'whatsapp.ConversacionWhatsApp', on_delete=models.CASCADE,
        related_name='logs_notificacion_asignacion', verbose_name='Conversación',
    )
    agente = models.ForeignKey(
        'autenticacion.Usuario', on_delete=models.CASCADE,
        related_name='logs_notificacion_asignacion', verbose_name='Agente',
    )
    canal = models.CharField('Canal', max_length=12, choices=CANALES_NOTIF_ASIGNACION)
    motivo = models.CharField('Motivo', max_length=30, blank=True, default='')
    destino = models.CharField('Destino', max_length=200, blank=True, default='')
    exito = models.BooleanField('Éxito', default=False)
    detalle = models.TextField('Detalle', blank=True, default='')

    class Meta:
        verbose_name = 'Log de notificación de asignación'
        verbose_name_plural = 'Logs de notificación de asignación'
        ordering = ['-fecha_registro']
        indexes = [
            models.Index(fields=['conversacion']),
            models.Index(fields=['agente']),
        ]

    def __str__(self):
        return f'Conv #{self.conversacion_id} → {self.agente_id} [{self.canal}] {"✓" if self.exito else "✗"}'


RAG_FUENTE_TIPOS = (
    (1, 'Enlace'),
    (2, 'Archivo'),
    (3, 'Texto'),
)

RAG_FUENTE_ESTADOS = (
    ('pendiente', 'Pendiente'),
    ('indexado', 'Indexado'),
    ('error', 'Error'),
)


class RagColeccion(ModeloBase):
    """Colección de conocimiento RAG independiente del agente.

    Fase 1 (almacenamiento): el operador crea la colección, sube fuentes y las
    indexa a un FAISS propio (`media/vectorstores/rag_col_<id>/`). Una colección
    puede asociarse a una o varias sesiones WhatsApp
    (`SesionWhatsApp.rag_coleccion`) — el consumo en el chat llega en fase 2.
    """
    perfil = models.ForeignKey(
        PerfilNegocioIA, on_delete=models.CASCADE,
        related_name='rag_colecciones', verbose_name='Perfil de negocio',
    )
    nombre = models.CharField('Nombre', max_length=150)
    descripcion = models.TextField('Descripción', blank=True, default='')
    apikey = models.ForeignKey(
        'crm.ApiKeyIA', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='rag_colecciones', verbose_name='API Key para embeddings',
        help_text='Si está vacía se usa la primera API Key activa del perfil.',
    )
    vectorstore_path = models.CharField('Ruta del índice FAISS', max_length=1000, blank=True, default='')
    total_chunks = models.PositiveIntegerField('Chunks indexados', default=0)
    ultima_indexacion = models.DateTimeField('Última indexación', null=True, blank=True)

    class Meta:
        verbose_name = 'Colección RAG'
        verbose_name_plural = 'Colecciones RAG'
        ordering = ['-fecha_registro']

    def __str__(self):
        return self.nombre

    def ruta_indice(self):
        import os
        from django.conf import settings
        return os.path.join(settings.MEDIA_ROOT, 'vectorstores', f'rag_col_{self.id}')

    def fuentes_activas(self):
        return self.fuentes.filter(status=True)

    def fuentes_pendientes(self):
        return self.fuentes.filter(status=True, estado='pendiente')

    def apikey_efectiva(self):
        if self.apikey and self.apikey.estado:
            return self.apikey
        return ApiKeyIA.objects.filter(
            perfil=self.perfil, estado=True, status=True,
        ).exclude(descripcion='').first()


class RagFuente(ModeloBase):
    """Una fuente de conocimiento dentro de una colección RAG:
    enlace, archivo (Tika/OCR) o texto pegado."""
    coleccion = models.ForeignKey(
        RagColeccion, on_delete=models.CASCADE,
        related_name='fuentes', verbose_name='Colección',
    )
    tipo = models.PositiveSmallIntegerField('Tipo', choices=RAG_FUENTE_TIPOS, default=2)
    titulo = models.CharField('Título', max_length=200, blank=True, default='')
    enlace = models.URLField('Enlace', max_length=600, blank=True, default='')
    archivo = models.FileField(
        upload_to='rag_colecciones/', blank=True, null=True, verbose_name='Archivo',
        validators=[FileExtensionValidator([
            'pdf', 'csv', 'json', 'xlsx', 'txt', 'md',
            'doc', 'docx', 'ppt', 'pptx', 'odt', 'odp', 'ods', 'rtf', 'epub', 'html', 'htm',
            'png', 'jpg', 'jpeg', 'tif', 'tiff', 'bmp', 'webp',
        ]), FileMaxSizeInMbValidator(10)],
    )
    texto = models.TextField('Texto', blank=True, default='')
    estado = models.CharField('Estado', max_length=12, choices=RAG_FUENTE_ESTADOS, default='pendiente')
    error_detalle = models.TextField('Detalle del error', blank=True, default='')
    chunks = models.PositiveIntegerField('Chunks generados', default=0)

    class Meta:
        verbose_name = 'Fuente RAG'
        verbose_name_plural = 'Fuentes RAG'
        ordering = ['-fecha_registro']

    def __str__(self):
        return self.titulo or f'Fuente #{self.id}'

    def nombre_visible(self):
        if self.titulo:
            return self.titulo
        if self.tipo == 2 and self.archivo:
            import os
            return os.path.basename(self.archivo.name)
        if self.tipo == 1:
            return self.enlace[:80]
        return (self.texto or '')[:60] or f'Fuente #{self.id}'


class PermisosCRM(models.Model):
    """Modelo sin tabla (managed=False) que actúa como contenedor de permisos
    especiales del CRM asignables por usuario desde el módulo administrativo
    de Usuarios (modal "Permisos especiales")."""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = [
            ('puede_ver_citas_all', 'Puede ver todas las citas de la agenda'),
        ]


# Equipos de marca: bases de especialistas de IA que cada marca hereda y ajusta (lote A, diseño en
# propuestas/equipos_de_marca.md, documentación en .ai/docs/equipos_marca.md). Las bases las edita solo el
# administrador de la plataforma; la marca guarda su guía de voz y unos pocos ajustes por especialista, así un cambio de
# la base le llega en vivo sin pisar lo que ya personalizó.
class EquipoMarca(ModeloBase):
    ESTADOS = (('borrador', 'Borrador'), ('publicada', 'Publicada'))
    nombre = models.CharField(max_length=150, verbose_name='Nombre')
    descripcion = models.TextField(blank=True, default='', verbose_name='Descripción')
    icono = models.CharField(max_length=40, default='fa fa-people-group', verbose_name='Icono')
    estado = models.CharField(max_length=10, choices=ESTADOS, default='borrador', verbose_name='Estado')
    predeterminada = models.BooleanField(
        default=False, verbose_name='Predeterminada', help_text='La reciben las marcas que aún no tienen un equipo.')
    version = models.PositiveIntegerField(default=1, verbose_name='Versión')
    instrucciones = models.TextField(
        blank=True, default='', verbose_name='Identidad y reglas de la base',
        help_text='Se suma al mensaje de cada especialista de todas las marcas que usan la base. Hasta 4.000 caracteres.')

    class Meta:
        verbose_name = 'Equipo de marca'
        verbose_name_plural = 'Equipos de marca'
        constraints = [
            models.UniqueConstraint(fields=['predeterminada'], condition=models.Q(predeterminada=True, status=True),
                                    name='equipo_marca_una_predet'),
        ]

    def __str__(self):
        return f'{self.nombre} v{self.version}'


class ExpertoMarca(ModeloBase):
    TIPOS = (('texto', 'Texto'), ('imagen', 'Imagen'))
    DETALLES = (('breve', 'Breve'), ('normal', 'Normal'), ('detallado', 'Detallado'))
    ESTILOS = (('preciso', 'Preciso'), ('equilibrado', 'Equilibrado'), ('creativo', 'Creativo'))
    equipo = models.ForeignKey(EquipoMarca, on_delete=models.CASCADE, related_name='expertos')
    rol = models.SlugField(max_length=40, verbose_name='Rol')
    orden = models.PositiveSmallIntegerField(default=0)
    activo = models.BooleanField(default=True, verbose_name='Activo')
    nombre = models.CharField(max_length=40, verbose_name='Nombre')
    cargo = models.CharField(max_length=80, verbose_name='Cargo que encarna')
    icono = models.CharField(max_length=40, default='fa fa-user', verbose_name='Icono')
    resumen_salida = models.CharField(max_length=80, blank=True, default='', verbose_name='Qué entrega, en pocas palabras')
    personalidad = models.TextField(blank=True, default='', verbose_name='Personalidad y estilo')
    proposito = models.TextField(blank=True, default='', verbose_name='Propósito')
    limites = models.TextField(blank=True, default='', verbose_name='Qué no puede hacer')
    estructura_salida = models.TextField(blank=True, default='', verbose_name='Estructura de la respuesta')
    nivel_detalle = models.CharField(max_length=10, choices=DETALLES, default='normal', verbose_name='Nivel de detalle')
    estilo = models.CharField(max_length=12, choices=ESTILOS, default='equilibrado', verbose_name='Estilo de generación')
    ejemplos = models.JSONField(default=list, blank=True, verbose_name='Ejemplos')
    tipo_modelo = models.CharField(max_length=10, choices=TIPOS, default='texto', verbose_name='Tipo de modelo')
    modelo = models.CharField(max_length=100, blank=True, default='', verbose_name='Modelo')
    apikey = models.ForeignKey(ApiKeyIA, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                               verbose_name='Clave de IA')
    apikey_refina = models.ForeignKey(ApiKeyIA, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                      verbose_name='Clave de respaldo')
    prompt_completo = models.TextField(blank=True, default='', verbose_name='Mensaje completo (avanzado)')

    class Meta:
        verbose_name = 'Especialista de marca'
        verbose_name_plural = 'Especialistas de marca'
        ordering = ['orden', 'id']
        constraints = [
            models.UniqueConstraint(fields=['equipo', 'rol'], condition=models.Q(status=True),
                                    name='experto_marca_rol_unico'),
        ]

    def __str__(self):
        return f'{self.nombre} · {self.cargo}'


class MarcaEquipo(ModeloBase):
    """El equipo que usa una marca (`PerfilNegocioIA`) y su guía de voz."""
    perfil = models.ForeignKey(PerfilNegocioIA, on_delete=models.CASCADE, related_name='equipos_marca')
    marca = models.ForeignKey(Marca, on_delete=models.CASCADE, null=True, blank=True, related_name='equipos',
                              verbose_name='Marca', help_text='Vacío: es la voz de la marca por defecto del cliente.')
    equipo = models.ForeignKey(EquipoMarca, on_delete=models.PROTECT, related_name='marcas')
    version_vista = models.PositiveIntegerField(default=0, verbose_name='Última versión de la base que vio la marca')
    tono = models.CharField(max_length=60, blank=True, default='', verbose_name='Tono')
    palabras_si = models.TextField(blank=True, default='', verbose_name='Palabras que sí usamos')
    palabras_no = models.TextField(blank=True, default='', verbose_name='Palabras que no usamos')
    hashtags = models.CharField(max_length=300, blank=True, default='', verbose_name='Hashtags de la marca')
    cierre = models.CharField(max_length=200, blank=True, default='', verbose_name='Cierre habitual')
    usar_emojis = models.BooleanField(default=True, verbose_name='Usar emojis con moderación')
    idioma = models.CharField(max_length=40, blank=True, default='Español', verbose_name='Idioma')
    preferencias = models.JSONField(
        default=dict, blank=True, verbose_name='Preferencias de la marca',
        help_text='Cómo escribe sus publicaciones, su video y sus imágenes: {"publicaciones": {...}, "video": {...}, "imagenes": {...}}.')

    class Meta:
        verbose_name = 'Equipo de una marca'
        verbose_name_plural = 'Equipos de las marcas'
        constraints = [
            models.UniqueConstraint(fields=['perfil'], condition=models.Q(status=True, marca__isnull=True),
                                    name='marca_equipo_un_perfil'),
            models.UniqueConstraint(fields=['marca'], condition=models.Q(status=True), name='marca_equipo_una_marca'),
        ]

    def __str__(self):
        return f'{self.perfil_id} · {self.equipo_id}'


class AjusteExpertoMarca(ModeloBase):
    marca_equipo = models.ForeignKey(MarcaEquipo, on_delete=models.CASCADE, related_name='ajustes')
    rol = models.SlugField(max_length=40)
    activo = models.BooleanField(default=True)
    nivel_detalle = models.CharField(max_length=10, blank=True, default='', choices=ExpertoMarca.DETALLES,
                                     help_text='Vacío = el de la base.')
    instrucciones_extra = models.TextField(blank=True, default='')
    extras = models.JSONField(default=dict, blank=True,
                              help_text='Lo que la marca suma al especialista: {"personalidad", "limites", "ejemplos"}.')

    class Meta:
        verbose_name = 'Ajuste de especialista'
        verbose_name_plural = 'Ajustes de especialistas'
        constraints = [
            models.UniqueConstraint(fields=['marca_equipo', 'rol'], condition=models.Q(status=True),
                                    name='ajuste_experto_marca_unico'),
        ]

    def __str__(self):
        return f'{self.marca_equipo_id} · {self.rol}'


class RevisionEquipoMarca(ModeloBase):
    """Foto del equipo antes de un cambio, para deshacerlo. Se guardan las últimas 15 de cada equipo."""
    equipo = models.ForeignKey(EquipoMarca, on_delete=models.CASCADE, related_name='revisiones')
    snapshot = models.JSONField(default=dict)
    nota = models.CharField(max_length=200, blank=True, default='')

    class Meta:
        verbose_name = 'Revisión de equipo de marca'
        verbose_name_plural = 'Revisiones de equipos de marca'
        ordering = ['-id']

    def __str__(self):
        return f'{self.equipo_id} · {self.nota}'


# ----------------------------------------------------------------------------------------------------------------
# Constructor con IA (lote C1). Ver .ai/docs/constructor_ia.md
# ----------------------------------------------------------------------------------------------------------------

RUBROS_CONSTRUCTOR = (('restaurante', 'Restaurante'), ('clinica', 'Clínica'), ('tienda', 'Tienda'),
                      ('servicios', 'Servicios'), ('educacion', 'Educación'), ('otro', 'Otro'))
PARTES_CONSTRUCTOR = (('ventas', 'Ventas'), ('etiquetas', 'Etiquetas'), ('respuestas', 'Respuestas'), ('bot', 'Bot'),
                      ('automatizaciones', 'Automatizaciones'), ('marca', 'Marca'), ('contenido', 'Contenido'),
                      ('agentes', 'Agentes de contenido'))


class PaqueteConstructor(ModeloBase):
    """Borrador completo del Constructor con IA para un cliente: lo que se propone, se aplica y se deshace junto."""
    perfil = models.ForeignKey(PerfilNegocioIA, on_delete=models.CASCADE, related_name='paquetes_constructor')
    solicitante = models.ForeignKey(Usuario, on_delete=models.PROTECT, related_name='+')
    rubro = models.CharField(max_length=20, choices=RUBROS_CONSTRUCTOR)
    fuente = models.CharField(max_length=12, choices=(('texto', 'Texto'), ('entrevista', 'Entrevista'),
                                                      ('sitio', 'Sitio web'), ('instagram', 'Instagram'),
                                                      ('plantilla', 'Solo la plantilla')))
    entrada = models.JSONField(default=dict, blank=True)
    estado = models.CharField(max_length=12, default='borrador', db_index=True,
                              choices=(('borrador', 'Borrador'), ('aplicado', 'Aplicado'), ('deshecho', 'Deshecho'),
                                       ('descartado', 'Descartado')))
    aplicado_en = models.DateTimeField(null=True, blank=True)
    aplicado_por = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    deshecho_en = models.DateTimeField(null=True, blank=True)
    deshecho_por = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    huella = models.CharField(max_length=64, blank=True, default='')

    class Meta:
        verbose_name = 'Paquete del constructor'
        verbose_name_plural = 'Paquetes del constructor'
        indexes = [models.Index(fields=['perfil', 'estado'], name='crm_paqcons_perfil_estado')]

    def __str__(self):
        return f'{self.perfil_id} · {self.rubro} · {self.estado}'


class ElementoConstructor(ModeloBase):
    """Una cosa propuesta por el constructor: qué se crea, cambia, reutiliza o reactiva, y con qué evidencia."""
    paquete = models.ForeignKey(PaqueteConstructor, on_delete=models.CASCADE, related_name='elementos')
    parte = models.CharField(max_length=16, choices=PARTES_CONSTRUCTOR)
    tipo = models.CharField(max_length=30)
    accion = models.CharField(max_length=10, choices=(('crear', 'Crear'), ('cambiar', 'Cambiar'),
                                                      ('reutilizar', 'Reutilizar'), ('reactivar', 'Reactivar')))
    marcado = models.BooleanField(default=True)
    orden = models.PositiveSmallIntegerField(default=0)
    propuesta = models.JSONField(default=dict)
    evidencia = models.JSONField(default=dict, blank=True)
    generacion = models.PositiveSmallIntegerField(default=1)
    objeto_tipo = models.ForeignKey('contenttypes.ContentType', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='+')
    objeto_id = models.PositiveIntegerField(null=True, blank=True)
    valor_anterior = models.JSONField(null=True, blank=True)
    huella_aplicada = models.CharField(max_length=64, blank=True, default='')

    class Meta:
        verbose_name = 'Elemento del constructor'
        verbose_name_plural = 'Elementos del constructor'
        ordering = ['paquete', 'orden', 'id']
        indexes = [models.Index(fields=['paquete', 'parte'], name='crm_elemcons_paq_parte')]

    def __str__(self):
        return f'{self.paquete_id} · {self.parte} · {self.tipo} · {self.accion}'
