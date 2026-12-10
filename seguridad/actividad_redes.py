"""Panel del cliente: actividad reciente en Instagram y Facebook y cómo les fue a las publicaciones de la semana.

Pedido del dueño (2026-12-05): "en el panel poder ver respuestas y comentarios nuevos en X horas, también reacciones
de las publicaciones de la última semana". Solo lee lo que ya está guardado (no llama a Meta):

- Comentarios (`ComentarioSocial`), respuestas y menciones de historias (`InteraccionHistoria`) y mensajes directos
  de Instagram y Messenger llegados en las últimas `horas` (6, 24 o 48), con los cinco comentarios más recientes.
- Publicaciones de los últimos 7 días con su última foto diaria (`MetricaPublicacionDia`): me gusta, comentarios,
  compartidos y alcance. La imagen sale de la pieza del Planificador si salió desde él (`imagenes_propias`); si no, de la
  miniatura de Meta, que caduca: si ya no carga, `actividad_redes.js` la cambia por el ícono de la red.

Alcance: las cuentas que el usuario ve completas (`sesiones_vista_completa`). Los enlaces van a la bandeja de
comentarios y de conversaciones solo si el rol las abre. Si algo falla, el panel sale sin esta tarjeta.
"""
import logging
from datetime import timedelta
from urllib.parse import urlencode

from django.db.models import Count, F, Max, Q
from django.utils import timezone

logger = logging.getLogger(__name__)

HORAS = (6, 24, 48)
HORAS_POR_DEFECTO = 24
DIAS_PUBLICACIONES = 7
LIMITE_COMENTARIOS = 5
LIMITE_PUBLICACIONES = 6
PROVEEDORES = ('instagram', 'messenger')
ICONO_CANAL = {'instagram': 'fab fa-instagram', 'facebook': 'fab fa-facebook', 'messenger': 'fab fa-facebook'}
NOMBRE_RED = {'instagram': 'Instagram', 'facebook': 'Facebook'}


def horas_pedidas(valor):
    try:
        horas = int(valor)
    except (TypeError, ValueError):
        return HORAS_POR_DEFECTO
    return horas if horas in HORAS else HORAS_POR_DEFECTO


def _ultimas_metricas(sesiones, desde):
    """La foto más reciente de cada publicación publicada desde `desde`, las más nuevas primero."""
    from whatsapp.models import MetricaPublicacionDia
    base = MetricaPublicacionDia.objects.filter(status=True, sesion__in=sesiones, publicada_en__gte=desde)
    ultimas = base.values('sesion_id', 'publicacion_id').annotate(ultima=Max('fecha'))
    filtro = Q()
    for fila in ultimas:
        filtro |= Q(sesion_id=fila['sesion_id'], publicacion_id=fila['publicacion_id'], fecha=fila['ultima'])
    if not filtro:
        return []
    return list(base.filter(filtro).order_by('-publicada_en', '-id')[:LIMITE_PUBLICACIONES * 3])


def imagenes_propias(sesiones, ids):
    """Imagen guardada en el Planificador de cada publicación que salió desde él: la miniatura de Meta caduca en unos
    días y la propia no. {(sesion_id, id en la red): url}."""
    from whatsapp.models import DestinoPublicacion
    imagenes = {}
    destinos = (DestinoPublicacion.objects.filter(status=True, sesion__in=sesiones, id_externo__in=sorted(ids))
                .select_related('publicacion').prefetch_related('publicacion__medios'))
    for destino in destinos:
        pieza = destino.publicacion
        archivo = pieza.imagen if pieza.imagen else next((m.imagen for m in pieza.medios.all() if m.imagen), None)
        if archivo:
            imagenes[(destino.sesion_id, destino.id_externo)] = archivo.url
    return imagenes


def actividad(usuario, rutas, horas=HORAS_POR_DEFECTO, ahora=None):
    """Datos de la tarjeta o None si el usuario no tiene cuentas de Instagram ni Facebook (o si la lectura falla)."""
    try:
        return _actividad(usuario, rutas, horas, ahora or timezone.now())
    except Exception as ex:
        logger.warning('Panel: no se pudo armar la actividad de redes (%s)', type(ex).__name__)
        return None


def _actividad(usuario, rutas, horas, ahora):
    from whatsapp import bandeja
    from whatsapp.publicaciones_unificadas import PREFIJO as PREFIJO_PUBLICACIONES, url_publicaciones
    from whatsapp.models import ComentarioSocial, InteraccionHistoria, MensajeWhatsApp
    from whatsapp.permisos_sesion import sesiones_vista_completa
    sesiones = sesiones_vista_completa(usuario).filter(proveedor__in=PROVEEDORES)
    if not sesiones.exists():
        return None
    corte = ahora - timedelta(hours=horas)
    comentarios = ComentarioSocial.objects.filter(status=True, sesion__in=sesiones, fecha_comentario__gte=corte)
    conteo = comentarios.aggregate(total=Count('id'), sin_responder=Count('id', filter=Q(estado='nuevo', dm_enviado=False)))
    historias = (InteraccionHistoria.objects
                 .filter(status=True, mensaje__conversacion__contacto__sesion__in=sesiones, mensaje__fecha__gte=corte)
                 .aggregate(respuestas=Count('id', filter=Q(tipo='respuesta')),
                            menciones=Count('id', filter=Q(tipo='mencion'))))
    mensajes = (MensajeWhatsApp.objects
                .filter(conversacion__contacto__sesion__in=sesiones, fecha__gte=corte, status=True,
                        remitente=F('conversacion__contacto__contacto_numero'))
                .aggregate(total=Count('id'), chats=Count('conversacion_id', distinct=True)))
    url_comentarios = bandeja.url_comentarios(bandeja.TODAS)
    puede_comentarios = any(bandeja.ruta_permiso_comentarios(rutas, red, (red,)) for red in ('instagram', 'facebook'))
    puede_publicaciones = bandeja.puede_abrir(rutas, PREFIJO_PUBLICACIONES)
    puede_conversaciones = any(bandeja.ruta_permiso_conversaciones(rutas, red, 'abiertas')
                               for red in ('instagram', 'facebook'))
    recientes = [{
        'autor': c.autor_username or 'Alguien', 'texto': (c.texto or '').strip(), 'fecha': c.fecha_comentario,
        'icono': ICONO_CANAL.get(c.canal, 'fa fa-comment'), 'nuevo': c.estado == 'nuevo' and not c.dm_enviado,
    } for c in comentarios.order_by('-fecha_comentario', '-id')[:LIMITE_COMENTARIOS]]
    publicaciones = []
    vistas = set()
    metricas = _ultimas_metricas(sesiones, ahora - timedelta(days=DIAS_PUBLICACIONES))
    propias = imagenes_propias(sesiones, {m.publicacion_id for m in metricas})
    for m in metricas:
        clave = (m.sesion_id, m.publicacion_id)
        if clave in vistas:
            continue
        vistas.add(clave)
        publicaciones.append({
            'red': m.red, 'icono': ICONO_CANAL.get(m.red, 'fa fa-share-nodes'), 'nombre_red': NOMBRE_RED.get(m.red, m.red),
            'texto': m.texto_corto or '',
            'miniatura': propias.get(clave) or (m.miniatura if (m.miniatura or '').startswith('https://') else ''),
            'enlace': m.enlace if (m.enlace or '').startswith('https://') else '', 'publicada_en': m.publicada_en,
            'me_gusta': m.me_gusta, 'comentarios': m.comentarios, 'compartidos': m.compartidos, 'alcance': m.alcance,
            'url_comentarios': (f"{bandeja.url_comentarios(m.red)}?{urlencode({'criterio': m.publicacion_id, 'sesion': m.sesion_id})}"
                                if puede_comentarios else ''),
            'url_publicaciones': url_publicaciones(m.red, cuenta=m.sesion_id) if puede_publicaciones else '',
        })
        if len(publicaciones) >= LIMITE_PUBLICACIONES:
            break
    suma = {clave: sum(p[clave] or 0 for p in publicaciones) for clave in ('me_gusta', 'comentarios', 'compartidos')}
    return {
        'horas': horas, 'opciones': HORAS,
        'comentarios': conteo['total'] or 0, 'sin_responder': conteo['sin_responder'] or 0,
        'respuestas_historia': historias['respuestas'] or 0, 'menciones': historias['menciones'] or 0,
        'mensajes': mensajes['total'] or 0, 'chats': mensajes['chats'] or 0,
        'recientes': recientes, 'publicaciones': publicaciones, 'suma': suma,
        'url_comentarios': url_comentarios if puede_comentarios else '',
        'url_sin_responder': f'{url_comentarios}?estado=nuevo' if puede_comentarios else '',
        'url_conversaciones': bandeja.url_conversaciones(bandeja.TODAS, 'abiertas') if puede_conversaciones else '',
    }
