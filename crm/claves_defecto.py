"""Claves de IA por defecto de la plataforma: la de «uso general», la de «imágenes» y la de «video». El cliente nunca
elige clave.

El administrador las elige en Configurar IA. Se guardan sin migración en `ParametroSistema` (grupo `general`,
`editable=False`: no salen en las listas de parámetros) con el id de una `ApiKeyIA` global, más la «IA de la
plataforma» de cada cliente (`ia_plataforma_perfil_<id>`: apagada, texto o completa; sin fila, ENCENDIDA por defecto,
como «completa») y el tope mensual por defecto de los clientes sin tope propio (`ia_tope_mensual_por_defecto`; sin fila,
`TOPE_SUGERIDO`; 0 = sin tope).

- `clave_por_defecto(funcion)`: la clave elegida si sigue activa y global (en imágenes, además, de un modelo que genere
  imágenes); si no hay, en `general` lo de siempre (`crm.ia_config.resolver_key_default(None)`) y en `imagenes` None.
  No aplica topes: quien la use la pasa por `topes_ia.clave_disponible()` y `topes_ia.evaluar_topes()`.
- `clave_general_para_agente(agente)`: la clave de uso general elegida, solo si el cliente del agente puede usar la IA
  de la plataforma (`puede_usar_plataforma`). La usa `crm.topes_ia.claves_para`.
- `clave_general_para_contenido(perfil_id)`: la de uso general para el contenido de una marca, con todo lo que decide
  `crm.ia_disponible.estado` (IA del cliente, tope de la clave, topes globales, del cliente y por defecto).

A prueba de fallos: cada lectura va en su propio punto de guardado (ATOMIC_REQUESTS) y un error cuenta como «sin clave
elegida» o «IA del cliente apagada». Documentación: .ai/docs/claves_por_defecto.md.
"""
import logging
from datetime import datetime

from django.db import transaction
from django.db.models import Count, Q

logger = logging.getLogger(__name__)

GENERAL = 'general'
IMAGENES = 'imagenes'
VIDEO = 'video'
FUNCIONES = (GENERAL, IMAGENES, VIDEO)
PARAMETRO = {GENERAL: 'ia_clave_uso_general', IMAGENES: 'ia_clave_imagenes', VIDEO: 'ia_clave_video'}
ETIQUETA_FILA = {
    PARAMETRO[GENERAL]: 'Clave de IA de uso general (id de una ApiKeyIA global)',
    PARAMETRO[IMAGENES]: 'Clave de IA de imágenes (id de una ApiKeyIA global)',
    PARAMETRO[VIDEO]: 'Clave de IA de video (id de una ApiKeyIA global)',
}
NOMBRE_FUNCION = {GENERAL: 'la clave de uso general', IMAGENES: 'la clave de imágenes', VIDEO: 'la clave de video'}
CLIENTE = 'cliente'
TOPE = 'tope'
PREFIJO_CLIENTE = 'ia_plataforma_perfil_'
PARAMETRO_TOPE = 'ia_tope_mensual_por_defecto'
TOPE_MAXIMO = 10 ** 12
POR_DEFECTO, PROPIO, PRUEBA = 'por_defecto', 'propio', 'prueba'
APROBAR, TOPE_PRUEBA, TOPE_DIA_PRUEBA = 'aprobar', 'tope_prueba', 'tope_dia_prueba'
PARAMETRO_CORTE = 'ia_aprobacion_corte'
PARAMETRO_TOPE_PRUEBA = 'ia_tope_prueba_mensual'
PARAMETRO_TOPE_DIA_PRUEBA = 'ia_tope_diario_sin_aprobar'
TOPE_PRUEBA_SUGERIDO = 50_000
TOPE_DIA_PRUEBA_SUGERIDO = 500_000
TOPES = {TOPE: (PARAMETRO_TOPE, 'TOPE_SUGERIDO'), TOPE_PRUEBA: (PARAMETRO_TOPE_PRUEBA, 'TOPE_PRUEBA_SUGERIDO'),
         TOPE_DIA_PRUEBA: (PARAMETRO_TOPE_DIA_PRUEBA, 'TOPE_DIA_PRUEBA_SUGERIDO')}
ETIQUETA_TOPE = {TOPE: 'Tope mensual por defecto de la IA de la plataforma por cliente (tokens; 0 = sin tope)',
                 TOPE_PRUEBA: 'Tope mensual de prueba de las cuentas por aprobar (tokens; 0 = sin IA hasta aprobar)',
                 TOPE_DIA_PRUEBA: 'Tope diario de todas las cuentas por aprobar juntas (tokens; 0 = sin tope)'}
NOMBRE_TOPE = {TOPE: 'el tope mensual por defecto', TOPE_PRUEBA: 'el tope mensual de prueba',
               TOPE_DIA_PRUEBA: 'el tope diario de las cuentas por aprobar'}
SIN_VALOR_TOPE = {TOPE: 'sin tope', TOPE_PRUEBA: 'sin IA hasta aprobar', TOPE_DIA_PRUEBA: 'sin tope'}
AVISO_CERO = {TOPE: 'Con 0, los clientes aprobados sin tope propio usan la IA de la plataforma sin límite mensual.',
              TOPE_DIA_PRUEBA: 'Con 0, las cuentas por aprobar no tienen tope diario entre todas: solo las frena su tope '
                               'mensual de prueba.'}
ERROR_TOPE = {TOPE: 'Escribe el tope en tokens, solo números: 0 deja a los clientes aprobados sin tope.',
              TOPE_PRUEBA: 'Escribe el tope en tokens, solo números: 0 deja a las cuentas por aprobar sin IA hasta que '
                           'las apruebes.',
              TOPE_DIA_PRUEBA: 'Escribe el tope en tokens, solo números: 0 deja sin tope diario a las cuentas por aprobar.'}
ORIGENES_CON_PRESUPUESTO = ('chat_crm', 'widget')
ORIGENES_FUERA_DEL_TOPE = ORIGENES_CON_PRESUPUESTO + ('busqueda',)
LIMITE_LISTA_CLIENTES = 200
TTL_PERFIL_SEG = 60
APAGADA, TEXTO, COMPLETA = 'apagada', 'texto', 'completa'
NIVELES = {APAGADA: 'Apagada', TEXTO: 'Solo texto', COMPLETA: 'Completa'}
ESTADOS_CLIENTE = {POR_DEFECTO: 'Encendida (por defecto)', TEXTO: 'Encendida', COMPLETA: 'Encendida',
                   APAGADA: 'Apagada por el administrador', PRUEBA: 'Por aprobar'}
TOPE_SUGERIDO = 2_000_000
LIMITE_CLAVES = 100

CAPACIDADES_MODELO = {
    'gemini-2.5-flash-image': frozenset({'imagenes', 'edita'}),
    'gemini-2.5-flash-image-preview': frozenset({'imagenes', 'edita'}),
    'gemini-2.0-flash-preview-image-generation': frozenset({'imagenes', 'edita'}),
    'gemini-3-pro-image': frozenset({'imagenes', 'edita'}),
    'gemini-3.1-flash-image': frozenset({'imagenes', 'edita'}),
    'gemini-3.1-flash-lite-image': frozenset({'imagenes', 'edita'}),
    'image-01': frozenset({'imagenes'}),
    'image-01-live': frozenset({'imagenes'}),
    'MiniMax-H3': frozenset({'video', 'video_desde_imagen'}),
    'MiniMax-H3-Lite': frozenset({'video', 'video_desde_imagen'}),
    'MiniMax-H3-Highspeed': frozenset({'video', 'video_desde_imagen'}),
    'MiniMax-Hailuo': frozenset({'video'}),
    'magnific-flux-2-pro': frozenset({'imagenes', 'edita'}),
    'magnific-kling-v2-6-pro': frozenset({'video', 'video_desde_imagen'}),
}
MODELOS_IMAGEN = tuple(modelo for modelo, capacidad in CAPACIDADES_MODELO.items() if 'imagenes' in capacidad)
MODELOS_VIDEO = tuple(modelo for modelo, capacidad in CAPACIDADES_MODELO.items() if 'video' in capacidad)


def capacidades(modelo):
    """Capacidades conocidas del modelo. La capacidad es del modelo, no de la clave: un modelo que no está en el
    diccionario solo responde texto."""
    return CAPACIDADES_MODELO.get((modelo or '').strip(), frozenset())


def genera_imagenes(clave):
    return 'imagenes' in capacidades(getattr(clave, 'modelo', ''))


def genera_video(clave):
    return 'video' in capacidades(getattr(clave, 'modelo', ''))


def problema(clave, funcion):
    """'' si `clave` puede ser la clave por defecto de `funcion`; si no, el motivo, para el administrador."""
    if clave is None or not clave.status:
        return 'La clave no existe o fue eliminada.'
    if not clave.es_global or clave.perfil_id:
        return 'Solo se puede elegir una clave global de la plataforma.'
    if not clave.estado:
        return 'La clave está desactivada.'
    if funcion == IMAGENES and not genera_imagenes(clave):
        return 'El modelo de esta clave no genera imágenes.'
    if funcion == VIDEO and not genera_video(clave):
        return 'El modelo de esta clave no genera video.'
    if funcion == GENERAL and genera_imagenes(clave):
        return 'Esta clave es de imágenes: no puede responder conversaciones.'
    if funcion == GENERAL and genera_video(clave):
        return 'Esta clave es de video: no puede responder conversaciones.'
    return ''


def _ultimos_de(texto):
    texto = (texto or '').strip()
    return texto[-4:] if len(texto) >= 12 else ''


def ultimos(clave):
    """Los 4 últimos caracteres de la clave, calculados en el servidor; '' si es demasiado corta para mostrarlos."""
    return _ultimos_de(getattr(clave, 'descripcion', ''))


def nombre_seguro(alias, proveedor, modelo, texto_clave):
    """Nombre de una clave para listas y registros: su alias o «proveedor · modelo · …1234». Nunca la clave."""
    alias = (alias or '').strip()
    if alias:
        return alias
    fin = _ultimos_de(texto_clave)
    return ' · '.join(p for p in (proveedor, modelo or 'modelo por defecto', f'…{fin}' if fin else '') if p)


def nombre_visible(clave):
    return nombre_seguro(clave.alias, clave.get_proveedor_display(), clave.modelo, clave.descripcion)


def describir(clave):
    """Lo único que sale de una clave hacia la pantalla, la simulación o el registro: nunca la clave."""
    if clave is None:
        return None
    proveedor = clave.get_proveedor_display()
    modelo = clave.modelo or 'modelo por defecto'
    fin = ultimos(clave)
    nombre = clave.alias or proveedor
    return {
        'id': clave.pk, 'proveedor': proveedor, 'alias': clave.alias or '', 'modelo': modelo, 'ultimos': fin,
        'etiqueta': f'{nombre} · {modelo}' + (f' · …{fin}' if fin else ''),
        'registro': f'#{clave.pk} {nombre} ({proveedor} · {modelo})',
    }


def _parametro(clave_parametro, default=None):
    """`ParametroSistema.valor_de`; si ya está en su caché, sin abrir un punto de guardado en la base (Revisión
    2026-12-08, ronda 5: cada mensaje lee varios parámetros). Si no, dentro de `transaction.atomic`, así un error de
    lectura no rompe la transacción de quien llama."""
    from django.core.cache import cache
    from seguridad.models import ParametroSistema
    try:
        guardado = cache.get(ParametroSistema._CACHE_PREFIX + clave_parametro)
    except Exception:
        guardado = None
    if guardado is not None:
        return default if guardado == ParametroSistema._CACHE_NONE else guardado
    with transaction.atomic():
        return ParametroSistema.valor_de(clave_parametro, default)


def id_elegido(funcion):
    """Id guardado para `funcion`, o None. Si la base falla, lanza: quien llama decide."""
    crudo = _parametro(PARAMETRO[funcion])
    texto = str(crudo).strip() if crudo is not None else ''
    return int(texto) if texto.isascii() and texto.isdigit() and len(texto) <= 18 else None


def clave_elegida(funcion):
    """La `ApiKeyIA` elegida para `funcion` si todavía sirve; None si no hay, ya no sirve o la lectura falla."""
    from crm.models import ApiKeyIA
    try:
        pk = id_elegido(funcion)
        if pk is None:
            return None
        with transaction.atomic():
            clave = ApiKeyIA.objects.filter(pk=pk).first()
    except Exception:
        logger.exception('Claves por defecto: no se pudo leer la clave de %s; se sigue sin ella', funcion)
        return None
    return clave if not problema(clave, funcion) else None


def clave_por_defecto(funcion=GENERAL):
    """La `ApiKeyIA` por defecto de la plataforma para `funcion` ('general', 'imagenes' o 'video'), o None.

    1. La elegida en Configurar IA, si sigue activa y global (en imágenes o video, de un modelo que los genere).
    2. Si no hay: en 'general', lo de siempre, `resolver_key_default(None)`; en 'imagenes' y 'video', None.
    No aplica topes ni la IA de la plataforma de los clientes."""
    if funcion not in FUNCIONES:
        raise ValueError(f'Función de clave desconocida: {funcion}')
    clave = clave_elegida(funcion)
    if clave is not None or funcion != GENERAL:
        return clave
    from crm.ia_config import resolver_key_default
    return resolver_key_default(None)


def nivel_guardado(perfil_id):
    """Lo guardado para la IA de la plataforma del cliente (`apagada`, `texto`, `completa` u otro texto), o None si no
    tiene fila (encendida por defecto). Si la base falla, lanza: quien llama decide."""
    return _parametro(f'{PREFIJO_CLIENTE}{int(perfil_id)}', None)


def nivel_cliente(perfil_id):
    """IA de la plataforma del cliente: 'apagada', 'texto' o 'completa'. Sin fila, 'completa': está encendida por
    defecto para todos los clientes. Solo una fila «apagada» (el administrador la apagó para ese cliente) la apaga. Con un
    valor desconocido, sin cliente o si no se puede leer, 'apagada' (falla cerrado).

    Hoy 'texto' y 'completa' hacen lo mismo (responder con la clave de uso general); 'completa' queda reservada para
    sumar visión e imágenes cuando existan."""
    if not perfil_id:
        return APAGADA
    try:
        valor = nivel_guardado(perfil_id)
    except Exception:
        logger.exception('Claves por defecto: no se pudo leer la IA del cliente %s; se toma como apagada', perfil_id)
        return APAGADA
    if valor is None:
        return COMPLETA
    return valor if valor in NIVELES else APAGADA


def _solo_duenos(filas):
    """Las filas (con `usuario_id`) de dueños de organización: sin los invitados (grupo de asesores de
    `seguridad/invitaciones.py`) ni quien atiende cuentas de otro dueño (`whatsapp.costos_clientes.duenos_de`)."""
    from autenticacion.models import Usuario
    from seguridad.invitaciones import GRUPO_INVITADOS
    from whatsapp.costos_clientes import duenos_de
    ids = {f['usuario_id'] for f in filas}
    if not ids:
        return []
    invitados = set(Usuario.objects.filter(pk__in=ids, groups__name=GRUPO_INVITADOS).values_list('pk', flat=True))
    mapa = duenos_de(ids - invitados)
    return [f for f in filas if f['usuario_id'] not in invitados and mapa.get(f['usuario_id']) == f['usuario_id']]


def perfil_valido(perfil_id):
    """Si `perfil_id` es un cliente que puede usar la IA de la plataforma: perfil activo de un usuario activo que es dueño
    de su organización (nunca un invitado ni quien atiende cuentas de otro dueño). Caché corta (`TTL_PERFIL_SEG`) porque
    lo consulta cada mensaje entrante. Lanza si la base falla."""
    from django.core.cache import cache
    from crm.models import PerfilNegocioIA
    if not perfil_id:
        return False
    llave = f'claves_defecto:perfil_valido:{int(perfil_id)}'
    guardado = cache.get(llave)
    if guardado is not None:
        return guardado
    with transaction.atomic():
        filas = list(PerfilNegocioIA.objects.filter(pk=int(perfil_id), status=True, usuario__is_active=True)
                     .values('id', 'usuario_id'))
        valido = bool(_solo_duenos(filas))
    cache.set(llave, valido, TTL_PERFIL_SEG)
    return valido


def _tope_parametro(cambio):
    """Tokens guardados para un tope de `TOPES`; sin fila, su valor sugerido. Lanza si la base falla."""
    parametro, sugerido = TOPES[cambio]
    crudo = _parametro(parametro, None)
    if crudo is None:
        return globals()[sugerido]
    texto = str(crudo).strip()
    return min(int(texto), TOPE_MAXIMO) if texto.isascii() and texto.isdigit() else globals()[sugerido]


def tope_por_defecto():
    """Tope mensual por defecto (tokens) de los clientes aprobados sin tope mensual propio: lo guardado o, sin fila,
    `TOPE_SUGERIDO`; 0 = sin tope. Lanza si la base falla (quien llama falla cerrado)."""
    return _tope_parametro(TOPE)


def tope_prueba():
    """Tope mensual de las cuentas por aprobar: lo guardado o `TOPE_PRUEBA_SUGERIDO`; 0 = sin IA hasta aprobar."""
    return _tope_parametro(TOPE_PRUEBA)


def tope_dia_prueba():
    """Tope diario de todas las cuentas por aprobar juntas: lo guardado o `TOPE_DIA_PRUEBA_SUGERIDO`; 0 = sin tope."""
    return _tope_parametro(TOPE_DIA_PRUEBA)


def fecha_corte():
    """Desde cuándo las cuentas nuevas nacen «por aprobar»: la fila `ia_aprobacion_corte`, que fija una sola vez el script
    de aplicación (`fijar_corte`); las cuentas creadas antes están aprobadas. Si la fila falta o no se puede leer, None:
    falla cerrado (todas las cuentas sin elección guardada se tratan como por aprobar) y el panel del Administrador lo
    avisa. Nunca se vuelve a crear sola."""
    from django.utils import timezone
    crudo = _parametro(PARAMETRO_CORTE, None)
    try:
        momento = datetime.fromisoformat(str(crudo).strip()) if crudo else None
    except ValueError:
        logger.error('Claves por defecto: la fecha de corte de aprobación no es válida: %r', crudo)
        return None
    if momento is not None and timezone.is_aware(timezone.now()) and not timezone.is_aware(momento):
        momento = timezone.make_aware(momento)
    return momento


def falta_corte():
    try:
        return fecha_corte() is None
    except Exception:
        return True


def fijar_corte(momento=None):
    """Guarda la fecha de corte si todavía no hay una válida (la usa el script de aplicación y las pruebas). Una fila que
    ya existe con una fecha válida y activa no se toca; si existe vacía, con un valor que no es fecha o inactiva, se
    corrige con `momento` (o ahora) y queda activa y no editable. Devuelve la fila."""
    from django.utils import timezone
    from seguridad.models import ParametroSistema
    valor = (momento or timezone.now()).isoformat()
    with transaction.atomic():
        fila, creada = ParametroSistema.objects.select_for_update().get_or_create(clave=PARAMETRO_CORTE, defaults={
            'etiqueta': 'Desde cuándo las cuentas nuevas nacen por aprobar para la IA de la plataforma',
            'descripcion': 'Lo fija el script de aplicación una sola vez (crm/claves_defecto.py). No lo edites a mano.',
            'grupo': 'general', 'tipo': 'texto', 'editable': False, 'status': True,
            'valor': valor, 'valor_default': ''})
        if not creada and not (fila.status and _es_fecha(fila.valor)):
            logger.warning('Claves por defecto: la fecha de corte estaba vacía, no era válida o estaba inactiva; se fija')
            fila.valor, fila.status, fila.editable = valor, True, False
            fila.save(update_fields=['valor', 'status', 'editable'])
    return fila


def _es_fecha(texto):
    try:
        datetime.fromisoformat(str(texto or '').strip())
    except ValueError:
        return False
    return bool(str(texto or '').strip())


def aprobada(perfil_id):
    """Si la cuenta está aprobada para la IA de la plataforma: creada antes del corte (`fecha_corte`) o con una elección
    guardada por el administrador (`texto` o `completa`; «Aprobar» guarda `completa`). Caché corta. Lanza si la base
    falla."""
    from django.core.cache import cache
    from crm.models import PerfilNegocioIA
    llave = f'claves_defecto:aprobada:{int(perfil_id)}'
    guardado = cache.get(llave)
    if guardado is not None:
        return guardado
    if nivel_guardado(perfil_id) in (TEXTO, COMPLETA):
        valor = True
    else:
        with transaction.atomic():
            alta = PerfilNegocioIA.objects.filter(pk=int(perfil_id)).values_list('usuario__date_joined', flat=True).first()
        corte = fecha_corte()
        valor = alta is not None and corte is not None and alta < corte
    cache.set(llave, valor, TTL_PERFIL_SEG)
    return valor


def _filtro_consumo(inicio, perfil_id=None):
    """Consumo con las claves de la plataforma (sin perfil, globales o no: `topes_ia.filtro_de_plataforma`) desde
    `inicio`, sin el de los canales con presupuesto propio (`ORIGENES_CON_PRESUPUESTO`: el chat web y el chat de prueba,
    `ia_disponible.canal_*`). Revisión 2026-12-08 (ronda final): antes exigía además `es_global`, y el gasto con una
    clave sin perfil no global no contaba para el tope de prueba ni el por defecto. Revisión 2026-12-08 (lote 3): los
    embeddings de buscar en el conocimiento (origen `busqueda`) tampoco cuentan (`ORIGENES_FUERA_DEL_TOPE`): los
    usan también los clientes con clave de chat propia y no los corta ni el tope de prueba ni el por defecto; los de
    indexar (`indexacion`) sí cuentan."""
    from crm.models import ConsumoTokenIA
    from crm.topes_ia import filtro_de_plataforma
    filas = (ConsumoTokenIA.objects.filter(filtro_de_plataforma('apikey__'), fecha__gte=inicio)
             .exclude(origen__in=ORIGENES_FUERA_DEL_TOPE))
    if perfil_id is not None:
        filas = filas.filter(Q(perfil_id=perfil_id) | Q(perfil__isnull=True, agente__perfil_id=perfil_id))
    return filas


def consumo_plataforma_del_mes(perfil_id, ahora=None):
    """Tokens que el cliente gastó este mes con las claves de la plataforma (sin perfil), sin los canales con
    presupuesto propio: lo que cuenta para el tope por defecto y el de prueba. Una consulta, con la caché de 60 s de
    `topes_ia` (`TTL_CACHE_SEG`): en esa ventana puede pasar el tope lo que se gaste en 60 s."""
    from crm import topes_ia
    from django.db.models import Sum
    inicio = topes_ia.inicio_periodo('mes', ahora)
    perfil_id = int(perfil_id)

    def consulta():
        with transaction.atomic():
            return _filtro_consumo(inicio, perfil_id).aggregate(t=Sum('tokens_total'))['t']
    return topes_ia._suma_con_cache(f'claves_defecto:consumo_plataforma:{perfil_id}:{inicio:%Y%m%d}', consulta)


def consumo_sin_aprobar_de_hoy(ahora=None):
    """Tokens de hoy de todas las cuentas por aprobar juntas con las claves de la plataforma (dos consultas, caché de
    60 s): lo que cuenta para `tope_dia_prueba`. Revisión 2026-12-08 (lote 3, ronda 2): sin los embeddings
    (`topes_ia.ORIGENES_EMBEDDINGS`): la indexación de una cuenta nueva no corta el diario de todas las demás."""
    from crm import topes_ia
    from django.db.models import Sum
    inicio = topes_ia.inicio_periodo('dia', ahora)
    corte = fecha_corte()

    def consulta():
        with transaction.atomic():
            aprobadas = [i for i, v in _niveles_guardados().items() if v in (TEXTO, COMPLETA)]
            alta = Q(perfil__usuario__date_joined__gte=corte) if corte else Q()
            alta_agente = Q(agente__perfil__usuario__date_joined__gte=corte) if corte else Q()
            nuevas = (Q(perfil__isnull=False) & alta & ~Q(perfil_id__in=aprobadas)) | (
                Q(perfil__isnull=True) & alta_agente & ~Q(agente__perfil_id__in=aprobadas))
            return (_filtro_consumo(inicio).filter(nuevas).exclude(origen__in=topes_ia.ORIGENES_EMBEDDINGS)
                    .aggregate(t=Sum('tokens_total'))['t'])
    return topes_ia._suma_con_cache(f'claves_defecto:consumo_sin_aprobar:{inicio:%Y%m%d}', consulta)


def tope_del_cliente(perfil_id):
    """(tokens, origen) del tope mensual que se aplica al cliente: el propio (`PROPIO`) si tiene uno activo; si no, el de
    prueba (`PRUEBA`) si su cuenta está por aprobar, o el por defecto (`POR_DEFECTO`). Tokens 0: sin tope (en prueba, sin
    IA). Lanza si la base falla."""
    with transaction.atomic():
        propio = tope_mensual(perfil_id)
    if propio is not None:
        return propio.tope_tokens, PROPIO
    if not aprobada(perfil_id):
        return tope_prueba(), PRUEBA
    return tope_por_defecto(), POR_DEFECTO


def motivo_tope(perfil_id, pendientes=0, ahora=None):
    """None si el cliente sigue bajo su tope por defecto o de prueba; si no, (origen, periodo) del que alcanzó: el
    mensual (`'mes'`) o, en prueba, el diario de todas las cuentas por aprobar (`'dia'`) o el de prueba en 0 (`'sin_ia'`). Con tope propio, None: ese lo
    aplica `topes_ia.evaluar_topes`. Al cruzar el 80 % o el 100 % avisa una vez por mes (`avisar_umbral`). Lanza si la base
    falla."""
    tope, origen = tope_del_cliente(perfil_id)
    if origen == PROPIO:
        return None
    if origen == PRUEBA:
        if not tope:
            return PRUEBA, 'sin_ia'
        diario = tope_dia_prueba()
        if diario and consumo_sin_aprobar_de_hoy(ahora) + pendientes >= diario:
            return PRUEBA, 'dia'
    if not tope:
        return None
    usado = consumo_plataforma_del_mes(perfil_id, ahora) + pendientes
    avisar_umbral(perfil_id, usado, tope, origen, ahora)
    return (origen, 'mes') if (usado > tope if pendientes else usado >= tope) else None


def supera_tope_por_defecto(perfil_id, pendientes=0, ahora=None):
    """True si el cliente alcanzó su tope por defecto o de prueba (`motivo_tope`). Lanza si la base falla."""
    return motivo_tope(perfil_id, pendientes, ahora) is not None


def avisar_umbral(perfil_id, usado, tope, origen, ahora=None):
    """Al 80 % y al 100 % del tope por defecto o de prueba, un aviso por mes al dueño de la cuenta y otro al
    administrador (`topes_ia._avisar_duenio` y `_avisar_admin`, con su marca en el estado compartido). Sin cifras de
    costo. Revisión 2026-12-08 (lote 3, ronda 2): a una cuenta con clave de chat propia (que gasta la plataforma sobre
    todo al indexar) no se le dice que sus asistentes dejarán de responder (`TEXTOS_UMBRAL_CLAVE_PROPIA`). Nunca
    lanza."""
    from crm import topes_ia
    nivel = 100 if usado >= tope else (80 if usado * 100 >= tope * 80 else 0)
    if not nivel:
        return
    try:
        from whatsapp import estado_compartido
        momento = ahora or topes_ia.datetime.now()
        periodo = f'{topes_ia.inicio_periodo("mes", momento):%Y%m}'
        codigo = f'ia_cliente_{int(perfil_id)}_{nivel}'
        if not estado_compartido.add(f'claves_defecto:umbral:{codigo}:{periodo}', 1,
                                     ttl=topes_ia.segundos_hasta_fin('mes', momento)):
            return
        from crm.models import PerfilNegocioIA
        perfil = PerfilNegocioIA.objects.select_related('usuario').filter(pk=int(perfil_id)).first()
        if perfil is None:
            return
        ttl = topes_ia.segundos_hasta_fin('mes', momento)
        titulo, cuerpo = (TEXTOS_UMBRAL_CLAVE_PROPIA if tiene_chat_propio(perfil_id) else TEXTOS_UMBRAL)[nivel]
        topes_ia._avisar_duenio(perfil.usuario, codigo, periodo, ttl, titulo, cuerpo, '/panel/')
        clase = 'de prueba' if origen == PRUEBA else 'por defecto'
        topes_ia._avisar_admin(codigo, periodo, ttl, f'Un cliente llegó al {nivel} % de su IA del mes',
                               f'{nombre_cliente(perfil)} usó el {nivel} % de su tope {clase} de IA de este mes.',
                               '/crm/centro-ia/parametros/')
    except Exception:
        logger.exception('Claves por defecto: no se pudo avisar el consumo del cliente %s', perfil_id)


TEXTOS_UMBRAL = {
    80: ('Tu cuenta usó el 80 % de su IA de este mes',
         'Tu cuenta usó el 80 % de su IA de este mes. Cuando llegue al 100 %, tus asistentes dejarán de responder con la '
         'IA de la plataforma hasta el día 1 o hasta que el administrador amplíe el límite.'),
    100: ('Tu IA de este mes se agotó',
          'Tu IA de este mes se agotó: tus asistentes no responderán hasta el día 1 o hasta que el administrador amplíe '
          'el límite.'),
}


TEXTOS_UMBRAL_CLAVE_PROPIA = {
    80: ('Tu cuenta usó el 80 % de su IA de la plataforma de este mes',
         'Tu cuenta usó el 80 % de su IA de la plataforma de este mes. Al llegar al 100 %, la indexación de documentos '
         'se detendrá hasta el día 1 o hasta que el administrador amplíe el límite; tus asistentes siguen respondiendo '
         'con tu propia clave.'),
    100: ('Tu IA de la plataforma de este mes se agotó',
          'Tu IA de la plataforma de este mes se agotó: la indexación de documentos se detendrá hasta el día 1 o hasta '
          'que el administrador amplíe el límite; tus asistentes siguen respondiendo con tu propia clave.'),
}


def tiene_chat_propio(perfil_id):
    """Si la cuenta tiene una clave de chat propia activa (con perfil): sus asistentes responden con ella."""
    from agents_ai.providers.capacidades import solo_chat
    from crm.models import ApiKeyIA
    return solo_chat(ApiKeyIA.objects.filter(perfil_id=perfil_id, estado=True, status=True)).exists()


def puede_usar_plataforma(perfil_id):
    """Si el cliente puede usar las claves de la plataforma: cliente válido, IA no apagada por el administrador y bajo su
    tope por defecto. Ante cualquier error de lectura, False (falla cerrado)."""
    try:
        if not perfil_valido(perfil_id):
            return False
        guardado = nivel_guardado(perfil_id)
        if guardado is not None and guardado not in (TEXTO, COMPLETA):
            return False
        return not supera_tope_por_defecto(perfil_id)
    except Exception:
        logger.exception('Claves por defecto: no se pudo comprobar la IA de la plataforma del cliente %s; no se usa',
                         perfil_id)
        return False


def clave_general_para_agente(agente):
    """La clave de uso general elegida si el cliente del agente puede usar la IA de la plataforma (encendida por defecto;
    nunca sin cliente, con el cliente inactivo, apagada por el administrador o pasado su tope por defecto); si no, None."""
    if not puede_usar_plataforma(getattr(agente, 'perfil_id', None)):
        return None
    return clave_elegida(GENERAL)


def clave_general_para_contenido(perfil_id):
    """Clave para los especialistas de contenido de una marca (Equipos de marca): la de uso general pasada por la IA del
    cliente, el tope de la clave y su respaldo y los topes globales, del cliente y por defecto
    (`crm.ia_disponible.estado`). None si algo corta o no hay clave usable."""
    from crm import ia_disponible
    estado = ia_disponible.estado(perfil_id, GENERAL, fresco=True)
    return estado.clave if estado.ok else None


def tope_mensual(perfil_id):
    """`TopeConsumoIA` mensual activo del cliente, o None."""
    from crm.models import TopeConsumoIA
    return (TopeConsumoIA.objects.filter(perfil_id=perfil_id, periodo='mes', status=True, activo=True,
                                         tope_tokens__gt=0).order_by('-id').first())


def nombre_cliente(perfil):
    usuario = getattr(perfil, 'usuario', None)
    return (perfil.nombre_empresa or (usuario.get_full_name() if usuario else '') or getattr(usuario, 'username', '')
            or f'Cliente #{perfil.pk}')


def _id_seguro(funcion):
    try:
        return id_elegido(funcion)
    except Exception:
        logger.exception('Claves por defecto: no se pudo leer el parámetro de %s', funcion)
        return None


def contexto_pantalla():
    """Datos del bloque «Claves por defecto» y de las claves de la plataforma, sin la clave."""
    from crm import topes_ia
    from crm.models import ApiKeyIA
    try:
        with transaction.atomic():
            globales = list(ApiKeyIA.objects.filter(status=True, es_global=True, perfil__isnull=True)
                            .order_by('proveedor', '-id')[:LIMITE_CLAVES])
    except Exception:
        logger.exception('Claves por defecto: no se pudieron leer las claves globales')
        globales = []
    general, imagenes, video = clave_elegida(GENERAL), clave_elegida(IMAGENES), clave_elegida(VIDEO)
    filas = []
    for clave in globales:
        fila = describir(clave)
        fila.update(activa=clave.estado, sin_cupo=topes_ia.sin_cupo(clave),
                    es_general=bool(general and general.pk == clave.pk),
                    es_imagenes=bool(imagenes and imagenes.pk == clave.pk),
                    es_video=bool(video and video.pk == clave.pk),
                    puede_general=not problema(clave, GENERAL), puede_imagenes=not problema(clave, IMAGENES),
                    puede_video=not problema(clave, VIDEO),
                    cuesta_probar=clave.proveedor in (9, 10) and genera_imagenes(clave))
        filas.append(fila)
    return {'claves_defecto': {
        'globales': filas,
        'general': describir(general),
        'imagenes': describir(imagenes),
        'video': describir(video),
        'regla_de_siempre': None if general else describir(clave_por_defecto(GENERAL)),
        'general_no_sirve': general is None and _id_seguro(GENERAL) is not None,
        'imagenes_no_sirve': imagenes is None and _id_seguro(IMAGENES) is not None,
        'video_no_sirve': video is None and _id_seguro(VIDEO) is not None,
        'opciones_general': [f for f in filas if f['puede_general']],
        'opciones_imagenes': [f for f in filas if f['puede_imagenes']],
        'opciones_video': [f for f in filas if f['puede_video']],
        'clientes_encendidos': len(perfiles_encendidos()),
        'clientes_ia': clientes_ia(),
    }}


def contexto_cliente(perfil):
    """Datos del control «IA de la plataforma» de un cliente (ficha del cliente), sin la clave."""
    try:
        guardado = nivel_guardado(perfil.pk)
        tope, origen = tope_del_cliente(perfil.pk)
    except Exception:
        logger.exception('Claves por defecto: no se pudo leer la IA de la plataforma del cliente %s', perfil.pk)
        guardado, tope, origen = APAGADA, None, None
    return {'ia_cliente': {
        'perfil_id': perfil.pk, 'nombre': nombre_cliente(perfil), 'nivel': nivel_cliente(perfil.pk),
        'por_defecto': guardado is None, 'estado': ESTADOS_CLIENTE[POR_DEFECTO if guardado is None else
                                                                   (guardado if guardado in NIVELES else APAGADA)],
        'niveles': list(NIVELES.items()), 'general': describir(clave_elegida(GENERAL)),
        'tope': tope, 'tope_origen': origen, 'tope_sugerido': TOPE_SUGERIDO,
    }}


def _niveles_guardados():
    """{perfil_id: valor} de las filas `ia_plataforma_perfil_<id>` (una consulta)."""
    from seguridad.models import ParametroSistema
    with transaction.atomic():
        filas = ParametroSistema.objects.filter(clave__startswith=PREFIJO_CLIENTE, status=True).values_list('clave', 'valor')
        crudas = [(c[len(PREFIJO_CLIENTE):], v) for c, v in filas]
    return {int(i): v for i, v in crudas if i.isascii() and i.isdigit()}


def _perfiles_validos():
    """Los clientes de `perfil_valido`, en cuatro consultas para todos."""
    from crm.models import PerfilNegocioIA
    with transaction.atomic():
        return _solo_duenos(list(PerfilNegocioIA.objects.filter(status=True, usuario__is_active=True).values(
            'id', 'usuario_id', 'nombre_empresa', 'usuario__first_name', 'usuario__last_name', 'usuario__username',
            'usuario__date_joined')))


def perfiles_encendidos():
    """Ids de los clientes válidos (`perfil_valido`) con la IA de la plataforma encendida: todos menos los que el
    administrador apagó (cinco consultas). Ante un error, ninguno."""
    try:
        guardados = _niveles_guardados()
        return [p['id'] for p in _perfiles_validos() if guardados.get(p['id'], COMPLETA) in (TEXTO, COMPLETA)]
    except Exception:
        logger.exception('Claves por defecto: no se pudieron leer los clientes con la IA de la plataforma')
        return []


def _consumos_plataforma_del_mes(ahora=None):
    """{perfil_id: tokens} que cada cliente gastó este mes con las claves de la plataforma, sin los canales con
    presupuesto propio (una consulta)."""
    from crm import topes_ia
    from django.db.models import Sum
    inicio = topes_ia.inicio_periodo('mes', ahora)
    consumos = {}
    with transaction.atomic():
        filas = list(_filtro_consumo(inicio).values('perfil_id', 'agente__perfil_id').annotate(t=Sum('tokens_total'))
                     .order_by())
    for fila in filas:
        perfil_id = fila['perfil_id'] or fila['agente__perfil_id']
        if perfil_id:
            consumos[perfil_id] = consumos.get(perfil_id, 0) + (fila['t'] or 0)
    return consumos


def clientes_ia(ahora=None):
    """Lista «IA de la plataforma por cliente» de Parámetros y límites: estado (encendida por defecto, encendida, por
    aprobar o apagada por el administrador), tope que se le aplica (propio, por defecto o de prueba), lo que gastó este
    mes con las claves de la plataforma y el porcentaje del tope. Doce consultas como mucho, ninguna por cliente. Ante un error,
    `{'error': True}`."""
    from crm.models import TopeConsumoIA
    try:
        tope_defecto, tope_de_prueba = tope_por_defecto(), tope_prueba()
        corte = fecha_corte()
        guardados = _niveles_guardados()
        perfiles = _perfiles_validos()
        with transaction.atomic():
            propios = dict(TopeConsumoIA.objects.filter(perfil__isnull=False, periodo='mes', status=True, activo=True,
                                                        tope_tokens__gt=0).order_by('id')
                           .values_list('perfil_id', 'tope_tokens'))
        consumos = _consumos_plataforma_del_mes(ahora)
    except Exception:
        logger.exception('Claves por defecto: no se pudo armar la lista de la IA de la plataforma por cliente')
        return {'error': True}
    filas, cuentas = [], {POR_DEFECTO: 0, 'encendida': 0, APAGADA: 0, PRUEBA: 0}
    bajo_defecto = consumo_bajo_defecto = pasados = 0
    for p in perfiles:
        guardado = guardados.get(p['id'])
        if guardado is None:
            clave_estado = POR_DEFECTO if corte is not None and p['usuario__date_joined'] < corte else PRUEBA
        else:
            clave_estado = guardado if guardado in NIVELES else APAGADA
        cuentas['encendida' if clave_estado in (TEXTO, COMPLETA) else clave_estado] += 1
        propio = propios.get(p['id'])
        origen = PROPIO if propio else (PRUEBA if clave_estado == PRUEBA else POR_DEFECTO)
        tope = propio or (tope_de_prueba if origen == PRUEBA else tope_defecto)
        usado = consumos.get(p['id'], 0)
        if origen == POR_DEFECTO and clave_estado != APAGADA:
            bajo_defecto += 1
            consumo_bajo_defecto += usado
            pasados += bool(tope_defecto) and usado >= tope_defecto
        nombre = (p['nombre_empresa'] or f"{p['usuario__first_name'] or ''} {p['usuario__last_name'] or ''}".strip()
                  or p['usuario__username'] or f"Cliente #{p['id']}")
        filas.append({'id': p['id'], 'usuario_id': p['usuario_id'], 'nombre': nombre,
                      'estado': ESTADOS_CLIENTE[clave_estado], 'apagada': clave_estado == APAGADA,
                      'por_defecto': clave_estado == POR_DEFECTO, 'por_aprobar': clave_estado == PRUEBA,
                      'tope': tope, 'tope_origen': origen, 'usado': usado,
                      'porcentaje': min(int(usado * 100 // tope), 999) if tope and origen != PROPIO else None,
                      'pasado': origen != PROPIO and bool(tope) and usado >= tope})
    filas.sort(key=lambda f: (not f['por_aprobar'], not f['apagada'], f['nombre'].lower()))
    return {'error': False, 'filas': filas[:LIMITE_LISTA_CLIENTES], 'total': len(filas),
            'ocultos': max(len(filas) - LIMITE_LISTA_CLIENTES, 0), 'por_defecto': cuentas[POR_DEFECTO],
            'encendidas': cuentas['encendida'], 'apagadas': cuentas[APAGADA], 'por_aprobar': cuentas[PRUEBA],
            'tope_defecto': tope_defecto, 'tope_sugerido': TOPE_SUGERIDO, 'tope_prueba': tope_de_prueba,
            'tope_dia_prueba': tope_dia_prueba(), 'bajo_defecto': bajo_defecto,
            'consumo_bajo_defecto': consumo_bajo_defecto, 'pasados': pasados}


def impacto_en_clientes(perfil_ids=None):
    """Conteos agregados, en consultas fijas, de los clientes `perfil_ids` (todos si es None): asistentes activos sin
    ninguna clave propia activa, las cuentas con IA donde responden (y cuántas conectadas) y de cuántos clientes, y
    asistentes activos con clave propia."""
    from crm.models import AgentesIA
    from whatsapp.models import SesionWhatsApp
    agentes = AgentesIA.objects.filter(status=True)
    if perfil_ids is not None:
        agentes = agentes.filter(perfil_id__in=list(perfil_ids))
    agentes = agentes.annotate(vivas=Count('apikey', filter=Q(apikey__estado=True, apikey__status=True)))
    sin_clave = agentes.filter(vivas=0)
    cuentas = SesionWhatsApp.objects.filter(status=True, modo_bot__in=('ia', 'hibrido'),
                                            agente_ia__in=sin_clave.values('pk'))
    totales = cuentas.aggregate(cuentas=Count('pk'), conectadas=Count('pk', filter=Q(estado='conectado')),
                                clientes=Count('agente_ia__perfil', distinct=True))
    return {'sin_clave': sin_clave.count(), 'con_clave': agentes.filter(vivas__gt=0).count(), **totales}


def valor_actual(cambio, perfil_id=None):
    """Lo guardado hoy para `cambio`, en el mismo formato del POST: el id o '' para una función, el nivel para un
    cliente (sin fila, 'completa': encendida por defecto), los tokens para el tope por defecto."""
    if cambio == CLIENTE:
        return nivel_cliente(perfil_id)
    if cambio in TOPES:
        try:
            return str(_tope_parametro(cambio))
        except Exception:
            logger.exception('Claves por defecto: no se pudo leer %s', NOMBRE_TOPE[cambio])
            return ''
    if cambio == APROBAR:
        return ''
    pk = _id_seguro(cambio)
    return str(pk) if pk is not None else ''


def _tokens(valor):
    return f'{int(valor):,}'.replace(',', '.')


def texto_de_tope(cambio, tokens):
    """«N tokens» o, con 0, lo que significa en ese tope: «sin tope» en el por defecto y el diario conjunto, «sin IA
    hasta aprobar» en el de prueba."""
    return f'{_tokens(tokens)} tokens' if tokens else SIN_VALOR_TOPE[cambio]


def simulacion(cambio, valor, clave, perfil=None):
    """Resumen de «esto es lo que va a pasar» para la pantalla de confirmación."""
    if cambio == CLIENTE:
        tope, origen = tope_del_cliente(perfil.pk)
        guardado = nivel_guardado(perfil.pk)
        antes = ESTADOS_CLIENTE[POR_DEFECTO] if guardado is None else NIVELES[nivel_cliente(perfil.pk)]
        return {'cambio': cambio, 'cliente': nombre_cliente(perfil), 'antes': antes,
                'despues': NIVELES[valor], 'encender': valor != APAGADA, 'general': describir(clave_elegida(GENERAL)),
                'tope': tope or None, 'tope_origen': origen, 'impacto': impacto_en_clientes([perfil.pk]),
                'titulo': f'IA de la plataforma de {nombre_cliente(perfil)}: {NIVELES[valor].lower()}'}
    if cambio == TOPE:
        nuevo = int(valor)
        lista = clientes_ia()
        filas = [f for f in lista.get('filas', []) if f['tope_origen'] == POR_DEFECTO and not f['apagada']]
        return {'cambio': cambio, 'antes': lista.get('tope_defecto'), 'despues': nuevo,
                'titulo': 'Tope mensual por defecto: ' + texto_de_tope(cambio, nuevo), 'aviso_cero': AVISO_CERO[TOPE] if not nuevo else '',
                'clientes': lista.get('bajo_defecto', 0), 'consumo': lista.get('consumo_bajo_defecto', 0),
                'pasados_antes': lista.get('pasados', 0),
                'pasados_despues': sum(1 for f in filas if nuevo and f['usado'] >= nuevo),
                'con_propio': sum(1 for f in lista.get('filas', []) if f['tope_origen'] == PROPIO),
                'error': lista.get('error', False)}
    if cambio in (TOPE_PRUEBA, TOPE_DIA_PRUEBA):
        nuevo = int(valor)
        lista = clientes_ia()
        filas = [f for f in lista.get('filas', []) if f['tope_origen'] == PRUEBA]
        resumen = {'cambio': cambio, 'antes': _tope_parametro(cambio), 'despues': nuevo, 'error': lista.get('error', False),
                   'titulo': NOMBRE_TOPE[cambio].capitalize() + ': ' + texto_de_tope(cambio, nuevo),
                   'aviso_cero': AVISO_CERO.get(cambio, '') if not nuevo else '',
                   'clientes': len(filas), 'consumo': sum(f['usado'] for f in filas)}
        if cambio == TOPE_PRUEBA:
            resumen['pasados_despues'] = sum(1 for f in filas if not nuevo or f['usado'] >= nuevo)
        else:
            resumen['hoy'] = consumo_sin_aprobar_de_hoy()
        return resumen
    if cambio == APROBAR:
        filas = [f for f in clientes_ia().get('filas', []) if f['id'] in valor]
        return {'cambio': cambio, 'clientes': [f['nombre'] for f in filas], 'consumo': sum(f['usado'] for f in filas),
                'tope_antes': tope_prueba(), 'tope_despues': tope_por_defecto(),
                'titulo': f'Aprobar {len(filas)} cuenta{"s" if len(filas) != 1 else ""} para la IA de la plataforma'}
    actual = clave_elegida(cambio)
    nombre = NOMBRE_FUNCION[cambio]
    encendidos = perfiles_encendidos()
    resumen = {'cambio': cambio, 'antes': describir(actual), 'despues': describir(clave),
               'titulo': ('Cambiar ' if clave is not None else 'Quitar ') + nombre,
               'clientes_encendidos': len(encendidos),
               'impacto': impacto_en_clientes(encendidos) if cambio == GENERAL and encendidos else None}
    if cambio == GENERAL and actual is None:
        from crm.ia_config import resolver_key_default
        resumen['regla_de_siempre'] = describir(resolver_key_default(None))
    return resumen


def _guardar_fila(clave_parametro, valor, tipo, etiqueta):
    from seguridad.models import ParametroSistema
    fila = ParametroSistema.objects.filter(clave=clave_parametro).first() or ParametroSistema(clave=clave_parametro)
    fila.etiqueta = etiqueta[:150]
    fila.descripcion = 'Lo administra Configurar IA (crm/claves_defecto.py). No lo edites a mano.'
    fila.grupo, fila.tipo, fila.editable, fila.status = 'general', tipo, False, True
    fila.valor, fila.valor_default = valor, ''
    fila.save()


def guardar(cambio, valor, perfil_id=None):
    """Aplica un cambio ya confirmado. `valor`: id de la clave ('' para quitarla), el nivel del cliente, los tokens de un
    tope (`TOPES`) o, en `APROBAR`, la lista de ids de los clientes que pasan a aprobados (fila `completa`). Avisa a `crm.ia_disponible` para que no use su caché vieja."""
    from crm import ia_disponible
    if cambio == CLIENTE:
        from django.core.cache import cache
        _guardar_fila(f'{PREFIJO_CLIENTE}{int(perfil_id)}', valor, 'texto',
                      f'IA de la plataforma del cliente #{int(perfil_id)}')
        cache.delete(f'claves_defecto:aprobada:{int(perfil_id)}')
    elif cambio in TOPES:
        _guardar_fila(TOPES[cambio][0], str(int(valor)), 'entero', ETIQUETA_TOPE[cambio])
    elif cambio == APROBAR:
        from django.core.cache import cache
        for pk in valor:
            _guardar_fila(f'{PREFIJO_CLIENTE}{int(pk)}', COMPLETA, 'texto', f'IA de la plataforma del cliente #{int(pk)}')
            cache.delete(f'claves_defecto:aprobada:{int(pk)}')
    else:
        _guardar_fila(PARAMETRO[cambio], valor, 'entero', ETIQUETA_FILA[PARAMETRO[cambio]])
    ia_disponible.olvidar()
