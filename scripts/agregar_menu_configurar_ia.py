"""Agrega al menú lateral las entradas de IA · Configuración e IA · Reportes (antes Configurar IA:
`seguridad.etapas.ENTRADAS_CONFIGURAR_IA`), en la sección Plataforma y para el rol Administrador. Por defecto solo
muestra el plan; no escribe nada.

Desde el 2026-12-05 (decisión del dueño) la tupla suma Consumo por usuario y Alertas de consumo (pestañas de
/crm/centro-ia/uso/, con `?tab=`) y Fichas técnicas por red (/crm/equipos-marca/fichas/). Una entrada `?tab=` solo se
agrega si la pantalla ya tiene esa pestaña (`crm.view_centro_ia.SECCIONES`): Consumo por usuario espera al lote de
consumo; volver a correr el script después de desplegarlo la agrega. Una entrada fuera de /crm/centro-ia/ (las Fichas)
solo va a los roles que ya la abren por prefijo (/crm/equipos-marca/): nadie gana acceso.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/agregar_menu_configurar_ia.py                       plan, no escribe
  python scripts/agregar_menu_configurar_ia.py --aplicar             respalda a JSON y aplica
  python scripts/agregar_menu_configurar_ia.py --revertir RESPALDO   deja las entradas como estaban

Qué toca, y nada más:
- `Modulo` de cada URL: lo crea, o reactiva y renombra el que ya exista, con el nombre y el orden de la tupla.
- Sección del menú (`ModuloGrupo` activa): la llamada Plataforma; si no hay, la que tiene el Centro de IA
  (/crm/centro-ia/). Si una entrada ya estaba en otra sección, se mueve.
- Permisos (`GroupModulo`): el rol Administrador (se crea su fila si no existía) y los roles que ya tienen el Centro de
  IA (/crm/centro-ia/), para que nadie que lo veía en el menú se quede sin ellas. No da acceso nuevo: las rutas de
  /crm/centro-ia/ son administrativas (`perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS`) y /crm/centro-ia/ ya las cubre por
  prefijo; las entradas `?tab=` no cubren ninguna ruta.
En el perfil Administrador aparecen como las secciones "IA · Configuración" e "IA · Reportes" (cada subtítulo de
Plataforma es una sección; `etapas.SUBGRUPOS_MENU`) y el
Centro de IA completo sale del menú por código (`etapas.ENTRADAS_OCULTAS`), así que conviene correrlo justo después de
desplegar el código. No borra filas: revertir quita las entradas de la sección y del rol y desactiva (status=False) las
que creó. El respaldo va a DIRECTORIO_RESPALDO (se crea si no existe); se escribe antes de tocar nada y solo se marca
aplicado si la transacción terminó. Si todo ya está como debe, `--aplicar` avisa y no escribe nada (ni un respaldo
nuevo). La lista de rutas administrativas tiene caché de 60 s. Ver .ai/docs/perfiles.md § Perfil administrador.
"""
import json
import os
import sys
from datetime import datetime

URL_HERMANA = '/crm/centro-ia/'
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def pestana_disponible(url):
    """False si `url` pide con `?tab=` una pestaña que su pantalla del Centro de IA todavía no tiene."""
    from urllib.parse import parse_qs, urlsplit
    from crm.view_centro_ia import SECCIONES
    partes = urlsplit(url)
    tab = parse_qs(partes.query).get('tab', [None])[0]
    return tab is None or tab in SECCIONES.get(partes.path, ('', '', '', ()))[3]


def entradas():
    from seguridad.etapas import ENTRADAS_CONFIGURAR_IA
    return tuple(entrada for entrada in ENTRADAS_CONFIGURAR_IA if pestana_disponible(entrada[0]))


def pendientes():
    from seguridad.etapas import ENTRADAS_CONFIGURAR_IA
    return tuple(entrada for entrada in ENTRADAS_CONFIGURAR_IA if not pestana_disponible(entrada[0]))


def recibe(rol, url):
    """Si `rol` recibe la entrada sin ganar acceso: las de /crm/centro-ia/ van al Administrador y a los roles con el
    Centro de IA (como siempre); las demás, solo a los roles que ya abren esa URL por prefijo (`secure_module`)."""
    if url.startswith(URL_HERMANA):
        return True
    return any(url.startswith((m.url or '').lower()) for m in rol.modulos.filter(status=True))


def plan():
    """Estado actual y destino, sin escribir: dict con modulos (url -> Modulo o None), seccion, grupo y rol (el
    Administrador) y roles (los demás que tienen el Centro de IA)."""
    from django.contrib.auth.models import Group
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    from seguridad.perfiles import GRUPO_ADMINISTRACION, SECCION_ADMINISTRATIVA
    modulos = {url: Modulo.objects.filter(url=url).order_by('-status', 'id').first()
               for url, _nombre, _orden in entradas()}
    secciones = ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id')
    seccion = (secciones.filter(nombre=SECCION_ADMINISTRATIVA).first()
               or secciones.filter(modulos__url=URL_HERMANA, modulos__status=True).first())
    grupo = Group.objects.filter(name=GRUPO_ADMINISTRACION).first()
    rol = GroupModulo.objects.filter(group=grupo).first() if grupo else None
    roles = list(GroupModulo.objects.filter(status=True, modulos__url=URL_HERMANA, modulos__status=True)
                 .exclude(pk=getattr(rol, 'pk', None)).select_related('group').distinct().order_by('id'))
    return {'modulos': modulos, 'seccion': seccion, 'grupo': grupo, 'rol': rol, 'roles': roles}


def mostrar(destino):
    for url, nombre, _orden in pendientes():
        print(f'Entrada: {url} ("{nombre}") espera: la pantalla todavía no tiene esa pestaña; no se agrega.')
    for url, nombre, orden in entradas():
        modulo = destino['modulos'][url]
        if modulo is None:
            print(f'Entrada: {url} no existe; se crea "{nombre}" (orden {orden}).')
            continue
        estado = 'activa' if modulo.status else 'inactiva: se reactiva'
        print(f'Entrada: {url} existe (id {modulo.id}, "{modulo.nombre}", orden {modulo.orden}, {estado}); '
              f'queda como "{nombre}" (orden {orden}).')
        otras = [s.nombre for s in modulo.modulogrupo_set.all() if s != destino['seccion']]
        if otras and destino['seccion']:
            print('  Se quita de: ' + ', '.join(otras) + '.')
    seccion = destino['seccion']
    print(f'Sección del menú: {seccion.nombre} (id {seccion.id}).' if seccion else
          'Sección del menú: NINGUNA (no hay una activa llamada Plataforma ni con el Centro de IA): no se aplica.')
    if destino['grupo'] is None:
        print('Rol: NINGUNO (no existe el grupo Administrador): no se aplica.')
    else:
        print(f"Rol: {destino['grupo'].name} (id {destino['grupo'].id})"
              f"{'' if destino['rol'] else '; se crea su fila de permisos'}.")
    if destino['roles']:
        print('También los roles que ya tienen el Centro de IA: '
              + ', '.join(f'{rol.group.name} (id {rol.group_id})' for rol in destino['roles']) + '.')


def ya_aplicado(destino):
    """True si las entradas ya están activas, con su nombre y orden, solo en la sección destino y en los roles."""
    if destino['seccion'] is None or destino['rol'] is None:
        return False
    for url, nombre, orden in entradas():
        modulo = destino['modulos'][url]
        if modulo is None or not modulo.status or (modulo.nombre, modulo.orden) != (nombre, orden):
            return False
        if set(modulo.modulogrupo_set.values_list('id', flat=True)) != {destino['seccion'].pk}:
            return False
        if not all(rol.modulos.filter(pk=modulo.pk).exists() for rol in (destino['rol'], *destino['roles'])
                   if recibe(rol, url)):
            return False
    return True


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def ruta_respaldo(directorio=None):
    """Ruta nueva para el respaldo dentro de `directorio` (DIRECTORIO_RESPALDO si no se indica), que se crea si no
    existe."""
    directorio = directorio or DIRECTORIO_RESPALDO
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'menu_configurar_ia_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def _foto(modulo):
    if modulo is None:
        return {'modulo': None, 'secciones': [], 'roles': []}
    return {'modulo': {'id': modulo.id, 'nombre': modulo.nombre, 'orden': modulo.orden, 'status': modulo.status},
            'secciones': sorted(modulo.modulogrupo_set.values_list('id', flat=True)),
            'roles': sorted(modulo.groupmodulo_set.values_list('id', flat=True))}


def aplicar(destino, directorio=None):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado (no
    escribe nada, tampoco un respaldo nuevo)."""
    from django.db import transaction
    from seguridad.models import GroupModulo, Modulo
    if destino['seccion'] is None or destino['grupo'] is None:
        raise SystemExit('No se aplicó: falta la sección del menú o el rol Administrador.')
    if ya_aplicado(destino):
        return None
    respaldo = {
        'fecha': datetime.now().isoformat(timespec='seconds'),
        'entradas': {url: _foto(destino['modulos'][url]) for url, _nombre, _orden in entradas()},
        'rol_creado': None,
        'aplicado': False,
    }
    ruta = ruta_respaldo(directorio)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        rol, creado = GroupModulo.objects.get_or_create(group=destino['grupo'])
        respaldo['rol_creado'] = rol.id if creado else None
        for url, nombre, orden in entradas():
            modulo = destino['modulos'][url] or Modulo(url=url, nombre=nombre, orden=orden)
            modulo.nombre, modulo.orden, modulo.status = nombre, orden, True
            modulo.save()
            respaldo['entradas'][url]['modulo_id'] = modulo.id
            for otra in modulo.modulogrupo_set.exclude(pk=destino['seccion'].pk):
                otra.modulos.remove(modulo)
            destino['seccion'].modulos.add(modulo)
            for receptor in (rol, *destino['roles']):
                if recibe(receptor, url):
                    receptor.modulos.add(modulo)
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    return ruta


def revertir(ruta):
    """Deja las entradas como estaban antes de `aplicar` según el respaldo."""
    from django.db import transaction
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if not respaldo.get('aplicado'):
        print('Ese respaldo no llegó a aplicarse: no hay nada que revertir.')
        return False
    with transaction.atomic():
        for foto in respaldo['entradas'].values():
            modulo = Modulo.objects.get(pk=foto['modulo_id'])
            for seccion in ModuloGrupo.objects.filter(modulos=modulo).exclude(pk__in=foto['secciones']):
                seccion.modulos.remove(modulo)
            for seccion in ModuloGrupo.objects.filter(pk__in=foto['secciones']):
                seccion.modulos.add(modulo)
            for rol in GroupModulo.objects.filter(modulos=modulo).exclude(pk__in=foto['roles']):
                rol.modulos.remove(modulo)
            for rol in GroupModulo.objects.filter(pk__in=foto['roles']):
                rol.modulos.add(modulo)
            anterior = foto['modulo']
            if anterior is None:
                modulo.status = False
            else:
                modulo.nombre, modulo.orden, modulo.status = anterior['nombre'], anterior['orden'], anterior['status']
            modulo.save()
        if respaldo['rol_creado']:
            GroupModulo.objects.filter(pk=respaldo['rol_creado']).update(status=False)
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
        print('\nNada que hacer: las entradas ya están en el menú y en los roles. No se escribió nada.')
        return 0
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/agregar_menu_configurar_ia.py --revertir ' + ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main())
