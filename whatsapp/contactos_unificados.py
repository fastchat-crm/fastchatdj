"""Contactos de todas las redes: `/contactos/<todas|whatsapp|instagram|facebook|tiktok>/`.

Es el mismo modelo `Contacto` de las pantallas por red (`/whatsapp/contacto/`, `/facebook/contactos/`,
`/instagram/contactos/`, `/tiktok/contactos/`), filtrado por `sesion__proveedor`. El alcance sale siempre
de `permisos_sesion.contactos_historial` (sesiones donde el usuario es dueño o miembro, también las pausadas, que
se ven como historial con «Cuenta pausada»; enviar sigue usando `contactos_visibles`) y ningún filtro lo amplía:
la red, la cuenta y la búsqueda solo restringen. Una red solo se ofrece si el rol abre su pantalla por red de
antes (regla B1). Alta, importación, edición, etiquetas y exportación siguen en la pantalla por red, a la que lleva
cada contacto. La lista se pagina en la base (`POR_PAGINA`), con el paginador arriba y abajo.
"""
from urllib.parse import urlencode

from django.db.models import Q

from . import bandeja
from .permisos_sesion import contactos_historial, sesiones_con_historial
from .banderas import telefono_para_mostrar

PREFIJO = '/contactos/'
TODAS = bandeja.TODAS
REDES = ('whatsapp', 'instagram', 'facebook', 'tiktok')
NOMBRE_RED = bandeja.NOMBRE_RED
ICONO_RED = bandeja.ICONO_RED
PROVEEDORES_DE_RED = {'whatsapp': ('baileys', 'meta'), 'instagram': ('instagram',), 'facebook': ('messenger',),
                      'tiktok': ('tiktok',)}
URL_POR_RED = {'whatsapp': '/whatsapp/contacto/', 'instagram': '/instagram/contactos/',
               'facebook': '/facebook/contactos/', 'tiktok': '/tiktok/contactos/'}
POR_PAGINA = 21
MAXIMO_ID = 2 ** 31 - 1
MAXIMO_BUSQUEDA = 80
ETIQUETAS_POR_CONTACTO = 3



def url_contactos(red, **consulta):
    consulta = {clave: valor for clave, valor in consulta.items() if valor not in (None, '')}
    return f'{PREFIJO}{red}/' + (f'?{urlencode(consulta)}' if consulta else '')


def proveedores_de(redes):
    return [proveedor for red in redes for proveedor in PROVEEDORES_DE_RED[red]]


def redes_con_cuentas(usuario):
    """Redes con al menos una sesión del usuario (también pausada), en el orden de `REDES`. Una consulta por
    petición."""
    if not hasattr(usuario, '_fc_contactos_proveedores'):
        usuario._fc_contactos_proveedores = set(sesiones_con_historial(usuario).values_list('proveedor', flat=True))
    return [red for red in REDES if usuario._fc_contactos_proveedores.intersection(PROVEEDORES_DE_RED[red])]


def redes_abiertas(rutas, redes):
    """Redes de `redes` cuya pantalla por red abre el rol, en el orden de `REDES`."""
    return [red for red in REDES if red in redes and bandeja.puede_abrir(rutas, URL_POR_RED[red])]


def cuentas_de(usuario, redes):
    """Sesiones del usuario de esas redes, también las pausadas, para el filtro por cuenta."""
    return list(sesiones_con_historial(usuario).filter(proveedor__in=proveedores_de(redes))
                .only('id', 'nombre', 'numero', 'proveedor', 'activo').order_by('nombre', 'id'))


def contactos_de(usuario, redes, cuenta=None, criterio=''):
    """Contactos del historial del usuario (`contactos_historial`), restringidos a `redes`, a una cuenta y a una
    búsqueda."""
    consulta = contactos_historial(usuario).filter(sesion__proveedor__in=proveedores_de(redes))
    if cuenta is not None:
        consulta = consulta.filter(sesion_id=cuenta.pk)
    criterio = (criterio or '').strip()[:MAXIMO_BUSQUEDA]
    if criterio:
        consulta = consulta.filter(Q(contacto_nombre__icontains=criterio) | Q(contacto_numero__icontains=criterio))
    return consulta


def texto_cuenta(cuenta):
    return cuenta.nombre or cuenta.numero or f'Cuenta {cuenta.pk}'


def barra(red, abiertas, redes, cuentas, cuenta, criterio, totales):
    """Chips de red (con "Todas" si hay dos o más), filtro por cuenta y búsqueda. `totales`: {red: cantidad}."""
    chips = [{'clave': clave, 'nombre': NOMBRE_RED[clave], 'icono': ICONO_RED[clave], 'activa': clave == red,
              'url': url_contactos(clave), 'total': totales.get(clave)} for clave in abiertas]
    if len(abiertas) > 1:
        chips.insert(0, {'clave': TODAS, 'nombre': NOMBRE_RED[TODAS], 'icono': ICONO_RED[TODAS],
                         'activa': red == TODAS, 'url': url_contactos(TODAS), 'total': sum(totales.values())})
    return {
        'redes': chips if len(abiertas) > 1 else [],
        'red_unica': abiertas[0] if len(abiertas) == 1 else '',
        'nombre_unica': NOMBRE_RED[abiertas[0]] if len(abiertas) == 1 else '',
        'icono_unica': ICONO_RED[abiertas[0]] if len(abiertas) == 1 else '',
        'cuentas': [{'id': c.pk, 'texto': texto_cuenta(c) + ('' if c.activo else ' (pausada)'),
                     'activa': cuenta is not None and c.pk == cuenta.pk}
                    for c in cuentas],
        'criterio': criterio,
        'url_actual': url_contactos(red),
        'filtros': {clave: valor for clave, valor in (('cuenta', cuenta.pk if cuenta else None),
                                                      ('criterio', criterio)) if valor},
        'por_red': [{'clave': clave, 'nombre': NOMBRE_RED[clave], 'icono': ICONO_RED[clave], 'url': URL_POR_RED[clave]}
                    for clave in redes],
    }


def fila(contacto, red_de_proveedor, etiquetas):
    """Datos de una tarjeta de contacto; la red sale del proveedor de su sesión."""
    red = red_de_proveedor.get(contacto.sesion.proveedor, 'whatsapp')
    nombre = contacto.contacto_nombre or contacto.numero_telefono or contacto.contacto_numero
    return {
        'id': contacto.pk, 'nombre': nombre, 'inicial': (nombre or '?').strip()[:1].upper() or '?',
        'detalle': telefono_para_mostrar(contacto) if red == 'whatsapp' else (getattr(contacto, 'telefono_contacto', '') or ''),
        'red': red, 'red_nombre': NOMBRE_RED[red], 'icono': ICONO_RED[red],
        'cuenta': texto_cuenta(contacto.sesion), 'ultimo_mensaje': contacto.ultimo_mensaje or '',
        'fecha': contacto.fecha_ultimo_mensaje, 'opt_out': contacto.opt_out, 'pausada': not contacto.sesion.activo,
        'etiquetas': etiquetas[:ETIQUETAS_POR_CONTACTO], 'mas_etiquetas': max(0, len(etiquetas) - ETIQUETAS_POR_CONTACTO),
        'url': f'{URL_POR_RED[red]}?{urlencode({"id": contacto.pk})}',
    }
