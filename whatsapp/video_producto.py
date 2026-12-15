"""«Video con tu producto» de Generar con IA: de 1 a 4 fotos del producto (de Material de la empresa, de las vistas de
Ángulos o subidas) como imágenes de referencia de Seedance 2.5 Pro (Magnific, 720p), con la cámara elegida con botones en
palabras simples, la duración, la proporción de la red y, si la persona quiere, el sonido nativo.

Lo que no es de la petición web: la vista es `whatsapp/view_crear_con_ia.py` (acción `video_producto`; el estado del clip se
pregunta con `ia_video_estado`, igual que cualquier video con IA) y la pantalla es `_crear_ia_producto_video.html` con
`static/js/whatsapp/crear_ia_producto_video.js`. El motor está en `agents_ai/generacion_video.crear_tarea_referencias` y
`agents_ai/providers/magnific.cuerpo_seedance`.

El clip pasa por el mismo camino de siempre (`cambio_video_ia`): la tarea queda en el estado compartido con su borrador y su
destino, la navegador la sigue y, si la persona se fue, el cron `sondear_generaciones_ia.py` la termina y avisa; el consumo se
registra al terminar con el modelo real (`magnific.MODELO_SEEDANCE`, unidad segundo) y el resultado queda en el borrador como
video, con «Editar video» disponible. Solo con una clave de video de Magnific: con otra el bloque queda deshabilitado con su aviso y
Kling o MiniMax siguen como hoy. Nunca se muestran al cliente claves, modelos ni costos.
Ver .ai/docs/planificador_contenido.md § Video con tu producto.
"""
import json
import logging
import secrets

from . import angulos_producto, cambio_video_ia, crear_con_ia, estado_compartido
from .crear_con_ia import ErrorIA

logger = logging.getLogger(__name__)

CAMARAS = (
    ('fija', 'Fija', ''),
    ('acercarse', 'Acercarse', 'pushIn'),
    ('alejarse', 'Alejarse', 'pullOut'),
    ('girar', 'Girar alrededor', 'orbitRight'),
    ('paneo_izquierda', 'Paneo a la izquierda', 'panLeft'),
    ('paneo_derecha', 'Paneo a la derecha', 'panRight'),
    ('subir', 'Subir', 'craneUp'),
    ('seguir', 'Seguir al producto', 'headTracking'),
    ('mano', 'Cámara en mano', 'handheld'),
)
FRASE_CAMARA = {
    'fija': 'The camera stays completely still on a tripod.',
    'acercarse': 'The camera slowly moves closer to the product.',
    'alejarse': 'The camera slowly pulls back from the product.',
    'girar': 'The camera orbits smoothly around the product.',
    'paneo_izquierda': 'The camera pans slowly to the left.',
    'paneo_derecha': 'The camera pans slowly to the right.',
    'subir': 'The camera rises smoothly upward.',
    'seguir': 'The camera follows and tracks the product.',
    'mano': 'Natural handheld camera movement.',
}
DURACIONES = (5, 10, 15)
PROPORCIONES = (('9:16', 'Vertical 9:16 · Reels, TikTok e Historias'), ('4:5', 'Feed 4:5 · Instagram y Facebook'),
                ('1:1', 'Cuadrado 1:1'), ('16:9', 'Horizontal 16:9 · YouTube'))
MAX_FOTOS = 4
MAX_ESCENA = 400
DESTINOS = ('generar_video', 'reel')
TEXTO_CLAVE_NO_SIRVE = ('El video con tu producto necesita la IA de video de Magnific, que no está disponible por ahora. '
                        'Avisa al administrador de la plataforma.')
TEXTO_SIN_FOTOS = f'Elige de 1 a {MAX_FOTOS} fotos de tu producto.'
TEXTO_MUCHAS_FOTOS = f'Puedes usar hasta {MAX_FOTOS} fotos del producto.'
TEXTO_PEDIDO = 'Elige la cámara, la duración y la proporción del video.'
TEXTO_PASARA = ('Se generará 1 clip de {segundos} s con IA a partir de {fotos}: tu producto igual que en las fotos, con la cámara '
                '«{camara}»{sonido}. Tarda unos minutos y puedes seguir trabajando. El clip queda en tu borrador y nada se '
                'publica hasta que lo uses. Cuenta para el tope de IA del mes.')


def _clave_de_video():
    from crm import claves_defecto, ia_disponible
    try:
        return ia_disponible.clave_de(claves_defecto.VIDEO)[0]
    except Exception:
        return None


def contexto(usuario, admin=False):
    """Lo que pinta «Tu producto en el video»: cámaras, duraciones, proporciones, productos de Material de la empresa, si la
    clave de video de la plataforma sirve (Magnific) y los textos de «esto es lo que pasará» (al superusuario, con el costo
    estimado por segundo)."""
    from agents_ai.providers import magnific
    from crm import costos_ia
    clave = _clave_de_video()
    sirve = clave is not None and magnific.es_de_magnific(clave)
    precio = costos_ia.precio_por_unidad(magnific.MODELO_SEEDANCE, 'segundo')
    from . import video_referencia
    return {'referencia': video_referencia.contexto(), 'camaras': [(c, n) for c, n, _p in CAMARAS], 'duraciones': list(DURACIONES), 'proporciones': list(PROPORCIONES),
            'productos': angulos_producto.productos_de(usuario), 'sirve': sirve, 'aviso': '' if sirve else TEXTO_CLAVE_NO_SIRVE,
            'maximo': MAX_FOTOS, 'pasara': TEXTO_PASARA, 've_costos': bool(admin),
            'precio_segundo': f'{precio:.4f}'.rstrip('0').rstrip('.') if admin and precio else '',
            'por_confirmar': bool(admin and costos_ia.precio_por_confirmar(magnific.MODELO_SEEDANCE))}


def _lista(crudo):
    try:
        datos = json.loads(crudo or '[]')
    except (TypeError, ValueError):
        return []
    return datos if isinstance(datos, list) else []


def referencias_de(usuario, perfil, fotos_crudo, productos_crudo):
    """JPEG (bytes, hasta 1440 px) de cada foto elegida: tokens de fotos subidas o de vistas de Ángulos (JSON con una lista) y
    ids de productos de Material de la empresa. Lanza `ErrorIA` si no hay ninguna o hay de más."""
    tokens = [str(t) for t in _lista(fotos_crudo) if isinstance(t, str)]
    productos = [str(p) for p in _lista(productos_crudo) if str(p).isdigit()]
    if len(tokens) + len(productos) > MAX_FOTOS:
        raise ErrorIA(TEXTO_MUCHAS_FOTOS)
    if not tokens and not productos:
        raise ErrorIA(TEXTO_SIN_FOTOS)
    salida = [angulos_producto.foto_de(usuario, perfil, token=t) for t in dict.fromkeys(tokens)]
    salida += [angulos_producto.foto_de(usuario, perfil, producto_id=p) for p in dict.fromkeys(productos)]
    return salida


def prompt_de(camara, escena, cantidad):
    refs = ' and '.join(f'@Image{i}' for i in range(1, cantidad + 1)) if cantidad > 1 else '@Image1'
    texto = (f'A professional product video. The product is exactly the one in {refs}: keep its shape, proportions, colors, '
             'materials and every label, logo and print identical, without inventing new parts. ')
    if escena:
        texto += f'Scene and style requested by the user (in Spanish): «{escena}». '
    else:
        texto += 'Clean, attractive setting with soft professional lighting. '
    return texto + FRASE_CAMARA[camara] + ' No text, no captions, no subtitles and no added logos.'


def pedir(usuario, fotos_crudo, productos_crudo, camara, segundos, proporcion, sonido=False, escena='', borrador=None,
          destino='generar_video', pieza_abierta=None, referencia='', modo='', desde=0, ref_segundos=10):
    """Crea la tarea del clip y la deja como un cambio de video (`cambio_video_ia.registrar`, con su `borrador` y `destino`).
    Devuelve {id, segundos}. Lanza `ErrorIA` (aviso en español, sin clave, modelo ni costo)."""
    from agents_ai import generacion_video as video
    from agents_ai.providers import magnific
    from crm import claves_defecto, ia_disponible
    from crm import equipos_marca_motor as motor
    claves = {c: p for c, _n, p in CAMARAS}
    try:
        segundos = int(segundos)
    except (TypeError, ValueError):
        segundos = 0
    if (not modo and camara not in claves) or segundos not in DURACIONES or proporcion not in dict(PROPORCIONES):
        raise ErrorIA(TEXTO_PEDIDO)
    escena = motor.limpiar_dato(escena, MAX_ESCENA)
    perfil, _marca_equipo, _base = crear_con_ia._marca_y_permiso(usuario, [])
    referencias = referencias_de(usuario, perfil, fotos_crudo, productos_crudo)
    estado = ia_disponible.estado(perfil.pk, claves_defecto.VIDEO, fresco=True)
    if not estado.ok:
        raise ErrorIA(ia_disponible.texto(estado), estado=estado)
    clave = estado.clave
    if not magnific.es_de_magnific(clave):
        raise ErrorIA(TEXTO_CLAVE_NO_SIRVE)
    if modo:
        from . import edicion_video, video_referencia
        fuente = str(referencia or '')
        origen = (edicion_video.ruta_absoluta(usuario, fuente) if edicion_video.RE_FUENTE.match(fuente)
                  and fuente.rsplit('.', 1)[-1] in edicion_video.EXTENSIONES_VIDEO else '')
        if not origen:
            raise ErrorIA(video_referencia.TEXTO_SIN_REFERENCIA)
        return video_referencia.pedir_copia(usuario, perfil, clave, origen, modo, desde, ref_segundos, referencias, segundos, proporcion,
                                            bool(sonido), escena, borrador, destino if destino in DESTINOS else DESTINOS[0])
    id_cambio = secrets.token_hex(8)
    if not estado_compartido.add(cambio_video_ia._llave_en_curso(usuario), id_cambio, cambio_video_ia.ESPERA_MAX_SEG):
        raise ErrorIA(cambio_video_ia.TEXTO_EN_CURSO)
    try:
        with ia_disponible.autorizar(perfil.pk, claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
            tarea = video.crear_tarea_referencias(clave, prompt_de(camara, escena, len(referencias)), referencias, segundos,
                                                  proporcion, claves[camara], bool(sonido))
    except video.ErrorVideo as error:
        estado_compartido.delete(cambio_video_ia._llave_en_curso(usuario))
        logger.warning('Video con tu producto: no se pudo pedir el clip (%s)', error.categoria)
        raise ErrorIA(cambio_video_ia.TEXTO_CONTENIDO if error.categoria == 'contenido' else cambio_video_ia.TEXTO_FALLO) from None
    cambio_video_ia.registrar(usuario, id_cambio, {'tarea': tarea, 'clave': clave.pk, 'modelo': magnific.MODELO_SEEDANCE,
                                                   'modelo_clave': clave.modelo, 'modelo_tarea': magnific.MODELO_SEEDANCE,
                                                   'perfil': perfil.pk, 'duracion': segundos}, borrador,
                              destino if destino in DESTINOS else DESTINOS[0], pieza_abierta)
    return {'id': id_cambio, 'segundos': segundos}
