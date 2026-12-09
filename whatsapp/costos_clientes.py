"""Costos por cliente (informe del Administrador) y "Tu consumo" (bloque del cliente en Analítica de mensajes).

Un cliente es una organización: el dueño de las cuentas (`SesionWhatsApp.usuario`) y su equipo (miembros por
`PerfilSesionWhatsApp`, como `crm.tema_resolucion.calcular_dueno`, aquí en lote para no hacer una consulta por usuario).
Todo sale de consultas agregadas: el número de consultas no depende del número de clientes.

- Plantillas de WhatsApp: `EnvioPlantillaMeta.costo_estimado`, la tarifa vigente congelada al enviar (estimado: Meta
  puede facturar distinto por niveles de volumen, ventanas gratuitas y mensajes de servicio).
- Campañas: el envío no guarda la campaña (el cron solo pasa sesión y plantilla), así que "por campaña" agrupa los
  envíos con origen campaña por nombre de plantilla.
- IA: `costo_ia_por_cliente`, el único punto que suma el costo de IA por cliente (texto, imágenes y video). Solo lo
  ve el Administrador.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum

RANGOS = (('hoy', 'Hoy'), ('7d', 'Últimos 7 días'), ('mes', 'Mes actual'), ('mes_anterior', 'Mes anterior'),
          ('personalizado', 'Personalizado'))
ORIGENES = (('campana', 'Campaña'), ('chat', 'Chat'), ('reconexion', 'Reconexión'))
ORIGENES_IMAGEN = ('contenido_imagen',)
CERO = Decimal('0')
# Claves de `seguridad.etapas.REDES_MENU` (la fuente única de redes) sin costo por uso de API. Revisado en las páginas
# oficiales el 2026-12-06; ver .ai/docs/plantillas_meta.md § Redes sin costo por uso.
NOTAS_SIN_COSTO = {
    'instagram': 'Sin tarifa por llamada (Graph API). Límites por uso de la app; hasta 100 publicaciones por cuenta '
                 'cada 24 h.',
    'facebook': 'Messenger sin tarifa por llamada; ventana de respuesta de 24 h. Los mensajes de marketing hoy no '
                'tienen costo y Meta avisó que se cobrarán.',
    'tiktok': 'Sin tarifa. Sin auditoría de la app todo se publica en privado y hasta 5 usuarios cada 24 h; unas 15 '
              'publicaciones al día por creador.',
    'youtube': 'Sin tarifa: 10.000 unidades al día por proyecto (subir un video cuesta 100). Ampliar el cupo es gratis '
               'con la auditoría de Google.',
    'linkedin': 'Sin tarifa. En desarrollo, 500 llamadas al día por app y 100 por miembro; más con la revisión de '
                'LinkedIn.',
}


def redes_sin_costo():
    """[(nombre, icono, nota)] en el orden de `seguridad.etapas.REDES_MENU`."""
    from seguridad.etapas import REDES_MENU
    return [(nombre, icono, NOTAS_SIN_COSTO[clave]) for clave, nombre, icono, *_ in REDES_MENU if clave in NOTAS_SIN_COSTO]


def _fin_de_mes(dia):
    return (dia.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def rango(clave, desde_txt=None, hasta_txt=None, hoy=None):
    """(clave, desde, hasta) con fechas inclusivas. Un personalizado inválido cae en "mes actual"."""
    hoy = hoy or date.today()
    if clave == 'hoy':
        return clave, hoy, hoy
    if clave == '7d':
        return clave, hoy - timedelta(days=6), hoy
    if clave == 'mes_anterior':
        fin = hoy.replace(day=1) - timedelta(days=1)
        return clave, fin.replace(day=1), fin
    if clave == 'personalizado':
        try:
            desde, hasta = date.fromisoformat(desde_txt or ''), date.fromisoformat(hasta_txt or '')
        except ValueError:
            desde = hasta = None
        if desde and hasta and desde <= hasta and (hasta - desde).days <= 366:
            return clave, desde, hasta
    return 'mes', hoy.replace(day=1), hoy


def periodo_anterior(desde, hasta):
    """Periodo de igual largo justo antes."""
    largo = (hasta - desde).days + 1
    return desde - timedelta(days=largo), desde - timedelta(days=1)


def duenos_de(usuario_ids):
    """{usuario_id: dueño_id} en dos consultas, con las reglas de `calcular_dueno`."""
    from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
    ids = {u for u in usuario_ids if u}
    if not ids:
        return {}
    propios = set(SesionWhatsApp.objects.filter(status=True, usuario_id__in=ids).values_list('usuario_id', flat=True))
    mapa = {u: u for u in propios}
    for usuario_id, dueno_id in (PerfilSesionWhatsApp.objects
                                 .filter(usuario_id__in=ids - propios, status=True, sesion__status=True,
                                         sesion__usuario__isnull=False)
                                 .order_by('pk').values_list('usuario_id', 'sesion__usuario_id')):
        if usuario_id != dueno_id:
            mapa.setdefault(usuario_id, dueno_id)
    for u in ids:
        mapa.setdefault(u, u)
    return mapa


def costo_ia_por_cliente(desde, hasta, duenos=None):
    """{dueño_id o None: {'total', 'imagenes', 'video', 'llamadas'}} en USD (Decimal) del costo de IA entre dos fechas.

    Único punto que valora la IA por cliente. Costo: `ConsumoTokenIA.costo_usd` (congelado al guardar, migración crm
    0082); las filas anteriores sin él se valoran por modelo con `crm.costos_ia.costo_usd` sobre los tokens sumados.
    Atribución: la marca de la fila (`perfil`, clave de la plataforma), si no el dueño de la clave
    (`apikey.perfil.usuario`) y, si no, quien hizo la petición (`usuario`); se lleva a su organización con
    `duenos_de`. None = sin cliente (tareas del sistema con claves globales).
    """
    from crm.costos_ia import costo_usd
    from crm.models import ConsumoTokenIA
    sin_costo = Q(costo_usd__isnull=True)
    filas = list(ConsumoTokenIA.objects.filter(fecha__date__gte=desde, fecha__date__lte=hasta)
                 .values('perfil__usuario_id', 'apikey__perfil__usuario_id', 'usuario_id', 'modelo', 'origen', 'unidad')
                 .annotate(congelado=Sum('costo_usd'), entrada=Sum('tokens_entrada', filter=sin_costo),
                           salida=Sum('tokens_salida', filter=sin_costo), llamadas=Count('id')))

    def usuario_de(f):
        return f['perfil__usuario_id'] or f['apikey__perfil__usuario_id'] or f['usuario_id']

    mapa = duenos_de({usuario_de(f) for f in filas})
    resultado = defaultdict(lambda: {'total': CERO, 'imagenes': CERO, 'video': CERO, 'llamadas': 0})
    for f in filas:
        dueno = mapa.get(usuario_de(f))
        if duenos is not None and dueno not in duenos:
            continue
        costo = (f['congelado'] or CERO) + Decimal(str(costo_usd(f['modelo'], f['entrada'] or 0, f['salida'] or 0)))
        fila = resultado[dueno]
        fila['total'] += costo
        fila['llamadas'] += f['llamadas']
        if f['unidad'] == 'segundo':
            fila['video'] += costo
        elif f['unidad'] == 'imagen' or f['origen'] in ORIGENES_IMAGEN:
            fila['imagenes'] += costo
    return dict(resultado)


def _envios(desde, hasta):
    from whatsapp.models import EnvioPlantillaMeta
    return EnvioPlantillaMeta.objects.filter(status=True, fecha_registro__date__gte=desde,
                                             fecha_registro__date__lte=hasta)


def _vacio():
    return {'envios': 0, 'wa': CERO, 'categorias': {c: {'n': 0, 'total': CERO} for c in ('MARKETING', 'UTILITY',
                                                                                        'AUTHENTICATION')},
            'origenes': {o: {'n': 0, 'total': CERO} for o, _ in ORIGENES}, 'ia': CERO, 'ia_imagenes': CERO, 'ia_video': CERO,
            'anterior': CERO}


def informe(desde, hasta, anterior=True):
    """{'filas': [...], 'totales': {...}} ordenado por total desc. Consultas fijas (no dependen de los clientes).
    `anterior=False` no calcula el periodo anterior (la tendencia queda en None): lo usa el panel del Administrador,
    que no la muestra."""
    from autenticacion.models import Usuario
    previo_desde, previo_hasta = periodo_anterior(desde, hasta)
    clientes = defaultdict(_vacio)
    for f in (_envios(desde, hasta).values('sesion__usuario_id', 'categoria', 'origen')
              .annotate(n=Count('id'), total=Sum('costo_estimado'))):
        c = clientes[f['sesion__usuario_id']]
        total = f['total'] or CERO
        c['envios'] += f['n']
        c['wa'] += total
        if f['categoria'] in c['categorias']:
            c['categorias'][f['categoria']]['n'] += f['n']
            c['categorias'][f['categoria']]['total'] += total
        if f['origen'] in c['origenes']:
            c['origenes'][f['origen']]['n'] += f['n']
            c['origenes'][f['origen']]['total'] += total
    for dueno, ia in costo_ia_por_cliente(desde, hasta).items():
        clientes[dueno]['ia'] = ia['total']
        clientes[dueno]['ia_imagenes'] = ia['imagenes']
        clientes[dueno]['ia_video'] = ia['video']
    for f in (_envios(previo_desde, previo_hasta).values('sesion__usuario_id').annotate(total=Sum('costo_estimado'))
              if anterior else ()):
        clientes[f['sesion__usuario_id']]['anterior'] += f['total'] or CERO
    for dueno, ia in (costo_ia_por_cliente(previo_desde, previo_hasta).items() if anterior else ()):
        clientes[dueno]['anterior'] += ia['total']
    nombres = {u.pk: (u.get_full_name() or u.username)
               for u in Usuario.objects.filter(pk__in=[d for d in clientes if d])}
    filas = []
    for dueno, c in clientes.items():
        c['total'] = c['wa'] + c['ia']
        if not c['total'] and not c['anterior']:
            continue
        c['id'] = dueno
        c['nombre'] = nombres.get(dueno, 'Sin cliente asignado') if dueno else 'Sin cliente asignado'
        c['tendencia'] = (((c['total'] - c['anterior']) / c['anterior'] * 100).quantize(Decimal('0.1'))
                          if c['anterior'] else None)
        filas.append(c)
    general = sum((f['total'] for f in filas), CERO)
    for f in filas:
        f['participacion'] = (f['total'] / general * 100).quantize(Decimal('0.1')) if general else CERO
    filas.sort(key=lambda f: (-f['total'], f['nombre']))
    totales = {'wa': sum((f['wa'] for f in filas), CERO), 'ia': sum((f['ia'] for f in filas), CERO),
               'total': general, 'envios': sum(f['envios'] for f in filas),
               'anterior': sum((f['anterior'] for f in filas), CERO), 'clientes': sum(1 for f in filas if f['id'])}
    totales['tendencia'] = (((general - totales['anterior']) / totales['anterior'] * 100).quantize(Decimal('0.1'))
                            if totales['anterior'] else None)
    return {'filas': filas, 'totales': totales, 'desde': desde, 'hasta': hasta,
            'previo_desde': previo_desde, 'previo_hasta': previo_hasta}


def detalle(dueno_id, desde, hasta):
    """Por cuenta (sesión) del cliente: envíos y costo por categoría y origen, campañas por plantilla y la IA."""
    cuentas = {}
    for f in (_envios(desde, hasta).filter(sesion__usuario_id=dueno_id)
              .values('sesion_id', 'sesion__nombre', 'sesion__numero', 'categoria', 'origen')
              .annotate(n=Count('id'), total=Sum('costo_estimado'))):
        cuenta = cuentas.setdefault(f['sesion_id'], {'nombre': f['sesion__nombre'] or f['sesion__numero'] or
                                                     f"Cuenta {f['sesion_id']}", 'numero': f['sesion__numero'] or '',
                                                     **_vacio()})
        total = f['total'] or CERO
        cuenta['envios'] += f['n']
        cuenta['wa'] += total
        if f['categoria'] in cuenta['categorias']:
            cuenta['categorias'][f['categoria']]['n'] += f['n']
            cuenta['categorias'][f['categoria']]['total'] += total
        if f['origen'] in cuenta['origenes']:
            cuenta['origenes'][f['origen']]['n'] += f['n']
            cuenta['origenes'][f['origen']]['total'] += total
    ia = costo_ia_por_cliente(desde, hasta, duenos={dueno_id}).get(dueno_id) or {'total': CERO, 'imagenes': CERO,
                                                                                 'video': CERO, 'llamadas': 0}
    return {'cuentas': sorted(cuentas.values(), key=lambda c: -c['wa']),
            'campanas': por_campana(_envios(desde, hasta).filter(sesion__usuario_id=dueno_id)), 'ia': ia}


def por_campana(envios):
    return [{'nombre': f['plantilla_nombre'] or 'Sin nombre', 'n': f['n'], 'total': f['total'] or CERO}
            for f in (envios.filter(origen='campana').values('plantilla_nombre')
                      .annotate(n=Count('id'), total=Sum('costo_estimado')).order_by('-total', 'plantilla_nombre'))]


def consumo_organizacion(usuario, desde_dt, hasta_dt, sesion_id=None):
    """Gasto estimado en plantillas de la organización de `usuario` (nunca de otra): por categoría y por campaña."""
    from crm.tema_resolucion import calcular_dueno
    from whatsapp.models import CATEGORIAS_PLANTILLA, EnvioPlantillaMeta
    envios = EnvioPlantillaMeta.objects.filter(status=True, sesion__usuario_id=calcular_dueno(usuario.pk),
                                               fecha_registro__gte=desde_dt, fecha_registro__lte=hasta_dt)
    if sesion_id:
        envios = envios.filter(sesion_id=sesion_id)
    nombres = dict(CATEGORIAS_PLANTILLA)
    categorias = [{'nombre': nombres.get(f['categoria'], f['categoria']), 'n': f['n'], 'total': f['total'] or CERO}
                  for f in envios.values('categoria').annotate(n=Count('id'), total=Sum('costo_estimado'))
                  .order_by('-total', 'categoria')]
    return {'categorias': categorias, 'campanas': por_campana(envios),
            'total': sum((c['total'] for c in categorias), CERO), 'envios': sum(c['n'] for c in categorias)}
