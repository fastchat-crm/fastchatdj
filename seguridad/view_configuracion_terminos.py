import re
import sys
from datetime import date, datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.template.loader import render_to_string

from core.custom_models import FormError
from core.funciones import addData, secure_module, log
from core.funciones_adicionales import salva_logs
from seguridad.forms import ConfiguracionTerminosForm
from seguridad.html_seguro import sanear_html
from seguridad.landing_config import guardar_politica_privacidad, politica_privacidad, registrar_actualizacion_legal
from seguridad.models import Configuracion
from seguridad.view_configuracion import MENSAJE_SIN_PERMISO, puede_editar_configuracion


def _normalizar(html):
    return re.sub(r'\s+', ' ', re.sub(r'>\s+<', '><', html or '')).strip()


def privacidad_de_fabrica():
    return sanear_html(render_to_string('public/privacidad_texto.html'))


@login_required
@secure_module
def confiTerminos(request):
    if Configuracion.objects.count() == 0:
        return redirect('/admin/seguridad/configuracion/add/')
    confi = Configuracion.get_instancia()

    data = {
        'titulo': 'Términos y privacidad {}'.format(confi.nombre_empresa),
        'modulo': 'Configuración',
        'ruta': request.path,
        'fecha': str(date.today())
    }
    addData(request, data)
    model = Configuracion
    Formulario = ConfiguracionTerminosForm
    nombre_app, nombre_model = model._meta.app_label, model._meta.model_name
    if request.method == 'POST':
        res_json = []
        if 'action' in request.POST:
            action = request.POST["action"]
            if not puede_editar_configuracion(request):
                return JsonResponse({'error': True, 'message': MENSAJE_SIN_PERMISO}, status=403)
            try:
                with transaction.atomic():
                    if action == 'change':
                            anterior = confi.terminosycondiciones or ''
                            form = Formulario(request.POST, request.FILES, instance=confi, request=request)
                            if form.is_valid():
                                obj = form.save()
                                if (obj.terminosycondiciones or '') != anterior:
                                    registrar_actualizacion_legal(request)
                                if 'politica_privacidad' in request.POST:
                                    privacidad = form.cleaned_data.get('politica_privacidad') or ''
                                    if _normalizar(privacidad) == _normalizar(privacidad_de_fabrica()):
                                        privacidad = ''
                                    propia = politica_privacidad()
                                    if _normalizar(privacidad) != _normalizar(propia['html'] if propia else ''):
                                        guardar_politica_privacidad(privacidad, request)
                                        log("Modifico la politica de privacidad", request, "change", obj=obj.id)
                                if request.FILES.get('archivo_manual'):
                                    obj.fecha_reg_manual = datetime.now()
                                    obj.save()
                                log(f"Modifico Terminos {form.instance.__str__()}", request, "change",obj=form.instance.id)
                                res_json.append({'error': False,
                                                 "to": request.path
                                                 })
                                messages.success(request, "Modificado correctamente.")
                            else:
                                raise FormError(form)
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
        propia = politica_privacidad()
        data["form"] = Formulario(instance=confi, initial={
            'politica_privacidad': propia['html'] if propia else privacidad_de_fabrica()})
        data["pk"] = confi.pk
        data["puede_editar"] = puede_editar_configuracion(request)
        return render(request, 'seguridad/configuracion/form_terminos.html', data)
