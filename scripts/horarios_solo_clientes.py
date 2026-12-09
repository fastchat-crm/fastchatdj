"""Horarios de atención (/whatsapp/horarios/) solo para clientes. Pedido del dueño (2026-12-09): «este era por cliente,
no en el administrador». Por defecto solo muestra qué haría.

- Agrega el módulo al rol «Cliente» si le falta.
- Lo quita del rol «Administrador» (los superusuarios siguen entrando a todo).
- Marca el módulo con perfil «cliente», para que solo salga en el menú del perfil Cliente.
No toca secciones ni otros roles.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/horarios_solo_clientes.py                     muestra qué haría, no escribe
  python scripts/horarios_solo_clientes.py --aplicar           guarda un respaldo JSON y aplica
  python scripts/horarios_solo_clientes.py --revertir RESPALDO deja roles y perfil como estaban
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/horarios_solo_clientes'
URL = '/whatsapp/horarios/'
ROL_CLIENTE = 'Cliente'
ROL_ADMINISTRADOR = 'Administrador'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    from seguridad.models import GroupModulo, Modulo
    modulo = Modulo.objects.filter(url=URL, status=True).first()
    if modulo is None:
        raise SystemExit(f'No hay un módulo activo con la URL {URL}: no se cambió nada.')
    cliente = GroupModulo.objects.filter(group__name=ROL_CLIENTE).first()
    admin = GroupModulo.objects.filter(group__name=ROL_ADMINISTRADOR).first()
    if cliente is None:
        raise SystemExit(f'No existe el rol {ROL_CLIENTE} con módulos: no se cambió nada.')
    agregar = not cliente.modulos.filter(pk=modulo.pk).exists()
    quitar = bool(admin) and admin.modulos.filter(pk=modulo.pk).exists()
    pierden = []
    if quitar:
        from django.db.models import Q
        otros = GroupModulo.objects.filter(modulos=modulo).exclude(pk=admin.pk).values_list('group_id', flat=True)
        pierden = list(admin.group.user_set.filter(is_active=True, is_superuser=False)
                       .exclude(Q(groups__in=list(otros))).values_list('pk', 'username').distinct())
    return modulo, cliente, admin, agregar, quitar, pierden


def aplicar(modulo, cliente, admin, agregar, quitar, directorio=DIRECTORIO_RESPALDO):
    from django.db import transaction
    from seguridad.models import Modulo
    respaldo = {'modulo': modulo.pk, 'perfil_antes': modulo.perfil, 'agregado_a': None, 'quitado_de': None}
    with transaction.atomic():
        if agregar:
            cliente.modulos.add(modulo)
            respaldo['agregado_a'] = cliente.pk
        if quitar:
            admin.modulos.remove(modulo)
            respaldo['quitado_de'] = admin.pk
        Modulo.objects.filter(pk=modulo.pk).update(perfil='cliente')
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'horarios_solo_clientes_{datetime.now():%Y%m%d_%H%M%S}.json')
    with open(ruta, 'w') as archivo:
        json.dump(respaldo, archivo)
    os.chmod(ruta, 0o600)
    return ruta


def revertir(ruta):
    from django.db import transaction
    from seguridad.models import GroupModulo, Modulo
    with open(ruta) as archivo:
        datos = json.load(archivo)
    pk = datos.get('modulo')
    if not isinstance(pk, int):
        raise SystemExit('El respaldo no tiene el formato esperado: no se cambió nada.')
    with transaction.atomic():
        if datos.get('agregado_a'):
            GroupModulo.objects.get(pk=datos['agregado_a']).modulos.remove(pk)
        if datos.get('quitado_de'):
            GroupModulo.objects.get(pk=datos['quitado_de']).modulos.add(pk)
        Modulo.objects.filter(pk=pk).update(perfil=datos.get('perfil_antes') or 'ambos')


def main(argv):
    preparar_django()
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            raise SystemExit('Falta la ruta del respaldo después de --revertir.')
        revertir(argv[posicion])
        print('Listo: roles y perfil como estaban.')
        return
    modulo, cliente, admin, agregar, quitar, pierden = plan()
    print(f'Módulo [{modulo.pk}] {modulo.url} «{modulo.nombre}» · perfil hoy: {modulo.perfil}')
    print(f'Agregar al rol {ROL_CLIENTE}: {"sí" if agregar else "no (ya lo tiene)"}.')
    print(f'Quitar del rol {ROL_ADMINISTRADOR}: {"sí" if quitar else "no (no lo tiene)"}.')
    print(f'Perfil del módulo: {modulo.perfil} → cliente.')
    if pierden:
        print(f'Cuentas activas que dejarían de abrir Horarios (Administrador sin superusuario ni otro rol con él): {len(pierden)}.')
        for pk, usuario in pierden:
            print(f'  id {pk} · {usuario}')
    if '--aplicar' not in argv:
        print('Vista previa: no se cambió nada. Para aplicarlo, agrega --aplicar.')
        return
    if not agregar and not quitar and modulo.perfil == 'cliente':
        print('No había nada que cambiar.')
        return
    print(f'Listo. Respaldo: {aplicar(modulo, cliente, admin, agregar, quitar)}')


if __name__ == '__main__':
    main(sys.argv[1:])
