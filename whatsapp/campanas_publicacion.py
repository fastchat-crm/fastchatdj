"""Bloque "Campañas que usan esta publicación" de la ventana "Gestionar publicación" (`acciones_publicacion.py`).

Solo Facebook e Instagram: son las redes cuyos anuncios lee MensajerIA (Marketing API de Meta). No hay creatividades
guardadas en la base, así que se piden a Meta con las cuentas publicitarias ya conectadas por el dueño de la cuenta de la
publicación (`cuentas_publicitarias.cuentas_whatsapp`: su `ConfigMeta`, con su propio token de `ads_read`; nunca el de otro
cliente): `GET /act_<id>/ads` con la creatividad expandida (`effective_object_story_id`, `object_story_id`,
`effective_instagram_media_id`, `source_instagram_media_id`), hasta `MAX_PAGINAS` páginas. La lista de anuncios de cada
cuenta publicitaria queda `TTL` segundos en `estado_compartido` (sin token) y un fallo, `TTL_ERROR`. Si no se pudo leer
todo (más de `MAX_PAGINAS` páginas o un fallo a la mitad), el resultado lleva `incompleto`, se guarda solo `TTL_ERROR` y la
ventana avisa que puede haber otros anuncios. Un anuncio usa la
publicación si alguno de esos campos es su id (o, en los videos y reels de Facebook, `<página>_<video>`).

El gasto sale de lo que el colector ya guardó (`MetricaAnuncioDia`, una consulta agrupada por anuncio), no de otra llamada.
Cada campaña enlaza a "Resultados de pauta" con su cuenta publicitaria si el rol abre esa pantalla. Un fallo de Meta se
muestra con los textos fijos de `services_ads.motivo_de_error` (por ejemplo, falta `ads_read`); nunca rompe la ventana.
"""
import logging
import re
from decimal import Decimal

from django.db.models import Sum

from . import bandeja, estado_compartido
from . import publicaciones_unificadas as pub

logger = logging.getLogger(__name__)

REDES = ('facebook', 'instagram')
TTL = 600
TTL_ERROR = 60
MAX_PAGINAS = 3
POR_PAGINA = 200
CAMPOS_ANUNCIO = ('id,name,effective_status,campaign{id,name,effective_status},'
                  'creative{effective_object_story_id,object_story_id,effective_instagram_media_id,'
                  'source_instagram_media_id}')
CAMPOS_HISTORIA = ('effective_object_story_id', 'object_story_id')
CAMPOS_INSTAGRAM = ('effective_instagram_media_id', 'source_instagram_media_id')
URL_PAUTA = '/whatsapp/campanas/resultados-pauta/'
URL_CUENTAS_PUBLICITARIAS = '/whatsapp/campanas/cuentas-publicitarias/'
SIN_CUENTA = ('No hay una cuenta publicitaria conectada para revisarlo. Conéctala en Campañas › Cuentas publicitarias '
              'para ver aquí qué anuncios usan esta publicación.')
INCOMPLETO = ('Solo pudimos revisar {n} anuncios de esta cuenta publicitaria: puede haber otros que usen la publicación. '
              'Revísalo en tu administrador de anuncios antes de eliminarla.')
NO_APLICA = 'MensajerIA lee campañas pagadas solo de Meta (Facebook e Instagram); {red} no tiene anuncios conectados aquí.'
ESTADOS = {
    'ACTIVE': ('Activa', True), 'PAUSED': ('Pausada', False), 'CAMPAIGN_PAUSED': ('Campaña pausada', False),
    'ADSET_PAUSED': ('Conjunto pausado', False), 'PENDING_REVIEW': ('En revisión', True),
    'IN_PROCESS': ('Procesando', True), 'WITH_ISSUES': ('Con problemas', True), 'DISAPPROVED': ('Rechazada', False),
    'PREAPPROVED': ('Aprobada previamente', True), 'PENDING_BILLING_INFO': ('Falta el pago', False),
    'ARCHIVED': ('Archivada', False), 'DELETED': ('Eliminada', False),
}


def aplica(red):
    return red in REDES


def _clave(sesion, act):
    return f'publicaciones_acciones:anuncios:{sesion.pk}:{act}'


def _anuncio(fila):
    creatividad = fila.get('creative') if isinstance(fila.get('creative'), dict) else {}
    campana = fila.get('campaign') if isinstance(fila.get('campaign'), dict) else {}
    return {
        'id': str(fila.get('id') or ''), 'nombre': str(fila.get('name') or '')[:200],
        'estado': str(fila.get('effective_status') or ''),
        'campana_id': str(campana.get('id') or ''), 'campana': str(campana.get('name') or '')[:200],
        'campana_estado': str(campana.get('effective_status') or ''),
        'historias': [str(creatividad[c]) for c in CAMPOS_HISTORIA if creatividad.get(c)],
        'instagram': [str(creatividad[c]) for c in CAMPOS_INSTAGRAM if creatividad.get(c)],
    }


def anuncios_de_cuenta(sesion, act):
    """{'anuncios': [...]} o {'error': motivo}: los anuncios de la cuenta publicitaria con su creatividad."""
    from .services_ads import MOTIVO_ID_INVALIDO, MetaAdsService, motivo_de_error
    guardado = estado_compartido.get(_clave(sesion, act))
    if isinstance(guardado, dict) and ('anuncios' in guardado or 'error' in guardado):
        return guardado
    servicio = MetaAdsService(sesion.config_meta)
    if not servicio.configurado:
        return {'error': SIN_CUENTA}
    if not servicio.id_valido or not re.fullmatch(r'act_\d+', str(act or '')):
        return {'error': MOTIVO_ID_INVALIDO}
    anuncios, parametros, completo = [], {'fields': CAMPOS_ANUNCIO, 'limit': POR_PAGINA}, False
    for _pagina in range(MAX_PAGINAS):
        datos = servicio._get(f'{act}/ads', parametros)
        if datos.get('error'):
            logger.info('Campañas de la publicación: Meta rechazó los anuncios de la sesión %s (código %s)', sesion.pk,
                        datos.get('codigo'))
            if anuncios:
                break
            resultado = {'error': motivo_de_error(datos)}
            estado_compartido.set(_clave(sesion, act), resultado, TTL_ERROR)
            return resultado
        anuncios.extend(_anuncio(fila) for fila in datos.get('data') or [] if isinstance(fila, dict))
        cursor = ((datos.get('paging') or {}).get('cursors') or {}).get('after')
        if not (datos.get('paging') or {}).get('next') or not cursor:
            completo = True
            break
        parametros = {**parametros, 'after': cursor}
    resultado = {'anuncios': anuncios, 'incompleto': not completo}
    estado_compartido.set(_clave(sesion, act), resultado, TTL if completo else TTL_ERROR)
    return resultado


def ids_de(red, publicacion):
    """Los ids con los que un anuncio puede apuntar a la publicación."""
    ids = {str(publicacion.get('id') or ''), str(publicacion.get('id_comentarios') or '')}
    return {i for i in ids if i}


def usa(red, anuncio, ids):
    campos = anuncio['instagram'] if red == 'instagram' else anuncio['historias']
    return any(valor in ids for valor in campos)


def gastos(sesiones, anuncio_ids):
    """{id de anuncio: (gasto, moneda)} de lo que guardó el colector, en una consulta agrupada."""
    from .models import MetricaAnuncioDia
    if not anuncio_ids:
        return {}
    filas = (MetricaAnuncioDia.objects.filter(status=True, sesion__in=sesiones, anuncio_id__in=sorted(anuncio_ids))
             .values('anuncio_id', 'moneda').annotate(total=Sum('gasto')).order_by())
    return {fila['anuncio_id']: (fila['total'] or Decimal('0'), fila['moneda'] or '') for fila in filas}


def _estado(clave):
    return ESTADOS.get(clave, (clave.replace('_', ' ').capitalize() or 'Sin dato', False))


def de_publicacion(cuenta, red, publicacion, rutas):
    """Contexto del bloque: {'aplica', 'campanas', 'activas', 'avisos', 'sin_cuenta', 'url_cuentas', 'nombre_red'}."""
    from .cuentas_publicitarias import cuentas_whatsapp
    from .services_ads import _normalizar_account_id
    datos = {'aplica': aplica(red), 'campanas': [], 'activas': [], 'avisos': [], 'sin_cuenta': '', 'incompleto': False,
             'nombre_red': pub.NOMBRE_RED.get(red, red),
             'url_cuentas': URL_CUENTAS_PUBLICITARIAS if bandeja.puede_abrir(rutas, URL_CUENTAS_PUBLICITARIAS) else ''}
    if not datos['aplica']:
        datos['no_aplica'] = NO_APLICA.format(red=datos['nombre_red'])
        return datos
    por_act = {}
    for sesion in cuentas_whatsapp(cuenta.usuario_id):
        act = _normalizar_account_id(sesion.config_meta.ad_account_id)
        if act:
            por_act.setdefault(act, sesion)
    if not por_act:
        datos['sin_cuenta'] = SIN_CUENTA
        return datos
    ids = ids_de(red, publicacion)
    encontrados = []
    for act, sesion in por_act.items():
        resultado = anuncios_de_cuenta(sesion, act)
        if 'error' in resultado:
            datos['avisos'].append(f'{act}: {resultado["error"]}')
            continue
        if resultado.get('incompleto'):
            datos['incompleto'] = True
            datos['avisos'].append(f'{act}: ' + INCOMPLETO.format(n=len(resultado['anuncios'])))
        encontrados.extend((act, sesion, anuncio) for anuncio in resultado['anuncios'] if usa(red, anuncio, ids))
    gasto = gastos([sesion for _act, sesion, _a in encontrados], {anuncio['id'] for _act, _s, anuncio in encontrados})
    puede_pauta = bandeja.puede_abrir(rutas, URL_PAUTA)
    campanas = {}
    for act, _sesion, anuncio in encontrados:
        clave = (act, anuncio['campana_id'] or anuncio['id'])
        nombre, activa = _estado(anuncio['estado'])
        campana = campanas.setdefault(clave, {
            'nombre': anuncio['campana'] or anuncio['nombre'] or 'Campaña sin nombre', 'cuenta_publicitaria': act,
            'estado': _estado(anuncio['campana_estado'] or anuncio['estado'])[0], 'activa': False, 'anuncios': [],
            'gasto': None, 'moneda': '', 'url': f'{URL_PAUTA}?cuenta_publicitaria={act}' if puede_pauta else ''})
        campana['activa'] = campana['activa'] or activa
        campana['anuncios'].append({'nombre': anuncio['nombre'] or anuncio['id'], 'estado': nombre, 'activo': activa})
        if anuncio['id'] in gasto:
            valor, moneda = gasto[anuncio['id']]
            campana['gasto'] = (campana['gasto'] or Decimal('0')) + valor
            campana['moneda'] = campana['moneda'] or moneda
    lista = sorted(campanas.values(), key=lambda c: (not c['activa'], c['nombre'].lower()))
    for campana in lista:
        campana['gasto_texto'] = f"{campana['gasto']:,.2f} {campana['moneda']}".strip() if campana['gasto'] is not None else ''
    datos['campanas'] = lista
    datos['activas'] = [c for c in lista if c['activa']]
    return datos
