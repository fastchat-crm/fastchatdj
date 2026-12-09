"""Agrega "Bodega de videos" (/seguridad/bodega-videos/) a la sección Plataforma del menú lateral, con el grupo
Administrador. En el perfil Administrador queda bajo el subtítulo "Conexiones de la plataforma"
(`seguridad/etapas.SUBGRUPOS_MENU`). Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/agregar_menu_bodega_videos.py                       plan, no escribe
  python scripts/agregar_menu_bodega_videos.py --aplicar             respalda a JSON y aplica
  python scripts/agregar_menu_bodega_videos.py --revertir RESPALDO   deja la entrada como estaba

Qué toca, y nada más:
- `Modulo` con url /seguridad/bodega-videos/: lo crea, o reactiva y renombra el que ya exista.
- Sección del menú: la sección activa llamada Plataforma; si estaba en otra, se mueve.
- Permisos (`GroupModulo`): el rol Administrador.
No borra filas: revertir quita la entrada de la sección y del rol y, si el script la creó, la desactiva
(status=False). La lista de rutas administrativas tiene caché de 60 s.
El respaldo va a /home/fastchat/respaldos/menu (se crea si no existe) y se escribe antes de tocar nada.
Aunque el rol vea la entrada, la pantalla solo la abre un superusuario en el perfil administrativo.
Ver .ai/docs/bodega_videos.md.
"""
import json
import os
import sys
from datetime import datetime

URL = '/seguridad/bodega-videos/'
NOMBRE = 'Bodega de videos'
ORDEN = 1
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    """Estado actual y destino, sin escribir: dict con modulo, seccion y rol."""
    from django.contrib.auth.models import Group
    from seguridad.models import Modulo, ModuloGrupo
    from seguridad.perfiles import GRUPO_ADMINISTRACION, SECCION_ADMINISTRATIVA
    modulo = Modulo.objects.filter(url=URL).order_by('-status', 'id').first()
    seccion = ModuloGrupo.objects.filter(status=True, nombre=SECCION_ADMINISTRATIVA).order_by('prioridad', 'id').first()
    return {'modulo': modulo, 'seccion': seccion, 'grupo': Group.objects.filter(name=GRUPO_ADMINISTRACION).first()}


def mostrar(destino):
    modulo = destino['modulo']
    if modulo is None:
        print(f'Entrada: no existe; se crea "{NOMBRE}" ({URL}).')
    else:
        estado = 'activa' if modulo.status else 'inactiva: se reactiva'
        print(f'Entrada: existe (id {modulo.id}, "{modulo.nombre}", {estado}); queda como "{NOMBRE}".')
        otras = [s.nombre for s in modulo.modulogrupo_set.all() if s != destino['seccion']]
        if otras and destino['seccion']:
            print('Se quita de: ' + ', '.join(otras) + '.')
    seccion = destino['seccion']
    print(f'Sección del menú: {seccion.nombre} (id {seccion.id}).' if seccion else
          'Sección del menú: NINGUNA (no hay una sección activa llamada Plataforma).')
    grupo = destino['grupo']
    print(f'Rol: {grupo.name} (id {grupo.id}).' if grupo else 'Rol: NINGUNO (no existe el grupo Administrador).')


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def ruta_respaldo(directorio=DIRECTORIO_RESPALDO):
    """Ruta nueva para el respaldo dentro de `directorio`, que se crea si no existe."""
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'menu_bodega_videos_respaldo_{datetime.now():%Y%m%d_%H%M%S}.json')


def aplicar(destino, directorio=DIRECTORIO_RESPALDO):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo."""
    from django.db import transaction
    from seguridad.models import GroupModulo, Modulo
    if destino['seccion'] is None or destino['grupo'] is None:
        raise SystemExit('No se aplicó: falta la sección Plataforma o el grupo Administrador.')
    modulo = destino['modulo']
    respaldo = {
        'fecha': datetime.now().isoformat(timespec='seconds'),
        'modulo': None if modulo is None else {'id': modulo.id, 'nombre': modulo.nombre, 'orden': modulo.orden,
                                               'status': modulo.status},
        'secciones': [] if modulo is None else sorted(modulo.modulogrupo_set.values_list('id', flat=True)),
        'roles': [] if modulo is None else sorted(modulo.groupmodulo_set.values_list('id', flat=True)),
        'rol_creado': None,
        'aplicado': False,
    }
    ruta = ruta_respaldo(directorio)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        if modulo is None:
            modulo = Modulo(url=URL, nombre=NOMBRE, orden=ORDEN)
        modulo.nombre, modulo.status = NOMBRE, True
        modulo.save()
        respaldo['modulo_id'] = modulo.id
        for otra in modulo.modulogrupo_set.exclude(pk=destino['seccion'].pk):
            otra.modulos.remove(modulo)
        destino['seccion'].modulos.add(modulo)
        rol, creado = GroupModulo.objects.get_or_create(group=destino['grupo'])
        respaldo['rol_creado'] = rol.id if creado else None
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
        if respaldo['rol_creado']:
            GroupModulo.objects.filter(pk=respaldo['rol_creado']).update(status=False)
        anterior = respaldo['modulo']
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
    destino = plan()
    mostrar(destino)
    if '--aplicar' not in sys.argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return
    ruta = aplicar(destino)
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/agregar_menu_bodega_videos.py --revertir ' + ruta)


if __name__ == '__main__':
    main()
