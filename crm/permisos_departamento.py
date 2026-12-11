"""Alcance de acceso a departamentos chatbot (flujos) por usuario.

`DepartamentoChatBot` no tiene empresa ni dueño explícito. Hasta que exista
el modelo Empresa (ver `.ai/docs/estudio_gohighlevel.md`), un usuario que no
es superusuario solo ve y edita los departamentos que:

- creó él o alguien de su equipo (`usuario_creacion`), o
- están ligados (M2M `departamentos` o `departamento_default`) a una sesión
  donde es dueño o miembro (`PerfilSesionWhatsApp`).

El superusuario en el perfil Administrador (`ve_todo`) ve todo. Se incluyen sesiones pausadas (`activo=False`) para
que pausar una sesión no le quite al dueño el acceso a sus flujos.
"""
from django.db.models import Q


def _es_superusuario(usuario):
    from whatsapp.permisos_sesion import ve_todo
    return ve_todo(usuario)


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


def dueno_de(usuario):
    """Id del dueño de la organización del usuario (`crm.tema_resolucion.calcular_dueno`)."""
    from crm.tema_resolucion import calcular_dueno
    return calcular_dueno(usuario.pk)


def endpoints_visibles(usuario):
    """Endpoints API de la organización del usuario (dueño = `calcular_dueno`). El superusuario en el perfil Administrador ve todos. Los de
    plataforma (sin dueño) no se listan ni se editan desde un cliente."""
    from .models import EndpointApiChatbot
    if _es_superusuario(usuario):
        return EndpointApiChatbot.objects.all()
    return EndpointApiChatbot.objects.filter(usuario_id=dueno_de(usuario))


def credenciales_visibles(usuario):
    """Credenciales API de la organización del usuario; el superusuario en el perfil Administrador ve todas."""
    from .models import CredencialApiChatbot
    if _es_superusuario(usuario):
        return CredencialApiChatbot.objects.all()
    return CredencialApiChatbot.objects.filter(usuario_id=dueno_de(usuario))


def endpoints_asignables(usuario):
    """Endpoints que el usuario puede poner en un nodo: los de su organización y los de plataforma que ya están en
    nodos de sus flujos (así editar un flujo no le quita el endpoint que le puso el administrador)."""
    from .models import EndpointApiChatbot, OpcionDepartamentoChatBot
    if _es_superusuario(usuario):
        return EndpointApiChatbot.objects.all()
    en_uso = OpcionDepartamentoChatBot.todos.filter(
        departamento__in=departamentos_visibles(usuario), endpoint__usuario__isnull=True,
    ).values('endpoint_id')
    return EndpointApiChatbot.objects.filter(Q(usuario_id=dueno_de(usuario)) | Q(pk__in=en_uso))


def endpoint_permitido(endpoint, dueno_id):
    """True si el flujo de la organización `dueno_id` puede usar `endpoint` al ejecutarse: el suyo o uno de plataforma."""
    return endpoint is not None and endpoint.usuario_id in (None, dueno_id)


def endpoints_visibles_request():
    """`endpoints_asignables` del usuario de la petición actual; sin petición, todos.

    Para código sin `request` (p. ej. `sincronizar_opciones`, que procesa el
    árbol JSON del flujo y no pasa por el guard de parámetros).
    """
    from core.custom_middleware import get_current_request
    from .models import EndpointApiChatbot
    req = get_current_request()
    usuario = getattr(req, 'user', None) if req is not None else None
    if usuario is None or not getattr(usuario, 'is_authenticated', False):
        return EndpointApiChatbot.objects.all()
    return endpoints_asignables(usuario)


def equipo_exclusivo_del_dueno(dueno_id):
    """Ids del dueño y de los miembros activos de sus cuentas que NO atienden cuentas de otro dueño. Un miembro
    compartido entre dos dueños (un CM en las cuentas de A y de B) queda fuera: lo que crea o lo que tiene a su cargo
    no puede decidir a qué organización pertenece un dato."""
    from automatizacion.motor import equipo_del_dueno
    from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
    equipo = equipo_del_dueno(dueno_id)
    compartidos = set(
        PerfilSesionWhatsApp.objects.filter(status=True, sesion__status=True, usuario_id__in=equipo)
        .exclude(sesion__usuario_id=dueno_id).values_list('usuario_id', flat=True)
    )
    compartidos.update(
        SesionWhatsApp.objects.filter(status=True, usuario_id__in=equipo).exclude(usuario_id=dueno_id)
        .values_list('usuario_id', flat=True)
    )
    return (set(equipo) - compartidos) | {dueno_id}


def grupos_agenda_visibles(usuario):
    """Grupos de agenda de la organización del usuario: ligados a una cuenta de su dueño (`dueno_de`; el grupo que el
    administrador le armó y le conectó), o creados o a cargo de alguien de su equipo exclusivo
    (`equipo_exclusivo_del_dueno`: nunca un miembro compartido con otro dueño). El Administrador de la plataforma
    en el perfil Administrador (`permisos_sesion.alcance_de_plataforma`) ve todos. Es el alcance de Configuración de
    agenda y Citas."""
    from agenda.models import GrupoAgenda
    from whatsapp.permisos_sesion import alcance_de_plataforma
    if alcance_de_plataforma(usuario):
        return GrupoAgenda.objects.all()
    if not getattr(usuario, 'is_authenticated', False):
        return GrupoAgenda.objects.none()
    dueno_id = dueno_de(usuario)
    equipo = equipo_exclusivo_del_dueno(dueno_id)
    ids = GrupoAgenda.objects.filter(
        Q(usuario_creacion_id__in=equipo) | Q(responsable_id__in=equipo)
        | Q(sesiones__usuario_id=dueno_id, sesiones__status=True)
    ).values('pk')
    return GrupoAgenda.objects.filter(pk__in=ids)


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
    if endpoints and endpoints_asignables(usuario).filter(pk__in=endpoints).count() != len(endpoints):
        return True

    grupos = _ids_enteros(_valores(['grupo_agenda_id']))
    if grupos and grupos_agenda_visibles(usuario).filter(pk__in=grupos).count() != len(grupos):
        return True

    return False
