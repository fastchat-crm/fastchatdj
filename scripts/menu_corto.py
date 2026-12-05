"""Menú corto, Fase A (aprobado por el dueño, 2026-11-27): mueve de sección Reglas de comentarios, Analytics y
Supervisión (a Mensajes) y Objetos personalizados (a Ajustes), fija el orden de la estructura aprobada y renombra seis
entradas con las mismas palabras de todo el producto. Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/menu_corto.py                       plan (no escribe)
  python scripts/menu_corto.py --aplicar             respalda a JSON y aplica
  python scripts/menu_corto.py --revertir RESPALDO   vuelve al menú del respaldo

Al aplicar, en una sola transacción:
  1. Secciones y orden: lo mismo que `scripts/reagrupar_menu_por_tipo.py` con las reglas de `seguridad/etapas.py`
     (`seccion_de_url`) y el orden de `seed_modulos.SECCIONES`. Con el menú de producción solo se mueven las cinco
     entradas de arriba.
  2. Nombres: `etapas.RENOMBRES_BASE` pasa a `Modulo.nombre` (Agentes de IA, Conocimiento, Flujos de chatbot, Guía de
     uso, Clientes de la plataforma, Monitoreo WhatsApp y las pantallas de cuentas de cada red).
No toca `GroupModulo` (los permisos por rol), las URL ni los módulos que no se renombran. Ocultar entradas del menú
(`etapas.ENTRADAS_OCULTAS`) se decide en el código, no en la base: sin esa lista desplegada, las entradas se ven. Si el
menú ya está aplicado, avisa y no escribe. El respaldo queda en DIRECTORIO_RESPALDO, se escribe de una vez antes de
confirmar la transacción y queda marcado `aplicado`. Despliega el código y reinicia el servicio ANTES de `--aplicar`.
Ver .ai/docs/perfiles.md §8.
"""
import json
import os
import sys
from datetime import datetime

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'


def _base():
    if PROYECTO not in sys.path:
        sys.path.insert(0, PROYECTO)
    from scripts import reagrupar_menu_por_tipo
    return reagrupar_menu_por_tipo


def _url(texto):
    return (texto or '').strip().lower()


def calcular_plan(modulos, secciones, roles):
    """Plan puro a partir de la foto de la base (ver `reagrupar_menu_por_tipo.foto()`): el de secciones y orden más
    los nombres que cambian."""
    from seguridad import etapas
    base = _base().calcular_plan(modulos, secciones, roles)
    renombres = [{'id': pk, 'url': datos['url'], 'antes': datos['nombre'], 'despues': etapas.RENOMBRES_BASE[_url(datos['url'])]}
                 for pk, datos in sorted(modulos.items())
                 if datos['status'] and _url(datos['url']) in etapas.RENOMBRES_BASE
                 and datos['nombre'] != etapas.RENOMBRES_BASE[_url(datos['url'])]]
    return {'base': base, 'renombres': renombres, 'sin_regla': base['sin_regla'],
            'sin_cambios': base['sin_cambios'] and not renombres}


def describir(plan, modulos, secciones):
    from seguridad import etapas
    lineas = _base().describir(plan['base'], modulos, secciones)
    lineas.append('\nNOMBRES QUE CAMBIAN (Modulo.nombre)')
    lineas += [f"  {r['antes']} -> {r['despues']} ({r['url']})" for r in plan['renombres']] or ['  sin cambios']
    lineas.append('\nSE OCULTAN DEL MENÚ POR CÓDIGO (etapas.ENTRADAS_OCULTAS; conservan permiso, URL y miga de pan)')
    lineas += [f'  {url}' for url in etapas.ENTRADAS_OCULTAS]
    return lineas


def respaldo_de(secciones, plan):
    return {
        'creado': datetime.now().isoformat(timespec='seconds'),
        'base': _base().respaldo_de(secciones, plan['base']),
        'renombres': [{'id': r['id'], 'antes': r['antes'], 'despues': r['despues']} for r in plan['renombres']],
    }


def aplicar(plan):
    from django.db import transaction
    from seguridad.models import Modulo
    with transaction.atomic():
        resultado = _base().aplicar(plan['base'])
        for cambio in plan['renombres']:
            modulo = Modulo.objects.get(pk=cambio['id'])
            modulo.nombre = cambio['despues']
            modulo.save()
    return resultado


def revertir(respaldo):
    """Deja secciones y orden como en el respaldo y devuelve los nombres. Devuelve avisos."""
    from django.db import transaction
    from seguridad.models import Modulo
    with transaction.atomic():
        avisos = _base().revertir(respaldo['base'])
        for cambio in respaldo['renombres']:
            modulo = Modulo.objects.filter(pk=cambio['id']).first()
            if modulo is None:
                avisos.append(f"No se encontró el módulo {cambio['id']}: revisa a mano su nombre.")
            elif modulo.nombre != cambio['antes']:
                modulo.nombre = cambio['antes']
                modulo.save()
    return avisos


def _escribir(ruta, datos):
    temporal = f'{ruta}.tmp'
    with open(temporal, 'w', encoding='utf-8') as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=1)
    os.replace(temporal, ruta)


def main(argv):
    base = _base()
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            print('Falta la ruta del respaldo: --revertir /home/fastchat/respaldos/menu/menu_corto_respaldo_<fecha>.json')
            return 2
        ruta = argv[posicion]
        with open(ruta, encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        if not respaldo.get('aplicado') or 'base' not in respaldo:
            print(f'{ruta} no corresponde a una aplicación terminada de este script: no hay nada que revertir.')
            return 2
        for aviso in revertir(respaldo):
            print('AVISO: ' + aviso)
        print(f'REVERTIDO desde {ruta}.')
        return 0
    modulos, secciones, roles = base.foto()
    plan = calcular_plan(modulos, secciones, roles)
    print('\n'.join(describir(plan, modulos, secciones)))
    if '--aplicar' not in argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    if plan['sin_regla']:
        print('\nNo se aplicó: hay entradas sin regla.')
        return 2
    if plan['sin_cambios']:
        print('\nNada que aplicar: el menú corto (Fase A) ya está aplicado.')
        return 0
    if any(not n['previa'] for n in plan['base']['nuevas']):
        print('\nNo se aplicó: faltan las entradas de Reels, Videos o Historias. Corre antes scripts/reagrupar_menu_por_tipo.py.')
        return 2
    from django.db import transaction
    os.makedirs(DIRECTORIO_RESPALDO, exist_ok=True)
    ruta = os.path.join(DIRECTORIO_RESPALDO, f'menu_corto_respaldo_{datetime.now():%Y%m%d_%H%M%S}.json')
    with transaction.atomic():
        modulos, secciones, roles = base.foto()
        plan = calcular_plan(modulos, secciones, roles)
        if plan['sin_regla'] or plan['sin_cambios']:
            print('\nNo se aplicó: el menú cambió mientras tanto; vuelve a correr la vista previa.')
            return 2
        respaldo = {**respaldo_de(secciones, plan), 'aplicado': False}
        _escribir(ruta, respaldo)
        respaldo['base'].update(aplicar(plan))
        respaldo['aplicado'] = True
        _escribir(ruta, respaldo)
    print(f'\nAPLICADO. Respaldo: {ruta}\nRevertir: python scripts/menu_corto.py --revertir {ruta}')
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
