from django.db.models import Q

from .models import SesionWhatsApp


# ── Perfil activo y alcance de datos ─────────────────────────────────────────
# Regla del dueño (10-dic-2026): en el perfil Normal (cliente) cada usuario, también el superusuario o un Administrador
# de la plataforma, ve solo lo de su usuario: las cuentas de las que es dueño o miembro activo y lo que cuelga de ellas.
# Ver todas las cuentas es del perfil Administrador. Los helpers reciben `usuario`, no `request`: el perfil se lee de la
# marca que deja `marcar_perfil` (sockets) o de la petición en curso (`core.custom_middleware.get_current_request`) si es
# de ese mismo usuario. Sin petición ni marca (crons, consola, pruebas sin petición) el perfil es None y se conserva el
# comportamiento anterior: los procesos de fondo no tienen un perfil y deben seguir viendo todo lo que procesan.

ATRIBUTO_PERFIL = '_fc_perfil'


def perfil_de_usuario(usuario):
    """Perfil activo de `usuario` ('cliente' o 'administrativo'), o None si no hay petición ni marca de ese usuario."""
    marcado = getattr(usuario, ATRIBUTO_PERFIL, None)
    if marcado:
        return marcado
    from core.custom_middleware import get_current_request
    request = get_current_request()
    actual = getattr(request, 'user', None) if request is not None else None
    if actual is None or not getattr(actual, 'is_authenticated', False):
        return None
    if actual.pk != getattr(usuario, 'pk', None):
        return None
    from seguridad.perfiles import perfil_activo
    return perfil_activo(request)


def marcar_perfil(usuario, perfil):
    """Fija el perfil de `usuario` para el código sin petición HTTP (consumidores de WebSocket). Un perfil que el usuario
    no tiene queda como cliente."""
    from seguridad.perfiles import CLIENTE, perfiles_de
    setattr(usuario, ATRIBUTO_PERFIL, perfil if perfil in perfiles_de(usuario) else CLIENTE)
    return usuario


def marcar_perfil_de_sesion(usuario, sesion_web):
    """`marcar_perfil` con el perfil guardado en la sesión web (`scope['session']` de un socket)."""
    from seguridad.perfiles import CLAVE_SESION
    perfil = sesion_web.get(CLAVE_SESION) if sesion_web is not None else None
    return marcar_perfil(usuario, perfil)


def ve_todo(usuario):
    """True si `usuario` ve las cuentas y los datos de todos los clientes: superusuario fuera del perfil Normal. Es el
    único atajo de alcance para el superusuario; en el perfil Normal se le aplican las reglas de cualquier usuario."""
    if not getattr(usuario, 'is_superuser', False):
        return False
    from seguridad.perfiles import CLIENTE
    return perfil_de_usuario(usuario) != CLIENTE


def alcance_de_plataforma(usuario):
    """`ve_todo` para los alcances que abre todo Administrador de la plataforma (superusuario o grupo Administrador):
    agenda y citas. En el perfil Normal, False."""
    from seguridad.perfiles import CLIENTE, es_administrador_plataforma
    return es_administrador_plataforma(usuario) and perfil_de_usuario(usuario) != CLIENTE


def sesiones_visibles(usuario):
    qs = SesionWhatsApp.objects.filter(status=True, activo=True)
    return qs.filter(
        Q(usuario=usuario)
        | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True)
    ).distinct()


def sesiones_visibles_activas(usuario):
    return sesiones_visibles(usuario)


def sesiones_vista_completa(usuario):
    qs = SesionWhatsApp.objects.filter(status=True, activo=True)
    if ve_todo(usuario):
        return qs
    return qs.filter(
        Q(usuario=usuario)
        | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True,
            perfilsesionwhatsapp__rol='supervisor')
    ).distinct()


def rol_en_sesion(usuario, sesion):
    if ve_todo(usuario):
        return 'superuser'
    if not sesion:
        return None
    return sesion.rol_de_usuario(usuario)


def es_vista_completa(usuario, sesion):
    return rol_en_sesion(usuario, sesion) in ('superuser', 'supervisor')


def puede_asignar_masivo(usuario, sesion):
    """Permiso por sesión para repartir de golpe las conversaciones sin asesor.

    No basta con ser supervisor: el perfil de la sesión debe tener marcado
    `puede_asignar_masivo_asesores`. Con `ve_todo` (superusuario en el perfil Administrador) siempre puede.
    """
    if ve_todo(usuario):
        return True
    if not sesion:
        return False
    from .models import PerfilSesionWhatsApp
    return PerfilSesionWhatsApp.objects.filter(
        sesion=sesion, usuario=usuario, status=True,
        puede_asignar_masivo_asesores=True,
    ).exists()


def filtro_conversaciones_por_rol(usuario, sesion):
    rol = rol_en_sesion(usuario, sesion)
    if rol in ('superuser', 'supervisor'):
        return Q()
    if rol == 'asesor':
        return Q(asignado_a=usuario) | Q(asignado_a__isnull=True)
    return Q(pk__in=[])


def puede_ver_conversacion(usuario, conv):
    sesion = getattr(conv, 'sesion', None)
    if sesion is not None and not sesion.status:
        return False
    if ve_todo(usuario):
        return True
    rol = rol_en_sesion(usuario, sesion)
    if rol == 'supervisor':
        return True
    if rol == 'asesor':
        return conv.asignado_a_id == usuario.id or conv.asignado_a_id is None
    return False


def sesiones_de_asesor(usuario):
    """Sesiones visibles donde el usuario participa con un perfil activo de asesor."""
    return sesiones_visibles(usuario).filter(
        perfilsesionwhatsapp__usuario=usuario,
        perfilsesionwhatsapp__status=True,
        perfilsesionwhatsapp__rol='asesor',
    )


def filtro_conversaciones_visibles(usuario):
    """Q de las conversaciones que el usuario ve en TODAS sus sesiones, según su rol en cada una.

    Equivale a juntar `filtro_conversaciones_por_rol` sesión por sesión sobre `sesiones_visibles`:
    el dueño, el supervisor y el superusuario ven todas las de la sesión; el asesor, las suyas y
    las que nadie tomó. Una sesión donde el usuario no participa no aporta nada, tampoco para el
    superusuario (igual que el selector del inbox). Lo usa la bandeja única
    (`whatsapp/bandeja.py`): contadores por red y, a futuro, la opción "Todas".
    """
    if ve_todo(usuario):
        return Q(contacto__sesion__in=sesiones_visibles(usuario))
    return Q(contacto__sesion__in=sesiones_vista_completa(usuario)) | (
        Q(contacto__sesion__in=sesiones_de_asesor(usuario))
        & (Q(asignado_a=usuario) | Q(asignado_a__isnull=True))
    )


# ── Alcance de LECTURA de la bandeja ─────────────────────────────────────────
# Pausar una cuenta (`activo=False`) corta los envíos, no el acceso a su historial: quien ya la veía
# (dueño o miembro con perfil activo) sigue leyendo sus conversaciones. Es el alcance de `sesiones_visibles`
# sin exigir `activo=True`, y lo usan solo los caminos de lectura de la bandeja (`whatsapp/bandeja.py`,
# `view_bandeja.py` y los listados de conversaciones). Envíos, campañas, contactos y permisos siguen con
# `sesiones_visibles`. Una sesión eliminada (`status=False`) queda fuera de los dos.

def sesiones_legibles(usuario):
    """Sesiones no eliminadas donde el usuario es dueño o miembro con perfil activo, estén activas o en pausa."""
    return SesionWhatsApp.objects.filter(status=True).filter(
        Q(usuario=usuario)
        | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True)
    ).distinct()


def sesiones_legibles_vista_completa(usuario):
    """`sesiones_vista_completa` con el alcance de lectura: dueño o supervisor, también con la sesión en pausa."""
    qs = SesionWhatsApp.objects.filter(status=True)
    if ve_todo(usuario):
        return qs
    return qs.filter(
        Q(usuario=usuario)
        | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True,
            perfilsesionwhatsapp__rol='supervisor')
    ).distinct()


def sesiones_legibles_de_asesor(usuario):
    """`sesiones_de_asesor` con el alcance de lectura."""
    return sesiones_legibles(usuario).filter(
        perfilsesionwhatsapp__usuario=usuario,
        perfilsesionwhatsapp__status=True,
        perfilsesionwhatsapp__rol='asesor',
    )


def filtro_conversaciones_legibles(usuario):
    """Q de las conversaciones que el usuario puede LEER en todas sus sesiones, activas o en pausa.

    Mismas reglas por rol que `filtro_conversaciones_visibles` (el dueño y el supervisor, todas las de la
    sesión; el asesor, las suyas y las que nadie tomó; el superusuario, solo donde participa): pausar una
    cuenta no amplía ni reduce quién la lee. Lo usa la bandeja "Todas".
    """
    if ve_todo(usuario):
        return Q(contacto__sesion__in=sesiones_legibles(usuario))
    return Q(contacto__sesion__in=sesiones_legibles_vista_completa(usuario)) | (
        Q(contacto__sesion__in=sesiones_legibles_de_asesor(usuario))
        & (Q(asignado_a=usuario) | Q(asignado_a__isnull=True))
    )


# ── Alcance por "equipo" (mientras no exista el modelo Empresa) ──────────────
# Un usuario pertenece al equipo de cada sesión donde es dueño o miembro
# (PerfilSesionWhatsApp). Incluye sesiones pausadas (activo=False) para que
# pausar una sesión no le quite a su equipo el acceso a sus datos.

def sesiones_del_usuario(usuario):
    """Queryset de pks de las sesiones donde el usuario es dueño o miembro."""
    return SesionWhatsApp.objects.filter(status=True).filter(
        Q(usuario=usuario)
        | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True)
    ).values('pk')


def companeros_de_equipo(usuario):
    """Ids de usuarios que comparten al menos una sesión con `usuario` (incluido él)."""
    from .models import PerfilSesionWhatsApp
    sesiones = sesiones_del_usuario(usuario)
    ids = {usuario.pk}
    ids.update(
        SesionWhatsApp.objects.filter(pk__in=sesiones, usuario__isnull=False)
        .values_list('usuario_id', flat=True)
    )
    ids.update(
        PerfilSesionWhatsApp.objects.filter(sesion__in=sesiones, status=True)
        .values_list('usuario_id', flat=True)
    )
    return ids


def equipo_de_sesion(sesion):
    """Ids del dueño y miembros activos de UNA sesión (no de otras del mismo dueño)."""
    from .models import PerfilSesionWhatsApp
    ids = set(
        PerfilSesionWhatsApp.objects.filter(sesion=sesion, status=True)
        .values_list('usuario_id', flat=True)
    )
    if sesion.usuario_id:
        ids.add(sesion.usuario_id)
    return ids


def pipelines_visibles(usuario):
    """Pipelines creados por el usuario o por alguien de su equipo."""
    from .models import PipelineVenta
    if ve_todo(usuario):
        return PipelineVenta.objects.all()
    return PipelineVenta.objects.filter(usuario_creacion_id__in=companeros_de_equipo(usuario))


def conversaciones_del_equipo(usuario):
    """Conversaciones de las sesiones del usuario (dueño o miembro)."""
    from .models import ConversacionWhatsApp
    if ve_todo(usuario):
        return ConversacionWhatsApp.objects.all()
    return ConversacionWhatsApp.objects.filter(contacto__sesion__in=sesiones_del_usuario(usuario))


def cards_pipeline_visibles(usuario):
    """Cards de pipeline cuya conversación pertenece a una sesión del usuario."""
    from .models import ConversacionEnPipeline
    if ve_todo(usuario):
        return ConversacionEnPipeline.objects.all()
    return ConversacionEnPipeline.objects.filter(
        conversacion__contacto__sesion__in=sesiones_del_usuario(usuario)
    )


def contactos_visibles(usuario):
    """Contactos activos de las sesiones que el usuario ve (dueño o miembro activo): el alcance del listado de
    contactos. El contacto de otro cliente no está aquí, así que pedirlo por pk responde igual que uno inexistente."""
    from .models import Contacto
    return Contacto.objects.filter(status=True, sesion__status=True, sesion__in=sesiones_visibles(usuario))


def sesiones_con_historial(usuario):
    """Las sesiones del usuario (dueño o miembro activo) aunque estén pausadas (`activo=False`): solo para mirar el
    historial (contactos), nunca para enviar."""
    return SesionWhatsApp.objects.filter(status=True).filter(
        Q(usuario=usuario)
        | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True)
    ).distinct()


def contactos_historial(usuario):
    """Como `contactos_visibles`, pero también los de cuentas pausadas, para el listado de contactos como historial.
    Enviar, secuencias y segmentos siguen usando `contactos_visibles` (solo sesiones activas)."""
    from .models import Contacto
    return Contacto.objects.filter(status=True, sesion__in=sesiones_con_historial(usuario))


def etiquetas_del_equipo(usuario):
    """Etiquetas activas creadas por el usuario o por alguien de su equipo; todas con `ve_todo`."""
    from .models import EtiquetaContacto
    qs = EtiquetaContacto.objects.filter(status=True)
    if ve_todo(usuario):
        return qs
    return qs.filter(usuario_creacion_id__in=companeros_de_equipo(usuario))


def secuencias_del_equipo(usuario):
    """Secuencias activas creadas por el usuario o por alguien de su equipo; todas con `ve_todo`."""
    from .models import SecuenciaWhatsApp
    qs = SecuenciaWhatsApp.objects.filter(status=True)
    if ve_todo(usuario):
        return qs
    return qs.filter(usuario_creacion_id__in=companeros_de_equipo(usuario))


def segmentos_del_equipo(usuario):
    """Segmentos activos creados por el usuario o por alguien de su equipo; todos con `ve_todo`."""
    from .models import SegmentoContacto
    qs = SegmentoContacto.objects.filter(status=True)
    if ve_todo(usuario):
        return qs
    return qs.filter(usuario_creacion_id__in=companeros_de_equipo(usuario))


def respuestas_rapidas_globales_visibles(usuario):
    """Respuestas rápidas `/atajo` del equipo, más las de plataforma.

    Hoy solo se crean desde `/admin/`, así que las creadas por un superusuario
    (o sin creador) se tratan como contenido de plataforma visible para todos.
    """
    from .models import RespuestaRapidaGlobal
    qs = RespuestaRapidaGlobal.objects.filter(status=True)
    if ve_todo(usuario):
        return qs
    return qs.filter(
        Q(usuario_creacion_id__in=companeros_de_equipo(usuario))
        | Q(usuario_creacion__isnull=True)
        | Q(usuario_creacion__is_superuser=True)
    )


def sesion_propia(request, sesion_id, proveedor=None, obligatoria=False):
    """Sesión `sesion_id` solo si el usuario es su dueño (o `ve_todo`); si no, None.

    Misma regla de dueño que el tablero de sesiones (`usuario=request.user`).
    Devolver None, y no un 403, deja intacta la respuesta "no encontrada" de
    cada vista: no revela si el id existe en otro tenant. Con `obligatoria`
    lanza `SesionWhatsApp.DoesNotExist`, igual que el `.get()` al que reemplaza.
    docs/SEGURIDAD.md §2.14.
    """
    usuario = getattr(request, 'user', None)
    if not sesion_id or not usuario or not usuario.is_authenticated:
        if obligatoria:
            raise SesionWhatsApp.DoesNotExist('Sesión no encontrada.')
        return None
    qs = SesionWhatsApp.objects.filter(id=sesion_id)
    if proveedor:
        qs = qs.filter(proveedor=proveedor)
    if not ve_todo(usuario):
        qs = qs.filter(usuario=usuario)
    sesion = qs.first()
    if sesion is None and obligatoria:
        raise SesionWhatsApp.DoesNotExist('Sesión no encontrada.')
    return sesion


def sesiones_de_reportes(usuario, request, cliente_id=None):
    """Cuentas que entran en "Resultados por red" y "Resultados de pauta".

    Perfil Normal (también un superusuario con el perfil Normal activo): solo las suyas, las que es dueño o supervisor;
    nunca todas (a diferencia de `sesiones_vista_completa`). Perfil Administrador: las del cliente elegido
    (`cliente_id`, dueño de las cuentas); sin cliente elegido, ninguna. Los asesores no entran: ver `es_solo_asesor`.
    Incluye cuentas pausadas (`activo=False`) porque su historial sigue valiendo; no las borradas."""
    from seguridad.perfiles import ADMINISTRATIVO, es_administrador_plataforma, perfil_activo
    qs = SesionWhatsApp.objects.filter(status=True)
    if perfil_activo(request) == ADMINISTRATIVO and es_administrador_plataforma(usuario):
        if not cliente_id:
            return qs.none()
        return qs.filter(usuario_id=cliente_id).order_by('nombre', 'id')
    return qs.filter(
        Q(usuario=usuario)
        | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True,
            perfilsesionwhatsapp__rol='supervisor')
    ).distinct().order_by('nombre', 'id')


def es_solo_asesor(usuario):
    """True si el usuario atiende cuentas como asesor y no es dueño ni supervisor de ninguna: no ve resultados."""
    from .models import PerfilSesionWhatsApp
    if SesionWhatsApp.objects.filter(status=True, usuario=usuario).exists():
        return False
    roles = set(PerfilSesionWhatsApp.objects.filter(usuario=usuario, status=True, sesion__status=True)
                .values_list('rol', flat=True))
    return bool(roles) and 'supervisor' not in roles


def clientes_con_cuentas():
    """[(id, nombre)] de los usuarios dueños de alguna cuenta, para el selector del Administrador."""
    from autenticacion.models import Usuario
    filas = Usuario.objects.filter(sesionwhatsapp__status=True).distinct().order_by('first_name', 'username')
    return [(u.pk, (u.get_full_name() or u.username)) for u in filas]
