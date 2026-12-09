"""Si un cliente puede usar ahora la IA de la plataforma para una función (uso general, imágenes o video) y, si no, por
qué: el único sitio que decide la causa y el mensaje, distinto para el cliente y para el administrador.

- `estado(perfil_id, funcion, fresco=False)` -> `Estado`: `ok`, `causa`, la clave usable (solo con `fresco=True`) y
  los datos del mensaje. Lo usan las pantallas (con la caché corta, `TTL_SEG`, para no sumar consultas a cada página) y
  el servidor antes de llamar al proveedor (`fresco=True`: sin caché). La interfaz no es la única barrera.
- `aviso(estado, admin)` / `texto(estado, admin)`: el mensaje exacto por causa y función. Al cliente, «Avisa al
  administrador de la plataforma»; al administrador, dónde se arregla, con enlace.
- `es_admin(usuario, request)`: administrador de la plataforma, también cuando entró «como» un cliente.
- `autorizar`, `autorizar_usuario` (por `MiddlewarePermisoIA`), `autorizar_administrador`, `autorizar_sistema`,
  `abrir_canal` y `permitir`: los únicos permisos para usar una clave de la plataforma; los verifica el control único
  `agents_ai.providers.autorizacion.exigir_clave` en cada llamada a un proveedor (§ Tercera revisión).

Causas, en orden: cliente no válido, error de lectura, apagada por el administrador, falta la clave de la función, la
clave no sirve (inactiva, eliminada, modelo que no hace esa función), sin saldo, tope de la clave, topes globales de la
plataforma, tope del cliente (propio o por defecto). Todo falla cerrado: si algo no se puede leer, no se usa la IA y el
mensaje no culpa al cliente. Documentación: .ai/docs/claves_por_defecto.md § Disponibilidad.
"""
import atexit
import contextvars
import logging
import threading
from dataclasses import dataclass, replace
from datetime import date, timedelta

from django.core.cache import cache
from django.db import transaction

from crm import claves_defecto as cd

logger = logging.getLogger(__name__)

TTL_SEG = 30
CLAVE_VERSION = 'ia_disponible:version'
URL_CLAVES = '/crm/centro-ia/claves/'
URL_LIMITES = '/crm/centro-ia/parametros/'
URL_CLIENTES = '/autenticacion/personas/'
RUTA_CLAVES = 'IA · Configuración › Claves y proveedores'
RUTA_LIMITES = 'IA · Configuración › Parámetros y límites'
NOMBRE = {cd.GENERAL: 'uso general', cd.IMAGENES: 'imágenes', cd.VIDEO: 'video'}
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre')

SIN_CUENTA = 'sin_cuenta'
LECTURA = 'lectura'
APAGADA = 'apagada'
SIN_CLAVE = 'sin_clave'
CLAVE_NO_SIRVE = 'clave_no_sirve'
SIN_CUPO = 'sin_cupo'
TOPE_CLAVE = 'tope_clave'
TOPE_PLATAFORMA = 'tope_plataforma'
TOPE_CLIENTE = 'tope_cliente'
DEL_CLIENTE = (SIN_CUENTA, LECTURA, APAGADA, TOPE_CLIENTE)

AL_CLIENTE = 'Avisa al administrador de la plataforma.'
TEXTO_SIN_CUENTA = 'Esta cuenta no puede usar la IA de la plataforma.'
TEXTO_LECTURA = 'No pudimos comprobar la IA de la plataforma en este momento. Inténtalo de nuevo en unos minutos.'
TEXTO_APAGADA = 'El administrador desactivó la IA de la plataforma para esta cuenta.'
TEXTO_APAGADA_ADMIN = 'La IA de la plataforma está apagada para esta cuenta. Se enciende en la ficha del cliente.'
TEXTO_SIN_CLAVE = 'La plataforma todavía no tiene una clave de IA para {funcion}.'
TEXTO_SIN_CLAVE_ADMIN = f'Configúrala en {RUTA_CLAVES}.'
TEXTO_NO_SIRVE = 'La IA de la plataforma para {funcion} no está disponible ahora.'
TEXTO_NO_SIRVE_CLIENTE = 'Avisa al administrador de la plataforma para que la revise.'
TEXTO_SIN_CUPO = 'La IA de la plataforma para {funcion} se quedó sin saldo por ahora.'
TEXTO_SIN_CUPO_ADMIN = f'Recarga la cuenta del proveedor y reactiva la clave en {RUTA_CLAVES}.'
TEXTO_TOPE_CLAVE = 'La IA de la plataforma para {funcion} llegó a su límite de uso por ahora.'
TEXTO_TOPE_CLAVE_CLIENTE = 'Inténtalo más tarde o avisa al administrador de la plataforma.'
TEXTO_TOPE_CLAVE_ADMIN = f'Sube el tope de la clave o ponle un respaldo en {RUTA_CLAVES}.'
TEXTO_TOPE_PLATAFORMA = {'tope_diario': 'La IA de la plataforma llegó a su límite de uso de hoy. Inténtalo mañana.',
                         'tope_mensual': 'La IA de la plataforma llegó a su límite de uso de este mes.'}
TEXTO_TOPE_PLATAFORMA_ADMIN = f'Los topes de la plataforma se cambian en {RUTA_LIMITES}.'
TEXTO_TOPE_CLIENTE = 'Tu cuenta llegó a su límite de uso de IA de este {periodo}. Se reinicia {cuando}.'
TEXTO_TOPE_CLIENTE_CLIENTE = 'Si necesitas más, avisa al administrador de la plataforma.'
TEXTO_TOPE_CLIENTE_ADMIN = ('Esta cuenta llegó a su tope {origen} de IA de este {periodo}. Se reinicia {cuando}. '
                            f'Cámbialo en {RUTA_LIMITES}.')
TEXTO_PRUEBA = ('Tu cuenta es nueva y todavía no está aprobada para usar la IA de la plataforma. Avisa al administrador '
                'de la plataforma para que la apruebe.')
TEXTO_PRUEBA_TOPE = ('Tu cuenta es nueva y llegó al límite de IA de prueba de este {periodo}. Se reinicia {cuando}. Avisa al '
                     'administrador de la plataforma para que apruebe tu cuenta.')
TEXTO_PRUEBA_ADMIN = ('Esta cuenta es nueva y todavía no está aprobada: llegó a su tope de prueba de IA de este {periodo}. '
                      f'Apruébala en {RUTA_LIMITES} › IA de la plataforma por cliente.')
CANAL_WIDGET, CANAL_PRUEBA = 'widget', 'chat_crm'
PARAMETRO_CANAL = {CANAL_WIDGET: ('ia_tope_diario_widget', 'ia_widget_respuestas_hora'),
                   CANAL_PRUEBA: ('ia_tope_diario_chat_prueba', 'ia_chat_prueba_respuestas_hora')}
TOPE_CANAL_SUGERIDO = 100_000
RESPUESTAS_HORA_SUGERIDAS = {CANAL_WIDGET: 30, CANAL_PRUEBA: 60}
TEXTO_CANAL = {CANAL_WIDGET: 'En este momento no podemos responder automáticamente. Déjanos tu mensaje y te responderemos '
                             'pronto.',
               CANAL_PRUEBA: 'El chat de prueba de este asistente llegó a su límite de IA por ahora. Vuelve a probar más '
                             'tarde; tus cuentas conectadas siguen respondiendo.'}


@dataclass(frozen=True)
class Estado:
    causa: str
    funcion: str
    detalle: str = ''
    reinicio: date = None
    origen: str = ''
    clave: object = None
    nuevos: int = 0
    tope: int = 0

    @property
    def ok(self):
        return not self.causa


def _version():
    try:
        return cache.get(CLAVE_VERSION) or 0
    except Exception:
        return 0


def olvidar():
    """Descarta lo guardado en la caché de este proceso (se llama al guardar una clave, un cliente o el tope por
    defecto), y las verificaciones que guardan los permisos de este proceso (`_memo`). En los demás procesos dura a lo
    sumo `TTL_SEG`."""
    _GENERACION[0] += 1
    try:
        cache.set(CLAVE_VERSION, _version() + 1, None)
    except Exception:
        logger.exception('IA disponible: no se pudo renovar la caché')


def estado(perfil_id, funcion=cd.GENERAL, fresco=False, ahora=None):
    """`Estado` de la IA de la plataforma del cliente `perfil_id` para `funcion`. Con `fresco=False` usa la caché corta
    (sin la clave); con `fresco=True` calcula siempre y devuelve la clave usable en `Estado.clave`."""
    if funcion not in cd.FUNCIONES:
        raise ValueError(f'Función de IA desconocida: {funcion}')
    llave = f'ia_disponible:{_version()}:{perfil_id or 0}:{funcion}'
    if not fresco:
        try:
            guardado = cache.get(llave)
        except Exception:
            guardado = None
        if guardado is not None:
            causa, detalle, reinicio, origen = guardado
            return Estado(causa, funcion, detalle, date.fromisoformat(reinicio) if reinicio else None, origen)
    resultado = _calcular(perfil_id, funcion, ahora)
    try:
        cache.set(llave, (resultado.causa, resultado.detalle,
                          resultado.reinicio.isoformat() if resultado.reinicio else '', resultado.origen), TTL_SEG)
    except Exception:
        logger.exception('IA disponible: no se pudo guardar en la caché')
    return resultado if fresco else replace(resultado, clave=None)


def _calcular(perfil_id, funcion, ahora):
    """Primero las causas del cliente (`causa_del_cliente`) y después las de la clave: así el tope de prueba, el por
    defecto y el diario conjunto se aplican aunque la clave general falte o no sirva y quien llama use otra clave de la
    plataforma (la de la consola del Constructor)."""
    causa = causa_del_cliente(perfil_id, funcion, ahora)
    if causa is not None:
        return causa
    clave, causa, detalle = clave_de(funcion)
    if causa:
        return Estado(causa, funcion, detalle)
    from crm import topes_ia
    usable = topes_ia.clave_disponible(clave, ahora)
    if usable is None:
        if topes_ia.sin_cupo(clave):
            return Estado(SIN_CUPO, funcion)
        return Estado(TOPE_CLAVE, funcion)
    return Estado('', funcion, clave=usable)


def causa_de_la_cuenta(perfil_id, funcion=cd.GENERAL):
    """None si la cuenta es válida y su IA de la plataforma no está apagada; si no, el `Estado` que lo impide."""
    try:
        if not cd.perfil_valido(perfil_id):
            return Estado(SIN_CUENTA, funcion)
        guardado = cd.nivel_guardado(perfil_id)
    except Exception:
        logger.exception('IA disponible: no se pudo leer la IA de la plataforma del cliente %s', perfil_id)
        return Estado(LECTURA, funcion)
    if guardado is not None and guardado not in (cd.TEXTO, cd.COMPLETA):
        return Estado(APAGADA, funcion)
    return None


def causa_del_cliente(perfil_id, funcion=cd.GENERAL, ahora=None, con_presupuesto=False):
    """None si el cliente `perfil_id` puede usar ahora la IA de la plataforma para `funcion`; si no, el `Estado` que lo
    corta: cliente no válido, error de lectura, IA apagada por el administrador, topes de la plataforma, tope propio y
    (fuera de los canales con presupuesto propio) el tope de prueba o por defecto y el diario de las cuentas por
    aprobar. Con `con_presupuesto=True` (chat web y chat de prueba) el tope por defecto lo reemplaza el presupuesto del
    canal y una cuenta por aprobar no usa la plataforma. Falla cerrado. Es lo que verifica cada permiso de cliente
    (`autorizar`) y lo primero de `estado`."""
    causa = causa_de_la_cuenta(perfil_id, funcion)
    if causa is not None:
        return causa
    from crm import topes_ia
    corte = topes_ia.evaluar_topes(perfil_id=perfil_id, ahora=ahora)
    if corte.cortar:
        return estado_de_corte(corte, funcion, ahora)
    try:
        if con_presupuesto:
            return None if cd.aprobada(perfil_id) else Estado(TOPE_CLIENTE, funcion, 'sin_ia', None, cd.PRUEBA)
        motivo = cd.motivo_tope(perfil_id, ahora=ahora)
        if motivo is not None:
            origen, periodo = motivo
            reinicio = None if periodo == 'sin_ia' else _reinicio(periodo, ahora)
            return Estado(TOPE_CLIENTE, funcion, periodo, reinicio, origen)
    except Exception:
        logger.exception('IA disponible: no se pudo leer el tope por defecto del cliente %s', perfil_id)
        return Estado(LECTURA, funcion)
    return None


def _reinicio(periodo, ahora=None):
    """Día en que vuelve a empezar el período ('dia' o 'mes') que corre en `ahora` (por defecto, el reloj de `topes_ia`)."""
    from crm import topes_ia
    inicio = topes_ia.inicio_periodo('dia' if periodo == 'dia' else 'mes', ahora)
    if periodo == 'dia':
        return (inicio + timedelta(days=1)).date()
    return (inicio + timedelta(days=32)).replace(day=1).date()


def estado_de_corte(corte, funcion=cd.GENERAL, ahora=None):
    """`Estado` de un corte de `topes_ia.evaluar_topes`: el tope del cliente o del agente (con su período y cuándo se
    reinicia) o un tope global de la plataforma."""
    if corte.codigo in ('tope_cliente', 'tope_agente'):
        periodo = 'dia' if 'por día' in (corte.motivo or '') else 'mes'
        return Estado(TOPE_CLIENTE, funcion, periodo, _reinicio(periodo, ahora), cd.PROPIO)
    return Estado(TOPE_PLATAFORMA, funcion, corte.codigo)


def clave_de(funcion):
    """(clave, '', '') si la plataforma tiene una clave elegida que sirve para `funcion`; si no (None, causa, motivo para
    el administrador)."""
    from agents_ai.providers.capacidades import no_responde_chat
    from crm.models import ApiKeyIA
    clave = cd.clave_por_defecto(funcion)
    if funcion == cd.GENERAL and clave is not None and no_responde_chat(clave.modelo):
        return None, CLAVE_NO_SIRVE, 'El modelo de esta clave no responde texto.'
    if funcion == cd.VIDEO and clave is not None:
        from agents_ai import generacion_video
        if not generacion_video.soporta_prueba(clave.modelo):
            return None, CLAVE_NO_SIRVE, 'El modelo de esta clave no genera video en la plataforma.'
    if clave is not None:
        return clave, '', ''
    try:
        pk = cd.id_elegido(funcion)
        if pk is None:
            return None, SIN_CLAVE, ''
        with transaction.atomic():
            elegida = ApiKeyIA.objects.filter(pk=pk).first()
    except Exception:
        logger.exception('IA disponible: no se pudo leer la clave elegida de %s', funcion)
        return None, LECTURA, ''
    return None, CLAVE_NO_SIRVE, cd.problema(elegida, funcion)


def funciones_sin_clave():
    """Nombres de las funciones (uso general, imágenes, video) sin una clave de la plataforma que sirva: lo que el panel
    del Administrador avisa como «Falta la clave de IA para …»."""
    return [NOMBRE[f] for f in cd.FUNCIONES if clave_de(f)[1] in (SIN_CLAVE, CLAVE_NO_SIRVE)]


def _cuando(dia, hoy=None):
    hoy = hoy or date.today()
    if dia is None:
        return 'al empezar el próximo período'
    if dia <= hoy + timedelta(days=1):
        return 'mañana'
    return f'el {dia.day} de {MESES[dia.month - 1]}'


def aviso(estado_, admin=False):
    """{'texto', 'enlace', 'rotulo'} del mensaje para `estado_`: al cliente, qué pasó y que avise al administrador de la
    plataforma; al administrador, qué pasó y dónde arreglarlo (con enlace). '' si está disponible."""
    if estado_ is None or estado_.ok:
        return {'texto': '', 'enlace': '', 'rotulo': ''}
    funcion = NOMBRE.get(estado_.funcion, estado_.funcion)
    causa, enlace, rotulo = estado_.causa, '', ''
    if causa == SIN_CUENTA:
        texto = TEXTO_SIN_CUENTA
    elif causa == LECTURA:
        texto = TEXTO_LECTURA
    elif causa == APAGADA:
        texto = TEXTO_APAGADA_ADMIN if admin else TEXTO_APAGADA
        enlace, rotulo = URL_CLIENTES, 'Abrir Clientes y usuarios'
    elif causa == SIN_CLAVE:
        texto = TEXTO_SIN_CLAVE.format(funcion=funcion) + ' ' + (TEXTO_SIN_CLAVE_ADMIN if admin else AL_CLIENTE)
        enlace, rotulo = URL_CLAVES, 'Abrir Claves y proveedores'
    elif causa == CLAVE_NO_SIRVE:
        base = TEXTO_NO_SIRVE.format(funcion=funcion)
        texto = (f'{base} {estado_.detalle} Revísala en {RUTA_CLAVES}.'.replace('  ', ' ') if admin
                 else f'{base} {TEXTO_NO_SIRVE_CLIENTE}')
        enlace, rotulo = URL_CLAVES, 'Abrir Claves y proveedores'
    elif causa == SIN_CUPO:
        texto = TEXTO_SIN_CUPO.format(funcion=funcion) + ' ' + (TEXTO_SIN_CUPO_ADMIN if admin else AL_CLIENTE)
        enlace, rotulo = URL_CLAVES, 'Abrir Claves y proveedores'
    elif causa == TOPE_CLAVE:
        texto = (TEXTO_TOPE_CLAVE.format(funcion=funcion) + ' '
                 + (TEXTO_TOPE_CLAVE_ADMIN if admin else TEXTO_TOPE_CLAVE_CLIENTE))
        enlace, rotulo = URL_CLAVES, 'Abrir Claves y proveedores'
    elif causa == TOPE_PLATAFORMA:
        base = TEXTO_TOPE_PLATAFORMA.get(estado_.detalle, 'La IA de la plataforma llegó a su límite de uso por ahora.')
        texto = f'{base} {TEXTO_TOPE_PLATAFORMA_ADMIN}' if admin else (
            base if estado_.detalle == 'tope_diario' else f'{base} {AL_CLIENTE}')
        enlace, rotulo = URL_LIMITES, 'Abrir Parámetros y límites'
    elif estado_.origen == cd.PRUEBA:
        periodo = 'día' if estado_.detalle == 'dia' else 'mes'
        cuando = _cuando(estado_.reinicio)
        if admin:
            texto = TEXTO_PRUEBA_ADMIN.format(periodo=periodo)
        elif estado_.reinicio is None:
            texto = TEXTO_PRUEBA
        else:
            texto = TEXTO_PRUEBA_TOPE.format(periodo=periodo, cuando=cuando)
        enlace, rotulo = URL_LIMITES, 'Abrir Parámetros y límites'
    else:
        periodo = 'día' if estado_.detalle == 'dia' else 'mes'
        cuando = _cuando(estado_.reinicio)
        if admin:
            origen = 'por defecto' if estado_.origen == cd.POR_DEFECTO else 'propio'
            texto = TEXTO_TOPE_CLIENTE_ADMIN.format(origen=origen, periodo=periodo, cuando=cuando)
        else:
            texto = TEXTO_TOPE_CLIENTE.format(periodo=periodo, cuando=cuando) + ' ' + TEXTO_TOPE_CLIENTE_CLIENTE
        enlace, rotulo = URL_LIMITES, 'Abrir Parámetros y límites'
    if not admin:
        enlace, rotulo = '', ''
    return {'texto': texto, 'enlace': enlace, 'rotulo': rotulo}


def texto(estado_, admin=False):
    return aviso(estado_, admin)['texto']


def es_admin(usuario, request=None):
    """Administrador de la plataforma: el usuario o, si entró «como» un cliente (`cambiarSesionView`), quien entró."""
    from seguridad.perfiles import es_administrador_plataforma
    if es_administrador_plataforma(usuario):
        return True
    anterior = getattr(request, 'session', {}).get('user_anterior') if request is not None else None
    if not anterior:
        return False
    try:
        from autenticacion.models import Usuario
        return es_administrador_plataforma(Usuario.objects.filter(pk=int(anterior)).first())
    except Exception:
        logger.exception('IA disponible: no se pudo leer quién entró como este cliente')
        return False


def mensaje(error, request):
    """El texto de un error de la IA (`ErrorMotor`, `ErrorIA`, `ErrorLectura`) para quien lo ve: si trae su `estado` y
    quien mira es administrador, el mensaje del administrador (o su texto `admin`, el de un fallo del proveedor con la
    clave que falló); si no, el del error."""
    estado_ = getattr(error, 'estado', None)
    propio = getattr(error, 'admin', '')
    if ((estado_ is not None and not estado_.ok) or propio) and es_admin(getattr(request, 'user', None), request):
        return texto(estado_, admin=True) if estado_ is not None and not estado_.ok else propio
    return str(error)


def _parametro_entero(clave, sugerido):
    crudo = cd._parametro(clave, None)
    texto = str(crudo).strip() if crudo is not None else ''
    return int(texto) if texto.isascii() and texto.isdigit() else sugerido


def usa_la_plataforma(clave):
    """Si `clave` (la primera con la que respondería el agente) es de la plataforma: sin perfil, global o no."""
    from crm.topes_ia import es_de_la_plataforma
    return es_de_la_plataforma(clave)


RESERVA_MINIMA = 4000
CARACTERES_POR_TOKEN = 3
PARAMETRO_CANAL_CUENTA = 'ia_tope_diario_widget_cuenta'
PARAMETRO_CANAL_MES = 'ia_techo_mensual_widget_cuenta'
TOPE_CANAL_CUENTA_SUGERIDO = 300_000


def _redis_ok():
    """Si el estado compartido llega a Redis (o corre en modo solo local, el de las pruebas). Con Redis caído, el
    contador sería por proceso: los canales con presupuesto fallan cerrado."""
    from whatsapp import estado_compartido
    try:
        estado_compartido._conexion().ping()
        return True
    except estado_compartido.SoloLocal:
        return True
    except Exception:
        return False


def _llaves(agente, canal, momento):
    cuenta = agente.perfil_id
    return {'agente': f'ia_canal:{canal}:{agente.pk}:{momento:%Y%m%d}',
            'cuenta': f'ia_canal:{canal}:cuenta:{cuenta}:{momento:%Y%m%d}',
            'mes': f'ia_canal:{canal}:cuenta:{cuenta}:{momento:%Y%m}'}


def _topes_canal(canal):
    return {'agente': _parametro_entero(PARAMETRO_CANAL[canal][0], TOPE_CANAL_SUGERIDO),
            'cuenta': _parametro_entero(PARAMETRO_CANAL_CUENTA, TOPE_CANAL_CUENTA_SUGERIDO),
            'mes': _parametro_entero(PARAMETRO_CANAL_MES, cd.tope_por_defecto())}


def reserva_estimada(agente, *textos):
    """Tokens que se reservan antes de responder en un canal con presupuesto: la entrada más grande que puede armar el
    agente (prompt, contexto estático amplio, contexto recuperado, datos de herramientas y los textos de la petición, a
    `CARACTERES_POR_TOKEN` caracteres por token) más su salida máxima (`cfg_max_output_tokens`), con un mínimo de
    `RESERVA_MINIMA`. Es un techo: `ajustar_canal` devuelve lo que sobre."""
    from crm.models import PARAMETROS_IA_DEFAULT
    try:
        from crm.ia_config import parametros_efectivos
        params = parametros_efectivos(agente=agente)
    except Exception:
        logger.exception('IA disponible: no se pudieron leer los parámetros del agente %s; se usan los de siempre',
                         getattr(agente, 'pk', '?'))
        params = {}

    def valor(campo):
        dato = params.get(campo)
        return int(dato if dato is not None else PARAMETROS_IA_DEFAULT.get(campo, 0) or 0)
    caracteres = sum(len(str(getattr(agente, campo, '') or '')) for campo in (
        'prompt_template', 'personalidad', 'estilo_escritura'))
    caracteres += valor('cfg_max_static_amplia') + valor('cfg_max_context_chars') + valor('cfg_max_api_chars')
    caracteres += sum(len(str(texto or '')) for texto in textos)
    return max(RESERVA_MINIMA, caracteres // CARACTERES_POR_TOKEN + valor('cfg_max_output_tokens'))


def reservar_canal(agente, canal, visitante, ahora=None, tokens=None):
    """('', reserva) si el canal con presupuesto propio (`CANAL_WIDGET`: chat web público; `CANAL_PRUEBA`: chat de
    prueba) puede responder con la clave de la plataforma; si no, (texto, None).

    - Cuenta por aprobar: no usa la clave de la plataforma hasta que el Administrador la apruebe.
    - Cuenta aprobada: presupuesto diario por agente (`ia_tope_diario_widget` / `ia_tope_diario_chat_prueba`, 100.000),
      diario por cuenta sumando todos sus agentes (`ia_tope_diario_widget_cuenta`, 300.000) y techo mensual por cuenta
      (`ia_techo_mensual_widget_cuenta`; sin fila, el tope por defecto), más respuestas por visitante y hora.
    - Reserva `tokens` (por defecto `reserva_estimada(agente)`) ANTES de llamar al modelo con `incr` atómico en
      `whatsapp.estado_compartido` y la devuelve si se pasa; `ajustar_canal` corrige con lo real. Con Redis caído o
      cualquier error, falla cerrado. Se llama justo antes de cada clave de la plataforma que se vaya a usar, y la
      reserva es la que exige el permiso del canal (`autorizar(..., reserva=reserva)`).
    Su consumo no cuenta para el tope por defecto: agotarlo no corta los demás canales."""
    from whatsapp import estado_compartido
    from crm import topes_ia
    momento = ahora or topes_ia.datetime.now()
    try:
        reservado = int(tokens) if tokens else reserva_estimada(agente)
        if not cd.aprobada(agente.perfil_id):
            return (TEXTO_CANAL[canal] if canal == CANAL_WIDGET else TEXTO_PRUEBA), None
        if not _redis_ok():
            logger.error('IA disponible: sin Redis, el %s del agente %s no responde con la plataforma', canal, agente.pk)
            return TEXTO_CANAL[canal], None
        limite = _parametro_entero(PARAMETRO_CANAL[canal][1], RESPUESTAS_HORA_SUGERIDAS[canal])
        llave = f'ia_canal:{canal}:{agente.pk}:{str(visitante)[:80]}:{momento:%Y%m%d%H}'
        if limite and estado_compartido.incr(llave, ttl=3700) > limite:
            logger.warning('IA disponible: un visitante del %s del agente %s pasó sus respuestas por hora', canal, agente.pk)
            return TEXTO_CANAL[canal], None
        llaves, topes = _llaves(agente, canal, momento), _topes_canal(canal)
        ttl = {'agente': 2 * 86400, 'cuenta': 2 * 86400, 'mes': 32 * 86400}
        hechas = []
        for nombre, clave_estado in llaves.items():
            valor = estado_compartido.incr(clave_estado, ttl=ttl[nombre], cantidad=reservado)
            hechas.append(clave_estado)
            if topes[nombre] and valor > topes[nombre]:
                for deshacer in hechas:
                    estado_compartido.incr(deshacer, ttl=ttl[nombre], cantidad=-reservado)
                logger.warning('IA disponible: el %s del agente %s llegó a su presupuesto (%s)', canal, agente.pk, nombre)
                return TEXTO_CANAL[canal], None
    except Exception:
        logger.exception('IA disponible: no se pudo reservar el presupuesto del %s del agente %s', canal, agente.pk)
        return TEXTO_CANAL[canal], None
    return '', {'llaves': llaves, 'reservado': reservado, 'canal': canal, 'perfil_id': agente.perfil_id,
                'abierta': True}


def ajustar_canal(reserva, tokens):
    """Corrige la reserva con los tokens reales (0 si no hubo respuesta: la devuelve) y la cierra: el permiso del canal
    deja de valer. Se llama en un `finally`. Solo una vez por reserva. Nunca lanza."""
    from whatsapp import estado_compartido
    if not reserva or not reserva.get('abierta'):
        return
    reserva['abierta'] = False
    diferencia = int(tokens or 0) - reserva['reservado']
    try:
        if diferencia:
            for clave_estado in reserva['llaves'].values():
                estado_compartido.incr(clave_estado, ttl=32 * 86400, cantidad=diferencia)
    except Exception:
        logger.exception('IA disponible: no se pudo ajustar el presupuesto de un canal')


def aviso_de_consumo(usuario):
    """Aviso para el panel de inicio del cliente cuando su cuenta usó el 80 % o el 100 % de su tope de IA del mes
    (propio, por defecto o de prueba), o None. Sin cifras de costo de la plataforma."""
    from crm import topes_ia
    from crm.models import PerfilNegocioIA
    from whatsapp.costos_clientes import duenos_de
    dueno = duenos_de({usuario.pk}).get(usuario.pk)
    perfil = PerfilNegocioIA.objects.filter(usuario_id=dueno, status=True).only('pk').first() if dueno else None
    if perfil is None:
        return None
    tope, origen = cd.tope_del_cliente(perfil.pk)
    if not tope:
        return None
    if origen == cd.PROPIO:
        usado = topes_ia.consumo_de_tope(cd.tope_mensual(perfil.pk))
    else:
        usado = cd.consumo_plataforma_del_mes(perfil.pk)
    if usado >= tope:
        return {'tono': 'peligro', 'icono': 'fa fa-robot', 'red': '', 'texto': cd.TEXTOS_UMBRAL[100][1], 'detalle': '',
                'boton': None,
                'nota': ''}
    if usado * 100 >= tope * 80:
        titulo, cuerpo = cd.TEXTOS_UMBRAL[80]
        return {'tono': 'aviso', 'icono': 'fa fa-robot', 'red': '', 'texto': f'{titulo}.',
                'detalle': cuerpo.split('. ', 1)[1], 'boton': None, 'nota': ''}
    return None


CANAL_MENSAJES = 'mensajes'
CANAL_API = 'api'
CANAL_CONTENIDO = 'contenido'
CANAL_COMENTARIOS = 'comentarios'
CANAL_VECTORIZAR = 'vectorizar'
CANALES_DEL_CLIENTE = (CANAL_MENSAJES, CANAL_API, CANAL_CONTENIDO, CANAL_COMENTARIOS, CANAL_VECTORIZAR)
CANALES_CON_PRESUPUESTO = (CANAL_WIDGET, CANAL_PRUEBA)
CANAL_ADMINISTRADOR = 'administrador'
CANAL_SISTEMA = 'sistema'
MOTIVOS_SISTEMA = ('script_de_prueba',)
PERMISOS_SISTEMA_DIA = 20


def _permiso(perfil_id, funcion, canal, verificar):
    import time
    from agents_ai.providers import autorizacion
    return autorizacion.conceder(autorizacion.Permiso(perfil_id, funcion, canal, verificar,
                                                      time.monotonic() + autorizacion.VIGENCIA_SEG))


def _reserva_vale(reserva, perfil_id, canal):
    return (isinstance(reserva, dict) and reserva.get('abierta') is True and reserva.get('canal') == canal
            and reserva.get('perfil_id') == perfil_id)


MEMO_SEG = 1.5
_GENERACION = [0]


def _memo(memo, llave, calcular):
    """El resultado de `calcular()` guardado `MEMO_SEG` en `memo`, el diccionario de UN permiso (un mensaje, una
    petición, un bloque `autorizar`), por `llave` (cuenta, función, canal): los dos o tres usos de la plataforma de un
    mismo mensaje (respuesta, embeddings, herramientas) verifican una sola vez y nada pasa de un permiso a otro.
    Sin `memo`, calcula siempre; `olvidar` (un cambio del administrador) lo descarta. Revisión 2026-12-08 (ronda 5)."""
    import time
    if memo is None:
        return calcular()
    ahora = time.monotonic()
    guardado = memo.get(llave)
    if guardado is not None and guardado[0] > ahora and guardado[1] == _GENERACION[0]:
        return guardado[2]
    resultado = calcular()
    memo[llave] = (ahora + MEMO_SEG, _GENERACION[0], resultado)
    return resultado


def recordar_sin_corte(perfil_id):
    """`topes_ia.claves_o_corte` acaba de comprobar lo mismo que `causa_del_cliente(perfil_id)` para el uso general
    (`claves_defecto.puede_usar_plataforma`: cuenta válida, no apagada y bajo su tope por defecto o de prueba; y
    `evaluar_topes` del agente, que incluye los topes de su cuenta y los globales) y dejó entrar una clave de la
    plataforma: si el permiso del contexto es de esa cuenta (el del mensaje), su verificación queda guardada
    `MEMO_SEG` sin repetir esas consultas."""
    import time
    from agents_ai.providers import autorizacion
    permiso = autorizacion.permiso_actual()
    memo = getattr(getattr(permiso, 'verificar', None), 'memo', None)
    if perfil_id and memo is not None and permiso.perfil_id == perfil_id and permiso.canal in CANALES_DEL_CLIENTE:
        memo[('cliente', perfil_id, cd.GENERAL, False)] = (time.monotonic() + MEMO_SEG, _GENERACION[0], None)


def _topes_globales(funcion=cd.GENERAL):
    """None si los topes globales de la plataforma (diario y mensual) no cortan; si no, su `Estado`."""
    from crm import topes_ia
    corte = topes_ia.evaluar_topes()
    return estado_de_corte(corte, funcion) if corte.cortar else None


PARAMETRO_EMBEDDINGS = 'ia_embeddings_diarios_por_cuenta'
EMBEDDINGS_DIARIOS_SUGERIDOS = 2000
ORIGEN_EMBEDDINGS = 'embeddings'
TEXTO_EMBEDDINGS_DUENO = ('Tus asistentes no pudieron usar su conocimiento con la IA de la plataforma (buscar o guardar '
                          'en él): {motivo} Mientras tanto responden sin ese contexto o no se guarda lo nuevo. Avisa al '
                          'administrador de la plataforma.')
TEXTO_EMBEDDINGS_ADMIN = ('Se cortó el uso del conocimiento (embeddings de la plataforma) de {cliente}: {motivo} Sus '
                          'asistentes responden sin ese contexto o no se guarda lo nuevo hasta que se arregle.')


def causa_de_embeddings(perfil_id, ahora=None, memo=None):
    """None si la cuenta `perfil_id` puede usar ahora los embeddings de la plataforma (buscar o guardar en su
    conocimiento); si no, el `Estado` que lo corta. Revisión 2026-12-08 (ronda 5): los embeddings los usan también los
    clientes con clave de chat propia, así que NO los cortan el tope de prueba, el por defecto ni el diario de las
    cuentas por aprobar; solo la cuenta (no válida o con la IA apagada por el administrador), los topes globales de la
    plataforma y su presupuesto propio y barato: `ia_embeddings_diarios_por_cuenta` usos al día por cuenta (sin fila,
    `EMBEDDINGS_DIARIOS_SUGERIDOS`; 0 = sin tope), con `incr` atómico en el estado compartido. Si corta, avisa
    (`avisar_corte_de_embeddings`)."""
    estado_ = _memo(memo, ('embeddings', perfil_id),
                    lambda: causa_de_la_cuenta(perfil_id, cd.GENERAL) or _topes_globales(cd.GENERAL))
    if estado_ is None:
        estado_ = _presupuesto_de_embeddings(perfil_id, ahora)
    if estado_ is not None:
        avisar_corte_de_embeddings(perfil_id, estado_, ahora)
    return estado_


PARAMETRO_INDEXACION = 'ia_fragmentos_indexacion_diarios_por_cuenta'
FRAGMENTOS_INDEXACION_SUGERIDOS = 20_000
ORIGEN_INDEXACION = 'indexacion'
TTL_FRAGMENTO_VISTO_SEG = 30 * 86400
PARAMETRO_REINDEXACION = 'ia_fragmentos_reindexacion_diarios_por_cuenta'
VECES_REINDEXACION = 5
REINDEXACION_SIN_TOPE_DE_NUEVOS = 100_000


def causa_de_indexacion(perfil_id, huellas, ahora=None, memo=None, marcar=True, caracteres=0):
    """None si la cuenta `perfil_id` puede GUARDAR ahora en su conocimiento los fragmentos de `huellas` (una huella por
    fragmento, `autorizacion.exigir_indexacion`) con los embeddings de la plataforma; si no, el `Estado` que lo corta.
    Indexar cuenta fragmentos, no usos: un solo uso puede embeber un documento entero.

    - Lo mismo que buscar (`causa_de_embeddings` sin su presupuesto de usos): cuenta válida y no apagada, topes globales.
    - Una cuenta por aprobar: su tope de prueba SÍ limita indexar (`claves_defecto.motivo_tope`); buscar, no.
    - Presupuesto diario por cuenta: `ia_fragmentos_indexacion_diarios_por_cuenta` fragmentos (sin fila,
      `FRAGMENTOS_INDEXACION_SUGERIDOS`; 0 = sin tope), con `incr` atómico en el estado compartido. Revisión 2026-12-08
      (lote 2): solo cuentan los fragmentos NUEVOS de la cuenta (una marca `add` por huella que dura
      `TTL_FRAGMENTO_VISTO_SEG`): volver a armar el índice con lo mismo no gasta el presupuesto. Si no alcanza, se
      devuelve lo reservado y se quitan las marcas. Un lote con más fragmentos nuevos que el tope sale con
      `detalle='lote'` (reintentar no sirve); si no, `detalle='dia'`. Los fragmentos ya vistos también se vuelven a
      embeber al reconstruir el índice: tienen su propio tope diario (`_reservar_fragmentos`, lote 2, ronda 2), y en una
      cuenta por aprobar todo cuenta como nuevo.
    Si corta, avisa (`avisar_corte_de_embeddings`, con su texto de indexación)."""
    from crm import topes_ia
    from whatsapp import estado_compartido
    momento = ahora or topes_ia.datetime.now()
    estado_ = _memo(memo, ('embeddings', perfil_id),
                    lambda: causa_de_la_cuenta(perfil_id, cd.GENERAL) or _topes_globales(cd.GENERAL))
    if estado_ is None:
        try:
            aprobada = cd.aprobada(perfil_id)
            if not aprobada:
                motivo = cd.motivo_tope(perfil_id, ahora=ahora)
                if motivo is not None:
                    origen, periodo = motivo
                    estado_ = Estado(TOPE_CLIENTE, cd.GENERAL, periodo,
                                     None if periodo == 'sin_ia' else _reinicio(periodo, ahora), origen)
            tope, tope_vistos = topes_de_indexacion()
            contador = 'nuevos'
            if not marcar:
                tope, tope_vistos, contador = _parametro_entero(PARAMETRO_MEMORIA, MEMORIA_DIARIA_SUGERIDA), 0, 'memoria'
            elif not aprobada:
                por_aprobar = _parametro_entero(PARAMETRO_POR_APROBAR, FRAGMENTOS_POR_APROBAR_SUGERIDOS)
                if por_aprobar:
                    tope = min(tope, por_aprobar) if tope else por_aprobar
            tokens = max(1, int(caracteres or 0) // CARACTERES_POR_TOKEN)
            if estado_ is None and not aprobada:
                estado_ = _cabe_en_la_prueba(perfil_id, tokens, ahora)
            if estado_ is None and (tope or tope_vistos or not aprobada):
                if not _redis_ok():
                    logger.error('IA disponible: sin Redis no se puede contar la indexación de la cuenta %s; no se '
                                 'indexa', perfil_id)
                    estado_ = Estado(LECTURA, cd.GENERAL, 'redis', None, ORIGEN_INDEXACION)
                else:
                    reserva = None if aprobada else _reservar_techo_por_aprobar(tokens, momento, estado_compartido)
                    if isinstance(reserva, Estado):
                        estado_ = reserva
                    else:
                        estado_ = _reservar_fragmentos(perfil_id, huellas, tope, tope_vistos, aprobada, momento,
                                                       estado_compartido, marcar, contador)
                        if estado_ is not None:
                            _devolver_techo(reserva, estado_compartido)
                        else:
                            _RESERVA_TECHO.set(reserva)
        except Exception:
            logger.exception('IA disponible: no se pudo comprobar la indexación de la cuenta %s', perfil_id)
            estado_ = Estado(LECTURA, cd.GENERAL)
    if estado_ is not None and not marcar:
        estado_ = replace(estado_, origen=ORIGEN_MEMORIA, detalle=estado_.detalle or estado_.causa)
        _registrar_corte_de_memoria(perfil_id, estado_, ahora)
    elif estado_ is not None:
        avisar_corte_de_embeddings(perfil_id, estado_, ahora, indexar=True)
        _recordar_corte_de_indexacion(perfil_id, estado_)
    return estado_


ORIGEN_MEMORIA = 'memoria'
TEXTO_MEMORIA = ('La memoria de conversación de tus asistentes llegó a su límite de hoy con la IA de la plataforma: no '
                 'guarda más intercambios hasta mañana; tus asistentes siguen respondiendo.')


def _registrar_corte_de_memoria(perfil_id, estado_, ahora=None):
    """Un corte de la memoria de conversación (Revisión 2026-12-08, lote 4): sin aviso diario al dueño; queda en el
    registro y cuenta una vez por cuenta y día para el cuadro del panel del Administrador (`cuentas_sin_memoria_hoy`).
    Nunca lanza."""
    from crm import topes_ia
    momento = ahora or topes_ia.datetime.now()
    logger.warning('IA disponible: se cortó la memoria de conversación de la cuenta %s (%s)', perfil_id,
                   getattr(estado_, 'detalle', ''))
    try:
        if not perfil_id:
            return
        from whatsapp import estado_compartido
        ttl = topes_ia.segundos_hasta_fin('dia', momento)
        if estado_compartido.add(f'ia_memoria:corte:{int(perfil_id)}:{momento:%Y%m%d}', 1, ttl=ttl):
            estado_compartido.incr(f'ia_memoria:cortes:{momento:%Y%m%d}', ttl=ttl)
    except Exception:
        logger.exception('IA disponible: no se pudo registrar el corte de memoria de la cuenta %s', perfil_id)


def cuentas_sin_memoria_hoy(ahora=None):
    """Cuántas cuentas se quedaron hoy sin memoria de conversación por un tope: el cuadro del panel. 0 si no se puede
    leer."""
    from crm import topes_ia
    momento = ahora or topes_ia.datetime.now()
    try:
        from whatsapp import estado_compartido
        return int(estado_compartido.incr(f'ia_memoria:cortes:{momento:%Y%m%d}', ttl=2 * 86400, cantidad=0) or 0)
    except Exception:
        logger.exception('IA disponible: no se pudo leer los cortes de memoria de hoy')
        return 0


def topes_de_indexacion():
    """(tope de fragmentos nuevos, tope de ya vistos) por día y cuenta. Revisión 2026-12-08 (lote 3): un 0 en el de
    nuevos sigue significando «sin tope» (no recomendado; lo dice su etiqueta en Parámetros y límites), pero ya no deja
    sin tope por arrastre al de ya vistos: sin fila, este vale `VECES_REINDEXACION` × el de nuevos o, si el de nuevos es
    0, `REINDEXACION_SIN_TOPE_DE_NUEVOS`. Con su propia fila vale lo guardado (0 = sin tope)."""
    tope = _parametro_entero(PARAMETRO_INDEXACION, FRAGMENTOS_INDEXACION_SUGERIDOS)
    sugerido = tope * VECES_REINDEXACION if tope else REINDEXACION_SIN_TOPE_DE_NUEVOS
    return tope, _parametro_entero(PARAMETRO_REINDEXACION, sugerido)


ETIQUETA_INDEXACION = ('Fragmentos nuevos que cada cuenta puede indexar al día con la IA de la plataforma (0 = sin '
                       'tope de indexación: no recomendado)')
ETIQUETA_REINDEXACION = ('Fragmentos ya indexados que cada cuenta puede volver a indexar al día con la IA de la '
                         'plataforma (0 = sin tope de indexación: no recomendado)')
ETIQUETA_POR_APROBAR = ('Fragmentos que cada cuenta por aprobar puede indexar al día con la IA de la plataforma (0 = '
                        'sin tope de indexación: no recomendado)')
ETIQUETA_TECHO_POR_APROBAR = ('Tokens de indexación al día de todas las cuentas por aprobar juntas con la IA de la '
                              'plataforma, aparte de la búsqueda (0 = sin techo: no recomendado)')
ETIQUETA_MEMORIA = ('Intercambios que la memoria de conversaciones de cada cuenta puede guardar al día con la IA de la '
                    'plataforma (0 = sin tope: no recomendado)')
ETIQUETA_BUSQUEDAS_POR_APROBAR = ('Búsquedas en el conocimiento que cada cuenta por aprobar puede hacer al día con la '
                                  'IA de la plataforma (0 = sin tope: no recomendado)')
ETIQUETA_TECHO_BUSQUEDA_POR_APROBAR = ('Tokens de búsqueda al día de todas las cuentas por aprobar juntas con la IA de '
                                       'la plataforma, aparte de la indexación (0 = sin techo: no recomendado)')
DESCRIPCION_INDEXACION = ('Lo crea el script de aplicación (crm/ia_disponible.py). Con 0 no hay tope de indexación: no '
                          'recomendado. Un 0 aquí no deja sin tope la fila de los ya indexados.')


def crear_parametros_de_indexacion():
    """Crea, si faltan, las filas de los topes de indexación en Parámetros y límites (nuevos, ya vistos y, desde la
    ronda 3 del lote 3, por aprobar, techo conjunto de las cuentas por aprobar y memoria), con sus valores de siempre y
    la etiqueta que explica el 0. Las que ya existen no se tocan. Lo llama el script de aplicación del lote 3."""
    from seguridad.models import ParametroSistema
    filas = []
    for clave, etiqueta, valor in ((PARAMETRO_INDEXACION, ETIQUETA_INDEXACION, FRAGMENTOS_INDEXACION_SUGERIDOS),
                                   (PARAMETRO_REINDEXACION, ETIQUETA_REINDEXACION,
                                    FRAGMENTOS_INDEXACION_SUGERIDOS * VECES_REINDEXACION),
                                   (PARAMETRO_POR_APROBAR, ETIQUETA_POR_APROBAR, FRAGMENTOS_POR_APROBAR_SUGERIDOS),
                                   (PARAMETRO_TECHO_POR_APROBAR, ETIQUETA_TECHO_POR_APROBAR, TECHO_POR_APROBAR_SUGERIDO),
                                   (PARAMETRO_MEMORIA, ETIQUETA_MEMORIA, MEMORIA_DIARIA_SUGERIDA),
                                   (PARAMETRO_BUSQUEDAS_POR_APROBAR, ETIQUETA_BUSQUEDAS_POR_APROBAR,
                                    BUSQUEDAS_POR_APROBAR_SUGERIDAS),
                                   (PARAMETRO_TECHO_BUSQUEDA_POR_APROBAR, ETIQUETA_TECHO_BUSQUEDA_POR_APROBAR,
                                    TECHO_BUSQUEDA_POR_APROBAR_SUGERIDO)):
        fila, _creada = ParametroSistema.objects.get_or_create(clave=clave, defaults={
            'etiqueta': etiqueta, 'descripcion': DESCRIPCION_INDEXACION, 'grupo': 'limites', 'tipo': 'entero',
            'editable': True, 'status': True, 'valor': str(valor), 'valor_default': str(valor)})
        filas.append(fila)
    return filas


def _recordar_corte_de_indexacion(perfil_id, estado_):
    """Deja `texto_de_indexacion(estado_)` 10 minutos en el estado compartido: la pantalla de Entrenamiento IA lo muestra
    en lugar del error genérico cuando no pudo armar el índice."""
    try:
        if perfil_id:
            from whatsapp import estado_compartido
            estado_compartido.set(f'ia_indexacion:corte:{int(perfil_id)}', texto_de_indexacion(estado_), ttl=600)
    except Exception:
        logger.exception('IA disponible: no se pudo recordar el corte de indexación de la cuenta %s', perfil_id)


def ultimo_corte_de_indexacion(perfil_id):
    """El texto del último corte de indexación de la cuenta (10 minutos), o ''. Revisión 2026-12-08 (lote 3, ronda 2):
    vive en el estado compartido (Redis, con la caché local de respaldo), así lo ve cualquier worker."""
    try:
        from whatsapp import estado_compartido
        return (estado_compartido.get(f'ia_indexacion:corte:{int(perfil_id)}') or '') if perfil_id else ''
    except Exception:
        return ''


TEXTO_INDEXACION_DIA = ('Se llegó al límite diario de indexación de la IA de la plataforma: reintenta mañana o pide más '
                        'al administrador de la plataforma.')
TEXTO_INDEXACION_LOTE = ('El documento tiene {nuevos} fragmentos para embeber y el límite diario de indexación es '
                         '{tope}: reintentar no sirve, pide al administrador de la plataforma que suba el límite.')
TEXTO_INDEXACION_REDIS = ('No se pudo comprobar el límite de indexación de la IA de la plataforma en este momento: '
                          'reintenta en unos minutos.')
TEXTO_INDEXACION_TECHO = ('Las cuentas nuevas llegaron hoy a su límite conjunto de indexación con la IA de la '
                          'plataforma: reintenta mañana o pide al administrador de la plataforma que apruebe tu cuenta.')
TEXTO_INDEXACION_PRUEBA = ('Tu cuenta todavía no está aprobada y llegó a su límite de prueba de la IA de la plataforma: '
                           'pide al administrador de la plataforma que la apruebe.')


def texto_de_indexacion(estado_):
    """El texto propio de un corte al guardar en el conocimiento (indexar), para el error de la indexación y la pantalla
    de Entrenamiento IA: límite del día (reintenta mañana), documento más grande que el límite (pide al administrador),
    sin Redis (reintenta en unos minutos) o tope de prueba (pide que aprueben la cuenta)."""
    if estado_ is None or estado_.ok:
        return ''
    if estado_.origen == ORIGEN_MEMORIA:
        return TEXTO_MEMORIA
    if estado_.origen == ORIGEN_INDEXACION:
        if estado_.detalle == 'lote':
            return TEXTO_INDEXACION_LOTE.format(nuevos=_cifra(estado_.nuevos), tope=_cifra(estado_.tope))
        if estado_.detalle == 'redis':
            return TEXTO_INDEXACION_REDIS
        if estado_.detalle == 'techo':
            return TEXTO_INDEXACION_TECHO
        return TEXTO_INDEXACION_DIA
    if estado_.origen == cd.PRUEBA:
        return TEXTO_INDEXACION_PRUEBA
    return texto(estado_)


PARAMETRO_POR_APROBAR = 'ia_fragmentos_indexacion_diarios_por_aprobar'
FRAGMENTOS_POR_APROBAR_SUGERIDOS = 200
PARAMETRO_TECHO_POR_APROBAR = 'ia_tokens_embeddings_diarios_por_aprobar'
TECHO_POR_APROBAR_SUGERIDO = 500_000
PARAMETRO_MEMORIA = 'ia_intercambios_memoria_diarios_por_cuenta'
MEMORIA_DIARIA_SUGERIDA = 50_000
TOKENS_POR_BUSQUEDA_ESTIMADOS = 50
PARAMETRO_BUSQUEDAS_POR_APROBAR = 'ia_busquedas_diarias_por_aprobar'
BUSQUEDAS_POR_APROBAR_SUGERIDAS = 200
PARAMETRO_TECHO_BUSQUEDA_POR_APROBAR = 'ia_tokens_busqueda_diarios_por_aprobar'
TECHO_BUSQUEDA_POR_APROBAR_SUGERIDO = 250_000
_RESERVA_BUSQUEDA = contextvars.ContextVar('ia_reserva_busqueda_por_aprobar', default=None)


def causa_de_busqueda(perfil_id, caracteres=0, ahora=None):
    """Antes de embeber UNA búsqueda (`embed_query`) con la plataforma. Revisión 2026-12-08 (lote 4): una cuenta
    aprobada no tiene nada más que comprobar aquí (su presupuesto de usos ya lo cuenta `causa_de_embeddings`). Una
    cuenta por aprobar:

    - tiene su propio tope de búsquedas al día (`ia_busquedas_diarias_por_aprobar`; sin fila,
      `BUSQUEDAS_POR_APROBAR_SUGERIDAS`; 0 = sin tope);
    - reserva `max(TOKENS_POR_BUSQUEDA_ESTIMADOS, caracteres // CARACTERES_POR_TOKEN)` tokens en la parte de BÚSQUEDA
      del techo conjunto de las cuentas por aprobar (`ia_tokens_busqueda_diarios_por_aprobar`; sin fila,
      `TECHO_BUSQUEDA_POR_APROBAR_SUGERIDO`; 0 = sin techo), aparte del de indexación: agotar uno no corta el otro. La
      reserva se devuelve si el proveedor falla (`ajustar_reserva_de_busqueda`).
    Sin Redis, los contadores siguen en la caché local (la búsqueda no falla cerrado). None si puede buscar."""
    from crm import topes_ia
    from whatsapp import estado_compartido
    _RESERVA_BUSQUEDA.set(None)
    if not perfil_id:
        return None
    momento = ahora or topes_ia.datetime.now()
    try:
        if cd.aprobada(perfil_id):
            return None
        limite = _parametro_entero(PARAMETRO_BUSQUEDAS_POR_APROBAR, BUSQUEDAS_POR_APROBAR_SUGERIDAS)
        llave_cuenta = f'ia_busquedas_por_aprobar:{int(perfil_id)}:{momento:%Y%m%d}'
        if limite and estado_compartido.incr(llave_cuenta, ttl=2 * 86400) > limite:
            estado_compartido.incr(llave_cuenta, ttl=2 * 86400, cantidad=-1)
            return Estado(TOPE_CLIENTE, cd.GENERAL, 'dia', _reinicio('dia', momento), ORIGEN_EMBEDDINGS)
        tokens = max(TOKENS_POR_BUSQUEDA_ESTIMADOS, int(caracteres or 0) // CARACTERES_POR_TOKEN)
        techo = _parametro_entero(PARAMETRO_TECHO_BUSQUEDA_POR_APROBAR, TECHO_BUSQUEDA_POR_APROBAR_SUGERIDO)
        if techo:
            llave = f'ia_busqueda_por_aprobar:{momento:%Y%m%d}'
            if estado_compartido.incr(llave, ttl=2 * 86400, cantidad=tokens) > techo:
                estado_compartido.incr(llave, ttl=2 * 86400, cantidad=-tokens)
                if limite:
                    estado_compartido.incr(llave_cuenta, ttl=2 * 86400, cantidad=-1)
                logger.warning('IA disponible: las cuentas por aprobar llegaron a su techo diario de búsqueda (%s)',
                               techo)
                return Estado(TOPE_CLIENTE, cd.GENERAL, 'techo', _reinicio('dia', momento), ORIGEN_EMBEDDINGS,
                              nuevos=tokens, tope=techo)
            _RESERVA_BUSQUEDA.set({'llave': llave, 'tokens': tokens})
    except Exception:
        logger.exception('IA disponible: no se pudo comprobar la búsqueda de la cuenta %s', perfil_id)
        return Estado(LECTURA, cd.GENERAL)
    return None


def ajustar_reserva_de_busqueda(tokens_reales):
    """Después de embeber una búsqueda (0 si el proveedor falló), corrige la reserva del techo de búsqueda de las
    cuentas por aprobar que dejó `causa_de_busqueda` en este contexto, y la cierra. Nunca lanza."""
    reserva = _RESERVA_BUSQUEDA.get()
    if not reserva:
        return
    _RESERVA_BUSQUEDA.set(None)
    try:
        from whatsapp import estado_compartido
        diferencia = int(tokens_reales or 0) - reserva['tokens']
        if diferencia:
            estado_compartido.incr(reserva['llave'], ttl=2 * 86400, cantidad=diferencia)
    except Exception:
        logger.exception('IA disponible: no se pudo ajustar el techo de búsqueda de las cuentas por aprobar')
_RESERVA_TECHO = contextvars.ContextVar('ia_reserva_techo_por_aprobar', default=None)


def _cabe_en_la_prueba(perfil_id, tokens, ahora=None):
    """Una cuenta por aprobar no manda al proveedor un lote cuyos tokens estimados pasan lo que le queda de su tope de
    prueba del mes (Revisión 2026-12-08, lote 3, ronda 3). None si cabe."""
    tope = cd.tope_prueba()
    if not tope:
        return None
    if cd.consumo_plataforma_del_mes(perfil_id, ahora) + tokens <= tope:
        return None
    return Estado(TOPE_CLIENTE, cd.GENERAL, 'mes', _reinicio('mes', ahora), cd.PRUEBA)


def _reservar_techo_por_aprobar(tokens, momento, estado_compartido):
    """Reserva `tokens` en la parte de INDEXACIÓN del techo diario de embeddings de todas las cuentas por aprobar juntas
    (`ia_tokens_embeddings_diarios_por_aprobar`; sin fila, `TECHO_POR_APROBAR_SUGERIDO`; 0 = sin techo; desde el lote 4
    la búsqueda tiene su propio techo, `causa_de_busqueda`), con `incr`
    atómico ANTES de llamar al proveedor. Devuelve la reserva ({'llave', 'tokens'}), None sin techo o el `Estado` del
    corte (se devuelve lo reservado). Revisión 2026-12-08 (lote 3, ronda 3)."""
    techo = _parametro_entero(PARAMETRO_TECHO_POR_APROBAR, TECHO_POR_APROBAR_SUGERIDO)
    if not techo:
        return None
    llave = f'ia_embeddings_por_aprobar:{momento:%Y%m%d}'
    if estado_compartido.incr(llave, ttl=2 * 86400, cantidad=tokens) > techo:
        estado_compartido.incr(llave, ttl=2 * 86400, cantidad=-tokens)
        logger.warning('IA disponible: las cuentas por aprobar llegaron a su techo diario de embeddings (%s tokens)',
                       techo)
        return Estado(TOPE_CLIENTE, cd.GENERAL, 'techo', _reinicio('dia', momento), ORIGEN_INDEXACION, nuevos=tokens,
                      tope=techo)
    return {'llave': llave, 'tokens': tokens}


def _devolver_techo(reserva, estado_compartido):
    if reserva:
        estado_compartido.incr(reserva['llave'], ttl=2 * 86400, cantidad=-reserva['tokens'])


def ajustar_reserva_de_embeddings(tokens_reales):
    """Después de llamar al proveedor (o si falló: 0), corrige la reserva del techo de las cuentas por aprobar que dejó
    `causa_de_indexacion` en este contexto con lo real, y la cierra. Nunca lanza."""
    reserva = _RESERVA_TECHO.get()
    if not reserva:
        return
    _RESERVA_TECHO.set(None)
    try:
        from whatsapp import estado_compartido
        diferencia = int(tokens_reales or 0) - reserva['tokens']
        if diferencia:
            estado_compartido.incr(reserva['llave'], ttl=2 * 86400, cantidad=diferencia)
    except Exception:
        logger.exception('IA disponible: no se pudo ajustar el techo de embeddings de las cuentas por aprobar')


def _marcar_vistos(estado_compartido, marca, huellas):
    """Las huellas que todavía no tenían marca (y quedan marcadas `TTL_FRAGMENTO_VISTO_SEG`): todas las marcas de un lote
    en UN pipeline de Redis (SET NX EX), no una ida y vuelta por fragmento. Sin Redis, en la caché local."""
    try:
        conexion = estado_compartido._conexion()
        tubo = conexion.pipeline(transaction=False)
        for huella in huellas:
            tubo.set(estado_compartido.PREFIJO + marca + huella, '1', ex=TTL_FRAGMENTO_VISTO_SEG, nx=True)
        return [huella for huella, creada in zip(huellas, tubo.execute()) if creada]
    except Exception as ex:
        estado_compartido._fallo(ex)
        return [huella for huella in huellas if estado_compartido.add(marca + huella, 1, ttl=TTL_FRAGMENTO_VISTO_SEG)]


def _reservar_fragmentos(perfil_id, huellas, tope, tope_vistos, aprobada, momento, estado_compartido, marcar=True,
                         contador='nuevos'):
    """Reserva los fragmentos de un lote con `incr` atómico en dos contadores diarios por cuenta (Revisión 2026-12-08,
    lote 2, ronda 2): los NUEVOS (sin marca de 30 días) contra `tope` y los ya vistos, que también se vuelven a mandar al
    proveedor al reconstruir un índice, contra `tope_vistos` (`ia_fragmentos_reindexacion_diarios_por_cuenta`; sin
    fila, `VECES_REINDEXACION` × `tope`). Una cuenta por aprobar cuenta todo como nuevo, y la memoria de conversaciones
    (`marcar=False`, lote 3, ronda 2) también, sin dejar marcas. 0 = sin tope. Si alguno no
    alcanza, se devuelve lo reservado en los dos y se quitan las marcas nuevas; `detalle='lote'` si el lote solo ya
    pasa su tope (reintentar no sirve), si no `'dia'`."""
    marca = f'ia_indexacion:visto:{int(perfil_id)}:'
    unicas = list(dict.fromkeys(huellas))
    nuevas = _marcar_vistos(estado_compartido, marca, unicas) if marcar else []
    if aprobada and marcar:
        cuentas = {contador: (len(nuevas), tope), 'vistos': (len(unicas) - len(nuevas), tope_vistos)}
    else:
        cuentas = {contador: (len(unicas), tope), 'vistos': (0, tope_vistos)}
    hechas, corte = [], None
    for nombre, (cantidad, limite) in cuentas.items():
        if not cantidad or not limite:
            continue
        llave = f'ia_indexacion:{nombre}:{int(perfil_id)}:{momento:%Y%m%d}'
        hechas.append((llave, cantidad))
        if estado_compartido.incr(llave, ttl=2 * 86400, cantidad=cantidad) > limite:
            corte = (cantidad, limite)
            break
    if corte is None:
        return None
    for llave, cantidad in hechas:
        estado_compartido.incr(llave, ttl=2 * 86400, cantidad=-cantidad)
    if nuevas:
        estado_compartido.delete_many([marca + h for h in nuevas])
    cantidad, limite = corte
    return Estado(TOPE_CLIENTE, cd.GENERAL, 'lote' if cantidad > limite else 'dia', _reinicio('dia', momento),
                  ORIGEN_INDEXACION, nuevos=cantidad, tope=limite)


def _presupuesto_de_embeddings(perfil_id, ahora=None):
    from crm import topes_ia
    from whatsapp import estado_compartido
    momento = ahora or topes_ia.datetime.now()
    try:
        tope = _parametro_entero(PARAMETRO_EMBEDDINGS, EMBEDDINGS_DIARIOS_SUGERIDOS)
        if not tope:
            return None
        usados = estado_compartido.incr(f'ia_embeddings:{int(perfil_id)}:{momento:%Y%m%d}', ttl=2 * 86400)
    except Exception:
        logger.exception('IA disponible: no se pudo contar el uso de embeddings de la cuenta %s', perfil_id)
        return Estado(LECTURA, cd.GENERAL)
    if usados > tope:
        return Estado(TOPE_CLIENTE, cd.GENERAL, 'dia', _reinicio('dia', momento), ORIGEN_EMBEDDINGS)
    return None


TEXTO_INDEXACION_ADMIN = ('No se pudo guardar un documento en el conocimiento de {cliente}: {motivo} Los límites son '
                          '«ia_fragmentos_indexacion_diarios_por_cuenta» (fragmentos nuevos) e '
                          f'«ia_fragmentos_reindexacion_diarios_por_cuenta» (ya vistos) en {RUTA_LIMITES}.')


def avisar_corte_de_embeddings(perfil_id, estado_, ahora=None, indexar=False):
    """Un corte de los embeddings de la plataforma queda en el registro y se avisa al dueño de la cuenta y al
    administrador una vez al día por cuenta y tipo (buscar o guardar; marca con `add` atómico en el estado compartido).
    Guardar (indexar) tiene su propio texto (Revisión 2026-12-08, lote 2): límite del día (se puede reintentar
    mañana) o un documento más grande que el límite (reintentar no sirve). Nunca lanza."""
    from crm import topes_ia
    momento = ahora or topes_ia.datetime.now()
    logger.warning('IA disponible: se cortaron los embeddings de la plataforma de la cuenta %s (%s, %s)', perfil_id,
                   getattr(estado_, 'causa', estado_), getattr(estado_, 'origen', ''))
    try:
        if not perfil_id:
            return
        from whatsapp import estado_compartido
        indexar = indexar or estado_.origen == ORIGEN_INDEXACION
        tipo = f'indexar_{estado_.detalle or estado_.causa}' if indexar else 'buscar'
        if not estado_compartido.add(f'ia_embeddings:aviso:{int(perfil_id)}:{tipo}:{momento:%Y%m%d}', 1,
                                     ttl=topes_ia.segundos_hasta_fin('dia', momento)):
            return
        from django.utils.html import escape
        from crm.models import PerfilNegocioIA
        perfil = PerfilNegocioIA.objects.select_related('usuario').filter(pk=int(perfil_id)).first()
        if perfil is None:
            return
        ttl, periodo = topes_ia.segundos_hasta_fin('dia', momento), f'{momento:%Y%m%d}'
        codigo, cliente = f'ia_embeddings_{tipo}_{int(perfil_id)}', escape(cd.nombre_cliente(perfil))
        if indexar:
            cuerpo = f'No se pudo guardar un documento en el conocimiento de tus asistentes: {texto_de_indexacion(estado_)}'
            topes_ia._avisar_duenio(perfil.usuario, codigo, periodo, ttl,
                                    'No se pudo guardar un documento en el conocimiento', cuerpo, '/panel/')
            topes_ia._avisar_admin(codigo, periodo, ttl, 'Un cliente llegó al límite de indexación',
                                   TEXTO_INDEXACION_ADMIN.format(cliente=cliente, motivo=cuerpo.split(': ', 1)[1]),
                                   URL_LIMITES)
            return
        if estado_.origen == ORIGEN_EMBEDDINGS:
            motivo = 'llegó a su límite diario de búsquedas en el conocimiento.'
        else:
            motivo = texto(estado_)
        topes_ia._avisar_duenio(perfil.usuario, codigo, periodo, ttl,
                                'Tus asistentes no pudieron usar su conocimiento',
                                TEXTO_EMBEDDINGS_DUENO.format(motivo=motivo), '/panel/')
        topes_ia._avisar_admin(codigo, periodo, ttl, 'Se cortó el uso del conocimiento de un cliente',
                               TEXTO_EMBEDDINGS_ADMIN.format(cliente=cliente, motivo=motivo), URL_LIMITES)
    except Exception:
        logger.exception('IA disponible: no se pudo avisar el corte de embeddings de la cuenta %s', perfil_id)


def _cifra(numero):
    return f'{int(numero or 0):,}'.replace(',', '.')


CANAL_SIN_CUENTA = 'sin_cuenta'
PARAMETRO_SIN_CUENTA = 'ia_tope_diario_sin_cuenta'
TOPE_SIN_CUENTA_SUGERIDO = 200_000
TEXTO_SIN_CUENTA_AGOTADO = 'Los agentes sin cuenta llegaron a su presupuesto diario de IA de la plataforma.'
TEXTO_SIN_CUENTA_REDIS = 'No se pudo reservar el presupuesto de los agentes sin cuenta (estado compartido caído).'


def _causa_sin_cuenta(reserva, funcion, memo=None):
    """Un agente sin cuenta solo usa la plataforma con la reserva abierta de su presupuesto «sin cuenta» y bajo los
    topes globales."""
    if not _reserva_vale(reserva, None, CANAL_SIN_CUENTA):
        return Estado(SIN_CUENTA, funcion)
    return _memo(memo, ('sin_cuenta', funcion), lambda: _topes_globales(funcion))


def autorizar(perfil_id, funcion=cd.GENERAL, canal=CANAL_MENSAJES, reserva=None):
    """Permiso para usar una clave de la plataforma en nombre del cliente `perfil_id` mientras dura el bloque `with`.
    No consulta nada al entrar: la verificación corre en `agents_ai.providers.autorizacion.exigir_clave`, solo si la
    clave que se va a usar es de la plataforma y en cada uso (`causa_del_cliente`, guardado `MEMO_SEG` en este
    permiso). En el chat web y el chat de prueba exige además la `reserva` abierta de `reservar_canal` para ese cliente y canal. Los embeddings
    (buscar o guardar en el conocimiento) siguen `causa_de_embeddings`. Sin cuenta, solo con el canal `CANAL_SIN_CUENTA`
    y su reserva (`abrir_sin_cuenta`). Con una clave propia del cliente no cambia nada."""
    if funcion not in cd.FUNCIONES or canal not in CANALES_DEL_CLIENTE + CANALES_CON_PRESUPUESTO + (CANAL_SIN_CUENTA,):
        raise ValueError(f'Permiso de IA desconocido: {funcion} / {canal}')
    con_presupuesto = canal in CANALES_CON_PRESUPUESTO
    memo = {}

    def verificar(uso, huellas=(), caracteres=0):
        if not perfil_id:
            return (_causa_sin_cuenta(reserva, funcion, memo) if canal == CANAL_SIN_CUENTA
                    else Estado(SIN_CUENTA, funcion))
        if uso == 'consulta':
            return causa_de_la_cuenta(perfil_id, funcion)
        if uso == 'embeddings':
            return causa_de_embeddings(perfil_id, memo=memo)
        if uso in ('indexar', 'indexar_memoria'):
            return causa_de_indexacion(perfil_id, huellas, memo=memo, marcar=uso == 'indexar', caracteres=caracteres)
        if uso == 'buscar':
            return causa_de_busqueda(perfil_id, caracteres)
        if con_presupuesto and not _reserva_vale(reserva, perfil_id, canal):
            return Estado(TOPE_CLIENTE, funcion, 'dia')
        return _memo(memo, ('cliente', perfil_id, funcion, con_presupuesto),
                     lambda: causa_del_cliente(perfil_id, funcion, con_presupuesto=con_presupuesto))
    verificar.memo = memo
    return _permiso(perfil_id, funcion, canal, verificar)


def autorizar_administrador(usuario, request=None, funcion=cd.GENERAL):
    """Permiso para las pantallas del Administrador de la plataforma que prueban o usan una clave de la plataforma sin
    un cliente («Probar», la lista de modelos de una clave, la prueba de video, los especialistas de prueba). Solo se
    concede si `usuario` es Administrador de la plataforma (`es_admin`, también cuando entró «como» un cliente); si no,
    no hay permiso y la clave de la plataforma se corta."""
    import contextlib
    if funcion not in cd.FUNCIONES:
        raise ValueError(f'Función de IA desconocida: {funcion}')
    if not es_admin(usuario, request):
        logger.warning('IA disponible: %s pidió un permiso de administrador sin serlo', getattr(usuario, 'pk', None))
        return contextlib.nullcontext()
    return _permiso(None, funcion, CANAL_ADMINISTRADOR, lambda uso, huellas=(), caracteres=0: None)


def autorizar_sistema(motivo, funcion=cd.GENERAL, ahora=None):
    """Permiso para una tarea del sistema sin cliente (los scripts de prueba de una clave que corre el Administrador en
    el servidor). Solo los `MOTIVOS_SISTEMA`, como mucho `PERMISOS_SISTEMA_DIA` al día por motivo (contador atómico en
    el estado compartido) y nunca pasados los topes globales de la plataforma. Si no, no hay permiso."""
    import contextlib
    from crm import topes_ia
    from whatsapp import estado_compartido
    if motivo not in MOTIVOS_SISTEMA or funcion not in cd.FUNCIONES:
        raise ValueError(f'Permiso de sistema desconocido: {motivo} / {funcion}')
    momento = ahora or topes_ia.datetime.now()
    try:
        usados = estado_compartido.incr(f'ia_sistema:{motivo}:{momento:%Y%m%d}', ttl=2 * 86400)
    except Exception:
        logger.exception('IA disponible: no se pudo contar el permiso de sistema %s', motivo)
        return contextlib.nullcontext()
    if usados > PERMISOS_SISTEMA_DIA:
        logger.warning('IA disponible: el permiso de sistema %s pasó su límite diario (%s)', motivo, PERMISOS_SISTEMA_DIA)
        return contextlib.nullcontext()

    def verificar(uso, huellas=(), caracteres=0):
        corte = topes_ia.evaluar_topes()
        return estado_de_corte(corte, funcion) if corte.cortar else None
    return _permiso(None, funcion, CANAL_SISTEMA, verificar)


def en_hilo(funcion):
    """`funcion` envuelta para correr en un `threading.Thread` con el permiso de IA (y el resto del contexto) de quien
    la crea: un hilo nuevo no hereda los `ContextVar`."""
    contexto = contextvars.copy_context()
    return lambda *args, **kwargs: contexto.run(funcion, *args, **kwargs)


_RESERVAS_DE_LA_VISTA = contextvars.ContextVar('ia_reservas_de_la_vista', default=None)


def con_canal(vista):
    """Decorador de las vistas que usan la IA de la plataforma con `abrir_canal` (chat de prueba) o `permitir` (servicio
    web): corre la vista en una copia del contexto, así el permiso no sale de la vista, y al terminar, pase lo que pase
    (también con una excepción), cierra las reservas que `abrir_canal` o `abrir_sin_cuenta` dejaron abiertas con lo
    anotado (`anotar_uso`; 0 si nada: la devuelve). Las que la vista ya ajustó con lo real no cambian."""
    import functools

    @functools.wraps(vista)
    def envoltura(*args, **kwargs):
        abiertas = []

        def correr():
            _RESERVAS_DE_LA_VISTA.set(abiertas)
            return vista(*args, **kwargs)
        try:
            return contextvars.copy_context().run(correr)
        finally:
            for reserva in abiertas:
                ajustar_canal(reserva, reserva.get('usados', 0))
    return envoltura


def abrir_canal(agente, canal, visitante, clave, tokens=None):
    """Dentro de una vista con `con_canal`: si `clave` es de la plataforma, reserva el presupuesto del canal
    (`reservar_canal`) y deja el permiso del canal en el contexto hasta que termine la vista; ('', reserva). Si no
    alcanza, (texto, None). Con una clave propia, ('', None) y el permiso del canal sin reserva: solo sirve para los
    embeddings de la plataforma (buscar en el conocimiento), nunca para responder con su clave."""
    from agents_ai.providers import autorizacion
    abiertas = _RESERVAS_DE_LA_VISTA.get()
    if abiertas is None:
        raise RuntimeError('abrir_canal solo se usa dentro de una vista con ia_disponible.con_canal')
    reserva = None
    if usa_la_plataforma(clave):
        sin_ia, reserva = reservar_canal(agente, canal, visitante, tokens=tokens)
        if reserva is None:
            return sin_ia, None
        abiertas.append(reserva)
    with autorizar(agente.perfil_id, canal=canal, reserva=reserva) as permiso:
        pass
    autorizacion.fijar(permiso)
    return '', reserva


def permitir(perfil_id, funcion=cd.GENERAL, canal=CANAL_MENSAJES):
    """Dentro de una vista con `con_canal`: deja el permiso de cliente (`autorizar`) hasta que termine la vista, sin
    un bloque `with` que obligue a sangrar toda la vista."""
    from agents_ai.providers import autorizacion
    if _RESERVAS_DE_LA_VISTA.get() is None:
        raise RuntimeError('permitir solo se usa dentro de una vista con ia_disponible.con_canal')
    with autorizar(perfil_id, funcion, canal) as permiso:
        pass
    autorizacion.fijar(permiso)


def usa_claves_sin_cuenta(agente):
    """Si el agente (sin cuenta) tiene asignada una clave de la plataforma activa, directa o como respaldo."""
    from crm.topes_ia import _cadena, es_de_la_plataforma
    return any(es_de_la_plataforma(candidata) for clave in agente.apikey.filter(estado=True, status=True)
               for candidata in _cadena(clave))


def reservar_sin_cuenta(agente, ahora=None, tokens=None):
    """('', reserva) si los agentes sin cuenta todavía tienen presupuesto de hoy: `ia_tope_diario_sin_cuenta` tokens
    entre todos (sin fila, `TOPE_SIN_CUENTA_SUGERIDO`; 0 = no usan la plataforma). Reserva `tokens` (por defecto
    `reserva_estimada(agente)`) con `incr` atómico en el estado compartido y la devuelve si se pasa. Con Redis caído o
    cualquier error, falla cerrado: (motivo, None)."""
    from whatsapp import estado_compartido
    from crm import topes_ia
    momento = ahora or topes_ia.datetime.now()
    try:
        tope = _parametro_entero(PARAMETRO_SIN_CUENTA, TOPE_SIN_CUENTA_SUGERIDO)
        if not tope:
            return TEXTO_SIN_CUENTA_AGOTADO, None
        if not _redis_ok():
            logger.error('IA disponible: sin Redis, el agente sin cuenta %s no responde con la plataforma', agente.pk)
            return TEXTO_SIN_CUENTA_REDIS, None
        reservado = int(tokens) if tokens else reserva_estimada(agente)
        llave = f'ia_sin_cuenta:{momento:%Y%m%d}'
        if estado_compartido.incr(llave, ttl=2 * 86400, cantidad=reservado) > tope:
            estado_compartido.incr(llave, ttl=2 * 86400, cantidad=-reservado)
            logger.warning('IA disponible: los agentes sin cuenta llegaron a su presupuesto diario (agente %s)',
                           agente.pk)
            return TEXTO_SIN_CUENTA_AGOTADO, None
    except Exception:
        logger.exception('IA disponible: no se pudo reservar el presupuesto sin cuenta del agente %s', agente.pk)
        return TEXTO_SIN_CUENTA_REDIS, None
    return '', {'llaves': {'dia': llave}, 'reservado': reservado, 'canal': CANAL_SIN_CUENTA, 'perfil_id': None,
                'abierta': True}


def abrir_sin_cuenta(agente, *textos):
    """Dentro de una vista con `con_canal`, para un agente SIN cuenta que tiene asignada una clave de la plataforma:
    reserva su presupuesto «sin cuenta» (`reservar_sin_cuenta`) y deja hasta el final de la vista el permiso
    `CANAL_SIN_CUENTA` con esa reserva. ('', reserva); (motivo, None) si no alcanza o no se pudo reservar; ('', None) si
    el agente no usa claves de la plataforma. Lo consumido se anota con `anotar_uso` y se cobra al cerrar la vista."""
    from agents_ai.providers import autorizacion
    abiertas = _RESERVAS_DE_LA_VISTA.get()
    if abiertas is None:
        raise RuntimeError('abrir_sin_cuenta solo se usa dentro de una vista con ia_disponible.con_canal')
    try:
        usa = usa_claves_sin_cuenta(agente)
    except Exception:
        logger.exception('IA disponible: no se pudieron leer las claves del agente sin cuenta %s', agente.pk)
        return TEXTO_LECTURA, None
    if not usa:
        return '', None
    motivo, reserva = reservar_sin_cuenta(agente, tokens=reserva_estimada(agente, *textos))
    if reserva is None:
        return motivo, None
    abiertas.append(reserva)
    with autorizar(None, canal=CANAL_SIN_CUENTA, reserva=reserva) as permiso:
        pass
    autorizacion.fijar(permiso)
    return '', reserva


def anotar_uso(reserva, tokens):
    """Suma `tokens` reales a lo usado de `reserva`: `con_canal` la cierra con eso al terminar la vista."""
    if reserva and reserva.get('abierta'):
        reserva['usados'] = int(reserva.get('usados', 0)) + int(tokens or 0)


def sin_cuenta_abierta():
    """Si el contexto tiene el permiso «sin cuenta» con su reserva abierta y bajo los topes globales: entonces las
    claves de la plataforma asignadas a un agente sin cuenta entran en sus claves (`topes_ia._cadena_permitida`)."""
    from agents_ai.providers import autorizacion
    permiso = autorizacion.permiso_actual()
    if permiso is None or permiso.canal != CANAL_SIN_CUENTA or permiso.perfil_id:
        return False
    try:
        return permiso.verificar('consulta') is None
    except Exception:
        logger.exception('IA disponible: no se pudo verificar el permiso sin cuenta')
        return False


def permitir_mensajes(agente, *textos):
    """El permiso de los mensajes entrantes (webhooks) dentro de `con_canal`: con cuenta, `permitir(perfil,
    CANAL_MENSAJES)`; sin cuenta, `abrir_sin_cuenta`. Devuelve (reserva o None, Estado del corte o None); con un corte,
    quien llama pasa la conversación a un asesor (`topes_ia.corte_de_estado` + `pasar_a_humano`)."""
    if agente.perfil_id:
        permitir(agente.perfil_id, canal=CANAL_MENSAJES)
        return None, None
    motivo, reserva = abrir_sin_cuenta(agente, *textos)
    if motivo:
        return None, Estado(SIN_CUENTA, cd.GENERAL, motivo)
    return reserva, None


def agentes_sin_cuenta_con_plataforma():
    """Ids de los agentes activos sin cuenta que tienen asignada una clave de la plataforma activa (directa): el cuadro
    del panel del Administrador «N agentes sin cuenta usan la IA de la plataforma». Lanza si la base falla."""
    from crm.models import AgentesIA
    from crm.topes_ia import filtro_de_plataforma
    return list(AgentesIA.objects.filter(filtro_de_plataforma('apikey__'), status=True, perfil__isnull=True,
                                         apikey__status=True, apikey__estado=True)
                .values_list('pk', flat=True).distinct().order_by('pk'))


CANAL_PANEL = 'panel'
FUNCION_DE_USO = {'imagenes': cd.IMAGENES, 'video': cd.VIDEO}


def perfil_del_usuario(usuario):
    """Id de la cuenta (perfil del dueño) de `usuario`, también si es un invitado; None si no tiene."""
    from crm.models import PerfilNegocioIA
    from whatsapp.costos_clientes import duenos_de
    dueno = duenos_de({usuario.pk}).get(usuario.pk)
    if not dueno:
        return None
    return PerfilNegocioIA.objects.filter(usuario_id=dueno, status=True).values_list('pk', flat=True).first()


def autorizar_usuario(usuario, request=None):
    """Permiso de la petición web de `usuario` (lo da `MiddlewarePermisoIA` en cada petición autenticada): una clave de
    la plataforma solo se usa en nombre de SU cuenta (`perfil_del_usuario`, que se busca la primera vez que hace falta)
    y con todo lo de `causa_del_cliente` (aprobación, IA apagada, topes de prueba, por defecto, propio y diario
    conjunto); la función sale del uso (imágenes, video o uso general). Sin cuenta, solo un Administrador de la
    plataforma tiene permiso (el de `autorizar_administrador`); nadie más. Las vistas con un canal propio (chat de
    prueba, Probar del Administrador) ponen su permiso encima."""
    memo = {}

    def verificar(uso, huellas=(), caracteres=0):
        if 'perfil' not in memo:
            memo['perfil'] = perfil_del_usuario(usuario)
            memo['admin'] = memo['perfil'] is None and es_admin(usuario, request)
        if memo['perfil'] is None:
            return None if memo['admin'] else Estado(SIN_CUENTA, cd.GENERAL)
        if uso == 'consulta':
            return causa_de_la_cuenta(memo['perfil'], cd.VIDEO)
        if uso == 'embeddings':
            return causa_de_embeddings(memo['perfil'], memo=memo)
        if uso in ('indexar', 'indexar_memoria'):
            return causa_de_indexacion(memo['perfil'], huellas, memo=memo, marcar=uso == 'indexar',
                                       caracteres=caracteres)
        if uso == 'buscar':
            return causa_de_busqueda(memo['perfil'], caracteres)
        funcion = FUNCION_DE_USO.get(uso, cd.GENERAL)
        return _memo(memo, ('cliente', memo['perfil'], funcion, False),
                     lambda: causa_del_cliente(memo['perfil'], funcion))
    return _permiso(None, cd.GENERAL, CANAL_PANEL, verificar)


class MiddlewarePermisoIA:
    """Da a cada petición autenticada el permiso de `autorizar_usuario` mientras dura la vista. Las peticiones sin
    sesión (webhooks, chat web, servicio web) no tienen ninguno: lo dan sus propias vistas."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        usuario = getattr(request, 'user', None)
        if usuario is None or not getattr(usuario, 'is_authenticated', False):
            return self.get_response(request)
        with autorizar_usuario(usuario, request):
            return self.get_response(request)


ORIGEN_CONSUMO_BUSQUEDA = 'busqueda'
ORIGEN_CONSUMO_INDEXACION = 'indexacion'
LOTE_CONSUMO_SEG = 30
LOTE_CONSUMO_MAXIMO = 50
_PENDIENTES = {}
_PENDIENTES_DESDE = [None]
_FALLIDOS = set()
_TEMPORIZADOR = [None]
_CANDADO_PENDIENTES = threading.Lock()


def cuenta_del_permiso(permiso):
    """La cuenta a la que se carga lo que se gasta con `permiso`: la del permiso o, en el de una petición web, la del
    usuario (ya leída por su verificación). None sin cuenta."""
    if permiso is None:
        return None
    return permiso.perfil_id or (getattr(permiso.verificar, 'memo', None) or {}).get('perfil')


def _volcado_en_segundo_plano():
    """Si se arma el temporizador que vuelca solo. En las pruebas (estado compartido solo local) no: ahí se vuelca a
    mano, por cantidad o de inmediato al indexar, y no queda ningún hilo vivo."""
    from django.conf import settings
    return not getattr(settings, 'ESTADO_COMPARTIDO_SOLO_LOCAL', False)


def _armar_temporizador():
    """Un `threading.Timer` demonio por proceso que vuelca lo pendiente a los `LOTE_CONSUMO_SEG` aunque no llegue otra
    anotación. Cada worker tiene el suyo y su propia lista: no hay doble registro."""
    if not _volcado_en_segundo_plano():
        return
    with _CANDADO_PENDIENTES:
        if _TEMPORIZADOR[0] is not None and _TEMPORIZADOR[0].is_alive():
            return
        temporizador = threading.Timer(LOTE_CONSUMO_SEG, _volcar_en_hilo)
        temporizador.daemon = True
        _TEMPORIZADOR[0] = temporizador
    temporizador.start()


def _volcar_en_hilo():
    from django.db import close_old_connections
    try:
        registrar_embeddings_pendientes()
    finally:
        close_old_connections()
        with _CANDADO_PENDIENTES:
            _TEMPORIZADOR[0] = None
            quedan = bool(_PENDIENTES)
        if quedan:
            _armar_temporizador()


def anotar_embeddings(permiso, huella_clave, modelo, origen, caracteres):
    """Anota el consumo estimado de una llamada de embeddings de la plataforma (`CARACTERES_POR_TOKEN` caracteres por
    token) para registrarlo en `ConsumoTokenIA` con origen `busqueda` o `indexacion`, la cuenta y la clave. Revisión
    2026-12-08 (lote 3): la búsqueda no escribe en la base por cada mensaje; se junta en memoria y se registra en lote
    (`registrar_embeddings_pendientes`) cuando pasan `LOTE_CONSUMO_SEG` (un temporizador demonio por proceso; lote 3,
    ronda 2), hay `LOTE_CONSUMO_MAXIMO` grupos o termina el proceso. La indexación se registra de inmediato, así el
    tope de prueba la ve sin ventana. Nunca lanza."""
    import time
    try:
        usuario_id, ventana = None, ''
        try:
            from core.custom_middleware import get_current_request
            peticion = get_current_request()
            if peticion is not None:
                ventana = (getattr(peticion, 'path', '') or '')[:200]
                usuario = getattr(peticion, 'user', None)
                if usuario is not None and getattr(usuario, 'is_authenticated', False):
                    usuario_id = usuario.pk
        except Exception:
            pass
        llave = (cuenta_del_permiso(permiso), huella_clave, (modelo or '')[:100], origen, usuario_id, ventana)
        tokens = max(1, int(caracteres or 0) // CARACTERES_POR_TOKEN)
        with _CANDADO_PENDIENTES:
            _PENDIENTES[llave] = _PENDIENTES.get(llave, 0) + tokens
            if _PENDIENTES_DESDE[0] is None:
                _PENDIENTES_DESDE[0] = time.monotonic()
            vencido = (origen == ORIGEN_CONSUMO_INDEXACION
                       or time.monotonic() - _PENDIENTES_DESDE[0] >= LOTE_CONSUMO_SEG
                       or len(_PENDIENTES) >= LOTE_CONSUMO_MAXIMO)
        if vencido:
            registrar_embeddings_pendientes()
        else:
            _armar_temporizador()
    except Exception:
        logger.exception('IA disponible: no se pudo anotar el consumo de embeddings')


def _reencolar(pendientes):
    """Vuelve a poner en la lista lo que no se pudo guardar, una sola vez por grupo; lo que ya falló dos veces se
    descarta con un registro en el log."""
    import time
    with _CANDADO_PENDIENTES:
        for llave, tokens in pendientes.items():
            if llave in _FALLIDOS:
                _FALLIDOS.discard(llave)
                logger.error('IA disponible: se descarta un consumo de embeddings de %s tokens tras dos fallos', tokens)
                continue
            _FALLIDOS.add(llave)
            _PENDIENTES[llave] = _PENDIENTES.get(llave, 0) + tokens
        if _PENDIENTES and _PENDIENTES_DESDE[0] is None:
            _PENDIENTES_DESDE[0] = time.monotonic()


def _olvidar_consumo_de_cuentas(perfiles):
    """Descarta la suma del mes guardada en la caché de las cuentas que acaban de indexar: su tope de prueba lo ve ya."""
    from crm import topes_ia
    inicio = topes_ia.inicio_periodo('mes')
    for perfil_id in perfiles:
        if perfil_id:
            cache.delete(f'claves_defecto:consumo_plataforma:{int(perfil_id)}:{inicio:%Y%m%d}')


def registrar_embeddings_pendientes():
    """Guarda en `ConsumoTokenIA` (una fila por cuenta, clave, modelo, origen, usuario y ventana, con su costo
    congelado) lo anotado por `anotar_embeddings`, en una sola escritura. Si la base falla, lo vuelve a encolar una
    vez (`_reencolar`). Devuelve cuántas filas guardó. Nunca lanza."""
    from decimal import Decimal
    with _CANDADO_PENDIENTES:
        pendientes = dict(_PENDIENTES)
        _PENDIENTES.clear()
        _PENDIENTES_DESDE[0] = None
    if not pendientes:
        return 0
    try:
        from crm import costos_ia
        from crm.models import ApiKeyIA, ConsumoTokenIA
        claves = dict(ApiKeyIA.objects.filter(descripcion_huella__in={llave[1] for llave in pendientes})
                      .values_list('descripcion_huella', 'id'))
        filas = []
        for (perfil_id, huella, modelo, origen, usuario_id, ventana), tokens in pendientes.items():
            if huella not in claves:
                logger.warning('IA disponible: consumo de embeddings de una clave que ya no existe; no se registra')
                continue
            fila = ConsumoTokenIA(apikey_id=claves[huella], perfil_id=perfil_id, tokens_entrada=tokens,
                                  tokens_total=tokens, modelo=modelo, origen=origen, accion=f'embeddings_{origen}',
                                  usuario_id=usuario_id, ventana=ventana)
            fila.costo_usd = Decimal(str(round(costos_ia.costo_desde_consumo(fila), 6)))
            filas.append(fila)
        with transaction.atomic():
            ConsumoTokenIA.objects.bulk_create(filas)
        _olvidar_consumo_de_cuentas({fila.perfil_id for fila in filas if fila.origen == ORIGEN_CONSUMO_INDEXACION})
    except Exception:
        logger.exception('IA disponible: no se pudo registrar el consumo de embeddings; se reintenta una vez')
        _reencolar(pendientes)
        return 0
    with _CANDADO_PENDIENTES:
        _FALLIDOS.difference_update(pendientes)
    return len(filas)


atexit.register(registrar_embeddings_pendientes)
