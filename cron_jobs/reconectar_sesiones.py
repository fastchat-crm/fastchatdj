"""
cron_jobs/reconectar_sesiones.py

Reconecta automáticamente sesiones de WhatsApp que se desconectaron
de forma inesperada (ej. caída del servidor Node.js, pérdida de red).

Condiciones para intentar reconectar:
  - status=True (sesión activa en Django)
  - estado='desconectado' o 'error'
  - desconectado_manualmente=False  (el usuario NO la apagó a propósito; el
    webhook también lo pone en True ante baneo 403, conflicto 440 y
    vinculación perdida 401/411/500: esas solo las reconecta una persona)

Reintentos con backoff (MIN_MINUTOS_ENTRE_INTENTOS): a los 15, 60 y 240 min de
la caída; después se detiene y se avisa al dueño. Si al reconectar Node pide QR,
la sesión se marca "requiere QR" y se avisa una sola vez.

Además, en cada corrida:
  - revisa el latido de Node (whatsapp/heartbeat_view.py): si hubo latido en
    las últimas 24 h y lleva >3 min mudo, avisa a los superusuarios (cooldown
    1 h); cuando vuelve, manda el aviso de recuperación. Nunca frena los
    reintentos por sí solo.
  - manda los avisos de caída >15 min y escala por correo las alertas que
    siguen sin resolverse a los 30 min (whatsapp/alertas_sesion.py).

Se ejecuta cada 5 minutos mediante cron / task scheduler.
"""
import os
import sys
import time

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

application = get_wsgi_application()

from django.conf import settings
from whatsapp import estado_compartido
from django.utils import timezone
from datetime import timedelta

from core.funciones import logCron
from whatsapp import alertas_sesion
from whatsapp.models import SesionWhatsApp, ConfigBaileys, EventoReconexionSesion
from whatsapp.services import WhatsAppService

PROCESO = 'Reconexión Automática de Sesiones'

# URL del webhook Django para que el servidor Node.js envíe eventos
WEBHOOK_URL = settings.URL_GENERAL + '/whatsapp/webhook_handler/'

# Minutos desde la caída para el 1.º, 2.º y 3.º intento (cuando Node ya agotó
# sus propios reintentos). Después del último se detiene: insistir cada 5 min
# no arregla un teléfono sin internet y sí suma riesgo de bloqueo.
MIN_MINUTOS_ENTRE_INTENTOS = (15, 60, 240)
BACKOFF_TTL_SEG = 2 * 24 * 3600


def run():
    logCron(PROCESO, f'Iniciando — webhook destino: {WEBHOOK_URL}')

    node_vivo = alertas_sesion.revisar_heartbeat_node()
    avisos, correos = alertas_sesion.revisar_alertas_pendientes()
    if avisos or correos:
        logCron(PROCESO, f'Alertas de salud enviadas — caídas: {avisos}, correos: {correos}', exito=True)
    if node_vivo is False:
        # Solo informativo: el latido nunca frena por sí solo los reintentos.
        logCron(PROCESO, 'Node sin latido hace más de 3 min (se avisó a los superusuarios)', exito=False)

    # Solo sesiones Baileys: Meta Cloud API no necesita reconectarse (no hay
    # socket persistente con Node). Las sesiones Meta viven mientras
    # access_token + phone_number_id sean validos.
    sesiones = SesionWhatsApp.objects.filter(
        status=True,
        activo=True,
        proveedor='baileys',
        estado__in=['desconectado', 'error'],
        config_baileys__desconectado_manualmente=False,
    ).select_related('usuario', 'config_baileys')

    if not sesiones.exists():
        logCron(PROCESO, 'Sin sesiones desconectadas inesperadamente', exito=True)
        return

    service = WhatsAppService()
    reconectadas = 0
    fallidas = 0
    ahora = time.time()

    def _registrar_evento(sesion, resultado, estado_previo, requiere_qr=False, detalle=''):
        """Deja rastro contable/observabilidad de cada reconexión. Best-effort."""
        try:
            EventoReconexionSesion.objects.create(
                sesion=sesion, resultado=resultado, estado_previo=estado_previo or '',
                requiere_qr=requiere_qr, detalle=(detalle or '')[:500],
            )
        except Exception:
            pass

    for sesion in sesiones:
        nombre = sesion.nombre or sesion.numero or sesion.session_id
        estado_previo = sesion.estado

        # Baneo, conflicto (440) o QR pendiente: solo una persona puede reconectar.
        if alertas_sesion.bloqueo_sesion(sesion):
            continue

        clave_backoff = alertas_sesion.clave_backoff(sesion.id)
        backoff = estado_compartido.get(clave_backoff)
        if not backoff:
            # Los plazos cuentan desde el inicio real de la caída (lo marca el
            # webhook): una caída transitoria que Node reintenta solo no se
            # toca hasta los 15 min.
            backoff = {'desde': alertas_sesion.inicio_caida(sesion), 'intentos': 0}
        intentos = int(backoff.get('intentos') or 0)
        if intentos >= len(MIN_MINUTOS_ENTRE_INTENTOS):
            # Reintentos agotados: el cron se detiene (desconectado_manualmente=True)
            # y queda en manos del dueño, que recibe "No pudimos reconectar…".
            alertas_sesion.bloquear_sesion(sesion, 'reintentos_agotados')
            logCron(PROCESO, f'Sesión {sesion.id} ({nombre}) — reintentos agotados; espera que el dueño pulse Reconectar', exito=False)
            continue
        if ahora - float(backoff.get('desde') or ahora) < MIN_MINUTOS_ENTRE_INTENTOS[intentos] * 60:
            estado_compartido.set(clave_backoff, backoff, timeout=BACKOFF_TTL_SEG)
            continue
        backoff['intentos'] = intentos + 1
        estado_compartido.set(clave_backoff, backoff, timeout=BACKOFF_TTL_SEG)

        try:
            logCron(PROCESO, f'Intentando reconectar sesión {sesion.id} ({nombre}) — intento {intentos + 1} de {len(MIN_MINUTOS_ENTRE_INTENTOS)}')
            result = service.create_session(sesion, WEBHOOK_URL)

            if result.get('success') and result.get('qr_code'):
                # Node ya no tiene credenciales válidas y pide QR: eso solo lo
                # resuelve una persona. Se marca "requiere QR" (el cron deja de
                # intentar) y la alerta sale una sola vez (deduplicada en caché).
                alertas_sesion.bloquear_sesion(sesion, 'logout', 'La reconexión automática pidió escanear un QR nuevo.')
                _registrar_evento(sesion, 'exito', estado_previo, requiere_qr=True)
                fallidas += 1
                logCron(PROCESO, f'Sesión {sesion.id} ({nombre}) requiere escanear QR — no se reintentará sola', exito=False)
            elif result.get('success'):
                # La sesión fue enviada al servidor Node. El estado pasará a 'conectado'
                # cuando el webhook 'ready' o 'authenticated' llegue.
                # Por ahora la marcamos 'pendiente' para evitar reconexiones repetidas.
                sesion.estado = 'pendiente'
                sesion.save(update_fields=['estado'])
                cb, _ = ConfigBaileys.objects.get_or_create(sesion=sesion)
                cb.error_mensaje = None
                if result.get('qr_code'):
                    cb.qr_code = result['qr_code']
                cb.save(update_fields=['error_mensaje', 'qr_code'])
                reconectadas += 1
                _registrar_evento(sesion, 'exito', estado_previo)
                logCron(PROCESO, f'Sesión {sesion.id} ({nombre}) enviada al servidor Node — esperando ready', exito=True)
            elif result.get('codigo') == 'baneado':
                # Node rechaza reconectar un número baneado sin relink (solo el
                # tablero lo manda): se marca baneada y el cron no insiste más.
                fallidas += 1
                alertas_sesion.bloquear_sesion(sesion, 'baneo', result.get('error') or '')
                _registrar_evento(sesion, 'fallo', estado_previo, detalle=str(result.get('error') or 'baneado'))
                logCron(PROCESO, f'Sesión {sesion.id} ({nombre}) — Node la reporta baneada; no se reintentará sola', exito=False)
            else:
                # Sin aviso por intento: el dueño recibe el de caída >15 min
                # (alertas_sesion) y, si se agotan los reintentos, el final.
                fallidas += 1
                error = result.get('error') or result.get('message') or 'Error desconocido'
                _registrar_evento(sesion, 'fallo', estado_previo, detalle=str(error))
                logCron(PROCESO, f'Sesión {sesion.id} ({nombre}) — fallo al reconectar: {error}', exito=False)

        except Exception as ex:
            fallidas += 1
            _registrar_evento(sesion, 'fallo', estado_previo, detalle=f'Excepción: {ex}')
            logCron(PROCESO, f'Error inesperado reconectando sesión {sesion.id}: {ex}', exito=False)

    logCron(PROCESO, f'Finalizado — reconectadas: {reconectadas}, fallidas: {fallidas}', exito=True)


if __name__ == '__main__':
    run()
