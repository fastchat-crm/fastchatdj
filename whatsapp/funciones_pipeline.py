"""Tablero del pipeline de ventas (`/crm/pipeline/`, vista `view_pipeline.pipelineView`).

Cada columna (etapa) trae sus primeras `POR_COLUMNA` tarjetas y «Cargar más» pide las siguientes con la acción GET
`cards_etapa`. Las cuentas y los montos por etapa salen de una sola consulta agrupada (`totales_por_etapa`); las
tarjetas, de una consulta con LIMIT por etapa con `select_related`, así el tablero no crece en consultas con las
tarjetas. Los filtros de red (`red`) y de texto (`q`) se aplican en la base y viajan en la URL.
"""
from django.db.models import Count, Max, Min, Q, Sum
from django.template.defaultfilters import floatformat
from django.utils import timezone

from core.funciones import encrypt_sesion_id
from . import notas_actividades as na
from .permisos_sesion import cards_pipeline_visibles

POR_COLUMNA = 20
MAXIMO_TEXTO = 80

CANAL_PIPELINE = {
    'whatsapp': {'label': 'WhatsApp', 'icono': 'fab fa-whatsapp', 'inbox': '/conversaciones/whatsapp/abiertas/'},
    'instagram': {'label': 'Instagram', 'icono': 'fab fa-instagram', 'inbox': '/conversaciones/instagram/abiertas/'},
    'messenger': {'label': 'Messenger', 'icono': 'fab fa-facebook-messenger', 'inbox': '/conversaciones/facebook/abiertas/'},
    'tiktok': {'label': 'TikTok', 'icono': 'fab fa-tiktok', 'inbox': '/conversaciones/tiktok/abiertas/'},
    'otro': {'label': 'Otro', 'icono': 'fa fa-comment', 'inbox': '/conversaciones/'},
}
REDES_FILTRO = ('whatsapp', 'instagram', 'messenger', 'tiktok')


def canal_de_conversacion(conv):
    canal = (conv.contacto.canal or 'whatsapp') if conv.contacto_id else 'whatsapp'
    return canal if canal in CANAL_PIPELINE else 'otro'


def url_ir_conversacion(token):
    return f'/conversaciones/?conv={token}'


def filtros(parametros):
    """Los filtros del tablero leídos de la URL: red conocida o vacía y texto recortado."""
    red = (parametros.get('red') or '').strip()
    return {'red': red if red in REDES_FILTRO else '', 'q': (parametros.get('q') or '').strip()[:MAXIMO_TEXTO]}


def cards_filtradas(usuario, red='', q=''):
    """Las tarjetas activas que el usuario ve, con el filtro de red y el de texto (nombre, número o nota)."""
    cards = cards_pipeline_visibles(usuario).filter(status=True)
    if red == 'whatsapp':
        cards = cards.filter(Q(conversacion__contacto__canal__in=('whatsapp', '')) | Q(conversacion__contacto__isnull=True))
    elif red:
        cards = cards.filter(conversacion__contacto__canal=red)
    if q:
        cards = cards.filter(Q(conversacion__contacto__contacto_nombre__icontains=q)
                             | Q(conversacion__contacto__contacto_numero__icontains=q) | Q(nota__icontains=q))
    return cards


def totales_por_etapa(cards, etapas):
    """{etapa_id: {'n', 'valor', 'moneda_min', 'moneda_max'}} en una consulta agrupada. Las monedas son las de las
    tarjetas con monto: si la mínima y la máxima coinciden en todas las etapas abiertas, hay una sola moneda."""
    con_monto = Q(valor_estimado__gt=0)
    filas = (cards.filter(etapa__in=etapas).order_by().values('etapa_id')
             .annotate(n=Count('id'), valor=Sum('valor_estimado'),
                       moneda_min=Min('moneda', filter=con_monto), moneda_max=Max('moneda', filter=con_monto)))
    return {fila['etapa_id']: fila for fila in filas}


def decorar(cards, etapa, ahora):
    """Lo que pinta `_card.html` además del modelo: enlace a la conversación, canal, semáforo y si el lead sigue vivo."""
    cerrada = etapa.es_ganado or etapa.es_perdido
    for card in cards:
        conv = card.conversacion
        canal = canal_de_conversacion(conv)
        card.url_ir = url_ir_conversacion(encrypt_sesion_id(conv.id))
        card.canal_slug = canal
        card.canal_label = CANAL_PIPELINE[canal]['label']
        card.canal_icono = CANAL_PIPELINE[canal]['icono']
        card.sem = None if cerrada else na.semaforo(card.proximo_paso, ahora)
        card.lead_vivo = (not conv.conversacion_finalizada
                          and bool(conv.fecha_hora_expira and conv.fecha_hora_expira > ahora))
    return cards


def tramo_de_etapa(cards, etapa, desde=0, limite=POR_COLUMNA, ahora=None):
    """`limite` tarjetas de `etapa` a partir de `desde` y el `desde` del tramo siguiente (None si no quedan). Una
    consulta: pide una fila de más para saber si hay otra página. El orden termina en `id` para que el desplazamiento
    sea estable entre pedidos."""
    try:
        desde = max(0, int(desde or 0))
    except (TypeError, ValueError):
        desde = 0
    consulta = (na.semaforo_de_cards(cards.filter(etapa=etapa))
                .select_related('conversacion__contacto', 'usuario_creacion')
                .order_by('orden_en_etapa', '-fecha_cambio_etapa', '-id'))
    filas = list(consulta[desde:desde + limite + 1])
    siguiente = desde + limite if len(filas) > limite else None
    return decorar(filas[:limite], etapa, ahora or timezone.now()), siguiente


def tablero(usuario, pipeline, red='', q='', ahora=None):
    """Columnas del tablero (primer tramo de cada etapa con su cuenta y su monto) y el resumen de la barra."""
    ahora = ahora or timezone.now()
    etapas = list(pipeline.etapas.filter(status=True).order_by('orden', 'id'))
    cards = cards_filtradas(usuario, red, q)
    totales = totales_por_etapa(cards, etapas)
    columnas = []
    for etapa in etapas:
        total = totales.get(etapa.id) or {}
        n = total.get('n') or 0
        filas, siguiente = tramo_de_etapa(cards, etapa, 0, POR_COLUMNA, ahora) if n else ([], None)
        columnas.append({'etapa': etapa, 'cards': filas, 'n': n, 'total_valor': total.get('valor') or 0,
                         'siguiente': siguiente})
    abiertas = [totales.get(c['etapa'].id) or {} for c in columnas if not (c['etapa'].es_ganado or c['etapa'].es_perdido)]
    monedas = {m for t in abiertas for m in (t.get('moneda_min'), t.get('moneda_max')) if m}
    return {
        'columnas': columnas,
        'resumen_pipeline': {
            'tarjetas': sum(c['n'] for c in columnas),
            'abiertas': sum(t.get('n') or 0 for t in abiertas),
            'valor': sum((t.get('valor') or 0) for t in abiertas),
            'moneda': monedas.pop() if len(monedas) == 1 else '',
        },
    }


def monto(valor):
    return floatformat(valor, 2)
