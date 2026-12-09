"""Datos del inicio vivo del panel (`templates/seguridad/inicio/`).

Perfil normal: guía "Pon en marcha tu espacio", "Tus redes", lo urgente de hoy y los bloques por
etapa. Perfil administrador: conexiones y actividad de la plataforma. Se apoya en lo que ya calcula
`funciones_inicio` (sesiones del equipo, servicios, etapas y pendientes) y al perfil normal solo le
agrega UNA consulta (`_senales_del_equipo`), sin llamadas externas. El alcance no cambia: sesiones
del equipo (`sesiones_del_equipo`) y lo que creó el propio usuario. Ver .ai/docs/perfiles.md §12.
"""
import logging

from django.core.cache import cache
from django.db.models import Count, Q

from .funciones_inicio import CANAL_DE_PROVEEDOR, CANALES, _en_texto, _fila_sesion
from .redes import PROXIMAS

logger = logging.getLogger(__name__)

TTL_ACTIVIDAD_SEG = 60
ANCLA_REDES = '#redes'
ANCLA_GUIA = '#guia'
URL_CONEXIONES = '/seguridad/conexiones/'
URL_CUENTAS_EN_ESPERA = '/autenticacion/personas/'
URLS_BANDEJA = ('/conversaciones/', '/conversaciones/whatsapp/abiertas/')
URL_CAMPANAS = '/whatsapp/campanas/'

USO_DE_RED = {
    'whatsapp': 'Chats, campañas y plantillas',
    'instagram': 'Mensajes, comentarios y publicaciones',
    'facebook': 'Messenger, comentarios y publicaciones',
    'tiktok': 'Mensajes, comentarios y videos',
}
ICONO_DE_RED = {'facebook': 'fab fa-facebook-f'}
REDES_PROXIMAS = tuple({'clave': red['clave'], 'nombre': red['nombre'], 'icono': red['icono'], 'uso': red['resumen']}
                       for red in PROXIMAS)
ESTADOS_RED = {
    'conectada': ('Conectada', 'ok'),
    'problema': ('Con problemas', 'error'),
    'pendiente': ('Sin terminar de conectar', 'aviso'),
    'pausada': ('En pausa', 'aviso'),
    'sin_conectar': ('Sin conectar', 'neutro'),
    'no_disponible': ('No disponible por ahora', 'neutro'),
    'proximamente': ('Próximamente', 'neutro'),
}

# Pasos de "Pon en marcha tu espacio". Cada uno: clave, icono, título, para qué sirve, cómo se
# nombra dentro de una frase y sus pantallas (URL, texto del botón): se usa la primera que el
# usuario tenga en su menú, y si no tiene ninguna el paso no se ofrece.
PASOS_GUIA = (
    ('canal', 'fa fa-plug', 'Conecta tu primera red',
     'Sin una red conectada no entran mensajes ni salen publicaciones.', 'conectar tu primera red', ()),
    ('marca', 'fa fa-palette', 'Completa el perfil de tu marca',
     'Con tu nombre, tu descripción y tu público, la IA escribe y responde con tu voz.',
     'completar el perfil de tu marca',
     (('/crm/perfil_empresa/', 'Completar el perfil'),)),
    ('asistente', 'fa fa-robot', 'Activa un agente de IA o un flujo',
     'Responde al instante a cualquier hora y pasa la conversación a tu equipo cuando hace falta.',
     'activar un agente de IA o un flujo',
     (('/crm/entrenamiento/wizard/', 'Crear un agente de IA'), ('/crm/centro-ia/', 'Abrir el Centro de IA'),
      ('/crm/entrenamiento/', 'Entrenar un agente de IA'), ('/crm/departamentos_chatbots/', 'Crear un flujo'),
      ('/automatizacion/', 'Crear una automatización'))),
    ('contactos', 'fa fa-address-book', 'Carga tus contactos y etiquétalos',
     'Las etiquetas ordenan a tu público y te dejan enviar cada campaña a quien corresponde.',
     'cargar tus contactos',
     (('/whatsapp/contacto/', 'Cargar contactos'), ('/whatsapp/etiquetas/', 'Crear etiquetas'))),
    ('difusion', 'fa fa-bullhorn', 'Prepara tu primera campaña',
     'Deja lista una campaña o una secuencia de mensajes: lo primero que recibirá tu público.',
     'preparar tu primera campaña',
     (('/whatsapp/campanas/', 'Crear una campaña'), ('/whatsapp/secuencias/', 'Crear una secuencia'))),
    ('equipo', 'fa fa-users', 'Suma a tu equipo y reparte las conversaciones',
     'Agrega a tus asesores en cada cuenta y decide quién atiende, para que nadie quede sin respuesta.',
     'sumar a tu equipo', ()),
)
TEXTO_PASO_HECHO = {
    'marca': 'Ver el perfil',
    'asistente': 'Revisar el asistente',
    'contactos': 'Ver contactos',
    'difusion': 'Ver campañas',
}

ICONOS_CONEXION = {
    'whatsapp': 'fab fa-whatsapp', 'whatsapp_api': 'fab fa-whatsapp', 'whatsapp_qr': 'fa fa-qrcode',
    'meta': 'fab fa-meta', 'instagram': 'fab fa-instagram', 'facebook': 'fab fa-facebook-f',
    'messenger': 'fab fa-facebook-messenger', 'tiktok': 'fab fa-tiktok', 'linkedin': 'fab fa-linkedin-in',
    'youtube': 'fab fa-youtube', 'google': 'fab fa-google', 'x': 'fab fa-x-twitter',
}
ESTADOS_CONEXION = {
    'lista': ('Lista', 'ok'),
    'incompleta': ('Incompleta', 'aviso'),
    'funciona_manual': ('Casi lista', 'aviso'),
    'no_funciona': ('No funciona', 'error'),
    'por_comprobar': ('Sin comprobar', 'neutro'),
    'sin_configurar': ('Sin configurar', 'neutro'),
}
ICONOS_SERVICIO = {
    'bd': 'fa fa-database', 'redis': 'fa fa-bolt', 'pasarela': 'fa fa-qrcode', 'tika': 'fa fa-file-lines',
    'weaviate': 'fa fa-brain', 'meta': 'fab fa-meta',
}


def _plural(cantidad, singular, plural=None):
    return singular if cantidad == 1 else (plural or f'{singular}s')


def _canal_habilitado(canal, confi):
    return any(getattr(confi, campo, False) for campo in canal['campos_config'])


def redes_del_equipo(usuario, sesiones, permitidas, confi):
    """Una tarjeta por red para "Tus redes": estado, cuentas y la acción que el usuario puede hacer.

    Solo mira las sesiones del equipo (`sesiones_del_equipo`). El botón aparece si el tablero de esa
    red está en el menú del usuario; reconectar exige además ser el responsable del canal
    (`_fila_sesion`). Las redes próximas (`REDES_PROXIMAS`, hoy ninguna) van al final como "Próximamente".
    """
    redes = []
    for canal in CANALES:
        url = canal['sesiones'] if canal['sesiones'] in permitidas else ''
        filas = [_fila_sesion(s, usuario, url) for s in sesiones if s.proveedor in canal['proveedores']]
        habilitada = _canal_habilitado(canal, confi)
        conectadas = sum(1 for fila in filas if fila['ok'])
        caidas = [fila for fila in filas if fila['estado'] in ('desconectado', 'error')]
        por_atender = caidas or ([] if conectadas else filas)
        accion, nota = None, ''
        if not filas:
            estado = 'sin_conectar' if habilitada else 'no_disponible'
            detalle = ''
            if habilitada and url:
                accion = {'texto': f"Conectar {canal['nombre']}", 'url': url, 'principal': False}
            elif habilitada:
                nota = 'Pide al responsable de tu equipo que la conecte.'
        else:
            if caidas:
                estado = 'problema'
            elif conectadas:
                estado = 'conectada'
            elif any(fila['estado'] == 'pendiente' for fila in filas):
                estado = 'pendiente'
            else:
                estado = 'pausada'
            total = len(filas)
            if conectadas == total:
                detalle = f"{total} {_plural(total, 'cuenta conectada', 'cuentas conectadas')}"
            else:
                detalle = f"{conectadas} de {total} {_plural(total, 'cuenta conectada', 'cuentas conectadas')}"
            propia = next((fila for fila in por_atender if fila['accion_url']), None)
            if propia:
                accion = {'texto': propia['accion_texto'], 'url': propia['accion_url'], 'principal': True}
            elif url:
                accion = {'texto': 'Ver cuentas', 'url': url, 'principal': False}
            if por_atender and not propia and any(fila['avisar_responsable'] for fila in por_atender):
                nota = 'Avisa al responsable de la cuenta.'
        texto, tono = ESTADOS_RED[estado]
        redes.append({
            'clave': canal['clave'],
            'nombre': canal['nombre'],
            'icono': ICONO_DE_RED.get(canal['clave'], canal['icono']),
            'uso': USO_DE_RED[canal['clave']],
            'estado': estado,
            'estado_texto': texto,
            'tono': tono,
            'total': len(filas),
            'conectadas': conectadas,
            'caidas': len(caidas),
            'detalle': detalle,
            'accion': accion,
            'nota': nota,
            'atencion': [
                {'nombre': fila['nombre'], 'estado_texto': fila['estado_texto'], 'tono': fila['tono'],
                 'ultima_conexion': fila['ultima_conexion']}
                for fila in por_atender[:2]
            ],
            'calidad_baja': any(fila['calidad_baja'] for fila in filas),
        })
    for proxima in REDES_PROXIMAS:
        texto, tono = ESTADOS_RED['proximamente']
        redes.append({
            **proxima, 'estado': 'proximamente', 'estado_texto': texto, 'tono': tono, 'total': 0, 'conectadas': 0,
            'caidas': 0, 'detalle': '', 'accion': None, 'nota': '', 'atencion': [], 'calidad_baja': False,
        })
    return redes


PREFIJO_SENAL = 'tiene_'
SENALES_DE_SESION = ('contactos', 'campanas', 'miembros')
SENALES = ('marca_nombre', 'marca_descripcion', 'marca_publico', 'etiquetas', 'secuencias', 'agentes',
           'automatizaciones', 'flujos', *SENALES_DE_SESION)


def _consulta_de_senales(usuario_id, ids_sesiones):
    """La consulta única de `_senales_del_equipo`, sin ejecutar: una subconsulta EXISTS por señal.

    Contactos, campañas y miembros se miran solo en las sesiones del equipo; flujos, en las del equipo
    o creados por el usuario; etiquetas, secuencias, agentes, automatizaciones y perfil de marca, solo
    los del propio usuario (lo que abre el botón de cada paso). Nunca mira datos de otro equipo.
    """
    from django.contrib.auth import get_user_model
    from django.db.models import Exists, F, OuterRef
    from automatizacion.models import Automatizacion
    from crm.models import AgentesIA, DepartamentoChatBot, PerfilNegocioIA
    from whatsapp.models import Campana, Contacto, EtiquetaContacto, PerfilSesionWhatsApp, SecuenciaWhatsApp
    propio = OuterRef('pk')
    ids = list(ids_sesiones)
    marca = PerfilNegocioIA.objects.filter(usuario=propio)
    de_flujo = Q(usuario_creacion=propio)
    if ids:
        de_flujo |= Q(sesionwhatsapp__in=ids) | Q(sesiones_default__in=ids)
    consultas = {
        'marca_nombre': marca.filter(nombre_empresa__regex=r'\S'),
        'marca_descripcion': marca.filter(descripcion_empresa__regex=r'\S'),
        'marca_publico': marca.filter(publico_objetivo__regex=r'\S'),
        'etiquetas': EtiquetaContacto.objects.filter(usuario_creacion=propio, status=True),
        'secuencias': SecuenciaWhatsApp.objects.filter(usuario_creacion=propio, status=True),
        'agentes': AgentesIA.objects.filter(perfil__usuario=propio, status=True),
        'automatizaciones': Automatizacion.objects.filter(usuario=propio, status=True, activo=True),
        'flujos': DepartamentoChatBot.objects.filter(de_flujo, status=True),
    }
    if ids:
        consultas.update({
            'contactos': Contacto._base_manager.filter(sesion_id__in=ids, status=True),
            'campanas': Campana.objects.filter(sesion_id__in=ids, status=True),
            'miembros': PerfilSesionWhatsApp.objects.filter(sesion_id__in=ids, status=True)
            .exclude(usuario=F('sesion__usuario')),
        })
    anotadas = {f'{PREFIJO_SENAL}{clave}': Exists(consulta) for clave, consulta in consultas.items()}
    return get_user_model().objects.filter(pk=usuario_id).annotate(**anotadas).values(*anotadas)


def _senales_del_equipo(usuario, sesiones):
    """Qué tiene ya el equipo (`SENALES`), en UNA consulta. Sin sesiones, lo del equipo queda en falso."""
    fila = _consulta_de_senales(usuario.pk, [s.pk for s in sesiones]).first() or {}
    return {clave: bool(fila.get(f'{PREFIJO_SENAL}{clave}')) for clave in SENALES}


def _paso(clave, estado, detalle, accion, alterna=None):
    return {'clave': clave, 'estado': estado, 'detalle': detalle, 'accion': accion, 'alterna': alterna}


def _tableros(sesiones, permitidas, confi):
    """Redes cuyo tablero de sesiones puede abrir el usuario: las activas en la plataforma o las que
    el equipo ya usa, y siempre que estén en su menú. Primero las que ya tienen cuentas del equipo."""
    con_cuentas = {CANAL_DE_PROVEEDOR[s.proveedor]['clave'] for s in sesiones if s.proveedor in CANAL_DE_PROVEEDOR}
    tableros = [
        canal for canal in CANALES
        if canal['sesiones'] in permitidas and (_canal_habilitado(canal, confi) or canal['clave'] in con_cuentas)
    ]
    return sorted(tableros, key=lambda canal: canal['clave'] not in con_cuentas)


def _paso_canal(usuario, sesiones, tableros):
    if not tableros:
        return None
    conectadas = [s for s in sesiones if s.activo and s.estado == 'conectado']
    if conectadas:
        total = len(conectadas)
        return _paso('canal', 'hecho', f"Tienes {total} {_plural(total, 'cuenta conectada', 'cuentas conectadas')}.",
                     {'texto': 'Ver mis redes', 'url': ANCLA_REDES})
    alterna = {'texto': 'Ver todas las redes', 'url': ANCLA_REDES} if len(tableros) > 1 else None
    por_terminar = next((s for s in sesiones if s.usuario_id == usuario.pk), None) or next(iter(sesiones), None)
    if por_terminar:
        canal = CANAL_DE_PROVEEDOR.get(por_terminar.proveedor)
        url = canal['sesiones'] if canal in tableros else ANCLA_REDES
        return _paso('canal', 'en_curso', 'Ya hay una cuenta agregada, pero todavía no está conectada.',
                     {'texto': 'Terminar de conectar', 'url': url}, alterna)
    primero = tableros[0]
    return _paso('canal', 'pendiente', '', {'texto': f"Conectar {primero['nombre']}", 'url': primero['sesiones']},
                 alterna)


def _paso_marca(permitidas, senales):
    url = '/crm/perfil_empresa/'
    if url not in permitidas:
        return None
    faltan = [texto for clave, texto in (('marca_nombre', 'el nombre'), ('marca_descripcion', 'la descripción'),
                                         ('marca_publico', 'el público objetivo')) if not senales.get(clave)]
    if not faltan:
        return _paso('marca', 'hecho', 'Nombre, descripción y público objetivo completos.',
                     {'texto': TEXTO_PASO_HECHO['marca'], 'url': url})
    if len(faltan) == 3:
        return _paso('marca', 'pendiente', '', {'texto': 'Completar el perfil', 'url': url})
    return _paso('marca', 'en_curso', f'Falta {_en_texto(faltan)}.', {'texto': 'Completar el perfil', 'url': url})


def _paso_asistente(sesiones, senales, accion):
    activas = [s for s in sesiones if s.activo]
    con_ia = sum(1 for s in activas if s.modo_bot in ('ia', 'hibrido') and s.agente_ia_id
                 and getattr(s.agente_ia, 'status', False))
    if con_ia:
        detalle = (f"Tu agente de IA responde en {con_ia} de {len(activas)} "
                   f"{_plural(len(activas), 'cuenta', 'cuentas')}.")
    elif senales.get('agentes'):
        detalle = 'Ya tienes un agente de IA creado. Actívalo en tus cuentas cuando quieras.'
    elif senales.get('flujos'):
        detalle = 'Ya tienes un flujo creado.'
    elif senales.get('automatizaciones'):
        detalle = 'Ya tienes una automatización activa.'
    else:
        return _paso('asistente', 'pendiente', '', accion)
    return _paso('asistente', 'hecho', detalle, {'texto': TEXTO_PASO_HECHO['asistente'], 'url': accion['url']})


def _paso_contactos(senales, accion):
    if senales.get('contactos') and senales.get('etiquetas'):
        detalle = 'Ya tienes contactos y etiquetas para segmentarlos.'
    elif senales.get('contactos'):
        detalle = 'Ya tienes contactos. Crea etiquetas para segmentarlos.'
    elif senales.get('etiquetas'):
        detalle = 'Ya tienes etiquetas. Cárgales contactos cuando quieras.'
    else:
        return _paso('contactos', 'pendiente', '', accion)
    return _paso('contactos', 'hecho', detalle, {'texto': TEXTO_PASO_HECHO['contactos'], 'url': accion['url']})


def _paso_difusion(senales, accion):
    if senales.get('campanas'):
        detalle = 'Ya tienes al menos una campaña creada.'
    elif senales.get('secuencias'):
        detalle = 'Ya tienes al menos una secuencia creada.'
    else:
        return _paso('difusion', 'pendiente', '', accion)
    return _paso('difusion', 'hecho', detalle, {'texto': TEXTO_PASO_HECHO['difusion'], 'url': accion['url']})


def _paso_equipo(sesiones, tableros, senales):
    if not tableros:
        return None
    url = tableros[0]['sesiones']
    if senales.get('miembros'):
        reparto = sum(1 for s in sesiones if getattr(s, 'auto_asignar_round_robin', False))
        detalle = 'Tu equipo ya atiende contigo.'
        if reparto:
            detalle += f" El reparto automático está activo en {reparto} {_plural(reparto, 'cuenta', 'cuentas')}."
        return _paso('equipo', 'hecho', detalle, {'texto': 'Ver mi equipo', 'url': url})
    detalle = '' if sesiones else 'Primero conecta una red: los asesores se agregan en cada cuenta.'
    return _paso('equipo', 'pendiente', detalle, {'texto': 'Sumar a mi equipo', 'url': url})


def guia_puesta_en_marcha(usuario, sesiones, permitidas, confi, senales=None):
    """Pasos de "Pon en marcha tu espacio" con su estado calculado con datos del equipo.

    Solo ofrece los pasos cuya pantalla está en el menú del usuario. Devuelve los pasos numerados, el
    avance (`hechos` de `total`), el siguiente paso pendiente y `completa`. Las publicaciones no dejan
    registro local, así que el paso de difusión se cumple con una campaña o una secuencia.
    """
    if senales is None:
        senales = _senales_del_equipo(usuario, sesiones)
    tableros = _tableros(sesiones, permitidas, confi)
    pasos = []
    for clave, icono, titulo, para_que, en_frase, pantallas in PASOS_GUIA:
        accion = next(({'texto': texto, 'url': url} for url, texto in pantallas if url in permitidas), None)
        if clave == 'canal':
            paso = _paso_canal(usuario, sesiones, tableros)
        elif clave == 'marca':
            paso = _paso_marca(permitidas, senales)
        elif clave == 'equipo':
            paso = _paso_equipo(sesiones, tableros, senales)
        elif not accion:
            paso = None
        elif clave == 'asistente':
            paso = _paso_asistente(sesiones, senales, accion)
        elif clave == 'contactos':
            paso = _paso_contactos(senales, accion)
        else:
            paso = _paso_difusion(senales, accion)
        if not paso:
            continue
        paso.update({'icono': icono, 'titulo': titulo, 'para_que': para_que, 'en_frase': en_frase,
                     'numero': len(pasos) + 1, 'hecho': paso['estado'] == 'hecho'})
        pasos.append(paso)
    siguiente = next((paso for paso in pasos if not paso['hecho']), None)
    for paso in pasos:
        paso['es_siguiente'] = paso is siguiente
    hechos = sum(1 for paso in pasos if paso['hecho'])
    total = len(pasos)
    return {
        'pasos': pasos,
        'hechos': hechos,
        'total': total,
        'faltan': total - hechos,
        'porcentaje': round(hechos * 100 / total) if total else 0,
        'completa': bool(total) and hechos == total,
        'siguiente': siguiente,
    }


def urgentes_del_equipo(redes, servicios, etapas, pendientes, permitidas):
    """Lo que no puede esperar: red caída, conexión por QR sin señal, ventana de 24 h por vencer,
    conversaciones sin asignar y campañas pausadas o con errores. Sale de lo ya calculado, sin
    consultas. Las plantillas rechazadas no entran: pueden quedar así para siempre y se ven en
    Planificación."""
    urgentes = []
    for red in redes:
        if red['estado'] != 'problema':
            continue
        caidas = red['caidas']
        urgentes.append({
            'clave': f"red_{red['clave']}", 'icono': red['icono'], 'cifra': caidas,
            'texto': f"{_plural(caidas, 'cuenta', 'cuentas')} de {red['nombre']} sin conexión",
            'accion': red['accion'] if red['accion'] and red['accion']['principal'] else None,
            'nota': red['nota'],
        })
    pasarela = (servicios or {}).get('pasarela')
    if pasarela and pasarela['en_uso'] and not pasarela['viva']:
        urgentes.append({
            'clave': 'pasarela', 'icono': 'fa fa-qrcode', 'cifra': None,
            'texto': 'La conexión de WhatsApp por QR no tiene señal', 'accion': None,
            'nota': 'Tus cuentas por QR dependen de este servicio.',
        })
    if pendientes:
        if pendientes['por_vencer'] and pendientes['url_por_vencer']:
            cantidad = pendientes['por_vencer']
            urgentes.append({
                'clave': 'por_vencer', 'icono': 'fa fa-hourglass-half', 'cifra': cantidad,
                'texto': f"{_plural(cantidad, 'conversación', 'conversaciones')} por vencer la ventana de 24 h",
                'accion': {'texto': 'Responder ahora', 'url': pendientes['url_por_vencer']}, 'nota': '',
            })
        if pendientes['sin_asignar']:
            cantidad = pendientes['sin_asignar']
            url = next((u for u in URLS_BANDEJA if u in permitidas), '') or next(
                (canal['url'] for canal in pendientes['por_canal'] if canal['sin_asignar'] and canal['url']), '')
            urgentes.append({
                'clave': 'sin_asignar', 'icono': 'fa fa-user-clock', 'cifra': cantidad,
                'texto': f"{_plural(cantidad, 'conversación', 'conversaciones')} sin asignar",
                'accion': {'texto': 'Abrir la bandeja', 'url': url} if url else None, 'nota': '',
            })
    for etapa in etapas or []:
        if etapa['clave'] != 'publicacion':
            continue
        for item in etapa['items']:
            cantidad = item['valor'].partition(' ')[0]
            if item['tono'] != 'error' or not cantidad.isdigit():
                continue
            urgentes.append({
                'clave': 'campanas', 'icono': 'fa fa-bullhorn', 'cifra': int(cantidad),
                'texto': _plural(int(cantidad), 'campaña pausada o con errores', 'campañas pausadas o con errores'),
                'accion': ({'texto': 'Revisar campañas', 'url': URL_CAMPANAS} if URL_CAMPANAS in permitidas
                           else None),
                'nota': '',
            })
    return urgentes


def bloques_de_etapas(etapas, pendientes):
    """Las etapas de `etapas_del_cliente` listas para pintar: icono, cifras en grande y tres accesos.

    Seguimiento toma sus cifras de `pendientes_del_equipo` (sin conversaciones abiertas no lleva
    cifras: la plantilla lo dice con una frase); las otras, de sus `items`: un valor que empieza con
    número ("2 aprobadas") se parte en cifra y unidad, y uno de texto ("Completo") queda como palabra.
    """
    from .etapas import ICONOS_ETAPAS
    bloques = []
    for etapa in etapas or []:
        cifras, bandejas = [], []
        if etapa['clave'] == 'seguimiento' and pendientes and pendientes['abiertas']:
            cifras = [
                {'valor': pendientes['abiertas'], 'etiqueta': 'Conversaciones abiertas', 'tono': 'neutro'},
                {'valor': pendientes['sin_asignar'], 'etiqueta': 'Sin asignar',
                 'tono': 'aviso' if pendientes['sin_asignar'] else 'neutro'},
                {'valor': pendientes['tuyas'], 'etiqueta': 'Asignadas a ti', 'tono': 'neutro'},
            ]
            if pendientes['por_vencer'] is not None:
                cifras.append({
                    'valor': pendientes['por_vencer'], 'etiqueta': 'Por vencer la ventana de 24 h',
                    'tono': 'aviso' if pendientes['por_vencer'] else 'neutro',
                    'url': pendientes['url_por_vencer'] if pendientes['por_vencer'] else '',
                })
            bandejas = pendientes['por_canal']
        elif etapa['clave'] != 'seguimiento':
            for item in etapa['items']:
                numero, _, unidad = item['valor'].partition(' ')
                es_numero = numero.isdigit()
                cifras.append({
                    'valor': int(numero) if es_numero else item['valor'], 'unidad': unidad if es_numero else '',
                    'etiqueta': item['etiqueta'], 'tono': item['tono'], 'detalle': item['detalle'],
                    'es_palabra': not es_numero,
                })
        for cifra in cifras:
            for campo in ('unidad', 'detalle', 'url'):
                cifra.setdefault(campo, '')
            cifra.setdefault('es_palabra', False)
        bloques.append({
            'clave': etapa['clave'],
            'nombre': etapa['nombre'],
            'descripcion': etapa['descripcion'],
            'icono': ICONOS_ETAPAS.get(etapa['nombre'], 'fa fa-circle'),
            'cifras': cifras,
            'bandejas': bandejas,
            'accion': etapa['accion'],
            'enlaces': etapa['enlaces'][:3],
        })
    return bloques


def _frase_de_portada(guia, urgentes, pendientes):
    if urgentes:
        cantidad = len(urgentes)
        return (f"Hoy hay {cantidad} {_plural(cantidad, 'asunto que no puede', 'asuntos que no pueden')} esperar. "
                'Empieza por ahí.')
    if guia['total'] and not guia['completa']:
        if not guia['hechos']:
            return ('Tu espacio está listo para arrancar. Sigue la guía y en pocos pasos tu marca planifica, '
                    'publica y responde desde aquí.')
        return (f"Llevas {guia['hechos']} de {guia['total']} pasos de tu puesta en marcha. "
                f"Lo siguiente es {guia['siguiente']['en_frase']}.")
    if pendientes and pendientes['abiertas']:
        abiertas = pendientes['abiertas']
        frase = (f"Tu espacio está en marcha: {abiertas} "
                 f"{_plural(abiertas, 'conversación abierta te espera', 'conversaciones abiertas te esperan')}")
        if pendientes['tuyas']:
            frase += f", {pendientes['tuyas']} {_plural(pendientes['tuyas'], 'asignada', 'asignadas')} a ti"
        return frase + '.'
    if pendientes:
        return 'Tu espacio está en marcha y no hay conversaciones abiertas. Buen momento para planificar lo que sigue.'
    return 'Este es tu trabajo de hoy, de la planificación al seguimiento.'


def _frase_de_redes(redes):
    con_cuentas = [red for red in redes if red['total']]
    if not con_cuentas:
        return 'Conecta las redes donde está tu público: cada una suma su bandeja, sus comentarios y sus campañas.'
    total = len(con_cuentas)
    por_atender = sum(1 for red in con_cuentas if red['estado'] != 'conectada')
    if por_atender:
        return (f"Tu equipo usa {total} {_plural(total, 'red', 'redes')} y {por_atender} "
                f"{_plural(por_atender, 'necesita', 'necesitan')} atención.")
    if total == 1:
        return 'Tu equipo usa 1 red y está en línea.'
    return f'Tu equipo usa {total} redes y todas están en línea.'


def inicio_del_equipo(usuario, sesiones, permitidas, confi, servicios, etapas, pendientes=None, senales=None):
    """Todo lo que pinta `seguridad/inicio/normal.html` además de lo que ya arma la vista.

    Recibe lo ya calculado (`servicios_del_equipo`, `etapas_del_cliente`, `pendientes_del_equipo`) y
    solo agrega la consulta de `_senales_del_equipo`.
    """
    redes = redes_del_equipo(usuario, sesiones, permitidas, confi)
    guia = guia_puesta_en_marcha(usuario, sesiones, permitidas, confi, senales)
    urgentes = urgentes_del_equipo(redes, servicios, etapas, pendientes, permitidas)
    bloques = bloques_de_etapas(etapas, pendientes)
    seguimiento = next((bloque for bloque in bloques if bloque['clave'] == 'seguimiento'), None)
    if guia['siguiente']:
        accion = guia['siguiente']['accion']
        secundaria = {'texto': 'Ver la guía', 'url': ANCLA_GUIA}
    else:
        principal = seguimiento or (bloques[0] if bloques else None)
        accion = principal['accion'] if principal else None
        otro = next((bloque for bloque in bloques if bloque is not principal), None)
        secundaria = otro['accion'] if otro else None
    return {
        'redes': redes,
        'redes_frase': _frase_de_redes(redes),
        'guia': guia,
        'urgentes': urgentes,
        'etapas': bloques,
        'frase': _frase_de_portada(guia, urgentes, pendientes),
        'accion': accion,
        'secundaria': secundaria,
    }


def _ruta_existe(ruta):
    from django.urls import Resolver404, resolve
    try:
        resolve(ruta)
    except Resolver404:
        return False
    return True


def conexiones_de_plataforma():
    """Credenciales de cada red cargadas en la plataforma, según `seguridad.conexiones` (si ya existe).

    Sin ese módulo, o si falla, devuelve `disponible=False` y la plantilla invita a configurarlas.
    """
    vacio = {'disponible': False, 'lista': [], 'listas': 0, 'incompletas': 0, 'faltan': 0, 'total': 0,
             'url': URL_CONEXIONES if _ruta_existe(URL_CONEXIONES) else ''}
    try:
        from seguridad.conexiones import resumen_conexiones
    except ImportError:
        return vacio
    try:
        crudas = list(resumen_conexiones() or [])
    except Exception:
        logger.exception('No se pudo leer el resumen de conexiones de la plataforma')
        return vacio
    lista = []
    for cruda in crudas:
        estado = cruda.get('estado') if cruda.get('estado') in ESTADOS_CONEXION else 'sin_configurar'
        texto, tono = ESTADOS_CONEXION[estado]
        clave = str(cruda.get('clave') or '')
        lista.append({
            'clave': clave,
            'nombre': cruda.get('nombre') or clave or 'Conexión',
            'icono': ICONOS_CONEXION.get(clave.lower(), 'fa fa-plug'),
            'estado': estado,
            'estado_texto': texto,
            'tono': tono,
            'detalle': cruda.get('detalle') or '',
            'url': cruda.get('url') or '',
        })
    if not lista:
        return vacio
    return {
        'disponible': True,
        'lista': lista,
        'listas': sum(1 for c in lista if c['estado'] == 'lista'),
        'incompletas': sum(1 for c in lista if c['estado'] == 'incompleta'),
        'faltan': sum(1 for c in lista if c['estado'] == 'sin_configurar'),
        'total': len(lista),
        'url': vacio['url'],
    }


def actividad_de_plataforma():
    """Canales por red y cuentas que esperan acceso al panel (caché 60 s). Complementa
    `resumen_plataforma`: dos consultas agregadas, sin datos personales."""
    datos = cache.get('inicio_actividad_plataforma')
    if datos is not None:
        return datos
    from django.contrib.auth import get_user_model
    from whatsapp.models import SesionWhatsApp
    por_red = {canal['clave']: {'clave': canal['clave'], 'nombre': canal['nombre'],
                                'icono': ICONO_DE_RED.get(canal['clave'], canal['icono']),
                                'total': 0, 'conectados': 0, 'con_problema': 0} for canal in CANALES}
    filas = SesionWhatsApp.objects.filter(status=True).values('proveedor').annotate(
        total=Count('id'),
        conectados=Count('id', filter=Q(activo=True, estado='conectado')),
        con_problema=Count('id', filter=Q(activo=True, estado__in=('desconectado', 'error'))),
    )
    for fila in filas:
        canal = CANAL_DE_PROVEEDOR.get(fila['proveedor'])
        if not canal:
            continue
        for campo in ('total', 'conectados', 'con_problema'):
            por_red[canal['clave']][campo] += fila[campo]
    redes = list(por_red.values())
    for red in redes:
        red['porcentaje'] = round(red['conectados'] * 100 / red['total']) if red['total'] else 0
    datos = {
        'redes': redes,
        'en_espera': get_user_model().objects.filter(is_active=True, is_staff=False, is_superuser=False).count(),
    }
    cache.set('inicio_actividad_plataforma', datos, TTL_ACTIVIDAD_SEG)
    return datos


def inicio_de_plataforma(servicios, resumen, procesos, permitidas):
    """Todo lo que pinta `seguridad/inicio/administrador.html` además de lo que ya arma la vista."""
    lista = [{**servicio, 'icono': ICONOS_SERVICIO.get(servicio['clave'], 'fa fa-server')} for servicio in servicios]
    caidos = [servicio for servicio in lista if servicio['ok'] is False]
    en_linea = sum(1 for servicio in lista if servicio['ok'])
    conexiones = conexiones_de_plataforma()
    actividad = actividad_de_plataforma()
    if caidos:
        cantidad = len(caidos)
        frase = (f"{cantidad} {_plural(cantidad, 'servicio no responde', 'servicios no responden')}. "
                 f"{_plural(cantidad, 'Revísalo', 'Revísalos')} antes de seguir.")
    elif conexiones['disponible'] and conexiones['listas'] < conexiones['total']:
        faltan = conexiones['total'] - conexiones['listas']
        frase = (f"Los servicios responden. {_plural(faltan, 'Falta', 'Faltan')} {faltan} "
                 f"{_plural(faltan, 'conexión', 'conexiones')} por dejar {_plural(faltan, 'lista', 'listas')}.")
    else:
        frase = 'Los servicios responden. Este es el estado de la plataforma en este momento.'
    return {
        'servicios': lista,
        'en_linea': en_linea,
        'caidos': len(caidos),
        'sin_configurar': sum(1 for servicio in lista if servicio['ok'] is None),
        'total': len(lista),
        'conexiones': conexiones,
        'actividad': actividad,
        'url_en_espera': URL_CUENTAS_EN_ESPERA if URL_CUENTAS_EN_ESPERA in permitidas else '',
        'frase': frase,
        'fallos': procesos['total'] if procesos else 0,
    }
