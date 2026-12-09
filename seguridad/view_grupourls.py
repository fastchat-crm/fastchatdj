import sys
from datetime import date
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import CharField, Value as V
from django.db.models.functions import Concat
from django.http import JsonResponse
from django.shortcuts import render, redirect

from core.custom_models import FormError
from core.funciones import addData, salva_auditoria, merge_values, secure_module, log
from core.funciones_adicionales import salva_logs
from seguridad.forms import GroupModuloForm
from seguridad.models import Modulo, ModuloGrupo, GroupModulo
from django.contrib import messages


def bloques_del_editor():
    """Lo que pinta el editor de roles, en pestañas: las secciones activas del menú, "Redes que ve este rol" (las llaves
    por red de `whatsapp.bandeja.llaves_por_tipo`, por tipo y red) y "Otras pantallas sin sección" (cualquier módulo
    activo que no esté en las dos anteriores). `fuera_de_secciones` son los ids de las dos últimas pestañas: el
    formulario los devuelve en `pintados` para decir que se mostraron (`modulos_al_guardar`)."""
    from whatsapp.bandeja import NOMBRE_RED, ICONO_RED, llaves_por_tipo
    secciones = list(ModuloGrupo.objects.filter(status=True).prefetch_related('modulos'))
    en_secciones = {modulo.id for seccion in secciones for modulo in seccion.modulos.all()}
    tipos = llaves_por_tipo()
    por_url = {}
    for modulo in Modulo.objects.filter(status=True, url__in=[llave for _tipo, filas in tipos for _red, llave in filas]).order_by('id'):
        por_url.setdefault(modulo.url.lower(), modulo)
    redes, fuera = [], set()
    for tipo, filas in tipos:
        casillas = [{'red': red, 'nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red], 'modulo': por_url.get(llave), 'url': llave}
                    for red, llave in filas]
        redes.append({'tipo': tipo, 'casillas': casillas})
        fuera.update(c['modulo'].id for c in casillas if c['modulo'] and c['modulo'].id not in en_secciones)
    otras = list(Modulo.objects.filter(status=True).exclude(id__in=en_secciones | fuera).order_by('nombre', 'id'))
    fuera.update(modulo.id for modulo in otras)
    return {'secciones': secciones, 'redes': redes, 'otras': otras, 'fuera_de_secciones': fuera}


def modulos_al_guardar(instancia, elegidos, pintados_fuera):
    """Módulos del rol al guardar. Lo que el formulario mostró se guarda como viene marcado: los módulos de las secciones
    activas del menú y, de las pestañas de redes y de otras pantallas, los ids que el formulario devuelve en `pintados`
    (`pintados_fuera`, cruzados con `bloques_del_editor`). Lo que no mostró se conserva como estaba (un formulario
    abierto antes de tener esas pestañas, o un módulo inactivo fuera de las secciones): guardar nunca quita en silencio
    lo que no se ve. Un módulo no mostrado que llega marcado se agrega."""
    fuera = bloques_del_editor()['fuera_de_secciones'] & set(pintados_fuera)
    no_mostrados = instancia.modulos.exclude(modulogrupo__status=True).exclude(id__in=fuera)
    return set(elegidos) | set(no_mostrados)


@login_required
@secure_module
def grupoUrlsView(request, pk, slug_name):
    group = GroupModulo.objects.get(pk=int(pk))
    data = {'titulo': 'Urls para el rol: {}'.format(group.group.name),
            'modulo': 'Urls para el rol: {}'.format(group.group.name),
            'ruta': request.path,
            'fecha': str(date.today()),
            'obj': group,
            "breadcums": [{"url": "/seguridad/grupo/", "nombre": "Roles de Usuario"}],
            }
    addData(request, data)
    model = GroupModulo
    Formulario = GroupModuloForm

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            with transaction.atomic():
                if action == 'add':
                    pass
                elif action == 'change':
                    instancia = model.objects.get(pk=int(request.POST['pk']))
                    form = Formulario(request.POST, instance=instancia, request=request)

                    if instancia:
                        try:
                            with transaction.atomic():
                                if form.is_valid():
                                    # No guardar directamente, solo actualizar los modulos
                                    pintados = [int(v) for v in request.POST.getlist('pintados') if v.isdigit()]
                                    instancia.modulos.set(modulos_al_guardar(instancia, form.cleaned_data['modulos'],
                                                                             pintados))
                                    instancia.save()

                                    log(f"Modificó módulos del grupo {instancia}", request, "change", obj=instancia.id)

                                    res_json.append({'error': False, "to": "/seguridad/grupo/"})
                                else:
                                    raise FormError(form)
                        except Exception as e:
                            transaction.rollback()
                            res_json.append({'error': True, "message": str(e)})
                    else:
                        raise FormError(form)


        except ValueError as ex:
            transaction.rollback()
            res_json.append({'error': True,
                             "message": str(ex)
                             })
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            transaction.rollback()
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
            if action == 'add':

                    pass
                    # data["form"] = form = Formulario(initial={"group": pk})
                    # data["qs_modulos"] = qs_modulos = form.fields["modulos"].queryset
                    # return render(request, 'seguridad/grupourls/form.html', data)

            elif action == 'change':
                modulo = model.objects.get(pk=pk)
                data["pk"] = pk
                form = Formulario(instance=modulo)
                # form.fields['group'].initial = modulo.group
                data["form"] = form
                qs_modulos = form.fields["modulos"].queryset
                bloques = bloques_del_editor()
                data["modulos_agrupados"] = bloques['secciones']
                data["redes_del_rol"] = bloques['redes']
                data["otras_sin_seccion"] = bloques['otras']
                data["modulos_seleccionados"] = modulos_seleccionados = list(modulo.modulos.all().values_list('id', flat=True))
                return render(request, 'seguridad/grupourls/form.html', data)


            elif action == 'ver':
                modulo = model.objects.get(pk=pk)
                data["pk"] = pk
                data["form"] = form = Formulario(instance=modulo, ver=True)
                qs_modulos = form.fields["modulos"].queryset
                data["modulos_seleccionados"] = modulos_seleccionados = modulo.modulos.all()
                return render(request, 'seguridad/grupourls/form.html', data)

            elif action == 'ver_modulos':
                modulo = model.objects.get(pk=pk)
                return JsonResponse(list(modulo.modulos.all().order_by('orden').annotate(nombres=Concat('orden', V(', '), 'nombre', V(' ('), 'url', V(')'), output_field=CharField())).values('nombres')), safe=False)

            # criterio, filtros, url_vars = request.GET.get('criterio', '').strip(), Q(status=True), ''
            # if criterio:
            #     filtros = filtros & Q(nombre__icontains=criterio)
            #     data["criterio"] = criterio
            #     url_vars += '&criterio=' + criterio
            # modulos = ModuloGrupo.objects.filter(filtros)
            # data["url_vars"] = url_vars
            # paginador(request, modulos.order_by('prioridad'), 10, data)
            # return render(request, 'seguridad/modulogrupo/listado.html', data)
