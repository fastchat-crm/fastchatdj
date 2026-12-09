"""OBSOLETO (lote integrar_permisos_red, 2026-12-08): se niega a correr (`OBSOLETO`, al final).

Da de alta en el menú y en los roles las pantallas de YouTube y LinkedIn. Por defecto solo muestra el plan.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado, DESPUÉS de aplicar la migración
whatsapp 0072 y de reiniciar el servicio con el código nuevo):
  python scripts/agregar_menu_linkedin_youtube.py                       plan, no escribe
  python scripts/agregar_menu_linkedin_youtube.py --aplicar             respalda a JSON y aplica
  python scripts/agregar_menu_linkedin_youtube.py --revertir RESPALDO   deja todo como estaba

Qué toca, y nada más (`Modulo`, `ModuloGrupo`, `GroupModulo`):
- `/youtube/sesiones/` y `/linkedin/sesiones/` ("Sesiones · YouTube", "Sesiones · LinkedIn"): en la sección
  del menú donde está "Sesiones · TikTok" (o la de Instagram, Facebook o WhatsApp) y para los roles que ya
  tienen alguna de esas pantallas de sesiones.
- `/youtube/publicaciones/`, `/linkedin/publicaciones/`, `/youtube/comentarios/` y `/linkedin/comentarios/`:
  sin sección (fuera del menú, como las pantallas por red de Instagram y Facebook: el menú muestra
  "Publicaciones" y "Comentarios" de la bandeja única), para los roles que ya tienen publicaciones o
  comentarios de otra red. Conceden la red en `/publicaciones/<red>/` y `/comentarios/<red>/`.
Los inicios de sesión `/<red>/oauth/...` no necesitan módulo: se evalúan con el permiso de `/<red>/sesiones/`.
No borra filas: revertir quita las entradas de las secciones y los roles y desactiva las que creó.
El respaldo va a DIRECTORIO_RESPALDO; se escribe antes de tocar nada y solo se marca aplicado si la
transacción terminó. Ver .ai/docs/linkedin_youtube.md.
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'
SESIONES = ('/tiktok/sesiones/', '/instagram/sesiones/', '/facebook/sesiones/', '/whatsapp/sesiones/')
PUBLICACIONES = ('/instagram/publicaciones/', '/facebook/publicaciones/', '/publicaciones/')
COMENTARIOS = ('/instagram/comentarios/', '/facebook/comentarios/', '/tiktok/comentarios/', '/comentarios/')
ENTRADAS = (
    ('/youtube/sesiones/', 'Sesiones · YouTube', 2, True, SESIONES),
    ('/linkedin/sesiones/', 'Sesiones · LinkedIn', 2, True, SESIONES),
    ('/youtube/publicaciones/', 'Publicaciones · YouTube', 9, False, PUBLICACIONES),
    ('/linkedin/publicaciones/', 'Publicaciones · LinkedIn', 9, False, PUBLICACIONES),
    ('/youtube/comentarios/', 'Comentarios · YouTube', 7, False, COMENTARIOS),
    ('/linkedin/comentarios/', 'Comentarios · LinkedIn', 7, False, COMENTARIOS),
)


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    """[{url, nombre, orden, modulo, seccion, roles}] sin escribir nada."""
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    destino = []
    for url, nombre, orden, en_menu, hermanas in ENTRADAS:
        seccion = None
        if en_menu:
            secciones = ModuloGrupo.objects.filter(status=True).order_by('prioridad', 'id')
            seccion = next((s for s in (secciones.filter(modulos__url=h, modulos__status=True).first() for h in hermanas)
                            if s is not None), None)
        roles = list(GroupModulo.objects.filter(modulos__url__in=hermanas, modulos__status=True)
                     .select_related('group').distinct().order_by('id'))
        destino.append({'url': url, 'nombre': nombre, 'orden': orden, 'en_menu': en_menu,
                        'modulo': Modulo.objects.filter(url=url).order_by('-status', 'id').first(),
                        'seccion': seccion, 'roles': roles})
    return destino


def mostrar(destino):
    for entrada in destino:
        modulo = entrada['modulo']
        estado = 'no existe: se crea' if modulo is None else (
            f'existe (id {modulo.id}){"" if modulo.status else ", inactiva: se reactiva"}')
        lugar = (f"sección {entrada['seccion'].nombre}" if entrada['seccion'] else
                 ('SIN sección (no hay una con otra pantalla de sesiones)' if entrada['en_menu'] else 'fuera del menú'))
        roles = ', '.join(rol.group.name for rol in entrada['roles']) or 'NINGUNO'
        print(f"{entrada['url']} \"{entrada['nombre']}\": {estado}; {lugar}; roles: {roles}.")


def _escribir(ruta, respaldo):
    temporal = ruta + '.tmp'
    with open(temporal, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)
    os.replace(temporal, ruta)


def ruta_respaldo(directorio=DIRECTORIO_RESPALDO):
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'menu_linkedin_youtube_respaldo_{datetime.now():%Y%m%d_%H%M%S}.json')


def aplicar(destino, directorio=DIRECTORIO_RESPALDO):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo."""
    from django.db import transaction
    from seguridad.models import Modulo
    respaldo = {'fecha': datetime.now().isoformat(timespec='seconds'), 'aplicado': False, 'entradas': []}
    for entrada in destino:
        modulo = entrada['modulo']
        respaldo['entradas'].append({
            'url': entrada['url'],
            'anterior': None if modulo is None else {'id': modulo.id, 'nombre': modulo.nombre, 'orden': modulo.orden,
                                                     'status': modulo.status},
            'secciones': [] if modulo is None else sorted(modulo.modulogrupo_set.values_list('id', flat=True)),
            'roles': [] if modulo is None else sorted(modulo.groupmodulo_set.values_list('id', flat=True)),
        })
    ruta = ruta_respaldo(directorio)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        for entrada, guardado in zip(destino, respaldo['entradas']):
            modulo = entrada['modulo'] or Modulo(url=entrada['url'], nombre=entrada['nombre'], orden=entrada['orden'])
            modulo.nombre, modulo.status = entrada['nombre'], True
            modulo.save()
            guardado['modulo_id'] = modulo.id
            if entrada['seccion'] is not None:
                for otra in modulo.modulogrupo_set.exclude(pk=entrada['seccion'].pk):
                    otra.modulos.remove(modulo)
                entrada['seccion'].modulos.add(modulo)
            for rol in entrada['roles']:
                rol.modulos.add(modulo)
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    return ruta


def revertir(ruta):
    """Deja cada entrada como estaba antes de `aplicar` según el respaldo."""
    from django.db import transaction
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if not respaldo.get('aplicado'):
        print('Ese respaldo no llegó a aplicarse: no hay nada que revertir.')
        return False
    with transaction.atomic():
        for guardado in respaldo['entradas']:
            modulo = Modulo.objects.get(pk=guardado['modulo_id'])
            for seccion in ModuloGrupo.objects.filter(modulos=modulo).exclude(pk__in=guardado['secciones']):
                seccion.modulos.remove(modulo)
            for rol in GroupModulo.objects.filter(modulos=modulo).exclude(pk__in=guardado['roles']):
                rol.modulos.remove(modulo)
            anterior = guardado['anterior']
            if anterior is None:
                modulo.status = False
            else:
                modulo.nombre, modulo.orden, modulo.status = anterior['nombre'], anterior['orden'], anterior['status']
            modulo.save()
    return True


def main():
    preparar_django()
    if '--revertir' in sys.argv:
        ruta = sys.argv[sys.argv.index('--revertir') + 1]
        if revertir(ruta):
            print(f'REVERTIDO desde {ruta}.')
        return
    destino = plan()
    mostrar(destino)
    if '--aplicar' not in sys.argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return
    ruta = aplicar(destino)
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/agregar_menu_linkedin_youtube.py --revertir ' + ruta)


OBSOLETO = ('OBSOLETO desde el lote integrar_permisos_red (2026-12-08): este script trabaja con las URLs por red de antes, '
            'que ya no existen como módulo. Las llaves de cada red las maneja scripts/integrar_permisos_red.py y se '
            'asignan en Roles › URLs › «Redes que ve este rol». No se cambió nada.')

if __name__ == '__main__':
    sys.exit(OBSOLETO)
