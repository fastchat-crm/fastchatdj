"""Cambios de estado de la Bodega de videos que tocan más de un video o que usan los scripts: el rechazo de una red y
el reemplazo de un video por otro. Sin migración: el rechazo queda en `estado` = Rechazado y el reemplazo en
`estado` = Reemplazado, con una nota fechada en `notas_revisor` de los dos videos («Reemplazado por …» y
«Reemplaza a …»). Reciben objetos y el usuario, nunca el request. Documentación: .ai/docs/bodega_videos.md.
"""
from datetime import datetime

from django.db import transaction

from seguridad.bodega_videos import (ESTADOS_REEMPLAZABLES, PREFIJO_REEMPLAZA, PREFIJO_REEMPLAZADO,
                                     nota_fechada)
from seguridad.models import VideoAutorizacion


def agregar_nota(notas, linea):
    notas = (notas or '').rstrip()
    return f'{notas}\n{linea}' if notas else linea


def _id_usuario(usuario):
    return getattr(usuario, 'pk', None)


def registrar_rechazo(video, motivo, usuario=None, fecha=None):
    """La red rechazó este video: pasa a Rechazado y la nota guarda la fecha y el motivo."""
    motivo = (motivo or '').strip()
    if not motivo:
        raise ValueError('Escribe el motivo del rechazo.')
    with transaction.atomic():
        video = VideoAutorizacion.objects.select_for_update().get(pk=video.pk, status=True)
        video.estado = 'rechazado'
        video.notas_revisor = agregar_nota(video.notas_revisor,
                                           nota_fechada(f'Rechazado: {motivo}', fecha or datetime.now()))
        video.save(usuario_id=_id_usuario(usuario))
    return video


def registrar_reemplazo(anterior, nuevo, usuario=None, fecha=None):
    """`nuevo` reemplaza a `anterior` (de la misma red): el anterior pasa a Reemplazado y los dos quedan enlazados por
    sus notas. Si el anterior ya estaba reemplazado, no se repite."""
    if anterior.pk == nuevo.pk:
        raise ValueError('Un video no se puede reemplazar a sí mismo.')
    fecha = fecha or datetime.now()
    with transaction.atomic():
        anterior = VideoAutorizacion.objects.select_for_update().get(pk=anterior.pk, status=True)
        nuevo = VideoAutorizacion.objects.select_for_update().get(pk=nuevo.pk, status=True)
        if anterior.red != nuevo.red:
            raise ValueError('El video que reemplaza tiene que ser de la misma red.')
        if anterior.estado not in ESTADOS_REEMPLAZABLES:
            raise ValueError(f'«{anterior.titulo}» está en «{anterior.get_estado_display()}» y no se puede reemplazar.')
        estado_anterior = anterior.get_estado_display()
        anterior.estado = 'reemplazado'
        anterior.notas_revisor = agregar_nota(anterior.notas_revisor, nota_fechada(
            f'{PREFIJO_REEMPLAZADO} el video n.º {nuevo.pk} «{nuevo.titulo}» (antes estaba en «{estado_anterior}»).',
            fecha))
        anterior.save(usuario_id=_id_usuario(usuario))
        nuevo.notas_revisor = agregar_nota(nuevo.notas_revisor, nota_fechada(
            f'{PREFIJO_REEMPLAZA} el video n.º {anterior.pk} «{anterior.titulo}», que estaba en «{estado_anterior}».',
            fecha))
        nuevo.save(usuario_id=_id_usuario(usuario))
    return anterior, nuevo
