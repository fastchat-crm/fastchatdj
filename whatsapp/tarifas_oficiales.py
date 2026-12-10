"""Tarjeta oficial de precios de Meta (WhatsApp) → `TarifaPlantillaMeta`.

Lee el JSON más reciente de `whatsapp/datos/tarifas_meta_<fecha>.json` (descargado de la página oficial de precios) y
arma un plan por país ISO-2 y categoría (marketing, utilidad, autenticación) por cada tarjeta. Reglas:
- Idempotente: si ya hay una fila con el mismo precio que cubre la vigencia de la tarjeta, no hace nada.
- Si el precio cambia, cierra la fila oficial anterior (`vigencia_hasta` = día anterior) y crea la nueva.
- Las filas cargadas a mano (sin el prefijo `PREFIJO_NOTAS` en sus notas) no se tocan, salvo que coincidan en país,
  categoría y `vigencia_desde`: esa se actualiza (la vista previa lo avisa).
- El mercado "Other" (sin países) no se expande; autenticación internacional, servicio y niveles por volumen quedan
  fuera del modelo (ver .ai/docs/plantillas_meta.md § Tarifas oficiales).
Lo usan `scripts/cargar_tarifas_meta.py` (vista previa / --aplicar), la cabecera de /whatsapp/tarifas/ y la
actualización automática desde Meta (`whatsapp/tarifas_descarga.py`: botón «Actualizar desde Meta» y su cron), que
guarda la tarjeta descargada en `ParametroSistema` (`CLAVE_TARJETA`) en vez de un archivo.
"""
import glob
import json
import logging
import os
from datetime import date, timedelta
from decimal import Decimal

DIRECTORIO_DATOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'datos')
CATEGORIAS = ('MARKETING', 'UTILITY', 'AUTHENTICATION')
PREFIJO_NOTAS = 'Tarifa oficial de Meta'
MESES_AVISO = 6
CLAVE_TARJETA = 'tarifas_meta_tarjeta'

logger = logging.getLogger(__name__)


def archivo_mas_reciente(directorio=None):
    archivos = sorted(glob.glob(os.path.join(directorio or DIRECTORIO_DATOS, 'tarifas_meta_*.json')))
    return archivos[-1] if archivos else None


def tarjeta_descargada():
    """La última tarjeta que bajó «Actualizar desde Meta» o su cron (`tarifas_descarga`), o None. Vive en
    `ParametroSistema` para no escribir archivos en el repositorio."""
    try:
        from seguridad.models import ParametroSistema
        valor = ParametroSistema.objects.filter(clave=CLAVE_TARJETA, status=True).values_list('valor', flat=True).first()
        datos = json.loads(valor) if valor else None
    except Exception as ex:
        logger.warning('tarifas_oficiales: no se pudo leer la tarjeta descargada (%s)', type(ex).__name__)
        return None
    return datos if isinstance(datos, dict) and datos.get('tarjetas') and datos.get('fecha_descarga') else None


def leer(ruta=None):
    """La tarjeta de `ruta`; sin ruta, la más nueva por fecha de descarga entre el JSON más reciente de
    `whatsapp/datos/` y la descargada desde Meta."""
    if ruta:
        with open(ruta, encoding='utf-8') as archivo:
            return json.load(archivo)
    ruta = archivo_mas_reciente()
    del_archivo = None
    if ruta:
        with open(ruta, encoding='utf-8') as archivo:
            del_archivo = json.load(archivo)
    descargada = tarjeta_descargada()
    if descargada and (not del_archivo or str(descargada['fecha_descarga']) >= str(del_archivo.get('fecha_descarga'))):
        return descargada
    return del_archivo


def _fecha(texto):
    return date.fromisoformat(texto)


def info_tarjeta(hoy=None, ruta=None):
    """Fuente, fecha de descarga y vigencias para la cabecera de /whatsapp/tarifas/, o None sin archivo."""
    try:
        datos = leer(ruta)
    except (OSError, ValueError):
        return None
    if not datos:
        return None
    hoy = hoy or date.today()
    descarga = _fecha(datos['fecha_descarga'])
    tarjetas = sorted(datos.get('tarjetas', []), key=lambda t: t['vigencia_desde'])
    vigentes = [t for t in tarjetas if _fecha(t['vigencia_desde']) <= hoy]
    futuras = [t for t in tarjetas if _fecha(t['vigencia_desde']) > hoy]
    limite = date(descarga.year + (descarga.month + MESES_AVISO - 1) // 12, (descarga.month + MESES_AVISO - 1) % 12 + 1,
                  min(descarga.day, 28))
    return {
        'fuente': datos.get('fuente', ''), 'url': datos.get('url', ''), 'url_alterna': datos.get('url_alterna', ''),
        'fecha_descarga': descarga, 'moneda': datos.get('moneda', 'USD'),
        'vigente_desde': _fecha(vigentes[-1]['vigencia_desde']) if vigentes else None,
        'proxima_desde': _fecha(futuras[0]['vigencia_desde']) if futuras else None,
        'antigua': hoy > limite,
        'mercados': [{'mercado': m['mercado'], 'paises': ', '.join(m['paises']) or 'Los demás países',
                      'precios': [m['precios'].get(c) for c in ('MARKETING', 'UTILITY', 'AUTHENTICATION', 'SERVICIO')]}
                     for m in (vigentes[-1] if vigentes else tarjetas[0])['mercados']] if tarjetas else [],
    }


def _nota(mercado, datos):
    return f"{PREFIJO_NOTAS} · mercado: {mercado} · fuente: {datos.get('url', '')} · descargada: {datos.get('fecha_descarga', '')}"


def _es_oficial(notas):
    return (notas or '').startswith(PREFIJO_NOTAS)


def _cubre(fila, dia):
    return fila['desde'] <= dia and (fila['hasta'] is None or fila['hasta'] >= dia)


def planificar(datos):
    """Plan sin escribir: {'crear': [...], 'cerrar': [...], 'manuales': [...], 'actualizar': [...], 'sin_cambios': n}."""
    from .models import TarifaPlantillaMeta
    filas = {}
    for t in TarifaPlantillaMeta.objects.filter(status=True, categoria__in=CATEGORIAS).order_by('vigencia_desde', 'id'):
        filas.setdefault((t.pais, t.categoria), []).append({
            'obj': t, 'pais': t.pais, 'categoria': t.categoria, 'desde': t.vigencia_desde, 'hasta': t.vigencia_hasta,
            'precio': t.precio, 'oficial': _es_oficial(t.notas), 'notas': t.notas})
    plan = {'crear': [], 'cerrar': [], 'manuales': [], 'actualizar': [], 'sin_cambios': 0}
    for tarjeta in sorted(datos['tarjetas'], key=lambda t: t['vigencia_desde']):
        desde = _fecha(tarjeta['vigencia_desde'])
        for mercado in tarjeta['mercados']:
            for pais in mercado['paises']:
                for categoria in CATEGORIAS:
                    valor = mercado['precios'].get(categoria)
                    if valor is None:
                        continue
                    _planificar_una(plan, filas.setdefault((pais, categoria), []), pais, categoria, desde,
                                    Decimal(str(valor)), _nota(mercado['mercado'], datos))
    return plan


def _planificar_una(plan, filas, pais, categoria, desde, precio, notas):
    misma_fecha = next((f for f in filas if f['desde'] == desde), None)
    if misma_fecha is not None:
        if misma_fecha['precio'] == precio and misma_fecha['oficial']:
            plan['sin_cambios'] += 1
            return
        destino = plan['actualizar'] if misma_fecha['oficial'] else plan['manuales']
        if misma_fecha['obj'] is None:
            misma_fecha.update(precio=precio, notas=notas)
            return
        if not misma_fecha['oficial'] or misma_fecha['precio'] != precio:
            destino.append({'fila': misma_fecha, 'precio_anterior': misma_fecha['precio'], 'precio': precio})
        misma_fecha.update(precio=precio, notas=notas, oficial=True)
        return
    cubre = sorted((f for f in filas if _cubre(f, desde)), key=lambda f: f['desde'])
    if cubre and cubre[-1]['precio'] == precio:
        plan['sin_cambios'] += 1
        return
    for anterior in cubre:
        if anterior['oficial'] and anterior['desde'] < desde:
            if anterior['obj'] is not None and anterior not in plan['cerrar']:
                plan['cerrar'].append(anterior)
            anterior['hasta'] = desde - timedelta(days=1)
    siguientes = [f['desde'] for f in filas if f['desde'] > desde]
    nueva = {'obj': None, 'pais': pais, 'categoria': categoria, 'desde': desde,
             'hasta': min(siguientes) - timedelta(days=1) if siguientes else None,
             'precio': precio, 'oficial': True, 'notas': notas}
    filas.append(nueva)
    plan['crear'].append(nueva)


def resumen(plan):
    return {'crear': len(plan['crear']), 'cerrar': len(plan['cerrar']), 'sin_cambios': plan['sin_cambios'],
            'manuales': len(plan['manuales']), 'actualizar': len(plan['actualizar'])}


def lineas_vista_previa(plan, maximo=40):
    lineas = []
    for f in plan['cerrar'][:maximo]:
        lineas.append(f"Cerrar {f['pais']} {f['categoria']} {f['obj'].precio} (desde {f['desde']}): vigente hasta {f['hasta']}.")
    for m in plan['manuales']:
        f = m['fila']
        lineas.append(f"{f['pais']} {f['categoria']} desde {f['desde']}: coincide con una manual: se actualizará "
                      f"({m['precio_anterior']} → {m['precio']}).")
    for a in plan['actualizar']:
        f = a['fila']
        lineas.append(f"Actualizar {f['pais']} {f['categoria']} desde {f['desde']}: {a['precio_anterior']} → {a['precio']}.")
    for f in plan['crear'][:maximo]:
        hasta = f" hasta {f['hasta']}" if f['hasta'] else ''
        lineas.append(f"Crear {f['pais']} {f['categoria']} {f['precio']} desde {f['desde']}{hasta}.")
    if len(plan['crear']) > maximo:
        lineas.append(f"… y {len(plan['crear']) - maximo} filas nuevas más.")
    return lineas


def aplicar(plan):
    """Escribe el plan en una transacción. Devuelve el resumen."""
    from django.db import transaction
    from .models import TarifaPlantillaMeta
    with transaction.atomic():
        for f in plan['cerrar']:
            f['obj'].vigencia_hasta = f['hasta']
            f['obj'].save()
        for m in (*plan['manuales'], *plan['actualizar']):
            f = m['fila']
            f['obj'].precio, f['obj'].notas, f['obj'].moneda = f['precio'], f['notas'], 'USD'
            f['obj'].save()
        for f in plan['crear']:
            TarifaPlantillaMeta(pais=f['pais'], categoria=f['categoria'], precio=f['precio'], moneda='USD',
                                vigencia_desde=f['desde'], vigencia_hasta=f['hasta'], notas=f['notas']).save()
    return resumen(plan)
