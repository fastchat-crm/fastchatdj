"""«Pedir a la IA un cambio en el video» en Crear con IA (tipo Video, con un video base subido o generado).

Flujo, siempre con la clave por defecto de VIDEO (`crm.claves_defecto`, la misma que da `crm.ia_disponible`):
  1. `pedir`: con permisos de quien crea con IA (dueño o supervisor de la marca) y los cortes de `ia_disponible` para
     VIDEO, toma el cuadro del video en el segundo que se ve en el editor y crea la tarea del clip nuevo: video a video si
     el modelo de la clave lo hace (capacidad 'edita_video'; ningún modelo integrado hoy) o, si no, desde ese cuadro y
     el pedido (capacidad 'video_desde_imagen': MiniMax H3 y Kling 2.6 Pro de Magnific). La duración es la del video
     base o la más cercana que acepta el modelo. Es una llamada corta: no espera el clip.
  2. La tarea queda en `whatsapp.estado_compartido` (una por persona a la vez, con vencimiento). El navegador pregunta
     su estado cada pocos segundos (`estado`): como la prueba de video de Configurar IA (`crm/prueba_video.py`), cada
     pregunta hace a lo sumo una consulta corta al proveedor, con un freno entre consultas.
  3. Al terminar, se registra el consumo una sola vez (`reel_clip._registrar_consumo`), se descarga el MP4 (solo desde
     los hosts del proveedor, con tope de tamaño y tiempo), se revisa con ffprobe y queda como una variante más de video
     (`crear_con_ia`: token con su primer cuadro y la ruta del video en `planificador/video_base/`). El video base de la
     pieza NO cambia: lo cambia la pantalla solo cuando la persona pulsa «Usar». Mientras tanto la variante queda en el
     borrador.
Nunca se muestran al cliente claves, modelos ni costos; el administrador de la plataforma ve el costo estimado.
Ver .ai/docs/planificador_contenido.md § «Pedir a la IA».
"""
import logging
import os
import secrets
import shutil
import tempfile
import time

from . import crear_con_ia, estado_compartido

logger = logging.getLogger(__name__)

VIGENCIA_SEG = 2 * 3600
ESPERA_MAX_SEG = 20 * 60
SEGUNDOS_ENTRE_CONSULTAS = 5
SEGUNDOS_MINIMO, SEGUNDOS_MAXIMO = 4, 10
SEGUNDOS_SIN_DURACION = 5
GENERANDO, LISTO, ERROR = 'generando', 'listo', 'error'
TEXTO_SIN_VIDEO = 'Sube o elige un video antes de pedir un cambio con IA.'
TEXTO_SIN_PEDIDO = 'Cuenta qué quieres cambiar en el video.'
TEXTO_EN_CURSO = 'Ya se está generando un cambio en tu video: espera a que termine.'
TEXTO_CLAVE_NO_SIRVE = ('La IA de video de la plataforma no puede partir de tu video por ahora. Avisa al administrador '
                        'de la plataforma.')
TEXTO_FALLO = 'No se pudo generar el video. Inténtalo de nuevo en unos minutos.'
TEXTO_CONTENIDO = 'El proveedor rechazó el pedido por su contenido. Prueba con otras palabras.'
TEXTO_TARDO = 'El video tardó demasiado y se canceló. Inténtalo de nuevo.'
TEXTO_DESCARGA = 'El video se generó, pero no se pudo descargar. Inténtalo de nuevo.'
TEXTO_NO_ENCONTRADO = 'Ese cambio de video ya no está disponible.'
PEDIDOS = ('Más movimiento', 'Cámara lenta', 'Acercar la cámara', 'De noche')


def _llave(usuario, id_cambio):
    return f'crear_ia:video_ia:{usuario.pk}:{id_cambio}'


def _llave_en_curso(usuario):
    return f'crear_ia:video_ia:en_curso:{usuario.pk}'


def _ruta_absoluta(ruta):
    from django.core.files.storage import default_storage
    return default_storage.path(ruta)


def segundos_para(modelo, duracion):
    """Segundos del clip nuevo: la duración del video base o la más cercana que acepta el modelo (Kling: 5 o 10;
    MiniMax H3: de 4 a 10, para acotar el costo)."""
    from agents_ai.providers import magnific
    segundos = int(round(duracion)) if duracion else SEGUNDOS_SIN_DURACION
    if (modelo or '').strip() == magnific.MODELO_VIDEO:
        return magnific.duracion_video(segundos)
    return min(max(segundos, SEGUNDOS_MINIMO), SEGUNDOS_MAXIMO)


def texto_pasara(admin=False):
    """«Esto es lo que pasará» antes de pedir el cambio. Al administrador de la plataforma le suma el costo estimado de un
    clip de 5 s con la clave por defecto de VIDEO; al cliente, que usa su saldo de IA."""
    from crm import claves_defecto, ia_disponible
    from whatsapp import reel_clip
    texto = ('Se generará 1 clip de video nuevo con IA, de la duración de tu video o la más cercana posible (de 4 a 10 s), '
             'a partir del cuadro que ves y tu pedido. Tarda unos minutos y puedes seguir trabajando. Tu video no cambia '
             'hasta que pulses «Usar».')
    if not admin:
        return texto + ' Cuenta para el tope de IA del mes.'
    try:
        clave = ia_disponible.clave_de(claves_defecto.VIDEO)[0]
    except Exception:
        clave = None
    costo = reel_clip.costo_texto(clave, SEGUNDOS_SIN_DURACION) if clave is not None else ''
    return texto + (f' Costo estimado: ≈{costo} USD por un clip de {SEGUNDOS_SIN_DURACION} s, que se suma al consumo '
                    f'de IA del cliente.' if costo else ' Se suma al consumo de IA del cliente.')


def video_base_de_pieza(pieza):
    """Ruta del video base de una pieza hecha en Crear con IA (al reabrirla no hay variante con token), o ''."""
    ruta = str(((getattr(pieza, 'datos_ia', None) or {}).get('arte') or {}).get('video_base') or '')
    return ruta if ruta.startswith(crear_con_ia.DIR_VIDEOS_BASE + '/') and '..' not in ruta else ''


def pedir(usuario, token, segundo, pedido, pieza=None):
    """Crea la tarea del clip nuevo para el video base de la variante `token` (o, al reabrir una pieza que la persona
    puede tocar, el de esa pieza) y devuelve {id, segundos}. Lanza `crear_con_ia.ErrorIA` (aviso en español)."""
    from agents_ai import generacion_video as video
    from agents_ai.providers.capacidades import edita_video, video_desde_imagen
    from crm import claves_defecto, ia_disponible
    from crm import equipos_marca_motor as motor
    from whatsapp import arte_video, reel_clip
    pedido = motor.limpiar_dato(pedido, crear_con_ia.MAX_PEDIDO_ELEMENTO)
    if not pedido:
        raise crear_con_ia.ErrorIA(TEXTO_SIN_PEDIDO)
    ruta = crear_con_ia.video_de_variante(usuario, token) or (video_base_de_pieza(pieza) if pieza is not None else '')
    if not ruta:
        raise crear_con_ia.ErrorIA(TEXTO_SIN_VIDEO)
    perfil, _marca_equipo, _base = crear_con_ia._marca_y_permiso(usuario, [])
    estado = ia_disponible.estado(perfil.pk, claves_defecto.VIDEO, fresco=True)
    if not estado.ok:
        raise crear_con_ia.ErrorIA(ia_disponible.texto(estado), estado=estado)
    clave = estado.clave
    if edita_video(clave.modelo) or not video_desde_imagen(clave.modelo):
        raise crear_con_ia.ErrorIA(TEXTO_CLAVE_NO_SIRVE)
    try:
        segundo = min(max(float(segundo or 0), 0.0), 600.0)
    except (TypeError, ValueError):
        segundo = 0.0
    absoluta = _ruta_absoluta(ruta)
    try:
        cuadro = crear_con_ia._imagen_para_editar(arte_video.cuadro(absoluta, segundo))
    except arte_video.ErrorVideo as ex:
        raise crear_con_ia.ErrorIA(str(ex)) from None
    segundos = segundos_para(clave.modelo, reel_clip.sondear_video(absoluta))
    id_cambio = secrets.token_hex(8)
    if not estado_compartido.add(_llave_en_curso(usuario), id_cambio, ESPERA_MAX_SEG):
        raise crear_con_ia.ErrorIA(TEXTO_EN_CURSO)
    prompt = (f'Keep the same scene, subject and style as the first frame. Change requested by the user (in Spanish): '
              f'«{pedido}». No text, no captions, no logos.')
    try:
        with ia_disponible.autorizar(perfil.pk, claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
            tarea = video.crear_tarea(clave, prompt, segundos, reel_clip.RESOLUCION, '9:16', imagen_inicial=cuadro)
    except video.ErrorVideo as error:
        estado_compartido.delete(_llave_en_curso(usuario))
        logger.warning('Crear con IA: no se pudo pedir el cambio de video (%s)', error.categoria)
        raise crear_con_ia.ErrorIA(TEXTO_CONTENIDO if error.categoria == 'contenido' else TEXTO_FALLO) from None
    estado_compartido.set(_llave(usuario, id_cambio), {
        'id': id_cambio, 'tarea': tarea, 'clave': clave.pk, 'modelo': clave.modelo, 'perfil': perfil.pk,
        'duracion': segundos, 'inicio': time.time(), 'estado': GENERANDO, 'token': '', 'motivo': ''}, ttl=VIGENCIA_SEG)
    return {'id': id_cambio, 'segundos': segundos}


def _cerrar(usuario, cambio, **cambios):
    cambio = {**cambio, **cambios}
    estado_compartido.set(_llave(usuario, cambio['id']), cambio, ttl=VIGENCIA_SEG)
    if estado_compartido.get(_llave_en_curso(usuario)) == cambio['id']:
        estado_compartido.delete(_llave_en_curso(usuario))
    return cambio


def _descargar(clave, enlace, destino):
    """True si el MP4 del proveedor quedó entero en `destino` (MiniMax por `reel_clip.descargar`; Magnific con su propio
    cliente, que solo baja de sus dominios)."""
    from agents_ai.providers import magnific
    from whatsapp import reel_clip
    if not magnific.es_de_magnific(clave):
        return reel_clip.descargar(enlace, destino)
    try:
        crudo = magnific.descargar(enlace, clave.descripcion)
    except magnific.ErrorMagnific:
        return False
    with open(destino, 'wb') as archivo:
        archivo.write(crudo)
    return True


def _guardar_resultado(usuario, ruta_mp4):
    """Guarda el MP4 como video base y lo deja como variante (token con su primer cuadro). Devuelve el token."""
    from django.core.files import File
    from django.core.files.storage import default_storage
    from whatsapp import arte_video
    with open(ruta_mp4, 'rb') as archivo:
        ruta = default_storage.save(f'{crear_con_ia.DIR_VIDEOS_BASE}/{secrets.token_hex(16)}.mp4', File(archivo))
    try:
        jpeg = arte_video.cuadro(default_storage.path(ruta))
    except arte_video.ErrorVideo:
        default_storage.delete(ruta)
        raise
    token = secrets.token_urlsafe(18)
    crear_con_ia.recordar_variante(usuario, token, jpeg, 'video', (), ruta)
    return token


def _respuesta(usuario, cambio):
    from django.core.files.storage import default_storage
    salida = {'id': cambio['id'], 'estado': cambio['estado'], 'segundos': cambio.get('duracion'),
              'transcurrido': int(max(0, time.time() - float(cambio.get('inicio') or 0)))}
    if cambio['estado'] == LISTO and cambio.get('token'):
        ruta = crear_con_ia.video_de_variante(usuario, cambio['token'])
        salida.update({'token': cambio['token'], 'video': default_storage.url(ruta) if ruta else ''})
    if cambio['estado'] == ERROR:
        salida['message'] = cambio.get('motivo') or TEXTO_FALLO
    return salida


def estado(usuario, id_cambio, ahora=None, descargar_clip=None, sondear=None):
    """Estado del cambio `id_cambio` de `usuario`: {id, estado (generando, listo o error), segundos, transcurrido, y al
    terminar token y video, o el aviso}. Hace a lo sumo una consulta corta al proveedor cada `SEGUNDOS_ENTRE_CONSULTAS`."""
    from agents_ai import generacion_video as video
    from crm import claves_defecto, ia_disponible
    from crm.models import ApiKeyIA
    from whatsapp import reel_clip
    if not isinstance(id_cambio, str) or not id_cambio.isalnum() or len(id_cambio) > 32:
        raise crear_con_ia.ErrorIA(TEXTO_NO_ENCONTRADO)
    cambio = estado_compartido.get(_llave(usuario, id_cambio))
    if not isinstance(cambio, dict) or cambio.get('id') != id_cambio:
        raise crear_con_ia.ErrorIA(TEXTO_NO_ENCONTRADO)
    if cambio['estado'] != GENERANDO:
        return _respuesta(usuario, cambio)
    if not estado_compartido.add(f'{_llave(usuario, id_cambio)}:consulta', 1, SEGUNDOS_ENTRE_CONSULTAS):
        return _respuesta(usuario, cambio)
    ahora = ahora or time.time()
    vencido = ahora - float(cambio.get('inicio') or 0) > ESPERA_MAX_SEG
    clave = ApiKeyIA.objects.filter(pk=cambio.get('clave'), status=True).first()
    if clave is None or clave.modelo != cambio.get('modelo'):
        return _respuesta(usuario, _cerrar(usuario, cambio, estado=ERROR, motivo=TEXTO_FALLO))
    try:
        with ia_disponible.autorizar(cambio.get('perfil'), claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
            situacion, enlace = video.consultar_tarea(clave, cambio['tarea'])
    except video.ErrorVideo as error:
        if error.categoria in ('conexion', 'cuota') and not vencido:
            return _respuesta(usuario, cambio)
        motivo = TEXTO_CONTENIDO if error.categoria == 'contenido' else TEXTO_FALLO
        return _respuesta(usuario, _cerrar(usuario, cambio, estado=ERROR, motivo=motivo))
    if situacion == 'en_curso':
        if vencido:
            return _respuesta(usuario, _cerrar(usuario, cambio, estado=ERROR, motivo=TEXTO_TARDO))
        return _respuesta(usuario, cambio)
    reel_clip._registrar_consumo(cambio)
    carpeta = tempfile.mkdtemp(prefix='crear_ia_video_')
    try:
        ruta = os.path.join(carpeta, 'clip.mp4')
        if not (descargar_clip or _descargar)(clave, enlace, ruta) or (sondear or reel_clip.sondear_video)(ruta) is None:
            return _respuesta(usuario, _cerrar(usuario, cambio, estado=ERROR, motivo=TEXTO_DESCARGA))
        try:
            token = _guardar_resultado(usuario, ruta)
        except Exception:
            logger.exception('Crear con IA: no se pudo guardar el clip del cambio de video %s', id_cambio)
            return _respuesta(usuario, _cerrar(usuario, cambio, estado=ERROR, motivo=TEXTO_DESCARGA))
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)
    return _respuesta(usuario, _cerrar(usuario, cambio, estado=LISTO, token=token))

