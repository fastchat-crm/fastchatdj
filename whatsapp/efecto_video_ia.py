"""«Efecto con IA» en Editar video: un efecto visual de VFX de Magnific (grano de película, VHS, brillo suave…) sobre una escena o
sobre el video armado (pedido del dueño, 2026-12-16).

API (doc oficial https://docs.magnific.com/api-reference/video/vfx/overview.md): `POST /v1/ai/video/vfx` con `video` (URL https
pública), `filter_type` de 1 a 8 y `fps`; consulta `GET /v1/ai/video/vfx/{task-id}`; 0,017 USD por segundo. La doc v2 de la misma
herramienta dice «hasta 20 segundos y 200 MB»; la v1 no dice si conserva el audio, así que el audio original se vuelve a mezclar con
ffmpeg. Nunca se muestran al cliente claves, modelos, costos ni nombres técnicos de los efectos.

- Escena: el tramo usado del clip (`entrada`–`salida`, hasta 20 s) se recorta y normaliza (`video_referencia.preparar`, URL pública
  temporal), se pide el efecto y el resultado entra como un CLIP NUEVO en la carpeta de Editar video (con el audio original de ese
  tramo); la pantalla lo pone como fuente de la escena. El original no se borra y «Deshacer» vuelve a él.
- Todo el video: el MP4 de una versión armada (hasta `MAX_SEGUNDOS_TODO`, 90 s) se parte en tramos de hasta 20 s (en los cortes de
  escena si caen cerca, ninguno de menos de 2 s), se pide cada tramo (como mucho `PARALELO` a la vez), al terminar todos se unen con
  ffmpeg (concat) y se vuelve a poner el audio del armado; el resultado entra como una versión nueva del borrador
  (`funciones_borradores_ia.unir_edicion`). Si un tramo falla, la tarea falla entera con su aviso y los consumos de los tramos que
  sí salieron quedan anotados. Un video troceado cuenta como 1 efecto del día, pero se cobran todos sus segundos.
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
import types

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
MAX_SEGUNDOS_TODO = 90
MIN_TRAMO = 2
PARALELO = 2
DIR_PARTES = 'video_fx_tmp'
VIDA_PARTES_SEG = 3 * 3600
TOPE_UNION_SEG = 300
MAX_EFECTOS_DIA = 20
TTL_DIA = 86400
VIGENCIA_SEG = 3 * 3600
ESPERA_MAX_SEG = 30 * 60
SEGUNDOS_ENTRE_CONSULTAS = 5
CANDADO_PROCESO_SEG = 5 * 60
LATIDO_SEG = 30
FPS = 30
MAX_BYTES_RESULTADO = 100 * 1024 * 1024
TOPE_FFMPEG_SEG = 120
GRACIA_FFMPEG_SEG = 10
GENERANDO, LISTO, ERROR = 'generando', 'listo', 'error'
LLAVE_PENDIENTES = 'crear_ia:efecto_video:pendientes'
TEXTO_CLAVE_NO_SIRVE = 'Los efectos con IA no están disponibles con la IA de video de la plataforma por ahora. Avisa al administrador.'
TEXTO_EFECTO = 'Elige un efecto de la lista.'
TEXTO_SIN_VIDEO = 'No se encontró el video para aplicarle el efecto.'
TEXTO_MUY_CORTO = f'Elige un tramo de al menos {MIN_SEGUNDOS} segundo.'
TEXTO_MUY_LARGO = f'El efecto se aplica a tramos de hasta {MAX_SEGUNDOS} segundos: recorta la escena.'
TEXTO_TODO_LARGO = f'El efecto en todo el video admite hasta {MAX_SEGUNDOS_TODO} segundos: recórtalo y vuelve a armarlo.'
TEXTO_PARTE = 'No se pudo aplicar el efecto a una parte del video, así que no se terminó. Inténtalo de nuevo en unos minutos.'
TEXTO_UNION = 'El efecto se aplicó, pero no se pudieron unir las partes del video. Inténtalo de nuevo.'
TEXTO_MUCHOS = 'Llegaste al máximo de efectos con IA por hoy. Vuelve mañana.'
TEXTO_EN_CURSO = 'Ya se está aplicando un efecto a tu video: espera a que termine.'
TEXTO_FALLO = 'No se pudo aplicar el efecto. Inténtalo de nuevo en unos minutos.'
TEXTO_CONTENIDO = 'El proveedor rechazó el video. Prueba con otro.'
TEXTO_DESCARGA = 'El efecto se aplicó, pero no se pudo descargar el video. Inténtalo de nuevo.'
TEXTO_TARDO = 'El efecto tardó demasiado y se canceló. Inténtalo de nuevo.'
TEXTO_NO_ENCONTRADO = 'Ese efecto ya no está disponible.'
TEXTO_PASARA = ('Se aplicará el efecto «{efecto}» con IA {donde}, {segundos} s{partes}. Se cobran {segundos} s en total. El resultado es un video nuevo: tu {original} '
                'no se borra {volver}. Conserva el sonido original. Tarda unos minutos y puedes seguir '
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
            'aviso': '' if sirve else TEXTO_CLAVE_NO_SIRVE, 'maximo': MAX_SEGUNDOS, 'maximo_todo': MAX_SEGUNDOS_TODO, 'pasara': TEXTO_PASARA, 've_costos': bool(admin),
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


def _reservar(usuario, perfil):
    """Cuenta el efecto del día y toma el turno de la persona. Devuelve (id de la tarea, función que devuelve el cupo)."""
    vueltas = f'crear_ia:efectos_video:{perfil.pk}:u{usuario.pk}'
    if estado_compartido.incr(vueltas, ttl=TTL_DIA) > MAX_EFECTOS_DIA:
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)
        raise ErrorIA(TEXTO_MUCHOS)

    def devolver():
        estado_compartido.delete(_llave_en_curso(usuario))
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)

    id_tarea = secrets.token_hex(8)
    if not estado_compartido.add(_llave_en_curso(usuario), id_tarea, ESPERA_MAX_SEG):
        estado_compartido.incr(vueltas, ttl=TTL_DIA, cantidad=-1)
        raise ErrorIA(TEXTO_EN_CURSO)
    return id_tarea, devolver


def _lanzar(perfil, clave, origen, desde, segundos, efecto):
    """Recorta y normaliza el tramo y pide su efecto. Devuelve (ruta temporal, tarea del proveedor, segundos reales). Lanza `ErrorIA`
    sin dejar temporales."""
    from agents_ai import generacion_video as video
    from crm import claves_defecto, ia_disponible
    ruta, url, reales, _ancho, _alto = video_referencia.preparar(origen, desde, math.ceil(segundos), minimo=MIN_SEGUNDOS,
                                                                maximo=MAX_SEGUNDOS)
    try:
        with ia_disponible.autorizar(perfil.pk, claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
            tarea = video.crear_tarea_vfx(clave, url, EFECTOS[efecto][2], FPS)
    except video.ErrorVideo as error:
        video_referencia.borrar_temporal(ruta)
        logger.warning('Efecto con IA: no se pudo pedir (%s)', error.categoria)
        raise ErrorIA(TEXTO_CONTENIDO if error.categoria == 'contenido' else TEXTO_FALLO) from None
    return ruta, tarea, int(reales)


def _registro(usuario, perfil, clave, id_tarea, efecto, modo, ruta_origen, borrador, **mas):
    from agents_ai.providers import magnific
    return {'id': id_tarea, 'usuario': usuario.pk, 'clave': clave.pk, 'modelo': magnific.MODELO_VFX, 'modelo_clave': clave.modelo,
            'perfil': perfil.pk, 'modo': modo, 'efecto': efecto, 'origen_abs': ruta_origen, 'borrador': int(borrador) if borrador else None,
            'inicio': time.time(), 'estado': GENERANDO, 'motivo': '', **mas}


def _guardar_registro(usuario, registro):
    estado_compartido.set(_llave(usuario, registro['id']), registro, ttl=VIGENCIA_SEG)
    estado_compartido.sumar_a_conjunto(LLAVE_PENDIENTES, _miembro(usuario, registro['id']), ttl=VIGENCIA_SEG)


def _crear(usuario, perfil, clave, origen, desde, segundos, efecto, datos, borrador):
    """Efecto sobre un tramo de un clip (escena): recorta, pide la tarea y la deja registrada. Devuelve {id, segundos}."""
    if efecto not in EFECTOS:
        raise ErrorIA(TEXTO_EFECTO)
    segundos = float(segundos)
    if segundos < MIN_SEGUNDOS - 0.01:
        raise ErrorIA(TEXTO_MUY_CORTO)
    if segundos > MAX_SEGUNDOS + 0.01:
        raise ErrorIA(TEXTO_MUY_LARGO)
    id_tarea, devolver = _reservar(usuario, perfil)
    try:
        ruta, tarea, reales = _lanzar(perfil, clave, origen, desde, segundos, efecto)
    except ErrorIA:
        devolver()
        raise
    _guardar_registro(usuario, _registro(usuario, perfil, clave, id_tarea, efecto, 'escena', origen, borrador, **datos, tarea=tarea,
                                         desde=float(desde or 0), duracion=reales, ref_tmp=ruta))
    return {'id': id_tarea, 'segundos': reales}


def partir(duracion, cortes=()):
    """[(desde, segundos)] de los tramos en que se parte un video de `duracion` s: de hasta `MAX_SEGUNDOS`, con los límites en
    segundos enteros, en el corte de escena más lejano que quede entre la mitad y el final del tramo si lo hay, y ninguno de
    menos de `MIN_TRAMO` s."""
    partes, inicio = [], 0
    while duracion - inicio > MAX_SEGUNDOS + 0.01:
        limite = inicio + MAX_SEGUNDOS
        buenos = [int(round(c)) for c in cortes if inicio + MAX_SEGUNDOS / 2 <= round(c) <= limite]
        fin = max(buenos) if buenos else limite
        if duracion - fin < MIN_TRAMO:
            fin = int(duracion - MIN_TRAMO)
        partes.append((inicio, fin - inicio))
        inicio = fin
    partes.append((inicio, round(duracion - inicio, 2)))
    return partes


def _cortes_de(usuario, borrador, duracion):
    """Fines de escena de la edición del borrador si coincide con la duración del video armado (±1 s); [] si no."""
    from . import edicion_video, funciones_borradores_ia
    try:
        datos = (funciones_borradores_ia.buscar(usuario, borrador).datos or {}) if borrador else {}
        escenas = (datos.get('edicion') or {}).get('escenas') or []
        pasos = edicion_video.tiempos(escenas) if escenas else []
    except Exception:
        return []
    if not pasos or abs(pasos[-1][1] - duracion) > 1.0:
        return []
    return [fin for _inicio, fin in pasos[:-1]]


def pedir_todo(usuario, token, efecto, borrador=None):
    """Efecto sobre el MP4 de una versión armada (`token` de `edicion_versiones`), de hasta `MAX_SEGUNDOS_TODO`: se parte en tramos
    de hasta `MAX_SEGUNDOS` y se piden de a `PARALELO` (el resto lo avanza `avanzar`)."""
    from django.core.files.storage import default_storage
    from . import edicion_video
    perfil, _marca_equipo, _base = crear_con_ia._marca_y_permiso(usuario, [])
    if efecto not in EFECTOS:
        raise ErrorIA(TEXTO_EFECTO)
    ruta = crear_con_ia.video_de_variante(usuario, str(token or ''))
    if not ruta or not default_storage.exists(ruta):
        raise ErrorIA(TEXTO_SIN_VIDEO)
    origen = default_storage.path(ruta)
    medidas = edicion_video.sondear_clip(origen)
    if medidas is None:
        raise ErrorIA(TEXTO_SIN_VIDEO)
    if medidas['duracion'] > MAX_SEGUNDOS_TODO + 0.01:
        raise ErrorIA(TEXTO_TODO_LARGO)
    if medidas['duracion'] < MIN_SEGUNDOS - 0.01:
        raise ErrorIA(TEXTO_MUY_CORTO)
    clave = _clave(perfil)
    partes = [{'desde': desde, 'segundos': segundos, 'estado': 'pendiente', 'tarea': '', 'ref_tmp': '', 'resultado': ''}
              for desde, segundos in partir(medidas['duracion'], _cortes_de(usuario, borrador, medidas['duracion']))]
    id_tarea, devolver = _reservar(usuario, perfil)
    registro = _registro(usuario, perfil, clave, id_tarea, efecto, 'todo', origen, borrador, origen_token=str(token), partes=partes,
                         duracion=int(math.ceil(medidas['duracion'])), total=round(medidas['duracion'], 2))
    try:
        _lanzar_pendientes(perfil, clave, registro)
    except ErrorIA:
        _limpiar_partes(registro)
        devolver()
        raise
    _guardar_registro(usuario, registro)
    return {'id': id_tarea, 'segundos': registro['duracion'], 'partes': len(partes)}


def _lanzar_pendientes(perfil, clave, tarea):
    """Pide tramos pendientes hasta tener `PARALELO` en marcha. Lanza `ErrorIA` si un pedido falla."""
    for parte in tarea['partes']:
        if sum(1 for p in tarea['partes'] if p['estado'] == 'generando') >= PARALELO:
            return
        if parte['estado'] != 'pendiente':
            continue
        parte['ref_tmp'], parte['tarea'], reales = _lanzar(perfil, clave, tarea['origen_abs'], parte['desde'], parte['segundos'],
                                                          tarea['efecto'])
        parte['segundos'] = reales
        parte['estado'] = 'generando'


def _limpiar_partes(tarea):
    """Borra los temporales de los tramos (entradas públicas y resultados descargados)."""
    from django.core.files.storage import default_storage
    for parte in tarea.get('partes') or []:
        video_referencia.borrar_temporal(parte.get('ref_tmp'))
        parte['ref_tmp'] = ''
    try:
        shutil.rmtree(default_storage.path(f'{DIR_PARTES}/{tarea["id"]}'), ignore_errors=True)
    except (OSError, ValueError):
        logger.warning('Efecto con IA: no se pudo borrar los tramos de la tarea %s', tarea.get('id'))


def limpiar_partes(ahora=None):
    """Borra las carpetas de tramos huérfanas (tarea vencida sin cerrar). Devuelve cuántas. Lo llama el cron."""
    from django.core.files.storage import default_storage
    ahora = ahora or time.time()
    borradas = 0
    try:
        carpetas, _archivos = default_storage.listdir(DIR_PARTES)
    except (OSError, FileNotFoundError):
        return 0
    for carpeta in carpetas:
        base = default_storage.path(f'{DIR_PARTES}/{carpeta}')
        try:
            vencida = ahora - os.path.getmtime(base) > VIDA_PARTES_SEG
        except OSError:
            continue
        if vencida:
            shutil.rmtree(base, ignore_errors=True)
            borradas += 1
    return borradas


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
    return _crear(usuario, perfil, clave, origen, entrada, salida - entrada, efecto,
                  {'origen': {'fuente': fuente, 'entrada': round(entrada, 2), 'salida': round(salida, 2)}}, borrador)


def _terminar(usuario, tarea, **cambios):
    tarea = {**tarea, **cambios}
    estado_compartido.set(_llave(usuario, tarea['id']), tarea, ttl=VIGENCIA_SEG)
    if estado_compartido.get(_llave_en_curso(usuario)) == tarea['id']:
        estado_compartido.delete(_llave_en_curso(usuario))
    estado_compartido.quitar_de_conjunto(LLAVE_PENDIENTES, _miembro(usuario, tarea['id']))
    video_referencia.borrar_temporal(tarea.get('ref_tmp'))
    if tarea.get('partes'):
        _limpiar_partes(tarea)
        estado_compartido.set(_llave(usuario, tarea['id']), tarea, ttl=VIGENCIA_SEG)
    return tarea


def _registrar_consumo(tarea):
    """Consumo una sola vez por tarea del proveedor (marca en el estado compartido): unidad «segundo» con el modelo real de VFX."""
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
                                      unidades=int(tarea['duracion']), prompt_preview=f'Efecto {tarea["efecto"]}',
                                      usuario_id=tarea.get('usuario'), **extra)
        verificar_alerta_consumo(clave, tokens)
    except Exception:
        logger.exception('Efecto con IA: no se pudo registrar el consumo de la tarea %s', tarea['id'])


def _orden(base, tope=TOPE_FFMPEG_SEG):
    return ['timeout', '-k', str(GRACIA_FFMPEG_SEG), str(tope), 'nice', '-n', '19', 'ffmpeg', '-hide_banner', '-loglevel', 'error',
            '-nostdin', '-y', '-threads', '2'] + base


def comando_audio(efecto, original, desde, segundos, salida):
    """Une el video con efecto y el audio original del tramo (si lo tiene), con los topes de CPU de siempre."""
    return _orden(['-i', efecto, '-ss', f'{desde:.2f}', '-t', f'{segundos:.2f}', '-i', original, '-map', '0:v:0', '-map', '1:a:0?',
                   '-c:v', 'copy', '-c:a', 'aac', '-b:a', '128k', '-shortest', '-movflags', '+faststart', '-map_metadata', '-1', salida])


def comando_union(lista, original, total, salida, copiar=True, ancho=0, alto=0):
    """Une los tramos de la lista (concat) y les vuelve a poner el audio del video armado; sin volver a codificar el video si
    `copiar`, y si no, igualando tamaño y fps."""
    video = (['-c:v', 'copy'] if copiar else
             ['-vf', f'scale={ancho}:{alto},setsar=1,fps={FPS}', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p'])
    return _orden(['-f', 'concat', '-safe', '0', '-i', lista, '-i', original, '-map', '0:v:0', '-map', '1:a:0?', *video, '-c:a', 'aac',
                   '-b:a', '128k', '-t', f'{total:.2f}', '-movflags', '+faststart', '-map_metadata', '-1', salida], TOPE_UNION_SEG)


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


def _unir_partes(usuario, tarea, carpeta, ejecutar):
    """Une los tramos descargados y vuelve a poner el audio del armado; devuelve la ruta del MP4 final o '' si no se pudo."""
    from django.core.files.storage import default_storage
    from . import edicion_video
    rutas = [default_storage.path(p['resultado']) for p in tarea['partes']]
    lista = os.path.join(carpeta, 'lista.txt')
    with open(lista, 'w', encoding='utf-8') as archivo:
        archivo.write(''.join(f"file '{ruta}'\n" for ruta in rutas))
    medidas_partes = [edicion_video.sondear_clip(r) for r in rutas]
    if any(m is None for m in medidas_partes):
        return ''
    esperado = sum(m['duracion'] for m in medidas_partes)
    medidas = medidas_partes[0]
    for copiar in (True, False):
        final = os.path.join(carpeta, 'union.mp4')
        orden = comando_union(lista, tarea['origen_abs'], min(esperado, tarea['total']), final, copiar, medidas['ancho'] // 2 * 2,
                              medidas['alto'] // 2 * 2)
        try:
            resultado = ejecutar(orden, timeout=TOPE_UNION_SEG + GRACIA_FFMPEG_SEG + 5, capture_output=True, check=False,
                                 stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            continue
        union = edicion_video.sondear_clip(final) if getattr(resultado, 'returncode', 1) == 0 and os.path.exists(final) else None
        if union is not None and abs(union['duracion'] - min(esperado, tarea['total'])) <= 1.0:
            return final
    return ''


def _guardar_todo(usuario, tarea, ruta):
    from django.core.files.storage import default_storage
    from . import edicion_video_cola, funciones_borradores_ia
    token, ruta_video = edicion_video_cola.guardar_video(usuario, ruta, tarea['duracion'])
    tarea = {**tarea, 'token': token, 'ruta': ruta_video, 'url': default_storage.url(ruta_video), 'segundos': tarea['duracion']}
    funciones_borradores_ia.unir_edicion(usuario, tarea)
    funciones_borradores_ia.cerrar_efecto(usuario, tarea.get('borrador'), tarea['id'])
    return tarea


def _clave_viva(tarea):
    from crm.models import ApiKeyIA
    clave = ApiKeyIA.objects.filter(pk=tarea.get('clave'), status=True).first()
    return clave if clave is not None and clave.modelo == tarea.get('modelo_clave') else None


def _consultar(usuario, tarea, ahora, descargar_clip, ejecutar):
    from agents_ai import generacion_video as video
    from agents_ai.providers import magnific
    from crm import claves_defecto, ia_disponible
    from . import consumos_crear_ia
    ahora = ahora or time.time()
    vencido = ahora - float(tarea.get('inicio') or 0) > ESPERA_MAX_SEG
    clave = _clave_viva(tarea)
    if clave is None:
        return _terminar(usuario, tarea, estado=ERROR, motivo=TEXTO_FALLO), True
    if tarea['modo'] == 'todo':
        return _consultar_todo(usuario, tarea, clave, vencido, descargar_clip, ejecutar)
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
            return _terminar(usuario, tarea, estado=LISTO, ficha=_guardar_escena(usuario, ruta)), True
        except ErrorIA:
            return _terminar(usuario, tarea, estado=ERROR, motivo=TEXTO_DESCARGA), True
        except Exception:
            logger.exception('Efecto con IA: no se pudo guardar el resultado de la tarea %s', tarea['id'])
            return _terminar(usuario, tarea, estado=ERROR, motivo=TEXTO_DESCARGA), True
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def _consultar_todo(usuario, tarea, clave, vencido, descargar_clip, ejecutar):
    """Avanza los tramos de «todo el video»: consulta los que están en marcha, descarga los terminados, pide los pendientes (hasta
    `PARALELO` a la vez) y, con todos listos, los une. Si un tramo falla, la tarea falla entera y los consumos de los tramos que
    sí salieron quedan anotados."""
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage
    from agents_ai import generacion_video as video
    from agents_ai.providers import magnific
    from crm import claves_defecto, ia_disponible
    from . import consumos_crear_ia
    antes = consumos_crear_ia.actuales()
    consumos = list(tarea.get('consumos') or [])

    def fallar(motivo):
        nuevos = [i for i in consumos_crear_ia.actuales() if i not in antes]
        return _terminar(usuario, tarea, estado=ERROR, motivo=motivo, consumos=consumos + nuevos), True

    for numero, parte in enumerate(tarea['partes']):
        if parte['estado'] != 'generando':
            continue
        try:
            with ia_disponible.autorizar(tarea.get('perfil'), claves_defecto.VIDEO, ia_disponible.CANAL_CONTENIDO):
                situacion, enlace = video.consultar_tarea(clave, parte['tarea'], tarea['modelo'])
        except video.ErrorVideo as error:
            if error.categoria in ('conexion', 'cuota') and not vencido:
                continue
            parte['estado'] = 'error'
            return fallar(TEXTO_CONTENIDO if error.categoria == 'contenido' else TEXTO_PARTE)
        if situacion == 'en_curso':
            continue
        _registrar_consumo({**tarea, 'tarea': parte['tarea'], 'duracion': parte['segundos']})
        try:
            crudo = (descargar_clip or (lambda e, k: magnific.descargar(e, k, MAX_BYTES_RESULTADO)))(enlace, clave.descripcion)
        except magnific.ErrorMagnific:
            crudo = b''
        if not crudo:
            parte['estado'] = 'error'
            return fallar(TEXTO_DESCARGA)
        parte['resultado'] = default_storage.save(f'{DIR_PARTES}/{tarea["id"]}/parte_{numero}.mp4', ContentFile(crudo))
        parte['estado'] = 'listo'
        video_referencia.borrar_temporal(parte.get('ref_tmp'))
        parte['ref_tmp'] = ''
    if vencido and any(p['estado'] != 'listo' for p in tarea['partes']):
        return fallar(TEXTO_TARDO)
    if all(p['estado'] == 'listo' for p in tarea['partes']):
        nuevos = [i for i in consumos_crear_ia.actuales() if i not in antes]
        tarea = {**tarea, 'consumos': consumos + nuevos}
        carpeta = tempfile.mkdtemp(prefix='efecto_video_')
        try:
            final = _unir_partes(usuario, tarea, carpeta, ejecutar)
            if not final:
                return _terminar(usuario, tarea, estado=ERROR, motivo=TEXTO_UNION), True
            try:
                tarea = _guardar_todo(usuario, tarea, final)
            except Exception:
                logger.exception('Efecto con IA: no se pudo guardar el video unido de la tarea %s', tarea['id'])
                return _terminar(usuario, tarea, estado=ERROR, motivo=TEXTO_UNION), True
            return _terminar(usuario, tarea, estado=LISTO), True
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)
    try:
        _lanzar_pendientes(ia_perfil(tarea), clave, tarea)
    except ErrorIA as error:
        for parte in tarea['partes']:
            if parte['estado'] == 'pendiente':
                parte['estado'] = 'error'
                break
        return fallar(str(error))
    nuevos = [i for i in consumos_crear_ia.actuales() if i not in antes]
    tarea = {**tarea, 'consumos': consumos + nuevos}
    estado_compartido.set(_llave(usuario, tarea['id']), tarea, ttl=VIGENCIA_SEG)
    return tarea, False


def ia_perfil(tarea):
    """Lo único que se usa del perfil de la marca al pedir los tramos que quedaron pendientes: su id."""
    return types.SimpleNamespace(pk=tarea['perfil'])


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
    if tarea.get('partes'):
        salida['partes'] = len(tarea['partes'])
        salida['listas'] = sum(1 for p in tarea['partes'] if p['estado'] == 'listo')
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
