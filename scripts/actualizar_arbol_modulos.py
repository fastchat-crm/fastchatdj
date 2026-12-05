"""Actualiza el árbol de módulos (pedido del dueño, 2026-11-28: "Actualizar el árbol de módulos"): deja la sección, el
nombre y el orden guardados de cada módulo como dicen las reglas del menú (`seguridad/etapas.py`). Por defecto solo
muestra el plan, fila por fila; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/actualizar_arbol_modulos.py                       vista previa (no escribe)
  python scripts/actualizar_arbol_modulos.py --aplicar             respalda a JSON y aplica
  python scripts/actualizar_arbol_modulos.py --revertir RESPALDO   deja secciones, nombres y orden como en el respaldo

Qué toca, y nada más (el plan es `seguridad.arbol_modulos.calcular_plan`, el mismo que muestra la pestaña Diferencias de
/seguridad/arbol-de-grupos-url/):
- La sección de cada módulo activo de una sección activa, si no es la que le da `etapas.seccion_de_url` (lo de
  Plataforma sigue ahí). Sale de las demás secciones activas; las inactivas no se tocan. No crea secciones.
- `Modulo.nombre` y `Modulo.orden` de los módulos activos cuyo nombre u orden fija el código (renombres del menú corto,
  cuentas, guías y las entradas que agregaron los scripts de menú).
- `ModuloGrupo.status` de las secciones activas (salvo Plataforma) que quedan sin módulos activos: se desactivan, no se
  borran. No salían en el menú.
No toca `GroupModulo` (los permisos por rol) ni las URL, y no borra filas. Lo que no se arregla solo (URL sin regla,
módulos sin sección, inactivos ligados, URL que ya no existen) sale como AVISO. Correrlo dos veces no cambia nada la
segunda vez (ni escribe otro respaldo). Despliega el código y reinicia el servicio ANTES de `--aplicar`. El respaldo
queda en DIRECTORIO_RESPALDO: el plan se recalcula dentro de la transacción y el respaldo se escribe de una vez (archivo
temporal y `os.replace`) antes de tocar nada; solo después de confirmar la transacción se marca `aplicado`, así un
respaldo de una aplicación que no llegó a la base no se puede revertir. Ver .ai/docs/perfiles.md §8.
"""
import json
import os
import sys
from datetime import datetime

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'
TIPO = 'arbol_modulos'


def respaldo_de(plan):
    return {'tipo': TIPO, 'creado': datetime.now().isoformat(timespec='seconds'),
            'traslados': [{'id': t['id'], 'secciones_antes': t['secciones_antes'], 'destino': t['destino']}
                          for t in plan['traslados']],
            'renombres': [{'id': r['id'], 'antes': r['antes'], 'despues': r['despues']} for r in plan['renombres']],
            'ordenes': [{'id': o['id'], 'antes': o['antes'], 'despues': o['despues']} for o in plan['ordenes']],
            'desactivadas': [s['id'] for s in plan['desactivar']]}


def aplicar(plan):
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
    with transaction.atomic():
        for traslado in plan['traslados']:
            modulo = Modulo.objects.get(pk=traslado['id'])
            for seccion in ModuloGrupo.objects.filter(modulos=modulo, status=True).exclude(pk=traslado['destino']):
                seccion.modulos.remove(modulo)
            ModuloGrupo.objects.get(pk=traslado['destino']).modulos.add(modulo)
        for cambio in plan['renombres']:
            Modulo.objects.filter(pk=cambio['id']).update(nombre=cambio['despues'])
        for cambio in plan['ordenes']:
            Modulo.objects.filter(pk=cambio['id']).update(orden=cambio['despues'])
        ModuloGrupo.objects.filter(pk__in=[s['id'] for s in plan['desactivar']]).update(status=False)


def revertir(respaldo):
    """Devuelve secciones, nombres, orden y secciones desactivadas del respaldo. Devuelve avisos."""
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
    avisos = []
    with transaction.atomic():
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
        for cambio in respaldo['renombres']:
            if not Modulo.objects.filter(pk=cambio['id']).update(nombre=cambio['antes']):
                avisos.append(f"No se encontró el módulo {cambio['id']}: revisa a mano su nombre.")
        for cambio in respaldo['ordenes']:
            if not Modulo.objects.filter(pk=cambio['id']).update(orden=cambio['antes']):
                avisos.append(f"No se encontró el módulo {cambio['id']}: revisa a mano su orden.")
        ModuloGrupo.objects.filter(pk__in=respaldo['desactivadas']).update(status=True)
    return avisos


def _escribir(ruta, datos):
    temporal = f'{ruta}.tmp'
    with open(temporal, 'w', encoding='utf-8') as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=1)
    os.replace(temporal, ruta)


def main(argv):
    from seguridad import arbol_modulos
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            print('Falta la ruta del respaldo: --revertir /home/fastchat/respaldos/menu/arbol_modulos_respaldo_<fecha>.json')
            return 2
        ruta = argv[posicion]
        with open(ruta, encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        if respaldo.get('tipo') != TIPO or not respaldo.get('aplicado'):
            print(f'{ruta} no corresponde a una aplicación terminada de este script: no hay nada que revertir.')
            return 2
        for aviso in revertir(respaldo):
            print('AVISO: ' + aviso)
        print(f'REVERTIDO desde {ruta}.')
        return 0
    plan = arbol_modulos.calcular_plan(*arbol_modulos.foto())
    print('ESTO ES LO QUE PASARÁ\n')
    print('\n'.join(arbol_modulos.describir(plan)))
    if '--aplicar' not in argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    if plan['sin_cambios']:
        print('\nNada que aplicar: el árbol ya coincide con las reglas del menú. No se escribió nada.')
        return 0
    from django.db import transaction
    os.makedirs(DIRECTORIO_RESPALDO, exist_ok=True)
    ruta = os.path.join(DIRECTORIO_RESPALDO, f'arbol_modulos_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')
    with transaction.atomic():
        plan = arbol_modulos.calcular_plan(*arbol_modulos.foto())
        if plan['sin_cambios']:
            print('\nNo se aplicó: el menú cambió mientras tanto; vuelve a correr la vista previa.')
            return 2
        respaldo = {**respaldo_de(plan), 'aplicado': False}
        _escribir(ruta, respaldo)
        aplicar(plan)
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    print(f'\nAPLICADO. Respaldo: {ruta}\nRevertir: python scripts/actualizar_arbol_modulos.py --revertir {ruta}')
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
