"""Cambia las llaves de permiso por red (regla B1 de `whatsapp/bandeja.py`) de las URLs por red de antes a las URLs
integradas, y borra los módulos de antes. Pedido del dueño del 2026-12-08: "Redirigir y borrar de BD". Por defecto solo
muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado, DESPUÉS de desplegar el código del lote
integrar_permisos_red: sin él no existe `bandeja.llaves_de_red` y el script se detiene):
  python scripts/integrar_permisos_red.py              plan, no escribe
  python scripts/integrar_permisos_red.py --aplicar    respalda a JSON y aplica
  python scripts/integrar_permisos_red.py --revertir RESPALDO
                                                       deja módulos, roles y secciones como estaban antes de --aplicar

Qué toca, y nada más, en una sola transacción:
- Por cada par de `bandeja.llaves_de_red()` (llave integrada <- URL por red de antes): crea el `Modulo` de la llave con
  un nombre claro («Conversaciones · Instagram · Abiertas») o reactiva el que exista, sin sección del menú; se lo da a
  cada rol (`GroupModulo`) que hoy tiene activo el módulo de antes, y borra (delete real) los `Modulo` de la URL de antes,
  activos o no, con sus filas en roles (`GroupModulo.modulos`) y secciones (`ModuloGrupo.modulos`).
- `/seguridad/credencial-meta/` (ya redirige a Conexiones): solo se borra.
- Contactos por red (`/whatsapp/contacto/`, `/<red>/contactos/`) no se tocan: su pantalla integrada es de solo lectura.
Ningún rol gana ni pierde una red: recibe la llave quien tenía la URL de antes, y quien ya tenía la llave la conserva.
Al final comprueba eso rol por rol y, si no cuadra, deshace la transacción. El respaldo (módulos, roles y secciones
afectados) va a DIRECTORIO_RESPALDO antes de tocar nada y se marca aplicado solo si la transacción terminó. Si ya está
aplicado, lo dice y no escribe nada. `--revertir RESPALDO` deja todo como estaba (recrea con su id los módulos borrados,
con sus roles y secciones, y borra las llaves creadas); es idempotente. Ver .ai/docs/perfiles.md § Llaves de red.
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'
SOLO_BORRAR = ('/seguridad/credencial-meta/',)


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def nombre_de(llave):
    """«Conversaciones · Instagram · Abiertas», «Comentarios · YouTube», «Respuestas automáticas · Facebook»."""
    from whatsapp.bandeja import nombre_de_llave
    return nombre_de_llave(llave)


def pares():
    try:
        from whatsapp.bandeja import llaves_de_red
    except ImportError:
        raise SystemExit('No se aplicó: falta el código del lote integrar_permisos_red (whatsapp.bandeja.llaves_de_red). '
                         'Despliégalo antes de correr este script.')
    return sorted(llaves_de_red().items())


def plan():
    """[{llave, anterior, nombre, modulo (o None), anteriores, roles, roles_con_llave}] y los módulos solo a borrar."""
    from seguridad.models import GroupModulo, Modulo
    filas = []
    for llave, anterior in pares():
        anteriores = list(Modulo.objects.filter(url__iexact=anterior).order_by('id'))
        modulo = Modulo.objects.filter(url__iexact=llave).order_by('-status', 'id').first()
        roles = list(GroupModulo.objects.filter(modulos__in=[m for m in anteriores if m.status])
                     .select_related('group').distinct().order_by('id'))
        con_llave = [] if modulo is None else list(GroupModulo.objects.filter(modulos=modulo).select_related('group')
                                                   .distinct().order_by('id'))
        filas.append({'llave': llave, 'anterior': anterior, 'nombre': nombre_de(llave), 'modulo': modulo,
                      'anteriores': anteriores, 'roles': roles, 'roles_con_llave': con_llave})
    solo_borrar = list(Modulo.objects.filter(url__in=SOLO_BORRAR).order_by('id'))
    return {'filas': filas, 'solo_borrar': solo_borrar}


def _roles(lista):
    return ', '.join(rol.group.name for rol in lista) or 'ningún rol'


def mostrar(destino):
    for fila in destino['filas']:
        modulo = fila['modulo']
        if modulo is None:
            estado = 'se crea'
        elif not modulo.status:
            estado = f'existe inactivo (id {modulo.id}): se reactiva'
        else:
            estado = f'existe (id {modulo.id})'
        recibe = [r for r in fila['roles'] if r not in fila['roles_con_llave']]
        print(f"{fila['anterior']} -> {fila['llave']} «{fila['nombre']}» ({estado})")
        print(f"    roles con la URL de antes: {_roles(fila['roles'])}; ya tienen la llave: {_roles(fila['roles_con_llave'])}; "
              f"la reciben: {_roles(recibe)}")
        if fila['anteriores']:
            print('    se borran: ' + ', '.join(f"id {m.id}{'' if m.status else ' (inactivo)'}" for m in fila['anteriores']))
    for modulo in destino['solo_borrar']:
        print(f'{modulo.url} (id {modulo.id}): solo se borra.')


def ya_aplicado(destino):
    """True si no queda ningún módulo de antes y todas las llaves existen activas."""
    return not destino['solo_borrar'] and all(
        not fila['anteriores'] and fila['modulo'] is not None and fila['modulo'].status for fila in destino['filas'])


def _foto(modulos):
    from seguridad.models import GroupModulo, ModuloGrupo
    return [{'id': m.id, 'url': m.url, 'nombre': m.nombre, 'orden': m.orden, 'status': m.status,
             'roles': [{'id': r.id, 'group_id': r.group_id, 'nombre': r.group.name}
                       for r in GroupModulo.objects.filter(modulos=m).select_related('group').order_by('id')],
             'secciones': [{'id': s.id, 'nombre': s.nombre, 'status': s.status}
                           for s in ModuloGrupo.objects.filter(modulos=m).order_by('id')]}
            for m in modulos]


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def acceso_por_rol(filas):
    """{rol_id: {llave}} que da hoy cada rol: la llave si tiene la llave o la URL de antes activas."""
    from seguridad.models import GroupModulo
    acceso = {}
    for rol in GroupModulo.objects.all():
        urls = set(u.lower() for u in rol.modulos.filter(status=True).values_list('url', flat=True))
        acceso[rol.id] = {f['llave'] for f in filas if f['llave'] in urls or f['anterior'] in urls}
    return acceso


def aplicar(destino, directorio=None):
    """Respalda y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado."""
    from django.db import transaction
    from django.db.models.deletion import ProtectedError
    from seguridad.models import Modulo
    if ya_aplicado(destino):
        return None
    filas = destino['filas']
    afectados = [m for f in filas for m in f['anteriores']] + [f['modulo'] for f in filas if f['modulo']] + destino['solo_borrar']
    respaldo = {'fecha': datetime.now().isoformat(timespec='seconds'), 'modulos': _foto(afectados),
                'pares': [{'llave': f['llave'], 'anterior': f['anterior']} for f in filas], 'aplicado': False}
    directorio = directorio or DIRECTORIO_RESPALDO
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'integrar_permisos_red_{datetime.now():%Y%m%d_%H%M%S_%f}.json')
    _escribir(ruta, respaldo)
    antes = acceso_por_rol(filas)
    try:
        with transaction.atomic():
            for fila in filas:
                modulo = fila['modulo']
                if modulo is None:
                    modulo = Modulo(url=fila['llave'], nombre=fila['nombre'], orden=0)
                if not modulo.status or modulo.pk is None:
                    modulo.status = True
                    modulo.save()
                for rol in fila['roles']:
                    rol.modulos.add(modulo)
            for modulo in [m for f in filas for m in f['anteriores']] + destino['solo_borrar']:
                modulo.delete()
            despues = acceso_por_rol(filas)
            if despues != antes:
                distintos = sorted(r for r in set(antes) | set(despues) if antes.get(r) != despues.get(r))
                raise ValueError(f'el acceso por red cambiaría en los roles {distintos}')
    except ProtectedError as error:
        raise SystemExit(f'No se aplicó: un registro protege el borrado de un módulo ({error.protected_objects}). '
                         f'Respaldo sin aplicar: {ruta}')
    except ValueError as error:
        raise SystemExit(f'No se aplicó: {error}. Respaldo sin aplicar: {ruta}')
    respaldo['aplicado'] = True
    respaldo['modulos_nuevos'] = _foto(Modulo.objects.filter(url__in=[f['llave'] for f in filas]).order_by('id'))
    _escribir(ruta, respaldo)
    return ruta


def _ajustar_relaciones(modelo, modulo, ids):
    """Deja `modulo` exactamente en las filas `ids` de `modelo` (GroupModulo o ModuloGrupo) que todavía existen."""
    from django.db.models import Q
    cambios = False
    for fila in modelo.objects.filter(Q(modulos=modulo) & ~Q(pk__in=ids)).distinct():
        fila.modulos.remove(modulo)
        cambios = True
    for fila in modelo.objects.filter(pk__in=ids).exclude(modulos=modulo):
        fila.modulos.add(modulo)
        cambios = True
    return cambios


def respaldos_posteriores(ruta):
    """Nombres de los respaldos de este script, aplicados, más nuevos que `ruta` en su misma carpeta."""
    carpeta, nombre = os.path.split(os.path.abspath(ruta))
    posteriores = []
    for otro in sorted(os.listdir(carpeta)):
        if otro.startswith('integrar_permisos_red_') and otro.endswith('.json') and otro > nombre:
            try:
                with open(os.path.join(carpeta, otro), encoding='utf-8') as archivo:
                    if json.load(archivo).get('aplicado'):
                        posteriores.append(otro)
            except (OSError, ValueError):
                continue
    return posteriores


def revertir(ruta):
    """Deja todo como estaba antes de `aplicar` según su respaldo: recrea con su mismo id los módulos borrados (URLs por
    red de antes y `/seguridad/credencial-meta/`) con sus roles y secciones, devuelve a las llaves que ya existían su
    estado y sus roles, y borra las llaves que creó `aplicar`. Idempotente: si ya está como en el respaldo, devuelve
    False y no escribe nada. Las secciones o roles borrados después no se recrean (se avisa)."""
    from django.db import transaction
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if 'pares' not in respaldo or not isinstance(respaldo.get('modulos'), list):
        raise SystemExit('No se revirtió: ese archivo no es un respaldo de scripts/integrar_permisos_red.py.')
    if not respaldo.get('aplicado'):
        print('Ese respaldo no llegó a aplicarse: no hay nada que revertir.')
        return False
    posteriores = respaldos_posteriores(ruta)
    if posteriores:
        print('Aviso: este no es el último respaldo aplicado de este script; después se aplicó '
              + ', '.join(posteriores) + '. Se revierte igual a como estaba antes de este.')
    antes = {datos['id']: datos for datos in respaldo['modulos']}
    creados = [datos for datos in respaldo.get('modulos_nuevos') or [] if datos['id'] not in antes]
    cambios = False
    with transaction.atomic():
        for datos in antes.values():
            modulo = Modulo.objects.filter(pk=datos['id']).first()
            valores = {'url': datos['url'], 'nombre': datos['nombre'], 'orden': datos['orden'], 'status': datos['status']}
            if modulo is None:
                modulo = Modulo(id=datos['id'], **valores)
                modulo.save()
                cambios = True
            elif any(getattr(modulo, campo) != valor for campo, valor in valores.items()):
                for campo, valor in valores.items():
                    setattr(modulo, campo, valor)
                modulo.save()
                cambios = True
            roles = [rol['id'] for rol in datos['roles']]
            secciones = [seccion['id'] for seccion in datos['secciones']]
            faltan = (set(roles) - set(GroupModulo.objects.filter(pk__in=roles).values_list('id', flat=True))
                      | set(secciones) - set(ModuloGrupo.objects.filter(pk__in=secciones).values_list('id', flat=True)))
            if faltan:
                print(f"Aviso: {datos['url']} (id {datos['id']}): ya no existen los roles o secciones {sorted(faltan)}.")
            cambios = _ajustar_relaciones(GroupModulo, modulo, roles) | cambios
            cambios = _ajustar_relaciones(ModuloGrupo, modulo, secciones) | cambios
        for datos in creados:
            borrados, _detalle = Modulo.objects.filter(pk=datos['id'], url__iexact=datos['url']).delete()
            cambios = cambios or bool(borrados)
    return cambios


def main():
    preparar_django()
    if '--revertir' in sys.argv:
        posicion = sys.argv.index('--revertir') + 1
        if posicion >= len(sys.argv):
            raise SystemExit('Falta la ruta del respaldo: --revertir RESPALDO')
        ruta = sys.argv[posicion]
        if revertir(ruta):
            print(f'REVERTIDO desde {ruta}: los módulos, roles y secciones quedaron como antes de --aplicar.')
        else:
            print(f'Nada que revertir: los módulos ya están como en {ruta}. No se escribió nada.')
        return
    destino = plan()
    mostrar(destino)
    if ya_aplicado(destino):
        print('\nNada que hacer: las llaves integradas ya están y no queda ningún módulo de antes. No se escribió nada.')
        return
    if '--aplicar' not in sys.argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return
    ruta = aplicar(destino)
    print(f'\nAPLICADO. Respaldo: {ruta}')
    for fila in plan()['filas']:
        if fila['roles_con_llave']:
            print(f"  {fila['llave']}: {_roles(fila['roles_con_llave'])}")


if __name__ == '__main__':
    main()
