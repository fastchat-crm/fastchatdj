"""Equipos de marca (lote A): reglas, permisos, copias del equipo para deshacer, importar y exportar.

Una base (`EquipoMarca`) tiene especialistas (`ExpertoMarca`); cada marca (`PerfilNegocioIA`) usa una base por medio de
`MarcaEquipo` y la ajusta con su guía de voz y con `AjusteExpertoMarca`. El especialista efectivo de una marca se calcula
al leer (`especialistas_de`): lo de la base sale en vivo y lo que la marca personalizó va aparte, así cambiar la base no
pisa sus ajustes. Quién ajusta una marca: su dueño o un supervisor de sus cuentas, la misma regla de quien aprueba en el
Planificador (`whatsapp.planificador.ids_vista_completa`). Documentación: .ai/docs/equipos_marca.md.
"""
import json
import re
from datetime import datetime

from django.db import transaction
from django.db.models import Q, Sum

from . import topes_ia

FORMATO = 'fastchat-equipo-marca'
VERSION_FORMATO = 1
MAX_BYTES_IMPORTACION = 300 * 1024
MAX_ESPECIALISTAS = 20
MAX_EJEMPLOS = 5
MAX_REVISIONES = 15
LIMITE_TEXTO = 2000
LIMITE_INSTRUCCIONES_BASE = 4000
LIMITE_EXTRA_MARCA = 500
MAX_EJEMPLOS_MARCA = 2
LIMITE_EJEMPLO_MARCA = 500
LIMITE_EJEMPLO = 1500
ICONO_VALIDO = re.compile(r'^fa[srb]? fa-[a-z0-9-]{1,40}$')
ROL_VALIDO = re.compile(r'^[a-z0-9_]{1,40}$')
MODELO_VALIDO = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$')
TEXTO_SOLO_QUIEN_APRUEBA = 'Solo el dueño de la marca o un supervisor de sus cuentas puede cambiar su equipo.'


class ErrorEquipo(Exception):
    """Dato inválido o acción no permitida; el mensaje se muestra tal cual al usuario."""


class SinPermisoEquipo(ErrorEquipo):
    pass


# ----------------------------------------------------------------------------------------------------------------
# Texto y claves
# ----------------------------------------------------------------------------------------------------------------

def limpiar(valor, maximo, campo, obligatorio=False):
    texto = str(valor if valor is not None else '').replace('\x00', '').replace('\r\n', '\n').replace('\r', '\n').strip()
    if obligatorio and not texto:
        raise ErrorEquipo(f'{campo}: escríbelo para continuar.')
    if len(texto) > maximo:
        raise ErrorEquipo(f'{campo}: tiene {len(texto)} caracteres y el máximo es {maximo}.')
    return texto


def elegir(valor, opciones, campo, vacio=None):
    valor = str(valor or '').strip()
    if not valor and vacio is not None:
        return vacio
    if valor not in opciones:
        raise ErrorEquipo(f'{campo}: opción no válida.')
    return valor


def etiqueta_clave(clave):
    """Nombre de una clave de IA para mostrar: nunca la clave completa, solo el alias o proveedor y sus últimos 4."""
    if clave is None:
        return 'Clave por defecto de la plataforma'
    base = (clave.alias or clave.get_proveedor_display() or 'Clave').strip()
    texto = str(clave.descripcion or '')
    cola = f' …{texto[-4:]}' if len(texto) > 12 else ''
    return f'{base}{cola}'


def claves_de_plataforma():
    from .models import ApiKeyIA
    return list(ApiKeyIA.objects.filter(status=True, estado=True).filter(Q(es_global=True) | Q(perfil__isnull=True))
                .order_by('proveedor', 'alias', 'id'))


def _clave_o_none(pk, permitidas, campo):
    texto = str(pk or '').strip()
    if not texto:
        return None
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 18:
        raise ErrorEquipo(f'{campo}: clave no válida.')
    for clave in permitidas:
        if clave.pk == int(texto):
            return clave
    raise ErrorEquipo(f'{campo}: esa clave no está disponible.')


# ----------------------------------------------------------------------------------------------------------------
# Quién es la marca de un usuario y quién la ajusta
# ----------------------------------------------------------------------------------------------------------------

def marca_del_usuario(usuario):
    """(perfil, rol) de la marca que ve el usuario: la suya si es dueño de cuentas o no pertenece a otra, o la del dueño
    de las cuentas donde trabaja. Rol: dueno, supervisor o asesor. El perfil es None si el dueño aún no tiene uno. Nunca
    se elige la marca por parámetro: no hay forma de pedir la de otro."""
    from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
    from .models import PerfilNegocioIA
    propias = SesionWhatsApp.objects.filter(usuario=usuario, status=True).exists()
    membresias = list(PerfilSesionWhatsApp.objects.filter(usuario=usuario, status=True, sesion__status=True)
                      .exclude(sesion__usuario=usuario).select_related('sesion').order_by('id'))
    if propias or not membresias:
        perfil, _ = PerfilNegocioIA.objects.get_or_create(usuario=usuario)
        return perfil, 'dueno'
    dueno_id = membresias[0].sesion.usuario_id
    rol = 'supervisor' if any(m.rol == 'supervisor' and m.sesion.usuario_id == dueno_id for m in membresias) else 'asesor'
    return PerfilNegocioIA.objects.filter(usuario_id=dueno_id, status=True).first(), rol


def puede_ajustar(usuario, perfil):
    """Dueño de la marca, supervisor de alguna de sus cuentas o superusuario. Reutiliza la regla de aprobación del
    Planificador."""
    if perfil is None:
        return False
    if perfil.usuario_id == usuario.id:
        return True
    from whatsapp import planificador
    from whatsapp.models import SesionWhatsApp
    ids = planificador.ids_vista_completa(usuario)
    if ids is None:
        return True
    return SesionWhatsApp.objects.filter(pk__in=ids, usuario_id=perfil.usuario_id).exists()


def exigir_ajustar(usuario, perfil):
    if not puede_ajustar(usuario, perfil):
        raise SinPermisoEquipo(TEXTO_SOLO_QUIEN_APRUEBA)


# ----------------------------------------------------------------------------------------------------------------
# Bases y marcas
# ----------------------------------------------------------------------------------------------------------------

def bases():
    from .models import EquipoMarca
    return EquipoMarca.objects.filter(status=True).order_by('-predeterminada', 'nombre', 'id')


def base_por_id(pk):
    texto = str(pk or '').strip()
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 18:
        return None
    return bases().filter(pk=int(texto)).first()


def predeterminada():
    return bases().filter(predeterminada=True, estado='publicada').first()


def marca_equipo_de(perfil, marca=None):
    """La voz de una marca del cliente. Sin `marca` (o con la marca por defecto), la de la marca por defecto: la que
    tiene esa marca o la que todavía no tiene marca (la de antes de `crm.Marca`)."""
    from . import marcas
    from .models import MarcaEquipo
    marca = marca if marca is not None else marcas.elegida(perfil)
    filas = MarcaEquipo.objects.filter(perfil=perfil, status=True).select_related('equipo')
    if marca is not None and not marca.por_defecto:
        return filas.filter(marca=marca).first()
    return filas.filter(Q(marca__isnull=True) | Q(marca__por_defecto=True, marca__status=True)).order_by('marca_id').first()


def equipo_de(perfil, marca=None):
    """(marca_equipo o None, base) que usa la marca. Sin registro propio, la base predeterminada (puede ser None)."""
    marca_equipo = marca_equipo_de(perfil, marca)
    if marca_equipo is not None and marca_equipo.equipo.status:
        return marca_equipo, marca_equipo.equipo
    return None, predeterminada()


def marca_equipo_para_guardar(perfil, base, marca=None):
    """La voz de la marca, creada con la base predeterminada la primera vez que guarda algo."""
    from . import marcas
    from .models import MarcaEquipo
    marca = marca if marca is not None else marcas.elegida(perfil)
    marca_equipo = marca_equipo_de(perfil, marca)
    if marca_equipo is None:
        marca_equipo = MarcaEquipo.objects.create(perfil=perfil, marca=marca, equipo=base, version_vista=base.version)
    return marca_equipo


def expertos_de(base):
    return list(base.expertos.filter(status=True).order_by('orden', 'id'))


def especialistas_de(base, marca_equipo):
    """Los especialistas de la base con los ajustes de la marca ya aplicados, en vivo. Cada uno trae `base` (el de la
    base), `activo`, `nivel_detalle`, `instrucciones_extra`, `extras` (personalidad, límites y ejemplos de la marca) y
    `personalizado`."""
    ajustes = {}
    if marca_equipo is not None:
        ajustes = {a.rol: a for a in marca_equipo.ajustes.filter(status=True)}
    salida = []
    for experto in expertos_de(base):
        ajuste = ajustes.get(experto.rol)
        extras = _extras_limpios(ajuste.extras if ajuste else None)
        salida.append({
            'base': experto, 'rol': experto.rol, 'ajuste': ajuste, 'extras': extras,
            'ejemplos_marca': (extras['ejemplos'] + [{'entrada': '', 'salida': ''}] * MAX_EJEMPLOS_MARCA)[:MAX_EJEMPLOS_MARCA],
            'activo': experto.activo and (ajuste.activo if ajuste else True),
            'nivel_detalle': (ajuste.nivel_detalle if ajuste and ajuste.nivel_detalle else experto.nivel_detalle),
            'instrucciones_extra': ajuste.instrucciones_extra if ajuste else '',
            'personalizado': bool(ajuste and (not ajuste.activo or ajuste.nivel_detalle or ajuste.instrucciones_extra
                                              or extras['personalidad'] or extras['limites'] or extras['ejemplos'])),
        })
    return salida


def _extras_limpios(datos):
    datos = datos if isinstance(datos, dict) else {}
    ejemplos = [{'entrada': str(e.get('entrada', '')), 'salida': str(e.get('salida', ''))}
                for e in (datos.get('ejemplos') or []) if isinstance(e, dict)][:MAX_EJEMPLOS_MARCA]
    return {'personalidad': str(datos.get('personalidad', '')), 'limites': str(datos.get('limites', '')), 'ejemplos': ejemplos}


def marcas_de(base):
    """Marcas que usan la base, con cantidades: nunca el contenido que escribieron."""
    from .models import MarcaEquipo
    filas = []
    for me in (MarcaEquipo.objects.filter(equipo=base, status=True, perfil__status=True)
               .select_related('perfil__usuario').order_by('perfil__nombre_empresa', 'id')):
        perfil = me.perfil
        filas.append({
            'nombre': perfil.nombre_empresa or perfil.usuario.get_full_name() or perfil.usuario.username,
            'version': me.version_vista, 'al_dia': me.version_vista >= base.version,
            'tokens_mes': miles(consumo_de_perfil(perfil, 'mes')),
            'ajustes': me.ajustes.filter(status=True).count(),
        })
    return filas


def cantidad_marcas(base):
    from .models import MarcaEquipo
    return MarcaEquipo.objects.filter(equipo=base, status=True).count()


def miles(numero):
    return f'{int(numero):,}'.replace(',', '.')


def consumo_de_perfil(perfil, periodo, ahora=None):
    """Tokens que la marca gastó en el día o el mes: sus agentes y sus claves, igual que cuenta su tope."""
    from .models import ConsumoTokenIA
    inicio = topes_ia.inicio_periodo(periodo, ahora or datetime.now())
    consulta = ConsumoTokenIA.objects.filter(fecha__gte=inicio).filter(
        Q(agente__perfil_id=perfil.id) | Q(apikey__perfil_id=perfil.id) | Q(perfil_id=perfil.id))
    return consulta.aggregate(t=Sum('tokens_total'))['t'] or 0


# ----------------------------------------------------------------------------------------------------------------
# Copia del equipo (deshacer) e historial
# ----------------------------------------------------------------------------------------------------------------

CAMPOS_BASE = ('nombre', 'descripcion', 'icono', 'instrucciones')
CAMPOS_ESPECIALISTA = ('rol', 'orden', 'activo', 'nombre', 'cargo', 'icono', 'resumen_salida', 'personalidad', 'proposito',
                       'limites', 'estructura_salida', 'nivel_detalle', 'estilo', 'ejemplos', 'tipo_modelo', 'modelo')


def foto(base):
    """Todo lo que edita el administrador, para poder volver a ese punto. Las claves van por id."""
    return {
        'version': base.version, 'estado': base.estado,
        **{campo: getattr(base, campo) for campo in CAMPOS_BASE},
        'expertos': [{**{campo: getattr(e, campo) for campo in CAMPOS_ESPECIALISTA},
                      'apikey': e.apikey_id, 'apikey_refina': e.apikey_refina_id} for e in expertos_de(base)],
    }


def guardar_revision(base, nota, usuario):
    """Guarda la foto de ahora (llamar ANTES de cambiar) y deja solo las últimas `MAX_REVISIONES`."""
    from .models import RevisionEquipoMarca
    revision = RevisionEquipoMarca(equipo=base, snapshot=foto(base), nota=limpiar(nota, 200, 'Nota'))
    revision.save(usuario_id=usuario.id)
    viejas = list(RevisionEquipoMarca.objects.filter(equipo=base, status=True).order_by('-id').values_list('pk', flat=True))
    if len(viejas) > MAX_REVISIONES:
        RevisionEquipoMarca.objects.filter(pk__in=viejas[MAX_REVISIONES:]).update(status=False)
    return revision


def revisiones_de(base):
    from .models import RevisionEquipoMarca
    return list(RevisionEquipoMarca.objects.filter(equipo=base, status=True).select_related('usuario_creacion')
                .order_by('-id')[:MAX_REVISIONES])


def restaurar(base, revision, usuario):
    """Vuelve la base a la foto de la revisión (antes de ese cambio). Guarda primero la foto de ahora, así restaurar
    también se puede deshacer, y sube la versión."""
    if revision.equipo_id != base.pk:
        raise ErrorEquipo('Esa revisión no es de este equipo.')
    datos = revision.snapshot or {}
    with transaction.atomic():
        guardar_revision(base, f'Antes de volver al punto «{revision.nota}»', usuario)
        for campo in CAMPOS_BASE:
            if campo in datos:
                setattr(base, campo, datos[campo])
        base.version += 1
        base.save(usuario_id=usuario.id)
        existentes = {e.rol: e for e in base.expertos.filter(status=True)}
        vistos = set()
        for item in datos.get('expertos', []):
            vistos.add(item['rol'])
            experto = existentes.get(item['rol']) or _nuevo_experto(base, item['rol'])
            for campo in CAMPOS_ESPECIALISTA:
                if campo in item:
                    setattr(experto, campo, item[campo])
            experto.apikey = _clave_existente(item.get('apikey'))
            experto.apikey_refina = _clave_existente(item.get('apikey_refina'))
            experto.save(usuario_id=usuario.id)
        for rol, experto in existentes.items():
            if rol not in vistos:
                experto.status = False
                experto.save(usuario_id=usuario.id)
    return base


def _clave_existente(pk):
    from .models import ApiKeyIA
    if not pk:
        return None
    return ApiKeyIA.objects.filter(pk=pk, status=True, estado=True).filter(Q(es_global=True) | Q(perfil__isnull=True)).first()


def _nuevo_experto(base, rol):
    from .models import ExpertoMarca
    return ExpertoMarca(equipo=base, rol=rol)


# ----------------------------------------------------------------------------------------------------------------
# Guardar lo que edita el administrador
# ----------------------------------------------------------------------------------------------------------------

def _icono(valor):
    valor = str(valor or '').strip()
    if not ICONO_VALIDO.match(valor):
        raise ErrorEquipo('Icono no válido: usa uno de Font Awesome, por ejemplo "fa fa-pen-nib".')
    return valor


def _modelo(valor):
    valor = str(valor or '').strip()
    if valor and not MODELO_VALIDO.match(valor):
        raise ErrorEquipo('Modelo: usa solo letras, números y . _ : / -')
    return valor


def ejemplos_del_formulario(post):
    """Pares `ej_entrada_N` y `ej_salida_N` del formulario, sin los vacíos."""
    ejemplos = []
    for n in range(MAX_EJEMPLOS):
        entrada = limpiar(post.get(f'ej_entrada_{n}'), LIMITE_EJEMPLO, f'Ejemplo {n + 1}, pedido')
        salida = limpiar(post.get(f'ej_salida_{n}'), LIMITE_EJEMPLO, f'Ejemplo {n + 1}, respuesta')
        if entrada or salida:
            ejemplos.append({'entrada': entrada, 'salida': salida})
    return ejemplos


def guardar_especialista(base, experto, post, usuario):
    """Cambia un especialista de la base con lo enviado por el formulario (ya validado campo por campo)."""
    claves = claves_de_plataforma()
    valores = {
        'nombre': limpiar(post.get('nombre'), 40, 'Nombre', True),
        'cargo': limpiar(post.get('cargo'), 80, 'Cargo', True),
        'resumen_salida': limpiar(post.get('resumen_salida'), 80, 'Qué entrega'),
        'personalidad': limpiar(post.get('personalidad'), LIMITE_TEXTO, 'Personalidad'),
        'proposito': limpiar(post.get('proposito'), LIMITE_TEXTO, 'Propósito'),
        'limites': limpiar(post.get('limites'), LIMITE_TEXTO, 'Qué no puede hacer'),
        'estructura_salida': limpiar(post.get('estructura_salida'), LIMITE_TEXTO, 'Estructura de la respuesta'),
        'estilo': elegir(post.get('estilo'), dict(experto.ESTILOS), 'Estilo de generación'),
        'nivel_detalle': elegir(post.get('nivel_detalle'), dict(experto.DETALLES), 'Nivel de detalle'),
        'tipo_modelo': elegir(post.get('tipo_modelo'), dict(experto.TIPOS), 'Tipo de modelo'),
        'modelo': _modelo(post.get('modelo')),
        'ejemplos': ejemplos_del_formulario(post),
        'activo': post.get('activo') == '1',
    }
    apikey = _clave_o_none(post.get('apikey'), claves, 'Clave de IA')
    respaldo = _clave_o_none(post.get('apikey_refina'), claves, 'Clave de respaldo')
    if apikey and respaldo and apikey.pk == respaldo.pk:
        raise ErrorEquipo('La clave de respaldo debe ser distinta de la clave de IA.')
    with transaction.atomic():
        guardar_revision(base, f'Antes de ajustar a {experto.nombre}', usuario)
        for campo, valor in valores.items():
            setattr(experto, campo, valor)
        experto.apikey, experto.apikey_refina = apikey, respaldo
        experto.save(usuario_id=usuario.id)
        _subir_version(base, usuario)
    return experto


def _subir_version(base, usuario):
    if base.estado == 'publicada':
        base.version += 1
        base.save(usuario_id=usuario.id)


def guardar_identidad(base, post, usuario):
    estado = elegir(post.get('estado'), dict(base.ESTADOS), 'Estado')
    quiere_pred = post.get('predeterminada') == '1'
    if quiere_pred and estado != 'publicada':
        raise ErrorEquipo('Solo una base publicada puede ser la predeterminada.')
    if base.predeterminada and not quiere_pred:
        raise ErrorEquipo('Para cambiar la predeterminada, márcala en otra base: siempre debe haber una.')
    if base.predeterminada and estado != 'publicada':
        raise ErrorEquipo('La base predeterminada debe seguir publicada.')
    valores = {
        'nombre': limpiar(post.get('nombre'), 150, 'Nombre', True),
        'descripcion': limpiar(post.get('descripcion'), LIMITE_TEXTO, 'Descripción'),
        'instrucciones': limpiar(post.get('instrucciones'), LIMITE_INSTRUCCIONES_BASE, 'Identidad y reglas'),
    }
    from .models import EquipoMarca
    with transaction.atomic():
        guardar_revision(base, 'Antes de cambiar la identidad de la base', usuario)
        for campo, valor in valores.items():
            setattr(base, campo, valor)
        base.estado = estado
        if quiere_pred:
            EquipoMarca.objects.filter(predeterminada=True, status=True).exclude(pk=base.pk).update(predeterminada=False)
            base.predeterminada = True
        _subir_version(base, usuario)
        base.save(usuario_id=usuario.id)
    return base


def publicar_version(base, usuario):
    """Sube la versión y publica la base: las marcas ven el aviso "Base nueva disponible". Los cambios ya les llegan
    en cuanto se guardan; esto marca el punto."""
    with transaction.atomic():
        guardar_revision(base, f'Antes de publicar la versión {base.version + 1}', usuario)
        base.estado = 'publicada'
        base.version += 1
        base.save(usuario_id=usuario.id)
    return base


def borrar_base(base, usuario):
    if base.predeterminada:
        raise ErrorEquipo('No se puede borrar la base predeterminada: marca otra como predeterminada primero.')
    usando = cantidad_marcas(base)
    if usando:
        raise ErrorEquipo(f'{usando} marca{"s" if usando != 1 else ""} usa{"n" if usando != 1 else ""} esta base: '
                          'cámbialas de base antes de borrarla.')
    with transaction.atomic():
        base.status = False
        base.save(usuario_id=usuario.id)
        base.expertos.filter(status=True).update(status=False)


def copiar_base(origen, nombre, usuario):
    """Base nueva (borrador, versión 1) con los especialistas de `origen` y sin sus claves."""
    from .models import EquipoMarca
    nombre = limpiar(nombre, 150, 'Nombre', True)
    with transaction.atomic():
        nueva = EquipoMarca(nombre=nombre, descripcion=origen.descripcion if origen else '',
                            icono=origen.icono if origen else 'fa fa-people-group',
                            instrucciones=origen.instrucciones if origen else '')
        nueva.save(usuario_id=usuario.id)
        for experto in (expertos_de(origen) if origen else []):
            _crear_experto(nueva, {campo: getattr(experto, campo) for campo in CAMPOS_ESPECIALISTA}, usuario)
    return nueva


def _crear_experto(base, datos, usuario):
    experto = _nuevo_experto(base, datos['rol'])
    for campo in CAMPOS_ESPECIALISTA:
        if campo in datos:
            setattr(experto, campo, datos[campo])
    experto.save(usuario_id=usuario.id)
    return experto


# ----------------------------------------------------------------------------------------------------------------
# Exportar e importar
# ----------------------------------------------------------------------------------------------------------------

def exportar(base):
    """Texto JSON de la base con sus especialistas. Sin claves de IA, sin marcas y sin ningún dato de clientes."""
    datos = {
        'formato': FORMATO, 'version_formato': VERSION_FORMATO,
        'equipo': {campo: getattr(base, campo) for campo in CAMPOS_BASE},
        'expertos': [{campo: getattr(e, campo) for campo in CAMPOS_ESPECIALISTA} for e in expertos_de(base)],
    }
    return json.dumps(datos, ensure_ascii=False, indent=1)


def _texto(datos, clave, maximo, campo, obligatorio=False):
    valor = datos.get(clave, '')
    if valor is not None and not isinstance(valor, str):
        raise ErrorEquipo(f'{campo}: debe ser un texto.')
    return limpiar(valor, maximo, campo, obligatorio)


def validar_importacion(contenido):
    """Convierte los bytes de un archivo exportado en datos limpios o lanza `ErrorEquipo`. Revisa tamaño, formato,
    cantidades, largos, opciones y nombres antes de crear nada; las claves de IA no se importan."""
    if len(contenido) > MAX_BYTES_IMPORTACION:
        raise ErrorEquipo(f'El archivo pesa más de {MAX_BYTES_IMPORTACION // 1024} KB.')
    try:
        datos = json.loads(contenido.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise ErrorEquipo('El archivo no es un JSON válido.')
    if not isinstance(datos, dict) or datos.get('formato') != FORMATO:
        raise ErrorEquipo('Este archivo no es un equipo de marca exportado por la plataforma.')
    if datos.get('version_formato') != VERSION_FORMATO:
        raise ErrorEquipo('La versión del archivo no es compatible.')
    equipo, expertos = datos.get('equipo'), datos.get('expertos')
    if not isinstance(equipo, dict) or not isinstance(expertos, list):
        raise ErrorEquipo('Al archivo le faltan el equipo o sus especialistas.')
    if not 0 < len(expertos) <= MAX_ESPECIALISTAS:
        raise ErrorEquipo(f'El equipo debe tener entre 1 y {MAX_ESPECIALISTAS} especialistas.')
    from .models import ExpertoMarca
    limpio = {'equipo': {
        'nombre': _texto(equipo, 'nombre', 150, 'Nombre del equipo', True),
        'descripcion': _texto(equipo, 'descripcion', LIMITE_TEXTO, 'Descripción'),
        'icono': _icono(equipo.get('icono') or 'fa fa-people-group'),
        'instrucciones': _texto(equipo, 'instrucciones', LIMITE_INSTRUCCIONES_BASE, 'Identidad y reglas'),
    }, 'expertos': []}
    roles = set()
    for posicion, item in enumerate(expertos, 1):
        if not isinstance(item, dict):
            raise ErrorEquipo(f'Especialista {posicion}: formato no válido.')
        rol = str(item.get('rol') or '')
        if not ROL_VALIDO.match(rol):
            raise ErrorEquipo(f'Especialista {posicion}: el rol debe tener solo letras minúsculas, números y guion bajo.')
        if rol in roles:
            raise ErrorEquipo(f'El rol "{rol}" está repetido.')
        roles.add(rol)
        etiqueta = f'Especialista {posicion}'
        ejemplos = item.get('ejemplos', [])
        if not isinstance(ejemplos, list) or len(ejemplos) > MAX_EJEMPLOS:
            raise ErrorEquipo(f'{etiqueta}: máximo {MAX_EJEMPLOS} ejemplos.')
        pares = []
        for ejemplo in ejemplos:
            if not isinstance(ejemplo, dict):
                raise ErrorEquipo(f'{etiqueta}: un ejemplo no tiene el formato correcto.')
            pares.append({'entrada': _texto(ejemplo, 'entrada', LIMITE_EJEMPLO, f'{etiqueta}, ejemplo'),
                          'salida': _texto(ejemplo, 'salida', LIMITE_EJEMPLO, f'{etiqueta}, ejemplo')})
        orden = item.get('orden', posicion)
        if not isinstance(orden, int) or isinstance(orden, bool) or not 0 <= orden <= 1000:
            raise ErrorEquipo(f'{etiqueta}: orden no válido.')
        limpio['expertos'].append({
            'rol': rol, 'orden': orden, 'activo': bool(item.get('activo', True)),
            'nombre': _texto(item, 'nombre', 40, f'{etiqueta}, nombre', True),
            'cargo': _texto(item, 'cargo', 80, f'{etiqueta}, cargo', True),
            'icono': _icono(item.get('icono') or 'fa fa-user'),
            'resumen_salida': _texto(item, 'resumen_salida', 80, f'{etiqueta}, qué entrega'),
            'personalidad': _texto(item, 'personalidad', LIMITE_TEXTO, f'{etiqueta}, personalidad'),
            'proposito': _texto(item, 'proposito', LIMITE_TEXTO, f'{etiqueta}, propósito'),
            'limites': _texto(item, 'limites', LIMITE_TEXTO, f'{etiqueta}, límites'),
            'estructura_salida': _texto(item, 'estructura_salida', LIMITE_TEXTO, f'{etiqueta}, estructura'),
            'nivel_detalle': elegir(item.get('nivel_detalle', 'normal'), dict(ExpertoMarca.DETALLES), f'{etiqueta}, detalle'),
            'estilo': elegir(item.get('estilo', 'equilibrado'), dict(ExpertoMarca.ESTILOS), f'{etiqueta}, estilo'),
            'tipo_modelo': elegir(item.get('tipo_modelo', 'texto'), dict(ExpertoMarca.TIPOS), f'{etiqueta}, tipo de modelo'),
            'modelo': _modelo(item.get('modelo', '')), 'ejemplos': pares,
        })
    return limpio


def importar(contenido, usuario, nombre=None):
    """Crea una base en borrador con el archivo (ya validado). Nunca pisa una existente."""
    from .models import EquipoMarca
    datos = validar_importacion(contenido)
    equipo = datos['equipo']
    if nombre:
        equipo['nombre'] = limpiar(nombre, 150, 'Nombre', True)
    with transaction.atomic():
        base = EquipoMarca(**equipo)
        base.save(usuario_id=usuario.id)
        for item in datos['expertos']:
            _crear_experto(base, item, usuario)
    return base


# ----------------------------------------------------------------------------------------------------------------
# Lo que guarda la marca
# ----------------------------------------------------------------------------------------------------------------

def _datos_de_marca(perfil, base, usuario):
    exigir_ajustar(usuario, perfil)
    if base is None:
        raise ErrorEquipo('Todavía no hay una base de equipo publicada. Avisa al administrador de la plataforma.')


def guardar_marca(perfil, base, post, usuario):
    """Pestaña Marca: descripción y público (los mismos datos de Perfil de empresa, no se duplican) y la voz."""
    _datos_de_marca(perfil, base, usuario)
    descripcion = limpiar(post.get('descripcion_empresa'), 2000, 'Descripción de la marca')
    publico = limpiar(post.get('publico_objetivo'), 1000, 'Público')
    valores = {
        'tono': limpiar(post.get('tono'), 60, 'Tono'),
        'idioma': limpiar(post.get('idioma'), 40, 'Idioma'),
        'palabras_si': limpiar(post.get('palabras_si'), 500, 'Palabras que usamos'),
        'palabras_no': limpiar(post.get('palabras_no'), 500, 'Palabras que evitamos'),
        'usar_emojis': post.get('usar_emojis') == '1',
    }
    from . import marcas
    with transaction.atomic():
        marcas.guardar_identidad(marcas.marca_de(perfil), usuario.id, descripcion=descripcion,
                                 publico_objetivo=publico)
        perfil.refresh_from_db()
        marca_equipo = marca_equipo_para_guardar(perfil, base)
        for campo, valor in valores.items():
            setattr(marca_equipo, campo, valor)
        marca_equipo.save(usuario_id=usuario.id)
    return marca_equipo


REDES_TEXTO = (('instagram', 'Instagram'), ('facebook', 'Facebook'), ('linkedin', 'LinkedIn'), ('tiktok', 'TikTok'),
               ('youtube', 'YouTube'))
LARGOS = (('corto', 'Corto'), ('medio', 'Medio'), ('largo', 'Largo'))
DURACIONES = (('15', '15 segundos'), ('30', '30 segundos'), ('60', '1 minuto'), ('90', '90 segundos'), ('180', '3 minutos'))
SECCIONES = ('publicaciones', 'video', 'imagenes')


def preferencias_de(marca_equipo, seccion):
    """Lo guardado de una sección (publicaciones, video o imagenes), siempre un dict."""
    datos = (marca_equipo.preferencias if marca_equipo is not None else None) or {}
    dato = datos.get(seccion) if isinstance(datos, dict) else None
    return dato if isinstance(dato, dict) else {}


def guardar_preferencias(perfil, base, seccion, post, usuario):
    """Publicaciones, Video o Imágenes: cada sección es un dict dentro de `MarcaEquipo.preferencias`."""
    _datos_de_marca(perfil, base, usuario)
    columnas = {}
    if seccion == 'publicaciones':
        datos = {'estructura': limpiar(post.get('estructura'), 500, 'Estructura'),
                 'llamada_a_la_accion': limpiar(post.get('llamada_a_la_accion'), 300, 'Llamada a la acción'),
                 'redes': {}}
        columnas = {campo: limpiar(post.get(campo), maximo, nombre)
                    for campo, maximo, nombre in (('hashtags', 300, 'Hashtags de la marca'), ('cierre', 200, 'Cierre habitual'))
                    if campo in post}
        for clave, nombre in REDES_TEXTO:
            datos['redes'][clave] = {
                'largo': elegir(post.get(f'largo_{clave}'), dict(LARGOS), f'Largo en {nombre}', vacio=''),
                'hashtags': limpiar(post.get(f'hashtags_{clave}'), 300, f'Hashtags en {nombre}')}
    elif seccion == 'video':
        datos = {'gancho': limpiar(post.get('gancho'), 500, 'Gancho'), 'desarrollo': limpiar(post.get('desarrollo'), 500, 'Desarrollo'),
                 'cierre': limpiar(post.get('cierre_video'), 500, 'Cierre'),
                 'duracion': elegir(post.get('duracion'), dict(DURACIONES), 'Duración', vacio=''),
                 'estilo': limpiar(post.get('estilo'), 100, 'Estilo')}
    elif seccion == 'imagenes':
        datos = {'estilo': limpiar(post.get('estilo'), 100, 'Estilo visual'), 'mostrar': limpiar(post.get('mostrar'), 500, 'Qué mostrar'),
                 'evitar': limpiar(post.get('evitar'), 500, 'Qué no mostrar')}
    else:
        raise ErrorEquipo('Sección no válida.')
    with transaction.atomic():
        marca_equipo = marca_equipo_para_guardar(perfil, base)
        for campo, valor in columnas.items():
            setattr(marca_equipo, campo, valor)
        todas = dict(marca_equipo.preferencias) if isinstance(marca_equipo.preferencias, dict) else {}
        todas[seccion] = datos
        marca_equipo.preferencias = todas
        marca_equipo.save(usuario_id=usuario.id)
    return marca_equipo


def guardar_ajustes(perfil, base, post, usuario):
    """Ajustes de todos los especialistas de la marca (`activo_<rol>`, `detalle_<rol>`, `personalidad_<rol>`,
    `limites_<rol>`, `extra_<rol>`, `ej_entrada_<rol>_N` y `ej_salida_<rol>_N`). Solo se leen los roles de SU base; un
    ajuste igual a la base no deja registro. Los límites de la marca se suman a los de la base, nunca los reemplazan."""
    _datos_de_marca(perfil, base, usuario)
    from .models import AjusteExpertoMarca
    cambios = []
    for experto in expertos_de(base):
        if not experto.activo:
            continue
        rol = experto.rol
        nombre = experto.nombre
        ejemplos = []
        for n in range(MAX_EJEMPLOS_MARCA):
            entrada = limpiar(post.get(f'ej_entrada_{rol}_{n}'), LIMITE_EJEMPLO_MARCA, f'Ejemplo de {nombre}, pedido')
            salida = limpiar(post.get(f'ej_salida_{rol}_{n}'), LIMITE_EJEMPLO_MARCA, f'Ejemplo de {nombre}, respuesta')
            if entrada or salida:
                ejemplos.append({'entrada': entrada, 'salida': salida})
        detalle = elegir(post.get(f'detalle_{rol}'), dict(experto.DETALLES), f'Detalle de {nombre}', vacio='')
        extras = {'personalidad': limpiar(post.get(f'personalidad_{rol}'), LIMITE_EXTRA_MARCA, f'Personalidad de {nombre}'),
                  'limites': limpiar(post.get(f'limites_{rol}'), LIMITE_EXTRA_MARCA, f'Límites de {nombre}'),
                  'ejemplos': ejemplos}
        cambios.append((experto, post.get(f'activo_{rol}') == '1', '' if detalle == experto.nivel_detalle else detalle,
                        limpiar(post.get(f'extra_{rol}'), LIMITE_EXTRA_MARCA, f'Para tu marca ({nombre})'), extras))
    with transaction.atomic():
        marca_equipo = marca_equipo_para_guardar(perfil, base)
        existentes = {a.rol: a for a in marca_equipo.ajustes.filter(status=True)}
        for experto, activo, detalle, extra, extras in cambios:
            ajuste = existentes.get(experto.rol)
            vacio_extras = not (extras['personalidad'] or extras['limites'] or extras['ejemplos'])
            if activo and not detalle and not extra and vacio_extras:
                if ajuste is not None:
                    ajuste.status = False
                    ajuste.save(usuario_id=usuario.id)
                continue
            if ajuste is None:
                ajuste = AjusteExpertoMarca(marca_equipo=marca_equipo, rol=experto.rol)
            ajuste.activo, ajuste.nivel_detalle, ajuste.instrucciones_extra, ajuste.extras = activo, detalle, extra, extras
            ajuste.save(usuario_id=usuario.id)
    return marca_equipo


def marcar_vista(perfil, usuario):
    exigir_ajustar(usuario, perfil)
    marca_equipo = marca_equipo_de(perfil)
    if marca_equipo is not None:
        marca_equipo.version_vista = marca_equipo.equipo.version
        marca_equipo.save(usuario_id=usuario.id)
    return marca_equipo
