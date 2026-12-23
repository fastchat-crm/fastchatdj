"""«Generar con IA» (antes «Crear con IA») a pantalla completa (`/publicaciones/generar-con-ia/`, con su propio módulo de
menú desde el 2026-12-10; la ruta vieja `/publicaciones/planificador/crear/` redirige, `view_crear_con_ia_anterior.py`;
vista `whatsapp/view_crear_con_ia.py`), igual al
flujo de PostIA del diseñador: Crear post (idea → textos por partes; imagen con IA o foto o video propios) → Ajusta tu
arte (editor de imagen o de video) → Elige redes (formatos y copy por red, cuentas, fecha) → «Por aprobar». Mis posts
lista lo creado aquí y lo reabre en el editor. Pedido del dueño 2026-12-09: «Nueva pieza» (modal, carga directa) y
«Crear con IA» son opciones distintas y no comparten formulario.

Aquí va lo que no es de la petición web: el contexto de la pantalla, Mis posts y el envío (`enviar`), que compone el
arte a escala completa, arma el formulario de la pieza (`planificador.PiezaForm`) como si se hubiera subido a mano,
guarda la pieza con sus datos del arte y adapta el arte a cada red (`crear_con_ia.guardar_redes_del_arte`, piezas
hermanas incluidas) y la «Pauta (opcional)» elegida (`pauta_publicacion.guardar_eleccion`). Lo de la IA, el compositor y el video vive en `crear_con_ia.py`, `arte_compositor.py` y
`arte_video.py`. Ver .ai/docs/planificador_contenido.md § Crear con IA a pantalla completa.
"""
import json
from datetime import datetime, timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.utils.datastructures import MultiValueDict

from . import (arte_compositor, bandeja, cambio_video_ia, crear_con_ia, crear_ia_descargas, funciones_borradores_ia,
               pauta_publicacion, planificador)
from .planificador import ICONO_RED, NOMBRE_RED, PROVEEDOR_RED, CambioNoPermitido, nombre_cuenta

URL_CREAR = '/publicaciones/generar-con-ia/'
URL_CREAR_ANTERIOR = '/publicaciones/planificador/crear/'
URL_PLANIFICADOR = '/publicaciones/planificador/'
URL_MI_MARCA = '/crm/perfil_empresa/'
PEDIDOS_TEXTO = ('Más corto', 'Más llamativo', 'Más formal', 'Con emoji', 'Otra versión')
PEDIDOS_IMAGEN = ('De noche', 'Más luz', 'Quita objetos del fondo', 'Otro ángulo')
TIPOS = (
    ('publicacion', 'Publicación', 'fa fa-image', 'Imagen con tu título, botón y logo en el muro.', '4:5 · 1 imagen', True),
    ('historia', 'Historia', 'fa fa-mobile-screen', 'Vertical, dura 24 horas. El texto va dentro de la imagen.',
     '9:16 · 24 h', True),
    ('video', 'Video', 'fa fa-video', 'Tu video vertical con el título y el logo encima: video en TikTok, LinkedIn y '
     'YouTube; reel en Instagram y Facebook.', '9:16 · MP4', True),
    ('carrusel', 'Carrusel', 'fa fa-clone', 'De 2 a 10 diapositivas con tu marca: la IA propone textos e imágenes.',
     '4:5 · 2 a 10', True),
    ('reel', 'Reel', 'fa fa-film', 'Solo Reels de Instagram y Facebook: tu video, uno con IA o tus fotos.',
     '9:16 · 3 a 90 s', True),
)
REDES_DEL_TIPO = {'publicacion': planificador.REDES_PUBLICACION, 'historia': planificador.REDES_HISTORIA,
                  'video': planificador.REDES_DEL_VIDEO}
IDEAS = ('Promo 2×1 este fin de semana', 'Feliz Navidad a nuestros clientes', 'Presentamos un producto nuevo',
         'Buscamos personal', 'Taller gratuito el sábado')
TEXTO_GANCHO = (('', 'Todo el video'), ('3', 'Solo los primeros 3 s'), ('5', 'Solo los primeros 5 s'),
                ('8', 'Solo los primeros 8 s'))
TEXTO_SIN_CUENTAS = 'Elige al menos una cuenta donde publicar.'
TEXTO_SIN_IDEA_TITULO = 'Post creado con IA'
LIMITE_MIS_POSTS = 24
TEXTO_FALTA_CUENTA = 'Marca la cuenta de {red} o quita sus formatos.'
TEXTO_PUBLICANDO_YA = 'Listo: lo aprobaste y se está publicando ahora. Míralo en el Planificador.'
TEXTO_AHORA_POR_APROBAR = ('Listo: quedó «Por aprobar». Saldrá apenas el dueño o un supervisor lo apruebe con «Publicar '
                           'ahora».')
MAX_IDEA_GUARDADA = 2000
MINUTOS_FECHA_INICIAL = 5
HORA_DIA_ELEGIDO = 9
NOMBRE_ESTADO = {'borrador': 'Por aprobar', 'programada': 'Programada', 'publicando': 'Publicándose',
                 'publicada': 'Publicada', 'error': 'Con error'}
FILTROS_POSTS = (('todos', 'Todos'), ('borradores', 'Borradores'), ('revisar', 'Por aprobar'),
                 ('programados', 'Programados'), ('publicados', 'Publicados'), ('error', 'Con error'))
FILTRO_DE_ESTADO = {'borrador': 'revisar', 'programada': 'programados', 'publicando': 'programados',
                    'publicada': 'publicados', 'error': 'error'}
ESTADO_BORRADOR_IA = 'Borrador'


def _estado_proveedor(funcion, aviso):
    """(ok, texto) del chip de estado: solo si la IA de esa función está conectada, sin nombrar al proveedor ni la clave
    (pedido del dueño 15-dic-2026)."""
    from crm import claves_defecto
    if aviso:
        return False, aviso
    nombre = {claves_defecto.IMAGENES: 'IA de imágenes', claves_defecto.VIDEO: 'IA de video',
              claves_defecto.GENERAL: 'IA de textos'}.get(funcion, 'IA')
    if claves_defecto.clave_elegida(funcion) is None:
        return False, f'{nombre} sin conectar'
    return True, f'{nombre} conectada'


def cuentas_por_red(usuario, pieza=None, elegidas=()):
    """[{red, nombre, icono, tipos, cuentas: [{id, nombre, conectada, marcada}]}] de las cuentas donde el usuario
    puede publicar, agrupadas por red para «Elige redes». Sin `elegidas` (post nuevo), la red con una sola cuenta
    conectada la trae marcada."""
    from .permisos_sesion import es_vista_completa
    sin_eleccion = not elegidas
    elegidas = {int(c) for c in elegidas}
    from crm import marcas
    grupos = {}
    perfil = marcas.marca_activa(usuario)[0]
    actual = marcas.marca_de(perfil) if perfil is not None else None
    for cuenta in planificador.cuentas_para(usuario, pieza):
        red = PROVEEDOR_RED.get(cuenta.proveedor)
        if not red:
            continue
        grupo = grupos.setdefault(red, {'red': red, 'nombre': NOMBRE_RED.get(red, red.title()), 'icono': ICONO_RED.get(red, ''),
                                         'tipos': ' '.join(t for t, redes in REDES_DEL_TIPO.items() if red in redes),
                                         'reel_seg': '-'.join(str(s) for s in planificador.SEGUNDOS_REEL_RED.get(red, ())),
                                         'historia_seg': ('-'.join(str(s) for s in planificador.SEGUNDOS_HISTORIA_VIDEO)
                                                          if red in planificador.REDES_HISTORIA else ''),
                                         'cuentas': []})
        grupo['cuentas'].append({'id': cuenta.pk, 'nombre': nombre_cuenta(cuenta), 'marcada': cuenta.pk in elegidas,
                                 'conectada': planificador.cuenta_lista(cuenta) is None,
                                 'aprueba': es_vista_completa(usuario, cuenta),
                                 'otra_marca': _otra_marca(cuenta, actual)})
    if sin_eleccion:
        for grupo in grupos.values():
            if len(grupo['cuentas']) == 1 and grupo['cuentas'][0]['conectada'] and not grupo['cuentas'][0]['otra_marca']:
                grupo['cuentas'][0]['marcada'] = True
    orden = ('instagram', 'facebook', 'linkedin', 'tiktok', 'youtube')
    return sorted(grupos.values(), key=lambda g: orden.index(g['red']) if g['red'] in orden else len(orden))


def _otra_marca(cuenta, actual):
    """El nombre de la marca de la cuenta si no es la marca con que se crea ahora; '' si es la misma."""
    if actual is None:
        return ''
    propia = cuenta.marca if cuenta.marca_id and cuenta.marca.status else None
    if propia is None:
        return '' if actual.por_defecto else 'tu marca por defecto'
    return '' if propia.pk == actual.pk else propia.nombre


def url_reabrir(pieza):
    """La dirección para reabrir una pieza hecha aquí en el editor; '' si no tiene imagen base guardada."""
    return f'{URL_CREAR}?pieza={pieza.pk}' if crear_con_ia.arte_para_reabrir(pieza) is not None else ''


def _miniatura(pieza):
    """La imagen de la tarjeta: la base de la pieza o, en un carrusel o reel, su primera imagen."""
    if pieza.imagen:
        return pieza.imagen.url
    medios = planificador.medios_de(pieza)
    return medios[0].imagen.url if medios else ''


def _video(pieza):
    """El video del reel (propio o armado) para la miniatura cuando no hay imagen; '' si no tiene."""
    for archivo in (getattr(pieza, 'video_subido', None), getattr(pieza, 'video', None)):
        if archivo:
            return archivo.url
    return ''


def _galeria(pieza, imagen, video):
    """Lo que Fancybox abre desde Mis posts: todas las imágenes de un carrusel, la imagen de la pieza o su video."""
    if video:
        return [{'url': video, 'video': True}]
    if pieza.tipo == 'carrusel':
        medios = planificador.medios_de(pieza)
        if medios:
            return [{'url': m.imagen.url, 'video': False} for m in medios]
    return [{'url': imagen, 'video': False}] if imagen else []


def _tarjeta_pieza(pieza):
    reabrir_url = url_reabrir(pieza) if pieza.estado in ('borrador', 'programada') else ''
    imagen = _miniatura(pieza)
    video = '' if imagen else _video(pieza)
    return {'id': pieza.pk, 'titulo': pieza.titulo, 'imagen': imagen, 'video': video,
            'galeria': _galeria(pieza, imagen, video), 'reel_armado': bool(_video(pieza)), 'video_editable': bool(_video(pieza)),
            'fecha': pieza.programada_para, 'estado': NOMBRE_ESTADO.get(pieza.estado, pieza.estado),
            'filtro': FILTRO_DE_ESTADO.get(pieza.estado, 'revisar'),
            'tipo': dict(planificador.TIPOS_FORMULARIO).get(pieza.tipo, pieza.tipo), 'clave_tipo': pieza.tipo,
            'editar': bool(reabrir_url), 'consumos': (pieza.datos_ia or {}).get('consumos') or [],
            'url': reabrir_url or f'{URL_PLANIFICADOR}?pestana=tablero&pieza={pieza.pk}',
            'marca': pieza.marca if pieza.marca_id and pieza.marca.status else None}


def _piezas_ia(usuario, filtro='todos', marca=None, buscar=''):
    from crm import marcas
    consulta = marcas.filtrar_por_marca(planificador.piezas_visibles(usuario).filter(generado_con_ia=True), marca)
    if buscar:
        consulta = consulta.filter(titulo__icontains=buscar)
    if filtro not in ('todos', 'borradores'):
        consulta = consulta.filter(estado__in=[e for e, f in FILTRO_DE_ESTADO.items() if f == filtro])
    return consulta


def mis_posts(usuario, desde=0, hasta=LIMITE_MIS_POSTS, filtro='todos', marca=None, buscar=''):
    """Las piezas hechas con «Crear con IA» que el usuario ve, de la más nueva a la más vieja, de `desde` a `hasta`
    (la página de Mis posts). Una pieza por aprobar o programada con su imagen base se reabre en el editor; las demás
    (publicadas, con error o sin imagen base) se ven en el Planificador."""
    piezas = list(_piezas_ia(usuario, filtro, marca, buscar).select_related('marca').order_by('-id')[desde:hasta])
    planificador.con_medios(piezas)
    return [_tarjeta_pieza(p) for p in piezas]


def _ve_costos(usuario):
    from . import consumos_crear_ia
    return consumos_crear_ia.puede_ver(usuario)


def vista_mis_posts(usuario, filtro='todos', ver_costos=False, pagina=1, marca_id='', buscar=''):
    """Mis posts: todo lo hecho con IA (borradores sin enviar y piezas) con píldoras por estado y su número, y las
    tarjetas de la página pedida del filtro elegido (`?vista=posts&filtro=...&page=N`, de a `LIMITE_MIS_POSTS`):
    primero los borradores y después las piezas. Los números salen de dos COUNT (los borradores y las piezas por
    estado) y solo se leen las filas de la página. Con `ver_costos` (solo el superusuario), cada tarjeta de la página
    lleva su costo de IA (`costo`, una sola consulta)."""
    from urllib.parse import urlencode
    from django.db.models import Count
    from core.funciones import paginador
    from crm import marcas
    filtro = filtro if filtro in dict(FILTROS_POSTS) else 'todos'
    perfil = marcas.marca_activa(usuario)[0]
    lista_marcas = marcas.marcas_de(perfil) if perfil is not None else []
    por_defecto = next((m for m in lista_marcas if m.por_defecto), None)
    marca = marcas.marca_del_cliente(perfil, marca_id) if marca_id and perfil is not None else None
    buscar = ' '.join(str(buscar or '').split())[:80]
    cuentas = {clave: 0 for clave, _n in FILTROS_POSTS}
    cuentas['borradores'] = funciones_borradores_ia.cuantos(usuario, marca, buscar)
    for fila in _piezas_ia(usuario, 'todos', marca, buscar).order_by().values('estado').annotate(n=Count('id', distinct=True)):
        cuentas[FILTRO_DE_ESTADO.get(fila['estado'], 'revisar')] += fila['n']
    cuentas['todos'] = sum(n for clave, n in cuentas.items() if clave != 'todos')
    extra = urlencode({k: v for k, v in (('marca_posts', marca.pk if marca else ''), ('q', buscar)) if v})
    extra = f'&{extra}' if extra else ''
    url_vars = '&vista=posts' + ('' if filtro == 'todos' else f'&filtro={filtro}') + extra
    hoja = paginador(None, range(cuentas[filtro]), LIMITE_MIS_POSTS, {}, url_vars, pagina=pagina or 1)
    inicio = (hoja['page'].number - 1) * LIMITE_MIS_POSTS if cuentas[filtro] else 0
    fin = min(inicio + LIMITE_MIS_POSTS, cuentas[filtro])
    de_borradores = cuentas['borradores'] if filtro in ('todos', 'borradores') else 0
    tarjetas = []
    if inicio < de_borradores:
        tarjetas = [{**b, 'filtro': 'borradores', 'estado': ESTADO_BORRADOR_IA, 'borrador': True, 'imagen': b['miniatura']}
                    for b in funciones_borradores_ia.lista(usuario, inicio, min(fin, de_borradores), marca, buscar)]
    if filtro != 'borradores' and fin > de_borradores:
        tarjetas += mis_posts(usuario, max(0, inicio - de_borradores), fin - de_borradores, filtro, marca, buscar)
    for tarjeta in tarjetas:
        tarjeta['marca'] = tarjeta.get('marca') or por_defecto
    if ver_costos:
        from . import consumos_crear_ia
        costos = consumos_crear_ia.totales({(t.get('borrador', False), t['id']): t.get('consumos') for t in tarjetas})
        for tarjeta in tarjetas:
            tarjeta['costo'] = costos[(tarjeta.get('borrador', False), tarjeta['id'])]
    hoja['listado'] = tarjetas
    if tarjetas:
        hoja['page'].object_list = tarjetas
    return {'filtro': filtro, 'total': cuentas['todos'],
            'filtros': [{'clave': c, 'nombre': n, 'total': cuentas[c], 'activo': c == filtro,
                         'url': f'{URL_CREAR}?vista=posts' + ('' if c == 'todos' else f'&filtro={c}') + extra}
                        for c, n in FILTROS_POSTS],
            'tarjetas': tarjetas, 'paginacion': hoja, 'marcas': lista_marcas if len(lista_marcas) > 1 else [],
            'marca': marca, 'buscar': buscar}


def exigir_cuenta_por_formatos(usuario, cuentas, formatos_crudo, pieza=None):
    """Una red con formatos marcados y sin ninguna de sus cuentas elegidas no puede salir: avisa cuál marcar."""
    por_red = {}
    for cuenta in planificador.cuentas_para(usuario, pieza):
        por_red.setdefault(PROVEEDOR_RED.get(cuenta.proveedor), set()).add(str(cuenta.pk))
    elegidas = {str(c) for c in cuentas}
    for red, formatos in _leer_json(formatos_crudo, {}).items():
        if formatos and red in por_red and not por_red[red] & elegidas:
            raise ValueError(TEXTO_FALTA_CUENTA.format(red=NOMBRE_RED.get(red, str(red).title())))


def publicar_ahora(usuario, pieza, ahora):
    """«Publicar ahora»: si quien envía puede aprobar la pieza y sus hermanas, quedan aprobadas con la hora actual y el
    publicador sale en seguida (`planificador.cambiar_hora(ya=True)`, el mismo camino del Planificador); devuelve True.
    Si no puede aprobar, quedan «Por aprobar» con la hora más cercana permitida y devuelve False."""
    from django.db import transaction
    piezas = [pieza] + planificador.hermanas_de(pieza)
    if not all(planificador.puede_aprobar(usuario, p) for p in piezas):
        return False
    for una in piezas:
        planificador.cambiar_hora(usuario, una.pk, '', ahora=ahora, ya=True)
    from .planificador_publicar import lanzar_publicacion
    transaction.on_commit(lanzar_publicacion)
    return True


def textos_post(post):
    """Idea, copy, hashtags y copy de cada red tal como los escribió la persona, para volver a abrir la pieza igual."""
    copias = {str(red)[:20]: str(texto or '')[:5000] for red, texto in _leer_json(post.get('textos_red'), {}).items()
              if isinstance(red, str)}
    return {'idea': str(post.get('idea') or '')[:MAX_IDEA_GUARDADA], 'copy': str(post.get('copy') or '')[:5000],
            'hashtags': str(post.get('hashtags') or '')[:1000], 'textos_red': copias}


def guardar_consumos(usuario, pieza, post):
    """Une a `datos_ia['consumos']` de la pieza los consumos de IA del borrador enviado y los que mandó la pantalla
    (validados contra la tabla: el costo nunca viene del navegador). Ver `consumos_crear_ia`."""
    from . import consumos_crear_ia
    from .models import PublicacionProgramada
    borrador = funciones_borradores_ia.buscar(usuario, post.get('borrador')) if post.get('borrador') else None
    datos_ia = dict(PublicacionProgramada.objects.filter(pk=pieza.pk).values_list('datos_ia', flat=True).first() or {})
    datos_ia['consumos'] = consumos_crear_ia.unir(datos_ia.get('consumos'),
                                                  (borrador.datos or {}).get('consumos') if borrador else [],
                                                  consumos_crear_ia.validos(usuario, post.get('consumos')))
    PublicacionProgramada.objects.filter(pk=pieza.pk).update(datos_ia=datos_ia)
    pieza.datos_ia = datos_ia


def guardar_textos_post(pieza, post):
    """Guarda `textos_post` en `datos_ia['crear']` de la pieza (y de nada más): lo lee `reabrir`."""
    from .models import PublicacionProgramada
    datos_ia = dict(PublicacionProgramada.objects.filter(pk=pieza.pk).values_list('datos_ia', flat=True).first() or {})
    datos_ia['crear'] = textos_post(post)
    PublicacionProgramada.objects.filter(pk=pieza.pk).update(datos_ia=datos_ia)
    pieza.datos_ia = datos_ia


def _textos_al_reabrir(pieza):
    """Idea, copy, hashtags y copy por red de una pieza: los guardados al enviar o, en piezas enviadas antes de
    guardarlos, los de su borrador. Sin ninguno, el copy es el texto de la pieza."""
    guardados = (pieza.datos_ia or {}).get('crear')
    if not isinstance(guardados, dict):
        from . import funciones_borradores_ia
        guardados = funciones_borradores_ia.datos_de_pieza(pieza) or {}
    copias = guardados.get('textos_red') if isinstance(guardados.get('textos_red'), dict) else {}
    return {'idea': str(guardados.get('idea') or ''), 'copy': str(guardados.get('copy') or ''),
            'hashtags': str(guardados.get('hashtags') or ''), 'textos_red': copias}


def reabrir(usuario, pieza):
    """Lo guardado de una pieza para volver a abrir el editor con todo puesto, o None si no se puede editar aquí."""
    from django.core.files.storage import default_storage
    guardado = crear_con_ia.arte_para_reabrir(pieza)
    if guardado is None or pieza.estado not in planificador.EDITABLES:
        return None
    arte = (pieza.datos_ia or {}).get('arte') or {}
    video = str(arte.get('video_base') or '')
    iniciales = planificador.datos_iniciales(pieza)
    return {'pieza': pieza.pk, 'tipo': crear_con_ia._tipo_pasos(pieza.tipo), 'datos_arte': guardado['datos_arte'],
            'diseno': guardado['diseno'], 'formatos_red': guardado['formatos_red'], 'texto': pieza.texto or '',
            'titulo': pieza.titulo, 'cuentas': [int(c) for c in iniciales.get('cuentas') or []],
            'fecha': pieza.programada_para.strftime(planificador.FORMATO_FECHA) if pieza.programada_para else '',
            'video_url': default_storage.url(video) if video.startswith(crear_con_ia.DIR_VIDEOS_BASE + '/') else '',
            'hasta': str(arte.get('hasta') or ''), 'imagen': pieza.imagen.url if pieza.imagen else '',
            'tiktok_modo': iniciales.get('tiktok_modo') or 'directo',
            'tiktok_privacidad': iniciales.get('tiktok_privacidad') or '',
            'video_ia': cambio_video_ia.de_pieza(usuario, pieza.pk), **_textos_al_reabrir(pieza)}


def resumen_marca(usuario):
    """Lo que la IA toma de Mi marca para crear: nombre, a qué se dedica, logo, colores, letra, tono, hashtags, cierre y
    cuántos productos y servicios hay. None si la persona no tiene marca."""
    from crm import marcas
    from crm import funciones_marca
    try:
        perfil, _rol = marcas.marca_activa(usuario)
        if perfil is None:
            return None
        datos = funciones_marca.datos_pantalla(perfil, usuario)
    except Exception:
        return None
    colores = datos['colores']
    marca = marcas.marca_de(perfil)
    return {
        'nombre': marca.nombre, 'descripcion': marca.descripcion,
        'logo_url': datos['logo_url'],
        'colores': [c for c in (colores['principal'], colores['secundario'], colores['acento'], *colores['apoyo_extra']) if c],
        'letra': marca.get_tipografia_display() if marca.tipografia else '', 'letra_clave': marca.tipografia,
        'tono': datos['voz']['tono'], 'hashtags': datos['voz']['hashtags'], 'cierre': datos['voz']['cierre'],
        'productos': perfil.get_productos().count(), 'servicios': perfil.get_servicios().count(),
    }


def elegir_marca(usuario):
    """Lo que pinta el selector de marca e idioma de Generar con IA y los textos de la marca para el arte. `url` es la
    dirección a la que van todos los pedidos de la pantalla, con la marca actual (`?marca=`)."""
    from crm import marcas
    perfil = marcas.marca_activa(usuario)[0]
    actual = marcas.marca_de(perfil) if perfil is not None else None
    if actual is None:
        return {'url': URL_CREAR, 'actual': None, 'marcas': [], 'idiomas': marcas.IDIOMAS, 'idioma': '', 'textos': '[]'}
    from crm import equipos_marca as eq
    voz = eq.marca_equipo_de(perfil, actual)
    idioma = marcas.idioma_elegido() or getattr(voz, 'idioma', '') or 'Español'
    return {'url': f'{URL_CREAR}?marca={actual.pk}', 'actual': actual, 'marcas': marcas.marcas_de(perfil),
            'idiomas': marcas.IDIOMAS if idioma in marcas.IDIOMAS else (idioma, *marcas.IDIOMAS), 'idioma': idioma,
            'textos': json.dumps(marcas.textos_de_la_marca(actual), ensure_ascii=False)}


def letra_de_marca(marca_ia):
    """La letra con la que arranca el arte: la de Mi marca si el compositor la conoce; si no, la primera de la lista."""
    clave = (marca_ia or {}).get('letra_clave')
    return clave if clave in arte_compositor.LETRAS else next(iter(arte_compositor.LETRAS))


def fecha_del_dia(dia, inicial):
    """El día que eligió en el calendario («Sugerir con IA», `?dia=2026-12-12`) a la hora fija `HORA_DIA_ELEGIDO`;
    hoy, un día pasado o un valor raro dejan `inicial` (ahora + 5 min)."""
    try:
        elegido = datetime.strptime(str(dia or ''), '%Y-%m-%d').replace(hour=HORA_DIA_ELEGIDO)
    except ValueError:
        return inicial
    return elegido if elegido.date() > inicial.date() else inicial


def contexto(usuario, admin, ahora, pieza=None, borrador=None, filtro='todos', dia='', pagina=1, marca_posts='', buscar=''):
    """Todo lo que pinta la pantalla: opciones de cada paso, estado de los proveedores, cuentas por red, Mis posts y, si
    se reabre una pieza, lo guardado."""
    from crm import claves_defecto
    aviso_texto = crear_con_ia.aviso_texto(usuario, admin)
    aviso_imagen = crear_con_ia.aviso_imagen(usuario, admin)
    texto_ok, texto_estado = _estado_proveedor(claves_defecto.GENERAL, aviso_texto)
    imagen_ok, imagen_estado = _estado_proveedor(claves_defecto.IMAGENES, aviso_imagen)
    abierta = reabrir(usuario, pieza) if pieza is not None else None
    inicial = (ahora + timedelta(minutes=MINUTOS_FECHA_INICIAL + 1)).replace(second=0, microsecond=0)
    inicial = fecha_del_dia(dia, inicial)
    rutas = bandeja.rutas_del_usuario(usuario)
    formatos = {tipo: crear_con_ia.opciones_formatos(tipo, list(redes)) for tipo, redes in crear_con_ia.FORMATOS_RED.items()}
    marca_ia = resumen_marca(usuario)
    elegir = elegir_marca(usuario)
    return {
        'url_crear': elegir['url'], 'url_planificador': URL_PLANIFICADOR, 'elegir_marca': elegir,
        'url_mi_marca': URL_MI_MARCA if bandeja.puede_abrir(rutas, URL_MI_MARCA) else '',
        'tipos': [{'valor': v, 'nombre': n, 'icono': i, 'texto': t, 'medida': m, 'activo': a} for v, n, i, t, m, a in TIPOS],
        'ideas': IDEAS,
        'estilos': [{'valor': v, 'nombre': n} for v, (n, _d) in crear_con_ia.ESTILOS.items()],
        'montaje': {'valor': crear_con_ia.ESTILO_MONTAJE[0], 'nombre': crear_con_ia.ESTILO_MONTAJE[1],
                    'nota': crear_con_ia.ESTILO_MONTAJE[2]},
        'posiciones': [{'valor': v, 'nombre': n, 'uso': crear_con_ia.USO_POSICION.get(v, 0)}
                       for v, (n, _z) in crear_con_ia.POSICIONES.items()],
        'posiciones_historia': ' '.join(crear_con_ia.POSICIONES_HISTORIA),
        'logos': list(arte_compositor.LOGOS.items()), 'fondos': list(arte_compositor.FONDOS.items()),
        'placas': list(arte_compositor.PLACAS.items()), 'sombras': list(arte_compositor.SOMBRAS.items()),
        'libre_defecto': json.dumps(arte_compositor.LIBRE_DEFECTO),
        'letras': [(k, v['nombre']) for k, v in arte_compositor.LETRAS.items()],
        'colores': crear_con_ia.colores_para_pantalla(usuario),
        'colores_elemento': crear_con_ia.colores_elemento(usuario),
        'formatos': json.dumps(formatos),
        'descarga_lista': json.dumps(crear_ia_descargas.lista_de_todos_los_tipos()),
        'formatos_video': [(clave, datos['nombre']) for clave, datos in crear_ia_descargas.FORMATOS_VIDEO.items()],
        'video_formato': arte_compositor.FORMATOS['tiktok'],
        'cuentas_red': cuentas_por_red(usuario, pieza, (abierta or {}).get('cuentas') or ()),
        'texto_ok': texto_ok, 'texto_estado': texto_estado, 'imagen_ok': imagen_ok, 'imagen_estado': imagen_estado,
        'aviso_texto': aviso_texto, 'aviso_imagen': aviso_imagen,
        'pasara': crear_con_ia.TEXTO_PASARA_VARIANTES, 'maximo_variantes': crear_con_ia.MAX_VARIANTES,
        'pasara_cambio_imagen': crear_con_ia.texto_pasara_cambio_imagen(), 'pedidos_texto': PEDIDOS_TEXTO,
        'pedidos_imagen': PEDIDOS_IMAGEN, 'pedidos_video': cambio_video_ia.PEDIDOS,
        'pasara_cambio_video': cambio_video_ia.texto_pasara(admin),
        'gancho_opciones': TEXTO_GANCHO,
        'posts': vista_mis_posts(usuario, filtro, _ve_costos(usuario), pagina, marca_posts, buscar), 'marca_ia': marca_ia,
        'letra_marca': letra_de_marca(marca_ia),
        'borrador_json': json.dumps(funciones_borradores_ia.para_reabrir(usuario, borrador) if borrador is not None
                                    and pieza is None else {}, default=str),
        'abierta': abierta, 'abierta_json': json.dumps(abierta or {}, default=str),
        'fecha_inicial': (abierta or {}).get('fecha') or inicial.strftime(planificador.FORMATO_FECHA),
        'hora_minima': (ahora + timedelta(minutes=2)).strftime(planificador.FORMATO_FECHA),
    }


def _errores(form):
    """Los errores del formulario de la pieza en una sola frase para la persona."""
    partes = []
    for campo, errores in form.errors.items():
        nombre = '' if campo == '__all__' else str(form.fields[campo].label) if campo in form.fields else campo
        partes.extend(f'{nombre}: {e}' if nombre else str(e) for e in errores)
    return ' '.join(partes) or 'Revisa los datos de la pieza.'


def _leer_json(crudo, defecto):
    try:
        datos = json.loads(crudo or '')
    except (TypeError, ValueError):
        return defecto
    return datos if isinstance(datos, type(defecto)) else defecto


def _hasta(valor):
    return int(valor) if str(valor or '') in {v for v, _n in TEXTO_GANCHO if v} else None


def enviar(usuario, post, pieza, ahora):
    """Paso final «Enviar a publicación»: compone el arte a escala completa sobre la imagen elegida (o el cuadro del
    video), arma la pieza como si se hubiera subido a mano y la guarda en borrador («Por aprobar»), con los datos del
    arte para reabrirla, el arte y el copy de cada red y las piezas hermanas de otros formatos. Historia con video
    (`medio=video`) arma el MP4 9:16 como el tipo Video (`video_subido`, con la música si la hay) y sigue siendo
    historia; no lleva arte por red ni piezas hermanas. Devuelve (pieza, redes adaptadas). Lanza `ValueError` con lo
    que hay que corregir; `SinPermiso` si no puede tocar la pieza."""
    if pieza is not None:
        planificador.exigir_tocar(usuario, pieza)
    tipo = crear_con_ia._tipo_pasos(post.get('tipo'))
    token = post.get('imagen_ia') or ''
    base = crear_con_ia.imagen_pendiente(usuario, token) if token else None
    if token and base is None:
        raise ValueError(crear_con_ia.TEXTO_IMAGEN_VENCIDA)
    if base is None and pieza is not None:
        base = crear_con_ia.base_de_pieza(pieza)
    if base is None:
        raise ValueError(crear_con_ia.TEXTO_SIN_BASE)
    textos_crudos = _leer_json(post.get('datos_arte'), {})
    textos = crear_con_ia.textos_arte(textos_crudos)
    diseno = crear_con_ia.diseno_arte(post.get('arte_diseno'))
    cuentas = [c for c in post.getlist('cuentas') if str(c).isdigit()]
    if not cuentas:
        raise ValueError(TEXTO_SIN_CUENTAS)
    exigir_cuenta_por_formatos(usuario, cuentas, post.get('formatos_red'), pieza)
    pauta_publicacion.revisar_eleccion(usuario, post.get('pauta'), tipo, cuentas)
    try:
        jpeg, _info = crear_con_ia.componer_arte(usuario, base, textos, diseno, tipo)
    except crear_con_ia.ErrorIA as ex:
        raise ValueError(str(ex)) from None
    datos = QueryDict(mutable=True)
    programada = post.get('programada_para') or ''
    if post.get('publicar_ahora') == '1':
        programada = (ahora + timedelta(minutes=planificador.MARGEN_APROBAR_MINUTOS + 1)).strftime(planificador.FORMATO_FECHA)
    datos.update({'titulo': (post.get('titulo') or textos['titulo'] or TEXTO_SIN_IDEA_TITULO)[:120],
                  'texto': (post.get('texto') or '')[:planificador.LIMITE_TEXTO], 'tipo': tipo,
                  'programada_para': programada})
    datos.setlist('cuentas', cuentas)
    for campo in ('tiktok_modo', 'tiktok_privacidad', 'tiktok_comentarios', 'yt_titulo', 'yt_privacidad',
                  'yt_para_ninos', 'yt_sintetico', 'yt_promocion'):
        if post.get(campo):
            datos[campo] = post.get(campo)
    datos, archivos = crear_con_ia.con_imagen(datos, MultiValueDict(), jpeg, pieza)
    arte_previo = ((pieza.datos_ia or {}).get('arte') or {}) if pieza is not None else {}
    video_base, hasta = '', _hasta(post.get('hasta'))
    historia_video = tipo == 'historia' and post.get('medio') == 'video'
    if tipo == 'video' or historia_video:
        video_base = (crear_con_ia.video_de_variante(usuario, token) if token else '') or str(arte_previo.get('video_base') or '')
        if not video_base and not (pieza is not None and pieza.video_subido):
            raise ValueError('Sube tu video para armar la pieza.')
        if video_base:
            from . import musica_crear_ia
            try:
                mp4 = crear_con_ia.video_final(usuario, video_base, base, textos, diseno, tipo, hasta=hasta)
                if post.get('musica'):
                    mp4 = musica_crear_ia.mezclar(usuario, mp4, post.get('musica'))
            except crear_con_ia.ErrorIA as ex:
                raise ValueError(str(ex)) from None
            archivos['video_subido'] = SimpleUploadedFile('video.mp4', mp4, content_type='video/mp4')
    form = planificador.PiezaForm(datos, archivos, usuario=usuario, pieza=pieza, ahora=ahora)
    if not form.is_valid():
        raise ValueError(_errores(form))
    textos_red = {}
    for red, texto_red in _leer_json(post.get('textos_red'), {}).items():
        texto_red = str(texto_red or '').strip()[:5000]
        if texto_red and texto_red != (form.cleaned_data.get('texto') or '').strip():
            try:
                planificador.validar_texto_red(str(red), texto_red, tipo)
            except CambioNoPermitido as ex:
                raise ValueError(f'{NOMBRE_RED.get(str(red), red)}: {ex}') from None
            textos_red[str(red)] = texto_red
    arte = {**crear_con_ia.datos_arte(json.dumps(textos_crudos)), 'diseno': diseno,
            'base': crear_con_ia.guardar_base_de_pieza(base) if token else arte_previo.get('base', '')}
    if video_base:
        arte['video_base'] = video_base
        if post.get('musica'):
            from . import musica_crear_ia
            arte['musica'] = musica_crear_ia.para_arte(usuario, post.get('musica'))
    if hasta:
        arte['hasta'] = hasta
    guardada = planificador.guardar(form, usuario, pieza, arte=arte, con_ia=True)
    horizontales = crear_con_ia.bases_horizontales(usuario, post.get('horizontales'))
    if historia_video:
        planificador.guardar_arte_por_red(usuario, guardada, {}, textos_red)
        elegidos = {}
    else:
        elegidos = crear_con_ia.guardar_redes_del_arte(usuario, guardada, base, diseno, json.dumps(textos_crudos),
                                                       post.get('formatos_red'), textos_red, horizontales)
    guardar_textos_post(guardada, post)
    guardar_consumos(usuario, guardada, post)
    pauta_publicacion.guardar_eleccion(usuario, guardada, post.get('pauta'))
    if token:
        crear_con_ia.olvidar_imagen(usuario, token)
    for token_horizontal in _leer_json(post.get('horizontales'), {}).values():
        if isinstance(token_horizontal, str) and token_horizontal != token:
            crear_con_ia.olvidar_imagen(usuario, token_horizontal)
    return guardada, elegidos
