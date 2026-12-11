import contextlib
import json
import sys
from datetime import date
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.template.loader import get_template

from autenticacion.models import Usuario
from core.custom_models import FormError
from core.funciones import addData, paginador, salva_auditoria, secure_module, redirectAfterPostGet, log
from core.funciones_adicionales import salva_logs, customgetattr
from .funciones_asistente import pestanas_automatizaciones
from .forms import IndustriaForm, ActividadEconomicaForm, DepartamentoChatBotForm
from .funciones_departamento_chatbot import (
    sincronizar_opciones,
    _generar_departamento_con_ia,
    _generar_departamento_wizard,
    _wizard_chat,
    _wizard_crear,
    _wizard_cargar_borrador,
    _wizard_actualizar,
    _duplicar_info,
    _duplicar_departamento,
    _guardar_meta,
    _guardar_opcion,
    _eliminar_opcion,
    _mover_opcion,
    _probar_http,
    _probar_funcion,
    _serializar_arbol_opciones,
    _serializar_arbol_anidado,
    _serializar_para_preview,
    _serializar_para_canvas,
    _build_meta_payload,
    _exportar_flujo_completo,
)
from .permisos_departamento import departamentos_visibles, acceso_denegado_departamento, endpoints_asignables, \
    grupos_agenda_visibles
from seguridad.redireccion import url_interna
from .models import Industria, ActividadEconomica, DepartamentoChatBot, OpcionDepartamentoChatBot, \
    EstadoFlujoChatbot, ConexionNodoChatbot, con_borradores, _incluir_borradores_flujo
from . import borrador_flujo
from django.contrib import messages

MENSAJE_SIN_ACCESO_DEPTO = 'No tienes acceso a este departamento.'


def _depto_visible(request, valor):
    try:
        pk = int(valor or 0)
    except (TypeError, ValueError):
        return None
    return departamentos_visibles(request.user).filter(pk=pk, status=True).first()


def _impacto_activo(depto, activar):
    from whatsapp.models import SesionWhatsApp
    cuentas = list(
        SesionWhatsApp.objects.filter(status=True)
        .filter(Q(departamentos=depto) | Q(departamento_default=depto))
        .distinct().order_by('nombre').values_list('nombre', flat=True)
    )
    en_curso = EstadoFlujoChatbot.objects.filter(
        status=True, departamento=depto, finalizado=False, en_handoff=False, nodo_actual__isnull=False,
    ).count()
    return {
        'activar': bool(activar),
        'cuentas': [c or 'Cuenta sin nombre' for c in cuentas],
        'en_curso': en_curso,
    }


def _accion_impacto_activo(request):
    depto = _depto_visible(request, request.GET.get('id'))
    if not depto:
        return JsonResponse({'result': False, 'message': 'Departamento no encontrado.'}, status=404)
    activar = request.GET.get('activo') == '1'
    return JsonResponse({'result': True, **_impacto_activo(depto, activar)})


def _accion_cambiar_activo(request):
    depto = _depto_visible(request, request.POST.get('id'))
    if not depto:
        return JsonResponse({'error': True, 'message': 'Departamento no encontrado.'}, status=404)
    activar = request.POST.get('activo') == '1'
    if depto.activo_tradicional != activar:
        depto.activo_tradicional = activar
        depto.save(request=request, update_fields=['activo_tradicional'])
        estado = 'Activó' if activar else 'Desactivó'
        log(f"{estado} el flujo del departamento {depto}", request, "change", obj=depto.id)
    return JsonResponse({'error': False, 'activo': depto.activo_tradicional})


def _respuesta_sin_acceso_depto(request):
    es_ajax = request.method == 'POST' or request.headers.get('x-requested-with') == 'XMLHttpRequest'
    if es_ajax:
        return JsonResponse(
            {'error': True, 'result': False, 'message': MENSAJE_SIN_ACCESO_DEPTO},
            status=403,
        )
    messages.error(request, MENSAJE_SIN_ACCESO_DEPTO)
    return redirect(request.path)


ACCIONES_CON_BORRADOR = frozenset({
    'editor', 'editar_opcion', 'ficha_opcion', 'guardar_opcion', 'eliminar_opcion', 'mover_opcion',
    'probar_http', 'probar_funcion', 'funciones_disponibles',
    'crear_borrador', 'resumen_borrador', 'publicar_borrador', 'descartar_borrador', 'probar_borrador',
})


def _real_y_copia(request, valor):
    depto = _depto_visible(request, valor)
    if not depto:
        return None, None
    real = DepartamentoChatBot.objects.filter(pk=depto.borrador_de_id, status=True).first() if depto.borrador_de_id else depto
    if not real or not real.status:
        return None, None
    return real, borrador_flujo.borrador_de(real)


def _accion_crear_borrador(request):
    real, copia = _real_y_copia(request, request.POST.get('id'))
    if not real:
        return JsonResponse({'error': True, 'message': 'Departamento no encontrado.'}, status=404)
    if not copia:
        copia = borrador_flujo.crear_borrador(real, request)
        log(f"Abrió un borrador del flujo del departamento {real}", request, "add", obj=real.id)
    return JsonResponse({'error': False, 'borrador_id': copia.id})


def _accion_resumen_borrador(request):
    real, copia = _real_y_copia(request, request.GET.get('id'))
    if not copia:
        return JsonResponse({'result': False, 'message': 'Este departamento no tiene un borrador abierto.'}, status=404)
    return JsonResponse({'result': True, **borrador_flujo.resumen_cambios(copia)})


def _accion_publicar_borrador(request):
    real, copia = _real_y_copia(request, request.POST.get('id'))
    if not real:
        return JsonResponse({'error': True, 'message': 'Departamento no encontrado.'}, status=404)
    if not copia:
        return JsonResponse({'error': True, 'conflicto': True,
                             'message': 'Este borrador ya se publicó o se descartó en otra pestaña o por otra persona. '
                                        'Recarga el editor para ver el flujo actual.'}, status=409)
    try:
        resumen = borrador_flujo.publicar(copia, request)
    except borrador_flujo.ConflictoBorrador as ex:
        return JsonResponse({'error': True, 'conflicto': True, 'message': str(ex)}, status=409)
    log(f"Publicó el borrador del flujo del departamento {real} (v{resumen['version_publicada'] + 1})",
        request, "change", obj=real.id)
    return JsonResponse({'error': False, 'resumen': resumen})


def _accion_descartar_borrador(request):
    real, copia = _real_y_copia(request, request.POST.get('id'))
    if not copia:
        return JsonResponse({'error': True, 'message': 'Este departamento no tiene un borrador abierto.'}, status=404)
    borrador_flujo.descartar(copia)
    log(f"Descartó el borrador del flujo del departamento {real}", request, "del", obj=real.id)
    return JsonResponse({'error': False})


def _cuenta_para_probar(request, real):
    from whatsapp.models import SesionWhatsApp
    from .permisos_departamento import _sesiones_del_usuario
    from whatsapp.permisos_sesion import ve_todo
    cuentas = SesionWhatsApp.objects.filter(status=True)
    if not ve_todo(request.user):
        cuentas = cuentas.filter(pk__in=_sesiones_del_usuario(request.user))
    vinculada = cuentas.filter(Q(departamentos=real) | Q(departamento_default=real)).order_by('id').first()
    if vinculada or not real.usuario_creacion_id:
        return vinculada
    return cuentas.filter(usuario_id=real.usuario_creacion_id).order_by('id').first()


def _accion_probar_borrador(request):
    from .motor_simulado import ejecutar_turno_prueba
    real, copia = _real_y_copia(request, request.POST.get('id'))
    if not real:
        return JsonResponse({'error': True, 'message': 'Departamento no encontrado.'}, status=404)
    clave = f'probar_editor_{real.id}'
    if request.POST.get('reiniciar') == '1':
        request.session.pop(clave, None)
        return JsonResponse({'error': False})
    cuenta = _cuenta_para_probar(request, real)
    if not cuenta:
        return JsonResponse({'error': True, 'message': 'Necesitas al menos una cuenta conectada para probar el bot.'})
    texto = (request.POST.get('mensaje') or '').strip()[:1000]
    if not texto:
        return JsonResponse({'error': True, 'message': 'Escribe un mensaje antes de enviar.'})
    guardado = request.session.get(clave) or {}
    repetir = request.POST.get('repetir') == '1'
    previo = guardado.get('previo') if repetir else guardado.get('estado')
    http_reales = set()
    if repetir:
        try:
            http_reales = {int(request.POST.get('http_real') or 0)} - {0}
        except (TypeError, ValueError):
            http_reales = set()
        http_reales &= set(guardado.get('ofrecidos') or [])
    resultado = ejecutar_turno_prueba(
        cuenta, request.user, texto, previo, departamento=copia or real,
        horario=request.POST.get('horario') or None, http_reales=http_reales,
    )
    request.session[clave] = {
        'estado': resultado.get('estado') or {}, 'previo': previo or {},
        'ofrecidos': [h['nodo_id'] for h in resultado.get('http_pendientes') or []],
    }
    return JsonResponse({
        'error': False,
        'cuenta': cuenta.nombre or cuenta.numero or '',
        'borrador': bool(copia),
        'respuestas': resultado.get('respuestas') or [],
        'enviados': resultado.get('enviados') or [],
        'handoff': resultado.get('handoff', False),
        'finalizado': resultado.get('finalizado', False),
        'error_motor': resultado.get('error_motor', ''),
        'nodo_actual': resultado.get('nodo_actual'),
        'ruta': resultado.get('ruta') or [],
        'http_pendientes': resultado.get('http_pendientes') or [],
        'timeline': [{'label': t.get('label', ''), 'ok': bool(t.get('ok'))} for t in resultado.get('timeline') or []],
    })


@login_required
@secure_module
def departamentoChatbotsView(request):
    return _vista_departamentos(request)


def _con_borradores_si(action):
    """Las copias de borrador solo son visibles dentro del handler de las acciones del editor (y de su control de
    acceso), no en el resto de la vista (addData, listado)."""
    return con_borradores() if action in ACCIONES_CON_BORRADOR else contextlib.nullcontext()


def _acceso_denegado(request, action):
    with _con_borradores_si(action):
        return acceso_denegado_departamento(request, action)


def _en_borrador(funcion, request):
    with con_borradores():
        return funcion(request)


def _vista_departamentos(request):
    data = {'titulo': 'Departamentos & Chatbots',
            'descripcion': 'Gestión de departamentos, preguntas y respuestas rapidas para el chatbot',
            'modulo': 'CRM',
            'ruta': request.path,
            'fecha': str(date.today())
            }
    model = DepartamentoChatBot
    Formulario = DepartamentoChatBotForm

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        if _acceso_denegado(request, action):
            return _respuesta_sin_acceso_depto(request)
        try:
            with transaction.atomic():
                # Cuando el form vino del render full-page, redirige al listado
                # despues de guardar; si vino del modal, sigue con reload.
                redirect_to = url_interna(request, request.POST.get('redirect_to'), por_defecto='')
                ok_response = (
                    {'error': False, 'to': redirect_to}
                    if redirect_to else
                    {'error': False, 'reload': True}
                )
                if action == 'add':
                    form = Formulario(request.POST, request=request)
                    if form.is_valid():
                        form.save()
                        opciones_json = json.loads(request.POST.get('arbol_json'))
                        if opciones_json:
                            sincronizar_opciones(form.instance, opciones_json)
                        log(f"Registro un departamento {form.instance.__str__()}", request, "add", obj=form.instance.id)
                        res_json.append(ok_response)
                    else:
                        raise FormError(form)
                elif action == 'change':
                        filtro = model.objects.get(pk=int(request.POST['pk']))
                        form = Formulario(request.POST, instance=filtro, request=request)
                        if form.is_valid() and filtro:
                            form.save()
                            try:
                                opciones_json = json.loads(request.POST.get('arbol_json', '[]'))
                            except json.JSONDecodeError:
                                raise Exception("El formato de las opciones es inválido.")

                            ids_existentes = list(filtro.opciondepartamentochatbot_set.filter(status=True).values_list('id', flat=True))

                            ids_actualizados = sincronizar_opciones(filtro, opciones_json)

                            ids_eliminados = set(ids_existentes) - set(ids_actualizados)
                            if ids_eliminados:
                                OpcionDepartamentoChatBot.objects.filter(id__in=ids_eliminados).update(status=False)
                                borrador_flujo.marcar_cambio_en_vivo(filtro.id)

                            log(f"Editó un departamento {form.instance}", request, "change", obj=form.instance.id)
                            res_json.append(ok_response)
                        else:
                            raise FormError(form)
                elif action == 'delete':
                    # Soft-delete con cascada manual a TODO lo que cuelgue del
                    # departamento. Necesario porque varios FKs son SET_NULL en
                    # BD (no borran realmente) y la UI filtra por status=True.
                    # Sin esto quedan "huérfanos lógicos": referencias a un
                    # departamento status=False que la UI no muestra pero el
                    # motor del flujo sigue resolviendo.
                    from whatsapp.models import SesionWhatsApp
                    filtro = model.objects.get(pk=int(request.POST['id']))
                    with transaction.atomic():
                        filtro.status = False
                        filtro.save(request)
                        DepartamentoChatBot.todos.filter(borrador_de=filtro).delete()
                        # Nodos del flujo del depto.
                        OpcionDepartamentoChatBot.objects.filter(
                            status=True, departamento=filtro
                        ).update(status=False)
                        # Estado runtime del flujo (en qué nodo quedó cada conversación).
                        EstadoFlujoChatbot.objects.filter(
                            status=True, departamento=filtro
                        ).update(status=False, departamento=None, nodo_actual=None)
                        # Sesiones que tenían este depto como entrada por defecto.
                        SesionWhatsApp.objects.filter(
                            departamento_default=filtro
                        ).update(departamento_default=None)
                        # M2M sesiones ↔ departamentos (la tabla intermedia no
                        # tiene status, hay que limpiar la relación a mano).
                        for sesion in SesionWhatsApp.objects.filter(departamentos=filtro):
                            sesion.departamentos.remove(filtro)
                    log(f"Elimino un departamento {filtro.__str__()}", request, "del", obj=filtro.id)
                    messages.success(request, f"Registro Eliminado")
                    res_json={"error":False}
                elif action == 'generar_con_ia':
                    return _generar_departamento_con_ia(request)
                elif action == 'generar_con_ia_wizard':
                    return _generar_departamento_wizard(request)
                elif action == 'wizard_chat':
                    return _wizard_chat(request)
                elif action == 'wizard_crear':
                    return _wizard_crear(request)
                elif action == 'wizard_actualizar':
                    return _wizard_actualizar(request)
                elif action == 'crear_agente_desde_dpto':
                    from agents_ai.ai_actions.agentes_crm import crear_desde_depto
                    return crear_desde_depto(request)
                elif action == 'explicar_flujo_ia':
                    # Devuelve la explicación cacheada del flujo (o regenera
                    # si el operador pide actualizar). El frontend muestra un
                    # botón "Actualizar" cuando algún nodo cambió desde la
                    # última generación.
                    from agents_ai.ai_actions import IAActionError
                    from agents_ai.ai_actions.dpchatbots_crm import (
                        explicacion_esta_actualizada,
                        explicar_flujo,
                    )
                    from seguridad.models import Configuracion as _Conf
                    from crm.models import PerfilNegocioIA
                    try:
                        dep_id = int(request.POST.get('id') or 0)
                    except (TypeError, ValueError):
                        return JsonResponse({'error': True, 'message': 'ID inválido.'})
                    depto = DepartamentoChatBot.objects.filter(pk=dep_id, status=True).first()
                    if not depto:
                        return JsonResponse({'error': True, 'message': 'Depto no encontrado.'})

                    forzar = request.POST.get('force') == '1'
                    actualizada = explicacion_esta_actualizada(depto)

                    # Si NO forzamos y hay caché válido → devolverlo.
                    if not forzar and depto.explicacion_ia and actualizada:
                        return JsonResponse({
                            'error': False,
                            'cached': True,
                            'actualizada': True,
                            'explicacion': depto.explicacion_ia,
                            'generada_en': depto.explicacion_ia_generada_en.isoformat() if depto.explicacion_ia_generada_en else None,
                        })

                    # Resolver apikey: primero la del Configuracion (token IA del
                    # sistema); si no, la del PerfilNegocioIA del usuario.
                    confi = _Conf.get_instancia()
                    apikey_obj = None
                    from agents_ai.providers.capacidades import solo_chat, token_sistema_chat
                    if getattr(confi, 'ia_features_activas', False):
                        apikey_obj = token_sistema_chat(confi)
                    if not apikey_obj:
                        perfil = PerfilNegocioIA.objects.filter(usuario=request.user).first()
                        if perfil:
                            from crm.models import ApiKeyIA
                            apikey_obj = solo_chat(ApiKeyIA.objects.filter(perfil=perfil, status=True)).first()
                    if not apikey_obj:
                        return JsonResponse({
                            'error': True,
                            'message': 'No hay API key IA configurada (ni en sistema ni en tu perfil).',
                        })

                    try:
                        texto = explicar_flujo(depto=depto, apikey_obj=apikey_obj, usuario=request.user)
                    except IAActionError as ex:
                        return JsonResponse({'error': True, 'message': str(ex)})
                    except Exception as ex:
                        return JsonResponse({'error': True, 'message': f'Error: {ex}'})

                    log(f"Explicación IA regenerada depto {depto.id}", request, "change", obj=depto.id)
                    return JsonResponse({
                        'error': False,
                        'cached': False,
                        'actualizada': True,
                        'explicacion': texto,
                        'generada_en': depto.explicacion_ia_generada_en.isoformat() if depto.explicacion_ia_generada_en else None,
                    })

                elif action == 'regenerar_tools_agente':
                    # Re-corre el conversor nodos→tools sobre un agente
                    # existente. Útil cuando el flujo del depto cambió y el
                    # operador quiere refrescar los tools sin recrear todo.
                    from crm.migrar_nodos_a_tools import migrar_depto_a_tools
                    from crm.models import AgentesIA
                    try:
                        agente_id = int(request.POST.get('agente_id') or 0)
                        dpto_id_t = int(request.POST.get('departamento_id') or 0)
                    except (TypeError, ValueError):
                        return JsonResponse({'error': True, 'message': 'IDs inválidos.'})
                    agente = AgentesIA.objects.filter(pk=agente_id).first()
                    dpto_t = DepartamentoChatBot.objects.filter(pk=dpto_id_t, status=True).first()
                    if not agente or not dpto_t:
                        return JsonResponse({'error': True, 'message': 'Agente o depto no encontrado.'})
                    stats = migrar_depto_a_tools(agente, dpto_t)
                    return JsonResponse({
                        'error': False,
                        'stats': stats,
                        'mensaje': (
                            f"Tools regeneradas: {stats['total']} en total "
                            f"({stats['creadas']} nuevas, {stats['actualizadas']} actualizadas, "
                            f"{stats['omitidas']} nodos omitidos)."
                        ),
                    })
                elif action == 'duplicar_info':
                    return _duplicar_info(request)
                elif action == 'duplicar':
                    return _duplicar_departamento(request)
                elif action == 'guardar_meta':
                    return _guardar_meta(request)
                elif action == 'guardar_opcion':
                    return _en_borrador(_guardar_opcion, request)
                elif action == 'eliminar_opcion':
                    return _en_borrador(_eliminar_opcion, request)
                elif action == 'mover_opcion':
                    return _en_borrador(_mover_opcion, request)
                elif action == 'probar_http':
                    return _en_borrador(_probar_http, request)
                elif action == 'probar_funcion':
                    return _en_borrador(_probar_funcion, request)
                elif action == 'cambiar_activo':
                    return _accion_cambiar_activo(request)
                elif action == 'crear_borrador':
                    return _en_borrador(_accion_crear_borrador, request)
                elif action == 'publicar_borrador':
                    return _en_borrador(_accion_publicar_borrador, request)
                elif action == 'descartar_borrador':
                    return _en_borrador(_accion_descartar_borrador, request)
                elif action == 'probar_borrador':
                    return _en_borrador(_accion_probar_borrador, request)
        except ValueError as ex:
            res_json.append({'error': True, "message": str(ex)})
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            line = sys.exc_info()[-1].tb_lineno
            res_json.append({'error': True, "message": f"{ex} - Line {line}"})
        return JsonResponse(res_json, safe=False)

    elif request.method == 'GET':
        addData(request, data)
        if 'action' in request.GET:
            data["action"] = action = request.GET['action']
            if _acceso_denegado(request, action):
                return _respuesta_sin_acceso_depto(request)
            # full=1 → render full page (extends base.html); modo legacy = JSON modal.
            full_page = request.GET.get('full') == '1'

            if action == 'add':
                try:
                    data["form"] = Formulario()
                    data["endpoints_json"] = json.dumps(list(
                        endpoints_asignables(request.user).filter(status=True).order_by('nombre')
                        .values('id', 'nombre', 'base_url')
                    ))
                    if full_page:
                        from agenda.models import GrupoAgenda
                        data.update({
                            'pagina_completa': True,
                            'titulo_pagina': f'Agregar {data["titulo"]}',
                            'ruta_post': request.path,
                            'filtro': None,
                            'grupos_agenda': grupos_agenda_visibles(request.user).filter(status=True).order_by('nombre'),
                        })
                        return render(request, 'crm/departamento_chatbots/form_pagina.html', data)
                    template = get_template("crm/departamento_chatbots/form.html")
                    return JsonResponse({"result": True, 'data': template.render(data)})
                except Exception as ex:
                    return JsonResponse({"result": False, 'message': str(ex)})

            elif action == 'change':
                try:
                    pk = int(request.GET['id'])
                    filtro = model.objects.get(pk=pk)
                    data["filtro"] = filtro
                    data["form"] = Formulario(instance=filtro)
                    data["opciones_json"] = json.dumps(filtro.obtener_arbol_opciones())
                    data["endpoints_json"] = json.dumps(list(
                        endpoints_asignables(request.user).filter(status=True).order_by('nombre')
                        .values('id', 'nombre', 'base_url')
                    ))
                    if full_page:
                        # Anexa la lista de predecesores del grafo a cada opción del
                        # árbol, así cada card en el listado puede mostrar de qué
                        # nodo(s) viene. Una sola query agrupada por nodo_destino.
                        from collections import defaultdict
                        from agenda.models import GrupoAgenda
                        arbol_plano = _serializar_arbol_opciones(filtro)
                        preds_por_nodo = defaultdict(list)
                        salidas_por_nodo = defaultdict(list)
                        conexiones = (
                            ConexionNodoChatbot.objects
                            .filter(nodo_origen__departamento=filtro, status=True)
                            .select_related('nodo_origen', 'nodo_destino')
                            .order_by('nodo_origen__orden', 'nodo_origen__id', 'orden', 'id')
                        )
                        for c in conexiones:
                            preds_por_nodo[c.nodo_destino_id].append(c)
                            salidas_por_nodo[c.nodo_origen_id].append(c)
                        from .funciones_chatbot import FUNCIONES_REGISTRADAS
                        funciones_metadata = {
                            cod: {k: v for k, v in meta.items() if k != 'callable'}
                            for cod, meta in FUNCIONES_REGISTRADAS.items()
                        }
                        funciones_en_uso = {}
                        for item in arbol_plano:
                            opc = item['opcion']
                            opc.predecesores_grafo = preds_por_nodo.get(opc.id, [])
                            opc.salidas_grafo = salidas_por_nodo.get(opc.id, [])
                            if opc.tipo_nodo == 'funcion':
                                cod = (opc.config or {}).get('funcion_codigo') or ''
                                opc.funcion_meta = funciones_metadata.get(cod)
                                if cod:
                                    meta_fn = funciones_metadata.get(cod) or {}
                                    funciones_en_uso[cod] = meta_fn.get('descripcion') or cod
                        funciones_en_uso = [
                            {'codigo': cod, 'descripcion': desc}
                            for cod, desc in sorted(funciones_en_uso.items())
                        ]
                        data.update({
                            'funciones_en_uso': funciones_en_uso,
                            'pagina_completa': True,
                            'titulo_pagina': f'Editar {filtro}',
                            'ruta_post': request.path,
                            'arbol_plano': arbol_plano,
                            'arbol_anidado': _serializar_arbol_anidado(filtro),
                            'tipos_nodo_choices': OpcionDepartamentoChatBot.TIPOS_NODO,
                            'validaciones_choices': OpcionDepartamentoChatBot.VALIDACIONES,
                            'endpoints_disponibles': endpoints_asignables(request.user).filter(status=True).order_by('nombre'),
                            'funciones_metadata': funciones_metadata,
                            'grupos_agenda': grupos_agenda_visibles(request.user).filter(status=True).order_by('nombre'),
                            'reset_triggers_text': '\n'.join(filtro.get_reset_triggers()),
                        })
                        return render(request, 'crm/departamento_chatbots/form_pagina.html', data)
                    template = get_template("crm/departamento_chatbots/form.html")
                    return JsonResponse({"result": True, 'data': template.render(data)})
                except Exception as ex:
                    return JsonResponse({"result": False, 'message': str(ex)})

            elif action == 'editor':
                # Editor visual de flujo (canvas Drawflow), full-page.
                marca_borradores = _incluir_borradores_flujo.set(True)
                try:
                    real, copia = _real_y_copia(request, request.GET.get('id'))
                    if not real:
                        return redirect(request.path)
                    filtro = copia or real
                    canvas = _serializar_para_canvas(filtro)
                    marcas = borrador_flujo.marcas_por_nodo(copia) if copia else {}
                    for nodo in canvas.get('nodos', []):
                        nodo['cambio'] = marcas.get(nodo['id'], '')
                    canvas['borrador'] = {
                        'activo': bool(copia),
                        'cambios': len(marcas),
                        'guardado': copia.fecha_modificacion.strftime('%H:%M') if copia and copia.fecha_modificacion else '',
                    }
                    data["filtro"] = filtro
                    data["depto_real"] = real
                    data["borrador"] = canvas['borrador']
                    data["canvas_data"] = canvas
                    return render(request, 'crm/departamento_chatbots/editor_canvas.html', data)
                except Exception as ex:
                    return JsonResponse({'result': False, 'message': str(ex)})
                finally:
                    _incluir_borradores_flujo.reset(marca_borradores)

            elif action == 'diagrama':
                # Vista legacy de solo-lectura: redirige al nuevo editor visual.
                try:
                    pk = int(request.GET['id'])
                    return redirect(f'{request.path}?action=editor&id={pk}')
                except Exception as ex:
                    return JsonResponse({'result': False, 'message': str(ex)})

            elif action == 'preview':
                # Simulador WhatsApp-like del flujo. Renderiza pagina full con
                # arbol serializado en JSON para que el JS del cliente lo recorra.
                try:
                    pk = int(request.GET['id'])
                    filtro = model.objects.get(pk=pk)
                    data["filtro"] = filtro
                    data["preview_json"] = json.dumps(_serializar_para_preview(filtro), ensure_ascii=False)
                    return render(request, 'crm/departamento_chatbots/preview.html', data)
                except Exception as ex:
                    return JsonResponse({'result': False, 'message': str(ex)})

            elif action == 'impacto_activo':
                return _accion_impacto_activo(request)

            elif action == 'resumen_borrador':
                return _en_borrador(_accion_resumen_borrador, request)

            elif action == 'funciones_disponibles':
                # Devuelve la lista de funciones registradas con su metadata.
                # Lo consume el modal "Funciones disponibles" del editor.
                try:
                    from .funciones_chatbot import listar_metadata
                    return JsonResponse({
                        'result': True,
                        'funciones': listar_metadata(),
                    })
                except Exception as ex:
                    return JsonResponse({'result': False, 'message': str(ex)})

            elif action == 'historial_movimientos':
                # Timeline de drag-drop confirmados. Pagina por `fecha_registro` desc.
                try:
                    from .models import HistorialMovimientoNodo
                    pk = int(request.GET['id'])
                    filtro = model.objects.get(pk=pk)
                    qs = (HistorialMovimientoNodo.objects
                          .filter(departamento=filtro, status=True)
                          .select_related('nodo', 'padre_anterior', 'padre_nuevo', 'usuario_creacion')
                          .order_by('-fecha_registro', '-id'))
                    data.update({
                        'titulo': f'Historial de movimientos · {filtro.nombre}',
                        'descripcion': 'Auditoría de cambios de orden y padre de nodos del flujo.',
                        'filtro': filtro,
                        'movimientos': qs[:200],  # tope razonable para evitar render gigante
                        'total_movimientos': qs.count(),
                    })
                    return render(request, 'crm/departamento_chatbots/historial_movimientos.html', data)
                except Exception as ex:
                    return JsonResponse({'result': False, 'message': str(ex)})

            elif action == 'exportar_meta_payload':
                # Devuelve el JSON Meta Cloud API (interactive button/list) construido
                # desde el saludo del depto + sus opciones raíz/primeras hijas.
                try:
                    dep_id = int(request.GET.get('id') or 0)
                    filtro = model.objects.filter(pk=dep_id, status=True).first()
                    if not filtro:
                        return JsonResponse({'result': False, 'message': 'Departamento no encontrado'})
                    payload = _build_meta_payload(filtro)
                    return JsonResponse({'result': True, 'payload': payload})
                except Exception as ex:
                    return JsonResponse({'result': False, 'message': str(ex)})

            elif action == 'exportar_flujo_json':
                # Devuelve el snapshot COMPLETO del flujo: depto + nodos +
                # conexiones + endpoints/credenciales referenciados. Sirve
                # para auditar configuración, exportar/importar entre
                # ambientes, y como "ficha técnica" del bot.
                try:
                    dep_id = int(request.GET.get('id') or 0)
                    filtro = model.objects.filter(pk=dep_id, status=True).first()
                    if not filtro:
                        return JsonResponse({'result': False, 'message': 'Departamento no encontrado'})
                    payload = _exportar_flujo_completo(filtro)
                    return JsonResponse({'result': True, 'data': payload})
                except Exception as ex:
                    return JsonResponse({'result': False, 'message': str(ex)})

            elif action == 'editar_opcion':
                # Devuelve HTML del form de un nodo (modal en form_pagina).
                marca_borradores = _incluir_borradores_flujo.set(True)
                try:
                    op_id = int(request.GET.get('id') or 0)
                    parent_id = int(request.GET.get('parent_id') or 0)
                    dep_id = int(request.GET.get('departamento_id') or 0)
                    from .funciones_chatbot import FUNCIONES_REGISTRADAS
                    contexto = {
                        'tipos_nodo_choices': OpcionDepartamentoChatBot.TIPOS_NODO,
                        'validaciones_choices': OpcionDepartamentoChatBot.VALIDACIONES,
                        'endpoints_disponibles': endpoints_asignables(request.user).filter(status=True).order_by('nombre'),
                        # El enlace al admin de Django solo sirve al superusuario (auditoría M4).
                        'es_superusuario': request.user.is_superuser,
                        'funciones_metadata': {
                            cod: {k: v for k, v in meta.items() if k != 'callable'}
                            for cod, meta in FUNCIONES_REGISTRADAS.items()
                        },
                    }
                    if op_id:
                        opcion = OpcionDepartamentoChatBot.objects.filter(pk=op_id, status=True).first()
                        if not opcion:
                            return JsonResponse({'result': False, 'message': 'Nodo no encontrado'})
                        cfg = opcion.config or {}
                        # Padres posibles: nodos del mismo depto excluyendo self
                        # y todo el sub-árbol (anti-ciclo).
                        descendientes_ids = set()
                        pendientes = [opcion]
                        while pendientes:
                            n = pendientes.pop()
                            descendientes_ids.add(n.pk)
                            for h in n.subopciones.filter(status=True):
                                pendientes.append(h)
                        padres_disponibles = OpcionDepartamentoChatBot.objects.filter(
                            departamento=opcion.departamento, status=True,
                        ).exclude(pk__in=descendientes_ids).order_by('orden', 'nombre')
                        predecesores_grafo = (
                            ConexionNodoChatbot.objects
                            .filter(nodo_destino=opcion, status=True)
                            .select_related('nodo_origen')
                            .order_by('nodo_origen__orden', 'nodo_origen__nombre')
                        )
                        # Salidas del grafo (editable): conexiones que parten
                        # de este nodo hacia otros. El form permite agregar /
                        # editar / borrar; al guardar, se reescriben.
                        salidas_grafo = (
                            ConexionNodoChatbot.objects
                            .filter(nodo_origen=opcion, status=True)
                            .select_related('nodo_destino')
                            .order_by('orden', 'id')
                        )
                        # Catálogo de nodos del depto para el dropdown de destino.
                        nodos_destino_disponibles = (
                            OpcionDepartamentoChatBot.objects
                            .filter(departamento=opcion.departamento, status=True)
                            .order_by('orden', 'nombre')
                        )
                        contexto.update({
                            'opcion': opcion,
                            'es_nuevo': False,
                            'departamento_id': opcion.departamento_id,
                            'parent_id': opcion.opcion_padre_id or 0,
                            'padres_disponibles': padres_disponibles,
                            'predecesores_grafo': predecesores_grafo,
                            'salidas_grafo': salidas_grafo,
                            'nodos_destino_disponibles': nodos_destino_disponibles,
                            'config_json_str': json.dumps(cfg, indent=2, ensure_ascii=False),
                            # Sub-piezas serializadas para los inputs específicos del form HTTP.
                            'http_query_json_str':   json.dumps(cfg.get('query') or {}, indent=2, ensure_ascii=False) if cfg.get('query') else '',
                            'http_body_json_str':    json.dumps(cfg.get('body') or {}, indent=2, ensure_ascii=False) if cfg.get('body') else '',
                            'http_headers_json_str': json.dumps(cfg.get('headers') or {}, indent=2, ensure_ascii=False) if cfg.get('headers') else '',
                            'http_extraer_json_str': json.dumps(cfg.get('extraer') or [], indent=2, ensure_ascii=False) if cfg.get('extraer') else '',
                            # Condicional / set_variable: JSON serializado para el textarea.
                            'cond_condiciones_json_str':    json.dumps(cfg.get('condiciones') or [], indent=2, ensure_ascii=False) if cfg.get('condiciones') else '',
                            'setvar_asignaciones_json_str': json.dumps(cfg.get('asignaciones') or [], indent=2, ensure_ascii=False) if cfg.get('asignaciones') else '',
                            # Función interna (tipo nodo `funcion`): body+extraer JSON.
                            'funcion_body_json_str':    json.dumps(cfg.get('body') or {}, indent=2, ensure_ascii=False) if cfg.get('body') else '',
                            'funcion_extraer_json_str': json.dumps(cfg.get('extraer') or [], indent=2, ensure_ascii=False) if cfg.get('extraer') else '',
                        })
                    else:
                        padres_disponibles = OpcionDepartamentoChatBot.objects.filter(
                            departamento_id=dep_id, status=True,
                        ).order_by('orden', 'nombre')
                        contexto.update({
                            'opcion': None,
                            'es_nuevo': True,
                            'departamento_id': dep_id,
                            'parent_id': parent_id,
                            'padres_disponibles': padres_disponibles,
                            'salidas_grafo': [],
                            'nodos_destino_disponibles': padres_disponibles,
                            'config_json_str': '{}',
                            'http_query_json_str': '',
                            'http_body_json_str': '',
                            'http_headers_json_str': '',
                            'http_extraer_json_str': '',
                            'cond_condiciones_json_str': '',
                            'setvar_asignaciones_json_str': '',
                            'funcion_body_json_str': '',
                            'funcion_extraer_json_str': '',
                        })
                    from .funciones_departamento_chatbot import opciones_cola
                    depto_form = (contexto['opcion'].departamento if contexto.get('opcion')
                                  else DepartamentoChatBot.objects.filter(pk=contexto.get('departamento_id') or 0).first())
                    if depto_form:
                        cola_asesores, cola_departamentos = opciones_cola(depto_form)
                        cfg_cola = (contexto['opcion'].config or {}) if contexto.get('opcion') else {}
                        contexto.update({
                            'cola_asesores': cola_asesores,
                            'cola_departamentos': cola_departamentos,
                            'cola_destino': cfg_cola.get('destino') or 'cuenta',
                            'cola_asesores_elegidos': [int(a) for a in (cfg_cola.get('asesores') or []) if str(a).isdigit()],
                            'cola_departamento_elegido': cfg_cola.get('departamento_id') or 0,
                        })
                    template = get_template('crm/departamento_chatbots/_form_opcion.html')
                    return JsonResponse({'result': True, 'data': template.render(contexto)})
                except Exception as ex:
                    return JsonResponse({'result': False, 'message': str(ex)})
                finally:
                    _incluir_borradores_flujo.reset(marca_borradores)

            elif action == 'ficha_opcion':
                # Devuelve la ficha read-only de un nodo: TODOS los campos
                # registrados (modelo + config dinámico + endpoint + conexiones
                # entrantes/salientes + auditoría). El front la muestra en
                # un modal aparte del modal de edición.
                marca_borradores = _incluir_borradores_flujo.set(True)
                try:
                    op_id = int(request.GET.get('id') or 0)
                    opcion = (
                        OpcionDepartamentoChatBot.objects
                        .select_related('endpoint', 'endpoint__credencial', 'opcion_padre',
                                        'usuario_creacion', 'usuario_modificacion')
                        .filter(pk=op_id, status=True).first()
                    )
                    if not opcion:
                        return JsonResponse({'result': False, 'message': 'Nodo no encontrado'})
                    cfg = opcion.config or {}
                    salidas = (
                        ConexionNodoChatbot.objects
                        .filter(nodo_origen=opcion, status=True)
                        .select_related('nodo_destino')
                        .order_by('orden', 'id')
                    )
                    entradas = (
                        ConexionNodoChatbot.objects
                        .filter(nodo_destino=opcion, status=True)
                        .select_related('nodo_origen')
                        .order_by('orden', 'id')
                    )
                    funcion_meta = None
                    if opcion.tipo_nodo == 'funcion':
                        from .funciones_chatbot import FUNCIONES_REGISTRADAS
                        cod = (cfg.get('funcion_codigo') or '').strip()
                        meta = FUNCIONES_REGISTRADAS.get(cod)
                        if meta:
                            funcion_meta = {k: v for k, v in meta.items() if k != 'callable'}
                    contexto = {
                        'opcion': opcion,
                        'cfg': cfg,
                        'config_json_str': json.dumps(cfg, indent=2, ensure_ascii=False),
                        'salidas': salidas,
                        'entradas': entradas,
                        'funcion_meta': funcion_meta,
                    }
                    template = get_template('crm/departamento_chatbots/_ficha_opcion.html')
                    return JsonResponse({'result': True, 'data': template.render(contexto)})
                except Exception as ex:
                    return JsonResponse({'result': False, 'message': str(ex)})
                finally:
                    _incluir_borradores_flujo.reset(marca_borradores)

            elif action == 'ver':
                pk = int(request.GET['id'])
                filtro = model.objects.get(pk=pk)
                data["pk"] = pk
                data["form"] = Formulario(instance=filtro, ver=True)
                return render(request, 'crm/departamento_chatbots/form.html', data)

            elif action == 'wizard_cargar_borrador':
                return _wizard_cargar_borrador(request)

        criterio, filtros, url_vars = request.GET.get('criterio', '').strip(), Q(status=True), ''
        if criterio:
            filtros = filtros & (Q(nombre__icontains=criterio))
            data["criterio"] = criterio
            url_vars += '&criterio=' + criterio
        # Contadores anexados a cada card (nodos, conexiones, usuarios). Una
        # sola query con annotate; los conditional Count filtran status=True
        # para no contar soft-deleted.
        from django.db.models import Count
        listado = departamentos_visibles(request.user).filter(filtros).select_related('grupo_agenda').annotate(
            count_nodos=Count(
                'opciondepartamentochatbot',
                filter=Q(opciondepartamentochatbot__status=True),
                distinct=True,
            ),
            count_conexiones=Count(
                'opciondepartamentochatbot__salidas',
                filter=Q(opciondepartamentochatbot__status=True,
                         opciondepartamentochatbot__salidas__status=True),
                distinct=True,
            ),
        )
        data["list_count"] = listado.count()
        data["url_vars"] = url_vars
        paginador(request, listado.order_by('nombre'), 20, data, url_vars)

        # Para el botón "Probar" de cada card resolvemos UNA sesión WhatsApp
        # asociada al depto (M2M `departamentos` o como `departamento_default`).
        # Si no hay, el botón queda deshabilitado en la card.
        from whatsapp.models import SesionWhatsApp
        from core.funciones import get_encrypt
        deptos_ids = [d.id for d in data.get('listado', [])]
        sesiones_por_depto = {}
        if deptos_ids:
            for sesion in SesionWhatsApp.objects.filter(
                    Q(departamentos__id__in=deptos_ids) | Q(departamento_default_id__in=deptos_ids),
                    status=True,
            ).prefetch_related('departamentos').only('id', 'departamento_default_id'):
                # Una sesión puede cubrir varios deptos; mapeamos para todos.
                ids_relacionados = set(
                    sesion.departamentos.filter(id__in=deptos_ids).values_list('id', flat=True)
                )
                if sesion.departamento_default_id in deptos_ids:
                    ids_relacionados.add(sesion.departamento_default_id)
                for dep_id in ids_relacionados:
                    sesiones_por_depto.setdefault(dep_id, sesion.id)
        # Anexar palabras_clave_count y sesion_prueba_enc a cada item del listado.
        for item in data.get('listado', []):
            item.count_palabras = len(item.get_palabras_clave())
            sesion_id = sesiones_por_depto.get(item.id)
            if sesion_id:
                ok, enc = get_encrypt(sesion_id)
                item.sesion_prueba_enc = enc if ok else ''
            else:
                item.sesion_prueba_enc = ''

        # Flag para mostrar/esconder el botón "Crear con IA". Solo activo si
        # Configuracion tiene token_ia cargado Y el switch ia_features_activas=True.
        from seguridad.models import Configuracion
        _confi = Configuracion.get_instancia()
        from agents_ai.providers.capacidades import token_sistema_chat
        data["ia_disponible"] = bool(
            _confi and _confi.pk
            and getattr(_confi, 'ia_features_activas', False)
            and token_sistema_chat(_confi)
        )

        # API Keys del usuario para el modal "Generar Agente IA desde depto".
        # Si no hay perfil o no hay keys, el modal muestra un aviso amable.
        from .models import ApiKeyIA, PerfilNegocioIA
        _perfil = PerfilNegocioIA.objects.filter(usuario=request.user).first()
        if _perfil:
            from agents_ai.providers.capacidades import solo_chat
            data["apikeys_ia"] = list(
                solo_chat(ApiKeyIA.objects.filter(perfil=_perfil, status=True))
                .order_by('alias').values('id', 'alias', 'proveedor', 'modelo')
            )
            data["tiene_perfil_ia"] = True
        else:
            data["apikeys_ia"] = []
            data["tiene_perfil_ia"] = False
        # La lista es la pestaña «Menús del chat» de Automatizaciones (lote 1 del Asistente); el lienzo sigue aquí.
        data["titulo"] = 'Automatizaciones'
        data["descripcion"] = 'Menús del chat y reglas que trabajan solas'
        data["pestanas"] = pestanas_automatizaciones(request.user, 'menus')
        data["pestanas_titulo"] = 'Automatizaciones'
        return render(request, 'crm/departamento_chatbots/view.html', data)
