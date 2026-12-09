"""Da acceso al panel (`is_staff`) a las cuentas activas que no lo tienen. Pedido del dueño (2026-12-09): «todos deben
tener por defecto acceso al panel». Desde ese día las invitaciones de «Tu equipo» y la carga de usuarios por Excel
crean la cuenta con acceso; este script iguala las que ya existían. Por defecto solo muestra qué haría.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/dar_acceso_panel.py                     lista las cuentas que cambiarían, no escribe
  python scripts/dar_acceso_panel.py --aplicar           guarda un respaldo JSON con sus ids y les da el acceso
  python scripts/dar_acceso_panel.py --revertir RESPALDO les quita el acceso a las cuentas del respaldo

Solo toca `is_staff` de cuentas activas (`is_active` y `status`) que no son superusuario. No cambia roles, claves ni
correos: lo que cada cuenta puede abrir lo siguen decidiendo los módulos de sus roles (`secure_module`). Las cuentas
desactivadas no se tocan. El respaldo va a DIRECTORIO_RESPALDO.
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/acceso_panel'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def sin_acceso():
    from autenticacion.models import Usuario
    return Usuario.objects.filter(is_active=True, status=True, is_superuser=False, is_staff=False).order_by('pk')


def describir(usuario):
    roles = ', '.join(usuario.groups.values_list('name', flat=True)) or 'sin rol'
    return f'id {usuario.pk} · usuario {usuario.username} · correo {usuario.email} · roles: {roles}'


def aplicar(directorio=DIRECTORIO_RESPALDO):
    from django.db import transaction
    ids = list(sin_acceso().values_list('pk', flat=True))
    if not ids:
        return '', 0
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'dar_acceso_panel_{datetime.now():%Y%m%d_%H%M%S}.json')
    with open(ruta, 'w') as archivo:
        json.dump({'usuarios': ids, 'is_staff_antes': False}, archivo)
    os.chmod(ruta, 0o600)
    with transaction.atomic():
        cambiadas = sin_acceso().filter(pk__in=ids).update(is_staff=True)
    return ruta, cambiadas


def revertir(ruta):
    from autenticacion.models import Usuario
    with open(ruta) as archivo:
        datos = json.load(archivo)
    ids = datos.get('usuarios')
    if not isinstance(ids, list) or not all(isinstance(pk, int) for pk in ids) or datos.get('is_staff_antes') is not False:
        raise SystemExit('El respaldo no tiene el formato esperado: no se cambió nada.')
    return Usuario.objects.filter(pk__in=ids, is_superuser=False, is_staff=True).update(is_staff=False)


def main(argv):
    preparar_django()
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            raise SystemExit('Falta la ruta del respaldo después de --revertir.')
        print(f'Cuentas a las que se les quitó el acceso: {revertir(argv[posicion])}.')
        return
    cuentas = list(sin_acceso())
    print(f'Cuentas activas sin acceso al panel: {len(cuentas)}.')
    for usuario in cuentas:
        print('  ' + describir(usuario))
    if '--aplicar' not in argv:
        print('Vista previa: no se cambió nada. Para aplicarlo, agrega --aplicar.')
        return
    ruta, cambiadas = aplicar()
    if not cambiadas:
        print('No había nada que cambiar.')
        return
    print(f'Listo: {cambiadas} cuentas con acceso al panel. Respaldo: {ruta}')


if __name__ == '__main__':
    main(sys.argv[1:])
