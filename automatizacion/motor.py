"""Motor: evalúa disparadores y ejecuta acciones.

Dos puntos de entrada:

    disparar(evento, contexto, usuario)   → lo llama el código de dominio cuando pasa algo;
                                            `usuario` es el dueño de los datos del evento
    procesar_pendientes()        → lo llama el cron cada minuto

`disparar` NO ejecuta nada de forma síncrona: crea la ejecución y vuelve. Así un
webhook lento o un envío caído nunca bloquean el flujo que disparó el evento
(guardar un contacto, cerrar una conversación). El cron hace el trabajo real.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.html import escape

from .models import (
    ACCION_AGREGAR_ETIQUETA,
    ACCION_ASIGNAR_ASESOR,
    ACCION_CREAR_REGISTRO,
    ACCION_ENVIAR_EMAIL,
    ACCION_ENVIAR_WHATSAPP,
    ACCION_ESPERAR,
    ACCION_NOTIFICAR,
    ACCION_WEBHOOK,
    ESTADO_COMPLETADA,
    ESTADO_ESPERANDO,
    ESTADO_FALLIDA,
    ESTADO_PENDIENTE,
    Automatizacion,
    EjecucionAutomatizacion,
    LogAutomatizacion,
)

logger = logging.getLogger(__name__)

MAX_INTENTOS = 3


# ---------------------------------------------------------------------------
# Condiciones
# ---------------------------------------------------------------------------

def _valor_contexto(contexto, ruta):
    """Lee `cliente.nombre` de un dict anidado. Devuelve None si no existe."""
    actual = contexto
    for parte in str(ruta or '').split('.'):
        if isinstance(actual, dict):
            actual = actual.get(parte)
        else:
            return None
    return actual


def _cumple(condicion, contexto):
    campo = condicion.get('campo')
    operador = condicion.get('operador') or 'igual'
    esperado = condicion.get('valor')
    actual = _valor_contexto(contexto, campo)

    if operador == 'existe':
        return actual not in (None, '', [], {})
    if operador == 'vacio':
        return actual in (None, '', [], {})

    if operador in ('mayor', 'menor'):
        try:
            a, b = float(actual), float(esperado)
        except (TypeError, ValueError):
            return False
        return a > b if operador == 'mayor' else a < b

    texto_actual = '' if actual is None else str(actual).strip().lower()
    texto_esperado = '' if esperado is None else str(esperado).strip().lower()

    if operador == 'igual':
        return texto_actual == texto_esperado
    if operador == 'distinto':
        return texto_actual != texto_esperado
    if operador == 'contiene':
        return texto_esperado in texto_actual
    if operador == 'no_contiene':
        return texto_esperado not in texto_actual
    if operador == 'contiene_alguna':
        # Lote 7: palabras separadas por coma; basta una («precio, cuánto, costo»).
        return any(palabra.strip() and palabra.strip() in texto_actual for palabra in texto_esperado.split(','))
    return False


def cumple_condiciones(automatizacion, contexto):
    """Todas las condiciones deben cumplirse. Sin condiciones, siempre pasa."""
    condiciones = automatizacion.condiciones or []
    if not condiciones:
        return True
    try:
        return all(_cumple(c, contexto) for c in condiciones)
    except Exception as ex:
        logger.warning('Automatización %s: no se pudieron evaluar las condiciones: %s',
                       automatizacion.id, ex)
        return False


# ---------------------------------------------------------------------------
# Dueño (organización) de los datos
# ---------------------------------------------------------------------------

def dueno_de_usuario(usuario_id):
    """Id del dueño de la organización de `usuario_id`: él si tiene sesiones propias, si no el dueño de su
    membresía más antigua (la misma regla que los colores de la organización, `crm.tema_resolucion`)."""
    from crm.tema_resolucion import calcular_dueno
    return calcular_dueno(usuario_id) if usuario_id else None


def dueno_de_contacto(contacto):
    """Dueño de la sesión del contacto (`sesion.usuario`), o None si no se puede saber."""
    return getattr(getattr(contacto, 'sesion', None), 'usuario_id', None)


def equipo_del_dueno(dueno_id):
    """Ids del dueño y de los miembros activos de sus sesiones activas (PerfilSesionWhatsApp)."""
    from whatsapp.models import PerfilSesionWhatsApp
    ids = set(
        PerfilSesionWhatsApp.objects
        .filter(status=True, sesion__status=True, sesion__usuario_id=dueno_id)
        .values_list('usuario_id', flat=True)
    )
    ids.add(dueno_id)
    return ids


def _dueno_de_accion(accion):
    return dueno_de_usuario(accion.automatizacion.usuario_id)


# ---------------------------------------------------------------------------
# Disparo
# ---------------------------------------------------------------------------

EVENTOS_FRECUENTES = ('mensaje_recibido', 'asesor_respondio')
CLAVE_EVENTOS_ACTIVOS = 'automatizacion:eventos_activos'


def eventos_con_reglas():
    """Eventos con alguna regla encendida (de cualquier organización), en el estado compartido entre procesos. Lote 7:
    «El cliente escribió» y «El asesor respondió» llegan con cada mensaje y, si ninguna regla los escucha, no consultan
    la base. Se borra al guardar o borrar una regla (`signals.py`); dura cinco minutos."""
    from whatsapp import estado_compartido
    eventos = estado_compartido.get(CLAVE_EVENTOS_ACTIVOS)
    if eventos is None:
        eventos = sorted(set(Automatizacion.objects.filter(activo=True, status=True)
                             .values_list('evento', flat=True)))
        estado_compartido.set(CLAVE_EVENTOS_ACTIVOS, eventos, ttl=300)
    return eventos


def disparar(evento, contexto=None, usuario=None):
    """Crea una ejecución por cada automatización activa del dueño de los datos que matchee.

    `usuario` es el dueño de los datos del evento (el `usuario` de la sesión del contacto, o el dueño del objeto
    personalizado), como objeto o id. Solo corren las automatizaciones cuya organización (`dueno_de_usuario` de
    su `usuario`) es ese dueño. Sin dueño no corre ninguna: nunca las de todos los clientes.

    Nunca lanza: un fallo acá no puede romper el flujo de negocio que lo llamó
    (guardar un contacto, cerrar una conversación). Devuelve cuántas se crearon.
    """
    contexto = contexto or {}
    creadas = 0
    dueno_id = getattr(usuario, 'pk', usuario)
    if not dueno_id:
        logger.warning('Evento %s sin dueño: no se dispara ninguna automatización.', evento)
        return 0
    try:
        if evento in EVENTOS_FRECUENTES and evento not in eventos_con_reglas():
            return 0
    except Exception:
        logger.exception('No se pudo leer qué eventos tienen reglas; se consulta la base')
    try:
        # Punto de guardado: se llama dentro de la transacción del webhook o de la petición (ATOMIC_REQUESTS).
        # Sin él, un error de base tragado aquí dejaba esa transacción inservible para el código que sigue.
        with transaction.atomic():
            qs = Automatizacion.objects.filter(evento=evento, activo=True, status=True,
                                               usuario_id__in=equipo_del_dueno(dueno_id))

            for automatizacion in qs:
                if dueno_de_usuario(automatizacion.usuario_id) != dueno_id:
                    continue
                if not cumple_condiciones(automatizacion, contexto):
                    continue
                if not automatizacion.acciones_activas().exists():
                    continue
                EjecucionAutomatizacion.objects.create(
                    automatizacion=automatizacion,
                    contexto=contexto,
                    estado=ESTADO_PENDIENTE,
                    ejecutar_en=timezone.now(),
                )
                Automatizacion.objects.filter(pk=automatizacion.pk).update(
                    total_ejecuciones=F('total_ejecuciones') + 1,
                    ultima_ejecucion=timezone.now(),
                )
                creadas += 1
    except Exception as ex:
        logger.exception('No se pudo disparar el evento %s: %s', evento, ex)
        return 0
    return creadas


# ---------------------------------------------------------------------------
# Ejecución de acciones
# ---------------------------------------------------------------------------

def _contacto_de(contexto, dueno_id):
    """Contacto del evento, solo si es de una sesión del dueño de la automatización."""
    from whatsapp.models import Contacto
    cid = contexto.get('contacto_id')
    if not cid or not dueno_id:
        return None
    return Contacto.objects.filter(pk=cid, status=True, sesion__usuario_id=dueno_id).first()


def _interpolar(texto, contexto):
    """Reemplaza {{campo}} por su valor del contexto.

    Deliberadamente simple: sin lógica ni filtros. Un placeholder que no existe
    se reemplaza por vacío en vez de romper el envío.
    """
    import re
    def sustituir(m):
        valor = _valor_contexto(contexto, m.group(1).strip())
        return '' if valor is None else str(valor)
    return re.sub(r'\{\{([^}]+)\}\}', sustituir, texto or '')


def _accion_enviar_whatsapp(accion, contexto):
    contacto = _contacto_de(contexto, _dueno_de_accion(accion))
    if not contacto:
        return False, 'El evento no trae un contacto al que escribirle.'
    texto = _interpolar((accion.parametros or {}).get('mensaje') or '', contexto)
    if not texto.strip():
        return False, 'El mensaje quedó vacío.'

    from whatsapp.services import get_whatsapp_service
    sesion = contacto.sesion
    servicio = get_whatsapp_service(sesion)
    res = servicio.send_text_message(sesion.session_id, contacto.from_number, texto)
    if isinstance(res, dict) and res.get('error'):
        return False, str(res.get('error'))[:400]
    return True, f'Mensaje enviado a {contacto.from_number}.'


def _accion_enviar_email(accion, contexto):
    p = accion.parametros or {}
    # `Contacto` no tiene campo email, así que el destinatario sale del
    # parámetro — literal o interpolado desde el contexto del evento
    # (ej. "{{cliente.email}}" cuando el evento lo trae).
    destino = _interpolar(p.get('destinatario') or '', contexto).strip()
    if not destino:
        return False, 'No hay destinatario para el correo. Indica uno en la acción.'

    from core.email_config import send_html_mail
    asunto = _interpolar(p.get('asunto') or 'Notificación', contexto)
    cuerpo = _interpolar(p.get('cuerpo') or '', contexto)
    send_html_mail(asunto, 'email/email_default.html', {'contenido': cuerpo}, [destino], [])
    return True, f'Correo encolado a {destino}.'


def _accion_agregar_etiqueta(accion, contexto):
    dueno_id = _dueno_de_accion(accion)
    contacto = _contacto_de(contexto, dueno_id)
    if not contacto:
        return False, 'El evento no trae un contacto que etiquetar.'
    nombre = _interpolar((accion.parametros or {}).get('etiqueta') or '', contexto).strip()
    if not nombre:
        return False, 'No se indicó qué etiqueta agregar.'

    from whatsapp.models import EtiquetaContacto
    etiqueta = EtiquetaContacto.objects.filter(nombre__iexact=nombre, status=True,
                                                usuario_creacion_id__in=equipo_del_dueno(dueno_id)).first()
    if not etiqueta:
        return False, f'No existe la etiqueta «{nombre}». Creala primero en Etiquetas.'
    contacto.etiquetas.add(etiqueta)
    return True, f'Etiqueta «{etiqueta.nombre}» agregada.'


def _accion_asignar_asesor(accion, contexto):
    conv_id = contexto.get('conversacion_id')
    if not conv_id:
        return False, 'El evento no trae una conversación que asignar.'

    from whatsapp.models import ConversacionWhatsApp
    conv = ConversacionWhatsApp.objects.filter(pk=conv_id, status=True,
                                               contacto__sesion__usuario_id=_dueno_de_accion(accion)).first()
    if not conv:
        return False, 'No se encontró la conversación.'

    if conv.asignado_a_id:
        return True, f'Ya estaba asignada a {conv.asignado_a}.'
    # `candidatos_ordenados` devuelve pares (usuario, carga): se usa el mismo asignador que el handoff del chat,
    # que además bloquea la fila, deja historial y avisa al asesor. Sin mensaje al cliente, como antes.
    from crm.helpers_asignacion import auto_asignar_agente
    asesor = auto_asignar_agente(conv, motivo='automatizacion', avisar_cliente=False)
    if not asesor:
        return False, 'No hay asesores disponibles.'
    return True, f'Asignada a {asesor}.'


def _accion_webhook(accion, contexto):
    import requests
    p = accion.parametros or {}
    url = (p.get('url') or '').strip()
    if not url.startswith(('http://', 'https://')):
        return False, 'La URL del webhook no es válida.'
    try:
        from core.red_segura import peticion_segura
        r = peticion_segura('POST', url, json=contexto, timeout=15)
        if r.status_code >= 400:
            return False, f'El webhook respondió {r.status_code}.'
        return True, f'Webhook llamado ({r.status_code}).'
    except Exception as ex:
        return False, f'No se pudo llamar al webhook: {ex}'


def _accion_notificar(accion, contexto):
    p = accion.parametros or {}
    mensaje = _interpolar(p.get('mensaje') or '', contexto)
    if not mensaje.strip():
        return False, 'El mensaje de la notificación quedó vacío.'
    try:
        from seguridad.models import Notificacion
        from autenticacion.models import Usuario
        # Solo el dueño de la automatización o un miembro de su equipo: nunca otro usuario de la plataforma.
        destino = Usuario.objects.filter(pk__in=equipo_del_dueno(_dueno_de_accion(accion)),
                                         pk=p.get('usuario_id'), is_active=True).first()
        if not destino:
            return False, 'No se encontró al usuario a notificar.'
        Notificacion.objects.create(
            destinatario=destino,
            titulo=(p.get('titulo') or 'Automatización')[:300],
            cuerpo=escape(mensaje[:4000]),
            url=(p.get('url') or '')[:300] or None,
        )
        return True, f'Notificación enviada a {destino}.'
    except Exception as ex:
        return False, f'No se pudo notificar: {ex}'


def _accion_crear_registro(accion, contexto):
    """Crea un registro de un objeto personalizado con valores interpolados.

    Cierra el circuito entre las dos apps: un evento del CRM puede materializar
    una ficha en la entidad que el usuario se definió (una Oportunidad, un
    Expediente). Los valores pasan por la misma validación que el formulario,
    así que un tipo mal armado se reporta en vez de guardarse torcido.
    """
    from objetos.models import ObjetoPersonalizado, RegistroPersonalizado

    p = accion.parametros or {}
    slug = (p.get('objeto_slug') or '').strip()
    if not slug:
        return False, 'No se indicó a qué objeto agregar el registro.'

    objeto = ObjetoPersonalizado.objects.filter(
        slug=slug, status=True, usuario_id__in=equipo_del_dueno(_dueno_de_accion(accion))).first()
    if not objeto:
        return False, f'No existe el objeto «{slug}».'

    # Los valores llegan como {clave: plantilla}; cada plantilla se interpola
    # contra el contexto del evento antes de validarse.
    crudos = {}
    for clave, plantilla in (p.get('valores') or {}).items():
        crudos[clave] = _interpolar(str(plantilla), contexto)

    # Validación completa, no parcial: si la acción no mapeó un campo
    # obligatorio hay que avisarlo, no crear una ficha a medias que después
    # nadie sabe de dónde salió ni por qué está incompleta.
    limpios, errores = objeto.validar_datos(crudos, parcial=False)
    if errores:
        detalle = '; '.join(f'{k}: {v}' for k, v in errores.items())
        return False, f'No se pudo crear el {objeto.nombre_singular.lower()}: {detalle}'

    registro = RegistroPersonalizado.objects.create(objeto=objeto, datos=limpios)
    return True, f'{objeto.nombre_singular} #{registro.id} creado.'


def _conversacion_de(accion, contexto):
    from .reglas import conversacion_del_contexto
    return conversacion_del_contexto(contexto, _dueno_de_accion(accion))


def _accion_mover_negocio(accion, contexto):
    """Lote 7: mueve el negocio a una etapa de un embudo de la organización (`notas_actividades.mover_a_etapa`)."""
    from whatsapp.models import ConversacionEnPipeline
    from whatsapp.notas_actividades import mover_a_etapa
    from .reglas import etapas_de
    p = accion.parametros or {}
    dueno = _dueno_de_accion(accion)
    conv = _conversacion_de(accion, contexto)
    if not conv:
        return False, 'El evento no trae una conversación con negocio que mover.'
    etapas = etapas_de(equipo_del_dueno(dueno))
    etapa = etapas.filter(pk=p.get('etapa_id') or 0).first()
    if not etapa:
        return False, 'La etapa ya no existe en tus embudos.'
    if p.get('solo_si_no_esta') and ConversacionEnPipeline.objects.filter(
            status=True, conversacion=conv, etapa__pipeline_id=etapa.pipeline_id).exists():
        return True, 'El negocio ya estaba en ese embudo: no se movió.'
    desde = etapas.filter(pk=p['desde_etapa_id']).first() if p.get('desde_etapa_id') else None
    if p.get('desde_etapa_id') and not desde:
        return False, 'La etapa de origen ya no existe en tus embudos.'
    _card, texto = mover_a_etapa(conv, etapa, usuario=None, motivo=f'Regla «{accion.automatizacion.nombre}»',
                                 solo_desde=desde)
    return True, texto


def _accion_pasar_a_humano(accion, contexto):
    """Lote 7: el paso a un asesor único del lote 6 (`funciones_atencion.pasar_a_humano`), sin aviso al cliente."""
    from whatsapp.funciones_atencion import pasar_a_humano
    conv = _conversacion_de(accion, contexto)
    if not conv:
        return False, 'El evento no trae una conversación que pasar a un asesor.'
    asesor = pasar_a_humano(conv, motivo=f'Regla «{accion.automatizacion.nombre}»',
                            asignacion={'motivo': 'automatizacion', 'avisar_cliente': False,
                                        'avisar_si_ya_asignado': True})
    if asesor is None:
        return True, 'No hay asesores disponibles: el bot sigue atendiendo.'
    return True, f'La atiende {asesor.get_full_name() or asesor.username}; el bot quedó en pausa.'


def _accion_devolver_al_bot(accion, contexto):
    """Lote 7: la vuelta al bot única del lote 6 (`funciones_atencion.devolver_al_bot`)."""
    from whatsapp.funciones_atencion import devolver_al_bot
    conv = _conversacion_de(accion, contexto)
    if not conv:
        return False, 'El evento no trae una conversación que devolver al bot.'
    devolver_al_bot(conv)
    return True, 'El bot vuelve a atender la conversación.'


def _accion_iniciar_menu(accion, contexto):
    """Lote 8: arranca el menú del chat elegido (o el de la cuenta) por el camino del motor de menús
    (`reiniciar_flujo_tradicional`). Con el bot pausado no hace nada: el menú no le habla encima al asesor."""
    from crm.motor_flujo_chatbot import reiniciar_flujo_tradicional
    from .reglas import menus_de
    p = accion.parametros or {}
    conv = _conversacion_de(accion, contexto)
    if not conv:
        return False, 'El evento no trae una conversación donde iniciar el menú.'
    menu = None
    if p.get('departamento_id'):
        dueno = _dueno_de_accion(accion)
        menu = menus_de(dueno, equipo_del_dueno(dueno)).filter(pk=p['departamento_id']).first()
        if menu is None:
            return False, 'Ese menú del chat ya no existe en tu organización.'
    if not conv.ai_activo:
        return True, 'La conversación está pausada: no se inició el menú.'
    resultado = reiniciar_flujo_tradicional(conv, depto=menu)
    if getattr(resultado, 'error', ''):
        return True, f'No se inició el menú: {resultado.error}'
    return True, f'Menú del chat {("«" + menu.nombre + "» ") if menu else ""}iniciado.'


def _accion_pausar_asistente(accion, contexto):
    """Lote 8: pausa el asistente por el camino único (`pasar_a_humano`), sin asignar a nadie salvo que la regla
    lo pida."""
    from whatsapp.funciones_atencion import pasar_a_humano
    conv = _conversacion_de(accion, contexto)
    if not conv:
        return False, 'El evento no trae una conversación que pausar.'
    asignar = bool((accion.parametros or {}).get('asignar'))
    asesor = pasar_a_humano(conv, motivo=f'regla:{accion.automatizacion.nombre}', asignar=asignar,
                            asignacion={'motivo': 'automatizacion', 'avisar_cliente': False,
                                        'avisar_si_ya_asignado': True}, pausar_sin_asesor=True)
    if asesor:
        return True, f'Asistente pausado; la atiende {asesor.get_full_name() or asesor.username}.'
    return True, 'Asistente pausado.' + (' No había asesores disponibles para asignar.' if asignar else '')


EJECUTORES = {
    ACCION_ENVIAR_WHATSAPP: _accion_enviar_whatsapp,
    ACCION_ENVIAR_EMAIL: _accion_enviar_email,
    ACCION_AGREGAR_ETIQUETA: _accion_agregar_etiqueta,
    ACCION_ASIGNAR_ASESOR: _accion_asignar_asesor,
    ACCION_CREAR_REGISTRO: _accion_crear_registro,
    ACCION_WEBHOOK: _accion_webhook,
    ACCION_NOTIFICAR: _accion_notificar,
    'mover_negocio': _accion_mover_negocio,
    'pasar_a_humano': _accion_pasar_a_humano,
    'devolver_al_bot': _accion_devolver_al_bot,
    'iniciar_menu': _accion_iniciar_menu,
    'pausar_asistente': _accion_pausar_asistente,
}


def ejecutar_accion(accion, contexto):
    """Hace un paso de verdad, sin mirar el modo Sugerir. Lo usa el asesor al aprobar una propuesta de una regla."""
    ejecutor = EJECUTORES.get(accion.tipo)
    if not ejecutor:
        return False, 'Tipo de acción desconocido.'
    return ejecutor(accion, contexto or {})


def _proponer_si_sugerir(accion, contexto):
    """Lote 7: en una cuenta en modo «Sugerir», un paso que escribe o envía queda como propuesta para el asesor
    (`funciones_atencion.registrar_propuesta_de_regla`). Devuelve None si hay que hacerlo, o (ok, detalle)."""
    from crm.funciones_asistente import es_sugerir
    from .reglas import ACCIONES_QUE_ESCRIBEN, describir_accion
    if accion.tipo not in ACCIONES_QUE_ESCRIBEN:
        return None
    conv = _conversacion_de(accion, contexto)
    contacto = conv.contacto if conv else _contacto_de(contexto, _dueno_de_accion(accion))
    sesion = getattr(contacto, 'sesion', None)
    if sesion is None or not es_sugerir(sesion):
        return None
    if conv is None:
        return True, 'Cuenta en modo Sugerir y sin conversación donde proponerlo: no se hizo.'
    from whatsapp.funciones_atencion import registrar_propuesta_de_regla
    texto = describir_accion(accion, contexto)
    registrar_propuesta_de_regla(conv, accion, contexto, texto)
    return True, f'Propuesta para el asesor: {texto}'


def _log(ejecucion, accion_tipo, ok, detalle):
    try:
        LogAutomatizacion.objects.create(
            ejecucion=ejecucion, accion=accion_tipo, ok=ok, detalle=str(detalle)[:2000]
        )
    except Exception:
        logger.exception('No se pudo registrar el log de la ejecución %s', ejecucion.id)


def ejecutar(ejecucion):
    """Corre la ejecución desde `indice_accion` hasta terminar o toparse con un
    `esperar`. Devuelve el estado final."""
    acciones = list(ejecucion.automatizacion.acciones_activas())

    while ejecucion.indice_accion < len(acciones):
        accion = acciones[ejecucion.indice_accion]

        if accion.tipo == ACCION_ESPERAR:
            demora = accion.demora()
            # Se avanza el índice ANTES de dormir: al retomar no se vuelve a
            # esperar el mismo paso.
            ejecucion.indice_accion += 1
            ejecucion.estado = ESTADO_ESPERANDO
            ejecucion.ejecutar_en = timezone.now() + demora
            ejecucion.save(update_fields=['indice_accion', 'estado', 'ejecutar_en'])
            _log(ejecucion, ACCION_ESPERAR, True, f'Retoma el {ejecucion.ejecutar_en:%Y-%m-%d %H:%M}.')
            return ESTADO_ESPERANDO

        ejecutor = EJECUTORES.get(accion.tipo)
        if not ejecutor:
            _log(ejecucion, accion.tipo, False, 'Tipo de acción desconocido.')
            ejecucion.indice_accion += 1
            continue

        try:
            propuesta = _proponer_si_sugerir(accion, ejecucion.contexto or {})
            ok, detalle = propuesta if propuesta is not None else ejecutor(accion, ejecucion.contexto or {})
        except Exception as ex:
            logger.exception('Acción %s falló en la ejecución %s', accion.tipo, ejecucion.id)
            ok, detalle = False, f'Error inesperado: {ex}'

        _log(ejecucion, accion.tipo, ok, detalle)

        if not ok:
            # Una acción fallida no cancela la automatización entera: se
            # reintenta la ejecución completa desde este paso hasta MAX_INTENTOS.
            ejecucion.intentos += 1
            ejecucion.error = str(detalle)[:1000]
            if ejecucion.intentos >= MAX_INTENTOS:
                ejecucion.estado = ESTADO_FALLIDA
                ejecucion.save(update_fields=['intentos', 'error', 'estado'])
                return ESTADO_FALLIDA
            # Backoff lineal: 10, 20, 30 minutos.
            ejecucion.estado = ESTADO_ESPERANDO
            ejecucion.ejecutar_en = timezone.now() + timedelta(minutes=10 * ejecucion.intentos)
            ejecucion.save(update_fields=['intentos', 'error', 'estado', 'ejecutar_en'])
            return ESTADO_ESPERANDO

        ejecucion.indice_accion += 1
        ejecucion.save(update_fields=['indice_accion'])

    ejecucion.estado = ESTADO_COMPLETADA
    ejecucion.save(update_fields=['estado'])
    return ESTADO_COMPLETADA


def procesar_pendientes(limite=100):
    """Levanta las ejecuciones vencidas. Lo llama el cron.

    Se toma cada una con `select_for_update(skip_locked=True)` para que dos
    corridas solapadas del cron no procesen la misma ejecución dos veces.
    """
    ahora = timezone.now()
    procesadas = {'completadas': 0, 'esperando': 0, 'fallidas': 0}

    ids = list(
        EjecucionAutomatizacion.objects
        .filter(estado__in=[ESTADO_PENDIENTE, ESTADO_ESPERANDO],
                ejecutar_en__lte=ahora, status=True)
        .order_by('ejecutar_en')
        .values_list('id', flat=True)[:limite]
    )

    for ejecucion_id in ids:
        try:
            with transaction.atomic():
                ejecucion = (
                    EjecucionAutomatizacion.objects
                    .select_for_update(skip_locked=True)
                    .filter(pk=ejecucion_id,
                            estado__in=[ESTADO_PENDIENTE, ESTADO_ESPERANDO],
                            ejecutar_en__lte=ahora)
                    .first()
                )
                if not ejecucion:
                    continue
                estado = ejecutar(ejecucion)
            if estado == ESTADO_COMPLETADA:
                procesadas['completadas'] += 1
            elif estado == ESTADO_FALLIDA:
                procesadas['fallidas'] += 1
            else:
                procesadas['esperando'] += 1
        except Exception:
            logger.exception('No se pudo procesar la ejecución %s', ejecucion_id)

    return procesadas
