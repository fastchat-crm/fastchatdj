"""Notas internas con @mención y actividades (próximo paso) de las oportunidades del pipeline.

Todo parte del alcance de siempre (`permisos_sesion`): una nota solo existe dentro de una conversación visible para
quien la escribe, una actividad dentro de una tarjeta visible, y una mención o un responsable solo puede ser alguien
de `companeros_de_equipo` (la misma empresa y cuentas). Las notas viven en su propia tabla y nunca se envían al cliente.
"""
import logging
from datetime import datetime, time, timedelta

from django.db.models import Min, Q
from django.utils import timezone

from .permisos_sesion import cards_pipeline_visibles, companeros_de_equipo, pipelines_visibles

logger = logging.getLogger(__name__)

MAXIMO_NOTA = 2000
MAXIMO_TITULO = 200
TIPOS = ('llamar', 'escribir', 'reunion', 'tarea')


class ErrorDeDatos(Exception):
    """Dato inválido o fuera de alcance, con un mensaje apto para mostrar."""


def companeros(usuario):
    from autenticacion.models import Usuario
    return Usuario.objects.filter(pk__in=companeros_de_equipo(usuario), is_active=True).order_by('first_name', 'username')


def nombre_de(usuario):
    return (usuario.get_full_name() or '').strip() or usuario.username


def crear_nota(usuario, conversacion, texto, ids_menciones=()):
    """Crea la nota. Las menciones deben ser compañeros del autor: si no, falla sin guardar nada."""
    from .models import NotaInterna
    texto = (texto or '').strip()
    if not texto:
        raise ErrorDeDatos('Escribe la nota antes de guardarla.')
    if len(texto) > MAXIMO_NOTA:
        raise ErrorDeDatos(f'La nota puede tener hasta {MAXIMO_NOTA} caracteres.')
    ids = set()
    for valor in ids_menciones:
        if str(valor).strip().isdigit():
            ids.add(int(valor))
    permitidos = {u.pk: u for u in companeros(usuario).filter(pk__in=ids)}
    if ids - set(permitidos):
        raise ErrorDeDatos('Solo puedes mencionar a personas de tu equipo.')
    nota = NotaInterna.objects.create(conversacion=conversacion, contacto=conversacion.contacto, texto=texto,
                                      usuario_creacion=usuario)
    nota.menciones.set(permitidos.values())
    return nota


def nota_del_sistema(conversacion, texto):
    """Nota sin autor que deja un proceso automático (por ejemplo, el cierre cuando el cliente agradece)."""
    from .models import NotaInterna
    return NotaInterna.objects.create(conversacion=conversacion, contacto=conversacion.contacto, texto=texto[:MAXIMO_NOTA])


def notas_de(conversacion):
    from .models import NotaInterna
    return list(NotaInterna.objects.filter(status=True, conversacion=conversacion)
                .select_related('usuario_creacion').prefetch_related('menciones').order_by('fecha_registro', 'id'))


def semaforo(vence_en, ahora=None):
    """(color, texto) del próximo paso. Sin vencimiento: gris, "Sin próximo paso" (no es una alerta: rojo queda solo para lo
    vencido, pedido del dueño del 2026-12-05). El color nunca va solo: lleva texto."""
    ahora = ahora or timezone.now()
    if vence_en is None:
        return 'gris', 'Sin próximo paso'
    if vence_en < ahora:
        return 'rojo', 'Vencida'
    hoy = timezone.localtime(ahora).date() if timezone.is_aware(ahora) else ahora.date()
    fecha = timezone.localtime(vence_en).date() if timezone.is_aware(vence_en) else vence_en.date()
    if fecha == hoy:
        return 'naranja', 'Vence hoy'
    return 'verde', 'A tiempo'


def semaforo_de_cards(cards):
    """`cards` (queryset de `ConversacionEnPipeline`) con `proximo_paso` (el vencimiento pendiente más cercano) en una sola
    consulta; la etapa ganada o perdida no lleva semáforo (se filtra al pintar con `etapa.es_ganado` y `es_perdido`)."""
    return cards.annotate(proximo_paso=Min('actividades__vence_en', filter=Q(actividades__hecha=False, actividades__status=True)))


def actividades_pendientes(card):
    return list(card.actividades.filter(status=True, hecha=False).select_related('responsable', 'turno__servicio').order_by('vence_en', 'id'))


def _fecha(valor):
    texto = (valor or '').strip()
    try:
        fecha = datetime.fromisoformat(texto)
    except ValueError:
        raise ErrorDeDatos('Elige una fecha y una hora válidas.')
    if timezone.is_naive(fecha) and timezone.is_aware(timezone.now()):
        fecha = timezone.make_aware(fecha)
    return fecha


def crear_actividad(usuario, card_id, tipo, vence_en, titulo='', responsable_id=None, turno_id=None):
    from agenda.models import Turno
    from .permisos_sesion import contactos_visibles
    from .models import ActividadPipeline
    card = cards_pipeline_visibles(usuario).select_related('conversacion__contacto', 'etapa').filter(pk=card_id, status=True).first()
    if card is None:
        raise ErrorDeDatos('No encontramos esa oportunidad en tu equipo.')
    if tipo not in TIPOS:
        raise ErrorDeDatos('Elige un tipo de actividad.')
    titulo = (titulo or '').strip()
    if len(titulo) > MAXIMO_TITULO:
        raise ErrorDeDatos(f'El título puede tener hasta {MAXIMO_TITULO} caracteres.')
    responsable = usuario
    if str(responsable_id or '').strip():
        responsable = companeros(usuario).filter(pk=int(responsable_id) if str(responsable_id).isdigit() else 0).first()
        if responsable is None:
            raise ErrorDeDatos('El responsable debe ser alguien de tu equipo.')
    turno = None
    if str(turno_id or '').strip():
        turno = Turno.objects.filter(pk=int(turno_id) if str(turno_id).isdigit() else 0, status=True,
                                     contacto__in=contactos_visibles(usuario)).first()
        if turno is None:
            raise ErrorDeDatos('No encontramos esa cita entre las de tu equipo.')
    return ActividadPipeline.objects.create(card=card, tipo=tipo, titulo=titulo, vence_en=_fecha(vence_en),
                                            responsable=responsable, turno=turno, usuario_creacion=usuario)


def marcar_hecha(usuario, actividad_id):
    from .models import ActividadPipeline
    actividad = (ActividadPipeline.objects.filter(pk=actividad_id, status=True, card__in=cards_pipeline_visibles(usuario))
                 .first())
    if actividad is None:
        raise ErrorDeDatos('No encontramos esa actividad en tu equipo.')
    if not actividad.hecha:
        actividad.hecha, actividad.fecha_hecha, actividad.hecha_por = True, timezone.now(), usuario
        actividad.save(update_fields=['hecha', 'fecha_hecha', 'hecha_por'])
    return actividad


def alta_en_pipeline(usuario, conversacion):
    """Añade la conversación (de cualquier red) a la primera etapa abierta del pipeline por defecto del equipo."""
    from .models import ConversacionEnPipeline, EtapaPipeline, HistorialEtapaPipeline
    existente = ConversacionEnPipeline.objects.filter(status=True, conversacion=conversacion).first()
    if existente:
        return existente, False
    pipeline = pipelines_visibles(usuario).filter(status=True).order_by('-es_default', 'id').first()
    etapa = (EtapaPipeline.objects.filter(pipeline=pipeline, status=True, es_ganado=False, es_perdido=False).order_by('orden', 'id').first()
             if pipeline else None)
    if etapa is None:
        raise ErrorDeDatos('Tu equipo todavía no tiene un pipeline con etapas.')
    card = ConversacionEnPipeline.objects.create(conversacion=conversacion, etapa=etapa, usuario_creacion=usuario)
    HistorialEtapaPipeline.objects.create(card=card, etapa_nueva=etapa, usuario=usuario, motivo='Alta desde la ficha')
    return card, True


def mover_a_etapa(conversacion, etapa, usuario=None, motivo='', solo_desde=None):
    """Mueve el negocio de la conversación a `etapa` (lote 7: reglas y acciones del asistente). Si la conversación no
    está en ese pipeline, la agrega en esa etapa. Con `solo_desde` (una etapa del mismo pipeline) solo la mueve si
    está justo ahí. Si la etapa es de «ganado» informa la compra a Meta y dispara «Se ganó una oportunidad» con el
    dueño de la cuenta, como el tablero. Quien llama ya comprobó que la etapa es de la organización.

    Devuelve (tarjeta o None, texto de lo que pasó)."""
    from .models import ConversacionEnPipeline, HistorialEtapaPipeline
    card = (ConversacionEnPipeline.objects.filter(status=True, conversacion=conversacion,
                                                  etapa__pipeline_id=etapa.pipeline_id)
            .select_related('etapa').first())
    if solo_desde is not None and (card is None or card.etapa_id != solo_desde.pk):
        return None, f'No estaba en «{solo_desde.nombre}»: no se movió.'
    if card is not None and card.etapa_id == etapa.pk:
        return card, f'Ya estaba en «{etapa.nombre}».'
    anterior = card.etapa if card is not None else None
    if card is None:
        card = ConversacionEnPipeline.objects.create(conversacion=conversacion, etapa=etapa, usuario_creacion=usuario)
    else:
        card.etapa = etapa
        card.fecha_cambio_etapa = timezone.now()
        card.save(update_fields=['etapa', 'fecha_cambio_etapa'])
    HistorialEtapaPipeline.objects.create(card=card, etapa_anterior=anterior, etapa_nueva=etapa, usuario=usuario,
                                          motivo=(motivo or '')[:255])
    if etapa.es_ganado:
        try:
            from .services_capi import reportar_purchase
            reportar_purchase(conversacion, value=float(card.valor_estimado or 0), currency=card.moneda or 'USD')
        except Exception:
            logger.exception('No se pudo informar la compra a Meta conv=%s', conversacion.pk)
        from automatizacion.models import EVENTO_OPORTUNIDAD_GANADA
        from automatizacion.motor import disparar
        disparar(EVENTO_OPORTUNIDAD_GANADA, {
            'card_id': card.id, 'conversacion_id': conversacion.pk, 'contacto_id': conversacion.contacto_id,
            'etapa': etapa.nombre, 'etapa_anterior': getattr(anterior, 'nombre', ''), 'pipeline': etapa.pipeline.nombre,
            'valor': float(card.valor_estimado or 0), 'moneda': card.moneda or 'USD',
        }, usuario=conversacion.contacto.sesion.usuario_id)
    return card, (f'Movido de «{anterior.nombre}» a «{etapa.nombre}».' if anterior
                  else f'Agregado al embudo en «{etapa.nombre}».')
