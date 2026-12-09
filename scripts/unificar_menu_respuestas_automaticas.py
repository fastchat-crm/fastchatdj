"""OBSOLETO (lote integrar_permisos_red, 2026-12-08): se niega a correr (`OBSOLETO`, al final).

Deja en el menú una sola entrada "Respuestas automáticas" (`/respuestas-automaticas/`) en lugar de las reglas de comentarios por red.

Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/unificar_menu_respuestas_automaticas.py                       plan (no escribe)
  python scripts/unificar_menu_respuestas_automaticas.py --aplicar             respalda a JSON y aplica
  python scripts/unificar_menu_respuestas_automaticas.py --revertir RESPALDO   deshace lo que aplicó ese respaldo

Al aplicar, en una sola transacción:
  1. Crea (o reactiva) el módulo `/respuestas-automaticas/` "Respuestas automáticas".
  2. Permisos: cada rol (GroupModulo) con al menos una pantalla de reglas de comentarios por red activa
     (`/instagram/reglas-comentarios/`, `/facebook/reglas-comentarios/`) recibe `/respuestas-automaticas/`. Nadie gana ni pierde acceso:
     las pantallas por red siguen en el rol, y la vista unificada solo muestra y deja editar las reglas de las redes cuya pantalla por
     red tiene el rol (un rol con solo Facebook no ve ni toca Instagram).
  3. Menú: saca las pantallas por red de toda sección activa y pone la entrada en la sección que ya la tenga o, si ninguna, en la que
     más pantallas por red tenía (con el menú por etapas, "Mensajes"). Si ninguna tiene, usa "Mensajes" y, si no existe, la crea.
  No desactiva ni quita de los roles las pantallas por red.
Correrlo dos veces no cambia nada la segunda vez. El código nuevo debe estar desplegado ANTES de `--aplicar`: la comprobación de rutas usa
el código en disco. El respaldo queda en DIRECTORIO_RESPALDO, escrito de una vez (archivo temporal y `os.replace`) antes de confirmar la
transacción, y `--revertir` deshace solo lo suyo: quita la entrada de los roles y secciones donde la puso, devuelve las pantallas por red a sus
secciones y deja la entrada con el estado de antes. Es independiente de `unificar_menu_publicaciones.py` y `unificar_menu_bandeja.py`; si hay
que deshacer varios, revierte en orden inverso. Ver .ai/docs/instagram_comentarios.md § Respuestas automáticas unificadas.
"""
import json
import os
import sys
from datetime import datetime

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'
SECCION_POR_DEFECTO = ('Mensajes', 'fa fa-comments', 10)
SECCIONES_DESTINO = ('Mensajes',)
ENTRADA = ('/respuestas-automaticas/', 'Respuestas automáticas', 3)
ANTERIORES = ('/instagram/reglas-comentarios/', '/facebook/reglas-comentarios/')
VISTA = 'respuestasAutomaticasView'


def es_anterior(url):
    return (url or '').strip().lower() in ANTERIORES


def calcular_plan(modulos, secciones, roles):
    """Plan puro a partir de una foto de la base (ver `foto()`).

    modulos: {id: {'url', 'nombre', 'status', 'orden'}}
    secciones: [{'id', 'nombre', 'icono', 'prioridad', 'status', 'modulos': [ids]}]
    roles: [{'id', 'grupo', 'modulos': [ids]}]
    """
    url, nombre, orden = ENTRADA
    candidatos = sorted((not datos['status'], pk) for pk, datos in modulos.items()
                        if (datos['url'] or '').strip().lower() == url)
    pk_entrada = candidatos[0][1] if candidatos else None
    entrada = {
        'url': url, 'nombre': nombre, 'orden': orden,
        'previa': None if pk_entrada is None else {
            'id': pk_entrada, **{k: modulos[pk_entrada][k] for k in ('status', 'nombre', 'orden')}},
    }
    anteriores = {pk for pk, datos in modulos.items() if es_anterior(datos['url'])}
    activas_por_red = {pk for pk in anteriores if modulos[pk]['status']}

    plan_roles = []
    for rol in roles:
        por_red = sum(1 for pk in rol['modulos'] if pk in activas_por_red)
        ya = pk_entrada is not None and pk_entrada in rol['modulos']
        plan_roles.append({'id': rol['id'], 'grupo': rol['grupo'], 'por_red': por_red, 'recibe': bool(por_red) and not ya})

    activas = [s for s in secciones if s['status']]
    con_anteriores = [s for s in activas if any(pk in anteriores for pk in s['modulos'])]
    con_entrada = [s for s in activas if pk_entrada is not None and pk_entrada in s['modulos']]
    if con_entrada:
        destino = con_entrada[0]
    elif con_anteriores:
        destino = max(con_anteriores, key=lambda s: (sum(1 for pk in s['modulos'] if pk in anteriores),
                                                      -(s['prioridad'] or 0), -s['id']))
    else:
        destino = next((s for nombre_seccion in SECCIONES_DESTINO for s in activas if s['nombre'] == nombre_seccion), None)
    plan_secciones = []
    for seccion in con_anteriores + ([destino] if destino and destino not in con_anteriores else []):
        plan_secciones.append({
            'id': seccion['id'], 'nombre': seccion['nombre'], 'status_previo': seccion['status'], 'creada': False,
            'quitar': [pk for pk in seccion['modulos'] if pk in anteriores],
            'agregar': seccion is destino and seccion not in con_entrada,
            'otras': [pk for pk in seccion['modulos'] if pk not in anteriores and pk != pk_entrada],
            'destino': seccion is destino,
        })
    if destino is None:
        plan_secciones.append({
            'id': None, 'nombre': SECCION_POR_DEFECTO[0], 'status_previo': None, 'creada': True,
            'quitar': [], 'agregar': True, 'otras': [], 'destino': True,
        })
    sin_cambios = (
        bool(entrada['previa'] and entrada['previa']['status'])
        and not any(r['recibe'] for r in plan_roles)
        and not any(s['quitar'] or s['agregar'] for s in plan_secciones)
    )
    return {'entrada': entrada, 'roles': plan_roles, 'secciones': plan_secciones, 'sin_cambios': sin_cambios}


def describir(plan, modulos):
    """Líneas de texto del plan, para imprimir."""
    nombre = lambda pk: f"{modulos[pk]['nombre']} ({modulos[pk]['url']})" if pk in modulos else str(pk)
    entrada, previa = plan['entrada'], plan['entrada']['previa']
    estado = 'se crea' if not previa else ('ya existe' if previa['status'] else 'existe inactiva: se reactiva')
    lineas = ['ENTRADA NUEVA', f"  {entrada['nombre']} {entrada['url']}: {estado}",
              '\nPERMISOS POR ROL (las pantallas por red se conservan)']
    for rol in plan['roles']:
        if not rol['por_red']:
            lineas.append(f"  {rol['grupo']}: sin pantallas de reglas de comentarios por red, no cambia")
        else:
            recibe = 'Respuestas automáticas' if rol['recibe'] else 'nada (ya la tiene)'
            lineas.append(f"  {rol['grupo']}: tenía {rol['por_red']} de reglas de comentarios por red -> recibe {recibe}")
    lineas.append('\nMENÚ')
    for seccion in plan['secciones']:
        if seccion['creada']:
            lineas.append(f"  Sección \"{seccion['nombre']}\" (se crea): Respuestas automáticas")
            continue
        lineas.append(f"  Sección \"{seccion['nombre']}\": se quitan {len(seccion['quitar'])} entradas por red")
        for pk in seccion['quitar']:
            lineas.append(f"      - {nombre(pk)}")
        if seccion['destino']:
            lineas.append('      queda: Respuestas automáticas' + (f" | {len(seccion['otras'])} entradas más" if seccion['otras'] else ''))
            for pk in seccion['otras']:
                lineas.append(f"      = sigue: {nombre(pk)}")
    lineas.append('\nLa entrada nueva solo abre la vista unificada: dentro, cada red (ver y editar) pide su pantalla por red, '
                  'así que un rol con solo Facebook sigue sin ver ni tocar Instagram.')
    lineas.append('Reinicia el servicio ANTES de --aplicar (la comprobación de rutas usa el código en disco).')
    if plan['sin_cambios']:
        lineas.append('\nNada que aplicar: el menú ya tiene la entrada unificada.')
    return lineas


def respaldo_de(plan):
    """Lo necesario para deshacer solo lo que este script cambia (no pisa cambios posteriores)."""
    return {
        'creado': datetime.now().isoformat(timespec='seconds'),
        'entrada': {'url': plan['entrada']['url'], 'previa': plan['entrada']['previa']},
        'roles': [{'id': r['id'], 'grupo': r['grupo']} for r in plan['roles'] if r['recibe']],
        'secciones': [{'id': s['id'], 'nombre': s['nombre'], 'status_previo': s['status_previo'], 'creada': s['creada'],
                       'quitados': s['quitar'], 'agregada': s['agregar']}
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
    """True si el código de la vista unificada ya está desplegado: sin él, la entrada daría 404."""
    from django.urls import Resolver404, resolve
    try:
        from whatsapp import view_respuestas_automaticas
        return resolve(ENTRADA[0]).func is getattr(view_respuestas_automaticas, VISTA)
    except Resolver404:
        return False


def aplicar(plan):
    from django.db import transaction
    Modulo, ModuloGrupo, GroupModulo = _modelos()
    creada = None
    with transaction.atomic():
        entrada, previa = plan['entrada'], plan['entrada']['previa']
        modulo = Modulo.objects.get(pk=previa['id']) if previa else Modulo(url=entrada['url'])
        if not previa:
            modulo.nombre, modulo.orden = entrada['nombre'], entrada['orden']
        modulo.status = True
        modulo.save()
        for rol in plan['roles']:
            if rol['recibe']:
                GroupModulo.objects.get(pk=rol['id']).modulos.add(modulo)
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
                grupo.modulos.add(modulo)
            if seccion['destino'] and not grupo.status:
                grupo.status = True
                grupo.save()
    return {'seccion_creada': creada, 'entrada_id': modulo.id}


def revertir(respaldo):
    """Deshace solo lo que agregó o quitó el `--aplicar` de ese respaldo. Devuelve avisos."""
    from django.db import transaction
    Modulo, ModuloGrupo, GroupModulo = _modelos()
    avisos = []
    with transaction.atomic():
        entrada = respaldo['entrada']
        modulo = Modulo.objects.filter(pk=respaldo.get('entrada_id')).first() if respaldo.get('entrada_id') else None
        if modulo is None:
            avisos.append(f"No se encontró la entrada {entrada['url']}: revisa a mano los roles y las secciones.")
        for rol in respaldo['roles']:
            gm = GroupModulo.objects.filter(pk=rol['id']).first()
            if gm and modulo:
                gm.modulos.remove(modulo)
        for seccion in respaldo['secciones']:
            pk = respaldo.get('seccion_creada') if seccion['creada'] else seccion['id']
            grupo = ModuloGrupo.objects.filter(pk=pk).first() if pk else None
            if not grupo:
                avisos.append(f"No se encontró la sección {seccion['nombre']}: revísala a mano.")
                continue
            if seccion['agregada'] and modulo:
                grupo.modulos.remove(modulo)
            existentes = list(Modulo.objects.filter(pk__in=seccion['quitados']).values_list('id', flat=True))
            if existentes:
                grupo.modulos.add(*existentes)
                if not grupo.status:
                    avisos.append(f"La sección {grupo.nombre} está inactiva: sus pantallas por red volvieron a ella, "
                                  f"pero no se verán en el menú hasta reactivarla.")
            if seccion['creada'] and grupo.status:
                if grupo.modulos.values_list('id', flat=True):
                    avisos.append(f"La sección {grupo.nombre} que creó el script tiene entradas nuevas: no se desactivó.")
                else:
                    grupo.status = False
                    grupo.save()
        if modulo:
            previa = entrada['previa']
            modulo.status = False if previa is None else previa['status']
            modulo.save()
    return avisos


def main(argv):
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            print('Falta la ruta del respaldo: --revertir /home/fastchat/respaldos/menu/menu_respuestas_automaticas_respaldo_<fecha>.json')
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
        print('\nNo se aplicó: /respuestas-automaticas/ no resuelve a la vista unificada. Despliega primero el código.')
        return 2
    from django.db import transaction
    os.makedirs(DIRECTORIO_RESPALDO, exist_ok=True)
    ruta = os.path.join(DIRECTORIO_RESPALDO, f'menu_respuestas_automaticas_respaldo_{datetime.now():%Y%m%d_%H%M%S}.json')
    with transaction.atomic():
        plan = calcular_plan(*foto())
        if plan['sin_cambios']:
            print('\nNada que aplicar: el menú ya tiene la entrada unificada.')
            return 0
        respaldo = {**respaldo_de(plan), 'aplicado': False}
        _escribir(ruta, respaldo)
        respaldo.update(aplicar(plan), aplicado=True)
        _escribir(ruta, respaldo)
    print(f'\nAPLICADO. Respaldo: {ruta}\nRevertir: python scripts/unificar_menu_respuestas_automaticas.py --revertir {ruta}')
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


OBSOLETO = ('OBSOLETO desde el lote integrar_permisos_red (2026-12-08): este script trabaja con las URLs por red de antes, '
            'que ya no existen como módulo. Las llaves de cada red las maneja scripts/integrar_permisos_red.py y se '
            'asignan en Roles › URLs › «Redes que ve este rol». No se cambió nada.')

if __name__ == '__main__':
    sys.exit(OBSOLETO)
