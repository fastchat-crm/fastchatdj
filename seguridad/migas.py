"""Ruta de migas de la parte de arriba: dónde está el usuario, no por dónde pasó.

Inicio > sección del menú (el `ModuloGrupo` del módulo actual) > módulo actual. En una subpantalla sin módulo propio
(detalle, ficha, alta) el módulo padre lleva enlace y el título de la página va al final sin enlace. En el inicio del
perfil solo sale "Inicio", que enlaza al inicio de ese perfil (`/panel/`, que pinta el panel del perfil activo).
Función pura: recibe lo que `addData` ya consultó (módulos cuya URL es prefijo de la ruta y la sección visible del
módulo), así que no agrega consultas. Documentación: .ai/docs/perfiles.md.
"""
INICIO_URL = '/panel/'
RUTAS_INICIO = ('/', INICIO_URL)
ACCIONES = {'add': 'Nuevo', 'change': 'Editar', 'detalle': 'Detalle', 'reporte': 'Reporte', 'ver': 'Detalle'}


def _miga(texto, url=''):
    return {'texto': texto, 'url': url}


def modulo_mas_especifico(ruta, modulos):
    """El módulo de URL más larga que es prefijo de `ruta` (o None). Es el que manda para la sección y para el nombre.
    Las llaves por red (`/conversaciones/<red>/<estado>/`, `/publicaciones/<red>/`...) son solo permiso, no entradas del
    menú: no cuentan, así manda la entrada de su raíz (`whatsapp.bandeja.es_llave_de_red`)."""
    from whatsapp.bandeja import es_llave_de_red
    ruta = (ruta or '').lower()
    candidatos = [m for m in (modulos or []) if (m.get('url') or '').strip() not in ('', '/')
                  and ruta.startswith(m['url'].lower()) and not es_llave_de_red(m['url'])]
    return max(candidatos, key=lambda m: len(m['url'])) if candidatos else None


def seccion_del_modulo(grupos, modulo):
    """Nombre de la sección (de `grupos`, ya filtrados por lo que ve el usuario) que contiene a `modulo`, o ''.
    `grupos` es un QuerySet de `ModuloGrupo` o, en el perfil Administrador, la lista de
    `etapas.secciones_administrativas`."""
    if not modulo:
        return ''
    if not hasattr(grupos, 'filter'):
        return next((grupo.nombre for grupo in grupos if any(m.id == modulo['id'] for m in grupo.modulos_activos)), '')
    primero = grupos.filter(modulos__id=modulo['id'], status=True).first()
    return primero.nombre if primero else ''


def construir(ruta, modulos, seccion='', titulo='', accion='', miga_titulo='', nombres_menu=None, inicio=INICIO_URL):
    """Lista de migas `{'texto', 'url'}` (la última y las secciones sin pantalla propia llevan url vacía).

    `modulos`: lista de dicts `{'url', 'nombre'}` de los módulos cuya URL es prefijo de `ruta`. `inicio`: el inicio del
    perfil activo (`perfiles.inicio_de`).
    """
    ruta = (ruta or '').lower()
    nombres_menu = nombres_menu or {}
    if ruta in RUTAS_INICIO or ruta == (inicio or '').lower():
        return [_miga('Inicio')]
    inicio = _miga('Inicio', inicio or INICIO_URL)
    modulo = modulo_mas_especifico(ruta, modulos)
    if modulo is None:
        return [inicio, _miga(titulo)] if titulo else [inicio]
    nombre = nombres_menu.get(modulo['url'], modulo['nombre'])
    etiqueta = miga_titulo or ACCIONES.get(accion or '') or (titulo if titulo and titulo != nombre else '')
    subpantalla = bool(etiqueta) and (ruta != modulo['url'].lower() or bool(miga_titulo) or accion in ACCIONES)
    migas = [inicio]
    if seccion and seccion != nombre:
        migas.append(_miga(seccion))
    if subpantalla:
        migas.append(_miga(nombre, modulo['url']))
        migas.append(_miga(etiqueta))
    else:
        migas.append(_miga(nombre))
    return migas


def con_titulo(migas, titulo, url_modulo=''):
    """Pone `titulo` (p. ej. el nombre del registro) como última miga, sin enlace, y deja al módulo padre con su enlace.

    Para las vistas que conocen el título después de `addData` (detalle de una campaña, ficha de un contacto)."""
    migas = [dict(m) for m in (migas or [])]
    if len(migas) >= 2 and migas[-2]['url']:
        return migas[:-1] + [_miga(titulo)]
    if url_modulo and migas:
        return migas[:-1] + [_miga(migas[-1]['texto'], url_modulo), _miga(titulo)]
    return migas + [_miga(titulo)]
