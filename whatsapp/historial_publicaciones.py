"""Importación del historial de publicaciones de una cuenta conectada (Instagram, Facebook, TikTok, YouTube, LinkedIn).

Diseño y decisiones: .ai/docs/historial_publicaciones.md. Resumen:

- `encolar` crea un `ImportacionHistorial` (una sola activa por cuenta). Lo llaman el gancho de "cuenta conectada"
  (`cuenta_conectada`, desde `cuentas_oauth.guardar_cuenta` y `facebook/login_meta.guardar_cuenta`) y el botón
  "Traer historial" (`view_historial_publicaciones`), que pide fecha desde y hasta (`validar_fechas`, como mucho 2 años):
  las páginas no guardan lo que queda fuera y Graph (`since`/`until`) y TikTok (cursor) ya piden desde `hasta`.
- `procesar_pendientes` (cron `cron_jobs/importar_historial.py`, cada minuto) toma unas pocas importaciones vencidas y
  procesa una tanda de cada una (`PAGINAS_POR_TANDA` páginas, sin hilos, una página en memoria a la vez), con un candado
  por cuenta en `estado_compartido`. Cada página se guarda con `update_or_create` por cuenta, red e id
  (`PublicacionImportada`) y deja el cursor en la base: si el proceso muere, la próxima tanda sigue desde ahí.
- Después de las publicaciones, la fase `series` trae las cifras diarias de la cuenta que la red da hacia atrás
  (`SerieCuentaDia`): Instagram (alcance, 90 días), Facebook (vistas, alcance, interacciones y seguidores nuevos de la
  página, 2 años) y LinkedIn (impresiones, alcance, clics, reacciones, comentarios, compartidos y seguidores nuevos,
  12 meses). TikTok y YouTube no tienen serie con los permisos actuales.
- Cupos: un límite de Meta, un 429 de LinkedIn o `rate_limit_exceeded` de TikTok dejan la importación `pausa_cupo` con
  la hora de reanudación; YouTube no pasa de `PROPORCION_YOUTUBE` de la cuota diaria compartida (el resto queda para el
  uso normal) y se reanuda a la medianoche del Pacífico. Token vencido o permiso faltante: `error` con un texto claro.
- El avance en vivo va a `estado_compartido` (`historial:avance:<id>`) y también queda en la base (respaldo).
- `refrescar_importadas` (colector nocturno, `--importadas`) actualiza por tandas las cifras y la miniatura de lo
  importado con más de 90 días, una vez por semana cada publicación. Las de los últimos 90 días las actualiza el
  colector de cada noche (`guardar_desde_colector`).
- `consultar_importadas` es la consulta paginada que podrá usar la pantalla Publicaciones.

Las cifras de cada publicación son los totales del momento de la lectura: no se inventa evolución pasada.
"""
import json
import logging
import time
from datetime import date, datetime, time as hora_del_dia, timedelta, timezone as zona
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import estado_compartido

logger = logging.getLogger(__name__)

REDES = {'instagram': 'instagram', 'messenger': 'facebook', 'tiktok': 'tiktok', 'youtube': 'youtube',
         'linkedin': 'linkedin'}
REDES_OAUTH = ('tiktok', 'youtube', 'linkedin')
NOMBRE_RED = {'instagram': 'Instagram', 'facebook': 'Facebook', 'tiktok': 'TikTok', 'youtube': 'YouTube',
              'linkedin': 'LinkedIn'}
RANGOS = {'90d': 90, '1a': 365, 'todo': None}
RANGO_POR_DEFECTO = '1a'
RANGO_FECHAS = 'fechas'
ANIOS_MAXIMOS_RANGO = 2
FECHA_MINIMA = date(2004, 1, 1)
ATAJOS = (('30d', 'Últimos 30 días', 30), ('90d', 'Últimos 90 días', 90), ('1a', 'Último año', 365))
ATAJO_POR_DEFECTO = '90d'
ACTIVOS = ('en_cola', 'corriendo', 'pausa_cupo')
METRICAS = ('me_gusta', 'comentarios', 'compartidos', 'guardados', 'vistas', 'alcance')
METRICAS_SERIE = ('vistas', 'alcance', 'interacciones', 'seguidores_nuevos', 'impresiones', 'clics', 'me_gusta',
                  'comentarios', 'compartidos')

TAMANO_PAGINA = {'instagram': 50, 'facebook': 50, 'tiktok': 20, 'youtube': 50, 'linkedin': 50}
PAGINAS_POR_TANDA = {'instagram': 2, 'facebook': 2, 'tiktok': 3, 'youtube': 2, 'linkedin': 2}
TRABAJOS_POR_CORRIDA = 3
SEGUNDOS_POR_CORRIDA = 40
PAUSA_LIMITE = timedelta(hours=1)
ESPERA_REINTENTO = timedelta(minutes=5)
MAXIMO_REINTENTOS = 5
PROPORCION_YOUTUBE = 0.5
DIAS_SIN_REPETIR_AUTOMATICA = 7
TTL_AVANCE = 6 * 3600
TTL_CANDADO = 5 * 60
DIAS_RECIENTES = 90
DIAS_REFRESCO = 7
TOPE_REFRESCO_POR_CUENTA = 300

SERIES = {
    'instagram': {'atras': 89, 'tramo': 30, 'cuanto': 'los últimos 90 días'},
    'facebook': {'atras': 730, 'tramo': 90, 'cuanto': 'los últimos 2 años'},
    'linkedin': {'atras': 364, 'tramo': 90, 'cuanto': 'los últimos 12 meses'},
}
METRICAS_IG_PUBLICACION = (('views', 'vistas'), ('reach', 'alcance'), ('saved', 'guardados'), ('shares', 'compartidos'))
METRICAS_FB_PUBLICACION = (('post_media_view', 'vistas'), ('post_total_media_view_unique', 'alcance'))
METRICAS_FB_PAGINA = (('page_media_view', 'vistas'), ('page_total_media_view_unique', 'alcance'),
                      ('page_post_engagements', 'interacciones'), ('page_daily_follows_unique', 'seguidores_nuevos'))
CAMPOS_IG = ('id,caption,media_type,media_product_type,media_url,thumbnail_url,permalink,timestamp,comments_count,'
             'like_count')
CAMPOS_FB = ('id,message,full_picture,permalink_url,created_time,shares,comments.filter(stream).summary(true).limit(0),'
             'reactions.summary(true).limit(0)')
CODIGOS_SIN_PERMISO = (10, 200)
CODIGO_TOKEN = 190
CODIGO_PARAMETRO = 100

MOTIVO_SIN_CONEXION = 'La cuenta no está conectada: vuelve a conectarla para traer su historial.'
MOTIVO_VENCIDA = 'La conexión con la red venció: vuelve a conectar la cuenta y pulsa "Traer historial".'
MOTIVO_PERMISO = {
    'instagram': 'Falta un permiso de Instagram para leer las publicaciones: vuelve a conectar la cuenta aceptando '
                 'todos los permisos.',
    'facebook': 'Falta un permiso de Facebook para leer las publicaciones de la página: vuelve a conectarla aceptando '
                'todos los permisos.',
    'tiktok': 'Falta el permiso de TikTok para leer los videos (video.list): vuelve a conectar la cuenta.',
    'youtube': 'YouTube no permitió leer los videos del canal: vuelve a conectarlo.',
    'linkedin': 'LinkedIn no permitió leer las publicaciones: revisa que sigas siendo administrador de la página y '
                'vuelve a conectarla.',
}
MOTIVO_LIMITE = {
    'instagram': 'Meta pidió bajar el ritmo de consultas.',
    'facebook': 'Meta pidió bajar el ritmo de consultas.',
    'tiktok': 'TikTok pidió esperar.',
    'youtube': 'Se usó la parte de la cuota diaria de YouTube reservada para traer historial.',
    'linkedin': 'LinkedIn limitó las consultas por ahora.',
}
MOTIVO_TEMPORAL = 'La red no respondió.'
MOTIVO_REINTENTOS = 'La red no respondió varias veces seguidas: vuelve a pulsar "Traer historial" más tarde.'
MOTIVO_SIN_SERIE = {
    'tiktok': 'TikTok no entrega cifras diarias de la cuenta hacia atrás.',
    'youtube': 'Las cifras diarias del canal necesitan el permiso de YouTube Analytics, que todavía no se pide.',
}
MOTIVO_EN_CURSO = 'Ya hay una importación del historial en curso para esta cuenta.'


class Pausa(Exception):
    """La red pidió esperar o se llegó al cupo: la importación se reanuda en `hasta`."""

    def __init__(self, motivo, hasta):
        super().__init__(motivo)
        self.motivo, self.hasta = motivo, hasta


class Detener(Exception):
    """No se puede seguir sin que la persona haga algo (token vencido, permiso faltante, cuenta desconectada)."""

    def __init__(self, motivo):
        super().__init__(motivo)
        self.motivo = motivo


class FalloTemporal(Exception):
    """La red no respondió o respondió algo inesperado: se reintenta más tarde."""


def ahora():
    return timezone.now()


def _local(valor):
    """Fecha con zona a la convención del proyecto (naive local si USE_TZ=False)."""
    if valor is None or settings.USE_TZ or timezone.is_naive(valor):
        return valor
    return timezone.make_naive(valor, timezone.get_current_timezone())


def _hora(valor):
    return _local(valor).strftime('%H:%M') if valor else ''


def _entero(valor):
    if isinstance(valor, bool) or valor is None or valor == '':
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _fecha_graph(texto):
    """'2026-11-30T15:00:00+0000' (Graph, LinkedIn y YouTube normalizados) a la convención del proyecto."""
    try:
        return _local(datetime.strptime((texto or '').strip(), '%Y-%m-%dT%H:%M:%S%z'))
    except (TypeError, ValueError, AttributeError):
        return None


def _fecha_unix(segundos):
    try:
        return _local(datetime.fromtimestamp(int(segundos), tz=zona.utc))
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _fila(publicacion_id, tipo='', publicada_en=None, texto='', enlace='', miniatura='', faltan=(), **metricas):
    return {'publicacion_id': str(publicacion_id)[:150], 'tipo': (tipo or '')[:20], 'publicada_en': publicada_en,
            'texto': str(texto or ''), 'enlace': (enlace or '')[:500], 'miniatura': str(miniatura or ''),
            'faltan': list(faltan), **{clave: _entero(metricas.get(clave)) for clave in METRICAS}}


def desde_de(rango, momento=None):
    dias = RANGOS.get(rango)
    return None if dias is None else (momento or ahora()) - timedelta(days=dias)


def hoy():
    return _local(ahora()).date()


def _momento_del_dia(dia, cuando):
    valor = datetime.combine(dia, cuando)
    return timezone.make_aware(valor, timezone.get_current_timezone()) if settings.USE_TZ else valor


def inicio_del_dia(dia):
    return _momento_del_dia(dia, hora_del_dia.min)


def fin_del_dia(dia):
    return _momento_del_dia(dia, hora_del_dia.max)


def texto_fechas(desde, hasta):
    """'del 01/09/2026 al 08/12/2026' (fechas o momentos)."""
    dia = lambda valor: (_local(valor).date() if isinstance(valor, datetime) else valor).strftime('%d/%m/%Y')
    return f'del {dia(desde)} al {dia(hasta)}'


def sumar_anios(dia, anios):
    """El mismo día `anios` años después; un 29 de febrero pasa al 28 si el año no es bisiesto."""
    try:
        return dia.replace(year=dia.year + anios)
    except ValueError:
        return dia.replace(year=dia.year + anios, day=28)


def validar_fechas(desde_texto, hasta_texto, dia_de_hoy=None):
    """Fechas 'AAAA-MM-DD' del formulario "Traer historial". Devuelve (desde, hasta, motivo): con un motivo en español
    si no sirven (las dos obligatorias, desde ≤ hasta, hasta ≤ hoy, desde desde 2004 y como mucho
    `ANIOS_MAXIMOS_RANGO` años de calendario entre una y otra)."""
    dia_de_hoy = dia_de_hoy or hoy()
    desde_texto, hasta_texto = str(desde_texto or '').strip(), str(hasta_texto or '').strip()
    if not desde_texto or not hasta_texto:
        return None, None, 'Elige la fecha desde y la fecha hasta.'
    try:
        desde, hasta = date.fromisoformat(desde_texto), date.fromisoformat(hasta_texto)
    except ValueError:
        return None, None, 'Las fechas no son válidas: elígelas en el calendario.'
    if desde > hasta:
        return None, None, 'La fecha desde no puede ser posterior a la fecha hasta.'
    if hasta > dia_de_hoy:
        return None, None, 'La fecha hasta no puede ser posterior a hoy.'
    if desde < FECHA_MINIMA:
        return None, None, f'Elige una fecha desde a partir del {FECHA_MINIMA:%d/%m/%Y}.'
    if hasta > sumar_anios(desde, ANIOS_MAXIMOS_RANGO):
        return None, None, 'Se pueden traer como mucho 2 años por vez: acorta las fechas.'
    return desde, hasta, ''


def atajos(dia_de_hoy=None):
    """Los botones que solo rellenan las fechas: [{'valor', 'texto', 'desde', 'hasta'}] en ISO."""
    dia_de_hoy = dia_de_hoy or hoy()
    return [{'valor': valor, 'texto': texto, 'desde': (dia_de_hoy - timedelta(days=dias)).isoformat(),
             'hasta': dia_de_hoy.isoformat()} for valor, texto, dias in ATAJOS]


def _unix(valor):
    if timezone.is_naive(valor):
        valor = timezone.make_aware(valor, timezone.get_current_timezone())
    return int(valor.timestamp())


def _graph_con_fechas(params, cursor, trabajo):
    """Pone `since`/`until` (solo con rango de fechas: las automáticas y las anteriores no cambian) y el cursor: el
    `after` de siempre o, si Graph paginó por tiempo, los parámetros de su enlace `next` (prefijo 'q:')."""
    if trabajo.hasta is not None:
        params['until'] = _unix(trabajo.hasta) + 1
        if trabajo.desde is not None:
            params['since'] = _unix(trabajo.desde)
    if cursor.startswith('q:'):
        params.update(parse_qsl(cursor[2:]))
    elif cursor:
        params['after'] = cursor
    return params


def proxima_medianoche_pacifico(momento=None):
    """Cuándo se renueva la cuota de YouTube (medianoche del Pacífico), más 5 minutos."""
    from zoneinfo import ZoneInfo
    pacifico = (momento or datetime.now(zona.utc)).astimezone(ZoneInfo('America/Los_Angeles'))
    manana = datetime.combine(pacifico.date() + timedelta(days=1), datetime.min.time(), tzinfo=pacifico.tzinfo)
    return _local(manana + timedelta(minutes=5))


def _ahora_con_zona():
    momento = ahora()
    return momento if timezone.is_aware(momento) else timezone.make_aware(momento, timezone.get_current_timezone())


def _pausa(red):
    momento = ahora()
    if red == 'youtube':
        return Pausa(MOTIVO_LIMITE[red], proxima_medianoche_pacifico(_ahora_con_zona()))
    return Pausa(MOTIVO_LIMITE[red], momento + PAUSA_LIMITE)


def _revisar_graph(red, respuesta):
    """Lanza la excepción que corresponde a un pedido de Graph fallido. Nunca el texto crudo de Graph."""
    if respuesta.get('success'):
        return
    from .services_ads import es_limite_de_meta
    error = respuesta.get('error') if isinstance(respuesta.get('error'), dict) else {}
    codigo = error.get('code')
    from meta.errores_token import texto_error_token
    texto = texto_error_token(error)
    if texto:
        raise Detener(texto[:300])
    if codigo in CODIGOS_SIN_PERMISO:
        raise Detener(MOTIVO_PERMISO[red])
    if es_limite_de_meta(codigo):
        raise _pausa(red)
    logger.warning('Historial de %s: Graph respondió código %s, subcódigo %s', red, codigo, error.get('error_subcode'))
    raise FalloTemporal()


def _revisar_oauth(red, error):
    """Traduce un `ErrorRed` de TikTok, YouTube o LinkedIn."""
    from youtube.servicio import MOTIVOS_CUOTA
    motivo = str(getattr(error, 'motivo', '') or '')
    if red == 'youtube' and motivo in MOTIVOS_CUOTA:
        raise _pausa(red)
    if motivo == 'rate_limit_exceeded' or getattr(error, 'estado', None) == 429:
        raise _pausa(red)
    if motivo.startswith('scope'):
        raise Detener(MOTIVO_PERMISO[red])
    if getattr(error, 'reconectar', False):
        raise Detener(MOTIVO_VENCIDA)
    if getattr(error, 'estado', None) == 403:
        raise Detener(MOTIVO_PERMISO[red])
    raise FalloTemporal()


class Contexto:
    """Lo que necesita una tanda para hablar con la red: servicio o cliente, configuración y contador de llamadas."""

    def __init__(self, sesion, red, servicio, config):
        self.sesion, self.red, self.servicio, self.config = sesion, red, servicio, config
        self.llamadas = 0

    def graph(self, path, params, timeout=20):
        self.llamadas += 1
        return self.servicio._graph_request('get', path, self.config, timeout=timeout, params=params)


def preparar(sesion):
    """`Contexto` de la cuenta, con el token vigente. Lanza `Detener` si no se puede leer."""
    from .cuentas_oauth import ErrorRed, modulo, token_vigente
    red = REDES.get(sesion.proveedor)
    if red is None or not sesion.status:
        raise Detener(MOTIVO_SIN_CONEXION)
    if red in ('instagram', 'facebook'):
        from . import publicaciones_unificadas as pub
        config = pub.configuraciones([sesion]).get(sesion.pk)
        if config is None or not getattr(config, 'access_token', ''):
            raise Detener(MOTIVO_SIN_CONEXION)
        return Contexto(sesion, red, pub._servicio(red, config), config)
    config = getattr(sesion, 'config_oauth', None)
    if config is None or not config.status or config.red != red:
        raise Detener(MOTIVO_SIN_CONEXION)
    try:
        token_vigente(config)
    except ErrorRed as error:
        _revisar_oauth(red, error)
    if red == 'tiktok':
        from tiktok.api_contenido import ClienteTikTok
        return Contexto(sesion, red, ClienteTikTok(config), config)
    return Contexto(sesion, red, modulo(red, 'servicio').Servicio(config), config)


def _metricas_de(objeto):
    from meta.instagram import MessengerService
    return MessengerService._metricas_de(objeto)


def _insights_por_id(contexto, ids, metricas):
    """{id: {métrica: valor}} con `GET /?ids=...` (una llamada). (datos, faltan): sin permiso, las métricas faltan; un
    límite pausa; otro rechazo deja las cifras en None (una publicación vieja puede no tener insights)."""
    if not ids:
        return {}, []
    nombres = ','.join(nombre for nombre, _ in metricas)
    respuesta = contexto.graph('', {'ids': ','.join(ids), 'fields': f'insights.metric({nombres}){{name,values}}'})
    if respuesta.get('success'):
        return {str(clave): _metricas_de(objeto) for clave, objeto in (respuesta.get('data') or {}).items()
                if isinstance(objeto, dict)}, []
    error = respuesta.get('error') if isinstance(respuesta.get('error'), dict) else {}
    if error.get('code') in CODIGOS_SIN_PERMISO:
        return {}, [clave for _, clave in metricas]
    from .services_ads import es_limite_de_meta
    if es_limite_de_meta(error.get('code')) or error.get('code') in (CODIGO_TOKEN, 102):
        _revisar_graph(contexto.red, respuesta)
    return {}, []


def _until_del_cursor(cursor):
    """El `until` (unix) de un cursor de paginación por tiempo de Graph ('q:...'), o None."""
    if not str(cursor or '').startswith('q:'):
        return None
    return _entero(dict(parse_qsl(cursor[2:])).get('until'))


def _siguiente_graph(datos):
    """Cursor de la página siguiente: `after`; si Graph pagina por tiempo (con `since`/`until` no siempre trae
    cursores), los parámetros de paginación de su enlace `next` con el prefijo 'q:'."""
    paginado = (datos or {}).get('paging') or {}
    if not paginado.get('next'):
        return ''
    despues = str((paginado.get('cursors') or {}).get('after') or '')
    if despues:
        return despues
    siguiente = [(clave, valor) for clave, valor in parse_qsl(urlsplit(str(paginado['next'])).query)
                 if clave in ('since', 'until', 'after', '__paging_token')]
    return 'q:' + urlencode(siguiente) if siguiente else ''


def pagina_instagram(contexto, cursor, trabajo):
    """Medios de la cuenta (`/{ig-user-id}/media`, de la más nueva a la más vieja; con rango de fechas, `since` y
    `until`, que Meta admite en este pedido)."""
    params = _graph_con_fechas({'fields': CAMPOS_IG, 'limit': TAMANO_PAGINA['instagram']}, cursor or '', trabajo)
    respuesta = contexto.graph(f'{contexto.config.ig_user_id}/media', params)
    _revisar_graph('instagram', respuesta)
    datos = respuesta.get('data') or {}
    medios = [m for m in datos.get('data') or [] if isinstance(m, dict) and m.get('id')]
    insights, faltan = _insights_por_id(contexto, [str(m['id']) for m in medios], METRICAS_IG_PUBLICACION)
    filas = []
    for medio in medios:
        cifras = insights.get(str(medio['id'])) or {}
        filas.append(_fila(
            medio['id'], tipo=':'.join(p for p in (str(medio.get('media_product_type') or '').lower(),
                                                   str(medio.get('media_type') or '').lower()) if p),
            publicada_en=_fecha_graph(medio.get('timestamp')), texto=medio.get('caption'), enlace=medio.get('permalink'),
            miniatura=medio.get('thumbnail_url') or medio.get('media_url'), faltan=faltan,
            me_gusta=medio.get('like_count'), comentarios=medio.get('comments_count'),
            **{clave: cifras.get(nombre) for nombre, clave in METRICAS_IG_PUBLICACION}))
    return filas, _siguiente_graph(datos)


def _publicacion_facebook(post, cifras, faltan):
    resumen = lambda borde: ((post.get(borde) or {}).get('summary') or {}).get('total_count')
    return _fila(post['id'], tipo='publicacion', publicada_en=_fecha_graph(post.get('created_time')),
                 texto=post.get('message'), enlace=post.get('permalink_url'), miniatura=post.get('full_picture'),
                 faltan=faltan, me_gusta=resumen('reactions'), comentarios=resumen('comments'),
                 compartidos=(post.get('shares') or {}).get('count', 0),
                 **{clave: cifras.get(nombre) for nombre, clave in METRICAS_FB_PUBLICACION})


def pagina_facebook(contexto, cursor, trabajo):
    """Publicaciones del muro de la página (`/{page_id}/posts`, hasta 100 por página según Meta), con vistas y alcance
    en el mismo pedido si hay `read_insights`. Si Graph rechaza el pedido con métricas, se repite sin ellas y se
    recuerda en la importación (`datos.fb_sin_insights`) para no gastar una llamada de más por página. Con rango de
    fechas se piden con `since` y `until`."""
    sin_insights = bool(trabajo.datos.get('fb_sin_insights'))
    nombres = ','.join(nombre for nombre, _ in METRICAS_FB_PUBLICACION)
    campos = CAMPOS_FB if sin_insights else f'{CAMPOS_FB},insights.metric({nombres}){{name,values}}'
    params = _graph_con_fechas({'fields': campos, 'limit': TAMANO_PAGINA['facebook']}, cursor or '', trabajo)
    respuesta = contexto.graph(f'{contexto.config.page_id}/posts', params)
    if not respuesta.get('success') and not sin_insights:
        error = respuesta.get('error') if isinstance(respuesta.get('error'), dict) else {}
        if error.get('code') in (*CODIGOS_SIN_PERMISO, CODIGO_PARAMETRO):
            trabajo.datos['fb_sin_insights'] = True
            sin_insights = True
            params['fields'] = CAMPOS_FB
            respuesta = contexto.graph(f'{contexto.config.page_id}/posts', params)
    _revisar_graph('facebook', respuesta)
    datos = respuesta.get('data') or {}
    faltan = [clave for _, clave in METRICAS_FB_PUBLICACION] if sin_insights else []
    filas = [_publicacion_facebook(post, {} if sin_insights else _metricas_de(post), faltan)
             for post in datos.get('data') or [] if isinstance(post, dict) and post.get('id')]
    return filas, _siguiente_graph(datos)


def pagina_tiktok(contexto, cursor, trabajo):
    """Videos públicos (`video.list`, 20 por página; el cursor es una marca de tiempo en milisegundos y TikTok
    devuelve los videos publicados antes de ella: con rango de fechas, la primera página empieza en `hasta`)."""
    from .cuentas_oauth import ErrorRed
    if not cursor and trabajo.hasta is not None:
        cursor = str((_unix(trabajo.hasta) + 1) * 1000)
    contexto.llamadas += 1
    try:
        pagina = contexto.servicio.videos(cursor=cursor or None, crudos=True)
    except ErrorRed as error:
        _revisar_oauth('tiktok', error)
    filas = []
    for video in pagina.get('videos') or []:
        if not video.get('id'):
            continue
        cifras = {clave: video.get(clave) for clave in ('vistas', 'me_gusta', 'comentarios', 'compartidos')}
        filas.append(_fila(video['id'], tipo='video', publicada_en=_fecha_unix(video.get('fecha')),
                           texto=video.get('titulo'), enlace=video.get('enlace'), miniatura=video.get('portada'),
                           faltan=[clave for clave, valor in cifras.items() if valor is None], **cifras))
    siguiente = str(pagina.get('cursor') or '') if pagina.get('hay_mas') else ''
    return filas, siguiente


def _cuota_youtube():
    from youtube import cuota
    if cuota.uso()['porcentaje'] >= PROPORCION_YOUTUBE * 100:
        raise _pausa('youtube')


def _get_youtube(contexto, recurso, operacion, parametros):
    from youtube.cuota import CuotaAgotada
    from .cuentas_oauth import ErrorRed
    _cuota_youtube()
    contexto.llamadas += 1
    try:
        return contexto.servicio._get(recurso, operacion, parametros)
    except CuotaAgotada:
        raise _pausa('youtube')
    except ErrorRed as error:
        _revisar_oauth('youtube', error)


def _videos_youtube(contexto, ids):
    if not ids:
        return []
    cuerpo = _get_youtube(contexto, 'videos', 'videos.list', {
        'part': 'snippet,contentDetails,statistics,status,player', 'id': ','.join(ids), 'maxWidth': 180})
    return [video for video in cuerpo.get('items') or [] if isinstance(video, dict)]


def _fila_youtube(video):
    from youtube.servicio import publicacion
    datos = publicacion(video)
    snippet = video.get('snippet') or {}
    estadisticas = video.get('statistics') or {}
    texto = '\n\n'.join(parte for parte in (str(snippet.get('title') or ''), str(snippet.get('description') or '')) if parte)
    return _fila(datos['id'], tipo='short' if datos['media_product_type'] == 'SHORTS' else 'video',
                 publicada_en=_fecha_graph(datos['timestamp']), texto=texto, enlace=datos['permalink'],
                 miniatura=datos['thumbnail_url'], vistas=estadisticas.get('viewCount'),
                 me_gusta=estadisticas.get('likeCount'), comentarios=estadisticas.get('commentCount'))


def pagina_youtube(contexto, cursor, trabajo):
    """Lista de subidas del canal (`playlistItems.list`, 50 por página, 1 unidad) y sus detalles (`videos.list`,
    1 unidad): 2 unidades por cada 50 videos. La lista no se filtra por fecha: el rango se aplica al guardar."""
    from youtube.servicio import ID_VIDEO
    subidas = trabajo.datos.get('subidas') or (contexto.config.datos or {}).get('subidas')
    if not subidas:
        canal = _get_youtube(contexto, 'channels', 'channels.list', {'part': 'contentDetails', 'mine': 'true'})
        items = canal.get('items') or []
        subidas = (((items[0] if items else {}).get('contentDetails') or {}).get('relatedPlaylists') or {}).get('uploads')
        if not subidas:
            raise Detener('La cuenta de Google ya no entrega este canal: vuelve a conectarlo.')
    trabajo.datos['subidas'] = subidas
    parametros = {'part': 'contentDetails', 'playlistId': subidas, 'maxResults': TAMANO_PAGINA['youtube']}
    if cursor:
        parametros['pageToken'] = cursor
    lista = _get_youtube(contexto, 'playlistItems', 'playlistItems.list', parametros)
    ids = [str((item.get('contentDetails') or {}).get('videoId') or '') for item in lista.get('items') or []]
    ids = [vid for vid in ids if ID_VIDEO.match(vid)]
    filas = [_fila_youtube(video) for video in _videos_youtube(contexto, ids)]
    return filas, str(lista.get('nextPageToken') or '')


def _llamar_linkedin(contexto, ruta, operacion, cabeceras=None):
    from .cuentas_oauth import ErrorRed, json_de
    contexto.llamadas += 1
    try:
        return json_de(contexto.servicio._llamar('GET', ruta, operacion, cabeceras=cabeceras))
    except ErrorRed as error:
        _revisar_oauth('linkedin', error)


def _metricas_linkedin(contexto, urns):
    from .cuentas_oauth import ErrorRed
    contexto.llamadas += 1
    try:
        return contexto.servicio._metricas(urns)
    except ErrorRed as error:
        _revisar_oauth('linkedin', error)


def pagina_linkedin(contexto, cursor, trabajo):
    """Publicaciones de la página (Posts API, `q=author`, `sortBy=CREATED`, de la más nueva a la más vieja) con
    reacciones y comentarios (`socialMetadata`, una llamada por página). Se sigue mientras LinkedIn dé el enlace
    `next` (puede devolver menos de `count` aunque haya más). La Posts API no filtra por fecha: el rango se aplica al
    guardar."""
    from linkedin.servicio import publicacion
    inicio = _entero(cursor) or 0
    cuerpo = _llamar_linkedin(contexto, 'posts?' + urlencode({
        'author': contexto.config.cuenta_id, 'q': 'author', 'count': TAMANO_PAGINA['linkedin'], 'start': inicio,
        'sortBy': 'CREATED'}), 'posts', cabeceras={'X-RestLi-Method': 'FINDER'})
    crudos = [e for e in cuerpo.get('elements') or [] if isinstance(e, dict)]
    publicadas = [e for e in crudos if str(e.get('lifecycleState') or 'PUBLISHED') == 'PUBLISHED']
    metricas = _metricas_linkedin(contexto, [str(e.get('id') or '') for e in publicadas])
    filas = []
    for elemento in publicadas:
        datos = publicacion(elemento, metricas)
        if not datos['id']:
            continue
        filas.append(_fila(datos['id'], tipo=str(datos['media_type'] or 'publicacion').lower(),
                           publicada_en=_fecha_graph(datos['timestamp']), texto=datos['caption'],
                           enlace=datos['permalink'], me_gusta=datos['like_count'], comentarios=datos['comments_count']))
    enlaces = (cuerpo.get('paging') or {}).get('links')
    hay_mas = any(isinstance(e, dict) and e.get('rel') == 'next' for e in enlaces or []) if enlaces is not None else (
        len(crudos) >= TAMANO_PAGINA['linkedin'])
    return filas, str(inicio + len(crudos)) if hay_mas and crudos else ''


PAGINAS = {'instagram': pagina_instagram, 'facebook': pagina_facebook, 'tiktok': pagina_tiktok,
           'youtube': pagina_youtube, 'linkedin': pagina_linkedin}


def total_de_la_cuenta(contexto):
    """Cuántas publicaciones tiene la cuenta según la red, si lo dice con los permisos actuales (1 llamada)."""
    if contexto.red == 'instagram':
        respuesta = contexto.graph(contexto.config.ig_user_id, {'fields': 'media_count'})
        return _entero((respuesta.get('data') or {}).get('media_count')) if respuesta.get('success') else None
    if contexto.red == 'youtube':
        cuerpo = _get_youtube(contexto, 'channels', 'channels.list', {'part': 'statistics', 'mine': 'true'})
        items = cuerpo.get('items') or []
        return _entero(((items[0] if items else {}).get('statistics') or {}).get('videoCount'))
    return None


def _combinar(existente, fila, momento, desde_colector=False, texto_fresco=False):
    """Valores para `update_or_create`: una cifra nueva reemplaza; un None no borra una cifra conocida. El colector
    nocturno solo pone el texto si no había (su texto puede ser más corto que el de la importación), salvo con
    `texto_fresco` (YouTube: el colector trae título y descripción completos y lo guardado debe quedar refrescado)."""
    valores = {clave: valor for clave, valor in fila.items() if clave != 'publicacion_id'}
    valores['cifras_leidas_en'] = momento
    if valores.get('miniatura'):
        valores['miniatura_leida_en'] = momento
    if existente is None:
        return valores
    for clave in METRICAS:
        if valores.get(clave) is None:
            valores[clave] = getattr(existente, clave)
    for clave in ('tipo', 'enlace', 'miniatura', 'texto'):
        fresco = texto_fresco and clave == 'texto' and valores.get(clave)
        if not valores.get(clave) or (desde_colector and not fresco and clave in ('texto', 'tipo')
                                      and getattr(existente, clave)):
            valores[clave] = getattr(existente, clave)
    if not fila.get('miniatura'):
        valores['miniatura_leida_en'] = existente.miniatura_leida_en
    if valores.get('publicada_en') is None:
        valores['publicada_en'] = existente.publicada_en
    faltan = list(dict.fromkeys(list(valores.get('faltan') or [])))
    valores['faltan'] = [metrica for metrica in faltan if valores.get(metrica) is None]
    return valores


def guardar_filas(sesion, red, filas, momento=None, desde_colector=False):
    """Guarda una página de publicaciones (`update_or_create` por cuenta, red e id). Devuelve (nuevas, actualizadas)."""
    from .models import PublicacionImportada
    momento = momento or ahora()
    filas = [fila for fila in filas if fila.get('publicacion_id')]
    if not filas:
        return 0, 0
    existentes = {p.publicacion_id: p for p in PublicacionImportada.objects.filter(
        sesion=sesion, red=red, publicacion_id__in=[f['publicacion_id'] for f in filas])}
    nuevas = actualizadas = 0
    with transaction.atomic():
        for fila in filas:
            existente = existentes.get(fila['publicacion_id'])
            PublicacionImportada.objects.update_or_create(
                sesion=sesion, red=red, publicacion_id=fila['publicacion_id'],
                defaults=_combinar(existente, fila, momento, desde_colector, texto_fresco=red == 'youtube'))
            if existente is None:
                nuevas += 1
            else:
                actualizadas += 1
    return nuevas, actualizadas


def guardar_desde_colector(sesion, red, filas, momento=None):
    """Lo llama `colector_metricas.guardar_organico`: las publicaciones de los últimos 90 días que el colector leyó esa
    noche quedan también en `PublicacionImportada` (las nuevas se crean, las importadas se actualizan)."""
    convertidas = []
    for fila in filas:
        convertida = {clave: fila.get(clave) for clave in ('publicacion_id', 'tipo', 'publicada_en', 'enlace',
                                                            'miniatura', 'faltan', *METRICAS)}
        convertida['texto'] = fila.get('texto') or fila.get('texto_corto') or ''
        convertida['miniatura'] = fila.get('miniatura_completa') or fila.get('miniatura') or ''
        convertidas.append(convertida)
    return guardar_filas(sesion, red, convertidas, momento, desde_colector=True)


def _paso_publicaciones(trabajo, contexto):
    """Una página de publicaciones. No guarda las anteriores a `desde` ni las posteriores a `hasta` y termina en la
    primera página que pasa de `desde` (las redes entregan de la más nueva a la más vieja). Devuelve True si la fase
    terminó."""
    anterior = trabajo.cursor
    filas, siguiente = PAGINAS[contexto.red](contexto, anterior, trabajo)
    desde, hasta = trabajo.desde, trabajo.hasta
    viejas = desde is not None and any(f['publicada_en'] is not None and f['publicada_en'] < desde for f in filas)
    hasta_del_cursor = _until_del_cursor(siguiente)
    sin_salida = bool(siguiente) and (siguiente == anterior or (
        not filas and desde is not None and hasta_del_cursor is not None and hasta_del_cursor <= _unix(desde)))
    filas = [f for f in filas if f['publicada_en'] is None or (
        (desde is None or f['publicada_en'] >= desde) and (hasta is None or f['publicada_en'] <= hasta))]
    nuevas, actualizadas = guardar_filas(contexto.sesion, contexto.red, filas)
    trabajo.procesadas += len(filas)
    trabajo.nuevas += nuevas
    trabajo.actualizadas += actualizadas
    fechas = [f['publicada_en'] for f in filas if f['publicada_en'] is not None]
    if fechas:
        mas_vieja = min(fechas)
        trabajo.mas_vieja_en = mas_vieja if trabajo.mas_vieja_en is None else min(trabajo.mas_vieja_en, mas_vieja)
    trabajo.cursor = siguiente
    return viejas or not siguiente or sin_salida


def _valores_insights(datos):
    """{(métrica de Graph, día): valor} de una respuesta de `/insights` con `period=day`. El valor de cada día llega
    con `end_time` del final del día: el día es el anterior a esa fecha."""
    salida = {}
    for metrica in (datos or {}).get('data') or []:
        if not isinstance(metrica, dict) or metrica.get('period', 'day') != 'day':
            continue
        for valor in metrica.get('values') or []:
            numero = _entero((valor or {}).get('value'))
            texto = str((valor or {}).get('end_time') or '')[:10]
            try:
                dia = date.fromisoformat(texto) - timedelta(days=1)
            except ValueError:
                continue
            if numero is not None:
                salida[(metrica.get('name'), dia)] = numero
    return salida


def _desde_unix(dia):
    return int(datetime.combine(dia, datetime.min.time(), tzinfo=zona.utc).timestamp())


def serie_instagram(contexto, desde, hasta):
    respuesta = contexto.graph(f'{contexto.config.ig_user_id}/insights', {
        'metric': 'reach', 'period': 'day', 'metric_type': 'time_series',
        'since': _desde_unix(desde), 'until': _desde_unix(hasta + timedelta(days=1))})
    if not respuesta.get('success'):
        error = respuesta.get('error') if isinstance(respuesta.get('error'), dict) else {}
        if error.get('code') in CODIGOS_SIN_PERMISO:
            return {}, 'Falta el permiso de métricas de Instagram (instagram_manage_insights): no hay cifras diarias.'
        _revisar_graph('instagram', respuesta)
    return {('alcance', dia): valor for (nombre, dia), valor in _valores_insights(respuesta.get('data')).items()}, ''


def serie_facebook(contexto, desde, hasta):
    """Insights de la página por día (90 días por pedido, 2 años hacia atrás). Si Graph rechaza una métrica por
    inválida (código 100), se piden una por una y se saltan las que no existan."""
    def pedir(nombres):
        return contexto.graph(f'{contexto.config.page_id}/insights', {
            'metric': ','.join(nombres), 'period': 'day', 'since': desde.isoformat(),
            'until': (hasta + timedelta(days=1)).isoformat()})
    claves = dict(METRICAS_FB_PAGINA)
    respuestas = [pedir(list(claves))]
    error = respuestas[0].get('error') if isinstance(respuestas[0].get('error'), dict) else {}
    if not respuestas[0].get('success') and error.get('code') == CODIGO_PARAMETRO:
        respuestas = [r for r in (pedir([nombre]) for nombre in claves) if r.get('success')]
    salida, motivo = {}, ''
    for respuesta in respuestas:
        if not respuesta.get('success'):
            error = respuesta.get('error') if isinstance(respuesta.get('error'), dict) else {}
            if error.get('code') in CODIGOS_SIN_PERMISO:
                return {}, 'Falta el permiso de métricas de Facebook (read_insights): no hay cifras diarias de la página.'
            _revisar_graph('facebook', respuesta)
        for (nombre, dia), valor in _valores_insights(respuesta.get('data')).items():
            if nombre in claves:
                salida[(claves[nombre], dia)] = valor
    return salida, motivo


def _intervalo_linkedin(desde, hasta):
    inicio = _desde_unix(desde) * 1000
    fin = _desde_unix(hasta + timedelta(days=1)) * 1000
    return f'(timeRange:(start:{inicio},end:{fin}),timeGranularityType:DAY)'


def serie_linkedin(contexto, desde, hasta):
    """Estadísticas de la página por día (`organizationalEntityShareStatistics` y
    `organizationalEntityFollowerStatistics`, `rw_organization_admin`): últimos 12 meses."""
    urn = quote(contexto.config.cuenta_id, safe='')
    intervalo = _intervalo_linkedin(desde, hasta)
    salida = {}
    publicaciones = _llamar_linkedin(
        contexto, f'organizationalEntityShareStatistics?q=organizationalEntity&organizationalEntity={urn}'
                  f'&timeIntervals={intervalo}', 'organizationalEntityShareStatistics')
    campos = (('impressionCount', 'impresiones'), ('uniqueImpressionsCount', 'alcance'), ('clickCount', 'clics'),
              ('likeCount', 'me_gusta'), ('commentCount', 'comentarios'), ('shareCount', 'compartidos'))
    for elemento in publicaciones.get('elements') or []:
        dia = _dia_linkedin(elemento)
        totales = (elemento or {}).get('totalShareStatistics') or {}
        if dia is None:
            continue
        for campo, clave in campos:
            if _entero(totales.get(campo)) is not None:
                salida[(clave, dia)] = _entero(totales.get(campo))
    seguidores = _llamar_linkedin(
        contexto, f'organizationalEntityFollowerStatistics?q=organizationalEntity&organizationalEntity={urn}'
                  f'&timeIntervals={intervalo}', 'organizationalEntityFollowerStatistics')
    for elemento in seguidores.get('elements') or []:
        dia = _dia_linkedin(elemento)
        ganancia = (elemento or {}).get('followerGains') or {}
        partes = [_entero(ganancia.get(c)) for c in ('organicFollowerGain', 'paidFollowerGain')]
        if dia is not None and any(p is not None for p in partes):
            salida[('seguidores_nuevos', dia)] = sum(p or 0 for p in partes)
    return salida, ''


def _dia_linkedin(elemento):
    inicio = (((elemento or {}).get('timeRange') or {}).get('start'))
    try:
        return datetime.fromtimestamp(int(inicio) / 1000, tz=zona.utc).date()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


LECTORES_SERIE = {'instagram': serie_instagram, 'facebook': serie_facebook, 'linkedin': serie_linkedin}


def guardar_serie(sesion, red, valores):
    from .models import SerieCuentaDia
    with transaction.atomic():
        for (metrica, dia), valor in valores.items():
            SerieCuentaDia.objects.update_or_create(sesion=sesion, metrica=metrica, fecha=dia,
                                                    defaults={'red': red, 'valor': valor})
    return len({dia for _, dia in valores})


def _limite_serie(trabajo, red, hoy):
    """Primer día que se pide: lo que la red guarda hacia atrás, sin pasar del rango elegido."""
    limite = hoy - timedelta(days=SERIES[red]['atras'])
    if trabajo.desde is not None:
        limite = max(limite, _local(trabajo.desde).date())
    return limite


SIN_SERIE_HOY = 'Las cifras diarias de la cuenta solo existen para días terminados: hoy todavía no tiene.'


def motivo_serie_fuera(red, primer_dia, hoy):
    """Por qué no habrá cifras diarias de la cuenta en un rango que empieza en `primer_dia` (mismo texto en "Esto es lo
    que pasará" y en la nota final)."""
    if primer_dia >= hoy:
        return SIN_SERIE_HOY
    return (f'{NOMBRE_RED[red]} solo da las cifras diarias de la cuenta de {SERIES[red]["cuanto"]}: para estas fechas '
            f'no habrá cifras diarias.')


def _ultimo_dia_serie(trabajo, hoy):
    """Último día que se pide: ayer (hoy no está completo), sin pasar de `hasta`."""
    ultimo = hoy - timedelta(days=1)
    if trabajo.hasta is not None:
        ultimo = min(ultimo, _local(trabajo.hasta).date())
    return ultimo


def _paso_series(trabajo, contexto):
    """Un tramo de la serie diaria, de lo más nuevo a lo más viejo. `cursor` es el último día que falta (ISO).
    Devuelve True si la fase terminó."""
    red = contexto.red
    if red not in LECTORES_SERIE:
        trabajo.datos['series'] = MOTIVO_SIN_SERIE.get(red, '')
        return True
    hoy = _local(ahora()).date()
    limite = _limite_serie(trabajo, red, hoy)
    try:
        hasta = date.fromisoformat(trabajo.cursor) if trabajo.cursor else _ultimo_dia_serie(trabajo, hoy)
    except ValueError:
        hasta = _ultimo_dia_serie(trabajo, hoy)
    if hasta < limite:
        if not trabajo.cursor and trabajo.hasta is not None:
            trabajo.datos['series'] = motivo_serie_fuera(red, _local(trabajo.desde).date(), hoy)
        return True
    desde = max(limite, hasta - timedelta(days=SERIES[red]['tramo'] - 1))
    valores, motivo = LECTORES_SERIE[red](contexto, desde, hasta)
    if motivo:
        trabajo.datos['series'] = motivo
        return True
    trabajo.dias_serie += guardar_serie(contexto.sesion, red, valores)
    siguiente = desde - timedelta(days=1)
    trabajo.cursor = siguiente.isoformat()
    return siguiente < limite


def clave_avance(trabajo_id):
    return f'historial:avance:{trabajo_id}'


def clave_candado(sesion_id):
    return f'historial:candado:cuenta:{sesion_id}'


class CandadoCuenta:
    """Candado por cuenta en `estado_compartido` (SET NX con TTL; se suelta solo si sigue siendo nuestro, con el mismo
    borrado condicional en Lua que el colector). Sin hilo de latido: una tanda dura menos que el TTL."""

    def __init__(self, sesion_id, ttl=TTL_CANDADO):
        self.clave, self.ttl, self.token = clave_candado(sesion_id), ttl, None

    def tomar(self):
        token = f'{time.time():.6f}'
        if not estado_compartido.add(self.clave, token, ttl=self.ttl):
            return False
        self.token = token
        return True

    def soltar(self):
        if self.token is None:
            return
        from .colector_metricas import _LUA_SOLTAR
        try:
            estado_compartido._conexion().eval(_LUA_SOLTAR, 1, estado_compartido.PREFIJO + self.clave,
                                               json.dumps(self.token))
        except Exception:
            if estado_compartido.get(self.clave) == self.token:
                estado_compartido.delete(self.clave)
        self.token = None


def nombre_cuenta(sesion):
    nombre = sesion.nombre or sesion.numero or f'Cuenta {sesion.pk}'
    if sesion.proveedor in ('instagram', 'tiktok') and sesion.numero and not str(sesion.numero).startswith('@'):
        return f'@{sesion.numero}'
    return nombre


def avance(trabajo, momento=None):
    """Lo que muestra la barra: números, porcentaje (por cantidad si se sabe el total; si no, por fechas del rango) y
    textos listos en español."""
    momento = momento or ahora()
    red = NOMBRE_RED.get(trabajo.red, trabajo.red)
    cuenta = nombre_cuenta(trabajo.sesion)
    fin = momento if trabajo.hasta is None else min(momento, trabajo.hasta)
    porcentaje = None
    if trabajo.estado == 'terminado':
        porcentaje = 100
    elif trabajo.fase != 'publicaciones':
        porcentaje = 99
    elif trabajo.total_estimado:
        porcentaje = min(99, round(100 * trabajo.procesadas / trabajo.total_estimado))
    elif trabajo.desde is not None and trabajo.mas_vieja_en is not None and fin > trabajo.desde:
        porcentaje = min(99, max(0, round(100 * (fin - trabajo.mas_vieja_en).total_seconds()
                                          / (fin - trabajo.desde).total_seconds())))
    cantidad = f'{trabajo.procesadas:,}'.replace(',', '.')
    if trabajo.total_estimado and trabajo.fase == 'publicaciones' and trabajo.estado != 'terminado':
        texto = f"{cantidad} de {f'{trabajo.total_estimado:,}'.replace(',', '.')} publicaciones · {red} {cuenta}"
    else:
        texto = f'{cantidad} publicaciones · {red} {cuenta}'
    rango_texto = trabajo.get_rango_display()
    if trabajo.desde is not None and trabajo.hasta is not None:
        rango_texto = texto_fechas(trabajo.desde, trabajo.hasta)
        texto = f'{texto} · {rango_texto}'
    nota = {
        'en_cola': 'En cola: empieza en un minuto.',
        'corriendo': 'Trayendo las cifras diarias de la cuenta.' if trabajo.fase == 'series' else 'Trayendo publicaciones en segundo plano.',
        'pausa_cupo': f'{trabajo.motivo} Se reanuda a las {_hora(trabajo.proxima_en)}.'.strip(),
        'terminado': 'Listo: el historial quedó guardado.',
        'error': trabajo.motivo or 'La importación se detuvo.',
    }[trabajo.estado]
    if trabajo.estado == 'corriendo' and trabajo.reintentos and trabajo.proxima_en:
        nota = f'{MOTIVO_TEMPORAL} Se reintenta a las {_hora(trabajo.proxima_en)}.'
    if trabajo.estado == 'terminado':
        extra = trabajo.datos.get('series') or ''
        nota = f"{nota} {extra}".strip()
    return {'id': trabajo.pk, 'estado': trabajo.estado, 'estado_texto': trabajo.get_estado_display(),
            'fase': trabajo.fase, 'rango': trabajo.rango, 'rango_texto': rango_texto,
            'procesadas': trabajo.procesadas, 'total': trabajo.total_estimado, 'nuevas': trabajo.nuevas,
            'dias_serie': trabajo.dias_serie, 'porcentaje': porcentaje, 'texto': texto, 'nota': nota,
            'proxima': _hora(trabajo.proxima_en) if trabajo.estado == 'pausa_cupo' else '',
            'activa': trabajo.estado in ACTIVOS, 'automatica': trabajo.automatica,
            'terminada': _local(trabajo.terminada_en).strftime('%d/%m/%Y %H:%M') if trabajo.terminada_en else ''}


def publicar_avance(trabajo):
    try:
        estado_compartido.set(clave_avance(trabajo.pk), avance(trabajo), ttl=TTL_AVANCE)
    except Exception as ex:
        logger.warning('No se pudo dejar el avance del historial en el estado compartido (%s)', type(ex).__name__)


def avance_guardado(trabajo):
    """El avance en vivo de `estado_compartido`; si no está (Redis caído o venció), el de la base."""
    try:
        guardado = estado_compartido.get(clave_avance(trabajo.pk))
    except Exception:
        guardado = None
    if isinstance(guardado, dict) and guardado.get('estado') == trabajo.estado:
        return guardado
    return avance(trabajo)


def importable(sesion):
    """True si la cuenta tiene publicaciones que traer: Instagram o Facebook, o TikTok, YouTube y LinkedIn conectadas
    por OAuth (una cuenta de TikTok solo de mensajes no tiene videos que leer)."""
    red = REDES.get(getattr(sesion, 'proveedor', ''))
    if red is None:
        return False
    return red not in REDES_OAUTH or getattr(sesion, 'config_oauth', None) is not None


def encolar(sesion, rango=RANGO_POR_DEFECTO, usuario=None, automatica=False, desde=None, hasta=None):
    """Crea la importación de la cuenta. (importación, creada). Si ya hay una activa, la devuelve con creada=False.
    Una automática no se repite si otra terminó bien hace menos de `DIAS_SIN_REPETIR_AUTOMATICA` días. Con
    `rango='fechas'`, `desde` y `hasta` son días (ya validados con `validar_fechas`): se guarda del inicio del primero
    al final del último."""
    from .models import ImportacionHistorial
    red = REDES.get(sesion.proveedor)
    if not importable(sesion) or (rango not in RANGOS and rango != RANGO_FECHAS):
        return None, False
    if rango == RANGO_FECHAS and (desde is None or hasta is None or desde > hasta):
        return None, False
    activa = ImportacionHistorial.objects.filter(sesion=sesion, status=True, estado__in=ACTIVOS).first()
    if activa is not None:
        return activa, False
    momento = ahora()
    if automatica:
        reciente = ImportacionHistorial.objects.filter(
            sesion=sesion, status=True, estado='terminado',
            terminada_en__gte=momento - timedelta(days=DIAS_SIN_REPETIR_AUTOMATICA)).first()
        if reciente is not None:
            return reciente, False
    try:
        with transaction.atomic():
            fechas = ((inicio_del_dia(desde), fin_del_dia(hasta)) if rango == RANGO_FECHAS
                      else (desde_de(rango, momento), None))
            trabajo = ImportacionHistorial.objects.create(
                sesion=sesion, red=red, rango=rango, desde=fechas[0], hasta=fechas[1], automatica=automatica,
                pedido_por=usuario if getattr(usuario, 'pk', None) else None, proxima_en=momento)
    except IntegrityError:
        return ImportacionHistorial.objects.filter(sesion=sesion, status=True, estado__in=ACTIVOS).first(), False
    publicar_avance(trabajo)
    return trabajo, True


def cuenta_conectada(sesion):
    """Gancho de "cuenta conectada o reconectada": encola la importación del último año al confirmar la transacción.
    Nunca lanza (una falla aquí no puede romper la conexión)."""
    def encolar_despues():
        try:
            encolar(sesion, RANGO_POR_DEFECTO, automatica=True)
        except Exception as ex:
            logger.warning('No se pudo encolar el historial de la cuenta %s (%s)', sesion.pk, type(ex).__name__)
    if REDES.get(getattr(sesion, 'proveedor', '')):
        transaction.on_commit(encolar_despues)


def procesar(trabajo, plazo=None):
    """Una tanda de la importación. Devuelve el estado final de la tanda u 'ocupado' si otra corrida tiene la cuenta."""
    candado = CandadoCuenta(trabajo.sesion_id)
    if not candado.tomar():
        return 'ocupado'
    try:
        trabajo.refresh_from_db()
        if trabajo.estado not in ACTIVOS or not trabajo.status:
            return trabajo.estado
        plazo = plazo if plazo is not None else time.monotonic() + SEGUNDOS_POR_CORRIDA
        momento = ahora()
        if trabajo.iniciada_en is None:
            trabajo.iniciada_en = momento
        trabajo.estado, trabajo.motivo = 'corriendo', ''
        contexto = None
        try:
            contexto = preparar(trabajo.sesion)
            if trabajo.rango == 'todo' and not trabajo.datos.get('total_pedido'):
                trabajo.total_estimado = total_de_la_cuenta(contexto)
                trabajo.datos['total_pedido'] = True
            paginas = 0
            while trabajo.fase != 'fin' and paginas < PAGINAS_POR_TANDA[contexto.red] and time.monotonic() < plazo:
                paso = _paso_publicaciones if trabajo.fase == 'publicaciones' else _paso_series
                if paso(trabajo, contexto):
                    trabajo.fase = 'series' if trabajo.fase == 'publicaciones' else 'fin'
                    trabajo.cursor = ''
                paginas += 1
                trabajo.reintentos = 0
                trabajo.llamadas += contexto.llamadas
                contexto.llamadas = 0
                trabajo.save()
                publicar_avance(trabajo)
            if trabajo.fase == 'fin':
                trabajo.estado, trabajo.terminada_en, trabajo.proxima_en = 'terminado', ahora(), None
            else:
                trabajo.proxima_en = ahora()
        except Pausa as pausa:
            trabajo.estado, trabajo.motivo, trabajo.proxima_en = 'pausa_cupo', pausa.motivo[:300], pausa.hasta
        except Detener as alto:
            trabajo.estado, trabajo.motivo, trabajo.proxima_en = 'error', alto.motivo[:300], None
            trabajo.terminada_en = ahora()
        except Exception as ex:
            if not isinstance(ex, FalloTemporal):
                logger.warning('Historial de la cuenta %s: tanda fallida (%s)', trabajo.sesion_id, type(ex).__name__)
            trabajo.reintentos += 1
            if trabajo.reintentos >= MAXIMO_REINTENTOS:
                trabajo.estado, trabajo.motivo, trabajo.proxima_en = 'error', MOTIVO_REINTENTOS, None
                trabajo.terminada_en = ahora()
            else:
                trabajo.proxima_en = ahora() + ESPERA_REINTENTO
        if contexto is not None:
            trabajo.llamadas += contexto.llamadas
        trabajo.tandas += 1
        trabajo.save()
        publicar_avance(trabajo)
        return trabajo.estado
    finally:
        candado.soltar()


def pendientes(momento=None, limite=TRABAJOS_POR_CORRIDA):
    from django.db.models import F, Q
    from .models import ImportacionHistorial
    momento = momento or ahora()
    return list(ImportacionHistorial.objects.filter(status=True, estado__in=ACTIVOS)
                .filter(Q(proxima_en__isnull=True) | Q(proxima_en__lte=momento))
                .select_related('sesion').order_by(F('proxima_en').asc(nulls_first=True), 'id')[:limite])


def procesar_pendientes(limite=TRABAJOS_POR_CORRIDA, segundos=SEGUNDOS_POR_CORRIDA):
    """Lo llama el cron cada minuto: una tanda de hasta `limite` importaciones vencidas, sin pasar de `segundos`."""
    plazo = time.monotonic() + segundos
    resumen = {'tandas': 0, 'terminadas': 0, 'pausadas': 0, 'errores': 0, 'ocupadas': 0}
    for trabajo in pendientes(limite=limite):
        if time.monotonic() >= plazo:
            break
        estado = procesar(trabajo, plazo)
        if estado == 'ocupado':
            resumen['ocupadas'] += 1
            continue
        resumen['tandas'] += 1
        resumen['terminadas'] += estado == 'terminado'
        resumen['pausadas'] += estado == 'pausa_cupo'
        resumen['errores'] += estado == 'error'
    return resumen


ORDENES = {'reciente': ('-publicada_en', '-id'), 'antigua': ('publicada_en', 'id'), 'vistas': ('-vistas', '-publicada_en'),
           'me_gusta': ('-me_gusta', '-publicada_en'), 'comentarios': ('-comentarios', '-publicada_en')}


def consultar_importadas(sesiones, red=None, cuenta=None, desde=None, hasta=None, orden='reciente', pagina=1,
                         por_pagina=25):
    """Publicaciones guardadas, paginadas, para la pantalla Publicaciones.

    - `sesiones`: las cuentas que el usuario puede ver, YA filtradas por el que llama (p. ej.
      `publicaciones_unificadas.cuentas_visibles(usuario)`); una `cuenta` fuera de ellas no trae nada.
    - `red`: 'instagram', 'facebook', 'tiktok', 'youtube' o 'linkedin'. `desde` y `hasta`: fechas (inclusive) de
      publicación. `orden`: una de `ORDENES` (las cifras sin dato van al final). `por_pagina` de 1 a 1000.
    Devuelve {'filas': [PublicacionImportada], 'total', 'pagina', 'paginas', 'hay_mas'}."""
    from django.core.paginator import Paginator
    paginador = Paginator(consulta_importadas(sesiones, red, cuenta, desde, hasta, orden),
                          max(1, min(1000, int(por_pagina or 25))))
    actual = paginador.get_page(pagina)
    return {'filas': list(actual.object_list), 'total': paginador.count, 'pagina': actual.number,
            'paginas': paginador.num_pages, 'hay_mas': actual.has_next()}


def consulta_importadas(sesiones, red=None, cuenta=None, desde=None, hasta=None, orden='reciente'):
    """El queryset ordenado de `consultar_importadas`, sin paginar ni contar (lo usa Publicaciones con un corte
    `[:limite]`: una sola consulta)."""
    from django.db.models import F
    from .models import PublicacionImportada
    ids = [getattr(s, 'pk', s) for s in sesiones]
    consulta = PublicacionImportada.objects.filter(status=True, sesion_id__in=ids)
    if cuenta:
        consulta = consulta.filter(sesion_id=getattr(cuenta, 'pk', cuenta))
    if red:
        consulta = consulta.filter(red=red)
    if desde:
        consulta = consulta.filter(publicada_en__gte=datetime.combine(desde, datetime.min.time())
                                   if isinstance(desde, date) and not isinstance(desde, datetime) else desde)
    if hasta:
        consulta = consulta.filter(publicada_en__lt=datetime.combine(hasta + timedelta(days=1), datetime.min.time())
                                   if isinstance(hasta, date) and not isinstance(hasta, datetime) else hasta)
    campos = ORDENES.get(orden, ORDENES['reciente'])
    expresiones = [F(c.lstrip('-')).desc(nulls_last=True) if c.startswith('-') else F(c).asc(nulls_last=True)
                   for c in campos]
    return consulta.order_by(*expresiones)


def refrescar_cifras(contexto, publicaciones):
    """Cifras actuales y miniatura de publicaciones ya guardadas, por id (sin paginar la cuenta). Devuelve las filas
    leídas; lanza `Pausa`, `Detener` o `FalloTemporal` como la importación."""
    ids = [p.publicacion_id for p in publicaciones]
    red = contexto.red
    filas = []
    if red == 'instagram':
        for inicio in range(0, len(ids), 50):
            tanda = ids[inicio:inicio + 50]
            respuesta = contexto.graph('', {'ids': ','.join(tanda),
                                            'fields': 'id,like_count,comments_count,thumbnail_url,media_url'})
            _revisar_graph(red, respuesta)
            insights, faltan = _insights_por_id(contexto, tanda, METRICAS_IG_PUBLICACION)
            for clave, medio in (respuesta.get('data') or {}).items():
                if isinstance(medio, dict):
                    cifras = insights.get(str(clave)) or {}
                    filas.append(_fila(clave, miniatura=medio.get('thumbnail_url') or medio.get('media_url'),
                                       faltan=faltan, me_gusta=medio.get('like_count'),
                                       comentarios=medio.get('comments_count'),
                                       **{c: cifras.get(n) for n, c in METRICAS_IG_PUBLICACION}))
    elif red == 'facebook':
        nombres = ','.join(nombre for nombre, _ in METRICAS_FB_PUBLICACION)
        for inicio in range(0, len(ids), 50):
            tanda = ids[inicio:inicio + 50]
            campos = 'id,full_picture,shares,comments.filter(stream).summary(true).limit(0),reactions.summary(true).limit(0)'
            respuesta = contexto.graph('', {'ids': ','.join(tanda), 'fields': f'{campos},insights.metric({nombres}){{name,values}}'})
            sin_insights = False
            if not respuesta.get('success'):
                error = respuesta.get('error') if isinstance(respuesta.get('error'), dict) else {}
                if error.get('code') in (*CODIGOS_SIN_PERMISO, CODIGO_PARAMETRO):
                    sin_insights = True
                    respuesta = contexto.graph('', {'ids': ','.join(tanda), 'fields': campos})
            _revisar_graph(red, respuesta)
            faltan = [c for _, c in METRICAS_FB_PUBLICACION] if sin_insights else []
            for clave, post in (respuesta.get('data') or {}).items():
                if isinstance(post, dict):
                    post = {**post, 'id': clave}
                    fila = _publicacion_facebook(post, {} if sin_insights else _metricas_de(post), faltan)
                    fila['publicada_en'], fila['texto'], fila['tipo'], fila['enlace'] = None, '', '', ''
                    filas.append(fila)
    elif red == 'tiktok':
        from tiktok.api_contenido import API, CAMPOS_VIDEO, HOSTS, _verificar
        from .cuentas_oauth import ErrorRed, pedir
        for inicio in range(0, len(ids), 20):
            contexto.llamadas += 1
            try:
                datos = _verificar(pedir('POST', f'{API}/v2/video/query/?fields={CAMPOS_VIDEO}', HOSTS,
                                         headers=contexto.servicio._cabecera({'Content-Type': 'application/json'}),
                                         json={'filters': {'video_ids': ids[inicio:inicio + 20]}}))
            except ErrorRed as error:
                _revisar_oauth(red, error)
            for video in datos.get('videos') or []:
                if isinstance(video, dict) and video.get('id'):
                    cifras = {'vistas': video.get('view_count'), 'me_gusta': video.get('like_count'),
                              'comentarios': video.get('comment_count'), 'compartidos': video.get('share_count')}
                    filas.append(_fila(video['id'], miniatura=video.get('cover_image_url'),
                                       faltan=[c for c, v in cifras.items() if v is None], **cifras))
    elif red == 'youtube':
        for inicio in range(0, len(ids), 50):
            filas.extend(_fila_youtube(video) for video in _videos_youtube(contexto, ids[inicio:inicio + 50]))
    elif red == 'linkedin':
        for inicio in range(0, len(ids), 50):
            for urn, datos in _metricas_linkedin(contexto, ids[inicio:inicio + 50]).items():
                filas.append(_fila(urn, me_gusta=datos.get('reacciones'), comentarios=datos.get('comentarios')))
    return filas


def refrescar_textos_de_fotos(sesion, filas):
    """YouTube: el texto y la miniatura de las fotos diarias (`MetricaPublicacionDia`) de cada video recién leído
    quedan como los de ahora, así no se guarda un título de más de 30 días (`youtube/retencion.py`)."""
    from .models import MetricaPublicacionDia
    for fila in filas:
        MetricaPublicacionDia.objects.filter(sesion=sesion, red='youtube', publicacion_id=fila['publicacion_id']).update(
            texto_corto=' '.join(str(fila.get('texto') or '').split())[:200],
            miniatura=str(fila.get('miniatura') or '')[:500])


def refrescar_canal_youtube(sesion, limite, momento):
    """Comprueba la autorización del canal y refresca su nombre, usuario, foto y lista de subidas (`channels.list`,
    1 unidad) si no se comprobó desde `limite`. La fecha de la comprobación correcta queda en
    `ConfigOAuthRed.ultima_sincronizacion` (`youtube/retencion.py` borra el canal si pasan 30 días sin ella). Devuelve
    'al_dia' (no hacía falta), 'ok', 'sin_intentar' (la cuota compartida no dejó llamar) o 'fallo' (se intentó y no
    salió). Nunca lanza."""
    config = getattr(sesion, 'config_oauth', None)
    if config is None:
        return 'fallo'
    if config.ultima_sincronizacion and config.ultima_sincronizacion >= limite:
        return 'al_dia'
    try:
        _cuota_youtube()
    except Pausa:
        return 'sin_intentar'
    from youtube.cuota import CuotaAgotada
    try:
        canal = preparar(sesion).servicio.comprobar()
    except (Pausa, CuotaAgotada):
        return 'sin_intentar'
    except Exception as ex:
        if not isinstance(ex, (Detener, FalloTemporal)):
            logger.info('No se pudo refrescar el canal de YouTube %s (%s)', sesion.pk, type(ex).__name__)
        return 'fallo'
    config.cuenta_nombre = canal['nombre'][:200]
    config.cuenta_usuario = canal['usuario'][:150]
    from .models import ConfigOAuthRed
    guardados = ConfigOAuthRed.objects.filter(pk=config.pk).values_list('datos', flat=True).first()
    config.datos = {**(guardados or config.datos or {}), **canal['datos']}
    config.ultima_sincronizacion = momento
    config.save()
    if canal['nombre']:
        sesion.nombre = canal['nombre'][:150]
    sesion.numero = canal['usuario'][:50]
    sesion.save()
    return 'ok'


def refrescar_importadas(hoy=None, tope_por_cuenta=TOPE_REFRESCO_POR_CUENTA, vista_previa=False, candado=None,
                         cuentas=None):
    """Colector nocturno (`recolectar_metricas.py --importadas`): actualiza las cifras y la miniatura de lo importado
    con más de 90 días que no se leyó en los últimos 7, hasta `tope_por_cuenta` por cuenta y noche (las más
    atrasadas primero). Un cupo o un límite deja esa cuenta (y, si es de Meta, las demás de Meta) para la noche
    siguiente. Las publicaciones que la red ya no devuelve quedan con su última cifra y la fecha de intento.
    YouTube va aparte (`youtube/retencion.py`, plazo de 30 días): todos sus videos guardados sin lectura en
    `DIAS_REFRESCO` días, sin importar su antigüedad, hasta `TOPE_REFRESCO_POR_CUENTA` de YouTube, con título y
    descripción; un video que YouTube ya no devuelve no se marca como leído (el cron de retención lo borra a los 30).
    Devuelve [{'cuenta', 'red', 'leidas', 'estado'}]."""
    from django.db.models import F, Q
    from youtube import retencion as retencion_youtube
    from .models import PublicacionImportada, SesionWhatsApp
    momento = ahora()
    limite_reciente = momento - timedelta(days=DIAS_RECIENTES)
    limite_lectura = momento - timedelta(days=DIAS_REFRESCO)
    lectura_youtube = momento - timedelta(days=retencion_youtube.DIAS_REFRESCO)
    sesiones = SesionWhatsApp.objects.filter(status=True, activo=True, proveedor__in=list(REDES)).order_by('id')
    if cuentas:
        sesiones = sesiones.filter(pk__in=cuentas)
    resumen, meta_frenada = [], False
    if not vista_previa:
        canales = SesionWhatsApp.objects.filter(status=True, proveedor='youtube').select_related('config_oauth')
        for canal in canales.filter(pk__in=cuentas) if cuentas else canales:
            refrescar_canal_youtube(canal, momento - timedelta(days=retencion_youtube.DIAS_COMPROBACION), momento)
    for sesion in sesiones:
        red = REDES[sesion.proveedor]
        if red == 'youtube':
            viejas = (PublicacionImportada.objects.filter(sesion=sesion, red=red)
                      .filter(Q(cifras_leidas_en__isnull=True) | Q(cifras_leidas_en__lt=lectura_youtube)))
            tope = max(tope_por_cuenta, retencion_youtube.TOPE_REFRESCO_POR_CUENTA)
        else:
            viejas = (PublicacionImportada.objects.filter(sesion=sesion, red=red, status=True,
                                                          publicada_en__lt=limite_reciente)
                      .filter(Q(cifras_leidas_en__isnull=True) | Q(cifras_leidas_en__lt=limite_lectura)))
            tope = tope_por_cuenta
        viejas = list(viejas.order_by(F('cifras_leidas_en').asc(nulls_first=True), 'id')[:tope])
        if not viejas:
            continue
        if vista_previa:
            resumen.append({'cuenta': sesion.pk, 'red': red, 'leidas': len(viejas), 'estado': 'vista_previa'})
            continue
        if candado is not None and candado.perdido.is_set():
            from .colector_metricas import CandadoPerdido
            raise CandadoPerdido()
        if meta_frenada and red in ('instagram', 'facebook'):
            resumen.append({'cuenta': sesion.pk, 'red': red, 'leidas': 0, 'estado': 'pausa_cupo'})
            continue
        estado, leidas = 'completo', 0
        try:
            contexto = preparar(sesion)
            filas = refrescar_cifras(contexto, viejas)
            guardar_filas(sesion, red, filas, momento)
            vistas = {f['publicacion_id'] for f in filas}
            if red == 'youtube':
                refrescar_textos_de_fotos(sesion, filas)
            else:
                PublicacionImportada.objects.filter(pk__in=[p.pk for p in viejas if p.publicacion_id not in vistas]
                                                    ).update(cifras_leidas_en=momento)
            leidas = len(filas)
        except Pausa:
            estado = 'pausa_cupo'
            meta_frenada = meta_frenada or red in ('instagram', 'facebook')
        except Detener:
            estado = 'sin_conexion'
        except Exception as ex:
            if not isinstance(ex, FalloTemporal):
                logger.warning('Refresco del historial de la cuenta %s falló (%s)', sesion.pk, type(ex).__name__)
            estado = 'error'
        resumen.append({'cuenta': sesion.pk, 'red': red, 'leidas': leidas, 'estado': estado})
    return resumen
