"""Bienvenida del primer ingreso (/bienvenida/): pasos, quién la ve y qué muestra cada paso.

La ve el dueño de una cuenta (`crm.tema_resolucion.calcular_dueno`: tiene sesiones propias, o todavía
no tiene ni sesiones ni equipo) mientras `Usuario.bienvenida_vista` sea False y pueda abrir algún paso.
Se marca vista al terminar o con "Saltar por ahora"; desde la guía del inicio se puede volver a abrir.
Las personas invitadas desde "Tu equipo" nacen con la marca puesta (seguridad/invitaciones.py).

Cada paso sigue la regla de `secure_module` sobre los módulos del usuario (`redes.puede_abrir`):
"Tus redes" y "Tu equipo" piden la pantalla de sesiones, "Tu asistente" el asistente de IA o los
flujos, y "Tu marca" solo ser el dueño (como `tema_resolucion.guardar_colores_marca`). El superusuario no tiene
"Tu equipo": la cuenta de la plataforma puede ser dueña de sesiones de varias empresas y la invitación
sumaría a la persona a todas; su equipo se arma por sesión en Sesiones › Equipo.
"""
import re
from urllib.parse import urlencode

from seguridad.etapas import URL_CONECTAR_REDES
from seguridad.redes import AVISO_PLATAFORMA, CONECTAR, FALTA_CONFIGURAR, PROXIMAMENTE, puede_abrir

URL_BIENVENIDA = '/bienvenida/'
URL_SALTAR = '/bienvenida/saltar/'
URL_PANEL = '/panel/'
URL_BANDEJA = '/conversaciones/'
URL_AGENTE_IA = '/crm/entrenamiento/wizard/'
URL_FLUJOS = '/crm/departamentos_chatbots/'
CLAVE_VOLVER = 'bienvenida_volver'
CLAVE_INVITADOS = 'bienvenida_invitados'
LISTO = 'listo'
PASOS = (
    ('redes', 'Tus redes', 'fa fa-plug'),
    ('marca', 'Tu marca', 'fa fa-palette'),
    ('equipo', 'Tu equipo', 'fa fa-users'),
    ('asistente', 'Tu asistente', 'fa fa-robot'),
)
NOMBRE_RED = {'whatsapp': 'WhatsApp'}
INSIGNIAS = {
    'conectada': {'texto': 'Conectada', 'clase': 'estado-conectado'},
    'falta': {'texto': 'Falta configurar', 'clase': 'estado-pendiente'},
    'sin_permiso': {'texto': 'Sin permiso', 'clase': ''},
    'pronto': {'texto': 'Próximamente', 'clase': ''},
}
_RUTA_VOLVER = re.compile(r'^/bienvenida/(?:[a-z]+/)?$')


def url_paso(paso):
    return f'{URL_BIENVENIDA}{paso}/'


def es_dueno(usuario):
    """Dueño de su cuenta (`tema_resolucion.dueno_del_tema`, con la caché corta del tema)."""
    from crm.tema_resolucion import dueno_del_tema
    return dueno_del_tema(usuario) == usuario.pk


def pasos_disponibles(usuario, permitidas):
    """Claves de PASOS que `usuario` puede abrir, en orden; ninguna si no es el dueño de su cuenta.
    `permitidas`: URLs de sus módulos (`funciones_inicio.urls_permitidas`). El superusuario, todas."""
    if not getattr(usuario, 'is_authenticated', False):
        return []
    todas = usuario.is_superuser
    if not todas and not es_dueno(usuario):
        return []
    conectar = todas or puede_abrir(permitidas, URL_CONECTAR_REDES)
    asistente = todas or puede_abrir(permitidas, URL_AGENTE_IA) or puede_abrir(permitidas, URL_FLUJOS)
    abiertos = {'redes': conectar, 'marca': True, 'equipo': conectar and not todas, 'asistente': asistente}
    return [clave for clave, _nombre, _icono in PASOS if abiertos[clave]]


def debe_ver(usuario, permitidas):
    """Llevar del inicio a la bienvenida: sin la marca de vista, no superusuario y con algún paso."""
    if getattr(usuario, 'bienvenida_vista', True) or usuario.is_superuser:
        return False
    return bool(pasos_disponibles(usuario, permitidas))


def ir_a_bienvenida(usuario, modulos_permitidos_id):
    """Para el inicio: si no la vio, ¿hay que llevarlo a la bienvenida? Solo entonces consulta sus módulos."""
    if getattr(usuario, 'bienvenida_vista', True) or usuario.is_superuser:
        return False
    from seguridad.funciones_inicio import urls_permitidas
    return debe_ver(usuario, urls_permitidas(modulos_permitidos_id))


def marcar_vista(usuario):
    if not usuario.bienvenida_vista:
        usuario.bienvenida_vista = True
        usuario.save(update_fields=['bienvenida_vista'])


def siguiente(disponibles, paso):
    """El paso que sigue a `paso` entre los disponibles, o LISTO si era el último."""
    posicion = disponibles.index(paso)
    return disponibles[posicion + 1] if posicion + 1 < len(disponibles) else LISTO


def ruta_volver(valor):
    """`valor` solo si es una ruta de la bienvenida: nunca otro dominio ni otra pantalla."""
    valor = (valor or '').strip()
    return valor if _RUTA_VOLVER.match(valor) else ''


def flujo_pedido(valor, flujos):
    """El panel de "Conectar una red" que pide ?conectar=, solo si el usuario puede abrirlo."""
    return valor if valor and valor in (flujos or ()) else ''


def recordar_volver(request):
    """Guarda en la sesión el ?volver= de la bienvenida y devuelve el que haya guardado (o '')."""
    volver = ruta_volver(request.GET.get('volver'))
    if volver:
        request.session[CLAVE_VOLVER] = volver
    return ruta_volver(request.session.get(CLAVE_VOLVER))


def en_lista(nombres):
    """'A', 'A y B', 'A, B y C' (con 'e' delante de un sonido i: 'Reels e Historias')."""
    if len(nombres) < 2:
        return ''.join(nombres)
    ultimo = nombres[-1].lower()
    conjuncion = 'e' if ultimo.startswith(('i', 'hi')) and not ultimo.startswith(('hie', 'hia')) else 'y'
    return f"{', '.join(nombres[:-1])} {conjuncion} {nombres[-1]}"


def url_conectar(opcion):
    """Las de OAuth van a su ruta de inicio; las demás abren su panel en la pantalla de sesiones y
    dejan dicho cómo volver a este paso."""
    if opcion.get('enlace'):
        return opcion['enlace']
    consulta = urlencode({'conectar': opcion['flujo'], 'volver': url_paso('redes')})
    return f'{URL_CONECTAR_REDES}?{consulta}'


def tarjetas_de_redes(opciones, conectadas):
    """Una tarjeta por red de `opciones` (`redes.opciones_conectar`, en su orden); las dos de WhatsApp
    (API oficial y QR) van juntas. `conectadas`: redes con cuentas del equipo (`etapas.redes_visibles`)."""
    tarjetas, por_red = [], {}
    for opcion in opciones:
        tarjeta = por_red.get(opcion['red'])
        if tarjeta is None:
            tarjeta = por_red[opcion['red']] = {
                'red': opcion['red'], 'nombre': NOMBRE_RED.get(opcion['red'], opcion['nombre']),
                'icono': opcion['icono'], 'opciones': [], 'capacidades': {}}
            tarjetas.append(tarjeta)
        tarjeta['opciones'].append(opcion)
        for capacidad in opcion['capacidades']:
            previa = tarjeta['capacidades'].get(capacidad['nombre'], False)
            tarjeta['capacidades'][capacidad['nombre']] = previa or capacidad['disponible']
    return [_presentar(tarjeta, tarjeta['red'] in (conectadas or ())) for tarjeta in tarjetas]


def _estado(opciones, conectables, conectada):
    primera = opciones[0]
    if conectada:
        return 'conectada'
    if conectables:
        return ''
    if primera['accion'] == FALTA_CONFIGURAR or primera['aviso'] == AVISO_PLATAFORMA:
        return 'falta'
    if primera['accion'] == PROXIMAMENTE:
        return 'pronto'
    return 'sin_permiso'


def _presentar(tarjeta, conectada):
    opciones = tarjeta['opciones']
    conectables = [opcion for opcion in opciones if opcion['accion'] == CONECTAR]
    primera = opciones[0]
    estado = _estado(opciones, conectables, conectada)
    salida = {
        'red': tarjeta['red'], 'nombre': tarjeta['nombre'], 'icono': tarjeta['icono'],
        'insignia': INSIGNIAS.get(estado), 'tenue': estado == 'pronto',
        'disponibles': [nombre for nombre, si in tarjeta['capacidades'].items() if si],
        'pronto': en_lista([nombre for nombre, si in tarjeta['capacidades'].items() if not si]),
        'resumen': '', 'metodos': [], 'aviso': '', 'nota': '', 'accion': None,
    }
    if len(opciones) > 1:
        salida['metodos'] = [{'nombre': opcion['nombre'].replace(f"{tarjeta['nombre']} ", '', 1),
                              'resumen': opcion['resumen'], 'nota': opcion['nota'], 'url': url_conectar(opcion)}
                             for opcion in conectables]
        salida['aviso'] = '' if conectables else primera['aviso']
        return salida
    salida['resumen'] = primera['resumen']
    if not conectables:
        salida['aviso'] = primera['aviso']
        if primera['accion'] == FALTA_CONFIGURAR and primera.get('configurar'):
            salida['accion'] = {'texto': 'Configurar', 'clase': 'btn-light', 'url': primera['configurar'],
                                'etiqueta': f"Configurar {tarjeta['nombre']}"}
        return salida
    salida['nota'] = '' if conectada else primera['nota']
    if conectada:
        salida['accion'] = {'texto': 'Conectar otra cuenta', 'clase': 'btn-light', 'url': url_conectar(primera),
                            'etiqueta': f"Conectar otra cuenta de {tarjeta['nombre']}"}
    else:
        salida['accion'] = {'texto': 'Conectar', 'clase': 'pi-btn-primario', 'url': url_conectar(primera),
                            'etiqueta': f"Conectar {tarjeta['nombre']}"}
    return salida


def pasos_para_plantilla(disponibles, actual):
    """Píldoras del encabezado: las anteriores a `actual` quedan hechas (y se puede volver a ellas)."""
    nombres = {clave: (nombre, icono) for clave, nombre, icono in PASOS}
    posicion = disponibles.index(actual) if actual in disponibles else len(disponibles)
    return [{'clave': clave, 'nombre': nombres[clave][0], 'icono': nombres[clave][1], 'url': url_paso(clave),
             'actual': indice == posicion, 'hecho': indice < posicion}
            for indice, clave in enumerate(disponibles)]
