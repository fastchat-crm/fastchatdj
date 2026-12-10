"""Mueve «Plantillas Meta» (/whatsapp/plantillas/) de la sección «Campañas» a la sección «Mensajes y publicaciones»,
justo después de «Respuestas automáticas» (/respuestas-automaticas/) si está en esa sección, o al final si no. Pedido
del dueño 2026-12-10: Campañas queda con Campañas masivas, Secuencias, Enlaces de captación, Resultados de pauta y
Pauta con IA. Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv):
  python scripts/mover_menu_plantillas_meta.py                       plan, no escribe
  python scripts/mover_menu_plantillas_meta.py --aplicar             respalda a JSON y aplica
  python scripts/mover_menu_plantillas_meta.py --revertir RESPALDO   deja la entrada como estaba

Qué toca, y nada más:
- Sección del menú (`ModuloGrupo` activa): agrega la entrada a «Mensajes y publicaciones» y la quita de las demás
  secciones activas (hoy «Campañas»). Las secciones inactivas no se tocan (no salen en el menú).
- `Modulo.orden` de la entrada, solo si hace falta para que quede después de «Respuestas automáticas» (el menú
  ordena por orden e id).
- Roles (`GroupModulo`): no se tocan; quien abría Plantillas Meta la sigue abriendo.
No borra filas. El respaldo se escribe antes de tocar nada y solo se marca aplicado si la transacción terminó. Si la
entrada ya está como debe, `--aplicar` avisa y no escribe nada.
"""
import json
import os
import sys
from datetime import datetime

URL = '/whatsapp/plantillas/'
SECCION_DESTINO = 'Mensajes y publicaciones'
URL_ANCLA = '/respuestas-automaticas/'
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def _orden_destino(modulo, ancla):
    """Orden con el que `modulo` queda después de `ancla` (el menú ordena por orden e id); el actual si ya basta."""
    if ancla is None or (modulo.orden, modulo.id) > (ancla.orden, ancla.id):
        return modulo.orden
    return ancla.orden if modulo.id > ancla.id else ancla.orden + 1


def plan():
    """Estado actual y destino, sin escribir: dict con modulo, destino, ancla, origen (secciones a quitar) y orden."""
    from seguridad.models import Modulo, ModuloGrupo
    modulo = Modulo.objects.filter(url=URL, status=True).order_by('id').first()
    destino = ModuloGrupo.objects.filter(nombre=SECCION_DESTINO, status=True).order_by('prioridad', 'id').first()
    if modulo is None or destino is None:
        return {'modulo': modulo, 'destino': destino, 'ancla': None, 'origen': [], 'orden': None}
    origen = list(ModuloGrupo.objects.filter(status=True, modulos=modulo).exclude(pk=destino.pk)
                  .order_by('prioridad', 'id'))
    hermanos = destino.modulos.filter(status=True).exclude(pk=modulo.pk)
    ancla = hermanos.filter(url=URL_ANCLA).order_by('orden', 'id').first()
    if ancla is None:
        ancla = hermanos.order_by('-orden', '-id').first()
    return {'modulo': modulo, 'destino': destino, 'ancla': ancla, 'origen': origen,
            'orden': _orden_destino(modulo, ancla)}


def mostrar(destino):
    modulo = destino['modulo']
    if modulo is None:
        print(f'Entrada ({URL}): NO existe activa; no se aplica.')
        return
    print(f'Entrada: "{modulo.nombre}" (id {modulo.id}, orden {modulo.orden}).')
    if destino['destino'] is None:
        print(f'Sección «{SECCION_DESTINO}»: NO existe activa; no se aplica.')
        return
    print(f'Sección destino: {destino["destino"].nombre} (id {destino["destino"].id}).')
    print('Se quita de: ' + (', '.join(f'{s.nombre} (id {s.id})' for s in destino['origen'])
                             or 'ninguna otra sección activa') + '.')
    ancla = destino['ancla']
    if ancla is None:
        print('Posición: la sección no tiene otras entradas activas.')
    else:
        donde = 'después de' if ancla.url == URL_ANCLA else 'al final, después de'
        print(f'Posición: {donde} "{ancla.nombre}" (id {ancla.id}, orden {ancla.orden}).')
    cambio = 'sin cambio' if destino['orden'] == modulo.orden else f'{modulo.orden} -> {destino["orden"]}'
    print(f'Orden: {cambio}.')
    print('Roles: no se tocan.')


def ya_aplicado(destino):
    """True si la entrada ya está en la sección destino, en ninguna otra activa y con el orden que le toca."""
    modulo, seccion = destino['modulo'], destino['destino']
    if modulo is None or seccion is None or destino['origen'] or modulo.orden != destino['orden']:
        return False
    return seccion.modulos.filter(pk=modulo.pk).exists()


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def ruta_respaldo(directorio=None):
    """Ruta nueva para el respaldo dentro de `directorio`, que se crea si no existe."""
    directorio = directorio or DIRECTORIO_RESPALDO
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'menu_plantillas_meta_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def aplicar(destino, directorio=None):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado (no
    escribe nada, tampoco un respaldo nuevo)."""
    from django.db import transaction
    if destino['modulo'] is None or destino['destino'] is None:
        raise SystemExit(f'No se aplicó: falta la entrada {URL} activa o la sección «{SECCION_DESTINO}» activa.')
    if ya_aplicado(destino):
        return None
    modulo = destino['modulo']
    respaldo = {
        'fecha': datetime.now().isoformat(timespec='seconds'),
        'modulo_id': modulo.id,
        'orden': modulo.orden,
        'secciones': sorted(modulo.modulogrupo_set.values_list('id', flat=True)),
        'aplicado': False,
    }
    ruta = ruta_respaldo(directorio)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        for seccion in destino['origen']:
            seccion.modulos.remove(modulo)
        destino['destino'].modulos.add(modulo)
        if modulo.orden != destino['orden']:
            modulo.orden = destino['orden']
            modulo.save()
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    return ruta


def revertir(ruta):
    """Deja la entrada como estaba antes de `aplicar` según el respaldo: mismas secciones y mismo orden."""
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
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
        if modulo.orden != respaldo['orden']:
            modulo.orden = respaldo['orden']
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
        print(f'\nNada que hacer: «Plantillas Meta» ya está en «{SECCION_DESTINO}». No se escribió nada.')
        return 0
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/mover_menu_plantillas_meta.py --revertir ' + ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main())
