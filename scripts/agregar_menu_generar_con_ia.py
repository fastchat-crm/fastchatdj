"""Agrega «Generar con IA» (/publicaciones/generar-con-ia/) al menú lateral, justo debajo de «Planificador»
(/publicaciones/planificador/), en la misma sección activa donde está el Planificador (hoy «Conexión y
Planificación»), y en los mismos roles que hoy tienen el Planificador. Pedido del dueño 2026-12-10: la pantalla tiene
su propia ruta y su propio módulo, separada del Planificador. Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv):
  python scripts/agregar_menu_generar_con_ia.py                       plan, no escribe
  python scripts/agregar_menu_generar_con_ia.py --aplicar             respalda a JSON y aplica
  python scripts/agregar_menu_generar_con_ia.py --revertir RESPALDO   deja la entrada como estaba

Qué toca, y nada más:
- `Modulo` con url /publicaciones/generar-con-ia/: lo crea, o reactiva y renombra el que ya exista: «Generar con IA»,
  perfil «ambos», orden = el del Planificador (el menú ordena por orden e id, así queda justo después de él).
- Sección del menú (`ModuloGrupo` activa): la(s) donde está el Planificador. Si la entrada ya estaba en otra, se quita.
- Permisos (`GroupModulo`): los roles activos que tienen el Planificador. Sin el módulo en un rol, `secure_module` no
  deja abrir la ruta nueva (ya no cuelga de /publicaciones/planificador/): aplicar ANTES de reiniciar con el código
  nuevo, o los clientes verán «No tienes acceso» en Generar con IA.
No borra filas: revertir quita la entrada de las secciones y roles que no tenía y, si el script la creó, la desactiva.
El respaldo se escribe antes de tocar nada y solo se marca aplicado si la transacción terminó. Si la entrada ya está
como debe, `--aplicar` avisa y no escribe nada. Ver .ai/docs/planificador_contenido.md § Generar con IA.
"""
import json
import os
import sys
from datetime import datetime

URL = '/publicaciones/generar-con-ia/'
NOMBRE = 'Generar con IA'
PERFIL = 'ambos'
URL_PLANIFICADOR = '/publicaciones/planificador/'
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    """Estado actual y destino, sin escribir: dict con modulo, planificador, secciones y roles."""
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    planificador = Modulo.objects.filter(url=URL_PLANIFICADOR, status=True).order_by('id').first()
    modulo = Modulo.objects.filter(url=URL).order_by('-status', 'id').first()
    if planificador is None:
        return {'modulo': modulo, 'planificador': None, 'secciones': [], 'roles': []}
    secciones = list(ModuloGrupo.objects.filter(status=True, modulos=planificador).order_by('prioridad', 'id'))
    roles = list(GroupModulo.objects.filter(status=True, modulos=planificador).select_related('group')
                 .distinct().order_by('id'))
    return {'modulo': modulo, 'planificador': planificador, 'secciones': secciones, 'roles': roles}


def mostrar(destino):
    modulo = destino['modulo']
    if modulo is None:
        print(f'Entrada: no existe; se crea "{NOMBRE}" ({URL}).')
    else:
        estado = 'activa' if modulo.status else 'inactiva: se reactiva'
        print(f'Entrada: existe (id {modulo.id}, "{modulo.nombre}", {estado}); queda como "{NOMBRE}".')
    if destino['planificador'] is None:
        print(f'Planificador ({URL_PLANIFICADOR}): NO existe activo; no se aplica.')
        return
    print(f'Orden: {destino["planificador"].orden}, justo después de "{destino["planificador"].nombre}".')
    print('Sección del menú: ' + (', '.join(f'{s.nombre} (id {s.id})' for s in destino['secciones'])
                                  or 'NINGUNA activa con el Planificador') + '.')
    print('Roles: ' + (', '.join(f'{rol.group.name} (id {rol.group_id})' for rol in destino['roles'])
                       or 'NINGUNO tiene el Planificador') + '.')


def ya_aplicado(destino):
    """True si la entrada ya está activa, con nombre, orden y perfil, solo en sus secciones y en todos los roles."""
    modulo, planificador = destino['modulo'], destino['planificador']
    if modulo is None or planificador is None or not modulo.status:
        return False
    if (modulo.nombre, modulo.orden, modulo.perfil) != (NOMBRE, planificador.orden, PERFIL):
        return False
    if set(modulo.modulogrupo_set.values_list('id', flat=True)) != {s.pk for s in destino['secciones']}:
        return False
    return all(rol.modulos.filter(pk=modulo.pk).exists() for rol in destino['roles'])


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def ruta_respaldo(directorio=None):
    """Ruta nueva para el respaldo dentro de `directorio`, que se crea si no existe."""
    directorio = directorio or DIRECTORIO_RESPALDO
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'menu_generar_con_ia_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def aplicar(destino, directorio=None):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado (no
    escribe nada, tampoco un respaldo nuevo)."""
    from django.db import transaction
    from seguridad.models import Modulo
    if destino['planificador'] is None or not destino['secciones'] or not destino['roles']:
        raise SystemExit('No se aplicó: falta el Planificador activo, su sección del menú o un rol que lo tenga.')
    if ya_aplicado(destino):
        return None
    modulo = destino['modulo']
    respaldo = {
        'fecha': datetime.now().isoformat(timespec='seconds'),
        'modulo': None if modulo is None else {'id': modulo.id, 'nombre': modulo.nombre, 'orden': modulo.orden,
                                               'perfil': modulo.perfil, 'status': modulo.status},
        'secciones': [] if modulo is None else sorted(modulo.modulogrupo_set.values_list('id', flat=True)),
        'roles': [] if modulo is None else sorted(modulo.groupmodulo_set.values_list('id', flat=True)),
        'aplicado': False,
    }
    ruta = ruta_respaldo(directorio)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        if modulo is None:
            modulo = Modulo(url=URL)
        modulo.nombre, modulo.orden, modulo.perfil, modulo.status = NOMBRE, destino['planificador'].orden, PERFIL, True
        modulo.save()
        respaldo['modulo_id'] = modulo.id
        destino_ids = {s.pk for s in destino['secciones']}
        for otra in modulo.modulogrupo_set.exclude(pk__in=destino_ids):
            otra.modulos.remove(modulo)
        for seccion in destino['secciones']:
            seccion.modulos.add(modulo)
        for rol in destino['roles']:
            rol.modulos.add(modulo)
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    return ruta


def revertir(ruta):
    """Deja la entrada como estaba antes de `aplicar` según el respaldo."""
    from django.db import transaction
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if not respaldo.get('aplicado'):
        print('Ese respaldo no llegó a aplicarse: no hay nada que revertir.')
        return False
    with transaction.atomic():
        modulo = Modulo.objects.get(pk=respaldo['modulo_id'])
        for seccion in ModuloGrupo.objects.filter(modulos=modulo).exclude(pk__in=respaldo['secciones']):
            seccion.modulos.remove(modulo)
        for seccion in ModuloGrupo.objects.filter(pk__in=respaldo['secciones']):
            seccion.modulos.add(modulo)
        for rol in GroupModulo.objects.filter(modulos=modulo).exclude(pk__in=respaldo['roles']):
            rol.modulos.remove(modulo)
        for rol in GroupModulo.objects.filter(pk__in=respaldo['roles']):
            rol.modulos.add(modulo)
        anterior = respaldo['modulo']
        if anterior is None:
            modulo.status = False
        else:
            modulo.nombre, modulo.orden, modulo.perfil, modulo.status = (
                anterior['nombre'], anterior['orden'], anterior['perfil'], anterior['status'])
        modulo.save()
    return True


def main(argumentos=None):
    argumentos = sys.argv[1:] if argumentos is None else list(argumentos)
    preparar_django()
    if '--revertir' in argumentos:
        posicion = argumentos.index('--revertir') + 1
        if posicion >= len(argumentos):
            print('Falta la ruta del respaldo: --revertir RESPALDO')
            return 2
        ruta = argumentos[posicion]
        if revertir(ruta):
            print(f'REVERTIDO desde {ruta}.')
        return 0
    destino = plan()
    mostrar(destino)
    if '--aplicar' not in argumentos:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    ruta = aplicar(destino)
    if ruta is None:
        print('\nNada que hacer: «Generar con IA» ya está en el menú y en los roles. No se escribió nada.')
        return 0
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/agregar_menu_generar_con_ia.py --revertir ' + ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main())
