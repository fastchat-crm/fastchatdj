"""Reactiva los módulos que desactivó «Depurar URLs» (Módulos del sistema) en una corrida, leyendo su registro en
LogEntry («Depuro URL huerfana <nombre> (<url>)»). Por defecto solo muestra qué haría.

Motivo (2026-12-09): a las 14:26:10 «Depurar URLs» desactivó 48 módulos reales cuyas URLs no están en el diccionario
`<app>_urls` (Conversaciones, Comentarios, Publicaciones, Planificador, Respuestas automáticas, Contactos, las llaves
por red, Pauta con IA, Resultados…). El rol Cliente se quedó con 11 de sus 41 pantallas.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/reactivar_modulos_depurados.py --desde "2026-12-09 14:26:00" --hasta "2026-12-09 14:27:00"
  python scripts/reactivar_modulos_depurados.py --desde ... --hasta ... --aplicar
  python scripts/reactivar_modulos_depurados.py --revertir RESPALDO

Solo pone `status=True` en módulos inactivos cuya URL aparece en esos registros. No toca roles, secciones ni nombres.
"""
import json
import os
import re
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/modulos_depurados'
PREFIJO = 'Depuro URL huerfana '
URL_DEL_REGISTRO = re.compile(r'\((/[^()\s]*)\)\s*$')


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def urls_depuradas(desde, hasta):
    from django.contrib.admin.models import LogEntry
    urls = []
    for mensaje in LogEntry.objects.filter(action_time__gte=desde, action_time__lte=hasta,
                                           change_message__startswith=PREFIJO).values_list('change_message', flat=True):
        coincide = URL_DEL_REGISTRO.search(mensaje)
        if coincide and coincide.group(1) not in urls:
            urls.append(coincide.group(1))
    return urls


def a_reactivar(urls):
    from seguridad.models import Modulo
    return list(Modulo.objects.filter(url__in=urls, status=False).order_by('url'))


def aplicar(modulos, directorio=DIRECTORIO_RESPALDO):
    from seguridad.models import Modulo
    ids = [m.pk for m in modulos]
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'reactivar_modulos_{datetime.now():%Y%m%d_%H%M%S}.json')
    with open(ruta, 'w') as archivo:
        json.dump({'reactivados': ids}, archivo)
    os.chmod(ruta, 0o600)
    return ruta, Modulo.objects.filter(pk__in=ids, status=False).update(status=True, fecha_modificacion=datetime.now())


def revertir(ruta):
    from seguridad.models import Modulo
    with open(ruta) as archivo:
        ids = json.load(archivo).get('reactivados')
    if not isinstance(ids, list) or not all(isinstance(pk, int) for pk in ids):
        raise SystemExit('El respaldo no tiene el formato esperado: no se cambió nada.')
    return Modulo.objects.filter(pk__in=ids, status=True).update(status=False)


def valor(argv, opcion):
    if opcion not in argv or argv.index(opcion) + 1 >= len(argv):
        raise SystemExit(f'Falta {opcion}.')
    return argv[argv.index(opcion) + 1]


def main(argv):
    preparar_django()
    if '--revertir' in argv:
        print(f'Módulos desactivados de nuevo: {revertir(valor(argv, "--revertir"))}.')
        return
    desde = datetime.strptime(valor(argv, '--desde'), '%Y-%m-%d %H:%M:%S')
    hasta = datetime.strptime(valor(argv, '--hasta'), '%Y-%m-%d %H:%M:%S')
    urls = urls_depuradas(desde, hasta)
    modulos = a_reactivar(urls)
    print(f'URLs depuradas en ese lapso según el registro: {len(urls)}. Módulos inactivos a reactivar: {len(modulos)}.')
    for m in modulos:
        print(f'  [{m.pk}] {m.url}  «{m.nombre}»')
    sin_cambio = sorted(set(urls) - {m.url for m in modulos})
    if sin_cambio:
        print(f'Ya activos o sin módulo (no se tocan): {len(sin_cambio)}.')
        for url in sin_cambio:
            print(f'  {url}')
    if '--aplicar' not in argv:
        print('Vista previa: no se cambió nada. Para aplicarlo, agrega --aplicar.')
        return
    if not modulos:
        print('No había nada que cambiar.')
        return
    ruta, cambiados = aplicar(modulos)
    print(f'Listo: {cambiados} módulos reactivados. Respaldo: {ruta}')


if __name__ == '__main__':
    main(sys.argv[1:])
