"""Topes de consumo de la IA: por key (con respaldo) y globales de la plataforma.

`claves_para(agente)` ordena las keys del agente y salta las que superaron su tope del período, siguiendo con su
`clave_respaldo` (sin ciclos); si el cliente puede usar la IA de la plataforma (encendida por defecto, bajo su tope)
suma al final la clave de uso general (`crm/claves_defecto.py`). Una clave global sin cupo en el proveedor queda en pausa hasta fin del período. `evaluar_topes()` aplica los 4 topes globales de `ParametroSistema` (0 = sin límite) y
dice si hay que cortar la IA; `pasar_a_humano()` hace el corte: asigna un asesor, pausa el bot y avisa al
administrador una sola vez por período. Los consumos se suman desde `ConsumoTokenIA` con caché corta.
`registrar_error_de_clave()` es el único punto que decide sobre una clave cuando el proveedor falla: clasifica el
error (`crm/errores_ia.py`) y solo CREDENCIAL y CUPO cambian su estado; RITMO deja una pausa corta. También avisa:
de una clave global, al administrador; de la clave de un cliente, a su dueño.
Documentación: .ai/docs/topes_ia.md y .ai/docs/errores_proveedor_ia.md.
"""
import logging
import math
from collections import namedtuple
from datetime import datetime, timedelta

from django.core.cache import cache
from django.db import transaction
from django.db.models import Q, Sum
from django.utils.html import escape

from core.crypto import ClaveNoDescifrada, descifrado_fallido
from crm import errores_ia

from agents_ai.providers.autorizacion import SinPermisoDePlataforma
from agents_ai.providers.capacidades import ModeloDeImagenEnChat, no_responde_chat, solo_chat, tipo_de_modelo

logger = logging.getLogger(__name__)

TTL_CACHE_SEG = 60
RAFAGA_VENTANA_SEG = 60
ResultadoTopes = namedtuple('ResultadoTopes', 'cortar codigo motivo periodo ttl', defaults=(None,))
SIN_CORTE = ResultadoTopes(False, '', '', '')
TEXTOS = {
    'tope_diario': 'Se superó el tope de tokens por día de la plataforma.',
    'tope_mensual': 'Se superó el tope de tokens por mes de la plataforma.',
    'anti_rafaga': 'Se superó el máximo de respuestas de IA por minuto en una conversación.',
    'claves_agotadas': 'Todas las keys del agente llegaron a su tope y no tienen respaldo disponible.',
    'filtro_contenido': 'El filtro de contenido del proveedor rechazó un mensaje.',
}
TEXTO_ESPERA = 'En este momento no podemos responder automáticamente; un asesor te atenderá pronto.'
TTL_FALLO_AMBITO_SEG = 60
CLAVE_FALLO_AMBITO = 'topes_ia:fallo_topes_de_ambito'


def inicio_periodo(periodo, ahora=None):
    ahora = ahora or datetime.now()
    inicio = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    return inicio.replace(day=1) if periodo == 'mes' else inicio


def segundos_hasta_fin(periodo, ahora):
    """Segundos que le quedan al período ('dia', 'mes' u 'hora'), al menos 60: es el TTL de las marcas de aviso."""
    if periodo == 'mes':
        fin = (ahora.replace(day=28) + timedelta(days=4)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif periodo == 'hora':
        fin = ahora.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    else:
        fin = ahora.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    return max(int((fin - ahora).total_seconds()), 60)


def _id_periodo(periodo, ahora):
    return f'{inicio_periodo(periodo, ahora):%Y%m%d}'


def _suma_con_cache(clave, consulta):
    valor = cache.get(clave)
    if valor is None:
        valor = consulta() or 0
        cache.set(clave, valor, TTL_CACHE_SEG)
    return valor


ORIGENES_EMBEDDINGS = ('busqueda', 'indexacion')


def consumo_de_clave(clave, ahora=None):
    """Tokens de la clave en el período de su tope, sin los embeddings (`ORIGENES_EMBEDDINGS`): la clave puede responder
    chats de todas las cuentas y los embeddings tienen sus propios topes (usos y fragmentos). Revisión 2026-12-08
    (lote 3, ronda 2)."""
    from crm.models import ConsumoTokenIA
    ahora = ahora or datetime.now()
    inicio = inicio_periodo(clave.tope_periodo, ahora)
    return _suma_con_cache(
        f'topes_ia:clave:{clave.id}:{clave.tope_periodo}:{inicio:%Y%m%d}',
        lambda: ConsumoTokenIA.objects.filter(apikey_id=clave.id, fecha__gte=inicio)
        .exclude(origen__in=ORIGENES_EMBEDDINGS).aggregate(t=Sum('tokens_total'))['t'])


def consumo_de_plataforma(periodo, ahora=None):
    """Tokens de toda la plataforma en el período, para los topes globales (`tope_tokens_diario`/`mensual`) y el aviso de
    consumo alto. Revisión 2026-12-08 (lote 3, ronda 2): sin los embeddings (`ORIGENES_EMBEDDINGS`, buscar e indexar),
    que tienen sus propios topes: una indexación grande no corta la IA de todas las cuentas. Salen aparte en los
    reportes de costo, por su origen."""
    from crm.models import ConsumoTokenIA
    ahora = ahora or datetime.now()
    inicio = inicio_periodo(periodo, ahora)
    return _suma_con_cache(
        f'topes_ia:plataforma:{periodo}:{inicio:%Y%m%d}',
        lambda: ConsumoTokenIA.objects.filter(fecha__gte=inicio).exclude(origen__in=ORIGENES_EMBEDDINGS)
        .aggregate(t=Sum('tokens_total'))['t'])


def topes_de_ambito(agente, perfil_id=None):
    """Topes activos del agente y de su cliente (dueño del perfil). Con `perfil_id`, también los de ese cliente: así
    se aplican sin agente (`agente=None`) a lo que gasta IA fuera de una conversación, como el planificador."""
    from crm.models import TopeConsumoIA
    filtro = Q(perfil_id__in={p for p in (perfil_id, getattr(agente, 'perfil_id', None)) if p})
    if agente is not None:
        filtro |= Q(agente_id=agente.id)
    return list(TopeConsumoIA.objects.filter(status=True, activo=True, tope_tokens__gt=0).filter(filtro)
                .select_related('perfil__usuario', 'agente').order_by('id'))


def consumo_de_tope(tope, ahora=None):
    """Tokens del agente, o de todo el cliente (sus agentes y sus keys), en el período del tope."""
    from crm.models import ConsumoTokenIA
    ahora = ahora or datetime.now()
    inicio = inicio_periodo(tope.periodo, ahora)

    def consulta():
        qs = ConsumoTokenIA.objects.filter(fecha__gte=inicio)
        if tope.agente_id:
            qs = qs.filter(agente_id=tope.agente_id)
        else:
            qs = qs.filter(Q(agente__perfil_id=tope.perfil_id) | Q(apikey__perfil_id=tope.perfil_id) | Q(perfil_id=tope.perfil_id))
        return qs.aggregate(t=Sum('tokens_total'))['t']
    return _suma_con_cache(f'topes_ia:tope:{tope.id}:{tope.periodo}:{inicio:%Y%m%d}', consulta)


def nombre_de_tope(tope):
    if tope.agente_id:
        return f'el agente "{tope.agente.nombre}"'
    perfil = tope.perfil
    nombre = (perfil.nombre_empresa or getattr(perfil.usuario, 'username', '') or f'#{perfil.id}')
    return f'el cliente "{nombre}"'


def clave_agotada(clave, ahora=None):
    tope = clave.tope_tokens
    return bool(tope) and consumo_de_clave(clave, ahora) >= tope


def _cadena(clave):
    """La key y su cadena de respaldos, sin repetir ninguna (a prueba de ciclos guardados a mano)."""
    vistos, actual = set(), clave
    while actual is not None and actual.id not in vistos and len(vistos) <= clave.MAX_SALTOS_RESPALDO:
        vistos.add(actual.id)
        yield actual
        actual = actual.clave_respaldo


def filtro_de_plataforma(prefijo=''):
    """El filtro único de «clave de la plataforma» en la base: sin perfil, global o no (`es_de_la_plataforma` para un
    objeto). `prefijo` llega a la clave desde otra tabla: `'apikey__'` desde `ConsumoTokenIA` o `AgentesIA`. Lo usan
    el control (`autorizacion`), los consumos que cuentan para los topes de prueba y por defecto
    (`claves_defecto._filtro_consumo`), los agentes sin cuenta y el panel. Revisión 2026-12-08 (ronda final)."""
    return Q(**{f'{prefijo}perfil__isnull': True})


def es_de_la_plataforma(clave):
    """Clave de la plataforma: sin perfil, global o no (Revisión 2026-12-08, ronda 5: una clave sin perfil y sin
    `es_global` también es de la plataforma, como la ofrece `equipos_marca.claves_de_plataforma`)."""
    return clave is not None and not getattr(clave, 'perfil_id', None)


def _cadena_permitida(clave, dueno=None, cabeza_autorizada=None):
    """`_cadena(clave)` sin las claves de la plataforma que el cliente no puede usar. Si la cadena empieza en una clave
    de la plataforma ya autorizada (`cabeza_autorizada`; por defecto, cuando `clave` es de la plataforma: la eligió
    `ia_disponible` o `clave_general_para_agente`), queda igual. Si no, cada clave de la plataforma de la cadena
    (también la primera, si un agente la tiene asignada a mano) entra solo si su cliente (`dueno`, o el perfil de
    `clave`) puede usar la IA de la plataforma (`claves_defecto.puede_usar_plataforma`, una sola consulta por cadena).
    Así una cuenta por aprobar, apagada o pasada de su tope no responde con la clave de la plataforma como respaldo de
    una propia."""
    if cabeza_autorizada is None:
        cabeza_autorizada = es_de_la_plataforma(clave)
    if cabeza_autorizada:
        yield from _cadena(clave)
        return
    dueno = dueno or getattr(clave, 'perfil_id', None)
    permitida = None
    for candidata in _cadena(clave):
        if es_de_la_plataforma(candidata):
            if permitida is None:
                permitida = _plataforma_permitida(dueno)
            if not permitida:
                continue
        yield candidata


def _plataforma_permitida(dueno):
    """Si las claves de la plataforma asignadas a mano entran en las claves de un agente: con cuenta, si su cuenta puede
    usar la IA de la plataforma (`claves_defecto.puede_usar_plataforma`); sin cuenta, si el contexto tiene el permiso
    «sin cuenta» con su reserva abierta (`ia_disponible.sin_cuenta_abierta`, Revisión 2026-12-08, ronda 5)."""
    if dueno:
        from crm.claves_defecto import puede_usar_plataforma
        return puede_usar_plataforma(dueno)
    from crm.ia_disponible import sin_cuenta_abierta
    return sin_cuenta_abierta()


def _usable(clave, ahora):
    return clave.estado and clave.status and not sin_cupo(clave) and not clave_agotada(clave, ahora)


PAUSA_RITMO_SEG = 60
PAUSA_RITMO_MIN_SEG = 5
PAUSA_RITMO_MAX_SEG = 300
EFECTO_DESACTIVADA, EFECTO_SIN_CUPO, EFECTO_PAUSA_CORTA, EFECTO_SIN_CAMBIO = (
    'desactivada', 'sin_cupo', 'pausa_corta', 'sin_cambio')
ErrorDeClave = namedtuple('ErrorDeClave', 'clase efecto clasificacion pausa_seg', defaults=(0,))
URL_CLAVES = '/crm/centro-ia/claves/'
URL_CLAVES_DEL_CLIENTE = '/crm/entrenamiento/'
MOTIVO_SIN_RESPUESTA = 'ia_sin_respuesta'
MENSAJE_PLATAFORMA = 'La IA de la plataforma no está disponible en este momento. Intenta de nuevo más tarde.'
MENSAJE_CONTENIDO = 'No pudimos responder a ese mensaje. Intenta de nuevo con otras palabras.'
ORIGENES = {'whatsapp': 'mensajes entrantes', 'widget': 'widget web', 'api': 'servicio web',
            'chat_prueba': 'chat de prueba', 'comentarios': 'comentarios', 'probar': 'botón Probar',
            'entrenamiento': 'entrenamiento del agente'}
MAX_CLAVES_POR_PETICION = 3


def es_error_de_cupo(error):
    """Si el proveedor rechazó porque el saldo o la cuota del período se agotaron de verdad. Un límite de ritmo
    (429 por velocidad) no es falta de cupo: lo decide `crm.errores_ia.clasificar`."""
    return errores_ia.clasificar(error).clase == errores_ia.CUPO


def _marca_cupo(clave):
    return f'topes_ia:sin_cupo:{clave.id}'


def _marca_ritmo(clave):
    return f'topes_ia:pausa_ritmo:{clave.id}'


def sin_cupo(clave):
    """True si la clave de la plataforma (sin perfil, global o no; Revisión 2026-12-08, lote 2) quedó en pausa porque
    el proveedor la rechazó por cupo (marca compartida hasta fin del período). Las claves de los clientes nunca la
    tienen. Si no se puede leer, False: un error propio no apaga la IA."""
    if not es_de_la_plataforma(clave):
        return False
    try:
        from whatsapp import estado_compartido
        return bool(estado_compartido.get(_marca_cupo(clave)))
    except Exception as propio:
        _registrar_fallo(propio, 'Topes IA: no se pudo leer la pausa por cupo de la key %s', getattr(clave, 'id', '?'))
        return False


def en_pausa_de_ritmo(clave):
    """True mientras dura la pausa corta que dejó un límite de ritmo del proveedor (segundos o pocos minutos). La
    clave sigue activa: solo cede el turno a su respaldo. Si no se puede leer, False."""
    try:
        from whatsapp import estado_compartido
        return bool(estado_compartido.get(_marca_ritmo(clave)))
    except Exception as propio:
        _registrar_fallo(propio, 'Topes IA: no se pudo leer la pausa de ritmo de la key %s', getattr(clave, 'id', '?'))
        return False


def _pausa_de_ritmo(espera_seg):
    """Segundos de la pausa corta: lo que pidió el proveedor (Retry-After) dentro de los límites, o el valor fijo."""
    if espera_seg is None:
        return PAUSA_RITMO_SEG
    return int(min(max(espera_seg, PAUSA_RITMO_MIN_SEG), PAUSA_RITMO_MAX_SEG))


def _registrar_fallo(propio, mensaje, *datos):
    """Registra un fallo propio con su traza, sin las excepciones encadenadas. Estas funciones corren mientras se
    atiende el error del proveedor y `logger.exception` escribiría también su texto crudo, que puede repetir la
    clave (`errores_ia.traza_propia`)."""
    logger.error(mensaje + '\n%s', *datos, errores_ia.traza_propia(propio))


def _guardar_estado(clave, activa, detalle):
    """Guarda estado y motivo en un savepoint; si falla, la instancia vuelve a como estaba."""
    antes = clave.estado, clave.msgerror
    clave.estado, clave.msgerror = activa, (detalle or '')[:500]
    try:
        with transaction.atomic():
            clave.save(update_fields=['estado', 'msgerror'])
    except Exception:
        clave.estado, clave.msgerror = antes
        raise


def _anotar(clave, detalle):
    try:
        clave.msgerror = (detalle or '')[:500]
        with transaction.atomic():
            clave.save(update_fields=['msgerror'])
    except Exception as propio:
        _registrar_fallo(propio, 'Topes IA: no se pudo anotar el error en la key %s', getattr(clave, 'id', '?'))


def registrar_error_de_clave(clave, error, origen='', ahora=None, forzar=None):
    """Único punto que decide sobre una clave cuando el proveedor falla. Clasifica el error y aplica su efecto:

    - CREDENCIAL: la clave se desactiva.
    - CUPO: la de la plataforma (sin perfil, global o no) queda en pausa hasta fin de su período (o del día, si el
      proveedor dice que la cuota es diaria); la de un cliente se desactiva.
    - RITMO: pausa corta (lo que pida Retry-After, entre 5 s y 5 min; 60 s si no lo dice). La clave sigue activa y
      cede el turno a su respaldo.
    - CONTENIDO y PASAJERO: la clave no se toca.
    - DESCONOCIDO: la clave no se toca; queda anotado en `msgerror` y en el registro para revisarlo.
    - `SinPermisoDePlataforma` (el control único cortó una clave de la plataforma: tope de la cuenta, IA apagada,
      topes globales): clase `CORTE_PLATAFORMA`, no es un fallo del proveedor ni un bug; la clave no se toca. El motor
      de mensajes lo trata como un corte por tope (`corte_de_estado` + `pasar_a_humano`). Revisión 2026-12-08 (ronda 5).

    En CREDENCIAL, CUPO y RITMO se avisa una vez por clave y por clase en cada período (`_avisar_de_clave`): de una
    clave global, al administrador; de la clave de un cliente, a su dueño, y al administrador solo cuando se
    desactivó. Nunca con la clave ni el texto crudo del error. Si algo propio falla, la clave no se toca. Devuelve
    `ErrorDeClave(clase, efecto, clasificacion, pausa_seg)` con efecto 'desactivada', 'sin_cupo', 'pausa_corta' o
    'sin_cambio'."""
    ahora = ahora or datetime.now()
    if isinstance(error, SinPermisoDePlataforma):
        logger.warning('IA: el control de la plataforma cortó la key %s (origen %s); no se llamó al proveedor y la clave '
                       'no se toca', getattr(clave, 'id', '?'), origen or '-')
        return ErrorDeClave(CORTE_PLATAFORMA, EFECTO_SIN_CAMBIO,
                            errores_ia.Clasificacion(CORTE_PLATAFORMA, None, MOTIVO_SIN_PERMISO))
    if isinstance(error, ModeloDeImagenEnChat):
        logger.warning('IA: la guardia de chat cortó la key de imágenes %s (origen %s); no se llamó al proveedor y la '
                       'clave no se toca', getattr(clave, 'id', '?'), origen or '-')
        return ErrorDeClave(errores_ia.DESCONOCIDO, EFECTO_SIN_CAMBIO,
                            errores_ia.Clasificacion(errores_ia.DESCONOCIDO, None, MOTIVO_MODELO_DE_IMAGEN))
    if isinstance(error, ClaveNoDescifrada) or descifrado_fallido(getattr(clave, 'descripcion', None)):
        logger.warning('IA: la key %s no se pudo descifrar (SECRET_KEY distinta o código viejo, origen %s); no se toca: '
                       'el proveedor no la rechazó a ella', getattr(clave, 'id', '?'), origen or '-')
        return ErrorDeClave(errores_ia.DESCONOCIDO, EFECTO_SIN_CAMBIO,
                            errores_ia.Clasificacion(errores_ia.DESCONOCIDO, None, MOTIVO_CLAVE_NO_DESCIFRADA))
    clasificacion = errores_ia.clasificar(error)
    if forzar in errores_ia.CLASES and forzar != clasificacion.clase:
        clasificacion = clasificacion._replace(clase=forzar, motivo='forzado')
    try:
        return _aplicar_error(clave, error, clasificacion, origen, ahora)
    except Exception as propio:
        _registrar_fallo(propio, 'Topes IA: no se pudo aplicar el error de clase %s a la key %s; la clave no se toca',
                         clasificacion.clase, getattr(clave, 'id', '?'))
        return ErrorDeClave(clasificacion.clase, EFECTO_SIN_CAMBIO, clasificacion)


def _aplicar_error(clave, error, clasificacion, origen, ahora):
    clase = clasificacion.clase
    nombre = clave.alias or clave.get_proveedor_display()
    detalle = errores_ia.resumen(clasificacion, error, clave.descripcion)
    logger.warning('IA: error del proveedor. clase=%s http=%s motivo=%s key=%s origen=%s', clase,
                   clasificacion.codigo_http, clasificacion.motivo, clave.id, origen or '-')
    if clase == errores_ia.CREDENCIAL or (clase == errores_ia.CUPO and not es_de_la_plataforma(clave)):
        _guardar_estado(clave, False, detalle)
        resultado = ErrorDeClave(clase, EFECTO_DESACTIVADA, clasificacion)
        _avisar_de_clave(clave, resultado, origen, ahora)
        return resultado
    if clase == errores_ia.CUPO:
        periodo = clasificacion.periodo or clave.tope_periodo or 'mes'
        ttl = segundos_hasta_fin(periodo, ahora)
        try:
            from whatsapp import estado_compartido
            estado_compartido.set(_marca_cupo(clave), 1, ttl=ttl)
        except Exception as propio:
            _registrar_fallo(propio, 'Topes IA: no se pudo pausar por cupo la key %s', clave.id)
        _avisar_admin(f'sin_cupo_{clave.id}', _id_periodo(periodo, ahora), ttl, 'Una clave global se quedó sin cupo',
                      f'La clave global «{escape(nombre)}» (#{clave.id}) se quedó sin cupo en el proveedor. Queda en pausa hasta '
                      f'el próximo período o hasta que la reactives en Configurar IA › Claves y proveedores; mientras, '
                      f'responde su respaldo o la conversación pasa a un asesor.', URL_CLAVES)
        return ErrorDeClave(clase, EFECTO_SIN_CUPO, clasificacion)
    if clase == errores_ia.RITMO:
        pausa = _pausa_de_ritmo(clasificacion.espera_seg)
        try:
            from whatsapp import estado_compartido
            estado_compartido.set(_marca_ritmo(clave), 1, ttl=pausa)
        except Exception as propio:
            _registrar_fallo(propio, 'Topes IA: no se pudo dejar la pausa de ritmo de la key %s', clave.id)
        resultado = ErrorDeClave(clase, EFECTO_PAUSA_CORTA, clasificacion, pausa)
        _avisar_de_clave(clave, resultado, origen, ahora)
        return resultado
    if clase == errores_ia.DESCONOCIDO:
        _anotar(clave, detalle)
    return ErrorDeClave(clase, EFECTO_SIN_CAMBIO, clasificacion)


AVISOS_DE_CLAVE_GLOBAL = {
    errores_ia.CREDENCIAL: (
        'Una clave global falló y se desactivó',
        'El proveedor rechazó la clave global «{nombre}» (#{id}) por credencial inválida o revocada y se desactivó. '
        'Revísala en Configurar IA › Claves y proveedores. Se detectó en: {donde}.'),
    errores_ia.RITMO: (
        'Una clave global recibió un límite de ritmo',
        'El proveedor limitó el ritmo de la clave global «{nombre}» (#{id}). No es falta de cupo y la clave sigue '
        'activa: durante la pausa corta responde su respaldo, si lo tiene. Si se repite seguido, pide más capacidad '
        'al proveedor o agrega una clave de respaldo. Se detectó en: {donde}.'),
}
AVISOS_AL_DUENIO = {
    errores_ia.CREDENCIAL: 'Tu clave de IA «{nombre}» fue rechazada y se desactivó',
    errores_ia.CUPO: 'Tu clave de IA «{nombre}» se quedó sin saldo y se desactivó',
    errores_ia.RITMO: 'Tu clave de IA «{nombre}» recibió un límite de ritmo',
}
AVISOS_DE_CLAVE_DE_CLIENTE = {
    errores_ia.CREDENCIAL: (
        'La clave de un cliente fue rechazada y se desactivó',
        'El proveedor rechazó la clave «{nombre}» (#{id}) del cliente «{cliente}» por credencial inválida o revocada '
        'y se desactivó.'),
    errores_ia.CUPO: (
        'La clave de un cliente se quedó sin saldo y se desactivó',
        'La clave «{nombre}» (#{id}) del cliente «{cliente}» se quedó sin saldo o sin cupo en el proveedor y se '
        'desactivó.'),
}
TEXTO_RITMO_AL_DUENIO = ('El proveedor pidió bajar el ritmo: llegaron demasiadas peticiones seguidas. No es falta de '
                         'cupo y la clave sigue activa. Si se repite seguido, pide más capacidad al proveedor o agrega '
                         'una clave de respaldo.')


def _avisar_de_clave(clave, resultado, origen, ahora):
    """Avisos de CREDENCIAL, CUPO de un cliente y RITMO, uno por clave y por clase al día. De una clave global se
    avisa al administrador. De la clave de un cliente se avisa a su dueño, con el texto simple y el enlace a su
    pantalla de claves, y al administrador (con el nombre del cliente y sin mandarlo a una pantalla donde esa clave
    no aparece) solo cuando se desactivó: el límite de ritmo de un cliente lo resuelve él con su proveedor. Los
    datos que escribe el cliente van escapados, porque el cuerpo del aviso se pinta como HTML. Un fallo al avisar no
    cambia el efecto ya aplicado."""
    try:
        clase = resultado.clase
        dia, ttl = _id_periodo('dia', ahora), segundos_hasta_fin('dia', ahora)
        donde = ORIGENES.get(origen, origen or 'sin origen')
        nombre = clave.alias or clave.get_proveedor_display()
        datos = {'nombre': escape(nombre), 'id': clave.id, 'donde': escape(donde)}
        if es_de_la_plataforma(clave):
            titulo, cuerpo = AVISOS_DE_CLAVE_GLOBAL[clase]
            _avisar_admin(f'{clase}_{clave.id}', dia, ttl, titulo, cuerpo.format(**datos), URL_CLAVES)
            return
        with transaction.atomic():
            perfil = clave.perfil
            duenio = getattr(perfil, 'usuario', None)
        texto = TEXTO_RITMO_AL_DUENIO if clase == errores_ia.RITMO else texto_de_error(resultado)
        es_admin = getattr(duenio, 'is_superuser', False)
        avisado = duenio is not None and _avisar_duenio(
            duenio, f'{clase}_{clave.id}', dia, ttl, AVISOS_AL_DUENIO[clase].format(nombre=nombre),
            f'{texto} Se detectó en: {datos["donde"]}.', URL_CLAVES if es_admin else URL_CLAVES_DEL_CLIENTE)
        if clase not in AVISOS_DE_CLAVE_DE_CLIENTE or es_admin:
            return
        cliente = (getattr(perfil, 'nombre_empresa', '') or getattr(duenio, 'username', '')
                   or (f'#{clave.perfil_id}' if clave.perfil_id else 'sin perfil'))
        titulo, cuerpo = AVISOS_DE_CLAVE_DE_CLIENTE[clase]
        cierre = ('La corrige el cliente en su pantalla de claves; ya tiene el aviso.' if avisado else
                  'La corrige el cliente en su pantalla de claves; no se le pudo avisar.')
        _avisar_admin(f'{clase}_{clave.id}', dia, ttl, titulo,
                      f'{cuerpo.format(cliente=escape(cliente), **datos)} {cierre} Se detectó en: {datos["donde"]}.', '')
    except Exception as propio:
        _registrar_fallo(propio, 'Topes IA: no se pudo avisar del error de clase %s de la key %s', resultado.clase,
                         getattr(clave, 'id', '?'))


def _avisar_duenio(duenio, codigo, periodo, ttl_seg, titulo, cuerpo, url):
    """Aviso al dueño de una clave de cliente, una vez por código y período. Devuelve True si quedó avisado, ahora
    o antes en el mismo período; si el aviso no se puede guardar, la marca se quita para reintentar."""
    from core.funciones import notificacion
    from whatsapp import estado_compartido
    marca = f'topes_ia:aviso_duenio:{codigo}:{periodo}'
    if not estado_compartido.add(marca, 1, ttl=ttl_seg):
        return True
    try:
        with transaction.atomic():
            notificacion(titulo=titulo[:300], cuerpo=cuerpo, destinatario=duenio, url=url, prioridad=1, tipo=4)
        return True
    except Exception as propio:
        estado_compartido.delete(marca)
        _registrar_fallo(propio, 'Topes IA: no se pudo avisar al dueño de la key (aviso %s)', codigo)
        return False


def error_de_clave_global(clave, error, cupo=None, ahora=None):
    """Compatibilidad: aplica `registrar_error_de_clave` y devuelve solo el efecto ('sin_cupo', 'desactivada',
    'pausa_corta' o 'sin_cambio'). `cupo=True` fuerza la clase CUPO; sin él decide el clasificador, así que un límite
    de ritmo o un filtro de contenido ya no pausan ni desactivan la clave."""
    return registrar_error_de_clave(clave, error, ahora=ahora,
                                    forzar=errores_ia.CUPO if cupo else None).efecto


TEXTOS_DE_ERROR = {
    errores_ia.CREDENCIAL: 'El proveedor rechazó la clave: no es válida o fue revocada. La clave se desactivó; '
                           'corrígela y vuelve a probar.',
    errores_ia.RITMO: 'El proveedor pidió bajar el ritmo: llegaron demasiadas peticiones seguidas. No es falta de '
                      'cupo y la clave sigue activa; vuelve a probar en {espera}.',
    errores_ia.CONTENIDO: 'El filtro de contenido del proveedor bloqueó este texto. La clave no tiene ningún problema '
                          'y sigue activa; prueba con otras palabras.',
    errores_ia.PASAJERO: 'El proveedor no respondió a tiempo o tuvo una falla pasajera. La clave sigue activa; '
                         'vuelve a probar en unos minutos.',
    errores_ia.DESCONOCIDO: 'El proveedor devolvió un error que no reconocemos{codigo}. La clave sigue activa: '
                            'vuelve a probar y, si se repite, revisa el modelo de la clave.',
}
TEXTO_CONTENIDO_EN_PRUEBA = ('El filtro de contenido del proveedor bloqueó el texto de la prueba. La clave no tiene '
                             'ningún problema y sigue activa.')
TEXTO_SIN_RESPUESTA = ('La petición no se completó y el proveedor no llegó a responder. La clave sigue activa: revisa '
                       'su configuración, por ejemplo la Base URL, y vuelve a probar.')
TEXTO_CUPO_PAUSA = ('La cuenta del proveedor se quedó sin saldo o sin cupo. La clave queda en pausa hasta el próximo '
                    'período o hasta que la reactives.')
TEXTO_CUPO_DESACTIVADA = ('La cuenta del proveedor se quedó sin saldo o sin cupo. La clave se desactivó; cuando la '
                          'cuenta tenga saldo, vuelve a probar para activarla.')
TEXTO_MODELO = 'El modelo «{modelo}» no existe o no está disponible para esta clave. La clave sigue activa; revisa el modelo.'
MOTIVO_MODELO_DE_IMAGEN = 'modelo_de_imagen'
MOTIVO_CLAVE_NO_DESCIFRADA = 'clave_no_descifrada'
MOTIVO_SIN_PERMISO = 'sin_permiso_de_plataforma'
CORTE_PLATAFORMA = 'corte_plataforma'
TITULO_CORTE = 'La IA de la plataforma no está disponible'
TEXTO_MODELO_DE_IMAGEN = ('Esta clave es de imágenes y no responde chats: no se llamó al proveedor y la clave sigue '
                          'activa. Usa una clave de texto.')
TEXTO_PERMISO = ('El proveedor negó el permiso para esta petición (HTTP 403). La clave sigue activa; revisa los '
                 'permisos de la cuenta en el proveedor.')
TEXTO_SIN_APLICAR = ' No se pudo cambiar el estado de la clave: revísala a mano.'
TITULO_MODELO = 'Modelo no disponible'
TITULO_PERMISO = 'Permiso negado por el proveedor'
TITULO_NO_RECONOCIDO = 'Error no reconocido del proveedor'
TITULO_SIN_RESPUESTA = 'La prueba no se completó'
ESPERA_EN_MINUTOS_DESDE_SEG = 120


def _espera_en_palabras(segundos):
    """'20 segundos' o, desde dos minutos, '5 minutos' (hacia arriba, para no volver a probar antes de tiempo)."""
    if segundos >= ESPERA_EN_MINUTOS_DESDE_SEG:
        return f'{math.ceil(segundos / 60)} minutos'
    return f'{int(segundos)} segundos'


def sin_respuesta_del_proveedor(resultado):
    """True si el error no se reconoció y no hubo respuesta HTTP: lo más probable es un fallo propio o de
    configuración (falta la Base URL, por ejemplo), no algo que haya dicho el proveedor."""
    return (resultado.clase == errores_ia.DESCONOCIDO and resultado.clasificacion.codigo_http is None
            and resultado.clasificacion.motivo not in ('modelo', 'permiso'))


def titulo_de_error(resultado):
    """Título corto del resultado de Probar: la clase en palabras simples, con título propio para modelo, permiso
    y la prueba que no llegó al proveedor."""
    if resultado.clase == CORTE_PLATAFORMA:
        return TITULO_CORTE
    if resultado.clase == errores_ia.DESCONOCIDO:
        motivo = resultado.clasificacion.motivo
        if motivo == 'modelo':
            return TITULO_MODELO
        if motivo == 'permiso':
            return TITULO_PERMISO
        return TITULO_SIN_RESPUESTA if sin_respuesta_del_proveedor(resultado) else TITULO_NO_RECONOCIDO
    return errores_ia.ETIQUETAS[resultado.clase]


def texto_de_error(resultado, modelo='', en_prueba=False):
    """El resultado de una prueba o de un turno fallido, en palabras simples y sin el texto crudo del proveedor.
    `en_prueba` es el botón Probar, que manda un texto fijo: ahí no se pide escribir con otras palabras."""
    clase, motivo = resultado.clase, resultado.clasificacion.motivo
    codigo = resultado.clasificacion.codigo_http
    if clase == errores_ia.CUPO:
        if resultado.efecto == EFECTO_SIN_CUPO:
            return TEXTO_CUPO_PAUSA
        return TEXTO_CUPO_DESACTIVADA if resultado.efecto == EFECTO_DESACTIVADA else (
            'La cuenta del proveedor se quedó sin saldo o sin cupo.' + TEXTO_SIN_APLICAR)
    if clase == errores_ia.CREDENCIAL and resultado.efecto != EFECTO_DESACTIVADA:
        return 'El proveedor rechazó la clave: no es válida o fue revocada.' + TEXTO_SIN_APLICAR
    if clase == errores_ia.DESCONOCIDO and motivo == 'modelo':
        return TEXTO_MODELO.format(modelo=modelo or 'configurado')
    if clase == errores_ia.DESCONOCIDO and motivo == MOTIVO_MODELO_DE_IMAGEN:
        return TEXTO_MODELO_DE_IMAGEN
    if clase == CORTE_PLATAFORMA:
        return MENSAJE_PLATAFORMA
    if clase == errores_ia.DESCONOCIDO and motivo == 'permiso':
        return TEXTO_PERMISO
    if sin_respuesta_del_proveedor(resultado):
        return TEXTO_SIN_RESPUESTA
    if clase == errores_ia.CONTENIDO and en_prueba:
        return TEXTO_CONTENIDO_EN_PRUEBA
    return TEXTOS_DE_ERROR.get(clase, TEXTOS_DE_ERROR[errores_ia.DESCONOCIDO]).format(
        espera=_espera_en_palabras(resultado.pausa_seg or PAUSA_RITMO_SEG), codigo=f' (HTTP {codigo})' if codigo else '')


def reactivar_clave_global(clave):
    """Quita la pausa por cupo y la de ritmo, y vuelve a activar la clave global (acción del administrador)."""
    from whatsapp import estado_compartido
    estado_compartido.delete_many([_marca_cupo(clave), _marca_ritmo(clave)])
    clave.estado, clave.msgerror = True, ''
    clave.save(update_fields=['estado', 'msgerror'])


def clave_disponible(clave, ahora=None, excluir=()):
    """`clave` si puede responder; si llegó a su tope, la primera de su cadena de respaldos que pueda; si no, None.
    Solo cuentan los respaldos que sirven para lo mismo que `clave` (texto, imágenes o video): una key de imágenes o de
    video nunca responde un chat, ni como respaldo.
    Una clave en pausa corta de ritmo cede el turno a su respaldo y solo responde si no queda otra. `excluir` son
    los ids ya probados en esta petición: así un fallo pasajero o de ritmo pasa al respaldo sin repetir la misma.
    Las claves de la plataforma en la cadena de una clave de un cliente siguen `_cadena_permitida`.
    Si el cálculo falla devuelve `clave`."""
    ahora = ahora or datetime.now()
    try:
        tipo = tipo_de_modelo(clave.modelo)
        with transaction.atomic():
            usables = [c for c in _cadena_permitida(clave)
                       if c.id not in excluir and tipo_de_modelo(c.modelo) == tipo and _usable(c, ahora)]
        return next((c for c in usables if not en_pausa_de_ritmo(c)), usables[0] if usables else None)
    except Exception as propio:
        _registrar_fallo(propio, 'Topes IA: falló el cálculo de la key %s; se usa tal cual', getattr(clave, 'id', '?'))
        return clave


def _clave_general(agente):
    """[clave de uso general] si el cliente del agente puede usar la IA de la plataforma (encendida por defecto; no apagada
    por el administrador ni pasado su tope por defecto) y hay una clave elegida válida; si no, []. Un error de lectura
    cuenta como apagada."""
    from crm.claves_defecto import clave_general_para_agente
    clave = clave_general_para_agente(agente)
    return [clave] if clave is not None else []


def tiene_claves(agente):
    """Si el agente tiene con qué responder: una key propia activa o, si su cliente puede usar la IA de la plataforma,
    la de uso general.
    Es la puerta de la IA en los mensajes entrantes (`whatsapp/procesar_mensaje.py`)."""
    return solo_chat(agente.apikey.filter(estado=True, status=True)).exists() or bool(_clave_general(agente))


def _claves_activas(agente):
    with transaction.atomic():
        propias = list(solo_chat(agente.apikey.filter(estado=True, status=True)).order_by('-es_default', 'id'))
    if any(es_de_la_plataforma(clave) for clave in propias):
        if not _plataforma_permitida(getattr(agente, 'perfil_id', None)):
            propias = [clave for clave in propias if not es_de_la_plataforma(clave)]
    return propias + [clave for clave in _clave_general(agente) if clave not in propias]


def claves_para(agente, ahora=None):
    """Keys con las que puede responder el agente, en orden: la "por defecto" primero, luego la más vieja, cada
    una seguida de su respaldo, y al final la de uso general si su cliente puede usar la IA de la plataforma
    (apagada por el administrador o pasado su tope por defecto, nada cambia).
    Las que superaron su tope se saltan; el respaldo de una agotada sí entra. Una clave de la plataforma asignada al
    agente o puesta como respaldo de una propia entra solo si el cliente puede usar la IA de la plataforma
    (`_cadena_permitida`). Las que están en pausa corta de ritmo
    van al final: responden solo si ninguna otra puede.

    Si el cálculo falla devuelve las keys activas como antes de los topes: un error propio nunca apaga la IA."""
    try:
        with transaction.atomic():
            return _claves_para(agente, ahora or datetime.now())
    except Exception:
        logger.exception('Topes IA: falló el cálculo de claves del agente %s; se usan las keys activas', getattr(agente, 'id', '?'))
        return _claves_activas(agente)


def _claves_para(agente, ahora):
    base = (solo_chat(agente.apikey.filter(estado=True, status=True)).select_related('clave_respaldo')
            .order_by('-es_default', 'id'))
    resultado, en_pausa, vistos = [], [], set()
    general = _clave_general(agente)
    cadenas = [_cadena_permitida(clave, agente.perfil_id, cabeza_autorizada=False) for clave in base]
    for cadena in [*cadenas, *[_cadena(clave) for clave in general]]:
        for candidata in cadena:
            if candidata.id in vistos:
                continue
            vistos.add(candidata.id)
            if no_responde_chat(candidata.modelo):  # ni como respaldo: una key de imágenes o de video no responde chats
                continue
            if _usable(candidata, ahora):
                (en_pausa if en_pausa_de_ritmo(candidata) else resultado).append(candidata)
    return resultado + en_pausa


def _avisar_admin(codigo, periodo, ttl_seg, titulo, cuerpo, url):
    from whatsapp import estado_compartido
    from whatsapp.trazas import notificar_superusers_error
    marca = f'topes_ia:aviso:{codigo}:{periodo}'
    try:
        if not estado_compartido.add(marca, 1, ttl=ttl_seg):
            return False
    except Exception as propio:
        _registrar_fallo(propio, 'Topes IA: no se pudo registrar el aviso %s', codigo)
        return False
    with transaction.atomic():
        notificado = notificar_superusers_error(titulo, cuerpo, url, cache_key=None)
    if notificado:
        return True
    try:
        estado_compartido.delete(marca)
    except Exception as propio:
        _registrar_fallo(propio, 'Topes IA: no se pudo desmarcar el aviso %s', codigo)
    return False


def _parametro(clave):
    """Valor entero del parámetro; 0 (sin límite) si falta, no es un número o es negativo."""
    from crm.claves_defecto import _parametro as leer
    try:
        return max(int(leer(clave, 0) or 0), 0)
    except (TypeError, ValueError):
        logger.warning('Topes IA: el parámetro %s no es un número entero; se toma como 0', clave)
        return 0


def evaluar_topes(agente=None, conversacion=None, ahora=None, claves=None, perfil_id=None):
    """Aplica los topes globales (0 = sin límite) y la disponibilidad de keys del agente.

    Solo corta con un consumo bien calculado: si algo falla en el cálculo no corta (la IA sigue como antes).
    `claves` permite reutilizar el resultado de `claves_para(agente)`. `perfil_id` aplica además los topes de ese
    cliente (`TopeConsumoIA`), también sin agente.
    """
    try:
        with transaction.atomic():
            return _evaluar_topes(agente, conversacion, ahora or datetime.now(), claves, perfil_id)
    except Exception:
        logger.exception('Topes IA: falló la evaluación de topes; no se corta')
        return SIN_CORTE


def _topes_o_vacio(agente, perfil_id=None):
    """Topes por cliente y agente. Si la lectura falla (p. ej. la tabla aún no existe) se anota un rato para no
    repetir el error en cada mensaje y se sigue sin ellos."""
    if cache.get(CLAVE_FALLO_AMBITO):
        return []
    try:
        with transaction.atomic():
            return topes_de_ambito(agente, perfil_id)
    except Exception:
        logger.exception('Topes IA: falló la lectura de los topes por cliente y agente; se siguen sin ellos')
        cache.set(CLAVE_FALLO_AMBITO, 1, TTL_FALLO_AMBITO_SEG)
        return []


def _evaluar_topes(agente, conversacion, ahora, claves, perfil_id=None):
    from crm.models import ConsumoTokenIA
    diario, mensual = _parametro('tope_tokens_diario'), _parametro('tope_tokens_mensual')
    if diario and consumo_de_plataforma('dia', ahora) >= diario:
        return ResultadoTopes(True, 'tope_diario', TEXTOS['tope_diario'], _id_periodo('dia', ahora),
                              segundos_hasta_fin('dia', ahora))
    consumo_mes = consumo_de_plataforma('mes', ahora) if (mensual or _parametro('alerta_saldo_bajo_tokens')) else 0
    if mensual and consumo_mes >= mensual:
        return ResultadoTopes(True, 'tope_mensual', TEXTOS['tope_mensual'], _id_periodo('mes', ahora),
                              segundos_hasta_fin('mes', ahora))
    rafaga = _parametro('anti_rafaga_mensajes_minuto')
    if rafaga and conversacion is not None:
        desde = ahora - timedelta(seconds=RAFAGA_VENTANA_SEG)
        recientes = ConsumoTokenIA.objects.filter(conversacion_id=conversacion.id, fecha__gte=desde).count()
        if recientes >= rafaga:
            return ResultadoTopes(True, 'anti_rafaga', TEXTOS['anti_rafaga'], f'{ahora:%Y%m%d%H}',
                                  segundos_hasta_fin('hora', ahora))
    if agente is not None or perfil_id:
        for tope in _topes_o_vacio(agente, perfil_id):
            if consumo_de_tope(tope, ahora) >= tope.tope_tokens:
                codigo = 'tope_agente' if tope.agente_id else 'tope_cliente'
                return ResultadoTopes(
                    True, codigo,
                    f'Se superó el tope de tokens por {tope.get_periodo_display().lower()} de {nombre_de_tope(tope)}.',
                    f'{tope.id}:{_id_periodo(tope.periodo, ahora)}', segundos_hasta_fin(tope.periodo, ahora))
    aviso = _parametro('alerta_saldo_bajo_tokens')
    if aviso and consumo_mes >= aviso:
        _avisar_admin('consumo_alto', _id_periodo('mes', ahora), segundos_hasta_fin('mes', ahora), 'Consumo de IA alto este mes',
                      f'El consumo de tokens del mes ({consumo_mes:,}) superó el aviso configurado ({aviso:,}).',
                      '/crm/centro-ia/')
    if agente is not None and tiene_claves(agente):
        if claves is None:
            claves = claves_para(agente, ahora)
        if not claves:
            return ResultadoTopes(True, 'claves_agotadas', TEXTOS['claves_agotadas'], _id_periodo('dia', ahora),
                                  segundos_hasta_fin('dia', ahora))
    return SIN_CORTE


def _enviar_espera(conversacion, resultado, ttl):
    """Texto de espera al cliente cuando no hay asesor a quién pasarle la conversación: una sola vez por
    conversación y período (las reactivaciones del bot no lo repiten). Se llama con `transaction.on_commit`, así no
    retrasa ni queda dentro de la transacción del mensaje. Si el envío falla se desmarca."""
    from whatsapp import estado_compartido
    marca = f'topes_ia:espera:{conversacion.id}:{resultado.periodo}'
    try:
        if not estado_compartido.add(marca, 1, ttl=ttl):
            return False
        enviado = False
        try:
            from whatsapp.services import get_whatsapp_service
            sesion = conversacion.contacto.sesion
            respuesta = get_whatsapp_service(sesion).send_text_message(
                sesion.session_id, conversacion.contacto.from_number, TEXTO_ESPERA,
                conversacion_id=conversacion.id, simularEscritura=True)
            if respuesta.get('success'):
                from whatsapp.funcionesWhatsappConversacion import persistir_y_difundir_automatico
                persistir_y_difundir_automatico(conversacion, TEXTO_ESPERA)
                enviado = True
        finally:
            if not enviado:
                estado_compartido.delete(marca)
        return enviado
    except Exception:
        logger.exception('Topes IA: no se pudo enviar el texto de espera a la conversación %s', conversacion.id)
        return False


def pasar_a_humano(resultado, conversacion, agente=None):
    """Corte por tope: avisa al administrador (una vez por período y motivo), asigna un asesor y pausa el bot.
    Si no hay asesor disponible, el cliente recibe un texto de espera (una vez por conversación y período).

    Devuelve el asesor asignado o None; con o sin asesor, la IA queda pausada en la conversación."""
    if not resultado.cortar:
        return None
    ttl = resultado.ttl or 3600
    nombre = getattr(agente, 'nombre', '') or 'sin agente'
    _avisar_admin(resultado.codigo, resultado.periodo, ttl, 'La IA se cortó por un tope de consumo',
                  f'{escape(resultado.motivo)} Las conversaciones pasan a un asesor. Agente: {escape(nombre)}.',
                  '/crm/centro-ia/')
    return _derivar(conversacion, resultado, ttl, 'tope_ia')


def pasar_a_persona(conversacion, ahora=None):
    """El proveedor rechazó el texto por su filtro de contenido: esta conversación pasa a una persona. No es un corte
    por tope: no toca la clave ni avisa al administrador. Pausa la IA en la conversación y siempre queda alguien
    avisado: el asesor (el que ya la tenía o el que se le asigna, con el mensaje de traspaso al contacto) o, si no
    hay a quién pasarla, el dueño de la cuenta; en ese caso el contacto recibe el texto de espera una vez por día.
    Devuelve el asesor o None."""
    ahora = ahora or datetime.now()
    resultado = ResultadoTopes(True, 'filtro_contenido', TEXTOS['filtro_contenido'], _id_periodo('dia', ahora),
                               segundos_hasta_fin('dia', ahora))
    return _derivar(conversacion, resultado, resultado.ttl, MOTIVO_SIN_RESPUESTA, avisar_siempre=True)


def _derivar(conversacion, resultado, ttl, motivo, avisar_siempre=False):
    """Asigna un asesor y pausa la IA en la conversación. `avisar_siempre` (derivación por filtro de contenido): el
    asesor que ya tenía la conversación también recibe el aviso y, si no queda ningún asesor, se avisa al dueño de
    la cuenta. Sin él se comporta como el corte por tope."""
    asesor = None
    if conversacion is not None:
        try:
            # El paso a un asesor de siempre (lote 6): pausa aunque no haya asesor y no toca el menú en curso.
            from whatsapp.funciones_atencion import pasar_a_humano as pasar_a_un_asesor
            opciones = {'avisar_si_ya_asignado': True} if avisar_siempre else {}
            with transaction.atomic():
                asesor = pasar_a_un_asesor(conversacion, motivo=resultado.codigo or motivo,
                                           asignacion={'motivo': motivo, **opciones}, pausar_sin_asesor=True,
                                           pausar_menu=False)
        except Exception as propio:
            _registrar_fallo(propio, 'Topes IA: no se pudo asignar un asesor a la conversación %s', conversacion.id)
        if conversacion.ai_activo:
            conversacion.ai_activo = False
            conversacion.save(update_fields=['ai_activo'])
        if asesor is None:
            transaction.on_commit(lambda: _enviar_espera(conversacion, resultado, ttl))
            if avisar_siempre:
                _avisar_sin_asesor(conversacion, resultado, ttl)
    return asesor


def _avisar_sin_asesor(conversacion, resultado, ttl):
    """La conversación quedó esperando a una persona y no hay asesor a quién pasarla: se avisa al dueño de la
    cuenta, una vez por conversación y período. Si el aviso no se puede guardar, se desmarca para reintentar."""
    from whatsapp import estado_compartido
    try:
        with transaction.atomic():
            contacto = conversacion.contacto
            duenio = getattr(contacto.sesion, 'usuario', None)
        if duenio is None:
            return False
        marca = f'topes_ia:sin_asesor:{conversacion.id}:{resultado.periodo}'
        if not estado_compartido.add(marca, 1, ttl=ttl):
            return False
        try:
            from core.funciones import notificacion
            from crm.helpers_asignacion import _link_conversacion
            nombre = (getattr(contacto, 'contacto_nombre', '') or '').strip()
            numero = (getattr(contacto, 'contacto_numero', '') or getattr(contacto, 'from_number', '') or '').strip()
            quien = f'{nombre} ({numero})' if nombre and numero else (nombre or numero or 'un contacto')
            with transaction.atomic():
                notificacion(titulo='La IA no pudo responder y no hay un asesor disponible',
                             cuerpo=f'La IA no pudo responder un mensaje de {escape(quien)} y la conversación quedó '
                                    f'esperando a una persona.',
                             destinatario=duenio, url=_link_conversacion(conversacion), prioridad=1, tipo=4)
            return True
        except Exception:
            estado_compartido.delete(marca)
            raise
    except Exception as propio:
        _registrar_fallo(propio, 'Topes IA: no se pudo avisar al dueño de la conversación %s', conversacion.id)
        return False


def corte_de_estado(estado, perfil_id=None, ahora=None):
    """`ResultadoTopes` de un corte del control de la plataforma (`SinPermisoDePlataforma.estado` o el corte de
    `ia_disponible.permitir_mensajes`) para `pasar_a_humano`: el motivo es el texto del administrador de
    `ia_disponible` (qué pasó y dónde se arregla) y el período es el día, por cuenta, así el aviso al administrador sale
    una vez al día por cuenta y causa. Revisión 2026-12-08 (ronda 5)."""
    from crm import ia_disponible
    ahora = ahora or datetime.now()
    causa = getattr(estado, 'causa', '') or 'sin_permiso'
    if estado is not None and causa == ia_disponible.SIN_CUENTA and getattr(estado, 'detalle', ''):
        motivo = estado.detalle
    elif estado is not None and not estado.ok:
        motivo = ia_disponible.texto(estado, admin=True)
    else:
        motivo = 'La IA de la plataforma no tiene permiso para esta cuenta en este momento.'
    return ResultadoTopes(True, f'plataforma_{causa}', motivo, f'{perfil_id or "sin_cuenta"}:{_id_periodo("dia", ahora)}',
                          segundos_hasta_fin('dia', ahora))


def claves_o_corte(agente, conversacion):
    """Para el motor de WhatsApp: `(claves, corte)`.

    Calcula las keys disponibles y evalúa los topes. Si hay que cortar, hace el paso a humano y devuelve
    `([], corte)`; si no, `(claves, SIN_CORTE)` y, si entró una clave de la plataforma, deja guardada la verificación
    de la cuenta del mensaje (`ia_disponible.recordar_sin_corte`). A prueba de fallos: ante cualquier error devuelve las keys activas
    del agente y sin corte, como antes de los topes."""
    try:
        claves = claves_para(agente)
        corte = evaluar_topes(agente=agente, conversacion=conversacion, claves=claves)
        if not corte.cortar:
            if getattr(agente, 'perfil_id', None) and any(es_de_la_plataforma(clave) for clave in claves):
                from crm.ia_disponible import recordar_sin_corte
                recordar_sin_corte(agente.perfil_id)
            return claves, SIN_CORTE
    except Exception:
        logger.exception('Topes IA: falló el cálculo para el agente %s; se usan las keys activas', getattr(agente, 'id', '?'))
        return _claves_activas(agente), SIN_CORTE
    try:
        pasar_a_humano(corte, conversacion, agente)
    except Exception:
        logger.exception('Topes IA: falló el paso a humano de la conversación %s', getattr(conversacion, 'id', '?'))
    return [], corte
