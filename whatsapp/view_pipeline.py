"""Vista Kanban del pipeline de ventas multicanal.

Las cards son conversaciones de cualquier canal (WhatsApp, Instagram,
Messenger, TikTok — `Contacto.canal`); cada card muestra su canal y el
deep-link "Ir" abre la conversación en la bandeja única (`/conversaciones/?conv=<token>`, que la lleva a su red y
estado).
Expuesta en `/crm/pipeline/` (ubicación oficial) y `/whatsapp/pipeline/` (alias legado).
"""
import json
import logging
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum, Count
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from core.funciones import addData, secure_module, log
from core.validadores import es_color_hex
from .permisos_sesion import (
    pipelines_visibles, cards_pipeline_visibles, conversaciones_del_equipo,
    puede_ver_conversacion,
)
from .models import (
    PipelineVenta, EtapaPipeline, ConversacionEnPipeline,
    HistorialEtapaPipeline, ConversacionWhatsApp, ComentarioCardPipeline,
)
from core.errores_usuario import mensaje_de_error
from . import notas_actividades as na

logger = logging.getLogger(__name__)

CANAL_PIPELINE = {
    'whatsapp': {'label': 'WhatsApp', 'icono': 'fab fa-whatsapp', 'inbox': '/conversaciones/whatsapp/abiertas/'},
    'instagram': {'label': 'Instagram', 'icono': 'fab fa-instagram', 'inbox': '/conversaciones/instagram/abiertas/'},
    'messenger': {'label': 'Messenger', 'icono': 'fab fa-facebook-messenger', 'inbox': '/conversaciones/facebook/abiertas/'},
    'tiktok': {'label': 'TikTok', 'icono': 'fab fa-tiktok', 'inbox': '/conversaciones/tiktok/abiertas/'},
    'otro': {'label': 'Otro', 'icono': 'fa fa-comment', 'inbox': '/conversaciones/'},
}


def _canal_de_conversacion(conv):
    canal = (conv.contacto.canal or 'whatsapp') if conv.contacto_id else 'whatsapp'
    return canal if canal in CANAL_PIPELINE else 'otro'


def _url_ir_conversacion(conv, token):
    return f'/conversaciones/?conv={token}'


def _generar_pipeline_con_ia(request):
    """Wrapper HTTP: la logica IA vive en `agents_ai/ai_actions/pipeline_wa.py`."""
    from agents_ai.ai_actions import IAActionError
    from agents_ai.ai_actions import pipeline_wa
    from agents_ai.providers.capacidades import solo_chat, token_sistema_chat
    from crm.models import ApiKeyIA, PerfilNegocioIA
    from seguridad.models import Configuracion

    apikey_id = (request.POST.get('apikey_id') or '').strip()
    apikey_obj = None

    if apikey_id:
        perfil = PerfilNegocioIA.objects.filter(usuario=request.user).first()
        if perfil:
            apikey_obj = solo_chat(ApiKeyIA.objects.filter(
                pk=apikey_id, perfil=perfil, estado=True, status=True,
            )).first()
    else:
        config = Configuracion.get_instancia()
        token_sistema = token_sistema_chat(config)
        if token_sistema and token_sistema.estado and token_sistema.status:
            apikey_obj = token_sistema
        else:
            perfil = PerfilNegocioIA.objects.filter(usuario=request.user).first()
            if perfil:
                apikey_obj = solo_chat(ApiKeyIA.objects.filter(
                    perfil=perfil, estado=True, status=True,
                )).order_by('-id').first()

    if not apikey_obj or not (apikey_obj.descripcion or '').strip():
        return JsonResponse({'error': True, 'message': 'No hay API Key IA disponible. Configura el "API Key IA del sistema" en Configuracion o agrega una en CRM → Entrenamiento.'})

    contexto_key = f'[ApiKey #{apikey_obj.id} "{apikey_obj.alias or "sin alias"}" · {apikey_obj.get_proveedor_display()} · modelo={apikey_obj.modelo or "(default)"}]'
    try:
        resultado = pipeline_wa.generar(
            descripcion=request.POST.get('descripcion'),
            n_etapas=request.POST.get('n_etapas') or 5,
            apikey_obj=apikey_obj,
            request=request,
        )
    except IAActionError as ex:
        return JsonResponse({'error': True, 'message': f'{ex} — {contexto_key}' if request.user.is_superuser else str(ex)})
    except Exception as ex:
        return JsonResponse({'error': True, 'message': mensaje_de_error(request, ex, 'No pudimos generar el pipeline con IA. Inténtalo de nuevo o crea las etapas a mano.', tecnico=True)})

    log(
        f"Pipeline '{resultado['nombre']}' generado por IA con {resultado['etapas_creadas']} etapas (api_key={apikey_obj.id})",
        request, "add", obj=resultado['pipeline_id'],
    )
    return JsonResponse({
        'error': False,
        'pipeline_id': resultado['pipeline_id'],
        'message': resultado['message'],
        'etapas_creadas': resultado['etapas_creadas'],
    })


@login_required
@secure_module
def pipelineView(request):
    data = {
        'titulo': 'Pipeline de Ventas',
        'descripcion': 'Tablero Kanban de oportunidades multicanal',
        'ruta': request.path,
    }
    addData(request, data)

    if request.method == 'POST':
        action = request.POST.get('action')
        pipes_ok = pipelines_visibles(request.user)
        etapas_ok = EtapaPipeline.objects.filter(pipeline__in=pipes_ok)
        cards_ok = cards_pipeline_visibles(request.user)
        try:
            with transaction.atomic():
                if action == 'add_pipeline':
                    nombre = (request.POST.get('nombre') or '').strip()
                    if not nombre:
                        return JsonResponse({'error': True, 'message': 'Nombre obligatorio.'})
                    pipe = PipelineVenta.objects.create(
                        nombre=nombre, usuario_creacion=request.user,
                        descripcion=request.POST.get('descripcion', ''),
                    )
                    return JsonResponse({'error': False, 'pipeline_id': pipe.id, 'reload': True})

                if action == 'add_etapa':
                    pipe_id = int(request.POST['pipeline_id'])
                    color = (request.POST.get('color') or '#6c757d').strip()
                    if not es_color_hex(color):
                        return JsonResponse({'error': True, 'message': 'El color debe tener el formato #RRGGBB.'})
                    pipe = pipes_ok.get(pk=pipe_id)
                    orden_max = pipe.etapas.aggregate(m=Sum('orden')).get('m') or 0
                    et = EtapaPipeline.objects.create(
                        pipeline=pipe,
                        nombre=(request.POST.get('nombre') or 'Nueva etapa').strip(),
                        orden=int(request.POST.get('orden', orden_max + 1)),
                        color=color,
                        probabilidad_cierre=int(request.POST.get('probabilidad_cierre', 0) or 0),
                        es_ganado=request.POST.get('es_ganado') == 'true',
                        es_perdido=request.POST.get('es_perdido') == 'true',
                        usuario_creacion=request.user,
                    )
                    return JsonResponse({'error': False, 'etapa_id': et.id})

                if action == 'mover_card':
                    card_id = int(request.POST['card_id'])
                    nueva_etapa_id = int(request.POST['etapa_id'])
                    card = cards_ok.select_related('etapa').get(pk=card_id)
                    if not etapas_ok.filter(pk=nueva_etapa_id).exists():
                        return JsonResponse({'error': True, 'message': 'Etapa no encontrada.'})
                    etapa_anterior = card.etapa
                    card.etapa_id = nueva_etapa_id
                    card.fecha_cambio_etapa = timezone.now()
                    card.save(update_fields=['etapa', 'fecha_cambio_etapa'])
                    HistorialEtapaPipeline.objects.create(
                        card=card, etapa_anterior=etapa_anterior,
                        etapa_nueva_id=nueva_etapa_id, usuario=request.user,
                    )
                    nueva = EtapaPipeline.objects.get(pk=nueva_etapa_id)
                    # Si la nueva etapa es de tipo "ganado" → reportar Purchase a CAPI
                    if nueva.es_ganado:
                        try:
                            from .services_capi import reportar_purchase
                            reportar_purchase(
                                card.conversacion,
                                value=float(card.valor_estimado or 0),
                                currency=card.moneda or 'USD',
                            )
                        except Exception:
                            pass

                        from automatizacion.motor import disparar
                        from automatizacion.models import EVENTO_OPORTUNIDAD_GANADA
                        disparar(EVENTO_OPORTUNIDAD_GANADA, {
                            'card_id': card.id,
                            'conversacion_id': card.conversacion_id,
                            'contacto_id': getattr(card.conversacion, 'contacto_id', None),
                            'etapa': nueva.nombre,
                            'etapa_anterior': getattr(etapa_anterior, 'nombre', ''),
                            'pipeline': nueva.pipeline.nombre,
                            'valor': float(card.valor_estimado or 0),
                            'moneda': card.moneda or 'USD',
                        })
                    return JsonResponse({'error': False})

                if action == 'agregar_card':
                    conv_id = int(request.POST['conversacion_id'])
                    etapa_id = int(request.POST['etapa_id'])
                    nota = (request.POST.get('nota') or '').strip()[:1000]
                    conv = conversaciones_del_equipo(request.user).get(pk=conv_id)
                    if not etapas_ok.filter(pk=etapa_id).exists():
                        return JsonResponse({'error': True, 'message': 'Etapa no encontrada.'})
                    card, creado = ConversacionEnPipeline.objects.get_or_create(
                        conversacion=conv, etapa_id=etapa_id,
                        defaults={
                            'valor_estimado': Decimal(request.POST.get('valor_estimado', '0') or '0'),
                            'moneda': request.POST.get('moneda', 'USD'),
                            'nota': nota,
                            'usuario_creacion': request.user,
                        }
                    )
                    if not creado and nota:
                        card.nota = nota
                        card.save(update_fields=['nota'])
                    return JsonResponse({'error': False, 'card_id': card.id, 'nuevo': creado})

                if action == 'ver_card':
                    card_id = int(request.POST.get('card_id') or 0)
                    card = (
                        cards_ok
                        .select_related('conversacion__contacto__sesion', 'etapa', 'usuario_creacion')
                        .filter(pk=card_id).first()
                    )
                    if not card or not puede_ver_conversacion(request.user, card.conversacion):
                        return JsonResponse({'error': True, 'message': 'Card no encontrada.'})
                    conv = card.conversacion
                    contacto = conv.contacto
                    mensajes_qs = (
                        conv.mensajes.filter(status=True)
                        .select_related('agente')
                        .order_by('-fecha')[:50]
                    )
                    mensajes = []
                    contacto_numero = contacto.contacto_numero
                    contacto_nombre = contacto.contacto_nombre or contacto_numero or 'Client'
                    # Dirección igual que el inbox (mensajes_partial.html): saliente
                    # si el remitente es el número de la sesión, o si lo generó IA /
                    # sistema / un agente. El resto es entrante del cliente. Comparar
                    # contra el contacto falla porque Meta guarda el remitente
                    # entrante con sufijo (@s.whatsapp.net) y no matchea.
                    sesion_numero = (conv.sesion.numero or '') if conv.sesion_id else ''
                    for m in reversed(list(mensajes_qs)):
                        es_saliente = (
                            (sesion_numero and m.remitente == sesion_numero)
                            or m.ia_generado or m.es_automatico or bool(m.agente_id)
                        )
                        tipo_msg = ('ia' if m.ia_generado else 'out') if es_saliente else 'in'
                        if tipo_msg == 'in':
                            remitente_label = contacto_nombre
                        elif tipo_msg == 'ia':
                            remitente_label = 'AI Assistant'
                        else:
                            if m.agente_id:
                                remitente_label = (m.agente.get_full_name() or m.agente.username or 'Agent')
                            else:
                                remitente_label = 'Agent'
                        contenido = m.mensaje or ''
                        if m.tipo and m.tipo != 'texto':
                            contenido = f'[{m.tipo}] {contenido}' if contenido else f'[{m.tipo}]'
                        mensajes.append({
                            'tipo': tipo_msg,
                            'remitente_label': remitente_label,
                            'contenido': contenido[:500],
                            'fecha': m.fecha.strftime('%d/%m/%Y %H:%M') if m.fecha else '',
                        })
                    from core.funciones import encrypt_sesion_id
                    from django.template.loader import get_template
                    from .view_conversaciones import _clientes_de_conversacion
                    _clientes = _clientes_de_conversacion(conv, request.user)
                    clientes_html = get_template(
                        'whatsapp/conversaciones/_modal_ficha_cliente.html'
                    ).render({'clientes': _clientes, 'conv': conv}, request)
                    finalizada = bool(conv.conversacion_finalizada)
                    conv_token = encrypt_sesion_id(conv.id)
                    url_ir = _url_ir_conversacion(conv, conv_token)
                    canal_info = CANAL_PIPELINE[_canal_de_conversacion(conv)]
                    comentarios_qs = (
                        ComentarioCardPipeline.objects
                        .filter(card=card, status=True)
                        .select_related('etapa', 'usuario_creacion')
                        .order_by('-fecha_registro')[:200]
                    )
                    comentarios = []
                    for co in comentarios_qs:
                        comentarios.append({
                            'id': co.id,
                            'texto': co.texto,
                            'fecha': co.fecha_registro.strftime('%d/%m/%Y %H:%M') if co.fecha_registro else '',
                            'usuario': ((co.usuario_creacion.get_full_name() if co.usuario_creacion else '') or (co.usuario_creacion.username if co.usuario_creacion else '—')),
                            'etapa': co.etapa.nombre if co.etapa else '(etapa eliminada)',
                            'etapa_color': co.etapa.color if co.etapa else '#9b9a97',
                        })
                    return JsonResponse({
                        'error': False,
                        'card': {
                            'id': card.id,
                            'nota': card.nota or '',
                            'valor_estimado': str(card.valor_estimado),
                            'moneda': card.moneda,
                            'fecha_cierre_esperado': card.fecha_cierre_esperado.strftime('%Y-%m-%d') if card.fecha_cierre_esperado else '',
                            'fecha_creacion': card.fecha_registro.strftime('%d/%m/%Y %H:%M') if card.fecha_registro else '',
                            'fecha_cambio_etapa': card.fecha_cambio_etapa.strftime('%d/%m/%Y %H:%M') if card.fecha_cambio_etapa else '',
                            'etapa': card.etapa.nombre,
                            'etapa_color': card.etapa.color,
                            'usuario': (card.usuario_creacion.get_full_name() if card.usuario_creacion else '—') or (card.usuario_creacion.username if card.usuario_creacion else '—'),
                        },
                        'comentarios': comentarios,
                        'clientes_html': clientes_html,
                        'clientes_count': len(_clientes),
                        'conversacion': {
                            'id': conv.id,
                            'nombre': contacto.contacto_nombre or contacto_numero,
                            'numero': contacto_numero,
                            'canal': _canal_de_conversacion(conv),
                            'canal_label': canal_info['label'],
                            'canal_icono': canal_info['icono'],
                            'estado': 'Finalizada' if finalizada else 'Activa',
                            'finalizada': finalizada,
                            'url_ir': url_ir,
                            'resumen': conv.resumen_conversacion or '',
                            'fecha_inicio': conv.fecha_registro.strftime('%d/%m/%Y %H:%M') if conv.fecha_registro else '',
                            'fecha_fin': conv.fecha_fin_conversacion.strftime('%d/%m/%Y %H:%M') if conv.fecha_fin_conversacion else '',
                            'sesion': (conv.contacto.sesion.nombre if conv.contacto and conv.contacto.sesion_id else ''),
                        },
                        'mensajes': mensajes,
                    })

                if action == 'editar_card':
                    card_id = int(request.POST.get('card_id') or request.POST.get('pk') or 0)
                    card = cards_ok.get(pk=card_id)
                    if 'valor_estimado' in request.POST:
                        card.valor_estimado = Decimal(request.POST['valor_estimado'] or '0')
                    if 'moneda' in request.POST:
                        card.moneda = request.POST['moneda']
                    if 'fecha_cierre_esperado' in request.POST:
                        card.fecha_cierre_esperado = request.POST['fecha_cierre_esperado'] or None
                    if 'nota' in request.POST:
                        card.nota = (request.POST['nota'] or '').strip()[:1000]
                    card.save(request=request)
                    log(f"Card {card_id} actualizada", request, "change", obj=card_id)
                    return JsonResponse([{'error': False, 'reload': True}], safe=False)

                if action == 'add_comentario':
                    card_id = int(request.POST.get('card_id') or request.POST.get('pk') or 0)
                    texto = (request.POST.get('texto') or '').strip()[:2000]
                    if not texto:
                        return JsonResponse([{'error': True, 'message': 'El comentario no puede estar vacio.'}], safe=False)
                    card = cards_ok.select_related('etapa').filter(pk=card_id).first()
                    if not card:
                        return JsonResponse([{'error': True, 'message': 'Card no encontrada.'}], safe=False)
                    com = ComentarioCardPipeline.objects.create(
                        card=card, etapa=card.etapa, texto=texto,
                        usuario_creacion=request.user,
                    )
                    log(f"Comentario #{com.id} agregado a card {card_id}", request, "add", obj=com.id)
                    return JsonResponse([{
                        'error': False,
                        'function_js': f'pipeAfterComentarioGuardado({card_id})',
                    }], safe=False)

                if action == 'eliminar_comentario':
                    com_id = int(request.POST.get('comentario_id') or 0)
                    com = ComentarioCardPipeline.objects.filter(pk=com_id, card__in=cards_ok).first()
                    if not com:
                        return JsonResponse({'error': True, 'message': 'Comentario no encontrado.'})
                    com.status = False
                    com.save(update_fields=['status'])
                    return JsonResponse({'error': False})

                if action == 'eliminar_card':
                    cards_ok.filter(
                        pk=int(request.POST['card_id'])
                    ).delete()
                    return JsonResponse({'error': False})

                if action == 'generar_pipeline_ia':
                    return _generar_pipeline_con_ia(request)

                if action == 'delete_pipeline':
                    # Compat con eliminarajax global: usa `id` en vez de `pipeline_id`
                    pid = int(request.POST.get('id') or request.POST.get('pipeline_id') or 0)
                    pipe = pipes_ok.filter(pk=pid).first()
                    if not pipe:
                        return JsonResponse({'error': True, 'message': 'Pipeline no encontrado.'})
                    n_cards = ConversacionEnPipeline.objects.filter(etapa__pipeline=pipe, status=True).count()
                    pipe.status = False
                    pipe.save(update_fields=['status'])
                    log(f"Pipeline '{pipe.nombre}' (id={pid}) eliminado (soft). Cards activas: {n_cards}",
                        request, "del", obj=pid)
                    return JsonResponse({
                        'error': False,
                        'message': f'Pipeline "{pipe.nombre}" eliminado.' + (f' Tenia {n_cards} tarjeta(s) activa(s).' if n_cards else ''),
                        'reload': True,
                    })

                if action == 'editar_pipeline':
                    pid = int(request.POST['pipeline_id'])
                    pipe = pipes_ok.filter(pk=pid).first()
                    if not pipe:
                        return JsonResponse({'error': True, 'message': 'Pipeline no encontrado.'})
                    nombre = (request.POST.get('nombre') or '').strip()
                    descripcion = (request.POST.get('descripcion') or '').strip()
                    if not nombre:
                        return JsonResponse({'error': True, 'message': 'El nombre es obligatorio.'})
                    pipe.nombre = nombre[:100]
                    pipe.descripcion = descripcion[:500]
                    pipe.save(update_fields=['nombre', 'descripcion'])
                    log(f"Pipeline {pid} renombrado a '{nombre}'", request, "change", obj=pid)
                    return JsonResponse({'error': False, 'message': 'Pipeline actualizado.', 'nombre': pipe.nombre})

                if action == 'editar_etapa':
                    eid = int(request.POST['etapa_id'])
                    et = etapas_ok.filter(pk=eid).first()
                    if not et:
                        return JsonResponse({'error': True, 'message': 'Etapa no encontrada.'})
                    nombre = (request.POST.get('nombre') or '').strip()
                    if not nombre:
                        return JsonResponse({'error': True, 'message': 'Nombre obligatorio.'})
                    color = (request.POST.get('color') or et.color or '#6c757d').strip()
                    if not es_color_hex(color):
                        return JsonResponse({'error': True, 'message': 'El color debe tener el formato #RRGGBB.'})
                    et.nombre = nombre[:80]
                    et.color = color
                    try:
                        et.probabilidad_cierre = max(0, min(int(request.POST.get('probabilidad_cierre') or 0), 100))
                    except (TypeError, ValueError):
                        pass
                    et.es_ganado = request.POST.get('es_ganado') == 'true'
                    et.es_perdido = request.POST.get('es_perdido') == 'true'
                    if 'orden' in request.POST:
                        try:
                            et.orden = int(request.POST['orden'])
                        except (TypeError, ValueError):
                            pass
                    et.save()
                    log(f"Etapa {eid} ({nombre}) actualizada", request, "change", obj=eid)
                    return JsonResponse({'error': False, 'message': 'Etapa actualizada.'})

                if action == 'delete_etapa':
                    eid = int(request.POST.get('id') or request.POST.get('etapa_id') or 0)
                    et = etapas_ok.filter(pk=eid).first()
                    if not et:
                        return JsonResponse({'error': True, 'message': 'Etapa no encontrada.'})
                    n_cards = ConversacionEnPipeline.objects.filter(etapa=et, status=True).count()
                    if n_cards > 0:
                        return JsonResponse({
                            'error': True,
                            'message': f'No se puede eliminar: la etapa tiene {n_cards} tarjeta(s) activa(s). Movelas a otra etapa primero.',
                        })
                    et.status = False
                    et.save(update_fields=['status'])
                    log(f"Etapa '{et.nombre}' (id={eid}) eliminada", request, "del", obj=eid)
                    return JsonResponse({'error': False, 'message': 'Etapa eliminada.', 'reload': True})

        except Exception as ex:
            return JsonResponse({'error': True, 'message': mensaje_de_error(request, ex)})

    if request.method == 'GET' and request.GET.get('action'):
        from django.template.loader import get_template
        action = request.GET.get('action')
        try:
            if action == 'editar_card_form':
                pk = int(request.GET.get('id') or 0)
                card = cards_pipeline_visibles(request.user).select_related('etapa').get(pk=pk)
                ctx = {'card': card, 'monedas': ['USD', 'MXN', 'ARS', 'EUR', 'COP', 'PEN'], 'ruta': request.path}
                template = get_template('whatsapp/pipeline/_form_editar_card.html')
                return JsonResponse({'result': True, 'data': template.render(ctx)})
            if action == 'comentario_card_form':
                pk = int(request.GET.get('id') or 0)
                card = cards_pipeline_visibles(request.user).select_related('etapa').get(pk=pk)
                ctx = {'card': card, 'ruta': request.path}
                template = get_template('whatsapp/pipeline/_form_comentario_card.html')
                return JsonResponse({'result': True, 'data': template.render(ctx)})
        except Exception as ex:
            return JsonResponse({'result': False, 'message': mensaje_de_error(request, ex)})

    pipeline_id = request.GET.get('pipeline')
    pipelines = pipelines_visibles(request.user).filter(status=True).order_by('-es_default', 'nombre')
    pipeline_actual = None
    if pipeline_id:
        pipeline_actual = pipelines.filter(pk=pipeline_id).first()
    if not pipeline_actual:
        pipeline_actual = pipelines.first()

    from agents_ai.providers.capacidades import solo_chat, token_sistema_chat
    from crm.models import ApiKeyIA, PerfilNegocioIA
    from seguridad.models import Configuracion
    perfil_ia = PerfilNegocioIA.objects.filter(usuario=request.user).first()
    if perfil_ia:
        data['apikeys_ia'] = solo_chat(ApiKeyIA.objects.filter(
            perfil=perfil_ia, estado=True, status=True,
        )).exclude(descripcion='').order_by('-id')
    else:
        data['apikeys_ia'] = ApiKeyIA.objects.none()
    _config_sistema = Configuracion.get_instancia()
    _token_sistema = token_sistema_chat(_config_sistema)
    data['token_ia_sistema'] = _token_sistema if (_token_sistema and _token_sistema.estado and _token_sistema.status) else None

    data['pipelines'] = pipelines
    data['pipeline_actual'] = pipeline_actual

    if pipeline_actual:
        from core.funciones import encrypt_sesion_id
        ahora = timezone.now()
        etapas = list(pipeline_actual.etapas.filter(status=True).order_by('orden'))
        cards_por_etapa = []
        for et in etapas:
            cards_qs = list(
                na.semaforo_de_cards(cards_pipeline_visibles(request.user))
                .filter(etapa=et, status=True)
                .select_related('conversacion__contacto', 'usuario_creacion')
                .order_by('orden_en_etapa', '-fecha_cambio_etapa')
            )
            for ca in cards_qs:
                conv = ca.conversacion
                token = encrypt_sesion_id(conv.id)
                ca.url_ir = _url_ir_conversacion(conv, token)
                canal_slug = _canal_de_conversacion(conv)
                info_canal = CANAL_PIPELINE[canal_slug]
                ca.canal_slug = canal_slug
                ca.canal_label = info_canal['label']
                ca.canal_icono = info_canal['icono']
                ca.sem = None if (et.es_ganado or et.es_perdido) else na.semaforo(ca.proximo_paso, ahora)
                if conv.conversacion_finalizada:
                    ca.lead_vivo = False
                else:
                    ca.lead_vivo = bool(conv.fecha_hora_expira and conv.fecha_hora_expira > ahora)
            total_valor = sum((ca.valor_estimado or 0) for ca in cards_qs)
            cards_por_etapa.append({
                'etapa': et,
                'cards': cards_qs,
                'total_valor': total_valor,
                'n': len(cards_qs),
            })
        data['columnas'] = cards_por_etapa
        abiertas = [ca for col in cards_por_etapa if not (col['etapa'].es_ganado or col['etapa'].es_perdido)
                    for ca in col['cards']]
        monedas = {ca.moneda for ca in abiertas if ca.valor_estimado}
        data['resumen_pipeline'] = {
            'tarjetas': sum(col['n'] for col in cards_por_etapa),
            'abiertas': len(abiertas),
            'valor': sum((ca.valor_estimado or 0) for ca in abiertas),
            'moneda': monedas.pop() if len(monedas) == 1 else '',
        }

    return render(request, 'whatsapp/pipeline/listado.html', data)
