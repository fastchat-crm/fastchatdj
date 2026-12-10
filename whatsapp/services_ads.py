"""Cliente de la Marketing API de Meta (anuncios Click-to-WhatsApp).

Lee información de la cuenta publicitaria, campañas y anuncios para poder
mostrar NOMBRES legibles (en vez de IDs crudos) y métricas de gasto/resultados
junto a las conversaciones que entraron por un anuncio CTWA.

Es de solo lectura: usa el scope `ads_read`. La conexión reutiliza el mismo
Meta Business del WhatsApp Cloud API; solo cambia que el token necesita el
permiso de anuncios y se debe conocer el `ad_account_id` (act_XXXX).

Referencia: https://developers.facebook.com/docs/marketing-api/insights

`insights()` pide por día (`time_increment`), recorre páginas con el cursor `after` hasta `MAX_PAGINAS` y
lee las cabeceras de uso de Meta (`X-FB-Ads-Insights-Throttle`, la documentada para /insights, más
`X-Business-Use-Case-Usage`, `X-App-Usage` y `X-Ad-Account-Usage`): si el uso llega a `TOPE_USO` % deja de
pedir y devuelve lo que ya tiene marcado `parcial`. Atribución: desde el 10-jun-2025 Meta ya devuelve la
atribución de Ads Manager e ignora `use_unified_attribution_setting`; el parámetro se manda por compatibilidad.
Los errores de `insights()` salen con un texto fijo (`motivo` y `message`), sin el error crudo de Meta: es lo único
que puede llegar a una pantalla. Ver .ai/docs/funcionalidades.md § Anuncios de Meta.

Escrituras (pauta de «Generar con IA», `whatsapp/pauta_publicacion.py`): `escribir` es el único camino de un POST a la
Marketing API. No llama a Meta con un `act_` inválido (`MOTIVO_ID_INVALIDO`) y sus errores salen con
`motivo_de_escritura` (el mismo mapa de `motivo_de_error`; un error de permiso dice que falta `ads_management`).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import timedelta
from typing import Optional

import requests
from django.utils import timezone

logger = logging.getLogger(__name__)

from meta.urls import GRAPH_API_VERSION
GRAPH_API_BASE = f'https://graph.facebook.com/{GRAPH_API_VERSION}'

TIMEOUT = 20
CAMPOS_INSIGHTS = ('campaign_id,campaign_name,adset_id,adset_name,ad_id,ad_name,account_currency,'
                   'spend,impressions,reach,frequency,clicks,cpc,cpm,actions,action_values,cost_per_action_type')
LIMITE_FILAS = 500
MAX_PAGINAS = 5
TOPE_USO = 75
CABECERAS_USO = ('x-fb-ads-insights-throttle', 'x-business-use-case-usage', 'x-app-usage', 'x-ad-account-usage')
CLAVES_USO = ('call_count', 'total_cputime', 'total_time', 'acc_id_util_pct', 'app_id_util_pct')
CODIGOS_LIMITE = frozenset((4, 17, 32, 613, 80000, 80001, 80002, 80003, 80004, 80005, 80006, 80008, 80009, 80014))
CODIGOS_SIN_PERMISO = (10, 200)
CODIGO_TOKEN_VENCIDO = 190
CODIGO_PARAMETRO, SUBCODIGO_DEMASIADOS_DATOS = 100, 1487534
ACCION_CHATS = 'onsite_conversion.messaging_conversation_started_7d'
ACCIONES_COMPRA = ('omni_purchase', 'purchase', 'offsite_conversion.fb_pixel_purchase')
MOTIVO_FRENO = 'Meta pidió bajar el ritmo de consultas: se trajo una parte y el resto se completa en la próxima corrida.'
MOTIVO_CORTE = 'Meta rechazó una parte de la consulta: el resto se completa en la próxima corrida.'
MOTIVO_PAGINAS = 'Hay más filas de las que se piden en una corrida: el resto se completa en la próxima.'
MOTIVO_RANGO = 'Meta dice que la consulta pide demasiados datos: prueba con un rango de fechas más corto.'
MOTIVO_LIMITE = 'Meta pidió bajar el ritmo de consultas de anuncios: se vuelve a intentar en la próxima corrida.'
MOTIVO_SIN_PERMISO = 'La cuenta publicitaria no dio permiso para leer sus anuncios (ads_read): vuelve a conectarla.'
MOTIVO_VENCIDA = 'La conexión con Meta venció: vuelve a conectar la cuenta.'
MOTIVO_ID_INVALIDO = ('El ID de cuenta publicitaria no es válido (debe ser act_ seguido de números): corrígelo en la '
                      'configuración de Meta de la cuenta.')
MOTIVO_SIN_RESPUESTA = 'Meta no respondió a la consulta de anuncios: se vuelve a intentar en la próxima corrida.'
MOTIVO_RECHAZO = 'Meta rechazó la consulta de métricas de anuncios.'
MOTIVO_SIN_ADS_MANAGEMENT = 'Falta el permiso ads_management: pídelo en App Review.'
MOTIVO_RECHAZO_ESCRITURA = 'Meta rechazó el anuncio{codigo}.'
CODIGOS_PERMISO_ESCRITURA = range(200, 300)


def _normalizar_account_id(ad_account_id: str) -> str:
    """Asegura el prefijo act_ que exige la Marketing API."""
    aid = (ad_account_id or '').strip()
    if not aid:
        return ''
    return aid if aid.startswith('act_') else f'act_{aid}'


def es_limite_de_meta(codigo) -> bool:
    """Códigos de error de Meta por límite de consultas (app, usuario, página, insights y casos de uso de negocio)."""
    return isinstance(codigo, int) and codigo in CODIGOS_LIMITE


def motivo_de_error(error) -> str:
    """Texto fijo para la persona a partir del error de `_get`; nunca el mensaje crudo de Meta."""
    codigo, subcodigo = error.get('codigo'), error.get('subcodigo')
    if codigo == CODIGO_PARAMETRO and subcodigo == SUBCODIGO_DEMASIADOS_DATOS:
        return MOTIVO_RANGO
    if es_limite_de_meta(codigo):
        return MOTIVO_LIMITE
    if codigo in CODIGOS_SIN_PERMISO:
        return MOTIVO_SIN_PERMISO
    if codigo == CODIGO_TOKEN_VENCIDO:
        return MOTIVO_VENCIDA
    if codigo is None:
        return MOTIVO_SIN_RESPUESTA
    return MOTIVO_RECHAZO


def motivo_de_escritura(error) -> str:
    """Texto fijo para un POST que falló: el de `motivo_de_error`, salvo un error de permiso (códigos 10 y 200–299, que
    con un token de solo lectura es la falta de `ads_management`) y un rechazo, que nombra el código de Meta."""
    codigo, subcodigo = error.get('codigo'), error.get('subcodigo')
    if codigo in CODIGOS_SIN_PERMISO or (isinstance(codigo, int) and codigo in CODIGOS_PERMISO_ESCRITURA):
        return MOTIVO_SIN_ADS_MANAGEMENT
    motivo = motivo_de_error(error)
    if motivo != MOTIVO_RECHAZO:
        return motivo
    detalle = f' (código {codigo}' + (f', subcódigo {subcodigo}' if subcodigo else '') + ')' if codigo else ''
    return MOTIVO_RECHAZO_ESCRITURA.format(codigo=detalle)


def leer_uso(cabeceras) -> dict:
    """{'porcentaje', 'espera_min'} con el mayor uso que Meta informa en sus cabeceras (0 a 100).

    `espera_min` sale de `estimated_time_to_regain_access` (minutos). Cabeceras ausentes o mal formadas
    cuentan como 0: nunca lanza."""
    porcentaje, espera = 0, 0
    normalizadas = {str(k).lower(): v for k, v in dict(cabeceras or {}).items()}
    for nombre in CABECERAS_USO:
        try:
            valor = json.loads(normalizadas.get(nombre) or 'null')
        except (TypeError, ValueError):
            continue
        bloques = []
        if isinstance(valor, dict) and nombre == 'x-business-use-case-usage':
            for lista in valor.values():
                bloques.extend(b for b in (lista if isinstance(lista, list) else []) if isinstance(b, dict))
        elif isinstance(valor, dict):
            bloques.append(valor)
        for bloque in bloques:
            for clave in CLAVES_USO:
                if isinstance(bloque.get(clave), (int, float)):
                    porcentaje = max(porcentaje, bloque[clave])
            if isinstance(bloque.get('estimated_time_to_regain_access'), (int, float)):
                espera = max(espera, bloque['estimated_time_to_regain_access'])
    return {'porcentaje': min(100, int(porcentaje)), 'espera_min': int(espera)}


def valor_accion(lista, tipos) -> Optional[float]:
    """`value` de la primera acción de `tipos` (en ese orden de preferencia) que aparezca en `actions` o
    `action_values`. Meta repite la misma compra como omni_purchase, purchase y el evento del píxel: por eso
    no se suman tipos distintos. None si no aparece ninguno (no es lo mismo que 0: Meta no la informó)."""
    tipos = (tipos,) if isinstance(tipos, str) else tuple(tipos)
    filas = [f for f in (lista or []) if isinstance(f, dict)]
    for tipo in tipos:
        for fila in filas:
            if fila.get('action_type') == tipo:
                if fila.get('value') in (None, ''):
                    return None
                try:
                    return float(fila['value'])
                except (TypeError, ValueError):
                    return None
    return None


class MetaAdsService:
    """Wrapper de la Marketing API atado a una ConfigMeta."""

    def __init__(self, config_meta):
        self.config = config_meta
        self.ultimo_uso = {'porcentaje': 0, 'espera_min': 0}
        self.ad_account_id = _normalizar_account_id(getattr(config_meta, 'ad_account_id', ''))
        self.token = (getattr(config_meta, 'ads_access_token', '') or
                      getattr(config_meta, 'access_token', '') or '')

    @property
    def configurado(self) -> bool:
        return bool(self.ad_account_id and self.token)

    @property
    def id_valido(self) -> bool:
        """act_ seguido solo de números; con otro valor (por ejemplo «admin») no se llama a Meta."""
        return bool(re.fullmatch(r'act_\d+', self.ad_account_id or ''))

    def _get(self, path: str, params: dict) -> dict:
        params = dict(params or {})
        params['access_token'] = self.token
        url = f'{GRAPH_API_BASE}/{path}'
        try:
            resp = requests.get(url, params=params, timeout=TIMEOUT)
        except requests.RequestException as ex:
            logger.warning('Marketing API error de red (%s)', type(ex).__name__)
            return {'error': True, 'message': f'Error de red al consultar la API de anuncios de Meta ({type(ex).__name__}).'}
        self.ultimo_uso = leer_uso(getattr(resp, 'headers', None))
        try:
            data = resp.json()
        except ValueError:
            return {'error': True, 'message': f'Respuesta no-JSON ({resp.status_code}).'}
        if resp.status_code >= 400 or 'error' in data:
            error = (data.get('error') or {}) if isinstance(data, dict) else {}
            msg = error.get('message') if isinstance(error, dict) else None
            codigo = error.get('code') if isinstance(error, dict) else None
            subcodigo = error.get('error_subcode') if isinstance(error, dict) else None
            return {'error': True, 'message': msg or f'HTTP {resp.status_code}', 'codigo': codigo,
                    'subcodigo': subcodigo, 'limite': es_limite_de_meta(codigo)}
        return data

    def _post(self, path: str, datos: dict) -> dict:
        datos = dict(datos or {})
        datos['access_token'] = self.token
        url = f'{GRAPH_API_BASE}/{path}'
        try:
            resp = requests.post(url, data=datos, timeout=TIMEOUT)
        except requests.RequestException as ex:
            logger.warning('Marketing API: el POST a %s no llegó (%s)', path.split('/')[-1], type(ex).__name__)
            return {'error': True, 'message': MOTIVO_SIN_RESPUESTA, 'motivo': MOTIVO_SIN_RESPUESTA, 'codigo': None}
        self.ultimo_uso = leer_uso(getattr(resp, 'headers', None))
        try:
            data = resp.json()
        except ValueError:
            data = {'error': {'message': f'HTTP {resp.status_code}'}}
        if resp.status_code >= 400 or not isinstance(data, dict) or 'error' in data:
            error = (data.get('error') or {}) if isinstance(data, dict) else {}
            error = error if isinstance(error, dict) else {}
            fallo = {'error': True, 'codigo': error.get('code'), 'subcodigo': error.get('error_subcode'),
                     'limite': es_limite_de_meta(error.get('code'))}
            fallo['motivo'] = fallo['message'] = motivo_de_escritura(fallo)
            logger.warning('Marketing API: el POST a %s falló (código %s)', path.split('/')[-1], fallo['codigo'])
            return fallo
        return data

    def escribir(self, path: str, datos: dict) -> dict:
        """Único POST a la Marketing API: crea o cambia algo en la cuenta publicitaria. Sin `act_` válido o sin token no
        llama a Meta. Devuelve la respuesta de Meta o {'error': True, 'motivo', 'message', 'codigo', 'subcodigo'}."""
        if not self.id_valido:
            return {'error': True, 'message': MOTIVO_ID_INVALIDO, 'motivo': MOTIVO_ID_INVALIDO, 'codigo': None}
        if not self.token:
            return {'error': True, 'message': MOTIVO_VENCIDA, 'motivo': MOTIVO_VENCIDA, 'codigo': None}
        return self._post(path, datos)

    def listar_conjuntos(self, limite: int = 200) -> dict:
        """Conjuntos de anuncios de la cuenta con su campaña y su presupuesto (solo metadatos)."""
        if not self.id_valido:
            return {'error': True, 'message': MOTIVO_ID_INVALIDO, 'motivo': MOTIVO_ID_INVALIDO}
        data = self._get(f'{self.ad_account_id}/adsets', {
            'fields': 'id,name,campaign_id,status,effective_status,daily_budget,lifetime_budget,end_time',
            'limit': limite,
        })
        if data.get('error'):
            return data
        return {'error': False, 'rows': data.get('data', [])}

    def buscar_interes(self, texto: str) -> Optional[dict]:
        """{'id', 'name'} del primer interés de Meta que coincide con `texto`, o None."""
        if not (texto or '').strip():
            return None
        data = self._get('search', {'type': 'adinterest', 'q': texto.strip()[:60], 'limit': 1})
        filas = [f for f in (data.get('data') or []) if isinstance(f, dict) and f.get('id')] if not data.get('error') else []
        return {'id': str(filas[0]['id']), 'name': str(filas[0].get('name') or texto)[:100]} if filas else None

    def probar_conexion(self) -> dict:
        """Verifica que el token pueda leer la cuenta publicitaria."""
        if not self.ad_account_id:
            return {'error': True, 'message': 'Falta el ID de la cuenta publicitaria (act_XXXX).'}
        if not self.id_valido:
            return {'error': True, 'message': MOTIVO_ID_INVALIDO, 'motivo': MOTIVO_ID_INVALIDO}
        if not self.token:
            return {'error': True, 'message': 'No hay token disponible para anuncios.'}
        data = self._get(self.ad_account_id, {
            'fields': 'name,account_status,currency,amount_spent,business_name',
        })
        if data.get('error'):
            return data
        return {
            'error': False,
            'name': data.get('name'),
            'currency': data.get('currency'),
            'account_status': data.get('account_status'),
            'amount_spent': data.get('amount_spent'),
            'business_name': data.get('business_name'),
        }

    def info_anuncio(self, ad_id: str) -> dict:
        """Devuelve nombre del anuncio + adset + campaña para un ad_id."""
        if not ad_id:
            return {'error': True, 'message': 'ad_id vacío.'}
        data = self._get(str(ad_id), {
            'fields': 'name,effective_status,campaign{id,name},adset{id,name}',
        })
        if data.get('error'):
            return data
        campaign = data.get('campaign') or {}
        adset = data.get('adset') or {}
        return {
            'error': False,
            'ad_id': ad_id,
            'ad_name': data.get('name'),
            'effective_status': data.get('effective_status'),
            'campaign_id': campaign.get('id'),
            'campaign_name': campaign.get('name'),
            'adset_id': adset.get('id'),
            'adset_name': adset.get('name'),
        }

    def listar_campanas(self, limite: int = 200) -> dict:
        """Lista las campañas publicitarias de la cuenta (para conocerlas).

        Solo metadatos (sin gasto): nombre, objetivo, estado y fechas. El gasto
        sale de `insights(level='campaign')`, que es otra llamada.
        """
        if not self.ad_account_id:
            return {'error': True, 'message': 'Falta el ID de la cuenta publicitaria (act_XXXX).'}
        if not self.id_valido:
            return {'error': True, 'message': MOTIVO_ID_INVALIDO, 'motivo': MOTIVO_ID_INVALIDO}
        if not self.token:
            return {'error': True, 'message': 'No hay token disponible para anuncios.'}
        data = self._get(f'{self.ad_account_id}/campaigns', {
            'fields': 'id,name,objective,status,effective_status,start_time,stop_time,daily_budget,lifetime_budget',
            'limit': limite,
        })
        if data.get('error'):
            return data
        return {'error': False, 'rows': data.get('data', [])}

    def insights(self, date_preset: str = 'maximum', time_range: Optional[dict] = None,
                 level: str = 'ad', ad_ids: Optional[list] = None, time_increment: Optional[int] = None,
                 max_paginas: int = MAX_PAGINAS) -> dict:
        """Trae métricas de gasto/resultados de la cuenta (por anuncio por defecto).

        `time_range`: {'since': 'YYYY-MM-DD', 'until': 'YYYY-MM-DD'} (tiene prioridad sobre date_preset).
        `ad_ids`: filtra a anuncios puntuales. `time_increment=1`: una fila por anuncio y día.
        Devuelve {'error': False, 'rows', 'parcial', 'motivo', 'uso'} o, si falla la primera página,
        {'error': True, 'message', 'motivo', 'codigo', 'subcodigo', 'limite', 'uso'} con un texto fijo
        (`motivo_de_error`), sin el error crudo de Meta. `parcial` es True si se cortó por el tope de páginas,
        por el uso informado por Meta o por un error después de la primera página (las filas traídas se
        devuelven igual). Demasiados datos (código 100, subcódigo 1487534) no cuenta como freno: el motivo pide
        un rango de fechas más corto."""
        if not self.ad_account_id:
            return {'error': True, 'message': 'Falta el ID de la cuenta publicitaria.'}
        if not self.id_valido:
            return {'error': True, 'message': MOTIVO_ID_INVALIDO, 'motivo': MOTIVO_ID_INVALIDO}
        params = {
            'level': level,
            'fields': CAMPOS_INSIGHTS,
            'limit': LIMITE_FILAS,
            'use_unified_attribution_setting': 'true',
        }
        if time_range:
            params['time_range'] = json.dumps(time_range)
        else:
            params['date_preset'] = date_preset
        if time_increment:
            params['time_increment'] = int(time_increment)
        if ad_ids:
            params['filtering'] = json.dumps([{
                'field': 'ad.id', 'operator': 'IN', 'value': list(ad_ids),
            }])
        filas, paginas, parcial, motivo = [], 0, False, ''
        while True:
            data = self._get(f'{self.ad_account_id}/insights', params)
            if data.get('error'):
                motivo = motivo_de_error(data)
                if not filas:
                    return {'error': True, 'message': motivo, 'motivo': motivo, 'codigo': data.get('codigo'),
                            'subcodigo': data.get('subcodigo'), 'limite': bool(data.get('limite')), 'uso': self.ultimo_uso}
                parcial = True
                if data.get('limite'):
                    motivo = MOTIVO_FRENO
                elif motivo != MOTIVO_RANGO:
                    motivo = MOTIVO_CORTE
                break
            filas.extend(f for f in (data.get('data') or []) if isinstance(f, dict))
            paginas += 1
            paginacion = data.get('paging') or {}
            cursor = (paginacion.get('cursors') or {}).get('after')
            if not paginacion.get('next') or not cursor:
                break
            if paginas >= max_paginas:
                parcial, motivo = True, MOTIVO_PAGINAS
                break
            if self.ultimo_uso.get('porcentaje', 0) >= TOPE_USO:
                parcial, motivo = True, MOTIVO_FRENO
                break
            params['after'] = cursor
        return {'error': False, 'rows': filas, 'parcial': parcial, 'motivo': motivo, 'uso': self.ultimo_uso}


def ads_service_para_sesion(sesion) -> Optional[MetaAdsService]:
    """Helper: devuelve el servicio de ads si la sesión es Meta y tiene config."""
    cfg = getattr(sesion, 'config_meta', None)
    if not cfg:
        return None
    return MetaAdsService(cfg)


TTL_CACHE_HORAS = 24


def resolver_anuncio(config_meta, ad_id, refrescar: bool = False):
    """Devuelve (o resuelve y cachea) los nombres de un anuncio por su ad_id.

    Cache-first: si hay una fila reciente en AnuncioMetaCache la devuelve sin
    pegarle a Meta. Si no existe (o está vencida / refrescar=True) y hay config
    de ads, consulta la Marketing API y actualiza la caché. Nunca lanza: ante
    cualquier fallo devuelve la caché previa o None.
    """
    from .models import AnuncioMetaCache
    ad_id = (ad_id or '').strip()
    if not ad_id:
        return None

    cache = AnuncioMetaCache.objects.filter(ad_id=ad_id).first()
    fresca = bool(
        cache and cache.ultima_sync and
        cache.ultima_sync > timezone.now() - timedelta(hours=TTL_CACHE_HORAS)
    )
    if cache and fresca and not refrescar:
        return cache

    if not config_meta:
        return cache

    svc = MetaAdsService(config_meta)
    if not svc.configurado:
        return cache

    info = svc.info_anuncio(ad_id)
    if info.get('error'):
        logger.info('No se pudo resolver ad_id=%s: %s', ad_id, info.get('message'))
        return cache

    defaults = {
        'ad_name': (info.get('ad_name') or '')[:300],
        'adset_id': (info.get('adset_id') or '')[:100],
        'adset_name': (info.get('adset_name') or '')[:300],
        'campaign_id': (info.get('campaign_id') or '')[:100],
        'campaign_name': (info.get('campaign_name') or '')[:300],
        'effective_status': (info.get('effective_status') or '')[:40],
        'ultima_sync': timezone.now(),
    }
    cache, _ = AnuncioMetaCache.objects.update_or_create(ad_id=ad_id, defaults=defaults)
    return cache


def nombres_de_anuncios(ad_ids) -> dict:
    """Lee SOLO de caché los nombres de una lista de ad_ids.

    Devuelve {ad_id: {'ad_name', 'campaign_name', 'campaign_id', 'adset_name'}}.
    No pega a Meta — pensado para Analytics (rápido). La caché se llena al abrir
    conversaciones.
    """
    from .models import AnuncioMetaCache
    ids = [str(a).strip() for a in (ad_ids or []) if a]
    if not ids:
        return {}
    out = {}
    for c in AnuncioMetaCache.objects.filter(ad_id__in=ids):
        out[c.ad_id] = {
            'ad_name': c.ad_name,
            'campaign_name': c.campaign_name,
            'campaign_id': c.campaign_id,
            'adset_name': c.adset_name,
        }
    return out
