import sys
from datetime import date
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.template.loader import get_template

from area_geografica.models import Provincia, Ciudad
from core.custom_models import FormError
from core.funciones import addData, paginador, salva_auditoria, secure_module, redirectAfterPostGet, codnombre, log, \
    get_filtros_anteriores
from core.funciones_adicionales import salva_logs
from .forms import UserForm, PersonaForm, ManageProfileForm, ChangeUsernameForm
from django.contrib import messages
from public import registro_seguro

from . import gestion_listados
from .models import Usuario, PerfilAdministrativo, PerfilPersona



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
def personasView(request):
    data = {
        'titulo': 'Clientes',
        'descripcion': 'Crear, Editar y Eliminar Clientes, Proveedores, etc.',
        'modulo': 'Autenticación',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)
    model = Usuario
    Formulario = PersonaForm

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
                        acceso = gestion_listados.dar_acceso_cliente(request, obj)
                        if acceso['error']:
                            raise NameError(acceso['message'])
                        log(f"Registro nueva persona {obj.username} - {obj.get_full_name()}", request, "add", obj=form.instance.id)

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
                        form.instance.get_client()
                        log(f"Edito persona {form.instance.username} - {form.instance.get_full_name()}", request,
                            "change", obj=form.instance.id)
                        messages.success(request, "Modificado correctamente.")
                        res_json.append({'error': False,
                                         "to": redirectAfterPostGet(request)
                                         })
                    else:
                        raise FormError(form)
                elif action == 'crearperfiladm':
                    user = gestion_listados.objetivo(request, 'id')
                    if not user.es_administrativo():
                        if PerfilAdministrativo.objects.filter(usuario=user).exists():
                            perfil_ = PerfilAdministrativo.objects.get(usuario=user)
                            perfil_.status = True
                            perfil_.save(request)
                            log(f"Perfil administrativo habilitado {user.get_full_name()}", request, "add")
                        else:
                            perfil_ = PerfilAdministrativo(usuario=user)
                            perfil_.save(request)
                            log(f"Creo perfil administrativo {user.get_full_name()}", request, "add")
                        res_json.append({'error': False, 'message': 'Perfil administrativo habilitado.', "reload": True})
                    else:
                        raise NameError(f"Usuario ya cuenta con perfil administrativo")
                elif action == 'delete':
                    user = gestion_listados.objetivo(request, 'id')
                    if user.pk == request.user.pk:
                        raise ValueError('No puedes desactivar tu propia cuenta.')
                    user.is_active = False
                    user.status = False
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
                    perfil_ = PerfilAdministrativo.objects.get(usuario=user)
                    perfil_.status = False
                    perfil_.save(request)
                    log(f"Inhabilitado perfil administrativo {user.get_full_name()}", request, "del")
                    messages.success(request, "Perfil administrativo inhabilitado.")
                    res_json={"error":False}
                elif action == 'activate':
                    user = gestion_listados.objetivo(request, 'id')
                    user.is_active = True
                    user.status = True
                    user.save(request)
                    log(f"Habilito persona {user.username} - {user.get_full_name()}", request, "add")
                    res_json.append({'error': False, 'message': 'Usuario activado.', 'reload': True})
                elif action == 'change_password':
                    user = gestion_listados.objetivo(request, 'pk')
                    error = registro_seguro.error_de_clave(request.POST.get("password") or '', user, temporal=True)
                    if error:
                        raise ValueError(error)
                    user.set_password(request.POST["password"])
                    user.cambio_clave = True
                    user.save(request)
                    log(f"Cambio contraseña persona {user.username} - {user.get_full_name()}", request, "change")
                    res_json.append({'error': False, 'reload': True,
                                     'message': "Contraseña de {} ({}) cambiada.".format(user.get_full_name(),
                                                                                       user.username)})
                elif action == 'eliminar_foto':
                    user = gestion_listados.objetivo(request, 'pk')
                    user.foto = ""
                    user.save(request)
                    log(f"Elimino foto {user.username} - {user.get_full_name()}", request, "del")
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
                    cliente = user.get_client()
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
        except ValueError as ex:
            res_json.append({'error': True,
                             "message": str(ex)
                             })
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            salva_logs(request, __file__, request.method,
                       action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            res_json.append({'error': True,
                             "message": "Intente Nuevamente"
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
                return render(request, 'autenticacion/personas/form.html', data)

            elif action == 'ficha':
                # Ficha de solo lectura del cliente (propuestas/modelo_perfiles.md): sus cuentas por red y su estado
                # y cuántos usuarios atiende cada red; nada de su contenido, para eso está "Entrar como".
                from seguridad import migas
                from seguridad.resumen_plataforma import ficha_cliente
                pk = request.GET.get('pk', '')
                cliente = None
                if pk.isascii() and pk.isdigit():
                    cliente = model.objects.filter(pk=int(pk), perfilpersona__isnull=False).first()
                if cliente is None:
                    messages.error(request, 'No se encontró ese cliente.')
                    return redirect(request.path)
                data['cliente'] = cliente
                data['titulo'] = 'Ficha del cliente'
                data['descripcion'] = 'Cuentas por red y equipo, de solo lectura'
                data.update(ficha_cliente(cliente))
                from seguridad.perfiles import es_administrador_plataforma
                if es_administrador_plataforma(request.user):
                    from crm.claves_defecto import contexto_cliente
                    from crm.models import PerfilNegocioIA
                    perfil_ia = PerfilNegocioIA.objects.filter(usuario=cliente).first()
                    if perfil_ia is not None:
                        data.update(contexto_cliente(perfil_ia))
                data['puede_suplantar'] = request.user.is_superuser and cliente.is_active and cliente.pk != request.user.pk
                data['migas'] = migas.con_titulo(data.get('migas'), cliente.get_full_name() or cliente.username,
                                                 request.path)
                return render(request, 'autenticacion/personas/ficha.html', data)

            elif action == 'ver':

                pk = gestion_listados.objetivo(request, 'pk').pk
                user = model.objects.get(pk=pk)
                data["pk"] = pk
                data["object"] = user
                data["form"] = Formulario(instance=user, ver=True)
                return render(request, 'autenticacion/personas/form.html', data)

            elif action == 'manage_profile':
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

        status_perfil, criterio, filtros, url_vars = request.GET.get('status_perfil', ''), request.GET.get('criterio', ''), Q(id__gt=0), ''
        id, documento = request.GET.get('id', ''), request.GET.get('documento', '')

        if id:
            data['id'] = id
            url_vars += f'&id={id}'
            filtros = filtros & Q(id=id)

        if documento:
            data['documento'] = documento
            url_vars += f'&documento={documento}'
            filtros = filtros & Q(documento=documento)

        if status_perfil:
            data['status_perfil'] = status_perfil
            url_vars += f'&status_perfil={status_perfil}'
            if status_perfil == '1':
                filtros = filtros & Q(status=True)
            if status_perfil == '0':
                filtros = filtros & Q(status=False)


        # Filtro por criterio (nombre, apellido, username)
        if criterio:
            data['criterio'] = criterio
            url_vars += f'&criterio={criterio}'
            palabras = criterio.strip().split()
            q_obj = Q()

            if len(palabras) == 1:
                palabra = palabras[0]
                q_obj |= Q(first_name__icontains=palabra)
                q_obj |= Q(last_name__icontains=palabra)
                q_obj |= Q(username__icontains=palabra)
                q_obj |= gestion_listados.q_criterio_id(palabra)

            elif 2 <= len(palabras) <= 4:
                # Generar todas las combinaciones posibles de los términos
                from itertools import permutations

                for combo in permutations(palabras, len(palabras)):
                    # Vamos alternando los campos entre first_name y last_name
                    sub_q = Q()
                    for i, palabra in enumerate(combo):
                        if i % 2 == 0:
                            sub_q &= Q(first_name__icontains=palabra)
                        else:
                            sub_q &= Q(last_name__icontains=palabra)
                    q_obj |= sub_q

            else:
                # Fallback: solo usar las 3 primeras para evitar combinaciones excesivas
                q_obj &= (Q(first_name__icontains=palabras[0]) &
                          Q(last_name__icontains=palabras[1]) &
                          Q(last_name__icontains=palabras[2]))

            filtros &= q_obj
        q_acceso, url_vars = gestion_listados.aplicar_filtro_acceso(request.GET, data, url_vars)
        listado = model.objects.filter(filtros & q_acceso).filter(perfilpersona__isnull=False).distinct().prefetch_related(
            'groups', 'perfilpersona_set', 'perfiladministrativo_set')
        listado, url_vars = gestion_listados.aplicar_orden(request.GET, listado, data, url_vars)
        data["url_vars"] = url_vars
        data["list_count"] = listado.count()
        data['es_admin_plataforma'] = gestion_listados.es_administrador_plataforma(request.user)
        paginador(request, listado, 20, data, url_vars)
        gestion_listados.preparar_filas(data['listado'])
        get_filtros_anteriores(request, data, url_vars + '&page={}'.format(data['page'].number if data['listado'] else 1), en_paginador=True)
        return render(request, 'autenticacion/personas/listado.html', data)
