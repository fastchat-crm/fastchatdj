"""Lagunas del asistente (lote 5 de `.ai/docs/propuesta_asistente_ia.md`, 14-dic-2026).

Una laguna es una pregunta de un cliente que el asistente no supo responder bien. Sin tabla nueva, salen de lo que ya
se guarda:
- las respuestas del asistente (`MensajeWhatsApp.ia_generado`) que dicen que no tiene el dato («No tengo esa
  información», «no lo tengo a mano», «lo consulto y te aviso»…), con la pregunta del cliente que vino antes;
- las respuestas que un asesor marcó como incorrectas (`FeedbackMensajeBot`), con la corrección que escribió.
Se ven solo las de las conversaciones que el usuario puede ver (`conversaciones_del_equipo`): en el perfil Normal, las
de su organización. Igual con WhatsApp QR (Baileys) que con Meta: los mensajes se guardan igual.

Responder una laguna crea una pregunta frecuente **pendiente** (se aprueba en la misma pestaña, como las del lote 2) o
agrega la respuesta a un texto de conocimiento (`DetalleAgentesAI` tipo texto). Resolver o descartar deja una traza
por cada respuesta del asistente (`TrazaMensajeIA`, etapas `laguna_resuelta` y `laguna_descartada`), que la saca de
la lista.
"""
import re
import unicodedata
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

DIAS = 90
MAX_RESPUESTAS = 500
ETAPA_RESUELTA = 'laguna_resuelta'
ETAPA_DESCARTADA = 'laguna_descartada'
COMO_FAQ, COMO_FUENTE = 'faq', 'fuente'
FUENTE_NUEVA = 'nueva'
NOMBRE_FUENTE_NUEVA = 'Respuestas a preguntas de clientes'
TIPO_TEXTO = 3
MAX_PREGUNTA, MAX_RESPUESTA = 500, 3000
RED = {'baileys': 'WhatsApp QR', 'meta': 'WhatsApp API', 'instagram': 'Instagram', 'messenger': 'Messenger',
       'tiktok': 'TikTok'}
NO_SUPO = ('no tengo esa informaci|no tengo informaci|no tengo (ese|el) dato|'
           'no cuento con (esa|ese|la|el) (informaci|dato)|no dispongo de (esa |ese |la |el )?(informaci|dato)|'
           'no lo tengo a mano|no tengo a mano|no encuentro (esa|ese|la|el) (informaci|dato)|'
           'lo (confirmo|consulto|reviso) y te (escribo|aviso|cuento|confirmo)|lo (confirmo|consulto) y vuelvo')
_NO_SUPO = re.compile(NO_SUPO, re.IGNORECASE)


class ErrorLaguna(ValueError):
    pass


def parece_que_no_supo(texto):
    return bool(_NO_SUPO.search(texto or ''))


def _clave(texto):
    """La misma pregunta escrita distinto cuenta una vez: sin tildes, signos ni mayúsculas."""
    sin_tildes = unicodedata.normalize('NFKD', texto or '').encode('ascii', 'ignore').decode('ascii').lower()
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', sin_tildes).split())


def _es_del_negocio(mensaje, sesion):
    return mensaje.ia_generado or mensaje.es_automatico or mensaje.agente_id is not None or \
        mensaje.remitente in ('', sesion.numero or '')


def _pregunta_y_respuesta_del_asesor(respuesta_bot):
    """La pregunta del cliente justo antes de la respuesta del asistente y, si un asesor contestó después, lo que dijo."""
    from whatsapp.models import MensajeWhatsApp
    sesion = respuesta_bot.conversacion.contacto.sesion
    pregunta = None
    for mensaje in (MensajeWhatsApp.objects.filter(conversacion_id=respuesta_bot.conversacion_id,
                                                   fecha__lte=respuesta_bot.fecha, eliminado=False)
                    .exclude(pk=respuesta_bot.pk).order_by('-fecha', '-id')[:6]):
        if not _es_del_negocio(mensaje, sesion) and (mensaje.mensaje or '').strip():
            pregunta = mensaje
            break
    asesor = ''
    for mensaje in (MensajeWhatsApp.objects.filter(conversacion_id=respuesta_bot.conversacion_id,
                                                   fecha__gte=respuesta_bot.fecha, eliminado=False)
                    .exclude(pk=respuesta_bot.pk).order_by('fecha', 'id')[:6]):
        if mensaje.ia_generado or mensaje.es_automatico:
            continue
        if _es_del_negocio(mensaje, sesion) and (mensaje.mensaje or '').strip():
            asesor = mensaje.mensaje.strip()
            break
    return pregunta, asesor


def _ya_atendidas(ids):
    from whatsapp.models import TrazaMensajeIA
    return set(TrazaMensajeIA.objects.filter(mensaje_id__in=ids, etapa__in=(ETAPA_RESUELTA, ETAPA_DESCARTADA))
               .values_list('mensaje_id', flat=True))


def _casos(agente, usuario):
    """Cada respuesta del asistente que no supo o que un asesor marcó mal, sin resolver ni descartar."""
    from whatsapp.models import MensajeWhatsApp
    from whatsapp.permisos_sesion import conversaciones_del_equipo
    from .models import FeedbackMensajeBot
    corte = timezone.now() - timedelta(days=DIAS)
    visibles = conversaciones_del_equipo(usuario).filter(contacto__sesion__agente_ia=agente)
    respuestas = list(MensajeWhatsApp.objects.filter(conversacion__in=visibles, ia_generado=True, eliminado=False,
                                                     fecha__gte=corte, mensaje__iregex=NO_SUPO)
                      .select_related('conversacion__contacto__sesion').order_by('-fecha')[:MAX_RESPUESTAS])
    correcciones = {
        f.mensaje_id: f for f in FeedbackMensajeBot.objects.filter(
            Q(agente=agente) | Q(agente__isnull=True), es_correcto=False, mensaje__conversacion__in=visibles,
            fecha__gte=corte).select_related('mensaje__conversacion__contacto__sesion')}
    vistos = {m.pk for m in respuestas}
    respuestas += [f.mensaje for mensaje_id, f in correcciones.items() if mensaje_id not in vistos]
    atendidas = _ya_atendidas([m.pk for m in respuestas])
    casos = []
    for respuesta in respuestas:
        if respuesta.pk in atendidas:
            continue
        pregunta, asesor = _pregunta_y_respuesta_del_asesor(respuesta)
        correccion = correcciones.get(respuesta.pk)
        texto = ((correccion.pregunta_original if correccion else '') or (pregunta.mensaje if pregunta else '')).strip()
        if not texto:
            continue
        sesion = respuesta.conversacion.contacto.sesion
        casos.append({
            'respuesta_id': respuesta.pk, 'pregunta': texto[:MAX_PREGUNTA], 'pregunta_id': pregunta.pk if pregunta
            else None, 'respuesta_bot': (respuesta.mensaje or '').strip()[:600], 'fecha': respuesta.fecha,
            'conversacion_id': respuesta.conversacion_id,
            'cuenta': f'{sesion.nombre or sesion.numero or "Cuenta"} · {RED.get(sesion.proveedor, sesion.proveedor)}',
            'sugerencia': ((correccion.correccion if correccion else '') or asesor)[:MAX_RESPUESTA],
            'de_quien': 'corrección del asesor' if correccion and correccion.correccion else
            'respuesta del asesor' if asesor else '',
        })
    return casos


def lagunas_de(agente, usuario):
    """Las lagunas agrupadas por pregunta, de la más repetida a la menos: [{'ids', 'pregunta', 'veces', 'fecha',
    'cuentas', 'respuesta_bot', 'sugerencia', 'de_quien', 'conversacion_id'}]."""
    grupos = {}
    for caso in _casos(agente, usuario):
        grupo = grupos.setdefault(_clave(caso['pregunta']), {
            'ids': [], 'pregunta': caso['pregunta'], 'veces': 0, 'fecha': caso['fecha'], 'cuentas': [],
            'respuesta_bot': caso['respuesta_bot'], 'sugerencia': '', 'de_quien': '', 'pregunta_id': caso['pregunta_id'],
            'conversacion_id': caso['conversacion_id']})
        grupo['ids'].append(caso['respuesta_id'])
        grupo['veces'] += 1
        if caso['cuenta'] not in grupo['cuentas']:
            grupo['cuentas'].append(caso['cuenta'])
        if caso['fecha'] > grupo['fecha']:
            grupo['fecha'] = caso['fecha']
        if caso['sugerencia'] and not grupo['sugerencia']:
            grupo['sugerencia'], grupo['de_quien'] = caso['sugerencia'], caso['de_quien']
    lista = sorted(grupos.values(), key=lambda g: (-g['veces'], -g['fecha'].timestamp()))
    for grupo in lista:
        grupo['clave'] = ','.join(str(i) for i in sorted(grupo['ids']))
    return lista


def pendientes(agente, usuario):
    """Lo que falta revisar en Conocimiento: preguntas sin respuesta y preguntas frecuentes por aprobar."""
    lagunas = len(lagunas_de(agente, usuario))
    faqs = agente.faqs.filter(status=True, estado='pendiente').count()
    return {'lagunas': lagunas, 'faqs': faqs, 'total': lagunas + faqs}


def fuentes_de_texto(agente):
    from .models import DetalleAgentesAI
    return DetalleAgentesAI.objects.filter(agente=agente, status=True, tipo=TIPO_TEXTO).order_by('id')


def _titulo_fuente(fuente):
    primera = (fuente.descripcion or '').strip().splitlines()[:1]
    return (primera[0][:60] if primera else '') or f'Texto #{fuente.pk}'


def opciones_de_fuente(agente):
    return [{'id': f.pk, 'titulo': _titulo_fuente(f)} for f in fuentes_de_texto(agente)]


def _leer(agente, usuario, datos):
    """Valida el pedido contra las lagunas que el usuario ve hoy: no se puede resolver un mensaje ajeno."""
    ids = {int(i) for i in str(datos.get('ids') or '').split(',') if i.strip().isdigit()}
    grupo = next((g for g in lagunas_de(agente, usuario) if ids and ids <= set(g['ids'])), None)
    if grupo is None:
        raise ErrorLaguna('Esa pregunta ya no está pendiente. Recarga la página.')
    return grupo, sorted(ids)


def _texto(datos, clave, maximo, nombre):
    valor = ' '.join((datos.get(clave) or '').split()) if clave == 'pregunta' else (datos.get(clave) or '').strip()
    if not valor:
        raise ErrorLaguna(f'Escribe {nombre}.')
    if len(valor) > maximo:
        raise ErrorLaguna(f'{nombre.capitalize()} puede tener hasta {maximo} caracteres.')
    return valor


def _fuente(agente, datos):
    elegida = str(datos.get('fuente') or FUENTE_NUEVA)
    if elegida == FUENTE_NUEVA:
        return None
    fuente = fuentes_de_texto(agente).filter(pk=int(elegida) if elegida.isdigit() else 0).first()
    if fuente is None:
        raise ErrorLaguna('Ese texto de conocimiento ya no existe. Elige otro.')
    return fuente


def que_pasara(agente, usuario, datos):
    """«Esto es lo que pasará» antes de guardar. No escribe nada."""
    grupo, ids = _leer(agente, usuario, datos)
    pregunta = _texto(datos, 'pregunta', MAX_PREGUNTA, 'la pregunta')
    _texto(datos, 'respuesta', MAX_RESPUESTA, 'la respuesta')
    veces = 'la vez' if len(ids) == 1 else f'las {len(ids)} veces'
    if datos.get('como') == COMO_FUENTE:
        fuente = _fuente(agente, datos)
        lineas = [f'Se agrega «{pregunta}» y tu respuesta al texto «{_titulo_fuente(fuente)}».' if fuente else
                  f'Se crea el texto «{NOMBRE_FUENTE_NUEVA}» con «{pregunta}» y tu respuesta.',
                  'El asistente vuelve a leer sus textos y desde ese momento lo usa para responder.']
    else:
        lineas = [f'Se crea la pregunta frecuente «{pregunta}» con tu respuesta, pendiente de aprobar.',
                  'El asistente no la usa hasta que la apruebes en «Preguntas frecuentes», en esta misma pestaña.']
    lineas.append(f'Esta pregunta sale de la lista ({veces} que el asistente no supo responderla).')
    lineas.append('No se le escribe nada a ningún cliente.')
    return lineas


def _marcar(ids, etapa, usuario, detalle):
    import json
    from whatsapp.models import MensajeWhatsApp, TrazaMensajeIA
    for mensaje in MensajeWhatsApp.objects.filter(pk__in=ids).select_related('conversacion__contacto__sesion'):
        contacto = mensaje.conversacion.contacto
        TrazaMensajeIA.objects.create(etapa=etapa, sesion=contacto.sesion, conversacion=mensaje.conversacion,
                                      mensaje=mensaje, numero=contacto.from_number, nivel='info',
                                      detalle=json.dumps({**detalle, 'usuario': usuario.pk}, ensure_ascii=False))


def responder(agente, usuario, datos):
    """Guarda la respuesta de una laguna como pregunta frecuente pendiente o en un texto de conocimiento. Devuelve un
    texto para el aviso."""
    from whatsapp.models import MensajeWhatsApp
    from .models import DetalleAgentesAI, FaqAgente
    grupo, ids = _leer(agente, usuario, datos)
    pregunta = _texto(datos, 'pregunta', MAX_PREGUNTA, 'la pregunta')
    respuesta = _texto(datos, 'respuesta', MAX_RESPUESTA, 'la respuesta')
    with transaction.atomic():
        if datos.get('como') == COMO_FUENTE:
            fuente = _fuente(agente, datos)
            bloque = f'Pregunta: {pregunta}\nRespuesta: {respuesta}'
            if fuente is None:
                fuente = DetalleAgentesAI(agente=agente, tipo=TIPO_TEXTO,
                                          descripcion=f'{NOMBRE_FUENTE_NUEVA}\n\n{bloque}')
            else:
                fuente.descripcion = f'{(fuente.descripcion or "").rstrip()}\n\n{bloque}'
            fuente.save()
            detalle, aviso = {'como': COMO_FUENTE, 'fuente': fuente.pk}, f'Agregado a «{_titulo_fuente(fuente)}».'
        else:
            origen = MensajeWhatsApp.objects.filter(pk=grupo['pregunta_id']).first() if grupo['pregunta_id'] else None
            faq = FaqAgente.objects.create(
                agente=agente, pregunta=pregunta, respuesta=respuesta, estado='pendiente',
                origen='feedback' if grupo['de_quien'] == 'corrección del asesor' else 'conversacion',
                conversacion_origen_id=grupo['conversacion_id'], mensaje_origen=origen)
            detalle, aviso = {'como': COMO_FAQ, 'faq': faq.pk}, 'Pregunta frecuente creada: apruébala para que el ' \
                                                                 'asistente la use.'
        _marcar(ids, ETAPA_RESUELTA, usuario, detalle)
    return aviso


def descartar(agente, usuario, datos):
    """La pregunta no necesita respuesta (un saludo, algo que el negocio no ofrece): sale de la lista."""
    _grupo, ids = _leer(agente, usuario, datos)
    with transaction.atomic():
        _marcar(ids, ETAPA_DESCARTADA, usuario, {'como': 'descartada'})
    return len(ids)
