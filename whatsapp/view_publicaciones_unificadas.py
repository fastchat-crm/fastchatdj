"""Publicaciones de todas las redes: `/publicaciones/<todas|instagram|facebook|youtube|linkedin|tiktok>/<segmento>/`.

La raíz `/publicaciones/` lleva a "Todas" si el rol abre dos o más redes con cuentas y, si abre una, a
esa red. El segmento (publicaciones, reels, videos, historias) va en la ruta; sin él, Publicaciones (Videos si
la vista es solo de YouTube, `pub.segmento_inicial`). Las
correcciones que pasan por la raíz lo conservan con `?segmento=`.
`/publicaciones/?cuenta=<id de SesionWhatsApp>` es la entrada estable por cuenta: va a la red de esa
cuenta con el filtro puesto. Una cuenta ajena, inexistente o de una red que el rol no abre da la misma
pantalla vacía, sin revelar nada. Filtros: `cuenta`, `comentarios=nuevos`, `periodo` (7, 30 o 90 días, `anio` desde el 1 de enero, o `rango` con
`desde` y `hasta` en AAAA-MM-DD; un rango invertido avisa y no filtra),
`orden` (`pub.ORDENES`; uno desconocido vale "Más recientes") y `page`; `actualizar=1` vuelve a pedir las
publicaciones a Meta. Solo lectura: la lista es compacta, una fila por publicación con sus cifras en columnas, y
"Destacando" marca las que más crecen (`pub.anotar_metricas`). Los comentarios de cada publicación, reel o
video se abren en la ventana "Publicación y comentarios" (`whatsapp/comentarios_publicacion.py`), que lee y
actúa en la ruta de comentarios de su red; el segmento "Comentarios" lleva a la lista completa. Cada cifra de la fila
es un botón: Comentarios abre esa ventana y Reacciones, Vistas y Compartidas abren "Cifras de la publicación"
(`cifrasPublicacionView`, `whatsapp/cifras_publicacion.py`). El menú "Más opciones" de cada fila abre "Gestionar
publicación" (editar el texto, ocultar o mostrar, eliminar y campañas que la usan: `whatsapp/acciones_publicacion.py`,
`view_acciones_publicacion.py`); `acciones.anotar` marca solo las filas de la página que se ve. Catálogo, datos y permisos:
`whatsapp/publicaciones_unificadas.py`.
"""
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.utils.translation import gettext
from django.views.decorators.http import require_GET

from core.funciones import addData
from seguridad.idioma import con_idioma

from . import acciones_publicacion as acciones
from . import bandeja
from . import cifras_publicacion as cifras
from . import publicaciones_unificadas as pub

CONSULTA_PERMITIDA = ('cuenta', 'comentarios', 'periodo', 'orden', 'desde', 'hasta')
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
    elif red in pub.redes_permitidas(rutas):
        return bandeja.con_guardia(request, pub.url_publicaciones_red(red), _render_sin_conectar, red=red,
                                   abiertas=abiertas, con_cuentas=con_cuentas)
    else:
        return _redirigir(request, pub.PREFIJO, segmento)
    if segmento and not pub.segmento_existe(segmento, redes):
        return _redirigir(request, pub.url_publicaciones(red, pub.segmento_inicial(redes)))
    return bandeja.con_guardia(request, pub.url_publicaciones_red(redes[0]), _render, red=red,
                               segmento=segmento or pub.segmento_inicial(redes), redes=redes, abiertas=abiertas)


def _fijas(rutas, con_cuentas):
    return {'permitidas': pub.redes_permitidas(rutas), 'con_cuentas': list(con_cuentas)}


def _render_sin_conectar(request, red, abiertas, con_cuentas):
    """Una red que el rol abre pero sin cuentas: la barra con todas las redes y «Aún no conectas <red>» con el botón
    de conectar (o «Falta configurar» para el administrador; sin botón si no puede conectar)."""
    rutas = bandeja.rutas_del_usuario(request.user)
    segmento = pub.segmento_inicial([red])
    barra = pub.barra(red, segmento, abiertas, [red], [], url_nueva=_url_nueva(rutas, segmento),
                      fijas=_fijas(rutas, con_cuentas))
    data = {'titulo': TITULO, 'descripcion': DESCRIPCION, 'ruta': request.path}
    addData(request, data)
    data.update({'barra': barra, 'red': red, 'nombre_red': pub.NOMBRE_RED[red], 'icono_red': pub.ICONO_RED[red],
                 'conectar': pub.estado_conectar(red, request.user, rutas)})
    return render(request, 'whatsapp/publicaciones/sin_conectar.html', data)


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


@con_idioma
@login_required
@require_GET
def cifrasPublicacionView(request):
    """Cuerpo de la ventana "Cifras de la publicación" (ver `whatsapp/cifras_publicacion.py`). La cuenta tiene el alcance
    de la pantalla y pasa por la guardia de la pantalla por red de su red; lo que no está a la vista da 404."""
    cuenta = cifras.cuenta_visible(request.user, bandeja.rutas_del_usuario(request.user), request.GET.get('cuenta'))
    media_id = (request.GET.get('publicacion') or '').strip()
    if cuenta is None or not media_id or len(media_id) > cifras.LARGO_ID:
        return _no_encontrada()
    red = pub.RED_DE_PROVEEDOR[cuenta.proveedor]
    return bandeja.con_guardia(request, pub.url_publicaciones_red(red), _render_cifras, cuenta=cuenta, red=red,
                               media_id=media_id)


def _no_encontrada():
    return JsonResponse({'error': True, 'message': gettext(cifras.NO_ENCONTRADA)}, status=404)


def _render_cifras(request, cuenta, red, media_id):
    try:
        data = cifras.contexto(request.user, cuenta, red, media_id, request.GET.get('pestana'))
    except Exception as ex:
        cifras.logger.warning('Cifras de la cuenta %s: %s', cuenta.pk, type(ex).__name__)
        data = {'error_red': cifras.ERROR_GENERAL, 'pestana': cifras.PESTANA_POR_DEFECTO}
    if data is None:
        return _no_encontrada()
    return HttpResponse(render_to_string('whatsapp/publicaciones/_cifras.html', data))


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
    if 'cuenta' not in request.GET:
        cuenta_id = bandeja.cuenta_del_encabezado(request, cuentas)
        valor = str(cuenta_id) if cuenta_id else ''
    cuenta = next((c for c in cuentas if c.pk == cuenta_id), None) if valor else None
    if valor and cuenta is None:
        return _render_vacio(request, cuenta_no_disponible=True)
    solo_nuevos = request.GET.get('comentarios') == pub.FILTRO_NUEVOS
    orden = request.GET.get('orden')
    orden = orden if orden in pub.ORDENES else pub.ORDEN_POR_DEFECTO
    periodo = request.GET.get('periodo')
    periodo = periodo if periodo in pub.PERIODOS else ''
    desde, hasta, error_rango = (pub.leer_rango(request.GET.get('desde'), request.GET.get('hasta'))
                                 if periodo == pub.RANGO else (None, None, ''))
    if periodo == pub.ANIO:
        desde = pub.inicio_del_anio()
    resultado = pub.listado(usuario, rutas, [cuenta] if cuenta else cuentas, segmento, solo_nuevos,
                            actualizar=request.GET.get('actualizar') == '1', orden=orden,
                            dias=int(periodo) if periodo.isdigit() else None, desde=desde, hasta=hasta,
                            pagina=request.GET.get('page') or 1)
    pagina = resultado['pagina']
    acciones.anotar(pagina.object_list)
    barra = pub.barra(red, segmento, abiertas, redes, cuentas, cuenta, solo_nuevos, resultado['totales'],
                      resultado['con_nuevos'], pub.segmento_comentarios(usuario, rutas, red),
                      url_nueva=_url_nueva(rutas, segmento), orden=orden, periodo=periodo, desde=desde, hasta=hasta,
                      error_rango=error_rango, fijas=_fijas(rutas, pub.redes_con_cuentas(usuario)))
    consulta_pagina = ((urlencode(barra['filtros']) + '&' if barra['filtros'] else '')
                     + ('cuenta=&' if 'cuenta' in request.GET and 'cuenta' not in barra['filtros'] else ''))
    data = {'titulo': TITULO, 'descripcion': DESCRIPCION, 'ruta': request.path}
    addData(request, data)
    data.update({
        'barra': barra, 'pagina': pagina, 'publicaciones': pagina.object_list,
        'segmento': pub.textos_segmento(segmento, redes, resultado['total']),
        'errores': resultado['errores'], 'cargadas': resultado['cargadas'], 'omitidas': resultado['omitidas'],
        'limite_por_cuenta': pub.LIMITE_POR_CUENTA, 'con_historial': resultado.get('con_historial', False),
        'consulta_pagina': consulta_pagina,
        'hay_filtros': bool(barra['filtros']), 'url_sin_filtros': pub.url_publicaciones(red, segmento),
        'paginacion': {'pagina': pagina, 'consulta': consulta_pagina, 'parametro': 'page'},
        'planificadas': pendientes_planificador(usuario, rutas), 'url_cifras': cifras.URL, 'url_acciones': acciones.URL,
        'aviso_tiktok': pub.TEXTO_TIKTOK_SIN_VIDEOS if 'tiktok' in redes else '',
    })
    return render(request, 'whatsapp/publicaciones/listado.html', data)
