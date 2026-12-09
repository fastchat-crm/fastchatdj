"""Carga en `area_geografica.Pais` todos los países con su prefijo telefónico, para que el selector «Número de WhatsApp»
del registro no ofrezca solo Ecuador. Pedido del dueño (2026-12-09): «registra todos los países y números».

La lista sale de `whatsapp/banderas.PAISES` (intl-tel-input 17.0.19 con nombres en español de CLDR, la misma que usan
los formularios y las banderas). Un país se reconoce por su código ISO (`Pais.codigo`) o por su nombre sin tildes.

- País que ya existe sin prefijo: se le pone el prefijo.
- País que ya existe con prefijo: no se toca (si es distinto, la vista previa lo avisa).
- País que no existe: se crea activo, con código ISO en mayúsculas, nombre, nombre sin tilde y prefijo.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/cargar_prefijos_paises.py                     muestra qué haría, no escribe
  python scripts/cargar_prefijos_paises.py --aplicar           guarda un respaldo JSON y carga
  python scripts/cargar_prefijos_paises.py --revertir RESPALDO quita los prefijos puestos y desactiva los países creados
"""
import json
import os
import sys
import unicodedata
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/prefijos_paises'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def sin_tildes(texto):
    texto = unicodedata.normalize('NFKD', texto or '')
    return ' '.join(''.join(c for c in texto if not unicodedata.combining(c)).lower().split())


def plan():
    """(poner_prefijo [(pais, prefijo)], crear [(iso, prefijo, nombre)], distintos [(pais, prefijo)])."""
    from area_geografica.models import Pais
    from whatsapp.banderas import PAISES
    existentes = list(Pais.objects.filter(status=True))
    por_codigo = {(p.codigo or '').strip().lower(): p for p in existentes if (p.codigo or '').strip()}
    por_nombre = {}
    for p in existentes:
        for nombre in (p.nombre, p.nombre_st):
            if nombre:
                por_nombre.setdefault(sin_tildes(nombre), p)
    poner, crear, distintos, usados = [], [], [], set()
    for iso, prefijo, nombre, _areas in PAISES:
        pais = por_codigo.get(iso) or por_nombre.get(sin_tildes(nombre))
        if pais is None:
            crear.append((iso, prefijo, nombre))
            continue
        if pais.pk in usados:
            continue
        usados.add(pais.pk)
        actual = ''.join(c for c in (pais.codigotelefono or '') if c.isdigit())
        if not actual:
            poner.append((pais, prefijo))
        elif actual != prefijo:
            distintos.append((pais, prefijo))
    return poner, crear, distintos


def aplicar(poner, crear, directorio=DIRECTORIO_RESPALDO):
    from django.db import transaction
    from area_geografica.models import Pais
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'prefijos_paises_{datetime.now():%Y%m%d_%H%M%S}.json')
    creados = []
    with transaction.atomic():
        for pais, prefijo in poner:
            Pais.objects.filter(pk=pais.pk).update(codigotelefono=prefijo)
        for iso, prefijo, nombre in crear:
            nuevo = Pais(codigo=iso.upper(), nombre=nombre, nombre_st=sin_tildes(nombre).title(), codigotelefono=prefijo)
            nuevo.save()
            creados.append(nuevo.pk)
    with open(ruta, 'w') as archivo:
        json.dump({'prefijo_puesto': [p.pk for p, _ in poner], 'creados': creados}, archivo)
    os.chmod(ruta, 0o600)
    return ruta, len(poner), len(creados)


def revertir(ruta):
    from area_geografica.models import Pais
    with open(ruta) as archivo:
        datos = json.load(archivo)
    puestos, creados = datos.get('prefijo_puesto'), datos.get('creados')
    if not isinstance(puestos, list) or not isinstance(creados, list):
        raise SystemExit('El respaldo no tiene el formato esperado: no se cambió nada.')
    quitados = Pais.objects.filter(pk__in=puestos).update(codigotelefono=None)
    desactivados = Pais.objects.filter(pk__in=creados).update(status=False)
    return quitados, desactivados


def main(argv):
    preparar_django()
    if '--revertir' in argv:
        posicion = argv.index('--revertir') + 1
        if posicion >= len(argv):
            raise SystemExit('Falta la ruta del respaldo después de --revertir.')
        quitados, desactivados = revertir(argv[posicion])
        print(f'Prefijos quitados: {quitados}. Países desactivados: {desactivados}.')
        return
    from area_geografica.models import Pais
    muestra = Pais.objects.filter(status=True).order_by('pk')[:5]
    print('Así se ven hoy algunos países de la tabla (codigo · nombre · prefijo):')
    for pais in muestra:
        print(f'  {pais.codigo} · {pais.nombre} · {pais.codigotelefono}')
    poner, crear, distintos = plan()
    print(f'Países que ya existen y reciben su prefijo: {len(poner)}.')
    for pais, prefijo in poner:
        print(f'  {pais.nombre} → +{prefijo}')
    print(f'Países nuevos que se crean: {len(crear)}.')
    for iso, prefijo, nombre in crear:
        print(f'  {iso.upper()} · {nombre} · +{prefijo}')
    if distintos:
        print(f'Países con un prefijo distinto al de la lista (no se tocan): {len(distintos)}.')
        for pais, prefijo in distintos:
            print(f'  {pais.nombre}: tiene {pais.codigotelefono}, la lista dice +{prefijo}')
    if '--aplicar' not in argv:
        print('Vista previa: no se cambió nada. Para aplicarlo, agrega --aplicar.')
        return
    if not poner and not crear:
        print('No había nada que cambiar.')
        return
    ruta, puestos, creados = aplicar(poner, crear)
    print(f'Listo: {puestos} prefijos puestos y {creados} países creados. Respaldo: {ruta}')


if __name__ == '__main__':
    main(sys.argv[1:])
