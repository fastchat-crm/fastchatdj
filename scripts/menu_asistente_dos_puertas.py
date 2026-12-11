"""Lote 1 del Asistente IA, «Dos puertas» (`.ai/docs/propuesta_asistente_ia.md` §7 y §13; decisión del dueño 10-dic-2026):
la sección «Asistente IA» del menú queda con dos entradas, «Asistente» (/crm/entrenamiento/) y «Automatizaciones»
(/automatizacion/). Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv):
  python scripts/menu_asistente_dos_puertas.py                       plan, no escribe
  python scripts/menu_asistente_dos_puertas.py --aplicar             respalda a JSON y aplica
  python scripts/menu_asistente_dos_puertas.py --revertir RESPALDO   deja la sección como estaba

Qué toca, y nada más:
- Sección «Asistente IA» (`ModuloGrupo` activa): quita Constructor con IA, Crear agente (rápido), Conocimiento,
  Conexiones con otros sistemas (API) y Flujos de chatbot. Cada una se sigue abriendo: el Constructor desde la
  tarjeta del Inicio, el asistente guiado con «Crear asistente», Conocimiento redirige al Asistente, y Sistemas
  conectados y Menús del chat son pestañas de Asistente y de Automatizaciones. Las demás secciones no se tocan.
- `Modulo.nombre` de /crm/entrenamiento/: «Asistente».
- Roles (`GroupModulo`) y `Modulo.status`: no se tocan; quien abría una pantalla la sigue abriendo.
No borra filas. El respaldo se escribe antes de tocar nada y solo se marca aplicado si la transacción terminó. Si la
sección ya está como debe, `--aplicar` avisa y no escribe nada.
"""
import json
import os
import sys
from datetime import datetime

SECCION = 'Asistente IA'
SALEN = ('/crm/constructor/', '/crm/entrenamiento/wizard/', '/crm/rag/', '/crm/endpoints_api/',
         '/crm/departamentos_chatbots/')
URL_ASISTENTE = '/crm/entrenamiento/'
NOMBRE_ASISTENTE = 'Asistente'
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    """Estado actual y destino, sin escribir: sección, módulos que salen, módulo del Asistente y entradas por rol."""
    from seguridad.models import Modulo, ModuloGrupo
    seccion = ModuloGrupo.objects.filter(nombre=SECCION, status=True).order_by('prioridad', 'id').first()
    asistente = Modulo.objects.filter(url=URL_ASISTENTE, status=True).order_by('id').first()
    if seccion is None:
        return {'seccion': None, 'salen': [], 'asistente': asistente, 'antes': [], 'despues': []}
    antes = list(seccion.modulos.filter(status=True).order_by('orden', 'id'))
    salen = [modulo for modulo in antes if modulo.url in SALEN]
    despues = [modulo for modulo in antes if modulo not in salen]
    return {'seccion': seccion, 'salen': salen, 'asistente': asistente, 'antes': antes, 'despues': despues}


def _nombre(modulo, destino):
    if destino is not None and modulo.url == URL_ASISTENTE:
        return NOMBRE_ASISTENTE
    return modulo.nombre


def entradas_por_rol(modulos, destino=None):
    """{rol: [nombres]} con las entradas de `modulos` que cada rol activo tiene; `destino` aplica el nombre nuevo."""
    from seguridad.models import GroupModulo
    ids = [modulo.id for modulo in modulos]
    resultado = {}
    for rol in GroupModulo.objects.filter(status=True, modulos__id__in=ids).distinct().select_related('group') \
            .order_by('group__name', 'id'):
        del_rol = set(rol.modulos.filter(id__in=ids).values_list('id', flat=True))
        resultado[rol.group.name] = [_nombre(modulo, destino) for modulo in modulos if modulo.id in del_rol]
    return resultado


def mostrar(destino):
    seccion = destino['seccion']
    if seccion is None:
        print(f'Sección «{SECCION}»: NO existe activa; no se aplica.')
        return
    print(f'Sección: {seccion.nombre} (id {seccion.id}).')
    print('Salen de la sección: ' + (', '.join(f'"{m.nombre}" ({m.url}, id {m.id})' for m in destino['salen'])
                                     or 'ninguna (ya salieron)') + '.')
    asistente = destino['asistente']
    if asistente is None:
        print(f'Entrada {URL_ASISTENTE}: NO existe activa; no se renombra.')
    elif asistente.nombre == NOMBRE_ASISTENTE:
        print(f'Nombre de {URL_ASISTENTE}: ya es «{NOMBRE_ASISTENTE}».')
    else:
        print(f'Nombre de {URL_ASISTENTE}: «{asistente.nombre}» -> «{NOMBRE_ASISTENTE}».')
    print('Roles y Modulo.status: no se tocan.')
    antes = entradas_por_rol(destino['antes'])
    despues = entradas_por_rol(destino['despues'], destino)
    print('\nEntradas de la sección por rol (antes -> después):')
    for rol in sorted(set(antes) | set(despues)):
        print(f'  {rol}: {", ".join(antes.get(rol, [])) or "—"}')
        print(f'  {" " * len(rol)}  -> {", ".join(despues.get(rol, [])) or "—"}')


def ya_aplicado(destino):
    """True si ninguna de las cinco está en la sección y el Asistente ya se llama así."""
    asistente = destino['asistente']
    return (destino['seccion'] is not None and not destino['salen']
            and (asistente is None or asistente.nombre == NOMBRE_ASISTENTE))


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def ruta_respaldo(directorio=None):
    """Ruta nueva para el respaldo dentro de `directorio`, que se crea si no existe."""
    directorio = directorio or DIRECTORIO_RESPALDO
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'menu_asistente_dos_puertas_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def aplicar(destino, directorio=None):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado (no
    escribe nada, tampoco un respaldo nuevo)."""
    from django.db import transaction
    if destino['seccion'] is None:
        raise SystemExit(f'No se aplicó: falta la sección «{SECCION}» activa.')
    if ya_aplicado(destino):
        return None
    asistente = destino['asistente']
    respaldo = {
        'fecha': datetime.now().isoformat(timespec='seconds'),
        'seccion_id': destino['seccion'].id,
        'quitados': [modulo.id for modulo in destino['salen']],
        'asistente_id': asistente.id if asistente else None,
        'asistente_nombre': asistente.nombre if asistente else None,
        'aplicado': False,
    }
    ruta = ruta_respaldo(directorio)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        destino['seccion'].modulos.remove(*destino['salen'])
        if asistente is not None and asistente.nombre != NOMBRE_ASISTENTE:
            asistente.nombre = NOMBRE_ASISTENTE
            asistente.save()
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    return ruta


def revertir(ruta):
    """Deja la sección como estaba antes de `aplicar` según el respaldo: los mismos módulos y el mismo nombre."""
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if not respaldo.get('aplicado'):
        print('Ese respaldo no llegó a aplicarse: no hay nada que revertir.')
        return False
    with transaction.atomic():
        seccion = ModuloGrupo.objects.get(pk=respaldo['seccion_id'])
        seccion.modulos.add(*Modulo.objects.filter(pk__in=respaldo['quitados']))
        if respaldo.get('asistente_id'):
            asistente = Modulo.objects.get(pk=respaldo['asistente_id'])
            if asistente.nombre != respaldo['asistente_nombre']:
                asistente.nombre = respaldo['asistente_nombre']
                asistente.save()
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
        print(f'\nNada que hacer: «{SECCION}» ya tiene solo Asistente y Automatizaciones. No se escribió nada.')
        return 0
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/menu_asistente_dos_puertas.py --revertir ' + ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main())
