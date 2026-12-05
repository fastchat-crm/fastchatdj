"""Salud de las sesiones Baileys (WhatsApp por QR).

Reúne lo que el webhook de Node, los crons y las vistas necesitan para proteger
un número no oficial:

- `enviar_alerta_sesion`: avisa al dueño de la sesión con una Notificacion
  interna. Una alerta por sesión y tipo cada 6 h y como máximo 3 por día; si a
  los 30 min sigue sin resolverse, el cron de reconexión la escala por correo.
  Nunca se avisa por WhatsApp: la sesión rota no puede ser el canal del aviso.
- `bloquear_sesion`: baneo (403), conflicto (440, otro WhatsApp Web) y
  vinculación perdida (401/411/500). Esas sesiones no se reconectan solas: el
  estado durable es `ConfigBaileys.desconectado_manualmente=True` (el cron las
  ignora) y el detalle vive en la caché.
- `pausar_envios_sesion` / `pausar_campana`: pausa que respetan campañas y
  secuencias, con reanudación programada cuando el motivo es temporal.
- `validar_campana_baileys`: reglas de fastchat para campañas por QR.

Todo el estado nuevo vive en la caché (Redis): no hay campos de modelo nuevos.
Si la caché se pierde, lo peor que pasa es una alerta repetida o una campaña
que queda pausada hasta que el usuario la reanude.
"""
import logging
import time
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from django.utils.html import escape
from django.utils.dateparse import parse_datetime

from . import estado_compartido as estado

logger = logging.getLogger(__name__)

ZONA_LOCAL = ZoneInfo('America/Guayaquil')

TEXTOS_ALERTA = {
    'transitorio': 'Perdimos la conexión con WhatsApp; estamos reintentando solos.',
    'restringido': ('WhatsApp restringió temporalmente este número. Pausamos todos los envíos durante '
                    '24 horas para no agravar la restricción.'),
    'reintentos_agotados': ('No pudimos reconectar. Abre WhatsApp en el teléfono, revisa internet '
                            'y pulsa Reconectar.'),
    'logout': 'Tu teléfono cerró la vinculación. Escanea el QR otra vez.',
    'baneo': ('WhatsApp bloqueó o restringió este número. Detuvimos los envíos y no reconectaremos '
              'solos: insistir puede volver el bloqueo permanente.'),
    'conflicto': 'Este número se abrió en otro WhatsApp Web. Ciérralo y pulsa Reconectar.',
    'qr_vencido': 'El código QR venció. Pulsa «Generar código QR» para obtener otro.',
}

TITULOS_ALERTA = {
    'transitorio': 'Cuenta de WhatsApp sin conexión',
    'reintentos_agotados': 'No pudimos reconectar la cuenta de WhatsApp',
    'logout': 'La cuenta de WhatsApp se desvinculó',
    'baneo': 'WhatsApp bloqueó o restringió el número',
    'conflicto': 'El número se abrió en otro WhatsApp Web',
    'qr_vencido': 'El QR de WhatsApp venció',
    'restringido': 'WhatsApp restringió temporalmente el número',
}

ACCION_RECOMENDADA = {
    'cuota_diaria': 'Espera al reinicio de la cuota; lo pendiente sigue solo.',
    'cuota_contactos_frios': 'Hoy escribe solo a contactos que ya conversaron contigo.',
    'tope_por_contacto': 'No insistas con el mismo contacto; espera su respuesta.',
    'texto_repetido': 'Varía el texto y personalízalo con {nombre}.',
    'lista_sucia': 'Depura la lista: quita los números inexistentes antes de seguir.',
    'rate_limit': 'Baja el ritmo; los envíos se retoman solos.',
    'restringido': 'No envíes mensajes masivos hasta que termine la restricción.',
    'baneado': ('No reconectes enseguida. Revisa el número en el teléfono y usa la API oficial '
                'para campañas.'),
}
ACCION_RECOMENDADA_DEFECTO = 'Espera al reinicio indicado antes de volver a enviar.'

VENTANA_MISMO_TIPO_SEG = 6 * 3600
MAX_ALERTAS_POR_DIA = 3
ESCALAR_CORREO_SEG = 30 * 60
AVISO_CAIDA_SEG = 15 * 60
TTL_ESTADO_SEG = 7 * 24 * 3600
TTL_PENDIENTE_SEG = 2 * 24 * 3600
DIAS_MINIMOS_CAMPANA_QR = 7
MOTIVO_SIN_RESPUESTA = ('No pudimos consultar los límites del número porque el servicio de WhatsApp no '
                        'respondió. Intenta de nuevo en unos minutos.')

# Códigos de rechazo del anti-ban de Node que se resuelven solos con el tiempo:
# el envío vuelve a 'pendiente' y la campaña se reanuda al día siguiente.
CODIGOS_TEMPORALES = frozenset({
    'cuota_diaria', 'cuota_contactos_frios', 'tope_por_contacto', 'texto_repetido',
    'lista_sucia', 'rate_limit', 'restringido',
})
# Los que frenan a toda la sesión (campañas y secuencias), no solo a una campaña.
CODIGOS_PAUSAN_SESION = frozenset({'cuota_diaria', 'restringido', 'baneado'})
# Pausas que solo levanta una reconexión exitosa o el dueño al pulsar Reconectar.
CODIGOS_PAUSA_DURA = frozenset({'baneado', 'conflicto', 'requiere_qr', 'requiere_reconexion'})

MAX_RECHAZOS_ENVIO = 3
MOTIVO_SIN_CONEXION = 'la cuenta de WhatsApp está sin conexión. Se reanuda sola cuando vuelva a conectarse.'
REANUDAR_AL_RECONECTAR = 'al_reconectar'

_CODIGO_PAUSA_POR_BLOQUEO = {
    'baneo': 'baneado',
    'conflicto': 'conflicto',
    'logout': 'requiere_qr',
    'reintentos_agotados': 'requiere_reconexion',
}


def _k_caida(sesion_id):
    return f'sesion_caida_desde_{sesion_id}'


def _k_backoff(sesion_id):
    return f'reconexion_backoff_{sesion_id}'


def _k_pendiente(sesion_id):
    return f'alerta_sesion_pendiente_{sesion_id}'


def _k_bloqueo(sesion_id):
    return f'wa_sesion_bloqueo_{sesion_id}'


def _k_baneada(sesion_id):
    return f'wa_baneada_{sesion_id}'


def _k_pausa(sesion_id):
    return f'wa_envios_pausados_{sesion_id}'


def _k_reanudar(campana_id):
    return f'campana_reanudar_{campana_id}'


def clave_backoff(sesion_id):
    """Clave de caché con los reintentos del cron: {'desde': epoch, 'intentos': n}."""
    return _k_backoff(sesion_id)


# ---------------------------------------------------------------------------
# Fechas
# ---------------------------------------------------------------------------

def ahora_local():
    return timezone.now().astimezone(ZONA_LOCAL)


def proximo_reinicio_diario():
    """Medianoche siguiente en Ecuador, con 5 min de margen para que Node ya haya reiniciado la cuota."""
    return (ahora_local() + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)


def parsear_fecha_node(valor):
    """Fecha que manda Node (ISO 8601 o epoch en s/ms) como datetime aware, o None."""
    if valor in (None, '', 0):
        return None
    try:
        if isinstance(valor, (int, float)) or (isinstance(valor, str) and valor.strip().isdigit()):
            numero = float(valor)
            if numero > 1e12:
                numero /= 1000.0
            return datetime.fromtimestamp(numero, tz=dt_timezone.utc)
        if isinstance(valor, str):
            fecha = parse_datetime(valor.strip())
            if fecha is None:
                return None
            if timezone.is_naive(fecha):
                fecha = fecha.replace(tzinfo=dt_timezone.utc)
            return fecha
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return None


def formatear_local(fecha):
    if not fecha:
        return ''
    return f"{fecha.astimezone(ZONA_LOCAL).strftime('%d/%m %H:%M')} (hora de Ecuador)"


def _entero(valor):
    try:
        return int(valor or 0)
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------------------
# Alertas al dueño de la sesión
# ---------------------------------------------------------------------------

def _titulo_y_cuerpo(sesion, tipo, detalle=''):
    nombre = sesion.nombre or sesion.numero or sesion.session_id
    titulo = f'{TITULOS_ALERTA.get(tipo, "Aviso de la cuenta de WhatsApp")} — "{nombre}"'
    cuerpo = TEXTOS_ALERTA.get(tipo, '')
    detalle = (detalle or '').strip()
    if detalle and detalle not in cuerpo:
        cuerpo = f'{cuerpo} Detalle: {detalle[:300]}'
    return titulo[:300], cuerpo


def _ya_alertada_en_bd(sesion, titulo):
    """Respaldo sin caché: misma alerta en las últimas 6 h, o 3+ de la sesión en 24 h."""
    from seguridad.models import Notificacion

    ahora = timezone.now()
    recientes = Notificacion.objects.filter(
        destinatario_id=sesion.usuario_id, tipo=4, fecha_registro__gte=ahora - timedelta(hours=24),
    )
    if recientes.filter(titulo=titulo, fecha_registro__gte=ahora - timedelta(hours=6)).exists():
        return True
    sufijo = titulo[titulo.rfind(' — "'):] if ' — "' in titulo else titulo
    return recientes.filter(titulo__endswith=sufijo).count() >= MAX_ALERTAS_POR_DIA


def enviar_alerta_sesion(sesion, tipo, detalle=''):
    """Notificacion interna al dueño de la sesión. Devuelve True si avisó.

    Deduplica con la caché: una por sesión y tipo cada 6 h, máximo 3 por día y
    sesión. Deja la alerta "pendiente" para que el cron la escale por correo si
    a los 30 min sigue sin resolverse (`marcar_resuelta` la descarta).
    """
    if tipo not in TEXTOS_ALERTA or not sesion or not getattr(sesion, 'usuario_id', None):
        return False
    try:
        clave_tipo = f'alerta_sesion_{sesion.id}_{tipo}'
        clave_dia = f'alerta_sesion_dia_{sesion.id}_{ahora_local().strftime("%Y%m%d")}'
        # Primero el tope diario: si ya se llegó, el tipo no gasta su ventana de 6 h.
        if estado.get(clave_tipo) or _entero(estado.get(clave_dia)) >= MAX_ALERTAS_POR_DIA:
            return False
        if not estado.add(clave_tipo, 1, timeout=VENTANA_MISMO_TIPO_SEG):
            return False
        if estado.incr(clave_dia, 26 * 3600) > MAX_ALERTAS_POR_DIA:
            return False

        from core.funciones import notificacion
        titulo, cuerpo = _titulo_y_cuerpo(sesion, tipo, detalle)
        if _ya_alertada_en_bd(sesion, titulo):
            return False
        notificacion(
            titulo=titulo, cuerpo=escape(cuerpo), destinatario=sesion.usuario,
            url='/whatsapp/sesiones/', prioridad=1, tipo=4,
        )
        estado.set(
            _k_pendiente(sesion.id),
            {'tipo': tipo, 'detalle': (detalle or '')[:300], 'desde': time.time(), 'correo': False},
            timeout=TTL_PENDIENTE_SEG,
        )
        return True
    except Exception:
        logger.exception('No se pudo alertar al dueño de la sesión %s (%s)', getattr(sesion, 'id', '?'), tipo)
        return False


def _enviar_correo(sesion, pendiente):
    correo = getattr(sesion.usuario, 'email', '') if sesion.usuario_id else ''
    if not correo:
        return False
    from core.email_config import send_html_mail
    titulo, cuerpo = _titulo_y_cuerpo(sesion, pendiente.get('tipo'), pendiente.get('detalle'))
    send_html_mail(titulo, 'email/email_default.html', {'title': titulo, 'mensaje': cuerpo}, [correo], [])
    return True


def marcar_resuelta(sesion):
    """La sesión volvió (ready) o el dueño pulsó Reconectar.

    Limpia caída, reintentos, escalamiento y bloqueo. Las pausas temporales de
    envío (cuota del día, restricción) siguen: no dependen de la conexión.
    """
    sid = sesion.id
    estado.delete_many([_k_caida(sid), _k_backoff(sid), _k_pendiente(sid), _k_bloqueo(sid), _k_baneada(sid)])
    pausa = estado.get(_k_pausa(sid))
    if pausa and pausa.get('codigo') in CODIGOS_PAUSA_DURA:
        estado.delete(_k_pausa(sid))


def registrar_caida(sesion):
    """Marca el inicio de una caída (solo la primera vez) para el aviso de los 15 min."""
    estado.add(_k_caida(sesion.id), time.time(), timeout=TTL_PENDIENTE_SEG)


def inicio_caida(sesion):
    """Epoch del inicio de la caída en curso (la registra ahora si no había)."""
    registrar_caida(sesion)
    return float(estado.get(_k_caida(sesion.id)) or time.time())


def sesion_sin_conexion(sesion):
    """True si la sesión está caída: caída en curso en caché o estado desconectado/error en BD (se relee)."""
    from .models import SesionWhatsApp

    if estado.get(_k_caida(sesion.id)):
        return True
    estado = SesionWhatsApp.objects.filter(pk=sesion.pk).values_list('estado', flat=True).first()
    return estado in ('desconectado', 'error')


def revisar_alertas_pendientes():
    """Cron: aviso de caída prolongada (15 min) y escalamiento por correo (30 min).

    Devuelve (avisos_de_caida, correos_enviados).
    """
    from .heartbeat_view import estado_heartbeat_sesion
    from .models import SesionWhatsApp

    ahora = time.time()
    avisos = correos = 0
    for sesion in SesionWhatsApp.objects.filter(status=True, proveedor='baileys').select_related('usuario'):
        caida = estado.get(_k_caida(sesion.id))
        if caida:
            latido = estado_heartbeat_sesion(sesion.session_id) or {}
            if latido.get('estado') == 'conectado' and (latido.get('received_at') or 0) > caida + 60:
                estado.delete(_k_caida(sesion.id))
            elif ahora - caida >= AVISO_CAIDA_SEG and enviar_alerta_sesion(sesion, 'transitorio'):
                avisos += 1

        pendiente = estado.get(_k_pendiente(sesion.id))
        if pendiente and not pendiente.get('correo') and ahora - (pendiente.get('desde') or ahora) >= ESCALAR_CORREO_SEG:
            try:
                if _enviar_correo(sesion, pendiente):
                    correos += 1
            except Exception:
                logger.exception('No se pudo escalar por correo la alerta de la sesión %s', sesion.id)
            pendiente['correo'] = True
            estado.set(_k_pendiente(sesion.id), pendiente, timeout=TTL_PENDIENTE_SEG)
    return avisos, correos


def revisar_heartbeat_node():
    """Cron: avisa a los superusuarios si Node lleva más de 3 min sin latido, y cuando vuelve.

    Solo actúa si Node alguna vez mandó latidos. Devuelve True (vivo), False
    (mudo) o None (sin datos de latido: la función no está activa en Node).
    """
    from .heartbeat_view import HEARTBEAT_ULTIMO_KEY, node_esta_vivo
    from .trazas import notificar_superusers_error

    ultimo = estado.get(HEARTBEAT_ULTIMO_KEY)
    if not ultimo:
        return None
    if not node_esta_vivo():
        mudo_seg = int(time.time() - (ultimo.get('received_at') or 0))
        # Cooldown de 1 h en Redis: el de notificar_superusers_error usa la
        # caché por proceso y cada corrida del cron es un proceso nuevo.
        if not estado.add('notif_node_sin_latido', 1, 3600):
            return False
        avisado = notificar_superusers_error(
            titulo='El servicio de WhatsApp (Node) no responde',
            cuerpo=(
                f'Hace {mudo_seg // 60} min que el servicio de WhatsApp no envía su latido a Django. '
                f'Los mensajes de las sesiones QR pueden estar perdiéndose. Revisa el proceso de Node.'
            ),
            url='/whatsapp/sesiones/',
            cache_key='',
        )
        if avisado:
            estado.set('node_latido_caido', 1, timeout=TTL_ESTADO_SEG)
        return False
    if estado.get('node_latido_caido'):
        estado.delete('node_latido_caido')
        estado.delete('notif_node_sin_latido')
        notificar_superusers_error(
            titulo='El servicio de WhatsApp (Node) volvió a responder',
            cuerpo='El servicio de WhatsApp volvió a enviar su latido. Las sesiones QR retoman su actividad.',
            url='/whatsapp/sesiones/',
            cache_key='',
        )
    return True


# ---------------------------------------------------------------------------
# Bloqueos de la sesión (no se reconectan solos)
# ---------------------------------------------------------------------------

def clasificar_desconexion(reason, status_code, will_reconnect):
    """Traduce el `disconnected` de Node a: transitorio, baneo, conflicto, logout, reintentable o manual.

    Primero `willReconnect` (connectionLost, timedOut, connectionClosed,
    unavailableService, unknown: Node reintenta solo). Entre los terminales,
    solo `max_reconnect_attempts` vuelve al cron; un motivo terminal que no se
    reconoce queda para reconexión manual, nunca automática.
    """
    if will_reconnect:
        return 'transitorio'
    if reason == 'forbidden' or status_code == 403:
        return 'baneo'
    if reason == 'connectionReplaced' or status_code == 440:
        return 'conflicto'
    if reason in ('loggedOut', 'badSession', 'multideviceMismatch') or status_code in (401, 411, 500):
        return 'logout'
    if reason == 'max_reconnect_attempts':
        return 'reintentable'
    return 'manual'


def bloqueo_sesion(sesion):
    """Bloqueo vigente ({'tipo', 'mensaje', ...}) o None."""
    datos = estado.get(_k_bloqueo(sesion.id))
    if datos:
        return datos
    baneada = estado.get(_k_baneada(sesion.id))
    if baneada:
        return {'tipo': 'baneo', 'mensaje': baneada.get('motivo') or TEXTOS_ALERTA['baneo']}
    return None


def bloquear_sesion(sesion, tipo, detalle=''):
    """Deja la sesión desconectada, fuera de la reconexión automática y con los envíos pausados.

    `tipo`: 'baneo', 'conflicto', 'logout' o 'reintentos_agotados' (corte
    terminal sin motivo reconocido, o el cron agotó sus intentos). Un baneo no
    se pisa con un bloqueo menor que llegue después (Node manda `banned` y
    luego `disconnected`). Devuelve el ConfigBaileys.
    """
    from .models import ConfigBaileys

    cb, _ = ConfigBaileys.objects.get_or_create(sesion=sesion)
    previo = bloqueo_sesion(sesion)
    if previo and previo.get('tipo') == 'baneo' and tipo != 'baneo':
        return cb

    texto = TEXTOS_ALERTA[tipo]
    detalle = (detalle or '').strip()
    sesion.estado = 'desconectado'
    sesion.save(update_fields=['estado'])
    cb.desconectado_manualmente = True
    cb.error_mensaje = texto
    cb.save(update_fields=['desconectado_manualmente', 'error_mensaje'])

    estado.set(_k_bloqueo(sesion.id), {'tipo': tipo, 'mensaje': texto, 'detalle': detalle, 'desde': time.time()},
              timeout=TTL_ESTADO_SEG)
    if tipo == 'baneo':
        estado.set(_k_baneada(sesion.id), {'motivo': detalle or texto}, timeout=TTL_ESTADO_SEG)
    estado.delete_many([_k_caida(sesion.id), _k_backoff(sesion.id)])

    pausar_envios_sesion(sesion, _CODIGO_PAUSA_POR_BLOQUEO[tipo], texto,
                         timezone.now() + timedelta(seconds=TTL_ESTADO_SEG))
    pausar_campanas_sesion(sesion, f'Pausada: {texto}')
    enviar_alerta_sesion(sesion, tipo, detalle)
    return cb


# ---------------------------------------------------------------------------
# Pausa de envíos (campañas y secuencias)
# ---------------------------------------------------------------------------

def pausar_envios_sesion(sesion, codigo, mensaje, hasta=None):
    """Campañas y secuencias de la sesión no envían hasta `hasta` (por defecto, el día siguiente).

    Una pausa dura (baneo, conflicto, QR) no se reemplaza por una temporal.
    """
    hasta = hasta or proximo_reinicio_diario()
    segundos = int((hasta - timezone.now()).total_seconds())
    if segundos <= 0:
        return
    actual = estado.get(_k_pausa(sesion.id))
    if actual and actual.get('codigo') in CODIGOS_PAUSA_DURA and codigo not in CODIGOS_PAUSA_DURA:
        return
    estado.set(_k_pausa(sesion.id), {'codigo': codigo, 'mensaje': mensaje or '', 'hasta': hasta.isoformat()},
              timeout=segundos)


def envios_pausados(sesion):
    """Pausa vigente de la sesión ({'codigo', 'mensaje', 'hasta'}) o None."""
    return estado.get(_k_pausa(sesion.id))


def pausar_campana(campana, motivo, reanudar_en=None, al_reconectar=False):
    """Pasa la campaña a 'pausada' con el motivo visible en el listado.

    Con `reanudar_en`, el cron de campañas la reanuda sola a esa hora; con
    `al_reconectar`, cuando la sesión vuelve a estar conectada; sin ninguno,
    queda pausada hasta que el usuario la reanude.
    """
    from .models import Campana

    motivo = (motivo or '')[:4000]
    Campana.objects.filter(pk=campana.pk).update(estado='pausada', error_detalle=motivo)
    campana.estado = 'pausada'
    campana.error_detalle = motivo
    if al_reconectar:
        estado.set(_k_reanudar(campana.pk), REANUDAR_AL_RECONECTAR, timeout=TTL_ESTADO_SEG)
    elif reanudar_en:
        segundos = int((reanudar_en - timezone.now()).total_seconds())
        estado.set(_k_reanudar(campana.pk), reanudar_en.isoformat(), timeout=max(segundos, 0) + 24 * 3600)
    else:
        estado.delete(_k_reanudar(campana.pk))


def pausar_campanas_sesion(sesion, motivo, reanudar_en=None):
    """Pausa las campañas en curso de la sesión. Devuelve cuántas pausó."""
    from .models import Campana

    pausadas = 0
    for campana in Campana.objects.filter(status=True, sesion=sesion, estado='enviando'):
        pausar_campana(campana, motivo, reanudar_en)
        pausadas += 1
    return pausadas


def reanudacion_vencida(campana):
    """True si la campaña tenía reanudación automática y ya toca (consume la marca).

    Toca cuando llegó la hora guardada o, si se pausó por la caída de la
    sesión, cuando la sesión vuelve a estar conectada.
    """
    valor = estado.get(_k_reanudar(campana.pk))
    if not valor:
        return False
    if valor == REANUDAR_AL_RECONECTAR:
        from .models import SesionWhatsApp
        estado = SesionWhatsApp.objects.filter(pk=campana.sesion_id).values_list('estado', flat=True).first()
        if estado != 'conectado' or estado.get(_k_caida(campana.sesion_id)):
            return False
    else:
        fecha = parsear_fecha_node(valor)
        if fecha and fecha > timezone.now():
            return False
    estado.delete(_k_reanudar(campana.pk))
    return True


def cancelar_reanudacion(campana_id):
    estado.delete(_k_reanudar(campana_id))


# ---------------------------------------------------------------------------
# Reglas de fastchat para campañas por QR
# ---------------------------------------------------------------------------

def solo_contactos_que_escribieron(qs):
    """Por QR solo se envía a quien ya nos escribió: al menos un mensaje entrante suyo."""
    from .models import MensajeWhatsApp

    entrantes = MensajeWhatsApp.objects.filter(conversacion__contacto=OuterRef('pk')).filter(
        Q(remitente=OuterRef('from_number')) | Q(remitente=OuterRef('contacto_numero'))
    )
    return qs.filter(Exists(entrantes))


def validar_campana_baileys(campana, total_audiencia=None):
    """Reglas de fastchat (no límites publicados por WhatsApp) para campañas por QR.

    Devuelve (ok, motivo). Sin `total_audiencia` se omiten las reglas de
    audiencia (la vista no la calcula; el cron sí, al arrancar la campaña).
    """
    sesion = campana.sesion
    if not sesion or sesion.proveedor != 'baileys':
        return True, ''
    if '{nombre}' not in (campana.mensaje_texto or ''):
        return False, ('Por QR el mensaje debe incluir {nombre} para personalizarlo: los textos idénticos '
                       'aumentan el riesgo de bloqueo.')

    from .services import WhatsAppService
    res = WhatsAppService().antiban_estado(sesion.session_id)
    if not res.get('success'):
        return False, MOTIVO_SIN_RESPUESTA
    datos = res.get('antiban') or {}

    bloqueo = datos.get('bloqueo')
    if bloqueo:
        motivo = bloqueo.get('mensaje') if isinstance(bloqueo, dict) else ''
        return False, f'El número tiene los envíos detenidos: {motivo or "sin detalle"}.'

    dias = _entero(datos.get('diasVinculada'))
    if dias < DIAS_MINIMOS_CAMPANA_QR:
        return False, (f'El número lleva {dias} día(s) vinculado. Por QR las campañas se habilitan desde '
                       f'el día {DIAS_MINIMOS_CAMPANA_QR}.')

    if total_audiencia is not None:
        if total_audiencia == 0:
            return False, ('Ningún contacto de la audiencia te escribió antes. Por QR solo se envía a quien '
                           'ya conversó contigo.')
        restantes = datos.get('contactosFriosRestantes')
        if restantes is None and datos.get('cuotaContactosFrios') is not None:
            restantes = _entero(datos.get('cuotaContactosFrios')) - _entero(datos.get('contactosFriosHoy'))
        if restantes is not None and total_audiencia > _entero(restantes):
            return False, (f'La audiencia ({total_audiencia}) supera los contactos nuevos que quedan hoy '
                           f'({max(_entero(restantes), 0)}). Reduce la audiencia o prográmala para otro día.')
    return True, ''
