"""Asistente de 3 pasos para crear una respuesta automática a comentarios (Instagram y Facebook).

Usa solo lo que ya existe en `ReglaComentario` y `EnlaceRastreado`: no agrega campos ni migraciones. La creación
pasa por la misma acción `add` de `view_reglas_comentarios.reglasComentariosView` (con `asistente=1`), así valen las
mismas validaciones y el mismo alcance por usuario.

Este módulo guarda las plantillas listas (se arman con las reglas base de `reglas_comentarios_base.py` cuando hay una
equivalente) y entrega las publicaciones de una cuenta para el paso 1, con el mismo caché de Redis de la pantalla de
Publicaciones (`publicaciones_unificadas.publicaciones_en_vivo`). Ver .ai/docs/instagram_comentarios.md § Asistente.
"""
import re

from django.utils import timezone

from . import publicaciones_unificadas as pub
from .models import HistoriaSocial
from .reglas_comentarios_base import REGLAS_BASE

CANALES = ('instagram', 'facebook')
ORDEN_PUBLICACION = 1
ORDEN_TODAS = 5
LIMITE_PUBLICACIONES = 25
LIMITE_TEXTO = 110
LIMITE_MENSAJE = 640
MEDIA_SOLO_MENCION = 'solo_menciones'
LIMITE_HISTORIAS = 20
SEGMENTOS_COMENTABLES = ('publicaciones', 'reels', 'videos')
ID_PUBLICACION = re.compile(r'^[A-Za-z0-9_\-]{1,120}$')

LIMITES_META = (
    'Meta permite un solo mensaje privado por comentario.',
    'Se puede enviar hasta 7 días después del comentario.',
    'Para seguir escribiendo, la persona debe contestar o tocar un botón. Entonces tienes 24 horas.',
)


def _base(nombre):
    return next(regla for regla in REGLAS_BASE if regla['nombre'] == nombre)


def _lineas(*textos):
    return '\n'.join(textos)


def plantillas(canal):
    precio = _base('Pregunta por precio')
    agenda = _base('Quiere agendar')
    lista = [
        {
            'clave': 'enlace', 'nombre': 'Envío de enlace', 'icono': 'fa fa-link',
            'resumen': 'Quien comenta recibe un enlace por mensaje privado.',
            'palabras': 'enlace, link',
            'publica': '¡Listo {usuario}! Te enviamos el enlace por mensaje privado 📩',
            'variantes': _lineas('¡Hecho! Revisa tus mensajes, ahí va el enlace 💬',
                                 'Te escribimos por privado con el enlace ✨',
                                 '¡Gracias por comentar! Mira tu bandeja de mensajes 😉'),
            'mensaje': '¡Hola {usuario}! 👋 Aquí tienes el enlace que pediste. Tócalo para abrirlo 👇',
            'boton': 'Abrir enlace', 'seguir': False,
        },
        {
            'clave': 'precios', 'nombre': 'Lista de precios', 'icono': 'fa fa-tags',
            'resumen': 'Quien pregunta por el precio recibe la lista por privado.',
            'palabras': precio['keywords'].replace('\n', ' '),
            'publica': precio['respuesta_publica'],
            'variantes': precio.get('variantes', ''),
            'mensaje': ('¡Hola {usuario}! Vi tu comentario sobre precios 👋\n\n'
                        'Aquí tienes la lista. Si quieres que te ayude a elegir, cuéntame qué te interesa.'),
            'boton': 'Ver precios', 'seguir': False,
        },
        {
            'clave': 'sorteo', 'nombre': 'Sorteo', 'icono': 'fa fa-gift',
            'resumen': 'Quien participa recibe las bases por privado.',
            'palabras': 'participo, quiero participar, sorteo',
            'publica': '¡Ya estás participando, {usuario}! 🎉 Revisa tu mensaje privado.',
            'variantes': _lineas('¡Mucha suerte, {usuario}! 🍀 Te escribimos por privado',
                                 '¡Anotado! Mira tus mensajes para ver las bases 🎁',
                                 '¡Ya estás dentro! Te enviamos los detalles por mensaje 🎉'),
            'mensaje': ('¡Hola {usuario}! 🎉 Ya estás participando en el sorteo.\n\n'
                        'Aquí tienes las bases y cómo te avisaremos si ganas 👇'),
            'boton': 'Ver las bases', 'seguir': canal == 'instagram',
        },
        {
            'clave': 'cita', 'nombre': 'Agendar una cita', 'icono': 'fa fa-calendar-check',
            'resumen': 'Quien pide cita o turno recibe el enlace para reservar.',
            'palabras': agenda['keywords'].replace('\n', ' '),
            'publica': agenda['respuesta_publica'],
            'variantes': agenda.get('variantes', ''),
            'mensaje': ('¡Hola {usuario}! Vamos a coordinar tu cita 📅\n\n'
                        'Reserva tu horario aquí 👇 o cuéntame qué día te queda mejor.'),
            'boton': 'Reservar cita', 'seguir': False,
        },
    ]
    return [{**plantilla, 'palabras': re.sub(r'\s+', ' ', plantilla['palabras']).strip()} for plantilla in lista]


def ids_de_historias(sesion):
    """Ids de las historias que la cuenta ya copió (`HistoriaSocial`): una regla cuyo `media_id` está aquí es de historia."""
    return set(HistoriaSocial.objects.filter(sesion=sesion, status=True).values_list('id_externo', flat=True))


def historias_vigentes(cuenta):
    """Historias de Instagram que siguen activas (24 h) para elegir en el paso 1. Salen de la base, sin llamar a Meta."""
    if pub.RED_DE_PROVEEDOR.get(cuenta.proveedor) != 'instagram':
        return []
    ahora = timezone.now()
    filas = (HistoriaSocial.objects
             .filter(sesion=cuenta, status=True, fecha_vencimiento__gt=ahora)
             .order_by('-fecha_publicacion')[:LIMITE_HISTORIAS])
    historias = []
    for fila in filas:
        horas = max(1, int((fila.fecha_vencimiento - ahora).total_seconds() // 3600) + 1)
        historias.append({
            'id': fila.id_externo, 'imagen': fila.imagen_url if str(fila.imagen_url or '').startswith('https://') else '',
            'texto': 'Historia del ' + fila.fecha_publicacion.strftime('%d/%m a las %H:%M'),
            'tipo': 'Video' if fila.tipo == 'VIDEO' else 'Historia', 'icono': 'fa fa-clock',
            'fecha': f'vence en {horas} h',
        })
    return historias


def publicacion_valida(valor):
    valor = (valor or '').strip()
    return valor if ID_PUBLICACION.match(valor) else ''


def _corto(texto, limite):
    texto = re.sub(r'\s+', ' ', texto or '').strip()
    return texto if len(texto) <= limite else texto[:limite - 1].rstrip() + '…'


def publicaciones_de_cuenta(usuario, cuenta):
    """Publicaciones recientes de `cuenta` (una `SesionWhatsApp` del usuario, ya validada) para elegir en el paso 1.

    Devuelve (lista, error). Lee del caché de la pantalla de Publicaciones; si no hay, pide a Graph con los
    mismos plazos. Nunca devuelve texto crudo de Graph. Sin historias: no se comentan.
    """
    red = pub.RED_DE_PROVEEDOR.get(cuenta.proveedor)
    if red not in ('instagram', 'facebook'):
        return [], 'Esta cuenta no tiene publicaciones que elegir.'
    resultado = pub.publicaciones_en_vivo([cuenta]).get(cuenta.pk) or {}
    if 'error' in resultado:
        return [], str(resultado['error'])
    filas = []
    for crudo in resultado.get('publicaciones') or []:
        if not isinstance(crudo, dict) or not crudo.get('id'):
            continue
        normal = pub.normalizar(red, cuenta, crudo, usuario)
        if normal['segmento'] not in SEGMENTOS_COMENTABLES:
            continue
        filas.append({
            'id': normal['id'], 'imagen': normal['imagen'] or '', 'texto': _corto(normal['texto'], LIMITE_TEXTO),
            'tipo': normal['nombre_tipo'], 'icono': normal['icono_tipo'],
            'fecha': normal['fecha'].strftime('%d/%m/%Y') if normal['fecha'] else '',
            'orden': normal['fecha'].timestamp() if normal['fecha'] else 0,
        })
    filas.sort(key=lambda fila: fila['orden'], reverse=True)
    for fila in filas:
        del fila['orden']
    return filas[:LIMITE_PUBLICACIONES], ''


def palabras_validas(texto):
    """Palabras clave del asistente: al menos una de 2 o más letras (si no, la regla respondería a todo)."""
    palabras = [palabra.strip() for palabra in (texto or '').split(',') if palabra.strip()]
    return [palabra for palabra in palabras if len(palabra) >= 2]


def validar(regla, enlaces, historias=frozenset()):
    """Errores propios del asistente, además de `_validar` de la vista. '' si todo está bien.

    Tres tipos de regla: de publicación (palabra clave y respuesta pública obligatorias), de una historia (palabra
    opcional: sin ella responde a cualquier respuesta que pida algo) y de menciones (sin palabra ni respuesta pública).
    """
    es_mencion = regla.media_id == MEDIA_SOLO_MENCION
    es_historia = bool(regla.media_id) and regla.media_id in historias
    if es_mencion or es_historia:
        if regla.keywords and not palabras_validas(regla.keywords):
            return 'Las palabras clave deben tener 2 letras o más. Si no quieres palabra, déjalo vacío.'
    else:
        if not palabras_validas(regla.keywords):
            return 'Escribe al menos una palabra clave de 2 letras o más. Sin palabra, la regla respondería a todos los comentarios.'
        if not regla.lista_respuestas_publicas():
            return 'Escribe la respuesta pública que verá todo el mundo bajo el comentario.'
    if not regla.mensaje_dm:
        return 'Escribe el mensaje privado que recibirá la persona.'
    if len(regla.mensaje_dm) > LIMITE_MENSAJE:
        return f'El mensaje privado admite hasta {LIMITE_MENSAJE} caracteres (límite de Meta).'
    if regla.media_id and not publicacion_valida(regla.media_id):
        return 'La publicación elegida no es válida. Vuelve a elegirla.'
    return ''
