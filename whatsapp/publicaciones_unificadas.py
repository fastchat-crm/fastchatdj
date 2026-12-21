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
consulta por publicación. Cada fila abre la ventana "Publicación y comentarios"
(`whatsapp/comentarios_publicacion.py`) sin salir de la pantalla y la fila de segmentos enlaza la lista de
comentarios (`segmento_comentarios`).

Permisos (regla B1 de la bandeja): cada red la concede su llave integrada `/publicaciones/<red>/`
(`url_publicaciones_red`, `bandeja.llaves_de_red`), evaluada con `bandeja.con_guardia`; la entrada `/publicaciones/` solo
abre el menú y la raíz. Las URLs por red de antes (`/<red>/publicaciones/`) solo redirigen aquí; las de YouTube y LinkedIn,
al formulario de su red, `/publicaciones/<red>/nueva/` (`FORMULARIOS`). Cuentas: las de esa pantalla
(`sesiones_vista_completa`: dueño, supervisor o superusuario). Los videos de TikTok van a Videos con vistas, me gusta,
comentarios y compartidos en vivo y no abren la ventana de comentarios (`SIN_VENTANA`). Las píldoras de red muestran
siempre las cinco redes que publican (`fijas` en `barra`): las que no tienen cuentas, «Sin conectar», con un estado vacío
que invita a conectarlas (`estado_conectar`); las que el rol no abre, «Sin acceso» y sin enlace. YouTube y LinkedIn (cuentas por OAuth, `whatsapp/cuentas_oauth.py`) usan
sus servicios (`youtube/servicio.py`, `linkedin/servicio.py`) con el mismo contrato de `listar_publicaciones`;
su token se renueva en el hilo de la petición, antes de los hilos de consulta.
Ver .ai/docs/instagram_comentarios.md § Publicaciones en un solo lugar.
"""
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta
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
REDES = ('instagram', 'facebook', 'tiktok', 'youtube', 'linkedin')
REDES_OAUTH = ('youtube', 'linkedin', 'tiktok')
REDES_PROXIMAS = ()
NOMBRE_RED = {**bandeja.NOMBRE_RED, 'youtube': 'YouTube', 'linkedin': 'LinkedIn', 'tiktok': 'TikTok'}
ICONO_RED = {**bandeja.ICONO_RED, 'youtube': 'fab fa-youtube', 'linkedin': 'fab fa-linkedin', 'tiktok': 'fab fa-tiktok'}
PROVEEDOR_DE_RED = {'instagram': 'instagram', 'facebook': 'messenger', 'youtube': 'youtube', 'linkedin': 'linkedin',
                    'tiktok': 'tiktok'}
RED_DE_PROVEEDOR = {proveedor: red for red, proveedor in PROVEEDOR_DE_RED.items()}
CONFIG_DE_RED = {'instagram': 'config_instagram', 'facebook': 'config_messenger', 'youtube': 'config_oauth',
                 'linkedin': 'config_oauth', 'tiktok': 'config_oauth'}
CAMPOS_EXTRA = {'instagram': ('media_product_type',), 'facebook': (), 'youtube': (), 'linkedin': (), 'tiktok': ()}
SIN_VENTANA = ('tiktok',)
REDES_META = ('instagram', 'facebook')
FORMULARIOS = {'youtube': 'Subir video a YouTube', 'linkedin': 'Publicar en LinkedIn'}
FLUJO_CONECTAR = {'instagram': 'instagram', 'facebook': 'facebook', 'tiktok': 'tiktok'}
TEXTO_TIKTOK_SIN_VIDEOS = ('TikTok solo entrega los videos públicos de la cuenta; en modo de prueba (o mientras la app no '
                           'pase la auditoría) los videos quedan privados y no aparecen aquí.')

SEGMENTOS = {
    'publicaciones': ('Publicaciones', 'fa fa-images'),
    'reels': ('Reels', 'fa fa-film'),
    'videos': ('Videos', 'fa fa-video'),
    'historias': ('Historias', 'fa fa-clock'),
}
SEGMENTO_POR_DEFECTO = 'publicaciones'
SEGMENTOS_DE_RED = {'instagram': ('publicaciones', 'reels', 'videos', 'historias'),
                    'facebook': ('publicaciones', 'reels', 'videos', 'historias'),
                    'youtube': ('reels', 'videos'), 'linkedin': ('publicaciones', 'videos'), 'tiktok': ('videos',)}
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
ORDENES = {
    'recientes': 'Más recientes',
    'destacando': 'Destacando',
    'reacciones': 'Más reacciones',
    'comentarios': 'Más comentarios',
    'vistas': 'Más vistas',
    'compartidas': 'Más compartidas',
}
ORDEN_POR_DEFECTO = 'recientes'
CAMPO_DE_ORDEN = {'destacando': 'crecimiento', 'reacciones': 'reacciones', 'comentarios': 'comentarios',
                  'vistas': 'vistas', 'compartidas': 'compartidos'}
COLUMNAS = (('reacciones', 'Reacciones'), ('comentarios', 'Comentarios'), ('vistas', 'Vistas'),
            ('compartidas', 'Compartidas'))
PERIODOS = {'7': 'Últimos 7 días', '30': 'Últimos 30 días', '90': 'Últimos 90 días', 'anio': 'Este año',
            'rango': 'Elegir fechas…'}
RANGO = 'rango'
ANIO = 'anio'
MAX_HISTORIAL = 1000
MESES_CORTOS = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')
MESES_LARGOS = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
                'noviembre', 'diciembre')
DIAS_SEMANA = ('Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo')
TEXTO_RANGO_INVERTIDO = 'La fecha «Desde» es posterior a «Hasta»: corrígelas para ver ese rango.'
DIAS_DESTACANDO = 3
MINIMO_DESTACANDO = 3
MAX_DESTACANDO = 3
DIAS_FOTOS = 14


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
    """Llave de la red (regla B1): su URL integrada, `/publicaciones/<red>/`."""
    return f'{PREFIJO}{red}/'


def url_formulario_red(red):
    """Formulario propio de la red (subir video a YouTube, publicar en LinkedIn), bajo la llave de la red."""
    return f'{PREFIJO}{red}/nueva/'


def url_reglas_red(red):
    return bandeja.url_reglas_red(red)


def redirigir_desde_red(request, red, destino=None):
    """302 de la URL por red de antes (`/<red>/publicaciones/`) a `destino` (por defecto, la vista de la red), con la
    cuenta solo si es un número: la vista de destino comprueba que el usuario la vea."""
    from django.http import HttpResponseRedirect
    destino = destino or url_publicaciones_red(red)
    cuenta = (request.GET.get('cuenta') or '').strip()
    if cuenta.isascii() and cuenta.isdigit() and len(cuenta) <= 10:
        destino += '?' + urlencode({'cuenta': cuenta})
    return HttpResponseRedirect(destino)


URL_RESPUESTAS = '/respuestas-automaticas/'


def url_respuestas(red, **consulta):
    """Respuestas automáticas (`view_respuestas_automaticas.py`, la pantalla única de las reglas de comentarios) con la
    red elegida; `asistente=1`, `cuenta` y `publicacion` abren el asistente con esa cuenta y esa publicación."""
    return f"{URL_RESPUESTAS}?{urlencode({'red': red, **consulta})}"


def url_cuentas_red(red):
    return f'/whatsapp/sesiones/{red}/'


def redes_abiertas(rutas, redes):
    """Redes de `redes` cuya llave tiene el rol (regla B1), en el orden de `REDES`."""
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
    (`linkedin/servicio.py`): VIDEO va a Videos y el resto (texto, imagen, artículo, documento) a Publicaciones. TikTok
    (`tiktok/servicio.py`, `video.list`): todo es video y va a Videos.
    """
    tipo = str(publicacion.get('media_type') or '').upper()
    superficie = str(publicacion.get('media_product_type') or '').upper()
    if red == 'facebook':
        if tipo == 'VIDEO':
            return ('reels', 'reel') if superficie == 'REELS' else ('videos', 'video')
        return 'publicaciones', 'texto' if tipo == 'TEXT' else ''
    if red == 'youtube':
        return ('reels', 'short') if superficie == 'SHORTS' else ('videos', 'video')
    if red == 'tiktok':
        return 'videos', 'video'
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
    """Cuentas de las redes con el alcance de la pantalla por red: dueño, supervisor o superusuario. De TikTok, solo las
    conectadas por OAuth (las de mensajes directos no tienen videos que leer)."""
    from .permisos_sesion import sesiones_vista_completa
    return (sesiones_vista_completa(usuario).filter(proveedor__in=[PROVEEDOR_DE_RED[red] for red in REDES])
            .exclude(proveedor='tiktok', config_oauth__isnull=True))


def redes_con_cuentas(usuario):
    """Redes con al menos una cuenta visible, en el orden de `REDES`. Una consulta por petición."""
    if not hasattr(usuario, '_fc_publicaciones_proveedores'):
        usuario._fc_publicaciones_proveedores = set(cuentas_visibles(usuario).values_list('proveedor', flat=True))
    return [red for red in REDES if PROVEEDOR_DE_RED[red] in usuario._fc_publicaciones_proveedores]


def cuentas_de(usuario, redes):
    """Cuentas visibles de esas redes (sin su configuración, que solo se carga para las que se piden)."""
    return list(
        cuentas_visibles(usuario).filter(proveedor__in=[PROVEEDOR_DE_RED[red] for red in redes])
        .only('id', 'nombre', 'proveedor', 'session_id', 'usuario_id', 'zona_horaria').order_by('nombre', 'id')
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


def error_meta(error):
    """Código, subcódigo, tipo y mensaje de un error de Graph de Instagram o Facebook (el dict, `{'error': {...}}` o su
    texto JSON), para guardarlo con el resultado y que el hilo de la petición marque la cuenta (`al_fallar_meta`).
    Nunca la respuesta cruda: puede traer la URL con el token. None si no es un error de Graph."""
    import json
    if isinstance(error, (str, bytes)):
        try:
            error = json.loads(error)
        except (TypeError, ValueError):
            return None
    if isinstance(error, dict) and isinstance(error.get('error'), dict):
        error = error['error']
    if not isinstance(error, dict):
        return None
    datos = {clave: error[clave] for clave in ('code', 'error_subcode', 'type')
             if isinstance(error.get(clave), (int, str)) and not isinstance(error.get(clave), bool)}
    if isinstance(error.get('message'), str):
        datos['message'] = error['message'][:500]
    return datos if 'code' in datos else None


def al_fallar_meta(cuenta, red, resultado, rutas, usuario=None):
    """Lo que hacía la grilla por red de antes al no recibir las publicaciones de una cuenta de Instagram o Facebook, en
    el hilo de la petición y una vez por cuenta: registra el fallo de permisos si el resultado es nuevo (no de la caché)
    y, si Meta rechazó el token (código 190), deja la cuenta en «desconectado» (`marcar_reconexion`, un UPDATE
    condicionado). Devuelve la URL de «Volver a conectar» si es un error de acceso y el rol abre las cuentas de la red;
    si no, ''. Con `usuario`, una cuenta de Instagram Login vuelve por «Conectar con Instagram» si él puede usarlo
    (`meta.errores_token.url_reconectar`)."""
    error = resultado.get('meta')
    if red not in REDES_META or not error:
        return ''
    from meta.errores_token import es_error_token, marcar_reconexion, url_reconectar
    if resultado.get('fresco'):
        from seguridad.fallos_permisos import registrar
        registrar('meta', error, sesion_id=cuenta.pk, origen='publicaciones')
    if not es_error_token(error):
        return ''
    marcar_reconexion(cuenta, error)
    destino = url_reconectar(cuenta, usuario)
    return destino if destino and bandeja.puede_abrir(rutas, url_cuentas_red(red)) else ''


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
            meta = error_meta(respuesta.get('error')) if red in REDES_META else None
            if meta:
                guardado['meta'] = meta
        guardado['en'] = time.time()
        estado_compartido.set(clave, guardado, ttl)
        return {**guardado, 'fresco': True}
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


def imagen_vigente(url, ahora=None):
    """La URL `https` de una imagen, vacía si el CDN de Meta ya la dio por vencida: sus enlaces (`scontent…`) llevan
    el vencimiento en `oe` (segundos en hexadecimal) y después responden 403. Así la tarjeta muestra el icono del
    tipo en vez de una imagen rota (las historias no se pueden volver a pedir pasado su día)."""
    url = _https(url)
    coincidencia = re.search(r'[?&]oe=([0-9A-Fa-f]{6,10})(?:&|$)', url)
    if coincidencia and int(coincidencia.group(1), 16) <= (ahora or time.time()):
        return ''
    return url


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
        'propia': cuenta.usuario_id == getattr(usuario, 'pk', None), 'zona': getattr(cuenta, 'zona_horaria', ''),
        'guardada': False, 'fecha': _fecha(publicacion.get('timestamp')), 'segmento': segmento, 'tipo': formato,
        'nombre_tipo': FORMATOS[formato][0] if formato else 'Publicación',
        'icono_tipo': FORMATOS[formato][1] if formato else 'fa fa-file',
        'imagen': imagen_vigente(imagen), 'enlace': _https(publicacion.get('permalink')),
        'texto': str(publicacion.get('caption') or '').strip(),
        'reacciones': _numero(publicacion.get('like_count')), 'comentarios': _numero(publicacion.get('comments_count')),
        'compartidos': _numero(publicacion.get('shares_count')),
        'vistas': _vistas(red, publicacion), 'crecimiento': 0, 'destacando': False,
        'clics': _numero(publicacion.get('clics')) if red == 'facebook' else None,
        'comentarios_crm': 0, 'comentarios_nuevos': 0, 'reglas': 0, 'reglas_activas': 0,
        'url_pantalla': '', 'url_comentarios': '', 'url_ventana': '', 'url_reglas': '', 'url_asistente': '',
    }


def _vistas(red, publicacion):
    """Vistas que entrega la red en vivo. Facebook las trae como insights del mismo pedido (`vistas` o, si Meta no las
    da, `alcance`; `MessengerService.listar_publicaciones`); las demás, en `view_count`."""
    vistas = _numero(publicacion.get('view_count'))
    if vistas is None and red == 'facebook':
        vistas = _numero(publicacion.get('vistas'))
        if vistas is None:
            vistas = _numero(publicacion.get('alcance'))
    return vistas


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
        'imagen': imagen_vigente(historia.imagen_url), 'enlace': _https(historia.permalink), 'texto': '',
        'id_comentarios': historia.id_externo, 'video': '',
        'reacciones': None, 'comentarios': None, 'compartidos': None,
        'vistas': None, 'crecimiento': 0, 'destacando': False, 'clics': None,
        'comentarios_crm': 0, 'comentarios_nuevos': 0, 'reglas': 0, 'reglas_activas': 0,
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
        .filter(status=True, tipo='respuesta', id_historia__in=sorted({h['id'] for h in historias}),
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
    en una consulta agrupada. Cuenta los que llegaron con su id y con su `id_comentarios` (reels y videos de Facebook).
    La red tarda en contar los comentarios nuevos (y la lista queda `TTL_CACHE` s en caché): si el CRM ya tiene más,
    la columna Comentarios muestra los del CRM para que no se vea 0 junto a «Comentarios (1)»."""
    from .models import ComentarioSocial
    if not publicaciones:
        return
    ids = {p['id'] for p in publicaciones} | {p.get('id_comentarios') or p['id'] for p in publicaciones}
    filas = (
        ComentarioSocial.objects
        .filter(status=True, sesion_id__in=sorted({p['cuenta_id'] for p in publicaciones}), media_id__in=sorted(ids))
        .values('sesion_id', 'media_id')
        .annotate(total=Count('id'), nuevos=Count('id', filter=Q(estado='nuevo', dm_enviado=False)))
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
            if isinstance(publicacion.get('comentarios'), int) and publicacion['comentarios'] < publicacion['comentarios_crm']:
                publicacion['comentarios'] = publicacion['comentarios_crm']


def anotar_reglas(publicaciones):
    """Reglas de comentarios propias de cada publicación (`ReglaComentario.media_id`), en una consulta.

    Solo las que muestran el enlace a Respuestas automáticas: cuentas del usuario en redes cuya pantalla de reglas abre
    su rol, el mismo alcance de esa pantalla (`sesion__usuario=request.user`).
    """
    from .models import ReglaComentario
    candidatas = [p for p in publicaciones if p['url_reglas']]
    if not candidatas:
        return
    ids = {p['id'] for p in candidatas} | {p.get('id_comentarios') or p['id'] for p in candidatas}
    filas = (
        ReglaComentario.objects
        .filter(status=True, sesion_id__in=sorted({p['cuenta_id'] for p in candidatas}), media_id__in=sorted(ids))
        .values('sesion_id', 'media_id').annotate(total=Count('id'), activas=Count('id', filter=Q(activa=True))).order_by()
    )
    conteos = {(fila['sesion_id'], fila['media_id']): fila for fila in filas}
    for publicacion in candidatas:
        claves = {publicacion['id'], publicacion.get('id_comentarios') or publicacion['id']}
        suyas = [conteos[(publicacion['cuenta_id'], clave)] for clave in claves if (publicacion['cuenta_id'], clave) in conteos]
        publicacion['reglas'] = sum(fila['total'] for fila in suyas)
        publicacion['reglas_activas'] = sum(fila['activas'] for fila in suyas)


def _interacciones(me_gusta, comentarios, compartidos):
    return (me_gusta or 0) + (comentarios or 0) + (compartidos or 0)


def anotar_metricas(publicaciones, hoy=None):
    """Vistas y crecimiento de cada publicación (no historia) con las fotos diarias de `MetricaPublicacionDia`, en
    una consulta (las de los últimos `DIAS_FOTOS` días de esas cuentas y publicaciones).

    `vistas`: las de la foto más reciente o, si la red no las da, su alcance; sin foto, las que entregó la red en vivo
    (TikTok las da con cada video) o None. `crecimiento`: las
    interacciones de ahora (reacciones + comentarios + compartidos de Graph) menos las de la foto más antigua de los
    últimos `DIAS_DESTACANDO` días. Sin esa foto, una publicación de esos días cuenta todo lo que tiene y una más
    antigua, 0 (no hay con qué comparar)."""
    from .models import MetricaPublicacionDia
    normales = [p for p in publicaciones if p['segmento'] != 'historias']
    if not normales:
        return
    hoy = hoy or (timezone.localdate() if settings.USE_TZ else timezone.now().date())
    desde = hoy - timedelta(days=DIAS_DESTACANDO)
    filas = (
        MetricaPublicacionDia.objects
        .filter(sesion_id__in=sorted({p['cuenta_id'] for p in normales}),
                publicacion_id__in=sorted({p['id'] for p in normales}), fecha__gte=hoy - timedelta(days=DIAS_FOTOS))
        .order_by('fecha', 'id')
        .values_list('sesion_id', 'publicacion_id', 'fecha', 'me_gusta', 'comentarios', 'compartidos', 'vistas',
                     'alcance')
    )
    ultima, base = {}, {}
    for sesion_id, publicacion_id, fecha, me_gusta, comentarios, compartidos, vistas, alcance in filas:
        clave = (sesion_id, publicacion_id)
        ultima[clave] = vistas if vistas is not None else alcance
        if fecha >= desde and clave not in base:
            base[clave] = _interacciones(me_gusta, comentarios, compartidos)
    limite = timezone.now() - timedelta(days=DIAS_DESTACANDO)
    for publicacion in normales:
        clave = (publicacion['cuenta_id'], publicacion['id'])
        ahora = _interacciones(publicacion['reacciones'], publicacion['comentarios'], publicacion['compartidos'])
        publicacion['vistas'] = ultima.get(clave, publicacion['vistas'])
        if clave in base:
            publicacion['crecimiento'] = ahora - base[clave]
        elif publicacion['fecha'] is not None and publicacion['fecha'] >= limite:
            publicacion['crecimiento'] = ahora
        else:
            publicacion['crecimiento'] = 0


def marcar_destacando(publicaciones):
    """Marca hasta `MAX_DESTACANDO` publicaciones con más crecimiento, si llegan a `MINIMO_DESTACANDO`."""
    candidatas = sorted((p for p in publicaciones if p['crecimiento'] >= MINIMO_DESTACANDO),
                        key=lambda p: (p['crecimiento'], _orden(p)), reverse=True)
    for publicacion in candidatas[:MAX_DESTACANDO]:
        publicacion['destacando'] = True


def ordenar(publicaciones, orden=ORDEN_POR_DEFECTO):
    """Ordena en el lugar: por fecha (`recientes`) o de mayor a menor en la cifra del orden (sin dato al final),
    con la fecha como desempate."""
    campo = CAMPO_DE_ORDEN.get(orden)
    if campo is None:
        publicaciones.sort(key=_orden, reverse=True)
        return
    publicaciones.sort(key=lambda p: (-1 if p[campo] is None else p[campo], *_orden(p)), reverse=True)


def enlazar(publicaciones, rutas):
    """Enlaces de cada tarjeta, solo a pantallas que el rol abre: su red en esta vista, sus comentarios
    en la bandeja de comentarios y, si la cuenta es del usuario y el rol abre las reglas de su red, Respuestas
    automáticas (`url_respuestas`: la pantalla única, con el asistente para esa publicación). `url_ventana` es la ruta de
    comentarios de su red, donde la ventana "Publicación y comentarios" lee el hilo y envía las acciones: solo
    Instagram y Facebook (los comentarios de YouTube y LinkedIn se leen en vivo en su pantalla)."""
    for publicacion in publicaciones:
        red = publicacion['red']
        publicacion['url_pantalla'] = f"{url_publicaciones_red(red)}?{urlencode({'cuenta': publicacion['cuenta_id']})}"
        if red in SIN_VENTANA:
            continue
        if red in REDES_OAUTH:
            if bandeja.puede_abrir(rutas, bandeja.url_comentarios_red(red)):
                publicacion['url_comentarios'] = bandeja.url_comentarios(red) + '?' + urlencode(
                    {'cuenta': publicacion['cuenta_id'], 'publicacion': publicacion['id']})
            continue
        if bandeja.puede_abrir(rutas, bandeja.url_comentarios_red(red)):
            publicacion['url_comentarios'] = bandeja.url_comentarios(red) + '?' + urlencode(
                {'criterio': publicacion['id'], 'sesion': publicacion['cuenta_id']})
            if publicacion['segmento'] != 'historias':
                publicacion['url_ventana'] = bandeja.url_comentarios(red)
        if publicacion['propia'] and bandeja.puede_abrir(rutas, url_reglas_red(red)):
            from .reglas_publicacion import url_de_publicacion
            publicacion['url_reglas'] = url_de_publicacion(publicacion['cuenta_id'], publicacion['id'], red)
            if publicacion['segmento'] != 'historias':
                publicacion['url_asistente'] = url_de_publicacion(publicacion['cuenta_id'], publicacion['id'], red, crear=1)


def _orden(publicacion):
    fecha = publicacion['fecha']
    return (fecha is not None, fecha.timestamp() if fecha else 0, publicacion['id'])


def leer_rango(desde, hasta):
    """(desde, hasta, error) de los campos de fecha («AAAA-MM-DD»). Fechas que no se leen quedan en None; un rango
    invertido devuelve el error y ningún rango."""
    def fecha(texto):
        try:
            return datetime.strptime(str(texto or '').strip(), '%Y-%m-%d').date()
        except ValueError:
            return None
    inicio, fin = fecha(desde), fecha(hasta)
    if inicio and fin and inicio > fin:
        return None, None, TEXTO_RANGO_INVERTIDO
    return inicio, fin, ''


def inicio_del_anio(hoy=None):
    """1 de enero del año en curso (hora local del sitio): el periodo «Este año»."""
    hoy = hoy or (timezone.localdate() if settings.USE_TZ else timezone.now().date())
    return hoy.replace(month=1, day=1)


def _en_zona(fecha, zona):
    """`fecha` (convención del proyecto) en la zona horaria de la cuenta (`SesionWhatsApp.zona_horaria`), naive.
    Con una zona vacía o desconocida, la del sitio."""
    from zoneinfo import ZoneInfo
    if not isinstance(fecha, datetime) or not zona:
        return fecha
    try:
        destino = ZoneInfo(str(zona))
    except Exception:
        return fecha
    con_zona = fecha if timezone.is_aware(fecha) else timezone.make_aware(fecha, timezone.get_current_timezone())
    return con_zona.astimezone(destino).replace(tzinfo=None)


def _como_graph(fila):
    """Una `PublicacionImportada` con la forma de `listar_publicaciones` de Graph, para `clasificar` y `normalizar`."""
    tipo = (fila.tipo or '').lower()
    superficie, formato = '', ''
    if fila.red == 'instagram':
        partes = tipo.split(':')
        if len(partes) == 2:
            superficie, formato = partes
        elif tipo in ('feed', 'reels', 'story', 'ad'):
            superficie = tipo
        else:
            formato = tipo
    elif fila.red == 'facebook':
        formato = 'image' if fila.miniatura else 'text'
    elif fila.red == 'youtube':
        superficie, formato = ('shorts' if tipo == 'short' else 'video'), 'video'
    elif fila.red == 'tiktok':
        formato = 'video'
    else:
        formato = tipo
    return {'id': fila.publicacion_id, 'media_type': formato.upper(), 'media_product_type': superficie.upper(),
            'thumbnail_url': fila.miniatura, 'media_url': fila.miniatura, 'permalink': fila.enlace,
            'caption': fila.texto, 'like_count': fila.me_gusta, 'comments_count': fila.comentarios,
            'shares_count': fila.compartidos, 'view_count': fila.vistas}


def normalizar_importada(fila, cuenta, usuario):
    """Una publicación del historial guardado (`PublicacionImportada`) lista para la tarjeta. La fecha y hora es la
    original de publicación; `guardada` la distingue de las que llegaron en vivo."""
    publicacion = normalizar(fila.red, cuenta, _como_graph(fila), usuario)
    publicacion.update(fecha=fila.publicada_en, video='', guardada=True)
    return publicacion


def publicaciones_guardadas(cuentas, usuario, vistas, dias=None, desde=None, hasta=None, limite=MAX_HISTORIAL):
    """Las publicaciones del historial guardado de `cuentas` (ya acotadas al usuario) que no llegaron en vivo
    (`vistas`: {(cuenta, id)}), de la más reciente a la más antigua, hasta `limite`, con el mismo filtro de fechas
    que el listado. Una sola consulta (`historial_publicaciones.consulta_importadas`, la de `consultar_importadas`
    sin contar)."""
    from .historial_publicaciones import consulta_importadas
    if not cuentas:
        return []
    inicio = desde
    if dias:
        inicio = timezone.now() - timedelta(days=dias)
    filas = list(consulta_importadas(cuentas, desde=inicio, hasta=hasta, orden='reciente')[:limite])
    por_id = {c.pk: c for c in cuentas}
    return [normalizar_importada(fila, por_id[fila.sesion_id], usuario) for fila in filas
            if (fila.sesion_id, fila.publicacion_id) not in vistas and fila.sesion_id in por_id]


def anotar_fechas(publicaciones, hoy=None):
    """La fecha y hora de publicación como dato principal de la fila: `fecha_dia` («Hoy», «Ayer», «4 dic» o
    «4 dic 2025» si no es de este año), `fecha_hora` («16:45», vacía si la red no entregó la hora) y `grupo_dia`, el
    separador de la línea de tiempo («Hoy», «Ayer», «Viernes 4 de diciembre», con el año si no es el actual). En la hora
    local del sitio, como el resto de la pantalla."""
    hoy = hoy or (timezone.localdate() if settings.USE_TZ else timezone.now().date())
    for publicacion in publicaciones:
        fecha = publicacion.get('fecha')
        if fecha is None:
            publicacion.update(fecha_dia='', fecha_hora='', grupo_dia='Sin fecha')
            continue
        if settings.USE_TZ and timezone.is_aware(fecha):
            fecha = timezone.localtime(fecha)
        fecha = _en_zona(fecha, publicacion.get('zona'))
        dia = fecha.date() if isinstance(fecha, datetime) else fecha
        anio = '' if dia.year == hoy.year else f' {dia.year}'
        if dia == hoy:
            corto = largo = 'Hoy'
        elif dia == hoy - timedelta(days=1):
            corto = largo = 'Ayer'
        else:
            corto = f'{dia.day} {MESES_CORTOS[dia.month - 1]}{anio}'
            largo = f'{DIAS_SEMANA[dia.weekday()]} {dia.day} de {MESES_LARGOS[dia.month - 1]}{anio}'
        hora = f'{fecha:%H:%M}' if isinstance(fecha, datetime) and publicacion.get('con_hora', True) else ''
        publicacion.update(fecha_dia=corto, fecha_hora=hora, grupo_dia=largo)


def _en_vivo(cargadas, usuario, rutas, segmento, actualizar):
    """Las publicaciones en vivo (de la caché de Redis o de la red) de las cuentas cargadas, normalizadas y sin
    anotar, y los errores por cuenta."""
    resultados = publicaciones_en_vivo(cargadas, actualizar)
    publicaciones, errores = [], []
    for cuenta in cargadas:
        red = RED_DE_PROVEEDOR[cuenta.proveedor]
        resultado = resultados.get(cuenta.pk) or {}
        if 'error' in resultado:
            errores.append({
                'cuenta': nombre_cuenta(cuenta), 'red': red, 'icono': ICONO_RED[red],
                'causa': causa_error(resultado['meta'], red) if resultado.get('meta') else str(resultado['error']),
                'url_cuenta': url_cuentas_red(red) if bandeja.puede_abrir(rutas, url_cuentas_red(red)) else '',
                'url_reconectar': al_fallar_meta(cuenta, red, resultado, rutas, usuario),
            })
            continue
        if red in REDES_META and resultado.get('fresco'):
            from meta.errores_token import reactivar_si_responde
            reactivar_si_responde(cuenta)
        aviso = (resultado.get('avisos') or {}).get(segmento)
        if aviso:
            errores.append({
                'cuenta': nombre_cuenta(cuenta), 'red': red, 'icono': ICONO_RED[red], 'causa': str(aviso)[:300],
                'url_cuenta': url_cuentas_red(red) if bandeja.puede_abrir(rutas, url_cuentas_red(red)) else '',
            })
        publicaciones.extend(normalizar(red, cuenta, publicacion, usuario, str(resultado.get('pagina') or ''))
                             for publicacion in resultado.get('publicaciones') or []
                             if isinstance(publicacion, dict) and publicacion.get('id'))
    return [p for p in publicaciones if p['segmento']], errores


def _en_el_periodo(publicaciones, dias, desde, hasta):
    if dias:
        limite = timezone.now() - timedelta(days=dias)
        publicaciones = [p for p in publicaciones if p['fecha'] is not None and p['fecha'] >= limite]
    if desde or hasta:
        publicaciones = [p for p in publicaciones if p['fecha'] is not None
                         and (not desde or p['fecha'].date() >= desde) and (not hasta or p['fecha'].date() <= hasta)]
    return publicaciones


def _anotar_pagina(publicaciones, segmento, rutas):
    """Lo que cada tarjeta necesita y no hace falta para contar ni ordenar: enlaces, reglas y fechas. Solo para las
    filas de la página."""
    enlazar(publicaciones, rutas)
    anotar_reglas(publicaciones)
    anotar_fechas(publicaciones)


def _pagina(total, pedida, por_pagina):
    """La página pedida de `total` filas con el paginador del sistema (`core.funciones.paginador` sobre
    `range(total)`, lo que pinta `paginacion.html`: `page`, `paging`): fuera de rango, la última; si no es número, la
    primera. Devuelve ese dict y el desplazamiento; sus filas las pone `_con_filas`."""
    from core.funciones import paginador
    hoja = paginador(None, range(total), por_pagina, {}, pagina=pedida or 1)
    return hoja, ((hoja['page'].number - 1) * por_pagina if total else 0)


def _con_filas(hoja, filas):
    """La página de `_pagina` con sus filas en `listado` (y en `page.object_list`, que mira `paginacion.html`)."""
    hoja['listado'] = filas
    if filas:
        hoja['page'].object_list = filas
    return hoja


def listado(usuario, rutas, cuentas, segmento=SEGMENTO_POR_DEFECTO, solo_nuevos=False, actualizar=False,
            orden=ORDEN_POR_DEFECTO, dias=None, desde=None, hasta=None, pagina=None, por_pagina=POR_PAGINA):
    """Publicaciones del segmento en `cuentas` (hasta `MAX_CUENTAS`), en el `orden` pedido (`ORDENES`; por defecto
    de la más reciente a la más antigua). Con `dias`, solo las publicadas en esos últimos días (también en los totales).
    Las `MAX_DESTACANDO` que más crecen salen con `destacando` (`anotar_metricas`, `marcar_destacando`).

    Con `pagina` (el número pedido) devuelve solo esa página en `publicaciones` y en `pagina` lo que pinta
    `paginacion.html` (`page`, `paging`, de `core.funciones.paginador`):
    en el orden por fecha, el historial guardado se cuenta y se corta en la base (`_listado_paginado`); en los
    órdenes por cifra se ordena en memoria (hasta `MAX_HISTORIAL` del historial) y solo la página lleva enlaces,
    reglas y fechas. Sin `pagina`, todas anotadas.

    Devuelve {'publicaciones', 'pagina', 'total', 'totales' (por segmento, con los filtros puestos), 'con_nuevos'
    (del segmento, con comentarios nuevos), 'errores', 'cargadas', 'omitidas', 'con_historial'}. Como la grilla por red
    de antes, por cada cuenta de Instagram o Facebook (nunca por publicación): con un error de Meta, `al_fallar_meta`
    (fallo de permisos, «desconectado» y «Volver a conectar» si el token cayó); con una respuesta nueva de Meta (no de
    la caché), `reactivar_si_responde` (vuelve a «conectado» si Meta acepta otra vez el mismo token; sin consultas si
    la cuenta no está desconectada).
    """
    cargadas = list(cuentas[:MAX_CUENTAS])
    vivas, errores = _en_vivo(cargadas, usuario, rutas, segmento, actualizar)
    comun = {'errores': errores, 'cargadas': len(cargadas), 'omitidas': max(0, len(cuentas) - len(cargadas))}
    if pagina is not None and orden == ORDEN_POR_DEFECTO:
        return {**comun, **_listado_paginado(usuario, rutas, cargadas, vivas, segmento, solo_nuevos, dias, desde, hasta,
                                             pagina, por_pagina)}
    vistas = {(p['cuenta_id'], p['id']) for p in vivas}
    guardadas = publicaciones_guardadas(cargadas, usuario, vistas, dias, desde, hasta)
    publicaciones = vivas + [p for p in guardadas if p['segmento']] + _historias_guardadas(cargadas, usuario)
    publicaciones = _en_el_periodo(publicaciones, dias, desde, hasta)
    anotar_comentarios([p for p in publicaciones if p['segmento'] != 'historias'])
    totales = {clave: 0 for clave in SEGMENTOS}
    for publicacion in publicaciones:
        if not solo_nuevos or publicacion['comentarios_nuevos']:
            totales[publicacion['segmento']] += 1
    del_segmento = [p for p in publicaciones if p['segmento'] == segmento]
    con_nuevos = sum(1 for p in del_segmento if p['comentarios_nuevos'])
    if solo_nuevos:
        del_segmento = [p for p in del_segmento if p['comentarios_nuevos']]
    resultado = {**comun, 'totales': totales, 'con_nuevos': con_nuevos, 'con_historial': bool(guardadas),
                 'total': len(del_segmento)}
    if pagina is None:
        enlazar(del_segmento, rutas)
        anotar_reglas(del_segmento)
        anotar_metricas(del_segmento)
        marcar_destacando(del_segmento)
        ordenar(del_segmento, orden)
        anotar_fechas(del_segmento)
        if segmento == 'historias':
            anotar_respuestas_historia(del_segmento)
        return {**resultado, 'publicaciones': del_segmento, 'pagina': None}
    anotar_metricas(del_segmento)
    marcar_destacando(del_segmento)
    ordenar(del_segmento, orden)
    hoja, inicio = _pagina(len(del_segmento), pagina, por_pagina)
    de_la_pagina = del_segmento[inicio:inicio + por_pagina]
    _anotar_pagina(de_la_pagina, segmento, rutas)
    if segmento == 'historias':
        anotar_respuestas_historia(de_la_pagina)
    return {**resultado, 'publicaciones': de_la_pagina, 'pagina': _con_filas(hoja, de_la_pagina)}


def segmento_de_tipo(red, tipo):
    """El segmento de una fila del historial guardado por su red y su tipo (lo mismo que decide `clasificar` con
    `_como_graph`, sin leer la fila)."""
    from types import SimpleNamespace
    fila = SimpleNamespace(red=red, tipo=tipo, miniatura='', publicacion_id='', enlace='', texto='', me_gusta=None,
                           comentarios=None, compartidos=None, vistas=None)
    return clasificar(red, _como_graph(fila))[0]


def filtro_claves(claves):
    """Q de las filas (`sesion_id`, `publicacion_id`) que están en `claves` {(cuenta, id)}; ninguna si está vacío."""
    por_cuenta = {}
    for cuenta_id, publicacion_id in claves:
        por_cuenta.setdefault(cuenta_id, set()).add(publicacion_id)
    condicion = Q(pk__in=[])
    for cuenta_id in sorted(por_cuenta):
        condicion |= Q(sesion_id=cuenta_id, publicacion_id__in=sorted(por_cuenta[cuenta_id]))
    return condicion


def nuevos_por_publicacion(cuentas):
    """{(cuenta, id de la publicación): comentarios nuevos} de esas cuentas: solo las publicaciones que tienen alguno
    (el mismo criterio de `anotar_comentarios`). Una consulta agrupada."""
    from .models import ComentarioSocial
    if not cuentas:
        return {}
    filas = (ComentarioSocial.objects
             .filter(status=True, sesion_id__in=sorted(c.pk for c in cuentas), estado='nuevo', dm_enviado=False)
             .exclude(media_id='').values('sesion_id', 'media_id').annotate(nuevos=Count('id')).order_by())
    return {(fila['sesion_id'], fila['media_id']): fila['nuevos'] for fila in filas if fila.get('nuevos')}


def _nuevos_de(publicacion, nuevos):
    claves = {publicacion['id'], publicacion.get('id_comentarios') or publicacion['id']}
    return sum(nuevos.get((publicacion['cuenta_id'], clave), 0) for clave in claves)


def _listado_paginado(usuario, rutas, cargadas, vivas, segmento, solo_nuevos, dias, desde, hasta, pagina, por_pagina):
    """El orden por fecha con el historial guardado contado y cortado en la base: un COUNT agrupado por red y tipo
    (los totales de cada segmento), el corte de la página con LIMIT y las anotaciones caras solo para sus filas. Las
    publicaciones en vivo (de la caché) y las historias ya están acotadas y se suman en memoria."""
    from .historial_publicaciones import consulta_importadas
    inicio_periodo = timezone.now() - timedelta(days=dias) if dias else desde
    nuevos = nuevos_por_publicacion(cargadas)
    en_memoria = _en_el_periodo(vivas + _historias_guardadas(cargadas, usuario), dias, desde, hasta)
    for publicacion in en_memoria:
        if publicacion['segmento'] != 'historias':
            publicacion['comentarios_nuevos'] = _nuevos_de(publicacion, nuevos)
    if solo_nuevos:
        en_memoria = [p for p in en_memoria if p['comentarios_nuevos']]
    totales = {clave: 0 for clave in SEGMENTOS}
    for publicacion in en_memoria:
        totales[publicacion['segmento']] += 1
    del_segmento = [p for p in en_memoria if p['segmento'] == segmento]
    con_nuevos = sum(1 for p in del_segmento if p['comentarios_nuevos'])
    historial, por_tipo = None, []
    if cargadas:
        historial = consulta_importadas(cargadas, desde=inicio_periodo, hasta=hasta, orden='reciente')
        vistas = {(p['cuenta_id'], p['id']) for p in vivas}
        if vistas:
            historial = historial.exclude(filtro_claves(vistas))
        if solo_nuevos:
            historial = historial.filter(filtro_claves(nuevos))
        por_tipo = list(historial.order_by().values('red', 'tipo').annotate(cuantas=Count('id')))
    pares = []
    for fila in por_tipo:
        clave = segmento_de_tipo(fila['red'], fila['tipo'])
        if clave:
            totales[clave] += fila['cuantas']
        if clave == segmento:
            pares.append((fila['red'], fila['tipo']))
    total = totales[segmento]
    del_historial = None
    if pares:
        condicion = Q(pk__in=[])
        for red, tipo in pares:
            condicion |= Q(red=red, tipo=tipo)
        del_historial = historial.filter(condicion)
        if solo_nuevos:
            con_nuevos = total
        elif nuevos:
            con_nuevos += del_historial.filter(filtro_claves(nuevos)).count()
    hoja, inicio = _pagina(total, pagina, por_pagina)
    por_id = {c.pk: c for c in cargadas}
    filas = list(del_historial[:inicio + por_pagina]) if del_historial is not None else []
    todas = del_segmento + [normalizar_importada(f, por_id[f.sesion_id], usuario) for f in filas if f.sesion_id in por_id]
    ordenar(todas, ORDEN_POR_DEFECTO)
    de_la_pagina = todas[inicio:inicio + por_pagina]
    if segmento != 'historias':
        anotar_comentarios(de_la_pagina)
        _marcar_destacando_paginado(de_la_pagina, del_segmento, del_historial, por_id, usuario, cargadas)
    else:
        anotar_respuestas_historia(de_la_pagina)
    _anotar_pagina(de_la_pagina, segmento, rutas)
    return {'publicaciones': de_la_pagina, 'pagina': _con_filas(hoja, de_la_pagina), 'total': total, 'totales': totales,
            'con_nuevos': con_nuevos, 'con_historial': bool(por_tipo)}


def _marcar_destacando_paginado(de_la_pagina, en_memoria, del_historial, por_id, usuario, cargadas):
    """`destacando` en la página sin anotar todo el segmento: solo pueden crecer `MINIMO_DESTACANDO` las publicadas
    en los últimos `DIAS_DESTACANDO` días y las que tienen foto diaria en esos días (`anotar_metricas`). Se anotan
    esas candidatas (las en vivo y, del historial, hasta `MAX_HISTORIAL`) junto con la página, y se marcan entre
    todas. Dos consultas más la de `anotar_metricas`."""
    from .models import MetricaPublicacionDia
    hoy = timezone.localdate() if settings.USE_TZ else timezone.now().date()
    con_foto = set(MetricaPublicacionDia.objects
                   .filter(sesion_id__in=sorted(c.pk for c in cargadas), fecha__gte=hoy - timedelta(days=DIAS_DESTACANDO))
                   .values_list('sesion_id', 'publicacion_id').distinct())
    reunidas = {(p['cuenta_id'], p['id']): p for p in de_la_pagina}
    for publicacion in en_memoria:
        reunidas.setdefault((publicacion['cuenta_id'], publicacion['id']), publicacion)
    if del_historial is not None:
        recientes = Q(publicada_en__gte=timezone.now() - timedelta(days=DIAS_DESTACANDO)) | filtro_claves(con_foto)
        for fila in del_historial.filter(recientes)[:MAX_HISTORIAL]:
            if fila.sesion_id in por_id and (fila.sesion_id, fila.publicacion_id) not in reunidas:
                reunidas[(fila.sesion_id, fila.publicacion_id)] = normalizar_importada(fila, por_id[fila.sesion_id], usuario)
    candidatas = list(reunidas.values())
    anotar_metricas(candidatas)
    marcar_destacando(candidatas)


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
          segmento_de_comentarios=None, url_nueva='', orden=ORDEN_POR_DEFECTO, periodo='', desde=None, hasta=None,
          error_rango='', fijas=None):
    """Contexto de la barra: chips de red, segmentos, filtros, Actualizar y Nueva publicación.

    `abiertas`: redes con cuentas que el rol abre (los chips; "Todas" con dos o más). `redes`: las de la
    vista actual. Cambiar de red conserva el filtro de comentarios, el periodo, el orden y el segmento si la otra
    red lo entrega (si no, va a Publicaciones); la cuenta no, porque es de una sola red. `orden` y `periodo` solo van
    en los filtros si no son los de por defecto; `columnas` son los encabezados de las cifras, que ordenan por ellas. Cada segmento lleva su total con
    los filtros puestos o, si ninguna red de la vista lo entrega hoy, "Próximamente". Junto a los chips van
    las redes que todavía no están integradas (`REDES_PROXIMAS`), sin enlace. `segmento_de_comentarios` es el
    segmento "Comentarios" (`segmento_comentarios`), que va al final de la fila y lleva a la lista de comentarios.
    `formularios`: el formulario propio de YouTube o LinkedIn (`FORMULARIOS`) de las redes de la vista; con el
    Planificador (`url_nueva`), solo en la vista de esa red.
    """
    totales = totales or {}
    comentarios = FILTRO_NUEVOS if solo_nuevos else ''
    orden = orden if orden in ORDENES else ORDEN_POR_DEFECTO
    periodo = periodo if periodo in PERIODOS else ''
    de_orden = '' if orden == ORDEN_POR_DEFECTO else orden
    filtros = {'cuenta': cuenta.pk if cuenta else '', 'comentarios': comentarios, 'periodo': periodo, 'orden': de_orden}
    if periodo == RANGO:
        filtros.update(desde=desde.isoformat() if desde else '', hasta=hasta.isoformat() if hasta else '')
    chips = []
    if len(abiertas) > 1:
        for clave in (TODAS, *abiertas):
            redes_chip = abiertas if clave == TODAS else [clave]
            chips.append({
                'clave': clave, 'nombre': NOMBRE_RED[clave], 'icono': ICONO_RED[clave],
                'url': url_publicaciones(clave, segmento if segmento_disponible(segmento, redes_chip) else None,
                                         comentarios=comentarios, periodo=periodo, orden=de_orden,
                                         desde=filtros.get('desde'), hasta=filtros.get('hasta')),
                'activa': clave == red_actual,
            })
    if fijas is not None:
        previas = {chip['clave']: chip['url'] for chip in chips}
        chips = [chip for chip in chips if chip['clave'] == TODAS]
        for clave in REDES:
            permitida = clave in fijas['permitidas']
            url = previas.get(clave) or (url_publicaciones(
                clave, segmento if segmento_disponible(segmento, [clave]) else None, comentarios=comentarios,
                periodo=periodo, orden=de_orden, desde=filtros.get('desde'), hasta=filtros.get('hasta'))
                if clave in fijas['con_cuentas'] else url_publicaciones(clave))
            chips.append({'clave': clave, 'nombre': NOMBRE_RED[clave], 'icono': ICONO_RED[clave],
                          'url': url if permitida else '', 'activa': clave == red_actual,
                          'sin_conectar': clave not in fijas['con_cuentas'], 'sin_acceso': not permitida})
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
    nuevas, formularios = [], []
    for red in redes:
        consulta = '?' + urlencode({'cuenta': cuenta.pk}) if cuenta and RED_DE_PROVEEDOR[cuenta.proveedor] == red else ''
        nuevas.append({'red': red, 'nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red],
                       'url': url_publicaciones_red(red) + consulta})
        if red in FORMULARIOS and (not url_nueva or len(redes) == 1):
            formularios.append({'red': red, 'icono': ICONO_RED[red], 'texto': FORMULARIOS[red],
                                'url': url_formulario_red(red) + consulta})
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
        'solo_nuevos': solo_nuevos, 'con_nuevos': con_nuevos, 'nuevas': nuevas, 'formularios': formularios, 'url_nueva': url_nueva,
        'filtros': {clave: valor for clave, valor in filtros.items() if valor not in (None, '')},
        'orden': orden, 'periodo': periodo, 'rango': periodo == RANGO, 'error_rango': error_rango,
        'desde': desde.isoformat() if desde else '', 'hasta': hasta.isoformat() if hasta else '',
        'por_fecha': orden == ORDEN_POR_DEFECTO,
        'ordenes': [{'clave': clave, 'nombre': nombre, 'activa': clave == orden} for clave, nombre in ORDENES.items()],
        'periodos': [{'clave': clave, 'nombre': nombre, 'activa': clave == periodo} for clave, nombre in PERIODOS.items()],
        'columnas': [{'clave': clave, 'nombre': nombre, 'activa': clave == orden,
                      'url': url_publicaciones(red_actual, segmento, **dict(filtros, orden=clave))}
                     for clave, nombre in COLUMNAS],
    }


def redes_permitidas(rutas):
    """Redes cuyas publicaciones abre el rol (su llave, regla B1), tengan o no cuentas."""
    return [red for red in REDES if bandeja.puede_abrir(rutas, url_publicaciones_red(red))]


def estado_conectar(red, usuario, rutas):
    """Estado vacío de una red sin cuentas: {'texto', 'boton', 'url', 'aviso'}. Instagram, Facebook y TikTok se conectan
    desde la entrada única (`/whatsapp/sesiones/?conectar=<flujo>`); YouTube y LinkedIn, con su inicio de sesión. Sin
    credenciales de la plataforma, el administrador ve «Falta configurar»; quien no puede conectar ve el texto sin
    botón."""
    from seguridad.conexiones import red_disponible
    from seguridad.perfiles import es_administrador_plataforma
    from .cuentas_oauth import estado_conexion
    nombre = NOMBRE_RED[red]
    estado = {'texto': f'Aún no conectas {nombre}.', 'boton': '', 'url': '', 'aviso': ''}
    credencial = 'meta' if red in ('instagram', 'facebook') else red
    if not red_disponible(credencial) and es_administrador_plataforma(usuario):
        estado.update(boton='Falta configurar', url=f'/seguridad/conexiones/?red={credencial}&sub=credenciales',
                      aviso=f'Carga las credenciales de la app de {nombre} en Conexiones de la plataforma.')
    elif red in FLUJO_CONECTAR:
        if bandeja.puede_abrir(rutas, URL_CONECTAR) and bandeja.puede_abrir(rutas, url_cuentas_red(red)):
            estado.update(boton=f'Conectar {nombre}', url=f'{URL_CONECTAR}?conectar={FLUJO_CONECTAR[red]}')
        else:
            estado['aviso'] = 'Pide al responsable de tu equipo que la conecte.'
    else:
        conexion = estado_conexion(red, usuario, rutas)
        if conexion['accion'] == 'conectar':
            estado.update(boton=f'Conectar {nombre}', url=conexion['url'])
        else:
            estado['aviso'] = conexion['aviso']
    return estado
