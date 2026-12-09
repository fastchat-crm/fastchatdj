import json
import sys
from datetime import date
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.db.models import CharField, Value as V, Q, Prefetch
from django.db.models.functions import Concat
from django.http import JsonResponse
from django.shortcuts import render, redirect

from core.custom_models import FormError
from core.funciones import addData, paginador, salva_auditoria, merge_values, secure_module, redirectAfterPostGet, log
from core.funciones_adicionales import ordenar_modulos_url, salva_logs
from seguridad.forms import ModuloGrupoForm
from seguridad.models import GroupModulo, ModuloGrupo, Modulo
from seguridad.perfiles import (ADMINISTRATIVO, CLAVE_CACHE_RUTAS, CLIENTE, GRUPO_ADMINISTRACION, NOMBRES,
                                es_ruta_administrativa, rutas_administrativas)
from django.contrib import messages

# Filtro Perfil del listado. En esta pantalla el perfil Normal se llama "Cliente" (como lo nombra el dueño).
PERFILES_FILTRO = {CLIENTE: 'Cliente', ADMINISTRATIVO: NOMBRES[ADMINISTRATIVO]}
MENSAJE_PANTALLA_NO_VALIDA = 'Una de las pantallas elegidas llegó con un formato no válido. Recarga la página e intenta de nuevo.'


def leer_pantalla(valor):
    """Un valor de `c_modulos` del árbol de form.html y form_modal.html: JSON {"nombre", "url", "orden"}.
    Se lee como dato, nunca como código; si no es un dict con esos tipos lanza ValueError y no se guarda nada."""
    try:
        datos = json.loads(valor)
    except (TypeError, ValueError, RecursionError):
        raise ValueError(MENSAJE_PANTALLA_NO_VALIDA)
    if not isinstance(datos, dict):
        raise ValueError(MENSAJE_PANTALLA_NO_VALIDA)
    url, nombre, orden = datos.get('url'), datos.get('nombre'), datos.get('orden')
    if not (isinstance(url, str) and url.startswith('/') and len(url) <= 100
            and isinstance(nombre, str) and nombre.strip() and len(nombre) <= 100
            and isinstance(orden, int) and not isinstance(orden, bool) and 0 <= orden <= 100000):
        raise ValueError(MENSAJE_PANTALLA_NO_VALIDA)
    return {'url': url, 'nombre': nombre, 'orden': orden}


class CambioPorConfirmar(Exception):
    """El guardado cambiaría las pantallas de un rol que no es Administrador: se guarda solo con `confirmar_cambio`."""

    def __init__(self, cambios):
        super().__init__('Cambio por confirmar')
        self.cambios = cambios


TITULO_CONFIRMAR = 'Este cambio cambia lo que ven otros roles'
MENSAJE_NO_GUARDADO = 'No se pudo guardar la sección y no se cambió nada. Intenta de nuevo; si sigue fallando, avisa a soporte.'
CAMPO_CONFIRMAR = 'confirmar_cambio'


def _texto_pantallas(pantallas):
    return ', '.join(f'{nombre} ({url})' for nombre, url in pantallas)


def respuesta_por_confirmar(cambios):
    """409 con el aviso (rol y pantallas) que la pantalla muestra antes de volver a enviar con `confirmar_cambio=1`."""
    filas = [{'rol': c['rol'], 'gana': [f'{n} ({u})' for n, u in c['gana']], 'pierde': [f'{n} ({u})' for n, u in c['pierde']]}
             for c in cambios]
    lineas = []
    for c in cambios:
        if c['gana']:
            lineas.append(f"Rol «{c['rol']}» gana: {_texto_pantallas(c['gana'])}.")
        if c['pierde']:
            lineas.append(f"Rol «{c['rol']}» pierde: {_texto_pantallas(c['pierde'])}.")
    return JsonResponse({'error': True, 'confirmar': True, 'titulo': TITULO_CONFIRMAR, 'cambios': filas,
                         'message': ' '.join(lineas)}, status=409)


def roles_no_administrador():
    """[(nombre, [ids de módulo])] de los roles que no son Administrador (sus permisos no cambian al guardar)."""
    return [(gm.group.name, list(gm.modulos.values_list('id', flat=True)))
            for gm in GroupModulo.objects.exclude(group__name=GRUPO_ADMINISTRACION).select_related('group').order_by('id')]


def revisar_cambio(antes, roles, confirmado):
    """Dentro de la transacción del guardado: pide confirmación si cambian las pantallas de un rol que no es
    Administrador (decisión del dueño, 2026-12-08). Ordenar, renombrar, cambiar el icono o mover pantallas entre
    secciones pasan siempre: el rechazo por la lista fija de rutas administrativas se quitó el 2026-12-09 (pedido del
    dueño). Lanzar la excepción deshace el guardado."""
    from seguridad.arbol_modulos import foto, impacto_de_cambio
    impacto = impacto_de_cambio(antes, foto(), roles)
    if impacto['roles'] and not confirmado:
        raise CambioPorConfirmar(impacto['roles'])


def urls_del_arbol():
    """URLs que el árbol de form.html y form_modal.html puede marcar (`fastchatdj.urls.urls_sistema`)."""
    from fastchatdj.urls import urls_sistema
    urls = set()
    for app in urls_sistema:
        urls.add('/{}'.format(app['url']))
        for sub in app['sub_urls'] or ():
            urls.add('/{}{}'.format(app['url'], sub['url']))
    return urls


def perfil_de_pantalla(pantalla, rutas):
    """Marca la pantalla con su perfil (`perfiles.es_ruta_administrativa`) y el nombre que se muestra."""
    pantalla.perfil = ADMINISTRATIVO if es_ruta_administrativa(pantalla.url, rutas) else CLIENTE
    pantalla.perfil_nombre = PERFILES_FILTRO[pantalla.perfil]
    return pantalla


@login_required
@secure_module
def modulo_grupo(request):
    data = {
        'titulo': 'Grupos de Url',
        'modulo': 'Grupos de Urls',
        'ruta': request.path,
        'fecha': str(date.today())
    }
    addData(request, data)
    model = ModuloGrupo
    Formulario = ModuloGrupoForm

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            if action == 'add':

                form = Formulario(request.POST, request=request)
                if form.is_valid():
                    try:
                        from seguridad.arbol_modulos import foto
                        antes, roles = foto(), roles_no_administrador()
                        with transaction.atomic():
                            form.save()
                            mod_lista = request.POST.getlist('c_modulos', [])
                            for ml in mod_lista:
                                datos = leer_pantalla(ml)
                                mod = Modulo.objects.filter(url=datos["url"])
                                if mod.exists():
                                    # Una pantalla que ya existe conserva su orden: el `orden` del árbol es su posición
                                    # en la lista de URL de su app, no en el menú, y reescribirlo desordenaba el menú.
                                    mod_obj = mod.first()
                                else:
                                    mod_obj = Modulo.objects.create(orden=datos["orden"], nombre=datos["nombre"],
                                                                    url=datos["url"])
                                form.instance.modulos.add(mod_obj)
                            revisar_cambio(antes, roles, request.POST.get(CAMPO_CONFIRMAR) == '1')
                            log(f"Agrego modulo grupo {form.instance.__str__()}", request, "add", obj=form.instance.id)

                            res_json.append({'error': False,
                                             "to": redirectAfterPostGet(request)
                                             })
                        cache.delete(CLAVE_CACHE_RUTAS)
                    except CambioPorConfirmar as aviso:
                        return respuesta_por_confirmar(aviso.cambios)
                    except ValueError as e:
                        res_json.append({'error': True,
                                         "message": str(e)
                                         })
                    except Exception as ex:
                        salva_logs(request, __file__, request.method, action, type(ex).__name__,
                                   'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
                        res_json.append({'error': True, 'message': MENSAJE_NO_GUARDADO})
                else:
                    raise FormError(form)

            elif action == 'change':

                modulo = ModuloGrupo.objects.get(pk=int(request.POST['pk']))

                form = Formulario(request.POST, instance=modulo, request=request)
                if form.is_valid():
                    try:
                        from seguridad.arbol_modulos import foto
                        antes, roles = foto(), roles_no_administrador()
                        # El árbol del formulario solo marca las URL de `urls_sistema`: las demás pantallas de la
                        # sección (p. ej. las de `?tab=` o /conversaciones/) no se pueden desmarcar ahí y se conservan.
                        arbol = urls_del_arbol()
                        conservar = [m for m in modulo.modulos.all() if m.url not in arbol]
                        with transaction.atomic():
                            form.save()
                            if conservar:
                                form.instance.modulos.add(*conservar)
                            mod_lista = request.POST.getlist('c_modulos', [])
                            for ml in mod_lista:
                                datos = leer_pantalla(ml)
                                mod = Modulo.objects.filter(url=datos["url"])
                                if mod.exists():
                                    # Una pantalla que ya existe conserva su orden: el `orden` del árbol es su posición
                                    # en la lista de URL de su app, no en el menú, y reescribirlo desordenaba el menú.
                                    mod_obj = mod.first()
                                else:
                                    mod_obj = Modulo.objects.create(orden=datos["orden"], nombre=datos["nombre"],
                                                                    url=datos["url"])
                                form.instance.modulos.add(mod_obj)
                            revisar_cambio(antes, roles, request.POST.get(CAMPO_CONFIRMAR) == '1')
                            log(f"Modifico modulo grupo {form.instance.__str__()}", request, "change", obj=form.instance.id)

                            res_json.append({'error': False,
                                             "to": redirectAfterPostGet(request)
                                             })
                        cache.delete(CLAVE_CACHE_RUTAS)
                    except CambioPorConfirmar as aviso:
                        return respuesta_por_confirmar(aviso.cambios)
                    except ValueError as e:
                        res_json.append({'error': True,
                                         "message": str(e)
                                         })
                    except Exception as ex:
                        salva_logs(request, __file__, request.method, action, type(ex).__name__,
                                   'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
                        res_json.append({'error': True, 'message': MENSAJE_NO_GUARDADO})
                else:
                    raise FormError(form)

            elif action == 'cambiar_prioridades':
                import json as _json
                cambios = _json.loads(request.POST.get('cambios', '[]'))
                with transaction.atomic():
                    for c in cambios:
                        ModuloGrupo.objects.filter(pk=int(c['id']), status=True).update(
                            prioridad=int(c.get('prioridad', 0))
                        )
                log(f"Prioridades actualizadas: {len(cambios)} grupo(s)", request, "change")
                return JsonResponse({'error': False, 'message': f'{len(cambios)} prioridad(es) actualizada(s).'})

            elif action == 'delete':

                modulo = ModuloGrupo.objects.get(pk=int(request.POST['id']))

                try:
                    from seguridad.arbol_modulos import foto
                    antes, roles = foto(), roles_no_administrador()
                    with transaction.atomic():
                        modulo.status = False
                        modulo.save(request)
                        revisar_cambio(antes, roles, request.POST.get(CAMPO_CONFIRMAR) == '1')
                        log(f"Elimino modulo grupo {modulo.__str__()}", request, "del")
                        res_json={"error":False}
                    cache.delete(CLAVE_CACHE_RUTAS)
                except CambioPorConfirmar as aviso:
                    return respuesta_por_confirmar(aviso.cambios)
                except ValueError as e:
                    messages.error(request, str(e))
                except Exception as ex:
                    salva_logs(request, __file__, request.method, action, type(ex).__name__,
                               'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
                    res_json = {'error': True, 'message': MENSAJE_NO_GUARDADO}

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

                data["form"] = form = Formulario()
                qs_modulos = form.fields["modulos"].queryset
                ordenar_modulos_url(data, qs_modulos)
                return render(request, 'seguridad/modulogrupo/form.html', data)

            elif action == 'change':

                pk = int(request.GET['pk'])
                modulo = ModuloGrupo.objects.get(pk=pk)
                data["pk"] = pk
                data["form"] = form = Formulario(instance=modulo)
                qs_modulos = form.fields["modulos"].queryset
                data["modulos_seleccionados"] = modulos_seleccionados = list(
                    modulo.modulos.all().values_list('url', flat=True))
                ordenar_modulos_url(data, qs_modulos, modulos_seleccionados)
                return render(request, 'seguridad/modulogrupo/form.html', data)

            elif action == 'ver':

                pk = int(request.GET['pk'])
                modulo = ModuloGrupo.objects.get(pk=pk)
                data["pk"] = pk
                data["form"] = form = Formulario(instance=modulo, ver=True)
                qs_modulos = form.fields["modulos"].queryset
                data["modulos_seleccionados"] = modulos_seleccionados = list(
                    modulo.modulos.all().values_list('url', flat=True))
                ordenar_modulos_url(data, qs_modulos, modulos_seleccionados)
                return render(request, 'seguridad/modulogrupo/form.html', data)

            elif action == 'change_modal':

                pk = int(request.GET['pk'])
                modulo = ModuloGrupo.objects.get(pk=pk)
                data["pk"] = pk
                data["action"] = 'change'
                data["form"] = form = Formulario(instance=modulo)
                qs_modulos = form.fields["modulos"].queryset
                data["modulos_seleccionados"] = modulos_seleccionados = list(
                    modulo.modulos.all().values_list('url', flat=True))
                ordenar_modulos_url(data, qs_modulos, modulos_seleccionados)
                return render(request, 'seguridad/modulogrupo/form_modal.html', data)

            elif action == 'ver_modulos':
                pk = int(request.GET['pk'])
                modulo = ModuloGrupo.objects.get(pk=pk)
                return JsonResponse(list(modulo.modulos.all().order_by('orden').annotate(
                    nombres=Concat('orden', V(', '), 'nombre', V(' ('), 'url', V(')'),
                                   output_field=CharField())).values('nombres')), safe=False)

        criterio, filtros, url_vars = request.GET.get('criterio', '').strip(), Q(status=True), ''
        if criterio:
            filtros = filtros & Q(nombre__icontains=criterio)
            data["criterio"] = criterio
            url_vars += '&criterio=' + criterio
        rutas = rutas_administrativas()
        perfil = request.GET.get('perfil', '').strip()
        if perfil not in PERFILES_FILTRO:
            perfil = ''
        if perfil:
            # Una sección entra en un perfil si tiene al menos una pantalla activa de ese perfil (puede entrar en los dos).
            secciones = {
                seccion_id for seccion_id, url in ModuloGrupo.modulos.through.objects.filter(
                    modulogrupo__status=True, modulo__status=True).values_list('modulogrupo_id', 'modulo__url')
                if es_ruta_administrativa(url, rutas) == (perfil == ADMINISTRATIVO)
            }
            filtros = filtros & Q(pk__in=secciones)
            url_vars += '&perfil=' + perfil
        data["perfil_filtro"] = perfil
        data["perfiles_filtro"] = PERFILES_FILTRO.items()
        modulos = ModuloGrupo.objects.filter(filtros).prefetch_related(
            Prefetch('modulos', queryset=Modulo.objects.order_by('orden'), to_attr='pantallas'))
        data["url_vars"] = url_vars
        paginador(request, modulos.order_by('prioridad'), 20, data, url_vars)
        for seccion in data.get('listado') or []:
            for pantalla in seccion.pantallas:
                perfil_de_pantalla(pantalla, rutas)
            seccion.pantallas_del_filtro = [p for p in seccion.pantallas if p.status and p.perfil == perfil] \
                if perfil else seccion.pantallas
        data["fuera_del_menu"] = [
            pantalla for pantalla in (
                perfil_de_pantalla(p, rutas)
                for p in Modulo.objects.filter(status=True).exclude(modulogrupo__status=True).order_by('nombre', 'url'))
            if not perfil or pantalla.perfil == perfil
        ]
        return render(request, 'seguridad/modulogrupo/listado.html', data)
