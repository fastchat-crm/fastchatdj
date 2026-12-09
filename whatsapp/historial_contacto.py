"""Ficha del contacto y historial único junto al chat de la bandeja.

`ficha` junta lo que ya existe (datos, etiquetas, etapa del pipeline, origen de campaña, próximas citas) y
`historial` mezcla en orden de tiempo mensajes, cambios de etapa, toques de campaña y citas de las cuentas del
mismo cliente. Todo parte de `permisos_sesion.contactos_visibles`: nunca muestra algo que el usuario no vea ya.
Cada fuente del historial se pide acotada (`limite`) y la unión se ordena en memoria; la paginación es por fecha.
"""
import re
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from . import origen_campana
from .permisos_sesion import contactos_visibles

LIMITE = 40
MAXIMO_TEXTO = 140
FUENTES_EXTRA = []


def _digitos(texto):
    return re.sub(r'\D', '', texto or '')


def contactos_relacionados(contacto, usuario):
    """El contacto y los de otras cuentas con el mismo `meta_user_id` o el mismo teléfono, solo dentro del alcance. El
    teléfono escrito a mano en la ficha (`telefono_contacto`) no une historiales: lo escribe una persona y puede
    coincidir con el de otra."""
    criterio = Q(pk=contacto.pk)
    if contacto.meta_user_id:
        criterio |= Q(meta_user_id=contacto.meta_user_id)
    telefono = _digitos(contacto.numero_telefono)
    if len(telefono) >= 8:
        criterio |= Q(numero_telefono=contacto.numero_telefono)
    return contactos_visibles(usuario).filter(criterio).select_related('sesion')


def _resumir(texto):
    texto = ' '.join((texto or '').split())
    return texto if len(texto) <= MAXIMO_TEXTO else texto[:MAXIMO_TEXTO - 1] + '…'


def _mensajes(relacionados, antes, limite):
    from .models import MensajeWhatsApp
    filas = (MensajeWhatsApp.objects.filter(conversacion__contacto__in=relacionados, fecha__lt=antes)
             .select_related('conversacion__contacto__sesion').order_by('-fecha')[:limite])
    for m in filas:
        contacto = m.conversacion.contacto
        del_cliente = m.remitente == contacto.contacto_numero
        detalle = _resumir(m.mensaje) if m.tipo == 'texto' else f'[{m.get_tipo_display().lower()}]'
        yield {'clase': 'mensaje', 'icono': 'fa fa-comment', 'fecha': m.fecha, 'cuenta': contacto.sesion.nombre or '',
               'titulo': 'Mensaje del cliente' if del_cliente else 'Respuesta', 'detalle': detalle}


def _etapas(relacionados, antes, limite):
    from .models import HistorialEtapaPipeline
    filas = (HistorialEtapaPipeline.objects.filter(card__conversacion__contacto__in=relacionados, fecha__lt=antes)
             .select_related('etapa_anterior', 'etapa_nueva', 'usuario').order_by('-fecha')[:limite])
    for h in filas:
        origen = h.etapa_anterior.nombre if h.etapa_anterior else 'Sin etapa'
        yield {'clase': 'etapa', 'icono': 'fa fa-right-left', 'fecha': h.fecha, 'cuenta': '',
               'titulo': 'Cambio de etapa', 'detalle': f'{origen} → {h.etapa_nueva.nombre}'}


def _toques(relacionados, antes, limite):
    from .models import ToqueCampana
    filas = (ToqueCampana.objects.filter(status=True, contacto__in=relacionados, fecha__lt=antes)
             .select_related('enlace_captacion').order_by('-fecha')[:limite])
    for t in filas:
        datos = origen_campana.presentar(t)
        yield {'clase': 'campana', 'icono': 'fa fa-bullhorn', 'fecha': t.fecha, 'cuenta': '',
               'titulo': datos.get('titulo') or 'Campaña', 'detalle': datos.get('detalle') or ''}


def _citas(relacionados, antes, limite):
    from agenda.models import Turno
    filas = (Turno.objects.filter(status=True, contacto__in=relacionados, inicio__lt=antes)
             .select_related('servicio').order_by('-inicio')[:limite])
    for turno in filas:
        yield {'clase': 'cita', 'icono': 'fa fa-calendar-check', 'fecha': turno.inicio, 'cuenta': '',
               'titulo': 'Cita', 'detalle': f'{turno.servicio.nombre} · {turno.get_estado_display()}'}


def historial(contacto, usuario, antes=None, limite=LIMITE):
    """{'eventos': [...] de lo más reciente a lo más antiguo, 'siguiente': fecha para seguir o None}."""
    relacionados = contactos_relacionados(contacto, usuario)
    antes = antes or timezone.now() + timedelta(days=366)
    eventos, lleno = [], False
    for fuente in (_mensajes, _etapas, _toques, _citas, *FUENTES_EXTRA):
        filas = list(fuente(relacionados, antes, limite))
        lleno = lleno or len(filas) >= limite
        eventos.extend(filas)
    eventos.sort(key=lambda e: e['fecha'], reverse=True)
    pagina = eventos[:limite]
    hay_mas = len(eventos) > limite or lleno
    return {'eventos': pagina, 'siguiente': pagina[-1]['fecha'] if pagina and hay_mas else None}


def _notas(relacionados, antes, limite):
    from .models import NotaInterna
    filas = (NotaInterna.objects.filter(status=True, contacto__in=relacionados, fecha_registro__lt=antes)
             .select_related('usuario_creacion').order_by('-fecha_registro')[:limite])
    for nota in filas:
        autor = (nota.usuario_creacion.get_full_name() or nota.usuario_creacion.username) if nota.usuario_creacion else 'Alguien del equipo'
        yield {'clase': 'nota', 'icono': 'fa fa-lock', 'fecha': nota.fecha_registro, 'cuenta': '',
               'titulo': f'Nota interna · {autor}', 'detalle': _resumir(nota.texto)}


FUENTES_EXTRA.append(_notas)


CONVERSACIONES_RESUMEN = 5
OPORTUNIDADES_RESUMEN = 3


def _resumen_contacto(relacionados):
    """Últimas conversaciones y oportunidades del contacto y sus cuentas relacionadas, en dos consultas acotadas."""
    from .models import ConversacionEnPipeline, ConversacionWhatsApp
    conversaciones = list(ConversacionWhatsApp.objects.filter(status=True, contacto__in=relacionados)
                          .select_related('contacto__sesion').order_by('-fecha_registro')[:CONVERSACIONES_RESUMEN])
    oportunidades = list(ConversacionEnPipeline.objects.filter(status=True, conversacion__contacto__in=relacionados)
                         .select_related('etapa').order_by('-fecha_cambio_etapa')[:OPORTUNIDADES_RESUMEN])
    return conversaciones, oportunidades


def ficha(contacto, usuario, conversacion=None):
    """Datos de la ficha lateral. No consulta nada fuera del alcance de `usuario`. Con `conversacion` suma lo editable
    según su rol (`ficha_edicion.permisos`), el cliente del CRM, la bandera y el historial resumido."""
    from agenda.models import Turno
    from . import ficha_edicion as fe
    from . import notas_actividades as na
    from .banderas import pais_de_contacto, telefono_visible
    from .models import ConversacionEnPipeline, EtapaPipeline
    from .permisos_sesion import etiquetas_del_equipo
    relacionados = list(contactos_relacionados(contacto, usuario))
    card = (ConversacionEnPipeline.objects.filter(status=True, conversacion__contacto__in=relacionados)
            .select_related('etapa', 'etapa__pipeline').order_by('-fecha_cambio_etapa').first())
    citas = list(Turno.objects.filter(status=True, contacto__in=relacionados, inicio__gte=timezone.now() - timedelta(hours=12))
                 .select_related('servicio').order_by('inicio')[:3])
    etiquetas = list(contacto.etiquetas.filter(status=True).order_by('nombre'))
    datos = {
        'contacto': contacto,
        'nombre': contacto.contacto_nombre or contacto.numero_telefono or contacto.contacto_numero,
        'telefono': contacto.numero_telefono or '',
        'pais': pais_de_contacto(contacto),
        'telefono_visible': telefono_visible(contacto),
        'cuentas': [c.sesion.nombre or c.sesion.get_proveedor_display() for c in relacionados],
        'etiquetas': [e.nombre for e in etiquetas],
        'etiquetas_obj': etiquetas,
        'card': card,
        'actividades': na.actividades_pendientes(card) if card else [],
        'semaforo': na.semaforo(min((a.vence_en for a in na.actividades_pendientes(card)), default=None)) if card else None,
        'companeros': [(u.pk, na.nombre_de(u)) for u in na.companeros(usuario)],
        'origen': origen_campana.resumen(contacto),
        'citas': citas,
    }
    if conversacion is None:
        return datos
    puede = fe.permisos(usuario, conversacion)
    datos['puede'] = puede
    datos['url_ficha_completa'] = fe.url_ficha_completa(conversacion)
    datos['conversaciones'], datos['oportunidades'] = _resumen_contacto(relacionados)
    if puede['editar_contacto']:
        ids = {e.pk for e in etiquetas}
        datos['etiquetas_equipo'] = [e for e in etiquetas_del_equipo(usuario).order_by('nombre')[:200] if e.pk not in ids]
    if puede['cliente']:
        datos['cliente'] = fe.cliente_del_contacto(contacto, usuario)
    if puede['pipeline'] and card is not None:
        datos['etapas'] = list(EtapaPipeline.objects.filter(pipeline_id=card.etapa.pipeline_id, status=True).order_by('orden', 'id'))
    if puede['asesor']:
        from .models import PerfilSesionWhatsApp
        datos['asesores'] = [(p.usuario_id, na.nombre_de(p.usuario)) for p in PerfilSesionWhatsApp.objects
                             .filter(sesion=contacto.sesion, status=True, usuario__is_active=True)
                             .select_related('usuario').order_by('usuario__first_name', 'usuario__username')]
    return datos
