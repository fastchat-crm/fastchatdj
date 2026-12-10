"""Árbol de URLs (/seguridad/arbol-de-url/) y árbol de grupos (/seguridad/arbol-de-grupos-url/): filtros por perfil y
rol, y mover un módulo de sección.

Solo mandan las tablas (pedido del dueño, 2026-12-10: "poner perfil, roles … filtros por eso"):
- el perfil de una URL es `Modulo.perfil` y el de una sección `ModuloGrupo.perfil` (Cliente, Administrador o Ambos);
- los roles de un módulo son los `GroupModulo` activos que lo tienen, los mismos que dan acceso en
  `core.funciones_menu.modulos_del_rol`.
El filtro de perfil es exacto: «Ambos» muestra lo marcado como Ambos, no lo de los dos perfiles.
"""
import json
from types import SimpleNamespace

from django.db.models import Prefetch

from seguridad.models import PERFILES_MODULO

NOMBRES_PERFIL = dict(PERFILES_MODULO)


def leer_filtros(datos):
    """Filtros de la consulta GET validados: perfil (clave de `PERFILES_MODULO` o ''), rol (id de Group o 0),
    criterio (texto), app (prefijo de `urls_sistema` o '') y modulo_grupo (ids de sección)."""
    perfil = (datos.get('perfil') or '').strip()
    try:
        rol = max(int(datos.get('rol') or 0), 0)
    except (TypeError, ValueError):
        rol = 0
    secciones = []
    for valor in (datos.getlist('modulo_grupo') if hasattr(datos, 'getlist') else datos.get('modulo_grupo') or []):
        try:
            secciones.append(int(valor))
        except (TypeError, ValueError):
            continue
    return {'perfil': perfil if perfil in NOMBRES_PERFIL else '', 'rol': rol,
            'criterio': (datos.get('criterio') or '').strip(), 'app': (datos.get('app') or '').strip(),
            'modulo_grupo': secciones}


def hay_filtros(filtros):
    return any(filtros[clave] for clave in ('perfil', 'rol', 'criterio', 'app', 'modulo_grupo'))


def roles_disponibles():
    """Roles (Group) con su asignación de URLs activa, por nombre: [{'id', 'nombre'}]."""
    from django.contrib.auth.models import Group
    return [{'id': pk, 'nombre': nombre} for pk, nombre in
            Group.objects.filter(groupmodulo__status=True).order_by('name').values_list('id', 'name')]


def roles_por_modulo():
    """{modulo_id: [{'id', 'nombre'}]} de los roles activos que tienen cada módulo activo. Una sola consulta."""
    from seguridad.models import GroupModulo
    filas = (GroupModulo.modulos.through.objects
             .filter(groupmodulo__status=True, modulo__status=True)
             .order_by('groupmodulo__group__name')
             .values_list('modulo_id', 'groupmodulo__group_id', 'groupmodulo__group__name'))
    roles = {}
    for modulo_id, rol_id, nombre in filas:
        roles.setdefault(modulo_id, []).append({'id': rol_id, 'nombre': nombre})
    return roles


def _coincide(texto, *campos):
    texto = texto.lower()
    return any(texto in (campo or '').lower() for campo in campos)


def _perfil(clave):
    return {'clave': clave, 'nombre': NOMBRES_PERFIL.get(clave, clave)}


def arbol_urls(filtros, urls_sistema):
    """Aplicaciones del diccionario de URLs con cada pantalla, su módulo (si existe), su perfil y sus roles.

    Devuelve [SimpleNamespace(nombre, url, entradas)]; cada entrada trae `nombre`, `url`, `modulos` (activos con esa
    URL), `perfiles` y `roles`. Con filtro de perfil o rol solo salen las pantallas con un módulo que lo cumple; con
    cualquier filtro, las aplicaciones sin pantallas que lo cumplan no salen. No modifica `urls_sistema`."""
    from seguridad.models import Modulo, ModuloGrupo
    por_url = {}
    for modulo in Modulo.objects.filter(status=True).order_by('orden', 'id').values('id', 'url', 'nombre', 'perfil'):
        por_url.setdefault((modulo['url'] or '').strip().lower(), []).append(modulo)
    roles = roles_por_modulo()
    de_secciones = None
    if filtros['modulo_grupo']:
        de_secciones = set(ModuloGrupo.objects.filter(pk__in=filtros['modulo_grupo'], status=True)
                           .values_list('modulos__id', flat=True))
    aplicaciones = []
    for app in urls_sistema:
        if filtros['app'] and app['url'] != filtros['app']:
            continue
        entradas = []
        for sub in app.get('sub_urls') or ():
            url = f"/{app['url']}{sub['url']}"
            modulos = [m for m in por_url.get(url.lower(), [])
                       if (not filtros['perfil'] or m['perfil'] == filtros['perfil'])
                       and (not filtros['rol'] or any(r['id'] == filtros['rol'] for r in roles.get(m['id'], [])))
                       and (de_secciones is None or m['id'] in de_secciones)]
            if (filtros['perfil'] or filtros['rol'] or de_secciones is not None) and not modulos:
                continue
            if filtros['criterio'] and not _coincide(filtros['criterio'], sub['nombre'], url,
                                                     *(m['nombre'] for m in modulos)):
                continue
            vistos, roles_url = set(), []
            for modulo in modulos:
                for rol in roles.get(modulo['id'], []):
                    if rol['id'] not in vistos:
                        vistos.add(rol['id'])
                        roles_url.append(rol)
            perfiles = []
            for modulo in modulos:
                if modulo['perfil'] not in [p['clave'] for p in perfiles]:
                    perfiles.append(_perfil(modulo['perfil']))
            entradas.append(SimpleNamespace(nombre=sub['nombre'], url=url, modulos=modulos, perfiles=perfiles,
                                            roles=sorted(roles_url, key=lambda r: r['nombre'].lower())))
        if entradas or not hay_filtros(filtros):
            aplicaciones.append(SimpleNamespace(nombre=app['nombre'], url=app['url'], entradas=entradas))
    return aplicaciones


def arbol_grupos(filtros):
    """Secciones activas del menú (por prioridad) con sus módulos activos (por orden), su perfil y sus roles.

    Devuelve (bloques, para_mover). `bloques`: las secciones que cumplen los filtros (perfil de la sección, rol y
    texto de los módulos); con filtro de rol o texto, una sección sin módulos que lo cumplan no sale. `para_mover`:
    todas las secciones activas con todos sus módulos activos, para «Mover a…» (el destino no depende del filtro).
    Dos consultas para secciones y módulos y una para los roles."""
    from seguridad.models import Modulo, ModuloGrupo
    roles = roles_por_modulo()
    secciones = (ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id')
                 .prefetch_related(Prefetch('modulos', queryset=Modulo.objects.filter(status=True).order_by('orden', 'id'),
                                            to_attr='modulos_del_arbol')))
    bloques, para_mover = [], []
    for seccion in secciones:
        modulos = seccion.modulos_del_arbol
        para_mover.append({'id': seccion.id, 'nombre': seccion.nombre, 'modulos': [
            {'id': m.id, 'nombre': m.nombre, 'orden': m.orden, 'url': m.url, 'nombre_base': ''} for m in modulos]})
        if filtros['perfil'] and seccion.perfil != filtros['perfil']:
            continue
        entradas = []
        for modulo in modulos:
            roles_modulo = roles.get(modulo.id, [])
            if filtros['rol'] and not any(r['id'] == filtros['rol'] for r in roles_modulo):
                continue
            if filtros['criterio'] and not _coincide(filtros['criterio'], modulo.nombre, modulo.url):
                continue
            entradas.append(SimpleNamespace(id=modulo.id, nombre=modulo.nombre, url=modulo.url, orden=modulo.orden,
                                            perfil=_perfil(modulo.perfil), roles=roles_modulo))
        if (filtros['rol'] or filtros['criterio']) and not entradas:
            continue
        bloques.append(SimpleNamespace(id=seccion.id, nombre=seccion.nombre, icono=seccion.icono or 'fa fa-folder',
                                       perfil=_perfil(seccion.perfil), entradas=entradas, total=len(modulos)))
    return bloques, para_mover


def leer_cambios(valores):
    """[{'pk_destino', 'pk_modulo', 'orden'}] de los `c_modulos` (JSON) del formulario. Un JSON roto rechaza todo el
    lote (ValueError: no se guarda nada); un cambio con ids que no son números positivos se descarta."""
    cambios = []
    for valor in valores:
        try:
            dato = json.loads(valor)
        except (TypeError, ValueError):
            raise ValueError('No se pudo mover el módulo: los datos enviados no son válidos. No se guardó nada.')
        if not isinstance(dato, dict):
            raise ValueError('No se pudo mover el módulo: los datos enviados no son válidos. No se guardó nada.')
        try:
            cambio = {clave: int(dato.get(clave) or 0) for clave in ('pk_destino', 'pk_modulo', 'orden')}
        except (TypeError, ValueError):
            continue
        if cambio['pk_destino'] > 0 and cambio['pk_modulo'] > 0 and cambio['orden'] >= 0:
            cambios.append(cambio)
    return cambios


def mover_modulos(cambios, usuario):
    """Pone cada módulo solo en la sección de destino (sale de las otras activas) con el orden pedido. No toca los
    roles (GroupModulo). Módulos o secciones inexistentes o inactivos se saltan. Devuelve los movimientos hechos:
    [SimpleNamespace(modulo, destino, de=[nombres de sección], orden_antes)] para auditarlos con `log()`."""
    from django.db import transaction

    from seguridad.models import Modulo, ModuloGrupo
    hechos = []
    with transaction.atomic():
        for cambio in cambios:
            destino = ModuloGrupo.objects.filter(pk=cambio['pk_destino'], status=True).first()
            modulo = Modulo.objects.filter(pk=cambio['pk_modulo'], status=True).first()
            if not destino or not modulo:
                continue
            actuales = list(ModuloGrupo.objects.filter(modulos=modulo, status=True).order_by('prioridad', 'id'))
            if [s.id for s in actuales] == [destino.id] and modulo.orden == cambio['orden']:
                continue
            orden_antes = modulo.orden
            if modulo.orden != cambio['orden']:
                modulo.orden = cambio['orden']
                modulo.save(usuario_id=usuario.id)
            for otra in actuales:
                if otra.id != destino.id:
                    otra.modulos.remove(modulo)
            destino.modulos.add(modulo)
            hechos.append(SimpleNamespace(modulo=modulo, destino=destino, de=[s.nombre for s in actuales],
                                          orden_antes=orden_antes))
    return hechos
