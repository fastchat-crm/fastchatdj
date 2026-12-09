"""Guías de uso unificadas (pedido del dueño, 2026-11-28): deja en la base los nombres de las cinco guías y pasa la del
CRM e IA a la sección de las demás (Planificador, antes Conexiones). Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/unificar_menu_guias.py                       plan (no escribe)
  python scripts/unificar_menu_guias.py --aplicar             respalda a JSON y aplica
  python scripts/unificar_menu_guias.py --revertir RESPALDO   deja nombres, orden y sección como en el respaldo

Qué toca, y nada más:
- `Modulo.nombre` de las guías activas (`seguridad.etapas.RENOMBRES_GUIAS`): Guía de WhatsApp, Guía de Instagram, Guía
  de Facebook, Guía de TikTok y Guía del CRM e IA. Son los nombres de las pantallas de permisos y de los avisos; en el
  menú, el título y la miga de pan las cinco dicen "Guías de uso" por código (`etapas.NOMBRE_GUIAS_USO` y
  `whatsapp/view_centro.py`). Los módulos inactivos (`status` False) no se renombran, igual que en `menu_corto.py`.
- La guía del CRM e IA (/crm/centro/), si está activa y en el menú: pasa a la sección activa donde están las guías de
  red (la de /whatsapp/centro/ o la primera que tenga otra; si ninguna, la sección Planificador, antes Conexiones) con el orden de
  `seed_modulos`, y sale de las demás secciones. Así, al abrir su pestaña, el menú sigue en Planificador › Guías de uso.
El plan avisa de los roles que tienen la guía del CRM e IA y ninguna entrada visible en la sección de destino: después
del traslado verían esa sección vacía en el menú, porque la guía del CRM e IA no es una entrada (se abre como pestaña).
Solo cambia lo que ven en el menú; sus permisos siguen iguales.
No toca `GroupModulo` (los permisos por rol), las URL ni ningún otro módulo o sección. No borra filas. Que el menú
muestre una sola entrada "Guías de uso" sin subtítulo de red y que oculte "Secuencias" lo decide el código
(`etapas.GUIAS_DE_RED` y `etapas.ENTRADAS_OCULTAS`), no la base: sin este script el menú ya queda bien y solo faltan
los nombres de las pantallas de permisos y la sección de la guía del CRM e IA. Despliega el código y reinicia el
servicio ANTES de `--aplicar`. Si ya está aplicado, avisa y no escribe nada (ni un respaldo nuevo). El respaldo queda
en DIRECTORIO_RESPALDO: el plan se recalcula dentro de la transacción y el respaldo se escribe de una vez (archivo
temporal y `os.replace`) antes de confirmarla, marcado `aplicado`. Ver .ai/docs/perfiles.md §8.
"""
import json
import os
import sys
from datetime import datetime

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'
GUIA_CRM = '/crm/centro/'


def _url(texto):
    return (texto or '').strip().lower()


def foto():
    """(modulos, secciones) de la base: {id: {'url', 'nombre', 'status', 'orden'}} y [{'id', 'nombre', 'prioridad',
    'status', 'modulos': [ids]}] por prioridad."""
    from seguridad.models import Modulo, ModuloGrupo
    modulos = {m.id: {'url': m.url, 'nombre': m.nombre, 'status': m.status, 'orden': m.orden} for m in Modulo.objects.all()}
    secciones = [{'id': g.id, 'nombre': g.nombre, 'prioridad': g.prioridad, 'status': g.status,
                  'modulos': sorted(g.modulos.values_list('id', flat=True))}
                 for g in ModuloGrupo.objects.order_by('prioridad', 'id')]
    return modulos, secciones


def roles_de_la_base():
    """{nombre del rol: ids de sus módulos}, solo lectura: para avisar de los roles que verían una sección vacía."""
    from seguridad.models import GroupModulo
    roles = {}
    for permisos in GroupModulo.objects.select_related('group').order_by('group__name', 'id'):
        roles.setdefault(permisos.group.name, set()).update(permisos.modulos.values_list('id', flat=True))
    return roles


def orden_de_la_guia_crm():
    from seguridad.management.commands.seed_modulos import SECCIONES
    return next(orden for seccion in SECCIONES for url, _nombre, orden in seccion['modulos'] if url == GUIA_CRM)


def calcular_plan(modulos, secciones, orden_crm=None, roles=None):
    """Plan puro a partir de la foto de la base: nombres que cambian (solo módulos activos) y el traslado de la guía del
    CRM e IA. Con `roles` (`roles_de_la_base`), avisa de los que verían vacía la sección de destino."""
    from seguridad import etapas
    orden_crm = orden_de_la_guia_crm() if orden_crm is None else orden_crm
    renombres = [{'id': pk, 'url': datos['url'], 'antes': datos['nombre'], 'despues': etapas.RENOMBRES_GUIAS[_url(datos['url'])]}
                 for pk, datos in sorted(modulos.items())
                 if datos['status'] and _url(datos['url']) in etapas.RENOMBRES_GUIAS
                 and datos['nombre'] != etapas.RENOMBRES_GUIAS[_url(datos['url'])]]
    activas = [s for s in secciones if s['status']]
    de_red = {url: [pk for pk, datos in sorted(modulos.items()) if datos['status'] and _url(datos['url']) == url]
              for url in etapas.GUIAS_DE_RED}
    destino = next((s for url in etapas.GUIAS_DE_RED for s in activas if set(de_red[url]) & set(s['modulos'])), None)
    destino = destino or next((s for s in activas if s['nombre'] == etapas.PLANIFICADOR), None)
    traslados, avisos = [], []
    for pk, datos in sorted(modulos.items()):
        if _url(datos['url']) != GUIA_CRM or not datos['status']:
            continue
        actuales = [s['id'] for s in secciones if pk in s['modulos']]
        en_menu = [s['id'] for s in activas if pk in s['modulos']]
        if not en_menu:
            avisos.append(f"La guía del CRM e IA (id {pk}) no está en ninguna sección activa del menú: no se mueve.")
            continue
        if destino is None:
            avisos.append('No hay una sección activa con las guías de red ni llamada Planificador: la guía del CRM e IA no se mueve.')
            continue
        if actuales != [destino['id']] or datos['orden'] != orden_crm:
            traslados.append({'id': pk, 'secciones_antes': actuales, 'destino': destino['id'], 'destino_nombre': destino['nombre'],
                              'orden_antes': datos['orden'], 'orden_despues': orden_crm})
    movidas = {traslado['id'] for traslado in traslados if traslado['secciones_antes'] != [traslado['destino']]}
    if movidas and roles:
        visibles = {pk for pk in destino['modulos'] if pk in modulos and modulos[pk]['status']
                    and _url(modulos[pk]['url']) not in etapas.ENTRADAS_OCULTAS}
        vacios = [nombre for nombre, ids in sorted(roles.items()) if movidas & set(ids) and not visibles & set(ids)]
        if vacios:
            avisos.append(f"Con el traslado, estos roles verán la sección {destino['nombre']} vacía en el menú (tienen la guía "
                          f"del CRM e IA y ninguna entrada visible de esa sección): {', '.join(vacios)}. Sus permisos no "
                          'cambian y la guía sigue abriendo por su URL.')
    return {'renombres': renombres, 'traslados': traslados, 'avisos': avisos, 'sin_cambios': not (renombres or traslados)}


def describir(plan, secciones):
    nombres = {s['id']: s['nombre'] for s in secciones}
    lineas = ['NOMBRES QUE CAMBIAN (Modulo.nombre)']
    lineas += [f"  {r['antes']} -> {r['despues']} ({r['url']})" for r in plan['renombres']] or ['  sin cambios']
    lineas.append('\nGUÍA DEL CRM E IA (/crm/centro/)')
    for traslado in plan['traslados']:
        antes = ', '.join(nombres.get(pk, str(pk)) for pk in traslado['secciones_antes'])
        lineas.append(f"  id {traslado['id']}: sección {antes} -> {traslado['destino_nombre']}; "
                      f"orden {traslado['orden_antes']} -> {traslado['orden_despues']}")
    if not plan['traslados']:
        lineas.append('  sin cambios')
    lineas += [f'AVISO: {aviso}' for aviso in plan['avisos']]
    lineas.append('\nNo se tocan los permisos por rol (GroupModulo), las URL ni los demás módulos.')
    return lineas


def respaldo_de(plan):
    return {'creado': datetime.now().isoformat(timespec='seconds'),
            'renombres': [{'id': r['id'], 'antes': r['antes'], 'despues': r['despues']} for r in plan['renombres']],
            'traslados': [{'id': t['id'], 'secciones_antes': t['secciones_antes'], 'destino': t['destino'],
                           'orden_antes': t['orden_antes'], 'orden_despues': t['orden_despues']} for t in plan['traslados']]}


def aplicar(plan):
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
    with transaction.atomic():
        for cambio in plan['renombres']:
            modulo = Modulo.objects.get(pk=cambio['id'])
            modulo.nombre = cambio['despues']
            modulo.save()
        for traslado in plan['traslados']:
            modulo = Modulo.objects.get(pk=traslado['id'])
            for seccion in ModuloGrupo.objects.filter(modulos=modulo).exclude(pk=traslado['destino']):
                seccion.modulos.remove(modulo)
            ModuloGrupo.objects.get(pk=traslado['destino']).modulos.add(modulo)
            if modulo.orden != traslado['orden_despues']:
                modulo.orden = traslado['orden_despues']
                modulo.save()


def revertir(respaldo):
    """Devuelve los nombres, el orden y las secciones del respaldo. Devuelve avisos."""
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
    avisos = []
    with transaction.atomic():
        for cambio in respaldo['renombres']:
            modulo = Modulo.objects.filter(pk=cambio['id']).first()
            if modulo is None:
                avisos.append(f"No se encontró el módulo {cambio['id']}: revisa a mano su nombre.")
            elif modulo.nombre != cambio['antes']:
                modulo.nombre = cambio['antes']
                modulo.save()
        for traslado in respaldo['traslados']:
            modulo = Modulo.objects.filter(pk=traslado['id']).first()
            if modulo is None:
                avisos.append(f"No se encontró el módulo {traslado['id']}: revisa a mano su sección.")
                continue
            for seccion in ModuloGrupo.objects.filter(modulos=modulo).exclude(pk__in=traslado['secciones_antes']):
                seccion.modulos.remove(modulo)
            existentes = ModuloGrupo.objects.filter(pk__in=traslado['secciones_antes'])
            for seccion in existentes:
                seccion.modulos.add(modulo)
            if existentes.count() != len(traslado['secciones_antes']):
                avisos.append(f"Alguna sección del respaldo ya no existe: revisa a mano dónde queda el módulo {traslado['id']}.")
            if modulo.orden != traslado['orden_antes']:
                modulo.orden = traslado['orden_antes']
                modulo.save()
    return avisos


def _escribir(ruta, datos):
    temporal = f'{ruta}.tmp'
    with open(temporal, 'w', encoding='utf-8') as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=1)
    os.replace(temporal, ruta)


def main(argv):
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            print('Falta la ruta del respaldo: --revertir /home/fastchat/respaldos/menu/menu_guias_respaldo_<fecha>.json')
            return 2
        ruta = argv[posicion]
        with open(ruta, encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        if not respaldo.get('aplicado') or 'traslados' not in respaldo or 'renombres' not in respaldo:
            print(f'{ruta} no corresponde a una aplicación terminada de este script: no hay nada que revertir.')
            return 2
        for aviso in revertir(respaldo):
            print('AVISO: ' + aviso)
        print(f'REVERTIDO desde {ruta}.')
        return 0
    modulos, secciones = foto()
    plan = calcular_plan(modulos, secciones, roles=roles_de_la_base())
    print('\n'.join(describir(plan, secciones)))
    if '--aplicar' not in argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    if plan['sin_cambios']:
        print('\nNada que aplicar: las guías ya están unificadas en la base. No se escribió nada.')
        return 0
    from django.db import transaction
    os.makedirs(DIRECTORIO_RESPALDO, exist_ok=True)
    ruta = os.path.join(DIRECTORIO_RESPALDO, f'menu_guias_respaldo_{datetime.now():%Y%m%d_%H%M%S}.json')
    with transaction.atomic():
        modulos, secciones = foto()
        plan = calcular_plan(modulos, secciones)
        if plan['sin_cambios']:
            print('\nNo se aplicó: el menú cambió mientras tanto; vuelve a correr la vista previa.')
            return 2
        respaldo = {**respaldo_de(plan), 'aplicado': False}
        _escribir(ruta, respaldo)
        aplicar(plan)
        respaldo['aplicado'] = True
        _escribir(ruta, respaldo)
    print(f'\nAPLICADO. Respaldo: {ruta}\nRevertir: python scripts/unificar_menu_guias.py --revertir {ruta}')
    return 0


def _preparar_django():
    sys.path.insert(0, PROYECTO)
    os.chdir(PROYECTO)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


if __name__ == '__main__':
    _preparar_django()
    sys.exit(main(sys.argv[1:]))
