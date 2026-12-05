"""Carga la base inicial de "Equipos de marca" (siete especialistas). Por defecto solo muestra la vista previa.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/sembrar_equipo_marca.py                       vista previa, no escribe
  python scripts/sembrar_equipo_marca.py --aplicar             respalda a JSON y crea la base
  python scripts/sembrar_equipo_marca.py --revertir RESPALDO   quita lo que creó ese respaldo

Qué hace, y nada más: crea un `EquipoMarca` publicado (versión 1) con los especialistas de `crm/equipos_marca_base.py`,
sin claves de IA (las elige el administrador en cada especialista). Queda como predeterminada solo si todavía no hay
otra. Si ya existe una base con ese nombre no toca nada: nunca pisa lo que el administrador editó. No va dentro de una
migración: la ejecuta el responsable después de aplicar la migración crm 0072. Revertir desactiva (status=False) la base
y sus especialistas, y se niega si alguna marca ya la usa. El respaldo va a DIRECTORIO_RESPALDO; se escribe antes de
tocar nada y solo se marca aplicado si la transacción terminó. Ver .ai/docs/equipos_marca.md § Base inicial.
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/equipos_marca'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    from crm import equipos_marca_base as base
    from crm.models import EquipoMarca
    existente = EquipoMarca.objects.filter(status=True, nombre=base.NOMBRE_BASE).first()
    hay_predeterminada = EquipoMarca.objects.filter(status=True, predeterminada=True).exists()
    return {'existente': existente, 'sera_predeterminada': not hay_predeterminada}


def mostrar(destino):
    from crm import equipos_marca_base as base
    if destino['existente'] is not None:
        print(f'La base "{base.NOMBRE_BASE}" ya existe (id {destino["existente"].pk}): no se toca nada.')
        return
    print(f'Se crea la base "{base.NOMBRE_BASE}" (publicada, versión 1) con {len(base.EXPERTOS)} especialistas:')
    for e in base.EXPERTOS:
        print(f'  - {e["nombre"]} · {e["cargo"]} ({e["tipo_modelo"]}, {e["estilo"]}, modelo {e["modelo"] or "automático"})')
    print('Predeterminada: ' + ('sí, no hay otra' if destino['sera_predeterminada'] else 'no, ya hay otra predeterminada'))
    print('Claves de IA: ninguna asignada (se eligen en cada especialista).')


def ruta_respaldo(directorio=DIRECTORIO_RESPALDO):
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'equipo_marca_base_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def aplicar(destino, directorio=DIRECTORIO_RESPALDO):
    """Crea la base. Devuelve la ruta del respaldo, o None si ya existía (no escribe nada)."""
    from django.db import transaction
    from crm import equipos_marca_base as base
    from crm.models import EquipoMarca, ExpertoMarca
    if destino['existente'] is not None:
        return None
    respaldo = {'fecha': datetime.now().isoformat(timespec='seconds'), 'nombre': base.NOMBRE_BASE, 'aplicado': False}
    ruta = ruta_respaldo(directorio)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        equipo = EquipoMarca.objects.create(
            nombre=base.NOMBRE_BASE, descripcion=base.DESCRIPCION_BASE, icono=base.ICONO_BASE,
            instrucciones=base.INSTRUCCIONES_BASE, estado='publicada', version=1,
            predeterminada=not EquipoMarca.objects.filter(status=True, predeterminada=True).exists())
        for orden, datos in enumerate(base.EXPERTOS, 1):
            ExpertoMarca.objects.create(equipo=equipo, orden=orden, **datos)
        respaldo.update(equipo_id=equipo.pk, predeterminada=equipo.predeterminada, aplicado=True)
    _escribir(ruta, respaldo)
    return ruta


def revertir(ruta):
    from django.db import transaction
    from crm.models import EquipoMarca, MarcaEquipo
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if not respaldo.get('aplicado'):
        print('Ese respaldo no llegó a aplicarse: no hay nada que revertir.')
        return False
    equipo = EquipoMarca.objects.filter(pk=respaldo['equipo_id'], status=True).first()
    if equipo is None:
        print('Esa base ya no está activa: no hay nada que revertir.')
        return False
    usando = MarcaEquipo.objects.filter(equipo=equipo, status=True).count()
    if usando:
        raise SystemExit(f'No se revirtió: {usando} marca(s) usan esa base. Cámbialas de base antes.')
    with transaction.atomic():
        equipo.status, equipo.predeterminada = False, False
        equipo.save()
        equipo.expertos.filter(status=True).update(status=False)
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
        print('\nNada que hacer. No se escribió nada.')
        return
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/sembrar_equipo_marca.py --revertir ' + ruta)


if __name__ == '__main__':
    main()
