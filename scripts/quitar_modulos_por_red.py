"""Desactiva los módulos de cuentas y guías por red, que desde el 2026-12-09 cuelgan del conector único («Conexión y guía
únicas»): `/<red>/sesiones/` vive en `/whatsapp/sesiones/<red>/` y `/<red>/centro/` en `/whatsapp/centro/<red>/`, así que
el permiso lo dan `/whatsapp/sesiones/` («Conexión de redes sociales») y `/whatsapp/centro/` («Guía de redes») por
prefijo. Decisión del dueño: un solo permiso para todas las redes. Por defecto solo muestra qué haría.

Antes de desactivar, a cada rol que tenga alguno de esos módulos y no tenga el único que lo reemplaza se le agrega ese
único, para que nadie pierda acceso.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/quitar_modulos_por_red.py                     muestra qué haría, no escribe
  python scripts/quitar_modulos_por_red.py --aplicar           guarda un respaldo JSON y aplica
  python scripts/quitar_modulos_por_red.py --revertir RESPALDO reactiva los módulos y quita lo agregado a los roles
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/quitar_modulos_por_red'
UNICO_CUENTAS = '/whatsapp/sesiones/'
UNICO_GUIAS = '/whatsapp/centro/'
REEMPLAZO = {
    **{f'/{red}/sesiones/': UNICO_CUENTAS for red in ('instagram', 'facebook', 'tiktok', 'youtube', 'linkedin')},
    **{f'/{red}/centro/': UNICO_GUIAS for red in ('instagram', 'facebook', 'tiktok', 'crm')},
}


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    """(desactivar [modulo], agregar [(rol GroupModulo, modulo único)], faltan [url única sin módulo activo])."""
    from seguridad.models import GroupModulo, Modulo
    viejos = list(Modulo.objects.filter(url__in=list(REEMPLAZO), status=True).order_by('url'))
    unicos = {m.url: m for m in Modulo.objects.filter(url__in=set(REEMPLAZO.values()), status=True)}
    faltan = sorted({REEMPLAZO[m.url] for m in viejos} - set(unicos))
    agregar = []
    for rol in GroupModulo.objects.filter(status=True).select_related('group').order_by('pk'):
        del_rol = set(rol.modulos.values_list('url', flat=True))
        for url_unica in sorted({REEMPLAZO[m.url] for m in viejos if m.url in del_rol}):
            if url_unica not in del_rol and url_unica in unicos:
                agregar.append((rol, unicos[url_unica]))
    return viejos, agregar, faltan


def aplicar(viejos, agregar, directorio=DIRECTORIO_RESPALDO):
    from django.db import transaction
    from seguridad.models import Modulo
    with transaction.atomic():
        for rol, modulo in agregar:
            rol.modulos.add(modulo)
        Modulo.objects.filter(pk__in=[m.pk for m in viejos], status=True).update(
            status=False, fecha_modificacion=datetime.now())
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'quitar_modulos_por_red_{datetime.now():%Y%m%d_%H%M%S}.json')
    with open(ruta, 'w') as archivo:
        json.dump({'desactivados': [m.pk for m in viejos], 'agregados': [[r.pk, m.pk] for r, m in agregar]}, archivo)
    os.chmod(ruta, 0o600)
    return ruta


def revertir(ruta):
    from django.db import transaction
    from seguridad.models import GroupModulo, Modulo
    with open(ruta) as archivo:
        datos = json.load(archivo)
    desactivados, agregados = datos.get('desactivados'), datos.get('agregados')
    if not isinstance(desactivados, list) or not isinstance(agregados, list):
        raise SystemExit('El respaldo no tiene el formato esperado: no se cambió nada.')
    with transaction.atomic():
        Modulo.objects.filter(pk__in=desactivados).update(status=True)
        for rol_id, modulo_id in agregados:
            rol = GroupModulo.objects.filter(pk=rol_id).first()
            if rol:
                rol.modulos.remove(modulo_id)


def main(argv):
    preparar_django()
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            raise SystemExit('Falta la ruta del respaldo después de --revertir.')
        revertir(argv[posicion])
        print('Listo: módulos reactivados y roles como estaban.')
        return
    viejos, agregar, faltan = plan()
    print(f'Módulos por red que se desactivan: {len(viejos)}.')
    for m in viejos:
        print(f'  [{m.pk}] {m.url}  «{m.nombre}» → lo cubre {REEMPLAZO[m.url]}')
    print(f'Roles que reciben el módulo único que les faltaba: {len(agregar)}.')
    for rol, modulo in agregar:
        print(f'  [{rol.pk}] {rol.group.name}: + {modulo.url}  «{modulo.nombre}»')
    if faltan:
        raise SystemExit(f'No existe activo el módulo único {", ".join(faltan)}: no se cambió nada.')
    if '--aplicar' not in argv:
        print('Vista previa: no se cambió nada. Para aplicarlo, agrega --aplicar.')
        return
    if not viejos and not agregar:
        print('No había nada que cambiar.')
        return
    print(f'Listo. Respaldo: {aplicar(viejos, agregar)}')


if __name__ == '__main__':
    main(sys.argv[1:])
