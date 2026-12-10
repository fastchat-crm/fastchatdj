"""Contactos de todas las redes: `/contactos/<todas|whatsapp|instagram|facebook|tiktok>/`.

La raíz `/contactos/` lleva a "Todas" si el rol abre dos o más redes con cuentas y, si abre una, a esa red.
Filtros: `cuenta=<id de SesionWhatsApp>`, `criterio` y `page`. Solo lectura: alta, importación, edición,
etiquetas y exportación siguen en la pantalla por red, a la que lleva cada contacto. Alcance, catálogo y
permisos: `whatsapp/contactos_unificados.py`.
"""
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.views.decorators.http import require_GET

from core.funciones import addData

from . import bandeja
from . import contactos_unificados as cu

TITULO = 'Contactos'
DESCRIPCION = 'Las personas de todas tus redes en un solo lugar'
CONSULTA_PERMITIDA = ('cuenta', 'criterio')


def _redirigir(request, url):
    consulta = [(clave, valor) for clave, valor in request.GET.items() if clave in CONSULTA_PERMITIDA and valor]
    return HttpResponseRedirect(f'{url}?{urlencode(consulta)}' if consulta else url)


def _cuenta_pedida(request):
    valor = (request.GET.get('cuenta') or '').strip()
    numero = int(valor) if valor.isascii() and valor.isdigit() and len(valor) <= 10 else 0
    return valor, numero if 0 < numero <= cu.MAXIMO_ID else None


@login_required
@require_GET
def contactosUnificadosView(request, red=None):
    rutas = bandeja.rutas_del_usuario(request.user)
    con_cuentas = cu.redes_con_cuentas(request.user)
    abiertas = cu.redes_abiertas(rutas, con_cuentas)
    if red is None:
        if len(abiertas) > 1:
            return _redirigir(request, cu.url_contactos(cu.TODAS))
        if abiertas:
            return _redirigir(request, cu.url_contactos(abiertas[0]))
        return _vacio(request, rutas, sin_permiso=bool(con_cuentas))
    if red == cu.TODAS:
        if len(abiertas) < 2:
            return _redirigir(request, cu.PREFIJO)
        redes = abiertas
    elif red in abiertas:
        redes = [red]
    else:
        return _redirigir(request, cu.PREFIJO)
    return bandeja.con_guardia(request, cu.URL_POR_RED[redes[0]], _render, red=red, redes=redes, abiertas=abiertas)


def _vacio(request, rutas, sin_permiso=False):
    permiso = cu.PREFIJO if bandeja.puede_abrir(rutas, cu.PREFIJO) else next(
        (cu.URL_POR_RED[r] for r in cu.REDES if bandeja.puede_abrir(rutas, cu.URL_POR_RED[r])), cu.PREFIJO)
    return bandeja.con_guardia(request, permiso, _render_vacio, sin_permiso=sin_permiso)


def _render_vacio(request, sin_permiso=False):
    data = {'titulo': TITULO, 'descripcion': DESCRIPCION, 'ruta': request.path}
    addData(request, data)
    data.update({
        'sin_permiso': sin_permiso, 'url_conectar': '/whatsapp/sesiones/',
        'puede_conectar': bandeja.puede_abrir(bandeja.rutas_del_usuario(request.user), '/whatsapp/sesiones/'),
    })
    return render(request, 'whatsapp/contactos/vacio.html', data)


def _etiquetas_por_contacto(contactos):
    from .models import Contacto
    filas = Contacto.etiquetas.through.objects.filter(contacto_id__in=[c.pk for c in contactos],
                                                      etiquetacontacto__status=True) \
        .values_list('contacto_id', 'etiquetacontacto__nombre', 'etiquetacontacto__color') \
        .order_by('etiquetacontacto__nombre')
    por_contacto = {}
    for contacto_id, nombre, color in filas:
        por_contacto.setdefault(contacto_id, []).append({'nombre': nombre, 'color': color})
    return por_contacto


def _render(request, red, redes, abiertas):
    usuario = request.user
    cuentas = cu.cuentas_de(usuario, redes)
    valor, cuenta_id = _cuenta_pedida(request)
    if 'cuenta' not in request.GET:
        cuenta_id = bandeja.cuenta_del_encabezado(request, cuentas)
        valor = str(cuenta_id) if cuenta_id else ''
    cuenta = next((c for c in cuentas if c.pk == cuenta_id), None) if valor else None
    criterio = (request.GET.get('criterio') or '').strip()[:cu.MAXIMO_BUSQUEDA]
    consulta = cu.contactos_de(usuario, redes, cuenta, criterio)
    if valor and cuenta is None:
        consulta = consulta.none()
    totales = {}
    for r in abiertas:
        base = cu.contactos_de(usuario, [r], None, criterio)
        totales[r] = base.count()
    if red != cu.TODAS:
        totales = {r: totales[r] for r in abiertas}
    pagina = Paginator(consulta.select_related('sesion').order_by('contacto_nombre', 'id'), cu.POR_PAGINA) \
        .get_page(request.GET.get('page'))
    contactos = list(pagina.object_list)
    etiquetas = _etiquetas_por_contacto(contactos)
    filas = [cu.fila(c, bandeja.RED_DE_PROVEEDOR, etiquetas.get(c.pk, [])) for c in contactos]
    barra = cu.barra(red, abiertas, redes, cuentas, cuenta, criterio, totales)
    data = {'titulo': TITULO, 'descripcion': DESCRIPCION, 'ruta': request.path}
    addData(request, data)
    data.update({
        'barra': barra, 'pagina': pagina, 'filas': filas, 'total': pagina.paginator.count,
        'cuenta_no_disponible': bool(valor) and cuenta is None,
        'consulta_pagina': (urlencode(barra['filtros']) + '&' if barra['filtros'] else '')
                           + ('cuenta=&' if 'cuenta' in request.GET and 'cuenta' not in barra['filtros'] else ''),
        'hay_filtros': bool(barra['filtros']), 'url_sin_filtros': cu.url_contactos(red),
        'paginacion': {'pagina': pagina, 'consulta': (urlencode(barra['filtros']) + '&' if barra['filtros'] else '')
                       + ('cuenta=&' if 'cuenta' in request.GET and 'cuenta' not in barra['filtros'] else ''),
                       'parametro': 'page'},
        'nombre_red': cu.NOMBRE_RED[red], 'en_todas': red == cu.TODAS,
    })
    return render(request, 'whatsapp/contactos/listado.html', data)
