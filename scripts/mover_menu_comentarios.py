"""Pasa "Comentarios" (/comentarios/) a la sección del menú donde está "Publicaciones" (Mensajes y publicaciones desde
el 2026-12-05). Por defecto solo muestra el plan; no escribe nada.

Pedido del dueño (2026-11-28): la lista de comentarios "debería estar en el grupo de Publicaciones". La regla ya está
en el código (`seguridad.etapas.SECCIONES_MENU` y `seed_modulos`); este script la lleva al menú guardado en la base.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/mover_menu_comentarios.py                       plan, no escribe
  python scripts/mover_menu_comentarios.py --aplicar             respalda a JSON y aplica
  python scripts/mover_menu_comentarios.py --revertir RESPALDO   deja la entrada como estaba

Qué toca, y nada más:
- Secciones del menú (`ModuloGrupo`): saca el `Modulo` /comentarios/ de las secciones donde esté y lo pone en la
  sección activa donde está "Publicaciones" (/publicaciones/); si ninguna la tiene, en la sección activa llamada
  Mensajes y publicaciones. Sin ninguna de las dos, no aplica.
- `Modulo.orden` de /comentarios/: queda en 8, la última de Mensajes y publicaciones, después de Publicaciones (4) y de
  Reels, Videos e Historias (2026-12-05).
No toca permisos (`GroupModulo`): quien abría Comentarios lo sigue abriendo y nadie gana acceso. No crea, renombra ni
desactiva nada: si /comentarios/ no existe o está inactivo, no aplica (lo crea `scripts/unificar_menu_bandeja.py`). Las
pantallas de comentarios por red y las reglas de comentarios no se mueven.
El respaldo va a DIRECTORIO_RESPALDO (se crea si no existe); se escribe antes de tocar nada y solo se marca aplicado
si la transacción terminó. Si la entrada ya está como debe, `--aplicar` avisa y no escribe nada (ni un respaldo
nuevo). `--revertir` devuelve la entrada a las secciones y al orden del respaldo. Despliega el código ANTES de
`--aplicar`. Ver .ai/docs/instagram_comentarios.md § Ventana "Publicación y comentarios".
"""
import json
import os
import sys
from datetime import datetime

URL = '/comentarios/'
URL_HERMANA = '/publicaciones/'
ORDEN = 8
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    """Estado actual y destino, sin escribir: dict con modulo, seccion (destino) y actuales (donde está hoy)."""
    from seguridad.etapas import MENSAJES_Y_PUBLICACIONES
    from seguridad.models import Modulo, ModuloGrupo
    modulo = Modulo.objects.filter(url=URL, status=True).order_by('id').first()
    secciones = ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id')
    seccion = (secciones.filter(modulos__url=URL_HERMANA, modulos__status=True).first()
               or secciones.filter(nombre=MENSAJES_Y_PUBLICACIONES).first())
    actuales = list(ModuloGrupo.objects.filter(modulos=modulo).order_by('prioridad', 'id')) if modulo else []
    return {'modulo': modulo, 'seccion': seccion, 'actuales': actuales}


def ya_aplicado(destino):
    """True si la entrada ya está solo en la sección destino y con su orden."""
    modulo, seccion = destino['modulo'], destino['seccion']
    if modulo is None or seccion is None:
        return False
    return [s.pk for s in destino['actuales']] == [seccion.pk] and modulo.orden == ORDEN


def mostrar(destino):
    modulo, seccion = destino['modulo'], destino['seccion']
    if modulo is None:
        print(f'Entrada: no hay un módulo activo con la URL {URL}. No se aplica.')
        return
    print(f'Entrada: "{modulo.nombre}" ({modulo.url}), id {modulo.id}, orden {modulo.orden}.')
    print('Hoy está en: ' + (', '.join(f'{s.nombre} (id {s.id})' for s in destino['actuales']) or 'ninguna sección') + '.')
    if seccion is None:
        print('Sección destino: NINGUNA (no hay una activa con Publicaciones ni llamada Mensajes y publicaciones). No se aplica.')
        return
    print(f'Sección destino: {seccion.nombre} (id {seccion.id}), la de Publicaciones.')
    if ya_aplicado(destino):
        print('Nada que hacer: ya está ahí, justo después de Publicaciones.')
        return
    salen = [s.nombre for s in destino['actuales'] if s.pk != seccion.pk]
    if salen:
        print('Esto es lo que pasará: sale de ' + ', '.join(salen) + f' y entra en {seccion.nombre}.')
    else:
        print(f'Esto es lo que pasará: entra en {seccion.nombre}.')
    if modulo.orden != ORDEN:
        print(f'Su orden pasa de {modulo.orden} a {ORDEN} (después de Publicaciones).')
    print('Los permisos de los roles no cambian.')


def _escribir(ruta, respaldo):
    temporal = f'{ruta}.tmp'
    with open(temporal, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)
    os.replace(temporal, ruta)


def ruta_respaldo(directorio=DIRECTORIO_RESPALDO):
    """Ruta nueva para el respaldo dentro de `directorio`, que se crea si no existe."""
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'menu_comentarios_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def aplicar(destino, directorio=DIRECTORIO_RESPALDO):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado (no
    escribe nada, tampoco un respaldo nuevo)."""
    from django.db import transaction
    modulo, seccion = destino['modulo'], destino['seccion']
    if modulo is None or seccion is None:
        raise SystemExit(f'No se aplicó: falta el módulo {URL} activo o la sección de Publicaciones.')
    if ya_aplicado(destino):
        return None
    respaldo = {
        'fecha': datetime.now().isoformat(timespec='seconds'),
        'modulo_id': modulo.id, 'url': modulo.url, 'orden': modulo.orden,
        'secciones': [s.pk for s in destino['actuales']], 'destino': seccion.pk, 'aplicado': False,
    }
    ruta = ruta_respaldo(directorio)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        for otra in destino['actuales']:
            if otra.pk != seccion.pk:
                otra.modulos.remove(modulo)
        seccion.modulos.add(modulo)
        if modulo.orden != ORDEN:
            modulo.orden = ORDEN
            modulo.save()
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    return ruta


def revertir(ruta):
    """Devuelve la entrada a las secciones y al orden que tenía antes de `aplicar`, según el respaldo."""
    from django.db import transaction
    from seguridad.models import Modulo, ModuloGrupo
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if not respaldo.get('aplicado'):
        print('Ese respaldo no llegó a aplicarse: no hay nada que revertir.')
        return False
    modulo = Modulo.objects.filter(pk=respaldo['modulo_id']).first()
    if modulo is None:
        print(f"No se encontró el módulo {respaldo.get('url')} (id {respaldo['modulo_id']}): no se revirtió nada.")
        return False
    with transaction.atomic():
        for seccion in ModuloGrupo.objects.filter(modulos=modulo).exclude(pk__in=respaldo['secciones']):
            seccion.modulos.remove(modulo)
        for seccion in ModuloGrupo.objects.filter(pk__in=respaldo['secciones']):
            seccion.modulos.add(modulo)
        if modulo.orden != respaldo['orden']:
            modulo.orden = respaldo['orden']
            modulo.save()
    return True


def main():
    preparar_django()
    if '--revertir' in sys.argv:
        posicion = sys.argv.index('--revertir') + 1
        if posicion >= len(sys.argv):
            print(f'Falta la ruta del respaldo: --revertir {DIRECTORIO_RESPALDO}/menu_comentarios_respaldo_<fecha>.json')
            return 2
        if revertir(sys.argv[posicion]):
            print(f'REVERTIDO desde {sys.argv[posicion]}.')
            return 0
        return 2
    destino = plan()
    mostrar(destino)
    if '--aplicar' not in sys.argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    ruta = aplicar(destino)
    if ruta is None:
        print('\nNo se escribió nada.')
        return 0
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/mover_menu_comentarios.py --revertir ' + ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main())
