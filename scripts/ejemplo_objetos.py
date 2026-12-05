"""Crea datos de ejemplo en "Objetos personalizados" (/objetos/) para que el dueño conozca el módulo. Por defecto
solo muestra lo que crearía; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/ejemplo_objetos.py --usuario NOMBRE                       vista previa, no escribe
  python scripts/ejemplo_objetos.py --usuario NOMBRE --aplicar             crea los ejemplos y guarda un JSON
  python scripts/ejemplo_objetos.py --revertir RESPALDO.json               borra lo que creó ese JSON, y nada más

Qué crea (en una transacción), para el usuario indicado, que es el alcance que usa el módulo (`objetos_visibles`:
cada usuario ve sus objetos; el superusuario ve todos):
- Dos tipos de objeto: "Pedido (ejemplo)" y "Vehículo (ejemplo)", con sus campos y 5 registros cada uno.
- Los datos son inventados: sin teléfonos, correos ni personas. Los clientes se llaman "Cliente de ejemplo N".
- Los registros NO se ligan a contactos: el módulo no tiene esa relación (solo liga registros entre sí, y aquí no
  se crea ninguna).
- Usa los modelos y las validaciones reales: `CampoPersonalizado.clean()` y `ObjetoPersonalizado.validar_datos()`.
- No dispara automatizaciones: mientras se crean los registros se desconecta la señal `registro_creado`, que si no
  activaría las reglas "Se creó un registro" de cualquier usuario (podrían enviar mensajes reales). Se reconecta al
  terminar.
- Idempotente: si el usuario ya tiene un objeto con alguno de esos nombres, avisa y no escribe nada.
- El JSON con los ids va a DIRECTORIO_RESPALDO (se crea si no existe). Se escribe dentro de la transacción y solo se
  marca aplicado si esta terminó.

Revertir borra solo los ids del JSON (registros, campos y objetos). Si alguien agregó después registros o campos a un
objeto de ejemplo, ese objeto se conserva con lo agregado.
"""
import argparse
import contextlib
import json
import os
import sys
from datetime import date, datetime, timedelta

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/objetos'
SUFIJO = '(ejemplo)'
UID_SENAL = 'automatizacion_registro_creado'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def _dias(n):
    return (date.today() + timedelta(days=n)).isoformat()


def ejemplos():
    """Definición de los objetos de ejemplo: nombres, campos y registros (valores como llegarían del formulario)."""
    return [
        {
            'singular': f'Pedido {SUFIJO}', 'plural': f'Pedidos {SUFIJO}', 'icono': 'fa fa-shopping-cart',
            'descripcion': 'Datos de ejemplo para conocer el módulo. Se pueden borrar sin problema.',
            'campos': [
                # etiqueta, tipo, requerido, en_listado, opciones
                ('Número de pedido', 'texto', True, True, None),
                ('Cliente', 'texto', True, True, None),
                ('Producto', 'seleccion', True, False, ['Camiseta', 'Taza', 'Cuaderno', 'Gorra']),
                ('Cantidad', 'numero', False, False, None),
                ('Total', 'decimal', False, True, None),
                ('Estado', 'seleccion', True, True, ['Nuevo', 'Pagado', 'Enviado', 'Entregado']),
                ('Fecha de entrega', 'fecha', False, False, None),
                ('Pagado', 'booleano', False, False, None),
                ('Notas', 'texto_largo', False, False, None),
            ],
            'registros': [
                {'numero_de_pedido': 'P-0001', 'cliente': 'Cliente de ejemplo 1', 'producto': 'Camiseta',
                 'cantidad': '12', 'total': '96.00', 'estado': 'Nuevo', 'fecha_de_entrega': _dias(7),
                 'pagado': False, 'notas': 'Pedido de ejemplo: estampado con el logo.'},
                {'numero_de_pedido': 'P-0002', 'cliente': 'Cliente de ejemplo 2', 'producto': 'Taza',
                 'cantidad': '30', 'total': '135,50', 'estado': 'Pagado', 'fecha_de_entrega': _dias(5),
                 'pagado': True, 'notas': ''},
                {'numero_de_pedido': 'P-0003', 'cliente': 'Cliente de ejemplo 3', 'producto': 'Cuaderno',
                 'cantidad': '50', 'total': '210.00', 'estado': 'Enviado', 'fecha_de_entrega': _dias(2),
                 'pagado': True, 'notas': 'Entrega en oficina.'},
                {'numero_de_pedido': 'P-0004', 'cliente': 'Cliente de ejemplo 4', 'producto': 'Gorra',
                 'cantidad': '8', 'total': '64.00', 'estado': 'Entregado', 'fecha_de_entrega': _dias(-3),
                 'pagado': True, 'notas': ''},
                {'numero_de_pedido': 'P-0005', 'cliente': 'Cliente de ejemplo 5', 'producto': 'Camiseta',
                 'cantidad': '4', 'total': '32.00', 'estado': 'Nuevo', 'fecha_de_entrega': _dias(10),
                 'pagado': False, 'notas': 'Pide factura con datos de ejemplo.'},
            ],
        },
        {
            'singular': f'Vehículo {SUFIJO}', 'plural': f'Vehículos {SUFIJO}', 'icono': 'fa fa-car',
            'descripcion': 'Datos de ejemplo para conocer el módulo. Se pueden borrar sin problema.',
            'campos': [
                ('Placa', 'texto', True, True, None),
                ('Marca', 'seleccion', True, True, ['Marca A', 'Marca B', 'Marca C']),
                ('Modelo', 'texto', True, True, None),
                ('Año', 'numero', False, False, None),
                ('Precio', 'decimal', False, True, None),
                ('Estado', 'seleccion', True, True, ['Disponible', 'Reservado', 'Vendido']),
                ('Extras', 'seleccion_multiple', False, False, ['Aire acondicionado', 'Cámara de reversa', 'Techo solar']),
                ('Ficha técnica', 'url', False, False, None),
            ],
            'registros': [
                {'placa': 'ZZZ-0001', 'marca': 'Marca A', 'modelo': 'Modelo Uno', 'ano': '2022',
                 'precio': '18500.00', 'estado': 'Disponible', 'extras': ['Aire acondicionado', 'Cámara de reversa'],
                 'ficha_tecnica': 'https://example.com/fichas/uno'},
                {'placa': 'ZZZ-0002', 'marca': 'Marca B', 'modelo': 'Modelo Dos', 'ano': '2020',
                 'precio': '14200.00', 'estado': 'Reservado', 'extras': ['Aire acondicionado'],
                 'ficha_tecnica': 'https://example.com/fichas/dos'},
                {'placa': 'ZZZ-0003', 'marca': 'Marca C', 'modelo': 'Modelo Tres', 'ano': '2023',
                 'precio': '26900.00', 'estado': 'Disponible', 'extras': ['Techo solar', 'Cámara de reversa'],
                 'ficha_tecnica': ''},
                {'placa': 'ZZZ-0004', 'marca': 'Marca A', 'modelo': 'Modelo Cuatro', 'ano': '2019',
                 'precio': '11800.00', 'estado': 'Vendido', 'extras': [], 'ficha_tecnica': ''},
                {'placa': 'ZZZ-0005', 'marca': 'Marca B', 'modelo': 'Modelo Cinco', 'ano': '2021',
                 'precio': '16750.50', 'estado': 'Disponible', 'extras': ['Aire acondicionado', 'Techo solar'],
                 'ficha_tecnica': 'https://example.com/fichas/cinco'},
            ],
        },
    ]


def construir_campos(objeto, definicion):
    """CampoPersonalizado sin guardar, igual que los arma la vista del diseñador (clave desde la etiqueta)."""
    from objetos.models import CampoPersonalizado, normalizar_clave
    campos = []
    for orden, (etiqueta, tipo, requerido, en_listado, opciones) in enumerate(definicion['campos']):
        campos.append(CampoPersonalizado(
            objeto=objeto, nombre=normalizar_clave(etiqueta), etiqueta=etiqueta, tipo=tipo, requerido=requerido,
            mostrar_en_listado=en_listado, opciones=opciones, orden=orden))
    return campos


def revisar(definicion):
    """Valida la definición sin escribir. Devuelve la lista de errores (vacía si todo está bien)."""
    from objetos.models import ObjetoPersonalizado
    errores = []
    objeto = ObjetoPersonalizado(nombre_singular=definicion['singular'], nombre_plural=definicion['plural'])
    campos = construir_campos(objeto, definicion)
    for campo in campos:
        try:
            campo.clean()
        except Exception as ex:
            errores.append(f'{definicion["plural"]} · campo {campo.etiqueta}: {ex}')
    for numero, crudos in enumerate(definicion['registros'], start=1):
        for campo in campos:
            _valor, error = campo.limpiar(crudos.get(campo.nombre))
            if error:
                errores.append(f'{definicion["plural"]} · registro {numero}: {error}')
    return errores


def usuario_de(nombre):
    from django.contrib.auth import get_user_model
    modelo = get_user_model()
    return modelo.objects.filter(**{modelo.USERNAME_FIELD: nombre}).first()


def existentes(usuario):
    """Objetos de ejemplo que el usuario ya tiene (activos)."""
    from objetos.models import ObjetoPersonalizado
    nombres = [d['singular'] for d in ejemplos()]
    return list(ObjetoPersonalizado.objects.filter(usuario=usuario, status=True, nombre_singular__in=nombres))


def mostrar(usuario, definiciones, ya):
    print(f'Usuario: id {usuario.pk}.')
    for definicion in definiciones:
        print(f'\nObjeto: {definicion["singular"]} / {definicion["plural"]}')
        print('  Campos: ' + ', '.join(f'{c[0]} ({c[1]})' for c in definicion['campos']))
        print(f'  Registros: {len(definicion["registros"])}')
    if ya:
        print('\nYa existen para este usuario: ' + ', '.join(o.nombre_singular for o in ya) + '.')


@contextlib.contextmanager
def sin_automatizaciones():
    """Desconecta la señal que emite `registro_creado` mientras se crean los ejemplos y la reconecta al salir."""
    from django.db.models.signals import post_save
    try:
        from automatizacion.signals import registro_creado
    except Exception:
        yield
        return
    post_save.disconnect(registro_creado, dispatch_uid=UID_SENAL)
    try:
        yield
    finally:
        post_save.connect(registro_creado, dispatch_uid=UID_SENAL)


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def ruta_respaldo(directorio=None):
    directorio = directorio or DIRECTORIO_RESPALDO
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'objetos_ejemplo_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def aplicar(usuario, directorio=None):
    """Crea los ejemplos en una transacción. Devuelve la ruta del JSON, o None si ya existían (no escribe nada)."""
    from django.db import transaction
    from objetos.models import ObjetoPersonalizado, RegistroPersonalizado, normalizar_clave
    from objetos.view_objetos import _slug_libre

    definiciones = ejemplos()
    errores = [e for d in definiciones for e in revisar(d)]
    if errores:
        raise SystemExit('No se aplicó: los datos de ejemplo no pasan la validación.\n' + '\n'.join(errores))
    if existentes(usuario):
        return None

    respaldo = {'fecha': datetime.now().isoformat(timespec='seconds'), 'usuario_id': usuario.pk,
                'objetos': [], 'campos': [], 'registros': [], 'aplicado': False}
    ruta = ruta_respaldo(directorio)
    try:
        with transaction.atomic(), sin_automatizaciones():
            for definicion in definiciones:
                objeto = ObjetoPersonalizado(
                    usuario=usuario, usuario_creacion=usuario, nombre_singular=definicion['singular'],
                    nombre_plural=definicion['plural'], icono=definicion['icono'], descripcion=definicion['descripcion'],
                    slug=_slug_libre(normalizar_clave(definicion['plural']).replace('_', '-')))
                objeto.full_clean(exclude=['usuario_creacion', 'usuario_modificacion'])
                objeto.save()
                respaldo['objetos'].append(objeto.pk)
                for campo in construir_campos(objeto, definicion):
                    campo.usuario_creacion = usuario
                    campo.full_clean(exclude=['usuario_creacion', 'usuario_modificacion'])
                    campo.save()
                    respaldo['campos'].append(campo.pk)
                for numero, crudos in enumerate(definicion['registros'], start=1):
                    limpios, errores_registro = objeto.validar_datos(crudos)
                    if errores_registro:
                        raise ValueError(f'{definicion["plural"]} · registro {numero}: {errores_registro}')
                    registro = RegistroPersonalizado(objeto=objeto, datos=limpios, usuario_creacion=usuario)
                    registro.save()
                    respaldo['registros'].append(registro.pk)
            _escribir(ruta, respaldo)
    except BaseException:
        if os.path.exists(ruta):
            os.remove(ruta)
        raise
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    return ruta


def revertir(ruta):
    """Borra exactamente lo que creó `aplicar` según el JSON. Devuelve un dict con los conteos, o None si el JSON no
    llegó a aplicarse."""
    from django.db import transaction
    from objetos.models import CampoPersonalizado, ObjetoPersonalizado, RegistroPersonalizado
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if not respaldo.get('aplicado'):
        return None
    ids_objetos = respaldo['objetos']
    resultado = {'registros': 0, 'campos': 0, 'objetos': 0, 'objetos_conservados': 0}
    with transaction.atomic():
        objetos = ObjetoPersonalizado.objects.filter(
            pk__in=ids_objetos, usuario_id=respaldo['usuario_id'], nombre_singular__endswith=SUFIJO)
        validos = list(objetos.values_list('pk', flat=True))
        registros = RegistroPersonalizado.objects.filter(pk__in=respaldo['registros'], objeto_id__in=validos)
        resultado['registros'] = registros.count()
        registros.delete()
        campos = CampoPersonalizado.objects.filter(pk__in=respaldo['campos'], objeto_id__in=validos)
        resultado['campos'] = campos.count()
        campos.delete()
        for objeto in objetos:
            if objeto.registros.exists() or objeto.campos.exists():
                resultado['objetos_conservados'] += 1
                continue
            objeto.delete()
            resultado['objetos'] += 1
    return resultado


def main(argv=None):
    parser = argparse.ArgumentParser(description='Datos de ejemplo para Objetos personalizados.')
    parser.add_argument('--usuario', help='username dueño de los ejemplos')
    parser.add_argument('--aplicar', action='store_true', help='crea los ejemplos (sin esto, solo vista previa)')
    parser.add_argument('--revertir', metavar='JSON', help='borra lo creado según ese respaldo')
    args = parser.parse_args(argv)
    if args.revertir and (args.aplicar or args.usuario):
        parser.error('--revertir no se combina con --usuario ni --aplicar.')
    if not args.revertir and not args.usuario:
        parser.error('Falta --usuario.')

    preparar_django()
    if args.revertir:
        resultado = revertir(args.revertir)
        if resultado is None:
            print('Ese respaldo no llegó a aplicarse: no hay nada que revertir.')
            return
        print(f'REVERTIDO: {resultado["registros"]} registros, {resultado["campos"]} campos y '
              f'{resultado["objetos"]} objetos borrados.')
        if resultado['objetos_conservados']:
            print(f'Se conservaron {resultado["objetos_conservados"]} objetos que ya tenían registros o campos agregados después.')
        return

    usuario = usuario_de(args.usuario)
    if usuario is None:
        raise SystemExit('No existe ese usuario.')
    definiciones = ejemplos()
    errores = [e for d in definiciones for e in revisar(d)]
    if errores:
        raise SystemExit('Los datos de ejemplo no pasan la validación:\n' + '\n'.join(errores))
    ya = existentes(usuario)
    mostrar(usuario, definiciones, ya)
    if not args.aplicar:
        print('\nModo vista previa: no se escribió nada. Para crear: --aplicar')
        return
    ruta = aplicar(usuario)
    if ruta is None:
        print('\nNada que hacer: los ejemplos ya existen para este usuario. No se escribió nada.')
        return
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print(f'Revertir: python scripts/ejemplo_objetos.py --revertir {ruta}')


if __name__ == '__main__':
    main()
