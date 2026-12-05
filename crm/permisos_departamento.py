"""Alcance de acceso a departamentos chatbot (flujos) por usuario.

`DepartamentoChatBot` no tiene empresa ni dueño explícito. Hasta que exista
el modelo Empresa (ver `.ai/docs/estudio_gohighlevel.md`), un usuario que no
es superusuario solo ve y edita los departamentos que:

- creó él o alguien de su equipo (`usuario_creacion`), o
- están ligados (M2M `departamentos` o `departamento_default`) a una sesión
  donde es dueño o miembro (`PerfilSesionWhatsApp`).

El superusuario ve todo. Se incluyen sesiones pausadas (`activo=False`) para
que pausar una sesión no le quite al dueño el acceso a sus flujos.
"""
from django.db.models import Q


def _es_superusuario(usuario):
    return bool(getattr(usuario, 'is_superuser', False))


def _sesiones_del_usuario(usuario):
    from whatsapp.models import SesionWhatsApp
    return SesionWhatsApp.objects.filter(status=True).filter(
        Q(usuario=usuario)
        | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True)
    ).values('pk')


def departamentos_visibles(usuario):
    """Queryset de `DepartamentoChatBot` que el usuario puede ver/editar.

    Usa `pk__in` con subconsulta (no joins directos) para que los `annotate`
    con `Count` del listado no se multipliquen.
    """
    from .models import DepartamentoChatBot
    if _es_superusuario(usuario):
        return DepartamentoChatBot.objects.all()
    from whatsapp.permisos_sesion import companeros_de_equipo
    sesiones = _sesiones_del_usuario(usuario)
    ids = DepartamentoChatBot.objects.filter(
        Q(usuario_creacion_id__in=companeros_de_equipo(usuario))
        | Q(sesionwhatsapp__in=sesiones)
        | Q(sesiones_default__in=sesiones),
        borrador_de__isnull=True,
    ).values('pk')
    return DepartamentoChatBot.objects.filter(Q(pk__in=ids) | Q(borrador_de__in=ids))


def endpoints_visibles(usuario):
    """Endpoints API del equipo, más los de plataforma (creados por superusuario o sin creador)."""
    from .models import EndpointApiChatbot
    if _es_superusuario(usuario):
        return EndpointApiChatbot.objects.all()
    from whatsapp.permisos_sesion import companeros_de_equipo
    return EndpointApiChatbot.objects.filter(
        Q(usuario_creacion_id__in=companeros_de_equipo(usuario))
        | Q(usuario_creacion__isnull=True)
        | Q(usuario_creacion__is_superuser=True)
    )


def endpoints_visibles_request():
    """`endpoints_visibles` del usuario de la petición actual; sin petición, todos.

    Para código sin `request` (p. ej. `sincronizar_opciones`, que procesa el
    árbol JSON del flujo y no pasa por el guard de parámetros).
    """
    from core.custom_middleware import get_current_request
    from .models import EndpointApiChatbot
    req = get_current_request()
    usuario = getattr(req, 'user', None) if req is not None else None
    if usuario is None or not getattr(usuario, 'is_authenticated', False):
        return EndpointApiChatbot.objects.all()
    return endpoints_visibles(usuario)


def grupos_agenda_visibles(usuario):
    """Grupos de agenda creados por el equipo o con responsable del equipo."""
    from agenda.models import GrupoAgenda
    if _es_superusuario(usuario):
        return GrupoAgenda.objects.all()
    from whatsapp.permisos_sesion import companeros_de_equipo
    equipo = companeros_de_equipo(usuario)
    return GrupoAgenda.objects.filter(
        Q(usuario_creacion_id__in=equipo) | Q(responsable_id__in=equipo)
    )


# Acciones donde el parámetro `id` es un NODO (OpcionDepartamentoChatBot) y no
# un departamento.
ACCIONES_ID_ES_NODO = frozenset({'editar_opcion', 'ficha_opcion'})
PARAMS_DEPARTAMENTO = ('id', 'pk', 'departamento_id')
PARAMS_NODO = ('opcion_id', 'parent_id')
PARAMS_ENDPOINT = ('endpoint_id', 'http_endpoint_id', 'endpoint')


def _ids_enteros(valores):
    ids = set()
    for v in valores:
        try:
            n = int(v)
        except (TypeError, ValueError):
            continue
        if n > 0:
            ids.add(n)
    return ids


def acceso_denegado_departamento(request, action):
    """True si la petición referencia un departamento, nodo o agente IA ajeno.

    Se llama una sola vez al entrar a la vista, antes de despachar la acción,
    para cubrir también los handlers de `funciones_departamento_chatbot.py`.
    """
    usuario = request.user
    if _es_superusuario(usuario):
        return False

    # En POST se revisan también los parámetros de la URL: algunos handlers
    # leen `request.POST.get('id') or request.GET.get('id')`.
    fuentes = [request.POST, request.GET] if request.method == 'POST' else [request.GET]
    id_es_nodo = action in ACCIONES_ID_ES_NODO

    claves_depto = [k for k in PARAMS_DEPARTAMENTO if not (id_es_nodo and k == 'id')]
    claves_nodo = list(PARAMS_NODO) + (['id'] if id_es_nodo else [])

    def _valores(claves):
        return [f.get(k) for f in fuentes for k in claves]

    deptos = _ids_enteros(_valores(claves_depto))
    nodos = _ids_enteros(_valores(claves_nodo))

    visibles = departamentos_visibles(usuario)
    if deptos and visibles.filter(pk__in=deptos).count() != len(deptos):
        return True

    if nodos:
        from .models import OpcionDepartamentoChatBot
        nodos_ok = OpcionDepartamentoChatBot.objects.filter(
            pk__in=nodos, departamento__in=visibles,
        ).count()
        if nodos_ok != len(nodos):
            return True

    agentes = _ids_enteros(_valores(['agente_id']))
    if agentes:
        from .models import AgentesIA
        if AgentesIA.objects.filter(pk__in=agentes, perfil__usuario=usuario).count() != len(agentes):
            return True

    endpoints = _ids_enteros(_valores(PARAMS_ENDPOINT))
    if endpoints and endpoints_visibles(usuario).filter(pk__in=endpoints).count() != len(endpoints):
        return True

    grupos = _ids_enteros(_valores(['grupo_agenda_id']))
    if grupos and grupos_agenda_visibles(usuario).filter(pk__in=grupos).count() != len(grupos):
        return True

    return False
