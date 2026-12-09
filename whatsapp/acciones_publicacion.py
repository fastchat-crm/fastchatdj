"""Acciones sobre publicaciones ya publicadas en `/publicaciones/`: editar el texto, ocultar o mostrar, eliminar y ver
qué campañas pagadas usan la publicación (pedido del dueño, 2026-12-07).

Ruta: `/publicaciones/acciones/` (`whatsapp/view_acciones_publicacion.py`). GET con `cuenta` y `publicacion` devuelve la
ventana "Gestionar publicación" ya dibujada; `action=campanas` devuelve solo el bloque de campañas (se pide aparte porque
consulta la Marketing API); POST con `action` = `editar`, `ocultar`, `mostrar` o `eliminar` llama a la red y responde
JSON. La cuenta tiene el alcance de la pantalla (`cifras_publicacion.cuenta_visible`: dueño, supervisor o superusuario y
la red abierta por el rol) y la publicación debe estar entre las de esa cuenta (en vivo o en el historial guardado): si
no, 404 "Publicación no encontrada." sin decir cuál de las dos cosas falló. Actuar exige además
`cuentas_oauth.puede_administrar` (dueño, supervisor o superusuario).

Lo que permite cada red sale de `REGLAS`, colgada de la lista única de redes (`seguridad/redes.py`, `capacidades`), con
la fuente oficial en .ai/docs/redes_capacidades.md § Acciones sobre publicaciones. Una acción que la red no permite se
muestra deshabilitada con la razón exacta y, si hay, el enlace a la publicación en la red.

Al responder bien la red, el CRM se pone al día: el texto en el historial guardado (`PublicacionImportada`), en la pieza
del Planificador si es su único destino (`DestinoPublicacion.id_externo`) y en la caché de la pantalla; ocultar y
eliminar quedan marcados en `PublicacionImportada` (`oculta`, `eliminada_en`, `eliminada_por`; la fila se crea si la
publicación aún no estaba en el historial). Nunca se borra el registro local. Cada intento deja rastro en el registro
de acciones del proyecto (`core.funciones.log`: quién, qué, cuándo y la respuesta de la red, sin tokens).
"""
import hashlib
import logging
import re

from django.utils import timezone

from seguridad import redes as catalogo_redes

from . import estado_compartido
from . import publicaciones_unificadas as pub
from .campanas_publicacion import REDES as REDES_CON_CAMPANAS

logger = logging.getLogger(__name__)

URL = '/publicaciones/acciones/'
LARGO_ID = 120
ACCIONES = ('editar', 'ocultar', 'eliminar')
NOMBRE_ACCION = {'editar': 'Editar texto', 'ocultar': 'Ocultar', 'mostrar': 'Mostrar', 'eliminar': 'Eliminar'}
ICONO = {'editar': 'fa fa-pen', 'ocultar': 'fa fa-eye-slash', 'mostrar': 'fa fa-eye', 'eliminar': 'fa fa-trash'}
VERBO = {'editar': 'editó el texto de', 'ocultar': 'ocultó', 'mostrar': 'volvió a mostrar', 'eliminar': 'eliminó'}
QUE_HACE = {'leer': 'leer el texto', 'editar': 'editar el texto', 'ocultar': 'ocultar la publicación', 'mostrar': 'mostrar la publicación',
            'eliminar': 'eliminar la publicación'}
NO_ENCONTRADA = 'Publicación no encontrada.'
SIN_PERMISO_CUENTA = 'Solo el responsable de la cuenta o un supervisor pueden cambiar sus publicaciones.'
SIN_CONEXION = 'Esta cuenta no tiene guardada su conexión. Vuelve a conectarla en Conectar redes.'
TEXTO_VACIO = 'Escribe el texto de la publicación.'
TEXTO_LARGO = 'El texto pasa el máximo de {maximo} caracteres de {red}.'
TITULO_VACIO = 'Escribe el título del video.'
TITULO_LARGO = 'El título pasa el máximo de {maximo} caracteres de YouTube.'
SIN_CAMBIOS = 'El texto es igual al que ya tiene la publicación.'
YA_ELIMINADA = 'Esta publicación ya se eliminó de la red desde aquí.'
ESPERAR = '{red} pide esperar unos minutos antes de seguir. Inténtalo de nuevo en un rato.'
RESTRINGIDA = 'Meta restringió temporalmente esta cuenta. Revisa su estado en Meta antes de volver a intentarlo.'
YA_NO_EXISTE = 'La publicación ya no existe en {red}: quizá se borró desde la app. Actualiza la lista.'
SIN_RESPUESTA = 'No pudimos comunicarnos con {red}. Revisa tu conexión e inténtalo de nuevo en unos minutos.'
FALTA_PERMISO = ('A esta cuenta le falta el permiso {permiso} de {red} para {que}. Vuelve a conectarla en Conectar redes '
                 'aceptando todos los permisos.')
RECHAZO_META = '{red} no aceptó el cambio (código {codigo}). Revísalo en {red} e inténtalo de nuevo.'
NO_SE_LEYO = ('No pudimos leer el texto actual en {red}, así que no dejamos editarlo para no borrar nada. {motivo} '
              'Vuelve a intentarlo.')
CAMBIO_EN_LA_RED = ('El texto cambió en {red} desde que abriste el editor. Cierra y vuelve a abrir la ventana para editar '
                    'sobre el texto actual.')
VOLVER_A_ABRIR = 'Cierra y vuelve a abrir la ventana para editar el texto.'
MENCIONES = {
    'facebook': 'Esta publicación menciona páginas o personas: edítala en Facebook para no perder las menciones.',
    'linkedin': 'Esta publicación tiene menciones o hashtags con formato de LinkedIn: edítala en LinkedIn para no perderlos.',
}
DESCRIPCION_LARGA = 'La descripción pasa el máximo de 5.000 bytes de YouTube (los acentos y emojis ocupan más de uno).'
SIGNOS_YOUTUBE = 'YouTube no acepta los signos < y > en el {campo}.'
EN_CURSO = 'Ya hay un cambio en curso sobre esta publicación. Espera unos segundos y vuelve a intentarlo.'
YA_NO_ESTABA = 'ya no estaba en la red'
OTRA_PAGINA = ('Esta publicación es de otra página de Facebook, no de la que esta cuenta tiene conectada ahora: no se puede '
               'cambiar desde aquí. Hazlo en Facebook con esa página.')
PROGRAMADO = 'Este video está programado; cámbialo en YouTube Studio.'
CRM_PENDIENTE = ('El cambio se hizo en {red}, pero no pudimos actualizar el CRM. Actualiza la lista en unos minutos; si '
                 'no cambia, avisa a soporte.')
CANDADO_SEG = 120
LARGO = {'facebook': 63206, 'instagram': 2200, 'linkedin': 3000, 'youtube': 5000, 'tiktok': 2200}
BYTES_DESCRIPCION_YOUTUBE = 5000
PRIVACIDADES_VISIBLES = ('public', 'unlisted')
LARGO_TITULO_YOUTUBE = 100
PLANTILLA_LINKEDIN = re.compile(r'@\[[^\]]*\]\(urn:li:|\{hashtag\|')
RESERVADO_LINKEDIN = re.compile(r'\\([\\|{}@\[\]()<>#*_~])')


PERMISO_IG_ELIMINAR = 'instagram_manage_contents'


def _login_pide(permiso):
    """True si el inicio de sesión de Meta de la plataforma ya pide `permiso` (`seguridad/conexiones.py`)."""
    from seguridad.conexiones import PERMISOS_LOGIN_PAGINAS
    return permiso in PERMISOS_LOGIN_PAGINAS


def _regla(permiso='', razon='', etiqueta=''):
    """Una acción de una red: permitida si no trae `razon`; `permiso` es el que exige la red (se nombra si falta)."""
    return {'permitida': not razon, 'permiso': permiso, 'razon': razon, 'etiqueta': etiqueta}


REGLAS = {
    'facebook': {
        'editar': _regla('pages_manage_posts'),
        'ocultar': _regla('pages_manage_posts'),
        'eliminar': _regla('pages_manage_posts'),
    },
    'instagram': {
        'editar': _regla(razon='Instagram no permite editar el pie por API; edítalo en la app de Instagram.'),
        'ocultar': _regla(razon='Instagram no permite ocultar ni archivar publicaciones por API; archívala en la app.'),
        'eliminar': _regla('instagram_manage_contents', razon='' if _login_pide(PERMISO_IG_ELIMINAR) else (
            'Instagram solo deja eliminar por API con el permiso instagram_manage_contents, que la plataforma todavía no '
            'pide al conectar; elimínala en la app de Instagram.')),
    },
    'youtube': {
        'editar': _regla('youtube.force-ssl'),
        'ocultar': _regla('youtube.force-ssl', etiqueta='Hacer privado'),
        'eliminar': _regla('youtube.force-ssl'),
    },
    'linkedin': {
        'editar': _regla('w_organization_social'),
        'ocultar': _regla(razon='LinkedIn no permite ocultar una publicación por API; solo editarla o eliminarla.'),
        'eliminar': _regla('w_organization_social'),
    },
    'tiktok': {
        'editar': _regla(razon='TikTok no publica cómo editar la descripción de un video por API; edítala en la app de TikTok.'),
        'ocultar': _regla(razon='TikTok no publica cómo cambiar la privacidad de un video por API; cámbiala en la app de TikTok.'),
        'eliminar': _regla(razon='TikTok no publica cómo eliminar un video por API; elimínalo en la app de TikTok.'),
    },
}
RAZON_VIDEO_FACEBOOK = ('Facebook ya no documenta cómo editar, ocultar ni eliminar videos y reels por API; hazlo desde '
                        'Meta Business Suite.')
SOLO_DE_LA_APP = ('Facebook solo deja editar por API las publicaciones que se hicieron desde MensajerIA; esta edítala en '
                  'Facebook. Si sí se hizo desde MensajerIA, revisa que la cuenta tenga el permiso pages_manage_posts.')


class Rechazo(Exception):
    """Una acción que no se intenta en la red: `mensaje` para la persona y `estado` HTTP de la respuesta."""

    def __init__(self, mensaje, estado=400):
        super().__init__(mensaje)
        self.mensaje, self.estado = mensaje, estado


def huella(texto):
    """Huella corta del texto que se mostró en el editor, para saber si la persona lo cambió o si cambió en la red."""
    limpio = str(texto or '').replace('\r\n', '\n').strip()
    return hashlib.sha256(limpio.encode('utf-8')).hexdigest()[:32]


def capacidades():
    """Matriz red × acción en el orden de la lista única de redes (`seguridad/redes.py`): solo las redes que publican."""
    filas = []
    for red in catalogo_redes.REDES:
        reglas = REGLAS.get(red['clave'])
        if reglas is None:
            continue
        filas.append({'clave': red['clave'], 'nombre': red['nombre'], 'icono': red['icono'],
                      'acciones': [{'accion': accion, 'nombre': NOMBRE_ACCION[accion], **reglas[accion]}
                                   for accion in ACCIONES]})
    return filas


def es_video_facebook(publicacion):
    return publicacion.get('red') == 'facebook' and publicacion.get('segmento') in ('reels', 'videos')


def video_programado(publicacion):
    """Un video de YouTube privado con fecha de publicación (`publishAt`): se cambia en YouTube Studio."""
    cruda = publicacion.get('cruda') or {}
    return cruda.get('privacidad') == 'private' and bool(cruda.get('publicar_en'))


def acciones_de(publicacion):
    """[{'accion', 'nombre', 'permitida', 'razon', 'permiso'}] de una publicación de la lista (ya anotada con
    `oculta` y `eliminada`). Ocultar se presenta como Mostrar si ya está oculta. Las historias no tienen acciones: vencen
    solas a las 24 horas."""
    red = publicacion.get('red')
    if red not in REGLAS or publicacion.get('segmento') == 'historias':
        return []
    acciones = []
    for accion in ACCIONES:
        regla = dict(REGLAS[red][accion])
        clave = 'mostrar' if accion == 'ocultar' and publicacion.get('oculta') else accion
        nombre = regla.pop('etiqueta') or NOMBRE_ACCION[clave]
        if clave == 'mostrar' and red == 'youtube':
            nombre = 'Volver a no listado' if publicacion.get('privacidad_anterior') == 'unlisted' else 'Hacer público'
        if publicacion.get('eliminada'):
            regla.update(permitida=False, razon=YA_ELIMINADA)
        elif es_video_facebook(publicacion):
            regla.update(permitida=False, razon=RAZON_VIDEO_FACEBOOK)
        elif accion == 'ocultar' and red == 'youtube' and video_programado(publicacion):
            regla.update(permitida=False, razon=PROGRAMADO)
        elif accion == 'editar' and red == 'linkedin' and PLANTILLA_LINKEDIN.search(publicacion.get('texto') or ''):
            regla.update(permitida=False, razon=MENCIONES['linkedin'])
        acciones.append({'accion': clave, 'nombre': nombre, 'icono': ICONO[clave], **regla})
    return acciones


def anotar(publicaciones):
    """Marca local (`oculta`, `eliminada`, `eliminada_en`, `eliminada_por`) y acciones de cada publicación de la página
    que se ve, en una consulta sobre `PublicacionImportada`."""
    from .models import PublicacionImportada
    normales = [p for p in publicaciones if p.get('red') in REGLAS]
    marcas = {}
    if normales:
        filas = (PublicacionImportada.objects
                 .filter(status=True, sesion_id__in=sorted({p['cuenta_id'] for p in normales}),
                         publicacion_id__in=sorted({p['id'] for p in normales}))
                 .exclude(oculta=False, eliminada_en__isnull=True)
                 .values_list('sesion_id', 'publicacion_id', 'oculta', 'eliminada_en', 'eliminada_por__first_name',
                              'eliminada_por__last_name', 'eliminada_por__username', 'eliminada_nota',
                              'privacidad_anterior'))
        for sesion_id, publicacion_id, oculta, eliminada_en, nombre, apellido, usuario, nota, anterior in filas:
            marcas[(sesion_id, publicacion_id)] = {
                'oculta': bool(oculta), 'eliminada': eliminada_en is not None, 'eliminada_en': eliminada_en,
                'eliminada_por': (f'{nombre or ""} {apellido or ""}'.strip() or usuario or '') if eliminada_en else '',
                'eliminada_nota': nota or '', 'privacidad_anterior': anterior or ''}
    for publicacion in publicaciones:
        publicacion.update({'oculta': False, 'eliminada': False, 'eliminada_en': None, 'eliminada_por': '',
                            'eliminada_nota': '', 'privacidad_anterior': ''})
        publicacion.update(marcas.get((publicacion.get('cuenta_id'), publicacion.get('id')), {}))
        privacidad = (publicacion.get('cruda') or {}).get('privacidad') if publicacion.get('red') == 'youtube' else ''
        if privacidad in ('private', *PRIVACIDADES_VISIBLES):
            publicacion['oculta'] = privacidad == 'private'
        publicacion['acciones'] = acciones_de(publicacion)
        publicacion['con_campanas'] = bool(publicacion['acciones']) and publicacion.get('red') in REDES_CON_CAMPANAS
        publicacion['eliminada_texto'] = texto_eliminada(publicacion)


def texto_editable(red, texto):
    """El texto tal como lo escribe la persona: LinkedIn lo entrega con los caracteres reservados escapados."""
    texto = str(texto or '')
    return RESERVADO_LINKEDIN.sub(r'\1', texto) if red == 'linkedin' else texto


def validar_texto(red, texto, titulo=''):
    """(texto, título) limpios o `Rechazo` con la frase para la persona. Corre antes de gastar cuota o llamar a la red."""
    texto = str(texto or '').replace('\r\n', '\n').strip()
    titulo = str(titulo or '').strip() if red == 'youtube' else ''
    if red == 'youtube':
        if not titulo:
            raise Rechazo(TITULO_VACIO)
        if len(titulo) > LARGO_TITULO_YOUTUBE:
            raise Rechazo(TITULO_LARGO.format(maximo=LARGO_TITULO_YOUTUBE))
        for campo, valor in (('título', titulo), ('texto de la descripción', texto)):
            if '<' in valor or '>' in valor:
                raise Rechazo(SIGNOS_YOUTUBE.format(campo=campo))
        if len(texto.encode('utf-8')) > BYTES_DESCRIPCION_YOUTUBE:
            raise Rechazo(DESCRIPCION_LARGA)
    elif not texto:
        raise Rechazo(TEXTO_VACIO)
    if len(texto) > LARGO.get(red, 2200):
        raise Rechazo(TEXTO_LARGO.format(maximo=f'{LARGO.get(red, 2200):,}'.replace(',', '.'), red=pub.NOMBRE_RED[red]))
    return texto, titulo


def texto_fresco(cuenta, red, publicacion):
    """El texto que la publicación tiene ahora en la red, nunca una copia guardada: {'ok', 'titulo', 'texto',
    'menciones', 'motivo'}. YouTube: título y descripción (1 unidad). Facebook: `message` y si tiene menciones
    (`message_tags`). LinkedIn: `commentary` sin los escapes de su formato. Si la red no responde, `ok` es False y
    `motivo` dice por qué: entonces no se deja editar."""
    from .cuentas_oauth import ErrorRed, modulo, token_vigente
    nombre = pub.NOMBRE_RED[red]
    vacio = {'ok': False, 'titulo': '', 'texto': '', 'menciones': False, 'motivo': SIN_CONEXION}
    config = _config(cuenta)
    if config is None:
        return vacio
    try:
        if red == 'facebook':
            respuesta = pub._servicio(red, config)._graph_request(
                'get', publicacion['id'], config, params={'fields': 'message,message_tags'}) or {}
            if not respuesta.get('success'):
                return {**vacio, 'motivo': _motivo_meta(red, 'leer', respuesta.get('error'))}
            datos = respuesta.get('data') or {}
            return {**vacio, 'ok': True, 'texto': str(datos.get('message') or ''),
                    'menciones': bool(datos.get('message_tags')), 'motivo': ''}
        if red in ('youtube', 'linkedin'):
            token_vigente(config)
            servicio = modulo(red, 'servicio').Servicio(config)
            if red == 'youtube':
                from youtube import cuota
                cuota.reservar_dueno('lectura', cuenta.usuario_id)
                try:
                    snippet = servicio.video_propio(publicacion['id']).get('snippet') or {}
                except Exception:
                    cuota.devolver_dueno('lectura', cuenta.usuario_id)
                    raise
                return {**vacio, 'ok': True, 'titulo': str(snippet.get('title') or ''),
                        'texto': str(snippet.get('description') or ''), 'motivo': ''}
            comentario = servicio.texto_actual(publicacion['id'])
            return {**vacio, 'ok': True, 'texto': texto_editable(red, comentario),
                    'menciones': bool(PLANTILLA_LINKEDIN.search(comentario)), 'motivo': ''}
    except ErrorRed as error:
        logger.info('Acciones: no se leyó el texto en la cuenta %s (%s)', cuenta.pk, getattr(error, 'motivo', ''))
        return {**vacio, 'motivo': _motivo_oauth(red, 'leer', error)}
    except Exception as ex:
        from youtube import cuota
        if isinstance(ex, cuota.CuotaAgotada):
            return {**vacio, 'motivo': ex.mensaje}
        logger.warning('Acciones: texto de la cuenta %s: %s', cuenta.pk, type(ex).__name__)
        return {**vacio, 'motivo': SIN_RESPUESTA.format(red=nombre)}
    return vacio


def preparar_edicion(cuenta, red, publicacion, datos):
    """(texto, título, descripción a enviar) de un POST de editar, o `Rechazo`. Nada cambió en el formulario → "sin
    cambios" sin llamar a la red. Si no, se vuelve a leer el texto en la red y, si cambió desde que se abrió el editor
    (título o descripción en YouTube), 409 sin escribir. YouTube: si la descripción no se tocó, se manda None y el
    servicio reenvía la que el video tiene en ese momento."""
    huella_texto = str(datos.get('huella_texto') or '')
    if not re.fullmatch(r'[0-9a-f]{32}', huella_texto):
        raise Rechazo(VOLVER_A_ABRIR)
    huella_titulo = str(datos.get('huella_titulo') or '')
    if red == 'youtube' and not re.fullmatch(r'[0-9a-f]{32}', huella_titulo):
        raise Rechazo(VOLVER_A_ABRIR)
    texto, titulo = validar_texto(red, datos.get('texto'), datos.get('titulo'))
    if red == 'youtube':
        mismo_texto = huella(texto) == huella_texto
        if mismo_texto and huella(titulo) == huella_titulo:
            raise Rechazo(SIN_CAMBIOS)
    fresco = texto_fresco(cuenta, red, publicacion)
    if not fresco['ok']:
        raise Rechazo(NO_SE_LEYO.format(red=pub.NOMBRE_RED[red], motivo=fresco['motivo']), estado=502)
    if fresco['menciones']:
        raise Rechazo(MENCIONES[red], estado=409)
    if huella(fresco['texto']) != huella_texto or (red == 'youtube' and huella(fresco['titulo']) != huella_titulo):
        raise Rechazo(CAMBIO_EN_LA_RED.format(red=pub.NOMBRE_RED[red]), estado=409)
    if red == 'youtube':
        return texto, titulo, None if mismo_texto else texto
    if texto == fresco['texto'].strip():
        raise Rechazo(SIN_CAMBIOS)
    return texto, '', texto


def buscar(usuario, cuenta, red, media_id):
    """La publicación normalizada de la cuenta (en vivo, de la caché de la pantalla, o del historial guardado) o None.
    Solo se actúa sobre lo que la pantalla le muestra a esa cuenta."""
    from .models import PublicacionImportada
    try:
        resultado = pub.publicaciones_en_vivo([cuenta], plazo=6).get(cuenta.pk) or {}
    except Exception as ex:
        logger.warning('Acciones: publicaciones de la cuenta %s: %s', cuenta.pk, type(ex).__name__)
        resultado = {}
    for cruda in resultado.get('publicaciones') or []:
        if isinstance(cruda, dict) and str(cruda.get('id') or '') == media_id:
            normal = pub.normalizar(red, cuenta, cruda, usuario, str(resultado.get('pagina') or ''))
            normal['cruda'] = cruda
            return normal
    fila = PublicacionImportada.objects.filter(status=True, sesion_id=cuenta.pk, red=red, publicacion_id=media_id).first()
    if fila is None:
        return None
    normal = pub.normalizar_importada(fila, cuenta, usuario)
    normal['cruda'] = None
    return normal


def detalle(usuario, cuenta, red, publicacion):
    """Lo que dibuja la ventana "Gestionar publicación" (sin las campañas, que llegan aparte). El editor se llena con el
    texto que la publicación tiene ahora en la red (`texto_fresco`); si no se pudo leer, "Editar" no se ofrece."""
    anotar([publicacion])
    if pagina_ajena(cuenta, red, publicacion):
        for accion in publicacion['acciones']:
            accion.update(permitida=False, razon=OTRA_PAGINA)
    por_clave = {('ocultar' if a['accion'] == 'mostrar' else a['accion']): a for a in publicacion['acciones']}
    fresco = {'titulo': '', 'texto': ''}
    reintentar = False
    editar = por_clave.get('editar')
    if editar and editar['permitida']:
        fresco = texto_fresco(cuenta, red, publicacion)
        if not fresco['ok']:
            editar.update(permitida=False, razon=NO_SE_LEYO.format(red=pub.NOMBRE_RED[red], motivo=fresco['motivo']))
            reintentar = True
        elif fresco['menciones']:
            editar.update(permitida=False, razon=MENCIONES[red])
    return {
        'p': publicacion, 'acciones': por_clave, 'reintentar': reintentar,
        'texto_editable': fresco['texto'], 'titulo_editable': fresco['titulo'],
        'huella_texto': huella(fresco['texto']), 'huella_titulo': huella(fresco['titulo']),
        'largo': LARGO.get(red, 2200), 'largo_titulo': LARGO_TITULO_YOUTUBE,
        'es_youtube': red == 'youtube', 'url': URL, 'que_pasara': que_pasara(red, publicacion),
    }


def que_pasara(red, publicacion):
    """Las líneas de "Esto es lo que pasará" de eliminar."""
    nombre = pub.NOMBRE_RED[red]
    lineas = [f'Se borra de {nombre} y nadie más podrá verla. No se puede deshacer.',
              f'Se pierden en {nombre} sus comentarios, reacciones y cifras.',
              'En el CRM queda marcada como eliminada, con la fecha y tu nombre; su historial y sus cifras guardadas se '
              'conservan.']
    if red == 'youtube':
        lineas[1] = 'Se pierden en YouTube sus comentarios, me gusta y vistas. Usa 50 unidades de la cuota diaria.'
    if red == 'instagram' and publicacion.get('tipo') == 'carrusel':
        lineas.insert(1, 'Es un carrusel: Instagram lo borra completo, con todas sus fotos.')
    if red == 'instagram':
        lineas.append('Instagram pide el permiso instagram_manage_contents: si la cuenta no lo concedió, te lo diremos al '
                      'intentarlo y no se borrará nada.')
    return lineas


def _config(cuenta):
    return pub.configuraciones([cuenta]).get(cuenta.pk)


def _motivo_meta(red, accion, error):
    """Frase accionable para un error de Graph sobre una publicación; nunca el texto crudo (puede traer la URL con el
    token). Con un código desconocido, lo nombra para poder buscarlo."""
    from meta.errores_token import texto_error_token
    nombre = pub.NOMBRE_RED[red]
    if not isinstance(error, dict):
        return SIN_CONEXION if 'config' in str(error or '') else SIN_RESPUESTA.format(red='Meta')
    codigo, sub = error.get('code'), error.get('error_subcode')
    if texto_error_token(error):
        return texto_error_token(error)
    if red == 'facebook' and accion == 'editar' and (codigo == 200 or (codigo == 100 and sub != 33)):
        return SOLO_DE_LA_APP
    if codigo in (3, 10) or (isinstance(codigo, int) and 200 <= codigo < 300):
        regla = REGLAS[red].get('ocultar' if accion == 'mostrar' else accion, REGLAS[red]['editar'])
        permiso = regla['permiso'] or 'pages_manage_posts'
        return FALTA_PERMISO.format(permiso=permiso, red='Meta', que=QUE_HACE[accion])
    if codigo in (4, 17, 32, 613):
        return ESPERAR.format(red='Meta')
    if codigo == 368:
        return RESTRINGIDA
    if codigo == 100 and sub == 33:
        return YA_NO_EXISTE.format(red=nombre)
    usuario = str(error.get('error_user_msg') or '').strip()
    if usuario:
        return f'{nombre} no aceptó el cambio: {usuario[:300]}'
    return RECHAZO_META.format(red=nombre, codigo=f'{codigo}' + (f', subcódigo {sub}' if sub else ''))


def _motivo_oauth(red, accion, error):
    """Frase para un `ErrorRed` de YouTube o LinkedIn (sus textos ya son seguros), con el permiso si falta."""
    if getattr(error, 'estado', None) == 403:
        permiso = REGLAS[red]['editar']['permiso']
        if red == 'youtube':
            return (f'YouTube no permitió {QUE_HACE[accion]}: el canal conectado debe ser el dueño del video y haber '
                    f'concedido el permiso {permiso}. Vuelve a conectarlo en Conectar redes.')
        return (f'LinkedIn no permitió {QUE_HACE[accion]}: falta el permiso {permiso} o ya no eres administrador de la '
                'página. Vuelve a conectarla en Conectar redes.')
    if getattr(error, 'estado', None) == 404:
        return YA_NO_EXISTE.format(red=pub.NOMBRE_RED[red])
    return str(getattr(error, 'mensaje', '') or SIN_RESPUESTA.format(red=pub.NOMBRE_RED[red]))[:300]


def _ya_no_existe_en_meta(servicio, config, objetivo):
    """Graph responde 100/33 tanto si la publicación ya no existe como si falta un permiso: se confirma con un GET."""
    lectura = servicio._graph_request('get', objetivo, config, params={'fields': 'id'}) or {}
    error = lectura.get('error')
    return (not lectura.get('success') and isinstance(error, dict) and error.get('code') == 100
            and error.get('error_subcode') == 33)


def pagina_ajena(cuenta, red, publicacion):
    """True si la publicación de Facebook no es de la página que la cuenta tiene conectada ahora (una cuenta se puede
    reapuntar a otra página y su historial anterior sigue a la vista): su id es `<page_id>_<id>`."""
    if red != 'facebook' or es_video_facebook(publicacion):
        return False
    pagina = str(getattr(_config(cuenta), 'page_id', '') or '')
    return not pagina or not str(publicacion.get('id') or '').startswith(f'{pagina}_')


def _llamar_meta(red, cuenta, publicacion, accion, texto):
    config = _config(cuenta)
    if config is None:
        return {'ok': False, 'mensaje': SIN_CONEXION, 'codigo': 'sin_conexion'}
    servicio = pub._servicio(red, config)
    objetivo = publicacion['id']
    if accion == 'eliminar':
        respuesta = servicio._graph_request('delete', objetivo, config)
    elif accion == 'editar':
        respuesta = servicio._graph_request('post', objetivo, config, json={'message': texto})
    else:
        respuesta = servicio._graph_request('post', objetivo, config, json={'is_hidden': accion == 'ocultar'})
    respuesta = respuesta or {}
    if respuesta.get('success'):
        return {'ok': True, 'mensaje': '', 'codigo': str(respuesta.get('status') or 200)}
    error = respuesta.get('error')
    codigo = error.get('code') if isinstance(error, dict) else 'red'
    sub = error.get('error_subcode') if isinstance(error, dict) else None
    logger.info('Acciones: %s rechazó %s en la cuenta %s (código %s, subcódigo %s)', red, accion, cuenta.pk, codigo, sub)
    resultado = {'ok': False, 'mensaje': _motivo_meta(red, accion, error), 'codigo': str(codigo)}
    if accion == 'eliminar' and codigo == 100 and sub == 33 and _ya_no_existe_en_meta(servicio, config, objetivo):
        resultado['ya_no_existe'] = True
    return resultado


def _llamar_oauth(red, cuenta, publicacion, accion, texto, titulo, descripcion, privacidad):
    from youtube import cuota
    from .cuentas_oauth import ErrorRed, modulo, token_vigente
    config = _config(cuenta)
    if config is None:
        return {'ok': False, 'mensaje': SIN_CONEXION, 'codigo': 'sin_conexion'}
    resultado = {'ok': True, 'mensaje': '', 'codigo': '200'}
    reservadas = []

    def reservar(operacion):
        cuota.reservar_dueno(operacion, cuenta.usuario_id)
        reservadas.append(operacion)

    def devolver(operaciones):
        for operacion in operaciones:
            cuota.devolver_dueno(operacion, cuenta.usuario_id)

    try:
        token_vigente(config)
        servicio = modulo(red, 'servicio').Servicio(config)
        objetivo = publicacion['id']
        if red == 'youtube':
            if accion == 'eliminar':
                reservar('videos.delete')
            else:
                reservar('lectura')
                reservar('videos.update')
            if accion == 'editar':
                servicio.editar_video(objetivo, titulo, descripcion)
            elif accion == 'eliminar':
                servicio.eliminar_video(objetivo)
            elif accion == 'ocultar':
                resultado['anterior'] = servicio.cambiar_privacidad(objetivo, 'private')
                if resultado['anterior'] == 'private':
                    devolver(['videos.update'])
            else:
                destino = privacidad if privacidad in PRIVACIDADES_VISIBLES else 'public'
                if servicio.cambiar_privacidad(objetivo, destino) == destino:
                    devolver(['videos.update'])
        elif accion == 'editar':
            servicio.editar_publicacion(objetivo, texto)
        else:
            servicio.eliminar_publicacion(objetivo)
    except ErrorRed as error:
        devolver(reservadas)
        logger.info('Acciones: %s rechazó %s en la cuenta %s (estado %s, %s)', red, accion, cuenta.pk,
                    getattr(error, 'estado', None), getattr(error, 'motivo', ''))
        resultado = {'ok': False, 'mensaje': _motivo_oauth(red, accion, error),
                     'codigo': str(getattr(error, 'estado', None) or getattr(error, 'motivo', '') or 'red')}
        if accion == 'eliminar' and getattr(error, 'estado', None) == 404:
            resultado['ya_no_existe'] = True
    except cuota.CuotaAgotada as agotada:
        devolver(reservadas)
        return {'ok': False, 'mensaje': agotada.mensaje, 'codigo': 'cuota'}
    except Exception:
        devolver(reservadas)
        raise
    return resultado


def llamar_red(red, cuenta, publicacion, accion, texto='', titulo='', descripcion=None, privacidad=''):
    """{'ok', 'mensaje', 'codigo'} y, si aplica, 'anterior' (privacidad de YouTube antes de ocultar) o 'ya_no_existe'
    (eliminar sobre algo que la red ya no tiene). `descripcion` None en YouTube reenvía la que el video tiene ahora.
    Nunca lanza ni devuelve el error crudo."""
    try:
        if red in ('facebook', 'instagram'):
            return _llamar_meta(red, cuenta, publicacion, accion, texto)
        return _llamar_oauth(red, cuenta, publicacion, accion, texto, titulo, descripcion, privacidad)
    except Exception as ex:
        logger.warning('Acciones: %s en la cuenta %s falló: %s', accion, cuenta.pk, type(ex).__name__)
        return {'ok': False, 'mensaje': SIN_RESPUESTA.format(red=pub.NOMBRE_RED[red]), 'codigo': type(ex).__name__}


def _tipo_importada(red, publicacion):
    """El `tipo` con el que el historial guarda la publicación (`historial_publicaciones`), para crear su fila."""
    cruda = publicacion.get('cruda') or {}
    if red == 'instagram':
        return ':'.join(parte for parte in (str(cruda.get('media_product_type') or '').lower(),
                                           str(cruda.get('media_type') or '').lower()) if parte)[:20]
    if red == 'youtube':
        return 'short' if publicacion.get('tipo') == 'short' else 'video'
    if red == 'facebook':
        return 'video' if es_video_facebook(publicacion) else 'publicacion'
    return str(cruda.get('media_type') or 'publicacion').lower()[:20]


def fila_local(cuenta, red, publicacion):
    """La `PublicacionImportada` de la publicación; si aún no estaba en el historial, se crea con lo que se ve. En YouTube
    el texto queda vacío: la lista en vivo solo trae el título y el colector completa título y descripción (no reemplaza
    un texto que ya exista, `historial_publicaciones._combinar`)."""
    from .models import PublicacionImportada
    fila, _creada = PublicacionImportada.objects.get_or_create(
        sesion_id=cuenta.pk, red=red, publicacion_id=publicacion['id'],
        defaults={'tipo': _tipo_importada(red, publicacion), 'publicada_en': publicacion.get('fecha'),
                  'texto': '' if red == 'youtube' else publicacion.get('texto') or '', 'enlace': (publicacion.get('enlace') or '')[:500],
                  'miniatura': publicacion.get('imagen') or '', 'me_gusta': publicacion.get('reacciones'),
                  'comentarios': publicacion.get('comentarios'), 'compartidos': publicacion.get('compartidos')})
    return fila


def id_fila(cuenta, red, publicacion):
    """Id de la `PublicacionImportada` (la crea si falta) para que el registro apunte a ella; None si la base falla."""
    try:
        return fila_local(cuenta, red, publicacion).pk
    except Exception as ex:
        logger.warning('Acciones: sin fila del CRM para la cuenta %s: %s', cuenta.pk, type(ex).__name__)
        return None


def _ajustar_cache(red, cuenta, media_id, cambio):
    """Aplica el cambio a la publicación en la caché de la pantalla (o la quita si `cambio` es None)."""
    clave = pub.clave_cache(red, cuenta)
    guardado = estado_compartido.get(clave)
    if not isinstance(guardado, dict) or not isinstance(guardado.get('publicaciones'), list):
        return
    nuevas = []
    for cruda in guardado['publicaciones']:
        if isinstance(cruda, dict) and str(cruda.get('id') or '') == media_id:
            if cambio is None:
                continue
            cruda = {**cruda, **cambio}
        nuevas.append(cruda)
    estado_compartido.set(clave, {**guardado, 'publicaciones': nuevas}, pub.TTL_CACHE)


def _pieza_unica(cuenta, red, media_id):
    """La pieza del Planificador que salió solo en esta publicación (si tiene más destinos, su texto no se toca)."""
    from .models import DestinoPublicacion
    destino = (DestinoPublicacion.objects.filter(status=True, sesion_id=cuenta.pk, red=red, id_externo=media_id)
               .select_related('publicacion').first())
    if destino is None or destino.publicacion.destinos.filter(status=True).count() != 1:
        return None
    return destino.publicacion


def actualizar_crm(request, cuenta, red, publicacion, accion, texto='', titulo='', nota='', anterior=''):
    """Pone al día el CRM después de que la red aceptó la acción (o de saber que ya no la tenía: `nota`). Devuelve los
    datos para refrescar la fila."""
    from .models import PublicacionImportada
    media_id = publicacion['id']
    ahora = timezone.now()
    if accion == 'editar':
        completo = '\n\n'.join(parte for parte in (titulo, texto) if parte) if red == 'youtube' else texto
        PublicacionImportada.objects.filter(sesion_id=cuenta.pk, red=red, publicacion_id=media_id).update(
            texto=completo, fecha_modificacion=ahora, usuario_modificacion=request.user)
        pieza = _pieza_unica(cuenta, red, media_id)
        if pieza is not None:
            pieza.texto = texto
            pieza.save(request=request)
        _ajustar_cache(red, cuenta, media_id, {'caption': titulo if red == 'youtube' else texto})
        fila = PublicacionImportada.objects.filter(sesion_id=cuenta.pk, red=red, publicacion_id=media_id).values_list(
            'pk', flat=True).first()
        return {'texto': titulo if red == 'youtube' else texto, 'fila': fila}
    fila = fila_local(cuenta, red, publicacion)
    if accion == 'eliminar':
        fila.eliminada_en, fila.eliminada_por, fila.eliminada_nota = ahora, request.user, nota[:120]
        fila.save(request=request)
        _ajustar_cache(red, cuenta, media_id, None)
        nombre = (request.user.get_full_name() or '').strip() or request.user.username
        return {'eliminada': True, 'eliminada_en': ahora, 'eliminada_por': nombre, 'eliminada_nota': fila.eliminada_nota,
                'fila': fila.pk}
    fila.oculta = accion == 'ocultar'
    privacidad = 'private'
    if red == 'youtube' and fila.oculta and anterior in PRIVACIDADES_VISIBLES:
        fila.privacidad_anterior = anterior
    elif red == 'youtube' and not fila.oculta:
        privacidad = fila.privacidad_anterior if fila.privacidad_anterior in PRIVACIDADES_VISIBLES else 'public'
        fila.privacidad_anterior = ''
    fila.save(request=request)
    if red == 'youtube':
        _ajustar_cache(red, cuenta, media_id, {'privacidad': privacidad})
    return {'oculta': fila.oculta, 'privacidad_anterior': fila.privacidad_anterior, 'fila': fila.pk}


def registrar(request, cuenta, red, publicacion, accion, respuesta, objeto=None):
    """Rastro de la acción en el registro del proyecto (LogEntry): quién, qué, sobre qué y qué respondió la red."""
    from core.funciones import log
    nombre = pub.NOMBRE_RED[red]
    if respuesta['ok']:
        resultado = f'{nombre} respondió bien (código {respuesta["codigo"]})'
    elif respuesta.get('ya_no_existe'):
        resultado = f'{nombre} ya no la tenía (código {respuesta["codigo"]}): se marca como eliminada, {YA_NO_ESTABA}'
    else:
        resultado = f'{nombre} lo rechazó (código {respuesta["codigo"]}): {respuesta["mensaje"]}'
    mensaje = (f'Publicaciones: {request.user.username} {VERBO[accion]} la publicación {publicacion["id"]} de '
               f'{nombre} (cuenta {cuenta.pk}). {resultado}')[:1000]
    try:
        borrada = accion == 'eliminar' and (respuesta['ok'] or respuesta.get('ya_no_existe'))
        log(mensaje, request, 'del' if borrada else 'change', obj=objeto)
    except Exception as ex:
        logger.warning('Acciones: no se pudo registrar %s en la cuenta %s: %s', accion, cuenta.pk, type(ex).__name__)
    logger.info('Acciones: %s', mensaje)


def texto_eliminada(publicacion):
    """«Eliminada de Facebook el 07/12/2026 14:05 por Ana Pérez» para la fila y la ventana; '' si no se eliminó."""
    if not publicacion.get('eliminada'):
        return ''
    fecha = publicacion.get('eliminada_en')
    if fecha is not None and timezone.is_aware(fecha):
        fecha = timezone.localtime(fecha)
    texto = f"Eliminada de {pub.NOMBRE_RED.get(publicacion.get('red'), 'la red')}"
    if fecha is not None:
        texto += f' el {fecha:%d/%m/%Y %H:%M}'
    if publicacion.get('eliminada_por'):
        texto += f" por {publicacion['eliminada_por']}"
    if publicacion.get('eliminada_nota'):
        texto += f" ({publicacion['eliminada_nota']})"
    return texto
