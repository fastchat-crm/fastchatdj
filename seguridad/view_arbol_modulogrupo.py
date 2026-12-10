import sys
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render

from core.funciones import addData, log, secure_module
from core.funciones_adicionales import salva_logs
from seguridad import funciones_arbol_url
from seguridad.models import PERFILES_MODULO


@login_required
@secure_module
def arbol_modulo_grupo(request):
    data = {'titulo': 'Árbol de grupos',
            'modulo': 'Grupos de Urls',
            'ruta': request.path,
            'ruta_val': request.path,
            'group': 'Seguridad',
            'fecha': str(date.today())
            }
    addData(request, data)

    if request.method == 'POST':
        action = request.POST.get('action', '')
        if action == 'cambiar_lugar_grupo':
            try:
                cambios = funciones_arbol_url.leer_cambios(request.POST.getlist('c_modulos', []))
                with transaction.atomic():
                    hechos = funciones_arbol_url.mover_modulos(cambios, request.user)
                    for hecho in hechos:
                        log(f"Movió el módulo {hecho.modulo} de {', '.join(hecho.de) or 'ninguna sección'} a "
                            f"{hecho.destino.nombre} (orden {hecho.orden_antes} -> {hecho.modulo.orden})",
                            request, 'change', obj=hecho.modulo.id)
                if hechos:
                    messages.success(request, f"Se movió el módulo: {len(hechos)} cambio(s) de sección u orden guardados.")
                else:
                    messages.info(request, "No hubo cambios: el módulo ya estaba en esa sección y posición.")
            except ValueError as ex:
                messages.error(request, str(ex))
            except Exception as ex:
                salva_logs(request, __file__, request.method, action, type(ex).__name__,
                           'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
                messages.error(request, "No se pudo mover el módulo. Inténtalo de nuevo.")
        return redirect(request.path)

    filtros = funciones_arbol_url.leer_filtros(request.GET)
    data['filtros'] = filtros
    data['hay_filtros'] = funciones_arbol_url.hay_filtros(filtros)
    data['perfiles'] = PERFILES_MODULO
    data['roles'] = funciones_arbol_url.roles_disponibles()
    data['bloques'], data['secciones_mover'] = funciones_arbol_url.arbol_grupos(filtros)
    return render(request, 'seguridad/modulogrupo/listado_arbol.html', data)
