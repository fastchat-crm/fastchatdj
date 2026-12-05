"""Historias de Instagram y Facebook: copia mientras están activas y lectura para la pestaña Historias.

Graph entrega cada historia solo 24 horas. `capturar_todas` (la corre `cron_jobs/capturar_historias.py` cada hora)
recorre las cuentas activas con su configuración cargada, pide `listar_historias` y guarda o actualiza cada una en
`HistoriaSocial` (única por red e id externo, así que correrlo seguido no duplica). Un fallo de una cuenta se
registra con su tipo, sin tokens ni texto de Graph, y no corta a las demás. La pestaña lee de la tabla y nunca llama
a Graph (`historias_de`).
"""
import logging
import time
from datetime import datetime, timedelta, timezone as zona

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

PROVEEDORES = {'instagram': 'instagram', 'messenger': 'facebook'}
VIGENCIA = timedelta(hours=24)
MAXIMO_URL = 4000
SEGUNDOS_POR_CUENTA = 120
MINIATURAS_POR_CUENTA = 20
SEGUNDOS_POR_CORRIDA = 45 * 60
DIAS_CONSERVADAS = 90
LOTE_LIMPIEZA = 500
POR_CUENTA_EN_VISTA = 100
DIAS_EN_VISTA = 30


def _fecha(valor):
    """Fecha de Graph (ISO 8601 o segundos Unix) como fecha con la convención del proyecto; None si no se entiende."""
    try:
        if isinstance(valor, (int, float)) or str(valor).isdigit():
            fecha = datetime.fromtimestamp(int(valor), tz=zona.utc)
        else:
            fecha = datetime.strptime(str(valor).strip(), '%Y-%m-%dT%H:%M:%S%z')
    except (TypeError, ValueError, OSError):
        return None
    return fecha if settings.USE_TZ else timezone.make_naive(fecha, timezone.get_current_timezone())


def _https(url):
    url = url.strip() if isinstance(url, str) else ''
    return url[:MAXIMO_URL] if url.startswith('https://') else ''


def guardar_historia(sesion, red, historia, ahora=None):
    """Crea o actualiza una historia. Devuelve 'creada', 'actualizada' o None si no trae id o fecha válidos."""
    from .models import HistoriaSocial
    ahora = ahora or timezone.now()
    id_externo = str(historia.get('id') or '').strip()[:150]
    publicada = _fecha(historia.get('timestamp'))
    if not id_externo or publicada is None:
        return None
    tipo = 'VIDEO' if str(historia.get('media_type') or '').upper() == 'VIDEO' else 'IMAGE'
    imagen = _https(historia.get('thumbnail_url') if tipo == 'VIDEO' else historia.get('media_url')) or _https(
        historia.get('thumbnail_url') or historia.get('media_url'))
    existente = HistoriaSocial.objects.filter(red=red, id_externo=id_externo).first()
    if existente is None:
        HistoriaSocial.objects.create(
            sesion=sesion, red=red, id_externo=id_externo, tipo=tipo, imagen_url=imagen,
            permalink=_https(historia.get('permalink')), fecha_publicacion=publicada,
            fecha_vencimiento=publicada + VIGENCIA, visto_en=ahora)
        return 'creada'
    existente.visto_en = ahora
    if imagen:
        existente.imagen_url = imagen
    if historia.get('permalink') and _https(historia['permalink']):
        existente.permalink = _https(historia['permalink'])
    existente.status = True
    existente.save(update_fields=['visto_en', 'imagen_url', 'permalink', 'status', 'fecha_modificacion'])
    return 'actualizada'


def capturar_cuenta(sesion, servicio=None, segundos=SEGUNDOS_POR_CUENTA):
    """Pide las historias activas de una cuenta y las guarda. Devuelve (creadas, actualizadas, error o None).
    Corta a los `segundos` (y a `MINIATURAS_POR_CUENTA` miniaturas de Facebook) y deja lo ya guardado."""
    plazo = time.monotonic() + segundos
    red = PROVEEDORES[sesion.proveedor]
    if servicio is None:
        from .funciones_comentarios import service_por_canal
        servicio = service_por_canal('instagram' if red == 'instagram' else 'facebook')
    try:
        respuesta = servicio.listar_historias(sesion.session_id, limite_miniaturas=MINIATURAS_POR_CUENTA, plazo=plazo) or {}
    except Exception as ex:
        logger.warning('Historias de la cuenta %s: %s', sesion.pk, type(ex).__name__)
        return 0, 0, 'Error al consultar'
    if not respuesta.get('success'):
        error = respuesta.get('error')
        codigo = error.get('code') if isinstance(error, dict) else None
        logger.warning('Historias de la cuenta %s: Graph no las entregó (código %s)', sesion.pk, codigo)
        return 0, 0, f'Graph código {codigo}' if codigo else 'Graph no las entregó'
    creadas = actualizadas = 0
    ahora = timezone.now()
    for historia in respuesta.get('historias') or []:
        if not isinstance(historia, dict):
            continue
        if time.monotonic() > plazo:
            logger.warning('Historias de la cuenta %s: se acabó el tiempo de la cuenta (%s s)', sesion.pk, segundos)
            break
        try:
            resultado = guardar_historia(sesion, red, historia, ahora)
        except Exception as ex:
            logger.warning('Historia de la cuenta %s no se guardó: %s', sesion.pk, type(ex).__name__)
            continue
        creadas += resultado == 'creada'
        actualizadas += resultado == 'actualizada'
    return creadas, actualizadas, None


def cuentas_a_capturar():
    from .models import SesionWhatsApp
    return list(SesionWhatsApp.objects.filter(status=True, activo=True, proveedor__in=list(PROVEEDORES))
                .select_related('config_instagram', 'config_messenger').order_by('id'))


def capturar_todas(cuentas=None, servicios=None, segundos_corrida=SEGUNDOS_POR_CORRIDA,
                   segundos_cuenta=SEGUNDOS_POR_CUENTA):
    """Recorre las cuentas y devuelve {'creadas', 'actualizadas', 'errores': [(id de cuenta, causa)], 'cuentas',
    'pendientes'}. Pasado `segundos_corrida` no empieza más cuentas y registra cuántas quedaron. `servicios`
    ({'instagram'|'facebook': servicio}) permite sustituirlos en pruebas."""
    resumen = {'creadas': 0, 'actualizadas': 0, 'errores': [], 'cuentas': 0, 'pendientes': 0}
    limite = time.monotonic() + segundos_corrida
    lista = list(cuentas if cuentas is not None else cuentas_a_capturar())
    for posicion, sesion in enumerate(lista):
        if time.monotonic() > limite:
            resumen['pendientes'] = len(lista) - posicion
            logger.warning('Historias: se acabó el tiempo de la corrida (%s s), quedan %s cuenta(s) sin revisar',
                           segundos_corrida, resumen['pendientes'])
            break
        config = getattr(sesion, 'config_instagram' if sesion.proveedor == 'instagram' else 'config_messenger', None)
        if config is None:
            continue
        resumen['cuentas'] += 1
        creadas, actualizadas, error = capturar_cuenta(
            sesion, (servicios or {}).get(PROVEEDORES[sesion.proveedor]), segundos_cuenta)
        resumen['creadas'] += creadas
        resumen['actualizadas'] += actualizadas
        if error:
            resumen['errores'].append((sesion.pk, error))
    return resumen


def limpiar_vencidas(dias=DIAS_CONSERVADAS, lote=LOTE_LIMPIEZA):
    """Borra las historias vencidas hace más de `dias`, en lotes de `lote` (cada uno en autocommit). Devuelve cuántas.
    Es una copia de lo que Graph ya no entrega: se borra de verdad, no se da de baja."""
    from .models import HistoriaSocial
    limite = timezone.now() - timedelta(days=dias)
    borradas = 0
    while True:
        ids = list(HistoriaSocial.objects.filter(fecha_vencimiento__lt=limite).order_by('pk').values_list('pk', flat=True)[:lote])
        if not ids:
            return borradas
        borradas += HistoriaSocial.objects.filter(pk__in=ids).delete()[0]


def historias_de(cuentas, ahora=None):
    """Historias guardadas de esas cuentas (visibles ya filtradas por quien llama), de la más reciente a la más
    antigua: las de los últimos `DIAS_EN_VISTA` días y, por cuenta, como mucho `POR_CUENTA_EN_VISTA`, así una cuenta
    con muchas no desplaza a las demás. Una sola consulta."""
    from django.db.models import F, Window
    from django.db.models.functions import RowNumber
    from .models import HistoriaSocial
    if not cuentas:
        return []
    desde = (ahora or timezone.now()) - timedelta(days=DIAS_EN_VISTA)
    filas = (HistoriaSocial.objects.filter(status=True, sesion_id__in=[c.pk for c in cuentas], fecha_publicacion__gte=desde)
             .annotate(_fila=Window(RowNumber(), partition_by=[F('sesion_id')],
                                    order_by=[F('fecha_publicacion').desc(), F('id').desc()]))
             .filter(_fila__lte=POR_CUENTA_EN_VISTA))
    return sorted(filas, key=lambda h: (h.fecha_publicacion, h.id), reverse=True)
