"""«Música» del Reel y del Video en «Generar con IA» (`/publicaciones/generar-con-ia/`, pedido del dueño 2026-12-10).

Tres opciones en la pantalla: «Sin música», «Subir música» y «Crear música con IA». Lo que no es de la petición web; la
vista es `whatsapp/view_crear_con_ia.py` (acciones `musica_subir` y `musica_ia`) y la pantalla, el parcial
`templates/whatsapp/planificador/_crear_ia_musica.html` con `static/js/whatsapp/crear_ia_referencias.js`.

- `guardar_subida`: la música propia pasa por la validación del Planificador (`planificador.validar_musica`: MP3 o M4A,
  hasta 15 MB, cabecera y ffprobe, hasta 10 minutos) y por la declaración de derechos; queda en `DIR_MUSICA` con un
  token que espera en el estado compartido (`TTL_MUSICA`), como las variantes de imagen; el borrador guarda su ruta y
  `buscar` la recupera de ahí si el token venció (`funciones_borradores_ia.musica_guardada`).
- `generar`: una pista instrumental con Google Lyria de Magnific (`agents_ai.providers.magnific.musica`, 30 s fijos).
  La clave es la de VIDEO o, si esa no es de Magnific, la de IMÁGENES (`clave_musica`), con los permisos de quien crea
  con IA, los cortes de `crm.ia_disponible`, los topes del cliente, un candado por marca y `MAX_MUSICAS_DIA` por
  persona. El audio descargado se convierte a M4A (AAC) con ffmpeg y se revisa con ffprobe. El consumo se registra una
  vez por pista (`registrar_consumo`: unidad «segundo», modelo `magnific.MODELO_MUSICA`, costo estimado en
  `crm/costos_ia.PRECIOS_USD_POR_UNIDAD`, sin confirmar); para los topes cuenta como 1 imagen.
- Al enviar: un reel con fotos lleva la pista en `PublicacionProgramada.musica` (`archivo_para_pieza`; el reel se arma
  en la cola con `whatsapp/reel.armar`, que ya la mezcla); un reel o un video con video (subido o hecho con IA) la lleva
  mezclada en el MP4 (`mezclar`: la música entra con fundido, se repite si el video es más largo, termina con fundido y
  el audio original, si existe, queda de fondo bajo; `comando_mezcla` es la orden de ffmpeg).
Nunca se muestran al cliente claves, modelos ni costos; el costo estimado solo lo ve el superusuario
(`consumos_crear_ia.puede_ver`). Ver .ai/docs/planificador_contenido.md § Referencias y música en Generar con IA.
"""
import logging
import os
import re
import secrets
import shutil
import subprocess
import tempfile

from . import crear_con_ia, estado_compartido
from .crear_con_ia import ErrorIA

logger = logging.getLogger(__name__)

DIR_MUSICA = 'planificador/musica_crear'
TTL_MUSICA = 2 * 3600
MAX_MUSICAS_DIA = 10
MAX_EFECTOS_DIA = 20
MAX_VOCES_DIA = 20
MAX_CARACTERES_VOZ = 1500
VOCES = {'mujer': ('Mujer', 'EXAVITQu4vr4xnSDxMaL'), 'hombre': ('Hombre', 'pNInz6obpgDQGcFmaJgB')}
TTL_DIA = 86400
TTL_CANDADO = 300
MAX_IDEA_PROMPT = 600
SEGUNDOS_MAX_PISTA = 120
TOPE_FFMPEG_SEG = 120
GRACIA_SEG = 10
VOLUMEN_MUSICA = 0.9
VOLUMEN_ORIGINAL = 0.25
FUNDIDO_ENTRADA, FUNDIDO_SALIDA = 0.5, 1.5
NOMBRE_IA = 'Música con IA'
ORIGEN_CONSUMO = 'contenido'
ANIMOS = {
    'alegre': ('Alegre', 'upbeat, cheerful and bright'),
    'tranquila': ('Tranquila', 'calm, warm and relaxed'),
    'elegante': ('Elegante', 'elegant, sophisticated and smooth'),
    'energica': ('Enérgica', 'energetic, driving and modern'),
}
EVITAR = 'vocals, singing, lyrics, speech, voice, distortion, harsh noise'
TEXTO_SIN_ARCHIVO = 'Elige el archivo de tu música.'
TEXTO_VENCIDA = 'La música elegida ya no está disponible: vuelve a subirla o a crearla.'
TEXTO_SIN_EFECTO = 'Describe el sonido que quieres, por ejemplo: «aplausos de un público pequeño».'
TEXTO_SIN_GUION = 'Escribe el guion de la voz en off o pide uno a la IA.'
TEXTO_GUION_LARGO = f'El guion de una pista llega hasta {MAX_CARACTERES_VOZ} caracteres: acórtalo o divídelo en dos pistas.'
TEXTO_NO_DISPONIBLE = 'La música con IA no está disponible por ahora. Puedes subir tu música.'
TEXTO_NO_DISPONIBLE_ADMIN = ('La música con IA usa Magnific: pon una clave de Magnific como clave de video o de imágenes '
                             'en Configurar IA.')
TEXTO_MUCHAS = 'Llegaste al máximo de audios con IA por hoy. Sube tu audio o vuelve mañana.'
TEXTO_GENERANDO = 'Ya se está creando un audio para tu marca. Espera a que termine.'
TEXTO_FALLO = 'No se pudo crear la música. Inténtalo de nuevo en unos minutos.'
TEXTO_CONTENIDO = 'El proveedor rechazó el pedido de música. Prueba con otra idea.'
TEXTO_MEZCLA = 'No se pudo poner la música en el video. Prueba con otra música o envíalo sin música.'
TEXTO_PASARA_EFECTO = ('Se crea con IA 1 efecto de sonido con la duración y la descripción que elijas (de 0,5 a 22 s). Puedes escucharlo '
                       'en la vista previa y moverlo o recortarlo en la línea de tiempo. Cuenta para el tope de IA del mes.')
TEXTO_PASARA_VOZ = ('Se crea con IA 1 voz en off que lee tu guion ({caracteres} caracteres, {bloques} bloques de 10; hasta '
                    + str(MAX_CARACTERES_VOZ) + ' por pista). Puedes escucharla en la vista previa y moverla en la línea de tiempo. '
                    'Cuenta para el tope de IA del mes.')
TEXTO_PASARA = ('Se crea con IA 1 pista instrumental de 30 s, sin voz, a partir de tu idea y el ánimo que elijas. Se '
                'recorta a la duración de tu video con un final suave (o se repite si el video es más largo). Puedes '
                'escucharla antes de enviar. Cuenta para el tope de IA del mes.')


def _llave(usuario, token):
    return f'crear_ia:musica:{usuario.pk}:{token}'


def _guardar(usuario, ruta, nombre, segundos, origen):
    token = secrets.token_urlsafe(18)
    estado_compartido.set(_llave(usuario, token), {'token': token, 'ruta': ruta, 'nombre': nombre,
                                                   'segundos': segundos, 'origen': origen}, ttl=TTL_MUSICA)
    return token


def buscar(usuario, token):
    """{ruta, nombre, segundos, origen} de la música `token` de `usuario`, o None (otro usuario, vencida o ruta rara).
    Si el token venció en el estado compartido, la busca en los borradores de esa persona
    (`funciones_borradores_ia.musica_guardada`)."""
    if not isinstance(token, str) or not crear_con_ia.RE_TOKEN.match(token):
        return None
    guardada = estado_compartido.get(_llave(usuario, token))
    if not isinstance(guardada, dict) or not secrets.compare_digest(str(guardada.get('token') or ''), token):
        from . import funciones_borradores_ia
        guardada = funciones_borradores_ia.musica_guardada(usuario, token)
    if not isinstance(guardada, dict):
        return None
    ruta = str(guardada.get('ruta') or '')
    if not ruta.startswith(DIR_MUSICA + '/') or '..' in ruta:
        return None
    return guardada


def _respuesta(usuario, token):
    from django.core.files.storage import default_storage
    guardada = buscar(usuario, token) or {}
    return {'token': token, 'nombre': guardada.get('nombre') or '', 'segundos': guardada.get('segundos') or 0,
            'url': default_storage.url(guardada['ruta']) if guardada.get('ruta') else ''}


def guardar_subida(usuario, archivo, derechos=False):
    """«Subir música»: valida como el Planificador (`planificador.validar_musica`) y pide la declaración de derechos.
    Devuelve {token, nombre, segundos, url}. Lanza `ErrorIA` con lo que hay que corregir."""
    from django.core.exceptions import ValidationError
    from django.core.files.storage import default_storage
    from . import planificador
    if archivo is None:
        raise ErrorIA(TEXTO_SIN_ARCHIVO)
    try:
        extension, segundos, nombre = planificador.validar_musica(archivo)
    except ValidationError as error:
        raise ErrorIA(' '.join(error.messages)) from None
    if not derechos:
        raise ErrorIA(planificador.TEXTO_FALTA_DERECHOS)
    crear_con_ia._marca_y_permiso(usuario, [])
    archivo.seek(0)
    ruta = default_storage.save(f'{DIR_MUSICA}/{secrets.token_hex(16)}.{extension}', archivo)
    return _respuesta(usuario, _guardar(usuario, ruta, nombre, segundos, 'subida'))


def clave_musica(perfil_id):
    """(función, clave, estado) para crear música: la clave por defecto de VIDEO si es de Magnific; si no, la de
    IMÁGENES si es de Magnific. Sin ninguna usable → (None, None, estado del último intento)."""
    from agents_ai.providers import magnific
    from crm import claves_defecto, ia_disponible
    ultimo = None
    for funcion in (claves_defecto.VIDEO, claves_defecto.IMAGENES):
        estado = ia_disponible.estado(perfil_id, funcion, fresco=True)
        if estado.ok and magnific.es_de_magnific(estado.clave):
            return funcion, estado.clave, estado
        ultimo = estado if ultimo is None or not estado.ok else ultimo
    return None, None, ultimo


def hay_clave():
    """True si la plataforma tiene una clave de Magnific como clave de video o de imágenes (sin mirar topes)."""
    from agents_ai.providers import magnific
    from crm import claves_defecto, ia_disponible
    for funcion in (claves_defecto.VIDEO, claves_defecto.IMAGENES):
        try:
            clave = ia_disponible.clave_de(funcion)[0]
        except Exception:
            clave = None
        if clave is not None and magnific.es_de_magnific(clave):
            return True
    return False


def animo(valor):
    return valor if valor in ANIMOS else 'alegre'


def prompt_musica(idea, animo_elegido, marca):
    """Prompt en inglés para Google Lyria: música instrumental de fondo para un video vertical corto, con el ánimo, la
    marca y la idea (en español, como dato)."""
    partes = [f'Instrumental background music for a short vertical social media video. Mood: '
              f'{ANIMOS[animo(animo_elegido)][1]}.']
    if getattr(marca, 'nombre', ''):
        partes.append(f'For the brand {marca.nombre}' + (f' ({marca.industria})' if getattr(marca, 'industria', '') else '')
                      + '.')
    if idea:
        partes.append(f'What the video is about (in Spanish): «{idea[:MAX_IDEA_PROMPT]}».')
    partes.append('Catchy, modern, clean mix with a steady tempo, a clear start and a smooth ending. No vocals, no '
                  'singing, no lyrics.')
    return ' '.join(partes)


def texto_pasara(usuario):
    """«Esto es lo que pasará» antes de crear la música; al superusuario le suma el costo estimado de una pista."""
    from agents_ai.providers import magnific
    from crm import costos_ia
    from . import consumos_crear_ia
    texto = TEXTO_PASARA
    if consumos_crear_ia.puede_ver(usuario):
        precio = costos_ia.precio_por_unidad(magnific.MODELO_MUSICA, 'segundo')
        if precio:
            texto += (f' Costo estimado: ≈{consumos_crear_ia.dinero(precio * magnific.SEGUNDOS_MUSICA)} por pista '
                      f'(sin confirmar), que se suma al consumo de IA del cliente.')
    return texto


def texto_pasara_efecto(usuario):
    """«Esto es lo que pasará» antes de crear un efecto de sonido; al superusuario le suma el costo estimado por segundo."""
    from agents_ai.providers import magnific
    from crm import costos_ia
    from . import consumos_crear_ia
    texto = TEXTO_PASARA_EFECTO
    if consumos_crear_ia.puede_ver(usuario):
        precio = costos_ia.precio_por_unidad(magnific.MODELO_EFECTO, 'segundo')
        if precio:
            texto += (f' Costo estimado: ≈{consumos_crear_ia.dinero(precio)} por segundo de sonido (sin confirmar), que se suma '
                      f'al consumo de IA del cliente.')
    return texto


def contexto(usuario, admin=False):
    """Lo que pinta el bloque «Música» (No / Sí → subir o crear con IA): si se puede crear con IA, su aviso, el «Esto es
    lo que pasará», el precio estimado de una pista (solo para quien ve costos; lo suma el «Esto es lo que pasará» del
    video), los ánimos y la declaración de derechos de la música subida."""
    from agents_ai.providers import magnific
    from crm import costos_ia
    from . import consumos_crear_ia, planificador
    disponible = hay_clave()
    aviso = '' if disponible else (TEXTO_NO_DISPONIBLE_ADMIN if admin else TEXTO_NO_DISPONIBLE)
    precio = costos_ia.precio_por_unidad(magnific.MODELO_MUSICA, 'segundo') if consumos_crear_ia.puede_ver(usuario) else None
    return {'disponible': disponible, 'aviso': aviso, 'pasara': texto_pasara(usuario), 'pasara_efecto': texto_pasara_efecto(usuario), 'pasara_voz': texto_pasara_voz(usuario), 'max_voz': MAX_CARACTERES_VOZ,
            'voces': [(clave, nombre) for clave, (nombre, _id) in VOCES.items()],
            'precio': round(precio * magnific.SEGUNDOS_MUSICA, 4) if precio else '',
            'animos': [(valor, nombre) for valor, (nombre, _p) in ANIMOS.items()],
            'derechos': planificador.TEXTO_DERECHOS, 'maximo_mb': planificador.MAXIMO_MUSICA_MB}


def _orden(base):
    orden = ['timeout', '-k', str(GRACIA_SEG), str(TOPE_FFMPEG_SEG)] if shutil.which('timeout') else []
    orden += ['nice', '-n', '19'] if shutil.which('nice') else []
    return orden + ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-threads', '2'] + base


def comando_audio(entrada, salida):
    """Orden de ffmpeg que deja la pista descargada como M4A (AAC 160 kb/s, 48 kHz, estéreo, sin video ni metadatos)."""
    return _orden(['-i', entrada, '-vn', '-map', '0:a:0', '-t', str(SEGUNDOS_MAX_PISTA), '-c:a', 'aac', '-b:a', '160k',
                   '-ar', '48000', '-ac', '2', '-map_metadata', '-1', '-movflags', '+faststart', salida])


def _correr(orden, ejecutar):
    try:
        resultado = ejecutar(orden, timeout=TOPE_FFMPEG_SEG + GRACIA_SEG + 5)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return getattr(resultado, 'returncode', 1) == 0


def _a_m4a(crudo, ejecutar=None, sondear=None):
    """(bytes M4A, segundos) de la pista descargada, o `ErrorIA` si no es audio."""
    from . import reel
    carpeta = tempfile.mkdtemp(prefix='crear_ia_musica_')
    try:
        entrada, salida = os.path.join(carpeta, 'pista'), os.path.join(carpeta, 'musica.m4a')
        with open(entrada, 'wb') as archivo:
            archivo.write(crudo)
        if not _correr(comando_audio(entrada, salida), ejecutar or reel.ejecutar_en_grupo) or not os.path.exists(salida):
            raise ErrorIA(TEXTO_FALLO)
        datos = (sondear or reel.sondear_audio)(salida)
        if datos is None:
            raise ErrorIA(TEXTO_FALLO)
        with open(salida, 'rb') as archivo:
            return archivo.read(), max(1, round(datos[1]))
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def registrar_consumo(clave, perfil_id, prompt, segundos, modelo=None, accion='generar_musica', detalle='pista de audio',
                      unidad_detalle='s'):
    """Consumo de una pista: unidad «segundo» con el modelo de música (su precio en `crm/costos_ia`); para los topes
    cuenta como 1 imagen (`generacion_imagen.tokens_por_imagen`). Nunca lanza."""
    from agents_ai import generacion_imagen
    from agents_ai.providers import magnific
    from crm.alertas_consumo import verificar_alerta_consumo
    from crm.models import ConsumoTokenIA
    try:
        tokens = generacion_imagen.tokens_por_imagen()
        extra = {'perfil_id': perfil_id} if perfil_id and any(
            f.name == 'perfil' for f in ConsumoTokenIA._meta.fields) else {}
        ConsumoTokenIA.objects.create(apikey=clave, tokens_entrada=0, tokens_salida=tokens, tokens_total=tokens,
                                      modelo=modelo or magnific.MODELO_MUSICA, origen=ORIGEN_CONSUMO, accion=accion,
                                      unidad='segundo', unidades=segundos, prompt_preview=str(prompt)[:300],
                                      prompt_full=str(prompt), respuesta_full=f'1 {detalle} de {segundos} {unidad_detalle}', **extra)
        verificar_alerta_consumo(clave, tokens)
    except Exception:
        logger.exception('Música con IA: no se pudo registrar el consumo de la key %s', getattr(clave, 'id', '?'))


def _informar_error(clave, error):
    from agents_ai import generacion_imagen
    categoria = 'error' if error.categoria == 'tarea' else error.categoria
    generacion_imagen._informar_error(clave, generacion_imagen.ErrorImagen(
        categoria if categoria in generacion_imagen.MENSAJES else 'error', error.codigo, proveedor='Magnific'),
        ORIGEN_CONSUMO)


def _generar_pista(usuario, idea, construir_prompt, pedir, modelo, segundos, nombre, accion, detalle, origen, evitar, convertir,
                   tope_dia, clave_dia, maximo_idea=None, unidad_detalle='s'):
    """Lo común de «Crear música con IA» y «Efecto de sonido con IA»: permisos, clave de Magnific (video o imágenes), cortes,
    topes del cliente, tope por persona al día, candado por marca, consumo con el modelo real y la pista guardada en M4A con su
    token. `construir_prompt(idea, marca)` arma el texto y `pedir(clave, prompt, evitar, uso=)` devuelve los bytes del audio."""
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage
    from agents_ai.providers import magnific
    from crm import claves_defecto, ia_disponible, topes_ia
    from crm import equipos_marca_motor as motor
    from core.crypto import descifrado_fallido
    idea = motor.limpiar_dato(idea, maximo_idea or crear_con_ia.MAX_IDEA)
    perfil, marca_equipo, _base = crear_con_ia._marca_y_permiso(usuario, [])
    funcion, clave, estado = clave_musica(perfil.pk)
    if clave is None:
        if estado is not None and not estado.ok and estado.causa != ia_disponible.SIN_CLAVE:
            raise ErrorIA(ia_disponible.texto(estado), estado=estado)
        raise ErrorIA(TEXTO_NO_DISPONIBLE)
    if descifrado_fallido(clave.descripcion):
        raise ErrorIA(TEXTO_FALLO)
    if topes_ia.evaluar_topes(claves=[clave], perfil_id=perfil.pk).cortar:
        raise ErrorIA(crear_con_ia.TEXTO_TOPE_IMAGEN)
    vueltas = f'crear_ia:{clave_dia}:{perfil.pk}:u{usuario.pk}'
    if estado_compartido.incr(vueltas, ttl=TTL_DIA) > tope_dia:
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)
        raise ErrorIA(TEXTO_MUCHAS)
    candado, dueno = f'crear_ia:musica_generando:{perfil.pk}', secrets.token_urlsafe(12)
    if not estado_compartido.add(candado, dueno, ttl=TTL_CANDADO):
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)
        raise ErrorIA(TEXTO_GENERANDO)
    prompt = construir_prompt(idea, motor.datos_de_marca(perfil, marca_equipo))
    uso = 'video' if funcion == claves_defecto.VIDEO else 'imagenes'
    try:
        with ia_disponible.autorizar(perfil.pk, funcion, ia_disponible.CANAL_CONTENIDO):
            crudo = pedir(clave.descripcion, prompt, evitar, uso=uso)
    except magnific.ErrorMagnific as error:
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)
        _informar_error(clave, error)
        raise ErrorIA(TEXTO_CONTENIDO if error.categoria == 'contenido' else TEXTO_FALLO) from None
    except Exception as error:
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)
        logger.warning('Audio con IA: no se pudo crear la pista (%s)', type(error).__name__)
        raise ErrorIA(TEXTO_FALLO) from None
    finally:
        if estado_compartido.get(candado) == dueno:
            estado_compartido.delete(candado)
    registrar_consumo(clave, perfil.pk, f'{prompt}\n\nEvitar: {evitar}' if evitar else prompt, segundos, modelo=modelo, accion=accion,
                      detalle=detalle, unidad_detalle=unidad_detalle)
    m4a, duracion = (convertir or _a_m4a)(crudo)
    ruta = default_storage.save(f'{DIR_MUSICA}/{secrets.token_hex(16)}.m4a', ContentFile(m4a))
    return _respuesta(usuario, _guardar(usuario, ruta, nombre, duracion, origen))


def generar(usuario, idea, animo_elegido='alegre', pedir_musica=None, convertir=None):
    """«Crear música con IA»: una pista instrumental de 30 s con Google Lyria (Magnific). Devuelve {token, nombre,
    segundos, url}. Lanza `ErrorIA` (aviso en español, sin clave, modelo ni costo)."""
    from agents_ai.providers import magnific
    return _generar_pista(
        usuario, idea, lambda texto, marca: prompt_musica(texto, animo_elegido, marca), pedir_musica or magnific.musica,
        magnific.MODELO_MUSICA, magnific.SEGUNDOS_MUSICA, NOMBRE_IA, 'generar_musica', 'pista de audio', 'ia', EVITAR, convertir,
        MAX_MUSICAS_DIA, 'musicas')


def generar_efecto(usuario, descripcion, segundos=5, bucle=False, pedir_efecto=None, convertir=None):
    """«Efecto de sonido con IA»: un efecto de `segundos` (0,5 a 22) a partir de lo que la persona describe, con Sound Effects
    de Magnific (misma clave que la música). Devuelve {token, nombre, segundos, url}. Lanza `ErrorIA`."""
    from agents_ai.providers import magnific
    minimo, maximo = magnific.SEGUNDOS_EFECTO
    try:
        duracion = round(min(max(float(str(segundos).replace(',', '.')), minimo), maximo), 1)
    except (TypeError, ValueError):
        duracion = 5.0
    if not ' '.join(str(descripcion or '').split()):
        raise ErrorIA(TEXTO_SIN_EFECTO)
    nombre = ' '.join(str(descripcion).split())[:40]

    def pedir(clave, prompt, _evitar, uso='video'):
        return (pedir_efecto or magnific.efecto)(clave, prompt, duracion, bool(bucle), uso=uso)

    return _generar_pista(usuario, descripcion, lambda texto, _marca: texto, pedir, magnific.MODELO_EFECTO, max(1, round(duracion)),
                          nombre, 'generar_efecto_sonido', 'efecto de sonido', 'efecto', '', convertir, MAX_EFECTOS_DIA, 'efectos')


def bloques_de_voz(guion):
    """Bloques de 10 caracteres que cobra Magnific (cada bloque empezado cuenta)."""
    return -(-len(guion) // 10)


def generar_voz(usuario, guion, voz='mujer', velocidad=1.0, pedir_voz=None, convertir=None):
    """«Voz en off con IA»: el guion leído con una voz de ElevenLabs por Magnific Voiceover (misma clave que la música).
    Hasta `MAX_CARACTERES_VOZ` caracteres por pista; velocidad de 0,7 a 1,2. Devuelve {token, nombre, segundos, url}."""
    from agents_ai.providers import magnific
    from crm import equipos_marca_motor as motor
    texto = motor.limpiar_dato(guion, MAX_CARACTERES_VOZ + 1)
    if not texto:
        raise ErrorIA(TEXTO_SIN_GUION)
    if len(texto) > MAX_CARACTERES_VOZ:
        raise ErrorIA(TEXTO_GUION_LARGO)
    voz_id = VOCES.get(voz, VOCES['mujer'])[1]
    minimo, maximo = magnific.VELOCIDAD_VOZ
    try:
        ritmo = round(min(max(float(str(velocidad).replace(',', '.')), minimo), maximo), 2)
    except (TypeError, ValueError):
        ritmo = 1.0

    def pedir(clave, prompt, _evitar, uso='video'):
        return (pedir_voz or magnific.voz)(clave, prompt, voz_id, ritmo, uso=uso)

    return _generar_pista(usuario, texto, lambda t, _marca: t, pedir, magnific.MODELO_VOZ, bloques_de_voz(texto),
                          'Voz: ' + texto[:30], 'generar_voz_en_off', 'voz en off', 'voz', '', convertir, MAX_VOCES_DIA, 'voces',
                          maximo_idea=MAX_CARACTERES_VOZ + 1, unidad_detalle='bloques')


def guion_con_ia(usuario, idea):
    """«Pedir guion a la IA»: un guion corto para leer en voz alta sobre la idea, con el Redactor de la marca (clave de textos).
    No gasta voz. Devuelve {guion}. Lanza `ErrorIA` o `ErrorMotor`."""
    import re as _re
    from crm import equipos_marca_motor as motor
    idea = motor.limpiar_dato(idea, crear_con_ia.MAX_IDEA)
    if not idea:
        raise ErrorIA('Cuéntale a la IA de qué trata tu video para que escriba el guion.')
    pedido = (f'Escribe el guion de una voz en off de unos 20 segundos para un video corto sobre: {idea}. Solo el texto que se '
              f'dice en voz alta, en español, sin emojis, sin hashtags, sin indicaciones de escena y de hasta 280 caracteres.')
    texto = crear_con_ia.proponer(usuario, [], pedido)['texto']
    limpio = _re.sub(r'[^\w\s.,;:¡!¿?()\-áéíóúüñÁÉÍÓÚÜÑ]', '', _re.sub(r'#\w+', '', texto))
    limpio = ' '.join(limpio.split())[:MAX_CARACTERES_VOZ]
    if not limpio:
        raise ErrorIA(crear_con_ia.TEXTO_SIN_PROPUESTA)
    return {'guion': limpio}


def texto_pasara_voz(usuario, caracteres=0):
    """«Esto es lo que pasará» antes de crear una voz en off; con el número de caracteres, y el costo solo al superusuario."""
    from agents_ai.providers import magnific
    from crm import costos_ia
    from . import consumos_crear_ia
    texto = TEXTO_PASARA_VOZ.format(caracteres=caracteres, bloques=bloques_de_voz('x' * caracteres))
    if consumos_crear_ia.puede_ver(usuario):
        precio = costos_ia.precio_por_unidad(magnific.MODELO_VOZ, 'segundo')
        if precio:
            texto += (f' Costo estimado: ≈{consumos_crear_ia.dinero(precio * bloques_de_voz("x" * caracteres))} (sin confirmar), '
                      f'que se suma al consumo de IA del cliente.')
    return texto


def archivo_para_pieza(usuario, token):
    """(archivo subido, nombre visible) de la música `token` para el formulario de la pieza (reel con fotos). Lanza
    `ValueError` si venció."""
    from django.core.files.storage import default_storage
    from django.core.files.uploadedfile import SimpleUploadedFile
    guardada = buscar(usuario, token)
    if guardada is None or not default_storage.exists(guardada['ruta']):
        raise ValueError(TEXTO_VENCIDA)
    extension = guardada['ruta'].rsplit('.', 1)[-1]
    nombre = re.sub(r'[^\w .()-]', '', os.path.splitext(guardada.get('nombre') or NOMBRE_IA)[0])[:60].strip() or 'musica'
    with default_storage.open(guardada['ruta'], 'rb') as archivo:
        contenido = archivo.read()
    tipo = 'audio/mpeg' if extension == 'mp3' else 'audio/mp4'
    return SimpleUploadedFile(f'{nombre}.{extension}', contenido, content_type=tipo), guardada.get('nombre') or NOMBRE_IA


def comando_mezcla(video, musica, salida, segundos, con_audio):
    """Orden de ffmpeg que pone la música en el MP4 sin volver a codificar el video: la música se repite si hace falta,
    entra con fundido, termina con fundido al final del video y, si el video trae audio, ese audio queda de fondo bajo
    (`VOLUMEN_ORIGINAL`)."""
    fin = max(segundos - FUNDIDO_SALIDA, 0)
    filtros = [f'[1:a]aformat=channel_layouts=stereo,atrim=duration={segundos:.3f},'
               f'afade=t=in:d={FUNDIDO_ENTRADA},afade=t=out:st={fin:.3f}:d={FUNDIDO_SALIDA},volume={VOLUMEN_MUSICA}'
               + ('[m]' if con_audio else '[a]')]
    if con_audio:
        filtros.append(f'[0:a]aformat=channel_layouts=stereo,volume={VOLUMEN_ORIGINAL}[o]')
        filtros.append('[m][o]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]')
    return _orden(['-i', video, '-stream_loop', '-1', '-i', musica, '-filter_complex', ';'.join(filtros),
                   '-map', '0:v:0', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '128k', '-ar', '48000',
                   '-t', f'{segundos:.3f}', '-shortest', '-movflags', '+faststart', '-map_metadata', '-1', salida])


def mezclar(usuario, mp4, token, ejecutar=None, sondear_video=None, sondear_audio=None):
    """MP4 (bytes) con la música `token` mezclada (ver `comando_mezcla`). Lanza `ErrorIA` si la música venció o
    ffmpeg falla."""
    from django.core.files.storage import default_storage
    from . import reel
    guardada = buscar(usuario, token)
    if guardada is None or not default_storage.exists(guardada['ruta']):
        raise ErrorIA(TEXTO_VENCIDA)
    carpeta = tempfile.mkdtemp(prefix='crear_ia_mezcla_')
    try:
        video, salida = os.path.join(carpeta, 'video.mp4'), os.path.join(carpeta, 'final.mp4')
        with open(video, 'wb') as archivo:
            archivo.write(mp4)
        medidas = (sondear_video or reel.sondear_video)(video)
        if medidas is None:
            raise ErrorIA(TEXTO_MEZCLA)
        con_audio = (sondear_audio or reel.sondear_audio)(video) is not None
        orden = comando_mezcla(video, default_storage.path(guardada['ruta']), salida, float(medidas['duracion']),
                               con_audio)
        if not _correr(orden, ejecutar or reel.ejecutar_en_grupo) or not os.path.exists(salida) or not os.path.getsize(salida):
            raise ErrorIA(TEXTO_MEZCLA)
        with open(salida, 'rb') as archivo:
            return archivo.read()
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def para_arte(usuario, token):
    """Lo que se guarda en `datos_ia['arte']['musica']` de la pieza: nombre, origen y segundos de la pista."""
    guardada = buscar(usuario, token) or {}
    return {c: guardada[c] for c in ('nombre', 'origen', 'segundos') if guardada.get(c)}
