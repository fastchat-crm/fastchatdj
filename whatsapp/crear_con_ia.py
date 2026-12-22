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
import io
import os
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
PROPORCION_TIPO = {'historia': '9:16', 'reel': '9:16', 'publicacion': '4:5', 'carrusel': '4:5', 'video': '9:16'}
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
    from crm import marcas
    try:
        perfil, _rol = marcas.marca_activa(usuario)
        return perfil is not None and eq.puede_ajustar(usuario, perfil) and eq.equipo_de(perfil)[1] is not None
    except Exception:
        return False


def motivo_no_disponible(usuario, admin=False):
    """Por qué no aparece Crear con IA (`disponible` dio False): no es dueño ni supervisor de su marca o no hay un equipo
    de contenido publicado. Con `admin`, la versión del administrador de la plataforma."""
    from crm import equipos_marca as eq
    from crm import marcas
    try:
        perfil, _rol = marcas.marca_activa(usuario)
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
    from crm import marcas
    from crm import equipos_marca_motor as motor
    mensaje = motor.limpiar_dato(mensaje, motor.MAX_PEDIDO)
    if not mensaje:
        raise ErrorIA('Cuéntale a la IA qué quieres publicar.')
    perfil, _rol = marcas.marca_activa(usuario)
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
    from crm import marcas
    perfil, _rol = marcas.marca_activa(usuario)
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
    from crm import marcas
    from crm import ia_disponible
    try:
        perfil, _rol = marcas.marca_activa(usuario)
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
    vencida). Busca primero entre las variantes del flujo por pasos (`generar_variantes`, una llave por token) y luego
    en la imagen única de la conversación."""
    from whatsapp import estado_compartido
    if not token or not isinstance(token, str) or len(token) > 64:
        return None
    guardada = estado_compartido.get(_clave_variante(usuario, token)) if RE_TOKEN.match(token) else None
    if not isinstance(guardada, dict):
        guardada = estado_compartido.get(_clave_slot(usuario))
    if not isinstance(guardada, dict) or not secrets.compare_digest(str(guardada.get('token') or ''), token):
        if RE_TOKEN.match(token):
            from whatsapp import funciones_borradores_ia
            return funciones_borradores_ia.imagen_guardada(usuario, token)
        return None
    try:
        return base64.b64decode(guardada.get('jpeg') or '', validate=True) or None
    except (binascii.Error, ValueError):
        return None


def recordar_variante(usuario, token, jpeg, tipo='publicacion', medidas=(), video=''):
    """Vuelve a poner una imagen ya guardada en disco (un borrador) como variante con su mismo token y vencimiento, para
    que el editor, la vista previa y el envío la usen igual que una recién generada."""
    from whatsapp import estado_compartido
    if not jpeg or not isinstance(token, str) or not RE_TOKEN.match(token):
        return
    datos = {'token': token, 'jpeg': base64.b64encode(jpeg).decode('ascii'), 'tipo': tipo, 'medidas': list(medidas or ())}
    if video:
        datos['video'] = video
    estado_compartido.set(_clave_variante(usuario, token), datos, ttl=TTL_IMAGEN)


def olvidar_imagen(usuario, token=''):
    from whatsapp import estado_compartido
    estado_compartido.delete(_clave_slot(usuario))
    if token and isinstance(token, str) and RE_TOKEN.match(token):
        estado_compartido.delete(_clave_variante(usuario, token))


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


RE_TOKEN = re.compile(r'^[A-Za-z0-9_-]{16,40}$')
MAX_IDEA = 1500
MAX_ESCENA = 1000
MAX_VARIANTES = 4
TIPOS_PASOS = ('publicacion', 'historia', 'video')
VERTICALES = ('historia', 'video')
POSICIONES = {
    'arriba': ('Arriba', 'keep the upper third of the frame empty and calm (plain background, sky or wall) for a headline'),
    'abajo': ('Abajo', 'keep the lower third of the frame empty and calm for a headline'),
    'izquierda': ('Izquierda', 'place the subject on the right and keep the left third of the frame empty and calm'),
    'centro': ('Centro', 'keep a calm, uncluttered area in the middle of the frame, with the subject around it'),
    'sin_texto': ('Sin texto', 'full-bleed composition without reserved empty space'),
    'derecha': ('Derecha', 'place the subject on the left and keep the right third of the frame empty and calm'),
}
# Porcentaje de artes que ponen el texto en cada posición, promedio de 20 empresas de Ecuador en Facebook, Instagram,
# LinkedIn y TikTok. Fuente: .ai/docs/diagramacion_redes_ecuador_2026.md (estudio del CM, 2026), tabla de posición del
# texto. Se muestra en «¿Dónde irá el texto?» como referencia, igual que PostIA.
USO_POSICION = {'arriba': 37, 'abajo': 20, 'izquierda': 14, 'centro': 13, 'sin_texto': 11, 'derecha': 5}
# En 9:16 (historias, reels, TikTok) los botones de la app tapan abajo y a la derecha: el titular va arriba, dentro de la
# zona segura (misma fuente).
POSICIONES_HISTORIA = ('arriba', 'centro', 'izquierda', 'sin_texto')
ZONA_SEGURA_HISTORIA = 'Vertical 9:16 story: keep the top 14% and the bottom 20% of the frame free of important details.'
ESTILOS = {
    'fotografia': ('Fotografía', 'professional photograph, natural light, realistic, sharp, high detail'),
    'ilustracion_2d': ('Ilustración 2D', 'flat 2D vector illustration, clean shapes, soft gradients'),
    'ilustracion_3d': ('Ilustración 3D', 'soft 3D render illustration, studio lighting, clean materials'),
}
ESTILO_MONTAJE = ('montaje', 'Montaje con mi producto',
                  'Disponible cuando cargues productos con foto en Material de la empresa.')
SIN_LETRAS = ('No text, no letters, no words, no numbers, no logos, no watermarks, no signs, no captions; '
              'any screen, paper or sign must be blank or blurred.')
PEDIDO_PIEZAS = ('Además de los campos de tu estructura, agrega estos: titulo_arte (el titular que irá sobre la imagen: '
                 'de 2 a 6 palabras, en tipo oración, con buena ortografía y sin mayúsculas sostenidas), subtitulo '
                 '(opcional, hasta 10 palabras), boton (llamada a la acción de 1 a 3 palabras), precio (solo si la idea '
                 'trae un precio; si no, vacío) y posicion (dónde va el texto sobre la imagen: arriba, abajo, izquierda, '
                 'derecha, centro o sin_texto). Corrige la ortografía de la idea; no inventes precios, fechas ni datos.')
PEDIDO_ESCENA = ('Escribe en prompt_imagen la escena de la imagen en inglés, descriptiva y concreta, solo con lo que '
                 'corresponde a esta marca y a esta idea. La imagen no lleva texto, letras ni logos: el título se pone '
                 'después. Composición: {zona}.')
TEXTO_PASARA_VARIANTES = ('Se generarán {n} imágenes con IA, sin letras: el título, el botón y el logo se ponen después. '
                          'Cuenta para el tope de IA del mes.')
PROPORCION_HORIZONTAL = '16:9'
COMPOSICION_HORIZONTAL = 'Wide horizontal landscape composition that fills the whole frame.'
TEXTO_SIN_IDEA = 'Describe tu post: de qué trata, a quién va y qué quieres lograr.'
TEXTO_SIN_ESCENA = 'Cuenta qué debe mostrar la imagen.'
ELEMENTOS_IA = {
    'titulo_arte': ('El título', 'el título del arte: de 2 a 6 palabras, en tipo oración, sin mayúsculas sostenidas'),
    'subtitulo': ('El subtítulo', 'el subtítulo del arte: hasta 10 palabras'),
    'boton': ('El botón', 'el texto del botón: de 1 a 3 palabras'),
    'precio': ('El precio', 'el precio del arte: solo un precio que ya esté en el texto actual, la idea o el pedido'),
}
MAX_PEDIDO_ELEMENTO = 300
MAX_PEDIDOS_ELEMENTO = 20
TEXTO_ELEMENTO_INVALIDO = 'Elige el título, el subtítulo, el botón o el precio.'
TEXTO_SIN_PEDIDO = 'Escribe qué quieres cambiar o elige un ejemplo.'
TEXTO_SIN_PROPUESTA = 'La IA no propuso un texto nuevo. Prueba con otro pedido.'
TEXTO_MUCHOS_PEDIDOS = 'Llegaste al máximo de cambios con IA por hoy en este post. Puedes escribirlo a mano.'
TEXTO_SIN_CAMBIO_IMAGEN = 'Cuenta qué quieres cambiar en la imagen.'
TEXTO_PASARA_CAMBIO_EDITA = 'Se generará 1 imagen nueva con IA a partir de la tuya; cuenta para el tope de IA del mes.'
TEXTO_PASARA_CAMBIO_NUEVA = ('Se generará 1 imagen nueva con IA con la misma escena y tu pedido (con la clave de imágenes de '
                             'hoy no se edita la imagen original); cuenta para el tope de IA del mes.')
LADO_EDICION = 1440


def _clave_variante(usuario, token):
    return f'{_clave_slot(usuario)}:{token}'


def _palabras(texto, maximo):
    return ' '.join(str(texto or '').replace('"', '').replace('«', '').replace('»', '').split()[:maximo])


def titulo_arte(texto):
    """El titular del arte: hasta 6 palabras y sin mayúsculas sostenidas (todo en mayúsculas pasa a tipo oración)."""
    titulo = _palabras(texto, 6)[:60].strip(' .')
    if len(titulo) > 3 and titulo.isupper():
        titulo = titulo[:1] + titulo[1:].lower()
    return titulo


def _posicion(valor):
    return valor if valor in POSICIONES else 'arriba'


def _estilo(valor):
    return valor if valor in ESTILOS else 'fotografia'


def _tipo_pasos(valor):
    return valor if valor in TIPOS_PASOS else 'publicacion'


def posicion_sugerida(propuesta, tipo='publicacion'):
    """La posición del texto que propone la IA, ajustada al tipo: en una historia (9:16) solo las que quedan dentro de
    la zona segura (`POSICIONES_HISTORIA`); si no, arriba. Lo desconocido vuelve a arriba, la más usada
    (`USO_POSICION`)."""
    posicion = _posicion(propuesta)
    if _tipo_pasos(tipo) in VERTICALES and posicion not in POSICIONES_HISTORIA:
        return 'arriba'
    return posicion


def proponer_piezas(usuario, idea, tipo='publicacion', productos=0):
    """Paso 1 del flujo por pasos: la idea → las piezas del post por separado, con la clave de uso general (el Redactor y
    la Directora de arte del equipo de la marca). Devuelve {titulo_arte, subtitulo, boton, precio, posicion, copy,
    hashtags, escena}; la escena va en inglés, sin letras y con el espacio libre de la posición. Con `productos` (cuántas
    fotos del producto subió la persona) los textos se escriben para ese producto (`nota_productos`) y la escena describe
    el entorno de la foto mejorada. Lanza `ErrorIA` o `ErrorMotor` (avisos en español). No guarda nada."""
    from crm import equipos_marca as eq
    from crm import equipos_marca_motor as motor
    idea = motor.limpiar_dato(idea, MAX_IDEA)
    if not idea:
        raise ErrorIA(TEXTO_SIN_IDEA)
    perfil, marca_equipo, base = _marca_y_permiso(usuario, [])
    if _contar_hora(perfil) > MAX_TURNOS_HORA:
        raise ErrorMuchosPorHora()
    especialistas = {e['rol']: e for e in eq.especialistas_de(base, marca_equipo)}
    if 'redactor' not in especialistas:
        raise ErrorIA(TEXTO_SIN_EQUIPO)
    marca = motor.datos_de_marca(perfil, marca_equipo)
    tipo = _tipo_pasos(tipo)
    formato = {'historia': 'una historia vertical 9:16', 'video': 'el primer cuadro de un video vertical 9:16'}.get(
        tipo, 'una publicación del feed 4:5')
    datos = motor.pedir(especialistas['redactor'], base, marca,
                        f'Idea del post, para {formato}: {idea}\n{PEDIDO_PIEZAS}{nota_productos(productos)}',
                        perfil=perfil).datos
    titulo = titulo_arte(datos.get('titulo_arte') or _titulo(idea))
    posicion = posicion_sugerida(str(datos.get('posicion') or '').strip().lower().replace(' ', '_'), tipo)
    copy = str(datos.get('texto_instagram') or datos.get('texto_facebook') or '').strip()[:2200]
    hashtags = [h.strip() for h in datos.get('hashtags') or [] if isinstance(h, str) and h.strip().startswith('#')][:10]
    precio = str(datos.get('precio') or '').strip()[:30] if re.search(r'\d', idea) else ''
    escena = ''
    arte = especialistas.get('director_arte')
    if arte is not None and arte['activo']:
        pedido = (f'Idea del post: {idea}\nTitular que irá encima: {titulo}\n'
                  + PEDIDO_ESCENA.format(zona=POSICIONES[posicion][1])
                  + (f' {ZONA_SEGURA_HISTORIA}' if tipo in VERTICALES else '')
                  + (f' {PEDIDO_ESCENA_PRODUCTO}' if cantidad_productos(productos) else ''))
        try:
            escena = str(motor.pedir(arte, base, marca, pedido, perfil=perfil).datos.get('prompt_imagen') or '')
        except motor.ErrorMotor:
            escena = ''
    return {
        'titulo_arte': titulo,
        'subtitulo': _palabras(datos.get('subtitulo'), 10)[:120],
        'boton': _palabras(datos.get('boton') or datos.get('llamada_a_la_accion'), 3)[:30],
        'precio': precio,
        'posicion': posicion,
        'copy': copy,
        'hashtags': hashtags,
        'escena': (escena or idea)[:MAX_ESCENA],
    }


def prompt_variante(escena, estilo, posicion, marca, tipo='publicacion'):
    """Prompt de imagen del paso 2: la escena, el estilo, el espacio libre para el texto, la zona segura en historias, la
    marca y la regla de no poner letras (el texto lo pone el compositor)."""
    partes = [escena, ESTILOS[_estilo(estilo)][1] + '.', 'Composition: ' + POSICIONES[_posicion(posicion)][1] + '.']
    if _tipo_pasos(tipo) in VERTICALES:
        partes.append(ZONA_SEGURA_HISTORIA)
    if marca.colores:
        partes.append('Brand colors as accents: ' + ', '.join(str(c) for c in marca.colores[:4]) + '.')
    partes.append(SIN_LETRAS)
    return '\n'.join(p for p in partes if p)


def generar_variantes(usuario, escena, estilo='fotografia', posicion='arriba', variantes=2, tipo='publicacion',
                      proporcion=None, productos=None):
    """Paso 2 del flujo por pasos: de 1 a `MAX_VARIANTES` imágenes sin letras con la clave de imágenes, en una sola
    llamada al proveedor. Devuelve {imagenes: [{token, proporcion}]}: cada una espera en el estado compartido con su
    llave y vencimiento (`TTL_IMAGEN`) hasta que se use al guardar el borrador. Mismos permisos, candado por marca y
    topes que `generar_imagen`. Con `productos` (JSON con los tokens de las fotos del producto, hasta
    `MAX_PRODUCTOS`) cada variante es esa foto mejorada por la IA (FLUX.2 Pro con las fotos como referencia); si la
    clave de imágenes no edita, no se gasta IA y vuelven las fotos tal cual con `tal_cual` y `aviso`. Lanza `ErrorIA` o
    `ErrorMotor`."""
    from agents_ai import generacion_imagen
    from crm import claves_defecto, ia_disponible
    from crm import equipos_marca_motor as motor
    from whatsapp import estado_compartido
    tokens_producto = leer_productos(productos)
    escena = motor.limpiar_dato(escena, MAX_ESCENA) or (ESCENA_PRODUCTO if tokens_producto else '')
    if not escena:
        raise ErrorIA(TEXTO_SIN_ESCENA)
    try:
        variantes = min(max(int(variantes), 1), MAX_VARIANTES)
    except (TypeError, ValueError):
        variantes = 2
    perfil, marca_equipo, _base = _marca_y_permiso(usuario, [])
    referencias = referencias_de(usuario, tokens_producto)
    estado = ia_disponible.estado(perfil.pk, claves_defecto.IMAGENES, fresco=True)
    if not estado.ok:
        raise ErrorIA(ia_disponible.texto(estado), estado=estado)
    if referencias and not generacion_imagen.edita_imagen(estado.clave):
        return {'imagenes': [{'token': t, 'proporcion': ''} for t in tokens_producto], 'tal_cual': True,
                'aviso': TEXTO_PRODUCTO_SIN_EDICION}
    candado, dueno = f'crear_ia:generando:{perfil.pk}', secrets.token_urlsafe(12)
    if not estado_compartido.add(candado, dueno, ttl=TTL_CANDADO):
        raise ErrorIA(TEXTO_GENERANDO)
    try:
        return _variantes(usuario, perfil, marca_equipo, estado.clave, escena, _estilo(estilo), _posicion(posicion),
                          variantes, _tipo_pasos(tipo), proporcion, referencias)
    finally:
        if estado_compartido.get(candado) == dueno:
            estado_compartido.delete(candado)


def _guardar_variante(usuario, crudo, tipo, proporcion):
    """Deja una imagen generada en espera como variante (llave por token, `TTL_IMAGEN`) y devuelve {token, proporcion}, o
    None si no es una imagen válida."""
    from django.core.exceptions import ValidationError
    from django.core.files.base import ContentFile
    from whatsapp import estado_compartido, planificador
    try:
        _jpeg, medidas = planificador.convertir_jpeg(ContentFile(crudo, name='imagen.jpg'))
    except ValidationError:
        return None
    token = secrets.token_urlsafe(18)
    estado_compartido.set(_clave_variante(usuario, token),
                          {'token': token, 'jpeg': base64.b64encode(crudo).decode('ascii'), 'tipo': tipo,
                           'medidas': list(medidas)}, ttl=TTL_IMAGEN)
    return {'token': token, 'proporcion': NOMBRE_PROPORCION.get(proporcion, proporcion)}


def _variantes(usuario, perfil, marca_equipo, clave, escena, estilo, posicion, variantes, tipo, proporcion=None,
               referencias=None):
    from agents_ai import generacion_imagen
    from crm import equipos_marca_motor as motor
    from whatsapp import estado_compartido
    vueltas = f'crear_ia:imagen_pieza:{perfil.pk}:u{usuario.pk}'

    def devolver():
        estado_compartido.incr(vueltas, ttl=TTL_VUELTAS_PIEZA, cantidad=-1)

    if estado_compartido.incr(vueltas, ttl=TTL_VUELTAS_PIEZA) > MAX_TURNOS_PIEZA:
        raise ErrorIA(TEXTO_MUCHOS_TURNOS)
    if _contar_hora(perfil) > MAX_TURNOS_HORA:
        devolver()
        raise ErrorMuchosPorHora()
    marca = motor.datos_de_marca(perfil, marca_equipo)
    if referencias:
        prompt = prompt_producto(escena, estilo, posicion, marca, tipo, len(referencias))
    else:
        prompt = prompt_variante(escena, estilo, posicion, marca, tipo)
    if proporcion == PROPORCION_HORIZONTAL:
        prompt += '\n' + COMPOSICION_HORIZONTAL
    proporcion = proporcion or PROPORCION_TIPO[tipo]
    extra = {'imagen_entrada': referencias} if referencias else {}
    try:
        crudos = generacion_imagen.generar_imagenes(clave, prompt, proporcion, variantes, perfil_id=perfil.pk,
                                                    origen=generacion_imagen.ORIGEN_CONSUMO, **extra)
    except generacion_imagen.ErrorImagen as error:
        devolver()
        raise ErrorIA(TEXTO_TOPE_IMAGEN if error.categoria == 'tope' else TEXTO_FALLO_IMAGEN) from None
    imagenes = [v for v in (_guardar_variante(usuario, crudo, tipo, proporcion) for crudo in crudos[:variantes]) if v]
    if not imagenes:
        raise ErrorIA(TEXTO_FALLO_IMAGEN)
    return {'imagenes': imagenes}


def _normalizar_elemento(campo, valor, fuentes):
    """El texto propuesto para un elemento del arte, con las mismas reglas de largo que `proponer_piezas`. El precio solo
    queda si las fuentes (texto actual, idea y pedido) traen un número: la IA no inventa precios."""
    valor = str(valor or '').strip()
    if campo == 'titulo_arte':
        return titulo_arte(valor)
    if campo == 'subtitulo':
        return _palabras(valor, 10)[:120]
    if campo == 'boton':
        return _palabras(valor, 3)[:30]
    return valor[:30] if re.search(r'\d', fuentes) and re.search(r'\d', valor) else ''


def proponer_elemento(usuario, campo, actual, pedido, idea=''):
    """«Pedir a la IA» sobre un texto del arte: el título, el subtítulo, el botón o el precio con el pedido de la persona
    («más corto», «con emoji»…), con la clave de uso general (el Redactor del equipo de la marca). Devuelve
    {campo, propuesta}; no aplica nada: la persona decide con «Usar». Tope de `MAX_PEDIDOS_ELEMENTO` pedidos por día y
    persona, más el tope por hora de la marca. Lanza `ErrorIA` o `ErrorMotor` (avisos en español)."""
    from crm import equipos_marca as eq
    from crm import equipos_marca_motor as motor
    from whatsapp import estado_compartido
    if campo not in ELEMENTOS_IA:
        raise ErrorIA(TEXTO_ELEMENTO_INVALIDO)
    pedido = motor.limpiar_dato(pedido, MAX_PEDIDO_ELEMENTO)
    if not pedido:
        raise ErrorIA(TEXTO_SIN_PEDIDO)
    actual = motor.limpiar_dato(actual, 200)
    idea = motor.limpiar_dato(idea, MAX_IDEA)
    perfil, marca_equipo, base = _marca_y_permiso(usuario, [])
    especialistas = {e['rol']: e for e in eq.especialistas_de(base, marca_equipo)}
    if 'redactor' not in especialistas:
        raise ErrorIA(TEXTO_SIN_EQUIPO)
    contador = f'crear_ia:elemento:{perfil.pk}:u{usuario.pk}'

    def devolver():
        estado_compartido.incr(contador, ttl=TTL_VUELTAS_PIEZA, cantidad=-1)

    if estado_compartido.incr(contador, ttl=TTL_VUELTAS_PIEZA) > MAX_PEDIDOS_ELEMENTO:
        devolver()
        raise ErrorIA(TEXTO_MUCHOS_PEDIDOS)
    if _contar_hora(perfil) > MAX_TURNOS_HORA:
        devolver()
        raise ErrorMuchosPorHora()
    nombre, regla = ELEMENTOS_IA[campo]
    texto_pedido = (f'Idea del post: {idea or "(sin idea)"}\n{nombre} actual: «{actual or "(vacío)"}»\n'
                    f'Pedido de la persona: {pedido}\n'
                    f'Reescribe solo {regla}, siguiendo el pedido, y devuélvelo en el campo {campo}. {PEDIDO_PIEZAS}')
    try:
        datos = motor.pedir(especialistas['redactor'], base, motor.datos_de_marca(perfil, marca_equipo), texto_pedido,
                            perfil=perfil).datos
    except motor.ErrorMotor:
        devolver()
        raise
    crudo = datos.get(campo) or (datos.get('llamada_a_la_accion') if campo == 'boton' else '')
    propuesta = _normalizar_elemento(campo, crudo, f'{actual} {idea} {pedido}')
    if not propuesta:
        raise ErrorIA(TEXTO_SIN_PROPUESTA)
    return {'campo': campo, 'propuesta': propuesta}


def texto_pasara_cambio_imagen():
    """«Esto es lo que pasará» de «Pedir a la IA un cambio en la imagen», según la clave de imágenes de la plataforma:
    Magnific edita la imagen; con otra se genera una nueva con la misma escena y el pedido."""
    from agents_ai import generacion_imagen
    from crm import claves_defecto, ia_disponible
    try:
        clave = ia_disponible.clave_de(claves_defecto.IMAGENES)[0]
    except Exception:
        clave = None
    return TEXTO_PASARA_CAMBIO_EDITA if clave is not None and generacion_imagen.edita_imagen(clave) else TEXTO_PASARA_CAMBIO_NUEVA


def _imagen_para_editar(jpeg):
    """La imagen que se manda a editar, como JPEG de hasta `LADO_EDICION` px por lado (el máximo de FLUX.2 Pro)."""
    import io
    from PIL import Image
    imagen = Image.open(io.BytesIO(jpeg)).convert('RGB')
    imagen.thumbnail((LADO_EDICION, LADO_EDICION))
    salida = io.BytesIO()
    imagen.save(salida, format='JPEG', quality=90)
    return salida.getvalue()


def cambiar_imagen(usuario, token, instruccion, escena='', estilo='fotografia', posicion='arriba', tipo='publicacion',
                   pieza=None):
    """«Pedir a la IA un cambio en la imagen»: si el modelo de la clave por defecto de imágenes edita (capacidad
    'edita'), manda la imagen elegida (la variante `token` o, al reabrir una pieza, su imagen base) y la instrucción; si
    no, genera una imagen nueva con la escena original y la instrucción, mismo estilo y posición.
    Devuelve {imagen: {token, proporcion}, edita}; la imagen nueva espera como una variante más. Mismos permisos,
    candado, vueltas por pieza y topes que `generar_variantes`. Lanza `ErrorIA` o `ErrorMotor`."""
    from agents_ai import generacion_imagen
    from crm import claves_defecto, ia_disponible
    from crm import equipos_marca_motor as motor
    from whatsapp import estado_compartido
    instruccion = motor.limpiar_dato(instruccion, MAX_PEDIDO_ELEMENTO)
    if not instruccion:
        raise ErrorIA(TEXTO_SIN_CAMBIO_IMAGEN)
    escena = motor.limpiar_dato(escena, MAX_ESCENA)
    original = imagen_pendiente(usuario, token) if token else None
    if original is None and pieza is not None:
        original = base_de_pieza(pieza)
    perfil, marca_equipo, _base = _marca_y_permiso(usuario, [])
    estado = ia_disponible.estado(perfil.pk, claves_defecto.IMAGENES, fresco=True)
    if not estado.ok:
        raise ErrorIA(ia_disponible.texto(estado), estado=estado)
    edita = original is not None and generacion_imagen.edita_imagen(estado.clave)
    if not edita and not escena:
        raise ErrorIA(TEXTO_SIN_ESCENA if original is not None else TEXTO_SIN_BASE)
    candado, dueno = f'crear_ia:generando:{perfil.pk}', secrets.token_urlsafe(12)
    if not estado_compartido.add(candado, dueno, ttl=TTL_CANDADO):
        raise ErrorIA(TEXTO_GENERANDO)
    try:
        return _cambiar_imagen(usuario, perfil, marca_equipo, estado.clave, original if edita else None, instruccion,
                               escena, _estilo(estilo), _posicion(posicion), _tipo_pasos(tipo))
    finally:
        if estado_compartido.get(candado) == dueno:
            estado_compartido.delete(candado)


def _cambiar_imagen(usuario, perfil, marca_equipo, clave, original, instruccion, escena, estilo, posicion, tipo):
    from agents_ai import generacion_imagen
    from crm import equipos_marca_motor as motor
    from whatsapp import estado_compartido
    vueltas = f'crear_ia:imagen_pieza:{perfil.pk}:u{usuario.pk}'

    def devolver():
        estado_compartido.incr(vueltas, ttl=TTL_VUELTAS_PIEZA, cantidad=-1)

    if estado_compartido.incr(vueltas, ttl=TTL_VUELTAS_PIEZA) > MAX_TURNOS_PIEZA:
        devolver()
        raise ErrorIA(TEXTO_MUCHOS_TURNOS)
    if _contar_hora(perfil) > MAX_TURNOS_HORA:
        devolver()
        raise ErrorMuchosPorHora()
    if original is not None:
        prompt = (f'Edit the input image following this request from the user (in Spanish): «{instruccion}». Keep the same '
                  f'subject, framing and composition unless the request says otherwise, and keep {POSICIONES[posicion][1]} '
                  f'free for the text.\n{SIN_LETRAS}')
        entrada = _imagen_para_editar(original)
    else:
        prompt = prompt_variante(f'{escena}\nChange requested by the user (in Spanish): «{instruccion}».', estilo, posicion,
                                 motor.datos_de_marca(perfil, marca_equipo), tipo)
        entrada = None
    proporcion = PROPORCION_TIPO[tipo]
    try:
        crudos = generacion_imagen.generar_imagenes(clave, prompt, proporcion, 1, perfil_id=perfil.pk,
                                                    origen=generacion_imagen.ORIGEN_CONSUMO, imagen_entrada=entrada)
    except generacion_imagen.ErrorImagen as error:
        devolver()
        raise ErrorIA(TEXTO_TOPE_IMAGEN if error.categoria == 'tope' else TEXTO_FALLO_IMAGEN) from None
    imagen = _guardar_variante(usuario, crudos[0], tipo, proporcion) if crudos else None
    if imagen is None:
        raise ErrorIA(TEXTO_FALLO_IMAGEN)
    return {'imagen': imagen, 'edita': original is not None}


def datos_arte(crudo):
    """Los datos del arte que manda el formulario (JSON) ya validados, para `PublicacionProgramada.datos_ia['arte']`:
    titulo_arte, subtitulo, boton, precio, posicion, estilo y escena. {} si no vino nada usable. Los usan el compositor
    y la adaptación a redes (lotes 2 y 3)."""
    import json
    try:
        datos = json.loads(crudo or '{}')
    except ValueError:
        return {}
    if not isinstance(datos, dict):
        return {}
    arte = {
        'titulo_arte': titulo_arte(datos.get('titulo_arte')),
        'subtitulo': _palabras(datos.get('subtitulo'), 10)[:120],
        'boton': _palabras(datos.get('boton'), 3)[:30],
        'precio': str(datos.get('precio') or '').strip()[:30],
        'posicion': _posicion(datos.get('posicion')),
        'estilo': _estilo(datos.get('estilo')),
        'escena': str(datos.get('escena') or '').strip()[:MAX_ESCENA],
    }
    return arte if any(arte[c] for c in ('titulo_arte', 'subtitulo', 'boton', 'precio', 'escena')) else {}


TEXTO_SIN_BASE = 'Elige una imagen generada o sube tu foto para ajustar el arte.'
TEXTO_FOTO_INVALIDA = 'No pudimos leer esa foto. Sube un JPG, PNG o WebP de hasta 20 MB.'
DIR_BASES_ARTE = 'planificador/arte_base'
ESCALA_VISTA = 0.5
MAXIMO_FOTO = 20 * 1024 * 1024


def marca_para_arte(usuario, con_logo=True):
    """{'colores': {principal, secundario, acento}, 'logo': Image RGBA o None} de la marca del usuario, para el
    compositor. Los colores son los de Mi marca (tema de la organización y el primer color de apoyo como acento) y el
    logo, el `Empresa.logo` del dueño. Nunca lanza: sin marca devuelve los colores por defecto y sin logo."""
    from crm import equipos_marca as eq
    from crm import marcas
    from crm import equipos_marca_identidad as identidad
    from whatsapp import arte_compositor
    perfil, _rol = marcas.marca_activa(usuario)
    if perfil is None:
        return {'colores': dict(arte_compositor.COLORES_DEFECTO), 'logo': None}
    colores = identidad.colores_de(perfil, eq.marca_equipo_de(perfil))
    apoyo = colores.get('apoyo') or []
    salida = {'colores': {'principal': colores.get('primario'), 'secundario': colores.get('secundario'),
                          'acento': apoyo[0] if apoyo else colores.get('secundario'), 'apoyo': list(apoyo[1:3])},
              'logo': None}
    archivo = identidad.logo_de(perfil) if con_logo else None
    if archivo:
        try:
            with archivo.open('rb') as manejador:
                salida['logo'] = arte_compositor.abrir(manejador.read())
        except (OSError, ValueError):
            salida['logo'] = None
    return salida


def colores_para_pantalla(usuario):
    """[(clave, nombre, #rrggbb)] de los colores de la marca para elegir el de la franja y el botón."""
    colores = marca_para_arte(usuario, con_logo=False)['colores']
    nombres = (('principal', 'Principal'), ('secundario', 'Secundario'), ('acento', 'Acento'))
    return [(clave, nombre, colores.get(clave) or '#1E3A8A') for clave, nombre in nombres] + [
        ('oscuro', 'Oscuro', '#14161A')]


def colores_elemento(usuario):
    """[(clave, nombre, #rrggbb)] para el color de un elemento en el editor libre: la paleta de la marca, sus colores de
    apoyo, blanco y negro (las claves de `arte_compositor.COLORES_ELEMENTO`)."""
    colores = marca_para_arte(usuario, con_logo=False)['colores']
    salida = [(clave, nombre, colores.get(clave) or '#1E3A8A')
              for clave, nombre in (('principal', 'Principal'), ('secundario', 'Secundario'), ('acento', 'Acento'))]
    for indice, valor in enumerate(colores.get('apoyo') or [], start=1):
        if valor:
            salida.append((f'apoyo_{indice}', f'Apoyo {indice}', valor))
    return salida + [('blanco', 'Blanco', '#FFFFFF'), ('negro', 'Negro', '#14161A')]


def guardar_base(usuario, archivo, tipo='publicacion'):
    """Paso 2 «Subir mi foto»: la foto pasa por la misma conversión que una subida (`planificador.convertir_jpeg`) y
    espera como una variante más (con su token y vencimiento), así el compositor la usa igual que una imagen de la IA.
    Devuelve {token}. Lanza `ErrorIA` si no se puede leer."""
    from django.core.exceptions import ValidationError
    from whatsapp import estado_compartido, planificador
    if archivo is None or getattr(archivo, 'size', 0) > MAXIMO_FOTO:
        raise ErrorIA(TEXTO_FOTO_INVALIDA)
    try:
        jpeg, medidas = planificador.convertir_jpeg(archivo)
    except (ValidationError, OSError, ValueError):
        raise ErrorIA(TEXTO_FOTO_INVALIDA) from None
    crudo = jpeg.read() if hasattr(jpeg, 'read') else jpeg
    token = secrets.token_urlsafe(18)
    estado_compartido.set(_clave_variante(usuario, token),
                          {'token': token, 'jpeg': base64.b64encode(crudo).decode('ascii'), 'tipo': _tipo_pasos(tipo),
                           'medidas': list(medidas)}, ttl=TTL_IMAGEN)
    return {'token': token}


MAX_PRODUCTOS = 4
EXTENSIONES_FOTO = ('jpg', 'jpeg', 'png', 'webp')
MODOS_PRODUCTO = ('mejorar', 'tal_cual')
TEXTO_PRODUCTOS_CANTIDAD = f'Sube de 1 a {MAX_PRODUCTOS} fotos de tu producto.'
TEXTO_PRODUCTO_INVALIDO = 'La foto «{nombre}» no sirve: sube un JPG, PNG o WebP de hasta 20 MB.'
TEXTO_PRODUCTO_VENCIDO = 'La foto de tu producto ya no está disponible: vuelve a subirla.'
TEXTO_PRODUCTO_SIN_EDICION = ('La IA de imágenes de la plataforma no puede mejorar fotos por ahora: se usa tu foto tal '
                              'cual, sin gastar IA.')
ESCENA_PRODUCTO = 'A clean, attractive setting that fits the brand, with soft professional lighting.'
PEDIDO_ESCENA_PRODUCTO = ('La imagen será la foto del producto de la persona, mejorada: describe solo el entorno, la luz y el '
                          'fondo alrededor de ese producto; no describas otro producto.')
PASARA_PRODUCTO = {
    'publicacion': {
        'mejorar': 'Al pulsar «Generar imagen con IA», la IA mejora tu foto (luz, fondo y encuadre) y deja espacio para '
                   'el texto; tu producto se mantiene igual. Cada variante cuenta como 1 imagen con IA.',
        'tal_cual': 'Al pulsar «Generar imagen con IA», tu foto pasa tal cual al arte: no se gasta IA de imágenes.',
    },
    'carrusel': {
        'mejorar': 'Cada diapositiva parte de una de tus fotos, mejorada por la IA; tu producto se mantiene igual. Cada '
                   'diapositiva cuenta como 1 imagen con IA.',
        'tal_cual': 'Tus fotos van tal cual en las primeras diapositivas, sin gastar IA; las demás se generan con IA.',
    },
    'video': {
        'mejorar': 'La IA mejora tu foto (1 imagen con IA) y la usa como primer cuadro; luego la IA de video la anima.',
        'tal_cual': 'Tu foto es el primer cuadro tal cual, sin gastar IA de imágenes; la IA de video la anima.',
    },
}


def cantidad_productos(valor):
    """Cuántas fotos del producto dice el navegador que hay (0 a `MAX_PRODUCTOS`); lo demás es 0."""
    try:
        return min(max(int(valor or 0), 0), MAX_PRODUCTOS)
    except (TypeError, ValueError):
        return 0


def nota_productos(productos):
    """Lo que se suma al pedido de textos cuando la persona subió fotos de su producto: el arte se hace sobre esa
    foto, así que el titular y el botón deben encajar con ese producto (una promo «2x1», por ejemplo)."""
    cantidad = cantidad_productos(productos)
    if not cantidad:
        return ''
    fotos = 'una foto' if cantidad == 1 else f'{cantidad} fotos'
    return (f'\nLa persona subió {fotos} de su producto: el arte se hace sobre esa foto. El título, el subtítulo y el botón '
            'hablan de ese producto y de la promoción de la idea tal como viene (por ejemplo «2x1»); no inventes otro '
            'producto.')


TEXTO_FOTO_PLANA = ('Parece un logo o un gráfico plano: los ángulos se ven mal en imágenes planas. Sube una foto del producto.')


def aviso_foto_plana(archivo):
    """Aviso suave (nunca bloquea) si la foto parece un logo o un gráfico plano: con transparencia (PNG o WebP con alfa) o con
    muy pocos colores. Sirve a «Ángulos del producto», donde los ángulos de una imagen plana salen deformados. '' si parece
    una foto o no se puede leer."""
    from PIL import Image
    if archivo is None:
        return ''
    try:
        archivo.seek(0)
        with Image.open(archivo) as imagen:
            imagen.load()
            transparente = False
            if imagen.mode in ('RGBA', 'LA') or (imagen.mode == 'P' and 'transparency' in imagen.info):
                alfa = imagen.convert('RGBA').getchannel('A').resize((64, 64))
                transparente = sum(1 for valor in alfa.getdata() if valor < 250) / (64 * 64) >= 0.05
            chica = imagen.convert('RGB').resize((96, 96))
            datos = list(chica.getdata())
        archivo.seek(0)
    except (OSError, ValueError, Image.DecompressionBombError):
        return ''
    cubos = {}
    for rojo, verde, azul in datos:
        clave = (rojo >> 5, verde >> 5, azul >> 5)
        cubos[clave] = cubos.get(clave, 0) + 1
    colores = sum(1 for cantidad in cubos.values() if cantidad / len(datos) >= 0.01)
    return TEXTO_FOTO_PLANA if transparente or colores <= 5 else ''


def guardar_productos(usuario, archivos, tipo='publicacion'):
    """«Foto de tu producto (opcional)» del paso 1: de 1 a `MAX_PRODUCTOS` fotos JPG, PNG o WebP de hasta 20 MB. Cada
    una pasa por `guardar_base` (misma conversión que una subida) y espera como una variante más. Devuelve [{token,
    nombre}]. Lanza `ErrorIA` con la foto que no sirve; no guarda ninguna si una falla."""
    archivos = [a for a in archivos or [] if a is not None]
    if not 1 <= len(archivos) <= MAX_PRODUCTOS:
        raise ErrorIA(TEXTO_PRODUCTOS_CANTIDAD)
    for archivo in archivos:
        nombre = os.path.basename(str(getattr(archivo, 'name', '') or ''))
        extension = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''
        if extension not in EXTENSIONES_FOTO or (getattr(archivo, 'size', 0) or 0) > MAXIMO_FOTO:
            raise ErrorIA(TEXTO_PRODUCTO_INVALIDO.format(nombre=re.sub(r'[\x00-\x1f]', '', nombre)[:60] or 'sin nombre'))
    salida = []
    for archivo in archivos:
        nombre = re.sub(r'[\x00-\x1f]', '', os.path.basename(str(getattr(archivo, 'name', '') or '')))[:60]
        try:
            subida = guardar_base(usuario, archivo, tipo)
        except ErrorIA:
            for previa in salida:
                olvidar_imagen(usuario, previa['token'])
            raise ErrorIA(TEXTO_PRODUCTO_INVALIDO.format(nombre=nombre or 'sin nombre')) from None
        salida.append({'token': subida['token'], 'nombre': nombre})
    return salida


def leer_productos(crudo):
    """Tokens de las fotos del producto que manda el navegador (JSON con una lista), únicos y válidos. Más de
    `MAX_PRODUCTOS` → `ErrorIA`."""
    import json
    if isinstance(crudo, str):
        try:
            crudo = json.loads(crudo or '[]')
        except ValueError:
            crudo = []
    tokens = []
    for token in crudo if isinstance(crudo, list) else []:
        if isinstance(token, str) and RE_TOKEN.match(token) and token not in tokens:
            tokens.append(token)
    if len(tokens) > MAX_PRODUCTOS:
        raise ErrorIA(TEXTO_PRODUCTOS_CANTIDAD)
    return tokens


def referencias_de(usuario, tokens):
    """JPEG de cada foto del producto, achicados como toda imagen que se manda a editar. Una vencida → `ErrorIA`."""
    salida = []
    for token in tokens:
        jpeg = imagen_pendiente(usuario, token)
        if jpeg is None:
            raise ErrorIA(TEXTO_PRODUCTO_VENCIDO)
        salida.append(_imagen_para_editar(jpeg))
    return salida


def prompt_producto(escena, estilo, posicion, marca, tipo='publicacion', cantidad=1):
    """Prompt para mejorar la foto del producto con FLUX.2 Pro (las fotos van como imágenes de entrada): el producto se
    mantiene reconocible, la IA mejora luz, fondo y encuadre, deja libre el espacio del texto y no agrega letras; la
    etiqueta propia del producto se respeta."""
    referencia = ('the product in the input image' if cantidad <= 1 else
                  f'the product shown in the {cantidad} input images (use them as references of the same product line)')
    partes = [f'Turn {referencia} into a professional social media ad photo. Keep the product exactly recognizable: same '
              'shape, colors, packaging and label; do not replace it or change its proportions. Improve the lighting, '
              'the background and the composition.',
              f'Setting: {escena}', ESTILOS[_estilo(estilo)][1] + '.',
              'Composition: ' + POSICIONES[_posicion(posicion)][1] + '.']
    if _tipo_pasos(tipo) in VERTICALES:
        partes.append(ZONA_SEGURA_HISTORIA)
    if marca.colores:
        partes.append('Brand colors as accents: ' + ', '.join(str(c) for c in marca.colores[:4]) + '.')
    partes.append('Do not add any new text, letters, numbers, logos, watermarks or captions; keep only the product\'s own '
                  'label as it is.')
    return '\n'.join(p for p in partes if p)


def contexto_producto(usuario=None):
    """Lo que pinta el bloque «Foto de tu producto»: si la clave de imágenes de la plataforma edita (si no, la opción
    «Que la IA la mejore» queda apagada con su aviso), el máximo de fotos y el «Esto es lo que pasará» de cada tipo."""
    import json
    from agents_ai import generacion_imagen
    from crm import claves_defecto, ia_disponible
    try:
        clave = ia_disponible.clave_de(claves_defecto.IMAGENES)[0]
    except Exception:
        clave = None
    edita = clave is not None and generacion_imagen.edita_imagen(clave)
    return {'edita': edita, 'maximo': MAX_PRODUCTOS, 'aviso': '' if edita else TEXTO_PRODUCTO_SIN_EDICION,
            'textos': json.dumps(PASARA_PRODUCTO)}


def diseno_arte(crudo):
    """El diseño del arte que manda el navegador (JSON), validado por el compositor."""
    import json
    from whatsapp import arte_compositor
    try:
        datos = json.loads(crudo or '{}')
    except ValueError:
        datos = {}
    return arte_compositor.diseno_limpio(datos)


def textos_arte(datos):
    """Los textos que van sobre la imagen, con los mismos límites que `datos_arte`."""
    return {'titulo': titulo_arte(datos.get('titulo_arte')), 'subtitulo': _palabras(datos.get('subtitulo'), 10)[:120],
            'boton': _palabras(datos.get('boton'), 3)[:30], 'precio': str(datos.get('precio') or '').strip()[:30]}


def base_de_pieza(pieza):
    """JPEG (bytes) de la imagen sin texto guardada con la pieza (`datos_ia['arte']['base']`), o None."""
    from django.core.files.storage import default_storage
    ruta = str(((getattr(pieza, 'datos_ia', None) or {}).get('arte') or {}).get('base') or '')
    if not ruta.startswith(DIR_BASES_ARTE + '/') or '..' in ruta:
        return None
    try:
        with default_storage.open(ruta, 'rb') as archivo:
            return archivo.read()
    except (OSError, ValueError):
        return None


def componer_arte(usuario, base, textos, diseno, tipo='publicacion', vista=False, guias=False):
    """(bytes JPEG, info) del arte con la marca del usuario. `vista` da una versión a media escala para la pantalla
    «Ajusta tu arte»; el arte que se guarda siempre es el de escala completa. No llama a la IA."""
    from whatsapp import arte_compositor
    if not base:
        raise ErrorIA(TEXTO_SIN_BASE)
    return arte_compositor.componer_jpeg(base, textos, diseno, marca_para_arte(usuario), _tipo_pasos(tipo),
                                         ESCALA_VISTA if vista else 1.0, guias)


FORMATOS_RED = {
    'publicacion': {
        'instagram': ('feed', 'cuadrado', 'historia'),
        'facebook': ('feed', 'cuadrado', 'enlace', 'historia'),
        'linkedin': ('horizontal', 'cuadrado', 'vertical'),
        'tiktok': ('tiktok',),
    },
    'historia': {
        'instagram': ('historia',),
        'facebook': ('historia',),
    },
}
FORMATOS_SOLO_DESCARGA = {
    'publicacion': {
        'youtube': ('youtube_miniatura', 'youtube_shorts'),
        'whatsapp': ('whatsapp_estado',),
        'pinterest': ('pinterest',),
        'x': ('x_horizontal',),
    },
    'historia': {
        'whatsapp': ('whatsapp_estado',),
        'youtube': ('youtube_shorts',),
    },
}
NOMBRE_RED_ARTE = {'instagram': 'Instagram', 'facebook': 'Facebook', 'linkedin': 'LinkedIn', 'tiktok': 'TikTok',
                   'youtube': 'YouTube', 'whatsapp': 'Estados de WhatsApp', 'pinterest': 'Pinterest', 'x': 'X'}
TEXTO_FORMATO_INVALIDO = 'Ese formato no es para esa red.'
TIPO_DE_FORMATO = {'historia': 'historia'}


def tipo_de_formato(formato, tipo):
    """Tipo de pieza que lleva ese formato: una historia elegida en una publicación va en una pieza «hermana»."""
    return TIPO_DE_FORMATO.get(formato, _tipo_pasos(tipo))


def formatos_de(tipo, red):
    """Los formatos de imagen de una red para un tipo de pieza, el primero es el recomendado (el lienzo más usado en esa
    red según el estudio de diagramación); () si esa red no lleva una imagen del arte en ese tipo."""
    return FORMATOS_RED.get(_tipo_pasos(tipo), {}).get(red, ())


def formatos_descarga_de(tipo, red):
    """Los formatos que se pueden descargar de una red: los de publicación (`formatos_de`) más los que solo existen para
    descargar (`FORMATOS_SOLO_DESCARGA`: YouTube, Estados de WhatsApp, Pinterest y X). Nada de esto agrega publicación
    a esas redes."""
    tipo = _tipo_pasos(tipo)
    return formatos_de(tipo, red) + FORMATOS_SOLO_DESCARGA.get(tipo, {}).get(red, ())


def redes_de_descarga(tipo):
    """Todas las redes con arte descargable para un tipo de pieza, en orden estable."""
    tipo = _tipo_pasos(tipo)
    return list(dict.fromkeys(list(FORMATOS_RED.get(tipo, {})) + list(FORMATOS_SOLO_DESCARGA.get(tipo, {}))))


def opciones_formatos(tipo, redes):
    """[{red, nombre, formatos: [{clave, nombre, medidas, recomendado}]}] de las redes elegidas en «Dónde», para el paso
    «Elige tus redes»."""
    from whatsapp import arte_compositor
    salida = []
    for red in dict.fromkeys(r for r in redes if r):
        claves = formatos_de(tipo, red)
        if not claves:
            continue
        salida.append({'red': red, 'nombre': NOMBRE_RED_ARTE.get(red, red.title()), 'formatos': [
            {'clave': clave, 'nombre': arte_compositor.FORMATOS[clave]['nombre'], 'recomendado': indice == 0,
             'aparte': tipo_de_formato(clave, tipo) != _tipo_pasos(tipo),
             'medidas': f"{arte_compositor.FORMATOS[clave]['ancho']}×{arte_compositor.FORMATOS[clave]['alto']}"}
            for indice, clave in enumerate(claves)]})
    return salida


def formatos_elegidos(crudo, tipo, redes):
    """{red: [formatos]} validado contra `FORMATOS_RED` (acepta uno o varios por red); la red sin elección válida toma
    el recomendado. Siempre queda al menos un formato del tipo de la pieza: los de otro tipo (la historia de una
    publicación) van en piezas hermanas."""
    import json
    try:
        datos = json.loads(crudo or '{}')
    except ValueError:
        datos = {}
    datos = datos if isinstance(datos, dict) else {}
    elegidos = {}
    for red in dict.fromkeys(r for r in redes if r):
        claves = formatos_de(tipo, red)
        if not claves:
            continue
        pedido = datos.get(red)
        pedido = pedido if isinstance(pedido, list) else [pedido]
        validos = list(dict.fromkeys(str(f) for f in pedido if str(f or '') in claves))
        if not any(tipo_de_formato(f, tipo) == _tipo_pasos(tipo) for f in validos):
            validos.insert(0, claves[0])
        elegidos[red] = validos
    return elegidos


def adaptar_arte(usuario, base, textos, diseno, red, formato, tipo='publicacion', vista=False):
    """(bytes JPEG, info) del arte de `red` en `formato`, con el logo de esa red y sus zonas seguras. No llama a la
    IA."""
    from whatsapp import arte_compositor
    if not base:
        raise ErrorIA(TEXTO_SIN_BASE)
    if formato not in formatos_descarga_de(tipo, red):
        raise ErrorIA(TEXTO_FORMATO_INVALIDO)
    return arte_compositor.componer_formato(base, textos, diseno, marca_para_arte(usuario), formato, red,
                                            ESCALA_VISTA if vista else 1.0)


def necesita_imagen_propia(diseno, red, formato, tipo='publicacion'):
    """True si el arte de esa red sale distinto del de la pieza: otro lienzo u otra posición del logo."""
    from whatsapp import arte_compositor
    ancho, alto, zona = arte_compositor.lienzo_de(_tipo_pasos(tipo))
    datos = arte_compositor.FORMATOS.get(formato) or {}
    otro_lienzo = (datos.get('ancho'), datos.get('alto'), datos.get('zona')) != (ancho, alto, zona)
    limpio = arte_compositor.diseno_limpio(diseno)
    otro_logo = (not limpio.get('libre') and limpio['logo'] == 'auto' and red in arte_compositor.LOGO_POR_RED
                 and arte_compositor.LOGO_POR_RED[red] != arte_compositor.LOGO_AUTO.get(limpio['posicion']))
    return otro_lienzo or otro_logo


def es_horizontal(formato):
    """True si el formato es más ancho que alto (enlace y horizontal 1,91:1, video 16:9)."""
    from whatsapp import arte_compositor
    datos = arte_compositor.FORMATOS.get(formato)
    return bool(datos) and datos['ancho'] / datos['alto'] >= arte_compositor.HORIZONTAL_DESDE


def generar_horizontal(usuario, escena, estilo='fotografia', posicion='arriba'):
    """«Mejor calidad en horizontales»: una imagen nueva con IA en 16:9, con la misma escena, estilo y posición, para
    que los formatos horizontales no recorten la vertical. Mismos permisos, candado y topes que `generar_variantes`;
    cuenta para el tope de IA del mes. Devuelve {token}."""
    resultado = generar_variantes(usuario, escena, estilo, posicion, 1, 'publicacion', proporcion=PROPORCION_HORIZONTAL)
    return {'token': resultado['imagenes'][0]['token']}


def bases_horizontales(usuario, crudo):
    """{formato horizontal: bytes JPEG} de las imágenes horizontales que generó esta persona (JSON {formato: token});
    se descarta lo que no es horizontal, no es suyo o ya venció."""
    import json
    try:
        datos = json.loads(crudo or '{}')
    except ValueError:
        return {}
    salida = {}
    for formato, token in (datos.items() if isinstance(datos, dict) else ()):
        if es_horizontal(str(formato)) and isinstance(token, str):
            base = imagen_pendiente(usuario, token)
            if base:
                salida[str(formato)] = base
    return salida


MAX_ARCHIVOS_ZIP = 16
MAX_BYTES_ZIP = 40 * 1024 * 1024
TEXTO_ZIP_VACIO = 'Marca al menos una cuenta y adapta tu arte antes de descargar.'
TEXTO_ZIP_GRANDE = 'Son demasiados archivos para un solo .zip: descarga menos formatos a la vez.'


def zip_de_artes(usuario, base, textos, diseno, tipo, pares_crudo, textos_red, texto_general='', horizontales=None):
    """«Descargar todo»: bytes de un .zip con el arte de cada red y formato a escala completa
    (`<red>_<formato>_<ancho>x<alto>.jpg`) y el copy de cada red (`copy_<red>.txt`). `pares_crudo` es el JSON
    [[red, formato], …] de la pantalla; solo entran los formatos válidos de esa red, hasta `MAX_ARCHIVOS_ZIP` y
    `MAX_BYTES_ZIP`. Lanza `ErrorIA` si no hay nada que descargar o pasa del tope."""
    import json
    import zipfile
    from whatsapp import arte_compositor
    if not base:
        raise ErrorIA(TEXTO_SIN_BASE)
    try:
        pares = json.loads(pares_crudo or '[]')
    except ValueError:
        pares = []
    validos = []
    for par in pares if isinstance(pares, list) else ():
        if isinstance(par, list) and len(par) == 2 and str(par[1]) in formatos_descarga_de(tipo, str(par[0])):
            if (str(par[0]), str(par[1])) not in validos:
                validos.append((str(par[0]), str(par[1])))
    if not validos:
        raise ErrorIA(TEXTO_ZIP_VACIO)
    if len(validos) > MAX_ARCHIVOS_ZIP:
        raise ErrorIA(TEXTO_ZIP_GRANDE)
    horizontales = horizontales or {}
    salida, total = io.BytesIO(), 0
    with zipfile.ZipFile(salida, 'w', zipfile.ZIP_DEFLATED) as archivo:
        for red, formato in validos:
            imagen, _info = adaptar_arte(usuario, horizontales.get(formato) or base, textos, diseno, red, formato, tipo)
            total += len(imagen)
            if total > MAX_BYTES_ZIP:
                raise ErrorIA(TEXTO_ZIP_GRANDE)
            medidas = arte_compositor.FORMATOS[formato]
            archivo.writestr(f'{red}_{formato}_{medidas["ancho"]}x{medidas["alto"]}.jpg', imagen)
        for red in dict.fromkeys(red for red, _f in validos):
            copy = str((textos_red or {}).get(red) or texto_general or '').strip()[:5000]
            if copy:
                archivo.writestr(f'copy_{red}.txt', copy)
    return salida.getvalue()


def guardar_redes_del_arte(usuario, pieza, base, diseno, datos_arte, formatos_crudo, textos_red, horizontales=None):
    """Paso «Elige tus redes»: compone a escala completa el arte de cada red de la pieza en el formato elegido (solo si
    sale distinto del de la pieza), lo guarda con el copy de cada red (`planificador.guardar_arte_por_red`) y anota los
    formatos en `datos_ia['arte']['formatos']` para reabrir el editor. Con `horizontales` ({formato: JPEG}, «Mejor
    calidad en horizontales») esos formatos se componen sobre su imagen horizontal nueva. Devuelve {red: formato}."""
    import json
    from whatsapp import planificador
    try:
        textos = json.loads(datos_arte or '{}')
    except ValueError:
        textos = {}
    textos = textos_arte(textos if isinstance(textos, dict) else {})
    elegidos = formatos_elegidos(formatos_crudo, pieza.tipo, [d.red for d in planificador.destinos_de(pieza)])
    propio = _tipo_pasos(pieza.tipo)
    imagenes, aparte = {}, {}
    for red, formatos in elegidos.items():
        for formato in formatos:
            tipo_formato = tipo_de_formato(formato, pieza.tipo)
            if tipo_formato != propio:
                aparte.setdefault((tipo_formato, formato), []).append(red)
            elif red not in imagenes and necesita_imagen_propia(diseno, red, formato, pieza.tipo):
                imagenes[red], _info = adaptar_arte(usuario, (horizontales or {}).get(formato) or base, textos, diseno,
                                                    red, formato, pieza.tipo)
    planificador.guardar_arte_por_red(usuario, pieza, imagenes, textos_red)
    datos_ia = dict(pieza.datos_ia or {})
    grupo = datos_ia.get('grupo_ia') or (secrets.token_hex(8) if aparte else '')
    datos_ia['arte'] = {**(datos_ia.get('arte') or {}), 'formatos': elegidos}
    if grupo:
        datos_ia['grupo_ia'] = grupo
    pieza.datos_ia = datos_ia
    pieza.save(usuario_id=usuario.id)
    for (tipo_formato, formato), redes in aparte.items():
        imagen, _info = adaptar_arte(usuario, base, textos, diseno, redes[0], formato, pieza.tipo)
        planificador.guardar_hermana(usuario, pieza, tipo_formato, redes, imagen, grupo, datos_ia['arte'])
    return elegidos


def guardar_base_de_pieza(base):
    """Guarda la imagen sin texto para poder re-componer el arte después; devuelve la ruta en el almacenamiento."""
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage
    return default_storage.save(f'{DIR_BASES_ARTE}/{secrets.token_hex(16)}.jpg', ContentFile(base))


def arte_para_reabrir(pieza):
    """Lo que necesita la pantalla para reabrir «Ajusta tu arte» al editar una pieza hecha con Crear con IA: los textos
    del arte, el diseño y los formatos por red guardados (JSON), o None si la pieza no tiene imagen base guardada."""
    import json
    arte = ((getattr(pieza, 'datos_ia', None) or {}).get('arte') or {}) if pieza is not None else {}
    if not str(arte.get('base') or '').startswith(DIR_BASES_ARTE + '/'):
        return None
    textos = {campo: arte.get(campo) or '' for campo in
              ('titulo_arte', 'subtitulo', 'boton', 'precio', 'posicion', 'estilo', 'escena')}
    return {'datos_arte': json.dumps(textos, ensure_ascii=False), 'diseno': json.dumps(arte.get('diseno') or {}),
            'formatos_red': json.dumps(arte.get('formatos') or {})}


DIR_VIDEOS_BASE = 'planificador/video_base'
EXTENSIONES_VIDEO_ARTE = ('mp4', 'mov', 'webm')
MAXIMO_VIDEO = 90 * 1024 * 1024
TEXTO_VIDEO_INVALIDO = 'Sube un video MP4, MOV o WebM de hasta 90 MB.'


def guardar_video(usuario, archivo):
    """Paso 2 «Subir mi video» (tipo Video): guarda el video tal cual en `planificador/video_base/` y registra su primer
    cuadro como una variante más (token), así «Ajusta tu arte» y la vista previa en vivo trabajan sobre ese cuadro. Al
    guardar la pieza, la capa del arte se pone encima del video (`video_final`). Devuelve {token}."""
    from django.core.files.storage import default_storage
    from whatsapp import arte_video, estado_compartido
    nombre = str(getattr(archivo, 'name', '') or '')
    extension = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''
    if archivo is None or extension not in EXTENSIONES_VIDEO_ARTE or getattr(archivo, 'size', 0) > MAXIMO_VIDEO:
        raise ErrorIA(TEXTO_VIDEO_INVALIDO)
    ruta = default_storage.save(f'{DIR_VIDEOS_BASE}/{secrets.token_hex(16)}.{extension}', archivo)
    try:
        jpeg = arte_video.cuadro(default_storage.path(ruta))
    except arte_video.ErrorVideo as ex:
        default_storage.delete(ruta)
        raise ErrorIA(str(ex)) from None
    token = secrets.token_urlsafe(18)
    estado_compartido.set(_clave_variante(usuario, token),
                          {'token': token, 'jpeg': base64.b64encode(jpeg).decode('ascii'), 'tipo': 'video',
                           'video': ruta}, ttl=TTL_IMAGEN)
    return {'token': token}


def capa_video(usuario, base, textos, diseno, escala=ESCALA_VISTA, tipo='video'):
    """PNG transparente con solo el arte (título, botón, logo, franja) para ponerlo encima del video que se reproduce en
    el editor de video, a media escala, en el lienzo del tipo (Historia con video usa su zona segura; lo demás, la del
    video). No llama a la IA."""
    from whatsapp import arte_compositor, arte_video
    if not base:
        raise ErrorIA(TEXTO_SIN_BASE)
    ancho, alto, zona = arte_compositor.lienzo_de('historia' if tipo == 'historia' else 'video')
    try:
        png = arte_video.capa(base, textos, diseno, marca_para_arte(usuario), ancho, alto, zona)
    except arte_video.ErrorVideo as ex:
        raise ErrorIA(str(ex)) from None
    if escala >= 1:
        return png
    imagen = arte_compositor.Image.open(io.BytesIO(png))
    imagen = imagen.resize((max(1, int(ancho * escala)), max(1, int(alto * escala))))
    salida = io.BytesIO()
    imagen.save(salida, 'PNG')
    return salida.getvalue()


def ruta_video_de_variante(usuario, token):
    """Ruta pública del video subido de una variante (para reproducirlo en el editor), o ''."""
    from django.core.files.storage import default_storage
    ruta = video_de_variante(usuario, token)
    return default_storage.url(ruta) if ruta else ''


def video_de_variante(usuario, token):
    """Ruta del video base de una variante subida con `guardar_video`, o ''."""
    from whatsapp import estado_compartido
    if not token or not isinstance(token, str) or not RE_TOKEN.match(token):
        return ''
    guardada = estado_compartido.get(_clave_variante(usuario, token))
    if not isinstance(guardada, dict) or not secrets.compare_digest(str(guardada.get('token') or ''), token):
        from whatsapp import funciones_borradores_ia
        guardada = funciones_borradores_ia.variante_guardada(usuario, token) or {}
    ruta = str(guardada.get('video') or '')
    return ruta if ruta.startswith(DIR_VIDEOS_BASE + '/') and '..' not in ruta else ''


def video_final(usuario, ruta_video, base, textos, diseno, tipo='video', hasta=None):
    """MP4 (bytes) del video base con la capa del arte encima, en el lienzo del tipo (9:16 con la zona segura de reels y
    TikTok). Con `hasta`, el arte solo se ve los primeros segundos (el gancho) y luego queda el video limpio. No llama a
    la IA."""
    from django.core.files.storage import default_storage
    from whatsapp import arte_compositor, arte_video
    ancho, alto, zona = arte_compositor.lienzo_de(_tipo_pasos(tipo))
    try:
        capa_png = arte_video.capa(base, textos, diseno, marca_para_arte(usuario), ancho, alto, zona)
        return arte_video.renderizar(default_storage.path(ruta_video), capa_png, ancho, alto, hasta=hasta)
    except arte_video.ErrorVideo as ex:
        raise ErrorIA(str(ex)) from None
