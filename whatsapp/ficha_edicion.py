"""Edición en línea de la ficha del contacto, sin salir de la conversación (bandeja de tres paneles).

`permisos` decide qué bloque ve y edita cada usuario según su rol: el contacto (nombre, teléfono, etiquetas) si su rol
abre la pantalla de contactos de esa red; el asesor asignado solo con vista completa de la cuenta (dueño, supervisor o
superusuario); la etapa si abre el pipeline; el cliente del CRM (correo) si abre Clientes; las citas si abre Citas.
`guardar` valida en el servidor y deja auditoría (`core.funciones.log`). Todo parte de una conversación que
`permisos_sesion.puede_ver_conversacion` deja ver, así un contacto de otra cuenta responde igual que uno inexistente.

El asesor y la etapa no se guardan aquí: la ficha usa las acciones de siempre (`asignar-conversacion` de la bandeja y
`mover_card` de `/whatsapp/pipeline/`), con su aviso al asesor, su mensaje al cliente, su CAPI y sus automatizaciones.
"""
import re

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Q

from . import bandeja, estado_compartido
from .banderas import PROVEEDORES_TELEFONO
from .contactos_unificados import URL_POR_RED

URL_PIPELINE = '/whatsapp/pipeline/'
URL_CLIENTES = '/crm/cliente/'
URL_CITAS = '/agenda/citas/'
MAXIMO_NOMBRE = 255
MAXIMO_ETIQUETA = 80
TTL_FICHA = 10
TTL_VERSION = 60 * 60 * 24
CAMPOS = ('nombre', 'telefono', 'correo', 'etiqueta_agregar', 'etiqueta_quitar')


class ErrorDeDatos(ValueError):
    pass


def red_de(conversacion):
    return bandeja.RED_DE_PROVEEDOR.get(getattr(conversacion.contacto.sesion, 'proveedor', ''), 'whatsapp')


def permisos(usuario, conversacion):
    """Qué puede ver y editar `usuario` en la ficha de esta conversación (ya visible para él)."""
    from .permisos_sesion import es_vista_completa
    rutas = bandeja.rutas_del_usuario(usuario)
    sesion = conversacion.contacto.sesion
    editar_contacto = bandeja.puede_abrir(rutas, URL_POR_RED[red_de(conversacion)])
    return {
        'editar_contacto': editar_contacto,
        'editar_telefono': editar_contacto and sesion.proveedor not in PROVEEDORES_TELEFONO,
        'asesor': es_vista_completa(usuario, sesion),
        'pipeline': bandeja.puede_abrir(rutas, URL_PIPELINE),
        'cliente': bandeja.puede_abrir(rutas, URL_CLIENTES),
        'citas': bandeja.puede_abrir(rutas, URL_CITAS),
    }


def url_ficha_completa(conversacion):
    return f'{URL_POR_RED[red_de(conversacion)]}?id={conversacion.contacto_id}'


def cliente_del_contacto(contacto, usuario):
    """El `Cliente` del CRM vinculado explícitamente a ESTE contacto (`contacto_origen` o un `ClienteOrigen` suyo) que el
    usuario puede ver. Nunca uno encontrado por coincidencia de teléfono con otro contacto."""
    from crm.permisos_cliente import clientes_visibles
    return (clientes_visibles(usuario).filter(status=True)
            .filter(Q(contacto_origen=contacto) | Q(origenes__contacto=contacto, origenes__status=True))
            .distinct().order_by('-fecha_ultima_interaccion', '-id').first())


def _clave_version(contacto_id):
    return f'ficha_contacto:version:{contacto_id}'


def clave_cache(conversacion, usuario):
    """Clave del HTML en la caché local del proceso; la versión del contacto va en el estado compartido, así un guardado
    en un worker invalida la ficha en todos."""
    version = estado_compartido.get(_clave_version(conversacion.contacto_id), 0)
    return f'ficha_contacto:html:{conversacion.pk}:{usuario.pk}:{version}'


def invalidar(contacto_id):
    estado_compartido.incr(_clave_version(contacto_id), ttl=TTL_VERSION)


def _actualizar(contacto, usuario, **campos):
    """Escribe solo esos campos con un UPDATE: nunca pasa por `Contacto.save`, que en un contacto con `canal`
    'whatsapp' reescribe `contacto_numero` y `from_number` (el identificador de mensajería)."""
    from datetime import datetime
    from .models import Contacto
    Contacto.objects.filter(pk=contacto.pk).update(fecha_modificacion=datetime.now(), usuario_modificacion=usuario, **campos)
    for nombre, valor in campos.items():
        setattr(contacto, nombre, valor)


def _nombre(contacto, usuario, valor):
    valor = ' '.join((valor or '').split())
    if not valor:
        raise ErrorDeDatos('Escribe el nombre del contacto.')
    if len(valor) > MAXIMO_NOMBRE:
        raise ErrorDeDatos(f'El nombre admite hasta {MAXIMO_NOMBRE} caracteres.')
    antes = contacto.contacto_nombre or ''
    _actualizar(contacto, usuario, contacto_nombre=valor)
    return antes, valor


def _telefono(contacto, usuario, valor):
    """Teléfono escrito a mano de un contacto de red social: va a `telefono_contacto`, nunca a `numero_telefono`,
    `contacto_numero` ni `from_number` (el PSID o IGSID con el que se responde)."""
    valor = (valor or '').strip()
    digitos = re.sub(r'\D', '', valor)
    if valor and (re.search(r'[^\d\s+()\-.]', valor) or not 8 <= len(digitos) <= 15):
        raise ErrorDeDatos('Escribe el teléfono con el código del país: de 8 a 15 dígitos, por ejemplo +593 99 123 4567.')
    nuevo = f'+{digitos}' if digitos else ''
    antes = contacto.telefono_contacto or ''
    _actualizar(contacto, usuario, telefono_contacto=nuevo)
    return antes, nuevo


def _correo(contacto, usuario, valor):
    cliente = cliente_del_contacto(contacto, usuario)
    if cliente is None:
        raise ErrorDeDatos('Este contacto todavía no es cliente del CRM: regístralo para guardar su correo.')
    valor = (valor or '').strip()
    if valor:
        try:
            validate_email(valor)
        except ValidationError:
            raise ErrorDeDatos('Escribe un correo válido, por ejemplo nombre@empresa.com.')
    antes = cliente.email or ''
    cliente.email = valor
    cliente.save(update_fields=['email'])
    return antes, valor


def _etiqueta_agregar(request, contacto, valor):
    from .models import EtiquetaContacto
    from .permisos_sesion import etiquetas_del_equipo
    valor = (valor or '').strip()
    if valor.isdigit():
        etiqueta = etiquetas_del_equipo(request.user).filter(pk=int(valor)).first()
        if etiqueta is None:
            raise ErrorDeDatos('No encontramos esa etiqueta en tu equipo.')
    else:
        nombre = ' '.join(valor.split())
        if not nombre or len(nombre) > MAXIMO_ETIQUETA:
            raise ErrorDeDatos(f'Escribe el nombre de la etiqueta (hasta {MAXIMO_ETIQUETA} caracteres).')
        etiqueta = etiquetas_del_equipo(request.user).filter(nombre__iexact=nombre).first()
        if etiqueta is None:
            etiqueta = EtiquetaContacto.objects.filter(usuario_creacion=request.user, nombre__iexact=nombre).first()
            if etiqueta is None:
                etiqueta = EtiquetaContacto(nombre=nombre)
            etiqueta.status = True
            etiqueta.save(request=request)
    contacto.etiquetas.add(etiqueta)
    return '', etiqueta.nombre


def _etiqueta_quitar(request, contacto, valor):
    from .permisos_sesion import etiquetas_del_equipo
    etiqueta = etiquetas_del_equipo(request.user).filter(pk=int(valor)).first() if str(valor or '').isdigit() else None
    if etiqueta is None:
        raise ErrorDeDatos('No encontramos esa etiqueta en tu equipo.')
    contacto.etiquetas.remove(etiqueta)
    return etiqueta.nombre, ''


def guardar(request, conversacion, campo, valor):
    """Guarda un campo de la ficha. Devuelve {'campo', 'valor'}; lanza ErrorDeDatos con un texto para la persona."""
    from core.funciones import log
    if campo not in CAMPOS:
        raise ErrorDeDatos('Ese dato no se puede editar desde la ficha.')
    puede = permisos(request.user, conversacion)
    contacto = conversacion.contacto
    if campo == 'correo':
        if not puede['cliente']:
            raise ErrorDeDatos('Tu rol no puede editar clientes del CRM.')
        antes, despues = _correo(contacto, request.user, valor)
    elif not puede['editar_contacto']:
        raise ErrorDeDatos('Tu rol no puede editar contactos de esta red.')
    elif campo == 'nombre':
        antes, despues = _nombre(contacto, request.user, valor)
    elif campo == 'telefono':
        if not puede['editar_telefono']:
            raise ErrorDeDatos('En WhatsApp el número es el del chat y no se cambia desde aquí.')
        antes, despues = _telefono(contacto, request.user, valor)
    elif campo == 'etiqueta_agregar':
        antes, despues = _etiqueta_agregar(request, contacto, valor)
    else:
        antes, despues = _etiqueta_quitar(request, contacto, valor)
    log(f'Ficha del contacto {contacto.pk} (conversación {conversacion.pk}): {campo} «{antes}» → «{despues}»',
        request, 'change', obj=contacto.pk)
    invalidar(contacto.pk)
    return {'campo': campo, 'valor': despues}
