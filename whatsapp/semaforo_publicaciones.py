"""Semáforo de las piezas del planificador (`/publicaciones/planificador/`): reglas puras, sin consultas a la base.

Recibe la pieza y sus destinos ya cargados y devuelve el mismo `Semaforo(color, frase, progreso, accion, url)` de
`whatsapp/semaforo_campanas.py`, pintado con sus clases `cs-*` (static/css/whatsapp/campanas_semaforo.css):
  borrador     gris      falta aprobar
  programada   verde     sale a su hora; amarillo si una cuenta no está conectada o la tarea la pospuso
  publicando   amarillo  la tarea la tomó o espera un reintento ("intento 2 de 3 a las 10:15")
  publicada    verde     todas sus redes salieron
  error        rojo      motivo legible y la acción que corresponde
`progreso` es el porcentaje de destinos publicados. Cada destino lleva además su propio color (`color_destino`).
Documentación: .ai/docs/planificador_contenido.md.
"""
from .semaforo_campanas import MESES, Semaforo

URL_CONEXIONES = '/whatsapp/sesiones/'
CODIGOS_CUENTA = ('cuenta_desconectada', 'sin_acceso', 'token_vencido')
COLOR_DESTINO = {'pendiente': 'gris', 'publicando': 'amarillo', 'publicada': 'verde', 'error': 'rojo', 'revisar': 'rojo',
                 'enviada': 'verde'}
NOMBRE_DESTINO = {'pendiente': 'Pendiente', 'publicando': 'Publicando', 'publicada': 'Publicada', 'error': 'Error',
                  'revisar': 'Revisar', 'enviada': 'Enviado a TikTok como borrador'}
COLOR_ESTADO = {'borrador': 'gris', 'programada': 'verde', 'publicando': 'amarillo', 'publicada': 'verde', 'error': 'rojo'}


def fecha_hora(valor):
    return f'{valor.day} {MESES[valor.month - 1]}, {valor:%H:%M}' if valor else ''


def color_destino(destino, pieza_estado):
    if destino.estado == 'pendiente' and pieza_estado in ('programada', 'publicando'):
        return 'amarillo' if destino.error_codigo else 'verde'
    return COLOR_DESTINO.get(destino.estado, 'gris')


def nombre_destino(destino, pieza_estado):
    if destino.estado == 'pendiente' and pieza_estado in ('programada', 'publicando'):
        return 'En espera' if destino.error_codigo else 'Programada'
    if destino.estado == 'pendiente' and pieza_estado == 'borrador':
        return 'Borrador'
    return NOMBRE_DESTINO.get(destino.estado, destino.estado)


def _progreso(destinos):
    if not destinos:
        return 0
    return int(round(100 * sum(1 for d in destinos if d.estado in ('publicada', 'enviada')) / len(destinos)))


def evaluar(pieza, destinos, ahora):
    """Semáforo de una pieza: color, frase del porqué, progreso (0-100), acción principal y su URL."""
    avance = _progreso(destinos)

    def resultado(color, frase, accion='', url=''):
        return Semaforo(color, frase, avance, accion, url)

    estado = pieza.estado
    if estado == 'borrador':
        return resultado('gris', 'Borrador: espera aprobación', 'Revisar y aprobar')
    if estado == 'publicada':
        if any(d.estado == 'enviada' for d in destinos):
            return resultado('verde', 'Enviado a TikTok como borrador: termínalo y publícalo desde la app de TikTok'
                             + ('' if all(d.estado == 'enviada' for d in destinos) else '; en las demás redes ya salió'))
        return resultado('verde', 'Publicada en todas sus redes', 'Ver publicación')
    if estado == 'error':
        motivo = (pieza.motivo_error or '').strip() or 'No se pudo publicar.'
        cuenta = any(d.error_codigo in CODIGOS_CUENTA for d in destinos if d.estado in ('error', 'revisar'))
        if cuenta:
            return resultado('rojo', motivo, 'Reconectar', URL_CONEXIONES)
        return resultado('rojo', motivo, 'Revisar y reintentar')
    en_espera = [d for d in destinos if d.estado == 'pendiente' and d.error_codigo]
    if estado == 'programada':
        if any(d.error_codigo in CODIGOS_CUENTA for d in en_espera):
            return resultado('amarillo', f'Programada para el {fecha_hora(pieza.programada_para)}, pero una cuenta no '
                                         f'está conectada', 'Reconectar', URL_CONEXIONES)
        if en_espera:
            return resultado('amarillo', (en_espera[0].error_detalle or 'En espera de un nuevo intento').strip())
        return resultado('verde', f'Programada para el {fecha_hora(pieza.programada_para)}')
    reintento = next((d for d in destinos if d.estado == 'pendiente' and d.intentos and d.proximo_intento), None)
    if reintento:
        return resultado('amarillo', f'Intento {reintento.intentos + 1} de {reintento.max_intentos} a las '
                                     f'{reintento.proximo_intento:%H:%M}')
    if en_espera:
        return resultado('amarillo', (en_espera[0].error_detalle or 'En espera de un nuevo intento').strip())
    return resultado('amarillo', 'Publicando')
