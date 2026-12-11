"""CRUD de Endpoints API del chatbot tradicional.

Los nodos `http` del flujo apuntan a un `EndpointApiChatbot` que define el
host base, headers por defecto y la credencial de autenticación. Esta vista
permite mantener esos endpoints desde la UI del CRM (sin necesidad de admin).

Las credenciales (`CredencialApiChatbot`) se mantienen también acá, en la
misma vista, vía sub-acción `?action=credencial_*`. Permite crear una
credencial sin salir del flujo de creación de endpoint.

Son del cliente (menú Asistente IA › Conexiones con otros sistemas (API)): cada consulta va por
`endpoints_visibles` / `credenciales_visibles` (la organización del usuario; el superusuario ve todo). Un id ajeno
responde «no encontrado». Lo que crea un cliente queda a nombre del dueño de su organización; lo que crea el
superusuario queda de plataforma (`usuario` vacío). Los secretos nunca salen de la vista.
"""
import json
import sys
from datetime import date

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import render
from django.template.loader import get_template
from django.contrib import messages

from core.custom_models import FormError
from core.funciones import addData, paginador, secure_module, log
from .funciones_asistente import pestanas_asistente

from .forms import EndpointApiChatbotForm, CredencialApiChatbotForm
from .models import EndpointApiChatbot, OpcionDepartamentoChatBot
from .permisos_departamento import credenciales_visibles, departamentos_visibles, dueno_de, endpoints_visibles
from whatsapp.permisos_sesion import ve_todo

NO_ENCONTRADO = 'No encontrado.'


def _dueno_nuevo(usuario):
    """Dueño de lo que crea `usuario`: su organización; si es superusuario en el perfil Administrador, la plataforma
    (None)."""
    return None if ve_todo(usuario) else dueno_de(usuario)


def _fusionar_duplicados(request):
    """Agrupa credenciales por (nombre, tipo, secretos) y endpoints por
    (nombre, base_url, credencial_id), siempre dentro del mismo dueño y solo entre lo que el usuario ve. En cada
    grupo deja el de menor pk como canónico, repunta hijos al canónico y soft-deletea el resto.

    Returns: (credenciales_fusionadas, endpoints_fusionados).
    """
    cred_dups = 0
    ep_dups = 0

    # ── Credenciales ─────────────────────────────────────────────
    grupos_cred = {}
    for c in credenciales_visibles(request.user).filter(status=True).order_by('id'):
        key = (c.usuario_id, c.nombre.strip().lower(), c.tipo, json.dumps(c.secretos, sort_keys=True))
        grupos_cred.setdefault(key, []).append(c)

    for grupo in grupos_cred.values():
        if len(grupo) <= 1:
            continue
        canon = grupo[0]
        for dup in grupo[1:]:
            EndpointApiChatbot.objects.filter(credencial=dup, status=True).update(credencial=canon)
            dup.status = False
            dup.save(request)
            cred_dups += 1

    # ── Endpoints ────────────────────────────────────────────────
    grupos_ep = {}
    for e in endpoints_visibles(request.user).filter(status=True).order_by('id'):
        key = (
            e.usuario_id,
            e.nombre.strip().lower(),
            e.base_url.rstrip('/').lower(),
            e.credencial_id or 0,
        )
        grupos_ep.setdefault(key, []).append(e)

    for grupo in grupos_ep.values():
        if len(grupo) <= 1:
            continue
        canon = grupo[0]
        for dup in grupo[1:]:
            from .borrador_flujo import marcar_cambio_en_vivo
            from .models import OpcionDepartamentoChatBot
            afectados = OpcionDepartamentoChatBot.todos.filter(endpoint=dup, status=True)
            deptos = set(afectados.values_list('departamento_id', flat=True))
            afectados.update(endpoint=canon)
            for depto_id in deptos:
                marcar_cambio_en_vivo(depto_id)
            dup.status = False
            dup.save(request)
            ep_dups += 1

    return cred_dups, ep_dups


@login_required
@secure_module
def endpoint_api_view(request):
    data = {
        'titulo': 'Conexiones con otros sistemas (API)',
        'modulo': 'Asistente IA',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    model = EndpointApiChatbot
    Formulario = EndpointApiChatbotForm
    endpoints = endpoints_visibles(request.user)
    credenciales = credenciales_visibles(request.user)

    if request.method == 'POST':
        res_json = []
        action = request.POST.get('action', '')
        try:
            with transaction.atomic():
                if action == 'add':
                    dueno = _dueno_nuevo(request.user)
                    form = Formulario(request.POST, request=request, dueno_id=dueno)
                    if form.is_valid():
                        form.instance.usuario_id = dueno
                        form.save()
                        log(f"Creó endpoint API {form.instance}", request, "add",
                            obj=form.instance.id)
                        res_json.append({'error': False, 'reload': True})
                    else:
                        raise FormError(form)

                elif action == 'change':
                    filtro = endpoints.filter(pk=int(request.POST['pk'])).first()
                    if filtro is None:
                        return JsonResponse([{'error': True, 'message': NO_ENCONTRADO}], safe=False)
                    form = Formulario(request.POST, instance=filtro, request=request, dueno_id=filtro.usuario_id)
                    if form.is_valid() and filtro:
                        form.save()
                        log(f"Editó endpoint API {form.instance}", request, "change",
                            obj=form.instance.id)
                        res_json.append({'error': False, 'reload': True})
                    else:
                        raise FormError(form)

                elif action == 'delete':
                    filtro = endpoints.filter(pk=int(request.POST['id'])).first()
                    if filtro is None:
                        return JsonResponse([{'error': True, 'message': NO_ENCONTRADO}], safe=False)
                    force = request.POST.get('force') == '1'
                    n = filtro.nodos.filter(status=True).count()
                    if n and not force:
                        res_json = [{
                            'error': True,
                            'confirm': True,
                            'count': n,
                            'message': f'{n} nodo(s) http del flujo aún apuntan a este endpoint. ¿Eliminar de todas formas? Los nodos quedarán apuntando al endpoint inactivo y fallarán al ejecutarse.',
                        }]
                    else:
                        filtro.status = False
                        filtro.save(request)
                        log(f"Eliminó endpoint API {filtro}", request, "del", obj=filtro.id)
                        messages.success(request, 'Endpoint eliminado')
                        res_json = {'error': False}

                elif action == 'credencial_add':
                    form = CredencialApiChatbotForm(request.POST, request=request)
                    if form.is_valid():
                        form.instance.usuario_id = _dueno_nuevo(request.user)
                        form.save()
                        log(f"Creó credencial API {form.instance}", request, "add",
                            obj=form.instance.id)
                        res_json.append({'error': False, 'reload': True})
                    else:
                        raise FormError(form)

                elif action == 'credencial_change':
                    cred = credenciales.filter(pk=int(request.POST['pk'])).first()
                    if cred is None:
                        return JsonResponse([{'error': True, 'message': NO_ENCONTRADO}], safe=False)
                    form = CredencialApiChatbotForm(request.POST, instance=cred,
                                                    request=request)
                    if form.is_valid() and cred:
                        form.save()
                        log(f"Editó credencial API {form.instance}", request, "change",
                            obj=form.instance.id)
                        res_json.append({'error': False, 'reload': True})
                    else:
                        raise FormError(form)

                elif action == 'credencial_delete':
                    cred = credenciales.filter(pk=int(request.POST['id'])).first()
                    if cred is None:
                        return JsonResponse([{'error': True, 'message': NO_ENCONTRADO}], safe=False)
                    force = request.POST.get('force') == '1'
                    n = cred.endpoints.filter(status=True).count()
                    if n and not force:
                        res_json = [{
                            'error': True,
                            'confirm': True,
                            'count': n,
                            'message': f'{n} endpoint(s) usan esta credencial. ¿Eliminar de todas formas? Los endpoints quedarán sin auth y fallarán al llamar a la API.',
                        }]
                    else:
                        cred.status = False
                        cred.save(request)
                        log(f"Eliminó credencial API {cred}", request, "del", obj=cred.id)
                        res_json = {'error': False}

                elif action == 'fusionar_duplicados':
                    cred_fusionadas, ep_fusionados = _fusionar_duplicados(request)
                    log(
                        f"Fusionó duplicados: {cred_fusionadas} credenciales, {ep_fusionados} endpoints",
                        request, "change", obj=0,
                    )
                    messages.success(
                        request,
                        f'Duplicados fusionados: {cred_fusionadas} credencial(es) + {ep_fusionados} endpoint(s).',
                    )
                    res_json = {
                        'error': False,
                        'reload': True,
                        'cred_fusionadas': cred_fusionadas,
                        'ep_fusionados': ep_fusionados,
                    }

        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            line = sys.exc_info()[-1].tb_lineno
            res_json.append({'error': True, 'message': f'{ex} - Line {line}'})
        return JsonResponse(res_json, safe=False)

    # ── GET ──────────────────────────────────────────────────────
    addData(request, data)
    if 'action' in request.GET:
        action = request.GET['action']
        data['action'] = action

        if action == 'add':
            try:
                data['form'] = Formulario(dueno_id=_dueno_nuevo(request.user))
                template = get_template('crm/endpoints_api/form.html')
                return JsonResponse({'result': True, 'data': template.render(data)})
            except Exception as ex:
                return JsonResponse({'result': False, 'message': str(ex)})

        elif action == 'change':
            try:
                pk = int(request.GET['id'])
                filtro = endpoints.filter(pk=pk).first()
                if filtro is None:
                    return JsonResponse({'result': False, 'message': NO_ENCONTRADO})
                data['filtro'] = filtro
                data['form'] = Formulario(instance=filtro, dueno_id=filtro.usuario_id)
                template = get_template('crm/endpoints_api/form.html')
                return JsonResponse({'result': True, 'data': template.render(data)})
            except Exception as ex:
                return JsonResponse({'result': False, 'message': str(ex)})

        elif action == 'credencial_add':
            try:
                data['form'] = CredencialApiChatbotForm()
                data['action'] = 'credencial_add'
                template = get_template('crm/endpoints_api/form_credencial.html')
                return JsonResponse({'result': True, 'data': template.render(data)})
            except Exception as ex:
                return JsonResponse({'result': False, 'message': str(ex)})

        elif action == 'credencial_change':
            try:
                pk = int(request.GET['id'])
                cred = credenciales.filter(pk=pk).first()
                if cred is None:
                    return JsonResponse({'result': False, 'message': NO_ENCONTRADO})
                data['filtro'] = cred
                data['form'] = CredencialApiChatbotForm(instance=cred)
                data['action'] = 'credencial_change'
                template = get_template('crm/endpoints_api/form_credencial.html')
                return JsonResponse({'result': True, 'data': template.render(data)})
            except Exception as ex:
                return JsonResponse({'result': False, 'message': str(ex)})

        elif action == 'endpoints_credencial':
            # Lista los endpoints (activos e inactivos) que usan una credencial.
            # Incluye `activo` para que el modal pinte un badge verde/rojo y el
            # operador sepa cuáles realmente cuelgan vs. cuáles ya están dados
            # de baja pero siguen referenciando la credencial.
            try:
                pk = int(request.GET['id'])
                cred = credenciales.filter(pk=pk).first()
                if cred is None:
                    return JsonResponse({'result': False, 'message': NO_ENCONTRADO})
                eps = endpoints.filter(credencial=cred).annotate(
                    nodos_activos=Count('nodos', filter=Q(nodos__status=True))
                ).order_by('-status', 'nombre')
                data_eps = [{
                    'id': e.id,
                    'nombre': e.nombre,
                    'base_url': e.base_url,
                    'timeout_seg': e.timeout_seg,
                    'nodos': e.nodos_activos,
                    'activo': bool(e.status),
                } for e in eps]
                return JsonResponse({
                    'result': True,
                    'credencial': cred.nombre,
                    'tipo': cred.get_tipo_display(),
                    'endpoints': data_eps,
                })
            except Exception as ex:
                return JsonResponse({'result': False, 'message': str(ex)})

        elif action == 'nodos':
            try:
                pk = int(request.GET['id'])
                ep = endpoints.filter(pk=pk).first()
                if ep is None:
                    return JsonResponse({'result': False, 'message': NO_ENCONTRADO})
                tipos = dict(OpcionDepartamentoChatBot.TIPOS_NODO)
                nodos = ep.nodos.filter(status=True)
                if not ve_todo(request.user):
                    nodos = nodos.filter(departamento__in=departamentos_visibles(request.user))
                nodos = nodos.select_related('departamento').order_by(
                    'departamento__nombre', 'orden', 'id'
                )
                data_nodos = [{
                    'id': n.id,
                    'nombre': n.nombre,
                    'tipo': tipos.get(n.tipo_nodo, n.tipo_nodo),
                    'departamento': n.departamento.nombre if n.departamento_id else '—',
                    'departamento_id': n.departamento_id,
                } for n in nodos]
                return JsonResponse({
                    'result': True,
                    'endpoint': ep.nombre,
                    'nodos': data_nodos,
                })
            except Exception as ex:
                return JsonResponse({'result': False, 'message': str(ex)})

    # Listado principal
    # Reglas de visibilidad:
    #   - Endpoint debe estar activo (status=True).
    #   - Si tiene credencial vinculada, esa credencial también debe estar activa
    #     (credencial__status=True). Endpoints "Sin auth" (credencial NULL) siguen
    #     visibles porque no dependen de ninguna credencial.
    #   - La columna "Nodos" cuenta sólo OpcionDepartamentoChatBot activos
    #     (anotación `nodos_activos`).
    criterio = request.GET.get('criterio', '').strip()
    filtros = Q(status=True) & (Q(credencial__isnull=True) | Q(credencial__status=True))
    url_vars = ''
    if criterio:
        filtros = filtros & (
            Q(nombre__icontains=criterio) | Q(base_url__icontains=criterio)
        )
        data['criterio'] = criterio
        url_vars += '&criterio=' + criterio

    listado = (
        endpoints
        .filter(filtros)
        .select_related('credencial')
        .annotate(nodos_activos=Count('nodos', filter=Q(nodos__status=True)))
        .order_by('nombre')
    )
    data['list_count'] = listado.count()
    data['url_vars'] = url_vars
    # Credenciales activas con dos contadores:
    #   - endpoints_activos: para el número visible en la tabla (toda la cadena
    #     en status=True, según el contrato pedido).
    #   - endpoints_total: para decidir si el badge es clickeable (permitir
    #     inspeccionar la credencial aunque sus endpoints estén dados de baja).
    data['credenciales'] = (
        credenciales
        .filter(status=True)
        .annotate(
            endpoints_activos=Count('endpoints', filter=Q(endpoints__status=True)),
            endpoints_total=Count('endpoints'),
        )
        .order_by('nombre')
    )
    paginador(request, listado, 20, data, url_vars)
    # Pestaña «Sistemas conectados» del Asistente (lote 1): la pantalla sigue en su URL.
    data['pestanas'] = pestanas_asistente(request.user, 'sistemas')
    data['pestanas_titulo'] = 'Asistente'
    return render(request, 'crm/endpoints_api/listado.html', data)
