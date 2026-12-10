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
del reel en la cola), y por cada red que falló reintentar_red, editar_red y descartar_red; todos con CSRF y de vuelta
con un mensaje. GET `estado_video=<id>` devuelve en JSON el estado del
armado del reel (la pantalla lo consulta mientras está en cola). POST `clip_pedir` (escena y descripción, tras "esto es
lo que pasará") y `clip_quitar` manejan la escena en video con IA (`whatsapp/reel_clip.py`); GET `estado_clips=<id>` dice
en JSON si un clip se sigue generando (solo lee la pieza: MiniMax lo consulta el cron). GET `tiktok_creador=<cuenta>`
devuelve en JSON el `creator_info` de una cuenta de TikTok del usuario (quién publica, privacidad e interacciones).
POST `ia_proponer` e `ia_imagen` (JSON) proponen texto
o generan una imagen con IA (`whatsapp/crear_con_ia.py`); GET `ia_imagen=<token>` devuelve esa imagen, solo a quien la
generó, hasta que se guarda con el borrador (`imagen_ia` en el POST de guardar) o vence. Permiso: `secure_module` por prefijo (quien tiene `/publicaciones/` abre esta ruta). Reglas
y alcance en `whatsapp/planificador.py`: una pieza ajena responde igual que una inexistente. Ver
.ai/docs/planificador_contenido.md.
"""
import json
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from urllib.parse import quote, urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, prefetch_related_objects
from django.http import HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.utils import timezone

from core.funciones import addData, log, secure_module
from crm.ia_disponible import es_admin as es_administrador_ia
from crm.ia_disponible import mensaje as mensaje_ia
from seguridad.etapas import URL_CONECTAR_REDES
from seguridad.idioma import con_idioma

from . import arte_compositor, bandeja, crear_con_ia, planificador, reel_clip, semaforo_publicaciones
from .planificador import ICONO_RED, NOMBRE_RED, PROVEEDOR_RED, CambioNoPermitido, SinPermiso, nombre_cuenta
from . import calendario_semana

URL = '/publicaciones/planificador/'
TITULO = 'Planificador de contenido'
PLANTILLA = 'whatsapp/planificador/planificador.html'
VISTAS = (('tablero', 'Lista', 'fa fa-list'), ('plan', 'Calendario', 'fa fa-calendar-days'))
PESTANAS_ANTES = {'piezas': '', 'aprobacion': 'borrador', 'publicadas': 'publicada'}
PARAMETROS_CALENDARIO = ('pieza', 'editar', 'nueva', 'vista', 'mes', 'semana')
PESTANAS_TABLERO = (('arreglar', 'Necesitan arreglo', 'fa fa-triangle-exclamation'),
                    ('revisar', 'Para revisar', 'fa fa-list-check'),
                    ('programada', 'Programadas', 'fa fa-calendar-check'),
                    ('publicando', 'Publicándose', 'fa fa-paper-plane'),
                    ('publicada', 'Publicadas', 'fa fa-circle-check'))
ESTADO_ANTES = {'borrador': 'revisar', 'error': 'arreglar'}
GRUPOS_AGENDA = (('arreglar', 'Atrasadas y con error', True), ('hoy', 'Hoy', False), ('manana', 'Mañana', False),
                 ('semana', 'Esta semana', False), ('despues', 'Más adelante', False), ('publicadas', 'Publicadas', True))
DIAS_PUBLICADAS = 7
TODAS_LAS_CUENTAS = 'todas'
TEXTO_VIDEO_REEL = ('El reel se arma con las imágenes y los textos por escena de abajo. Cuando lo guardes, en su detalle '
                    'podrás convertir hasta 2 escenas en video con IA; cada clip cuenta para el tope de IA del mes.')
TEXTO_VIDEO_PENDIENTE = ('Todavía no se puede publicar un video como publicación o historia desde el planificador: '
                         'elige Reel.')
TEXTO_VIDEO_CARRUSEL = 'Un carrusel solo lleva imágenes.'
PASOS_FORM = ((1, 'Qué'), (2, 'Dónde'), (3, 'Contenido'), (4, 'Cuándo'))
ENLACES_MARCA = (('/crm/perfil_empresa/', 'Editar mi marca', 'fa fa-store'),
                 ('/crm/mi-equipo-de-marca/', 'Voz de la marca', 'fa fa-comment-dots'))
IDEAS_DE_EJEMPLO = ('Promo 2×1 este fin de semana', 'Feliz Navidad a nuestros clientes', 'Presentamos un producto nuevo',
                    'Buscamos personal', 'Taller gratuito el sábado')
TIPOS_TARJETA = (('publicacion', 'Publicación', 'fa fa-image', 'Imagen y texto en el muro.', '4:5 · 1 imagen'),
                 ('carrusel', 'Carrusel', 'fa fa-clone', 'De 2 a 10 imágenes con un solo texto.', '4:5 · 2 a 10 imágenes'),
                 ('historia', 'Historia', 'fa fa-mobile-screen', 'Vertical, dura 24 horas. El texto va dentro de la imagen.',
                  '9:16 · 24 h'),
                 ('reel', 'Reel', 'fa fa-film', 'Video vertical armado con tus fotos y tus textos.', '9:16 · 24 s'),
                 ('video', 'Video', 'fa fa-video', 'Sube tu propio video: TikTok, LinkedIn y YouTube.', 'MP4, MOV o WebM'))
TEXTO_SUBIR_VIDEO = 'Para subir tu propio video, elige «Video» en el paso 1. El reel se arma con tus imágenes y textos.'
TEXTO_VIDEO_PROPIO = 'Con «Video» subes tu propio video abajo; la IA te ayuda con el texto.'
TEXTO_TIKTOK_SIN_ID = ('Salió en TikTok. Si es privado o TikTok todavía lo revisa, no hay enlace público: míralo en tu '
                       'perfil de TikTok.')
NO_ENCONTRADA_TIKTOK = 'No encontramos esa cuenta de TikTok.'
TEXTO_TIPOS_RED = ('Qué acepta cada red: Instagram y Facebook, publicación, carrusel, historia y reel; TikTok, video, una '
                   'foto o un carrusel de fotos (nunca historia ni reel armado); LinkedIn, publicación y video MP4; '
                   'YouTube, solo video.')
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
              'carrusel': 'fa fa-clone', 'video': 'fa fa-video'}
TIPOS_FILTRO = (('publicacion', 'Publicación'), ('historia', 'Historia'), ('carrusel', 'Carrusel'), ('reel', 'Reel'),
                ('video', 'Video'))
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
        if filtros.get('cuenta') and filtros['cuenta'] != TODAS_LAS_CUENTAS:
            consulta = consulta.filter(destinos__status=True, destinos__sesion_id=int(filtros['cuenta']))
        return consulta

    def columna(self, clave, filtros, ahora, desde=0, cuantas=LIMITE_PAGINA):
        orden = ('programada_para', 'id') if clave in ASCENDENTES else ('-programada_para', '-id')
        consulta = self.filtrada(filtros).filter(condicion_pestana(clave, ahora))
        return planificador.con_medios(list(planificador.con_destinos(consulta).order_by(*orden)[desde:desde + cuantas]))

    def conteo(self, filtros, ahora):
        """Una consulta: el total de cada estado (las píldoras) y de cada grupo de la agenda sin filtro de estado."""
        conteo = self.filtrada(filtros).order_by().aggregate(**{
            clave: Count('id', filter=condicion_pestana(clave, ahora), distinct=True) for clave, _, _ in PESTANAS_TABLERO},
            **{f'g_{clave}': Count('id', filter=condicion_grupo(clave, ahora), distinct=True) for clave, _, _ in GRUPOS_AGENDA})
        conteo['todas'] = sum(conteo[f'g_{clave}'] for clave, _, _ in GRUPOS_AGENDA)
        return conteo

    def grupos(self, filtros, ahora):
        """Total de cada grupo de la agenda con el filtro de estado (una consulta)."""
        estado = condicion_pestana(filtros['estado'], ahora)
        return self.filtrada(filtros).order_by().aggregate(**{
            clave: Count('id', filter=condicion_grupo(clave, ahora, todas=False) & estado, distinct=True)
            for clave, _, _ in GRUPOS_AGENDA})

    def grupo(self, clave, filtros, ahora, desde, hasta, descendente):
        consulta = self.filtrada(filtros).filter(condicion_grupo(clave, ahora, todas=not filtros['estado']))
        if filtros['estado']:
            consulta = consulta.filter(condicion_pestana(filtros['estado'], ahora))
        orden = ('-programada_para', '-id') if descendente else ('programada_para', 'id')
        return planificador.con_medios(list(planificador.con_destinos(consulta).order_by(*orden)[desde:hasta]))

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


def limites_agenda(ahora):
    """Inicio de mañana, de pasado mañana y del séptimo día: Hoy, Mañana, Esta semana (los 5 días siguientes) y Más
    adelante."""
    hoy = datetime.combine(ahora.date(), time.min)
    return hoy + timedelta(days=1), hoy + timedelta(days=2), hoy + timedelta(days=7)


def condicion_grupo(clave, ahora, todas=True):
    """Qué piezas van en cada grupo de la agenda. Atrasadas y con error es Necesitan arreglo; las que esperan su hora
    (borradores con la hora por delante, programadas y publicándose) van por el día de su hora, y lo de antes de hoy
    que sigue esperando va en Hoy; en Todas, Publicadas son las de los últimos `DIAS_PUBLICADAS` días."""
    if clave == 'arreglar':
        return condicion_pestana('arreglar', ahora)
    if clave == 'publicadas':
        if todas:
            return Q(estado='publicada', programada_para__gte=ahora - timedelta(days=DIAS_PUBLICADAS))
        return Q(estado='publicada')
    manana, pasado, semana = limites_agenda(ahora)
    espera = Q(estado__in=('programada', 'publicando')) | Q(estado='borrador', programada_para__gt=ahora)
    rangos = {'hoy': Q(programada_para__lt=manana), 'manana': Q(programada_para__gte=manana, programada_para__lt=pasado),
              'semana': Q(programada_para__gte=pasado, programada_para__lt=semana), 'despues': Q(programada_para__gte=semana)}
    return espera & rangos[clave]


def grupo_de(pieza, ahora):
    """El grupo de la agenda de una pieza (la misma regla de `condicion_grupo`, en Python)."""
    if pieza.estado == 'error' or (pieza.estado == 'borrador' and pieza.programada_para <= ahora):
        return 'arreglar'
    if pieza.estado == 'publicada':
        return 'publicadas'
    manana, pasado, semana = limites_agenda(ahora)
    momento = pieza.programada_para
    if momento < manana:
        return 'hoy'
    if momento < pasado:
        return 'manana'
    return 'semana' if momento < semana else 'despues'


def detalle_grupo(clave, ahora, todas):
    hoy = ahora.date()
    if clave == 'arreglar':
        return 'No salen solas hasta que las corrijas.'
    if clave == 'hoy':
        return fecha_larga(hoy)
    if clave == 'manana':
        return fecha_larga(hoy + timedelta(days=1))
    if clave == 'semana':
        return f'{fecha_larga(hoy + timedelta(days=2))} al {fecha_larga(hoy + timedelta(days=6))}'
    if clave == 'despues':
        return f'desde el {fecha_larga(hoy + timedelta(days=7))}'
    return f'Últimos {DIAS_PUBLICADAS} días' if todas else ''


def dia_fila(momento, ahora):
    """El día de la fila de la agenda: Hoy, Mañana, Ayer o «Sáb 5»."""
    diferencia = (momento.date() - ahora.date()).days
    nombres = {0: 'Hoy', 1: 'Mañana', -1: 'Ayer'}
    return nombres.get(diferencia) or f'{DIAS[momento.weekday()][:3].capitalize()} {momento.day}'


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
    fallo = destino.estado in ('error', 'revisar')
    return SimpleNamespace(
        id=destino.pk, error_codigo=destino.error_codigo, fallo=fallo, ultimo_intento=destino.ultimo_intento,
        fallo_en=(destino.fecha_modificacion or destino.ultimo_intento) if fallo else None,
        intentos_texto=f'{max(destino.intentos, 1)} de {destino.max_intentos}' if fallo else '',
        red=destino.red, sesion_id=destino.sesion_id, cuenta=nombre_cuenta(destino.sesion), icono=ICONO_RED.get(destino.red, 'fa fa-share-nodes'),
        color=_azul(semaforo_publicaciones.color_destino(destino, pieza.estado), destino.estado == 'pendiente'),
        estado_nombre=semaforo_publicaciones.nombre_destino(destino, pieza.estado), estado=destino.estado,
        id_externo=destino.id_externo, enlace=_enlace_seguro(destino.enlace_publicado) if _salio(destino, pieza) else '',
        comentarios='', comentarios_texto='Comentarios', red_nombre=NOMBRE_RED.get(destino.red, destino.red),
        enlace_texto=f'Ver en {NOMBRE_RED.get(destino.red, destino.red)}', publicada_en=destino.publicada_en,
        salio=_salio(destino, pieza), motivo=MOTIVO_CORTO.get(destino.error_codigo, 'Con error') if destino.estado in ('error', 'revisar') else '',
        detalle=destino.error_detalle if destino.estado in ('error', 'revisar') or destino.error_codigo else (
            TEXTO_TIKTOK_SIN_ID if destino.red in planificador.REDES_VIDEO and _salio(destino, pieza)
            and not destino.id_externo else ''),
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


def _linea_estado(pieza, presentados, vencida, saliendo):
    """El chip de estado de la tarjeta: (clave de color, texto). Con error dice en qué redes salió y en cuáles falló."""
    parcial = _resumen_redes(pieza, presentados)
    if pieza.estado == 'publicada' and parcial:
        return 'publicada', parcial
    if pieza.estado == 'publicada':
        if presentados and all(d.estado == 'enviada' for d in presentados):
            return 'publicada', 'Enviado a TikTok como borrador'
        if any(d.estado == 'enviada' for d in presentados):
            return 'publicada', 'Publicada · TikTok: borrador en la app'
        return 'publicada', 'Publicada'
    if pieza.estado == 'publicando' and parcial:
        return ('error' if any(d.estado in ('error', 'revisar') for d in presentados) else 'publicando'), parcial
    if pieza.estado == 'publicando' or saliendo:
        return 'publicando', 'Publicando…'
    if pieza.estado == 'programada':
        return 'programada', 'Programada'
    if pieza.estado == 'error':
        return 'error', parcial or 'Con error'
    if vencida:
        return 'error', 'Necesita arreglo'
    return 'borrador', 'Para revisar'


def _salio_en(pieza, destinos, ahora):
    """Cuándo salió de verdad una publicada (la última red), con el día, la hora y cuánto hace; None si no salió."""
    if pieza.estado != 'publicada':
        return None
    momentos = [d.publicada_en for d in destinos if d.estado in ('publicada', 'enviada') and d.publicada_en]
    momento = max(momentos) if momentos else pieza.programada_para
    return SimpleNamespace(dia=fecha_corta(momento), hora=f'{momento:%H:%M}', relativo=cuando_relativo(momento, ahora),
                           momento=momento)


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
    fallidos = planificador.fallidos(pieza, destinos)
    for destino, presentado in zip(destinos, presentados):
        if destino in fallidos:
            _con_acciones_red(presentado, destino, pieza, destinos,
                              vista_completa is None or destino.sesion_id in vista_completa, ahora)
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
        fallidos=[d for d in presentados if getattr(d, 'acciones', False)],
        parcial=_resumen_redes(pieza, presentados),
        hay_permiso=any(d.estado == 'error' and d.error_codigo == 'permiso' for d in destinos),
        en_curso=en_curso, solo_hora=False,
        saliendo=pieza.estado in ('programada', 'publicando') and momento <= ahora,
        salio_en=_salio_en(pieza, destinos, ahora),
        linea_estado=_linea_estado(pieza, presentados, pieza.estado == 'error' or (pieza.estado == 'borrador' and momento <= ahora),
                                   pieza.estado in ('programada', 'publicando') and momento <= ahora),
        respuestas=0, url_respuestas='',
        comentarios=[],
        redes=sorted({d.red for d in destinos}), activa=pieza.pk == seleccion, intentos=_intentos(destinos),
        puede_aprobar=aprueba, editable=editable, puede_editar=editable and toca, puede_descartar=editable and toca,
        puede_detener=aprueba and planificador.detenible(pieza, destinos), hay_revisar=any(d.estado == 'revisar' for d in destinos),
        reintentable=pieza.estado == 'error' and ahora <= planificador.vence_en(pieza),
        aprobada_por=_persona(pieza.aprobada_por) if pieza.aprobada_por_id else '', historial=creada,
        revision=[], bloqueada=False, faltan=[], que_pasara=[], reel=None,
        video=pieza.video_subido.url if pieza.tipo == 'video' and pieza.video_subido else '',
        tiktok=_tiktok_presentado(pieza, destinos),
        no_publicados=[SimpleNamespace(red=NOMBRE_RED.get(n.get('red'), n.get('red')), cuenta=n.get('cuenta', ''),
                                       persona=n.get('persona', ''), fecha=n.get('fecha', ''))
                       for n in planificador.no_publicados(pieza)],
        textos_red=[SimpleNamespace(red=NOMBRE_RED.get(r, r), texto=t) for r, t in sorted(
            ((pieza.opciones_red or {}).get(planificador.CLAVE_TEXTO_RED) or {}).items())
            if isinstance(pieza.opciones_red, dict)] + [
            SimpleNamespace(red=f'{NOMBRE_RED.get(d.red, d.red)} ({nombre_cuenta(d.sesion)})', texto=texto)
            for d in destinos if (texto := planificador._por_destino(pieza, planificador.CLAVE_TEXTO_DESTINO).get(str(d.pk)))])


AYUDA_IMAGEN_RED = {
    ('instagram', 'publicacion'): 'Instagram acepta de 4:5 a 1.91:1. JPG, PNG o WebP de hasta 20 MB.',
    ('instagram', 'historia'): 'Vertical 9:16 (1080 × 1920) para que no la recorte. JPG, PNG o WebP de hasta 20 MB.',
    ('facebook', 'historia'): 'Vertical 9:16 (1080 × 1920) para que no la recorte. JPG, PNG o WebP de hasta 20 MB.',
}
AYUDA_IMAGEN = 'JPG, PNG o WebP de hasta 20 MB.'


def _con_acciones_red(presentado, destino, pieza, destinos, aprueba, ahora):
    """Lo que la fila y el detalle muestran de un destino que falló: a quién le toca y qué hacer (en un fallo de
    permiso, con la traducción que la tarea anotó para ESTE destino), «Reintentar ahora», «Editar y reintentar» y
    «Descartar esta red» con su «esto es lo que pasará» en una línea. `aprueba`: el usuario es dueño o supervisor de
    la cuenta de esa red; el servidor lo vuelve a exigir en cada POST."""
    ocupada = any(d.estado == 'publicando' for d in destinos)
    traduccion = planificador.traduccion_permiso(pieza, destino) if destino.error_codigo == 'permiso' else {}
    quien, hacer = planificador.explicar_fallo(destino, traduccion)
    red = NOMBRE_RED.get(destino.red, destino.red)
    presentado.acciones = True
    presentado.quien, presentado.hacer, presentado.permiso = quien, hacer, traduccion.get('permiso', '')
    presentado.sin_traducir = destino.error_codigo == 'permiso' and not traduccion.get('quien')
    presentado.puede_reintentar = (aprueba and not ocupada
                                   and destino.error_codigo not in planificador.CODIGOS_SIN_REINTENTO)
    presentado.confirmar_revisado = planificador.sin_texto_por_revisar(pieza, destino)
    facebook = presentado.confirmar_revisado and destino.red == 'facebook'
    config = getattr(destino.sesion, 'config_messenger', None) if facebook else None
    presentado.url_pagina = f'https://www.facebook.com/{config.page_id}' if getattr(config, 'page_id', '') else ''
    presentado.puede_editar_red = aprueba and not ocupada and destino.error_codigo in planificador.CODIGOS_CONTENIDO
    presentado.puede_descartar_red = aprueba and not ocupada and len(destinos) > 1
    presentado.pasara_reintentar = planificador.que_pasara_reintentar(pieza, destino, destinos, ahora)
    presentado.pasara_editar = planificador.que_pasara_editar(pieza, destino)
    presentado.pasara_descartar = planificador.que_pasara_descartar(pieza, destino, destinos)
    presentado.historia = pieza.tipo == 'historia'
    presentado.texto_red = planificador.texto_base_destino(pieza, destino)
    presentado.imagen_red = planificador.imagen_editable(pieza)
    propia = planificador.imagen_de_destino(pieza, destino)
    presentado.imagen_actual = (pieza.imagen.storage.url(propia) if propia else pieza.imagen.url) if pieza.imagen else ''
    presentado.ayuda_imagen = AYUDA_IMAGEN_RED.get((destino.red, pieza.tipo), AYUDA_IMAGEN)
    presentado.duplicar = not presentado.imagen_red and pieza.tipo in ('carrusel', 'reel', 'video')
    presentado.aviso = (planificador.AVISO_FORMATO.get(destino.red, '')
                        if destino.error_codigo in ('formato', 'contenedor') and presentado.duplicar else '')
    presentado.titulo_reintentar = f'¿Reintentar ahora en {red} ({presentado.cuenta})?'
    presentado.titulo_descartar = f'¿Descartar {red} ({presentado.cuenta}) de esta pieza?'


def con_permisos_del_intento(presentadas):
    """Destinos con error de permiso sin traducción anotada: la del `FalloPermisoRed` de ese intento
    (`planificador.traducciones_del_intento`, una consulta para la página); si no aparece, queda el texto neutro."""
    faltan = [d for p in presentadas for d in getattr(p, 'fallidos', []) if getattr(d, 'sin_traducir', False)]
    if not faltan:
        return presentadas
    traducciones = planificador.traducciones_del_intento(faltan)
    for d in faltan:
        if d.id in traducciones:
            d.quien, d.hacer = planificador.explicar_fallo(SimpleNamespace(error_codigo='permiso'), traducciones[d.id])
            d.permiso = traducciones[d.id].get('permiso') or ''
    return presentadas


def _resumen_redes(pieza, presentados):
    """El estado de la pieza derivado de sus redes cuando salió solo en algunas: «Publicada en 2 de 3 · 1 con error»
    (y «· 1 publicándose») cuenta solo las redes que siguen en la pieza; las que alguien descartó a propósito se nombran
    aparte y sin alarma («Instagram descartada por Ana el 07/12»). Si lo único que falta son redes descartadas:
    «Publicada en Facebook · Instagram descartada por Ana el 07/12». '' si no salió en ninguna o salió en todas."""
    descartadas = planificador.no_publicados(pieza)
    salieron = [d for d in presentados if d.estado in ('publicada', 'enviada')]
    if not salieron or (len(salieron) == len(presentados) and not descartadas):
        return ''
    if len(salieron) == len(presentados):
        partes = ['Publicada en ' + planificador._y(sorted({d.red_nombre for d in salieron}))]
    else:
        partes = [f'Publicada en {len(salieron)} de {len(presentados)}']
        con_error = sum(1 for d in presentados if d.estado in ('error', 'revisar'))
        en_curso = sum(1 for d in presentados if d.estado in ('pendiente', 'publicando'))
        if con_error:
            partes.append(f'{con_error} con error')
        if en_curso:
            partes.append(f'{en_curso} publicándose')
    for nota in descartadas:
        partes.append(_descartada(nota))
    return ' · '.join(partes)


def _descartada(nota):
    """«Instagram descartada por Ana el 07/12» de una red que alguien dejó sin publicar a propósito."""
    texto = f'{NOMBRE_RED.get(nota.get("red"), nota.get("red"))} descartada'
    if nota.get('persona'):
        texto += f' por {nota["persona"]}'
    try:
        texto += f' el {datetime.strptime(str(nota.get("fecha")), "%Y-%m-%d %H:%M"):%d/%m}'
    except ValueError:
        pass
    return texto


def _tiktok_presentado(pieza, destinos):
    """Lo que la pantalla muestra de TikTok en el detalle: quién publica, la privacidad y la declaración de
    consentimiento que TikTok pide junto al botón de publicar (con la Política de Contenido de Marca si es de marca)."""
    if pieza.tipo not in planificador.TIPOS_TIKTOK or not any(d.red in planificador.REDES_VIDEO for d in destinos):
        return None
    opciones = planificador.opciones_tiktok(pieza)
    return SimpleNamespace(nombre=opciones.get('nombre') or '', usuario=opciones.get('usuario') or '',
                           borrador=planificador.modo_tiktok(pieza) == 'borrador',
                           privacidad=planificador.nombre_privacidad(opciones.get('privacidad')),
                           contenido_marca=bool(opciones.get('contenido_marca')),
                           url_musica=planificador.URL_MUSICA_TIKTOK, url_marca=planificador.URL_MARCA_TIKTOK)


def _medio_tarjeta(pieza, medios):
    """Qué medio lleva la pieza, para la fila del tablero: la etiqueta ("Imagen", "Carrusel · 4 imágenes",
    "Video · 24 s", "Reel · falta armar el video", "Solo texto") y lo que abre la miniatura en Fancybox."""
    imagenes = [m.url for m in medios] or ([pieza.imagen.url] if pieza.imagen else [])
    if pieza.tipo == 'video':
        segundos = planificador.datos_video(pieza).get('segundos')
        if not pieza.video_subido:
            return SimpleNamespace(clave='sin_video', etiqueta='Video · falta subirlo', icono='fa fa-video', galeria=[])
        return SimpleNamespace(clave='video', etiqueta=f'Video{f" · {segundos} s" if segundos else ""}', icono='fa fa-video',
                               galeria=[SimpleNamespace(url=pieza.video_subido.url, video=True)])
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
    admin = es_administrador_plataforma(usuario)
    _perfil, clave, aviso = reel_clip.disponibilidad(usuario, pieza, admin)
    segundos = reel_clip.duracion_clip(len(medios))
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
    completa y que su rol abra los comentarios de esa red. LinkedIn y YouTube (comentarios en vivo) no llevan este
    enlace: su bandeja no filtra por una publicación, así que la pieza solo enlaza a la publicación en la red. Sin consultas por tarjeta (los permisos se leen una vez)."""
    con = []
    if presentada.tipo == 'historia':
        presentada.comentarios = con
        return presentada
    for destino in presentada.destinos:
        if (destino.salio and destino.id_externo and destino.red not in bandeja.REDES_COMENTARIO_EN_VIVO
                and (vista_completa is None or destino.sesion_id in vista_completa) and fuente.ve_comentarios(destino.red)):
            destino.comentarios = (f'{bandeja.url_comentarios(destino.red)}?'
                                   f'{urlencode({"criterio": destino.id_externo, "sesion": destino.sesion_id})}')
            con.append(destino)
    if len(con) > 1:
        for destino in con:
            destino.comentarios_texto = f'Comentarios en {destino.red_nombre}'
    presentada.comentarios = con
    presentada.url_comentarios_todos = ''
    if len(con) > 1:
        presentada.url_comentarios_todos = (f'{bandeja.url_comentarios(bandeja.TODAS)}?'
                                            f'{urlencode({"medios": ",".join(sorted(d.id_externo for d in con))})}')
    return presentada


def con_metricas(presentadas):
    """Me gusta, comentarios y vistas de las publicadas, sumados entre sus redes, de la última foto diaria de
    `MetricaPublicacionDia` (una consulta para la página). `metricas` queda None si todavía no hay foto."""
    from django.db.models import Max
    from .models import MetricaPublicacionDia
    claves = {(d.sesion_id, d.id_externo): p for p in presentadas if p.estado == 'publicada'
              for d in p.destinos if d.salio and d.id_externo}
    for p in presentadas:
        p.metricas = None
    if not claves:
        return presentadas
    base = MetricaPublicacionDia.objects.filter(status=True, sesion_id__in={s for s, _i in claves},
                                                publicacion_id__in={i for _s, i in claves})
    ultimas = {(f['sesion_id'], f['publicacion_id']): f['ultima']
               for f in base.values('sesion_id', 'publicacion_id').annotate(ultima=Max('fecha'))}
    for fila in base.values('sesion_id', 'publicacion_id', 'fecha', 'me_gusta', 'comentarios', 'vistas', 'alcance'):
        clave = (fila['sesion_id'], fila['publicacion_id'])
        if ultimas.get(clave) != fila['fecha'] or clave not in claves:
            continue
        pieza = claves[clave]
        if pieza.metricas is None:
            pieza.metricas = SimpleNamespace(me_gusta=0, comentarios=0, vistas=0, hay_vistas=False)
        pieza.metricas.me_gusta += fila['me_gusta'] or 0
        pieza.metricas.comentarios += fila['comentarios'] or 0
        vistas = fila['vistas'] if fila['vistas'] is not None else fila['alcance']
        if vistas is not None:
            pieza.metricas.vistas += vistas
            pieza.metricas.hay_vistas = True
    return presentadas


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
        prefetch_related_objects(sesiones, 'config_instagram', 'config_messenger', 'config_oauth')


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
    cuenta = (request.GET.get('cuenta') or '').strip()
    cuenta = cuenta if cuenta == TODAS_LAS_CUENTAS or (cuenta.isdigit() and len(cuenta) <= 12) else ''
    return {'estado': estado, 'red': red, 'cuenta': cuenta, 'tipo': tipo, 'q': (request.GET.get('q') or '').strip()[:100]}


VER_CALENDARIO = (('pendientes', 'Pendientes (borrador o con error)'), ('programadas', 'Programadas'),
                  ('publicadas', 'Publicadas'))
ESTADOS_VER = {'pendientes': ('borrador', 'error'), 'programadas': ('programada', 'publicando'),
               'publicadas': ('publicada',)}
CLAVES_VOLVER_PLAN = ('vista', 'mes', 'semana', 'q', 'red', 'tipo', 'ver')


def _filtros_calendario(request):
    """Filtros del calendario: los del tablero (red, tipo y texto) y qué piezas ver."""
    filtros = {**_filtros(request), 'estado': '', 'cuenta': ''}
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
    if pagina > 1:
        consulta['pagina'] = pagina
    return urlencode(consulta)


def _presentar_lista(crudas, fuente, ahora, vista_completa, yo):
    """Las piezas de una lista presentadas. Los borradores llevan la revisión, para avisar en la fila qué falta corregir
    en vez de invitar a aprobar."""
    borradores = [p for p in crudas if p.estado == 'borrador']
    if borradores:
        _con_cuentas(borradores)
    piezas = []
    for pieza in crudas:
        presentada = _con_comentarios(presentar(pieza, ahora, None, vista_completa, yo), fuente, vista_completa)
        if pieza.estado == 'borrador' and (presentada.puede_aprobar or presentada.puede_editar):
            _con_revision(presentada, pieza, ahora)
        momento = presentada.salio_en.momento if presentada.salio_en else pieza.programada_para
        presentada.dia_fila = dia_fila(momento, ahora)
        presentada.hora_fila = f'{momento:%H:%M}'
        piezas.append(_acciones_fila(presentada))
    return piezas


def _acciones_fila(p):
    """La acción principal de la fila de la agenda (una por estado) y lo que va en el menú ⋯: las mismas acciones de
    siempre, con las mismas reglas de permiso."""
    p.puede_ya = p.estado == 'programada' and p.puede_aprobar and not p.en_curso and not p.saliendo
    p.puede_hora = (p.vencida and p.puede_editar and not p.en_curso) or p.puede_ya
    if p.saliendo:
        principal = 'saliendo'
    elif p.estado == 'borrador' and p.faltan:
        principal = 'hora' if p.solo_hora and p.puede_hora else ('corregir' if p.puede_editar else 'ver')
    elif p.estado == 'borrador':
        principal = 'revisar' if p.puede_aprobar else 'ver'
    elif p.estado == 'error' and p.fallidos:
        principal = 'hora' if p.puede_hora and not p.parcial else 'ver'
    elif p.estado == 'error':
        principal = 'reintentar' if p.puede_aprobar and p.reintentable else ('hora' if p.puede_hora else 'ver')
    elif p.estado == 'programada':
        principal = 'hora' if p.puede_hora else 'ver'
    elif p.estado == 'publicada':
        principal = 'publicada'
    else:
        principal = 'ver'
    p.principal = principal
    p.menu_ver = principal not in ('ver', 'revisar')
    p.menu_hora = p.puede_hora and principal != 'hora'
    p.menu_editar = p.puede_editar and principal != 'corregir'
    p.con_menu = p.menu_ver or p.menu_hora or p.puede_ya or p.puede_editar
    return p


def _agenda(request, fuente, filtros, conteo, ahora, vista_completa, yo):
    """La agenda: los grupos de `GRUPOS_AGENDA` en orden (Atrasadas y con error primero), paginada de a `LIMITE_PAGINA`
    filas en total. Con un estado elegido, solo las piezas de ese estado (y todas las publicadas, no solo las
    recientes). Una consulta por grupo que entra en la página."""
    todas = not filtros['estado']
    totales = ({clave: conteo.get(f'g_{clave}', 0) for clave, _, _ in GRUPOS_AGENDA} if todas
               else fuente.grupos(filtros, ahora))
    total = sum(totales.values())
    paginas = max(1, -(-total // LIMITE_PAGINA))
    pagina = min(_pagina(request), paginas)
    desde = (pagina - 1) * LIMITE_PAGINA
    hasta = desde + LIMITE_PAGINA
    grupos, piezas, inicio = [], [], 0
    for clave, nombre, descendente in GRUPOS_AGENDA:
        fin = inicio + (totales.get(clave) or 0)
        primero, ultimo = max(desde, inicio), min(hasta, fin)
        if primero < ultimo:
            crudas = fuente.grupo(clave, filtros, ahora, primero - inicio, ultimo - inicio, descendente)
            presentadas = _presentar_lista(crudas, fuente, ahora, vista_completa, yo)
            for presentada in presentadas:
                presentada.grupo = clave
            grupos.append(SimpleNamespace(clave=clave, nombre=nombre, detalle=detalle_grupo(clave, ahora, todas),
                                          total=fin - inicio, piezas=presentadas))
            piezas.extend(presentadas)
        inicio = fin
    con_respuestas_historia(piezas)
    con_metricas(piezas)
    con_permisos_del_intento(piezas)
    paginacion = SimpleNamespace(
        pagina=pagina, paginas=paginas, total=total, desde=desde + 1 if total else 0, hasta=min(hasta, total),
        anterior=_qs_tablero(filtros, pagina - 1) if pagina > 1 else '',
        siguiente=_qs_tablero(filtros, pagina + 1) if pagina < paginas else '')
    return grupos, piezas, paginacion


def _cuentas_filtro(usuario):
    return [SimpleNamespace(id=c.id, nombre=nombre_cuenta(c), red=PROVEEDOR_RED[c.proveedor], activo=getattr(c, 'activo', True))
            for c in planificador.cuentas_destino(usuario)]


def _paso_inicial(form, pieza_form):
    """El paso en que abre el formulario: el primero con un error; al editar, Contenido; si no, Qué."""
    if form.errors:
        if form['tipo'].errors:
            return 1
        if form['cuentas'].errors:
            return 2
        campos = set(form.errors) - {'tipo', 'cuentas', 'programada_para'}
        if campos or form.non_field_errors() or not form['programada_para'].errors:
            return 3
        return 4
    return 3 if pieza_form is not None else 1


def _video_ia(usuario, admin=False):
    """La opción «Video» de Crear con IA según el tipo: (tipo, habilitada, nota). Solo el reel tiene video, armado con
    sus imágenes; la escena en video con IA (`reel_clip`) necesita la IA de la plataforma para video
    (`crm.ia_disponible`, con la caché corta). Si se sabe de antemano que no está (sin clave de video, apagada, tope de
    la cuenta...), la opción sale deshabilitada con la razón exacta; al administrador, con el enlace para arreglarla."""
    from crm import claves_defecto, ia_disponible
    from crm import equipos_marca as eq
    try:
        perfil, _rol = eq.marca_del_usuario(usuario)
        estado = ia_disponible.estado(perfil.pk if perfil is not None else None, claves_defecto.VIDEO)
    except Exception:
        estado = ia_disponible.Estado(ia_disponible.LECTURA, claves_defecto.VIDEO)
    aviso = ia_disponible.aviso(estado, admin)
    reel = (SimpleNamespace(tipo='reel', habilitada=True, nota=TEXTO_VIDEO_REEL, enlace='') if estado.ok
            else SimpleNamespace(tipo='reel', habilitada=False, nota=aviso['texto'], enlace=aviso['enlace']))
    return [SimpleNamespace(tipo='publicacion', habilitada=False, nota=TEXTO_VIDEO_PENDIENTE, enlace=''),
            SimpleNamespace(tipo='historia', habilitada=False, nota=TEXTO_VIDEO_PENDIENTE, enlace=''),
            SimpleNamespace(tipo='carrusel', habilitada=False, nota=TEXTO_VIDEO_CARRUSEL, enlace=''), reel,
            SimpleNamespace(tipo='video', habilitada=False, nota=TEXTO_VIDEO_PROPIO, enlace='')]


def _opciones_cuentas(form, cuentas):
    valor = form['cuentas'].value() or []
    marcadas = {str(v) for v in valor}
    return [SimpleNamespace(id=c.id, nombre=nombre_cuenta(c), red=PROVEEDOR_RED[c.proveedor],
                            icono=ICONO_RED[PROVEEDOR_RED[c.proveedor]], marcada=str(c.id) in marcadas,
                            conectada=planificador.cuenta_lista(c) is None,
                            carrusel=PROVEEDOR_RED[c.proveedor] in planificador.REDES_CARRUSEL,
                            tipos=' '.join(_tipos_de_red(PROVEEDOR_RED[c.proveedor]))) for c in cuentas]


def _tipos_de_red(red):
    """Los tipos de pieza que la red admite (el paso «Dónde» apaga las cuentas que no admiten el tipo elegido)."""
    redes = {'publicacion': planificador.REDES_PUBLICACION, 'historia': planificador.REDES_HISTORIA,
             'carrusel': planificador.REDES_CARRUSEL, 'reel': planificador.REDES_REEL,
             'video': planificador.REDES_VIDEO_PROPIO}
    return [tipo for tipo, _ in planificador.TIPOS_FORMULARIO if tipo not in redes or red in redes[tipo]]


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


def _video_form(form, pieza):
    """Lo que el paso Contenido pinta del video propio y de TikTok: el video que la pieza ya tiene (para la vista
    previa), los formatos y el tope, y lo elegido para TikTok (para volver a marcarlo tras un error o al editar). Las
    opciones de privacidad las llena el navegador con `creator_info` al elegir la cuenta: nunca hay una preseleccionada
    que la persona no haya elegido."""
    from tiktok.api_contenido import TIPOS_VIDEO
    actual = pieza.video_subido.url if pieza is not None and pieza.tipo == 'video' and pieza.video_subido else ''
    valor = (lambda campo: form[campo].value())
    return SimpleNamespace(
        actual=actual, segundos=planificador.datos_video(pieza).get('segundos') if actual else None,
        extensiones=','.join(f'.{e}' for e in TIPOS_VIDEO), maximo_mb=planificador.MAXIMO_VIDEO_SUBIDO_MB,
        minimo_seg=planificador.VIDEO_SEGUNDOS[0], maximo_seg=planificador.VIDEO_SEGUNDOS[1],
        privacidad=valor('tiktok_privacidad') or '', comentarios=bool(valor('tiktok_comentarios')),
        duo=bool(valor('tiktok_duo')), stitch=bool(valor('tiktok_stitch')), divulgar=bool(valor('tiktok_divulgar')),
        marca_propia=bool(valor('tiktok_marca_propia')), contenido_marca=bool(valor('tiktok_contenido_marca')),
        modo=valor('tiktok_modo') or 'directo', musica=bool(valor('tiktok_musica')),
        texto_musica=planificador.TEXTO_MUSICA_TIKTOK,
        auditada=planificador.tiktok_auditada(), texto_sin_auditoria=planificador.TEXTO_SIN_AUDITORIA,
        texto_proceso=planificador.TEXTO_PROCESO_TIKTOK, url_musica=planificador.URL_MUSICA_TIKTOK,
        url_marca=planificador.URL_MARCA_TIKTOK)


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


def _tiktok_creador_json(request):
    """`creator_info` de una cuenta de TikTok del usuario, en JSON, para el paso Contenido del video (TikTok pide
    consultarlo al abrir la pantalla de publicar): nombre, usuario y foto de quien publica, las opciones de privacidad
    (solo las que devuelve), qué interacciones permite la cuenta y la duración máxima. Una cuenta ajena o que no es de
    TikTok responde igual que una inexistente."""
    from tiktok.api_contenido import NOMBRE_PRIVACIDAD
    from .cuentas_oauth import ErrorRed
    valor = str(request.GET.get('tiktok_creador') or '').strip()
    sesion = None
    if valor.isascii() and valor.isdigit() and len(valor) <= 10:
        sesion = (planificador.cuentas_para(request.user).filter(pk=int(valor), proveedor='tiktok')
                  .select_related('config_oauth').first())
    if sesion is None:
        return JsonResponse({'error': True, 'message': NO_ENCONTRADA_TIKTOK}, status=404)
    try:
        cuenta = planificador.creador_tiktok(sesion)
    except ErrorRed as error:
        respuesta = JsonResponse({'error': True, 'message': error.mensaje})
    else:
        respuesta = JsonResponse({
            'error': False, 'nombre': cuenta['nombre'] or nombre_cuenta(sesion), 'usuario': cuenta['usuario'],
            'avatar': cuenta['avatar'] if cuenta['avatar'].startswith('https://') else '',
            'privacidad': [{'valor': v, 'texto': NOMBRE_PRIVACIDAD[v]} for v in cuenta['privacidad']],
            'comentarios': not cuenta['comentarios_apagados'], 'duo': not cuenta['duo_apagado'],
            'stitch': not cuenta['stitch_apagado'], 'duracion_maxima': cuenta['duracion_maxima'],
            'puede_publicar': bool(cuenta['privacidad']), 'auditada': planificador.tiktok_auditada()})
    respuesta['Cache-Control'] = 'private, no-store'
    return respuesta


def _valor_fecha(form):
    valor = form['programada_para'].value()
    if isinstance(valor, datetime):
        return valor.strftime(planificador.FORMATO_FECHA)
    return valor or ''


def contexto(request, fuente, ahora, form=None, pieza_form=None):
    """Todo lo que pinta la pantalla. `fuente` entrega las piezas (`FuenteReal`)."""
    hoy = ahora.date()
    pestana = _pestana(request)
    vista = 'mes' if request.GET.get('vista') == 'mes' else 'semana'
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
        con_permisos_del_intento([panel])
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
        inicial = calendario_semana.fecha_nueva(request.GET.get('fecha'), inicial, ahora)
        from .models import PublicacionProgramada
        tipo = request.GET.get('tipo')
        tipo = tipo if tipo in dict(PublicacionProgramada.TIPO_CHOICES) else 'publicacion'
        form = planificador.PiezaForm(initial={'programada_para': inicial, 'tipo': tipo}, usuario=request.user, ahora=ahora)
    cuentas = fuente.cuentas(pieza_form)
    piezas, paginacion, agenda, cuentas_filtro = [], None, [], []
    if pestana == 'tablero':
        cuentas_filtro = _cuentas_filtro(request.user)
        if 'cuenta' not in request.GET:
            elegida = bandeja.cuenta_del_encabezado(request, [SimpleNamespace(pk=c.id, activo=c.activo) for c in cuentas_filtro])
            filtros['cuenta'] = str(elegida) if elegida else ''
    conteo = fuente.conteo(filtros, ahora) if pestana == 'tablero' else {}
    if pestana == 'tablero':
        agenda, piezas, paginacion = _agenda(request, fuente, filtros, conteo, ahora, vista_completa, yo)
    qs_tablero = _qs_tablero(filtros, paginacion.pagina if paginacion else 1)
    qs_nav = urlencode({'vista': vista, clave: valor}) + (f'&{qs_filtros_cal}' if qs_filtros_cal else '')
    qs_aqui = qs_tablero if pestana == 'tablero' else f'{qs_nav}&pestana=plan'
    if pestana == 'tablero':
        url = f'{URL}?{qs_tablero}' + (f'&pieza={panel.id}' if panel is not None and request.GET.get('pieza') else '')
    else:
        url = URL
    if pestana == 'tablero' and not request.GET.get('pieza'):
        panel = None
    sin_estado = {**filtros, 'estado': '', 'cuenta': '' if filtros['cuenta'] == TODAS_LAS_CUENTAS else filtros['cuenta']}
    ia_disponible = form is not None and crear_con_ia.disponible(request.user)
    ia_admin = ia_disponible and es_administrador_ia(request.user, request)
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
        'cal': calendario_semana.del_planificador(piezas_rango, vista, calendario_semana.rango(vista, valor, hoy), hoy, qs_filtros_cal, f'{URL}?pestana=tablero&estado=revisar', vista_completa is None or bool(vista_completa)) if pestana == 'plan' else None,
        'piezas': piezas, 'agenda': agenda, 'paginacion': paginacion, 'hay_piezas': bool(conteo.get('todas'))
        or any(conteo.get(c) for c, _, _ in PESTANAS_TABLERO),
        'cuentas_filtro': cuentas_filtro, 'estados_filtro': [(c, n) for c, n, _ in PESTANAS_TABLERO],
        'filtros': filtros, 'hay_filtros': any(sin_estado.values()), 'hay_filtros_lista': any(sin_estado.values()),
        'qs_sin_filtros': _qs_tablero({'estado': '', 'red': '', 'tipo': '', 'q': '',
                                       'cuenta': TODAS_LAS_CUENTAS if filtros['cuenta'] else ''}),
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
        'ia_aviso_imagen': crear_con_ia.aviso_imagen(request.user, ia_admin) if ia_disponible else '',
        'ia_aviso_texto': crear_con_ia.aviso_texto(request.user, ia_admin) if ia_disponible else '',
        'ia_no_disponible': crear_con_ia.motivo_no_disponible(request.user, es_administrador_ia(request.user, request))
        if form is not None and not ia_disponible and request.GET.get('ia') else '',
        'ia_texto_pasara': crear_con_ia.TEXTO_PASARA_IMAGEN,
        'enlaces_marca': [SimpleNamespace(url=u, nombre=n, icono=i) for u, n, i in ENLACES_MARCA
                          if bandeja.puede_abrir(bandeja.rutas_del_usuario(request.user), u)],
        'crear_pasos': SimpleNamespace(
            tipos=' '.join(crear_con_ia.TIPOS_PASOS), maximo=crear_con_ia.MAX_VARIANTES,
            historia=' '.join(crear_con_ia.POSICIONES_HISTORIA),
            pasara=crear_con_ia.TEXTO_PASARA_VARIANTES,
            posiciones=[SimpleNamespace(valor=v, nombre=n, uso=crear_con_ia.USO_POSICION.get(v, 0))
                        for v, (n, _z) in crear_con_ia.POSICIONES.items()],
            montaje=SimpleNamespace(valor=crear_con_ia.ESTILO_MONTAJE[0], nombre=crear_con_ia.ESTILO_MONTAJE[1],
                                    nota=crear_con_ia.ESTILO_MONTAJE[2]),
            estilos=[SimpleNamespace(valor=v, nombre=n) for v, (n, _d) in crear_con_ia.ESTILOS.items()],
            ejemplos=IDEAS_DE_EJEMPLO, datos_arte=request.POST.get('datos_arte', '')[:3000]),
        'ajustar_arte': SimpleNamespace(
            esquemas=[SimpleNamespace(valor=k, nombre=e['nombre'], uso=e['uso'], posicion=e['posicion'], logo=e['logo'],
                                      fondo=e['fondo'], apagado=bool(e.get('necesita_productos')))
                      for k, e in arte_compositor.ESQUEMAS.items()],
            logos=list(arte_compositor.LOGOS.items()), fondos=list(arte_compositor.FONDOS.items()),
            letras=[(k, v['nombre']) for k, v in arte_compositor.LETRAS.items()],
            colores=crear_con_ia.colores_para_pantalla(request.user) if form is not None else [],
            diseno=request.POST.get('arte_diseno', '')[:1000],
            formatos=json.dumps({tipo: crear_con_ia.opciones_formatos(tipo, list(redes))
                                 for tipo, redes in crear_con_ia.FORMATOS_RED.items()}),
            formatos_red=request.POST.get('formatos_red', '')[:500],
            textos_red=request.POST.get('textos_red', '')[:20000]),
        'imagen_ia': _imagen_ia_vigente(request) if form is not None else '',
        'pestanas_tablero': [SimpleNamespace(clave=c, nombre=n, icono=i, total=conteo.get(c, 0),
                                             activa=filtros['estado'] == c, qs=_qs_tablero(filtros, estado=c),
                                             color=COLOR_ESTADO[c])
                             for c, n, i in PESTANAS_TABLERO
                             if c not in OPCIONALES or conteo.get(c) or filtros['estado'] == c],
        'pildora_todas': SimpleNamespace(total=conteo.get('todas', 0), activa=not filtros['estado'],
                                         qs=_qs_tablero(filtros, estado='')),
        'video_ia': _video_ia(request.user, ia_admin) if ia_disponible else [],
        'pasos_form': PASOS_FORM,
        'tipos_form': [SimpleNamespace(valor=v, nombre=n, icono=i, texto=t, medida=m) for v, n, i, t, m in TIPOS_TARJETA],
        'paso_inicial': _paso_inicial(form, pieza_form) if form is not None else 1,
        'texto_subir_video': TEXTO_SUBIR_VIDEO,
        'video_form': _video_form(form, pieza_form) if form is not None else None,
        'texto_tipos_red': TEXTO_TIPOS_RED, 'texto_limites_video': planificador.TEXTO_LIMITES_VIDEO,
        'ahora_servidor': ahora.strftime('%Y-%m-%dT%H:%M:%S'),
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
    except (crear_con_ia.ErrorIA, ErrorMotor) as ex:
        return JsonResponse({'error': True, 'message': mensaje_ia(ex, request)})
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
    except (crear_con_ia.ErrorIA, ErrorMotor) as ex:
        return JsonResponse({'error': True, 'message': mensaje_ia(ex, request)})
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


ACCIONES_RED = {'reintentar_red': 'Reintentó ahora', 'editar_red': 'Editó y reintentó',
                'descartar_red': 'Descartó sin publicar'}


def _accion_red(request, accion, pk):
    """«Reintentar ahora», «Editar y reintentar» y «Descartar esta red» de UN destino que falló (POST con CSRF, mismos
    permisos que aprobar la pieza). Al reintentar o editar, la tarea se lanza en seguida (`lanzar_publicacion`)."""
    destino = (request.POST.get('destino') or '').strip()
    try:
        if accion == 'reintentar_red':
            mensaje = planificador.reintentar_destino(request.user, pk, destino,
                                                      revisado=request.POST.get('revisado') == '1')
        elif accion == 'editar_red':
            mensaje = planificador.editar_destino(request.user, pk, destino, request.POST.get('texto_red'),
                                                  request.FILES.get('imagen_red'))
        else:
            mensaje = planificador.descartar_red(request.user, pk, destino)
    except SinPermiso as ex:
        return _prohibido(str(ex))
    except CambioNoPermitido as ex:
        messages.error(request, str(ex))
        return HttpResponseRedirect(URL) if str(ex) == planificador.NO_ENCONTRADA else _volver(request, pk)
    log(f'{ACCIONES_RED[accion]} la red del destino {destino} en la pieza {pk} del planificador', request,
        'del' if accion == 'descartar_red' else 'change', obj=pk)
    if accion != 'descartar_red':
        from django.db import transaction
        from .planificador_publicar import lanzar_publicacion
        transaction.on_commit(lanzar_publicacion)
    messages.success(request, mensaje)
    return _volver(request, pk)


def _post(request):
    accion = request.POST.get('action')
    if accion == 'ia_proponer':
        return _proponer_con_ia(request)
    if accion == 'ia_imagen':
        return _generar_imagen_con_ia(request)
    if accion in ('ia_textos', 'ia_variantes'):
        from crm.equipos_marca_motor import ErrorMotor
        try:
            if accion == 'ia_textos':
                resultado = crear_con_ia.proponer_piezas(request.user, request.POST.get('idea'),
                                                         request.POST.get('tipo') or '')
            else:
                resultado = crear_con_ia.generar_variantes(
                    request.user, request.POST.get('escena'), request.POST.get('estilo') or '',
                    request.POST.get('posicion') or '', request.POST.get('variantes') or 2,
                    request.POST.get('tipo') or '')
                for imagen in resultado['imagenes']:
                    imagen['url'] = f'{URL}?{urlencode({"ia_imagen": imagen["token"]})}'
        except (crear_con_ia.ErrorIA, ErrorMotor) as ex:
            return JsonResponse({'error': True, 'message': mensaje_ia(ex, request)})
        log('Pidió los textos de un post a la IA en el planificador' if accion == 'ia_textos'
            else 'Generó variantes de imagen con IA en el planificador', request, 'change', obj=request.user.pk)
        return JsonResponse({'error': False, **resultado})
    if accion == 'arte_subir':
        try:
            subida = crear_con_ia.guardar_base(request.user, request.FILES.get('foto'), request.POST.get('tipo') or '')
        except crear_con_ia.ErrorIA as ex:
            return JsonResponse({'error': True, 'message': str(ex)})
        log('Subió una foto para el arte en el planificador', request, 'change', obj=request.user.pk)
        return JsonResponse({'error': False, 'token': subida['token'],
                             'url': f'{URL}?{urlencode({"ia_imagen": subida["token"]})}'})
    if accion == 'arte_componer':
        base = crear_con_ia.imagen_pendiente(request.user, request.POST.get('imagen_ia') or '')
        if base is None and request.POST.get('pieza'):
            pieza_arte = planificador.buscar(request.user, request.POST.get('pieza'))
            base = crear_con_ia.base_de_pieza(pieza_arte) if pieza_arte is not None else None
        try:
            datos_texto = json.loads(request.POST.get('datos_arte') or '{}')
        except ValueError:
            datos_texto = {}
        try:
            jpeg, info = crear_con_ia.componer_arte(
                request.user, base, crear_con_ia.textos_arte(datos_texto if isinstance(datos_texto, dict) else {}),
                crear_con_ia.diseno_arte(request.POST.get('arte_diseno')), request.POST.get('tipo') or '',
                vista=True, guias=request.POST.get('guias') == '1')
        except crear_con_ia.ErrorIA as ex:
            return JsonResponse({'error': True, 'message': str(ex)}, status=404)
        respuesta = HttpResponse(jpeg, content_type='image/jpeg')
        respuesta['Cache-Control'] = 'private, no-store'
        respuesta['X-Content-Type-Options'] = 'nosniff'
        respuesta['X-Arte-Quitados'] = ','.join(info.get('quitados') or [])
        respuesta['X-Arte-Sobra'] = quote(info.get('sobra') or '')
        return respuesta
    if accion == 'arte_adaptar':
        base = crear_con_ia.imagen_pendiente(request.user, request.POST.get('imagen_ia') or '')
        if base is None and request.POST.get('pieza'):
            pieza_arte = planificador.buscar(request.user, request.POST.get('pieza'))
            base = crear_con_ia.base_de_pieza(pieza_arte) if pieza_arte is not None else None
        try:
            datos_texto = json.loads(request.POST.get('datos_arte') or '{}')
        except ValueError:
            datos_texto = {}
        completo = request.POST.get('completo') == '1'
        red, formato = request.POST.get('red') or '', request.POST.get('formato') or ''
        try:
            jpeg, info = crear_con_ia.adaptar_arte(
                request.user, base, crear_con_ia.textos_arte(datos_texto if isinstance(datos_texto, dict) else {}),
                crear_con_ia.diseno_arte(request.POST.get('arte_diseno')), red, formato,
                request.POST.get('tipo') or '', vista=not completo)
        except crear_con_ia.ErrorIA as ex:
            return JsonResponse({'error': True, 'message': str(ex)}, status=404)
        respuesta = HttpResponse(jpeg, content_type='image/jpeg')
        respuesta['Cache-Control'] = 'private, no-store'
        respuesta['X-Content-Type-Options'] = 'nosniff'
        respuesta['X-Arte-Quitados'] = ','.join(info.get('quitados') or [])
        respuesta['X-Arte-Sobra'] = quote(info.get('sobra') or '')
        if completo:
            respuesta['Content-Disposition'] = f'attachment; filename="arte-{red}-{formato}.jpg"'
        return respuesta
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
        base_arte, diseno_arte = None, None
        if request.POST.get('arte_diseno') and not archivos.get('imagen'):
            base_arte = jpeg if jpeg is not None else (crear_con_ia.base_de_pieza(pieza) if pieza is not None else None)
            if base_arte is not None:
                try:
                    textos_arte = json.loads(request.POST.get('datos_arte') or '{}')
                except ValueError:
                    textos_arte = {}
                diseno_arte = crear_con_ia.diseno_arte(request.POST.get('arte_diseno'))
                jpeg, _info_arte = crear_con_ia.componer_arte(
                    request.user, base_arte, crear_con_ia.textos_arte(textos_arte if isinstance(textos_arte, dict)
                                                                     else {}),
                    diseno_arte, request.POST.get('tipo') or '')
        if jpeg is not None:
            datos, archivos = crear_con_ia.con_imagen(datos, archivos, jpeg, pieza)
        form = planificador.PiezaForm(datos, archivos, usuario=request.user, pieza=pieza, ahora=ahora)
        valido = form.is_valid()
        if token and jpeg is None:
            form.add_error(None, crear_con_ia.TEXTO_IMAGEN_VENCIDA)
            valido = False
        textos_red = {}
        if valido and diseno_arte is not None and request.POST.get('textos_red'):
            try:
                crudos = json.loads(request.POST.get('textos_red') or '{}')
            except ValueError:
                crudos = {}
            for red_texto, texto_red in (crudos.items() if isinstance(crudos, dict) else []):
                texto_red = str(texto_red or '').strip()[:5000]
                if texto_red and texto_red != (form.cleaned_data.get('texto') or '').strip():
                    try:
                        planificador.validar_texto_red(str(red_texto), texto_red, form.cleaned_data.get('tipo'))
                    except CambioNoPermitido as ex:
                        form.add_error(None, f'{NOMBRE_RED.get(str(red_texto), red_texto)}: {ex}')
                        valido = False
                    textos_red[str(red_texto)] = texto_red
        if not valido:
            return _render(request, FuenteReal(request.user), ahora, form=form, pieza_form=pieza)
        try:
            arte = crear_con_ia.datos_arte(request.POST.get('datos_arte'))
            if diseno_arte is not None:
                arte = {**arte, 'diseno': diseno_arte,
                        'base': (crear_con_ia.guardar_base_de_pieza(base_arte) if token
                                 else ((pieza.datos_ia or {}).get('arte') or {}).get('base', ''))}
            guardada = planificador.guardar(form, request.user, pieza, arte=arte,
                                            con_ia=jpeg is not None or request.POST.get('texto_ia') == '1' or bool(arte))
            if diseno_arte is not None and base_arte is not None:
                elegidos = crear_con_ia.guardar_redes_del_arte(
                    request.user, guardada, base_arte, diseno_arte, request.POST.get('datos_arte'),
                    request.POST.get('formatos_red'), textos_red)
                log(f'Adaptó el arte de la pieza {guardada.pk} a {len(elegidos)} redes', request, 'change',
                    obj=guardada.pk)
        except SinPermiso as ex:
            return _prohibido(str(ex))
        except CambioNoPermitido as ex:
            messages.error(request, str(ex))
            return _volver(request, pk)
        if jpeg is not None:
            crear_con_ia.olvidar_imagen(request.user, token)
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
    if accion == 'duplicar_para':
        try:
            nueva = planificador.duplicar_para(request.user, pk, request.POST.get('destino'))
        except SinPermiso as ex:
            return _prohibido(str(ex))
        except CambioNoPermitido as ex:
            messages.error(request, str(ex))
            return HttpResponseRedirect(URL) if str(ex) == planificador.NO_ENCONTRADA else _volver(request, pk)
        log(f'Duplicó la pieza {pk} del planificador para una red (pieza nueva {nueva.pk})', request, 'add', obj=nueva.pk)
        messages.success(request, 'Pieza nueva en borrador, solo para esa cuenta: cambia la imagen o el texto y apruébala.')
        return HttpResponseRedirect(f'{URL}?{urlencode({"pestana": "tablero", "estado": "revisar", "editar": nueva.pk})}')
    if accion in ACCIONES_RED:
        return _accion_red(request, accion, pk)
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
    if request.GET.get('tiktok_creador'):
        return _tiktok_creador_json(request)
    return _render(request, FuenteReal(request.user), timezone.now())
