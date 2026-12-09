"""Cierre sugerido cuando el cliente solo agradece o se despide.

Regla de la casa: la IA propone y la persona acepta. La bandeja SUGIERE cerrar (marca en la lista y aviso en el hilo con
«Cerrar» y «Mantener abierta»); nada se cierra solo, salvo que el dueño de la cuenta encienda
`SesionWhatsApp.cerrar_al_agradecer` (apagado por defecto). Entonces el cron `cron_jobs/enviar_mensaje_despedida.py`
cierra las que lleven `horas_cierre_agradecimiento` (2 por defecto) sin mensajes nuevos y deja rastro
«Cerrada automáticamente: el cliente agradeció» (nota interna y registro del cron).

Detección en dos niveles:
1. `clasificar_texto`: reglas deterministas y baratas (expresiones en español e inglés, mensajes cortos, sin signo de
   pregunta). Devuelve AGRADECE, NO o DUDA.
2. Solo si la regla duda y la cuenta tiene IA disponible (`crm.claves_defecto.clave_general_para_agente` con los topes
   de `crm.topes_ia`), una clasificación breve con la clave de uso general. El consumo queda en `ConsumoTokenIA`
   (origen `otro`, conversación y cliente). Sin IA se queda con la regla: una duda no se sugiere.

Nunca se sugiere con una pregunta sin responder (del cliente o nuestra), una oportunidad abierta del pipeline, una cita
por confirmar o un mensaje nuestro pendiente de entregar o fallido. Para la lista (`anotar_lista`) no hay consultas por
conversación: un filtro previo en memoria con el último texto del cliente y, solo para las candidatas, tres consultas
fijas.

Tampoco se sugiere si nuestro último mensaje antes del cliente era una pregunta u oferta por confirmar («¿Te reservo la
cita?» → «dale, gracias» es una aceptación, no un cierre).

El estado vive en la base, en la conversación: `agradece_mensaje_id` + `agradece_veredicto` (el mensaje del cliente ya
clasificado: nunca se vuelve a clasificar), `agradece_mantener_id` («Mantener abierta» hasta que llegue otro mensaje del
cliente) y `agradece_cierre_en` (cierre automático iniciado). La lista los lee con la misma fila, sin Redis.

La IA nunca corre en una petición web (ni la lista ni el hilo): `clasificar_dudosas` la llama desde el cron, solo en las
cuentas con el cierre automático encendido (las demás ven la sugerencia solo por reglas), con tiempo máximo por llamada
y presupuesto por corrida. El cierre automático no toca conversaciones asignadas a una persona ni con un flujo esperando
respuesta. `cerrar_si_sigue_igual` usa una transacción corta: bloquea la conversación, vuelve a comprobar todo (abierta,
mismo último mensaje, no mantenida, sin asesor, sin flujo esperando, ajuste encendido) y marca `agradece_cierre_en`;
el resumen y la despedida (`cerrar()`) corren fuera del bloqueo y un reintento nunca reenvía la despedida.
"""
import logging
import re
import unicodedata
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q, Window
from django.db.models.functions import RowNumber
from django.utils import timezone

logger = logging.getLogger(__name__)

AGRADECE, NO, DUDA = 'agradece', 'no', 'duda'
VENTANA_MENSAJES = 12
MAXIMO_CARACTERES = 160
MAXIMO_PALABRAS = 14
MAXIMO_PALABRAS_DUDA = 10
ORIGEN_CONSUMO = 'otro'
HORAS_DUDOSAS = 24
LIMITE_IA_POR_CORRIDA = 100
TIEMPO_MAXIMO_IA_SEG = 15
REINTENTO_FALLO = timedelta(hours=2)
PRESUPUESTO_IA_SEG = 60
LIMITE_CIERRES_POR_CORRIDA = 50
MINUTOS_EN_CURSO = 15
VEREDICTO_SIN_IA = 'sin_ia'
VEREDICTO_FALLO = 'fallo'
OFERTA = re.compile(r'\b(?:te parece|quieres|quiere|deseas|desea|te gustaria|le gustaria|procedo|te reservo|le reservo|'
                    r'te agendo|le agendo|te aparto|le aparto|te separo|le separo|lo agendo|lo reservo|confirmas|'
                    r'me confirma|te confirmo|le confirmo|shall|would you|do you want|should i)', re.I)
PROMESA = re.compile(
    r"\b(?:(?:te|le|les) (?:(?:lo|la|los|las) )?(?:envio|mando|paso|aviso|confirmo|llamo|escribo|comparto|reenvio|cotizo|"
    r"averiguo|consigo|busco|reviso|despacho|confirmamos|enviamos mas tarde)\b|"
    r"en un momento|en un momentito|en breve|enseguida|en seguida|ahorita te|ahora te|mas tarde te|luego te|manana te|"
    r"(?:dejame|dejeme|permiteme|permitame) (?:revisar|consultar|verificar|ver|confirmar|averiguar|preguntar)|"
    r"(?:lo|la) (?:consulto|reviso|verifico|averiguo)\b|"
    r"(?:puedo|podemos) (?:enviarte|mandarte|pasarte|enviarle|mandarle|pasarle)|"
    r"(?:te|le) (?:puedo|podemos) (?:enviar|mandar|pasar|ayudar)|"
    r"(?:i'?ll|i will|we'?ll|we will) (?:send|get back|check|let you know|call|email|confirm|follow up)|"
    r"let me (?:check|see|confirm|ask)|give me a (?:moment|minute|sec)|shortly|in a moment|right away|"
    r"(?:i|we) can send|you'?ll (?:receive|get)|you will (?:receive|get)|will (?:arrive|be sent))", re.I)
_RAIZ_ACCION = r'(?:llam|contact|escrib|envi|mand|avis|confirm|pas|compart|respond|devolv|cotiz|agend|despach|entreg|revis)'
_FIN_ACCION = r'(?:o|amos|emos|imos|are|aremos|ere|eremos|ire|iremos|ara|aran|era|eran|ira|iran|ando|iendo)'
PASADO = re.compile(r'\b(?:ayer|anoche|ya|hace un rato|hace unos minutos|antes|already|yesterday)\b')
ACCION_AL_CLIENTE = re.compile(r'\b(?:te|le|les)(?: (?:lo|la|los|las|estamos|estaremos|vamos a|voy a))? '
                               + _RAIZ_ACCION + _FIN_ACCION + r'\b')
LE_LLEGA = re.compile(r'\b(?:(?:te|le|les) (?:llega|llegan|llegara|llegaran)|recibiras|recibira|recibiran|recibes|recibe)\b')
FUTURO = re.compile(r'\b(?:manana|en unos minutos|en un rato|en unas horas|en un par de|a primera hora|mas tarde|luego|'
                    r'pronto|el (?:lunes|martes|miercoles|jueves|viernes|sabado|domingo)|la proxima semana|hoy mismo)\b')
ACCION_NUESTRA = re.compile(r'\b' + _RAIZ_ACCION + _FIN_ACCION + r'\b')
ALGO_MAS = re.compile(r'(?:algo mas|otra cosa|otra consulta|anything else|something else)', re.I)
RESPUESTA_NEGATIVA = frozenset(('no', 'nada', 'ninguna', 'nop', 'nope', 'nothing', 'thats', 'eso'))
NODOS_QUE_ESPERAN = ('menu', 'pregunta')
MAX_TOKENS_IA = 40
HORAS_POR_DEFECTO = 2
ESTADOS_CITA_PENDIENTE = ('pending', 'rescheduled')
ESTADOS_ENVIO_PENDIENTE = ('pendiente', 'fallido')
TEXTO_RASTRO = 'Cerrada automáticamente: el cliente agradeció.'
MOTIVO_REGLA = 'El cliente solo agradeció o se despidió.'
MOTIVO_IA = 'La IA leyó que el cliente solo agradeció o se despidió.'


def _apretar(palabra):
    return re.sub(r'(.)\1+', r'\1', palabra)


def _conjunto(texto):
    return frozenset(_apretar(p) for p in texto.split())


FUERTES = _conjunto(
    'gracias grax gracis grasias graxias grs grcs grac gracia agradezco agradecido agradecida agradecidos '
    'agradecemos agradecer thanks thank thx tks tnx ty tysm thanku tq listo chao chau adios bye goodbye '
    'bendiciones saludos cheers')
DEBILES = _conjunto(
    'ok okay okey oki okis vale dale perfecto perfecta perfect genial excelente super entendido entendida recibido '
    'recibida claro bien bueno acuerdo great cool nice awesome noted sure alright fine good igualmente buenisimo '
    'chevere bacan sale ya')
RELLENO = _conjunto(
    'muchas muchisimas muchisimo mil mucho muy por la el los las lo su tu sus tus te le les todo toda todos ayuda info '
    'informacion atencion respuesta colaboracion amabilidad tiempo paciencia gestion apoyo a ti usted ustedes de nuevo '
    'mas igual y e amable amables very much so you for your help the all again lot lots have nice day good '
    'que tengas tenga tengan lindo linda feliz buen buena buenas buenos dia dias tarde tardes noche noches fin semana '
    'senor senora senorita amigo amiga hermano bro doctor doctora no eso es era seria sido estamos en contacto '
    'un una abrazo besos beso cuidate cuidese')
BLOQUEOS = _conjunto(
    'pero precio precios cuanto cuesta costo costos valor quiero quisiera necesito necesitaria tengo puede puedes '
    'pueden podria podrias podrian envia envie enviar enviame manda mande mandame pasa pasame dime digame como cuando '
    'donde cual cuales falta todavia aun espero esperando problema error reclamo queja mal nunca llego llega llegado '
    'devolucion cancelar pedido pago pague factura comprobante transferencia cotizacion disponible stock tienen hay '
    'agendar cita turno reservar confirmo confirmar confirma manana luego despues ahorita rato but price how when '
    'where what why need want can could would send still yet wait waiting problem issue tomorrow later nada '
    'pregunta consulta duda question')
PAREJAS = (('hasta', 'luego'), ('hasta', 'pronto'), ('hasta', 'manana'), ('nos', 'vemos'), ('see', 'you'),
           ('take', 'care'), ('see', 'later'), ('talk', 'soon'), ('got', 'it'))
RISA = re.compile(r'^(?:ja|je|ji|ha|he|js|xd)+a?$')
EMOJIS_GRACIAS = frozenset('🙏👍👌😊🙂☺😀😃😄😁🤗❤♥💙💚💛🧡💜🖤🤍😘🥰😍👏🙌💪✌🤝✅✔💯🌹🌺🌷😉🫶🤩⭐🌟✨👋😇')
EMOJIS_NO = frozenset('😡😠🤬😢😭😞😟😕🙁☹🤔❓❔👎😤😒🙄😩😫')
IGNORAR_EMOJI = re.compile('[️‍\U0001f3fb-\U0001f3ff]')


def _normalizar(texto):
    sin_tildes = unicodedata.normalize('NFKD', texto.lower())
    return ''.join(c for c in sin_tildes if not unicodedata.combining(c))


def _emojis(texto):
    limpio = IGNORAR_EMOJI.sub('', texto)
    return [c for c in limpio if unicodedata.category(c) == 'So' or ord(c) >= 0x1F000]


def _palabras(texto):
    palabras = [_apretar(p) for p in re.findall(r'[a-zñ]+', _normalizar(texto))]
    palabras = [p for p in palabras if not RISA.match(p)]
    for primera, segunda in PAREJAS:
        primera, segunda = _apretar(primera), _apretar(segunda)
        i = 0
        while i < len(palabras) - 1:
            if palabras[i] == primera and palabras[i + 1] == segunda:
                palabras[i:i + 2] = ['chao']
            else:
                i += 1
    return palabras


def clasificar_texto(texto, tipo='texto'):
    """AGRADECE si el mensaje solo agradece o se despide; NO si pide, pregunta o es largo; DUDA si es corto y ambiguo."""
    texto = (texto or '').strip()
    if tipo != 'texto' or not texto or (len(texto) > 100 and texto.endswith('...')):
        return NO
    if '?' in texto or '¿' in texto or len(texto) > MAXIMO_CARACTERES:
        return NO
    emojis = _emojis(texto)
    if any(e in EMOJIS_NO for e in emojis):
        return NO
    emoji_gracias = any(e in EMOJIS_GRACIAS for e in emojis)
    emoji_otro = any(e not in EMOJIS_GRACIAS for e in emojis)
    palabras = _palabras(texto)
    if not palabras:
        if emoji_gracias and not emoji_otro:
            return AGRADECE
        return DUDA if emoji_otro else NO
    if len(palabras) > MAXIMO_PALABRAS or any(p in BLOQUEOS for p in palabras):
        return NO
    fuertes = sum(1 for p in palabras if p in FUERTES)
    debiles = sum(1 for p in palabras if p in DEBILES)
    desconocidas = [p for p in palabras if p not in FUERTES and p not in DEBILES and p not in RELLENO]
    if desconocidas:
        return DUDA if (fuertes or debiles or emoji_gracias) and len(palabras) <= MAXIMO_PALABRAS_DUDA else NO
    if fuertes or emoji_gracias:
        return AGRADECE
    return DUDA if debiles else NO


def mantener_abierta(conversacion, mensaje_id):
    """«Mantener abierta»: no vuelve a sugerir ni a cerrar sola hasta que llegue otro mensaje del cliente. Se guarda en la
    conversación (base), así lo ven todos los workers y el cron."""
    from .models import ConversacionWhatsApp
    ConversacionWhatsApp.objects.filter(pk=conversacion.pk).update(agradece_mantener_id=int(mensaje_id))
    conversacion.agradece_mantener_id = int(mensaje_id)


def _es_del_cliente(mensaje, conversacion):
    return mensaje.remitente == conversacion.contacto.contacto_numero


def _ultimos_mensajes(ids):
    from .models import MensajeWhatsApp
    if not ids:
        return {}
    filas = (MensajeWhatsApp.objects.filter(conversacion_id__in=ids, status=True, eliminado=False)
             .annotate(_orden=Window(RowNumber(), partition_by=[F('conversacion_id')],
                                     order_by=[F('fecha').desc(), F('id').desc()]))
             .filter(_orden__lte=VENTANA_MENSAJES)
             .only('id', 'conversacion_id', 'remitente', 'mensaje', 'tipo', 'fecha', 'estado_envio'))
    por_conversacion = {}
    for fila in filas:
        por_conversacion.setdefault(fila.conversacion_id, []).append(fila)
    for lista in por_conversacion.values():
        lista.sort(key=lambda m: (m.fecha, m.id), reverse=True)
    return por_conversacion


def _con_oportunidad_abierta(ids):
    from .models import ConversacionEnPipeline
    if not ids:
        return set()
    return set(ConversacionEnPipeline.objects.filter(conversacion_id__in=ids, status=True,
                                                     etapa__es_ganado=False, etapa__es_perdido=False)
               .values_list('conversacion_id', flat=True))


def _con_cita_por_confirmar(contacto_ids, ahora):
    from agenda.models import Turno
    if not contacto_ids:
        return set()
    return set(Turno.objects.filter(contacto_id__in=contacto_ids, status=True, estado__in=ESTADOS_CITA_PENDIENTE,
                                    inicio__gte=ahora - timedelta(hours=1))
               .values_list('contacto_id', flat=True))


def _sin_tildes(texto):
    sin_tildes = unicodedata.normalize('NFKD', (texto or '').lower())
    return ''.join(c for c in sin_tildes if not unicodedata.combining(c))


def es_pregunta_u_oferta(texto):
    """Nuestra pregunta, oferta o promesa que deja algo pendiente: signo de pregunta, una propuesta («te reservo»,
    «¿te parece?») o una acción futura nuestra («te envío», «en un momento», «déjame revisar», «I'll send»)."""
    texto = (texto or '').replace('’', "'")
    normal = _sin_tildes(texto)
    return ('?' in texto or '¿' in texto or bool(OFERTA.search(normal)) or bool(PROMESA.search(normal))
            or (not PASADO.search(normal) and (bool(ACCION_AL_CLIENTE.search(normal)) or bool(LE_LLEGA.search(normal))
                                               or (bool(FUTURO.search(normal)) and bool(ACCION_NUESTRA.search(normal))))))


def clasificar_turno(nuestro, cliente, tipo='texto'):
    """Nivel del mensaje del cliente teniendo en cuenta nuestro mensaje anterior. Tras una pregunta u oferta nuestra, el
    «dale, gracias» es una respuesta, no un cierre (NO). Única excepción: a «¿algo más?» un «no, gracias» sí cierra."""
    if nuestro is None or not es_pregunta_u_oferta(nuestro):
        return clasificar_texto(cliente, tipo)
    if tipo != 'texto' or not ALGO_MAS.search(_sin_tildes(nuestro)) or '?' in (cliente or '') or '¿' in (cliente or ''):
        return NO
    palabras = _palabras(cliente)
    if not palabras or palabras[0] not in RESPUESTA_NEGATIVA:
        return NO
    resto = [p for p in palabras if p not in RESPUESTA_NEGATIVA and p not in ('mas', 'todo', 'es', 'bien', 'else')]
    if any(p in BLOQUEOS for p in resto):
        return NO
    if any(p in FUERTES for p in palabras) or not resto:
        return AGRADECE
    return NO


def _analizar(conversacion, mensajes):
    """(nivel, mensaje del cliente) con los últimos mensajes de más nuevo a más viejo; nivel AGRADECE, NO o DUDA."""
    ultimo_cliente = next((m for m in mensajes if _es_del_cliente(m, conversacion)), None)
    if ultimo_cliente is None:
        return NO, None
    posteriores = [m for m in mensajes if (m.fecha, m.id) > (ultimo_cliente.fecha, ultimo_cliente.id)]
    anteriores = [m for m in mensajes if (m.fecha, m.id) < (ultimo_cliente.fecha, ultimo_cliente.id)]
    nuestros = [m for m in mensajes if not _es_del_cliente(m, conversacion)]
    if any(m.estado_envio in ESTADOS_ENVIO_PENDIENTE for m in nuestros):
        return NO, ultimo_cliente
    if any(es_pregunta_u_oferta(m.mensaje) for m in posteriores):
        return NO, ultimo_cliente
    rafaga = []
    for m in anteriores:
        if not _es_del_cliente(m, conversacion):
            break
        rafaga.append(m)
    nuestro_previo = next((m for m in anteriores if not _es_del_cliente(m, conversacion)), None)
    if nuestro_previo is None:
        return NO, ultimo_cliente
    if any(clasificar_texto(m.mensaje, m.tipo) != AGRADECE for m in rafaga):
        return NO, ultimo_cliente
    return clasificar_turno(nuestro_previo.mensaje, ultimo_cliente.mensaje, ultimo_cliente.tipo), ultimo_cliente


def _resultado(sugerir, nivel='', mensaje=None, origen=''):
    motivo = MOTIVO_IA if origen == 'ia' else MOTIVO_REGLA
    return {'sugerir': sugerir, 'nivel': nivel, 'origen': origen if sugerir else '',
            'motivo': motivo if sugerir else '', 'mensaje_id': getattr(mensaje, 'pk', None)}


def evaluar_lote(conversaciones, ahora=None):
    """{id de conversación: resultado} con un número fijo de consultas para todo el lote (cero si nadie es candidato).
    Un DUDA sin veredicto de IA en caché queda como `nivel='duda'` y `sugerir=False`."""
    ahora = ahora or timezone.now()
    resultados, candidatas = {}, []
    for conversacion in conversaciones:
        abierta = conversacion.estado_conversacion == 0 and not conversacion.conversacion_finalizada
        previo = clasificar_texto(getattr(conversacion.contacto, 'ultimo_mensaje', '') or '')
        if abierta and previo != NO:
            candidatas.append(conversacion)
        else:
            resultados[conversacion.pk] = _resultado(False, NO)
    if not candidatas:
        return resultados
    ids = [c.pk for c in candidatas]
    mensajes = _ultimos_mensajes(ids)
    oportunidades = _con_oportunidad_abierta(ids)
    citas = _con_cita_por_confirmar({c.contacto_id for c in candidatas}, ahora)
    analisis = {}
    for conversacion in candidatas:
        if conversacion.pk in oportunidades or conversacion.contacto_id in citas:
            analisis[conversacion.pk] = (NO, None)
        else:
            analisis[conversacion.pk] = _analizar(conversacion, mensajes.get(conversacion.pk, []))
    for conversacion in candidatas:
        nivel, mensaje = analisis[conversacion.pk]
        clasificado = mensaje is not None and conversacion.agradece_mensaje_id == mensaje.pk
        if mensaje is not None and conversacion.agradece_mantener_id == mensaje.pk:
            resultados[conversacion.pk] = _resultado(False, 'mantenida', mensaje)
        elif nivel == AGRADECE:
            resultados[conversacion.pk] = _resultado(True, AGRADECE, mensaje, 'regla')
        elif nivel == DUDA and clasificado and conversacion.agradece_veredicto == AGRADECE:
            resultados[conversacion.pk] = _resultado(True, AGRADECE, mensaje, 'ia')
        elif nivel == DUDA and clasificado and conversacion.agradece_veredicto != VEREDICTO_FALLO:
            resultados[conversacion.pk] = _resultado(False, NO, mensaje)
        else:
            resultados[conversacion.pk] = _resultado(False, nivel, mensaje)
    return resultados


def anotar_lista(conversaciones):
    """Pone `cierre_sugerido` (True/False) en cada conversación de la lista, sin consultas por conversación."""
    try:
        resultados = evaluar_lote(conversaciones)
    except Exception:
        logger.exception('Cierre por agradecimiento: falló la anotación de la lista')
        resultados = {}
    for conversacion in conversaciones:
        conversacion.cierre_sugerido = resultados.get(conversacion.pk, {}).get('sugerir', False)
    return conversaciones


def clave_ia_para(conversacion):
    """(agente, clave) para clasificar con la IA de uso general, o (None, None) si la cuenta no la tiene disponible o un
    tope la corta."""
    from crm import claves_defecto, topes_ia
    agente = getattr(conversacion.contacto.sesion, 'agente_ia', None)
    if agente is None:
        return None, None
    clave = claves_defecto.clave_general_para_agente(agente)
    clave = topes_ia.clave_disponible(clave) if clave is not None else None
    if clave is None:
        return None, None
    corte = topes_ia.evaluar_topes(agente=agente, conversacion=conversacion, claves=[clave],
                                   perfil_id=getattr(agente, 'perfil_id', None))
    return (None, None) if corte.cortar else (agente, clave)


def _contexto_para_ia(conversacion, mensajes):
    lineas = []
    for m in reversed(mensajes[:6]):
        quien = 'Cliente' if _es_del_cliente(m, conversacion) else 'Negocio'
        texto = ' '.join((m.mensaje or '').split())[:200] if m.tipo == 'texto' else f'[{m.tipo}]'
        lineas.append(f'{quien}: {texto}')
    return '\n'.join(lineas)


PROMPT_IA = (
    'Lee el final de una conversación de atención al cliente. Responde solo con JSON {{"solo_agradece": true}} o '
    '{{"solo_agradece": false}}.\n'
    'true solo si el último mensaje del cliente únicamente agradece, confirma que quedó resuelto o se despide, y no '
    'pide, pregunta, reclama ni deja algo pendiente para el negocio. Ante la duda, false.\n\n{contexto}')


def _guardar_veredicto(conversacion, mensaje_id, veredicto):
    from .models import ConversacionWhatsApp
    reintentar = timezone.now() + REINTENTO_FALLO if veredicto == VEREDICTO_FALLO else None
    ConversacionWhatsApp.objects.filter(pk=conversacion.pk).update(agradece_mensaje_id=mensaje_id, agradece_veredicto=veredicto,
                                                                   agradece_reintentar_en=reintentar)
    conversacion.agradece_mensaje_id, conversacion.agradece_veredicto = mensaje_id, veredicto
    conversacion.agradece_reintentar_en = reintentar


def _fallo_en_espera(conversacion, mensaje_id, ahora=None):
    """El mensaje no se pudo clasificar y todavía no toca reintentar."""
    ahora = ahora or timezone.now()
    return (conversacion.agradece_mensaje_id == mensaje_id and conversacion.agradece_veredicto == VEREDICTO_FALLO
            and conversacion.agradece_reintentar_en is not None and conversacion.agradece_reintentar_en > ahora)


def _invocar_con_tiempo(funcion, segundos):
    """Corre `funcion` en un hilo aparte y espera a lo más `segundos`: (terminó, resultado o excepción)."""
    import threading
    salida = {}

    def correr():
        from django.db import connection
        try:
            salida['valor'] = funcion()
        except Exception as ex:
            salida['error'] = ex
        finally:
            connection.close()

    hilo = threading.Thread(target=correr, daemon=True)
    hilo.start()
    hilo.join(segundos)
    if hilo.is_alive():
        return False, None
    return True, salida.get('error', salida.get('valor'))


def _es_de_autenticacion(error):
    texto = f'{error} {getattr(error, "__cause__", "") or ""}'.lower()
    codigo = getattr(getattr(error, '__cause__', None), 'status_code', None)
    return codigo in (401, 403) or any(marca in texto for marca in ('401', '403', 'unauthorized', 'forbidden',
                                                                  'invalid api key', 'permission denied'))


def clasificar_con_ia(conversacion, mensaje, mensajes, tiempo_maximo=TIEMPO_MAXIMO_IA_SEG, claves_caidas=None):
    """AGRADECE o NO con la clave de uso general (solo desde el cron). Guarda el veredicto en la conversación: un mensaje
    clasificado (agradece, no o sin IA) nunca se vuelve a clasificar; uno que no se pudo clasificar (tiempo agotado o
    error) queda en `fallo` y se reintenta pasadas `REINTENTO_FALLO`. La llamada tiene tiempo máximo propio, impuesto
    aquí aunque el proveedor no lo respete. `claves_caidas` (de la corrida) corta al primer error de una clave: no se
    vuelve a usar en esa corrida. None si no hay veredicto útil."""
    from agents_ai.ai_actions.base import IAActionError, IAProveedorError, invocar_json
    from crm import topes_ia
    claves_caidas = claves_caidas if claves_caidas is not None else set()
    if conversacion.agradece_mensaje_id == mensaje.pk and conversacion.agradece_veredicto != VEREDICTO_FALLO:
        return conversacion.agradece_veredicto if conversacion.agradece_veredicto in (AGRADECE, NO) else None
    if _fallo_en_espera(conversacion, mensaje.pk):
        return None
    agente, clave = clave_ia_para(conversacion)
    if clave is None:
        _guardar_veredicto(conversacion, mensaje.pk, VEREDICTO_SIN_IA)
        return None
    if clave.pk in claves_caidas:
        return None
    prompt = PROMPT_IA.format(contexto=_contexto_para_ia(conversacion, mensajes))
    from crm import ia_disponible

    def clasificar():
        with ia_disponible.autorizar(agente.perfil_id, canal=ia_disponible.CANAL_MENSAJES):
            return invocar_json(
                prompt, apikey_obj=clave, origen=ORIGEN_CONSUMO, agente=agente, conversacion=conversacion,
                max_tokens=MAX_TOKENS_IA, temperature=0,
                prompt_preview=f'Cierre por agradecimiento · conversación {conversacion.pk}',
                perfil=getattr(agente, 'perfil', None))
    terminado, resultado = _invocar_con_tiempo(clasificar, tiempo_maximo)
    if not terminado:
        logger.warning('Cierre por agradecimiento: la IA superó %s s (conversación %s)', tiempo_maximo, conversacion.pk)
        claves_caidas.add(clave.pk)
        _guardar_veredicto(conversacion, mensaje.pk, VEREDICTO_FALLO)
        return None
    if isinstance(resultado, IAProveedorError):
        topes_ia.registrar_error_de_clave(clave, resultado.__cause__ or resultado, origen=ORIGEN_CONSUMO)
        if _es_de_autenticacion(resultado):
            logger.warning('Cierre por agradecimiento: la clave %s no se autenticó; no se usa más en esta corrida', clave.pk)
    if isinstance(resultado, Exception):
        if not isinstance(resultado, (IAActionError, IAProveedorError)):
            logger.warning('Cierre por agradecimiento: falló la IA (conversación %s): %s', conversacion.pk, resultado)
        claves_caidas.add(clave.pk)
        _guardar_veredicto(conversacion, mensaje.pk, VEREDICTO_FALLO)
        return None
    datos = resultado[0] if isinstance(resultado, tuple) else None
    veredicto = AGRADECE if isinstance(datos, dict) and datos.get('solo_agradece') is True else NO
    _guardar_veredicto(conversacion, mensaje.pk, veredicto)
    return veredicto


def evaluar(conversacion, usar_ia=False):
    """Resultado de una conversación. Si la regla duda y `usar_ia` (solo desde el cron), clasifica con la IA, una vez
    por mensaje. En una petición web se llama sin IA: usa el veredicto ya guardado."""
    resultado = evaluar_lote([conversacion])[conversacion.pk]
    if resultado['nivel'] != DUDA or not usar_ia:
        return resultado
    mensajes = _ultimos_mensajes([conversacion.pk]).get(conversacion.pk, [])
    mensaje = next((m for m in mensajes if m.pk == resultado['mensaje_id']), None)
    if mensaje is None:
        return resultado
    veredicto = clasificar_con_ia(conversacion, mensaje, mensajes)
    if veredicto == AGRADECE:
        return _resultado(True, AGRADECE, mensaje, 'ia')
    return _resultado(False, veredicto or DUDA, mensaje)


def _abiertas_de_cuentas_con_cierre(ahora):
    from .models import ConversacionWhatsApp
    return (ConversacionWhatsApp.objects
            .filter(status=True, estado_conversacion=0, conversacion_finalizada=False, asignado_a__isnull=True,
                    contacto__sesion__status=True, contacto__sesion__activo=True, contacto__sesion__cerrar_al_agradecer=True)
            .exclude(estado_flujo__finalizado=False, estado_flujo__nodo_actual__tipo_nodo__in=NODOS_QUE_ESPERAN)
            .select_related('contacto', 'contacto__sesion', 'contacto__sesion__agente_ia'))


def clasificar_dudosas(ahora=None, limite=LIMITE_IA_POR_CORRIDA, presupuesto_seg=PRESUPUESTO_IA_SEG):
    """Desde el cron, solo en cuentas con el cierre automático encendido (la IA no se gasta en una sugerencia que el
    cliente no pidió): clasifica el último mensaje del cliente de sus conversaciones abiertas de las últimas
    `HORAS_DUDOSAS` horas en las que la regla duda y que no se clasificaron. Hasta `limite` llamadas y `presupuesto_seg`
    segundos por corrida. Devuelve cuántas clasificó."""
    import time
    ahora = ahora or timezone.now()
    inicio = time.monotonic()
    abiertas = (_abiertas_de_cuentas_con_cierre(ahora)
                .filter(contacto__fecha_ultimo_mensaje__gte=ahora - timedelta(hours=HORAS_DUDOSAS))
                .order_by('-contacto__fecha_ultimo_mensaje'))
    dudosas = [c for c in abiertas if clasificar_texto(c.contacto.ultimo_mensaje or '') == DUDA]
    resultados = evaluar_lote(dudosas, ahora)
    pendientes = [c for c in dudosas if resultados[c.pk]['nivel'] == DUDA
                  and not _fallo_en_espera(c, resultados[c.pk]['mensaje_id'], ahora)][:limite]
    mensajes = _ultimos_mensajes([c.pk for c in pendientes])
    claves_caidas = set()
    clasificadas = 0
    for conversacion in pendientes:
        restante = presupuesto_seg - (time.monotonic() - inicio)
        if restante <= 0:
            break
        lista = mensajes.get(conversacion.pk, [])
        mensaje = next((m for m in lista if m.pk == resultados[conversacion.pk]['mensaje_id']), None)
        if mensaje is not None and clasificar_con_ia(conversacion, mensaje, lista, min(TIEMPO_MAXIMO_IA_SEG, restante),
                                                     claves_caidas) is not None:
            clasificadas += 1
    return clasificadas


def candidatas_cierre_automatico(ahora=None):
    """Conversaciones abiertas, sin asesor y sin flujo esperando respuesta, de cuentas con el cierre automático encendido
    y sin mensajes nuevos del cliente en su margen."""
    from .models import SesionWhatsApp
    ahora = ahora or timezone.now()
    sesiones = list(SesionWhatsApp.objects.filter(status=True, activo=True, cerrar_al_agradecer=True)
                    .values_list('id', 'horas_cierre_agradecimiento'))
    if not sesiones:
        return []
    criterio = Q()
    for sesion_id, horas in sesiones:
        limite = ahora - timedelta(hours=max(int(horas or HORAS_POR_DEFECTO), 1))
        criterio |= Q(contacto__sesion_id=sesion_id, contacto__fecha_ultimo_mensaje__lte=limite)
    return list(_abiertas_de_cuentas_con_cierre(ahora).filter(criterio).order_by('contacto__fecha_ultimo_mensaje')
                .select_related('asignado_a')[:LIMITE_CIERRES_POR_CORRIDA * 4])


def cerrar_agradecidas(ahora=None, registrar=None, limite=LIMITE_CIERRES_POR_CORRIDA):
    """Cierra las conversaciones agradecidas de las cuentas que lo encendieron, hasta `limite` por corrida. No llama a la
    IA: usa el veredicto que dejó `clasificar_dudosas`. Devuelve cuántas cerró. El margen se mide hasta el último
    mensaje de cualquiera de los dos lados."""
    from .funcionesWhatsappConversacion import sesion_pausada
    ahora = ahora or timezone.now()
    registrar = registrar or (lambda texto, exito=True: logger.info(texto))
    candidatas = candidatas_cierre_automatico(ahora)
    resultados = evaluar_lote(candidatas, ahora)
    mensajes = _ultimos_mensajes([c.pk for c in candidatas if resultados[c.pk]['sugerir']])
    cerradas = 0
    for conversacion in candidatas:
        if cerradas >= limite:
            break
        resultado = resultados[conversacion.pk]
        if not resultado['sugerir']:
            continue
        ultimos = mensajes.get(conversacion.pk, [])
        horas = max(int(conversacion.contacto.sesion.horas_cierre_agradecimiento or HORAS_POR_DEFECTO), 1)
        if not ultimos or ultimos[0].fecha > ahora - timedelta(hours=horas):
            continue
        try:
            cerrada = cerrar_si_sigue_igual(conversacion, ultimos[0].pk, resultado['mensaje_id'],
                                            enviar_despedida=not sesion_pausada(conversacion.contacto.sesion),
                                            registrar=registrar)
        except Exception as ex:
            registrar(f'Error al cerrar la conversación #{conversacion.pk} por agradecimiento: {ex}', exito=False)
            continue
        if not cerrada:
            continue
        cerradas += 1
        registrar(f'Conversación #{conversacion.pk} {TEXTO_RASTRO[0].lower()}{TEXTO_RASTRO[1:]}')
    return cerradas


def _flujo_esperando(conversacion_id):
    from crm.models import EstadoFlujoChatbot
    return EstadoFlujoChatbot.objects.filter(conversacion_id=conversacion_id, finalizado=False,
                                             nodo_actual__tipo_nodo__in=NODOS_QUE_ESPERAN).exists()


def cerrar_si_sigue_igual(conversacion, ultimo_id, mensaje_cliente_id, enviar_despedida=True, registrar=None):
    """Transacción corta con la conversación bloqueada: comprueba que sigue abierta, que su último mensaje sigue siendo
    `ultimo_id` (no llegó nada por el webhook desde la evaluación), que nadie la mantuvo abierta, que no tiene asesor ni
    flujo esperando respuesta y que la cuenta sigue con el ajuste encendido; si todo sigue igual, marca
    `agradece_cierre_en`. El resumen y la despedida (`cerrar()`) corren después, fuera del bloqueo. Si la marca ya
    estaba hace menos de `MINUTOS_EN_CURSO` minutos, otro proceso la está cerrando y se salta; si es más vieja, es un
    reintento. La despedida se decide con `despedida_enviado`: se manda si todavía no salió. True si la cerró."""
    from .models import ConversacionWhatsApp, MensajeWhatsApp, SesionWhatsApp
    from .notas_actividades import nota_del_sistema
    registrar = registrar or (lambda texto, exito=True: logger.info(texto))
    with transaction.atomic():
        bloqueada = (ConversacionWhatsApp.objects.select_for_update()
                     .filter(pk=conversacion.pk, status=True, estado_conversacion=0, conversacion_finalizada=False).first())
        if bloqueada is None:
            return False
        if (bloqueada.agradece_cierre_en is not None
                and bloqueada.agradece_cierre_en > timezone.now() - timedelta(minutes=MINUTOS_EN_CURSO)):
            return False
        reintento = bloqueada.agradece_cierre_en is not None
        ultimo = (MensajeWhatsApp.objects.filter(conversacion_id=conversacion.pk, status=True, eliminado=False)
                  .order_by('-fecha', '-id').values_list('id', flat=True).first())
        sigue_igual = (ultimo == ultimo_id and mensaje_cliente_id is not None
                       and bloqueada.agradece_mantener_id != mensaje_cliente_id and bloqueada.asignado_a_id is None
                       and not _flujo_esperando(conversacion.pk)
                       and SesionWhatsApp.objects.filter(pk=conversacion.contacto.sesion_id, status=True, activo=True,
                                                         cerrar_al_agradecer=True).exists())
        if not sigue_igual:
            if reintento:
                ConversacionWhatsApp.objects.filter(pk=conversacion.pk).update(agradece_cierre_en=None)
            return False
        marca = timezone.now()
        ConversacionWhatsApp.objects.filter(pk=conversacion.pk).update(agradece_cierre_en=marca)
    bloqueada.agradece_cierre_en = marca
    bloqueada.contacto = conversacion.contacto
    despedida = enviar_despedida and not bloqueada.despedida_enviado
    if not bloqueada.cerrar(enviar_despedida=despedida, respetar_bloqueo_cierre=True):
        return False
    try:
        nota_del_sistema(bloqueada, TEXTO_RASTRO)
    except Exception as ex:
        registrar(f'Conversación #{conversacion.pk} cerrada sin nota de rastro: {ex}', exito=False)
    return True
