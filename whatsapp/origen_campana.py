"""Origen de campaña: registra cada toque medible por el que un contacto llega o vuelve (`ToqueCampana`).

Fase 1 (autorizada el 2026-11-27, diseño en .ai/docs/origen_campana.md). Se llena desde lo que ya existe:
- el referral de Meta del primer mensaje de una conversación (`procesar_mensaje.py`): anuncio, titular, URL y
  `ctwa_clid`; conjunto y campaña salen de `AnuncioMetaCache` cuando ya están en caché;
- el primer uso de un enlace de captación (`funciones_growth.procesar_growth_link`);
- el paso de un comentario a mensaje (`funciones_comentarios`): la publicación de origen;
- la campaña propia de la conversación (`campana_origen`), si está.

`registrar_toque` nunca lanza: un fallo se registra con su tipo y el webhook sigue. El mismo toque (contacto, red, tipo,
anuncio / enlace / publicación / campaña / clic) dentro de `VENTANA_REPETIDO` no se repite. El alcance es el del
contacto (`permisos_sesion.contactos_visibles`) y los toques se borran con él (FK en cascada).
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

VENTANA_REPETIDO = timedelta(hours=24)
RED_DE_PROVEEDOR = {
    'baileys': 'whatsapp', 'meta': 'whatsapp', 'instagram': 'instagram', 'messenger': 'facebook',
    'tiktok': 'tiktok', 'linkedin': 'linkedin', 'youtube': 'youtube',
}
RED_DE_CANAL = {'instagram': 'instagram', 'facebook': 'facebook', 'tiktok': 'tiktok'}
ICONO_RED = {
    'whatsapp': 'fab fa-whatsapp', 'instagram': 'fab fa-instagram', 'facebook': 'fab fa-facebook',
    'tiktok': 'fab fa-tiktok', 'linkedin': 'fab fa-linkedin', 'youtube': 'fab fa-youtube', 'google': 'fab fa-google',
    'web': 'fa fa-globe', 'otro': 'fa fa-circle-question',
}
LARGOS = {
    'campana_id': 100, 'campana_nombre': 300, 'conjunto_id': 100, 'conjunto_nombre': 300, 'anuncio_id': 100,
    'anuncio_nombre': 300, 'publicacion_id': 150, 'utm_source': 150, 'utm_medium': 150, 'utm_campaign': 150,
    'utm_content': 150, 'utm_term': 150, 'id_clic': 300, 'tipo_clic': 20, 'url': 500, 'titular': 300,
}
CLAVES = ('anuncio_id', 'enlace_captacion', 'publicacion_id', 'campana_propia', 'id_clic')


def red_de_sesion(sesion):
    return RED_DE_PROVEEDOR.get(getattr(sesion, 'proveedor', '') or '', 'otro')


def _texto(valor, maximo):
    texto = ' '.join(str(valor or '').replace('\x00', '').split())
    return texto[:maximo]


def _completar_desde_cache(campos):
    """Nombres y padres del anuncio desde `AnuncioMetaCache`, si ya están (sin llamar a Meta)."""
    if not campos.get('anuncio_id'):
        return
    from .models import AnuncioMetaCache
    cache = AnuncioMetaCache.objects.filter(ad_id=campos['anuncio_id']).first()
    if cache is None:
        return
    campos.setdefault('anuncio_nombre', cache.ad_name)
    for propio, ajeno in (('conjunto_id', 'adset_id'), ('conjunto_nombre', 'adset_name'),
                          ('campana_id', 'campaign_id'), ('campana_nombre', 'campaign_name')):
        if not campos.get(propio):
            campos[propio] = getattr(cache, ajeno, '') or ''


def registrar_toque(contacto, red, tipo, fecha=None, sesion=None, conversacion=None, datos=None, **campos):
    """Crea el toque (o devuelve el igual de las últimas 24 horas). Devuelve None si no se pudo; nunca lanza."""
    try:
        from .models import ToqueCampana
        fecha = fecha or timezone.now()
        limpios = {clave: _texto(valor, LARGOS[clave]) for clave, valor in campos.items() if clave in LARGOS}
        relaciones = {clave: valor for clave, valor in campos.items()
                      if clave in ('enlace_captacion', 'enlace_rastreado', 'campana_propia') and valor is not None}
        _completar_desde_cache(limpios)
        with transaction.atomic():
            iguales = ToqueCampana.objects.filter(
                status=True, contacto=contacto, red=red, tipo=tipo,
                fecha__gte=fecha - VENTANA_REPETIDO, fecha__lte=fecha + VENTANA_REPETIDO)
            for clave in CLAVES:
                valor = relaciones.get(clave) if clave in relaciones else limpios.get(clave, '')
                iguales = iguales.filter(**({clave: valor} if valor not in ('', None) else
                                            ({f'{clave}__isnull': True} if clave in ('enlace_captacion', 'campana_propia')
                                             else {clave: ''})))
            existente = iguales.first()
            if existente is not None:
                existente.creado_ahora = False
                return existente
            nuevo = ToqueCampana.objects.create(
                contacto=contacto, red=red, tipo=tipo, fecha=fecha, sesion=sesion or getattr(contacto, 'sesion', None),
                conversacion=conversacion, datos=datos or {}, **relaciones, **limpios)
            nuevo.creado_ahora = True
            return nuevo
    except Exception as ex:
        logger.warning('No se pudo registrar el toque de campaña (%s)', type(ex).__name__)
        return None


def anuncio_de_referral(referral):
    """Id del anuncio de un referral de Meta: `ad_id` o, en Click-to-WhatsApp, `source_id` con `source_type` ad."""
    if not isinstance(referral, dict):
        return ''
    tipo_fuente = str(referral.get('source_type') or referral.get('source') or referral.get('type') or '').lower()
    return _texto(referral.get('ad_id') or (referral.get('source_id') if tipo_fuente in ('ad', 'ads') else ''),
                  LARGOS['anuncio_id'])


def desde_referral(contacto, conversacion, referral, sesion=None, fecha=None):
    """Referral de Meta: Click-to-WhatsApp (`source_id` con `source_type` ad) o Instagram / Messenger (`ad_id`)."""
    if not isinstance(referral, dict):
        return None
    anuncio = anuncio_de_referral(referral)
    clic = referral.get('ctwa_clid') or ''
    datos = {clave: _texto(referral.get(clave), 100) for clave in ('source_type', 'source', 'type', 'media_type', 'ref')
             if referral.get(clave) and isinstance(referral.get(clave), str)}
    return registrar_toque(
        contacto, red_de_sesion(sesion or getattr(contacto, 'sesion', None)), 'anuncio' if anuncio else 'organico',
        fecha=fecha, sesion=sesion, conversacion=conversacion, datos=datos, anuncio_id=anuncio or '', id_clic=clic,
        tipo_clic='ctwa_clid' if clic else '', url=referral.get('source_url') or referral.get('url') or '',
        titular=referral.get('headline') or '')


def desde_enlace_captacion(contacto, enlace, fecha=None):
    return registrar_toque(contacto, red_de_sesion(getattr(enlace, 'sesion', None)), 'enlace_captacion', fecha=fecha,
                           sesion=getattr(enlace, 'sesion', None), enlace_captacion=enlace,
                           campana_nombre=getattr(enlace, 'nombre', ''))


def desde_comentario(comentario, contacto, conversacion=None):
    red = RED_DE_CANAL.get(getattr(comentario, 'canal', ''), 'otro')
    return registrar_toque(contacto, red, 'publicacion', fecha=getattr(comentario, 'fecha_comentario', None),
                           sesion=getattr(comentario, 'sesion', None), conversacion=conversacion,
                           datos={'regla': comentario.regla_id} if getattr(comentario, 'regla_id', None) else {},
                           publicacion_id=getattr(comentario, 'media_id', ''))


def desde_campana_propia(conversacion, campana, fecha=None):
    contacto = conversacion.contacto
    return registrar_toque(contacto, red_de_sesion(getattr(contacto, 'sesion', None)), 'campana_propia', fecha=fecha,
                           conversacion=conversacion, campana_propia=campana,
                           campana_nombre=getattr(campana, 'nombre', '') or getattr(campana, 'titulo', ''))


def toques_visibles(usuario):
    """Toques de los contactos que el usuario ve (mismo alcance que el listado de contactos)."""
    from .models import ToqueCampana
    from .permisos_sesion import contactos_visibles
    return ToqueCampana.objects.filter(status=True, contacto__in=contactos_visibles(usuario))


def presentar(toque):
    """Un toque listo para la ficha: título (tipo y red), detalle legible y fecha. El id de clic no se muestra."""
    partes = [toque.campana_nombre or (f'Campaña {toque.campana_id}' if toque.campana_id else ''),
              toque.conjunto_nombre,
              toque.anuncio_nombre or (f'Anuncio {toque.anuncio_id}' if toque.anuncio_id else ''),
              toque.titular if not toque.anuncio_nombre else '',
              (f'Publicación {toque.publicacion_id}' if toque.publicacion_id else ''),
              (f'utm_campaign={toque.utm_campaign}' if toque.utm_campaign else '')]
    if toque.tipo == 'enlace_captacion' and toque.enlace_captacion_id and not toque.campana_nombre:
        partes.insert(0, getattr(toque.enlace_captacion, 'nombre', ''))
    detalle = ' · '.join(dict.fromkeys(p for p in partes if p))
    return {
        'titulo': f'{toque.get_tipo_display()} · {toque.get_red_display()}', 'detalle': detalle or 'Sin más datos de la red',
        'fecha': toque.fecha, 'icono': ICONO_RED.get(toque.red, ICONO_RED['otro']), 'con_clic': bool(toque.id_clic),
    }


def resumen(contacto):
    """{'destacados': [(rótulo, toque)], 'historial': [...], 'total'} del contacto; vacío si no tiene toques."""
    from .models import ToqueCampana
    toques = list(ToqueCampana.objects.filter(status=True, contacto=contacto)
                  .select_related('enlace_captacion').order_by('fecha', 'id'))
    if not toques:
        return {'destacados': [], 'historial': [], 'total': 0}
    primero, ultimo = toques[0], toques[-1]
    destacados = [('Primer y último toque', presentar(primero))] if primero.pk == ultimo.pk else [
        ('Primer toque', presentar(primero)), ('Último toque', presentar(ultimo))]
    return {'destacados': destacados, 'historial': [presentar(t) for t in reversed(toques)], 'total': len(toques)}
