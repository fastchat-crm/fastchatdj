"""Bodega de videos (/seguridad/bodega-videos/): videos demo y evidencias para las autorizaciones de cada red.

Lógica sin vista: filtros, sugerencias de permisos, enlace público, nombre de descarga, duración con ffprobe y los
formularios. El archivo vive en media/videos_autorizacion/<32 hex>/ (o donde ya estaba, para los registrados por
`scripts/registrar_videos_existentes.py`) y nginx lo sirve sin sesión: el enlace no se puede adivinar porque la
carpeta es aleatoria. Dar de baja no borra el archivo. Documentación: .ai/docs/bodega_videos.md.
"""
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile

from django import forms
from django.db.models import Q
from django.utils.text import slugify

from seguridad.models import EXTENSIONES_VIDEO_AUTORIZACION, MAXIMO_MB_VIDEO_AUTORIZACION, VideoAutorizacion

logger = logging.getLogger(__name__)

URL_PANTALLA = '/seguridad/bodega-videos/'
TITULO = 'Bodega de videos'
DESCRIPCION = 'Videos y evidencias para las autorizaciones de cada red'
ICONOS_RED = {'meta': 'fab fa-meta', 'tiktok': 'fab fa-tiktok', 'linkedin': 'fab fa-linkedin-in',
              'youtube': 'fab fa-youtube', 'otro': 'fa fa-film'}
ACEPTA = ','.join('.' + extension for extension in EXTENSIONES_VIDEO_AUTORIZACION)
MAXIMO_BYTES = MAXIMO_MB_VIDEO_AUTORIZACION * 1000 * 1024
CAJAS_MP4 = (b'ftyp', b'moov', b'mdat', b'wide', b'free', b'skip')
FIRMA_WEBM = b'\x1a\x45\xdf\xa3'
SEGUNDOS_FFPROBE = 20

ESTADOS_DE_ENVIO = ('listo', 'enviado', 'aprobado')
ESTADOS_REEMPLAZABLES = ('ensayo', 'listo', 'enviado', 'rechazado')
MARCAS_DE_ENSAYO = (
    (re.compile(r'manual\s+clip\s+goes\s+here', re.I), 'un rótulo «MANUAL CLIP GOES HERE» en lugar de un clip real'),
    (re.compile(r'(?<![a-z])rehearsal(?![a-z])', re.I), 'el aviso «[Rehearsal]» o la palabra «Rehearsal»'),
    (re.compile(r'placeholder', re.I), 'un rótulo de relleno («placeholder»)'),
    (re.compile(r'(?<![a-záéíóúñ])ensayo(?![a-záéíóúñ])', re.I), 'la palabra «Ensayo»'),
    (re.compile(r'modo\s*=\s*ensayo', re.I), 'la marca de modo ensayo del grabador'),
)
CAMPOS_REVISADOS = (('titulo', 'el título'), ('descripcion', 'la descripción'), ('guion', 'el guion'),
                    ('nombre_original', 'el nombre del archivo'))
PREFIJO_REEMPLAZA = 'Reemplaza a'
PREFIJO_REEMPLAZADO = 'Reemplazado por'


def marcas_en_texto(texto):
    """Las marcas de ensayo o de rótulo de relleno que tiene un texto, sin repetir y en el orden de la lista."""
    texto = texto or ''
    return [nombre for patron, nombre in MARCAS_DE_ENSAYO if patron.search(texto)]


def textos_del_archivo(ruta):
    """Lo que el archivo dice de sí mismo: etiquetas (título, comentario, descripción) y la pista de subtítulos, si la
    tiene. El grabador deja ahí el modo (`modo=ensayo` o `modo=final`) y todo el texto que se ve en pantalla. Si
    ffprobe no lo puede leer, vacío."""
    if not ruta or not os.path.isfile(ruta):
        return ''
    try:
        salida = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                                 'format_tags:stream=codec_type:stream_tags', '-of', 'json', ruta],
                                capture_output=True, timeout=SEGUNDOS_FFPROBE, check=False)
        datos = json.loads(salida.stdout or b'{}')
    except Exception as ex:
        logger.warning('bodega_videos: no se pudieron leer los metadatos (%s)', type(ex).__name__)
        return ''
    partes = [str(valor) for valor in (datos.get('format', {}).get('tags') or {}).values()]
    flujos = datos.get('streams') or []
    for flujo in flujos:
        partes += [str(valor) for valor in (flujo.get('tags') or {}).values()]
    if any(flujo.get('codec_type') == 'subtitle' for flujo in flujos):
        try:
            subtitulos = subprocess.run(['ffmpeg', '-v', 'error', '-i', ruta, '-map', '0:s:0', '-f', 'srt', '-'],
                                        capture_output=True, timeout=SEGUNDOS_FFPROBE, check=False)
            partes.append(subtitulos.stdout.decode('utf-8', 'replace'))
        except Exception as ex:
            logger.warning('bodega_videos: no se pudieron leer los subtítulos (%s)', type(ex).__name__)
    return '\n'.join(partes)


def textos_de_subida(archivo):
    """textos_del_archivo para un archivo recién subido (en disco o en memoria)."""
    if archivo is None:
        return ''
    ruta = getattr(archivo, 'temporary_file_path', None)
    if ruta:
        return textos_del_archivo(ruta())
    with tempfile.NamedTemporaryFile(suffix='.' + (extension_de(archivo.name) or 'mp4')) as copia:
        archivo.seek(0)
        shutil.copyfileobj(archivo, copia)
        copia.flush()
        archivo.seek(0)
        return textos_del_archivo(copia.name)


def motivos_de_ensayo(datos, textos_archivo=''):
    """Por qué este video no se puede mandar como final, en español; vacío si nada lo delata. `datos` es un dict con
    los campos de CAMPOS_REVISADOS (las notas del revisor no se revisan: pueden contar el rechazo de un ensayo)."""
    motivos = []
    for campo, nombre in CAMPOS_REVISADOS:
        for marca in marcas_en_texto(datos.get(campo)):
            motivos.append(f'{nombre.capitalize()} tiene {marca}.')
    for marca in marcas_en_texto(textos_archivo):
        motivos.append(f'El archivo (metadatos o texto en pantalla) tiene {marca}.')
    return list(dict.fromkeys(motivos))


def mensaje_no_enviable(motivos):
    return ('No se puede pasar a «Listo para enviar», «Enviado» ni «Aprobado» un video de ensayo o con rótulos de '
            'relleno. ' + ' '.join(motivos) + ' Graba el video final con los clips reales y súbelo.')


def ruta_en_disco(video):
    try:
        return video.archivo.path if video.archivo else ''
    except Exception:
        return ''


def nota_fechada(texto, fecha):
    return f'{fecha:%d/%m/%Y} · {texto}'


def lineas_de_reemplazo(notas):
    """Las notas que cuentan a qué video reemplaza este o por cuál fue reemplazado, para la fila de la lista."""
    return [linea.strip() for linea in (notas or '').splitlines()
            if PREFIJO_REEMPLAZA in linea or PREFIJO_REEMPLAZADO in linea]


def sugerencias_permisos():
    """{red: [permisos]} con los que el sistema ya conoce. Si un módulo no carga, esa red queda sin sugerencias."""
    sugerencias = {clave: [] for clave, _ in VideoAutorizacion.REDES}
    fuentes = (('meta', 'seguridad.permisos_meta', 'POR_NOMBRE'), ('tiktok', 'tiktok.oauth', 'PERMISOS'),
               ('linkedin', 'linkedin.oauth', 'PERMISOS'), ('youtube', 'youtube.oauth', 'PERMISOS'))
    for red, modulo, nombre in fuentes:
        try:
            valores = getattr(__import__(modulo, fromlist=[nombre]), nombre)
            sugerencias[red] = [str(valor) for valor in valores]
        except Exception as ex:
            logger.warning('bodega_videos: sin sugerencias de %s (%s)', red, type(ex).__name__)
    return sugerencias


def base_publica(request):
    """https://dominio del sitio según la configuración; si no hay una válida, la del pedido."""
    from seguridad.conexiones import base_publica as configurada
    return configurada() or request.build_absolute_uri('/').rstrip('/')


def enlace_publico(video, base):
    return base.rstrip('/') + video.archivo.url


def extension_de(nombre):
    return os.path.splitext(nombre or '')[1].lower().lstrip('.')


def nombre_descarga(video):
    extension = extension_de(video.archivo.name) or 'mp4'
    return f'{slugify(video.titulo) or "video"}-{video.red}.{extension}'


def peso_legible(peso):
    if not peso:
        return ''
    if peso >= 1024 * 1024:
        return f'{peso / (1024 * 1024):.1f} MB'
    return f'{max(1, round(peso / 1024))} KB'


def duracion_legible(segundos):
    if segundos is None:
        return ''
    return f'{segundos // 60}:{segundos % 60:02d}'


def duracion_de(ruta):
    """Segundos del video según ffprobe, o None si no se puede leer."""
    try:
        salida = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', ruta],
                                capture_output=True, timeout=SEGUNDOS_FFPROBE, check=False)
        return int(round(float(json.loads(salida.stdout or b'{}')['format']['duration'])))
    except Exception as ex:
        logger.warning('bodega_videos: no se pudo leer la duración (%s)', type(ex).__name__)
        return None


def completar_datos_archivo(video, nombre_original=None):
    """Peso, duración y nombre original del archivo ya guardado."""
    if nombre_original is not None:
        video.nombre_original = os.path.basename(nombre_original)[:255]
    try:
        video.peso_bytes = video.archivo.size
    except Exception:
        video.peso_bytes = None
    try:
        video.duracion_seg = duracion_de(video.archivo.path)
    except Exception:
        video.duracion_seg = None


def cabecera_valida(archivo):
    """True si los primeros bytes son de un MP4/MOV o un WebM."""
    try:
        archivo.seek(0)
        cabecera = archivo.read(12)
        archivo.seek(0)
    except Exception:
        return False
    return cabecera[4:8] in CAJAS_MP4 or cabecera[:4] == FIRMA_WEBM


POR_PAGINA = 25


def filtrar(red='', estado='', texto=''):
    videos = VideoAutorizacion.objects.filter(status=True).select_related('usuario_creacion')
    if red in dict(VideoAutorizacion.REDES):
        videos = videos.filter(red=red)
    if estado in dict(VideoAutorizacion.ESTADOS):
        videos = videos.filter(estado=estado)
    texto = (texto or '').strip()[:100]
    if texto:
        videos = videos.filter(Q(titulo__icontains=texto) | Q(permisos__icontains=texto) |
                               Q(descripcion__icontains=texto) | Q(donde_se_usa__icontains=texto))
    return videos


def fila(video, base):
    usuario = video.usuario_creacion
    return {
        'video': video,
        'icono': ICONOS_RED.get(video.red, ICONOS_RED['otro']),
        'permisos': [p.strip() for p in (video.permisos or '').split(',') if p.strip()],
        'enlace': enlace_publico(video, base),
        'descarga': nombre_descarga(video),
        'peso': peso_legible(video.peso_bytes),
        'duracion': duracion_legible(video.duracion_seg),
        'subio': (usuario.get_full_name() or usuario.username) if usuario else 'Script de carga',
        'tipo': 'video/webm' if extension_de(video.archivo.name) == 'webm' else 'video/mp4',
        'reemplazos': lineas_de_reemplazo(video.notas_revisor),
    }


class _Campos(forms.ModelForm):
    class Meta:
        model = VideoAutorizacion
        fields = ('titulo', 'red', 'permisos', 'descripcion', 'estado', 'donde_se_usa', 'guion', 'notas_revisor')
        widgets = {
            'titulo': forms.TextInput(attrs={'class': 'form-control', 'maxlength': 200}),
            'red': forms.Select(attrs={'class': 'form-select'}),
            'permisos': forms.TextInput(attrs={'class': 'form-control', 'list': 'bv-lista-permisos',
                                               'placeholder': 'whatsapp_business_messaging, pages_manage_posts'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3,
                                                 'placeholder': 'Qué muestra el video y qué permiso demuestra'}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
            'donde_se_usa': forms.TextInput(attrs={'class': 'form-control',
                                                   'placeholder': 'TikTok › App review › Demo video'}),
            'guion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3,
                                           'placeholder': 'Los pasos que se grabaron, uno por línea'}),
            'notas_revisor': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    reemplaza_a = forms.ModelChoiceField(
        queryset=VideoAutorizacion.objects.none(), required=False, label='Reemplaza a',
        empty_label='Ninguno', widget=forms.Select(attrs={'class': 'form-select'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        candidatos = VideoAutorizacion.objects.filter(status=True, estado__in=ESTADOS_REEMPLAZABLES)
        if self.instance.pk:
            candidatos = candidatos.exclude(pk=self.instance.pk)
        self.fields['reemplaza_a'].queryset = candidatos.order_by('red', 'titulo')
        self.fields['reemplaza_a'].label_from_instance = (
            lambda video: f'{video.get_red_display()} · {video.titulo} ({video.get_estado_display()})')

    def clean_permisos(self):
        partes = [p.strip() for p in (self.cleaned_data.get('permisos') or '').replace('\n', ',').split(',')]
        return ', '.join(dict.fromkeys(p for p in partes if p))[:500]

    def clean(self):
        """Un ensayo nunca pasa a un estado de envío: se revisa en el servidor al cambiar de estado, al cambiar los
        textos y al subir el archivo, con los campos y con lo que el archivo dice de sí mismo."""
        datos = super().clean()
        estado = datos.get('estado')
        archivo = datos.get('archivo')
        anterior = self.instance.estado if self.instance.pk else None
        textos_cambiados = any(campo in self.changed_data for campo, _ in CAMPOS_REVISADOS)
        if estado in ESTADOS_DE_ENVIO and (estado != anterior or archivo or textos_cambiados):
            revisados = {campo: datos.get(campo, getattr(self.instance, campo, '')) for campo, _ in CAMPOS_REVISADOS}
            if archivo:
                revisados['nombre_original'] = archivo.name
                textos = textos_de_subida(archivo)
            else:
                textos = textos_del_archivo(ruta_en_disco(self.instance))
            motivos = motivos_de_ensayo(revisados, textos)
            if motivos:
                self.add_error('estado', mensaje_no_enviable(motivos))
        reemplazado = datos.get('reemplaza_a')
        if reemplazado is not None and datos.get('red') and reemplazado.red != datos.get('red'):
            self.add_error('reemplaza_a', 'Elige un video de la misma red.')
        return datos


def _validar_cabecera(form):
    archivo = form.cleaned_data.get('archivo')
    if archivo and not form.errors.get('archivo') and not cabecera_valida(archivo):
        form.add_error('archivo', 'El archivo no parece un video MP4, MOV o WebM.')


class EdicionForm(_Campos):
    pass


class SubidaForm(_Campos):
    class Meta(_Campos.Meta):
        fields = _Campos.Meta.fields + ('archivo',)
        widgets = dict(_Campos.Meta.widgets, archivo=forms.FileInput(attrs={'class': 'form-control',
                                                                                     'accept': ACEPTA}))

    def _post_clean(self):
        super()._post_clean()
        _validar_cabecera(self)


class ReemplazoForm(forms.ModelForm):
    class Meta:
        model = VideoAutorizacion
        fields = ('archivo',)
        widgets = {'archivo': forms.FileInput(attrs={'class': 'form-control', 'accept': ACEPTA})}

    def _post_clean(self):
        super()._post_clean()
        _validar_cabecera(self)
        archivo = self.cleaned_data.get('archivo')
        if archivo and not self.errors.get('archivo') and self.instance.estado in ESTADOS_DE_ENVIO:
            revisados = {campo: getattr(self.instance, campo, '') for campo, _ in CAMPOS_REVISADOS}
            revisados['nombre_original'] = archivo.name
            motivos = motivos_de_ensayo(revisados, textos_de_subida(archivo))
            if motivos:
                self.add_error('archivo', mensaje_no_enviable(motivos))
