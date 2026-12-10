"""Calendario por semana o mes con tarjetas compactas, el mismo que la maqueta del Planificador del landing
(`templates/public/landing/_demo_planificador.html`): una columna por día, tarjetas con los íconos de las redes, la
hora en mono, el título y una píldora de estado. Lo usan el Planificador (`pestana=plan`, piezas por publicar) y el
Calendario de publicaciones (`/publicaciones/calendario/`, lo que ya salió en las redes). Aquí solo se arman los días
y las tarjetas; cada pantalla entrega sus datos. Plantillas: `templates/whatsapp/calendario/`. Ver
.ai/docs/planificador_contenido.md § Calendario por semana y .ai/docs/calendario_publicaciones.md.
"""
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from urllib.parse import urlencode

from seguridad.redes import POR_CLAVE

DIAS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
DIAS_CORTOS = ('Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom')
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre')
ANIOS = (2000, 2100)
HORA_NUEVA = 10
# Píldora de estado de una pieza del Planificador: (texto, color). Los colores son los de la maqueta.
ESTADOS_PIEZA = {
    'ia': ('Borrador IA', 'turquesa'),
    'borrador': ('Por aprobar', 'ambar'),
    'vencida': ('Hora vencida', 'rojo'),
    'programada': ('Programada', 'verde'),
    'publicando': ('Publicando', 'azul'),
    'publicada': ('Publicada', 'navy'),
    'error': ('Con error', 'rojo'),
}
URL_PUBLICADO = '/publicaciones/calendario/'
TEXTO_IA = 'Se quedan como borrador hasta que alguien las apruebe: nada se publica sin aprobación.'


def red(clave):
    """Ícono y nombre de una red, de la lista única `seguridad/redes.py`."""
    datos = POR_CLAVE.get(clave) or {}
    return SimpleNamespace(clave=clave, nombre=datos.get('nombre', clave.capitalize()),
                           icono=datos.get('icono', 'fa fa-globe'))


def lunes_de(texto, hoy):
    """Lunes de la semana pedida (AAAA-MM-DD); si no se entiende, el de esta semana."""
    try:
        dia = datetime.strptime(str(texto or ''), '%Y-%m-%d').date()
    except ValueError:
        dia = hoy
    if not ANIOS[0] <= dia.year <= ANIOS[1]:
        dia = hoy
    return dia - timedelta(days=dia.weekday())


def primero_de(texto, hoy):
    """Primer día del mes pedido (AAAA-MM); si no se entiende, el de este mes."""
    try:
        anio, mes = (int(parte) for parte in str(texto or '').split('-'))
        if ANIOS[0] <= anio <= ANIOS[1]:
            return date(anio, mes, 1)
    except (TypeError, ValueError):
        pass
    return hoy.replace(day=1)


def titulo_semana(lunes):
    domingo = lunes + timedelta(days=6)
    if lunes.month == domingo.month:
        return f'{lunes.day} al {domingo.day} de {MESES[domingo.month - 1]}'
    return f'{lunes.day} de {MESES[lunes.month - 1]} al {domingo.day} de {MESES[domingo.month - 1]}'


def rango(vista, texto, hoy):
    """Días que se pintan, clave y valor de la URL, anterior, siguiente y título. `vista` es 'semana' o 'mes'."""
    if vista == 'mes':
        primero = primero_de(texto, hoy)
        ultimo = (primero.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        inicio = primero - timedelta(days=primero.weekday())
        dias = [inicio + timedelta(days=i) for i in range(((ultimo - inicio).days // 7 + 1) * 7)]
        return SimpleNamespace(dias=dias, clave='mes', valor=f'{primero:%Y-%m}', mes=primero.month,
                               anterior=f'{primero - timedelta(days=1):%Y-%m}', siguiente=f'{ultimo + timedelta(days=1):%Y-%m}',
                               titulo=f'{MESES[primero.month - 1].capitalize()} de {primero.year}')
    lunes = lunes_de(texto, hoy)
    return SimpleNamespace(dias=[lunes + timedelta(days=i) for i in range(7)], clave='semana', valor=f'{lunes:%Y-%m-%d}',
                           mes=None, anterior=f'{lunes - timedelta(days=7):%Y-%m-%d}',
                           siguiente=f'{lunes + timedelta(days=7):%Y-%m-%d}', titulo=titulo_semana(lunes))


def limites(dias):
    """Inicio del primer día y del día siguiente al último, para filtrar por fecha y hora."""
    return datetime.combine(dias[0], time.min), datetime.combine(dias[-1] + timedelta(days=1), time.min)


VISIBLES_MES = 3
VISIBLES_SEMANA = 6


def armar_dias(dias, tarjetas, hoy, mes=None, url_nueva=None, url_ia=None):
    """Días con sus tarjetas ordenadas por hora (las sin hora al final). `url_nueva(fecha)` da el enlace del "+" y
    `url_ia(fecha)` el de "Sugerir con IA"; los dos solo desde hoy. `visibles` son las primeras (3 en el mes, 6 en la
    semana) y `resto` va en el desplegable «+N más», para que un día cargado no estire el calendario."""
    por_dia = {}
    for tarjeta in tarjetas:
        por_dia.setdefault(tarjeta.fecha, []).append(tarjeta)
    salida = []
    for dia in dias:
        propias = sorted(por_dia.get(dia, []), key=lambda t: (t.hora == '', t.hora, t.titulo))
        salida.append(SimpleNamespace(
            fecha=dia, numero=dia.day, nombre=DIAS_CORTOS[dia.weekday()], hoy=dia == hoy, pasado=dia < hoy,
            fin_de_semana=dia.weekday() >= 5, del_mes=mes is None or dia.month == mes,
            titulo=f'{DIAS[dia.weekday()].capitalize()} {dia.day} de {MESES[dia.month - 1]}',
            tarjetas=propias, url_nueva=url_nueva(dia) if url_nueva and dia >= hoy else '',
            visibles=propias[:VISIBLES_MES if mes is not None else VISIBLES_SEMANA],
            resto=propias[VISIBLES_MES if mes is not None else VISIBLES_SEMANA:],
            url_ia=url_ia(dia) if url_ia and dia >= hoy else ''))
    return salida


def semanas(dias):
    return [dias[i:i + 7] for i in range(0, len(dias), 7)]


def fecha_nueva(texto, inicial, ahora):
    """Fecha y hora inicial de una pieza nueva pedida para un día (`?fecha=AAAA-MM-DD`): ese día a las 10:00; si es
    hoy y ya pasó esa hora, la próxima hora en punto. Un día pasado o mal escrito deja `inicial`."""
    try:
        dia = datetime.strptime(str(texto or ''), '%Y-%m-%d').date()
    except ValueError:
        return inicial
    if not ANIOS[0] <= dia.year <= ANIOS[1] or dia < ahora.date():
        return inicial
    momento = datetime.combine(dia, time(HORA_NUEVA))
    if getattr(ahora, 'tzinfo', None) is not None:
        momento = momento.replace(tzinfo=ahora.tzinfo)
    if momento <= ahora:
        momento = ahora.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    return momento


def estado_pieza(p):
    """Clave de la píldora de una pieza ya presentada por el Planificador."""
    if p.estado == 'borrador' and p.vencida:
        return 'vencida'
    if p.estado == 'borrador' and p.ia:
        return 'ia'
    return p.estado if p.estado in ESTADOS_PIEZA else 'borrador'


def de_pieza(p, url):
    """Tarjeta de una pieza del Planificador (salida de `view_planificador.presentar`)."""
    clave = estado_pieza(p)
    texto, color = ESTADOS_PIEZA[clave]
    return SimpleNamespace(
        fecha=p.fecha, hora=p.hora, fecha_texto='', titulo=p.titulo, url=url, miniatura=p.imagen, redes=[red(r) for r in p.redes],
        estado=SimpleNamespace(clave=clave, texto=texto, color=color), ia=clave == 'ia', ok=clave == 'programada',
        aviso=(getattr(p, 'parcial', '') if p.estado != 'publicada' else '') or p.motivo_corto, activa=p.activa, cifras=[], insignia='',
        externo=False, ventana=None, tipo=p.tipo_nombre)


def del_planificador(piezas, vista, rango_cal, hoy, qs_filtros, url_revisar, con_ia=True):
    """Lo que pinta el calendario del Planificador: días con tarjetas, enlaces de navegación y la franja de la IA
    (solo si en el rango hay borradores de la IA sin aprobar)."""
    extra = f'&{qs_filtros}' if qs_filtros else ''
    base = urlencode({'pestana': 'plan', 'vista': vista, rango_cal.clave: rango_cal.valor})
    tarjetas = [de_pieza(p, f'?{base}{extra}&pieza={p.id}') for p in piezas]

    def url_nueva(dia):
        return f'?{base}{extra}&nueva=1&fecha={dia:%Y-%m-%d}'

    def url_ia(dia):
        return f'/publicaciones/generar-con-ia/?dia={dia:%Y-%m-%d}'

    dias = armar_dias(rango_cal.dias, tarjetas, hoy, rango_cal.mes, url_nueva, url_ia if con_ia else None)
    propuestas = [t for t in tarjetas if t.ia]
    dias_ia = sorted({t.fecha for t in propuestas})
    return SimpleNamespace(
        vista=vista, dias=dias, semanas=semanas(dias), titulo=rango_cal.titulo, vacio=not tarjetas,
        anterior=f'?{urlencode({"pestana": "plan", "vista": vista, rango_cal.clave: rango_cal.anterior})}{extra}',
        siguiente=f'?{urlencode({"pestana": "plan", "vista": vista, rango_cal.clave: rango_cal.siguiente})}{extra}',
        hoy=f'?{urlencode({"pestana": "plan", "vista": vista})}{extra}',
        en_hoy=hoy in rango_cal.dias if vista == 'semana' else rango_cal.valor == f'{hoy:%Y-%m}',
        url_semana=f'?pestana=plan&vista=semana{extra}', url_mes=f'?pestana=plan&vista=mes{extra}',
        texto_vacio='Sin piezas', texto_vacio_rango='No hay piezas en este mes.',
        url_publicado=f'{URL_PUBLICADO}?{urlencode({"vista": vista, rango_cal.clave: rango_cal.valor})}',
        nombres=DIAS_CORTOS, propuestas=len(propuestas),
        dia_propuestas=(f'el {DIAS[dias_ia[0].weekday()]}' if len(dias_ia) == 1 else
                        ('esta semana' if vista == 'semana' else 'este mes')),
        texto_ia=TEXTO_IA, url_revisar=url_revisar)
