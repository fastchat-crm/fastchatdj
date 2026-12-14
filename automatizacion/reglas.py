"""Reglas útiles (lote 7 de `.ai/docs/propuesta_asistente_ia.md`, 14-dic-2026).

Lo que agrega este lote sobre el motor de siempre (`motor.py`), sin tocar `models.py` ni migraciones (los códigos
nuevos viven aquí; `evento` y `tipo` son textos):

- Disparadores «El cliente escribió» (`mensaje_recibido`, desde `whatsapp/procesar_mensaje.py`, junto a la decisión
  única de `quien_atiende`) y «El asesor respondió» (`asesor_respondio`, bandeja, teléfono por QR y eco de Meta).
- Pasos «Mover el negocio a una etapa», «Pasar a un asesor» (`funciones_atencion.pasar_a_humano`) y «Devolver al
  bot» (`funciones_atencion.devolver_al_bot`): los caminos únicos del lote 6.
- Condición «contiene alguna de» (palabras separadas por coma).
- «Esto es lo que pasará» en palabras, «Probar» que solo simula y reglas listas para usar (plantillas) armadas con las
  etiquetas y embudos de la organización.
- En las cuentas en modo «Sugerir» los pasos que escriben o envían quedan como propuesta para el asesor (`motor.py`).
Igual con WhatsApp QR (Baileys) y con Meta.
"""
from .models import (ACCION_AGREGAR_ETIQUETA, ACCION_ASIGNAR_ASESOR, ACCION_CHOICES, ACCION_CREAR_REGISTRO,
                     ACCION_ENVIAR_EMAIL, ACCION_ENVIAR_WHATSAPP, ACCION_ESPERAR, ACCION_NOTIFICAR, ACCION_WEBHOOK,
                     CAMPOS_POR_EVENTO, EVENTO_CHOICES, OPERADOR_CHOICES, AccionAutomatizacion, Automatizacion)

EVENTO_MENSAJE_RECIBIDO = 'mensaje_recibido'
EVENTO_ASESOR_RESPONDIO = 'asesor_respondio'
ACCION_MOVER_NEGOCIO = 'mover_negocio'
ACCION_PASAR_A_HUMANO = 'pasar_a_humano'
ACCION_DEVOLVER_AL_BOT = 'devolver_al_bot'
ACCION_INICIAR_MENU = 'iniciar_menu'
ACCION_PAUSAR_ASISTENTE = 'pausar_asistente'
OPERADOR_CONTIENE_ALGUNA = 'contiene_alguna'

EVENTOS = ((EVENTO_MENSAJE_RECIBIDO, 'El cliente escribió'), (EVENTO_ASESOR_RESPONDIO, 'El asesor respondió'),
           *EVENTO_CHOICES)
ACCIONES = (*ACCION_CHOICES, (ACCION_MOVER_NEGOCIO, 'Mover el negocio a una etapa'),
            (ACCION_PASAR_A_HUMANO, 'Pasar a un asesor'), (ACCION_DEVOLVER_AL_BOT, 'Devolver al bot'),
            (ACCION_INICIAR_MENU, 'Iniciar menú'), (ACCION_PAUSAR_ASISTENTE, 'Pausar el asistente'))
OPERADORES = (*OPERADOR_CHOICES, (OPERADOR_CONTIENE_ALGUNA, 'contiene alguna de'))
CAMPOS = {
    **CAMPOS_POR_EVENTO,
    EVENTO_MENSAJE_RECIBIDO: [('texto', 'Lo que escribió el cliente'), ('contacto_nombre', 'Nombre del contacto'),
                              ('canal', 'Canal'), ('sesion', 'Nombre de la cuenta'),
                              ('primer_mensaje', 'Es el primer mensaje de la conversación (si/no)'),
                              ('quien', 'Quién contesta (menu, asistente, pausado_por_asesor…)')],
    EVENTO_ASESOR_RESPONDIO: [('texto', 'Lo que escribió el asesor'), ('origen', 'Desde dónde (bandeja, telefono)'),
                              ('primera_respuesta', 'Es la primera respuesta del asesor (si/no)'),
                              ('contacto_nombre', 'Nombre del contacto'), ('sesion', 'Nombre de la cuenta')],
}
ACCIONES_QUE_ESCRIBEN = {ACCION_ENVIAR_WHATSAPP, ACCION_ENVIAR_EMAIL, ACCION_AGREGAR_ETIQUETA, ACCION_ASIGNAR_ASESOR,
                         ACCION_CREAR_REGISTRO, ACCION_WEBHOOK, ACCION_MOVER_NEGOCIO, ACCION_PASAR_A_HUMANO,
                         ACCION_DEVOLVER_AL_BOT, ACCION_INICIAR_MENU, ACCION_PAUSAR_ASISTENTE}
NOTA_SUGERIR = ('En las cuentas en modo Sugerir no lo hace sola: queda como propuesta y el asesor la aprueba en la '
                'bandeja.')
NOTA_TIEMPO = 'Corre sola en menos de un minuto y solo con las conversaciones de tus cuentas.'


class ErrorRegla(ValueError):
    pass


def entero(valor):
    try:
        return int(valor or 0)
    except (TypeError, ValueError):
        return 0


def palabras(valor):
    return [p.strip().lower() for p in str(valor or '').split(',') if p.strip()]


# ---------------------------------------------------------------------------------------------------------------
# Datos de la organización
# ---------------------------------------------------------------------------------------------------------------

def dueno_y_equipo(usuario_id):
    from .motor import dueno_de_usuario, equipo_del_dueno
    dueno = dueno_de_usuario(usuario_id)
    return dueno, equipo_del_dueno(dueno)


def etiquetas_de(equipo):
    from whatsapp.models import EtiquetaContacto
    return EtiquetaContacto.objects.filter(status=True, usuario_creacion_id__in=equipo).order_by('nombre')


def etapas_de(equipo):
    from whatsapp.models import EtapaPipeline
    return (EtapaPipeline.objects.filter(status=True, pipeline__status=True, pipeline__usuario_creacion_id__in=equipo)
            .select_related('pipeline').order_by('pipeline__nombre', 'orden', 'id'))


def menus_de(dueno_id, equipo):
    """Menús del chat (departamentos) de la organización: los creó su equipo o los usa una de sus cuentas. Lote 8."""
    from django.db.models import Q
    from crm.models import DepartamentoChatBot
    ids = DepartamentoChatBot.objects.filter(
        Q(usuario_creacion_id__in=equipo) | Q(sesionwhatsapp__usuario_id=dueno_id)
        | Q(sesiones_default__usuario_id=dueno_id), borrador_de__isnull=True, status=True).values('pk')
    return DepartamentoChatBot.objects.filter(pk__in=ids).order_by('nombre')


def opciones_de_menu(dueno_id, equipo):
    return [{'id': d.pk, 'nombre': d.nombre} for d in menus_de(dueno_id, equipo)]


def opciones_de_etapa(equipo):
    return [{'id': e.pk, 'nombre': f'{e.pipeline.nombre} › {e.nombre}'} for e in etapas_de(equipo)]


def conversacion_del_contexto(contexto, dueno_id):
    """La conversación del evento (o la última del contacto), solo si es de una cuenta del dueño."""
    from whatsapp.models import ConversacionWhatsApp
    base = ConversacionWhatsApp.objects.filter(status=True, contacto__sesion__usuario_id=dueno_id)
    if contexto.get('conversacion_id'):
        return base.filter(pk=contexto['conversacion_id']).select_related('contacto__sesion').first()
    if contexto.get('contacto_id'):
        return base.filter(contacto_id=contexto['contacto_id']).select_related('contacto__sesion').order_by('-id').first()
    return None


# ---------------------------------------------------------------------------------------------------------------
# En palabras
# ---------------------------------------------------------------------------------------------------------------

def _nombre_etapa(etapa_id):
    from whatsapp.models import EtapaPipeline
    etapa = EtapaPipeline.objects.filter(pk=etapa_id).select_related('pipeline').first() if etapa_id else None
    return f'«{etapa.nombre}» del embudo «{etapa.pipeline.nombre}»' if etapa else 'una etapa que ya no existe'


def describir_accion(accion, contexto=None):
    """Una acción en palabras («Esto es lo que pasará»)."""
    from .motor import _interpolar
    p = accion.parametros or {}
    contexto = contexto or {}
    tipo = accion.tipo
    if tipo == ACCION_ESPERAR:
        unidad = {'horas': 'horas', 'dias': 'días'}.get(p.get('unidad'), 'minutos')
        return f'Espera {p.get("cantidad") or 1} {unidad}.'
    if tipo == ACCION_ENVIAR_WHATSAPP:
        return f'Le escribe al cliente: «{_interpolar(p.get("mensaje") or "", contexto)[:200]}».'
    if tipo == ACCION_ENVIAR_EMAIL:
        return f'Envía un correo a {p.get("destinatario") or "nadie (falta el destinatario)"}.'
    if tipo == ACCION_AGREGAR_ETIQUETA:
        return f'Agrega la etiqueta «{p.get("etiqueta") or "sin nombre"}» al contacto.'
    if tipo == ACCION_ASIGNAR_ASESOR:
        return 'Asigna un asesor disponible si la conversación no tiene uno.'
    if tipo == ACCION_CREAR_REGISTRO:
        return f'Crea un registro en «{p.get("objeto_slug") or "un objeto"}».'
    if tipo == ACCION_WEBHOOK:
        return f'Avisa a otro sistema ({p.get("url") or "sin dirección"}).'
    if tipo == ACCION_NOTIFICAR:
        return 'Avisa a una persona de tu equipo dentro de la plataforma.'
    if tipo == ACCION_MOVER_NEGOCIO:
        destino = _nombre_etapa(p.get('etapa_id'))
        if p.get('solo_si_no_esta'):
            return f'Si el negocio todavía no está en ese embudo, lo agrega en {destino}.'
        if p.get('desde_etapa_id'):
            return f'Si el negocio está en {_nombre_etapa(p.get("desde_etapa_id"))}, lo mueve a {destino}.'
        return f'Mueve el negocio a {destino} (si no estaba en el embudo, lo agrega ahí).'
    if tipo == ACCION_PASAR_A_HUMANO:
        return ('Pasa la conversación a un asesor: asigna uno si no tiene y el bot deja de contestar. Si no hay '
                'asesores disponibles, no cambia nada.')
    if tipo == ACCION_DEVOLVER_AL_BOT:
        return 'Devuelve la conversación al bot: vuelve a contestar y el menú empieza de nuevo.'
    if tipo == ACCION_INICIAR_MENU:
        from crm.models import DepartamentoChatBot
        menu = DepartamentoChatBot.objects.filter(pk=p.get('departamento_id')).first() if p.get('departamento_id') \
            else None
        cual = f'«{menu.nombre}»' if menu else ('que ya no existe' if p.get('departamento_id') else 'de la cuenta')
        return (f'Inicia el menú del chat {cual} en la conversación: el cliente recibe su primer mensaje. Si el bot '
                'está pausado o la cuenta no usa menús, no hace nada.')
    if tipo == ACCION_PAUSAR_ASISTENTE:
        return ('Pausa el asistente en la conversación: nadie automático contesta hasta que alguien la devuelva al '
                'bot.' + (' Además asigna un asesor disponible si no tiene uno.' if p.get('asignar') else ''))
    return f'Hace «{tipo}».'


def describir_condicion(condicion, evento):
    """Una condición en palabras, con el nombre del campo del disparador de la regla."""
    campos = dict(CAMPOS.get(evento, []))
    etiqueta = campos.get(condicion.get('campo'), condicion.get('campo') or '')
    campo = etiqueta[:1].lower() + etiqueta[1:]
    operador = condicion.get('operador') or 'igual'
    if operador == OPERADOR_CONTIENE_ALGUNA:
        return f'{campo} contiene alguna de: {", ".join("«" + p + "»" for p in palabras(condicion.get("valor")))}'
    return f'{campo} {dict(OPERADORES).get(operador, operador)} «{condicion.get("valor") or ""}»'.replace(' «»', '')


def que_pasara(automatizacion, acciones=None):
    """«Esto es lo que pasará» de una regla."""
    acciones = list(automatizacion.acciones_activas()) if acciones is None else acciones
    cuando = dict(EVENTOS).get(automatizacion.evento, automatizacion.evento)
    condiciones = [describir_condicion(c, automatizacion.evento) for c in (automatizacion.condiciones or [])]
    lineas = [f'Cuándo: {cuando}' + (f', si {" y ".join(condiciones)}.' if condiciones else '.')]
    lineas += [describir_accion(a) for a in acciones] or ['Todavía no hace nada: agrégale un paso.']
    lineas.append(NOTA_TIEMPO)
    if any(a.tipo in ACCIONES_QUE_ESCRIBEN for a in acciones):
        lineas.append(NOTA_SUGERIR)
    return lineas


def resumen_paso(accion):
    if accion.tipo in (ACCION_MOVER_NEGOCIO, ACCION_PASAR_A_HUMANO, ACCION_DEVOLVER_AL_BOT, ACCION_INICIAR_MENU,
                       ACCION_PAUSAR_ASISTENTE):
        return dict(ACCIONES)[accion.tipo]
    return accion.resumen()


# ---------------------------------------------------------------------------------------------------------------
# Probar: simula y no toca nada
# ---------------------------------------------------------------------------------------------------------------

def contexto_de_prueba(evento, texto):
    texto = (texto or '').strip()
    base = {'contacto_nombre': 'Cliente de prueba', 'numero': '000000000', 'canal': 'whatsapp', 'sesion': 'Tu cuenta'}
    if evento == EVENTO_MENSAJE_RECIBIDO:
        return {**base, 'texto': texto, 'primer_mensaje': 'si', 'quien': 'asistente'}
    if evento == EVENTO_ASESOR_RESPONDIO:
        return {**base, 'texto': texto, 'origen': 'bandeja', 'primera_respuesta': 'si'}
    return {**base, 'texto': texto}


def probar(automatizacion, texto, acciones=None):
    """Con un mensaje de ejemplo: si la regla se activaría y qué haría. No escribe nada."""
    from .motor import _cumple
    contexto = contexto_de_prueba(automatizacion.evento, texto)
    fallan = [describir_condicion(c, automatizacion.evento) for c in (automatizacion.condiciones or [])
              if not _cumple(c, contexto)]
    if fallan:
        return {'se_activa': False, 'lineas': [f'Con este ejemplo la regla no se activa: no se cumple que '
                                               f'{" ni que ".join(fallan)}.']}
    acciones = list(automatizacion.acciones_activas()) if acciones is None else acciones
    return {'se_activa': True, 'lineas': [describir_accion(a, contexto) for a in acciones]
            or ['Se activaría, pero todavía no tiene pasos.']}


# ---------------------------------------------------------------------------------------------------------------
# Reglas listas para usar
# ---------------------------------------------------------------------------------------------------------------

def _embudo(equipo):
    """El embudo por defecto de la organización (o el primero) con sus etapas abiertas en orden."""
    from whatsapp.models import EtapaPipeline, PipelineVenta
    pipeline = (PipelineVenta.objects.filter(status=True, usuario_creacion_id__in=equipo)
                .order_by('-es_default', 'id').first())
    if pipeline is None:
        return None, []
    return pipeline, list(EtapaPipeline.objects.filter(pipeline=pipeline, status=True, es_ganado=False,
                                                       es_perdido=False).order_by('orden', 'id'))


def _etiqueta(nombre, palabras_clave, clave, titulo, para_que):
    return {'clave': clave, 'nombre': titulo, 'para_que': para_que, 'evento': EVENTO_MENSAJE_RECIBIDO,
            'condiciones': [{'campo': 'texto', 'operador': OPERADOR_CONTIENE_ALGUNA, 'valor': palabras_clave}],
            'acciones': [(ACCION_AGREGAR_ETIQUETA, {'etiqueta': nombre})], 'etiqueta': nombre, 'falta': ''}


def catalogo(equipo):
    """Las plantillas para esta organización, con sus etiquetas y su embudo (las de embudo, solo si tiene uno)."""
    plantillas = [
        _etiqueta('Interesado', 'precio, cuánto, cuanto, cuesta, costo, valor', 'precio_interesado',
                  'Etiquetar como «Interesado» cuando pregunta el precio',
                  'Así ves de un vistazo quién está cerca de comprar.'),
        {'clave': 'pide_asesor', 'nombre': 'Pasar a un asesor cuando el cliente lo pide',
         'para_que': 'Si escribe «asesor», «persona» o «humano», un asesor toma la conversación y el bot se calla.',
         'evento': EVENTO_MENSAJE_RECIBIDO,
         'condiciones': [{'campo': 'texto', 'operador': OPERADOR_CONTIENE_ALGUNA,
                          'valor': 'asesor, persona, humano, hablar con alguien'}],
         'acciones': [(ACCION_PASAR_A_HUMANO, {})], 'falta': ''},
        _etiqueta('Soporte', 'reclamo, problema, queja, no funciona, garantía', 'reclamo_soporte',
                  'Etiquetar «Soporte» cuando escribe un reclamo', 'Los reclamos no se pierden entre las ventas.'),
        _etiqueta('Agenda', 'cita, turno, agendar, reservar, horario', 'quiere_cita',
                  'Etiquetar «Agenda» cuando quiere una cita', 'Para darle seguimiento a quien quiere venir.'),
    ]
    pipeline, etapas = _embudo(equipo)
    sin_embudo = 'Necesita un embudo de ventas con al menos dos etapas abiertas (Contactos y ventas › Embudo).'
    if pipeline and etapas:
        plantillas.append({
            'clave': 'asesor_al_embudo', 'nombre': f'Agregar al embudo en «{etapas[0].nombre}» cuando el asesor responde',
            'para_que': f'La primera vez que un asesor contesta, el negocio entra a «{pipeline.nombre}».',
            'evento': EVENTO_ASESOR_RESPONDIO,
            'condiciones': [{'campo': 'primera_respuesta', 'operador': 'igual', 'valor': 'si'}],
            'acciones': [(ACCION_MOVER_NEGOCIO, {'etapa_id': etapas[0].pk, 'solo_si_no_esta': True})], 'falta': ''})
    if pipeline and len(etapas) > 1:
        plantillas.append({
            'clave': 'cotizacion_enviada', 'nombre': f'Mover a «{etapas[1].nombre}» cuando el asesor envía el precio',
            'para_que': f'Si el negocio está en «{etapas[0].nombre}» y el asesor manda una cotización, avanza solo.',
            'evento': EVENTO_ASESOR_RESPONDIO,
            'condiciones': [{'campo': 'texto', 'operador': OPERADOR_CONTIENE_ALGUNA,
                             'valor': 'cotización, cotizacion, precio, propuesta'}],
            'acciones': [(ACCION_MOVER_NEGOCIO, {'etapa_id': etapas[1].pk, 'desde_etapa_id': etapas[0].pk})],
            'falta': ''})
    if not (pipeline and len(etapas) > 1):
        for clave, nombre in (('asesor_al_embudo', 'Agregar al embudo cuando el asesor responde'),
                              ('cotizacion_enviada', 'Mover de etapa cuando el asesor envía el precio')):
            if not any(p['clave'] == clave for p in plantillas):
                plantillas.append({'clave': clave, 'nombre': nombre, 'para_que': '', 'evento': EVENTO_ASESOR_RESPONDIO,
                                   'condiciones': [], 'acciones': [], 'falta': sin_embudo})
    return plantillas


def probar_plantilla(usuario_id, clave, texto):
    """«Probar» de una regla lista que todavía no se encendió: la arma en memoria y simula. No escribe nada."""
    _dueno, equipo = dueno_y_equipo(usuario_id)
    plantilla = next((p for p in catalogo(equipo) if p['clave'] == clave and not p['falta']), None)
    if plantilla is None:
        return None
    borrador = Automatizacion(evento=plantilla['evento'], condiciones=plantilla['condiciones'])
    return probar(borrador, texto, [AccionAutomatizacion(tipo=t, parametros=p) for t, p in plantilla['acciones']])


def reglas_de_plantillas(equipo):
    """{clave de plantilla: regla} de la organización, en una sola consulta."""
    reglas = {}
    for paso in (AccionAutomatizacion.objects.filter(status=True, automatizacion__status=True,
                                                     automatizacion__usuario_id__in=equipo,
                                                     parametros__has_key='plantilla')
                 .select_related('automatizacion').order_by('id')):
        reglas[paso.parametros.get('plantilla')] = paso.automatizacion
    return reglas


def regla_de_plantilla(equipo, clave):
    return reglas_de_plantillas(equipo).get(clave)


def plantillas_para(usuario_id):
    """Las plantillas con «Esto es lo que pasará» y si ya están encendidas para la organización del usuario."""
    _dueno, equipo = dueno_y_equipo(usuario_id)
    nombres = set(etiquetas_de(equipo).values_list('nombre', flat=True))
    encendidas = reglas_de_plantillas(equipo)
    lista = []
    for plantilla in catalogo(equipo):
        regla = encendidas.get(plantilla['clave'])
        acciones = [AccionAutomatizacion(tipo=t, parametros=p) for t, p in plantilla['acciones']]
        borrador = Automatizacion(evento=plantilla['evento'], condiciones=plantilla['condiciones'])
        lineas = que_pasara(borrador, acciones) if not plantilla['falta'] else [plantilla['falta']]
        if plantilla.get('etiqueta') and plantilla['etiqueta'] not in nombres:
            lineas.insert(1, f'Como tu equipo todavía no tiene la etiqueta «{plantilla["etiqueta"]}», se crea al '
                             'encenderla.')
        lista.append({**plantilla, 'que_pasara': lineas, 'regla_id': regla.pk if regla else None,
                      'activa': bool(regla and regla.activo)})
    return lista


def encender_plantilla(usuario, clave, request=None):
    """Crea la regla de la plantilla (o la vuelve a encender). Devuelve la `Automatizacion`."""
    from whatsapp.models import EtiquetaContacto
    _dueno, equipo = dueno_y_equipo(usuario.pk)
    plantilla = next((p for p in catalogo(equipo) if p['clave'] == clave), None)
    if plantilla is None:
        raise ErrorRegla('Esa regla lista ya no existe. Recarga la página.')
    if plantilla['falta']:
        raise ErrorRegla(plantilla['falta'])
    regla = regla_de_plantilla(equipo, clave)
    if regla is not None:
        regla.activo = True
        regla.save(request)
        return regla
    if plantilla.get('etiqueta') and not etiquetas_de(equipo).filter(nombre__iexact=plantilla['etiqueta']).exists():
        etiqueta = EtiquetaContacto(nombre=plantilla['etiqueta'], usuario_creacion=usuario)
        etiqueta.save(request)
    regla = Automatizacion(usuario=usuario, nombre=plantilla['nombre'], descripcion=plantilla['para_que'],
                           evento=plantilla['evento'], condiciones=plantilla['condiciones'], activo=True)
    regla.save(request)
    for orden, (tipo, parametros) in enumerate(plantilla['acciones']):
        AccionAutomatizacion(automatizacion=regla, orden=orden, tipo=tipo,
                             parametros={**parametros, 'plantilla': clave} if orden == 0 else parametros).save(request)
    return regla
