"""«Ángulos del producto» de Generar con IA (idea de la app «Gen Angles» de Canva): la persona elige una foto de su producto
(de «Material de la empresa» o subida) y un ángulo de cámara con controles simples, y la IA genera el MISMO producto visto
desde ese ángulo. «Set para carrusel» pide 4 vistas de una vez con la misma semilla.

Lo que no es de la petición web; la vista es `whatsapp/view_crear_con_ia.py` (acciones `angulos_pedir`, `angulos_estado` y
`angulos_carrusel`) y la pantalla, `templates/whatsapp/planificador/_crear_ia_angulos.html` con
`static/js/whatsapp/crear_ia_angulos.js`. El motor (Magnific Change Camera y su respaldo) es `agents_ai/generacion_camara.py`.

Flujo, con la clave por defecto de imágenes y los cortes de `crm.ia_disponible`, como las demás generaciones:
  1. `pedir`: valida permisos y topes, toma la foto (token de una subida o producto de Material de la empresa), la deja
     unos minutos en `media/angulos_tmp/<32 hex>/` (Magnific descarga la foto por una URL https pública con un nombre que no se
     puede adivinar; se borra al cerrar la tarea) y crea una tarea de Change Camera por vista. Es una llamada corta: no
     espera las imágenes.
  2. La tarea queda en el estado compartido (una por persona a la vez, con vencimiento) y en el índice `LLAVE_PENDIENTES`.
     El navegador pregunta su estado cada pocos segundos (`estado`) y el cron `sondear_generaciones_ia.py`
     (`generaciones_ia_fondo.sondear_pendientes`) la avanza si la persona se fue: quien llega primero la cierra (candado
     `:procesando` y relectura).
  3. Cada vista que termina se descarga, se valida como JPEG y queda como una variante más (token). Si Magnific falla, esa
     vista pasa al respaldo (`generacion_camara.respaldo_de`, síncrono, una por consulta). El consumo se registra una vez
     por vista.
  4. Al cerrar, las vistas quedan en un borrador (`funciones_borradores_ia.unir_angulos`): sobrevive a recargar, aparece en
     Mis posts y se descarga con «Solo descargar». «Usar» abre ese borrador en «Crear post»; «Mandar al carrusel» arma
     otro borrador de tipo carrusel con las vistas como diapositivas (`a_carrusel`).
Nada se aplica sin que la persona lo acepte; el logo y los textos reales los pone `arte_compositor` encima, la IA no los
dibuja. Nunca se muestran al cliente claves, modelos ni costos: el administrador de la plataforma ve el costo estimado.
Ver .ai/docs/planificador_contenido.md § Ángulos del producto.
"""
import io
import json
import logging
import secrets
import time
from datetime import date

from django.conf import settings
from PIL import Image

from . import crear_con_ia, estado_compartido

logger = logging.getLogger(__name__)

VIGENCIA_SEG = 2 * 3600
ESPERA_MAX_SEG = 10 * 60
SEGUNDOS_ENTRE_CONSULTAS = 3
CANDADO_PROCESO_SEG = 5 * 60
MAX_VISTAS = 4
MAX_VISTAS_DIA = 40
MAX_INSTRUCCIONES = 300
GENERANDO, LISTO, ERROR = 'generando', 'listo', 'error'
LLAVE_PENDIENTES = 'crear_ia:angulos:pendientes'
DIR_TEMPORAL = 'angulos_tmp'
VIDA_TEMPORAL_SEG = 3 * 3600
FRASE_MARCA = 'Fondo con los colores de mi marca'
EJEMPLOS_INSTRUCCIONES = (FRASE_MARCA, 'Fondo blanco de estudio', 'Sombra suave debajo', 'Que el logo se lea nítido',
                          'Luz natural de ventana')
SUFIJO_GIRO = ' · solo giro, sin tus instrucciones'
TEXTO_SIN_FOTO = 'Elige la foto de tu producto: una de Material de la empresa o una que subas.'
TEXTO_FOTO_INVALIDA = 'No pudimos leer esa foto. Sube un JPG, PNG o WebP de hasta 20 MB.'
TEXTO_CLAVE_NO_SIRVE = ('La IA de imágenes de la plataforma no puede cambiar el ángulo de una foto por ahora. Avisa al '
                        'administrador de la plataforma.')
TEXTO_EN_CURSO = 'Ya se están generando tus vistas: espera a que terminen.'
TEXTO_MUCHAS_VISTAS = 'Llegaste al máximo de vistas de producto con IA por hoy. Vuelve mañana.'
TEXTO_FALLO = 'No se pudo generar la vista. Inténtalo de nuevo en unos minutos.'
TEXTO_TARDO = 'La vista tardó demasiado y se canceló. Inténtalo de nuevo.'
TEXTO_NO_ENCONTRADO = 'Esas vistas ya no están disponibles.'
TEXTO_SIN_VISTAS = 'Todavía no hay vistas listas para mandar al carrusel.'
TEXTO_MISMA_VISTA = 'Es casi la misma vista de tu foto: mueve la cámara para ver el producto desde otro lado.'
TEXTO_PEDIDO_INVALIDO = 'Elige el giro, la altura y la distancia de la vista.'


def _llave(usuario, id_tarea):
    return f'crear_ia:angulos:{usuario.pk}:{id_tarea}'


def _llave_en_curso(usuario):
    return f'crear_ia:angulos:en_curso:{usuario.pk}'


def _miembro(usuario, id_tarea):
    return f'{usuario.pk}:{id_tarea}'


def _poses(crudo):
    """Las poses pedidas (JSON: lista de {horizontal, vertical, zoom} con grados libres o {giro, altura, distancia} del
    selector), de 1 a `MAX_VISTAS`, o 'set' para las 4 del carrusel. Valida rangos y tipos en el servidor y rechaza la que es
    casi la vista de la foto (no gasta IA para devolver lo mismo)."""
    from agents_ai import generacion_camara
    if crudo == 'set':
        poses = generacion_camara.poses_del_set()
    else:
        try:
            lista = json.loads(crudo or '[]')
        except (TypeError, ValueError):
            lista = []
        if not isinstance(lista, list) or not 1 <= len(lista) <= MAX_VISTAS or not all(isinstance(p, dict) for p in lista):
            raise crear_con_ia.ErrorIA(TEXTO_PEDIDO_INVALIDO)
        poses = []
        for p in lista:
            if any(k in p for k in ('horizontal', 'vertical', 'zoom')):
                try:
                    poses.append(generacion_camara.pose_libre(p.get('horizontal', 0), p.get('vertical', 0), p.get('zoom', 5)))
                except ValueError:
                    raise crear_con_ia.ErrorIA(TEXTO_PEDIDO_INVALIDO) from None
            else:
                poses.append(generacion_camara.pose(str(p.get('giro') or ''), str(p.get('altura') or ''),
                                                    str(p.get('distancia') or '')))
    if any(generacion_camara.igual_a_la_foto(p) for p in poses):
        raise crear_con_ia.ErrorIA(TEXTO_MISMA_VISTA)
    return poses


def productos_de(usuario):
    """[{id, nombre, url}] de los productos con foto de «Material de la empresa» de la marca del usuario."""
    from crm import equipos_marca as eq
    try:
        perfil, _rol = eq.marca_del_usuario(usuario)
    except Exception:
        return []
    if perfil is None:
        return []
    return [{'id': p.pk, 'nombre': p.nombre, 'url': p.foto.url}
            for p in perfil.productos.filter(status=True).exclude(foto='').exclude(foto__isnull=True).order_by('nombre')[:60]]


def contexto(usuario, admin=False):
    """Lo que pinta la pantalla «Ángulos del producto»: las opciones del selector, los productos de Material de la
    empresa, si la clave de imágenes de la plataforma puede cambiar el ángulo y los «Esto es lo que pasará» (al
    administrador, con el costo estimado)."""
    from agents_ai import generacion_camara
    from agents_ai.providers import magnific
    from crm import claves_defecto, costos_ia, ia_disponible
    try:
        clave = ia_disponible.clave_de(claves_defecto.IMAGENES)[0]
    except Exception:
        clave = None
    sirve = clave is not None and bool(generacion_camara.motor_de(clave))
    precio = costos_ia.precio_por_unidad(magnific.MODELO_CAMARA, 'imagen')
    texto = ('Se generará {n} imagen{s} con IA a partir de tu foto: el mismo producto visto desde el ángulo que elegiste. '
             'Tarda unos minutos y puedes seguir trabajando. Nada cambia hasta que la uses. Cuenta para el tope de IA del mes.')
    precio_edicion = costos_ia.precio_por_unidad(magnific.MODELO_EDICION, 'imagen')
    texto_edicion = ('Se generará {n} imagen{s} con IA a partir de tu foto, en dos pasos: primero la IA gira la cámara alrededor de '
                     'tu producto hasta el ángulo que elegiste y después aplica tus instrucciones (fondo, luz, sombra, colores) '
                     'sin mover el producto. Tarda unos minutos y puedes seguir trabajando. Nada cambia hasta que la uses. '
                     'Cuenta para el tope de IA del mes.')
    precio_edicion = (precio or 0) + (precio_edicion or 0)
    return {'opciones': generacion_camara.opciones(), 'productos': productos_de(usuario), 'sirve': sirve,
            'ejemplos': EJEMPLOS_INSTRUCCIONES, 'maximo_instrucciones': MAX_INSTRUCCIONES,
            'pasara_instrucciones_una': texto_edicion.format(n='1', s=''),
            'pasara_instrucciones_varias': texto_edicion.format(n='{n}', s='es'),
            'costo_instrucciones': (f'Costo estimado ≈ {precio_edicion:.2f} USD por vista, que se suma al consumo de IA del '
                                    f'cliente{" (precio por confirmar)" if costos_ia.precio_por_confirmar(magnific.MODELO_EDICION) or costos_ia.precio_por_confirmar(magnific.MODELO_CAMARA) else ""}.'
                                    .replace('.', ',', 1) if admin and precio_edicion else ''),
            'aviso': '' if sirve else TEXTO_CLAVE_NO_SIRVE, 've_costos': bool(admin),
            'costo': (f'Costo estimado ≈ {precio:.2f} USD por vista, que se suma al consumo de IA del cliente'
                      f'{" (precio por confirmar)" if costos_ia.precio_por_confirmar(magnific.MODELO_CAMARA) else ""}.'
                      .replace('.', ',', 1) if admin and precio else ''),
            'pasara_una': texto.format(n='1', s=''), 'pasara_varias': texto.format(n='{n}', s='es'),
            'maximo': MAX_VISTAS}


def foto_de(usuario, perfil, token='', producto_id=''):
    """JPEG (bytes, hasta 1440 px) de la foto elegida: la variante `token` de una subida o el producto `producto_id` de
    Material de la empresa de la marca. Lanza `ErrorIA`."""
    from django.core.files.base import ContentFile
    from . import planificador
    jpeg = crear_con_ia.imagen_pendiente(usuario, token) if token else None
    if jpeg is None and str(producto_id).isdigit():
        producto = perfil.productos.filter(pk=int(producto_id), status=True).exclude(foto='').first()
        if producto is not None:
            try:
                with producto.foto.open('rb') as archivo:
                    convertida, _medidas = planificador.convertir_jpeg(ContentFile(archivo.read(), name='producto.jpg'))
                jpeg = convertida.read() if hasattr(convertida, 'read') else convertida
            except Exception:
                raise crear_con_ia.ErrorIA(TEXTO_FOTO_INVALIDA) from None
    if not jpeg:
        raise crear_con_ia.ErrorIA(TEXTO_SIN_FOTO)
    return crear_con_ia._imagen_para_editar(jpeg)


def _guardar_temporal(jpeg):
    """Deja la foto en `media/angulos_tmp/<32 hex>/foto.jpg` y devuelve (ruta, URL https pública o ''). Magnific la baja por
    esa URL; el nombre no se puede adivinar y la carpeta se borra al cerrar la tarea (`_borrar_temporal`)."""
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage
    ruta = default_storage.save(f'{DIR_TEMPORAL}/{secrets.token_hex(16)}/foto.jpg', ContentFile(jpeg))
    base = str(getattr(settings, 'BASE_URL_PRODUCCION', '') or '').rstrip('/')
    return ruta, (base + default_storage.url(ruta) if base.startswith('https://') else '')


def _leer_temporal(ruta):
    from django.core.files.storage import default_storage
    if not str(ruta).startswith(DIR_TEMPORAL + '/') or '..' in str(ruta):
        return None
    try:
        with default_storage.open(ruta, 'rb') as archivo:
            return archivo.read()
    except (OSError, ValueError):
        return None


def _borrar_temporal(ruta):
    import os
    import shutil
    from django.core.files.storage import default_storage
    if str(ruta).startswith(DIR_TEMPORAL + '/') and '..' not in str(ruta):
        try:
            shutil.rmtree(os.path.dirname(default_storage.path(ruta)), ignore_errors=True)
        except OSError:
            logger.warning('Ángulos del producto: no se pudo borrar la foto temporal')


def limpiar_temporales(ahora=None):
    """Borra las fotos temporales que se quedaron sin cerrar (la tarea venció). Devuelve cuántas. Lo llama el cron."""
    import os
    from django.core.files.storage import default_storage
    ahora = ahora or time.time()
    borradas = 0
    try:
        carpetas, _archivos = default_storage.listdir(DIR_TEMPORAL)
    except (OSError, FileNotFoundError):
        return 0
    for carpeta in carpetas:
        ruta = f'{DIR_TEMPORAL}/{carpeta}/foto.jpg'
        try:
            if ahora - os.path.getmtime(default_storage.path(ruta)) > VIDA_TEMPORAL_SEG:
                _borrar_temporal(ruta)
                borradas += 1
        except OSError:
            continue
    return borradas


def _error_para_persona(error):
    return crear_con_ia.TEXTO_TOPE_IMAGEN if error.categoria == 'tope' else TEXTO_FALLO


def _con_colores(usuario, instrucciones):
    """Las instrucciones para la IA: si la persona pide los colores de su marca, se agregan los de Mi marca en #rrggbb."""
    if not instrucciones or 'marca' not in instrucciones.lower():
        return instrucciones
    try:
        from .edicion_video import colores_de_marca
        colores = colores_de_marca(usuario)
    except Exception:
        return instrucciones
    return (f'{instrucciones}. Colores de mi marca: principal {colores["principal"]}, secundario {colores["secundario"]}, '
            f'acento {colores["acento"]} (úsalos en el fondo o la escena, nunca sobre el producto).')


def pedir(usuario, token, producto_id, poses_crudas, borrador=None, nombre='', instrucciones=''):
    """Crea la tarea de vistas para la foto elegida y devuelve {id, vistas: [{n, etiqueta}]}. `poses_crudas` es el JSON
    de la pantalla o 'set' (las 4 del carrusel). Lanza `crear_con_ia.ErrorIA` (aviso en español, sin clave, modelo ni
    costo). Con `instrucciones` (texto libre) la vista va en dos pasos: Change Camera gira la cámara (exacto, no acepta
    texto) y Seedream 4.5 Edit retoca ese resultado con las instrucciones sin mover el producto (`ajuste`). El resultado
    del primer paso también queda como vista (`giro`, «solo giro»), sin costo extra. Sin URL pública
    de la foto, Seedream lo hace en un solo paso."""
    from agents_ai import generacion_camara
    from agents_ai.generacion_imagen import ErrorImagen
    from crm import claves_defecto, ia_disponible
    from crm import equipos_marca_motor as motor_texto
    poses = _poses(poses_crudas)
    instrucciones = motor_texto.limpiar_dato(instrucciones, MAX_INSTRUCCIONES)
    perfil, _marca_equipo, _base = crear_con_ia._marca_y_permiso(usuario, [])
    estado = ia_disponible.estado(perfil.pk, claves_defecto.IMAGENES, fresco=True)
    if not estado.ok:
        raise crear_con_ia.ErrorIA(ia_disponible.texto(estado), estado=estado)
    clave = estado.clave
    motor = generacion_camara.motor_de(clave)
    if not motor:
        raise crear_con_ia.ErrorIA(TEXTO_CLAVE_NO_SIRVE)
    jpeg = foto_de(usuario, perfil, token, producto_id)
    instrucciones_ia = _con_colores(usuario, instrucciones)
    cupo = f'crear_ia:angulos:dia:{perfil.pk}:{date.today():%Y%m%d}'
    if estado_compartido.incr(cupo, ttl=86400, cantidad=len(poses)) > MAX_VISTAS_DIA:
        estado_compartido.incr(cupo, ttl=86400, cantidad=-len(poses))
        raise crear_con_ia.ErrorIA(TEXTO_MUCHAS_VISTAS)

    def devolver():
        estado_compartido.incr(cupo, ttl=86400, cantidad=-len(poses))

    id_tarea = secrets.token_hex(8)
    if not estado_compartido.add(_llave_en_curso(usuario), id_tarea, ESPERA_MAX_SEG):
        devolver()
        raise crear_con_ia.ErrorIA(TEXTO_EN_CURSO)
    ruta, url = _guardar_temporal(jpeg)
    semilla = secrets.randbelow(2 ** 31 - 2) + 1
    respaldo = generacion_camara.respaldo_de(clave)
    vistas = []
    try:
        for numero, la_pose in enumerate(poses, 1):
            vista = {'n': numero, 'pose': la_pose, 'estado': GENERANDO, 'motor': motor, 'tarea': '', 'token': '',
                     'motivo': '', 'consumos': []}
            if motor == 'camara' and (instrucciones or url):
                vista['motor'] = 'camara' if url else 'edicion'
                vista['ajuste'] = bool(url and instrucciones)
                try:
                    if not url:
                        ancho, alto = Image.open(io.BytesIO(jpeg)).size
                        vista['tarea'] = generacion_camara.crear_tarea_edicion(clave, jpeg, la_pose, instrucciones_ia, semilla,
                                                                               perfil.pk, ancho, alto)
                    else:
                        vista['tarea'] = generacion_camara.crear_tarea(clave, url, la_pose, semilla, perfil.pk)
                except ErrorImagen as error:
                    if error.categoria in ('tope', 'sin_permiso', 'saldo', 'autenticacion', 'cuota') or respaldo is None:
                        raise crear_con_ia.ErrorIA(_error_para_persona(error)) from None
                    vista['motor'] = 'respaldo'
            elif respaldo is None:
                raise crear_con_ia.ErrorIA(TEXTO_FALLO)
            else:
                vista['motor'] = 'respaldo'
            vistas.append(vista)
    except Exception:
        estado_compartido.delete(_llave_en_curso(usuario))
        _borrar_temporal(ruta)
        devolver()
        raise
    tarea = {'id': id_tarea, 'usuario': usuario.pk, 'perfil': perfil.pk, 'clave': clave.pk, 'modelo': clave.modelo,
             'borrador': int(borrador) if borrador else None, 'foto': ruta, 'semilla': semilla,
             'instrucciones': instrucciones, 'instrucciones_ia': instrucciones_ia, 'nombre': str(nombre or '')[:80],
             'inicio': time.time(), 'estado': GENERANDO, 'vistas': vistas, 'consumos': []}
    estado_compartido.set(_llave(usuario, id_tarea), tarea, ttl=VIGENCIA_SEG)
    estado_compartido.sumar_a_conjunto(LLAVE_PENDIENTES, _miembro(usuario, id_tarea), ttl=VIGENCIA_SEG)
    return {'id': id_tarea, 'segundos': 0, 'vistas': [{'n': v['n'], 'etiqueta': v['pose']['etiqueta']} for v in vistas]}


def _cerrar(usuario, tarea):
    """Con todas las vistas resueltas: deja la tarea en su estado final, suelta el turno de la persona, borra la foto
    temporal, la saca del índice y pone las vistas en su borrador."""
    from . import funciones_borradores_ia
    listas = [v for v in tarea['vistas'] if v['estado'] == LISTO]
    tarea = {**tarea, 'estado': LISTO if listas else ERROR}
    estado_compartido.set(_llave(usuario, tarea['id']), tarea, ttl=VIGENCIA_SEG)
    if estado_compartido.get(_llave_en_curso(usuario)) == tarea['id']:
        estado_compartido.delete(_llave_en_curso(usuario))
    estado_compartido.quitar_de_conjunto(LLAVE_PENDIENTES, _miembro(usuario, tarea['id']))
    _borrar_temporal(tarea.get('foto') or '')
    try:
        funciones_borradores_ia.unir_angulos(usuario, tarea)
    except Exception:
        logger.exception('Ángulos del producto: no se pudieron poner las vistas %s en su borrador', tarea['id'])
    return tarea


def _guardar_vista(usuario, crudo):
    imagen = crear_con_ia._guardar_variante(usuario, crudo, 'publicacion', '')
    return imagen['token'] if imagen else ''


def _avanzar_vista(usuario, tarea, vista, clave, vencido):
    """Avanza una vista; devuelve True si cambió algo que haya que guardar."""
    from agents_ai import generacion_camara
    from agents_ai.generacion_imagen import ErrorImagen
    from agents_ai.providers import magnific
    from . import consumos_crear_ia
    perfil_id = tarea['perfil']
    if vista['motor'] in ('camara', 'edicion') and vista['tarea']:
        modelo = magnific.MODELO_EDICION if vista['motor'] == 'edicion' else magnific.MODELO_CAMARA
        try:
            situacion, jpeg = generacion_camara.consultar(clave, vista['tarea'], perfil_id, modelo)
        except ErrorImagen as error:
            if error.categoria in ('conexion', 'cuota') and not vencido:
                return False
            if generacion_camara.respaldo_de(clave) is None or vencido:
                vista.update(estado=ERROR, motivo=TEXTO_TARDO if vencido else _error_para_persona(error))
                return True
            vista.update(motor='respaldo', tarea='')
            return True
        if situacion == 'en_curso':
            if vencido:
                vista.update(estado=ERROR, motivo=TEXTO_TARDO)
                return True
            return False
        antes = consumos_crear_ia.actuales()
        if estado_compartido.add(f'crear_ia:angulos:consumo:{vista["tarea"]}', 1, 7 * 86400):
            generacion_camara.registrar_consumo(clave, perfil_id, f'Cambio de ángulo: {vista["pose"]["frase"]} {tarea.get("instrucciones") or ""}'.strip(), modelo)
        vista['consumos'] = list(vista.get('consumos') or []) + [i for i in consumos_crear_ia.actuales() if i not in antes]
        if vista['motor'] == 'camara' and vista.get('ajuste') and not vencido:
            vista['ajuste'] = False
            giro = _guardar_vista(usuario, jpeg)
            try:
                ancho, alto = Image.open(io.BytesIO(jpeg)).size
                instrucciones_ia = tarea.get('instrucciones_ia') or tarea.get('instrucciones') or ''
                vista.update(motor='edicion', giro=giro, tarea=generacion_camara.crear_tarea_edicion(
                    clave, jpeg, vista['pose'], instrucciones_ia, tarea.get('semilla'), perfil_id, ancho, alto,
                    prompt=generacion_camara.prompt_ajuste(instrucciones_ia)))
                return True
            except ErrorImagen:
                logger.warning('Ángulos del producto: no se pudo aplicar las instrucciones; queda la vista girada')
                if giro:
                    vista.update(estado=LISTO, token=giro)
                    return True
    else:
        foto = _leer_temporal(tarea.get('foto') or '')
        respaldo = generacion_camara.respaldo_de(clave)
        if foto is None or respaldo is None:
            vista.update(estado=ERROR, motivo=TEXTO_FALLO)
            return True
        antes = consumos_crear_ia.actuales()
        try:
            jpeg = generacion_camara.generar_respaldo(respaldo[0], respaldo[1], foto, vista['pose'], perfil_id,
                                                      tarea.get('instrucciones_ia') or tarea.get('instrucciones') or '')
        except ErrorImagen as error:
            vista.update(estado=ERROR, motivo=_error_para_persona(error))
            return True
        vista['consumos'] = [i for i in consumos_crear_ia.actuales() if i not in antes]
    token = _guardar_vista(usuario, jpeg)
    if not token:
        vista.update(estado=ERROR, motivo=TEXTO_FALLO)
        return True
    vista.update(estado=LISTO, token=token)
    return True


def avanzar(usuario, id_tarea, ahora=None):
    """Lo comparten la pregunta del navegador y el cron: (tarea, cerrada_aqui). Con el candado `:procesando` y relectura,
    para que el consumo y la descarga pasen una sola vez aunque el navegador y el cron lleguen juntos. Las vistas que
    van por el respaldo se hacen de una en una por consulta. (None, False) si la tarea no existe o venció."""
    from crm.models import ApiKeyIA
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
        ahora = ahora or time.time()
        vencido = ahora - float(tarea.get('inicio') or 0) > ESPERA_MAX_SEG
        clave = ApiKeyIA.objects.filter(pk=tarea.get('clave'), status=True).first()
        hecho_respaldo = False
        for vista in tarea['vistas']:
            if vista['estado'] != GENERANDO:
                continue
            if clave is None or clave.modelo != tarea.get('modelo'):
                vista.update(estado=ERROR, motivo=TEXTO_FALLO)
                continue
            if vista['motor'] not in ('camara', 'edicion') or not vista['tarea']:
                if hecho_respaldo:
                    continue
                hecho_respaldo = True
            _avanzar_vista(usuario, tarea, vista, clave, vencido)
        tarea['consumos'] = sorted({i for v in tarea['vistas'] for i in v.get('consumos') or []})
        if all(v['estado'] != GENERANDO for v in tarea['vistas']):
            return _cerrar(usuario, tarea), True
        estado_compartido.set(llave, tarea, ttl=VIGENCIA_SEG)
        return tarea, False
    finally:
        if estado_compartido.get(f'{llave}:procesando') == dueno:
            estado_compartido.delete(f'{llave}:procesando')


def estado(usuario, id_tarea):
    """Estado para la pantalla: {id, estado, vistas: [{n, etiqueta, estado, token, url, message}], consumos}. Deja el
    latido de que la persona está mirando (así el cron no le manda aviso) y avanza la tarea con `avanzar`."""
    from urllib.parse import urlencode
    from .funciones_crear_ia import URL_CREAR
    if not isinstance(id_tarea, str) or not id_tarea.isalnum() or len(id_tarea) > 32:
        raise crear_con_ia.ErrorIA(TEXTO_NO_ENCONTRADO)
    estado_compartido.set(f'{_llave(usuario, id_tarea)}:latido', 1, 30)
    tarea, _cerrada = avanzar(usuario, id_tarea)
    if tarea is None:
        raise crear_con_ia.ErrorIA(TEXTO_NO_ENCONTRADO)
    vistas = []
    for v in tarea['vistas']:
        fila = {'n': v['n'], 'etiqueta': v['pose']['etiqueta'], 'estado': v['estado']}
        if v['estado'] == LISTO:
            fila.update(token=v['token'], url=f'{URL_CREAR}?{urlencode({"ia_imagen": v["token"]})}')
        if v['estado'] == ERROR:
            fila['message'] = v.get('motivo') or TEXTO_FALLO
        vistas.append(fila)
        if v.get('giro'):
            vistas.append({'n': f'{v["n"]}g', 'etiqueta': f'{v["pose"]["etiqueta"]}{SUFIJO_GIRO}', 'estado': LISTO,
                           'token': v['giro'], 'url': f'{URL_CREAR}?{urlencode({"ia_imagen": v["giro"]})}'})
    return {'id': tarea['id'], 'estado': tarea['estado'], 'vistas': vistas, 'consumos': tarea.get('consumos') or [],
            'transcurrido': int(max(0, time.time() - float(tarea.get('inicio') or 0)))}


def mirando(usuario, id_tarea):
    return bool(estado_compartido.get(f'{_llave(usuario, id_tarea)}:latido'))


def a_post(usuario, token, nombre=''):
    """«Usar en un post»: arma un borrador NUEVO de publicación con esa vista como imagen elegida y lo abre en «Diseña tu
    arte», donde se le ponen los textos, el logo y la marca. No gasta IA. Devuelve {borrador, to}. Lanza `ErrorIA`."""
    from urllib.parse import urlencode
    from . import funciones_borradores_ia
    from .funciones_crear_ia import URL_CREAR
    token = token if isinstance(token, str) and crear_con_ia.RE_TOKEN.match(token) else ''
    if not token or crear_con_ia.imagen_pendiente(usuario, token) is None:
        raise crear_con_ia.ErrorIA(TEXTO_NO_ENCONTRADO)
    titulo = f'Post con {str(nombre)[:60]}' if nombre else 'Post con el ángulo del producto'
    datos = {'tipo': 'publicacion', 'vista': 'arte', 'idea': '', 'campos': {}, 'copy': '', 'hashtags': '', 'cuentas': [],
             'consumos': [], 'imagenes': [{'token': token, 'propia': True}], 'elegido': token, 'titulo_borrador': titulo}
    try:
        borrador = funciones_borradores_ia.guardar(usuario, '', json.dumps(datos), json.dumps([token]), token)
    except ValueError as ex:
        raise crear_con_ia.ErrorIA(str(ex)) from None
    return {'borrador': borrador.pk, 'to': f'{URL_CREAR}?{urlencode({"borrador": borrador.pk})}'}


def a_carrusel(usuario, tokens_crudos):
    """«Mandar al carrusel»: arma un borrador de tipo carrusel con esas vistas (de 2 a 10, las listas de la persona) como
    diapositivas, sin títulos (los pone ella en el carrusel) y sin gastar IA. Devuelve {borrador, to}. Lanza `ErrorIA`."""
    from urllib.parse import urlencode
    from . import funciones_borradores_ia, planificador
    from .funciones_crear_ia import URL_CREAR
    try:
        tokens = [t for t in json.loads(tokens_crudos or '[]') if isinstance(t, str) and crear_con_ia.RE_TOKEN.match(t)]
    except (TypeError, ValueError):
        tokens = []
    tokens = list(dict.fromkeys(tokens))[:planificador.CARRUSEL_MAXIMO]
    if len(tokens) < planificador.CARRUSEL_MINIMO or any(crear_con_ia.imagen_pendiente(usuario, t) is None for t in tokens):
        raise crear_con_ia.ErrorIA(TEXTO_SIN_VISTAS)
    diseno = {'posicion': 'abajo', 'logo': 'auto', 'color': 'principal', 'letra': 'moderna', 'fondo': 'auto'}
    diapositivas = [{'token': t, 'titulo': '', 'texto': '', 'boton': '', 'precio': '', 'escena': ''} for t in tokens]
    datos = {'tipo': 'carrusel', 'vista': 'crear', 'idea': '', 'campos': {}, 'diseno': diseno, 'copy': '', 'hashtags': '',
             'cuentas': [], 'consumos': [], 'titulo_borrador': 'Carrusel con ángulos del producto',
             'carrusel': {'idea': '', 'cantidad': str(len(tokens)), 'estilo': 'fotografia', 'diseno': diseno, 'elegida': 0,
                          'diapositivas': diapositivas}}
    try:
        borrador = funciones_borradores_ia.guardar(usuario, '', json.dumps(datos), json.dumps(tokens), tokens[0])
    except ValueError as ex:
        raise crear_con_ia.ErrorIA(str(ex)) from None
    return {'borrador': borrador.pk, 'to': f'{URL_CREAR}?{urlencode({"borrador": borrador.pk})}'}
