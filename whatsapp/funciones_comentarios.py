"""Helpers del inbox de comentarios sociales.

Usados por `view_comentarios.py` (acciones del usuario) y por
`meta_social_webhook_view.py` (ingreso de comentarios vía webhook).
Incluye el motor de reglas comentario→DM (`procesar_reglas_comentario`).
"""
import logging
import random
import re
import unicodedata
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from meta.errores_token import es_error_token, marcar_reconexion, reactivar_si_responde, texto_error_token
from meta.instagram import InstagramService, MessengerService

from . import estado_compartido
from .diagnostico_social import _causa_graph
from .models import ComentarioSocial, ConversacionWhatsApp, Contacto, HistoriaSocial, MensajeWhatsApp, ReglaComentario

logger = logging.getLogger(__name__)

PREFIJO_POSTBACK = 'regla:'
VENTANA_REPETICION_DM = 24 * 3600
MAX_MINUTOS_SEGUIMIENTO = 23 * 60

TEXTO_APERTURA_SEGUIR = '¡Hola {usuario}! 👋 Para enviarte la info, síguenos y toca el botón.'
BOTON_SEGUIR = 'Ya los sigo'
TEXTO_NO_SIGUE = 'Todavía no vemos que nos sigas 🙈 Síguenos y vuelve a tocar el botón.'
TEXTO_APERTURA_TARJETA = '¡Hola {usuario}! 👋 Toca el botón para ver lo que pediste.'
BOTON_TARJETA = 'Ver ahora'
CLAVE_TARJETA_DIRECTA = 'tarjeta_directa_{sesion_id}'
VIGENCIA_TARJETA_SI = 24 * 3600
VIGENCIA_TARJETA_NO = 6 * 3600
VENTANA_MENCION = 24 * 3600
LETRAS_MINIMAS_RESPUESTA = 3
PALABRAS_TRIVIALES = frozenset({
    'ok', 'okay', 'oka', 'oki', 'okey', 'vale', 'hola', 'holi', 'holaa', 'lol', 'xd', 'xdd', 'jaja', 'jeje', 'jiji',
    'haha', 'si', 'no', 'gracias', 'thanks', 'buenas', 'buenos dias', 'buenas tardes', 'buenas noches', 'uff', 'wow',
    'wao', 'mmm', 'hmm', 'ah', 'eh', 'oh', 'ay', 'ya', 'bien', 'genial', 'bueno',
})


def _fecha_convencion_proyecto(valor):
    """Normaliza un datetime de Graph API a la convención de fechas del proyecto.

    El proyecto corre con `USE_TZ=False`, así que todos los `DateTimeField`
    guardan datetimes **naive en hora local**. Graph API entrega siempre UTC
    (epoch en el webhook de Facebook, `...+0000` en el sync), y guardar ese
    datetime aware tal cual dejaba `fecha_comentario` 5 horas adelantada
    respecto del resto del sistema. Con `USE_TZ=True` el aware ya es correcto y
    se devuelve intacto.
    """
    if valor is None:
        return timezone.now()
    if settings.USE_TZ or not timezone.is_aware(valor):
        return valor
    return timezone.make_naive(valor, timezone.get_current_timezone())


_SERVICIOS_COMENTARIO = {
    'instagram': InstagramService,
    'facebook': MessengerService,
}


def service_por_canal(canal):
    """Sender Graph para las acciones del canal, o None si no está soportado."""
    clase = _SERVICIOS_COMENTARIO.get(canal)
    return clase() if clase else None


def _error_canal_no_soportado(canal):
    return {'success': False, 'error': f'El canal {canal} aún no soporta acciones de comentarios.'}


def _persistir_comentario(sesion, canal, comment_id, campos, correr_reglas=True):
    """Crea el ComentarioSocial (si no es duplicado) y dispara el motor de reglas.
    `correr_reglas=False` para importaciones históricas (sync desde la grilla de
    publicaciones): un comentario viejo no debe gatillar el DM automático."""
    if not comment_id:
        return None
    # get_or_create es atómico contra el índice único de comment_id: dos entregas
    # concurrentes del mismo webhook no crean duplicados ni corren las reglas dos
    # veces (Meta reentrega webhooks con normalidad).
    comentario, creado = ComentarioSocial.objects.get_or_create(
        comment_id=str(comment_id),
        defaults={'sesion': sesion, 'canal': canal, **campos},
    )
    if not creado:
        return None
    if correr_reglas:
        try:
            procesar_reglas_comentario(comentario)
        except Exception:
            logger.exception('Reglas de comentario fallaron para %s', comentario.comment_id)
    return comentario


def guardar_comentario_instagram(sesion, config, value):
    """Persiste un comentario entrante del webhook de Instagram.

    `value` es el shape del campo `comments`:
    {id, text, parent_id, from:{id, username}, media:{id, media_product_type}}.
    Ignora ecos (comentarios hechos por la propia cuenta) y duplicados.
    """
    autor = value.get('from') or {}
    if str(autor.get('id') or '') == str(getattr(config, 'ig_user_id', '') or ''):
        return None
    media = value.get('media') or {}
    return _persistir_comentario(sesion, 'instagram', value.get('id'), {
        'parent_id': str(value.get('parent_id') or ''),
        'media_id': str(media.get('id') or ''),
        'autor_external_id': str(autor.get('id') or ''),
        'autor_username': autor.get('username') or '',
        'texto': value.get('text') or '',
        'fecha_comentario': timezone.now(),
        'payload_json': value,
    })


def guardar_comentario_facebook(sesion, config, value):
    """Persiste un comentario del feed de una página de Facebook.

    `value` es el shape del campo `feed` con `item == 'comment'`:
    {item, verb, comment_id, post_id, parent_id, from:{id, name}, message,
    created_time (epoch)}. Solo procesa `verb == 'add'`; ignora ecos
    (comentarios de la propia página) y duplicados.
    """
    if (value.get('item') or '') != 'comment' or (value.get('verb') or 'add') != 'add':
        return None
    autor = value.get('from') or {}
    if str(autor.get('id') or '') == str(getattr(config, 'page_id', '') or ''):
        return None
    fecha = timezone.now()
    created = value.get('created_time')
    if created:
        try:
            fecha = _fecha_convencion_proyecto(
                datetime.fromtimestamp(int(created), tz=dt_timezone.utc)
            )
        except (TypeError, ValueError, OSError):
            pass
    return _persistir_comentario(sesion, 'facebook', value.get('comment_id'), {
        'parent_id': str(value.get('parent_id') or ''),
        'media_id': str(value.get('post_id') or ''),
        'autor_external_id': str(autor.get('id') or ''),
        'autor_username': autor.get('name') or '',
        'texto': value.get('message') or '',
        'fecha_comentario': fecha,
        'payload_json': value,
    })


def sincronizar_comentarios_publicacion(sesion, canal, media_id):
    """Importa a ComentarioSocial los comentarios EN VIVO de una publicación que
    aún no están en BD (llegaron antes de suscribir el webhook `feed`/`comments`
    o sus eventos fueron rechazados). Se llama al abrir el modal de comentarios
    de la grilla de publicaciones. Best-effort (nunca lanza). No corre el motor
    de reglas comentario→DM (son históricos).

    Devuelve `(creados, error)`: `error` es un texto accionable en español
    cuando Graph rechaza la lectura. Antes solo devolvía el conteo y el fallo
    quedaba mudo en el log — con el token sin `pages_read_user_content` el post
    decía "3 comentarios" y el modal salía vacío sin explicar por qué.
    """
    service = service_por_canal(canal)
    if not service:
        return 0, f'El canal {canal} aún no soporta lectura de comentarios.'
    try:
        res = service.listar_comentarios_publicacion(sesion.session_id, media_id)
    except Exception:
        logger.exception('Sync de comentarios falló (%s, media %s)', canal, media_id)
        return 0, 'No se pudo contactar la API de Meta. Reintenta en unos minutos.'
    if not res.get('success'):
        error_crudo = res.get('error')
        logger.warning('Sync de comentarios %s media %s: %s', canal, media_id, error_crudo)
        from seguridad.fallos_permisos import registrar
        registrar('meta', error_crudo, sesion_id=sesion.pk, origen='comentarios')
        if es_error_token(error_crudo):
            marcar_reconexion(sesion, error_crudo)
            return 0, texto_error_token(error_crudo)
        causa, solucion = _causa_graph(error_crudo)
        return 0, f'{causa}. {solucion}'
    reactivar_si_responde(sesion)
    if canal == 'facebook':
        propio = str(getattr(getattr(sesion, 'config_messenger', None), 'page_id', '') or '')
    else:
        propio = str(getattr(getattr(sesion, 'config_instagram', None), 'ig_user_id', '') or '')
    creados = 0
    for c in res.get('comentarios') or []:
        if propio and c.get('autor_id') == propio:
            continue
        fecha = timezone.now()
        if c.get('fecha'):
            try:
                fecha = _fecha_convencion_proyecto(
                    datetime.strptime(c['fecha'], '%Y-%m-%dT%H:%M:%S%z')
                )
            except (ValueError, TypeError):
                logger.warning('Fecha de comentario %s no parseable: %r',
                               c.get('id'), c.get('fecha'))
        comentario = _persistir_comentario(sesion, canal, c.get('id'), {
            'parent_id': c.get('parent_id') or '',
            'media_id': str(media_id),
            'autor_external_id': c.get('autor_id') or '',
            'autor_username': c.get('autor_nombre') or '',
            'texto': c.get('texto') or '',
            'fecha_comentario': fecha,
            'payload_json': {'origen': 'sync_publicaciones', **c},
        }, correr_reglas=False)
        if comentario:
            creados += 1
    return creados, ''


def _normalizar(texto):
    texto = unicodedata.normalize('NFKD', texto or '').encode('ascii', 'ignore').decode()
    return texto.lower()


def palabra_en_texto(palabra, texto_normalizado):
    """True si `palabra` (una o varias palabras) aparece entera en el texto, sin importar tildes ni mayúsculas:
    «precio» coincide con «¿Precio?» o «#precio», pero no con «preciosa»; «cuanto cuesta» admite varios espacios."""
    partes = _normalizar(palabra).split()
    if not partes or not any(ch.isalnum() for ch in ''.join(partes)):
        return False
    patron = r'(?<![a-z0-9])' + r'\s+'.join(re.escape(p) for p in partes) + r'(?![a-z0-9])'
    return re.search(patron, texto_normalizado or '') is not None


def _keywords_coinciden(regla, texto_normalizado):
    keywords = regla.lista_keywords()
    return bool(keywords) and any(palabra_en_texto(k, texto_normalizado) for k in keywords)


def regla_es_de_la_publicacion(media_regla, canal, media_comentario):
    """La regla acotada a una publicación vale para sus comentarios. En Facebook un reel o un video se elige por su id
    de video ('123') y sus comentarios llegan con el de la entrada del feed ('<página>_123'): cuentan los dos."""
    if not media_regla or not media_comentario:
        return False
    if media_regla == media_comentario:
        return True
    return canal == 'facebook' and '_' not in media_regla and media_comentario.endswith('_' + media_regla)


def orden_del_motor(regla):
    """Precedencia: primero las reglas de la publicación, después las generales de la cuenta; dentro de cada grupo,
    por número de orden y antigüedad."""
    return (0 if regla.media_id else 1, regla.orden, regla.id)


def _es_para_todos(regla):
    """Sin keywords ni intención = aplica a todo comentario (ej. «Cortesía»).
    Con intención y sin keywords la regla es solo-IA, no para todos."""
    return not regla.lista_keywords() and not (regla.intencion or '').strip()


def personalizar(texto, nombre):
    """Reemplaza `{usuario}` por el nombre/@username del autor. Sin nombre
    conocido se quita el placeholder para no mandar llaves literales."""
    texto = (texto or '').replace('{usuario}', (nombre or '').strip())
    texto = re.sub(r'[ \t]{2,}', ' ', texto)
    return re.sub(r' ([,!?.])', r'\1', texto).strip()


def elegir_respuesta_publica(regla, comentario):
    """Una de las respuestas públicas de la regla al azar. Rotar evita que Meta
    marque la cuenta como spam por contestar siempre el mismo texto."""
    opciones = regla.lista_respuestas_publicas()
    if not opciones:
        return ''
    return personalizar(random.choice(opciones), comentario.autor_username)


def payload_boton_regla(regla, comentario):
    return f'{PREFIJO_POSTBACK}{regla.id}:{comentario.id}'


def _textos_apertura(regla):
    """`(texto, botón)` del primer DM con botón, o None si la regla no lo usa.
    Exigir seguir siempre usa botón (con textos por defecto si no se cargaron)."""
    if regla.exigir_seguir and regla.canal == 'instagram' and regla.mensaje_dm:
        return (regla.mensaje_apertura or TEXTO_APERTURA_SEGUIR,
                regla.boton_apertura or BOTON_SEGUIR)
    if regla.usa_apertura():
        return regla.mensaje_apertura, regla.boton_apertura
    return None


def url_rastreada(enlace, comentario=None, contacto=None):
    """URL pública que cuenta el clic (`/r/<codigo>/`) y redirige al destino."""
    url = f'{settings.URL_GENERAL}/r/{enlace.codigo}/'
    if comentario is not None:
        return f'{url}?c={comentario.pk}'
    if contacto is not None:
        return f'{url}?k={contacto.pk}'
    return url


def _botones_link(regla, comentario=None, contacto=None):
    return [
        {'tipo': 'url', 'titulo': e.titulo, 'url': url_rastreada(e, comentario, contacto)}
        for e in regla.enlaces_activos()
    ]


def _texto_con_links(texto, botones):
    """Fallback cuando Meta rechaza la plantilla de botones: los links van en el texto."""
    if not botones:
        return texto
    return texto + '\n\n' + '\n'.join(f"{b['titulo']}: {b['url']}" for b in botones)


def url_imagen_tarjeta(regla):
    """Dirección pública https de la imagen de la tarjeta, calculada al enviar (nunca se guarda absoluta)."""
    if not regla.tarjeta_imagen:
        return ''
    try:
        ruta = regla.tarjeta_imagen.url
    except ValueError:
        return ''
    return ruta if ruta.startswith('http') else f"{str(settings.URL_GENERAL).rstrip('/')}{ruta}"


def _datos_tarjeta(regla, nombre):
    return (personalizar(regla.tarjeta_titulo, nombre)[:80], personalizar(regla.tarjeta_subtitulo, nombre)[:80],
            url_imagen_tarjeta(regla))


def _tarjeta_directa_permitida(sesion):
    return estado_compartido.get(CLAVE_TARJETA_DIRECTA.format(sesion_id=sesion.pk)) != 'no'


def _recordar_tarjeta_directa(sesion, funciona):
    estado_compartido.set(CLAVE_TARJETA_DIRECTA.format(sesion_id=sesion.pk), 'si' if funciona else 'no',
                          VIGENCIA_TARJETA_SI if funciona else VIGENCIA_TARJETA_NO)


def _enviar_tarjeta_directa(service, comentario, regla, nombre):
    """Intento 1 de la tarjeta: como private reply. Si Meta la rechaza con un error de Graph, se recuerda unas horas
    para esa cuenta y las siguientes reglas van directo al camino con botón de apertura. Un fallo de red no cuenta."""
    titulo, subtitulo, imagen = _datos_tarjeta(regla, nombre)
    res = service.enviar_tarjeta_desde_comentario(
        comentario.sesion.session_id, comentario.comment_id, titulo, subtitulo, imagen,
        _botones_link(regla, comentario=comentario),
    )
    if res.get('success'):
        _recordar_tarjeta_directa(comentario.sesion, True)
        return res
    if isinstance(res.get('error'), dict):
        _recordar_tarjeta_directa(comentario.sesion, False)
    logger.warning('Tarjeta como respuesta privada rechazada (regla %s): %s — se usa el botón de apertura',
                   regla.id, res.get('error'))
    return None


def _entregar_regla(service, regla, sesion, destinatario, nombre, comentario=None, contacto=None):
    """Mensaje final de la regla con la ventana de 24h abierta: tarjeta si la hay (y si Meta la rechaza, botones o
    texto con links) o el DM de siempre."""
    botones = _botones_link(regla, comentario=comentario, contacto=contacto)
    if regla.tiene_tarjeta():
        titulo, subtitulo, imagen = _datos_tarjeta(regla, nombre)
        res = service.enviar_tarjeta(sesion.session_id, destinatario, titulo, subtitulo, imagen, botones)
        if res.get('success'):
            return res
        logger.warning('Tarjeta rechazada (regla %s): %s — se envía el mensaje con botones', regla.id, res.get('error'))
    return _entregar_mensaje_dm(service, sesion, destinatario, personalizar(regla.mensaje_dm, nombre), botones)


def _entregar_mensaje_dm(service, sesion, destinatario, texto, botones):
    """DM normal (ventana de 24h abierta): con botones de link si la regla los
    tiene; si la plantilla falla, manda los links dentro del texto."""
    if botones:
        res = service.enviar_botones(sesion.session_id, destinatario, texto, botones)
        if res.get('success'):
            return res
        logger.warning('DM con botones de link rechazado: %s — se envía con links en el texto',
                       res.get('error'))
    return service.send_text_message(sesion.session_id, destinatario, _texto_con_links(texto, botones))


def _aplicar_etiqueta(regla, sesion, external_id):
    if not (regla.etiqueta_id and external_id):
        return
    try:
        contacto = Contacto.objects.filter(
            sesion=sesion, external_id=external_id, status=True,
        ).first()
        if contacto:
            contacto.etiquetas.add(regla.etiqueta_id)
    except Exception:
        logger.exception('Etiqueta automática falló (regla %s)', regla.id)


def _contar_uso(regla):
    ReglaComentario.objects.filter(pk=regla.pk).update(
        usos=F('usos') + 1, ultimo_uso=timezone.now(),
    )


def _marcar_dm_enviado(comentario, res):
    comentario.dm_enviado = True
    comentario.save()
    _vincular_conversacion(comentario, res.get('recipient_id'))


def _enviar_dm_regla(comentario, regla):
    """Private reply de la regla (Meta permite UNA por comentario).

    Orden: DM con botón (apertura o exigir seguir) → DM con botones de link →
    DM de texto. Cada paso que Meta rechaza cae al siguiente para no perder el
    lead; si cae el de exigir seguir, se entrega sin exigirlo (falla abierto).
    """
    nombre = comentario.autor_username
    texto_dm = personalizar(regla.mensaje_dm, nombre)
    service = service_por_canal(comentario.canal)
    if service is None:
        return _error_canal_no_soportado(comentario.canal)
    sid, cid = comentario.sesion.session_id, comentario.comment_id

    apertura = _textos_apertura(regla)
    if regla.tiene_tarjeta():
        if not apertura and _tarjeta_directa_permitida(comentario.sesion):
            res = _enviar_tarjeta_directa(service, comentario, regla, nombre)
            if res:
                _marcar_dm_enviado(comentario, res)
                return res
        if not apertura:
            apertura = (TEXTO_APERTURA_TARJETA, BOTON_TARJETA)
    if apertura:
        texto, boton = apertura
        res = service.enviar_dm_boton_desde_comentario(
            sid, cid, personalizar(texto, nombre), boton, payload_boton_regla(regla, comentario),
        )
        if res.get('success'):
            _marcar_dm_enviado(comentario, res)
            return res
        logger.warning('DM con botón rechazado (regla %s): %s — se envía el DM directo',
                       regla.id, res.get('error'))

    botones = _botones_link(regla, comentario=comentario)
    if botones:
        res = service.enviar_botones_desde_comentario(sid, cid, texto_dm, botones)
        if res.get('success'):
            _marcar_dm_enviado(comentario, res)
            return res
        logger.warning('DM con links rechazado (regla %s): %s — van en el texto',
                       regla.id, res.get('error'))
    return enviar_dm_comentario(comentario, _texto_con_links(texto_dm, botones), None)


def _clasificar_ia(comentario, reglas, texto_normalizado):
    candidatas = [r for r in reglas if (r.intencion or '').strip()]
    if not candidatas:
        return None
    try:
        from agents_ai.ai_actions.comentarios_social import clasificar_comentario
        regla, confianza = clasificar_comentario(
            comentario.texto, candidatas, comentario.sesion, comentario.canal,
            texto_normalizado=texto_normalizado,
        )
    except Exception:
        logger.exception('Clasificación IA falló para %s', comentario.comment_id)
        return None
    if regla:
        logger.info('IA eligió la regla %s para %s (confianza %.2f)',
                    regla.id, comentario.comment_id, confianza)
    return regla


def _aplicar_regla(comentario, regla, via):
    comentario.regla = regla
    comentario.via_regla = via
    ComentarioSocial.objects.filter(pk=comentario.pk).update(regla=regla, via_regla=via)

    respuesta = elegir_respuesta_publica(regla, comentario)
    if respuesta:
        try:
            responder_comentario(comentario, respuesta, None)
        except Exception:
            logger.exception('Respuesta pública automática falló (regla %s)', regla.id)

    if regla.mensaje_dm and not comentario.dm_enviado:
        try:
            _enviar_dm_regla(comentario, regla)
        except Exception:
            logger.exception('DM automático falló (regla %s)', regla.id)

    _aplicar_etiqueta(regla, comentario.sesion, comentario.autor_external_id)
    _contar_uso(regla)
    logger.info('Regla de comentario %s aplicada a %s (%s)', regla.id, comentario.comment_id, via)
    return regla


def procesar_reglas_comentario(comentario):
    """Motor comentario→DM. Devuelve la regla aplicada o None.

    Primero se prueban las reglas de la publicación y después las generales de la cuenta
    (`orden_del_motor`).

    1. Reglas con palabras clave, en orden: gana la primera que coincide
       (palabras completas, sin tildes ni mayúsculas: `palabra_en_texto`).
    2. Si ninguna coincidió, la IA elige entre las reglas con `intencion`
       (`agents_ai.ai_actions.comentarios_social`). Corre antes de la primera
       regla «para todos» para que esa siga siendo el último recurso.
    3. Regla sin keywords ni intención = para todos los comentarios.

    `media_id` en la regla la acota a una publicación.
    """
    reglas = sorted((
        r for r in (ReglaComentario.objects
                    .filter(sesion=comentario.sesion, canal=comentario.canal,
                            activa=True, status=True)
                    .select_related('etiqueta')
                    .prefetch_related('enlaces')
                    .order_by('orden', 'id'))
        if not r.media_id or regla_es_de_la_publicacion(r.media_id, comentario.canal, comentario.media_id)
    ), key=orden_del_motor)
    texto = _normalizar(comentario.texto)
    ia_evaluada = False
    for regla in reglas:
        if _keywords_coinciden(regla, texto):
            return _aplicar_regla(comentario, regla, 'palabra')
        if not _es_para_todos(regla):
            continue
        if not ia_evaluada:
            ia_evaluada = True
            elegida = _clasificar_ia(comentario, reglas, texto)
            if elegida:
                return _aplicar_regla(comentario, elegida, 'ia')
        return _aplicar_regla(comentario, regla, 'todos')
    if not ia_evaluada:
        elegida = _clasificar_ia(comentario, reglas, texto)
        if elegida:
            return _aplicar_regla(comentario, elegida, 'ia')
    return None


def procesar_postback_regla(sesion, evento_messaging):
    """Toque del botón del DM de apertura → entrega el Mensaje DM final.

    Con «exigir seguir» (Instagram) primero pregunta a Meta si la persona sigue
    la cuenta: si no, le vuelve a pedir que siga con el mismo botón; si Meta no
    lo informa, entrega igual (falla abierto, un seguidor nunca queda trabado).
    Tras entregar, programa el mensaje de seguimiento si la regla lo tiene.

    Devuelve True si el postback era de una regla (atendido aunque no se haya
    enviado nada), False si es otro postback. El claim sobre `dm_entregado_en`
    evita el doble envío por reentregas o doble toque.
    """
    payload = ((evento_messaging.get('postback') or {}).get('payload') or '')
    if not payload.startswith(PREFIJO_POSTBACK):
        return False
    sender_id = str((evento_messaging.get('sender') or {}).get('id') or '')
    try:
        regla_id, comentario_id = (int(x) for x in payload[len(PREFIJO_POSTBACK):].split(':', 1))
    except (TypeError, ValueError):
        logger.warning('Postback de regla mal formado: %r', payload)
        return True
    regla = (ReglaComentario.objects.filter(pk=regla_id, sesion=sesion, status=True)
             .prefetch_related('enlaces').first())
    comentario = ComentarioSocial.objects.filter(
        pk=comentario_id, sesion=sesion, status=True,
    ).select_related('sesion').first()
    if not (sender_id and regla and comentario and regla.mensaje_dm) or comentario.dm_entregado_en:
        return True
    service = service_por_canal(comentario.canal)
    if service is None:
        return True
    nombre = comentario.autor_username

    if regla.exigir_seguir and comentario.canal == 'instagram':
        estado = service.sigue_a_la_cuenta(sesion.session_id, sender_id)
        if estado.get('sigue') is False:
            if estado_compartido.add(f'regla_pedir_seguir_{comentario.pk}', 1, 20):
                service.enviar_botones(sesion.session_id, sender_id,
                                       personalizar(regla.mensaje_no_sigue or TEXTO_NO_SIGUE, nombre),
                                       [{'tipo': 'postback', 'titulo': regla.boton_apertura or BOTON_SEGUIR,
                                         'payload': payload}])
            return True

    entregado_en = timezone.now()
    reclamado = ComentarioSocial.objects.filter(
        pk=comentario.pk, dm_entregado_en__isnull=True,
    ).update(dm_entregado_en=entregado_en)
    if not reclamado:
        return True
    res = _entregar_regla(service, regla, sesion, sender_id, nombre, comentario=comentario)
    if not res.get('success'):
        ComentarioSocial.objects.filter(pk=comentario.pk).update(dm_entregado_en=None)
        logger.warning('Entrega del DM tras el botón falló (regla %s): %s', regla.id, res.get('error'))
        return True
    campos = {'destinatario_dm': sender_id}
    if (regla.mensaje_seguimiento or '').strip():
        minutos = min(max(1, regla.minutos_seguimiento or 0), MAX_MINUTOS_SEGUIMIENTO)
        campos['seguimiento_en'] = entregado_en + timedelta(minutes=minutos)
    ComentarioSocial.objects.filter(pk=comentario.pk).update(**campos)
    return True


def _respondio_desde(comentario):
    """¿La persona escribió por DM después de recibir el mensaje?"""
    return MensajeWhatsApp.objects.filter(
        conversacion__contacto__sesion=comentario.sesion,
        remitente=f'{comentario.destinatario_dm}@s.whatsapp.net',
        fecha__gte=comentario.dm_entregado_en,
    ).exists()


def enviar_seguimientos_pendientes(limite=100):
    """Manda los mensajes de seguimiento vencidos (cron
    `enviar_seguimientos_comentarios.py`). Se cancela si la persona ya escribió
    (la atiende el agente) o si pasaron más de 23h desde la entrega (Meta cierra
    la ventana de 24h). Claim atómico vaciando `seguimiento_en`.

    Devuelve `(enviados, cancelados, fallidos)`.
    """
    ahora = timezone.now()
    pendientes = (ComentarioSocial.objects
                  .filter(status=True, seguimiento_en__lte=ahora,
                          seguimiento_enviado_en__isnull=True,
                          sesion__status=True, sesion__activo=True)
                  .exclude(destinatario_dm='')
                  .select_related('regla', 'sesion')
                  .order_by('seguimiento_en')[:limite])
    enviados = cancelados = fallidos = 0
    for c in pendientes:
        reclamado = ComentarioSocial.objects.filter(
            pk=c.pk, seguimiento_en=c.seguimiento_en,
        ).update(seguimiento_en=None)
        if not reclamado:
            continue
        regla = c.regla
        if (not regla or not regla.status or not regla.activa
                or not (regla.mensaje_seguimiento or '').strip()
                or not c.dm_entregado_en
                or ahora - c.dm_entregado_en > timedelta(hours=23)
                or _respondio_desde(c)):
            cancelados += 1
            continue
        service = service_por_canal(c.canal)
        if service is None:
            cancelados += 1
            continue
        res = service.send_text_message(
            c.sesion.session_id, c.destinatario_dm,
            personalizar(regla.mensaje_seguimiento, c.autor_username),
        )
        if res.get('success'):
            ComentarioSocial.objects.filter(pk=c.pk).update(seguimiento_enviado_en=timezone.now())
            enviados += 1
        else:
            logger.warning('Seguimiento del comentario %s falló: %s', c.pk, res.get('error'))
            fallidos += 1
    return enviados, cancelados, fallidos


CANAL_REGLA_POR_CANAL_CONTACTO = {
    'instagram': 'instagram',
    'messenger': 'facebook',
}


def es_texto_trivial(texto):
    """Respuestas que no piden nada: solo emojis o signos, menos de 3 letras, risas (jaja, jeje, jajaja), saludos o
    muletillas sueltas (ok, gracias, hola). Las usa el modo «cualquier respuesta a esta historia»."""
    normal = re.sub(r'\s+', ' ', _normalizar(texto)).strip()
    letras = re.sub(r'[^a-z]', '', normal)
    if len(letras) < LETRAS_MINIMAS_RESPUESTA:
        return True
    if normal in PALABRAS_TRIVIALES or letras in PALABRAS_TRIVIALES:
        return True
    if re.fullmatch(r'(?:[jh][aeiou]){2,}[jh]?|(.)\1{2,}|(?:xd)+', letras):
        return True
    return False


def _ids_de_historias(sesion):
    return set(HistoriaSocial.objects.filter(sesion=sesion, status=True).values_list('id_externo', flat=True))


def _conversacion_atendida(contacto):
    """¿Ya la atiende un asesor? Entonces una respuesta a una historia no debe disparar un mensaje automático."""
    return ConversacionWhatsApp.objects.filter(
        contacto=contacto, status=True, conversacion_finalizada=False, asignado_a__isnull=False,
    ).exists()


def procesar_reglas_dm(contacto, texto, story_id=''):
    """Disparo por DM: misma keyword, pero escrita por mensaje directo o como
    respuesta a una historia (Instagram entrega esas respuestas como DM, con el
    id de la historia en `reply_to.story`: `story_id`).

    Evalúa reglas con `disparar_por_dm`. Una regla normal necesita palabras clave
    (sin ellas se comería todos los DMs). Una regla ligada a una historia (su
    `media_id` es una `HistoriaSocial` de la cuenta) solo responde a esa historia:
    con palabras clave como las demás y, sin palabras, a cualquier respuesta que
    pida algo: nunca a emojis, risas o saludos sueltos (`es_texto_trivial`) ni si
    ya la atiende un asesor. Cada regla dispara una vez cada 24h por contacto: si
    la persona repite, ya contesta el agente. Envía el Mensaje DM (con tarjeta o
    botones de link si la regla los tiene) y devuelve True si lo mandó.
    """
    canal = CANAL_REGLA_POR_CANAL_CONTACTO.get(contacto.canal or '')
    if not canal or not texto:
        return False
    reglas = (ReglaComentario.objects
              .filter(sesion=contacto.sesion, canal=canal, activa=True,
                      status=True, disparar_por_dm=True)
              .prefetch_related('enlaces')
              .order_by('orden', 'id'))
    historias = _ids_de_historias(contacto.sesion) if canal == 'instagram' else set()
    texto_n = _normalizar(texto)
    story_id = str(story_id or '')
    for regla in reglas:
        if regla.media_id and regla.media_id in historias:
            if regla.media_id != story_id:
                continue
            if regla.lista_keywords():
                if not _keywords_coinciden(regla, texto_n):
                    continue
            elif es_texto_trivial(texto) or _conversacion_atendida(contacto):
                continue
        elif not _keywords_coinciden(regla, texto_n):
            continue
        if not estado_compartido.add(f'regla_dm_{regla.id}_{contacto.id}', 1, VENTANA_REPETICION_DM):
            return False
        _aplicar_etiqueta(regla, contacto.sesion, contacto.external_id)
        _contar_uso(regla)
        logger.info('Regla %s disparada por DM del contacto %s', regla.id, contacto.id)
        service = service_por_canal(canal)
        if not regla.mensaje_dm or service is None:
            return False
        res = _entregar_regla(service, regla, contacto.sesion, contacto.from_number,
                              contacto.contacto_nombre, contacto=contacto)
        return bool(res.get('success'))
    return False


def procesar_reglas_mencion(contacto):
    """Alguien mencionó la cuenta en su historia (Instagram): la primera regla activa con
    `disparar_por_mencion` le manda su Mensaje DM, una vez al día por persona y regla.

    No confirmado con Meta si la mención abre la ventana de 24h para responder: si Graph rechaza el envío,
    queda en el log y la conversación sigue su camino normal. Devuelve True si lo mandó.
    """
    if contacto.canal != 'instagram':
        return False
    propio = _id_cuenta_propia(contacto.sesion, 'instagram')
    if propio and str(contacto.external_id or '') == propio:
        return False
    regla = (ReglaComentario.objects
             .filter(sesion=contacto.sesion, canal='instagram', activa=True, status=True, disparar_por_mencion=True)
             .exclude(mensaje_dm='')
             .prefetch_related('enlaces')
             .order_by('orden', 'id')
             .first())
    if regla is None:
        return False
    if not estado_compartido.add(f'regla_mencion_{regla.id}_{contacto.id}', 1, VENTANA_MENCION):
        return False
    service = service_por_canal('instagram')
    if service is None:
        return False
    _aplicar_etiqueta(regla, contacto.sesion, contacto.external_id)
    _contar_uso(regla)
    logger.info('Regla %s disparada por mención en historia del contacto %s', regla.id, contacto.id)
    res = _entregar_regla(service, regla, contacto.sesion, contacto.from_number,
                          contacto.contacto_nombre, contacto=contacto)
    if not res.get('success'):
        logger.warning('Respuesta a mención en historia rechazada (regla %s): %s', regla.id, res.get('error'))
    return bool(res.get('success'))


def _id_cuenta_propia(sesion, canal):
    if canal == 'facebook':
        return str(getattr(getattr(sesion, 'config_messenger', None), 'page_id', '') or '')
    return str(getattr(getattr(sesion, 'config_instagram', None), 'ig_user_id', '') or '')


def _fecha_api(texto_fecha):
    if not texto_fecha:
        return None
    try:
        return datetime.strptime(texto_fecha, '%Y-%m-%dT%H:%M:%S%z')
    except (ValueError, TypeError):
        return None


def reconciliar_comentarios_sesion(sesion, canal, horas=24, max_publicaciones=10, max_acciones=30):
    """Red de seguridad del webhook: Meta no avisa de una parte de los
    comentarios (colapsados, cuentas nuevas o sin seguidores, filtrados). Revisa
    las publicaciones recientes y pasa por el motor de reglas los comentarios
    que no están en BD, son de las últimas `horas`, no son de la propia cuenta
    y la cuenta todavía no respondió en el hilo.

    Topes por corrida (publicaciones y acciones) para no gatillar el rate limit
    de Graph (error 368). Devuelve `(procesados, error)`.
    """
    service = service_por_canal(canal)
    if service is None:
        return 0, f'Canal {canal} sin soporte.'
    reglas = ReglaComentario.objects.filter(sesion=sesion, canal=canal, activa=True, status=True)
    media_ids = [m for m in reglas.exclude(media_id='').values_list('media_id', flat=True).distinct()]
    if reglas.filter(media_id='').exists():
        res = service.listar_publicaciones(sesion.session_id, limite=max_publicaciones)
        if not res.get('success'):
            return 0, str(res.get('error'))[:300]
        for p in res.get('publicaciones') or []:
            if p.get('id') and p['id'] not in media_ids:
                media_ids.append(p['id'])
    propio = _id_cuenta_propia(sesion, canal)
    limite = datetime.now(dt_timezone.utc) - timedelta(hours=horas)
    procesados = 0
    for media_id in media_ids:
        res = service.listar_comentarios_publicacion(sesion.session_id, media_id)
        if not res.get('success'):
            return procesados, str(res.get('error'))[:300]
        comentarios = res.get('comentarios') or []
        respondidos = {c.get('parent_id') for c in comentarios
                       if propio and c.get('autor_id') == propio and c.get('parent_id')}
        ids = [c.get('id') for c in comentarios if c.get('id')]
        existentes = set(ComentarioSocial.objects.filter(
            comment_id__in=ids).values_list('comment_id', flat=True))
        for c in comentarios:
            cid = c.get('id')
            if not cid or cid in existentes or cid in respondidos:
                continue
            if propio and c.get('autor_id') == propio:
                continue
            fecha = _fecha_api(c.get('fecha'))
            if fecha is None or fecha < limite:
                continue
            if procesados >= max_acciones:
                return procesados, ''
            creado = _persistir_comentario(sesion, canal, cid, {
                'parent_id': c.get('parent_id') or '',
                'media_id': str(media_id),
                'autor_external_id': c.get('autor_id') or '',
                'autor_username': c.get('autor_nombre') or '',
                'texto': c.get('texto') or '',
                'fecha_comentario': _fecha_convencion_proyecto(fecha),
                'payload_json': {'origen': 'reconciliador', **c},
            }, correr_reglas=True)
            if creado:
                procesados += 1
    return procesados, ''


def _facebook_no_deja_responder_a_la_respuesta(comentario, res):
    """Facebook solo admite respuestas sobre el comentario principal: al responder a una respuesta (un comentario con
    `parent_id`) Graph devuelve el código 100 («does not support this operation»)."""
    error = res.get('error')
    return (comentario.canal == 'facebook' and bool(comentario.parent_id) and not res.get('success')
            and isinstance(error, dict) and error.get('code') == 100)


def responder_comentario(comentario, texto, usuario):
    """Respuesta pública al comentario vía Graph API y actualiza estado local.

    En Facebook, si el comentario es una respuesta dentro de un hilo y Graph no deja responderle directamente, la
    respuesta se publica en el mismo hilo (sobre el comentario principal) y el resultado lleva `en_hilo=True`."""
    service = service_por_canal(comentario.canal)
    if service is None:
        return _error_canal_no_soportado(comentario.canal)
    res = service.responder_comentario(
        comentario.sesion.session_id, comentario.comment_id, texto
    )
    if _facebook_no_deja_responder_a_la_respuesta(comentario, res):
        res = service.responder_comentario(comentario.sesion.session_id, comentario.parent_id, texto)
        if res.get('success'):
            res['en_hilo'] = True
    if res.get('success'):
        comentario.respuesta_texto = texto
        comentario.estado = 'respondido'
        comentario.respondido_por = usuario
        comentario.respondido_en = timezone.now()
        comentario.save()
    return res


def ocultar_comentario(comentario, ocultar=True):
    """Oculta o vuelve a mostrar el comentario en la publicación."""
    service = service_por_canal(comentario.canal)
    if service is None:
        return _error_canal_no_soportado(comentario.canal)
    res = service.ocultar_comentario(
        comentario.sesion.session_id, comentario.comment_id, ocultar
    )
    if res.get('success'):
        if ocultar:
            comentario.estado = 'oculto'
        else:
            comentario.estado = 'respondido' if comentario.respuesta_texto else 'nuevo'
        comentario.save()
    return res


def enviar_dm_comentario(comentario, texto, usuario):
    """Private reply: envía un DM al autor del comentario (ventana Meta de 7 días).

    Si sale, deja el envío en Conversaciones: crea (o reutiliza) el contacto con el id que da Meta, igual que el
    webhook cuando la persona escribe, abre su conversación y guarda el mensaje enviado. Así se ve que se envió y
    se le puede hacer seguimiento antes de que responda (pedido del dueño del 2026-12-05).
    """
    service = service_por_canal(comentario.canal)
    if service is None:
        return _error_canal_no_soportado(comentario.canal)
    res = service.enviar_dm_desde_comentario(
        comentario.sesion.session_id, comentario.comment_id, texto
    )
    if res.get('success'):
        comentario.dm_enviado = True
        comentario.save()
        _vincular_conversacion(comentario, res.get('recipient_id'), texto, usuario, res.get('message_id'))
    return res


CANAL_CONTACTO = {'instagram': 'instagram', 'facebook': 'messenger'}


def _contacto_del_autor(comentario, recipient_id):
    """El contacto del autor con el id de Meta: el que ya existe o uno nuevo con los mismos datos que crea el webhook
    (`from_number` `<id>@s.whatsapp.net`, `external_id` y el canal de la red)."""
    contacto = Contacto.objects.filter(sesion=comentario.sesion, external_id=str(recipient_id), status=True).first()
    if contacto:
        return contacto
    contacto, _nuevo = Contacto.objects.get_or_create(sesion=comentario.sesion,
                                                      from_number=f'{recipient_id}@s.whatsapp.net')
    cambios = []
    for campo, valor in (('contacto_numero', str(recipient_id)), ('external_id', str(recipient_id)),
                         ('canal', CANAL_CONTACTO.get(comentario.canal, comentario.canal)),
                         ('contacto_nombre', comentario.autor_username or '')):
        if valor and not getattr(contacto, campo):
            setattr(contacto, campo, valor)
            cambios.append(campo)
    if contacto.canal == 'whatsapp' and comentario.canal in CANAL_CONTACTO:
        contacto.canal = CANAL_CONTACTO[comentario.canal]
        cambios.append('canal')
    if cambios:
        contacto.save()
    return contacto


def _vincular_conversacion(comentario, recipient_id, texto='', usuario=None, mensaje_id=None):
    if not recipient_id:
        return
    from django.db import transaction
    try:
        with transaction.atomic():
            contacto = _contacto_del_autor(comentario, recipient_id)
            conversacion, _creada = ConversacionWhatsApp.obtener_o_crear_activa(contacto)
            if texto:
                ahora = timezone.now()
                MensajeWhatsApp.objects.create(
                    conversacion=conversacion, remitente=comentario.sesion.numero or '', mensaje=texto, tipo='texto',
                    fecha=ahora, leido=True, fecha_leido=ahora, agente=usuario if getattr(usuario, 'pk', None) else None,
                    es_automatico=usuario is None, estado_envio='enviado', mensaje_id_externo=mensaje_id or None)
                Contacto.objects.filter(pk=contacto.pk).update(fecha_ultimo_mensaje=ahora)
    except Exception:
        logger.exception('No se pudo dejar en Conversaciones el mensaje directo del comentario %s', comentario.pk)
        return
    if conversacion:
        comentario.conversacion = conversacion
        comentario.save()
        try:
            from .origen_campana import desde_comentario
            desde_comentario(comentario, contacto, conversacion)
        except Exception:
            logger.exception("No se pudo registrar el origen de campaña del comentario %s", comentario.pk)
