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
from crm.models import REDES_REFERENCIA
from crm.models import PerfilNegocioIA, ProductoIA, ServicioIA, RespuestaEntrenadaIA, Industria, ActividadEconomica, \
    AgentesIA, DetalleAgentesAI, ApiKeyIA
from core.funciones import addData, secure_module, log
from crm import funciones_aprender_marca, funciones_correcciones, funciones_marca, funciones_marca_ia, funciones_referencias, ia_disponible
from crm import funciones_manual_marca as manual_marca
from crm import equipos_marca_motor as motor
from core.funciones_adicionales import salva_logs
from crm import equipos_marca as eq
from crm import marcas
from crm import equipos_marca_identidad as identidad

MENSAJE_CATALOGO = 'Las industrias y actividades económicas son catálogos de la plataforma: las agrega el administrador.'
ACCIONES_DE_LA_MARCA = ('guardar_tu_marca', 'detectar_colores', 'guardar_voz', 'guardar_tipografia', 'actualizar_perfil_negocio',
                        'addproducto', 'changeproducto', 'deleteproducto', 'addservicio', 'changeservicio',
                        'deleteservicio', 'addrespuesta', 'changerespuesta', 'deleterespuesta', 'guardar_manual',
                        'aplicar_manual', 'descartar_manual', 'quitar_archivo_manual', 'crear_marca', 'renombrar_marca',
                        'usar_por_defecto', 'baja_marca', 'asignar_cuentas', 'agregar_referencia',
                        'importar_referencia', 'quitar_referencia', 'aplicar_aprendizaje',
                        'descartar_aprendizaje', 'interruptor_correcciones',
                        'quitar_correccion') + tuple(funciones_marca_ia.ACCIONES)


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

    ficha = None
    try:
        perfil, _rol = marcas.marca_activa(request.user)
        if perfil is None:
            perfil, creado = PerfilNegocioIA.objects.get_or_create(usuario=request.user)
        marca_sel = (marcas.marca_del_cliente(perfil, request.POST.get('marca') or request.GET.get('marca'))
                     or marcas.marca_por_defecto(perfil))
        ficha = marcas.fijar(marca_sel)
        varias = len(marcas.marcas_de(perfil)) > 1
        data['ruta'] = f'{request.path}?marca={marca_sel.pk}'

        if request.method == 'POST':
            res_json = []
            action = request.POST.get('action')
            if action == 'probar':
                return funciones_marca_ia.probar(request, perfil)
            if action == 'leer_manual':
                try:
                    eq.exigir_ajustar(request.user, perfil)
                    _marca_equipo, base = eq.equipo_de(perfil)
                    if request.FILES or request.POST.get('detalles') is not None:
                        with transaction.atomic():
                            manual_marca.guardar(perfil, base, request.FILES.get('pdf'), request.FILES.getlist('imagenes'),
                                                 request.POST.get('detalles'), request.user)
                            log(f"Guardó el manual de su marca: {perfil.nombre_empresa}", request, 'change', obj=perfil.pk)
                    manual_marca.leer(perfil, base, request.user)
                    log(f"Pidió a la IA leer el manual de su marca: {perfil.nombre_empresa}", request, 'change', obj=perfil.pk)
                    messages.success(request, "La IA leyó tu manual. Revisa la propuesta y marca lo que quieres guardar.")
                    res_json.append({'error': False, 'reload': True})
                except (eq.ErrorEquipo, motor.ErrorMotor, ValueError) as ex:
                    res_json.append({'error': True, 'message': ia_disponible.mensaje(ex, request)})
                except Exception as ex:
                    salva_logs(request, __file__, request.method, action, type(ex).__name__,
                               'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
                    res_json.append({'error': True, 'message': 'No se pudo leer el manual. Intenta de nuevo.'})
                return JsonResponse(res_json, safe=False)
            if action == 'aprender_de_mis_posts':
                try:
                    eq.exigir_ajustar(request.user, perfil)
                    _marca_equipo, base = eq.equipo_de(perfil)
                    borrador = funciones_aprender_marca.aprender(perfil, base, request.user)
                    log(f"Pidió a la IA aprender de sus publicaciones de «{marca_sel.nombre}» ({borrador['referencias']})",
                        request, 'change', obj=marca_sel.pk)
                    messages.success(request, "La IA leyó tus publicaciones. Revisa lo que propone y marca lo que quieres guardar.")
                    res_json.append({'error': False, 'reload': True})
                except (eq.ErrorEquipo, motor.ErrorMotor, ValueError) as ex:
                    res_json.append({'error': True, 'message': ia_disponible.mensaje(ex, request)})
                except Exception as ex:
                    salva_logs(request, __file__, request.method, action, type(ex).__name__,
                               'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
                    res_json.append({'error': True, 'message': 'No se pudo leer tus publicaciones. Intenta de nuevo.'})
                return JsonResponse(res_json, safe=False)
            try:
                with transaction.atomic():
                    if action in ACCIONES_DE_LA_MARCA:
                        eq.exigir_ajustar(request.user, perfil)
                    if action == 'guardar_tu_marca':
                        form = MarcaForm(request.POST, instance=perfil)
                        if not form.is_valid():
                            raise FormError(form)
                        marcas.guardar_identidad(marca_sel, request.user.id,
                                                 nombre=form.cleaned_data['nombre_empresa'],
                                                 descripcion=form.cleaned_data['descripcion_empresa'])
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
                        datos = form.cleaned_data
                        marcas.guardar_identidad(marca_sel, request.user.id,
                                                 industria_id=datos['industria'].pk if datos['industria'] else None,
                                                 actividad_id=datos['actividad'].pk if datos['actividad'] else None,
                                                 publico_objetivo=datos['publico_objetivo'],
                                                 sitio_web=datos['sitio_web'], localidad=datos['localidad'])
                        perfil.refresh_from_db()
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
                        marcas.guardar_identidad(marca_sel, request.user.id, tipografia=letra)
                        log(f"Eligió la letra «{letra}» para su marca", request, 'change', obj=perfil.pk)
                        messages.success(request, "Letra de tu marca guardada.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'crear_marca':
                        origen = request.POST.get('copiar_de') or ''
                        copiar = marcas.marca_del_cliente(perfil, origen) if origen else None
                        if origen and copiar is None:
                            raise ValueError('Elige una de tus marcas para copiar.')
                        nueva = marcas.crear_marca(perfil, request.POST.get('nombre'), request.user.id, copiar_de=copiar)
                        log(f"Creó la marca «{nueva.nombre}»", request, 'add', obj=nueva.pk)
                        messages.success(request, f"Marca «{nueva.nombre}» creada. Sigue con el paso 2: su logo y sus colores.")
                        res_json.append({'error': False, 'to': f'{request.path}?marca={nueva.pk}#mm-form-marca'})
                    elif action == 'renombrar_marca':
                        anterior = marca_sel.nombre
                        marcas.renombrar(marca_sel, request.POST.get('nombre'), request.user.id)
                        log(f"Renombró la marca «{anterior}» a «{marca_sel.nombre}»", request, 'change', obj=marca_sel.pk)
                        messages.success(request, "Nombre de la marca guardado.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'usar_por_defecto':
                        marcas.usar_por_defecto(marca_sel, request)
                        log(f"Dejó «{marca_sel.nombre}» como marca por defecto", request, 'change', obj=marca_sel.pk)
                        messages.success(request, f"«{marca_sel.nombre}» es ahora tu marca por defecto.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'baja_marca':
                        nombre = marca_sel.nombre
                        marcas.dar_de_baja(marca_sel, request.user.id)
                        log(f"Dio de baja la marca «{nombre}»", request, 'del', obj=marca_sel.pk)
                        messages.success(request, f"Marca «{nombre}» dada de baja. Sus cuentas usan ahora la marca por defecto.")
                        res_json.append({'error': False, 'to': request.path})
                    elif action == 'asignar_cuentas':
                        cambios = marcas.asignar_cuentas(marca_sel, request.POST.getlist('cuentas'), request.user.id)
                        log(f"Asignó cuentas a la marca «{marca_sel.nombre}» ({cambios} cambios)", request, 'change',
                            obj=marca_sel.pk)
                        messages.success(request, f"Cuentas de «{marca_sel.nombre}» guardadas.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'agregar_referencia':
                        referencia = funciones_referencias.agregar(marca_sel, request.POST.get('red'),
                                                                   request.POST.get('texto'), request.POST.get('nota'),
                                                                   request.user.id)
                        log(f"Agregó una publicación de referencia a «{marca_sel.nombre}»", request, 'add', obj=referencia.pk)
                        messages.success(request, "Publicación agregada. La IA la toma como ejemplo de estilo.")
                        res_json.append({'error': False, 'reload': True, 'pestana': 'referencias'})
                    elif action == 'importar_referencia':
                        referencia = funciones_referencias.agregar_del_historial(marca_sel, request.POST.get('importada'),
                                                                                 request.POST.get('nota'), request.user.id)
                        log(f"Eligió del historial una publicación de referencia para «{marca_sel.nombre}»", request,
                            'add', obj=referencia.pk)
                        messages.success(request, "Publicación agregada desde tu historial.")
                        res_json.append({'error': False, 'reload': True, 'pestana': 'referencias'})
                    elif action == 'aplicar_aprendizaje':
                        _marca_equipo, base = eq.equipo_de(perfil)
                        guardados = funciones_aprender_marca.aplicar(perfil, base, request.POST.getlist('aceptar'), request.user)
                        log(f"Aceptó de lo aprendido de sus publicaciones: {', '.join(guardados)}", request, 'change',
                            obj=marca_sel.pk)
                        messages.success(request, f"Guardado: {', '.join(guardados)}. La IA ya escribe así.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'descartar_aprendizaje':
                        _marca_equipo, base = eq.equipo_de(perfil)
                        funciones_aprender_marca.descartar(perfil, base, request.user)
                        log(f"Descartó lo aprendido de sus publicaciones en «{marca_sel.nombre}»", request, 'change',
                            obj=marca_sel.pk)
                        messages.success(request, "Propuesta descartada. No se cambió nada.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'interruptor_correcciones':
                        _marca_equipo, base = eq.equipo_de(perfil)
                        encendido = request.POST.get('encendido') == '1'
                        funciones_correcciones.cambiar_interruptor(perfil, base, encendido, request.user)
                        log(f"{'Encendió' if encendido else 'Apagó'} «Aprender de mis correcciones» en «{marca_sel.nombre}»",
                            request, 'change', obj=marca_sel.pk)
                        messages.success(request, "Listo: la IA aprende de lo que corriges." if encendido else
                                         "Listo: la IA ya no aprende de lo que corriges.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'quitar_correccion':
                        _marca_equipo, base = eq.equipo_de(perfil)
                        funciones_correcciones.quitar(perfil, base, request.POST.get('id'), request.user)
                        log(f"Quitó una corrección aprendida de «{marca_sel.nombre}»", request, 'del', obj=marca_sel.pk)
                        messages.success(request, "Corrección quitada. La IA ya no la usa.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'quitar_referencia':
                        referencia = funciones_referencias.quitar(marca_sel, request.POST.get('id'), request.user.id)
                        log(f"Quitó una publicación de referencia de «{marca_sel.nombre}»", request, 'del', obj=referencia.pk)
                        messages.success(request, "Publicación quitada de tus referencias.")
                        res_json.append({'error': False, 'reload': True, 'pestana': 'referencias'})
                    elif action == 'guardar_manual':
                        _marca_equipo, base = eq.equipo_de(perfil)
                        manual_marca.guardar(perfil, base, request.FILES.get('pdf'), request.FILES.getlist('imagenes'),
                                             request.POST.get('detalles'), request.user)
                        log(f"Guardó el manual de su marca: {perfil.nombre_empresa}", request, 'change', obj=perfil.pk)
                        messages.success(request, "Manual de marca guardado.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'aplicar_manual':
                        _marca_equipo, base = eq.equipo_de(perfil)
                        guardados = manual_marca.aplicar(perfil, base, request.POST.getlist('aceptar'), request.user)
                        log(f"Aceptó del manual de marca: {', '.join(guardados)}", request, 'change', obj=perfil.pk)
                        messages.success(request, f"Guardado: {', '.join(guardados)}. La IA ya lo usa en tus publicaciones.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'descartar_manual':
                        _marca_equipo, base = eq.equipo_de(perfil)
                        manual_marca.descartar(perfil, base, request.user)
                        log(f"Descartó la propuesta del manual de marca: {perfil.nombre_empresa}", request, 'change',
                            obj=perfil.pk)
                        messages.success(request, "Propuesta descartada. No se cambió nada.")
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'quitar_archivo_manual':
                        _marca_equipo, base = eq.equipo_de(perfil)
                        nombre = manual_marca.quitar_archivo(perfil, base, request.POST.get('id'), request.user)
                        log(f"Quitó «{nombre}» del manual de su marca", request, 'del', obj=perfil.pk)
                        res_json = {'error': False}
                    elif action in funciones_marca_ia.ACCIONES:
                        messages.success(request, funciones_marca_ia.guardar(action, perfil, request))
                        res_json.append({'error': False, 'reload': True})
                    elif action == 'actualizar_perfil_negocio':
                        form = PerfilNegocioIAForm(request.POST, instance=perfil)
                        if form.is_valid():
                            with transaction.atomic():
                                form.save()
                                marcas.actualizar_desde_el_perfil(perfil, request.user.id)
                                log(f"Usuario actualizó su perfil IA: {form.instance}", request, 'change')
                                messages.success(request, "Información guardada correctamente.")
                                res_json.append({'error': False, 'reload': True})
                        else:
                            raise FormError(form)
                    elif action == 'addproducto':
                        form = ProductoIAForm(request.POST, request.FILES, request=request, varias_marcas=varias)
                        if form.is_valid():
                            form.instance.perfil = perfil
                            form.instance.marca = funciones_marca.marca_del_catalogo(form, marca_sel)
                            form.save()
                            log(f"Registro un producto IA {form.instance.__str__()}", request, "add",
                                obj=form.instance.id)
                            res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'changeproducto':
                        filtro = _del_perfil(ProductoIA, perfil, int(request.POST['pk']))
                        form = ProductoIAForm(request.POST, request.FILES, instance=filtro, request=request,
                                              varias_marcas=varias)
                        if form.is_valid() and filtro:
                            form.instance.marca = funciones_marca.marca_del_catalogo(form, marca_sel)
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
                        form = ServicioIAForm(request.POST, request.FILES, request=request, varias_marcas=varias)
                        if form.is_valid():
                            form.instance.perfil = perfil
                            form.instance.marca = funciones_marca.marca_del_catalogo(form, marca_sel)
                            form.save()
                            log(f"Registro un servicio IA {form.instance.__str__()}", request, "add",
                                obj=form.instance.id)
                            res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'changeservicio':
                        filtro = _del_perfil(ServicioIA, perfil, int(request.POST['pk']))
                        form = ServicioIAForm(request.POST, request.FILES, instance=filtro, request=request,
                                              varias_marcas=varias)
                        if form.is_valid() and filtro:
                            form.instance.marca = funciones_marca.marca_del_catalogo(form, marca_sel)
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
                        data["form"] = ProductoIAForm(varias_marcas=varias)
                        template = get_template("crm/perfil/producto/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action == 'changeproducto':
                    try:
                        pk = int(request.GET['id'])
                        filtro = _del_perfil(ProductoIA, perfil, pk)
                        data["filtro"] = filtro
                        data["form"] = ProductoIAForm(instance=filtro, varias_marcas=varias)
                        template = get_template("crm/perfil/producto/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action == 'addservicio':
                    try:
                        data["form"] = ServicioIAForm(varias_marcas=varias)
                        template = get_template("crm/perfil/servicio/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action == 'changeservicio':
                    try:
                        pk = int(request.GET['id'])
                        filtro = _del_perfil(ServicioIA, perfil, pk)
                        data["filtro"] = filtro
                        data["form"] = ServicioIAForm(instance=filtro, varias_marcas=varias)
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

            data['perfil'] = perfil
            data['marca'] = funciones_marca.datos_pantalla(perfil, request.user)
            data['marca_sel'] = marca_sel
            data['ruta_base'] = request.path
            data['marcas_lista'] = marcas.marcas_de(perfil)
            data['cuentas_marca'] = funciones_marca.cuentas_de_la_marca(perfil, marca_sel)
            data['pasos'] = funciones_marca.pasos_de_la_marca(perfil, marca_sel, data['cuentas_marca'])
            data['referencias'] = funciones_referencias.de_la_marca(marca_sel)
            data['referencias_candidatas'] = funciones_referencias.candidatas(marca_sel)
            data['referencias_maximo'] = funciones_referencias.MAXIMO
            data['referencias_redes'] = REDES_REFERENCIA
            data['aprender'] = funciones_aprender_marca.datos_pantalla(perfil)
            data['correcciones'] = funciones_correcciones.datos_pantalla(perfil)
            data['form_marca'] = MarcaForm(instance=perfil, initial=funciones_marca.inicial_marca(marca_sel))
            data['form_material'] = MaterialMarcaForm(instance=perfil, initial=funciones_marca.inicial_material(marca_sel))
            data['productos'] = funciones_marca.tarjetas(marcas.productos_de(marca_sel), 'precio')
            data['servicios'] = funciones_marca.tarjetas(marcas.servicios_de(marca_sel), 'precio_referencial')
            data['respuestas'] = perfil.get_respuestas()
            data['puede_catalogos'] = _puede_editar_catalogos(request.user)
            data.update(funciones_marca_ia.datos_pantalla(perfil, request))
            data['manual'] = manual_marca.datos_pantalla(perfil, request.user)
    except Exception as ex:
        error_line = sys.exc_info()[-1].tb_lineno
        messages.error(request, f"Error inesperado: {ex} - Línea {error_line}")
        return redirect('/panel/')
    finally:
        marcas.soltar(ficha)

    return render(request, 'crm/perfil/view.html', data)
