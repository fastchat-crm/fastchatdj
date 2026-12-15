"""«Efecto con IA» en Editar video: un efecto visual de VFX de Magnific (grano de película, VHS, brillo suave…) sobre una escena o
sobre el video armado (pedido del dueño, 2026-12-16).

API (doc oficial https://docs.magnific.com/api-reference/video/vfx/overview.md): `POST /v1/ai/video/vfx` con `video` (URL https
pública), `filter_type` de 1 a 8 y `fps`; consulta `GET /v1/ai/video/vfx/{task-id}`; 0,017 USD por segundo. La doc v2 de la misma
herramienta dice «hasta 20 segundos y 200 MB»; la v1 no dice si conserva el audio, así que el audio original se vuelve a mezclar con
ffmpeg. Nunca se muestran al cliente claves, modelos, costos ni nombres técnicos de los efectos.

- Escena: el tramo usado del clip (`entrada`–`salida`, hasta 20 s) se recorta y normaliza (`video_referencia.preparar`, URL pública
  temporal), se pide el efecto y el resultado entra como un CLIP NUEVO en la carpeta de Editar video (con el audio original de ese
  tramo); la pantalla lo pone como fuente de la escena. El original no se borra y «Deshacer» vuelve a él.
- Todo el video: el MP4 de una versión armada (hasta 20 s) pasa por el mismo camino y el resultado entra como una versión nueva
  del borrador (`funciones_borradores_ia.unir_edicion`).
La tarea queda en el estado compartido (índice `LLAVE_PENDIENTES`), anotada en el borrador (`datos['efecto_tarea']`); la pregunta
del navegador y el cron `sondear_generaciones_ia.py` la avanzan con `avanzar`, el consumo se registra una vez con el modelo real
(`magnific.MODELO_VFX`, unidad segundo) y, si la persona no estaba mirando, el cron avisa. Un efecto en curso por persona y
`MAX_EFECTOS_DIA` por día. Ver .ai/docs/planificador_contenido.md § Efectos con IA en Editar video.
"""
import logging
import math
import os
import secrets
import shutil
import subprocess
import tempfile
import time

from . import crear_con_ia, estado_compartido, video_referencia
from .crear_con_ia import ErrorIA

logger = logging.getLogger(__name__)

EFECTOS = {
    'grano': ('Grano de película', 'Textura de cine clásico, con granito en toda la imagen.', 1),
    'movimiento': ('Desenfoque de movimiento', 'Un arrastre suave que da sensación de velocidad.', 2),
    'ojo_pez': ('Ojo de pez', 'Lente que curva la imagen, como en los videos de skate.', 3),
    'vhs': ('Cinta VHS', 'Aspecto retro de cinta de video con líneas y colores corridos.', 4),
    'temblor': ('Cámara temblorosa', 'Se ve como grabado a mano, con energía.', 5),
    'pantalla_antigua': ('Pantalla antigua', 'Baja resolución de monitor de los años 90.', 6),
    'brillo': ('Brillo suave', 'Las luces brillan y la imagen se vuelve soñadora.', 7),
    'destellos': ('Destellos de cine', 'Franjas de luz horizontales como en el cine panorámico.', 8),
}
MAX_SEGUNDOS = 20
MIN_SEGUNDOS = 1
MAX_EFECTOS_DIA = 20
TTL_DIA = 86400
VIGENCIA_SEG = 2 * 3600
ESPERA_MAX_SEG = 15 * 60
SEGUNDOS_ENTRE_CONSULTAS = 5
CANDADO_PROCESO_SEG = 5 * 60
LATIDO_SEG = 30
FPS = 30
MAX_BYTES_RESULTADO = 100 * 1024 * 1024
TOPE_FFMPEG_SEG = 120
GRACIA_FFMPEG_SEG = 10
GENERANDO, LISTO, ERROR = 'generando', 'listo', 'error'
LLAVE_PENDIENTES = 'crear_ia:efecto_video:pendientes'
TEXTO_CLAVE_NO_SIRVE = 'Los efectos con IA necesitan la IA de video de Magnific, que no está disponible por ahora. Avisa al administrador.'
TEXTO_EFECTO = 'Elige un efecto de la lista.'
TEXTO_SIN_VIDEO = 'No se encontró el video para aplicarle el efecto.'
TEXTO_MUY_CORTO = f'Elige un tramo de al menos {MIN_SEGUNDOS} segundo.'
TEXTO_MUY_LARGO = f'El efecto se aplica a tramos de hasta {MAX_SEGUNDOS} segundos: recorta la escena o el video.'
TEXTO_MUCHOS = 'Llegaste al máximo de efectos con IA por hoy. Vuelve mañana.'
TEXTO_EN_CURSO = 'Ya se está aplicando un efecto a tu video: espera a que termine.'
TEXTO_FALLO = 'No se pudo aplicar el efecto. Inténtalo de nuevo en unos minutos.'
TEXTO_CONTENIDO = 'El proveedor rechazó el video. Prueba con otro.'
TEXTO_DESCARGA = 'El efecto se aplicó, pero no se pudo descargar el video. Inténtalo de nuevo.'
TEXTO_TARDO = 'El efecto tardó demasiado y se canceló. Inténtalo de nuevo.'
TEXTO_NO_ENCONTRADO = 'Ese efecto ya no está disponible.'
TEXTO_PASARA = ('Se aplicará el efecto «{efecto}» con IA {donde}, {segundos} s. Se cobran {segundos} s. El resultado es un video nuevo: tu {original} '
                'no se borra y puedes volver a él con «Deshacer». Conserva el sonido original. Tarda unos minutos y puedes seguir '
                'trabajando. Cuenta para el tope de IA del mes.')


def _llave(usuario, id_tarea):
    return f'crear_ia:efecto_video:{usuario.pk}:{id_tarea}'


def _llave_en_curso(usuario):
    return f'crear_ia:efecto_video:en_curso:{usuario.pk}'


def _miembro(usuario, id_tarea):
    return f'{usuario.pk}:{id_tarea}'


def contexto(usuario, admin=False):
    """Lo que pinta «Efecto con IA»: la lista de efectos con nombre y descripción en español, si la clave de video sirve
    (Magnific) y el «esto es lo que pasará» con marcas que completa la pantalla; al superusuario, el precio por segundo."""
    from agents_ai.providers import magnific
    from crm import costos_ia
    from . import video_producto
    clave = video_producto._clave_de_video()
    sirve = clave is not None and magnific.es_de_magnific(clave) and video_referencia.disponible()
    precio = costos_ia.precio_por_unidad(magnific.MODELO_VFX, 'segundo')
    return {'efectos': [(c, n, d) for c, (n, d, _f) in EFECTOS.items()], 'sirve': sirve,
            'aviso': '' if sirve else TEXTO_CLAVE_NO_SIRVE, 'maximo': MAX_SEGUNDOS, 'pasara': TEXTO_PASARA, 've_costos': bool(admin),
            'precio_segundo': f'{precio:.4f}'.rstrip('0').rstrip('.') if admin and precio else '',
            'por_confirmar': bool(admin and costos_ia.precio_por_confirmar(magnific.MODELO_VFX))}


def _clave(perfil):
    from agents_ai.providers import magnific
    from crm import claves_defecto, ia_disponible
    estado = ia_disponible.estado(perfil.pk, claves_defecto.VIDEO, fresco=True)
    if not estado.ok:
        raise ErrorIA(ia_disponible.texto(estado), estado=estado)
    if not magnific.es_de_magnific(estado.clave) or not video_referencia.disponible():
        raise ErrorIA(TEXTO_CLAVE_NO_SIRVE)
    return estado.clave


def _crear(usuario, perfil, clave, origen, desde, segundos, efecto, modo, datos, borrador):
    """Lo común: recorta y normaliza el tramo, pide la tarea y la deja registrada. `datos` va tal cual en la tarea (origen de la
    escena o versión). Devuelve {id, segundos}."""
    from agents_ai import generacion_video as video
    from agents_ai.providers import magnific
    from crm import claves_defecto, ia_disponible
    if efecto not in EFECTOS:
        raise ErrorIA(TEXTO_EFECTO)
    segundos = float(segundos)
    if segundos < MIN_SEGUNDOS - 0.01:
        raise ErrorIA(TEXTO_MUY_CORTO)
    if segundos > MAX_SEGUNDOS + 0.01:
        raise ErrorIA(TEXTO_MUY_LARGO)
    vueltas = f'crear_ia:efectos_video:{perfil.pk}:u{usuario.pk}'
    if estado_compartido.incr(vueltas, ttl=TTL_DIA) > MAX_EFECTOS_DIA:
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)
        raise ErrorIA(TEXTO_MUCHOS)

    def devolver():
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)

    id_tarea = secrets.token_hex(8)
    if not estado_compartido.add(_llave_en_curso(usuario), id_tarea, ESPERA_MAX_SEG):
        devolver()
        raise ErrorIA(TEXTO_EN_CURSO)
    try:
        ruta, url, reales, _ancho, _alto = video_referencia.preparar(origen, desde, math.ceil(segundos), minimo=MIN_SEGUNDOS,
                                                                    maximo=MAX_SEGUNDOS)
    except ErrorIA:
        estado_compartido.delete(_llave_en_curso(usuario))
        devolver()
        raise
    try:
        with ia_disponible.autorizar(perfil.pk, claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
            tarea = video.crear_tarea_vfx(clave, url, EFECTOS[efecto][2], FPS)
    except video.ErrorVideo as error:
        estado_compartido.delete(_llave_en_curso(usuario))
        video_referencia.borrar_temporal(ruta)
        devolver()
        logger.warning('Efecto con IA: no se pudo pedir (%s)', error.categoria)
        raise ErrorIA(TEXTO_CONTENIDO if error.categoria == 'contenido' else TEXTO_FALLO) from None
    registro = {**datos, 'id': id_tarea, 'usuario': usuario.pk, 'tarea': tarea, 'clave': clave.pk, 'modelo': magnific.MODELO_VFX,
                'modelo_clave': clave.modelo, 'perfil': perfil.pk, 'modo': modo, 'efecto': efecto, 'origen_abs': origen,
                'desde': float(desde or 0), 'duracion': int(reales), 'ref_tmp': ruta, 'borrador': int(borrador) if borrador else None,
                'inicio': time.time(), 'estado': GENERANDO, 'motivo': ''}
    estado_compartido.set(_llave(usuario, id_tarea), registro, ttl=VIGENCIA_SEG)
    estado_compartido.sumar_a_conjunto(LLAVE_PENDIENTES, _miembro(usuario, id_tarea), ttl=VIGENCIA_SEG)
    return {'id': id_tarea, 'segundos': int(reales)}


def pedir_escena(usuario, fuente, entrada, salida, efecto, borrador=None):
    """Efecto sobre el tramo `entrada`–`salida` (segundos del clip) de la fuente `fuente` de Editar video."""
    from . import edicion_video
    perfil, _marca_equipo, _base = crear_con_ia._marca_y_permiso(usuario, [])
    fuente = str(fuente or '')
    origen = (edicion_video.ruta_absoluta(usuario, fuente) if edicion_video.RE_FUENTE.match(fuente)
              and fuente.rsplit('.', 1)[-1] in edicion_video.EXTENSIONES_VIDEO else '')
    if not origen:
        raise ErrorIA(TEXTO_SIN_VIDEO)
    try:
        entrada, salida = max(float(entrada), 0.0), float(salida)
    except (TypeError, ValueError):
        raise ErrorIA(TEXTO_MUY_CORTO) from None
    clave = _clave(perfil)
    return _crear(usuario, perfil, clave, origen, entrada, salida - entrada, efecto, 'escena',
                  {'origen': {'fuente': fuente, 'entrada': round(entrada, 2), 'salida': round(salida, 2)}}, borrador)


def pedir_todo(usuario, token, efecto, borrador=None):
    """Efecto sobre el MP4 de una versión armada (`token` de `edicion_versiones`), de hasta `MAX_SEGUNDOS`."""
    from django.core.files.storage import default_storage
    from . import edicion_video
    perfil, _marca_equipo, _base = crear_con_ia._marca_y_permiso(usuario, [])
    ruta = crear_con_ia.video_de_variante(usuario, str(token or ''))
    if not ruta or not default_storage.exists(ruta):
        raise ErrorIA(TEXTO_SIN_VIDEO)
    origen = default_storage.path(ruta)
    medidas = edicion_video.sondear_clip(origen)
    if medidas is None:
        raise ErrorIA(TEXTO_SIN_VIDEO)
    clave = _clave(perfil)
    return _crear(usuario, perfil, clave, origen, 0, medidas['duracion'], efecto, 'todo', {'origen': {'token': str(token)}}, borrador)


def _terminar(usuario, tarea, **cambios):
    tarea = {**tarea, **cambios}
    estado_compartido.set(_llave(usuario, tarea['id']), tarea, ttl=VIGENCIA_SEG)
    if estado_compartido.get(_llave_en_curso(usuario)) == tarea['id']:
        estado_compartido.delete(_llave_en_curso(usuario))
    estado_compartido.quitar_de_conjunto(LLAVE_PENDIENTES, _miembro(usuario, tarea['id']))
    video_referencia.borrar_temporal(tarea.get('ref_tmp'))
    return tarea


def _registrar_consumo(tarea):
    """Consumo una sola vez (marca en el estado compartido): unidad «segundo» con el modelo real de VFX."""
    from agents_ai import generacion_video as video
    from crm.alertas_consumo import verificar_alerta_consumo
    from crm.models import ApiKeyIA, ConsumoTokenIA
    if not estado_compartido.add(f'efecto_video:consumo:{tarea["tarea"]}', 1, 7 * 86400):
        return
    clave = ApiKeyIA.objects.filter(pk=tarea.get('clave')).first()
    if clave is None:
        return
    tokens = video.tokens_de_video(tarea['duracion'])
    extra = {'perfil_id': tarea['perfil']} if tarea.get('perfil') and any(f.name == 'perfil' for f in ConsumoTokenIA._meta.fields) else {}
    try:
        ConsumoTokenIA.objects.create(apikey=clave, tokens_entrada=0, tokens_salida=tokens, tokens_total=tokens, modelo=tarea['modelo'],
                                      origen='contenido', accion='generar_efecto_video', unidad='segundo',
                                      unidades=int(tarea['duracion']), prompt_preview=f'Efecto {tarea["efecto"]}', **extra)
        verificar_alerta_consumo(clave, tokens)
    except Exception:
        logger.exception('Efecto con IA: no se pudo registrar el consumo de la tarea %s', tarea['id'])


def comando_audio(efecto, original, desde, segundos, salida):
    """Une el video con efecto y el audio original del tramo (si lo tiene), con los topes de CPU de siempre."""
    return ['timeout', '-k', str(GRACIA_FFMPEG_SEG), str(TOPE_FFMPEG_SEG), 'nice', '-n', '19', 'ffmpeg', '-hide_banner', '-loglevel',
            'error', '-nostdin', '-y', '-threads', '2', '-i', efecto, '-ss', f'{desde:.2f}', '-t', f'{segundos:.2f}', '-i', original,
            '-map', '0:v:0', '-map', '1:a:0?', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '128k', '-shortest', '-movflags', '+faststart',
            '-map_metadata', '-1', salida]


def _con_audio(tarea, crudo, carpeta, ejecutar=subprocess.run):
    """Guarda el resultado y le mezcla el audio original; si el audio falla, queda el video del proveedor tal cual."""
    efecto, final = os.path.join(carpeta, 'efecto.mp4'), os.path.join(carpeta, 'final.mp4')
    with open(efecto, 'wb') as archivo:
        archivo.write(crudo)
    try:
        resultado = ejecutar(comando_audio(efecto, tarea['origen_abs'], tarea['desde'], tarea['duracion'], final),
                             timeout=TOPE_FFMPEG_SEG + GRACIA_FFMPEG_SEG + 5, capture_output=True, check=False, stdin=subprocess.DEVNULL)
        if getattr(resultado, 'returncode', 1) == 0 and os.path.exists(final) and os.path.getsize(final) > 0:
            return final
    except (OSError, subprocess.TimeoutExpired):
        logger.warning('Efecto con IA: no se pudo mezclar el audio original de la tarea %s', tarea['id'])
    return efecto


def _guardar_escena(usuario, ruta):
    from django.core.files.base import ContentFile
    from . import edicion_video
    with open(ruta, 'rb') as archivo:
        return edicion_video.guardar_subida(usuario, ContentFile(archivo.read(), name='efecto.mp4'))


def _guardar_todo(usuario, tarea, ruta):
    from django.core.files.storage import default_storage
    from . import edicion_video_cola, funciones_borradores_ia
    token, ruta_video = edicion_video_cola.guardar_video(usuario, ruta, tarea['duracion'])
    tarea = {**tarea, 'token': token, 'ruta': ruta_video, 'url': default_storage.url(ruta_video), 'segundos': tarea['duracion']}
    funciones_borradores_ia.unir_edicion(usuario, tarea)
    funciones_borradores_ia.cerrar_efecto(usuario, tarea.get('borrador'), tarea['id'])
    return tarea


def _consultar(usuario, tarea, ahora, descargar_clip, ejecutar):
    from agents_ai import generacion_video as video
    from crm import claves_defecto, ia_disponible
    from crm.models import ApiKeyIA
    from agents_ai.providers import magnific
    ahora = ahora or time.time()
    vencido = ahora - float(tarea.get('inicio') or 0) > ESPERA_MAX_SEG
    clave = ApiKeyIA.objects.filter(pk=tarea.get('clave'), status=True).first()
    if clave is None or clave.modelo != tarea.get('modelo_clave'):
        return _terminar(usuario, tarea, estado=ERROR, motivo=TEXTO_FALLO), True
    try:
        with ia_disponible.autorizar(tarea.get('perfil'), claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
            situacion, enlace = video.consultar_tarea(clave, tarea['tarea'], tarea['modelo'])
    except video.ErrorVideo as error:
        if error.categoria in ('conexion', 'cuota') and not vencido:
            return tarea, False
        return _terminar(usuario, tarea, estado=ERROR, motivo=TEXTO_CONTENIDO if error.categoria == 'contenido' else TEXTO_FALLO), True
    if situacion == 'en_curso':
        if vencido:
            return _terminar(usuario, tarea, estado=ERROR, motivo=TEXTO_TARDO), True
        return tarea, False
    from . import consumos_crear_ia
    antes = consumos_crear_ia.actuales()
    _registrar_consumo(tarea)
    tarea = {**tarea, 'consumos': [i for i in consumos_crear_ia.actuales() if i not in antes]}
    carpeta = tempfile.mkdtemp(prefix='efecto_video_')
    try:
        try:
            crudo = (descargar_clip or (lambda e, k: magnific.descargar(e, k, MAX_BYTES_RESULTADO)))(enlace, clave.descripcion)
        except magnific.ErrorMagnific:
            crudo = b''
        if not crudo:
            return _terminar(usuario, tarea, estado=ERROR, motivo=TEXTO_DESCARGA), True
        ruta = _con_audio(tarea, crudo, carpeta, ejecutar)
        try:
            if tarea['modo'] == 'escena':
                ficha = _guardar_escena(usuario, ruta)
                return _terminar(usuario, tarea, estado=LISTO, ficha=ficha), True
            tarea = _guardar_todo(usuario, tarea, ruta)
            return _terminar(usuario, tarea, estado=LISTO), True
        except ErrorIA:
            return _terminar(usuario, tarea, estado=ERROR, motivo=TEXTO_DESCARGA), True
        except Exception:
            logger.exception('Efecto con IA: no se pudo guardar el resultado de la tarea %s', tarea['id'])
            return _terminar(usuario, tarea, estado=ERROR, motivo=TEXTO_DESCARGA), True
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def avanzar(usuario, id_tarea, ahora=None, descargar_clip=None, ejecutar=subprocess.run):
    """Lo comparten la pregunta del navegador y el cron: (tarea, cerrada_aqui). A lo sumo una consulta corta cada
    `SEGUNDOS_ENTRE_CONSULTAS`, con candado y relectura para que el consumo y la descarga pasen una sola vez."""
    llave = _llave(usuario, id_tarea)
    tarea = estado_compartido.get(llave)
    if not isinstance(tarea, dict) or tarea.get('id') != id_tarea:
        return None, False
    if tarea['estado'] != GENERANDO or not estado_compartido.add(f'{llave}:consulta', 1, SEGUNDOS_ENTRE_CONSULTAS):
        return tarea, False
    dueno = secrets.token_hex(8)
    if not estado_compartido.add(f'{llave}:procesando', dueno, CANDADO_PROCESO_SEG):
        return tarea, False
    try:
        tarea = estado_compartido.get(llave)
        if not isinstance(tarea, dict) or tarea.get('estado') != GENERANDO:
            return tarea, False
        return _consultar(usuario, tarea, ahora, descargar_clip, ejecutar)
    finally:
        if estado_compartido.get(f'{llave}:procesando') == dueno:
            estado_compartido.delete(f'{llave}:procesando')


def mirando(usuario, id_tarea):
    return bool(estado_compartido.get(f'{_llave(usuario, id_tarea)}:latido'))


def estado(usuario, id_tarea, consumir=False, ahora=None, descargar_clip=None, ejecutar=subprocess.run):
    """Estado de la tarea para la pantalla: {id, estado, modo, origen, segundos, transcurrido} y, al terminar, `ficha` (escena) o
    `token` y `url` (todo el video), o `message`. Deja el latido y avanza la tarea; con `consumir` y la tarea de escena lista, la
    quita del borrador (la pantalla ya la aplicó)."""
    from django.core.files.storage import default_storage
    from . import funciones_borradores_ia
    if not isinstance(id_tarea, str) or not id_tarea.isalnum() or len(id_tarea) > 32:
        raise ErrorIA(TEXTO_NO_ENCONTRADO)
    estado_compartido.set(f'{_llave(usuario, id_tarea)}:latido', 1, LATIDO_SEG)
    tarea, _cerrada = avanzar(usuario, id_tarea, ahora, descargar_clip, ejecutar)
    if tarea is None:
        raise ErrorIA(TEXTO_NO_ENCONTRADO)
    salida = {'id': tarea['id'], 'estado': tarea['estado'], 'modo': tarea['modo'], 'origen': tarea.get('origen'),
              'segundos': tarea.get('duracion'), 'transcurrido': int(max(0, time.time() - float(tarea.get('inicio') or 0)))}
    if tarea['estado'] == LISTO and tarea['modo'] == 'escena':
        salida['ficha'] = tarea.get('ficha')
        if consumir:
            funciones_borradores_ia.cerrar_efecto(usuario, tarea.get('borrador'), tarea['id'])
    elif tarea['estado'] == LISTO:
        salida.update({'token': tarea.get('token'), 'url': tarea.get('url') or (default_storage.url(tarea['ruta']) if tarea.get('ruta') else '')})
    if tarea['estado'] == ERROR:
        salida['message'] = tarea.get('motivo') or TEXTO_FALLO
        if consumir:
            funciones_borradores_ia.cerrar_efecto(usuario, tarea.get('borrador'), tarea['id'])
    return salida
