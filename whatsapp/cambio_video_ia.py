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
  4. En segundo plano (pedido del dueño 2026-12-10: «si recargo o me voy, el video se pierde»): cada tarea, la de este
     cambio y la de animar una imagen (`crear_ia_carrusel_reel.animar_imagen`), se registra con `registrar`: recuerda su
     borrador (`borrador`) y dónde va el clip en él (`destino`: 'video_ia', 'generar_video' o 'reel'), y entra en el
     índice `LLAVE_PENDIENTES` (un conjunto en el estado compartido). El cron `cron_jobs/sondear_generaciones_ia.py`
     (`whatsapp/generaciones_ia_fondo.py`) recorre ese índice cada minuto con `avanzar`, lo mismo que hace la pregunta
     del navegador: quien llega primero cierra la tarea (candado `:procesando` y relectura), así el consumo y la descarga
     pasan una sola vez. Al cerrar, el clip o el aviso del error quedan en el borrador
     (`funciones_borradores_ia.unir_video`) y la tarea sale del índice.
Nunca se muestran al cliente claves, modelos ni costos; el administrador de la plataforma ve el costo estimado.
Ver .ai/docs/planificador_contenido.md § «Pedir a la IA» y § «Generaciones en segundo plano».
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
LLAVE_PENDIENTES = 'crear_ia:video_ia:pendientes'
DESTINOS = ('video_ia', 'generar_video', 'reel')
CANDADO_PROCESO_SEG = 5 * 60
LATIDO_SEG = 30


def _llave(usuario, id_cambio):
    return f'crear_ia:video_ia:{usuario.pk}:{id_cambio}'


def _llave_en_curso(usuario):
    return f'crear_ia:video_ia:en_curso:{usuario.pk}'


def _llave_pieza(usuario, pieza_id):
    return f'crear_ia:video_ia:pieza:{usuario.pk}:{pieza_id}'


def _miembro(usuario, id_cambio):
    return f'{usuario.pk}:{id_cambio}'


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
    from crm import claves_defecto, costos_ia, ia_disponible
    from whatsapp import reel_clip
    texto = ('Se generará 1 clip de video nuevo con IA, de la duración de tu video o la más cercana posible (de 4 a 10 s), '
             'a partir del cuadro que ves y tu pedido. Tarda unos minutos y puedes seguir trabajando. Tu video no cambia '
             'hasta que pulses «Usar».')
    try:
        clave = ia_disponible.clave_de(claves_defecto.VIDEO)[0]
    except Exception:
        clave = None
    from agents_ai.providers import magnific
    from . import video_referencia
    if clave is not None and magnific.es_de_magnific(clave) and video_referencia.disponible():
        texto = video_referencia.TEXTO_PASARA_CAMBIO.format(segundos='de 4 a 10', ref='10', maximo='20', fotos='')
        if not admin:
            return texto
        precio = costos_ia.precio_por_unidad(magnific.MODELO_SEEDANCE, 'segundo')
        return texto + (f' Costo estimado: hasta ≈{precio * 20:.2f} USD (sin confirmar), que se suma al consumo de IA del cliente.'.replace('.', ',', 1)
                        if precio else ' Se suma al consumo de IA del cliente.')
    if not admin:
        return texto + ' Cuenta para el tope de IA del mes.'
    costo = reel_clip.costo_texto(clave, SEGUNDOS_SIN_DURACION) if clave is not None else ''
    return texto + (f' Costo estimado: ≈{costo} USD por un clip de {SEGUNDOS_SIN_DURACION} s, que se suma al consumo '
                    f'de IA del cliente.' if costo else ' Se suma al consumo de IA del cliente.')


def video_base_de_pieza(pieza):
    """Ruta del video base de una pieza hecha en Crear con IA (al reabrirla no hay variante con token), o ''."""
    ruta = str(((getattr(pieza, 'datos_ia', None) or {}).get('arte') or {}).get('video_base') or '')
    return ruta if ruta.startswith(crear_con_ia.DIR_VIDEOS_BASE + '/') and '..' not in ruta else ''


def registrar(usuario, id_cambio, datos, borrador=None, destino='video_ia', pieza=None):
    """Guarda la tarea recién creada (`datos`: tarea, clave, modelo, perfil y duración) con su borrador, su destino y,
    si se pidió sobre una pieza reabierta, esa pieza; la suma al índice que revisa el cron. Devuelve la tarea."""
    cambio = {**datos, 'id': id_cambio, 'usuario': usuario.pk, 'borrador': int(borrador) if borrador else None,
              'destino': destino if destino in DESTINOS else DESTINOS[0], 'pieza': int(pieza) if pieza else None,
              'inicio': time.time(), 'estado': GENERANDO, 'token': '', 'motivo': ''}
    estado_compartido.set(_llave(usuario, id_cambio), cambio, ttl=VIGENCIA_SEG)
    estado_compartido.sumar_a_conjunto(LLAVE_PENDIENTES, _miembro(usuario, id_cambio), ttl=VIGENCIA_SEG)
    if cambio['pieza']:
        estado_compartido.set(_llave_pieza(usuario, cambio['pieza']), id_cambio, ttl=VIGENCIA_SEG)
    return cambio


def de_pieza(usuario, pieza_id):
    """{id, segundos} del cambio de video pedido sobre la pieza reabierta `pieza_id` que la pantalla aún no mostró
    (generándose o ya cerrado), para retomarlo al volver a abrirla; None si no hay."""
    id_cambio = estado_compartido.get(_llave_pieza(usuario, pieza_id)) if pieza_id else None
    cambio = estado_compartido.get(_llave(usuario, id_cambio)) if isinstance(id_cambio, str) else None
    if not isinstance(cambio, dict) or cambio.get('id') != id_cambio:
        return None
    return {'id': id_cambio, 'segundos': cambio.get('duracion') or 0}


def pedir(usuario, token, segundo, pedido, pieza=None, borrador=None, pieza_abierta=None, fotos=None, productos=None):
    """Crea la tarea del clip nuevo para el video base de la variante `token` (o, al reabrir una pieza que la persona
    puede tocar, el de esa pieza) y devuelve {id, segundos}. `borrador` es el borrador donde queda el clip y
    `pieza_abierta`, la pieza reabierta en el editor (sin borrador). Lanza `crear_con_ia.ErrorIA` (aviso en español)."""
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
    from agents_ai.providers import magnific
    from . import video_referencia
    if magnific.es_de_magnific(clave) and video_referencia.disponible():
        return video_referencia.cambiar_desde(usuario, perfil, clave, _ruta_absoluta(ruta), pedido, fotos, productos, borrador,
                                              pieza_abierta)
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
    registrar(usuario, id_cambio, {'tarea': tarea, 'clave': clave.pk, 'modelo': clave.modelo, 'perfil': perfil.pk,
                                   'duracion': segundos}, borrador, 'video_ia', pieza_abierta)
    return {'id': id_cambio, 'segundos': segundos}


def _cerrar(usuario, cambio, **cambios):
    """Deja la tarea en su estado final, suelta el turno de la persona, la saca del índice y pone el clip (o el aviso)
    en su borrador."""
    from . import funciones_borradores_ia
    cambio = {**cambio, **cambios}
    estado_compartido.set(_llave(usuario, cambio['id']), cambio, ttl=VIGENCIA_SEG)
    if estado_compartido.get(_llave_en_curso(usuario)) == cambio['id']:
        estado_compartido.delete(_llave_en_curso(usuario))
    estado_compartido.quitar_de_conjunto(LLAVE_PENDIENTES, _miembro(usuario, cambio['id']))
    if cambio.get('ref_tmp'):
        from . import video_referencia
        video_referencia.borrar_temporal(cambio['ref_tmp'])
    try:
        funciones_borradores_ia.unir_video(usuario, cambio)
    except Exception:
        logger.exception('Crear con IA: no se pudo poner el clip %s en su borrador', cambio['id'])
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
    """Guarda el MP4 como video base y lo deja como variante (token con su primer cuadro). Devuelve (token, ruta)."""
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
    return token, ruta


def _respuesta(usuario, cambio):
    from django.core.files.storage import default_storage
    salida = {'id': cambio['id'], 'estado': cambio['estado'], 'segundos': cambio.get('duracion'),
              'transcurrido': int(max(0, time.time() - float(cambio.get('inicio') or 0)))}
    if cambio['estado'] == LISTO and cambio.get('token'):
        ruta = cambio.get('video') or crear_con_ia.video_de_variante(usuario, cambio['token'])
        salida.update({'token': cambio['token'], 'video': default_storage.url(ruta) if ruta else ''})
    if cambio['estado'] == ERROR:
        salida['message'] = cambio.get('motivo') or TEXTO_FALLO
    return salida


def avanzar(usuario, id_cambio, ahora=None, descargar_clip=None, sondear=None):
    """Lo comparten la pregunta del navegador y el cron: (tarea, cerrada_aqui). Si la tarea sigue generándose hace a lo
    sumo una consulta corta al proveedor cada `SEGUNDOS_ENTRE_CONSULTAS`, con el candado `:procesando` y relectura,
    para que el consumo y la descarga pasen una sola vez aunque el navegador y el cron lleguen juntos. (None, False) si
    la tarea no existe o venció."""
    llave = _llave(usuario, id_cambio)
    cambio = estado_compartido.get(llave)
    if not isinstance(cambio, dict) or cambio.get('id') != id_cambio:
        return None, False
    if cambio['estado'] != GENERANDO or not estado_compartido.add(f'{llave}:consulta', 1, SEGUNDOS_ENTRE_CONSULTAS):
        return cambio, False
    dueno = secrets.token_hex(8)
    if not estado_compartido.add(f'{llave}:procesando', dueno, CANDADO_PROCESO_SEG):
        return cambio, False
    try:
        cambio = estado_compartido.get(llave)
        if not isinstance(cambio, dict) or cambio.get('estado') != GENERANDO:
            return cambio, False
        return _consultar(usuario, cambio, ahora, descargar_clip, sondear)
    finally:
        if estado_compartido.get(f'{llave}:procesando') == dueno:
            estado_compartido.delete(f'{llave}:procesando')


def _consultar(usuario, cambio, ahora, descargar_clip, sondear):
    from agents_ai import generacion_video as video
    from crm import claves_defecto, ia_disponible
    from crm.models import ApiKeyIA
    from whatsapp import consumos_crear_ia, reel_clip
    ahora = ahora or time.time()
    vencido = ahora - float(cambio.get('inicio') or 0) > ESPERA_MAX_SEG
    clave = ApiKeyIA.objects.filter(pk=cambio.get('clave'), status=True).first()
    if clave is None or clave.modelo != cambio.get('modelo_clave', cambio.get('modelo')):
        return _cerrar(usuario, cambio, estado=ERROR, motivo=TEXTO_FALLO), True
    try:
        with ia_disponible.autorizar(cambio.get('perfil'), claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
            situacion, enlace = video.consultar_tarea(clave, cambio['tarea'], cambio.get('modelo_tarea'))
    except video.ErrorVideo as error:
        if error.categoria in ('conexion', 'cuota') and not vencido:
            return cambio, False
        motivo = TEXTO_CONTENIDO if error.categoria == 'contenido' else TEXTO_FALLO
        return _cerrar(usuario, cambio, estado=ERROR, motivo=motivo), True
    if situacion == 'en_curso':
        if vencido:
            return _cerrar(usuario, cambio, estado=ERROR, motivo=TEXTO_TARDO), True
        return cambio, False
    antes = consumos_crear_ia.actuales()
    reel_clip._registrar_consumo(cambio)
    cambio = {**cambio, 'consumos': [i for i in consumos_crear_ia.actuales() if i not in antes]}
    carpeta = tempfile.mkdtemp(prefix='crear_ia_video_')
    try:
        ruta = os.path.join(carpeta, 'clip.mp4')
        if not (descargar_clip or _descargar)(clave, enlace, ruta) or (sondear or reel_clip.sondear_video)(ruta) is None:
            return _cerrar(usuario, cambio, estado=ERROR, motivo=TEXTO_DESCARGA), True
        try:
            token, ruta_video = _guardar_resultado(usuario, ruta)
        except Exception:
            logger.exception('Crear con IA: no se pudo guardar el clip del cambio de video %s', cambio['id'])
            return _cerrar(usuario, cambio, estado=ERROR, motivo=TEXTO_DESCARGA), True
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)
    return _cerrar(usuario, cambio, estado=LISTO, token=token, video=ruta_video), True


def mirando(usuario, id_cambio):
    """True si la pantalla preguntó por esa tarea hace menos de `LATIDO_SEG` (la persona sigue en la página)."""
    return bool(estado_compartido.get(f'{_llave(usuario, id_cambio)}:latido'))


def estado(usuario, id_cambio, ahora=None, descargar_clip=None, sondear=None):
    """Estado del cambio `id_cambio` de `usuario` para la pantalla: {id, estado (generando, listo o error), segundos,
    transcurrido, y al terminar token y video, o el aviso}. Deja el latido de que la persona está mirando (así el cron
    no le manda aviso) y avanza la tarea con `avanzar`."""
    if not isinstance(id_cambio, str) or not id_cambio.isalnum() or len(id_cambio) > 32:
        raise crear_con_ia.ErrorIA(TEXTO_NO_ENCONTRADO)
    estado_compartido.set(f'{_llave(usuario, id_cambio)}:latido', 1, LATIDO_SEG)
    cambio, _cerrada = avanzar(usuario, id_cambio, ahora, descargar_clip, sondear)
    if cambio is None:
        raise crear_con_ia.ErrorIA(TEXTO_NO_ENCONTRADO)
    if cambio['estado'] != GENERANDO and cambio.get('pieza'):
        estado_compartido.delete(_llave_pieza(usuario, cambio['pieza']))
    return _respuesta(usuario, cambio)
