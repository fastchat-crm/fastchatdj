"""Reagrupa el menú lateral en las etapas del perfil cliente: Planificación, Publicación,
Seguimiento, Ajustes y Plataforma. Por defecto solo muestra el plan; no escribe nada.

Las reglas viven en `seguridad/etapas.py` (las mismas que usan `seed_modulos` y el inicio del
cliente). Correrlo DESPUÉS del script del flujo de conversaciones que crea `/conversaciones/` y
`/comentarios/` y saca del menú las entradas por red: este script solo reagrupa lo que hoy está en
el menú, más esas dos entradas, que van a Seguimiento.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/reagrupar_menu_etapas.py                       menú actual, propuesto y tabla
  python scripts/reagrupar_menu_etapas.py --aplicar             respalda a JSON y aplica
  python scripts/reagrupar_menu_etapas.py --revertir RESPALDO   vuelve las secciones al respaldo

Solo toca las secciones (ModuloGrupo: nombre, icono, prioridad, status y su relación con Modulo).
Los permisos por rol (GroupModulo), los Modulo y sus URLs no cambian. Las secciones antiguas se
desactivan (status=False), no se borran. Ver .ai/docs/perfiles.md §8.
"""
import json
import os
import sys
from datetime import datetime

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROYECTO)
os.chdir(PROYECTO)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

import django  # noqa: E402

django.setup()

from django.db import transaction  # noqa: E402

from seguridad.etapas import ICONOS, ORDEN, seccion_de_url  # noqa: E402
from seguridad.models import Modulo, ModuloGrupo  # noqa: E402
from seguridad.perfiles import PANTALLAS_SOLO_ADMINISTRATIVAS, SECCION_ADMINISTRATIVA  # noqa: E402

DIRECTORIO_RESPALDO = '/home/fastchat/.omc'
ENTRADAS_UNIFICADAS = ('/conversaciones/', '/comentarios/')


def foto_secciones():
    """Todas las secciones (activas e inactivas) con sus módulos: es lo que se respalda."""
    return [
        {'id': g.id, 'nombre': g.nombre, 'icono': g.icono, 'prioridad': g.prioridad, 'status': g.status,
         'modulos': sorted(g.modulos.values_list('id', flat=True))}
        for g in ModuloGrupo.objects.order_by('prioridad', 'id')
    ]


def plan():
    activas = list(ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id'))
    print(f'MENÚ ACTUAL: {len(activas)} secciones')
    for g in activas:
        print(f"  {g.nombre} ({g.modulos.filter(status=True).count()})")
    en_menu = Modulo.objects.filter(status=True).filter(
        pk__in=ModuloGrupo.modulos.through.objects.filter(modulogrupo__status=True).values('modulo_id'),
    ) | Modulo.objects.filter(status=True, url__in=ENTRADAS_UNIFICADAS)
    en_menu = list(en_menu.distinct().order_by('orden', 'nombre'))
    de_plataforma = Modulo.objects.filter(status=True, modulogrupo__status=True,
                                          modulogrupo__nombre=SECCION_ADMINISTRATIVA).values_list('url', flat=True)
    rutas_admin = tuple({u.lower() for u in (*PANTALLAS_SOLO_ADMINISTRATIVAS, *de_plataforma) if u and u != '/'})
    propuesta, sin_regla = {}, []
    for modulo in en_menu:
        seccion = seccion_de_url(modulo.url, rutas_admin)
        if seccion is None:
            sin_regla.append(modulo)
        else:
            propuesta.setdefault(seccion, []).append(modulo)
    print(f"\nMENÚ PROPUESTO: {sum(1 for s in ORDEN if propuesta.get(s))} secciones")
    for seccion in ORDEN:
        modulos = propuesta.get(seccion) or []
        if modulos:
            print(f"  {seccion} ({len(modulos)}): " + ' | '.join(m.nombre for m in modulos))
    print('\nTABLA entrada -> perfil -> sección')
    for seccion in ORDEN:
        perfil = 'administrativo' if seccion == SECCION_ADMINISTRATIVA else 'cliente'
        for m in propuesta.get(seccion) or []:
            print(f'  {m.nombre} ({m.url}) -> {perfil} -> {seccion}')
    fuera = Modulo.objects.filter(status=True).exclude(pk__in=[m.pk for m in en_menu]).count()
    print(f'\nEntradas activas fuera del menú (no se tocan): {fuera}')
    if sin_regla:
        print('\nSIN REGLA (agrégalas en seguridad/etapas.py antes de aplicar):')
        for m in sin_regla:
            print(f'  {m.nombre} ({m.url})')
    return propuesta, sin_regla


def aplicar(propuesta):
    ruta = os.path.join(DIRECTORIO_RESPALDO, f'menu_etapas_respaldo_{datetime.now():%Y%m%d_%H%M%S}.json')
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump({'secciones': foto_secciones()}, archivo, ensure_ascii=False, indent=1)
    with transaction.atomic():
        usadas = []
        for posicion, seccion in enumerate(ORDEN, start=1):
            modulos = propuesta.get(seccion) or []
            if not modulos:
                continue
            grupo = ModuloGrupo.objects.filter(nombre=seccion).order_by('-status', 'id').first()
            grupo = grupo or ModuloGrupo(nombre=seccion)
            grupo.icono = ICONOS[seccion]
            grupo.prioridad = posicion * 10
            grupo.status = True
            grupo.save()
            grupo.modulos.set(modulos)
            usadas.append(grupo.id)
        desactivadas = ModuloGrupo.objects.filter(status=True).exclude(pk__in=usadas).update(status=False)
    print(f'\nAPLICADO. Secciones activas: {len(usadas)}; antiguas desactivadas: {desactivadas}. Respaldo: {ruta}')
    print('Revertir: python scripts/reagrupar_menu_etapas.py --revertir ' + ruta)


def revertir(ruta):
    with open(ruta, encoding='utf-8') as archivo:
        guardadas = json.load(archivo)['secciones']
    existentes = set(Modulo.objects.values_list('id', flat=True))
    with transaction.atomic():
        ids = []
        for dato in guardadas:
            grupo = ModuloGrupo.objects.filter(pk=dato['id']).first() or ModuloGrupo(pk=dato['id'])
            grupo.nombre, grupo.icono = dato['nombre'], dato['icono']
            grupo.prioridad, grupo.status = dato['prioridad'], dato['status']
            grupo.save()
            grupo.modulos.set([pk for pk in dato['modulos'] if pk in existentes])
            ids.append(grupo.id)
        nuevas = ModuloGrupo.objects.exclude(pk__in=ids).update(status=False)
    print(f'REVERTIDO desde {ruta}: {len(ids)} secciones restauradas; creadas después y desactivadas: {nuevas}.')


def main():
    if '--revertir' in sys.argv:
        revertir(sys.argv[sys.argv.index('--revertir') + 1])
        return
    propuesta, sin_regla = plan()
    if '--aplicar' not in sys.argv:
        print('\nModo vista previa: no se escribió nada.')
        return
    if sin_regla:
        sys.exit('\nNo se aplicó: hay entradas sin regla.')
    aplicar(propuesta)


if __name__ == '__main__':
    main()
