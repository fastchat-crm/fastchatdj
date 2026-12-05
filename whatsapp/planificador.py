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

Reel: de 3 a 5 imágenes (`MedioPublicacion`, en orden: una por escena), gancho, 2 o 3 frases, cierre y la música que sube
el cliente (MP3 o M4A, con la casilla de derechos). La pieza se arma en la cola (`whatsapp/reel_cola.py`) con tope de
reels por mes y por cliente, se revisa con su vista previa por fotogramas y, con el video listo (3 a 90 s, 9:16, hasta
100 MB), se aprueba y sale como reel en Instagram (contenedor `media_type=REELS`) y en Facebook (`/{page_id}/video_reels`):
https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media y
https://developers.facebook.com/docs/video-api/guides/reels-publishing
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

PROVEEDOR_RED = {'instagram': 'instagram', 'messenger': 'facebook'}
NOMBRE_RED = {'instagram': 'Instagram', 'facebook': 'Facebook', 'linkedin': 'LinkedIn', 'youtube': 'YouTube',
              'tiktok': 'TikTok'}
ICONO_RED = {'instagram': 'fab fa-instagram', 'facebook': 'fab fa-facebook'}
TIPOS_HABILITADOS = ('publicacion', 'historia', 'carrusel', 'reel')
TIPOS_FORMULARIO = (('publicacion', 'Publicación'), ('historia', 'Historia'), ('carrusel', 'Carrusel'), ('reel', 'Reel'))
REDES_HISTORIA = ('instagram', 'facebook')
REDES_CARRUSEL = ('instagram', 'facebook')
REDES_REEL = ('instagram', 'facebook')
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
TOLERANCIA_MIN = {'publicacion': 180, 'historia': 60, 'reel': 180, 'carrusel': 180}
PARAMETRO_TOLERANCIA = {'publicacion': 'planificador_tolerancia_min', 'historia': 'planificador_tolerancia_historia_min',
                        'reel': 'planificador_tolerancia_min', 'carrusel': 'planificador_tolerancia_min'}
FORMATO_FECHA = '%Y-%m-%dT%H:%M'
NO_ENCONTRADA = 'No encontramos esa pieza.'
TEXTO_TIPO_NO_DISPONIBLE = 'Este tipo de pieza todavía no se publica desde el planificador.'
TEXTO_HISTORIA_SIN_IMAGEN = 'La historia necesita una imagen.'
AYUDA_TIPO = ('Publicación: sale en el feed. Historia: solo la imagen, vertical 9:16 (1080 × 1920), y se ve 24 horas '
              'en Instagram y Facebook; el texto y el enlace no se publican. Carrusel: de 2 a 10 imágenes con el texto, '
              'en Instagram y Facebook. Reel: video vertical de unos 24 segundos armado con 3 a 5 imágenes, tus textos y '
              'tu música; se arma, se aprueba y sale como reel en Instagram y Facebook.')
TEXTO_REDES_CARRUSEL = ('El carrusel sale en Instagram y Facebook. LinkedIn, YouTube y TikTok todavía no publican '
                        'carruseles desde la plataforma.')
TEXTO_CARRUSEL_CANTIDAD = 'Un carrusel lleva de 2 a 10 imágenes'
TEXTO_REEL_CANTIDAD = 'Un reel lleva de 3 a 5 imágenes'
REEL_SEGUNDOS = (3, 90)
REEL_MAXIMO_MB = 100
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
TEXTO_BORRADOR_AJENO = 'Este borrador lo cambia quien lo creó, el dueño o un supervisor de cada cuenta destino.'


def cuentas_destino(usuario):
    """Cuentas de Instagram y Facebook activas que el usuario ve: las únicas a las que puede ir una pieza nueva."""
    from .permisos_sesion import sesiones_visibles
    return sesiones_visibles(usuario).filter(proveedor__in=list(PROVEEDOR_RED)).order_by('proveedor', 'nombre', 'id')


def cuentas_para(usuario, pieza=None):
    """Cuentas que el formulario ofrece: las de `cuentas_destino` y, al editar, las que la pieza ya tiene aunque estén
    pausadas (así editar no las quita sin avisar). Las eliminadas no se ofrecen."""
    from .models import SesionWhatsApp
    filtro = Q(pk__in=cuentas_destino(usuario).values('pk'))
    if pieza is not None:
        filtro |= Q(pk__in=[d.sesion_id for d in destinos_de(pieza)], status=True, proveedor__in=list(PROVEEDOR_RED))
    return SesionWhatsApp.objects.filter(filtro).order_by('proveedor', 'nombre', 'id')


def sesiones_propias(usuario):
    """Pks de las cuentas donde el usuario es dueño o miembro activo, también pausadas o eliminadas: una cuenta borrada
    no debe dejar sus piezas sin dueño (las demás redes de la pieza siguen publicando)."""
    from .models import SesionWhatsApp
    return SesionWhatsApp.objects.filter(
        Q(usuario=usuario) | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True)).values('pk')


def ids_vista_completa(usuario):
    """Ids de las cuentas donde el usuario aprueba (dueño o supervisor, también pausadas; la misma regla que
    `permisos_sesion.es_vista_completa`); None para el superusuario, que aprueba en todas."""
    if getattr(usuario, 'is_superuser', False):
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
                          pieza.musica.name if pieza.musica else '', pieza.video.name if pieza.video else ''])
    return hashlib.sha256(json.dumps(contenido, ensure_ascii=False).encode('utf-8')).hexdigest()


def cuenta_lista(sesion):
    """None si la cuenta puede publicar; si no, el código del problema (`cuenta_eliminada`, `cuenta_desconectada` o
    `sin_acceso`)."""
    if not sesion.status:
        return 'cuenta_eliminada'
    if not sesion.activo or sesion.estado != 'conectado':
        return 'cuenta_desconectada'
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


def proporcion_valida_ig(ancho, alto):
    return bool(alto) and PROPORCION_IG[0] <= ancho / alto <= PROPORCION_IG[1]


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
    """Puntos propios de una historia: red, imagen (obligatoria; vertical 9:16 recomendada) y qué no se publica."""
    puntos = []
    ajenas = sorted({NOMBRE_RED.get(d.red, d.red) for d in destinos if d.red not in REDES_HISTORIA})
    if ajenas:
        puntos.append(('error', f'Las historias solo salen en Instagram y Facebook: quita {", ".join(ajenas)}.'))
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
        largo_ok = len(texto) <= LIMITE_TEXTO_IG
        puntos.append(('ok' if largo_ok else 'error',
                       f'Texto: {_miles(len(texto))} de {_miles(LIMITE_TEXTO_IG)} caracteres'))
        hashtags = len(_HASHTAG.findall(texto))
        if hashtags > LIMITE_HASHTAGS_IG:
            puntos.append(('error', f'{hashtags} hashtags: Instagram acepta hasta {LIMITE_HASHTAGS_IG}'))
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
        puntos.append(('error', f'El carrusel solo sale en Instagram y Facebook: quita {", ".join(ajenas)}.'))
    texto = pieza.texto or ''
    if 'instagram' in redes:
        puntos.append(('ok' if len(texto) <= LIMITE_TEXTO_IG else 'error',
                       f'Texto: {_miles(len(texto))} de {_miles(LIMITE_TEXTO_IG)} caracteres'))
        hashtags = len(_HASHTAG.findall(texto))
        if hashtags > LIMITE_HASHTAGS_IG:
            puntos.append(('error', f'{hashtags} hashtags: Instagram acepta hasta {LIMITE_HASHTAGS_IG}'))
    elif texto:
        puntos.append(('ok', f'Texto: {_miles(len(texto))} caracteres'))
    medios = medios_de(pieza)
    if not CARRUSEL_MINIMO <= len(medios) <= CARRUSEL_MAXIMO:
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
        puntos.append(('ok' if len(texto) <= LIMITE_TEXTO_IG else 'error',
                       f'Texto: {_miles(len(texto))} de {_miles(LIMITE_TEXTO_IG)} caracteres'))
        hashtags = len(_HASHTAG.findall(texto))
        if hashtags > LIMITE_HASHTAGS_IG:
            puntos.append(('error', f'{hashtags} hashtags: Instagram acepta hasta {LIMITE_HASHTAGS_IG}'))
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


def tamano_video(pieza):
    """Bytes del MP4 del reel, o None si no se puede leer."""
    try:
        return pieza.video.size if pieza.video else None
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
    if not pieza.video:
        return []
    segundos = pieza.duracion_seg or '—'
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
    if pieza.tipo == 'reel':
        lineas = _que_pasara_reel(pieza, destinos)
        if not lineas:
            return []
        if pieza.programada_para:
            lineas.append(gettext('Sale solo el %(fecha)s a las %(hora)s; si Meta falla, se reintenta hasta %(tolerancia)s '
                                  'después y nunca sale tarde.') % _datos_salida(pieza))
        lineas.append(gettext('El video se borra del servidor 30 días después de publicado.'))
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
    else:
        puntos.extend(_revision_publicacion(pieza, destinos, medidas))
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

    def __init__(self, *args, usuario=None, pieza=None, ahora=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.pieza, self.ahora, self.jpeg = pieza, ahora or timezone.now(), None
        self.carrusel, self.carrusel_cambio, self.errores_carrusel = [], False, []
        self.guion_reel, self.musica_nueva, self.usuario = None, None, usuario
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
        if self.jpeg:
            medidas = self.jpeg[1]
        elif self.pieza is not None and self.pieza.imagen:
            medidas = dimensiones(self.pieza)
        else:
            medidas = None
        if datos.get('tipo') == 'carrusel':
            self.jpeg = None
            self._limpiar_carrusel(datos, redes, texto)
            return datos
        if datos.get('tipo') == 'reel':
            self.jpeg = None
            self._limpiar_carrusel(datos, redes, texto, reel=True)
            self._limpiar_reel(datos)
            return datos
        if datos.get('tipo') == 'historia':
            if medidas is None:
                self.add_error('imagen', TEXTO_HISTORIA_SIN_IMAGEN)
        elif 'instagram' in redes:
            if medidas is None:
                self.add_error('imagen', 'Instagram necesita una imagen.')
            elif not proporcion_valida_ig(*medidas):
                self.add_error('imagen', error_imagen_feed(*medidas))
            if len(texto) > LIMITE_TEXTO_IG:
                self.add_error('texto', f'Instagram acepta hasta {_miles(LIMITE_TEXTO_IG)} caracteres.')
            if len(_HASHTAG.findall(texto)) > LIMITE_HASHTAGS_IG:
                self.add_error('texto', f'Instagram acepta hasta {LIMITE_HASHTAGS_IG} hashtags.')
        if not texto and medidas is None and not datos.get('enlace') and not self.errors:
            raise forms.ValidationError('Escribe un texto, agrega un enlace o sube una imagen.')
        return datos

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
            self.add_error('cuentas', f'El {"reel" if reel else "carrusel"} solo sale en Instagram y Facebook: quita '
                                      f'{", ".join(ajenas)}.')
        if 'instagram' in redes:
            if len(texto) > LIMITE_TEXTO_IG:
                self.add_error('texto', f'Instagram acepta hasta {_miles(LIMITE_TEXTO_IG)} caracteres.')
            if len(_HASHTAG.findall(texto)) > LIMITE_HASHTAGS_IG:
                self.add_error('texto', f'Instagram acepta hasta {LIMITE_HASHTAGS_IG} hashtags.')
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
        datos.update({'gancho': gancho, 'cierre': cierre,
                      **{f'frase_{i}': frase for i, frase in enumerate(frases, 1)}})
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


def guardar(form, usuario, pieza=None, con_ia=False):
    """Crea o edita la pieza con los datos del formulario. Siempre queda en borrador: lo editado se vuelve a aprobar.
    `con_ia` (se usó un texto o una imagen de la IA) deja la pieza marcada "Hecha con IA" para siempre.
    Si la transacción falla, borra los archivos que ya había escrito."""
    creados = []
    try:
        return _guardar(form, usuario, pieza, creados, con_ia)
    except Exception:
        _borrar_archivos(creados)
        raise


def _guardar(form, usuario, pieza, creados, con_ia=False):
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
        contenido_nuevo = (bool(form.jpeg) or (pieza.texto or '') != (datos.get('texto') or '')
                           or pieza.tipo != datos['tipo'] or form.carrusel_cambio)
        pieza.titulo, pieza.texto, pieza.enlace = datos['titulo'], datos.get('texto') or '', datos.get('enlace') or ''
        pieza.tipo, pieza.programada_para = datos['tipo'], datos['programada_para']
        if form.jpeg:
            anterior = pieza.imagen.name if pieza.imagen else ''
            pieza.imagen.save('imagen.jpg', form.jpeg[0], save=False)
            creados.append(pieza.imagen.name)
        elif datos['tipo'] in ('carrusel', 'reel') and pieza.imagen:
            anterior, pieza.imagen = pieza.imagen.name, ''
        pieza.estado, pieza.aprobada_por, pieza.aprobada_en = 'borrador', None, None
        pieza.huella_aprobada = pieza.motivo_error = ''
        pieza.generado_con_ia = pieza.generado_con_ia or con_ia
        video_antes = pieza.video.name if pieza.video else ''
        del_reel = _guardar_reel(form, pieza, usuario, creados)
        if video_antes and video_antes != (pieza.video.name if pieza.video else ''):
            contenido_nuevo = True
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
        funcion = ('historias' if pieza.tipo == 'historia' or (pieza.tipo == 'reel' and destino.red == 'facebook')
                   else 'publicar')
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
                                                                       for d in destinos)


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
        exigir_tocar(usuario, pieza, destinos)
        imagen = pieza.imagen.name if pieza.imagen else ''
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
        if imagenes:
            almacen = almacen_de_imagenes()
            transaction.on_commit(lambda: [almacen.delete(nombre) for nombre in imagenes])
    return 'Pieza descartada.'


def _marca_de(cliente_id, destinos):
    """Nombre y color de la marca del cliente para el cierre del reel (Perfil de empresa y el color principal de su
    tema). Si el color no deja leer el texto blanco, se usa el azul de siempre."""
    from . import reel as modulo_reel
    nombre, color = '', ''
    try:
        from crm.models import PerfilNegocioIA
        perfil = PerfilNegocioIA.objects.filter(usuario_id=cliente_id, status=True).first()
        nombre = (getattr(perfil, 'nombre_empresa', '') or '').strip() if perfil else ''
    except Exception:
        nombre = ''
    try:
        from crm import tema_resolucion
        guardado = tema_resolucion._leer_guardado(cliente_id)
        color = str(guardado[0]) if guardado else ''
    except Exception:
        color = ''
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
        marca, color = _marca_de(cliente_id, destinos)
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
            raise CambioNoPermitido('Ya pasó la tolerancia de la hora programada: edítala y elige una nueva hora.')
        if huella(pieza, destinos) != pieza.huella_aprobada:
            raise CambioNoPermitido('La pieza cambió después de aprobarse: edítala y apruébala de nuevo.')
        for destino in destinos:
            if destino.estado in ('error', 'revisar'):
                _reiniciar(destino, usuario.id, conservar_contenedor=True)
        pieza.estado = 'publicando' if any(d.estado == 'publicada' for d in destinos) else 'programada'
        pieza.motivo_error = ''
        pieza.save(usuario_id=usuario.id)
    return 'La pieza vuelve a la cola: se publica en la próxima pasada.'
