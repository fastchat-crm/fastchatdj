"""Datos de los dos inicios del panel: el cliente (su equipo) y el administrativo (la plataforma).

El inicio cliente se limita a las sesiones del equipo del usuario
(`whatsapp.permisos_sesion.sesiones_del_usuario`), también para el superusuario en
perfil cliente: nunca cuenta ni muestra datos de otro equipo. Lo externo (pasarela
Node, Redis, Tika, Weaviate, Meta) se consulta con tiempos de espera cortos, en
paralelo y con caché. Ver .ai/docs/perfiles.md.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.db.models import Count, Q
from django.utils import timezone

logger = logging.getLogger(__name__)

TIMEOUT_RED_SEG = 1.5
TTL_SERVICIO_SEG = 60
TTL_PASARELA_SEG = 30
TTL_RESUMEN_SEG = 60
TTL_PROCESOS_SEG = 300

CANALES = (
    {'clave': 'whatsapp', 'nombre': 'WhatsApp', 'icono': 'fab fa-whatsapp', 'proveedores': ('baileys', 'meta'),
     'sesiones': '/whatsapp/sesiones/', 'bandeja': '/conversaciones/whatsapp/abiertas/',
     'campos_config': ('canal_whatsapp_qr_activo', 'canal_whatsapp_api_activo')},
    {'clave': 'instagram', 'nombre': 'Instagram', 'icono': 'fab fa-instagram', 'proveedores': ('instagram',),
     'sesiones': '/whatsapp/sesiones/instagram/', 'bandeja': '/conversaciones/instagram/abiertas/',
     'campos_config': ('canal_instagram_activo',)},
    {'clave': 'facebook', 'nombre': 'Facebook', 'icono': 'fab fa-facebook-messenger', 'proveedores': ('messenger',),
     'sesiones': '/whatsapp/sesiones/facebook/', 'bandeja': '/conversaciones/facebook/abiertas/',
     'campos_config': ('canal_messenger_activo',)},
    {'clave': 'tiktok', 'nombre': 'TikTok', 'icono': 'fab fa-tiktok', 'proveedores': ('tiktok',),
     'sesiones': '/whatsapp/sesiones/tiktok/', 'bandeja': '/conversaciones/tiktok/abiertas/',
     'campos_config': ('canal_tiktok_activo',)},
)
CANAL_DE_PROVEEDOR = {proveedor: canal for canal in CANALES for proveedor in canal['proveedores']}

ESTADOS_SESION = {
    'conectado': ('Conectado', 'ok', ''),
    'pendiente': ('Sin terminar de conectar', 'aviso', 'Terminar de conectar'),
    'desconectado': ('Desconectado', 'error', 'Reconectar'),
    'error': ('Con error', 'error', 'Reconectar'),
    'pausado': ('Pausado', 'aviso', 'Reactivar'),
}

URLS_ASISTENTE = ('/crm/centro-ia/', '/crm/entrenamiento/wizard/', '/crm/entrenamiento/')

ACCESOS_ADMINISTRATIVO = (
    ('/seguridad/configuracion/', 'Configuración del sitio', 'fa fa-sliders'),
    ('/autenticacion/usuario/', 'Usuarios', 'fa fa-users'),
    ('/seguridad/grupo/', 'Roles de usuario', 'fa fa-user-shield'),
    ('/seguridad/conexiones/', 'Conexiones de la plataforma', 'fa fa-plug'),
    ('/whatsapp/tarifas/', 'Tarifas Meta', 'fa fa-coins'),
    ('/seguridad/auditoria/', 'Auditoría', 'fa fa-list-check'),
    ('/seguridad/databasebackup/', 'Respaldos de la base', 'fa fa-database'),
    ('/seguridad/modulogrupo/', 'Secciones del menú', 'fa fa-bars'),
)

NOMBRES_SERVICIO = {
    'bd': 'Base de datos',
    'redis': 'Redis (caché y tiempo real)',
    'pasarela': 'Pasarela de WhatsApp (Node)',
    'tika': 'Apache Tika (lectura de documentos)',
    'weaviate': 'Weaviate (conocimiento de la IA)',
    'meta': 'API de Meta (Graph)',
}


def urls_permitidas(modulos_id):
    """URLs de los módulos que el menú del usuario ya le muestra (en minúsculas), con las equivalencias de las llaves
    por red (`whatsapp.bandeja.con_equivalentes`)."""
    from seguridad.models import Modulo
    from whatsapp.bandeja import con_equivalentes
    ids = [pk for pk in (modulos_id or []) if pk]
    if not ids:
        return set()
    return set(con_equivalentes(Modulo.objects.filter(id__in=ids, status=True).values_list('url', flat=True)))


def accesos(lista, permitidas):
    return [{'url': url, 'nombre': nombre, 'icono': icono} for url, nombre, icono in lista if url in permitidas]


def sesiones_del_equipo(usuario):
    """Sesiones (canales) del equipo: donde el usuario es dueño o miembro, pausadas incluidas."""
    from whatsapp.models import SesionWhatsApp
    from whatsapp.permisos_sesion import sesiones_del_usuario
    return list(
        SesionWhatsApp.objects.filter(pk__in=sesiones_del_usuario(usuario))
        .select_related('agente_ia', 'config_meta')
        .order_by('nombre', 'id')
    )


def pasarela_whatsapp_viva():
    """Latido reciente del gateway Node (`node_esta_vivo`), en caché 30 s."""
    viva = cache.get('inicio_pasarela_viva')
    if viva is None:
        from whatsapp.heartbeat_view import node_esta_vivo
        viva = bool(node_esta_vivo())
        cache.set('inicio_pasarela_viva', viva, TTL_PASARELA_SEG)
    return viva


def _fila_sesion(sesion, usuario, url_sesiones):
    estado = 'pausado' if not sesion.activo else (sesion.estado if sesion.estado in ESTADOS_SESION else 'pendiente')
    texto, tono, accion = ESTADOS_SESION[estado]
    es_responsable = sesion.usuario_id == usuario.pk
    config_meta = getattr(sesion, 'config_meta', None) if sesion.proveedor == 'meta' else None
    accion_url = ''
    if accion and es_responsable and url_sesiones:
        criterio = sesion.numero or sesion.nombre
        accion_url = url_sesiones
        if criterio and sesion.proveedor in ('baileys', 'meta'):
            accion_url = f'{url_sesiones}?{urlencode({"criterio": criterio})}'
    numero = getattr(config_meta, 'display_phone_number', '') or sesion.numero
    nombre = sesion.nombre or numero or 'Canal sin nombre'
    return {
        'nombre': nombre,
        'detalle': numero if sesion.proveedor in ('baileys', 'meta') and numero and numero != nombre else '',
        'estado': estado,
        'estado_texto': texto,
        'tono': tono,
        'ok': estado == 'conectado',
        'ultima_conexion': sesion.ultima_conexion if estado != 'conectado' else None,
        'calidad_baja': (getattr(config_meta, 'quality_rating', '') or '').upper() in ('RED', 'YELLOW'),
        'accion_url': accion_url,
        'accion_texto': accion if accion_url else '',
        'avisar_responsable': bool(accion) and not es_responsable,
    }


def servicios_del_equipo(usuario, sesiones, permitidas, confi):
    """Estado de los canales del equipo, del asistente de IA y de la conexión por QR."""
    canales = []
    for canal in CANALES:
        propias = [s for s in sesiones if s.proveedor in canal['proveedores']]
        habilitado = any(getattr(confi, campo, False) for campo in canal['campos_config'])
        url_sesiones = canal['sesiones'] if canal['sesiones'] in permitidas else ''
        if not propias and not (habilitado and url_sesiones):
            continue
        filas = [_fila_sesion(s, usuario, url_sesiones) for s in propias]
        canales.append({
            'clave': canal['clave'],
            'nombre': canal['nombre'],
            'icono': canal['icono'],
            'filas': filas,
            'conectadas': sum(1 for f in filas if f['ok']),
            'url_conectar': url_sesiones,
        })
    activas = [s for s in sesiones if s.activo]
    con_ia = [
        s for s in activas
        if s.modo_bot in ('ia', 'hibrido') and s.agente_ia_id and getattr(s.agente_ia, 'status', False)
    ]
    usa_qr = any(s.proveedor == 'baileys' for s in activas)
    puede_conectar_qr = getattr(confi, 'canal_whatsapp_qr_activo', False) and '/whatsapp/sesiones/' in permitidas
    pasarela = {'viva': pasarela_whatsapp_viva(), 'en_uso': usa_qr} if usa_qr or puede_conectar_qr else None
    atencion = sum(1 for canal in canales for fila in canal['filas'] if fila['estado'] in ('desconectado', 'error', 'pendiente'))
    return {
        'canales': canales,
        'atencion': atencion + (1 if pasarela and pasarela['en_uso'] and not pasarela['viva'] else 0),
        'ia': {
            'con_ia': len(con_ia),
            'total': len(activas),
            'url': next((url for url in URLS_ASISTENTE if url in permitidas), ''),
        },
        'pasarela': pasarela,
    }


def pendientes_del_equipo(usuario, sesiones, permitidas):
    """Conversaciones abiertas del equipo por canal, con el mismo alcance por rol que el inbox.

    Dueño o supervisor de la sesión: todas; asesor: las suyas y las sin asignar. Una sola
    consulta agrupada; "por vencer" (ventana de 24 h de Meta) solo recorre las sesiones Meta.
    """
    from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp
    from whatsapp.permisos_sesion import sesiones_del_usuario
    vista_completa = SesionWhatsApp.objects.filter(status=True).filter(
        Q(usuario=usuario)
        | Q(perfilsesionwhatsapp__usuario=usuario, perfilsesionwhatsapp__status=True,
            perfilsesionwhatsapp__rol='supervisor')
    ).values('pk')
    alcance = Q(contacto__sesion__in=vista_completa) | (
        Q(contacto__sesion__in=sesiones_del_usuario(usuario)) & (Q(asignado_a=usuario) | Q(asignado_a__isnull=True))
    )
    filas = (
        ConversacionWhatsApp.objects.sin_expirar
        .filter(alcance, status=True, contacto__status=True, contacto__sesion__activo=True)
        .values('contacto__sesion__proveedor')
        .annotate(
            abiertas=Count('id'),
            sin_asignar=Count('id', filter=Q(asignado_a__isnull=True)),
            tuyas=Count('id', filter=Q(asignado_a=usuario)),
        )
    )
    por_canal = {}
    for fila in filas:
        canal = CANAL_DE_PROVEEDOR.get(fila['contacto__sesion__proveedor'])
        if not canal:
            continue
        item = por_canal.setdefault(canal['clave'], {
            'nombre': canal['nombre'], 'icono': canal['icono'], 'abiertas': 0, 'sin_asignar': 0, 'tuyas': 0,
            'url': canal['bandeja'] if canal['bandeja'] in permitidas else '',
        })
        for campo in ('abiertas', 'sin_asignar', 'tuyas'):
            item[campo] += fila[campo]
    lista = [por_canal[c['clave']] for c in CANALES if c['clave'] in por_canal]
    sesiones_meta = [s for s in sesiones if s.proveedor == 'meta' and s.activo]
    por_vencer = None
    if sesiones_meta:
        from whatsapp.funcionesWhatsappConversacion import conversaciones_por_caducar_por_sesion
        por_vencer = sum(a['total'] for a in conversaciones_por_caducar_por_sesion(usuario, sesiones_meta))
    bandeja = '/conversaciones/whatsapp/abiertas/'
    return {
        'abiertas': sum(c['abiertas'] for c in lista),
        'sin_asignar': sum(c['sin_asignar'] for c in lista),
        'tuyas': sum(c['tuyas'] for c in lista),
        'por_vencer': por_vencer,
        'url_por_vencer': f'{bandeja}?por_caducar=1' if bandeja in permitidas else '',
        'por_canal': lista,
    }


def _en_texto(partes):
    return partes[0] if len(partes) == 1 else f"{', '.join(partes[:-1])} y {partes[-1]}"


def _planificacion(usuario, sesiones, permitidas):
    """Perfil de la marca (el propio, el que abre "Perfil de empresa") y plantillas de Meta del equipo."""
    items, accion = [], None
    if '/crm/perfil_empresa/' in permitidas:
        from crm.models import PerfilNegocioIA
        perfil = (PerfilNegocioIA.objects.filter(usuario=usuario)
                  .only('nombre_empresa', 'descripcion_empresa', 'publico_objetivo').first())
        faltan = [texto for campo, texto in (('nombre_empresa', 'el nombre'), ('descripcion_empresa', 'la descripción'),
                                             ('publico_objetivo', 'el público objetivo'))
                  if not (getattr(perfil, campo, '') or '').strip()]
        if faltan:
            items.append({'etiqueta': 'Perfil de tu marca', 'valor': 'Incompleto', 'tono': 'aviso',
                          'detalle': f'Falta {_en_texto(faltan)}'})
            accion = {'texto': 'Completar el perfil de tu marca', 'url': '/crm/perfil_empresa/'}
        else:
            items.append({'etiqueta': 'Perfil de tu marca', 'valor': 'Completo', 'tono': 'ok', 'detalle': ''})
    sesiones_meta = [s for s in sesiones if s.proveedor == 'meta']
    if sesiones_meta and '/whatsapp/plantillas/' in permitidas:
        from whatsapp.models import PlantillaWhatsApp
        conteo = PlantillaWhatsApp.objects.filter(status=True, config_meta__sesion__in=sesiones_meta).aggregate(
            aprobadas=Count('id', filter=Q(estado_meta='APPROVED')),
            en_revision=Count('id', filter=Q(estado_meta='PENDING')),
            rechazadas=Count('id', filter=Q(estado_meta='REJECTED')),
        )
        if conteo['rechazadas']:
            item = {'valor': f"{conteo['rechazadas']} rechazada{'s' if conteo['rechazadas'] > 1 else ''}", 'tono': 'error'}
            accion = accion or {'texto': 'Revisar plantillas rechazadas', 'url': '/whatsapp/plantillas/'}
        elif conteo['en_revision']:
            item = {'valor': f"{conteo['en_revision']} en revisión", 'tono': 'aviso'}
        elif conteo['aprobadas']:
            item = {'valor': f"{conteo['aprobadas']} aprobada{'s' if conteo['aprobadas'] > 1 else ''}", 'tono': 'ok'}
        else:
            item = {'valor': 'Ninguna todavía', 'tono': 'neutro'}
        detalle = f"{conteo['en_revision']} en revisión" if conteo['rechazadas'] and conteo['en_revision'] else ''
        items.append({'etiqueta': 'Plantillas de Meta', 'detalle': detalle, **item})
    return items, accion


def _publicacion(sesiones, permitidas):
    """Campañas del equipo por estado y la próxima programada."""
    if '/whatsapp/campanas/' not in permitidas or not sesiones:
        return [], None
    from whatsapp.models import Campana
    campanas = Campana.objects.filter(status=True, sesion_id__in=[s.pk for s in sesiones])
    conteo = campanas.aggregate(
        programadas=Count('id', filter=Q(estado='programada')),
        enviando=Count('id', filter=Q(estado='enviando')),
        con_problema=Count('id', filter=Q(estado__in=('pausada', 'error'))),
        borradores=Count('id', filter=Q(estado='borrador')),
    )
    proxima = (campanas.filter(estado='programada', programada_para__gte=timezone.now())
               .order_by('programada_para').values('nombre', 'programada_para').first())
    items = [{
        'etiqueta': 'Campañas programadas', 'valor': str(conteo['programadas']),
        'tono': 'ok' if conteo['programadas'] else 'neutro',
        'detalle': f"Próxima: {proxima['nombre']}, {proxima['programada_para']:%d/%m %H:%M}" if proxima else '',
    }]
    if conteo['enviando']:
        items.append({'etiqueta': 'Enviándose ahora', 'valor': str(conteo['enviando']), 'tono': 'ok', 'detalle': ''})
    if conteo['con_problema']:
        items.append({'etiqueta': 'Pausadas o con errores', 'valor': str(conteo['con_problema']), 'tono': 'error',
                      'detalle': ''})
    if conteo['borradores']:
        items.append({'etiqueta': 'Borradores', 'valor': str(conteo['borradores']), 'tono': 'neutro', 'detalle': ''})
    accion = {'texto': 'Revisar campañas con problemas' if conteo['con_problema'] else 'Crear una campaña',
              'url': '/whatsapp/campanas/'}
    return items, accion


def etapas_del_cliente(usuario, sesiones, permitidas):
    """Planificación, Publicación y Seguimiento para el inicio del cliente.

    Solo aparecen las etapas con al menos una pantalla en el menú del usuario. Cada una trae lo
    pendiente, una acción principal y hasta cuatro enlaces más. Seguimiento usa
    `pendientes_del_equipo` (lo pinta la plantilla).
    """
    from .etapas import ETAPAS_INICIO
    etapas = []
    for clave, nombre, descripcion, enlaces_definidos in ETAPAS_INICIO:
        enlaces = []
        for texto, urls, accion_texto in enlaces_definidos:
            url = next((u for u in urls if u in permitidas), '')
            if url:
                enlaces.append({'texto': texto, 'url': url, 'accion': accion_texto})
        if not enlaces:
            continue
        items, accion = [], None
        if clave == 'planificacion':
            items, accion = _planificacion(usuario, sesiones, permitidas)
        elif clave == 'publicacion':
            items, accion = _publicacion(sesiones, permitidas)
        accion = accion or {'texto': enlaces[0]['accion'], 'url': enlaces[0]['url']}
        etapas.append({
            'clave': clave,
            'nombre': nombre,
            'descripcion': descripcion,
            'items': items,
            'accion': accion,
            'enlaces': [e for e in enlaces if e['url'] != accion['url']][:4],
        })
    return etapas


def resumen_plataforma():
    """Conteos de toda la plataforma para el inicio administrativo (caché 60 s)."""
    datos = cache.get('inicio_resumen_plataforma')
    if datos is not None:
        return datos
    from autenticacion.models import Usuario
    from whatsapp.models import ConversacionWhatsApp, MensajeWhatsApp, SesionWhatsApp
    from .perfiles import GRUPO_ADMINISTRACION
    ahora = timezone.now()
    datos = {
        'usuarios': Usuario.objects.filter(is_active=True).aggregate(
            activos=Count('id', distinct=True),
            administradores=Count('id', filter=Q(is_superuser=True) | Q(groups__name=GRUPO_ADMINISTRACION),
                                  distinct=True),
            nuevos=Count('id', filter=Q(date_joined__gte=ahora - timedelta(days=7)), distinct=True),
        ),
        'canales': SesionWhatsApp.objects.filter(status=True).aggregate(
            total=Count('id'),
            conectados=Count('id', filter=Q(activo=True, estado='conectado')),
            con_problema=Count('id', filter=Q(activo=True, estado__in=('desconectado', 'error'))),
            pendientes=Count('id', filter=Q(activo=True, estado='pendiente')),
            pausados=Count('id', filter=Q(activo=False)),
            equipos=Count('usuario', distinct=True),
        ),
        'conversaciones': ConversacionWhatsApp.objects.sin_expirar.filter(status=True).aggregate(
            abiertas=Count('id'),
            sin_asignar=Count('id', filter=Q(asignado_a__isnull=True)),
        ),
        'mensajes_24h': MensajeWhatsApp.objects.filter(fecha__gte=ahora - timedelta(hours=24)).count(),
        'calculado_en': ahora,
    }
    cache.set('inicio_resumen_plataforma', datos, TTL_RESUMEN_SEG)
    return datos


def procesos_con_fallos():
    """Procesos programados con fallos registrados desde ayer (CronLogEjecucion, caché 5 min)."""
    datos = cache.get('inicio_procesos_fallidos')
    if datos is not None:
        return datos
    from seguridad.models import CronLogEjecucion
    filas = list(
        CronLogEjecucion.objects.filter(conexito=False, fecha__gte=timezone.now().date() - timedelta(days=1))
        .values('proceso').annotate(n=Count('id')).order_by('-n')
    )
    datos = {
        'total': sum(f['n'] for f in filas),
        'principales': [{'proceso': (f['proceso'] or 'Sin nombre')[:80], 'n': f['n']} for f in filas[:3]],
    }
    cache.set('inicio_procesos_fallidos', datos, TTL_PROCESOS_SEG)
    return datos


def _servicio(clave, ok, detalle):
    return {'clave': clave, 'nombre': NOMBRES_SERVICIO[clave], 'ok': ok, 'detalle': detalle}


def _chequear_bd():
    inicio = time.monotonic()
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except Exception as ex:
        return _servicio('bd', False, f'No responde ({type(ex).__name__})')
    milisegundos = (time.monotonic() - inicio) * 1000
    return _servicio('bd', True, 'Responde en menos de 1 ms' if milisegundos < 1 else f'Responde en {milisegundos:.0f} ms')


def _chequear_redis():
    if not getattr(settings, 'CACHES_REDIS', None):
        return _servicio('redis', None, 'No configurado en este servidor')
    import redis
    cliente = redis.Redis(
        host=settings.REDIS_HOST, port=int(settings.REDIS_PORT),
        socket_connect_timeout=TIMEOUT_RED_SEG, socket_timeout=TIMEOUT_RED_SEG,
    )
    try:
        return _servicio('redis', bool(cliente.ping()), 'Responde')
    except Exception as ex:
        return _servicio('redis', False, f'No responde ({type(ex).__name__})')
    finally:
        cliente.close()


def _chequear_pasarela():
    import requests
    from whatsapp.heartbeat_view import node_esta_vivo
    latido = ' · latido reciente' if node_esta_vivo() else ' · sin latido en los últimos 3 min'
    base = (getattr(settings, 'WHATSAPP_API_URL', '') or '').rstrip('/')
    if base.endswith('/api'):
        base = base[:-4]
    if not base:
        return _servicio('pasarela', False, 'Sin URL configurada' + latido)
    try:
        respuesta = requests.get(f'{base}/health', timeout=TIMEOUT_RED_SEG)
    except requests.RequestException as ex:
        return _servicio('pasarela', False, f'No responde ({type(ex).__name__})' + latido)
    if respuesta.status_code != 200:
        return _servicio('pasarela', False, f'Responde con HTTP {respuesta.status_code}' + latido)
    return _servicio('pasarela', True, 'Responde' + latido)


def _chequear_tika(activo, url):
    import requests
    if not activo or not url:
        return _servicio('tika', None, 'Desactivado en la configuración del sitio')
    try:
        respuesta = requests.get(f'{url.rstrip("/")}/version', timeout=TIMEOUT_RED_SEG)
    except requests.RequestException as ex:
        return _servicio('tika', False, f'No responde ({type(ex).__name__})')
    if respuesta.status_code != 200:
        return _servicio('tika', False, f'Responde con HTTP {respuesta.status_code}')
    return _servicio('tika', True, 'Responde')


def _chequear_weaviate():
    import requests
    from agents_ai.rag.weaviate import _cfg
    url = f"http://{_cfg('WEAVIATE_HOST', '127.0.0.1')}:{_cfg('WEAVIATE_HTTP_PORT', '8080')}/v1/.well-known/ready"
    try:
        respuesta = requests.get(url, timeout=TIMEOUT_RED_SEG)
    except requests.RequestException as ex:
        return _servicio('weaviate', False, f'No responde ({type(ex).__name__})')
    if respuesta.status_code != 200:
        return _servicio('weaviate', False, f'Responde con HTTP {respuesta.status_code}')
    return _servicio('weaviate', True, 'Lista para consultas')


def _chequear_meta():
    import requests
    try:
        respuesta = requests.get('https://graph.facebook.com/', timeout=TIMEOUT_RED_SEG)
    except requests.RequestException as ex:
        return _servicio('meta', False, f'Sin conexión desde el servidor ({type(ex).__name__})')
    if respuesta.status_code >= 500:
        return _servicio('meta', False, f'Responde con HTTP {respuesta.status_code}')
    return _servicio('meta', True, 'Alcanzable desde el servidor')


def estado_servicios_sistema(revalidar=False):
    """Estado de los servicios de la plataforma. Cada chequeo de red queda 60 s en caché;
    los que faltan corren en paralelo, así el peor caso es un solo tiempo de espera (1,5 s)."""
    from seguridad.models import Configuracion
    confi = Configuracion.get_instancia()
    chequeos = {
        'redis': _chequear_redis,
        'pasarela': _chequear_pasarela,
        'tika': lambda: _chequear_tika(confi.tika_activo, confi.tika_url),
        'weaviate': _chequear_weaviate,
        'meta': _chequear_meta,
    }
    bd = _chequear_bd()
    bd['validado_en'] = timezone.now()
    resultados = {'bd': bd}
    faltantes = {}
    for clave, chequeo in chequeos.items():
        if revalidar:
            cache.delete(f'inicio_servicio_{clave}')
        guardado = cache.get(f'inicio_servicio_{clave}')
        if guardado is None:
            faltantes[clave] = chequeo
        else:
            resultados[clave] = guardado
    if faltantes:
        with ThreadPoolExecutor(max_workers=len(faltantes)) as grupo:
            futuros = {clave: grupo.submit(chequeo) for clave, chequeo in faltantes.items()}
        for clave, futuro in futuros.items():
            try:
                item = futuro.result()
            except Exception as ex:
                logger.warning('Chequeo de servicio %s falló: %s', clave, ex)
                item = _servicio(clave, False, f'No se pudo comprobar ({type(ex).__name__})')
            item['validado_en'] = timezone.now()
            cache.set(f'inicio_servicio_{clave}', item, TTL_SERVICIO_SEG)
            resultados[clave] = item
    return [resultados[clave] for clave in NOMBRES_SERVICIO if clave in resultados]


TTL_CUENTA_SEG = 120
ROL_DUENO = 'Dueño'
PROXIMAS_DEL_RESUMEN = 5
ATAJOS_CUENTA = (
    ('/autenticacion/usuario/', 'fa fa-user-group'),
    ('/seguridad/grupo/', 'fa fa-user-shield'),
    ('/crm/perfil_empresa/', 'fa fa-palette'),
    ('/crm/centro-ia/uso/', 'fa fa-gauge-high'),
)


def organizacion_y_rol(usuario):
    """(organización, rol) del usuario para su menú de cuenta y el pie del menú lateral, o ('', '') si no tiene.

    La organización es la `Empresa` del dueño de su cuenta (`tema_resolucion.dueno_del_tema`: él mismo si tiene cuentas
    propias o ninguna membresía, si no el dueño de la cuenta donde es miembro) o, si ese dueño todavía no tiene `Empresa`,
    el nombre de su marca (`PerfilNegocioIA.nombre_empresa`). El rol es «Dueño» para el dueño; para un miembro, su rol más
    alto en las cuentas de ese dueño (`PerfilSesionWhatsApp`, con el nombre de `ROLES_SESION`) y, si no tiene ninguno, su
    rol de usuario (el grupo de Seguridad). Dos o tres consultas, en caché TTL_CUENTA_SEG por usuario."""
    clave = f'inicio:cuenta:{usuario.pk}'
    guardado = cache.get(clave)
    if guardado is not None:
        return tuple(guardado)
    from crm.models import PerfilNegocioIA
    from crm.tema_resolucion import dueno_del_tema
    from seguridad.models import Empresa
    from whatsapp.models import ROLES_SESION, PerfilSesionWhatsApp
    dueno_id = dueno_del_tema(usuario)
    nombre = (Empresa.objects.filter(responsables=dueno_id, status=True).order_by('pk').values_list('nombre', flat=True).first()
              or PerfilNegocioIA.objects.filter(usuario_id=dueno_id, status=True).values_list('nombre_empresa', flat=True).first()
              or '').strip()
    rol = ''
    if nombre and dueno_id == usuario.pk:
        rol = ROL_DUENO
    elif nombre:
        roles = set(PerfilSesionWhatsApp.objects.filter(usuario=usuario, status=True, sesion__status=True,
                                                         sesion__usuario_id=dueno_id).values_list('rol', flat=True))
        rol = next((str(texto) for clave_rol, texto in reversed(ROLES_SESION) if clave_rol in roles), '')
        rol = rol or usuario.groups.order_by('name').values_list('name', flat=True).first() or ''
    cache.set(clave, [nombre, rol], TTL_CUENTA_SEG)
    return nombre, rol


def atajos_de_cuenta(modulos, perfil):
    """Enlaces del menú de la cuenta a personas y roles, Mi marca y consumo de IA: solo los que son `Modulo` de los roles
    del usuario (`core.funciones_menu.modulos_del_rol`) en el perfil activo o en ambos, con el nombre guardado en la
    tabla. ATAJOS_CUENTA solo dice el orden y el ícono; quién los ve lo deciden las tablas. Sin consultas."""
    from core.funciones_menu import AMBOS
    por_url = {}
    for modulo in modulos or []:
        if modulo.get('perfil') in (perfil, AMBOS):
            por_url.setdefault((modulo.get('url') or '').strip().lower(), modulo)
    return [{'url': por_url[url]['url'], 'nombre': por_url[url]['nombre'], 'icono': icono}
            for url, icono in ATAJOS_CUENTA if url in por_url]


def cuenta_del_usuario(usuario, modulos, perfil):
    """Lo que pintan la píldora del usuario, su menú y el pie del menú lateral (`templates/base.html`): iniciales,
    organización, rol y atajos. Si la organización no se puede leer, sale sin ella."""
    from seguridad.panel_social import _iniciales
    nombre = f"{usuario.first_name or ''} {usuario.last_name or ''}".strip() or usuario.username
    try:
        organizacion, rol = organizacion_y_rol(usuario)
    except Exception:
        logger.exception('No se pudo leer la organización del usuario %s', usuario.pk)
        organizacion, rol = '', ''
    return {'iniciales': _iniciales(nombre), 'organizacion': organizacion, 'rol': rol,
            'atajos': atajos_de_cuenta(modulos, perfil)}


def _pendiente_de_cuadro(cuadro):
    from seguridad.panel_social import _frase
    sujeto, predicado = _frase([cuadro], [])
    return {'icono': cuadro['icono'], 'red': '', 'texto': f'{sujeto}{predicado}', 'detalle': cuadro.get('nota') or '',
            'tono': 'peligro' if cuadro.get('urgente') else 'normal',
            'boton': {'texto': cuadro['boton'], 'url': cuadro['url']}, 'nota': ''}


def _pendiente_de_aviso(aviso):
    return {'icono': aviso['icono'], 'red': aviso.get('red') or '', 'texto': aviso['texto'],
            'detalle': aviso.get('detalle') or '', 'tono': aviso.get('tono') or 'normal', 'boton': aviso.get('boton'),
            'nota': aviso.get('nota') or ''}


def _proximas_publicaciones(plan):
    salida = []
    for dia in plan['dias']:
        for pieza in dia['piezas']:
            estado = pieza['chip'] or {'texto': 'Programada', 'clase': 'programada'}
            cuando = f"Hoy · {pieza['hora']}" if dia['hoy'] else f"{dia['corto']} {dia['numero']} · {pieza['hora']}"
            salida.append({'titulo': pieza['titulo'], 'iconos': pieza['iconos'], 'cuando': cuando, 'url': pieza['url'],
                           'estado': estado})
            if len(salida) == PROXIMAS_DEL_RESUMEN:
                return salida
    return salida


def resumen_del_inicio(panel):
    """El «Resumen» del perfil cliente armado con lo que ya calculó `seguridad.panel_social.panel`, sin consultas:
    cifras (conversaciones y comentarios sin responder, publicaciones programadas en los próximos 7 días y piezas por
    aprobar; cada una solo si el rol abre su pantalla), pendientes (lo urgente y los avisos de «Ahora en tus redes»,
    cada uno con su enlace) y las próximas publicaciones del Planificador. None con una cuenta nueva o sin panel."""
    if not panel or panel.get('nueva'):
        return None
    conteos = panel.get('conteos') or {}
    plan = panel.get('plan')
    ahora = panel.get('ahora') or {}
    cifras = []
    if conteos.get('url_bandeja'):
        n = conteos['total_mensajes']
        cifras.append({'clave': 'mensajes', 'total': n, 'icono': 'fa fa-comments', 'url': conteos['url_bandeja'],
                       'texto': 'Conversación sin responder' if n == 1 else 'Conversaciones sin responder'})
    if conteos.get('url_comentarios'):
        n = conteos['total_comentarios']
        cifras.append({'clave': 'comentarios', 'total': n, 'icono': 'fa fa-comment-dots', 'url': conteos['url_comentarios'],
                       'texto': 'Comentario sin responder' if n == 1 else 'Comentarios sin responder'})
    if plan:
        n = plan['programadas']
        cifras.append({'clave': 'programadas', 'total': n, 'icono': 'fa fa-calendar-check', 'url': plan['url'],
                       'texto': ('Publicación programada' if n == 1 else 'Publicaciones programadas') + ' en 7 días'})
        n = plan['por_aprobar']
        cifras.append({'clave': 'por_aprobar', 'total': n, 'icono': 'fa fa-circle-check', 'url': plan['url_revisar'],
                       'texto': 'Pieza por aprobar' if n == 1 else 'Piezas por aprobar'})
    pendientes = ([_pendiente_de_cuadro(cuadro) for cuadro in ahora.get('cuadros') or []]
                  + [_pendiente_de_aviso(aviso) for aviso in ahora.get('avisos') or []])
    return {
        'cifras': cifras,
        'pendientes': pendientes,
        'que_hacer': ahora.get('que_hacer'),
        'proximas': _proximas_publicaciones(plan) if plan else [],
        'url_planificador': plan['url'] if plan else '',
        'url_nueva': plan['url_nueva'] if plan else '',
        'con_planificador': bool(plan),
    }
