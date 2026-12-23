"""Planificador de contenido (Contenido › Planificador, `/publicaciones/planificador/`): reglas de la pieza.

Alcance por cuentas, cuentas destino, quién aprueba, revisión antes de publicar, huella de lo aprobado, tolerancia,
conversión de la imagen a JPEG y los cambios de estado que se hacen desde la pantalla. La publicación la hace
`whatsapp/planificador_publicar.py` (cron cada 5 minutos). Ver .ai/docs/planificador_contenido.md.

Alcance: una pieza se ve y se toca solo si TODAS sus cuentas destino son del usuario (dueño o miembro activo,
`sesiones_propias`, también pausadas o eliminadas); si no, responde igual que una inexistente. Los destinos nuevos
solo pueden ir a cuentas de Instagram o Facebook que el usuario ve (`sesiones_visibles`). Aprobar y reintentar exigen vista
completa (dueño, supervisor o superusuario) en cada cuenta destino; editar, devolver a borrador o descartar una pieza
ya aprobada también (`puede_tocar`); un borrador lo cambia quien lo creó o quien aprueba.

Tipos: publicación (feed) e historia con imagen, en Instagram y Facebook. De una historia solo sale la imagen (vertical
9:16 recomendada): el texto y el enlace se guardan en la pieza, pero no se publican. Documentación oficial de Meta:
https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media ("Story Image
Specifications": JPEG, 8 MB, "We recommended 9:16 to avoid cropping or blank space"; no se publican stickers de enlace)
y https://developers.facebook.com/docs/page-stories-api (`photo_stories` solo recibe `photo_id`).

Carrusel: de 2 a 10 imágenes JPG o PNG (`MedioPublicacion`, en orden) con el texto, en Instagram (contenedores hijos
`is_carousel_item` y uno `CAROUSEL`) y Facebook (fotos sin publicar en `attached_media` de `/feed`). Instagram recorta
todas a la proporción de la primera: para Instagram todas deben tener la misma, dentro de 4:5 a 1.91:1. Documentación:
https://developers.facebook.com/docs/instagram-platform/content-publishing#carousel-posts y
https://developers.facebook.com/docs/graph-api/reference/page/feed/

Reel, dos orígenes (`origen_reel` del formulario; en la pieza se deduce: con `video_subido` es subido):
  - Subido: el video vertical propio de la persona (`video_subido`, MP4 o MOV, 9:16 de al menos 540 × 960, de 3 a 90 s,
    hasta 90 MB, el tope de subida del sitio; Meta acepta 100 MB). No se arma ni gasta el cupo de reels del mes.
  - Armado: de 3 a 5 imágenes (`MedioPublicacion`, en orden: una por escena), gancho, 2 o 3 frases, cierre y la música
    que sube el cliente (MP3 o M4A, con la casilla de derechos). Se arma en la cola (`whatsapp/reel_cola.py`) con tope
    de reels por mes y por cliente y se revisa con su vista previa por fotogramas.
Con el video listo (`video_de_reel`: el armado o el subido; 3 a 90 s, 9:16, hasta 100 MB), se aprueba y sale como reel
en Instagram (contenedor `media_type=REELS`) y en Facebook (`/{page_id}/video_reels`):
https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media y
https://developers.facebook.com/docs/video-api/guides/reels-publishing

Video: el video que sube la persona (`video_subido`, MP4, MOV o WebM, hasta 90 MB y de 3 s a 10 min) con las opciones
de TikTok que eligió (`opciones_red['tiktok']`), validadas contra `creator_info` en el servidor. Un video va a todas las
redes (decisión del dueño, 10-dic-2026): en TikTok, LinkedIn y YouTube sale como video (Direct Post:
https://developers.tiktok.com/doc/content-posting-api-reference-direct-post y
https://developers.tiktok.com/doc/content-sharing-guidelines) y en Instagram y Facebook sale como reel, por el mismo
camino del reel (`sale_como_reel`): la API de Instagram solo publica video como reel (MP4 o MOV, de 3 s a 15 min) y
Facebook lo publica como reel de la página (vertical 9:16 de al menos 540 × 960, de 3 a 90 s). Si el video no cumple
el tope de una red, esa cuenta se apaga con el motivo concreto (`motivo_video_en_red`).
"""
import hashlib
import io
import json
import os
import re
import tempfile
from datetime import timedelta
from types import SimpleNamespace

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Prefetch, Q
from django.utils import timezone
from django.utils.translation import gettext, ngettext

PROVEEDOR_RED = {'instagram': 'instagram', 'messenger': 'facebook', 'tiktok': 'tiktok', 'linkedin': 'linkedin',
                 'youtube': 'youtube'}
NOMBRE_RED = {'instagram': 'Instagram', 'facebook': 'Facebook', 'linkedin': 'LinkedIn', 'youtube': 'YouTube',
              'tiktok': 'TikTok'}
ICONO_RED = {'instagram': 'fab fa-instagram', 'facebook': 'fab fa-facebook', 'tiktok': 'fab fa-tiktok',
             'linkedin': 'fab fa-linkedin', 'youtube': 'fab fa-youtube'}
TIPOS_HABILITADOS = ('publicacion', 'historia', 'carrusel', 'reel', 'video')
TIPOS_FORMULARIO = (('publicacion', 'Publicación'), ('historia', 'Historia'), ('carrusel', 'Carrusel'), ('reel', 'Reel'),
                    ('video', 'Video'))
REDES_PUBLICACION = ('instagram', 'facebook', 'tiktok', 'linkedin')
REDES_HISTORIA = ('instagram', 'facebook')
REDES_CARRUSEL = ('instagram', 'facebook', 'tiktok')
TIPOS_TIKTOK = ('video', 'publicacion', 'carrusel')
MODOS_TIKTOK = (('directo', 'Publicar directo'), ('borrador', 'Enviar a TikTok como borrador'))
REDES_REEL = ('instagram', 'facebook')
REDES_VIDEO = ('tiktok',)
REDES_OAUTH = ('tiktok', 'linkedin', 'youtube')
REDES_LI_YT = ('linkedin', 'youtube')
REDES_VIDEO_PROPIO = ('tiktok', 'linkedin', 'youtube')
TIPOS_POR_RED_OAUTH = {'linkedin': ('publicacion', 'video'), 'youtube': ('video',)}
LIMITE_TEXTO_LINKEDIN = 3000
EXTENSIONES_VIDEO_LINKEDIN = ('mp4',)
LINKEDIN_VIDEO_BYTES = (75 * 1024, 500 * 1024 * 1024)
LINKEDIN_VIDEO_SEGUNDOS = (3, 30 * 60)
YOUTUBE_VIDEO_SEGUNDOS_SIN_VERIFICAR = 15 * 60
URL_LIMITES_LINKEDIN = 'https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/videos-api'
URL_LIMITES_YOUTUBE = 'https://support.google.com/youtube/answer/71673'
TEXTO_LIMITES_VIDEO = ('LinkedIn: MP4 de 75 KB a 500 MB y de 3 s a 30 min. YouTube: hasta 15 min si el canal no está '
                       'verificado. Aquí, como en TikTok, de 3 s a 10 min y hasta 90 MB.')
CLAVE_YOUTUBE = 'youtube'
OPCIONES_SI_NO = (('', 'Elige una opción'), ('si', 'Sí'), ('no', 'No'))
OPCIONES_PRIVACIDAD_YT = (('', 'Elige una opción'), ('public', 'Público'), ('unlisted', 'No listado'),
                          ('private', 'Privado'))
VIDEO_SEGUNDOS = (3, 600)
MAXIMO_VIDEO_SUBIDO_MB = 90
PARAMETRO_TIKTOK_AUDITADA = 'tiktok_publicacion_auditada'
URL_MUSICA_TIKTOK = 'https://www.tiktok.com/legal/page/global/music-usage-confirmation/en'
URL_MARCA_TIKTOK = 'https://www.tiktok.com/legal/page/global/bc-policy/en'
TEXTO_TIKTOK_TIPOS = ('TikTok recibe video, una foto o un carrusel de fotos; no recibe historias ni reels armados: elige '
                      'otro tipo en el paso 1 o quita la cuenta de TikTok.')
TEXTO_TIKTOK_SIN_IMAGEN = 'TikTok necesita una imagen.'
TEXTO_MUSICA_TIKTOK = ('¿Quieres ponerle música de TikTok? Envíalo como borrador y termínalo en la app: por API no se '
                       'puede elegir un sonido de la biblioteca de TikTok.')
TEXTO_VIDEO_SOLO_TIKTOK = ('Tu propio video sale en TikTok, LinkedIn y YouTube, y como reel en Instagram y Facebook: '
                           'quita %s.')
TEXTO_UNA_VIDEO = 'Elige al menos una cuenta para tu video.'
TEXTO_LINKEDIN_MP4 = 'LinkedIn solo acepta video MP4: sube el video en MP4 o quita la cuenta de LinkedIn.'
TEXTO_UNA_TIKTOK = 'Elige una sola cuenta de TikTok por pieza: cada cuenta tiene sus propias opciones.'
TEXTO_SIN_VIDEO = 'Sube el video que quieres publicar.'
TEXTO_EN_TIKTOK = 'TikTok ya recibió este video y lo está procesando: espera a que termine para cambiar la pieza.'
TEXTO_SIN_AUDITORIA = ('Mientras TikTok no apruebe la auditoría de la app de MensajerIA, el video sale privado (Solo yo) '
                       'aunque elijas otra opción. No es un error: cuando la aprueben, saldrá con lo que elijas.')
TEXTO_PROCESO_TIKTOK = ('Después de publicar, TikTok puede tardar unos minutos en procesar el video antes de que se vea '
                        'en tu perfil.')
CARRUSEL_MINIMO, CARRUSEL_MAXIMO = 2, 10
REEL_MINIMO, REEL_MAXIMO = 3, 5
FRASES_MINIMO, FRASES_MAXIMO = 2, 3
LIMITE_FRASE = 110
EXTENSIONES_MUSICA = ('mp3', 'm4a')
MAXIMO_MUSICA_MB = 15
MAXIMO_MUSICA_SEG = 600
REELS_MES = 10
PARAMETRO_REELS_MES = 'planificador_reels_mes'
EN_COLA_POR_CLIENTE = 1
ACTIVOS_VIDEO = ('pendiente', 'procesando')
FORMATOS_CARRUSEL = ('JPEG', 'PNG')
MARGEN_PROPORCION = 0.01
MEDIDAS_HISTORIA = (1080, 1920)
MARGEN_HISTORIA = 0.01
EDITABLES = ('borrador', 'programada', 'error')
MARGEN_APROBAR_MINUTOS = 5
TEXTO_MARGEN_APROBAR = (f'Elige una hora con al menos {MARGEN_APROBAR_MINUTOS} minutos de margen: al guardar sin aprobar, '
                        'la pieza queda en borrador y hay que aprobarla antes de esa hora. Si la apruebas al guardar, '
                        'puede ser cualquier hora futura.')
TEXTO_PUBLICANDO_YA = 'Publicando ahora: en unos segundos aparece en Publicadas.'
LIMITE_TEXTO = 5000
LIMITE_TEXTO_IG = 2200
LIMITE_HASHTAGS_IG = 30
ANCHO_JPEG = 1080
MAXIMO_JPEG = 8 * 1024 * 1024
PROPORCION_IG = (0.8, 1.91)
MAXIMO_PIXELES = 40_000_000
MAXIMO_TOLERANCIA_MIN = 24 * 60
TOLERANCIA_MIN = {'publicacion': 180, 'historia': 60, 'reel': 180, 'carrusel': 180, 'video': 180}
PARAMETRO_TOLERANCIA = {'publicacion': 'planificador_tolerancia_min', 'historia': 'planificador_tolerancia_historia_min',
                        'reel': 'planificador_tolerancia_min', 'carrusel': 'planificador_tolerancia_min',
                        'video': 'planificador_tolerancia_min'}
FORMATO_FECHA = '%Y-%m-%dT%H:%M'
NO_ENCONTRADA = 'No encontramos esa pieza.'
TEXTO_TIPO_NO_DISPONIBLE = 'Este tipo de pieza todavía no se publica desde el planificador.'
TEXTO_HISTORIA_SIN_IMAGEN = 'La historia necesita una imagen.'
AYUDA_TIPO = ('Publicación: sale en el feed (en TikTok, como publicación de una foto). Historia: solo la imagen, '
              'vertical 9:16 (1080 × 1920), y se ve 24 horas en Instagram y Facebook; el texto y el enlace no se '
              'publican. Carrusel: de 2 a 10 imágenes con el texto, en Instagram, Facebook y TikTok. Reel: video vertical '
              '9:16 que sale como reel en Instagram y Facebook; subes el tuyo (de 3 a 90 s) o lo armamos con 3 a 5 '
              'imágenes, tus textos y tu música. Video: subes tu propio video (MP4, MOV o WebM) y sale como video en '
              'TikTok, LinkedIn y YouTube, y como reel en Instagram y Facebook.')
TEXTO_REDES_CARRUSEL = ('El carrusel sale en Instagram, Facebook y TikTok (en TikTok, como publicación de fotos). '
                        'LinkedIn y YouTube todavía no publican carruseles desde la plataforma.')
TEXTO_CARRUSEL_CANTIDAD = 'Un carrusel lleva de 2 a 10 imágenes'
TEXTO_REEL_CANTIDAD = 'Un reel lleva de 3 a 5 imágenes'
ORIGENES_REEL = (('subido', 'Subir mi video vertical'), ('armado', 'Armar con imágenes'))
EXTENSIONES_REEL_SUBIDO = ('mp4', 'mov')
REEL_MINIMO_LADOS = (540, 960)
MARGEN_VERTICAL = 0.01
TEXTO_REEL_VERTICAL = 'Un reel es vertical 9:16 (1080 × 1920). Tu video es {ancho} × {alto}.'
TEXTO_REEL_PEQUENO = 'Un reel mide al menos 540 × 960 (mejor 1080 × 1920). Tu video es {ancho} × {alto}.'
TEXTO_REEL_EXTENSION = 'Un reel se sube en MP4 o MOV.'
TEXTO_REEL_SIN_VIDEO = 'Sube tu video vertical para el reel.'
TEXTO_REEL_NO_SE_ARMA = 'Este reel usa tu propio video: no se arma.'
REEL_SEGUNDOS = (3, 90)
REEL_MAXIMO_MB = 100
INSTAGRAM_REEL_SEGUNDOS = (3, 15 * 60)
SEGUNDOS_REEL_RED = {'instagram': INSTAGRAM_REEL_SEGUNDOS, 'facebook': REEL_SEGUNDOS}
SEGUNDOS_HISTORIA_VIDEO = (3, 60)
REDES_DEL_VIDEO = REDES_VIDEO_PROPIO + REDES_REEL
TIPOS_CON_VIDEO = ('reel', 'video')
REEL_THUMB_MS = 1500
TEXTO_PIEZA_CAMBIO = 'La pieza cambió o se descartó mientras se armaba el video: no se guardó.'
TEXTO_DERECHOS = 'Declaro que tengo los derechos para usar esta música en redes'
TEXTO_FALTA_DERECHOS = 'Marca la casilla: declara que tienes los derechos para usar esta música en redes.'
TEXTO_VIDEO_ARMANDOSE = 'El video se está armando: espera a que termine para editar la pieza.'
MESES_REEL = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
              'noviembre', 'diciembre')
_HASHTAG = re.compile(r'(?<!\w)#\w+')


class CambioNoPermitido(Exception):
    """La acción no se puede hacer en el estado actual; el mensaje se muestra tal cual."""


class SinPermiso(CambioNoPermitido):
    """El usuario ve la pieza, pero su rol no le permite la acción: la pantalla responde 403."""


TEXTO_SOLO_QUIEN_APRUEBA = 'Una pieza aprobada solo la cambia el dueño o un supervisor de cada cuenta destino.'
TEXTO_SOLO_QUIEN_APRUEBA_RED = 'Lo hace el dueño o un supervisor de la cuenta de esa red.'
TEXTO_BORRADOR_AJENO = 'Este borrador lo cambia quien lo creó, el dueño o un supervisor de cada cuenta destino.'


def cuentas_destino(usuario):
    """Cuentas de Instagram, Facebook y TikTok activas que el usuario ve: las únicas a las que puede ir una pieza nueva.
    De TikTok, solo las conectadas por OAuth (Login Kit): las de mensajes directos (Business Messaging) no publican."""
    from .permisos_sesion import sesiones_visibles
    return (sesiones_visibles(usuario).filter(proveedor__in=list(PROVEEDOR_RED))
            .exclude(proveedor__in=REDES_OAUTH, config_oauth__isnull=True).order_by('proveedor', 'nombre', 'id'))


def cuentas_para(usuario, pieza=None):
    """Cuentas que el formulario ofrece: las de `cuentas_destino` y, al editar, las que la pieza ya tiene aunque estén
    pausadas (así editar no las quita sin avisar). Las eliminadas no se ofrecen."""
    from .models import SesionWhatsApp
    filtro = Q(pk__in=cuentas_destino(usuario).values('pk'))
    if pieza is not None:
        filtro |= Q(pk__in=[d.sesion_id for d in destinos_de(pieza)], status=True, proveedor__in=list(PROVEEDOR_RED))
    return (SesionWhatsApp.objects.filter(filtro).exclude(proveedor__in=REDES_OAUTH, config_oauth__isnull=True)
            .order_by('proveedor', 'nombre', 'id'))


def sesiones_propias(usuario):
    """Pks de las cuentas donde el usuario es dueño o miembro activo, también pausadas o eliminadas: una cuenta borrada
    no debe dejar sus piezas sin dueño (las demás redes de la pieza siguen publicando)."""
    from .models import SesionWhatsApp
    return SesionWhatsApp.objects.filter(
        Q(usuario=usuario) | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True)).values('pk')


def ids_vista_completa(usuario):
    """Ids de las cuentas donde el usuario aprueba (dueño o supervisor, también pausadas; la misma regla que
    `permisos_sesion.es_vista_completa`); None con `permisos_sesion.ve_todo` (superusuario en el perfil Administrador),
    que aprueba en todas."""
    from .permisos_sesion import ve_todo
    if ve_todo(usuario):
        return None
    from .models import SesionWhatsApp
    return set(SesionWhatsApp.objects.filter(status=True).filter(
        Q(usuario=usuario) | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True,
                               perfilsesionwhatsapp__rol='supervisor')).values_list('pk', flat=True))


def piezas_visibles(usuario):
    """Piezas activas cuyas cuentas destino son todas del usuario (dueño o miembro, también pausadas o eliminadas)."""
    from .models import DestinoPublicacion, PublicacionProgramada
    propias = sesiones_propias(usuario)
    ajenas = DestinoPublicacion.objects.filter(status=True).exclude(sesion__in=propias).values('publicacion_id')
    return (PublicacionProgramada.objects.filter(status=True, destinos__status=True, destinos__sesion__in=propias)
            .exclude(pk__in=ajenas).distinct())


def con_destinos(consulta):
    """Carga los destinos activos (`destinos_activos`) con su cuenta, y quién creó y aprobó."""
    from .models import DestinoPublicacion
    return consulta.select_related('aprobada_por', 'usuario_creacion').prefetch_related(Prefetch(
        'destinos', queryset=DestinoPublicacion.objects.filter(status=True).select_related('sesion').order_by('red', 'id'),
        to_attr='destinos_activos'))


def con_medios(piezas):
    """Carga en una consulta las imágenes de los carruseles de la lista (`medios_activos`); ninguna si no hay
    carruseles."""
    from django.db.models import prefetch_related_objects
    from .models import MedioPublicacion
    carruseles = [p for p in piezas if p.tipo in ('carrusel', 'reel') and not hasattr(p, 'medios_activos')]
    if carruseles:
        prefetch_related_objects(carruseles, Prefetch(
            'medios', queryset=MedioPublicacion.objects.filter(status=True).exclude(imagen='').order_by('orden', 'id'),
            to_attr='medios_activos'))
    return piezas


def destinos_de(pieza):
    destinos = getattr(pieza, 'destinos_activos', None)
    if destinos is None:
        destinos = list(pieza.destinos.filter(status=True).select_related('sesion').order_by('red', 'id'))
    return destinos


def medios_de(pieza):
    """Imágenes activas del carrusel, en orden (vacío si la pieza no es carrusel o no tiene)."""
    medios = getattr(pieza, 'medios_activos', None)
    if medios is None:
        medios = list(pieza.medios.filter(status=True).exclude(imagen='').order_by('orden', 'id')) if pieza.pk else []
    return medios


def buscar(usuario, pk, bloquear=False):
    """La pieza `pk` si el usuario la ve; si no (ajena, borrada o inexistente), None."""
    texto = str(pk or '').strip()
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 18:
        return None
    consulta = piezas_visibles(usuario).filter(pk=int(texto))
    if bloquear:
        from .models import PublicacionProgramada
        ids = list(consulta.values_list('pk', flat=True))
        consulta = PublicacionProgramada.objects.select_for_update().filter(pk__in=ids)
    return consulta.first()


def puede_aprobar(usuario, pieza, destinos=None):
    """Dueño o supervisor (o superusuario) de cada cuenta destino."""
    from .permisos_sesion import es_vista_completa
    destinos = destinos if destinos is not None else destinos_de(pieza)
    return bool(destinos) and all(es_vista_completa(usuario, d.sesion) for d in destinos)


def puede_tocar(usuario, pieza, destinos=None):
    """Editar, descartar o devolver a borrador (decisión del dueño, 27-nov-2026): una pieza ya aprobada (programada,
    publicando o con error) solo quien aprueba; un borrador, quien lo creó o quien aprueba. Un asesor no anula lo
    aprobado."""
    if puede_aprobar(usuario, pieza, destinos):
        return True
    return pieza.estado == 'borrador' and pieza.usuario_creacion_id == usuario.id


def exigir_tocar(usuario, pieza, destinos=None):
    if not puede_tocar(usuario, pieza, destinos):
        raise SinPermiso(TEXTO_BORRADOR_AJENO if pieza.estado == 'borrador' else TEXTO_SOLO_QUIEN_APRUEBA)


def tolerancia(tipo):
    """Minutos después de la hora en que todavía se publica: 180 (publicación) o 60 (historia), o lo que diga
    `ParametroSistema` (`planificador_tolerancia_min`, `planificador_tolerancia_historia_min`)."""
    from seguridad.models import ParametroSistema
    por_defecto = TOLERANCIA_MIN.get(tipo, TOLERANCIA_MIN['publicacion'])
    try:
        minutos = int(ParametroSistema.valor_de(PARAMETRO_TOLERANCIA.get(tipo, PARAMETRO_TOLERANCIA['publicacion']),
                                                por_defecto) or por_defecto)
    except (TypeError, ValueError):
        minutos = por_defecto
    return timedelta(minutes=min(minutos, MAXIMO_TOLERANCIA_MIN) if minutos > 0 else por_defecto)


def vence_en(pieza):
    return pieza.programada_para + tolerancia(pieza.tipo)


def texto_tolerancia(tipo):
    minutos = int(tolerancia(tipo).total_seconds() // 60)
    if minutos % 60:
        return f'{minutos} min'
    return ngettext('%(n)s hora', '%(n)s horas', minutos // 60) % {'n': minutos // 60}


def huella(pieza, destinos=None):
    """sha256 de lo que se publica: tipo, texto, imagen, enlace, cuentas y hora. La tarea solo publica si coincide
    con `huella_aprobada`."""
    destinos = destinos if destinos is not None else destinos_de(pieza)
    contenido = [pieza.tipo, pieza.texto or '', pieza.imagen.name if pieza.imagen else '', pieza.enlace or '',
                 sorted(d.sesion_id for d in destinos),
                 pieza.programada_para.strftime(FORMATO_FECHA) if pieza.programada_para else '']
    if pieza.tipo == 'carrusel':
        contenido.append([m.imagen.name for m in medios_de(pieza)])
    if pieza.tipo == 'reel':
        contenido.append([[m.imagen.name for m in medios_de(pieza)], textos_reel(pieza),
                          pieza.musica.name if pieza.musica else '',
                          video_de_reel(pieza).name if video_de_reel(pieza) else ''])
    if pieza.tipo == 'video':
        contenido.append([pieza.video_subido.name if pieza.video_subido else '', opciones_tiktok(pieza)])
    elif historia_en_video(pieza):
        contenido.append(pieza.video_subido.name)
    elif opciones_tiktok(pieza):
        contenido.append(opciones_tiktok(pieza))
    if isinstance(pieza.opciones_red, dict) and pieza.opciones_red.get(CLAVE_TEXTO_RED):
        contenido.append(pieza.opciones_red[CLAVE_TEXTO_RED])
    for clave in (CLAVE_IMAGEN_RED, CLAVE_TEXTO_DESTINO, CLAVE_IMAGEN_DESTINO, CLAVE_YOUTUBE):
        if isinstance(pieza.opciones_red, dict) and pieza.opciones_red.get(clave):
            contenido.append(pieza.opciones_red[clave])
    return hashlib.sha256(json.dumps(contenido, ensure_ascii=False).encode('utf-8')).hexdigest()


def cuenta_lista(sesion):
    """None si la cuenta puede publicar; si no, el código del problema (`cuenta_eliminada`, `cuenta_desconectada` o
    `sin_acceso`)."""
    if not sesion.status:
        return 'cuenta_eliminada'
    if not sesion.activo or sesion.estado != 'conectado':
        return 'cuenta_desconectada'
    if sesion.proveedor in REDES_OAUTH:
        config = getattr(sesion, 'config_oauth', None)
        return None if config is not None and (config.access_token or config.refresh_token) else 'sin_acceso'
    config = getattr(sesion, 'config_instagram' if sesion.proveedor == 'instagram' else 'config_messenger', None)
    if config is None or not getattr(config, 'access_token', ''):
        return 'sin_acceso'
    return None


def nombre_cuenta(sesion):
    return (sesion.nombre or '').strip() or f'Cuenta {sesion.pk}'


def dimensiones(pieza):
    """(ancho, alto) de la imagen guardada, o None si no hay o no se puede leer."""
    if not pieza.imagen:
        return None
    try:
        from PIL import Image
        with pieza.imagen.open('rb') as archivo:
            return Image.open(archivo).size
    except Exception:
        return None


def medidas_medio(medio):
    """(ancho, alto) de una imagen del carrusel, o None si no se puede leer."""
    try:
        from PIL import Image
        with medio.imagen.open('rb') as archivo:
            return Image.open(archivo).size
    except Exception:
        return None


def misma_proporcion(medidas):
    """True si todas las (ancho, alto) tienen la proporción de la primera, con un margen del 1 %."""
    base = medidas[0][0] / medidas[0][1]
    return all(abs(ancho / alto - base) <= base * MARGEN_PROPORCION for ancho, alto in medidas)


def limites_ig(tipo='publicacion'):
    """(caracteres, hashtags) de Instagram según su ficha técnica (`fichas_tecnicas`); si no hay, los del código."""
    from .fichas_tecnicas import ficha
    datos = ficha('instagram', tipo)
    if datos is None or not datos.publica_texto:
        return LIMITE_TEXTO_IG, LIMITE_HASHTAGS_IG
    return datos.limite_texto, datos.limite_hashtags


def proporcion_valida_ig(ancho, alto, tipo='publicacion'):
    """Proporción aceptada por Instagram para el `tipo` según su ficha técnica (de 4:5 a 1.91:1 en el feed)."""
    from .fichas_tecnicas import ficha, proporcion_valida
    datos = ficha('instagram', tipo)
    if datos is None:
        return bool(alto) and PROPORCION_IG[0] <= ancho / alto <= PROPORCION_IG[1]
    return proporcion_valida(datos, ancho, alto)


def cantidad_carrusel(red='instagram'):
    """(mínimo, máximo) de imágenes de un carrusel según la ficha técnica de la red."""
    from .fichas_tecnicas import ficha
    datos = ficha(red, 'carrusel')
    return (datos.imagenes_min, datos.imagenes_max) if datos else (CARRUSEL_MINIMO, CARRUSEL_MAXIMO)


def es_vertical_historia(ancho, alto):
    """True si la imagen es 9:16 (con un margen del 1 %): la que llena la pantalla de una historia."""
    return bool(alto) and abs(ancho / alto - MEDIDAS_HISTORIA[0] / MEDIDAS_HISTORIA[1]) <= MARGEN_HISTORIA


def error_imagen_feed(ancho, alto):
    mensaje = f'La imagen mide {ancho} × {alto}: el feed de Instagram acepta de 4:5 a 1.91:1.'
    if es_vertical_historia(ancho, alto):
        mensaje += ' Si es una historia, elige «Historia» en Tipo.'
    return mensaje


def _miles(numero):
    return f'{numero:,}'.replace(',', '.')


def _revision_historia(pieza, destinos, medidas=None):
    """Puntos propios de una historia: red, imagen (obligatoria; vertical 9:16 recomendada) o video (con el tope de
    cada red) y qué no se publica."""
    puntos = []
    ajenas = sorted({NOMBRE_RED.get(d.red, d.red) for d in destinos if d.red not in REDES_HISTORIA})
    if ajenas:
        puntos.append(('error', f'Las historias solo salen en Instagram y Facebook: quita {", ".join(ajenas)}.'))
    if historia_en_video(pieza):
        datos = datos_video(pieza)
        if isinstance(datos.get('segundos'), int):
            puntos.append(('ok', f'Video de {_segundos(datos["segundos"])}'
                                 + (f' · {datos["ancho"]} × {datos["alto"]}' if datos.get('ancho') else '')))
        for red in [r for r in REDES_HISTORIA if any(d.red == r for d in destinos)]:
            motivo = motivo_video_en_red(red, datos, 'historia')
            puntos.append(('error', f'{motivo} Quita la cuenta o sube otro video.') if motivo
                          else ('ok', f'{NOMBRE_RED[red]}: sale como historia en video (24 h)'))
        if pieza.texto or pieza.enlace:
            puntos.append(('aviso', 'El texto y el enlace no se publican en la historia: solo sale el video.'))
        return puntos
    if pieza.imagen:
        medidas = medidas or dimensiones(pieza)
        if medidas is None:
            puntos.append(('error', 'No se pudo leer la imagen: súbela de nuevo.'))
        elif es_vertical_historia(*medidas):
            puntos.append(('ok', f'Imagen de {medidas[0]} × {medidas[1]}: vertical 9:16, llena la pantalla de la historia'))
        else:
            puntos.append(('aviso', f'Imagen de {medidas[0]} × {medidas[1]}: no es vertical 9:16 (recomendado '
                                    f'{MEDIDAS_HISTORIA[0]} × {MEDIDAS_HISTORIA[1]}); la red la recorta o le deja '
                                    f'espacio en blanco'))
    else:
        puntos.append(('error', TEXTO_HISTORIA_SIN_IMAGEN))
    if pieza.texto and pieza.enlace:
        puntos.append(('aviso', 'El texto y el enlace no se publican en la historia: solo sale la imagen. Lo que '
                                'quieras decir va dentro de la imagen.'))
    elif pieza.texto:
        puntos.append(('aviso', 'El texto no se publica en la historia: solo sale la imagen. Lo que quieras decir va '
                                'dentro de la imagen.'))
    elif pieza.enlace:
        puntos.append(('aviso', 'El enlace no se publica en la historia: solo sale la imagen.'))
    else:
        puntos.append(('ok', 'Solo sale la imagen: la historia no lleva texto ni enlace'))
    return puntos


def _revision_publicacion(pieza, destinos, medidas=None):
    """Puntos propios de una publicación del feed: largo del texto, hashtags y proporción de la imagen."""
    redes = {d.red for d in destinos}
    texto = pieza.texto or ''
    puntos = []
    if 'instagram' in redes:
        largo_ok = len(texto) <= limites_ig()[0]
        puntos.append(('ok' if largo_ok else 'error',
                       f'Texto: {_miles(len(texto))} de {_miles(limites_ig()[0])} caracteres'))
        hashtags = len(_HASHTAG.findall(texto))
        if hashtags > limites_ig()[1]:
            puntos.append(('error', f'{hashtags} hashtags: Instagram acepta hasta {limites_ig()[1]}'))
    elif texto:
        puntos.append(('ok', f'Texto: {_miles(len(texto))} caracteres'))
    if pieza.imagen:
        medidas = medidas or dimensiones(pieza)
        if medidas is None:
            puntos.append(('error', 'No se pudo leer la imagen: súbela de nuevo.'))
        elif 'instagram' in redes and not proporcion_valida_ig(*medidas):
            puntos.append(('error', f'Imagen de {medidas[0]} × {medidas[1]}: el feed de Instagram acepta de 4:5 a 1.91:1'))
        else:
            puntos.append(('ok', f'Imagen de {medidas[0]} × {medidas[1]}'
                                 + (': válida para el feed de Instagram' if 'instagram' in redes else '')))
    elif 'instagram' in redes:
        puntos.append(('error', 'Instagram necesita una imagen.'))
    elif not texto and not pieza.enlace:
        puntos.append(('error', 'Escribe un texto, agrega un enlace o sube una imagen.'))
    return puntos


def _revision_carrusel(pieza, destinos):
    """Puntos propios de un carrusel: redes, texto (como el feed), cantidad de imágenes, que se lean y, para
    Instagram, proporción de 4:5 a 1.91:1 y la misma en todas."""
    redes = {d.red for d in destinos}
    puntos = []
    ajenas = sorted({NOMBRE_RED.get(d.red, d.red) for d in destinos if d.red not in REDES_CARRUSEL})
    if ajenas:
        puntos.append(('error', f'El carrusel solo sale en Instagram, Facebook y TikTok: quita {", ".join(ajenas)}.'))
    texto = pieza.texto or ''
    if 'instagram' in redes:
        puntos.append(('ok' if len(texto) <= limites_ig()[0] else 'error',
                       f'Texto: {_miles(len(texto))} de {_miles(limites_ig()[0])} caracteres'))
        hashtags = len(_HASHTAG.findall(texto))
        if hashtags > limites_ig()[1]:
            puntos.append(('error', f'{hashtags} hashtags: Instagram acepta hasta {limites_ig()[1]}'))
    elif texto:
        puntos.append(('ok', f'Texto: {_miles(len(texto))} caracteres'))
    medios = medios_de(pieza)
    if not cantidad_carrusel()[0] <= len(medios) <= cantidad_carrusel()[1]:
        puntos.append(('error', f'{TEXTO_CARRUSEL_CANTIDAD}: tiene {len(medios)}.'))
        return puntos
    puntos.append(('ok', f'{len(medios)} imágenes, en el orden de la vista previa; la primera es la portada'))
    medidas = [medidas_medio(m) for m in medios]
    ilegibles = [str(numero) for numero, valor in enumerate(medidas, 1) if valor is None]
    if ilegibles:
        puntos.append(('error', f'No se pudo leer la imagen {", ".join(ilegibles)}: súbela de nuevo.'))
        return puntos
    if 'instagram' in redes:
        fuera = [f'la {numero} mide {ancho} × {alto}' for numero, (ancho, alto) in enumerate(medidas, 1)
                 if not proporcion_valida_ig(ancho, alto)]
        if fuera:
            puntos.append(('error', f'El feed de Instagram acepta de 4:5 a 1.91:1: {", ".join(fuera)}'))
    if misma_proporcion(medidas):
        puntos.append(('ok', f'Todas las imágenes tienen la misma proporción ({medidas[0][0]} × {medidas[0][1]})'))
    else:
        distintas = [f'la {numero} mide {ancho} × {alto}' for numero, (ancho, alto) in enumerate(medidas, 1)
                     if not misma_proporcion([medidas[0], (ancho, alto)])]
        texto_distintas = (f'Las imágenes no tienen la misma proporción (la primera mide {medidas[0][0]} × '
                           f'{medidas[0][1]}; {", ".join(distintas)})')
        if 'instagram' in redes:
            puntos.append(('error', f'{texto_distintas}: Instagram recorta todas a la proporción de la primera'))
        else:
            puntos.append(('aviso', f'{texto_distintas}: Facebook las muestra con tamaños distintos'))
    return puntos


def video_de_reel(pieza):
    """El video con el que sale el reel: el armado (`video`) o el que subió la persona (`video_subido`)."""
    return pieza.video or pieza.video_subido


def reel_subido(pieza):
    """True si el reel usa el video propio de la persona (no se arma)."""
    return pieza.tipo == 'reel' and bool(pieza.video_subido)


def errores_reel_subido(medidas):
    """Lo que Meta exige del video propio de un reel (medidas de `validar_video`): MP4 o MOV, vertical 9:16 de al
    menos 540 × 960, de 3 a 90 s y hasta 100 MB. Lista vacía si sirve."""
    errores = []
    if medidas.get('extension') not in EXTENSIONES_REEL_SUBIDO:
        errores.append(TEXTO_REEL_EXTENSION)
    ancho, alto = medidas.get('ancho') or 0, medidas.get('alto') or 0
    if not ancho or not alto or abs(ancho / alto - 9 / 16) > MARGEN_VERTICAL:
        errores.append(TEXTO_REEL_VERTICAL.format(ancho=ancho or '—', alto=alto or '—'))
    elif ancho < REEL_MINIMO_LADOS[0] or alto < REEL_MINIMO_LADOS[1]:
        errores.append(TEXTO_REEL_PEQUENO.format(ancho=ancho, alto=alto))
    segundos, (minimo, maximo) = medidas.get('segundos'), REEL_SEGUNDOS
    if not isinstance(segundos, int) or not minimo <= segundos <= maximo:
        errores.append(f'El video dura {_segundos(segundos) if isinstance(segundos, int) else "—"}: un reel dura de '
                       f'{minimo} a {maximo} s.')
    if (medidas.get('bytes') or 0) > REEL_MAXIMO_MB * 1024 * 1024:
        errores.append(f'El video pesa más de {REEL_MAXIMO_MB} MB.')
    return errores


def sale_como_reel(pieza, red):
    """True si la pieza sale como reel en esa red: un reel, o un video en Instagram o Facebook (la API de Instagram solo
    publica video como reel y Facebook lo publica como reel de la página)."""
    return red in REDES_REEL and pieza.tipo in TIPOS_CON_VIDEO


def historia_en_video(pieza):
    """True si la historia sale en video (`video_subido`): Instagram `media_type=STORIES` con `video_url` y Facebook
    `/{page_id}/video_stories`. Sin video, la historia es la imagen de siempre."""
    return pieza.tipo == 'historia' and bool(pieza.video_subido)


def lleva_video(pieza, red):
    """True si en esa red se publica un video que la red procesa antes de salir: un reel o una historia en video."""
    return sale_como_reel(pieza, red) or (historia_en_video(pieza) and red in REDES_HISTORIA)


def forma_en_red(pieza, red):
    """Cómo sale un video o un reel en esa red: 'reel' en Instagram y Facebook, 'video' en las demás. '' para otros
    tipos, que salen igual en todas."""
    if pieza.tipo not in TIPOS_CON_VIDEO:
        return ''
    return 'reel' if red in REDES_REEL else 'video'


def _rango_segundos(minimo, maximo):
    return f'{minimo} a {maximo} s' if maximo <= 90 or maximo % 60 else f'{minimo} s a {maximo // 60} min'


def motivo_video_en_red(red, medidas, tipo='video'):
    """Por qué el video propio (medidas de `validar_video`) no puede salir como reel (`tipo` 'video' o 'reel') o como
    historia en video (`tipo` 'historia') en Instagram o Facebook, con la red delante; '' si puede o si la red no es
    Instagram ni Facebook. Reel: Instagram, MP4 o MOV de 3 s a 15 min; Facebook, MP4 o MOV vertical 9:16 de al menos
    540 × 960, de 3 a 90 s y hasta 100 MB. Historia: las dos, MP4 o MOV de 3 a 60 s; Facebook, además, 9:16 de al
    menos 540 × 960."""
    if red not in REDES_REEL or not medidas:
        return ''
    nombre, historia = NOMBRE_RED[red], tipo == 'historia'
    cosa = 'la historia' if historia else 'el reel'
    extension = str(medidas.get('extension') or '')
    if extension not in EXTENSIONES_REEL_SUBIDO:
        return f'{nombre}: {cosa} se sube en MP4 o MOV; tu video es {extension.upper() or "de otro formato"}.'
    segundos = medidas.get('segundos')
    minimo, maximo = SEGUNDOS_HISTORIA_VIDEO if historia else SEGUNDOS_REEL_RED[red]
    if isinstance(segundos, int) and not minimo <= segundos <= maximo:
        return (f'{nombre}: {cosa} debe durar de {_rango_segundos(minimo, maximo)}; tu video dura '
                f'{_segundos(segundos)}.')
    if red == 'instagram':
        return ''
    ancho, alto = medidas.get('ancho') or 0, medidas.get('alto') or 0
    if not ancho or not alto or abs(ancho / alto - 9 / 16) > MARGEN_VERTICAL:
        return f'Facebook: {cosa} es vertical 9:16; tu video es {ancho or "—"} × {alto or "—"}.'
    if ancho < REEL_MINIMO_LADOS[0] or alto < REEL_MINIMO_LADOS[1]:
        return f'Facebook: {cosa} mide al menos 540 × 960; tu video es {ancho} × {alto}.'
    if (medidas.get('bytes') or 0) > REEL_MAXIMO_MB * 1024 * 1024:
        return f'Facebook: {cosa} pesa hasta {REEL_MAXIMO_MB} MB.'
    return ''


def textos_reel(pieza):
    """(gancho, frases, cierre) del guion del reel, limpios."""
    guion = pieza.guion if isinstance(pieza.guion, dict) else {}
    frases = [str(f).strip() for f in guion.get('frases') or [] if str(f).strip()][:FRASES_MAXIMO]
    return str(guion.get('gancho') or '').strip(), frases, str(guion.get('cierre') or '').strip()


def faltan_guion(pieza):
    """Lo que falta para armar el reel (imágenes y textos); vacío si se puede armar."""
    faltan = []
    medios = medios_de(pieza)
    if not REEL_MINIMO <= len(medios) <= REEL_MAXIMO:
        faltan.append(f'{TEXTO_REEL_CANTIDAD}: tiene {len(medios)}.')
    gancho, frases, cierre = textos_reel(pieza)
    if not gancho:
        faltan.append('Falta el gancho: la frase de la primera escena.')
    if not FRASES_MINIMO <= len(frases) <= FRASES_MAXIMO:
        faltan.append('El reel lleva 2 o 3 frases para las escenas del medio.')
    if not cierre:
        faltan.append('Falta el cierre: la frase final junto a tu marca.')
    return faltan


def trabajo_de(pieza):
    """El último armado del video de la pieza, o None."""
    from .models import TrabajoVideo
    if not pieza.pk:
        return None
    return TrabajoVideo.objects.filter(publicacion_id=pieza.pk, status=True).order_by('-id').first()


def video_en_curso(pieza):
    from .models import TrabajoVideo
    return bool(pieza.pk) and TrabajoVideo.objects.filter(publicacion_id=pieza.pk, status=True,
                                                          estado__in=ACTIVOS_VIDEO).exists()


def _linea_musica(pieza):
    guion = pieza.guion if isinstance(pieza.guion, dict) else {}
    if pieza.musica:
        return f'Con tu música «{guion.get("musica_nombre") or "sin nombre"}», recortada a la duración del video.'
    return 'Sin música: el video sale sin audio.'


def _revision_reel(pieza, destinos):
    """Puntos propios de un reel: redes, texto (como el feed), imágenes, textos por escena, música, video y el aviso de
    que la publicación de reels todavía no está disponible."""
    redes = {d.red for d in destinos}
    puntos = []
    ajenas = sorted({NOMBRE_RED.get(d.red, d.red) for d in destinos if d.red not in REDES_REEL})
    if ajenas:
        puntos.append(('error', f'El reel solo sale en Instagram y Facebook: quita {", ".join(ajenas)}.'))
    texto = pieza.texto or ''
    if 'instagram' in redes:
        puntos.append(('ok' if len(texto) <= limites_ig()[0] else 'error',
                       f'Texto: {_miles(len(texto))} de {_miles(limites_ig()[0])} caracteres'))
        hashtags = len(_HASHTAG.findall(texto))
        if hashtags > limites_ig()[1]:
            puntos.append(('error', f'{hashtags} hashtags: Instagram acepta hasta {limites_ig()[1]}'))
    if reel_subido(pieza):
        return puntos + _revision_reel_subido(pieza)
    faltan = faltan_guion(pieza)
    puntos.extend(('error', falta) for falta in faltan)
    medios = medios_de(pieza)
    if REEL_MINIMO <= len(medios) <= REEL_MAXIMO:
        ilegibles = [str(n) for n, m in enumerate(medios, 1) if medidas_medio(m) is None]
        if ilegibles:
            puntos.append(('error', f'No se pudo leer la imagen {", ".join(ilegibles)}: súbela de nuevo.'))
        else:
            puntos.append(('ok', f'{len(medios)} imágenes, una por escena, en el orden de la vista previa'))
    if not faltan:
        puntos.append(('ok', 'Gancho, frases y cierre listos'))
    if pieza.musica:
        puntos.append(('ok', f'Música «{(pieza.guion or {}).get("musica_nombre") or "sin nombre"}»: declaraste que '
                             f'tienes los derechos para usarla en redes'))
    else:
        puntos.append(('ok', 'Sin música: el reel sale sin audio'))
    if pieza.video:
        puntos.extend(_revision_video(pieza))
    elif video_en_curso(pieza):
        puntos.append(('error', 'El video se está armando: espera a que termine.'))
    else:
        puntos.append(('error', 'Arma el video: revisa la vista previa y usa «Aceptar y armar el video».'))
    return puntos


def _revision_reel_subido(pieza):
    """Puntos del reel con el video propio: las reglas de `errores_reel_subido` sobre sus medidas guardadas."""
    datos = datos_video(pieza)
    errores = errores_reel_subido(datos)
    if errores:
        return [('error', f'{error} Súbelo de nuevo.') for error in errores]
    return [('ok', f'Tu video vertical de {_segundos(datos["segundos"])} · {datos["ancho"]} × {datos["alto"]}: sale '
                   f'tal cual, sin armar'),
            ('ok', f'{datos["bytes"] / 1048576:.1f} MB, dentro de los {REEL_MAXIMO_MB} MB'.replace('.', ',', 1))]


def tamano_video(pieza):
    """Bytes del video del reel (armado o subido), o None si no se puede leer."""
    video = video_de_reel(pieza)
    try:
        return video.size if video else None
    except (OSError, ValueError):
        return None


def _revision_video(pieza):
    """Lo que Meta exige del video del reel: de 3 a 90 s (el tope de Facebook; Instagram acepta hasta 15 min),
    vertical 9:16 y hasta 100 MB (Instagram acepta 300 MB)."""
    puntos = []
    minimo, maximo = REEL_SEGUNDOS
    duracion = pieza.duracion_seg
    if duracion is None or not minimo <= duracion <= maximo:
        puntos.append(('error', f'El video dura {duracion if duracion is not None else "—"} s: un reel dura de {minimo} '
                                f'a {maximo} s. Ármalo de nuevo.'))
    else:
        puntos.append(('ok', f'Video de {duracion} s: Instagram y Facebook aceptan de {minimo} a {maximo} s'))
    if pieza.formato == 'vertical':
        puntos.append(('ok', 'Vertical 9:16 (1080 × 1920)'))
    else:
        puntos.append(('error', 'El video no es vertical 9:16: ármalo de nuevo.'))
    tamano = tamano_video(pieza)
    if tamano is None:
        puntos.append(('error', 'No se pudo leer el video: ármalo de nuevo.'))
    elif tamano > REEL_MAXIMO_MB * 1024 * 1024:
        puntos.append(('error', f'El video pesa {tamano / 1048576:.1f} MB: hasta {REEL_MAXIMO_MB} MB.'.replace('.', ',', 1)))
    else:
        puntos.append(('ok', f'{tamano / 1048576:.1f} MB, dentro de los {REEL_MAXIMO_MB} MB'.replace('.', ',', 1)))
    return puntos


def opciones_tiktok(pieza):
    """Lo que la persona eligió para TikTok (privacidad, interacciones, contenido comercial y la cuenta que publica)."""
    opciones = pieza.opciones_red if isinstance(pieza.opciones_red, dict) else {}
    return opciones.get('tiktok') if isinstance(opciones.get('tiktok'), dict) else {}


def datos_video(pieza):
    """Medidas del video subido (segundos, ancho, alto, extensión, bytes y nombre), guardadas al subirlo."""
    opciones = pieza.opciones_red if isinstance(pieza.opciones_red, dict) else {}
    return opciones.get('video') if isinstance(opciones.get('video'), dict) else {}


def tiktok_auditada():
    """True si el administrador marcó que TikTok ya aprobó la auditoría de Content Posting (`ParametroSistema`
    `tiktok_publicacion_auditada` = 1). Sin ella TikTok deja privado (Solo yo) todo lo que se publica."""
    from seguridad.models import ParametroSistema
    return str(ParametroSistema.valor_de(PARAMETRO_TIKTOK_AUDITADA, '') or '').strip() == '1'


def creador_tiktok(sesion):
    """`creator_info` de la cuenta de TikTok (privacidad permitida, interacciones, duración máxima, nombre y foto),
    con el token renovado si hace falta. Lanza `cuentas_oauth.ErrorRed` con un texto propio si TikTok no responde."""
    from tiktok.api_contenido import ClienteTikTok
    from .cuentas_oauth import ErrorRed, token_vigente
    config = getattr(sesion, 'config_oauth', None)
    if config is None or config.red != 'tiktok':
        raise ErrorRed('Esta cuenta de TikTok no está conectada: conéctala en Conexiones.', motivo='sin_conexion')
    token_vigente(config)
    return ClienteTikTok(config).opciones_de_publicacion()


def en_tiktok(destinos):
    """True si TikTok ya recibió el video de algún destino (tiene su `publish_id`): no se puede cambiar ni detener."""
    return any(d.red in REDES_VIDEO and d.id_contenedor for d in destinos)


def nombre_privacidad(valor):
    from tiktok.api_contenido import NOMBRE_PRIVACIDAD
    return NOMBRE_PRIVACIDAD.get(valor, '')


def _y(partes):
    return partes[0] if len(partes) == 1 else ', '.join(partes[:-1]) + ' y ' + partes[-1]


def _segundos(valor):
    return f'{valor // 60} min {valor % 60:02d} s' if valor >= 60 else f'{valor} s'


def opciones_youtube(pieza):
    opciones = pieza.opciones_red if isinstance(pieza.opciones_red, dict) else {}
    return opciones.get(CLAVE_YOUTUBE) if isinstance(opciones.get(CLAVE_YOUTUBE), dict) else {}


def _revision_youtube(pieza):
    """Lo que YouTube exige antes de aprobar: título, privacidad elegida y las tres declaraciones (para niños, contenido
    alterado y promoción pagada), y el aviso de la cuota diaria que comparte la plataforma."""
    from youtube import cuota
    datos, puntos = opciones_youtube(pieza), []
    if not datos.get('titulo') or datos.get('privacidad') not in dict(OPCIONES_PRIVACIDAD_YT) or not all(
            isinstance(datos.get(c), bool) for c in ('para_ninos', 'sintetico', 'promocion')):
        puntos.append(('error', 'Completa los datos de YouTube: título, quién puede verlo y las tres declaraciones.'))
    else:
        puntos.append(('ok', f'YouTube: «{datos["titulo"]}», {dict(OPCIONES_PRIVACIDAD_YT)[datos["privacidad"]].lower()}.'))
    por_canal = cuota._ajuste(cuota.TOPES_POR_CUENTA['videos.insert'])
    puntos.append(('aviso', f'YouTube permite {cuota.limite(cuota.SUBIDAS)} subidas al día para toda la plataforma y '
                            f'{por_canal} por canal; si se llegó al tope, se intenta de nuevo más tarde sin gastar '
                            f'intentos.'))
    return puntos


def _revision_video_subido(pieza, destinos):
    """Lo que exige el video propio: la red, el video (de 3 s a 10 min, hasta 90 MB), el tope del reel en Instagram y
    Facebook (`motivo_video_en_red`), el texto (2.200 caracteres y, en Instagram, 30 hashtags) y la privacidad elegida
    en TikTok; y el aviso de que, sin la auditoría, sale privado."""
    from tiktok.api_contenido import LARGO_TITULO
    puntos = []
    ajenas = sorted({NOMBRE_RED.get(d.red, d.red) for d in destinos if d.red not in REDES_DEL_VIDEO})
    if ajenas:
        puntos.append(('error', TEXTO_VIDEO_SOLO_TIKTOK % ', '.join(ajenas)))
    if any(d.red == 'linkedin' for d in destinos) and datos_video(pieza).get('extension') not in EXTENSIONES_VIDEO_LINKEDIN:
        puntos.append(('error', TEXTO_LINKEDIN_MP4))
    if any(d.red == 'youtube' for d in destinos):
        puntos.extend(_revision_youtube(pieza))
    datos = datos_video(pieza)
    if not pieza.video_subido:
        puntos.append(('error', TEXTO_SIN_VIDEO))
    else:
        segundos, minimo, maximo = datos.get('segundos'), *VIDEO_SEGUNDOS
        if not isinstance(segundos, int) or not minimo <= segundos <= maximo:
            puntos.append(('error', f'El video debe durar de {minimo} s a {maximo // 60} min: vuelve a subirlo.'))
        else:
            medidas = f' · {datos["ancho"]} × {datos["alto"]}' if datos.get('ancho') and datos.get('alto') else ''
            puntos.append(('ok', f'Video de {_segundos(segundos)}{medidas}'))
    for red in [r for r in REDES_REEL if any(d.red == r for d in destinos)]:
        motivo = motivo_video_en_red(red, datos) if pieza.video_subido else ''
        puntos.append(('error', f'{motivo} Quita la cuenta o sube otro video.') if motivo
                      else ('ok', f'{NOMBRE_RED[red]}: sale como reel'))
    texto = pieza.texto or ''
    en_tiktok = ' (es la descripción en TikTok)' if any(d.red in REDES_VIDEO for d in destinos) else ''
    puntos.append(('ok' if len(texto) <= LARGO_TITULO else 'error',
                   f'Texto: {_miles(len(texto))} de {_miles(LARGO_TITULO)} caracteres{en_tiktok}'))
    hashtags = len(_HASHTAG.findall(texto))
    if any(d.red == 'instagram' for d in destinos) and hashtags > limites_ig()[1]:
        puntos.append(('error', f'{hashtags} hashtags: Instagram acepta hasta {limites_ig()[1]}'))
    return puntos


def modo_tiktok(pieza):
    """'directo' (Direct Post, `video.publish`) o 'borrador' (a la bandeja de la app, `video.upload`)."""
    return 'borrador' if opciones_tiktok(pieza).get('modo') == 'borrador' else 'directo'


def _revision_tiktok(pieza, destinos):
    """Puntos de TikTok de cualquier tipo: que el tipo lo acepte (video, foto o carrusel de fotos), la imagen de una
    foto, el largo del texto, la privacidad elegida (en Publicar directo) y el aviso de la auditoría."""
    if not any(d.red in REDES_VIDEO for d in destinos):
        return []
    if pieza.tipo not in TIPOS_TIKTOK:
        return [('error', TEXTO_TIKTOK_TIPOS)]
    from tiktok.api_contenido import LARGO_DESCRIPCION_FOTO
    puntos, opciones = [], opciones_tiktok(pieza)
    if pieza.tipo == 'publicacion' and not pieza.imagen:
        puntos.append(('error', TEXTO_TIKTOK_SIN_IMAGEN))
    if pieza.tipo != 'video' and len(pieza.texto or '') > LARGO_DESCRIPCION_FOTO:
        puntos.append(('error', f'TikTok acepta hasta {_miles(LARGO_DESCRIPCION_FOTO)} caracteres en una publicación de '
                                f'fotos.'))
    if modo_tiktok(pieza) == 'borrador':
        puntos.append(('ok', 'TikTok: se envía como borrador a la bandeja de la app; ahí le pones música y lo publicas'))
        return puntos
    if opciones.get('privacidad'):
        puntos.append(('ok', f'Quién lo ve en TikTok: {nombre_privacidad(opciones["privacidad"])}'))
    else:
        puntos.append(('error', 'Elige quién puede verlo en TikTok: edita la pieza.'))
    if not tiktok_auditada():
        puntos.append(('aviso', TEXTO_SIN_AUDITORIA))
    return puntos


def _lineas_tiktok(pieza, destinos):
    """«Esto es lo que pasará» en TikTok: una línea por cuenta según el modo (directo o borrador) y el tipo (video o
    fotos), la etiqueta comercial, cuánto tarda y el aviso de la auditoría. Vacío si la pieza no va a TikTok."""
    opciones = opciones_tiktok(pieza)
    borrador = modo_tiktok(pieza) == 'borrador'
    video = pieza.tipo == 'video'
    segundos = datos_video(pieza).get('segundos')
    fotos = len(medios_de(pieza)) if pieza.tipo == 'carrusel' else 1
    que = ((f'tu video de {_segundos(segundos)}' if isinstance(segundos, int) else 'tu video') if video
           else (f'una publicación de fotos con {fotos} fotos' if fotos > 1 else 'una publicación con tu foto'))
    lineas = []
    for destino in destinos:
        if destino.red not in REDES_VIDEO:
            continue
        usuario = f' · @{opciones["usuario"]}' if opciones.get('usuario') else ''
        cuenta = f'TikTok ({nombre_cuenta(destino.sesion)}{usuario})'
        if borrador:
            lineas.append(f'{cuenta}: {que} llega como borrador a la bandeja de la app de TikTok. Toca la notificación en '
                          f'la app, ponle música de TikTok si quieres y publícalo desde ahí. Aquí quedará «Enviado a TikTok '
                          f'como borrador».')
            continue
        claves = (('comentarios', 'comentarios'), ('duo', 'dúos'), ('stitch', 'stitch')) if video else (
            ('comentarios', 'comentarios'),)
        permitidas = [nombre for clave, nombre in claves if opciones.get(clave)]
        sonido = ('Sale con el audio que trae tu video.' if video else (
            'TikTok le añade una canción recomendada (puedes cambiarla en la app).' if opciones.get('musica')
            else 'Sale sin música.'))
        lineas.append(f'{cuenta}: se publica {que} con el texto como descripción. Quién lo ve: '
                      + (nombre_privacidad(opciones.get('privacidad')) or 'sin elegir') + '. '
                      + (f'Permite {_y(permitidas)}.' if permitidas else
                         ('Sin comentarios, dúos ni stitch.' if video else 'Sin comentarios.')) + f' {sonido}')
        if opciones.get('contenido_marca'):
            lineas.append('TikTok lo etiqueta como «Colaboración pagada».')
        elif opciones.get('marca_propia'):
            lineas.append('TikTok lo etiqueta como «Contenido promocional».')
    if not lineas:
        return []
    lineas.append(TEXTO_PROCESO_TIKTOK)
    if not borrador and not tiktok_auditada():
        lineas.append(TEXTO_SIN_AUDITORIA)
    return lineas


def _que_pasara_video(pieza, destinos):
    """Lo de Instagram y Facebook (sale como reel), lo de TikTok, la hora y cuándo se borra el video del servidor."""
    lineas = _que_pasara_reel(pieza, destinos) + _lineas_tiktok(pieza, destinos)
    if not lineas:
        return []
    if pieza.programada_para and all(d.red in REDES_VIDEO for d in destinos):
        lineas.append(gettext('Sale solo el %(fecha)s a las %(hora)s; si TikTok falla, se reintenta hasta %(tolerancia)s '
                              'después y nunca sale tarde.') % _datos_salida(pieza))
    elif pieza.programada_para:
        lineas.append(gettext('Sale solo el %(fecha)s a las %(hora)s; si la red falla, se reintenta hasta '
                              '%(tolerancia)s después y nunca sale tarde.') % _datos_salida(pieza))
    lineas.append(gettext('El video se borra del servidor 30 días después de publicado.'))
    return lineas


def cliente_de(destinos):
    """Id del dueño de las cuentas de la pieza (el cliente): sobre él se cuenta el tope de reels."""
    destinos = sorted(destinos, key=lambda d: d.sesion_id)
    return destinos[0].sesion.usuario_id if destinos else None


def limite_reels(cliente_id):
    """Reels por mes del cliente: `ParametroSistema` `planificador_reels_mes_u<id>` (por cliente) o
    `planificador_reels_mes` (plan base); si no hay, 10."""
    from seguridad.models import ParametroSistema
    for clave in (f'{PARAMETRO_REELS_MES}_u{cliente_id}', PARAMETRO_REELS_MES):
        try:
            valor = int(ParametroSistema.valor_de(clave, None))
        except (TypeError, ValueError):
            continue
        if valor >= 0:
            return valor
    return REELS_MES


def cupo_reels(cliente_id, ahora=None):
    """Tope del mes del cliente (desde el día 1 en hora local): límite, usados (los armados del mes, salvo los que fallaron
    por el sistema; uno que el cliente descartó mientras se armaba sí cuenta), los que quedan y cuántos tiene en cola o
    armándose."""
    from .models import TrabajoVideo
    ahora = ahora or timezone.now()
    from django.conf import settings
    local = ahora
    if timezone.is_aware(ahora):
        local = timezone.localtime(ahora) if settings.USE_TZ else timezone.make_naive(ahora)
    inicio = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    propios = TrabajoVideo.objects.filter(cliente_id=cliente_id, status=True)
    limite = limite_reels(cliente_id)
    usados = (propios.filter(fecha_registro__gte=inicio)
              .exclude(Q(estado='error') & ~Q(motivo_error=TEXTO_PIEZA_CAMBIO)).count())
    siguiente = (inicio.replace(day=28) + timedelta(days=4)).replace(day=1)
    return SimpleNamespace(limite=limite, usados=usados, quedan=max(0, limite - usados),
                           en_cola=propios.filter(estado__in=ACTIVOS_VIDEO).count(),
                           renueva=f'1 de {MESES_REEL[siguiente.month - 1]}')


def bloqueo_cupo(cupo):
    """El motivo por el que no se puede poner otro reel en cola, o ''."""
    if cupo.en_cola >= EN_COLA_POR_CLIENTE:
        return 'Ya tienes un reel en cola: espera a que termine para armar otro.'
    if cupo.quedan <= 0:
        return f'Ya usaste tus {cupo.limite} reels de este mes. Se renuevan el {cupo.renueva}.'
    return ''


def que_pasara_armar(pieza, cupo):
    """"Esto es lo que pasará" al armar el video: qué se arma, el tope del mes, la espera y dónde se guarda."""
    from . import reel as modulo_reel
    from . import reel_clip
    medios = medios_de(pieza)
    _gancho, frases, _cierre = textos_reel(pieza)
    escenas = sorted(int(i) + 1 for i in reel_clip.para_armar(pieza, medios))
    lineas = [f'Se arma un video vertical de {int(modulo_reel.DURACION)} segundos (1080 × 1920) con {len(medios)} '
              f'escenas: el gancho, {len(frases)} frases y el cierre con tu marca.', _linea_musica(pieza),
              f'Esto usará 1 de tus {cupo.limite} reels del mes: llevas {cupo.usados} y te quedarán '
              f'{max(0, cupo.quedan - 1)}.',
              'Se pone en cola y tarda unos 2 minutos. Puedes seguir trabajando: aquí verás cuándo está listo.',
              'Después lo revisas y lo apruebas para que salga a su hora en Instagram y Facebook.',
              'El video se guarda en el servidor: se borra 30 días después de publicado, o 24 horas después si '
              'descartas la pieza.']
    if escenas:
        nombres = ' y '.join(str(e) for e in escenas)
        lineas.insert(2, f'{"Las escenas" if len(escenas) > 1 else "La escena"} {nombres} '
                         f'{"van" if len(escenas) > 1 else "va"} con tu clip de video con IA, sin su sonido. Si un clip '
                         f'falla al armar, esa escena sale con su imagen.')
    return lineas


def _que_pasara_reel(pieza, destinos):
    if not video_de_reel(pieza):
        return []
    segundos = pieza.duracion_seg or datos_video(pieza).get('segundos') or '—'
    lineas = []
    for destino in destinos:
        cuenta = nombre_cuenta(destino.sesion)
        if destino.red == 'instagram':
            lineas.append(f'Instagram ({cuenta}): sale un reel de {segundos} s con el texto; también se ve en la '
                          f'cuadrícula del perfil. Instagram procesa el video unos minutos antes de publicarlo y cuenta '
                          f'como una publicación en el cupo diario.')
        elif destino.red == 'facebook':
            lineas.append(f'Facebook ({cuenta}): sale un reel de la página de {segundos} s con el texto'
                          + (' y el enlace al final.' if pieza.enlace else '.'))
    return lineas


def que_pasara(pieza, destinos):
    """"Esto es lo que pasará" al aprobar un carrusel o un reel con su video: una línea por cuenta, la hora y, en el
    reel, cuándo se borra el MP4. Vacío para otros tipos."""
    if pieza.tipo == 'video':
        return _que_pasara_video(pieza, destinos)
    if pieza.tipo == 'reel':
        lineas = _que_pasara_reel(pieza, destinos)
        if not lineas:
            return []
        if pieza.programada_para:
            lineas.append(gettext('Sale solo el %(fecha)s a las %(hora)s; si Meta falla, se reintenta hasta %(tolerancia)s '
                                  'después y nunca sale tarde.') % _datos_salida(pieza))
        lineas.append(gettext('El video se borra del servidor 30 días después de publicado.'))
        return lineas
    if historia_en_video(pieza):
        segundos = datos_video(pieza).get('segundos')
        duracion = f' de {_segundos(segundos)}' if isinstance(segundos, int) else ''
        lineas = [f'{NOMBRE_RED[d.red]} ({nombre_cuenta(d.sesion)}): sale 1 historia en video{duracion}, sin texto ni '
                  f'enlace; se ve 24 horas. La red procesa el video unos minutos antes de publicarlo.'
                  for d in destinos if d.red in REDES_HISTORIA]
        if lineas and pieza.programada_para:
            lineas.append(gettext('Sale sola el %(fecha)s a las %(hora)s; si la red falla, se reintenta hasta '
                                  '%(tolerancia)s después y nunca sale tarde.') % _datos_salida(pieza))
        if lineas:
            lineas.append(gettext('El video se borra del servidor 30 días después de publicado.'))
        return lineas
    if pieza.tipo == 'publicacion':
        lineas = _lineas_tiktok(pieza, destinos)
        if lineas and pieza.programada_para:
            lineas.append(gettext('Sale sola el %(fecha)s a las %(hora)s; si la red falla, se reintenta hasta '
                                  '%(tolerancia)s después y nunca sale tarde.') % _datos_salida(pieza))
        return lineas
    if pieza.tipo != 'carrusel':
        return []
    cantidad = len(medios_de(pieza))
    lineas = []
    for destino in destinos:
        cuenta = nombre_cuenta(destino.sesion)
        if destino.red == 'instagram':
            lineas.append(f'Instagram ({cuenta}): sale un carrusel con {cantidad} imágenes en este orden y el texto. '
                          f'Cuenta como una publicación en el cupo diario de Instagram.')
        elif destino.red == 'facebook':
            lineas.append(f'Facebook ({cuenta}): sale una publicación con {cantidad} fotos en este orden y el texto'
                          + (', con el enlace al final.' if pieza.enlace else '.'))
    lineas.extend(_lineas_tiktok(pieza, destinos))
    if pieza.programada_para:
        lineas.append(gettext('Sale sola el %(fecha)s a las %(hora)s; si Meta falla, se reintenta hasta %(tolerancia)s '
                              'después y nunca sale tarde.') % _datos_salida(pieza))
    return lineas


def _datos_salida(pieza):
    return {'fecha': f'{pieza.programada_para:%d/%m/%Y}', 'hora': f'{pieza.programada_para:%H:%M}',
            'tolerancia': texto_tolerancia(pieza.tipo)}


def revision(pieza, destinos, medidas=None, ahora=None):
    """Revisión antes de publicar: lista de (nivel, texto) con nivel 'ok', 'aviso' o 'error'. Los 'error' impiden
    aprobar; los 'aviso' no (una cuenta caída se puede reconectar antes de la hora)."""
    ahora = ahora or timezone.now()
    puntos = []
    if not destinos:
        puntos.append(('error', 'Elige al menos una cuenta destino.'))
    if pieza.tipo not in TIPOS_HABILITADOS and pieza.tipo != 'reel':
        puntos.append(('error', TEXTO_TIPO_NO_DISPONIBLE))
    if pieza.tipo == 'historia':
        puntos.extend(_revision_historia(pieza, destinos, medidas))
    elif pieza.tipo == 'carrusel':
        puntos.extend(_revision_carrusel(pieza, destinos))
    elif pieza.tipo == 'reel':
        puntos.extend(_revision_reel(pieza, destinos))
    elif pieza.tipo == 'video':
        puntos.extend(_revision_video_subido(pieza, destinos))
    else:
        puntos.extend(_revision_publicacion(pieza, destinos, medidas))
    puntos.extend(_revision_tiktok(pieza, destinos))
    for destino in destinos:
        nombre = nombre_cuenta(destino.sesion)
        problema = cuenta_lista(destino.sesion)
        if problema == 'cuenta_eliminada':
            puntos.append(('error', f'{nombre}: la cuenta se eliminó; quítala de la pieza'))
        elif problema:
            puntos.append(('aviso', f'{nombre}: no está conectada; reconéctala en Conexiones antes de la hora'))
        else:
            puntos.append(('ok', f'{nombre} conectada'))
    if pieza.estado == 'borrador' and pieza.programada_para and pieza.programada_para <= ahora:
        puntos.append(('error', 'La hora ya pasó: elige una nueva.'))
    return puntos


def bloqueantes(puntos):
    return [texto for nivel, texto in puntos if nivel == 'error']


def convertir_jpeg(archivo):
    """JPEG de hasta ANCHO_JPEG px de ancho y menos de 8 MB (Instagram solo acepta JPEG). Devuelve (ContentFile,
    (ancho, alto)). Lanza ValidationError si no es una imagen legible."""
    from PIL import Image, ImageOps
    try:
        archivo.seek(0)
        imagen = Image.open(archivo)
        if imagen.width * imagen.height > MAXIMO_PIXELES:
            raise ValueError('demasiado grande')
        imagen = ImageOps.exif_transpose(imagen)
        if imagen.mode in ('RGBA', 'LA', 'P'):
            imagen = imagen.convert('RGBA')
            fondo = Image.new('RGB', imagen.size, (255, 255, 255))
            fondo.paste(imagen, mask=imagen.split()[-1])
            imagen = fondo
        else:
            imagen = imagen.convert('RGB')
        if imagen.width > ANCHO_JPEG:
            imagen = imagen.resize((ANCHO_JPEG, max(1, round(imagen.height * ANCHO_JPEG / imagen.width))), Image.LANCZOS)
        for calidad in (88, 80, 70, 60):
            salida = io.BytesIO()
            imagen.save(salida, 'JPEG', quality=calidad, optimize=True, progressive=True)
            if salida.tell() <= MAXIMO_JPEG:
                break
    except ValueError as error:
        if str(error) == 'demasiado grande':
            raise ValidationError('La imagen es demasiado grande: hasta 40 megapíxeles (por ejemplo, 6000 × 6000).')
        raise ValidationError('No se pudo leer la imagen: sube un JPG, PNG o WebP válido.')
    except Exception:
        raise ValidationError('No se pudo leer la imagen: sube un JPG, PNG o WebP válido.')
    return ContentFile(salida.getvalue(), name='imagen.jpg'), imagen.size


def extensiones_imagen(modelo=None):
    from django.core.validators import FileExtensionValidator
    from .models import PublicacionProgramada
    campo = (modelo or PublicacionProgramada)._meta.get_field('imagen')
    return next(v.allowed_extensions for v in campo.validators if isinstance(v, FileExtensionValidator))


def extensiones_carrusel():
    from .models import MedioPublicacion
    return extensiones_imagen(MedioPublicacion)


def _validar_imagen_carrusel(archivo):
    """Valida una imagen nueva del carrusel (extensión y tamaño del modelo, JPEG o PNG de verdad) y la convierte a
    JPEG. Devuelve (ContentFile, (ancho, alto)) o lanza ValidationError."""
    from PIL import Image
    from .models import MedioPublicacion
    otros = [f.name for f in MedioPublicacion._meta.fields if f.name != 'imagen']
    try:
        MedioPublicacion(imagen=archivo).clean_fields(exclude=otros)
    except ValidationError as error:
        raise ValidationError(' '.join(error.message_dict.get('imagen') or error.messages))
    try:
        archivo.seek(0)
        formato = Image.open(archivo).format
    except Exception:
        formato = None
    if formato not in FORMATOS_CARRUSEL:
        raise ValidationError('no es una imagen JPG ni PNG válida.')
    return convertir_jpeg(archivo)


def _cabecera_audio(archivo):
    archivo.seek(0)
    cabeza = archivo.read(12)
    archivo.seek(0)
    if cabeza[:3] == b'ID3' or (len(cabeza) >= 2 and cabeza[0] == 0xFF and (cabeza[1] & 0xE0) == 0xE0):
        return 'mp3'
    if cabeza[4:8] == b'ftyp':
        return 'm4a'
    return ''


def _sondear(archivo, extension):
    from . import reel as modulo_reel
    if hasattr(archivo, 'temporary_file_path'):
        return modulo_reel.sondear_audio(archivo.temporary_file_path())
    with tempfile.NamedTemporaryFile(suffix=f'.{extension}') as temporal:
        archivo.seek(0)
        for parte in archivo.chunks():
            temporal.write(parte)
        temporal.flush()
        archivo.seek(0)
        return modulo_reel.sondear_audio(temporal.name)


def validar_musica(archivo):
    """Valida en el servidor la música del reel: extensión MP3 o M4A, hasta 15 MB, que el contenido sea de verdad ese
    tipo de audio (cabecera y ffprobe) y que dure hasta 10 minutos. Devuelve (extensión, segundos, nombre a mostrar) o
    lanza ValidationError con un mensaje sin rutas."""
    nombre = os.path.basename(str(getattr(archivo, 'name', '') or ''))
    extension = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''
    if extension not in EXTENSIONES_MUSICA:
        raise ValidationError('Sube la música en MP3 o M4A.')
    if (getattr(archivo, 'size', 0) or 0) > MAXIMO_MUSICA_MB * 1024 * 1024:
        raise ValidationError(f'La música pesa más de {MAXIMO_MUSICA_MB} MB.')
    from .models import PublicacionProgramada
    otros = [f.name for f in PublicacionProgramada._meta.fields if f.name != 'musica']
    try:
        PublicacionProgramada(musica=archivo).clean_fields(exclude=otros)
    except ValidationError as error:
        raise ValidationError(error.message_dict.get('musica') or error.messages)
    if _cabecera_audio(archivo) != extension:
        raise ValidationError(f'El archivo no es un audio {extension.upper()} válido.')
    datos = _sondear(archivo, extension)
    formatos = ('mp3',) if extension == 'mp3' else ('mp4', 'm4a', 'mov')
    if datos is None or not any(f in datos[0] for f in formatos):
        raise ValidationError(f'El archivo no es un audio {extension.upper()} válido.')
    if datos[1] > MAXIMO_MUSICA_SEG:
        raise ValidationError(f'La música dura {int(datos[1] // 60)} min: sube una de hasta '
                              f'{MAXIMO_MUSICA_SEG // 60} minutos.')
    visible = re.sub(r'[\x00-\x1f]', '', nombre)[:80]
    return extension, round(datos[1]), visible


def _cabecera_video(archivo):
    """'mp4' (también MOV: los dos son contenedores ISO con `ftyp`), 'webm' (EBML) o ''."""
    archivo.seek(0)
    cabeza = archivo.read(12)
    archivo.seek(0)
    if cabeza[4:8] == b'ftyp':
        return 'mp4'
    if cabeza[:4] == b'\x1a\x45\xdf\xa3':
        return 'webm'
    return ''


def _sondear_video(archivo, extension):
    from . import reel as modulo_reel
    if hasattr(archivo, 'temporary_file_path'):
        return modulo_reel.sondear_video(archivo.temporary_file_path())
    with tempfile.NamedTemporaryFile(suffix=f'.{extension}') as temporal:
        archivo.seek(0)
        for parte in archivo.chunks():
            temporal.write(parte)
        temporal.flush()
        archivo.seek(0)
        return modulo_reel.sondear_video(temporal.name)


def validar_video(archivo):
    """Valida en el servidor el video que sube la persona: extensión MP4, MOV o WebM (`TIPOS_VIDEO` de TikTok), hasta
    `MAXIMO_VIDEO_SUBIDO_MB` (el tope que deja pasar el sitio), cabecera real, que ffprobe lo lea como video y que dure de
    3 s a 10 min (el máximo de TikTok para apps). Devuelve las medidas para `opciones_red['video']` o lanza
    ValidationError con un mensaje sin rutas."""
    from tiktok.api_contenido import TIPOS_VIDEO
    from .models import PublicacionProgramada
    nombre = os.path.basename(str(getattr(archivo, 'name', '') or ''))
    extension = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''
    if extension not in TIPOS_VIDEO:
        raise ValidationError('Sube el video en MP4, MOV o WebM.')
    tamano = getattr(archivo, 'size', 0) or 0
    if tamano > MAXIMO_VIDEO_SUBIDO_MB * 1024 * 1024:
        raise ValidationError(f'El video pesa más de {MAXIMO_VIDEO_SUBIDO_MB} MB: súbelo más liviano.')
    otros = [f.name for f in PublicacionProgramada._meta.fields if f.name != 'video_subido']
    try:
        PublicacionProgramada(video_subido=archivo).clean_fields(exclude=otros)
    except ValidationError as error:
        raise ValidationError(error.message_dict.get('video_subido') or error.messages)
    if _cabecera_video(archivo) != ('webm' if extension == 'webm' else 'mp4'):
        raise ValidationError(f'El archivo no es un video {extension.upper()} válido.')
    datos = _sondear_video(archivo, extension)
    if datos is None:
        raise ValidationError(f'El archivo no es un video {extension.upper()} válido.')
    segundos = int(round(datos['duracion']))
    minimo, maximo = VIDEO_SEGUNDOS
    if not minimo <= segundos <= maximo:
        raise ValidationError(f'El video dura {_segundos(segundos)}: debe durar de {minimo} s a {maximo // 60} min.')
    return {'segundos': segundos, 'ancho': datos['ancho'], 'alto': datos['alto'], 'extension': extension,
            'bytes': tamano, 'nombre': re.sub(r'[\x00-\x1f]', '', nombre)[:80]}


def _linea(valor):
    return ' '.join(str(valor or '').split())[:LIMITE_FRASE]


class PiezaForm(forms.Form):
    titulo = forms.CharField(label='Título', max_length=120)
    texto = forms.CharField(label='Texto', required=False, max_length=LIMITE_TEXTO, widget=forms.Textarea(attrs={'rows': 7}))
    enlace = forms.URLField(label='Enlace', required=False, max_length=500)
    imagen = forms.ImageField(label='Imagen', required=False)
    cuentas = forms.ModelMultipleChoiceField(label='Cuentas destino', queryset=None, widget=forms.CheckboxSelectMultiple,
                                             error_messages={'required': 'Elige al menos una cuenta destino.'})
    programada_para = forms.DateTimeField(label='Fecha y hora', input_formats=[FORMATO_FECHA],
                                          widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}, format=FORMATO_FECHA))
    tipo = forms.ChoiceField(label='Tipo', choices=TIPOS_FORMULARIO, initial='publicacion')
    orden_medios = forms.CharField(required=False, max_length=400, widget=forms.HiddenInput)
    gancho = forms.CharField(label='Gancho', required=False, max_length=LIMITE_FRASE)
    frase_1 = forms.CharField(label='Frase 1', required=False, max_length=LIMITE_FRASE)
    frase_2 = forms.CharField(label='Frase 2', required=False, max_length=LIMITE_FRASE)
    frase_3 = forms.CharField(label='Frase 3', required=False, max_length=LIMITE_FRASE)
    cierre = forms.CharField(label='Cierre', required=False, max_length=LIMITE_FRASE)
    musica = forms.FileField(label='Música', required=False)
    derechos_musica = forms.BooleanField(label=TEXTO_DERECHOS, required=False)
    quitar_musica = forms.BooleanField(label='Quitar la música', required=False)
    video_subido = forms.FileField(label='Video', required=False)
    origen_reel = forms.ChoiceField(label='Cómo haces el reel', required=False, choices=ORIGENES_REEL)
    tiktok_privacidad = forms.CharField(label='Quién puede verlo en TikTok', required=False, max_length=30)
    tiktok_comentarios = forms.BooleanField(label='Permitir comentarios', required=False)
    tiktok_duo = forms.BooleanField(label='Permitir dúos', required=False)
    tiktok_stitch = forms.BooleanField(label='Permitir stitch', required=False)
    tiktok_divulgar = forms.BooleanField(label='Revelar contenido comercial', required=False)
    tiktok_marca_propia = forms.BooleanField(label='Tu marca', required=False)
    tiktok_contenido_marca = forms.BooleanField(label='Contenido de marca', required=False)
    tiktok_modo = forms.ChoiceField(label='Cómo se envía a TikTok', required=False, choices=MODOS_TIKTOK)
    tiktok_musica = forms.BooleanField(label='Añadir música automáticamente', required=False)
    yt_titulo = forms.CharField(label='Título en YouTube', required=False, max_length=100)
    yt_etiquetas = forms.CharField(label='Etiquetas de YouTube (separadas por comas)', required=False, max_length=500)
    yt_privacidad = forms.ChoiceField(label='Quién puede verlo en YouTube', required=False, choices=OPCIONES_PRIVACIDAD_YT)
    yt_para_ninos = forms.ChoiceField(label='¿Está hecho para niños?', required=False, choices=OPCIONES_SI_NO)
    yt_sintetico = forms.ChoiceField(label='¿Tiene contenido alterado o sintético realista?', required=False,
                                     choices=OPCIONES_SI_NO)
    yt_promocion = forms.ChoiceField(label='¿Tiene promoción pagada?', required=False, choices=OPCIONES_SI_NO)
    yt_notificar = forms.BooleanField(label='Avisar a los suscriptores', required=False)

    def __init__(self, *args, usuario=None, pieza=None, ahora=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.video_nuevo, self.opciones_tiktok, self.opciones_youtube = None, {}, {}
        self.pieza, self.ahora, self.jpeg = pieza, ahora or timezone.now(), None
        self.carrusel, self.carrusel_cambio, self.errores_carrusel = [], False, []
        self.guion_reel, self.musica_nueva, self.usuario = None, None, usuario
        self.reel_subido, self.medidas_reel, self.historia_video = False, None, False
        self.textos_red, self.textos_red_envia = {}, False
        self.fields['texto_por_red'] = forms.BooleanField(required=False)
        self.fields['texto_por_red_envia'] = forms.BooleanField(required=False)
        for red in NOMBRE_RED:
            self.fields[f'texto_red_{red}'] = forms.CharField(required=False, max_length=LIMITE_TEXTO)
        self.fields['cuentas'].queryset = cuentas_para(usuario, pieza)
        self.fields['imagen'].widget.attrs['accept'] = ','.join(f'.{e}' for e in extensiones_imagen())
        self.fields['tipo'].help_text = AYUDA_TIPO
        self.tolerancia_historia = texto_tolerancia('historia')

    def clean_imagen(self):
        archivo = self.cleaned_data.get('imagen')
        if not archivo:
            return None
        from .models import PublicacionProgramada
        otros = [f.name for f in PublicacionProgramada._meta.fields if f.name != 'imagen']
        try:
            PublicacionProgramada(imagen=archivo).clean_fields(exclude=otros)
        except ValidationError as error:
            raise forms.ValidationError(error.message_dict.get('imagen') or error.messages)
        self.jpeg = convertir_jpeg(archivo)
        return archivo

    def clean_texto(self):
        return (self.cleaned_data.get('texto') or '').replace('\r\n', '\n').replace('\r', '\n')

    def clean_programada_para(self):
        valor = self.cleaned_data['programada_para']
        if valor <= self.ahora:
            raise forms.ValidationError('Elige una fecha y hora futura.')
        if self.data.get('aprobar') != '1' and valor < self.ahora + timedelta(minutes=MARGEN_APROBAR_MINUTOS):
            raise forms.ValidationError(TEXTO_MARGEN_APROBAR)
        return valor

    def clean(self):
        datos = super().clean()
        cuentas = datos.get('cuentas') or []
        redes = {PROVEEDOR_RED.get(c.proveedor) for c in cuentas}
        texto = datos.get('texto') or ''
        self._limpiar_textos_red(datos, redes)
        if self.jpeg:
            medidas = self.jpeg[1]
        elif self.pieza is not None and self.pieza.imagen:
            medidas = dimensiones(self.pieza)
        else:
            medidas = None
        if datos.get('tipo') == 'video':
            self.jpeg = None
            self._limpiar_video(datos, cuentas, redes, texto)
            return datos
        if 'linkedin' in redes and len(texto) > LIMITE_TEXTO_LINKEDIN:
            self.add_error('texto', f'LinkedIn acepta hasta {_miles(LIMITE_TEXTO_LINKEDIN)} caracteres.')
        oauth_ajenas = sorted({NOMBRE_RED[r] for r in redes & set(REDES_LI_YT)
                               if datos.get('tipo') not in TIPOS_POR_RED_OAUTH[r]})
        if oauth_ajenas:
            self.add_error('cuentas', f'{_y(oauth_ajenas)} no recibe este tipo: LinkedIn admite publicación y video; '
                                      f'YouTube, solo video.')
        if 'tiktok' in redes and datos.get('tipo') not in TIPOS_TIKTOK:
            self.add_error('cuentas', TEXTO_TIKTOK_TIPOS)
        elif 'tiktok' in redes:
            self._limpiar_tiktok(datos, cuentas, texto)
        if datos.get('tipo') == 'carrusel':
            self.jpeg = None
            self._limpiar_carrusel(datos, redes, texto)
            return datos
        if datos.get('tipo') == 'reel' and self._origen_reel(datos) == 'subido':
            self.jpeg = None
            self._limpiar_reel_subido(datos, redes, texto)
            return datos
        if datos.get('tipo') == 'reel':
            self.jpeg = None
            self._limpiar_carrusel(datos, redes, texto, reel=True)
            self._limpiar_reel(datos)
            return datos
        if datos.get('tipo') == 'historia' and (datos.get('video_subido') or (
                self.pieza is not None and historia_en_video(self.pieza) and not self.jpeg)):
            self._limpiar_historia_video(datos, redes)
            return datos
        if datos.get('tipo') == 'historia':
            if medidas is None:
                self.add_error('imagen', TEXTO_HISTORIA_SIN_IMAGEN)
        elif 'tiktok' in redes and medidas is None:
            self.add_error('imagen', TEXTO_TIKTOK_SIN_IMAGEN)
        elif 'instagram' in redes:
            if medidas is None:
                self.add_error('imagen', 'Instagram necesita una imagen.')
            elif not proporcion_valida_ig(*medidas):
                self.add_error('imagen', error_imagen_feed(*medidas))
            if len(texto) > limites_ig()[0]:
                self.add_error('texto', f'Instagram acepta hasta {_miles(limites_ig()[0])} caracteres.')
            if len(_HASHTAG.findall(texto)) > limites_ig()[1]:
                self.add_error('texto', f'Instagram acepta hasta {limites_ig()[1]} hashtags.')
        if not texto and medidas is None and not datos.get('enlace') and not self.errors:
            raise forms.ValidationError('Escribe un texto, agrega un enlace o sube una imagen.')
        return datos

    def _limpiar_textos_red(self, datos, redes):
        """Los textos que salen solo en una red («Adaptar el texto a cada red»). Solo si el formulario los envía
        (`texto_por_red_envia`): sin ese aviso (el formulario de antes, «Generar con IA») no se toca lo ya guardado.
        Cada texto debe caber en su red; el que es igual al general no se guarda."""
        from . import planificador_redes
        self.textos_red_envia = bool(datos.get('texto_por_red_envia'))
        self.textos_red = {}
        tipo = datos.get('tipo')
        if not self.textos_red_envia or not datos.get('texto_por_red') or tipo == 'historia':
            return
        general = (datos.get('texto') or '').strip()
        for red in sorted(r for r in redes if r in NOMBRE_RED):
            propio = (datos.get(f'texto_red_{red}') or '').replace('\r\n', '\n').replace('\r', '\n').strip()
            if not propio or propio == general:
                continue
            campo = f'texto_red_{red}'
            ficha = planificador_redes.como_sale(red, tipo)
            try:
                validar_texto_red(red, propio, tipo)
            except CambioNoPermitido as error:
                self.add_error(campo, str(error))
                continue
            if ficha is not None and ficha.limite and len(propio) > ficha.limite:
                self.add_error(campo, f'{NOMBRE_RED[red]} acepta hasta {_miles(ficha.limite)} caracteres.')
                continue
            self.textos_red[red] = propio

    def _limpiar_video(self, datos, cuentas, redes, texto):
        """Video propio, validado en el servidor: las redes (TikTok, LinkedIn y YouTube como video; Instagram y Facebook
        como reel, con su tope en `motivo_video_en_red`), el video (nuevo o el que ya tiene la pieza, de 3 s a 10 min)
        y el texto de hasta 2.200 caracteres (en Instagram, también 30 hashtags). Las opciones de TikTok, en
        `_limpiar_tiktok`."""
        from tiktok.api_contenido import LARGO_TITULO
        ajenas = sorted({NOMBRE_RED.get(r, r) for r in redes if r not in REDES_DEL_VIDEO})
        if ajenas:
            self.add_error('cuentas', TEXTO_VIDEO_SOLO_TIKTOK % ', '.join(ajenas))
        if 'tiktok' in redes and len(texto) > LARGO_TITULO:
            self.add_error('texto', f'TikTok acepta hasta {_miles(LARGO_TITULO)} caracteres.')
        archivo, medidas = datos.get('video_subido'), None
        if archivo:
            try:
                medidas = validar_video(archivo)
                self.video_nuevo = (archivo, medidas)
            except ValidationError as error:
                self.add_error('video_subido', error.messages)
        elif self.pieza is not None and self.pieza.tipo == 'video' and self.pieza.video_subido:
            medidas = datos_video(self.pieza)
        else:
            self.add_error('video_subido', TEXTO_SIN_VIDEO)
        if 'tiktok' in redes:
            self._limpiar_tiktok(datos, cuentas, texto, medidas)
        if not redes & set(REDES_DEL_VIDEO):
            self.add_error('cuentas', TEXTO_UNA_VIDEO)
        for red in [r for r in REDES_REEL if r in redes]:
            motivo = motivo_video_en_red(red, medidas)
            if motivo:
                self.add_error('video_subido', f'{motivo} Quita la cuenta o sube otro video.')
        if 'instagram' in redes:
            if len(texto) > limites_ig()[0]:
                self.add_error('texto', f'Instagram acepta hasta {_miles(limites_ig()[0])} caracteres.')
            if len(_HASHTAG.findall(texto)) > limites_ig()[1]:
                self.add_error('texto', f'Instagram acepta hasta {limites_ig()[1]} hashtags.')
        if 'linkedin' in redes and medidas and medidas.get('extension') not in EXTENSIONES_VIDEO_LINKEDIN:
            self.add_error('video_subido', TEXTO_LINKEDIN_MP4)
        if 'linkedin' in redes and medidas:
            peso, segundos = medidas.get('bytes') or 0, medidas.get('segundos') or 0
            if not LINKEDIN_VIDEO_BYTES[0] <= peso <= LINKEDIN_VIDEO_BYTES[1]:
                self.add_error('video_subido', 'LinkedIn acepta videos de 75 KB a 500 MB.')
            if not LINKEDIN_VIDEO_SEGUNDOS[0] <= segundos <= LINKEDIN_VIDEO_SEGUNDOS[1]:
                self.add_error('video_subido', 'LinkedIn acepta videos de 3 s a 30 min.')
        if 'youtube' in redes and medidas and (medidas.get('segundos') or 0) > YOUTUBE_VIDEO_SEGUNDOS_SIN_VERIFICAR:
            self.add_error('video_subido', 'YouTube acepta hasta 15 min si el canal no está verificado.')
        if 'linkedin' in redes and len(texto) > LIMITE_TEXTO_LINKEDIN:
            self.add_error('texto', f'LinkedIn acepta hasta {_miles(LIMITE_TEXTO_LINKEDIN)} caracteres.')
        if 'youtube' in redes:
            self._limpiar_youtube(datos, texto, archivo or (self.pieza.video_subido if self.pieza is not None else None))

    def _limpiar_historia_video(self, datos, redes):
        """Historia en video (llega un video o la historia ya lo tiene y no llega otra imagen), validada en el
        servidor: solo Instagram y Facebook y el video (nuevo o el que ya tiene) con el tope de cada red
        (`motivo_video_en_red` con tipo 'historia': de 3 a 60 s; en Facebook, vertical 9:16). La imagen, si llega, queda
        de miniatura."""
        ajenas = sorted({NOMBRE_RED.get(r, r) for r in redes if r not in REDES_HISTORIA})
        if ajenas:
            self.add_error('cuentas', f'Las historias solo salen en Instagram y Facebook: quita {", ".join(ajenas)}.')
        archivo = datos.get('video_subido')
        if archivo:
            try:
                medidas = validar_video(archivo)
            except ValidationError as error:
                self.add_error('video_subido', error.messages)
                return
        else:
            medidas = datos_video(self.pieza)
        for red in [r for r in REDES_HISTORIA if r in redes]:
            motivo = motivo_video_en_red(red, medidas, 'historia')
            if motivo:
                self.add_error('video_subido', f'{motivo} Quita la cuenta o sube otro video.')
        self.historia_video = True
        if archivo:
            self.video_nuevo = (archivo, medidas)

    def _origen_reel(self, datos):
        """'subido' o 'armado'. Sin la opción en el envío (una pantalla abierta antes del cambio), lo deduce: subido si
        llega un video o si la pieza ya es un reel con video propio; si no, armado."""
        if datos.get('origen_reel'):
            return datos['origen_reel']
        return 'subido' if datos.get('video_subido') or (self.pieza is not None and reel_subido(self.pieza)) else 'armado'

    def _limpiar_reel_subido(self, datos, redes, texto):
        """Reel con el video propio, validado en el servidor: solo Instagram y Facebook, el texto como en el feed y el
        video (nuevo o el que ya tiene el reel) con las reglas de `errores_reel_subido`. Las imágenes del armado se quitan
        al guardar."""
        ajenas = sorted({NOMBRE_RED.get(r, r) for r in redes if r not in REDES_REEL})
        if ajenas:
            self.add_error('cuentas', f'El reel solo sale en Instagram y Facebook: quita {", ".join(ajenas)}.')
        if 'instagram' in redes:
            if len(texto) > limites_ig()[0]:
                self.add_error('texto', f'Instagram acepta hasta {_miles(limites_ig()[0])} caracteres.')
            if len(_HASHTAG.findall(texto)) > limites_ig()[1]:
                self.add_error('texto', f'Instagram acepta hasta {limites_ig()[1]} hashtags.')
        archivo, medidas = datos.get('video_subido'), None
        if archivo:
            try:
                medidas = validar_video(archivo)
            except ValidationError as error:
                self.add_error('video_subido', error.messages)
                return
        elif self.pieza is not None and self.pieza.video_subido:
            medidas = datos_video(self.pieza)
        else:
            self.add_error('video_subido', TEXTO_REEL_SIN_VIDEO)
            return
        errores = errores_reel_subido(medidas)
        if errores:
            self.add_error('video_subido', errores)
            return
        self.reel_subido, self.medidas_reel = True, medidas
        if archivo:
            self.video_nuevo = (archivo, medidas)
        self.carrusel_cambio = bool(self.pieza is not None and medios_de(self.pieza))

    def _limpiar_youtube(self, datos, texto, archivo):
        """Lo que pide YouTube con las mismas reglas y textos de la pantalla de YouTube (`youtube.views._validar`):
        título, descripción (el texto de la pieza), etiquetas, privacidad elegida sin valor por defecto y las tres
        declaraciones obligatorias (para niños, contenido alterado o sintético y promoción pagada)."""
        from youtube.views import _validar
        campos = {'titulo': datos.get('yt_titulo'), 'descripcion': texto, 'etiquetas': datos.get('yt_etiquetas'),
                  'privacidad': datos.get('yt_privacidad'), 'para_ninos': datos.get('yt_para_ninos'),
                  'sintetico': datos.get('yt_sintetico'), 'promocion': datos.get('yt_promocion'),
                  'notificar': 'si' if datos.get('yt_notificar') else 'no'}
        metadatos, errores = _validar(campos, archivo or None)
        for campo, mensaje in errores.items():
            self.add_error('texto' if campo == 'descripcion' else 'video_subido' if campo == 'archivo'
                           else f'yt_{campo}', mensaje)
        if not errores:
            self.opciones_youtube = {c: metadatos[c] for c in ('titulo', 'etiquetas', 'privacidad', 'para_ninos',
                                                               'sintetico', 'promocion', 'notificar')}

    def _limpiar_tiktok(self, datos, cuentas, texto, medidas=None):
        """Opciones de TikTok contra lo que TikTok dice de la cuenta en este momento (`creator_info`): una sola cuenta;
        el modo (Publicar directo o Enviar como borrador); en directo, privacidad elegida entre las que devuelve (sin
        valor por defecto), interacciones que la cuenta permite (dúo y stitch solo en video), contenido comercial
        completo (y el de marca, nunca privado) y música automática (solo fotos); la duración máxima del video y, en
        fotos, el texto de hasta 4.000 caracteres. Content Sharing Guidelines:
        https://developers.tiktok.com/doc/content-sharing-guidelines"""
        from tiktok.api_contenido import LARGO_DESCRIPCION_FOTO, TEXTO_MARCA_PRIVADA
        from .cuentas_oauth import ErrorRed
        tiktoks = [c for c in cuentas if PROVEEDOR_RED.get(c.proveedor) in REDES_VIDEO]
        if len(tiktoks) != 1:
            self.add_error('cuentas', TEXTO_UNA_TIKTOK)
            return
        video = datos.get('tipo') == 'video'
        if not video and len(texto) > LARGO_DESCRIPCION_FOTO:
            self.add_error('texto', f'TikTok acepta hasta {_miles(LARGO_DESCRIPCION_FOTO)} caracteres en una publicación '
                                    f'de fotos.')
        try:
            cuenta = creador_tiktok(tiktoks[0])
        except ErrorRed as error:
            self.add_error('cuentas', f'TikTok: {error.mensaje}')
            return
        modo = datos.get('tiktok_modo') or 'directo'
        borrador = modo == 'borrador'
        if not borrador and not cuenta['privacidad']:
            self.add_error('cuentas', 'TikTok no deja publicar a esta cuenta en este momento. Vuelve a intentarlo más tarde.')
            return
        privacidad = datos.get('tiktok_privacidad') or ''
        divulgar = not borrador and bool(datos.get('tiktok_divulgar'))
        marca_propia = divulgar and bool(datos.get('tiktok_marca_propia'))
        contenido_marca = divulgar and bool(datos.get('tiktok_contenido_marca'))
        interacciones = (('tiktok_comentarios', 'comentarios_apagados'), ('tiktok_duo', 'duo_apagado'),
                         ('tiktok_stitch', 'stitch_apagado')) if video else (('tiktok_comentarios', 'comentarios_apagados'),)
        if not borrador:
            if privacidad not in cuenta['privacidad']:
                self.add_error('tiktok_privacidad', 'Elige quién puede verlo en TikTok.')
            elif contenido_marca and privacidad == 'SELF_ONLY':
                self.add_error('tiktok_privacidad', TEXTO_MARCA_PRIVADA)
            for campo, apagado in interacciones:
                if datos.get(campo) and cuenta[apagado]:
                    self.add_error(campo, 'Tu cuenta de TikTok no lo permite: cámbialo en la app de TikTok.')
            if divulgar and not (marca_propia or contenido_marca):
                self.add_error('tiktok_divulgar', 'Indica si tu contenido te promociona a ti, a un tercero o a ambos.')
        segundos = (medidas or {}).get('segundos')
        if video and cuenta['duracion_maxima'] and isinstance(segundos, int) and segundos > cuenta['duracion_maxima']:
            self.add_error('video_subido', f'Tu cuenta de TikTok publica videos de hasta '
                                           f'{_segundos(cuenta["duracion_maxima"])}: este dura {_segundos(segundos)}.')
        elegidas = {campo[7:]: not borrador and bool(datos.get(campo)) for campo, _ in interacciones}
        self.opciones_tiktok = {
            'sesion': tiktoks[0].pk, 'modo': modo,
            'privacidad': privacidad if not borrador and privacidad in cuenta['privacidad'] else '',
            'comentarios': elegidas.get('comentarios', False), 'duo': elegidas.get('duo', False),
            'stitch': elegidas.get('stitch', False), 'musica': not video and not borrador and bool(datos.get('tiktok_musica')),
            'divulgar': divulgar, 'marca_propia': marca_propia, 'contenido_marca': contenido_marca,
            'nombre': cuenta['nombre'][:150], 'usuario': cuenta['usuario'][:150]}

    def _falla(self, texto, reel=False):
        if not self.errores_carrusel:
            self.add_error(None, 'Revisa las imágenes del reel.' if reel else 'Revisa las imágenes del carrusel.')
        self.errores_carrusel.append(texto)

    def _limpiar_reel(self, datos):
        """Textos por escena (gancho, 2 o 3 frases y cierre) y la música: validada en el servidor y con la casilla de
        derechos obligatoria cuando se sube."""
        gancho, cierre = _linea(datos.get('gancho')), _linea(datos.get('cierre'))
        frases = [f for f in (_linea(datos.get(f'frase_{i}')) for i in range(1, FRASES_MAXIMO + 1)) if f]
        if not gancho:
            self.add_error('gancho', 'Escribe el gancho: la frase de la primera escena.')
        if len(frases) < FRASES_MINIMO:
            self.add_error('frase_1', 'Escribe al menos 2 frases para las escenas del medio.')
        if not cierre:
            self.add_error('cierre', 'Escribe el cierre: la frase final junto a tu marca.')
        self.guion_reel = {'gancho': gancho, 'frases': frases, 'cierre': cierre}
        archivo = datos.get('musica')
        if not archivo:
            return
        try:
            self.musica_nueva = (archivo, *validar_musica(archivo))
        except ValidationError as error:
            self.add_error('musica', error.messages)
            return
        if not datos.get('derechos_musica'):
            self.musica_nueva = None
            self.add_error('derechos_musica', TEXTO_FALTA_DERECHOS)

    def _limpiar_carrusel(self, datos, redes, texto, reel=False):
        """Valida las imágenes del carrusel (o del reel) en el servidor: redes, cantidad (2 a 10; un reel, 3 a 5),
        orden, JPEG o PNG, tamaño y, para el carrusel en Instagram, proporción de 4:5 a 1.91:1 y la misma en todas (el
        reel acepta cualquier proporción: la que no es vertical va sobre su versión desenfocada). Deja en
        `self.carrusel` una fila por imagen, en orden: (medio existente o None, JPEG nuevo o None, texto alternativo)."""
        minimo, maximo = (REEL_MINIMO, REEL_MAXIMO) if reel else (CARRUSEL_MINIMO, CARRUSEL_MAXIMO)
        cantidad = TEXTO_REEL_CANTIDAD if reel else TEXTO_CARRUSEL_CANTIDAD
        ajenas = sorted({NOMBRE_RED.get(r, r) for r in redes if r not in (REDES_REEL if reel else REDES_CARRUSEL)})
        if ajenas:
            self.add_error('cuentas', f'El {"reel solo sale en Instagram y Facebook" if reel else "carrusel solo sale en Instagram, Facebook y TikTok"}: quita '
                                      f'{", ".join(ajenas)}.')
        if 'instagram' in redes:
            if len(texto) > limites_ig()[0]:
                self.add_error('texto', f'Instagram acepta hasta {_miles(limites_ig()[0])} caracteres.')
            if len(_HASHTAG.findall(texto)) > limites_ig()[1]:
                self.add_error('texto', f'Instagram acepta hasta {limites_ig()[1]} hashtags.')
        actuales = medios_de(self.pieza) if self.pieza is not None else []
        existentes = {f'm{m.pk}': m for m in actuales}
        nuevos = self.files.getlist('imagenes') if hasattr(self.files, 'getlist') else []
        if len(nuevos) > maximo:
            self._falla(f'{cantidad}: elegiste {len(nuevos)} nuevas.', reel)
            return
        orden = [t for t in (datos.get('orden_medios') or '').split(',') if t]
        if not orden:
            orden = list(existentes) + [f'n{i}' for i in range(len(nuevos))]
        validos = set(existentes) | {f'n{i}' for i in range(len(nuevos))}
        if len(set(orden)) != len(orden) or not set(orden) <= validos:
            self._falla('El orden de las imágenes no es válido: vuelve a abrir la pieza y elígelas de nuevo.', reel)
            return
        if not minimo <= len(orden) <= maximo:
            self._falla(f'{cantidad}: tiene {len(orden)}.', reel)
            return
        filas, medidas, fallas = [], [], []
        for numero, token in enumerate(orden, 1):
            alt = str(self.data.get(f'alt_{token}') or '').strip()[:300]
            if token in existentes:
                medio = existentes[token]
                tamano = medidas_medio(medio)
                if tamano is None:
                    fallas.append(f'No se pudo leer la imagen {numero}: quítala y súbela de nuevo.')
                filas.append((medio, None, alt))
            else:
                archivo = nuevos[int(token[1:])]
                try:
                    jpeg = _validar_imagen_carrusel(archivo)
                except ValidationError as error:
                    fallas.append(f'Imagen {numero} ({archivo.name}): {" ".join(error.messages)}')
                    continue
                tamano = jpeg[1]
                filas.append((None, jpeg, alt))
            medidas.append(tamano)
        if fallas:
            for falla in fallas:
                self._falla(falla, reel)
            return
        if 'instagram' in redes and not reel:
            for numero, (ancho, alto) in enumerate(medidas, 1):
                if not proporcion_valida_ig(ancho, alto):
                    self._falla(f'La imagen {numero} mide {ancho} × {alto}: el feed de Instagram acepta de 4:5 '
                                         f'a 1.91:1.')
            if not misma_proporcion(medidas):
                self._falla(f'Para Instagram todas las imágenes deben tener la misma proporción: la primera '
                                     f'mide {medidas[0][0]} × {medidas[0][1]}. Instagram recorta las demás a esa.')
        if self.errors or self.errores_carrusel:
            return
        self.carrusel = filas
        anteriores = [(m.pk, m.texto_alternativo) for m in actuales]
        self.carrusel_cambio = (self.pieza is None or self.pieza.tipo != ('reel' if reel else 'carrusel')
                                or [f[0].pk if f[0] else None for f in filas] != [pk for pk, _alt in anteriores])


def datos_iniciales(pieza):
    datos = {'titulo': pieza.titulo, 'texto': pieza.texto, 'enlace': pieza.enlace, 'tipo': pieza.tipo,
             'programada_para': pieza.programada_para, 'cuentas': [d.sesion_id for d in destinos_de(pieza)],
             'orden_medios': ','.join(f'm{m.pk}' for m in medios_de(pieza))}
    if pieza.tipo == 'reel':
        gancho, frases, cierre = textos_reel(pieza)
        datos.update({'origen_reel': 'subido' if pieza.video_subido else 'armado', 'gancho': gancho, 'cierre': cierre,
                      **{f'frase_{i}': frase for i, frase in enumerate(frases, 1)}})
    youtube = opciones_youtube(pieza)
    if youtube:
        datos.update({'yt_titulo': youtube.get('titulo'), 'yt_etiquetas': ', '.join(youtube.get('etiquetas') or []),
                      'yt_privacidad': youtube.get('privacidad'), 'yt_notificar': bool(youtube.get('notificar')),
                      **{f'yt_{c}': 'si' if youtube.get(c) else 'no' for c in ('para_ninos', 'sintetico', 'promocion')}})
    propios = {r: t for r, t in ((r, texto_de_red(pieza, r)) for r in NOMBRE_RED) if t}
    if propios:
        datos.update({'texto_por_red': True, **{f'texto_red_{r}': t for r, t in propios.items()}})
    opciones = opciones_tiktok(pieza)
    if opciones:
        datos.update({f'tiktok_{clave}': opciones.get(clave) for clave in
                      ('modo', 'privacidad', 'comentarios', 'duo', 'stitch', 'musica', 'divulgar', 'marca_propia',
                       'contenido_marca')})
    return datos


def _destinos_vivos(pieza):
    return list(pieza.destinos.filter(status=True).select_related('sesion'))


def _reiniciar(destino, usuario_id, conservar_contenedor=False):
    """Destino de vuelta a la cola. Al reintentar, al aprobar de nuevo y al editar sin cambiar texto ni imagen se
    conserva el contenedor de Instagram o la foto subida de una historia de Facebook (y siempre `ultimo_intento`): la
    tarea lo concilia y, si ya se había publicado, no lo publica otra vez. Solo un texto, una imagen o un tipo nuevos
    lo descartan, igual que un reel cuyo video se descarta para volver a armarlo."""
    destino.estado, destino.intentos, destino.proximo_intento = 'pendiente', 0, None
    destino.bloqueado_hasta, destino.bloqueado_por = None, ''
    destino.id_contenedor = destino.id_contenedor if conservar_contenedor else ''
    destino.error_codigo = destino.error_detalle = ''
    destino.save(usuario_id=usuario_id)


def _borrar_archivos(nombres):
    """Borra archivos ya escritos de una transacción que no se confirmó (si no, quedan huérfanos en media/)."""
    almacen = almacen_de_imagenes()
    for nombre in nombres:
        try:
            almacen.delete(nombre)
        except Exception:
            pass


def _guardar_reel(form, pieza, usuario, creados):
    """Guion, música y video del reel. Cambiar imágenes, textos o música descarta el video (se vuelve a armar). Devuelve
    los archivos a borrar al confirmar. Si la pieza deja de ser reel, se borran su música y su video."""
    datos = form.cleaned_data
    sobrantes = []
    if pieza.tipo != 'reel':
        from . import reel_clip
        if reel_clip.generando(pieza):
            raise CambioNoPermitido(reel_clip.TEXTO_CAMBIO_TIPO)
        sobrantes = [archivo.name for archivo in (pieza.musica, pieza.video) if archivo]
        guion = pieza.guion if isinstance(pieza.guion, dict) else {}
        sobrantes += [c.get('archivo') for c in guion.get('clips') or [] if isinstance(c, dict) and c.get('archivo')]
        pieza.musica = pieza.video = ''
        pieza.guion, pieza.duracion_seg, pieza.formato = {}, None, ''
        return sobrantes
    if form.reel_subido:
        from . import reel_clip
        if reel_clip.generando(pieza):
            raise CambioNoPermitido(reel_clip.TEXTO_CAMBIO_TIPO)
        guion = pieza.guion if isinstance(pieza.guion, dict) else {}
        sobrantes = [archivo.name for archivo in (pieza.musica, pieza.video) if archivo]
        sobrantes += [c.get('archivo') for c in guion.get('clips') or [] if isinstance(c, dict) and c.get('archivo')]
        pieza.musica = pieza.video = ''
        pieza.guion, pieza.duracion_seg, pieza.formato = {}, form.medidas_reel['segundos'], 'vertical'
        return sobrantes
    anterior = pieza.guion if isinstance(pieza.guion, dict) else {}
    guion = {**form.guion_reel}
    cambio = form.carrusel_cambio or any(anterior.get(k) != guion[k] for k in ('gancho', 'frases', 'cierre'))
    if form.musica_nueva:
        archivo, extension, segundos, visible = form.musica_nueva
        if pieza.musica:
            sobrantes.append(pieza.musica.name)
        pieza.musica.save(f'musica.{extension}', archivo, save=False)
        creados.append(pieza.musica.name)
        guion.update({'musica_nombre': visible, 'musica_seg': segundos,
                      'derechos': {'usuario': usuario.id, 'fecha': form.ahora.strftime('%Y-%m-%d %H:%M')}})
        cambio = True
    elif pieza.musica and datos.get('quitar_musica'):
        sobrantes.append(pieza.musica.name)
        pieza.musica = ''
        cambio = True
    elif pieza.musica:
        guion.update({k: anterior[k] for k in ('musica_nombre', 'musica_seg', 'derechos') if k in anterior})
    if anterior.get('clips'):
        from . import reel_clip
        guion = reel_clip.con_marca(guion, anterior['clips'])
    pieza.guion = guion
    if cambio and pieza.video:
        sobrantes.append(pieza.video.name)
        pieza.video, pieza.duracion_seg, pieza.formato = '', None, ''
    return sobrantes


def _guardar_video(form, pieza, creados):
    """Video propio y opciones de TikTok. Un video nuevo reemplaza al anterior (se borra al confirmar); si la pieza deja
    de ser video, se borran su video y sus opciones. Devuelve los archivos a borrar al confirmar."""
    opciones = dict(pieza.opciones_red) if isinstance(pieza.opciones_red, dict) else {}
    sobrantes = []
    if form.opciones_tiktok:
        opciones['tiktok'] = form.opciones_tiktok
    else:
        opciones.pop('tiktok', None)
    if form.opciones_youtube and pieza.tipo == 'video':
        opciones[CLAVE_YOUTUBE] = form.opciones_youtube
    else:
        opciones.pop(CLAVE_YOUTUBE, None)
    if pieza.tipo != 'video' and not form.reel_subido and not form.historia_video:
        if pieza.video_subido:
            sobrantes.append(pieza.video_subido.name)
        pieza.video_subido = ''
        opciones.pop('video', None)
        pieza.opciones_red = opciones
        return sobrantes
    if form.video_nuevo:
        archivo, medidas = form.video_nuevo
        if pieza.video_subido:
            sobrantes.append(pieza.video_subido.name)
        pieza.video_subido.save(f'video.{medidas["extension"]}', archivo, save=False)
        creados.append(pieza.video_subido.name)
        opciones['video'] = medidas
    pieza.opciones_red = opciones
    return sobrantes


def guardar(form, usuario, pieza=None, con_ia=False, arte=None):
    """Crea o edita la pieza con los datos del formulario. Siempre queda en borrador: lo editado se vuelve a aprobar.
    `con_ia` (se usó un texto o una imagen de la IA) deja la pieza marcada "Hecha con IA" para siempre. `arte` (los datos
    del arte del flujo por pasos, `crear_con_ia.datos_arte`) va a `datos_ia['arte']` y su escena a `idea_imagen`.
    Si la transacción falla, borra los archivos que ya había escrito."""
    creados = []
    try:
        return _guardar(form, usuario, pieza, creados, con_ia, arte)
    except Exception:
        _borrar_archivos(creados)
        raise


def _guardar(form, usuario, pieza, creados, con_ia=False, arte=None):
    from .models import DestinoPublicacion, PublicacionProgramada
    datos = form.cleaned_data
    anterior = ''
    with transaction.atomic():
        if pieza is None:
            pieza = PublicacionProgramada(usuario_creacion_id=usuario.id)
            destinos = []
        else:
            pieza = PublicacionProgramada.objects.select_for_update().get(pk=pieza.pk)
            destinos = _destinos_vivos(pieza)
            if pieza.estado not in EDITABLES or any(d.estado in ('publicando', 'publicada') for d in destinos):
                raise CambioNoPermitido('Esta pieza ya salió o se está publicando: no se puede editar.')
            exigir_tocar(usuario, pieza, destinos)
            if video_en_curso(pieza):
                raise CambioNoPermitido(TEXTO_VIDEO_ARMANDOSE)
            if en_tiktok(destinos):
                raise CambioNoPermitido(TEXTO_EN_TIKTOK)
        contenido_nuevo = (bool(form.jpeg) or (pieza.texto or '') != (datos.get('texto') or '')
                           or pieza.tipo != datos['tipo'] or form.carrusel_cambio or bool(form.video_nuevo))
        pieza.titulo, pieza.texto, pieza.enlace = datos['titulo'], datos.get('texto') or '', datos.get('enlace') or ''
        pieza.tipo, pieza.programada_para = datos['tipo'], datos['programada_para']
        if form.jpeg:
            anterior = pieza.imagen.name if pieza.imagen else ''
            pieza.imagen.save('imagen.jpg', form.jpeg[0], save=False)
            creados.append(pieza.imagen.name)
        elif datos['tipo'] in ('carrusel', 'reel', 'video') and pieza.imagen:
            anterior, pieza.imagen = pieza.imagen.name, ''
        pieza.estado, pieza.aprobada_por, pieza.aprobada_en = 'borrador', None, None
        pieza.huella_aprobada = pieza.motivo_error = ''
        pieza.generado_con_ia = pieza.generado_con_ia or con_ia
        if arte:
            pieza.datos_ia = {**(pieza.datos_ia if isinstance(pieza.datos_ia, dict) else {}), 'arte': arte}
            pieza.idea_imagen = arte.get('escena') or pieza.idea_imagen
        video_antes = pieza.video.name if pieza.video else ''
        del_reel = _guardar_reel(form, pieza, usuario, creados) + _guardar_video(form, pieza, creados)
        if video_antes and video_antes != (pieza.video.name if pieza.video else ''):
            contenido_nuevo = True
        contenido_nuevo = _guardar_textos_red(form, pieza) or contenido_nuevo
        pieza.save(usuario_id=usuario.id)
        sobrantes = _guardar_medios(form, pieza, usuario.id, creados) + del_reel
        elegidas = {c.id: c for c in datos['cuentas']}
        for destino in destinos:
            if destino.sesion_id in elegidas:
                _reiniciar(destino, usuario.id, conservar_contenedor=not contenido_nuevo)
            else:
                destino.status = False
                destino.save(usuario_id=usuario.id)
        actuales = {d.sesion_id for d in destinos}
        for sesion in elegidas.values():
            if sesion.id not in actuales:
                DestinoPublicacion(publicacion=pieza, sesion=sesion, red=PROVEEDOR_RED[sesion.proveedor],
                                   usuario_creacion_id=usuario.id).save(usuario_id=usuario.id)
        if anterior:
            transaction.on_commit(lambda: pieza.imagen.storage.delete(anterior))
        if sobrantes:
            almacen = almacen_de_imagenes()
            transaction.on_commit(lambda: [almacen.delete(nombre) for nombre in sobrantes])
    return pieza


def _guardar_textos_red(form, pieza):
    """Deja los textos por red como dice el formulario (`opciones_red['texto_red']`, sin migración): solo si el
    formulario los envió. Devuelve True si cambiaron."""
    if not form.textos_red_envia:
        return False
    opciones = dict(pieza.opciones_red) if isinstance(pieza.opciones_red, dict) else {}
    antes = opciones.get(CLAVE_TEXTO_RED) or {}
    if form.textos_red:
        opciones[CLAVE_TEXTO_RED] = dict(form.textos_red)
    else:
        opciones.pop(CLAVE_TEXTO_RED, None)
    pieza.opciones_red = opciones
    return antes != form.textos_red


def _guardar_medios(form, pieza, usuario_id, creados=None):
    """Deja las imágenes del carrusel (o del reel) como dice el formulario: nuevas, en su orden y con su texto
    alternativo. Las que se quitaron (o todas, si la pieza dejó de ser carrusel o reel) quedan con `status=False` y sin
    archivo. Devuelve los archivos a borrar al confirmar. Anota en `creados` cada archivo nuevo escrito: si la
    transacción falla, `guardar` los borra; sin `creados`, los borra aquí mismo antes de dejar pasar el error."""
    propios = [] if creados is None else creados
    try:
        return _escribir_medios(form, pieza, usuario_id, propios)
    except Exception:
        if creados is None:
            _borrar_archivos(propios)
        raise


def _escribir_medios(form, pieza, usuario_id, creados):
    from .models import MedioPublicacion
    actuales = {m.pk: m for m in pieza.medios.filter(status=True)}
    usados, sobrantes = set(), []
    for orden, (existente, jpeg, alt) in enumerate(form.carrusel if pieza.tipo in ('carrusel', 'reel') else []):
        if existente is not None:
            medio = actuales.get(existente.pk)
            if medio is None:
                raise CambioNoPermitido('Las imágenes del carrusel cambiaron mientras editabas: vuelve a abrir la pieza.')
            usados.add(medio.pk)
            if (medio.orden, medio.texto_alternativo) != (orden, alt):
                medio.orden, medio.texto_alternativo = orden, alt
                medio.save(usuario_id=usuario_id)
            continue
        medio = MedioPublicacion(publicacion=pieza, orden=orden, texto_alternativo=alt, usuario_creacion_id=usuario_id)
        medio.imagen.save('imagen.jpg', jpeg[0], save=False)
        creados.append(medio.imagen.name)
        medio.save(usuario_id=usuario_id)
    for pk, medio in actuales.items():
        if pk not in usados:
            if medio.imagen:
                sobrantes.append(medio.imagen.name)
            medio.status, medio.imagen = False, ''
            medio.save(usuario_id=usuario_id)
    return sobrantes


def aprobar(usuario, pk, ahora=None):
    """borrador → programada, con la huella de lo aprobado. Devuelve el mensaje de éxito o lanza CambioNoPermitido."""
    ahora = ahora or timezone.now()
    with transaction.atomic():
        pieza = buscar(usuario, pk, bloquear=True)
        if pieza is None:
            raise CambioNoPermitido(NO_ENCONTRADA)
        destinos = _destinos_vivos(pieza)
        if pieza.estado != 'borrador':
            raise CambioNoPermitido('Solo se aprueban los borradores.')
        if not puede_aprobar(usuario, pieza, destinos):
            raise SinPermiso('La aprueba el dueño o un supervisor de cada cuenta destino.')
        if bloqueantes(revision(pieza, destinos, ahora=ahora)):
            raise CambioNoPermitido('No se puede aprobar: corrige lo marcado en rojo en la revisión antes de publicar.')
        for destino in destinos:
            _reiniciar(destino, usuario.id, conservar_contenedor=True)
        pieza.estado, pieza.aprobada_por, pieza.aprobada_en, pieza.motivo_error = 'programada', usuario, ahora, ''
        pieza.huella_aprobada = huella(pieza, destinos)
        pieza.save(usuario_id=usuario.id)
    from crm import funciones_correcciones
    funciones_correcciones.registrar_sin_frenar(pieza)
    return 'Pieza aprobada: sale sola a su hora.'


def cambiar_hora(usuario, pk, texto, ahora=None, y_aprobar=False, ya=False):
    """"Cambiar hora" de la tarjeta: solo la fecha y hora. La pieza vuelve a borrador (como al editar) y sus destinos
    a la cola conservando el contenedor, porque el contenido no cambió. Sin aprobar pide el margen del formulario; con
    `y_aprobar` la aprueba en seguida con la regla de siempre (`aprobar`) y basta una hora futura; con `ya` ("Publicar
    ahora") la hora es la actual (al minuto) y también la aprueba, con la revisión hecha un segundo antes de esa hora
    para que no la rechace por "la hora ya pasó"; la vista lanza la tarea en seguida (`lanzar_publicacion`).
    Devuelve el mensaje o lanza CambioNoPermitido o SinPermiso."""
    from datetime import datetime
    ahora = ahora or timezone.now()
    if ya:
        y_aprobar = True
        cuando = ahora.replace(second=0, microsecond=0)
    else:
        try:
            cuando = datetime.strptime(str(texto or '').strip()[:16], FORMATO_FECHA)
        except ValueError:
            raise CambioNoPermitido('Elige la nueva fecha y hora.')
    if not ya and cuando <= ahora:
        raise CambioNoPermitido('Elige una fecha y hora futura.')
    if not y_aprobar and cuando < ahora + timedelta(minutes=MARGEN_APROBAR_MINUTOS):
        raise CambioNoPermitido(TEXTO_MARGEN_APROBAR)
    with transaction.atomic():
        pieza = buscar(usuario, pk, bloquear=True)
        if pieza is None:
            raise CambioNoPermitido(NO_ENCONTRADA)
        destinos = _destinos_vivos(pieza)
        if pieza.estado not in EDITABLES or any(d.estado in ('publicando', 'publicada') for d in destinos):
            raise CambioNoPermitido('Esta pieza ya salió o se está publicando: no se puede cambiar la hora.')
        exigir_tocar(usuario, pieza, destinos)
        if video_en_curso(pieza):
            raise CambioNoPermitido(TEXTO_VIDEO_ARMANDOSE)
        pieza.programada_para = cuando
        pieza.estado, pieza.aprobada_por, pieza.aprobada_en = 'borrador', None, None
        pieza.huella_aprobada = pieza.motivo_error = ''
        pieza.save(usuario_id=usuario.id)
        for destino in destinos:
            _reiniciar(destino, usuario.id, conservar_contenedor=True)
    if ya:
        aprobar(usuario, pk, ahora=cuando - timedelta(seconds=1))
        return TEXTO_PUBLICANDO_YA
    if y_aprobar:
        return aprobar(usuario, pk, ahora=ahora).replace('Pieza aprobada', 'Hora cambiada y pieza aprobada')
    return 'Hora cambiada. La pieza quedó en borrador: apruébala para que salga.'


def comprobar_permisos(usuario, pk):
    """"Comprobar permisos" de una pieza con error de permiso: pregunta a Meta, en el acto, los permisos de cada
    cuenta destino (`permisos_cuenta.permisos_de_cuenta(forzar=True)`) y dice por cuenta si la función que esta
    pieza necesita (publicar o historias) ya está lista o qué falta activar. Solo lee: no cambia la pieza."""
    from .permisos_cuenta import FALTA, LISTO, permisos_de_cuenta
    pieza = buscar(usuario, pk)
    if pieza is None:
        raise CambioNoPermitido(NO_ENCONTRADA)
    destinos = _destinos_vivos(pieza)
    exigir_tocar(usuario, pieza, destinos)
    filas = []
    for destino in destinos:
        funcion = ('historias' if pieza.tipo == 'historia' or (sale_como_reel(pieza, destino.red)
                                                               and destino.red == 'facebook') else 'publicar')
        estado = permisos_de_cuenta(destino.sesion, forzar=True) or {}
        dato = next((f for f in estado.get('funciones', ()) if f['clave'] == funcion), None)
        resultado = dato['estado'] if dato else 'sin_verificar'
        filas.append({'red': NOMBRE_RED.get(destino.red, destino.red), 'cuenta': nombre_cuenta(destino.sesion),
                      'listo': resultado == LISTO, 'falta': list(dato.get('faltan') or []) if resultado == FALTA else [],
                      'sin_verificar': resultado not in (LISTO, FALTA)})
    todo_listo = bool(filas) and all(f['listo'] for f in filas)
    return {'filas': filas, 'todo_listo': todo_listo,
            'mensaje': ('Ya tiene los permisos. Cambia la hora y apruébala para que salga.' if todo_listo else
                        'Todavía falta activar permisos en Meta: reconecta la cuenta en Conexiones aceptando todas '
                        'las casillas.')}


def almacen_de_imagenes():
    from .models import PublicacionProgramada
    return PublicacionProgramada._meta.get_field('imagen').storage


def detenible(pieza, destinos):
    """Una pieza aprobada vuelve a borrador mientras ninguna red salió ni se está publicando (también la que espera
    un reintento)."""
    return pieza.estado in ('programada', 'publicando') and not any(d.estado in ('publicando', 'publicada')
                                                                       for d in destinos) and not en_tiktok(destinos)


def volver_a_borrador(usuario, pk):
    with transaction.atomic():
        pieza = buscar(usuario, pk, bloquear=True)
        if pieza is None:
            raise CambioNoPermitido(NO_ENCONTRADA)
        destinos = _destinos_vivos(pieza)
        if not detenible(pieza, destinos):
            raise CambioNoPermitido('Solo vuelve a borrador una pieza aprobada que todavía no salió en ninguna red.')
        if not puede_aprobar(usuario, pieza, destinos):
            raise SinPermiso(TEXTO_SOLO_QUIEN_APRUEBA)
        pieza.estado, pieza.aprobada_por, pieza.aprobada_en, pieza.huella_aprobada = 'borrador', None, None, ''
        pieza.save(usuario_id=usuario.id)
    return 'La pieza volvió a borrador: no saldrá hasta que la apruebes de nuevo.'


def descartar(usuario, pk):
    """Borrado lógico. Un borrador lo descarta quien lo creó o quien aprueba; una pieza aprobada o con error, solo
    quien aprueba (`puede_tocar`)."""
    with transaction.atomic():
        pieza = buscar(usuario, pk, bloquear=True)
        if pieza is None:
            raise CambioNoPermitido(NO_ENCONTRADA)
        destinos = _destinos_vivos(pieza)
        if pieza.estado not in EDITABLES or any(d.estado in ('publicando', 'publicada') for d in destinos):
            raise CambioNoPermitido('Esta pieza ya salió o se está publicando: no se puede descartar.')
        if en_tiktok(destinos):
            raise CambioNoPermitido(TEXTO_EN_TIKTOK)
        exigir_tocar(usuario, pieza, destinos)
        imagen = pieza.imagen.name if pieza.imagen else ''
        por_red = imagenes_propias(pieza)
        if pieza.tipo == 'reel':
            from . import reel_clip
            reel_clip.cerrar_al_descartar(pieza)
        pieza.status, pieza.imagen = False, ''
        pieza.save(usuario_id=usuario.id)
        medios = pieza.medios.exclude(imagen='')
        imagenes = [nombre for nombre in medios.values_list('imagen', flat=True)]
        medios.update(imagen='')
        pieza.trabajos_video.filter(status=True, estado='pendiente').update(
            estado='error', motivo_error='La pieza se descartó antes de armar el video.', fecha_modificacion=timezone.now())
        if imagen:
            almacen = almacen_de_imagenes()
            transaction.on_commit(lambda: almacen.delete(imagen))
        if por_red:
            borrar_al_confirmar(por_red)
        if imagenes:
            almacen = almacen_de_imagenes()
            transaction.on_commit(lambda: [almacen.delete(nombre) for nombre in imagenes])
    return 'Pieza descartada.'


def _marca_de(cliente_id, destinos, pieza=None):
    """Nombre y color de la marca para el cierre del reel: la de la pieza (o la de la cuenta de su primer destino) y, si
    no hay, la por defecto del cliente. Si el color no deja leer el texto blanco, se usa el azul de siempre."""
    from . import reel as modulo_reel
    nombre, color = '', ''
    try:
        from crm import marcas
        marca = (marcas.marca_de_pieza(pieza, destinos) if pieza is not None else None) \
            or marcas.marca_por_defecto(marcas.marca_de_cliente(cliente_id))
        nombre = marca.nombre.strip() if marca else ''
        guardado = marcas.colores_guardados(marca)
        color = str(guardado[0]) if guardado else ''
    except Exception:
        nombre, color = '', ''
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', color or '') or _luminancia(color) > 0.3:
        color = modulo_reel.COLOR
    return (nombre or nombre_cuenta(destinos[0].sesion))[:60], color.lower()


def _luminancia(color):
    canales = []
    for i in (1, 3, 5):
        c = int(color[i:i + 2], 16) / 255
        canales.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * canales[0] + 0.7152 * canales[1] + 0.0722 * canales[2]


def encolar_reel(usuario, pk, ahora=None):
    """Pone en cola el armado del video del reel ("Armar video", tras ver "esto es lo que pasará"). Exige el borrador con
    sus imágenes y textos, sin video ni armado en curso, y que el cliente (dueño de las cuentas) tenga cupo en el mes y
    ningún otro reel en cola. Guarda el guion tal como está: imágenes, textos, música y marca."""
    from autenticacion.models import Usuario
    from .models import TrabajoVideo
    ahora = ahora or timezone.now()
    with transaction.atomic():
        pieza = buscar(usuario, pk, bloquear=True)
        if pieza is None:
            raise CambioNoPermitido(NO_ENCONTRADA)
        destinos = _destinos_vivos(pieza)
        if pieza.tipo != 'reel':
            raise CambioNoPermitido('Solo se arma el video de un reel.')
        if pieza.estado != 'borrador':
            raise CambioNoPermitido('El video se arma con la pieza en borrador.')
        exigir_tocar(usuario, pieza, destinos)
        if pieza.video_subido:
            raise CambioNoPermitido(TEXTO_REEL_NO_SE_ARMA)
        if pieza.video:
            raise CambioNoPermitido('El video ya está listo. Si cambias imágenes, textos o música, se vuelve a armar.')
        if video_en_curso(pieza):
            raise CambioNoPermitido('Este video ya está en cola o armándose.')
        faltan = faltan_guion(pieza)
        if faltan:
            raise CambioNoPermitido(f'Antes de armar el video: {faltan[0]}')
        from . import reel_clip
        if reel_clip.generando(pieza):
            raise CambioNoPermitido(reel_clip.TEXTO_ESPERA_CLIP)
        cliente_id = cliente_de(destinos)
        list(Usuario.objects.select_for_update().filter(pk=cliente_id))
        cupo = cupo_reels(cliente_id, ahora)
        motivo = bloqueo_cupo(cupo)
        if motivo:
            raise CambioNoPermitido(motivo)
        gancho, frases, cierre = textos_reel(pieza)
        marca, color = _marca_de(cliente_id, destinos, pieza)
        guion = {'imagenes': [m.imagen.name for m in medios_de(pieza)], 'gancho': gancho, 'frases': frases,
                 'cierre': cierre, 'musica': pieza.musica.name if pieza.musica else '', 'marca': marca, 'lema': '',
                 'color': color}
        clips = reel_clip.para_armar(pieza)
        if clips:
            guion['clips'] = clips
        TrabajoVideo(publicacion=pieza, cliente_id=cliente_id, guion=guion,
                     usuario_creacion_id=usuario.id).save(usuario_id=usuario.id)
    return (f'Video en cola: usó 1 de tus {cupo.limite} reels del mes. Tarda unos 2 minutos; aquí verás cuándo está '
            f'listo.')


def reintentar(usuario, pk, ahora=None):
    """error → programada (o publicando si alguna red ya salió): los destinos con error vuelven a la cola."""
    ahora = ahora or timezone.now()
    with transaction.atomic():
        pieza = buscar(usuario, pk, bloquear=True)
        if pieza is None:
            raise CambioNoPermitido(NO_ENCONTRADA)
        destinos = _destinos_vivos(pieza)
        if pieza.estado != 'error':
            raise CambioNoPermitido('Solo se reintenta una pieza con error.')
        if not puede_aprobar(usuario, pieza, destinos):
            raise SinPermiso('La reintenta el dueño o un supervisor de cada cuenta destino.')
        if ahora > vence_en(pieza):
            faltan = faltantes(pieza, destinos)
            if faltan:
                raise CambioNoPermitido(TEXTO_USA_FALTANTES % _y(sorted({NOMBRE_RED.get(d.red, d.red) for d in faltan})))
            raise CambioNoPermitido('Ya pasó la tolerancia de la hora programada: edítala y elige una nueva hora.')
        if huella(pieza, destinos) != pieza.huella_aprobada:
            raise CambioNoPermitido('La pieza cambió después de aprobarse: edítala y apruébala de nuevo.')
        if any(d.estado == 'publicando' for d in destinos):
            raise CambioNoPermitido(TEXTO_ESPERA_PUBLICANDO)
        dudosos = [d for d in fallidos(pieza, destinos) if sin_texto_por_revisar(pieza, d)]
        if dudosos:
            raise CambioNoPermitido(TEXTO_REINTENTAR_DUDOSO % _y([_nombre_destino(d) for d in dudosos]))
        for destino in fallidos(pieza, destinos):
            if destino.error_codigo not in CODIGOS_SIN_REINTENTO:
                _reiniciar(destino, usuario.id, conservar_contenedor=True)
        _estado_por_destinos(pieza)
        pieza.save(usuario_id=usuario.id)
    return 'La pieza vuelve a la cola: se publica en la próxima pasada.'


TEXTO_USA_FALTANTES = ('Ya pasó la tolerancia de la hora programada y la pieza ya salió en otra red, así que no se puede '
                       'editar: usa «Reintentar ahora» en %s.')
CLAVE_FALTANTES = 'publicar_faltantes'


def faltantes(pieza, destinos):
    """Destinos con error o por revisar de una pieza con error que ya salió en otra red (para el aviso de
    «Reintentar» fuera de tolerancia). Vacío si ninguna red salió."""
    if pieza.estado != 'error' or not any(d.estado in ('publicada', 'enviada') for d in destinos):
        return []
    return [d for d in destinos if d.estado in ('error', 'revisar')]


def vence_destino(pieza, destino):
    """Hasta cuándo se publica un destino: la tolerancia de la hora de la pieza o, si alguien pidió «Reintentar ahora»
    o «Editar y reintentar» para ese destino, la misma tolerancia contada desde ese pedido."""
    pedido = (pieza.opciones_red or {}).get(CLAVE_FALTANTES) if isinstance(pieza.opciones_red, dict) else None
    limite = vence_en(pieza)
    if isinstance(pedido, dict) and destino.pk in (pedido.get('destinos') or []):
        from datetime import datetime
        try:
            desde = datetime.strptime(str(pedido.get('fecha')), '%Y-%m-%d %H:%M:%S')
        except ValueError:
            return limite
        if timezone.is_aware(limite):
            desde = timezone.make_aware(desde)
        limite = max(limite, desde + tolerancia(pieza.tipo))
    return limite


CLAVE_NO_PUBLICADO = 'no_publicado'


def _anotar_no_publicado(opciones, destino, usuario, ahora):
    """El rastro de una red que se dejó sin publicar: red, cuenta, quién, cuándo y el error que tenía."""
    persona = (f'{usuario.first_name} {usuario.last_name}'.strip() or usuario.username)[:80]
    anotados = list(opciones.get(CLAVE_NO_PUBLICADO) or [])
    anotados.append({'destino': destino.pk, 'red': destino.red, 'cuenta': nombre_cuenta(destino.sesion)[:120],
                     'usuario': usuario.id, 'persona': persona, 'fecha': ahora.strftime('%Y-%m-%d %H:%M'),
                     'error': (destino.error_detalle or '')[:300]})
    opciones[CLAVE_NO_PUBLICADO] = anotados


def no_publicados(pieza):
    """Las redes que alguien decidió dejar sin publicar («Descartar esta red»), para mostrarlas en el detalle y la
    fila."""
    opciones = pieza.opciones_red if isinstance(pieza.opciones_red, dict) else {}
    return [n for n in opciones.get(CLAVE_NO_PUBLICADO) or [] if isinstance(n, dict)]


CLAVE_TEXTO_RED = 'texto_red'
AVISO_FORMATO = {
    'instagram': ('El fallo pudo ser la imagen (proporción o peso): Instagram acepta de 4:5 a 1.91:1 y hasta 8 MB. Si es '
                  'la imagen, duplica la pieza solo para Instagram y cámbiala ahí.'),
    'facebook': ('El fallo pudo ser la imagen (formato o peso). Si es la imagen, duplica la pieza solo para Facebook y '
                 'cámbiala ahí.'),
    'tiktok': ('El fallo pudo ser la imagen o el video (formato, medidas o duración). Si es eso, duplica la pieza solo '
               'para TikTok y cámbialo ahí.'),
}


def texto_de_red(pieza, red):
    """El texto corregido solo para esa red («Editar y reintentar»), o '' si sale el texto de la pieza."""
    opciones = pieza.opciones_red if isinstance(pieza.opciones_red, dict) else {}
    textos = opciones.get(CLAVE_TEXTO_RED) if isinstance(opciones.get(CLAVE_TEXTO_RED), dict) else {}
    return str(textos.get(red) or '')


def validar_texto_red(red, texto, tipo):
    """El texto que sale solo en una red: obligatorio (salvo en una historia, que no publica texto) y dentro de los
    límites de Instagram (caracteres y hashtags de su ficha técnica) y del planificador."""
    if not texto and tipo != 'historia':
        raise CambioNoPermitido('Escribe el texto que sale en esa red.')
    if red == 'instagram':
        if len(texto) > limites_ig()[0]:
            raise CambioNoPermitido(f'Instagram acepta hasta {_miles(limites_ig()[0])} caracteres.')
        if len(_HASHTAG.findall(texto)) > limites_ig()[1]:
            raise CambioNoPermitido(f'Instagram acepta hasta {limites_ig()[1]} hashtags.')
    if len(texto) > LIMITE_TEXTO:
        raise CambioNoPermitido(f'El texto acepta hasta {_miles(LIMITE_TEXTO)} caracteres.')


def duplicar_para(usuario, pk, destino_id, ahora=None):
    """«Duplicar para <red>»: una pieza nueva en borrador con el texto (el corregido para esa red, si hay) y la imagen o
    las imágenes ya cargadas (copias, así cambiarlas no toca lo publicado) y solo esa cuenta marcada, para la mañana
    siguiente a las 10:00. Devuelve la pieza nueva. Solo quien ve la pieza y aprueba en esa cuenta."""
    from .models import DestinoPublicacion, MedioPublicacion, PublicacionProgramada
    ahora = ahora or timezone.now()
    with transaction.atomic():
        original = buscar(usuario, pk)
        if original is None:
            raise CambioNoPermitido(NO_ENCONTRADA)
        destino = next((d for d in _destinos_vivos(original) if str(d.pk) == str(destino_id)), None)
        if destino is None or not destino.sesion.status:
            raise CambioNoPermitido('Esa cuenta ya no está en la pieza.')
        if not puede_aprobar(usuario, original, [destino]):
            raise SinPermiso('Lo duplica el dueño o un supervisor de esa cuenta.')
        red = NOMBRE_RED.get(destino.red, destino.red)
        nueva = PublicacionProgramada(
            titulo=f'{original.titulo} (para {red})'[:120], tipo=original.tipo,
            texto=texto_base_destino(original, destino), enlace=original.enlace,
            idea_imagen=original.idea_imagen, usuario_creacion_id=usuario.id,
            programada_para=(ahora + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0),
            opciones_red={k: v for k, v in (original.opciones_red or {}).items() if k in ('tiktok', 'video')}
            if destino.red == 'tiktok' else {})
        creados = []
        try:
            propia = imagen_de_destino(original, destino)
            if propia or original.imagen:
                with (almacen_de_imagenes().open(propia, 'rb') if propia else original.imagen.open('rb')) as archivo:
                    nueva.imagen.save('imagen.jpg', ContentFile(archivo.read()), save=False)
                creados.append(nueva.imagen.name)
            if original.video_subido:
                extension = original.video_subido.name.rsplit('.', 1)[-1]
                with original.video_subido.open('rb') as archivo:
                    nueva.video_subido.save(f'video.{extension}', ContentFile(archivo.read()), save=False)
                creados.append(nueva.video_subido.name)
            nueva.save(usuario_id=usuario.id)
            for medio in medios_de(original):
                copia = MedioPublicacion(publicacion=nueva, orden=medio.orden, texto_alternativo=medio.texto_alternativo,
                                         usuario_creacion_id=usuario.id)
                with medio.imagen.open('rb') as archivo:
                    copia.imagen.save('imagen.jpg', ContentFile(archivo.read()), save=False)
                creados.append(copia.imagen.name)
                copia.save(usuario_id=usuario.id)
            DestinoPublicacion(publicacion=nueva, sesion=destino.sesion, red=destino.red,
                               usuario_creacion_id=usuario.id).save(usuario_id=usuario.id)
        except Exception:
            _borrar_archivos(creados)
            raise
    return nueva


CLAVE_IMAGEN_RED = 'imagen_red'
CLAVE_TEXTO_DESTINO = 'texto_destino'
CLAVE_IMAGEN_DESTINO = 'imagen_destino'
CLAVE_APROBADO_DESTINO = 'aprobado_destino'
TIPOS_IMAGEN_RED = ('publicacion', 'historia')
CODIGOS_CONTENIDO = ('formato', 'contenedor', 'sin_imagen', 'permanente')
CODIGOS_SIN_REINTENTO = ('cuenta_eliminada', 'tipo', 'huella')
A_TI = 'Te toca a ti'
A_LA_RED = 'Le toca a la red'
A_LA_PLATAFORMA = 'Le toca a la plataforma'
QUE_HACER = {
    'fuera_de_hora': (A_TI, 'No salió dentro del margen de su hora. Si todavía quieres publicarla en esta red, usa '
                            '«Reintentar ahora»; si ya no tiene sentido, «Descartar esta red».'),
    'agotado': (A_LA_RED, 'La red no respondió en los intentos automáticos. Prueba «Reintentar ahora» en unos minutos.'),
    'formato': (A_TI, 'La red rechazó el contenido (medidas, peso, duración, formato o texto). Usa «Editar y reintentar» '
                      'para cambiarlo solo en esta red.'),
    'contenedor': (A_TI, 'La red no pudo procesar la imagen o el video. Usa «Editar y reintentar» para cambiarlo solo en '
                         'esta red.'),
    'sin_imagen': (A_TI, 'Falta la imagen o el video que pide esta red. Usa «Editar y reintentar» para subirla solo aquí.'),
    'permanente': (A_TI, 'Lee lo que respondió la red: si es por el contenido, usa «Editar y reintentar»; si no, '
                         '«Reintentar ahora».'),
    'revisar': (A_TI, 'No se confirmó si salió. Mira la cuenta en la red: si ya está publicada, usa «Descartar esta red»; '
                      'si no, «Reintentar ahora».'),
    'cuenta_eliminada': (A_TI, 'La cuenta ya no está en la plataforma: usa «Descartar esta red».'),
    'tipo': (A_TI, 'Esta red no publica este tipo de pieza: usa «Descartar esta red».'),
    'huella': (A_TI, 'La pieza cambió después de aprobarse: apruébala de nuevo.'),
}
PERMISO_NEUTRO = ('Falta un permiso', 'Revisa en Conexiones si hay que reconectar la cuenta o si la app aún no tiene '
                                     'aprobado el permiso; cuando esté, usa «Reintentar ahora».')
OTRO_FALLO = (A_TI, 'Lee lo que respondió la red y usa «Reintentar ahora» o «Descartar esta red».')
PERMISO_CLIENTE = (A_TI, 'Reconecta la cuenta en Conexiones aceptando todos los permisos y después usa «Reintentar '
                         'ahora».')
PERMISO_PLATAFORMA = (A_LA_PLATAFORMA, 'La app de la plataforma todavía no tiene aprobado ese permiso en la red: avisa a '
                                       'tu administrador. Cuando esté aprobado, usa «Reintentar ahora».')
TEXTO_RED_NO_ESTA = 'Esa red ya no está en la pieza.'
TEXTO_SIN_FALLO = 'Esa red ya no tiene error: está en la cola, ya salió o alguien la descartó.'
TEXTO_ESPERA_PUBLICANDO = ('Otra red de esta pieza se está publicando en este momento: espera un minuto y vuelve a '
                           'intentarlo.')
TEXTO_EDITAR_SOLO_CONTENIDO = ('«Editar y reintentar» es para cuando la red rechazó el contenido; este fallo no es del '
                               'contenido: usa «Reintentar ahora».')
TEXTO_SIN_CAMBIOS = 'No cambiaste el texto ni la imagen: si quieres publicar lo mismo, usa «Reintentar ahora».'
TEXTO_IMAGEN_NO_POR_RED = ('Esta pieza no lleva una sola imagen: para cambiar sus imágenes o su video solo en esta red, '
                           'usa «Duplicar para %s».')
TEXTO_UNICA_RED = 'Es la única red de la pieza: si no quieres publicarla, descarta la pieza completa.'
TEXTO_CONFIRMAR_REVISADO = ('No se pudo comprobar en la red si ya salió: revisa la cuenta y, si no está, marca «Revisé '
                            'la página y no salió» antes de reintentar. Si ya salió, usa «Descartar esta red».')
TEXTO_REINTENTAR_DUDOSO = ('No se sabe si ya salió en %s: usa «Reintentar ahora» en esa red, que primero revisa la '
                           'página.')
CLAVE_PERMISOS_RED = 'permisos_red'


def imagenes_de_red(pieza):
    """{red: nombre del archivo} de las imágenes cambiadas solo para una red («Editar y reintentar»)."""
    opciones = pieza.opciones_red if isinstance(pieza.opciones_red, dict) else {}
    imagenes = opciones.get(CLAVE_IMAGEN_RED)
    return {str(r): str(n) for r, n in imagenes.items() if n} if isinstance(imagenes, dict) else {}


def imagen_de_red(pieza, red):
    """La imagen cambiada para toda una red (lotes anteriores), o '' si sale la imagen de la pieza."""
    return imagenes_de_red(pieza).get(red, '') if red else ''


def _por_destino(pieza, clave):
    opciones = pieza.opciones_red if isinstance(pieza.opciones_red, dict) else {}
    return opciones.get(clave) if isinstance(opciones.get(clave), dict) else {}


def imagen_de_destino(pieza, destino=None, red=None):
    """La imagen que sale en ese destino: la cambiada solo para él («Editar y reintentar»), la de su red (lotes
    anteriores) o '' si sale la imagen de la pieza."""
    propia = str(_por_destino(pieza, CLAVE_IMAGEN_DESTINO).get(str(getattr(destino, 'pk', ''))) or '') if destino else ''
    return propia or imagen_de_red(pieza, red or getattr(destino, 'red', None))


def texto_base_destino(pieza, destino=None, red=None):
    """El texto que hoy sale en ese destino: el corregido solo para él, el de su red (lotes anteriores) o el de la
    pieza, sin el enlace que se agrega al publicar en Facebook."""
    propio = str(_por_destino(pieza, CLAVE_TEXTO_DESTINO).get(str(getattr(destino, 'pk', ''))) or '') if destino else ''
    return (propio or texto_de_red(pieza, red or getattr(destino, 'red', None)) or pieza.texto or '').strip()


def imagenes_propias(pieza):
    """Todos los archivos de imagen cambiados por red o por destino, para borrarlos con la pieza."""
    return [n for n in list(imagenes_de_red(pieza).values())
            + [str(v) for v in _por_destino(pieza, CLAVE_IMAGEN_DESTINO).values()] if n]


def borrar_al_confirmar(nombres):
    """Borra esos archivos del almacén cuando la transacción se confirme (un archivo que ya no está no es un error)."""
    nombres = [n for n in nombres if n]
    if nombres:
        transaction.on_commit(lambda: _borrar_archivos(nombres))


def imagen_editable(pieza):
    """Solo una pieza de una imagen (publicación o historia) cambia su imagen para una red."""
    return pieza.tipo in TIPOS_IMAGEN_RED and bool(pieza.imagen)


def fallidos(pieza, destinos):
    """Destinos con error o por revisar de una pieza con error o que sigue publicándose en otras redes: los que
    «Reintentar ahora», «Editar y reintentar» y «Descartar esta red» atienden uno por uno."""
    if pieza.estado not in ('error', 'publicando'):
        return []
    return [d for d in destinos if d.estado in ('error', 'revisar')]


def traduccion_permiso(pieza, destino):
    """La traducción del fallo de permiso de ESTE destino (`opciones_red['permisos_red']`, la anota la tarea con el
    traductor único `seguridad.fallos_permisos` al fallar), o {} si no hay."""
    opciones = pieza.opciones_red if isinstance(pieza.opciones_red, dict) else {}
    anotados = opciones.get(CLAVE_PERMISOS_RED) if isinstance(opciones.get(CLAVE_PERMISOS_RED), dict) else {}
    dato = anotados.get(str(destino.pk))
    return dato if isinstance(dato, dict) else {}


MAXIMO_VENTANAS_PERMISO = 50
MAXIMO_FILAS_PERMISO = 500


def traducciones_del_intento(destinos):
    """{id del destino: traducción} para destinos con error de permiso SIN traducción anotada (fallaron antes de que
    la tarea la guardara, o no se pudo guardar): el `FalloPermisoRed` de ESE intento (misma cuenta, origen «publicar»,
    red de Meta y fecha entre el último intento − 1 min y el fallo + 1 min), traducido con
    `seguridad.fallos_permisos.traducir_guardado`. Una sola consulta con un OR por ventana, como mucho
    `MAXIMO_VENTANAS_PERMISO` destinos y `MAXIMO_FILAS_PERMISO` filas."""
    margen = timedelta(minutes=1)
    ventanas = {d.id: ((d.ultimo_intento or d.fallo_en) - margen, (d.fallo_en or d.ultimo_intento) + margen, d.sesion_id)
                for d in destinos[:MAXIMO_VENTANAS_PERMISO] if (d.ultimo_intento or d.fallo_en)}
    if not ventanas:
        return {}
    from seguridad.fallos_permisos import traducir_guardado
    from seguridad.models import FalloPermisoRed
    condicion = Q()
    for desde, hasta, sesion_id in ventanas.values():
        condicion |= Q(sesion_id=sesion_id, fecha__gte=desde, fecha__lte=hasta)
    filas = list(FalloPermisoRed.objects.filter(condicion, origen='publicar', red='meta')
                 .order_by('-fecha', '-id').values('sesion_id', 'red', 'codigo', 'permiso', 'quien', 'fecha')
                 [:MAXIMO_FILAS_PERMISO])
    traducciones = {}
    for ide, (desde, hasta, sesion_id) in ventanas.items():
        fila = next((f for f in filas if f['sesion_id'] == sesion_id and desde <= f['fecha'] <= hasta), None)
        if fila is not None:
            traducciones[ide] = traducir_guardado(fila)
    return traducciones


def sin_texto_por_revisar(pieza, destino):
    """Un destino por revisar (no se sabe si salió) que se comprueba en la red antes de reintentarlo y, si no se puede
    saber, exige que alguien confirme que no salió: Facebook sin texto (no se reconoce por el texto) y cualquier
    LinkedIn o YouTube (una subida sin confirmar)."""
    if destino.estado == 'revisar' and destino.red in REDES_LI_YT:
        return True
    if destino.estado != 'revisar' or destino.red != 'facebook' or pieza.tipo not in ('publicacion', 'carrusel'):
        return False
    from .planificador_publicar import normalizado, texto_para
    return not normalizado(texto_para(pieza, 'facebook'))


def explicar_fallo(destino, traduccion=None):
    """(a quién le toca, qué hacer) de un destino que falló. En un error de permiso decide el traductor único
    (`seguridad.fallos_permisos`, con el último fallo guardado de esa cuenta al publicar): si le toca a la plataforma
    (la app no tiene el permiso aprobado) o a quien conectó la cuenta."""
    if destino.error_codigo == 'permiso':
        from seguridad.fallos_permisos import CLIENTE, PLATAFORMA
        quien = (traduccion or {}).get('quien')
        return PERMISO_PLATAFORMA if quien == PLATAFORMA else PERMISO_CLIENTE if quien == CLIENTE else PERMISO_NEUTRO
    return QUE_HACER.get(destino.error_codigo, OTRO_FALLO)


def _nombre_destino(destino):
    return f'{NOMBRE_RED.get(destino.red, destino.red)} ({nombre_cuenta(destino.sesion)})'


def que_pasara_reintentar(pieza, destino, destinos, ahora=None):
    """«Esto es lo que pasará» al reintentar ahora un destino, en una línea. Si ya pasó la hora original, lo dice."""
    ahora = ahora or timezone.now()
    salieron = [d for d in destinos if d.estado in ('publicada', 'enviada') and d.pk != destino.pk]
    linea = ''
    if ahora > vence_en(pieza):
        hora = pieza.programada_para
        linea = f'Estaba programada para el {hora:%d/%m} a las {hora:%H:%M} y esa hora ya pasó: '
    linea += f'sale ahora solo en {_nombre_destino(destino)}, con el texto y la imagen que se aprobaron'
    linea = linea[0].upper() + linea[1:]
    if salieron:
        linea += f'; en {_y([_nombre_destino(d) for d in salieron])}, donde ya salió, no se vuelve a publicar'
    if sin_texto_por_revisar(pieza, destino):
        linea += (f'. Antes se revisa {NOMBRE_RED.get(destino.red, destino.red)}: si ya salió, queda como publicada; '
                  f'si no se puede saber, solo sale si confirmas que revisaste la cuenta y no salió')
    elif destino.estado == 'revisar':
        linea += '. Antes se revisa si ya había salido, para no publicarla dos veces'
    return linea + '.'


def que_pasara_editar(pieza, destino):
    """«Esto es lo que pasará» al editar y reintentar un destino, en una línea."""
    return (f'Lo que cambies sale ahora solo en {_nombre_destino(destino)} y ese destino queda aprobado por ti; en las '
            f'demás cuentas, también las de {NOMBRE_RED.get(destino.red, destino.red)}, no cambia nada.')


def que_pasara_descartar(pieza, destino, destinos):
    """«Esto es lo que pasará» al descartar una red, en una línea."""
    resto = [d for d in destinos if d.pk != destino.pk]
    if resto and all(d.estado in ('publicada', 'enviada') for d in resto):
        despues = f'la pieza queda publicada en {_y([_nombre_destino(d) for d in resto])}'
    else:
        despues = 'las demás redes siguen como están'
    return (f'No se publicará en {_nombre_destino(destino)}; {despues}. Queda anotado quién lo decidió y cuándo, y no se '
            f'puede deshacer.')


def _fallido(usuario, pk, destino_id):
    """Pieza (bloqueada), sus destinos y el destino que falló, para las acciones por red. Pide el permiso de aprobar
    sobre la cuenta de esa red (dueño o supervisor), como «Publicar ahora en…». El destino se vuelve a leer con candado: un doble clic o la tarea que publica no lo encuentran dos veces
    con error."""
    from .models import DestinoPublicacion
    pieza = buscar(usuario, pk, bloquear=True)
    if pieza is None:
        raise CambioNoPermitido(NO_ENCONTRADA)
    destinos = _destinos_vivos(pieza)
    destino = next((d for d in destinos if str(d.pk) == str(destino_id or '').strip()), None)
    if destino is None:
        raise CambioNoPermitido(TEXTO_RED_NO_ESTA)
    if not puede_aprobar(usuario, pieza, [destino]):
        raise SinPermiso(TEXTO_SOLO_QUIEN_APRUEBA_RED)
    estado = (DestinoPublicacion.objects.select_for_update().filter(pk=destino.pk, status=True)
              .values_list('estado', flat=True).first())
    if estado != destino.estado or destino not in fallidos(pieza, destinos):
        raise CambioNoPermitido(TEXTO_SIN_FALLO)
    return pieza, destinos, destino


def _con_pedido(opciones, destinos_ids, usuario, ahora):
    """Anota quién pidió publicar ya esos destinos y cuándo (`opciones_red['publicar_faltantes']`): la tarea les cuenta
    la tolerancia desde ese momento (`vence_destino`)."""
    previo = opciones.get(CLAVE_FALTANTES) if isinstance(opciones.get(CLAVE_FALTANTES), dict) else {}
    ids = sorted({int(i) for i in previo.get('destinos') or [] if str(i).isdigit()} | set(destinos_ids))
    opciones[CLAVE_FALTANTES] = {'usuario': usuario.id, 'fecha': ahora.strftime('%Y-%m-%d %H:%M:%S'), 'destinos': ids}
    return opciones


def _estado_por_destinos(pieza):
    """El estado y el motivo de la pieza derivados de sus destinos, con la misma regla de la tarea."""
    from .planificador_publicar import estado_de
    pieza.estado, pieza.motivo_error = estado_de(_destinos_vivos(pieza))


def reintentar_destino(usuario, pk, destino_id, ahora=None, revisado=False, comprobar=None):
    """«Reintentar ahora» de UN destino que falló: solo ese vuelve a la cola (conserva el contenedor o la foto ya
    subida: la tarea concilia y no publica dos veces), con los intentos en cero y la tolerancia contada desde ahora.
    Los destinos que ya salieron no se tocan. La huella aprobada debe coincidir y ninguna otra red de la pieza puede
    estar publicándose en ese momento. Un destino de Facebook por revisar y sin texto (`sin_texto_por_revisar`) se
    comprueba antes en la página (`comprobar`, por defecto `planificador_publicar.comprobar_sin_texto`): si ya salió,
    queda publicado sin volver a publicar; si no se puede saber, exige `revisado` (la persona confirmó que no salió) y
    entonces la tarea publica sin volver a buscar. La vista lanza la tarea en seguida."""
    ahora = ahora or timezone.now()
    previa = None
    vista = buscar(usuario, pk)
    if vista is not None:
        candidato = next((d for d in _destinos_vivos(vista) if str(d.pk) == str(destino_id or '').strip()), None)
        if candidato is not None and sin_texto_por_revisar(vista, candidato):
            if not puede_aprobar(usuario, vista, [candidato]):
                raise SinPermiso(TEXTO_SOLO_QUIEN_APRUEBA_RED)
            if comprobar is None:
                from .planificador_publicar import comprobar_sin_texto as comprobar
            previa = comprobar(candidato)
    with transaction.atomic():
        pieza, destinos, destino = _fallido(usuario, pk, destino_id)
        if any(d.estado == 'publicando' for d in destinos):
            raise CambioNoPermitido(TEXTO_ESPERA_PUBLICANDO)
        if destino.error_codigo in CODIGOS_SIN_REINTENTO:
            raise CambioNoPermitido(explicar_fallo(destino)[1])
        if huella(pieza, destinos) != pieza.huella_aprobada:
            raise CambioNoPermitido('La pieza cambió después de aprobarse: edítala y apruébala de nuevo.')
        if sin_texto_por_revisar(pieza, destino):
            previa = previa or ('dudoso',)
            if previa[0] == 'salio':
                destino.estado, destino.id_externo = 'publicada', str(previa[1])[:150]
                destino.enlace_publicado = previa[2] or f'https://www.facebook.com/{previa[1]}'
                destino.publicada_en, destino.error_codigo, destino.error_detalle = ahora, '', ''
                destino.save(usuario_id=usuario.id)
                _estado_por_destinos(pieza)
                pieza.save(usuario_id=usuario.id)
                return (f'Ya había salido en {_nombre_destino(destino)}: quedó como publicada y no se volvió a '
                        f'publicar.')
            if previa[0] == 'dudoso':
                if not revisado:
                    raise CambioNoPermitido(TEXTO_CONFIRMAR_REVISADO)
                destino.ultimo_intento = None
        _reiniciar(destino, usuario.id, conservar_contenedor=True)
        opciones = dict(pieza.opciones_red) if isinstance(pieza.opciones_red, dict) else {}
        pieza.opciones_red = _con_pedido(opciones, [destino.pk], usuario, ahora)
        _estado_por_destinos(pieza)
        pieza.save(usuario_id=usuario.id)
    return (f'Listo: {_nombre_destino(destino)} vuelve a la cola y sale en un momento. Donde ya salió no se vuelve a '
            f'publicar.')


def _imagen_para_red(archivo, red, tipo):
    """La imagen nueva de una red: los validadores del modelo (extensión y 20 MB), JPEG de hasta 1080 px y, en el feed
    de Instagram, la proporción de su ficha técnica."""
    from .models import PublicacionProgramada
    otros = [f.name for f in PublicacionProgramada._meta.fields if f.name != 'imagen']
    try:
        PublicacionProgramada(imagen=archivo).clean_fields(exclude=otros)
        contenido, (ancho, alto) = convertir_jpeg(archivo)
    except ValidationError as error:
        raise CambioNoPermitido(' '.join(error.messages))
    if red == 'instagram' and tipo == 'publicacion' and not proporcion_valida_ig(ancho, alto):
        raise CambioNoPermitido(error_imagen_feed(ancho, alto))
    return contenido


def guardar_arte_por_red(usuario, pieza, imagenes, textos):
    """Paso «Elige tus redes» del Crear con IA: guarda el arte adaptado de cada red (`opciones_red['imagen_red']`, JPEG ya
    compuesto en el lienzo de su formato) y el copy de cada red (`opciones_red['texto_red']`, solo si difiere del texto
    de la pieza). Reemplaza lo que había por red y borra los archivos viejos al confirmar. Solo redes que son destino de
    la pieza; la pieza sigue en borrador («Por aprobar») y la huella de la aprobación los incluye."""
    from django.core.files.base import ContentFile
    from .models import ruta_medio_planificador
    redes_pieza = {d.red for d in destinos_de(pieza)}
    creados = []
    try:
        with transaction.atomic():
            opciones = dict(pieza.opciones_red) if isinstance(pieza.opciones_red, dict) else {}
            nuevas = {}
            for red, jpeg in (imagenes or {}).items():
                if red in redes_pieza and jpeg and pieza.tipo in TIPOS_IMAGEN_RED:
                    nombre = almacen_de_imagenes().save(ruta_medio_planificador(pieza, 'imagen.jpg'), ContentFile(jpeg))
                    creados.append(nombre)
                    nuevas[red] = nombre
            propios = {}
            for red, texto in (textos or {}).items():
                texto = (texto or '').replace('\r\n', '\n').replace('\r', '\n').strip()
                if red in redes_pieza and pieza.tipo != 'historia' and texto and texto != (pieza.texto or '').strip():
                    validar_texto_red(red, texto, pieza.tipo)
                    propios[red] = texto
            viejas = [n for r, n in imagenes_de_red(pieza).items() if n and nuevas.get(r) != n]
            opciones[CLAVE_IMAGEN_RED] = nuevas
            opciones[CLAVE_TEXTO_RED] = propios
            pieza.opciones_red = opciones
            pieza.save(usuario_id=usuario.id)
            borrar_al_confirmar(viejas)
    except Exception:
        _borrar_archivos(creados)
        raise
    return pieza


def editar_destino(usuario, pk, destino_id, texto, imagen=None, ahora=None):
    """«Editar y reintentar» de UN destino que la red rechazó por el contenido: cambia el texto
    (`opciones_red['texto_destino'][id]`) y, en una pieza de una imagen, la imagen (`opciones_red['imagen_destino'][id]`)
    SOLO para ese destino: las demás cuentas, también las de la misma red, no cambian. Quien lo pide aprueba solo ese
    destino (`opciones_red['aprobado_destino'][id]`: quién y cuándo; la aprobación de la pieza no cambia), la huella se
    rehace con ese cambio, se descarta el contenedor de ese destino y sale con la tolerancia desde ahora. Para cambiar las imágenes de un
    carrusel o el video de un reel solo en una red está «Duplicar para <red>»."""
    from .models import ruta_medio_planificador
    ahora = ahora or timezone.now()
    texto = (texto or '').replace('\r\n', '\n').replace('\r', '\n').strip()
    creados = []
    try:
        with transaction.atomic():
            pieza, destinos, destino = _fallido(usuario, pk, destino_id)
            red = destino.red
            if destino.error_codigo not in CODIGOS_CONTENIDO:
                raise CambioNoPermitido(TEXTO_EDITAR_SOLO_CONTENIDO)
            if any(d.estado == 'publicando' for d in destinos):
                raise CambioNoPermitido(TEXTO_ESPERA_PUBLICANDO)
            if huella(pieza, destinos) != pieza.huella_aprobada:
                raise CambioNoPermitido('La pieza cambió después de aprobarse: edítala y apruébala de nuevo.')
            opciones = dict(pieza.opciones_red) if isinstance(pieza.opciones_red, dict) else {}
            clave = str(destino.pk)
            cambia_texto = pieza.tipo != 'historia' and texto != texto_base_destino(pieza, destino)
            if cambia_texto:
                validar_texto_red(red, texto, pieza.tipo)
                opciones[CLAVE_TEXTO_DESTINO] = {**_por_destino(pieza, CLAVE_TEXTO_DESTINO), clave: texto}
            anterior = ''
            if imagen is not None:
                if not imagen_editable(pieza):
                    raise CambioNoPermitido(TEXTO_IMAGEN_NO_POR_RED % NOMBRE_RED.get(red, red))
                contenido = _imagen_para_red(imagen, red, pieza.tipo)
                nombre = almacen_de_imagenes().save(ruta_medio_planificador(pieza, 'imagen.jpg'), contenido)
                creados.append(nombre)
                anterior = str(_por_destino(pieza, CLAVE_IMAGEN_DESTINO).get(clave) or '')
                opciones[CLAVE_IMAGEN_DESTINO] = {**_por_destino(pieza, CLAVE_IMAGEN_DESTINO), clave: nombre}
            if not cambia_texto and imagen is None:
                raise CambioNoPermitido(TEXTO_SIN_CAMBIOS)
            _reiniciar(destino, usuario.id, conservar_contenedor=False)
            persona = (f'{usuario.first_name} {usuario.last_name}'.strip() or usuario.username)[:80]
            opciones[CLAVE_APROBADO_DESTINO] = {**_por_destino(pieza, CLAVE_APROBADO_DESTINO), clave: {
                'usuario': usuario.id, 'persona': persona, 'fecha': ahora.strftime('%Y-%m-%d %H:%M')}}
            pieza.opciones_red = _con_pedido(opciones, [destino.pk], usuario, ahora)
            pieza.huella_aprobada = huella(pieza, _destinos_vivos(pieza))
            _estado_por_destinos(pieza)
            pieza.save(usuario_id=usuario.id)
            if anterior:
                borrar_al_confirmar([anterior])
    except Exception:
        _borrar_archivos(creados)
        raise
    cambios = _y([c for c, si in (('el texto', cambia_texto), ('la imagen', imagen is not None)) if si])
    return (f'Listo: {cambios} de {_nombre_destino(destino)} quedó aprobado y sale en un momento. En las demás redes '
            f'no cambia nada.')


def descartar_red(usuario, pk, destino_id, ahora=None):
    """«Descartar esta red»: UN destino que falló se deja sin publicar (borrado lógico del destino, sin estado ni
    migración nuevos) con el rastro de quién, cuándo y qué error tenía (`opciones_red['no_publicado']`). La pieza queda
    con el estado que dan las demás redes: publicada si todas salieron. Si la pieza seguía aprobada, la huella se
    rehace sin esa cuenta para que la tarea siga con las demás."""
    ahora = ahora or timezone.now()
    with transaction.atomic():
        pieza, destinos, destino = _fallido(usuario, pk, destino_id)
        if len(destinos) < 2:
            raise CambioNoPermitido(TEXTO_UNICA_RED)
        if any(d.estado == 'publicando' for d in destinos):
            raise CambioNoPermitido(TEXTO_ESPERA_PUBLICANDO)
        aprobada = huella(pieza, destinos) == pieza.huella_aprobada
        opciones = dict(pieza.opciones_red) if isinstance(pieza.opciones_red, dict) else {}
        _anotar_no_publicado(opciones, destino, usuario, ahora)
        destino.status = False
        destino.save(usuario_id=usuario.id)
        pieza.opciones_red = opciones
        if aprobada:
            pieza.huella_aprobada = huella(pieza, _destinos_vivos(pieza))
        _estado_por_destinos(pieza)
        pieza.save(usuario_id=usuario.id)
    return f'Listo: en {_nombre_destino(destino)} no se publicará. Queda anotado que lo decidiste tú.'


TIPO_HERMANA_TITULO = {'historia': 'historia', 'reel': 'reel', 'publicacion': 'publicación', 'video': 'video'}


def guardar_hermana(usuario, original, tipo, redes, imagen, grupo, arte):
    """Crear con IA: la pieza «hermana» de `original` de otro tipo (p. ej. la historia de una publicación) cuando en
    «Elige tus redes» se marcan formatos de los dos tipos para la misma cuenta. Lleva el mismo texto, fecha y hora, solo
    los destinos de `redes`, la imagen `imagen` (JPEG ya compuesto en su lienzo) y en `datos_ia` el mismo `grupo_ia` y
    el arte para reabrir el editor. Si ya hay una hermana de ese tipo en el grupo y sigue en borrador, se actualiza; si ya
    fue aprobada no se toca. Queda en borrador («Por aprobar»). Devuelve la pieza o None si no había nada que hacer."""
    from .models import DestinoPublicacion, PublicacionProgramada
    destinos = [d for d in destinos_de(original) if d.red in set(redes or ())]
    if not destinos or not imagen:
        return None
    creados = []
    try:
        with transaction.atomic():
            hermana = (PublicacionProgramada.objects.select_for_update()
                       .filter(status=True, tipo=tipo, datos_ia__grupo_ia=grupo).exclude(pk=original.pk).first())
            if hermana is not None and hermana.estado != 'borrador':
                return hermana
            if hermana is None:
                hermana = PublicacionProgramada(
                    titulo=f'{original.titulo} ({TIPO_HERMANA_TITULO.get(tipo, tipo)})'[:120], tipo=tipo,
                    usuario_creacion_id=usuario.id)
            hermana.texto = original.texto
            hermana.enlace = original.enlace
            hermana.idea_imagen = original.idea_imagen
            hermana.programada_para = original.programada_para
            hermana.datos_ia = {**(hermana.datos_ia or {}), 'grupo_ia': grupo, 'arte': arte}
            vieja = hermana.imagen.name if hermana.imagen else ''
            hermana.imagen.save('imagen.jpg', ContentFile(imagen), save=False)
            creados.append(hermana.imagen.name)
            hermana.save(usuario_id=usuario.id)
            actuales = {(d.sesion_id, d.red): d for d in hermana.destinos.filter(status=True)}
            pedidos = {(d.sesion_id, d.red) for d in destinos}
            for clave, destino in actuales.items():
                if clave not in pedidos:
                    destino.status = False
                    destino.save(usuario_id=usuario.id)
            for destino in destinos:
                if (destino.sesion_id, destino.red) not in actuales:
                    DestinoPublicacion(publicacion=hermana, sesion=destino.sesion, red=destino.red,
                                       usuario_creacion_id=usuario.id).save(usuario_id=usuario.id)
            if vieja and vieja != hermana.imagen.name:
                borrar_al_confirmar([vieja])
    except Exception:
        _borrar_archivos(creados)
        raise
    return hermana


def hermanas_de(pieza):
    """Las piezas del mismo grupo de Crear con IA (`datos_ia['grupo_ia']`), sin la propia, para mostrarlas juntas."""
    from .models import PublicacionProgramada
    grupo = (getattr(pieza, 'datos_ia', None) or {}).get('grupo_ia')
    if not grupo:
        return []
    return list(PublicacionProgramada.objects.filter(status=True, datos_ia__grupo_ia=grupo).exclude(pk=pieza.pk)
                .order_by('tipo', 'pk'))


def enlace_respaldo(destino):
    """Enlace cuando la red no devolvió uno: TikTok (sin id público en publicaciones «Solo yo») lleva al perfil de la
    cuenta; YouTube y LinkedIn se arman con su id. '' si no hay con qué armarlo."""
    import re
    externo = (destino.id_externo or '').strip()
    if destino.red == 'tiktok':
        usuario = (getattr(destino.sesion, 'nombre', '') or '').strip().lstrip('@')
        return f'https://www.tiktok.com/@{usuario}' if re.fullmatch(r'[A-Za-z0-9._]{2,24}', usuario) else ''
    if destino.red == 'youtube' and re.fullmatch(r'[A-Za-z0-9_-]{11}', externo):
        return f'https://www.youtube.com/watch?v={externo}'
    if destino.red == 'linkedin' and re.fullmatch(r'urn:li:[A-Za-z]+:[0-9A-Za-z_-]+', externo):
        return f'https://www.linkedin.com/feed/update/{externo}'
    return ''
