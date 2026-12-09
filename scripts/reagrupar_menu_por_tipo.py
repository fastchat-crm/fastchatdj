"""Reagrupa el menú lateral por tipo de cosa (Mensajes y publicaciones, Analíticas, Planificador, Contactos y ventas,
Campañas, Asistente IA y Ajustes) y deja lo administrativo en Plataforma. Por defecto solo muestra el plan; no escribe nada.

Menú del 2026-12-05 (decisión del dueño): sobre el menú por tipo que ya está en la base, una corrida crea "Mensajes y
publicaciones" (con lo de Mensajes y lo de Contenido), "Analíticas" (Resultados por red, Analítica de mensajes y
Supervisión) y "Planificador" (Planificación de contenido primero, después las cuentas, las guías y los horarios de
Conexiones), y desactiva sin borrar Mensajes, Contenido y Conexiones, que quedan vacías. Las entradas que están en
`seed_modulos` toman su orden. Los permisos, los nombres guardados y Plataforma no cambian: los rótulos nuevos
("Planificación de contenido", "Conexión de redes sociales", "Analítica de mensajes") los pinta el código.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/reagrupar_menu_por_tipo.py                       plan (no escribe)
  python scripts/reagrupar_menu_por_tipo.py --aplicar             respalda a JSON y aplica
  python scripts/reagrupar_menu_por_tipo.py --revertir RESPALDO   vuelve al menú del respaldo

Al aplicar, en una sola transacción:
  1. Secciones: cada entrada del menú actual (Modulo activo en una sección activa) va a la sección que le dan las
     reglas de `seguridad/etapas.py` (`seccion_de_url`); lo que hoy está en Plataforma sigue ahí. Las secciones se
     reutilizan por nombre o se crean, con el icono y la prioridad de `etapas.ORDEN`; las que quedan sin entradas
     (Planificación, Publicación y Seguimiento) se desactivan, no se borran. Se niega si alguna entrada no tiene
     regla. Solo mueve entradas activas: las inactivas siguen donde estaban.
  2. Orden: las entradas que están en las secciones de cliente de `seed_modulos.SECCIONES` toman su `orden` (el de
     la estructura aprobada). Las de Plataforma no cambian: van por sus subtítulos.
  3. Reels, Videos e Historias (`etapas.ENTRADAS_CONTENIDO`): crea (o reactiva) su Modulo en Contenido y lo da a
     cada rol que tiene `/publicaciones/`. No dan acceso nuevo: `secure_module` compara por prefijo y
     `/publicaciones/` ya cubre `/publicaciones/todas/reels/`; además la vista unificada pide la pantalla por red.
     Si `/publicaciones/` no está activo en el menú, no se crean.
Los permisos de las demás entradas, sus nombres y sus URL no cambian. Correrlo dos veces no cambia nada la segunda
vez. Despliega el código y reinicia el servicio ANTES de `--aplicar`: las reglas, los subtítulos y el rótulo
"Administración" del menú están en el código. El respaldo queda en DIRECTORIO_RESPALDO: el plan se recalcula
dentro de la transacción y el respaldo se escribe de una vez (archivo temporal y `os.replace`) antes de
confirmarla, marcado `aplicado` con los ids creados. `--revertir` deja todas las secciones como estaban en el
respaldo, devuelve el `orden` de antes, saca las entradas nuevas de los roles y las desactiva (o les devuelve su
estado si ya existían); avisa de las entradas que alguien puso en el menú después y que quedarían fuera.
Correrlo DESPUÉS de `scripts/unificar_menu_bandeja.py`, `scripts/unificar_menu_publicaciones.py` y
`scripts/unificar_menu_contactos.py` (buscan las secciones por etapa); si hay que deshacer varios, revierte en
orden inverso al de aplicación. Reemplaza a `scripts/reagrupar_menu_etapas.py`. Ver .ai/docs/perfiles.md §8.
"""
import json
import os
import sys
from datetime import datetime

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'
URL_PUBLICACIONES = '/publicaciones/'
VISTA_CONTENIDO = 'publicacionesUnificadasView'


def _url(texto):
    return (texto or '').strip().lower()


def orden_aprobado():
    """{url: orden} de las secciones de cliente de `seed_modulos.SECCIONES` (la estructura aprobada)."""
    from seguridad.management.commands.seed_modulos import SECCIONES
    from seguridad.perfiles import SECCION_ADMINISTRATIVA
    return {_url(url): orden for seccion in SECCIONES if seccion['nombre'] != SECCION_ADMINISTRATIVA
            for url, _nombre, orden in seccion['modulos']}


def calcular_plan(modulos, secciones, roles, ordenes=None):
    """Plan puro a partir de una foto de la base (ver `foto()`).

    modulos: {id: {'url', 'nombre', 'status', 'orden'}}
    secciones: [{'id', 'nombre', 'icono', 'prioridad', 'status', 'modulos': [ids]}]
    roles: [{'id', 'grupo', 'modulos': [ids]}]
    ordenes: {url: orden} de la estructura aprobada (por defecto, `orden_aprobado()`)
    """
    from seguridad import etapas
    from seguridad.perfiles import PANTALLAS_SOLO_ADMINISTRATIVAS, SECCION_ADMINISTRATIVA
    ordenes = orden_aprobado() if ordenes is None else ordenes
    activas = [s for s in secciones if s['status']]
    en_menu, de = [], {}
    for seccion in activas:
        for pk in seccion['modulos']:
            if pk in modulos and modulos[pk]['status']:
                if pk not in de:
                    en_menu.append(pk)
                    de[pk] = []
                de[pk].append(seccion['nombre'])
    de_plataforma = [modulos[pk]['url'] for pk in en_menu if SECCION_ADMINISTRATIVA in de[pk]]
    rutas = tuple(sorted({_url(u) for u in (*PANTALLAS_SOLO_ADMINISTRATIVAS, *de_plataforma)} - {'', '/'}))
    destino, sin_regla = {}, []
    for pk in en_menu:
        seccion = etapas.seccion_de_url(modulos[pk]['url'], rutas)
        if seccion is None:
            sin_regla.append({'id': pk, 'nombre': modulos[pk]['nombre'], 'url': modulos[pk]['url']})
        else:
            destino[pk] = seccion

    publicaciones = {pk for pk in en_menu if _url(modulos[pk]['url']) == URL_PUBLICACIONES}
    con_publicaciones = [r for r in roles if publicaciones & set(r['modulos'])]
    nuevas = []
    for url, nombre, orden in (etapas.ENTRADAS_CONTENIDO if publicaciones else ()):
        existentes = sorted((not modulos[pk]['status'], pk) for pk in modulos if _url(modulos[pk]['url']) == url)
        pk = existentes[0][1] if existentes else None
        nuevas.append({
            'url': url, 'nombre': modulos[pk]['nombre'] if pk else nombre, 'orden': orden,
            'previa': {'id': pk, 'status': modulos[pk]['status']} if pk else None,
            'en_menu': pk in de, 'seccion': etapas.seccion_de_url(url, rutas),
            'roles': [{'id': r['id'], 'grupo': r['grupo']} for r in con_publicaciones if pk is None or pk not in r['modulos']],
        })

    movimientos = [{'id': pk, 'nombre': modulos[pk]['nombre'], 'url': modulos[pk]['url'], 'de': de[pk], 'a': destino[pk]}
                   for pk in en_menu if pk in destino and de[pk] != [destino[pk]]]
    ordenados = [pk for pk in en_menu if pk in destino and destino[pk] != SECCION_ADMINISTRATIVA]
    ordenados += [n['previa']['id'] for n in nuevas if n['previa'] and not n['en_menu']]
    cambios_orden = [{'id': pk, 'nombre': modulos[pk]['nombre'], 'url': modulos[pk]['url'], 'antes': modulos[pk]['orden'],
                      'despues': ordenes[_url(modulos[pk]['url'])]}
                     for pk in ordenados if _url(modulos[pk]['url']) in ordenes
                     and modulos[pk]['orden'] != ordenes[_url(modulos[pk]['url'])]]

    plan_secciones, usadas = [], set()
    for posicion, nombre in enumerate(etapas.ORDEN, start=1):
        ids = [pk for pk in en_menu if destino.get(pk) == nombre]
        ids += [n['previa']['id'] for n in nuevas if n['previa'] and not n['en_menu'] and n['seccion'] == nombre]
        urls_nuevas = [n['url'] for n in nuevas if not n['previa'] and n['seccion'] == nombre]
        if not ids and not urls_nuevas:
            continue
        candidatas = sorted((not s['status'], s['id']) for s in secciones if s['nombre'] == nombre)
        actual = next(s for s in secciones if s['id'] == candidatas[0][1]) if candidatas else None
        ligados = {pk for pk in (actual['modulos'] if actual else ()) if pk in modulos and modulos[pk]['status']}
        plan_secciones.append({
            'id': actual['id'] if actual else None, 'nombre': nombre, 'icono': etapas.ICONOS[nombre],
            'prioridad': posicion * 10,
            'previa': {'icono': actual['icono'], 'prioridad': actual['prioridad'], 'status': actual['status']} if actual else None,
            'modulos': ids, 'nuevas': urls_nuevas,
            'agregar': [pk for pk in ids if pk not in ligados], 'quitar': sorted(ligados - set(ids)),
        })
        if actual:
            usadas.add(actual['id'])
    desactivar = [{'id': s['id'], 'nombre': s['nombre']} for s in activas if s['id'] not in usadas]
    secciones_cambian = any(
        s['previa'] != {'icono': s['icono'], 'prioridad': s['prioridad'], 'status': True} or s['agregar'] or s['quitar']
        or s['nuevas'] for s in plan_secciones)
    nuevas_cambian = any(not n['previa'] or not n['previa']['status'] or not n['en_menu'] or n['roles'] for n in nuevas)
    return {
        'secciones': plan_secciones, 'desactivar': desactivar, 'movimientos': movimientos, 'orden': cambios_orden,
        'nuevas': nuevas, 'sin_regla': sin_regla, 'quedan': {pk: destino[pk] for pk in en_menu if pk in destino},
        'publicaciones': bool(publicaciones),
        'sin_cambios': not (secciones_cambian or desactivar or cambios_orden or nuevas_cambian),
    }


def describir(plan, modulos, secciones):
    from seguridad.perfiles import SECCION_ADMINISTRATIVA
    activas = [s for s in secciones if s['status']]
    lineas = [f'MENÚ ACTUAL: {len(activas)} secciones activas']
    for s in sorted(activas, key=lambda s: (s['prioridad'] is None, s['prioridad'] or 0, s['id'])):
        nombres = [modulos[pk]['nombre'] for pk in s['modulos'] if pk in modulos and modulos[pk]['status']]
        lineas.append(f"  {s['nombre']} ({len(nombres)})")
    lineas.append(f"\nMENÚ PROPUESTO: {len(plan['secciones'])} secciones")
    nombres_nuevas = {n['url']: n['nombre'] for n in plan['nuevas']}
    for s in plan['secciones']:
        textos = [modulos[pk]['nombre'] for pk in s['modulos']] + [f'{nombres_nuevas[u]} (nueva)' for u in s['nuevas']]
        if s['nombre'] == SECCION_ADMINISTRATIVA:
            lineas.append('  -- rótulo "Administración" (solo perfil Administrador) --')
        lineas.append(f"  {s['nombre']} ({len(textos)}): " + ' | '.join(textos))
    lineas.append('\nMOVIMIENTOS (entrada: sección actual -> sección nueva)')
    lineas += [f"  {m['nombre']} ({m['url']}): {', '.join(m['de'])} -> {m['a']}" for m in plan['movimientos']] or ['  ninguno']
    movidos = {m['id'] for m in plan['movimientos']}
    quedan = {}
    for pk, seccion in plan['quedan'].items():
        if pk not in movidos:
            quedan[seccion] = quedan.get(seccion, 0) + 1
    if quedan:
        lineas.append('Se quedan en su sección: ' + ', '.join(f'{nombre} {total}' for nombre, total in quedan.items()))
    lineas.append('\nORDEN DENTRO DE LA SECCIÓN (el de la estructura aprobada)')
    lineas += [f"  {c['nombre']} ({c['url']}): {c['antes']} -> {c['despues']}" for c in plan['orden']] or ['  sin cambios']
    lineas.append('\nENTRADAS NUEVAS (copian el permiso de /publicaciones/: ningún rol gana acceso)')
    for n in plan['nuevas']:
        if not n['previa']:
            estado = 'se crea'
        elif not n['previa']['status']:
            estado = f"se reactiva el módulo {n['previa']['id']}"
        elif not n['en_menu']:
            estado = f"ya existe (módulo {n['previa']['id']}), se pone en el menú"
        else:
            estado = f"ya está en el menú (módulo {n['previa']['id']})"
        roles = ', '.join(r['grupo'] for r in n['roles']) or 'ninguno más'
        lineas.append(f"  {n['nombre']} ({n['url']}) -> {n['seccion']}; {estado}; roles que la reciben: {roles}")
    if not plan['nuevas']:
        lineas.append('  ninguna: /publicaciones/ no está activo en el menú' if not plan['publicaciones'] else '  ninguna')
    lineas.append('\nSECCIONES QUE SE DESACTIVAN (no se borran): '
                  + (', '.join(s['nombre'] for s in plan['desactivar']) or 'ninguna'))
    creadas = [s['nombre'] for s in plan['secciones'] if s['id'] is None]
    lineas.append('Secciones que se crean: ' + (', '.join(creadas) or 'ninguna'))
    if plan['sin_regla']:
        lineas.append('\nSIN REGLA (agrégalas en seguridad/etapas.py antes de aplicar):')
        lineas += [f"  {m['nombre']} ({m['url']})" for m in plan['sin_regla']]
    return lineas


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
    """True si Reels, Videos e Historias resuelven a la vista unificada: sin ella, las entradas darían 404."""
    from django.urls import Resolver404, resolve
    from seguridad.etapas import ENTRADAS_CONTENIDO
    try:
        return all(resolve(url).func.__name__ == VISTA_CONTENIDO for url, _nombre, _orden in ENTRADAS_CONTENIDO)
    except Resolver404:
        return False


def respaldo_de(secciones, plan):
    """Foto de todas las secciones (se restauran enteras) y lo necesario para deshacer módulos y roles."""
    return {
        'creado': datetime.now().isoformat(timespec='seconds'),
        'secciones': secciones,
        'orden': [{'id': c['id'], 'antes': c['antes']} for c in plan['orden']],
        'nuevas': [{'url': n['url'], 'previa': n['previa'], 'roles': [r['id'] for r in n['roles']]} for n in plan['nuevas']],
    }


def aplicar(plan):
    from django.db import transaction
    Modulo, ModuloGrupo, GroupModulo = _modelos()
    creados, secciones_creadas = {}, []
    with transaction.atomic():
        for cambio in plan['orden']:
            modulo = Modulo.objects.get(pk=cambio['id'])
            modulo.orden = cambio['despues']
            modulo.save()
        por_url = {}
        for nueva in plan['nuevas']:
            if nueva['previa']:
                modulo = Modulo.objects.get(pk=nueva['previa']['id'])
                if not modulo.status:
                    modulo.status = True
                    modulo.save()
            else:
                modulo = Modulo(url=nueva['url'], nombre=nueva['nombre'], orden=nueva['orden'])
                modulo.save()
                creados[nueva['url']] = modulo.id
            por_url[nueva['url']] = modulo
            for rol in nueva['roles']:
                GroupModulo.objects.get(pk=rol['id']).modulos.add(modulo)
        for seccion in plan['secciones']:
            if seccion['id']:
                grupo = ModuloGrupo.objects.get(pk=seccion['id'])
            else:
                grupo = ModuloGrupo(nombre=seccion['nombre'])
            grupo.icono, grupo.prioridad, grupo.status = seccion['icono'], seccion['prioridad'], True
            grupo.save()
            if not seccion['id']:
                secciones_creadas.append(grupo.id)
            if seccion['quitar']:
                grupo.modulos.remove(*seccion['quitar'])
            agregar = list(seccion['agregar']) + [por_url[url] for url in seccion['nuevas']]
            if agregar:
                grupo.modulos.add(*agregar)
        for seccion in plan['desactivar']:
            grupo = ModuloGrupo.objects.get(pk=seccion['id'])
            grupo.status = False
            grupo.save()
    return {'creados': creados, 'secciones_creadas': secciones_creadas}


def revertir(respaldo):
    """Deja las secciones como en el respaldo y deshace módulos nuevos, orden y roles. Devuelve avisos."""
    from django.db import transaction
    Modulo, ModuloGrupo, GroupModulo = _modelos()
    avisos = []
    with transaction.atomic():
        propios = set((respaldo.get('creados') or {}).values()) | {
            n['previa']['id'] for n in respaldo['nuevas'] if n['previa']}
        existentes = set(Modulo.objects.values_list('id', flat=True))
        en_respaldo = {pk for dato in respaldo['secciones'] if dato['status'] for pk in dato['modulos']}
        en_menu = set(ModuloGrupo.modulos.through.objects.filter(
            modulogrupo__status=True, modulo__status=True).values_list('modulo_id', flat=True))
        for pk in sorted(en_menu - en_respaldo - propios):
            modulo = Modulo.objects.get(pk=pk)
            avisos.append(f'{modulo.nombre} ({modulo.url}) entró al menú después del respaldo y queda fuera: '
                          f'ponla a mano en su sección.')
        restauradas = []
        for dato in respaldo['secciones']:
            grupo = ModuloGrupo.objects.filter(pk=dato['id']).first() or ModuloGrupo(pk=dato['id'])
            grupo.nombre, grupo.icono = dato['nombre'], dato['icono']
            grupo.prioridad, grupo.status = dato['prioridad'], dato['status']
            grupo.save()
            grupo.modulos.set([pk for pk in dato['modulos'] if pk in existentes])
            restauradas.append(grupo.id)
        for pk in respaldo.get('secciones_creadas') or ():
            grupo = ModuloGrupo.objects.filter(pk=pk).exclude(pk__in=restauradas).first()
            if grupo and grupo.status:
                grupo.status = False
                grupo.save()
        for cambio in respaldo['orden']:
            modulo = Modulo.objects.filter(pk=cambio['id']).first()
            if modulo and modulo.orden != cambio['antes']:
                modulo.orden = cambio['antes']
                modulo.save()
        for nueva in respaldo['nuevas']:
            pk = nueva['previa']['id'] if nueva['previa'] else (respaldo.get('creados') or {}).get(nueva['url'])
            modulo = Modulo.objects.filter(pk=pk).first() if pk else None
            if modulo is None:
                avisos.append(f"No se encontró el módulo de {nueva['url']}: revisa a mano los roles.")
                continue
            for gm in GroupModulo.objects.filter(pk__in=nueva['roles']):
                gm.modulos.remove(modulo)
            estado = nueva['previa']['status'] if nueva['previa'] else False
            if modulo.status != estado:
                modulo.status = estado
                modulo.save()
    return avisos


def main(argv):
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            print('Falta la ruta del respaldo: --revertir /home/fastchat/respaldos/menu/menu_por_tipo_respaldo_<fecha>.json')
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
    print('\n'.join(describir(plan, modulos, secciones)))
    if '--aplicar' not in argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    if plan['sin_regla']:
        print('\nNo se aplicó: hay entradas sin regla.')
        return 2
    if plan['sin_cambios']:
        print('\nNada que aplicar: el menú ya está por tipo.')
        return 0
    if plan['nuevas'] and not rutas_desplegadas():
        print('\nNo se aplicó: Reels, Videos o Historias no resuelven a la vista unificada. Despliega primero el código.')
        return 2
    from django.db import transaction
    os.makedirs(DIRECTORIO_RESPALDO, exist_ok=True)
    ruta = os.path.join(DIRECTORIO_RESPALDO, f'menu_por_tipo_respaldo_{datetime.now():%Y%m%d_%H%M%S}.json')
    with transaction.atomic():
        modulos, secciones, roles = foto()
        plan = calcular_plan(modulos, secciones, roles)
        if plan['sin_regla'] or plan['sin_cambios']:
            print('\nNo se aplicó: el menú cambió mientras tanto; vuelve a correr la vista previa.')
            return 2
        respaldo = {**respaldo_de(secciones, plan), 'aplicado': False}
        _escribir(ruta, respaldo)
        respaldo.update(aplicar(plan), aplicado=True)
        _escribir(ruta, respaldo)
    print(f'\nAPLICADO. Respaldo: {ruta}\nRevertir: python scripts/reagrupar_menu_por_tipo.py --revertir {ruta}')
    return 0


def _escribir(ruta, datos):
    """Escribe el respaldo de una vez (archivo temporal y `os.replace`): nunca queda a medias."""
    temporal = f'{ruta}.tmp'
    with open(temporal, 'w', encoding='utf-8') as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=1)
    os.replace(temporal, ruta)


def _preparar_django():
    sys.path.insert(0, PROYECTO)
    os.chdir(PROYECTO)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


if __name__ == '__main__':
    _preparar_django()
    sys.exit(main(sys.argv[1:]))
