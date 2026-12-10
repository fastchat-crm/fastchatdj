"""Colector de métricas diarias por red y de pauta (lote P1b). Lo llaman `cron_jobs/recolectar_metricas.py` y
`scripts/rellenar_metricas.py`. Diseño: staging_diseno/propuestas/reportes_y_pauta.md § 4 y .ai/docs/metricas_diarias.md.

Cómo trabaja una corrida:
1. `cuentas_organicas` y `cuentas_de_pauta` eligen las cuentas (activas, conectadas y, si se pide, solo las de `--cuenta`).
   La pauta se lee una vez por cuenta publicitaria: `duenas_de_cuentas_publicitarias` decide qué sesión es la dueña de
   cada `act_`.
2. En el hilo principal se prepara cada cuenta (configuración cargada y token renovado: los hilos no tocan la base).
3. Los lectores (`leer_instagram`, `leer_facebook`, `leer_tiktok`, `leer_youtube`, `leer_linkedin`, `leer_pauta`) corren
   en hasta `HILOS` hilos. Cada uno devuelve {'filas', 'estado', 'motivo', 'llamadas'} y nunca lanza.
4. El hilo principal guarda con `update_or_create` sobre la clave única (dos corridas el mismo día no duplican).

Frenos: un candado por tarea en `estado_compartido` (`Candado`: organico, pauta, retencion) que se renueva mientras
corre y se suelta con un borrado condicional atómico; tope global de llamadas por corrida (`tope_llamadas`): una cuenta
que no cabe queda `parcial` sin llamar; freno de Meta (`Corrida.freno`, un `threading.Event`): en cuanto una cuenta de
Meta informa uso alto (`services_ads.TOPE_USO`) o un error por límite, los lectores de Meta, también los que ya están en
otros hilos, dejan de llamar antes de la siguiente llamada y su cuenta queda `parcial`. YouTube para al 80 % de la cuota
compartida (`youtube.cuota.PROPORCION_AVISO`). `vista_previa=True` no llama a ninguna red ni escribe: dice qué cuentas
leería y cuántas llamadas estima.

Nada baja de calidad en el mismo día: una foto nueva nunca cambia un valor conocido por None y un día `completo` no
pasa a `parcial`, `error`, `sin_permiso` ni `sin_conexion` (`guardar_organico`, `guardar_pauta`).

Lo que una red no da queda en None (nunca 0). El día de una cuenta (`MetricaCuentaDia`, fuente orgánico) es la suma de lo
que sumó cada publicación desde su foto anterior (`metricas_diarias.diferencias`): el primer día de una publicación vieja
no se sabe y no suma.
"""
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone as zona
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone

from . import estado_compartido
from . import metricas_diarias as md

logger = logging.getLogger(__name__)

HILOS = 4
TOPE_LLAMADAS = 2000
LIMITE_PUBLICACIONES = 50
DIAS_PUBLICACION = 90
DIAS_PAUTA = 3
DIAS_RELLENO_MAXIMO = 90
DIAS_POR_CONSULTA = 30
TANDA_BORRADO = 5000
CLAVE_CANDADO = 'metricas:colector:candado'
TTL_CANDADO = 15 * 60
LATIDO_CANDADO = 5 * 60
PAGINAS_TIKTOK = 5
REDES_ORGANICAS = {'instagram': 'instagram', 'messenger': 'facebook', 'tiktok': 'tiktok', 'youtube': 'youtube',
                   'linkedin': 'linkedin'}
LLAMADAS_ESTIMADAS = {'instagram': 3, 'facebook': 5, 'tiktok': PAGINAS_TIKTOK, 'youtube': 3, 'linkedin': 3, 'meta': 5}
REDES_DE_META = ('instagram', 'facebook', 'meta')
METRICAS_TIKTOK = ('vistas', 'me_gusta', 'comentarios', 'compartidos')
CAMPOS_DE_TEXTO = ('tipo', 'texto_corto', 'enlace', 'miniatura')
CODIGO_PARAMETRO_INVALIDO = 100
METRICAS_INSIGHTS_IG = (('views', 'vistas'), ('reach', 'alcance'), ('saved', 'guardados'), ('shares', 'compartidos'))
ACCIONES_GUARDADAS = ('onsite_conversion.messaging_conversation_started_7d', 'link_click', 'omni_purchase', 'purchase',
                      'lead', 'offsite_conversion.fb_pixel_purchase')
CODIGOS_SIN_PERMISO = (10, 200)
CODIGO_TOKEN = 190

MOTIVO_TOPE = 'Se alcanzó el tope de llamadas de esta corrida: esta cuenta se lee en la próxima.'
MOTIVO_FRENO = 'Meta pidió bajar el ritmo de consultas: esta cuenta se lee en la próxima corrida.'
MOTIVO_VENCIDA = 'La conexión con la red venció: vuelve a conectar la cuenta.'
MOTIVO_SIN_RESPUESTA = 'La red no respondió: se vuelve a intentar en la próxima corrida.'
MOTIVO_RECHAZO = 'La red rechazó la consulta de métricas: se vuelve a intentar en la próxima corrida.'
MOTIVO_CUOTA = 'Se agotó la cuota diaria de YouTube de la plataforma: se completa mañana.'
MOTIVO_PERMISO = {
    'instagram': 'Falta el permiso de métricas de Instagram (instagram_manage_insights): sin él no hay vistas, alcance, '
                 'guardados ni compartidos. Vuelve a conectar la cuenta aceptando todos los permisos.',
    'facebook': 'Falta el permiso de métricas de Facebook (read_insights): sin él no hay vistas ni alcance. Vuelve a '
                'conectar la página aceptando todos los permisos.',
    'tiktok': 'Falta el permiso de TikTok para leer los videos (video.list): vuelve a conectar la cuenta.',
    'meta': 'La cuenta publicitaria no dio permiso para leer sus anuncios (ads_read): vuelve a conectarla.',
}
MOTIVO_RED_PUBLICACIONES = {
    'facebook': 'Solo se miden las publicaciones del muro de la página (los reels y videos aparte todavía no).',
}


def hoy_local():
    """Hoy en la hora local de la plataforma (con USE_TZ=False no se puede usar `timezone.localdate`)."""
    return md._dia(timezone.now())


def _resultado(filas=None, estado='completo', motivo='', llamadas=0, **extra):
    return {'filas': filas or [], 'estado': estado, 'motivo': motivo, 'llamadas': llamadas, **extra}


def _entero(valor):
    if isinstance(valor, bool) or valor is None or valor == '':
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _decimal(valor):
    if valor is None or valor == '':
        return None
    try:
        return Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return None


def _fecha_graph(texto):
    try:
        valor = datetime.strptime((texto or '').strip(), '%Y-%m-%dT%H:%M:%S%z')
    except (TypeError, ValueError, AttributeError):
        return None
    return valor if settings.USE_TZ else timezone.make_naive(valor, timezone.get_current_timezone())


def _fecha_unix(segundos):
    try:
        valor = datetime.fromtimestamp(int(segundos), tz=zona.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return valor if settings.USE_TZ else timezone.make_naive(valor, timezone.get_current_timezone())


def _reciente(publicada_en, hoy):
    return publicada_en is None or md._dia(publicada_en) >= hoy - timedelta(days=DIAS_PUBLICACION)


def _metricas_insights(objeto):
    """{métrica: primer valor} del bloque `insights` de un objeto de Graph."""
    from meta.instagram import MessengerService
    return MessengerService._metricas_de(objeto)


class CandadoPerdido(Exception):
    """El latido no pudo renovar el candado de la tarea: otra corrida puede tenerlo; no se escribe más."""


class Frenado(Exception):
    """Un lector dejó de llamar porque saltó el freno de Meta o la cuota de YouTube llegó al aviso."""


def _freno_de_meta(freno):
    def revisar():
        if freno is not None and freno.is_set():
            raise Frenado()
    return revisar


def _aviso_de_cuota():
    from youtube import cuota
    if cuota.uso()['nivel'] != 'ok':
        raise Frenado()


def _contar(objeto, nombre_metodo, antes=None):
    """Envuelve el método de llamadas de un servicio para contar cuántas veces se usó (`contador['n']`). `antes()` se
    revisa antes de cada llamada y puede lanzar `Frenado` para que no se llame."""
    contador = {'n': 0}
    original = getattr(objeto, nombre_metodo)

    def contado(*args, **kwargs):
        if antes is not None:
            antes()
        contador['n'] += 1
        return original(*args, **kwargs)

    setattr(objeto, nombre_metodo, contado)
    return contador


def _fallo_graph(red, error, llamadas):
    """Estado de una cuenta de Meta cuyo pedido principal falló. Nunca el texto crudo de Graph."""
    from .services_ads import es_limite_de_meta
    codigo = error.get('code') if isinstance(error, dict) else None
    if codigo == CODIGO_TOKEN:
        from meta.errores_token import texto_error_token
        return _resultado(estado='sin_conexion', motivo=texto_error_token(error), llamadas=llamadas)
    if codigo in CODIGOS_SIN_PERMISO:
        return _resultado(estado='sin_permiso', motivo=MOTIVO_PERMISO.get(red, MOTIVO_RECHAZO), llamadas=llamadas)
    if es_limite_de_meta(codigo):
        return _resultado(estado='parcial', motivo=MOTIVO_FRENO, llamadas=llamadas, freno=True)
    if codigo is None:
        return _resultado(estado='error', motivo=MOTIVO_SIN_RESPUESTA, llamadas=llamadas)
    return _resultado(estado='error', motivo=MOTIVO_RECHAZO, llamadas=llamadas)


def _fallo_oauth(red, error, llamadas):
    if getattr(error, 'reconectar', False):
        return _resultado(estado='sin_conexion', motivo=MOTIVO_VENCIDA, llamadas=llamadas)
    if str(getattr(error, 'motivo', '')).startswith('scope'):
        return _resultado(estado='sin_permiso', motivo=MOTIVO_PERMISO.get(red, MOTIVO_RECHAZO), llamadas=llamadas)
    return _resultado(estado='error', motivo=MOTIVO_RECHAZO, llamadas=llamadas)


def _fila(publicacion_id, tipo='', publicada_en=None, texto='', enlace='', miniatura='', faltan=(), **metricas):
    return {'publicacion_id': str(publicacion_id)[:150], 'tipo': (tipo or '')[:20], 'publicada_en': publicada_en,
            'texto_corto': ' '.join(str(texto or '').split())[:200], 'enlace': (enlace or '')[:500],
            'miniatura': (miniatura or '')[:500], 'faltan': list(faltan), 'texto': str(texto or ''),
            'miniatura_completa': str(miniatura or ''),
            **{clave: metricas.get(clave) for clave in md.METRICAS_PUBLICACION}}


def _insights_ig_por_metrica(servicio, config, ids, insights):
    """Plan B cuando Meta rechaza el pedido conjunto de métricas (código 100, una métrica no vale para algún tipo de
    publicación de la tanda): pide cada métrica por separado y suma lo que llegue a `insights`. Devuelve los nombres de
    las métricas que Meta volvió a rechazar. Un pedido por métrica (hoy 4) por tanda de 50."""
    rechazadas = set()
    for nombre, _clave in METRICAS_INSIGHTS_IG:
        r = servicio._graph_request('get', '', config, timeout=20, params={
            'ids': ','.join(ids), 'fields': f'insights.metric({nombre}){{name,values}}'})
        if not r.get('success'):
            rechazadas.add(nombre)
            continue
        for medio_id, objeto in (r.get('data') or {}).items():
            if isinstance(objeto, dict):
                insights.setdefault(medio_id, {}).update(_metricas_insights(objeto))
    return rechazadas


def leer_instagram(servicio, session_id, config, hoy, freno=None):
    """Publicaciones de Instagram con me gusta y comentarios (`instagram_basic`) y, con `instagram_manage_insights`,
    vistas, alcance, guardados y compartidos (`GET /?ids=...&fields=insights.metric(...)`, tandas de 50)."""
    contador = {'n': 0}
    try:
        contador = _contar(servicio, '_graph_request', antes=_freno_de_meta(freno))
        res = servicio.listar_publicaciones(session_id, limite=LIMITE_PUBLICACIONES, campos_extra=('media_product_type',))
        if not res.get('success'):
            return _fallo_graph('instagram', res.get('error'), contador['n'])
        medios = []
        for medio in res.get('publicaciones') or []:
            if isinstance(medio, dict) and medio.get('id'):
                publicada = _fecha_graph(medio.get('timestamp'))
                if _reciente(publicada, hoy):
                    medios.append((medio, publicada))
        ids = [str(medio['id']) for medio, _ in medios]
        insights, faltan, estado, motivo, freno_nuevo = {}, [], 'completo', '', False
        metricas = ','.join(nombre for nombre, _ in METRICAS_INSIGHTS_IG)
        for inicio in range(0, len(ids), 50):
            r = servicio._graph_request('get', '', config, timeout=20, params={
                'ids': ','.join(ids[inicio:inicio + 50]), 'fields': f'insights.metric({metricas}){{name,values}}'})
            if r.get('success'):
                for medio_id, objeto in (r.get('data') or {}).items():
                    if isinstance(objeto, dict):
                        insights[medio_id] = _metricas_insights(objeto)
                continue
            codigo = r.get('error', {}).get('code') if isinstance(r.get('error'), dict) else None
            if codigo in CODIGOS_SIN_PERMISO:
                faltan = [clave for _, clave in METRICAS_INSIGHTS_IG]
                estado, motivo = 'sin_permiso', MOTIVO_PERMISO['instagram']
            elif codigo == CODIGO_PARAMETRO_INVALIDO:
                rechazadas = _insights_ig_por_metrica(servicio, config, ids[inicio:inicio + 50], insights)
                faltan = sorted(set(faltan) | {clave for nombre, clave in METRICAS_INSIGHTS_IG if nombre in rechazadas})
                if rechazadas:
                    estado = 'parcial'
                    motivo = 'Instagram no entrega algunas métricas para este tipo de publicación.'
                continue
            else:
                error = r.get('error') if isinstance(r.get('error'), dict) else {}
                logger.warning('Instagram no entregó las métricas de %s publicaciones: código %s, subcódigo %s',
                               len(ids[inicio:inicio + 50]), error.get('code'), error.get('error_subcode'))
                fallo = _fallo_graph('instagram', r.get('error'), 0)
                freno_nuevo = bool(fallo.get('freno'))
                estado = 'parcial'
                motivo = fallo['motivo'] if freno_nuevo else 'Instagram no entregó las métricas de algunas publicaciones.'
            break
        filas = []
        for medio, publicada in medios:
            datos = insights.get(str(medio['id'])) or {}
            filas.append(_fila(
                medio['id'], tipo=str(medio.get('media_product_type') or medio.get('media_type') or '').lower(),
                publicada_en=publicada, texto=medio.get('caption'), enlace=medio.get('permalink'),
                miniatura=medio.get('thumbnail_url') or medio.get('media_url'), faltan=faltan,
                me_gusta=_entero(medio.get('like_count')), comentarios=_entero(medio.get('comments_count')),
                **{clave: _entero(datos.get(nombre)) for nombre, clave in METRICAS_INSIGHTS_IG}))
        return _resultado(filas, estado, motivo, contador['n'], freno=freno_nuevo)
    except Frenado:
        return _resultado(estado='parcial', motivo=MOTIVO_FRENO, llamadas=contador['n'])
    except Exception as ex:
        logger.warning('Lector de Instagram falló (%s)', type(ex).__name__)
        return _resultado(estado='error', motivo=MOTIVO_RECHAZO, llamadas=contador['n'])


def leer_facebook(servicio, session_id, config, hoy, freno=None):
    """Publicaciones del muro de la página con reacciones, comentarios y compartidos (`pages_read_engagement`) y, con
    `read_insights`, vistas y alcance (`MessengerService.listar_publicaciones`). Usa `me_gusta_crudo` y
    `comentarios_crudo`: si falta el summary queda None (la grilla pone 0)."""
    contador = {'n': 0}
    try:
        contador = _contar(servicio, '_graph_request', antes=_freno_de_meta(freno))
        res = servicio.listar_publicaciones(session_id, limite=LIMITE_PUBLICACIONES)
        if not res.get('success'):
            return _fallo_graph('facebook', res.get('error'), contador['n'])
        from .services_ads import es_limite_de_meta
        sin_permiso = res.get('codigo_metricas') in CODIGOS_SIN_PERMISO
        limite = es_limite_de_meta(res.get('codigo_metricas'))
        faltan = ['vistas', 'alcance'] if sin_permiso else []
        filas = []
        for post in res.get('publicaciones') or []:
            publicada = _fecha_graph(post.get('timestamp'))
            if not post.get('id') or not _reciente(publicada, hoy):
                continue
            filas.append(_fila(post['id'], tipo='publicacion', publicada_en=publicada, texto=post.get('caption'),
                               enlace=post.get('permalink'), miniatura=post.get('thumbnail_url'), faltan=faltan,
                               me_gusta=_entero(post.get('me_gusta_crudo')), comentarios=_entero(post.get('comentarios_crudo')),
                               compartidos=_entero(post.get('shares_count')), vistas=_entero(post.get('vistas')),
                               alcance=_entero(post.get('alcance'))))
        if sin_permiso:
            return _resultado(filas, 'sin_permiso', MOTIVO_PERMISO['facebook'], contador['n'])
        if limite:
            return _resultado(filas, 'parcial', MOTIVO_FRENO, contador['n'], freno=True)
        return _resultado(filas, 'completo', '', contador['n'])
    except Frenado:
        return _resultado(estado='parcial', motivo=MOTIVO_FRENO, llamadas=contador['n'])
    except Exception as ex:
        logger.warning('Lector de Facebook falló (%s)', type(ex).__name__)
        return _resultado(estado='error', motivo=MOTIVO_RECHAZO, llamadas=contador['n'])


def leer_tiktok(cliente, hoy):
    """Videos de TikTok (`video.list`, hasta `PAGINAS_TIKTOK` páginas de 20) con vistas, me gusta, comentarios y
    compartidos tal como llegan (`crudos=True`: lo que TikTok no manda queda en None y en `faltan`). Sin alcance."""
    from .cuentas_oauth import ErrorRed
    filas, llamadas, cursor = [], 0, None
    try:
        for _ in range(PAGINAS_TIKTOK):
            pagina = cliente.videos(cursor=cursor, crudos=True)
            llamadas += 1
            viejo = False
            for video in pagina.get('videos') or []:
                publicada = _fecha_unix(video.get('fecha'))
                if not _reciente(publicada, hoy):
                    viejo = True
                    continue
                cifras = {clave: _entero(video.get(clave)) for clave in METRICAS_TIKTOK}
                filas.append(_fila(video['id'], tipo='video', publicada_en=publicada, texto=video.get('titulo'),
                                   enlace=video.get('enlace'), miniatura=video.get('portada'),
                                   faltan=[clave for clave, valor in cifras.items() if valor is None], **cifras))
            if viejo or not pagina.get('hay_mas'):
                break
            cursor = pagina.get('cursor')
        return _resultado(filas, 'completo', '', llamadas)
    except ErrorRed as error:
        return _fallo_oauth('tiktok', error, llamadas) if not filas else _resultado(filas, 'parcial', MOTIVO_RECHAZO, llamadas)
    except Exception as ex:
        logger.warning('Lector de TikTok falló (%s)', type(ex).__name__)
        return _resultado(estado='error', motivo=MOTIVO_RECHAZO, llamadas=llamadas)


def leer_youtube(servicio, hoy):
    """Videos del canal con vistas, me gusta y comentarios (YouTube Data API, `videos.list` con `statistics`). Para
    antes de cada llamada si la cuota compartida llegó al aviso (80 %); `quotaExceeded` y parecidos quedan `parcial`.
    El texto lleva título y descripción: el historial guardado los reemplaza con esta lectura (refresco de 30 días,
    `youtube/retencion.py`), y una lectura completa cuenta como comprobación de la autorización del canal.
    La historia por día (YouTube Analytics) llega con el permiso `yt-analytics.readonly` (lote P1c)."""
    from youtube.cuota import CuotaAgotada
    from youtube.servicio import MOTIVOS_CUOTA
    from .cuentas_oauth import ErrorRed
    contador = {'n': 0}
    try:
        contador = _contar(servicio, '_get', antes=_aviso_de_cuota)
        filas = []
        for video in servicio.videos(limite=LIMITE_PUBLICACIONES):
            if not isinstance(video, dict) or not video.get('id'):
                continue
            snippet = video.get('snippet') or {}
            estadisticas = video.get('statistics') or {}
            publicada = _fecha_graph((snippet.get('publishedAt') or '').replace('Z', '+0000'))
            if not _reciente(publicada, hoy):
                continue
            texto = '\n\n'.join(parte for parte in (str(snippet.get('title') or ''), str(snippet.get('description') or ''))
                                if parte)
            filas.append(_fila(video['id'], tipo='video', publicada_en=publicada, texto=texto,
                               enlace=f"https://www.youtube.com/watch?v={video['id']}",
                               vistas=_entero(estadisticas.get('viewCount')), me_gusta=_entero(estadisticas.get('likeCount')),
                               comentarios=_entero(estadisticas.get('commentCount'))))
        return _resultado(filas, 'completo', '', contador['n'])
    except (CuotaAgotada, Frenado):
        return _resultado(estado='parcial', motivo=MOTIVO_CUOTA, llamadas=contador['n'])
    except ErrorRed as error:
        if getattr(error, 'motivo', '') in MOTIVOS_CUOTA:
            return _resultado(estado='parcial', motivo=MOTIVO_CUOTA, llamadas=contador['n'])
        return _fallo_oauth('youtube', error, contador['n'])
    except Exception as ex:
        logger.warning('Lector de YouTube falló (%s)', type(ex).__name__)
        return _resultado(estado='error', motivo=MOTIVO_RECHAZO, llamadas=contador['n'])


def leer_linkedin(servicio, hoy):
    """Publicaciones de la página con reacciones y comentarios (`socialMetadata`). Un 401 (reconectar) queda
    `sin_conexion`. Las estadísticas por día de LinkedIn quedan para cuando se confirme su permiso."""
    from types import SimpleNamespace
    contador = {'n': 0}
    try:
        contador = _contar(servicio, '_llamar')
        res = servicio.listar_publicaciones(limite=LIMITE_PUBLICACIONES)
        if not res.get('success'):
            error = SimpleNamespace(reconectar=bool(res.get('reconectar')), motivo=str(res.get('motivo') or ''))
            return _fallo_oauth('linkedin', error, contador['n'])
        filas = []
        for post in res.get('publicaciones') or []:
            publicada = _fecha_graph(post.get('timestamp'))
            if not post.get('id') or not _reciente(publicada, hoy):
                continue
            filas.append(_fila(post['id'], tipo='publicacion', publicada_en=publicada, texto=post.get('caption'),
                               enlace=post.get('permalink'), me_gusta=_entero(post.get('like_count')),
                               comentarios=_entero(post.get('comments_count'))))
        return _resultado(filas, 'completo', '', contador['n'])
    except Exception as ex:
        logger.warning('Lector de LinkedIn falló (%s)', type(ex).__name__)
        return _resultado(estado='error', motivo=MOTIVO_RECHAZO, llamadas=contador['n'])


def fila_de_anuncio(fila):
    """Campos de `MetricaAnuncioDia` desde una fila de insights de la Marketing API (sin datos de personas)."""
    from .services_ads import ACCION_CHATS, ACCIONES_COMPRA, valor_accion
    chats = valor_accion(fila.get('actions'), ACCION_CHATS)
    compras = valor_accion(fila.get('action_values'), ACCIONES_COMPRA)
    acciones = {}
    for accion in fila.get('actions') or []:
        if isinstance(accion, dict) and accion.get('action_type') in ACCIONES_GUARDADAS:
            acciones[accion['action_type']] = str(accion.get('value') or '')[:20]
    return {
        'campana_id': str(fila.get('campaign_id') or '')[:100], 'campana_nombre': str(fila.get('campaign_name') or '')[:300],
        'conjunto_id': str(fila.get('adset_id') or '')[:100], 'conjunto_nombre': str(fila.get('adset_name') or '')[:300],
        'anuncio_nombre': str(fila.get('ad_name') or '')[:300], 'moneda': str(fila.get('account_currency') or '')[:8],
        'gasto': _decimal(fila.get('spend')) or Decimal('0'), 'impresiones': _entero(fila.get('impressions')),
        'alcance': _entero(fila.get('reach')), 'clics': _entero(fila.get('clicks')),
        'frecuencia': _decimal(fila.get('frequency')), 'chats_meta': None if chats is None else int(chats),
        'valor_compras_meta': None if compras is None else _decimal(compras), 'acciones': acciones,
        'atribucion': 'ads_manager',
    }


def leer_pauta(servicio, desde, hasta, freno=None):
    """Insights por anuncio y día de la cuenta publicitaria (`ads_read`), consultas de hasta `DIAS_POR_CONSULTA` días.
    Revisa el freno de Meta antes de cada llamada (también entre páginas)."""
    from .services_ads import CODIGOS_SIN_PERMISO as SIN_PERMISO_ADS, CODIGO_TOKEN_VENCIDO, TOPE_USO
    filas, estado, motivo, freno_nuevo = [], 'completo', '', False
    contador = {'n': 0}
    try:
        contador = _contar(servicio, '_get', antes=_freno_de_meta(freno))
        inicio = desde
        while inicio <= hasta:
            fin = min(hasta, inicio + timedelta(days=DIAS_POR_CONSULTA - 1))
            res = servicio.insights(time_range={'since': inicio.isoformat(), 'until': fin.isoformat()}, time_increment=1)
            if res.get('error'):
                freno_nuevo = bool(res.get('limite'))
                if res.get('codigo') in SIN_PERMISO_ADS and not filas:
                    return _resultado(estado='sin_permiso', motivo=MOTIVO_PERMISO['meta'], llamadas=contador['n'])
                if res.get('codigo') == CODIGO_TOKEN_VENCIDO and not filas:
                    return _resultado(estado='sin_conexion', motivo=MOTIVO_VENCIDA, llamadas=contador['n'])
                estado, motivo = ('parcial' if filas or freno_nuevo else 'error'), res.get('motivo') or MOTIVO_RECHAZO
                break
            filas.extend(res.get('rows') or [])
            if res.get('parcial'):
                estado, motivo = 'parcial', res.get('motivo') or ''
                freno_nuevo = (res.get('uso') or {}).get('porcentaje', 0) >= TOPE_USO
                break
            if (res.get('uso') or {}).get('porcentaje', 0) >= TOPE_USO:
                freno_nuevo = True
                if fin < hasta:
                    estado, motivo = 'parcial', MOTIVO_FRENO
                    break
            inicio = fin + timedelta(days=1)
        return _resultado(filas, estado, motivo, contador['n'], freno=freno_nuevo, desde=desde, hasta=hasta)
    except Frenado:
        return _resultado(filas, 'parcial', MOTIVO_FRENO, contador['n'], desde=desde, hasta=hasta)
    except Exception as ex:
        logger.warning('Lector de pauta falló (%s)', type(ex).__name__)
        return _resultado(filas, 'parcial' if filas else 'error', MOTIVO_RECHAZO, contador['n'], desde=desde, hasta=hasta)


def _normalizar_act(valor):
    from .services_ads import _normalizar_account_id
    return _normalizar_account_id(valor or '')


ESTADOS_QUE_CAMBIAN_DUENA = ('sin_permiso', 'sin_conexion')


def duenas_de_cuentas_publicitarias(sesiones):
    """{act_: sesión dueña}, con una regla "pegajosa" que rota si la dueña deja de servir:

    - Candidatas: las sesiones activas de WhatsApp API cuyo `ConfigMeta` tiene ese `act_` y puede leerlo
      (`MetaAdsService.configurado`: cuenta y token), en orden de id. Una sesión sin token no es candidata (y su `act_`
      no tiene fila si no hay otra).
    - La dueña sale del ÚLTIMO INTENTO de pauta: entre las candidatas, la que tiene la `MetricaCuentaDia` de pauta con
      `capturado_en` más reciente (cada intento escribe una, también el que falla: `guardar_pauta`). Si ese intento quedó
      en `sin_permiso` o `sin_conexion`, pasa a la siguiente candidata por id, dando la vuelta: así se prueba una por
      noche hasta encontrar una que sirva, y ahí queda fija.
    - Si nunca hubo un intento, gana la de menor id. No se cuenta cuántas sesiones tiene cada usuario: sumar sesiones con
      el mismo `act_` no cambia la dueña. No se prefiere una cuenta "validada": no queda guardado si `probar_conexion`
      funcionó y probar cada candidata costaría una llamada a Meta por corrida.
    """
    from .models import MetricaCuentaDia
    from .services_ads import MetaAdsService
    candidatas = {}
    for sesion in sorted(sesiones, key=lambda s: s.pk):
        config = getattr(sesion, 'config_meta', None)
        act = _normalizar_act(getattr(config, 'ad_account_id', ''))
        if act and config is not None and MetaAdsService(config).configurado:
            candidatas.setdefault(act, []).append(sesion)
    duenas = {}
    for act, lista in candidatas.items():
        ids = [sesion.pk for sesion in lista]
        ultimo = (MetricaCuentaDia.objects.filter(sesion_id__in=ids, fuente='pauta', capturado_en__isnull=False)
                  .order_by('-capturado_en', '-id').values_list('sesion_id', 'estado').first())
        if ultimo is None:
            duenas[act] = lista[0]
            continue
        posicion = ids.index(ultimo[0])
        if ultimo[1] in ESTADOS_QUE_CAMBIAN_DUENA:
            posicion = (posicion + 1) % len(lista)
        duenas[act] = lista[posicion]
    return duenas


def cuentas_organicas(cuentas=None):
    """Cuentas activas de las redes con publicaciones. TikTok, YouTube y LinkedIn solo si están conectadas por OAuth
    (una cuenta de TikTok solo de mensajes no tiene videos que leer)."""
    from .models import SesionWhatsApp
    filas = (SesionWhatsApp.objects.filter(status=True, activo=True, proveedor__in=list(REDES_ORGANICAS))
             .exclude(proveedor__in=['tiktok', 'youtube', 'linkedin'], config_oauth__isnull=True).order_by('id'))
    if cuentas:
        filas = filas.filter(pk__in=cuentas)
    return list(filas)


def cuentas_de_pauta(cuentas=None):
    """[(act_, sesión dueña)] de las cuentas publicitarias. Con `cuentas`, solo las de esas sesiones si son las dueñas."""
    from .models import SesionWhatsApp
    sesiones = list(SesionWhatsApp.objects.filter(status=True, activo=True, proveedor='meta')
                    .select_related('config_meta').order_by('id'))
    duenas = duenas_de_cuentas_publicitarias(sesiones)
    return [(act, sesion) for act, sesion in sorted(duenas.items(), key=lambda par: par[1].pk)
            if not cuentas or sesion.pk in cuentas]


def _preparar_organica(sesion, hoy, freno=None):
    """(red, función sin argumentos que lee) o (red, resultado ya decidido). Corre en el hilo principal."""
    from . import publicaciones_unificadas as pub
    from .cuentas_oauth import ErrorRed, token_vigente
    red = REDES_ORGANICAS[sesion.proveedor]
    try:
        if red in ('instagram', 'facebook'):
            config = pub.configuraciones([sesion]).get(sesion.pk)
            if config is None:
                return red, _resultado(estado='sin_conexion', motivo=MOTIVO_VENCIDA)
            servicio = pub._servicio(red, config)
            lector = leer_instagram if red == 'instagram' else leer_facebook
            return red, lambda: lector(servicio, sesion.session_id, config, hoy, freno)
        config = getattr(sesion, 'config_oauth', None)
        if config is None or getattr(config, 'red', red) != red:
            return red, _resultado(estado='sin_conexion', motivo=MOTIVO_VENCIDA)
        token_vigente(config)
        if red == 'tiktok':
            from tiktok.api_contenido import ClienteTikTok
            cliente = ClienteTikTok(config)
            return red, lambda: leer_tiktok(cliente, hoy)
        from .cuentas_oauth import modulo
        servicio = modulo(red, 'servicio').Servicio(config)
        return red, (lambda: leer_youtube(servicio, hoy)) if red == 'youtube' else (lambda: leer_linkedin(servicio, hoy))
    except ErrorRed as error:
        return red, _fallo_oauth(red, error, 0)
    except Exception as ex:
        logger.warning('No se pudo preparar la cuenta %s (%s)', sesion.pk, type(ex).__name__)
        return red, _resultado(estado='error', motivo=MOTIVO_RECHAZO)


def _no_degrada(actual, nuevo_estado):
    """True si se puede escribir `nuevo_estado` sobre el día `actual` (un día completo no baja de calidad)."""
    return actual is None or actual.estado != 'completo' or nuevo_estado == 'completo'


def _combinar_foto(existente, fila):
    """Valores de la foto de hoy: los nuevos, sin cambiar un valor ya conocido por None ni un texto por vacío."""
    valores = {clave: valor for clave, valor in fila.items() if clave not in ('publicacion_id', 'texto', 'miniatura_completa')}
    if existente is None:
        return valores
    for clave in md.METRICAS_PUBLICACION:
        if valores.get(clave) is None:
            valores[clave] = getattr(existente, clave)
    for clave in CAMPOS_DE_TEXTO:
        if not valores.get(clave):
            valores[clave] = getattr(existente, clave)
    if valores.get('publicada_en') is None:
        valores['publicada_en'] = existente.publicada_en
    faltan = list(dict.fromkeys(list(valores.get('faltan') or []) + list(existente.faltan or [])))
    valores['faltan'] = [metrica for metrica in faltan if valores.get(metrica) is None]
    return valores


def guardar_organico(sesion, red, resultado, hoy):
    """Fotos de las publicaciones (combinadas con la de hoy si ya había) y el día de la cuenta, calculado con todas las
    fotos de hoy. Un día `completo` no baja de estado. Las mismas publicaciones quedan también en el historial guardado
    (`historial_publicaciones.guardar_desde_colector`: cifras de hoy, texto completo si no había)."""
    from .historial_publicaciones import guardar_desde_colector
    from .models import MetricaCuentaDia, MetricaPublicacionDia
    ahora = timezone.now()
    with transaction.atomic():
        guardar_desde_colector(sesion, red, resultado['filas'], ahora)
        for fila in resultado['filas']:
            existente = MetricaPublicacionDia.objects.filter(
                sesion=sesion, red=red, publicacion_id=fila['publicacion_id'], fecha=hoy).first()
            MetricaPublicacionDia.objects.update_or_create(
                sesion=sesion, red=red, publicacion_id=fila['publicacion_id'], fecha=hoy,
                defaults=_combinar_foto(existente, fila))
        de_hoy = list(MetricaPublicacionDia.objects.filter(sesion=sesion, red=red, fecha=hoy))
        anteriores = {}
        for foto in (MetricaPublicacionDia.objects.filter(sesion=sesion, red=red, fecha__lt=hoy,
                                                          publicacion_id__in=[f.publicacion_id for f in de_hoy])
                     .order_by('publicacion_id', '-fecha')):
            anteriores.setdefault(foto.publicacion_id, foto)
        del_dia = []
        for foto in de_hoy:
            fotos = [(hoy, {clave: getattr(foto, clave) for clave in md.METRICAS_PUBLICACION})]
            anterior = anteriores.get(foto.publicacion_id)
            if anterior is not None:
                fotos.append((anterior.fecha, {clave: getattr(anterior, clave) for clave in md.METRICAS_PUBLICACION}))
            del_dia.append(md.diferencias(fotos, publicada_en=foto.publicada_en)[-1]['valores'])
        totales = md.sumar(del_dia)
        actual = MetricaCuentaDia.objects.filter(sesion=sesion, fuente='organico', fecha=hoy).first()
        defaults = {'red': red, **{clave: totales[clave] for clave in ('me_gusta', 'comentarios', 'compartidos', 'vistas', 'alcance')},
                    'llamadas': min(32767, int(resultado['llamadas'] or 0) + (actual.llamadas if actual else 0)),
                    'origen': 'foto', 'capturado_en': ahora}
        if _no_degrada(actual, resultado['estado']):
            defaults['estado'] = resultado['estado']
            defaults['motivo'] = (resultado['motivo'] or MOTIVO_RED_PUBLICACIONES.get(red, ''))[:300]
        fila, _ = MetricaCuentaDia.objects.update_or_create(sesion=sesion, fuente='organico', fecha=hoy, defaults=defaults)
        if red == 'youtube' and resultado['estado'] == 'completo':
            from .models import ConfigOAuthRed
            ConfigOAuthRed.objects.filter(sesion=sesion).update(ultima_sincronizacion=ahora)
        return fila


CERO_DE_ANUNCIO = {'gasto': Decimal('0'), 'impresiones': 0, 'alcance': 0, 'clics': 0, 'frecuencia': None, 'chats_meta': 0,
                   'valor_compras_meta': None, 'acciones': {}}


def _combinar_anuncio(existente, campos, completo=False):
    """Un valor que no llegó conserva el guardado. Con la consulta completa, acciones vacías ({}) son la verdad: no se
    reemplazan por las viejas."""
    if existente is None:
        return campos
    for clave, valor in list(campos.items()):
        if clave == 'acciones' and completo:
            continue
        if valor is None or valor == '' or valor == {}:
            campos[clave] = getattr(existente, clave)
    return campos


def guardar_pauta(sesion, act, resultado):
    """Una fila por anuncio y día (combinada: un valor conocido no pasa a None) y el día de la cuenta. Con la consulta
    completa del rango, Meta es la verdad: un anuncio o día del rango que ya no vuelve queda en cero (`CERO_DE_ANUNCIO`:
    gasto, impresiones, alcance, clics y chats en 0, frecuencia y valor de compras en None, sin acciones; Meta no devuelve
    filas sin entrega) y todos los días del rango se recalculan con la suma de las filas guardadas. Con una consulta
    parcial solo se reescriben los días que trajeron filas. Un intento que falla sin filas deja su marca en el día de
    hoy (`hasta` + 1, que la pauta todavía no cubre): así no pisa un día completo y la regla de la dueña ve el fallo. Un
    día `completo` no baja de estado y un gasto conocido nunca pasa a None."""
    from .models import MetricaAnuncioDia, MetricaCuentaDia
    ahora = timezone.now()
    dias_con_filas, vistos = set(), set()
    completo = resultado['estado'] == 'completo'
    with transaction.atomic():
        for fila in resultado['filas']:
            if not fila.get('ad_id') or not fila.get('date_start'):
                continue
            fecha = datetime.strptime(fila['date_start'], '%Y-%m-%d').date()
            anuncio = str(fila['ad_id'])[:100]
            existente = MetricaAnuncioDia.objects.filter(cuenta_publicitaria=act, anuncio_id=anuncio, fecha=fecha).first()
            campos = _combinar_anuncio(existente, fila_de_anuncio(fila), completo)
            MetricaAnuncioDia.objects.update_or_create(cuenta_publicitaria=act, anuncio_id=anuncio, fecha=fecha,
                                                       defaults={**campos, 'sesion': sesion, 'capturado_en': ahora})
            dias_con_filas.add(fecha)
            vistos.add((anuncio, fecha))
        desde, hasta = resultado.get('desde'), resultado.get('hasta')
        if desde is None or hasta is None:
            return
        if completo:
            for fila_vieja in MetricaAnuncioDia.objects.filter(cuenta_publicitaria=act, fecha__gte=desde, fecha__lte=hasta):
                if (fila_vieja.anuncio_id, fila_vieja.fecha) not in vistos:
                    for clave, valor in CERO_DE_ANUNCIO.items():
                        setattr(fila_vieja, clave, valor)
                    fila_vieja.capturado_en = ahora
                    fila_vieja.save(update_fields=[*CERO_DE_ANUNCIO, 'capturado_en'])
        if completo:
            dias = [desde + timedelta(days=n) for n in range((hasta - desde).days + 1)]
        elif dias_con_filas:
            dias = sorted(dias_con_filas)
        else:
            dias = [hasta + timedelta(days=1)]
        for dia in dias:
            actual = MetricaCuentaDia.objects.filter(sesion=sesion, fuente='pauta', fecha=dia).first()
            if dia in dias_con_filas or completo:
                del_dia = MetricaAnuncioDia.objects.filter(cuenta_publicitaria=act, fecha=dia)
                gasto = del_dia.aggregate(total=Sum('gasto'))['total'] or Decimal('0')
                monedas = set(del_dia.exclude(moneda='').values_list('moneda', flat=True))
                moneda = monedas.pop() if len(monedas) == 1 else ''
            else:
                gasto = actual.gasto if actual is not None and actual.gasto is not None else (Decimal('0') if completo else None)
                moneda = actual.moneda if actual is not None else ''
            defaults = {'red': 'meta', 'gasto': gasto, 'moneda': moneda, 'origen': 'diario', 'capturado_en': ahora,
                        'llamadas': min(32767, int(resultado['llamadas'] or 0))}
            if _no_degrada(actual, resultado['estado']):
                defaults['estado'] = resultado['estado']
                defaults['motivo'] = (resultado['motivo'] or '')[:300]
            elif actual is not None and actual.gasto is not None and gasto is None:
                defaults['gasto'] = actual.gasto
            MetricaCuentaDia.objects.update_or_create(sesion=sesion, fuente='pauta', fecha=dia, defaults=defaults)


class Corrida:
    """Una corrida del colector: tope de llamadas, hilos y freno de Meta compartidos entre cuentas."""

    def __init__(self, hoy=None, tope_llamadas=None, hilos=HILOS, vista_previa=False):
        self.hoy = hoy or hoy_local()
        self.tope = tope_llamadas if tope_llamadas is not None else getattr(settings, 'METRICAS_TOPE_LLAMADAS', TOPE_LLAMADAS)
        self.hilos = max(1, min(HILOS, int(hilos)))
        self.vista_previa = vista_previa
        self.usadas = 0
        self.reservadas = 0
        self.freno = threading.Event()
        self.candado = None
        self.resumen = []

    def revisar_candado(self):
        if self.candado is not None and self.candado.perdido.is_set():
            raise CandadoPerdido()

    @property
    def freno_meta(self):
        return self.freno.is_set()

    def _cabe(self, estimado):
        return self.usadas + self.reservadas + estimado <= self.tope

    def _ejecutar(self, trabajos, guardar):
        """`trabajos`: [(clave, red, estimado, lector o resultado)]. Lee en hasta `hilos` hilos y guarda en este. Un
        lector que devuelve `freno` pone el freno en el acto: los lectores de Meta que todavía no llamaron ya no llaman."""
        pendientes = []
        for clave, red, estimado, lector in trabajos:
            if self.vista_previa:
                self.resumen.append({'cuenta': clave, 'red': red, 'estado': 'vista_previa', 'llamadas_estimadas': estimado})
                continue
            self.revisar_candado()
            if isinstance(lector, dict):
                guardar(clave, red, lector)
                continue
            if red in REDES_DE_META and self.freno.is_set():
                guardar(clave, red, _resultado(estado='parcial', motivo=MOTIVO_FRENO))
                continue
            if not self._cabe(estimado):
                guardar(clave, red, _resultado(estado='parcial', motivo=MOTIVO_TOPE))
                continue
            self.reservadas += estimado
            pendientes.append((clave, red, estimado, lector))
        if not pendientes:
            return

        def correr(lector):
            try:
                resultado = lector()
                if resultado.get('freno'):
                    self.freno.set()
                return resultado
            finally:
                if self.hilos > 1:
                    connection.close()

        if self.hilos == 1:
            resultados = [(p, correr(p[3])) for p in pendientes]
        else:
            with ThreadPoolExecutor(max_workers=self.hilos) as hilos:
                futuros = [(p, hilos.submit(correr, p[3])) for p in pendientes]
                resultados = [(p, futuro.result()) for p, futuro in futuros]
        for (clave, red, estimado, _lector), resultado in resultados:
            self.reservadas -= estimado
            self.usadas += int(resultado.get('llamadas') or 0)
            self.revisar_candado()
            guardar(clave, red, resultado)

    def organico(self, cuentas=None):
        sesiones = {s.pk: s for s in cuentas_organicas(cuentas)}
        trabajos = []
        for sesion in sesiones.values():
            red = REDES_ORGANICAS[sesion.proveedor]
            if self.vista_previa:
                trabajos.append((sesion.pk, red, LLAMADAS_ESTIMADAS[red], None))
                continue
            red, lector = _preparar_organica(sesion, self.hoy, self.freno)
            trabajos.append((sesion.pk, red, LLAMADAS_ESTIMADAS[red], lector))

        def guardar(clave, red, resultado):
            guardar_organico(sesiones[clave], red, resultado, self.hoy)
            self.resumen.append({'cuenta': clave, 'red': red, 'estado': resultado['estado'], 'filas': len(resultado['filas']),
                                 'llamadas': resultado['llamadas']})

        self._ejecutar(trabajos, guardar)
        return self.resumen

    def pauta(self, cuentas=None, dias=DIAS_PAUTA):
        """Insights de los últimos `dias` días cerrados (hasta ayer) de cada cuenta publicitaria."""
        from .services_ads import MetaAdsService
        dias = max(1, min(DIAS_RELLENO_MAXIMO, int(dias)))
        hasta = self.hoy - timedelta(days=1)
        desde = hasta - timedelta(days=dias - 1)
        consultas = -(-dias // DIAS_POR_CONSULTA)
        duenas, trabajos = {}, []
        for act, sesion in cuentas_de_pauta(cuentas):
            duenas[act] = sesion
            estimado = LLAMADAS_ESTIMADAS['meta'] * consultas
            if self.vista_previa:
                trabajos.append((act, 'meta', estimado, None))
                continue
            servicio = MetaAdsService(sesion.config_meta)
            trabajos.append((act, 'meta', estimado, (lambda s=servicio: leer_pauta(s, desde, hasta, self.freno))))

        def guardar(clave, red, resultado):
            resultado.setdefault('desde', desde)
            resultado.setdefault('hasta', hasta)
            guardar_pauta(duenas[clave], clave, resultado)
            self.resumen.append({'cuenta': duenas[clave].pk, 'cuenta_publicitaria': clave, 'red': red,
                                 'estado': resultado['estado'], 'filas': len(resultado['filas']), 'llamadas': resultado['llamadas']})

        self._ejecutar(trabajos, guardar)
        return self.resumen


def retencion(hoy=None, tanda=TANDA_BORRADO, vista_previa=False, candado=None):
    """Borra de verdad (autorizado por el dueño el 2026-12-01) las fotos de más de 13 meses y el resto de más de 37,
    en tandas de `tanda` filas. YouTube suma lo de su plazo de 30 días (`youtube/retencion.py`, Developer Policies de
    YouTube): publicaciones sin refrescar, texto y miniatura de fotos viejas y los canales dados de baja o sin
    autorización comprobada, en `YouTube <clave>`. Devuelve {modelo: filas borradas (o que se borrarían)}."""
    from youtube import retencion as retencion_youtube
    from .models import MetricaAnuncioDia, MetricaCuentaDia, MetricaPublicacionDia
    hoy = hoy or hoy_local()
    limites = md.limites_de_retencion(hoy)
    borradas = {}
    for modelo, limite in ((MetricaPublicacionDia, limites['fotos']), (MetricaCuentaDia, limites['resto']),
                           (MetricaAnuncioDia, limites['resto'])):
        viejas = modelo.objects.filter(fecha__lt=limite)
        if vista_previa:
            borradas[modelo.__name__] = viejas.count()
            continue
        total = 0
        while True:
            if candado is not None and candado.perdido.is_set():
                raise CandadoPerdido()
            ids = list(viejas.order_by('id').values_list('id', flat=True)[:tanda])
            if not ids:
                break
            total += modelo.objects.filter(id__in=ids).delete()[0]
        borradas[modelo.__name__] = total
    if candado is not None and candado.perdido.is_set():
        raise CandadoPerdido()
    for clave, total in retencion_youtube.borrar_vencidos(hoy, vista_previa=vista_previa).items():
        borradas[f'YouTube {clave}'] = total
    return borradas


_LUA_SOLTAR = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"
_LUA_RENOVAR = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('expire', KEYS[1], ARGV[2]) else return 0 end"


class Candado:
    """Candado de una tarea del colector (`organico`, `pauta` o `retencion`) en `estado_compartido`.

    `tomar()` es un SET NX con TTL de `TTL_CANDADO`; mientras la tarea corre, un hilo renueva el TTL cada
    `LATIDO_CANDADO` (solo si el candado sigue siendo nuestro) y `soltar()` lo borra solo si sigue guardando nuestro
    token, con un script Lua atómico en Redis (mismo patrón que `agents_ai/memoria/rag_conversaciones.py`). Si Redis no
    responde, `estado_compartido` cae a la caché local y se compara y borra con su API."""

    def __init__(self, tarea, ttl=TTL_CANDADO, latido=LATIDO_CANDADO):
        self.clave = f'{CLAVE_CANDADO}:{tarea}'
        self.ttl, self.latido = ttl, latido
        self.token = None
        self._parar = threading.Event()
        self.perdido = threading.Event()
        self._hilo = None

    def _lua(self, script, *argumentos):
        return estado_compartido._conexion().eval(script, 1, estado_compartido.PREFIJO + self.clave,
                                                  json.dumps(self.token), *argumentos)

    def tomar(self):
        token = f'{time.time():.6f}:{threading.get_ident()}'
        if not estado_compartido.add(self.clave, token, ttl=self.ttl):
            return False
        self.token = token
        self._hilo = threading.Thread(target=self._latir, daemon=True)
        self._hilo.start()
        return True

    def renovar(self):
        try:
            return bool(self._lua(_LUA_RENOVAR, self.ttl))
        except Exception:
            if estado_compartido.get(self.clave) == self.token:
                estado_compartido.set(self.clave, self.token, ttl=self.ttl)
                return True
            return False

    def _latir(self):
        while not self._parar.wait(self.latido):
            if not self.renovar():
                logger.warning('El candado %s ya no es de esta corrida: la tarea corta antes de la próxima escritura', self.clave)
                self.perdido.set()
                return

    def soltar(self):
        self._parar.set()
        if self.token is None:
            return
        try:
            self._lua(_LUA_SOLTAR)
        except Exception:
            if estado_compartido.get(self.clave) == self.token:
                estado_compartido.delete(self.clave)
        self.token = None
