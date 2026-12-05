"""Esquema y validación de cada parte del Constructor con IA (lote C1: ventas, etiquetas y respuestas). Lo usa la salida
de la IA y también las plantillas por rubro. Lo que no valida se descarta (o se corrige, en los colores) y deja un
aviso en español para el cliente. Ver .ai/docs/constructor_ia.md.
"""
import math
import re

from core.validadores import es_color_hex
from crm.equipos_marca_motor import limpiar_dato

PARTES_C1 = ('ventas', 'etiquetas', 'respuestas')
RUBROS = ('restaurante', 'clinica', 'tienda', 'servicios', 'educacion', 'otro')
FUENTES = ('texto', 'entrevista', 'plantilla')
PREGUNTAS = (
    '¿A qué se dedica tu negocio y en qué ciudad estás?',
    '¿Qué vendes? Nombra tus tres productos o servicios principales.',
    '¿Quién es tu cliente típico?',
    '¿Cómo vendes hoy, desde el primer mensaje hasta el cobro?',
    '¿Qué te preguntan siempre tus clientes?',
    '¿Cómo quieres sonar: cercano, formal, alegre o directo?',
)
MAX_TEXTO = 4000
MAX_RESPUESTA = 600
MAX_INDICACION = 300
MAX_CITA = 300
LIMITES = {
    'pipeline_nombre': 60, 'pipeline_descripcion': 200, 'etapa_nombre': 60, 'etapas_min': 3, 'etapas_max': 8,
    'etiquetas_max': 12, 'etiqueta_nombre': 40, 'etiqueta_descripcion': 150,
    'respuestas_max': 15, 'respuesta_titulo': 80, 'respuesta_cuerpo': 1000,
}
COLOR_ETAPA = '#6c757d'
COLOR_ETIQUETA = '#0d6efd'
MONEDA = (r'usd|us\$|eur|d[oó]lares?|euros?|soles?|pesos?|bol[ií]vares?|quetzales?|colones?|lempiras?|reales?'
          r'|guaran[ií]es|córdobas?|cordobas?')
PRECIO = re.compile(r'(?:[$€£]|us\$|s/\.?)\s?(\d[\d.,]*)|(\d[\d.,]*)\s?(?:' + MONEDA + r')\b', re.IGNORECASE)


class ErrorEntrada(Exception):
    """Lo que escribió el cliente no sirve para preparar; el mensaje es para mostrarlo."""


def _numero(texto):
    """Monto con dos decimales. Con punto y coma a la vez, el último es el decimal. Con un solo tipo: si se repite o
    lleva exactamente tres cifras detrás, es de miles ("1.000" y "1,000" son mil); si no, es el decimal ("12,50")."""
    limpio = texto.rstrip('.,')
    if '.' in limpio and ',' in limpio:
        decimal = '.' if limpio.rfind('.') > limpio.rfind(',') else ','
        entero, _, fraccion = limpio.rpartition(decimal)
        limpio = entero.replace('.', '').replace(',', '') + '.' + fraccion
    else:
        separador = '.' if '.' in limpio else ',' if ',' in limpio else ''
        if separador:
            partes = limpio.split(separador)
            if len(partes) > 2 or len(partes[-1]) == 3:
                limpio = ''.join(partes)
            else:
                limpio = partes[0] + '.' + partes[1]
    try:
        return f'{float(limpio):.2f}'
    except ValueError:
        return limpio


def precios_de(texto):
    """Montos con moneda que aparecen en `texto`, normalizados a dos decimales."""
    return [_numero(a or b) for a, b in PRECIO.findall(str(texto or ''))]


def _con_precio_inventado(textos, permitidos):
    return any(precio not in permitidos for texto in textos for precio in precios_de(texto))


def _texto(valor, maximo):
    return limpiar_dato(valor if isinstance(valor, str) else '', maximo)


def _cita(item):
    return _texto(item.get('evidencia') if isinstance(item, dict) else '', MAX_CITA)


def _numero_entero(valor, minimo, maximo, defecto):
    """Entero entre `minimo` y `maximo`; `defecto` si no es un número finito (el JSON de la IA puede traer 1e999, que
    llega como infinito)."""
    if isinstance(valor, float) and not math.isfinite(valor):
        return defecto
    try:
        return max(minimo, min(int(valor), maximo))
    except (TypeError, ValueError, OverflowError):
        return defecto


def validar_ventas(datos, permitidos=()):
    """{'nombre', 'descripcion', 'etapas', 'evidencia'} o None si no hay al menos 3 etapas válidas."""
    avisos = []
    if not isinstance(datos, dict):
        return None, ['La propuesta de pipeline no tuvo el formato esperado y se descartó.']
    nombre = _texto(datos.get('nombre'), LIMITES['pipeline_nombre'])
    descripcion = _texto(datos.get('descripcion'), LIMITES['pipeline_descripcion'])
    if not nombre:
        return None, ['La propuesta de pipeline no tenía nombre y se descartó.']
    etapas, vistos = [], set()
    crudas = datos.get('etapas') if isinstance(datos.get('etapas'), list) else []
    for cruda in crudas[:LIMITES['etapas_max'] * 2]:
        if not isinstance(cruda, dict):
            continue
        etapa_nombre = _texto(cruda.get('nombre'), LIMITES['etapa_nombre'])
        if not etapa_nombre or etapa_nombre.lower() in vistos:
            continue
        ganado, perdido = cruda.get('es_ganado') is True, cruda.get('es_perdido') is True
        if ganado and perdido:
            avisos.append(f'La etapa «{etapa_nombre}» era ganada y perdida a la vez; se descartó.')
            continue
        color = cruda.get('color')
        if not es_color_hex(color):
            avisos.append(f'La etapa «{etapa_nombre}» traía un color no válido; se usó gris.')
            color = COLOR_ETAPA
        vistos.add(etapa_nombre.lower())
        etapas.append({'nombre': etapa_nombre, 'color': color, 'es_ganado': ganado, 'es_perdido': perdido,
                       'probabilidad_cierre': _numero_entero(cruda.get('probabilidad_cierre'), 0, 100, 0)})
    if len(etapas) > LIMITES['etapas_max']:
        avisos.append(f'El pipeline traía más de {LIMITES["etapas_max"]} etapas; se dejaron las primeras.')
        etapas = etapas[:LIMITES['etapas_max']]
    if len(etapas) < LIMITES['etapas_min']:
        return None, avisos + ['La propuesta de pipeline tenía menos de 3 etapas válidas y se descartó.']
    if _con_precio_inventado([nombre, descripcion] + [e['nombre'] for e in etapas], permitidos):
        return None, avisos + ['La propuesta de pipeline traía un precio que no está en tus productos; se descartó.']
    if not any(e['es_ganado'] for e in etapas):
        avisos.append('Ninguna etapa marca la venta ganada; puedes marcarla después en el pipeline.')
    return {'nombre': nombre, 'descripcion': descripcion, 'etapas': etapas, 'evidencia': _cita(datos)}, avisos


def validar_etiquetas(datos, permitidos=()):
    avisos, etiquetas, vistos = [], [], set()
    crudas = datos.get('etiquetas') if isinstance(datos, dict) else datos
    if not isinstance(crudas, list):
        return [], ['La propuesta de etiquetas no tuvo el formato esperado y se descartó.']
    for cruda in crudas:
        if not isinstance(cruda, dict):
            continue
        nombre = _texto(cruda.get('nombre'), LIMITES['etiqueta_nombre'])
        if not nombre or nombre.lower() in vistos:
            continue
        descripcion = _texto(cruda.get('descripcion'), LIMITES['etiqueta_descripcion'])
        if _con_precio_inventado([nombre, descripcion], permitidos):
            avisos.append(f'La etiqueta «{nombre}» traía un precio y se descartó.')
            continue
        color = cruda.get('color')
        if not es_color_hex(color):
            avisos.append(f'La etiqueta «{nombre}» traía un color no válido; se usó azul.')
            color = COLOR_ETIQUETA
        if len(etiquetas) == LIMITES['etiquetas_max']:
            avisos.append(f'Se proponen como máximo {LIMITES["etiquetas_max"]} etiquetas; las demás se descartaron.')
            break
        vistos.add(nombre.lower())
        etiquetas.append({'nombre': nombre, 'color': color, 'descripcion': descripcion, 'evidencia': _cita(cruda)})
    return etiquetas, avisos


def validar_respuestas(datos, permitidos=()):
    avisos, respuestas, vistos = [], [], set()
    crudas = datos.get('respuestas') if isinstance(datos, dict) else datos
    if not isinstance(crudas, list):
        return [], ['La propuesta de respuestas no tuvo el formato esperado y se descartó.']
    for cruda in crudas:
        if not isinstance(cruda, dict):
            continue
        titulo = _texto(cruda.get('titulo'), LIMITES['respuesta_titulo'])
        cuerpo = _texto(cruda.get('cuerpo'), LIMITES['respuesta_cuerpo'])
        if not titulo or not cuerpo or titulo.lower() in vistos:
            continue
        if _con_precio_inventado([titulo, cuerpo], permitidos):
            avisos.append(f'La respuesta «{titulo}» traía un precio que no está en tus productos; se descartó. '
                          'Usa [precio] y complétalo tú.')
            continue
        if len(respuestas) == LIMITES['respuestas_max']:
            avisos.append(f'Se proponen como máximo {LIMITES["respuestas_max"]} respuestas; las demás se descartaron.')
            break
        vistos.add(titulo.lower())
        respuestas.append({'titulo': titulo, 'cuerpo': cuerpo, 'evidencia': _cita(cruda)})
    return respuestas, avisos


VALIDADORES = {'ventas': validar_ventas, 'etiquetas': validar_etiquetas, 'respuestas': validar_respuestas}


def validar_parte(parte, datos, permitidos=()):
    """(contenido validado, avisos). `permitidos`: precios (dos decimales) que el cliente cargó en sus productos."""
    if parte not in VALIDADORES:
        raise ValueError(f'Parte desconocida: {parte}')
    return VALIDADORES[parte](datos, frozenset(permitidos))


def limpiar_entrada(fuente, texto='', respuestas=None):
    """La entrada del cliente recortada y sin caracteres de control. Lanza `ErrorEntrada` si falta lo necesario."""
    if fuente not in FUENTES:
        raise ErrorEntrada('Elige cómo quieres contar tu negocio.')
    if fuente == 'texto':
        limpio = _texto(texto, MAX_TEXTO)
        if len(limpio) < 20:
            raise ErrorEntrada('Cuéntanos un poco más de tu negocio (al menos 20 caracteres).')
        return {'texto': limpio}
    if fuente == 'entrevista':
        lista = list(respuestas or [])[:len(PREGUNTAS)]
        limpias = [_texto(r, MAX_RESPUESTA) for r in lista] + [''] * (len(PREGUNTAS) - len(lista))
        if not any(limpias):
            raise ErrorEntrada('Responde al menos una de las preguntas.')
        return {'respuestas': limpias}
    return {}
