"""Ajustes del menú más claros. Pedido del dueño (2026-12-09): «tiene 3 módulos que ni entiendo».

- «Perfil de empresa» (/crm/perfil_empresa/) pasa a llamarse «Mi marca».
- «Configuración de agenda» (/agenda/configuracion/) sale del menú: se abre con el botón de Citas.
- «Objetos personalizados» (/objetos/) sale del menú: queda oculto hasta conectarlo a la ficha del contacto y a la IA
  (decisión del dueño del 2026-11-28).
Los módulos siguen en los roles (el acceso no cambia). Por defecto solo muestra qué haría.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/menu_ajustes_claro.py                     muestra qué haría, no escribe
  python scripts/menu_ajustes_claro.py --aplicar           guarda un respaldo JSON y aplica
  python scripts/menu_ajustes_claro.py --revertir RESPALDO deja secciones y nombres como estaban
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu_ajustes_claro'
FUERA_DEL_MENU = ('/agenda/configuracion/', '/objetos/')
NOMBRES = {'/crm/perfil_empresa/': 'Mi marca'}


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    from seguridad.models import Modulo, ModuloGrupo
    modulos = {m.url: m for m in Modulo.objects.filter(url__in=(*FUERA_DEL_MENU, *NOMBRES), status=True)}
    quitar = []
    for seccion in ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id'):
        for url in set(seccion.modulos.values_list('url', flat=True)) & set(FUERA_DEL_MENU):
            if url in modulos:
                quitar.append((seccion, modulos[url]))
    renombrar = [(modulos[url], nombre) for url, nombre in NOMBRES.items()
                 if url in modulos and modulos[url].nombre != nombre]
    return quitar, renombrar


def aplicar(quitar, renombrar, directorio=DIRECTORIO_RESPALDO):
    from django.db import transaction
    from seguridad.models import Modulo
    respaldo = {'quitados': [[s.pk, m.pk] for s, m in quitar], 'nombres': {m.pk: m.nombre for m, _ in renombrar}}
    with transaction.atomic():
        for seccion, modulo in quitar:
            seccion.modulos.remove(modulo)
        for modulo, nombre in renombrar:
            Modulo.objects.filter(pk=modulo.pk).update(nombre=nombre)
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'menu_ajustes_claro_{datetime.now():%Y%m%d_%H%M%S}.json')
    with open(ruta, 'w') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False)
    os.chmod(ruta, 0o600)
    return ruta


def revertir(ruta):
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
    with open(ruta) as archivo:
        datos = json.load(archivo)
    with transaction.atomic():
        for seccion_id, modulo_id in datos.get('quitados') or []:
            seccion = ModuloGrupo.objects.filter(pk=seccion_id).first()
            if seccion:
                seccion.modulos.add(modulo_id)
        for modulo_id, nombre in (datos.get('nombres') or {}).items():
            Modulo.objects.filter(pk=int(modulo_id)).update(nombre=nombre)


def main(argv):
    preparar_django()
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            raise SystemExit('Falta la ruta del respaldo después de --revertir.')
        revertir(argv[posicion])
        print('Listo: secciones y nombres como estaban.')
        return
    quitar, renombrar = plan()
    print(f'Entradas que salen del menú (el módulo sigue en los roles): {len(quitar)}.')
    for seccion, modulo in quitar:
        print(f'  [{seccion.pk}] {seccion.nombre}: {modulo.url}  «{modulo.nombre}»')
    print(f'Nombres que cambian: {len(renombrar)}.')
    for modulo, nombre in renombrar:
        print(f'  {modulo.url}: «{modulo.nombre}» → «{nombre}»')
    if '--aplicar' not in argv:
        print('Vista previa: no se cambió nada. Para aplicarlo, agrega --aplicar.')
        return
    if not quitar and not renombrar:
        print('No había nada que cambiar.')
        return
    print(f'Listo. Respaldo: {aplicar(quitar, renombrar)}')


if __name__ == '__main__':
    main(sys.argv[1:])
