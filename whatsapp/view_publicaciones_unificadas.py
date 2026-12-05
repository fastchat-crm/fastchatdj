"""Publicaciones de todas las redes: `/publicaciones/<todas|instagram|facebook|youtube|linkedin>/<segmento>/`.

La raíz `/publicaciones/` lleva a "Todas" si el rol abre dos o más redes con cuentas y, si abre una, a
esa red. El segmento (publicaciones, reels, videos, historias) va en la ruta; sin él, Publicaciones (Videos si
la vista es solo de YouTube, `pub.segmento_inicial`). Las
correcciones que pasan por la raíz lo conservan con `?segmento=`.
`/publicaciones/?cuenta=<id de SesionWhatsApp>` es la entrada estable por cuenta: va a la red de esa
cuenta con el filtro puesto. Una cuenta ajena, inexistente o de una red que el rol no abre da la misma
pantalla vacía, sin revelar nada. Filtros: `cuenta`, `comentarios=nuevos` y `page`; `actualizar=1` vuelve a
pedir las publicaciones a Meta. Solo lectura: publicar sigue en la pantalla por red, a la que lleva cada
tarjeta. Los comentarios de cada publicación, reel o video se abren en la ventana "Publicación y comentarios"
(`whatsapp/comentarios_publicacion.py`), que lee y actúa en la ruta de comentarios de su red; el segmento
"Comentarios" lleva a la lista completa. Catálogo, datos y permisos: `whatsapp/publicaciones_unificadas.py`.
"""
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.views.decorators.http import require_GET

from core.funciones import addData
from seguridad.idioma import con_idioma

from . import bandeja
from . import publicaciones_unificadas as pub

CONSULTA_PERMITIDA = ('cuenta', 'comentarios')
TITULO = 'Publicaciones'
DESCRIPCION = 'Todas tus redes en un solo lugar, de lo más reciente a lo más antiguo'
MAXIMO_ID = 2 ** 31 - 1


def _redirigir(request, url, segmento=None):
    """Redirección de corrección que conserva solo los filtros de la vista y, hacia la raíz, el segmento."""
    consulta = [(k, v) for k, v in request.GET.items() if k in CONSULTA_PERMITIDA and v]
    if segmento and segmento != pub.SEGMENTO_POR_DEFECTO:
        consulta.append(('segmento', segmento))
    return HttpResponseRedirect(f'{url}?{urlencode(consulta)}' if consulta else url)


def _segmento_pedido(request):
    segmento = request.GET.get('segmento')
    return segmento if segmento in pub.SEGMENTOS else None


def _cuenta_pedida(request):
    """(texto, id): el `?cuenta=` tal como llegó y su id si es un número válido; si no, id None."""
    valor = (request.GET.get('cuenta') or '').strip()
    numero = int(valor) if valor.isascii() and valor.isdigit() and len(valor) <= 10 else 0
    return valor, numero if 0 < numero <= MAXIMO_ID else None


@con_idioma
@login_required
@require_GET
def publicacionesUnificadasView(request, red=None, segmento=None):
    rutas = bandeja.rutas_del_usuario(request.user)
    con_cuentas = pub.redes_con_cuentas(request.user)
    abiertas = pub.redes_abiertas(rutas, con_cuentas)
    if red is None:
        pedido = _segmento_pedido(request)
        if _cuenta_pedida(request)[0]:
            return _entrar_por_cuenta(request, rutas, abiertas, pedido)
        if len(abiertas) > 1:
            return _redirigir(request, pub.url_publicaciones(pub.TODAS, pedido))
        if abiertas:
            return _redirigir(request, pub.url_publicaciones(abiertas[0], pedido))
        return _vacio(request, rutas, sin_permiso=bool(con_cuentas))
    if red == pub.TODAS:
        if len(abiertas) < 2:
            return _redirigir(request, pub.PREFIJO, segmento)
        redes = abiertas
    elif red in abiertas:
        redes = [red]
    else:
        return _redirigir(request, pub.PREFIJO, segmento)
    if segmento and not pub.segmento_existe(segmento, redes):
        return _redirigir(request, pub.url_publicaciones(red, pub.segmento_inicial(redes)))
    return bandeja.con_guardia(request, pub.url_publicaciones_red(redes[0]), _render, red=red,
                               segmento=segmento or pub.segmento_inicial(redes), redes=redes, abiertas=abiertas)


def _entrar_por_cuenta(request, rutas, abiertas, segmento=None):
    cuenta_id = _cuenta_pedida(request)[1]
    proveedor = None
    if cuenta_id:
        proveedor = pub.cuentas_visibles(request.user).filter(pk=cuenta_id).values_list('proveedor', flat=True).first()
    red = pub.RED_DE_PROVEEDOR.get(proveedor)
    if red not in abiertas:
        return _vacio(request, rutas, cuenta_no_disponible=True)
    return _redirigir(request, pub.url_publicaciones(red, segmento))


def _vacio(request, rutas, sin_permiso=False, cuenta_no_disponible=False):
    """Pantalla vacía detrás de la guardia: la entrada `/publicaciones/` o, sin ella, la primera pantalla
    de publicaciones por red del rol; sin ninguna, `secure_module` responde "No tienes acceso"."""
    anteriores = (pub.url_publicaciones_red(r) for r in pub.REDES)
    permiso = pub.PREFIJO if bandeja.puede_abrir(rutas, pub.PREFIJO) else next(
        (url for url in anteriores if bandeja.puede_abrir(rutas, url)), pub.PREFIJO)
    return bandeja.con_guardia(request, permiso, _render_vacio, sin_permiso=sin_permiso,
                               cuenta_no_disponible=cuenta_no_disponible)


def _render_vacio(request, sin_permiso=False, cuenta_no_disponible=False):
    data = {'titulo': TITULO, 'descripcion': DESCRIPCION, 'ruta': request.path}
    addData(request, data)
    data.update({
        'sin_permiso': sin_permiso, 'cuenta_no_disponible': cuenta_no_disponible,
        'puede_conectar': bandeja.puede_abrir(bandeja.rutas_del_usuario(request.user), pub.URL_CONECTAR),
        'url_conectar': pub.URL_CONECTAR,
    })
    return render(request, 'whatsapp/publicaciones/vacio.html', data)


def _url_nueva(rutas, segmento):
    """La nueva pieza del Planificador si el rol lo abre; si no, '' y queda el menú por red de siempre."""
    from .view_planificador import URL as URL_PLANIFICADOR
    return pub.url_nueva_pieza(segmento) if bandeja.puede_abrir(rutas, URL_PLANIFICADOR) else ''


def pendientes_planificador(usuario, rutas, ahora=None):
    """Lo planificado que todavía no sale (para revisar, por arreglar y programado), para avisar arriba de las
    publicaciones y llevar al Planificador en la pestaña más urgente. None si no hay nada o el rol no abre el
    Planificador. Una sola consulta."""
    from django.db.models import Count
    from django.utils import timezone
    from . import planificador
    from .view_planificador import URL as URL_PLANIFICADOR, condicion_pestana
    if not bandeja.puede_abrir(rutas, URL_PLANIFICADOR):
        return None
    ahora = ahora or timezone.now()
    claves = ('arreglar', 'revisar', 'programada')
    totales = planificador.piezas_visibles(usuario).order_by().aggregate(
        **{clave: Count('id', filter=condicion_pestana(clave, ahora), distinct=True) for clave in claves})
    total = sum(totales.values())
    if not total:
        return None
    destino = next(clave for clave in claves if totales[clave])
    return {'total': total, **totales, 'urgente': bool(totales['arreglar']),
            'url': f'{URL_PLANIFICADOR}?pestana=tablero&estado={destino}'}


def _render(request, red, segmento, redes, abiertas):
    usuario = request.user
    rutas = bandeja.rutas_del_usuario(usuario)
    cuentas = pub.cuentas_de(usuario, redes)
    valor, cuenta_id = _cuenta_pedida(request)
    cuenta = next((c for c in cuentas if c.pk == cuenta_id), None) if valor else None
    if valor and cuenta is None:
        return _render_vacio(request, cuenta_no_disponible=True)
    solo_nuevos = request.GET.get('comentarios') == pub.FILTRO_NUEVOS
    resultado = pub.listado(usuario, rutas, [cuenta] if cuenta else cuentas, segmento, solo_nuevos,
                            actualizar=request.GET.get('actualizar') == '1')
    pagina = Paginator(resultado['publicaciones'], pub.POR_PAGINA).get_page(request.GET.get('page'))
    barra = pub.barra(red, segmento, abiertas, redes, cuentas, cuenta, solo_nuevos, resultado['totales'],
                      resultado['con_nuevos'], pub.segmento_comentarios(usuario, rutas, red),
                      url_nueva=_url_nueva(rutas, segmento))
    data = {'titulo': TITULO, 'descripcion': DESCRIPCION, 'ruta': request.path}
    addData(request, data)
    data.update({
        'barra': barra, 'pagina': pagina, 'publicaciones': pagina.object_list,
        'segmento': pub.textos_segmento(segmento, redes, len(resultado['publicaciones'])),
        'errores': resultado['errores'], 'cargadas': resultado['cargadas'], 'omitidas': resultado['omitidas'],
        'limite_por_cuenta': pub.LIMITE_POR_CUENTA,
        'consulta_pagina': urlencode(barra['filtros']) + '&' if barra['filtros'] else '',
        'hay_filtros': bool(barra['filtros']), 'url_sin_filtros': pub.url_publicaciones(red, segmento),
        'planificadas': pendientes_planificador(usuario, rutas),
    })
    return render(request, 'whatsapp/publicaciones/listado.html', data)
