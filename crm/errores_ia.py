"""Clasificador único de los errores de los proveedores de IA.

`clasificar(error)` recibe la excepción (se recorre su cadena de causas), la respuesta HTTP, el cuerpo ya leído o un
texto, y devuelve una `Clasificacion` con una de seis clases:

- CREDENCIAL: 401, clave inválida o revocada.
- CUPO: saldo o cuota del período agotados de verdad.
- RITMO: 429 por velocidad (por segundo o por minuto), con o sin Retry-After.
- CONTENIDO: el filtro de seguridad del proveedor rechazó el texto.
- PASAJERO: tiempo de espera, 5xx o red.
- DESCONOCIDO: lo demás (modelo inexistente, permiso, solicitud mal formada, error propio).

Manda el código HTTP real; después los códigos de máquina del cuerpo (`error.code`, `error.type`, `error.status`,
`error_code`, `details.error_code`, `quotaId`); el texto solo decide cuando no hay nada de lo anterior, y un 401 o un
402 que solo aparecen en el texto no bastan sin una frase de credencial o de saldo. Ante la duda entre CUPO y RITMO se
elige RITMO, que no apaga nada. Este módulo no importa Django ni los SDK: no guarda, no avisa y no decide sobre la
clave; eso lo hace `crm.topes_ia.registrar_error_de_clave`.
Documentación y respuestas de ejemplo por proveedor: .ai/docs/errores_proveedor_ia.md.
"""
import math
import os
import re
import socket
import traceback
from collections import namedtuple
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

CREDENCIAL, CUPO, RITMO, CONTENIDO, PASAJERO, DESCONOCIDO = (
    'credencial', 'cupo', 'ritmo', 'contenido', 'pasajero', 'desconocido')
CLASES = (CREDENCIAL, CUPO, RITMO, CONTENIDO, PASAJERO, DESCONOCIDO)

Clasificacion = namedtuple('Clasificacion', 'clase codigo_http motivo espera_seg periodo', defaults=(None, '', None, ''))
SIN_CLASIFICAR = Clasificacion(DESCONOCIDO, None, 'sin_clasificar')

ETIQUETAS = {
    CREDENCIAL: 'Clave rechazada por el proveedor',
    CUPO: 'Sin saldo o sin cupo en el proveedor',
    RITMO: 'Límite de ritmo del proveedor',
    CONTENIDO: 'Texto bloqueado por el filtro del proveedor',
    PASAJERO: 'Falla pasajera del proveedor',
    DESCONOCIDO: 'Error no reconocido',
}

ESPERA_CORTA_MAX_SEG = 600
MAX_SALTOS = 6
MAX_PROFUNDIDAD = 6

CLAVES_DE_CODIGO = {'code', 'type', 'status', 'error_code', 'errorcode', 'reason', 'finish_reason', 'finishreason',
                    'block_reason', 'blockreason'}
CLAVES_DE_CUOTA = {'quotaid', 'quota_id'}
CLAVES_DE_ESPERA = {'retrydelay', 'retry_delay', 'retry_after', 'retryafter'}

F_CONTENIDO = {'content_filter', 'content_policy_violation', 'responsibleaipolicyviolation', 'modelarts.81011',
               'data_inspection_failed', 'datainspectionfailed', 'safety', 'prohibited_content', 'spii', 'blocklist',
               'image_safety', 'image_prohibited_content', 'content_blocked', 'recitation', 'moderation_blocked'}
T_CONTENIDO = ('content_filter', 'content filter', 'content_policy_violation', 'content policy',
               'content management policy', 'content exists risk', 'modelarts.81011', 'sensitive information',
               'responsibleaipolicyviolation', 'data_inspection_failed', 'prohibited_content', 'blocked by content',
               'response was blocked', 'prompt was blocked', 'blocked due to safety', 'blocked by safety',
               'block_reason', 'blockreason', 'finish_reason: safety', 'finishreason.safety', 'safety settings',
               'safety system', 'moderation system', 'flagged as potentially violating', 'inappropriate content')

F_CREDENCIAL = {'invalid_api_key', 'authentication_error', 'authentication', 'api_key_invalid', 'unauthenticated',
                'invalid_authentication', 'account_deactivated', 'api_key_expired', 'modelarts.81002',
                'modelarts.81003', 'apig.0301'}
T_CREDENCIAL = ('invalid_api_key', 'api_key_invalid', 'authentication_error', 'invalid x-api-key', 'incorrect api key',
                'invalid api key', 'api key not valid', 'api key is invalid', 'api key expired', 'reported as leaked',
                'unauthenticated', 'authentication fails', 'invalid authentication', 'invalid authorization',
                'account_deactivated', 'has been suspended', 'has been revoked', 'modelarts.81002', 'modelarts.81003',
                'apig.0301')
RE_CLAVE_INVALIDA = re.compile(
    r'(?:invalid|incorrect|not valid|expired|revoked|disabled|deactivated)[^.\n]{0,40}api[\s_-]?key|'
    r'api[\s_-]?key[^.\n]{0,60}(?:invalid|not valid|incorrect|expired|revoked|disabled|does not exist|not found)')

F_CUPO = {'insufficient_quota', 'insufficient_balance', 'insufficient_user_quota', 'billing_hard_limit_reached',
          'billing_not_active', 'billing_error', 'payment_required', 'quota_exceeded', 'enforced_spend_limit_reached',
          'arrearage', 'modelarts.81112'}
T_CUPO_FIRME = ('insufficient_quota', 'insufficient quota', 'insufficient_balance', 'insufficient balance',
                'insufficient credit', 'insufficient funds', 'credit balance is too low', 'credits are depleted',
                'prepayment credits', 'billing_hard_limit', 'billing hard limit', 'billing_not_active',
                'enforced_spend_limit_reached', 'payment required', 'usage limits', 'spend limit', 'spending limit',
                'spend cap', 'arrearage', 'account is not active', 'saldo insuficiente', 'modelarts.81112')
RE_CUPO_DEBIL = re.compile(r'\bquota\b|exceeded your current|plan and billing|billing details|out of credits?')

F_RITMO = {'rate_limit_exceeded', 'rate_limit_error', 'rate_limit_reached', 'too_many_requests', 'throttling',
           'throttled', 'limit_requests', 'modelarts.81101', 'modelarts.81103', 'modelarts.81111', 'modelarts.81114',
           'modelarts.81116', 'apig.0308'}
RE_RITMO = re.compile(r'rate[\s_-]?limit|too[\s_]many[\s_]requests|throttl|per[\s_-]?(?:minute|second|min\b|sec\b)|'
                      r'perminute|persecond|\brpm\b|\btpm\b|\bqps\b|resource[\s_]has[\s_]been[\s_]exhausted|'
                      r'resource_exhausted|slow down|modelarts\.811(?:01|03|11|14|16)|apig\.0308')
RE_DIARIO = re.compile(r'per[\s_-]?day|perday|\bdaily\b|\brpd\b|\btpd\b')
RE_MENSUAL = re.compile(r'per[\s_-]?month|permonth|\bmonthly\b')
RE_CUOTA_DIARIA_FIRME = re.compile(r'quota_?id\W+[\w-]*per_?day')

F_PASAJERO = {'overloaded_error', 'timeout_error', 'api_error', 'server_error', 'service_unavailable',
              'deadline_exceeded', 'unavailable', 'internal', 'engine_overloaded', 'modelarts.81102',
              'modelarts.81104', 'modelarts.81110'}
T_PASAJERO = ('timeout', 'timed out', 'deadline', 'overloaded', 'temporarily unavailable', 'service unavailable',
              'bad gateway', 'gateway time', 'connection reset', 'connection aborted', 'connection refused',
              'connection error', 'server disconnected', 'try again later', 'internal server error',
              'modelarts.81102', 'modelarts.81104', 'modelarts.81110')
TIPOS_PASAJEROS = ('timeout', 'timedout', 'connecterror', 'connectionerror', 'readerror', 'writeerror',
                   'remoteprotocolerror', 'protocolerror', 'networkerror', 'sslerror', 'incompleteread',
                   'serverdisconnected', 'deadlineexceeded', 'serviceunavailable', 'internalservererror')
CODIGOS_PASAJEROS = {408, 409, 425}

F_MODELO = {'model_not_found', 'not_found_error', 'modelarts.81009', 'modelarts.81016'}
T_MODELO = ('model_not_found', 'unknown model', 'invalid model', 'modelarts.81009', 'modelarts.81016')

RE_CODIGO_CON_PREFIJO = re.compile(r'(?:^\W*|error code:?\s*|http(?:[ /]status)?:?\s+|status(?:[ _]code)?[:=]?\s*)'
                                   r'([45]\d\d)\b(?!\.\d)')
RE_CODIGO_SUELTO = re.compile(r'(?<![\w.-])(401|403|429)(?![\w-]|\.\d)')
RE_ESPERA_TEXTO = re.compile(r'(?:retry|try again|wait)\s+(?:after|in)\s+((?:\d+(?:\.\d+)?\s*(?:ms|h|m|s)[a-z]*\s*)+)')
RE_TRAMO = re.compile(r'(\d+(?:\.\d+)?)\s*(ms|milli[a-z]*|h[a-z]*|m[a-z]*|s[a-z]*)?')

RE_SECRETOS = (
    (re.compile(r'\b(sk|pk|rk)-[A-Za-z0-9_*.\-]{6,}'), r'\1-****'),
    (re.compile(r'\bAIza[0-9A-Za-z_\-]{10,}'), 'AIza****'),
    (re.compile(r'(?i)\b(bearer\s+)[A-Za-z0-9._~+/\-]{8,}=*'), r'\1****'),
    (re.compile(r'(?i)\b((?:x-)?api[_-]?key|access[_-]?token|token|authorization|secret)(["\']?\s*[:=]\s*["\']?)'
                r'(?!bearer\b)[A-Za-z0-9._~+/\-]{8,}=*'), r'\1\2****'),
)


def _cadena(error):
    vistos, actual = [], error
    while actual is not None and len(vistos) < MAX_SALTOS and all(actual is not visto for visto in vistos):
        vistos.append(actual)
        actual = getattr(actual, '__cause__', None) or getattr(actual, '__context__', None)
    return vistos


def _http(valor):
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and 100 <= valor <= 599 else None


def _cuerpos(objeto):
    """Los cuerpos ya leídos que trae el objeto: `body` (openai), `details` (google-genai), el JSON de su `response`
    o el propio objeto si es un diccionario. Nunca dispara una lectura de red."""
    if isinstance(objeto, (dict, list)):
        yield objeto
        return
    respuesta = getattr(objeto, 'response', None)
    for fuente in (objeto, respuesta):
        if fuente is None:
            continue
        for nombre in ('body', 'details'):
            valor = getattr(fuente, nombre, None)
            if isinstance(valor, (dict, list)):
                yield valor
        lector = getattr(fuente, 'json', None)
        if callable(lector) and (hasattr(fuente, 'status_code') or hasattr(fuente, 'headers')):
            try:
                valor = lector()
            except Exception:
                valor = None
            if isinstance(valor, (dict, list)):
                yield valor


def _recorrer(nodo, fichas, cuotas, esperas, profundidad=0):
    if profundidad > MAX_PROFUNDIDAD:
        return
    if isinstance(nodo, dict):
        for clave, valor in nodo.items():
            nombre = str(clave).lower()
            if isinstance(valor, (str, int, float)) and not isinstance(valor, bool):
                if nombre in CLAVES_DE_CODIGO and isinstance(valor, str):
                    fichas.add(valor.strip().lower())
                elif nombre in CLAVES_DE_CUOTA:
                    cuotas.add(str(valor).strip().lower())
                elif nombre in CLAVES_DE_ESPERA:
                    esperas.append(valor)
            else:
                _recorrer(valor, fichas, cuotas, esperas, profundidad + 1)
    elif isinstance(nodo, (list, tuple)):
        for valor in nodo[:50]:
            _recorrer(valor, fichas, cuotas, esperas, profundidad + 1)


def _codigo_del_cuerpo(cuerpo):
    if not isinstance(cuerpo, dict):
        return None
    interno = cuerpo.get('error') if isinstance(cuerpo.get('error'), dict) else {}
    for valor in (cuerpo.get('status_code'), interno.get('code'), interno.get('status'), cuerpo.get('code'),
                  cuerpo.get('status')):
        if _http(valor):
            return valor
    return None


def _segundos(valor):
    """Segundos de una espera escrita como número, '34s', '1m30s', '250ms' o fecha HTTP. None si no se entiende."""
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor) if math.isfinite(valor) and valor >= 0 else None
    texto = str(valor).strip().lower()
    if not texto:
        return None
    try:
        numero = float(texto)
        return max(numero, 0.0) if math.isfinite(numero) else None
    except ValueError:
        pass
    tramos = RE_TRAMO.findall(texto)
    if tramos and RE_TRAMO.sub('', texto).strip() == '':
        total = 0.0
        for cantidad, unidad in tramos:
            factor = 0.001 if unidad.startswith('ms') or unidad.startswith('milli') else (
                3600 if unidad.startswith('h') else 60 if unidad.startswith('m') else 1)
            total += float(cantidad) * factor
        return total
    try:
        fecha = parsedate_to_datetime(str(valor))
    except (TypeError, ValueError, IndexError):
        return None
    if fecha is None:
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return max((fecha - datetime.now(timezone.utc)).total_seconds(), 0.0)


def _espera_de_cabeceras(objeto):
    respuesta = getattr(objeto, 'response', None)
    for fuente in (objeto, respuesta):
        cabeceras = getattr(fuente, 'headers', None)
        lector = getattr(cabeceras, 'get', None)
        if not callable(lector):
            continue
        try:
            milisegundos = lector('retry-after-ms')
            if milisegundos is not None and _segundos(milisegundos) is not None:
                return _segundos(milisegundos) / 1000.0
            for nombre in ('retry-after', 'Retry-After'):
                segundos = _segundos(lector(nombre))
                if segundos is not None:
                    return segundos
        except Exception:
            continue
    return None


def _es_pasajero_por_tipo(objeto):
    if isinstance(objeto, (TimeoutError, ConnectionError, socket.timeout, socket.gaierror)):
        return True
    if not isinstance(objeto, BaseException):
        return False
    nombres = ' '.join(clase.__name__.lower() for clase in type(objeto).__mro__)
    return any(tipo in nombres for tipo in TIPOS_PASAJEROS)


Lectura = namedtuple('Lectura', 'codigo fichas cuotas texto espera de_red')


def leer(error):
    """Lo que se puede saber del error sin interpretarlo: código HTTP, códigos de máquina, texto y espera pedida."""
    codigo, espera, de_red = None, None, False
    fichas, cuotas, esperas, textos = set(), set(), [], []
    for objeto in _cadena(error):
        respuesta = getattr(objeto, 'response', None)
        if codigo is None and not isinstance(objeto, (dict, list, str)):
            for valor in (getattr(objeto, 'status_code', None), getattr(objeto, 'http_status', None),
                          getattr(respuesta, 'status_code', None), getattr(respuesta, 'status', None),
                          getattr(objeto, 'code', None)):
                if _http(valor):
                    codigo = valor
                    break
        for nombre in ('code', 'type', 'status'):
            valor = getattr(objeto, nombre, None) if not isinstance(objeto, (dict, list, str)) else None
            if isinstance(valor, str):
                fichas.add(valor.strip().lower())
        for cuerpo in _cuerpos(objeto):
            _recorrer(cuerpo, fichas, cuotas, esperas)
            textos.append(str(cuerpo))
            if codigo is None:
                codigo = _codigo_del_cuerpo(cuerpo)
        if espera is None:
            espera = _espera_de_cabeceras(objeto)
        de_red = de_red or _es_pasajero_por_tipo(objeto)
        if not isinstance(objeto, (dict, list)):
            textos.append(str(objeto))
    texto = ' '.join(textos).lower()
    if espera is None:
        espera = next((s for s in (_segundos(v) for v in esperas) if s is not None), None)
    if espera is None:
        hallado = RE_ESPERA_TEXTO.search(texto)
        espera = _segundos(hallado.group(1)) if hallado else None
    return Lectura(codigo, fichas, cuotas, texto, espera, de_red)


def codigo_http(error):
    """Código HTTP real de la respuesta del proveedor, o None si no hubo respuesta."""
    return leer(error).codigo


def _codigo_en_texto(texto):
    hallado = RE_CODIGO_CON_PREFIJO.search(texto) or RE_CODIGO_SUELTO.search(texto)
    return int(hallado.group(1)) if hallado else None


def _alguna(frases, texto):
    return any(frase in texto for frase in frases)


def _ritmo_o_cupo(lectura, codigo):
    """Lo central: un 429 (o un texto de límite) es RITMO salvo prueba de que el saldo o la cuota se agotaron."""
    fichas, texto, espera = lectura.fichas, lectura.texto, lectura.espera
    diario_firme = (any('perday' in cuota.replace('_', '') for cuota in lectura.cuotas)
                    or 'quota_exceeded' in fichas or bool(RE_CUOTA_DIARIA_FIRME.search(texto)))
    if fichas & F_CUPO or _alguna(T_CUPO_FIRME, texto):
        return Clasificacion(CUPO, codigo, 'cuota_diaria' if diario_firme else 'saldo', espera,
                             'dia' if diario_firme else '')
    if diario_firme:
        return Clasificacion(CUPO, codigo, 'cuota_diaria', espera, 'dia')
    if espera is not None and espera <= ESPERA_CORTA_MAX_SEG:
        return Clasificacion(RITMO, codigo, 'limite_de_ritmo', espera)
    if fichas & F_RITMO or RE_RITMO.search(texto):
        if RE_DIARIO.search(texto):
            return Clasificacion(CUPO, codigo, 'cuota_diaria', espera, 'dia')
        return Clasificacion(RITMO, codigo, 'limite_de_ritmo', espera)
    if RE_DIARIO.search(texto):
        return Clasificacion(CUPO, codigo, 'cuota_diaria', espera, 'dia')
    if RE_MENSUAL.search(texto) or RE_CUPO_DEBIL.search(texto):
        return Clasificacion(CUPO, codigo, 'cuota', espera)
    return Clasificacion(RITMO, codigo, 'limite_de_ritmo', espera)


def _es_modelo(lectura, codigo):
    texto = lectura.texto
    return bool(lectura.fichas & F_MODELO or _alguna(T_MODELO, texto) or (
        'model' in texto and ('not found' in texto or 'does not exist' in texto or 'not exist' in texto
                              or 'is not supported' in texto))) or (codigo == 404 and 'model' in texto)


def clasificar(error):
    """La clase del error del proveedor. Nunca lanza: lo que no entiende es DESCONOCIDO."""
    if error is None:
        return SIN_CLASIFICAR
    try:
        return _clasificar(leer(error))
    except Exception:
        return SIN_CLASIFICAR


def _clasificar(lectura):
    fichas, texto, espera = lectura.fichas, lectura.texto, lectura.espera
    real = lectura.codigo
    codigo = real or _codigo_en_texto(texto)
    credencial = bool(fichas & F_CREDENCIAL) or _alguna(T_CREDENCIAL, texto) or bool(RE_CLAVE_INVALIDA.search(texto))
    if real is None and codigo in (401, 402):
        # Sin respuesta HTTP, el número suelto en un texto no basta para desactivar o pausar una clave: un
        # KeyError('401') o un id repetido «(401)» no son del proveedor. Hace falta además la frase que lo confirme.
        con_frase = credencial if codigo == 401 else bool(
            fichas & F_CUPO or _alguna(T_CUPO_FIRME, texto) or RE_CUPO_DEBIL.search(texto))
        if not con_frase:
            codigo = None

    if codigo not in (401, 402, 429) and (codigo is None or codigo < 500):
        if fichas & F_CONTENIDO or _alguna(T_CONTENIDO, texto):
            return Clasificacion(CONTENIDO, codigo, 'filtro_de_contenido')
    if codigo == 401:
        return Clasificacion(CREDENCIAL, codigo, 'clave_invalida')
    if codigo == 402:
        return Clasificacion(CUPO, codigo, 'saldo')
    if codigo == 429:
        return _ritmo_o_cupo(lectura, codigo)
    if codigo is not None and (codigo >= 500 or codigo in CODIGOS_PASAJEROS):
        return Clasificacion(PASAJERO, codigo, 'servidor', espera)
    if credencial:
        return Clasificacion(CREDENCIAL, codigo, 'clave_invalida')
    if fichas & F_CUPO or _alguna(T_CUPO_FIRME, texto):
        return _ritmo_o_cupo(lectura, codigo)
    if codigo == 403:
        return Clasificacion(DESCONOCIDO, codigo, 'permiso')
    if _es_modelo(lectura, codigo):
        return Clasificacion(DESCONOCIDO, codigo, 'modelo')
    if codigo is not None:
        return Clasificacion(DESCONOCIDO, codigo, 'solicitud')
    if lectura.de_red:
        return Clasificacion(PASAJERO, None, 'red')
    if fichas & F_RITMO or RE_RITMO.search(texto) or RE_CUPO_DEBIL.search(texto):
        return _ritmo_o_cupo(lectura, None)
    if fichas & F_PASAJERO or _alguna(T_PASAJERO, texto):
        return Clasificacion(PASAJERO, None, 'servidor')
    return SIN_CLASIFICAR


def _tapar(texto, secretos):
    for secreto in secretos:
        secreto = str(secreto or '').strip()
        if len(secreto) >= 6:
            texto = texto.replace(secreto, '****')
    for patron, reemplazo in RE_SECRETOS:
        texto = patron.sub(reemplazo, texto)
    return texto


def texto_seguro(error, *secretos, largo=300):
    """El texto del error en una línea, con la clave tapada: los `secretos` que se pasen (la clave de la key) y
    todo lo que tenga forma de credencial. Es lo único que se guarda, se traza o se avisa."""
    texto = _tapar(str(error if error is not None else ''), secretos)
    return ' '.join(texto.split())[:largo]


def pila_segura(error, limite=5):
    """Dónde falló, sin el mensaje de la excepción: los últimos marcos como `archivo:línea función`."""
    try:
        marcos = traceback.extract_tb(getattr(error, '__traceback__', None))[-limite:]
        return ' < '.join(f'{os.path.basename(m.filename)}:{m.lineno} {m.name}' for m in reversed(marcos))
    except Exception:
        return ''


def traza_propia(error, *secretos, largo=4000):
    """La traza de un fallo PROPIO ocurrido mientras se atendía el error del proveedor, para el registro. Va sin las
    excepciones encadenadas: `logger.exception` escribiría también «During handling of the above exception…» y, con
    ella, el texto crudo del proveedor (que puede repetir la clave). Con la clave tapada."""
    try:
        lineas = traceback.format_exception(type(error), error, getattr(error, '__traceback__', None), chain=False)
        return _tapar(''.join(lineas), secretos).rstrip()[-largo:]
    except Exception:
        return type(error).__name__


def resumen(clasificacion, error=None, *secretos, largo=300):
    """Línea para `msgerror`, trazas y registros: la clase en palabras simples, el código HTTP y el detalle tapado."""
    partes = [ETIQUETAS.get(clasificacion.clase, ETIQUETAS[DESCONOCIDO])]
    if clasificacion.codigo_http:
        partes[0] += f' (HTTP {clasificacion.codigo_http})'
    detalle = texto_seguro(error, *secretos, largo=largo) if error is not None else ''
    return f'{partes[0]}: {detalle}' if detalle else partes[0]
