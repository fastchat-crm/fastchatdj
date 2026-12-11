"""Alcance de acceso a los clientes del CRM (`Cliente`) por usuario. docs/SEGURIDAD.md, 2.22.

`Cliente` no tiene empresa ni dueño. Criterio del dueño (2026-11-26): el cliente pertenece a su
fuente de origen. Hasta que exista el modelo Empresa (`.ai/docs/fase_empresa.md`), un usuario que
no es superusuario ve un cliente si:

- alguno de sus orígenes (`sesion_origen` u `origenes__sesion`) es una sesión de su equipo
  (`permisos_sesion.sesiones_del_usuario`: dueño o miembro, incluidas las pausadas), o
- no tiene sesión de origen y lo creó él o alguien de su equipo que no sea superusuario
  (`usuario_creacion`): cubre el alta manual. Los superusuarios quedan fuera porque la cuenta de
  la plataforma es dueña de sesiones de varias empresas.

De un cliente con orígenes en varios equipos cada equipo ve la ficha, pero solo sus propios
orígenes: nunca sesiones, departamentos ni conversaciones del otro. El superusuario en el perfil
Administrador (`permisos_sesion.ve_todo`) ve todo; en el perfil Normal, lo de su equipo como cualquier usuario.
"""
from django.db.models import Prefetch, Q

CAMPOS_ORIGEN = ('contacto_origen', 'conversacion_origen', 'sesion_origen', 'departamento_origen')


def _es_superusuario(usuario):
    from whatsapp.permisos_sesion import ve_todo
    return ve_todo(usuario)


def _sin_superusuarios(ids):
    from autenticacion.models import Usuario
    return set(Usuario.objects.filter(pk__in=ids, is_superuser=False).values_list('pk', flat=True))


def _equipo(usuario):
    """(ids de las sesiones del equipo, ids de sus usuarios sin superusuarios). Se calcula una vez
    por petición: queda memorizado en el usuario. Úsese solo con `request.user`, que se crea en cada
    petición; nunca con el usuario de un socket, que vive toda la conexión y no vería cambios de equipo."""
    memo = getattr(usuario, '_equipo_clientes', None)
    if memo is None:
        from whatsapp.permisos_sesion import companeros_de_equipo, sesiones_del_usuario
        memo = ({fila['pk'] for fila in sesiones_del_usuario(usuario)},
                _sin_superusuarios(companeros_de_equipo(usuario)))
        try:
            usuario._equipo_clientes = memo
        except AttributeError:
            pass
    return memo


def clientes_visibles(usuario):
    """Queryset de `Cliente` que el usuario puede ver, editar o eliminar (sin filtrar `status`)."""
    from .models import Cliente, ClienteOrigen
    if _es_superusuario(usuario):
        return Cliente.objects.all()
    sesiones, equipo = _equipo(usuario)
    # Subconsulta para los orígenes en vez de un OR con LEFT JOIN: sin duplicados ni DISTINCT.
    por_origen = ClienteOrigen.objects.filter(sesion_id__in=sesiones, status=True).values('cliente_id')
    return Cliente.objects.filter(
        Q(sesion_origen_id__in=sesiones)
        | Q(pk__in=por_origen)
        | Q(sesion_origen__isnull=True, usuario_creacion_id__in=equipo))


def origenes_visibles(usuario):
    """`ClienteOrigen` del equipo: de sus sesiones o, sin sesión, creados por su equipo."""
    from .models import ClienteOrigen
    activos = ClienteOrigen.objects.filter(status=True)
    if _es_superusuario(usuario):
        return activos
    sesiones, equipo = _equipo(usuario)
    return activos.filter(
        Q(sesion_id__in=sesiones) | Q(sesion__isnull=True, usuario_creacion_id__in=equipo))


def prefetch_origenes(usuario):
    """Prefetch de `origenes` limitado al equipo: `cliente.origenes.all` en las plantillas
    devuelve solo esos orígenes."""
    return Prefetch('origenes', queryset=origenes_visibles(usuario).select_related('sesion', 'departamento'))


def _origen_principal_propio(cliente, sesiones, equipo):
    if cliente.sesion_origen_id:
        return cliente.sesion_origen_id in sesiones
    return cliente.usuario_creacion_id in equipo


def ocultar_origen_ajeno(usuario, clientes):
    """Quita en memoria, sin guardar, el origen principal (sesión, contacto, conversación y
    departamento) de los clientes cuyo origen principal es de otro equipo. Devuelve la lista."""
    clientes = list(clientes)
    if _es_superusuario(usuario):
        return clientes
    sesiones, equipo = _equipo(usuario)
    for cliente in clientes:
        if not _origen_principal_propio(cliente, sesiones, equipo):
            for campo in CAMPOS_ORIGEN:
                setattr(cliente, campo, None)
    return clientes


def es_compartido(usuario, cliente):
    """True si otro equipo también ve el cliente (un origen o el creador fuera del equipo). Su
    borrado lógico es global: se lo quitaría también a ese equipo."""
    if _es_superusuario(usuario):
        return False
    sesiones, equipo = _equipo(usuario)
    if not _origen_principal_propio(cliente, sesiones, equipo):
        return True
    if cliente.usuario_creacion_id and cliente.usuario_creacion_id not in equipo:
        return True
    return cliente.origenes.filter(status=True).exclude(
        Q(sesion_id__in=sesiones) | Q(sesion__isnull=True, usuario_creacion_id__in=equipo)).exists()


def ficha_de_la_sesion(cliente, sesion):
    """True si `cliente` ya es de la organización de `sesion`: tiene un origen activo en esa sesión o
    en otra del mismo dueño (si no es superusuario: la cuenta de la plataforma tiene sesiones de
    varias empresas) o, sin sesión de origen, lo creó alguien del equipo de la sesión que no sea
    superusuario. Lo usa `funciones_cliente.cliente_upsert` para no tocar fichas ajenas."""
    if sesion is None:
        return False
    from whatsapp.models import SesionWhatsApp
    from whatsapp.permisos_sesion import equipo_de_sesion
    sesiones = {sesion.pk}
    dueno = getattr(sesion, 'usuario', None)
    if dueno is not None and not dueno.is_superuser:
        sesiones |= set(SesionWhatsApp.objects.filter(usuario_id=dueno.pk, status=True).values_list('pk', flat=True))
    if cliente.sesion_origen_id in sesiones:
        return True
    if cliente.origenes.filter(status=True, sesion_id__in=sesiones).exists():
        return True
    return (cliente.sesion_origen_id is None and cliente.usuario_creacion_id is not None
            and cliente.usuario_creacion_id in _sin_superusuarios(equipo_de_sesion(sesion)))


def limitar_formulario(form, usuario):
    """Opciones de los campos de origen limitadas al equipo. En edición, si el valor actual es de
    otro equipo, el campo sale del formulario: no se muestra y se conserva al guardar."""
    if _es_superusuario(usuario):
        return form
    from whatsapp.models import Contacto, SesionWhatsApp
    from whatsapp.permisos_sesion import conversaciones_del_equipo
    from .permisos_departamento import departamentos_visibles
    sesiones, _ = _equipo(usuario)
    opciones = {
        'sesion_origen': SesionWhatsApp.objects.filter(pk__in=sesiones),
        'contacto_origen': Contacto.objects.filter(sesion_id__in=sesiones),
        'conversacion_origen': conversaciones_del_equipo(usuario),
        'departamento_origen': departamentos_visibles(usuario),
    }
    for campo, queryset in opciones.items():
        if campo not in form.fields:
            continue
        actual = getattr(form.instance, f'{campo}_id', None) if form.instance.pk else None
        if actual and not queryset.filter(pk=actual).exists():
            del form.fields[campo]
        else:
            form.fields[campo].queryset = queryset
    return form
