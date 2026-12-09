"""OBSOLETO (lote integrar_permisos_red, 2026-12-08): se niega a correr (`OBSOLETO`, al final).

Deja en el menú una sola entrada de Conversaciones y una de Comentarios (bandeja única).

Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/unificar_menu_bandeja.py                       plan (no escribe)
  python scripts/unificar_menu_bandeja.py --aplicar             respalda a JSON y aplica
  python scripts/unificar_menu_bandeja.py --revertir RESPALDO   deshace lo que aplicó ese respaldo

Al aplicar:
  1. Crea (o reactiva) los módulos `/conversaciones/` "Conversaciones" y `/comentarios/` "Comentarios".
  2. Permisos: cada rol (GroupModulo) con al menos una pantalla de conversaciones por red recibe
     `/conversaciones/`, y con una de comentarios, `/comentarios/`. Esas entradas solo abren el menú y
     la raíz de la bandeja: cada red y estado sigue pidiendo su pantalla por red, que se conserva en
     el rol. Nadie gana redes ni estados.
  3. Menú: saca las pantallas por red de toda sección activa y pone las dos entradas nuevas en la
     sección que más tenía (con el menú ya por etapas, "Seguimiento"). Si ninguna tiene, usa
     "Seguimiento" (o "Conversaciones") y, si no existe, crea "Seguimiento".
  No desactiva ni quita de los roles las pantallas por red: `secure_module` exige un Modulo activo
  del rol, y sus URL deben seguir funcionando.
Reinicia el servicio ANTES de `--aplicar`: la comprobación de rutas usa el código en disco, no el
proceso que corre, y con el proceso viejo las entradas nuevas darían 404. El respaldo queda en
DIRECTORIO_RESPALDO y solo se marca aplicado si la transacción terminó. Para deshacer este script y
`scripts/reagrupar_menu_etapas.py`, revierte primero el de etapas. Ver .ai/docs/conversaciones.md
§ Bandeja única.
"""
import json
import os
import sys
from datetime import datetime

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'
SECCION_POR_DEFECTO = ('Seguimiento', 'fa fa-comments', 30)
SECCIONES_DESTINO = ('Seguimiento', 'Conversaciones')

CONVERSACIONES = 'conversaciones'
COMENTARIOS = 'comentarios'
ENTRADAS = {
    CONVERSACIONES: ('/conversaciones/', 'Conversaciones', 0),
    COMENTARIOS: ('/comentarios/', 'Comentarios', 1),
}
ANTERIORES = {
    CONVERSACIONES: (
        '/whatsapp/conversaciones/',
        '/whatsapp/conversaciones-finalizadas/',
        '/whatsapp/conversaciones-pendiente-reconexion/',
        '/whatsapp/conversaciones-caducadas/',
        '/instagram/conversaciones/',
        '/instagram/conversaciones-finalizadas/',
        '/instagram/conversaciones-pendiente-reconexion/',
        '/facebook/conversaciones/',
        '/facebook/conversaciones-finalizadas/',
        '/tiktok/conversaciones/',
        '/tiktok/conversaciones-finalizadas/',
    ),
    COMENTARIOS: (
        '/instagram/comentarios/',
        '/facebook/comentarios/',
        '/tiktok/comentarios/',
    ),
}


def familia_de(url):
    """'conversaciones' o 'comentarios' si la URL es una pantalla por red de antes; si no, None."""
    url = (url or '').strip().lower()
    return next((familia for familia, urls in ANTERIORES.items() if url in urls), None)


def calcular_plan(modulos, secciones, roles):
    """Plan puro a partir de una foto de la base (ver `foto()`).

    modulos: {id: {'url', 'nombre', 'status', 'orden'}}
    secciones: [{'id', 'nombre', 'icono', 'prioridad', 'status', 'modulos': [ids]}]
    roles: [{'id', 'grupo', 'modulos': [ids]}]
    """
    por_url = {}
    for pk, datos in sorted(modulos.items()):
        url = (datos['url'] or '').strip().lower()
        if url not in por_url or (datos['status'] and not modulos[por_url[url]]['status']):
            por_url[url] = pk
    entradas = {}
    for familia, (url, nombre, orden) in ENTRADAS.items():
        pk = por_url.get(url)
        entradas[familia] = {
            'url': url, 'nombre': nombre, 'orden': orden,
            'previa': None if pk is None else {'id': pk, **{k: modulos[pk][k] for k in ('status', 'nombre', 'orden')}},
        }
    anteriores = {pk: familia_de(datos['url']) for pk, datos in modulos.items() if familia_de(datos['url'])}

    plan_roles = []
    for rol in roles:
        tenia = [familia for familia in ENTRADAS if any(anteriores.get(pk) == familia for pk in rol['modulos'])]
        ya = {familia for familia in tenia if entradas[familia]['previa'] and entradas[familia]['previa']['id'] in rol['modulos']}
        recibe = [familia for familia in tenia if familia not in ya]
        plan_roles.append({
            'id': rol['id'], 'grupo': rol['grupo'], 'tenia': tenia, 'recibe': recibe,
            'por_red': {familia: sum(1 for pk in rol['modulos'] if anteriores.get(pk) == familia) for familia in tenia},
        })

    activas = [s for s in secciones if s['status']]
    con_anteriores = [s for s in activas if any(pk in anteriores for pk in s['modulos'])]
    if con_anteriores:
        destino = max(con_anteriores, key=lambda s: (sum(1 for pk in s['modulos'] if pk in anteriores), -(s['prioridad'] or 0), -s['id']))
    else:
        destino = next((s for nombre in SECCIONES_DESTINO for s in activas if s['nombre'] == nombre), None)
    ids_nuevos = {e['previa']['id'] for e in entradas.values() if e['previa']}
    plan_secciones = []
    for seccion in con_anteriores + ([destino] if destino and destino not in con_anteriores else []):
        quitar = [pk for pk in seccion['modulos'] if pk in anteriores]
        agregar = []
        if seccion is destino:
            agregar = [e['url'] for e in entradas.values() if not (e['previa'] and e['previa']['id'] in seccion['modulos'])]
        otras = [pk for pk in seccion['modulos'] if pk not in anteriores and pk not in ids_nuevos]
        plan_secciones.append({
            'id': seccion['id'], 'nombre': seccion['nombre'], 'status_previo': seccion['status'], 'creada': False,
            'quitar': quitar, 'agregar': agregar, 'otras': otras, 'destino': seccion is destino,
        })
    if destino is None:
        plan_secciones.append({
            'id': None, 'nombre': SECCION_POR_DEFECTO[0], 'status_previo': None, 'creada': True,
            'quitar': [], 'agregar': [e['url'] for e in entradas.values()], 'otras': [], 'destino': True,
        })
    sin_cambios = (
        all(e['previa'] and e['previa']['status'] for e in entradas.values())
        and not any(r['recibe'] for r in plan_roles)
        and not any(s['quitar'] or s['agregar'] for s in plan_secciones)
    )
    return {'entradas': entradas, 'roles': plan_roles, 'secciones': plan_secciones, 'sin_cambios': sin_cambios}


def describir(plan, modulos):
    """Líneas de texto del plan, para imprimir."""
    nombre = lambda pk: f"{modulos[pk]['nombre']} ({modulos[pk]['url']})" if pk in modulos else str(pk)
    lineas = ['ENTRADAS NUEVAS']
    for familia, entrada in plan['entradas'].items():
        previa = entrada['previa']
        estado = 'se crea' if not previa else ('ya existe' if previa['status'] else 'existe inactiva: se reactiva')
        lineas.append(f"  {entrada['nombre']} {entrada['url']}: {estado}")
    lineas.append('\nPERMISOS POR ROL (las pantallas por red se conservan)')
    for rol in plan['roles']:
        if not rol['tenia']:
            lineas.append(f"  {rol['grupo']}: sin pantallas de conversaciones ni comentarios, no cambia")
            continue
        tenia = ', '.join(f"{rol['por_red'][f]} de {f}" for f in rol['tenia'])
        recibe = ' y '.join(ENTRADAS[f][1] for f in rol['recibe']) or 'nada (ya las tiene)'
        lineas.append(f"  {rol['grupo']}: tenía {tenia} -> recibe {recibe}")
    lineas.append('\nMENÚ')
    for seccion in plan['secciones']:
        if seccion['creada']:
            lineas.append(f"  Sección \"{seccion['nombre']}\" (se crea): Conversaciones | Comentarios")
            continue
        lineas.append(f"  Sección \"{seccion['nombre']}\": se quitan {len(seccion['quitar'])} entradas por red")
        for pk in seccion['quitar']:
            lineas.append(f"      - {nombre(pk)}")
        if seccion['destino']:
            nuevas = [plan['entradas'][f]['nombre'] for f in ENTRADAS]
            lineas.append(f"      queda: {' | '.join(nuevas)}" + (f" | {len(seccion['otras'])} entradas que no son por red" if seccion['otras'] else ''))
            for pk in seccion['otras']:
                lineas.append(f"      = sigue: {nombre(pk)}")
    lineas.append('\nLas entradas nuevas solo abren la bandeja: cada red y estado sigue pidiendo su pantalla por red, '
                  'así que ningún rol gana permisos.')
    lineas.append('Reinicia el servicio ANTES de --aplicar (la comprobación de rutas usa el código en disco).')
    if plan['sin_cambios']:
        lineas.append('\nNada que aplicar: el menú ya está unificado.')
    return lineas


def respaldo_de(plan):
    """Lo necesario para deshacer solo lo que este script cambia (no pisa cambios posteriores)."""
    return {
        'creado': datetime.now().isoformat(timespec='seconds'),
        'entradas': {familia: {'url': e['url'], 'previa': e['previa']} for familia, e in plan['entradas'].items()},
        'roles': [{'id': r['id'], 'grupo': r['grupo'], 'agregados': [ENTRADAS[f][0] for f in r['recibe']]}
                  for r in plan['roles'] if r['recibe']],
        'secciones': [{'id': s['id'], 'nombre': s['nombre'], 'status_previo': s['status_previo'], 'creada': s['creada'],
                       'quitados': s['quitar'], 'agregados': s['agregar']}
                      for s in plan['secciones'] if s['quitar'] or s['agregar']],
    }


def _modelos():
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    return Modulo, ModuloGrupo, GroupModulo


def foto():
    Modulo, ModuloGrupo, GroupModulo = _modelos()
    modulos = {m.id: {'url': m.url, 'nombre': m.nombre, 'status': m.status, 'orden': m.orden} for m in Modulo.objects.all()}
    secciones = [
        {'id': g.id, 'nombre': g.nombre, 'icono': g.icono, 'prioridad': g.prioridad, 'status': g.status,
         'modulos': sorted(g.modulos.values_list('id', flat=True))}
        for g in ModuloGrupo.objects.order_by('prioridad', 'id')
    ]
    roles = [
        {'id': gm.id, 'grupo': gm.group.name, 'modulos': sorted(gm.modulos.values_list('id', flat=True))}
        for gm in GroupModulo.objects.select_related('group').order_by('id')
    ]
    return modulos, secciones, roles


def rutas_desplegadas():
    """True si el código de la bandeja ya está desplegado: sin él, las entradas nuevas darían 404."""
    from django.urls import Resolver404, resolve
    try:
        return all(resolve(ENTRADAS[f][0]).func.__name__.startswith('bandeja') for f in ENTRADAS)
    except Resolver404:
        return False


def aplicar(plan):
    from django.db import transaction
    Modulo, ModuloGrupo, GroupModulo = _modelos()
    creada = None
    with transaction.atomic():
        nuevos = {}
        for familia, entrada in plan['entradas'].items():
            previa = entrada['previa']
            modulo = Modulo.objects.get(pk=previa['id']) if previa else Modulo(url=entrada['url'])
            if not previa:
                modulo.nombre, modulo.orden = entrada['nombre'], entrada['orden']
            modulo.status = True
            modulo.save()
            nuevos[entrada['url']] = modulo
        for rol in plan['roles']:
            if rol['recibe']:
                GroupModulo.objects.get(pk=rol['id']).modulos.add(*[nuevos[ENTRADAS[f][0]] for f in rol['recibe']])
        for seccion in plan['secciones']:
            if seccion['creada']:
                nombre, icono, prioridad = SECCION_POR_DEFECTO
                grupo = ModuloGrupo(nombre=nombre, icono=icono, prioridad=prioridad)
                grupo.save()
                creada = grupo.id
            else:
                grupo = ModuloGrupo.objects.get(pk=seccion['id'])
            if seccion['quitar']:
                grupo.modulos.remove(*seccion['quitar'])
            if seccion['agregar']:
                grupo.modulos.add(*[nuevos[url] for url in seccion['agregar']])
            if seccion['destino'] and not grupo.status:
                grupo.status = True
                grupo.save()
    return {'seccion_creada': creada}


def revertir(respaldo):
    """Deshace solo lo que agregó o quitó el `--aplicar` de ese respaldo. Devuelve avisos."""
    from django.db import transaction
    Modulo, ModuloGrupo, GroupModulo = _modelos()
    avisos = []
    with transaction.atomic():
        por_url = {e['url']: Modulo.objects.filter(url=e['url']).order_by('-status', 'id').first() for e in respaldo['entradas'].values()}
        for rol in respaldo['roles']:
            gm = GroupModulo.objects.filter(pk=rol['id']).first()
            quitar = [por_url[url] for url in rol['agregados'] if por_url.get(url)]
            if gm and quitar:
                gm.modulos.remove(*quitar)
        for seccion in respaldo['secciones']:
            pk = respaldo.get('seccion_creada') if seccion['creada'] else seccion['id']
            grupo = ModuloGrupo.objects.filter(pk=pk).first() if pk else None
            if not grupo:
                avisos.append(f"No se encontró la sección {seccion['nombre']}: revísala a mano.")
                continue
            if seccion['quitados'] and not seccion['creada'] and seccion['status_previo'] and not grupo.status:
                avisos.append(f"La sección {grupo.nombre} está inactiva: revierte primero scripts/reagrupar_menu_etapas.py.")
            quitar = [por_url[url] for url in seccion['agregados'] if por_url.get(url)]
            if quitar:
                grupo.modulos.remove(*quitar)
            existentes = list(Modulo.objects.filter(pk__in=seccion['quitados']).values_list('id', flat=True))
            if existentes:
                grupo.modulos.add(*existentes)
            estado = False if seccion['creada'] else seccion['status_previo']
            if estado is not None and grupo.status != estado:
                grupo.status = estado
                grupo.save()
        for entrada in respaldo['entradas'].values():
            modulo, previa = por_url.get(entrada['url']), entrada['previa']
            if not modulo:
                continue
            if previa is None:
                modulo.status = False
            else:
                modulo.status, modulo.nombre, modulo.orden = previa['status'], previa['nombre'], previa['orden']
            modulo.save()
    return avisos


def main(argv):
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            print('Falta la ruta del respaldo: --revertir /home/fastchat/respaldos/menu/menu_bandeja_respaldo_<fecha>.json')
            return 2
        ruta = argv[posicion]
        with open(ruta, encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        if not respaldo.get('aplicado'):
            print(f'{ruta} no corresponde a una aplicación terminada: no hay nada que revertir.')
            return 2
        for aviso in revertir(respaldo):
            print('AVISO: ' + aviso)
        print(f'REVERTIDO desde {ruta}.')
        return 0
    modulos, secciones, roles = foto()
    plan = calcular_plan(modulos, secciones, roles)
    print('\n'.join(describir(plan, modulos)))
    if '--aplicar' not in argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    if plan['sin_cambios']:
        return 0
    if not rutas_desplegadas():
        print('\nNo se aplicó: /conversaciones/ y /comentarios/ no resuelven a la bandeja. Despliega primero el código.')
        return 2
    os.makedirs(DIRECTORIO_RESPALDO, exist_ok=True)
    ruta = os.path.join(DIRECTORIO_RESPALDO, f'menu_bandeja_respaldo_{datetime.now():%Y%m%d_%H%M%S}.json')
    respaldo = {**respaldo_de(plan), 'aplicado': False}
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)
    respaldo.update(aplicar(plan), aplicado=True)
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)
    print(f'\nAPLICADO. Respaldo: {ruta}\nRevertir: python scripts/unificar_menu_bandeja.py --revertir {ruta}')
    return 0


def _preparar_django():
    sys.path.insert(0, PROYECTO)
    os.chdir(PROYECTO)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


OBSOLETO = ('OBSOLETO desde el lote integrar_permisos_red (2026-12-08): este script trabaja con las URLs por red de antes, '
            'que ya no existen como módulo. Las llaves de cada red las maneja scripts/integrar_permisos_red.py y se '
            'asignan en Roles › URLs › «Redes que ve este rol». No se cambió nada.')

if __name__ == '__main__':
    sys.exit(OBSOLETO)
