"""Métricas diarias por red y de pauta: funciones puras, sin red ni base, para el colector y las pantallas.

Diseño: staging_diseno/propuestas/reportes_y_pauta.md (decisiones del dueño del 2026-12-01: tablas
`MetricaPublicacionDia`, `MetricaCuentaDia` y `MetricaAnuncioDia`; fotos 13 meses y el resto 37; atribución por el
último anuncio dentro de 28 días).

- `diferencias`: Instagram, Facebook y TikTok solo dan totales acumulados por publicación; lo que sumó un día es la
  foto de ese día menos la anterior (piso 0). El primer día solo se sabe si la publicación salió ese mismo día.
- `sumar`: suma por métrica sin inventar: None si ninguna fila trae esa métrica.
- `atribuir_ventas`: cada venta (tarjeta que pasó a ganado) va al ÚLTIMO anuncio que tocó al contacto antes de la
  venta y dentro de `VENTANA_VENTA`; sin anuncio en la ventana queda en `sin_anuncio`. Una tarjeta cuenta una vez.
- `resumen_por`: gasto, chats, ventas, valor, costo por chat y por venta por anuncio o por campaña. El valor solo se
  suma en la moneda de la cuenta publicitaria; las otras monedas van aparte y sin convertir.
- `limites_de_retencion`: hasta qué día se borra.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from dateutil.relativedelta import relativedelta
from django.utils import timezone

METRICAS_PUBLICACION = ('me_gusta', 'comentarios', 'compartidos', 'guardados', 'vistas', 'alcance')
RETENCION_FOTOS_MESES = 13
RETENCION_MESES = 37
VENTANA_VENTA = timedelta(days=28)
MINIMO_CHATS = 10
MINIMO_VENTAS = 3
CENTAVO = Decimal('0.01')


def _dia(valor):
    """El día de una fecha. Una fecha y hora con zona pasa antes a la hora local activa (`TIME_ZONE` de la
    plataforma, America/Guayaquil): una publicación de las 21:00 locales es de ese día aunque en UTC ya sea el
    siguiente. Una fecha y hora sin zona se toma como hora local."""
    if isinstance(valor, datetime):
        return (timezone.localtime(valor) if timezone.is_aware(valor) else valor).date()
    return valor


def _decimal(valor):
    if valor is None or valor == '':
        return None
    try:
        return Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return None


def limites_de_retencion(hoy):
    """{'fotos': día, 'resto': día}: se borran las filas con `fecha` ANTERIOR a ese día."""
    hoy = _dia(hoy)
    return {'fotos': hoy - relativedelta(months=RETENCION_FOTOS_MESES), 'resto': hoy - relativedelta(months=RETENCION_MESES)}


def diferencias(fotos, publicada_en=None, metricas=METRICAS_PUBLICACION):
    """Lo que sumó cada día una publicación a partir de sus fotos de totales acumulados.

    `fotos`: iterable de (fecha, {métrica: total o None}) de UNA publicación, en cualquier orden; si hay dos fotos
    del mismo día manda la última de la lista. `publicada_en` puede venir con zona (Graph la da en UTC): se compara
    por día en hora local (`_dia`). Devuelve [{'fecha', 'valores', 'hueco'}] ordenado por fecha:
    - primer día: el total si la publicación salió ese mismo día (`publicada_en`); si no, None (no se sabe);
    - siguientes: total − total de la foto anterior, con piso 0 (las redes a veces bajan me gusta); None si falta
      alguno de los dos;
    - `hueco` es True si entre esta foto y la anterior faltan días: la diferencia se asigna al día de la foto nueva.
    """
    por_dia = {}
    for fecha, valores in fotos:
        por_dia[_dia(fecha)] = dict(valores or {})
    salida, anterior, dia_anterior = [], None, None
    salio = _dia(publicada_en) if publicada_en else None
    for dia in sorted(por_dia):
        actuales = por_dia[dia]
        valores = {}
        for metrica in metricas:
            hoy = actuales.get(metrica)
            if anterior is None:
                valores[metrica] = hoy if (hoy is not None and salio == dia) else None
            else:
                ayer = anterior.get(metrica)
                valores[metrica] = None if hoy is None or ayer is None else max(0, hoy - ayer)
        hueco = dia_anterior is not None and (dia - dia_anterior).days > 1
        salida.append({'fecha': dia, 'valores': valores, 'hueco': hueco})
        anterior, dia_anterior = actuales, dia
    return salida


def sumar(filas, metricas=METRICAS_PUBLICACION):
    """{métrica: suma} de varias filas {métrica: valor o None}; None si ninguna fila trae esa métrica."""
    totales = {metrica: None for metrica in metricas}
    for fila in filas:
        for metrica in metricas:
            valor = (fila or {}).get(metrica)
            if valor is not None:
                totales[metrica] = (totales[metrica] or 0) + valor
    return totales


def costo_por(gasto, cantidad):
    """gasto ÷ cantidad redondeado a centavos; None si no hay gasto conocido o la cantidad es 0."""
    gasto = _decimal(gasto)
    if gasto is None or not cantidad:
        return None
    return (gasto / Decimal(cantidad)).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def contar_chats(anuncios_de_toques):
    """Counter {anuncio_id: chats} a partir de los `anuncio_id` de los toques de tipo anuncio del periodo.

    La repetición dentro de 24 horas ya la descarta `origen_campana.registrar_toque`; aquí no se vuelve a filtrar."""
    return Counter(str(anuncio) for anuncio in anuncios_de_toques if anuncio)


def atribuir_ventas(toques, ventas, ventana=VENTANA_VENTA):
    """Reparte las ventas entre anuncios por el último anuncio antes de la venta.

    `toques`: iterable de (contacto_id, fecha, anuncio_id) de tipo anuncio (con fecha y hora).
    `ventas`: iterable de dicts con 'tarjeta', 'contacto', 'fecha' (cuando pasó a ganado), 'valor' y 'moneda'.
    Una tarjeta que pasó a ganado dos veces cuenta una sola vez, con su primera fecha. Los toques y las ventas sin
    contacto (None) se descartan: no se pueden unir.
    Devuelve {'por_anuncio': {anuncio_id: [venta, ...]}, 'sin_anuncio': [venta, ...]}.
    """
    por_contacto = defaultdict(list)
    for contacto, fecha, anuncio in toques:
        if contacto is not None and anuncio and fecha is not None:
            por_contacto[contacto].append((fecha, str(anuncio)))
    for lista in por_contacto.values():
        lista.sort()
    primeras = {}
    for venta in ventas:
        if venta.get('contacto') is None:
            continue
        actual = primeras.get(venta['tarjeta'])
        if actual is None or venta['fecha'] < actual['fecha']:
            primeras[venta['tarjeta']] = venta
    resultado = {'por_anuncio': defaultdict(list), 'sin_anuncio': []}
    for venta in sorted(primeras.values(), key=lambda v: (v['fecha'], str(v['tarjeta']))):
        candidatos = [anuncio for fecha, anuncio in por_contacto.get(venta['contacto'], [])
                      if venta['fecha'] - ventana <= fecha <= venta['fecha']]
        if candidatos:
            resultado['por_anuncio'][candidatos[-1]].append(venta)
        else:
            resultado['sin_anuncio'].append(venta)
    resultado['por_anuncio'] = dict(resultado['por_anuncio'])
    return resultado


def resumen_por(gastos, chats, ventas_por_anuncio, moneda, grupo=None):
    """Filas de reporte por anuncio, o por lo que devuelva `grupo(anuncio_id)` (p. ej. su campaña).

    `gastos`: {anuncio_id: gasto} (None o ausente = gasto desconocido, por ejemplo sin permiso `ads_read`).
    `chats`: {anuncio_id: chats}. `ventas_por_anuncio`: el 'por_anuncio' de `atribuir_ventas`.
    `moneda`: la de la cuenta publicitaria; las ventas en otra moneda van en 'valor_otras' sin convertir.
    Devuelve {grupo: {'gasto', 'chats', 'ventas', 'valor', 'valor_otras', 'costo_chat', 'costo_venta',
    'pocos_chats', 'pocas_ventas', 'gasto_incompleto'}}. `gasto_incompleto` es True si algún anuncio del grupo trajo
    chats o ventas sin gasto conocido: el costo del grupo sale con menos gasto del real y la pantalla debe decirlo.
    """
    grupo = grupo or (lambda anuncio: anuncio)
    filas = {}
    anuncios = set(gastos) | set(chats) | set(ventas_por_anuncio)
    for anuncio in sorted(anuncios, key=str):
        clave = grupo(anuncio)
        fila = filas.setdefault(clave, {'gasto': None, 'chats': 0, 'ventas': 0, 'valor': Decimal('0'), 'valor_otras': {},
                                        'gasto_incompleto': False})
        gasto = _decimal(gastos.get(anuncio))
        if gasto is not None:
            fila['gasto'] = (fila['gasto'] or Decimal('0')) + gasto
        elif chats.get(anuncio) or ventas_por_anuncio.get(anuncio):
            fila['gasto_incompleto'] = True
        fila['chats'] += int(chats.get(anuncio) or 0)
        for venta in ventas_por_anuncio.get(anuncio, []):
            fila['ventas'] += 1
            valor = _decimal(venta.get('valor')) or Decimal('0')
            if (venta.get('moneda') or moneda) == moneda:
                fila['valor'] += valor
            else:
                otras = fila['valor_otras']
                otras[venta['moneda']] = otras.get(venta['moneda'], Decimal('0')) + valor
    for fila in filas.values():
        fila['costo_chat'] = costo_por(fila['gasto'], fila['chats'])
        fila['costo_venta'] = costo_por(fila['gasto'], fila['ventas'])
        fila['pocos_chats'] = fila['chats'] < MINIMO_CHATS
        fila['pocas_ventas'] = fila['ventas'] < MINIMO_VENTAS
    return filas
