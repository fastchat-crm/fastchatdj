"""Agrega al menú lateral "Resultados por red" y "Resultados de pauta" (lotes P1d/P1e). Por defecto solo muestra el
plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv):
  python scripts/agregar_menu_resultados.py                       plan, no escribe
  python scripts/agregar_menu_resultados.py --aplicar             respalda a JSON y aplica en una transacción
  python scripts/agregar_menu_resultados.py --revertir RESPALDO   deja las entradas como estaban

Qué toca, y nada más (las entradas salen de `seguridad.etapas.ENTRADAS_RESULTADOS`):
- Cliente: /publicaciones/resultados/ ("Resultados por red", en la sección Analíticas desde el 2026-12-05) y
  /whatsapp/campanas/resultados-pauta/ ("Resultados de pauta", en Campañas). La sección es la activa con el nombre que
  le da `seguridad.etapas.seccion_de_url`; si no existe (la crea `scripts/reagrupar_menu_por_tipo.py`), la sección
  donde está la URL hermana (/publicaciones/ o /whatsapp/campanas/). Permisos (`GroupModulo`): los roles que ya tienen la URL hermana, menos los de asesores (`ROLES_EXCLUIDOS`,
  por nombre), para que no vean una entrada que les da 403. No dan acceso nuevo: `secure_module` compara por prefijo y
  la hermana ya las abre; la vista deja fuera a los asesores igual.
- Administrador: /seguridad/resultados-redes/ y /seguridad/resultados-pauta/ en la sección Plataforma (subtítulo
  "Resultados de clientes"), con el rol Administrador.
Cada `Modulo` se crea, o se reactiva y renombra el que ya exista, y se mueve a su sección. No borra filas: revertir
quita las entradas de las secciones y de los roles nuevos y, si el script las creó, las desactiva (status=False).
Idempotente: si todo ya está como debe, `--aplicar` avisa y no escribe nada (ni un respaldo nuevo). El respaldo va a
DIRECTORIO_RESPALDO (se crea si no existe), se escribe antes de tocar nada y solo se marca aplicado si la transacción
terminó. Si falta una sección o ningún rol tiene una URL hermana, no aplica nada. Despliega el código ANTES de
`--aplicar`: sin las vistas, las entradas darían 404. Pruebas: scripts/test_agregar_menu_resultados.py.
"""
import json
import os
import re
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'
# Roles de asesores (por nombre): no reciben las entradas de cliente, porque la vista les responde 403
# (`permisos_sesion.es_solo_asesor`).
ROLES_EXCLUIDOS = re.compile(r'asesor|agente', re.IGNORECASE)


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def entradas():
    from seguridad.etapas import ENTRADAS_RESULTADOS
    return ENTRADAS_RESULTADOS


def plan(lista=None):
    """[{url, nombre, orden, modulo, seccion, roles}] sin escribir. `lista` (mismo formato que ENTRADAS_RESULTADOS) la
    usa `scripts/agregar_menu_pauta_ia.py`; sin ella, las entradas de resultados."""
    from django.contrib.auth.models import Group
    from seguridad.etapas import seccion_de_url
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    from seguridad.perfiles import GRUPO_ADMINISTRACION, SECCION_ADMINISTRATIVA
    secciones = ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id')
    grupo = Group.objects.filter(name=GRUPO_ADMINISTRACION).first()
    administrador = GroupModulo.objects.filter(group=grupo).first() if grupo else None
    destino = []
    for url, nombre, orden, hermana in (lista or entradas()):
        if hermana is None:
            seccion = secciones.filter(nombre=SECCION_ADMINISTRATIVA).first()
            roles = [administrador] if administrador else []
        else:
            seccion = (secciones.filter(nombre=seccion_de_url(url)).first()
                       or secciones.filter(modulos__url=hermana, modulos__status=True).first())
            roles = [rol for rol in GroupModulo.objects.filter(status=True, modulos__url=hermana, modulos__status=True)
                     .select_related('group').distinct().order_by('id') if not ROLES_EXCLUIDOS.search(rol.group.name)]
        destino.append({'url': url, 'nombre': nombre, 'orden': orden, 'hermana': hermana, 'seccion': seccion,
                        'roles': roles, 'modulo': Modulo.objects.filter(url=url).order_by('-status', 'id').first()})
    return destino


def mostrar(destino):
    for entrada in destino:
        modulo = entrada['modulo']
        if modulo is None:
            print(f"Entrada {entrada['url']}: no existe; se crea \"{entrada['nombre']}\" (orden {entrada['orden']}).")
        else:
            estado = 'activa' if modulo.status else 'inactiva: se reactiva'
            print(f"Entrada {entrada['url']}: existe (id {modulo.id}, \"{modulo.nombre}\", {estado}); queda como "
                  f"\"{entrada['nombre']}\" (orden {entrada['orden']}).")
        seccion = entrada['seccion']
        print(f'  Sección: {seccion.nombre} (id {seccion.id}).' if seccion else '  Sección: NINGUNA: no se aplica.')
        if entrada['roles']:
            print('  Roles: ' + ', '.join(f'{rol.group.name} (id {rol.group_id})' for rol in entrada['roles']) + '.')
        else:
            print('  Roles: NINGUNO: no se aplica.')


def _lista(entrada):
    modulo = entrada['modulo']
    if modulo is None or entrada['seccion'] is None or not modulo.status:
        return False
    if (modulo.nombre, modulo.orden) != (entrada['nombre'], entrada['orden']):
        return False
    if set(modulo.modulogrupo_set.values_list('id', flat=True)) != {entrada['seccion'].pk}:
        return False
    return all(rol.modulos.filter(pk=modulo.pk).exists() for rol in entrada['roles'])


def ya_aplicado(destino):
    return all(_lista(entrada) for entrada in destino)


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def ruta_respaldo(directorio=None, prefijo='menu_resultados'):
    directorio = directorio or DIRECTORIO_RESPALDO
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'{prefijo}_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def aplicar(destino, directorio=None, prefijo='menu_resultados'):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado."""
    from django.db import transaction
    from seguridad.models import Modulo
    faltan = [e['url'] for e in destino if e['seccion'] is None or not e['roles']]
    if faltan:
        raise SystemExit('No se aplicó: falta la sección o un rol para ' + ', '.join(faltan) + '.')
    if ya_aplicado(destino):
        return None
    respaldo = {'fecha': datetime.now().isoformat(timespec='seconds'), 'aplicado': False, 'entradas': []}
    for entrada in destino:
        modulo = entrada['modulo']
        respaldo['entradas'].append({
            'url': entrada['url'],
            'modulo': None if modulo is None else {'id': modulo.id, 'nombre': modulo.nombre, 'orden': modulo.orden,
                                                   'status': modulo.status},
            'secciones': [] if modulo is None else sorted(modulo.modulogrupo_set.values_list('id', flat=True)),
            'roles': [] if modulo is None else sorted(modulo.groupmodulo_set.values_list('id', flat=True)),
        })
    ruta = ruta_respaldo(directorio, prefijo)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        for entrada, guardado in zip(destino, respaldo['entradas']):
            modulo = entrada['modulo'] or Modulo(url=entrada['url'], nombre=entrada['nombre'], orden=entrada['orden'])
            modulo.nombre, modulo.orden, modulo.status = entrada['nombre'], entrada['orden'], True
            modulo.save()
            guardado['modulo_id'] = modulo.id
            for otra in modulo.modulogrupo_set.exclude(pk=entrada['seccion'].pk):
                otra.modulos.remove(modulo)
            entrada['seccion'].modulos.add(modulo)
            for rol in entrada['roles']:
                rol.modulos.add(modulo)
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    return ruta


def revertir(ruta):
    """Deja las entradas como estaban antes de `aplicar` según el respaldo."""
    from django.db import transaction
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if not respaldo.get('aplicado'):
        print('Ese respaldo no llegó a aplicarse: no hay nada que revertir.')
        return False
    with transaction.atomic():
        for guardado in respaldo['entradas']:
            modulo = Modulo.objects.get(pk=guardado['modulo_id'])
            for seccion in ModuloGrupo.objects.filter(modulos=modulo).exclude(pk__in=guardado['secciones']):
                seccion.modulos.remove(modulo)
            for seccion in ModuloGrupo.objects.filter(pk__in=guardado['secciones']):
                seccion.modulos.add(modulo)
            for rol in GroupModulo.objects.filter(modulos=modulo).exclude(pk__in=guardado['roles']):
                rol.modulos.remove(modulo)
            for rol in GroupModulo.objects.filter(pk__in=guardado['roles']):
                rol.modulos.add(modulo)
            anterior = guardado['modulo']
            if anterior is None:
                modulo.status = False
            else:
                modulo.nombre, modulo.orden, modulo.status = anterior['nombre'], anterior['orden'], anterior['status']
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
        print('\nNada que hacer: las cuatro entradas ya están en el menú y en los roles. No se escribió nada.')
        return 0
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/agregar_menu_resultados.py --revertir ' + ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main())
