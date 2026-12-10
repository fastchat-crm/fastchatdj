"""Borradores automáticos de «Crear con IA» (pedido del dueño 2026-12-10: «si recargo pierdo y debo volver a gastar»).

- `guardar`: la pantalla llama a `guardar_borrador` ~1,5 s después de cada generación o cambio. Se guarda el estado de
  la pantalla (`datos`) y las imágenes de las variantes, la elegida y las horizontales pasan del estado compartido (con
  vencimiento de una hora) a disco, en `crear_ia/u<id>/<aaaa>/<mm>/<uuid4>.jpg`, con su mismo token. Las que la persona
  ya no tiene en pantalla se borran del disco al confirmar la transacción.
- `imagen_guardada` / `variante_guardada`: si el token de una imagen venció en el estado compartido, `crear_con_ia` la
  busca aquí, en los borradores activos de esa persona, y la vuelve a poner como variante. Así el editor, la vista previa,
  el .zip y el envío siguen funcionando con el mismo token después de horas o de recargar.
- `para_reabrir`: `?borrador=<id>` devuelve todo para que la pantalla vuelva al mismo paso.
- `lista` (Mis posts › Borradores), `eliminar` (baja lógica y borra sus archivos), `enlazar_pieza` (al enviar, el
  borrador queda unido a la pieza, sale de la lista y borra sus imágenes: la pieza guarda su propia imagen base) y
  `limpiar_vencidos` (sin actividad en DIAS_INACTIVO días; la llama `cron_jobs/armar_reels.py`).

Solo el dueño del borrador lo lee o lo cambia. Si la tabla aún no existe (antes de la migración), las lecturas devuelven
vacío y el guardado avisa. Ver .ai/docs/planificador_contenido.md § Borradores de Crear con IA.
"""
import io
import json
import logging
import uuid
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import DatabaseError, transaction
from django.utils import timezone

from . import crear_con_ia

logger = logging.getLogger(__name__)

DIR_BORRADORES = 'crear_ia'
MAX_IMAGENES = 12
MAX_DATOS = 60000
DIAS_INACTIVO = 30
LIMITE_LISTA = 24
LOTE_LIMPIEZA = 50
LADO_MINIATURA = 360
VISTAS = ('crear', 'arte', 'redes')
TEXTO_SIN_TABLA = 'Los borradores todavía no están activos. Avisa al administrador de la plataforma.'
TEXTO_GRANDE = 'El borrador es demasiado grande para guardarlo.'
TEXTO_NO_ENCONTRADO = 'No encontramos ese borrador.'
TEXTO_SIN_TITULO = 'Post sin título'


def _modelo():
    from .models import BorradorCrearIA
    return BorradorCrearIA


def _activos(usuario):
    return _modelo().objects.filter(usuario=usuario, status=True, pieza__isnull=True)


def _leer_lista(consulta):
    """La consulta como lista; si la tabla todavía no existe (antes de la migración) devuelve [] sin romper la
    transacción de la petición."""
    try:
        with transaction.atomic():
            return list(consulta)
    except DatabaseError:
        logger.warning('Borradores de Crear con IA: no se pudo leer la tabla (¿falta la migración?)')
        return []


def buscar(usuario, borrador_id):
    """El borrador activo de `usuario` con ese id, o None (de otra persona, enviado, dado de baja o id inválido)."""
    if not str(borrador_id or '').isdigit():
        return None
    encontrados = _leer_lista(_activos(usuario).filter(pk=int(borrador_id))[:1])
    return encontrados[0] if encontrados else None


def _ruta_propia(usuario, ruta):
    ruta = str(ruta or '')
    return ruta.startswith(f'{DIR_BORRADORES}/u{usuario.pk}/') and '..' not in ruta


def _leer(ruta):
    try:
        with default_storage.open(ruta, 'rb') as archivo:
            return archivo.read()
    except (OSError, ValueError):
        return None


def variante_guardada(usuario, token):
    """La imagen de un borrador activo de `usuario` con ese token ({token, ruta, tipo, medidas, video}) y la vuelve a
    poner como variante en el estado compartido; None si no está."""
    for borrador in _leer_lista(_activos(usuario).order_by('-fecha_actividad')[:LIMITE_LISTA]):
        for imagen in borrador.imagenes or []:
            if isinstance(imagen, dict) and imagen.get('token') == token and _ruta_propia(usuario, imagen.get('ruta')):
                jpeg = _leer(imagen['ruta'])
                if not jpeg:
                    return None
                crear_con_ia.recordar_variante(usuario, token, jpeg, imagen.get('tipo') or 'publicacion',
                                               imagen.get('medidas') or (), _video_valido(imagen.get('video')))
                return {**imagen, 'jpeg': jpeg}
    return None


def imagen_guardada(usuario, token):
    """JPEG (bytes) de la imagen de un borrador de `usuario` con ese token, o None."""
    guardada = variante_guardada(usuario, token)
    return guardada['jpeg'] if guardada else None


def _video_valido(ruta):
    ruta = str(ruta or '')
    return ruta if ruta.startswith(crear_con_ia.DIR_VIDEOS_BASE + '/') and '..' not in ruta else ''


def _tokens(crudo):
    try:
        lista = json.loads(crudo or '[]')
    except ValueError:
        return []
    salida = []
    for token in (lista if isinstance(lista, list) else []):
        if isinstance(token, str) and crear_con_ia.RE_TOKEN.match(token) and token not in salida:
            salida.append(token)
    return salida[:MAX_IMAGENES]


def _datos(crudo):
    if len(crudo or '') > MAX_DATOS:
        raise ValueError(TEXTO_GRANDE)
    try:
        datos = json.loads(crudo or '{}')
    except ValueError:
        datos = {}
    if not isinstance(datos, dict):
        datos = {}
    if datos.get('vista') not in VISTAS:
        datos['vista'] = 'crear'
    return datos


def _titulo(datos):
    campos = datos.get('campos') if isinstance(datos.get('campos'), dict) else {}
    titulo = str(campos.get('titulo_arte') or datos.get('idea') or '').strip()
    return ' '.join(titulo.split())[:120]


def _miniatura(jpeg):
    from PIL import Image
    imagen = Image.open(io.BytesIO(jpeg))
    imagen.thumbnail((LADO_MINIATURA, LADO_MINIATURA))
    salida = io.BytesIO()
    imagen.convert('RGB').save(salida, 'JPEG', quality=82)
    return ContentFile(salida.getvalue(), name='miniatura.jpg')


def _guardar_imagen(usuario, token, jpeg, ahora):
    ruta = f'{DIR_BORRADORES}/u{usuario.pk}/{ahora:%Y}/{ahora:%m}/{uuid.uuid4().hex}.jpg'
    return default_storage.save(ruta, ContentFile(jpeg))


def _borrar_al_confirmar(rutas):
    rutas = [r for r in rutas if r]
    if not rutas:
        return

    def borrar():
        for ruta in rutas:
            try:
                default_storage.delete(ruta)
            except OSError:
                logger.warning('Borradores de Crear con IA: no se pudo borrar un archivo')
    transaction.on_commit(borrar)


def guardar(usuario, borrador_id, datos_crudo, tokens_crudo, elegido, ahora=None):
    """Crea o actualiza el borrador de `usuario` con el estado de la pantalla y pasa a disco las imágenes nuevas.
    Devuelve el borrador. Lanza `ValueError` si el borrador no es suyo o el estado es demasiado grande."""
    ahora = ahora or timezone.now()
    modelo = _modelo()
    datos = _datos(datos_crudo)
    tokens = _tokens(tokens_crudo)
    try:
        with transaction.atomic():
            if borrador_id:
                borrador = buscar(usuario, borrador_id)
                if borrador is None:
                    raise ValueError(TEXTO_NO_ENCONTRADO)
                borrador = modelo.objects.select_for_update().get(pk=borrador.pk)
            else:
                from crm import equipos_marca as eq
                perfil, _rol = eq.marca_del_usuario(usuario)
                borrador = modelo(usuario=usuario, perfil=perfil)
            previas = {i.get('token'): i for i in (borrador.imagenes or []) if isinstance(i, dict)}
            imagenes, nuevas = [], []
            for token in tokens:
                if token in previas and _ruta_propia(usuario, previas[token].get('ruta')):
                    imagenes.append(previas[token])
                    continue
                jpeg = crear_con_ia.imagen_pendiente(usuario, token)
                if not jpeg:
                    continue
                ruta = _guardar_imagen(usuario, token, jpeg, ahora)
                nuevas.append(ruta)
                imagenes.append({'token': token, 'ruta': ruta, 'tipo': crear_con_ia._tipo_pasos(datos.get('tipo')),
                                 'video': crear_con_ia.video_de_variante(usuario, token)})
            quedan = {i['token'] for i in imagenes}
            sobrantes = [i.get('ruta') for t, i in previas.items() if t not in quedan and _ruta_propia(usuario, i.get('ruta'))]
            elegido = elegido if elegido in quedan else (imagenes[0]['token'] if imagenes else '')
            cambio_miniatura = elegido and (borrador.datos or {}).get('elegido') != elegido or (elegido and not borrador.miniatura)
            datos['elegido'] = elegido
            borrador.tipo = crear_con_ia._tipo_pasos(datos.get('tipo'))
            borrador.titulo = _titulo(datos)
            borrador.datos = datos
            borrador.imagenes = imagenes
            borrador.fecha_actividad = ahora
            if cambio_miniatura:
                jpeg = next((_leer(i['ruta']) for i in imagenes if i['token'] == elegido), None)
                if jpeg:
                    anterior = borrador.miniatura.name if borrador.miniatura else ''
                    borrador.miniatura.save('miniatura.jpg', _miniatura(jpeg), save=False)
                    sobrantes.append(anterior)
            borrador.save()
            _borrar_al_confirmar(sobrantes)
    except DatabaseError:
        logger.warning('Borradores de Crear con IA: no se pudo guardar (¿falta la migración?)')
        raise ValueError(TEXTO_SIN_TABLA) from None
    return borrador


def para_reabrir(usuario, borrador):
    """Lo que necesita la pantalla para volver al borrador: el estado guardado y las imágenes con su token (otra vez
    disponibles en el estado compartido) y la dirección para verlas."""
    from urllib.parse import urlencode
    from .funciones_crear_ia import URL_CREAR
    imagenes = []
    for imagen in borrador.imagenes or []:
        if not isinstance(imagen, dict) or not _ruta_propia(usuario, imagen.get('ruta')):
            continue
        jpeg = _leer(imagen['ruta'])
        if not jpeg:
            continue
        video = _video_valido(imagen.get('video'))
        crear_con_ia.recordar_variante(usuario, imagen['token'], jpeg, imagen.get('tipo') or 'publicacion', (), video)
        imagenes.append({'token': imagen['token'], 'url': f'{URL_CREAR}?{urlencode({"ia_imagen": imagen["token"]})}',
                         'propia': bool(video), 'video': default_storage.url(video) if video else ''})
    return {'id': borrador.pk, 'datos': borrador.datos or {}, 'imagenes': imagenes}


def lista(usuario):
    """Los borradores sin enviar de `usuario` para Mis posts, del más reciente al más viejo."""
    borradores = _leer_lista(_activos(usuario).order_by('-fecha_actividad')[:LIMITE_LISTA])
    from .funciones_crear_ia import URL_CREAR
    return [{'id': b.pk, 'titulo': b.titulo or TEXTO_SIN_TITULO, 'tipo': b.get_tipo_display(),
             'miniatura': b.miniatura.url if b.miniatura else '', 'fecha': b.fecha_actividad,
             'url': f'{URL_CREAR}?borrador={b.pk}'} for b in borradores]


def _archivos(borrador):
    rutas = [i.get('ruta') for i in (borrador.imagenes or []) if isinstance(i, dict)
             and _ruta_propia(borrador.usuario, i.get('ruta'))]
    if borrador.miniatura:
        rutas.append(borrador.miniatura.name)
    return rutas


def eliminar(usuario, borrador):
    """Baja lógica del borrador y, al confirmar, borra sus imágenes y su miniatura."""
    with transaction.atomic():
        rutas = _archivos(borrador)
        borrador.status = False
        borrador.imagenes = []
        borrador.miniatura = None
        borrador.save()
        _borrar_al_confirmar(rutas)


def enlazar_pieza(usuario, borrador_id, pieza):
    """Al enviar a publicación: el borrador queda unido a la pieza (sale de la lista) y borra sus imágenes, porque la
    pieza ya guardó su propia imagen base. Si no hay borrador o no es suyo, no hace nada."""
    borrador = buscar(usuario, borrador_id)
    if borrador is None:
        return None
    with transaction.atomic():
        rutas = [i.get('ruta') for i in (borrador.imagenes or []) if isinstance(i, dict)
                 and _ruta_propia(usuario, i.get('ruta'))]
        borrador.pieza = pieza
        borrador.imagenes = []
        borrador.fecha_actividad = timezone.now()
        borrador.save()
        _borrar_al_confirmar(rutas)
    return borrador


def datos_de_pieza(pieza):
    """Los datos del último borrador unido a `pieza` (el que se envió), o None. Sirve para reabrir piezas enviadas antes
    de que la pieza guardara su idea y sus hashtags."""
    try:
        with transaction.atomic():
            datos = (_modelo().objects.filter(pieza=pieza)
                     .order_by('-id').values_list('datos', flat=True).first())
    except DatabaseError:
        logger.warning('Borradores de Crear con IA: no se pudo leer la tabla')
        return None
    return datos if isinstance(datos, dict) else None


def limpiar_vencidos(ahora=None, lote=LOTE_LIMPIEZA):
    """Da de baja los borradores sin enviar y sin actividad en DIAS_INACTIVO días y borra sus archivos. Devuelve cuántos."""
    ahora = ahora or timezone.now()
    vencidos = _leer_lista(_modelo().objects.filter(status=True, pieza__isnull=True,
                                                     fecha_actividad__lt=ahora - timedelta(days=DIAS_INACTIVO))
                           .select_related('usuario')[:lote])
    for borrador in vencidos:
        eliminar(borrador.usuario, borrador)
    return len(vencidos)
