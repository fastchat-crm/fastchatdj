"""Separa Plataforma en las diez secciones del perfil Administrador. Por defecto solo muestra el plan; no escribe nada.

Lote secciones_admin_2 (2026-12-08, decisión del dueño: "secciones reales en la BD"; diseño en
staging_diseno/propuestas/secciones_admin_bd.md §5). Con el código del lote, el menú del Administrador sale de las
secciones con perfil Administrador. Este script crea esas secciones con los nombres, iconos y prioridades (81-90) de la
semilla (`seed_modulos.SECCIONES`), les pasa las pantallas de Plataforma, ajusta el `orden` de las que lo necesitan para
que el menú quede idéntico y desactiva Plataforma (no la borra).

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/separar_plataforma.py                         plan (no escribe)
  python scripts/separar_plataforma.py --aplicar [--foto FOTO] respalda a JSON, aplica y compara con la foto
  python scripts/separar_plataforma.py --revertir RESPALDO      vuelve a Plataforma

Antes de escribir comprueba que cada pantalla de Plataforma tenga sección en la semilla, que ninguna esté en otra
sección activa, que toda URL de destino esté cubierta por el piso de seguridad (`PANTALLAS_SOLO_ADMINISTRATIVAS`) y que
no exista una sección de Cliente con el nombre de una de Administrador (una de Administrador con ese nombre se reutiliza).
Al aplicar, en una sola transacción: crea las secciones, pasa las pantallas, ajusta el orden y desactiva Plataforma;
después arma con el código nuevo el menú de cada Administrador y lo que ve cada usuario en el perfil Cliente
(`scripts/foto_menu_admin.py`) y lo compara con la foto tomada con el código del lote 1 (la última de
/home/fastchat/respaldos/menu/ o la de `--foto`). Si hay cualquier diferencia, la muestra y deshace la transacción.
Correrlo dos veces no cambia nada la segunda vez. Despliega el código del lote y reinicia ANTES de `--aplicar`.
`--revertir` borra las secciones que creó, reactiva Plataforma con sus pantallas y devuelve el `orden` de antes, y
compara el menú con la foto tomada justo antes de aplicar (si no coincide, deshace la vuelta atrás). El respaldo se marca
`aplicado` dentro de la transacción, antes de confirmarla: `--revertir` sirve aunque el proceso se corte justo después.
Dentro de la transacción el plan se vuelve a calcular con las secciones bloqueadas; si cambió, no se aplica nada.
No toca permisos por rol (GroupModulo) ni URL.
"""
import glob
import json
import os
import sys
from datetime import datetime

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRECTORIO_RESPALDO = os.environ.get('FASTCHAT_RESPALDOS_MENU') or '/home/fastchat/respaldos/menu'


class FotoDistinta(Exception):
    def __init__(self, diferencias):
        super().__init__('El menú no coincide con la foto')
        self.diferencias = diferencias


def _url(texto):
    return (texto or '').strip().lower()


def secciones_de_semilla():
    from seguridad.management.commands.seed_modulos import SECCIONES
    from seguridad.perfiles import ADMINISTRATIVO
    return [s for s in SECCIONES if s.get('perfil') == ADMINISTRATIVO]


def calcular_plan(modulos, secciones, semilla=None):
    """Plan puro sobre una foto de la base (`seguridad.arbol_modulos.foto()`, con `perfil`)."""
    from seguridad.management.commands.seed_modulos import seccion_de_semilla
    from seguridad.perfiles import ADMINISTRATIVO, PANTALLAS_SOLO_ADMINISTRATIVAS, SECCION_ADMINISTRATIVA, es_ruta_administrativa
    semilla = secciones_de_semilla() if semilla is None else semilla
    plataformas = [s for s in secciones if s['status'] and s['nombre'] == SECCION_ADMINISTRATIVA]
    plan = {'plataforma': None, 'secciones': [], 'destinos': [], 'ordenes': [], 'problemas': [], 'quedan': [],
            'sin_cambios': not plataformas}
    if not plataformas:
        return plan
    if len(plataformas) > 1:
        plan['problemas'].append(f'Hay {len(plataformas)} secciones activas llamadas {SECCION_ADMINISTRATIVA}: '
                                 'deja una sola antes de aplicar.')
        return plan
    plataforma = plataformas[0]
    plan['plataforma'] = {'id': plataforma['id'], 'nombre': plataforma['nombre'], 'modulos': list(plataforma['modulos'])}
    nombres = {s['nombre'] for s in semilla}
    activas = [s for s in secciones if s['status'] and s['id'] != plataforma['id']]
    existentes = {}
    for seccion in activas:
        if seccion['nombre'] in nombres:
            if seccion.get('perfil') != ADMINISTRATIVO:
                plan['problemas'].append(f"Ya existe una sección de Cliente llamada «{seccion['nombre']}» (id "
                                         f"{seccion['id']}): cámbiale el nombre o el perfil antes de aplicar.")
            existentes.setdefault(seccion['nombre'], seccion)
    por_seccion = {s['nombre']: [] for s in semilla}
    for pk in plataforma['modulos']:
        datos = modulos.get(pk)
        if datos is None:
            continue
        seccion = seccion_de_semilla(datos['url'])
        if seccion is None or seccion['nombre'] not in por_seccion:
            if datos['status']:
                plan['problemas'].append(f"{datos['nombre']} ({datos['url']}) no tiene sección de Administrador en la "
                                         "semilla (seed_modulos.SECCIONES): agrégala antes de aplicar.")
            else:
                plan['quedan'].append({'id': pk, 'nombre': datos['nombre'], 'url': datos['url']})
            continue
        otras = [s['nombre'] for s in activas if pk in s['modulos'] and existentes.get(s['nombre']) is not s]
        if otras:
            plan['problemas'].append(f"{datos['nombre']} ({datos['url']}) está también en {', '.join(otras)}: su orden es "
                                     'del módulo y cambiarlo movería esa otra sección. Sácala de ahí antes de aplicar.')
        if datos['status'] and not es_ruta_administrativa(datos['url'], PANTALLAS_SOLO_ADMINISTRATIVAS):
            plan['problemas'].append(f"{datos['nombre']} ({datos['url']}) no está en el piso de seguridad "
                                     '(perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS): agrégala al piso antes de aplicar.')
        orden = next((o for url, _n, o in seccion['modulos'] if _url(url) == _url(datos['url'])), datos['orden'])
        destino = {'id': pk, 'nombre': datos['nombre'], 'url': datos['url'], 'seccion': seccion['nombre'],
                   'orden_antes': datos['orden'], 'orden_despues': orden}
        plan['destinos'].append(destino)
        por_seccion[seccion['nombre']].append(pk)
        if orden != datos['orden']:
            plan['ordenes'].append(destino)
    for seccion in semilla:
        ids = por_seccion[seccion['nombre']]
        if not ids:
            continue
        actual = existentes.get(seccion['nombre'])
        plan['secciones'].append({'id': actual['id'] if actual else None, 'nombre': seccion['nombre'],
                                  'icono': seccion['icono'], 'prioridad': seccion['prioridad'], 'modulos': ids})
    return plan


def describir(plan):
    if plan['sin_cambios']:
        return ['No hay una sección Plataforma activa: no hay nada que separar (ya se aplicó o la base es nueva).']
    lineas = ['SECCIONES DEL PERFIL ADMINISTRADOR (perfil administrativo)']
    for s in plan['secciones']:
        estado = f"ya existe (id {s['id']}), se reutiliza" if s['id'] else 'se crea'
        lineas.append(f"  [{s['prioridad']}] {s['nombre']} ({s['icono']}): {estado}; {len(s['modulos'])} pantalla(s)")
    lineas.append('\nPANTALLAS (de Plataforma -> a la sección nueva), en el orden del menú')
    posicion = {s['nombre']: i for i, s in enumerate(plan['secciones'])}
    for d in sorted(plan['destinos'], key=lambda d: (posicion.get(d['seccion'], 99), d['orden_despues'], d['id'])):
        lineas.append(f"  {d['nombre']} ({d['url']}): Plataforma -> {d['seccion']}")
    lineas.append('\nORDEN DENTRO DE LA SECCIÓN (Modulo.orden, para que el menú quede igual)')
    lineas += [f"  {d['nombre']} ({d['url']}): {d['orden_antes']} -> {d['orden_despues']}" for d in plan['ordenes']] \
        or ['  sin cambios']
    for q in plan['quedan']:
        lineas.append(f"  Se queda en Plataforma (inactiva, sin sección en la semilla): {q['nombre']} ({q['url']})")
    if plan['plataforma']:
        lineas.append(f"\nPlataforma (id {plan['plataforma']['id']}) se desactiva: no se borra.")
    for problema in plan['problemas']:
        lineas.append(f'NO SE PUEDE APLICAR: {problema}')
    lineas.append('No se tocan los permisos por rol (GroupModulo) ni las URL.')
    return lineas


def ultima_foto():
    fotos = sorted(glob.glob(os.path.join(DIRECTORIO_RESPALDO, 'foto_menu_*.json')), key=os.path.getmtime)
    return fotos[-1] if fotos else None


def _limpiar_cache():
    from django.core.cache import cache
    from seguridad.perfiles import CLAVE_CACHE_RUTAS
    cache.delete(CLAVE_CACHE_RUTAS)


def aplicar(plan):
    """Escribe el plan (dentro de la transacción de quien llama). Devuelve los ids de las secciones creadas."""
    from seguridad.models import Modulo, ModuloGrupo
    from seguridad.perfiles import ADMINISTRATIVO
    creadas = []
    for seccion in plan['secciones']:
        if seccion['id']:
            grupo = ModuloGrupo.objects.get(pk=seccion['id'])
        else:
            grupo = ModuloGrupo(nombre=seccion['nombre'], icono=seccion['icono'], prioridad=seccion['prioridad'],
                                perfil=ADMINISTRATIVO)
            grupo.save()
            creadas.append(grupo.id)
        grupo.modulos.add(*seccion['modulos'])
    for destino in plan['ordenes']:
        modulo = Modulo.objects.get(pk=destino['id'])
        modulo.orden = destino['orden_despues']
        modulo.save()
    plataforma = ModuloGrupo.objects.get(pk=plan['plataforma']['id'])
    plataforma.modulos.remove(*[d['id'] for d in plan['destinos']])
    plataforma.status = False
    plataforma.save()
    _limpiar_cache()
    return creadas


class PlanCambiado(Exception):
    """La base cambió entre la vista previa y la transacción: no se aplica nada."""


def _clave_del_plan(plan):
    return json.dumps({k: plan[k] for k in ('plataforma', 'secciones', 'destinos', 'ordenes', 'problemas', 'quedan')},
                      sort_keys=True)


def aplicar_y_comparar(plan, foto_antes, ruta_respaldo=None, respaldo=None):
    """Aplica en una transacción y la deshace (FotoDistinta) si el menú no queda igual a `foto_antes`.

    Dentro de la transacción bloquea Plataforma y las secciones (`select_for_update`) y vuelve a calcular el plan: si no
    es el de la vista previa, no aplica nada (PlanCambiado). Con `ruta_respaldo`, escribe el respaldo marcado `aplicado`
    con los ids creados antes de confirmar, así `--revertir` sirve aunque el proceso se corte justo después."""
    from django.db import transaction

    from scripts import foto_menu_admin
    from seguridad.arbol_modulos import foto
    from seguridad.models import ModuloGrupo
    try:
        with transaction.atomic():
            list(ModuloGrupo.objects.select_for_update().filter(status=True).values_list('id', flat=True))
            if _clave_del_plan(calcular_plan(*foto())) != _clave_del_plan(plan):
                raise PlanCambiado()
            creadas = aplicar(plan)
            diferencias = foto_menu_admin.comparar(foto_antes, foto_menu_admin.foto())
            if diferencias:
                raise FotoDistinta(diferencias)
            if ruta_respaldo:
                _escribir(ruta_respaldo, {**(respaldo or {}), 'aplicado': True, 'secciones_creadas': creadas})
    finally:
        _limpiar_cache()
    return creadas


def revertir(respaldo):
    """Borra las secciones creadas, reactiva Plataforma con sus pantallas y devuelve el orden, en una transacción. Si el
    respaldo trae la foto del menú tomada justo antes de aplicar (`foto_previa`), compara con ella y deshace la vuelta
    atrás (FotoDistinta) si el menú no queda igual. Devuelve avisos."""
    from django.db import transaction

    from scripts import foto_menu_admin
    from seguridad.models import Modulo, ModuloGrupo
    avisos = []
    existentes = set(Modulo.objects.values_list('id', flat=True))
    de_plataforma = set(respaldo['plataforma']['modulos'])
    try:
        with transaction.atomic():
            for grupo in ModuloGrupo.objects.filter(pk__in=respaldo.get('secciones_creadas') or ()):
                for modulo in grupo.modulos.exclude(pk__in=de_plataforma):
                    avisos.append(f'{modulo.nombre} ({modulo.url}) se agregó a {grupo.nombre} después de aplicar y queda '
                                  'fuera del menú: ponla a mano en su sección.')
                grupo.delete()
            for seccion in respaldo['secciones']:
                if seccion['id'] and seccion['id'] not in (respaldo.get('secciones_creadas') or ()):
                    grupo = ModuloGrupo.objects.filter(pk=seccion['id']).first()
                    if grupo:
                        grupo.modulos.remove(*[pk for pk in seccion['modulos'] if pk not in seccion.get('previos', ())])
            plataforma = ModuloGrupo.objects.get(pk=respaldo['plataforma']['id'])
            plataforma.status = True
            plataforma.save()
            plataforma.modulos.set([pk for pk in de_plataforma if pk in existentes])
            for cambio in respaldo['ordenes']:
                modulo = Modulo.objects.filter(pk=cambio['id']).first()
                if modulo and modulo.orden != cambio['orden_antes']:
                    modulo.orden = cambio['orden_antes']
                    modulo.save()
            if respaldo.get('foto_previa') and not avisos:
                _limpiar_cache()
                diferencias = foto_menu_admin.comparar(respaldo['foto_previa'], foto_menu_admin.foto())
                if diferencias:
                    raise FotoDistinta(diferencias)
    finally:
        _limpiar_cache()
    return avisos


def _escribir(ruta, datos):
    """Escribe el respaldo de una vez (archivo temporal y `os.replace`): nunca queda a medias."""
    temporal = f'{ruta}.tmp'
    with open(temporal, 'w', encoding='utf-8') as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=1)
    os.replace(temporal, ruta)


def _valor(argv, opcion):
    if opcion not in argv:
        return None
    posicion = argv.index(opcion) + 1
    if posicion >= len(argv):
        raise SystemExit(f'Falta el valor de {opcion}.')
    return argv[posicion]


def main(argv):
    from seguridad.arbol_modulos import foto
    if '--revertir' in argv:
        ruta = _valor(argv, '--revertir')
        with open(ruta, encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        if not respaldo.get('aplicado'):
            print(f'{ruta} no corresponde a una aplicación terminada: no hay nada que revertir.')
            return 2
        try:
            avisos = revertir(respaldo)
        except FotoDistinta as error:
            print('NO SE REVIRTIÓ: el menú no quedaría igual al de antes de aplicar. Diferencias:')
            print('\n'.join(error.diferencias))
            print('Se deshizo la vuelta atrás: la base quedó como estaba.')
            return 1
        for aviso in avisos:
            print('AVISO: ' + aviso)
        comprobado = ' y el menú es igual al de antes de aplicar' if respaldo.get('foto_previa') and not avisos else ''
        print(f'REVERTIDO desde {ruta}: Plataforma activa de nuevo y las secciones creadas borradas{comprobado}.')
        return 0
    modulos, secciones = foto()
    plan = calcular_plan(modulos, secciones)
    print('\n'.join(describir(plan)))
    if '--aplicar' not in argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    if plan['sin_cambios']:
        return 0
    if plan['problemas']:
        print('\nNo se aplicó: corrige lo de arriba.')
        return 2
    ruta_foto = _valor(argv, '--foto') or ultima_foto()
    if not ruta_foto:
        print('\nNo se aplicó: falta la foto del menú. Tómala con el código del lote 1: python scripts/foto_menu_admin.py')
        return 2
    with open(ruta_foto, encoding='utf-8') as archivo:
        foto_antes = json.load(archivo)
    print(f'\nFoto de comparación: {ruta_foto} ({foto_antes.get("creado", "sin fecha")})')
    os.makedirs(DIRECTORIO_RESPALDO, exist_ok=True)
    ruta = os.path.join(DIRECTORIO_RESPALDO, f'separar_plataforma_respaldo_{datetime.now():%Y%m%d_%H%M%S}.json')
    respaldo = {
        'creado': datetime.now().isoformat(timespec='seconds'), 'foto': ruta_foto, 'aplicado': False,
        'plataforma': plan['plataforma'],
        'secciones': [{'id': s['id'], 'nombre': s['nombre'], 'modulos': s['modulos'],
                       'previos': [pk for x in secciones if x['id'] == s['id'] for pk in x['modulos']]}
                      for s in plan['secciones']],
        'ordenes': [{'id': d['id'], 'orden_antes': d['orden_antes'], 'orden_despues': d['orden_despues']}
                    for d in plan['ordenes']],
    }
    from scripts import foto_menu_admin
    # Foto con el código de ahora, justo antes de aplicar: `--revertir` comprueba que el menú vuelva a ser este.
    respaldo['foto_previa'] = foto_menu_admin.foto()
    _escribir(ruta, respaldo)
    try:
        aplicar_y_comparar(plan, foto_antes, ruta, respaldo)
    except FotoDistinta as error:
        print('\nNO SE APLICÓ: con las secciones nuevas el menú no queda igual a la foto. Diferencias:')
        print('\n'.join(error.diferencias))
        print('Se deshizo todo: la base quedó como estaba.')
        _escribir(ruta, {**respaldo, 'aplicado': False, 'motivo': 'el menú no coincidía con la foto; no se aplicó nada'})
        return 1
    except PlanCambiado:
        print('\nNO SE APLICÓ: el menú cambió mientras tanto (alguien editó secciones). Vuelve a correr la vista previa.')
        _escribir(ruta, {**respaldo, 'aplicado': False, 'motivo': 'el menú cambió entre la vista previa y la transacción'})
        return 2
    print(f'\nAPLICADO. El menú del Administrador y el perfil Cliente de cada usuario son iguales a la foto.\n'
          f'Respaldo: {ruta}\nRevertir: python scripts/separar_plataforma.py --revertir {ruta}')
    return 0


def _preparar_django():
    sys.path.insert(0, PROYECTO)
    os.chdir(PROYECTO)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


if __name__ == '__main__':
    _preparar_django()
    sys.exit(main(sys.argv[1:]))
