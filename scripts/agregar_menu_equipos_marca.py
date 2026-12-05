"""Agrega las dos entradas de "Equipos de marca" al menú lateral. Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/agregar_menu_equipos_marca.py                       plan, no escribe
  python scripts/agregar_menu_equipos_marca.py --aplicar             respalda a JSON y aplica
  python scripts/agregar_menu_equipos_marca.py --revertir RESPALDO   deja las entradas como estaban

Qué toca, y nada más (`seguridad.etapas.ENTRADA_EQUIPO_MARCA` y `ENTRADA_EQUIPOS_ADMIN`):
- "Equipo de marca" (/crm/mi-equipo-de-marca/), la vista de cada marca: en la misma sección del menú que
  /crm/entrenamiento/ (Asistente IA) y para los roles que ya tienen /crm/entrenamiento/. A diferencia del Planificador, esta ruta
  NO la cubre ningún permiso existente: `secure_module` compara por prefijo y aquí se da el permiso nuevo, solo a
  quienes ya usan Agentes de IA. Dentro de la pantalla, solo el dueño o un supervisor puede guardar.
- "Equipos de marca" (/crm/equipos-marca/), la biblioteca del administrador: en la misma sección que
  /crm/centro-ia/ (Plataforma) y para los roles que ya tienen /crm/centro-ia/. La pantalla además exige ser
  administrador de la plataforma.
Cada entrada: crea el `Modulo`, o reactiva y renombra el que ya exista, con su orden; si ya estaba en otra sección,
la mueve. No borra filas: revertir quita las entradas de su sección y de los roles y, si el script las creó, las
desactiva (status=False). Despliega el código (y la migración crm 0072) ANTES de `--aplicar`: sin la vista, la entrada
daría 404. El respaldo va a DIRECTORIO_RESPALDO (se crea si no existe); se escribe antes de tocar nada y solo se
marca aplicado si la transacción terminó. Si todo ya está como debe, `--aplicar` avisa y no escribe nada (ni un
respaldo nuevo). Ver .ai/docs/equipos_marca.md § Menú.
"""
import json
import os
import sys
from datetime import datetime

# (clave, URL hermana: la entrada va en su sección y con sus roles, nombre de la sección si ninguna tiene la hermana)
ENTRADAS = (
    ('marca', '/crm/entrenamiento/', 'Asistente IA'),
    ('admin', '/crm/centro-ia/', 'Plataforma'),
)
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def entrada(clave):
    from seguridad.etapas import ENTRADA_EQUIPO_MARCA, ENTRADA_EQUIPOS_ADMIN
    return {'marca': ENTRADA_EQUIPO_MARCA, 'admin': ENTRADA_EQUIPOS_ADMIN}[clave]


def plan():
    """Estado actual y destino de cada entrada, sin escribir: lista de dict con clave, modulo, seccion y roles."""
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    destinos = []
    for clave, hermana, nombre_seccion in ENTRADAS:
        url = entrada(clave)[0]
        modulo = Modulo.objects.filter(url=url).order_by('-status', 'id').first()
        secciones = ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id')
        seccion = (secciones.filter(modulos__url=hermana, modulos__status=True).first()
                   or secciones.filter(nombre=nombre_seccion).first())
        roles = list(GroupModulo.objects.filter(modulos__url=hermana, modulos__status=True).select_related('group')
                     .distinct().order_by('id'))
        destinos.append({'clave': clave, 'hermana': hermana, 'modulo': modulo, 'seccion': seccion, 'roles': roles})
    return destinos


def mostrar(destinos):
    for destino in destinos:
        url, nombre, _orden = entrada(destino['clave'])
        modulo = destino['modulo']
        print(f'[{nombre}] {url}')
        if modulo is None:
            print(f'  Entrada: no existe; se crea "{nombre}".')
        else:
            estado = 'activa' if modulo.status else 'inactiva: se reactiva'
            print(f'  Entrada: existe (id {modulo.id}, "{modulo.nombre}", {estado}); queda como "{nombre}".')
            otras = [s.nombre for s in modulo.modulogrupo_set.all() if s != destino['seccion']]
            if otras and destino['seccion']:
                print('  Se quita de: ' + ', '.join(otras) + '.')
        seccion = destino['seccion']
        print(f'  Sección del menú: {seccion.nombre} (id {seccion.id}).' if seccion else
              '  Sección del menú: NINGUNA (no hay una activa con la entrada hermana ni con el nombre esperado).')
        if destino['roles']:
            print(f'  Roles (los que tienen {destino["hermana"]}): '
                  + ', '.join(f'{rol.group.name} (id {rol.group_id})' for rol in destino['roles']) + '.')
        else:
            print(f'  Roles: NINGUNO tiene {destino["hermana"]}: no se aplica.')


def ya_aplicado_uno(destino):
    """True si la entrada ya está activa, con su nombre y orden, solo en la sección destino y en todos los roles."""
    _url, nombre, orden = entrada(destino['clave'])
    modulo = destino['modulo']
    if modulo is None or destino['seccion'] is None or not modulo.status or (modulo.nombre, modulo.orden) != (nombre, orden):
        return False
    if set(modulo.modulogrupo_set.values_list('id', flat=True)) != {destino['seccion'].pk}:
        return False
    return all(rol.modulos.filter(pk=modulo.pk).exists() for rol in destino['roles'])


def ya_aplicado(destinos):
    return all(ya_aplicado_uno(d) for d in destinos)


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def ruta_respaldo(directorio=DIRECTORIO_RESPALDO):
    """Ruta nueva para el respaldo dentro de `directorio`, que se crea si no existe."""
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'menu_equipos_marca_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def aplicar(destinos, directorio=DIRECTORIO_RESPALDO):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado (no
    escribe nada, tampoco un respaldo nuevo)."""
    from django.db import transaction
    from seguridad.models import Modulo
    for destino in destinos:
        if destino['seccion'] is None or not destino['roles']:
            raise SystemExit(f'No se aplicó: a "{entrada(destino["clave"])[1]}" le falta la sección del menú o un rol '
                             f'con {destino["hermana"]}.')
    if ya_aplicado(destinos):
        return None
    respaldo = {'fecha': datetime.now().isoformat(timespec='seconds'), 'aplicado': False, 'entradas': []}
    for destino in destinos:
        modulo = destino['modulo']
        respaldo['entradas'].append({
            'url': entrada(destino['clave'])[0],
            'modulo': None if modulo is None else {'id': modulo.id, 'nombre': modulo.nombre, 'orden': modulo.orden,
                                                   'status': modulo.status},
            'secciones': [] if modulo is None else sorted(modulo.modulogrupo_set.values_list('id', flat=True)),
            'roles': [] if modulo is None else sorted(modulo.groupmodulo_set.values_list('id', flat=True)),
        })
    ruta = ruta_respaldo(directorio)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        for destino, copia in zip(destinos, respaldo['entradas']):
            url, nombre, orden = entrada(destino['clave'])
            modulo = destino['modulo']
            if modulo is None:
                modulo = Modulo(url=url, nombre=nombre, orden=orden)
            modulo.nombre, modulo.orden, modulo.status = nombre, orden, True
            modulo.save()
            copia['modulo_id'] = modulo.id
            for otra in modulo.modulogrupo_set.exclude(pk=destino['seccion'].pk):
                otra.modulos.remove(modulo)
            destino['seccion'].modulos.add(modulo)
            for rol in destino['roles']:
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
        for copia in respaldo['entradas']:
            modulo = Modulo.objects.get(pk=copia['modulo_id'])
            for seccion in ModuloGrupo.objects.filter(modulos=modulo).exclude(pk__in=copia['secciones']):
                seccion.modulos.remove(modulo)
            for seccion in ModuloGrupo.objects.filter(pk__in=copia['secciones']):
                seccion.modulos.add(modulo)
            for rol in GroupModulo.objects.filter(modulos=modulo).exclude(pk__in=copia['roles']):
                rol.modulos.remove(modulo)
            for rol in GroupModulo.objects.filter(pk__in=copia['roles']):
                rol.modulos.add(modulo)
            anterior = copia['modulo']
            if anterior is None:
                modulo.status = False
            else:
                modulo.nombre, modulo.orden, modulo.status = anterior['nombre'], anterior['orden'], anterior['status']
            modulo.save()
    return True


def main():
    preparar_django()
    if '--revertir' in sys.argv:
        ruta = sys.argv[sys.argv.index('--revertir') + 1]
        if revertir(ruta):
            print(f'REVERTIDO desde {ruta}.')
        return
    destinos = plan()
    mostrar(destinos)
    if '--aplicar' not in sys.argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return
    ruta = aplicar(destinos)
    if ruta is None:
        print('\nNada que hacer: las entradas ya están en el menú y en los roles. No se escribió nada.')
        return
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/agregar_menu_equipos_marca.py --revertir ' + ruta)


if __name__ == '__main__':
    main()
