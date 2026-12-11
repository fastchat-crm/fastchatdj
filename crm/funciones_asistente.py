"""Asistente IA en dos puertas (lote 1 de `.ai/docs/propuesta_asistente_ia.md`, 10-dic-2026).

- `pestanas_asistente` y `pestanas_automatizaciones`: las pestañas que comparten las pantallas de cada puerta. Cada
  pestaña es la pantalla de siempre en su URL (el lienzo de los menús sigue en `/crm/departamentos_chatbots/`); solo
  sale la que el usuario puede abrir según sus roles (tablas de Seguridad), y la activa siempre.
- `canales_y_modo`: columnas «Modo» y «Canales» de la lista de asistentes, leídas de las cuentas que usan el asistente
  (`SesionWhatsApp.agente_ia`, `modo_bot`, `activo`). No escribe nada.
"""

MODO_PILOTO = 'Piloto automático'
MODO_APAGADO = 'Apagado'

# Qué hace el asistente en una cuenta, según su `modo_bot`: (texto, contesta el asistente).
ATENCION_POR_MODO = {
    'ia': ('Responde el asistente', True),
    'hibrido': ('Menú del chat y luego el asistente', True),
    'tradicional': ('Atiende el menú del chat', False),
    'ninguno': ('Bot apagado', False),
}


def total_asistentes(usuario):
    from .models import AgentesIA
    return AgentesIA.objects.filter(perfil__usuario=usuario, status=True).count()


def total_sistemas(usuario):
    from .permisos_departamento import endpoints_visibles
    return endpoints_visibles(usuario).filter(status=True).count()


def total_menus(usuario):
    from .permisos_departamento import departamentos_visibles
    return departamentos_visibles(usuario).filter(status=True).count()


def total_reglas(usuario):
    from automatizacion.models import Automatizacion
    from whatsapp.permisos_sesion import ve_todo
    reglas = Automatizacion.objects.filter(status=True)
    if not ve_todo(usuario):
        reglas = reglas.filter(usuario=usuario)
    return reglas.count()


PESTANAS_ASISTENTE = (
    ('asistentes', 'Asistentes', 'fa fa-robot', '/crm/entrenamiento/', total_asistentes),
    ('sistemas', 'Sistemas conectados', 'fa fa-plug', '/crm/endpoints_api/', total_sistemas),
)

PESTANAS_AUTOMATIZACIONES = (
    ('menus', 'Menús del chat', 'fa fa-sitemap', '/crm/departamentos_chatbots/', total_menus),
    ('reglas', 'Reglas', 'fa fa-bolt', '/automatizacion/', total_reglas),
)


def _pestanas(usuario, activa, definicion):
    from seguridad.redes import puede_abrir_ruta
    pestanas = []
    for clave, nombre, icono, url, total in definicion:
        if clave != activa and not puede_abrir_ruta(usuario, url):
            continue
        pestanas.append({'clave': clave, 'nombre': nombre, 'icono': icono, 'url': url, 'total': total(usuario),
                         'activa': clave == activa})
    return pestanas


def pestanas_asistente(usuario, activa):
    return _pestanas(usuario, activa, PESTANAS_ASISTENTE)


def pestanas_automatizaciones(usuario, activa):
    return _pestanas(usuario, activa, PESTANAS_AUTOMATIZACIONES)


def canales_y_modo(sesiones):
    """`sesiones`: las cuentas vivas (`status=True`) que tienen el asistente. Devuelve el modo del asistente
    («Piloto automático» si contesta en al menos una cuenta encendida) y un canal por cuenta con lo que hace ahí."""
    canales = []
    for sesion in sesiones:
        texto, contesta = ATENCION_POR_MODO.get(sesion.modo_bot or 'ia', ATENCION_POR_MODO['ia'])
        if not sesion.activo:
            texto, contesta = 'Cuenta en pausa', False
        canales.append({'nombre': sesion.nombre or sesion.numero or 'Cuenta sin nombre', 'proveedor': sesion.proveedor,
                        'atencion': texto, 'contesta': contesta})
    modo = MODO_PILOTO if any(canal['contesta'] for canal in canales) else MODO_APAGADO
    return {'modo': modo, 'piloto': modo == MODO_PILOTO, 'canales': canales}
