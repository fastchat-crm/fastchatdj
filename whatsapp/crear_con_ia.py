"""Crear contenido con IA dentro del modal del Planificador (B2-1, paso 1): una conversación corta con el Redactor (y la
Directora de arte para la idea de imagen) que propone texto e idea de imagen. No guarda nada: el resultado solo llena el formulario
cuando la persona pulsa "Usar esta versión" y "Guardar borrador". Solo el dueño o un supervisor de la marca; topes del cliente;
máximo de turnos por pieza y por hora (estado compartido); el historial entra al motor como datos delimitados. Ver
.ai/docs/planificador_contenido.md § Crear con IA.

Imagen con IA (`generar_imagen`): la persona elige "Solo texto", "Solo imagen" o "Texto e imagen". La imagen sale de la
clave de imágenes de la plataforma (`crm.claves_defecto`, función `imagenes`) con el cliente de MiniMax
(`agents_ai.generacion_imagen.generar_imagen`, que aplica el tope de la clave y los topes del cliente y registra el
consumo atribuido a la marca). El prompt es el de la Directora de arte más los datos de la marca; la proporción, la del
tipo de pieza (`proporcion_para`). La imagen pasa por la misma conversión que una subida (`planificador.convertir_jpeg`)
y espera en el estado compartido, una por usuario y con vencimiento (`TTL_IMAGEN`): nada se guarda en disco hasta que la
persona pulsa "Usar esta imagen" y "Guardar borrador" (`con_imagen` la entrega al formulario como un archivo subido).
"""
import base64
import binascii
import re
import secrets
from datetime import datetime

MAX_TURNOS_PIEZA = 10
MAX_TURNOS_HORA = 30
MAX_TEXTO_TURNO = 1500
TURNOS_AL_MOTOR = 6
TEXTO_SOLO_QUIEN_APRUEBA = 'Solo el dueño de la marca o un supervisor de sus cuentas puede crear contenido con IA.'
TEXTO_SIN_EQUIPO = 'Todavía no hay un equipo de contenido disponible. Avisa al administrador de la plataforma.'
TEXTO_SIN_EQUIPO_ADMIN = 'Todavía no hay un equipo de contenido publicado: publícalo en Plataforma › Equipos de marca.'
TEXTO_A_MANO = 'Puedes escribirlo a mano.'
TEXTO_MUCHOS_TURNOS = 'Esta pieza ya tiene muchas vueltas. Usa una versión o empieza una pieza nueva.'
TEXTO_MUCHOS_POR_HORA = 'Llegaste al máximo de propuestas por hora. Inténtalo más tarde.'
CONSULTA_IMAGEN = re.compile(r'imagen|foto|ilustraci|dise[nñ]o|color', re.I)
MODOS = ('texto', 'imagen', 'ambos')
TTL_IMAGEN = 3600
TEXTO_PASARA_IMAGEN = 'Se generará 1 imagen con IA; cuenta para el tope de IA del mes.'
TEXTO_TOPE_IMAGEN = 'Llegaste al tope de IA de este mes. Pide al administrador que lo amplíe o espera al próximo mes.'
TEXTO_FALLO_IMAGEN = 'No se pudo generar la imagen. Inténtalo de nuevo en unos minutos.'
TEXTO_IMAGEN_VENCIDA = 'La imagen generada con IA ya no está disponible: vuelve a generarla o sube una imagen.'
TEXTO_GENERANDO = 'Ya se está generando una imagen para tu marca. Espera a que termine.'
TTL_CANDADO = 600
TTL_VUELTAS_PIEZA = 86400
PROPORCION_TIPO = {'historia': '9:16', 'reel': '9:16', 'publicacion': '4:5', 'carrusel': '4:5'}
NOMBRE_PROPORCION = {'9:16': 'vertical 9:16', '4:5': 'vertical 4:5', '1:1': 'cuadrada 1:1'}


class ErrorIA(Exception):
    """Aviso en español para la persona. `estado` (`crm.ia_disponible.Estado`) deja que la vista muestre al
    administrador de la plataforma su versión."""

    def __init__(self, mensaje='', estado=None):
        super().__init__(mensaje)
        self.estado = estado


class ErrorMuchosPorHora(ErrorIA):
    """Se llegó al máximo de propuestas por hora de la marca."""

    def __init__(self):
        super().__init__(TEXTO_MUCHOS_POR_HORA)


def disponible(usuario):
    """True si el usuario puede crear con IA: es dueño o supervisor de su marca y hay un equipo publicado."""
    from crm import equipos_marca as eq
    try:
        perfil, _rol = eq.marca_del_usuario(usuario)
        return perfil is not None and eq.puede_ajustar(usuario, perfil) and eq.equipo_de(perfil)[1] is not None
    except Exception:
        return False


def motivo_no_disponible(usuario, admin=False):
    """Por qué no aparece Crear con IA (`disponible` dio False): no es dueño ni supervisor de su marca o no hay un equipo
    de contenido publicado. Con `admin`, la versión del administrador de la plataforma."""
    from crm import equipos_marca as eq
    try:
        perfil, _rol = eq.marca_del_usuario(usuario)
        if perfil is None or not eq.puede_ajustar(usuario, perfil):
            return f'{TEXTO_SOLO_QUIEN_APRUEBA} {TEXTO_A_MANO}'
    except Exception:
        pass
    return f'{TEXTO_SIN_EQUIPO_ADMIN if admin else TEXTO_SIN_EQUIPO} {TEXTO_A_MANO}'


def historial_limpio(crudo):
    """Lista de turnos {rol, texto} validada: solo 'yo' o 'ia', texto acotado, a lo sumo `MAX_TURNOS_PIEZA` mensajes tuyos."""
    import json
    try:
        turnos = json.loads(crudo or '[]')
    except ValueError:
        raise ErrorIA('No se pudo leer la conversación.')
    if not isinstance(turnos, list):
        raise ErrorIA('No se pudo leer la conversación.')
    limpios = []
    for t in turnos[-2 * MAX_TURNOS_PIEZA:]:
        if isinstance(t, dict) and t.get('rol') in ('yo', 'ia') and isinstance(t.get('texto'), str):
            limpios.append({'rol': t['rol'], 'texto': t['texto'][:MAX_TEXTO_TURNO]})
    return limpios


def _contar_hora(perfil):
    from whatsapp import estado_compartido
    return estado_compartido.incr(f'crear_ia:turnos:{perfil.pk}:{datetime.now():%Y%m%d%H}', ttl=3700)


def armar_pedido(historial, mensaje, texto_actual=''):
    """Texto del pedido para el especialista: los últimos turnos y la instrucción actual. El motor lo delimita y lo trata como datos."""
    lineas = [f'{"Persona" if t["rol"] == "yo" else "Propuesta anterior"}: {t["texto"]}' for t in historial[-TURNOS_AL_MOTOR:]]
    actual = f'Texto actual de la pieza (aplícale la instrucción y devuelve la versión nueva completa): {texto_actual[:1500]}\n' if texto_actual else ''
    return f'Instrucción actual de la persona: {mensaje}\n' + actual + 'Conversación hasta ahora:\n' + '\n'.join(lineas)


def _titulo(texto):
    primera = re.split(r'[.!?\n]', texto.strip(), maxsplit=1)[0].strip()
    return (primera or 'Publicación con IA')[:80]


def proponer(usuario, historial, mensaje, texto_actual=''):
    """Una vuelta de la conversación. Devuelve {titulo, texto, idea_imagen}; lanza `ErrorIA` o `ErrorMotor` (avisos en español)."""
    from crm import equipos_marca as eq
    from crm import equipos_marca_motor as motor
    mensaje = motor.limpiar_dato(mensaje, motor.MAX_PEDIDO)
    if not mensaje:
        raise ErrorIA('Cuéntale a la IA qué quieres publicar.')
    perfil, _rol = eq.marca_del_usuario(usuario)
    if perfil is None or not eq.puede_ajustar(usuario, perfil):
        raise ErrorIA(TEXTO_SOLO_QUIEN_APRUEBA)
    marca_equipo, base = eq.equipo_de(perfil)
    if base is None:
        raise ErrorIA(TEXTO_SIN_EQUIPO)
    if sum(1 for t in historial if t['rol'] == 'yo') >= MAX_TURNOS_PIEZA:
        raise ErrorIA(TEXTO_MUCHOS_TURNOS)
    if _contar_hora(perfil) > MAX_TURNOS_HORA:
        raise ErrorMuchosPorHora()
    especialistas = {e['rol']: e for e in eq.especialistas_de(base, marca_equipo)}
    if 'redactor' not in especialistas:
        raise ErrorIA(TEXTO_SIN_EQUIPO)
    marca = motor.datos_de_marca(perfil, marca_equipo)
    texto_actual = motor.limpiar_dato(texto_actual, 5000)
    pedido = armar_pedido(historial, mensaje, texto_actual)
    texto = motor.pedir(especialistas['redactor'], base, marca, pedido, perfil=perfil).datos
    cuerpo = str(texto.get('texto_instagram') or texto.get('texto_facebook') or '').strip()
    etiquetas = [h for h in texto.get('hashtags') or [] if isinstance(h, str)]
    if etiquetas and not all(h in cuerpo for h in etiquetas[:3]):
        cuerpo = (cuerpo + '\n\n' + ' '.join(etiquetas)).strip()
    idea = ''
    arte = especialistas.get('director_arte')
    if arte is not None and arte['activo'] and ((not historial and not texto_actual) or CONSULTA_IMAGEN.search(mensaje)):
        try:
            idea = str(motor.pedir(arte, base, marca, pedido + '\nTexto de la pieza: ' + cuerpo[:800], perfil=perfil).datos.get('prompt_imagen') or '')[:500]
        except motor.ErrorMotor:
            idea = ''
    return {'titulo': _titulo(cuerpo), 'texto': cuerpo[:5000], 'idea_imagen': idea}


def _marca_y_permiso(usuario, historial):
    """(perfil, marca_equipo, base) si el usuario puede pedir a la IA otra vuelta; si no, `ErrorIA`."""
    from crm import equipos_marca as eq
    perfil, _rol = eq.marca_del_usuario(usuario)
    if perfil is None or not eq.puede_ajustar(usuario, perfil):
        raise ErrorIA(TEXTO_SOLO_QUIEN_APRUEBA)
    marca_equipo, base = eq.equipo_de(perfil)
    if base is None:
        raise ErrorIA(TEXTO_SIN_EQUIPO)
    if sum(1 for t in historial if t['rol'] == 'yo') >= MAX_TURNOS_PIEZA:
        raise ErrorIA(TEXTO_MUCHOS_TURNOS)
    return perfil, marca_equipo, base


def proporcion_para(tipo, pieza=None):
    """Proporción de la imagen según el tipo: historia y reel, 9:16; publicación, 4:5 (la del feed); carrusel, la de su
    portada actual si es cuadrada (Instagram pide la misma en todas) y si no 4:5. En carrusel y reel se reemplaza solo
    la portada (la primera imagen)."""
    proporcion = PROPORCION_TIPO.get(tipo, '4:5')
    if tipo == 'carrusel' and pieza is not None:
        from whatsapp import planificador
        medios = planificador.medios_de(pieza)
        medidas = planificador.medidas_medio(medios[0]) if medios else None
        if medidas and abs(medidas[0] - medidas[1]) <= medidas[0] * 0.01:
            proporcion = '1:1'
    return proporcion


def _prompt(idea, mensaje, marca):
    partes = [idea or mensaje]
    if marca.nombre:
        partes.append(f'Para la marca {marca.nombre}' + (f' ({marca.industria})' if marca.industria else '') + '.')
    if marca.descripcion:
        partes.append(f'Sobre la marca: {marca.descripcion[:300]}')
    if marca.colores:
        partes.append('Colores de la marca: ' + ', '.join(str(c) for c in marca.colores[:4]) + '.')
    partes.append('Imagen para redes sociales, de aspecto profesional, sin logotipos ni texto pequeño.')
    return '\n'.join(p for p in partes if p)


def _aviso(usuario, funcion, admin):
    from crm import equipos_marca as eq
    from crm import ia_disponible
    try:
        perfil, _rol = eq.marca_del_usuario(usuario)
    except Exception:
        return ia_disponible.TEXTO_LECTURA
    if perfil is None:
        return TEXTO_SOLO_QUIEN_APRUEBA
    return ia_disponible.texto(ia_disponible.estado(perfil.pk, funcion), admin)


def aviso_imagen(usuario, admin=False):
    """'' si se sabe de antemano que el usuario puede pedir una imagen con IA; si no, la razón exacta
    (`crm.ia_disponible`, con la caché corta): sin clave de imágenes, apagada, tope de la cuenta... Para el
    administrador de la plataforma (`admin`), su versión. Los permisos y los topes se vuelven a revisar al generar."""
    from crm import claves_defecto
    return _aviso(usuario, claves_defecto.IMAGENES, admin)


def aviso_texto(usuario, admin=False):
    """Lo mismo que `aviso_imagen` para el texto (la clave de uso general)."""
    from crm import claves_defecto
    return _aviso(usuario, claves_defecto.GENERAL, admin)


def _clave_slot(usuario):
    return f'planificador:ia_imagen:{usuario.pk}'


def generar_imagen(usuario, historial, mensaje, texto_actual='', tipo='publicacion', modo='imagen', pieza=None):
    """Genera una imagen (y, en `ambos`, también el texto) para la pieza. Devuelve el dict de `proponer` (en `imagen`
    sin texto) más `imagen`: {token, proporcion}. Nada se guarda en disco: la imagen espera en el estado compartido
    hasta que se use. Lanza `ErrorIA` o `ErrorMotor` (avisos en español, sin clave, modelo ni costo). Un candado por
    marca en el estado compartido evita generaciones en paralelo que pasen juntas el tope del mes."""
    from crm import claves_defecto, ia_disponible
    from crm import equipos_marca_motor as motor
    from whatsapp import estado_compartido
    if modo not in ('imagen', 'ambos'):
        raise ErrorIA('Elige qué quieres cambiar.')
    mensaje = motor.limpiar_dato(mensaje, motor.MAX_PEDIDO)
    if not mensaje:
        raise ErrorIA('Cuéntale a la IA cómo quieres la imagen.')
    perfil, marca_equipo, base = _marca_y_permiso(usuario, historial)
    estado = ia_disponible.estado(perfil.pk, claves_defecto.IMAGENES, fresco=True)
    if not estado.ok:
        raise ErrorIA(ia_disponible.texto(estado), estado=estado)
    clave = estado.clave
    candado, dueno = f'crear_ia:generando:{perfil.pk}', secrets.token_urlsafe(12)
    if not estado_compartido.add(candado, dueno, ttl=TTL_CANDADO):
        raise ErrorIA(TEXTO_GENERANDO)
    try:
        return _generar(usuario, perfil, marca_equipo, base, clave, historial, mensaje, texto_actual, tipo, modo, pieza)
    finally:
        if estado_compartido.get(candado) == dueno:
            estado_compartido.delete(candado)


def _generar(usuario, perfil, marca_equipo, base, clave, historial, mensaje, texto_actual, tipo, modo, pieza):
    """La generación en sí, con el candado de la marca tomado: cuenta la vuelta de la pieza en el servidor (el
    historial del navegador no basta para un tope de costo), pide el texto o la idea, genera y deja la imagen en espera.
    La vuelta se devuelve si no hubo imagen por el tope por hora, el tope del mes o un fallo del proveedor."""
    from agents_ai import generacion_imagen
    from crm import equipos_marca as eq
    from crm import equipos_marca_motor as motor
    from whatsapp import estado_compartido, planificador
    destino = pieza.pk if pieza is not None else f'u{usuario.pk}'
    vueltas = f'crear_ia:imagen_pieza:{perfil.pk}:{destino}'

    def devolver():
        estado_compartido.incr(vueltas, ttl=TTL_VUELTAS_PIEZA, cantidad=-1)

    if estado_compartido.incr(vueltas, ttl=TTL_VUELTAS_PIEZA) > MAX_TURNOS_PIEZA:
        raise ErrorIA(TEXTO_MUCHOS_TURNOS)
    texto_actual = motor.limpiar_dato(texto_actual, 5000)
    if modo == 'ambos':
        try:
            resultado = proponer(usuario, historial, mensaje + '\nIncluye la idea de imagen.', texto_actual)
        except ErrorMuchosPorHora:
            devolver()
            raise
        cuerpo = resultado['texto']
    else:
        if _contar_hora(perfil) > MAX_TURNOS_HORA:
            devolver()
            raise ErrorMuchosPorHora()
        resultado, cuerpo = {'titulo': '', 'texto': '', 'idea_imagen': ''}, texto_actual
    marca = motor.datos_de_marca(perfil, marca_equipo)
    idea = resultado['idea_imagen']
    if not idea:
        arte = {e['rol']: e for e in eq.especialistas_de(base, marca_equipo)}.get('director_arte')
        if arte is not None and arte['activo']:
            pedido = armar_pedido(historial, mensaje) + ('\nTexto de la pieza: ' + cuerpo[:800] if cuerpo else '')
            try:
                idea = str(motor.pedir(arte, base, marca, pedido, perfil=perfil).datos.get('prompt_imagen') or '')[:500]
            except motor.ErrorMotor:
                idea = ''
    proporcion = proporcion_para(tipo, pieza)
    try:
        crudo = generacion_imagen.generar_imagen(clave, _prompt(idea, mensaje, marca), proporcion, perfil_id=perfil.pk,
                                                 origen=generacion_imagen.ORIGEN_CONSUMO)
    except generacion_imagen.ErrorImagen as error:
        devolver()
        raise ErrorIA(TEXTO_TOPE_IMAGEN if error.categoria == 'tope' else TEXTO_FALLO_IMAGEN) from None
    from django.core.exceptions import ValidationError
    from django.core.files.base import ContentFile
    try:
        _jpeg, medidas = planificador.convertir_jpeg(ContentFile(crudo, name='imagen.jpg'))
    except ValidationError:
        raise ErrorIA(TEXTO_FALLO_IMAGEN) from None
    token = secrets.token_urlsafe(18)
    estado_compartido.set(_clave_slot(usuario), {'token': token, 'jpeg': base64.b64encode(crudo).decode('ascii'),
                                                'tipo': tipo, 'medidas': list(medidas)}, ttl=TTL_IMAGEN)
    resultado['idea_imagen'] = idea
    resultado['imagen'] = {'token': token, 'proporcion': NOMBRE_PROPORCION.get(proporcion, proporcion)}
    return resultado


def imagen_pendiente(usuario, token):
    """JPEG (bytes) de la imagen generada que espera para `usuario` con ese `token`, o None (otro usuario, otro token o
    vencida)."""
    from whatsapp import estado_compartido
    if not token or not isinstance(token, str) or len(token) > 64:
        return None
    guardada = estado_compartido.get(_clave_slot(usuario))
    if not isinstance(guardada, dict) or not secrets.compare_digest(str(guardada.get('token') or ''), token):
        return None
    try:
        return base64.b64decode(guardada.get('jpeg') or '', validate=True) or None
    except (binascii.Error, ValueError):
        return None


def olvidar_imagen(usuario):
    from whatsapp import estado_compartido
    estado_compartido.delete(_clave_slot(usuario))


def con_imagen(datos, archivos, jpeg, pieza=None):
    """(datos, archivos) del formulario con la imagen generada como si se hubiera subido: en publicación e historia,
    la imagen (si no se subió otra); en carrusel y reel, reemplaza la portada (la primera del orden)."""
    from django.core.files.uploadedfile import SimpleUploadedFile
    from whatsapp import planificador
    archivo = SimpleUploadedFile('imagen_ia.jpg', jpeg, content_type='image/jpeg')
    archivos = archivos.copy()
    tipo = datos.get('tipo')
    if tipo in ('carrusel', 'reel'):
        nuevos = archivos.getlist('imagenes')
        token = f'n{len(nuevos)}'
        archivos.setlist('imagenes', nuevos + [archivo])
        datos = datos.copy()
        orden = [t for t in (datos.get('orden_medios') or '').split(',') if t]
        if not orden:
            orden = [f'm{m.pk}' for m in (planificador.medios_de(pieza) if pieza is not None else [])]
            orden += [f'n{i}' for i in range(len(nuevos))]
        datos['orden_medios'] = ','.join([token] + orden[1:])
    elif not archivos.get('imagen'):
        archivos['imagen'] = archivo
    return datos, archivos
