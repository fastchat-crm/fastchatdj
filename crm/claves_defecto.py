"""Claves de IA por defecto de la plataforma: la de «uso general», la de «imágenes» y la de «video». El cliente nunca
elige clave.

El administrador las elige en Configurar IA. Se guardan sin migración en `ParametroSistema` (grupo `general`,
`editable=False`: no salen en las listas de parámetros) con el id de una `ApiKeyIA` global, más la «IA de la
plataforma» de cada cliente (`ia_plataforma_perfil_<id>`: apagada, texto o completa; sin fila, apagada).

- `clave_por_defecto(funcion)`: la clave elegida si sigue activa y global (en imágenes, además, de un modelo que genere
  imágenes); si no hay, en `general` lo de siempre (`crm.ia_config.resolver_key_default(None)`) y en `imagenes` None.
  No aplica topes: quien la use la pasa por `topes_ia.clave_disponible()` y `topes_ia.evaluar_topes()`.
- `clave_general_para_agente(agente)`: la clave de uso general elegida, solo si el cliente del agente tiene encendida
  la IA de la plataforma. La usa `crm.topes_ia.claves_para`.
- `clave_general_para_contenido(perfil_id)`: la de uso general para el contenido de una marca, sin ese interruptor,
  con el tope de la clave y los topes globales y del cliente.

A prueba de fallos: cada lectura va en su propio punto de guardado (ATOMIC_REQUESTS) y un error cuenta como «sin clave
elegida» o «IA del cliente apagada». Documentación: .ai/docs/claves_por_defecto.md.
"""
import logging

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
PREFIJO_CLIENTE = 'ia_plataforma_perfil_'
APAGADA, TEXTO, COMPLETA = 'apagada', 'texto', 'completa'
NIVELES = {APAGADA: 'Apagada', TEXTO: 'Solo texto', COMPLETA: 'Completa'}
TOPE_SUGERIDO = 2_000_000
LIMITE_CLAVES = 100

CAPACIDADES_MODELO = {
    'gemini-2.5-flash-image': frozenset({'imagenes', 'edita'}),
    'gemini-2.5-flash-image-preview': frozenset({'imagenes', 'edita'}),
    'gemini-2.0-flash-preview-image-generation': frozenset({'imagenes', 'edita'}),
    'image-01': frozenset({'imagenes'}),
    'image-01-live': frozenset({'imagenes'}),
    'MiniMax-H3': frozenset({'video'}),
    'MiniMax-H3-Lite': frozenset({'video'}),
    'MiniMax-H3-Highspeed': frozenset({'video'}),
    'MiniMax-Hailuo': frozenset({'video'}),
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
    from seguridad.models import ParametroSistema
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


def nivel_cliente(perfil_id):
    """IA de la plataforma del cliente: 'apagada', 'texto' o 'completa'. Sin fila, con un valor desconocido o si no se
    puede leer, 'apagada': la clave de la plataforma no se usa para un cliente sin permiso.

    Hoy 'texto' y 'completa' hacen lo mismo (responder con la clave de uso general); 'completa' queda reservada para
    sumar visión e imágenes cuando existan."""
    if not perfil_id:
        return APAGADA
    try:
        valor = _parametro(f'{PREFIJO_CLIENTE}{int(perfil_id)}', APAGADA)
    except Exception:
        logger.exception('Claves por defecto: no se pudo leer la IA del cliente %s; se toma como apagada', perfil_id)
        return APAGADA
    return valor if valor in NIVELES else APAGADA


def _tiene_tope_mensual(perfil_id):
    """Si el cliente tiene un tope mensual activo. Si no se puede leer, False: sin tope no se usa la clave de la
    plataforma (falla cerrado)."""
    try:
        with transaction.atomic():
            return tope_mensual(perfil_id) is not None
    except Exception:
        logger.exception('Claves por defecto: no se pudo leer el tope mensual del cliente %s; se toma como sin tope',
                         perfil_id)
        return False


def clave_general_para_agente(agente):
    """La clave de uso general elegida si el cliente del agente tiene encendida la IA de la plataforma y conserva su tope
    mensual (la misma regla que al encenderla: si después se quita el tope, deja de servir); si no, None."""
    perfil_id = getattr(agente, 'perfil_id', None)
    if nivel_cliente(perfil_id) == APAGADA or not _tiene_tope_mensual(perfil_id):
        return None
    return clave_elegida(GENERAL)


def clave_general_para_contenido(perfil_id):
    """Clave para los especialistas de contenido de una marca (Equipos de marca): la de uso general, sin exigir la IA de
    la plataforma del cliente (el contenido se pide a mano), pasada por el tope de la clave y su respaldo
    (`topes_ia.clave_disponible`) y por los topes globales y del cliente (`topes_ia.evaluar_topes(perfil_id=...)`).
    None si el cliente no tiene tope mensual (la misma regla que al encender), si no hay clave usable o si un tope
    corta."""
    from crm import topes_ia
    if not _tiene_tope_mensual(perfil_id):
        return None
    clave = clave_por_defecto(GENERAL)
    clave = topes_ia.clave_disponible(clave) if clave is not None else None
    if clave is None:
        return None
    return None if topes_ia.evaluar_topes(claves=[clave], perfil_id=perfil_id).cortar else clave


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
                    cuesta_probar=clave.proveedor == 9 and genera_imagenes(clave))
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
    }}


def contexto_cliente(perfil):
    """Datos del control «IA de la plataforma» de un cliente (ficha del cliente), sin la clave."""
    tope = tope_mensual(perfil.pk)
    return {'ia_cliente': {
        'perfil_id': perfil.pk, 'nombre': nombre_cliente(perfil), 'nivel': nivel_cliente(perfil.pk),
        'niveles': list(NIVELES.items()), 'general': describir(clave_elegida(GENERAL)),
        'tope': tope.tope_tokens if tope else None, 'tope_sugerido': TOPE_SUGERIDO,
    }}


def perfiles_encendidos():
    """Ids de los clientes con la IA de la plataforma en 'texto' o 'completa' (una consulta)."""
    from seguridad.models import ParametroSistema
    try:
        with transaction.atomic():
            filas = ParametroSistema.objects.filter(clave__startswith=PREFIJO_CLIENTE, status=True,
                                                    valor__in=(TEXTO, COMPLETA)).values_list('clave', flat=True)
            ids = [c[len(PREFIJO_CLIENTE):] for c in filas]
    except Exception:
        logger.exception('Claves por defecto: no se pudieron leer los clientes con la IA de la plataforma')
        return []
    return [int(i) for i in ids if i.isascii() and i.isdigit()]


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
    cliente."""
    if cambio == CLIENTE:
        return nivel_cliente(perfil_id)
    pk = _id_seguro(cambio)
    return str(pk) if pk is not None else ''


def simulacion(cambio, valor, clave, perfil=None):
    """Resumen de «esto es lo que va a pasar» para la pantalla de confirmación."""
    if cambio == CLIENTE:
        tope = tope_mensual(perfil.pk)
        return {'cambio': cambio, 'cliente': nombre_cliente(perfil), 'antes': NIVELES[nivel_cliente(perfil.pk)],
                'despues': NIVELES[valor], 'encender': valor != APAGADA, 'general': describir(clave_elegida(GENERAL)),
                'tope': tope.tope_tokens if tope else None, 'impacto': impacto_en_clientes([perfil.pk]),
                'titulo': f'IA de la plataforma de {nombre_cliente(perfil)}: {NIVELES[valor].lower()}'}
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
    """Aplica un cambio ya confirmado. `valor`: id de la clave ('' para quitarla) o el nivel del cliente."""
    if cambio == CLIENTE:
        _guardar_fila(f'{PREFIJO_CLIENTE}{int(perfil_id)}', valor, 'texto',
                      f'IA de la plataforma del cliente #{int(perfil_id)}')
    else:
        _guardar_fila(PARAMETRO[cambio], valor, 'entero', ETIQUETA_FILA[PARAMETRO[cambio]])
