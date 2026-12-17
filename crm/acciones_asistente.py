"""Acciones del asistente (lote 4 de `.ai/docs/propuesta_asistente_ia.md`, 13-dic-2026).

Lo que el asistente puede hacer además de responder: pasar a un humano, crear un lead, agendar una cita, consultar un
sistema conectado y enviar datos a un sistema conectado. Sin migración: cada acción es una `HerramientaAgente` con
`funcion_codigo='accion:<tipo>'` (el LLM la usa como cualquier herramienta, `agents_ai/herramientas/builder.py`) y su
configuración va en `headers` (que en las acciones no son encabezados HTTP): `sistema_id` (un `EndpointApiChatbot`,
«Sistema conectado»), `ruta`, `campos` y `frases`. Las herramientas HTTP de antes no cambian.

Al usarse:
- En «Probar» (el chat de prueba no tiene una conversación real) solo se simula y dice «esto es lo que pasaría».
- En una cuenta en modo «Sugerir» una acción que escribe algo (todas menos «Consultar un sistema») queda como
  propuesta que el asesor aprueba en la bandeja (`whatsapp.funciones_atencion.registrar_propuesta`).
- Si no, se hace de verdad (`ejecutar_de_verdad`) y queda en `LogHerramientaAgente`.
Igual con WhatsApp QR (Baileys) que con Meta: nada depende del proveedor.
"""
import json
import logging
import re
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import quote

logger = logging.getLogger(__name__)

PREFIJO = 'accion:'
PASAR, LEAD, AGENDAR, CONSULTAR, ENVIAR = 'pasar_a_humano', 'crear_lead', 'agendar_cita', 'consultar_sistema', \
    'enviar_a_sistema'
ETIQUETAR, MOVER = 'etiquetar', 'mover_negocio'
NOTA_SUGERIR = ('En las cuentas en modo Sugerir no lo hace sola: queda como propuesta y el asesor la aprueba en la '
                'bandeja.')
NOTA_PROBAR = 'En «Probar» solo se simula: no cambia nada.'

TIPOS = {
    PASAR: {
        'nombre': 'Pasar a un humano', 'escribe': True, 'tecnica': False,
        'para_que': 'Cuando el cliente pide hablar con una persona, el asistente le pasa la conversación a un asesor.',
        'llm': 'Pasa la conversación a un asesor humano. Úsala cuando el cliente pida hablar con una persona o cuando '
               'no puedas resolver lo que necesita.',
        'parametros': [{'nombre': 'motivo', 'tipo': 'string', 'requerido': True,
                        'descripcion': 'Por qué el cliente necesita un asesor, en una frase'}],
    },
    LEAD: {
        'nombre': 'Crear un lead', 'escribe': True, 'tecnica': False,
        'para_que': 'Cuando el cliente muestra interés en comprar, el asistente lo agrega al embudo de ventas.',
        'llm': 'Agrega al cliente al embudo de ventas como un lead. Úsala cuando muestre interés real en comprar o '
               'contratar.',
        'parametros': [{'nombre': 'interes', 'tipo': 'string', 'requerido': False,
                        'descripcion': 'Qué le interesa al cliente'}],
    },
    AGENDAR: {
        'nombre': 'Agendar una cita', 'escribe': True, 'tecnica': False,
        'para_que': 'El asistente busca horarios libres en la agenda de la cuenta y reserva la cita que el cliente '
                    'confirma.',
        'llm': 'Consulta horarios libres y reserva una cita en la agenda. Sin hora devuelve los horarios libres de ese '
               'día; con hora reserva si está libre. Confirma el día y la hora con el cliente antes de reservar.',
        'parametros': [
            {'nombre': 'servicio', 'tipo': 'string', 'requerido': True, 'descripcion': 'Servicio que quiere el cliente'},
            {'nombre': 'fecha', 'tipo': 'string', 'requerido': True, 'descripcion': 'Día en formato AAAA-MM-DD'},
            {'nombre': 'hora', 'tipo': 'string', 'requerido': False,
             'descripcion': 'Hora en formato HH:MM, solo si el cliente ya la eligió'},
        ],
    },
    ETIQUETAR: {
        'nombre': 'Etiquetar al cliente', 'escribe': True, 'tecnica': False,
        'para_que': 'El asistente le pone una etiqueta al contacto cuando pasa lo que tú digas (por ejemplo, '
                    '«Interesado» cuando pregunta el precio).',
        'llm': 'Pone una etiqueta al contacto para que el equipo lo vea en la bandeja.',
        'parametros': [],
    },
    MOVER: {
        'nombre': 'Mover el negocio', 'escribe': True, 'tecnica': False,
        'para_que': 'El asistente mueve el negocio del cliente a una etapa de tu embudo de ventas.',
        'llm': 'Mueve el negocio del cliente a una etapa del embudo de ventas.',
        'parametros': [],
    },
    CONSULTAR: {
        'nombre': 'Consultar un sistema', 'escribe': False, 'tecnica': True,
        'para_que': 'El asistente consulta un sistema conectado (por ejemplo, el estado de un pedido) y responde con '
                    'lo que encuentra. Solo lee: no cambia nada.',
        'llm': 'Consulta un sistema del negocio y usa la respuesta para contestar.',
        'parametros': [],
    },
    ENVIAR: {
        'nombre': 'Enviar a un sistema', 'escribe': True, 'tecnica': True,
        'para_que': 'El asistente envía los datos del cliente a un sistema conectado (por ejemplo, una solicitud o un '
                    'registro).',
        'llm': 'Envía los datos del cliente a un sistema del negocio. Confirma los datos con el cliente antes de '
               'enviarlos.',
        'parametros': [],
    },
}

_LLAVE = re.compile(r'\{([^{}]+)\}')
CREADA_NORMAL, CREADA_ADMINISTRADOR = 'normal', 'administrador'


class ErrorAccion(ValueError):
    pass


def es_accion(herramienta):
    return (getattr(herramienta, 'funcion_codigo', '') or '').startswith(PREFIJO)


def tipo_de(herramienta):
    tipo = (herramienta.funcion_codigo or '')[len(PREFIJO):]
    return tipo if tipo in TIPOS else None


def acciones_de(agente):
    from .models import HerramientaAgente
    return (HerramientaAgente.objects.filter(agente=agente, status=True, funcion_codigo__startswith=PREFIJO)
            .order_by('id'))


def herramientas_http_de(agente):
    """Las herramientas de siempre (HTTP o función interna), sin las acciones."""
    return agente.herramientas.filter(status=True).exclude(funcion_codigo__startswith=PREFIJO).order_by('nombre')


def _config(herramienta):
    return herramienta.headers if isinstance(herramienta.headers, dict) else {}


def _sistema(herramienta):
    from .models import EndpointApiChatbot
    sistema_id = _config(herramienta).get('sistema_id')
    return EndpointApiChatbot.objects.filter(pk=sistema_id, status=True).first() if sistema_id else None


def que_pasara(herramienta):
    """«Esto es lo que pasará» cuando el asistente usa la acción, en palabras del dueño."""
    tipo = tipo_de(herramienta)
    config = _config(herramienta)
    if tipo == PASAR:
        lineas = ['Asigna un asesor disponible si la conversación todavía no tiene uno y le avisa.',
                  'El asistente deja de contestar en esa conversación hasta que el asesor la devuelva al bot o pasen '
                  'las horas de reactivación de la cuenta.',
                  'Si no hay asesores disponibles, no se pausa: el asistente le dice al cliente que un asesor le '
                  'escribirá.']
        if config.get('frases'):
            lineas.append(f'También la usa si el cliente dice: {config["frases"]}.')
    elif tipo == LEAD:
        lineas = ['Agrega al cliente a la primera etapa del embudo de ventas de tu equipo. Si ya está, no lo '
                  'duplica.']
    elif tipo == AGENDAR:
        lineas = ['Mira los horarios libres de la agenda de la cuenta para el servicio y el día que pida el cliente.',
                  'Con la hora que el cliente confirma, reserva la cita.',
                  'Si la cuenta no tiene agenda, le dice al cliente que un asesor le ayudará.']
    elif tipo == ETIQUETAR:
        lineas = [f'Agrega la etiqueta «{_nombre_etiqueta(config)}» al contacto. Si ya la tiene, no pasa nada.']
    elif tipo == MOVER:
        lineas = [f'Mueve el negocio a {_nombre_etapa(config)}. Si no estaba en ese embudo, lo agrega ahí.']
    elif tipo in (CONSULTAR, ENVIAR):
        sistema = _sistema(herramienta)
        nombre = sistema.nombre if sistema else 'un sistema que ya no existe'
        campos = ', '.join(_etiquetas(config)) or 'nada'
        lineas = [f'Le pide al cliente: {campos}.']
        lineas.append(f'Consulta «{nombre}» y responde con lo que encuentra. No cambia nada.' if tipo == CONSULTAR
                      else f'Envía esos datos a «{nombre}».')
    else:
        lineas = []
    if TIPOS.get(tipo, {}).get('escribe'):
        lineas.append(NOTA_SUGERIR)
    lineas.append(NOTA_PROBAR)
    return lineas


def enlace_del_sistema(herramienta, usuario):
    """Si la acción usa un sistema de la organización del usuario, el enlace para configurarlo en «Sistemas
    conectados» (`/crm/endpoints_api/`), donde el cliente administra sus sistemas y secretos (decisión del 06-dic).
    Los de la plataforma no se configuran desde un cliente."""
    from urllib.parse import urlencode
    from .permisos_departamento import dueno_de
    sistema = _sistema(herramienta) if TIPOS.get(tipo_de(herramienta), {}).get('tecnica') else None
    if sistema is None or usuario is None or sistema.usuario_id is None or sistema.usuario_id != dueno_de(usuario):
        return None
    return {'nombre': sistema.nombre, 'url': '/crm/endpoints_api/?' + urlencode({'criterio': sistema.nombre})}


def sistemas_para_acciones(usuario, es_administrador):
    """Sistemas conectados que se pueden elegir en una acción. En el perfil Normal, solo los de la organización del
    usuario (los que administra en `/crm/endpoints_api/`); los de la plataforma se conectan solo en el Administrador."""
    from .models import EndpointApiChatbot
    from .permisos_departamento import dueno_de, endpoints_visibles
    if es_administrador:
        return endpoints_visibles(usuario).filter(status=True).order_by('nombre')
    return EndpointApiChatbot.objects.filter(usuario_id=dueno_de(usuario), status=True).order_by('nombre')


def puede_cambiar(herramienta, usuario, es_administrador):
    """Editar o quitar la acción. Las de sistemas, en el perfil Normal, solo las que el cliente creó en el Normal y con
    un sistema de su organización; las que creó el Administrador se encienden, apagan y prueban, pero no se cambian."""
    if es_administrador or not TIPOS.get(tipo_de(herramienta), {}).get('tecnica'):
        return True
    return (_config(herramienta).get('creada_en') == CREADA_NORMAL
            and enlace_del_sistema(herramienta, usuario) is not None)


def presentar(herramienta, es_administrador, usuario=None):
    """Una tarjeta de la pestaña Acciones. En el perfil Normal no lleva ruta, URL ni secreto: la acción con un sistema
    lo nombra y enlaza a su página en «Sistemas conectados»."""
    tipo = tipo_de(herramienta)
    info = TIPOS.get(tipo, {})
    config = _config(herramienta)
    return {
        'sistema': enlace_del_sistema(herramienta, usuario),
        'id': herramienta.pk, 'tipo': tipo, 'nombre': herramienta.nombre_amigable or info.get('nombre', ''),
        'para_que': info.get('para_que', ''), 'que_pasara': que_pasara(herramienta), 'activa': herramienta.activo,
        'editable': puede_cambiar(herramienta, usuario, es_administrador) if usuario else es_administrador or not
        info.get('tecnica'),
        'parametros': [p.get('nombre') for p in (herramienta.parametros or []) if p.get('nombre')],
        'etiquetas': dict(zip(config.get('campos') or [], _etiquetas(config))),
        'cuando': config.get('cuando', ''), 'frases': config.get('frases', ''),
        'etiqueta_id': config.get('etiqueta_id') or '', 'etapa_id': config.get('etapa_id') or '',
        'sistema_id': config.get('sistema_id') or '',
        'ruta': _ruta_en_palabras(config) if es_administrador or config.get('creada_en') == CREADA_NORMAL else '',
        'campos': ', '.join(_etiquetas(config)),
    }


def tipos_disponibles(con_sistemas):
    """[(clave, nombre)] de las acciones que se pueden agregar: las de sistemas solo si hay sistemas para elegir."""
    return [(clave, info['nombre']) for clave, info in TIPOS.items() if con_sistemas or not info['tecnica']]


def _slug(texto):
    limpio = re.sub(r'[^a-z0-9]+', '_', (texto or '').lower()).strip('_')
    return limpio[:30] or 'sistema'


def _nombre_de_dato(texto):
    """«Número de pedido» → `numero_de_pedido`: el nombre con que el asistente pasa el dato al sistema."""
    import unicodedata
    sin_tildes = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode('ascii')
    nombre = re.sub(r'[^a-z0-9]+', '_', sin_tildes.lower()).strip('_')[:40]
    return nombre if nombre[:1].isalpha() else ''


def _campos(texto):
    """Los datos que el cliente escribe en palabras, separados por coma o en líneas: [(nombre, etiqueta)]."""
    campos = []
    for crudo in re.split(r'[,\n;]', texto or ''):
        etiqueta = ' '.join(crudo.split())[:60]
        if not etiqueta:
            continue
        nombre = _nombre_de_dato(etiqueta)
        if not nombre:
            raise ErrorAccion(f'«{etiqueta}» no sirve como dato: escribe con palabras qué le pide al cliente, por '
                              'ejemplo «número de pedido».')
        if nombre not in [n for n, _e in campos]:
            campos.append((nombre, etiqueta))
    if len(campos) > 10:
        raise ErrorAccion('Pide como máximo 10 datos al cliente.')
    return campos


def _etiquetas(config):
    """Los datos de la acción como los escribió quien la configuró."""
    etiquetas = config.get('etiquetas') or {}
    return [etiquetas.get(campo) or campo.replace('_', ' ') for campo in config.get('campos') or []]


def _ruta_en_palabras(config):
    """La ruta guardada con los datos como los escribió el cliente, para volver a editarla."""
    etiquetas = dict(zip(config.get('campos') or [], _etiquetas(config)))
    return _LLAVE.sub(lambda marca: '{' + etiquetas.get(marca.group(1), marca.group(1)) + '}', config.get('ruta') or '')


def _ruta(texto, campos):
    """La ruta opcional, con los datos entre llaves en palabras: /pedidos/{número de pedido} → /pedidos/{numero_de_pedido}."""
    ruta = (texto or '').strip()[:300]
    if not ruta:
        return ''
    if not ruta.startswith('/'):
        raise ErrorAccion('La ruta empieza con «/», por ejemplo /pedidos/{número de pedido}.')
    nombres = [n for n, _e in campos]

    def cambiar(marca):
        nombre = _nombre_de_dato(marca.group(1))
        if nombre not in nombres:
            raise ErrorAccion(f'La ruta usa «{marca.group(1)}», que no está en los datos que pide al cliente.')
        return '{' + nombre + '}'
    return _LLAVE.sub(cambiar, ruta)


def guardar_accion(agente, datos, usuario, es_administrador):
    """Crea o cambia una acción del asistente desde el formulario. Consultar o enviar a un sistema: en el perfil Normal
    solo con un sistema de la organización del usuario, con los datos en palabras y la ruta opcional; los de la
    plataforma solo en el Administrador. En el Normal se editan solo las que el cliente creó (`puede_cambiar`).
    Devuelve la `HerramientaAgente`."""
    from .models import HerramientaAgente
    from .permisos_departamento import dueno_de, endpoint_permitido
    tipo = datos.get('tipo')
    if tipo not in TIPOS:
        raise ErrorAccion('Elige qué acción quieres agregar.')
    info = TIPOS[tipo]
    nombre_visible = ' '.join((datos.get('nombre') or info['nombre']).split())[:120]
    cuando = (datos.get('cuando') or '').strip()[:600]
    config = {'tipo': tipo, 'cuando': cuando}
    parametros = [dict(p) for p in info['parametros']]
    descripcion = [info['llm']]
    if cuando:
        descripcion.append(f'Cuándo usarla: {cuando}')
    if tipo == PASAR:
        config['frases'] = ' '.join((datos.get('frases') or '').split())[:300]
        if config['frases']:
            descripcion.append(f'Úsala también si el cliente dice algo como: {config["frases"]}.')
    nombre = tipo
    if tipo in (ETIQUETAR, MOVER):
        nombre, config = _destino_de_negocio(tipo, datos, usuario, config)
        descripcion.append(f'Hace esto: {nombre_visible}.')
    existente = None
    if datos.get('id'):
        existente = acciones_de(agente).filter(pk=datos['id']).first()
        if existente is None:
            raise ErrorAccion('Esa acción ya no existe. Recarga la página.')
        if tipo_de(existente) != tipo:
            raise ErrorAccion('No se puede cambiar qué hace una acción: quítala y agrega otra.')
        if not puede_cambiar(existente, usuario, es_administrador):
            raise ErrorAccion('Esta acción la configuró el administrador: aquí se enciende, se apaga y se prueba.')
    if info['tecnica']:
        sistema = sistemas_para_acciones(usuario, es_administrador).filter(pk=datos.get('sistema_id') or 0).first()
        dueno = sistema.usuario_id if es_administrador and sistema is not None else dueno_de(usuario)
        if sistema is None or not endpoint_permitido(sistema, dueno):
            raise ErrorAccion('Elige uno de tus sistemas conectados.' if not es_administrador
                              else 'Elige un sistema conectado.')
        campos = _campos(datos.get('campos'))
        ruta = _ruta(datos.get('ruta'), campos)
        creada_en = (_config(existente).get('creada_en') or CREADA_ADMINISTRADOR if existente is not None
                     else CREADA_ADMINISTRADOR if es_administrador else CREADA_NORMAL)
        config.update(sistema_id=sistema.pk, ruta=ruta, campos=[n for n, _e in campos],
                      etiquetas={n: e for n, e in campos}, creada_en=creada_en,
                      metodo='GET' if tipo == CONSULTAR else 'POST')
        parametros = [{'nombre': nombre, 'tipo': 'string', 'requerido': True,
                       'descripcion': f'{etiqueta} (lo da el cliente)'} for nombre, etiqueta in campos]
        nombre = f'{tipo}_{_slug(nombre_visible)}'
    if existente is None:
        existente = HerramientaAgente.objects.filter(agente=agente, nombre=nombre).first()
        if existente is not None and existente.status and not es_accion(existente):
            raise ErrorAccion('Ya hay una herramienta con ese nombre. Elige otro nombre visible.')
        if existente is not None and existente.status and es_accion(existente):
            raise ErrorAccion('El asistente ya tiene esa acción.')
    herramienta = existente or HerramientaAgente(agente=agente, nombre=nombre)
    herramienta.nombre_amigable = nombre_visible
    herramienta.descripcion = ' '.join(descripcion)
    herramienta.funcion_codigo = f'{PREFIJO}{tipo}'
    herramienta.metodo = config.get('metodo', 'POST' if info['escribe'] else 'GET')
    herramienta.url = ''
    herramienta.headers = config
    herramienta.parametros = parametros
    herramienta.status = True
    if existente is None or not existente.status:
        herramienta.activo = True
    herramienta.save()
    return herramienta


# ---------------------------------------------------------------------------------------------------------------
# Al usarse
# ---------------------------------------------------------------------------------------------------------------

def _es_conversacion_real(conversacion):
    from whatsapp.models import ConversacionWhatsApp
    return isinstance(conversacion, ConversacionWhatsApp) and getattr(conversacion, 'contacto', None) is not None


def _texto_de_valores(valores):
    return ', '.join(f'{clave}: {valor}' for clave, valor in valores.items() if valor not in (None, '')) or 'sin datos'


def _nombre_etiqueta(config):
    from whatsapp.models import EtiquetaContacto
    etiqueta = EtiquetaContacto.objects.filter(pk=config.get('etiqueta_id') or 0).first()
    return etiqueta.nombre if etiqueta else 'una etiqueta que ya no existe'


def _nombre_etapa(config):
    from whatsapp.models import EtapaPipeline
    etapa = EtapaPipeline.objects.filter(pk=config.get('etapa_id') or 0).select_related('pipeline').first()
    return f'«{etapa.nombre}» del embudo «{etapa.pipeline.nombre}»' if etapa else 'una etapa que ya no existe'


def _destino_de_negocio(tipo, datos, usuario, config):
    """La etiqueta o la etapa de la acción, de la organización del usuario (lote 7). Devuelve (nombre interno, config)."""
    from automatizacion.reglas import dueno_y_equipo, entero, etapas_de, etiquetas_de
    _dueno, equipo = dueno_y_equipo(usuario.pk)
    if tipo == ETIQUETAR:
        etiqueta = etiquetas_de(equipo).filter(pk=entero(datos.get('etiqueta_id'))).first()
        if etiqueta is None:
            raise ErrorAccion('Elige una etiqueta de tu equipo.')
        return f'etiquetar_{etiqueta.pk}', {**config, 'etiqueta_id': etiqueta.pk}
    etapa = etapas_de(equipo).filter(pk=entero(datos.get('etapa_id'))).first()
    if etapa is None:
        raise ErrorAccion('Elige una etapa de tu embudo.')
    return f'mover_negocio_{etapa.pk}', {**config, 'etapa_id': etapa.pk}


def describir(herramienta, valores):
    """Una frase con lo que haría la acción con estos datos (simulación y propuesta)."""
    tipo = tipo_de(herramienta)
    if tipo == PASAR:
        return f'Pasar la conversación a un asesor (motivo: {valores.get("motivo") or "sin motivo"}).'
    if tipo == LEAD:
        return f'Agregar al cliente al embudo de ventas (interés: {valores.get("interes") or "sin detalle"}).'
    if tipo == ETIQUETAR:
        return f'Ponerle la etiqueta «{_nombre_etiqueta(_config(herramienta))}» al contacto.'
    if tipo == MOVER:
        return f'Mover el negocio a {_nombre_etapa(_config(herramienta))}.'
    if tipo == AGENDAR:
        cuando = ' '.join(v for v in (valores.get('fecha'), valores.get('hora')) if v) or 'sin fecha'
        return f'Agendar «{valores.get("servicio") or "sin servicio"}» el {cuando}.'
    sistema = _sistema(herramienta)
    nombre = sistema.nombre if sistema else 'el sistema'
    if tipo == CONSULTAR:
        return f'Consultar «{nombre}» con {_texto_de_valores(valores)}.'
    return f'Enviar a «{nombre}»: {_texto_de_valores(valores)}.'


def ejecutar_accion(herramienta, valores, conversacion=None):
    """La ejecuta el LLM. Devuelve el texto que lee el LLM para seguir la conversación."""
    from .funciones_asistente import es_sugerir
    valores = {clave: valor for clave, valor in (valores or {}).items() if clave != '_placeholder'}
    if not _es_conversacion_real(conversacion):
        return (f'SIMULACIÓN: en una conversación real esto haría: {describir(herramienta, valores)} '
                'Responde al cliente como si se hubiera hecho.')
    if TIPOS.get(tipo_de(herramienta), {}).get('escribe') and es_sugerir(conversacion.contacto.sesion):
        from whatsapp.funciones_atencion import registrar_propuesta
        texto = describir(herramienta, valores)
        registrar_propuesta(conversacion, herramienta, valores, texto)
        return (f'PROPUESTA para el asesor: {texto} No está hecho todavía: dile al cliente que un asesor lo '
                'confirma enseguida.')
    return ejecutar_de_verdad(herramienta, valores, conversacion)


def escribe_herramienta_antigua(herramienta):
    """Una herramienta de antes (HTTP o función interna) escribe si manda un POST o si es una función interna: de
    estas no se sabe si escriben, así que cuentan como que sí."""
    if (getattr(herramienta, 'funcion_codigo', '') or '').strip():
        return True
    return (getattr(herramienta, 'metodo', '') or 'GET').upper() != 'GET'


def describir_herramienta_antigua(herramienta, valores):
    if (getattr(herramienta, 'funcion_codigo', '') or '').strip():
        return f'Usar «{herramienta.nombre}» con {_texto_de_valores(valores)}.'
    return f'Enviar a «{herramienta.nombre}» ({herramienta.metodo}): {_texto_de_valores(valores)}.'


def frenar_herramienta_antigua(herramienta, valores, conversacion=None):
    """Regla «nada se aplica sin aceptación» para las herramientas de antes que escriben: en «Probar» solo se simulan
    y en una cuenta en modo «Sugerir» quedan como propuesta para el asesor, igual que las acciones. Devuelve el texto
    que lee el LLM, o None si se puede hacer ya (consultas con GET, o fuera de «Sugerir»)."""
    if not escribe_herramienta_antigua(herramienta):
        return None
    valores = {clave: valor for clave, valor in (valores or {}).items() if clave != '_placeholder'}
    texto = describir_herramienta_antigua(herramienta, valores)
    if not _es_conversacion_real(conversacion):
        return f'SIMULACIÓN: en una conversación real esto haría: {texto} Responde al cliente como si se hubiera hecho.'
    from .funciones_asistente import es_sugerir
    if es_sugerir(conversacion.contacto.sesion):
        from whatsapp.funciones_atencion import registrar_propuesta
        registrar_propuesta(conversacion, herramienta, valores, texto)
        return (f'PROPUESTA para el asesor: {texto} No está hecho todavía: dile al cliente que un asesor lo '
                'confirma enseguida.')
    return None


def ejecutar_herramienta_antigua(herramienta, valores, conversacion):
    """La hace de verdad: el asesor aprobó la propuesta o la cuenta no está en «Sugerir»."""
    if (getattr(herramienta, 'funcion_codigo', '') or '').strip():
        from agents_ai.herramientas.builder import _ejecutar_funcion_interna
        return _ejecutar_funcion_interna(herramienta, valores, conversacion=conversacion)
    from .herramientas_http import ejecutar_herramienta
    return ejecutar_herramienta(herramienta, valores, conversacion=conversacion)


def _registrar(herramienta, conversacion, url, valores, estado, cuerpo, exito, error='', duracion_ms=0):
    from .models import LogHerramientaAgente
    try:
        LogHerramientaAgente.objects.create(
            herramienta=herramienta, conversacion=conversacion if _es_conversacion_real(conversacion) else None,
            request_url=url[:1000], request_params=valores, response_status=estado or 0,
            response_body=str(cuerpo)[:5000], duracion_ms=duracion_ms, exito=exito, error_mensaje=(error or '')[:500])
    except Exception:
        logger.exception('No se pudo registrar el uso de la acción %s', herramienta.pk)


def ejecutar_de_verdad(herramienta, valores, conversacion):
    """Hace la acción en la conversación. Lo usan el asistente (fuera de «Sugerir») y el asesor al aprobar una
    propuesta."""
    if not es_accion(herramienta):
        if not herramienta.activo:
            return 'ERROR: esta herramienta no está disponible.'
        return ejecutar_herramienta_antigua(herramienta, valores, conversacion)
    tipo = tipo_de(herramienta)
    manejador ={PASAR: _pasar, LEAD: _lead, AGENDAR: _agendar, CONSULTAR: _sistema_conectado,
                 ENVIAR: _sistema_conectado, ETIQUETAR: _etiquetar, MOVER: _mover}.get(tipo)
    if manejador is None or not herramienta.activo:
        return 'ERROR: esta acción no está disponible.'
    try:
        return manejador(herramienta, valores, conversacion)
    except Exception as ex:
        logger.exception('La acción %s falló en la conversación %s', herramienta.pk, getattr(conversacion, 'pk', None))
        _registrar(herramienta, conversacion, f'accion://{tipo}', valores, 0, '', False, type(ex).__name__)
        return 'ERROR: la acción no se pudo completar. Dile al cliente que un asesor lo revisa.'


def _equipo_de_la_cuenta(conversacion):
    from automatizacion.motor import equipo_del_dueno
    return equipo_del_dueno(conversacion.contacto.sesion.usuario_id)


def _etiquetar(herramienta, valores, conversacion):
    from automatizacion.reglas import etiquetas_de
    etiqueta = etiquetas_de(_equipo_de_la_cuenta(conversacion)).filter(
        pk=_config(herramienta).get('etiqueta_id') or 0).first()
    if etiqueta is None:
        return 'ERROR: la etiqueta ya no existe.'
    conversacion.contacto.etiquetas.add(etiqueta)
    _registrar(herramienta, conversacion, 'accion://etiquetar', valores, 200, etiqueta.pk, True)
    return f'Listo: el contacto tiene la etiqueta «{etiqueta.nombre}».'


def _mover(herramienta, valores, conversacion):
    from automatizacion.reglas import etapas_de
    from whatsapp.notas_actividades import mover_a_etapa
    etapa = etapas_de(_equipo_de_la_cuenta(conversacion)).filter(pk=_config(herramienta).get('etapa_id') or 0).first()
    if etapa is None:
        return 'ERROR: la etapa ya no existe en el embudo.'
    _card, texto = mover_a_etapa(conversacion, etapa, usuario=None, motivo='Asistente')
    _registrar(herramienta, conversacion, 'accion://mover_negocio', valores, 200, etapa.pk, True)
    return f'Listo: {texto}'


def _pasar(herramienta, valores, conversacion):
    from whatsapp.funciones_atencion import pasar_a_humano
    asesor = pasar_a_humano(conversacion, valores.get('motivo') or '')
    _registrar(herramienta, conversacion, 'accion://pasar_a_humano', valores, 200 if asesor else 0,
               getattr(asesor, 'pk', ''), asesor is not None, '' if asesor else 'sin asesores disponibles')
    if asesor is None:
        return ('No hay asesores disponibles ahora. Dile al cliente que un asesor le escribirá apenas esté '
                'disponible; tú sigues atendiendo mientras tanto.')
    nombre = asesor.get_full_name() or asesor.username
    return f'Listo: {nombre} atiende la conversación desde ahora. Despídete y dile al cliente que {nombre} le escribe.'


def _lead(herramienta, valores, conversacion):
    from whatsapp.notas_actividades import alta_en_pipeline
    usuario = conversacion.contacto.sesion.usuario
    try:
        card, creada = alta_en_pipeline(usuario, conversacion)
    except Exception as ex:
        _registrar(herramienta, conversacion, 'accion://crear_lead', valores, 0, '', False, str(ex))
        return 'No se pudo agregar al embudo: el equipo todavía no tiene un embudo de ventas con etapas.'
    _registrar(herramienta, conversacion, 'accion://crear_lead', valores, 200, card.pk, True)
    etapa = card.etapa.nombre
    return (f'Listo: el cliente quedó en «{etapa}» del embudo de ventas.' if creada
            else f'El cliente ya estaba en el embudo de ventas, en «{etapa}».')


def _agendar(herramienta, valores, conversacion):
    from agenda.helpers import calcular_slots_disponibles
    from agenda.models import Servicio, Turno
    sesion = conversacion.contacto.sesion
    grupo = getattr(sesion, 'grupo_agenda', None)
    if grupo is None:
        return 'La cuenta no tiene agenda. Dile al cliente que un asesor le ayuda a agendar.'
    servicios = Servicio.objects.filter(grupo_agenda=grupo, status=True)
    pedido = (valores.get('servicio') or '').strip()
    servicio = servicios.filter(nombre__iexact=pedido).first() or servicios.filter(nombre__icontains=pedido).first()
    if servicio is None:
        nombres = ', '.join(servicios.order_by('orden', 'nombre').values_list('nombre', flat=True)[:10])
        return f'No hay un servicio «{pedido}». Servicios de la agenda: {nombres or "ninguno"}.'
    try:
        fecha = datetime.strptime((valores.get('fecha') or '').strip(), '%Y-%m-%d').date()
    except ValueError:
        return 'La fecha no se entendió: pídela al cliente y pásala como AAAA-MM-DD.'
    libres = []
    for recurso in servicio.recursos.filter(status=True).order_by('orden', 'id'):
        for inicio, fin in calcular_slots_disponibles(recurso, fecha, servicio):
            libres.append((inicio, fin, recurso))
    libres.sort(key=lambda slot: slot[0])
    horas = sorted({inicio.strftime('%H:%M') for inicio, _fin, _r in libres})
    hora = (valores.get('hora') or '').strip()
    if not hora:
        return (f'Horarios libres para «{servicio.nombre}» el {fecha:%Y-%m-%d}: {", ".join(horas[:12])}.' if horas
                else f'No hay horarios libres para «{servicio.nombre}» el {fecha:%Y-%m-%d}.')
    elegido = next((slot for slot in libres if slot[0].strftime('%H:%M') == hora), None)
    if elegido is None:
        return (f'Las {hora} no están libres. Libres ese día: {", ".join(horas[:12]) or "ninguno"}.')
    inicio, fin, recurso = elegido
    turno = Turno(recurso=recurso, servicio=servicio, contacto=conversacion.contacto, inicio=inicio, fin=fin,
                  precio_cobrado=servicio.precio, estado='confirmed', origen='chatbot', conversacion=conversacion)
    if turno.overlaps_existing():
        return 'Justo se ocupó ese horario. Ofrece otro al cliente.'
    turno.save()
    _registrar(herramienta, conversacion, 'accion://agendar_cita', valores, 200, turno.pk, True)
    return f'Listo: cita de «{servicio.nombre}» con {recurso.nombre} el {inicio:%Y-%m-%d} a las {inicio:%H:%M}.'


def _peticion(herramienta, valores):
    """El paso `http` equivalente: el sistema conectado, la ruta con los datos y el resto como consulta o cuerpo."""
    config = _config(herramienta)
    ruta = config.get('ruta') or ''
    usados = set()
    for campo, valor in valores.items():
        marcador = '{' + campo + '}'
        if marcador in ruta:
            ruta = ruta.replace(marcador, quote(str(valor), safe=''))
            usados.add(campo)
    resto = {clave: valor for clave, valor in valores.items() if clave not in usados}
    metodo = config.get('metodo') or 'GET'
    configuracion = {'metodo': metodo, 'path': ruta}
    configuracion['query' if metodo == 'GET' else 'body'] = resto
    return configuracion


def _sistema_conectado(herramienta, valores, conversacion, dueno_id=None):
    from .motor_flujo_chatbot import ejecutar_http
    from .permisos_departamento import endpoint_permitido
    sistema = _sistema(herramienta)
    if dueno_id is None and conversacion is not None:
        dueno_id = conversacion.contacto.sesion.usuario_id
    if sistema is None or not endpoint_permitido(sistema, dueno_id):
        return 'ERROR: el sistema conectado no está disponible.'
    faltan = [campo for campo in (_config(herramienta).get('campos') or []) if valores.get(campo) in (None, '')]
    if faltan:
        return f'Faltan datos del cliente: {", ".join(faltan)}. Pídeselos antes.'
    configuracion = _peticion(herramienta, valores)
    traza = {}
    etiqueta, cuerpo, estado, error = ejecutar_http(SimpleNamespace(endpoint=sistema, config=configuracion), {},
                                                    _traza_extra=traza)
    _registrar(herramienta, conversacion, traza.get('url', sistema.base_url), valores, estado, cuerpo,
               etiqueta == 'ok', error)
    if etiqueta != 'ok':
        return f'ERROR: {sistema.nombre} no respondió bien ({error or estado}). Dile al cliente que un asesor lo revisa.'
    return f'OK. Respuesta de {sistema.nombre}: {json.dumps(cuerpo, ensure_ascii=False, default=str)[:3000]}'


def probar(herramienta, valores, usuario, de_verdad=False, es_administrador=False):
    """Botón «Probar» del editor: «esto es lo que pasaría» con estos datos. Solo «Consultar un sistema» puede ir de
    verdad, solo en el perfil Administrador y solo si quien prueba lo confirma (`de_verdad`); lo demás nunca escribe
    nada desde aquí."""
    from .permisos_departamento import endpoints_visibles
    valores = {clave: str(valor).strip() for clave, valor in (valores or {}).items() if str(valor).strip()}
    respuesta = {'que_pasaria': [describir(herramienta, valores)], 'resultado': '', 'de_verdad': False}
    if de_verdad:
        if not es_administrador:
            raise ErrorAccion('En el perfil Normal «Probar» solo simula.')
        if tipo_de(herramienta) != CONSULTAR:
            raise ErrorAccion('Solo «Consultar un sistema» se puede probar de verdad: lo demás escribe en algún lado.')
        sistema = _sistema(herramienta)
        if sistema is None or not endpoints_visibles(usuario).filter(pk=sistema.pk).exists():
            raise ErrorAccion('El sistema conectado de esta acción no está disponible.')
        respuesta['resultado'] = _sistema_conectado(herramienta, valores, None, dueno_id=sistema.usuario_id)
        respuesta['de_verdad'] = True
    return respuesta
