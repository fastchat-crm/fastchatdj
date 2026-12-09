"""Agrega "Planificación de contenido" (/publicaciones/planificador/) al menú lateral, en la sección Planificador (antes,
"Planificador" en Contenido). Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/agregar_menu_planificador.py                       plan, no escribe
  python scripts/agregar_menu_planificador.py --aplicar             respalda a JSON y aplica
  python scripts/agregar_menu_planificador.py --revertir RESPALDO   deja la entrada como estaba

Qué toca, y nada más:
- `Modulo` con url /publicaciones/planificador/ (`seguridad.etapas.ENTRADA_PLANIFICADOR`): lo crea, o reactiva y
  renombra el que ya exista: "Planificación de contenido", orden 0 (primera entrada de Planificador; 2026-12-05).
- Sección del menú (`ModuloGrupo` activa): la que le da `seguridad.etapas.seccion_de_url` (Planificador, desde el
  2026-12-05); si no existe (la crea `scripts/reagrupar_menu_por_tipo.py`), la misma donde está "Publicaciones"
  (/publicaciones/). Si la entrada ya estaba en otra sección, se mueve.
- Permisos (`GroupModulo`): los roles que ya tienen /publicaciones/. No da acceso nuevo: `secure_module` compara
  por prefijo y /publicaciones/ ya abre el Planificador; solo lo hace visible en el menú. Si ningún rol tiene
  /publicaciones/, no aplica.
No borra filas: revertir quita la entrada de la sección y de los roles y, si el script la creó, la desactiva
(status=False). Despliega el código (y la migración whatsapp 0075) ANTES de `--aplicar`: sin la vista, la entrada
daría 404. El respaldo va a DIRECTORIO_RESPALDO (se crea si no existe); se escribe antes de tocar nada y solo se
marca aplicado si la transacción terminó. Si la entrada ya está como debe, `--aplicar` avisa y no escribe nada (ni un
respaldo nuevo). Ver .ai/docs/planificador_contenido.md § Menú.
"""
import json
import os
import sys
from datetime import datetime

URL_HERMANA = '/publicaciones/'
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def entrada():
    from seguridad.etapas import ENTRADA_PLANIFICADOR
    return ENTRADA_PLANIFICADOR


def plan():
    """Estado actual y destino, sin escribir: dict con modulo, seccion y roles."""
    from seguridad.etapas import seccion_de_url
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    url, _nombre, _orden = entrada()
    modulo = Modulo.objects.filter(url=url).order_by('-status', 'id').first()
    secciones = ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id')
    seccion = (secciones.filter(nombre=seccion_de_url(url)).first()
               or secciones.filter(modulos__url=URL_HERMANA, modulos__status=True).first())
    roles = list(GroupModulo.objects.filter(modulos__url=URL_HERMANA, modulos__status=True).select_related('group')
                 .distinct().order_by('id'))
    return {'modulo': modulo, 'seccion': seccion, 'roles': roles}


def mostrar(destino):
    url, nombre, _orden = entrada()
    modulo = destino['modulo']
    if modulo is None:
        print(f'Entrada: no existe; se crea "{nombre}" ({url}).')
    else:
        estado = 'activa' if modulo.status else 'inactiva: se reactiva'
        print(f'Entrada: existe (id {modulo.id}, "{modulo.nombre}", {estado}); queda como "{nombre}".')
        otras = [s.nombre for s in modulo.modulogrupo_set.all() if s != destino['seccion']]
        if otras and destino['seccion']:
            print('Se quita de: ' + ', '.join(otras) + '.')
    seccion = destino['seccion']
    print(f'Sección del menú: {seccion.nombre} (id {seccion.id}).' if seccion else
          'Sección del menú: NINGUNA (no hay una activa llamada Planificador ni con Publicaciones).')
    if destino['roles']:
        print('Roles: ' + ', '.join(f'{rol.group.name} (id {rol.group_id})' for rol in destino['roles']) + '.')
    else:
        print('Roles: NINGUNO tiene /publicaciones/: no se aplica.')


def ya_aplicado(destino):
    """True si la entrada ya está activa, con su nombre y orden, solo en la sección destino y en todos los roles."""
    _url, nombre, orden = entrada()
    modulo = destino['modulo']
    if modulo is None or destino['seccion'] is None or not modulo.status or (modulo.nombre, modulo.orden) != (nombre, orden):
        return False
    if set(modulo.modulogrupo_set.values_list('id', flat=True)) != {destino['seccion'].pk}:
        return False
    return all(rol.modulos.filter(pk=modulo.pk).exists() for rol in destino['roles'])


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def ruta_respaldo(directorio=DIRECTORIO_RESPALDO):
    """Ruta nueva para el respaldo dentro de `directorio`, que se crea si no existe."""
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'menu_planificador_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def aplicar(destino, directorio=DIRECTORIO_RESPALDO):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado (no
    escribe nada, tampoco un respaldo nuevo)."""
    from django.db import transaction
    from seguridad.models import Modulo
    if destino['seccion'] is None or not destino['roles']:
        raise SystemExit('No se aplicó: falta la sección del menú o un rol con /publicaciones/.')
    if ya_aplicado(destino):
        return None
    url, nombre, orden = entrada()
    modulo = destino['modulo']
    respaldo = {
        'fecha': datetime.now().isoformat(timespec='seconds'),
        'modulo': None if modulo is None else {'id': modulo.id, 'nombre': modulo.nombre, 'orden': modulo.orden,
                                               'status': modulo.status},
        'secciones': [] if modulo is None else sorted(modulo.modulogrupo_set.values_list('id', flat=True)),
        'roles': [] if modulo is None else sorted(modulo.groupmodulo_set.values_list('id', flat=True)),
        'aplicado': False,
    }
    ruta = ruta_respaldo(directorio)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        if modulo is None:
            modulo = Modulo(url=url, nombre=nombre, orden=orden)
        modulo.nombre, modulo.orden, modulo.status = nombre, orden, True
        modulo.save()
        respaldo['modulo_id'] = modulo.id
        for otra in modulo.modulogrupo_set.exclude(pk=destino['seccion'].pk):
            otra.modulos.remove(modulo)
        destino['seccion'].modulos.add(modulo)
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
    if ruta is None:
        print('\nNada que hacer: la entrada ya está en el menú y en los roles. No se escribió nada.')
        return
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/agregar_menu_planificador.py --revertir ' + ruta)


if __name__ == '__main__':
    main()
