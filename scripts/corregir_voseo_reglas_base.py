"""Corrige el voseo de las reglas base de comentarios ya cargadas en la base. Por defecto solo muestra la vista previa.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/corregir_voseo_reglas_base.py                       vista previa, no escribe
  python scripts/corregir_voseo_reglas_base.py --aplicar             respalda a JSON y cambia los textos
  python scripts/corregir_voseo_reglas_base.py --revertir RESPALDO   devuelve los textos anteriores

Solo toca las reglas cuyo nombre es el de una regla base y cuyo campo sigue IGUAL al texto que sembró el sistema.
Si el cliente ya editó el texto, no se toca. No cambia palabras clave ni ninguna otra columna. Al revertir, solo
se devuelve el campo que todavía tiene el texto corregido. El texto nuevo es el de whatsapp/reglas_comentarios_base.py.
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/voseo_reglas_base'
COLUMNA = {'respuesta_publica': 'respuesta_publica', 'variantes': 'respuestas_publicas_extra', 'mensaje_dm': 'mensaje_dm'}

CAMBIOS = {
    'Pregunta por precio': {
        'mensaje_dm': (
            '¡Hola! Vi tu comentario sobre precios 👋\n\nContame qué te interesa y te paso el detalle al toque.',
            '¡Hola! Vi tu comentario sobre precios 👋\n\nCuéntame qué te interesa y te paso el detalle enseguida.'),
    },
    'Quiere agendar': {
        'variantes': (
            '¡Dale! Te mandamos un mensaje para agendar 🗓️\nRevisa tu DM, coordinamos por ahí 📩',
            '¡Claro! Te mandamos un mensaje para agendar 🗓️\nRevisa tu DM, coordinamos por ahí 📩'),
    },
    'Quiere comprar': {
        'mensaje_dm': (
            '¡Hola! Vi que te interesa 🙌\n\n¿Quieres que te ayude a concretarlo? Contame qué necesitas.',
            '¡Hola! Vi que te interesa 🙌\n\n¿Quieres que te ayude a concretarlo? Cuéntame qué necesitas.'),
    },
    'Pide información': {
        'mensaje_dm': (
            '¡Hola! Acá va la info que pediste 👇\n\nDecime qué te gustaría saber y te cuento todo.',
            '¡Hola! Aquí va la info que pediste 👇\n\nDime qué te gustaría saber y te cuento todo.'),
    },
    'Consulta disponibilidad': {
        'mensaje_dm': (
            '¡Hola! Sobre tu consulta de disponibilidad 👋\n\nDecime cuál te interesa y te confirmo si está.',
            '¡Hola! Sobre tu consulta de disponibilidad 👋\n\nDime cuál te interesa y te confirmo si está.'),
    },
    'Pregunta por envíos': {
        'mensaje_dm': (
            '¡Hola! Sobre los envíos 📦\n\nContame a qué zona sería y te digo tiempos y costo.',
            '¡Hola! Sobre los envíos 📦\n\nCuéntame a qué zona sería y te digo tiempos y costo.'),
    },
    'Reclamo o problema': {
        'mensaje_dm': (
            'Hola, vi tu comentario y quiero ayudarte 🙏\n\nContame qué pasó y lo resolvemos por acá.',
            'Hola, vi tu comentario y quiero ayudarte 🙏\n\nCuéntame qué pasó y lo resolvemos por aquí.'),
    },
}


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def plan():
    """[(id de la regla, nombre, columna, texto actual, texto nuevo, estado)] sin escribir nada.
    estado: 'cambiar' (igual al sembrado), 'ya_corregida' o 'editada' (el cliente la cambió)."""
    from whatsapp.models import ReglaComentario
    filas = []
    for nombre, campos in CAMBIOS.items():
        for regla in ReglaComentario.objects.filter(nombre=nombre, status=True).order_by('pk'):
            for campo, (antes, despues) in campos.items():
                columna = COLUMNA[campo]
                actual = getattr(regla, columna) or ''
                if actual.strip() == antes.strip():
                    estado = 'cambiar'
                elif actual.strip() == despues.strip():
                    estado = 'ya_corregida'
                else:
                    estado = 'editada'
                filas.append((regla.pk, nombre, columna, actual, despues, estado))
    return filas


def aplicar(directorio=DIRECTORIO_RESPALDO):
    from django.db import transaction
    from whatsapp.models import ReglaComentario
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'voseo_reglas_base_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')
    cambios = [{'id': pk, 'columna': columna, 'antes': actual, 'despues': despues}
               for pk, _nombre, columna, actual, despues, estado in plan() if estado == 'cambiar']
    if not cambios:
        return '', 0
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump({'fecha': datetime.now().isoformat(timespec='seconds'), 'cambios': cambios}, archivo,
                  ensure_ascii=False, indent=1)
        archivo.flush()
        os.fsync(archivo.fileno())
    with transaction.atomic():
        for cambio in cambios:
            ReglaComentario.objects.filter(pk=cambio['id']).update(**{cambio['columna']: cambio['despues']})
    return ruta, len(cambios)


def revertir(ruta):
    from django.db import transaction
    from whatsapp.models import ReglaComentario
    with open(ruta, encoding='utf-8') as archivo:
        cambios = json.load(archivo)['cambios']
    devueltos = 0
    with transaction.atomic():
        for cambio in cambios:
            regla = ReglaComentario.objects.filter(pk=cambio['id']).first()
            if regla is None or (getattr(regla, cambio['columna']) or '').strip() != cambio['despues'].strip():
                continue
            ReglaComentario.objects.filter(pk=cambio['id']).update(**{cambio['columna']: cambio['antes']})
            devueltos += 1
    return devueltos, len(cambios)


def main(argv):
    preparar_django()
    if '--revertir' in argv:
        indice = argv.index('--revertir')
        if indice + 1 >= len(argv):
            print('Falta la ruta del respaldo: --revertir RESPALDO')
            return 2
        devueltos, total = revertir(argv[indice + 1])
        print(f'Revertido: {devueltos} de {total} campos (los editados después se dejaron como están).')
        return 0
    filas = plan()
    conteo = {'cambiar': 0, 'ya_corregida': 0, 'editada': 0}
    for pk, nombre, columna, actual, despues, estado in filas:
        conteo[estado] += 1
        if estado == 'cambiar':
            print(f'[{pk}] {nombre} / {columna}')
            print(f'   antes:   {actual!r}')
            print(f'   después: {despues!r}')
    print(f"Se cambiarían {conteo['cambiar']} campos; {conteo['ya_corregida']} ya estaban corregidos; "
          f"{conteo['editada']} los editó el cliente y no se tocan.")
    if '--aplicar' in argv:
        ruta, cuantos = aplicar()
        print(f'Aplicado: {cuantos} campos.' + (f' Respaldo en {ruta}' if ruta else ' No hubo nada que cambiar.'))
    else:
        print('Vista previa: no se escribió nada. Usa --aplicar para cambiar.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
