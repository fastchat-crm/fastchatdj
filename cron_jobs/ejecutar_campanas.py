"""Cron que ejecuta campañas: arma la audiencia, respeta throttle y envía.

Se diseña para correr cada minuto. En cada tick:
  1. Toma campañas en estado 'programada' cuya fecha_inicio <= ahora, las
     marca 'enviando' y arma sus EnvioCampana a partir de la audiencia.
  2. Para cada campaña en estado 'enviando', envía hasta
     `throttle_por_minuto` mensajes pendientes en esta ronda.
  3. Cuando ya no hay pendientes, marca la campaña 'completada'.

Los envíos se registran individualmente en EnvioCampana para trazabilidad.
"""
import os, sys
from datetime import datetime, timedelta

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
application = get_wsgi_application()

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.funciones import logCron
from whatsapp import alertas_sesion
from whatsapp.models import Campana, EnvioCampana, Contacto, MensajeWhatsAppProgramado
from whatsapp.services import get_whatsapp_service
from whatsapp.funcionesWhatsappConversacion import registrar_envio_plantilla_masiva


_TIER_A_LIMITE = {
    'TIER_50': 50,
    'TIER_250': 250,
    'TIER_1K': 1000,
    'TIER_10K': 10000,
    'TIER_100K': 100000,
    'TIER_UNLIMITED': 0,
}


def _limite_diario_sesion(campana: Campana) -> int:
    """Tope de envíos por día para la sesión de la campaña. 0 = sin límite.

    Manual (campana.limite_diario) manda; si es 0, en sesiones Meta se usa el
    messaging_limit_tier del número (protege el tier ante Meta).
    """
    manual = getattr(campana, 'limite_diario', 0) or 0
    if manual:
        return manual
    try:
        if campana.sesion.proveedor == 'meta':
            tier = (campana.sesion.config_meta.messaging_limit_tier or '').strip()
            return _TIER_A_LIMITE.get(tier, 1000)
    except Exception:
        return 1000
    return 0


def _enviados_hoy_sesion(sesion) -> int:
    from datetime import timedelta as _td
    inicio = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return EnvioCampana.objects.filter(
        campana__sesion=sesion, estado='enviado',
        fecha_envio__gte=inicio, fecha_envio__lt=inicio + _td(days=1),
    ).count()


def _construir_audiencia(campana: Campana):
    """Calcula el queryset de contactos objetivo según filtros de la campaña.

    Excluye contactos dados de baja (opt-out) y números inválidos en WhatsApp.
    Por QR (Baileys) solo entran los contactos que ya nos escribieron.
    """
    if campana.sesion.proveedor == 'baileys':
        return alertas_sesion.solo_contactos_que_escribieron(_audiencia_filtrada(campana))
    return _audiencia_filtrada(campana)


def _audiencia_filtrada(campana: Campana):
    if campana.segmento_id and campana.segmento and campana.segmento.status:
        from whatsapp.funciones_segmentos import queryset_segmento
        return queryset_segmento(campana.segmento, sesion=campana.sesion)
    qs = Contacto.objects.filter(
        sesion=campana.sesion, status=True,
        opt_out=False, whatsapp_invalido=False,
    )
    canales = campana.canales or []
    if canales:
        qs = qs.filter(canal__in=canales)
    tags_in = list(campana.etiquetas_incluir.values_list('id', flat=True))
    tags_out = list(campana.etiquetas_excluir.values_list('id', flat=True))
    if tags_in:
        qs = qs.filter(etiquetas__in=tags_in)
    if tags_out:
        qs = qs.exclude(etiquetas__in=tags_out)
    return qs.distinct()


def _materializar_envios(campana: Campana) -> int:
    audiencia = _construir_audiencia(campana)
    creados = 0
    for contacto in audiencia:
        _, created = EnvioCampana.objects.get_or_create(
            campana=campana, contacto=contacto,
            defaults={'estado': 'pendiente'},
        )
        if created:
            creados += 1
    campana.total_objetivo = campana.envios.count()
    campana.save(update_fields=['total_objetivo'])
    return creados


def _render_mensaje(campana: Campana, contacto: Contacto) -> str:
    """Sustituye {nombre} / {numero} en mensaje_texto."""
    texto = campana.mensaje_texto or ''
    return (
        texto
        .replace('{nombre}', contacto.contacto_nombre or '')
        .replace('{numero}', contacto.numero_telefono or contacto.contacto_numero or '')
    )


# Rechazos del anti-ban de Node que frenan la campaña entera: el envío vuelve a
# 'pendiente'. Los temporales se reanudan solos al día siguiente; 'baneado' no.
_CODIGOS_DETIENEN = alertas_sesion.CODIGOS_TEMPORALES | {'baneado'}


def _pausar_por_codigo(campana: Campana, codigo: str, mensaje: str):
    """El anti-ban de Node frenó la campaña: pausa con motivo visible en el listado."""
    sesion = campana.sesion
    if codigo == 'sin_conexion':
        alertas_sesion.pausar_campana(campana, f'Pausada: {alertas_sesion.MOTIVO_SIN_CONEXION}', al_reconectar=True)
        logCron('Campañas', f'Campaña {campana.id} pausada: la sesión está sin conexión.', True)
        return
    mensaje = (mensaje or codigo or '').strip().rstrip('.')
    if codigo == 'baneado':
        alertas_sesion.pausar_envios_sesion(sesion, 'baneado', mensaje, timezone.now() + timedelta(days=7))
        alertas_sesion.pausar_campana(campana, f'Pausada: {alertas_sesion.TEXTOS_ALERTA["baneo"]}')
    else:
        hasta = alertas_sesion.proximo_reinicio_diario()
        if codigo in alertas_sesion.CODIGOS_PAUSAN_SESION:
            alertas_sesion.pausar_envios_sesion(sesion, codigo, mensaje, hasta)
        alertas_sesion.pausar_campana(
            campana,
            f'Pausada por protección anti-bloqueo: {mensaje}. '
            f'Se reanuda sola el {alertas_sesion.formatear_local(hasta)}.',
            hasta,
        )
    logCron('Campañas', f'Campaña {campana.id} pausada por el anti-ban ({codigo}): {mensaje}', True)


def _despachar_campana(campana: Campana):
    ahora = timezone.now()
    es_baileys = campana.sesion.proveedor == 'baileys'
    if es_baileys:
        # Pausa de la sesión (cuota del día, restricción, baneo, QR): no se
        # toca Node. Las temporales se reanudan solas cuando vence la pausa.
        pausa = alertas_sesion.envios_pausados(campana.sesion)
        if pausa:
            codigo_pausa = pausa.get('codigo') or ''
            reanudar = None
            if codigo_pausa not in alertas_sesion.CODIGOS_PAUSA_DURA:
                reanudar = alertas_sesion.parsear_fecha_node(pausa.get('hasta'))
            motivo = f'Pausada: {(pausa.get("mensaje") or codigo_pausa).strip().rstrip(".")}.'
            if reanudar:
                motivo += f' Se reanuda sola el {alertas_sesion.formatear_local(reanudar)}.'
            alertas_sesion.pausar_campana(campana, motivo, reanudar)
            logCron('Campañas', f'Campaña {campana.id} pausada: la sesión tiene los envíos pausados ({codigo_pausa}).', True)
            return 0
        if alertas_sesion.sesion_sin_conexion(campana.sesion):
            # Caída (transitoria o no): pausa visible y vuelve sola al reconectar.
            alertas_sesion.pausar_campana(campana, f'Pausada: {alertas_sesion.MOTIVO_SIN_CONEXION}', al_reconectar=True)
            return 0
    # Respetar ventana horaria si está configurada
    if campana.ventana_inicio and campana.ventana_fin:
        hora = ahora.time()
        if not (campana.ventana_inicio <= hora <= campana.ventana_fin):
            return 0

    lote = campana.throttle_por_minuto
    limite_dia = _limite_diario_sesion(campana)
    if limite_dia:
        restante_hoy = limite_dia - _enviados_hoy_sesion(campana.sesion)
        if restante_hoy <= 0:
            logCron(
                'Campañas',
                f'Campaña {campana.id}: tope diario de la sesión alcanzado ({limite_dia}). '
                f'Continúa mañana.', True,
            )
            return 0
        lote = min(lote, restante_hoy)

    # Claim atómico por fila: reservamos hasta `lote` envíos pasando
    # 'pendiente'→'enviando' con un UPDATE condicional. Si dos ejecuciones del
    # cron se solapan (un lote tarda más de un minuto), solo una gana cada fila
    # → sin doble envío al mismo contacto. Antes se leían los 'pendiente' y se
    # marcaban dentro del loop, dejando la ventana de carrera abierta.
    ids_lote = list(
        EnvioCampana.objects
        .filter(campana=campana, estado='pendiente', status=True)
        .values_list('id', flat=True)[:lote]
    )
    ids_claim = []
    for _eid in ids_lote:
        if EnvioCampana.objects.filter(id=_eid, estado='pendiente').update(estado='enviando'):
            ids_claim.append(_eid)
    if not ids_claim:
        return 0
    pendientes = (
        EnvioCampana.objects
        .filter(id__in=ids_claim)
        .select_related('contacto', 'contacto__sesion')
    )

    service = get_whatsapp_service(campana.sesion)
    enviados_now = 0
    detener = None
    cola_llena = False
    for envio in pendientes:
        if envio.contacto.opt_out or envio.contacto.whatsapp_invalido:
            envio.estado = 'fallido'
            envio.error = 'Contacto excluido: dado de baja (opt-out) o número inválido en WhatsApp.'
            envio.save(update_fields=['estado', 'error'])
            campana.total_fallidos = (campana.total_fallidos or 0) + 1
            continue
        envio.intentos += 1
        envio.save(update_fields=['intentos'])
        try:
            texto_final = _render_mensaje(campana, envio.contacto)
            destino = envio.contacto.from_number or envio.contacto.contacto_numero
            if campana.tipo == 'plantilla' and campana.plantilla:
                # Meta: usa plantilla aprobada
                params_cuerpo = []
                for clave, campo in (campana.plantilla_variables or {}).items():
                    params_cuerpo.append(getattr(envio.contacto, campo, '') or clave)
                res = service.send_template(
                    campana.sesion.session_id, destino,
                    campana.plantilla.nombre, campana.plantilla.idioma,
                    parametros_cuerpo=params_cuerpo,
                )
            else:
                res = service.send_text_message(
                    campana.sesion.session_id, destino, texto_final,
                    simularEscritura=False,
                )
            if res.get('success'):
                envio.estado = 'enviado'
                envio.mensaje_enviado = texto_final
                envio.mensaje_id_externo = res.get('message_id') or ''
                envio.fecha_envio = timezone.now()
                envio.save(update_fields=[
                    'estado', 'mensaje_enviado', 'mensaje_id_externo', 'fecha_envio',
                ])
                enviados_now += 1
                campana.total_enviados = (campana.total_enviados or 0) + 1
                if campana.tipo == 'plantilla' and campana.plantilla:
                    registrar_envio_plantilla_masiva(
                        campana.sesion, campana.plantilla, destino, origen='campana',
                    )
            elif es_baileys and res.get('codigo') == 'tope_por_contacto':
                # Es de ese contacto, no de la campaña: se salta solo este envío.
                envio.estado = 'saltado'
                envio.error = f'Saltado: {res.get("error") or "tope de mensajes para este contacto"}'[:2000]
                envio.save(update_fields=['estado', 'error'])
            elif (es_baileys and res.get('codigo') in ('texto_repetido', 'lista_sucia')
                  and envio.intentos >= alertas_sesion.MAX_RECHAZOS_ENVIO):
                # Rechazado por su contenido día tras día: se salta para no ciclar.
                envio.estado = 'saltado'
                envio.error = f'Saltado tras {envio.intentos} rechazos: {res.get("error") or res.get("codigo")}'[:2000]
                envio.save(update_fields=['estado', 'error'])
            elif es_baileys and not res.get('codigo') and alertas_sesion.sesion_sin_conexion(campana.sesion):
                # Error sin código con la sesión caída: no es culpa del contacto.
                envio.estado = 'pendiente'
                envio.intentos = max(0, (envio.intentos or 1) - 1)
                envio.save(update_fields=['estado', 'intentos'])
                detener = ('sin_conexion', alertas_sesion.MOTIVO_SIN_CONEXION)
                break
            elif es_baileys and res.get('codigo') in _CODIGOS_DETIENEN:
                # No es culpa del contacto: el envío vuelve a la cola y se corta la ronda.
                envio.estado = 'pendiente'
                envio.error = str(res.get('error') or res.get('codigo'))[:2000]
                envio.save(update_fields=['estado', 'error'])
                detener = (res.get('codigo'), str(res.get('error') or ''))
                break
            elif es_baileys and res.get('codigo') == 'cola_llena':
                # Cola de envío de Node llena: vuelve a la cola sin contar el
                # intento y se corta la ronda; la campaña sigue 'enviando'.
                envio.estado = 'pendiente'
                envio.intentos = max(0, (envio.intentos or 1) - 1)
                envio.save(update_fields=['estado', 'intentos'])
                cola_llena = True
                break
            elif res.get('codigo') == 'envio_incierto':
                # Pudo haber salido (timeout en Node o en Django): nunca vuelve
                # a 'pendiente' para no duplicar el mensaje. Queda 'saltado'
                # con el detalle "Entrega no confirmada" visible en el detalle.
                detalle = str(res.get('error') or '').strip()
                if not detalle.startswith('Entrega no confirmada'):
                    detalle = f'Entrega no confirmada. {detalle}'.strip()
                envio.estado = 'saltado'
                envio.error = detalle[:2000]
                envio.fecha_envio = timezone.now()
                envio.save(update_fields=['estado', 'error', 'fecha_envio'])
            elif es_baileys and res.get('codigo') == 'numero_inexistente':
                envio.estado = 'fallido'
                envio.error = str(res.get('error') or 'El número no tiene WhatsApp.')[:2000]
                envio.save(update_fields=['estado', 'error'])
                campana.total_fallidos = (campana.total_fallidos or 0) + 1
                try:
                    from whatsapp.opt_out import marcar_numero_invalido
                    marcar_numero_invalido(envio.contacto)
                except Exception:
                    pass
            else:
                envio.estado = 'fallido'
                err_txt = str(res.get('error') or 'desconocido')
                envio.error = err_txt[:2000]
                envio.save(update_fields=['estado', 'error'])
                campana.total_fallidos = (campana.total_fallidos or 0) + 1
                try:
                    from whatsapp.opt_out import marcar_numero_invalido, marcar_opt_out
                    if '131030' in err_txt:
                        marcar_numero_invalido(envio.contacto)
                    elif '131050' in err_txt:
                        marcar_opt_out(envio.contacto, motivo='meta_131050')
                except Exception:
                    pass
        except Exception as e:
            envio.estado = 'fallido'
            envio.error = str(e)[:2000]
            envio.save(update_fields=['estado', 'error'])
            campana.total_fallidos = (campana.total_fallidos or 0) + 1

    campana.save(update_fields=['total_enviados', 'total_fallidos'])

    if detener or cola_llena:
        # Los envíos reservados que no llegaron a intentarse vuelven a la cola.
        EnvioCampana.objects.filter(id__in=ids_claim, estado='enviando').update(estado='pendiente')
        if detener:
            _pausar_por_codigo(campana, *detener)
        return enviados_now

    # Marcar completada si ya no quedan pendientes
    restantes = EnvioCampana.objects.filter(
        campana=campana, estado__in=('pendiente', 'enviando'), status=True
    ).count()
    if restantes == 0:
        campana.estado = 'completada'
        campana.fecha_fin_real = timezone.now()
        campana.save(update_fields=['estado', 'fecha_fin_real'])

    return enviados_now


def main():
    ahora = timezone.now()

    # 0. Reanudar las campañas que el anti-ban pausó con fecha de vuelta
    # (cuota del día, restricción…). Las pausadas a mano no tienen marca.
    for campana in Campana.objects.filter(status=True, estado='pausada', sesion__activo=True):
        if alertas_sesion.reanudacion_vencida(campana):
            campana.estado = 'enviando'
            campana.error_detalle = ''
            campana.save(update_fields=['estado', 'error_detalle'])
            logCron('Campañas', f'Reanudada {campana.id} "{campana.nombre}" tras la pausa automática.', True)

    # 1. Arrancar campañas que ya tocaba correr
    # Sesión pausada (activo=False): no arrancamos campañas para no consumir
    # API mientras el cliente tiene el servicio suspendido.
    por_arrancar = Campana.objects.filter(
        status=True,
        estado='programada',
        sesion__activo=True,
    ).filter(
        Q(programada_para__isnull=True) | Q(programada_para__lte=ahora),
    )
    for campana in por_arrancar:
        if campana.sesion.proveedor == 'baileys':
            # Reglas de fastchat para QR: {nombre}, número vinculado ≥7 días,
            # solo contactos que escribieron y audiencia ≤ contactos nuevos de hoy.
            if alertas_sesion.envios_pausados(campana.sesion):
                continue
            ok, motivo = alertas_sesion.validar_campana_baileys(campana, _construir_audiencia(campana).count())
            if not ok:
                if motivo == alertas_sesion.MOTIVO_SIN_RESPUESTA:
                    continue
                campana.estado = 'borrador'
                campana.error_detalle = f'No se pudo iniciar: {motivo}'
                campana.save(update_fields=['estado', 'error_detalle'])
                logCron('Campañas', f'Campaña {campana.id} no arrancó por las reglas de QR: {motivo}', False)
                continue
        with transaction.atomic():
            campana.estado = 'enviando'
            campana.fecha_inicio_real = ahora
            campana.error_detalle = ''
            campana.save(update_fields=['estado', 'fecha_inicio_real', 'error_detalle'])
            creados = _materializar_envios(campana)
            logCron('Campañas', f'Arrancada {campana.id} "{campana.nombre}" con {creados} envíos.', True)

    # 2. Despachar campañas en progreso
    # También pausamos despachos en curso si el operador desactivó la sesión
    # (suspensión de servicio). Al reactivar, retoma desde donde quedó.
    en_progreso = Campana.objects.filter(status=True, estado='enviando', sesion__activo=True)
    total = 0
    for campana in en_progreso:
        try:
            total += _despachar_campana(campana)
        except Exception as e:
            campana.estado = 'error'
            campana.error_detalle = str(e)[:4000]
            campana.save(update_fields=['estado', 'error_detalle'])
            logCron('Campañas', f'Error despachando campaña {campana.id}: {e}', False)

    if total:
        logCron('Campañas', f'Enviados {total} mensajes de campañas en esta ronda.', True)


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        logCron('Campañas', f'Error fatal cron campañas: {e}', False)
        print(f'Error: {e}')
