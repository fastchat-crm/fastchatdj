"""Ventana "Publicación y comentarios" y lo que comparte con la lista de comentarios.

Pedido del dueño (2026-11-28): ver la publicación a un lado y sus comentarios como una ventana de mensajes, en un
modal de la misma pantalla (también reels y videos), y que la lista general de comentarios quede en el grupo de
Publicaciones, presentada como bandeja.

- `respuesta_hilo` es el único punto de lectura de la ventana:
  `GET <ruta de comentarios>?action=hilo&cuenta=<id de SesionWhatsApp>&publicacion=<id de la publicación>`, con
  `comentario=<id>` (abre la página del hilo donde está ese comentario), `page=<n>` y `solo_hilo=1` (no vuelve a
  buscar la publicación). Lo llama `view_comentarios.comentariosSinGuardia` con las cuentas que ya filtró
  (`sesiones_vista_completa`) y detrás de la misma guardia que la lista, así el alcance y los permisos son los de
  `comentariosView`. Una cuenta ajena, inexistente o de otra red que la ruta responde igual: 404 "Publicación no
  encontrada". No escribe nada: el hilo son los `ComentarioSocial` guardados, del más reciente hacia atrás, de
  `POR_PAGINA` en `POR_PAGINA`; la publicación sale de la caché de la vista unificada
  (`publicaciones_unificadas.publicaciones_en_vivo`, que solo pide a la red si no la tiene).
- Las acciones (responder, ocultar, mostrar, mensaje directo) siguen siendo los POST de `_procesar_accion`.
  `motivo_claro` traduce el rechazo de la red a palabras del usuario; nunca se muestra el error crudo.
- `vistas_previas` y `fila` arman las filas de la lista con la miniatura de su publicación, sin consultas por fila.

Ver .ai/docs/instagram_comentarios.md § Ventana "Publicación y comentarios".
"""
import logging
from urllib.parse import urlencode

from django.db.models import BooleanField, Case, Count, DateTimeField, Exists, F, Max, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Coalesce, Greatest
from django.http import JsonResponse
from django.utils import formats, timezone
from django.utils.translation import gettext

from core.funciones import encrypt_sesion_id
from meta.errores_token import CODIGOS_ACCESO, texto_error_token

from . import bandeja
from . import publicaciones_unificadas as pub
from .models import CANALES_CON_ACCIONES, PROVEEDOR_POR_CANAL, ComentarioSocial

logger = logging.getLogger(__name__)

POR_PAGINA = 30
PLAZO_VENTANA = 6
PLAZO_MINIATURAS = 3
LARGO_ID = 120
MAXIMO_ID = 2 ** 31 - 1
NO_ENCONTRADA = 'Publicación no encontrada.'
CANAL_DE_PROVEEDOR = {proveedor: canal for canal, proveedor in PROVEEDOR_POR_CANAL.items()}
REDES_CON_VISTA_PREVIA = ('instagram', 'facebook')
SIN_VISTA_PREVIA = ('Esta publicación ya no está entre las más recientes de la cuenta, así que no hay vista previa. '
                    'Sus comentarios siguen aquí.')
SIN_ACCIONES = 'Esta red todavía no permite responder ni ocultar comentarios desde aquí.'
AVISOS_DE_CAUSA = {
    'Token inválido o expirado': 'La conexión de esta cuenta con Meta venció: vuelve a conectarla en Conectar redes.',
    'Falta un permiso o la app no tiene acceso': ('A esta cuenta le falta un permiso de Meta para leer sus publicaciones: '
                                                  'vuelve a conectarla en Conectar redes aceptando todos los permisos.'),
}
QUE_HACE = {
    'responder': 'responder comentarios', 'ocultar': 'ocultar comentarios', 'mostrar': 'volver a mostrar comentarios',
    'enviar_dm': 'enviar mensajes directos',
}
FUERA_DE_PLAZO = ('Meta ya no permite escribirle a esta persona por este comentario: el mensaje directo se puede enviar '
                  'una sola vez y dentro de los 7 días posteriores al comentario.')


def motivo_claro(accion, error):
    """Por qué la red rechazó una acción sobre un comentario, en palabras del usuario y con la salida. `error` es
    lo que devuelve el servicio de Graph: un dict (`code`, `error_subcode`, `message`) o un texto de red o de
    configuración. Nunca devuelve ese error crudo (códigos, tipos, trazas): el código queda en el log."""
    if isinstance(error, dict):
        codigo, sub = error.get('code'), error.get('error_subcode')
        mensaje = str(error.get('message') or '').lower()
        logger.info('La red rechazó %s sobre un comentario: código %s, subcódigo %s', accion, codigo, sub)
        if codigo in CODIGOS_ACCESO:
            return texto_error_token(error)
        if accion == 'enviar_dm' and (codigo == 551 or sub in (2018278, 2534022) or 'allowed window' in mensaje
                                      or 'already replied' in mensaje):
            return FUERA_DE_PLAZO
        if codigo in (3, 10, 803) or (sub == 33 and codigo != 100) or (isinstance(codigo, int) and 200 <= codigo < 300):
            return (f'A esta cuenta le falta un permiso de Meta para {QUE_HACE.get(accion, "esta acción")}. Vuelve a '
                    'conectarla en Conectar redes aceptando todos los permisos; si ya lo hiciste, pide a quien '
                    'administra la plataforma que revise los permisos de la aplicación en Meta.')
        if codigo in (4, 17, 32, 613):
            return 'Meta pide esperar unos minutos antes de seguir. Inténtalo de nuevo en un rato.'
        if codigo == 368:
            return 'Meta restringió temporalmente esta cuenta. Revisa su estado en Meta antes de volver a intentarlo.'
        if codigo == 100:
            return FUERA_DE_PLAZO if accion == 'enviar_dm' else 'Ese comentario ya no existe en la red o no admite esta acción.'
        return 'Meta no aceptó la acción. Inténtalo de nuevo en unos minutos.'
    if 'config' in str(error or ''):
        return 'Esta cuenta no tiene guardada su conexión con Meta. Vuelve a conectarla en Conectar redes.'
    return 'No pudimos comunicarnos con Meta. Inténtalo de nuevo en unos minutos.'


def hace(fecha, ahora=None):
    """Hora relativa corta: 'ahora', 'hace 5 min', 'hace 3 h', 'ayer', 'hace 4 días' o la fecha ('12 nov')."""
    if not fecha:
        return ''
    ahora = ahora or timezone.now()
    if timezone.is_aware(fecha) and not timezone.is_aware(ahora):
        fecha = timezone.make_naive(fecha, timezone.get_current_timezone())
    elif timezone.is_aware(ahora) and not timezone.is_aware(fecha):
        ahora = timezone.make_naive(ahora, timezone.get_current_timezone())
    minutos = int((ahora - fecha).total_seconds() // 60)
    if minutos < 1:
        return 'ahora'
    if minutos < 60:
        return f'hace {minutos} min'
    if minutos < 60 * 24:
        return f'hace {minutos // 60} h'
    dias = minutos // (60 * 24)
    if dias == 1:
        return 'ayer'
    if dias < 7:
        return f'hace {dias} días'
    return formats.date_format(fecha, 'j M' if fecha.year == ahora.year else 'j M Y')


def nombre_autor(comentario):
    """Cómo se nombra al autor: '@usuario' en las redes de nombres de usuario; en Facebook, su nombre tal cual."""
    nombre = (comentario.autor_username or comentario.autor_external_id or '').strip()
    if not nombre:
        return 'Alguien'
    return nombre if comentario.canal == 'facebook' or ' ' in nombre or nombre.startswith('@') else f'@{nombre}'


def filtro_publicacion(canal, media_id):
    """Comentarios de una publicación. Un reel o un video de Facebook se abre por su id de video ('123') y sus
    comentarios llegan con el id de la entrada del feed ('<página>_123'): cuentan los dos."""
    filtro = Q(media_id=media_id)
    if canal == 'facebook' and '_' not in media_id:
        filtro |= Q(media_id__endswith=f'_{media_id}')
    return filtro


def _es_la_publicacion(canal, publicacion, media_id):
    propio = str(publicacion.get('id') or '')
    if propio == media_id:
        return True
    return (canal == 'facebook' and '_' in media_id and str(publicacion.get('media_type') or '').upper() == 'VIDEO'
            and media_id.rsplit('_', 1)[1] == propio)


def _para_ventana(normal):
    """Los campos de una publicación normalizada que pinta la ventana, listos para JSON."""
    fecha = normal.get('fecha')
    return {
        'tipo': normal['tipo'], 'nombre_tipo': normal['nombre_tipo'], 'icono_tipo': normal['icono_tipo'],
        'segmento': normal['segmento'] or '', 'imagen': normal['imagen'], 'video': normal.get('video') or '',
        'texto': normal['texto'], 'enlace': normal['enlace'], 'fecha': fecha.isoformat() if fecha else '',
        'fecha_texto': formats.date_format(fecha, 'j M Y') if fecha else '',
    }


def publicacion_de(usuario, cuenta, canal, media_id):
    """La publicación para el lado izquierdo de la ventana. Siempre devuelve red y cuenta; imagen, video, texto,
    fecha y enlace solo si la publicación está entre las que entrega la vista unificada. Si no, `aviso` dice por
    qué, sin jerga. No lanza: un fallo de la red no impide leer el hilo."""
    datos = {
        'id': media_id, 'red': canal, 'nombre_red': bandeja.NOMBRE_RED[canal], 'icono_red': bandeja.ICONO_RED[canal],
        'cuenta_id': cuenta.pk, 'cuenta': cuenta.nombre or bandeja.NOMBRE_RED[canal], 'tipo': '',
        'nombre_tipo': 'Publicación', 'icono_tipo': 'fa fa-file', 'segmento': '', 'imagen': '', 'video': '',
        'texto': '', 'enlace': '', 'fecha': '', 'fecha_texto': '', 'aviso': '',
    }
    if canal not in REDES_CON_VISTA_PREVIA:
        datos['aviso'] = f'{bandeja.NOMBRE_RED[canal]} todavía no entrega la vista previa de sus publicaciones.'
        return datos
    try:
        resultado = pub.publicaciones_en_vivo([cuenta], plazo=PLAZO_VENTANA).get(cuenta.pk) or {}
    except Exception as ex:
        logger.warning('Vista previa de la publicación de la cuenta %s: %s', cuenta.pk, type(ex).__name__)
        resultado = {'error': pub.error_desconocido(canal)}
    if 'error' in resultado:
        causa = str(resultado['error'])[:300].strip()
        causa = AVISOS_DE_CAUSA.get(causa, causa)
        datos['aviso'] = 'No pudimos traer la vista previa de esta publicación. ' + causa.rstrip('.') + '.'
        return datos
    encontrada = next((p for p in resultado.get('publicaciones') or []
                       if isinstance(p, dict) and _es_la_publicacion(canal, p, media_id)), None)
    if encontrada is None:
        datos['aviso'] = SIN_VISTA_PREVIA
        return datos
    datos.update(_para_ventana(pub.normalizar(canal, cuenta, encontrada, usuario, str(resultado.get('pagina') or ''))))
    return datos


def _numero(valor):
    valor = str(valor or '').strip()
    numero = int(valor) if valor.isascii() and valor.isdigit() and len(valor) <= 10 else 0
    return numero if 0 < numero <= MAXIMO_ID else None


def _cuenta_de(sesiones, valor, canal_fijo):
    """La cuenta pedida si está entre las que el usuario modera y es de una red con comentarios (y de la red de la
    ruta, si la ruta es de una sola). None para todo lo demás."""
    pk = _numero(valor)
    if not pk:
        return None
    proveedores = [PROVEEDOR_POR_CANAL[canal_fijo]] if canal_fijo in PROVEEDOR_POR_CANAL else list(CANAL_DE_PROVEEDOR)
    return sesiones.filter(pk=pk, proveedor__in=proveedores).first()


def _quien_respondio(comentario, usuario):
    if not comentario.respuesta_texto:
        return ''
    if comentario.respondido_por_id and comentario.respondido_por_id == getattr(usuario, 'pk', None):
        return gettext('Tu respuesta')
    if comentario.respondido_por_id:
        persona = comentario.respondido_por
        nombre = (persona.get_full_name() or '').strip() or persona.username
        return gettext('Respuesta de %(nombre)s') % {'nombre': nombre}
    return gettext('Respuesta automática') if comentario.regla_id else gettext('Respuesta')


VIA_EN_PALABRAS = {'palabra': 'por palabra clave', 'ia': 'la IA reconoció la intención',
                   'todos': 'responde a todos los comentarios'}


def atendido_por_privado(comentario):
    """Sin respuesta pública pero con mensaje directo enviado: está atendido, no «Sin responder»."""
    return comentario.estado == 'nuevo' and bool(comentario.dm_enviado)


def estado_visible(comentario):
    """(clave, texto) del estado que se muestra: un comentario atendido solo por privado cuenta como respondido."""
    if atendido_por_privado(comentario):
        return 'respondido', 'Respondido por privado'
    return comentario.estado, ESTADO_EN_LISTA.get(comentario.estado, comentario.get_estado_display())


def automatica(comentario, url_regla=''):
    """Qué hizo la respuesta automática con este comentario: la regla, cómo coincidió, lo que respondió en público y
    lo que le escribió por privado (el texto de la regla con su nombre). None si ninguna regla actuó."""
    regla = comentario.regla if comentario.regla_id else None
    if regla is None:
        return None
    from .funciones_comentarios import personalizar
    nombre = comentario.autor_username
    publica = comentario.respuesta_texto if comentario.respuesta_texto and not comentario.respondido_por_id else ''
    privado, espera = '', ''
    if comentario.dm_enviado:
        if regla.usa_apertura() or regla.exigir_seguir:
            privado = personalizar(regla.mensaje_apertura or regla.mensaje_dm, nombre)
            if not comentario.dm_entregado_en:
                espera = 'El mensaje completo sale cuando toque el botón.'
        else:
            privado = personalizar(regla.mensaje_dm, nombre)
    return {'regla': regla.nombre, 'via': VIA_EN_PALABRAS.get(comentario.via_regla, ''), 'publica': publica,
            'privado': privado, 'espera': espera, 'url_regla': url_regla}


def _mensaje(comentario, usuario, ahora, autores, url_conversaciones, url_regla=''):
    """Un comentario como mensaje del hilo, listo para JSON."""
    url_conversacion = ''
    if comentario.conversacion_id:
        base = url_conversaciones or bandeja.PREFIJO_CONVERSACIONES
        url_conversacion = f"{base}?{urlencode({'conv': encrypt_sesion_id(comentario.conversacion_id)})}"
    return {
        'id': comentario.pk, 'autor': nombre_autor(comentario), 'texto': comentario.texto or '',
        'fecha': comentario.fecha_comentario.isoformat() if comentario.fecha_comentario else '',
        'hace': hace(comentario.fecha_comentario, ahora), 'estado': estado_visible(comentario)[0],
        'estado_texto': estado_visible(comentario)[1] if atendido_por_privado(comentario) else comentario.get_estado_display(),
        'en_hilo': bool(comentario.parent_id), 'responde_a': autores.get(comentario.parent_id, ''),
        'respuesta': comentario.respuesta_texto or '', 'respuesta_de': _quien_respondio(comentario, usuario),
        'respuesta_hace': hace(comentario.respondido_en, ahora) if comentario.respuesta_texto else '',
        'mensaje_directo': bool(comentario.dm_enviado), 'url_conversacion': url_conversacion,
        'automatica': automatica(comentario, url_regla),
    }


def respuesta_hilo(request, sesiones, canal_fijo=None):
    """JSON de la ventana: la publicación y una página de su hilo (ver el docstring del módulo)."""
    cuenta = _cuenta_de(sesiones, request.GET.get('cuenta'), canal_fijo)
    media_id = (request.GET.get('publicacion') or '').strip()
    if cuenta is None or not media_id or len(media_id) > LARGO_ID:
        return JsonResponse({'error': True, 'message': NO_ENCONTRADA}, status=404)
    usuario = request.user
    canal = CANAL_DE_PROVEEDOR[cuenta.proveedor]
    base = ComentarioSocial.objects.filter(filtro_publicacion(canal, media_id), status=True, sesion=cuenta)
    conteo = base.aggregate(total=Count('id'), nuevos=Count('id', filter=Q(estado='nuevo', dm_enviado=False)))
    total = conteo['total'] or 0
    paginas = max(1, -(-total // POR_PAGINA))
    numero = _numero(request.GET.get('page')) or 1
    elegido = _numero(request.GET.get('comentario'))
    if elegido:
        objetivo = base.filter(pk=elegido).values('id', 'fecha_comentario').first()
        if objetivo and objetivo['fecha_comentario']:
            mas_recientes = base.filter(
                Q(fecha_comentario__gt=objetivo['fecha_comentario'])
                | Q(fecha_comentario=objetivo['fecha_comentario'], id__gt=objetivo['id'])).count()
            numero = mas_recientes // POR_PAGINA + 1
        elif not objetivo:
            elegido = None
    numero = min(numero, paginas)
    inicio = (numero - 1) * POR_PAGINA
    comentarios = list(base.select_related('respondido_por', 'regla').order_by('-fecha_comentario', '-id')[inicio:inicio + POR_PAGINA])
    comentarios.reverse()
    ahora = timezone.now()
    autores = {c.comment_id: nombre_autor(c) for c in comentarios}
    rutas = bandeja.rutas_del_usuario(usuario)
    url_conversaciones = bandeja.PREFIJO_CONVERSACIONES if bandeja.abre_conversaciones(rutas) else ''
    url_regla = ''
    if cuenta.usuario_id == usuario.pk and bandeja.puede_abrir(rutas, bandeja.url_reglas_red(canal)):
        from .reglas_publicacion import url_de_publicacion
        url_regla = url_de_publicacion(cuenta.pk, media_id, canal)
    respuesta = {
        'error': False,
        'comentarios': [_mensaje(c, usuario, ahora, autores, url_conversaciones, url_regla) for c in comentarios],
        'pagina': {'numero': numero, 'paginas': paginas, 'total': total, 'nuevos': conteo['nuevos'] or 0,
                   'hay_anteriores': numero < paginas, 'hay_recientes': numero > 1},
        'elegido': elegido, 'acciones': canal in CANALES_CON_ACCIONES,
        'sin_acciones': '' if canal in CANALES_CON_ACCIONES else SIN_ACCIONES,
    }
    if request.GET.get('solo_hilo') != '1':
        respuesta['publicacion'] = publicacion_de(usuario, cuenta, canal, media_id)
    return JsonResponse(respuesta)


def vistas_previas(usuario, comentarios):
    """{(id de cuenta, id de publicación): publicación normalizada} para las filas de una página de la lista.

    Sale de la misma caché que la vista unificada de publicaciones, por cuenta y sin consultas por fila; las
    cuentas que no están en caché se piden a la red en paralelo y la lista espera como mucho `PLAZO_MINIATURAS`
    segundos (lo que llega tarde queda para la próxima carga). Sin miniatura, la fila muestra el icono de la red.
    """
    cuentas = {}
    for comentario in comentarios:
        if comentario.canal in REDES_CON_VISTA_PREVIA and comentario.media_id:
            cuentas.setdefault(comentario.sesion_id, comentario.sesion)
    if not cuentas:
        return {}
    cargadas = dict(list(cuentas.items())[:pub.MAX_CUENTAS])
    try:
        resultados = pub.publicaciones_en_vivo(list(cargadas.values()), plazo=PLAZO_MINIATURAS)
    except Exception as ex:
        logger.warning('Miniaturas de la lista de comentarios: %s', type(ex).__name__)
        return {}
    indice = {}
    for pk, cuenta in cargadas.items():
        resultado = resultados.get(pk) or {}
        canal = CANAL_DE_PROVEEDOR.get(cuenta.proveedor)
        if canal not in REDES_CON_VISTA_PREVIA:
            continue
        pagina = str(resultado.get('pagina') or '')
        for publicacion in resultado.get('publicaciones') or []:
            if isinstance(publicacion, dict) and publicacion.get('id'):
                normal = pub.normalizar(canal, cuenta, publicacion, usuario, pagina)
                indice[(pk, normal['id'])] = normal
                indice.setdefault((pk, normal['id_comentarios']), normal)
    return indice


def _vista_previa(comentario, previas):
    normal = previas.get((comentario.sesion_id, comentario.media_id))
    if normal is None and comentario.canal == 'facebook' and '_' in comentario.media_id:
        normal = previas.get((comentario.sesion_id, comentario.media_id.rsplit('_', 1)[1]))
        if normal is not None and normal['tipo'] not in ('reel', 'video'):
            normal = None
    return normal


ESTADO_EN_LISTA = {'nuevo': 'Sin responder', 'respondido': 'Respondido', 'oculto': 'Oculto'}
PENDIENTES = Q(estado='nuevo', dm_enviado=False) | Q(volvio=True)
RESPONDIDOS = (Q(estado='respondido') | Q(estado='nuevo', dm_enviado=True)) & Q(volvio=False)


def solo_hilos(qs):
    """Una fila por hilo: quita las respuestas dentro de un hilo cuyo comentario raíz está guardado (se ven dentro del
    original, en el último mensaje y el historial). Una respuesta huérfana, sin su raíz guardada, sigue en la lista."""
    raiz = ComentarioSocial.objects.filter(status=True, comment_id=OuterRef('parent_id'), sesion_id=OuterRef('sesion_id'))
    return qs.annotate(tiene_raiz=Exists(raiz)).filter(Q(parent_id='') | Q(tiene_raiz=False))


def con_ultima_actividad(qs):
    """Anota en la consulta `ultima_actividad` (lo más reciente del hilo: el comentario, las respuestas del cliente y
    las de la marca) y `volvio` (respondido, pero el cliente escribió en el hilo después de la última respuesta de la
    marca), para ordenar, filtrar y contar por hilo en la base y que la paginación siga correcta."""
    def de_las_hijas(campo):
        return Subquery(ComentarioSocial.objects.filter(
            status=True, parent_id=OuterRef('comment_id'), sesion_id=OuterRef('sesion_id'),
        ).order_by().values('parent_id').annotate(ultima=Max(campo)).values('ultima')[:1], output_field=DateTimeField())
    base = Coalesce('fecha_comentario', 'fecha_registro')
    qs = qs.annotate(ultima_hija=de_las_hijas('fecha_comentario'), respuesta_hija=de_las_hijas('respondido_en'))
    qs = qs.annotate(ultima_marca=Greatest(Coalesce('respondido_en', base), Coalesce('respuesta_hija', base)))
    return qs.annotate(
        ultima_actividad=Greatest(base, F('ultima_marca'), Coalesce('ultima_hija', base)),
        volvio=Case(When(Q(estado='respondido', ultima_hija__gt=F('ultima_marca')), then=Value(True)),
                    default=Value(False), output_field=BooleanField()),
    )


def orden_por_actividad(qs):
    return qs.order_by(F('ultima_actividad').desc(nulls_last=True), '-id')


def datos_de_pagina(comentarios):
    """Lo que la lista necesita además de cada comentario, en dos consultas para toda la página:
    `respuestas` {comment_id: [respuestas en el hilo, la más reciente primero]} y `publicadas`
    {(id de cuenta, id de publicación): PublicacionImportada} del historial guardado (fecha, texto, miniatura)."""
    from .models import PublicacionImportada
    ids = [c.comment_id for c in comentarios if c.comment_id]
    respuestas = {}
    if ids:
        hijos = ComentarioSocial.objects.filter(
            status=True, parent_id__in=ids, sesion_id__in={c.sesion_id for c in comentarios},
        ).order_by('-fecha_comentario', '-id')
        for hijo in hijos:
            respuestas.setdefault(hijo.parent_id, []).append(hijo)
    medios = {(c.sesion_id, c.media_id) for c in comentarios if c.media_id}
    publicadas = {}
    if medios:
        for importada in PublicacionImportada.objects.filter(
                status=True, sesion_id__in={s for s, _m in medios}, publicacion_id__in={m for _s, m in medios}):
            if (importada.sesion_id, importada.publicacion_id) in medios:
                publicadas[(importada.sesion_id, importada.publicacion_id)] = importada
    return {'respuestas': respuestas, 'publicadas': publicadas}


def _con_fecha(fecha):
    """{'fecha_dia', 'fecha_hora'} con el formato de la lista de Publicaciones («Hoy», «Ayer», «4 dic»; «16:45»)."""
    datos = {'fecha': fecha}
    pub.anotar_fechas([datos])
    return datos


def ultimo_mensaje(comentario, respuestas, usuario, ahora):
    """El mensaje más reciente del hilo de un comentario: el comentario, la respuesta de la marca o una respuesta en
    el hilo. `de` es 'cliente' o 'marca'; `quien` dice quién lo escribió; `es_comentario` si nadie escribió después
    del comentario; `volvio` si el cliente escribió otra vez después de la respuesta de la marca."""
    candidatos = [{'de': 'cliente', 'quien': nombre_autor(comentario), 'texto': comentario.texto or '',
                   'fecha': comentario.fecha_comentario, 'es_comentario': True}]
    if comentario.respuesta_texto:
        quien = _quien_respondio(comentario, usuario)
        candidatos.append({'de': 'marca', 'quien': quien if quien != gettext('Respuesta') else gettext('Tu marca'),
                           'texto': comentario.respuesta_texto, 'es_comentario': False,
                           'fecha': comentario.respondido_en or comentario.fecha_comentario})
    if respuestas:
        hijo = respuestas[0]
        candidatos.append({'de': 'cliente', 'quien': nombre_autor(hijo), 'texto': hijo.texto or '',
                           'fecha': hijo.fecha_comentario, 'es_comentario': False})
    for hijo in respuestas:
        if hijo.respuesta_texto:
            quien = _quien_respondio(hijo, usuario)
            candidatos.append({'de': 'marca', 'quien': quien if quien != gettext('Respuesta') else gettext('Tu marca'),
                               'texto': hijo.respuesta_texto, 'es_comentario': False,
                               'fecha': hijo.respondido_en or hijo.fecha_comentario})
    ultimo = max(candidatos, key=lambda c: (c['fecha'] is not None, c['fecha'] or ahora))
    hubo_respuesta = bool(comentario.respuesta_texto or any(h.respuesta_texto for h in respuestas))
    ultimo['volvio'] = ultimo['de'] == 'cliente' and not ultimo['es_comentario'] and hubo_respuesta
    ultimo['hace'] = hace(ultimo['fecha'], ahora)
    ultimo.update({clave: valor for clave, valor in _con_fecha(ultimo['fecha']).items() if clave != 'fecha'})
    return ultimo


def fila(comentario, previas, ahora, url_conversaciones='', usuario=None, pagina=None):
    """Un comentario como fila de la bandeja: quién, qué, cuándo, su estado, el último mensaje del hilo y la
    publicación (miniatura, texto, enlace y fecha). `pagina` es lo de `datos_de_pagina`."""
    normal = _vista_previa(comentario, previas)
    canal = comentario.canal
    url_conversacion = ''
    if comentario.conversacion_id:
        base = url_conversaciones or bandeja.PREFIJO_CONVERSACIONES
        url_conversacion = f"{base}?{urlencode({'conv': encrypt_sesion_id(comentario.conversacion_id)})}"
    pagina = pagina or {}
    respuestas = (pagina.get('respuestas') or {}).get(comentario.comment_id) or []
    importada = (pagina.get('publicadas') or {}).get((comentario.sesion_id, comentario.media_id))
    fecha_publicacion = (normal or {}).get('fecha') or (importada.publicada_en if importada else None)
    publicada = _con_fecha(fecha_publicacion) if fecha_publicacion else {'fecha_dia': '', 'fecha_hora': ''}
    llegada = _con_fecha(comentario.fecha_comentario) if comentario.fecha_comentario else {'fecha_dia': '', 'fecha_hora': ''}
    ultimo = ultimo_mensaje(comentario, respuestas, usuario, ahora)
    pendiente = (comentario.estado == 'nuevo' and not comentario.dm_enviado) or bool(getattr(comentario, 'volvio', False)) or (
        comentario.estado == 'respondido' and ultimo['volvio'])
    estado, estado_texto = ('nuevo', ESTADO_EN_LISTA['nuevo']) if pendiente else estado_visible(comentario)
    return {
        'fecha_dia': llegada['fecha_dia'], 'fecha_hora': llegada['fecha_hora'],
        'ultimo': ultimo, 'pendiente': pendiente, 'estado_clave': estado,
        'otra_fecha': bool(ultimo['fecha'] and comentario.fecha_comentario and ultimo['fecha'] != comentario.fecha_comentario),
        'respuestas_hilo': len(respuestas),
        'estado_texto': estado_texto, 'auto': automatica(comentario),
        'publicada_dia': publicada['fecha_dia'], 'publicada_hora': publicada['fecha_hora'],
        'publicada_en': fecha_publicacion,
        'enlace_publicacion': (normal or {}).get('enlace') or (importada.enlace if importada else ''),
        'texto_importado': importada.texto if importada else '',
        'miniatura_importada': importada.miniatura if importada and str(importada.miniatura or '').startswith(('http', '/media/')) else '',
        **_fila_base(comentario, normal, canal, ahora, url_conversacion),
    }


def _fila_base(comentario, normal, canal, ahora, url_conversacion):
    return {
        'comentario': comentario, 'autor': nombre_autor(comentario), 'hace': hace(comentario.fecha_comentario, ahora),
        'red': canal, 'nombre_red': bandeja.NOMBRE_RED.get(canal, canal), 'icono_red': bandeja.ICONO_RED.get(canal, 'fa fa-comment'),
        'miniatura': normal['imagen'] if normal else '', 'nombre_tipo': normal['nombre_tipo'] if normal else 'Publicación',
        'icono_tipo': normal['icono_tipo'] if normal else '', 'es_video': bool(normal and normal['tipo'] in ('reel', 'video', 'short')),
        'texto_publicacion': normal['texto'] if normal else '', 'url_conversacion': url_conversacion,
        'url_publicacion': '?' + urlencode({'criterio': comentario.media_id, 'sesion': comentario.sesion_id})
        if comentario.media_id else '',
    }
