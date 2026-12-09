"""Panel del perfil Administrador: `/` y `/panel/` con ese perfil activo (`templates/seguridad/panel_admin/`).

Pedido del dueño (7-dic-2026): «debes tener 2 panel, uno para perfil administrador y otro para perfil cliente, ya que
nuestras prioridades son diferentes». El del cliente sigue en `seguridad/panel_social.py`; este es el de quien opera la
plataforma. De arriba abajo: la franja «Ahora en la plataforma» (lo que exige acción hoy, con su botón, o «Todo en
orden»), Clientes (cuántos, nuevos, activos y los que necesitan atención), accesos rápidos y salud técnica, consumo de
IA, costos por cliente y el estado de las seis redes en la plataforma. Documentación: .ai/docs/panel_administrador.md.

Reglas:
- Solo lee lo guardado: no llama a Meta, TikTok, LinkedIn, Google ni al proveedor de IA. Reutiliza las fuentes que ya
  existen: `whatsapp/costos_clientes.py` (costos y dueño de cada usuario), `seguridad/puesta_en_marcha.py` (estado de
  cada red y de las claves de IA en la plataforma), `seguridad/resumen_plataforma.estado_servicios` (latido de WhatsApp
  Web), `crm/topes_ia.inicio_periodo` y la lista única de redes (`seguridad/redes.py` a través de `panel_social`).
- Solo cantidades y nombres de clientes: ningún secreto, token, texto de mensaje ni correo (un nombre de usuario con
  forma de correo sale como «Cliente N»).
- Cada bloque guarda sus datos en la caché de Django `TTL_CACHE` segundos y corre en su punto de guardado: si falla, se
  registra y el panel sale sin ese bloque. Lo guardado no lleva enlaces propios del panel; los de la Puesta en marcha
  van en una clave aparte para superusuario y se vuelven a filtrar con el permiso de quien mira al pintar.
- Cada bloque sale solo si quien mira abre la pantalla de la que viene (el mismo permiso que el menú).
- Consultas agregadas: el número de consultas no crece con la cantidad de clientes ni de cuentas.
"""
import logging
import os
import re
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from time import monotonic, sleep
from types import SimpleNamespace

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Max, Q, Subquery, Sum
from django.utils import timezone

from seguridad import panel_social as ps

logger = logging.getLogger(__name__)

TTL_CACHE = 90
TTL_FALLO = 30
TTL_ACTIVIDAD = 15 * 60
TTL_CANDADO = 30
ESPERA_CANDADO = 2.0
FALLO = '__fallo__'
PREFIJO_CACHE = 'panel_admin:v1:'
DIAS_SEMANA = 7
DIAS_SIN_ACTIVIDAD = 14
HORAS_FALLIDAS = 24
DIAS_IMPORTACION = 7
DIAS_COLECTA = 2
UMBRAL_TOPE = 80
FILAS_ATENCION = 8
TOP = 5
HORAS_RESPALDO = 26
CARPETA_RESPALDOS = 'respaldos_bd'
REGISTRO_RESPALDOS = '/var/log/mensajeria_respaldo.log'
PATRON_RESPALDO = re.compile(r'^mensajeria_\d{8}_\d{4}\.dump$')
LINEA_RESPALDO = re.compile(r'^(\S+) respaldo listo: \S*mensajeria_\d{8}_\d{4}\.dump \(([^)]+)\)')
CERO = Decimal('0')

URL_RESUMEN = '/seguridad/resumen-plataforma/'
URL_CUENTAS = f'{URL_RESUMEN}?pestana=cuentas'
URL_USUARIOS = f'{URL_RESUMEN}?pestana=usuarios'
URL_CLIENTES = '/autenticacion/personas/'
URL_CONEXIONES = '/seguridad/conexiones/'
URL_PUESTA_EN_MARCHA = f'{URL_RESUMEN}#puesta-en-marcha'
URL_CLAVES_IA = '/crm/centro-ia/claves/'
URL_LIMITES_IA = '/crm/centro-ia/parametros/'
URL_USO_IA = '/crm/centro-ia/uso/'
URL_CONSUMO_USUARIO = '/crm/centro-ia/uso/?tab=por_usuario'
URL_COSTOS = '/seguridad/costos-clientes/'
URL_TRAZAS_ERROR = '/whatsapp/trazas/?etapa=llm_error'
URL_RESPALDOS = '/seguridad/databasebackup/'
URL_BODEGA = '/seguridad/bodega-videos/'
VOLVER_A = '/panel/'
# Pantallas solo del superusuario aunque el grupo Administrador las tenga en su menú (las vistas lo exigen).
SOLO_SUPERUSUARIO = (URL_CONEXIONES, '/seguridad/configuracion/', URL_BODEGA)
# Accesos rápidos, en este orden; el nombre sale del menú (`Modulo.nombre`) y solo salen los que el usuario abre.
ACCESOS = (
    (URL_RESUMEN, 'fa fa-gauge-high'),
    (URL_CLIENTES, 'fa fa-users'),
    ('/autenticacion/usuario/', 'fa fa-user-gear'),
    (URL_CONEXIONES, 'fa fa-plug'),
    (URL_CLAVES_IA, 'fa fa-key'),
    (URL_USO_IA, 'fa fa-chart-pie'),
    (URL_COSTOS, 'fa fa-file-invoice-dollar'),
    ('/seguridad/resultados-redes/', 'fa fa-chart-line'),
    ('/seguridad/resultados-pauta/', 'fa fa-bullhorn'),
    ('/whatsapp/trazas/', 'fa fa-route'),
    ('/seguridad/configuracion/', 'fa fa-sliders'),
    (URL_BODEGA, 'fa fa-film'),
)
TEXTO_ESTADO_RED = {'lista': 'Lista', 'falta': 'Falta', 'revisar': 'Por revisar', 'manual': 'Casi lista'}
ORDEN_ESTADO_RED = {'falta': 0, 'manual': 1, 'revisar': 2, 'lista': 3}
TEXTO_VIDEO = {'rechazado': 'rechazado', 'enviado': 'en revisión', 'aprobado': 'aprobado'}
PESO_MOTIVO = {'caidas': 0, 'vencidas': 1, 'fallidas': 2, 'tope': 3, 'sin_redes': 4, 'sin_actividad': 5}


def _plural(n, singular, plural):
    return singular if n == 1 else plural


def dinero(valor):
    """US$ 1.234,56 (US$ 0,004 si es menos de un centavo y no es cero)."""
    valor = Decimal(str(valor or 0))
    if valor and abs(valor) < Decimal('0.01'):
        return 'US$ ' + f'{valor:.3f}'.replace('.', ',')
    texto = f'{valor:,.2f}'.replace(',', '_').replace('.', ',').replace('_', '.')
    return f'US$ {texto}'


def ancho(valor, maximo):
    """Clase de ancho de una barra, de 0 a 20 (pasos de 5 %); al menos 1 si hay algo."""
    if not maximo or not valor:
        return 0
    return max(min(int(round(float(valor) * 20 / float(maximo))), 20), 1)


def _nombre_de(fila, empresas):
    """Nombre de un cliente sin correos: la marca, su nombre o su usuario; «Cliente N» si solo hay un correo."""
    empresa = (empresas.get(fila['id']) or '').strip()
    if empresa:
        return empresa
    completo = f"{fila.get('first_name') or ''} {fila.get('last_name') or ''}".strip()
    if completo and '@' not in completo:
        return completo
    usuario = (fila.get('username') or '').strip()
    if usuario and '@' not in usuario:
        return usuario
    return f"Cliente {fila['id']}"


def _seguro(nombre, funcion, *args):
    """Corre un bloque en su punto de guardado; si falla, se registra y el bloque no sale."""
    try:
        with transaction.atomic():
            return funcion(*args)
    except Exception:
        logger.exception('Panel del Administrador: no se pudo armar %s', nombre)
        return None


def _en_cache(nombre, clave, funcion, *args, ttl=TTL_CACHE):
    """Los datos de un bloque desde la caché o calculados. Lo bueno queda `TTL_CACHE` s; un fallo queda `TTL_FALLO` s
    (marca `FALLO`) para no repetir en cada petición una consulta que falla. Mientras un proceso calcula (candado con
    `cache.add`), los demás esperan hasta `ESPERA_CANDADO` s a que el resultado aparezca, y si no, calculan."""
    llave = PREFIJO_CACHE + clave
    guardado = _leer_cache(nombre, llave)
    if guardado is not None:
        return None if guardado == FALLO else guardado
    candado = llave + ':calculando'
    try:
        libre = cache.add(candado, 1, TTL_CANDADO)
    except Exception:
        libre = True
    if not libre:
        limite = monotonic() + ESPERA_CANDADO
        while monotonic() < limite:
            sleep(0.1)
            guardado = _leer_cache(nombre, llave)
            if guardado is not None:
                return None if guardado == FALLO else guardado
    try:
        valor = _seguro(nombre, funcion, *args)
        try:
            cache.set(llave, FALLO if valor is None else valor, TTL_FALLO if valor is None else ttl)
        except Exception:
            logger.warning('Panel del Administrador: no se pudo guardar en caché %s', nombre)
    finally:
        if libre:
            try:
                cache.delete(candado)
            except Exception:
                logger.warning('Panel del Administrador: no se pudo soltar el candado de %s', nombre)
    return valor


def _leer_cache(nombre, llave):
    try:
        return cache.get(llave)
    except Exception:
        logger.warning('Panel del Administrador: no se pudo leer la caché de %s', nombre)
        return None


def _administradores():
    from autenticacion.models import Usuario
    from seguridad.perfiles import GRUPO_ADMINISTRACION
    return set(Usuario.objects.filter(groups__name=GRUPO_ADMINISTRACION).values_list('id', flat=True))


def _empresas(ids):
    from crm.models import PerfilNegocioIA
    if not ids:
        return {}
    return {usuario_id: nombre for usuario_id, nombre in PerfilNegocioIA.objects.filter(
        status=True, usuario_id__in=ids).values_list('usuario_id', 'nombre_empresa') if nombre}


def _topes_de_clientes(ahora):
    """{usuario dueño del perfil: (porcentaje, tope_tokens, periodo)} del tope de IA más usado de cada cliente, con la
    misma suma que `crm.topes_ia.consumo_de_tope` (agente, o todo el cliente: sus agentes, sus claves y su marca), en
    dos consultas para todos los topes; más los clientes con el tope por defecto o el de prueba (`_topes_por_defecto`).
    Ante un mismo cliente, gana el tope propio."""
    from crm.models import ConsumoTokenIA, TopeConsumoIA
    from crm.topes_ia import inicio_periodo
    topes = list(TopeConsumoIA.objects.filter(status=True, activo=True, tope_tokens__gt=0).values(
        'perfil_id', 'perfil__usuario_id', 'agente_id', 'agente__perfil__usuario_id', 'tope_tokens', 'periodo'))
    resultado = _topes_por_defecto()
    if not topes:
        return resultado
    inicio_mes, inicio_dia = inicio_periodo('mes', ahora), inicio_periodo('dia', ahora)
    filas = list(ConsumoTokenIA.objects.filter(fecha__gte=min(inicio_mes, inicio_dia))
                 .values('agente_id', 'agente__perfil_id', 'apikey__perfil_id', 'perfil_id')
                 .annotate(mes=Sum('tokens_total', filter=Q(fecha__gte=inicio_mes)),
                           dia=Sum('tokens_total', filter=Q(fecha__gte=inicio_dia))).order_by())
    for tope in topes:
        campo = 'dia' if tope['periodo'] == 'dia' else 'mes'
        if tope['agente_id']:
            uso = sum(f[campo] or 0 for f in filas if f['agente_id'] == tope['agente_id'])
            dueno = tope['agente__perfil__usuario_id']
        else:
            perfil = tope['perfil_id']
            uso = sum(f[campo] or 0 for f in filas
                      if perfil in (f['agente__perfil_id'], f['apikey__perfil_id'], f['perfil_id']))
            dueno = tope['perfil__usuario_id']
        porcentaje = int(uso * 100 // tope['tope_tokens'])
        if dueno and porcentaje > resultado.get(dueno, (-1,))[0]:
            resultado[dueno] = (porcentaje, tope['tope_tokens'], tope['periodo'])
    return resultado


def _actividad(ahora):
    """{dueño: momento} de la última actividad de cada organización en los últimos `DIAS_SIN_ACTIVIDAD` días: solo lo
    que hace el cliente o su equipo, sin depender de iniciar sesión (las sesiones duran años y «Entrar como» cambia
    `last_login`) y solo con columnas indexadas. Dos fuentes:
    - publicar: piezas del Planificador que ya salieron o están por salir (estado distinto de borrador) con su hora en
      el periodo, por el índice `whatsapp_pubprog_estado_fecha` (estado, programada_para), llevadas al dueño de su
      cuenta;
    - usar la IA: `ConsumoTokenIA` por el índice de `fecha` (y `crm_consumo_usuario_fecha_idx`), llevado a la
      organización con `duenos_de`.
    Los mensajes no cuentan: no hay columna de fecha indexada en mensajes, contactos ni conversaciones, y la del
    contacto mezcla lo recibido. Dos consultas agregadas y las dos de `duenos_de`; se guarda `TTL_ACTIVIDAD` s."""
    from crm.models import ConsumoTokenIA
    from whatsapp.costos_clientes import duenos_de
    from whatsapp.models import PublicacionProgramada
    desde = ahora - timedelta(days=DIAS_SIN_ACTIVIDAD)
    ultima = {}

    def anotar(dueno, momento):
        if dueno and momento and (ultima.get(dueno) is None or momento > ultima[dueno]):
            ultima[dueno] = momento
    estados = [estado for estado, _texto in PublicacionProgramada.ESTADO_CHOICES if estado != 'borrador']
    for f in (PublicacionProgramada.objects.filter(status=True, estado__in=estados, programada_para__gte=desde,
                                                   programada_para__lte=ahora, destinos__status=True)
              .values('destinos__sesion__usuario_id').annotate(m=Max('programada_para')).order_by()):
        anotar(f['destinos__sesion__usuario_id'], f['m'])
    ia = list(ConsumoTokenIA.objects.filter(fecha__gte=desde, usuario__isnull=False).values('usuario_id')
              .annotate(m=Max('fecha')).order_by())
    mapa = duenos_de({f['usuario_id'] for f in ia})
    for f in ia:
        anotar(mapa.get(f['usuario_id']), f['m'])
    return ultima


def _topes_por_defecto():
    """{usuario dueño: (porcentaje, tope, 'mes')} de los clientes con el tope por defecto o el de prueba
    (`crm.claves_defecto.clientes_ia`, que cuenta solo las claves de la plataforma)."""
    from crm.claves_defecto import PROPIO, clientes_ia
    return {f['usuario_id']: (f['porcentaje'], f['tope'], 'mes') for f in clientes_ia().get('filas', [])
            if f['tope_origen'] != PROPIO and f['tope'] and f['porcentaje'] is not None and not f['apagada']}


def datos_clientes(ahora):
    """Clientes: dueños de organización. Parte de los usuarios que lista Clientes de la plataforma
    (`/autenticacion/personas/`, con `PerfilPersona`) pero cuenta menos: solo activos y con el perfil activo, sin los
    administradores de la plataforma ni los invitados (grupo de asesores de `seguridad/invitaciones.py`) y solo el
    dueño de cada organización (`costos_clientes.duenos_de`: su equipo cuenta para él). Con lo que pide atención.
    Doce consultas como mucho, ninguna por cliente."""
    from autenticacion.models import Usuario
    from seguridad.invitaciones import GRUPO_INVITADOS
    from whatsapp.costos_clientes import duenos_de
    from whatsapp.models import DestinoPublicacion, MetricaCuentaDia, SesionWhatsApp
    usuarios = list(Usuario.objects.filter(status=True, is_active=True, is_superuser=False, perfilpersona__status=True)
                    .distinct().values('id', 'first_name', 'last_name', 'username', 'date_joined'))
    fuera = _administradores() | set(Usuario.objects.filter(groups__name=GRUPO_INVITADOS).values_list('id', flat=True))
    candidatos = {u['id']: u for u in usuarios if u['id'] not in fuera}
    mapa = duenos_de(set(candidatos))
    duenos = {u for u in candidatos if mapa.get(u) == u}
    actividad = _en_cache('la actividad de los clientes', 'actividad', _actividad, ahora, ttl=TTL_ACTIVIDAD)

    caidas_q = Q(activo=True, estado__in=ps.ESTADOS_CAIDOS)
    cuentas = {f['usuario_id']: f for f in SesionWhatsApp.objects.filter(status=True).values('usuario_id').annotate(
        total=Count('id'), conectadas=Count('id', filter=Q(activo=True, estado='conectado')),
        caidas=Count('id', filter=caidas_q)).order_by()}
    hoy = ahora.date()
    vencidas = defaultdict(int)
    for fila in (MetricaCuentaDia.objects.filter(status=True, fecha__gte=hoy - timedelta(days=DIAS_COLECTA),
                                                 sesion__status=True, sesion__activo=True, sesion__estado='conectado')
                 .values('sesion_id', 'sesion__usuario_id')
                 .annotate(ultima=Max('fecha'), ultima_sin=Max('fecha', filter=Q(estado='sin_conexion'))).order_by()):
        if fila['ultima_sin'] and fila['ultima_sin'] == fila['ultima']:
            vencidas[fila['sesion__usuario_id']] += 1
    desde = ahora - timedelta(hours=HORAS_FALLIDAS)
    fallidas = {f['sesion__usuario_id']: f['n'] for f in DestinoPublicacion.objects.filter(
        Q(estado='error', ultimo_intento__gte=desde)
        | Q(publicacion__estado='error', publicacion__programada_para__gte=desde,
            publicacion__programada_para__lte=ahora),
        status=True, publicacion__status=True).values('sesion__usuario_id').annotate(
        n=Count('publicacion_id', distinct=True)).order_by()}
    topes = _seguro('los topes de IA de los clientes', _topes_de_clientes, ahora)
    empresas = _empresas(duenos)

    semana = ahora - timedelta(days=DIAS_SEMANA)
    sin_actividad = ahora - timedelta(days=DIAS_SIN_ACTIVIDAD)
    filas = []
    for dueno in duenos:
        fila = candidatos[dueno]
        c = cuentas.get(dueno) or {'total': 0, 'conectadas': 0, 'caidas': 0}
        motivos = []
        if c['caidas']:
            n = c['caidas']
            motivos.append(('caidas', f"{n} {_plural(n, 'cuenta desconectada', 'cuentas desconectadas')}"))
        if vencidas.get(dueno):
            n = vencidas[dueno]
            motivos.append(('vencidas', f"{n} {_plural(n, 'cuenta', 'cuentas')} con el acceso vencido"))
        if fallidas.get(dueno):
            n = fallidas[dueno]
            motivos.append(('fallidas', f"{n} {_plural(n, 'publicación falló', 'publicaciones fallaron')} en 24 h"))
        if topes and dueno in topes and topes[dueno][0] >= UMBRAL_TOPE:
            porcentaje, _tope, periodo = topes[dueno]
            cuando = 'del día' if periodo == 'dia' else 'del mes'
            motivos.append(('tope', f'Pasó su tope de IA {cuando}' if porcentaje >= 100
                            else f'Usó el {porcentaje} % de su tope de IA {cuando}'))
        if not c['total']:
            motivos.append(('sin_redes', 'Sin redes conectadas'))
        ultima = (actividad or {}).get(dueno)
        if (actividad is not None and c['total'] and ultima is None and fila['date_joined']
                and fila['date_joined'] < sin_actividad):
            motivos.append(('sin_actividad', f'Sin publicar ni usar la IA en {DIAS_SIN_ACTIVIDAD} días'))
        filas.append({
            'id': dueno, 'nombre': _nombre_de(fila, empresas), 'cuentas': c['total'], 'conectadas': c['conectadas'],
            'motivos': [{'clave': clave, 'texto': texto} for clave, texto in motivos],
            'peso': min((PESO_MOTIVO[clave] for clave, _t in motivos), default=99),
            'nuevo': bool(fila['date_joined'] and fila['date_joined'] >= semana),
            'activo': bool(ultima and ultima >= semana),
        })
    atencion = sorted((f for f in filas if f['motivos']), key=lambda f: (f['peso'], -len(f['motivos']), f['nombre']))
    topes_leidos, topes = topes is not None, topes or {}
    return {
        'total': len(filas), 'nuevos': sum(1 for f in filas if f['nuevo']),
        'activos': sum(1 for f in filas if f['activo']) if actividad is not None else None,
        'atencion': atencion[:FILAS_ATENCION], 'atencion_total': len(atencion),
        'caidas': sum((cuentas.get(d) or {}).get('caidas', 0) for d in duenos),
        'vencidas': sum(vencidas.get(d, 0) for d in duenos),
        'fallidas': sum(fallidas.get(d, 0) for d in duenos),
        'clientes_fallidas': sum(1 for d in duenos if fallidas.get(d)),
        'tope_cerca': sum(1 for d in duenos if d in topes and UMBRAL_TOPE <= topes[d][0] < 100),
        'tope_pasado': sum(1 for d in duenos if d in topes and topes[d][0] >= 100),
        'topes_leidos': topes_leidos and actividad is not None,
        'nombres': {f['id']: f['nombre'] for f in filas},
    }


def _nombres_para(ids, conocidos):
    """Nombres de clientes para las tablas de dinero: los de `datos_clientes` y, si falta alguno (un administrador con
    sus propias cuentas), los de la base con la misma regla sin correos. Una consulta como mucho."""
    from autenticacion.models import Usuario
    faltan = [i for i in ids if i and i not in conocidos]
    nombres = dict(conocidos)
    if faltan:
        empresas = _empresas(faltan)
        for fila in Usuario.objects.filter(id__in=faltan).values('id', 'first_name', 'last_name', 'username'):
            nombres[fila['id']] = _nombre_de(fila, empresas)
    return nombres


def datos_dinero(hoy):
    """Costos del mes en curso por cliente (`costos_clientes.informe` sin el periodo anterior: plantillas de WhatsApp
    con la tarifa de Meta e IA), la IA de hoy (`costo_ia_por_cliente`) y quiénes son administradores, para dejarlos
    fuera del top de IA. Solo cifras e ids: los nombres se ponen al pintar."""
    from autenticacion.models import Usuario
    from whatsapp import costos_clientes as costos
    informe = costos.informe(hoy.replace(day=1), hoy, anterior=False)
    ia_hoy = costos.costo_ia_por_cliente(hoy, hoy)
    filas = [{'id': f['id'], 'wa': f['wa'], 'ia': f['ia'], 'total': f['total'], 'envios': f['envios']}
             for f in informe['filas']]
    administradores = _administradores() | set(Usuario.objects.filter(is_superuser=True).values_list('id', flat=True))
    return {
        'totales': {k: informe['totales'][k] for k in ('wa', 'ia', 'total', 'envios', 'clientes')},
        'filas': filas, 'administradores': administradores,
        'ia_hoy': sum((v['total'] for v in ia_hoy.values()), CERO),
        'llamadas_hoy': sum(v['llamadas'] for v in ia_hoy.values()),
        'desde': informe['desde'], 'hasta': informe['hasta'],
    }


def datos_ia(ahora):
    """Costo de la IA del mes por función (origen del consumo, con el precio congelado o el de `crm.costos_ia`), los
    topes de la plataforma, las claves de la plataforma con error del proveedor y cuántas llamadas al modelo fallaron en
    24 h (trazas `llm_error` de `TrazaMensajeIA`, sin leer su detalle), y las funciones (uso general, imágenes, video)
    sin una clave de la plataforma que sirva (`crm.ia_disponible.funciones_sin_clave`) y cuántos agentes sin cuenta usan
    una clave de la plataforma (`crm.ia_disponible.agentes_sin_cuenta_con_plataforma`). Seis consultas más las de las
    tres claves elegidas, y las marcas de pausa en `estado_compartido` de las claves globales."""
    from crm import costos_ia
    from crm.models import ApiKeyIA, ConsumoTokenIA
    from crm.topes_ia import consumo_de_plataforma, en_pausa_de_ritmo, filtro_de_plataforma, inicio_periodo, sin_cupo
    from seguridad.models import ParametroSistema
    from whatsapp.models import TrazaMensajeIA
    sin_costo = Q(costo_usd__isnull=True)
    rotulos = {**dict(ConsumoTokenIA._meta.get_field('origen').choices), 'busqueda': 'Búsqueda en el conocimiento',
               'indexacion': 'Indexación de documentos'}
    por_funcion = defaultdict(lambda: {'costo': CERO, 'llamadas': 0})
    for f in (ConsumoTokenIA.objects.filter(fecha__gte=inicio_periodo('mes', ahora)).values('origen', 'modelo')
              .annotate(congelado=Sum('costo_usd'), entrada=Sum('tokens_entrada', filter=sin_costo),
                        salida=Sum('tokens_salida', filter=sin_costo), llamadas=Count('id')).order_by()):
        fila = por_funcion[f['origen'] or 'otro']
        fila['costo'] += (f['congelado'] or CERO) + Decimal(str(costos_ia.costo_usd(f['modelo'], f['entrada'] or 0,
                                                                                    f['salida'] or 0)))
        fila['llamadas'] += f['llamadas']
    funciones = sorted(({'nombre': rotulos.get(origen, origen.replace('_', ' ').capitalize()), **valores}
                        for origen, valores in por_funcion.items()), key=lambda f: (-f['costo'], -f['llamadas']))
    topes = []
    for periodo, parametro, texto in (('dia', 'tope_tokens_diario', 'Tope diario'),
                                      ('mes', 'tope_tokens_mensual', 'Tope mensual')):
        try:
            tope = max(int(ParametroSistema.valor_de(parametro, 0) or 0), 0)
        except (TypeError, ValueError):
            tope = 0
        if tope:
            uso = consumo_de_plataforma(periodo, ahora)
            topes.append({'texto': texto, 'uso': uso, 'tope': tope, 'porcentaje': int(uso * 100 // tope)})
    errores, pausas = [], 0
    for clave in (ApiKeyIA.objects.filter(filtro_de_plataforma(), status=True)
                  .values('id', 'alias', 'estado', 'msgerror')):
        objeto = SimpleNamespace(id=clave['id'], es_global=True)
        nombre = (clave['alias'] or '').strip() or f"Clave {clave['id']}"
        if not clave['estado'] and (clave['msgerror'] or '').strip():
            errores.append({'nombre': nombre, 'texto': 'Desactivada por un error del proveedor'})
        elif clave['estado'] and sin_cupo(objeto):
            errores.append({'nombre': nombre, 'texto': 'En pausa: el proveedor dijo que no tiene cupo'})
        elif clave['estado'] and en_pausa_de_ritmo(objeto):
            pausas += 1
    fallos = TrazaMensajeIA.objects.filter(fecha__gte=ahora - timedelta(hours=HORAS_FALLIDAS),
                                           etapa='llm_error').count()
    from crm.claves_defecto import clientes_ia, falta_corte
    from crm.ia_disponible import agentes_sin_cuenta_con_plataforma, cuentas_sin_memoria_hoy, funciones_sin_clave
    return {'funciones': funciones[:TOP], 'topes': topes, 'errores': errores, 'pausas': pausas, 'fallos': fallos,
            'sin_clave': funciones_sin_clave(), 'por_aprobar': clientes_ia().get('por_aprobar', 0),
            'sin_corte': falta_corte(), 'sin_cuenta': len(agentes_sin_cuenta_con_plataforma()),
            'sin_memoria': cuentas_sin_memoria_hoy(ahora)}


def datos_redes(confi, puede_conexiones):
    """Las seis redes de la plataforma: lo que dice la Puesta en marcha (credenciales, trámites, revisión, interruptor),
    el entorno de TikTok, las cuentas de los clientes por red y los videos de la Bodega por app. También las filas de IA
    de la Puesta en marcha y el latido de WhatsApp Web."""
    from seguridad import conexiones, puesta_en_marcha
    from seguridad.models import VideoAutorizacion
    from seguridad.resumen_plataforma import estado_servicios
    from whatsapp.models import SesionWhatsApp
    servicios = estado_servicios()
    marcha = puesta_en_marcha.calcular(confi, servicios, puede_conexiones)
    capacidades, otras = defaultdict(list), []
    for fila in marcha['filas']:
        resumen = {k: fila[k] for k in ('clave', 'nombre', 'icono', 'estado', 'estado_texto', 'falta', 'url', 'boton',
                                        'nota')}
        red = fila['clave'].split('_')[0]
        (capacidades[red] if red in ps.CATALOGO_REDES else otras).append(resumen)
    por_red = defaultdict(lambda: {'total': 0, 'conectadas': 0, 'problemas': 0, 'pausadas': 0})
    for f in SesionWhatsApp.objects.filter(status=True).values('proveedor').annotate(
            total=Count('id'), conectadas=Count('id', filter=Q(activo=True, estado='conectado')),
            problemas=Count('id', filter=Q(activo=True, estado__in=ps.ESTADOS_CAIDOS)),
            pausadas=Count('id', filter=Q(activo=False))).order_by():
        red = ps.RED_DE_PROVEEDOR.get(f['proveedor'])
        if red:
            for campo in ('total', 'conectadas', 'problemas', 'pausadas'):
                por_red[red][campo] += f[campo]
    entorno = conexiones.TEXTO_ENTORNO_TIKTOK.get(conexiones.entorno_tiktok(), '')
    videos = defaultdict(dict)
    for f in (VideoAutorizacion.objects.filter(status=True, estado__in=tuple(TEXTO_VIDEO)).values('red', 'estado')
              .annotate(n=Count('id')).order_by()):
        videos[f['red']][f['estado']] = f['n']
    redes = []
    for clave in ps.REDES:
        filas = sorted(capacidades.get(clave, []), key=lambda f: ORDEN_ESTADO_RED.get(f['estado'], 9))
        redes.append({
            'clave': clave, 'nombre': ps.NOMBRE_RED[clave], 'icono': ps.ICONO_RED[clave], 'capacidades': filas,
            'estado': filas[0]['estado'] if filas else 'lista', 'cuentas': dict(por_red[clave]),
            'modo': entorno if clave == 'tiktok' else '',
        })
    apps = dict(VideoAutorizacion.REDES)
    resumen_videos = []
    for app in apps:
        estados = videos.get(app)
        if estados:
            partes = [f"{estados[e]} " + (TEXTO_VIDEO[e] if e == 'enviado'
                                          else _plural(estados[e], TEXTO_VIDEO[e], TEXTO_VIDEO[e] + 's'))
                      for e in TEXTO_VIDEO if estados.get(e)]
            resumen_videos.append({'app': apps[app], 'texto': ', '.join(partes)})
    return {
        'redes': redes, 'otras': otras, 'nodo_vivo': servicios.get('nodo_vivo'),
        'latido': servicios.get('ultimo_latido'), 'servicios_disponibles': servicios.get('disponible'),
        'videos': resumen_videos,
        'videos_rechazados': sum(estados.get('rechazado', 0) for estados in videos.values()),
    }


def _respaldo_de_carpeta(carpeta):
    ultimo = None
    with os.scandir(carpeta) as entradas:
        for entrada in entradas:
            if PATRON_RESPALDO.match(entrada.name) and entrada.is_file():
                datos = entrada.stat()
                if ultimo is None or datos.st_mtime > ultimo[0]:
                    ultimo = (datos.st_mtime, datos.st_size)
    if ultimo is None:
        return {'leido': True, 'fecha': None, 'tamano': ''}
    return {'leido': True, 'fecha': datetime.fromtimestamp(ultimo[0]), 'tamano': _tamano(ultimo[1])}


def _respaldo_del_registro(ruta):
    """Última línea «respaldo listo» del registro del respaldo nocturno (lo escribe /usr/local/sbin/mensajeria-respaldo;
    se puede leer aunque la carpeta de respaldos sea solo de root). Lee solo el final del archivo."""
    with open(ruta, 'rb') as archivo:
        archivo.seek(0, os.SEEK_END)
        archivo.seek(max(archivo.tell() - 8192, 0))
        lineas = archivo.read().decode('utf-8', 'replace').splitlines()
    for linea in reversed(lineas):
        encontrado = LINEA_RESPALDO.match(linea.strip())
        if encontrado:
            try:
                fecha = datetime.fromisoformat(encontrado.group(1))
            except ValueError:
                continue
            if fecha.tzinfo is not None:
                fecha = timezone.localtime(fecha) if settings.USE_TZ else fecha.astimezone().replace(tzinfo=None)
            return {'leido': True, 'fecha': fecha, 'tamano': encontrado.group(2)}
    return {'leido': True, 'fecha': None, 'tamano': ''}


def _tamano(bytes_):
    for unidad in ('B', 'KB', 'MB', 'GB'):
        if bytes_ < 1024 or unidad == 'GB':
            return f'{bytes_:.0f} {unidad}' if unidad == 'B' else f'{bytes_:.1f} {unidad}'.replace('.', ',')
        bytes_ /= 1024
    return ''


def respaldo(carpeta=None, registro=None):
    """Fecha y tamaño del último respaldo nocturno (`media/respaldos_bd/mensajeria_*.dump`). La carpeta es solo de
    root: si no se puede leer se usa el registro del respaldo; si tampoco, `leido` es False (no se sabe, no «falta»)."""
    carpeta = carpeta or os.path.join(str(settings.MEDIA_ROOT), CARPETA_RESPALDOS)
    try:
        encontrado = _respaldo_de_carpeta(carpeta)
        if encontrado['fecha'] is not None:
            return encontrado
    except OSError:
        pass
    try:
        return _respaldo_del_registro(registro or REGISTRO_RESPALDOS)
    except OSError:
        return {'leido': False, 'fecha': None, 'tamano': ''}


def datos_salud(ahora):
    """Respaldo de anoche e importador de historial: trabajos activos y cuentas cuya última importación terminó con
    error en los últimos días. Dos consultas."""
    from whatsapp.models import ESTADOS_HISTORIAL_ACTIVOS, ImportacionHistorial
    ultimas = ImportacionHistorial.objects.filter(status=True).values('sesion_id').annotate(m=Max('id')).values('m')
    desde = ahora - timedelta(days=DIAS_IMPORTACION)
    con_error = (ImportacionHistorial.objects.filter(status=True, estado='error', id__in=Subquery(ultimas))
                 .filter(Q(terminada_en__gte=desde) | Q(fecha_modificacion__gte=desde)).count())
    activas = ImportacionHistorial.objects.filter(status=True, estado__in=ESTADOS_HISTORIAL_ACTIVOS).count()
    return {'respaldo': respaldo(), 'importaciones_error': con_error, 'importaciones_activas': activas}


def _accesos(es_superusuario, rutas):
    """Accesos rápidos con el nombre del menú; solo los que el usuario abre. Una consulta."""
    from whatsapp import bandeja
    from seguridad.etapas import RENOMBRES_MENU
    from seguridad.models import Modulo
    nombres = {url: nombre for url, nombre in Modulo.objects.filter(
        status=True, url__in=[url for url, _i in ACCESOS]).values_list('url', 'nombre')}
    salida = []
    for url, icono in ACCESOS:
        if url not in nombres or (url in SOLO_SUPERUSUARIO and not es_superusuario):
            continue
        if bandeja.puede_abrir(rutas, url):
            salida.append({'url': url, 'icono': icono, 'nombre': RENOMBRES_MENU.get(url, nombres[url])})
    return salida


def _abre(permiso, url):
    return url if permiso(url) else ''


def _cuadros(cli, red, ia, salud, permiso, ahora):
    """La franja de arriba: un cuadro por cosa que exige acción hoy (nunca en cero), de lo más a lo menos urgente."""
    cuadros = []
    if cli and (cli['caidas'] or cli['vencidas']):
        n = cli['caidas'] + cli['vencidas']
        partes = []
        if cli['caidas']:
            partes.append(f"{cli['caidas']} {_plural(cli['caidas'], 'desconectada', 'desconectadas')}")
        if cli['vencidas']:
            partes.append(f"{cli['vencidas']} con acceso vencido")
        cuadros.append({'clave': 'cuentas', 'titulo': 'Cuentas caídas', 'icono': 'fa fa-link-slash', 'total': n,
                        'nota': ' · '.join(partes), 'boton': 'Ver cuentas', 'url': _abre(permiso, URL_CUENTAS),
                        'urgente': True})
    if cli and cli['fallidas']:
        k = cli['clientes_fallidas']
        cuadros.append({'clave': 'fallidas', 'titulo': 'Publicaciones fallidas', 'icono': 'fa fa-calendar-xmark',
                        'total': cli['fallidas'],
                        'nota': f"En las últimas 24 h, de {k} {_plural(k, 'cliente', 'clientes')}",
                        'boton': 'Ver clientes', 'url': '#pa-clientes', 'urgente': True})
    if ia and ia['errores']:
        n = len(ia['errores'])
        cuadros.append({'clave': 'ia_errores', 'titulo': 'Claves de IA con error', 'icono': 'fa fa-robot', 'total': n,
                        'nota': ia['errores'][0]['texto'], 'boton': 'Ver claves', 'url': _abre(permiso, URL_CLAVES_IA),
                        'urgente': True})
    elif ia and ia.get('fallos'):
        cuadros.append({'clave': 'ia_fallos', 'titulo': 'Fallos de la IA', 'icono': 'fa fa-robot',
                        'total': ia['fallos'],
                        'nota': 'Llamadas al modelo que fallaron en las últimas 24 h', 'boton': 'Ver trazas',
                        'url': _abre(permiso, URL_TRAZAS_ERROR), 'urgente': False})
    if ia and ia.get('sin_clave'):
        faltan = ia['sin_clave']
        nombres = ', '.join(faltan[:-1]) + ' y ' + faltan[-1] if len(faltan) > 1 else faltan[0]
        cuadros.append({'clave': 'ia_sin_clave', 'titulo': f'Falta la clave de IA para {nombres}', 'icono': 'fa fa-key',
                        'total': len(faltan), 'sin_cifra': True,
                        'nota': 'Los clientes no pueden usar la IA de la plataforma para eso', 'boton': 'Elegir clave',
                        'url': _abre(permiso, URL_CLAVES_IA), 'urgente': True})
    if ia and ia.get('sin_corte'):
        cuadros.append({'clave': 'ia_sin_corte', 'titulo': 'Falta la fecha de corte de aprobación de IA',
                        'icono': 'fa fa-calendar-xmark', 'total': 0, 'sin_cifra': True,
                        'nota': 'Todas las cuentas sin elección guardada usan el tope de prueba hasta fijarla',
                        'boton': 'Ver clientes', 'url': _abre(permiso, URL_LIMITES_IA), 'urgente': True})
    if ia and ia.get('por_aprobar'):
        n = ia['por_aprobar']
        cuadros.append({'clave': 'ia_por_aprobar', 'titulo': f"{_plural(n, 'Cuenta nueva', 'Cuentas nuevas')} por aprobar para IA",
                        'icono': 'fa fa-user-check', 'total': n,
                        'nota': 'Usan el tope de prueba hasta que las apruebes', 'boton': 'Revisar',
                        'url': _abre(permiso, URL_LIMITES_IA), 'urgente': False})
    if ia and ia.get('sin_memoria'):
        n = ia['sin_memoria']
        cuadros.append({'clave': 'ia_sin_memoria',
                        'titulo': (f"{n} {_plural(n, 'cuenta se quedó', 'cuentas se quedaron')} hoy sin memoria "
                                   'de conversación'),
                        'icono': 'fa fa-brain', 'total': n, 'sin_cifra': True,
                        'nota': 'Llegaron a su tope diario de memoria; sus asistentes siguen respondiendo',
                        'boton': 'Ver límites', 'url': _abre(permiso, URL_LIMITES_IA), 'urgente': False})
    if ia and ia.get('sin_cuenta'):
        n = ia['sin_cuenta']
        cuadros.append({'clave': 'ia_sin_cuenta',
                        'titulo': f"{n} {_plural(n, 'agente sin cuenta usa', 'agentes sin cuenta usan')} la IA de la plataforma",
                        'icono': 'fa fa-robot', 'total': n, 'sin_cifra': True,
                        'nota': 'Solo responden los mensajes, con un presupuesto diario propio; en el chat web y el '
                                'servicio web dan un mensaje neutro. Asígnales una cuenta', 'boton': 'Ver límites',
                        'url': _abre(permiso, URL_LIMITES_IA), 'urgente': False})
    if cli and (cli['tope_pasado'] or cli['tope_cerca']):
        n = cli['tope_pasado'] + cli['tope_cerca']
        nota = (f"{cli['tope_pasado']} ya lo {_plural(cli['tope_pasado'], 'pasó', 'pasaron')}" if cli['tope_pasado']
                else f'Sobre el {UMBRAL_TOPE} % de su tope')
        cuadros.append({'clave': 'topes', 'titulo': 'Clientes en su tope de IA', 'icono': 'fa fa-gauge-high',
                        'total': n,
                        'nota': nota, 'boton': 'Ver topes', 'url': _abre(permiso, URL_LIMITES_IA),
                        'urgente': bool(cli['tope_pasado'])})
    if red:
        capacidades = [c for r in red['redes'] for c in r['capacidades']] + red['otras']
        pendientes = [c for c in capacidades if c['estado'] in ('falta', 'manual')]
        if pendientes or red['videos_rechazados']:
            partes = [f"{c['nombre']}: {TEXTO_ESTADO_RED[c['estado']].lower()}" for c in pendientes[:2]]
            if red['videos_rechazados']:
                v = red['videos_rechazados']
                partes.append(f"{v} {_plural(v, 'video rechazado', 'videos rechazados')}")
            cuadros.append({'clave': 'conexiones', 'titulo': 'Por completar en la plataforma',
                            'icono': 'fa fa-plug-circle-exclamation',
                            'total': len(pendientes) + red['videos_rechazados'],
                            'nota': ' · '.join(partes), 'boton': 'Ver qué falta',
                            'url': _abre(permiso, URL_PUESTA_EN_MARCHA), 'urgente': False})
    if salud and salud['importaciones_error']:
        n = salud['importaciones_error']
        cuadros.append({'clave': 'importaciones', 'titulo': 'Historial con error',
                        'icono': 'fa fa-clock-rotate-left', 'total': n,
                        'nota': f"{_plural(n, 'Cuenta', 'Cuentas')} cuya última importación de publicaciones falló",
                        'boton': 'Ver cuentas', 'url': _abre(permiso, URL_CUENTAS), 'urgente': False})
    if salud and salud['respaldo']['leido'] and not _respaldo_reciente(salud['respaldo'], ahora):
        fecha = salud['respaldo']['fecha']
        cuadros.append({'clave': 'respaldo', 'titulo': 'Falta el respaldo de anoche', 'icono': 'fa fa-database',
                        'total': 0, 'sin_cifra': True,
                        'nota': (f'El último es del {fecha:%d/%m/%Y %H:%M}' if fecha
                                 else 'No se encontró un respaldo reciente'),
                        'boton': 'Ver respaldos', 'url': _abre(permiso, URL_RESPALDOS), 'urgente': True})
    return cuadros


def _respaldo_reciente(datos, ahora):
    return bool(datos.get('fecha')) and ahora - datos['fecha'] <= timedelta(hours=HORAS_RESPALDO)


def _frase(cuadros):
    if not cuadros:
        return None
    primero = cuadros[0]
    n = primero['total']
    frases = {
        'cuentas': (f"{n} {_plural(n, 'cuenta de cliente', 'cuentas de clientes')}",
                    f" {_plural(n, 'necesita', 'necesitan')} reconectarse"),
        'fallidas': (f"{n} {_plural(n, 'publicación', 'publicaciones')}",
                     f" {_plural(n, 'falló', 'fallaron')} en las últimas 24 h"),
        'ia_errores': (f"{n} {_plural(n, 'clave de IA', 'claves de IA')}",
                       f" de la plataforma {_plural(n, 'tiene', 'tienen')} error"),
        'ia_fallos': (f"{n} {_plural(n, 'llamada', 'llamadas')} a la IA",
                      f" {_plural(n, 'falló', 'fallaron')} en 24 h"),
        'topes': (f"{n} {_plural(n, 'cliente', 'clientes')}", f" {_plural(n, 'está', 'están')} en su tope de IA"),
        'ia_sin_corte': ('Falta la fecha de corte', ' de aprobación de IA'),
        'ia_por_aprobar': (f"{n} {_plural(n, 'cuenta nueva', 'cuentas nuevas')}", ' por aprobar para IA'),
        'ia_sin_memoria': (f"{n} {_plural(n, 'cuenta', 'cuentas')}",
                           f" {_plural(n, 'se quedó', 'se quedaron')} hoy sin memoria de conversación"),
        'ia_sin_cuenta': (f"{n} {_plural(n, 'agente sin cuenta', 'agentes sin cuenta')}",
                          f" {_plural(n, 'usa', 'usan')} la IA de la plataforma"),
        'ia_sin_clave': ('Falta la clave de IA', f" para {primero.get('titulo', '').split(' para ', 1)[-1]}"),
        'conexiones': (f"{n} {_plural(n, 'cosa', 'cosas')}", ' por completar en la plataforma'),
        'importaciones': (f"{n} {_plural(n, 'importación', 'importaciones')}", ' de historial con error'),
        'respaldo': ('Falta el respaldo', ' de anoche'),
    }
    return frases[primero['clave']]


def _fila_cliente(fila, es_superusuario, permiso):
    """Botón de una fila de «Clientes que necesitan atención»: el superusuario «Entrar como» ese cliente (formulario
    POST de `cambiarSesionView`, que lo deja en el `/panel/` del cliente). `path` es la vuelta: `regresarSesionView`
    lleva ahí al pulsar «Volver a mi usuario», así que va el panel del Administrador. Los demás van al resumen por
    usuario."""
    return {**fila, 'entrar': {'pk': fila['id'], 'path': VOLVER_A} if es_superusuario else None,
            'url': '' if es_superusuario else _abre(permiso, URL_USUARIOS)}


def _dinero_para_pintar(dinero_, nombres, ver_costos, ver_ia):
    """Tablas de costos (top por WhatsApp) e IA (top de clientes: sin «Sistema» ni administradores) con nombres y
    barras, solo de lo que quien mira puede abrir."""
    if not dinero_ or not (ver_costos or ver_ia):
        return None, None
    filas = dinero_['filas']
    ids = [f['id'] for f in filas]
    nombres = _seguro('los nombres de los clientes', _nombres_para, ids, nombres or {}) or (nombres or {})

    def nombre(i):
        return nombres.get(i, f'Cliente {i}') if i else 'Sin cliente asignado'
    costos = ia = None
    if ver_costos:
        por_wa = sorted((f for f in filas if f['wa']), key=lambda f: -f['wa'])[:TOP]
        maximo_wa = por_wa[0]['wa'] if por_wa else 0
        costos = {
            'totales': dinero_['totales'],
            'top': [{'nombre': nombre(f['id']), 'valor': dinero(f['wa']), 'envios': f['envios'],
                     'ancho': ancho(f['wa'], maximo_wa)} for f in por_wa],
            'total_wa': dinero(dinero_['totales']['wa']), 'total': dinero(dinero_['totales']['total']),
            'envios': dinero_['totales']['envios'],
        }
    if ver_ia:
        fuera = dinero_.get('administradores') or set()
        por_ia = sorted((f for f in filas if f['ia'] and f['id'] and f['id'] not in fuera),
                        key=lambda f: -f['ia'])[:TOP]
        maximo_ia = por_ia[0]['ia'] if por_ia else 0
        ia = {'hoy': dinero(dinero_['ia_hoy']), 'llamadas_hoy': dinero_['llamadas_hoy'],
              'mes': dinero(dinero_['totales']['ia']),
              'top': [{'nombre': nombre(f['id']), 'valor': dinero(f['ia']), 'ancho': ancho(f['ia'], maximo_ia)}
                      for f in por_ia]}
    return costos, ia


def _rutas(usuario):
    from whatsapp.bandeja import rutas_del_usuario
    return rutas_del_usuario(usuario)


def panel(usuario, rutas=None, confi=None, ahora=None, calcular_rutas=False):
    """Todo lo que pinta el panel del perfil Administrador. Nunca lanza: cada bloque que falla sale como None y, si
    falla lo demás, sale el panel mínimo con «No se pudo comprobar todo». `calcular_rutas`: lee aquí las pantallas que
    el usuario abre (`rutas_del_usuario`, None = todas), dentro de la misma protección."""
    ahora = ahora or timezone.now()
    try:
        if calcular_rutas:
            rutas = _rutas(usuario)
        return _panel(usuario, rutas, confi, ahora)
    except Exception:
        logger.exception('Panel del Administrador: no se pudo armar el panel')
        return {'saludo': {'texto': 'Hola', 'fecha': ''},
                'ahora': {'cuadros': [], 'frase': None, 'tranquilo': False, 'hora': f'{ahora:%H:%M}',
                          'incompleto': True},
                'clientes': None, 'ia': None, 'costos': None, 'redes': None, 'salud': None, 'accesos': [],
                'es_superusuario': False, 'url_resumen': '',
                'ver': {'clientes': True, 'ia': True, 'costos': True, 'redes': True}}


def _panel(usuario, rutas, confi, ahora):
    from whatsapp import bandeja
    es_superusuario = bool(getattr(usuario, 'is_superuser', False))

    def permiso(url):
        ruta = url.split('#', 1)[0].split('?', 1)[0]
        return bool(ruta) and (es_superusuario or ruta not in SOLO_SUPERUSUARIO) and bandeja.puede_abrir(rutas, ruta)

    ver = {'clientes': permiso(URL_CLIENTES) or permiso(URL_RESUMEN), 'ia': permiso(URL_USO_IA),
           'costos': permiso(URL_COSTOS), 'redes': es_superusuario or permiso(URL_RESUMEN),
           'salud': permiso(URL_RESUMEN)}
    hoy = ahora.date()
    cli = _en_cache('los clientes', 'clientes', datos_clientes, ahora) if ver['clientes'] else None
    dinero_ = (_en_cache('los costos del mes', f'dinero:{hoy:%Y%m%d}', datos_dinero, hoy)
               if ver['costos'] or ver['ia'] else None)
    ia = _en_cache('la IA', 'ia', datos_ia, ahora) if ver['ia'] else None
    red = (_en_cache('las redes de la plataforma', f"redes:{'su' if es_superusuario else 'admin'}", datos_redes, confi,
                     es_superusuario) if ver['redes'] else None)
    salud = _en_cache('la salud técnica', 'salud', datos_salud, ahora) if ver['salud'] else None
    accesos = _seguro('los accesos rápidos', _accesos, es_superusuario, rutas) or []

    cuadros = _seguro('la franja de ahora', _cuadros, cli, red, ia, salud, permiso, ahora)
    leidos = [(cli, ver['clientes']), (dinero_, ver['costos'] or ver['ia']), (ia, ver['ia']), (red, ver['redes']),
              (salud, ver['salud'])]
    incompleto = (cuadros is None or any(visible and bloque is None for bloque, visible in leidos)
                  or bool(cli and not cli.get('topes_leidos', True)))
    cuadros = cuadros or []
    costos, ia_dinero = _dinero_para_pintar(dinero_, (cli or {}).get('nombres'), ver['costos'], ver['ia'])
    datos = {
        'saludo': ps.saludo(usuario, ahora),
        'ahora': ({'cuadros': cuadros, 'frase': _frase(cuadros), 'tranquilo': not cuadros and not incompleto,
                   'hora': f'{ahora:%H:%M}', 'incompleto': incompleto} if any(ver.values()) else None),
        'clientes': None, 'ia': None, 'costos': None, 'redes': None, 'salud': None, 'accesos': accesos,
        'es_superusuario': es_superusuario, 'ver': ver,
        'url_resumen': _abre(permiso, URL_RESUMEN),
    }
    if cli:
        datos['clientes'] = {**{k: cli[k] for k in ('total', 'nuevos', 'activos', 'atencion_total')},
                             'atencion': [_fila_cliente(f, es_superusuario, permiso) for f in cli['atencion']],
                             'url': _abre(permiso, URL_CLIENTES) or _abre(permiso, URL_USUARIOS),
                             'dias_sin_actividad': DIAS_SIN_ACTIVIDAD}
        datos['clientes']['mas'] = max(cli['atencion_total'] - len(cli['atencion']), 0)
    if ver['ia'] and (ia or ia_dinero):
        funciones = (ia or {}).get('funciones') or []
        maximo = funciones[0]['costo'] if funciones else 0
        datos['ia'] = {**(ia_dinero or {}), 'dinero': ia_dinero is not None,
                       'funciones': [{'nombre': f['nombre'], 'valor': dinero(f['costo']), 'llamadas': f['llamadas'],
                                      'ancho': ancho(f['costo'], maximo)} for f in funciones],
                       'topes': [{**t, 'uso_texto': ps.cifra(t['uso']), 'tope_texto': ps.cifra(t['tope']),
                                  'ancho': ancho(min(t['uso'], t['tope']), t['tope'])}
                                 for t in (ia or {}).get('topes', [])],
                       'errores': (ia or {}).get('errores', []), 'pausas': (ia or {}).get('pausas', 0),
                       'fallos': (ia or {}).get('fallos', 0), 'url_fallos': _abre(permiso, URL_TRAZAS_ERROR),
                       'claves': (red or {}).get('otras', []),
                       'url': _abre(permiso, URL_CONSUMO_USUARIO), 'url_uso': _abre(permiso, URL_USO_IA)}
    if costos:
        datos['costos'] = {**costos, 'url': _abre(permiso, URL_COSTOS), 'mes': ps.MESES[hoy.month - 1]}
    if red:
        redes = [{**r, 'capacidades': [{**c, 'url': c['url'] if c['url'] and permiso(c['url']) else ''}
                                       for c in r['capacidades']]} for r in red['redes']]
        datos['redes'] = {**red, 'redes': redes,
                          'url': URL_CONEXIONES if es_superusuario else _abre(permiso, URL_PUESTA_EN_MARCHA),
                          'url_bodega': URL_BODEGA if es_superusuario else '',
                          'texto_estado': TEXTO_ESTADO_RED}
    if ver['salud']:
        resp = (salud or {}).get('respaldo') or {'leido': False, 'fecha': None, 'tamano': ''}
        datos['salud'] = {
            'respaldo': {**resp, 'reciente': _respaldo_reciente(resp, ahora), 'hace': ps.hace(resp['fecha'], ahora)},
            'importador': salud is not None,
            'importaciones_activas': (salud or {}).get('importaciones_activas', 0),
            'importaciones_error': (salud or {}).get('importaciones_error', 0),
            'nodo_vivo': (red or {}).get('nodo_vivo'),
            'servicios_disponibles': (red or {}).get('servicios_disponibles'),
            'latido': ps.hace((red or {}).get('latido'), ahora),
            'url_respaldos': _abre(permiso, URL_RESPALDOS), 'url_cuentas': _abre(permiso, URL_CUENTAS),
        }
    return datos
