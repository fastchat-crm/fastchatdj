"""Bodega de videos (/seguridad/bodega-videos/): videos demo y evidencias para las autorizaciones de cada red.

Lógica sin vista: filtros, sugerencias de permisos, enlace público, nombre de descarga, duración con ffprobe y los
formularios. El archivo vive en media/videos_autorizacion/<32 hex>/ (o donde ya estaba, para los registrados por
`scripts/registrar_videos_existentes.py`) y nginx lo sirve sin sesión: el enlace no se puede adivinar porque la
carpeta es aleatoria. Dar de baja no borra el archivo. Documentación: .ai/docs/bodega_videos.md.
"""
import json
import logging
import os
import subprocess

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

    def clean_permisos(self):
        partes = [p.strip() for p in (self.cleaned_data.get('permisos') or '').replace('\n', ',').split(',')]
        return ', '.join(dict.fromkeys(p for p in partes if p))[:500]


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
