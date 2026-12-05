"""Una sola pantalla de credenciales de Meta (pedido del dueño, 2026-12-02): saca la entrada "Credenciales Meta App"
(/seguridad/credencial-meta/) de las secciones del menú. Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/ocultar_menu_credencial_meta.py                       plan (no escribe)
  python scripts/ocultar_menu_credencial_meta.py --aplicar             respalda a JSON y aplica
  python scripts/ocultar_menu_credencial_meta.py --revertir RESPALDO   devuelve la entrada a sus secciones

Qué toca, y nada más: las secciones (`ModuloGrupo.modulos`) que tienen el módulo /seguridad/credencial-meta/. No cambia
`Modulo.status`, el nombre, el orden ni los permisos por rol (`GroupModulo`): la ruta sigue abriendo para quien hoy la
abre y redirige a Conexiones de la plataforma › Meta › Credenciales. Sin este script el menú ya la oculta por código
(`etapas.ENTRADAS_OCULTAS`); el script deja la base coherente con eso. Despliega el código y reinicia el servicio ANTES
de `--aplicar`. Si ya está aplicado, avisa y no escribe nada. El respaldo queda en DIRECTORIO_RESPALDO: el plan se
recalcula dentro de la transacción y el respaldo se escribe de una vez (archivo temporal y `os.replace`) antes de
confirmarla, marcado `aplicado`. Ver .ai/docs/conexiones_plataforma.md.
"""
import json
import os
import sys
from datetime import datetime

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'
URL = '/seguridad/credencial-meta/'


def foto():
    """[{'id', 'nombre', 'secciones': [{'id', 'nombre'}]}] de los módulos con la URL vieja."""
    from seguridad.models import Modulo, ModuloGrupo
    salida = []
    for modulo in Modulo.objects.filter(url__iexact=URL).order_by('id'):
        secciones = ModuloGrupo.objects.filter(modulos=modulo).order_by('prioridad', 'id')
        salida.append({'id': modulo.id, 'nombre': modulo.nombre,
                       'secciones': [{'id': s.id, 'nombre': s.nombre} for s in secciones]})
    return salida


def calcular_plan(modulos):
    quitar = [{'id': m['id'], 'nombre': m['nombre'], 'secciones': [s['id'] for s in m['secciones']],
               'nombres': [s['nombre'] for s in m['secciones']]} for m in modulos if m['secciones']]
    return {'quitar': quitar, 'sin_cambios': not quitar}


def describir(plan, modulos):
    lineas = [f'MÓDULOS CON {URL}: {len(modulos)}']
    lineas += [f"  id {q['id']} «{q['nombre']}»: sale de {', '.join(q['nombres'])}" for q in plan['quitar']] or \
        ['  ninguno está en una sección del menú: sin cambios']
    lineas.append('\nNo se tocan el estado, el nombre, el orden ni los permisos por rol (GroupModulo).')
    return lineas


def aplicar(plan):
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
    with transaction.atomic():
        for cambio in plan['quitar']:
            modulo = Modulo.objects.get(pk=cambio['id'])
            for seccion in ModuloGrupo.objects.filter(pk__in=cambio['secciones']):
                seccion.modulos.remove(modulo)


def revertir(respaldo):
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
    avisos = []
    with transaction.atomic():
        for cambio in respaldo['quitar']:
            modulo = Modulo.objects.filter(pk=cambio['id']).first()
            if modulo is None:
                avisos.append(f"No se encontró el módulo {cambio['id']}: revisa el menú a mano.")
                continue
            existentes = ModuloGrupo.objects.filter(pk__in=cambio['secciones'])
            for seccion in existentes:
                seccion.modulos.add(modulo)
            if existentes.count() != len(cambio['secciones']):
                avisos.append(f"Alguna sección del respaldo ya no existe: revisa a mano dónde queda el módulo {cambio['id']}.")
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
            print('Falta la ruta del respaldo: --revertir /home/fastchat/respaldos/menu/menu_credencial_meta_<fecha>.json')
            return 2
        ruta = argv[posicion]
        with open(ruta, encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        if not respaldo.get('aplicado') or 'quitar' not in respaldo:
            print(f'{ruta} no corresponde a una aplicación terminada de este script: no hay nada que revertir.')
            return 2
        for aviso in revertir(respaldo):
            print('AVISO: ' + aviso)
        print(f'REVERTIDO desde {ruta}.')
        return 0
    modulos = foto()
    plan = calcular_plan(modulos)
    print('\n'.join(describir(plan, modulos)))
    if '--aplicar' not in argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    if plan['sin_cambios']:
        print('\nNada que aplicar: la entrada ya no está en el menú. No se escribió nada.')
        return 0
    from django.db import transaction
    os.makedirs(DIRECTORIO_RESPALDO, exist_ok=True)
    ruta = os.path.join(DIRECTORIO_RESPALDO, f'menu_credencial_meta_{datetime.now():%Y%m%d_%H%M%S}.json')
    with transaction.atomic():
        plan = calcular_plan(foto())
        if plan['sin_cambios']:
            print('\nNo se aplicó: el menú cambió mientras tanto; vuelve a correr la vista previa.')
            return 2
        respaldo = {'creado': datetime.now().isoformat(timespec='seconds'), 'quitar': plan['quitar'], 'aplicado': False}
        _escribir(ruta, respaldo)
        aplicar(plan)
        respaldo['aplicado'] = True
        _escribir(ruta, respaldo)
    print(f'\nAPLICADO. Respaldo: {ruta}\nRevertir: python scripts/ocultar_menu_credencial_meta.py --revertir {ruta}')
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
