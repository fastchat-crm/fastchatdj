"""Saca entradas del menú sin quitar el acceso: quita los módulos de las URL pedidas de todas las secciones activas
(`ModuloGrupo`). Los módulos siguen en los roles, así que la pantalla se sigue abriendo desde sus enlaces y botones.
Sirve para lo que antes escondía `seguridad/etapas.py` en código (pedido del dueño, 2026-12-09: menú solo desde tablas).
Por defecto solo muestra qué haría.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/quitar_del_menu.py /crm/centro-ia/ [/otra/url/ ...]             muestra qué haría, no escribe
  python scripts/quitar_del_menu.py /crm/centro-ia/ --aplicar                       guarda un respaldo JSON y aplica
  python scripts/quitar_del_menu.py --revertir RESPALDO                             vuelve a poner las entradas
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/quitar_del_menu'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan(urls):
    from seguridad.models import Modulo, ModuloGrupo
    modulos = {m.url: m for m in Modulo.objects.filter(url__in=urls, status=True)}
    quitar = []
    for seccion in ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id'):
        for url in sorted(set(seccion.modulos.values_list('url', flat=True)) & set(modulos)):
            quitar.append((seccion, modulos[url]))
    sin_modulo = [url for url in urls if url not in modulos]
    return quitar, sin_modulo


def aplicar(quitar, directorio=DIRECTORIO_RESPALDO):
    from django.db import transaction
    with transaction.atomic():
        for seccion, modulo in quitar:
            seccion.modulos.remove(modulo)
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'quitar_del_menu_{datetime.now():%Y%m%d_%H%M%S}.json')
    with open(ruta, 'w') as archivo:
        json.dump({'quitados': [[s.pk, m.pk] for s, m in quitar]}, archivo)
    os.chmod(ruta, 0o600)
    return ruta


def revertir(ruta):
    from django.db import transaction
    from seguridad.models import ModuloGrupo
    with open(ruta) as archivo:
        pares = json.load(archivo).get('quitados')
    if not isinstance(pares, list):
        raise SystemExit('El respaldo no tiene el formato esperado: no se cambió nada.')
    with transaction.atomic():
        for seccion_id, modulo_id in pares:
            seccion = ModuloGrupo.objects.filter(pk=seccion_id).first()
            if seccion:
                seccion.modulos.add(modulo_id)
    return len(pares)


def main(argv):
    preparar_django()
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            raise SystemExit('Falta la ruta del respaldo después de --revertir.')
        print(f'Entradas devueltas al menú: {revertir(argv[posicion])}.')
        return
    urls = [a for a in argv if a.startswith('/')]
    if not urls:
        raise SystemExit('Indica al menos una URL, por ejemplo /crm/centro-ia/.')
    quitar, sin_modulo = plan(urls)
    print(f'Entradas que salen del menú (el módulo sigue en los roles): {len(quitar)}.')
    for seccion, modulo in quitar:
        print(f'  [{seccion.pk}] {seccion.nombre}: {modulo.url}  «{modulo.nombre}»')
    for url in sin_modulo:
        print(f'  Sin módulo activo con la URL {url}: no se toca.')
    if '--aplicar' not in argv:
        print('Vista previa: no se cambió nada. Para aplicarlo, agrega --aplicar.')
        return
    if not quitar:
        print('No había nada que cambiar.')
        return
    print(f'Listo. Respaldo: {aplicar(quitar)}')


if __name__ == '__main__':
    main(sys.argv[1:])
