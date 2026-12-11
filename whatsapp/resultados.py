"""Datos de las pantallas "Resultados por red" y "Resultados de pauta" (lotes P1d y P1e). Solo lee las tablas del
colector (`MetricaPublicacionDia`, `MetricaCuentaDia`, `MetricaAnuncioDia`), `ToqueCampana` y el pipeline: nunca
llama a una red. Diseño: staging_diseno/propuestas/reportes_y_pauta.md §5 y §6; .ai/docs/metricas_diarias.md.

Reglas que no se rompen:
- Alcance: lo dan las cuentas que recibe cada función (`permisos_sesion.sesiones_de_reportes`); nada se lee fuera de ellas.
- Lo que no se mide o falta por permiso nunca es 0: cada cifra va con un `estado` ('valor', 'no_mide', 'falta_permiso',
  'sin_datos') y la plantilla pinta el texto.
- La pauta se arma por cuenta publicitaria (`act_`): las cifras salen de `MetricaAnuncioDia`, siempre filtradas por
  las sesiones del alcance (`sesion__in`). Solo se ve una `act_` cuya dueña (la sesión con la que el colector guarda sus
  filas) está en el alcance; si la dueña es de otro cliente (un `act_` copiado), se avisa "se lee desde otra cuenta"
  sin cifras. Una `act_` configurada solo sin token da el aviso "Conecta tu cuenta publicitaria" (se lee de
  `ConfigMeta`).
- En los gráficos y promedios de pauta no entran fechas desde hoy ni días cuyo estado guardado no tiene gasto (None).
"""
import re
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Min
from django.utils import timezone

from . import metricas_diarias as md

ID_PAUTA_VALIDO = re.compile(r'act_\d+')
REDES = ('instagram', 'facebook', 'tiktok', 'youtube', 'linkedin')
NOMBRE_RED = {'instagram': 'Instagram', 'facebook': 'Facebook', 'tiktok': 'TikTok', 'youtube': 'YouTube',
              'linkedin': 'LinkedIn'}
ICONO_RED = {'instagram': 'fab fa-instagram', 'facebook': 'fab fa-facebook', 'tiktok': 'fab fa-tiktok',
             'youtube': 'fab fa-youtube', 'linkedin': 'fab fa-linkedin'}
COLOR_RED = {'instagram': '#c13584', 'facebook': '#1d4ed8', 'tiktok': '#111827', 'youtube': '#dc2626',
             'linkedin': '#0a66c2'}
RED_DE_PROVEEDOR = {'instagram': 'instagram', 'messenger': 'facebook', 'tiktok': 'tiktok', 'youtube': 'youtube',
                    'linkedin': 'linkedin'}
METRICAS = (('vistas', 'Vistas'), ('alcance', 'Alcance'), ('me_gusta', 'Me gusta'), ('comentarios', 'Comentarios'),
            ('compartidos', 'Compartidos'), ('guardados', 'Guardados'))
METRICAS_KPI = ('vistas', 'alcance', 'me_gusta', 'comentarios')
SI, PERMISO, NO = 'si', 'permiso', 'no'
CAPACIDADES = {
    'instagram': {'me_gusta': SI, 'comentarios': SI, 'compartidos': PERMISO, 'guardados': PERMISO, 'vistas': PERMISO,
                  'alcance': PERMISO},
    'facebook': {'me_gusta': SI, 'comentarios': SI, 'compartidos': SI, 'guardados': NO, 'vistas': PERMISO,
                 'alcance': PERMISO},
    'tiktok': {'me_gusta': SI, 'comentarios': SI, 'compartidos': SI, 'guardados': NO, 'vistas': SI, 'alcance': NO},
    'youtube': {'me_gusta': SI, 'comentarios': SI, 'compartidos': NO, 'guardados': NO, 'vistas': SI, 'alcance': NO},
    'linkedin': {'me_gusta': SI, 'comentarios': SI, 'compartidos': NO, 'guardados': NO, 'vistas': NO, 'alcance': NO},
}
PERMISO_DE_RED = {'instagram': 'instagram_manage_insights', 'facebook': 'read_insights', 'tiktok': 'video.list',
                  'youtube': 'YouTube Data API', 'linkedin': 'socialMetadata'}
TEXTO_ESTADO = {'no_mide': 'No se mide', 'falta_permiso': 'Falta permiso', 'sin_datos': 'Sin datos'}
DIAS_PERMITIDOS = (7, 30, 90)
DIAS_POR_DEFECTO = 30
LIMITE_PUBLICACIONES = 100
ORDENES = (('vistas', 'Más vistas'), ('comentarios', 'Más comentarios'), ('recientes', 'Más recientes'))
ESTADOS_DE_FALLO = ('sin_permiso', 'sin_conexion')
PREFIJOS_FORMULA = ('=', '+', '-', '@', '\t', '\r')
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre')


def hoy_local():
    return md._dia(timezone.now())


def dias_de(valor):
    try:
        dias = int(valor)
    except (TypeError, ValueError):
        return DIAS_POR_DEFECTO
    return dias if dias in DIAS_PERMITIDOS else DIAS_POR_DEFECTO


def numero(valor, decimales=0):
    """Número con punto de miles y coma decimal (1.234,50); '' si es None."""
    if valor is None:
        return ''
    texto = f'{valor:,.{decimales}f}'
    return texto.replace(',', ' ').replace('.', ',').replace(' ', '.')


def fecha_larga(valor):
    return f'{valor.day} de {MESES[valor.month - 1]} de {valor.year}' if valor else ''


def _inicio(dia):
    valor = datetime.combine(dia, time.min)
    return timezone.make_aware(valor) if settings.USE_TZ else valor


def celda(valor, estado=None, decimales=0):
    """{'valor', 'estado', 'texto'} de una cifra: con valor, el número; sin valor, el texto de su estado (nunca 0)."""
    if valor is not None:
        return {'valor': valor, 'estado': 'valor', 'texto': numero(valor, decimales)}
    estado = estado or 'sin_datos'
    return {'valor': None, 'estado': estado, 'texto': TEXTO_ESTADO[estado]}


def escapar_csv(valor):
    """Texto seguro para una celda de CSV: si empieza como fórmula (=, +, -, @, tab o retorno) se antepone una comilla."""
    if valor is None:
        return ''
    if isinstance(valor, (int, float, Decimal)) and not isinstance(valor, bool):
        return valor
    texto = str(valor)
    return "'" + texto if texto.startswith(PREFIJOS_FORMULA) else texto


def estado_de_metrica(red, metrica, falta_permiso):
    capacidad = CAPACIDADES.get(red, {}).get(metrica, NO)
    if capacidad == NO:
        return 'no_mide'
    if capacidad == PERMISO and falta_permiso:
        return 'falta_permiso'
    return 'sin_datos'


def _redes_de(sesiones):
    redes = defaultdict(list)
    for sesion in sesiones:
        red = RED_DE_PROVEEDOR.get(sesion.proveedor)
        if red:
            redes[red].append(sesion)
    return redes


def ultimos_estados(sesiones, fuente):
    """{sesion_id: MetricaCuentaDia más reciente de esa fuente} de las cuentas."""
    from .models import MetricaCuentaDia
    ultimos = {}
    for fila in (MetricaCuentaDia.objects.filter(sesion__in=sesiones, fuente=fuente)
                 .order_by('sesion_id', '-fecha', '-capturado_en', '-id')):
        ultimos.setdefault(fila.sesion_id, fila)
    return ultimos


def _sin_permiso_por_red(sesiones_por_red, ultimos):
    return {red: any(getattr(ultimos.get(s.pk), 'estado', '') == 'sin_permiso' for s in lista)
            for red, lista in sesiones_por_red.items()}


def avisos_organicos(sesiones, ultimos=None):
    """Avisos de cuentas cuya última colecta quedó sin permiso o sin conexión (máximo 5)."""
    ultimos = ultimos if ultimos is not None else ultimos_estados(sesiones, 'organico')
    avisos = []
    for sesion in sesiones:
        fila = ultimos.get(sesion.pk)
        if fila is None or fila.estado not in ESTADOS_DE_FALLO:
            continue
        avisos.append({'cuenta': sesion.nombre or f'Cuenta {sesion.pk}', 'estado': fila.estado, 'motivo': fila.motivo,
                       'red': NOMBRE_RED.get(RED_DE_PROVEEDOR.get(sesion.proveedor), '')})
    return avisos[:5]


def _sumas_por_red(sesiones_por_red, desde, hasta):
    from .models import MetricaCuentaDia
    sumas = {}
    for red, lista in sesiones_por_red.items():
        filas = MetricaCuentaDia.objects.filter(sesion__in=lista, fuente='organico', fecha__gte=desde, fecha__lte=hasta)
        sumas[red] = md.sumar(filas.values(*(clave for clave, _ in METRICAS[:5])), metricas=[c for c, _ in METRICAS[:5]])
    return sumas


def resumen_red(sesiones, dias, hoy=None, metrica_grafico='vistas'):
    """Todo lo de la pantalla "Resultados por red" para esas cuentas: tarjetas, tabla por red, gráfico diario e
    historial desde la primera foto."""
    from .models import MetricaPublicacionDia
    hoy = hoy or hoy_local()
    desde, hasta = hoy - timedelta(days=dias - 1), hoy
    previo_desde, previo_hasta = desde - timedelta(days=dias), desde - timedelta(days=1)
    sesiones_por_red = _redes_de(sesiones)
    ultimos = ultimos_estados(sesiones, 'organico')
    sin_permiso = _sin_permiso_por_red(sesiones_por_red, ultimos)
    actuales = _sumas_por_red(sesiones_por_red, desde, hasta)
    previas = _sumas_por_red(sesiones_por_red, previo_desde, previo_hasta)
    primeras = dict(MetricaPublicacionDia.objects.filter(sesion__in=sesiones).values('red')
                    .annotate(primera=Min('fecha')).values_list('red', 'primera'))
    redes = []
    for red in REDES:
        if red not in sesiones_por_red:
            continue
        celdas = [celda(actuales[red].get(clave), estado_de_metrica(red, clave, sin_permiso[red])) for clave, _ in METRICAS[:5]]
        redes.append({'clave': red, 'nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red], 'celdas': celdas,
                      'cuentas': ', '.join(s.nombre or f'Cuenta {s.pk}' for s in sesiones_por_red[red]),
                      'desde': fecha_larga(primeras.get(red)) or 'Todavía sin fotos'})
    kpis = []
    for clave, etiqueta in METRICAS:
        if clave not in METRICAS_KPI:
            continue
        valores = [actuales[r][clave] for r in sesiones_por_red if actuales[r].get(clave) is not None]
        anteriores = [previas[r][clave] for r in sesiones_por_red if previas[r].get(clave) is not None]
        total = sum(valores) if valores else None
        anterior = sum(anteriores) if anteriores else None
        cambio = None
        if total is not None and anterior:
            cambio = round((total - anterior) * 100 / anterior)
        medibles = [r for r in sesiones_por_red if CAPACIDADES[r][clave] != NO]
        estado = 'falta_permiso' if any(sin_permiso[r] and CAPACIDADES[r][clave] == PERMISO for r in medibles) else (
            'no_mide' if not medibles else 'sin_datos')
        kpis.append({'clave': clave, 'etiqueta': 'Suma de alcances por red' if clave == 'alcance' else etiqueta,
                     'celda': celda(total, estado), 'cambio': cambio,
                     'redes': len([r for r in medibles if actuales[r].get(clave) is not None]), 'medibles': len(medibles)})
    return {'desde': desde, 'hasta': hasta, 'redes': redes, 'kpis': kpis, 'avisos': avisos_organicos(sesiones, ultimos),
            'grafico': grafico_red(sesiones_por_red, desde, hasta, dias)}


def grafico_red(sesiones_por_red, desde, hasta, dias):
    """{'dias': [...], 'series': [{'nombre', 'color', 'datos': {métrica: [valor o None por día]}}]}."""
    from .models import MetricaCuentaDia
    fechas = [desde + timedelta(days=n) for n in range(dias)]
    series = []
    for red in REDES:
        if red not in sesiones_por_red:
            continue
        por_dia = defaultdict(list)
        for fila in MetricaCuentaDia.objects.filter(sesion__in=sesiones_por_red[red], fuente='organico',
                                                    fecha__gte=desde, fecha__lte=hasta):
            por_dia[fila.fecha].append({clave: getattr(fila, clave) for clave, _ in METRICAS[:5]})
        datos = {clave: [md.sumar(por_dia[f], metricas=[clave])[clave] if por_dia.get(f) else None for f in fechas]
                 for clave, _ in METRICAS[:5] if CAPACIDADES[red][clave] != NO}
        series.append({'nombre': NOMBRE_RED[red], 'color': COLOR_RED[red], 'datos': datos})
    return {'dias': [f.strftime('%d/%m') for f in fechas], 'series': series}


def publicaciones(sesiones, dias, orden='vistas', hoy=None, limite=LIMITE_PUBLICACIONES):
    """Última foto de cada publicación del periodo, con su estado por métrica."""
    from .models import MetricaPublicacionDia
    hoy = hoy or hoy_local()
    desde = hoy - timedelta(days=dias - 1)
    nombres = {s.pk: s.nombre or f'Cuenta {s.pk}' for s in sesiones}
    vistas = {}
    for foto in (MetricaPublicacionDia.objects.filter(sesion__in=sesiones, fecha__gte=desde, fecha__lte=hoy)
                 .order_by('-fecha', '-id')):
        vistas.setdefault((foto.sesion_id, foto.red, foto.publicacion_id), foto)
    filas = []
    for foto in vistas.values():
        faltan = set(foto.faltan or [])
        celdas = {clave: celda(getattr(foto, clave), estado_de_metrica(foto.red, clave, clave in faltan))
                  for clave, _ in METRICAS}
        filas.append({'red': foto.red, 'nombre_red': NOMBRE_RED.get(foto.red, foto.red), 'icono': ICONO_RED.get(foto.red, ''),
                      'cuenta': nombres.get(foto.sesion_id, ''), 'tipo': foto.tipo, 'texto': foto.texto_corto,
                      'enlace': foto.enlace if (foto.enlace or '').startswith('https://') else '',
                      'miniatura': foto.miniatura if (foto.miniatura or '').startswith('https://') else '',
                      'publicada_en': foto.publicada_en, 'celdas': celdas, 'foto': foto.fecha})
    if orden == 'recientes':
        filas.sort(key=lambda f: (f['publicada_en'] is not None, f['publicada_en'] or datetime.min), reverse=True)
    else:
        clave = 'comentarios' if orden == 'comentarios' else 'vistas'
        filas.sort(key=lambda f: (f['celdas'][clave]['valor'] is not None, f['celdas'][clave]['valor'] or 0), reverse=True)
    return filas[:limite]


def estado_colecta(sesiones):
    """Última colecta de cada cuenta (orgánico y pauta), para el Administrador."""
    organico, pauta = ultimos_estados(sesiones, 'organico'), ultimos_estados(sesiones, 'pauta')
    filas = []
    for sesion in sesiones:
        for fuente, ultimos in (('Orgánico', organico), ('Pauta', pauta)):
            fila = ultimos.get(sesion.pk)
            if fila is None:
                continue
            filas.append({'cuenta': sesion.nombre or f'Cuenta {sesion.pk}', 'fuente': fuente, 'fecha': fila.fecha,
                          'capturado_en': fila.capturado_en, 'llamadas': fila.llamadas, 'estado': fila.get_estado_display(),
                          'problema': fila.estado in ESTADOS_DE_FALLO + ('error',), 'motivo': fila.motivo})
    return filas


def matriz_capacidades():
    filas = []
    for red in REDES:
        filas.append({'nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red],
                      'celdas': [CAPACIDADES[red][clave] for clave, _ in METRICAS], 'permiso': PERMISO_DE_RED[red]})
    return filas


def _act(valor):
    from .services_ads import _normalizar_account_id
    return _normalizar_account_id(valor or '')


def cuentas_publicitarias(sesiones):
    """(visibles, ajenas, sin_token) de las `act_` que las cuentas del alcance tienen en `ConfigMeta`.

    - visibles: las que el colector guarda con una sesión del alcance (su dueña, `colector.cuentas_de_pauta`). Solo de
      esas se muestran cifras, y siempre filtradas por `sesion__in=sesiones`.
    - ajenas: configuradas en el alcance pero cuya dueña es una sesión de otro cliente (por ejemplo, un `act_` copiado):
      se avisa "se lee desde otra cuenta" sin ninguna cifra. Si ninguna sesión activa la lee hoy, su dueña es la sesión
      de su fila más reciente en `MetricaAnuncioDia`.
    - sin_token: configuradas en el alcance solo en sesiones que no pueden leerla."""
    from .colector_metricas import cuentas_de_pauta
    from .models import ConfigMeta, MetricaAnuncioDia
    from .services_ads import MetaAdsService
    ids = {s.pk for s in sesiones}
    duenas = {act: sesion.pk for act, sesion in cuentas_de_pauta()}
    configuradas, sin_token = set(), set()
    for config in ConfigMeta.objects.filter(sesion__in=sesiones).exclude(ad_account_id=''):
        act = _act(config.ad_account_id)
        if not act or not ID_PAUTA_VALIDO.fullmatch(act):
            continue
        (configuradas if MetaAdsService(config).configurado else sin_token).add(act)
    for act in configuradas - set(duenas):
        ultima = (MetricaAnuncioDia.objects.filter(cuenta_publicitaria=act).order_by('-fecha', '-id')
                  .values_list('sesion_id', flat=True).first())
        if ultima is not None:
            duenas[act] = ultima
    visibles = sorted(a for a in configuradas if duenas.get(a) in ids)
    ajenas = sorted(a for a in configuradas if a not in visibles)
    return visibles, ajenas, sorted(sin_token - configuradas)


def cuentas_invalidas(sesiones):
    """Los ID de cuenta publicitaria mal escritos en la configuración de Meta de las cuentas del alcance (por ejemplo
    «admin»): Meta no los acepta, así que no se leen ni salen como «se lee desde otra cuenta». Cada uno con la cuenta
    donde está escrito, para decir dónde corregirlo."""
    from types import SimpleNamespace
    from .models import ConfigMeta
    filas = []
    for config in (ConfigMeta.objects.filter(sesion__in=sesiones).exclude(ad_account_id='')
                   .select_related('sesion').order_by('sesion__nombre', 'id')):
        act = _act(config.ad_account_id)
        if act and not ID_PAUTA_VALIDO.fullmatch(act):
            filas.append(SimpleNamespace(valor=(config.ad_account_id or '').strip(), cuenta=config.sesion.nombre,
                                         pausada=not config.sesion.activo))
    return filas


def ultimo_intento_pauta(act, sesiones):
    """La `MetricaCuentaDia` de pauta del último intento (capturado_en más reciente) entre las sesiones del alcance
    que tienen ese `act_` configurado: dice si la dueña quedó sin permiso o sin conexión."""
    from .models import ConfigMeta, MetricaCuentaDia
    con_act = [c.sesion_id for c in ConfigMeta.objects.filter(sesion__in=sesiones).exclude(ad_account_id='')
               if _act(c.ad_account_id) == act]
    return (MetricaCuentaDia.objects.filter(sesion_id__in=con_act, fuente='pauta', capturado_en__isnull=False)
            .order_by('-capturado_en', '-id').first())


def _estados_de_dias_pauta(act, sesiones, desde, hasta):
    """{fecha: MetricaCuentaDia elegida} prefiriendo la fila 'completo' de cada día, solo de las sesiones del alcance
    que tienen ese act_."""
    from .models import ConfigMeta, MetricaCuentaDia
    con_act = [c.sesion_id for c in ConfigMeta.objects.filter(sesion__in=sesiones).exclude(ad_account_id='')
               if _act(c.ad_account_id) == act]
    elegidas = {}
    for fila in MetricaCuentaDia.objects.filter(sesion_id__in=con_act, fuente='pauta', fecha__gte=desde, fecha__lte=hasta):
        actual = elegidas.get(fila.fecha)
        if actual is None or (fila.estado == 'completo' and actual.estado != 'completo'):
            elegidas[fila.fecha] = fila
    return elegidas


def resumen_pauta(sesiones, act, dias, hoy=None):
    """Gasto, chats, ventas, costo por chat y por venta de la cuenta publicitaria `act` en los últimos `dias` días
    cerrados (hasta ayer), por campaña y por anuncio, más el gráfico diario."""
    from .models import HistorialEtapaPipeline, MetricaAnuncioDia, ToqueCampana
    hoy = hoy or hoy_local()
    hasta = hoy - timedelta(days=1)
    desde = hasta - timedelta(days=dias - 1)
    filas = list(MetricaAnuncioDia.objects.filter(cuenta_publicitaria=act, sesion__in=sesiones, fecha__gte=desde,
                                                  fecha__lte=hasta).order_by('fecha', 'id'))
    moneda = (Counter(f.moneda for f in filas if f.moneda).most_common(1) or [('', 0)])[0][0]
    gastos, nombres, campana_de, nombres_campana, chats_meta = defaultdict(Decimal), {}, {}, {}, defaultdict(int)
    con_chats_meta = set()
    for fila in filas:
        gastos[fila.anuncio_id] += fila.gasto or Decimal('0')
        nombres[fila.anuncio_id] = fila.anuncio_nombre or f'Anuncio {fila.anuncio_id}'
        campana_de[fila.anuncio_id] = fila.campana_id or 'sin_campana'
        nombres_campana[fila.campana_id or 'sin_campana'] = fila.campana_nombre or (
            f'Campaña {fila.campana_id}' if fila.campana_id else 'Sin campaña')
        if fila.chats_meta is not None:
            chats_meta[fila.anuncio_id] += fila.chats_meta
            con_chats_meta.add(fila.anuncio_id)
    anuncios = set(gastos)
    toques = ToqueCampana.objects.filter(status=True, tipo='anuncio', anuncio_id__in=anuncios,
                                         contacto__sesion__in=sesiones, fecha__gte=_inicio(desde), fecha__lt=_inicio(hoy))
    chats_por_dia = Counter(md._dia(f) for f in toques.values_list('fecha', flat=True))
    chats = md.contar_chats(toques.values_list('anuncio_id', flat=True))
    ganadas = (HistorialEtapaPipeline.objects.filter(etapa_nueva__es_ganado=True, fecha__gte=_inicio(desde),
                                                     fecha__lt=_inicio(hoy), card__conversacion__contacto__sesion__in=sesiones)
               .values_list('card_id', 'card__conversacion__contacto_id', 'fecha', 'card__valor_estimado', 'card__moneda'))
    ventas = [{'tarjeta': t, 'contacto': c, 'fecha': f, 'valor': v, 'moneda': m} for t, c, f, v, m in ganadas]
    contactos = {v['contacto'] for v in ventas}
    toques_venta = ToqueCampana.objects.filter(status=True, tipo='anuncio', contacto_id__in=contactos,
                                               fecha__gte=_inicio(desde) - md.VENTANA_VENTA, fecha__lt=_inicio(hoy)).exclude(anuncio_id='')
    atribucion = md.atribuir_ventas(toques_venta.values_list('contacto_id', 'fecha', 'anuncio_id'), ventas)
    por_anuncio = {a: v for a, v in atribucion['por_anuncio'].items() if a in anuncios}
    por_campana = md.resumen_por(dict(gastos), chats, por_anuncio, moneda, grupo=lambda a: campana_de.get(a, 'sin_campana'))
    por_anuncio_resumen = md.resumen_por(dict(gastos), {a: chats.get(a, 0) for a in anuncios}, por_anuncio, moneda)
    gasto_total = sum(gastos.values(), Decimal('0'))
    con_chat = [a for a in anuncios if chats.get(a)]
    gasto_con_chat = sum((gastos[a] for a in con_chat), Decimal('0'))
    total_chats = sum(chats.get(a, 0) for a in anuncios)
    total_ventas = sum(len(v) for v in por_anuncio.values())
    valor_total = sum((fila['valor'] for fila in por_anuncio_resumen.values()), Decimal('0'))
    otras = Counter()
    for fila in por_anuncio_resumen.values():
        otras.update(fila['valor_otras'])

    def fila_tabla(clave, nombre, datos, extra=''):
        return {'clave': clave, 'nombre': nombre, 'extra': extra, 'gasto_valor': datos['gasto'] or Decimal('0'),
                'gasto': numero(datos['gasto'], 2) if datos['gasto'] is not None else '',
                'chats': datos['chats'], 'ventas': datos['ventas'], 'valor': numero(datos['valor'], 2),
                'otras': ', '.join(f'{numero(v, 2)} {m}' for m, v in sorted(datos['valor_otras'].items())),
                'costo_chat': numero(datos['costo_chat'], 2) if datos['costo_chat'] is not None else '',
                'costo_venta': numero(datos['costo_venta'], 2) if datos['costo_venta'] is not None else '',
                'pocos': datos['pocos_chats'], 'gasto_incompleto': datos.get('gasto_incompleto', False),
                'chats_meta': chats_meta_de(clave)}

    def chats_meta_de(clave):
        ids = [a for a in anuncios if a == clave or campana_de.get(a) == clave]
        valores = [chats_meta[a] for a in ids if a in con_chats_meta]
        return sum(valores) if valores else None

    campanas = sorted((fila_tabla(c, nombres_campana.get(c, c), d) for c, d in por_campana.items()),
                      key=lambda f: -f['gasto_valor'])
    anuncios_tabla = sorted((fila_tabla(a, nombres[a], d, nombres_campana.get(campana_de[a], '')) for a, d in por_anuncio_resumen.items()),
                            key=lambda f: -f['gasto_valor'])
    estados = _estados_de_dias_pauta(act, sesiones, desde, hasta)
    gasto_por_dia = defaultdict(Decimal)
    for fila in filas:
        gasto_por_dia[fila.fecha] += fila.gasto or Decimal('0')
    fechas, serie_gasto, serie_chats = [], [], []
    for n in range(dias):
        dia = desde + timedelta(days=n)
        guardado = estados.get(dia)
        if dia in gasto_por_dia:
            valor = float(gasto_por_dia[dia])
        elif guardado is not None and guardado.gasto is not None:
            valor = float(guardado.gasto)
        else:
            valor = None
        fechas.append(dia.strftime('%d/%m'))
        serie_gasto.append(valor)
        serie_chats.append(chats_por_dia.get(dia, 0) if valor is not None else None)
    parciales = sorted(d for d, f in estados.items() if f.estado != 'completo')
    return {
        'act': act, 'moneda': moneda or 'USD', 'desde': desde, 'hasta': hasta,
        'kpis': {'gasto': celda(gasto_total if filas else None, decimales=2), 'chats': celda(total_chats if filas else None),
                 'costo_chat': celda(md.costo_por(gasto_con_chat, total_chats), decimales=2),
                 'ventas': celda(total_ventas if filas else None), 'valor': numero(valor_total, 2),
                 'otras': ', '.join(f'{numero(v, 2)} {m}' for m, v in sorted(otras.items())),
                 'costo_venta': celda(md.costo_por(gasto_con_chat, total_ventas), decimales=2)},
        'campanas': campanas, 'anuncios': anuncios_tabla,
        'sin_chats': numero(sum((gastos[a] for a in anuncios if not chats.get(a)), Decimal('0')), 2),
        'ventas_sin_anuncio': len(atribucion['sin_anuncio']),
        'grafico': {'dias': fechas, 'gasto': serie_gasto, 'chats': serie_chats},
        'dias_parciales': [d.strftime('%d/%m') for d in parciales],
        'hay_datos': bool(filas),
    }


def aviso_pauta(act, sesiones):
    """Aviso del último intento de la dueña de ese act_ (del alcance) si quedó sin permiso o sin conexión; None si no."""
    fila = ultimo_intento_pauta(act, sesiones)
    if fila is None or fila.estado not in ESTADOS_DE_FALLO:
        return None
    return {'estado': fila.estado, 'motivo': fila.motivo, 'fecha': fila.capturado_en}
