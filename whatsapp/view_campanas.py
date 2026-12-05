"""Vista de campañas (broadcasts).

Funcionalidad:
- Listado con filtros por GET: búsqueda (criterio), tipo y semáforo; la sesión activa y `estado` siguen valiendo.
- Crear/programar/pausar/cancelar campañas.
- Soporta deep-link desde /whatsapp/sesiones/ pasando ?sesion_id=<id>&action=add.
"""
from urllib.parse import quote

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from core.funciones import addData, paginador, secure_module, log, leer_sesion_id, encrypt_sesion_id
from core.validadores import es_color_hex
from .permisos_sesion import etiquetas_del_equipo, segmentos_del_equipo
from . import alertas_sesion
from . import semaforo_campanas
from seguridad import migas
from .models import (
    Campana, EnvioCampana, SesionWhatsApp, EtiquetaContacto, PlantillaWhatsApp,
    SegmentoContacto,
    TIPOS_CAMPANA, ESTADOS_CAMPANA,
)
from core.errores_usuario import mensaje_de_error

LIMITE_SEMAFORO = 500


def _sesiones_del_usuario(user, proveedor_filtro=None):
    """Sesiones activas del usuario. Si `proveedor_filtro` es uno de
    ('baileys', 'meta', 'instagram', 'messenger'), restringe a ese canal."""
    qs = SesionWhatsApp.objects.filter(usuario=user, status=True)
    if proveedor_filtro in ('baileys', 'meta', 'instagram', 'messenger'):
        qs = qs.filter(proveedor=proveedor_filtro)
    return qs.order_by('nombre')


def _etiquetas_del_post(request, campo):
    """Etiquetas pedidas en `campo`, solo si todas son del equipo del usuario.

    Una etiqueta de otro cliente da el mismo error de validación que una
    inexistente, y la campaña no se crea."""
    ids = {int(valor) for valor in request.POST.getlist(campo) if valor}
    etiquetas = list(etiquetas_del_equipo(request.user).filter(pk__in=ids))
    if len(etiquetas) != len(ids):
        raise ValidationError('Etiqueta no encontrada.')
    return etiquetas


@login_required
@secure_module
def campanasView(request):
    data = {
        'titulo': 'Campañas',
        'descripcion': 'Envío masivo segmentado de mensajes WhatsApp / IG / Messenger',
        'ruta': request.path,
    }
    addData(request, data)

    if request.method == 'POST':
        return _manejar_post(request)

    # ===== GET =====
    action = request.GET.get('action')
    data['action'] = action

    # Deep-link desde sesiones: preseleccionar sesion y abrir modal de creación
    sesion_preseleccionada = None
    sesion_id_param = leer_sesion_id(request)
    if sesion_id_param:
        sesion_preseleccionada = SesionWhatsApp.objects.filter(
            id=sesion_id_param, usuario=request.user, status=True,
        ).first()

    # Detalle de una campaña
    if action == 'detalle':
        pk = request.GET.get('pk')
        camp = Campana.objects.filter(
            id=pk, sesion__usuario=request.user,
        ).select_related('sesion', 'plantilla').first()
        if not camp:
            return render(request, 'whatsapp/campanas/listado.html', data)
        data['campana'] = camp
        data['migas'] = migas.con_titulo(data.get('migas'), camp.nombre, '/whatsapp/campanas/')
        ahora = timezone.now()
        data['semaforo'] = semaforo_campanas.evaluar(camp, ahora)
        if camp.estado in ('borrador', 'programada', 'pausada', 'error'):
            data['checklist'] = semaforo_campanas.lista_listo_para_enviar(
                camp, ahora, semaforo_campanas.audiencia_estimada(camp))
            data['checklist_color'] = semaforo_campanas.color_general(data['checklist'])
        data['envios'] = camp.envios.select_related('contacto').order_by(
            '-fecha_envio', '-id'
        )[:200]
        return render(request, 'whatsapp/campanas/detalle.html', data)

    # Reporte de leads por campaña (sistema + campañas de Meta)
    if action == 'reporte':
        from .funciones_campanas_reporte import reporte_leads_context
        data['titulo'] = 'Reporte de leads por campaña'
        data['sesiones'] = _sesiones_del_usuario(request.user)
        data.update(reporte_leads_context(request, data['sesiones']))
        return render(request, 'whatsapp/campanas/reporte.html', data)

    if action == 'reporte_detalle':
        from .funciones_campanas_reporte import detalle_leads_campana
        return detalle_leads_campana(request, _sesiones_del_usuario(request.user))

    # ===== LISTADO CON FILTROS =====
    filtros = Q(sesion__usuario=request.user, status=True)

    criterio = (request.GET.get('criterio') or '').strip()
    sesion_filtro = leer_sesion_id(request)
    estado_filtro = request.GET.get('estado') or ''
    tipo_filtro = request.GET.get('tipo') or ''

    url_vars = ''
    if criterio:
        filtros &= (
            Q(nombre__icontains=criterio)
            | Q(descripcion__icontains=criterio)
            | Q(mensaje_texto__icontains=criterio)
        )
        data['criterio'] = criterio
        url_vars += f'&criterio={quote(criterio)}'
    if sesion_filtro:
        filtros &= Q(sesion_id=sesion_filtro)
        data['sesion_sel'] = int(sesion_filtro)
        url_vars += f'&sesion={encrypt_sesion_id(sesion_filtro)}'
    if estado_filtro:
        filtros &= Q(estado=estado_filtro)
        data['estado_sel'] = estado_filtro
        url_vars += f'&estado={quote(estado_filtro)}'
    if tipo_filtro:
        filtros &= Q(tipo=tipo_filtro)
        data['tipo_sel'] = tipo_filtro
        url_vars += f'&tipo={quote(tipo_filtro)}'

    listado = Campana.objects.filter(filtros).select_related(
        'sesion', 'plantilla',
    ).order_by('-fecha_registro')

    ahora = timezone.now()
    semaforos = {c.id: semaforo_campanas.evaluar(c, ahora) for c in listado[:LIMITE_SEMAFORO]}
    data['resumen_semaforo'] = semaforo_campanas.resumen_por_color(semaforos.values())
    total_listado = listado.count()
    data['hay_mas_semaforo'] = total_listado > LIMITE_SEMAFORO
    data['url_vars_sin_semaforo'] = url_vars
    semaforo_sel = request.GET.get('semaforo') or ''
    if semaforo_sel in semaforo_campanas.COLORES:
        listado = listado.filter(id__in=[pk for pk, sem in semaforos.items() if sem.color == semaforo_sel])
        total_listado = listado.count()
        data['semaforo_sel'] = semaforo_sel
        url_vars += f'&semaforo={semaforo_sel}'

    filtros_activos = bool(criterio or estado_filtro or tipo_filtro or data.get('semaforo_sel'))
    data['filtros_activos'] = filtros_activos
    data['sin_campanas'] = total_listado == 0 and not (
        (filtros_activos or sesion_filtro)
        and Campana.objects.filter(sesion__usuario=request.user, status=True).exists())
    data['url_vars'] = url_vars
    data['list_count'] = total_listado
    data['sesiones'] = _sesiones_del_usuario(request.user, proveedor_filtro=None)
    data['etiquetas'] = EtiquetaContacto.objects.filter(
        status=True, usuario_creacion=request.user,
    )
    from .models import SegmentoContacto
    data['segmentos'] = segmentos_del_equipo(request.user).order_by('nombre')
    # Solo exponemos proveedores que el usuario realmente tiene conectados.
    # Mapeamos proveedor → canal del form (Baileys/Meta mandan por "whatsapp";
    # Instagram/Messenger son sus propios canales).
    _provs = set(data['sesiones'].values_list('proveedor', flat=True).distinct())
    _canales = set()
    if 'baileys' in _provs or 'meta' in _provs:
        _canales.add('whatsapp')
    if 'instagram' in _provs:
        _canales.add('instagram')
    if 'messenger' in _provs:
        _canales.add('messenger')
    data['canales_disponibles'] = sorted(_canales)
    data['varios_canales'] = len(_canales) > 1
    data['plantillas'] = PlantillaWhatsApp.objects.filter(
        status=True, estado_meta='APPROVED',
        config_meta__sesion__usuario=request.user,
    ).select_related('config_meta', 'config_meta__sesion')
    data['tipos_campana'] = TIPOS_CAMPANA
    data['estados_campana'] = ESTADOS_CAMPANA
    data['sesion_preseleccionada'] = sesion_preseleccionada
    data['abrir_modal_add'] = bool(action == 'add' and sesion_preseleccionada)

    paginador(request, listado, 20, data, url_vars)
    data['listado'] = list(data['listado'])
    for campana in data['listado']:
        campana.sem = semaforos.get(campana.id) or semaforo_campanas.evaluar(campana, ahora)
        campana.fila = semaforo_campanas.fila(campana, campana.sem)
    return render(request, 'whatsapp/campanas/listado.html', data)


def _manejar_post(request):
    action = request.POST.get('action')
    # Fuera de la transacción: consulta la Marketing API de Meta, no escribe
    # nada del dominio salvo la caché de nombres de campañas.
    if action == 'sync_campanas_meta':
        from .funciones_campanas_reporte import sincronizar_campanas_meta
        return sincronizar_campanas_meta(request, _sesiones_del_usuario(request.user))
    try:
        with transaction.atomic():
            if action == 'add':
                sesion = SesionWhatsApp.objects.filter(
                    pk=int(request.POST['sesion']),
                    usuario=request.user, status=True,
                ).first()
                if not sesion:
                    return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
                plantillas = PlantillaWhatsApp.objects.filter(
                    status=True, config_meta__sesion__usuario=request.user,
                )
                incluir = _etiquetas_del_post(request, 'etiquetas_incluir[]')
                excluir = _etiquetas_del_post(request, 'etiquetas_excluir[]')
                camp = Campana.objects.create(
                    nombre=request.POST['nombre'],
                    descripcion=request.POST.get('descripcion', ''),
                    sesion=sesion,
                    tipo=request.POST.get('tipo', 'texto'),
                    mensaje_texto=request.POST.get('mensaje_texto', ''),
                    plantilla_id=(plantillas.get(pk=int(request.POST['plantilla_id'])).pk
                                  if request.POST.get('plantilla_id') else None),
                    throttle_por_minuto=int(request.POST.get('throttle_por_minuto', 20) or 20),
                    canales=request.POST.getlist('canales[]') or [],
                    segmento_id=(segmentos_del_equipo(request.user).get(pk=int(request.POST['segmento_id'])).pk
                                 if request.POST.get('segmento_id') else None),
                    estado='borrador',
                    usuario_creacion=request.user,
                )
                if incluir:
                    camp.etiquetas_incluir.set(incluir)
                if excluir:
                    camp.etiquetas_excluir.set(excluir)
                if request.FILES.get('archivo'):
                    camp.archivo = request.FILES['archivo']
                    camp.save(update_fields=['archivo'])
                log(f'Campaña {camp.nombre} creada', request, 'add', obj=camp.id)
                return JsonResponse({'error': False, 'campana_id': camp.id, 'reload': True})

            if action == 'programar':
                pk = int(request.POST['id'])
                camp = Campana.objects.filter(pk=pk, sesion__usuario=request.user).first()
                if not camp:
                    return JsonResponse({'error': True, 'message': 'Campaña no encontrada.'})
                ok, motivo = alertas_sesion.validar_campana_baileys(camp)
                if not ok:
                    return JsonResponse({'error': True, 'message': motivo})
                fecha = request.POST.get('programada_para')
                if fecha:
                    camp.programada_para = fecha
                camp.estado = 'programada'
                camp.save(update_fields=['estado', 'programada_para'])
                return JsonResponse({'error': False, 'message': 'Campaña programada.'})

            if action == 'enviar_ahora':
                pk = int(request.POST['id'])
                camp = Campana.objects.filter(pk=pk, sesion__usuario=request.user).first()
                if not camp:
                    return JsonResponse({'error': True, 'message': 'Campaña no encontrada.'})
                ok, motivo = alertas_sesion.validar_campana_baileys(camp)
                if not ok:
                    return JsonResponse({'error': True, 'message': motivo})
                camp.estado = 'programada'
                camp.programada_para = timezone.now()
                camp.save(update_fields=['estado', 'programada_para'])
                return JsonResponse({
                    'error': False,
                    'message': 'Campaña encolada. El cron la despachará en el próximo tick.',
                })

            if action == 'pausar':
                actualizadas = Campana.objects.filter(
                    pk=int(request.POST['id']), sesion__usuario=request.user,
                ).update(estado='pausada')
                # Pausa manual: no la reanuda el cron aunque hubiera una pausa
                # automática previa. Solo si la campaña es del usuario.
                if actualizadas:
                    alertas_sesion.cancelar_reanudacion(int(request.POST['id']))
                return JsonResponse({'error': False})

            if action == 'reanudar':
                actualizadas = Campana.objects.filter(
                    pk=int(request.POST['id']), sesion__usuario=request.user,
                    estado='pausada',
                ).update(estado='enviando', error_detalle='')
                if actualizadas:
                    alertas_sesion.cancelar_reanudacion(int(request.POST['id']))
                return JsonResponse({'error': False})

            if action == 'cancelar':
                Campana.objects.filter(
                    pk=int(request.POST['id']), sesion__usuario=request.user,
                ).update(estado='cancelada')
                return JsonResponse({'error': False})

            if action == 'eliminar':
                Campana.objects.filter(
                    pk=int(request.POST['id']), sesion__usuario=request.user,
                ).update(status=False)
                return JsonResponse({'error': False})

            if action == 'add_etiqueta':
                nombre = (request.POST.get('nombre') or '').strip()[:80]
                color = (request.POST.get('color') or '#0d6efd').strip()
                descripcion = (request.POST.get('descripcion') or '').strip()[:255]
                if not nombre:
                    return JsonResponse({'error': True, 'message': 'Ingresa un nombre para la etiqueta.'})
                if not es_color_hex(color):
                    return JsonResponse({'error': True, 'message': 'El color debe tener el formato #RRGGBB.'})
                existente = EtiquetaContacto.objects.filter(
                    usuario_creacion=request.user, nombre__iexact=nombre, status=True,
                ).first()
                if existente:
                    return JsonResponse({
                        'error': False, 'id': existente.id, 'nombre': existente.nombre,
                        'color': existente.color, 'existia': True,
                    })
                et = EtiquetaContacto(nombre=nombre, color=color, descripcion=descripcion)
                et.save(request)
                log(f'Etiqueta "{et.nombre}" creada desde Campañas', request, 'add', obj=et.id)
                return JsonResponse({
                    'error': False, 'id': et.id, 'nombre': et.nombre,
                    'color': et.color, 'existia': False,
                })

            if action == 'campana_ia':
                # Wrapper HTTP: la logica IA vive en
                # `agents_ai/ai_actions/campanas_wa.py`.
                from agents_ai.ai_actions import IAActionError
                from agents_ai.ai_actions import campanas_wa
                from crm.models import ApiKeyIA, PerfilNegocioIA
                sesion_id = request.POST.get('sesion_id')
                sesion = SesionWhatsApp.objects.filter(
                    id=sesion_id, usuario=request.user, status=True,
                ).first() if sesion_id else None
                perfil = PerfilNegocioIA.objects.filter(usuario=request.user).first()
                from agents_ai.providers.capacidades import solo_chat
                apikey_obj = solo_chat(ApiKeyIA.objects.filter(
                    perfil=perfil, estado=True, status=True,
                )).first() if perfil else None
                if not apikey_obj:
                    return JsonResponse({'error': True, 'message': 'No tienes una API Key activa. Configura una en Entrenamiento > API Keys.'})
                try:
                    resultado = campanas_wa.generar(
                        descripcion_usuario=request.POST.get('descripcion'),
                        sesion=sesion,
                        apikey_obj=apikey_obj,
                    )
                except IAActionError as ex:
                    return JsonResponse({'error': True, 'message': mensaje_de_error(request, ex)})
                except Exception as ex:
                    return JsonResponse({'error': True, 'message': mensaje_de_error(request, ex, 'No pudimos generar la campaña con IA. Inténtalo de nuevo o redáctala a mano.', tecnico=True)})
                return JsonResponse({
                    'error': False,
                    'campana': resultado['campana'],
                    'latencia_ms': resultado['latencia_ms'],
                })

            return JsonResponse({'error': True, 'message': f'Acción desconocida: {action}'})

    except SegmentoContacto.DoesNotExist:
        return JsonResponse({'error': True, 'message': 'Segmento no encontrado.'})
    except PlantillaWhatsApp.DoesNotExist:
        return JsonResponse({'error': True, 'message': 'Plantilla no encontrada.'})
    except ValidationError as ex:
        return JsonResponse({'error': True, 'message': ex.messages[0]})
    except Exception as ex:
        return JsonResponse({'error': True, 'message': mensaje_de_error(request, ex)})
