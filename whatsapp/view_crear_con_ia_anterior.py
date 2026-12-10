"""Dirección anterior de Generar con IA: `/publicaciones/planificador/crear/`. Desde el 2026-12-10 la pantalla tiene su
propia ruta y módulo (`/publicaciones/generar-con-ia/`, pedido del dueño: que no interfiera con el Planificador). Aquí
solo se redirige el GET con su consulta (`?pieza=`, `?borrador=`, `?vista=posts&filtro=`), para no romper enlaces
guardados; un POST que todavía llegue aquí (una página abierta antes del cambio) lo atiende la misma vista.
"""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect

from .funciones_crear_ia import URL_CREAR
from .view_crear_con_ia import crearConIAView


@login_required
def crearConIAAnteriorView(request):
    if request.method == 'POST':
        return crearConIAView(request)
    consulta = request.META.get('QUERY_STRING', '')
    return HttpResponseRedirect(URL_CREAR + (f'?{consulta}' if consulta else ''))
