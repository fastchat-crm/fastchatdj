"""Semáforo y estados de las campañas (/whatsapp/campanas/): reglas puras, sin consultas a la base.

Cada campaña recibe un color y una frase corta que dice POR QUÉ:
  verde    va bien
  amarillo requiere atención
  rojo     detenida o con errores
  gris     borrador, cancelada o finalizada sin problemas

Reglas, en este orden (la primera que aplica manda):
  cancelada                          gris
  borrador                           gris (la lista "listo para enviar" dice qué falta)
  error                              rojo
  completada                         rojo si > 25 % de los envíos falló, amarillo si > 10 %, gris si no
  pausada                            rojo si la sesión está pausada o caída, o la plantilla no está aprobada;
                                     amarillo si se pausó a mano
  programada                         rojo si la plantilla no está aprobada; amarillo si la sesión no está conectada
                                     o la hora ya pasó y no arrancó; verde si todo está en orden
  enviando                           rojo si > 25 % falló o la sesión no está conectada; amarillo si > 10 % falló;
                                     verde si no
El porcentaje de fallidos se calcula sobre los envíos ya procesados (enviados + fallidos) y solo cuando hay al menos
`MUESTRA_MINIMA` (10), para que un fallo suelto no pinte de rojo una campaña que recién arranca.
Documentación: .ai/docs/campanas_semaforo.md.
"""
from collections import namedtuple
from datetime import timedelta

UMBRAL_AMARILLO_PCT = 10
UMBRAL_ROJO_PCT = 25
MUESTRA_MINIMA = 10
TOLERANCIA_ARRANQUE_MIN = 15
COLORES = ('verde', 'amarillo', 'rojo', 'gris')
NOMBRES_COLOR = {'verde': 'Va bien', 'amarillo': 'Requiere atención', 'rojo': 'Detenida o con errores',
                 'gris': 'Borradores y finalizadas'}
MESES = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')
URL_SESIONES = '/whatsapp/sesiones/'
URL_PLANTILLAS = '/whatsapp/plantillas/'
URL_SEGMENTOS = '/whatsapp/segmentos/'
ACCIONES_AL_DETALLE = ('Ver detalle', 'Ver informe', 'Revisar errores', 'Revisar y enviar')

Semaforo = namedtuple('Semaforo', 'color frase progreso accion url')
Punto = namedtuple('Punto', 'clave color texto enlace enlace_texto')
Accion = namedtuple('Accion', 'clave texto url destacada')


def fecha_corta(valor):
    return f'{valor.day} {MESES[valor.month - 1]}' if valor else ''


def pct_fallidos(campana):
    """Porcentaje de fallidos sobre lo procesado, o None si aún no hay muestra suficiente."""
    procesados = (campana.total_enviados or 0) + (campana.total_fallidos or 0)
    if procesados < MUESTRA_MINIMA:
        return None
    return round(100 * (campana.total_fallidos or 0) / procesados)


def _nombre_canal(sesion):
    return {'instagram': 'Instagram', 'messenger': 'Messenger'}.get(getattr(sesion, 'proveedor', ''), 'WhatsApp')


def problema_de_sesion(campana):
    """None si la sesión puede enviar; si no, ('pausada' | 'caida', frase)."""
    sesion = campana.sesion
    canal = _nombre_canal(sesion)
    if not getattr(sesion, 'activo', True):
        return 'pausada', f'la cuenta de {canal} está pausada'
    if getattr(sesion, 'estado', 'conectado') != 'conectado':
        return 'caida', f'la cuenta de {canal} no está conectada'
    return None


def plantilla_no_aprobada(campana):
    plantilla = getattr(campana, 'plantilla', None)
    if plantilla is None or not campana.plantilla_id:
        return False
    return getattr(plantilla, 'estado_meta', 'APPROVED') != 'APPROVED'


def _progreso(campana):
    if not campana.total_objetivo:
        return 0
    return min(100, int(round(100 * ((campana.total_enviados or 0) + (campana.total_fallidos or 0)) / campana.total_objetivo)))


def evaluar(campana, ahora):
    """Semáforo de una campaña: color, frase del porqué, progreso (0-100) y la acción principal."""
    estado, avance = campana.estado, _progreso(campana)
    fallidos = pct_fallidos(campana)
    problema = problema_de_sesion(campana)

    def resultado(color, frase, accion, url=''):
        return Semaforo(color, frase, avance, accion, url)

    if estado == 'cancelada':
        return resultado('gris', 'Cancelada', 'Ver detalle')
    if estado == 'borrador':
        return resultado('gris', 'Borrador: aún no se ha enviado', 'Revisar y enviar')
    if estado == 'error':
        detalle = (campana.error_detalle or '').strip()
        frase = 'Con errores' + (f': {detalle[:80]}' if detalle else '')
        return resultado('rojo', frase, 'Revisar errores')
    if estado == 'completada':
        if fallidos is not None and fallidos > UMBRAL_ROJO_PCT:
            return resultado('rojo', f'Terminó con errores: {fallidos} % de envíos fallidos', 'Ver informe')
        if fallidos is not None and fallidos > UMBRAL_AMARILLO_PCT:
            return resultado('amarillo', f'Completada con {fallidos} % de envíos fallidos', 'Ver informe')
        return resultado('gris', f'Completada · {avance} %', 'Ver informe')
    if estado == 'pausada':
        if problema:
            return resultado('rojo', f'Pausada: {problema[1]}', 'Revisar cuenta', URL_SESIONES)
        if plantilla_no_aprobada(campana):
            return resultado('rojo', 'Pausada: la plantilla no está aprobada por Meta', 'Revisar plantilla', URL_PLANTILLAS)
        return resultado('amarillo', f'Pausada a mano · {avance} %', 'Reanudar')
    if estado == 'programada':
        if plantilla_no_aprobada(campana):
            return resultado('rojo', 'Plantilla rechazada por Meta' if campana.plantilla.estado_meta == 'REJECTED'
                             else 'La plantilla aún no está aprobada por Meta', 'Revisar plantilla', URL_PLANTILLAS)
        fecha = campana.programada_para
        if problema:
            sufijo = f' para el {fecha_corta(fecha)}' if fecha else ''
            return resultado('amarillo', f'Programada{sufijo}, pero {problema[1]}', 'Revisar cuenta', URL_SESIONES)
        if fecha and fecha < ahora - timedelta(minutes=TOLERANCIA_ARRANQUE_MIN):
            return resultado('amarillo', f'Debía salir el {fecha_corta(fecha)} y no ha arrancado', 'Ver detalle')
        return resultado('verde', f'Programada para el {fecha_corta(fecha)}' if fecha else 'Programada: sale en breve',
                         'Ver detalle')
    if estado == 'enviando':
        if problema:
            return resultado('rojo', f'Enviando, pero {problema[1]}', 'Revisar cuenta', URL_SESIONES)
        if fallidos is not None and fallidos > UMBRAL_ROJO_PCT:
            return resultado('rojo', f'Enviando con errores: {fallidos} % de envíos fallidos', 'Revisar errores')
        if fallidos is not None and fallidos > UMBRAL_AMARILLO_PCT:
            return resultado('amarillo', f'Enviando · {avance} % · {fallidos} % de fallidos', 'Revisar errores')
        return resultado('verde', f'Enviando · {avance} %', 'Pausar')
    return resultado('gris', campana.get_estado_display() if hasattr(campana, 'get_estado_display') else str(estado), 'Ver detalle')


def resumen_por_color(semaforos):
    """Cuántas campañas hay por color, en el orden de COLORES."""
    cuenta = {color: 0 for color in COLORES}
    for semaforo in semaforos:
        cuenta[semaforo.color] += 1
    return [{'color': color, 'nombre': NOMBRES_COLOR[color], 'total': cuenta[color]} for color in COLORES]


def _motivo(estado, semaforo):
    """La frase del semáforo sin repetir el estado ni el avance, que la fila del listado ya muestra aparte."""
    frase = (semaforo.frase or '').strip()
    if estado and frase.lower().startswith(estado.lower()):
        frase = frase[len(estado):].lstrip(' :·,')
        if frase.startswith('pero '):
            frase = frase[5:]
    if frase == f'{semaforo.progreso} %':
        return ''
    return frase[:1].upper() + frase[1:]


def fila(campana, semaforo):
    """Lo que pinta el listado por campaña: estado, motivo, la acción principal (la del semáforo) y el menú con el resto.

    Solo destaca la acción principal cuando el semáforo pide atención (amarillo o rojo)."""
    detalle = f'?action=detalle&pk={campana.id}'
    estado = campana.get_estado_display() if hasattr(campana, 'get_estado_display') else str(campana.estado)
    nombre = semaforo.accion
    clave = {'Reanudar': 'reanudar', 'Pausar': 'pausar'}.get(nombre, 'enlace')
    principal = Accion(clave, nombre, (semaforo.url or detalle) if clave == 'enlace' else '',
                       semaforo.color in ('amarillo', 'rojo'))
    menu = []
    if nombre not in ACCIONES_AL_DETALLE:
        menu.append(Accion('enlace', 'Ver detalle', detalle, False))
    if campana.estado in ('borrador', 'pausada'):
        menu.append(Accion('enviar', 'Enviar ahora', '', False))
    if campana.estado == 'enviando' and clave != 'pausar':
        menu.append(Accion('pausar', 'Pausar', '', False))
    if campana.estado in ('borrador', 'pausada', 'cancelada'):
        menu.append(Accion('eliminar', 'Eliminar', '', False))
    return {'estado': estado, 'motivo': _motivo(estado, semaforo), 'principal': principal, 'menu': menu}


def lista_listo_para_enviar(campana, ahora, total_audiencia=None):
    """Puntos "listo para enviar": sesión, plantilla, audiencia y horario. Cada punto en rojo lleva su enlace.

    `total_audiencia` es el número de contactos al que llegaría (None = no se pudo calcular)."""
    puntos = []
    problema = problema_de_sesion(campana)
    sesion = campana.sesion
    nombre = (getattr(sesion, 'nombre', '') or getattr(sesion, 'numero', '') or 'sin nombre')
    if problema:
        puntos.append(Punto('sesion', 'rojo', f'La cuenta "{nombre}" no puede enviar: {problema[1]}.',
                            URL_SESIONES, 'Revisar la cuenta'))
    else:
        puntos.append(Punto('sesion', 'verde', f'La cuenta "{nombre}" está conectada y activa.', '', ''))

    if campana.tipo == 'plantilla' or campana.plantilla_id:
        plantilla = getattr(campana, 'plantilla', None)
        estado = getattr(plantilla, 'estado_meta', '') if plantilla else ''
        if plantilla is None or not campana.plantilla_id:
            puntos.append(Punto('plantilla', 'rojo', 'Falta elegir la plantilla de Meta.', URL_PLANTILLAS, 'Ver plantillas'))
        elif estado == 'APPROVED':
            puntos.append(Punto('plantilla', 'verde', f'La plantilla "{plantilla.nombre}" está aprobada por Meta.', '', ''))
        elif estado in ('PENDING', 'BORRADOR'):
            puntos.append(Punto('plantilla', 'amarillo', f'La plantilla "{plantilla.nombre}" espera la aprobación de Meta.',
                                URL_PLANTILLAS, 'Ver plantillas'))
        else:
            puntos.append(Punto('plantilla', 'rojo', f'La plantilla "{plantilla.nombre}" no sirve: Meta la dejó como '
                                f'{plantilla.get_estado_meta_display().lower()}.', URL_PLANTILLAS, 'Arreglar la plantilla'))

    if total_audiencia is None:
        puntos.append(Punto('audiencia', 'amarillo', 'No se pudo calcular a cuántos contactos llegaría.', URL_SEGMENTOS,
                            'Ver segmentos'))
    elif total_audiencia == 0:
        puntos.append(Punto('audiencia', 'rojo', 'La audiencia no tiene contactos: nadie recibiría el mensaje.', URL_SEGMENTOS,
                            'Revisar el segmento'))
    else:
        puntos.append(Punto('audiencia', 'verde', f'La audiencia tiene {total_audiencia} contacto'
                            f'{"" if total_audiencia == 1 else "s"}.', '', ''))

    fecha, inicio, fin = campana.programada_para, campana.ventana_inicio, campana.ventana_fin
    if (inicio is None) != (fin is None) or (inicio and fin and inicio >= fin):
        puntos.append(Punto('horario', 'rojo', 'La ventana horaria no es válida: la hora de inicio debe ser anterior a la de fin.',
                            '', ''))
    elif fecha and fecha < ahora - timedelta(minutes=TOLERANCIA_ARRANQUE_MIN) and campana.estado in ('borrador', 'programada'):
        puntos.append(Punto('horario', 'amarillo', f'La fecha programada ({fecha_corta(fecha)}) ya pasó.', '', ''))
    elif fecha:
        puntos.append(Punto('horario', 'verde', f'Sale el {fecha_corta(fecha)}.', '', ''))
    else:
        puntos.append(Punto('horario', 'verde', 'Sale en cuanto la envíes.', '', ''))
    return puntos


def color_general(puntos):
    colores = {p.color for p in puntos}
    return 'rojo' if 'rojo' in colores else 'amarillo' if 'amarillo' in colores else 'verde'


def audiencia_estimada(campana):
    """Contactos a los que llegaría la campaña (misma regla que el cron de envío, sin la restricción de QR). None si
    no se pudo calcular."""
    try:
        from .models import Contacto
        if campana.segmento_id and campana.segmento and campana.segmento.status:
            from .funciones_segmentos import queryset_segmento
            return queryset_segmento(campana.segmento, sesion=campana.sesion).count()
        qs = Contacto.objects.filter(sesion=campana.sesion, status=True, opt_out=False, whatsapp_invalido=False)
        if campana.canales:
            qs = qs.filter(canal__in=campana.canales)
        incluir = list(campana.etiquetas_incluir.values_list('id', flat=True))
        excluir = list(campana.etiquetas_excluir.values_list('id', flat=True))
        if incluir:
            qs = qs.filter(etiquetas__in=incluir)
        if excluir:
            qs = qs.exclude(etiquetas__in=excluir)
        return qs.distinct().count()
    except Exception:
        return None
