"""Plazo de los datos de YouTube guardados en MensajerIA (YouTube API Services, Developer Policies III.E.4).

Reglas (texto leído el 2026-12-07): los datos que no son estadísticas (título, descripción, miniatura, nombre del
canal) se refrescan o se borran a los 30 días (III.E.4.c y d). Las estadísticas obtenidas con el token del dueño del
canal (vistas, me gusta, comentarios) se pueden conservar mientras el canal siga autorizado, comprobándolo al menos cada
30 días (III.E.4.b). Borrar cuanto antes y como máximo en 7 días si la persona desconecta en la app o pide el borrado
(III.A.3.a, III.E.4.g); en 30 días si quita el acceso desde Google (III.A.3.b). `DIAS_DATOS` es el único lugar del
plazo.

Qué hace cada pieza:
- Refresco: `historial_publicaciones.refrescar_importadas` (cron `recolectar_metricas.py --importadas`, cada noche)
  comprueba la autorización de cada canal conectado, pausado o no (`refrescar_canal_youtube`, `channels.list`, 1 unidad,
  si no se comprobó en `DIAS_COMPROBACION` días) y vuelve a leer con `videos.list` (50 ids por llamada, 1 unidad) cada
  video de YouTube guardado que no se leyó en `DIAS_REFRESCO` días, de cualquier antigüedad y con
  `TOPE_REFRESCO_POR_CUENTA`: reemplaza título, descripción, cifras y miniatura, también el texto y la miniatura de sus
  fotos diarias. El colector de cada noche (`colector_metricas.leer_youtube`) trae título y descripción completos y, si
  lee bien, cuenta como comprobación de la autorización. La fecha de la última comprobación correcta es
  `ConfigOAuthRed.ultima_sincronizacion`.
- Borrado nocturno (`borrar_vencidos`, cron `recolectar_metricas.py --retencion`), canal por canal y con conteos en la
  auditoría: publicaciones de YouTube sin lectura en `DIAS_DATOS` días (el video ya no está en YouTube), el texto y la
  miniatura de las fotos diarias de más de `DIAS_DATOS` días de esos videos (las cifras se quedan), y todo lo de los
  canales dados de baja, sin tokens o sin una comprobación correcta de la autorización en `DIAS_DATOS` días. Las cifras
  de los canales autorizados no se borran por antigüedad (siguen la retención general de `metricas_diarias`), salvo que
  el dueño encienda `BORRAR_CIFRAS_ANTIGUAS` (lectura estricta; apagada; con ella Resultados avisa del plazo). La
  primera noche que ve un canal conectado solo lo marca (`datos.retencion_desde`) y no borra nada de él. Los 30 días
  se cuentan desde lo más reciente entre la última comprobación correcta, el alta y esa marca (`ultima_fecha_valida`),
  y antes de borrar un canal conectado la retención intenta ella misma la comprobación esa noche
  (`comprobar_autorizacion`): si sale bien no borra; si la cuota no dejó intentarlo, lo aplaza. Además de los conteos
  por canal deja un LogEntry con los totales de la noche.
- Borrado al desconectar en la app (`borrar_de_cuenta`, desde `cuentas_oauth.desconectar`, en su propio punto de
  guardado): en el momento, con rastro en la auditoría (conteos, nunca contenido). Un `invalid_grant` de Google (acceso
  quitado, app en «Testing» que vence a los 7 días, tope de tokens o 6 meses sin uso) solo deja la cuenta «Hay que
  reconectarla»: si el dueño no reconecta, la retención la borra a los 30 días sin comprobación correcta.
Los comentarios de YouTube y los títulos de los videos de la pantalla de comentarios se leen en vivo y no se guardan;
las cachés de publicaciones (`estado_compartido`) duran 5 minutos y se borran con la cuenta.
"""
import logging
from datetime import datetime, timedelta

from django.utils import timezone
from django.utils.translation import gettext

logger = logging.getLogger(__name__)

RED = 'youtube'
DIAS_DATOS = 30
DIAS_REFRESCO = 7
DIAS_COMPROBACION = 7
TOPE_REFRESCO_POR_CUENTA = 2500
TANDA_BORRADO = 5000
BORRAR_CIFRAS_ANTIGUAS = False
MARCA_RETENCION = 'retencion_desde'


def aviso():
    """Aviso de Resultados cuando `BORRAR_CIFRAS_ANTIGUAS` está encendida (traducido al idioma activo)."""
    return gettext('YouTube solo permite conservar %(dias)s días de datos: las cifras diarias de YouTube solo cubren '
                   'los últimos %(dias)s días.') % {'dias': DIAS_DATOS}


def aviso_resultados(sesiones, dias):
    """El aviso si la opción estricta está encendida, el periodo llega al plazo y hay cuentas de YouTube; si no, ''."""
    if BORRAR_CIFRAS_ANTIGUAS and dias >= DIAS_DATOS and any(s.proveedor == RED for s in sesiones):
        return aviso()
    return ''


def limite_lectura(momento=None):
    """Fecha y hora antes de la cual una lectura de YouTube ya venció."""
    return (momento or timezone.now()) - timedelta(days=DIAS_DATOS)


def limite_dia(hoy):
    """Primer día que se conserva sin refrescar: texto y miniatura de las fotos diarias (y, con
    `BORRAR_CIFRAS_ANTIGUAS`, las cifras)."""
    return hoy - timedelta(days=DIAS_DATOS)


def _borrar(consulta, tanda=TANDA_BORRADO):
    total = 0
    while True:
        ids = list(consulta.order_by('id').values_list('id', flat=True)[:tanda])
        if not ids:
            return total
        total += consulta.model.objects.filter(id__in=ids).delete()[0]


def _consultas(sesiones=None):
    from whatsapp.models import (ImportacionHistorial, MetricaCuentaDia, MetricaPublicacionDia, PublicacionImportada,
                                 SerieCuentaDia)
    consultas = {
        'publicaciones': PublicacionImportada.objects.filter(red=RED),
        'fotos': MetricaPublicacionDia.objects.filter(red=RED),
        'dias': MetricaCuentaDia.objects.filter(red=RED),
        'series': SerieCuentaDia.objects.filter(red=RED),
        'importaciones': ImportacionHistorial.objects.filter(red=RED),
    }
    if sesiones is not None:
        consultas = {clave: consulta.filter(sesion__in=sesiones) for clave, consulta in consultas.items()}
    return consultas


def _borrar_caches(sesion, importaciones=()):
    from whatsapp import estado_compartido
    from whatsapp.historial_publicaciones import clave_avance
    from whatsapp.publicaciones_unificadas import clave_cache
    claves = [clave_cache(RED, sesion), f'cuentas_oauth:publicaciones:{RED}:{sesion.pk}']
    claves += [clave_avance(trabajo_id) for trabajo_id in importaciones]
    for clave in claves:
        try:
            estado_compartido.delete(clave)
        except Exception as ex:
            logger.info('No se pudo borrar una caché de YouTube (%s)', type(ex).__name__)


def resumen(conteos):
    """'12 publicaciones, 40 fotos diarias, …' (solo conteos)."""
    nombres = (('publicaciones', 'publicaciones'), ('fotos', 'fotos diarias'), ('dias', 'días de la cuenta'),
               ('series', 'cifras diarias'), ('importaciones', 'importaciones'))
    return ', '.join(f'{conteos.get(clave, 0)} {nombre}' for clave, nombre in nombres)


def auditar(texto, sesion, request=None):
    """Deja el rastro en la auditoría (LogEntry) con el usuario de la petición o, en el cron, el responsable."""
    from core.funciones import log
    usuario = getattr(request, 'user', None)
    if usuario is None or not getattr(usuario, 'is_authenticated', False):
        usuario = getattr(sesion, 'usuario', None)
    if usuario is None:
        logger.info('%s (cuenta %s)', texto, sesion.pk)
        return
    log(texto, request, 'del', user=usuario, obj=sesion.pk)


def borrar_de_cuenta(sesion, motivo, request=None):
    """Borra en el momento todo lo guardado de YouTube de un canal (publicaciones, cifras, series, importaciones y
    cachés) y lo deja en la auditoría con los conteos. Devuelve {clave: filas borradas}."""
    consultas = _consultas([sesion])
    importaciones = list(consultas['importaciones'].values_list('id', flat=True))
    conteos = {clave: _borrar(consulta) for clave, consulta in consultas.items()}
    _borrar_caches(sesion, importaciones)
    if any(conteos.values()):
        auditar(f'YouTube: datos borrados de la cuenta ({motivo}): {resumen(conteos)}', sesion, request)
    return conteos


def sin_acceso(sesion):
    """True si el canal está dado de baja o ya no tiene tokens (desconectado o acceso revocado): sus datos se borran."""
    config = getattr(sesion, 'config_oauth', None)
    return not sesion.status or config is None or not (config.access_token or config.refresh_token)


def _vigilado_desde(config):
    """`datos.retencion_desde` (la primera noche que la retención vio el canal conectado) como fecha, o None."""
    try:
        return datetime.fromisoformat(str((config.datos or {}).get(MARCA_RETENCION) or ''))
    except (TypeError, ValueError):
        return None


def ultima_fecha_valida(config):
    """Lo más reciente entre la última comprobación correcta (`ultima_sincronizacion`), el alta de la conexión
    (`fecha_registro`) y la primera noche en que la retención vio el canal (`retencion_desde`): ningún canal conectado
    puede perder sus datos antes de `DIAS_DATOS` días desde que este código lo vigila."""
    fechas = [f for f in (getattr(config, 'ultima_sincronizacion', None), getattr(config, 'fecha_registro', None),
                          _vigilado_desde(config)) if f is not None]
    return max(fechas) if fechas else None


def sin_autorizacion_comprobada(sesion, momento=None):
    """True si el canal lleva más de `DIAS_DATOS` días sin una comprobación correcta de su autorización."""
    fecha = ultima_fecha_valida(getattr(sesion, 'config_oauth', None))
    return fecha is None or fecha < limite_lectura(momento)


def comprobar_autorizacion(sesion, momento):
    """Intenta esta misma noche la comprobación del canal (`channels.list`, 1 unidad) antes de decidir: 'ok',
    'sin_intentar' (la cuota no dejó llamar) o 'fallo' (se intentó y no salió)."""
    from whatsapp.historial_publicaciones import refrescar_canal_youtube
    return refrescar_canal_youtube(sesion, momento, momento)


def _textos_viejos(sesion, hoy, vencida):
    """Fotos diarias de YouTube del canal de más de `DIAS_DATOS` días con texto o miniatura de un video que ya no se
    refresca (las cifras se quedan)."""
    from whatsapp.models import MetricaPublicacionDia, PublicacionImportada
    frescos = (PublicacionImportada.objects.filter(sesion=sesion, red=RED, cifras_leidas_en__gte=vencida)
               .values_list('publicacion_id', flat=True))
    return (MetricaPublicacionDia.objects.filter(sesion=sesion, red=RED, fecha__lt=limite_dia(hoy))
            .exclude(publicacion_id__in=frescos).exclude(texto_corto='', miniatura=''))


def _vencido_del_canal(sesion, hoy, vencida):
    """{clave: consulta} de lo vencido de un canal conectado: publicaciones sin lectura en `DIAS_DATOS` días (el video
    ya no está en YouTube) y, solo con `BORRAR_CIFRAS_ANTIGUAS`, las cifras diarias de más de `DIAS_DATOS` días."""
    from django.db.models import Q
    consultas = _consultas([sesion])
    vencido = {'publicaciones': consultas['publicaciones'].filter(
        Q(cifras_leidas_en__lt=vencida) | Q(cifras_leidas_en__isnull=True, fecha_registro__lt=vencida))}
    if BORRAR_CIFRAS_ANTIGUAS:
        for clave in ('fotos', 'dias', 'series'):
            vencido[clave] = consultas[clave].filter(fecha__lt=limite_dia(hoy))
    return vencido


def _marcar_primera_vez(sesion, momento):
    """La primera noche que la retención ve un canal conectado solo lo marca (`datos.retencion_desde`): no borra nada
    de un canal que sigue conectado hasta la noche siguiente, con su autorización ya comprobada por `--importadas`."""
    from django.db import transaction
    from whatsapp.models import ConfigOAuthRed
    with transaction.atomic():
        actual = ConfigOAuthRed.objects.select_for_update().filter(pk=sesion.config_oauth.pk).values_list(
            'datos', flat=True).first()
        ConfigOAuthRed.objects.filter(pk=sesion.config_oauth.pk).update(
            datos={**(actual or {}), MARCA_RETENCION: momento.isoformat(timespec='seconds')})


def borrar_vencidos(hoy, momento=None, vista_previa=False):
    """Lo que el cron de retención borra de YouTube cada noche, canal por canal y con los conteos de cada uno en la
    auditoría. Devuelve {clave: filas (o canales) borrados, o que se borrarían}: `publicaciones`, `textos_de_fotos`
    (fotos a las que se les quita texto y miniatura), `cifras_antiguas` (solo con `BORRAR_CIFRAS_ANTIGUAS`),
    `cuentas_de_baja`, `sin_autorizacion` y `primera_vez` (canales conectados que solo se marcaron) y, de los canales
    borrados enteros, lo que se borró de ellos (`fotos`, `dias`, `series`, `importaciones`)."""
    from whatsapp.models import SesionWhatsApp
    momento = momento or timezone.now()
    vencida = limite_lectura(momento)
    conteos = {'publicaciones': 0, 'textos_de_fotos': 0, 'cifras_antiguas': 0, 'cuentas_de_baja': 0,
               'sin_autorizacion': 0, 'primera_vez': 0, 'aplazados': 0}
    for sesion in SesionWhatsApp.objects.filter(proveedor=RED).select_related('config_oauth', 'usuario').order_by('id'):
        if sin_acceso(sesion):
            entera, motivo = 'cuentas_de_baja', 'cuenta desconectada, cron de retención'
        elif MARCA_RETENCION not in (sesion.config_oauth.datos or {}):
            conteos['primera_vez'] += 1
            if not vista_previa:
                _marcar_primera_vez(sesion, momento)
            continue
        elif sin_autorizacion_comprobada(sesion, momento):
            resultado = 'fallo' if vista_previa else comprobar_autorizacion(sesion, momento)
            if resultado == 'sin_intentar':
                conteos['aplazados'] += 1
                continue
            entera = None if resultado == 'ok' else 'sin_autorizacion'
            motivo = f'sin una comprobación correcta de la autorización en {DIAS_DATOS} días'
        else:
            entera = None
        if entera:
            if vista_previa:
                conteos[entera] += int(any(consulta.exists() for consulta in _consultas([sesion]).values()))
                continue
            borradas = borrar_de_cuenta(sesion, motivo)
            if any(borradas.values()):
                conteos[entera] += 1
                for clave, total in borradas.items():
                    conteos[clave] = conteos.get(clave, 0) + total
            continue
        vencido = _vencido_del_canal(sesion, hoy, vencida)
        textos = _textos_viejos(sesion, hoy, vencida)
        if vista_previa:
            del_canal = {clave: consulta.count() for clave, consulta in vencido.items()}
            del_canal['textos_de_fotos'] = textos.count()
        else:
            del_canal = {clave: _borrar(consulta) for clave, consulta in vencido.items()}
            del_canal['textos_de_fotos'] = textos.update(texto_corto='', miniatura='')
        conteos['publicaciones'] += del_canal['publicaciones']
        conteos['textos_de_fotos'] += del_canal['textos_de_fotos']
        conteos['cifras_antiguas'] += sum(del_canal.get(clave, 0) for clave in ('fotos', 'dias', 'series'))
        if not vista_previa and any(del_canal.values()):
            auditar(f'YouTube: retención de 30 días: {del_canal["publicaciones"]} publicaciones sin refrescar, '
                    f'{del_canal["textos_de_fotos"]} fotos sin texto ni miniatura'
                    + (f', {sum(del_canal.get(c, 0) for c in ("fotos", "dias", "series"))} cifras diarias antiguas'
                       if BORRAR_CIFRAS_ANTIGUAS else ''), sesion)
    texto = ', '.join(f'{clave} {total}' for clave, total in conteos.items())
    if any(conteos.values()):
        logger.info('Retención de YouTube: %s', texto)
    if not vista_previa and any(conteos.get(clave) for clave in ('publicaciones', 'textos_de_fotos', 'cifras_antiguas',
                                                                  'cuentas_de_baja', 'sin_autorizacion')):
        _auditar_noche(f'YouTube: retención nocturna: {texto}')
    return conteos


def _auditar_noche(texto):
    """LogEntry con los totales de la noche, a nombre del primer superusuario (el cron no tiene usuario)."""
    from core.funciones import log
    from django.contrib.auth import get_user_model
    usuario = get_user_model().objects.filter(is_superuser=True, is_active=True).order_by('id').first()
    if usuario is None:
        logger.info('%s', texto)
        return
    log(texto, None, 'del', user=usuario)
