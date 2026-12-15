"""Publicación de las piezas aprobadas del planificador. La corre `cron_jobs/publicar_programadas.py` cada 5 minutos.

`publicar_pendientes()` hace, en cada corrida:
  1. Concilia los destinos `publicando` con la reserva vencida (el proceso murió a mitad): nunca reintenta a ciegas.
     Instagram: consulta el contenedor (PUBLISHED busca el post; FINISHED, IN_PROGRESS o EXPIRED vuelven a la cola).
     Facebook: busca el post en la página; si no aparece, el destino pasa a `revisar` y decide una persona. Si Graph no
     responde, la conciliación se repite en la próxima pasada (hasta MAXIMO_CONCILIAR) antes de pedir revisión.
  2. Toma hasta LIMITE_POR_CORRIDA destinos `pendiente` de piezas `programada`/`publicando` cuya hora llegó y vuelve a
     leer cada uno antes de decidir: todo cambio que dependa de la aprobación se condiciona a que la huella y la hora
     sigan siendo las que se leyeron (una pieza editada o reaprobada a mitad de corrida no se toca).
  3. Fuera de la tolerancia (3 h; historias 1 h: `planificador.tolerancia`) marca error `fuera_de_hora` y no publica.
  4. Si el contenido no coincide con la huella aprobada, la pieza vuelve a borrador.
  5. Sin cuenta conectada pospone sin gastar intento; si la cuenta vuelve dentro de la tolerancia, sale sola. Una
     cuenta eliminada es error inmediato.
  6. Instagram: si el cupo de 24 h (`content_publishing_limit`) está lleno, pospone 60 min sin gastar intento.
  7. Reserva: bloquea la pieza (la misma orden de bloqueo que la pantalla) y pasa el destino de pendiente a publicando
     con una actualización condicional y un lease de 10 min.
  8. Facebook: un POST y guarda el id; antes de reintentar busca si el intento anterior salió igual. Instagram: crea el
     contenedor y guarda su id en el acto, espera FINISHED y hace media_publish; si ya había contenedor, lo concilia en
     vez de crear otro.
  9. Errores: transitorios con reintento a +5 y +15 min (3 intentos); cupo o tasa pospone sin gastar intento; acceso
     vencido (190) espera la reconexión; permanentes, error inmediato con el motivo en español.
 10. Recalcula el estado de la pieza.
 11. Pauta de «Generar con IA» (`pauta_publicacion.crear_pendientes`): al final, aparte de la publicación y sin
     frenarla, crea en pausa el anuncio de cada red que ya salió y tiene pauta elegida.

Historias con imagen (tipo `historia`): mismas reglas de arriba y tolerancia de 1 h. De una historia solo sale la
imagen; el texto y el enlace de la pieza no se envían.
  - Instagram: contenedor con `media_type=STORIES` e `image_url`, espera FINISHED y `media_publish`, igual que el feed
    (https://developers.facebook.com/docs/instagram-platform/content-publishing). Una historia no aparece en `/media`:
    si el contenedor quedó PUBLISHED sin saber el id, se busca en `/{ig_user_id}/stories` la única historia nueva
    desde el último intento; si no se distingue, el destino queda publicado sin id ni enlace (el contenedor PUBLISHED
    confirma que salió).
  - Facebook: Page Stories API (https://developers.facebook.com/docs/page-stories-api). Sube la foto sin publicar
    (`POST /{page_id}/photos` con `published=false`), guarda su id en `id_contenedor` y la publica con
    `POST /{page_id}/photo_stories`. La foto es la llave de idempotencia: antes de reintentar se busca en
    `/{page_id}/stories` la historia hecha con esa foto (`media_id`). Tras un timeout se espera un lease y se vuelve
    a buscar antes de publicar con la misma foto, que Meta no acepta en dos publicaciones.
  - Una historia puede no traer enlace permanente: se guarda el que haya (`permalink` o `url`) y nunca es un error.
Carruseles (tipo `carrusel`, de 2 a 10 imágenes de `MedioPublicacion`): mismas reglas, tolerancia y errores que una
publicación, con los mismos permisos (`permisos_para(..., 'publicar')`).
  - Instagram: un contenedor hijo por imagen (`is_carousel_item`) y el contenedor `CAROUSEL` con `children` y el
    texto; su id se guarda en `id_contenedor` y sigue el flujo del feed (FINISHED, `media_publish`, conciliación por
    texto). Los hijos no se guardan: si falla uno, no se crea el carrusel y se reintenta sin riesgo
    (https://developers.facebook.com/docs/instagram-platform/content-publishing#carousel-posts).
  - Facebook: fotos sin publicar y una entrada en `/{page_id}/feed` con `attached_media`
    (https://developers.facebook.com/docs/graph-api/reference/page/feed/). Si falla la subida de una foto, nada salió
    y se reintenta; tras un timeout del `/feed` se busca el post por el texto antes de publicar otra vez.
Ningún mensaje guardado ni log lleva tokens (`_sin_token` y `cuentas_oauth.enmascarar`). `limpiar_medios()` borra la
imagen de las piezas publicadas hace más de 30 días.
Reels (tipo `reel`, con el MP4 que arma `whatsapp/reel_cola.py` o el que subió la persona; y el tipo `video` en
Instagram y Facebook, que sale como reel por este mismo camino: `planificador.sale_como_reel`): mismas reglas,
tolerancia y errores que una publicación. Meta descarga el MP4 por su URL pública (`BASE_URL_PRODUCCION` +
`/media/planificador/.../<uuid4>.mp4`).
  - Instagram: contenedor `media_type=REELS` con `video_url`, `caption`, `share_to_feed=true` y `thumb_offset`; su id va
    a `id_contenedor` y sigue el flujo del feed, con un sondeo más largo (hasta CONSULTAS_REEL consultas cada
    PAUSA_REEL_SEG s dentro del plazo de la corrida; si sigue IN_PROGRESS se revisa en 5 min sin gastar intento, con la
    tolerancia de 3 h como tope) y conciliación por texto en `/media`
    (https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media).
  - Facebook: `POST /{page_id}/video_reels` con `upload_phase=start` (el `video_id` va a `id_contenedor` en el acto: es la
    llave de idempotencia), subida con `file_url` a rupload y `upload_phase=finish` con `video_state=PUBLISHED`. Antes de
    reintentar y al conciliar se lee el estado del video (`GET /{video_id}?fields=status`): publicado, con error, vencido
    o con la subida fallida (se empieza de nuevo con otro `video_id`) o en proceso; antes de iniciar se respeta el tope
    de LIMITE_REELS_FB reels cada 24 h por página; un video sin publicar no sale solo y volver a subir o publicar el mismo `video_id` no crea otro reel
    (https://developers.facebook.com/docs/video-api/guides/reels-publishing).
TikTok (`tiktok/api_contenido.py`): video propio (tipo `video`, FILE_UPLOAD) y foto o carrusel de fotos (`PULL_FROM_URL`),
en «Publicar directo» (Direct Post, con la privacidad y las opciones que eligió la persona) o «Enviar como borrador» (a la
bandeja de la app; queda en el estado `enviada` con SEND_TO_USER_INBOX). El `publish_id` va a `id_contenedor` en cuanto TikTok acepta y nunca se sube otra vez
con él: se consulta `/v2/post/publish/status/fetch/` hasta PUBLISH_COMPLETE o FAILED
(https://developers.tiktok.com/doc/content-posting-api-reference-get-video-status).
Ver .ai/docs/planificador_contenido.md.
"""
import logging
import os
import re
import socket
import time
from datetime import datetime, timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.utils import timezone

from . import planificador
from .planificador import NOMBRE_RED, nombre_cuenta

logger = logging.getLogger(__name__)

LIMITE_POR_CORRIDA = 30
SEGUNDOS_POR_CORRIDA = 4 * 60
LEASE = timedelta(minutes=10)
ESPERAS_CONCILIAR = ((timedelta(minutes=2), timedelta(minutes=1)), (timedelta(minutes=6), timedelta(minutes=2)),
                     (timedelta(minutes=15), timedelta(minutes=5)))
ESPERAS_REINTENTO = (timedelta(minutes=5), timedelta(minutes=15))
REPUBLICAR_HISTORIA_FB = timedelta(minutes=10)
POSPONER_CUENTA = timedelta(minutes=15)
POSPONER_CUPO = timedelta(minutes=60)
POSPONER_CONTENEDOR = timedelta(minutes=5)
MAXIMO_CONCILIAR = timedelta(hours=6)
CONSULTAS_CONTENEDOR = 3
PAUSA_CONTENEDOR_SEG = 3
CONSULTAS_REEL = 6
PAUSA_REEL_SEG = 10
LIMITE_REELS_FB = 30
VENTANA_REELS_FB = timedelta(hours=24)
VIDEO_VENCIDO = ('expired', 'upload_failed')
PERMISOS_EXTRA_REEL_IG = ('pages_read_engagement',)
CONSULTAS_TIKTOK = 6
PAUSA_TIKTOK_SEG = 10
POSPONER_TIKTOK = timedelta(minutes=5)
EN_PROCESO_TIKTOK = ('PROCESSING_UPLOAD', 'PROCESSING_DOWNLOAD', '')
REINTENTABLES_TIKTOK = ('tiempo', 'red', 'rate_limit_exceeded', 'subida')
HOLGURA_CONCILIAR = timedelta(minutes=10)
DUDOSO = 'dudoso'
DIAS_RESCATE = 7
LIMITE_BUSQUEDA = 10
ESPERA_LISTA_YOUTUBE = timedelta(minutes=30)
VENTANA_INTENTO = LEASE + timedelta(minutes=5)
TIMEOUT_REVISION = 10
TIPOS_FOTO = ('photo',)
TIPOS_ALBUM = ('album',)
TIPOS_SIN_FOTO = ('', 'share', 'status')
TIPOS_CONOCIDOS = TIPOS_FOTO + TIPOS_ALBUM + TIPOS_SIN_FOTO + (
    'video', 'video_inline', 'video_autoplay', 'animated_image_video', 'animated_image_share', 'event', 'note',
    'cover_photo', 'profile_media', 'native_templates')
DIAS_MEDIOS = 30
LOTE_MEDIOS = 200
CODIGOS_TOKEN = {190}
CODIGOS_CUPO = {4, 9, 17, 32, 613}
SUBCODIGOS_CUPO = {2207042}
CODIGOS_TRANSITORIOS = {1, 2, 9007}
SUBCODIGOS_TRANSITORIOS = {2207027}
CODIGOS_FORMATO = {100, 36000, 36001, 36003, 9004}
MOTIVOS = {
    'fuera_de_hora': 'No salió a tiempo: pasó la tolerancia de {tolerancia} después de la hora programada{causa}. '
                     'Reprográmala.',
    'cuenta_desconectada': 'La cuenta {cuenta} no está conectada: reconéctala en Conexiones y sale sola si vuelve '
                           'antes de las {limite}.',
    'sin_acceso': 'La cuenta {cuenta} no tiene acceso para publicar: reconéctala en Conexiones y sale sola si vuelve '
                  'antes de las {limite}.',
    'token_vencido': 'Venció o se revocó el acceso a {cuenta}: reconéctala en Conexiones y sale sola si vuelve antes '
                     'de las {limite}.',
    'cuenta_eliminada': 'La cuenta {cuenta} se eliminó: quítala de la pieza.',
    'cupo': '{red} llegó a su cupo de publicaciones; se reintenta a las {hora}.',
    'transitorio': 'Meta no respondió (intento {intento} de {maximo}); se reintenta a las {hora}.',
    'agotado': 'Meta no respondió en {maximo} intentos.',
    'contenedor_en_proceso': 'Instagram sigue procesando la imagen; se revisa a las {hora}.',
    'permiso': 'Falta un permiso de Meta: revisa {permisos}',
    'permiso_faltante': 'Falta activar en Meta: {permisos}',
    'formato': '{red} rechazó la imagen o el texto{codigo}: revisa el formato.',
    'permanente': '{red} rechazó la publicación{codigo}.',
    'contenedor': 'Instagram no pudo procesar la imagen.',
    'sin_imagen': 'Instagram necesita una imagen.',
    'historia_sin_imagen': planificador.TEXTO_HISTORIA_SIN_IMAGEN,
    'historia_red': 'Las historias solo salen en Instagram y Facebook.',
    'formato_historia': '{red} rechazó la imagen de la historia{codigo}: revisa el formato.',
    'permanente_historia': '{red} rechazó la historia{codigo}.',
    'formato_historia_video': '{red} rechazó el video de la historia{codigo}: revisa el formato.',
    'permanente_historia_video': '{red} rechazó la historia en video{codigo}.',
    'historia_video': '{red} no pudo procesar el video de la historia: revisa el formato y vuelve a subirlo.',
    'tipo': planificador.TEXTO_TIPO_NO_DISPONIBLE,
    'reel_red': 'El reel solo sale en Instagram y Facebook.',
    'reel_sin_video': 'El reel no tiene video: súbelo o ármalo de nuevo y vuelve a aprobarlo.',
    'reel_en_proceso': '{red} sigue procesando el video del reel; se revisa a las {hora}.',
    'reel_video': '{red} no pudo procesar el video del reel: revisa el formato y vuelve a armarlo.',
    'formato_reel': '{red} rechazó el video del reel{codigo}: revisa el formato.',
    'permanente_reel': '{red} rechazó el reel{codigo}.',
    'cupo_reels': 'Facebook permite 30 reels por día en esta página; se reintenta a las {hora}.',
    'revisar': 'No se confirmó si salió en {red}: revisa {cuenta} antes de reintentar.',
    'huella': 'La pieza cambió después de aprobarse: vuelve a aprobarla.',
    'video_red': 'El video propio sale en TikTok, LinkedIn, YouTube y, como reel, en Instagram y Facebook.',
    'tiktok_tipo': planificador.TEXTO_TIKTOK_TIPOS,
    'tiktok_sin_imagen': planificador.TEXTO_TIKTOK_SIN_IMAGEN,
    'video_sin_archivo': 'La pieza no tiene video: edítala, sube el video y vuelve a aprobarla.',
    'tiktok_en_proceso': 'TikTok sigue procesando el video; se revisa a las {hora}.',
    'transitorio_tiktok': 'TikTok no pudo recibir el video (intento {intento} de {maximo}); se reintenta a las {hora}.',
    'agotado_tiktok': 'TikTok no pudo recibir el video en {maximo} intentos.',
    'li_yt_tipo': 'LinkedIn admite publicación y video; YouTube, solo video.',
    'cupo_youtube': '{detalle} Se intenta de nuevo a las {hora}, sin gastar intentos.',
    'revisar_li_yt': 'No se confirmó si salió en {red}: revisa {cuenta} antes de reintentar.',
}
RESUMEN_PERMISO = 'falta activar un permiso de Meta.'
DETALLE_GENERICO = re.compile(
    r'(?i)^\s*(\(#\d+\)\s*)?(error( de meta)?|unknown error|an? (unknown|unexpected) error( has occurr?ed)?[^.]*|'
    r'permissions? error|missing permissions?|.*(has not|hasn\'t) authori[sz]ed the application.*|'
    r'.*requires? .*permissions?.*)\.?\s*$')
CAUSAS = {'cuenta_desconectada': ' (la cuenta no estaba conectada)', 'sin_acceso': ' (la cuenta no tenía acceso)',
          'token_vencido': ' (el acceso a la cuenta estaba vencido)', 'cupo': ' (Instagram estaba en su cupo)'}


def _proceso():
    return f'{socket.gethostname()}:{os.getpid()}'[:60]


def _token(sesion):
    config = getattr(sesion, 'config_instagram' if sesion.proveedor == 'instagram' else 'config_messenger', None)
    return getattr(config, 'access_token', '') or ''


def limpio(texto, sesion=None):
    """Texto sin el token de la cuenta ni ningún secreto, cortado a 500: lo único que se guarda o se registra."""
    from meta.instagram import _sin_token
    from .cuentas_oauth import enmascarar
    return enmascarar(_sin_token(str(texto or ''), _token(sesion) if sesion is not None else ''))


def url_publica(pieza, red=None, destino=None):
    """URL pública de la imagen (Meta la descarga): `BASE_URL_PRODUCCION` + `/media/...`. Con `destino`, la imagen que
    se cambió solo para ese destino («Editar y reintentar»), si hay."""
    if not pieza.imagen:
        return ''
    propia = planificador.imagen_de_destino(pieza, destino, red)
    url = pieza.imagen.storage.url(propia) if propia else pieza.imagen.url
    return str(getattr(settings, 'BASE_URL_PRODUCCION', '') or '').rstrip('/') + url


MOTIVOS.update({
    'carrusel_red': 'El carrusel solo sale en Instagram, Facebook y TikTok.',
    'carrusel_imagenes': f'{planificador.TEXTO_CARRUSEL_CANTIDAD}: edítalo y vuelve a aprobarlo.',
})


def url_video(pieza):
    """URL pública del video del reel (el armado o el que subió la persona, `planificador.video_de_reel`):
    `BASE_URL_PRODUCCION` + `/media/planificador/...` con un nombre que no se puede adivinar; nginx no lista la carpeta."""
    video = planificador.video_de_reel(pieza)
    if not video:
        return ''
    return str(getattr(settings, 'BASE_URL_PRODUCCION', '') or '').rstrip('/') + video.url


def urls_carrusel(pieza):
    """URL pública de cada imagen del carrusel, en orden."""
    base = str(getattr(settings, 'BASE_URL_PRODUCCION', '') or '').rstrip('/')
    return [base + medio.imagen.url for medio in planificador.medios_de(pieza)]


def texto_para(pieza, red, destino=None):
    """Texto que sale en la red. En Facebook con imagen (o carrusel), el enlace va al final del texto (la foto no
    lleva link). Si alguien corrigió el texto solo para ese destino («Editar y reintentar»), sale ese."""
    texto = planificador.texto_base_destino(pieza, destino, red)
    if red == 'facebook' and (pieza.imagen or pieza.tipo in ('carrusel', 'reel', 'video')) and pieza.enlace:
        return f'{texto}\n\n{pieza.enlace}'.strip()
    return texto


def normalizado(texto):
    """Texto sin diferencias de espacios ni saltos de línea, para reconocer un post ya publicado."""
    return ' '.join(str(texto or '').split())


def clasificar(respuesta):
    """(clase, código de Graph) de una respuesta fallida. Sin respuesta de Meta (timeout, red caída) es
    'desconocido': puede haber salido igual."""
    error = respuesta.get('error')
    estado = respuesta.get('status')
    if estado is None:
        return 'desconocido', None
    codigo = subcodigo = None
    if isinstance(error, dict):
        codigo, subcodigo = error.get('code'), error.get('error_subcode')
        if codigo in CODIGOS_TOKEN:
            return 'token_vencido', codigo
        if codigo in CODIGOS_CUPO or subcodigo in SUBCODIGOS_CUPO:
            return 'cupo', codigo
        if codigo in CODIGOS_TRANSITORIOS or subcodigo in SUBCODIGOS_TRANSITORIOS or error.get('is_transient'):
            return 'transitorio', codigo
        if codigo == 10 or (isinstance(codigo, int) and 200 <= codigo < 300):
            return 'permiso', codigo
        if codigo in CODIGOS_FORMATO or (isinstance(subcodigo, int) and 2207000 <= subcodigo < 2208000):
            return 'formato', codigo
    if estado >= 500 or estado == 429:
        return 'transitorio', codigo
    return 'permanente', codigo


def con_detalle(texto, detalle):
    """El motivo con el detalle de Meta al final, salvo que el detalle sea genérico (`DETALLE_GENERICO`)."""
    detalle = (detalle or '').strip()
    if not detalle or DETALLE_GENERICO.match(detalle):
        return texto
    return f'{texto}{" " if texto.endswith(".") else ". "}Detalle de Meta: {detalle}'


def resumen_de(destino):
    """Una línea por cuenta para el bloque superior de la pieza: el motivo sin el detalle de Meta; en un error de
    permiso, solo que falta un permiso (cuál, en el destino)."""
    if destino.error_codigo == 'permiso':
        texto = RESUMEN_PERMISO
    else:
        texto = (destino.error_detalle or '').split(' Detalle de Meta: ', 1)[0].strip() or 'error'
    return f'{NOMBRE_RED.get(destino.red, destino.red)} ({nombre_cuenta(destino.sesion)}): {texto}'


def _texto_error(respuesta):
    error = respuesta.get('error')
    if isinstance(error, dict):
        return error.get('message') or ''
    return str(error or '')


def _fecha_graph(valor):
    """Fecha de Graph ('2026-11-27T15:00:00+0000') en la hora local sin zona, o None."""
    try:
        from zoneinfo import ZoneInfo
        fecha = datetime.strptime(str(valor), '%Y-%m-%dT%H:%M:%S%z')
        return fecha.astimezone(ZoneInfo(settings.TIME_ZONE)).replace(tzinfo=None)
    except (TypeError, ValueError, LookupError):
        return None


def candidatos(ahora, limite=LIMITE_POR_CORRIDA):
    from .models import DestinoPublicacion
    return list(DestinoPublicacion.objects.filter(
        status=True, estado='pendiente', publicacion__status=True,
        publicacion__estado__in=('programada', 'publicando'), publicacion__programada_para__lte=ahora,
    ).filter(Q(proximo_intento__isnull=True) | Q(proximo_intento__lte=ahora))
        .select_related('publicacion', 'sesion').order_by('publicacion__programada_para', 'id')[:limite])


def colgados(ahora, limite=LIMITE_POR_CORRIDA):
    from .models import DestinoPublicacion
    return list(DestinoPublicacion.objects.filter(status=True, estado='publicando', publicacion__status=True)
                .filter(Q(bloqueado_hasta__lt=ahora) | Q(bloqueado_hasta__isnull=True))
                .select_related('publicacion', 'sesion').order_by('bloqueado_hasta', 'id')[:limite])


def espera_conciliar(destino, ahora):
    """Cuánto esperar antes de volver a preguntar a la red si ya salió: 1 min al principio, luego 2 y 5, y LEASE
    pasados 15 min desde el último intento. Preguntar solo lee el estado, así que no hay riesgo de publicar dos veces."""
    if not destino.ultimo_intento:
        return LEASE
    pasado = ahora - destino.ultimo_intento
    for hasta, espera in ESPERAS_CONCILIAR:
        if pasado < hasta:
            return espera
    return LEASE


class Publicador:
    def __init__(self, ahora, servicios=None, pausa=time.sleep, plazo=None):
        from meta.instagram import InstagramService, MessengerService
        self.ahora = ahora
        self.inicio = time.monotonic()
        self.plazo = plazo
        self.servicios = servicios or {'instagram': InstagramService(), 'facebook': MessengerService()}
        if 'tiktok' in self.servicios:
            self.tiktok = self.servicios['tiktok']
        else:
            from tiktok.api_contenido import ClienteTikTok
            self.tiktok = ClienteTikTok
        self.pausa = pausa
        self.proceso = _proceso()
        self.cupos = {}

    def momento(self):
        """La hora de la corrida más lo que lleva corriendo: para la tolerancia y el lease de cada destino."""
        return self.ahora + timedelta(seconds=max(0.0, time.monotonic() - self.inicio))

    def _destinos(self, **filtro):
        from .models import DestinoPublicacion
        return DestinoPublicacion.objects.filter(**filtro)

    @staticmethod
    def _aprobacion(pieza):
        """Filtro de "la pieza sigue aprobada como se leyó": huella y hora iguales."""
        return {'publicacion__status': True, 'publicacion__huella_aprobada': pieza.huella_aprobada,
                'publicacion__programada_para': pieza.programada_para}

    def _actualizar(self, destino, desde, aprobacion=None, **campos):
        campos.setdefault('fecha_modificacion', self.ahora)
        return self._destinos(pk=destino.pk, estado=desde, **(aprobacion or {})).update(**campos) == 1

    def _log(self, destino, que, codigo=None):
        logger.warning('Planificador: pieza %s → %s (cuenta %s): %s%s', destino.publicacion_id, destino.red,
                       destino.sesion_id, que, f' (Graph {codigo})' if codigo else '')

    def _motivo(self, clave, destino, codigo=None, **extra):
        pieza = destino.publicacion
        datos = {'cuenta': nombre_cuenta(destino.sesion), 'red': NOMBRE_RED.get(destino.red, destino.red),
                 'codigo': f' (código {codigo})' if codigo else '', 'maximo': destino.max_intentos,
                 'limite': f'{planificador.vence_destino(pieza, destino):%H:%M}',
                 'tolerancia': planificador.texto_tolerancia(pieza.tipo), 'causa': '', **extra}
        return MOTIVOS[clave].format(**datos)

    def _final(self, destino, codigo, detalle, desde='publicando', aprobacion=None):
        self._log(destino, codigo)
        return self._actualizar(destino, desde, aprobacion, estado='error', error_codigo=codigo,
                                error_detalle=limpio(detalle, destino.sesion), bloqueado_hasta=None, bloqueado_por='',
                                proximo_intento=None)

    def _posponer(self, destino, codigo, detalle, espera, desde='publicando', aprobacion=None):
        self._log(destino, f'pospuesta ({codigo})')
        return self._actualizar(destino, desde, aprobacion, estado='pendiente', proximo_intento=self.ahora + espera,
                                error_codigo=codigo, error_detalle=limpio(detalle, destino.sesion),
                                bloqueado_hasta=None, bloqueado_por='')

    def _revisar(self, destino):
        self._log(destino, 'revisar')
        return self._actualizar(destino, 'publicando', estado='revisar', error_codigo='revisar',
                                error_detalle=self._motivo('revisar', destino), bloqueado_hasta=None, bloqueado_por='')

    def _a_cola(self, destino, **campos):
        return self._actualizar(destino, 'publicando', estado='pendiente', proximo_intento=None, bloqueado_hasta=None,
                                bloqueado_por='', **campos)

    def _esperar_conciliacion(self, destino):
        """Graph no respondió al conciliar: se vuelve a intentar al vencer un lease nuevo, hasta MAXIMO_CONCILIAR desde
        el último intento; después decide una persona."""
        if destino.ultimo_intento and self.ahora - destino.ultimo_intento > MAXIMO_CONCILIAR:
            self._revisar(destino)
            return 'revisar'
        self._log(destino, 'conciliación pendiente')
        self._actualizar(destino, 'publicando', bloqueado_hasta=self.momento() + espera_conciliar(destino, self.ahora),
                         bloqueado_por=self.proceso)
        return 'pospuestas'

    def _publicada(self, destino, id_externo, enlace=''):
        try:
            with transaction.atomic():
                listo = self._actualizar(destino, 'publicando', estado='publicada', id_externo=str(id_externo)[:150],
                                         enlace_publicado=enlace or '', publicada_en=self.ahora, bloqueado_hasta=None,
                                         bloqueado_por='', proximo_intento=None, error_codigo='', error_detalle='')
        except IntegrityError:
            return self._revisar(destino) and 'revisar'
        self._log(destino, 'publicada')
        return 'publicadas' if listo else 'omitidas'

    def _fallo(self, destino, respuesta, contenedor=False):
        """Fallo con respuesta de Meta (o sin respuesta al crear un contenedor, que nunca publica)."""
        clase, codigo = clasificar(respuesta)
        detalle = limpio(_texto_error(respuesta), destino.sesion)
        traduccion = None
        if clase in ('token_vencido', 'permiso') and destino.red in ('facebook', 'instagram'):
            from seguridad.fallos_permisos import registrar
            traduccion = registrar('meta', respuesta.get('error'), respuesta.get('status'), sesion_id=destino.sesion_id,
                                   origen='publicar')
        if clase == 'desconocido' and contenedor:
            clase = 'transitorio'
        if clase == 'token_vencido':
            from meta.errores_token import texto_error_token
            motivo = f"{self._motivo('token_vencido', destino)} {texto_error_token(respuesta.get('error'))}".strip()
            self._posponer(destino, 'token_vencido', motivo, POSPONER_CUENTA)
            return 'pospuestas'
        if clase == 'cupo':
            self._posponer(destino, 'cupo', self._motivo('cupo', destino, hora=f'{self.ahora + POSPONER_CUPO:%H:%M}'),
                           POSPONER_CUPO)
            return 'pospuestas'
        if clase == 'transitorio':
            intentos = destino.intentos + 1
            if intentos >= destino.max_intentos:
                self._final(destino, 'agotado', self._motivo('agotado', destino) + (f' Detalle de Meta: {detalle}' if detalle else ''))
                self._actualizar(destino, 'error', intentos=intentos)
                return 'errores'
            espera = ESPERAS_REINTENTO[min(intentos, len(ESPERAS_REINTENTO)) - 1]
            self._log(destino, f'reintento {intentos}', codigo)
            self._actualizar(destino, 'publicando', estado='pendiente', intentos=intentos, proximo_intento=self.ahora + espera,
                             error_codigo='transitorio', bloqueado_hasta=None, bloqueado_por='',
                             error_detalle=self._motivo('transitorio', destino, intento=intentos + 1,
                                                        hora=f'{self.ahora + espera:%H:%M}'))
            return 'reintentos'
        clave = clase if clase in ('permiso', 'formato') else 'permanente'
        tipo = ('reel' if planificador.sale_como_reel(destino.publicacion, destino.red) else 'historia_video'
                if planificador.historia_en_video(destino.publicacion) else destino.publicacion.tipo)
        propio = f'{clave}_{tipo}'
        motivo = propio if propio in MOTIVOS else clave
        self._log(destino, clave, codigo)
        texto = self._motivo_permiso(destino) if clave == 'permiso' else self._motivo(motivo, destino, codigo)
        self._final(destino, clave, con_detalle(texto, detalle))
        if clave == 'permiso' and traduccion:
            self._anotar_permiso(destino, traduccion)
        return 'errores'

    @staticmethod
    def _anotar_permiso(destino, traduccion):
        """Guarda, para ESTE destino, la traducción del fallo de permiso (`seguridad.fallos_permisos`: a quién le toca,
        el permiso y el código) en `opciones_red['permisos_red'][<id del destino>]`, con la pieza bloqueada. La pantalla
        explica el fallo con ella y no con el último fallo de la cuenta, que puede ser de otra pieza."""
        from .models import PublicacionProgramada
        try:
            with transaction.atomic():
                pieza = PublicacionProgramada.objects.select_for_update().filter(pk=destino.publicacion_id).first()
                if pieza is None:
                    return
                opciones = dict(pieza.opciones_red) if isinstance(pieza.opciones_red, dict) else {}
                anotados = dict(opciones.get(planificador.CLAVE_PERMISOS_RED) or {})
                anotados[str(destino.pk)] = {clave: str(traduccion.get(clave) or '')
                                             for clave in ('quien', 'permiso', 'codigo')}
                opciones[planificador.CLAVE_PERMISOS_RED] = anotados
                PublicacionProgramada.objects.filter(pk=pieza.pk).update(opciones_red=opciones)
        except Exception as ex:
            logger.warning('Planificador: no se pudo anotar el permiso del destino %s (%s)', destino.pk,
                           type(ex).__name__)

    def _motivo_permiso(self, destino):
        """Qué permiso falta, corto: "Falta activar en Meta: <permiso>" con los que Meta dice que no tiene el token
        (`permisos_cuenta.permisos_para`); si Meta no lo confirma, los que pide publicar o subir historias en esa red.
        El botón "Abrir Conectar redes" del panel lleva a la tarjeta de la cuenta."""
        from .permisos_cuenta import permisos_para
        tipo = destino.publicacion.tipo
        reel = planificador.sale_como_reel(destino.publicacion, destino.red)
        funcion = 'historias' if tipo == 'historia' or (reel and destino.red == 'facebook') else 'publicar'
        permisos, confirmado = permisos_para(destino.sesion, funcion)
        if reel and destino.red == 'instagram' and not confirmado:
            permisos = list(permisos) + [p for p in PERMISOS_EXTRA_REEL_IG if p not in permisos]
        if confirmado:
            return self._motivo('permiso_faltante', destino, permisos=', '.join(permisos))
        lista = ', '.join(permisos[:-1]) + f' y {permisos[-1]}' if len(permisos) > 1 else ''.join(permisos)
        return self._motivo('permiso', destino, permisos=lista or 'los permisos de publicación')

    def servicio(self, red):
        return self.servicios[red]

    def _releer(self, destino):
        return self._destinos(pk=destino.pk, status=True, estado='pendiente', publicacion__status=True).select_related(
            'publicacion', 'sesion').first()

    def procesar(self, destino):
        destino = self._releer(destino)
        if destino is None or (destino.proximo_intento and destino.proximo_intento > self.ahora):
            return 'omitidas'
        pieza, sesion = destino.publicacion, destino.sesion
        if pieza.estado not in ('programada', 'publicando') or pieza.programada_para > self.ahora:
            return 'omitidas'
        aprobacion = self._aprobacion(pieza)
        ya_en_tiktok = destino.red in planificador.REDES_VIDEO and destino.id_contenedor
        if self.momento() > planificador.vence_destino(pieza, destino) and not ya_en_tiktok:
            causa = CAUSAS.get(destino.error_codigo, '')
            self._final(destino, 'fuera_de_hora', self._motivo('fuera_de_hora', destino, causa=causa), 'pendiente', aprobacion)
            return 'vencidas'
        destinos = planificador._destinos_vivos(pieza)
        if planificador.huella(pieza, destinos) != pieza.huella_aprobada:
            return self._huella_distinta(destino, pieza, aprobacion)
        if pieza.tipo not in planificador.TIPOS_HABILITADOS:
            self._final(destino, 'tipo', self._motivo('tipo', destino), 'pendiente', aprobacion)
            return 'errores'
        if pieza.tipo == 'reel' and destino.red not in planificador.REDES_REEL:
            self._final(destino, 'tipo', self._motivo('reel_red', destino), 'pendiente', aprobacion)
            return 'errores'
        if pieza.tipo == 'reel' and not planificador.video_de_reel(pieza):
            self._final(destino, 'sin_imagen', self._motivo('reel_sin_video', destino), 'pendiente', aprobacion)
            return 'errores'
        if pieza.tipo == 'video' and destino.red in planificador.REDES_REEL and not pieza.video_subido:
            self._final(destino, 'sin_imagen', self._motivo('video_sin_archivo', destino), 'pendiente', aprobacion)
            return 'errores'
        historia = pieza.tipo == 'historia'
        if historia and destino.red not in planificador.REDES_HISTORIA:
            self._final(destino, 'tipo', self._motivo('historia_red', destino), 'pendiente', aprobacion)
            return 'errores'
        if pieza.tipo == 'carrusel' and destino.red not in planificador.REDES_CARRUSEL:
            self._final(destino, 'tipo', self._motivo('carrusel_red', destino), 'pendiente', aprobacion)
            return 'errores'
        tiktok = destino.red in planificador.REDES_VIDEO
        oauth = destino.red in planificador.REDES_LI_YT
        if oauth and pieza.tipo not in planificador.TIPOS_POR_RED_OAUTH[destino.red]:
            self._final(destino, 'tipo', self._motivo('li_yt_tipo', destino), 'pendiente', aprobacion)
            return 'errores'
        if ((pieza.tipo == 'video' and destino.red not in planificador.REDES_DEL_VIDEO)
                or (tiktok and pieza.tipo not in planificador.TIPOS_TIKTOK)):
            clave = 'video_red' if pieza.tipo == 'video' else 'tiktok_tipo'
            self._final(destino, 'tipo', self._motivo(clave, destino), 'pendiente', aprobacion)
            return 'errores'
        problema = planificador.cuenta_lista(sesion)
        if problema == 'cuenta_eliminada':
            self._final(destino, problema, self._motivo(problema, destino), 'pendiente', aprobacion)
            return 'errores'
        if problema:
            self._posponer(destino, problema, self._motivo(problema, destino), POSPONER_CUENTA, 'pendiente', aprobacion)
            return 'pospuestas'
        if (planificador.sale_como_reel(pieza, destino.red) and destino.red == 'facebook' and not destino.id_contenedor
                and self._cupo_reels_lleno(destino)):
            self._posponer(destino, 'cupo_reels', self._motivo('cupo_reels', destino,
                                                               hora=f'{self.ahora + POSPONER_CUPO:%H:%M}'),
                           POSPONER_CUPO, 'pendiente', aprobacion)
            return 'pospuestas'
        if destino.red == 'instagram' and not destino.id_contenedor and self._cupo_lleno(destino):
            self._posponer(destino, 'cupo', self._motivo('cupo', destino, hora=f'{self.ahora + POSPONER_CUPO:%H:%M}'),
                           POSPONER_CUPO, 'pendiente', aprobacion)
            return 'pospuestas'
        anterior = destino.ultimo_intento
        if not self._reservar(destino):
            return 'omitidas'
        try:
            if destino.red in planificador.REDES_VIDEO:
                from seguridad.fallos_permisos import con_origen
                with con_origen('publicar'):
                    return self._publicar_tiktok(destino, pieza)
            if oauth:
                from seguridad.fallos_permisos import con_origen
                with con_origen('publicar'):
                    return self._publicar_li_yt(destino, pieza, anterior)
            if destino.red == 'facebook' and historia:
                return self._publicar_historia_facebook(destino, pieza)
            if destino.red == 'facebook' and planificador.sale_como_reel(pieza, destino.red):
                return self._publicar_reel_facebook(destino, pieza)
            if destino.red == 'facebook':
                return self._publicar_facebook(destino, pieza, anterior)
            return self._publicar_instagram(destino, pieza, anterior)
        except Exception as ex:
            logger.error('Planificador: pieza %s → %s falló (%s); se concilia cuando venza la reserva',
                         pieza.pk, destino.red, type(ex).__name__)
            return 'errores'

    def _huella_distinta(self, destino, pieza, aprobacion):
        from .models import PublicacionProgramada
        self._log(destino, 'huella distinta')
        movida = PublicacionProgramada.objects.filter(
            pk=pieza.pk, estado='programada', huella_aprobada=pieza.huella_aprobada,
            programada_para=pieza.programada_para).update(
            estado='borrador', aprobada_por=None, aprobada_en=None, huella_aprobada='',
            motivo_error=MOTIVOS['huella'], fecha_modificacion=self.ahora)
        if not movida:
            self._final(destino, 'huella', MOTIVOS['huella'], 'pendiente', aprobacion)
        return 'omitidas'

    def _reservar(self, destino):
        """Bloquea la pieza (si sigue aprobada como se leyó) y después pasa el destino de pendiente a publicando."""
        from .models import PublicacionProgramada
        pieza = destino.publicacion
        with transaction.atomic():
            vigente = (PublicacionProgramada.objects.select_for_update()
                       .filter(pk=pieza.pk, status=True, estado__in=('programada', 'publicando'),
                               huella_aprobada=pieza.huella_aprobada, programada_para=pieza.programada_para)
                       .values_list('estado', flat=True).first())
            if vigente is None:
                return False
            tomado = self._destinos(pk=destino.pk, status=True, estado='pendiente',
                                    id_contenedor=destino.id_contenedor).filter(
                Q(proximo_intento__isnull=True) | Q(proximo_intento__lte=self.ahora)).update(
                estado='publicando', bloqueado_hasta=self.momento() + LEASE, bloqueado_por=self.proceso,
                ultimo_intento=self.ahora, fecha_modificacion=self.ahora)
            if not tomado:
                return False
            if vigente != 'publicando':
                PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='publicando', fecha_modificacion=self.ahora)
        destino.estado, destino.ultimo_intento = 'publicando', self.ahora
        return True

    def _cupo_reels_lleno(self, destino):
        """True si la página ya tiene LIMITE_REELS_FB reels publicados por la plataforma en las últimas 24 h (o saliendo
        ahora): Meta permite 30 reels por API cada 24 h por página."""
        desde = self.ahora - VENTANA_REELS_FB
        hechos = self._destinos(status=True, red='facebook', sesion_id=destino.sesion_id,
                                publicacion__tipo__in=planificador.TIPOS_CON_VIDEO).filter(
            Q(estado='publicada', publicada_en__gte=desde) | Q(estado='publicando')).exclude(pk=destino.pk).count()
        return hechos >= LIMITE_REELS_FB

    def _cupo_lleno(self, destino):
        if destino.sesion_id not in self.cupos:
            respuesta = self.servicio('instagram').cupo_publicacion(destino.sesion.session_id) or {}
            usadas, total = respuesta.get('usadas'), respuesta.get('total')
            self.cupos[destino.sesion_id] = bool(respuesta.get('success') and isinstance(usadas, int)
                                                 and isinstance(total, int) and total and usadas >= total)
        return self.cupos[destino.sesion_id]

    def _publicar_facebook(self, destino, pieza, anterior=None):
        """Facebook no tiene contenedor: si el destino ya se intentó alguna vez (reintento automático, "Reintentar" o una
        nueva aprobación), antes de publicar se busca si el intento anterior salió igual (un 5xx a veces crea el post).
        Sin texto no hay cómo reconocerlo, así que un fallo transitorio pasa a revisión."""
        texto = texto_para(pieza, 'facebook', destino)
        carrusel = urls_carrusel(pieza) if pieza.tipo == 'carrusel' else None
        if carrusel is not None and not (planificador.CARRUSEL_MINIMO <= len(carrusel) <= planificador.CARRUSEL_MAXIMO):
            self._final(destino, 'sin_imagen', self._motivo('carrusel_imagenes', destino))
            return 'errores'
        if anterior:
            encontrado = self._buscar_publicado('facebook', destino, pieza, desde=anterior, sin_texto=True)
            if encontrado == DUDOSO:
                self._revisar(destino)
                return 'revisar'
            if encontrado:
                return self._publicada(destino, encontrado[0], encontrado[1] or f'https://www.facebook.com/{encontrado[0]}')
            if encontrado is False:
                return self._fallo(destino, {'success': False, 'status': 503, 'error': 'No se pudo revisar el intento anterior'})
        if carrusel is not None:
            respuesta = self.servicio('facebook').publicar_carrusel(destino.sesion.session_id, texto, carrusel) or {}
            if not respuesta.get('success') and respuesta.get('fase') == 'fotos':
                return self._fallo(destino, respuesta, contenedor=True)
        else:
            respuesta = self.servicio('facebook').publicar_post(
                destino.sesion.session_id, texto, foto_url=url_publica(pieza, 'facebook', destino) or None,
                link=None if pieza.imagen else (pieza.enlace or None)) or {}
        id_post = respuesta.get('post_id')
        if respuesta.get('success') and id_post:
            return self._publicada(destino, id_post, f'https://www.facebook.com/{id_post}')
        clase = clasificar(respuesta)[0]
        if respuesta.get('success') or clase == 'desconocido':
            return self.conciliar_facebook(destino, pieza)
        if clase == 'transitorio' and not normalizado(texto):
            self._revisar(destino)
            return 'revisar'
        return self._fallo(destino, respuesta)

    def _esperar_contenedor(self, destino, creation_id):
        """status_code del contenedor tras hasta CONSULTAS_CONTENEDOR consultas (un reel: CONSULTAS_REEL cada
        PAUSA_REEL_SEG s, porque Instagram descarga y procesa el video); '' si no se pudo consultar. Nunca pasa del plazo
        de la corrida."""
        servicio = self.servicio('instagram')
        reel = planificador.lleva_video(destino.publicacion, destino.red)
        consultas, pausa = (CONSULTAS_REEL, PAUSA_REEL_SEG) if reel else (CONSULTAS_CONTENEDOR, PAUSA_CONTENEDOR_SEG)
        estado = ''
        for vuelta in range(consultas):
            respuesta = servicio.estado_contenedor(destino.sesion.session_id, creation_id) or {}
            if not respuesta.get('success'):
                return ''
            estado = respuesta.get('status_code') or ''
            if estado != 'IN_PROGRESS':
                return estado
            if vuelta < consultas - 1:
                if self.plazo is not None and time.monotonic() + pausa > self.plazo:
                    return estado
                self.pausa(pausa)
        return estado

    def _publicar_instagram(self, destino, pieza, anterior=None):
        """Feed, historia o reel: el mismo flujo de contenedor. La historia crea el contenedor con
        `media_type=STORIES` y sin texto; un reel o un video (`sale_como_reel`), con `media_type=REELS` y su video."""
        servicio, cuenta = self.servicio('instagram'), destino.sesion.session_id
        historia, reel = pieza.tipo == 'historia', planificador.sale_como_reel(pieza, 'instagram')
        video_historia = planificador.historia_en_video(pieza)
        carrusel = urls_carrusel(pieza) if pieza.tipo == 'carrusel' else None
        if carrusel is not None:
            if not planificador.CARRUSEL_MINIMO <= len(carrusel) <= planificador.CARRUSEL_MAXIMO:
                self._final(destino, 'sin_imagen', self._motivo('carrusel_imagenes', destino))
                return 'errores'
        elif reel:
            if not planificador.video_de_reel(pieza):
                self._final(destino, 'sin_imagen', self._motivo('reel_sin_video', destino))
                return 'errores'
        elif not (pieza.imagen or video_historia):
            self._final(destino, 'sin_imagen', self._motivo('historia_sin_imagen' if historia else 'sin_imagen', destino))
            return 'errores'
        creation_id = destino.id_contenedor
        if creation_id:
            estado = self._esperar_contenedor(destino, creation_id)
            if estado == 'PUBLISHED':
                return self.conciliar_instagram(destino, pieza, desde=anterior)
            if estado in ('EXPIRED', 'ERROR'):
                self._destinos(pk=destino.pk).update(id_contenedor='')
                creation_id = ''
            elif estado != 'FINISHED':
                return self._contenedor_no_listo(destino, estado)
        if not creation_id:
            if video_historia:
                respuesta = servicio.crear_contenedor_historia_video(cuenta, url_video(pieza)) or {}
            elif historia:
                respuesta = servicio.crear_contenedor_historia(cuenta, url_publica(pieza, 'instagram', destino)) or {}
            elif reel:
                respuesta = servicio.crear_contenedor_reel(cuenta, url_video(pieza),
                                                           texto_para(pieza, 'instagram', destino),
                                                           share_to_feed=True,
                                                           thumb_offset=planificador.REEL_THUMB_MS) or {}
            elif carrusel is not None:
                respuesta = servicio.crear_contenedor_carrusel(cuenta, carrusel,
                                                               texto_para(pieza, 'instagram', destino)) or {}
            else:
                respuesta = servicio.crear_contenedor(cuenta, url_publica(pieza, 'instagram', destino),
                                                      texto_para(pieza, 'instagram', destino)) or {}
            if not respuesta.get('success') or not respuesta.get('creation_id'):
                return self._fallo(destino, respuesta, contenedor=True)
            creation_id = str(respuesta['creation_id'])[:100]
            self._destinos(pk=destino.pk).update(id_contenedor=creation_id)
            destino.id_contenedor = creation_id
            estado = self._esperar_contenedor(destino, creation_id)
            if estado == 'ERROR':
                self._final(destino, 'contenedor', self._motivo('reel_video' if reel else 'historia_video' if video_historia
                                                                else 'contenedor', destino))
                return 'errores'
            if estado != 'FINISHED':
                return self._contenedor_no_listo(destino, estado)
        respuesta = servicio.publicar_contenedor(cuenta, creation_id) or {}
        id_media = respuesta.get('post_id')
        if respuesta.get('success') and id_media:
            resultado = self._publicada(destino, id_media)
            enlace = servicio.enlace_media(cuenta, id_media)
            if enlace:
                self._destinos(pk=destino.pk, id_externo=str(id_media)[:150]).update(enlace_publicado=enlace)
            return resultado
        if respuesta.get('success') or clasificar(respuesta)[0] == 'desconocido':
            return self.conciliar_instagram(destino, pieza, tras_timeout=True)
        return self._fallo(destino, respuesta)

    def _publicar_historia_facebook(self, destino, pieza):
        """Historia de una página: sube la foto sin publicar, guarda su id en `id_contenedor` y la publica con
        `photo_stories`. Si el destino ya tiene foto (un intento anterior la subió), antes busca la historia hecha con
        ella. Una foto subida y sin publicar nunca sale sola, así que un fallo al subirla se reintenta sin riesgo."""
        if planificador.historia_en_video(pieza):
            return self._publicar_historia_video_facebook(destino, pieza)
        servicio, cuenta = self.servicio('facebook'), destino.sesion.session_id
        if not pieza.imagen:
            self._final(destino, 'sin_imagen', self._motivo('historia_sin_imagen', destino))
            return 'errores'
        foto_id = destino.id_contenedor
        if foto_id:
            encontrada = self._historia_de_foto(destino, foto_id)
            if encontrada:
                return self._publicada(destino, *encontrada)
            if encontrada is False:
                return self._fallo(destino, {'success': False, 'status': 503, 'error': 'No se pudo revisar el intento anterior'})
        if not foto_id:
            respuesta = servicio.subir_foto_historia(cuenta, url_publica(pieza, 'facebook', destino)) or {}
            if not respuesta.get('success') or not respuesta.get('photo_id'):
                return self._fallo(destino, respuesta, contenedor=True)
            foto_id = str(respuesta['photo_id'])[:100]
            self._destinos(pk=destino.pk).update(id_contenedor=foto_id)
            destino.id_contenedor = foto_id
        respuesta = servicio.publicar_historia(cuenta, foto_id) or {}
        id_historia = respuesta.get('post_id')
        if respuesta.get('success') and id_historia:
            resultado = self._publicada(destino, id_historia)
            encontrada = self._historia_de_foto(destino, foto_id)
            if encontrada and encontrada[1]:
                self._destinos(pk=destino.pk, id_externo=str(id_historia)[:150]).update(enlace_publicado=encontrada[1])
            return resultado
        if respuesta.get('success') or clasificar(respuesta)[0] == 'desconocido':
            return self.conciliar_historia_facebook(destino, tras_timeout=True)
        return self._fallo(destino, respuesta)

    def _publicar_historia_video_facebook(self, destino, pieza):
        """Historia en video de una página (Page Stories API) en tres pasos, como el reel: inicia (`video_stories` con
        `upload_phase=start`), Meta descarga el MP4 por su URL (`subir_reel`, el mismo `rupload`) y publica
        (`upload_phase=finish`). El `video_id` va a `id_contenedor` en el acto: si el destino ya lo tiene, antes se busca
        la historia hecha con ese video (`historia_de_foto`, por `media_id`) y solo si no aparece se sube y publica otra
        vez con el mismo `video_id`. Un video iniciado o subido y sin publicar nunca sale solo."""
        servicio, cuenta = self.servicio('facebook'), destino.sesion.session_id
        video_id = destino.id_contenedor
        if video_id:
            encontrada = self._historia_de_foto(destino, video_id)
            if encontrada:
                return self._publicada(destino, *encontrada)
            if encontrada is False:
                return self._fallo(destino, {'success': False, 'status': 503, 'error': 'No se pudo revisar el intento anterior'})
        else:
            respuesta = servicio.iniciar_historia_video(cuenta) or {}
            if not respuesta.get('success') or not respuesta.get('video_id'):
                return self._fallo(destino, respuesta, contenedor=True)
            video_id = str(respuesta['video_id'])[:100]
            self._destinos(pk=destino.pk).update(id_contenedor=video_id)
            destino.id_contenedor = video_id
        respuesta = servicio.subir_reel(cuenta, video_id, url_video(pieza)) or {}
        if not respuesta.get('success'):
            return self._fallo(destino, respuesta, contenedor=True)
        respuesta = servicio.publicar_historia_video(cuenta, video_id) or {}
        id_historia = respuesta.get('post_id')
        if respuesta.get('success') and id_historia:
            resultado = self._publicada(destino, id_historia)
            encontrada = self._historia_de_foto(destino, video_id)
            if encontrada and encontrada[1]:
                self._destinos(pk=destino.pk, id_externo=str(id_historia)[:150]).update(enlace_publicado=encontrada[1])
            return resultado
        if respuesta.get('success') or clasificar(respuesta)[0] == 'desconocido':
            return self.conciliar_historia_facebook(destino, tras_timeout=True)
        return self._fallo(destino, respuesta)

    def _publicar_reel_facebook(self, destino, pieza):
        """Reel de una página en tres pasos (iniciar, subir y publicar). El `video_id` se guarda en `id_contenedor` en el
        acto: si el destino ya lo tiene, primero se lee su estado (publicado, con error o en proceso) y solo se sube o se
        publica lo que falte, con el mismo `video_id`. Un video iniciado o subido y sin publicar nunca sale solo, así que
        un fallo antes de publicar se reintenta sin riesgo."""
        servicio, cuenta = self.servicio('facebook'), destino.sesion.session_id
        if not planificador.video_de_reel(pieza):
            self._final(destino, 'sin_imagen', self._motivo('reel_sin_video', destino))
            return 'errores'
        video_id, subido = destino.id_contenedor, False
        if video_id:
            estado = servicio.estado_reel(cuenta, video_id) or {}
            if not estado.get('success'):
                return self._fallo(destino, {'success': False, 'status': 503, 'error': 'No se pudo revisar el intento anterior'})
            resultado = self._resultado_reel(destino, video_id, estado)
            if resultado:
                return resultado
            subido = estado.get('subida') == 'complete'
        else:
            respuesta = servicio.iniciar_reel(cuenta) or {}
            if not respuesta.get('success') or not respuesta.get('video_id'):
                return self._fallo(destino, respuesta, contenedor=True)
            video_id = str(respuesta['video_id'])[:100]
            self._destinos(pk=destino.pk).update(id_contenedor=video_id)
            destino.id_contenedor = video_id
        if not subido:
            respuesta = servicio.subir_reel(cuenta, video_id, url_video(pieza)) or {}
            if not respuesta.get('success'):
                return self._fallo(destino, respuesta, contenedor=True)
        respuesta = servicio.publicar_reel(cuenta, video_id, texto_para(pieza, 'facebook', destino)) or {}
        if not respuesta.get('success') and clasificar(respuesta)[0] not in ('desconocido', 'transitorio'):
            estado = servicio.estado_reel(cuenta, video_id) or {}
            resultado = self._resultado_reel(destino, video_id, estado) if estado.get('success') else None
            return resultado or self._fallo(destino, respuesta)
        return self.conciliar_reel_facebook(destino, tras_publicar=True)

    def _resultado_reel(self, destino, video_id, estado):
        """'publicadas' o 'errores' si el estado del video ya lo decide; None si sigue sin publicar. Un video vencido o
        con la subida fallida (`expired`, `upload_failed`) no salió: se olvida su `video_id` y el destino vuelve a la cola
        para empezar de nuevo, o queda `fuera_de_hora` si ya pasó la tolerancia."""
        if estado.get('video_status') in VIDEO_VENCIDO and not estado.get('publicado'):
            self._log(destino, f'video {estado.get("video_status")}: se empieza de nuevo')
            if self.momento() > planificador.vence_destino(destino.publicacion, destino):
                self._actualizar(destino, 'publicando', id_contenedor='')
                self._final(destino, 'fuera_de_hora', self._motivo('fuera_de_hora', destino))
                return 'vencidas'
            self._a_cola(destino, id_contenedor='')
            return 'conciliadas'
        if estado.get('publicado') or estado.get('publicacion') == 'complete':
            return self._publicada(destino, video_id, estado.get('enlace') or f'https://www.facebook.com/reel/{video_id}')
        fases = (estado.get('video_status'), estado.get('subida'), estado.get('proceso'), estado.get('publicacion'))
        if 'error' in fases:
            self._final(destino, 'formato', self._motivo('reel_video', destino))
            return 'errores'
        return None

    def conciliar_reel_facebook(self, destino, tras_publicar=False):
        """Estado real de un reel de Facebook. Sin `video_id` no se inició nada y vuelve a la cola. Con él: publicado o
        con error lo decide el estado; en proceso o recién pedido publicar, se espera un lease más (hasta
        MAXIMO_CONCILIAR); si nada empezó, vuelve a la cola y el siguiente intento termina con el mismo `video_id`."""
        video_id = destino.id_contenedor
        if not video_id:
            self._a_cola(destino)
            return 'conciliadas'
        estado = self.servicio('facebook').estado_reel(destino.sesion.session_id, video_id) or {}
        if not estado.get('success'):
            return self._esperar_conciliacion(destino)
        resultado = self._resultado_reel(destino, video_id, estado)
        if resultado:
            return resultado
        if tras_publicar or 'in_progress' in (estado.get('proceso'), estado.get('publicacion')):
            return self._esperar_conciliacion(destino)
        self._a_cola(destino)
        return 'conciliadas'

    def _historia_de_foto(self, destino, foto_id):
        """(id, enlace) de la historia de la página hecha con la foto; None si no aparece; False si no se pudo
        consultar."""
        respuesta = self.servicio('facebook').historia_de_foto(destino.sesion.session_id, foto_id) or {}
        if not respuesta.get('success'):
            return False
        if not respuesta.get('post_id'):
            return None
        return str(respuesta['post_id']), respuesta.get('url') or ''

    def _buscar_historia_instagram(self, destino, desde=None):
        """(id, enlace) de la historia (con imagen o, si la pieza es una historia en video, con video) publicada desde el
        último intento que ninguna pieza tiene anotada;
        None si no hay exactamente una (una historia no lleva texto con qué reconocerla); False si no se pudo
        consultar."""
        respuesta = self.servicio('instagram').listar_historias(destino.sesion.session_id) or {}
        if not respuesta.get('success'):
            return False
        limite = (desde or destino.ultimo_intento or self.ahora) - HOLGURA_CONCILIAR
        medio = 'VIDEO' if planificador.historia_en_video(destino.publicacion) else 'IMAGE'
        nuevas = {}
        for historia in respuesta.get('historias') or []:
            fecha = _fecha_graph(historia.get('timestamp'))
            if (historia.get('id') and fecha is not None and fecha >= limite
                    and str(historia.get('media_type') or 'IMAGE').upper() == medio):
                nuevas[str(historia['id'])] = historia.get('permalink') or ''
        anotadas = set(self._destinos(red='instagram', id_externo__in=list(nuevas)).values_list('id_externo', flat=True))
        libres = [(id_historia, enlace) for id_historia, enlace in nuevas.items() if id_historia not in anotadas]
        return libres[0] if len(libres) == 1 else None

    def _contenedor_no_listo(self, destino, estado):
        if estado == 'IN_PROGRESS':
            espera = POSPONER_CONTENEDOR
            clave = ('reel_en_proceso' if planificador.sale_como_reel(destino.publicacion, destino.red)
                     else 'contenedor_en_proceso')
            self._posponer(destino, 'contenedor_en_proceso',
                           self._motivo(clave, destino, hora=f'{self.ahora + espera:%H:%M}'), espera)
            return 'pospuestas'
        return self._fallo(destino, {'success': False, 'status': 503, 'error': 'No se pudo consultar el contenedor'})

    def _buscar_publicado(self, red, destino, pieza, desde=None, sin_texto=False):
        """(id, enlace) del post con el mismo texto publicado desde el último intento; None si no aparece o la pieza no
        tiene texto con qué reconocerlo; False si no se pudo consultar. Con `sin_texto` (Facebook, antes de volver a
        publicar), una pieza sin texto se busca por hora y tipo (`buscar_sin_texto`) y puede devolver DUDOSO."""
        texto = normalizado(texto_para(pieza, red, destino))
        if not texto:
            return self.buscar_sin_texto(destino, pieza, desde) if sin_texto and red == 'facebook' else None
        respuesta = self.servicio(red).listar_publicaciones(destino.sesion.session_id, limite=10) or {}
        if not respuesta.get('success'):
            return False
        limite = (desde or destino.ultimo_intento or self.ahora) - HOLGURA_CONCILIAR
        for post in respuesta.get('publicaciones') or []:
            fecha = _fecha_graph(post.get('timestamp'))
            if normalizado(post.get('caption')) == texto and fecha is not None and fecha >= limite and post.get('id'):
                return str(post['id']), post.get('permalink') or ''
        return None

    def buscar_sin_texto(self, destino, pieza, desde=None):
        """Un post de Facebook sin texto no se reconoce por el texto: se piden a Graph los posts de la página entre el
        intento anterior menos `HOLGURA_CONCILIAR` y el intento más `VENTANA_INTENTO` (`posts_en_ventana`, timeout de
        `TIMEOUT_REVISION` s) y se toman los que no tienen texto, son del tipo de la pieza (foto, álbum o enlace/solo
        texto, por `attachments{type}`) y no están anotados en otro destino. (id, enlace) si hay exactamente uno y la
        ventana llegó completa (cada `created_time` se vuelve a comprobar aquí: fuera de la ventana se descarta y sin
        fecha es DUDOSO); None si no hay ninguno y llegó completa (no salió); DUDOSO si hay varios, si Graph dice
        que hay más páginas o si el tipo no se puede saber; False si no se pudo consultar."""
        from zoneinfo import ZoneInfo
        from .models import DestinoPublicacion
        base = desde or destino.ultimo_intento
        if base is None:
            return DUDOSO
        zona = ZoneInfo(settings.TIME_ZONE)
        inicio = (base - HOLGURA_CONCILIAR).replace(tzinfo=zona) if timezone.is_naive(base) else base - HOLGURA_CONCILIAR
        fin = inicio + HOLGURA_CONCILIAR + VENTANA_INTENTO
        respuesta = self.servicio('facebook').posts_en_ventana(
            destino.sesion.session_id, inicio.timestamp(), fin.timestamp(), timeout=TIMEOUT_REVISION) or {}
        if not respuesta.get('success'):
            return False
        if respuesta.get('hay_mas'):
            return DUDOSO
        tipos = (TIPOS_FOTO if pieza.imagen and pieza.tipo == 'publicacion' else
                 TIPOS_ALBUM if pieza.tipo == 'carrusel' else TIPOS_SIN_FOTO)
        desde_local = (base if timezone.is_naive(base) else timezone.make_naive(base, zona)) - HOLGURA_CONCILIAR
        hasta_local = desde_local + HOLGURA_CONCILIAR + VENTANA_INTENTO
        posibles = []
        for post in respuesta.get('publicaciones') or []:
            if not post.get('id') or normalizado(post.get('texto')):
                continue
            fecha = _fecha_graph(post.get('fecha'))
            if fecha is None:
                return DUDOSO
            if not desde_local <= fecha <= hasta_local:
                continue
            if post.get('tipo') not in tipos:
                if post.get('tipo') not in TIPOS_CONOCIDOS:
                    return DUDOSO
                continue
            posibles.append(post)
        anotados = set(DestinoPublicacion.objects.filter(red='facebook', id_externo__in=[str(p['id']) for p in posibles])
                       .exclude(pk=destino.pk).values_list('id_externo', flat=True))
        posibles = [p for p in posibles if str(p['id']) not in anotados]
        if not posibles:
            return None
        if len(posibles) > 1:
            return DUDOSO
        return str(posibles[0]['id']), posibles[0].get('enlace') or ''

    def conciliar_instagram(self, destino, pieza, tras_timeout=False, desde=None):
        """Estado real de un destino de Instagram con contenedor. Tras un timeout de media_publish, un contenedor
        FINISHED puede estar publicándose todavía: se espera un lease más antes de devolverlo a la cola."""
        if not destino.id_contenedor:
            self._a_cola(destino)
            return 'conciliadas'
        estado = self._esperar_contenedor(destino, destino.id_contenedor)
        if estado == 'PUBLISHED' and pieza.tipo == 'historia':
            encontrado = self._buscar_historia_instagram(destino, desde=desde)
            if encontrado is False:
                return self._esperar_conciliacion(destino)
            return self._publicada(destino, *(encontrado or ('', '')))
        if estado == 'PUBLISHED':
            encontrado = self._buscar_publicado('instagram', destino, pieza, desde=desde)
            if encontrado:
                return self._publicada(destino, *encontrado)
            if encontrado is False:
                return self._esperar_conciliacion(destino)
            self._revisar(destino)
            return 'revisar'
        if estado == 'FINISHED' and tras_timeout:
            return self._esperar_conciliacion(destino)
        if estado in ('FINISHED', 'IN_PROGRESS'):
            self._a_cola(destino)
            return 'conciliadas'
        if estado == 'EXPIRED':
            self._a_cola(destino, id_contenedor='')
            return 'conciliadas'
        if estado == 'ERROR':
            self._final(destino, 'contenedor', self._motivo('contenedor', destino))
            return 'errores'
        return self._esperar_conciliacion(destino)

    def conciliar_facebook(self, destino, pieza):
        encontrado = self._buscar_publicado('facebook', destino, pieza)
        if encontrado:
            id_post, enlace = encontrado
            return self._publicada(destino, id_post, enlace or f'https://www.facebook.com/{id_post}')
        if encontrado is False:
            return self._esperar_conciliacion(destino)
        self._revisar(destino)
        return 'revisar'

    def conciliar_historia_facebook(self, destino, tras_timeout=False):
        """Estado real de una historia de Facebook. Sin foto subida no se publicó nada y vuelve a la cola. Con foto,
        se busca la historia hecha con ella. Si no aparece tras un timeout de `photo_stories`, puede estar saliendo
        todavía: se espera un lease más; si no aparece al vencer la reserva, vuelve a la cola y el siguiente intento
        la busca otra vez antes de publicar con la misma foto. «No aparece» no es «no salió» (Meta tarda en listarla):
        antes de REPUBLICAR_HISTORIA_FB desde el intento se sigue preguntando (1, 2 y 5 min) y no se vuelve a publicar,
        para no dejar una historia duplicada (decisión del dueño, 15-dic-2026)."""
        if not destino.id_contenedor:
            self._a_cola(destino)
            return 'conciliadas'
        encontrada = self._historia_de_foto(destino, destino.id_contenedor)
        if encontrada:
            return self._publicada(destino, *encontrada)
        if encontrada is False or tras_timeout:
            return self._esperar_conciliacion(destino)
        restante = destino.ultimo_intento + REPUBLICAR_HISTORIA_FB - self.ahora if destino.ultimo_intento else None
        if restante is not None and restante > timedelta(0):
            self._log(destino, 'historia sin aparecer todavía')
            self._actualizar(destino, 'publicando', bloqueado_hasta=self.momento() + min(espera_conciliar(destino, self.ahora),
                                                                                         restante),
                             bloqueado_por=self.proceso)
            return 'pospuestas'
        self._a_cola(destino)
        return 'conciliadas'

    def cliente_tiktok(self, destino):
        """Cliente de TikTok de la cuenta con el token renovado si hace falta (lanza `ErrorRed`)."""
        from .cuentas_oauth import ErrorRed, token_vigente
        config = getattr(destino.sesion, 'config_oauth', None)
        if config is None:
            raise ErrorRed('La cuenta de TikTok no está conectada.', motivo='sin_conexion', reconectar=True)
        token_vigente(config)
        return self.tiktok(config)

    def _publicar_tiktok(self, destino, pieza):
        """Direct Post (https://developers.tiktok.com/doc/content-posting-api-reference-direct-post): con la privacidad y
        las opciones que eligió la persona, sube el video por trozos y guarda el `publish_id` en `id_contenedor` en cuanto
        TikTok acepta la publicación (antes de subir). Si ya hay `publish_id`, TikTok tiene el video: solo se consulta el
        estado, nunca se sube otra vez."""
        from .cuentas_oauth import ErrorRed
        try:
            cliente = self.cliente_tiktok(destino)
        except ErrorRed as error:
            return self._fallo_tiktok(destino, error)
        if destino.id_contenedor:
            return self._estado_tiktok(destino, cliente, destino.id_contenedor)
        opciones = planificador.opciones_tiktok(pieza)
        borrador = planificador.modo_tiktok(pieza) == 'borrador'
        if pieza.tipo != 'video':
            return self._publicar_fotos_tiktok(destino, pieza, cliente, opciones, borrador)
        if not pieza.video_subido:
            self._final(destino, 'sin_imagen', self._motivo('video_sin_archivo', destino))
            return 'errores'
        medidas = planificador.datos_video(pieza)

        def anotar(publish_id):
            self._destinos(pk=destino.pk, estado='publicando').update(id_contenedor=str(publish_id)[:100],
                                                                     fecha_modificacion=self.ahora)
            destino.id_contenedor = str(publish_id)[:100]

        try:
            with pieza.video_subido.open('rb') as archivo:
                if borrador:
                    resultado = cliente.enviar_video_borrador(archivo, pieza.video_subido.size,
                                                              tipo=medidas.get('extension') or 'mp4', al_iniciar=anotar)
                else:
                    resultado = cliente.publicar_video(
                        texto_para(pieza, 'tiktok', destino), archivo, pieza.video_subido.size,
                        opciones.get('privacidad'),
                        opciones={clave: opciones.get(clave) for clave in
                                  ('comentarios', 'duo', 'stitch', 'marca_propia', 'contenido_marca')},
                        tipo=medidas.get('extension') or 'mp4', al_iniciar=anotar)
        except ErrorRed as error:
            if destino.id_contenedor:
                self._destinos(pk=destino.pk).update(id_contenedor='')
                destino.id_contenedor = ''
            return self._fallo_tiktok(destino, error)
        except OSError:
            self._final(destino, 'sin_imagen', self._motivo('video_sin_archivo', destino))
            return 'errores'
        return self._estado_tiktok(destino, cliente, resultado['publish_id'], esperar=True)

    def _publicar_fotos_tiktok(self, destino, pieza, cliente, opciones, borrador):
        """Foto o carrusel de fotos (`/v2/post/publish/content/init/`, `media_type=PHOTO`, `PULL_FROM_URL`): TikTok
        descarga los JPEG de su URL pública (`BASE_URL_PRODUCCION` + `/media/...`, que debe estar en el prefijo verificado
        en URL properties). Directo o, como borrador, a la bandeja de la app (`MEDIA_UPLOAD`)."""
        from .cuentas_oauth import ErrorRed
        urls = (urls_carrusel(pieza) if pieza.tipo == 'carrusel'
                else ([url_publica(pieza, 'tiktok', destino)] if pieza.imagen else []))
        if not urls:
            self._final(destino, 'sin_imagen', self._motivo('tiktok_sin_imagen', destino))
            return 'errores'
        try:
            resultado = cliente.publicar_fotos(urls, texto_para(pieza, 'tiktok', destino), borrador=borrador,
                                               privacidad=opciones.get('privacidad'), opciones=opciones)
        except ErrorRed as error:
            return self._fallo_tiktok(destino, error)
        self._destinos(pk=destino.pk, estado='publicando').update(id_contenedor=resultado['publish_id'][:100],
                                                                 fecha_modificacion=self.ahora)
        destino.id_contenedor = resultado['publish_id'][:100]
        return self._estado_tiktok(destino, cliente, destino.id_contenedor, esperar=True)

    def _enviada(self, destino):
        """El video o las fotos llegaron como borrador a la bandeja de la app de TikTok (SEND_TO_USER_INBOX): la
        persona lo termina y lo publica desde la app. No hay id ni enlace público."""
        listo = self._actualizar(destino, 'publicando', estado='enviada', publicada_en=self.ahora, bloqueado_hasta=None,
                                 bloqueado_por='', proximo_intento=None, error_codigo='', error_detalle='')
        self._log(destino, 'enviada como borrador')
        return 'publicadas' if listo else 'omitidas'

    def _estado_tiktok(self, destino, cliente, publish_id, esperar=False):
        """Consulta `/v2/post/publish/status/fetch/` (con `esperar`, hasta CONSULTAS_TIKTOK veces cada PAUSA_TIKTOK_SEG s,
        sin pasar del plazo de la corrida): PUBLISH_COMPLETE la deja publicada (con el id y el enlace si el video es
        público; si es privado, sin id), FAILED es error con el motivo en español (`internal` se reintenta con una
        subida nueva) y en proceso se revisa en 5 minutos sin gastar intento."""
        from tiktok.api_contenido import FALLOS, FALLOS_REINTENTABLES, GENERICO
        from .cuentas_oauth import ErrorRed
        consultas = CONSULTAS_TIKTOK if esperar else 1
        estado = {}
        for vuelta in range(consultas):
            try:
                estado = cliente.estado_publicacion(publish_id)
            except ErrorRed as error:
                if error.reconectar:
                    return self._fallo_tiktok(destino, error)
                estado = {}
                break
            if estado['estado'] not in EN_PROCESO_TIKTOK:
                break
            if vuelta < consultas - 1:
                if self.plazo is not None and time.monotonic() + PAUSA_TIKTOK_SEG > self.plazo:
                    break
                self.pausa(PAUSA_TIKTOK_SEG)
        valor = estado.get('estado', '')
        if valor == 'SEND_TO_USER_INBOX':
            return self._enviada(destino)
        if valor == 'PUBLISH_COMPLETE':
            id_post = estado.get('id_post') or ''
            usuario = planificador.opciones_tiktok(destino.publicacion).get('usuario') or ''
            enlace = f'https://www.tiktok.com/@{usuario}/video/{id_post}' if id_post and usuario else ''
            return self._publicada(destino, id_post, enlace)
        if valor == 'FAILED':
            self._destinos(pk=destino.pk).update(id_contenedor='')
            destino.id_contenedor = ''
            motivo = estado.get('motivo') or ''
            texto = FALLOS.get(motivo, GENERICO)
            if motivo in FALLOS_REINTENTABLES:
                return self._fallo_tiktok(destino, ErrorRed(texto, motivo=motivo), reintentable=True)
            self._log(destino, f'TikTok falló ({motivo or "sin motivo"})')
            self._final(destino, 'formato' if motivo.endswith('_check_failed') else 'permanente', texto)
            return 'errores'
        if self.ahora - destino.publicacion.programada_para > MAXIMO_CONCILIAR:
            self._revisar(destino)
            return 'revisar'
        self._posponer(destino, 'contenedor_en_proceso',
                       self._motivo('tiktok_en_proceso', destino, hora=f'{self.ahora + POSPONER_TIKTOK:%H:%M}'),
                       POSPONER_TIKTOK)
        return 'pospuestas'

    def _fallo_tiktok(self, destino, error, reintentable=False):
        """Fallo de TikTok (`ErrorRed`, con el texto propio de `tiktok/api_contenido.py`): acceso vencido espera la
        reconexión sin gastar intento; red, tiempo, límite de tasa, subida cortada o 5xx se reintentan (+5 y +15 min,
        3 intentos); el resto es error con el motivo en español."""
        if error.reconectar:
            self._posponer(destino, 'token_vencido', f"{self._motivo('token_vencido', destino)} {error.mensaje}".strip(),
                           POSPONER_CUENTA)
            return 'pospuestas'
        if reintentable or error.motivo in REINTENTABLES_TIKTOK or (error.estado or 0) >= 500:
            intentos = destino.intentos + 1
            if intentos >= destino.max_intentos:
                self._final(destino, 'agotado', f"{self._motivo('agotado_tiktok', destino)} {error.mensaje}".strip())
                self._actualizar(destino, 'error', intentos=intentos)
                return 'errores'
            espera = ESPERAS_REINTENTO[min(intentos, len(ESPERAS_REINTENTO)) - 1]
            self._log(destino, f'reintento {intentos} ({error.motivo or "tiktok"})')
            self._actualizar(destino, 'publicando', estado='pendiente', intentos=intentos, proximo_intento=self.ahora + espera,
                             error_codigo='transitorio', bloqueado_hasta=None, bloqueado_por='', id_contenedor='',
                             error_detalle=self._motivo('transitorio_tiktok', destino, intento=intentos + 1,
                                                        hora=f'{self.ahora + espera:%H:%M}'))
            return 'reintentos'
        self._log(destino, f'TikTok rechazó ({error.motivo or "error"})')
        self._final(destino, 'permanente', error.mensaje)
        return 'errores'

    def conciliar_tiktok(self, destino):
        """Un destino de TikTok que quedó publicando (el proceso murió): sin `publish_id`, TikTok no recibió ningún video
        y vuelve a la cola; con él, se consulta el estado una vez (en proceso, se revisa en 5 minutos; 6 horas después
        de la hora de la pieza sin terminar, pasa a revisar). Sin acceso a la cuenta, se espera otro lease."""
        from .cuentas_oauth import ErrorRed
        if not destino.id_contenedor:
            self._a_cola(destino)
            return 'conciliadas'
        try:
            cliente = self.cliente_tiktok(destino)
        except ErrorRed:
            return self._esperar_conciliacion(destino)
        return self._estado_tiktok(destino, cliente, destino.id_contenedor)

    def _publicar_li_yt(self, destino, pieza, anterior=None):
        """LinkedIn (`ServicioLinkedIn.publicar`: texto, con imagen o con video, como la página) y YouTube
        (`ServicioYouTube.subir` con las opciones de la pieza; `subir` reserva la cuota de la plataforma y del canal).
        Si el destino ya se intentó, antes se busca si el intento anterior salió (`buscar_li_yt`): uno solo, queda
        publicado; varios o sin poder consultar, pasa a revisar. El id que devuelve la red se guarda en el acto. Una
        subida sin confirmar o cortada por tiempo pasa a revisar (nunca se repite a ciegas); acceso vencido espera la
        reconexión; un 5xx antes de subir se reintenta; la cuota de YouTube pospone sin gastar intento."""
        from youtube import cuota
        from .cuentas_oauth import ErrorRed, token_vigente
        if anterior:
            encontrado = self.buscar_li_yt(destino, pieza, anterior)
            if encontrado == DUDOSO:
                self._revisar(destino)
                return 'revisar'
            if encontrado:
                return self._publicada(destino, *encontrado)
        config = getattr(destino.sesion, 'config_oauth', None)
        youtube = destino.red == 'youtube'
        dueno = destino.sesion.usuario_id
        reservado = False
        if pieza.tipo == 'video' and not pieza.video_subido:
            self._final(destino, 'sin_imagen', self._motivo('video_sin_archivo', destino))
            return 'errores'
        try:
            token_vigente(config)
            if youtube:
                cuota.reservar_dueno('videos.insert', dueno)
                reservado = True
                from youtube.servicio import ServicioYouTube
                metadatos = {**planificador.opciones_youtube(pieza),
                             'descripcion': texto_para(pieza, 'youtube', destino)}
                with pieza.video_subido.open('rb') as archivo:
                    video = ServicioYouTube(config).subir(archivo, metadatos)
                ide = video.get('id') or ''
                return self._publicada(destino, ide, f'https://www.youtube.com/watch?v={ide}' if ide else '')
            from linkedin.servicio import ServicioLinkedIn
            texto = texto_para(pieza, 'linkedin', destino)
            if pieza.tipo == 'video':
                with pieza.video_subido.open('rb') as archivo:
                    urn = ServicioLinkedIn(config).publicar(texto, archivo, 'video')
            elif pieza.imagen:
                propia = planificador.imagen_de_destino(pieza, destino, 'linkedin')
                with (pieza.imagen.storage.open(propia, 'rb') if propia else pieza.imagen.open('rb')) as archivo:
                    urn = ServicioLinkedIn(config).publicar(texto, archivo, 'imagen')
            else:
                urn = ServicioLinkedIn(config).publicar(texto)
            return self._publicada(destino, urn, f'https://www.linkedin.com/feed/update/{urn}/' if urn else '')
        except cuota.CuotaAgotada as agotada:
            if reservado:
                cuota.devolver_dueno('videos.insert', dueno)
            espera = POSPONER_CUPO
            self._posponer(destino, 'cupo', self._motivo('cupo_youtube', destino, detalle=agotada.mensaje,
                                                          hora=f'{self.ahora + espera:%H:%M}'), espera)
            return 'pospuestas'
        except ErrorRed as error:
            empezada = getattr(error, 'subida_empezada', None)
            if reservado and empezada is False:
                cuota.devolver_dueno('videos.insert', dueno)
                self._destinos(pk=destino.pk).update(ultimo_intento=anterior)
            if youtube and empezada and not error.reconectar:
                error.motivo = 'sin_confirmar'
            return self._fallo_li_yt(destino, error)

    def _fallo_li_yt(self, destino, error):
        """Fallo de LinkedIn o YouTube con el texto seguro de su servicio (`ErrorRed`, nunca con tokens)."""
        if error.reconectar or error.estado == 401:
            self._posponer(destino, 'token_vencido', f"{self._motivo('token_vencido', destino)} {error.mensaje}".strip(),
                           POSPONER_CUENTA)
            return 'pospuestas'
        if error.motivo in ('sin_confirmar', 'tiempo'):
            self._log(destino, f'sin confirmar ({error.motivo})')
            self._actualizar(destino, 'publicando', estado='revisar', error_codigo='revisar', bloqueado_hasta=None,
                             bloqueado_por='', error_detalle=limpio(f"{self._motivo('revisar_li_yt', destino)} "
                                                                    f"{error.mensaje}", destino.sesion))
            return 'revisar'
        if error.motivo == 'red' or (error.estado or 0) >= 500 or error.estado == 429:
            return self._fallo(destino, {'success': False, 'status': error.estado or 503,
                                         'error': {'message': error.mensaje}}, contenedor=True)
        clave = 'permiso' if error.estado == 403 else 'formato' if error.estado in (400, 422) else 'permanente'
        self._log(destino, f'{destino.red} rechazó ({clave})')
        self._final(destino, clave, limpio(error.mensaje, destino.sesion))
        return 'errores'

    def buscar_li_yt(self, destino, pieza, desde=None):
        """¿Salió el intento anterior? YouTube: los 10 últimos videos del canal con el mismo título; LinkedIn: las
        últimas publicaciones de la página con el mismo texto; en los dos casos con fecha entre el intento − 10 min y
        el intento + `VENTANA_INTENTO`. (id, enlace) si hay exactamente uno; None si no hay ninguno y la lista cubre la
        ventana. DUDOSO si hay varios con el mismo título o texto, si en la ventana hay otra publicación que no coincide,
        si la coincidencia ya está anotada en otro destino, si falta una fecha, si la lista no llega al inicio de la
        ventana, si en YouTube la subida es de hace menos de `ESPERA_LISTA_YOUTUBE` (un video nuevo tarda en aparecer),
        si no se pudo consultar o si el dueño ya usó sus lecturas de YouTube del día. En LinkedIn se compara el texto
        tal cual y como lo publica el servicio (escapado y con `_`/`~` de las URL codificados)."""
        from .cuentas_oauth import ErrorRed, token_vigente
        from .models import DestinoPublicacion
        base = desde or destino.ultimo_intento
        config = getattr(destino.sesion, 'config_oauth', None)
        if base is None or config is None:
            return DUDOSO
        if destino.red == 'youtube':
            buscados = {normalizado(planificador.opciones_youtube(pieza).get('titulo'))}
        else:
            from linkedin.servicio import comentario_final, url_en_texto
            texto = texto_para(pieza, 'linkedin', destino)
            buscados = _variantes(texto) | _variantes(comentario_final(texto)) | _variantes(url_en_texto(texto))
        buscados.discard('')
        try:
            token_vigente(config)
            if destino.red == 'youtube':
                from youtube import cuota
                from youtube.servicio import ServicioYouTube
                try:
                    cuota.reservar_dueno('lectura', destino.sesion.usuario_id)
                except cuota.CuotaAgotada:
                    return DUDOSO
                respuesta = ServicioYouTube(config).listar_publicaciones(limite=LIMITE_BUSQUEDA)
            else:
                from linkedin.servicio import ServicioLinkedIn
                respuesta = ServicioLinkedIn(config).listar_publicaciones(limite=LIMITE_BUSQUEDA)
        except Exception as ex:
            logger.warning('Planificador: no se pudo revisar %s del destino %s (%s)', destino.red, destino.pk,
                           type(ex).__name__)
            return DUDOSO
        if not (respuesta or {}).get('success'):
            return DUDOSO
        publicaciones = respuesta.get('publicaciones') or []
        inicio, fin = base - HOLGURA_CONCILIAR, base + VENTANA_INTENTO
        fechas = [_fecha_graph(post.get('timestamp')) for post in publicaciones]
        if any(fecha is None for fecha in fechas):
            return DUDOSO
        if len(publicaciones) >= LIMITE_BUSQUEDA and min(fechas) > inicio:
            return DUDOSO
        en_ventana = [post for post, fecha in zip(publicaciones, fechas) if post.get('id') and inicio <= fecha <= fin]
        posibles = [post for post in en_ventana if _variantes(post.get('caption')) & buscados]
        if len(posibles) > 1 or (en_ventana and not posibles):
            return DUDOSO
        if not posibles and destino.red == 'youtube' and self.momento() - base < ESPERA_LISTA_YOUTUBE:
            return DUDOSO
        anotados = set(DestinoPublicacion.objects.filter(red=destino.red, id_externo__in=[str(p['id']) for p in posibles])
                       .exclude(pk=destino.pk).values_list('id_externo', flat=True))
        if anotados:
            return DUDOSO
        if not posibles:
            return None if buscados else DUDOSO
        return str(posibles[0]['id']), posibles[0].get('permalink') or ''

    def conciliar(self, destino):
        if destino.red in planificador.REDES_VIDEO:
            return self.conciliar_tiktok(destino)
        if destino.red in planificador.REDES_LI_YT:
            encontrado = self.buscar_li_yt(destino, destino.publicacion, destino.ultimo_intento)
            if encontrado and encontrado != DUDOSO:
                return self._publicada(destino, *encontrado)
            if encontrado is None and destino.ultimo_intento and self.ahora - destino.ultimo_intento > VENTANA_INTENTO:
                self._a_cola(destino)
                return 'conciliadas'
            self._revisar(destino)
            return 'revisar'
        if destino.red == 'instagram':
            return self.conciliar_instagram(destino, destino.publicacion)
        if destino.publicacion.tipo == 'historia':
            return self.conciliar_historia_facebook(destino)
        if planificador.sale_como_reel(destino.publicacion, destino.red):
            return self.conciliar_reel_facebook(destino)
        return self.conciliar_facebook(destino, destino.publicacion)


def _variantes(texto):
    """El texto que devuelve la red, normalizado tal cual, sin las barras de escape del formato de LinkedIn y con las
    URL decodificadas (`%5F` y `%7E`), para compararlo con lo que se publicó."""
    crudo = str(texto or '')
    sin_escape = re.sub(r'\\(.)', r'\1', crudo)
    return {normalizado(v) for v in (crudo, sin_escape, sin_escape.replace('%5F', '_').replace('%7E', '~'))} - {''}


def recalcular(pieza_id, ahora, desde=('programada', 'publicando')):
    """Deja el estado y el motivo de la pieza según sus destinos (`estado_de`) si sigue en uno de los estados `desde`.
    Bloquea la pieza ANTES de leer los destinos (el mismo orden que las acciones de la pantalla): así una acción que
    acaba de poner un destino en la cola no queda tapada por un estado calculado con destinos viejos."""
    from .models import DestinoPublicacion, PublicacionProgramada
    with transaction.atomic():
        if not PublicacionProgramada.objects.select_for_update().filter(pk=pieza_id, status=True,
                                                                        estado__in=desde).exists():
            return None
        destinos = list(DestinoPublicacion.objects.filter(publicacion_id=pieza_id, status=True).select_related('sesion'))
        if not destinos:
            return None
        nuevo, motivo = estado_de(destinos)
        PublicacionProgramada.objects.filter(pk=pieza_id).update(estado=nuevo, motivo_error=motivo,
                                                                 fecha_modificacion=ahora)
    return nuevo


def atascadas(ahora):
    """Piezas recientes (programadas en los últimos `DIAS_RESCATE` días) que quedaron en error o publicadas con algún
    destino pendiente: un estado derivado que no se rehízo. `candidatos` no las toma."""
    from .models import DestinoPublicacion
    return DestinoPublicacion.objects.filter(status=True, estado='pendiente', publicacion__status=True,
                                             publicacion__estado__in=('error', 'publicada'),
                                             publicacion__programada_para__gte=ahora - timedelta(days=DIAS_RESCATE))


def rescatar_atascadas(ahora, limite=LIMITE_POR_CORRIDA):
    """Red de seguridad para `atascadas`: se vuelve a derivar su estado con sus destinos y la corrida la toma. Nunca
    publica tarde: la tarea solo publica dentro de la tolerancia de cada destino (`vence_destino`); si ya pasó, el
    destino queda en error «No salió a tiempo» y decide una persona. Devuelve cuántas rescató."""
    ids = list(atascadas(ahora)
               .values_list('publicacion_id', flat=True).distinct()[:limite])
    rescatadas = 0
    for pieza_id in ids:
        if recalcular(pieza_id, ahora, desde=('error', 'publicada')) in ('programada', 'publicando'):
            logger.warning('Planificador: la pieza %s tenía un destino pendiente con el estado sin rehacer', pieza_id)
            rescatadas += 1
    return rescatadas


def comprobar_sin_texto(destino, servicios=None):
    """Al pedir «Reintentar ahora» de un destino de Facebook por revisar y sin texto: ¿ya salió? ('salio', id,
    enlace), ('no',) o ('dudoso',) si hay varios posibles o no se pudo consultar. Nunca lanza."""
    try:
        publicador = Publicador(timezone.now(), servicios)
        buscar = publicador.buscar_li_yt if destino.red in planificador.REDES_LI_YT else publicador.buscar_sin_texto
        resultado = buscar(destino, destino.publicacion, destino.ultimo_intento)
    except Exception as ex:
        logger.warning('Planificador: no se pudo revisar la página del destino %s (%s)', destino.pk, type(ex).__name__)
        return ('dudoso',)
    if resultado is None:
        return ('no',)
    if resultado in (False, DUDOSO):
        return ('dudoso',)
    return ('salio',) + tuple(resultado)


def estado_de(destinos):
    """(estado, motivo) de una pieza según sus destinos vivos: todos publicados → publicada; ninguno pendiente y alguno
    con error → error (con el motivo por red); alguno en curso, publicado o esperando un reintento → publicando; si no,
    programada (también si se pospuso sin gastar intento: cuenta caída o cupo). Lo usan la tarea y las acciones por
    red de la pantalla."""
    estados = {'publicada' if d.estado == 'enviada' else d.estado for d in destinos}
    fallidos = [d for d in destinos if d.estado in ('error', 'revisar')]
    if estados == {'publicada'}:
        nuevo = 'publicada'
    elif estados <= {'publicada', 'error', 'revisar'}:
        nuevo = 'error'
    elif estados & {'publicando', 'publicada'} or fallidos or any(d.intentos for d in destinos):
        nuevo = 'publicando'
    else:
        nuevo = 'programada'
    partes = [resumen_de(d) for d in fallidos]
    salieron = sorted({NOMBRE_RED.get(d.red, d.red) for d in destinos if d.estado in ('publicada', 'enviada')})
    if partes and salieron:
        partes.append(f'En {" y ".join(salieron)} sí salió.')
    return nuevo, '\n'.join(partes)[:500]


CANDADO_TAREA = '/run/lock/fastchat-publicar-programadas.lock'
LOG_TAREA = '/var/log/fastchat_crons.log'


def lanzar_publicacion():
    """«Publicar ahora»: corre la tarea de publicar en este momento, aparte del servidor web y con el mismo candado que
    el cron (si ya está corriendo, no lanza otra: la que corre o la del minuto siguiente la toma). No espera a que
    termine. Devuelve True si la lanzó."""
    import subprocess
    import sys
    import threading
    script = os.path.join(settings.BASE_DIR, 'cron_jobs', 'publicar_programadas.py')
    try:
        salida = open(LOG_TAREA, 'ab')
    except OSError:
        salida = subprocess.DEVNULL
    try:
        proceso = subprocess.Popen(['/usr/bin/flock', '-n', CANDADO_TAREA, sys.executable, script],
                                   stdin=subprocess.DEVNULL, stdout=salida, stderr=subprocess.STDOUT,
                                   close_fds=True, start_new_session=True)
    except OSError as ex:
        logger.warning('Planificador: no se pudo lanzar la publicación inmediata (%s)', type(ex).__name__)
        return False
    finally:
        if salida is not subprocess.DEVNULL:
            salida.close()
    threading.Thread(target=proceso.wait, daemon=True).start()
    return True


def publicar_pendientes(ahora=None, limite=LIMITE_POR_CORRIDA, servicios=None, pausa=time.sleep,
                        segundos=SEGUNDOS_POR_CORRIDA):
    """Una corrida de la tarea. Devuelve un resumen con lo hecho; un fallo de un destino no corta a los demás."""
    ahora = ahora or timezone.now()
    plazo = time.monotonic() + segundos
    publicador = Publicador(ahora, servicios, pausa, plazo)
    resumen = {'publicadas': 0, 'reintentos': 0, 'pospuestas': 0, 'vencidas': 0, 'errores': 0, 'revisar': 0,
               'conciliadas': 0, 'omitidas': 0, 'pendientes': 0}
    tocadas = set()
    try:
        rescatar_atascadas(ahora, limite)
    except Exception as ex:
        logger.error('Planificador: no se pudieron revisar las piezas atascadas (%s)', type(ex).__name__)
    lista_colgados = colgados(ahora, limite)
    for posicion, destino in enumerate(lista_colgados):
        if time.monotonic() > plazo:
            resumen['pendientes'] += len(lista_colgados) - posicion
            break
        try:
            resumen[publicador.conciliar(destino) or 'omitidas'] += 1
        except Exception as ex:
            logger.error('Planificador: no se pudo conciliar el destino %s (%s)', destino.pk, type(ex).__name__)
            resumen['errores'] += 1
        tocadas.add(destino.publicacion_id)
    lista = candidatos(ahora, limite)
    for posicion, destino in enumerate(lista):
        if time.monotonic() > plazo:
            resumen['pendientes'] += len(lista) - posicion
            break
        try:
            resumen[publicador.procesar(destino) or 'omitidas'] += 1
        except Exception as ex:
            logger.error('Planificador: falló el destino %s (%s)', destino.pk, type(ex).__name__)
            resumen['errores'] += 1
        tocadas.add(destino.publicacion_id)
    for pieza_id in tocadas:
        try:
            recalcular(pieza_id, ahora)
        except Exception as ex:
            logger.error('Planificador: no se pudo recalcular la pieza %s (%s)', pieza_id, type(ex).__name__)
    try:
        from . import pauta_publicacion
        resumen['anuncios'] = pauta_publicacion.crear_pendientes(ahora)
    except Exception as ex:
        logger.error('Planificador: no se pudieron crear los anuncios en pausa (%s)', type(ex).__name__)
    return resumen


def limpiar_medios(ahora=None, dias=DIAS_MEDIOS, lote=LOTE_MEDIOS):
    """Borra la imagen de las piezas publicadas hace más de `dias` (la última red que salió), de las que quedaron con
    error y cuya hora pasó hace más de `dias`, y de las descartadas (por si no se borró al descartar). La pieza queda
    sin imagen. Devuelve cuántas imágenes borró. Un archivo que ya no existe no es un error."""
    from .models import PublicacionProgramada
    ahora = ahora or timezone.now()
    limite = ahora - timedelta(days=dias)
    piezas = (PublicacionProgramada.objects.exclude(imagen='')
              .annotate(ultima=Max('destinos__publicada_en', filter=Q(destinos__status=True)))
              .filter(Q(status=True, estado='publicada', ultima__lte=limite)
                      | Q(status=True, estado='error', programada_para__lte=limite) | Q(status=False))
              .order_by('pk')[:lote])
    borradas = 0
    for pieza in piezas:
        nombre = pieza.imagen.name
        try:
            for propia in planificador.imagenes_propias(pieza):
                pieza.imagen.storage.delete(propia)
            pieza.imagen.storage.delete(nombre)
        except Exception as ex:
            logger.warning('Planificador: no se pudo borrar la imagen de la pieza %s (%s)', pieza.pk, type(ex).__name__)
            continue
        PublicacionProgramada.objects.filter(pk=pieza.pk, imagen=nombre).update(imagen='', fecha_modificacion=ahora)
        borradas += 1
    return borradas + _limpiar_medios_carrusel(ahora, limite, lote)


def _limpiar_medios_carrusel(ahora, limite, lote):
    """Lo mismo para las imágenes de los carruseles (y las quitadas o de piezas descartadas que aún tengan archivo)."""
    from .models import MedioPublicacion
    medios = (MedioPublicacion.objects.exclude(imagen='')
              .annotate(ultima=Max('publicacion__destinos__publicada_en', filter=Q(publicacion__destinos__status=True)))
              .filter(Q(publicacion__status=True, publicacion__estado='publicada', ultima__lte=limite)
                      | Q(publicacion__status=True, publicacion__estado='error', publicacion__programada_para__lte=limite)
                      | Q(publicacion__status=False) | Q(status=False))
              .order_by('pk')[:lote])
    borradas = 0
    for medio in medios:
        nombre = medio.imagen.name
        try:
            medio.imagen.storage.delete(nombre)
        except Exception as ex:
            logger.warning('Planificador: no se pudo borrar una imagen del carrusel de la pieza %s (%s)',
                           medio.publicacion_id, type(ex).__name__)
            continue
        MedioPublicacion.objects.filter(pk=medio.pk, imagen=nombre).update(imagen='', fecha_modificacion=ahora)
        borradas += 1
    return borradas
