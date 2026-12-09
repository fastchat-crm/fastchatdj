"""Menú y acceso a pantallas: solo mandan las tablas (portado de Softar, 2026-12-09).

- Qué puede abrir un usuario: los `Modulo` de sus roles (`GroupModulo`). Nada más.
- Qué ve en el menú: las secciones (`ModuloGrupo`) del perfil activo o de «ambos», con los módulos de sus roles
  cuyo perfil es el activo o «ambos», en el orden y con el nombre guardados.

No hay listas de rutas, nombres ni secciones en el código: lo que se marca en Seguridad es lo que pasa.
"""
from types import SimpleNamespace

AMBOS = 'ambos'


def modulos_del_rol(usuario):
    """Módulos activos de todos los roles del usuario: lista de dicts `id`, `url`, `nombre`, `orden`, `perfil`."""
    from seguridad.models import GroupModulo, Modulo
    ids = GroupModulo.objects.filter(group__in=usuario.groups.all(), status=True).values_list('modulos__id', flat=True)
    return list(Modulo.objects.filter(id__in=ids, status=True).order_by('orden', 'id')
                .values('id', 'url', 'nombre', 'orden', 'perfil'))


def tiene_acceso(modulos, ruta):
    """True si la ruta cuelga de la URL de alguno de los módulos del usuario."""
    ruta = (ruta or '').lower()
    return any((m['url'] or '').strip() and ruta.startswith(m['url'].strip().lower()) for m in modulos)


def arbol_menu(perfil, modulos):
    """Secciones del menú para `perfil` con los módulos del usuario. Devuelve (secciones, ids de módulo del menú).

    Cada sección trae `id`, `nombre`, `icono`, `perfil`, `prioridad` y `modulos_activos`; cada módulo, `id`, `url`,
    `nombre` y `orden`. Una sección sin módulos visibles no sale.
    """
    from seguridad.models import ModuloGrupo
    perfiles = [perfil, AMBOS]
    visibles = {m['id']: m for m in modulos if m['perfil'] in perfiles}
    if not visibles:
        return [], []
    filas = list(ModuloGrupo.objects.filter(status=True, perfil__in=perfiles, modulos__id__in=list(visibles))
                 .order_by('prioridad', 'id').distinct().values('id', 'nombre', 'icono', 'prioridad', 'perfil'))
    vinculos = ModuloGrupo.modulos.through.objects.filter(
        modulogrupo_id__in=[f['id'] for f in filas], modulo_id__in=list(visibles),
    ).values_list('modulogrupo_id', 'modulo_id')
    por_seccion = {}
    for seccion_id, modulo_id in vinculos:
        por_seccion.setdefault(seccion_id, []).append(visibles[modulo_id])
    secciones, en_menu = [], []
    for fila in filas:
        activos = sorted(por_seccion.get(fila['id'], []), key=lambda m: (m['orden'], m['id']))
        if not activos:
            continue
        en_menu.extend(m['id'] for m in activos)
        secciones.append(SimpleNamespace(
            id=fila['id'], nombre=fila['nombre'], icono=fila['icono'], perfil=fila['perfil'],
            prioridad=fila['prioridad'],
            modulos_activos=[SimpleNamespace(id=m['id'], url=m['url'], nombre=m['nombre'], orden=m['orden'])
                             for m in activos],
        ))
    return secciones, en_menu


def modulo_activo(modulos, ruta):
    """El módulo del usuario de URL más larga que cubre la ruta, o None."""
    ruta = (ruta or '').lower()
    candidatos = [m for m in modulos if (m['url'] or '').strip() not in ('', '/') and ruta.startswith(m['url'].lower())]
    return max(candidatos, key=lambda m: len(m['url'])) if candidatos else None
