"""Modulo Conexiones (tablero de sesiones WhatsApp).

Diseño estilo Pancake:
- Tablero con cards de sesiones existentes.
- Boton "Conectar" abre modal unico "Agregar conexion" con sidebar de canales:
  * Desactivado  -> Baileys (legacy, QR).
  * WhatsApp     -> Meta Cloud API via OAuth Embedded Signup.
  * Resto        -> "Proximamente" (placeholder).

Las acciones POST viven aca y son minimas:
- baileys_start      -> crea placeholder + socket Node + devuelve QR.
- baileys_status     -> poll del estado del socket (por si QR expiro).
- disconnect         -> cierra Baileys en Node o marca desconectada Meta.
- delete             -> soft delete (status=False) si esta pendiente o vacia.
"""
from __future__ import annotations

import logging
import re
import uuid

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.template.loader import get_template
from django.urls import reverse

from django.utils import timezone

from core.funciones import addData, encrypt_sesion_id, get_client_ip, log, secure_module
from seguridad.conexiones import aviso_red_no_habilitada, listas_para_conectar, redes_configuradas
from seguridad.etapas import URL_CONECTAR_REDES
from seguridad.funciones_inicio import urls_permitidas
from seguridad.perfiles import es_administrador_plataforma
from seguridad.bienvenida import flujo_pedido, recordar_volver
from seguridad.redes import (REDES as REDES_DE_LA_PLATAFORMA, flujos_permitidos, habilitadas_por_el_administrador,
                             opciones_conectar)

from autenticacion.models import Usuario

from . import alertas_sesion
from .permisos_sesion import alcance_de_plataforma, companeros_de_equipo, sesion_propia, ve_todo
from .models import SesionWhatsApp, ConfigBaileys, ConfigMeta, PerfilSesionWhatsApp, ROLES_SESION, MODOS_BOT
from .services import WhatsAppService

import json
from core.errores_usuario import mensaje_de_error
from seguridad.idioma import con_idioma


def _get_or_create_config_baileys(sesion):
    """Devuelve el ConfigBaileys de la sesion, creandolo si no existe."""
    cb, _ = ConfigBaileys.objects.get_or_create(sesion=sesion)
    return cb

logger = logging.getLogger(__name__)


# ============================================================================
# Acciones POST
# ============================================================================

# Aviso de riesgo que se acepta antes de generar un QR de Baileys. Si cambia el
# texto, sube la versión: el log de auditoría guarda qué versión aceptó cada usuario.
CONSENTIMIENTO_QR_VERSION = 'qr-riesgo-v1'
CONSENTIMIENTO_QR_TEXTO = (
    'Conectar por QR usa WhatsApp Web de forma no oficial y los Términos de WhatsApp lo prohíben. '
    'WhatsApp puede restringir o bloquear el número sin aviso. fastchat pone límites que reducen el '
    'riesgo, pero no lo eliminan. No uses un número del que dependa tu negocio; para campañas usa la '
    'API oficial. Entiendo y acepto.'
)
SERVICIO_QR_SIN_RESPUESTA = (
    'El servicio de WhatsApp Web no está respondiendo. Inténtalo otra vez en unos minutos; '
    'si sigue igual, avisa al administrador.'
)


def _mensaje_fallo_qr(resultado, sesion_id):
    """Texto para la persona cuando Node no abre la cuenta QR.

    Node solo redacta el motivo cuando lo clasifica con `codigo` (número bloqueado, por ejemplo): ese texto
    se muestra tal cual. Un corte de conexión, un tiempo de espera o un 500 traen detalle técnico (host,
    puerto, traza de requests): va al registro y la persona recibe un mensaje fijo.
    """
    detalle = (resultado.get('error') or 'El servicio Node no devolvió detalle.')[:500]
    if resultado.get('codigo'):
        return detalle
    logger.error('baileys_start: el servicio de WhatsApp Web no abrió la cuenta %s: %s', sesion_id, detalle)
    return SERVICIO_QR_SIN_RESPUESTA


def _accion_baileys_start(request):
    """Crea (o reusa) una sesion Baileys pendiente, abre socket en Node y
    devuelve el QR base64 para renderizar en el modal.

    Exige el aviso de riesgo aceptado (`acepta_riesgo_qr=1`) y lo deja en el
    log de auditoría (usuario, fecha, IP y versión del texto). Al reconectar
    una sesión existente conserva su session_id —Node no reinicia el
    calentamiento anti-ban— y manda `relink: true` (solo aquí: el cron nunca).
    """
    aviso = aviso_red_no_habilitada(request.user, 'whatsapp_qr')
    if aviso:
        return JsonResponse({'error': True, 'message': aviso})
    if request.POST.get('acepta_riesgo_qr') != '1':
        return JsonResponse({
            'error': True,
            'message': 'Para generar el QR primero marca la casilla y acepta el aviso de riesgo.',
        })

    svc = WhatsAppService()
    session_id = request.POST.get('session_id') or 0
    sesion = SesionWhatsApp.objects.filter(id=session_id, usuario=request.user).first()
    creada_ahora = False
    if not sesion:
        sesion = SesionWhatsApp.objects.create(
            estado='pendiente',
            usuario=request.user,
            session_id=str(uuid.uuid4()),
            proveedor='baileys',
        )
        creada_ahora = True
        log(f"Sesion Baileys placeholder creada (ID: {sesion.id})", request, "add", obj=sesion.id)

    log(
        f'Aviso de riesgo QR aceptado (versión {CONSENTIMIENTO_QR_VERSION}) — sesión {sesion.id} — '
        f'usuario {request.user.username} — IP {get_client_ip(request)} — {timezone.now().isoformat()}',
        request, 'add', obj=sesion.id,
    )

    cb = _get_or_create_config_baileys(sesion)
    relink = not creada_ahora and sesion.estado != 'conectado'

    if sesion.estado in ('desconectado', 'error'):
        sesion.estado = 'pendiente'
        sesion.save(update_fields=['estado'])
        cb.qr_code = ''
        cb.whatsapp_id = ''
        cb.error_mensaje = None
        cb.desconectado_manualmente = False
        cb.save(update_fields=['qr_code', 'whatsapp_id', 'error_mensaje', 'desconectado_manualmente'])
    if relink:
        # Una persona decidió reconectar: se limpian bloqueo, reintentos y avisos pendientes.
        alertas_sesion.marcar_resuelta(sesion)

    webhook_url = request.build_absolute_uri(reverse('whatsapp_webhook_handler'))
    result = svc.create_session(sesion, webhook_url, relink=relink)
    if not result.get('success'):
        err = _mensaje_fallo_qr(result, sesion.id)
        sesion.estado = 'error'
        sesion.save(update_fields=['estado'])
        cb.error_mensaje = err
        cb.save(update_fields=['error_mensaje'])
        return JsonResponse({'error': True, 'sesion_id': sesion.id, 'message': err})

    cb.qr_code = result.get('qr_code') or ''
    cb.save(update_fields=['qr_code'])
    return JsonResponse({
        'error':     False,
        'sesion_id': sesion.id,
        'qr':        cb.qr_code,
        'estado':    sesion.estado,
    })


def _accion_baileys_status(request):
    """Poll del estado de una sesion Baileys (por si el QR expiro o ya se escaneo)."""
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('sesion_id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    cb = getattr(sesion, 'config_baileys', None)
    return JsonResponse({
        'error':     False,
        'estado':    sesion.estado,
        'numero':    sesion.numero or '',
        'qr':        (cb.qr_code if cb else '') or '',
        'mensaje':   (cb.error_mensaje if cb else '') or '',
    })


def _accion_disconnect(request):
    sesion = SesionWhatsApp.objects.filter(
        id=request.POST.get('id'), usuario=request.user, proveedor__in=PROVEEDORES_WHATSAPP).first()
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    if sesion.es_baileys:
        try:
            WhatsAppService().close_session(sesion.session_id)
        except Exception as ex:
            logger.warning("close_session fallo (id=%s): %s", sesion.id, ex)
        cb = _get_or_create_config_baileys(sesion)
        cb.desconectado_manualmente = True
        cb.error_mensaje = None
        cb.save(update_fields=['desconectado_manualmente', 'error_mensaje'])
    sesion.estado = 'desconectado'
    sesion.save(update_fields=['estado'])
    log(f"Sesion {sesion.id} desconectada", request, "change", obj=sesion.id)
    return JsonResponse({'error': False, 'message': 'Cuenta desconectada.'})


def _accion_delete(request):
    """Consumido por `eliminarajax` de base.html. En exito devuelve
    `{error:false}`; en error devuelve `[{error:true, message:...}]` (array)
    porque eliminarajax lee `data[0].message` en el path de error.
    """
    sesion = SesionWhatsApp.objects.filter(
        id=request.POST.get('id'), usuario=request.user, proveedor__in=PROVEEDORES_WHATSAPP).first()
    if not sesion:
        return JsonResponse([{'error': True, 'message': 'Cuenta no encontrada.'}], safe=False)
    if sesion.es_baileys:
        try:
            WhatsAppService().close_session(sesion.session_id)
        except Exception:
            pass
    sesion.status = False
    sesion.estado = 'desconectado'
    sesion.save(
        request=request,
        update_fields=['status', 'estado', 'fecha_modificacion', 'usuario_modificacion'],
    )
    log(f"Sesion {sesion.id} eliminada (soft) status=False", request, "del", obj=sesion.id)
    return JsonResponse({'error': False, 'message': 'Cuenta eliminada.'})


def _accion_delete_pausadas_huerfanas(request):
    qs = (
        SesionWhatsApp.objects.filter(status=True, usuario=request.user, activo=False, proveedor__in=PROVEEDORES_WHATSAPP)
        .annotate(_nc=Count('contacto'))
        .filter(_nc=0)
    )
    ids = list(qs.values_list('id', flat=True))
    if not ids:
        return JsonResponse({'error': False, 'eliminadas': 0, 'message': 'No orphan paused sessions to delete.'})
    eliminadas = 0
    for sesion in qs:
        if sesion.es_baileys:
            try:
                WhatsAppService().close_session(sesion.session_id)
            except Exception:
                pass
        sesion.status = False
        sesion.estado = 'desconectado'
        sesion.save(
            request=request,
            update_fields=['status', 'estado', 'fecha_modificacion', 'usuario_modificacion'],
        )
        eliminadas += 1
    log(f"Bulk delete pausadas huerfanas: {eliminadas} sesiones (ids={ids})", request, "del")
    return JsonResponse({
        'error': False,
        'eliminadas': eliminadas,
        'message': f'{eliminadas} paused orphan session(s) deleted.'
    })


def _accion_delete_bulk(request):
    raw = request.POST.get('ids') or ''
    try:
        ids = [int(x) for x in raw.split(',') if x.strip().isdigit()]
    except Exception:
        ids = []
    if not ids:
        return JsonResponse({'error': True, 'message': 'No session ids provided.'})
    qs = SesionWhatsApp.objects.filter(id__in=ids, status=True, usuario=request.user, proveedor__in=PROVEEDORES_WHATSAPP)
    eliminadas = 0
    for sesion in qs:
        if sesion.es_baileys:
            try:
                WhatsAppService().close_session(sesion.session_id)
            except Exception:
                pass
        sesion.status = False
        sesion.estado = 'desconectado'
        sesion.save(
            request=request,
            update_fields=['status', 'estado', 'fecha_modificacion', 'usuario_modificacion'],
        )
        eliminadas += 1
    log(f"Bulk delete sesiones: {eliminadas} (ids={ids})", request, "del")
    return JsonResponse({
        'error': False,
        'eliminadas': eliminadas,
        'message': f'{eliminadas} session(s) deleted.'
    })


def _accion_baileys_verificar(request):
    """Pinguea Node para confirmar que el socket Baileys sigue vivo."""
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('id'), usuario=request.user).first()
    if not sesion or not sesion.es_baileys:
        return JsonResponse({'error': True, 'message': 'Solo aplica a cuentas Baileys.'})
    svc = WhatsAppService()
    r = svc.check_session_status(sesion.session_id)
    cb = _get_or_create_config_baileys(sesion)
    if not r.get('success'):
        if r.get('not_found') and sesion.estado == 'conectado':
            sesion.estado = 'desconectado'
            sesion.save(update_fields=['estado'])
            cb.error_mensaje = 'Socket no existe en Node.'
            cb.save(update_fields=['error_mensaje'])
        return JsonResponse({'error': True, 'message': r.get('error') or 'No se pudo verificar.'})
    conectado = r.get('connected')
    if conectado and sesion.estado != 'conectado':
        sesion.estado = 'conectado'
        sesion.save(update_fields=['estado'])
        cb.error_mensaje = None
        cb.save(update_fields=['error_mensaje'])
    elif not conectado and sesion.estado == 'conectado':
        sesion.estado = 'desconectado'
        sesion.save(update_fields=['estado'])
        cb.error_mensaje = 'Socket caido (detectado al verificar).'
        cb.save(update_fields=['error_mensaje'])
    return JsonResponse({
        'error': False, 'connected': conectado, 'estado': sesion.estado,
        'message': 'Socket activo.' if conectado else 'Socket no responde.',
    })


def _accion_meta_validar(request):
    """Sincroniza credenciales Meta contra Graph API y popula numero/quality."""
    from .sesiones_common import sincronizar_meta_desde_graph
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('id'), usuario=request.user).first()
    if not sesion or not sesion.es_meta:
        return JsonResponse({'error': True, 'message': 'Solo aplica a cuentas Meta.'})
    cfg = getattr(sesion, 'config_meta', None)
    if not cfg:
        return JsonResponse({'error': True, 'message': 'Cuenta sin ConfigMeta.'})
    ok, info = sincronizar_meta_desde_graph(sesion, cfg)
    if not ok:
        return JsonResponse({'error': True, 'message': info.get('message') or 'Fallo la validacion.'})
    sesion.refresh_from_db()
    cfg.refresh_from_db()
    return JsonResponse({
        'error': False,
        'message': info.get('message'),
        'numero': sesion.numero,
        'estado': sesion.estado,
        # Datos ricos para el modal de revalidación
        'display_phone_number': cfg.display_phone_number or '',
        'verified_name': info.get('verified_name') or '',
        'quality_rating': cfg.quality_rating or 'UNKNOWN',
        'messaging_limit_tier': cfg.get_messaging_limit_tier_display() if cfg.messaging_limit_tier else '',
        'waba_id': cfg.waba_id,
        'phone_number_id': cfg.phone_number_id,
        'ultima_sincronizacion': cfg.ultima_sincronizacion.isoformat() if cfg.ultima_sincronizacion else None,
    })


def _accion_meta_test_credenciales(request):
    """Dry-run against Graph with credentials provided in POST.

    Used by the edit panel of the transport-data modal to verify new
    credentials before persisting them. Does not touch the database.
    """
    from .meta_manual_view import _validar_con_graph
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('id'), usuario=request.user).first()
    if not sesion or not sesion.es_meta:
        return JsonResponse({'error': True, 'message': 'Only applies to Meta sessions.'})

    waba_id = (request.POST.get('waba_id') or '').strip()
    phone_number_id = (request.POST.get('phone_number_id') or '').strip()
    access_token = (request.POST.get('access_token') or '').strip()
    if not (waba_id and phone_number_id and access_token):
        return JsonResponse({'error': True, 'message': 'WABA ID, Phone Number ID and Access Token are required.'})

    res = _validar_con_graph(waba_id, phone_number_id, access_token)
    if not res.get('ok'):
        return JsonResponse({'error': True, 'message': res.get('error', 'Meta rejected the credentials.')})

    return JsonResponse({
        'error': False,
        'message': 'Meta accepted the credentials.',
        'waba_name': res.get('waba_name', ''),
        'display_phone_number': res.get('display_phone_number', ''),
        'verified_name': res.get('verified_name', ''),
        'quality_rating': res.get('quality_rating', ''),
    })


def _accion_meta_actualizar_credenciales(request):
    """Persist new credentials for an existing Meta session.

    Re-validates against Graph, updates ConfigMeta, marks the session as
    connected and re-subscribes the WABA to the Meta App.
    """
    from .meta_manual_view import _validar_con_graph, _suscribir_waba_a_app
    from .sesiones_common import sincronizar_meta_desde_graph
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('id'), usuario=request.user).first()
    if not sesion or not sesion.es_meta:
        return JsonResponse({'error': True, 'message': 'Only applies to Meta sessions.'})
    cfg = getattr(sesion, 'config_meta', None)
    if not cfg:
        return JsonResponse({'error': True, 'message': 'Session has no ConfigMeta loaded.'})

    waba_id = (request.POST.get('waba_id') or '').strip()
    phone_number_id = (request.POST.get('phone_number_id') or '').strip()
    business_account_id = (request.POST.get('business_account_id') or '').strip()
    display_phone_number = (request.POST.get('display_phone_number') or '').strip()
    access_token = (request.POST.get('access_token') or '').strip()
    if not (waba_id and phone_number_id and access_token):
        return JsonResponse({'error': True, 'message': 'WABA ID, Phone Number ID and Access Token are required.'})

    clash = ConfigMeta.objects.filter(phone_number_id=phone_number_id).exclude(sesion_id=sesion.id).first()
    if clash:
        return JsonResponse({
            'error': True,
            'message': f'Phone Number ID {phone_number_id} is already used by another session.',
        })

    chequeo = _validar_con_graph(waba_id, phone_number_id, access_token)
    if not chequeo.get('ok'):
        return JsonResponse({'error': True, 'message': chequeo.get('error', 'Meta rejected the credentials.')})

    cfg.waba_id = waba_id
    cfg.phone_number_id = phone_number_id
    cfg.business_account_id = business_account_id or None
    cfg.display_phone_number = display_phone_number or chequeo.get('display_phone_number') or cfg.display_phone_number
    cfg.verified_name = chequeo.get('verified_name') or cfg.verified_name
    cfg.quality_rating = chequeo.get('quality_rating') or cfg.quality_rating or 'UNKNOWN'
    cfg.access_token = access_token
    cfg.alta_manual = True
    cfg.save(request)

    sesion.numero = cfg.display_phone_number or sesion.numero
    if sesion.estado != 'conectado':
        sesion.estado = 'conectado'
    sesion.save(request)

    try:
        sincronizar_meta_desde_graph(sesion, cfg)
    except Exception as ex:
        logger.warning("sincronizar_meta_desde_graph failed on credentials update: %s", ex)

    sub_res = _suscribir_waba_a_app(waba_id, access_token)
    log(f"Meta credentials updated for session {sesion.id}", request, "change", obj=sesion.id)

    return JsonResponse({
        'error': False,
        'message': 'Credentials updated and connection re-tested successfully.',
        'estado': sesion.estado,
        'numero': sesion.numero,
        'display_phone_number': cfg.display_phone_number or '',
        'verified_name': cfg.verified_name or '',
        'waba_suscrita': sub_res.get('ok'),
        'waba_suscrita_error': sub_res.get('error') if not sub_res.get('ok') else None,
    })


def _accion_meta_plantilla_prueba(request):
    """Envia una plantilla Meta a un numero como test."""
    from .services import get_whatsapp_service
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('id'), usuario=request.user).first()
    if not sesion or not sesion.es_meta:
        return JsonResponse({'error': True, 'message': 'Solo aplica a cuentas Meta.'})
    destino = (request.POST.get('destino') or '').strip()
    plantilla = (request.POST.get('plantilla') or 'hello_world').strip()
    idioma = (request.POST.get('idioma') or 'en_US').strip()
    if not destino:
        return JsonResponse({'error': True, 'message': 'Ingresa un numero de destino.'})
    svc = get_whatsapp_service(sesion)
    r = svc.send_template(sesion.session_id, destino, plantilla, idioma=idioma)
    if not r.get('success'):
        return JsonResponse({'error': True, 'message': r.get('error') or 'No se pudo enviar la plantilla.'})
    log(f"Plantilla de prueba '{plantilla}' ({idioma}) enviada desde sesion {sesion.id} a {destino}",
        request, "change", obj=sesion.id)
    return JsonResponse({
        'error': False,
        'message': f'Plantilla "{plantilla}" enviada a +{destino}.',
        'message_id': r.get('message_id'),
    })


def _accion_toggle_activo(request):
    """Activa o pausa la sesión a nivel servicio.

    Cuando `activo=False`:
    - `process_incoming_message` corta de inmediato (no IA, no respuesta).
    - Cron de despedidas, programados, reconexión y campañas filtran fuera
      esta sesión.

    No toca el estado del socket Baileys/Meta — la sesión sigue conectada
    pero no procesa. Útil para suspender el servicio a un cliente sin
    romper la integración ni borrar datos.
    """
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    sesion.activo = not bool(sesion.activo)
    sesion.save(update_fields=['activo'])
    accion_log = 'activada' if sesion.activo else 'pausada'
    log(f"Sesion {sesion.id} {accion_log}", request, "change", obj=sesion.id)
    return JsonResponse({
        'error': False,
        'activo': sesion.activo,
        'message': (
            'Sesión activada — vuelve a procesar mensajes y enviar respuestas.'
            if sesion.activo else
            'Sesión pausada — no procesa mensajes ni consume API hasta reactivarla.'
        ),
    })


def _accion_editar(request):
    """Guarda cambios del modal "Modificar": campos basicos de la sesion.

    Responde en formato array (compatible con `static/js/forms.js`):
    `[{error: bool, message: str, reload?: bool, ...}]`.
    """
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse([{'error': True, 'message': 'Cuenta no encontrada.'}], safe=False)
    nombre = (request.POST.get('nombre') or '').strip()
    if not nombre:
        return JsonResponse([{
            'error': True,
            'message': 'El nombre es obligatorio.',
            'form': [{'nombre': 'El nombre es obligatorio.'}],
        }], safe=False)
    modo_bot = request.POST.get('modo_bot') or sesion.modo_bot
    if modo_bot not in dict(MODOS_BOT):
        return JsonResponse([{
            'error': True,
            'message': 'El modo del bot no es válido.',
            'form': [{'modo_bot': 'Elige uno de la lista.'}],
        }], safe=False)
    sesion.nombre = nombre
    sesion.modo_bot = modo_bot
    sesion.language = request.POST.get('language') or sesion.language
    sesion.zona_horaria = (request.POST.get('zona_horaria') or sesion.zona_horaria).strip()
    sesion.mensaje_bienvenida = (request.POST.get('mensaje_bienvenida') or '').strip() or None
    sesion.mensaje_despedida   = (request.POST.get('mensaje_despedida')   or '').strip() or None
    sesion.mensaje_handoff     = (request.POST.get('mensaje_handoff')     or '').strip() or None
    sesion.mensaje_reconexion  = (request.POST.get('mensaje_reconexion')  or '').strip() or None
    sesion.reconexion_activa   = (request.POST.get('reconexion_activa') in ('on', 'true', '1', 'True'))
    sesion.auto_asignar_round_robin = (
        request.POST.get('auto_asignar_round_robin') in ('on', 'true', '1', 'True')
    )
    horas_aviso_raw = (request.POST.get('horas_aviso_por_caducar') or '').strip()
    if horas_aviso_raw:
        if not horas_aviso_raw.isdigit():
            return JsonResponse([{
                'error': True,
                'message': 'El aviso de ventana por caducar debe ser un número entero de horas.',
                'form': [{'horas_aviso_por_caducar': 'Valor inválido.'}],
            }], safe=False)
        horas_aviso_val = int(horas_aviso_raw)
        if horas_aviso_val < 1 or horas_aviso_val > 23:
            return JsonResponse([{
                'error': True,
                'message': 'El aviso de ventana por caducar debe estar entre 1 y 23 horas.',
                'form': [{'horas_aviso_por_caducar': 'Rango permitido: 1 a 23.'}],
            }], safe=False)
        sesion.horas_aviso_por_caducar = horas_aviso_val
    horas_reactivar_raw = (request.POST.get('horas_reactivar_bot') or '').strip()
    if horas_reactivar_raw:
        if not horas_reactivar_raw.isdigit():
            return JsonResponse([{
                'error': True,
                'message': 'La reactivación del bot debe ser un número entero de horas.',
                'form': [{'horas_reactivar_bot': 'Valor inválido.'}],
            }], safe=False)
        horas_reactivar_val = int(horas_reactivar_raw)
        if horas_reactivar_val > 720:
            return JsonResponse([{
                'error': True,
                'message': 'La reactivación del bot no puede superar las 720 horas (30 días).',
                'form': [{'horas_reactivar_bot': 'Rango permitido: 0 a 720.'}],
            }], safe=False)
        sesion.horas_reactivar_bot = horas_reactivar_val
    if request.POST.get('cierre_agradecer_en_formulario') == '1':
        sesion.cerrar_al_agradecer = request.POST.get('cerrar_al_agradecer') in ('on', 'true', '1', 'True')
    horas_cierre_raw = (request.POST.get('horas_cierre_agradecimiento') or '').strip()
    if horas_cierre_raw:
        if not horas_cierre_raw.isdigit() or not 1 <= int(horas_cierre_raw) <= 72:
            return JsonResponse([{
                'error': True,
                'message': 'El margen antes de cerrar debe ser un número entero entre 1 y 72 horas.',
                'form': [{'horas_cierre_agradecimiento': 'Rango permitido: 1 a 72.'}],
            }], safe=False)
        sesion.horas_cierre_agradecimiento = int(horas_cierre_raw)
    min_sesion_raw = (request.POST.get('min_sesion') or '').strip()
    if min_sesion_raw:
        if not min_sesion_raw.isdigit():
            return JsonResponse([{
                'error': True,
                'message': 'La duración de la cuenta debe ser un número entero de minutos.',
                'form': [{'min_sesion': 'Valor inválido.'}],
            }], safe=False)
        min_sesion_val = int(min_sesion_raw)
        if min_sesion_val < 1 or min_sesion_val > 1440:
            return JsonResponse([{
                'error': True,
                'message': 'La duración de la cuenta debe estar entre 1 y 1440 minutos (24 horas).',
                'form': [{'min_sesion': 'Rango permitido: 1 a 1440.'}],
            }], safe=False)
        sesion.min_sesion = min_sesion_val
    # Agente IA (opcional — llega como id o vacio)
    agente_id = request.POST.get('agente_ia') or ''
    if agente_id.isdigit():
        from crm.models import AgentesIA
        agentes_permitidos = AgentesIA.objects.filter(id=int(agente_id), status=True)
        if not ve_todo(request.user) and int(agente_id) != sesion.agente_ia_id:
            agentes_permitidos = agentes_permitidos.filter(perfil__usuario=request.user)
        agente = agentes_permitidos.first()
        if agente is None:
            return JsonResponse([{
                'error': True,
                'message': 'El agente IA seleccionado no existe o no te pertenece.',
            }], safe=False)
        sesion.agente_ia = agente
    elif agente_id == '':
        sesion.agente_ia = None
    # Departamentos asociados (M2M) — aplica a los modos con flujo (tradicional e híbrido).
    # Llegan como lista de ids vía multi-select. En los otros modos ignoramos
    # el cambio para no perder asociaciones por error.
    from crm.permisos_departamento import departamentos_visibles
    if sesion.modo_bot in ('tradicional', 'hibrido'):
        ids_post = request.POST.getlist('departamentos') or []
        ids_validos = [int(x) for x in ids_post if x.isdigit()]
        deptos_qs = departamentos_visibles(request.user).filter(id__in=ids_validos, status=True)
        if deptos_qs.count() != len(set(ids_validos)):
            return JsonResponse([{
                'error': True,
                'message': 'Uno de los departamentos seleccionados no existe o no te pertenece.',
            }], safe=False)
        # Departamento default: debe estar dentro de los seleccionados en el M2M.
        depto_id = request.POST.get('departamento_default') or ''
        depto_default = None
        if depto_id.isdigit():
            depto_default = deptos_qs.filter(id=int(depto_id)).first()
            if depto_default is None:
                return JsonResponse([{
                    'error': True,
                    'message': 'El departamento de entrada debe estar dentro de los seleccionados.',
                }], safe=False)
        sesion.departamento_default = depto_default
        sesion.save()
        sesion.departamentos.set(deptos_qs)
    else:
        sesion.save()
    log(f"Sesion {sesion.id} editada", request, "change", obj=sesion.id)
    return JsonResponse([{
        'error': False,
        'message': 'Cambios guardados.',
        'reload': True,
    }], safe=False)


def _accion_editar_alertas(request):
    """Guarda la configuración de alertas al asesor (modal "Configuración de
    alertas"): qué evento avisa (llegada / reasignación manual) y por qué canal
    (correo / WhatsApp). La notificación interna siempre se envía.

    Responde en formato array (compatible con `static/js/forms.js`).
    """
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse([{'error': True, 'message': 'Cuenta no encontrada.'}], safe=False)
    _si = ('on', 'true', '1', 'True')
    sesion.avisar_asesor_llegada      = (request.POST.get('avisar_asesor_llegada') in _si)
    sesion.avisar_asesor_reasignacion = (request.POST.get('avisar_asesor_reasignacion') in _si)
    sesion.avisar_asesor_por_correo   = (request.POST.get('avisar_asesor_por_correo') in _si)
    sesion.avisar_asesor_por_whatsapp = (request.POST.get('avisar_asesor_por_whatsapp') in _si)
    sesion.save(update_fields=[
        'avisar_asesor_llegada', 'avisar_asesor_reasignacion',
        'avisar_asesor_por_correo', 'avisar_asesor_por_whatsapp',
    ])
    log(f"Sesion {sesion.id} — alertas al asesor actualizadas", request, "change", obj=sesion.id)
    return JsonResponse([{
        'error': False,
        'message': 'Configuración de alertas guardada.',
    }], safe=False)


# ============================================================================
# Menús rápidos por sesión (CRUD + envío)
# ============================================================================

COLOR_MENU_RAPIDO = re.compile(r'#[0-9a-fA-F]{6}')


def _accion_menu_rapido_listar(request):
    """Lista menús rápidos de una sesión + cataloga sus opciones para el
    chip-bar de /whatsapp/conversaciones/."""
    from .models import MenuRapidoSesion
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('sesion_id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    items = list(
        MenuRapidoSesion.objects.filter(sesion=sesion, status=True).order_by('nombre')
        .values('id', 'nombre', 'color', 'cuerpo', 'header', 'footer', 'opciones')
    )
    return JsonResponse({'error': False, 'sesion_id': sesion.id, 'items': items})


def _accion_menu_rapido_guardar(request):
    """Crea o actualiza un menú rápido. Si vino `id`, edita; si no, crea."""
    from .models import MenuRapidoSesion
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('sesion_id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    nombre = (request.POST.get('nombre') or '').strip()
    if not nombre:
        return JsonResponse({'error': True, 'message': 'El nombre es obligatorio.'})
    # El color va a un atributo style en el navegador: solo #RRGGBB (fullmatch, no `$`, que acepta un salto final).
    color = (request.POST.get('color') or '#16a34a').strip()
    if not COLOR_MENU_RAPIDO.fullmatch(color):
        return JsonResponse({'error': True, 'message': 'El color debe tener el formato #RRGGBB.'})

    raw_opciones = request.POST.get('opciones') or '[]'
    try:
        import json as _json
        opciones = _json.loads(raw_opciones)
        if not isinstance(opciones, list):
            raise ValueError('Debe ser una lista.')
        # Validar y limpiar cada opción.
        clean = []
        for o in opciones[:10]:  # Meta acepta máx 10 en lista, 3 en buttons
            if not isinstance(o, dict):
                continue
            etq = (o.get('etiqueta') or '').strip()[:24]  # Meta ≤24 chars
            valor = (o.get('valor') or etq).strip()[:256]
            if etq and valor:
                clean.append({'etiqueta': etq, 'valor': valor})
        if not clean:
            return JsonResponse({'error': True, 'message': 'Agrega al menos un botón válido.'})
    except (ValueError, TypeError) as ex:
        return JsonResponse({'error': True, 'message': f'Opciones inválidas: {ex}'})

    menu_id = request.POST.get('id') or ''
    defaults = {
        'sesion':  sesion,
        'nombre':  nombre[:80],
        'color':   color,
        'cuerpo':  (request.POST.get('cuerpo') or '').strip()[:1024],
        'header':  (request.POST.get('header') or '').strip()[:60],
        'footer':  (request.POST.get('footer') or '').strip()[:60],
        'opciones': clean,
    }
    if menu_id.isdigit():
        menu = MenuRapidoSesion.objects.filter(id=int(menu_id), sesion=sesion).first()
        if not menu:
            return JsonResponse({'error': True, 'message': 'Menú no encontrado.'})
        for k, v in defaults.items():
            setattr(menu, k, v)
        menu.save()
        creado = False
    else:
        menu = MenuRapidoSesion.objects.create(**defaults)
        creado = True
    log(f"Menú rápido {'creado' if creado else 'actualizado'}: sesion={sesion.id} menu={menu.id}",
        request, "add" if creado else "change", obj=menu.id)
    return JsonResponse({
        'error': False, 'creado': creado, 'menu_id': menu.id,
        'message': 'Menú guardado.',
    })


def _accion_menu_rapido_eliminar(request):
    from .models import MenuRapidoSesion
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('sesion_id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    menu = MenuRapidoSesion.objects.filter(id=request.POST.get('id'), sesion=sesion).first()
    if not menu:
        return JsonResponse({'error': True, 'message': 'Menú no encontrado.'})
    menu.status = False
    menu.save()
    log(f"Menú rápido eliminado: {menu.id}", request, "del", obj=menu.id)
    return JsonResponse({'error': False, 'message': 'Menú eliminado.'})


@login_required
def mensajes_rapidos_view(request, sesion_id):
    """Página de configuración de mensajes rápidos de una sesión: respuestas
    rápidas + menús rápidos, cada uno con su listado y CRUD (no modal).
    Estilo /agenda/configuracion/. El CRUD usa las acciones AJAX existentes.
    """
    from .models import RespuestaRapidaSesion, MenuRapidoSesion
    sesion = SesionWhatsApp.objects.filter(id=sesion_id, usuario=request.user).first()
    if not sesion:
        return redirect('/whatsapp/sesiones/')
    data = {
        'titulo': f'Mensajes rápidos · {sesion.nombre or sesion.numero}',
        'ruta': request.path,
        'sesion': sesion,
        'respuestas': RespuestaRapidaSesion.objects.filter(
            sesion=sesion, status=True).order_by('titulo'),
        'menus': MenuRapidoSesion.objects.filter(
            sesion=sesion, status=True).order_by('nombre'),
        'tab': (request.GET.get('tab') or 'respuestas'),
    }
    addData(request, data)
    return render(request, 'whatsapp/sesiones/mensajes_rapidos.html', data)


def _accion_respuesta_rapida_listar(request):
    """Lista las respuestas rápidas (texto guardado) de una sesión para el
    panel del composer en /whatsapp/conversaciones/."""
    from .models import RespuestaRapidaSesion
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('sesion_id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    items = list(
        RespuestaRapidaSesion.objects.filter(sesion=sesion, status=True).order_by('titulo')
        .values('id', 'titulo', 'cuerpo')
    )
    return JsonResponse({'error': False, 'sesion_id': sesion.id, 'items': items})


def _accion_respuesta_rapida_guardar(request):
    """Crea o actualiza una respuesta rápida. Si vino `id`, edita; si no, crea."""
    from .models import RespuestaRapidaSesion
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('sesion_id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    titulo = (request.POST.get('titulo') or '').strip()
    if not titulo:
        return JsonResponse({'error': True, 'message': 'El título es obligatorio.'})
    cuerpo = (request.POST.get('cuerpo') or '').strip()
    if not cuerpo:
        return JsonResponse({'error': True, 'message': 'El mensaje es obligatorio.'})

    defaults = {
        'sesion': sesion,
        'titulo': titulo[:80],
        'cuerpo': cuerpo[:4096],
    }
    resp_id = request.POST.get('id') or ''
    if resp_id.isdigit():
        resp = RespuestaRapidaSesion.objects.filter(id=int(resp_id), sesion=sesion).first()
        if not resp:
            return JsonResponse({'error': True, 'message': 'Respuesta no encontrada.'})
        for k, v in defaults.items():
            setattr(resp, k, v)
        resp.save()
        creado = False
    else:
        resp = RespuestaRapidaSesion.objects.create(**defaults)
        creado = True
    log(f"Respuesta rápida {'creada' if creado else 'actualizada'}: sesion={sesion.id} resp={resp.id}",
        request, "add" if creado else "change", obj=resp.id)
    return JsonResponse({
        'error': False, 'creado': creado, 'respuesta_id': resp.id,
        'message': 'Respuesta guardada.',
    })


def _accion_respuesta_rapida_eliminar(request):
    from .models import RespuestaRapidaSesion
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('sesion_id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    resp = RespuestaRapidaSesion.objects.filter(id=request.POST.get('id'), sesion=sesion).first()
    if not resp:
        return JsonResponse({'error': True, 'message': 'Respuesta no encontrada.'})
    resp.status = False
    resp.save()
    log(f"Respuesta rápida eliminada: {resp.id}", request, "del", obj=resp.id)
    return JsonResponse({'error': False, 'message': 'Respuesta eliminada.'})


def _accion_menu_rapido_enviar(request):
    """Envía un menú rápido a una conversación activa. Auto-detecta canal:
    Meta → interactive buttons (≤3) o list (>3). Baileys → texto numerado."""
    from datetime import timedelta
    from django.utils import timezone
    from asgiref.sync import async_to_sync
    from channels.layers import get_channel_layer
    from .funcionesWhatsappConversacion import MENSAJE_SESION_PAUSADA, sesion_pausada
    from .models import (
        MenuRapidoSesion, ConversacionWhatsApp, MensajeWhatsApp,
    )
    from .permisos_sesion import puede_ver_conversacion
    from .services import get_whatsapp_service

    try:
        conv_id = int(request.POST.get('conversacion_id') or 0)
        menu_id = int(request.POST.get('menu_id') or 0)
    except (TypeError, ValueError):
        return JsonResponse({'error': True, 'message': 'IDs inválidos.'})

    conv = ConversacionWhatsApp.objects.select_related(
        'contacto', 'contacto__sesion'
    ).filter(pk=conv_id).first()
    # Alcance antes que cualquier otra respuesta: la conversación de otro equipo
    # responde igual que una inexistente (no revela si existe, si cerró ni si su
    # cuenta está en pausa).
    if not conv or not puede_ver_conversacion(request.user, conv):
        return JsonResponse({'error': True, 'message': 'Conversación no encontrada.'})
    if conv.conversacion_finalizada:
        return JsonResponse({'error': True, 'message': 'La conversación ya cerró.'})

    sesion = conv.contacto.sesion
    if sesion_pausada(sesion):
        return JsonResponse({'error': True, 'message': MENSAJE_SESION_PAUSADA})
    menu = MenuRapidoSesion.objects.filter(pk=menu_id, sesion=sesion, status=True).first()
    if not menu:
        return JsonResponse({'error': True, 'message': 'Menú no pertenece a esta cuenta.'})

    opciones = menu.opciones or []
    if not opciones:
        return JsonResponse({'error': True, 'message': 'El menú no tiene opciones.'})

    destino = conv.contacto.from_number
    service = get_whatsapp_service(sesion)
    if sesion.es_baileys and '@' not in destino:
        destino = service.format_phone_number(destino)

    cuerpo = menu.cuerpo or ''
    persistido_text = cuerpo
    ahora = timezone.now()
    success = False
    err = ''

    # Intentar interactive si Meta y service lo soporta.
    if sesion.es_meta and hasattr(service, 'send_interactive_buttons'):
        # Meta: ≤3 → buttons, >3 → list (hasta 10).
        if len(opciones) <= 3:
            buttons = [{'id': o['valor'][:256], 'title': o['etiqueta'][:20]} for o in opciones[:3]]
            r = service.send_interactive_buttons(
                sesion.session_id, destino, cuerpo or '👇 Elige una opción:',
                buttons, header_text=(menu.header or None),
                footer_text=(menu.footer or None), conversacion_id=conv.id,
            )
        else:
            rows = [{'id': o['valor'][:200], 'title': o['etiqueta'][:24]}
                    for o in opciones[:10]]
            r = service.send_interactive_list(
                sesion.session_id, destino,
                cuerpo or '👇 Elige una opción:',
                sections=[{'title': 'Opciones', 'rows': rows}],
                button_text='Ver opciones',
                header_text=(menu.header or None),
                footer_text=(menu.footer or None),
                conversacion_id=conv.id,
            )
        success = bool((r or {}).get('success'))
        err = (r or {}).get('error', '')
        persistido_text = cuerpo + '\n[Opciones: ' + ' · '.join(o['etiqueta'] for o in opciones[:5]) + ']'

    # Fallback texto numerado (Baileys o si fallo Meta).
    if not success:
        lineas = [cuerpo or 'Elige una opción:']
        for i, o in enumerate(opciones, start=1):
            lineas.append(f'{i}. {o["etiqueta"]}')
        texto_plano = '\n'.join(lineas)
        r2 = service.send_text_message(
            sesion.session_id, destino, texto_plano, conversacion_id=conv.id,
        )
        success = bool((r2 or {}).get('success'))
        err = (r2 or {}).get('error', err)
        persistido_text = texto_plano

    if not success:
        return JsonResponse({'error': True, 'message': err or 'No se pudo enviar el menú.'})

    # Persistir como mensaje saliente del agente (no IA).
    msg = MensajeWhatsApp.objects.create(
        conversacion=conv, remitente=sesion.numero, mensaje=persistido_text,
        tipo='texto', fecha=ahora, mensaje_id_externo='',
        leido=True, fecha_leido=ahora, es_automatico=False,
    )
    # Broadcast al websocket del chat.
    try:
        cl = get_channel_layer()
        if cl:
            async_to_sync(cl.group_send)(
                f'chat_{conv.id}',
                {'type': 'whatsapp_message', 'event': 'new_message',
                 'conversation_id': conv.id, 'sender': sesion.numero,
                 'timestamp': ahora.isoformat()},
            )
    except Exception:
        pass

    log(f"Menú rápido '{menu.nombre}' enviado a conv {conv.id}",
        request, "change", obj=conv.id)
    return JsonResponse({
        'error': False, 'message': f'Menú "{menu.nombre}" enviado.',
        'mensaje_id': msg.id,
    })


MAXIMO_USUARIOS_POR_ENVIO = 50
_ID_CANONICO = re.compile(r'[1-9][0-9]{0,9}')


def usuarios_asignables(usuario):
    """Personas que `usuario` puede sumar a sus sesiones o ver en el buscador: la administración de la plataforma en el
    perfil Administrador (`alcance_de_plataforma`), a cualquier cuenta activa; el resto, también la administración en el
    perfil Normal, solo a quienes ya comparten alguna sesión con él (`companeros_de_equipo`)."""
    activos = Usuario.objects.filter(status=True, is_active=True)
    if alcance_de_plataforma(usuario):
        return activos
    return activos.filter(pk__in=companeros_de_equipo(usuario))


def ids_canonicos(valor):
    """Ids de usuario de una lista JSON: enteros positivos o su texto sin signos, espacios ni ceros a la izquierda.
    Lo demás se ignora; sin repetidos y como mucho MAXIMO_USUARIOS_POR_ENVIO. Solo mira los primeros
    MAXIMO_USUARIOS_POR_ENVIO * 4 elementos y corta al llegar al tope: una lista enorme no cuesta más."""
    ids, vistos = [], set()
    if not isinstance(valor, list):
        return ids
    for crudo in valor[:MAXIMO_USUARIOS_POR_ENVIO * 4]:
        if isinstance(crudo, bool):
            continue
        if isinstance(crudo, int) and crudo > 0:
            numero = crudo
        elif isinstance(crudo, str) and _ID_CANONICO.fullmatch(crudo):
            numero = int(crudo)
        else:
            continue
        if numero not in vistos:
            vistos.add(numero)
            ids.append(numero)
            if len(ids) >= MAXIMO_USUARIOS_POR_ENVIO:
                break
    return ids


def _accion_guardar_usuarios(request):
    """Suma personas a una sesión propia. Un id ajeno al equipo (o que no existe) se ignora igual que uno mal
    escrito: la respuesta no dice si existe ni devuelve sus datos."""
    try:
        pk = int(request.POST['pk'])
        sesion = SesionWhatsApp.objects.get(pk=pk, usuario=request.user)
        try:
            ids_usuarios = ids_canonicos(json.loads(request.POST.get('usuarios', '[]')))
        except ValueError:
            ids_usuarios = []
        rol = request.POST.get('rol', 'asesor')
        if rol not in dict(ROLES_SESION):
            rol = 'asesor'
        administracion = es_administrador_plataforma(request.user)
        permitidos = {u.pk: u for u in usuarios_asignables(request.user).filter(pk__in=ids_usuarios)}
        usuarios_creados = []
        for uid in ids_usuarios:
            usuario = permitidos.get(uid)
            if usuario is None:
                continue
            ya_existe = PerfilSesionWhatsApp.objects.filter(sesion=sesion, usuario=usuario, status=True).exists()
            if not ya_existe:
                relacion = PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=usuario, rol=rol)
                usuarios_creados.append({
                    'id': usuario.id,
                    'id_relacion': relacion.id,
                    'rol': relacion.rol,
                    'rol_label': relacion.get_rol_display(),
                    'nombre': usuario.full_name(),
                    'documento': (usuario.documento or '') if administracion else '',
                    'email': usuario.email,
                    'telcelular': usuario.telcelular,
                    'foto': usuario.foto.url if usuario.foto else '',
                })
        log(f"Usuarios asignados a sesión {sesion.id}", request, "change", obj=sesion.id)
        return JsonResponse({'result': True, 'usuarios': usuarios_creados})
    except Exception as ex:
        return JsonResponse({'result': False, 'message': mensaje_de_error(request, ex)})


def _buscar_personas(request):
    """Buscador del modal de participantes: solo `usuarios_asignables`. El documento (y buscar por él) queda para la
    administración de la plataforma."""
    administracion = es_administrador_plataforma(request.user)
    q = (request.GET.get('q') or '').upper().strip()
    qs = usuarios_asignables(request.user).order_by('last_name')
    if q:
        partes = q.split(' ')
        if len(partes) == 1:
            por_documento = Q(documento__icontains=q) if administracion else Q()
            qs = qs.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | por_documento).distinct()[:15]
        elif len(partes) >= 2:
            qs = qs.filter(
                Q(last_name__icontains=partes[0]) | Q(first_name__icontains=partes[1])
            ).distinct()[:15]
    else:
        qs = qs[:15]
    results = [{
        'id': u.id,
        'text': u.full_name(),
        'documento': (u.documento or '') if administracion else '',
        'foto': u.foto.url if u.foto else '',
    } for u in qs]
    return JsonResponse({'results': results, 'total_count': len(results)})


def _accion_cambiar_rol_usuario(request):
    try:
        rol = request.POST.get('rol', '')
        if rol not in dict(ROLES_SESION):
            return JsonResponse({'error': True, 'message': 'Invalid role.'})
        filtro = PerfilSesionWhatsApp.objects.get(
            pk=int(request.POST['id']), status=True, sesion__usuario=request.user,
        )
        filtro.rol = rol
        filtro.save(request)
        log(f"Rol cambiado en sesión {filtro.sesion_id}", request, "change", obj=filtro.id)
        return JsonResponse({'error': False, 'rol': filtro.rol, 'rol_label': filtro.get_rol_display()})
    except PerfilSesionWhatsApp.DoesNotExist:
        return JsonResponse({'error': True, 'message': 'Relation not found.'})
    except Exception as ex:
        return JsonResponse({'error': True, 'message': mensaje_de_error(request, ex)})


def _accion_toggle_asignacion_masiva(request):
    """Marca/desmarca el permiso por sesión para repartir de golpe las
    conversaciones sin asesor (botón "Asignación automática" del inbox)."""
    try:
        filtro = PerfilSesionWhatsApp.objects.get(
            pk=int(request.POST['id']), status=True, sesion__usuario=request.user,
        )
        filtro.puede_asignar_masivo_asesores = request.POST.get('valor') == '1'
        filtro.save(request)
        estado = 'habilitado' if filtro.puede_asignar_masivo_asesores else 'deshabilitado'
        log(f"Permiso de asignación masiva {estado} en sesión {filtro.sesion_id}", request, "change", obj=filtro.id)
        return JsonResponse({'error': False, 'valor': filtro.puede_asignar_masivo_asesores})
    except PerfilSesionWhatsApp.DoesNotExist:
        return JsonResponse({'error': True, 'message': 'Relación no encontrada.'})
    except Exception as ex:
        return JsonResponse({'error': True, 'message': mensaje_de_error(request, ex)})


def _accion_eliminar_usuario(request):
    try:
        filtro = PerfilSesionWhatsApp.objects.get(pk=int(request.POST['id']))
        sesion_propia(request, filtro.sesion_id, obligatoria=True)
        filtro.status = False
        filtro.save(request)
        log(f"Usuario removido de sesión {filtro.sesion_id if filtro.sesion_id else '?'}", request, "del", obj=filtro.id)
        return JsonResponse({'error': False})
    except Exception as ex:
        return JsonResponse({'error': True, 'message': mensaje_de_error(request, ex)})


CUENTA_PUBLICITARIA_NO_VALIDA = ('No pudimos leer esa cuenta publicitaria con el token de esta cuenta: revisa el ID (act_…) y '
                                 'que el token tenga el permiso ads_read. No se guardó nada.')
CUENTA_PUBLICITARIA_SIN_RESPUESTA = 'No pudimos comprobar la cuenta con Meta; intenta de nuevo. No se guardó nada.'


def _accion_ads_guardar_config(request):
    """Guarda la cuenta publicitaria y el token de anuncios en ConfigMeta."""
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('sesion_id') or request.POST.get('id'),
                                           usuario=request.user).first()
    if not sesion or not sesion.es_meta:
        return JsonResponse({'error': True, 'message': 'Cuenta Meta no encontrada.'})
    cfg = getattr(sesion, 'config_meta', None)
    if not cfg:
        return JsonResponse({'error': True, 'message': 'La cuenta no tiene configuración Meta.'})
    nuevo_token = (request.POST.get('ads_access_token') or '').strip()
    if nuevo_token and not es_administrador_plataforma(request.user):
        return JsonResponse({'error': True, 'message': 'Pegar un token es solo para la administración de la plataforma. '
                                                       'Usa "Conectar cuenta publicitaria".'})
    anterior = (cfg.ad_account_id, cfg.ads_access_token)
    cfg.ad_account_id = (request.POST.get('ad_account_id') or '').strip()[:64]
    if nuevo_token:
        cfg.ads_access_token = nuevo_token
    if cfg.ad_account_id and (cfg.ad_account_id, cfg.ads_access_token) != anterior:
        # Una cuenta publicitaria se guarda solo si el token de esta cuenta la puede leer: así no se copia el act_ de
        # otro cliente (Resultados de pauta, .ai/docs/metricas_diarias.md § Pantallas).
        from .services_ads import MetaAdsService
        servicio = MetaAdsService(cfg)
        prueba = servicio.probar_conexion() if servicio.configurado else {'error': True, 'codigo': 0}
        if prueba.get('error'):
            sin_respuesta = prueba.get('codigo') is None
            return JsonResponse({'error': True, 'message': CUENTA_PUBLICITARIA_SIN_RESPUESTA if sin_respuesta
                                 else CUENTA_PUBLICITARIA_NO_VALIDA})
    cfg.save()
    log(f"Config de anuncios actualizada: sesion={sesion.id}", request, "change", obj=sesion.id)
    return JsonResponse({'error': False, 'message': 'Configuración de anuncios guardada.'})


def _accion_ads_probar(request):
    """Verifica la conexión a la Marketing API con la cuenta publicitaria."""
    from .services_ads import MetaAdsService
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('sesion_id') or request.POST.get('id'),
                                           usuario=request.user).first()
    if not sesion or not sesion.es_meta:
        return JsonResponse({'error': True, 'message': 'Cuenta Meta no encontrada.'})
    cfg = getattr(sesion, 'config_meta', None)
    if not cfg:
        return JsonResponse({'error': True, 'message': 'La cuenta no tiene configuración Meta.'})
    res = MetaAdsService(cfg).probar_conexion()
    if res.get('error'):
        return JsonResponse({'error': True, 'message': res.get('message') or 'No se pudo conectar.'})
    return JsonResponse({
        'error': False,
        'message': 'Conexión OK.',
        'name': res.get('name'),
        'currency': res.get('currency'),
        'amount_spent': res.get('amount_spent'),
        'business_name': res.get('business_name'),
    })


def _accion_ads_campanas(request):
    """Extrae las campañas de la cuenta publicitaria de Meta para conocerlas.

    Solo lectura sobre la Marketing API; además cachea los nombres en
    `AnuncioMetaCache` para que el reporte de leads por campaña
    (`/whatsapp/campanas/?action=reporte`) deje de mostrar IDs crudos.
    """
    from .services_ads import MetaAdsService
    from .models import AnuncioMetaCache

    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('sesion_id') or request.POST.get('id'),
                                           usuario=request.user).first()
    if not sesion or not sesion.es_meta:
        return JsonResponse({'error': True, 'message': 'Cuenta Meta no encontrada.'})
    cfg = getattr(sesion, 'config_meta', None)
    if not cfg:
        return JsonResponse({'error': True, 'message': 'La cuenta no tiene configuración Meta.'})

    servicio = MetaAdsService(cfg)
    if not servicio.configurado:
        return JsonResponse({
            'error': True,
            'message': 'Falta la cuenta publicitaria (act_XXXX) o el token de anuncios en esta cuenta.',
        })

    solo_activas = request.POST.get('solo_activas') in ('on', 'true', '1', 'True')
    res = servicio.listar_campanas()
    if res.get('error'):
        return JsonResponse({'error': True, 'message': res.get('message') or 'Meta rechazó la consulta.'})

    filas = res.get('rows') or []
    if solo_activas:
        filas = [f for f in filas if (f.get('effective_status') or f.get('status')) == 'ACTIVE']

    for f in filas:
        campaign_id = (f.get('id') or '').strip()
        nombre = (f.get('name') or '').strip()
        if not campaign_id or not nombre:
            continue
        cacheadas = AnuncioMetaCache.objects.filter(campaign_id=campaign_id)
        datos = {
            'campaign_name': nombre[:300],
            'effective_status': (f.get('effective_status') or f.get('status') or '')[:40],
            'ultima_sync': timezone.now(),
        }
        if cacheadas.exists():
            cacheadas.update(**datos)
        else:
            AnuncioMetaCache.objects.update_or_create(
                ad_id=f'campaign:{campaign_id}',
                defaults=dict(datos, campaign_id=campaign_id),
            )

    log(f"Campañas de Meta extraídas: sesion={sesion.id} ({len(filas)})", request, "change", obj=sesion.id)
    return JsonResponse({
        'error': False,
        'message': f'{len(filas)} campañas encontradas.',
        'campanas': [
            {
                'id': f.get('id'),
                'nombre': f.get('name'),
                'objetivo': f.get('objective'),
                'estado': f.get('effective_status') or f.get('status'),
                'inicio': f.get('start_time'),
                'fin': f.get('stop_time'),
            }
            for f in filas
        ],
    })


def _accion_antiban_estado(request):
    """Cuota del día y calentamiento de una sesión Baileys.

    Solo aplica al gateway no oficial: las sesiones Meta no pasan por el
    anti-ban y devuelven `aplica: False` para que la UI no muestre el panel.
    """
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    if not sesion.es_baileys:
        return JsonResponse({'error': False, 'aplica': False,
                             'message': 'Esta cuenta usa la API oficial de Meta: no pasa por el anti-baneo.'})

    res = WhatsAppService().get_antiban_estado(sesion.session_id)
    if not res.get('success'):
        return JsonResponse({'error': True, 'message': res.get('error') or 'No se pudo leer el estado.'})

    datos = res.get('antiban') or {}
    cuota = int(datos.get('cuotaDiaria') or 0)
    usados = int(datos.get('enviadosHoy') or 0)

    # Resumen ya redactado para la tarjeta del tablero (se pide por AJAX al
    # cargar, así el tablero no espera a Node).
    dias = int(datos.get('diasVinculada') or 0)
    frios = int(datos.get('contactosFriosHoy') or 0)
    tarjeta = {
        'calentamiento': (
            f'Calentamiento: día {min(dias + 1, 6)} de 6 · hoy hasta {cuota} mensajes'
            if datos.get('enCalentamiento') else ''
        ),
        'usados': f'Usados hoy: {usados} de {cuota}',
        'contactos': f'Contactos nuevos: {frios} de {int(datos.get("cuotaContactosFrios") or 0)}',
        'bloqueo': None,
        'nota': 'Estos límites son reglas de fastchat para reducir el riesgo, no límites publicados por WhatsApp.',
    }
    bloqueo = datos.get('bloqueo')
    if isinstance(bloqueo, dict) and bloqueo:
        reinicio = alertas_sesion.parsear_fecha_node(bloqueo.get('hasta') or datos.get('reinicioCuota'))
        tarjeta['bloqueo'] = {
            'motivo': bloqueo.get('mensaje') or 'Los envíos de este número están detenidos.',
            'accion': alertas_sesion.ACCION_RECOMENDADA.get(
                bloqueo.get('codigo'), alertas_sesion.ACCION_RECOMENDADA_DEFECTO),
            'reinicio': f'Se reanuda: {alertas_sesion.formatear_local(reinicio)}' if reinicio else '',
        }
    # El anti-ban recién registra la sesión cuando el socket abre por primera
    # vez: hasta entonces devuelve los valores de una sesión nueva (día 0, cuota
    # mínima) aunque el número lleve meses dado de alta. Sin avisarlo, el panel
    # diría "en calentamiento" de un número que en realidad ya está establecido.
    return JsonResponse({
        'error': False,
        'aplica': True,
        'antiban': datos,
        'tarjeta': tarjeta,
        'conectada': sesion.estado == 'conectado',
        'porcentaje': round((usados / cuota) * 100) if cuota else 0,
    })


def _accion_antiban_verificar_lote(request):
    """Verifica una lista de números contra WhatsApp antes de una campaña.

    Devuelve tres grupos: los que existen, los que no y los indeterminados.
    **Un indeterminado no es un número malo** — es que WhatsApp no respondió la
    consulta —, así que se reporta aparte para no descartar contactos buenos por
    un timeout.
    """
    sesion = SesionWhatsApp.objects.filter(id=request.POST.get('id'), usuario=request.user).first()
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    if not sesion.es_baileys:
        return JsonResponse({'error': True,
                             'message': 'La verificación de números solo está disponible en cuentas no oficiales.'})

    crudo = (request.POST.get('numeros') or '').strip()
    if not crudo:
        return JsonResponse({'error': True, 'message': 'Pega al menos un número para verificar.'})

    import re
    numeros, vistos = [], set()
    for parte in re.split(r'[\s,;]+', crudo):
        limpio = re.sub(r'\D', '', parte)
        if limpio and limpio not in vistos:
            vistos.add(limpio)
            numeros.append(limpio)

    if not numeros:
        return JsonResponse({'error': True, 'message': 'No se reconoció ningún número en el texto.'})

    TOPE = 200
    recortados = max(0, len(numeros) - TOPE)
    numeros = numeros[:TOPE]

    servicio = WhatsAppService()
    existen, no_existen, indeterminados = [], [], []
    for numero in numeros:
        res = servicio.verificar_numero(sesion.session_id, numero)
        if not res.get('success'):
            indeterminados.append(numero)
        elif res.get('existe') is True:
            existen.append(numero)
        elif res.get('existe') is False:
            no_existen.append(numero)
        else:
            indeterminados.append(numero)

    partes = [f'{len(existen)} con WhatsApp', f'{len(no_existen)} sin WhatsApp']
    if indeterminados:
        partes.append(f'{len(indeterminados)} sin confirmar')
    mensaje = ' · '.join(partes)
    if recortados:
        mensaje += f'. Se verificaron los primeros {TOPE}; quedaron {recortados} sin revisar.'

    return JsonResponse({
        'error': False,
        'message': mensaje,
        'existen': existen,
        'no_existen': no_existen,
        'indeterminados': indeterminados,
        'recortados': recortados,
    })


def _accion_verificar_permisos(request):
    """"Verificar ahora" de la tarjeta de una cuenta de Facebook o Instagram: pregunta a Meta los permisos del token
    (`permisos_cuenta.permisos_de_cuenta`) y devuelve el bloque "Funciones de la cuenta" ya pintado. Solo cuentas
    propias, como el tablero. Nunca devuelve el token ni el error crudo de Meta. "Abrir en Meta" solo sale para el
    administrador de la plataforma o el superusuario (`ver_meta`)."""
    from .permisos_cuenta import permisos_de_cuenta
    pk = str(request.POST.get('id') or '')
    if not pk.isdigit():
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    sesion = (SesionWhatsApp.objects.filter(id=int(pk), usuario=request.user, status=True,
                                            proveedor__in=('messenger', 'instagram'))
              .select_related('config_instagram', 'config_messenger').first())
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    permisos = permisos_de_cuenta(sesion, forzar=True)
    html = get_template('whatsapp/sesiones/_permisos_cuenta.html').render(
        {'sesion': sesion, 'permisos': permisos, 'ver_meta': es_administrador_plataforma(request.user)}, request)
    return JsonResponse({'error': False, 'html': html})


def _accion_verificar_cuenta(request):
    """"Verificar ahora" de la tarjeta de una cuenta de WhatsApp API, WhatsApp QR, TikTok, LinkedIn o YouTube: consulta
    de solo lectura a la red (`verificar_cuenta.verificacion_de_cuenta`) y devuelve el bloque "Funciones de la cuenta"
    ya pintado, con "Funciona: Sí / No / No se pudo comprobar". Solo cuentas propias, como el tablero; una cuenta en
    pausa no consulta. Nunca devuelve el token ni la respuesta cruda de la red."""
    from .verificar_cuenta import REDES, verificacion_de_cuenta
    pk = str(request.POST.get('id') or '')
    if not pk.isdigit():
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    sesion = (SesionWhatsApp.objects.filter(id=int(pk), usuario=request.user, status=True, proveedor__in=REDES)
              .select_related('config_meta', 'config_oauth', 'config_tiktok', 'config_baileys').first())
    if not sesion:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    verificacion = verificacion_de_cuenta(sesion, forzar=True)
    html = get_template('whatsapp/sesiones/_verificar_cuenta.html').render(
        {'sesion': sesion, 'verificacion': verificacion}, request)
    return JsonResponse({'error': False, 'html': html})


_ACCIONES = {
    'antiban_estado':              _accion_antiban_estado,
    'antiban_verificar_lote':      _accion_antiban_verificar_lote,
    'baileys_start':               _accion_baileys_start,
    'baileys_status':              _accion_baileys_status,
    'baileys_verificar':           _accion_baileys_verificar,
    'disconnect':                  _accion_disconnect,
    'delete':                      _accion_delete,
    'delete_bulk':                 _accion_delete_bulk,
    'delete_pausadas_huerfanas':   _accion_delete_pausadas_huerfanas,
    'meta_validar':                _accion_meta_validar,
    'meta_test_credenciales':      _accion_meta_test_credenciales,
    'meta_actualizar_credenciales': _accion_meta_actualizar_credenciales,
    'meta_plantilla_prueba':       _accion_meta_plantilla_prueba,
    'editar':                      _accion_editar,
    'editar_alertas':              _accion_editar_alertas,
    'toggle_activo':               _accion_toggle_activo,
    'ads_guardar_config':          _accion_ads_guardar_config,
    'ads_probar':                  _accion_ads_probar,
    'ads_campanas':                _accion_ads_campanas,
    'menu_rapido_listar':          _accion_menu_rapido_listar,
    'menu_rapido_guardar':         _accion_menu_rapido_guardar,
    'menu_rapido_eliminar':        _accion_menu_rapido_eliminar,
    'menu_rapido_enviar':          _accion_menu_rapido_enviar,
    'respuesta_rapida_listar':     _accion_respuesta_rapida_listar,
    'respuesta_rapida_guardar':    _accion_respuesta_rapida_guardar,
    'respuesta_rapida_eliminar':   _accion_respuesta_rapida_eliminar,
    'guardar_usuarios':            _accion_guardar_usuarios,
    'cambiar_rol_usuario':         _accion_cambiar_rol_usuario,
    'toggle_asignacion_masiva':    _accion_toggle_asignacion_masiva,
    'eliminar_usuario':            _accion_eliminar_usuario,
    'verificar_permisos':          _accion_verificar_permisos,
    'verificar_cuenta':            _accion_verificar_cuenta,
}


def _get_partial(request, accion):
    """Renderiza un modal secundario (editar / historial / resumen / plantilla)
    y devuelve JSON con el HTML. Lo consume JS via fetch para inyectar el
    contenido al contenedor #conex-detail-modal.
    """
    sesion = SesionWhatsApp.objects.filter(id=request.GET.get('pk'), usuario=request.user).first()
    if not sesion:
        return JsonResponse({'ok': False, 'message': 'Cuenta no encontrada.'})

    ctx = {'sesion': sesion, 'request': request}

    if accion == 'editar_modal':
        from crm.models import AgentesIA, PerfilNegocioIA
        from crm.permisos_departamento import departamentos_visibles
        perfil, _ = PerfilNegocioIA.objects.get_or_create(usuario=request.user)
        ctx['agentes_disponibles'] = AgentesIA.objects.filter(perfil=perfil, status=True).order_by('nombre')
        # Departamentos disponibles para modos 'tradicional' y 'hibrido':
        # solo los del usuario o ligados a sus sesiones (ver crm/permisos_departamento.py).
        ctx['departamentos_disponibles'] = departamentos_visibles(request.user).filter(
            status=True
        ).order_by('-es_default', 'nombre')
        ctx['sesion_departamento_ids'] = list(sesion.departamentos.values_list('id', flat=True))
        tpl = 'whatsapp/sesiones/_modal_editar.html'

    elif accion == 'datos_transporte_modal':
        # Read-only: datos técnicos de la conexión separados del editor.
        if sesion.es_meta:
            ctx['config_meta'] = getattr(sesion, 'config_meta', None)
        ctx['config_instagram'] = getattr(sesion, 'config_instagram', None)
        ctx['config_messenger'] = getattr(sesion, 'config_messenger', None)
        tpl = 'whatsapp/sesiones/_modal_datos_transporte.html'

    elif accion == 'historial_modal':
        from django.contrib.admin.models import LogEntry
        from django.contrib.contenttypes.models import ContentType
        ct = ContentType.objects.get_for_model(SesionWhatsApp)
        ctx['entries'] = LogEntry.objects.filter(
            content_type=ct, object_id=str(sesion.id),
        ).order_by('-action_time')[:80]
        tpl = 'whatsapp/sesiones/_modal_historial.html'

    elif accion == 'resumen_modal':
        cfg = getattr(sesion, 'config_meta', None)
        checks = []
        if sesion.es_meta:
            checks.append({'nombre': 'Credenciales Cloud API',
                           'ok': bool(cfg and cfg.waba_id and cfg.phone_number_id and cfg.access_token),
                           'detalle': f'WABA {cfg.waba_id} · {cfg.display_phone_number or cfg.phone_number_id}' if cfg and cfg.waba_id else 'Sin credenciales Meta.'})
            checks.append({'nombre': 'Webhook verificado',
                           'ok': bool(cfg and cfg.webhook_verificado_en),
                           'detalle': f'Verificado {cfg.webhook_verificado_en:%Y-%m-%d %H:%M}' if cfg and cfg.webhook_verificado_en else 'Meta aun no valido el verify_token.'})
            checks.append({'nombre': 'Quality rating',
                           'ok': bool(cfg and cfg.quality_rating in ('GREEN', 'YELLOW')),
                           'detalle': cfg.get_quality_rating_display() if cfg else 'Desconocida'})
            from .models import PlantillaWhatsApp
            n_pl = PlantillaWhatsApp.objects.filter(config_meta=cfg, estado_meta='APPROVED', status=True).count() if cfg else 0
            checks.append({'nombre': 'Plantillas aprobadas',
                           'ok': n_pl > 0,
                           'detalle': f'{n_pl} aprobada(s).' if n_pl else 'Sin plantillas aprobadas.'})
        else:
            checks.append({'nombre': 'Socket Baileys',
                           'ok': sesion.estado == 'conectado',
                           'detalle': f'Estado actual: {sesion.get_estado_display()}.'})
        checks.append({'nombre': 'Agente IA',
                       'ok': bool(sesion.agente_ia),
                       'detalle': f'Agente: {sesion.agente_ia.nombre}' if sesion.agente_ia else 'Sin agente — no responde automatico.'})
        checks.append({'nombre': 'Horarios',
                       'ok': sesion.horarios.filter(status=True, activo=True).exists(),
                       'detalle': f'{sesion.horarios.filter(status=True, activo=True).count()} franja(s) activa(s).'})
        checks.append({'nombre': 'Campañas',
                       'ok': sesion.campanas.filter(status=True).exists(),
                       'detalle': f'{sesion.campanas.filter(status=True).count()} creada(s).'})
        total_ok = sum(1 for c in checks if c['ok'])
        ctx['checks'] = checks
        ctx['total_ok'] = total_ok
        ctx['total'] = len(checks)
        ctx['pct'] = int(100 * total_ok / len(checks)) if checks else 0
        tpl = 'whatsapp/sesiones/_modal_resumen.html'

    elif accion == 'plantilla_modal':
        from .models import PlantillaWhatsApp
        cfg = getattr(sesion, 'config_meta', None)
        ctx['plantillas'] = PlantillaWhatsApp.objects.filter(
            config_meta=cfg, estado_meta='APPROVED', status=True,
        ).order_by('nombre') if cfg else []
        tpl = 'whatsapp/sesiones/_modal_plantilla_prueba.html'

    elif accion == 'respuestas_rapidas_modal':
        from .models import RespuestaRapidaSesion
        ctx['respuestas'] = RespuestaRapidaSesion.objects.filter(
            sesion=sesion, status=True,
        ).order_by('titulo')
        tpl = 'whatsapp/sesiones/_modal_respuestas_rapidas.html'

    elif accion == 'menus_rapidos_modal':
        from .models import MenuRapidoSesion
        ctx['menus'] = MenuRapidoSesion.objects.filter(
            sesion=sesion, status=True,
        ).order_by('nombre')
        tpl = 'whatsapp/sesiones/_modal_menus_rapidos.html'

    elif accion == 'ads_config_modal':
        cfg = getattr(sesion, 'config_meta', None)
        ctx['config_meta'] = cfg
        ctx['ad_account_id'] = getattr(cfg, 'ad_account_id', '') if cfg else ''
        ctx['tiene_token_ads'] = bool(getattr(cfg, 'ads_access_token', '')) if cfg else False
        ctx['puede_token'] = es_administrador_plataforma(request.user)
        tpl = 'whatsapp/sesiones/_modal_ads_config.html'

    elif accion == 'alertas_modal':
        tpl = 'whatsapp/sesiones/_modal_alertas.html'

    else:
        return JsonResponse({'ok': False, 'message': 'Partial desconocido.'})

    html = get_template(tpl).render(ctx, request)
    return JsonResponse({'ok': True, 'html': html})


# ============================================================================
# View top-level
# ============================================================================

PROVEEDORES_WHATSAPP = ('baileys', 'meta')
PROVEEDORES_TABLERO = PROVEEDORES_WHATSAPP + ('messenger', 'instagram', 'tiktok', 'youtube', 'linkedin')
REDES_TABLERO = (
    ('whatsapp', 'WhatsApp', 'fab fa-whatsapp', PROVEEDORES_WHATSAPP),
    ('facebook', 'Facebook', 'fab fa-facebook', ('messenger',)),
    ('instagram', 'Instagram', 'fab fa-instagram', ('instagram',)),
    ('tiktok', 'TikTok', 'fab fa-tiktok', ('tiktok',)),
    ('youtube', 'YouTube', 'fab fa-youtube', ('youtube',)),
    ('linkedin', 'LinkedIn', 'fab fa-linkedin', ('linkedin',)),
)


def redes_del_tablero(proveedores):
    """Pestañas por red del tablero: solo las redes con cuentas, en el orden de `REDES_TABLERO`, con su total."""
    cuentas = list(proveedores)
    redes = []
    for clave, nombre, icono, propios in REDES_TABLERO:
        total = sum(1 for proveedor in cuentas if proveedor in propios)
        if total:
            redes.append({'clave': clave, 'nombre': nombre, 'icono': icono, 'proveedores': ','.join(propios),
                          'total': total})
    return redes


def canales_activos(confi):
    """Interruptores de canal de Configuración del sitio (también los usa la bienvenida)."""
    return {
        'whatsapp_qr':  bool(getattr(confi, 'canal_whatsapp_qr_activo', True)),
        'whatsapp_api': bool(getattr(confi, 'canal_whatsapp_api_activo', True)),
        'instagram':    bool(getattr(confi, 'canal_instagram_activo', False)),
        'messenger':    bool(getattr(confi, 'canal_messenger_activo', False)),
        'tiktok':       bool(getattr(confi, 'canal_tiktok_activo', False)),
        'linkedin':     bool(getattr(confi, 'canal_linkedin_activo', True)),
        'youtube':      bool(getattr(confi, 'canal_youtube_activo', True)),
    }


def _redes_para_conectar(request, data):
    """Tarjetas del paso "Conectar una red" (`seguridad/redes.py`, la lista única de redes).

    Una tarjeta solo es botón si su red está encendida en la plataforma (`canales_activos`) y el
    usuario puede abrir la pantalla donde se conecta: la regla de `secure_module` sobre
    `modulos_permitidos_id`, que el menú por redes no recorta. Esta pantalla ya la abrió y el
    superusuario abre todas. LinkedIn y YouTube dependen además de que su ruta de OAuth exista y de
    las credenciales de la plataforma (`conexiones.listas_para_conectar`); si faltan, el superusuario
    ve "Falta configurar". Los demás solo ven las redes que el administrador habilitó y configuró
    (`redes.habilitadas_por_el_administrador`, propuestas/modelo_perfiles.md). Solo al pintar el tablero completo.
    """
    if request.user.is_superuser:
        permitidas = {red['url'] for red in REDES_DE_LA_PLATAFORMA if red['url']}
    else:
        permitidas = urls_permitidas(data.get('modulos_permitidos_id')) | {URL_CONECTAR_REDES}
    oauth = listas_para_conectar([red for red in REDES_DE_LA_PLATAFORMA if red['oauth']])
    tarjetas = opciones_conectar(data.get('canales_activos'), permitidas, oauth, administrador=request.user.is_superuser)
    if request.user.is_superuser:
        return tarjetas
    return habilitadas_por_el_administrador(tarjetas, redes_configuradas(oauth))


@con_idioma
@login_required
@secure_module
def sesionesView(request):
    if request.method == 'POST':
        fn = _ACCIONES.get(request.POST.get('action', ''))
        if not fn:
            return JsonResponse({'error': True, 'message': 'Accion desconocida.'})
        try:
            return fn(request)
        except Exception as ex:
            logger.exception("Error en accion sesiones %s: %s", request.POST.get('action'), ex)
            return JsonResponse({'error': True, 'message': mensaje_de_error(request, ex)})

    # GET partials (modales que se cargan bajo demanda)
    accion_get = request.GET.get('action') or ''
    if accion_get.endswith('_modal'):
        return _get_partial(request, accion_get)

    if accion_get == 'usuarios':
        try:
            pk = int(request.GET.get('id') or 0)
            sesion = SesionWhatsApp.objects.filter(id=pk, usuario=request.user).first()
            if not sesion:
                return JsonResponse({'result': False, 'message': 'Cuenta no encontrada.'})
            html = get_template('whatsapp/sesiones/_modal_usuarios.html').render(
                {'sesion': sesion, 'filtro': sesion, 'roles': ROLES_SESION, 'request': request},
                request,
            )
            return JsonResponse({'result': True, 'data': html})
        except Exception as ex:
            return JsonResponse({'result': False, 'message': mensaje_de_error(request, ex)})

    if accion_get == 'post-conexion':
        try:
            from django.conf import settings
            from .common_meta import get_meta_app_credentials
            from .models import PlantillaWhatsApp
            pk = int(request.GET.get('id') or 0)
            sesion = SesionWhatsApp.objects.filter(id=pk, usuario=request.user).first()
            if not sesion:
                return JsonResponse({'result': False, 'message': 'Cuenta no encontrada.'})
            if not sesion.es_meta:
                return JsonResponse({'result': False, 'message': 'Solo aplica a cuentas Meta.'})
            cfg = getattr(sesion, 'config_meta', None)
            if not cfg:
                return JsonResponse({'result': False, 'message': 'La cuenta no tiene ConfigMeta cargada.'})
            app_id, _ = get_meta_app_credentials()
            bid = cfg.business_account_id or ''
            if not bid:
                try:
                    from seguridad.models import Configuracion, CredencialMetaApp
                    confi = Configuracion.get_instancia()
                    if confi and confi.pk:
                        cred = CredencialMetaApp.objects.filter(configuracion=confi).first()
                        if cred and cred.business_id:
                            bid = cred.business_id
                except Exception:
                    pass
            # Status real del número en Meta: para no mostrar el "Paso crítico —
            # Registrar" cuando el número ya está CONNECTED (envía/recibe OK).
            numero_conectado = False
            try:
                from .meta_diagnostico_view import _consultar_phone_number
                _pi = _consultar_phone_number(cfg)
                if _pi.get('ok'):
                    numero_conectado = (_pi.get('data') or {}).get('status') == 'CONNECTED'
            except Exception:
                pass
            ctx = {
                'sesion': sesion,
                'cfg': cfg,
                'app_id': app_id,
                'bid': bid,
                'numero_conectado': numero_conectado,
                'webhook_url': getattr(settings, 'URL_GENERAL', '') + '/whatsapp/meta_webhook/',
                'n_plantillas_aprobadas': PlantillaWhatsApp.objects.filter(
                    config_meta=cfg, estado_meta='APPROVED', status=True,
                ).count(),
                'request': request,
            }
            html = get_template('whatsapp/sesiones/_modal_post_conexion.html').render(ctx, request)
            return JsonResponse({'result': True, 'data': html})
        except Exception as ex:
            logger.exception("Error en post-conexion: %s", ex)
            return JsonResponse({'result': False, 'message': mensaje_de_error(request, ex)})

    if accion_get == 'buscarpersonas':
        return _buscar_personas(request)

    # GET: tablero
    data = {
        'titulo':      'Redes conectadas',
        'descripcion': 'Gestiona todas tus integraciones de mensajeria en un solo tablero.',
        'ruta':        request.path,
    }
    addData(request, data)

    if request.GET.get('action') == 'carga_asesores':
        sesion_ca = SesionWhatsApp.objects.filter(
            id=request.GET.get('id'), status=True,
        ).first()
        if not sesion_ca or not (
            sesion_ca.usuario_id == request.user.id
            or sesion_ca.es_participante(request.user)
            or ve_todo(request.user)
        ):
            log('Sesión no encontrada o sin acceso al ver carga de asesores.', request)
            return redirect('/whatsapp/sesiones/')
        from .funciones_carga_asesores import reporte_carga_asesores

        filas, resumen = reporte_carga_asesores(sesion_ca)
        data['titulo'] = f'Carga de asesores · {sesion_ca.nombre or sesion_ca.numero}'
        data['descripcion'] = 'Conversaciones abiertas y actividad reciente de cada asesor de la cuenta.'
        data['filas'] = filas
        data['resumen'] = resumen
        data['sesion_ca'] = sesion_ca
        data['sesion_token'] = encrypt_sesion_id(sesion_ca.id)
        data['titulo_scope'] = (
            f'Carga de asesores de "{sesion_ca.nombre or sesion_ca.numero}" — '
            f'conversaciones abiertas y actividad de las últimas {resumen["horas"]} horas.'
        )
        return render(request, 'whatsapp/sesiones/carga_asesores.html', data)

    if request.GET.get('action') == 'carga_asesores_detalle':
        sesion_det = SesionWhatsApp.objects.filter(
            id=request.GET.get('id'), status=True,
        ).first()
        if not sesion_det or not (
            sesion_det.usuario_id == request.user.id
            or sesion_det.es_participante(request.user)
            or ve_todo(request.user)
        ):
            return JsonResponse({'error': True, 'message': 'Cuenta no encontrada o sin acceso.'})
        estado_det = request.GET.get('estado', '')
        if estado_det not in ('abiertas', 'caducadas', 'pendientes', 'finalizadas'):
            return JsonResponse({'error': True, 'message': 'Estado no válido.'})
        from .funciones_carga_asesores import detalle_carga_asesor

        filas_det = detalle_carga_asesor(sesion_det, request.GET.get('asesor'), estado_det)
        return JsonResponse({'error': False, 'estado': estado_det, 'filas': filas_det})

    if request.GET.get('action') == 'logs_notificaciones':
        sesion_logs = SesionWhatsApp.objects.filter(
            id=request.GET.get('id'), status=True,
        ).first()
        if not sesion_logs or not (
            sesion_logs.usuario_id == request.user.id
            or sesion_logs.es_participante(request.user)
            or ve_todo(request.user)
        ):
            return JsonResponse({'error': True, 'message': 'Cuenta no encontrada o sin acceso.'})
        from crm.models import LogNotificacionAsignacion
        from django.template.loader import get_template as _get_template
        logs = (
            LogNotificacionAsignacion.objects
            .filter(conversacion__contacto__sesion=sesion_logs, status=True)
            .select_related('agente', 'conversacion')[:100]
        )
        html = _get_template('whatsapp/conversaciones/_modal_logs_notif.html').render({
            'logs': logs,
            'titulo_scope': f'Avisos de asignación de la sesión "{sesion_logs.nombre or sesion_logs.numero}" (últimos 100)',
            'mostrar_conversacion': True,
        })
        return JsonResponse({'result': True, 'data': html})

    criterio = (request.GET.get('criterio') or '').strip()
    filtros = Q(status=True, usuario=request.user, proveedor__in=PROVEEDORES_TABLERO)
    if criterio:
        filtros &= (Q(nombre__icontains=criterio) | Q(numero__icontains=criterio))

    # Mismo criterio que el inbox /whatsapp/conversaciones/ (manager `sin_expirar`):
    # activa = estado_conversacion=0 + no finalizada + dentro de la ventana
    # (fecha_hora_expira >= ahora). Sin el filtro de expiración la campanita
    # contaba de más (conversaciones vencidas que el inbox ya no muestra).
    from django.utils import timezone as _tz
    _ahora_conv = _tz.now()
    sesiones = (
        SesionWhatsApp.objects.filter(filtros)
        .select_related('config_meta', 'config_instagram', 'config_messenger', 'config_tiktok', 'config_oauth',
                        'config_baileys', 'agente_ia', 'departamento_default')
        .prefetch_related('departamentos', 'perfilsesionwhatsapp_set__usuario')
        .annotate(
            conv_abiertas=Count(
                'contacto__conversaciones',
                filter=Q(
                    contacto__conversaciones__estado_conversacion=0,
                    contacto__conversaciones__conversacion_finalizada=False,
                    contacto__conversaciones__fecha_hora_expira__gte=_ahora_conv,
                    contacto__conversaciones__status=True,
                    contacto__status=True,
                ),
                distinct=True,
            )
        )
        .order_by('-fecha_registro')
    )
    data['sesiones'] = sesiones
    data['total']    = sesiones.count()
    data['redes_tablero'] = redes_del_tablero(
        SesionWhatsApp.objects.filter(filtros).values_list('proveedor', flat=True)
    )
    if any(red['clave'] == 'youtube' for red in data['redes_tablero']):
        from youtube.cuota import uso
        data['cuota_youtube'] = uso()
    # ?red=<clave>: la pestaña de esa red ya elegida (las pantallas /whatsapp/sesiones/<red>/ redirigen aquí con su red).
    data['red_filtro'] = next((red['clave'] for red in data['redes_tablero'] if red['clave'] == request.GET.get('red')), '')

    stats = sesiones.aggregate(
        conectadas=Count('id', filter=Q(estado='conectado')),
        pendientes=Count('id', filter=Q(estado='pendiente')),
        desconectadas=Count('id', filter=Q(estado='desconectado')),
        errores=Count('id', filter=Q(estado='error')),
        pausadas=Count('id', filter=Q(activo=False), distinct=True),
    )
    stats['pausadas_huerfanas'] = (
        SesionWhatsApp.objects.filter(
            status=True, usuario=request.user, activo=False,
            proveedor__in=['baileys', 'meta'],
        )
        .annotate(_nc=Count('contacto'))
        .filter(_nc=0)
        .count()
    )
    data['stats'] = stats
    data['criterio'] = criterio

    # Flag para mostrar/esconder el boton "Continuar" del panel WhatsApp.
    # Tres modos posibles:
    #   - 'oauth'   → Tech Provider activo + config_id cargado → popup Embedded Signup
    #   - 'manual'  → sin Tech Provider → form de carga manual de WABA + Phone + token
    #   - 'sin_credenciales' → falta app_id/app_secret → mostrar alert para ir al form
    from .common_meta import get_meta_app_credentials
    from seguridad.models import Configuracion as _Conf, CredencialMetaApp as _Cred
    _app_id, _app_secret = get_meta_app_credentials()
    _confi = _Conf.get_instancia()
    _cred = _Cred.objects.filter(configuracion=_confi).first() if _confi and _confi.pk else None
    _es_tp = bool(_cred and _cred.es_tech_provider)
    if not (_app_id and _app_secret):
        data['meta_modo'] = 'sin_credenciales'
    elif _es_tp:
        data['meta_modo'] = 'oauth'
    else:
        data['meta_modo'] = 'manual'
    data['meta_oauth_listo'] = (data['meta_modo'] == 'oauth')
    data['meta_manual_listo'] = (data['meta_modo'] == 'manual')
    # Deep-links a Meta Business: si tenemos business_id cargado, lo
    # inyectamos como query param para que Meta abra directo el contexto
    # correcto (sin pasar por el selector de Business).
    data['meta_business_id'] = (_cred.business_id if _cred else '') or ''

    # Canales activos: controlan visibilidad del sidebar + paneles del modal
    # "Agregar conexion". Se administran en /seguridad/configuracion/.
    from seguridad.models import Configuracion
    confi = Configuracion.get_instancia()
    data['canales_activos'] = canales_activos(confi)
    data['consentimiento_qr_texto'] = CONSENTIMIENTO_QR_TEXTO
    data['ver_meta'] = es_administrador_plataforma(request.user)
    from instagram.login_instagram import disponible_para as instagram_login_disponible
    data['instagram_login'] = instagram_login_disponible(request.user)
    from instagram.funciones_unificado import disponible_para as instagram_unificado_disponible
    data['instagram_unificado'] = instagram_unificado_disponible(request.user)

    # Partial card refresh (AJAX poll desde el tablero)
    if request.GET.get('partial') == 'card':
        sesion_id = request.GET.get('id')
        sesion = sesiones.filter(id=sesion_id).first()
        if not sesion:
            return JsonResponse({'error': True})
        html = get_template('whatsapp/sesiones/_card.html').render(
            {'sesion': sesion, 'ver_meta': es_administrador_plataforma(request.user)}, request)
        return JsonResponse({'error': False, 'estado': sesion.estado, 'html': html})

    data['redes_conectar'] = _redes_para_conectar(request, data)
    data['flujos_conectar'] = flujos_permitidos(data['redes_conectar'])
    # Desde la bienvenida: ?conectar=<flujo> abre ese panel (si puede) y ?volver= deja a mano el regreso.
    data['abrir_conectar'] = flujo_pedido(request.GET.get('conectar'), data['flujos_conectar'])
    data['volver_bienvenida'] = recordar_volver(request)
    return render(request, 'whatsapp/sesiones/tablero.html', data)
