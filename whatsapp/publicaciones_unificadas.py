"""Publicaciones de todas las redes en un solo lugar, con la misma idea que la bandeja única.

`/publicaciones/<red>/<segmento>/` (`whatsapp/view_publicaciones_unificadas.py`): `todas` mezcla las redes
que el rol abre; `instagram` o `facebook` muestran una sola. Los segmentos agrupan por tipo de contenido
(Publicaciones, Reels, Videos, Historias) según lo que entrega Graph (`clasificar`).

Las publicaciones no se guardan en la base: se piden en vivo a Graph API por cuenta, con el mismo
`listar_publicaciones` de la pantalla por red (las `LIMITE_POR_CUENTA` más recientes de cada cuenta;
Instagram con `media_product_type` además), quedan `TTL_CACHE` segundos en Redis por cuenta
(`estado_compartido`, la ven todos los procesos) y se ordenan por fecha en memoria. Las cuentas que no están
en caché se piden en paralelo (`HILOS`) con su configuración ya cargada, así los hilos no tocan la base, y
la página espera como mucho `PLAZO_SEG`: lo que llega tarde queda en caché para la próxima carga. Los
comentarios del CRM y las reglas de cada publicación salen de una consulta agrupada cada uno, nunca de una
consulta por publicación. La tarjeta abre la ventana "Publicación y comentarios" (`whatsapp/comentarios_publicacion.py`)
sin salir de la pantalla y la fila de segmentos enlaza la lista de comentarios (`segmento_comentarios`).

Permisos (regla B1 de la bandeja): cada red la concede su pantalla por red de siempre
(`/instagram/publicaciones/`, `/facebook/publicaciones/`, `/youtube/publicaciones/`, `/linkedin/publicaciones/`),
evaluada con `bandeja.con_guardia`; la entrada `/publicaciones/` solo abre el menú y la raíz. Cuentas: las de
esa pantalla (`sesiones_vista_completa`: dueño, supervisor o superusuario). TikTok no tiene pantalla de
publicaciones, así que no aparece. YouTube y LinkedIn (cuentas por OAuth, `whatsapp/cuentas_oauth.py`) usan
sus servicios (`youtube/servicio.py`, `linkedin/servicio.py`) con el mismo contrato de `listar_publicaciones`;
su token se renueva en el hilo de la petición, antes de los hilos de consulta.
Ver .ai/docs/instagram_comentarios.md § Publicaciones en un solo lugar.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from urllib.parse import urlencode

from django.conf import settings
from django.db import connection
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.translation import gettext

from . import bandeja, estado_compartido, historias_sociales

logger = logging.getLogger(__name__)

PREFIJO = '/publicaciones/'
TODAS = bandeja.TODAS
REDES = ('instagram', 'facebook', 'youtube', 'linkedin')
REDES_OAUTH = ('youtube', 'linkedin')
REDES_PROXIMAS = ()
NOMBRE_RED = {**bandeja.NOMBRE_RED, 'youtube': 'YouTube', 'linkedin': 'LinkedIn'}
ICONO_RED = {**bandeja.ICONO_RED, 'youtube': 'fab fa-youtube', 'linkedin': 'fab fa-linkedin'}
PROVEEDOR_DE_RED = {'instagram': 'instagram', 'facebook': 'messenger', 'youtube': 'youtube', 'linkedin': 'linkedin'}
RED_DE_PROVEEDOR = {proveedor: red for red, proveedor in PROVEEDOR_DE_RED.items()}
CONFIG_DE_RED = {'instagram': 'config_instagram', 'facebook': 'config_messenger', 'youtube': 'config_oauth',
                 'linkedin': 'config_oauth'}
CAMPOS_EXTRA = {'instagram': ('media_product_type',), 'facebook': (), 'youtube': (), 'linkedin': ()}

SEGMENTOS = {
    'publicaciones': ('Publicaciones', 'fa fa-images'),
    'reels': ('Reels', 'fa fa-film'),
    'videos': ('Videos', 'fa fa-video'),
    'historias': ('Historias', 'fa fa-clock'),
}
SEGMENTO_POR_DEFECTO = 'publicaciones'
SEGMENTOS_DE_RED = {'instagram': ('publicaciones', 'reels', 'videos', 'historias'),
                    'facebook': ('publicaciones', 'reels', 'videos', 'historias'),
                    'youtube': ('reels', 'videos'), 'linkedin': ('publicaciones', 'videos')}
SEGMENTOS_PREVISTOS = {}
FORMATOS = {
    'imagen': ('Imagen', 'fa fa-image'),
    'carrusel': ('Carrusel', 'fa fa-images'),
    'reel': ('Reel', 'fa fa-film'),
    'short': ('Short', 'fa fa-film'),
    'video': ('Video', 'fa fa-video'),
    'texto': ('Texto', 'fa fa-align-left'),
}
SINGULAR = {'publicaciones': 'publicación', 'reels': 'reel', 'videos': 'video', 'historias': 'historia'}
TEXTO_HISTORIAS = ('Instagram y Facebook entregan cada historia solo durante 24 horas: las copiamos cada hora '
                   'mientras están activas, así que aquí aparecen las que se alcanzaron a copiar.')
FILTRO_NUEVOS = 'nuevos'
LIMITE_POR_CUENTA = 25
POR_PAGINA = 24
MAX_CUENTAS = 12
HILOS = 6
PLAZO_SEG = 12
EN_CURSO_SEG = 90
TTL_CACHE = 300
TTL_ERROR = 60
MINIMO_ACTUALIZAR_SEG = 30
URL_CONECTAR = '/whatsapp/sesiones/'
SIN_RESPUESTA = 'Meta no respondió a tiempo. Vuelve a cargar en un momento.'
ERROR_DESCONOCIDO = 'Meta no entregó las publicaciones de esta cuenta'
GENERO_SEGMENTO = {'publicaciones': 'las', 'reels': 'los', 'videos': 'los', 'historias': 'las'}


def sin_respuesta(red):
    """Aviso de "no respondió a tiempo" con el nombre de quien entrega la red (Meta para Instagram y Facebook)."""
    return SIN_RESPUESTA if red not in REDES_OAUTH else f'{NOMBRE_RED[red]} no respondió a tiempo. Vuelve a cargar en un momento.'


def error_desconocido(red):
    return ERROR_DESCONOCIDO if red not in REDES_OAUTH else f'{NOMBRE_RED[red]} no entregó las publicaciones de esta cuenta'


def _lista(nombres):
    """'A', 'A y B' o 'A, B y C'."""
    nombres = list(nombres)
    return nombres[0] if len(nombres) == 1 else ', '.join(nombres[:-1]) + ' y ' + nombres[-1]


def url_publicaciones(red, segmento=None, **consulta):
    """URL de la vista unificada de `red` (o 'todas') y `segmento`, con los filtros que no estén vacíos."""
    consulta = {clave: valor for clave, valor in consulta.items() if valor not in (None, '')}
    ruta = f'{PREFIJO}{red}/' + (f'{segmento}/' if segmento and segmento != SEGMENTO_POR_DEFECTO else '')
    return ruta + (f'?{urlencode(consulta)}' if consulta else '')


def url_publicaciones_red(red):
    """Pantalla por red de siempre: concede la red y es donde se publica y se moderan los comentarios."""
    return f'/{red}/publicaciones/'


def url_reglas_red(red):
    return f'/{red}/reglas-comentarios/'


def url_cuentas_red(red):
    return f'/{red}/sesiones/'


def redes_abiertas(rutas, redes):
    """Redes de `redes` cuya pantalla por red abre el rol (regla B1), en el orden de `REDES`."""
    return [red for red in REDES if red in redes and bandeja.puede_abrir(rutas, url_publicaciones_red(red))]


def segmento_disponible(segmento, redes):
    """True si alguna red de la vista entrega ese segmento hoy; si no, la pestaña dice "Próximamente"."""
    return any(segmento in SEGMENTOS_DE_RED[red] for red in redes)


def segmento_existe(segmento, redes):
    """True si alguna red de la vista entrega el segmento o lo tendrá (`SEGMENTOS_PREVISTOS`). Los que ninguna
    tiene ni tendrá (Historias en YouTube y LinkedIn, Reels en LinkedIn) no se muestran."""
    return any(segmento in SEGMENTOS_DE_RED[red] or segmento in SEGMENTOS_PREVISTOS.get(red, ()) for red in redes)


def segmento_inicial(redes):
    """Segmento de entrada de la vista: Publicaciones si alguna red lo entrega; si no, el primero de su red
    (Videos en YouTube)."""
    preferencia = (SEGMENTO_POR_DEFECTO, 'videos', 'reels', 'historias')
    return next((s for s in preferencia if segmento_disponible(s, redes)), SEGMENTO_POR_DEFECTO)


def clasificar(red, publicacion):
    """(segmento, formato) con lo que entrega Graph, sin suponer nada.

    Instagram: `media_product_type` (FEED, REELS, STORY, AD) y `media_type` (IMAGE, VIDEO, CAROUSEL_ALBUM).
    REELS va a Reels; un VIDEO del feed (o sin superficie) a Videos; IMAGE y CAROUSEL_ALBUM a
    Publicaciones; STORY a Historias; AD (anuncios) no se muestra. Facebook: `/{page_id}/posts` solo dice
    si la publicación tiene imagen (IMAGE) o es solo texto (TEXT) y va a Publicaciones; los reels
    (`/{page_id}/video_reels`, `media_product_type` REELS) van a Reels y los videos (`/{page_id}/videos`,
    `media_type` VIDEO) a Videos. YouTube
    (`youtube/servicio.py`): cada video llega con `media_product_type` SHORTS (cuadrado o vertical de hasta 3
    minutos, la regla publicada por YouTube) o VIDEO; SHORTS va a Reels y lo demás a Videos. LinkedIn
    (`linkedin/servicio.py`): VIDEO va a Videos y el resto (texto, imagen, artículo, documento) a Publicaciones.
    """
    tipo = str(publicacion.get('media_type') or '').upper()
    superficie = str(publicacion.get('media_product_type') or '').upper()
    if red == 'facebook':
        if tipo == 'VIDEO':
            return ('reels', 'reel') if superficie == 'REELS' else ('videos', 'video')
        return 'publicaciones', 'texto' if tipo == 'TEXT' else ''
    if red == 'youtube':
        return ('reels', 'short') if superficie == 'SHORTS' else ('videos', 'video')
    if red == 'linkedin':
        if tipo == 'VIDEO':
            return 'videos', 'video'
        return 'publicaciones', {'IMAGE': 'imagen', 'TEXT': 'texto'}.get(tipo, '')
    if superficie == 'AD':
        return None, ''
    if superficie == 'STORY':
        return 'historias', 'video' if tipo == 'VIDEO' else 'imagen'
    if superficie == 'REELS':
        return 'reels', 'reel'
    if tipo == 'VIDEO':
        return 'videos', 'video'
    if tipo == 'CAROUSEL_ALBUM':
        return 'publicaciones', 'carrusel'
    return 'publicaciones', 'imagen' if tipo == 'IMAGE' else ''


def textos_segmento(segmento, redes, total):
    """Resumen del segmento, aviso de las redes de la vista que todavía no lo entregan y, si ninguna lo
    entrega, el título y el texto de "Próximamente" con las redes de la vista que lo tendrán
    (`SEGMENTOS_PREVISTOS`), para mostrarlas con su insignia."""
    nombre = SEGMENTOS[segmento][0].lower()
    faltan = [NOMBRE_RED[red] for red in redes if segmento not in SEGMENTOS_DE_RED[red]]
    nunca = [NOMBRE_RED[red] for red in redes if not segmento_existe(segmento, [red])]
    textos = {'resumen': f"{total} {gettext(SINGULAR[segmento]) if total == 1 else gettext(nombre)}", 'nota': '', 'proximamente': None,
              'icono': SEGMENTOS[segmento][1], 'articulo': GENERO_SEGMENTO[segmento]}
    if not segmento_disponible(segmento, redes):
        titulo = f"{SEGMENTOS[segmento][0]} de {_lista(faltan)}: próximamente"
        texto = f"{_lista(faltan)} no {'tiene' if len(faltan) == 1 else 'tienen'} {nombre}."
        textos['proximamente'] = {
            'titulo': titulo, 'texto': texto,
            'redes': [{'clave': red, 'nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red]}
                      for red in redes if segmento in SEGMENTOS_PREVISTOS.get(red, ())],
        }
    elif segmento == 'historias' and not faltan:
        textos['nota'] = TEXTO_HISTORIAS
    elif faltan:
        plural = len(faltan) > 1
        verbo = ('no tienen' if plural else 'no tiene') if set(faltan) == set(nunca) else (
            'todavía no entregan' if plural else 'todavía no entrega')
        textos['nota'] = f"{_lista(faltan)} {verbo} {nombre}: aquí solo aparecen {GENERO_SEGMENTO[segmento]} de " + _lista(
            NOMBRE_RED[red] for red in redes if segmento in SEGMENTOS_DE_RED[red]) + '.'
    return textos


def cuentas_visibles(usuario):
    """Cuentas de Instagram y Facebook con el alcance de la pantalla por red: dueño, supervisor o superusuario."""
    from .permisos_sesion import sesiones_vista_completa
    return sesiones_vista_completa(usuario).filter(proveedor__in=[PROVEEDOR_DE_RED[red] for red in REDES])


def redes_con_cuentas(usuario):
    """Redes con al menos una cuenta visible, en el orden de `REDES`. Una consulta por petición."""
    if not hasattr(usuario, '_fc_publicaciones_proveedores'):
        usuario._fc_publicaciones_proveedores = set(cuentas_visibles(usuario).values_list('proveedor', flat=True))
    return [red for red in REDES if PROVEEDOR_DE_RED[red] in usuario._fc_publicaciones_proveedores]


def cuentas_de(usuario, redes):
    """Cuentas visibles de esas redes (sin su configuración, que solo se carga para las que se piden)."""
    return list(
        cuentas_visibles(usuario).filter(proveedor__in=[PROVEEDOR_DE_RED[red] for red in redes])
        .only('id', 'nombre', 'proveedor', 'session_id', 'usuario_id').order_by('nombre', 'id')
    )


def configuraciones(cuentas):
    """{id de cuenta: configuración de Graph} de esas cuentas, en una consulta."""
    from .models import SesionWhatsApp
    redes = {RED_DE_PROVEEDOR[c.proveedor] for c in cuentas}
    filas = SesionWhatsApp.objects.filter(pk__in=[c.pk for c in cuentas]).select_related(
        *sorted({CONFIG_DE_RED[red] for red in REDES if red in redes}))
    return {s.pk: getattr(s, CONFIG_DE_RED[RED_DE_PROVEEDOR[s.proveedor]], None) for s in filas}


def nombre_cuenta(cuenta):
    return cuenta.nombre or NOMBRE_RED[RED_DE_PROVEEDOR[cuenta.proveedor]]


def clave_cache(red, cuenta):
    return f'publicaciones_unificadas:{red}:{cuenta.pk}:{cuenta.session_id}'


def causa_error(error, red=None):
    """Causa legible y en español de un error de Graph; nunca el texto crudo (puede traer la URL con el token).
    YouTube y LinkedIn ya devuelven un texto propio y seguro (`cuentas_oauth.ErrorRed.mensaje`)."""
    if red in REDES_OAUTH:
        return str(error or error_desconocido(red))[:300]
    from meta.errores_token import texto_error_token
    if texto_error_token(error):
        return texto_error_token(error)
    from .diagnostico_social import CAUSA_DESCONOCIDA, _causa_graph
    causa = _causa_graph(error)[0]
    if isinstance(error, dict) and causa.startswith(CAUSA_DESCONOCIDA):
        logger.info('Graph no entregó publicaciones: código %s', error.get('code'))
        return ERROR_DESCONOCIDO
    return causa


def _servicio(red, config):
    """Servicio Graph de la red atado a la configuración ya cargada: el hilo no consulta la base. YouTube y
    LinkedIn: su servicio con la `ConfigOAuthRed` cargada y el token ya renovado."""
    if red in REDES_OAUTH:
        from .cuentas_oauth import modulo
        return modulo(red, 'servicio').Servicio(config)
    from .funciones_comentarios import service_por_canal
    servicio = service_por_canal(red)
    servicio._config = lambda _session_id: config
    return servicio


def _pedir(red, session_id, config):
    """`listar_publicaciones` de la red. Si Graph rechaza los campos extra (código 100, campo inexistente),
    reintenta con los de siempre: sin `media_product_type`, un video va a Videos aunque sea un reel."""
    servicio = _servicio(red, config)
    if red == 'facebook':
        return _pedir_facebook(servicio, session_id)
    if not CAMPOS_EXTRA[red]:
        return servicio.listar_publicaciones(session_id, limite=LIMITE_POR_CUENTA)
    respuesta = servicio.listar_publicaciones(session_id, limite=LIMITE_POR_CUENTA, campos_extra=CAMPOS_EXTRA[red])
    error = (respuesta or {}).get('error')
    if not (respuesta or {}).get('success') and isinstance(error, dict) and error.get('code') == 100:
        respuesta = servicio.listar_publicaciones(session_id, limite=LIMITE_POR_CUENTA)
    return respuesta


def aviso_facebook(segmento, error):
    """Aviso de la pestaña Reels o Videos cuando Graph no los entrega: si falta un permiso, dice cuál y qué hacer;
    si no, la causa de siempre. Nunca el texto crudo del error."""
    nombre = SEGMENTOS[segmento][0].lower()
    codigo = error.get('code') if isinstance(error, dict) else None
    if isinstance(codigo, int) and (codigo == 10 or 200 <= codigo < 300):
        return (f'Facebook no dejó leer los {nombre} de esta página: falta el permiso pages_read_engagement. '
                'Vuelve a conectar la página aceptando todos los permisos.')
    return causa_error(error, 'facebook')


def _pedir_facebook(servicio, session_id):
    """Publicaciones de la página más sus reels y sus videos. Si falla el feed, falla todo; si solo falla Reels o
    Videos (permiso, límite), el feed se muestra y `avisos` dice qué segmento no se pudo traer. Un video que ya
    salió como reel no se repite en Videos."""
    respuesta = servicio.listar_publicaciones(session_id, limite=LIMITE_POR_CUENTA)
    if not (respuesta or {}).get('success'):
        return respuesta
    publicaciones, avisos, ids_reels, ids_video = list(respuesta.get('publicaciones') or []), {}, set(), set()
    for segmento, metodo in (('reels', 'listar_reels'), ('videos', 'listar_videos')):
        pedir = getattr(servicio, metodo, None)
        if pedir is None:
            continue
        extra = pedir(session_id, limite=LIMITE_POR_CUENTA) or {}
        if not extra.get('success'):
            avisos[segmento] = aviso_facebook(segmento, extra.get('error'))
            continue
        for video in extra.get('publicaciones') or []:
            if segmento == 'reels':
                ids_reels.add(str(video.get('id')))
            elif str(video.get('id')) in ids_reels:
                continue
            ids_video.add(str(video.get('id')))
            publicaciones.append(video)
    if ids_video:
        publicaciones = [p for p in publicaciones if p.get('media_type') == 'VIDEO'
                         or str(p.get('id')).split('_')[-1] not in ids_video]
    return {**respuesta, 'publicaciones': publicaciones, 'avisos': avisos}


def _pedir_y_guardar(red, cuenta_pk, session_id, config, clave):
    """Corre en un hilo: pide a Graph, deja el resultado en Redis aunque la página ya no lo espere, suelta
    la marca de pedido en curso y cierra la conexión a la base del hilo, si algún camino la abrió (fuera de
    una transacción: así nunca cierra la de una petición)."""
    try:
        try:
            respuesta = _pedir(red, session_id, config) or {}
        except Exception as ex:
            logger.warning('Publicaciones de la cuenta %s: %s', cuenta_pk, type(ex).__name__)
            respuesta = {'success': False, 'error': 'Error al consultar'}
        if respuesta.get('success'):
            guardado, ttl = {'publicaciones': list(respuesta.get('publicaciones') or [])}, TTL_CACHE
            if respuesta.get('avisos'):
                guardado['avisos'] = dict(respuesta['avisos'])
            if red == 'facebook' and getattr(config, 'page_id', None):
                guardado['pagina'] = str(config.page_id)
        else:
            guardado, ttl = {'error': causa_error(respuesta.get('error'), red)}, TTL_ERROR
        guardado['en'] = time.time()
        estado_compartido.set(clave, guardado, ttl)
        return guardado
    finally:
        estado_compartido.delete(clave + ':en_curso')
        if not connection.in_atomic_block:
            connection.close()


def publicaciones_en_vivo(cuentas, actualizar=False, plazo=None):
    """{id de cuenta: {'publicaciones': [...]} o {'error': causa}} desde Redis o, en paralelo, desde Graph.

    `actualizar` ignora lo guardado hace más de `MINIMO_ACTUALIZAR_SEG` segundos (así un enlace no puede
    disparar llamadas a Meta sin freno). Una cuenta que otro proceso ya está pidiendo (marca `:en_curso` en
    Redis, `EN_CURSO_SEG`) no se vuelve a pedir: sale como "no respondió a tiempo" hasta que llegue. Lo que
    no llega en `plazo` segundos (por defecto `PLAZO_SEG`; la ventana de comentarios y su lista esperan menos) sale
    igual y su hilo lo guarda al terminar; la cola no se cancela.
    """
    resultados, pendientes = {}, []
    for cuenta in cuentas:
        red = RED_DE_PROVEEDOR[cuenta.proveedor]
        guardado = estado_compartido.get(clave_cache(red, cuenta))
        vigente = isinstance(guardado, dict) and ('publicaciones' in guardado or 'error' in guardado)
        if vigente and (not actualizar or time.time() - float(guardado.get('en') or 0) < MINIMO_ACTUALIZAR_SEG):
            resultados[cuenta.pk] = guardado
        elif estado_compartido.add(clave_cache(red, cuenta) + ':en_curso', 1, EN_CURSO_SEG):
            pendientes.append((cuenta, red))
        else:
            resultados[cuenta.pk] = {'error': sin_respuesta(red)}
    if not pendientes:
        return resultados
    configs = configuraciones([cuenta for cuenta, _red in pendientes])
    pendientes = _con_token(pendientes, configs, resultados)
    if not pendientes:
        return resultados
    grupo = ThreadPoolExecutor(max_workers=min(HILOS, len(pendientes)))
    futuros = {cuenta.pk: grupo.submit(_pedir_y_guardar, red, cuenta.pk, cuenta.session_id, configs.get(cuenta.pk),
                                       clave_cache(red, cuenta))
               for cuenta, red in pendientes}
    wait(list(futuros.values()), timeout=PLAZO_SEG if plazo is None else plazo)
    grupo.shutdown(wait=False)
    red_de = {cuenta.pk: red for cuenta, red in pendientes}
    for pk, futuro in futuros.items():
        if not futuro.done():
            resultados[pk] = {'error': sin_respuesta(red_de[pk])}
        elif futuro.exception() is not None:
            logger.warning('Publicaciones de la cuenta %s: %s', pk, type(futuro.exception()).__name__)
            resultados[pk] = {'error': error_desconocido(red_de[pk])}
        else:
            resultados[pk] = futuro.result()
    return resultados


def _con_token(pendientes, configs, resultados):
    """Renueva aquí, en el hilo de la petición, el token de las cuentas de YouTube y LinkedIn que lo necesiten:
    los hilos de consulta no escriben en la base. Una cuenta sin configuración o que la red pide reconectar
    sale con su error y suelta su marca de pedido en curso."""
    from .cuentas_oauth import ErrorRed, token_vigente
    listos = []
    for cuenta, red in pendientes:
        if red in REDES_OAUTH:
            config = configs.get(cuenta.pk)
            try:
                if config is None:
                    raise ErrorRed('Falta conectar esta cuenta.')
                token_vigente(config)
            except ErrorRed as error:
                resultados[cuenta.pk] = {'error': error.mensaje}
                estado_compartido.delete(clave_cache(red, cuenta) + ':en_curso')
                continue
        listos.append((cuenta, red))
    return listos


def _https(url):
    url = (url or '').strip() if isinstance(url, str) else ''
    return url if url.startswith('https://') else ''


def _numero(valor):
    return valor if isinstance(valor, int) and not isinstance(valor, bool) else None


def _fecha(texto):
    """Fecha de Graph ('2026-11-20T15:04:05+0000') con la convención del proyecto (naive local si USE_TZ=False)."""
    try:
        valor = datetime.strptime((texto or '').strip(), '%Y-%m-%dT%H:%M:%S%z')
    except (TypeError, ValueError, AttributeError):
        return None
    return valor if settings.USE_TZ else timezone.make_naive(valor, timezone.get_current_timezone())


def id_de_comentarios(red, publicacion_id, tipo, pagina=''):
    """Id con el que llegan los comentarios de una publicación (`ComentarioSocial.media_id`). Es el suyo, salvo en
    los reels y videos de Facebook: se listan por su id de video y el webhook los nombra como la entrada del feed,
    `<id de la página>_<id del video>`."""
    if red == 'facebook' and tipo == 'VIDEO' and pagina and '_' not in publicacion_id:
        return f'{pagina}_{publicacion_id}'
    return publicacion_id


def normalizar(red, cuenta, publicacion, usuario, pagina=''):
    """Una publicación de `listar_publicaciones` lista para la tarjeta, sin consultar nada. `video` es el archivo
    reproducible, que hoy solo entrega Instagram (`media_url` de un video o reel); sin él, la ventana "Publicación y
    comentarios" muestra la miniatura y "Ver en la red"."""
    segmento, formato = clasificar(red, publicacion)
    tipo = str(publicacion.get('media_type') or '').upper()
    imagen = publicacion.get('thumbnail_url') if tipo == 'VIDEO' else publicacion.get('media_url')
    return {
        'id': str(publicacion.get('id') or ''), 'red': red, 'nombre_red': NOMBRE_RED[red],
        'id_comentarios': id_de_comentarios(red, str(publicacion.get('id') or ''), tipo, pagina),
        'video': _https(publicacion.get('media_url')) if red == 'instagram' and tipo == 'VIDEO' else '',
        'icono_red': ICONO_RED[red], 'cuenta_id': cuenta.pk, 'cuenta_nombre': nombre_cuenta(cuenta),
        'propia': cuenta.usuario_id == getattr(usuario, 'pk', None),
        'fecha': _fecha(publicacion.get('timestamp')), 'segmento': segmento, 'tipo': formato,
        'nombre_tipo': FORMATOS[formato][0] if formato else 'Publicación',
        'icono_tipo': FORMATOS[formato][1] if formato else 'fa fa-file',
        'imagen': _https(imagen), 'enlace': _https(publicacion.get('permalink')),
        'texto': str(publicacion.get('caption') or '').strip(),
        'reacciones': _numero(publicacion.get('like_count')), 'comentarios': _numero(publicacion.get('comments_count')),
        'compartidos': _numero(publicacion.get('shares_count')),
        'comentarios_crm': 0, 'comentarios_nuevos': 0, 'reglas': 0,
        'url_pantalla': '', 'url_comentarios': '', 'url_ventana': '', 'url_reglas': '', 'url_asistente': '',
    }


def normalizar_historia(cuenta, historia, usuario, ahora):
    """Una `HistoriaSocial` guardada lista para la tarjeta: vigente si no ha vencido, sin consultar nada."""
    red = historia.red
    tipo = 'video' if historia.tipo == 'VIDEO' else 'imagen'
    return {
        'id': historia.id_externo, 'red': red, 'nombre_red': NOMBRE_RED[red], 'icono_red': ICONO_RED[red],
        'cuenta_id': cuenta.pk, 'cuenta_nombre': nombre_cuenta(cuenta),
        'propia': cuenta.usuario_id == getattr(usuario, 'pk', None),
        'fecha': historia.fecha_publicacion, 'segmento': 'historias', 'tipo': tipo,
        'nombre_tipo': FORMATOS[tipo][0], 'icono_tipo': FORMATOS[tipo][1],
        'imagen': _https(historia.imagen_url), 'enlace': _https(historia.permalink), 'texto': '',
        'id_comentarios': historia.id_externo, 'video': '',
        'reacciones': None, 'comentarios': None, 'compartidos': None,
        'comentarios_crm': 0, 'comentarios_nuevos': 0, 'reglas': 0,
        'url_pantalla': '', 'url_comentarios': '', 'url_ventana': '', 'url_reglas': '', 'url_asistente': '',
        'vigente': historia.fecha_vencimiento > ahora, 'vence': historia.fecha_vencimiento,
        'respuestas': 0, 'url_respuestas': '',
    }


def _historias_guardadas(cuentas, usuario):
    """Historias de la tabla (nunca de Graph) de las cuentas cargadas: el mismo alcance que el resto de la vista."""
    de_historias = [c for c in cuentas if c.proveedor in historias_sociales.PROVEEDORES]
    por_pk = {c.pk: c for c in de_historias}
    ahora = timezone.now()
    return [normalizar_historia(por_pk[h.sesion_id], h, usuario, ahora)
            for h in historias_sociales.historias_de(de_historias) if h.sesion_id in por_pk]


def anotar_respuestas_historia(historias):
    """Mensajes directos que respondieron a cada historia (`InteraccionHistoria`), en una consulta agrupada, y el
    enlace al chat de la respuesta más reciente (`/conversaciones/?conv=<token>` abre la red y el estado correctos)."""
    from core.funciones import encrypt_sesion_id
    from .models import InteraccionHistoria
    if not historias:
        return
    filas = (
        InteraccionHistoria.objects
        .filter(tipo='respuesta', id_historia__in=sorted({h['id'] for h in historias}),
                mensaje__conversacion__contacto__sesion_id__in=sorted({h['cuenta_id'] for h in historias}))
        .order_by('-mensaje__fecha')
        .values_list('id_historia', 'mensaje__conversacion__contacto__sesion_id', 'mensaje__conversacion_id')
    )
    conteo, ultima = {}, {}
    for id_historia, sesion_id, conversacion_id in filas:
        clave = (sesion_id, id_historia)
        conteo[clave] = conteo.get(clave, 0) + 1
        ultima.setdefault(clave, conversacion_id)
    for historia in historias:
        clave = (historia['cuenta_id'], historia['id'])
        historia['respuestas'] = conteo.get(clave, 0)
        if clave in ultima:
            historia['url_respuestas'] = f'{bandeja.PREFIJO_CONVERSACIONES}?conv={encrypt_sesion_id(ultima[clave])}'


def anotar_comentarios(publicaciones):
    """Comentarios guardados en el CRM y nuevos (estado `nuevo`: nadie los respondió ni ocultó) de cada publicación,
    en una consulta agrupada. Cuenta los que llegaron con su id y con su `id_comentarios` (reels y videos de Facebook)."""
    from .models import ComentarioSocial
    if not publicaciones:
        return
    ids = {p['id'] for p in publicaciones} | {p.get('id_comentarios') or p['id'] for p in publicaciones}
    filas = (
        ComentarioSocial.objects
        .filter(status=True, sesion_id__in=sorted({p['cuenta_id'] for p in publicaciones}), media_id__in=sorted(ids))
        .values('sesion_id', 'media_id')
        .annotate(total=Count('id'), nuevos=Count('id', filter=Q(estado='nuevo')))
        .order_by()
    )
    conteos = {(fila['sesion_id'], fila['media_id']): fila for fila in filas}
    for publicacion in publicaciones:
        claves = {publicacion['id'], publicacion.get('id_comentarios') or publicacion['id']}
        suyas = [conteos[(publicacion['cuenta_id'], clave)] for clave in sorted(claves)
                 if (publicacion['cuenta_id'], clave) in conteos]
        if suyas:
            publicacion['comentarios_crm'] = sum(fila['total'] for fila in suyas)
            publicacion['comentarios_nuevos'] = sum(fila['nuevos'] for fila in suyas)


def anotar_reglas(publicaciones):
    """Reglas de comentarios propias de cada publicación (`ReglaComentario.media_id`), en una consulta.

    Solo las que muestran el enlace a Reglas: cuentas del usuario en redes cuya pantalla de reglas abre
    su rol, el mismo alcance de esa pantalla (`sesion__usuario=request.user`).
    """
    from .models import ReglaComentario
    candidatas = [p for p in publicaciones if p['url_reglas']]
    if not candidatas:
        return
    filas = (
        ReglaComentario.objects
        .filter(status=True, sesion_id__in=sorted({p['cuenta_id'] for p in candidatas}),
                media_id__in=sorted({p['id'] for p in candidatas}))
        .values('sesion_id', 'media_id').annotate(total=Count('id')).order_by()
    )
    conteos = {(fila['sesion_id'], fila['media_id']): fila['total'] for fila in filas}
    for publicacion in candidatas:
        publicacion['reglas'] = conteos.get((publicacion['cuenta_id'], publicacion['id']), 0)
        if publicacion['reglas']:
            publicacion['url_reglas'] += '?' + urlencode({'criterio': publicacion['id']})


def enlazar(publicaciones, rutas):
    """Enlaces de cada tarjeta, solo a pantallas que el rol abre: su pantalla por red, sus comentarios
    en la bandeja de comentarios y, si la cuenta es del usuario, sus reglas. `url_ventana` es la ruta de
    comentarios de su red, donde la ventana "Publicación y comentarios" lee el hilo y envía las acciones: solo
    Instagram y Facebook (los comentarios de YouTube y LinkedIn se leen en vivo en su pantalla)."""
    for publicacion in publicaciones:
        red = publicacion['red']
        publicacion['url_pantalla'] = f"{url_publicaciones_red(red)}?{urlencode({'cuenta': publicacion['cuenta_id']})}"
        if red in REDES_OAUTH:
            if bandeja.puede_abrir(rutas, f'/{red}/comentarios/'):
                publicacion['url_comentarios'] = bandeja.url_comentarios(red) + '?' + urlencode(
                    {'cuenta': publicacion['cuenta_id'], 'publicacion': publicacion['id']})
            continue
        if bandeja.puede_abrir(rutas, bandeja.url_comentarios_red(red)):
            publicacion['url_comentarios'] = bandeja.url_comentarios(red) + '?' + urlencode(
                {'criterio': publicacion['id'], 'sesion': publicacion['cuenta_id']})
            if publicacion['segmento'] != 'historias':
                publicacion['url_ventana'] = bandeja.url_comentarios(red)
        if publicacion['propia'] and bandeja.puede_abrir(rutas, url_reglas_red(red)):
            publicacion['url_reglas'] = url_reglas_red(red)
            if publicacion['segmento'] != 'historias':
                publicacion['url_asistente'] = url_reglas_red(red) + '?' + urlencode(
                    {'asistente': 1, 'cuenta': publicacion['cuenta_id'], 'publicacion': publicacion['id']})


def _orden(publicacion):
    fecha = publicacion['fecha']
    return (fecha is not None, fecha.timestamp() if fecha else 0, publicacion['id'])


def listado(usuario, rutas, cuentas, segmento=SEGMENTO_POR_DEFECTO, solo_nuevos=False, actualizar=False):
    """Publicaciones del segmento en `cuentas` (hasta `MAX_CUENTAS`), de la más reciente a la más antigua.

    Devuelve {'publicaciones', 'totales' (por segmento, con los filtros puestos), 'con_nuevos' (del segmento,
    con comentarios nuevos), 'errores', 'cargadas', 'omitidas'}. Consultas: la de configuraciones (solo si
    falta algo en caché) y las agrupadas de comentarios y reglas, sin importar cuántas cuentas o
    publicaciones haya.
    """
    cargadas = list(cuentas[:MAX_CUENTAS])
    resultados = publicaciones_en_vivo(cargadas, actualizar)
    publicaciones, errores = [], []
    for cuenta in cargadas:
        red = RED_DE_PROVEEDOR[cuenta.proveedor]
        resultado = resultados.get(cuenta.pk) or {}
        if 'error' in resultado:
            errores.append({
                'cuenta': nombre_cuenta(cuenta), 'red': red, 'icono': ICONO_RED[red],
                'causa': str(resultado['error']),
                'url_cuenta': url_cuentas_red(red) if bandeja.puede_abrir(rutas, url_cuentas_red(red)) else '',
            })
            continue
        aviso = (resultado.get('avisos') or {}).get(segmento)
        if aviso:
            errores.append({
                'cuenta': nombre_cuenta(cuenta), 'red': red, 'icono': ICONO_RED[red], 'causa': str(aviso)[:300],
                'url_cuenta': url_cuentas_red(red) if bandeja.puede_abrir(rutas, url_cuentas_red(red)) else '',
            })
        publicaciones.extend(normalizar(red, cuenta, publicacion, usuario, str(resultado.get('pagina') or ''))
                             for publicacion in resultado.get('publicaciones') or []
                             if isinstance(publicacion, dict) and publicacion.get('id'))
    publicaciones = [p for p in publicaciones if p['segmento']]
    publicaciones.extend(_historias_guardadas(cargadas, usuario))
    anotar_comentarios([p for p in publicaciones if p['segmento'] != 'historias'])
    if segmento == 'historias':
        anotar_respuestas_historia([p for p in publicaciones if p['segmento'] == 'historias'])
    totales = {clave: 0 for clave in SEGMENTOS}
    for publicacion in publicaciones:
        if not solo_nuevos or publicacion['comentarios_nuevos']:
            totales[publicacion['segmento']] += 1
    del_segmento = [p for p in publicaciones if p['segmento'] == segmento]
    con_nuevos = sum(1 for p in del_segmento if p['comentarios_nuevos'])
    if solo_nuevos:
        del_segmento = [p for p in del_segmento if p['comentarios_nuevos']]
    enlazar(del_segmento, rutas)
    anotar_reglas(del_segmento)
    del_segmento.sort(key=_orden, reverse=True)
    return {'publicaciones': del_segmento, 'totales': totales, 'con_nuevos': con_nuevos, 'errores': errores,
            'cargadas': len(cargadas), 'omitidas': max(0, len(cuentas) - len(cargadas))}


def segmento_comentarios(usuario, rutas, red, activo=False):
    """Segmento "Comentarios" de la fila de tipos de contenido: lleva a la lista de comentarios (`/comentarios/<red>/`,
    `whatsapp/view_comentarios.py`), que es parte del grupo de Publicaciones. None si el rol no abre comentarios de
    ninguna red. `nuevos` son los comentarios sin gestionar de la red (de todas en "Todas"), con el alcance de esa
    lista; una sola consulta agrupada. YouTube y LinkedIn leen sus comentarios en vivo: van sin contador."""
    if red in bandeja.REDES_COMENTARIO + bandeja.REDES_COMENTARIO_EN_VIVO and bandeja.puede_abrir(
            rutas, bandeja.url_comentarios_red(red)):
        url = bandeja.url_comentarios(red)
    elif bandeja.abre_comentarios(rutas):
        url, red = bandeja.PREFIJO_COMENTARIOS, TODAS
    else:
        return None
    nuevos = None
    if red not in bandeja.REDES_COMENTARIO_EN_VIVO:
        por_red = bandeja.nuevos_por_red(usuario)
        nuevos = sum(por_red.values()) if red == TODAS else por_red.get(red, 0)
    return {'clave': 'comentarios', 'nombre': 'Comentarios', 'icono': 'fa fa-comments', 'url': url, 'activo': activo,
            'nuevos': nuevos}


def segmentos_desde_comentarios(usuario, rutas, red):
    """Fila de tipos de contenido para la lista de comentarios: los segmentos de Publicaciones que el rol abre
    (sin totales: aquí no se piden publicaciones a las redes) y "Comentarios" activo. Lista vacía si el rol no abre
    Publicaciones en ninguna red con cuentas: la lista se ve sin la fila."""
    abiertas = redes_abiertas(rutas, redes_con_cuentas(usuario))
    if not abiertas:
        return []
    destino = red if red in abiertas else (TODAS if len(abiertas) > 1 else abiertas[0])
    redes = abiertas if destino == TODAS else [destino]
    return [{'clave': clave, 'nombre': nombre, 'icono': icono, 'activo': False, 'proximamente': False, 'total': None,
             'url': url_publicaciones(destino, clave)}
            for clave, (nombre, icono) in SEGMENTOS.items() if segmento_disponible(clave, redes)]


TIPO_PIEZA_DE_SEGMENTO = {'publicaciones': 'publicacion', 'reels': 'reel', 'historias': 'historia'}


def url_nueva_pieza(segmento):
    """El Planificador con el modal de nueva pieza abierto: ahí se elige en qué cuentas sale (pedido del dueño del
    2026-12-04, en vez de un menú "En Instagram / En Facebook"). En Reels o Historias llega con ese tipo elegido."""
    from .view_planificador import URL as URL_PLANIFICADOR
    consulta = {'nueva': 1}
    if TIPO_PIEZA_DE_SEGMENTO.get(segmento, 'publicacion') != 'publicacion':
        consulta['tipo'] = TIPO_PIEZA_DE_SEGMENTO[segmento]
    return f'{URL_PLANIFICADOR}?{urlencode(consulta)}'


def barra(red_actual, segmento, abiertas, redes, cuentas, cuenta=None, solo_nuevos=False, totales=None, con_nuevos=0,
          segmento_de_comentarios=None, url_nueva=''):
    """Contexto de la barra: chips de red, segmentos, filtros, Actualizar y Nueva publicación.

    `abiertas`: redes con cuentas que el rol abre (los chips; "Todas" con dos o más). `redes`: las de la
    vista actual. Cambiar de red conserva el filtro de comentarios y el segmento si la otra red lo entrega
    (si no, va a Publicaciones); la cuenta no, porque es de una sola red. Cada segmento lleva su total con
    los filtros puestos o, si ninguna red de la vista lo entrega hoy, "Próximamente". Junto a los chips van
    las redes que todavía no están integradas (`REDES_PROXIMAS`), sin enlace. `segmento_de_comentarios` es el
    segmento "Comentarios" (`segmento_comentarios`), que va al final de la fila y lleva a la lista de comentarios.
    """
    totales = totales or {}
    comentarios = FILTRO_NUEVOS if solo_nuevos else ''
    filtros = {'cuenta': cuenta.pk if cuenta else '', 'comentarios': comentarios}
    chips = []
    if len(abiertas) > 1:
        for clave in (TODAS, *abiertas):
            redes_chip = abiertas if clave == TODAS else [clave]
            chips.append({
                'clave': clave, 'nombre': NOMBRE_RED[clave], 'icono': ICONO_RED[clave],
                'url': url_publicaciones(clave, segmento if segmento_disponible(segmento, redes_chip) else None,
                                         comentarios=comentarios),
                'activa': clave == red_actual,
            })
    segmentos = []
    for clave, (nombre, icono) in SEGMENTOS.items():
        if clave != segmento and not segmento_existe(clave, redes):
            continue
        disponible = segmento_disponible(clave, redes)
        segmentos.append({
            'clave': clave, 'nombre': nombre, 'icono': icono, 'activo': clave == segmento,
            'url': url_publicaciones(red_actual, clave, **filtros), 'proximamente': not disponible,
            'total': totales.get(clave, 0) if disponible else None,
        })
    nuevas = []
    for red in redes:
        destino = url_publicaciones_red(red)
        if cuenta and RED_DE_PROVEEDOR[cuenta.proveedor] == red:
            destino += '?' + urlencode({'cuenta': cuenta.pk})
        nuevas.append({'red': red, 'nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red], 'url': destino})
    todas = red_actual == TODAS
    proximas = [{'clave': red, 'nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red]} for red in REDES_PROXIMAS]
    return {
        'redes': chips, 'proximas': proximas if chips else [], 'red_actual': red_actual,
        'nombre_red_actual': NOMBRE_RED[red_actual],
        'segmentos': segmentos, 'segmento': segmento, 'nombre_segmento': SEGMENTOS[segmento][0],
        'segmento_comentarios': segmento_de_comentarios,
        'url_actual': url_publicaciones(red_actual, segmento),
        'url_actualizar': url_publicaciones(red_actual, segmento, **filtros, actualizar='1'),
        'cuentas': [{'id': c.pk, 'activa': cuenta is not None and c.pk == cuenta.pk,
                     'texto': (f"{NOMBRE_RED[RED_DE_PROVEEDOR[c.proveedor]]} · " if todas else '') + nombre_cuenta(c)}
                    for c in cuentas],
        'solo_nuevos': solo_nuevos, 'con_nuevos': con_nuevos, 'nuevas': nuevas, 'url_nueva': url_nueva,
        'filtros': {clave: valor for clave, valor in filtros.items() if valor not in (None, '')},
    }
