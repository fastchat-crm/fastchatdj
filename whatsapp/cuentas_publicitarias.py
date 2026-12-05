"""Cuentas publicitarias del cliente: Campañas › Cuentas publicitarias (`/whatsapp/campanas/cuentas-publicitarias/`).

La conexión es la de "Conectar con Facebook" (`facebook/login_meta.py`, `desde=pauta`): la cuenta publicitaria y su
token de solo lectura (`ads_read`, cifrado) quedan en la `ConfigMeta` de una cuenta de WhatsApp API del cliente. Todo
filtra por dueño (`SesionWhatsApp.usuario`): un id de otra persona se trata igual que uno que no existe. El resumen se
lee en vivo con el token de esa misma `ConfigMeta` (nunca con el de otro cliente) y queda `VIGENCIA_RESUMEN` segundos
en `estado_compartido`, sin el token. Los errores salen con los textos fijos de `services_ads.motivo_de_error`.
"""
import copy
import logging

from . import estado_compartido
from .services_ads import (ACCION_CHATS, MOTIVO_VENCIDA, MetaAdsService, _normalizar_account_id, motivo_de_error,
                           valor_accion)

logger = logging.getLogger(__name__)

URL = '/whatsapp/campanas/cuentas-publicitarias/'
CLAVE_RESUMEN = 'cuentas_publicitarias:resumen'
VIGENCIA_RESUMEN = 900
PERIODO = 'last_30d'
MAX_CAMPANAS = 10
ESTADO_ACTIVA = 1


def cuentas_whatsapp(usuario):
    """Cuentas de WhatsApp API activas de `usuario` (dueño) con su `ConfigMeta`."""
    from .models import SesionWhatsApp
    return list(SesionWhatsApp.objects.filter(usuario=usuario, status=True, proveedor='meta', config_meta__isnull=False)
                .select_related('config_meta').order_by('nombre', 'id'))


def cuenta_propia(usuario, cuenta_id):
    """La cuenta de WhatsApp API `cuenta_id` si es de `usuario`, o None."""
    from facebook.login_meta import cuenta_whatsapp
    return cuenta_whatsapp(usuario, cuenta_id)


def _clave(sesion, act):
    return f'{CLAVE_RESUMEN}:{sesion.pk}:{act}'


def _numero(valor, tipo=float):
    try:
        return tipo(float(valor))
    except (TypeError, ValueError):
        return 0


def _texto_dinero(valor):
    return f'{valor:,.2f}'


def _texto_entero(valor):
    return f'{valor:,}'


def _campanas(filas):
    campanas = []
    for fila in filas:
        chats = valor_accion(fila.get('actions'), ACCION_CHATS)
        campanas.append({
            'nombre': str(fila.get('campaign_name') or fila.get('campaign_id') or '')[:200],
            'gasto': _numero(fila.get('spend')), 'impresiones': _numero(fila.get('impressions'), int),
            'clics': _numero(fila.get('clicks'), int), 'chats': int(chats) if chats is not None else None,
        })
    campanas.sort(key=lambda c: c['gasto'], reverse=True)
    return campanas


def _con_textos(guardado):
    resumen = copy.deepcopy(guardado)
    for campana in resumen.get('campanas') or []:
        campana['gasto_texto'] = _texto_dinero(campana['gasto'])
        campana['impresiones_texto'] = _texto_entero(campana['impresiones'])
        campana['clics_texto'] = _texto_entero(campana['clics'])
    if 'gasto' in resumen:
        resumen['gasto_texto'] = _texto_dinero(resumen['gasto'])
    for clave in ('impresiones', 'clics', 'chats'):
        if clave in resumen and resumen[clave] is not None:
            resumen[f'{clave}_texto'] = _texto_entero(resumen[clave])
    return resumen


def resumen(sesion, refrescar=False):
    """Datos de la cuenta publicitaria de `sesion` en los últimos 30 días.

    {'estado': 'ok', 'nombre', 'negocio', 'moneda', 'activa', 'gasto', 'impresiones', 'clics', 'chats', 'campanas',
    'mas_campanas', 'parcial'} o {'estado': 'error', 'motivo'} con un texto fijo. Nunca lleva el token."""
    config = sesion.config_meta
    act = _normalizar_account_id(config.ad_account_id)
    clave = _clave(sesion, act)
    if not refrescar:
        guardado = estado_compartido.get(clave)
        if isinstance(guardado, dict):
            return _con_textos(guardado)
    servicio = MetaAdsService(config)
    if not servicio.configurado:
        return {'estado': 'error', 'motivo': MOTIVO_VENCIDA}
    cuenta = servicio.probar_conexion()
    if cuenta.get('error'):
        logger.info('Cuenta publicitaria de la sesión %s no se pudo leer (código %s)', sesion.pk, cuenta.get('codigo'))
        return {'estado': 'error', 'motivo': motivo_de_error(cuenta)}
    datos = servicio.insights(date_preset=PERIODO, level='campaign', max_paginas=1)
    if datos.get('error'):
        return {'estado': 'error', 'motivo': datos.get('motivo') or motivo_de_error(datos)}
    campanas = _campanas(datos.get('rows') or [])
    chats = [c['chats'] for c in campanas if c['chats'] is not None]
    guardado = {
        'estado': 'ok', 'nombre': str(cuenta.get('name') or act)[:150], 'negocio': str(cuenta.get('business_name') or '')[:150],
        'moneda': str(cuenta.get('currency') or '')[:8], 'activa': cuenta.get('account_status') == ESTADO_ACTIVA,
        'gasto': round(sum(c['gasto'] for c in campanas), 2), 'impresiones': sum(c['impresiones'] for c in campanas),
        'clics': sum(c['clics'] for c in campanas), 'chats': sum(chats) if chats else None,
        'campanas': campanas[:MAX_CAMPANAS], 'mas_campanas': max(0, len(campanas) - MAX_CAMPANAS),
        'parcial': bool(datos.get('parcial')),
    }
    estado_compartido.set(clave, guardado, VIGENCIA_RESUMEN)
    return _con_textos(guardado)


def conectadas(usuario):
    """[{'sesion', 'act', 'resumen'}] de las cuentas publicitarias conectadas en las cuentas de WhatsApp de `usuario`."""
    filas = []
    for sesion in cuentas_whatsapp(usuario):
        act = _normalizar_account_id(sesion.config_meta.ad_account_id)
        if act:
            filas.append({'sesion': sesion, 'act': act, 'resumen': resumen(sesion)})
    return filas


def desconectar(request, cuenta_id):
    """Quita la cuenta publicitaria y su token de la `ConfigMeta` de la cuenta de WhatsApp `cuenta_id` del usuario.
    Devuelve la `act_` quitada, o '' si la cuenta no es suya o no tenía una."""
    from core.funciones import log
    sesion = cuenta_propia(request.user, cuenta_id)
    if sesion is None:
        return ''
    config = sesion.config_meta
    act = _normalizar_account_id(config.ad_account_id)
    if not act:
        return ''
    config.ad_account_id = ''
    config.ads_access_token = ''
    config.save()
    estado_compartido.delete(_clave(sesion, act))
    log(f'Cuenta publicitaria {act} desconectada de la sesión {sesion.id}', request, 'change', obj=sesion.id)
    return act
