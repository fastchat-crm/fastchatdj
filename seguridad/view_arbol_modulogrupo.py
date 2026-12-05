import json
from datetime import date
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import render, redirect
from core.funciones import addData, secure_module
from seguridad.models import ModuloGrupo, Modulo
from seguridad import arbol_modulos
from django.contrib import messages


def cambiar_lugar_grupo(request):
    """Mover a mano (arrastrar y soltar o "Mover a…"): cada c_modulos es {"pk_destino", "pk_modulo", "orden"}. El módulo
    queda solo en la sección de destino (sale de las otras activas) con ese orden. No toca permisos por rol."""
    try:
        with transaction.atomic():
            cambios = 0
            for x in request.POST.getlist('c_modulos', []):
                cm = json.loads(x)
                try:
                    pk_destino = int(cm.get("pk_destino") or 0)
                    pk_modulo = int(cm.get("pk_modulo") or 0)
                    orden_nuevo = int(cm.get("orden") or 0)
                except (TypeError, ValueError):
                    continue
                if pk_destino <= 0 or pk_modulo <= 0:
                    continue
                mg_destino = ModuloGrupo.objects.filter(pk=pk_destino, status=True).first()
                modulo = Modulo.objects.filter(pk=pk_modulo, status=True).first()
                if not mg_destino or not modulo:
                    continue
                grupos_actuales = set(ModuloGrupo.objects.filter(modulos=modulo, status=True).values_list('pk', flat=True))
                if grupos_actuales == {pk_destino} and modulo.orden == orden_nuevo:
                    continue
                if modulo.orden != orden_nuevo:
                    modulo.orden = orden_nuevo
                    modulo.save(request)
                for mg_otro in ModuloGrupo.objects.filter(modulos=modulo, status=True).exclude(pk=pk_destino):
                    mg_otro.modulos.remove(modulo)
                mg_destino.modulos.add(modulo)
                cambios += 1
            if cambios:
                messages.success(request, f"Se movió el módulo: {cambios} cambio(s) de sección u orden guardados.")
            else:
                messages.info(request, "No hubo cambios: el módulo ya estaba en esa sección y posición.")
    except ValueError:
        messages.error(request, "No se pudo mover el módulo: los datos enviados no son válidos. No se guardó nada.")
    except Exception:
        messages.error(request, "No se pudo mover el módulo. Inténtalo de nuevo.")
    return redirect(request.path)


def _secciones_para_mover(*arboles):
    """Secciones activas por prioridad para "Mover a…": los módulos activos en el orden en que el árbol los muestra (los
    que el árbol no muestra van al final por orden guardado) y con el nombre del árbol; `nombre_base` si es distinto."""
    vistos, posicion = {}, {}
    for arbol in arboles:
        for bloque in arbol:
            for i, entrada in enumerate(bloque.entradas):
                vistos.setdefault(entrada.id, entrada.nombre_menu)
                if bloque.id:
                    posicion.setdefault((bloque.id, entrada.id), i)
    secciones = []
    for g in ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id').prefetch_related('modulos'):
        activos = sorted((m for m in g.modulos.all() if m.status),
                         key=lambda m: (posicion.get((g.id, m.id), len(posicion)), m.orden, m.id))
        secciones.append({'id': g.id, 'nombre': g.nombre, 'modulos': [
            {'id': m.id, 'nombre': vistos.get(m.id, m.nombre), 'orden': m.orden, 'url': m.url,
             'nombre_base': m.nombre if vistos.get(m.id, m.nombre) != m.nombre else ''} for m in activos]})
    return secciones


@login_required
@secure_module
def arbol_modulo_grupo(request):
    data = {'titulo': 'Árbol de módulos',
            'modulo': 'Grupos de Urls',
            'ruta': request.path,
            'ruta_val': request.path,
            'group': 'Seguridad',
            'fecha': str(date.today())
            }
    addData(request, data)

    if request.method == 'POST':
        if request.POST.get('action') == 'cambiar_lugar_grupo':
            return cambiar_lugar_grupo(request)
        return redirect(request.path)

    modulos, secciones = arbol_modulos.foto()
    rutas = arbol_modulos.rutas_de_la_foto(modulos, secciones)
    existe = arbol_modulos.comprobador_de_urls()
    data['arbol_normal'] = normal = arbol_modulos.arbol_normal(modulos, secciones, rutas, existe)
    data['arbol_administrador'] = admin = arbol_modulos.arbol_administrador(modulos, secciones, rutas, existe)
    data['plan'] = plan = arbol_modulos.calcular_plan(modulos, secciones, existe=existe)
    arbol_modulos.nombres_como_en_el_arbol(plan, normal, admin)
    data['total_diferencias'] = (len(plan['traslados']) + len(plan['renombres']) + len(plan['ordenes'])
                                 + len(plan['desactivar']) + len(plan['avisos']))
    data['secciones_mover'] = _secciones_para_mover(normal, admin)
    return render(request, 'seguridad/modulogrupo/listado_arbol.html', data)
