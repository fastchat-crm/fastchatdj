"""Carrusel y Reel en «Generar con IA» (`/publicaciones/generar-con-ia/`, pedido del dueño 2026-12-10: «ya habilítalo»).

Lo que no es de la petición web; la vista es `whatsapp/view_crear_con_ia.py` y la pantalla, el parcial
`templates/whatsapp/planificador/_crear_ia_tipos.html` con `static/js/whatsapp/crear_con_ia_tipos.js`.

Carrusel (4:5, de 2 a 10 diapositivas, en Instagram, Facebook y TikTok como publicación de fotos):
  1. `proponer_diapositivas`: la idea → el Redactor de la marca (clave de uso general) propone título, texto corto y
     escena (en inglés, sin letras) de cada diapositiva, más el copy, los hashtags y el botón del cierre.
  2. `generar_imagen`: una imagen por diapositiva con la clave por defecto de imágenes (o la foto propia con la acción
     `arte_subir` de siempre). Cada imagen espera como una variante más (token, `crear_con_ia`), con su propio tope
     diario (`MAX_IMAGENES_DIA`) para que un carrusel de 10 no se coma las vueltas de una publicación.
  3. `enviar_carrusel`: compone cada diapositiva con la marca (mismo compositor que Publicación, 4:5): el diseño común
     (posición, color, letra, fondo, logo) más lo propio de cada diapositiva hecho en el editor estilo Canva (cajas
     libres, encuadre y acercamiento de la foto, `_diseno_propio`), y arma la pieza como «Nueva pieza»
     (`planificador.PiezaForm`, tipo carrusel, imágenes en orden): queda «Por aprobar» en el Planificador y sale por el
     mismo publicador.
Reel (9:16, distinto de Video: sale como reel en Instagram y Facebook), tres orígenes:
  - «Subir mi video»: el `video_subir` de siempre; al enviar se pone el arte encima (`crear_con_ia.video_final`).
  - «Generar con IA»: `generar_imagen` hace un cuadro 9:16 (o la persona sube su foto con «Usar mi imagen como primer
    cuadro», `arte_subir`, y no se gasta la IA de imágenes) y `animar_imagen` lo anima con la clave por defecto de VIDEO
    (capacidad `video_desde_imagen`: MiniMax H3 o Kling 2.6 Pro de Magnific). La tarea queda igual que un cambio de
    video (`cambio_video_ia`): la pantalla pregunta con `ia_video_estado`, el consumo se registra al terminar y el clip
    queda como variante de video. Al enviar, igual que el video subido.
Video (tipo Video de la pantalla principal, 9:16 para TikTok, LinkedIn y YouTube): «Generar video con IA» usa las mismas
`generar_imagen` (tipo video) y `animar_imagen` (acción `video_animar`); el clip entra al editor de Video como si se
hubiera subido y se envía con el `enviar` de siempre.
  - «Armar con mis fotos»: de 3 a 5 fotos con gancho, 2 o 3 frases y cierre; la pieza queda como reel armado y el video
    se arma en el Planificador con el cupo de reels del mes (`reel_cola`).
Las piezas de carrusel y reel no guardan `arte['base']`: se editan en el Planificador, no se reabren aquí.
Ver .ai/docs/planificador_contenido.md § Carrusel y Reel en Generar con IA.
"""
import json
import secrets

from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.utils.datastructures import MultiValueDict

from . import arte_compositor, crear_con_ia, estado_compartido, funciones_crear_ia, planificador
from .crear_con_ia import ErrorIA

TIPOS = ('carrusel', 'reel')
LIENZO_TIPO = {'carrusel': 'publicacion', 'reel': 'video', 'video': 'video'}
TIPOS_IMAGEN = TIPOS + ('video',)
REDES_TIPO = {'carrusel': planificador.REDES_CARRUSEL, 'reel': planificador.REDES_REEL}
MINIMO, MAXIMO = planificador.CARRUSEL_MINIMO, planificador.CARRUSEL_MAXIMO
CANTIDAD_DEFECTO = 5
MAX_IMAGENES_DIA = 40
TTL_DIA = 86400
MAX_TEXTO_DIAPOSITIVA = 120
MAX_MOVIMIENTO = 300
SEGUNDOS_CLIP = (5, 10)
MODOS_REEL = ('video', 'ia', 'fotos')
FOTOS_MINIMO, FOTOS_MAXIMO = planificador.REEL_MINIMO, planificador.REEL_MAXIMO
PEDIDO_DIAPOSITIVAS = (
    'Además de los campos de tu estructura, agrega «diapositivas»: una lista de exactamente {n} objetos, uno por '
    'diapositiva y en orden, cada uno con titulo (de 2 a 6 palabras, en tipo oración, sin mayúsculas sostenidas), texto '
    '(hasta 10 palabras: la idea de esa diapositiva) y escena (en inglés: qué muestra la foto de fondo de esa '
    'diapositiva, concreta, sin texto, letras ni logos). La primera diapositiva engancha y la última cierra con la '
    'llamada a la acción. Agrega también boton (la llamada a la acción de 1 a 3 palabras). Corrige la ortografía de la '
    'idea; no inventes precios, fechas ni datos.')
PEDIDO_REEL = (
    'Además de los campos de tu estructura, agrega estos: titulo_arte (el titular que irá sobre el video: de 2 a 6 '
    'palabras, en tipo oración), subtitulo (opcional, hasta 10 palabras), boton (de 1 a 3 palabras), escena (en inglés: '
    'el primer cuadro del video, vertical, concreto, sin texto, letras ni logos), movimiento (en inglés: cómo se mueve la '
    'cámara o la escena, una frase), gancho (la frase de la primera escena, hasta 8 palabras), frases (una lista de 2 o 3 '
    'frases cortas para las escenas del medio) y cierre (la frase final junto a la marca). Corrige la ortografía; no '
    'inventes precios, fechas ni datos.')
ESTILO_SERIE = 'Part of a carousel series: keep a consistent style, palette and lighting across all slides.'
TEXTO_SIN_DIAPOSITIVAS = 'La IA no propuso las diapositivas. Inténtalo de nuevo o escríbelas a mano.'
TEXTO_CANTIDAD = f'Un carrusel lleva de {MINIMO} a {MAXIMO} diapositivas.'
TEXTO_MUCHAS_IMAGENES = 'Llegaste al máximo de imágenes con IA por hoy. Sube tus fotos o vuelve mañana.'
TEXTO_DIAPOSITIVA_SIN_IMAGEN = 'La diapositiva {n} no tiene imagen: genérala con IA o sube tu foto.'
TEXTO_DIAPOSITIVA_VENCIDA = 'La imagen de la diapositiva {n} ya no está disponible: vuelve a generarla o sube tu foto.'
TEXTO_REEL_SIN_VIDEO = 'Sube tu video vertical o genéralo con IA para armar el reel.'
TEXTO_REEL_SIN_IMAGEN = 'Primero genera o sube la imagen 9:16 que la IA va a animar.'
TEXTO_REEL_FOTOS = f'Un reel con tus fotos lleva de {FOTOS_MINIMO} a {FOTOS_MAXIMO} imágenes.'
TEXTO_REEL_FOTO_VENCIDA = 'La foto {n} ya no está disponible: vuelve a subirla.'
TEXTO_VIDEO_NO_SIRVE = ('La IA de video de la plataforma no puede animar una imagen por ahora. Avisa al administrador de '
                        'la plataforma o sube tu video.')
TEXTO_SIN_MODO = 'Elige cómo haces el reel: tu video, con IA o con tus fotos.'


def es_tipo(valor):
    return valor in TIPOS


def es_tipo_imagen(valor):
    """Tipos que piden una imagen con `generar_imagen`: la diapositiva del carrusel y el primer cuadro del reel o del
    video."""
    return valor in TIPOS_IMAGEN


def _cantidad(valor):
    try:
        return min(max(int(valor), MINIMO), MAXIMO)
    except (TypeError, ValueError):
        return CANTIDAD_DEFECTO


def _hashtags(datos):
    return [h.strip() for h in datos.get('hashtags') or [] if isinstance(h, str) and h.strip().startswith('#')][:10]


def _redactor(usuario):
    """(perfil, base, marca, redactor) para pedir textos, con los mismos permisos y topes que «Generar textos»."""
    from crm import equipos_marca as eq
    from crm import equipos_marca_motor as motor
    perfil, marca_equipo, base = crear_con_ia._marca_y_permiso(usuario, [])
    if crear_con_ia._contar_hora(perfil) > crear_con_ia.MAX_TURNOS_HORA:
        raise crear_con_ia.ErrorMuchosPorHora()
    especialistas = {e['rol']: e for e in eq.especialistas_de(base, marca_equipo)}
    if 'redactor' not in especialistas:
        raise ErrorIA(crear_con_ia.TEXTO_SIN_EQUIPO)
    return perfil, base, motor.datos_de_marca(perfil, marca_equipo), especialistas['redactor']


def proponer_diapositivas(usuario, idea, cantidad=CANTIDAD_DEFECTO, productos=0):
    """La idea → {diapositivas: [{titulo, texto, escena}], copy, hashtags, boton} con la clave de uso general (una sola
    llamada al Redactor). Con `productos` (fotos del producto subidas en el paso 1) los textos hablan de ese producto
    (`crear_con_ia.nota_productos`). No guarda nada. Lanza `ErrorIA` o `ErrorMotor`."""
    from crm import equipos_marca_motor as motor
    idea = motor.limpiar_dato(idea, crear_con_ia.MAX_IDEA)
    if not idea:
        raise ErrorIA(crear_con_ia.TEXTO_SIN_IDEA)
    cantidad = _cantidad(cantidad)
    perfil, base, marca, redactor = _redactor(usuario)
    pedido = (f'Idea del carrusel (4:5, {cantidad} diapositivas): {idea}\n' + PEDIDO_DIAPOSITIVAS.format(n=cantidad)
              + crear_con_ia.nota_productos(productos))
    datos = motor.pedir(redactor, base, marca, pedido, perfil=perfil).datos
    diapositivas = []
    for cruda in datos.get('diapositivas') if isinstance(datos.get('diapositivas'), list) else []:
        if not isinstance(cruda, dict):
            continue
        titulo = crear_con_ia.titulo_arte(cruda.get('titulo'))
        texto = crear_con_ia._palabras(cruda.get('texto'), 10)[:MAX_TEXTO_DIAPOSITIVA]
        if not (titulo or texto):
            continue
        escena = str(cruda.get('escena') or '').strip()[:crear_con_ia.MAX_ESCENA]
        diapositivas.append({'titulo': titulo, 'texto': texto, 'escena': escena or f'{idea[:300]}. {titulo}'})
    if len(diapositivas) < MINIMO:
        raise ErrorIA(TEXTO_SIN_DIAPOSITIVAS)
    copy = str(datos.get('texto_instagram') or datos.get('texto_facebook') or '').strip()[:2200]
    return {'diapositivas': diapositivas[:cantidad], 'copy': copy, 'hashtags': _hashtags(datos),
            'boton': crear_con_ia._palabras(datos.get('boton') or datos.get('llamada_a_la_accion'), 3)[:30]}


def proponer_reel(usuario, idea, productos=0):
    """La idea → los textos del reel: título, subtítulo y botón del arte, escena y movimiento para la IA de video,
    gancho, frases y cierre para armarlo con fotos, copy y hashtags. Una sola llamada al Redactor. Con `productos`, los
    textos hablan del producto de las fotos subidas. No guarda nada."""
    from crm import equipos_marca_motor as motor
    idea = motor.limpiar_dato(idea, crear_con_ia.MAX_IDEA)
    if not idea:
        raise ErrorIA(crear_con_ia.TEXTO_SIN_IDEA)
    perfil, base, marca, redactor = _redactor(usuario)
    datos = motor.pedir(redactor, base, marca,
                        f'Idea del reel vertical 9:16: {idea}\n{PEDIDO_REEL}{crear_con_ia.nota_productos(productos)}',
                        perfil=perfil).datos
    frases = [planificador._linea(f) for f in datos.get('frases') or [] if isinstance(f, str) and f.strip()]
    titulo = crear_con_ia.titulo_arte(datos.get('titulo_arte') or crear_con_ia._titulo(idea))
    return {
        'titulo_arte': titulo, 'subtitulo': crear_con_ia._palabras(datos.get('subtitulo'), 10)[:120],
        'boton': crear_con_ia._palabras(datos.get('boton') or datos.get('llamada_a_la_accion'), 3)[:30],
        'escena': (str(datos.get('escena') or '').strip() or idea)[:crear_con_ia.MAX_ESCENA],
        'movimiento': str(datos.get('movimiento') or '').strip()[:MAX_MOVIMIENTO],
        'gancho': planificador._linea(datos.get('gancho') or titulo), 'frases': frases[:planificador.FRASES_MAXIMO],
        'cierre': planificador._linea(datos.get('cierre')),
        'copy': str(datos.get('texto_instagram') or datos.get('texto_facebook') or '').strip()[:2200],
        'hashtags': _hashtags(datos),
    }


def _indice(valor):
    try:
        return max(int(valor or 0), 0)
    except (TypeError, ValueError):
        return 0


def generar_imagen(usuario, escena, estilo='fotografia', posicion='arriba', tipo='carrusel', productos=None, indice=0):
    """Una imagen sin letras con la clave por defecto de imágenes: 4:5 para una diapositiva, 9:16 para el cuadro del
    reel. Queda como variante (token). Mismos permisos, candado por marca y topes del cliente que las variantes, con su
    propio tope diario. Con `productos` (tokens de las fotos del producto) la imagen es esa foto mejorada por la IA: la
    diapositiva `indice` parte de la foto `indice` (en ronda), el cuadro del reel o del video, de todas; si la clave no
    edita, vuelve esa foto tal cual (`tal_cual` y `aviso`) sin gastar IA. Devuelve {token, proporcion}. Lanza `ErrorIA`
    o `ErrorMotor`."""
    from agents_ai import generacion_imagen
    from crm import claves_defecto, ia_disponible
    from crm import equipos_marca_motor as motor
    tokens_producto = crear_con_ia.leer_productos(productos)
    escena = motor.limpiar_dato(escena, crear_con_ia.MAX_ESCENA) or (crear_con_ia.ESCENA_PRODUCTO if tokens_producto else '')
    if not escena:
        raise ErrorIA(crear_con_ia.TEXTO_SIN_ESCENA)
    lienzo = LIENZO_TIPO.get(tipo, 'publicacion')
    perfil, marca_equipo, _base = crear_con_ia._marca_y_permiso(usuario, [])
    if tokens_producto and tipo == 'carrusel':
        tokens_producto = [tokens_producto[_indice(indice) % len(tokens_producto)]]
    referencias = crear_con_ia.referencias_de(usuario, tokens_producto)
    estado = ia_disponible.estado(perfil.pk, claves_defecto.IMAGENES, fresco=True)
    if not estado.ok:
        raise ErrorIA(ia_disponible.texto(estado), estado=estado)
    if referencias and not generacion_imagen.edita_imagen(estado.clave):
        return {'token': tokens_producto[0], 'proporcion': '', 'tal_cual': True,
                'aviso': crear_con_ia.TEXTO_PRODUCTO_SIN_EDICION}
    vueltas = f'crear_ia:tipos_imagenes:{perfil.pk}:u{usuario.pk}'
    if estado_compartido.incr(vueltas, ttl=TTL_DIA) > MAX_IMAGENES_DIA:
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)
        raise ErrorIA(TEXTO_MUCHAS_IMAGENES)
    candado, dueno = f'crear_ia:generando:{perfil.pk}', secrets.token_urlsafe(12)
    if not estado_compartido.add(candado, dueno, ttl=crear_con_ia.TTL_CANDADO):
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)
        raise ErrorIA(crear_con_ia.TEXTO_GENERANDO)
    proporcion = crear_con_ia.PROPORCION_TIPO[lienzo]
    try:
        marca = motor.datos_de_marca(perfil, marca_equipo)
        if referencias:
            prompt = crear_con_ia.prompt_producto(escena, estilo, posicion, marca, lienzo, len(referencias))
        else:
            prompt = crear_con_ia.prompt_variante(escena, estilo, posicion, marca, lienzo)
        if tipo == 'carrusel':
            prompt += '\n' + ESTILO_SERIE
        extra = {'imagen_entrada': referencias} if referencias else {}
        crudos = generacion_imagen.generar_imagenes(estado.clave, prompt, proporcion, 1, perfil_id=perfil.pk,
                                                    origen=generacion_imagen.ORIGEN_CONSUMO, **extra)
    except generacion_imagen.ErrorImagen as error:
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)
        raise ErrorIA(crear_con_ia.TEXTO_TOPE_IMAGEN if error.categoria == 'tope' else crear_con_ia.TEXTO_FALLO_IMAGEN) from None
    finally:
        if estado_compartido.get(candado) == dueno:
            estado_compartido.delete(candado)
    imagen = crear_con_ia._guardar_variante(usuario, crudos[0], lienzo, proporcion) if crudos else None
    if imagen is None:
        raise ErrorIA(crear_con_ia.TEXTO_FALLO_IMAGEN)
    return imagen


def _clave_video():
    from crm import claves_defecto, ia_disponible
    try:
        return ia_disponible.clave_de(claves_defecto.VIDEO)[0]
    except Exception:
        return None


def cuadro_vertical(jpeg):
    """El primer cuadro que se anima, recortado al centro a 9:16 (una foto propia puede venir en otra proporción) y
    achicado como toda imagen que se manda a la IA."""
    import io
    from PIL import Image
    imagen = Image.open(io.BytesIO(jpeg)).convert('RGB')
    ancho, alto = imagen.size
    if abs(ancho * 16 - alto * 9) > alto * 9 * 0.01:
        if ancho * 16 > alto * 9:
            nuevo = round(alto * 9 / 16)
            imagen = imagen.crop(((ancho - nuevo) // 2, 0, (ancho - nuevo) // 2 + nuevo, alto))
        else:
            nuevo = round(ancho * 16 / 9)
            imagen = imagen.crop((0, (alto - nuevo) // 2, ancho, (alto - nuevo) // 2 + nuevo))
    salida = io.BytesIO()
    imagen.save(salida, format='JPEG', quality=92)
    return crear_con_ia._imagen_para_editar(salida.getvalue())


def animar_imagen(usuario, token, movimiento='', segundos=SEGUNDOS_CLIP[0], borrador=None, destino='reel'):
    """Anima la imagen de la variante `token` (el cuadro hecho con IA o la foto propia, recortada a 9:16) con la clave
    por defecto de VIDEO (capacidad `video_desde_imagen`). La usan el Reel y el Video. Crea la tarea y la deja como un
    cambio de video (`cambio_video_ia.registrar`, con el `borrador` y el `destino` del clip: 'reel' o 'generar_video'):
    la pantalla pregunta su estado con `ia_video_estado` y, si se fue, la termina el cron; el consumo se registra al
    terminar. Devuelve {id, segundos}. Lanza `ErrorIA`."""
    from agents_ai import generacion_video as video
    from agents_ai.providers.capacidades import video_desde_imagen
    from crm import claves_defecto, ia_disponible
    from crm import equipos_marca_motor as motor
    from . import cambio_video_ia, reel_clip
    jpeg = crear_con_ia.imagen_pendiente(usuario, token)
    if not jpeg:
        raise ErrorIA(TEXTO_REEL_SIN_IMAGEN)
    movimiento = motor.limpiar_dato(movimiento, MAX_MOVIMIENTO)
    perfil, _marca_equipo, _base = crear_con_ia._marca_y_permiso(usuario, [])
    estado = ia_disponible.estado(perfil.pk, claves_defecto.VIDEO, fresco=True)
    if not estado.ok:
        raise ErrorIA(ia_disponible.texto(estado), estado=estado)
    clave = estado.clave
    if not video_desde_imagen(clave.modelo):
        raise ErrorIA(TEXTO_VIDEO_NO_SIRVE)
    try:
        pedidos = int(segundos)
    except (TypeError, ValueError):
        pedidos = SEGUNDOS_CLIP[0]
    segundos = cambio_video_ia.segundos_para(clave.modelo, pedidos if pedidos in SEGUNDOS_CLIP else SEGUNDOS_CLIP[0])
    id_cambio = secrets.token_hex(8)
    if not estado_compartido.add(cambio_video_ia._llave_en_curso(usuario), id_cambio, cambio_video_ia.ESPERA_MAX_SEG):
        raise ErrorIA(cambio_video_ia.TEXTO_EN_CURSO)
    prompt = ('Animate this still image into a smooth vertical 9:16 social media video. Keep the same scene, subject, '
              'style and colors as the image. ' + (f'Motion: {movimiento}. ' if movimiento else
                                                   'Subtle, natural camera motion. ') + 'No text, no captions, no logos.')
    try:
        with ia_disponible.autorizar(perfil.pk, claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
            tarea = video.crear_tarea(clave, prompt, segundos, reel_clip.RESOLUCION, '9:16',
                                      imagen_inicial=cuadro_vertical(jpeg))
    except video.ErrorVideo as error:
        estado_compartido.delete(cambio_video_ia._llave_en_curso(usuario))
        raise ErrorIA(cambio_video_ia.TEXTO_CONTENIDO if error.categoria == 'contenido' else cambio_video_ia.TEXTO_FALLO) from None
    cambio_video_ia.registrar(usuario, id_cambio, {'tarea': tarea, 'clave': clave.pk, 'modelo': clave.modelo,
                                                   'perfil': perfil.pk, 'duracion': segundos}, borrador, destino)
    return {'id': id_cambio, 'segundos': segundos}


def costo(usuario, ids):
    """Costo de IA en USD de esos consumos para quien puede verlo (dueño, supervisor o administrador); None si no."""
    from . import consumos_crear_ia
    if not consumos_crear_ia.puede_ver(usuario):
        return None
    resumen = consumos_crear_ia.resumen(consumos_crear_ia.validos(usuario, ids))
    return {'total': round(resumen['total'], 4), 'texto': resumen['total_texto']}


def _dinero(valor):
    if valor is None:
        return ''
    from . import consumos_crear_ia
    return consumos_crear_ia.dinero(valor)


def contexto(usuario, admin=False):
    """Lo que pinta el parcial de Carrusel y Reel: cantidades, avisos de video, precios estimados (solo para quien ve
    costos) y las redes de cada tipo."""
    from agents_ai import generacion_video
    from agents_ai.providers.capacidades import video_desde_imagen
    from crm import claves_defecto, costos_ia, ia_disponible
    from . import consumos_crear_ia
    ve_costos = bool(consumos_crear_ia.puede_ver(usuario))
    precio_imagen = precio_segundo = None
    clave_video = _clave_video()
    if ve_costos:
        try:
            clave_imagen = ia_disponible.clave_de(claves_defecto.IMAGENES)[0]
        except Exception:
            clave_imagen = None
        if clave_imagen is not None:
            precio_imagen = costos_ia.precio_por_unidad(clave_imagen.modelo, 'imagen') or float(
                costos_ia.texto_precio_imagen(clave_imagen.modelo).replace(',', '.'))
        if clave_video is not None:
            try:
                precio_segundo = generacion_video.costo_estimado_usd(clave_video.modelo, SEGUNDOS_CLIP[0]) / SEGUNDOS_CLIP[0]
            except Exception:
                precio_segundo = None
    aviso_video = crear_con_ia._aviso(usuario, claves_defecto.VIDEO, admin)
    if not aviso_video and clave_video is not None and not video_desde_imagen(clave_video.modelo):
        aviso_video = TEXTO_VIDEO_NO_SIRVE
    return {
        'minimo': MINIMO, 'maximo': MAXIMO, 'defecto': CANTIDAD_DEFECTO, 'cantidades': list(range(MINIMO, MAXIMO + 1)),
        'fotos_minimo': FOTOS_MINIMO, 'fotos_maximo': FOTOS_MAXIMO, 'segundos': SEGUNDOS_CLIP,
        've_costos': ve_costos, 'precio_imagen': precio_imagen or '', 'precio_segundo': precio_segundo or '',
        'precio_imagen_texto': _dinero(precio_imagen), 'aviso_video': aviso_video,
        'redes': json.dumps({tipo: list(redes) for tipo, redes in REDES_TIPO.items()}),
    }


def _leer_lista(crudo):
    try:
        datos = json.loads(crudo or '[]')
    except (TypeError, ValueError):
        return []
    return datos if isinstance(datos, list) else []


def _diseno_propio(crudo):
    """Lo que una diapositiva cambia del diseño común en el editor: cajas libres (posición, tamaño, color, fondo, negrita
    y orden de cada elemento), encuadre y acercamiento de su foto. Validado por el compositor; nunca lanza."""
    if not isinstance(crudo, dict):
        return {}
    limpio = arte_compositor.diseno_limpio({c: crudo.get(c) for c in ('libre', 'encuadre', 'zoom')})
    propio = {c: limpio[c] for c in ('libre', 'encuadre') if c in limpio}
    if limpio['zoom'] != 1.0:
        propio['zoom'] = limpio['zoom']
    return propio


def _leer_diapositivas(crudo):
    salida = []
    for cruda in _leer_lista(crudo)[:MAXIMO + 1]:
        if not isinstance(cruda, dict):
            continue
        salida.append({'token': str(cruda.get('token') or '')[:64], 'titulo': str(cruda.get('titulo') or '')[:60],
                       'texto': str(cruda.get('texto') or '')[:MAX_TEXTO_DIAPOSITIVA],
                       'boton': str(cruda.get('boton') or '')[:30], 'precio': str(cruda.get('precio') or '')[:30],
                       'escena': str(cruda.get('escena') or '')[:crear_con_ia.MAX_ESCENA],
                       'diseno': _diseno_propio(cruda.get('diseno'))})
    return salida


def _datos_pieza(post, tipo, cuentas, ahora, titulo):
    """QueryDict del formulario de la pieza como si se hubiera cargado en «Nueva pieza»."""
    from datetime import timedelta
    datos = QueryDict(mutable=True)
    programada = post.get('programada_para') or ''
    if post.get('publicar_ahora') == '1':
        programada = (ahora + timedelta(minutes=planificador.MARGEN_APROBAR_MINUTOS + 1)).strftime(planificador.FORMATO_FECHA)
    datos.update({'titulo': (post.get('titulo') or titulo or funciones_crear_ia.TEXTO_SIN_IDEA_TITULO)[:120],
                  'texto': (post.get('texto') or '')[:planificador.LIMITE_TEXTO], 'tipo': tipo,
                  'programada_para': programada})
    datos.setlist('cuentas', cuentas)
    for campo in ('tiktok_modo', 'tiktok_privacidad', 'tiktok_comentarios'):
        if post.get(campo):
            datos[campo] = post.get(campo)
    return datos


def _cuentas(post, usuario=None, tipo=''):
    from . import pauta_publicacion
    cuentas = [c for c in post.getlist('cuentas') if str(c).isdigit()]
    if not cuentas:
        raise ValueError(funciones_crear_ia.TEXTO_SIN_CUENTAS)
    if usuario is not None:
        pauta_publicacion.revisar_eleccion(usuario, post.get('pauta'), tipo, cuentas)
    return cuentas


def _validar(form):
    if not form.is_valid():
        detalle = ' '.join(form.errores_carrusel)
        raise ValueError((funciones_crear_ia._errores(form) + (' ' + detalle if detalle else '')).strip())


def _cerrar_envio(usuario, guardada, post, tokens):
    from . import pauta_publicacion
    funciones_crear_ia.guardar_textos_post(guardada, post)
    funciones_crear_ia.guardar_consumos(usuario, guardada, post)
    pauta_publicacion.guardar_eleccion(usuario, guardada, post.get('pauta'))
    for token in tokens:
        crear_con_ia.olvidar_imagen(usuario, token)
    return guardada


def enviar_carrusel(usuario, post, ahora):
    """Compone cada diapositiva con la marca (4:5, el diseño común más lo propio de esa diapositiva) y guarda la pieza
    de tipo carrusel con las imágenes en orden, «Por aprobar». Devuelve la pieza. Lanza `ValueError` con lo que hay que
    corregir."""
    diapositivas = _leer_diapositivas(post.get('diapositivas'))
    if not MINIMO <= len(diapositivas) <= MAXIMO:
        raise ValueError(TEXTO_CANTIDAD)
    cuentas = _cuentas(post, usuario, 'carrusel')
    diseno = crear_con_ia.diseno_arte(post.get('arte_diseno'))
    diseno.pop('libre', None)
    diseno.pop('encuadre', None)
    archivos, datos_alt = [], {}
    for numero, diapositiva in enumerate(diapositivas, 1):
        if not diapositiva['token']:
            raise ValueError(TEXTO_DIAPOSITIVA_SIN_IMAGEN.format(n=numero))
        base = crear_con_ia.imagen_pendiente(usuario, diapositiva['token'])
        if base is None:
            raise ValueError(TEXTO_DIAPOSITIVA_VENCIDA.format(n=numero))
        textos = crear_con_ia.textos_arte({'titulo_arte': diapositiva['titulo'], 'subtitulo': diapositiva['texto'],
                                           'boton': diapositiva['boton'], 'precio': diapositiva['precio']})
        try:
            jpeg, _info = crear_con_ia.componer_arte(usuario, base, textos, {**diseno, **diapositiva['diseno']},
                                                     'publicacion')
        except ErrorIA as ex:
            raise ValueError(str(ex)) from None
        archivos.append(SimpleUploadedFile(f'diapositiva_{numero}.jpg', jpeg, content_type='image/jpeg'))
        datos_alt[f'alt_n{numero - 1}'] = ' · '.join(t for t in (textos['titulo'], textos['subtitulo']) if t)[:300]
    primera = diapositivas[0]
    datos = _datos_pieza(post, 'carrusel', cuentas, ahora, crear_con_ia.titulo_arte(primera['titulo']))
    datos.update(datos_alt)
    form = planificador.PiezaForm(datos, MultiValueDict({'imagenes': archivos}), usuario=usuario, pieza=None, ahora=ahora)
    _validar(form)
    arte = {'titulo_arte': crear_con_ia.titulo_arte(primera['titulo']),
            'subtitulo': crear_con_ia._palabras(primera['texto'], 10)[:120], 'boton': '', 'precio': '',
            'posicion': diseno['posicion'], 'estilo': crear_con_ia._estilo(post.get('estilo')),
            'escena': primera['escena'], 'diseno': diseno,
            'diapositivas': [{**{c: d[c] for c in ('titulo', 'texto', 'boton', 'precio', 'escena')},
                              **({'diseno': d['diseno']} if d['diseno'] else {})} for d in diapositivas]}
    guardada = planificador.guardar(form, usuario, None, arte=arte, con_ia=True)
    return _cerrar_envio(usuario, guardada, post, [d['token'] for d in diapositivas])


FORMATOS_ZIP_CARRUSEL = (('4x5', 'feed'), ('1x1', 'cuadrado'))
TEXTO_ZIP_CARRUSEL_VACIO = 'Genera o sube las imágenes de tus diapositivas antes de descargarlas.'


def zip_de_diapositivas(usuario, post):
    """«Solo descargar» del carrusel: bytes de un .zip con todas las diapositivas compuestas con la marca, en 4:5 y en 1:1
    (`4x5/diapositiva_01.jpg`, `1x1/diapositiva_01.jpg`, numeradas en el orden del carrusel) y el texto del post en
    `copy.txt`. Mismo diseño que `enviar_carrusel`; no llama a la IA ni guarda nada. Lanza `ErrorIA` (aviso en español)."""
    import io
    import zipfile
    diapositivas = _leer_diapositivas(post.get('diapositivas'))
    if not MINIMO <= len(diapositivas) <= MAXIMO:
        raise ErrorIA(TEXTO_CANTIDAD)
    diseno = crear_con_ia.diseno_arte(post.get('arte_diseno'))
    diseno.pop('libre', None)
    diseno.pop('encuadre', None)
    marca = crear_con_ia.marca_para_arte(usuario)
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, 'w', zipfile.ZIP_DEFLATED) as archivo:
        for numero, diapositiva in enumerate(diapositivas, 1):
            if not diapositiva['token']:
                raise ErrorIA(TEXTO_DIAPOSITIVA_SIN_IMAGEN.format(n=numero))
            base = crear_con_ia.imagen_pendiente(usuario, diapositiva['token'])
            if base is None:
                raise ErrorIA(TEXTO_DIAPOSITIVA_VENCIDA.format(n=numero))
            textos = crear_con_ia.textos_arte({'titulo_arte': diapositiva['titulo'], 'subtitulo': diapositiva['texto'],
                                               'boton': diapositiva['boton'], 'precio': diapositiva['precio']})
            for carpeta, formato in FORMATOS_ZIP_CARRUSEL:
                jpeg, _info = arte_compositor.componer_formato(base, textos, {**diseno, **diapositiva['diseno']}, marca,
                                                               formato)
                archivo.writestr(f'{carpeta}/diapositiva_{numero:02d}.jpg', jpeg)
        copy = str(post.get('texto') or '').strip()[:5000]
        if copy:
            archivo.writestr('copy.txt', copy)
    return salida.getvalue()


def _enviar_reel_fotos(usuario, post, ahora, cuentas):
    tokens = [str(t)[:64] for t in _leer_lista(post.get('fotos')) if isinstance(t, str)]
    if not FOTOS_MINIMO <= len(tokens) <= FOTOS_MAXIMO:
        raise ValueError(TEXTO_REEL_FOTOS)
    archivos = []
    for numero, token in enumerate(tokens, 1):
        base = crear_con_ia.imagen_pendiente(usuario, token)
        if base is None:
            raise ValueError(TEXTO_REEL_FOTO_VENCIDA.format(n=numero))
        archivos.append(SimpleUploadedFile(f'escena_{numero}.jpg', base, content_type='image/jpeg'))
    datos = _datos_pieza(post, 'reel', cuentas, ahora, planificador._linea(post.get('gancho')))
    datos['origen_reel'] = 'armado'
    for campo in ('gancho', 'frase_1', 'frase_2', 'frase_3', 'cierre'):
        datos[campo] = planificador._linea(post.get(campo))
    subidos = MultiValueDict({'imagenes': archivos})
    if post.get('musica'):
        from . import musica_crear_ia
        musica, _nombre = musica_crear_ia.archivo_para_pieza(usuario, post.get('musica'))
        subidos.setlist('musica', [musica])
        datos['derechos_musica'] = 'on'
    form = planificador.PiezaForm(datos, subidos, usuario=usuario, pieza=None, ahora=ahora)
    _validar(form)
    guardada = planificador.guardar(form, usuario, None, con_ia=True)
    return _cerrar_envio(usuario, guardada, post, tokens)


def enviar_reel(usuario, post, ahora):
    """Guarda la pieza de tipo reel «Por aprobar». Con un video (subido o hecho con IA), pone el arte de la marca encima
    (`crear_con_ia.video_final`, 9:16) y lo guarda como el video propio del reel; con fotos, queda como reel armado.
    Devuelve la pieza. Lanza `ValueError` con lo que hay que corregir."""
    modo = post.get('modo') or ''
    if modo not in MODOS_REEL:
        raise ValueError(TEXTO_SIN_MODO)
    cuentas = _cuentas(post, usuario, 'reel')
    if modo == 'fotos':
        return _enviar_reel_fotos(usuario, post, ahora, cuentas)
    token = post.get('imagen_ia') or ''
    ruta = crear_con_ia.video_de_variante(usuario, token)
    base = crear_con_ia.imagen_pendiente(usuario, token) if ruta else None
    if not ruta or base is None:
        raise ValueError(TEXTO_REEL_SIN_VIDEO)
    textos_crudos = funciones_crear_ia._leer_json(post.get('datos_arte'), {})
    textos = crear_con_ia.textos_arte(textos_crudos)
    diseno = crear_con_ia.diseno_arte(post.get('arte_diseno'))
    diseno.pop('libre', None)
    diseno.pop('encuadre', None)
    hasta = funciones_crear_ia._hasta(post.get('hasta'))
    from . import musica_crear_ia
    try:
        mp4 = crear_con_ia.video_final(usuario, ruta, base, textos, diseno, 'video', hasta=hasta)
        if post.get('musica'):
            mp4 = musica_crear_ia.mezclar(usuario, mp4, post.get('musica'))
    except ErrorIA as ex:
        raise ValueError(str(ex)) from None
    datos = _datos_pieza(post, 'reel', cuentas, ahora, textos['titulo'])
    datos['origen_reel'] = 'subido'
    archivos = MultiValueDict({'video_subido': [SimpleUploadedFile('reel.mp4', mp4, content_type='video/mp4')]})
    form = planificador.PiezaForm(datos, archivos, usuario=usuario, pieza=None, ahora=ahora)
    _validar(form)
    arte = {**crear_con_ia.datos_arte(json.dumps(textos_crudos)), 'diseno': diseno, 'video_base': ruta, 'origen': modo}
    if hasta:
        arte['hasta'] = hasta
    if post.get('musica'):
        arte['musica'] = musica_crear_ia.para_arte(usuario, post.get('musica'))
    guardada = planificador.guardar(form, usuario, None, arte=arte, con_ia=True)
    return _cerrar_envio(usuario, guardada, post, [token])


def cambiar_tokens(datos, cambios):
    """Al duplicar un borrador, pone en las diapositivas, fotos y video del carrusel o del reel, y en el primer cuadro de
    «Generar video con IA» del tipo Video, los tokens de las copias; la tarea de video en curso no se copia."""
    if not isinstance(datos, dict) or not cambios:
        return datos
    carrusel = datos.get('carrusel') if isinstance(datos.get('carrusel'), dict) else {}
    for diapositiva in carrusel.get('diapositivas') or []:
        if isinstance(diapositiva, dict) and diapositiva.get('token') in cambios:
            diapositiva['token'] = cambios[diapositiva['token']]
    reel = datos.get('reel') if isinstance(datos.get('reel'), dict) else {}
    for campo in ('video', 'cuadro'):
        if reel.get(campo) in cambios:
            reel[campo] = cambios[reel[campo]]
    if isinstance(reel.get('fotos'), list):
        reel['fotos'] = [cambios.get(t, t) for t in reel['fotos']]
    if reel:
        reel['tarea'] = None
    generar = datos.get('generar_video') if isinstance(datos.get('generar_video'), dict) else {}
    if generar:
        generar['cuadro'] = cambios.get(generar.get('cuadro') or '', '')
        generar['tarea'] = None
    return datos
