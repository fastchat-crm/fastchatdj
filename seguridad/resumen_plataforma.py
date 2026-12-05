"""Resumen de la plataforma para el perfil administrativo: usuarios, cuentas, datos, errores y estados.

Solo cantidades: ninguna consulta trae el texto de un mensaje, de un comentario ni el cuerpo de un aviso
de Meta; los conteos salen de consultas agregadas, sin una consulta por fila. No llama a servicios
externos: el estado de Node se lee del latido guardado en Redis o en la caché.
Documentación: .ai/docs/resumen_plataforma.md.
"""
import logging
from datetime import datetime, timedelta

from django.db.models import Count, Max, Q

from seguridad.etapas import REDES_MENU
from seguridad.perfiles import CLIENTE, ADMINISTRATIVO, GRUPO_ADMINISTRACION, NOMBRES

logger = logging.getLogger(__name__)

URL_PANTALLA = '/seguridad/resumen-plataforma/'
LIMITE_FILAS = 200
DIAS_INGRESO = 7
ESTADOS_CAIDA = ('desconectado', 'error', 'pendiente')
ORDEN_REDES = tuple(clave for clave, *_resto in REDES_MENU)
RED_DE_PROVEEDOR = {proveedor: clave for clave, _n, _i, proveedores, _p in REDES_MENU for proveedor in proveedores}
DATOS_DE_RED = {clave: (nombre, icono) for clave, nombre, icono, _p, _u in REDES_MENU}
ESTADOS_CUENTA = (
    ('conectada', 'Conectada', 'estado-conectado'),
    ('pausada', 'Pausada', 'estado-desconectado'),
    ('caida', 'Caída', 'estado-error'),
)
_ESTADO_TEXTO = {clave: (texto, clase) for clave, texto, clase in ESTADOS_CUENTA}


def estado_de_cuenta(estado, activo):
    """conectada / pausada / caida. Una cuenta pausada nunca cuenta como conectada ni como caída."""
    if not activo:
        return 'pausada'
    return 'conectada' if estado == 'conectado' else 'caida'


def _nombre_usuario(fila):
    completo = f"{fila.get('first_name') or ''} {fila.get('last_name') or ''}".strip()
    return completo or fila.get('username') or ''


def _usuarios(ahora):
    from autenticacion.models import Usuario
    activos = Usuario.objects.filter(status=True, is_active=True)
    reciente = ahora - timedelta(days=DIAS_INGRESO)
    administrativos = Q(is_superuser=True) | Q(groups__name=GRUPO_ADMINISTRACION)
    total = activos.aggregate(n=Count('id'), ingresaron=Count('id', filter=Q(last_login__gte=reciente)))
    admin = activos.filter(administrativos).aggregate(n=Count('id', distinct=True),
                                                      ingresaron=Count('id', filter=Q(last_login__gte=reciente),
                                                                       distinct=True))
    return {
        'clientes': total['n'] - admin['n'], 'administrativos': admin['n'],
        'clientes_7d': total['ingresaron'] - admin['ingresaron'], 'administrativos_7d': admin['ingresaron'],
        'total': total['n'], 'total_7d': total['ingresaron'], 'dias': DIAS_INGRESO,
    }


def _sesiones():
    from whatsapp.models import SesionWhatsApp
    return list(SesionWhatsApp.objects.filter(status=True).values(
        'id', 'nombre', 'numero', 'proveedor', 'estado', 'activo', 'usuario_id'))


def _mensajes_por_sesion(desde):
    from whatsapp.models import MensajeWhatsApp
    filas = (MensajeWhatsApp.objects.filter(status=True, fecha__gte=desde)
             .values('conversacion__contacto__sesion_id').annotate(n=Count('id')))
    return {fila['conversacion__contacto__sesion_id']: fila['n'] for fila in filas}


def _abiertas_por_sesion():
    from whatsapp.models import ConversacionWhatsApp
    filas = (ConversacionWhatsApp.objects.filter(status=True, conversacion_finalizada=False)
             .values('contacto__sesion_id').annotate(n=Count('id')))
    return {fila['contacto__sesion_id']: fila['n'] for fila in filas}


def _contactos_por_sesion():
    from whatsapp.models import Contacto
    filas = (Contacto.objects.filter(status=True).values('sesion_id')
             .annotate(n=Count('id'), ultima=Max('fecha_ultimo_mensaje')))
    return {fila['sesion_id']: (fila['n'], fila['ultima']) for fila in filas}


def _datos(ahora):
    from whatsapp.models import ComentarioSocial, ConversacionWhatsApp, MensajeWhatsApp
    mensajes = MensajeWhatsApp.objects.filter(status=True, fecha__gte=ahora - timedelta(days=30)).aggregate(
        h24=Count('id', filter=Q(fecha__gte=ahora - timedelta(hours=24))),
        d7=Count('id', filter=Q(fecha__gte=ahora - timedelta(days=7))),
        d30=Count('id'),
        fallidos_24h=Count('id', filter=Q(fecha__gte=ahora - timedelta(hours=24), estado_envio='fallido')))
    comentarios = ComentarioSocial.objects.filter(status=True, fecha_comentario__gte=ahora - timedelta(days=30)
                                                  ).aggregate(d7=Count('id', filter=Q(
                                                      fecha_comentario__gte=ahora - timedelta(days=7))),
                                                              d30=Count('id'))
    return {
        'mensajes_24h': mensajes['h24'], 'mensajes_7d': mensajes['d7'], 'mensajes_30d': mensajes['d30'],
        'mensajes_fallidos_24h': mensajes['fallidos_24h'],
        'conversaciones_abiertas': ConversacionWhatsApp.objects.filter(
            status=True, conversacion_finalizada=False).count(),
        'comentarios_7d': comentarios['d7'], 'comentarios_30d': comentarios['d30'],
    }


def _avisos_meta(ahora):
    from whatsapp.models import MetaWebhookHit
    desde = ahora - timedelta(hours=24)
    return MetaWebhookHit.objects.filter(fecha__gte=desde).aggregate(
        avisos=Count('id', filter=Q(direccion='in')), con_error=Count('id', filter=Q(status_code__gte=400)))


def _contactos_total():
    from whatsapp.models import Contacto
    return Contacto.objects.filter(status=True).count()


def estado_servicios(ahora=None):
    """Latido de Node y su host, leídos de lo que ya guardó el receptor. Sin llamar a servicios externos."""
    ahora = ahora or datetime.now()
    estado = {'nodo_vivo': None, 'ultimo_latido': None, 'host': '', 'disponible': False}
    try:
        from whatsapp import estado_compartido
        from whatsapp.heartbeat_view import HEARTBEAT_GLOBAL_KEY, HEARTBEAT_ULTIMO_KEY
        global_ = estado_compartido.get(HEARTBEAT_GLOBAL_KEY)
        ultimo = estado_compartido.get(HEARTBEAT_ULTIMO_KEY)
    except Exception as ex:
        logger.warning('resumen_plataforma: no se pudo leer el latido (%s)', type(ex).__name__)
        return estado
    estado['disponible'] = True
    estado['nodo_vivo'] = bool(global_)
    registro = global_ or ultimo
    if isinstance(registro, dict):
        recibido = registro.get('received_at')
        if isinstance(recibido, (int, float)):
            estado['ultimo_latido'] = datetime.fromtimestamp(recibido)
        estado['host'] = str(registro.get('host') or '')
    return estado


def _usuarios_dueños(ids):
    from autenticacion.models import Usuario
    filas = {fila['id']: fila for fila in Usuario.objects.filter(id__in=ids).values(
        'id', 'username', 'first_name', 'last_name', 'last_login', 'is_superuser')}
    admin_ids = set(Usuario.objects.filter(id__in=ids, groups__name=GRUPO_ADMINISTRACION).values_list('id', flat=True))
    for pk, fila in filas.items():
        fila['administrativo'] = fila['is_superuser'] or pk in admin_ids
    return filas


def _armar_cuentas(sesiones, mensajes, abiertas, contactos, dueños):
    cuentas = []
    for sesion in sesiones:
        red = RED_DE_PROVEEDOR.get(sesion['proveedor'], sesion['proveedor'])
        estado = estado_de_cuenta(sesion['estado'], sesion['activo'])
        texto, clase = _ESTADO_TEXTO[estado]
        n_contactos, ultima = contactos.get(sesion['id'], (0, None))
        dueño = dueños.get(sesion['usuario_id'])
        cuentas.append({
            'id': sesion['id'], 'red': red, 'red_nombre': DATOS_DE_RED.get(red, (red.title(), ''))[0],
            'nombre': sesion['nombre'] or sesion['numero'] or f"Cuenta {sesion['id']}",
            'dueno_id': sesion['usuario_id'], 'dueno': _nombre_usuario(dueño) if dueño else 'Sin dueño',
            'estado': estado, 'estado_texto': texto, 'clase': clase,
            'mensajes_30d': mensajes.get(sesion['id'], 0), 'abiertas': abiertas.get(sesion['id'], 0),
            'contactos': n_contactos, 'ultima_actividad': ultima,
        })
    return cuentas


def _por_red(cuentas):
    filas = {clave: {'clave': clave, 'nombre': DATOS_DE_RED[clave][0], 'icono': DATOS_DE_RED[clave][1],
                     'cuentas': 0, 'conectada': 0, 'pausada': 0, 'caida': 0, 'mensajes_30d': 0, 'abiertas': 0}
             for clave in ORDEN_REDES}
    for cuenta in cuentas:
        fila = filas.get(cuenta['red'])
        if fila is None:
            continue
        fila['cuentas'] += 1
        fila[cuenta['estado']] += 1
        fila['mensajes_30d'] += cuenta['mensajes_30d']
        fila['abiertas'] += cuenta['abiertas']
    return [filas[clave] for clave in ORDEN_REDES]


def _por_usuario(cuentas, dueños):
    filas = {}
    for cuenta in cuentas:
        pk = cuenta['dueno_id']
        if pk is None or pk not in dueños:
            continue
        dueño = dueños[pk]
        fila = filas.setdefault(pk, {
            'id': pk, 'usuario': dueño['username'], 'nombre': _nombre_usuario(dueño),
            'perfil': ADMINISTRATIVO if dueño['administrativo'] else CLIENTE,
            'perfil_texto': NOMBRES[ADMINISTRATIVO if dueño['administrativo'] else CLIENTE],
            'cuentas': 0, 'mensajes_30d': 0, 'abiertas': 0, 'ultimo_ingreso': dueño['last_login']})
        fila['cuentas'] += 1
        fila['mensajes_30d'] += cuenta['mensajes_30d']
        fila['abiertas'] += cuenta['abiertas']
    return list(filas.values())


def _recortar(filas, clave):
    """Las `LIMITE_FILAS` más activas por `clave` y cuántas quedaron fuera."""
    ordenadas = sorted(filas, key=lambda fila: (-fila[clave], -fila.get('abiertas', 0)))
    return ordenadas[:LIMITE_FILAS], max(len(ordenadas) - LIMITE_FILAS, 0)


def resumen(ahora=None):
    """Todo lo que pinta la pantalla. Cada bloque falla por separado: si uno no se puede leer, queda en
    `fallos` y el resto se muestra."""
    ahora = ahora or datetime.now()
    contexto = {'fallos': [], 'limite': LIMITE_FILAS, 'ahora': ahora}

    def leer(nombre, funcion, vacio):
        try:
            return funcion()
        except Exception as ex:
            logger.error('resumen_plataforma: falló %s (%s)', nombre, type(ex).__name__)
            contexto['fallos'].append(nombre)
            return vacio

    contexto['usuarios'] = leer('usuarios', lambda: _usuarios(ahora), {})
    contexto['datos'] = leer('datos', lambda: _datos(ahora), {})
    contexto['contactos'] = leer('contactos', _contactos_total, 0)
    contexto['avisos_meta'] = leer('avisos de Meta', lambda: _avisos_meta(ahora), {'avisos': 0, 'con_error': 0})
    contexto['servicios'] = estado_servicios(ahora)

    def cuentas_y_dueños():
        sesiones = _sesiones()
        dueños = _usuarios_dueños({s['usuario_id'] for s in sesiones if s['usuario_id']})
        return _armar_cuentas(sesiones, _mensajes_por_sesion(ahora - timedelta(days=30)), _abiertas_por_sesion(),
                              _contactos_por_sesion(), dueños), dueños

    cuentas, dueños = leer('cuentas', cuentas_y_dueños, ([], {}))
    contexto['por_red'] = _por_red(cuentas)
    totales = {clave: sum(1 for c in cuentas if c['estado'] == clave) for clave, *_resto in ESTADOS_CUENTA}
    totales['total'] = len(cuentas)
    contexto['cuentas_totales'] = totales
    contexto['cuentas'], contexto['cuentas_mas'] = _recortar(cuentas, 'mensajes_30d')
    contexto['por_usuario'], contexto['usuarios_mas'] = _recortar(_por_usuario(cuentas, dueños), 'mensajes_30d')
    contexto['errores'] = {
        'cuentas_caidas': totales['caida'], 'avisos_meta_24h': contexto['avisos_meta']['avisos'],
        'avisos_meta_con_error_24h': contexto['avisos_meta']['con_error'],
        'mensajes_fallidos_24h': contexto['datos'].get('mensajes_fallidos_24h', 0),
    }
    contexto['cuentas_caidas'] = [c for c in cuentas if c['estado'] == 'caida'][:10]
    return contexto


def ficha_cliente(cliente):
    """Ficha de solo lectura de un cliente para la consola del administrador (propuestas/modelo_perfiles.md): sus
    cuentas por red con su estado y cuántos usuarios de su equipo atiende cada red. Nada de contenido (mensajes,
    publicaciones ni conversaciones): para eso está "Entrar como". Sin tablas nuevas: `SesionWhatsApp` de las que es
    dueño y `PerfilSesionWhatsApp` de esas cuentas, en dos consultas."""
    from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
    cuentas = list(SesionWhatsApp.objects.filter(status=True, usuario=cliente).order_by('nombre', 'id').values(
        'id', 'nombre', 'proveedor', 'estado', 'activo', 'ultima_conexion'))
    asignados = set(PerfilSesionWhatsApp.objects.filter(
        status=True, sesion_id__in=[cuenta['id'] for cuenta in cuentas]).exclude(usuario=cliente).values_list(
        'sesion__proveedor', 'usuario_id'))
    redes = {clave: {'clave': clave, 'nombre': DATOS_DE_RED[clave][0], 'icono': DATOS_DE_RED[clave][1],
                     'cuentas': [], 'conectada': 0, 'pausada': 0, 'caida': 0, 'usuarios': set()}
             for clave in ORDEN_REDES}
    for cuenta in cuentas:
        fila = redes.get(RED_DE_PROVEEDOR.get(cuenta['proveedor']))
        if fila is None:
            continue
        estado = estado_de_cuenta(cuenta['estado'], cuenta['activo'])
        texto, clase = _ESTADO_TEXTO[estado]
        fila[estado] += 1
        fila['cuentas'].append({'nombre': cuenta['nombre'] or f"Cuenta {cuenta['id']}",
                                'estado': estado, 'estado_texto': texto, 'clase': clase,
                                'ultima_conexion': cuenta['ultima_conexion']})
    for proveedor, usuario_id in asignados:
        fila = redes.get(RED_DE_PROVEEDOR.get(proveedor))
        if fila is not None:
            fila['usuarios'].add(usuario_id)
    filas = [{**fila, 'usuarios': len(fila['usuarios'])} for fila in redes.values() if fila['cuentas']]
    totales = {clave: sum(fila[clave] for fila in filas) for clave, *_resto in ESTADOS_CUENTA}
    totales['cuentas'] = sum(len(fila['cuentas']) for fila in filas)
    totales['usuarios'] = len({usuario_id for _proveedor, usuario_id in asignados})
    return {'redes_cliente': filas, 'totales_cliente': totales}

