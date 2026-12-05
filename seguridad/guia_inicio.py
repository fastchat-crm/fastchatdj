"""Guía "Pon en marcha tu espacio" y redes próximas del inicio original (`templates/seguridad/index.html`).

Los pasos y su estado salen de `funciones_inicio_v2.guia_puesta_en_marcha` con lo que ya leyó
`redes_inicio.preparar_inicio` (sesiones del equipo y pantallas que el usuario puede abrir: solo se
ofrecen esos pasos). Aquí se agrega lo que pinta `templates/seguridad/_guia_inicio.html`: color del
icono, insignia de estado y frase de avance. Si algo falla, el inicio sale igual, sin la guía, y el
error queda en el log.
"""
import logging

from django.db import transaction

logger = logging.getLogger(__name__)

COLOR_DE_PASO = {
    'canal': 'ic-blue',
    'marca': 'ic-rose',
    'asistente': 'ic-purple',
    'contactos': 'ic-amber',
    'difusion': 'ic-blue',
    'equipo': 'ic-rose',
}
COLOR_HECHO = 'guia-icono-hecho'
ICONO_HECHO = 'fa fa-check'
INSIGNIA_DE_ESTADO = {
    'hecho': {'texto': 'Listo', 'clase': 'guia-insignia-lista'},
    'en_curso': {'texto': 'En curso', 'clase': 'estado-pendiente'},
}


def _pasos_en_texto(total, uno, varios):
    return uno if total == 1 else varios.format(total=total)


def frase_de_avance(guia):
    """Una frase según el avance: sin empezar, a medio camino (con lo siguiente) o completa."""
    total, hechos = guia['total'], guia['hechos']
    if guia['completa']:
        return f"Completaste {_pasos_en_texto(total, 'el paso', 'los {total} pasos')}: tu espacio está en marcha."
    if not hechos:
        return (f"Sigue {_pasos_en_texto(total, 'este paso', 'estos {total} pasos')} y deja tu espacio listo "
                'para recibir, responder y difundir tus mensajes.')
    return f"Llevas {hechos} de {total}. Lo siguiente es {guia['siguiente']['en_frase']}."


def _explicacion(paso):
    """Para qué sirve el paso, salvo si ya está hecho o si un pendiente trae su propio aviso (lo que va antes)."""
    if paso['hecho'] or (paso['estado'] == 'pendiente' and paso['detalle']):
        return ''
    return paso['para_que']


def presentar_guia(guia):
    """Agrega a cada paso su color, icono, insignia y explicación, y a la guía su frase. Sin pasos no hay guía."""
    if not guia or not guia['total']:
        return None
    for paso in guia['pasos']:
        paso['color'] = COLOR_HECHO if paso['hecho'] else COLOR_DE_PASO.get(paso['clave'], 'ic-blue')
        paso['icono_visible'] = ICONO_HECHO if paso['hecho'] else paso['icono']
        paso['insignia'] = INSIGNIA_DE_ESTADO.get(paso['estado'])
        paso['explicacion'] = _explicacion(paso)
    guia['frase'] = frase_de_avance(guia)
    return guia


def guia_del_inicio(preparado, confi):
    """La guía lista para pintar, o None si no hay datos, si el usuario no puede abrir ningún paso o si
    algo falla.

    `preparado` es el de `redes_inicio.preparar_inicio`. La única consulta propia (qué tiene ya el
    equipo) corre en un punto de guardado: si falla, la transacción de la petición sigue usable.
    """
    if not preparado:
        return None
    try:
        from seguridad.funciones_inicio_v2 import guia_puesta_en_marcha
        with transaction.atomic():
            guia = guia_puesta_en_marcha(preparado['usuario'], preparado['sesiones'], preparado['permitidas'], confi)
    except Exception:
        logger.exception('No se pudo armar la guía de puesta en marcha del inicio')
        return None
    return presentar_guia(guia)
