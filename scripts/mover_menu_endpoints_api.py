"""Mueve "Conexiones con otros sistemas (API)" (/crm/endpoints_api/) de Plataforma a Asistente IA, junto a "Flujos de
chatbot", y la da a los roles que ya tienen Flujos de chatbot. Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/mover_menu_endpoints_api.py                       plan, no escribe
  python scripts/mover_menu_endpoints_api.py --aplicar             respalda a JSON y aplica
  python scripts/mover_menu_endpoints_api.py --revertir RESPALDO   deja la entrada como estaba

Qué toca, y nada más (`seguridad.etapas.URL_ENDPOINTS_API`): el `Modulo` /crm/endpoints_api/ que ya existe sale de
cualquier otra sección (Plataforma) y entra en la sección de /crm/departamentos_chatbots/, con su nombre nuevo y el orden
de Flujos de chatbot; se agrega a cada rol (`GroupModulo`) que ya tiene /crm/departamentos_chatbots/. No quita la
entrada de ningún rol ni crea filas. Despliega el código (alcance por dueño) y corre la migración ANTES de `--aplicar`:
sin el alcance, un cliente vería los endpoints de todos.
"""
import json
import os
import sys
from datetime import datetime

HERMANA = '/crm/departamentos_chatbots/'
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    """Estado actual y destino, sin escribir: dict con modulo, hermana, seccion, roles y nombre."""
    from seguridad.etapas import NOMBRES_MENU, URL_ENDPOINTS_API
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    modulo = Modulo.objects.filter(url=URL_ENDPOINTS_API).order_by('-status', 'id').first()
    hermana = Modulo.objects.filter(url=HERMANA, status=True).order_by('id').first()
    seccion = (ModuloGrupo.objects.filter(status=True, modulos__url=HERMANA, modulos__status=True)
               .order_by('prioridad', 'id').first())
    roles = list(GroupModulo.objects.filter(modulos__url=HERMANA, modulos__status=True).select_related('group')
                 .distinct().order_by('id'))
    return {'modulo': modulo, 'hermana': hermana, 'seccion': seccion, 'roles': roles,
            'nombre': NOMBRES_MENU[URL_ENDPOINTS_API]}


def mostrar(destino):
    modulo, seccion = destino['modulo'], destino['seccion']
    print(f'[{destino["nombre"]}] /crm/endpoints_api/')
    if modulo is None:
        print('  Entrada: NO EXISTE; este script no la crea.')
    else:
        estado = 'activa' if modulo.status else 'inactiva: se reactiva'
        print(f'  Entrada: id {modulo.id}, "{modulo.nombre}", {estado}.')
        otras = [s.nombre for s in modulo.modulogrupo_set.all() if s != seccion]
        if otras and seccion:
            print('  Se quita de: ' + ', '.join(otras) + '.')
    print(f'  Sección del menú: {seccion.nombre} (id {seccion.id}).' if seccion else
          f'  Sección del menú: NINGUNA tiene {HERMANA}.')
    if destino['roles']:
        print(f'  Roles (los que tienen {HERMANA}): '
              + ', '.join(f'{rol.group.name} (id {rol.group_id})' for rol in destino['roles']) + '.')
    else:
        print(f'  Roles: NINGUNO tiene {HERMANA}.')


def _orden(destino):
    return destino['hermana'].orden if destino['hermana'] is not None else 0


def ya_aplicado(destino):
    modulo, seccion = destino['modulo'], destino['seccion']
    if modulo is None or seccion is None or not modulo.status:
        return False
    if (modulo.nombre, modulo.orden) != (destino['nombre'], _orden(destino)):
        return False
    if set(modulo.modulogrupo_set.values_list('id', flat=True)) != {seccion.pk}:
        return False
    return all(rol.modulos.filter(pk=modulo.pk).exists() for rol in destino['roles'])


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def aplicar(destino, directorio=DIRECTORIO_RESPALDO):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado."""
    from django.db import transaction
    modulo, seccion = destino['modulo'], destino['seccion']
    if modulo is None or seccion is None:
        raise SystemExit('No se aplicó: falta la entrada /crm/endpoints_api/ o la sección de Flujos de chatbot.')
    if ya_aplicado(destino):
        return None
    respaldo = {
        'fecha': datetime.now().isoformat(timespec='seconds'), 'aplicado': False, 'modulo_id': modulo.id,
        'modulo': {'nombre': modulo.nombre, 'orden': modulo.orden, 'status': modulo.status},
        'secciones': sorted(modulo.modulogrupo_set.values_list('id', flat=True)),
        'roles': sorted(modulo.groupmodulo_set.values_list('id', flat=True)),
    }
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'menu_endpoints_api_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')
    _escribir(ruta, respaldo)
    with transaction.atomic():
        modulo.nombre, modulo.orden, modulo.status = destino['nombre'], _orden(destino), True
        modulo.save()
        for otra in modulo.modulogrupo_set.exclude(pk=seccion.pk):
            otra.modulos.remove(modulo)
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
        anterior = respaldo['modulo']
        modulo.nombre, modulo.orden, modulo.status = anterior['nombre'], anterior['orden'], anterior['status']
        modulo.save()
    return True


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    preparar_django()
    if '--revertir' in argv:
        ruta = argv[argv.index('--revertir') + 1]
        if revertir(ruta):
            print(f'REVERTIDO desde {ruta}.')
        return 0
    destino = plan()
    mostrar(destino)
    if '--aplicar' not in argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    ruta = aplicar(destino)
    if ruta is None:
        print('\nNada que hacer: la entrada ya está en Asistente IA y en los roles. No se escribió nada.')
        return 0
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/mover_menu_endpoints_api.py --revertir ' + ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main())
