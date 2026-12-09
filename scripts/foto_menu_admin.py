"""Foto del menú (solo lectura): no escribe nada en la base.

Lote secciones_admin_1 (2026-12-08, ver staging_diseno/propuestas/secciones_admin_bd.md §5). Guarda en un JSON, con el
código desplegado en ese momento:
  (a) el menú del perfil Administrador de cada usuario que tiene ese perfil, tal como lo pinta `templates/base.html`:
      cada sección con su nombre, icono, enlace directo y entradas (id, nombre del menú, url) en su orden, más los ids
      de las que no se pintan pero quedan en la sección para la miga de pan (`ocultas`);
  (b) para cada usuario con menú (perfil administrativo de la empresa o perfil Administrador), lo que ve en el perfil
      Cliente: `modulos_del_menu(CLIENTE, ...)` (permitidos y del menú) y las secciones con sus ids;
  (c) `perfiles.rutas_administrativas()`.
Se corre antes y después de cada lote del menú: las dos fotos tienen que ser iguales. `scripts/separar_plataforma.py`
compara contra la última.

Uso (desde la raíz del proyecto, con el venv):
  python scripts/foto_menu_admin.py                        guarda /home/fastchat/respaldos/menu/foto_menu_<fecha>.json
  python scripts/foto_menu_admin.py --salida RUTA          guarda en RUTA
  python scripts/foto_menu_admin.py --comparar FOTO        compara el menú de ahora con FOTO; sale con 1 si cambió
  python scripts/foto_menu_admin.py --proyecto RUTA ...    usa el código de RUTA (p. ej. antes de aplicar el lote)
"""
import json
import os
import sys
from datetime import datetime

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRECTORIO_RESPALDO = os.environ.get('FASTCHAT_RESPALDOS_MENU') or '/home/fastchat/respaldos/menu'


def _modulos_id(usuario):
    """Los mismos ids que `core.funciones.addData`: los módulos de los roles del usuario."""
    from seguridad.models import GroupModulo
    return list(GroupModulo.objects.filter(group__in=usuario.groups.all()).values_list('modulos__id', flat=True))


def _secciones_del_administrador(modulos_id):
    """Las secciones del menú del perfil Administrador, como `core.funciones.addData` (desde el lote secciones_admin_2,
    las secciones guardadas con perfil Administrador)."""
    from seguridad.etapas import secciones_administrativas
    return secciones_administrativas(modulos_id)


def menu_administrador(modulos_id):
    """[{nombre, icono, enlace, entradas: [{id, nombre_menu, etiqueta_menu, url}], ocultas: [ids]}] en el orden del menú."""
    from seguridad.templatetags.templatefunctions import entradas_menu
    visibles = set(modulos_id)
    contexto = {'agrupar_menu_por_red': False, 'modulos_id': modulos_id, 'ruta_val': None, 'menu_administrativo': True}
    menu = []
    for grupo in _secciones_del_administrador(modulos_id):
        todos = list(grupo.modulos_activos)
        entradas = [] if grupo.enlace else [
            {'id': modulo.id, 'nombre_menu': modulo.nombre_menu, 'etiqueta_menu': modulo.etiqueta_menu, 'url': modulo.url}
            for modulo in entradas_menu(contexto, todos) if modulo.id in visibles]
        pintadas = {entrada['id'] for entrada in entradas}
        if not grupo.enlace and not entradas:
            continue
        menu.append({'nombre': grupo.nombre, 'icono': grupo.icono, 'enlace': grupo.enlace or '', 'entradas': entradas,
                     'ocultas': sorted({modulo.id for modulo in todos} - pintadas)})
    return menu


def menu_cliente(modulos_id):
    """Lo que ve el usuario en el perfil Cliente (sin filtrar por redes): permitidos, del menú y secciones con sus ids."""
    from seguridad.models import ModuloGrupo
    from seguridad.perfiles import CLIENTE, modulos_del_menu
    permitidos, del_menu = modulos_del_menu(CLIENTE, modulos_id)
    del_menu = set(del_menu)
    secciones = []
    for grupo in ModuloGrupo.objects.filter(status=True, modulos__id__in=del_menu).distinct().order_by('prioridad', 'id'):
        ids = sorted(set(grupo.modulos.filter(status=True).values_list('id', flat=True)) & del_menu)
        secciones.append([grupo.nombre, ids])
    return {'permitidos': sorted(permitidos), 'del_menu': sorted(del_menu), 'secciones': secciones}


def foto():
    from django.contrib.auth import get_user_model
    from django.core.cache import cache
    from seguridad.perfiles import ADMINISTRATIVO, CLAVE_CACHE_RUTAS, perfiles_de, rutas_administrativas
    cache.delete(CLAVE_CACHE_RUTAS)
    administrador, cliente = {}, {}
    for usuario in get_user_model().objects.filter(is_active=True).order_by('id'):
        tiene_admin = ADMINISTRATIVO in perfiles_de(usuario)
        if not (tiene_admin or usuario.es_administrativo()):
            continue
        modulos_id = _modulos_id(usuario)
        cliente[str(usuario.id)] = menu_cliente(modulos_id)
        if tiene_admin:
            administrador[str(usuario.id)] = menu_administrador(modulos_id)
    return {'administrador': administrador, 'cliente': cliente, 'rutas': list(rutas_administrativas())}


def comparar(antes, despues):
    """Líneas con cada diferencia entre dos fotos (vacía si son iguales). No compara la fecha."""
    diferencias = []
    if antes.get('rutas') != despues.get('rutas'):
        ganan = sorted(set(despues.get('rutas') or ()) - set(antes.get('rutas') or ()))
        pierden = sorted(set(antes.get('rutas') or ()) - set(despues.get('rutas') or ()))
        diferencias.append(f'Rutas administrativas: se suman {ganan or "ninguna"}; salen {pierden or "ninguna"}.')
    for parte, titulo in (('administrador', 'Menú del Administrador'), ('cliente', 'Perfil Cliente')):
        a, d = antes.get(parte) or {}, despues.get(parte) or {}
        for usuario in sorted(set(a) | set(d), key=int):
            if usuario not in a or usuario not in d:
                diferencias.append(f'{titulo}, usuario {usuario}: está solo en la foto de {"después" if usuario in d else "antes"}.')
            elif a[usuario] != d[usuario]:
                diferencias.append(f'{titulo}, usuario {usuario}: cambió.\n    antes:   {json.dumps(a[usuario], ensure_ascii=False)}'
                                   f'\n    después: {json.dumps(d[usuario], ensure_ascii=False)}')
    return diferencias


def resumen(datos):
    lineas = [f"Rutas administrativas: {len(datos['rutas'])}",
              f"Usuarios con perfil Administrador: {len(datos['administrador'])}",
              f"Usuarios con menú en el perfil Cliente: {len(datos['cliente'])}"]
    primero = next(iter(datos['administrador'].values()), None)
    if primero:
        lineas.append('Menú del Administrador (primer usuario):')
        for seccion in primero:
            detalle = f"enlace {seccion['enlace']}" if seccion['enlace'] else ', '.join(
                entrada['nombre_menu'] for entrada in seccion['entradas'])
            lineas.append(f"  {seccion['nombre']} ({seccion['icono']}): {detalle}")
    return lineas


def _escribir(ruta, datos):
    os.makedirs(os.path.dirname(ruta) or '.', exist_ok=True)
    temporal = f'{ruta}.tmp'
    with open(temporal, 'w', encoding='utf-8') as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=1)
    os.replace(temporal, ruta)


def _valor(argv, opcion):
    if opcion not in argv:
        return None
    posicion = argv.index(opcion) + 1
    if posicion >= len(argv):
        raise SystemExit(f'Falta el valor de {opcion}.')
    return argv[posicion]


def main(argv):
    datos = foto()
    comparar_con = _valor(argv, '--comparar')
    if comparar_con:
        with open(comparar_con, encoding='utf-8') as archivo:
            antes = json.load(archivo)
        diferencias = comparar(antes, datos)
        if diferencias:
            print(f'EL MENÚ CAMBIÓ respecto de {comparar_con}:')
            print('\n'.join(diferencias))
            return 1
        print(f'Igual a {comparar_con}: ningún usuario gana ni pierde pantallas y el menú del Administrador es idéntico.')
        return 0
    ruta = _valor(argv, '--salida') or os.path.join(DIRECTORIO_RESPALDO, f'foto_menu_{datetime.now():%Y%m%d_%H%M%S}.json')
    _escribir(ruta, {'creado': datetime.now().isoformat(timespec='seconds'), **datos})
    print('\n'.join(resumen(datos)))
    print(f'Foto guardada en {ruta}. No se escribió nada en la base.')
    return 0


def _preparar_django(proyecto):
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


if __name__ == '__main__':
    _preparar_django(_valor(sys.argv[1:], '--proyecto') or PROYECTO)
    sys.exit(main(sys.argv[1:]))
