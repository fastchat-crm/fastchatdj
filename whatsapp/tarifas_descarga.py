"""Actualización automática de «Tarifas Meta» desde la tarjeta oficial de precios de Meta (WhatsApp).

La usan el botón «Actualizar desde Meta» de /whatsapp/tarifas/ (action `actualizar_desde_meta`, solo superusuario) y el
cron `cron_jobs/actualizar_tarifas_meta.py`. Hace lo mismo que la carga a mano de «Cómo actualizar», sin pasos a mano:

1. Lee la página oficial de precios (`URL_PRECIOS`) y toma los enlaces «USD list rates» (la tarjeta vigente) y «USD rates
   effective <fecha>» (las tarjetas anunciadas). Meta los sirve por l.facebook.com hacia scontent-*.fbcdn.net, como
   planilla XLSX aunque el nombre termine en .csv.
2. De cada planilla lee la vigencia (título «Cost per message in USD …, effective October 1, 2026») y la tabla Market /
   Currency / Marketing / Utility / Authentication / Authentication-International / Service.
3. Los países de cada mercado salen de la última tarjeta guardada: la planilla no los trae. Un mercado que no estaba se
   avisa en el resultado y no se carga.
4. `tarifas_oficiales.planificar` y `aplicar`: agrega las tarifas nuevas con su vigencia y cierra las oficiales
   anteriores el día previo; nada se borra. Todo en una transacción, junto con la tarjeta descargada
   (`ParametroSistema` `tarifas_oficiales.CLAVE_TARJETA`, que la cabecera prefiere al JSON del repositorio si es más
   nueva) y el estado de la última actualización (`CLAVE_ESTADO`).

Si Meta no responde, tarda más de `PLAZO_TOTAL_SEG` o el formato cambió, lanza `ErrorTarifas` con un mensaje claro y no
escribe ninguna tarifa. Solo GET a hosts de Meta; no manda credenciales. Ver .ai/docs/plantillas_meta.md § Tarifas
oficiales.
"""
import io
import json
import logging
import re
import time
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from html import unescape
from urllib.parse import parse_qs, urlsplit

from django.db import transaction

from . import tarifas_oficiales as oficiales

logger = logging.getLogger(__name__)

URL_PRECIOS = 'https://developers.facebook.com/docs/whatsapp/pricing'
URL_ALTERNA = 'https://business.whatsapp.com/products/platform-pricing#rates'
FUENTE = 'Meta · WhatsApp Business Platform pricing'
HOSTS_PAGINA = ('developers.facebook.com',)
SUFIJO_ARCHIVOS = '.fbcdn.net'
TIEMPO = (5, 12)
PLAZO_TOTAL_SEG = 35
MAX_PAGINA = 8 * 1024 * 1024
MAX_ARCHIVO = 5 * 1024 * 1024
MINIMO_MERCADOS = 10
CLAVE_ESTADO = 'tarifas_meta_actualizacion'
CANDADO = 'tarifas_meta:actualizando'
CANDADO_SEG = 120
FRECUENCIA = 'cada día a las 06:10'
HORAS_SIN_CRON = 50
ORIGENES = {'boton': 'con el botón', 'cron': 'automática'}
ENLACE = re.compile(r'<a\s[^>]*?href="([^"]+)"[^>]*>(.{0,300}?)</a>', re.S | re.I)
VIGENTE = 'USD list rates'
ANUNCIADA = re.compile(r'^USD rates effective .+$')
VIGENCIA = re.compile(r'effective\s+(?:as\s+of\s+)?([A-Za-z]{3,9})\.?\s+(\d{1,2}),\s*(\d{4})', re.I)
MESES = {m: i for i, m in enumerate(('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov',
                                     'dec'), 1)}
COLUMNAS = {'marketing': 'MARKETING', 'utility': 'UTILITY', 'authentication': 'AUTHENTICATION',
            'authenticationinternational': 'AUTENTICACION_INTERNACIONAL', 'service': 'SERVICIO'}
SIN_META = 'Meta no respondió a tiempo. Vuelve a intentarlo en unos minutos; no se cambió ninguna tarifa.'
FORMATO = ('La tarjeta de Meta cambió de formato y no se pudo leer ({}). No se cambió ninguna tarifa: usa «Cómo '
           'actualizar» y avisa para ajustar la lectura.')


class ErrorTarifas(ValueError):
    """Meta no dio la tarjeta o no se pudo leer: el mensaje es para la persona y no se escribió nada."""


def _host(url):
    return (urlsplit(url).hostname or '').lower()


def _permitida(url, pagina):
    partes = urlsplit(url)
    if partes.scheme != 'https':
        return False
    return _host(url) in HOSTS_PAGINA if pagina else _host(url).endswith(SUFIJO_ARCHIVOS)


def _bajar(url, maximo, plazo, pagina=False):
    """Contenido de `url` (solo hosts de Meta, hasta `maximo` bytes) o ErrorTarifas."""
    import requests
    if time.monotonic() > plazo:
        raise ErrorTarifas(SIN_META)
    que = 'la página de precios' if pagina else 'la tarjeta de precios'
    try:
        with requests.get(url, timeout=TIEMPO, stream=True, headers={'User-Agent': 'Mozilla/5.0'}) as respuesta:
            if not _permitida(respuesta.url, pagina):
                raise ErrorTarifas(f'Meta redirigió {que} a un sitio que no es suyo. No se cambió ninguna tarifa.')
            if respuesta.status_code != 200:
                raise ErrorTarifas(f'Meta respondió {respuesta.status_code} al pedir {que}. Vuelve a intentarlo más '
                                   'tarde; no se cambió ninguna tarifa.')
            partes, total = [], 0
            for parte in respuesta.iter_content(64 * 1024):
                total += len(parte)
                if total > maximo:
                    raise ErrorTarifas(f'{que[0].upper()}{que[1:]} de Meta es más grande de lo esperado: no se leyó. '
                                       'No se cambió ninguna tarifa.')
                if time.monotonic() > plazo:
                    raise ErrorTarifas(SIN_META)
                partes.append(parte)
            return b''.join(partes)
    except requests.Timeout:
        raise ErrorTarifas(SIN_META)
    except requests.RequestException:
        raise ErrorTarifas('No se pudo conectar con Meta. Revisa la salida a internet del servidor y vuelve a '
                           'intentarlo; no se cambió ninguna tarifa.')


def enlaces(pagina):
    """[(texto, url)] de la tarjeta vigente («USD list rates») y las anunciadas, con la URL real del archivo (sin el
    paso por l.facebook.com). Sin la vigente, ErrorTarifas."""
    vistos, salida = set(), []
    for href, contenido in ENLACE.findall(pagina):
        texto = ' '.join(unescape(re.sub(r'<[^>]+>', ' ', contenido)).split())
        if texto != VIGENTE and not ANUNCIADA.match(texto):
            continue
        url = unescape(href)
        if _host(url) == 'l.facebook.com':
            url = (parse_qs(urlsplit(url).query).get('u') or [''])[0]
        if not _permitida(url, False) or url in vistos:
            continue
        vistos.add(url)
        salida.append((texto, url))
    if not any(texto == VIGENTE for texto, _url in salida):
        raise ErrorTarifas(FORMATO.format('la página de precios ya no tiene el enlace «USD list rates»'))
    return salida


def _vigencia(texto):
    hallado = VIGENCIA.search(texto or '')
    if not hallado:
        return None
    mes = MESES.get(hallado.group(1)[:3].lower())
    try:
        return date(int(hallado.group(3)), mes, int(hallado.group(2))) if mes else None
    except ValueError:
        return None


def _precio(valor):
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float, Decimal)):
        try:
            precio = Decimal(str(valor))
        except InvalidOperation:
            return None
        return str(precio) if precio >= 0 else None
    return None


def leer_planilla(contenido):
    """{'vigencia_desde': date, 'mercados': [(nombre, precios)]} de la planilla XLSX de Meta, o ErrorTarifas."""
    from openpyxl import load_workbook
    try:
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        raise ErrorTarifas(FORMATO.format('el archivo no es la planilla esperada'))
    try:
        hoja = libro['List rates'] if 'List rates' in libro.sheetnames else libro[libro.sheetnames[0]]
        vigencia, columnas, mercados = None, None, []
        for fila in hoja.iter_rows(values_only=True):
            celdas = list(fila or ())
            primera = celdas[0] if celdas else None
            if columnas is None:
                for celda in celdas:
                    if isinstance(celda, str) and not vigencia:
                        vigencia = _vigencia(celda)
                if isinstance(primera, str) and primera.strip().lower() == 'market':
                    columnas = {COLUMNAS[nombre]: i for i, celda in enumerate(celdas) if isinstance(celda, str)
                                for nombre in [re.sub(r'[^a-z]', '', celda.lower())] if nombre in COLUMNAS}
                    moneda = next((i for i, c in enumerate(celdas) if isinstance(c, str) and c.strip().lower() ==
                                   'currency'), None)
                continue
            if not isinstance(primera, str) or not primera.strip():
                break
            if moneda is not None and len(celdas) > moneda and str(celdas[moneda] or '').strip().upper() != 'USD':
                raise ErrorTarifas(FORMATO.format(f'el mercado «{primera.strip()}» no viene en USD'))
            precios = {clave: _precio(celdas[i]) if i < len(celdas) else None for clave, i in columnas.items()}
            mercados.append((' '.join(primera.split()), precios))
    finally:
        libro.close()
    if not vigencia:
        raise ErrorTarifas(FORMATO.format('la planilla no dice desde cuándo rige'))
    if not columnas or not {'MARKETING', 'UTILITY', 'AUTHENTICATION'} <= set(columnas):
        raise ErrorTarifas(FORMATO.format('faltan las columnas Marketing, Utility o Authentication'))
    return {'vigencia_desde': vigencia, 'mercados': mercados}


def _paises_conocidos(base):
    if not base:
        raise ErrorTarifas('No hay una tarjeta anterior de la que sacar los países de cada mercado. Carga la primera '
                           'con «Cómo actualizar».')
    return {m['mercado']: list(m['paises']) for t in base.get('tarjetas', []) for m in t.get('mercados', [])}


def descargar(hoy=None):
    """(datos, mercados_sin_paises): la tarjeta oficial con la misma forma del JSON de `tarifas_oficiales`, sin
    escribir nada."""
    hoy = hoy or date.today()
    plazo = time.monotonic() + PLAZO_TOTAL_SEG
    pagina = _bajar(URL_PRECIOS, MAX_PAGINA, plazo, pagina=True).decode('utf-8', 'replace')
    base = oficiales.leer()
    paises = _paises_conocidos(base)
    tarjetas, sin_paises = {}, set()
    for texto, url in enlaces(pagina):
        planilla = leer_planilla(_bajar(url, MAX_ARCHIVO, plazo))
        desde = planilla['vigencia_desde'].isoformat()
        if desde in tarjetas:
            continue
        mercados = []
        for nombre, precios in planilla['mercados']:
            if nombre not in paises:
                sin_paises.add(nombre)
                continue
            mercados.append({'mercado': nombre, 'paises': paises[nombre], 'precios': precios})
        if len(mercados) < MINIMO_MERCADOS:
            raise ErrorTarifas(FORMATO.format(f'la tarjeta del {planilla["vigencia_desde"]:%d/%m/%Y} trae '
                                              f'{len(mercados)} mercados conocidos'))
        tarjetas[desde] = {'vigencia_desde': desde, 'enlace': texto,
                           'descripcion': f'Tarjeta vigente desde el {planilla["vigencia_desde"]:%d/%m/%Y}',
                           'mercados': mercados}
    datos = {'fuente': FUENTE, 'url': URL_PRECIOS, 'url_alterna': URL_ALTERNA, 'fecha_descarga': hoy.isoformat(),
             'moneda': 'USD', 'notas': list(base.get('notas') or []),
             'tarjetas': [tarjetas[d] for d in sorted(tarjetas)]}
    return datos, sorted(sin_paises)


def _guardar(clave, valor, etiqueta):
    from seguridad.models import ParametroSistema
    fila = ParametroSistema.objects.filter(clave=clave).first() or ParametroSistema(clave=clave)
    fila.etiqueta = etiqueta[:150]
    fila.descripcion = 'Lo administra /whatsapp/tarifas/ («Actualizar desde Meta» y su cron). No lo edites a mano.'
    fila.grupo, fila.tipo, fila.editable, fila.status = 'general', 'texto', False, True
    fila.valor = valor
    fila.save()


def _estado_guardado():
    from seguridad.models import ParametroSistema
    valor = ParametroSistema.objects.filter(clave=CLAVE_ESTADO, status=True).values_list('valor', flat=True).first()
    try:
        dato = json.loads(valor or '{}')
    except ValueError:
        return {}
    return dato if isinstance(dato, dict) else {}


def _registrar(dato):
    anterior = _estado_guardado()
    ahora = datetime.now().isoformat(timespec='seconds')
    dato = {**dato, 'fecha': ahora,
            'ultima_automatica': ahora if dato.get('origen') == 'cron' else anterior.get('ultima_automatica')}
    _guardar(CLAVE_ESTADO, json.dumps(dato, ensure_ascii=False), 'Tarifas Meta: última actualización desde Meta')
    return dato


def registrar_fallo(origen, mensaje):
    """Deja el fallo en el estado para la pantalla (fuera de la transacción que no escribió tarifas)."""
    return _registrar({'ok': False, 'origen': origen, 'mensaje': str(mensaje)[:300]})


def actualizar(origen, hoy=None):
    """Descarga la tarjeta oficial y la aplica en una transacción. Devuelve el resultado guardado; ErrorTarifas si Meta
    no la dio o no se pudo leer, sin escribir ninguna tarifa."""
    from django.core.cache import cache
    if not cache.add(CANDADO, 1, CANDADO_SEG):
        raise ErrorTarifas('Ya hay una actualización de tarifas en curso. Espera un minuto y vuelve a cargar la página.')
    try:
        datos, sin_paises = descargar(hoy)
        with transaction.atomic():
            conteo = oficiales.aplicar(oficiales.planificar(datos))
            _guardar(oficiales.CLAVE_TARJETA, json.dumps(datos, ensure_ascii=False),
                     'Tarifas Meta: última tarjeta oficial descargada')
            return _registrar({
                'ok': True, 'origen': origen, 'fecha_descarga': datos['fecha_descarga'],
                'vigencias': [t['vigencia_desde'] for t in datos['tarjetas']],
                'nuevas': conteo['crear'], 'cerradas': conteo['cerrar'],
                'corregidas': conteo['actualizar'] + conteo['manuales'], 'sin_cambios': conteo['sin_cambios'],
                'sin_paises': sin_paises})
    finally:
        cache.delete(CANDADO)


def _fecha(texto):
    try:
        return datetime.fromisoformat(str(texto or ''))
    except ValueError:
        return None


def texto_resultado(dato):
    """Una línea en español con lo que hizo la última actualización."""
    if not dato.get('ok'):
        return dato.get('mensaje') or 'No se pudo actualizar.'
    vigencias = [date.fromisoformat(v).strftime('%d/%m/%Y') for v in dato.get('vigencias') or []]
    nuevas = dato.get('nuevas', 0)
    partes = [f"{nuevas} tarifa{'s' if nuevas != 1 else ''} nueva{'s' if nuevas != 1 else ''}"]
    if dato.get('cerradas'):
        partes.append(f"{dato['cerradas']} cerrada{'s' if dato['cerradas'] != 1 else ''} el día previo")
    if dato.get('corregidas'):
        partes.append(f"{dato['corregidas']} con el precio oficial corregido")
    texto = ', '.join(partes)
    if vigencias:
        texto += f" · tarjeta{'s' if len(vigencias) > 1 else ''} vigente{'s' if len(vigencias) > 1 else ''} desde el " \
                 f"{' y el '.join(vigencias)}"
    if dato.get('sin_paises'):
        texto += f" · sin cargar (mercado nuevo, cárgalo a mano): {', '.join(dato['sin_paises'])}"
    return texto + '.'


def estado_para_pantalla(ahora=None):
    """Lo que muestra la cabecera de /whatsapp/tarifas/: cada cuánto se actualiza sola, la última vez y si el cron no
    corrió en `HORAS_SIN_CRON` horas (deducido de su último registro, no del crontab)."""
    ahora = ahora or datetime.now()
    dato = _estado_guardado()
    fecha = _fecha(dato.get('fecha'))
    automatica = _fecha(dato.get('ultima_automatica'))
    return {'frecuencia': FRECUENCIA, 'fecha': fecha, 'ok': bool(dato.get('ok')), 'hay': bool(fecha),
            'origen': ORIGENES.get(dato.get('origen'), ''), 'texto': texto_resultado(dato) if fecha else '',
            'automatica': automatica,
            'cron_atrasado': not automatica or ahora - automatica > timedelta(hours=HORAS_SIN_CRON)}
