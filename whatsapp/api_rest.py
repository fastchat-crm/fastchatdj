"""API REST para integraciones externas.

Todos los endpoints esperan header `X-API-Key: <NODE_SECRET_KEY>` (reusamos la
misma llave que usa Node para hablar con Django — si un cliente la tiene, es
de confianza). Rate-limited básico por cache.

Endpoints:
    GET  /api/v1/contactos/                    → lista paginada + filtros
    GET  /api/v1/contactos/<id>/               → detalle
    POST /api/v1/contactos/                    → crear
    GET  /api/v1/conversaciones/               → lista paginada + filtros
    GET  /api/v1/conversaciones/<id>/mensajes/ → historial
    POST /api/v1/conversaciones/<id>/asignar/  → asignar agente
    POST /api/v1/conversaciones/<id>/etapa/    → mover en pipeline
    POST /api/v1/mensajes/enviar/              → enviar mensaje texto/media
    POST /api/v1/conversaciones/<id>/enviar/   → enviar a conversación activa (texto+archivo);
                                                 auth con ?token= de la conversación, no X-API-Key
    POST /api/v1/etiquetas/aplicar/            → bulk tag a contactos
    POST /api/v1/capi/evento/                  → disparar evento CAPI manual
    GET  /api/v1/campanas/<id>/stats/          → estadísticas campaña
"""
from __future__ import annotations

import hmac
import json
import logging
import time
from datetime import datetime

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.utils.crypto import salted_hmac
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .models import (
    Campana,
    Contacto,
    ConversacionEnPipeline,
    ConversacionWhatsApp,
    EnvioCampana,
    EtiquetaContacto,
    MensajeWhatsApp,
    SesionWhatsApp,
)
from .services import get_whatsapp_service

logger = logging.getLogger(__name__)
SAL_TOKEN_CONVERSACION = 'whatsapp.api_rest.conversacion_enviar'
MAX_KB_ARCHIVO_WEBHOOK = 20000
EXTENSIONES_ARCHIVO_WEBHOOK = (
    'jpg', 'jpeg', 'png', 'webp', 'mp4', '3gp', 'mp3', 'ogg', 'opus', 'm4a', 'aac', 'amr',
    'pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'txt', 'csv',
)


# ---------------------------------------------------------------------------
# Auth + rate limiting
# ---------------------------------------------------------------------------

def _autorizar(request):
    key = request.headers.get('X-API-Key') or request.META.get('HTTP_X_API_KEY')
    esperada = getattr(settings, 'NODE_SECRET_KEY', None)
    # Tiempo constante (docs/SEGURIDAD.md §2.18); sin clave configurada, siempre 401.
    if not key or not esperada or not hmac.compare_digest(str(key).encode('utf-8'), str(esperada).encode('utf-8')):
        return JsonResponse({'error': 'unauthorized'}, status=401)
    # Rate limit simple: 120 req/min por key
    bucket = f'api_rl_{key[:16]}_{int(time.time() // 60)}'
    count = cache.get(bucket) or 0
    if count >= 120:
        return JsonResponse({'error': 'rate_limited'}, status=429)
    cache.set(bucket, count + 1, timeout=65)
    return None


def api_endpoint(func):
    """Decorator que aplica auth + captura excepciones."""
    def wrapper(request, *args, **kwargs):
        err = _autorizar(request)
        if err:
            return err
        try:
            return func(request, *args, **kwargs)
        except (Contacto.DoesNotExist, ConversacionWhatsApp.DoesNotExist,
                EtiquetaContacto.DoesNotExist, Campana.DoesNotExist,
                SesionWhatsApp.DoesNotExist):
            return JsonResponse({'error': 'not_found'}, status=404)
        except Exception as e:
            logger.exception('API REST: error en %s', func.__name__)
            return JsonResponse({'error': f'error_interno ({type(e).__name__})'}, status=500)
    wrapper.__name__ = func.__name__
    return csrf_exempt(wrapper)


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------


def _ser_contacto(c: Contacto) -> dict:
    return {
        'id':               c.id,
        'nombre':           c.contacto_nombre,
        'numero':           c.numero_telefono or c.contacto_numero,
        'telefono_contacto': c.telefono_contacto or '',
        'canal':            c.canal,
        'external_id':      c.external_id,
        'sesion_id':        c.sesion_id,
        'estado':           c.estado,
        'ultimo_mensaje':   c.ultimo_mensaje,
        'fecha_ultimo':     c.fecha_ultimo_mensaje.isoformat() if c.fecha_ultimo_mensaje else None,
        'etiquetas':        list(c.etiquetas.values('id', 'nombre', 'color')),
    }


def _ser_conversacion(conv: ConversacionWhatsApp) -> dict:
    return {
        'id':                conv.id,
        'contacto_id':       conv.contacto_id,
        'contacto_nombre':   conv.contacto_nombre,
        'clasificacion':     conv.clasificacion,
        'clasificacion_display': conv.get_clasificacion_display(),
        'finalizada':        conv.conversacion_finalizada,
        'asignado_a':        conv.asignado_a_id,
        'sentimiento':       conv.sentimiento,
        'origen_canal':      conv.origen_canal,
        'ctwa_clid':         conv.ctwa_clid,
        'ad_id':             conv.ad_id,
        'campaign_id':       conv.campaign_id,
        'fecha_registro':    conv.fecha_registro.isoformat() if conv.fecha_registro else None,
    }


def _ser_mensaje(m: MensajeWhatsApp) -> dict:
    return {
        'id':        m.id,
        'remitente': m.remitente,
        'mensaje':   m.mensaje,
        'tipo':      m.tipo,
        'archivo':   m.archivo.url if m.archivo else m.archivo_url,
        'fecha':     m.fecha.isoformat() if m.fecha else None,
        'ia_generado': m.ia_generado,
        'es_automatico': m.es_automatico,
        'agente_id': m.agente_id,
    }


# ---------------------------------------------------------------------------
# Contactos
# ---------------------------------------------------------------------------

@api_endpoint
@require_http_methods(['GET', 'POST'])
def contactos(request):
    if request.method == 'GET':
        qs = Contacto.objects.filter(status=True)
        if request.GET.get('sesion'):
            qs = qs.filter(sesion_id=request.GET['sesion'])
        if request.GET.get('canal'):
            qs = qs.filter(canal=request.GET['canal'])
        if request.GET.get('q'):
            qs = qs.filter(contacto_nombre__icontains=request.GET['q'])
        if request.GET.get('etiqueta'):
            qs = qs.filter(etiquetas__id=request.GET['etiqueta'])
        page = int(request.GET.get('page', 1))
        size = min(int(request.GET.get('size', 50)), 200)
        total = qs.count()
        qs = qs.order_by('-fecha_ultimo_mensaje', '-id')[(page - 1) * size:page * size]
        return JsonResponse({
            'total': total, 'page': page, 'size': size,
            'items': [_ser_contacto(c) for c in qs],
        })

    body = json.loads(request.body or '{}')
    sesion = SesionWhatsApp.objects.get(pk=int(body['sesion_id']))
    numero = ''.join(c for c in body['numero'] if c.isdigit())
    c, created = Contacto.objects.get_or_create(
        sesion=sesion, contacto_numero=numero,
        defaults={
            'contacto_nombre': body.get('nombre', ''),
            'from_number': f'{numero}@s.whatsapp.net',
            'numero_telefono': numero,
            'canal': body.get('canal', 'whatsapp'),
        }
    )
    if not created and body.get('nombre'):
        c.contacto_nombre = body['nombre']
        c.save(update_fields=['contacto_nombre'])
    return JsonResponse({'created': created, 'contacto': _ser_contacto(c)})


@api_endpoint
@require_GET
def contacto_detalle(request, pk):
    c = Contacto.objects.get(pk=pk, status=True)
    return JsonResponse({'contacto': _ser_contacto(c)})


# ---------------------------------------------------------------------------
# Conversaciones
# ---------------------------------------------------------------------------

@api_endpoint
@require_GET
def conversaciones(request):
    qs = ConversacionWhatsApp.objects.filter(status=True).select_related('contacto')
    if request.GET.get('sesion'):
        qs = qs.filter(contacto__sesion_id=request.GET['sesion'])
    if request.GET.get('estado') == 'abierta':
        qs = qs.filter(conversacion_finalizada=False)
    elif request.GET.get('estado') == 'cerrada':
        qs = qs.filter(conversacion_finalizada=True)
    if request.GET.get('clasificacion') is not None:
        qs = qs.filter(clasificacion=int(request.GET['clasificacion']))
    if request.GET.get('canal'):
        qs = qs.filter(origen_canal=request.GET['canal'])
    if request.GET.get('ctwa'):
        qs = qs.exclude(ctwa_clid__isnull=True).exclude(ctwa_clid='')
    page = int(request.GET.get('page', 1))
    size = min(int(request.GET.get('size', 50)), 200)
    total = qs.count()
    qs = qs.order_by('-order')[(page - 1) * size:page * size]
    return JsonResponse({
        'total': total, 'page': page, 'size': size,
        'items': [_ser_conversacion(x) for x in qs],
    })


@api_endpoint
@require_GET
def conversacion_mensajes(request, pk):
    conv = ConversacionWhatsApp.objects.get(pk=pk, status=True)
    limit = min(int(request.GET.get('limit', 50)), 200)
    msgs = conv.mensajes.order_by('-fecha')[:limit]
    return JsonResponse({
        'conversacion': _ser_conversacion(conv),
        'mensajes': [_ser_mensaje(m) for m in reversed(list(msgs))],
    })


@api_endpoint
@require_POST
def conversacion_asignar(request, pk):
    body = json.loads(request.body or '{}')
    conv = ConversacionWhatsApp.objects.get(pk=pk)
    if body.get('auto'):
        from .services_round_robin import asignar_automaticamente
        agente = asignar_automaticamente(conv)
        return JsonResponse({'asignado_a': agente})
    agente_id = int(body['usuario_id'])
    conv.asignado_a_id = agente_id
    from django.utils import timezone
    conv.fecha_asignacion = timezone.now()
    conv.save(update_fields=['asignado_a', 'fecha_asignacion'])
    return JsonResponse({'asignado_a': agente_id})


@api_endpoint
@require_POST
def conversacion_etapa(request, pk):
    body = json.loads(request.body or '{}')
    etapa_id = int(body['etapa_id'])
    conv = ConversacionWhatsApp.objects.get(pk=pk)
    card, _ = ConversacionEnPipeline.objects.get_or_create(
        conversacion=conv, etapa_id=etapa_id,
        defaults={
            'valor_estimado': body.get('valor_estimado', 0),
            'moneda': body.get('moneda', 'USD'),
        }
    )
    return JsonResponse({'card_id': card.id, 'etapa_id': etapa_id})


# ---------------------------------------------------------------------------
# Envío de mensajes
# ---------------------------------------------------------------------------

def token_conversacion(conversacion_id) -> str:
    """Token del webhook de una conversación: HMAC-SHA256 de su id con SECRET_KEY y una sal
    propia (64 caracteres hex). Solo lo entrega la vista del chat a quien puede ver la
    conversación (`view_conversaciones`, action=webhook_conversacion). docs/SEGURIDAD.md §2.18.
    """
    return salted_hmac(SAL_TOKEN_CONVERSACION, str(int(conversacion_id)), algorithm='sha256').hexdigest()


def ruta_webhook_conversacion(conversacion_id) -> str:
    return '/whatsapp/api/v1/conversaciones/{}/enviar/?token={}'.format(
        int(conversacion_id), token_conversacion(conversacion_id))


def ruta_webhook_para(usuario, conversacion_id):
    """Ruta con token solo para el dueño o un supervisor de la sesión (o el superusuario).

    None si la conversación no existe o si el usuario no tiene esa vista completa (los asesores
    no la tienen): el chat responde lo mismo en los dos casos. docs/SEGURIDAD.md §2.18.
    """
    from .permisos_sesion import es_vista_completa
    try:
        conv = (ConversacionWhatsApp.objects.select_related('contacto__sesion')
                .filter(pk=int(conversacion_id)).first())
    except (TypeError, ValueError):
        return None
    if conv is None or not es_vista_completa(usuario, conv.contacto.sesion):
        return None
    return ruta_webhook_conversacion(conv.pk)


def _token_conversacion_valido(conversacion_id, token) -> bool:
    """Comparación en tiempo constante; cualquier error cuenta como token inválido (falla cerrada)."""
    try:
        esperado = token_conversacion(conversacion_id)
        return bool(token) and hmac.compare_digest(str(token).encode('utf-8'), esperado.encode('utf-8'))
    except Exception:
        return False


@csrf_exempt
@require_POST
def conversacion_enviar(request, pk):
    """Envía un mensaje a una conversación activa.

    Pensado para procesos en segundo plano: cuando el job termine, hace
    `POST /api/v1/conversaciones/<id>/enviar/` con `texto` y/o `archivo`
    y la plataforma lo despacha por Baileys o Meta según `sesion.proveedor`.

    Body (multipart/form-data o JSON):
        texto    : str   (opcional si hay archivo)
        archivo  : file  (opcional, multipart)
        caption  : str   (opcional, va con el archivo)

    Auth: token de la conversación (`token_conversacion`) en la cabecera `X-Webhook-Token` o en
    `?token=`, no `X-API-Key`. Sin token o
    con uno inválido responde 401 genérico antes de buscar la conversación, así que no sirve
    para averiguar qué ids existen. El archivo admite hasta 20 MB y las extensiones de
    `EXTENSIONES_ARCHIVO_WEBHOOK`. Validaciones:
    - La conversación debe existir.
    - No debe estar finalizada (`conversacion_finalizada=False`).
    - La sesión asociada debe estar activa (`sesion.activo=True`).
    La ventana de envío real (24h desde el último mensaje entrante) la
    valida el adapter de Meta más abajo en el stack.
    """
    from django.utils import timezone
    from asgiref.sync import async_to_sync
    from channels.layers import get_channel_layer

    token = request.headers.get('X-Webhook-Token') or request.GET.get('token')
    if not _token_conversacion_valido(pk, token):
        return JsonResponse({
            'success': False, 'error': 'unauthorized',
            'message': 'Falta el token del webhook o no es válido.',
        }, status=401)

    try:
        conv = ConversacionWhatsApp.objects.select_related('contacto', 'contacto__sesion').get(pk=pk)
    except ConversacionWhatsApp.DoesNotExist:
        return JsonResponse({
            'success': False, 'error': 'not_found',
            'message': 'La conversación no existe.',
        }, status=404)
    if conv.conversacion_finalizada:
        return JsonResponse({
            'success': False, 'error': 'conversation_closed',
            'message': 'No se puede enviar: la conversación ya está finalizada.',
        }, status=409)

    sesion = conv.contacto.sesion
    if not sesion or not getattr(sesion, 'activo', True):
        return JsonResponse({
            'success': False, 'error': 'session_paused',
            'message': 'No se puede enviar: la sesión de WhatsApp está desactivada.',
        }, status=423)

    texto = (request.POST.get('texto') or '').strip()
    caption = (request.POST.get('caption') or '').strip()
    archivo = request.FILES.get('archivo')

    # Si vino como JSON (sin multipart), parsear body
    if not texto and not archivo and request.body:
        try:
            body = json.loads(request.body or '{}')
            texto = (body.get('texto') or '').strip()
            caption = (body.get('caption') or '').strip()
        except Exception:
            pass

    if not texto and not archivo:
        return JsonResponse({
            'success': False, 'error': 'texto_o_archivo_requerido',
            'message': 'Debes enviar al menos un campo: texto o archivo.',
        }, status=400)

    if archivo:
        try:
            FileExtensionValidator(EXTENSIONES_ARCHIVO_WEBHOOK)(archivo)
            if (archivo.size or 0) > MAX_KB_ARCHIVO_WEBHOOK * 1024:
                raise ValidationError('archivo_grande')
        except ValidationError:
            return JsonResponse({
                'success': False, 'error': 'archivo_invalido',
                'message': 'Archivo no permitido: máximo 20 MB y extensiones {}.'.format(
                    ', '.join(EXTENSIONES_ARCHIVO_WEBHOOK)),
            }, status=400)

    service = get_whatsapp_service(sesion)
    destino = conv.contacto.from_number
    if sesion.es_baileys and '@' not in destino:
        destino = service.format_phone_number(destino)

    resultados = []
    ahora = timezone.now()

    if texto:
        r = service.send_text_message(sesion.session_id, destino, texto, conversacion_id=conv.id)
        if not r.get('success'):
            return JsonResponse({
                'success': False, 'error': 'send_failed',
                'message': r.get('error') or 'El proveedor (Baileys/Meta) rechazó el envío.',
            }, status=502)
        msg = MensajeWhatsApp.objects.create(
            conversacion=conv, remitente=sesion.numero, mensaje=texto,
            tipo='texto', fecha=ahora, mensaje_id_externo=r.get('message_id') or '',
            leido=True, fecha_leido=ahora, es_automatico=True,
        )
        resultados.append({'tipo': 'texto', 'mensaje_id': msg.id, 'externo': r.get('message_id')})

    if archivo:
        contenido = archivo.read()
        nombre_archivo = archivo.name
        mime = (archivo.content_type or '').lower()
        if mime.startswith('image/'):
            tipo_msg, media_type = 'imagen', 'image'
        elif mime.startswith('video/'):
            tipo_msg, media_type = 'video', 'video'
        elif mime.startswith('audio/'):
            tipo_msg, media_type = 'audio', 'audio'
        else:
            tipo_msg, media_type = 'documento', 'document'
        r = service.send_media_message(
            sesion.session_id, destino,
            file_content=contenido, filename=nombre_archivo,
            caption=caption or None, media_type=media_type,
            conversacion_id=conv.id,
        )
        if not r.get('success'):
            return JsonResponse({
                'success': False, 'error': 'send_failed',
                'message': r.get('error') or 'El proveedor (Baileys/Meta) rechazó el envío del archivo.',
            }, status=502)
        msg = MensajeWhatsApp(
            conversacion=conv, remitente=sesion.numero,
            mensaje=caption or '', tipo=tipo_msg, fecha=ahora,
            mensaje_id_externo=r.get('message_id') or '',
            leido=True, fecha_leido=ahora, es_automatico=True,
        )
        from django.core.files.base import ContentFile
        msg.archivo.save(nombre_archivo, ContentFile(contenido), save=False)
        msg.save()
        resultados.append({'tipo': tipo_msg, 'mensaje_id': msg.id, 'externo': r.get('message_id')})

    # Broadcast websocket para que el chat UI refresque al instante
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

    return JsonResponse({'success': True, 'conversacion_id': conv.id, 'enviados': resultados})


@api_endpoint
@require_POST
def enviar_mensaje(request):
    body = json.loads(request.body or '{}')
    sesion = SesionWhatsApp.objects.get(pk=int(body['sesion_id']))
    destino = body['destino']
    texto = body.get('texto', '')
    service = get_whatsapp_service(sesion)
    if sesion.es_baileys and '@' not in destino:
        destino = service.format_phone_number(destino)
    res = service.send_text_message(
        sesion.session_id, destino, texto, simularEscritura=False,
    )
    return JsonResponse(res)


# ---------------------------------------------------------------------------
# Etiquetas: aplicar bulk
# ---------------------------------------------------------------------------

@api_endpoint
@require_POST
def etiquetas_aplicar(request):
    body = json.loads(request.body or '{}')
    contacto_ids = body.get('contacto_ids') or []
    etiqueta_ids = body.get('etiqueta_ids') or []
    remover = body.get('remover', False)
    afectados = 0
    for cid in contacto_ids:
        try:
            c = Contacto.objects.get(pk=cid)
            if remover:
                c.etiquetas.remove(*etiqueta_ids)
            else:
                c.etiquetas.add(*etiqueta_ids)
            afectados += 1
        except Contacto.DoesNotExist:
            pass
    return JsonResponse({'afectados': afectados})


# ---------------------------------------------------------------------------
# CAPI manual
# ---------------------------------------------------------------------------

@api_endpoint
@require_POST
def capi_evento(request):
    body = json.loads(request.body or '{}')
    conv = ConversacionWhatsApp.objects.get(pk=int(body['conversacion_id']))
    from .services_capi import enviar_evento
    res = enviar_evento(
        conv,
        event_name=body.get('event_name', 'Lead'),
        value=float(body.get('value', 0) or 0),
        currency=body.get('currency', 'USD'),
        custom_data_extra=body.get('custom_data_extra'),
    )
    return JsonResponse(res)


# ---------------------------------------------------------------------------
# Stats campaña
# ---------------------------------------------------------------------------

@api_endpoint
@require_GET
def campana_stats(request, pk):
    camp = Campana.objects.get(pk=pk)
    from django.db.models import Count
    por_estado = dict(
        EnvioCampana.objects.filter(campana=camp)
            .values_list('estado')
            .annotate(n=Count('id'))
    )
    return JsonResponse({
        'id': camp.id,
        'nombre': camp.nombre,
        'estado': camp.estado,
        'total_objetivo': camp.total_objetivo,
        'total_enviados': camp.total_enviados,
        'total_fallidos': camp.total_fallidos,
        'total_respondidos': camp.total_respondidos,
        'progreso_pct': camp.progreso_pct,
        'tasa_respuesta_pct': camp.tasa_respuesta_pct,
        'por_estado': por_estado,
    })
