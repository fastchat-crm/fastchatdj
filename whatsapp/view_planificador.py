"""Planificador de contenido: `/publicaciones/planificador/` (Contenido › Planificador).

Dos vistas: el Tablero (`pestana=tablero`, la de entrada: pestañas por lo que toca hacer, Para revisar, Necesitan
arreglo, Programadas, Publicándose cuando hay y Publicadas, cada una una lista paginada, más los filtros de red, tipo y
texto; un borrador cuya hora ya pasó va a Necesitan arreglo junto con las piezas con error) y el Calendario
(`pestana=plan`, por mes o semana). Las URL de antes siguen: `pestana=piezas`, `aprobacion` y `publicadas` abren el tablero con el
filtro equivalente; sin `pestana`, `pieza`, `editar`, `nueva`, `vista`, `mes` o `semana` abren el calendario como antes.
GET: `pestana`, `vista` (mes|semana), `mes` (AAAA-MM), `semana` (AAAA-MM-DD), `pieza` (panel con el detalle y la
revisión antes de publicar), `nueva=1` o `editar=<id>` (formulario en la ventana modal `#pl-modal-pieza`), `estado`,
`red`, `tipo`, `q` y `pagina` del tablero. El formulario se envía con la vista y los filtros en la URL y, al guardar,
vuelve a ellos. POST (`action`): guardar, aprobar, volver_borrador, descartar, reintentar y armar_reel (pone el video
del reel en la cola); todos con CSRF y de vuelta con un mensaje. GET `estado_video=<id>` devuelve en JSON el estado del
armado del reel (la pantalla lo consulta mientras está en cola). POST `clip_pedir` (escena y descripción, tras "esto es
lo que pasará") y `clip_quitar` manejan la escena en video con IA (`whatsapp/reel_clip.py`); GET `estado_clips=<id>` dice
en JSON si un clip se sigue generando (solo lee la pieza: MiniMax lo consulta el cron).
POST `ia_proponer` e `ia_imagen` (JSON) proponen texto
o generan una imagen con IA (`whatsapp/crear_con_ia.py`); GET `ia_imagen=<token>` devuelve esa imagen, solo a quien la
generó, hasta que se guarda con el borrador (`imagen_ia` en el POST de guardar) o vence. Permiso: `secure_module` por prefijo (quien tiene `/publicaciones/` abre esta ruta). Reglas
y alcance en `whatsapp/planificador.py`: una pieza ajena responde igual que una inexistente. Ver
.ai/docs/planificador_contenido.md.
"""
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, prefetch_related_objects
from django.http import HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.utils import timezone

from core.funciones import addData, log, secure_module
from seguridad.etapas import URL_CONECTAR_REDES
from seguridad.idioma import con_idioma

from . import bandeja, crear_con_ia, planificador, reel_clip, semaforo_publicaciones
from .planificador import ICONO_RED, NOMBRE_RED, PROVEEDOR_RED, CambioNoPermitido, SinPermiso, nombre_cuenta

URL = '/publicaciones/planificador/'
TITULO = 'Planificador de contenido'
PLANTILLA = 'whatsapp/planificador/planificador.html'
VISTAS = (('tablero', 'Tablero', 'fa fa-table-columns'), ('plan', 'Calendario', 'fa fa-calendar-days'))
PESTANAS_ANTES = {'piezas': '', 'aprobacion': 'borrador', 'publicadas': 'publicada'}
PARAMETROS_CALENDARIO = ('pieza', 'editar', 'nueva', 'vista', 'mes', 'semana')
PESTANAS_TABLERO = (('revisar', 'Para revisar', 'fa fa-list-check'),
                    ('arreglar', 'Necesitan arreglo', 'fa fa-triangle-exclamation'),
                    ('programada', 'Programadas', 'fa fa-calendar-check'),
                    ('publicando', 'Publicándose', 'fa fa-paper-plane'),
                    ('publicada', 'Publicadas', 'fa fa-circle-check'))
ESTADO_ANTES = {'borrador': 'revisar', 'error': 'arreglar'}
TEXTO_HORA_PASO = 'La hora ya pasó: elige una nueva.'
VACIO_PESTANA = {
    'revisar': 'No hay borradores esperando tu aprobación. Crea uno con IA o a mano.',
    'arreglar': 'Nada que arreglar: ninguna pieza con error ni con la hora vencida.',
    'programada': 'No hay piezas programadas. Las que apruebes aparecen aquí y salen solas a su hora.',
    'publicando': 'Nada se está publicando ahora.',
    'publicada': 'Todavía no se ha publicado ninguna pieza.',
}
OPCIONALES = ('publicando',)
COLOR_ESTADO = {**semaforo_publicaciones.COLOR_ESTADO, 'programada': 'azul', 'revisar': 'gris', 'arreglar': 'rojo'}
ASCENDENTES = ('revisar', 'programada', 'publicando')
DIAS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre')
ICONO_TIPO = {'publicacion': 'fa fa-images', 'historia': 'fa fa-mobile-screen', 'reel': 'fa fa-film',
              'carrusel': 'fa fa-clone'}
TIPOS_FILTRO = (('publicacion', 'Publicación'), ('historia', 'Historia'), ('carrusel', 'Carrusel'), ('reel', 'Reel'))
MOTIVO_CORTO = {'fuera_de_hora': 'Vencida', 'cuenta_desconectada': 'Cuenta desconectada', 'sin_acceso': 'Sin acceso',
                'token_vencido': 'Acceso vencido', 'formato': 'Formato rechazado', 'permiso': 'Falta un permiso',
                'revisar': 'Revisar a mano', 'agotado': 'Sin respuesta de Meta', 'contenedor': 'Imagen rechazada',
                'sin_imagen': 'Falta la imagen', 'tipo': 'Tipo no disponible', 'cupo': 'Cupo de Instagram',
                'cupo_reels': 'Cupo de reels de Facebook', 'permanente': 'Rechazada', 'huella': 'Cambió tras aprobarse',
                'transitorio': 'Reintentando', 'contenedor_en_proceso': 'Procesando imagen',
                'cuenta_eliminada': 'Cuenta eliminada'}
ACCIONES = {'aprobar': (planificador.aprobar, 'Aprobó'), 'volver_borrador': (planificador.volver_a_borrador, 'Pasó a borrador'),
            'descartar': (planificador.descartar, 'Descartó'), 'reintentar': (planificador.reintentar, 'Reintentó'),
            'armar_reel': (planificador.encolar_reel, 'Puso en cola el video de')}
ESTADO_VIDEO = {'pendiente': ('gris', 'En cola', 'Tu video está en cola: empieza en cuanto termine el anterior.'),
                'procesando': ('amarillo', 'Armando el video', 'Armando tu video… tarda unos 2 minutos.'),
                'listo': ('verde', 'Video listo', 'Revisa el video y, si te gusta, aprueba la pieza: sale como reel en '
                                                   'Instagram y Facebook a su hora.'),
                'error': ('rojo', 'No se pudo armar', '')}
FRASE_VIDEO_SALIDA = {
    'programada': 'Aprobado: sale como reel en Instagram y Facebook a su hora.',
    'publicando': 'Saliendo como reel en Instagram y Facebook.',
    'publicada': 'Publicado. El video se borra del servidor 30 días después de publicado.',
    'error': 'El video está listo; arriba dice qué falló en cada red.',
}
REDES_FILTRO = tuple((red, NOMBRE_RED[red]) for red in PROVEEDOR_RED.values())
LIMITE_PAGINA = 24
ANIOS = (2000, 2100)


def fecha_larga(valor):
    return f'{DIAS[valor.weekday()]} {valor.day} de {MESES[valor.month - 1]}'


def fecha_corta(valor):
    return f'{DIAS[valor.weekday()][:3]} {valor.day} {MESES[valor.month - 1][:3]}'


class FuenteReal:
    """Las piezas que ve el usuario, leídas de la base."""

    def __init__(self, usuario):
        self.usuario = usuario
        self.base = planificador.piezas_visibles(usuario)
        self.vista_completa = planificador.ids_vista_completa(usuario)

    def rango(self, inicio, fin, filtros=None):
        consulta = self.filtrada(filtros) if filtros else self.base
        if filtros and filtros.get('ver'):
            consulta = consulta.filter(estado__in=ESTADOS_VER[filtros['ver']])
        consulta = consulta.filter(programada_para__gte=inicio, programada_para__lt=fin)
        if filtros and filtros.get('red'):
            consulta = consulta.distinct()
        return planificador.con_medios(list(planificador.con_destinos(consulta).order_by('programada_para', 'id')))

    def filtrada(self, filtros):
        """Las piezas visibles con los filtros de red, tipo y texto (el estado lo pone cada columna)."""
        consulta = self.base
        if filtros['tipo']:
            consulta = consulta.filter(tipo=filtros['tipo'])
        if filtros['red']:
            consulta = consulta.filter(destinos__status=True, destinos__red=filtros['red'])
        if filtros['q']:
            consulta = consulta.filter(Q(titulo__icontains=filtros['q']) | Q(texto__icontains=filtros['q']))
        return consulta

    def columna(self, clave, filtros, ahora, desde=0, cuantas=LIMITE_PAGINA):
        orden = ('programada_para', 'id') if clave in ASCENDENTES else ('-programada_para', '-id')
        consulta = self.filtrada(filtros).filter(condicion_pestana(clave, ahora))
        return planificador.con_medios(list(planificador.con_destinos(consulta).order_by(*orden)[desde:desde + cuantas]))

    def conteo(self, filtros, ahora):
        return self.filtrada(filtros).order_by().aggregate(**{
            clave: Count('id', filter=condicion_pestana(clave, ahora), distinct=True) for clave, _, _ in PESTANAS_TABLERO})

    def ve_comentarios(self, red):
        if not hasattr(self, '_rutas'):
            self._rutas = bandeja.rutas_del_usuario(self.usuario)
        return bandeja.ruta_permiso_comentarios(self._rutas, red, (red,)) is not None

    def pieza(self, pk):
        pieza = planificador.buscar(self.usuario, pk)
        if pieza is not None:
            pieza.destinos_activos = planificador.destinos_de(pieza)
        return pieza

    def cuentas(self, pieza=None):
        return list(planificador.cuentas_para(self.usuario, pieza))


def _mes_pedido(texto, hoy):
    try:
        anio, mes = (int(parte) for parte in str(texto or '').split('-'))
        if ANIOS[0] <= anio <= ANIOS[1]:
            return date(anio, mes, 1)
    except (TypeError, ValueError):
        pass
    return hoy.replace(day=1)


def _semana_pedida(texto, hoy):
    try:
        dia = datetime.strptime(str(texto or ''), '%Y-%m-%d').date()
    except ValueError:
        dia = hoy
    if not ANIOS[0] <= dia.year <= ANIOS[1]:
        dia = hoy
    return dia - timedelta(days=dia.weekday())


def condicion_pestana(clave, ahora):
    """Qué piezas van en cada pestaña del tablero. Un borrador cuya hora ya pasó no se puede aprobar: va a Necesitan
    arreglo (con las de error), no a Para revisar."""
    if clave == 'revisar':
        return Q(estado='borrador', programada_para__gt=ahora)
    if clave == 'arreglar':
        return Q(estado='error') | Q(estado='borrador', programada_para__lte=ahora)
    return Q(estado=clave)


def para_atender(usuario, rutas=None, ahora=None, limite=5):
    """Las piezas de Necesitan arreglo (con error o con la hora vencida) para el aviso del Panel: el total, las
    `limite` más recientes con su motivo y los enlaces al Planificador. None si no hay o el rol no abre el
    Planificador. Dos consultas más la de sus destinos."""
    if rutas is not None and not bandeja.puede_abrir(rutas, URL):
        return None
    ahora = ahora or timezone.now()
    consulta = planificador.piezas_visibles(usuario).filter(condicion_pestana('arreglar', ahora))
    total = consulta.order_by().count()
    if not total:
        return None
    filas = []
    for pieza in planificador.con_destinos(consulta).order_by('-programada_para', '-id')[:limite]:
        destinos = planificador.destinos_de(pieza)
        momento = pieza.programada_para
        filas.append(SimpleNamespace(
            id=pieza.pk, titulo=pieza.titulo, cuando=f'{fecha_corta(momento).capitalize()} · {momento:%H:%M}',
            relativo=cuando_relativo(momento, ahora),
            motivo=_motivo_corto(pieza, destinos) or ('La hora ya pasó' if pieza.estado == 'borrador' else 'Con error'),
            redes=sorted({(d.red, ICONO_RED.get(d.red, 'fa fa-share-nodes')) for d in destinos}),
            url=f'{URL}?pestana=tablero&estado=arreglar&pieza={pieza.pk}#pl-detalle'))
    return SimpleNamespace(total=total, piezas=filas, mas=total - len(filas),
                           url=f'{URL}?pestana=tablero&estado=arreglar')


def _hora_sugerida(ahora):
    """Para "Cambiar hora": dentro de una hora, redondeada al siguiente cuarto de hora."""
    base = (ahora + timedelta(hours=1)).replace(second=0, microsecond=0)
    return (base + timedelta(minutes=(15 - base.minute % 15) % 15)).strftime(planificador.FORMATO_FECHA)


def _intentos(destinos):
    fallidos = max((d.intentos for d in destinos), default=0)
    if not fallidos:
        return '—'
    return f'{fallidos} de {max(d.max_intentos for d in destinos)}'


def _motivo_corto(pieza, destinos):
    for destino in destinos:
        if destino.estado in ('error', 'revisar') or (destino.estado == 'pendiente' and destino.error_codigo
                                                    and pieza.estado != 'borrador'):
            return MOTIVO_CORTO.get(destino.error_codigo, 'Con error')
    return ''


def _azul(color, programada):
    """Programado va en azul y publicado en verde: el semáforo pinta los dos de verde."""
    return 'azul' if programada and color == 'verde' else color


def _enlace_seguro(enlace):
    enlace = (enlace or '').strip()
    return enlace if enlace.lower().startswith('https://') else ''


def _salio(destino, pieza):
    """Ya está en la red: el destino se publicó y la pieza pasó de programada (nunca en borradores ni programadas)."""
    return destino.estado == 'publicada' and pieza.estado not in ('borrador', 'programada')


def _destino(destino, pieza):
    return SimpleNamespace(
        red=destino.red, sesion_id=destino.sesion_id, cuenta=nombre_cuenta(destino.sesion), icono=ICONO_RED.get(destino.red, 'fa fa-share-nodes'),
        color=_azul(semaforo_publicaciones.color_destino(destino, pieza.estado), destino.estado == 'pendiente'),
        estado_nombre=semaforo_publicaciones.nombre_destino(destino, pieza.estado), estado=destino.estado,
        id_externo=destino.id_externo, enlace=_enlace_seguro(destino.enlace_publicado) if _salio(destino, pieza) else '',
        comentarios='', comentarios_texto='Comentarios', red_nombre=NOMBRE_RED.get(destino.red, destino.red),
        enlace_texto=f'Ver en {NOMBRE_RED.get(destino.red, destino.red)}', publicada_en=destino.publicada_en,
        salio=_salio(destino, pieza), motivo=MOTIVO_CORTO.get(destino.error_codigo, 'Con error') if destino.estado in ('error', 'revisar') else '',
        detalle=destino.error_detalle if destino.estado in ('error', 'revisar') or destino.error_codigo else '',
        conectar=(f'{URL_CONECTAR_REDES}?revisar={destino.sesion_id}#cuenta-{destino.sesion_id}'
                  if destino.estado == 'error' and destino.error_codigo == 'permiso' else ''))


def cuando_relativo(momento, ahora):
    """"en 3 h", "hace 2 días": cuánto falta para la hora de la pieza o cuánto hace que pasó."""
    segundos = (momento - ahora).total_seconds()
    minutos = int(abs(segundos) // 60)
    if minutos < 1:
        return 'ahora'
    if minutos < 60:
        cantidad = f'{minutos} min'
    elif minutos < 48 * 60:
        cantidad = f'{minutos // 60} h'
    else:
        dias = minutos // (24 * 60)
        cantidad = f'{dias} días'
    return f'en {cantidad}' if segundos > 0 else f'hace {cantidad}'


def _persona(usuario):
    if usuario is None:
        return ''
    return (usuario.get_full_name() or usuario.username or '').strip()


def _salio_en(pieza, destinos, ahora):
    """Cuándo salió de verdad una publicada (la última red), con el día, la hora y cuánto hace; None si no salió."""
    if pieza.estado != 'publicada':
        return None
    momentos = [d.publicada_en for d in destinos if d.estado == 'publicada' and d.publicada_en]
    momento = max(momentos) if momentos else pieza.programada_para
    return SimpleNamespace(dia=fecha_corta(momento), hora=f'{momento:%H:%M}', relativo=cuando_relativo(momento, ahora))


def presentar(pieza, ahora, seleccion=None, vista_completa=frozenset(), usuario_id=None):
    """Lo que la plantilla pinta de una pieza: textos, colores del semáforo y destinos, sin más consultas."""
    destinos = planificador.destinos_de(pieza)
    semaforo = semaforo_publicaciones.evaluar(pieza, destinos, ahora)
    momento = pieza.programada_para
    en_curso = any(d.estado in ('publicando', 'publicada') for d in destinos)
    aprueba = bool(destinos) and (vista_completa is None or all(d.sesion_id in vista_completa for d in destinos))
    toca = aprueba or (pieza.estado == 'borrador' and usuario_id is not None and pieza.usuario_creacion_id == usuario_id)
    editable = pieza.estado in planificador.EDITABLES and not en_curso
    creada = f'Creada por {_persona(pieza.usuario_creacion) or "alguien del equipo"}'
    if pieza.fecha_registro:
        creada += f' el {pieza.fecha_registro.day} de {MESES[pieza.fecha_registro.month - 1]} a las {pieza.fecha_registro:%H:%M}'
    if pieza.aprobada_por_id and pieza.aprobada_en:
        creada += f' · aprobada por {_persona(pieza.aprobada_por)} el {pieza.aprobada_en.day} de ' \
                  f'{MESES[pieza.aprobada_en.month - 1]} a las {pieza.aprobada_en:%H:%M}'
    presentados = [_destino(d, pieza) for d in destinos]
    medios = _medios(pieza)
    return SimpleNamespace(
        id=pieza.pk, titulo=pieza.titulo, texto=pieza.texto, enlace=pieza.enlace, tipo=pieza.tipo,
        tipo_nombre=pieza.get_tipo_display(), tipo_icono=ICONO_TIPO.get(pieza.tipo, 'fa fa-images'),
        estado=pieza.estado, estado_nombre=pieza.get_estado_display(), color=_azul(semaforo.color, pieza.estado == 'programada'), frase=semaforo.frase,
        progreso=semaforo.progreso, accion=semaforo.accion, url_accion=semaforo.url, fecha=momento.date(),
        hora=f'{momento:%H:%M}', valor_hora=momento.strftime(planificador.FORMATO_FECHA), fecha_larga=fecha_larga(momento), fecha_corta=fecha_corta(momento),
        relativo=cuando_relativo(momento, ahora),
        creada_corta=(f'{fecha_corta(pieza.fecha_registro)} · {pieza.fecha_registro:%H:%M}' if pieza.fecha_registro else ''),
        creador=_persona(pieza.usuario_creacion) or 'alguien del equipo',
        vencida=pieza.estado == 'error' or (pieza.estado == 'borrador' and momento <= ahora),
        imagen=medios[0].url if medios else (pieza.imagen.url if pieza.imagen else ''), medios=medios,
        ia=pieza.generado_con_ia, motivo=pieza.motivo_error,
        motivo_corto=_motivo_corto(pieza, destinos), destinos=presentados, enlaces=[d for d in presentados if d.enlace],
        fallos=[d for d in presentados if d.motivo], medio=_medio_tarjeta(pieza, medios),
        hay_permiso=any(d.estado == 'error' and d.error_codigo == 'permiso' for d in destinos),
        en_curso=en_curso, solo_hora=False,
        saliendo=pieza.estado in ('programada', 'publicando') and momento <= ahora,
        salio_en=_salio_en(pieza, destinos, ahora),
        respuestas=0, url_respuestas='',
        comentarios=[],
        redes=sorted({d.red for d in destinos}), activa=pieza.pk == seleccion, intentos=_intentos(destinos),
        puede_aprobar=aprueba, editable=editable, puede_editar=editable and toca, puede_descartar=editable and toca,
        puede_detener=aprueba and planificador.detenible(pieza, destinos), hay_revisar=any(d.estado == 'revisar' for d in destinos),
        reintentable=pieza.estado == 'error' and ahora <= planificador.vence_en(pieza),
        aprobada_por=_persona(pieza.aprobada_por) if pieza.aprobada_por_id else '', historial=creada,
        revision=[], bloqueada=False, faltan=[], que_pasara=[], reel=None)


def _medio_tarjeta(pieza, medios):
    """Qué medio lleva la pieza, para la fila del tablero: la etiqueta ("Imagen", "Carrusel · 4 imágenes",
    "Video · 24 s", "Reel · falta armar el video", "Solo texto") y lo que abre la miniatura en Fancybox."""
    imagenes = [m.url for m in medios] or ([pieza.imagen.url] if pieza.imagen else [])
    if pieza.tipo == 'reel' and pieza.video:
        segundos = f' · {pieza.duracion_seg} s' if pieza.duracion_seg else ''
        return SimpleNamespace(clave='video', etiqueta=f'Video{segundos}', icono='fa fa-film',
                               galeria=[SimpleNamespace(url=pieza.video.url, video=True)])
    galeria = [SimpleNamespace(url=url, video=False) for url in imagenes]
    if pieza.tipo == 'reel':
        return SimpleNamespace(clave='sin_video', etiqueta='Reel · falta armar el video', icono='fa fa-film',
                               galeria=galeria)
    if pieza.tipo == 'carrusel':
        return SimpleNamespace(clave='carrusel', etiqueta=f'Carrusel · {len(imagenes)} imágenes', icono='fa fa-clone',
                               galeria=galeria)
    if imagenes:
        etiqueta = 'Historia · imagen' if pieza.tipo == 'historia' else 'Imagen'
        return SimpleNamespace(clave='imagen', etiqueta=etiqueta, icono='fa fa-image', galeria=galeria)
    return SimpleNamespace(clave='texto', etiqueta='Solo texto', icono='fa fa-align-left', galeria=[])


def _medios(pieza):
    """Las imágenes del carrusel (o del reel) para la vista previa (url, texto alternativo y número), sin más consultas
    si vienen precargadas (`con_medios`)."""
    if pieza.tipo not in ('carrusel', 'reel'):
        return []
    medios = planificador.medios_de(pieza)
    return [SimpleNamespace(id=m.pk, url=m.imagen.url, nombre=m.imagen.name, numero=numero, total=len(medios),
                            alt=m.texto_alternativo or f'Imagen {numero} de {len(medios)} del carrusel {pieza.titulo}',
                            texto_alternativo=m.texto_alternativo)
            for numero, m in enumerate(medios, 1)]


def _estado_video(trabajo, pieza):
    """(estado, color, nombre, frase) del armado del reel para la pantalla."""
    if pieza.video:
        return ('listo',) + ESTADO_VIDEO['listo']
    if trabajo is None or trabajo.estado == 'listo':
        return ('', 'gris', 'Sin video', 'Revisa la vista previa y arma el video cuando esté como quieres.')
    color, nombre, frase = ESTADO_VIDEO[trabajo.estado]
    if trabajo.estado == 'error':
        frase = trabajo.motivo_error or 'No se pudo armar el video. Vuelve a intentarlo.'
    return trabajo.estado, color, nombre, frase


ESTADO_CLIP = {'generando': ('amarillo', 'Generando'), 'listo': ('verde', 'Clip listo'), 'error': ('rojo', 'No se pudo')}


def _clips(pieza, medios, fotogramas, abierto, usuario):
    """Las escenas en video con IA del panel: los clips de cada escena y, si se puede pedir uno, el formulario con
    "esto es lo que pasará" (el costo solo para el Administrador de la plataforma)."""
    from seguridad.perfiles import es_administrador_plataforma
    vigentes = reel_clip.vigentes(pieza, [SimpleNamespace(imagen=SimpleNamespace(name=m.nombre)) for m in medios])
    lista = []
    for clip in vigentes:
        color, nombre = ESTADO_CLIP.get(clip.get('estado'), ESTADO_CLIP['error'])
        url = ''
        if clip.get('estado') == 'listo' and clip.get('archivo'):
            try:
                url = pieza.video.storage.url(clip['archivo'])
            except Exception:
                url = ''
        lista.append(SimpleNamespace(id=clip['id'], escena=clip['escena'], estado=clip.get('estado'), color=color,
                                     nombre=nombre, descripcion=clip.get('descripcion', ''), motivo=clip.get('motivo', ''),
                                     url=url, duracion=clip.get('duracion')))
    con_clip = {c.escena: c for c in lista}
    for fotograma in fotogramas:
        fotograma.clip = con_clip.get(fotograma.escena)
    en_curso = any(c.estado == 'generando' for c in lista)
    if not abierto or not fotogramas:
        return SimpleNamespace(abierto=False, lista=lista, en_curso=en_curso, puede=False, escenas=[], pasara=[], aviso='',
                               segundos=0, lleno=False)
    textos = {}
    for fotograma in fotogramas:
        textos.setdefault(fotograma.escena, []).append(fotograma)
    listos = [c for c in lista if c.estado == 'listo']
    escenas = [SimpleNamespace(numero=n, url=f[0].url, tipo=f[0].tipo, texto=' '.join(x.texto for x in f)[:600],
                               nombre={'gancho': 'Gancho', 'cierre': 'Cierre'}.get(f[0].tipo, 'Frase'),
                               clip=con_clip.get(n), libre=con_clip.get(n) is None or con_clip[n].estado != 'listo')
               for n, f in sorted(textos.items())]
    lleno = len(listos) >= reel_clip.CLIPS_MAXIMO
    _perfil, clave, aviso = reel_clip.disponibilidad(usuario, pieza)
    segundos = reel_clip.duracion_clip(len(medios))
    admin = es_administrador_plataforma(usuario)
    return SimpleNamespace(
        abierto=True, lista=lista, en_curso=en_curso, puede=not aviso and not en_curso and not lleno, escenas=escenas,
        pasara=reel_clip.que_pasara(segundos, admin, clave) if not aviso else [], aviso=aviso, segundos=segundos,
        lleno=lleno, maximo=reel_clip.CLIPS_MAXIMO,
        primera=next((e for e in escenas if e.libre and e.tipo == 'frase'), None) or next((e for e in escenas if e.libre), None))


def _con_reel(presentada, pieza, ahora, usuario=None):
    """Lo propio del reel en el panel: la vista previa por fotogramas, el estado del armado, el video y, si se puede
    armar, "esto es lo que pasará" con el tope del mes."""
    from . import reel
    if pieza.tipo != 'reel':
        presentada.reel = None
        return presentada
    gancho, frases, cierre = planificador.textos_reel(pieza)
    medios = presentada.medios
    fotogramas = []
    if planificador.REEL_MINIMO <= len(medios) <= planificador.REEL_MAXIMO and gancho and cierre and \
            planificador.FRASES_MINIMO <= len(frases):
        for numero, escena in enumerate(reel.escenas(len(medios), gancho, frases, cierre), 1):
            fotogramas.append(SimpleNamespace(numero=numero, url=medios[escena['imagen']].url, tipo=escena['tipo'], clip=None,
                                              texto=escena['texto'], escena=escena['imagen'] + 1,
                                              tiempo=f'{escena["inicio"]:.1f}–{escena["fin"]:.1f} s'.replace('.', ',')))
    trabajo = planificador.trabajo_de(pieza)
    estado, color, nombre, frase = _estado_video(trabajo, pieza)
    if pieza.video and pieza.estado != 'borrador':
        frase = FRASE_VIDEO_SALIDA.get(pieza.estado, FRASE_VIDEO_SALIDA['programada'])
    destinos = planificador.destinos_de(pieza)
    en_curso = estado in planificador.ACTIVOS_VIDEO
    armable = (pieza.estado == 'borrador' and not pieza.video and not en_curso and presentada.puede_editar
               and not planificador.faltan_guion(pieza))
    cupo = planificador.cupo_reels(planificador.cliente_de(destinos), ahora) if armable else None
    marca, _color = planificador._marca_de(planificador.cliente_de(destinos), destinos) if destinos else ('', '')
    if en_curso:
        presentada.puede_editar = presentada.editable = False
    abierto = (pieza.estado == 'borrador' and not pieza.video and not en_curso and presentada.puede_editar
               and usuario is not None)
    clips = _clips(pieza, medios, fotogramas, abierto, usuario)
    bloqueo = planificador.bloqueo_cupo(cupo) if cupo else ''
    if armable and clips.en_curso:
        bloqueo = reel_clip.TEXTO_ESPERA_CLIP
    presentada.reel = SimpleNamespace(clips=clips,
        fotogramas=fotogramas, total=int(reel.DURACION), estado=estado, color=color, nombre=nombre, frase=frase,
        video=pieza.video.url if pieza.video else '', duracion=pieza.duracion_seg, en_curso=en_curso,
        musica=(pieza.guion or {}).get('musica_nombre', '') if pieza.musica else '', armable=armable,
        marca=marca, iniciales=reel.iniciales(marca), color_marca=_color,
        pasara=planificador.que_pasara_armar(pieza, cupo) if cupo else [],
        bloqueo=bloqueo, cupo=cupo)
    return presentada


def _con_comentarios(presentada, fuente, vista_completa):
    """Enlace a los comentarios de cada red donde ya salió: hace falta el id en la red, que la cuenta sea de su vista
    completa y que su rol abra los comentarios de esa red. Sin consultas por tarjeta (los permisos se leen una vez)."""
    con = []
    if presentada.tipo == 'historia':
        presentada.comentarios = con
        return presentada
    for destino in presentada.destinos:
        if (destino.salio and destino.id_externo
                and (vista_completa is None or destino.sesion_id in vista_completa) and fuente.ve_comentarios(destino.red)):
            destino.comentarios = (f'{bandeja.url_comentarios(destino.red)}?'
                                   f'{urlencode({"criterio": destino.id_externo, "sesion": destino.sesion_id})}')
            con.append(destino)
    if len(con) > 1:
        for destino in con:
            destino.comentarios_texto = f'Comentarios en {destino.red_nombre}'
    presentada.comentarios = con
    return presentada


def con_respuestas_historia(presentadas):
    """Respuestas por mensaje a las historias publicadas (`InteraccionHistoria` con el id que dio cada red), en una
    consulta, y el enlace al chat de la más reciente."""
    from core.funciones import encrypt_sesion_id
    from .models import InteraccionHistoria
    historias = [p for p in presentadas if p.tipo == 'historia' and p.estado == 'publicada']
    claves = {(d.sesion_id, d.id_externo): p for p in historias for d in p.destinos if d.salio and d.id_externo}
    if not claves:
        return presentadas
    filas = (InteraccionHistoria.objects
             .filter(tipo='respuesta', id_historia__in=sorted({i for _s, i in claves}),
                     mensaje__conversacion__contacto__sesion_id__in=sorted({s for s, _i in claves}))
             .order_by('-mensaje__fecha')
             .values_list('mensaje__conversacion__contacto__sesion_id', 'id_historia', 'mensaje__conversacion_id'))
    for sesion_id, id_historia, conversacion_id in filas:
        pieza = claves.get((sesion_id, id_historia))
        if pieza is None:
            continue
        pieza.respuestas += 1
        if not pieza.url_respuestas:
            pieza.url_respuestas = f'{bandeja.PREFIJO_CONVERSACIONES}?conv={encrypt_sesion_id(conversacion_id)}'
    return presentadas


def _con_revision(presentada, pieza, ahora, medidas=None):
    puntos = planificador.revision(pieza, planificador.destinos_de(pieza), medidas=medidas, ahora=ahora)
    presentada.revision = puntos
    presentada.que_pasara = planificador.que_pasara(pieza, planificador.destinos_de(pieza))
    presentada.faltan = planificador.bloqueantes(puntos)
    presentada.bloqueada = bool(presentada.faltan)
    presentada.solo_hora = presentada.vencida and len(presentada.faltan) == 1 and presentada.faltan[0] == TEXTO_HORA_PASO
    return presentada


def _con_cuentas(piezas):
    """La conexión de las cuentas de varias piezas en dos consultas (la revisión mira el acceso de cada cuenta)."""
    sesiones = [d.sesion for p in piezas for d in planificador.destinos_de(p)]
    if sesiones:
        prefetch_related_objects(sesiones, 'config_instagram', 'config_messenger')


def _dia(fecha, piezas, hoy, mes=None):
    return SimpleNamespace(fecha=fecha, numero=fecha.day, del_mes=mes is None or fecha.month == mes, hoy=fecha == hoy,
                           nombre=DIAS[fecha.weekday()][:3].capitalize(), titulo=fecha_larga(fecha).capitalize(),
                           piezas=[p for p in piezas if p.fecha == fecha])


def _pestana(request, pestana=None):
    """'tablero' o 'plan'. Sin `pestana`, los parámetros del calendario de siempre (y un POST a la URL sola, el de los
    formularios del calendario) siguen en el calendario."""
    pestana = pestana if pestana is not None else request.GET.get('pestana')
    if pestana == 'plan':
        return 'plan'
    if pestana == 'tablero' or pestana in PESTANAS_ANTES:
        return 'tablero'
    if request.method == 'POST' or any(request.GET.get(clave) for clave in PARAMETROS_CALENDARIO):
        return 'plan'
    return 'tablero'


def _filtros(request, pestana=None):
    claves = {clave for clave, _, _ in PESTANAS_TABLERO}
    tipos = ('publicacion', 'historia', 'reel', 'carrusel')
    estado = ESTADO_ANTES.get(request.GET.get('estado'), request.GET.get('estado'))
    if estado not in claves:
        antes = PESTANAS_ANTES.get(pestana if pestana is not None else request.GET.get('pestana'), '')
        estado = ESTADO_ANTES.get(antes, antes)
    red = request.GET.get('red') if request.GET.get('red') in dict(REDES_FILTRO) else ''
    tipo = request.GET.get('tipo') if request.GET.get('tipo') in tipos else ''
    return {'estado': estado, 'red': red, 'tipo': tipo, 'q': (request.GET.get('q') or '').strip()[:100]}


VER_CALENDARIO = (('pendientes', 'Pendientes (borrador o con error)'), ('programadas', 'Programadas'),
                  ('publicadas', 'Publicadas'))
ESTADOS_VER = {'pendientes': ('borrador', 'error'), 'programadas': ('programada', 'publicando'),
               'publicadas': ('publicada',)}
CLAVES_VOLVER_PLAN = ('vista', 'mes', 'semana', 'q', 'red', 'tipo', 'ver')


def _filtros_calendario(request):
    """Filtros del calendario: los del tablero (red, tipo y texto) y qué piezas ver."""
    filtros = {**_filtros(request), 'estado': ''}
    filtros['ver'] = request.GET.get('ver') if request.GET.get('ver') in ESTADOS_VER else ''
    return filtros


def _pagina(request):
    try:
        return max(1, min(int(request.GET.get('pagina') or 1), 10000))
    except (TypeError, ValueError):
        return 1


def _qs_tablero(filtros, pagina=1, **cambios):
    """El tablero con sus filtros: a donde vuelve quien edita, aprueba o reintenta desde él."""
    valores = {**filtros, **cambios}
    consulta = {'pestana': 'tablero', **{clave: valor for clave, valor in valores.items() if valor}}
    if pagina > 1 and valores.get('estado'):
        consulta['pagina'] = pagina
    return urlencode(consulta)


def _pestana_inicial(conteo):
    """Sin pestaña elegida, la primera con piezas en el orden de lo que toca hacer."""
    for clave in ('revisar', 'arreglar', 'programada', 'publicando', 'publicada'):
        if conteo.get(clave):
            return clave
    return 'revisar'


def _lista(request, fuente, filtros, total, ahora, vista_completa, yo):
    """Las piezas de la pestaña elegida, paginadas de a `LIMITE_PAGINA`. Los borradores llevan la revisión, para avisar
    en la tarjeta qué falta corregir en vez de invitar a aprobar."""
    clave = filtros['estado']
    paginas = max(1, -(-total // LIMITE_PAGINA))
    pagina = min(_pagina(request), paginas)
    desde = (pagina - 1) * LIMITE_PAGINA
    crudas = fuente.columna(clave, filtros, ahora, desde, LIMITE_PAGINA)
    borradores = [p for p in crudas if p.estado == 'borrador']
    if borradores:
        _con_cuentas(borradores)
    piezas = []
    for pieza in crudas:
        presentada = _con_comentarios(presentar(pieza, ahora, None, vista_completa, yo), fuente, vista_completa)
        if pieza.estado == 'borrador' and (presentada.puede_aprobar or presentada.puede_editar):
            _con_revision(presentada, pieza, ahora)
        piezas.append(presentada)
    con_respuestas_historia(piezas)
    paginacion = SimpleNamespace(
        pagina=pagina, paginas=paginas, total=total, desde=desde + 1 if total else 0, hasta=min(desde + LIMITE_PAGINA, total),
        anterior=_qs_tablero(filtros, pagina - 1) if pagina > 1 else '',
        siguiente=_qs_tablero(filtros, pagina + 1) if pagina < paginas else '')
    return piezas, paginacion


def _opciones_cuentas(form, cuentas):
    valor = form['cuentas'].value() or []
    marcadas = {str(v) for v in valor}
    return [SimpleNamespace(id=c.id, nombre=nombre_cuenta(c), red=PROVEEDOR_RED[c.proveedor],
                            icono=ICONO_RED[PROVEEDOR_RED[c.proveedor]], marcada=str(c.id) in marcadas,
                            conectada=planificador.cuenta_lista(c) is None,
                            carrusel=PROVEEDOR_RED[c.proveedor] in planificador.REDES_CARRUSEL) for c in cuentas]


def _medios_form(form, pieza):
    """Las imágenes que el carrusel ya tiene, en el orden del formulario (tras un error, el que se envió; las nuevas
    no se conservan): lo que pinta la lista para ordenar y quitar."""
    if pieza is None:
        return []
    actuales = {f'm{m.pk}': m for m in planificador.medios_de(pieza)}
    orden = [t for t in str(form['orden_medios'].value() or '').split(',') if t in actuales] if form.is_bound else []
    if not form.is_bound or not orden:
        orden = list(actuales)
    return [SimpleNamespace(token=t, url=actuales[t].imagen.url,
                            alt=(form.data.get(f'alt_{t}') if form.is_bound else None) or actuales[t].texto_alternativo)
            for t in orden]


def _musica_actual(pieza):
    """La música que el reel ya tiene (nombre y cuándo se declararon los derechos), o None."""
    if pieza is None or pieza.tipo != 'reel' or not pieza.musica:
        return None
    guion = pieza.guion if isinstance(pieza.guion, dict) else {}
    derechos = guion.get('derechos') or {}
    return SimpleNamespace(nombre=guion.get('musica_nombre') or 'sin nombre', fecha=str(derechos.get('fecha') or ''))


def _estado_video_json(request):
    """Estado del armado del reel en JSON, solo de una pieza que el usuario ve (si no, igual que inexistente)."""
    pieza = planificador.buscar(request.user, request.GET.get('estado_video'))
    if pieza is None or pieza.tipo != 'reel':
        return JsonResponse({'error': True, 'message': planificador.NO_ENCONTRADA}, status=404)
    estado, _color, nombre, frase = _estado_video(planificador.trabajo_de(pieza), pieza)
    return JsonResponse({'error': False, 'estado': estado, 'nombre': nombre, 'frase': frase})


def _estado_clips_json(request):
    """Si la pieza tiene un clip generándose, en JSON; solo de una pieza que el usuario ve. No llama a MiniMax."""
    pieza = planificador.buscar(request.user, request.GET.get('estado_clips'))
    if pieza is None or pieza.tipo != 'reel':
        return JsonResponse({'error': True, 'message': planificador.NO_ENCONTRADA}, status=404)
    return JsonResponse({'error': False, 'estado': 'generando' if reel_clip.generando(pieza) else 'terminado'})


def _valor_fecha(form):
    valor = form['programada_para'].value()
    if isinstance(valor, datetime):
        return valor.strftime(planificador.FORMATO_FECHA)
    return valor or ''


def contexto(request, fuente, ahora, form=None, pieza_form=None):
    """Todo lo que pinta la pantalla. `fuente` entrega las piezas (`FuenteReal`)."""
    hoy = ahora.date()
    pestana = _pestana(request)
    vista = 'semana' if request.GET.get('vista') == 'semana' else 'mes'
    seleccion_texto = request.GET.get('pieza') or (str(pieza_form.pk) if pieza_form is not None else '')
    if vista == 'mes':
        primero = _mes_pedido(request.GET.get('mes'), hoy)
        ultimo = (primero.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        inicio = primero - timedelta(days=primero.weekday())
        dias = [inicio + timedelta(days=i) for i in range(((ultimo - inicio).days // 7 + 1) * 7)]
        clave, valor = 'mes', f'{primero:%Y-%m}'
        anterior, siguiente = f'{(primero - timedelta(days=1)):%Y-%m}', f'{(ultimo + timedelta(days=1)):%Y-%m}'
        titulo_rango = f'{MESES[primero.month - 1].capitalize()} de {primero.year}'
        mes = primero.month
    else:
        lunes = _semana_pedida(request.GET.get('semana'), hoy)
        dias = [lunes + timedelta(days=i) for i in range(7)]
        clave, valor = 'semana', f'{lunes:%Y-%m-%d}'
        anterior, siguiente = f'{lunes - timedelta(days=7):%Y-%m-%d}', f'{lunes + timedelta(days=7):%Y-%m-%d}'
        titulo_rango = f'Semana del {dias[0].day} de {MESES[dias[0].month - 1]} al {dias[-1].day} de {MESES[dias[-1].month - 1]}'
        mes = None
    seleccionada = fuente.pieza(seleccion_texto) if seleccion_texto else None
    seleccion = seleccionada.pk if seleccionada is not None else None
    vista_completa = fuente.vista_completa
    yo = getattr(request.user, 'id', None)
    piezas_rango = []
    filtros_cal = _filtros_calendario(request)
    qs_filtros_cal = urlencode({c: v for c, v in filtros_cal.items() if v and c != 'estado'})
    if pestana == 'plan':
        piezas_rango = [presentar(p, ahora, seleccion, vista_completa, yo) for p in
                        fuente.rango(datetime.combine(dias[0], time.min), datetime.combine(dias[-1] + timedelta(days=1), time.min),
                                     filtros_cal)]
    filtros = _filtros(request)
    panel = None
    if seleccionada is not None:
        panel = _con_revision(presentar(seleccionada, ahora, seleccion, vista_completa, yo), seleccionada, ahora)
        panel = _con_reel(_con_comentarios(panel, fuente, vista_completa), seleccionada, ahora, request.user)
        con_respuestas_historia([panel])
    editar = request.GET.get('editar')
    if form is None and editar and seleccionada is None:
        objetivo = fuente.pieza(editar)
        if objetivo is not None:
            seleccionada, panel = objetivo, _con_revision(presentar(objetivo, ahora, objetivo.pk, vista_completa, yo), objetivo, ahora)
            panel = _con_reel(panel, objetivo, ahora, request.user)
    if form is None and panel is not None and editar == str(panel.id) and panel.puede_editar:
        form = planificador.PiezaForm(initial=planificador.datos_iniciales(seleccionada), usuario=request.user, ahora=ahora)
        pieza_form = seleccionada
    if form is None and request.GET.get('nueva'):
        inicial = (ahora + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
        from .models import PublicacionProgramada
        tipo = request.GET.get('tipo')
        tipo = tipo if tipo in dict(PublicacionProgramada.TIPO_CHOICES) else 'publicacion'
        form = planificador.PiezaForm(initial={'programada_para': inicial, 'tipo': tipo}, usuario=request.user, ahora=ahora)
    cuentas = fuente.cuentas(pieza_form)
    piezas, paginacion = [], None
    conteo = fuente.conteo(filtros, ahora) if pestana == 'tablero' else {}
    if pestana == 'tablero':
        if not filtros['estado']:
            filtros['estado'] = _pestana_inicial(conteo)
        piezas, paginacion = _lista(request, fuente, filtros, conteo.get(filtros['estado'], 0), ahora, vista_completa, yo)
    qs_tablero = _qs_tablero(filtros, paginacion.pagina if paginacion else 1)
    qs_nav = urlencode({'vista': vista, clave: valor}) + (f'&{qs_filtros_cal}' if qs_filtros_cal else '')
    qs_aqui = qs_tablero if pestana == 'tablero' else f'{qs_nav}&pestana=plan'
    if pestana == 'tablero':
        url = f'{URL}?{qs_tablero}' + (f'&pieza={panel.id}' if panel is not None and request.GET.get('pieza') else '')
    else:
        url = URL
    if pestana == 'tablero' and not request.GET.get('pieza'):
        panel = None
    sin_estado = {**filtros, 'estado': ''}
    ia_disponible = form is not None and crear_con_ia.disponible(request.user)
    return {
        'titulo': TITULO, 'ruta': URL, 'url': url, 'pestana': pestana, 'vista': vista,
        'qs_tablero': qs_tablero, 'qs_aqui': qs_aqui, 'qs_nav': qs_nav,
        'qs_anterior': urlencode({'pestana': 'plan', 'vista': vista, clave: anterior}) + (f'&{qs_filtros_cal}' if qs_filtros_cal else ''),
        'qs_siguiente': urlencode({'pestana': 'plan', 'vista': vista, clave: siguiente}) + (f'&{qs_filtros_cal}' if qs_filtros_cal else ''),
        'filtros_cal': filtros_cal, 'qs_filtros_cal': qs_filtros_cal, 'hay_filtros_cal': bool(qs_filtros_cal),
        'qs_cal_sin_filtros': urlencode({'pestana': 'plan', 'vista': vista, clave: valor}),
        'ver_calendario': VER_CALENDARIO, 'clave_rango': clave, 'valor_rango': valor,
        'titulo_rango': titulo_rango, 'dias_semana': ('Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'),
        'semanas': [[_dia(d, piezas_rango, hoy, mes) for d in dias[i:i + 7]] for i in range(0, len(dias), 7)]
        if pestana == 'plan' else [],
        'piezas_rango': piezas_rango, 'hay_en_rango': bool(piezas_rango),
        'piezas': piezas, 'paginacion': paginacion, 'hay_piezas': any(conteo.values()),
        'filtros': filtros, 'hay_filtros': any(sin_estado.values()), 'hay_filtros_lista': any(sin_estado.values()),
        'qs_sin_filtros': _qs_tablero({'estado': filtros['estado'], 'red': '', 'tipo': '', 'q': ''}),
        'seleccionada': panel, 'form': form, 'pieza_form': pieza_form,
        'opciones_cuentas': _opciones_cuentas(form, cuentas) if form is not None else [],
        'valor_fecha': _valor_fecha(form) if form is not None else '',
        'extensiones': ','.join(f'.{e}' for e in planificador.extensiones_imagen()),
        'extensiones_carrusel': ','.join(f'.{e}' for e in planificador.extensiones_carrusel()),
        'medios_form': _medios_form(form, pieza_form) if form is not None else [],
        'texto_redes_carrusel': planificador.TEXTO_REDES_CARRUSEL,
        'carrusel_maximo': planificador.CARRUSEL_MAXIMO,
        'reel_maximo': planificador.REEL_MAXIMO, 'texto_derechos': planificador.TEXTO_DERECHOS,
        'extensiones_musica': ','.join(f'.{e}' for e in planificador.EXTENSIONES_MUSICA),
        'musica_actual': _musica_actual(pieza_form) if form is not None else None,
        'ia_posible': getattr(fuente, 'vista_completa', None) is None or bool(fuente.vista_completa),
        'ia_disponible': ia_disponible,
        'ia_foco': bool(request.GET.get('ia')),
        'ia_aviso_imagen': crear_con_ia.aviso_imagen(request.user) if ia_disponible else '',
        'ia_texto_pasara': crear_con_ia.TEXTO_PASARA_IMAGEN,
        'imagen_ia': _imagen_ia_vigente(request) if form is not None else '',
        'pestanas_tablero': [SimpleNamespace(clave=c, nombre=n, icono=i, total=conteo.get(c, 0),
                                             activa=filtros['estado'] == c, qs=_qs_tablero(filtros, estado=c),
                                             color=COLOR_ESTADO[c])
                             for c, n, i in PESTANAS_TABLERO
                             if c not in OPCIONALES or conteo.get(c) or filtros['estado'] == c],
        'vacio_pestana': VACIO_PESTANA.get(filtros['estado'], ''),
        'vistas': [SimpleNamespace(clave=c, nombre=n, icono=i, qs=qs_tablero if c == 'tablero' else f'{qs_nav}&pestana=plan')
                   for c, n, i in VISTAS],
        'redes_filtro': REDES_FILTRO,
        'tipos_filtro': TIPOS_FILTRO,
        'hay_cuentas': bool(cuentas), 'tolerancia': planificador.texto_tolerancia('publicacion'),
        'hora_sugerida': _hora_sugerida(ahora),
        'hora_minima': (ahora + timedelta(minutes=2)).strftime(planificador.FORMATO_FECHA),
    }


def _render(request, fuente, ahora, form=None, pieza_form=None, estado=200):
    data = contexto(request, fuente, ahora, form, pieza_form)
    addData(request, data)
    return render(request, PLANTILLA, data, status=estado)


def _volver(request, pk=None, abrir=False, destino=None):
    """De vuelta a donde estaba: el tablero con sus filtros (y el detalle si estaba abierto) o el calendario. Con
    `abrir` (al guardar desde el tablero), a Para revisar con el detalle de la pieza abierto, listo para aprobarla."""
    pedida = request.POST.get('pestana') or request.GET.get('pestana')
    if pedida and _pestana(request, pedida) == 'tablero':
        filtros = _filtros(request, pedida)
        if abrir and pk:
            filtros = {**filtros, 'estado': 'revisar'}
        if destino:
            filtros = {**filtros, 'estado': destino}
        consulta = _qs_tablero(filtros, 1 if abrir or destino else _pagina(request))
        if pk and (abrir or request.GET.get('pieza')):
            consulta += f'&{urlencode({"pieza": pk})}'
        return HttpResponseRedirect(f'{URL}?{consulta}')
    consulta = {}
    if pedida == 'plan':
        consulta['pestana'] = pedida
        from urllib.parse import parse_qsl
        for clave, valor in parse_qsl(request.POST.get('volver') or ''):
            if clave in CLAVES_VOLVER_PLAN and valor:
                consulta[clave] = valor[:100]
    if pk:
        consulta['pieza'] = pk
    return HttpResponseRedirect(f'{URL}?{urlencode(consulta)}' if consulta else URL)


def _prohibido(mensaje):
    """Falta de permiso sobre una pieza que el usuario sí ve: 403 con JSON, como el resto de las pantallas."""
    return JsonResponse({'error': True, 'message': mensaje}, status=403)


def _proponer_con_ia(request):
    from crm.equipos_marca_motor import ErrorMotor
    try:
        propuesta = crear_con_ia.proponer(request.user, crear_con_ia.historial_limpio(request.POST.get('historial')),
                                          request.POST.get('mensaje'), request.POST.get('texto_actual') or '')
    except crear_con_ia.ErrorIA as ex:
        return JsonResponse({'error': True, 'message': str(ex)})
    except ErrorMotor as ex:
        return JsonResponse({'error': True, 'message': str(ex)})
    log('Pidió una propuesta de contenido a la IA en el planificador', request, 'change', obj=request.user.pk)
    return JsonResponse({'error': False, **propuesta})


def _imagen_ia_vigente(request):
    """El token de la imagen con IA que venía en un POST que no se guardó, si sigue vigente para este usuario."""
    token = request.POST.get('imagen_ia') if request.method == 'POST' else ''
    return token if token and crear_con_ia.imagen_pendiente(request.user, token) is not None else ''


def _imagen_ia(request):
    """La imagen generada con IA que espera para este usuario; 404 si es de otro, vencida o inexistente."""
    jpeg = crear_con_ia.imagen_pendiente(request.user, request.GET.get('ia_imagen'))
    if jpeg is None:
        return JsonResponse({'error': True, 'message': crear_con_ia.TEXTO_IMAGEN_VENCIDA}, status=404)
    respuesta = HttpResponse(jpeg, content_type='image/jpeg')
    respuesta['Cache-Control'] = 'private, no-store'
    respuesta['X-Content-Type-Options'] = 'nosniff'
    return respuesta


def _generar_imagen_con_ia(request):
    from crm.equipos_marca_motor import ErrorMotor
    pieza = planificador.buscar(request.user, request.POST.get('pieza')) if request.POST.get('pieza') else None
    try:
        resultado = crear_con_ia.generar_imagen(
            request.user, crear_con_ia.historial_limpio(request.POST.get('historial')), request.POST.get('mensaje'),
            request.POST.get('texto_actual') or '', request.POST.get('tipo') or 'publicacion',
            request.POST.get('modo') or '', pieza)
    except crear_con_ia.ErrorIA as ex:
        return JsonResponse({'error': True, 'message': str(ex)})
    except ErrorMotor as ex:
        return JsonResponse({'error': True, 'message': str(ex)})
    log('Generó una imagen con IA en el planificador', request, 'change', obj=request.user.pk)
    resultado['imagen']['url'] = f'{URL}?{urlencode({"ia_imagen": resultado["imagen"]["token"]})}'
    return JsonResponse({'error': False, **resultado})


def _accion_clip(request, accion, pk):
    try:
        if accion == 'clip_pedir':
            mensaje = reel_clip.pedir(request.user, pk, request.POST.get('escena'), request.POST.get('descripcion'))
        else:
            mensaje = reel_clip.quitar(request.user, pk, request.POST.get('clip'))
    except SinPermiso as ex:
        return _prohibido(str(ex))
    except CambioNoPermitido as ex:
        messages.error(request, str(ex))
        if str(ex) == planificador.NO_ENCONTRADA:
            return HttpResponseRedirect(URL)
        return _volver(request, pk)
    log(f'{"Pidió un clip de video con IA para" if accion == "clip_pedir" else "Quitó un clip de video de"} la pieza '
        f'{pk} del planificador', request, 'change', obj=pk)
    messages.success(request, mensaje)
    return _volver(request, pk)


def _post(request):
    accion = request.POST.get('action')
    if accion == 'ia_proponer':
        return _proponer_con_ia(request)
    if accion == 'ia_imagen':
        return _generar_imagen_con_ia(request)
    pk = (request.POST.get('pieza') or '').strip()
    ahora = timezone.now()
    if accion == 'guardar':
        pieza = None
        if pk:
            pieza = planificador.buscar(request.user, pk)
            if pieza is None:
                messages.error(request, planificador.NO_ENCONTRADA)
                return HttpResponseRedirect(URL)
            try:
                planificador.exigir_tocar(request.user, pieza)
            except SinPermiso as ex:
                return _prohibido(str(ex))
        datos, archivos = request.POST, request.FILES
        token = request.POST.get('imagen_ia')
        jpeg = crear_con_ia.imagen_pendiente(request.user, token) if token else None
        if jpeg is not None:
            datos, archivos = crear_con_ia.con_imagen(datos, archivos, jpeg, pieza)
        form = planificador.PiezaForm(datos, archivos, usuario=request.user, pieza=pieza, ahora=ahora)
        valido = form.is_valid()
        if token and jpeg is None:
            form.add_error(None, crear_con_ia.TEXTO_IMAGEN_VENCIDA)
            valido = False
        if not valido:
            return _render(request, FuenteReal(request.user), ahora, form=form, pieza_form=pieza)
        try:
            guardada = planificador.guardar(form, request.user, pieza,
                                            con_ia=jpeg is not None or request.POST.get('texto_ia') == '1')
        except SinPermiso as ex:
            return _prohibido(str(ex))
        except CambioNoPermitido as ex:
            messages.error(request, str(ex))
            return _volver(request, pk)
        if jpeg is not None:
            crear_con_ia.olvidar_imagen(request.user)
        log(f'{"Editó" if pieza else "Creó"} la pieza "{guardada.titulo}" del planificador', request,
            'change' if pieza else 'add', obj=guardada.pk)
        if request.POST.get('aprobar') == '1':
            try:
                mensaje = planificador.aprobar(request.user, guardada.pk, ahora=ahora)
            except (SinPermiso, CambioNoPermitido) as ex:
                messages.error(request, f'Se guardó como borrador, pero no se pudo aprobar: {ex}')
                return _volver(request, guardada.pk, abrir=True)
            log(f'Aprobó la pieza {guardada.pk} del planificador al guardarla', request, 'change', obj=guardada.pk)
            messages.success(request, mensaje.replace('Pieza aprobada', 'Pieza guardada y aprobada'))
            return _volver(request, None, destino='programada')
        messages.success(request, 'Pieza guardada como borrador: apruébala para que salga a su hora.')
        return _volver(request, guardada.pk, abrir=True)
    if accion in ('clip_pedir', 'clip_quitar'):
        return _accion_clip(request, accion, pk)
    if accion == 'cambiar_hora':
        try:
            mensaje = planificador.cambiar_hora(request.user, pk, request.POST.get('programada_para'),
                                                y_aprobar=request.POST.get('aprobar') == '1',
                                                ya=request.POST.get('ya') == '1')
        except SinPermiso as ex:
            return _prohibido(str(ex))
        except CambioNoPermitido as ex:
            messages.error(request, str(ex))
            return HttpResponseRedirect(URL) if str(ex) == planificador.NO_ENCONTRADA else _volver(request, pk)
        log(f'Cambió la hora de la pieza {pk} del planificador', request, 'change', obj=pk)
        if request.POST.get('ya') == '1':
            from django.db import transaction
            from .planificador_publicar import lanzar_publicacion
            transaction.on_commit(lanzar_publicacion)
        messages.success(request, mensaje)
        aprobada = '1' in (request.POST.get('aprobar'), request.POST.get('ya'))
        return _volver(request, None if aprobada else pk, abrir=not aprobada, destino='programada' if aprobada else None)
    if accion == 'comprobar_permisos':
        try:
            resultado = planificador.comprobar_permisos(request.user, pk)
        except (SinPermiso, CambioNoPermitido) as ex:
            return JsonResponse({'error': True, 'message': str(ex)})
        return JsonResponse({'error': False, **resultado})
    if accion not in ACCIONES:
        messages.error(request, 'Acción no válida.')
        return HttpResponseRedirect(URL)
    funcion, verbo = ACCIONES[accion]
    try:
        mensaje = funcion(request.user, pk)
    except SinPermiso as ex:
        return _prohibido(str(ex))
    except CambioNoPermitido as ex:
        messages.error(request, str(ex))
        if str(ex) == planificador.NO_ENCONTRADA:
            return HttpResponseRedirect(URL)
        return _volver(request, pk)
    log(f'{verbo} la pieza {pk} del planificador', request, 'del' if accion == 'descartar' else 'change', obj=pk)
    messages.success(request, mensaje)
    return _volver(request, None if accion == 'descartar' else pk)


@con_idioma
@login_required
@secure_module
def planificadorView(request):
    if request.method == 'POST':
        return _post(request)
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])
    if request.GET.get('estado_video'):
        return _estado_video_json(request)
    if request.GET.get('estado_clips'):
        return _estado_clips_json(request)
    if request.GET.get('ia_imagen'):
        return _imagen_ia(request)
    return _render(request, FuenteReal(request.user), timezone.now())
