"""Panel del cliente (`/panel/`, `templates/seguridad/index.html`): «A arriba + mosaico de B» (6-dic-2026).

Pedido del dueño: "el panel feísimo, no lo hiciste llamativo, somos un CRM social de redes". De arriba abajo: la
franja «Ahora en tus redes» (lo urgente con su botón, o «Todo al día» y qué hacer ahora), «La IA te propone» (solo si
hay borradores de la IA por revisar), «Primeros pasos» plegable (con el puntaje dentro), el mosaico «Tus últimas
publicaciones» con «Te escribieron» al lado, la fila «Tus redes» y «Próximos 7 días en el Planificador». Sin redes,
la franja invita a conectar la primera (estado «cuenta nueva»). «Tu marca» (10-dic-2026, "en panel cliente poner la
marca configurada y si no, mensaje grande llamativo"): con la marca completa, una tarjeta compacta tras la franja; si le
falta algo, un aviso grande arriba con lo que falta y «Configurar mi marca». «Generar con IA» es la acción principal del
saludo.

Solo lee lo guardado (nunca llama a las redes): las miniaturas salen de la pieza del Planificador
(`actividad_redes.imagenes_propias`), de la caché de Publicaciones si alguien la cargó hace poco
(`publicaciones_unificadas.publicaciones_en_vivo` deja ahí lo que entregó Graph) o de la foto diaria
(`MetricaPublicacionDia.miniatura`, caduca: `actividad_redes.js` la cambia por el marcador de la red si no carga).

Alcance: las cuentas del equipo (`inicio['sesiones']`, de `sesiones_del_usuario`: dueño o miembro), también para el
superusuario en perfil cliente. Mensajes: las cuentas donde el usuario tiene vista completa (dueño o supervisor) y,
en las demás, las conversaciones asignadas a él (la regla de `bandeja.no_leidas_por_red`). Comentarios y
publicaciones: vista completa. Planificador: `planificador.piezas_visibles`. Cada enlace va a una pantalla unificada
que el rol abre (`bandeja.ruta_permiso_*`, `bandeja.puede_abrir`). Cada grupo de consultas corre en su punto de
guardado: si falla, su bloque no sale y el resto del panel sí.
"""
import logging
from datetime import datetime, time, timedelta
from urllib.parse import urlencode

from django.db import transaction
from django.db.models import Count, Exists, Max, Min, OuterRef, Q, Subquery
from django.utils import timezone

logger = logging.getLogger(__name__)


def _catalogo():
    """Las redes de la plataforma en el orden y con los nombres, íconos y textos de `seguridad/redes.py` (la lista
    única): una entrada por red; WhatsApp junta la API oficial y el QR."""
    from seguridad.redes import REDES as CATALOGO
    redes = {}
    for entrada in CATALOGO:
        red = redes.setdefault(entrada['red'], {
            'clave': entrada['red'], 'nombre': 'WhatsApp' if entrada['red'] == 'whatsapp' else entrada['nombre'],
            'icono': entrada['icono'], 'uso': entrada['resumen'], 'flujo': entrada['flujo'], 'proveedores': ()})
        red['proveedores'] += tuple(entrada['proveedores'])
    return redes


CATALOGO_REDES = _catalogo()
REDES = tuple(CATALOGO_REDES)
NOMBRE_RED = {clave: red['nombre'] for clave, red in CATALOGO_REDES.items()}
ICONO_RED = {clave: red['icono'] for clave, red in CATALOGO_REDES.items()}
USO_RED = {clave: red['uso'] for clave, red in CATALOGO_REDES.items()}
RED_DE_PROVEEDOR = {proveedor: clave for clave, red in CATALOGO_REDES.items() for proveedor in red['proveedores']}
REDES_MENSAJES = tuple(red for red in REDES if red in ('whatsapp', 'instagram', 'facebook', 'tiktok'))
REDES_COMENTARIOS = tuple(red for red in REDES if red in ('instagram', 'facebook', 'tiktok'))
ESTADOS_CAIDOS = ('desconectado', 'error', 'pendiente')
TEXTO_ESTADO = {'conectada': 'Conectada', 'caida': 'Desconectada', 'pendiente': 'Sin terminar',
                'pausada': 'En pausa', 'libre': 'Sin conectar', 'no_disponible': 'No disponible'}
URL_SESIONES = '/whatsapp/sesiones/'
URL_PLANIFICADOR = '/publicaciones/planificador/'
URL_PUBLICACIONES = '/publicaciones/'
URL_AGENDA = '/agenda/citas/?action=calendario'
DIAS_CORTOS = ('Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom')
DIAS_LARGOS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre')
DIAS_MOSAICO = 30
CANDIDATAS_MOSAICO = 24
PIEZAS_CHICAS = 7
DIAS_CALENDARIO = 7
PIEZAS_SEMANA = 40
POR_DIA = 3
MINIATURAS_IA = 3
TE_ESCRIBIERON = 12
PARTES_MARCA = (('logo', 'Logo'), ('colores', 'Colores'), ('nombre', 'Nombre'), ('descripcion', 'A qué se dedica'))
POR_CARRIL = 3
TEXTO_ADJUNTO = {'imagen': 'Envió una imagen', 'audio': 'Envió un audio', 'video': 'Envió un video',
                 'documento': 'Envió un documento', 'ubicacion': 'Envió una ubicación', 'contacto': 'Envió un contacto',
                 'sticker': 'Envió un sticker', 'archivo': 'Envió un archivo'}


def _plural(n, singular, plural):
    return singular if n == 1 else plural


def cifra(valor):
    """1.128, 12,4 mil, 1,2 M: las cifras de las publicaciones como se leen en español."""
    if valor is None:
        return ''
    if valor < 10000:
        return f'{valor:,}'.replace(',', '.')
    if valor < 1000000:
        return f'{valor / 1000:.1f}'.replace('.', ',').replace(',0', '') + ' mil'
    return f'{valor / 1000000:.1f}'.replace('.', ',').replace(',0', '') + ' M'


def _hoy(ahora):
    return datetime.combine(ahora.date(), time.min)


def cuando_corto(momento, ahora):
    """'9:41' hoy, 'Ayer' o '3 dic'."""
    if momento is None:
        return ''
    dias = (ahora.date() - momento.date()).days
    if dias <= 0:
        return f'{momento:%H:%M}'
    if dias == 1:
        return 'Ayer'
    return f'{momento.day} {MESES[momento.month - 1][:3]}'


def cuando_sale(momento, ahora):
    """'hoy a las 17:00', 'mañana a las 10:30' o 'el jueves 10 a las 18:00'."""
    dias = (momento.date() - ahora.date()).days
    if dias == 0:
        dia = 'hoy'
    elif dias == 1:
        dia = 'mañana'
    else:
        dia = f'el {DIAS_LARGOS[momento.weekday()]} {momento.day}'
    return f'{dia} a las {momento:%H:%M}'


def hace(momento, ahora):
    """'hace 3 h', 'hace 2 días' o '' si no se sabe."""
    if momento is None:
        return ''
    minutos = int((ahora - momento).total_seconds() // 60)
    if minutos < 60:
        return f'hace {max(minutos, 1)} min'
    if minutos < 60 * 24:
        return f'hace {minutos // 60} h'
    dias = minutos // (60 * 24)
    return f"hace {dias} {_plural(dias, 'día', 'días')}"


def saludo(usuario, ahora):
    hora = ahora.hour
    inicio = 'Buenos días' if hora < 12 else ('Buenas tardes' if hora < 19 else 'Buenas noches')
    nombre = (getattr(usuario, 'first_name', '') or '').strip() or getattr(usuario, 'username', '')
    fecha = f'{DIAS_LARGOS[ahora.weekday()].capitalize()} {ahora.day} de {MESES[ahora.month - 1]}'
    return {'texto': f'{inicio}, {nombre}', 'fecha': fecha}


def _iniciales(nombre):
    partes = [p for p in (nombre or '').replace('@', ' ').replace('.', ' ').replace('_', ' ').split() if p]
    if not partes:
        return '?'
    if len(partes) == 1:
        return partes[0][:2].upper()
    return (partes[0][0] + partes[1][0]).upper()


def _en_bloque(nombre, funcion, *args):
    """Corre un grupo de consultas en su punto de guardado; si falla, su bloque no sale."""
    try:
        with transaction.atomic():
            return funcion(*args)
    except Exception:
        logger.exception('Panel: no se pudo armar %s', nombre)
        return None


def url_conectar(red):
    """La pantalla única de conexión con el panel de esa red abierto (`?conectar=<flujo>`); las redes por OAuth no
    tienen panel en la ventana y llegan filtradas (`?red=`)."""
    flujo = CATALOGO_REDES[red]['flujo']
    return f"{URL_SESIONES}?{urlencode({'conectar': flujo} if flujo else {'red': red})}"


def _estado_cuenta(sesion):
    if not sesion.activo:
        return 'pausado'
    return sesion.estado if sesion.estado in ('conectado', 'desconectado', 'error', 'pendiente') else 'pendiente'


def _nombre_cuenta(sesion):
    from seguridad.redes_inicio import _detalle
    return (sesion.nombre or '').strip() or _detalle(sesion) or 'Cuenta sin nombre'


def _cuenta_del_aviso(sesion):
    """Nombre de la cuenta caída para el aviso, con su usuario o número si dice algo más: «Marca (@marca.tt)»."""
    from seguridad.redes_inicio import _detalle
    nombre = (sesion.nombre or '').strip()
    detalle = _detalle(sesion)
    if nombre and detalle and detalle.lstrip('@+').lower() != nombre.lstrip('@+').lower():
        return f'{nombre} ({detalle})'
    return nombre or detalle or 'Cuenta sin nombre'


def redes(usuario, sesiones, rutas, confi):
    """Las seis redes con su estado (conectada, desconectada, en pausa, sin conectar) y su botón: «Conectar» abre el
    panel de esa red en la pantalla única de conexión y «Reconectar» lleva a la tarjeta de esa cuenta, solo para su
    responsable. Sin consultas."""
    from whatsapp import bandeja
    from seguridad.redes_inicio import _redes_de_la_plataforma
    puede_conectar = bandeja.puede_abrir(rutas, URL_SESIONES)
    habilitadas = {canal['clave'] for canal in _redes_de_la_plataforma(confi)[0]}
    filas = []
    for red in REDES:
        cuentas = [s for s in sesiones if RED_DE_PROVEEDOR.get(s.proveedor) == red]
        fila = {'clave': red, 'nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red], 'uso': USO_RED[red],
                'detalle': '', 'boton': None, 'nota': '', 'desde': '', 'cuentas': len(cuentas), 'cuenta_caida': '',
                'otras_caidas': 0}
        if not cuentas:
            fila['estado'] = 'libre' if red in habilitadas else 'no_disponible'
            if red in habilitadas and puede_conectar:
                fila['boton'] = {'texto': 'Conectar', 'url': url_conectar(red),
                                 'clase': 'btn-light', 'etiqueta': f'Conectar {NOMBRE_RED[red]}'}
        else:
            estados = [_estado_cuenta(s) for s in cuentas]
            caida = next((s for s, e in zip(cuentas, estados) if e in ESTADOS_CAIDOS), None)
            principal = caida or cuentas[0]
            fila['detalle'] = _nombre_cuenta(principal) + (f' y {len(cuentas) - 1} más' if len(cuentas) > 1 else '')
            if caida is not None:
                fila['estado'] = 'pendiente' if _estado_cuenta(caida) == 'pendiente' else 'caida'
                fila['desde'] = caida.ultima_conexion
                fila['cuenta_caida'] = _cuenta_del_aviso(caida)
                fila['otras_caidas'] = sum(1 for e in estados if e in ESTADOS_CAIDOS) - 1
            elif all(e == 'pausado' for e in estados):
                fila['estado'] = 'pausada'
                principal = cuentas[0]
            else:
                fila['estado'] = 'conectada'
            if fila['estado'] != 'conectada':
                if principal.usuario_id == usuario.pk and puede_conectar:
                    criterio = (principal.numero or principal.nombre or '').strip()
                    texto = {'caida': 'Reconectar', 'pendiente': 'Terminar', 'pausada': 'Reactivar'}[fila['estado']]
                    fila['boton'] = {'texto': texto, 'clase': 'btn-danger' if fila['estado'] == 'caida' else 'btn-light',
                                     'url': f"{URL_SESIONES}?{urlencode({'red': red, **({'criterio': criterio} if criterio else {})})}",
                                     'etiqueta': f"{texto} {NOMBRE_RED[red]}"}
                elif fila['estado'] != 'pausada':
                    fila['nota'] = 'Avisa al responsable'
        fila['estado_texto'] = TEXTO_ESTADO[fila['estado']]
        filas.append(fila)
    return {
        'lista': filas,
        'conectadas': sum(1 for f in filas if f['estado'] == 'conectada'),
        'total': len(filas),
        'url': URL_SESIONES if puede_conectar else '',
    }


def mensajes(usuario, sesiones, rutas, ahora):
    """Mensajes y comentarios sin responder por red, y las últimas conversaciones que esperan respuesta. Cuatro
    consultas: cuentas con vista completa, conteo por red, últimas conversaciones y comentarios nuevos."""
    from core.funciones import encrypt_sesion_id
    from whatsapp import bandeja
    from whatsapp.models import ComentarioSocial, ConversacionWhatsApp, MensajeWhatsApp
    from whatsapp.permisos_sesion import sesiones_vista_completa
    equipo = [s.pk for s in sesiones]
    completa = set(sesiones_vista_completa(usuario).filter(pk__in=equipo).values_list('pk', flat=True)) if equipo else set()
    redes_mensajes = [red for red in REDES_MENSAJES if bandeja.ruta_permiso_conversaciones(rutas, red, 'abiertas')]
    activas = [s.pk for s in sesiones if s.activo and RED_DE_PROVEEDOR.get(s.proveedor) in redes_mensajes]
    por_red, recientes = {}, []
    if activas:
        entrante = MensajeWhatsApp.objects.filter(conversacion=OuterRef('pk'), leido=False,
                                                  remitente=OuterRef('contacto__contacto_numero'))
        base = (ConversacionWhatsApp.objects
                .filter(Q(contacto__sesion_id__in=sorted(completa)) | Q(asignado_a=usuario),
                        contacto__sesion_id__in=activas, contacto__status=True, status=True, estado_conversacion=0)
                .filter(Exists(entrante)))
        for fila in base.values('contacto__sesion__proveedor').annotate(total=Count('id')).order_by():
            red = RED_DE_PROVEEDOR.get(fila['contacto__sesion__proveedor'])
            por_red[red] = por_red.get(red, 0) + fila['total']
        ultimo = entrante.order_by('-fecha', '-id')
        recientes = list(
            base.annotate(ultima=Subquery(ultimo.values('fecha')[:1]), texto=Subquery(ultimo.values('mensaje')[:1]),
                          tipo=Subquery(ultimo.values('tipo')[:1]))
            .order_by('-ultima', '-id')
            .values('id', 'contacto__contacto_nombre', 'contacto__contacto_numero', 'contacto__sesion__proveedor',
                    'ultima', 'texto', 'tipo')[:TE_ESCRIBIERON])
    redes_comentarios = [red for red in REDES_COMENTARIOS if bandeja.ruta_permiso_comentarios(rutas, red, (red,))]
    comentarios = {}
    if completa and redes_comentarios:
        filas = (ComentarioSocial.objects
                 .filter(status=True, estado='nuevo', dm_enviado=False, sesion_id__in=sorted(completa), canal__in=redes_comentarios)
                 .values('canal').annotate(total=Count('id')).order_by())
        comentarios = {fila['canal']: fila['total'] for fila in filas}
    carriles = {}
    for fila in recientes:
        red = RED_DE_PROVEEDOR.get(fila['contacto__sesion__proveedor'])
        carril = carriles.setdefault(red, {'red': red, 'nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red],
                                           'total': por_red.get(red, 0), 'mensajes': []})
        if len(carril['mensajes']) >= POR_CARRIL:
            continue
        nombre = (fila['contacto__contacto_nombre'] or '').strip() or (fila['contacto__contacto_numero'] or 'Contacto')
        texto = (fila['texto'] or '').strip() if fila['tipo'] in ('texto', None, '') else TEXTO_ADJUNTO.get(fila['tipo'], '')
        carril['mensajes'].append({
            'nombre': nombre, 'iniciales': _iniciales(nombre), 'texto': texto or 'Mensaje sin texto',
            'cuando': cuando_corto(fila['ultima'], ahora),
            'url': f"{bandeja.PREFIJO_CONVERSACIONES}?{urlencode({'conv': encrypt_sesion_id(fila['id'])})}",
        })
    url_bandeja = ''
    if redes_mensajes:
        url_bandeja = bandeja.url_conversaciones(bandeja.TODAS if len(redes_mensajes) > 1 else redes_mensajes[0], 'abiertas')
    url_comentarios = ''
    if redes_comentarios:
        con = [red for red in redes_comentarios if comentarios.get(red)] or redes_comentarios
        todas = len(con) > 1 and bandeja.ruta_permiso_comentarios(rutas, bandeja.TODAS, con)
        url_comentarios = f"{bandeja.url_comentarios(bandeja.TODAS if todas else con[0])}?estado=nuevo"
    return {
        'mensajes': [{'red': red, 'icono': ICONO_RED[red], 'nombre': NOMBRE_RED[red], 'total': por_red[red]}
                     for red in REDES_MENSAJES if por_red.get(red)],
        'total_mensajes': sum(por_red.values()),
        'comentarios': [{'red': red, 'icono': ICONO_RED[red], 'nombre': NOMBRE_RED[red], 'total': comentarios[red]}
                        for red in REDES_COMENTARIOS if comentarios.get(red)],
        'total_comentarios': sum(comentarios.values()),
        'carriles': [carriles[red] for red in REDES_MENSAJES if red in carriles],
        'url_bandeja': url_bandeja,
        'url_comentarios': url_comentarios,
        'puede_bandeja': bool(redes_mensajes),
        'completa': completa,
    }


def _chip_pieza(pieza, destinos, ahora):
    caida = next((d for d in destinos if d.sesion and (not d.sesion.activo or d.sesion.estado != 'conectado')), None)
    if pieza.estado == 'error':
        return {'texto': 'Con error', 'clase': 'error'}
    if pieza.estado == 'publicada':
        return {'texto': 'Publicada', 'clase': 'gris'}
    if pieza.estado == 'borrador':
        if pieza.programada_para <= ahora:
            return {'texto': 'Hora vencida', 'clase': 'error'}
        return {'texto': 'Borrador de la IA', 'clase': 'ia'} if pieza.generado_con_ia else {'texto': 'Por aprobar', 'clase': 'aviso'}
    if caida is not None:
        return {'texto': f"{NOMBRE_RED.get(caida.red, caida.red.title())} sin conexión", 'clase': 'error'}
    return None


def planificador(usuario, rutas, ahora):
    """Piezas por aprobar (borradores con la hora por delante, la pestaña «Para revisar» del Planificador), los
    borradores de la IA y la semana. Hasta cuatro consultas: el resumen, las piezas de los próximos 7 días con sus
    destinos y las imágenes de los borradores de la IA."""
    from whatsapp import bandeja
    from whatsapp import planificador as pl
    if not bandeja.puede_abrir(rutas, URL_PLANIFICADOR):
        return None
    visibles = pl.piezas_visibles(usuario)
    revisar = Q(estado='borrador', programada_para__gt=ahora)
    resumen = visibles.order_by().aggregate(
        por_aprobar=Count('id', filter=revisar), ia=Count('id', filter=revisar & Q(generado_con_ia=True)),
        primera=Min('programada_para', filter=revisar))
    hoy = _hoy(ahora)
    piezas = list(pl.con_destinos(visibles.filter(programada_para__gte=hoy, programada_para__lt=hoy + timedelta(days=DIAS_CALENDARIO)))
                  .order_by('programada_para', 'id')[:PIEZAS_SEMANA])
    dias = []
    for n in range(DIAS_CALENDARIO):
        dia = hoy + timedelta(days=n)
        dias.append({'corto': 'Hoy' if n == 0 else DIAS_CORTOS[dia.weekday()], 'numero': dia.day, 'hoy': n == 0,
                     'piezas': [], 'mas': 0})
    programadas = por_aprobar = de_ia = 0
    for pieza in piezas:
        destinos = pl.destinos_de(pieza)
        dia = dias[(pieza.programada_para.date() - hoy.date()).days]
        if pieza.estado in ('programada', 'publicando'):
            programadas += 1
        elif pieza.estado == 'borrador' and pieza.programada_para > ahora:
            por_aprobar += 1
            de_ia += 1 if pieza.generado_con_ia else 0
        if len(dia['piezas']) >= POR_DIA:
            dia['mas'] += 1
            continue
        redes_pieza = sorted({d.red for d in destinos})
        dia['piezas'].append({
            'titulo': pieza.titulo, 'hora': f'{pieza.programada_para:%H:%M}', 'red': redes_pieza[0] if redes_pieza else '',
            'iconos': [ICONO_RED.get(r, 'fa fa-share-nodes') for r in redes_pieza],
            'hecha': pieza.estado == 'publicada', 'chip': _chip_pieza(pieza, destinos, ahora),
            'url': f"{URL_PLANIFICADOR}?{urlencode({'pestana': 'tablero', 'pieza': pieza.pk})}#pl-detalle",
        })
    miniaturas = []
    if resumen['ia']:
        miniaturas = [p.imagen.url for p in visibles.filter(revisar, generado_con_ia=True).exclude(imagen='')
                      .order_by('programada_para', 'id')[:MINIATURAS_IA]]
    url_revisar = f"{URL_PLANIFICADOR}?{urlencode({'pestana': 'tablero', 'estado': 'revisar'})}"
    return {
        'por_aprobar': resumen['por_aprobar'] or 0,
        'primera': cuando_sale(resumen['primera'], ahora) if resumen['primera'] else '',
        'ia': resumen['ia'] or 0, 'miniaturas_ia': miniaturas,
        'dias': dias, 'en_semana': len(piezas), 'programadas': programadas, 'semana_por_aprobar': por_aprobar,
        'semana_ia': de_ia,
        'url': URL_PLANIFICADOR, 'url_revisar': url_revisar, 'url_nueva': f"{URL_PLANIFICADOR}?{urlencode({'nueva': 1})}",
    }


def _imagenes_en_cache(cuentas, usuario):
    """Imagen fresca de cada publicación de Instagram y Facebook que la pantalla Publicaciones dejó en caché hace
    poco (`publicaciones_en_vivo`, `TTL_CACHE`): la de la foto diaria caduca y esta no. Sin llamar a las redes."""
    from whatsapp import estado_compartido
    from whatsapp import publicaciones_unificadas as pub
    imagenes = {}
    for cuenta in cuentas:
        red = pub.RED_DE_PROVEEDOR.get(cuenta.proveedor)
        if red not in ('instagram', 'facebook'):
            continue
        guardado = estado_compartido.get(pub.clave_cache(red, cuenta))
        if not isinstance(guardado, dict):
            continue
        for cruda in guardado.get('publicaciones') or []:
            if isinstance(cruda, dict) and cruda.get('id'):
                imagen = pub.normalizar(red, cuenta, cruda, usuario)['imagen']
                if imagen:
                    imagenes[(cuenta.pk, str(cruda['id']))] = imagen
    return imagenes


def _tipo_pieza(tipo):
    tipo = (tipo or '').upper()
    if 'CAROUSEL' in tipo:
        return 'fa fa-clone'
    if 'VIDEO' in tipo or 'REEL' in tipo:
        return 'fa fa-play'
    return ''


def mosaico(usuario, sesiones, completa, rutas, ahora):
    """Publicaciones de los últimos 30 días con la última foto diaria de sus cifras (`MetricaPublicacionDia`): la de
    más interacciones en grande y las más recientes alrededor. Cuatro consultas como mucho: las publicaciones del mes,
    sus últimas fotos y la imagen propia del Planificador (con sus carruseles). Una quinta suma lo que salió desde el
    Planificador y todavía no tiene foto (la foto diaria se toma de madrugada): va primero, con «Cifras mañana»."""
    from seguridad.actividad_redes import imagenes_propias
    from whatsapp import bandeja
    from whatsapp import publicaciones_unificadas as pub
    from whatsapp.models import MetricaPublicacionDia
    cuentas = [s for s in sesiones if s.pk in completa and RED_DE_PROVEEDOR.get(s.proveedor) in ('instagram', 'facebook', 'tiktok')]
    if not cuentas:
        return None
    base = MetricaPublicacionDia.objects.filter(status=True, sesion_id__in=[c.pk for c in cuentas],
                                                publicada_en__gte=ahora - timedelta(days=DIAS_MOSAICO))
    grupos = sorted(base.values_list('sesion_id', 'publicacion_id').annotate(ultima=Max('fecha'), publicada=Max('publicada_en'))
                    .order_by(), key=lambda g: (g[3], g[1]), reverse=True)
    puede_publicaciones = bandeja.puede_abrir(rutas, URL_PUBLICACIONES)
    nuevas = _sin_foto_todavia(cuentas, {(g[0], g[1]) for g in grupos}, ahora, puede_publicaciones)
    salida = {'piezas': [], 'grande': None, 'mas': 0, 'total': len(grupos) + len(nuevas),
              'url': pub.url_publicaciones(bandeja.TODAS) if puede_publicaciones else ''}
    if not grupos and not nuevas:
        return salida
    filtro = Q()
    for sesion_id, publicacion_id, ultima, _publicada in grupos[:CANDIDATAS_MOSAICO]:
        filtro |= Q(sesion_id=sesion_id, publicacion_id=publicacion_id, fecha=ultima)
    fotos = {}
    for foto in (base.filter(filtro).order_by('-id') if grupos else []):
        fotos.setdefault((foto.sesion_id, foto.publicacion_id), foto)
    propias = imagenes_propias([c.pk for c in cuentas], {clave[1] for clave in fotos})
    en_cache = _imagenes_en_cache(cuentas, usuario)
    piezas = []
    for sesion_id, publicacion_id, _ultima, _publicada in grupos[:CANDIDATAS_MOSAICO]:
        foto = fotos.get((sesion_id, publicacion_id))
        if foto is None:
            continue
        clave = (sesion_id, publicacion_id)
        miniatura = foto.miniatura if (foto.miniatura or '').startswith('https://') else ''
        enlace = foto.enlace if (foto.enlace or '').startswith('https://') else ''
        interacciones = sum(v or 0 for v in (foto.me_gusta, foto.comentarios, foto.compartidos))
        alcance = foto.alcance if foto.alcance is not None else foto.vistas
        url = (pub.url_publicaciones(foto.red, cuenta=sesion_id)
               if puede_publicaciones and foto.red in pub.REDES else '')
        piezas.append({
            'red': foto.red, 'icono': ICONO_RED.get(foto.red, 'fa fa-share-nodes'),
            'nombre_red': NOMBRE_RED.get(foto.red, foto.red.title()), 'texto': (foto.texto_corto or '').strip(),
            'imagen': propias.get(clave) or en_cache.get(clave) or miniatura, 'tipo': _tipo_pieza(foto.tipo),
            'url': url or enlace, 'externo': not url and bool(enlace),
            'me_gusta': cifra(foto.me_gusta), 'comentarios': cifra(foto.comentarios),
            'compartidos': cifra(foto.compartidos), 'alcance': cifra(alcance), 'interacciones': interacciones,
        })
    if not piezas and not nuevas:
        return salida
    if not piezas:
        salida['grande'] = nuevas[0]
        salida['piezas'] = nuevas[1:PIEZAS_CHICAS + 1]
        salida['mas'] = max(len(nuevas) - 1 - len(salida['piezas']), 0)
        return salida
    grande = max(piezas, key=lambda p: p['interacciones'])
    if not grande['interacciones']:
        grande = piezas[0]
    grande['mejor'] = bool(grande['interacciones']) and len(piezas) > 1
    resto = nuevas + [p for p in piezas if p is not grande]
    salida['grande'] = grande
    salida['piezas'] = resto[:PIEZAS_CHICAS]
    salida['mas'] = max(len(grupos) + len(nuevas) - 1 - len(salida['piezas']), 0)
    return salida


def _sin_foto_todavia(cuentas, con_foto, ahora, puede_publicaciones):
    """Lo que salió desde el Planificador en los últimos DIAS_MOSAICO días y todavía no tiene foto diaria, de lo más
    reciente a lo más antiguo, con su imagen propia y sin cifras («Cifras mañana»). Una consulta; nunca llama a las
    redes. Cuando llega la foto, la publicación deja de salir aquí y sale con sus números."""
    from whatsapp import publicaciones_unificadas as pub
    from whatsapp.models import DestinoPublicacion
    destinos = (DestinoPublicacion.objects
                .filter(status=True, estado='publicada', sesion_id__in=[c.pk for c in cuentas],
                        publicada_en__gte=ahora - timedelta(days=DIAS_MOSAICO))
                .exclude(id_externo='').select_related('publicacion').prefetch_related('publicacion__medios')
                .order_by('-publicada_en', '-id')[:CANDIDATAS_MOSAICO])
    piezas = []
    for destino in destinos:
        if (destino.sesion_id, destino.id_externo) in con_foto:
            continue
        pieza = destino.publicacion
        archivo = pieza.imagen if pieza.imagen else next((m.imagen for m in pieza.medios.all() if m.imagen), None)
        enlace = destino.enlace_publicado if (destino.enlace_publicado or '').startswith('https://') else ''
        url = (pub.url_publicaciones(destino.red, cuenta=destino.sesion_id)
               if puede_publicaciones and destino.red in pub.REDES else '')
        piezas.append({
            'red': destino.red, 'icono': ICONO_RED.get(destino.red, 'fa fa-share-nodes'),
            'nombre_red': NOMBRE_RED.get(destino.red, destino.red.title()),
            'texto': (pieza.texto or pieza.titulo or '').strip()[:140], 'imagen': archivo.url if archivo else '',
            'tipo': 'fa fa-play' if pieza.tipo in ('video', 'reel') else ('fa fa-clone' if pieza.tipo == 'carrusel' else ''),
            'url': url or enlace, 'externo': not url and bool(enlace), 'sin_cifras': True,
            'me_gusta': None, 'comentarios': None, 'compartidos': None, 'alcance': None, 'interacciones': 0,
        })
    return piezas


def _cuadro_por_vencer(por_caducar, rutas):
    from whatsapp import bandeja
    total = sum(a['total'] for a in por_caducar or [])
    if not total or not bandeja.ruta_permiso_conversaciones(rutas, 'whatsapp', 'abiertas'):
        return None
    primera = min(por_caducar, key=lambda a: a['vence_en'])
    if total == 1 and primera['conversacion_token']:
        url = f"{bandeja.PREFIJO_CONVERSACIONES}?{urlencode({'conv': primera['conversacion_token']})}"
    else:
        url = f"{bandeja.PREFIJO_CONVERSACIONES}?{urlencode({'sesion': primera['sesion_token'], 'por_caducar': 1})}"
    return {'clave': 'por_vencer', 'titulo': 'Vence la ventana de 24 h', 'icono': 'fa fa-hourglass-half', 'total': total,
            'vence_en': primera['vence_en'], 'boton': 'Responder ahora', 'url': url, 'urgente': True}


def _frase(cuadros, caidas):
    primero = cuadros[0] if cuadros else None
    if primero and primero['clave'] == 'por_vencer':
        n = primero['total']
        return (f"{n} {_plural(n, 'cliente', 'clientes')}", f" {_plural(n, 'está', 'están')} por quedarse sin respuesta")
    if primero and primero['clave'] == 'mensajes':
        n = primero['total']
        return (f"{n} {_plural(n, 'mensaje', 'mensajes')}", f" {_plural(n, 'espera', 'esperan')} tu respuesta")
    if primero and primero['clave'] == 'comentarios':
        n = primero['total']
        return (f"{n} {_plural(n, 'comentario', 'comentarios')}", f" {_plural(n, 'espera', 'esperan')} respuesta")
    if primero and primero['clave'] == 'por_aprobar':
        n = primero['total']
        return (f"{n} {_plural(n, 'publicación', 'publicaciones')}", f" {_plural(n, 'espera', 'esperan')} tu aprobación")
    if caidas:
        nombres = [c['nombre'] for c in caidas]
        if len(nombres) == 1:
            return nombres[0], ' necesita que la reconectes'
        return f"{', '.join(nombres[:-1])} y {nombres[-1]}", ' necesitan que las reconectes'
    return None


def _que_hacer(guia, plan, conteos):
    """Lo que conviene hacer cuando nada urge."""
    if plan is not None and not plan['en_semana']:
        return {'texto': 'No tienes nada programado para los próximos 7 días: es buen momento para preparar tu próxima '
                         'publicación.', 'boton': 'Crear publicación', 'url': plan['url_nueva']}
    if guia and guia.get('siguiente'):
        paso = guia['siguiente']
        return {'texto': f"Siguiente paso: {paso['titulo']}.", 'boton': paso['accion']['texto'], 'url': paso['accion']['url']}
    if plan is not None:
        n = plan['en_semana']
        return {'texto': f"Tu semana ya tiene {n} {_plural(n, 'publicación', 'publicaciones')} en el Planificador.",
                'boton': 'Ver el Planificador', 'url': plan['url']}
    if conteos and conteos['url_bandeja']:
        return {'texto': 'Nadie espera respuesta en tus redes.', 'boton': 'Abrir la bandeja', 'url': conteos['url_bandeja']}
    return None


def ahora_en_redes(conteos, plan, lista_redes, por_caducar, atender, citas, calidad, rutas, guia, ahora):
    """La franja de arriba: cuadros con algo que hacer (nunca en cero), la frase de lo más urgente y los avisos."""
    cuadros = []
    por_vencer = _cuadro_por_vencer(por_caducar, rutas)
    if por_vencer:
        n_vence = por_vencer['vence_en'] - ahora
        minutos = max(int(n_vence.total_seconds() // 60), 0)
        por_vencer['nota'] = f"La primera vence en {minutos // 60} h {minutos % 60} min" if minutos >= 60 else f"La primera vence en {minutos} min"
        cuadros.append(por_vencer)
    if conteos and conteos['total_mensajes'] and conteos['url_bandeja']:
        cuadros.append({'clave': 'mensajes', 'titulo': 'Mensajes sin responder', 'icono': 'fa fa-comments',
                        'total': conteos['total_mensajes'], 'desglose': conteos['mensajes'], 'boton': 'Abrir la bandeja',
                        'url': conteos['url_bandeja']})
    if conteos and conteos['total_comentarios'] and conteos['url_comentarios']:
        cuadros.append({'clave': 'comentarios', 'titulo': 'Comentarios sin responder', 'icono': 'fa fa-comment-dots',
                        'total': conteos['total_comentarios'], 'desglose': conteos['comentarios'],
                        'boton': 'Ver comentarios', 'url': conteos['url_comentarios']})
    if plan and plan['por_aprobar']:
        cuadros.append({'clave': 'por_aprobar', 'titulo': 'Publicaciones por aprobar', 'icono': 'fa fa-circle-check',
                        'total': plan['por_aprobar'], 'nota': f"La primera sale {plan['primera']}", 'boton': 'Revisar',
                        'url': plan['url_revisar']})
    avisos = []
    caidas = [r for r in (lista_redes or {}).get('lista', []) if r['estado'] in ('caida', 'pendiente')]
    for red in caidas:
        quien = f"{red['nombre']} · {red['cuenta_caida']}" if red.get('cuenta_caida') else red['nombre']
        if red['estado'] == 'pendiente':
            texto = f"{quien} no terminó de conectarse."
        else:
            desde = hace(red['desde'], ahora) if red['desde'] else ''
            texto = f"{quien} se desconectó {desde}." if desde else f"{quien} está desconectada."
        detalle = 'Mientras siga así no llegan mensajes ni sale lo programado.' if red['estado'] == 'caida' else ''
        otras = red.get('otras_caidas') or 0
        if otras:
            detalle = (f"{detalle} También {_plural(otras, 'hay otra cuenta', f'hay {otras} cuentas más')} de "
                       f"{red['nombre']} sin conexión.").strip()
        avisos.append({'tono': 'peligro', 'icono': red['icono'], 'red': red['clave'], 'texto': texto,
                       'detalle': detalle,
                       'boton': red['boton'],
                       'nota': red['nota']})
    if atender:
        n = atender.total
        avisos.append({'tono': 'peligro', 'icono': 'fa fa-calendar-xmark', 'red': '',
                       'texto': f"{n} {_plural(n, 'publicación del Planificador necesita', 'publicaciones del Planificador necesitan')} arreglo.",
                       'detalle': 'Tienen un error o ya pasó su hora sin aprobarse.',
                       'boton': {'texto': 'Ver y atender', 'url': atender.url, 'clase': 'btn-danger',
                                 'etiqueta': 'Ver las publicaciones que necesitan arreglo', 'ventana': True},
                       'nota': ''})
    for alerta in calidad or []:
        avisos.append({'tono': 'aviso', 'icono': 'fa fa-gauge-high', 'red': '',
                       'texto': f"La calidad de {alerta['nombre']} en Meta está en {alerta['nivel']}.",
                       'detalle': 'Revisa las conversaciones recientes para bajar los reportes.', 'boton': None, 'nota': ''})
    if citas:
        n = len(citas)
        avisos.append({'tono': 'aviso', 'icono': 'fa fa-calendar-check', 'red': '',
                       'texto': f"{n} {_plural(n, 'cita', 'citas')} de agenda en las próximas 24 h.",
                       'detalle': f"La primera a las {citas[0].inicio:%H:%M}.",
                       'boton': {'texto': 'Ver agenda', 'url': URL_AGENDA, 'clase': 'btn-light', 'etiqueta': 'Ver agenda'},
                       'nota': ''})
    frase = _frase(cuadros, caidas)
    return {
        'cuadros': cuadros,
        'frase': frase,
        'avisos': avisos,
        'tranquilo': not cuadros and not caidas,
        'que_hacer': _que_hacer(guia, plan, conteos),
        'hora': f'{ahora:%H:%M}',
    }


def cuenta_nueva(rutas, confi):
    """Tarjetas para conectar la primera red: las habilitadas en la plataforma, WhatsApp primero y recomendada."""
    from whatsapp import bandeja
    from seguridad.redes_inicio import _redes_de_la_plataforma
    puede = bandeja.puede_abrir(rutas, URL_SESIONES)
    habilitadas = {canal['clave'] for canal in _redes_de_la_plataforma(confi)[0]}
    tarjetas = [{'clave': red, 'nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red], 'uso': USO_RED[red],
                 'url': url_conectar(red) if puede else '',
                 'recomendada': red == 'whatsapp'}
                for red in REDES if red in habilitadas]
    previa = [{'clave': red, 'icono': ICONO_RED[red]} for red in ('whatsapp', 'instagram', 'facebook')]
    return {'tarjetas': tarjetas, 'puede': puede, 'previa': previa}


def marca(usuario, rutas):
    """«Tu marca» del panel: lo que la IA toma de Mi marca (`funciones_crear_ia.resumen_marca`, el mismo resumen de
    Generar con IA) y qué le falta de lo que la IA necesita: logo, colores propios, nombre y a qué se dedica. Los colores
    que la marca hereda de la plataforma (o de la plantilla) sin elegir los suyos cuentan como faltantes. «Editar» y
    «Crear un post» solo salen si el rol abre Mi marca y Generar con IA."""
    from core import tema_plantilla
    from crm import tema_resolucion as tema
    from whatsapp import bandeja
    from whatsapp import funciones_crear_ia as crear_ia
    resumen = crear_ia.resumen_marca(usuario) or {}
    colores = list(resumen.get('colores') or [])
    base = tema.colores_plataforma() or (tema_plantilla.DEFECTO['primario'], tema_plantilla.DEFECTO['secundario'])
    heredados = [c.lower() for c in colores] == [c.lower() for c in base]
    listas = {'logo': bool(resumen.get('logo_url')), 'colores': bool(colores) and not heredados,
              'nombre': bool((resumen.get('nombre') or '').strip()),
              'descripcion': bool((resumen.get('descripcion') or '').strip())}
    partes = [{'clave': clave, 'nombre': nombre, 'lista': listas[clave]} for clave, nombre in PARTES_MARCA]
    faltan = sum(1 for parte in partes if not parte['lista'])
    return {
        'completa': not faltan, 'faltan': faltan, 'partes': partes,
        'nombre': (resumen.get('nombre') or '').strip(), 'descripcion': (resumen.get('descripcion') or '').strip(),
        'logo_url': resumen.get('logo_url') or '', 'colores': colores, 'letra': resumen.get('letra') or '',
        'tono': resumen.get('tono') or '',
        'url_editar': crear_ia.URL_MI_MARCA if bandeja.puede_abrir(rutas, crear_ia.URL_MI_MARCA) else '',
        'url_ia': url_generar_con_ia(rutas),
    }


def url_generar_con_ia(rutas):
    """Generar con IA si el rol la abre (las tablas de Seguridad, como el resto de enlaces del panel), o ''."""
    from whatsapp import bandeja
    from whatsapp.funciones_crear_ia import URL_CREAR
    return URL_CREAR if bandeja.puede_abrir(rutas, URL_CREAR) else ''


def calidad_baja(sesiones):
    """Cuentas de WhatsApp API con calidad amarilla o roja en Meta (ya cargadas, sin consultas)."""
    salida = []
    for sesion in sesiones:
        cfg = getattr(sesion, 'config_meta', None) if sesion.proveedor == 'meta' else None
        nivel = (getattr(cfg, 'quality_rating', '') or '').upper()
        if nivel in ('RED', 'YELLOW'):
            salida.append({'nombre': sesion.nombre or getattr(cfg, 'display_phone_number', '') or 'tu número',
                           'nivel': 'roja' if nivel == 'RED' else 'amarilla'})
    return salida


def panel(usuario, inicio, rutas, confi, por_caducar=None, atender=None, citas=None, guia=None, ahora=None):
    """Todo lo que pinta el panel del perfil cliente, o None si no se pudieron leer las cuentas del equipo."""
    if not inicio:
        return None
    ahora = ahora or timezone.now()
    sesiones = inicio['sesiones']
    datos = {'saludo': saludo(usuario, ahora), 'nueva': not sesiones, 'url_ia': url_generar_con_ia(rutas),
             'marca': _en_bloque('la marca', marca, usuario, rutas)}
    if not sesiones:
        datos['conectar'] = cuenta_nueva(rutas, confi)
        datos['plan'] = None
        return datos
    lista_redes = redes(usuario, sesiones, rutas, confi)
    conteos = _en_bloque('los mensajes sin responder', mensajes, usuario, sesiones, rutas, ahora)
    plan = _en_bloque('el Planificador', planificador, usuario, rutas, ahora)
    completa = conteos['completa'] if conteos else set()
    datos.update({
        'redes': lista_redes,
        'conteos': conteos,
        'plan': plan,
        'mosaico': _en_bloque('el mosaico de publicaciones', mosaico, usuario, sesiones, completa, rutas, ahora),
        'ahora': ahora_en_redes(conteos, plan, lista_redes, por_caducar, atender, citas, calidad_baja(sesiones), rutas,
                                guia, ahora),
    })
    from crm.ia_disponible import aviso_de_consumo
    aviso_ia = _en_bloque('el consumo de IA del mes', aviso_de_consumo, usuario)
    if aviso_ia:
        datos['ahora']['avisos'].insert(0, aviso_ia)
    return datos
