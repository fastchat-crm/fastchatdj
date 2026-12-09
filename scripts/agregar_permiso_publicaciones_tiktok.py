"""Da a los roles que ya ven las publicaciones de Instagram o Facebook el permiso para ver las de TikTok
(/publicaciones/tiktok/), la llave que concede TikTok en Publicaciones (regla B1 de `whatsapp/bandeja.py`; hasta el
2026-12-08 era /tiktok/publicaciones/, ver `scripts/integrar_permisos_red.py`). Por defecto solo muestra el plan; no
escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/agregar_permiso_publicaciones_tiktok.py                       plan, no escribe
  python scripts/agregar_permiso_publicaciones_tiktok.py --aplicar             respalda a JSON y aplica
  python scripts/agregar_permiso_publicaciones_tiktok.py --revertir RESPALDO   deja todo como estaba

Qué toca, y nada más:
- `Modulo` con url /publicaciones/tiktok/: lo crea («Publicaciones · TikTok») o reactiva el que exista. No lo pone en
  ninguna sección del menú: es solo permiso (la entrada del menú sigue siendo Publicaciones).
- Permisos (`GroupModulo`): los roles que ya tienen /publicaciones/instagram/ o /publicaciones/facebook/. Es la misma
  regla que para las demás redes: quien ve publicaciones de una red de su equipo ve también las de TikTok; las cuentas
  siguen siendo solo las suyas (dueño, supervisor o superusuario).
Despliega el código ANTES de `--aplicar` (el lote integrar_permisos_red). El respaldo va a
DIRECTORIO_RESPALDO; se escribe antes de tocar nada y solo se marca aplicado si la transacción terminó. Si ya está
aplicado, avisa y no escribe nada. Ver .ai/docs/tiktok_oauth.md.
"""
import json
import os
import sys
from datetime import datetime

URL = '/publicaciones/tiktok/'
NOMBRE = 'Publicaciones · TikTok'
URLS_HERMANAS = ('/publicaciones/instagram/', '/publicaciones/facebook/')
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    from seguridad.models import GroupModulo, Modulo
    modulo = Modulo.objects.filter(url=URL).order_by('-status', 'id').first()
    roles = list(GroupModulo.objects.filter(modulos__url__in=URLS_HERMANAS, modulos__status=True)
                 .select_related('group').distinct().order_by('id'))
    return {'modulo': modulo, 'roles': roles}


def mostrar(destino):
    modulo = destino['modulo']
    if modulo is None:
        print(f'Módulo: no existe; se crea "{NOMBRE}" ({URL}), sin sección del menú.')
    else:
        print(f'Módulo: existe (id {modulo.id}, "{modulo.nombre}", {"activo" if modulo.status else "inactivo: se reactiva"}).')
    if destino['roles']:
        print('Roles: ' + ', '.join(f'{rol.group.name} (id {rol.group_id})' for rol in destino['roles']) + '.')
    else:
        print('Roles: NINGUNO ve publicaciones de Instagram ni de Facebook: no se aplica.')


def ya_aplicado(destino):
    modulo = destino['modulo']
    return bool(modulo and modulo.status and all(rol.modulos.filter(pk=modulo.pk).exists() for rol in destino['roles']))


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def aplicar(destino, directorio=DIRECTORIO_RESPALDO):
    """Respalda y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado."""
    from django.db import transaction
    from seguridad.models import Modulo
    if not destino['roles']:
        raise SystemExit('No se aplicó: ningún rol ve publicaciones de Instagram ni de Facebook.')
    if ya_aplicado(destino):
        return None
    modulo = destino['modulo']
    respaldo = {'fecha': datetime.now().isoformat(timespec='seconds'),
                'modulo': None if modulo is None else {'id': modulo.id, 'nombre': modulo.nombre, 'status': modulo.status},
                'roles': [] if modulo is None else sorted(modulo.groupmodulo_set.values_list('id', flat=True)),
                'aplicado': False}
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'permiso_publicaciones_tiktok_{datetime.now():%Y%m%d_%H%M%S_%f}.json')
    _escribir(ruta, respaldo)
    with transaction.atomic():
        if modulo is None:
            modulo = Modulo(url=URL, nombre=NOMBRE)
        modulo.status = True
        modulo.save()
        respaldo['modulo_id'] = modulo.id
        for rol in destino['roles']:
            rol.modulos.add(modulo)
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    return ruta


def revertir(ruta):
    from django.db import transaction
    from seguridad.models import GroupModulo, Modulo
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if not respaldo.get('aplicado'):
        print('Ese respaldo no llegó a aplicarse: no hay nada que revertir.')
        return False
    with transaction.atomic():
        modulo = Modulo.objects.get(pk=respaldo['modulo_id'])
        for rol in GroupModulo.objects.filter(modulos=modulo).exclude(pk__in=respaldo['roles']):
            rol.modulos.remove(modulo)
        anterior = respaldo['modulo']
        modulo.status = False if anterior is None else anterior['status']
        modulo.save()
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
        print('\nNada que hacer: el permiso ya está en todos esos roles. No se escribió nada.')
        return
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/agregar_permiso_publicaciones_tiktok.py --revertir ' + ruta)


if __name__ == '__main__':
    main()
