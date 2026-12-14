"""Quién atiende cuando el asesor contesta fuera de la plataforma (lote QR-1 del Asistente, 11-dic-2026).

Con WhatsApp por QR (Baileys) lo normal es que el asesor conteste desde su celular; con WhatsApp Meta pasa lo mismo en
modo coexistencia (app de WhatsApp Business). Ese mensaje llega como saliente y antes solo se guardaba: el bot seguía
hablando encima del asesor. `pausar_por_respuesta_del_telefono` lo pausa igual que cuando el asesor contesta desde la
bandeja (`ai_activo=False`) y, si hay un menú del chat en curso, lo marca en manos de un humano (`en_handoff=True`)
para que al volver el bot el menú empiece de nuevo (`liberar_handoff`). Lo devuelven al bot lo de siempre: el botón Bot,
la reapertura de una «resuelta» o `horas_reactivar_bot` sin mensajes.

Solo se llama con un saliente que escribió una persona: en QR, el evento de Node con `origen='telefono'` (un Node sin
ese campo no pausa nada); en Meta, el eco `smb_message_echoes`, que solo trae lo enviado desde la app.

Lote 6 («Motor en un camino», 14-dic-2026): `quien_atiende` es el único lugar que decide quién contesta un mensaje
entrante (menú → asistente → asesor) y su motivo queda en la traza `quien_atiende`; `pasar_a_humano` y
`devolver_al_bot` son el paso a un asesor y la vuelta al bot que usan el asistente, el tope de consumo de la IA, el
botón Bot, la reapertura de una «resuelta» y la reactivación por horas.
"""
import logging
from collections import namedtuple

from django.db import transaction

logger = logging.getLogger(__name__)

MOTIVO_TELEFONO = 'El asesor contestó desde el teléfono'
ORIGEN_TELEFONO = 'telefono'


def pausar_por_respuesta_del_telefono(conversacion, sesion, mensaje=None):
    """Pausa el bot de `conversacion` y deja la traza con el motivo. Devuelve True si estaba activo y se pausó (si ya
    estaba pausado no escribe nada ni repite la traza)."""
    from crm.funciones_asistente import es_sugerir
    from crm.models import EstadoFlujoChatbot
    from .models import ConversacionWhatsApp
    from .trazas import registrar
    if es_sugerir(sesion):
        # En «Sugerir» el asistente no le escribe al cliente: no hay nada que pausar y siguen los borradores.
        return False
    with transaction.atomic():
        pausada = ConversacionWhatsApp.objects.filter(pk=conversacion.pk, ai_activo=True).update(ai_activo=False)
        if pausada:
            EstadoFlujoChatbot.objects.filter(conversacion_id=conversacion.pk, en_handoff=False,
                                              finalizado=False).update(en_handoff=True)
    conversacion.ai_activo = False
    if pausada:
        registrar(etapa='motor_flujo_pausado', sesion=sesion, conversacion=conversacion, mensaje=mensaje,
                  numero=getattr(getattr(conversacion, 'contacto', None), 'from_number', None), nivel='info',
                  detalle={'accion': 'bot_pausado_por_telefono', 'motivo': MOTIVO_TELEFONO})
    return bool(pausada)


class EnvioEnBorrador:
    """Servicio de envío del modo «Sugerir» (lote 3 del Asistente): nada sale al cliente. Los textos, las fotos y el
    «escribiendo…» se descartan y el resto (transcribir un audio, por ejemplo) va al servicio real. Lo usa
    `procesar_mensaje` mientras el asistente prepara el borrador, igual con QR (Baileys) que con Meta."""

    def __init__(self, servicio):
        self._servicio = servicio

    def send_text_message(self, *args, **kwargs):
        return {'success': True, 'message_id': None, 'borrador': True}

    def send_media_message(self, *args, **kwargs):
        return {'success': True, 'message_id': None, 'borrador': True}

    def send_presence_update(self, *args, **kwargs):
        return None

    def quit_presence_update(self, *args, **kwargs):
        return None

    def __getattr__(self, nombre):
        return getattr(self._servicio, nombre)


# Borrador del asistente en modo «Sugerir»: se guarda sin migración como traza de la conversación
# (`borrador_sugerido`, con el texto). Vale el último mientras nadie del negocio haya escrito después (desde la bandeja,
# el teléfono o la app) y no se haya descartado (`borrador_descartado`).
ETAPA_BORRADOR = 'borrador_sugerido'
ETAPA_BORRADOR_DESCARTADO = 'borrador_descartado'
MAX_BORRADOR = 4000


def guardar_borrador_asistente(conversacion, sesion, texto, mensaje=None):
    """Deja la respuesta del asistente como borrador para el asesor. No envía nada."""
    from .trazas import registrar
    texto = (texto or '').strip()[:MAX_BORRADOR]
    if not texto:
        return False
    registrar(etapa=ETAPA_BORRADOR, sesion=sesion, conversacion=conversacion, mensaje=mensaje,
              numero=getattr(getattr(conversacion, 'contacto', None), 'from_number', None), nivel='success',
              detalle={'texto': texto})
    return True


def borrador_asistente(conversacion):
    """Texto del borrador vigente de la conversación, o ''."""
    import json
    from .models import MensajeWhatsApp, TrazaMensajeIA
    traza = (TrazaMensajeIA.objects.filter(conversacion=conversacion,
                                           etapa__in=(ETAPA_BORRADOR, ETAPA_BORRADOR_DESCARTADO))
             .order_by('-fecha', '-id').first())
    if traza is None or traza.etapa != ETAPA_BORRADOR:
        return ''
    cliente = getattr(conversacion.contacto, 'from_number', None)
    if MensajeWhatsApp.objects.filter(conversacion=conversacion, fecha__gt=traza.fecha).exclude(remitente=cliente).exists():
        return ''
    try:
        return (json.loads(traza.detalle or '{}') or {}).get('texto', '')
    except (ValueError, AttributeError):
        return ''


def descartar_borrador_asistente(conversacion):
    """El asesor descartó el borrador o lo reemplazó con su propio mensaje. Devuelve True si había uno."""
    from .trazas import registrar
    if not borrador_asistente(conversacion):
        return False
    registrar(etapa=ETAPA_BORRADOR_DESCARTADO, sesion=conversacion.contacto.sesion, conversacion=conversacion,
              numero=getattr(conversacion.contacto, 'from_number', None), nivel='info',
              detalle={'accion': 'borrador_descartado'})
    return True


# ---------------------------------------------------------------------------------------------------------------
# Lote 4: pasar a un humano, devolver al bot y propuestas de acciones en modo «Sugerir»
# ---------------------------------------------------------------------------------------------------------------

ASIGNACION_DEL_ASISTENTE = {'motivo': 'asistente', 'avisar_cliente': False, 'avisar_si_ya_asignado': True}


def pasar_a_humano(conversacion, motivo='', asignacion=None, pausar_sin_asesor=False, pausar_menu=True,
                   asignar=True):
    """Paso a un asesor. Asigna un asesor solo si la conversación no tiene (el que ya está la sigue atendiendo), pausa
    el bot y, con `pausar_menu`, deja el menú en curso en manos del asesor. Devuelve el asesor o None.

    `asignacion` son los parámetros de `auto_asignar_agente` tal como los usa cada camino (por defecto los de la
    acción del asistente: sin aviso al cliente, que lo da el asistente). Sin asesores disponibles, por defecto no pausa
    nada y quien llama le dice al cliente que un asesor le escribirá; con `pausar_sin_asesor` (el tope de consumo de
    la IA) pausa igual. Con `asignar=False` (botón «Pausar asistente» de la bandeja, paso «Pausar el asistente» de las
    reglas) solo pausa: no asigna a nadie."""
    from crm.helpers_asignacion import auto_asignar_agente
    from crm.models import EstadoFlujoChatbot
    from .trazas import registrar
    asesor = None
    if asignar:
        asesor = auto_asignar_agente(conversacion, pausar_ia=True, **(asignacion or ASIGNACION_DEL_ASISTENTE))
    if asesor is None and asignar and not pausar_sin_asesor:
        registrar(etapa='motor_flujo_pausado', sesion=conversacion.contacto.sesion, conversacion=conversacion,
                  numero=conversacion.contacto.from_number, nivel='warning',
                  detalle={'accion': 'pasar_a_humano_sin_asesores', 'motivo': (motivo or '')[:300]})
        return None
    with transaction.atomic():
        if conversacion.ai_activo:
            conversacion.ai_activo = False
            conversacion.save(update_fields=['ai_activo'])
        if pausar_menu:
            EstadoFlujoChatbot.objects.filter(conversacion_id=conversacion.pk, en_handoff=False,
                                              finalizado=False).update(en_handoff=True)
    registrar(etapa='motor_flujo_pausado', sesion=conversacion.contacto.sesion, conversacion=conversacion,
              numero=conversacion.contacto.from_number, nivel='info' if asesor or not asignar else 'warning',
              detalle={'accion': 'pasar_a_humano', 'motivo': (motivo or '')[:300],
                       'asesor': getattr(asesor, 'pk', None)})
    return asesor


def devolver_al_bot(conversacion):
    """Única forma de devolver la conversación al bot: lo reactiva y libera el menú que estaba en manos del asesor
    (el menú empieza de nuevo con el próximo mensaje). Lo usan el botón Bot, la reapertura de una «resuelta» y la
    reactivación por horas."""
    from crm.motor_flujo_chatbot import liberar_handoff
    if not conversacion.ai_activo:
        conversacion.ai_activo = True
        conversacion.save(update_fields=['ai_activo'])
    try:
        liberar_handoff(conversacion)
    except Exception:
        logger.exception('No se pudo liberar el menú en manos del asesor conv=%s', conversacion.pk)


CUENTA_APAGADA, PAUSADO, MENU, MENU_Y_ASISTENTE, ASISTENTE, ASISTENTE_BORRADOR, SIN_ASISTENTE = (
    'cuenta_apagada', 'pausado_por_asesor', 'menu', 'menu_y_asistente', 'asistente', 'asistente_borrador',
    'sin_asistente')
PASO_MENU, PASO_ASISTENTE = 'menu', 'asistente'
POR_QUE = {
    CUENTA_APAGADA: 'La cuenta tiene el bot apagado: el mensaje queda en la bandeja.',
    PAUSADO: 'Un asesor atiende esta conversación: el bot no contesta.',
    MENU: 'Contesta el menú del chat.',
    MENU_Y_ASISTENTE: 'Contesta el menú del chat; si el mensaje no es parte del menú, el asistente.',
    ASISTENTE: 'Contesta el asistente.',
    ASISTENTE_BORRADOR: 'Modo Sugerir: el asistente deja un borrador al asesor y no le escribe al cliente.',
    SIN_ASISTENTE: 'La cuenta usa asistente pero no tiene uno con claves: nadie automático contesta.',
}
Decision = namedtuple('Decision', 'motivo pasos saluda sugerir modo')


def quien_atiende(sesion, conversacion, ia_activa, sugerir=None):
    """El único lugar que decide quién contesta un mensaje entrante: menú del chat, asistente o nadie (asesor).

    Lee la cuenta (`modo_bot`, modo Sugerir) y la conversación (`ai_activo`, pausada por un asesor). Devuelve
    `Decision(motivo, pasos, saluda, sugerir, modo)`: `pasos` en orden ('menu' y/o 'asistente'; en 'hibrido' el
    asistente contesta lo que el menú no maneja) y si sale el saludo. `ia_activa`: la cuenta tiene asistente con
    claves. Igual para WhatsApp QR (Baileys), Meta y las redes: nada depende del proveedor."""
    from crm.funciones_asistente import es_sugerir
    modo = sesion.modo_bot or 'ia'
    sugerir = es_sugerir(sesion) if sugerir is None else sugerir
    if modo == 'ninguno':
        return Decision(CUENTA_APAGADA, (), False, sugerir, modo)
    if not conversacion.ai_activo:
        return Decision(PAUSADO, (), False, sugerir, modo)
    pasos = []
    if modo in ('tradicional', 'hibrido') and not sugerir:
        pasos.append(PASO_MENU)
    if ia_activa and not (modo == 'tradicional' and not sugerir):
        pasos.append(PASO_ASISTENTE)
    if pasos == [PASO_MENU]:
        motivo = MENU
    elif pasos == [PASO_MENU, PASO_ASISTENTE]:
        motivo = MENU_Y_ASISTENTE
    elif pasos:
        motivo = ASISTENTE_BORRADOR if sugerir else ASISTENTE
    else:
        motivo = SIN_ASISTENTE
    return Decision(motivo, tuple(pasos), not sugerir, sugerir, modo)


def registrar_quien_atiende(decision, sesion, conversacion, mensaje, numero, extra=None):
    """Deja en las trazas quién contesta el mensaje y por qué. `extra` agrega datos del canal (lote 9: el chat web
    anota si la decisión se aplicó). `sesion` y `conversacion` pueden faltar (chat web sin lead)."""
    from .trazas import registrar
    detalle = {'motivo': decision.motivo, 'por_que': POR_QUE[decision.motivo], 'pasos': list(decision.pasos),
               'modo_bot': decision.modo, 'sugerir': decision.sugerir,
               'ai_activo': getattr(conversacion, 'ai_activo', True)}
    detalle.update(extra or {})
    registrar(etapa='quien_atiende', sesion=sesion, conversacion=conversacion, mensaje=mensaje, numero=numero,
              nivel='info', detalle=detalle)


ETAPA_PROPUESTA = 'accion_propuesta'
ETAPA_PROPUESTA_RESUELTA = 'accion_resuelta'
MAX_PROPUESTAS = 5


def registrar_propuesta(conversacion, herramienta, valores, texto):
    """En «Sugerir» una acción que escribiría algo queda como propuesta para que el asesor la apruebe."""
    from .trazas import registrar
    registrar(etapa=ETAPA_PROPUESTA, sesion=conversacion.contacto.sesion, conversacion=conversacion,
              numero=conversacion.contacto.from_number, nivel='info',
              detalle={'herramienta_id': herramienta.pk, 'valores': valores, 'texto': (texto or '')[:500]})


def _detalle(traza):
    import json
    try:
        detalle = json.loads(traza.detalle or '{}')
    except ValueError:
        return {}
    return detalle if isinstance(detalle, dict) else {}


def propuestas_pendientes(conversacion):
    """Propuestas sin aprobar ni descartar, de la más nueva a la más vieja: [{'id', 'texto'}]."""
    from .models import TrazaMensajeIA
    trazas = TrazaMensajeIA.objects.filter(conversacion=conversacion,
                                           etapa__in=(ETAPA_PROPUESTA, ETAPA_PROPUESTA_RESUELTA)).order_by('-id')[:50]
    resueltas, pendientes = set(), []
    for traza in trazas:
        detalle = _detalle(traza)
        if traza.etapa == ETAPA_PROPUESTA_RESUELTA:
            resueltas.add(detalle.get('propuesta_id'))
        elif traza.pk not in resueltas and len(pendientes) < MAX_PROPUESTAS:
            pendientes.append({'id': traza.pk, 'texto': detalle.get('texto', '')})
    return pendientes


def resolver_propuesta(conversacion, propuesta_id, aprobar):
    """El asesor aprueba (la acción se hace de verdad) o descarta una propuesta. Devuelve el texto del resultado."""
    from crm.acciones_asistente import ejecutar_de_verdad
    from crm.models import HerramientaAgente
    from .models import TrazaMensajeIA
    from .trazas import registrar
    if not any(p['id'] == propuesta_id for p in propuestas_pendientes(conversacion)):
        raise ValueError('Esa propuesta ya no está pendiente. Recarga la conversación.')
    detalle = _detalle(TrazaMensajeIA.objects.get(pk=propuesta_id))
    resultado = 'Propuesta descartada.'
    if aprobar and detalle.get('accion_regla_id'):
        resultado = _aprobar_paso_de_regla(conversacion, detalle)
    elif aprobar:
        herramienta = HerramientaAgente.objects.filter(pk=detalle.get('herramienta_id'), status=True).first()
        if herramienta is None:
            raise ValueError('La acción ya no existe en el asistente.')
        resultado = ejecutar_de_verdad(herramienta, detalle.get('valores') or {}, conversacion)
    registrar(etapa=ETAPA_PROPUESTA_RESUELTA, sesion=conversacion.contacto.sesion, conversacion=conversacion,
              numero=conversacion.contacto.from_number, nivel='info',
              detalle={'propuesta_id': propuesta_id, 'aprobada': bool(aprobar), 'resultado': resultado[:500]})
    return resultado


def registrar_propuesta_de_regla(conversacion, accion, contexto, texto):
    """Lote 7: en «Sugerir» un paso de una regla que escribiría o enviaría algo queda como propuesta en la bandeja."""
    from .trazas import registrar
    registrar(etapa=ETAPA_PROPUESTA, sesion=conversacion.contacto.sesion, conversacion=conversacion,
              numero=conversacion.contacto.from_number, nivel='info',
              detalle={'accion_regla_id': accion.pk, 'regla': accion.automatizacion.nombre,
                       'contexto': contexto, 'texto': f'Regla «{accion.automatizacion.nombre}»: {texto}'[:500]})


def _aprobar_paso_de_regla(conversacion, detalle):
    from automatizacion.models import AccionAutomatizacion
    from automatizacion.motor import dueno_de_usuario, ejecutar_accion
    accion = (AccionAutomatizacion.objects.filter(pk=detalle['accion_regla_id'], status=True,
                                                  automatizacion__status=True)
              .select_related('automatizacion').first())
    if accion is None or dueno_de_usuario(accion.automatizacion.usuario_id) != conversacion.contacto.sesion.usuario_id:
        raise ValueError('Esa regla ya no existe.')
    ok, texto = ejecutar_accion(accion, {**(detalle.get('contexto') or {}), 'conversacion_id': conversacion.pk})
    if not ok:
        raise ValueError(f'No se pudo hacer: {texto}')
    return texto


def avisar_respuesta_del_asesor(conversacion, mensaje, origen):
    """Lote 7: dispara «El asesor respondió» para las reglas (desde la bandeja, el teléfono por QR o la app en Meta).
    Lleva si es su primera respuesta en la conversación. Si ninguna regla escucha este evento no consulta la base.
    Nunca falla: es un aviso."""
    try:
        from django.db.models import Q
        from automatizacion.motor import disparar, eventos_con_reglas
        from automatizacion.reglas import EVENTO_ASESOR_RESPONDIO
        from .models import MensajeWhatsApp
        if EVENTO_ASESOR_RESPONDIO not in eventos_con_reglas():
            return
        contacto = conversacion.contacto
        sesion = contacto.sesion
        hubo_otra = (MensajeWhatsApp.objects.filter(conversacion=conversacion, ia_generado=False, es_automatico=False)
                     .filter(Q(agente__isnull=False) | Q(remitente__in=[sesion.numero or '', '']))
                     .exclude(pk=getattr(mensaje, 'pk', None)).exists())
        disparar(EVENTO_ASESOR_RESPONDIO, {
            'conversacion_id': conversacion.pk, 'contacto_id': contacto.pk,
            'contacto_nombre': contacto.contacto_nombre or '', 'numero': contacto.contacto_numero or '',
            'canal': contacto.canal or '', 'sesion_id': sesion.pk, 'sesion': sesion.nombre or '',
            'texto': (getattr(mensaje, 'mensaje', '') or '')[:1000], 'origen': origen,
            'primera_respuesta': 'no' if hubo_otra else 'si',
        }, usuario=sesion.usuario_id)
    except Exception:
        logger.exception('No se pudo avisar la respuesta del asesor conv=%s', getattr(conversacion, 'pk', None))


def barra_quien_atiende(conversacion, usuario=None):
    """Lote 8: la barra «Quién atiende y por qué» del chat abierto en la bandeja. Sale de la misma decisión que el
    mensaje entrante (`quien_atiende`), así que dice lo que pasará con el próximo mensaje del cliente. Devuelve
    {'motivo', 'titulo', 'detalle', 'accion' ('pausar', 'devolver' o ''), 'accion_texto', 'tono' ('bot', 'humano'
    o 'nadie')}. `usuario` es quien mira la bandeja: si la atiende él, dice «lo atiendes tú». Igual con WhatsApp QR
    (Baileys), Meta e Instagram."""
    from django.utils.translation import gettext as _
    from crm.topes_ia import tiene_claves
    sesion = conversacion.contacto.sesion
    agente = sesion.agente_ia
    decision = quien_atiende(sesion, conversacion, bool(agente and tiene_claves(agente)))
    nombre = getattr(agente, 'nombre', '') or _('el Asistente')
    asesor = conversacion.asignado_a
    pausar, devolver = (_('Pausar asistente'), 'pausar'), (_('Devolver al bot'), 'devolver')
    textos = {
        ASISTENTE: (_('Responde el Asistente'), _('%(nombre)s contesta solo los mensajes del cliente.') % {
            'nombre': nombre}, pausar, 'bot'),
        ASISTENTE_BORRADOR: (_('El Asistente prepara borradores: tú los envías'),
                             _('Modo Sugerir: nada sale al cliente sin que lo envíes.'), pausar, 'bot'),
        MENU: (_('Menú del chat'), _('Contesta el menú del chat de la cuenta.'), pausar, 'bot'),
        MENU_Y_ASISTENTE: (_('Menú del chat y Asistente'),
                           _('El menú contesta primero; lo que no sea del menú lo responde %(nombre)s.') % {
                               'nombre': nombre}, pausar, 'bot'),
        PAUSADO: (_('Pausado: lo atiendes tú') if asesor and usuario is not None and asesor.pk == usuario.pk
                  else _('Pausado: lo atiende %(asesor)s') % {'asesor': asesor.get_full_name() or asesor.username}
                  if asesor else _('Pausado: sin asesor asignado'),
                  _('Nadie automático contesta en esta conversación.'), devolver, 'humano'),
        SIN_ASISTENTE: (_('Nadie responde automáticamente: la cuenta no tiene un Asistente listo'),
                        _('Elige un Asistente con claves en Asistente › Canales y horario.'), ('', ''), 'nadie'),
        CUENTA_APAGADA: (_('Nadie responde automáticamente: la cuenta tiene el Asistente apagado'),
                         _('Los mensajes quedan en la bandeja para tu equipo.'), ('', ''), 'nadie'),
    }
    titulo, detalle, (accion_texto, accion), tono = textos[decision.motivo]
    return {'motivo': decision.motivo, 'titulo': titulo, 'detalle': detalle, 'accion': accion,
            'accion_texto': accion_texto, 'tono': tono}


def asignar_a_quien_pausa(conversacion, usuario):
    """Lote 8 (decisión del dueño): quien pulsa «Pausar asistente» queda asignado si la conversación no tiene asesor;
    si ya tiene otro, no se le quita. Como la asignación manual de la bandeja: bloqueo de fila, fecha e historial.
    No se notifica a sí mismo ni le escribe al cliente. Devuelve True si lo asignó."""
    from django.utils import timezone
    from .models import ConversacionWhatsApp, HistorialAsignacion
    with transaction.atomic():
        fila = ConversacionWhatsApp.objects.select_for_update().get(pk=conversacion.pk)
        if fila.asignado_a_id is not None:
            conversacion.asignado_a = fila.asignado_a
            return False
        fila.asignado_a = usuario
        fila.fecha_asignacion = timezone.now()
        fila.save(update_fields=['asignado_a', 'fecha_asignacion'])
        HistorialAsignacion.objects.create(conversacion=fila, asignado_a=usuario, asignado_por=usuario,
                                           nota=fila.nota_interna or '')
    conversacion.asignado_a = usuario
    conversacion.fecha_asignacion = fila.fecha_asignacion
    return True


def cambiar_quien_atiende(conversacion, hacer, usuario):
    """Lote 8: el botón de la barra. «pausar» deja la conversación a quien lo pulsa (si no tenía asesor;
    `asignar_a_quien_pausa`) y pausa el bot y el menú en curso (`pasar_a_humano` sin el asignador automático);
    «devolver» la devuelve al bot (`devolver_al_bot`). Devuelve la barra nueva."""
    if hacer == 'pausar':
        if barra_quien_atiende(conversacion, usuario)['accion'] != 'pausar':
            raise ValueError('El bot ya no contesta esta conversación. Recarga la conversación.')
        asignar_a_quien_pausa(conversacion, usuario)
        pasar_a_humano(conversacion, motivo='bandeja', asignar=False)
    elif hacer == 'devolver':
        if barra_quien_atiende(conversacion, usuario)['accion'] != 'devolver':
            raise ValueError('Esta conversación ya no está pausada. Recarga la conversación.')
        devolver_al_bot(conversacion)
    else:
        raise ValueError('Acción no reconocida.')
    return barra_quien_atiende(conversacion, usuario)


NOTA_CHAT_WEB = 'Chat web sin canal de salida: el asistente le contesta igual al visitante.'


def quien_atiende_chat_web(agente, session_id, ia_activa):
    """Lote 9 (alternativa mínima, decisión del dueño): el mensaje del chat web pasa por la misma decisión
    (`quien_atiende`) y deja la misma traza, con la cuenta «Cotizador Web» y la conversación del lead si existen. La
    decisión no se aplica: el widget no tiene canal de salida para el asesor y el asistente contesta como siempre; si
    la decisión dice otra cosa (pausado, borrador, menú, cuenta apagada) la traza lleva `aplicado: False` y la nota.
    Devuelve (decision, sesion o None, conversacion del lead o None). Nunca falla."""
    from types import SimpleNamespace
    try:
        from crm.lead_panel import conversacion_del_lead, sesion_web_existente
        sesion = sesion_web_existente(agente)
        conversacion = conversacion_del_lead(sesion, session_id) if sesion is not None and session_id else None
        decision = quien_atiende(sesion or SimpleNamespace(modo_bot='ia'),
                                 conversacion or SimpleNamespace(ai_activo=True), ia_activa,
                                 sugerir=None if sesion is not None else False)
        aplicado = decision.motivo == ASISTENTE
        extra = {'canal': 'chat_web', 'aplicado': aplicado}
        if not aplicado:
            extra['nota'] = NOTA_CHAT_WEB
        registrar_quien_atiende(decision, sesion, conversacion, None, f'web:{session_id or "sin-sesion"}', extra)
        return decision, sesion, conversacion
    except Exception:
        logger.exception('Chat web: no se pudo registrar quién atiende (agente %s)', getattr(agente, 'pk', None))
        return None, None, None


def disparar_chat_web(conversacion, texto, decision, primer_mensaje=False):
    """Lote 9: «El cliente escribió» para las reglas desde el chat web, solo con la conversación del lead (sin
    contacto los pasos de las reglas no tienen a quién aplicarse). `disparar` no consulta la base si ninguna regla
    lo escucha y nunca falla."""
    if conversacion is None:
        return
    from automatizacion.motor import disparar
    from automatizacion.reglas import EVENTO_MENSAJE_RECIBIDO
    contacto = conversacion.contacto
    sesion = contacto.sesion
    disparar(EVENTO_MENSAJE_RECIBIDO, {
        'conversacion_id': conversacion.pk, 'contacto_id': contacto.pk,
        'contacto_nombre': contacto.contacto_nombre or '', 'numero': contacto.contacto_numero or '',
        'canal': 'chat_web', 'sesion_id': sesion.pk, 'sesion': sesion.nombre or '',
        'texto': (texto or '')[:1000], 'primer_mensaje': 'si' if primer_mensaje else 'no',
        'quien': getattr(decision, 'motivo', ''),
    }, usuario=sesion.usuario_id)
