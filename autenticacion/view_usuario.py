import sys
from datetime import date
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.template.loader import get_template
from openpyxl.reader.excel import load_workbook

from area_geografica.models import Ciudad, Provincia
from core.custom_models import FormError
from core.funciones import addData, paginador, salva_auditoria, secure_module, redirectAfterPostGet, codnombre, log, \
    get_filtros_anteriores
from core.funciones_adicionales import salva_logs
from .forms import UserForm, ManageProfileForm, ChangeUsernameForm, CargarUsuariosForm

from django.contrib import messages
from public import registro_seguro

from . import gestion_listados
from .models import Usuario, PerfilAdministrativo, PerfilPersona
from .view_persona import personasView


def _mensaje_clave_inicial(usuario, enviado):
    if enviado:
        return 'Se envió el enlace para crear la contraseña a {}.'.format(usuario.email)
    return 'No se pudo enviar el correo: usa «Enlace para crear contraseña» en el listado para copiar el enlace.'


def _accion_enlace_clave(request, usuario):
    """Reenvía (y devuelve para copiar) el enlace de clave inicial. Solo para cuentas que aún no tienen clave: a una
    cuenta con clave no se le genera un enlace desde aquí."""
    if usuario.has_usable_password():
        return JsonResponse({'error': True, 'message': 'Esta cuenta ya tiene contraseña. Si la olvidó, puede usar «¿Olvidaste tu contraseña?».'})
    enlace, enviado = registro_seguro.enviar_clave_inicial(usuario)
    log(f"Envió el enlace de clave inicial a {usuario.username}", request, "change")
    return JsonResponse({'error': False, 'enlace': enlace if request.user.is_superuser else '', 'enviado': enviado,
                         'message': _mensaje_clave_inicial(usuario, enviado)})


@login_required
@secure_module

def usuarioView(request):
    data = {
        'titulo': 'Control de Usuarios Administrativos',
        'descripcion': 'Crear, Editar y Eliminar Administradores',
        'modulo': 'Autenticación',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)
    model = Usuario
    Formulario = UserForm

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        bloqueo = gestion_listados.bloqueo_por_objetivo(request, action, model)
        if bloqueo is not None:
            return bloqueo
        if action == 'enlace_clave':
            return _accion_enlace_clave(request, gestion_listados.objetivo(request, 'pk'))
        if action in gestion_listados.ACCIONES_POST:
            return gestion_listados.atender_post(request, action, model)
        try:
            with transaction.atomic():
                if action == 'add':
                    form = Formulario(request.POST, request.FILES, request=request)
                    if form.is_valid():
                        if 'ciudad' in request.POST:
                            form.instance.ciudad_id = request.POST['ciudad']
                        username_ = codnombre(request.POST['first_name'], request.POST['last_name'])
                        form.instance.username = username_
                        form.instance.set_unusable_password()
                        obj = form.save()
                        perfil_ = PerfilAdministrativo(usuario_id=form.instance.id)
                        perfil_.save()
                        log(f"Habilito usuario {obj.username} - {obj.get_full_name()}", request, "add")
                        _, enviado = registro_seguro.enviar_clave_inicial(obj)
                        messages.success(request, "Agregado correctamente. " + _mensaje_clave_inicial(obj, enviado))
                        res_json.append({'error': False,
                                         "to": redirectAfterPostGet(request)
                                         })
                    else:
                        raise FormError(form)
                elif action == 'change':

                    user = gestion_listados.objetivo(request, 'pk')

                    form = Formulario(request.POST, request.FILES, instance=user, request=request)
                    if form.is_valid():
                        if 'ciudad' in request.POST:
                            form.instance.ciudad_id = request.POST['ciudad']
                        form.save()
                        form.instance.get_admin()
                        log(f"Edito usuario {form.instance.username} - {form.instance.get_full_name()}", request,
                            "change")

                        messages.success(request, "Modificado correctamente.")
                        res_json.append({'error': False,
                                         "to": redirectAfterPostGet(request)
                                         })
                    else:
                        raise FormError(form)
                elif action == 'crearperfilpersona':
                    user = gestion_listados.objetivo(request, 'id')
                    group = Group.objects.get(name='Cliente')
                    user.groups.add(group)
                    if not user.es_persona():
                        if PerfilPersona.objects.filter(usuario=user).exists():
                            perfil_ = PerfilPersona.objects.get(usuario=user)
                            perfil_.status = True
                            perfil_.save(request)
                            log(f"Activo perfil cliente usuario {user.username} - {user.get_full_name()}", request, "change")
                        else:
                            perfil_ = PerfilPersona(usuario=user)
                            perfil_.save(request)
                            log(f"Creo perfil cliente usuario {user.username} - {user.get_full_name()}", request, "add")
                        res_json.append({'error': False, 'message': 'Perfil de cliente habilitado.', "reload": True})
                    else:
                        raise NameError(f"Usuario ya cuenta con perfil persona")
                elif action == 'delete':
                    user = gestion_listados.objetivo(request, 'id')
                    if user.pk == request.user.pk:
                        raise ValueError('No puedes desactivar tu propia cuenta.')
                    user.is_active = False
                    user.status = False
                    user.is_superuser = False
                    user.is_staff = False
                    user.save(request)
                    administrativo = user.get_admin()
                    administrativo.status = False
                    administrativo.save(request)
                    cliente = user.get_client()
                    cliente.status = False
                    cliente.save(request)
                    log(f"Inhabilito usuario {user.username} - {user.get_full_name()}", request, "del")
                    res_json = {"error": False, 'message': 'Usuario desactivado.'}
                elif action == 'deleteperfiladm':
                    user = gestion_listados.objetivo(request, 'id')
                    perfil_ = PerfilPersona.objects.get(usuario=user)
                    perfil_.status = False
                    perfil_.save(request)
                    log(f"Inhabilitado perfil cliente {user.get_full_name()}", request, "del")
                    messages.success(request, "Perfil administrativo inhabilitado.")
                    res_json={"error":False}
                elif action == 'activate':
                    user = gestion_listados.objetivo(request, 'id')
                    user.is_active = True
                    user.is_staff = True
                    user.status = True
                    user.save(request)
                    log(f"Habilito usuario {user.username} - {user.get_full_name()}", request, "add")
                    res_json.append({'error': False, 'message': 'Usuario activado.', 'reload': True})
                elif action == 'change_password':
                    user = gestion_listados.objetivo(request, 'pk')
                    error = registro_seguro.error_de_clave(request.POST.get("password") or '', user, temporal=True)
                    if error:
                        raise ValueError(error)
                    user.set_password(request.POST["password"])
                    user.cambio_clave = True
                    user.save(request)
                    log(f"Modifico contraseña usuario {user.username} - {user.get_full_name()}", request, "change")
                    res_json.append({'error': False, 'reload': True,
                                     'message': "Contraseña de {} ({}) cambiada.".format(user.get_full_name(),
                                                                                       user.username)})
                elif action == 'change_password_masivo':
                    # Cambia la contraseña de TODOS los usuarios que matchean el
                    # filtro actual del listado (el modal reenvía el querystring
                    # en filtros_qs). El propio usuario se excluye para no
                    # invalidar su sesión; los superusuarios solo los puede
                    # tocar otro superusuario.
                    from django.http import QueryDict
                    from .funciones_usuario import filtros_listado_usuarios
                    password = (request.POST.get('password') or '').strip()
                    error = registro_seguro.error_de_clave(password, None)
                    if error:
                        raise ValueError(error)
                    params = QueryDict((request.POST.get('filtros_qs') or '').lstrip('?'))
                    filtros_masivo = filtros_listado_usuarios(params)
                    usuarios_masivo = (
                        model.objects.filter(filtros_masivo)
                        .filter(perfiladministrativo__isnull=False)
                        .exclude(pk=request.user.pk)
                        .distinct()
                    )
                    if not request.user.is_superuser:
                        usuarios_masivo = usuarios_masivo.exclude(is_superuser=True).exclude(
                            groups__name=gestion_listados.GRUPO_ADMINISTRACION)
                    total_masivo = 0
                    for usuario_m in usuarios_masivo:
                        if registro_seguro.error_de_clave(password, usuario_m):
                            raise ValueError('La contraseña se parece a los datos de {}: elige otra.'.format(usuario_m.username))
                        usuario_m.set_password(password)
                        usuario_m.cambio_clave = True
                        usuario_m.save(request)
                        total_masivo += 1
                    log(f"Cambio masivo de contraseña a {total_masivo} usuarios según filtro ({params.urlencode()})",
                        request, "change")
                    res_json.append({'error': False, 'reload': True,
                                     'message': f"Contraseña actualizada para {total_masivo} usuarios. "
                                                "Tu propio usuario queda excluido."})
                elif action == 'eliminar_foto':
                    user = gestion_listados.objetivo(request, 'pk')
                    user.foto = ""
                    user.save(request)
                    log(f"Elimino usuario {user.username} - {user.get_full_name()}", request, "del")
                    return JsonResponse({'state': True})
                elif action == 'manage_profile':
                    user = gestion_listados.objetivo(request, 'pk')
                    form = ManageProfileForm(request.POST)
                    if not form.is_valid():
                        raise FormError(form)
                    if user.pk == request.user.pk and not form.cleaned_data['user_is_active']:
                        raise ValueError('No puedes desactivar tu propia cuenta.')
                    user.is_active=form.cleaned_data['user_is_active']
                    user.status = form.cleaned_data['user_is_active']
                    user.save(request)
                    administrativo = user.get_admin()
                    administrativo.status = form.cleaned_data['perfil_administrativo']
                    administrativo.save(request)
                    cliente = user.get_client(form.cleaned_data['perfil_cliente'])
                    cliente.status = form.cleaned_data['perfil_cliente']
                    cliente.save(request)
                    log(f"Modifico perfil usuario {user.username} - {user.get_full_name()}", request, "change")
                    res_json.append({'error': False, 'message': 'Perfiles actualizados.', 'reload': True})
                elif action == 'change_username':
                    user = gestion_listados.objetivo(request, 'pk')
                    form = ChangeUsernameForm(request.POST)
                    if not form.is_valid():
                        raise FormError(form)
                    if Usuario.objects.filter(username=form.cleaned_data['username']).exists():
                        raise ValueError("Ya existe un usuario con ese nombre de usuario.")
                    user.username = form.cleaned_data['username']
                    user.save(request)
                    log(f"Modifico nombre de usuario {user.username} - {user.get_full_name()}", request, "change")
                    res_json.append({'error': False, 'message': 'Nombre de usuario cambiado.', "reload": True})
                elif action == 'uploadUsers':
                    form = CargarUsuariosForm(request.POST, request.FILES)
                    if form.is_valid():
                        archivo = request.FILES['archivo']
                        workbook = load_workbook(archivo)
                        sheet = workbook[workbook.sheetnames[0]]
                        linea_lectura = 1
                        creados = 0
                        editado = 0
                        for rowx in sheet.iter_rows(min_row=2):
                            cols = [cell.value for cell in rowx]

                            if len(cols) < 3:
                                continue

                            apellidos = (cols[0] or '').strip().upper()
                            nombres = (cols[1] or '').strip().upper()
                            cedula = str(cols[2] or '').strip()

                            if not (nombres and apellidos and cedula):
                                continue

                            telefono = str(cols[3] or '').strip()
                            email = (cols[4] or '').strip()

                            if not Usuario.objects.filter(username=cedula).exists():
                                user = Usuario.objects.create_user(
                                    username=cedula,
                                    email=email,
                                    password=None,
                                    first_name=nombres,
                                    last_name=apellidos,
                                    telefono=telefono,
                                    documento=cedula,
                                    is_staff=True
                                )
                                creados += 1
                                transaction.on_commit(lambda nuevo=user: registro_seguro.enviar_clave_inicial(nuevo))
                            else:
                                user = Usuario.objects.get(username=cedula)
                                if not gestion_listados.puede_tocar(request.user, user):
                                    raise NameError(f"La fila {cedula} es una cuenta de administración: solo un "
                                                    f"superusuario puede cambiarla.")
                                user.documento = cedula
                                user.first_name = nombres
                                user.last_name = apellidos
                                user.telefono = telefono
                                user.email = email
                                editado += 1
                                user.status = True
                                user.is_active = True
                                user.save(request)
                            _success, resp = user.register_staff_user()
                            if not _success:
                                raise NameError(f"Error al registrar usuario {nombres} {apellidos}: {resp}")
                        log(f"Subió archivo de usuarios con {creados} creados y {editado} editados", request, "add")
                        messages.success(request, f"Creados: {creados}, Editados: {editado}")
                        res_json.append({'error': False, "reload": True})
                    else:
                        raise FormError(form)

        except ValueError as ex:
            res_json.append({'error': True,
                             "message": str(ex)
                             })
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            res_json.append({'error': True,
                             "message": f"Intente Nuevamente {ex}"
                             })
        return JsonResponse(res_json, safe=False)
    elif request.method == 'GET':
        if 'action' in request.GET:
            data["action"] = action = request.GET['action']
            bloqueo = gestion_listados.bloqueo_por_objetivo(request, action, model)
            if bloqueo is not None:
                return bloqueo
            if action in gestion_listados.ACCIONES_GET:
                return gestion_listados.atender_get(request, action, model)
            if action == 'add':
                form = Formulario()
                form.fields['provincia'].queryset = Provincia.objects.none()
                form.fields['ciudad'].queryset = Ciudad.objects.none()
                data["form"] = form
                return render(request, 'autenticacion/usuario/form.html', data)
            elif action == 'change':
                pk = gestion_listados.objetivo(request, 'pk').pk
                user = model.objects.get(pk=pk)
                data["pk"] = pk
                data["object"] = user
                form = Formulario(instance=user)
                if user.ciudad:
                    form.fields['provincia'].queryset = Provincia.objects.filter(status=True,
                                                                                 id=user.ciudad.provincia.id)
                    form.fields['ciudad'].queryset = Ciudad.objects.filter(status=True, id=user.ciudad.id)
                else:
                    form.fields['provincia'].queryset = Provincia.objects.none()
                    form.fields['ciudad'].queryset = Ciudad.objects.none()
                data["form"] = form
                return render(request, 'autenticacion/usuario/form.html', data)
            elif action == 'ver':
                pk = gestion_listados.objetivo(request, 'pk').pk
                user = model.objects.get(pk=pk)
                data["pk"] = pk
                data["object"] = user
                data["form"] = Formulario(instance=user, ver=True)
                return render(request, 'autenticacion/usuario/form.html', data)
            elif action =='manage_profile':
                data['id'] = id = gestion_listados.objetivo(request, 'pk').pk
                data['filtro'] = usuario = Usuario.objects.get(pk=id)
                titulo = f'Gestionar perfiles de {usuario.nombre_corto()}'
                form = ManageProfileForm()
                form.fields['perfil_administrativo'].initial = usuario.es_administrativo()
                form.fields['perfil_cliente'].initial = usuario.es_persona()
                form.fields['user_is_active'].initial = usuario.is_active
                data['form'] = form
                template = get_template("autenticacion/usuario/form_manage_profiles.html")
                return JsonResponse({"result": True, 'data': template.render(data), 'titulo': titulo})
            elif action =='change_username':
                try:
                    data['id'] = id = gestion_listados.objetivo(request, 'pk').pk
                    data['filtro'] = usuario = Usuario.objects.get(pk=id)
                    titulo = f'Cambiar nombre de usuario de {usuario.nombre_corto()}'
                    form = ChangeUsernameForm()
                    data['form'] = form
                    template = get_template("autenticacion/usuario/form_change_username.html")
                    return JsonResponse({"result": True, 'data': template.render(data), 'titulo': titulo})
                except Exception as ex:
                    return JsonResponse({"result": False, "message": f"Error: {ex}."})
            elif action == 'uploadUsers':
                try:
                    form = CargarUsuariosForm()
                    data['form'] = form
                    template = get_template("autenticacion/usuario/cargausuarios.html")
                    return JsonResponse({"result": True, 'data': template.render(data)})
                except Exception as ex:
                    return JsonResponse({"result": False, "message": f"Error: {ex}."})
            elif action == 'exportar_excel':
                from django.http import HttpResponse
                from .funciones_usuario import filtros_listado_usuarios, exportar_usuarios_excel
                filtros_x = filtros_listado_usuarios(request.GET)
                listado_x = (
                    model.objects.filter(filtros_x)
                    .filter(perfiladministrativo__isnull=False)
                    .prefetch_related('groups')
                    .order_by('last_name')
                    .distinct()
                )
                wb = exportar_usuarios_excel(listado_x)
                response = HttpResponse(
                    content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                )
                response['Content-Disposition'] = f'attachment; filename="usuarios_{date.today()}.xlsx"'
                wb.save(response)
                log(f"Exporto listado de usuarios a Excel ({listado_x.count()} filas)", request, "view")
                return response

        from .funciones_usuario import filtros_listado_usuarios

        grupoid, status_perfil, criterio, url_vars = request.GET.getlist('grupoid', ''), request.GET.get('status_perfil', ''), request.GET.get('criterio', ''), ''
        id, documento = request.GET.get('id', ''), request.GET.get('documento', '')

        if id:
            data['id'] = id
            url_vars += f'&id={id}'

        if documento:
            data['documento'] = documento
            url_vars += f'&documento={documento}'

        if status_perfil:
            data['status_perfil'] = status_perfil
            url_vars += f'&status_perfil={status_perfil}'

        if grupoid:
            data["grupoid"] = grupoid = list(map(lambda x: int(x), grupoid))
            for scl in grupoid:
                url_vars += "&grupoid={}".format(scl)

        if criterio:
            data['criterio'] = criterio
            url_vars += f'&criterio={criterio}'
        _, url_vars = gestion_listados.aplicar_filtro_acceso(request.GET, data, url_vars)
        data['ver'] = ver = gestion_listados.ver_administrativos(request.GET)
        data['opciones_ver'] = gestion_listados.VER_LISTADO_ADMINISTRATIVOS
        if request.GET.get('ver') == 'todos':
            url_vars += '&ver=todos'
        params = request.GET.copy()
        params['ver'] = ver

        # El Q de filtros vive en funciones_usuario.filtros_listado_usuarios —
        # misma fuente que exportar_excel y change_password_masivo.
        filtros = filtros_listado_usuarios(params)

        listado = model.objects.filter(filtros).filter(perfiladministrativo__isnull=False).distinct().prefetch_related(
            'groups', 'perfilpersona_set', 'perfiladministrativo_set')
        listado, url_vars = gestion_listados.aplicar_orden(request.GET, listado, data, url_vars)
        data["url_vars"] = url_vars
        data["list_count"] = listado.count()
        data['gruposrol'] = Group.objects.all()
        data['es_admin_plataforma'] = gestion_listados.es_administrador_plataforma(request.user)
        paginador(request, listado, 20, data, url_vars)
        gestion_listados.preparar_filas(data['listado'])
        get_filtros_anteriores(request, data, url_vars + '&page={}'.format(data['page'].number if data['listado'] else 1), en_paginador=True)
        return render(request, 'autenticacion/usuario/listado.html', data)
