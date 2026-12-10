"""Pestaña Estado de Meta en Conexiones de la plataforma: «¿Está MensajerIA listo para funcionar con Meta?».

Pedido del dueño (2026-12-02): "quiero cosas que me faciliten, porque hablamos del core del producto donde conecto todo
y valido si estamos disponibles para funcionar". Diseño: /home/fastchat/staging_diseno/propuestas/estado_meta.md.

- `calcular()` es el único lugar donde se decide el veredicto (Sí / Casi / No) y el estado de cada capacidad. Lo usan
  la pestaña (`conexiones._red`), el inicio del administrador (`conexiones.resumen_conexiones`) y la Puesta en marcha
  (`puesta_en_marcha.capacidad_red`). No llama a Meta: lee lo guardado por la última comprobación y lo que ya pasó en la
  plataforma (`evidencia_local`).
- `comprobar_todo()` es lo único que habla con Meta (botón "Comprobar todo ahora"): la prueba de la app y sus webhooks
  (`conexiones.probar_conexion`), el estado de revisión de los permisos de la app leído una sola vez y compartido por
  `permisos_meta.estado_tech_provider` (permisos de WhatsApp y verificación del negocio, la misma función del botón
  "Comprobar con Meta" de Credenciales) y `permisos_meta.probar_permisos` (una cuenta por tipo), y el Config ID de
  WhatsApp. Solo GET, con el tiempo máximo y sin redirecciones de `conexiones._consultar`.
  Nunca guarda un token ni el texto de error de Meta: solo estados de una lista cerrada.
- Lo que Meta no deja leer (la app publicada) se confirma solo con la evidencia de una conexión de un cliente
  (`marcar_conexion`, que llaman las vueltas de OAuth) o con «Comprobar» de los trámites de Meta
  (`comprobar_pasos`, § 10 quindecies): ya no hay casillas para marcar a mano. Una marca guardada antes se muestra
  como «confirmada a mano antes, sin comprobar» solo mientras «Comprobar» no dio ningún resultado, y nunca deja una
  capacidad lista por sí sola.
"""
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

SI, CASI, NO, SIN_DATOS, SIN_CONFIGURAR = 'si', 'casi', 'no', 'sin_comprobar', 'sin_configurar'
LISTO, PENDIENTE, NO_FUNCIONA, SIN_COMPROBAR, ESPERA, OPCIONAL = (
    'listo', 'pendiente', 'no_funciona', 'sin_comprobar', 'espera', 'opcional')
TEXTO_ESTADO = {LISTO: 'Listo', PENDIENTE: 'Pendiente', NO_FUNCIONA: 'No funciona', SIN_COMPROBAR: 'Sin comprobar',
                ESPERA: 'Espera a otro paso', OPCIONAL: 'Opcional'}
ICONO_ESTADO = {LISTO: 'fa-circle-check', PENDIENTE: 'fa-hourglass-half', NO_FUNCIONA: 'fa-circle-xmark',
                SIN_COMPROBAR: 'fa-circle-minus', ESPERA: 'fa-circle-minus', OPCIONAL: 'fa-circle-minus'}
CLASE_ESTADO = {LISTO: 'listo', PENDIENTE: 'pendiente', NO_FUNCIONA: 'no'}
ICONO_VEREDICTO = {SI: 'fa-circle-check', CASI: 'fa-circle-half-stroke', NO: 'fa-circle-xmark',
                   SIN_DATOS: 'fa-circle-minus', SIN_CONFIGURAR: 'fa-circle-xmark'}
CLASE_VEREDICTO = {SI: 'listo', CASI: 'casi', NO: 'no', SIN_DATOS: 'gris', SIN_CONFIGURAR: 'no'}
ORDEN = {NO_FUNCIONA: 0, SIN_COMPROBAR: 1, PENDIENTE: 2, ESPERA: 3, OPCIONAL: 4, LISTO: 5}

LLAVE = 'conexion_meta_comprobacion'
LLAVE_UN_CLIC = 'conexion_meta_ultimo_un_clic'
LLAVE_LOGIN = 'conexion_meta_ultimo_login'
VIGENCIA = timedelta(hours=24)
SIN_AVISOS = timedelta(hours=24)
VENTANA_FIRMA = timedelta(days=7)
VENTANA_AVISOS = timedelta(days=30)
FRENO_SEG = 15
MAXIMO_POR_TIPO = 1
LIMITE_SEG = 14
CACHE_EVIDENCIA = 'estado_meta:evidencia'
CACHE_SEG = 60
CUPO = 'meta_todo'

CAPACIDADES = (
    ('whatsapp', 'WhatsApp API: recibir y enviar', 'fab fa-whatsapp',
     'Los números de WhatsApp Business conectados a la plataforma.', True),
    ('un_clic', 'Conexión de un clic para clientes', 'fa fa-hand-pointer',
     'El cliente conecta su propio número desde una ventana de Meta, sin pedírselo a un administrador.', True),
    ('paginas', 'Páginas y Messenger', 'fab fa-facebook-messenger',
     'Conectar páginas de Facebook y atender sus mensajes y comentarios.', True),
    ('instagram', 'Instagram', 'fab fa-instagram',
     'Conectar cuentas de Instagram y atender mensajes directos y comentarios.', True),
    ('publicar', 'Publicar', 'fa fa-paper-plane',
     'El Planificador publica en páginas y en Instagram: fotos, carruseles, historias y reels.', True),
    ('anuncios', 'Anuncios', 'fa fa-bullhorn', 'Opcional. Saber de qué anuncio llegó cada conversación.', False),
)
PERMISOS = {
    'un_clic': ('whatsapp_business_management', 'whatsapp_business_messaging'),
    'paginas': ('pages_show_list', 'pages_messaging', 'pages_read_engagement', 'pages_read_user_content',
                'pages_manage_engagement', 'pages_manage_metadata'),
    'instagram': ('instagram_basic', 'instagram_manage_messages', 'instagram_manage_comments'),
    'publicar': ('pages_manage_posts', 'instagram_content_publish'),
    'anuncios': ('ads_read',),
}
NOMBRE_PERMISOS = {'un_clic': 'de WhatsApp', 'paginas': 'de páginas', 'instagram': 'de Instagram',
                   'publicar': 'para publicar', 'anuncios': 'de anuncios'}
EN_FRASE = {'un_clic': 'la conexión de un clic', 'paginas': 'Páginas', 'instagram': 'Instagram',
            'publicar': 'Publicar', 'anuncios': 'Anuncios'}
WEBHOOK = {'whatsapp': 'Webhook de WhatsApp', 'paginas': 'Webhook de Messenger', 'instagram': 'Webhook de Instagram'}
AVISO = {'whatsapp': 'whatsapp', 'paginas': 'messenger', 'instagram': 'instagram'}
CUENTAS = {'whatsapp': ('meta', 'número conectado', 'números conectados'),
           'paginas': ('messenger', 'página conectada', 'páginas conectadas'),
           'instagram': ('instagram', 'cuenta conectada', 'cuentas conectadas')}

CAUSA_CREDENCIALES, CAUSA_RECHAZADA, CAUSA_FIRMA, CAUSA_WEBHOOK = 'credenciales', 'rechazada', 'firma', 'webhook'
CAUSAS_DE_LA_APP = (CAUSA_CREDENCIALES, CAUSA_RECHAZADA, CAUSA_FIRMA)
MOTIVO_DE_LA_APP = {CAUSA_CREDENCIALES: 'No se pudo comprobar: faltan las credenciales de la app.',
                    CAUSA_FIRMA: 'No se pudo comprobar: el App Secret guardado no es el de la app.'}
NEGOCIO_DE_VERIFICACION = {'verificado': 'verificado', 'en_revision': 'pendiente', 'sin_verificar': 'no_verificado'}
CONFIG_ENDPOINTS = ('/whatsapp_business_solution_configurations', '/whatsapp_solution_configurations')
APP_RECHAZADA = 'No se pudo comprobar: Meta rechaza la app.'
NOTA_COSTO = 'Solo lee: hasta 13 consultas a Meta, unos segundos. No cambia nada en tu app.'


def _fecha(valor):
    try:
        return datetime.fromisoformat(str(valor)) if valor else None
    except ValueError:
        return None


def _consulta(funcion, vacio):
    """Una lectura de la base dentro de un punto de guardado; si falla, `vacio` y un aviso en el registro."""
    try:
        with transaction.atomic():
            return funcion()
    except Exception as ex:
        logger.warning('estado_meta: no se pudo leer la evidencia (%s)', type(ex).__name__)
        return vacio


def _avisos():
    from django.db.models import Count, Max, Min, Q
    from whatsapp.models import EventoMetaRecibido
    ahora = timezone.now()
    whatsapp = Q(firma_valida=True) & ~Q(tipo_evento__contains=':')
    malos = Q(firma_valida=False, recibido_en__gte=ahora - VENTANA_FIRMA) & ~Q(tipo_evento__startswith='tiktok:')
    datos = EventoMetaRecibido.objects.filter(recibido_en__gte=ahora - VENTANA_AVISOS).aggregate(
        whatsapp=Max('recibido_en', filter=whatsapp),
        messenger=Max('recibido_en', filter=Q(firma_valida=True, tipo_evento__startswith='messenger:')),
        instagram=Max('recibido_en', filter=Q(firma_valida=True, tipo_evento__startswith='instagram:')),
        malos=Count('id', filter=malos), ultimo_malo=Max('recibido_en', filter=malos))
    buenos = [datos[c] for c in ('whatsapp', 'messenger', 'instagram') if datos[c]]
    ultimo_bueno = max(buenos) if buenos else None
    firma = None
    if datos['ultimo_malo'] and (not ultimo_bueno or datos['ultimo_malo'] > ultimo_bueno):
        desde = EventoMetaRecibido.objects.filter(malos)
        if ultimo_bueno:
            desde = desde.filter(recibido_en__gt=ultimo_bueno)
        resumen = desde.aggregate(total=Count('id'), desde=Min('recibido_en'))
        firma = {'total': resumen['total'], 'desde': resumen['desde']}
    return {'whatsapp': datos['whatsapp'], 'messenger': datos['messenger'], 'instagram': datos['instagram'],
            'ultimo_bueno': ultimo_bueno, 'firma_mala': firma}


def _ultima_publicacion():
    from whatsapp.models import DestinoPublicacion
    return (DestinoPublicacion.objects.filter(status=True, estado='publicada', publicada_en__isnull=False)
            .order_by('-publicada_en').values_list('publicada_en', flat=True).first())


def evidencia_local():
    """Lo que ya pasó en la plataforma, sin llamar a Meta: últimos avisos de Meta por canal, avisos con firma
    incorrecta, cuentas conectadas y la última publicación. Pocas consultas acotadas; cada una falla por separado. Como
    también la piden el inicio del administrador y la Puesta en marcha en cada carga, queda en la caché CACHE_SEG
    segundos (`CACHE_EVIDENCIA`); si la caché falla, se calcula igual."""
    from django.core.cache import cache
    try:
        guardada = cache.get(CACHE_EVIDENCIA)
    except Exception:
        guardada = None
    if guardada is not None:
        return guardada
    evidencia = _leer_evidencia()
    try:
        cache.set(CACHE_EVIDENCIA, evidencia, CACHE_SEG)
    except Exception as ex:
        logger.info('estado_meta: no se pudo guardar la evidencia en la caché (%s)', type(ex).__name__)
    return evidencia


def _leer_evidencia():
    from seguridad import conexiones
    avisos = _consulta(_avisos, {})
    return {
        'avisos': {canal: avisos.get(canal) for canal in ('whatsapp', 'messenger', 'instagram')},
        'firma_mala': avisos.get('firma_mala'),
        'leido': bool(avisos),
        'activas': conexiones.cuentas_activas_meta(),
        'publicada': _consulta(_ultima_publicacion, None),
    }


def marcar_conexion(tipo, usuario):
    """Guarda la fecha de una conexión correcta con Meta de alguien que no administra la plataforma: 'un_clic' (Embedded
    Signup) o 'login' (páginas e Instagram). Como Meta en modo Desarrollo solo deja entrar a quien tiene un rol en la app,
    prueba que la app está publicada y que la URL de retorno está registrada. Nunca lanza."""
    from seguridad import conexiones
    from seguridad.perfiles import es_administrador_plataforma
    llave = {'un_clic': LLAVE_UN_CLIC, 'login': LLAVE_LOGIN}.get(tipo)
    if not llave:
        return
    try:
        if not getattr(usuario, 'is_authenticated', False) or es_administrador_plataforma(usuario):
            return
        with transaction.atomic():
            conexiones._guardar_fila(llave, datetime.now().isoformat(timespec='seconds'),
                                     'Conexión Meta: última conexión correcta de un cliente')
    except Exception as ex:
        logger.warning('estado_meta: no se pudo guardar la conexión de %s (%s)', tipo, type(ex).__name__)


def _evidencia(fuente, texto, tono='', momento=None, codigo=''):
    return {'fuente': fuente, 'texto': texto, 'tono': tono, 'momento': momento, 'codigo': codigo}


def _accion(texto, icono, tipo, destino, primaria=True):
    """tipo: 'editar' (campo de Credenciales en modo edición), 'sub' (otra pestaña), 'consola' (página de Meta),
    'url' (otra pantalla de la plataforma)."""
    accion = {'texto': texto, 'icono': icono, 'tipo': tipo, 'destino': destino, 'primaria': primaria}
    if tipo == 'consola':
        accion['consola'] = {'url': destino}
    return accion


def _cap(definicion, estado, motivo, evidencias=(), accion=None, detalle=(), causa=''):
    clave, nombre, icono, ayuda, obligatoria = definicion
    estado = estado if obligatoria or estado != PENDIENTE else OPCIONAL
    return {'clave': clave, 'nombre': nombre, 'icono': icono, 'ayuda': ayuda, 'obligatoria': obligatoria,
            'estado': estado, 'estado_texto': TEXTO_ESTADO[estado], 'estado_icono': ICONO_ESTADO[estado],
            'clase': CLASE_ESTADO.get(estado, 'gris'), 'motivo': motivo, 'evidencias': list(evidencias),
            'accion': accion, 'detalle': list(detalle), 'causa': causa,
            'permisos': list(PERMISOS.get(clave, ()))}


def _plural(n, uno, varios):
    return f'{n} {uno if n == 1 else varios}'


def _permisos(catalogo, clave):
    """(aprobados, sin aprobar, sin comprobar) de los permisos de una capacidad, por nombre."""
    estados = {p['nombre']: p.get('en_app') for p in catalogo}
    nombres = PERMISOS[clave]
    aprobados = [n for n in nombres if estados.get(n) == 'aprobado']
    sin_aprobar = [n for n in nombres if estados.get(n) == 'sin_aprobar']
    return aprobados, sin_aprobar, [n for n in nombres if n not in aprobados and n not in sin_aprobar]


def _evidencias_permisos(clave, aprobados, sin_aprobar):
    if sin_aprobar:
        return [_evidencia('meta', 'sin aprobar', 'mal', codigo=n) for n in sin_aprobar]
    if aprobados:
        total = len(PERMISOS[clave])
        return [_evidencia('meta', f'permisos {NOMBRE_PERMISOS[clave]} aprobados ({len(aprobados)} de {total})',
                           'bien')]
    return []


def _detalle_permisos(aprobados, sin_aprobar, sin_dato):
    filas = [('ok', f'Meta aprobó {n}.') for n in aprobados]
    filas += [('mal', f'Meta dice: {n} sin aprobar.') for n in sin_aprobar]
    filas += [('nada', f'{n}: sin comprobar.') for n in sin_dato]
    return filas


def _paso_webhook(prueba, clave):
    if not prueba or prueba.get('vencida') or not prueba.get('ok'):
        return None
    return next((p for p in prueba.get('pasos') or () if p.get('texto') == WEBHOOK[clave]), None)


def _accion_permisos(consola):
    if not consola:
        return _accion('Ver los permisos', 'fa-key', 'sub', 'permisos')
    return _accion('Pedir la aprobación en Meta', 'fa-arrow-up-right-from-square', 'consola', consola['url'])


def _tramite(filas, clave):
    from seguridad import conexiones
    dato = conexiones._json(filas, conexiones._clave('meta', 'tramite_' + clave))
    if dato.get('estado') == conexiones.APROBADO:
        return {'marcada': True, 'fecha': conexiones._fecha(dato.get('fecha'))}
    return {'marcada': False, 'fecha': None}


def _comprobado(filas, paso):
    """(resultado, fecha) del último «Comprobar» del trámite de Meta (`comprobar_pasos`) si dijo Comprobado o No está
    listo; (None, None) si no hay uno."""
    from seguridad import comprobar_pasos as cp, conexiones
    dato = conexiones._json(filas, cp.llave('meta')).get(paso)
    dato = dato if isinstance(dato, dict) else {}
    fecha = conexiones._momento(dato.get('fecha'))
    if dato.get('resultado') in (cp.COMPROBADO, cp.NO_LISTO) and fecha:
        return dato['resultado'], fecha
    return None, None


def _consultado(filas, paso):
    """True si el trámite de Meta tiene cualquier resultado de «Comprobar» (también «No se pudo comprobar»): con uno,
    una marca a mano de antes ya no se menciona."""
    from seguridad import comprobar_pasos as cp, conexiones
    dato = conexiones._json(filas, cp.llave('meta')).get(paso)
    return isinstance(dato, dict) and dato.get('resultado') in cp.TITULO and bool(conexiones._momento(dato.get('fecha')))


def _whatsapp(credenciales, prueba, local):
    definicion = CAPACIDADES[0]
    aviso = (local.get('avisos') or {}).get('whatsapp')
    activas = (local.get('activas') or {}).get('meta', 0)
    firma = local.get('firma_mala')
    evidencias = []
    if aviso:
        evidencias.append(_evidencia('sistema', 'el último aviso de Meta llegó', 'bien', aviso))
    if not credenciales.get('completas'):
        return _cap(definicion, NO_FUNCIONA, 'Faltan el App ID o el App Secret de la app de Meta.',
                    accion=_accion('Pegar el App ID', 'fa-paste', 'editar', 'app_id'), causa=CAUSA_CREDENCIALES)
    if _app_rechazada(prueba):
        for evidencia in evidencias:
            evidencia['tono'] = 'espera'
        extra = [_evidencia('sistema', _plural(firma['total'], 'aviso con firma incorrecta',
                                               'avisos con firma incorrecta'), 'mal', firma['desde'])] if firma else []
        return _cap(definicion, NO_FUNCIONA, 'Meta rechaza el App ID o el App Secret guardados: los mensajes nuevos no '
                    'se procesan.', [_evidencia('meta', 'App ID o App Secret rechazados', 'mal')] + extra + evidencias,
                    _accion('Pegar el App Secret', 'fa-paste', 'editar', 'app_secret'), causa=CAUSA_RECHAZADA)
    if firma:
        texto = _plural(firma['total'], 'aviso con firma incorrecta', 'avisos con firma incorrecta')
        return _cap(definicion, NO_FUNCIONA, 'Los avisos de Meta llegan con una firma que no coincide: el App Secret '
                    'guardado no es el de la app y los mensajes nuevos no se procesan.',
                    [_evidencia('sistema', texto, 'mal', firma['desde'])] + (
                        [_evidencia('sistema', 'último aviso correcto', 'espera', aviso)] if aviso else []),
                    _accion('Pegar el App Secret', 'fa-paste', 'editar', 'app_secret'), causa=CAUSA_FIRMA)
    if not prueba:
        return _cap(definicion, SIN_COMPROBAR, 'Todavía no se comprobó con Meta. Pulsa «Comprobar todo ahora».',
                    evidencias)
    if prueba.get('vencida'):
        return _cap(definicion, SIN_COMPROBAR, 'Las credenciales cambiaron después de la última comprobación. Pulsa '
                    '«Comprobar todo ahora».', evidencias)
    pasos = prueba.get('pasos') or []
    detalle = [('ok' if p['estado'] == 'ok' else 'mal' if p['estado'] == 'falta' else 'nada',
                f"{p['texto']}: {p['detalle']}" if p.get('detalle') else p['texto']) for p in pasos]
    if prueba.get('resultado') == 'sin_comprobar':
        return _cap(definicion, SIN_COMPROBAR, 'Meta no respondió en la última comprobación. Vuelve a intentarlo en '
                    'unos minutos.', evidencias, detalle=detalle)
    if not prueba.get('ok'):
        return _cap(definicion, NO_FUNCIONA, 'Meta rechaza el App ID o el App Secret guardados.',
                    [_evidencia('meta', 'App ID o App Secret rechazados', 'mal')] + evidencias,
                    _accion('Pegar el App Secret', 'fa-paste', 'editar', 'app_secret'), detalle, causa=CAUSA_RECHAZADA)
    webhook = _paso_webhook(prueba, 'whatsapp')
    if not webhook or webhook.get('estado') != 'ok':
        return _cap(definicion, NO_FUNCIONA, 'El webhook de WhatsApp de la app no apunta a este sitio: los mensajes '
                    'nuevos no llegan.', [_evidencia('meta', 'webhook de WhatsApp sin registrar', 'mal')] + evidencias,
                    _accion('Copiar la URL del webhook', 'fa-copy', 'sub', 'datos'), detalle, causa=CAUSA_WEBHOOK)
    evidencias.append(_evidencia('meta', 'webhook registrado con este sitio', 'bien'))
    if aviso:
        evidencias.append(_evidencia('sistema', 'firma correcta en los últimos 7 días', 'bien'))
    if activas and local.get('leido') and (not aviso or timezone.now() - aviso > SIN_AVISOS):
        evidencias.append(_evidencia('sistema', _sin_avisos(aviso), 'espera'))
    motivo = (f'Recibe y envía. {_plural(activas, "número conectado", "números conectados")}.' if activas else
              'Meta acepta la app y el webhook apunta a este sitio. Todavía no hay números conectados.')
    return _cap(definicion, LISTO, motivo, evidencias, detalle=detalle)


def _sin_avisos(aviso):
    """Texto informativo del silencio de Meta: un fin de semana sin mensajes no es una falla, así que no cambia el
    estado."""
    if not aviso:
        return f'sin avisos de Meta en {VENTANA_AVISOS.days} días'
    horas = int((timezone.now() - aviso).total_seconds() // 3600)
    return f'sin avisos de Meta en {horas} h' if horas < 72 else f'sin avisos de Meta en {horas // 24} días'


def _catalogo_tech_provider(comprobacion, catalogo):
    """Los permisos de WhatsApp como los dejó `estado_tech_provider` en la última comprobación; si no hay, los de la
    pestaña Permisos (salen de la misma consulta a Meta)."""
    permisos = (comprobacion.get('tech_provider') or {}).get('permisos')
    if not isinstance(permisos, dict):
        return catalogo
    return [{'nombre': n, 'en_app': permisos.get(n) if permisos.get(n) in ('aprobado', 'sin_aprobar') else None}
            for n in PERMISOS['un_clic']]


def _falta_para_verificar(credenciales):
    """El dato de Credenciales sin el que no se lee la verificación del negocio: Business Manager ID o System User
    Token. '' si los dos están cargados."""
    guardados = {c['nombre']: c.get('guardado') for g in credenciales.get('grupos') or () for c in g.get('campos') or ()}
    for nombre in ('business_id', 'system_user_token'):
        if not guardados.get(nombre):
            return nombre
    return ''


def _un_clic(credenciales, comprobacion, catalogo, filas, consolas):
    definicion = CAPACIDADES[1]
    aprobados, sin_aprobar, sin_dato = _permisos(_catalogo_tech_provider(comprobacion, catalogo), 'un_clic')
    evidencias = _evidencias_permisos('un_clic', aprobados, sin_aprobar)
    detalle = []
    config = comprobacion.get('config_whatsapp') or ''
    if not credenciales.get('config_id'):
        detalle.append(('mal', 'Falta el Config ID de WhatsApp (Embedded Signup).'))
    elif config == 'reconocido':
        evidencias.append(_evidencia('meta', 'Config ID de WhatsApp reconocido', 'bien'))
        detalle.append(('ok', 'Config ID de WhatsApp cargado y reconocido por Meta.'))
    elif config == 'no_aparece':
        evidencias.append(_evidencia('meta', 'el Config ID de WhatsApp no está en la app', 'mal'))
        detalle.append(('mal', 'Meta dice que el Config ID guardado no es de esta app.'))
    else:
        detalle.append(('nada', 'Config ID de WhatsApp cargado; Meta no dejó confirmarlo.'))
    detalle += _detalle_permisos(aprobados, sin_aprobar, sin_dato)
    from seguridad.comprobar_pasos import COMPROBADO
    negocio = NEGOCIO_DE_VERIFICACION.get((comprobacion.get('tech_provider') or {}).get('verificacion'), '')
    leido, cuando = _comprobado(filas, 'verificacion_negocio')
    leido_todo = _fecha(comprobacion.get('fecha'))
    if leido and (not negocio or not leido_todo or cuando >= leido_todo):
        negocio = 'verificado' if leido == COMPROBADO else 'no_verificado'
    tramite_negocio = _tramite(filas, 'verificacion_negocio')
    if negocio == 'verificado':
        evidencias.append(_evidencia('meta', 'negocio verificado', 'bien'))
        detalle.append(('ok', 'Meta dice que el negocio está verificado.'))
    elif negocio in ('pendiente', 'no_verificado'):
        evidencias.append(_evidencia('meta', 'negocio en verificación' if negocio == 'pendiente'
                                     else 'negocio sin verificar', 'espera' if negocio == 'pendiente' else 'mal'))
        detalle.append(('espera' if negocio == 'pendiente' else 'mal', 'Meta todavía no verificó el negocio.'))
    elif _consultado(filas, 'verificacion_negocio'):
        detalle.append(('nada', 'Verificación del negocio: Meta no la dejó leer en el último «Comprobar». Vuelve a '
                                'pulsarlo en los trámites de Meta.'))
    elif tramite_negocio['marcada']:
        detalle.append(('nada', 'Verificación del negocio: confirmada a mano antes, sin comprobar. Pulsa «Comprobar» en '
                                'los trámites de Meta: no cuenta hasta que Meta la lea.'))
    else:
        detalle.append(('nada', 'Verificación del negocio: sin leer. Pulsa «Comprobar» en los trámites de Meta.'))
    conectado = _fecha(filas.get(LLAVE_UN_CLIC)) or _fecha(filas.get(LLAVE_LOGIN))
    live, cuando_live = _comprobado(filas, 'app_publicada')
    tramite_live = _tramite(filas, 'app_publicada')
    if conectado:
        evidencias.append(_evidencia('sistema', 'un cliente se conectó solo', 'bien', conectado))
        detalle.append(('ok', f'App publicada: se confirmó sola con la conexión de un cliente del '
                              f'{conectado:%d/%m/%Y}.'))
    elif live == COMPROBADO:
        evidencias.append(_evidencia('sistema', 'conectó una cuenta alguien sin rol en la app', 'bien', cuando_live))
        detalle.append(('ok', f'App publicada (modo Live): lo dedujo «Comprobar» el {cuando_live:%d/%m/%Y}.'))
    elif _consultado(filas, 'app_publicada'):
        detalle.append(('nada', 'App publicada: el último «Comprobar» no pudo deducirlo. Se deduce cuando conecte una '
                                'cuenta un cliente sin rol en la app.'))
    elif tramite_live['marcada']:
        detalle.append(('nada', 'App publicada: confirmada a mano antes, sin comprobar. Pulsa «Comprobar» en los '
                                'trámites de Meta: no cuenta hasta que se deduzca.'))
    else:
        detalle.append(('nada', 'App publicada: sin comprobar. Pulsa «Comprobar» en los trámites de Meta.'))
    publicada = bool(conectado or live == COMPROBADO)
    detalle.append(('ok' if credenciales.get('tech_provider') else 'nada',
                    'La conexión de un clic está encendida.' if credenciales.get('tech_provider')
                    else 'La conexión de un clic está apagada.'))
    if not credenciales.get('config_id'):
        return _cap(definicion, PENDIENTE, 'Falta el Config ID de WhatsApp (Embedded Signup): sin él no se abre la '
                    'ventana de Meta para tus clientes.', evidencias,
                    _accion('Pegar el Config ID de WhatsApp', 'fa-paste', 'editar', 'config_id'), detalle)
    if config == 'no_aparece':
        return _cap(definicion, NO_FUNCIONA, 'Meta no reconoce el Config ID de WhatsApp guardado.', evidencias,
                    _accion('Corregir el Config ID', 'fa-pen', 'editar', 'config_id'), detalle)
    if sin_aprobar:
        return _cap(definicion, PENDIENTE, f'Falta que Meta apruebe {_plural(len(sin_aprobar), "permiso", "permisos")} '
                    'para usarlos con números de clientes. Mientras tanto, los números se conectan a mano desde '
                    'Sesiones.', evidencias, _accion_permisos(consolas.get('acceso_avanzado')), detalle)
    if sin_dato:
        return _cap(definicion, SIN_COMPROBAR, 'Todavía no se leyeron los permisos de WhatsApp. Pulsa «Comprobar todo '
                    'ahora».', evidencias, None, detalle)
    if negocio in ('pendiente', 'no_verificado'):
        consola = consolas.get('verificacion_negocio')
        return _cap(definicion, PENDIENTE, 'Meta todavía no verificó el negocio dueño de la app.', evidencias,
                    _accion('Abrir la verificación en Meta', 'fa-arrow-up-right-from-square', 'consola',
                            consola['url']) if consola else None, detalle)
    if negocio != 'verificado':
        falta = _falta_para_verificar(credenciales)
        if falta:
            nombre = 'el Business Manager ID' if falta == 'business_id' else 'el System User Token'
            return _cap(definicion, PENDIENTE, f'No se pudo leer la verificación del negocio: carga {nombre} y '
                        'pulsa «Comprobar» en «Verificación del negocio aprobada», abajo.', evidencias,
                        _accion(f'Pegar {nombre}', 'fa-paste', 'editar', falta), detalle)
        return _cap(definicion, PENDIENTE, 'Meta no devolvió la verificación del negocio: pulsa «Comprobar» en '
                    '«Verificación del negocio aprobada», abajo.', evidencias, None, detalle)
    if not publicada:
        return _cap(definicion, PENDIENTE, 'Falta comprobar que la app está publicada en Meta (modo Live): pulsa '
                    '«Comprobar» en «App en modo Live», abajo.', evidencias, None, detalle)
    if not credenciales.get('tech_provider'):
        return _cap(definicion, PENDIENTE, 'Todo lo que pide Meta está listo: enciende la conexión de un clic.',
                    evidencias, _accion('Encender la conexión de un clic', 'fa-toggle-on', 'editar',
                                        'es_tech_provider'), detalle)
    motivo = 'Activa.' + (f' El último cliente se conectó solo el {conectado:%d/%m/%Y}.' if conectado else '')
    return _cap(definicion, LISTO, motivo, evidencias, None, detalle)


def _red_social(clave, credenciales, prueba, catalogo, local, consolas):
    definicion = next(c for c in CAPACIDADES if c[0] == clave)
    aprobados, sin_aprobar, sin_dato = _permisos(catalogo, clave)
    evidencias = []
    config = bool(credenciales.get('config_paginas'))
    if not config:
        evidencias.append(_evidencia('sistema', 'Config ID de páginas sin cargar', 'mal'))
    evidencias += _evidencias_permisos(clave, aprobados, sin_aprobar)
    webhook = _paso_webhook(prueba, clave)
    if webhook and webhook.get('estado') == 'ok':
        evidencias.append(_evidencia('meta', f'{WEBHOOK[clave][0].lower()}{WEBHOOK[clave][1:]} registrado', 'bien'))
    aviso = (local.get('avisos') or {}).get(AVISO[clave])
    if aviso:
        evidencias.append(_evidencia('sistema', f'último aviso de {"Messenger" if clave == "paginas" else "Instagram"}',
                                     'bien', aviso))
    detalle = [('ok' if config else 'mal', 'Config ID de páginas e Instagram cargado.' if config
                else 'Falta el Config ID de páginas e Instagram.')] + _detalle_permisos(aprobados, sin_aprobar, sin_dato)
    if webhook:
        detalle.append(('ok' if webhook.get('estado') == 'ok' else 'mal',
                        f"{webhook['texto']}: {webhook['detalle']}" if webhook.get('detalle') else webhook['texto']))
    proveedor, uno, varios = CUENTAS[clave]
    activas = (local.get('activas') or {}).get(proveedor, 0)
    if not config:
        mismo = clave == 'instagram'
        motivo = ('Usa el mismo Config ID que Páginas: se resuelve con el mismo dato.' if mismo else
                  'No se pueden conectar páginas: falta el Config ID de páginas e Instagram.')
        if sin_aprobar:
            motivo += f' Después, Meta debe aprobar {_plural(len(sin_aprobar), "permiso", "permisos")}.'
        return _cap(definicion, NO_FUNCIONA, motivo, evidencias,
                    _accion('Pegar el Config ID', 'fa-paste', 'editar', 'config_paginas', primaria=not mismo), detalle)
    if sin_aprobar:
        texto = ('Las cuentas conectadas a mano funcionan; para' if activas else 'Para')
        return _cap(definicion, PENDIENTE, f'{texto} que cualquier cliente se conecte falta que Meta apruebe '
                    f'{_plural(len(sin_aprobar), "permiso", "permisos")}.', evidencias,
                    _accion_permisos(consolas.get('acceso_avanzado')), detalle)
    if sin_dato or not prueba or prueba.get('vencida') or not prueba.get('ok'):
        return _cap(definicion, SIN_COMPROBAR, 'Todavía no se comprobó con Meta. Pulsa «Comprobar todo ahora».',
                    evidencias, None, detalle)
    if not webhook or webhook.get('estado') != 'ok':
        nombre = WEBHOOK[clave][0].lower() + WEBHOOK[clave][1:]
        return _cap(definicion, NO_FUNCIONA, f'El {nombre} no apunta a este sitio: los mensajes nuevos no llegan.',
                    evidencias, _accion('Copiar la URL del webhook', 'fa-copy', 'sub', 'datos'), detalle)
    motivo = f'Funciona. {_plural(activas, uno, varios)}.' if activas else 'Funciona. Todavía no hay cuentas conectadas.'
    return _cap(definicion, LISTO, motivo, evidencias, None, detalle)


def _publicar(credenciales, catalogo, local, paginas, instagram, consolas):
    definicion = CAPACIDADES[4]
    aprobados, sin_aprobar, sin_dato = _permisos(catalogo, 'publicar')
    evidencias = _evidencias_permisos('publicar', aprobados, sin_aprobar)
    for evidencia in evidencias:
        if evidencia['tono'] == 'mal':
            evidencia['tono'] = 'espera'
    publicada = local.get('publicada')
    if publicada:
        evidencias.append(_evidencia('sistema', 'última publicación', 'bien', publicada))
    detalle = _detalle_permisos(aprobados, sin_aprobar, sin_dato)
    if ORDEN[paginas['estado']] < ORDEN[LISTO] and ORDEN[instagram['estado']] < ORDEN[LISTO]:
        if paginas['estado'] == SIN_COMPROBAR and instagram['estado'] == SIN_COMPROBAR:
            return _cap(definicion, SIN_COMPROBAR, paginas['motivo'], evidencias, None, detalle)
        return _cap(definicion, ESPERA, 'Funciona cuando haya páginas o cuentas de Instagram listas.', evidencias,
                    None, detalle)
    if sin_aprobar:
        return _cap(definicion, PENDIENTE, f'Falta que Meta apruebe {_plural(len(sin_aprobar), "permiso", "permisos")} '
                    'para publicar con cuentas de clientes.', evidencias,
                    _accion_permisos(consolas.get('acceso_avanzado')), detalle)
    if sin_dato:
        return _cap(definicion, SIN_COMPROBAR, 'Todavía no se leyeron los permisos para publicar.', evidencias, None,
                    detalle)
    motivo = 'Funciona.' + (f' La última publicación salió el {timezone.localtime(publicada):%d/%m/%Y a las %H:%M}.'
                            if publicada and timezone.is_aware(publicada) else '')
    return _cap(definicion, LISTO, motivo, evidencias, None, detalle)


def _anuncios(credenciales, catalogo, consolas):
    definicion = CAPACIDADES[5]
    aprobados, sin_aprobar, sin_dato = _permisos(catalogo, 'anuncios')
    evidencias = _evidencias_permisos('anuncios', aprobados, sin_aprobar)
    for evidencia in evidencias:
        if evidencia['tono'] == 'mal':
            evidencia['tono'] = 'espera'
    detalle = _detalle_permisos(aprobados, sin_aprobar, sin_dato)
    if not (credenciales.get('config_anuncios') or credenciales.get('config_paginas')):
        return _cap(definicion, OPCIONAL, 'Sin configurar. Usará el Config ID de páginas cuando lo pegues.',
                    evidencias, None, detalle)
    if sin_aprobar or sin_dato:
        return _cap(definicion, OPCIONAL, 'Configurado. Falta que Meta apruebe ads_read para leer los anuncios.'
                    if sin_aprobar else 'Configurado. Todavía no se leyó el permiso ads_read.', evidencias, None,
                    detalle)
    return _cap(definicion, LISTO, 'Funciona. Las conversaciones que llegan de anuncios muestran su campaña.',
                evidencias, None, detalle)


def _app_rechazada(prueba):
    if not prueba or prueba.get('vencida') or prueba.get('ok') or prueba.get('resultado') == 'sin_comprobar':
        return False
    primero = (prueba.get('pasos') or [{}])[0]
    return primero.get('estado') == 'falta'


def _gris(capacidad, motivo):
    definicion = next(c for c in CAPACIDADES if c[0] == capacidad['clave'])
    evidencias = [e for e in capacidad['evidencias'] if e['fuente'] == 'sistema' and e['momento']]
    for evidencia in evidencias:
        evidencia['tono'] = 'espera'
    estado = SIN_COMPROBAR if definicion[4] else OPCIONAL
    return _cap(definicion, estado, motivo, evidencias)


def calcular(filas, credenciales, prueba, permisos, local, consolas=None):
    """El veredicto y las seis capacidades, sin llamar a Meta.

    `filas`: las filas `conexion_*`; `credenciales`: `conexiones._credenciales_meta()` (con `config_paginas` y
    `config_anuncios`); `prueba`: `conexiones._ultima_prueba('meta', ...)`; `permisos`: `permisos_meta.contexto()`;
    `local`: `evidencia_local()`; `consolas`: {paso: enlace_consola('meta', paso, app_id)}.
    """
    consolas = consolas or {}
    catalogo = (permisos or {}).get('catalogo') or []
    comprobacion = _json(filas.get(LLAVE))
    fecha = (prueba or {}).get('fecha')
    if not credenciales.get('alguna'):
        return _veredicto(SIN_CONFIGURAR, [], fecha, 'Meta todavía no está configurada',
                          'Pega el App ID y el App Secret de la app de Meta para empezar.',
                          {'texto': 'pega el App ID y el App Secret de tu app en Meta.',
                           'accion': _accion('Pegar el App ID', 'fa-paste', 'editar', 'app_id')})
    whatsapp = _whatsapp(credenciales, prueba, local)
    un_clic = _un_clic(credenciales, comprobacion, catalogo, filas, consolas)
    paginas = _red_social('paginas', credenciales, prueba, catalogo, local, consolas)
    instagram = _red_social('instagram', credenciales, prueba, catalogo, local, consolas)
    publicar = _publicar(credenciales, catalogo, local, paginas, instagram, consolas)
    anuncios = _anuncios(credenciales, catalogo, consolas)
    capacidades = [whatsapp, un_clic, paginas, instagram, publicar, anuncios]
    if whatsapp['estado'] == NO_FUNCIONA:
        if whatsapp['causa'] in CAUSAS_DE_LA_APP:
            motivo = APP_RECHAZADA if whatsapp['causa'] == CAUSA_RECHAZADA else MOTIVO_DE_LA_APP[whatsapp['causa']]
            capacidades = [whatsapp] + [_gris(c, motivo) for c in capacidades[1:]]
        titulo = ('No: Meta rechaza la app de MensajerIA' if whatsapp['causa'] == CAUSA_RECHAZADA
                  else 'No: MensajerIA no funciona con Meta')
        paso = {'texto': _en_minuscula(whatsapp['accion']['texto']) + '.', 'accion': whatsapp['accion']} \
            if whatsapp['accion'] else None
        return _veredicto(NO, capacidades, fecha, titulo, whatsapp['motivo'], paso)
    if whatsapp['estado'] == SIN_COMPROBAR:
        return _veredicto(SIN_DATOS, capacidades, fecha, 'Sin comprobar con Meta',
                          whatsapp['motivo'], None)
    pendientes = [c for c in capacidades[1:] if c['obligatoria'] and c['estado'] != LISTO]
    if whatsapp['estado'] == LISTO and not pendientes:
        return _veredicto(SI, capacidades, fecha, 'Sí, listo para funcionar con Meta',
                          'WhatsApp, la conexión de un clic, Páginas, Instagram y Publicar funcionan. Tus clientes '
                          'pueden conectar sus cuentas solos.', None)
    nombres = [EN_FRASE[c['clave']] for c in pendientes]
    texto = ('WhatsApp ya recibe y envía mensajes. ' if whatsapp['estado'] == LISTO else whatsapp['motivo'] + ' ')
    if nombres:
        texto += 'Falta terminar ' + _y(nombres) + '.'
    con_accion = [c for c in ([whatsapp] if whatsapp['estado'] != LISTO else []) + pendientes if c['accion']]
    propias = [c for c in con_accion if c['accion']['tipo'] in ('editar', 'sub', 'url')]
    orden = propias + [c for c in con_accion if c not in propias]
    paso = luego = None
    if orden:
        primera = orden[0]
        paso = {'texto': _en_minuscula(primera['accion']['texto']) + f' ({EN_FRASE.get(primera["clave"], "WhatsApp")}).',
                'accion': {**primera['accion'], 'primaria': True}}
        mismo = (primera['accion']['tipo'], primera['accion']['destino'])
        siguiente = next((c for c in orden[1:] if (c['accion']['tipo'], c['accion']['destino']) != mismo), None)
        if siguiente:
            luego = f'Después: {_en_minuscula(siguiente["accion"]["texto"])} ({EN_FRASE[siguiente["clave"]]}).'
            if siguiente['accion']['tipo'] == 'consola':
                luego += ' Lo revisa Meta y suele tardar varios días.'
    return _veredicto(CASI, capacidades, fecha, 'Casi listo para funcionar con Meta', texto, paso, luego)


def _en_minuscula(texto):
    return texto[:1].lower() + texto[1:]


def _y(textos):
    return ', '.join(textos[:-1]) + ' y ' + textos[-1] if len(textos) > 1 else ''.join(textos)


def _json(valor):
    try:
        dato = json.loads(valor) if valor else {}
    except (TypeError, ValueError):
        return {}
    return dato if isinstance(dato, dict) else {}


def _veredicto(veredicto, capacidades, fecha, titulo, texto, paso, luego=None):
    vencida = bool(fecha and datetime.now() - fecha > VIGENCIA)
    return {'veredicto': veredicto, 'clase': CLASE_VEREDICTO[veredicto], 'icono': ICONO_VEREDICTO[veredicto],
            'titulo': titulo, 'texto': texto, 'paso': paso, 'luego': luego, 'fecha': fecha, 'vencida': vencida,
            'capacidades': capacidades, 'nota_costo': NOTA_COSTO}


def consolas_meta(app_id, business_id):
    """{paso: {'url'}} de las páginas de Meta donde se resuelve cada paso: las de `conexiones.enlaces_tech_provider`
    (permisos de la app y verificación del negocio, las mismas de Credenciales) y, si falta un id, `enlace_consola`."""
    from seguridad import conexiones
    from seguridad.conexiones_consola import enlace_consola
    consolas = {paso: enlace_consola('meta', paso, app_id) for paso in ('acceso_avanzado', 'verificacion_negocio')}
    esperadas = {conexiones.URL_PERMISOS_APP.format(app_id=app_id): 'acceso_avanzado',
                 conexiones.URL_VERIFICACION_NEGOCIO.format(business_id=business_id): 'verificacion_negocio'}
    for enlace in conexiones.enlaces_tech_provider(app_id, business_id):
        if enlace['url'] in esperadas:
            consolas[esperadas[enlace['url']]] = {'url': enlace['url']}
    return consolas


def contexto(filas, credenciales, prueba, permisos, app_id='', business_id=''):
    """Lo que pinta la pestaña: lee la evidencia local y llama a `calcular`. Nunca lanza."""
    return calcular(filas, credenciales, prueba, permisos, evidencia_local(), consolas_meta(app_id, business_id))


def freno():
    """True si pasaron FRENO_SEG desde la última comprobación completa (cerrojo propio, `cache.add`)."""
    from django.core.cache import cache
    try:
        return bool(cache.add('estado_meta:freno', 1, FRENO_SEG))
    except Exception:
        return True


def _config_whatsapp(app_id, app_token, config_id):
    """'reconocido', 'no_aparece' o 'sin_comprobar' (Meta no deja listar las configuraciones). 1 o 2 llamadas."""
    from meta.urls import build_graph_url
    from seguridad import conexiones
    if not config_id:
        return ''
    for ruta in CONFIG_ENDPOINTS:
        estado, cuerpo, fallo = conexiones._consultar(build_graph_url(f'/{app_id}{ruta}'),
                                                      {'access_token': app_token, 'fields': 'id'})
        if fallo or estado != 200 or not isinstance(cuerpo, dict) or not isinstance(cuerpo.get('data'), list):
            continue
        ids = {str(item.get('id') or '').strip() for item in cuerpo['data'] if isinstance(item, dict)}
        return 'reconocido' if str(config_id).strip() in ids else 'no_aparece'
    return 'sin_comprobar'


def _valor(futuro, defecto):
    """El resultado de una consulta en paralelo, o `defecto` si no terminó dentro del límite o falló."""
    if not futuro.done() or futuro.cancelled() or futuro.exception() is not None:
        return defecto
    return futuro.result()


def comprobar_todo():
    """Las comprobaciones de solo lectura con Meta. Devuelve {'resultado', 'fecha'}: 'si' si Meta aceptó la app, 'no' si
    la rechazó y 'sin_comprobar' si no respondió.

    Las llamadas a Meta van fuera de cualquier transacción (la vista no la abre para esta acción) y la base solo se toca
    para leer antes y guardar al final, en un `transaction.atomic()` corto. Primero la prueba de la app (si Meta no la
    acepta o no responde, se corta ahí); después, en paralelo y con un límite total de LIMITE_SEG segundos desde el
    inicio, el estado de los permisos de la app, la verificación del negocio, el Config ID de WhatsApp y una cuenta por
    tipo. Lo que no llega a tiempo queda "sin comprobar". Nunca guarda tokens ni textos de Meta.

    Dentro de los hilos solo se hace HTTP (`_permisos_de_la_app`, `_verificacion_del_negocio`, `_config_whatsapp`,
    `_inspeccionar`), nunca acceso a la base: las lecturas (filas, credenciales, cuentas a probar) se hacen antes en el
    hilo de la petición y el guardado, al final. Si Meta no acepta la app o no responde, se guarda la prueba pero no se
    toca `conexion_meta_comprobacion`: se conservan la verificación del negocio, los permisos de WhatsApp y el Config ID
    de la comprobación anterior."""
    from seguridad import conexiones
    from seguridad import permisos_meta
    inicio = time.monotonic()
    filas = conexiones._filas()
    fila, app_id, secreto, _origen = conexiones._meta_actual()
    prueba = conexiones.calcular_prueba('meta', filas)
    resultado = {'fecha': datetime.now().isoformat(timespec='seconds'), 'tech_provider': {}, 'config_whatsapp': ''}
    permisos = None
    if prueba.get('ok'):
        cuentas = permisos_meta.cuentas_a_probar(MAXIMO_POR_TIPO)
        app_token = f'{app_id}|{secreto}'
        business_id = (getattr(fila, 'business_id', '') or '').strip() if fila else ''
        token = (getattr(fila, 'system_user_token', '') or '').strip() if fila else ''
        config_id = str(getattr(fila, 'config_id', '') or '') if fila else ''
        hilos = ThreadPoolExecutor(max_workers=3 + len(cuentas))
        try:
            app = hilos.submit(permisos_meta._permisos_de_la_app, app_id, app_token)
            verificacion = hilos.submit(permisos_meta._verificacion_del_negocio, business_id, token)
            config = hilos.submit(_config_whatsapp, app_id, app_token, config_id)
            inspecciones = [hilos.submit(permisos_meta._inspeccionar, c['token'], app_token) for c in cuentas]
            wait([app, verificacion, config, *inspecciones], timeout=max(0.0, LIMITE_SEG - (time.monotonic() - inicio)))
        finally:
            hilos.shutdown(wait=False, cancel_futures=True)
        app_leida = _valor(app, ({}, permisos_meta.SIN_RESPUESTA))
        tech = permisos_meta.estado_tech_provider(app=app_leida,
                                                  verificacion=_valor(verificacion, permisos_meta.SIN_COMPROBAR))
        resultado['tech_provider'] = {'estado': tech['estado'], 'verificacion': tech['verificacion']['estado'],
                                      'permisos': {p['nombre']: p['estado'] for p in tech['permisos']}}
        resultado['config_whatsapp'] = _valor(config, 'sin_comprobar' if config_id else '')
        permisos = permisos_meta.armar_resultado(
            cuentas, app_id, secreto, app_leida,
            [_valor(f, (None, None, permisos_meta.SIN_RESPUESTA)) for f in inspecciones])
    with transaction.atomic():
        conexiones.guardar_prueba('meta', prueba)
        if permisos is not None:
            permisos_meta.guardar_resultado(permisos)
        if prueba.get('ok'):
            conexiones._guardar_fila(LLAVE, json.dumps(resultado, ensure_ascii=False),
                                     'Conexión Meta: comprobación completa')
    return {'resultado': prueba.get('resultado'), 'fecha': resultado['fecha']}
