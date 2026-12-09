import sys
from datetime import date, datetime

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.forms import modelform_factory
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.template.loader import render_to_string

from core import tema_organizacion as colores
from core import tema_plantilla as plantilla
from core.custom_models import FormError
from core.funciones import addData, salva_auditoria, secure_module, log, remover_caracteres_especiales_unicode, \
    generar_nombre
from core.funciones_adicionales import salva_logs
from crm import tema_resolucion
from public import registro_seguro
from seguridad import landing_config
from seguridad.eliminacion_datos import solicitudes_recibidas
from seguridad.forms import ConfiguracionForm, PESTANAS_CONFIGURACION, PESTANAS_CONFIGURACION_POR_ID, \
    CAMPOS_ARCHIVO_CONFIGURACION
from seguridad.models import Configuracion
from seguridad.perfiles import ADMINISTRATIVO, perfil_activo

MENSAJE_SIN_PERMISO = 'Solo un superusuario con el perfil administrativo puede cambiar la configuración.'
MENSAJE_SIN_CONFIGURACION = ('La configuración del sitio todavía no está creada. '
                             'Pide a la administración de la plataforma que la cree.')


def sin_configuracion(request):
    """Todavía no hay `Configuracion`: el superusuario va a crearla en el admin de Django (el único que entra, auditoría
    M4); a los demás, un aviso claro en su inicio en vez de mandarlos a un admin que no los deja pasar."""
    from django.contrib import messages
    if request.user.is_superuser:
        return redirect('/admin/seguridad/configuracion/add/')
    messages.error(request, MENSAJE_SIN_CONFIGURACION)
    return redirect('/panel/')


def puede_editar_configuracion(request):
    """Cambiar la configuración (y subir archivos) es solo del superusuario en perfil administrativo."""
    usuario = getattr(request, 'user', None)
    return bool(getattr(usuario, 'is_superuser', False)) and perfil_activo(request) == ADMINISTRATIVO


def formulario_de(pestana):
    """Formulario con solo los campos de la pestaña: guardarla no toca los campos de las demás."""
    return modelform_factory(Configuracion, form=ConfiguracionForm, fields=pestana['campos'])


def pestanas_con_campos(form):
    return [dict(pestana, campos=[form[c] for c in pestana['campos'] if c in form.fields])
            for pestana in PESTANAS_CONFIGURACION]


def _html_campos(pestana, confi, puede_editar):
    form = formulario_de(pestana)(instance=confi)
    contexto = {'pestana': dict(pestana, campos=[form[c] for c in pestana['campos']]), 'puede_editar': puede_editar}
    return render_to_string('seguridad/configuracion/_campos.html', contexto)


def _accion_landing(request, action, confi):
    contexto = {'puede_editar': True}
    try:
        if action == 'landing_subir_imagen':
            imagen = landing_config.subir_imagen(request.POST.get('clave'), request.FILES.get('foto'),
                                                 request.POST.get('alt'), request)
            log('Publicó la foto «{}» del landing'.format(imagen['titulo']), request, 'change')
            return JsonResponse({'error': False, 'message': 'Foto publicada en el landing.', 'html': render_to_string(
                'seguridad/configuracion/_landing_imagen.html', dict(contexto, imagen=imagen))})
        if action == 'landing_quitar_imagen':
            imagen = landing_config.quitar_imagen(request.POST.get('clave'), request)
            log('Quitó la foto «{}» del landing'.format(imagen['titulo']), request, 'del')
            return JsonResponse({'error': False, 'message': 'Foto quitada: el landing vuelve a mostrar la foto de fábrica.',
                                 'html': render_to_string('seguridad/configuracion/_landing_imagen.html',
                                                          dict(contexto, imagen=imagen))})
        if action == 'landing_guardar':
            landing = landing_config.guardar_landing(request.POST, request.FILES, request, confi)
            log('Editó la configuración del landing', request, 'change')
            return JsonResponse({'error': False, 'message': 'Guardaste los cambios del landing.',
                                 'html_testimonios': render_to_string('seguridad/configuracion/_testimonios.html',
                                                                      dict(contexto, landing=landing))})
        return JsonResponse({'error': True, 'message': 'Acción no reconocida.'}, status=400)
    except landing_config.ErrorLanding as ex:
        return JsonResponse({'error': True, 'message': str(ex), 'form': [{k: v} for k, v in ex.campos.items()]})
    except Exception as ex:
        salva_logs(request, __file__, request.method, action, type(ex).__name__,
                   'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
        return JsonResponse({'error': True, 'message': 'No se pudo guardar. Intenta de nuevo.'})


def _html_colores(puede_editar):
    contexto = {'colores': tema_resolucion.datos_plataforma(), 'puede_editar': puede_editar}
    return render_to_string('seguridad/configuracion/_colores_campos.html', contexto)


def _accion_colores(request):
    """Guarda los colores de la plataforma (pestaña Colores). Los de la plantilla borran lo guardado.
    Devuelve la pestaña fresca y la hoja que debe ver ahora quien guardó."""
    datos = {campo: (request.POST.get(campo) or '').strip() for campo in ('primario', 'secundario')}
    errores = {campo: 'Escríbelo como #RRGGBB, por ejemplo {}.'.format(plantilla.DEFECTO[campo])
               for campo, valor in datos.items() if colores.normalizar_hex(valor) is None}
    if errores:
        return JsonResponse({'error': True, 'message': 'Revisa los colores marcados.',
                             'form': [{campo: mensaje} for campo, mensaje in errores.items()]})
    try:
        with transaction.atomic():
            tema = tema_resolucion.guardar_plataforma(request, datos['primario'], datos['secundario'])
            if tema['es_defecto']:
                log('Volvió a los colores originales de la plataforma', request, 'change')
                mensaje = 'Listo: la plataforma volvió a los colores originales.'
            else:
                log('Cambió los colores de la plataforma: {} y {}'.format(tema['primario'], tema['secundario']), request, 'change')
                mensaje = 'Guardaste los colores de la plataforma. Las organizaciones con colores propios siguen viendo los suyos.'
            vigentes = tema_resolucion.colores_efectivos_sin_cache(request.user)
        return JsonResponse({'error': False, 'message': mensaje, 'html': _html_colores(True),
                             'tema_css_url': tema_resolucion.url_hoja(*vigentes) if vigentes else ''})
    except Exception as ex:
        salva_logs(request, __file__, request.method, 'colores_guardar', type(ex).__name__,
                   'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
        return JsonResponse({'error': True, 'message': 'No se pudo guardar. Intenta de nuevo.'})


def _contexto_acceso(puede_editar):
    return {'registro_abierto': registro_seguro.registro_abierto(), 'puede_editar': puede_editar,
            'registro_vigencia_horas': registro_seguro.VIGENCIA_HORAS, 'registro_altas_ip': registro_seguro.ALTAS_POR_IP_DIA}


def _accion_registro(request):
    """Pestaña Acceso: abre o cierra el registro público (fila `registro_publico_abierto` de ParametroSistema)."""
    abierto = request.POST.get('registro_abierto') == 'on'
    try:
        with transaction.atomic():
            registro_seguro.guardar_registro_abierto(abierto)
            log('{} el registro público'.format('Abrió' if abierto else 'Cerró'), request, 'change')
    except Exception as ex:
        salva_logs(request, __file__, request.method, 'registro_guardar', type(ex).__name__,
                   'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
        return JsonResponse({'error': True, 'message': 'No se pudo guardar. Intenta de nuevo.'})
    mensaje = ('Listo: el registro público quedó abierto.' if abierto else
               'Listo: el registro público quedó cerrado. /register/ explica cómo pedir una cuenta.')
    return JsonResponse({'error': False, 'message': mensaje,
                         'html': render_to_string('seguridad/configuracion/_acceso_campos.html', _contexto_acceso(True))})


def _colores_derivados(request):
    """Vista previa en vivo de la pestaña Colores: avisos, contrastes y muestra. No guarda nada."""
    try:
        return JsonResponse(tema_resolucion.respuesta_derivada(
            request.GET.get('primario') or '', request.GET.get('secundario') or ''))
    except ValueError as ex:
        return JsonResponse({'result': False, 'message': str(ex)})


@login_required
@secure_module
def configuracion(request):
    if request.method == 'GET' and request.GET.get('action') == 'colores_derivar':
        return _colores_derivados(request)
    if Configuracion.objects.count() == 0:
        return sin_configuracion(request)
    confi = Configuracion.get_instancia()

    data = {
        'titulo': 'Configuración del sitio',
        'modulo': 'Configuración',
        'ruta': request.path,
        'fecha': str(date.today())
    }
    addData(request, data)
    model = Configuracion
    Formulario = ConfiguracionForm
    puede_editar = puede_editar_configuracion(request)

    if request.method == 'POST':
        res_json = []
        if 'action' in request.POST:
            action = request.POST["action"]
            if action == 'estado_tika':
                from agents_ai.rag.tika_client import ping_tika
                url_prueba = (request.POST.get('url') or '').strip() if puede_editar else ''
                if not url_prueba and not getattr(confi, 'tika_activo', False):
                    return JsonResponse({'state': True, 'estado': {
                        'activo': False, 'error': 'Servicio Tika desactivado en la configuración.'
                    }})
                estado = ping_tika(url=url_prueba or None)
                return JsonResponse({'state': True, 'estado': estado})
            if not puede_editar:
                return JsonResponse({'error': True, 'message': MENSAJE_SIN_PERMISO}, status=403)
            if action.startswith('landing_'):
                return _accion_landing(request, action, confi)
            if action == 'colores_guardar':
                return _accion_colores(request)
            if action == 'registro_guardar':
                return _accion_registro(request)
            try:
                with transaction.atomic():
                    if action == 'eliminar_icono':
                        c = model.objects.get(pk=int(request.POST["pk"]))
                        c.ico = ''
                        c.save(request)
                        log(f"Elimino icono {c.nombre_empresa}", request, "del")

                        return JsonResponse({'state': True})
                    elif action == 'eliminar_logo':
                        c = model.objects.get(pk=int(request.POST["pk"]))
                        c.logo_sistema = ''
                        c.save(request)
                        log(f"Elimino logo {c.nombre_empresa}", request, "del")
                        return JsonResponse({'state': True})
                    elif action == 'eliminar_logo_white':

                        c = model.objects.get(pk=int(request.POST["pk"]))
                        c.logo_sistema_white = ''
                        c.save(request)
                        log(f"Elimino logo {c.nombre_empresa}", request, "del")
                        return JsonResponse({'state': True})
                    elif action == 'eliminar_fondo_perfil':

                        c = model.objects.get(pk=int(request.POST["pk"]))
                        c.fondo_perfil = ''
                        c.save(request)
                        log(f"Elimino fondo perfil {c.nombre_empresa}", request, "del")
                        return JsonResponse({'state': True})
                    elif action == 'eliminar_banner_login':

                        c = model.objects.get(pk=int(request.POST["pk"]))
                        c.banner_login = ''
                        c.save(request)
                        log(f"Elimino banner login {c.nombre_empresa}", request, "del")
                        return JsonResponse({'state': True})
                    elif action == 'change':
                        pestana = PESTANAS_CONFIGURACION_POR_ID.get(request.POST.get('pestana', ''))
                        if pestana is None:
                            return JsonResponse({'error': True, 'message': 'No se sabe qué pestaña guardar. Recarga la página e inténtalo de nuevo.'}, status=400)
                        if not pestana['campos']:
                            raise ValueError('Esa pestaña no se guarda con este botón.')
                        form = formulario_de(pestana)(request.POST, request.FILES, instance=confi, request=request)
                        if form.is_valid():
                            for campo in CAMPOS_ARCHIVO_CONFIGURACION:
                                if campo in request.FILES and campo in form.fields:
                                    file = request.FILES[campo]
                                    nombredocumento = remover_caracteres_especiales_unicode(campo)
                                    file._name = generar_nombre(nombredocumento, file._name)
                                    setattr(form.instance, campo, file)
                            form.instance.save(request=request, update_fields=list(form.fields))
                            log(f"Editó la configuración del sitio (pestaña {pestana['nombre']})", request, "change",
                                obj=form.instance.id)
                            res_json.append({'error': False,
                                             'message': 'Guardaste los cambios de {}.'.format(pestana['nombre']),
                                             'html': _html_campos(pestana, form.instance, puede_editar)})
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
        data["form"] = form = Formulario(instance=confi)
        data["pk"] = confi.pk
        data["pestanas"] = pestanas_con_campos(form)
        data["landing"] = landing_config.datos_pestana(confi)
        data["solicitudes_eliminacion"] = solicitudes_recibidas()
        data["colores"] = tema_resolucion.datos_plataforma()
        data["puede_editar"] = puede_editar
        data.update(_contexto_acceso(puede_editar))
        return render(request, 'seguridad/configuracion/form.html', data)
    return None
