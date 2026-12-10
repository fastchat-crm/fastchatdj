"""Paginación del lado del servidor que comparten los listados de la app.

Dos formas, las dos sin cargar la tabla entera:

- `paginar` / `paginacion`: páginas numeradas («Anterior», «Página 2 de 9», «Siguiente»). Con un QuerySet son dos
  consultas: un COUNT y la página con LIMIT/OFFSET (`django.core.paginator.Paginator`). Una página fuera de rango
  muestra la última; una página que no es número, la primera. La plantilla compartida es `paginacion_botones.html`
  (arriba y abajo de la lista), que conserva los filtros de la URL.
- `tramo`: «Cargar más» para listas que crecen hacia abajo (la lista de chats). Una sola consulta con
  LIMIT `limite + 1` para saber si hay más, sin COUNT; `url_del_tramo` arma el enlace del siguiente con los mismos
  filtros.
"""
from urllib.parse import urlencode

from django.core.paginator import Paginator

POR_PAGINA = 25
PARAMETRO = 'page'
MAXIMO_DESDE = 1_000_000


def numero(valor, defecto=1, minimo=1, maximo=MAXIMO_DESDE):
    """El entero de `valor` dentro de [minimo, maximo]; `defecto` si no es un número."""
    try:
        return max(minimo, min(int(str(valor).strip()), maximo))
    except (TypeError, ValueError):
        return defecto


def paginar(consulta, pagina_pedida, por_pagina=POR_PAGINA):
    """La página pedida de `consulta` (QuerySet ordenado o lista) como `django.core.paginator.Page`."""
    return Paginator(consulta, max(1, int(por_pagina))).get_page(pagina_pedida)


def consulta_sin_pagina(parametros, parametro=PARAMETRO):
    """Los filtros de la URL (un QueryDict o dict) sin la página, listos para anteponer a `parametro=N`: vacío o
    terminado en «&»."""
    pares = []
    for clave in parametros:
        if clave == parametro:
            continue
        valores = parametros.getlist(clave) if hasattr(parametros, 'getlist') else [parametros[clave]]
        pares.extend((clave, valor) for valor in valores if valor not in (None, ''))
    return urlencode(pares) + '&' if pares else ''


def paginacion(request, consulta, por_pagina=POR_PAGINA, parametro=PARAMETRO):
    """Lo que pinta `paginacion_botones.html`: la página (`pagina`, con `object_list`), los filtros de la URL
    (`consulta`) y el nombre del parámetro de la página."""
    pagina = paginar(consulta, request.GET.get(parametro), por_pagina)
    return {'pagina': pagina, 'consulta': consulta_sin_pagina(request.GET, parametro), 'parametro': parametro}


def tramo(consulta, desde, limite):
    """`limite` filas de `consulta` a partir de `desde` y el `desde` del siguiente tramo (None si no hay más).
    Una consulta: pide una fila de más para saber si queda algo."""
    desde = numero(desde, defecto=0, minimo=0)
    filas = list(consulta[desde:desde + limite + 1])
    if len(filas) > limite:
        return filas[:limite], desde + limite
    return filas, None


def url_del_tramo(request, desde, parametro='desde'):
    """La misma dirección pedida (ruta y filtros) con `parametro=desde`: el enlace de «Cargar más»."""
    consulta = request.GET.copy()
    consulta[parametro] = desde
    return f'{request.path}?{consulta.urlencode()}'
