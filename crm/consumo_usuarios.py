"""Consumo de IA por usuario, para la pestaña «Consumo por usuario» del Centro de IA (solo Administrador).

Quién gastó (`ConsumoTokenIA.usuario`), desde qué ventana, en qué acción, con qué modelo y cuánto. El costo es el
congelado al guardar (`costo_usd`); las filas viejas sin él se calculan con `crm/costos_ia.py` y salen como
«estimado». Usuario vacío con acción = tarea del sistema («Sistema»); usuario y acción vacíos = fila anterior a la
trazabilidad («Sin dato»). Nunca se leen los textos del prompt ni de la respuesta.
Consultas fijas por pantalla: agregado por usuario y modelo, usuarios del período, marcas, total y página del detalle.
Documentación: .ai/docs/centro_ia_uso_alertas.md.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.core.paginator import Paginator
from django.db.models import BooleanField, Count, ExpressionWrapper, Q, Sum
from django.db.models.functions import ExtractHour

from crm import costos_ia

PERIODOS = (('hoy', 'Hoy'), ('ayer', 'Ayer'), ('7', '7 días'), ('30', '30 días'), ('mes', 'Este mes'),
            ('mes_anterior', 'Mes anterior'), ('rango', 'Rango'))
MAX_DIAS_RANGO = 366
PERIODO_POR_DEFECTO = 'hoy'
REFRESCO_SEG = 15
NIVELES_BARRA = 20
POR_PAGINA = 50
MAX_CSV = 50_000
LIMITE_OPCIONES = 300
SISTEMA = 'sistema'
SIN_DATO = 'sin_dato'
ACCIONES_EXTRA = (('generar_imagen', 'Generar imagen'), ('editar_imagen', 'Editar imagen'),
                  ('generar_video', 'Generar video'))
CAMPOS_DETALLE = ('id', 'fecha', 'ventana', 'accion', 'origen', 'modelo', 'tokens_entrada', 'tokens_salida', 'unidad',
                  'unidades', 'costo_usd', 'usuario_id', 'usuario__first_name', 'usuario__last_name',
                  'usuario__username', 'perfil__nombre_empresa')


def _fecha(valor, defecto):
    try:
        return date.fromisoformat((valor or '').strip())
    except ValueError:
        return defecto


def _id(valor):
    texto = (valor or '').strip()
    return int(texto) if texto.isascii() and texto.isdigit() and len(texto) <= 18 else None


def _rango(periodo, hoy, datos):
    if periodo == 'ayer':
        return hoy - timedelta(days=1), hoy - timedelta(days=1)
    if periodo in ('7', '30'):
        return hoy - timedelta(days=int(periodo) - 1), hoy
    if periodo == 'mes':
        return hoy.replace(day=1), hoy
    if periodo == 'mes_anterior':
        fin = hoy.replace(day=1) - timedelta(days=1)
        return fin.replace(day=1), fin
    if periodo == 'rango':
        hasta = _fecha(datos.get('hasta'), hoy)
        desde = _fecha(datos.get('desde'), hasta)
        desde, hasta = (hasta, desde) if desde > hasta else (desde, hasta)
        return max(desde, hasta - timedelta(days=MAX_DIAS_RANGO - 1)), hasta
    return hoy, hoy


def periodo_de(datos, hoy, defecto=PERIODO_POR_DEFECTO):
    """(periodo, desde, hasta) validados de `datos`; lo comparten las pestañas «Uso y costos» y «Consumo por usuario»
    (mismos nombres en la URL: `periodo`, `desde`, `hasta`). Un rango abarca como mucho `MAX_DIAS_RANGO` días."""
    periodo = (datos.get('periodo') or '').strip()
    if periodo not in dict(PERIODOS):
        periodo = defecto
    desde, hasta = _rango(periodo, hoy, datos)
    return periodo, desde, hasta


def leer_filtros(datos, hoy=None):
    """Filtros validados de un QueryDict o dict. Lo que no es válido se ignora (o vuelve al valor por defecto).
    `hoy` es la fecha local del servidor (`TIME_ZONE`, America/Guayaquil; el proyecto no usa USE_TZ)."""
    hoy = hoy or datetime.now().date()
    periodo, desde, hasta = periodo_de(datos, hoy)
    usuario = (datos.get('usuario') or '').strip()
    if usuario not in (SISTEMA, SIN_DATO):
        usuario = _id(usuario)
    return {
        'periodo': periodo, 'hoy': hoy, 'incluye_hoy': desde <= hoy <= hasta,
        'desde': desde, 'hasta': hasta, 'marca': _id(datos.get('marca')), 'usuario': usuario or '',
        'ventana': (datos.get('ventana') or '').strip()[:200], 'accion': (datos.get('accion') or '').strip()[:60],
        'modelo': (datos.get('modelo') or '').strip()[:100], 'pagina': _id(datos.get('pagina')) or 1,
    }


def consulta(filtros, desde=None, hasta=None):
    """Consumo del rango (`desde`/`hasta` mandan sobre los del filtro) con los demás filtros aplicados."""
    from crm.models import ConsumoTokenIA
    inicio = datetime.combine(desde or filtros['desde'], datetime.min.time())
    fin = datetime.combine((hasta or filtros['hasta']) + timedelta(days=1), datetime.min.time())
    qs = ConsumoTokenIA.objects.filter(fecha__gte=inicio, fecha__lt=fin)
    if filtros['marca']:
        qs = qs.filter(perfil_id=filtros['marca'])
    usuario = filtros['usuario']
    if usuario == SISTEMA:
        qs = qs.filter(usuario__isnull=True).exclude(accion='')
    elif usuario == SIN_DATO:
        qs = qs.filter(usuario__isnull=True, accion='')
    elif usuario:
        qs = qs.filter(usuario_id=usuario)
    if filtros['ventana']:
        qs = qs.filter(ventana__icontains=filtros['ventana'])
    if filtros['accion']:
        qs = qs.filter(Q(accion=filtros['accion']) | Q(origen=filtros['accion']))
    if filtros['modelo']:
        qs = qs.filter(modelo__icontains=filtros['modelo'])
    return qs


def _nombre(nombre, apellido, usuario):
    return f'{nombre or ""} {apellido or ""}'.strip() or usuario or ''


def _clave_usuario(usuario_id, antiguo):
    if usuario_id is not None:
        return usuario_id
    return SIN_DATO if antiguo else SISTEMA


def _rotulo(clave, nombre=''):
    if clave == SISTEMA:
        return 'Sistema'
    if clave == SIN_DATO:
        return 'Sin dato'
    return nombre or f'Usuario {clave}'


def _costo_fila(fila):
    """(costo, estimado) de una fila de detalle: el congelado o, si falta, el calculado ahora."""
    if fila['costo_usd'] is not None:
        return float(fila['costo_usd']), False
    return costos_ia.costo_desde_consumo(SimpleNamespace(**fila)), True


def agrupado(qs):
    """Una fila por usuario (más «Sistema» y «Sin dato») con llamadas, tokens y costo, de mayor a menor costo."""
    antiguo = ExpressionWrapper(Q(usuario__isnull=True, accion=''), output_field=BooleanField())
    sin_costo = Q(costo_usd__isnull=True)
    grupos = {}
    filas = (qs.annotate(antiguo=antiguo).values(
        'usuario_id', 'usuario__first_name', 'usuario__last_name', 'usuario__username', 'antiguo', 'modelo')
        .annotate(llamadas=Count('id'), entrada=Sum('tokens_entrada'), salida=Sum('tokens_salida'),
                  congelado=Sum('costo_usd'), sin_costo=Count('id', filter=sin_costo),
                  entrada_sin=Sum('tokens_entrada', filter=sin_costo), salida_sin=Sum('tokens_salida', filter=sin_costo))
        .order_by())
    for f in filas:
        clave = _clave_usuario(f['usuario_id'], f['antiguo'])
        g = grupos.setdefault(clave, {
            'clave': clave, 'llamadas': 0, 'entrada': 0, 'salida': 0, 'costo': 0.0, 'estimadas': 0,
            'nombre': _rotulo(clave, _nombre(f['usuario__first_name'], f['usuario__last_name'],
                                             f['usuario__username']))})
        g['llamadas'] += f['llamadas']
        g['entrada'] += int(f['entrada'] or 0)
        g['salida'] += int(f['salida'] or 0)
        g['costo'] += float(f['congelado'] or Decimal('0'))
        if f['sin_costo']:
            g['estimadas'] += f['sin_costo']
            g['costo'] += costos_ia.costo_usd(f['modelo'], f['entrada_sin'] or 0, f['salida_sin'] or 0)
    for g in grupos.values():
        g['tokens'] = g['entrada'] + g['salida']
        g['costo'] = round(g['costo'], 6)
    return sorted(grupos.values(), key=lambda g: (-g['costo'], -g['tokens'], str(g['nombre'])))


def _rotulos_accion():
    from crm.models import ConsumoTokenIA
    return dict(list(ConsumoTokenIA._meta.get_field('origen').choices) + list(ACCIONES_EXTRA))


def _detalle(fila, rotulos):
    costo, estimado = _costo_fila(fila)
    clave = _clave_usuario(fila['usuario_id'], fila['usuario_id'] is None and not fila['accion'])
    antiguo = clave == SIN_DATO
    return {
        'id': fila['id'], 'fecha': fila['fecha'], 'usuario': _rotulo(clave, _nombre(
            fila['usuario__first_name'], fila['usuario__last_name'], fila['usuario__username'])),
        'ventana': fila['ventana'] or ('Sin dato' if antiguo else 'Sin ventana (sistema)'),
        'accion': rotulos.get(fila['accion'] or fila['origen'], fila['accion'] or fila['origen'] or 'Sin dato'),
        'origen': fila['origen'],
        'modelo': fila['modelo'] or 'Sin modelo', 'marca': (fila['perfil__nombre_empresa'] or '').strip(),
        'entrada': fila['tokens_entrada'], 'salida': fila['tokens_salida'], 'unidad': fila['unidad'] or 'tokens',
        'unidades': fila['unidades'], 'costo': round(costo, 6), 'estimado': estimado,
    }


def opciones(filtros):
    """Usuarios con consumo en el período y marcas, para los selectores (dos consultas)."""
    from crm.models import ConsumoTokenIA, PerfilNegocioIA
    inicio = datetime.combine(filtros['desde'], datetime.min.time())
    fin = datetime.combine(filtros['hasta'] + timedelta(days=1), datetime.min.time())
    usuarios = [
        {'id': u['usuario_id'], 'nombre': _nombre(u['usuario__first_name'], u['usuario__last_name'],
                                                  u['usuario__username'])}
        for u in ConsumoTokenIA.objects.filter(fecha__gte=inicio, fecha__lt=fin, usuario__isnull=False)
        .values('usuario_id', 'usuario__first_name', 'usuario__last_name', 'usuario__username')
        .order_by('usuario__first_name', 'usuario__username').distinct()[:LIMITE_OPCIONES]]
    marcas = [
        {'id': m['id'], 'nombre': (m['nombre_empresa'] or '').strip() or _nombre(
            m['usuario__first_name'], m['usuario__last_name'], m['usuario__username'])}
        for m in PerfilNegocioIA.objects.values('id', 'nombre_empresa', 'usuario__first_name', 'usuario__last_name',
                                                'usuario__username').order_by('nombre_empresa', 'id')[:LIMITE_OPCIONES]]
    acciones = list(ConsumoTokenIA._meta.get_field('origen').choices) + list(ACCIONES_EXTRA)
    return {'usuarios': usuarios, 'marcas': marcas, 'acciones': acciones}


def por_hora_de_hoy(filtros):
    """Las 24 horas de hoy (desde la medianoche local) con tokens y US$, y el total del día, con los filtros que no
    son de fecha. Una consulta."""
    horas = [{'hora': h, 'llamadas': 0, 'tokens': 0, 'costo': 0.0} for h in range(24)]
    sin_costo = Q(costo_usd__isnull=True)
    filas = (consulta(filtros, filtros['hoy'], filtros['hoy']).annotate(hora=ExtractHour('fecha'))
             .values('hora', 'modelo')
             .annotate(llamadas=Count('id'), entrada=Sum('tokens_entrada'), salida=Sum('tokens_salida'),
                       congelado=Sum('costo_usd'), entrada_sin=Sum('tokens_entrada', filter=sin_costo),
                       salida_sin=Sum('tokens_salida', filter=sin_costo))
             .order_by())
    total = {'llamadas': 0, 'entrada': 0, 'salida': 0, 'tokens': 0, 'costo': 0.0}
    for f in filas:
        h = horas[int(f['hora'] or 0) % 24]
        entrada, salida = int(f['entrada'] or 0), int(f['salida'] or 0)
        costo = float(f['congelado'] or 0) + (costos_ia.costo_usd(f['modelo'], f['entrada_sin'] or 0, f['salida_sin'] or 0)
                                              if (f['entrada_sin'] or f['salida_sin']) else 0.0)
        h['llamadas'] += f['llamadas']
        h['tokens'] += entrada + salida
        h['costo'] += costo
        total['llamadas'] += f['llamadas']
        total['entrada'] += entrada
        total['salida'] += salida
        total['tokens'] += entrada + salida
        total['costo'] += costo
    maximo = max(h['tokens'] for h in horas) or 1
    for h in horas:
        h['costo'] = round(h['costo'], 6)
        h['nivel'] = 0 if not h['tokens'] else max(1, round(h['tokens'] * NIVELES_BARRA / maximo))
    total['costo'] = round(total['costo'], 6)
    return {'horas': horas, 'total': total}


def resultados(filtros):
    """Lo que se refresca en vivo: totales del rango, la franja de hoy por hora, la tabla por usuario y la página
    del detalle. Cuatro consultas (o tres si no hay llamadas en el rango)."""
    qs = consulta(filtros)
    grupos = agrupado(qs)
    total = {c: sum(g[c] for g in grupos) for c in ('llamadas', 'entrada', 'salida', 'tokens', 'costo', 'estimadas')}
    paginador = Paginator(qs.order_by('-fecha', '-id').values(*CAMPOS_DETALLE), POR_PAGINA)
    pagina = paginador.get_page(filtros['pagina'])
    rotulos = _rotulos_accion()
    return {
        'filtros': filtros, 'grupos': grupos, 'total': total, 'pagina': pagina, 'hoy': por_hora_de_hoy(filtros),
        'detalle': [_detalle(f, rotulos) for f in pagina.object_list], 'generado': datetime.now(),
        'refresco_seg': REFRESCO_SEG,
    }


def resumen(filtros):
    """Pantalla completa: los resultados más las opciones de los selectores (seis consultas)."""
    return {**resultados(filtros), **opciones(filtros), 'periodos': PERIODOS}


def filas_csv(filtros):
    """Encabezado y filas del detalle filtrado (hasta `MAX_CSV`), sin textos del prompt ni de la respuesta."""
    yield ['Fecha', 'Usuario', 'Ventana', 'Acción', 'Origen', 'Modelo', 'Marca', 'Tokens entrada', 'Tokens salida',
           'Unidad', 'Unidades', 'Costo USD', 'Costo estimado']
    rotulos = _rotulos_accion()
    for fila in consulta(filtros).order_by('-fecha', '-id').values(*CAMPOS_DETALLE)[:MAX_CSV].iterator():
        d = _detalle(fila, rotulos)
        yield [d['fecha'].strftime('%Y-%m-%d %H:%M:%S'), d['usuario'], d['ventana'], d['accion'], d['origen'],
               d['modelo'], d['marca'], d['entrada'], d['salida'], d['unidad'],
               '' if d['unidades'] is None else d['unidades'], f"{d['costo']:.6f}", 'sí' if d['estimado'] else 'no']
