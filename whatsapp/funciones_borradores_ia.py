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

- Generaciones en segundo plano (pedido del dueño 2026-12-10): `con_borrador` asegura un borrador antes de pedir un
  clip de video (lo crea en el servidor si la pantalla todavía no tenía) y anota la tarea en él; `unir_video` (lo llama
  `cambio_video_ia._cerrar`, sea el navegador o el cron quien termine) pone el clip en el borrador: imagen en disco,
  token en la tira, el reel o el video elegido, la tarea en blanco y el consumo; si falló, deja `aviso_generacion`.
  Cada resultado queda en `resultados_ia` (de la tarea) y `guardar` lo vuelve a aplicar si una pantalla vieja manda la
  tarea todavía abierta, así el clip no se pierde.
- Fotos del producto y música: la pantalla manda en `datos['referencias']` las fotos del producto (sus tokens también
  van en `tokens`, así pasan a disco como las demás imágenes) y la música elegida; `guardar` copia en
  `musicas_guardadas` la ruta de cada música (el archivo ya está en disco, en `planificador/musica_crear/`) y
  `musica_guardada` la vuelve a poner en el estado compartido cuando su token vence. `para_reabrir` devuelve la
  dirección de cada música para la pantalla.

Solo el dueño del borrador lo lee o lo cambia. Si la tabla aún no existe (antes de la migración), las lecturas devuelven
vacío y el guardado avisa. Ver .ai/docs/planificador_contenido.md § Borradores de Crear con IA.
"""
import hashlib
import io
import json
import logging
import secrets
import uuid
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import DatabaseError, transaction

from crm import marcas
from django.utils import timezone

from . import crear_con_ia

logger = logging.getLogger(__name__)

DIR_BORRADORES = 'crear_ia'
MAX_IMAGENES = 24
MAX_RESULTADOS = 10
MAX_VISTAS_ANGULOS = 12
MAX_DATOS = 60000
DIAS_INACTIVO = 30
LIMITE_LISTA = 24
LOTE_LIMPIEZA = 50
LADO_MINIATURA = 360
VISTAS = ('crear', 'arte', 'redes', 'angulos', 'editar')
TEXTO_SIN_TABLA = 'Los borradores todavía no están activos. Avisa al administrador de la plataforma.'
TEXTO_GRANDE = 'El borrador es demasiado grande para guardarlo.'
TEXTO_NO_ENCONTRADO = 'No encontramos ese borrador.'
TEXTO_SIN_TITULO = 'Post sin título'
TEXTO_COPIA = ' (copia)'
TEXTO_SIN_ORIGEN = 'No encontramos ese post para duplicarlo.'
NOMBRE_TIPO_PROPIO = {'carrusel': 'Carrusel', 'reel': 'Reel'}


def _modelo():
    from .models import BorradorCrearIA
    return BorradorCrearIA


def _activos(usuario, marca=None, buscar=''):
    """Borradores sin enviar de `usuario`; con `marca`, solo los de esa marca (los que no guardaron marca cuentan como
    de la marca por defecto) y con `buscar`, solo los que lo tienen en el título."""
    consulta = _modelo().objects.filter(usuario=usuario, status=True, pieza__isnull=True)
    return marcas.filtrar_por_marca(consulta, marca).filter(titulo__icontains=buscar) if buscar else \
        marcas.filtrar_por_marca(consulta, marca)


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
    propio = ' '.join(str(datos.get('titulo_borrador') or '').split())
    if propio:
        return propio[:120]
    campos = datos.get('campos') if isinstance(datos.get('campos'), dict) else {}
    titulo = str(campos.get('titulo_arte') or datos.get('idea') or '').strip()
    return ' '.join(titulo.split())[:120]


def _firma_arte(datos, elegido):
    """Huella de lo que se ve en el arte: la miniatura solo se vuelve a armar si cambia."""
    crudo = json.dumps([elegido, datos.get('tipo'), datos.get('campos'), datos.get('diseno')], sort_keys=True,
                       ensure_ascii=False, default=str)
    return hashlib.sha1(crudo.encode('utf-8')).hexdigest()


def _arte_de_miniatura(usuario, jpeg, datos):
    """El arte con sus textos, como se ve en el editor; si no se puede componer, la imagen sola."""
    campos = datos.get('campos') if isinstance(datos.get('campos'), dict) else {}
    diseno = datos.get('diseno') if isinstance(datos.get('diseno'), dict) else {}
    try:
        arte, _info = crear_con_ia.componer_arte(usuario, jpeg, crear_con_ia.textos_arte(campos), diseno,
                                                 datos.get('tipo') or 'publicacion', vista=True)
        return arte
    except Exception:
        logger.warning('Borradores de Crear con IA: no se pudo componer la miniatura; va la imagen sola')
        return jpeg


def arte_completo(usuario, borrador):
    """JPEG (bytes) del arte del borrador a escala completa, con sus textos, para verlo en grande en Mis posts; None si no
    tiene imagen. Compone de nuevo (no llama a la IA)."""
    datos = borrador.datos or {}
    for imagen in borrador.imagenes or []:
        if isinstance(imagen, dict) and imagen.get('token') == datos.get('elegido') and _ruta_propia(usuario, imagen.get('ruta')):
            jpeg = _leer(imagen['ruta'])
            if not jpeg:
                return None
            campos = datos.get('campos') if isinstance(datos.get('campos'), dict) else {}
            diseno = datos.get('diseno') if isinstance(datos.get('diseno'), dict) else {}
            try:
                return crear_con_ia.componer_arte(usuario, jpeg, crear_con_ia.textos_arte(campos), diseno,
                                                  datos.get('tipo') or 'publicacion')[0]
            except Exception:
                logger.warning('Borradores de Crear con IA: no se pudo componer el arte completo; va la imagen sola')
                return jpeg
    return None


def _galeria(borrador):
    """Lo que Fancybox abre desde Mis posts: el video del borrador o su arte completo (`?borrador_arte=`)."""
    from .funciones_crear_ia import URL_CREAR
    datos = borrador.datos or {}
    for imagen in borrador.imagenes or []:
        if isinstance(imagen, dict) and imagen.get('token') == datos.get('elegido'):
            video = _video_valido(imagen.get('video'))
            if video:
                return [{'url': default_storage.url(video), 'video': True}]
            return [{'url': f'{URL_CREAR}?borrador_arte={borrador.pk}', 'video': False}]
    return []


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
                perfil, _rol = marcas.marca_activa(usuario)
                borrador = modelo(usuario=usuario, perfil=perfil)
            if borrador.perfil_id:
                borrador.marca = marcas.marca_de(borrador.perfil)
            previos = borrador.datos or {}
            resultados = previos.get('resultados_ia') if isinstance(previos.get('resultados_ia'), dict) else {}
            for resultado in resultados.values():
                token, elegir = _aplicar_resultado(datos, resultado)
                if token and token not in tokens:
                    tokens.append(token)
                if token and elegir:
                    elegido = token
            if resultados:
                datos['resultados_ia'] = resultados
            datos['musicas_guardadas'] = _musicas(usuario, datos, previos)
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
            from . import consumos_crear_ia
            datos['consumos'] = consumos_crear_ia.unir((borrador.datos or {}).get('consumos'),
                                                       consumos_crear_ia.validos(usuario, datos.get('consumos')))
            if (borrador.datos or {}).get('titulo_borrador') and not datos.get('titulo_borrador'):
                datos['titulo_borrador'] = borrador.datos['titulo_borrador']
            if (borrador.datos or {}).get('angulos') and not datos.get('angulos'):
                datos['angulos'] = borrador.datos['angulos']
            for conservada in ('edicion', 'edicion_versiones'):
                if (borrador.datos or {}).get(conservada) and not datos.get(conservada):
                    datos[conservada] = borrador.datos[conservada]
            firma = _firma_arte(datos, elegido) if elegido else ''
            cambio_miniatura = bool(elegido) and ((borrador.datos or {}).get('firma_miniatura') != firma
                                                  or not borrador.miniatura)
            datos['firma_miniatura'] = firma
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
                    borrador.miniatura.save('miniatura.jpg', _miniatura(_arte_de_miniatura(usuario, jpeg, datos)),
                                            save=False)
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
    musicas = {}
    for token, guardada in ((borrador.datos or {}).get('musicas_guardadas') or {}).items():
        if _musica_valida(guardada) and default_storage.exists(guardada['ruta']):
            _recordar_musica(usuario, token, guardada)
            musicas[token] = {'url': default_storage.url(guardada['ruta']), 'nombre': guardada.get('nombre') or '',
                              'segundos': guardada.get('segundos') or 0}
    return {'id': borrador.pk, 'datos': borrador.datos or {}, 'imagenes': imagenes, 'musicas': musicas}


def cuantos(usuario, marca=None, buscar=''):
    """Cuántos borradores sin enviar tiene `usuario` (un COUNT); 0 si la tabla todavía no existe."""
    try:
        with transaction.atomic():
            return _activos(usuario, marca, buscar).count()
    except DatabaseError:
        logger.warning('Borradores de Crear con IA: no se pudo contar la tabla (¿falta la migración?)')
        return 0


def lista(usuario, desde=0, hasta=LIMITE_LISTA, marca=None, buscar=''):
    """Los borradores sin enviar de `usuario` para Mis posts, del último creado al primero (decisión del dueño,
    10-dic-2026): los de `desde` a `hasta` (la página que se ve), con la marca con que se crearon."""
    borradores = _leer_lista(_activos(usuario, marca, buscar).select_related('marca').order_by('-id')[desde:hasta])
    from .funciones_crear_ia import URL_CREAR
    return [{'id': b.pk, 'titulo': b.titulo or TEXTO_SIN_TITULO,
             'tipo': NOMBRE_TIPO_PROPIO.get((b.datos or {}).get('tipo')) or b.get_tipo_display(),
             'clave_tipo': (b.datos or {}).get('tipo') or b.tipo,
             'miniatura': b.miniatura.url if b.miniatura else '', 'galeria': _galeria(b) if b.miniatura else [],
             'video_editable': any(g.get('video') for g in (_galeria(b) if b.miniatura else [])),
             'fecha': b.fecha_actividad,
             'consumos': (b.datos or {}).get('consumos') or [], 'url': f'{URL_CREAR}?borrador={b.pk}',
             'marca': b.marca if b.marca_id and b.marca.status else None}
            for b in borradores]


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


def _copiar_video(ruta, ahora):
    """Copia un video base a una ruta nueva (cada borrador con sus propios archivos), o '' si no hay o no se lee."""
    from os.path import splitext
    ruta = _video_valido(ruta)
    if not ruta:
        return ''
    contenido = _leer(ruta)
    if not contenido:
        return ''
    extension = splitext(ruta)[1].lower() or '.mp4'
    destino = f'{crear_con_ia.DIR_VIDEOS_BASE}/{ahora:%Y}/{ahora:%m}/{uuid.uuid4().hex}{extension}'
    return default_storage.save(destino, ContentFile(contenido))


def _origen_de_pieza(usuario, pieza_id):
    """(datos, [(jpeg, propia, video)]) para duplicar una pieza hecha con IA que `usuario` ve: los datos del borrador
    que la envió (o los guardados en la pieza) y su imagen base sin texto."""
    from whatsapp import planificador
    pieza = planificador.buscar(usuario, pieza_id) if pieza_id else None
    if pieza is None or not getattr(pieza, 'generado_con_ia', False):
        raise ValueError(TEXTO_SIN_ORIGEN)
    arte = (pieza.datos_ia or {}).get('arte') or {}
    datos = dict(datos_de_pieza(pieza) or {})
    crear = (pieza.datos_ia or {}).get('crear') if isinstance((pieza.datos_ia or {}).get('crear'), dict) else {}
    datos.update({clave: valor for clave, valor in crear.items() if valor})
    campos = {campo: arte.get(campo) or '' for campo in ('titulo_arte', 'subtitulo', 'boton', 'precio', 'escena')}
    datos.setdefault('campos', campos)
    if arte.get('diseno'):
        datos['diseno'] = arte['diseno']
    datos['tipo'] = pieza.tipo if pieza.tipo in NOMBRE_TIPO_PROPIO else crear_con_ia._tipo_pasos(pieza.tipo)
    datos.setdefault('titulo_borrador', pieza.titulo or '')
    base = crear_con_ia.base_de_pieza(pieza)
    video = str(arte.get('video_base') or '')
    return datos, ([(base, False, video)] if base else [])


def _origen_de_borrador(usuario, borrador_id):
    borrador = buscar(usuario, borrador_id)
    if borrador is None:
        raise ValueError(TEXTO_SIN_ORIGEN)
    propias = {i.get('token'): bool(i.get('propia')) for i in (borrador.datos or {}).get('imagenes') or []
               if isinstance(i, dict)}
    imagenes = []
    for imagen in borrador.imagenes or []:
        if isinstance(imagen, dict) and _ruta_propia(usuario, imagen.get('ruta')):
            jpeg = _leer(imagen['ruta'])
            if jpeg:
                imagenes.append((jpeg, propias.get(imagen.get('token'), False), imagen.get('video') or '',
                                 imagen.get('token'), imagen.get('tipo')))
    datos = dict(borrador.datos or {})
    datos.setdefault('titulo_borrador', borrador.titulo or '')
    return datos, imagenes


def duplicar(usuario, borrador_id='', pieza_id='', ahora=None):
    """«Duplicar como nuevo» en Mis posts: un borrador nuevo de `usuario` con la imagen o el video base, las variantes,
    el diseño, los textos, el copy, los hashtags, el copy por red y la idea del original (un borrador suyo o una pieza
    hecha con IA que ve). Copia cada archivo a una ruta nueva, no llama a la IA y empieza sin consumos; redes y fecha
    se eligen de nuevo. Devuelve el borrador nuevo."""
    ahora = ahora or timezone.now()
    if borrador_id:
        datos, imagenes = _origen_de_borrador(usuario, borrador_id)
    else:
        datos, imagenes = _origen_de_pieza(usuario, pieza_id)
    titulo = ' '.join(str(datos.get('titulo_borrador') or _titulo(datos) or TEXTO_SIN_TITULO).split())
    titulo = titulo if titulo.endswith(TEXTO_COPIA.strip()) else titulo[:120 - len(TEXTO_COPIA)] + TEXTO_COPIA
    tipo = crear_con_ia._tipo_pasos(datos.get('tipo'))
    nuevos, de_pantalla, cambios = [], [], {}
    try:
        with transaction.atomic():
            from crm import marcas
            perfil, _rol = marcas.marca_activa(usuario)
            for orden, imagen in enumerate(imagenes):
                jpeg, propia, video = imagen[0], imagen[1], imagen[2]
                anterior = imagen[3] if len(imagen) > 3 else ''
                token = secrets.token_urlsafe(18)
                ruta = _guardar_imagen(usuario, token, jpeg, ahora)
                copia_video = _copiar_video(video, ahora)
                nuevos.append({'token': token, 'ruta': ruta, 'tipo': (imagen[4] if len(imagen) > 4 else '') or tipo,
                               'video': copia_video})
                de_pantalla.append({'token': token, 'propia': bool(propia)})
                cambios[anterior or f'_origen_{orden}'] = token
            elegido_viejo = datos.get('elegido') or ''
            elegido = cambios.get(elegido_viejo) or (nuevos[0]['token'] if nuevos else '')
            horizontales = {formato: cambios[token] for formato, token in (datos.get('horizontales') or {}).items()
                            if isinstance(token, str) and token in cambios}
            limpio = {**datos, 'titulo_borrador': titulo, 'imagenes': de_pantalla, 'elegido': elegido,
                      'horizontales': horizontales, 'horizontal_de': cambios.get(datos.get('horizontal_de') or '', ''),
                      'cuentas': [], 'formatos': {}, 'fecha': '', 'hasta': '', 'consumos': [], 'video_ia': None,
                      'calidad': False, 'firma_miniatura': _firma_arte({**datos, 'tipo': tipo}, elegido) if elegido else '',
                      'vista': 'arte' if elegido else 'crear',
                      'tipo': datos.get('tipo') if datos.get('tipo') in NOMBRE_TIPO_PROPIO else tipo}
            from .crear_ia_carrusel_reel import cambiar_tokens
            cambiar_tokens(limpio, cambios)
            limpio.pop('resultados_ia', None)
            limpio.pop('aviso_generacion', None)
            referencias = limpio.get('referencias') if isinstance(limpio.get('referencias'), dict) else {}
            for producto in (referencias.get('productos') or {}).values():
                if isinstance(producto, dict) and isinstance(producto.get('tokens'), list):
                    producto['tokens'] = [cambios[t] for t in producto['tokens'] if t in cambios]
            if limpio['tipo'] in NOMBRE_TIPO_PROPIO:
                limpio['vista'] = 'crear'
            borrador = _modelo()(usuario=usuario, perfil=perfil, tipo=tipo, titulo=titulo, datos=limpio,
                                 imagenes=nuevos, fecha_actividad=ahora)
            if elegido:
                jpeg = next(i[0] for i, n in zip(imagenes, nuevos) if n['token'] == elegido)
                borrador.miniatura.save('miniatura.jpg', _miniatura(_arte_de_miniatura(usuario, jpeg, limpio)), save=False)
            borrador.save()
    except DatabaseError:
        logger.warning('Borradores de Crear con IA: no se pudo duplicar (¿falta la migración?)')
        raise ValueError(TEXTO_SIN_TABLA) from None
    return borrador


def _musica_valida(guardada):
    from .musica_crear_ia import DIR_MUSICA
    ruta = str((guardada or {}).get('ruta') or '') if isinstance(guardada, dict) else ''
    return ruta.startswith(DIR_MUSICA + '/') and '..' not in ruta


def _recordar_musica(usuario, token, guardada):
    from . import estado_compartido
    from .musica_crear_ia import TTL_MUSICA, _llave
    estado_compartido.set(_llave(usuario, token), {'token': token, 'ruta': guardada['ruta'],
                                                   'nombre': guardada.get('nombre') or '',
                                                   'segundos': guardada.get('segundos') or 0,
                                                   'origen': guardada.get('origen') or ''}, ttl=TTL_MUSICA)


def _musicas(usuario, datos, previos):
    """{token: {ruta, nombre, segundos, origen}} de las músicas que la pantalla tiene elegidas en `datos['referencias']`:
    del estado compartido o, si el token venció, de lo que el borrador ya tenía guardado."""
    from . import musica_crear_ia
    referencias = datos.get('referencias') if isinstance(datos.get('referencias'), dict) else {}
    anteriores = previos.get('musicas_guardadas') if isinstance(previos.get('musicas_guardadas'), dict) else {}
    salida = {}
    for musica in (referencias.get('musicas') or {}).values() if isinstance(referencias.get('musicas'), dict) else ():
        token = musica.get('token') if isinstance(musica, dict) else None
        if not isinstance(token, str) or not crear_con_ia.RE_TOKEN.match(token) or token in salida:
            continue
        guardada = musica_crear_ia.buscar(usuario, token) or anteriores.get(token)
        if _musica_valida(guardada):
            salida[token] = {c: guardada.get(c) for c in ('ruta', 'nombre', 'segundos', 'origen')}
    return salida


def musica_guardada(usuario, token):
    """La música de un borrador activo de `usuario` con ese token ({token, ruta, nombre, segundos, origen}) y la vuelve
    a poner en el estado compartido; None si no está."""
    for borrador in _leer_lista(_activos(usuario).order_by('-fecha_actividad')[:LIMITE_LISTA]):
        guardada = ((borrador.datos or {}).get('musicas_guardadas') or {}).get(token)
        if _musica_valida(guardada):
            _recordar_musica(usuario, token, guardada)
            return {**guardada, 'token': token}
    return None


def asegurar(usuario, borrador_id, tipo):
    """El borrador activo `borrador_id` de `usuario` o, si no tiene (o ya no es suyo), uno nuevo del `tipo` de la
    pantalla, para que una generación en segundo plano tenga dónde quedar. None si la tabla todavía no existe."""
    borrador = buscar(usuario, borrador_id) if borrador_id else None
    if borrador is not None:
        return borrador
    from crm import marcas
    perfil, _rol = marcas.marca_activa(usuario)
    tipo = str(tipo or '')[:20]
    try:
        with transaction.atomic():
            return _modelo().objects.create(usuario=usuario, perfil=perfil, tipo=crear_con_ia._tipo_pasos(tipo),
                                            datos={'tipo': tipo or 'publicacion', 'vista': 'crear'},
                                            fecha_actividad=timezone.now())
    except DatabaseError:
        logger.warning('Borradores de Crear con IA: no se pudo crear el borrador de una generación')
        return None


def _lugar_tarea(datos, destino):
    """(dict, clave) donde la pantalla guarda la tarea de ese destino dentro de `datos`."""
    if destino == 'video_ia':
        return datos, 'video_ia'
    if destino == 'angulos':
        return datos, 'angulos_tarea'
    if destino == 'edicion':
        return datos, 'edicion_tarea'
    if destino == 'efecto':
        return datos, 'efecto_tarea'
    campo = 'reel' if destino == 'reel' else 'generar_video'
    if not isinstance(datos.get(campo), dict):
        datos[campo] = {}
    return datos[campo], 'tarea'


def anotar_tarea(usuario, borrador, destino, tarea):
    """Anota en el borrador la tarea recién pedida ({id, segundos}), así reabrirlo la retoma aunque la pantalla se
    cierre antes de guardar."""
    if borrador is None:
        return
    with transaction.atomic():
        borrador = _modelo().objects.select_for_update().get(pk=borrador.pk)
        datos = dict(borrador.datos or {})
        lugar, clave = _lugar_tarea(datos, destino)
        lugar[clave] = {'id': str(tarea['id']), 'segundos': tarea.get('segundos') or 0}
        if destino == 'reel' and not lugar.get('modo'):
            lugar['modo'] = 'ia'
        borrador.datos = datos
        borrador.fecha_actividad = timezone.now()
        borrador.save()


def cerrar_efecto(usuario, borrador_id, id_tarea):
    """Quita de `datos['efecto_tarea']` la tarea de «Efecto con IA» `id_tarea` (ya aplicada por la pantalla o ya puesta como versión)."""
    borrador = buscar(usuario, borrador_id) if borrador_id else None
    if borrador is None:
        return
    with transaction.atomic():
        borrador = _modelo().objects.select_for_update().get(pk=borrador.pk)
        datos = dict(borrador.datos or {})
        if isinstance(datos.get('efecto_tarea'), dict) and datos['efecto_tarea'].get('id') == str(id_tarea):
            datos['efecto_tarea'] = None
            borrador.datos = datos
            borrador.save(update_fields=['datos'])


def con_borrador(usuario, borrador_id, tipo, destino, lanzar):
    """Asegura el borrador (`asegurar`), pide la generación con `lanzar(id del borrador)` y anota la tarea en él, todo
    en una transacción: si el pedido falla, el borrador recién creado no queda. Devuelve (resultado, id del borrador)."""
    with transaction.atomic():
        borrador = asegurar(usuario, borrador_id, tipo)
        resultado = lanzar(borrador.pk if borrador is not None else None)
        anotar_tarea(usuario, borrador, destino, resultado)
    return resultado, (borrador.pk if borrador is not None else None)


def _aplicar_resultado(datos, resultado):
    """Pone en `datos` el resultado de una tarea solo si la pantalla todavía la tiene abierta: la tarea en blanco y, si
    terminó bien, el clip en su lugar (la tira; en el Video, además, como elegido; en el Reel, como su video); si falló,
    el aviso. Devuelve (token del clip o '', True si el clip pasa a ser el elegido)."""
    from . import cambio_video_ia
    if not isinstance(resultado, dict):
        return '', False
    destino = resultado.get('destino')
    lugar, clave = _lugar_tarea(datos, destino)
    abierta = lugar.get(clave) if isinstance(lugar.get(clave), dict) else {}
    if str(abierta.get('id') or '') != str(resultado.get('id') or ''):
        return '', False
    lugar[clave] = None
    token = resultado.get('token') or ''
    if resultado.get('estado') != cambio_video_ia.LISTO or not token:
        datos['aviso_generacion'] = resultado.get('motivo') or cambio_video_ia.TEXTO_FALLO
        return '', False
    if destino == 'reel':
        lugar['video'] = token
        lugar['modo'] = 'ia'
        return token, False
    imagenes = datos.get('imagenes') if isinstance(datos.get('imagenes'), list) else []
    if not any(isinstance(i, dict) and i.get('token') == token for i in imagenes):
        imagenes.append({'token': token, 'propia': True})
    datos['imagenes'] = imagenes
    if destino == 'generar_video':
        datos['vista'] = 'arte'
        return token, True
    return token, False


def unir_video(usuario, cambio, ahora=None):
    """Pone en el borrador de la tarea `cambio` (ya cerrada) su resultado: el clip pasa a disco como las demás imágenes
    (primer cuadro en `crear_ia/`, el MP4 queda en `planificador/video_base/`), su token entra en la tira, el reel o el
    elegido, y su consumo en `consumos`; si falló, queda `aviso_generacion`. Guarda el resultado en `resultados_ia`.
    Devuelve el borrador o None (sin borrador, de otra persona o ya enviado)."""
    from . import cambio_video_ia, consumos_crear_ia
    borrador = buscar(usuario, cambio.get('borrador')) if cambio.get('borrador') else None
    if borrador is None:
        return None
    ahora = ahora or timezone.now()
    resultado = {c: cambio.get(c) for c in ('id', 'destino', 'estado', 'token', 'motivo')}
    with transaction.atomic():
        borrador = _modelo().objects.select_for_update().get(pk=borrador.pk)
        datos = dict(borrador.datos or {})
        token, elegir = _aplicar_resultado(datos, resultado)
        imagenes = list(borrador.imagenes or [])
        if token and not any(isinstance(i, dict) and i.get('token') == token for i in imagenes):
            jpeg = crear_con_ia.imagen_pendiente(usuario, token)
            if jpeg:
                imagenes.append({'token': token, 'ruta': _guardar_imagen(usuario, token, jpeg, ahora), 'tipo': 'video',
                                 'video': _video_valido(cambio.get('video'))})
        if token and elegir:
            datos['elegido'] = token
        resultados = dict(datos.get('resultados_ia') or {})
        resultados[str(resultado['id'])] = resultado
        datos['resultados_ia'] = dict(list(resultados.items())[-MAX_RESULTADOS:])
        datos['consumos'] = consumos_crear_ia.unir(datos.get('consumos'), cambio.get('consumos'))
        borrador.datos = datos
        borrador.imagenes = imagenes
        borrador.fecha_actividad = ahora
        if token and elegir and not borrador.miniatura:
            jpeg = next((_leer(i['ruta']) for i in imagenes if i.get('token') == token), None)
            if jpeg:
                borrador.miniatura.save('miniatura.jpg', _miniatura(jpeg), save=False)
        borrador.save()
    if resultado['estado'] == cambio_video_ia.LISTO and not token:
        logger.info('Crear con IA: el clip %s terminó pero su borrador ya no lo esperaba', resultado['id'])
    return borrador


def unir_angulos(usuario, tarea, ahora=None):
    """Pone en el borrador de la tarea de «Ángulos del producto» (ya cerrada) sus vistas listas: pasan a disco como las
    demás imágenes (primera como elegida y miniatura si no había), quedan anotadas en `datos['angulos']` con su etiqueta
    (o el aviso de las que fallaron) y su consumo entra en `consumos`. Devuelve el borrador o None (sin borrador, de otra
    persona o ya enviado)."""
    from . import consumos_crear_ia
    borrador = buscar(usuario, tarea.get('borrador')) if tarea.get('borrador') else None
    if borrador is None:
        return None
    ahora = ahora or timezone.now()
    with transaction.atomic():
        borrador = _modelo().objects.select_for_update().get(pk=borrador.pk)
        datos = dict(borrador.datos or {})
        imagenes = list(borrador.imagenes or [])
        vistas = []
        filas = []
        for vista in tarea.get('vistas') or []:
            filas.append({'n': vista['n'], 'etiqueta': vista['pose']['etiqueta'], 'estado': vista['estado'],
                          'token': vista.get('token') or '', 'message': vista.get('motivo') or ''})
            if vista.get('giro'):
                from .angulos_producto import SUFIJO_GIRO
                filas.append({'n': f'{vista["n"]}g', 'etiqueta': f'{vista["pose"]["etiqueta"]}{SUFIJO_GIRO}',
                              'estado': 'listo', 'token': vista['giro'], 'message': ''})
        for fila in filas:
            jpeg = crear_con_ia.imagen_pendiente(usuario, fila['token']) if fila['token'] else None
            if jpeg and not any(isinstance(i, dict) and i.get('token') == fila['token'] for i in imagenes):
                imagenes.append({'token': fila['token'], 'ruta': _guardar_imagen(usuario, fila['token'], jpeg, ahora),
                                 'tipo': 'publicacion', 'video': ''})
            vistas.append(fila)
        previas = (datos.get('angulos') or {}).get('vistas') or []
        datos['angulos'] = {'tarea': tarea['id'], 'nombre': tarea.get('nombre') or '',
                            'vistas': (previas + [v for v in vistas if v['token']])[-MAX_VISTAS_ANGULOS:],
                            'avisos': [v['message'] for v in vistas if v['message']][:1]}
        datos['angulos_tarea'] = None
        datos['vista'] = 'angulos'
        if not datos.get('titulo_borrador'):
            datos['titulo_borrador'] = (f'Ángulos de {tarea["nombre"]}' if tarea.get('nombre') else 'Ángulos del producto')[:120]
        primera = next((v['token'] for v in vistas if v['token']), '')
        if primera and not datos.get('elegido'):
            datos['elegido'] = primera
        datos['consumos'] = consumos_crear_ia.unir(datos.get('consumos'), tarea.get('consumos'))
        borrador.datos = datos
        borrador.titulo = _titulo(datos)
        borrador.imagenes = imagenes
        borrador.fecha_actividad = ahora
        if primera and not borrador.miniatura:
            jpeg = next((_leer(i['ruta']) for i in imagenes if i.get('token') == primera), None)
            if jpeg:
                borrador.miniatura.save('miniatura.jpg', _miniatura(jpeg), save=False)
        borrador.save()
    return borrador


MAX_VERSIONES_EDICION = 6


def guardar_edicion(usuario, borrador_id, edicion, titulo=''):
    """Guarda la edición (ya validada con `edicion_video.limpiar`) en `datos['edicion']` del borrador, con la pestaña «Editar
    video» como vista; crea el borrador (tipo video) si no hay. Devuelve el borrador o None si la tabla no existe."""
    borrador = asegurar(usuario, borrador_id, 'video')
    if borrador is None:
        return None
    with transaction.atomic():
        borrador = _modelo().objects.select_for_update().get(pk=borrador.pk)
        datos = dict(borrador.datos or {})
        datos['edicion'] = edicion
        datos['vista'] = 'editar'
        if titulo and not datos.get('titulo_borrador'):
            datos['titulo_borrador'] = str(titulo)[:120]
        elif not datos.get('titulo_borrador'):
            datos['titulo_borrador'] = 'Video editado'
        sobrantes = []
        portada = _portada_edicion(usuario, edicion)
        if portada and not datos.get('edicion_versiones') and (datos.get('edicion_miniatura') != portada
                                                                or not borrador.miniatura):
            jpeg = _leer(portada)
            if jpeg:
                sobrantes.append(borrador.miniatura.name if borrador.miniatura else '')
                borrador.miniatura.save('miniatura.jpg', _miniatura(jpeg), save=False)
                datos['edicion_miniatura'] = portada
        borrador.datos = datos
        borrador.titulo = _titulo(datos)
        borrador.fecha_actividad = timezone.now()
        borrador.save()
        _borrar_al_confirmar(sobrantes)
    return borrador


def _portada_edicion(usuario, edicion):
    """Ruta del cuadro de la primera escena de la edición: la imagen subida o el JPG que se sacó del clip al subirlo; '' si
    no hay."""
    from . import edicion_video
    escenas = (edicion or {}).get('escenas') or []
    fuente = str((escenas[0] or {}).get('fuente') or '') if escenas and isinstance(escenas[0], dict) else ''
    ruta = edicion_video.ruta_fuente(usuario, fuente.rsplit('.', 1)[0] + '.jpg') if fuente else ''
    return ruta if ruta and default_storage.exists(ruta) else ''


def unir_edicion(usuario, tarea, ahora=None):
    """Pone en el borrador de la tarea de «Editar video» (armado terminado) la versión nueva: su primer cuadro y su MP4 pasan
    a las imágenes del borrador (`tipo` video, el original no se toca), queda anotada en `datos['edicion_versiones']` y
    `datos['edicion_tarea']` se limpia. Devuelve el borrador o None (sin borrador, de otra persona o ya enviado)."""
    borrador = buscar(usuario, tarea.get('borrador')) if tarea.get('borrador') else None
    if borrador is None or not tarea.get('token'):
        return None
    ahora = ahora or timezone.now()
    with transaction.atomic():
        borrador = _modelo().objects.select_for_update().get(pk=borrador.pk)
        datos = dict(borrador.datos or {})
        imagenes = list(borrador.imagenes or [])
        jpeg = crear_con_ia.imagen_pendiente(usuario, tarea['token'])
        if jpeg and not any(isinstance(i, dict) and i.get('token') == tarea['token'] for i in imagenes):
            imagenes.append({'token': tarea['token'], 'ruta': _guardar_imagen(usuario, tarea['token'], jpeg, ahora),
                             'tipo': 'video', 'video': _video_valido(tarea.get('ruta'))})
        versiones = list(datos.get('edicion_versiones') or [])
        versiones.append({'token': tarea['token'], 'id': tarea['id'], 'segundos': tarea.get('segundos') or 0,
                          'fecha': ahora.strftime('%d/%m %H:%M')})
        datos['edicion_versiones'] = versiones[-MAX_VERSIONES_EDICION:]
        datos['edicion_tarea'] = None
        datos['vista'] = 'editar'
        borrador.datos = datos
        borrador.imagenes = imagenes
        borrador.fecha_actividad = ahora
        sobrantes = []
        if jpeg:
            sobrantes.append(borrador.miniatura.name if borrador.miniatura else '')
            borrador.miniatura.save('miniatura.jpg', _miniatura(jpeg), save=False)
            datos['elegido'] = tarea['token']
        borrador.save()
        _borrar_al_confirmar(sobrantes)
    return borrador


def limpiar_vencidos(ahora=None, lote=LOTE_LIMPIEZA):
    """Da de baja los borradores sin enviar y sin actividad en DIAS_INACTIVO días y borra sus archivos. Devuelve cuántos."""
    ahora = ahora or timezone.now()
    vencidos = _leer_lista(_modelo().objects.filter(status=True, pieza__isnull=True,
                                                     fecha_actividad__lt=ahora - timedelta(days=DIAS_INACTIVO))
                           .select_related('usuario')[:lote])
    for borrador in vencidos:
        eliminar(borrador.usuario, borrador)
    return len(vencidos)
