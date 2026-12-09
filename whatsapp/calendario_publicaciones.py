"""Datos del Calendario de publicaciones (`/publicaciones/calendario/`): lo que EFECTIVAMENTE salió en las cuentas del
cliente (publicaciones, carruseles, reels, videos e historias de Instagram, Facebook, TikTok, YouTube y LinkedIn),
desde MensajerIA o directo en la red.

No llama a ninguna red: lee lo ya guardado. Fuentes, en tres consultas fijas (más la de las cuentas):
- `MetricaPublicacionDia` (colector nocturno, `whatsapp/colector_metricas.py`): la última foto de cada publicación con
  `publicada_en` en el rango (tipo, texto corto, enlace, miniatura y cifras). Cubre los últimos 90 días.
- `PublicacionImportada` (historial importado, `whatsapp/historial_publicaciones.py`): lo publicado antes de esos 90
  días (o lo que el colector no vio), con fecha y hora original; lo que ya vino del colector no se repite.
- `HistoriaSocial`: las historias de Instagram y Facebook que se copian cada hora.
- `DestinoPublicacion` publicados del Planificador (`publicada_en`, `id_externo`, `enlace_publicado`).
Una misma publicación en dos fuentes se une por red e id en la red (o por enlace) y sale una vez, con la insignia
"Desde MensajerIA" si salió del Planificador.

Todo el acceso a datos pasa por `publicaciones_de_rango`. Ver .ai/docs/calendario_publicaciones.md.
"""
from types import SimpleNamespace

from django.db.models import OuterRef, Subquery

from seguridad.redes import POR_CLAVE

from . import bandeja
from . import publicaciones_unificadas as pub

REDES = ('instagram', 'facebook', 'tiktok', 'youtube', 'linkedin')
PROVEEDOR_DE_RED = {'instagram': 'instagram', 'facebook': 'messenger', 'tiktok': 'tiktok', 'youtube': 'youtube',
                    'linkedin': 'linkedin'}
RED_DE_PROVEEDOR = {proveedor: red for red, proveedor in PROVEEDOR_DE_RED.items()}
TIPOS = (('publicacion', 'Publicación'), ('carrusel', 'Carrusel'), ('reel', 'Reel'), ('video', 'Video'),
         ('historia', 'Historia'))
NOMBRE_TIPO = dict(TIPOS)
# Tipo que guarda el colector (Instagram entrega `media_product_type` o `media_type` en minúsculas) → tipo del calendario.
TIPO_COLECTOR = {'feed': 'publicacion', 'image': 'publicacion', 'carousel_album': 'carrusel', 'reels': 'reel',
                 'video': 'video', 'story': 'historia', 'publicacion': 'publicacion', 'carrusel': 'carrusel',
                 'reel': 'reel', 'historia': 'historia'}
TIPO_POR_DEFECTO = {'tiktok': 'video', 'youtube': 'video'}
CIFRAS = (('me_gusta', 'Reacciones', 'fa fa-heart'), ('comentarios', 'Comentarios', 'fa fa-comment'),
          ('vistas', 'Vistas', 'fa fa-eye'))


def url_red(red):
    """Pantalla que concede la red al rol: la de publicaciones por red (regla B1 de Publicaciones)."""
    return pub.url_publicaciones_red(red) if red in pub.REDES else POR_CLAVE[red]['url']


def redes_abiertas(rutas):
    return [red for red in REDES if bandeja.puede_abrir(rutas, url_red(red))]


def cuentas(usuario, rutas):
    """Cuentas del alcance de Publicaciones (dueño, supervisor o superusuario) de las redes que el rol abre."""
    from .permisos_sesion import sesiones_vista_completa
    proveedores = [PROVEEDOR_DE_RED[red] for red in redes_abiertas(rutas)]
    return list(sesiones_vista_completa(usuario).filter(proveedor__in=proveedores)
                .only('id', 'nombre', 'proveedor').order_by('nombre', 'id'))


def _tipo(red, crudo):
    return TIPO_COLECTOR.get((crudo or '').lower(), TIPO_POR_DEFECTO.get(red, 'publicacion'))


def _item(**datos):
    base = {'red': '', 'cuenta_id': None, 'cuenta_nombre': '', 'id_externo': '', 'tipo': 'publicacion', 'momento': None,
            'texto': '', 'enlace': '', 'miniatura': '', 'me_gusta': None, 'comentarios': None, 'vistas': None,
            'desde_mensajeria': False, 'pieza_id': None}
    base.update(datos)
    return SimpleNamespace(**base)


def _del_colector(ids, nombres, desde, hasta):
    """Última foto de cada publicación del colector con `publicada_en` en el rango. Una consulta."""
    from .models import MetricaPublicacionDia
    ultima = (MetricaPublicacionDia.objects.filter(sesion_id=OuterRef('sesion_id'), red=OuterRef('red'),
                                                   publicacion_id=OuterRef('publicacion_id'), status=True)
              .order_by('-fecha', '-id').values('id')[:1])
    filas = (MetricaPublicacionDia.objects
             .filter(status=True, sesion_id__in=ids, red__in=REDES, publicada_en__gte=desde, publicada_en__lt=hasta)
             .filter(pk=Subquery(ultima)))
    return [_item(red=f.red, cuenta_id=f.sesion_id, cuenta_nombre=nombres.get(f.sesion_id, ''), id_externo=f.publicacion_id,
                  tipo=_tipo(f.red, f.tipo), momento=f.publicada_en, texto=f.texto_corto, enlace=f.enlace,
                  miniatura=f.miniatura, me_gusta=f.me_gusta, comentarios=f.comentarios, vistas=f.vistas)
            for f in filas]


def _tipo_importado(red, crudo):
    """Tipo del calendario para una `PublicacionImportada`: Instagram guarda `superficie:formato` (`reels:video`,
    `feed:carousel_album`)."""
    superficie, _, formato = (crudo or '').lower().partition(':')
    if not formato:
        return _tipo(red, superficie)
    if superficie in ('reels', 'story'):
        return _tipo(red, superficie)
    return _tipo(red, formato)


def _del_historial(ids, nombres, desde, hasta, vistas):
    """Publicaciones del historial importado con `publicada_en` en el rango que no llegaron del colector (`vistas`:
    {(red, id)}). Una consulta."""
    from .models import PublicacionImportada
    filas = PublicacionImportada.objects.filter(status=True, sesion_id__in=ids, red__in=REDES, publicada_en__gte=desde,
                                                publicada_en__lt=hasta)
    return [_item(red=f.red, cuenta_id=f.sesion_id, cuenta_nombre=nombres.get(f.sesion_id, ''),
                  id_externo=f.publicacion_id, tipo=_tipo_importado(f.red, f.tipo), momento=f.publicada_en,
                  texto=' '.join(f.texto.split())[:200], enlace=f.enlace, miniatura=f.miniatura, me_gusta=f.me_gusta,
                  comentarios=f.comentarios, vistas=f.vistas)
            for f in filas if (f.red, f.publicacion_id) not in vistas]


def _historias(ids, nombres, desde, hasta):
    from .models import HistoriaSocial
    filas = HistoriaSocial.objects.filter(status=True, sesion_id__in=ids, fecha_publicacion__gte=desde,
                                          fecha_publicacion__lt=hasta)
    return [_item(red=h.red, cuenta_id=h.sesion_id, cuenta_nombre=nombres.get(h.sesion_id, ''), id_externo=h.id_externo,
                  tipo='historia', momento=h.fecha_publicacion, enlace=h.permalink, miniatura=h.imagen_url)
            for h in filas]


def _del_planificador(ids, nombres, desde, hasta):
    from .models import DestinoPublicacion
    destinos = (DestinoPublicacion.objects
                .filter(status=True, estado='publicada', publicacion__status=True, sesion_id__in=ids,
                        publicada_en__gte=desde, publicada_en__lt=hasta)
                .select_related('publicacion'))
    salida = []
    for d in destinos:
        pieza = d.publicacion
        salida.append(_item(red=d.red, cuenta_id=d.sesion_id, cuenta_nombre=nombres.get(d.sesion_id, ''),
                            id_externo=d.id_externo, tipo=pieza.tipo, momento=d.publicada_en, texto=pieza.titulo,
                            enlace=d.enlace_publicado, miniatura=pieza.imagen.url if pieza.imagen else '',
                            desde_mensajeria=True, pieza_id=pieza.pk))
    return salida


def _clave_enlace(enlace):
    return (enlace or '').split('?')[0].rstrip('/').lower()


def unir(de_la_red, del_planificador):
    """Una sola entrada por publicación: lo del colector (o la historia) manda en cifras y miniatura; el Planificador
    aporta su título, su tipo y la insignia. Se une por red e id en la red y, si no, por enlace."""
    por_id = {(i.red, i.id_externo): i for i in de_la_red if i.id_externo}
    por_enlace = {(i.red, _clave_enlace(i.enlace)): i for i in de_la_red if i.enlace}
    salida = list(de_la_red)
    for propia in del_planificador:
        igual = (por_id.get((propia.red, propia.id_externo)) if propia.id_externo else None) or \
                (por_enlace.get((propia.red, _clave_enlace(propia.enlace))) if propia.enlace else None)
        if igual is None:
            salida.append(propia)
            continue
        igual.desde_mensajeria, igual.pieza_id = True, propia.pieza_id
        igual.texto = propia.texto or igual.texto
        igual.tipo = propia.tipo if propia.tipo in NOMBRE_TIPO else igual.tipo
        igual.miniatura = igual.miniatura or propia.miniatura
        igual.enlace = igual.enlace or propia.enlace
    return salida


def publicaciones_de_rango(usuario, desde, hasta, filtros=None, cuentas_usuario=None):
    """Lo publicado entre `desde` (incluido) y `hasta` (excluido) en las cuentas del usuario, ordenado por fecha.
    `filtros`: `red`, `cuenta` (id) y `tipo`. `cuentas_usuario` evita volver a leer las cuentas si ya se tienen.
    Consultas fijas: las cuentas (si no vienen), el colector, el historial importado, las historias y el Planificador."""
    filtros = filtros or {}
    if cuentas_usuario is None:
        cuentas_usuario = cuentas(usuario, bandeja.rutas_del_usuario(usuario))
    elegidas = [c for c in cuentas_usuario
                if (not filtros.get('red') or RED_DE_PROVEEDOR.get(c.proveedor) == filtros['red'])
                and (not filtros.get('cuenta') or c.pk == filtros['cuenta'])]
    if not elegidas:
        return []
    ids = [c.pk for c in elegidas]
    nombres = {c.pk: c.nombre for c in elegidas}
    del_colector = _del_colector(ids, nombres, desde, hasta)
    vistas = {(i.red, i.id_externo) for i in del_colector}
    de_la_red = (del_colector + _del_historial(ids, nombres, desde, hasta, vistas)
                 + _historias(ids, nombres, desde, hasta))
    items = unir(de_la_red, _del_planificador(ids, nombres, desde, hasta))
    if filtros.get('tipo'):
        items = [i for i in items if i.tipo == filtros['tipo']]
    return sorted(items, key=lambda i: (i.momento, i.red, i.id_externo))


def cifras(item):
    return [SimpleNamespace(nombre=nombre, icono=icono, valor=_corto(getattr(item, campo)))
            for campo, nombre, icono in CIFRAS if getattr(item, campo) is not None]


def _corto(numero):
    if numero >= 1_000_000:
        return f'{numero / 1_000_000:.1f}'.rstrip('0').rstrip('.') + ' M'
    if numero >= 10_000:
        return f'{numero / 1000:.1f}'.rstrip('0').rstrip('.') + ' k'
    return f'{numero:,}'.replace(',', '.')
