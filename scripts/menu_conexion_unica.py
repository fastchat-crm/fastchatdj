"""Menú con un solo conector y una sola entrada de guías. Pedido del dueño (2026-12-09): quitar del menú «Cuentas · <red>»
y «Guía de <red>» y dejar el módulo general de conexión; las guías van a una sección «Documentación» y el Calendario de
publicaciones a «Conexión y Planificación». Por defecto solo muestra qué haría.

- Saca de todas las secciones activas las cuentas por red (`/<red>/sesiones/`) y las guías por red. Los módulos siguen
  en los roles: los botones de cada tarjeta de Redes conectadas llaman a esas URLs y las pestañas de la Guía de redes
  salen según los módulos del rol.
- `/whatsapp/sesiones/` se llama «Conexión de redes sociales» y `/whatsapp/centro/` «Guía de redes».
- Mueve cada URL de DESTINOS a su sección (la saca de las demás). «Documentación» se crea si no existe.
- No toca roles.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/menu_conexion_unica.py                     muestra qué haría, no escribe
  python scripts/menu_conexion_unica.py --aplicar           guarda un respaldo JSON y aplica
  python scripts/menu_conexion_unica.py --revertir RESPALDO deja secciones y nombres como estaban
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu_conexion_unica'
FUERA_DEL_MENU = ('/instagram/sesiones/', '/facebook/sesiones/', '/tiktok/sesiones/', '/youtube/sesiones/',
                  '/linkedin/sesiones/', '/instagram/centro/', '/facebook/centro/', '/tiktok/centro/', '/crm/centro/')
NOMBRES = {'/whatsapp/sesiones/': 'Conexión de redes sociales', '/whatsapp/centro/': 'Guía de redes'}
DOCUMENTACION = {'nombre': 'Documentación', 'icono': 'fa fa-book', 'prioridad': 65, 'perfil': 'cliente'}
DESTINOS = {'/whatsapp/centro/': 'Documentación', '/publicaciones/calendario/': 'Conexión y Planificación'}
PERFIL_DESTINO = 'cliente'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def _seccion(nombre):
    from seguridad.models import ModuloGrupo
    return ModuloGrupo.objects.filter(status=True, nombre=nombre, perfil=PERFIL_DESTINO).order_by('id').first()


def plan():
    """(quitar [(seccion, modulo)], renombrar [(modulo, nombre)], agregar [(nombre de sección, sección o None, modulo)],
    faltan [nombre de sección destino que no existe y no se crea])."""
    from seguridad.models import Modulo, ModuloGrupo
    urls = (*FUERA_DEL_MENU, *NOMBRES, *DESTINOS)
    modulos = {m.url: m for m in Modulo.objects.filter(url__in=urls, status=True)}
    destinos = {nombre: _seccion(nombre) for nombre in set(DESTINOS.values())}
    quitar, agregar, faltan = [], [], []
    for seccion in ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id'):
        presentes = set(seccion.modulos.values_list('url', flat=True))
        for url in presentes & set(modulos):
            destino = destinos.get(DESTINOS.get(url))
            if url in FUERA_DEL_MENU or (url in DESTINOS and not (destino and destino.pk == seccion.pk)):
                quitar.append((seccion, modulos[url]))
    for url, nombre in DESTINOS.items():
        if url not in modulos:
            continue
        destino = destinos.get(nombre)
        if destino is None and nombre != DOCUMENTACION['nombre']:
            faltan.append(nombre)
        elif destino is None or not destino.modulos.filter(pk=modulos[url].pk).exists():
            agregar.append((nombre, destino, modulos[url]))
    renombrar = [(modulos[url], nombre) for url, nombre in NOMBRES.items()
                 if url in modulos and modulos[url].nombre != nombre]
    return quitar, renombrar, agregar, faltan


def aplicar(quitar, renombrar, agregar, directorio=DIRECTORIO_RESPALDO):
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
    respaldo = {'quitados': [[s.pk, m.pk] for s, m in quitar], 'nombres': {m.pk: m.nombre for m, _ in renombrar},
                'agregados': [], 'secciones_creadas': []}
    with transaction.atomic():
        for seccion, modulo in quitar:
            seccion.modulos.remove(modulo)
        for modulo, nombre in renombrar:
            Modulo.objects.filter(pk=modulo.pk).update(nombre=nombre)
        creadas = {}
        for nombre, destino, modulo in agregar:
            if destino is None:
                destino = creadas.get(nombre)
                if destino is None:
                    destino = ModuloGrupo(**DOCUMENTACION)
                    destino.save()
                    creadas[nombre] = destino
                    respaldo['secciones_creadas'].append(destino.pk)
            destino.modulos.add(modulo)
            respaldo['agregados'].append([destino.pk, modulo.pk])
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'menu_conexion_unica_{datetime.now():%Y%m%d_%H%M%S}.json')
    with open(ruta, 'w') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False)
    os.chmod(ruta, 0o600)
    return ruta


def revertir(ruta):
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
    with open(ruta) as archivo:
        datos = json.load(archivo)
    with transaction.atomic():
        for seccion_id, modulo_id in datos.get('agregados') or []:
            seccion = ModuloGrupo.objects.filter(pk=seccion_id).first()
            if seccion:
                seccion.modulos.remove(modulo_id)
        ModuloGrupo.objects.filter(pk__in=datos.get('secciones_creadas') or []).update(status=False)
        for seccion_id, modulo_id in datos.get('quitados') or []:
            seccion = ModuloGrupo.objects.filter(pk=seccion_id).first()
            if seccion:
                seccion.modulos.add(modulo_id)
        for modulo_id, nombre in (datos.get('nombres') or {}).items():
            Modulo.objects.filter(pk=int(modulo_id)).update(nombre=nombre)


def main(argv):
    preparar_django()
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            raise SystemExit('Falta la ruta del respaldo después de --revertir.')
        revertir(argv[posicion])
        print('Listo: secciones y nombres como estaban.')
        return
    quitar, renombrar, agregar, faltan = plan()
    print(f'Entradas que salen de una sección (el módulo sigue en los roles): {len(quitar)}.')
    for seccion, modulo in quitar:
        print(f'  [{seccion.pk}] {seccion.nombre}: {modulo.url}  «{modulo.nombre}»')
    print(f'Entradas que entran a una sección: {len(agregar)}.')
    for nombre, destino, modulo in agregar:
        donde = f'[{destino.pk}] {destino.nombre}' if destino else f'{nombre} (sección nueva, perfil Cliente)'
        print(f'  {modulo.url}  «{modulo.nombre}» → {donde}')
    print(f'Nombres que cambian: {len(renombrar)}.')
    for modulo, nombre in renombrar:
        print(f'  {modulo.url}: «{modulo.nombre}» → «{nombre}»')
    if faltan:
        raise SystemExit(f'No existe la sección destino {", ".join(faltan)} (perfil Cliente, activa): no se cambió nada.')
    if '--aplicar' not in argv:
        print('Vista previa: no se cambió nada. Para aplicarlo, agrega --aplicar.')
        return
    if not quitar and not renombrar and not agregar:
        print('No había nada que cambiar.')
        return
    print(f'Listo. Respaldo: {aplicar(quitar, renombrar, agregar)}')


if __name__ == '__main__':
    main(sys.argv[1:])
