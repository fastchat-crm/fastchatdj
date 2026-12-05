"""Colores de la app: los de la organización, los de la plataforma o los de la plantilla. Quién es el
dueño de una organización, qué colores tiene, quién puede cambiarlos y qué hoja CSS cargar.

Precedencia (`colores_efectivos`): 1) los de la organización, si su dueño los eligió en Perfil de
empresa; 2) los de la plataforma, que el superusuario elige en Configuración del sitio; 3) los de la
plantilla original, sin hoja. La derivación es pura (`core/tema_plantilla.py`).

Mientras no exista el modelo Empresa (`.ai/docs/fase_empresa.md`) la organización es el
dueño de las sesiones más los miembros de su equipo (`PerfilSesionWhatsApp`), igual que en
`whatsapp/permisos_sesion.py`. Los colores de la organización se guardan en `PerfilNegocioIA.tema`
del dueño y los de la plataforma en la fila `colores_plataforma` de `ParametroSistema`. Diseño:
`.ai/docs/tema_organizacion.md`.
"""
import json
import logging
import secrets

from core import tema_organizacion as colores
from core import tema_plantilla as plantilla

logger = logging.getLogger(__name__)

TTL_DUENO = 120
TTL_TEMA = 300
TTL_VERSION = 7 * 24 * 3600
_PREFIJO = 'tema_org:v1:'
_SIN_TEMA = 'sin_tema'
URL_HOJA = '/crm/tema/{}.css'
URL_MUESTRA = '/crm/tema/muestra/?p={}&s={}'
PLATAFORMA = 'plataforma'
CLAVE_PLATAFORMA = 'colores_plataforma'
ETIQUETA_PLATAFORMA = 'Colores de la plataforma'
DESCRIPCION_PLATAFORMA = 'Se edita en Configuración del sitio → pestaña Colores. No editar a mano.'


def _cache():
    """Caché compartida entre procesos (Redis de `whatsapp/estado_compartido.py`).

    La caché de Django es LocMemCache, una por proceso: con varios workers, invalidar en el
    que atendió el guardado no alcanzaría a los demás.
    """
    from whatsapp import estado_compartido
    return estado_compartido


def _clave_dueno(usuario_id):
    return '{}dueno:{}'.format(_PREFIJO, usuario_id)


def _clave_version(dueno_id):
    return '{}version:{}'.format(_PREFIJO, dueno_id)


def _clave_tema(dueno_id, version):
    return '{}tema:{}:{}'.format(_PREFIJO, dueno_id, version)


def _autenticado(usuario):
    return bool(usuario) and getattr(usuario, 'is_authenticated', False)


def _tiene_sesiones_propias(usuario_id):
    from whatsapp.models import SesionWhatsApp
    return SesionWhatsApp.objects.filter(usuario_id=usuario_id, status=True).exists()


def _dueno_por_membresia(usuario_id):
    """Dueño de la sesión de su membresía activa más antigua: determinista si tiene varias."""
    from whatsapp.models import PerfilSesionWhatsApp
    return (
        PerfilSesionWhatsApp.objects
        .filter(usuario_id=usuario_id, status=True, sesion__status=True, sesion__usuario__isnull=False)
        .exclude(sesion__usuario_id=usuario_id)
        .order_by('pk')
        .values_list('sesion__usuario_id', flat=True)
        .first()
    )


def calcular_dueno(usuario_id):
    """Id del dueño de la organización de `usuario_id`, sin caché.

    1. Tiene sesiones propias (status=True, aunque estén pausadas) → es el dueño.
    2. Si no, es miembro (PerfilSesionWhatsApp activo en la sesión de otro) → ese otro.
    3. Ni lo uno ni lo otro (cuenta nueva) → él mismo: puede preparar sus colores.
    """
    if _tiene_sesiones_propias(usuario_id):
        return usuario_id
    return _dueno_por_membresia(usuario_id) or usuario_id


def dueno_del_tema(usuario):
    """Como `calcular_dueno`, con caché corta (TTL_DUENO) para el procesador de contexto."""
    if not _autenticado(usuario):
        return None
    cache = _cache()
    dueno_id = cache.get(_clave_dueno(usuario.pk))
    if dueno_id is None:
        dueno_id = calcular_dueno(usuario.pk)
        cache.set(_clave_dueno(usuario.pk), dueno_id, TTL_DUENO)
    return dueno_id


def _puede_editar(usuario, dueno_id):
    """Solo el dueño de la organización o un superusuario."""
    return bool(usuario.is_superuser) or dueno_id == usuario.pk


def _colores_de_valor(valor):
    """(primario, secundario) de un `PerfilNegocioIA.tema` o de la fila de la plataforma; None si
    está vacío (None o {}) o si algo no pasa la validación estricta: así nada inválido llega a la hoja."""
    if not isinstance(valor, dict) or not valor:
        return None
    primario = colores.normalizar_hex(valor.get('primario'))
    secundario = colores.normalizar_hex(valor.get('secundario'))
    if primario is None or secundario is None:
        return None
    return primario, secundario


def _leer_guardado(dueno_id):
    """Único punto de lectura: colores válidos de `PerfilNegocioIA.tema` del dueño, o None."""
    from crm.models import PerfilNegocioIA
    valor = PerfilNegocioIA.objects.filter(usuario_id=dueno_id).values_list('tema', flat=True).first()
    guardado = _colores_de_valor(valor)
    if valor and guardado is None:
        logger.warning('PerfilNegocioIA.tema no válido para el dueño %s: se usa la paleta base', dueno_id)
    return guardado


def _escribir_guardado(dueno_id, primario, secundario, request):
    """Único punto de escritura: {"primario", "secundario", "paleta"} en el perfil del dueño.

    Si el dueño aún no tiene perfil se crea con `get_or_create`, como hace
    `crm/view_perfilempresa.py`; después solo se toca la columna `tema`.
    """
    from crm.models import PerfilNegocioIA
    guardado = _colores_de_valor({'primario': primario, 'secundario': secundario})
    if guardado is None:
        raise ValueError('Los colores deben tener el formato #RRGGBB.')
    perfil, _ = PerfilNegocioIA.objects.get_or_create(usuario_id=dueno_id)
    perfil.tema = {'primario': guardado[0], 'secundario': guardado[1], 'paleta': plantilla.paleta_de(*guardado)}
    perfil.save(request, update_fields=['tema'])


def _borrar_guardado(dueno_id, request):
    """Único punto de borrado: deja `tema` en {} (lo mismo que None: sin tema propio)."""
    from crm.models import PerfilNegocioIA
    perfil = PerfilNegocioIA.objects.filter(usuario_id=dueno_id).first()
    if perfil is not None and perfil.tema:
        perfil.tema = {}
        perfil.save(request, update_fields=['tema'])


def _leer_plataforma():
    """Único punto de lectura de la plataforma: colores válidos de la fila `colores_plataforma` de
    `ParametroSistema`, o None (sin fila, vacía o con un valor que no pasa la validación)."""
    from seguridad.models import ParametroSistema
    crudo = (ParametroSistema.objects.filter(clave=CLAVE_PLATAFORMA, status=True)
             .values_list('valor', flat=True).first())
    if not crudo:
        return None
    try:
        valor = json.loads(crudo)
    except (TypeError, ValueError):
        valor = None
    guardado = _colores_de_valor(valor)
    if guardado is None:
        logger.warning('ParametroSistema %s no válido: se usan los colores de la plantilla', CLAVE_PLATAFORMA)
    return guardado


def _escribir_plataforma(primario, secundario, request):
    """Único punto de escritura de la plataforma: {"primario", "secundario"} en JSON, en una fila de
    grupo `general` y `editable=False` (el editor genérico de parámetros no la toca), como las del
    landing (`seguridad/landing_config.py`). La fila se crea al primer guardado."""
    from seguridad.models import ParametroSistema
    guardado = _colores_de_valor({'primario': primario, 'secundario': secundario})
    if guardado is None:
        raise ValueError('Los colores deben tener el formato #RRGGBB.')
    fila = ParametroSistema.objects.select_for_update().filter(clave=CLAVE_PLATAFORMA).first()
    if fila is None:
        fila = ParametroSistema(clave=CLAVE_PLATAFORMA, grupo='general', tipo='texto',
                                etiqueta=ETIQUETA_PLATAFORMA, descripcion=DESCRIPCION_PLATAFORMA)
    fila.valor = json.dumps({'primario': guardado[0], 'secundario': guardado[1]})
    fila.editable = False
    fila.status = True
    fila.save(request=request)


def _borrar_plataforma(request):
    """Único punto de borrado de la plataforma: deja la fila con el valor vacío."""
    from seguridad.models import ParametroSistema
    fila = ParametroSistema.objects.select_for_update().filter(clave=CLAVE_PLATAFORMA, status=True).first()
    if fila is not None and fila.valor:
        fila.valor = ''
        fila.save(request=request)


def _version(dueno_id):
    """Versión vigente del tema del dueño (o de la plataforma); lo cacheado va bajo esa versión."""
    cache = _cache()
    version = cache.get(_clave_version(dueno_id))
    if version is None:
        cache.add(_clave_version(dueno_id), secrets.token_hex(6), TTL_VERSION)
        version = cache.get(_clave_version(dueno_id))
    return version


def _cacheado(propietario, leer):
    cache = _cache()
    clave = _clave_tema(propietario, _version(propietario))
    valor = cache.get(clave)
    if valor is None:
        guardado = leer()
        valor = list(guardado) if guardado else _SIN_TEMA
        cache.set(clave, valor, TTL_TEMA)
    if valor == _SIN_TEMA:
        return None
    return tuple(valor)


def colores_guardados(dueno_id):
    """(primario, secundario) propios de la organización, o None. Con caché."""
    return _cacheado(dueno_id, lambda: _leer_guardado(dueno_id))


def colores_plataforma():
    """(primario, secundario) de la plataforma, o None si quedan los de la plantilla. Con caché."""
    return _cacheado(PLATAFORMA, _leer_plataforma)


def colores_de_usuario(usuario):
    dueno_id = dueno_del_tema(usuario)
    if dueno_id is None:
        return None
    return colores_guardados(dueno_id)


def _sin_plantilla(par):
    return None if par is None or plantilla.es_defecto(*par) else par


def colores_efectivos(usuario):
    """(primario, secundario) con que ve la app `usuario`, o None si son los de la plantilla (no se
    carga hoja). Primero los de su organización; si su dueño no eligió, los de la plataforma. Un
    anónimo ve los de la plataforma. Con caché."""
    return _sin_plantilla(colores_de_usuario(usuario) or colores_plataforma())


def colores_efectivos_sin_cache(usuario):
    """Como `colores_efectivos`, leyendo la base: para responder justo después de guardar."""
    propios = _leer_guardado(calcular_dueno(usuario.pk)) if _autenticado(usuario) else None
    return _sin_plantilla(propios or _leer_plataforma())


def tema_de_usuario(usuario):
    """Tema derivado (`core/tema_plantilla.derivar`) con que ve la app `usuario`, o None."""
    par = colores_efectivos(usuario)
    return plantilla.derivar(*par) if par else None


def invalidar(dueno_id):
    """Versión nueva: todos los procesos dejan de ver lo cacheado y vuelven a leer la base.

    Cambiar de versión, en vez de borrar la clave, evita que una petición que leyó la base
    antes del commit deje fijado el valor viejo: lo escribe bajo una versión que ya nadie usa.
    """
    _cache().set(_clave_version(dueno_id), secrets.token_hex(6), TTL_VERSION)


def _invalidar_al_confirmar(dueno_id):
    """Invalida cuando la transacción confirma. `robust`: si la caché falla, se registra y la
    respuesta sigue siendo "guardado", porque el dato ya está en la base."""
    from django.db import transaction
    transaction.on_commit(lambda: invalidar(dueno_id), robust=True)


def _dueno_editable(usuario):
    """Dueño cuya organización puede editar `usuario`, calculado sin caché (es un permiso)."""
    dueno_id = calcular_dueno(usuario.pk) if _autenticado(usuario) else None
    if dueno_id is None or not _puede_editar(usuario, dueno_id):
        raise PermissionError('Solo el dueño de la organización puede cambiar los colores.')
    return dueno_id


def _base_de_organizacion():
    """Lo que ve una organización sin colores propios: los de la plataforma o los de la plantilla.
    Sin caché, porque decide qué se guarda."""
    return _leer_plataforma() or (plantilla.DEFECTO['primario'], plantilla.DEFECTO['secundario'])


def guardar_tema(request, primario, secundario):
    """Guarda los colores de la organización de `request.user` y devuelve el tema derivado.

    PermissionError si no es dueño ni superusuario; ValueError si un color no es #RRGGBB.
    Guardar los mismos colores que ya hereda de la plataforma equivale a restablecer (`es_base`):
    la organización sigue a la plataforma si esta cambia. Elegir la paleta «Original» mientras la
    plataforma tiene otros colores sí se guarda: así esa organización conserva la plantilla.
    """
    dueno_id = _dueno_editable(request.user)
    tema = plantilla.derivar(primario, secundario)
    tema['es_base'] = (tema['primario'], tema['secundario']) == _base_de_organizacion()
    if tema['es_base']:
        _borrar_guardado(dueno_id, request)
    else:
        _escribir_guardado(dueno_id, tema['primario'], tema['secundario'], request)
    _invalidar_al_confirmar(dueno_id)
    return tema


def restablecer_tema(request):
    dueno_id = _dueno_editable(request.user)
    _borrar_guardado(dueno_id, request)
    _invalidar_al_confirmar(dueno_id)


def guardar_plataforma(request, primario, secundario):
    """Guarda los colores de la plataforma y devuelve el tema derivado. Los de la plantilla borran
    el valor guardado (no queda hoja que cargar). ValueError si un color no es #RRGGBB.

    El permiso lo exige la vista (`seguridad.view_configuracion.puede_editar_configuracion`:
    superusuario en perfil administrativo)."""
    tema = plantilla.derivar(primario, secundario)
    if tema['es_defecto']:
        _borrar_plataforma(request)
    else:
        _escribir_plataforma(tema['primario'], tema['secundario'], request)
    _invalidar_al_confirmar(PLATAFORMA)
    return tema


def url_hoja(primario, secundario):
    return URL_HOJA.format(plantilla.huella(primario, secundario))


def url_muestra(primario, secundario):
    return URL_MUESTRA.format(primario[1:], secundario[1:])


def contexto_tema(request):
    """Para un procesador de contexto: `tema_css_url` solo si hay colores distintos de la plantilla.

    Nunca rompe la página: ante cualquier error devuelve {} y se ve la plantilla.
    """
    try:
        par = colores_efectivos(getattr(request, 'user', None))
        if not par:
            return {}
        return {'tema_css_url': url_hoja(*par)}
    except Exception:
        logger.exception('No se pudo resolver el tema de colores')
        return {}


def _para_vista_previa(tema):
    return {
        'ajustes': list(tema['ajustes']),
        'contrastes': {clave: colores.ratio_texto(valor) for clave, valor in tema['contrastes'].items()},
        'es_defecto': tema['es_defecto'],
        'muestra_url': url_muestra(tema['primario'], tema['secundario']),
    }


def datos_pantalla(usuario):
    """Contexto de la pestaña "Colores" de Perfil de empresa, o None si algo falla.

    Lee la base sin caché: quien edita ve siempre lo guardado. Sin colores propios muestra los que
    hereda de la plataforma. Si falla, la pestaña no se muestra y el resto de Perfil de empresa
    sigue funcionando.
    """
    try:
        dueno_id = calcular_dueno(usuario.pk)
        guardado = _leer_guardado(dueno_id)
        heredado = _base_de_organizacion()
        actual = plantilla.derivar(*(guardado or heredado))
    except Exception:
        logger.exception('No se pudo preparar la pestaña de colores')
        return None
    vista_previa = _para_vista_previa(actual)
    return {
        'puede_editar': _puede_editar(usuario, dueno_id),
        'propio': bool(guardado),
        'hereda_plataforma': not plantilla.es_defecto(*heredado),
        'primario': actual['primario'],
        'secundario': actual['secundario'],
        'ajustes': vista_previa['ajustes'],
        'contrastes': vista_previa['contrastes'],
        'muestra_url': vista_previa['muestra_url'],
        'paletas': plantilla.PALETAS,
        'json': vista_previa,
    }


def datos_plataforma():
    """Contexto de la pestaña "Colores" de Configuración del sitio, leído sin caché. Nunca lanza:
    si la base falla, muestra los colores de la plantilla."""
    try:
        guardado = _leer_plataforma()
    except Exception:
        logger.exception('No se pudieron leer los colores de la plataforma')
        guardado = None
    actual = plantilla.derivar(*(guardado or (plantilla.DEFECTO['primario'], plantilla.DEFECTO['secundario'])))
    return dict(
        _para_vista_previa(actual),
        primario=actual['primario'],
        secundario=actual['secundario'],
        propio=not actual['es_defecto'],
        paleta=plantilla.paleta_de(actual['primario'], actual['secundario']),
        defecto=plantilla.DEFECTO,
        paletas=plantilla.PALETAS,
    )


def respuesta_derivada(primario, secundario):
    """JSON para la vista previa en vivo (GET, no guarda nada). ValueError si un color no vale."""
    respuesta = _para_vista_previa(plantilla.derivar(primario, secundario))
    respuesta['result'] = True
    return respuesta
