import json
import sys
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.contrib import messages
from django.template.loader import get_template

from core.custom_forms import FormError
from crm.forms import PerfilNegocioIAForm, ProductoIAForm, ServicioIAForm, RespuestaEntrenadaIAForm, IndustriaForm, \
    ActividadEconomicaForm, AgentesIAForm, ApiKeyIAForm, MarcaForm, MaterialMarcaForm
from crm.models import PerfilNegocioIA, ProductoIA, ServicioIA, RespuestaEntrenadaIA, Industria, ActividadEconomica, \
    AgentesIA, DetalleAgentesAI, ApiKeyIA
from core.funciones import addData, secure_module, log
from crm import tema_resolucion, funciones_marca, funciones_marca_ia
from crm import equipos_marca as eq
from crm import equipos_marca_identidad as identidad

MENSAJE_CATALOGO = 'Las industrias y actividades económicas son catálogos de la plataforma: las agrega el administrador.'
ACCIONES_DE_LA_MARCA = ('guardar_tu_marca', 'detectar_colores', 'guardar_voz', 'guardar_tipografia', 'actualizar_perfil_negocio',
                        'addproducto', 'changeproducto', 'deleteproducto', 'addservicio', 'changeservicio',
                        'deleteservicio', 'addrespuesta', 'changerespuesta', 'deleterespuesta') + tuple(funciones_marca_ia.ACCIONES)


def _puede_editar_catalogos(usuario):
    """Industria y Actividad económica son catálogos de toda la plataforma (`PANTALLAS_SOLO_ADMINISTRATIVAS`): desde
    el Perfil de empresa solo el Administrador les agrega filas; un cliente elige entre las que hay."""
    from seguridad.perfiles import es_administrador_plataforma
    return es_administrador_plataforma(usuario)


def _del_perfil(modelo, perfil, pk):
    """Fila activa de `modelo` que pertenece al perfil del usuario; si es de otro perfil o no existe, «no encontrado»."""
    filtro = modelo.objects.filter(pk=pk, perfil=perfil, status=True).first()
    if filtro is None:
        raise ValueError('Registro no encontrado.')
    return filtro


@login_required
@secure_module
def perfil_empresa(request):
    data = {
        'titulo': 'Mi marca',
        'descripcion': 'Solo una vez. Con esto la IA ya puede crear tus publicaciones con tu nombre, tu logo y tus colores.',
        'ruta': request.path,
    }
    addData(request, data)

    try:
        perfil, _rol = eq.marca_del_usuario(request.user)
        if perfil is None:
            perfil, creado = PerfilNegocioIA.objects.get_or_create(usuario=request.user)

        if request.method == 'POST':
            res_json = []
            action = request.POST.get('action')
            if action == 'probar':
                return funciones_marca_ia.probar(request, perfil)
            try:
                with transaction.atomic():
                    if action in ACCIONES_DE_LA_MARCA:
                        eq.exigir_ajustar(request.user, perfil)
                    if action == 'guardar_tu_marca':
                        form = MarcaForm(request.POST, instance=perfil)
                        if not form.is_valid():
                            raise FormError(form)
                        form.save()
                        aviso = ''
                        if identidad.puede_colores(request.user, perfil) and request.POST.get('color_principal'):
                            logo = None
                            if request.FILES.get('logo'):
                                logo, _detectados = funciones_marca.preparar_logo(request.FILES['logo'])
                            _marca_equipo, base = eq.equipo_de(perfil)
                            aviso = identidad.guardar_colores(perfil, base, request, logo=logo)
                        log(f"Guardó su marca: {perfil.nombre_empresa}", request, 'change', obj=perfil.pk)
                        messages.success(request, "Tu marca quedó guardada. La IA ya la usa en tus publicaciones.")
                        if aviso:
                            messages.warning(request, aviso)
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'detectar_colores':
                        _archivo, detectados = funciones_marca.preparar_logo(request.FILES.get('logo'))
                        return JsonResponse({'result': True, 'colores': detectados})
                    elif action == 'guardar_voz':
                        form = MaterialMarcaForm(request.POST, instance=perfil)
                        if not form.is_valid():
                            raise FormError(form)
                        form.save()
                        funciones_marca.guardar_voz(perfil, request.POST, request.user)
                        log(f"Guardó el tono y los datos de su marca: {perfil.nombre_empresa}", request, 'change',
                            obj=perfil.pk)
                        messages.success(request, "Tono y datos de tu marca guardados.")
                        res_json.append({'error': False, 'reload': True, 'pestana': 'tono'})
                    elif action == 'guardar_tipografia':
                        if not funciones_marca.campo_disponible('PerfilNegocioIA', 'tipografia'):
                            raise ValueError('La tipografía todavía no está disponible.')
                        letra = request.POST.get('tipografia') or ''
                        if letra not in dict(funciones_marca.LETRAS):
                            raise ValueError('Elige una letra de la lista.')
                        perfil.tipografia = letra
                        perfil.save(request)
                        log(f"Eligió la letra «{letra}» para su marca", request, 'change', obj=perfil.pk)
                        messages.success(request, "Letra de tu marca guardada.")
                        res_json.append({'error': False, 'reload': True})
                    elif action in funciones_marca_ia.ACCIONES:
                        messages.success(request, funciones_marca_ia.guardar(action, perfil, request))
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'actualizar_perfil_negocio':
                        form = PerfilNegocioIAForm(request.POST, instance=perfil)
                        if form.is_valid():
                            with transaction.atomic():
                                form.save()
                                log(f"Usuario actualizó su perfil IA: {form.instance}", request, 'change')
                                messages.success(request, "Información guardada correctamente.")
                                res_json.append({'error': False, 'reload': True})
                        else:
                            raise FormError(form)
                    elif action == 'addproducto':
                        form = ProductoIAForm(request.POST, request=request)
                        if form.is_valid():
                            form.instance.perfil = perfil
                            form.save()
                            log(f"Registro un producto IA {form.instance.__str__()}", request, "add",
                                obj=form.instance.id)
                            res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'changeproducto':
                        filtro = _del_perfil(ProductoIA, perfil, int(request.POST['pk']))
                        form = ProductoIAForm(request.POST, instance=filtro, request=request)
                        if form.is_valid() and filtro:
                            form.save()
                            log(f"Edito un producto IA  {form.instance.__str__()}", request, "change",
                                obj=form.instance.id)
                            res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'deleteproducto':
                        filtro = _del_perfil(ProductoIA, perfil, int(request.POST['id']))
                        filtro.status = False
                        filtro.save(request)
                        log(f"Elimino un producto IA {filtro.__str__()}", request, "del", obj=filtro.id)
                        messages.success(request, f"Registro Eliminado")
                        res_json = {"error": False}
                    elif action == 'addservicio':
                        form = ServicioIAForm(request.POST, request=request)
                        if form.is_valid():
                            form.instance.perfil = perfil
                            form.save()
                            log(f"Registro un servicio IA {form.instance.__str__()}", request, "add",
                                obj=form.instance.id)
                            res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'changeservicio':
                        filtro = _del_perfil(ServicioIA, perfil, int(request.POST['pk']))
                        form = ServicioIAForm(request.POST, instance=filtro, request=request)
                        if form.is_valid() and filtro:
                            form.save()
                            log(f"Edito un servicio IA  {form.instance.__str__()}", request, "change",
                                obj=form.instance.id)
                            res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'deleteservicio':
                        filtro = _del_perfil(ServicioIA, perfil, int(request.POST['id']))
                        filtro.status = False
                        filtro.save(request)
                        log(f"Elimino un servicio IA {filtro.__str__()}", request, "del", obj=filtro.id)
                        messages.success(request, f"Registro Eliminado")
                        res_json = {"error": False}
                    elif action == 'addrespuesta':
                        form = RespuestaEntrenadaIAForm(request.POST, request=request)
                        if form.is_valid():
                            form.instance.perfil = perfil
                            form.save()
                            log(f"Registro un respuesta IA {form.instance.__str__()}", request, "add",
                                obj=form.instance.id)
                            res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'changerespuesta':
                        filtro = _del_perfil(RespuestaEntrenadaIA, perfil, int(request.POST['pk']))
                        form = RespuestaEntrenadaIAForm(request.POST, instance=filtro, request=request)
                        if form.is_valid() and filtro:
                            form.save()
                            log(f"Edito un respuesta IA  {form.instance.__str__()}", request, "change",
                                obj=form.instance.id)
                            res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'deleterespuesta':
                        filtro = _del_perfil(RespuestaEntrenadaIA, perfil, int(request.POST['id']))
                        filtro.status = False
                        filtro.save(request)
                        log(f"Elimino un respuesta IA {filtro.__str__()}", request, "del", obj=filtro.id)
                        messages.success(request, f"Registro Eliminado")
                        res_json = {"error": False}
                    elif action == 'add_new_industria':
                        if not _puede_editar_catalogos(request.user):
                            raise PermissionError(MENSAJE_CATALOGO)
                        form = IndustriaForm(request.POST, request=request)
                        if form.is_valid():
                            form.save()
                            log(f"Registro una industria {form.instance.__str__()}", request, "add",
                                obj=form.instance.id)
                            res_json.append({'error': False, 'reload': True, 'close_popup': True, 'message': 'Registro creado exitosamente'})
                        else:
                            raise FormError(form)
                    elif action == 'add_new_actividad':
                        if not _puede_editar_catalogos(request.user):
                            raise PermissionError(MENSAJE_CATALOGO)
                        form = ActividadEconomicaForm(request.POST, request=request)
                        if form.is_valid():
                            form.save()
                            log(f"Registro una actividad economica {form.instance.__str__()}", request, "add",
                                obj=form.instance.id)
                            res_json.append({'error': False, 'reload': True, 'close_popup': True, 'message': 'Registro creado exitosamente'})
                        else:
                            raise FormError(form)
                    elif action == 'guardar_tema':
                        tema = tema_resolucion.guardar_tema(
                            request,
                            (request.POST.get('primario') or '').strip(),
                            (request.POST.get('secundario') or '').strip(),
                        )
                        if tema['es_base']:
                            log("Volvió a los colores de la plataforma", request, 'change')
                            messages.success(request, "Listo: tu organización usa los colores de la plataforma.")
                        else:
                            log(f"Cambió los colores de su organización: {tema['primario']} y {tema['secundario']}",
                                request, 'change')
                            messages.success(request, "Colores guardados. Tu equipo los verá al recargar la página.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'restablecer_tema':
                        tema_resolucion.restablecer_tema(request)
                        log("Restableció los colores de su organización", request, 'change')
                        messages.success(request, "Listo: tu organización usa los colores de la plataforma.")
                        res_json.append({'error': False, 'reload': True})
            except PermissionError as ex:
                res_json.append({'error': True, "message": str(ex)})
            except eq.ErrorEquipo as ex:
                res_json.append({'error': True, "message": str(ex)})
            except ValueError as ex:
                res_json.append({'error': True, "message": str(ex)})
            except FormError as ex:
                res_json.append(ex.dict_error)
            except Exception as ex:
                line = sys.exc_info()[-1].tb_lineno
                res_json.append({'error': True, "message": f"Intente Nuevamente: {ex}"})
            return JsonResponse(res_json, safe=False)

        else:
            if 'action' in request.GET:
                data["action"] = action = request.GET['action']
                if action == 'addproducto':
                    try:
                        data["form"] = ProductoIAForm()
                        template = get_template("crm/perfil/producto/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action == 'changeproducto':
                    try:
                        pk = int(request.GET['id'])
                        filtro = _del_perfil(ProductoIA, perfil, pk)
                        data["filtro"] = filtro
                        data["form"] = ProductoIAForm(instance=filtro)
                        template = get_template("crm/perfil/producto/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action == 'addservicio':
                    try:
                        data["form"] = ServicioIAForm()
                        template = get_template("crm/perfil/servicio/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action == 'changeservicio':
                    try:
                        pk = int(request.GET['id'])
                        filtro = _del_perfil(ServicioIA, perfil, pk)
                        data["filtro"] = filtro
                        data["form"] = ServicioIAForm(instance=filtro)
                        template = get_template("crm/perfil/servicio/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action == 'addrespuesta':
                    try:
                        data["form"] = RespuestaEntrenadaIAForm()
                        template = get_template("crm/perfil/respuesta/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action == 'changerespuesta':
                    try:
                        pk = int(request.GET['id'])
                        filtro = _del_perfil(RespuestaEntrenadaIA, perfil, pk)
                        data["filtro"] = filtro
                        data["form"] = RespuestaEntrenadaIAForm(instance=filtro)
                        template = get_template("crm/perfil/respuesta/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action in ('add_new_industria', 'add_new_actividad') and not _puede_editar_catalogos(request.user):
                    return JsonResponse({"result": False, 'message': MENSAJE_CATALOGO}, status=403)
                elif action == 'add_new_industria':
                    try:
                        data['titulo'] = f'Formulario de Industria'
                        data["form"] = IndustriaForm()
                        return render(request, 'crm/industria/form_href.html', data)
                    except Exception as ex:
                        pass
                elif action == 'datos_popup_industria':
                    ids = json.loads(request.GET['ids'])
                    data["listado"] = listado = Industria.objects.filter(status=True)
                    if listado.exclude(id__in=ids).exists():
                        data["ids"] = list(listado.exclude(id__in=ids).values_list('id', flat=True))
                        template = get_template("crm/industria/popup.html")
                        json_content = template.render(data)
                        return JsonResponse({"result": True, 'data': json_content, 'nuevo_registro': True})
                    else:
                        return JsonResponse({"result": True, 'nuevo_registro': False})
                elif action == 'add_new_actividad':
                    try:
                        data['titulo'] = f'Formulario de Industria'
                        data["form"] = ActividadEconomicaForm()
                        return render(request, 'crm/actividad_economica/form_href.html', data)
                    except Exception as ex:
                        pass
                elif action == 'derivar_tema':
                    try:
                        return JsonResponse(tema_resolucion.respuesta_derivada(
                            request.GET.get('primario') or '', request.GET.get('secundario') or ''))
                    except ValueError as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action == 'datos_popup_actividad':
                    ids = json.loads(request.GET['ids'])
                    data["listado"] = listado = ActividadEconomica.objects.filter(status=True)
                    if listado.exclude(id__in=ids).exists():
                        data["ids"] = list(listado.exclude(id__in=ids).values_list('id', flat=True))
                        template = get_template("crm/actividad_economica/popup.html")
                        json_content = template.render(data)
                        return JsonResponse({"result": True, 'data': json_content, 'nuevo_registro': True})
                    else:
                        return JsonResponse({"result": True, 'nuevo_registro': False})

            data['marca'] = funciones_marca.datos_pantalla(perfil, request.user)
            data['form_marca'] = MarcaForm(instance=perfil)
            data['form_material'] = MaterialMarcaForm(instance=perfil)
            data['productos'] = funciones_marca.tarjetas(perfil.get_productos(), 'precio')
            data['servicios'] = funciones_marca.tarjetas(perfil.get_servicios(), 'precio_referencial')
            data['respuestas'] = perfil.get_respuestas()
            data['tema'] = tema_resolucion.datos_pantalla(request.user)
            data['puede_catalogos'] = _puede_editar_catalogos(request.user)
            data.update(funciones_marca_ia.datos_pantalla(perfil, request))
            data['abrir_material'] = request.GET.get('material') == '1'
    except Exception as ex:
        error_line = sys.exc_info()[-1].tb_lineno
        messages.error(request, f"Error inesperado: {ex} - Línea {error_line}")
        return redirect('/panel/')

    return render(request, 'crm/perfil/view.html', data)
