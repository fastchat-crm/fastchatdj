"""Árbol de módulos (/seguridad/arbol-de-grupos-url/): el menú de los dos perfiles tal como lo pinta `templates/base.html`,
con las mismas reglas de `seguridad/etapas.py`, y lo que la base guarda distinto de esas reglas.

Pedido del dueño (2026-11-28: "En grupo URLs módulos, ¿actualizaste con esta configuración de su módulo tipo árbol?"):
el árbol mostraba la base cruda (secciones por `prioridad`, módulos inactivos incluidos, nombres guardados y las
entradas ocultas como si salieran), y se desfasó del menú cuando los scripts de menú movieron y crearon entradas. Ahora
lo arma `presentar_entradas_menu` (perfil Normal, una sección guardada por bloque) y `armar_secciones_administrativas`
(perfil Administrador, las secciones guardadas con perfil Administrador), igual que el menú, así que no se vuelve a
desfasar.
Las diferencias de datos (sección, nombre u orden guardados) las corrige `scripts/actualizar_arbol_modulos.py` con
`calcular_plan`. Todo trabaja sobre una foto de la base (`foto()`) y no escribe nada.
"""
from types import SimpleNamespace

from . import etapas
from .perfiles import ADMINISTRATIVO, CLIENTE, PANTALLAS_SOLO_ADMINISTRATIVAS, SECCION_ADMINISTRATIVA, es_ruta_administrativa


def _url(texto):
    return (texto or '').strip().lower()


def foto():
    """(modulos, secciones) de la base: {id: {'url', 'nombre', 'status', 'orden'}} y [{'id', 'nombre', 'icono',
    'prioridad', 'status', 'perfil', 'modulos': [ids]}] por prioridad."""
    from seguridad.models import Modulo, ModuloGrupo
    modulos = {m.id: {'url': m.url, 'nombre': m.nombre, 'status': m.status, 'orden': m.orden} for m in Modulo.objects.all()}
    secciones = [{'id': g.id, 'nombre': g.nombre, 'icono': g.icono, 'prioridad': g.prioridad, 'status': g.status,
                  'perfil': g.perfil, 'modulos': sorted(g.modulos.values_list('id', flat=True))}
                 for g in ModuloGrupo.objects.order_by('prioridad', 'id').prefetch_related('modulos')]
    return modulos, secciones


def nombres_de_regla():
    """{url: nombre} que el código fija para cada módulo: los renombres del menú corto, de las cuentas y de las guías, y
    las entradas que agregaron los scripts (Reels, Videos, Historias, Planificador y Mi marca). Las de las secciones de
    Administrador (Configurar IA, Equipos de marca) no: su nombre y su orden los decide la base."""
    nombres = dict(etapas.RENOMBRES_BASE)
    for url, nombre, _orden in _entradas_de_regla():
        nombres.setdefault(url, nombre)
    return nombres


def ordenes_de_regla():
    """{url: orden} de las entradas que el código ordena dentro de su sección."""
    return {url: orden for url, _nombre, orden in _entradas_de_regla()}


def _entradas_de_regla():
    return (*etapas.ENTRADAS_CONTENIDO, etapas.ENTRADA_PLANIFICADOR, etapas.ENTRADA_EQUIPO_MARCA)


def _activas(secciones):
    return sorted((s for s in secciones if s['status']), key=lambda s: (s['prioridad'] is None, s['prioridad'] or 0, s['id']))


def es_de_administrador(seccion):
    return seccion.get('perfil', CLIENTE) == ADMINISTRATIVO


def rutas_de_la_foto(modulos, secciones):
    """Rutas administrativas como `perfiles.rutas_administrativas`, pero de la foto: el piso más las URL activas de
    las secciones activas con perfil Administrador."""
    de_plataforma = [modulos[pk]['url'] for s in _activas(secciones) if es_de_administrador(s)
                     for pk in s['modulos'] if pk in modulos and modulos[pk]['status']]
    return tuple(sorted({_url(u) for u in (*PANTALLAS_SOLO_ADMINISTRATIVAS, *de_plataforma)} - {'', '/'}))


def _objeto(pk, datos):
    return SimpleNamespace(id=pk, url=datos['url'], nombre=datos['nombre'], orden=datos['orden'])


def _motivo_oculta(modulo, urls_visibles):
    url = _url(modulo.url)
    if url in etapas.ENTRADAS_OCULTAS:
        return 'Oculta del menú'
    if url in etapas.SESIONES_POR_RED and etapas.URL_CONECTAR_REDES in urls_visibles:
        return f'Se abre desde {etapas.NOMBRES_MENU[etapas.URL_CONECTAR_REDES]}'
    if url in etapas.GUIAS_USO:
        return 'Pestaña de Guías de uso'
    if url in etapas.PESTANAS_FUERA_DEL_MENU and etapas.URL_CONTACTOS in urls_visibles:
        return 'Pestaña de Contactos'
    return 'No sale en el menú'


def _entrada(modulo, visible, motivo='', solo_admin=False, existe=None):
    nombre_menu = getattr(modulo, 'nombre_menu', None) or modulo.nombre
    red = getattr(modulo, 'red_menu', None) if visible else None
    return SimpleNamespace(id=modulo.id, url=modulo.url, nombre=modulo.nombre, nombre_menu=nombre_menu,
                           red=(red or {}).get('nombre', ''), visible=visible, motivo=motivo, solo_admin=solo_admin,
                           url_rota=bool(existe and modulo.url and not existe(modulo.url)),
                           buscar=' '.join(filter(None, (nombre_menu, modulo.nombre, modulo.url))).lower())


def _bloque(nombre, icono, presentados, todos, solo_admin=(), existe=None, seccion_id=None):
    """Una sección del árbol: primero las entradas que pinta el menú, en su orden, y después las que no salen."""
    vistos = {modulo.id for modulo in presentados}
    urls_visibles = {_url(modulo.url) for modulo in presentados}
    entradas = [_entrada(modulo, True, existe=existe) for modulo in presentados]
    for modulo in todos:
        if modulo.id in vistos:
            continue
        if modulo.id in solo_admin:
            entradas.append(_entrada(modulo, False, 'Solo perfil Administrador', True, existe))
        else:
            entradas.append(_entrada(modulo, False, _motivo_oculta(modulo, urls_visibles), existe=existe))
    visibles = sum(1 for entrada in entradas if entrada.visible)
    return SimpleNamespace(id=seccion_id, nombre=nombre, icono=icono or 'fa fa-folder', entradas=entradas, visibles=visibles,
                           ocultas=len(entradas) - visibles, en_menu=visibles > 0)


def _ordenados(pks, modulos):
    return sorted((pk for pk in pks if pk in modulos and modulos[pk]['status']),
                  key=lambda pk: (modulos[pk]['orden'], pk))


def arbol_normal(modulos, secciones, rutas=None, existe=None):
    """Secciones del perfil Normal: las guardadas activas de cliente, en su prioridad, con las entradas que pinta
    `entradas_menu` de base.html (todas las redes conectadas). Las rutas administrativas no salen en este perfil
    (`perfiles.modulos_del_menu`): se listan al final marcadas."""
    rutas = rutas_de_la_foto(modulos, secciones) if rutas is None else rutas
    bloques = []
    for seccion in _activas(secciones):
        if es_de_administrador(seccion):
            continue
        todos = [_objeto(pk, modulos[pk]) for pk in _ordenados(seccion['modulos'], modulos)]
        solo_admin = {modulo.id for modulo in todos if es_ruta_administrativa(modulo.url, rutas)}
        candidatos = [modulo for modulo in todos if modulo.id not in solo_admin]
        presentados = etapas.presentar_entradas_menu(candidatos, agrupar=True, visibles=None)
        bloques.append(_bloque(seccion['nombre'], seccion['icono'], presentados, todos, solo_admin, existe, seccion['id']))
    return bloques


def arbol_administrador(modulos, secciones, rutas=None, existe=None):
    """Secciones del perfil Administrador: `etapas.armar_secciones_administrativas` sobre las secciones activas con perfil
    Administrador (por `prioridad`, `id`; sus módulos activos por `orden`, `id`, como `core.funciones.addData`) y, dentro,
    lo que pinta `entradas_menu` sin subtítulos. `rutas` queda por compatibilidad: el perfil de la sección decide."""
    de_administrador = [SimpleNamespace(nombre=s['nombre'], icono=s['icono'],
                                        modulos=[_objeto(pk, modulos[pk]) for pk in _ordenados(s['modulos'], modulos)])
                        for s in _activas(secciones) if es_de_administrador(s)]
    bloques = []
    for seccion in etapas.armar_secciones_administrativas(de_administrador):
        todos = list(seccion.modulos_activos)
        presentados = etapas.presentar_entradas_menu([_objeto(m.id, modulos[m.id]) for m in todos], agrupar=False,
                                                     visibles=None)
        bloques.append(_bloque(seccion.nombre, seccion.icono, presentados, todos, existe=existe))
    return bloques


def _estados_por_modulo(modulos, secciones):
    """Para el perfil Cliente: 0 si el módulo no se abre (inactivo o administrativo), 1 si se abre pero no está en
    ninguna sección de cliente activa (fuera del menú) y 2 si sale en el menú."""
    rutas = rutas_de_la_foto(modulos, secciones)
    en_menu = {pk for s in _activas(secciones) if not es_de_administrador(s) for pk in s['modulos']}

    def estado(pk):
        datos = modulos.get(pk)
        if not datos or not datos['status'] or es_ruta_administrativa(datos['url'], rutas):
            return 0
        return 2 if pk in en_menu else 1
    return estado


def impacto_de_cambio(antes, despues, roles):
    """Qué cambia un guardado de Administrar Sidebar (decisiones del dueño, 2026-12-08). Función pura.

    `antes` y `despues`: (modulos, secciones) de `foto()`. `roles`: [(nombre, [ids de módulo])] de los roles que no son
    Administrador. Devuelve:
    - 'roles': [{'rol', 'gana': [(nombre, url)], 'pierde': [...]}]: pantallas que el rol, en el perfil Cliente, empieza
      o deja de abrir o de ver en su menú. Se guarda solo con confirmación explícita.
    Mover una pantalla entre secciones de cualquier perfil ya no se rechaza (pedido del dueño, 2026-12-09: "quita esos
    bloqueos innecesarios"); la lista fija de rutas administrativas sigue decidiendo el acceso en `perfiles`.
    Ordenar, renombrar, cambiar el icono o mover pantallas entre secciones del mismo perfil no da nada aquí."""
    modulos_a, secciones_a = antes
    modulos_d, secciones_d = despues
    estado_a, estado_d = _estados_por_modulo(modulos_a, secciones_a), _estados_por_modulo(modulos_d, secciones_d)

    def pantalla(pk):
        datos = modulos_d.get(pk) or modulos_a[pk]
        return datos['nombre'], datos['url']
    cambios = []
    for rol, ids in roles:
        gana, pierde = [], []
        for pk in sorted(set(ids)):
            if pk not in modulos_a and pk not in modulos_d:
                continue
            a, d = estado_a(pk), estado_d(pk)
            if d > a:
                gana.append(pantalla(pk))
            elif d < a:
                pierde.append(pantalla(pk))
        if gana or pierde:
            cambios.append({'rol': rol, 'gana': gana, 'pierde': pierde})
    return {'roles': cambios}


def url_existe(url):
    from django.urls import Resolver404, resolve
    try:
        resolve((url or '').split('?', 1)[0])  # las entradas `?tab=` (IA · Reportes) abren la ruta sin la consulta
    except Resolver404:
        return False
    return True


def comprobador_de_urls():
    """`url_existe` que resuelve cada URL una sola vez por carga de la pantalla."""
    vistas = {}

    def existe(url):
        if url not in vistas:
            vistas[url] = url_existe(url)
        return vistas[url]
    return existe


def nombres_como_en_el_arbol(plan, *arboles):
    """Pone en cada fila del plan el nombre con que el árbol (y el menú) muestra ese módulo."""
    nombres = {}
    for arbol in arboles:
        for bloque in arbol:
            for entrada in bloque.entradas:
                nombres.setdefault(entrada.id, entrada.nombre_menu)
    for clave, respaldo in (('traslados', 'nombre'), ('ordenes', 'nombre'), ('renombres', 'despues')):
        for fila in plan[clave]:
            fila['nombre_menu'] = nombres.get(fila['id'], fila[respaldo])
    return plan


def _orden_de_seed():
    """{(sección, url): orden} de la estructura aprobada (`seed_modulos.SECCIONES`)."""
    from seguridad.management.commands.seed_modulos import SECCIONES
    return {(seccion['nombre'], _url(url)): orden for seccion in SECCIONES for url, _nombre, orden in seccion['modulos']}


def calcular_plan(modulos, secciones, existe=url_existe, orden_seed=None):
    """Plan puro para que la base quede como dicen las reglas de `etapas` (lo usa `scripts/actualizar_arbol_modulos.py`).

    - traslados: cada módulo activo de una sección activa va a la sección que le da `etapas.seccion_de_url` y sale de
      las otras secciones activas; las inactivas no se tocan. Una ruta administrativa va en alguna sección de
      Administrador y la base decide cuál: si ya está en una, no se mueve; si no, queda un aviso. Si la sección de
      destino no existe activa, no se mueve y queda un aviso (este plan no crea secciones). Al moverlo toma el orden de
      `seed_modulos` en su nueva sección, si lo tiene.
    - renombres y ordenes: los nombres y el orden que fija el código (`nombres_de_regla`, `ordenes_de_regla`), solo en
      módulos activos.
    - desactivar: secciones activas de cliente que quedan sin ningún módulo activo; no salen en el menú.
    - avisos (no se arreglan solos): URL sin regla, módulos activos fuera de toda sección activa, módulos inactivos
      ligados a una sección activa y URL que ya no abren ninguna pantalla.
    Nunca toca permisos por rol (GroupModulo) ni URL."""
    orden_seed = _orden_de_seed() if orden_seed is None else orden_seed
    rutas = rutas_de_la_foto(modulos, secciones)
    activas = _activas(secciones)
    por_nombre = {}
    for seccion in activas:
        por_nombre.setdefault(seccion['nombre'], seccion)
    nombres, ordenes = nombres_de_regla(), ordenes_de_regla()
    miembros = {s['id']: set(s['modulos']) for s in secciones}
    en_menu, traslados, nuevo_orden, problemas = [], [], {}, {}

    def avisar(pk, texto):
        textos = problemas.setdefault((modulos[pk]['nombre'], modulos[pk]['url']), [])
        if texto not in textos:
            textos.append(texto)
    for seccion in activas:
        for pk in seccion['modulos']:
            if pk in modulos and modulos[pk]['status'] and pk not in en_menu:
                en_menu.append(pk)
    for pk in sorted(en_menu):
        datos = modulos[pk]
        actuales = [s for s in activas if pk in s['modulos']]
        destino_nombre = etapas.seccion_de_url(datos['url'], rutas)
        if destino_nombre is None:
            avisar(pk, f"ninguna regla de seguridad/etapas.py la cubre; se queda en {', '.join(s['nombre'] for s in actuales)}")
            continue
        if destino_nombre == SECCION_ADMINISTRATIVA:
            if not any(es_de_administrador(s) for s in actuales):
                avisar(pk, 'es administrativa y no está en ninguna sección de Administrador: muévela desde Administrar '
                           'Sidebar')
            continue
        if [s['nombre'] for s in actuales] == [destino_nombre]:
            continue
        destino = por_nombre.get(destino_nombre)
        if destino is None:
            avisar(pk, f"va en {destino_nombre}, pero esa sección no está activa: no se mueve")
            continue
        orden = orden_seed.get((destino_nombre, _url(datos['url'])), datos['orden'])
        traslados.append({'id': pk, 'url': datos['url'], 'nombre': datos['nombre'],
                          'secciones_antes': sorted(s['id'] for s in secciones if pk in s['modulos']),
                          'de': [s['nombre'] for s in actuales], 'destino': destino['id'], 'destino_nombre': destino_nombre,
                          'orden_antes': datos['orden'], 'orden_despues': orden})
        for seccion in actuales:
            miembros[seccion['id']].discard(pk)
        miembros[destino['id']].add(pk)
        nuevo_orden[pk] = orden
    renombres = [{'id': pk, 'url': d['url'], 'antes': d['nombre'], 'despues': nombres[_url(d['url'])]}
                 for pk, d in sorted(modulos.items())
                 if d['status'] and _url(d['url']) in nombres and d['nombre'] != nombres[_url(d['url'])]]
    cambios_orden = []
    for pk, d in sorted(modulos.items()):
        objetivo = ordenes.get(_url(d['url']), nuevo_orden.get(pk))
        if d['status'] and objetivo is not None and objetivo != d['orden']:
            cambios_orden.append({'id': pk, 'url': d['url'], 'nombre': d['nombre'], 'antes': d['orden'], 'despues': objetivo})
    for traslado in traslados:
        traslado['orden_despues'] = next((c['despues'] for c in cambios_orden if c['id'] == traslado['id']),
                                         traslado['orden_antes'])
    desactivar = [{'id': s['id'], 'nombre': s['nombre']} for s in activas if not es_de_administrador(s)
                  and not any(pk in modulos and modulos[pk]['status'] for pk in miembros[s['id']])]
    ligados = {pk for s in activas for pk in s['modulos']}
    for pk, d in sorted(modulos.items()):
        if d['status'] and pk not in ligados:
            avisar(pk, 'no está en ninguna sección activa: no sale en el menú. Si debe salir, agrégala desde Administrar Sidebar')
        elif not d['status'] and pk in ligados:
            avisar(pk, 'está inactiva y sigue ligada a una sección: no sale en el menú')
        if d['status'] and d['url'] and not existe(d['url']):
            avisar(pk, 'la URL ya no abre ninguna pantalla. Revísala en Mantenimiento Urls')
    avisos = [f"{nombre} ({url}): {'; '.join(textos)}." for (nombre, url), textos in problemas.items()]
    return {'traslados': traslados, 'renombres': renombres, 'ordenes': cambios_orden, 'desactivar': desactivar,
            'avisos': avisos, 'sin_cambios': not (traslados or renombres or cambios_orden or desactivar)}


def describir(plan):
    """Líneas de "esto es lo que pasará", fila por fila."""
    lineas = ['SECCIÓN DE CADA MÓDULO (ModuloGrupo.modulos)']
    lineas += [f"  {t['nombre']} ({t['url']}): {', '.join(t['de'])} -> {t['destino_nombre']}" for t in plan['traslados']] \
        or ['  sin cambios']
    lineas.append('\nNOMBRES (Modulo.nombre)')
    lineas += [f"  {r['antes']} -> {r['despues']} ({r['url']})" for r in plan['renombres']] or ['  sin cambios']
    lineas.append('\nORDEN DENTRO DE LA SECCIÓN (Modulo.orden)')
    lineas += [f"  {o['nombre']} ({o['url']}): {o['antes']} -> {o['despues']}" for o in plan['ordenes']] or ['  sin cambios']
    lineas.append('\nSECCIONES SIN MÓDULOS ACTIVOS QUE SE DESACTIVAN (no se borran)')
    lineas += [f"  {s['nombre']} (id {s['id']})" for s in plan['desactivar']] or ['  ninguna']
    lineas += [f'AVISO: {aviso}' for aviso in plan['avisos']]
    lineas.append('\nNo se tocan los permisos por rol (GroupModulo) ni las URL. No se borra ninguna fila.')
    return lineas
