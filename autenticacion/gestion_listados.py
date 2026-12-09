"""Listados de Administrativos (/autenticacion/usuario/) y Clientes (/autenticacion/personas/): orden por columnas,
filtro de acceso al panel y las acciones «Roles y permisos» y «Dar acceso como Cliente».

Orden: parámetros GET `orden` (nombres, apellidos, ingreso) y `dir` (asc, desc) en lista blanca; cualquier otro valor
deja el orden por defecto (fecha de ingreso, los más nuevos primero). `orderby` (1-4) es el parámetro anterior y se
traduce para no romper enlaces guardados. Los nombres o apellidos vacíos van siempre al final. Fecha de ingreso es
`date_joined` (la fija Django al crear la cuenta y nadie la cambia después).

Tipos de cuenta (etiquetas de cada fila, `preparar_filas`): «Administrador» = superusuario o rol Administrador;
«Cliente» = rol Cliente; «Solo panel» = acceso al panel sin rol Administrador ni Cliente; «Sin acceso al panel» =
activa sin `is_staff`. «Perfil Cliente» completo = `PerfilPersona` activo + rol Cliente + acceso al panel
(`dar_acceso_cliente`). «Perfil Administrador» = acceso al panel + rol Administrador + `PerfilAdministrativo` activo
(`crear_perfil_administrador`, solo superusuario y con confirmación). El listado de Administrativos muestra por
defecto solo administradores reales (`ver_administrativos`); `ver=todos` vuelve a todos los usuarios del panel.

Roles y permisos, Dar acceso como Cliente y Crear perfil Administrador: solo el Administrador de la plataforma
(`es_administrador_plataforma`); dar o quitar el rol Administrador (o el acceso al panel de otro administrador), solo un
superusuario. Nunca tocan `is_superuser`. Nadie se quita a sí mismo el rol Administrador ni el acceso al panel, y dar el
rol Administrador pide confirmación explícita (`confirmar_administrador=1`). Los permisos directos de las apps
`APPS_PERMISOS_SENSIBLES` solo los cambia un superusuario (los que ya tuviera la cuenta se conservan).

Toda acción de fila de los dos listados pasa por `bloqueo_por_objetivo`/`puede_tocar`: quien no es superusuario no
actúa sobre una cuenta de administración (superusuario o rol Administrador) que no sea la suya. Los roles se cambian
solo en «Roles y permisos»: `changegroup` y `permisos_especiales` quedan retirados.
"""
from datetime import timedelta

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import BadRequest, PermissionDenied
from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.http import JsonResponse
from django.template.loader import get_template
from django.utils import timezone

from core.funciones import log
from autenticacion.models import PerfilAdministrativo, PerfilPersona
from seguridad.perfiles import GRUPO_ADMINISTRACION, es_administrador_plataforma

ORDENES = {'nombres': 'first_name', 'apellidos': 'last_name', 'ingreso': 'date_joined'}
ETIQUETAS_ORDEN = (('nombres', 'Nombres'), ('apellidos', 'Apellidos'), ('ingreso', 'Fecha de ingreso'))
DIRECCION_NATURAL = {'nombres': 'asc', 'apellidos': 'asc', 'ingreso': 'desc'}
ORDEN_POR_DEFECTO = ('ingreso', 'desc')
ORDEN_ANTERIOR = {'1': ('apellidos', 'asc'), '2': ('apellidos', 'desc'), '3': ('ingreso', 'asc'), '4': ('ingreso', 'desc')}
DIAS_NUEVO = 7

FILTROS_ACCESO = (('sin_acceso', 'Sin acceso al panel'), ('sin_rol', 'Sin rol'), ('solo_asesores', 'Solo Asesores'))
GRUPO_CLIENTE = 'Cliente'
GRUPO_ASESORES = 'Asesores'

ACCIONES_GET = ('roles_permisos', 'changegroup', 'permisos_especiales')
ACCIONES_POST = ('roles_permisos', 'dar_acceso_cliente', 'crear_perfil_administrador', 'changegroup',
                 'permisos_especiales')
ACCIONES_RETIRADAS = ('changegroup', 'permisos_especiales')
ACCIONES_GET_CON_OBJETIVO = ('change', 'ver', 'manage_profile', 'change_username', 'roles_permisos')
CAMPOS_OBJETIVO = ('pk', 'id')
MENSAJE_ID_NO_VALIDO = 'Identificador de usuario no válido.'
APPS_PERMISOS_SENSIBLES = ('auth', 'admin', 'contenttypes', 'sessions', 'seguridad')
MENSAJE_SOLO_SUPERUSUARIO = 'Solo un superusuario puede cambiar una cuenta de administración.'
MENSAJE_RETIRADA = 'Esta acción ya no existe: usa «Roles y permisos».'
VER_LISTADO_ADMINISTRATIVOS = (('administradores', 'Administradores'), ('todos', 'Todos los usuarios del panel'))
VERBOS_PERMISO = {'add': 'Crear', 'change': 'Editar', 'delete': 'Eliminar', 'view': 'Ver'}


def resolver_orden(params):
    """(orden, dir, explícito). Explícito es False cuando se usa el orden por defecto."""
    orden, direccion = params.get('orden', ''), params.get('dir', '')
    if not orden and params.get('orderby', '') in ORDEN_ANTERIOR:
        orden, direccion = ORDEN_ANTERIOR[params.get('orderby')]
    if orden not in ORDENES or direccion not in ('asc', 'desc'):
        return ORDEN_POR_DEFECTO[0], ORDEN_POR_DEFECTO[1], False
    return orden, direccion, True


def ordenar(queryset, orden, direccion):
    campo = ORDENES[orden]
    signo = '-' if direccion == 'desc' else ''
    if orden == 'ingreso':
        return queryset.order_by(signo + campo, signo + 'id')
    vacio = Case(When(Q(**{campo: ''}) | Q(**{campo + '__isnull': True}), then=Value(1)), default=Value(0),
                 output_field=IntegerField())
    return queryset.annotate(orden_vacio=vacio).order_by('orden_vacio', signo + campo, signo + 'id')


def aplicar_orden(params, queryset, data, url_vars):
    """Ordena el listado, deja en `data` las cabeceras de orden y devuelve (queryset, url_vars con el orden)."""
    orden, direccion, explicito = resolver_orden(params)
    cabeceras = []
    for clave, etiqueta in ETIQUETAS_ORDEN:
        activo = clave == orden
        if activo:
            siguiente = 'desc' if direccion == 'asc' else 'asc'
        else:
            siguiente = DIRECCION_NATURAL[clave]
        cabeceras.append({
            'clave': clave,
            'etiqueta': etiqueta,
            'activo': activo,
            'dir': direccion if activo else '',
            'href': '?orden={}&dir={}{}'.format(clave, siguiente, url_vars),
            'aria': '{}, orden {}. Pulsa para ordenar {}.'.format(
                etiqueta, 'ascendente' if direccion == 'asc' else 'descendente',
                'ascendente' if siguiente == 'asc' else 'descendente') if activo else
            'Ordenar por {} {}'.format(etiqueta.lower(), 'ascendente' if siguiente == 'asc' else 'descendente'),
        })
    data['orden'], data['dir'], data['orden_explicito'] = orden, direccion, explicito
    data['cabeceras_orden'] = cabeceras
    data['limite_nuevo'] = timezone.now() - timedelta(days=DIAS_NUEVO)
    if explicito:
        url_vars += '&orden={}&dir={}'.format(orden, direccion)
    return ordenar(queryset, orden, direccion), url_vars


def _ids_con_rol(**filtro):
    return get_user_model().objects.filter(**filtro).values('pk')


def q_acceso(valor):
    """Filtros por subconsulta (`pk__in`): no comparten el join de roles con el filtro por rol del listado."""
    if valor == 'sin_acceso':
        return Q(is_staff=False, is_active=True, is_superuser=False)
    if valor == 'sin_rol':
        return ~Q(pk__in=_ids_con_rol(groups__isnull=False))
    if valor == 'solo_asesores':
        return (Q(pk__in=_ids_con_rol(groups__name=GRUPO_ASESORES))
                & ~Q(pk__in=_ids_con_rol(groups__in=Group.objects.exclude(name=GRUPO_ASESORES))))
    return Q()


def es_cuenta_de_administracion(usuario):
    return usuario.is_superuser or usuario.groups.filter(name=GRUPO_ADMINISTRACION).exists()


def puede_tocar(actor, objetivo):
    """Un superusuario puede actuar sobre cualquiera; los demás, sobre sí mismos o sobre cuentas que no son de
    administración (ni superusuario ni rol Administrador). Vale para toda acción de fila de los dos listados."""
    if actor.is_superuser or objetivo.pk == actor.pk:
        return True
    return not es_cuenta_de_administracion(objetivo)


def _datos(request):
    return request.POST if request.method == 'POST' else request.GET


def leer_id(datos, campo):
    """Lectura canónica de `pk`/`id`: None si falta; el entero si es un único valor de dígitos ASCII (sin espacios,
    signos, guiones bajos ni dígitos Unicode); `BadRequest` en cualquier otro caso."""
    valores = datos.getlist(campo)
    if not valores:
        return None
    valor = valores[0]
    if len(valores) != 1 or not (isinstance(valor, str) and 0 < len(valor) <= 18 and valor.isascii()
                                 and valor.isdigit()):
        raise BadRequest(MENSAJE_ID_NO_VALIDO)
    return int(valor)


def objetivo(request, campo, modelo=None):
    """Única forma de obtener la cuenta sobre la que actúa una acción de fila: id canónico + `puede_tocar`."""
    valor = leer_id(_datos(request), campo)
    if valor is None:
        raise BadRequest(MENSAJE_ID_NO_VALIDO)
    usuario = (modelo or get_user_model()).objects.get(pk=valor)
    if not puede_tocar(request.user, usuario):
        raise PermissionDenied(MENSAJE_SOLO_SUPERUSUARIO)
    return usuario


def bloqueo_por_objetivo(request, accion, modelo):
    """Rechazo previo a toda acción POST de los dos listados y a los GET que abren una cuenta
    (`ACCIONES_GET_CON_OBJETIVO`): 400 si `pk`/`id` viene presente y no es canónico; 403 si apunta a una cuenta que el
    usuario no puede tocar. Los demás GET (la ficha de solo lectura) validan su propio `pk`."""
    if request.method == 'GET' and accion not in ACCIONES_GET_CON_OBJETIVO:
        return None
    datos = _datos(request)
    for campo in CAMPOS_OBJETIVO:
        try:
            valor = leer_id(datos, campo)
        except BadRequest:
            log('Intento bloqueado: {} con {} no válido'.format(accion, campo), request, 'change')
            return JsonResponse({'error': True, 'result': False, 'message': MENSAJE_ID_NO_VALIDO,
                                 'mensaje': MENSAJE_ID_NO_VALIDO}, status=400)
        if valor is None:
            continue
        cuenta = modelo.objects.filter(pk=valor).first()
        if cuenta is not None and not puede_tocar(request.user, cuenta):
            log('Intento bloqueado: {} sobre la cuenta de administración {}'.format(accion, cuenta.username),
                request, 'change')
            if request.method == 'GET' and accion in ('change', 'ver'):
                from django.contrib import messages
                from django.shortcuts import redirect
                messages.error(request, MENSAJE_SOLO_SUPERUSUARIO)
                return redirect(request.path)
            if request.method == 'GET':
                return JsonResponse({'result': False, 'mensaje': MENSAJE_SOLO_SUPERUSUARIO}, status=403)
            return JsonResponse({'error': True, 'message': MENSAJE_SOLO_SUPERUSUARIO}, status=403)
    return None
    datos = request.POST if request.method == 'POST' else request.GET
    for campo in ('pk', 'id'):
        objetivo = _usuario(modelo, datos.get(campo))
        if objetivo is not None and not puede_tocar(request.user, objetivo):
            log('Intento bloqueado: {} sobre la cuenta de administración {}'.format(accion, objetivo.username),
                request, 'change')
            if request.method == 'GET' and accion == 'change':
                from django.contrib import messages
                from django.shortcuts import redirect
                messages.error(request, MENSAJE_SOLO_SUPERUSUARIO)
                return redirect(request.path)
            if request.method == 'GET':
                return JsonResponse({'result': False, 'mensaje': MENSAJE_SOLO_SUPERUSUARIO})
            return JsonResponse({'error': True, 'message': MENSAJE_SOLO_SUPERUSUARIO}, status=403)
    return None


def aplicar_filtro_acceso(params, data, url_vars):
    """Devuelve (Q, url_vars). Valores fuera de la lista blanca se ignoran."""
    valor = params.get('acceso', '')
    data['filtros_acceso'] = FILTROS_ACCESO
    if valor not in dict(FILTROS_ACCESO):
        return Q(), url_vars
    data['acceso'] = valor
    return q_acceso(valor), url_vars + '&acceso={}'.format(valor)


def _nombre_permiso(permiso, modelo):
    verbo, _, resto = permiso.codename.partition('_')
    if modelo is not None and verbo in VERBOS_PERMISO and resto == modelo._meta.model_name:
        return '{} {}'.format(VERBOS_PERMISO[verbo], modelo._meta.verbose_name)
    return permiso.name


def contexto_roles_permisos(usuario, actor=None):
    asignados = set(usuario.user_permissions.values_list('id', flat=True))
    ocultar_sensibles = actor is not None and not actor.is_superuser
    grupos_usuario = set(usuario.groups.values_list('id', flat=True))
    apps_permisos = {}
    for permiso in Permission.objects.select_related('content_type').order_by('content_type__app_label', 'codename'):
        etiqueta = permiso.content_type.app_label
        if ocultar_sensibles and etiqueta in APPS_PERMISOS_SENSIBLES:
            continue
        try:
            nombre_app = str(apps.get_app_config(etiqueta).verbose_name)
        except LookupError:
            nombre_app = etiqueta
        modelo = permiso.content_type.model_class()
        apps_permisos.setdefault(etiqueta, {'app': etiqueta, 'nombre': nombre_app, 'permisos': [], 'asignados': 0})
        grupo = apps_permisos[etiqueta]
        grupo['permisos'].append({'id': permiso.id, 'nombre': _nombre_permiso(permiso, modelo),
                                  'codigo': '{}.{}'.format(etiqueta, permiso.codename),
                                  'asignado': permiso.id in asignados})
        grupo['asignados'] += permiso.id in asignados
    return {
        'filtro': usuario,
        'grupos': [{'id': g.id, 'nombre': g.name, 'asignado': g.id in grupos_usuario,
                    'es_admin': g.name == GRUPO_ADMINISTRACION} for g in Group.objects.order_by('name')],
        'apps_permisos': sorted(apps_permisos.values(), key=lambda a: a['nombre'].lower()),
        'total_asignados': len(asignados),
        'sensibles_ocultos': ocultar_sensibles,
        'apps_sensibles': ', '.join(APPS_PERMISOS_SENSIBLES),
    }


def _ids(valores):
    return {int(v) for v in valores if str(v).isascii() and str(v).isdigit()}


def guardar_roles_permisos(request, usuario):
    if usuario.is_superuser and not request.user.is_superuser:
        return {'error': True, 'message': 'Solo otro superusuario puede cambiar los roles de un superusuario.'}
    if not puede_tocar(request.user, usuario):
        return {'error': True, 'message': MENSAJE_SOLO_SUPERUSUARIO}
    grupos_nuevos = set(Group.objects.filter(id__in=_ids(request.POST.getlist('grupos'))).values_list('id', flat=True))
    elegidos = Permission.objects.filter(id__in=_ids(request.POST.getlist('permisos')))
    permisos_actuales = set(usuario.user_permissions.values_list('id', flat=True))
    if request.user.is_superuser:
        permisos_nuevos = set(elegidos.values_list('id', flat=True))
    else:
        sensibles = Q(content_type__app_label__in=APPS_PERMISOS_SENSIBLES)
        permisos_nuevos = set(elegidos.exclude(sensibles).values_list('id', flat=True)) | set(
            usuario.user_permissions.filter(sensibles).values_list('id', flat=True))
    acceso_panel = request.POST.get('is_staff') in ('on', '1', 'true')
    grupos_actuales = set(usuario.groups.values_list('id', flat=True))
    admin = Group.objects.filter(name=GRUPO_ADMINISTRACION).first()
    if usuario.pk == request.user.pk:
        if admin and admin.id in grupos_actuales and admin.id not in grupos_nuevos:
            return {'error': True, 'message': 'No puedes quitarte a ti mismo el rol Administrador.'}
        if usuario.is_staff and not acceso_panel:
            return {'error': True, 'message': 'No puedes quitarte a ti mismo el acceso al panel.'}
    if admin and admin.id in grupos_nuevos and admin.id not in grupos_actuales and not request.user.is_superuser:
        return {'error': True, 'message': 'Solo un superusuario puede dar el rol Administrador.'}
    if usuario.pk != request.user.pk and not request.user.is_superuser and admin and admin.id in grupos_actuales:
        return {'error': True, 'message': 'Solo un superusuario puede quitar el rol Administrador o el acceso al panel '
                                          'a otro administrador.'}
    if (admin and admin.id in grupos_nuevos and admin.id not in grupos_actuales
            and request.POST.get('confirmar_administrador') != '1'):
        return {'error': True, 'confirmar': 'administrador',
                'message': 'Vas a dar el rol Administrador a {}: podrá administrar toda la plataforma.'.format(
                    usuario.get_full_name() or usuario.username)}
    nombres = dict(Group.objects.filter(id__in=grupos_nuevos | grupos_actuales).values_list('id', 'name'))
    agregados = sorted(nombres[i] for i in grupos_nuevos - grupos_actuales)
    quitados = sorted(nombres[i] for i in grupos_actuales - grupos_nuevos)
    with transaction.atomic():
        usuario.groups.set(grupos_nuevos)
        usuario.user_permissions.set(permisos_nuevos)
        if usuario.is_staff != acceso_panel:
            usuario.is_staff = acceso_panel
            usuario.save(request)
    cambios = []
    if agregados:
        cambios.append('roles agregados: ' + ', '.join(agregados))
    if quitados:
        cambios.append('roles quitados: ' + ', '.join(quitados))
    if permisos_nuevos != permisos_actuales:
        cambios.append('permisos directos +{} -{}'.format(len(permisos_nuevos - permisos_actuales),
                                                         len(permisos_actuales - permisos_nuevos)))
    cambios.append('acceso al panel: {}'.format('sí' if acceso_panel else 'no'))
    log('Roles y permisos de {} - {}: {}'.format(usuario.username, usuario.get_full_name(), '; '.join(cambios)),
        request, 'change')
    return {'error': False, 'message': 'Roles y permisos de {} actualizados.'.format(
        usuario.get_full_name() or usuario.username), 'reload': True}


def dar_acceso_cliente(request, usuario):
    if not puede_tocar(request.user, usuario):
        return {'error': True, 'message': MENSAJE_SOLO_SUPERUSUARIO}
    if usuario.is_superuser or usuario.groups.filter(name=GRUPO_ADMINISTRACION).exists():
        return {'error': True, 'message': 'Es una cuenta de administración: usa «Roles y permisos».'}
    if not usuario.is_active:
        return {'error': True, 'message': 'La cuenta está inactiva: actívala primero.'}
    cliente = Group.objects.filter(name=GRUPO_CLIENTE).first()
    if cliente is None:
        return {'error': True, 'message': 'No existe el rol «Cliente»: créalo antes de dar acceso.'}
    nombres = set(usuario.groups.values_list('name', flat=True))
    with transaction.atomic():
        usuario.is_staff = True
        usuario.save(request)
        usuario.groups.add(cliente)
        _activar_perfil(usuario.perfilpersona_set, PerfilPersona, usuario, request)
        if nombres == {GRUPO_ASESORES}:
            usuario.groups.remove(*Group.objects.filter(name=GRUPO_ASESORES))
    log('Dio acceso al panel como Cliente a {} - {}{}'.format(
        usuario.username, usuario.get_full_name(), ' (quitó Asesores)' if nombres == {GRUPO_ASESORES} else ''),
        request, 'change')
    return {'error': False, 'message': '{} ya tiene acceso al panel como Cliente.'.format(
        usuario.get_full_name() or usuario.username), 'reload': True}


def _activar_perfil(relacion, modelo, usuario, request):
    perfil = relacion.filter(status=True).first() or relacion.order_by('-id').first() or modelo(usuario=usuario)
    if perfil.pk is None or not perfil.status:
        perfil.status = True
        perfil.save(request)


def crear_perfil_administrador(request, usuario):
    if not request.user.is_superuser:
        return {'error': True, 'message': 'Solo un superusuario puede dar el perfil Administrador.'}
    if usuario.is_superuser or usuario.groups.filter(name=GRUPO_ADMINISTRACION).exists():
        return {'error': True, 'message': 'Esta cuenta ya es Administrador.'}
    if not usuario.is_active:
        return {'error': True, 'message': 'La cuenta está inactiva: actívala primero.'}
    if request.POST.get('confirmar_administrador') != '1':
        return {'error': True, 'confirmar': 'administrador',
                'message': 'Vas a dar el perfil Administrador a {}: podrá administrar toda la plataforma.'.format(
                    usuario.get_full_name() or usuario.username)}
    admin, _ = Group.objects.get_or_create(name=GRUPO_ADMINISTRACION)
    with transaction.atomic():
        usuario.is_staff = True
        usuario.save(request)
        usuario.groups.add(admin)
        _activar_perfil(usuario.perfiladministrativo_set, PerfilAdministrativo, usuario, request)
    log('Dio el perfil Administrador a {} - {}'.format(usuario.username, usuario.get_full_name()), request, 'change')
    return {'error': False, 'message': '{} ya es Administrador.'.format(usuario.get_full_name() or usuario.username),
            'reload': True}


def preparar_filas(listado):
    """Marca en cada fila qué es la cuenta con lo ya traído por `prefetch_related` (sin consultas por fila)."""
    for usuario in listado:
        grupos = [g.name for g in usuario.groups.all()]
        es_admin = usuario.is_superuser or GRUPO_ADMINISTRACION in grupos
        es_cliente = GRUPO_CLIENTE in grupos
        etiquetas = []
        if es_admin:
            etiquetas.append(('administrador', 'Administrador'))
        if es_cliente:
            etiquetas.append(('cliente', 'Cliente'))
        if usuario.is_staff and not es_admin and not es_cliente:
            etiquetas.append(('panel', 'Solo panel'))
        if usuario.is_active and not usuario.is_staff and not usuario.is_superuser:
            etiquetas.append(('sin-acceso', 'Sin acceso al panel'))
        es_persona = any(p.status for p in usuario.perfilpersona_set.all())
        conservados = sorted(g for g in grupos if g != GRUPO_CLIENTE)
        usuario.cuenta = {
            'grupos': ', '.join(grupos),
            'conserva': '' if conservados == [GRUPO_ASESORES] else ', '.join(conservados),
            'es_admin': es_admin,
            'es_persona': es_persona,
            'perfil_administrativo': any(p.status for p in usuario.perfiladministrativo_set.all()),
            'cliente_completo': es_cliente and es_persona and usuario.is_staff,
            'sin_acceso': usuario.is_active and not usuario.is_staff and not usuario.is_superuser,
            'etiquetas': etiquetas,
        }
    return listado


def q_ver_administrativos(valor):
    if valor == 'administradores':
        return Q(is_superuser=True) | Q(pk__in=_ids_con_rol(groups__name=GRUPO_ADMINISTRACION))
    return Q()


def ver_administrativos(params):
    """Administradores por defecto; todos los usuarios del panel con `ver=todos` o con un filtro de acceso."""
    if params.get('ver') == 'todos' or params.get('acceso', '') in dict(FILTROS_ACCESO):
        return 'todos'
    return 'administradores'


def q_criterio_id(palabra):
    palabra = palabra.lstrip('#')
    if palabra.isascii() and palabra.isdigit() and len(palabra) <= 9:
        return Q(id=int(palabra))
    return Q(pk__in=[])


def _usuario(modelo, request):
    try:
        valor = leer_id(_datos(request), 'pk')
    except BadRequest:
        return None
    return None if valor is None else modelo.objects.filter(pk=valor).first()


def atender_get(request, accion, modelo):
    if accion in ACCIONES_RETIRADAS:
        return JsonResponse({'result': False, 'mensaje': MENSAJE_RETIRADA})
    if not es_administrador_plataforma(request.user):
        return JsonResponse({'result': False, 'mensaje': 'Solo el Administrador de la plataforma puede hacer esto.'})
    usuario = _usuario(modelo, request)
    if usuario is None:
        return JsonResponse({'result': False, 'mensaje': 'No se encontró ese usuario.'})
    if not puede_tocar(request.user, usuario):
        return JsonResponse({'result': False, 'mensaje': MENSAJE_SOLO_SUPERUSUARIO})
    datos = contexto_roles_permisos(usuario, request.user)
    datos['solo_superusuario'] = usuario.is_superuser and not request.user.is_superuser
    datos['es_el_mismo'] = usuario.pk == request.user.pk
    html = get_template('autenticacion/usuario/form_roles_permisos.html').render(datos, request)
    return JsonResponse({'result': True, 'data': html,
                         'titulo': 'Roles y permisos de {}'.format(usuario.nombre_corto() or usuario.username)})


def atender_post(request, accion, modelo):
    if accion in ACCIONES_RETIRADAS:
        return JsonResponse({'error': True, 'message': MENSAJE_RETIRADA}, status=410)
    if not es_administrador_plataforma(request.user):
        return JsonResponse({'error': True, 'message': 'Solo el Administrador de la plataforma puede hacer esto.'},
                            status=403)
    usuario = _usuario(modelo, request)
    if usuario is None:
        return JsonResponse({'error': True, 'message': 'No se encontró ese usuario.'}, status=404)
    if not puede_tocar(request.user, usuario):
        return JsonResponse({'error': True, 'message': MENSAJE_SOLO_SUPERUSUARIO}, status=403)
    if accion == 'roles_permisos':
        return JsonResponse(guardar_roles_permisos(request, usuario))
    if accion == 'crear_perfil_administrador':
        return JsonResponse(crear_perfil_administrador(request, usuario))
    return JsonResponse(dar_acceso_cliente(request, usuario))
