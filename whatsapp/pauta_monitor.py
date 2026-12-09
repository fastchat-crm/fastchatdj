"""Pauta con IA, lote P2a (Monitor): alertas y oportunidades de la pauta de Meta con reglas fijas, y la lectura con IA
que solo las explica. Nunca llama a Meta ni escribe en Meta: lee lo que el colector ya guardó.

- Reglas puras (`hallazgos_de_cuenta`), sin ORM, probadas con datos inventados: costo por chat sube, gasta sin chats,
  cansancio del anuncio, mejor creativo y datos incompletos. Umbrales en `umbrales()` (dos se pueden fijar en
  `ParametroSistema`, sin migración; los demás son fijos).
- `revisar_cuentas` corre al final de `cron_jobs/recolectar_metricas.py --pauta` y guarda `HallazgoPauta` sin duplicar:
  si ya hay uno igual del mismo anuncio en los últimos 7 días, se actualiza.
- `leer_con_ia` pide a Lucía (analista de Equipos de marca, `crm/equipos_marca_motor.pedir`: clave de uso general, topes
  de la marca, de la clave y globales, 10 pedidos por hora) una explicación por hallazgo, con un tope propio de
  `MAX_LECTURAS_DIA` lecturas por cuenta publicitaria al día. Cada texto se descarta si cita un número que no está en su
  evidencia (`numeros_coinciden`).
Diseño: staging_diseno/propuestas/pauta_con_ia.md § 3; documento: .ai/docs/metricas_diarias.md § Pauta con IA.
"""
import json
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.utils import timezone

from . import metricas_diarias as md

logger = logging.getLogger(__name__)

UMBRALES_POR_DEFECTO = {
    'costo_chat_pct': 30, 'minimo_chats_semana': 5, 'gasto_minimo': 5,
    'dias_sin_chats': 3, 'veces_sin_chats': 2,
    'frecuencia_cansancio': 3.5, 'baja_ctr_pct': 20, 'impresiones_minimas': 1000,
    'dias_mejor': 14, 'minimo_chats_mejor': 10, 'mejor_bajo_pct': 25,
}
PARAMETROS_UMBRAL = {'costo_chat_pct': 'pauta_umbral_costo_chat_pct',
                     'frecuencia_cansancio': 'pauta_frecuencia_cansancio'}
DIAS_LECTURA = 28
DIAS_SIN_REPETIR = 7
MAX_HALLAZGOS_IA = 20
MAX_LECTURAS_DIA = 3
MAX_PEDIDO_IA = 3800
MAX_TEXTO_IA = 600
TTL_ESTADO = 3 * 24 * 3600
NIVEL_DE_TIPO = {'costo_chat_sube': 'alerta', 'gasta_sin_chats': 'alerta', 'cansancio': 'alerta',
                 'mejor_creativo': 'oportunidad', 'datos_incompletos': 'aviso'}
TEXTO_ESTADO_COLECTA = {'parcial': 'quedó parcial', 'sin_permiso': 'quedó sin permiso', 'sin_conexion': 'quedó sin conexión',
                        'error': 'terminó con un error', 'sin_datos': 'no se hizo'}
MESES_CORTOS = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')
TEXTO_IA_NO_DISPONIBLE = 'La explicación con IA no está disponible ahora.'
TEXTO_LIMITE_LECTURAS = f'Ya se usaron las {MAX_LECTURAS_DIA} lecturas con IA de hoy para esta cuenta publicitaria. Vuelve mañana.'
TEXTO_SIN_HALLAZGOS = 'No hay alertas ni oportunidades recientes que leer en esta cuenta publicitaria.'
NUMERO = re.compile(r'(?<![\w.,])\d+(?:[.,]\d+)*')


class ErrorLectura(Exception):
    """Aviso para la persona, en español y sin claves, modelos ni costos. `estado` (`crm.ia_disponible.Estado`), cuando
    la IA de la plataforma no está disponible para la marca, deja que la vista muestre al administrador su versión."""

    def __init__(self, mensaje='', estado=None):
        super().__init__(mensaje)
        self.estado = estado


# ----------------------------------------------------------------------------------------------------------------
# Umbrales y formatos
# ----------------------------------------------------------------------------------------------------------------

def umbrales():
    """Los umbrales vigentes: los de `UMBRALES_POR_DEFECTO`, con los que el Administrador haya fijado en ParametroSistema."""
    valores = dict(UMBRALES_POR_DEFECTO)
    try:
        from seguridad.models import ParametroSistema
        for clave, parametro in PARAMETROS_UMBRAL.items():
            valor = ParametroSistema.valor_de(parametro, None)
            if valor not in (None, '') and float(valor) > 0:
                valores[clave] = float(valor)
    except Exception:
        logger.exception('Pauta con IA: no se pudieron leer los umbrales; se usan los de siempre')
    return valores


def _dinero(valor):
    return float(Decimal(valor).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def _redondo(valor, decimales=1):
    return None if valor is None else float(Decimal(str(valor)).quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP))


def fecha_corta(valor):
    if isinstance(valor, str):
        valor = datetime.strptime(valor, '%Y-%m-%d').date()
    return f'{valor.day} {MESES_CORTOS[valor.month - 1]}'


def numero(valor, decimales=2):
    from .resultados import numero as formatear
    return formatear(valor, decimales) if valor is not None else ''


# ----------------------------------------------------------------------------------------------------------------
# Reglas puras
# ----------------------------------------------------------------------------------------------------------------

def _periodo(filas, chats, desde, hasta):
    """Sumas de un anuncio entre dos fechas: gasto, chats propios, chats según Meta, impresiones, clics, frecuencia
    aproximada (ponderada por impresiones) y clics por cada 100 impresiones."""
    gasto, impresiones, clics, chats_meta, peso, con_frecuencia = Decimal('0'), 0, 0, None, Decimal('0'), 0
    propios = 0
    fechas = set()
    for fila in filas:
        if not desde <= fila['fecha'] <= hasta:
            continue
        fechas.add(fila['fecha'])
        gasto += Decimal(fila.get('gasto') or 0)
        impresiones += int(fila.get('impresiones') or 0)
        clics += int(fila.get('clics') or 0)
        if fila.get('chats_meta') is not None:
            chats_meta = (chats_meta or 0) + int(fila['chats_meta'])
        if fila.get('frecuencia') is not None and fila.get('impresiones'):
            peso += Decimal(str(fila['frecuencia'])) * int(fila['impresiones'])
            con_frecuencia += int(fila['impresiones'])
    anuncio = filas[0]['anuncio_id'] if filas else ''
    for (ad, dia), cantidad in chats.items():
        if ad == anuncio and desde <= dia <= hasta:
            propios += cantidad
    return {'desde': desde, 'hasta': hasta, 'gasto': gasto, 'chats': propios, 'chats_meta': chats_meta,
            'impresiones': impresiones, 'clics': clics,
            'frecuencia': (peso / con_frecuencia) if con_frecuencia else None,
            'ctr': (Decimal(clics) * 100 / impresiones) if impresiones else None}


def _ev_semana(periodo, costo=None):
    return {'desde': periodo['desde'].isoformat(), 'hasta': periodo['hasta'].isoformat(), 'gasto': _dinero(periodo['gasto']),
            'chats': periodo['chats'], 'costo_chat': None if costo is None else _dinero(costo),
            'chats_meta': periodo['chats_meta'], 'frecuencia': _redondo(periodo['frecuencia'], 2),
            'impresiones': periodo['impresiones'], 'clics': periodo['clics'], 'ctr': _redondo(periodo['ctr'], 2)}


def _hallazgo(tipo, fila, desde, hasta, evidencia):
    fila = fila or {}
    return {'tipo': tipo, 'nivel': NIVEL_DE_TIPO[tipo], 'anuncio_id': fila.get('anuncio_id', ''),
            'anuncio_nombre': fila.get('anuncio_nombre', ''), 'campana_id': fila.get('campana_id', ''),
            'campana_nombre': fila.get('campana_nombre', ''), 'conjunto_id': fila.get('conjunto_id', ''),
            'conjunto_nombre': fila.get('conjunto_nombre', ''), 'desde': desde, 'hasta': hasta, 'evidencia': evidencia}


def _por_anuncio(filas):
    grupos = defaultdict(list)
    for fila in filas:
        grupos[fila['anuncio_id']].append(fila)
    for lista in grupos.values():
        lista.sort(key=lambda f: f['fecha'])
    return grupos


def _moneda(filas):
    return (Counter(f.get('moneda') for f in filas if f.get('moneda')).most_common(1) or [('', 0)])[0][0] or 'USD'


def costo_promedio_cuenta(grupos, chats, desde, hasta):
    """Gasto de los anuncios que trajeron chats ÷ sus chats, entre dos fechas (como "Resultados de pauta"); None sin chats."""
    gasto, total = Decimal('0'), 0
    for lista in grupos.values():
        periodo = _periodo(lista, chats, desde, hasta)
        if periodo['chats']:
            gasto += periodo['gasto']
            total += periodo['chats']
    return md.costo_por(gasto, total)


def abre_chat(lista, abren_chat):
    """Un anuncio abre chat si alguna vez trajo un chat propio o si Meta lo mide como conversación (dio un número de
    chats en un día con gasto)."""
    if not lista:
        return False
    if lista[0]['anuncio_id'] in abren_chat:
        return True
    return any(f.get('chats_meta') is not None and Decimal(f.get('gasto') or 0) > 0 for f in lista)


def regla_costo_chat_sube(grupos, chats, u, hoy, moneda):
    actual_desde, actual_hasta = hoy - timedelta(days=7), hoy - timedelta(days=1)
    previa_desde, previa_hasta = hoy - timedelta(days=14), hoy - timedelta(days=8)
    salida = []
    for lista in grupos.values():
        previa = _periodo(lista, chats, previa_desde, previa_hasta)
        actual = _periodo(lista, chats, actual_desde, actual_hasta)
        if min(previa['chats'], actual['chats']) < u['minimo_chats_semana']:
            continue
        if min(previa['gasto'], actual['gasto']) < Decimal(str(u['gasto_minimo'])):
            continue
        costo_previo, costo_actual = md.costo_por(previa['gasto'], previa['chats']), md.costo_por(actual['gasto'], actual['chats'])
        if not costo_previo:
            continue
        subida = (costo_actual - costo_previo) * 100 / costo_previo
        if subida <= Decimal(str(u['costo_chat_pct'])):
            continue
        salida.append(_hallazgo('costo_chat_sube', lista[-1], previa_desde, actual_hasta, {
            'moneda': moneda, 'semana_anterior': _ev_semana(previa, costo_previo), 'semana_actual': _ev_semana(actual, costo_actual),
            'subida_pct': _redondo(subida, 1), 'umbral_pct': u['costo_chat_pct'], 'minimo_chats': u['minimo_chats_semana'],
            'usa_ultimos_dias': True}))
    return salida


def regla_gasta_sin_chats(grupos, chats, u, hoy, moneda, abren_chat):
    dias = int(u['dias_sin_chats'])
    desde, hasta = hoy - timedelta(days=dias), hoy - timedelta(days=1)
    promedio = costo_promedio_cuenta(grupos, chats, hoy - timedelta(days=DIAS_LECTURA), hasta)
    if not promedio:
        return []
    limite = promedio * Decimal(str(u['veces_sin_chats']))
    salida = []
    for lista in grupos.values():
        if not abre_chat(lista, abren_chat):
            continue
        periodo = _periodo(lista, chats, desde, hasta)
        if periodo['chats'] or periodo['gasto'] <= limite:
            continue
        por_dia = [{'fecha': f['fecha'].isoformat(), 'gasto': _dinero(f.get('gasto') or 0), 'chats': 0}
                   for f in lista if desde <= f['fecha'] <= hasta]
        salida.append(_hallazgo('gasta_sin_chats', lista[-1], desde, hasta, {
            'moneda': moneda, 'dias': por_dia, 'gasto': _dinero(periodo['gasto']), 'chats': 0,
            'chats_meta': periodo['chats_meta'], 'costo_chat_promedio_cuenta': _dinero(promedio),
            'veces': u['veces_sin_chats'], 'limite': _dinero(limite), 'cantidad_dias': dias, 'usa_ultimos_dias': True}))
    return salida


def regla_cansancio(grupos, chats, u, hoy):
    actual_desde, actual_hasta = hoy - timedelta(days=7), hoy - timedelta(days=1)
    previa_desde, previa_hasta = hoy - timedelta(days=14), hoy - timedelta(days=8)
    salida = []
    for lista in grupos.values():
        previa = _periodo(lista, chats, previa_desde, previa_hasta)
        actual = _periodo(lista, chats, actual_desde, actual_hasta)
        if min(previa['impresiones'], actual['impresiones']) < u['impresiones_minimas']:
            continue
        if actual['frecuencia'] is None or actual['frecuencia'] < Decimal(str(u['frecuencia_cansancio'])):
            continue
        if not previa['ctr']:
            continue
        baja = (previa['ctr'] - actual['ctr']) * 100 / previa['ctr']
        if baja <= Decimal(str(u['baja_ctr_pct'])):
            continue
        salida.append(_hallazgo('cansancio', lista[-1], previa_desde, actual_hasta, {
            'semana_anterior': _ev_semana(previa), 'semana_actual': _ev_semana(actual), 'baja_ctr_pct': _redondo(baja, 1),
            'umbral_frecuencia': u['frecuencia_cansancio'], 'umbral_baja_pct': u['baja_ctr_pct'], 'por_cada': 100,
            'frecuencia_aproximada': True, 'usa_ultimos_dias': True}))
    return salida


def regla_mejor_creativo(grupos, chats, u, hoy, moneda):
    dias = int(u['dias_mejor'])
    desde, hasta = hoy - timedelta(days=dias), hoy - timedelta(days=1)
    promedio = costo_promedio_cuenta(grupos, chats, desde, hasta)
    if not promedio:
        return []
    tope = promedio * (Decimal('100') - Decimal(str(u['mejor_bajo_pct']))) / 100
    candidatos = []
    for lista in grupos.values():
        periodo = _periodo(lista, chats, desde, hasta)
        if periodo['chats'] < u['minimo_chats_mejor']:
            continue
        costo = md.costo_por(periodo['gasto'], periodo['chats'])
        if costo is not None and costo <= tope:
            candidatos.append((costo, -periodo['chats'], lista[0]['anuncio_id'], lista, periodo))
    if not candidatos:
        return []
    costo, _menos, _id, lista, periodo = min(candidatos, key=lambda c: c[:3])
    return [_hallazgo('mejor_creativo', lista[-1], desde, hasta, {
        'moneda': moneda, 'costo_chat': _dinero(costo), 'promedio_cuenta': _dinero(promedio), 'chats': periodo['chats'],
        'gasto': _dinero(periodo['gasto']), 'bajo_pct': _redondo((promedio - costo) * 100 / promedio, 1),
        'umbral_pct': u['mejor_bajo_pct'], 'minimo_chats': u['minimo_chats_mejor'], 'cantidad_dias': dias,
        'usa_ultimos_dias': True})]


def datos_incompletos(estado_colecta, hoy):
    """El aviso si la última colecta de pauta no quedó completa (o no hubo ninguna); None si está completa."""
    if estado_colecta is not None and estado_colecta.get('estado') == 'completo':
        return None
    estado = (estado_colecta or {}).get('estado') or 'sin_datos'
    ayer = hoy - timedelta(days=1)
    return _hallazgo('datos_incompletos', None, ayer, ayer, {
        'estado': estado, 'texto_estado': TEXTO_ESTADO_COLECTA.get(estado, 'no quedó completa'),
        'fecha': ayer.isoformat(), 'motivo': (estado_colecta or {}).get('motivo', '')[:300]})


def hallazgos_de_cuenta(filas, chats, u, hoy, estado_colecta=None, abren_chat=frozenset()):
    """Los hallazgos de una cuenta publicitaria.

    filas: [{anuncio_id, anuncio_nombre, campana_id, campana_nombre, conjunto_id, conjunto_nombre, fecha, gasto,
    impresiones, clics, frecuencia, chats_meta, moneda}] de `MetricaAnuncioDia`; chats: {(anuncio_id, fecha): n} de
    `ToqueCampana`; estado_colecta: {estado, motivo} de la última colecta; abren_chat: anuncios que alguna vez trajeron
    un chat propio. Con datos incompletos solo sale ese aviso: las demás reglas de la cuenta no se calculan."""
    aviso = datos_incompletos(estado_colecta, hoy)
    if aviso is not None:
        return [aviso]
    filas = [f for f in filas if f['fecha'] < hoy]
    grupos = _por_anuncio(filas)
    moneda = _moneda(filas)
    return (regla_costo_chat_sube(grupos, chats, u, hoy, moneda) + regla_gasta_sin_chats(grupos, chats, u, hoy, moneda, abren_chat)
            + regla_cansancio(grupos, chats, u, hoy) + regla_mejor_creativo(grupos, chats, u, hoy, moneda))


def anuncios_sin_chat(filas, abren_chat, hoy, dias=3):
    """Nombres de los anuncios con gasto reciente que no abren chat (llevan a la web, por ejemplo): no entran en "Gasta sin chats"."""
    nombres = []
    for lista in _por_anuncio([f for f in filas if hoy - timedelta(days=dias) <= f['fecha'] < hoy]).values():
        if sum(Decimal(f.get('gasto') or 0) for f in lista) > 0 and not abre_chat(lista, abren_chat):
            nombres.append(lista[-1].get('anuncio_nombre') or f"Anuncio {lista[-1]['anuncio_id']}")
    return sorted(nombres)


# ----------------------------------------------------------------------------------------------------------------
# Texto de cada hallazgo (lo escribe el sistema, no la IA)
# ----------------------------------------------------------------------------------------------------------------

def _semana_en_texto(semana, moneda):
    return (f"del {fecha_corta(semana['desde'])} al {fecha_corta(semana['hasta'])} se gastaron {moneda} {numero(semana['gasto'])} "
            f"y llegaron {semana['chats']} chats ({moneda} {numero(semana['costo_chat'])} por chat)")


def describir(tipo, nombre, evidencia):
    """{'titulo', 'evidencia': [líneas], 'nota'} en palabras simples, a partir de la evidencia guardada."""
    ev = evidencia or {}
    nombre = nombre or 'este anuncio'
    moneda = ev.get('moneda', '')
    nota = 'Los últimos 3 días pueden cambiar: Meta corrige sus cifras.' if ev.get('usa_ultimos_dias') else ''
    if tipo == 'costo_chat_sube':
        previa, actual = ev.get('semana_anterior', {}), ev.get('semana_actual', {})
        lineas = ['D' + _semana_en_texto(previa, moneda)[1:] + '.', 'D' + _semana_en_texto(actual, moneda)[1:] + '.']
        if previa.get('frecuencia') is not None and actual.get('frecuencia') is not None:
            lineas.append(f"Frecuencia aproximada: {numero(previa['frecuencia'], 1)} y {numero(actual['frecuencia'], 1)}.")
        return {'titulo': f'El costo por chat de "{nombre}" subió {numero(ev.get("subida_pct"), 0)} %.', 'evidencia': lineas, 'nota': nota}
    if tipo == 'gasta_sin_chats':
        dias = ', '.join(f"{fecha_corta(d['fecha'])}: {moneda} {numero(d['gasto'])}" for d in ev.get('dias', []))
        lineas = [f"En los últimos {ev.get('cantidad_dias', 3)} días gastó {moneda} {numero(ev.get('gasto'))} y tuvo 0 chats ({dias}).",
                  f"El costo por chat promedio de la cuenta es {moneda} {numero(ev.get('costo_chat_promedio_cuenta'))}; "
                  f"la alerta salta por encima de {moneda} {numero(ev.get('limite'))}."]
        if ev.get('chats_meta') is not None:
            lineas.append(f"Meta cuenta {ev['chats_meta']} chats en esos días.")
        return {'titulo': f'"{nombre}" gasta y no trae chats.', 'evidencia': lineas, 'nota': nota}
    if tipo == 'cansancio':
        previa, actual = ev.get('semana_anterior', {}), ev.get('semana_actual', {})
        lineas = [f"Frecuencia aproximada de la última semana: {numero(actual.get('frecuencia'), 1)} (la semana anterior, "
                  f"{numero(previa.get('frecuencia'), 1)}).",
                  f"Clics por cada 100 impresiones: {numero(previa.get('ctr'))} del {fecha_corta(previa['desde'])} al "
                  f"{fecha_corta(previa['hasta'])} y {numero(actual.get('ctr'))} del {fecha_corta(actual['desde'])} al "
                  f"{fecha_corta(actual['hasta'])} (bajó {numero(ev.get('baja_ctr_pct'), 0)} %)."]
        nota = ('La frecuencia de 7 días es aproximada: se promedia la de cada día según sus impresiones. ' + nota).strip()
        return {'titulo': f'"{nombre}" muestra cansancio: la misma gente lo ve muchas veces.', 'evidencia': lineas, 'nota': nota}
    if tipo == 'mejor_creativo':
        lineas = [f"En los últimos {ev.get('cantidad_dias', 14)} días trajo {ev.get('chats')} chats a {moneda} "
                  f"{numero(ev.get('costo_chat'))} por chat.",
                  f"El promedio de la cuenta es {moneda} {numero(ev.get('promedio_cuenta'))} por chat: "
                  f"{numero(ev.get('bajo_pct'), 0)} % menos."]
        return {'titulo': f'"{nombre}" es tu mejor anuncio.', 'evidencia': lineas, 'nota': nota}
    if tipo == 'datos_incompletos':
        lineas = [f"La colecta de pauta del {fecha_corta(ev.get('fecha'))} {ev.get('texto_estado', 'no quedó completa')}."]
        if ev.get('motivo'):
            lineas.append(ev['motivo'])
        lineas.append('Mientras falten datos, las demás alertas de esta cuenta no se calculan.')
        return {'titulo': 'Faltan datos de tu pauta.', 'evidencia': lineas, 'nota': ''}
    return {'titulo': 'Hallazgo de pauta.', 'evidencia': [], 'nota': ''}


# ----------------------------------------------------------------------------------------------------------------
# Validación de la IA: cada número citado debe estar en la evidencia
# ----------------------------------------------------------------------------------------------------------------

def _candidatos(token):
    """Las lecturas posibles de un número escrito: con coma o punto decimal y con punto o coma de miles."""
    salida = set()
    if ',' in token and '.' in token:
        decimal = ',' if token.rfind(',') > token.rfind('.') else '.'
        miles = '.' if decimal == ',' else ','
        salida.add(token.replace(miles, '').replace(decimal, '.'))
    else:
        separador = ',' if ',' in token else ('.' if '.' in token else '')
        if not separador:
            salida.add(token)
        else:
            partes = token.split(separador)
            if len(partes) == 2:
                salida.add(partes[0] + '.' + partes[1])
            if all(len(p) == 3 for p in partes[1:]):
                salida.add(''.join(partes))
    valores = set()
    for texto in salida:
        try:
            valores.add(Decimal(texto))
        except InvalidOperation:
            continue
    return valores


def numeros_de_texto(texto):
    return [m.group() for m in NUMERO.finditer(str(texto or ''))]


def numeros_de_evidencia(*valores):
    """Todos los números de la evidencia (también los de las fechas y los nombres que lleva)."""
    numeros = set()

    def recorrer(valor):
        if isinstance(valor, bool) or valor is None:
            return
        if isinstance(valor, (int, float, Decimal)):
            numeros.add(abs(Decimal(str(valor))))
        elif isinstance(valor, str):
            for token in numeros_de_texto(valor.replace('-', ' ')):
                numeros.update(_candidatos(token))
        elif isinstance(valor, dict):
            for dato in valor.values():
                recorrer(dato)
        elif isinstance(valor, (list, tuple)):
            for dato in valor:
                recorrer(dato)

    for valor in valores:
        recorrer(valor)
    return numeros


def _coincide(candidato, permitidos):
    decimales = max(0, -candidato.as_tuple().exponent)
    margen = Decimal(5).scaleb(-(decimales + 1)) + Decimal('0.0000001')
    return any(abs(valor - candidato) <= margen for valor in permitidos)


def numeros_coinciden(texto, evidencia, *extras):
    """True si cada número que cita `texto` está en la evidencia (o en `extras`, como el nombre del anuncio), con el
    redondeo con que lo escribió: 1,55 puede citarse como 1,6 o 1,5; 48,1 como 48. Un número inventado da False."""
    permitidos = numeros_de_evidencia(evidencia, *extras)
    for token in numeros_de_texto(texto):
        candidatos = _candidatos(token)
        if not candidatos or not any(_coincide(c, permitidos) for c in candidatos):
            return False
    return True


# ----------------------------------------------------------------------------------------------------------------
# Lectura de la base y guardado (cron)
# ----------------------------------------------------------------------------------------------------------------

def _inicio(dia):
    valor = datetime.combine(dia, time.min)
    return timezone.make_aware(valor) if settings.USE_TZ else valor


def datos_de_cuenta(sesion, act, hoy):
    """(filas, chats, estado_colecta, abren_chat) de la cuenta publicitaria `act` cuya dueña es `sesion`. Los chats salen
    de los toques de las cuentas del mismo dueño.

    El estado de la colecta se guarda por sesión, no por `act_` (`MetricaCuentaDia` es única por sesión, fuente y día;
    ver `colector_metricas.guardar_pauta`): se lee el último intento de pauta de la sesión dueña. Si algún día una sesión
    llegara a ser dueña de dos `act_`, las dos compartirían ese estado."""
    from .models import MetricaAnuncioDia, MetricaCuentaDia, SesionWhatsApp, ToqueCampana
    desde = hoy - timedelta(days=DIAS_LECTURA)
    campos = ('anuncio_id', 'anuncio_nombre', 'campana_id', 'campana_nombre', 'conjunto_id', 'conjunto_nombre', 'fecha',
              'gasto', 'impresiones', 'clics', 'frecuencia', 'chats_meta', 'moneda')
    filas = list(MetricaAnuncioDia.objects.filter(cuenta_publicitaria=act, sesion=sesion, status=True, fecha__gte=desde,
                                                  fecha__lt=hoy).values(*campos))
    sesiones = SesionWhatsApp.objects.filter(status=True, usuario_id=sesion.usuario_id)
    anuncios = {f['anuncio_id'] for f in filas}
    toques = ToqueCampana.objects.filter(status=True, tipo='anuncio', anuncio_id__in=anuncios, contacto__sesion__in=sesiones)
    chats = Counter((str(a), md._dia(f)) for a, f in toques.filter(fecha__gte=_inicio(desde), fecha__lt=_inicio(hoy))
                    .values_list('anuncio_id', 'fecha'))
    abren = set(toques.values_list('anuncio_id', flat=True).distinct())
    ultima = (MetricaCuentaDia.objects.filter(sesion=sesion, fuente='pauta', fecha__gte=hoy - timedelta(days=1),
                                              capturado_en__isnull=False).order_by('-capturado_en', '-id').first())
    estado = None if ultima is None else {'estado': ultima.estado, 'motivo': ultima.motivo}
    return filas, chats, estado, abren


def guardar_hallazgos(sesion, act, hallazgos, hoy):
    """Crea o actualiza cada hallazgo. Uno igual (mismo anuncio y tipo) de los últimos `DIAS_SIN_REPETIR` días se
    actualiza en vez de duplicarse; si cambió su evidencia, se borra la explicación de la IA, que citaba otros números.
    Su estado (Lo haré, Descartada) no cambia. Con la colecta completa, los hallazgos aún nuevos que no volvieron a salir
    hoy (mismo tipo y anuncio, avisos de datos incompletos incluidos) se retiran (status False); con datos incompletos no
    se retira nada, porque las reglas no se calcularon. Devuelve (creados, actualizados, retirados)."""
    from django.db import transaction
    from .models import HallazgoPauta
    creados = actualizados = retirados = 0
    incompletos = any(h['tipo'] == 'datos_incompletos' for h in hallazgos)
    salieron = {(h['tipo'], h['anuncio_id']) for h in hallazgos}
    with transaction.atomic():
        if not incompletos:
            for viejo in HallazgoPauta.objects.filter(status=True, cuenta_publicitaria=act, estado='nuevo').exclude(tipo='propuesta'):
                if (viejo.tipo, viejo.anuncio_id) not in salieron:
                    viejo.status = False
                    viejo.save(update_fields=['status'])
                    retirados += 1
        for h in hallazgos:
            existente = (HallazgoPauta.objects.filter(status=True, cuenta_publicitaria=act, anuncio_id=h['anuncio_id'],
                                                      tipo=h['tipo'], hasta__gte=desde_recientes(hoy))
                         .order_by('-hasta', '-id').first())
            campos = {k: h[k] for k in ('nivel', 'anuncio_nombre', 'campana_id', 'campana_nombre', 'conjunto_id',
                                        'conjunto_nombre', 'desde', 'hasta', 'evidencia')}
            if existente is None:
                HallazgoPauta.objects.create(sesion=sesion, cuenta_publicitaria=act, tipo=h['tipo'], anuncio_id=h['anuncio_id'], **campos)
                creados += 1
                continue
            cambio = existente.evidencia != h['evidencia']
            for clave, valor in campos.items():
                setattr(existente, clave, valor)
            existente.sesion = sesion
            if cambio:
                existente.texto_ia, existente.ia_leido_en = '', None
            existente.save()
            actualizados += 1
    return creados, actualizados, retirados


def desde_recientes(hoy):
    """Primer `hasta` que cuenta como reciente: los hallazgos de las revisiones de los últimos `DIAS_SIN_REPETIR` días
    (la de hoy cubre hasta ayer). Lo usan el guardado sin duplicados, la lista "Nuevas", el aviso de Resultados de pauta
    y "Leer con IA"."""
    return hoy - timedelta(days=DIAS_SIN_REPETIR)


def clave_revision(act):
    return f'pauta_ia:revision:{act}'


def clave_lecturas(act, dia):
    return f'pauta_ia:lecturas:{act}:{dia:%Y%m%d}'


def clave_ultima_lectura(act):
    return f'pauta_ia:ultima_lectura:{act}'


def revisar_cuenta(sesion, act, hoy, valores=None):
    from . import estado_compartido
    valores = valores or umbrales()
    filas, chats, estado, abren = datos_de_cuenta(sesion, act, hoy)
    hallazgos = hallazgos_de_cuenta(filas, chats, valores, hoy, estado, abren)
    creados, actualizados, retirados = guardar_hallazgos(sesion, act, hallazgos, hoy)
    resumen = {'cuenta': sesion.pk, 'cuenta_publicitaria': act, 'hallazgos': len(hallazgos), 'creados': creados,
               'actualizados': actualizados, 'retirados': retirados, 'sin_chat': anuncios_sin_chat(filas, abren, hoy)[:10],
               'en': timezone.now().isoformat(timespec='minutes'), 'error': ''}
    estado_compartido.set(clave_revision(act), resumen, ttl=TTL_ESTADO)
    return resumen


def revisar_cuentas(cuentas=None, hoy=None):
    """Revisa cada cuenta publicitaria (la dueña según el colector). Un error en una cuenta no frena las otras: queda en
    su resumen con el nombre del error, nunca el texto crudo. Nunca llama a Meta."""
    from . import estado_compartido
    from .colector_metricas import cuentas_de_pauta
    from .resultados import hoy_local
    hoy = hoy or hoy_local()
    valores = umbrales()
    resumen = []
    for act, sesion in cuentas_de_pauta(cuentas):
        try:
            resumen.append(revisar_cuenta(sesion, act, hoy, valores))
        except Exception as ex:
            logger.exception('Pauta con IA: falló la revisión de %s', act)
            fila = {'cuenta': sesion.pk, 'cuenta_publicitaria': act, 'hallazgos': 0, 'creados': 0, 'actualizados': 0,
                    'retirados': 0, 'sin_chat': [], 'en': timezone.now().isoformat(timespec='minutes'), 'error': type(ex).__name__}
            estado_compartido.set(clave_revision(act), fila, ttl=TTL_ESTADO)
            resumen.append(fila)
    return resumen


# ----------------------------------------------------------------------------------------------------------------
# Lectura con IA (Lucía, analista)
# ----------------------------------------------------------------------------------------------------------------

def para_leer(hallazgos):
    """Los hallazgos que se mandan a la IA (sin avisos de datos, máximo `MAX_HALLAZGOS_IA`)."""
    return [h for h in hallazgos if h.tipo != 'datos_incompletos'][:MAX_HALLAZGOS_IA]


def armar_pedido(hallazgos):
    """El pedido para Lucía: solo los hallazgos con su evidencia (sin datos de personas), recortado a `MAX_PEDIDO_IA`
    caracteres quitando hallazgos del final si hace falta."""
    encabezado = ('Explica en palabras simples cada hallazgo de la pauta de Meta y sugiere qué hacer, en español y sin voseo. '
                  'Usa solo los números de su evidencia, escritos igual. No inventes cifras ni fechas. '
                  'Responde con JSON: hallazgos[{id, explicacion, recomendacion}] (uno por id, cada texto de hasta 300 '
                  'caracteres), mejores_piezas[], recomendaciones[] y proxima_prueba.\nHallazgos:\n')
    lista = [{'id': h.pk, 'tipo': h.get_tipo_display(), 'anuncio': h.anuncio_nombre or h.anuncio_id, 'evidencia': h.evidencia}
             for h in hallazgos]
    while lista:
        pedido = encabezado + json.dumps(lista, ensure_ascii=False, separators=(',', ':'))
        if len(pedido) <= MAX_PEDIDO_IA:
            return pedido, [d['id'] for d in lista]
        lista.pop()
    return '', []


def perfil_de(sesion):
    from crm.models import PerfilNegocioIA
    return PerfilNegocioIA.objects.filter(usuario_id=sesion.usuario_id, status=True).first()


ESTRUCTURA_LECTURA = ('JSON con: hallazgos[{id, explicacion, recomendacion}], mejores_piezas[], recomendaciones[] y '
                      'proxima_prueba.')


def especialista_de_lectura(analista):
    """El analista con la estructura de salida de la lectura de pauta: `hallazgos` es una lista de objetos con el `id` de
    cada hallazgo (la de Lucía, "hallazgos[]", la deja como lista de textos). Se cambia en una copia en memoria: el
    especialista guardado no se toca. Sin los ejemplos de la base, que muestran la otra forma."""
    import copy
    experto = copy.copy(analista['base'])
    experto.estructura_salida, experto.ejemplos = ESTRUCTURA_LECTURA, []
    return {**analista, 'base': experto}


def items_por_id(datos, ids):
    """{id: item} de los elementos de `datos['hallazgos']` que son objetos con un `id` pedido; vacío si la respuesta
    tiene otra forma (por ejemplo, una lista de textos)."""
    items = {}
    for item in (datos or {}).get('hallazgos') or []:
        if not isinstance(item, dict):
            continue
        try:
            clave = int(item.get('id'))
        except (TypeError, ValueError):
            continue
        if clave in ids and clave not in items:
            items[clave] = item
    return items


def devolver_lectura(act, dia):
    """Devuelve la lectura contada cuando la IA no explicó nada (falló o respondió con otra forma)."""
    from . import estado_compartido
    estado_compartido.incr(clave_lecturas(act, dia), ttl=26 * 3600, cantidad=-1)


def contar_lectura(act, dia):
    """Suma una lectura del día a la cuenta publicitaria y avisa si pasó el máximo (contador en el estado compartido)."""
    from . import estado_compartido
    if estado_compartido.incr(clave_lecturas(act, dia), ttl=26 * 3600) > MAX_LECTURAS_DIA:
        raise ErrorLectura(TEXTO_LIMITE_LECTURAS)


def lecturas_de_hoy(act, dia):
    from . import estado_compartido
    return min(int(estado_compartido.get(clave_lecturas(act, dia)) or 0), MAX_LECTURAS_DIA)


def leer_con_ia(hallazgos, act, hoy):
    """Pide a Lucía la explicación de `hallazgos` (ya filtrados por el alcance de quien pulsa) y guarda cada texto que
    pasa `numeros_coinciden`. Devuelve {'explicados', 'descartados'}; lanza `ErrorLectura` con un texto para la persona.
    Ninguna escritura en Meta."""
    from crm import equipos_marca as eq
    from crm import equipos_marca_motor as motor
    from . import estado_compartido
    elegidos = para_leer(hallazgos)
    if not elegidos:
        raise ErrorLectura(TEXTO_SIN_HALLAZGOS)
    perfil = perfil_de(elegidos[0].sesion)
    if perfil is None:
        raise ErrorLectura(TEXTO_IA_NO_DISPONIBLE)
    marca_equipo, base = eq.equipo_de(perfil)
    especialistas = {e['rol']: e for e in eq.especialistas_de(base, marca_equipo)} if base is not None else {}
    analista = especialistas.get('analista')
    if analista is None or not analista['activo']:
        raise ErrorLectura(TEXTO_IA_NO_DISPONIBLE)
    pedido, ids = armar_pedido(elegidos)
    if not ids:
        raise ErrorLectura(TEXTO_IA_NO_DISPONIBLE)
    contar_lectura(act, hoy)
    try:
        motor.limite_de_pruebas(perfil)
        resultado = motor.pedir(especialista_de_lectura(analista), base, motor.datos_de_marca(perfil, marca_equipo), pedido,
                                perfil=perfil)
    except motor.ErrorMotor as error:
        devolver_lectura(act, hoy)
        logger.info('Pauta con IA: la lectura de %s no se hizo (%s)', act, error)
        estado = getattr(error, 'estado', None)
        raise ErrorLectura(str(error) if estado is not None else TEXTO_IA_NO_DISPONIBLE, estado=estado)
    items = items_por_id(resultado.datos, set(ids))
    if not items:
        devolver_lectura(act, hoy)
        logger.info('Pauta con IA: la respuesta de la IA para %s no trajo ningún hallazgo por id', act)
        raise ErrorLectura(TEXTO_IA_NO_DISPONIBLE)
    por_id = {h.pk: h for h in elegidos if h.pk in ids}
    explicados = descartados = 0
    ahora = timezone.now()
    for clave, item in items.items():
        hallazgo = por_id[clave]
        explicacion = motor.limpiar_dato(item.get('explicacion'), MAX_TEXTO_IA)
        recomendacion = motor.limpiar_dato(item.get('recomendacion'), MAX_TEXTO_IA)
        texto = '\n\n'.join(t for t in (explicacion, recomendacion) if t)
        if texto and numeros_coinciden(texto, hallazgo.evidencia, hallazgo.anuncio_nombre, hallazgo.campana_nombre,
                                       hallazgo.desde.isoformat(), hallazgo.hasta.isoformat()):
            hallazgo.texto_ia, hallazgo.ia_leido_en = texto, ahora
            explicados += 1
        else:
            hallazgo.texto_ia, hallazgo.ia_leido_en = '', None
            descartados += 1
        hallazgo.save(update_fields=['texto_ia', 'ia_leido_en'])
    estado_compartido.set(clave_ultima_lectura(act), {
        'en': ahora.isoformat(timespec='minutes'), 'clave': motor.etiqueta_clave(resultado.clave), 'modelo': resultado.modelo,
        'explicados': explicados, 'descartados': descartados,
        'tokens': resultado.tokens_entrada + resultado.tokens_salida}, ttl=TTL_ESTADO)
    return {'explicados': explicados, 'descartados': descartados}
