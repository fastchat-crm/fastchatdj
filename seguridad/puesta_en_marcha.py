"""Puesta en marcha de la plataforma: qué falta activar para que los clientes usen cada cosa.

Pedido del dueño (2026-11-28, "Lista de puesta en marcha"): en el inicio del perfil Administrador, el avance
("5 de 10 listas") y una fila por cosa que hay que activar (cada red, la clave de IA de uso general, la de imágenes y
los precios), con lo que falta en palabras simples y un botón a la pantalla exacta donde se activa.

Reglas:
- Solo lo que se calcula con datos ya guardados: nunca llama a Meta, TikTok, LinkedIn, Google, al proveedor de IA ni
  al servicio de WhatsApp Web. Lo que no se puede saber sin llamar afuera (la conexión nunca se probó, un trámite en
  revisión, el servicio sin aviso de vida) sale como "Por revisar" con el enlace a donde se comprueba.
- Lee con las funciones públicas de `seguridad/conexiones.py` y `crm/claves_defecto.py`; no escribe nada.
- Sin datos de ningún cliente en particular: de los clientes solo sale el conteo de quienes tienen encendida la IA de
  la plataforma.
- Una función pura por capacidad (`capacidad_*`), que recibe lo ya leído y devuelve su fila; `calcular()` hace las
  lecturas, cada una a prueba de fallos, y ordena: primero lo que falta y, dentro, lo que frena a más clientes.
- Las filas de Meta (WhatsApp API oficial, Instagram y Facebook) salen del veredicto de la pestaña Estado de Meta
  (`seguridad/estado_meta.py`, en `red['estado_meta']`): así el inicio, la Puesta en marcha y la pestaña dicen lo mismo.
"""
import logging

from django.db import transaction

from seguridad.conexiones import AYUDA_ESTADO, terminos_con_ayuda
from seguridad.estado_meta import CAUSAS_DE_LA_APP

logger = logging.getLogger(__name__)

LISTA, FALTA, REVISAR, MANUAL = 'lista', 'falta', 'revisar', 'manual'
TEXTO_ESTADO = {LISTA: 'Lista', FALTA: 'Falta', REVISAR: 'Por revisar', MANUAL: 'Casi lista'}
ICONO_ESTADO = {LISTA: 'fa fa-circle-check', FALTA: 'fa fa-circle-xmark', REVISAR: 'fa fa-circle-question',
                MANUAL: 'fa fa-circle-exclamation'}
ORDEN_ESTADO = {FALTA: 0, MANUAL: 1, REVISAR: 2, LISTA: 3}

VER_PASOS, CONFIGURAR, REGISTRAR_CLAVE, ABRIR = 'Ver pasos', 'Configurar', 'Registrar clave', 'Abrir'
REGISTRAR_CREDENCIALES = 'Registrar credenciales'

URL_CONEXIONES = '/seguridad/conexiones/'
URL_CREDENCIAL_META = '/seguridad/conexiones/?red=meta&sub=credenciales'
URL_CANALES = '/seguridad/configuracion/#canales'
URL_ELEGIR_CLAVE = '/crm/centro-ia/parametros/#ciaClavesDefecto'
URL_REGISTRAR_CLAVE = '/crm/centro-ia/claves/#ciaClavesPlataforma'
URL_PRECIOS = '/crm/centro-ia/modelos/'
SOLO_SUPERUSUARIO = 'Lo activa un superusuario desde Conexiones de la plataforma.'
SOLO_SUPERUSUARIO_SITIO = 'La enciende un superusuario desde Configuración del sitio.'
MAXIMO_NOMBRES = 2

# Redes de la plataforma, de la que frena a más clientes a la que menos: (clave, nombre, icono, qué permite, app de
# `seguridad/conexiones.py`, interruptor de `canales_activos` o None, webhook propio de la app de Meta o '').
REDES = (
    ('whatsapp_api', 'WhatsApp API oficial', 'fab fa-whatsapp',
     'Los clientes conectan su número oficial con un clic y envían plantillas y campañas sin riesgo de bloqueo.',
     'meta', 'whatsapp_api', 'Webhook de WhatsApp'),
    ('whatsapp_qr', 'WhatsApp Web', 'fab fa-whatsapp',
     'Los clientes vinculan un teléfono con un código QR, como en WhatsApp Web.', None, 'whatsapp_qr', ''),
    ('instagram', 'Instagram', 'fab fa-instagram',
     'Los clientes conectan su cuenta profesional: mensajes, comentarios y publicaciones.',
     'meta', 'instagram', 'Webhook de Instagram'),
    ('facebook', 'Facebook', 'fab fa-facebook-f',
     'Los clientes conectan su página: Messenger, comentarios y publicaciones.', 'meta', 'messenger',
     'Webhook de Messenger'),
    ('tiktok', 'TikTok', 'fab fa-tiktok',
     'Los clientes conectan su cuenta de empresa para publicar videos y, con el acceso beta, responder mensajes.',
     'tiktok', 'tiktok', ''),
    ('linkedin', 'LinkedIn', 'fab fa-linkedin-in',
     'Los clientes conectan la página de su empresa para publicar y responder comentarios.', 'linkedin', None, ''),
    ('youtube', 'YouTube', 'fab fa-youtube',
     'Los clientes conectan su cuenta de YouTube para subir videos y responder comentarios.', 'youtube', None, ''),
)
PRIORIDAD = {'ia_general': 100, 'whatsapp_api': 90, 'whatsapp_qr': 85, 'instagram': 80, 'facebook': 75,
             'ia_imagenes': 50, 'tiktok': 45, 'linkedin': 40, 'youtube': 35, 'precios': 30}
NOMBRE_APP = {'meta': 'Meta', 'tiktok': 'TikTok', 'linkedin': 'LinkedIn', 'youtube': 'YouTube'}
# Filas de la app de Meta y las capacidades de `seguridad/estado_meta.py` de las que salen: el veredicto se calcula una
# sola vez allí y esta lista lo traduce a sus estados.
CAPACIDADES_META = {'whatsapp_api': ('whatsapp', 'un_clic'), 'instagram': ('instagram',), 'facebook': ('paginas',)}
DE_CAPACIDAD = {'listo': LISTA, 'opcional': LISTA, 'pendiente': MANUAL, 'no_funciona': FALTA,
                'sin_comprobar': REVISAR, 'espera': REVISAR}


def _problema(estado, texto, url, boton):
    return {'estado': estado, 'texto': texto, 'url': url, 'boton': boton}


def _fila(clave, nombre, icono, permite, problemas, url_lista, nota=''):
    """Fila de una capacidad: su estado es el peor de sus problemas y el botón lleva a resolver el primero."""
    problemas = sorted(problemas, key=lambda p: ORDEN_ESTADO[p['estado']])
    estado = problemas[0]['estado'] if problemas else LISTA
    primero = problemas[0] if problemas else {'url': url_lista, 'boton': ABRIR}
    return {
        'clave': clave, 'nombre': nombre, 'icono': icono, 'permite': permite, 'estado': estado,
        'estado_texto': TEXTO_ESTADO[estado], 'estado_icono': ICONO_ESTADO[estado],
        'estado_ayuda': AYUDA_ESTADO[TEXTO_ESTADO[estado]],
        'falta': ' '.join(p['texto'] for p in problemas[:MAXIMO_NOMBRES]),
        'url': primero['url'], 'boton': primero['boton'], 'principal': estado != LISTA,
        'nota': nota, 'prioridad': PRIORIDAD.get(clave, 0),
        'terminos': terminos_con_ayuda(*(p['texto'] for p in problemas[:MAXIMO_NOMBRES])),
    }


def _lista_de_nombres(nombres):
    nombres = [n for n in nombres if n]
    visibles = nombres[:MAXIMO_NOMBRES]
    resto = len(nombres) - len(visibles)
    if resto:
        return ', '.join(visibles) + f' y {resto} más'
    return ' y '.join(visibles)


def _url_conexiones(app, sub=''):
    return f'{URL_CONEXIONES}?red={app}' + (f'&sub={sub}' if sub else '')


def _problemas_de_app(app, red, puede_conexiones):
    """Lo que falta de la app de una red en Conexiones de la plataforma: credenciales, trámites y última prueba."""
    nombre_app = NOMBRE_APP.get(app, app)
    if red is None:
        return [_problema(REVISAR, 'No se pudo leer su estado en Conexiones de la plataforma.',
                          _url_conexiones(app), VER_PASOS)]
    problemas = []
    credenciales = red.get('credenciales') or {}
    url_credenciales = URL_CREDENCIAL_META if app == 'meta' else _url_conexiones(app, 'credenciales')
    if credenciales.get('ilegible'):
        problemas.append(_problema(FALTA, 'Hay un secreto guardado que ya no se puede leer: vuelve a registrarlo.',
                                   url_credenciales, REGISTRAR_CREDENCIALES))
    elif not credenciales.get('completas'):
        problemas.append(_problema(FALTA, f'Faltan las credenciales de la app de {nombre_app}.', url_credenciales,
                                   REGISTRAR_CREDENCIALES))
    pendientes = [i for i in red.get('comprobacion') or () if i.get('origen') == 'manual' and i.get('obligatorio')
                  and i.get('estado') != 'ok']
    faltan = [i for i in pendientes if i.get('estado') != 'revision']
    if faltan:
        rechazados = [i for i in faltan if i.get('estado') == 'rechazado']
        texto = (f'{nombre_app} rechazó: {_lista_de_nombres([i["texto"] for i in rechazados])}.' if rechazados else
                 ('Falta un trámite: ' if len(faltan) == 1 else f'Faltan {len(faltan)} trámites: ')
                 + _lista_de_nombres([i['texto'] for i in faltan]) + '.')
        problemas.append(_problema(FALTA, texto, _url_conexiones(app, faltan[0].get('destino') or 'tramites'),
                                   VER_PASOS))
    elif pendientes:
        problemas.append(_problema(REVISAR, f'En revisión por {nombre_app}: '
                                   + _lista_de_nombres([i['texto'] for i in pendientes]) + '.',
                                   _url_conexiones(app, 'tramites'), VER_PASOS))
    prueba = (red.get('prueba') or {})
    if prueba.get('automatica') and credenciales.get('completas'):
        ultima = prueba.get('ultima')
        if not ultima:
            problemas.append(_problema(REVISAR, 'Todavía no se probó la conexión.', _url_conexiones(app, 'prueba'),
                                       VER_PASOS))
        elif ultima.get('vencida'):
            problemas.append(_problema(REVISAR, 'Las credenciales cambiaron después de la última prueba.',
                                       _url_conexiones(app, 'prueba'), VER_PASOS))
        elif ultima.get('resultado') == 'sin_comprobar':
            problemas.append(_problema(REVISAR, 'La última prueba no pudo comprobar la conexión'
                                       + (f": {ultima['motivo']}" if ultima.get('motivo') else '.'),
                                       _url_conexiones(app, 'prueba'), VER_PASOS))
        elif not ultima.get('ok'):
            cuando = ultima['fecha'].strftime('%d/%m/%Y') if ultima.get('fecha') else ''
            problemas.append(_problema(FALTA, f'La última prueba falló{" el " + cuando if cuando else ""}.',
                                       _url_conexiones(app, 'prueba'), VER_PASOS))
    if not puede_conexiones:
        for problema in problemas:
            problema['url'] = ''
    return problemas


def _problema_interruptor(canal_activo, puede_editar):
    """La red apagada en Configuración del sitio. Solo el superusuario la enciende
    (`view_configuracion.puede_editar_configuracion`): a los demás no se les da un botón que no les sirve."""
    if canal_activo is not False:
        return []
    problema = _problema(FALTA, 'Está apagada en Configuración del sitio.', URL_CANALES if puede_editar else '',
                         CONFIGURAR)
    problema['sitio'] = True
    return [problema]


def _nota_sin_permiso(problemas):
    """Si algo de lo que falta no tiene botón para quien mira, dice quién lo activa y dónde."""
    sin_boton = [p for p in problemas if not p['url']]
    if not sin_boton:
        return ''
    return SOLO_SUPERUSUARIO_SITIO if all(p.get('sitio') for p in sin_boton) else SOLO_SUPERUSUARIO


def _url_de_accion(accion):
    """Dónde lleva el botón de una capacidad de Meta: el campo de Credenciales en modo edición, otra pestaña de Meta o
    otra pantalla. Lo que se hace en la consola de Meta se explica en la pestaña Estado, que tiene ese enlace."""
    if not accion:
        return _url_conexiones('meta')
    if accion['tipo'] == 'editar':
        return f"{URL_CREDENCIAL_META}&editar={accion['destino']}"
    if accion['tipo'] == 'sub':
        return _url_conexiones('meta', accion['destino'])
    if accion['tipo'] == 'url':
        return accion['destino']
    return _url_conexiones('meta')


def _problemas_de_meta(clave, red):
    """Lo que falta de una fila de Meta, tomado del veredicto ya calculado (`red['estado_meta']`)."""
    estado_meta = (red or {}).get('estado_meta')
    if not estado_meta:
        return [_problema(REVISAR, 'No se pudo leer su estado en Conexiones de la plataforma.',
                          _url_conexiones('meta'), VER_PASOS)]
    capacidades = {c['clave']: c for c in estado_meta.get('capacidades') or ()}
    if not capacidades:
        return [_problema(FALTA, 'Faltan las credenciales de la app de Meta.', URL_CREDENCIAL_META,
                          REGISTRAR_CREDENCIALES)]
    problemas = []
    nombres = CAPACIDADES_META[clave]
    whatsapp = capacidades.get('whatsapp') or {}
    if whatsapp.get('estado') == 'no_funciona' and whatsapp.get('causa') in CAUSAS_DE_LA_APP:
        nombres = ('whatsapp',)
    for nombre in nombres:
        capacidad = capacidades.get(nombre)
        if not capacidad or DE_CAPACIDAD.get(capacidad['estado'], REVISAR) == LISTA:
            continue
        accion = capacidad.get('accion')
        boton = accion['texto'] if accion and accion['tipo'] == 'editar' else VER_PASOS
        problemas.append(_problema(DE_CAPACIDAD.get(capacidad['estado'], REVISAR), capacidad['motivo'],
                                   _url_de_accion(accion), boton))
    return problemas


def capacidad_red(definicion, red, canal_activo, puede_conexiones=True):
    """Fila de una red que usa una app de la plataforma (WhatsApp API oficial, Instagram, Facebook, TikTok, LinkedIn y
    YouTube). `red`: la red de `conexiones.contexto_pantalla()['redes']` (None si no se pudo leer). `canal_activo`: su
    interruptor de Configuración del sitio, o None si no tiene. Las de Meta salen del veredicto de la pestaña Estado."""
    clave, nombre, icono, permite, app, _canal, _webhook = definicion
    problemas = _problema_interruptor(canal_activo, puede_conexiones)
    if app == 'meta':
        propios = _problemas_de_meta(clave, red)
        if not puede_conexiones:
            for problema in propios:
                problema['url'] = ''
        problemas += propios
    else:
        problemas += _problemas_de_app(app, red, puede_conexiones)
    return _fila(clave, nombre, icono, permite, problemas, _url_conexiones(app) if puede_conexiones else '',
                 _nota_sin_permiso(problemas))


def capacidad_whatsapp_web(definicion, canal_activo, servicios, puede_conexiones=True):
    """WhatsApp Web (Baileys): su interruptor y el aviso de vida que el servicio dejó guardado. No consulta al
    servicio: si no hay aviso, queda "Por revisar" con el enlace a la pestaña que sí lo comprueba."""
    clave, nombre, icono, permite, _app, _canal, _webhook = definicion
    url = _url_conexiones('baileys') if puede_conexiones else ''
    servicios = servicios or {}
    problemas = _problema_interruptor(canal_activo, puede_conexiones)
    if not problemas and not servicios.get('disponible'):
        problemas.append(_problema(REVISAR, 'No se pudo leer el aviso de vida del servicio.', url, VER_PASOS))
    elif not problemas and not servicios.get('nodo_vivo'):
        problemas.append(_problema(REVISAR, 'El servicio de WhatsApp Web no avisó en los últimos minutos que está '
                                   'en marcha.', url, VER_PASOS))
    return _fila(clave, nombre, icono, permite, problemas, url, _nota_sin_permiso(problemas))


def _clientes(n):
    return '1 cliente' if n == 1 else f'{n} clientes'


def capacidad_ia_general(elegida, id_guardado, respaldo, clientes_encendidos, sin_cupo=False):
    """Clave de IA de uso general. `elegida`/`respaldo`: `claves_defecto.describir()` de la elegida (si sirve) y de la
    que se usa por la regla de siempre; `id_guardado`: el id elegido aunque ya no sirva."""
    problemas = []
    if elegida and sin_cupo:
        problemas.append(_problema(FALTA, 'La clave elegida llegó al cupo del proveedor y quedó en pausa: elige otra.',
                                   URL_ELEGIR_CLAVE, CONFIGURAR))
    elif not elegida and id_guardado is not None:
        problemas.append(_problema(FALTA, 'La clave elegida ya no sirve: está desactivada o se eliminó. Elige otra.',
                                   URL_ELEGIR_CLAVE, CONFIGURAR))
    elif not elegida and respaldo:
        problemas.append(_problema(REVISAR, f'No elegiste una: se usa {respaldo["proveedor"]} · '
                                   f'{respaldo["modelo"]} por la regla de siempre.', URL_ELEGIR_CLAVE, CONFIGURAR))
    elif not elegida:
        problemas.append(_problema(FALTA, 'No hay ninguna clave: los asistentes no pueden responder.',
                                   URL_REGISTRAR_CLAVE, REGISTRAR_CLAVE))
    if clientes_encendidos and problemas and problemas[0]['estado'] == FALTA:
        problemas[0]['texto'] += f' Afecta a {_clientes(clientes_encendidos)} con la IA de la plataforma encendida.'
    nota = (f'{_clientes(clientes_encendidos)} con la IA de la plataforma encendida.' if clientes_encendidos
            else 'Ningún cliente tiene encendida la IA de la plataforma.')
    fila = _fila('ia_general', 'Clave de IA de uso general', 'fa fa-robot',
                 'Los asistentes responden conversaciones con la clave de la plataforma.', problemas,
                 URL_ELEGIR_CLAVE, nota)
    if clientes_encendidos and fila['estado'] == FALTA:
        fila['prioridad'] += clientes_encendidos
    return fila


def capacidad_ia_imagenes(elegida, id_guardado, hay_opciones):
    """Clave de imágenes. `hay_opciones`: existe alguna clave global activa de un modelo que genera imágenes."""
    problemas = []
    if not elegida and id_guardado is not None:
        problemas.append(_problema(FALTA, 'La clave elegida ya no sirve: está desactivada, se eliminó o su modelo no '
                                   'genera imágenes. Elige otra.', URL_ELEGIR_CLAVE, CONFIGURAR))
    elif not elegida and not hay_opciones:
        problemas.append(_problema(FALTA, 'Falta registrar una clave de un modelo que genere imágenes.',
                                   URL_REGISTRAR_CLAVE, REGISTRAR_CLAVE))
    elif not elegida:
        problemas.append(_problema(FALTA, 'Falta elegir cuál de tus claves genera las imágenes.', URL_ELEGIR_CLAVE,
                                   CONFIGURAR))
    return _fila('ia_imagenes', 'Clave de imágenes', 'fa fa-image',
                 'Los clientes generan imágenes para sus publicaciones con la IA.', problemas, URL_ELEGIR_CLAVE)


def capacidad_precios(faltan):
    """Precios de los modelos en uso. `faltan`: los de `view_centro_ia_claves.modelos_sin_precio()` (None si no se pudo
    leer)."""
    problemas = []
    if faltan is None:
        problemas.append(_problema(REVISAR, 'No se pudo leer qué modelos se usaron.', URL_PRECIOS, CONFIGURAR))
    elif faltan:
        modelos = [f['modelo'] for f in faltan]
        visibles = ', '.join(modelos[:MAXIMO_NOMBRES]) + (f' y {len(modelos) - MAXIMO_NOMBRES} más'
                                                          if len(modelos) > MAXIMO_NOMBRES else '')
        cuantos = ('Falta el precio de 1 modelo usado' if len(modelos) == 1
                   else f'Falta el precio de {len(modelos)} modelos usados')
        problemas.append(_problema(FALTA, f'{cuantos} en los últimos 90 días: {visibles}.', URL_PRECIOS, CONFIGURAR))
    return _fila('precios', 'Precios de los modelos', 'fa fa-tags',
                 'El consumo de IA se calcula con el costo real de cada modelo.', problemas, URL_PRECIOS)


def resumen(filas):
    """Ordena las filas y arma el avance: primero lo que falta, después lo que hay que revisar y al final lo listo;
    en cada grupo, lo que frena a más clientes."""
    filas = sorted(filas, key=lambda f: (ORDEN_ESTADO[f['estado']], -f['prioridad']))
    listas = sum(1 for f in filas if f['estado'] == LISTA)
    total = len(filas)
    faltan = sum(1 for f in filas if f['estado'] == FALTA)
    por_revisar = sum(1 for f in filas if f['estado'] == REVISAR)
    manuales = sum(1 for f in filas if f['estado'] == MANUAL)
    partes = (['Falta 1 cosa' if faltan == 1 else f'Faltan {faltan} cosas'] if faltan else []) + (
        [('1 está casi lista' if manuales == 1 else f'{manuales} están casi listas')]
        if manuales else []) + (
        [('1 está por revisar' if por_revisar == 1 else f'{por_revisar} están por revisar')] if por_revisar else [])
    texto = ', '.join(partes[:-1]) + ' y ' + partes[-1] if len(partes) > 2 else ' y '.join(partes)
    if texto and not faltan:
        texto = texto[0].upper() + texto[1:]
    return {'filas': filas, 'listas': listas, 'total': total, 'todo_listo': bool(total) and listas == total,
            'faltan': faltan, 'por_revisar': por_revisar, 'manuales': manuales,
            'pendientes': [f for f in filas if f['estado'] != LISTA],
            'filas_listas': [f for f in filas if f['estado'] == LISTA],
            'pendientes_texto': (texto + '; primero va lo que frena a más clientes.') if texto else ''}


def _leer(nombre, funcion, vacio=None):
    try:
        with transaction.atomic():
            return funcion()
    except Exception as ex:
        logger.warning('puesta_en_marcha: no se pudo leer %s (%s)', nombre, type(ex).__name__)
        return vacio


def _canales(confi):
    from whatsapp.view_sesiones import canales_activos
    if confi is None:
        from seguridad.models import Configuracion
        confi = Configuracion.get_instancia()
    return canales_activos(confi)


def _redes_conexiones():
    from seguridad import conexiones
    return {red['clave']: red for red in conexiones.contexto_pantalla()['redes']}


def _claves():
    from crm import claves_defecto as cd
    from crm.models import ApiKeyIA
    general, imagenes = cd.clave_elegida(cd.GENERAL), cd.clave_elegida(cd.IMAGENES)
    sin_cupo = False
    if general is not None:
        from crm import topes_ia
        sin_cupo = topes_ia.sin_cupo(general)
    respaldo = None if general is not None else cd.describir(cd.clave_por_defecto(cd.GENERAL))
    hay_opciones = imagenes is not None or ApiKeyIA.objects.filter(
        status=True, estado=True, es_global=True, perfil__isnull=True, modelo__in=cd.MODELOS_IMAGEN).exists()
    return {'general': cd.describir(general), 'imagenes': cd.describir(imagenes), 'respaldo': respaldo,
            'id_general': None if general is not None else cd.id_elegido(cd.GENERAL),
            'id_imagenes': None if imagenes is not None else cd.id_elegido(cd.IMAGENES),
            'sin_cupo': sin_cupo, 'hay_opciones': hay_opciones, 'encendidos': len(cd.perfiles_encendidos())}


def _modelos_sin_precio():
    from crm.view_centro_ia_claves import modelos_sin_precio
    return modelos_sin_precio()


def calcular(confi=None, servicios=None, puede_conexiones=True):
    """El bloque completo. `confi`: la Configuración ya leída (si no, se lee); `servicios`: el latido de
    `resumen_plataforma.estado_servicios()` (si no, se lee); `puede_conexiones`: quien mira abre Conexiones de la
    plataforma (solo el superusuario). Cada lectura falla por separado y lo que no se pudo leer queda "Por revisar"."""
    if servicios is None:
        from seguridad.resumen_plataforma import estado_servicios
        servicios = estado_servicios()
    canales = _leer('los interruptores de las redes', lambda: _canales(confi), {})
    redes = _leer('las conexiones de la plataforma', _redes_conexiones, {})
    claves = _leer('las claves de IA', _claves)
    filas = []
    for definicion in REDES:
        clave, _n, _i, _p, app, canal, _w = definicion
        activo = canales.get(canal) if canal and canales else None
        if clave == 'whatsapp_qr':
            filas.append(capacidad_whatsapp_web(definicion, activo, servicios, puede_conexiones))
        else:
            filas.append(capacidad_red(definicion, redes.get(app), activo, puede_conexiones))
    if claves is None:
        filas.append(_fila('ia_general', 'Clave de IA de uso general', 'fa fa-robot',
                           'Los asistentes responden conversaciones con la clave de la plataforma.',
                           [_problema(REVISAR, 'No se pudo leer la clave.', URL_ELEGIR_CLAVE, CONFIGURAR)],
                           URL_ELEGIR_CLAVE))
        filas.append(_fila('ia_imagenes', 'Clave de imágenes', 'fa fa-image',
                           'Los clientes generan imágenes para sus publicaciones con la IA.',
                           [_problema(REVISAR, 'No se pudo leer la clave.', URL_ELEGIR_CLAVE, CONFIGURAR)],
                           URL_ELEGIR_CLAVE))
    else:
        filas.append(capacidad_ia_general(claves['general'], claves['id_general'], claves['respaldo'],
                                          claves['encendidos'], claves['sin_cupo']))
        filas.append(capacidad_ia_imagenes(claves['imagenes'], claves['id_imagenes'], claves['hay_opciones']))
    filas.append(capacidad_precios(_leer('los modelos sin precio', _modelos_sin_precio)))
    return resumen(filas)
