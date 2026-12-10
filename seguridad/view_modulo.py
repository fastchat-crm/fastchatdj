import sys
from datetime import date
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render, redirect

from core.custom_models import FormError
from core.funciones import addData, paginador, salva_auditoria, secure_module, redirectAfterPostGet, log
from core.funciones_adicionales import salva_logs
from seguridad.forms import ModuloForm
from seguridad import funciones_arbol_url
from seguridad.models import PERFILES_MODULO, Modulo
from django.contrib import messages


@login_required
@secure_module
def modulo(request):
    data = {
        'titulo': 'Árbol de URLs',
        'modulo': 'Url',
        'ruta': request.path,
        'fecha': str(date.today())
    }
    addData(request, data)
    model = Modulo
    Formulario = ModuloForm

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            with transaction.atomic():
                if action == 'add':

                    form = Formulario(request.POST, request=request)
                    if form.is_valid():
                        form.save()
                        log(f"Agrego modulo {form.instance.__str__()}", request, "add", obj=form.instance.id)

                        res_json.append({'error': False,
                                         "to": redirectAfterPostGet(request)
                                         })
                    else:
                        raise FormError(form)

                elif action == 'change':

                    modulo = model.objects.get(pk=int(request.POST['pk']))

                    form = Formulario(request.POST, instance=modulo, request=request)
                    if form.is_valid():
                        form.save()
                        log(f"Modifico modulo {form.instance.__str__()}", request, "change", obj=form.instance.id)

                        res_json.append({'error': False,
                                         "to": redirectAfterPostGet(request)
                                         })
                    else:
                        raise FormError(form)

                elif action == 'delete':

                    modulo = model.objects.get(pk=int(request.POST['id']))

                    modulo.status = False
                    modulo.save(request)
                    log(f"Elimino modulo {modulo.__str__()}", request, "del")

                    return redirect(redirectAfterPostGet(request))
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
            if action == 'add':

                data["form"] = Formulario()
                return render(request, 'seguridad/modulo/form.html', data)

            elif action == 'change':

                pk = int(request.GET['pk'])
                modulo = model.objects.get(pk=pk)
                data["pk"] = pk
                data["form"] = Formulario(instance=modulo)
                return render(request, 'seguridad/modulo/form.html', data)

            elif action == 'ver':

                pk = int(request.GET['pk'])
                modulo = model.objects.get(pk=pk)
                data["pk"] = pk
                data["form"] = Formulario(instance=modulo, ver=True)
                return render(request, 'seguridad/modulo/form.html', data)

        from fastchatdj.urls import urls_sistema
        filtros = funciones_arbol_url.leer_filtros(request.GET)
        data["filtros"] = filtros
        data["criterio"] = filtros['criterio']
        data["hay_filtros"] = funciones_arbol_url.hay_filtros(filtros)
        data["perfiles"] = PERFILES_MODULO
        data["roles"] = funciones_arbol_url.roles_disponibles()
        data["aplicaciones_sistema"] = [{'nombre': app['nombre'], 'url': app['url']} for app in urls_sistema]
        data["aplicaciones"] = funciones_arbol_url.arbol_urls(filtros, urls_sistema)
        return render(request, 'seguridad/modulo/listado.html', data)
